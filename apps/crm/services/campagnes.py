# -*- coding: utf-8 -*-
"""Envoyer une campagne commerciale : destinataires, jeton de refus, paquets.

**CE MODULE NE DÉCIDE PAS QUAND ENVOYER.** C'est `apps/crm/tasks.py`
qui choisit les campagnes dues ; ici on sait seulement *à qui* et *comment*.
Les séparer permet d'essayer un envoi depuis l'écran sans toucher à
l'ordonnanceur.

**LE JETON DE DÉSABONNEMENT.** Chaque courriel porte un lien qui retire son
destinataire, sans compte et sans mot de passe. Le jeton est signé par
`django.core.signing` — donc par `SECRET_KEY` — et porte l'entreprise et
l'adresse. Trois propriétés en découlent, et chacune compte :

* **Il ne se forge pas.** Sans la signature, l'adresse du lien suffirait à
  désabonner n'importe qui : il suffirait d'essayer des adresses.
* **Il ne révèle rien.** Le jeton ne dit pas si l'adresse a un compte ni si
  elle existe ; la page de retour répond la même chose dans tous les cas.
* **Il n'expire pas.** Un lien de désabonnement doit marcher sur un courriel
  retrouvé un an plus tard — c'est la loi, et c'est aussi ce qui évite
  qu'un destinataire excédé signale le message comme indésirable faute de
  pouvoir partir.

**CE QUI A CHANGÉ, ET POURQUOI LA RAISON D'ORIGINE TIENT TOUJOURS.** Ce
module n'envoyait que du texte brut, et la raison était juste : un corps
*écrit en HTML par l'exploitant* et envoyé tel quel serait une injection
dans le courriel de ses propres clients.

Depuis la charte des courriels, une campagne peut porter des **blocs** —
`{'type': 'titre', 'texte': '…'}` — et part alors en deux versions, HTML et
texte. L'injection reste impossible parce que **l'exploitant ne saisit
jamais de HTML** : il saisit des valeurs, et `apps/core/mail_charte.py`
fabrique le HTML en échappant chacune. La différence n'est pas une
tolérance nouvelle, c'est un changement de qui écrit les balises.

Sans blocs, l'envoi est inchangé : texte seul, par le même appel
qu'auparavant.
"""

import logging

from django.conf import settings
from django.core import signing
from django.core.mail import EmailMultiAlternatives, send_mail
from django.urls import reverse
from django.utils import timezone

journal = logging.getLogger('orion')

#: Le sel de la signature. Nommé pour cet usage : un jeton de
#: désabonnement ne doit pas pouvoir servir ailleurs, même signé par la
#: même clef.
SEL = 'orion.crm.desabonnement'


# ═══════════════════════════════════════════════════════════════════════════
#  Le jeton de désabonnement
# ═══════════════════════════════════════════════════════════════════════════

def jeton_de_desabonnement(company_id, email):
    """Un jeton signé pour cette entreprise et cette adresse."""
    return signing.dumps(
        {'c': int(company_id), 'e': (email or '').strip().lower()},
        salt=SEL)


def lire_un_jeton(jeton):
    """Rend `(company_id, email)`, ou `(None, None)` si le jeton ne vaut rien.

    AUCUNE EXCEPTION NE SORT. Cette fonction sert une page publique : un
    jeton tronqué par un client de messagerie qui coupe les longues URL
    doit donner une page polie, pas une erreur 500.
    """
    try:
        charge = signing.loads(str(jeton or ''), salt=SEL)
        return int(charge['c']), str(charge['e']).strip().lower()
    except Exception:
        return None, None


def url_de_desabonnement(company_id, email, request=None, base_url=''):
    """L'adresse complète du lien de refus.

    ABSOLUE, et il faut qu'elle le soit : un courriel se lit ailleurs que
    dans l'ERP, où un chemin relatif ne mène nulle part. Sans `request` —
    un envoi par la tâche de fond, le cas normal — on emploie le premier
    hôte admis.
    """
    chemin = reverse('crm_desabonnement:retirer',
                     kwargs={'jeton': jeton_de_desabonnement(company_id, email)})
    if request is not None:
        return request.build_absolute_uri(chemin)

    base = (base_url or '').rstrip('/')
    if base:
        return '%s%s' % (base, chemin)

    hotes = [h for h in getattr(settings, 'ALLOWED_HOSTS', []) if h != '*']
    if hotes:
        return 'https://%s%s' % (hotes[0], chemin)
    return chemin


def est_desabonne(company_id, email):
    from apps.crm.models import DesabonnementEmail

    return DesabonnementEmail.objects.filter(
        company_id=company_id, email__iexact=(email or '').strip()).exists()


def desabonner(company, email, motif='lien', campagne_source=''):
    """Retire une adresse. Idempotent : un second clic ne change rien.

    `get_or_create` et non `create` : un destinataire qui reclique sur son
    lien — ou dont le client de messagerie précharge les URL, ce que font
    plusieurs — ne doit pas provoquer une erreur d'unicité.
    """
    from apps.crm.models import DesabonnementEmail

    adresse = (email or '').strip().lower()
    if not adresse:
        return None
    objet, _cree = DesabonnementEmail.objects.get_or_create(
        company=company, email=adresse,
        defaults={'motif': motif, 'campagne_source': campagne_source[:180]},
    )
    return objet


# ═══════════════════════════════════════════════════════════════════════════
#  Les destinataires
# ═══════════════════════════════════════════════════════════════════════════

def destinataires(campagne):
    """Les `(email, nom affiché, prénom)` que cette campagne doit atteindre.

    **BORNÉ À L'ENTREPRISE DE LA CAMPAGNE**, et c'est la première chose que
    ce dépôt vérifie depuis ses audits : une campagne qui écrirait aux
    clients d'un autre locataire serait une fuite de fichier client, et de
    la prospection au nom de quelqu'un d'autre.

    **LES DÉSABONNÉS SONT RETIRÉS ICI**, en une seule requête, et non
    testés un par un dans la boucle d'envoi : la liste rendue est donc déjà
    propre, et un appelant qui l'oublierait ne pourrait pas écrire à
    quelqu'un qui a refusé.

    **LES ADRESSES SONT DÉDOUBLONNÉES.** Deux fiches clients partagent
    souvent l'adresse du même gérant ; lui écrire deux fois le même jour est
    le plus sûr moyen d'être signalé comme indésirable.
    """
    from apps.crm.models import Customer, DesabonnementEmail, Prospect

    refus = set(
        DesabonnementEmail.objects
        .filter(company=campagne.company)
        .values_list('email', flat=True))

    lignes = []
    if campagne.cible == 'prospects':
        qs = Prospect.objects.filter(company=campagne.company)
        qs = qs.exclude(email='').values_list('email', 'name', 'contact_name')
    else:
        qs = Customer.objects.filter(company=campagne.company)
        if campagne.cible == 'clients_actifs':
            qs = qs.filter(is_active=True)
        qs = qs.exclude(email='').values_list('email', 'name', 'contact_name')

    vues = set()
    for email, nom, contact in qs:
        adresse = (email or '').strip().lower()
        if not adresse or adresse in refus or adresse in vues:
            continue
        vues.add(adresse)
        prenom = (contact or '').strip().split(' ')[0] if contact else ''
        lignes.append((adresse, (nom or '').strip(), prenom))
    return lignes


# ═══════════════════════════════════════════════════════════════════════════
#  Composer et envoyer
# ═══════════════════════════════════════════════════════════════════════════

#: Les champs d'un bloc qui portent du texte visible, donc susceptibles de
#: contenir « {prenom} ». `url` n'y est PAS : substituer dans une adresse
#: permettrait de fabriquer une destination à partir du nom d'un client.
CHAMPS_PERSONNALISABLES = ('texte', 'alt')


def personnaliser(texte, campagne, nom, prenom):
    """Remplace les trois marqueurs nommés dans un texte.

    **`str.replace` ET NON `str.format`.** Un corps saisi par l'exploitant
    contient tôt ou tard une accolade — un prix « {remise} », un extrait de
    code, une émoticône mal placée — et `format` lèverait `KeyError` ou
    `IndexError` au milieu d'un envoi, pour un texte parfaitement
    légitime. On remplace trois marqueurs nommés, et rien d'autre.
    """
    sortie = texte or ''
    for marqueur, valeur in (
            ('{prenom}', prenom or ''),
            ('{nom}', nom or ''),
            ('{entreprise}', campagne.company.name),
    ):
        sortie = sortie.replace(marqueur, valeur)
    return sortie


def blocs_personnalises(campagne, nom, prenom, url_refus):
    """Les blocs de la campagne, marqueurs remplacés et mention ajoutée.

    **LA MENTION LÉGALE EST AJOUTÉE ICI AUSSI**, comme pour la version
    texte, et pour la même raison : un bloc de pied de page qu'il faudrait
    penser à composer soi-même manquerait un jour, et ce jour-là le message
    est illégal.

    Les valeurs insérées ne sont PAS échappées ici. Elles le seront par
    `mail_charte`, qui fabrique le HTML ; échapper deux fois afficherait
    « Dupont &amp; Fils » au destinataire.
    """
    sortie = []
    for bloc in (campagne.blocs or []):
        if not isinstance(bloc, dict):
            continue
        copie = dict(bloc)
        for champ in CHAMPS_PERSONNALISABLES:
            if isinstance(copie.get(champ), str):
                copie[champ] = personnaliser(copie[champ], campagne, nom, prenom)
        if isinstance(copie.get('lignes'), list):
            copie['lignes'] = [
                personnaliser(ligne, campagne, nom, prenom)
                for ligne in copie['lignes'] if isinstance(ligne, str)]
        sortie.append(copie)

    sortie.append({'type': 'separateur'})
    sortie.append({'type': 'paragraphe', 'texte':
                   '%s vous écrit à cette adresse parce que vous êtes en '
                   'relation commerciale avec elle.' % campagne.company.name})
    return sortie


def composer_en_deux_versions(campagne, nom, prenom, url_refus):
    """Rend `(html, texte)` à partir des blocs, ou `(None, None)` sans blocs.

    DEUX VERSIONS, PAS UNE. Un courriel HTML sans équivalent texte est noté
    comme indésirable par la plupart des filtres, et c'est la seule version
    que lisent les destinataires qui bloquent l'affichage HTML — ce que font
    par défaut plusieurs messageries d'entreprise.
    """
    if not (campagne.blocs or []):
        return None, None

    from apps.core import mail_charte

    charte = mail_charte.charte_de(campagne.company)
    blocs = blocs_personnalises(campagne, nom, prenom, url_refus)
    html = mail_charte.rendre_html(
        charte, blocs, lien_desabonnement=url_refus,
        titre_document=campagne.objet)
    texte = mail_charte.rendre_texte(
        charte, blocs, lien_desabonnement=url_refus)
    return html, texte


def composer(campagne, nom, prenom, url_refus):
    """Le corps du message texte pour ce destinataire."""
    corps = personnaliser(campagne.corps, campagne, nom, prenom)

    # LE PIED DE PAGE EST AJOUTÉ ICI, PAS LAISSÉ À L'EXPLOITANT.
    #
    # Un lien de désabonnement qu'il faudrait penser à coller soi-même
    # manquerait un jour — et ce jour-là le message est illégal et le
    # domaine se fait signaler. Il est donc apposé par le code, à chaque
    # message, sans qu'on puisse l'oublier.
    return (
        '%s\n\n'
        '— — —\n'
        '%s vous écrit à cette adresse parce que vous êtes en relation '
        'commerciale avec elle.\n'
        'Pour ne plus recevoir ces messages : %s\n'
        % (corps.rstrip(), campagne.company.name, url_refus)
    )


def envoyer_a_un_destinataire(campagne, email, nom, prenom, base_url=''):
    """Envoie un message. Rend `(parti, motif)`.

    `fail_silently=False`, et l'exception est rattrapée ici pour être
    **écrite dans le journal de la campagne**. C'est le défaut que ce dépôt
    a corrigé partout ailleurs : un envoi silencieusement perdu laisse
    l'écran annoncer un succès que personne n'a reçu.
    """
    url_refus = url_de_desabonnement(campagne.company_id, email,
                                     base_url=base_url)
    html, texte = composer_en_deux_versions(campagne, nom, prenom, url_refus)

    try:
        if html is None:
            # SANS BLOCS, RIEN NE CHANGE. Les campagnes composées avant la
            # charte partent toujours en texte seul, par le même appel
            # qu'auparavant — une campagne enregistrée hier ne doit pas
            # changer d'apparence parce que le code a évolué.
            envoyes = send_mail(
                subject=campagne.objet,
                message=composer(campagne, nom, prenom, url_refus),
                from_email=getattr(settings, 'DEFAULT_FROM_EMAIL', None),
                recipient_list=[email],
                fail_silently=False,
            )
        else:
            message = EmailMultiAlternatives(
                subject=campagne.objet,
                body=texte,
                from_email=getattr(settings, 'DEFAULT_FROM_EMAIL', None),
                to=[email],
            )
            message.attach_alternative(html, 'text/html')
            envoyes = message.send(fail_silently=False)
    except Exception as exc:
        return False, '%s: %s' % (type(exc).__name__, exc)

    if not envoyes:
        return False, 'le serveur de courriel n’a accepté aucun destinataire'
    return True, ''


def envoyer_un_paquet(campagne, limite=None, base_url=''):
    """Envoie le prochain paquet de cette campagne. Rend un compte rendu.

    **ON AVANCE PAR PAQUETS**, et le journal dit où on en est. Un envoi en
    masse d'un seul coup fait traiter le serveur SMTP comme une source
    d'indésirables, et une coupure au milieu laisserait l'exploitant sans
    savoir qui a reçu quoi.

    **LES DÉJÀ-SERVIS SONT EXCLUS PAR LE JOURNAL**, pas par un compteur :
    un compteur se désynchronise, une ligne par destinataire ne mentit pas.
    C'est ce qui rend la reprise sûre après une coupure.
    """
    from apps.crm.models import TAILLE_DE_PAQUET, EnvoiDeCampagne

    limite = limite or TAILLE_DE_PAQUET

    deja = set(EnvoiDeCampagne.objects
               .filter(campagne=campagne, succes=True)
               .values_list('email', flat=True))

    restants = [ligne for ligne in destinataires(campagne)
                if ligne[0] not in deja]

    partis, echoues = 0, 0
    for email, nom, prenom in restants[:limite]:
        parti, motif = envoyer_a_un_destinataire(
            campagne, email, nom, prenom, base_url=base_url)
        EnvoiDeCampagne.objects.create(
            campagne=campagne, email=email, nom_affiche=nom,
            succes=parti, motif=motif[:2000])
        if parti:
            partis += 1
        else:
            echoues += 1
            journal.info('Campagne %s : echec vers %s (%s)',
                         campagne.pk, email, motif[:120])

    campagne.envois_reussis += partis
    campagne.envois_echoues += echoues
    campagne.dernier_envoi = timezone.now()
    campagne.save(update_fields=['envois_reussis', 'envois_echoues',
                                 'dernier_envoi', 'modifiee_le'])

    return {
        'partis': partis,
        'echoues': echoues,
        'restants': max(len(restants) - limite, 0),
        'termine': len(restants) <= limite,
    }
