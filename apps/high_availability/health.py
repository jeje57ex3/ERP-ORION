"""Points d'entrée que les serveurs d'une grappe s'adressent entre eux.

Tous s'authentifient par la clé de la grappe, présentée dans l'en-tête
`X-Orion-HA-Secret`. Cette clé vit en base — donc répliquée, donc partagée
sans intervention — là où elle vivait dans le `.env` de chaque machine.

`csrf_exempt` revient plusieurs fois ci-dessous. C'est nécessaire et sans
danger pour la même raison partout : l'appelant est un autre serveur, pas un
navigateur, et il n'a aucun cookie de session à présenter. L'autorisation
repose entièrement sur la clé, vérifiée avant toute action.
"""

from django.conf import settings
from django.db import connection
from django.http import JsonResponse, HttpResponseForbidden
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt

from apps.high_availability import identite


def _check_ha_secret(request):
    """La clé présentée est-elle celle de la grappe ?

    Une clé vide refuse tout, et c'est voulu : mieux vaut une grappe qui ne
    se parle pas et le dit qu'une grappe dont les points d'entrée sont
    ouverts. `OrionHASettings.get_solo` pose une clé dès la première lecture,
    si bien que le cas ne se présente qu'avec une base inaccessible.
    """
    from apps.high_availability.models import OrionHASettings

    attendue = OrionHASettings.get_solo().cle_grappe
    recue = request.headers.get('X-Orion-HA-Secret', '')
    if not attendue:
        return False
    # Comparaison à temps constant : le point d'entrée est public, et une
    # comparaison ordinaire laisse mesurer la longueur du préfixe correct.
    import hmac

    return hmac.compare_digest(str(recue), str(attendue))


def _check_database():
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1')
            cursor.fetchone()
        return 'ok'
    except Exception:
        return 'error'


def _replication_state():
    """Etat reel de la replication, delegue au module dedie.

    L'analyse vivait ici sous une forme sommaire et non testable : elle ne
    relevait que le retard et la lecture seule, en recopiant la double
    nomenclature MySQL 8 / MariaDB. Elle est desormais dans
    apps/high_availability/replication.py, en fonction pure, et rapporte en
    plus l'etat des fils de replication, la position dans le journal et les
    erreurs -- ce qu'il faut pour alimenter la page Replication.
    """
    from apps.high_availability.replication import lire_status_local

    try:
        return lire_status_local()
    except Exception:
        # Un bilan de sante ne doit jamais echouer a cause de la replication :
        # c'est precisement quand elle va mal qu'on a besoin du bilan.
        return {
            'is_replica': False, 'read_only': None, 'lag_seconds': None,
            'io_running': False, 'sql_running': False, 'log_file': '',
            'log_position': '', 'source_host': '', 'errors': [],
            'status': 'unknown',
        }


def _build_payload():
    db_status = _check_database()
    replication = _replication_state()

    if replication['is_replica']:
        database_role = 'replica'
    elif replication.get('read_only'):
        database_role = 'read_only'
    else:
        database_role = getattr(settings, 'ORION_NODE_ROLE', 'primary')

    moi = identite.identite_locale()

    return {
        'status': 'healthy' if db_status == 'ok' else 'down',
        'node_id': moi['node_id'],
        'role': getattr(settings, 'ORION_NODE_ROLE', 'primary'),
        'priority': int(moi.get('rang') or 1),
        'region': getattr(settings, 'ORION_NODE_REGION', 'local'),
        'database': db_status,
        'database_role': database_role,
        'read_only': replication.get('read_only'),
        'replication_lag_seconds': replication.get('lag_seconds'),
        # Detail complet, consomme par update_node_from_health pour
        # alimenter OrionHAReplicationStatus -- que rien n'ecrivait.
        'replication': replication,
        'media': 'unknown',
        'redis': 'unknown',
        'celery': 'unknown',
        'app_version': '',
        'git_commit': '',
        'timestamp': timezone.now().isoformat(),
    }


def health_view(request):
    if not _check_ha_secret(request):
        return HttpResponseForbidden('Forbidden')
    return JsonResponse(_build_payload())


@csrf_exempt
def liaison_view(request):
    """Échange de cartes d'identité entre deux serveurs, en un aller-retour.

    L'appelant dépose sa carte ; ce serveur l'enregistre et répond par la
    sienne. Chacun connaît donc l'autre à l'issue d'une seule requête, et les
    clés WireGuard se croisent au passage.

    C'EST CE POINT D'ENTRÉE QUI REND LA LIAISON SYMÉTRIQUE, et c'est ce qui
    remplace trois choses d'un coup : la validation réciproque séparée
    (`/ha/join-check/`), l'obligation de refaire le raccordement depuis la
    seconde machine, et l'échange manuel des clés WireGuard.

    L'enregistrement du pair est fait AVANT de répondre, et non après : si
    l'écriture échoue, l'appelant doit l'apprendre plutôt que recevoir une
    carte qui lui ferait croire la liaison établie des deux côtés.
    """
    if request.method != 'POST':
        return JsonResponse({'detail': 'POST attendu'}, status=405)
    if not _check_ha_secret(request):
        return HttpResponseForbidden('Forbidden')

    from apps.high_availability import liaison
    from apps.high_availability.models import OrionHASettings

    settings_obj = OrionHASettings.get_solo()

    carte_recue = {
        champ: (request.POST.get(champ) or '').strip()
        for champ in liaison.CHAMPS_CARTE
    }

    reponse = dict(liaison.carte_locale(settings_obj))

    try:
        node, cree = liaison.enregistrer_pair(carte_recue)
    except liaison.LiaisonRefusee as exc:
        # Un refus est rapporté en 200 avec son motif, et non en 4xx : le
        # motif compte plus que le code, et l'appelant l'affiche tel quel à
        # son exploitant.
        reponse['detail'] = f'Pair refusé de ce côté : {exc}'
        reponse['pair_enregistre'] = False
        return JsonResponse(reponse)

    # Le pair WireGuard est posé de ce côté aussi. L'échec n'est pas une
    # erreur de liaison : deux serveurs d'un même réseau local n'ont aucun
    # besoin de réseau privé.
    ok_wg, detail_wg = liaison.poser_pair_wireguard(node, settings_obj)

    reponse.update({
        'pair_enregistre': True,
        'pair_cree': cree,
        'reseau_prive_ok': ok_wg,
        'reseau_prive_detail': detail_wg,
        'detail': (
            f'Serveur « {node.name} » enregistré de ce côté sous '
            f'{node.node_id}.'
        ),
    })
    return JsonResponse(reponse)


def public_health_view(request):
    payload = _build_payload()
    return JsonResponse({
        'status': payload['status'],
        'node_id': payload['node_id'],
        'role': payload['role'],
    })


@csrf_exempt
def vote_view(request):
    """Accorde — ou refuse — la voix de CE serveur à un candidat.

    Ce point d'entrée est ce qui rend la bascule automatique sûre. Sans lui,
    un serveur isolé par une coupure réseau se promouvait sur sa seule vue, en
    même temps que tous les autres isolés : deux serveurs actifs, deux bases
    acceptant des écritures, et aucune réconciliation automatique possible.

    La décision elle-même vit dans election.accorder_une_voix : une voix par
    époque, persistée avant d'être annoncée.
    """
    if request.method != 'POST':
        return JsonResponse({'detail': 'POST attendu'}, status=405)
    if not _check_ha_secret(request):
        return HttpResponseForbidden('Forbidden')

    from apps.high_availability.election import accorder_une_voix
    from apps.high_availability.services import get_active_node

    # Le candidat demande une voix parce qu'il ne joint plus le principal.
    # Ce serveur-ci ne le croit pas sur parole : il regarde SA propre vue.
    # C'est ce désaccord possible qui protège une grappe saine d'un serveur
    # momentanément isolé.
    actif = get_active_node()
    primaire_injoignable = bool(
        actif is None or actif.is_stale or actif.status == 'down'
    )

    resultat = accorder_une_voix(
        epoque=request.POST.get('epoch'),
        candidat_id=request.POST.get('candidate_id'),
        primaire_injoignable=primaire_injoignable,
    )
    resultat['node_id'] = identite.identifiant_local()
    resultat['primaire_injoignable'] = primaire_injoignable
    return JsonResponse(resultat)
