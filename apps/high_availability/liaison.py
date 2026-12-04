"""Relier deux serveurs Orion : une clé, des identifiants, un seul geste.

CE QUI EXISTAIT, ET POURQUOI IL N'EN RESTE RIEN.

Trois mécanismes se superposaient pour faire la même chose, chacun avec ses
propres réglages et ses propres façons d'échouer :

1. UNE CONVENTION DE NOMMAGE (`cluster.py`, supprimé). On renseignait un
   domaine et un motif « serveur{n} », puis l'ERP sondait les rangs 1 à 8 en
   espérant y trouver des serveurs. Cela imposait de nommer ses machines
   d'après l'outil, interdisait deux serveurs chez deux hébergeurs aux
   domaines différents, et produisait huit requêtes réseau pour en trouver
   deux.

2. UN SECRET DANS LE `.env` (`ORION_HA_SECRET`). À poser à l'identique sur
   chaque machine, par un terminal, suivi d'un redémarrage. Sa valeur par
   défaut, « CHANGE_ME », faisait paraître le module réglé alors qu'il
   refusait tout.

3. UN ÉCHANGE DE CLÉS WIREGUARD À LA MAIN. Afficher sa clé publique sur une
   machine, la recopier sur l'autre, recommencer en sens inverse. Pour chaque
   paire de serveurs, donc n(n−1) copies.

À la place, UN geste : on copie le jeton affiché par le serveur en place, on
le colle sur le nouveau. Le jeton porte l'adresse, l'identifiant et la clé.

LA LIAISON EST SYMÉTRIQUE EN UN SEUL ALLER-RETOUR.

C'est le point de conception qui fait tout tenir. `/ha/liaison/` n'est pas une
interrogation mais un ÉCHANGE : l'appelant y dépose sa propre carte
d'identité, et reçoit celle du serveur distant en réponse. Chacun enregistre
l'autre, et les clés WireGuard se croisent au passage.

Trois défauts de l'ancien système disparaissent du même coup :

— La liaison à sens unique. Le principal joignait le secondaire, l'affichait
  « sain », mais le secondaire ne pouvait pas joindre le principal : pare-feu
  unilatéral, tunnel sortant seul, DNS interne partiel. Rien ne le signalait
  avant la bascule, où le nouveau serveur actif se découvrait incapable de
  surveiller l'ancien. Ici, un échange qui n'aboutit pas dans les deux sens
  n'aboutit pas du tout.

— L'oubli de déclarer l'autre côté. Il fallait refaire le raccordement depuis
  la seconde machine, et rien ne le rappelait.

— L'échange de clés WireGuard. Il se fait dans le même aller-retour.

Et comme la base est répliquée, un troisième serveur relié au premier reçoit
du même coup la fiche et la clé de tous les autres.
"""

import requests
from django.utils import timezone

from apps.high_availability import identite
from apps.high_availability.connection import (
    diagnose_node_connection,
    hote_du_noeud,
    normaliser_base_url,
)
from apps.high_availability.models import OrionHANode, OrionHASettings

DELAI_SECONDES = 8

# Champs d'une carte d'identité de serveur. Nommés une seule fois : les deux
# côtés de l'échange lisent la même liste, ce qui évite qu'un côté envoie un
# champ que l'autre ignore en silence.
CHAMPS_CARTE = (
    'node_id', 'nom', 'adresse', 'rang',
    'cle_wireguard', 'endpoint_wireguard',
)


class LiaisonRefusee(RuntimeError):
    """La liaison n'a pas pu être établie, et le message dit pourquoi."""


# ─── Carte d'identité de ce serveur ─────────────────────────────────────────

def adresse_locale(settings_obj=None):
    """Adresse à laquelle les autres serveurs doivent joindre celui-ci.

    Tirée de la fiche de ce serveur en base, seule source qui soit à la fois
    modifiable depuis l'interface et connue des deux côtés. Vide si ce serveur
    n'a pas encore de fiche — c'est le cas d'une installation neuve, et c'est
    précisément pourquoi la page de liaison demande cette adresse avant de
    fabriquer un jeton.
    """
    node = OrionHANode.objects.filter(node_id=identite.identifiant_local()).first()
    return (node.base_url or '').strip() if node else ''


def assurer_fiche_locale(adresse='', nom=''):
    """Crée ou complète la fiche de CE serveur, et retourne (node, cree).

    CE QUE CELA REMPLACE. `seed_default_ha_nodes`, lancée par `manage.py
    ha_seed`, créait TROIS serveurs aux identifiants figés — « orion-primary »,
    « orion-secondary-1 », « orion-secondary-2 » — dont deux n'existaient pas,
    et posait le verrou de grappe sur « orion-primary ». Trois défauts, dont le
    dernier est grave :

    1. Elle inventait des serveurs. L'exploitant héritait d'une liste de trois
       machines dont deux étaient des fictions sans adresse, à supprimer ou à
       corriger à la main.
    2. Elle ne pouvait pas être lancée depuis l'interface.
    3. Elle posait le verrou sur « orion-primary » QUEL QUE SOIT l'identifiant
       réel de la machine. Sur un serveur portant un autre identifiant — c'est-
       à-dire sur toute machine autre que la première — elle lui faisait refuser
       immédiatement toutes ses écritures, par `HAActiveNodeWriteProtection
       Middleware`, sans qu'aucun écran ne dise pourquoi.

    Ici, une seule fiche est créée : celle de la machine sur laquelle on se
    trouve, sous l'identifiant qu'elle porte réellement.

    LA MAIN N'EST PRISE QUE SI PERSONNE NE L'A. Un serveur qui rejoint une
    grappe existante ne devient pas actif en affichant une page.
    """
    moi = identite.identite_locale()
    node = OrionHANode.objects.filter(node_id=moi['node_id']).first()

    url = ''
    if adresse:
        url, _hote = normaliser_base_url(adresse)

    if node is None:
        node = OrionHANode.objects.create(
            node_id=moi['node_id'],
            name=(nom or '').strip() or moi['node_id'],
            role='primary',
            status='active',
            base_url=url,
            priority=int(moi.get('rang') or 1),
            is_enabled=True,
            is_failover_target=False,
            allow_auto_failover=False,
            role_trafic='lectures_ecritures',
        )
        cree = True
    else:
        cree = False
        champs = []
        if url and node.base_url != url:
            node.base_url = url
            champs.append('base_url')
        if nom and node.name != nom.strip():
            node.name = nom.strip()
            champs.append('name')
        if champs:
            node.save(update_fields=champs + ['updated_at'])

    if not OrionHANode.objects.filter(is_current_active=True).exists():
        from apps.high_availability.services import set_active_node
        set_active_node(node)
        node.refresh_from_db()

    return node, cree


def carte_locale(settings_obj=None):
    """Ce que ce serveur déclare de lui-même à un pair.

    La clé WireGuard est relevée si elle existe, et son absence n'est pas une
    erreur : on relie couramment deux serveurs du même réseau local, où le
    réseau privé ne sert à rien.
    """
    settings_obj = settings_obj or OrionHASettings.get_solo()
    moi = identite.identite_locale()

    node = OrionHANode.objects.filter(node_id=moi['node_id']).first()

    from apps.high_availability import mesh_service

    cle_wg = mesh_service.cle_publique_locale()
    hote = hote_du_noeud(node) if node else ''
    port = settings_obj.mesh_port or 51820

    return {
        'node_id': moi['node_id'],
        'nom': (node.name if node else '') or moi['node_id'],
        'adresse': (node.base_url if node else '') or '',
        'rang': int(moi.get('rang') or 1),
        'cle_wireguard': cle_wg,
        'endpoint_wireguard': f'{hote}:{port}' if (cle_wg and hote) else '',
    }


# ─── Échange ────────────────────────────────────────────────────────────────

def echanger(adresse, cle, settings_obj=None):
    """Dépose notre carte chez le serveur distant, et rapporte la sienne.

    Retourne (carte, detail). `carte` vaut None en cas d'échec, et `detail`
    nomme alors la cause. Aucune exception ne remonte : l'appelant affiche le
    détail dans un diagnostic, il n'a pas à l'attraper.
    """
    url, _hote = normaliser_base_url(adresse)
    if not url:
        return None, 'Adresse du serveur distant vide ou illisible.'

    try:
        reponse = requests.post(
            f'{url}/ha/liaison/',
            headers={'X-Orion-HA-Secret': cle},
            data=carte_locale(settings_obj),
            timeout=DELAI_SECONDES,
        )
    except requests.RequestException as exc:
        return None, f'Serveur distant injoignable : {exc}'

    if reponse.status_code == 403:
        return None, (
            'Le serveur distant refuse cette clé. Le jeton vient peut-être '
            "d'un autre serveur, ou la clé de la grappe a été régénérée "
            'depuis. Reprenez le jeton sur la page « Clé de liaison » du '
            'serveur en place.'
        )

    if reponse.status_code in (404, 405):
        return None, (
            "Ce serveur n'expose pas la liaison par clé : sa version est "
            'antérieure. Mettez-le à jour avant de le relier.'
        )

    if reponse.status_code != 200:
        return None, (
            f'Le serveur distant répond HTTP {reponse.status_code} à la '
            'demande de liaison.'
        )

    try:
        donnees = reponse.json()
    except ValueError:
        return None, 'Réponse du serveur distant illisible.'

    if not (donnees.get('node_id') or '').strip():
        return None, (
            "Le serveur distant ne communique pas d'identifiant : sa liaison "
            'a échoué de son côté.'
        )

    return donnees, donnees.get('detail') or 'Cartes échangées.'


def enregistrer_pair(carte, adresse_de_repli=''):
    """Crée ou met à jour la fiche d'un serveur depuis sa carte.

    NE DÉPLACE JAMAIS LA MAIN. Un serveur qu'on relie arrive « secours », sans
    trafic et sans pouvoir être promu avant qu'on le décide. C'est volontaire :
    relier une machine est un geste d'installation, pas une mise en service, et
    les deux ne se décident pas au même moment. L'ancien système raccordait
    d'emblée en cible de bascule — un serveur à peine installé, dont la
    réplication n'avait pas rattrapé son retard, devenait éligible à prendre la
    main.
    """
    node_id = (carte.get('node_id') or '').strip()
    if not node_id:
        raise LiaisonRefusee("Carte sans identifiant : rien à enregistrer.")

    if node_id == identite.identifiant_local():
        raise LiaisonRefusee(
            f'Ce jeton est celui de CE serveur ({node_id}). Collez le jeton de '
            "l'AUTRE serveur."
        )

    adresse, _hote = normaliser_base_url(
        (carte.get('adresse') or '').strip() or adresse_de_repli
    )

    try:
        rang = int(carte.get('rang') or 0)
    except (TypeError, ValueError):
        rang = 0

    defauts = {
        'base_url': adresse,
        'is_enabled': True,
        'cle_wireguard': (carte.get('cle_wireguard') or '').strip(),
        'endpoint_wireguard': (carte.get('endpoint_wireguard') or '').strip(),
        # Un serveur relié ne reçoit ni trafic ni main avant décision.
        'role_trafic': 'secours',
        'is_failover_target': False,
        'allow_auto_failover': False,
        'is_current_active': False,
        'role': 'secondary',
    }

    existant = OrionHANode.objects.filter(node_id=node_id).first()

    if existant is None:
        defauts['name'] = (carte.get('nom') or '').strip() or node_id
        # Le rang annoncé n'est repris que s'il est libre : deux serveurs
        # installés depuis le même modèle annoncent tous les deux le rang 1, et
        # les empiler là brouillerait l'ordre de préséance sans rien dire.
        defauts['priority'] = _rang_libre(rang)
        defauts['status'] = 'unknown'
    else:
        # Ni le nom ni le rang ne sont écrasés : l'exploitant les a choisis, et
        # une nouvelle liaison n'est pas une occasion de défaire ses décisions.
        # L'adresse et les clés, elles, viennent de la machine elle-même.
        for fige in ('role_trafic', 'is_failover_target', 'allow_auto_failover',
                     'is_current_active', 'role'):
            defauts.pop(fige)

    node, cree = OrionHANode.objects.update_or_create(
        node_id=node_id, defaults=defauts,
    )
    return node, cree


def _rang_libre(souhaite):
    """Rang souhaité s'il est libre, sinon le premier rang libre au-delà."""
    pris = set(
        OrionHANode.objects.values_list('priority', flat=True)
    ) | {identite.rang_local()}

    candidat = souhaite if souhaite and souhaite >= 1 else 1
    while candidat in pris:
        candidat += 1
    return candidat


def poser_pair_wireguard(node, settings_obj=None):
    """Déclare le serveur comme pair WireGuard, depuis sa carte.

    Retourne (ok, detail). Un échec n'annule PAS la liaison : deux serveurs du
    même réseau local n'ont aucun besoin de réseau privé, et WireGuard n'est
    pas forcément installé. Le détail est rapporté tel quel pour que
    l'exploitant sache ce qui reste à faire s'il en a besoin.
    """
    if not node.cle_wireguard:
        return False, (
            "Ce serveur ne communique pas de clé WireGuard : son réseau privé "
            "n'est pas initialisé. Sans lui, la réplication MySQL voyagerait "
            'en clair — à n\'ignorer que sur un réseau local de confiance.'
        )

    from apps.high_availability import mesh_service

    if not mesh_service.cle_publique_locale():
        return False, (
            "Le réseau privé de CE serveur n'est pas initialisé : rien à "
            'échanger. Initialisez-le depuis la page « Réseau privé », puis '
            'relancez la liaison.'
        )

    return mesh_service.ajouter_pair(
        node.priority, node.cle_wireguard, node.endpoint_wireguard or '',
    )


# ─── Les deux gestes offerts à l'exploitant ─────────────────────────────────

def relier(adresse, node_id, cle, settings_obj=None, poser_reseau_prive=True):
    """Relie un serveur à CELUI-CI, depuis les valeurs d'un jeton.

    Retourne un compte rendu : `ok`, `node`, `etapes` (le diagnostic),
    `reseau_prive` et `detail`. Le diagnostic est refait ici même, à
    l'enregistrement : un résultat affiché depuis plusieurs minutes ne prouve
    plus rien, et un serveur peut être tombé entre-temps.
    """
    settings_obj = settings_obj or OrionHASettings.get_solo()

    # L'ADRESSE DE CE SERVEUR-CI EST EXIGÉE AVANT D'ÉCHANGER.
    #
    # Elle part dans notre carte, et c'est par elle que le serveur distant
    # nous joindra ensuite. Sans elle, l'échange réussit et produit une
    # liaison À MOITIÉ AVEUGLE : nous surveillons l'autre, l'autre ne nous
    # surveille pas, puisqu'il enregistre une fiche sans adresse. Le défaut
    # ne se voit qu'à la bascule — exactement celui que l'échange symétrique
    # existe pour fermer.
    if not adresse_locale(settings_obj):
        return {
            'ok': False, 'node': None, 'diagnostic': None,
            'reseau_prive': None, 'cree': False,
            'detail': (
                "Renseignez d'abord l'adresse publique de CE serveur, en haut "
                'de cette page. Elle part dans la liaison : sans elle, le '
                'serveur distant vous enregistrerait sans savoir où vous '
                'joindre, et ne pourrait pas vous surveiller.'
            ),
        }

    diagnostic = diagnose_node_connection(adresse, cle=cle)
    compte_rendu = {
        'ok': False, 'node': None, 'diagnostic': diagnostic,
        'reseau_prive': None, 'detail': '', 'cree': False,
    }

    if not diagnostic['identity_ok']:
        compte_rendu['detail'] = (
            "Liaison refusée : le serveur n'a pas pu être identifié de manière "
            'fiable. Corrigez les points signalés, puis retestez.'
        )
        return compte_rendu

    releve = (diagnostic.get('node_id') or '').strip()
    attendu = (node_id or '').strip()
    if attendu and releve and attendu != releve:
        # Le jeton et la machine ne s'accordent pas. Refusé, et non corrigé en
        # silence : le cas se produit quand on a collé le jeton d'un serveur en
        # visant l'adresse d'un autre, et enregistrer la machine réellement
        # joignable sous l'identité annoncée créerait deux fiches pour une seule
        # machine — exactement ce que la protection en écriture ne sait pas
        # démêler.
        compte_rendu['detail'] = (
            f'Le jeton annonce « {attendu} », mais cette adresse répond sous '
            f'« {releve} ». Le jeton et l\'adresse ne désignent pas le même '
            'serveur.'
        )
        return compte_rendu

    carte, detail = echanger(adresse, cle, settings_obj)
    if carte is None:
        compte_rendu['detail'] = (
            f'Liaison refusée : {detail} La fiche n\'a pas été enregistrée — '
            "une liaison qui ne vaut que dans un sens ne se découvrirait qu'au "
            'moment de la bascule.'
        )
        return compte_rendu

    try:
        node, cree = enregistrer_pair(carte, adresse_de_repli=adresse)
    except LiaisonRefusee as exc:
        compte_rendu['detail'] = str(exc)
        return compte_rendu

    if diagnostic.get('payload'):
        from apps.high_availability.services import update_node_from_health
        update_node_from_health(node, diagnostic['payload'])

    compte_rendu.update({'ok': True, 'node': node, 'cree': cree})

    if poser_reseau_prive:
        ok_wg, sortie_wg = poser_pair_wireguard(node, settings_obj)
        compte_rendu['reseau_prive'] = {'ok': ok_wg, 'detail': sortie_wg}

    compte_rendu['detail'] = (
        f'Serveur « {node.name} » relié sous l\'identifiant {node.node_id}. '
        'Il est en secours : il ne reçoit aucun trafic et ne peut pas prendre '
        'la main avant que vous le décidiez.'
    )
    return compte_rendu


def rejoindre(adresse, node_id, cle, settings_obj=None):
    """Fait de CE serveur un membre de la grappe désignée par le jeton.

    C'est l'unique moment où une clé de grappe se transporte à la main. Après
    quoi la réplication la diffuse, et un troisième serveur se relie à
    n'importe lequel des deux.

    L'ORDRE DES DEUX ÉCRITURES COMPTE. La clé est adoptée AVANT l'échange,
    parce que l'échange s'authentifie avec elle. Si l'échange échoue, elle est
    REMISE à sa valeur précédente : une clé adoptée pour une grappe qu'on n'a
    pas réussi à joindre couperait ce serveur de celle à laquelle il
    appartenait, sans l'avoir relié à la nouvelle.
    """
    settings_obj = settings_obj or OrionHASettings.get_solo()
    cle = (cle or '').strip()

    if not cle:
        raise LiaisonRefusee('Le jeton ne porte pas de clé de grappe.')

    ancienne = settings_obj.cle_grappe
    if cle == ancienne:
        # Déjà dans la grappe : on ne réécrit pas la clé, et la date de pose
        # garde son sens.
        compte_rendu = relier(adresse, node_id, cle, settings_obj)
        compte_rendu['cle_changee'] = False
        return compte_rendu

    settings_obj.poser_cle(cle)
    compte_rendu = relier(adresse, node_id, cle, settings_obj)

    if not compte_rendu['ok']:
        settings_obj.poser_cle(ancienne)
        compte_rendu['cle_changee'] = False
        compte_rendu['detail'] += (
            ' La clé de ce serveur a été remise comme elle était : adopter la '
            "clé d'une grappe qu'on ne joint pas l'aurait coupé de la sienne."
        )
        return compte_rendu

    compte_rendu['cle_changee'] = True
    compte_rendu['detail'] += (
        " Ce serveur a adopté la clé de la grappe : les suivants peuvent "
        'désormais être reliés depuis l\'un ou l\'autre.'
    )
    return compte_rendu


# ─── Jeton de ce serveur ────────────────────────────────────────────────────

def jeton_local(settings_obj=None, adresse=''):
    """Jeton à copier depuis ce serveur vers un autre.

    `adresse` permet de fabriquer le jeton avant que ce serveur ait sa fiche :
    c'est le cas d'une installation neuve, et la page la demande alors.
    """
    from apps.high_availability.jeton import fabriquer_jeton

    settings_obj = settings_obj or OrionHASettings.get_solo()
    adresse = (adresse or '').strip() or adresse_locale(settings_obj)

    if not adresse:
        return '', (
            "Ce serveur ne sait pas à quelle adresse les autres le joignent. "
            'Renseignez-la ci-dessous : elle entre dans le jeton, et un jeton '
            'sans adresse ne sert à rien.'
        )

    url, _hote = normaliser_base_url(adresse)
    return fabriquer_jeton(url, identite.identifiant_local(), settings_obj.cle_grappe), ''


def etat_des_liaisons():
    """Résumé par serveur relié : joint-on, et depuis quand.

    Alimente la page de liaison. Volontairement en lecture seule et sans appel
    réseau : la page doit s'afficher même quand un serveur est tombé, et
    c'est le balayage de santé qui tient ces valeurs à jour.
    """
    maintenant = timezone.now()
    lignes = []
    for node in OrionHANode.objects.all().order_by('priority'):
        age = node.heartbeat_age_seconds
        lignes.append({
            'node': node,
            'est_ce_serveur': node.node_id == identite.identifiant_local(),
            'age_battement': age,
            'joignable': age is not None and age <= 120,
            'reseau_prive': bool(node.cle_wireguard),
        })
    return {'lignes': lignes, 'releve_le': maintenant}
