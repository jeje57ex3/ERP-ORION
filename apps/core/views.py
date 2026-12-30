"""
apps/core/views.py — Dashboard global et vues core
"""
from django.shortcuts import render, redirect, get_object_or_404
from apps.core.redirections import destination_sure
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import JsonResponse
from django.db.models import Count, Sum, Q
from django.utils import timezone
from datetime import timedelta

from .models import Company, AuditLog, Notification


@login_required
def dashboard(request):
    """Le tableau de bord, composé par chacun pour lui-même.

    CE QUI CHANGE, ET POURQUOI

    Cet écran — le plus visité de l'ERP — affichait des indicateurs
    FIGÉS : nombre de clients, de prospects, chiffre du mois, factures
    impayées, devis en attente, tickets ouverts, produits sous le stock
    mini, plus dix lignes de journal d'audit. Personne ne les avait
    choisis et personne ne pouvait les retirer.

    Un système de widgets par utilisateur existait pourtant — modèles,
    catalogue, écran de personnalisation, glisser-déposer, tout était
    écrit et fonctionnel — mais il vivait sur « /mon-dashboard/ », une
    adresse que rien n'ouvre : ni le menu, ni la redirection de la
    racine, qui mènent tous les deux ICI. Du code juste que rien
    n'appelle, encore une fois.

    Les deux écrans servent désormais le même gabarit. L'adresse et le
    nom d'URL « core:dashboard » ne bougent pas — 47 fichiers y
    renvoient, et les casser pour déplacer une page serait un prix absurde.

    IL N'Y A PLUS RIEN D'AFFICHÉ D'OFFICE, et c'est le but : chaque
    utilisateur pose les widgets qui lui servent, depuis le catalogue.
    Les indicateurs supprimés ici y figurent tous.

    LES DEUX FONCTIONS DE STATISTIQUES ONT ÉTÉ RETIRÉES avec leur
    appelant. Elles lançaient sept agrégations à chaque ouverture de
    l'écran le plus fréquenté ; les laisser sans appelant aurait été le
    défaut qu'on vient de corriger, à l'envers.
    """
    from apps.dashboard.services import get_dashboard_context

    company = request.current_company
    ctx = {'page_title': 'Tableau de bord'}

    # Sans entreprise courante il n'y a pas de profil de tableau de bord :
    # `get_or_create_default_dashboard` rend None, et le gabarit affiche
    # son écran vide. On n'appelle donc rien plutôt que de laisser une
    # exception sortir de l'écran d'accueil.
    if company is not None:
        ctx.update(get_dashboard_context(request.user, company))

    return render(request, 'dashboard/dashboard.html', ctx)


@login_required
def switch_company(request, company_id):
    """Changer l'entreprise courante."""
    try:
        if request.user.is_superuser:
            company = Company.objects.get(pk=company_id, is_active=True)
        else:
            company = request.user.profile.companies.get(pk=company_id, is_active=True)

        request.session['current_company_id'] = company.pk
        messages.success(request, f'Vous travaillez maintenant sur : {company.name}')
    except Company.DoesNotExist:
        messages.error(request, 'Entreprise non trouvée ou accès refusé.')

    next_url = destination_sure(
        request, request.GET.get('next'), 'core:dashboard')
    return redirect(next_url)


@login_required
def company_list(request):
    """Liste des entreprises accessibles."""
    if request.user.is_superuser:
        companies = Company.objects.filter(is_active=True).order_by('name')
    else:
        companies = request.user.profile.companies.filter(is_active=True).order_by('name')

    return render(request, 'core/company_list.html', {
        'companies': companies,
        'page_title': 'Mes entreprises',
    })


@login_required
def company_detail(request, pk):
    """Détail d'une entreprise."""
    if request.user.is_superuser:
        company = get_object_or_404(Company, pk=pk)
    else:
        company = get_object_or_404(request.user.profile.companies, pk=pk)

    return render(request, 'core/company_detail.html', {
        'company': company,
        'page_title': company.name,
    })


@login_required
def company_create(request):
    """Créer une entreprise (superadmin seulement)."""
    if not request.user.is_superuser:
        messages.error(request, 'Accès refusé.')
        return redirect('core:dashboard')

    from .forms import CompanyForm
    form = CompanyForm(request.POST or None, request.FILES or None)

    if form.is_valid():
        company = form.save()
        AuditLog.objects.create(
            user=request.user,
            company=company,
            action='create',
            model_name='Company',
            object_id=str(company.pk),
            object_repr=str(company),
            description=f'Création entreprise : {company.name}',
        )
        messages.success(request, f'Entreprise "{company.name}" créée avec succès.')
        return redirect('core:company_detail', pk=company.pk)

    return render(request, 'core/company_form.html', {
        'form': form,
        'page_title': 'Nouvelle entreprise',
    })


@login_required
def company_edit(request, pk):
    """Modifier une entreprise."""
    if request.user.is_superuser:
        company = get_object_or_404(Company, pk=pk)
    else:
        company = get_object_or_404(request.user.profile.companies, pk=pk)
        profile = request.user.profile
        if profile.role not in ['admin', 'superadmin']:
            messages.error(request, 'Accès refusé.')
            return redirect('core:dashboard')

    from .forms import CompanyForm
    form = CompanyForm(request.POST or None, request.FILES or None, instance=company)

    if form.is_valid():
        form.save()
        messages.success(request, 'Entreprise modifiée avec succès.')
        return redirect('core:company_detail', pk=company.pk)

    return render(request, 'core/company_form.html', {
        'form': form,
        'company': company,
        'page_title': f'Modifier — {company.name}',
    })


# ─── Gestion bases de données entreprises ─────────────────────────────────────

@login_required
def company_database(request, pk):
    """Page de gestion de la base de données d'une entreprise."""
    if not request.user.is_superuser:
        messages.error(request, 'Accès refusé. Réservé aux administrateurs.')
        return redirect('core:company_list')

    company = get_object_or_404(Company, pk=pk)

    try:
        db_record = company.company_database
    except Exception:
        db_record = None

    logs = AuditLog.objects.filter(
        model_name='CompanyDatabase', object_repr__contains=company.database_name or company.name
    ).order_by('-created_at')[:20]

    return render(request, 'core/company_database.html', {
        'company': company,
        'db_record': db_record,
        'audit_logs': logs,
        'page_title': f'Base de données — {company.name}',
    })


@login_required
def company_database_create(request, pk):
    """Crée la base de données MySQL de l'entreprise."""
    if not request.user.is_superuser:
        messages.error(request, 'Accès refusé.')
        return redirect('core:company_list')

    company = get_object_or_404(Company, pk=pk)
    if request.method == 'POST':
        from .company_database_service import create_company_database
        success, msg = create_company_database(company)
        if success:
            messages.success(request, msg)
        else:
            messages.error(request, msg)
    return redirect('core:company_database', pk=pk)


@login_required
def company_database_test(request, pk):
    """Teste la connexion à la base de données de l'entreprise."""
    if not request.user.is_superuser:
        return JsonResponse({'ok': False, 'message': 'Accès refusé.'})

    company = get_object_or_404(Company, pk=pk)
    from .company_database_service import test_company_database_connection
    success, msg = test_company_database_connection(company)
    return JsonResponse({'ok': success, 'message': msg})


@login_required
def company_database_migrate(request, pk):
    """Lance les migrations sur la base de données de l'entreprise."""
    if not request.user.is_superuser:
        messages.error(request, 'Accès refusé.')
        return redirect('core:company_list')

    company = get_object_or_404(Company, pk=pk)
    if request.method == 'POST':
        from .company_database_service import run_company_migrations
        success, msg = run_company_migrations(company)
        if success:
            messages.success(request, 'Migrations appliquées avec succès.')
        else:
            messages.error(request, msg)
    return redirect('core:company_database', pk=pk)


@login_required
def company_database_backup(request, pk):
    """Sauvegarde la base de données de l'entreprise."""
    if not request.user.is_superuser:
        messages.error(request, 'Accès refusé.')
        return redirect('core:company_list')

    company = get_object_or_404(Company, pk=pk)
    if request.method == 'POST':
        from .company_database_service import backup_company_database
        success, msg = backup_company_database(company)
        if success:
            messages.success(request, msg)
        else:
            messages.error(request, msg)
    return redirect('core:company_database', pk=pk)


@login_required
def company_database_archive(request, pk):
    """Archive la base de données de l'entreprise."""
    if not request.user.is_superuser:
        messages.error(request, 'Accès refusé.')
        return redirect('core:company_list')

    company = get_object_or_404(Company, pk=pk)
    if request.method == 'POST':
        from .company_database_service import archive_company_database
        success, msg = archive_company_database(company)
        if success:
            messages.success(request, msg)
        else:
            messages.error(request, msg)
    return redirect('core:company_database', pk=pk)


@login_required
def company_database_delete(request, pk):
    """Suppression définitive et sécurisée de la base de données."""
    if not request.user.is_superuser:
        messages.error(request, 'Accès refusé.')
        return redirect('core:company_list')

    company = get_object_or_404(Company, pk=pk)

    if request.method == 'POST':
        confirmation = request.POST.get('confirmation_text', '')
        from .company_database_service import delete_company_database
        success, msg = delete_company_database(company, confirmation, request.user)
        if success:
            messages.success(request, msg)
            return redirect('core:company_list')
        else:
            messages.error(request, msg)

    from .company_database_service import DELETION_CONFIRMATION_TEXT
    return render(request, 'core/company_database_delete.html', {
        'company': company,
        'confirmation_text': DELETION_CONFIRMATION_TEXT,
        'page_title': f'Suppression base — {company.name}',
    })


@login_required
def notifications_read(request, pk):
    """Marquer une notification comme lue."""
    notification = get_object_or_404(Notification, pk=pk, user=request.user)
    notification.is_read = True
    notification.save()
    return JsonResponse({'status': 'ok'})


@login_required
def notifications_read_all(request):
    """Marquer toutes les notifications comme lues."""
    Notification.objects.filter(user=request.user, is_read=False).update(is_read=True)
    return JsonResponse({'status': 'ok'})


@login_required
def notifications_list(request):
    """Liste complète des notifications de l'utilisateur."""
    from django.core.paginator import Paginator
    filter_type = request.GET.get('filter', 'all')
    qs = Notification.objects.filter(user=request.user)
    if filter_type == 'unread':
        qs = qs.filter(is_read=False)
    elif filter_type == 'read':
        qs = qs.filter(is_read=True)
    paginator = Paginator(qs, 25)
    page_obj = paginator.get_page(request.GET.get('page'))
    return render(request, 'core/notifications.html', {
        'page_obj': page_obj,
        'filter_type': filter_type,
        'page_title': 'Notifications',
        'active_module': 'dashboard',
    })


def set_user_language(request):
    """
    Change la langue de l'interface ERP interne. Persiste la préférence en
    base (`UserLanguagePreference`, via `apps.translations.services.set_user_language`)
    pour les utilisateurs connectés — contrairement au sélecteur des sites
    publics (`apps.websites.public_views.set_site_language`) qui ne gère que
    la session, ici la préférence doit survivre à une déconnexion/reconnexion.
    """
    from apps.translations import services as translation_services

    code = request.GET.get('lang', '')
    if request.user.is_authenticated:
        company = getattr(request, 'current_company', None)
        translation_services.set_user_language(request.user, code, company=company, request=request)
    else:
        from apps.translations.models import Language
        if Language.objects.filter(code=code, is_active=True).exists():
            request.session['_language'] = code

    # `startswith('/')` NE SUFFISAIT PAS.
    #
    # `//exemple-pirate/` commence par une barre oblique, et le
    # navigateur y lit un HOTE, pas un chemin : c'est une adresse
    # « protocole-relatif ». Le controle laissait donc passer
    # exactement ce qu'il cherchait a bloquer.
    return redirect(destination_sure(
        request,
        request.GET.get('next') or request.META.get('HTTP_REFERER'),
        'core:dashboard'))
