"""Répartition de charge : qui sert le trafic, et dans quelle proportion.

L'ERP EST CE QU'ON RÉPARTIT ; IL NE PEUT PAS SE RÉPARTIR LUI-MÊME.

C'est l'évidence qui gouverne tout ce module. Orion ne voit pas les requêtes
qui ne lui parviennent pas : la décision d'envoyer un visiteur vers tel
serveur se prend forcément EN AMONT de lui. Ce module ne répartit donc rien —
il tient la décision de l'exploitant, et la pousse vers les deux seuls
endroits où elle peut s'appliquer.

DEUX LEVIERS, QUI NE FONT PAS LA MÊME CHOSE.

    DNS (Cloudflare)   Plusieurs enregistrements pour un même nom. Le
                       résolveur en choisit un. Assure la DISPONIBILITÉ : un
                       serveur tombé quitte le tour. Mais le DNS ne sait pas
                       exprimer de poids — trois serveurs donnent trois parts
                       égales, un point. Et un résolveur garde sa réponse en
                       cache le temps du TTL : le retrait d'un serveur mort
                       n'est jamais instantané.

    nginx (upstream)   Applique les POIDS pour de vrai, sait tester la santé
                       activement et coller un visiteur à son serveur. Mais
                       le serveur qui porte ce bloc devient le point de
                       passage de TOUT le trafic : s'il tombe, les autres ne
                       servent plus à rien.

C'est pourquoi les deux sont offerts séparément, et pourquoi les deux
ensemble sont le bon réglage : le DNS écarte les serveurs morts et répartit
entre les serveurs de tête, nginx distribue derrière selon les poids.

LA SANTÉ PRIME SUR LA VOLONTÉ.

Un serveur que l'exploitant a mis dans la rotation mais que la surveillance
voit tomber est RETIRÉ du tour. Sans cela, une part connue de vos visiteurs
reçoit des erreurs — et c'est la panne la plus pénible à diagnostiquer,
puisque l'ERP paraît fonctionner : il fonctionne, mais seulement pour deux
visiteurs sur trois.

Les deux questions restent néanmoins SÉPARÉES dans le code, et
`membres_de_la_rotation` dit pour chaque serveur laquelle des deux l'écarte.
Les confondre produisait des tableaux où l'on ne savait pas si un serveur
était absent parce qu'on l'avait voulu ou parce qu'il était tombé.
"""

from apps.high_availability import identite
from apps.high_availability.liaison import hote_du_noeud
from apps.high_availability.models import OrionHANode, OrionHASettings

# États de santé qu'on accepte de laisser dans la rotation. « warning » y
# figure volontairement : un serveur dont la réplication a pris du retard
# sert parfaitement des lectures, et l'écarter au premier avertissement
# reporterait toute la charge sur les autres pour un défaut bénin.
SANTE_ACCEPTABLE = ('healthy', 'active', 'passive', 'warning')


def _motif_exclusion(node, settings_obj):
    """Pourquoi ce serveur ne sert pas de trafic, ou '' s'il en sert.

    Nomme UNE cause, dans l'ordre où l'exploitant peut y remédier : d'abord
    ce qu'il a décidé lui-même, ensuite ce que la machine lui impose. C'est le
    bon ordre, parce qu'un serveur « hors rotation » qui serait aussi tombé
    n'a pas à être signalé comme en panne — on ne l'attendait pas.
    """
    if not node.is_enabled:
        return 'Retiré de la grappe.'

    if node.role_trafic == 'hors_rotation':
        return 'Hors rotation, par réglage.'

    if node.role_trafic == 'secours':
        return 'En secours : ne sert du trafic qu\'après une bascule.'

    if not node.base_url:
        return (
            "Aucune adresse enregistrée : impossible de l'inscrire au tour."
        )

    if not node.poids_repartition:
        return 'Poids nul : équivaut à être hors rotation.'

    # La santé passe en dernier, et seulement si le retrait automatique est
    # demandé. Décoché, un serveur tombé reste dans le tour — ce que la page
    # signale comme un risque assumé.
    if settings_obj.repartition_retrait_auto:
        if node.status not in SANTE_ACCEPTABLE:
            return f'Écarté par la surveillance : état « {node.status} ».'

        # CE SERVEUR-CI N'EST JAMAIS ÉCARTÉ POUR ABSENCE DE SIGNE DE VIE.
        #
        # Il n'en a pas, et il n'en aura jamais : rien ne sonde une machine
        # depuis elle-même, et `last_heartbeat_at` reste donc vide sur sa
        # propre fiche. Or `is_stale` rend True quand ce champ est vide.
        #
        # Sans cette exemption, le serveur qui sert la page qu'on est en train
        # de lire se retire de sa propre rotation. Sur une installation à un
        # seul serveur, la rotation devient vide et la publication DNS est
        # refusée — pour la seule machine dont on sait avec certitude qu'elle
        # fonctionne, puisqu'elle vient de répondre.
        if node.node_id != identite.identifiant_local() and node.is_stale:
            age = node.heartbeat_age_seconds
            return (
                'Écarté par la surveillance : aucun signe de vie '
                + (f'depuis {age} s.' if age is not None else 'jamais reçu.')
            )

    return ''


def membres_de_la_rotation(settings_obj=None):
    """Tableau complet : chaque serveur, son poids, sa part, son sort.

    Retourne toujours TOUS les serveurs, y compris les exclus, chacun avec le
    motif de son exclusion. Un tableau qui n'afficherait que les membres
    laisserait sans réponse la seule question qu'on se pose en le consultant :
    pourquoi tel serveur n'y est pas.

    Les parts sont calculées sur les SEULS membres retenus. C'est le calcul
    juste : la part d'un serveur dépend de qui sert réellement à côté de lui,
    pas de qui existe.
    """
    settings_obj = settings_obj or OrionHASettings.get_solo()
    moi = identite.identifiant_local()

    lignes = []
    for node in OrionHANode.objects.all().order_by('priority', 'name'):
        motif = _motif_exclusion(node, settings_obj)
        lignes.append({
            'node': node,
            'est_ce_serveur': node.node_id == moi,
            'dans_la_rotation': not motif,
            'motif': motif,
            'poids': node.poids_repartition if not motif else 0,
            'part': 0.0,
            'hote': hote_du_noeud(node),
            'lectures_seules': node.role_trafic == 'lectures_seules',
        })

    retenus = [l for l in lignes if l['dans_la_rotation']]

    # Le tourniquet IGNORE les poids, puisque c'est sa définition. Les
    # afficher pondérés alors qu'ils ne s'appliquent pas serait un mensonge
    # d'interface — et le genre qui coûte une demi-journée à qui règle des
    # poids sans effet.
    if settings_obj.repartition_strategie == 'tourniquet':
        for ligne in retenus:
            ligne['part'] = 100.0 / len(retenus) if retenus else 0.0
        return {'lignes': lignes, 'retenus': retenus,
                'poids_total': len(retenus), 'poids_appliques': False}

    total = sum(l['poids'] for l in retenus)
    for ligne in retenus:
        ligne['part'] = (ligne['poids'] * 100.0 / total) if total else 0.0

    return {'lignes': lignes, 'retenus': retenus,
            'poids_total': total, 'poids_appliques': True}


def avertissements(settings_obj=None):
    """Défauts de réglage à signaler sans bloquer.

    Chacun de ces cas produit une répartition qui s'affiche comme réglée et
    ne fait pas ce qu'on croit. Ils sont donc nommés sur la page plutôt que
    laissés à découvrir en production.
    """
    settings_obj = settings_obj or OrionHASettings.get_solo()
    tableau = membres_de_la_rotation(settings_obj)
    retenus = tableau['retenus']
    avis = []

    if not settings_obj.repartition_active:
        avis.append(
            "La répartition est à l'arrêt : tout le trafic va au seul serveur "
            'actif. Les réglages ci-dessous sont enregistrés mais ne '
            "s'appliquent pas."
        )
        return avis

    if not retenus:
        avis.append(
            'Aucun serveur ne sert de trafic. La répartition est active mais '
            "n'a personne à qui s'appliquer : donnez à au moins un serveur le "
            'rôle « Lectures et écritures ».'
        )

    if len(retenus) == 1:
        avis.append(
            "Un seul serveur dans la rotation : il n'y a rien à répartir. "
            'Mettez-en au moins un second.'
        )

    if not (settings_obj.repartition_dns_active or settings_obj.repartition_nginx_active):
        avis.append(
            'Ni le DNS ni nginx ne sont activés : la répartition est réglée '
            'mais aucun levier ne la met en œuvre. Choisissez au moins un des '
            'deux ci-dessous.'
        )

    if settings_obj.repartition_dns_active and not settings_obj.repartition_dns_nom:
        avis.append(
            'La répartition par DNS est activée sans nom à faire tourner : '
            "renseignez-le, sinon rien ne sera publié."
        )

    if (settings_obj.repartition_dns_active
            and not settings_obj.repartition_nginx_active
            and tableau['poids_appliques']
            and len({l['poids'] for l in retenus}) > 1):
        avis.append(
            'Des poids différents sont réglés, mais seul le DNS est actif : '
            'le DNS ne sait pas les exprimer et servira des parts ÉGALES. '
            'Activez nginx pour que les poids comptent.'
        )

    if not settings_obj.repartition_retrait_auto:
        avis.append(
            "Le retrait automatique est désactivé : un serveur en panne "
            'restera dans le tour, et une part connue de vos visiteurs '
            'recevra des erreurs.'
        )

    sans_ecriture = [
        l for l in retenus if l['node'].role_trafic == 'lectures_ecritures'
    ]
    if retenus and not sans_ecriture:
        avis.append(
            'Tous les serveurs de la rotation sont en lectures seules : '
            'aucun formulaire ne pourra être enregistré. Il faut au moins un '
            'serveur en « Lectures et écritures ».'
        )

    if settings_obj.repartition_strategie != 'ip_collante':
        avis.append(
            "Les visiteurs changent de serveur d'une requête à l'autre : "
            'leur session doit donc être partagée entre serveurs (Redis '
            'commun). Si elle ne l\'est pas, ils seront déconnectés au '
            'hasard — choisissez « Par client ».'
        )

    return avis


# ─── nginx : le bloc « upstream » ────────────────────────────────────────────

# Correspondance entre la règle choisie et la directive nginx qui la réalise.
# « poids » n'a pas de directive : c'est le comportement par défaut de nginx
# dès lors que les serveurs portent un `weight=`.
DIRECTIVE_NGINX = {
    'poids': '',
    'tourniquet': '',
    'moindre_charge': '    least_conn;',
    'ip_collante': '    ip_hash;',
}


def config_nginx(settings_obj=None, nom_amont='orion_repartition'):
    """Le bloc de configuration nginx correspondant aux réglages.

    Rendu sous forme de texte, pour être relu avant d'être posé. C'est
    délibéré : ce bloc détourne le trafic de production, et le voir avant de
    l'appliquer est le minimum.

    Les serveurs en LECTURES SEULES ne figurent pas dans l'amont principal.
    Un POST qui y arriverait recevrait un refus de la protection en écriture —
    un panier perdu, un devis non enregistré. Les en-voyer là demanderait de
    séparer les routes de lecture des routes d'écriture, ce que nginx ne peut
    pas deviner : le bloc les déclare donc dans un amont séparé, commenté,
    que l'exploitant branche s'il sait quelles routes y envoyer.
    """
    settings_obj = settings_obj or OrionHASettings.get_solo()
    tableau = membres_de_la_rotation(settings_obj)
    port = settings_obj.repartition_nginx_port or 9000

    ecrivains = [l for l in tableau['retenus'] if not l['lectures_seules']]
    lecteurs = [l for l in tableau['retenus'] if l['lectures_seules']]

    lignes = [
        '# ─────────────────────────────────────────────────────────────────',
        '# Engendré par Orion ERP — Haute disponibilité › Répartition.',
        '# Toute modification à la main sera écrasée au prochain envoi.',
        f'# Règle : {settings_obj.get_repartition_strategie_display()}',
        '# ─────────────────────────────────────────────────────────────────',
        '',
        f'upstream {nom_amont} {{',
    ]

    directive = DIRECTIVE_NGINX.get(settings_obj.repartition_strategie, '')
    if directive:
        lignes.append(directive)

    if not ecrivains:
        lignes.append(
            '    # AUCUN serveur ne sert ce trafic : rien à répartir.'
        )
        lignes.append('    server 127.0.0.1:%d;' % port)
    else:
        for ligne in ecrivains:
            poids = (
                '' if settings_obj.repartition_strategie == 'tourniquet'
                else f' weight={ligne["poids"]}'
            )
            lignes.append(
                f'    server {ligne["hote"]}:{port}{poids} '
                f'max_fails=3 fail_timeout=15s;  # {ligne["node"].node_id}'
            )

    lignes.append('    keepalive 32;')
    lignes.append('}')

    if lecteurs:
        lignes += [
            '',
            '# Serveurs en LECTURES SEULES. Volontairement hors de l\'amont',
            '# ci-dessus : un POST qui y arriverait serait refusé par la',
            '# protection en écriture, et le visiteur perdrait sa saisie.',
            '# Branchez cet amont sur les seules routes dont vous savez',
            "# qu'elles n'écrivent rien.",
            f'upstream {nom_amont}_lecture {{',
        ]
        if directive:
            lignes.append(directive)
        for ligne in lecteurs:
            poids = (
                '' if settings_obj.repartition_strategie == 'tourniquet'
                else f' weight={ligne["poids"]}'
            )
            lignes.append(
                f'    server {ligne["hote"]}:{port}{poids} '
                f'max_fails=3 fail_timeout=15s;  # {ligne["node"].node_id}'
            )
        lignes.append('    keepalive 16;')
        lignes.append('}')

    return '\n'.join(lignes) + '\n'


def appliquer_nginx(settings_obj=None):
    """Pose le bloc sur CE serveur et recharge nginx.

    Retourne (ok, detail). Délègue au script d'exploitation, comme le réseau
    privé : écrire dans /etc/nginx et recharger le service demande root, et
    l'application tourne sous un compte sans privilège. Le script valide la
    configuration AVANT de recharger — un bloc fautif couperait le site.
    """
    settings_obj = settings_obj or OrionHASettings.get_solo()

    if not settings_obj.repartition_nginx_active:
        return False, (
            "La répartition par nginx n'est pas activée : rien n'a été posé. "
            'Cochez-la, enregistrez, puis renvoyez.'
        )

    tableau = membres_de_la_rotation(settings_obj)
    if not [l for l in tableau['retenus'] if not l['lectures_seules']]:
        return False, (
            'Aucun serveur ne sert ce trafic : poser ce bloc renverrait tous '
            'vos visiteurs vers une impasse. Donnez à au moins un serveur le '
            'rôle « Lectures et écritures ».'
        )

    from apps.high_availability import mesh_service

    return mesh_service.executer_repartition(config_nginx(settings_obj))


# ─── DNS : la rotation d'enregistrements ────────────────────────────────────

def _cible_dns(settings_obj, client):
    """Couple (zone_id, FQDN) du nom à faire tourner.

    Accepte les deux formes, comme le fait déjà la bascule : une étiquette
    seule complétée par la zone, ou un nom déjà complet.
    """
    from apps.high_availability.failover import (
        FailoverTrafficError, _zone_id_depuis_fqdn,
    )

    nom = (settings_obj.repartition_dns_nom or '').strip().strip('.').lower()
    if not nom:
        raise FailoverTrafficError(
            "Aucun nom à faire tourner n'est renseigné dans les réglages de "
            'répartition.'
        )

    zone_id = (settings_obj.cloudflare_zone_id or '').strip()

    if '.' in nom:
        return (zone_id or _zone_id_depuis_fqdn(client, nom)), nom

    if not zone_id:
        raise FailoverTrafficError(
            f'« {nom} » est une étiquette seule : renseignez aussi '
            "l'identifiant de zone Cloudflare dans les paramètres de haute "
            'disponibilité, ou saisissez le nom complet (ex. app.exemple.fr).'
        )

    zone = client.get_zone(zone_id) or {}
    nom_zone = (zone.get('name') or '').strip('.').lower()
    if not nom_zone:
        raise FailoverTrafficError(
            f'Zone Cloudflare {zone_id} introuvable : impossible de compléter '
            f'« {nom} » en nom de domaine.'
        )
    return zone_id, f'{nom}.{nom_zone}'


def plan_dns(settings_obj=None):
    """Ce que la publication ferait, sans rien faire.

    Retourne les hôtes à publier. Sert à l'affichage et au contrôle : une
    publication DNS touche le trafic de production, et on doit pouvoir lire
    ce qu'elle va écrire.
    """
    settings_obj = settings_obj or OrionHASettings.get_solo()
    tableau = membres_de_la_rotation(settings_obj)

    # Seuls les serveurs qui acceptent les ÉCRITURES entrent dans la rotation
    # DNS. Le DNS ne distingue pas une requête de lecture d'une requête
    # d'écriture : un serveur en lecture seule y recevrait des POST, et les
    # refuserait.
    return {
        'nom': (settings_obj.repartition_dns_nom or '').strip(),
        'hotes': [
            l['hote'] for l in tableau['retenus']
            if not l['lectures_seules'] and l['hote']
        ],
        'ecartes': [
            {'hote': l['hote'], 'motif': l['motif'] or 'Lectures seules.'}
            for l in tableau['lignes']
            if (l['motif'] or l['lectures_seules']) and l['hote']
        ],
    }


def appliquer_dns(settings_obj=None, executer=True):
    """Met les enregistrements Cloudflare en accord avec la rotation.

    Ajoute ceux qui manquent, retire ceux qui ne doivent plus y être, et ne
    touche pas aux autres. Retourne le compte rendu de ce qui a été fait.

    NE SUPPRIME QUE CE QU'ELLE A VOCATION À GÉRER : les enregistrements du
    nom de rotation, et eux seuls. Une publication qui nettoierait plus large
    effacerait des enregistrements posés à la main pour d'autres usages, et
    c'est irréparable sans sauvegarde de zone.

    REFUSE DE TOUT RETIRER. Si la rotation est vide, la publication s'arrête
    sans rien faire : supprimer le dernier enregistrement rendrait le nom
    insoluble, et donc le site injoignable — y compris la page qui permettrait
    de réparer.
    """
    settings_obj = settings_obj or OrionHASettings.get_solo()

    if not settings_obj.repartition_dns_active:
        return {'ok': False, 'detail': (
            "La répartition par DNS n'est pas activée : rien n'a été publié."
        ), 'ajoutes': [], 'retires': [], 'inchanges': []}

    plan = plan_dns(settings_obj)
    if not plan['hotes']:
        return {'ok': False, 'detail': (
            'Aucun serveur ne sert ce trafic : la publication est refusée. '
            'Retirer le dernier enregistrement rendrait le nom insoluble, et '
            'le site injoignable — y compris cette page.'
        ), 'ajoutes': [], 'retires': [], 'inchanges': []}

    from apps.domain_diagnostics.cloudflare import (
        CloudflareAPIError, CloudflareClient,
    )
    from apps.high_availability.failover import FailoverTrafficError

    try:
        client = CloudflareClient()
        zone_id, fqdn = _cible_dns(settings_obj, client)
        existants = client.list_dns_records(zone_id, name=fqdn)
    except (CloudflareAPIError, FailoverTrafficError) as exc:
        return {'ok': False, 'detail': f'Cloudflare : {exc}',
                'ajoutes': [], 'retires': [], 'inchanges': []}

    # Un nom de rotation ne porte que des CNAME : chaque serveur a son propre
    # sous-domaine, servi par son propre tunnel. Les enregistrements d'un
    # autre type sont laissés intacts et signalés — ils ont été posés pour
    # autre chose, et les effacer n'est pas à nous.
    cnames = {
        (r.get('content') or '').strip('.').lower(): r
        for r in existants if r.get('type') == 'CNAME'
    }
    autres = [r for r in existants if r.get('type') != 'CNAME']

    voulus = {h.strip('.').lower() for h in plan['hotes']}

    a_ajouter = sorted(voulus - set(cnames))
    a_retirer = sorted(set(cnames) - voulus)
    inchanges = sorted(voulus & set(cnames))

    if not executer:
        return {'ok': True, 'detail': 'Constat seul, rien n\'a été écrit.',
                'ajoutes': a_ajouter, 'retires': a_retirer,
                'inchanges': inchanges, 'autres': autres,
                'zone_id': zone_id, 'fqdn': fqdn, 'constat': True}

    ajoutes, retires, echecs = [], [], []

    # AJOUTS D'ABORD, RETRAITS ENSUITE. L'ordre n'est pas indifférent :
    # retirer avant d'ajouter laisse, le temps de quelques appels réseau, un
    # nom qui ne résout vers rien. Dans ce sens-là, il résout toujours vers au
    # moins un serveur valide.
    for hote in a_ajouter:
        try:
            client.create_dns_record(
                zone_id, 'CNAME', fqdn, hote,
                proxied=True, ttl=1,
            )
            ajoutes.append(hote)
        except CloudflareAPIError as exc:
            echecs.append(f'ajout de {hote} : {exc}')

    for hote in a_retirer:
        try:
            client.delete_dns_record(zone_id, cnames[hote]['id'])
            retires.append(hote)
        except CloudflareAPIError as exc:
            echecs.append(f'retrait de {hote} : {exc}')

    parts = []
    if ajoutes:
        parts.append(f'{len(ajoutes)} serveur(s) ajouté(s) au tour')
    if retires:
        parts.append(f'{len(retires)} retiré(s)')
    if inchanges:
        parts.append(f'{len(inchanges)} déjà en place')
    if not parts:
        parts.append('rien à changer')

    detail = f'{fqdn} : ' + ', '.join(parts) + '.'
    if autres:
        detail += (
            f" {len(autres)} enregistrement(s) d'un autre type que CNAME "
            'laissé(s) intact(s).'
        )
    if echecs:
        detail += ' Échecs : ' + ' ; '.join(echecs) + '.'

    return {'ok': not echecs, 'detail': detail, 'ajoutes': ajoutes,
            'retires': retires, 'inchanges': inchanges, 'autres': autres,
            'zone_id': zone_id, 'fqdn': fqdn, 'echecs': echecs}


# ─── Serveurs de secours ────────────────────────────────────────────────────

def serveurs_de_secours(settings_obj=None):
    """Ordre dans lequel les serveurs reprendraient la main, et pourquoi pas.

    Réutilise `takeover.precedence_order`, qui porte déjà cette logique et
    sait dire ce qui écarte un serveur. La page de répartition l'affiche à
    côté de la rotation parce que les deux se règlent ensemble : un serveur
    qu'on charge à 50 % et qu'on n'autorise pas à prendre la main laisse, à sa
    chute, la moitié du trafic sans destination.
    """
    from apps.high_availability.takeover import precedence_order

    settings_obj = settings_obj or OrionHASettings.get_solo()
    return precedence_order()
