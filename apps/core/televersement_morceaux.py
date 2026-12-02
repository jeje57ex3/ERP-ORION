"""Téléverser un gros fichier par morceaux, depuis l'interface.

**LE PROBLÈME MESURÉ (02/12/2026).** L'installeur Windows de l'application
PC pèse 169 Mo. Il ne peut pas être déposé par l'écran
`/orion-admin/application-pc/` :

* **Cloudflare** plafonne le corps d'une requête à 100 Mo sur les offres
  gratuite et Pro, et répond 413 — seul Enterprise peut relever ce
  plafond. L'ERP étant servi par un tunnel Cloudflare, l'envoi est refusé
  avant d'atteindre la machine.
* `client_max_body_size` de nginx valait 20 Mo sur cette installation (il
  est relevé, mais le fichier installé sous `/etc/nginx` ne change pas avec
  une mise à jour).

Les contournements habituels demandaient tous un terminal — copier le
fichier sur la VM, éditer la configuration du serveur web — ce que les
règles de ce projet écartent pour une fonction d'exploitation. Et le champ
`url_externe` oblige à héberger le binaire ailleurs, donc à le publier hors
de l'ERP.

**LA SOLUTION : DÉCOUPER CÔTÉ NAVIGATEUR.** Le fichier est tranché en
morceaux de 16 Mo par `File.slice()`, envoyés un par un. Chaque requête
passe donc largement sous tous les plafonds, et aucun n'a besoin d'être
relevé. Le serveur réassemble. Rien à installer, rien à taper.

**CE MODULE ÉCRIT SUR LE DISQUE UN CHEMIN QUI VIENT DU CLIENT**, et c'est
pour cela qu'il est aussi méfiant. L'identifiant nomme un dossier, le nom
de fichier nomme un fichier : les deux sont validés par une liste close
avant de toucher au disque. Un `..` ou un séparateur accepté ici serait une
écriture arbitraire sur le serveur, avec les droits de l'ERP.

**Trois bornes, et chacune pour une raison distincte :**

* `TAILLE_MAXIMALE` — sans elle, un dépôt par morceaux contourne aussi la
  protection contre le remplissage du disque que `upload_guard` assure
  ailleurs. Les morceaux sont petits ; c'est leur SOMME qu'il faut borner.
* `MORCEAUX_MAXIMUM` — un client qui enverrait un million de morceaux de
  dix octets créerait un million d'écritures pour dix mégaoctets.
* `TAILLE_MORCEAU_MAXIMALE` — un morceau plus gros que prévu annule
  l'intérêt du découpage et se ferait refuser par le réseau de toute façon.
"""

import logging
import os
import re
import shutil
import time

from django.conf import settings

journal = logging.getLogger('orion')

#: 16 Mo : largement sous les 100 Mo de Cloudflare, et assez gros pour que
#: 169 Mo partent en onze requêtes et non en cent.
TAILLE_MORCEAU = 16 * 1024 * 1024

#: La marge au-dessus : un morceau un peu plus gros reste acceptable, mais
#: pas un qui prétendrait passer le fichier entier en une fois.
TAILLE_MORCEAU_MAXIMALE = 32 * 1024 * 1024

#: La somme. Un installeur grossit ; 1 Go laisse de la place sans ouvrir le
#: disque.
TAILLE_MAXIMALE = 1024 * 1024 * 1024

MORCEAUX_MAXIMUM = 512

#: Les restes d'un envoi interrompu sont effacés après ce délai. Un
#: navigateur fermé au milieu laisse sinon des morceaux pour toujours.
AGE_DES_RESTES_HEURES = 24

#: 32 caractères hexadécimaux, et RIEN d'autre : cet identifiant nomme un
#: dossier sur le disque.
MOTIF_IDENTIFIANT = re.compile(r'^[0-9a-f]{32}$')

#: Les extensions qu'un installeur peut porter. Liste close : le nom vient
#: du client, et le fichier assemblé est ensuite proposé au
#: téléchargement.
EXTENSIONS_ADMISES = ('.exe', '.msi', '.zip')


class ErreurDeMorceau(Exception):
    """Un morceau refusé, avec un motif destiné à l'exploitant."""


def _racine():
    """Le dossier des envois en cours.

    Sous MEDIA_ROOT mais préfixé d'un point : `media_access` refuse par
    défaut tout préfixe non déclaré, donc ces fragments ne sont servis par
    aucune adresse — mais autant que leur nom le dise aussi.
    """
    chemin = os.path.join(str(settings.MEDIA_ROOT), '.televersements')
    os.makedirs(chemin, exist_ok=True)
    return chemin


def identifiant_valide(valeur):
    """L'identifiant s'il est acceptable, sinon None.

    Validé par une liste CLOSE et non par un nettoyage : retirer les
    caractères gênants laisse toujours un cas qu'on n'avait pas prévu.
    Trente-deux caractères hexadécimaux ne peuvent contenir ni séparateur,
    ni point, ni espace.
    """
    valeur = str(valeur or '').strip().lower()
    return valeur if MOTIF_IDENTIFIANT.match(valeur) else None


def nom_de_fichier_valide(valeur):
    """Le nom du fichier assemblé, ou None s'il est inacceptable.

    **ON REFUSE UN CHEMIN, ON NE LE NETTOIE PAS.** Une première version
    appelait `basename` et acceptait donc « ../../evil.exe » sous le nom
    « evil.exe ». Le résultat était sûr — l'écriture restait dans le
    dossier — mais le comportement contredisait le principe énoncé en tête
    de ce module : valider par une liste close plutôt que nettoyer. Et
    surtout, un séparateur dans ce champ n'est pas une faute de frappe :
    l'API `File` d'un navigateur rend un nom NU, sans chemin. Le tolérer
    reviendrait à masquer un appel forgé au lieu de le voir.

    `basename` reste appliqué ensuite, en seconde barrière : si ce motif
    laissait un jour passer quelque chose, le chemin tomberait quand même.
    """
    brut = str(valeur or '')
    if '/' in brut or '\\' in brut or '\x00' in brut:
        return None

    nu = os.path.basename(brut).strip()
    if not nu or len(nu) > 120:
        return None
    if not nu.lower().endswith(EXTENSIONS_ADMISES):
        return None
    if not re.match(r'^[A-Za-z0-9][A-Za-z0-9._-]*$', nu):
        return None
    return nu


def _dossier(identifiant):
    """Le dossier de cet envoi. L'identifiant est supposé DÉJÀ validé.

    `os.path.join` sur une valeur non validée serait l'erreur à ne pas
    faire ; l'appelant passe par `identifiant_valide`, et un
    `realpath` vérifie quand même qu'on ne sort pas de la racine.
    """
    racine = os.path.realpath(_racine())
    chemin = os.path.realpath(os.path.join(racine, identifiant))
    if chemin != racine and not chemin.startswith(racine + os.sep):
        raise ErreurDeMorceau('Identifiant de téléversement refusé.')
    return chemin


def recevoir_un_morceau(identifiant, index, total, morceau):
    """Écrit un morceau. Rend le nombre de morceaux déjà reçus.

    Chaque morceau est un FICHIER NOMMÉ PAR SON INDEX, et non un ajout à la
    fin d'un fichier unique. Deux raisons : un réessai du même morceau le
    réécrit au lieu de le dupliquer, et l'ordre d'arrivée n'a pas
    d'importance — un navigateur qui relance un morceau après une coupure
    ne décale plus tout ce qui suit.
    """
    identifiant = identifiant_valide(identifiant)
    if identifiant is None:
        raise ErreurDeMorceau('Identifiant de téléversement refusé.')

    try:
        index = int(index)
        total = int(total)
    except (TypeError, ValueError):
        raise ErreurDeMorceau('Numéro de morceau illisible.')

    if total < 1 or total > MORCEAUX_MAXIMUM:
        raise ErreurDeMorceau(
            'Nombre de morceaux hors limites (maximum %d).'
            % MORCEAUX_MAXIMUM)
    if index < 0 or index >= total:
        raise ErreurDeMorceau('Numéro de morceau hors de la série.')
    if morceau is None:
        raise ErreurDeMorceau('Morceau absent de la requête.')
    if morceau.size > TAILLE_MORCEAU_MAXIMALE:
        raise ErreurDeMorceau(
            'Morceau trop gros (%d octets) : le découpage perd son intérêt.'
            % morceau.size)

    dossier = _dossier(identifiant)
    os.makedirs(dossier, exist_ok=True)

    # LA SOMME EST VÉRIFIÉE AVANT D'ÉCRIRE. Les morceaux sont petits, mais
    # rien n'empêcherait d'en envoyer cinq cents : c'est leur total qui
    # remplirait le disque, et `upload_guard` ne le voit pas puisque chaque
    # requête est, elle, de taille raisonnable.
    deja = _taille_recue(dossier)
    if deja + morceau.size > TAILLE_MAXIMALE:
        raise ErreurDeMorceau(
            'Taille totale dépassée (%d Mo au maximum).'
            % (TAILLE_MAXIMALE // (1024 ** 2)))

    cible = os.path.join(dossier, '%05d.part' % index)
    with open(cible, 'wb') as flux:
        for bloc in morceau.chunks():
            flux.write(bloc)

    return len(_morceaux_presents(dossier))


def _morceaux_presents(dossier):
    try:
        return sorted(n for n in os.listdir(dossier) if n.endswith('.part'))
    except OSError:
        return []


def _taille_recue(dossier):
    total = 0
    for nom in _morceaux_presents(dossier):
        try:
            total += os.path.getsize(os.path.join(dossier, nom))
        except OSError:
            continue
    return total


def assembler(identifiant, total, nom_du_fichier):
    """Recolle les morceaux. Rend un `File` Django prêt à être enregistré.

    LA SÉRIE EST VÉRIFIÉE COMPLÈTE avant d'assembler : un fichier recollé
    avec un trou est un installeur corrompu, que l'ERP proposerait ensuite
    au téléchargement comme s'il était bon. Mieux vaut refuser et redemander
    le morceau manquant.

    Le fichier assemblé est rendu OUVERT et l'appelant le referme en
    l'enregistrant ; le dossier des morceaux est efface par
    `oublier`, après coup, pour qu'un échec d'enregistrement n'ait pas
    détruit ce qu'il faudrait renvoyer.
    """
    from django.core.files import File

    identifiant = identifiant_valide(identifiant)
    if identifiant is None:
        raise ErreurDeMorceau('Identifiant de téléversement refusé.')

    nom = nom_de_fichier_valide(nom_du_fichier)
    if nom is None:
        raise ErreurDeMorceau(
            'Nom de fichier refusé : attendu un .exe, .msi ou .zip sans '
            'chemin ni caractère inhabituel.')

    try:
        total = int(total)
    except (TypeError, ValueError):
        raise ErreurDeMorceau('Nombre de morceaux illisible.')

    dossier = _dossier(identifiant)
    presents = _morceaux_presents(dossier)
    attendus = ['%05d.part' % i for i in range(total)]
    manquants = [n for n in attendus if n not in presents]
    if manquants:
        raise ErreurDeMorceau(
            '%d morceau(x) manquant(s) sur %d : envoi incomplet.'
            % (len(manquants), total))

    assemble = os.path.join(dossier, nom)
    with open(assemble, 'wb') as sortie:
        for nom_morceau in attendus:
            with open(os.path.join(dossier, nom_morceau), 'rb') as entree:
                shutil.copyfileobj(entree, sortie, length=1024 * 1024)

    return File(open(assemble, 'rb'), name=nom)


def oublier(identifiant):
    """Efface les morceaux et le fichier assemblé de cet envoi."""
    identifiant = identifiant_valide(identifiant)
    if identifiant is None:
        return
    try:
        shutil.rmtree(_dossier(identifiant), ignore_errors=True)
    except ErreurDeMorceau:
        return


def nettoyer_les_restes(age_heures=None):
    """Efface les envois interrompus. Rend le nombre de dossiers retirés.

    Un navigateur fermé au milieu d'un envoi laisse ses morceaux sur le
    disque. Sans ce ménage, ils s'accumulent — et c'est précisément le
    genre de dossier que personne ne pense à regarder avant que la
    partition ne soit pleine.
    """
    age_heures = AGE_DES_RESTES_HEURES if age_heures is None else age_heures
    limite = time.time() - age_heures * 3600
    retires = 0
    racine = _racine()
    try:
        noms = os.listdir(racine)
    except OSError:
        return 0
    for nom in noms:
        if identifiant_valide(nom) is None:
            continue
        chemin = os.path.join(racine, nom)
        try:
            if os.path.getmtime(chemin) < limite:
                shutil.rmtree(chemin, ignore_errors=True)
                retires += 1
        except OSError:
            continue
    if retires:
        journal.info('Televersements interrompus effaces : %d', retires)
    return retires
