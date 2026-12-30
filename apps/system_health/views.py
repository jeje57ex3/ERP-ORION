"""
apps/system_health/views.py — Section Santé du système (Super Admin, section 16).
"""
import json
import csv
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.models import User
from django.core.paginator import Paginator
from django.db.models import Count, Q, Avg
from django.http import JsonResponse, HttpResponse, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST, require_GET

from apps.private_saas.decorators import super_admin_required

from .forms import (
    AlertThresholdForm, ErrorCommentForm, HealthPermissionForm,
    IncidentStatusForm, IncidentTimelineForm, PostIncidentReportForm,
    RiskRegisterForm, SystemErrorForm, SystemErrorTriageForm, SystemIncidentForm,
)
from .models import (
    AlertThreshold, ErrorComment, HealthAuditLog, HealthPermission,
    IncidentTimeline, PostIncidentReport, RiskRegister, SensorReading,
    SystemError, SystemIncident,
)
from .permissions import _audit, has_health_perm
from .services import (
    compute_global_health, get_disk_allocations, get_disk_summary,
    get_latest_sensor_readings, get_snapshot_history, get_storage_breakdown,
)


# ─── Accès combiné : superuser OU permission granulaire ───────────────────────

def _require_perm(perm):
    """Décorateur combinant super_admin_required ET permission granulaire."""
    def decorator(view_func):
        from functools import wraps
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            if not request.user.is_authenticated:
                from django.conf import settings
                return redirect(f'{settings.LOGIN_URL}?next={request.path}')
            if not has_health_perm(request.user, perm):
                return HttpResponseForbidden(
                    "Accès refusé : permission insuffisante pour la section Santé du système."
                )
            return view_func(request, *args, **kwargs)
        return wrapper
    return decorator


# ──────────────────────────────────────────────────────────────────────────────
# 16.1 — Tableau de bord global
# ──────────────────────────────────────────────────────────────────────────────

@_require_perm('can_view_health')
def dashboard(request):
    health = compute_global_health()
    _audit(request, 'view_dashboard')

    recent_errors    = SystemError.objects.filter(status__in=['new', 'confirmed']).order_by('-last_seen')[:5]
    open_incidents   = SystemIncident.objects.filter(status__in=['open', 'investigating', 'identified'])
    critical_risks   = RiskRegister.objects.filter(status__in=['identified', 'assessed', 'treating'])
    readings         = health['readings']

    # Statistiques 24h
    since_24h = timezone.now() - timedelta(hours=24)
    errors_24h = SystemError.objects.filter(created_at__gte=since_24h).count()

    return render(request, 'system_health/dashboard.html', {
        'health':          health,
        'readings':        readings,
        'recent_errors':   recent_errors,
        'open_incidents':  open_incidents,
        'critical_risks':  critical_risks,
        'errors_24h':      errors_24h,
        'disks':           get_disk_summary(),
        'can_view_errors':    has_health_perm(request.user, 'can_view_errors'),
        'can_view_technical': has_health_perm(request.user, 'can_view_technical'),
        'can_view_risks':     has_health_perm(request.user, 'can_view_risks'),
        'can_manage_incidents': has_health_perm(request.user, 'can_manage_incidents'),
    })


# ──────────────────────────────────────────────────────────────────────────────
# 16.2 — Rapports d'erreurs
# ──────────────────────────────────────────────────────────────────────────────

@_require_perm('can_view_errors')
def error_list(request):
    _audit(request, 'view_errors')
    qs = SystemError.objects.all()

    severity = request.GET.get('severity')
    status   = request.GET.get('status')
    module   = request.GET.get('module')
    q        = request.GET.get('q', '').strip()

    if severity:  qs = qs.filter(severity=severity)
    if status:    qs = qs.filter(status=status)
    if module:    qs = qs.filter(module=module)
    if q:
        qs = qs.filter(Q(error_type__icontains=q) | Q(user_message__icontains=q)
                       | Q(module__icontains=q) | Q(fingerprint__icontains=q))

    paginator = Paginator(qs.order_by('-last_seen'), 30)
    page = paginator.get_page(request.GET.get('page'))

    modules = SystemError.objects.values_list('module', flat=True).distinct().order_by('module')

    # Export CSV
    if request.GET.get('export') == 'csv' and has_health_perm(request.user, 'can_export_reports'):
        return _export_errors_csv(qs, request)

    return render(request, 'system_health/error_list.html', {
        'page': page,
        'modules': modules,
        'filters': {'severity': severity, 'status': status, 'module': module, 'q': q},
        'can_export': has_health_perm(request.user, 'can_export_reports'),
    })


@_require_perm('can_view_errors')
def error_detail(request, pk):
    error = get_object_or_404(SystemError, pk=pk)
    can_sensitive = has_health_perm(request.user, 'can_view_sensitive')
    if can_sensitive:
        _audit(request, 'sensitive_view', 'SystemError', pk)
    _audit(request, 'view_errors', 'SystemError', pk)

    triage_form  = SystemErrorTriageForm(request.POST or None, instance=error)
    comment_form = ErrorCommentForm(request.POST if request.POST.get('comment') else None)

    if request.method == 'POST':
        if 'triage' in request.POST and triage_form.is_valid():
            err = triage_form.save(commit=False)
            if err.status == 'resolved' and not err.resolved_at:
                err.resolved_at = timezone.now()
            err.save()
            _audit(request, 'status_change', 'SystemError', pk,
                   f"Statut → {err.get_status_display()}")
            messages.success(request, 'Erreur mise à jour.')
            return redirect('system_health:error_detail', pk=pk)

        if 'comment' in request.POST and comment_form.is_valid():
            c = comment_form.save(commit=False)
            c.error = error
            c.author = request.user
            c.save()
            return redirect('system_health:error_detail', pk=pk)

    similar = SystemError.objects.filter(
        fingerprint=error.fingerprint, status__in=['new', 'confirmed', 'in_progress']
    ).exclude(pk=pk)[:5]

    return render(request, 'system_health/error_detail.html', {
        'error':         error,
        'triage_form':   triage_form,
        'comment_form':  comment_form,
        'can_sensitive': can_sensitive,
        'similar':       similar,
    })


def _export_errors_csv(qs, request):
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = 'attachment; filename="erreurs_systeme.csv"'
    response.write('﻿')  # BOM UTF-8
    writer = csv.writer(response, delimiter=';')
    writer.writerow(['UID', 'Gravité', 'Module', 'Type', 'Statut', 'Occurrences',
                     'Première vue', 'Dernière vue', 'Message utilisateur'])
    can_sensitive = has_health_perm(request.user, 'can_view_sensitive')
    for e in qs:
        writer.writerow([
            str(e.uid), e.get_severity_display(), e.module, e.error_type,
            e.get_status_display(), e.occurrence_count,
            e.first_seen.strftime('%Y-%m-%d %H:%M'),
            e.last_seen.strftime('%Y-%m-%d %H:%M'),
            e.user_message if can_sensitive else '[masqué]',
        ])
    _audit(request, 'export', 'SystemError', '', 'Export CSV erreurs')
    return response


# ──────────────────────────────────────────────────────────────────────────────
# 16.3 — Capteurs en temps réel (AJAX polling)
# ──────────────────────────────────────────────────────────────────────────────

@_require_perm('can_view_technical')
def sensor_dashboard(request):
    return render(request, 'system_health/sensor_dashboard.html', {
        'sensor_types': SensorReading._meta.get_field('sensor_type').choices,
    })


@require_GET
@_require_perm('can_view_technical')
def sensor_api(request):
    """Endpoint AJAX pour les lectures courantes de tous les capteurs."""
    health = compute_global_health()
    readings_data = {}
    for sensor_type, reading in health['readings'].items():
        readings_data[sensor_type] = {
            'value':  reading.value,
            'status': reading.status,
            'status_label': reading.get_status_display(),
            'collected_at': reading.collected_at.isoformat(),
        }
    return JsonResponse({
        'global_status': health['status'],
        'global_score':  health['score'],
        'breakdown':     health['breakdown'],
        'readings':      readings_data,
        'critical':      health['critical'],
        'warnings':      health['warnings'],
        'timestamp':     health['timestamp'].isoformat(),
    })


@require_GET
@_require_perm('can_view_technical')
def sensor_history_api(request, sensor_type):
    """Historique d'un capteur sur les dernières 24h (pour sparkline)."""
    hours = int(request.GET.get('hours', 24))
    hours = min(hours, 168)  # max 7 jours
    since = timezone.now() - timedelta(hours=hours)
    readings = (SensorReading.objects
                .filter(sensor_type=sensor_type, collected_at__gte=since)
                .order_by('collected_at')
                .values('value', 'status', 'collected_at'))
    data = [
        {'value': r['value'], 'status': r['status'],
         'ts': r['collected_at'].isoformat()}
        for r in readings
    ]
    return JsonResponse({'sensor_type': sensor_type, 'data': data})


# ──────────────────────────────────────────────────────────────────────────────
# 16.14 — Disques & stockage
# ──────────────────────────────────────────────────────────────────────────────

@_require_perm('can_view_technical')
def disk_dashboard(request):
    _audit(request, 'view_dashboard', description='Consultation disques & stockage')
    # allocations : agencement physique (partitions, espace non alloué), vide
    # hors Linux. breakdown : où vont réellement les données, mis en cache
    # côté service car il parcourt des dizaines de milliers de fichiers.
    from .storage_service import (emplacements, volumes,
                                  volumes_pour_destination)

    # Le placement par catégorie : quel réglage, quel chemin réel, quel
    # volume. Sans tailles, parce que `breakdown` les donne déjà et les met
    # en cache cinq minutes — les recalculer ici doublerait le parcours de
    # dizaines de milliers de fichiers à chaque affichage.
    placements = emplacements(mesurer_tailles=False)

    # Les destinations possibles, PAR CATÉGORIE : la liste des volumes
    # utilisables moins celui où la catégorie se trouve déjà.
    #
    # Calculé ici, et non dans le gabarit. Celui-ci se contentait de poser
    # `disabled` sur l'option courante : sur une machine à un seul disque,
    # il restait alors /boot et /boot/efi comme seules options actives,
    # et l'écran paraissait « ne rien proposer » — il proposait deux
    # partitions système. Une liste vide est maintenant une liste vide, et
    # le gabarit peut l'expliquer au lieu d'afficher un choix inutilisable.
    destinations = volumes_pour_destination()
    for placement in placements:
        actuel = (placement.get('volume') or {}).get('point_de_montage')
        placement['destinations'] = [
            v for v in destinations if v['point_de_montage'] != actuel]

    # LE PLAN DE COMMANDES SSH N'EST PLUS CALCULÉ ICI. Il rédigeait la
    # suite de commandes à taper sur le serveur ; les vues plus bas les
    # EXÉCUTENT depuis le 27/10. Proposer les deux revenait à offrir un
    # terminal là où un bouton suffit — sur une machine qui n'a pas d'accès
    # shell. `storage_service.commandes_de_migration` reste en place : ses
    # tests la couvrent et elle documente la marche à suivre.

    return render(request, 'system_health/disk_dashboard.html', {
        'disks': get_disk_summary(),
        'allocations': get_disk_allocations(),
        # `breakdown` N'EST PLUS CALCULÉ ICI : il parcourt des dizaines de
        # milliers de fichiers et mettait trente secondes avant le premier
        # pixel, sur la seule page d'où l'on peut agir quand un disque se
        # remplit. Il arrive maintenant par `stockage_repartition`, après
        # l'affichage.
        'placements': placements,
        'volumes': volumes(),
        'volumes_destination': destinations,
        **_contexte_de_stockage(),
    })


# ── Allocation, déplacement, ajout de disques : exécuté, plus seulement guidé ──
#
# `storage_service.commandes_de_migration` rédige les commandes ; les vues
# ci-dessous les exécutent. Trois principes, parce que ces actions touchent
# des données :
#
# 1. AUCUN CHEMIN N'EST REÇU. L'interface propose les volumes détectés, et
#    le dossier cible est calculé par `chemin_propose`. Il n'y a donc rien
#    à valider contre une traversée de répertoire, puisque rien ne vient du
#    navigateur sinon le choix d'un volume, comparé à la liste réelle.
# 2. RIEN N'EST SUPPRIMÉ EN SUITE D'AUTRE CHOSE. Une copie s'arrête à
#    « vérifiée » ; libérer l'ancien emplacement est une action séparée.
# 3. TOUT PASSE PAR UNE OPÉRATION EN BASE, exécutée par Celery. Une copie
#    de plusieurs gigaoctets ne tient pas dans une requête HTTP, et son
#    avancement doit survivre à la fermeture de l'onglet.

def _contexte_de_stockage():
    """Ce que l'écran des disques doit savoir pour proposer des actions."""
    from .models import OperationDeStockage
    from . import stockage_actions, stockage_privilegie

    disques_physiques, erreur_assistant = [], ''
    inventaire = None
    if stockage_privilegie.est_disponible():
        try:
            inventaire = stockage_privilegie.lister_les_disques()
            disques_physiques = inventaire.get('disques', [])
        except (stockage_privilegie.StockagePrivilegieIndisponible,
                stockage_privilegie.ActionPrivilegieeRefusee) as exc:
            erreur_assistant = str(exc)
    else:
        # Le message disait seulement que l'assistant manquait, sans dire
        # comment l'obtenir -- or il s'installe tout seul : update_orion.sh
        # pose /usr/local/sbin/orion-stockage et la regle sudo a chaque mise
        # a jour. Sans cette phrase, l'exploitant conclut qu'il doit passer
        # par SSH, alors qu'un bouton de l'ERP suffit.
        erreur_assistant = (
            'L\'assistant de préparation des disques n\'est pas installé sur '
            'ce serveur. La détection et le déplacement fonctionnent ; seuls '
            'le partitionnement et le montage d\'un disque neuf en ont '
            'besoin. Lancez une mise à jour depuis '
            '/orion-admin/system-updates/ : elle l\'installe, ainsi que sa '
            'règle sudo.')

    # L'etat de chaque categorie est lu sur le DISQUE : est-ce deja un lien,
    # et vers ou pointe-t-il. Aucune table ne double cette information.
    etats = []
    for cle, _reglage in stockage_actions.REGLAGE_PAR_CATEGORIE.items():
        try:
            etats.append({
                'cle': cle,
                'canonique': stockage_actions.canonique(cle),
                'reel': stockage_actions.cible_actuelle(cle),
                'est_un_lien': stockage_actions.est_deja_un_lien(cle),
            })
        except stockage_actions.ErreurDeStockage as exc:
            etats.append({'cle': cle, 'erreur': str(exc)})

    # Ce que l'HYPERVISEUR déclare, et la comparaison avec ce que le système
    # voit. C'est cette confrontation qui distingue les deux situations que
    # l'écran confondait : « aucun disque n'a été ajouté » (l'action est sur
    # Proxmox) et « le disque est ajouté mais le noyau ne l'a pas vu » (un
    # redémarrage suffit). Les deux donnaient « aucun disque détecté ».
    #
    # `inventaire()` ne lève jamais et met son résultat en cache une minute :
    # la page ne doit pas attendre dix secondes parce que l'hôte ne répond
    # pas.
    from . import proxmox as _proxmox

    inventaire_proxmox = _proxmox.inventaire()
    # `disques_vus` vaut None quand l'assistant privilégié n'a pas pu
    # inventorier : « je ne sais pas » ne doit pas se lire « zéro disque ».
    disques_vus = disques_physiques if inventaire is not None else None
    comparaison = _proxmox.comparer_avec_le_systeme(
        inventaire_proxmox, disques_vus)

    return {
        'proxmox': inventaire_proxmox,
        'proxmox_comparaison': comparaison,
        'disques_physiques': disques_physiques,
        # Les disques bruts que l'assistant juge préparables. Sert à
        # EXPLIQUER une liste de destinations vide : « un disque de 2,9 To
        # est détecté mais pas encore préparé » est actionnable, « aucune
        # destination » ne l'est pas. Sans cela, l'utilisateur voyait son
        # disque marqué « Disponible » plus haut dans la page et aucun
        # moyen de s'en servir plus bas.
        'disques_a_preparer': [
            d for d in disques_physiques if d.get('utilisable')],
        # L'etiquette, CALCULEE et plus saisie. Le champ « Nom du
        # volume » refusait les majuscules en silence (motif HTML) : un
        # nom corrige en « Donnees » bloquait l'envoi sans rien dire, et
        # faisait conclure que le bouton ne marchait pas. Sur un ERP a un
        # ou deux disques de donnees, ce champ n'ajoutait qu'une case a
        # remplir. La page imprime desormais le chemin obtenu sous le
        # bouton, au lieu de le faire taper.
        'etiquette_proposee': etiquette_proposee(inventaire),
        'erreur_assistant': erreur_assistant,
        'assistant_disponible': stockage_privilegie.est_disponible(),
        'etats_de_stockage': etats,
        'operations': OperationDeStockage.objects.all()[:15],
        'operation_en_cours': OperationDeStockage.objects.filter(
            etat__in=('en_attente', 'en_cours')).first(),
        'categories_deplacables': dict(
            OperationDeStockage.CATEGORIE_CHOICES),
    }


DELAI_DE_MISE_EN_FILE = 3
"""Secondes accordées pour joindre le courtier depuis une requête HTTP.

Au-delà, on rend la main avec un message plutôt que de faire patienter.
Joindre un Redis local prend quelques millisecondes ; trois secondes
laissent déjà beaucoup de marge.
"""


def _mettre_en_file(tache, operation):
    """Met la tâche en file sans jamais suspendre la requête.

    **Mesuré, et non estimé.** Un `.delay()` lancé alors que Redis est
    arrêté met **64 secondes** à rendre la main. L'utilisateur ne voit
    qu'une page qui ne revient pas, puis le délai de gunicorn, et rien
    n'explique quoi que ce soit.

    Et `retry=False` n'y change rien : le délai ne vient pas de la
    connexion mais des RÉESSAIS d'acquisition de connexion, gouvernés par
    `broker_connection_max_retries` (défaut 100), que ce drapeau ne touche
    pas. Les délais de socket dans les settings n'y changent rien non plus
    — ils bornent une connexion établie, pas une série de tentatives.

    La connexion est donc acquise ici avec `max_retries=0` : une tentative,
    et un échec dicible en deux secondes au lieu de soixante-quatre.

    L'opération est alors marquée en échec sur-le-champ. Une ligne « en
    attente » que rien ne fera avancer serait pire qu'un échec : elle
    bloquerait en plus le verrou « une seule opération à la fois ».

    Défaut trouvé en neutralisant un garde-fou pour vérifier qu'un test
    mordait — la suite de tests s'est bloquée, parce qu'aucun test
    n'atteignait jusque-là cet appel.
    """
    from django.utils import timezone

    from erp_btp.celery import app

    try:
        with app.connection_for_write() as connexion:
            connexion.ensure_connection(max_retries=0,
                                        timeout=DELAI_DE_MISE_EN_FILE)
            tache.apply_async(args=[operation.pk], retry=False,
                              connection=connexion)
        return True
    except Exception as exc:                        # noqa: BLE001
        operation.etat = 'echouee'
        operation.message = (
            'Le service de tâches de fond est injoignable, rien n\'a été '
            'lancé.')[:300]
        operation.fini_le = timezone.now()
        operation.ajouter_au_journal(
            f'Mise en file impossible : {exc}. Vérifiez que Redis et '
            f'orion-celery sont démarrés.')
        operation.save(update_fields=['etat', 'message', 'fini_le',
                                      'journal'])
        return False


def _refuser_si_une_operation_tourne():
    """Une seule opération de stockage à la fois.

    Deux copies simultanées vers le même volume rempliraient le disque sans
    que ni l'une ni l'autre n'aboutisse, et deux bascules concurrentes sur
    la même catégorie laisseraient le lien dans un état que personne ne
    peut prévoir. Le verrou est volontairement grossier : il n'y a aucune
    raison de mener deux de ces opérations en parallèle.
    """
    from .models import OperationDeStockage

    return OperationDeStockage.objects.filter(
        etat__in=('en_attente', 'en_cours')).first()


def _etat_du_disque(peripherique):
    """Ce que l'assistant root dit de CE disque, maintenant. None si absent.

    Redemandé à chaque préparation, et non lu dans le formulaire : entre
    l'affichage de la page et le clic, un disque a pu être monté, rempli,
    ou remplacé par un autre portant le même nom.
    """
    from . import stockage_privilegie

    if not peripherique or not stockage_privilegie.est_disponible():
        return None
    try:
        inventaire = stockage_privilegie.lister_les_disques()
    except Exception:                                   # noqa: BLE001
        return None
    for disque in inventaire.get('disques', []):
        if disque.get('peripherique') == peripherique:
            return disque
    return None


def etiquette_proposee(inventaire=None):
    """Une étiquette libre, du genre « donnees » puis « donnees-2 ».

    Proposée plutôt que demandée : sur un ERP à un ou deux disques de
    données, le nom n'apprend rien à personne et le faire saisir n'ajoute
    qu'une case à remplir. Elle reste modifiable.
    """
    from . import stockage_privilegie

    deja = set()
    try:
        if inventaire is None and stockage_privilegie.est_disponible():
            inventaire = stockage_privilegie.lister_les_disques()
        for point in (inventaire or {}).get('montages_orion', []):
            deja.add(str(point).rsplit('orion-', 1)[-1])
    except Exception:                                   # noqa: BLE001
        pass

    if 'donnees' not in deja:
        return 'donnees'
    for numero in range(2, 50):
        candidat = 'donnees-%d' % numero
        if candidat not in deja:
            return candidat
    return 'donnees-x'


@require_POST
@_require_perm('can_administrate')
def stockage_preparer_disque(request):
    """Partitionne, formate et monte un disque neuf."""
    from .models import OperationDeStockage
    from . import stockage_privilegie, tasks

    occupe = _refuser_si_une_operation_tourne()
    if occupe:
        messages.error(request, f'Une opération est déjà en cours : {occupe}.')
        return redirect('system_health:disk_dashboard')

    peripherique = request.POST.get('peripherique', '')
    etiquette = (request.POST.get('etiquette', '') or '').strip()
    numero_de_serie = request.POST.get('numero_de_serie', '')

    # ── PLUS RIEN À RECOPIER ─────────────────────────────────────────────
    #
    # Deux champs barraient la route : le NOM DU VOLUME, à saisir, et pour
    # un disque contenant des données, SON NOM DE PÉRIPHÉRIQUE à recopier
    # à l'identique. Le premier refusait les majuscules en silence (motif
    # HTML), ce qui faisait croire que le bouton ne marchait pas ; le
    # second demandait de retaper « /dev/sdb » au caractère près.
    #
    # Le nom du volume est désormais CALCULÉ (`etiquette_proposee`), et
    # l'intention d'effacer se déclare par le bouton lui-même. Il reste
    # donc un seul geste : cliquer, puis confirmer dans la fenêtre du
    # navigateur, qui nomme le disque, sa taille et ce qu'il contient.
    #
    # POURQUOI UN CHAMP D'INTENTION PLUTÔT QUE RIEN. Effacer un disque qui
    # porte des données ne doit pas pouvoir arriver par un POST réémis, un
    # formulaire d'une autre page ou un onglet resté ouvert sur un disque
    # qui a changé. « effacer=oui » n'est pas une friction pour
    # l'utilisateur — le bouton le porte — mais une requête qui ne l'a pas
    # n'a pas été envoyée par ce bouton-là.
    #
    # C'EST LE SERVEUR QUI DÉCIDE si le disque contient des données, et non
    # un champ caché du formulaire : il redemande l'inventaire à
    # l'assistant root.
    #
    # `etiquette` est encore LU, alors que la page ne l'envoie plus : une
    # page ouverte avant la mise à jour en poste encore un, et la refuser
    # donnerait un bouton qui ne marche pas le jour de la bascule. Vide ou
    # absente, elle est calculée plus bas. Le script root la valide de
    # toute façon — ce code tourne sous le compte qu'il s'agit de contenir,
    # donc rien de ce qu'il vérifierait ne protégerait quoi que ce soit.
    etat = _etat_du_disque(peripherique)
    if etat is None:
        messages.error(
            request,
            f'{peripherique} n\'est plus détecté sur cette machine. '
            f'Rechargez la page : la liste des disques a changé.')
        return redirect('system_health:disk_dashboard')

    if etat.get('contient_des_donnees'):
        if request.POST.get('effacer') != 'oui':
            contenu = ', '.join(etat.get('systemes_de_fichiers') or [])
            messages.error(
                request,
                f'{peripherique} contient des données'
                + (f' ({contenu})' if contenu else '')
                + '. Rien n\'a été touché. Utilisez le bouton « Effacer, '
                  'formater et monter » de ce disque : c\'est lui qui '
                  'porte la demande d\'effacement.')
            return redirect('system_health:disk_dashboard')

    if not etiquette:
        etiquette = etiquette_proposee()

    # Le peripherique et l'etiquette ne sont PAS valides ici : le script
    # root le fait, et c'est le seul controle qui compte -- ce code tourne
    # sous le compte meme qu'on cherche a contenir.
    if not stockage_privilegie.est_disponible():
        messages.error(
            request,
            'L\'assistant de préparation des disques n\'est pas installé. '
            'Voir deployment/proxmox-appliance/scripts/orion-stockage.')
        return redirect('system_health:disk_dashboard')

    operation = OperationDeStockage.objects.create(
        type_operation='preparer_disque',
        peripherique=peripherique,
        volume_cible=etiquette,
        # Le numero de serie affiche voyage dans « message » jusqu'a la
        # tache, qui le renvoie au script root : si le materiel present
        # sous ce nom a change, le script s'arrete.
        message=numero_de_serie,
        demandee_par=request.user)

    if not _mettre_en_file(tasks.preparer_un_disque, operation):
        messages.error(
            request,
            'Le service de tâches de fond est injoignable : rien n\'a été '
            'lancé, et aucun disque n\'a été touché. Vérifiez Redis et '
            'orion-celery.')
        return redirect('system_health:disk_dashboard')

    _audit(request, 'status_change',
           description=f'Préparation du disque {peripherique} demandée')
    messages.success(
        request,
        f'Préparation de {peripherique} lancée. Le formatage peut prendre '
        f'plusieurs minutes ; l\'avancement s\'affiche ci-dessous.')
    return redirect('system_health:disk_dashboard')


@_require_perm('can_view_technical')
def stockage_repartition(request):
    """Le tableau « Où vont les données », rendu à part.

    Rendu en HTML et non en JSON : le tableau existait déjà sous forme de
    gabarit, et le refaire en JavaScript aurait créé une deuxième mise en
    forme des mêmes chiffres, à tenir d'accord avec la première.
    """
    return render(request, 'system_health/_ou_vont_les_donnees.html',
                  {'breakdown': get_storage_breakdown()})


@require_POST
@_require_perm('can_administrate')
def stockage_demonter(request):
    """Démonte un volume préparé par Orion.

    LE BOUT QUI MANQUAIT. `demonter` existait dans l'assistant root et dans
    sudoers depuis le 27/10 — autorisé, implémenté, et inatteignable :
    aucune vue, aucune URL, aucun bouton. On pouvait donc préparer un
    disque depuis l'interface mais jamais le retirer, ce qui obligeait à
    passer par un terminal pour une opération que le serveur acceptait
    déjà.

    TROIS REFUS, dans cet ordre, et le deuxième est le seul qui compte
    vraiment : démonter le volume qui porte les médias ou les sauvegardes
    casse l'application en cours de route. Le lien de la catégorie
    pointerait dans le vide, et les écritures suivantes échoueraient une à
    une sans rien dire.
    """
    from . import stockage_actions, stockage_privilegie

    occupe = _refuser_si_une_operation_tourne()
    if occupe:
        messages.error(request, f'Une opération est déjà en cours : {occupe}.')
        return redirect('system_health:disk_dashboard')

    point_de_montage = (request.POST.get('point_de_montage') or '').strip()

    # 1. L'INTENTION, portée par le bouton — plus une recopie à la main.
    #
    #    Démonter n'efface rien : la garde qui compte est la n° 2, qui
    #    refuse si l'ERP range quoi que ce soit sur ce volume. Faire
    #    recopier « /mnt/orion-donnees » au caractère près n'ajoutait aucune
    #    sûreté à celle-là, et c'est le genre de friction qui fait renoncer.
    #
    #    Le champ reste exigé pour que la requête prouve VENIR DE CE
    #    BOUTON : il porte le point de montage, donc un POST réémis sur un
    #    autre volume, ou un formulaire d'une autre page, ne passe pas.
    if (request.POST.get('confirmation') or '').strip() != point_de_montage:
        messages.error(
            request,
            f'Démontage de {point_de_montage} non demandé par cette page. '
            f'Rechargez l\'écran des disques et réessayez.')
        return redirect('system_health:disk_dashboard')

    # 2. Le volume ne doit porter aucune catégorie de l'ERP.
    portees = []
    for cle in stockage_actions.REGLAGE_PAR_CATEGORIE:
        try:
            reel = stockage_actions.cible_actuelle(cle)
        except stockage_actions.ErreurDeStockage:
            continue
        if reel and str(reel).startswith(point_de_montage.rstrip('/') + '/'):
            portees.append(cle)
    if portees:
        messages.error(
            request,
            f'Impossible de démonter {point_de_montage} : '
            f'{", ".join(portees)} y sont rangés. Déplacez-les d\'abord '
            f'vers un autre volume avec le bouton « Mettre sur ce disque », '
            f'puis revenez ici.')
        return redirect('system_health:disk_dashboard')

    # 3. L'assistant doit être là. Le script root refusera de toute façon
    #    un point de montage qu'il n'a pas créé lui-même.
    if not stockage_privilegie.est_disponible():
        messages.error(
            request,
            'L\'assistant de préparation des disques n\'est pas installé sur '
            'ce serveur. Lancez une mise à jour : elle l\'installe, ainsi '
            'que sa règle sudo.')
        return redirect('system_health:disk_dashboard')

    try:
        stockage_privilegie.demonter(point_de_montage)
    except (stockage_privilegie.StockagePrivilegieIndisponible,
            stockage_privilegie.ActionPrivilegieeRefusee) as exc:
        messages.error(request, f'Démontage refusé : {exc}')
        return redirect('system_health:disk_dashboard')

    _audit(request, 'status_change',
           description=f'Volume {point_de_montage} démonté')
    messages.success(
        request,
        f'{point_de_montage} est démonté. Le disque reste branché et ses '
        f'données intactes ; il réapparaîtra dans « Les disques de la '
        f'machine ».')
    return redirect('system_health:disk_dashboard')


@require_POST
@_require_perm('can_administrate')
def stockage_deplacer(request):
    """Bascule une catégorie vers un volume, avec ou sans copie."""
    from .models import OperationDeStockage
    from . import stockage_actions, tasks

    occupe = _refuser_si_une_operation_tourne()
    if occupe:
        messages.error(request, f'Une opération est déjà en cours : {occupe}.')
        return redirect('system_health:disk_dashboard')

    categorie = request.POST.get('categorie', '')
    point_de_montage = request.POST.get('volume', '')
    mode = request.POST.get('mode', '')

    if mode not in ('basculer', 'copier_basculer'):
        messages.error(request, 'Mode de déplacement inconnu.')
        return redirect('system_health:disk_dashboard')

    if categorie not in stockage_actions.REGLAGE_PAR_CATEGORIE:
        messages.error(request, f'Catégorie non déplaçable : {categorie}.')
        return redirect('system_health:disk_dashboard')

    # Le volume doit figurer dans la liste REELLE des volumes montes.
    # C'est ce qui empeche une requete forgee de faire ecrire ailleurs.
    if stockage_actions.volume_autorise(point_de_montage) is None:
        messages.error(
            request,
            f'Volume inconnu : {point_de_montage}. Choisissez-en un dans la '
            f'liste proposée.')
        return redirect('system_health:disk_dashboard')

    cible = stockage_actions.chemin_propose(point_de_montage, categorie)
    if cible == stockage_actions.cible_actuelle(categorie):
        messages.info(
            request,
            f'« {categorie} » se trouve déjà là. Rien à faire.')
        return redirect('system_health:disk_dashboard')

    operation = OperationDeStockage.objects.create(
        type_operation=mode,
        categorie=categorie,
        volume_cible=point_de_montage,
        chemin_source=stockage_actions.cible_actuelle(categorie),
        chemin_cible=cible,
        demandee_par=request.user)

    tache = (tasks.basculer_une_categorie if mode == 'basculer'
             else tasks.copier_puis_basculer)
    if not _mettre_en_file(tache, operation):
        messages.error(
            request,
            'Le service de tâches de fond est injoignable : rien n\'a été '
            'déplacé. Vérifiez Redis et orion-celery.')
        return redirect('system_health:disk_dashboard')

    if mode == 'basculer':
        messages.success(
            request,
            f'Bascule de « {categorie} » vers {cible} lancée. Les fichiers '
            f'déjà écrits restent où ils sont.')
    else:
        messages.success(
            request,
            f'Copie de « {categorie} » vers {cible} lancée. Chaque fichier '
            f'écrit sera relu pour contrôle, et l\'ancien emplacement sera '
            f'conservé jusqu\'à ce que vous demandiez sa suppression.')

    _audit(request, 'status_change',
           description=f'Déplacement de {categorie} vers {cible} ({mode})')
    return redirect('system_health:disk_dashboard')


@require_POST
@_require_perm('can_administrate')
def stockage_abandonner_operation(request, pk):
    """Clôt une opération restée en attente ou en cours.

    POURQUOI CETTE ACTION EXISTE. Le verrou « une seule opération à la
    fois » est volontairement grossier : deux copies concurrentes vers le
    même volume le rempliraient sans qu'aucune n'aboutisse. Mais il n'avait
    aucune sortie de secours. Une ligne restée en « en_attente » — worker
    Celery tué en pleine tâche, machine redémarrée, mémoire épuisée —
    masquait ALORS DÉFINITIVEMENT le bouton de préparation d'un disque ET
    tous les sélecteurs « Déplacer vers ». L'écran entier devenait
    inutilisable, et le seul recours était un UPDATE à la main en base.

    L'opération n'est pas supprimée : elle reste dans l'historique, marquée
    échouée et horodatée. Supprimer la ligne effacerait la trace de ce qui
    a été tenté sur les fichiers, qui est précisément ce qu'on veut garder.

    Rien n'est touché sur le disque. Si une tâche de fond tournait encore
    pour de bon, elle écrira son propre état en terminant ; c'est pourquoi
    cette action demande une confirmation plutôt que de s'appuyer sur un
    délai, qu'aucune valeur ne rendrait juste.
    """
    from django.utils import timezone

    from .models import OperationDeStockage

    operation = get_object_or_404(OperationDeStockage, pk=pk)

    if operation.etat not in ('en_attente', 'en_cours'):
        messages.info(
            request,
            f'L\'opération #{operation.pk} est déjà close '
            f'({operation.get_etat_display()}). Rien à faire.')
        return redirect('system_health:disk_dashboard')

    if request.POST.get('confirmation') != 'ABANDONNER':
        messages.error(
            request,
            'Confirmation incorrecte. Recopiez ABANDONNER en majuscules : '
            'cette action déclare l\'opération perdue, et l\'état des '
            'fichiers qu\'elle avait commencé à déplacer doit être vérifié '
            'après coup.')
        return redirect('system_health:disk_dashboard')

    # La trace va dans `journal` (TextField) et NON dans `message`, qui est
    # un CharField(max_length=300) : y concaténer une phrase déborderait
    # sur MySQL, et pour une préparation de disque `message` porte le
    # numéro de série du matériel — l'écraser effacerait la trace de ce
    # qui avait été visé.
    operation.etat = 'echouee'
    operation.journal = (
        (operation.journal or '')
        + f'\n[{timezone.now():%d/%m/%Y %H:%M}] Abandonnée depuis '
          f'l\'interface par {request.user}.'
    ).strip()
    operation.save(update_fields=['etat', 'journal'])

    _audit(request, 'status_change',
           description=f'Opération de stockage #{operation.pk} abandonnée')
    avertissement = ''
    if operation.categorie:
        avertissement = (
            f' Vérifiez où se trouvent réellement les fichiers de '
            f'« {operation.get_categorie_display()} » avant de relancer un '
            f'déplacement : la colonne « Emplacement réel » ci-dessus est '
            f'lue sur le disque, elle dit la vérité.')

    messages.success(
        request,
        f'Opération #{operation.pk} déclarée échouée. L\'écran des disques '
        f'est de nouveau utilisable.{avertissement}')
    return redirect('system_health:disk_dashboard')


@require_POST
@_require_perm('can_administrate')
def stockage_liberer_la_source(request, pk):
    """Supprime l'ancien emplacement d'une opération vérifiée."""
    from .models import OperationDeStockage
    from . import tasks

    operation = get_object_or_404(OperationDeStockage, pk=pk)

    # Seule une operation VERIFIEE donne ce droit : la copie a ete relue
    # fichier par fichier, et la bascule est faite. Avant cela, l'ancien
    # emplacement est peut-etre le seul exemplaire des donnees.
    if operation.etat != 'verifiee':
        messages.error(
            request,
            'Seule une copie vérifiée permet de libérer l\'ancien '
            'emplacement. Cette opération est à l\'état '
            f'« {operation.get_etat_display()} ».')
        return redirect('system_health:disk_dashboard')

    if request.POST.get('confirmation') != 'SUPPRIMER':
        messages.error(
            request,
            'Confirmation incorrecte : saisissez SUPPRIMER pour effacer '
            'définitivement l\'ancien emplacement.')
        return redirect('system_health:disk_dashboard')

    operation.etat = 'en_attente'
    operation.type_operation = 'supprimer_source'
    operation.fini_le = None
    operation.ajouter_au_journal(
        f'Suppression de {operation.chemin_source} demandée par '
        f'{request.user}.')
    operation.save(update_fields=['etat', 'type_operation', 'fini_le',
                                  'journal'])

    if not _mettre_en_file(tasks.supprimer_l_ancien_emplacement, operation):
        messages.error(
            request,
            'Le service de tâches de fond est injoignable : rien n\'a été '
            'supprimé. Vérifiez Redis et orion-celery.')
        return redirect('system_health:disk_dashboard')

    _audit(request, 'delete',
           description=f'Suppression de l\'ancien emplacement '
                       f'{operation.chemin_source}')
    messages.success(request,
                     'Suppression lancée. L\'espace sera libéré sous peu.')
    return redirect('system_health:disk_dashboard')


@require_GET
@_require_perm('can_view_technical')
def stockage_operation_api(request, pk):
    """L'avancement d'une opération, pour la barre de progression."""
    from .models import OperationDeStockage

    operation = get_object_or_404(OperationDeStockage, pk=pk)
    return JsonResponse({
        'id': operation.pk,
        'etat': operation.etat,
        'etat_libelle': operation.get_etat_display(),
        'en_cours': operation.est_en_cours,
        'progression': operation.progression,
        'fichiers_traites': operation.fichiers_traites,
        'fichiers_total': operation.fichiers_total,
        'octets_traites': operation.octets_traites,
        'octets_total': operation.octets_total,
        'message': operation.message,
        'journal': operation.journal[-4000:],
    })


@require_GET
@_require_perm('can_view_technical')
def disk_api(request):
    """Endpoint AJAX pour le rafraîchissement de l'état des disques."""
    return JsonResponse(get_disk_summary())


# ──────────────────────────────────────────────────────────────────────────────
# 16.7 — Registre des risques
# ──────────────────────────────────────────────────────────────────────────────

@_require_perm('can_view_risks')
def risk_list(request):
    qs = RiskRegister.objects.all()
    category = request.GET.get('category')
    status   = request.GET.get('status')
    level    = request.GET.get('level')
    if category: qs = qs.filter(category=category)
    if status:   qs = qs.filter(status=status)

    risks = list(qs.select_related('owner'))
    if level:
        risks = [r for r in risks if r.criticality_level == level]

    if request.GET.get('export') == 'csv' and has_health_perm(request.user, 'can_export_reports'):
        return _export_risks_csv(risks, request)

    return render(request, 'system_health/risk_list.html', {
        'risks':      risks,
        'filters':    {'category': category, 'status': status, 'level': level},
        'categories': RiskRegister.CATEGORY_CHOICES,
        'statuses':   RiskRegister.RISK_STATUS_CHOICES,
        'can_export': has_health_perm(request.user, 'can_export_reports'),
        'can_edit':   request.user.is_superuser or has_health_perm(request.user, 'can_administrate'),
    })


@_require_perm('can_view_risks')
def risk_detail(request, pk):
    risk = get_object_or_404(RiskRegister, pk=pk)
    can_edit = request.user.is_superuser or has_health_perm(request.user, 'can_administrate')
    form = RiskRegisterForm(request.POST or None, instance=risk) if can_edit else None

    if request.method == 'POST' and can_edit and form and form.is_valid():
        form.save()
        _audit(request, 'risk_edit', 'RiskRegister', pk)
        messages.success(request, 'Risque mis à jour.')
        return redirect('system_health:risk_detail', pk=pk)

    return render(request, 'system_health/risk_detail.html', {
        'risk': risk, 'form': form, 'can_edit': can_edit,
    })


@super_admin_required
def risk_create(request):
    form = RiskRegisterForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        risk = form.save(commit=False)
        risk.created_by = request.user
        risk.save()
        _audit(request, 'risk_edit', 'RiskRegister', risk.pk, 'Création')
        messages.success(request, f'Risque {risk.uid} créé.')
        return redirect('system_health:risk_detail', pk=risk.pk)
    return render(request, 'system_health/risk_form.html', {'form': form, 'title': 'Nouveau risque'})


def _export_risks_csv(risks, request):
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = 'attachment; filename="registre_risques.csv"'
    response.write('﻿')
    writer = csv.writer(response, delimiter=';')
    writer.writerow(['Réf', 'Titre', 'Catégorie', 'Probabilité', 'Impact',
                     'Score', 'Criticité', 'Statut', 'Responsable', 'Date cible'])
    for r in risks:
        writer.writerow([
            r.uid, r.title, r.get_category_display(),
            r.get_probability_display(), r.get_impact_display(),
            r.criticality_score, r.criticality_label, r.get_status_display(),
            r.owner.get_full_name() if r.owner else '',
            r.target_date or '',
        ])
    _audit(request, 'export', 'RiskRegister', '', 'Export CSV risques')
    return response


# ──────────────────────────────────────────────────────────────────────────────
# 16.8 — Configuration des seuils d'alerte
# ──────────────────────────────────────────────────────────────────────────────

@_require_perm('can_edit_thresholds')
def threshold_list(request):
    thresholds = AlertThreshold.objects.all().order_by('sensor_type')
    return render(request, 'system_health/threshold_list.html', {
        'thresholds': thresholds,
    })


@_require_perm('can_edit_thresholds')
def threshold_edit(request, pk=None):
    instance = get_object_or_404(AlertThreshold, pk=pk) if pk else None
    form = AlertThresholdForm(request.POST or None, instance=instance)
    if request.method == 'POST' and form.is_valid():
        t = form.save(commit=False)
        t.created_by = request.user
        t.save()
        _audit(request, 'edit_threshold', 'AlertThreshold', t.pk)
        messages.success(request, 'Seuil enregistré.')
        return redirect('system_health:threshold_list')
    return render(request, 'system_health/threshold_form.html', {
        'form': form,
        'title': 'Modifier le seuil' if pk else 'Nouveau seuil',
    })


# ──────────────────────────────────────────────────────────────────────────────
# 16.11 — Gestion des incidents
# ──────────────────────────────────────────────────────────────────────────────

@_require_perm('can_view_health')
def incident_list(request):
    qs = SystemIncident.objects.all()
    status = request.GET.get('status')
    if status: qs = qs.filter(status=status)

    paginator = Paginator(qs.order_by('-detected_at'), 20)
    page = paginator.get_page(request.GET.get('page'))

    # Ce que la purge aurait à faire, calculé AVANT de la proposer : offrir
    # « ne garder que les 20 derniers » sans dire combien partiraient
    # reviendrait à faire signer un chèque en blanc.
    total = SystemIncident.objects.count()
    ouverts = SystemIncident.objects.filter(
        status__in=SystemIncident.STATUTS_OUVERTS).count()

    return render(request, 'system_health/incident_list.html', {
        'page':     page,
        'filters':  {'status': status},
        'statuses': SystemIncident.INCIDENT_STATUSES,
        'can_manage': has_health_perm(request.user, 'can_manage_incidents'),
        'can_administrate': has_health_perm(request.user, 'can_administrate'),
        'total_incidents': total,
        'incidents_ouverts': ouverts,
        'conserver_par_defaut': NOMBRE_A_CONSERVER_PAR_DEFAUT,
        'supprimables': max(0, total - ouverts - NOMBRE_A_CONSERVER_PAR_DEFAUT),
    })


@_require_perm('can_view_health')
def incident_detail(request, pk):
    incident = get_object_or_404(SystemIncident, pk=pk)
    can_manage = has_health_perm(request.user, 'can_manage_incidents')
    _audit(request, 'view_incident', 'SystemIncident', pk)

    status_form   = IncidentStatusForm(request.POST if 'status_change' in (request.POST or {}) else None, instance=incident)
    timeline_form = IncidentTimelineForm(request.POST if 'timeline_add' in (request.POST or {}) else None)
    pir_form      = None
    pir = None
    try:
        pir = incident.post_report
    except PostIncidentReport.DoesNotExist:
        pass
    if not pir and can_manage:
        pir_form = PostIncidentReportForm(request.POST if 'pir_submit' in (request.POST or {}) else None)

    if request.method == 'POST' and can_manage:
        if 'status_change' in request.POST and status_form.is_valid():
            new_status = status_form.cleaned_data['status']
            status_form.save()
            if new_status == 'resolved':
                incident.resolved_at = timezone.now()
                incident.save(update_fields=['resolved_at'])
            IncidentTimeline.objects.create(
                incident=incident, event_type='update',
                author=request.user,
                description=f"Statut changé en : {incident.get_status_display()}"
            )
            _audit(request, 'status_change', 'SystemIncident', pk)
            messages.success(request, 'Statut mis à jour.')
            return redirect('system_health:incident_detail', pk=pk)

        if 'timeline_add' in request.POST and timeline_form.is_valid():
            entry = timeline_form.save(commit=False)
            entry.incident = incident
            entry.author   = request.user
            entry.save()
            return redirect('system_health:incident_detail', pk=pk)

        if 'pir_submit' in request.POST and pir_form and pir_form.is_valid():
            pir = pir_form.save(commit=False)
            pir.incident   = incident
            pir.created_by = request.user
            pir.save()
            messages.success(request, 'Rapport post-incident créé.')
            return redirect('system_health:incident_detail', pk=pk)

    return render(request, 'system_health/incident_detail.html', {
        'incident':      incident,
        'status_form':   status_form,
        'timeline_form': timeline_form,
        'pir_form':      pir_form,
        'pir':           pir,
        'can_manage':    can_manage,
    })


@_require_perm('can_manage_incidents')
def incident_create(request):
    form = SystemIncidentForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        incident = form.save(commit=False)
        incident.created_by = request.user
        incident.save()
        form.save_m2m()
        IncidentTimeline.objects.create(
            incident=incident, event_type='detected',
            author=request.user, description='Incident créé.'
        )
        _audit(request, 'status_change', 'SystemIncident', incident.pk, 'Création')
        messages.success(request, f'Incident "{incident.title}" créé.')
        return redirect('system_health:incident_detail', pk=incident.pk)
    return render(request, 'system_health/incident_form.html', {
        'form': form, 'title': 'Déclarer un incident',
    })


# ──────────────────────────────────────────────────────────────────────────────
# 16.12 — Administration des permissions
# ──────────────────────────────────────────────────────────────────────────────

@super_admin_required
def permissions_admin(request):
    users = User.objects.filter(is_active=True, is_superuser=False).order_by('username')
    user_perms = []
    for u in users:
        try:
            hp = u.health_permission
        except HealthPermission.DoesNotExist:
            hp = None
        user_perms.append((u, hp))
    return render(request, 'system_health/permissions_admin.html', {
        'user_perms': user_perms,
    })


@super_admin_required
def permission_edit(request, user_id):
    user = get_object_or_404(User, pk=user_id)
    hp, _ = HealthPermission.objects.get_or_create(user=user)
    form = HealthPermissionForm(request.POST or None, instance=hp)
    if request.method == 'POST' and form.is_valid():
        perm = form.save(commit=False)
        perm.updated_by = request.user
        perm.save()
        _audit(request, 'status_change', 'HealthPermission', user_id,
               f"Permissions mises à jour pour {user.username}")
        messages.success(request, f'Permissions de {user.username} mises à jour.')
        return redirect('system_health:permissions_admin')
    return render(request, 'system_health/permission_form.html', {
        'form': form, 'target_user': user,
    })


# ──────────────────────────────────────────────────────────────────────────────
# 16.13 — Journal d'audit de la section santé
# ──────────────────────────────────────────────────────────────────────────────

@super_admin_required
def health_audit_log(request):
    qs = HealthAuditLog.objects.select_related('user').order_by('-created_at')
    user_id = request.GET.get('user')
    action  = request.GET.get('action')
    if user_id: qs = qs.filter(user_id=user_id)
    if action:  qs = qs.filter(action=action)

    paginator = Paginator(qs, 50)
    page = paginator.get_page(request.GET.get('page'))

    return render(request, 'system_health/audit_log.html', {
        'page':    page,
        'filters': {'user': user_id, 'action': action},
        'actions': HealthAuditLog.ACTION_CHOICES,
        'users':   User.objects.filter(healthauditlog__isnull=False).distinct().order_by('username'),
    })


# ──────────────────────────────────────────────────────────────────────────────
# API AJAX — données de tableau de bord
# ──────────────────────────────────────────────────────────────────────────────

@require_GET
@_require_perm('can_view_technical')
def snapshot_history_api(request):
    """API JSON : historique des scores de santé pour les graphes de tendance."""
    hours = min(int(request.GET.get('hours', 24)), 168)
    data = get_snapshot_history(hours=hours)
    return JsonResponse({
        'hours': hours,
        'count': len(data),
        'snapshots': [
            {
                'ts':       s['collected_at'].isoformat(),
                'score':    s['global_score'],
                'status':   s['global_status'],
                'server':   s['server_score'],
                'app':      s['app_score'],
                'database': s['database_score'],
                'backups':  s['backups_score'],
                'security': s['security_score'],
                'celery':   s['celery_score'],
                'critical': s['critical_sensors'],
            }
            for s in data
        ],
    })


@require_GET
@_require_perm('can_view_health')
def dashboard_api(request):
    """Endpoint AJAX pour le rafraîchissement du tableau de bord (30s polling)."""
    health = compute_global_health()
    from .models import HEALTH_STATUSES
    STATUS_LABELS = dict(HEALTH_STATUSES)
    return JsonResponse({
        'status':       health['status'],
        'status_label': STATUS_LABELS.get(health['status'], health['status']),
        'score':        health['score'],
        'breakdown':    health['breakdown'],
        'critical':     health['critical'],
        'warnings':     health['warnings'],
        'open_errors':  SystemError.objects.filter(
                            status__in=['new', 'confirmed', 'in_progress']).count(),
        'open_incidents': SystemIncident.objects.filter(
                            status__in=['open', 'investigating', 'identified']).count(),
        'timestamp':    health['timestamp'].isoformat(),
    })


# ──────────────────────────────────────────────────────────────────────────────
# Contrôle périodique de l'installation
# ──────────────────────────────────────────────────────────────────────────────

@_require_perm('can_view_technical')
def controle_installation_liste(request):
    """L'historique des contrôles, le dernier en premier."""
    from .models import ControleDeLInstallation

    _audit(request, 'view_dashboard',
           description='Consultation des contrôles de l’installation')

    controles = ControleDeLInstallation.objects.all()[:24]
    dernier = controles[0] if controles else None

    # Les horaires réellement en place : un contrôle « mensuel » qui n'est
    # pas planifié doit se voir comme tel, et non se deviner.
    try:
        from django_celery_beat.models import PeriodicTask
        planifie = PeriodicTask.objects.filter(
            task='system_health.controler_l_installation',
            enabled=True).first()
    except Exception:
        planifie = None

    return render(request, 'system_health/controle_installation.html', {
        'controles': controles,
        'dernier': dernier,
        'planifie': planifie,
        'peut_lancer': has_health_perm(request.user, 'can_administrate'),
    })


@_require_perm('can_administrate')
@require_POST
def controle_installation_lancer(request):
    """Lance un contrôle maintenant, en synchrone.

    EN SYNCHRONE, ET C'EST VOULU. Passer par Celery serait plus élégant,
    et ferait échouer le contrôle exactement quand il est le plus utile :
    quand les tâches de fond ne marchent pas. Un contrôle qui ne peut pas
    s'exécuter sans le composant qu'il doit diagnostiquer ne diagnostique
    rien.

    Les douze vérifications sont bornées par des délais courts — ping
    Celery 2 s, connexion SMTP selon son réglage — et aucune ne parcourt de
    fichiers. La page revient en quelques secondes.
    """
    from . import controle_installation

    _audit(request, 'action', description='Contrôle de l’installation lancé')

    controle = controle_installation.executer(
        declencheur='manuel', utilisateur=request.user)

    if controle.etat == 'ok':
        messages.success(
            request,
            f'Contrôle terminé : {controle.score}/100, aucun problème.')
    elif controle.etat == 'warning':
        messages.warning(
            request,
            f'Contrôle terminé : {controle.score}/100, '
            f'{controle.nombre_avertissements} point(s) à surveiller.')
    else:
        messages.error(
            request,
            f'Contrôle terminé : {controle.score}/100, '
            f'{controle.nombre_critiques} point(s) à corriger.')

    return redirect('system_health:controle_installation')


# ──────────────────────────────────────────────────────────────────────────────
# Interrogation de l'hyperviseur Proxmox
# ──────────────────────────────────────────────────────────────────────────────

def _enregistrer_proxmox(request, reglages):
    """Applique le formulaire. Rend la liste des avertissements."""
    avertissements = []

    reglages.actif = request.POST.get('actif') == 'on'
    reglages.hote = (request.POST.get('hote') or '').strip()
    reglages.noeud = (request.POST.get('noeud') or '').strip()
    reglages.jeton_id = (request.POST.get('jeton_id') or '').strip()
    reglages.verifier_le_certificat = (
        request.POST.get('verifier_le_certificat') == 'on')

    def _entier(nom, courant, minimum=1, maximum=None):
        """Un champ vide, absent ou illisible CONSERVE la valeur en place.

        Le remplacer par un défaut ferait d'un formulaire partiel une remise
        à zéro silencieuse.
        """
        brut = request.POST.get(nom)
        if brut is None or str(brut).strip() == '':
            return courant
        try:
            valeur = int(str(brut).strip())
        except (TypeError, ValueError):
            return courant
        if valeur < minimum or (maximum is not None and valeur > maximum):
            return courant
        return valeur

    reglages.port = _entier('port', reglages.port, maximum=65535)
    reglages.vmid = _entier('vmid', reglages.vmid)
    reglages.delai_secondes = _entier(
        'delai_secondes', reglages.delai_secondes)

    type_demande = (request.POST.get('type_de_machine') or '').strip()
    if type_demande in dict(reglages.TYPE_CHOICES):
        reglages.type_de_machine = type_demande

    # Même règle que pour le mot de passe SMTP : le secret n'est jamais
    # réaffiché, donc un champ vide veut dire « je n'y touche pas » et non
    # « efface-le ». Sans cela, corriger un numéro de port couperait l'accès
    # à l'hyperviseur sans raison apparente.
    if request.POST.get('effacer_secret') == 'on':
        reglages.jeton_secret = ''
    else:
        nouveau = request.POST.get('jeton_secret') or ''
        if nouveau:
            try:
                reglages.jeton_secret = nouveau
            except Exception as exc:                            # noqa: BLE001
                avertissements.append(
                    'Le secret n’a pas été enregistré : cette installation '
                    'n’a pas de clé de chiffrement '
                    f'(ORION_SECRET_ENCRYPTION_KEY). Détail : {exc}')

    reglages.save()

    from . import proxmox
    proxmox.oublier_l_inventaire()

    if reglages.actif and not reglages.utilisable:
        avertissements.append(
            'L’interrogation est activée mais les réglages sont incomplets : '
            'adresse, nœud, identifiant de jeton et secret sont nécessaires.')
    if reglages.secret_illisible:
        avertissements.append(
            'Le secret enregistré est illisible : la clé de chiffrement de '
            'cette installation a changé depuis son enregistrement.')
    if reglages.jeton_id and '!' not in reglages.jeton_id:
        avertissements.append(
            'L’identifiant du jeton ne contient pas « ! ». Proxmox attend la '
            'forme « utilisateur@pam!nom-du-jeton » — un identifiant '
            'd’utilisateur seul ne suffit pas.')
    if not reglages.verifier_le_certificat:
        avertissements.append(
            'La vérification du certificat est désactivée : rien ne '
            'distingue plus l’hôte d’une machine qui se ferait passer pour '
            'lui. Acceptable sur un réseau que vous maîtrisez.')

    return avertissements


@_require_perm('can_administrate')
def proxmox_reglages(request):
    """La page de réglage de l'interrogation de l'hyperviseur."""
    from .models import ReglagesProxmox

    reglages = ReglagesProxmox.get_global()

    if request.method == 'POST':
        from . import proxmox

        _audit(request, 'action', description='Réglages Proxmox enregistrés')
        for avertissement in _enregistrer_proxmox(request, reglages):
            messages.warning(request, avertissement)

        if (request.POST.get('action') or '') == 'tester':
            reussi, motif = proxmox.tester(reglages)
            if reussi:
                messages.success(request, motif)
            else:
                messages.error(request, f'Test en échec — {motif}')
        else:
            messages.success(request, 'Réglages Proxmox enregistrés.')

        return redirect('system_health:proxmox_reglages')

    from . import proxmox
    from .models import ReglagesProxmox as _R

    return render(request, 'system_health/proxmox_reglages.html', {
        'reglages': reglages,
        'types': _R.TYPE_CHOICES,
        'inventaire': proxmox.inventaire(reglages),
    })


# ──────────────────────────────────────────────────────────────────────────────
# Purge des incidents
# ──────────────────────────────────────────────────────────────────────────────

NOMBRE_A_CONSERVER_PAR_DEFAUT = 20
TAILLE_DU_LOT_DE_SUPPRESSION = 500


@_require_perm('can_administrate')
@require_POST
def incident_purge(request):
    """Ne garde que les N incidents les plus récents, supprime les autres.

    POURQUOI UNE PAGE ET NON UNE COMMANDE. La règle de cet ERP est qu'une
    fonction d'administration se pilote depuis l'interface. Une suppression
    de masse encore plus que les autres : elle doit être tracée, confirmée,
    et faite par quelqu'un qui voit ce qu'il supprime.

    LES INCIDENTS OUVERTS SONT ÉPARGNÉS PAR DÉFAUT, et c'est le choix
    important. Un incident encore en cours porte du travail en train de se
    faire : son fil, ses actions, la personne à qui il est assigné. Le
    supprimer parce qu'il est vieux ferait disparaître une panne non
    résolue, et personne ne saurait qu'elle a existé. Les emporter reste
    possible, par une case à cocher distincte.

    LA SUPPRESSION EST IRRÉVERSIBLE et elle entraîne les fils de discussion
    rattachés. Le message rendu dit exactement ce qui est parti.
    """
    from .models import SystemIncident

    try:
        a_conserver = int(request.POST.get('conserver') or
                          NOMBRE_A_CONSERVER_PAR_DEFAUT)
    except (TypeError, ValueError):
        a_conserver = NOMBRE_A_CONSERVER_PAR_DEFAUT
    a_conserver = max(0, min(a_conserver, 10000))

    emporter_les_ouverts = request.POST.get('emporter_les_ouverts') == 'on'

    total = SystemIncident.objects.count()

    # Les plus récents, par date de détection. On prend des identifiants et
    # non des objets : la liste à garder est petite, celle à supprimer peut
    # compter des milliers de lignes.
    gardes = list(
        SystemIncident.objects
        .order_by('-detected_at', '-pk')
        .values_list('pk', flat=True)[:a_conserver]
    )

    a_supprimer = SystemIncident.objects.exclude(pk__in=gardes)
    if not emporter_les_ouverts:
        a_supprimer = a_supprimer.exclude(
            status__in=SystemIncident.STATUTS_OUVERTS)

    identifiants = list(a_supprimer.values_list('pk', flat=True))
    nombre = len(identifiants)

    if not nombre:
        messages.info(
            request,
            f'Rien à supprimer : {total} incident(s), et tous sont soit '
            f'parmi les {a_conserver} plus récents, soit encore ouverts.')
        return redirect('system_health:incident_list')

    _audit(request, 'action',
           description=f'Purge des incidents : {nombre} supprimé(s), '
                       f'{a_conserver} conservé(s)')

    # PAR LOTS. Un `.delete()` sur plusieurs milliers de lignes charge tout
    # en mémoire pour propager les suppressions en cascade, et tient une
    # seule transaction d'autant plus longue. Par tranches de 500, la base
    # respire et une interruption laisse un état cohérent -- les lots déjà
    # passés sont simplement supprimés.
    supprimes = 0
    for debut in range(0, nombre, TAILLE_DU_LOT_DE_SUPPRESSION):
        lot = identifiants[debut:debut + TAILLE_DU_LOT_DE_SUPPRESSION]
        resultat = SystemIncident.objects.filter(pk__in=lot).delete()
        supprimes += resultat[1].get('system_health.SystemIncident', 0)

    restants = SystemIncident.objects.count()
    ouverts_epargnes = (restants - min(a_conserver, restants)
                        if not emporter_les_ouverts else 0)

    message = (f'{supprimes} incident(s) supprimé(s). '
               f'{restants} conservé(s).')
    if ouverts_epargnes > 0:
        message += (f' Dont {ouverts_epargnes} incident(s) encore ouverts, '
                    f'épargnés : ils portent du travail en cours.')
    messages.success(request, message)

    return redirect('system_health:incident_list')
