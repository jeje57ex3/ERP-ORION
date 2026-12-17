from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db.models import Q, Sum
from django.views.decorators.http import require_POST
from django.urls import reverse

from .models import BTPProject, BTPQuote, SituationOfWorks, BTPTimesheet
from .forms import BTPProjectForm, BTPQuoteForm, SituationForm, BTPTimesheetForm
from . import reprise_de_chantier
from . import devis_pdf
from . import marges
from apps.crm.models import Customer


@login_required
def index(request):
    return redirect('btp:project_list')


# --- Projects ---

@login_required
def project_list(request):
    company = request.current_company
    q = request.GET.get('q', '')
    status = request.GET.get('status', '')
    projects = BTPProject.objects.filter(company=company)
    if q:
        projects = projects.filter(Q(name__icontains=q) | Q(code__icontains=q) | Q(customer__name__icontains=q))
    if status:
        projects = projects.filter(status=status)
    ctx = {
        'projects': projects,
        'q': q,
        'status': status,
        'status_choices': BTPProject.STATUS_CHOICES,
        'count_active': BTPProject.objects.filter(company=company, status='in_progress').count(),
        'total_budget': BTPProject.objects.filter(company=company).aggregate(s=Sum('estimated_budget'))['s'] or 0,
        'page_title': 'Chantiers',
        'active_module': 'btp',
    }
    return render(request, 'btp/project_list.html', ctx)


@login_required
def project_detail(request, pk):
    company = request.current_company
    project = get_object_or_404(BTPProject, pk=pk, company=company)
    quotes = project.quotes.all()
    situations = project.situations.all().order_by('-period_end')
    timesheets = project.timesheets.all()[:20]
    phases = project.phases.all()
    # select_related sur les deux FK affichees : sans cela, une ligne par
    # achat part en requete pour le fournisseur et pour l'article.
    supplies = project.supplies.select_related('supplier', 'material')
    # La main-d'oeuvre saisie a la main. Aucune FK affichee, donc aucun
    # select_related a poser : la ligne se suffit a elle-meme.
    labours = project.labours.all()

    # Le compteur de points importants non renseignés, affiché sur l'onglet
    # « Étapes ». C'est un AVERTISSEMENT et rien d'autre : rien n'est bloqué,
    # mais l'oubli se voit depuis la fiche du chantier au lieu de dormir dans
    # une sous-page que personne n'ouvre.
    from . import services_etapes as svc
    etapes_manquantes = svc.compter_les_points_manquants(project)

    # Les photos du chantier sont dispersees dans trois modeles (documents,
    # reserves, points de controle). Le COMPTEUR est calcule a chaque
    # affichage -- trois requetes legeres pour le badge de l'onglet -- mais
    # la galerie elle-meme n'est construite que si on ouvre l'onglet : elle
    # parcourt les trois sources, et la fiche d'un chantier se consulte bien
    # plus souvent qu'on ne regarde ses photos.
    from . import services_photos
    tab = request.GET.get('tab', 'info')

    ctx = {
        'project': project,
        'etapes_manquantes': etapes_manquantes,
        'quotes': quotes,
        'situations': situations,
        'timesheets': timesheets,
        'phases': phases,
        'supplies': supplies,
        'labours': labours,
        'nb_photos': services_photos.compter_les_photos(project),
        'nb_corbeille': len(
            services_photos.photos_du_chantier(
                project, corbeille=True)),
        'photos': (services_photos.photos_du_chantier(project)
                   if tab == 'photos' else None),
        # La corbeille est PURGEE a son ouverture, et pas seulement par la
        # tache periodique : la promesse « supprimee au bout de deux
        # semaines » ne doit pas dependre d'un planificateur que personne
        # n'a configure. Voir services_photos.purger_la_corbeille.
        'corbeille': (_corbeille_du_chantier(project)
                      if tab == 'corbeille' else None),
        'jours_de_corbeille': services_photos.DUREE_DE_CONSERVATION_JOURS,
        'tab': tab,
    }
    return render(request, 'btp/project_detail.html', ctx)


@login_required
def project_photo(request, pk, origine, photo_pk):
    """Sert une photo de chantier, après vérification de l'entreprise.

    POURQUOI CETTE VUE EXISTE PLUTÔT QU'UN LIEN /media/ DIRECT.

    `apps/core/media_access.py` applique un refus par défaut sous /media/ :
    seuls des préfixes nommés sont servis. `project_documents/` et
    `btp/checklists/` n'en font pas partie — délibérément, puisqu'on y
    trouve devis, contrats et documents clients. Les vignettes de la
    galerie s'affichaient donc cassées.

    La correction facile aurait été d'ajouter ces deux préfixes à la liste
    blanche. Elle aurait ouvert une fuite : cette liste ne connaît pas la
    notion d'entreprise, et n'importe quel utilisateur connecté aurait pu
    lire les documents d'une autre société en devinant une URL.

    Ici, `project` est filtré sur `request.current_company` AVANT toute
    recherche, et la photo est ensuite retrouvée par une clé étrangère
    depuis lui. Un identifiant deviné ne donne donc rien.
    """
    import mimetypes

    from django.http import FileResponse, Http404

    from . import services_photos

    company = request.current_company
    project = get_object_or_404(BTPProject, pk=pk, company=company)

    # `inclure_la_corbeille` : l'ecran de corbeille affiche les
    # vignettes de ce qu'il propose de restaurer. Sans ce drapeau,
    # elles s'afficheraient toutes cassees -- et on ne restaure pas
    # de confiance une photo qu'on ne voit pas.
    fichier = services_photos.fichier_de_la_photo(
        project, origine, photo_pk, inclure_la_corbeille=True)
    if fichier is None:
        raise Http404('Photo introuvable sur ce chantier.')

    try:
        flux = fichier.open('rb')
    except (OSError, ValueError):
        # Le fichier a disparu du disque — une sauvegarde restaurée sans les
        # médias, un déplacement manuel. 404 et non 500 : c'est une image
        # manquante, pas une panne de l'ERP.
        raise Http404('Fichier absent du stockage.')

    type_mime = mimetypes.guess_type(fichier.name)[0] or 'application/octet-stream'
    # AUCUN Cache-Control posé ici, et c'est délibéré.
    #
    # Le middleware d'apps/core impose déjà « no-cache, no-store,
    # must-revalidate » à toute réponse servie à un utilisateur connecté
    # hors /media/. Poser « private, max-age=300 » comme je l'avais fait
    # d'abord est du code mort : il est écrasé à chaque requête, et un
    # lecteur croirait pourtant que cette vue décide de son cache.
    #
    # Conséquence assumée : chaque vignette est retéléchargée à chaque
    # affichage de la galerie. Pour un écran d'administration interne c'est
    # acceptable. Si cela devenait gênant, la bonne correction serait
    # d'exempter ce préfixe dans le middleware — comme /media/ l'est déjà,
    # et pour exactement la même raison, que sa docstring explique.
    return FileResponse(flux, content_type=type_mime)


@require_POST
@login_required
def project_photo_delete(request, pk, origine, photo_pk):
    """Retire une photo du chantier.

    POST uniquement, et le chantier est filtre sur l'entreprise AVANT toute
    recherche : la suppression ne peut donc pas sortir de l'entreprise, ni
    du chantier affiche.

    Ce que « supprimer » signifie depend de l'origine -- document supprime,
    photo de reserve retiree sans toucher a la reserve, reponse d'un point
    de controle effacee sans supprimer la question. Le raisonnement est
    dans services_photos.supprimer_la_photo, et il compte : traiter les
    trois cas de la meme facon ferait disparaitre une malfacon signalee ou
    une case qu'il reste a remplir.
    """
    from . import services_photos

    company = request.current_company
    project = get_object_or_404(BTPProject, pk=pk, company=company)

    libelle = services_photos.mettre_a_la_corbeille(
        project, origine, photo_pk, utilisateur=request.user)
    if libelle is None:
        messages.error(request,
                       "Cette photo n'existe plus sur ce chantier.")
    else:
        messages.success(
            request,
            f"« {libelle} » est à la corbeille. Elle y reste "
            f"{services_photos.DUREE_DE_CONSERVATION_JOURS} jours, "
            f"le temps de changer d'avis.")

    return redirect(
        f"{reverse('btp:project_detail', args=[project.pk])}?tab=photos")


def _corbeille_du_chantier(project):
    """Ce qui attend sa suppression définitive, après purge de l'échu.

    La purge court À L'OUVERTURE de l'écran, et pas seulement dans la tâche
    périodique. La promesse faite à l'utilisateur — « supprimée
    définitivement au bout de deux semaines » — ne doit pas dépendre d'un
    planificateur que personne n'a configuré : ce dépôt a déjà livré trois
    choses que rien n'activait, dont le middleware de performance et
    l'assistant disque. Sans cela, l'écran afficherait « 0 jour restant »
    indéfiniment, sur des fichiers toujours présents.
    """
    from . import services_photos

    services_photos.purger_la_corbeille()
    return services_photos.photos_du_chantier(project, corbeille=True)


@require_POST
@login_required
def project_photo_restore(request, pk, origine, photo_pk):
    """Remet une photo de la corbeille dans la galerie.

    Meme filtrage que la mise a la corbeille : le chantier est d'abord
    borne a l'entreprise, puis la photo est cherchee depuis lui.
    """
    from . import services_photos

    company = request.current_company
    project = get_object_or_404(BTPProject, pk=pk, company=company)

    libelle = services_photos.restaurer_la_photo(project, origine, photo_pk)
    if libelle is None:
        messages.error(request,
                       "Cette photo n'est plus dans la corbeille.")
    else:
        messages.success(request, f'« {libelle} » est de retour.')

    return redirect(
        f"{reverse('btp:project_detail', args=[project.pk])}?tab=corbeille")


@login_required
def project_create(request):
    company = request.current_company
    if request.method == 'POST':
        form = BTPProjectForm(request.POST, company=company)
        if form.is_valid():
            project = form.save(commit=False)
            project.company = company
            count = BTPProject.objects.filter(company=company).count() + 1
            if not project.code:
                project.code = f'CH-{count:04d}'
            project.save()
            messages.success(request, f'Chantier "{project.name}" créé.')

            # Les étapes du modèle, s'il en a été choisi un. C'est le
            # moment utile : l'« analyse sur place » et la « commande du
            # matériel » doivent exister AVANT qu'on les oublie, pas après.
            modele = form.cleaned_data.get('template')
            if modele:
                from . import services_etapes as svc
                cree = svc.appliquer_le_modele(project, modele)
                if cree:
                    messages.info(
                        request,
                        f'{cree} étape(s) créée(s) depuis le modèle '
                        f'« {modele.name} ».')
                    return redirect('btp:project_planning', pk=project.pk)
            return redirect('btp:project_detail', pk=project.pk)
    else:
        form = BTPProjectForm(company=company)
    return render(request, 'btp/project_form.html', {'form': form, 'action': 'create'})


@login_required
def project_edit(request, pk):
    company = request.current_company
    project = get_object_or_404(BTPProject, pk=pk, company=company)
    if request.method == 'POST':
        form = BTPProjectForm(request.POST, instance=project, company=company)
        if form.is_valid():
            form.save()
            messages.success(request, 'Chantier mis à jour.')
            return redirect('btp:project_detail', pk=project.pk)
    else:
        form = BTPProjectForm(instance=project, company=company)
    return render(request, 'btp/project_form.html', {'form': form, 'project': project, 'action': 'edit'})


@login_required
def project_delete(request, pk):
    company = request.current_company
    project = get_object_or_404(BTPProject, pk=pk, company=company)
    if request.method == 'POST':
        name = project.name
        project.delete()
        messages.success(request, f'Chantier "{name}" supprimé.')
        return redirect('btp:project_list')
    return render(request, 'btp/project_confirm_delete.html', {'project': project})


# --- BTP Quotes ---

@login_required
def quote_list(request):
    company = request.current_company
    q = request.GET.get('q', '')
    status = request.GET.get('status', '')
    quotes = BTPQuote.objects.filter(company=company)
    if q:
        quotes = quotes.filter(Q(number__icontains=q) | Q(customer__name__icontains=q) | Q(subject__icontains=q))
    if status:
        quotes = quotes.filter(status=status)
    ctx = {
        'quotes': quotes,
        'q': q,
        'status': status,
        'status_choices': BTPQuote.STATUS_CHOICES,
        'total_ht': quotes.aggregate(s=Sum('total_ht'))['s'] or 0,
    }
    return render(request, 'btp/quote_list.html', ctx)


@login_required
def quote_detail(request, pk):
    company = request.current_company
    quote = get_object_or_404(BTPQuote, pk=pk, company=company)
    lines = quote.lines.all()
    ctx = {
        'quote': quote,
        'lines': lines,
        # LA MARGE, POUR L'ECRAN INTERNE SEULEMENT. Le tableau des lignes
        # reste tel quel : il sert a relire un devis destine au client, et
        # y ajouter une colonne de debourse ferait lire la marge a cote de
        # chaque prix -- a l'ecran, puis dans une impression d'ecran
        # envoyee par megarde. Le detail vit donc dans un encadre a part.
        'marge': marges.marge_du_devis(quote),
        'coefficient': marges.coefficient_du_devis(quote),
    }
    return render(request, 'btp/quote_detail.html', ctx)


def _borner_aux_fiches_de_l_entreprise(form, company, quote=None):
    """Restreint les listes deroulantes du devis aux fiches de l'entreprise.

    APPELE AUSSI EN POST, et c'est tout l'interet. Un queryset borne
    seulement a l'affichage laisse passer, a la validation, le pk d'un
    chantier ou d'un client appartenant a une autre entreprise : le nom ne
    figurerait dans aucune liste, mais le devis serait bien cree dessus.
    Les deux branches doivent donc borner, pas seulement celle qui dessine
    le formulaire.

    Le client deja choisi reste propose meme devenu inactif : sans cela,
    modifier un vieux devis deviendrait impossible le jour ou l'on archive
    son client.
    """
    clients = Customer.objects.filter(company=company, is_active=True)
    if quote is not None and quote.customer_id:
        clients = Customer.objects.filter(company=company).filter(
            Q(is_active=True) | Q(pk=quote.customer_id))
    form.fields['customer'].queryset = clients
    form.fields['project'].queryset = BTPProject.objects.filter(
        company=company)


def _chantier_demande(request, company):
    """Le chantier d'ou l'on vient, ou None.

    Le bouton « Nouveau devis » de la fiche chantier passe ?project=
    depuis toujours -- mais l'ecran ne le lisait pas : on arrivait sur une
    liste deroulante vide et il fallait retrouver son propre chantier a la
    main, sur un ecran ouvert depuis ce chantier.

    `isdigit` et non un try/except : un pk non numerique dans l'URL ferait
    lever ValueError au filtre, c'est-a-dire une erreur 500 pour une
    adresse bricolee.
    """
    brut = (request.GET.get('project') or '').strip()
    if not brut.isdigit():
        return None
    return BTPProject.objects.filter(company=company, pk=brut).first()


@login_required
def quote_create(request):
    company = request.current_company
    chantier = _chantier_demande(request, company)
    if request.method == 'POST':
        form = BTPQuoteForm(request.POST)
        _borner_aux_fiches_de_l_entreprise(form, company)
        if form.is_valid():
            quote = form.save(commit=False)
            quote.company = company
            quote.created_by = request.user
            count = BTPQuote.objects.filter(company=company).count() + 1
            quote.number = f'DEVBTP-{count:04d}'
            quote.save()
            messages.success(request, f'Devis BTP {quote.number} créé.')
            # Les trois listes du chantier, recopiees en lignes de devis.
            # Apres `quote.save()` : une ligne a besoin du devis, et le
            # devis a besoin de son numero.
            reprise = reprise_de_chantier.reprendre_le_chantier(
                quote,
                fournitures=form.cleaned_data['reprendre_fournitures'],
                main_doeuvre=form.cleaned_data['reprendre_main_doeuvre'],
                etapes=form.cleaned_data['reprendre_etapes'])
            resume = reprise.resume()
            if resume:
                messages.success(request, resume)

            # LA MARGE, APRES LA REPRISE ET JAMAIS AVANT. Les coefficients
            # travaillent sur le debourse des lignes ; il faut donc que les
            # lignes existent. Appliquer avant ne trouverait rien.
            application = marges.Application()
            if form.cleaned_data['appliquer_les_coefficients']:
                application = marges.appliquer_les_coefficients(quote)
                marge = application.resume()
                if marge:
                    messages.success(request, marge)
                elif application.applique is False:
                    # Aucune regle ne couvre ce devis : on le DIT, plutot
                    # que de laisser croire a une marge appliquee. Le devis
                    # part alors au prix de revient, ce qui est exactement
                    # ce que les avertissements de la reprise annoncent.
                    messages.info(
                        request,
                        'Aucun coefficient de marge n’est encore défini : '
                        'ce devis part au prix de revient. Renseignez-les '
                        'sur l’écran « Marges et tarifs ».')
                for alerte in application.avertissements():
                    messages.warning(request, alerte)

            # Les avertissements de la reprise APRES ceux de la marge, et
            # amputes des deux qui disent « ajoutez votre marge » quand
            # elle vient precisement d'etre ajoutee.
            for alerte in reprise.avertissements(
                    marge_appliquee=application.total > 0):
                messages.warning(request, alerte)
            return redirect('btp:quote_detail', pk=quote.pk)
    else:
        initial = {}
        if chantier is not None:
            initial = {
                'project': chantier.pk,
                'customer': chantier.customer_id,
                'subject': chantier.name,
            }
        form = BTPQuoteForm(initial=initial)
        _borner_aux_fiches_de_l_entreprise(form, company)
    return render(request, 'btp/quote_form.html', {
        'form': form,
        'action': 'create',
        'chantier': chantier,
    })


@login_required
def quote_edit(request, pk):
    company = request.current_company
    quote = get_object_or_404(BTPQuote, pk=pk, company=company)
    if request.method == 'POST':
        form = BTPQuoteForm(request.POST, instance=quote)
        _borner_aux_fiches_de_l_entreprise(form, company, quote=quote)
        if form.is_valid():
            form.save()
            messages.success(request, 'Devis BTP mis à jour.')
            return redirect('btp:quote_detail', pk=quote.pk)
    else:
        form = BTPQuoteForm(instance=quote)
        _borner_aux_fiches_de_l_entreprise(form, company, quote=quote)
    return render(request, 'btp/quote_form.html', {'form': form, 'quote': quote, 'action': 'edit'})


@login_required
def quote_pdf(request, pk):
    """Le devis BTP imprime sur le modele PDF de l'exploitant.

    Le MEME modele que les devis Ventes (`sales.QuoteTemplate`), et c'est
    delibere : une entreprise a un papier a en-tete, pas deux. Un second
    jeu de modeles obligerait a replacer chaque cadre, et les deux
    finiraient par diverger sur la meme page.

    Le modele se choisit par `?modele=` ; a defaut celui marque par defaut,
    a defaut le premier actif.
    """
    from django.http import HttpResponse
    from apps.sales.models import QuoteTemplate
    from apps.sales.quote_pdf import ModeleDevisError

    company = request.current_company
    quote = get_object_or_404(BTPQuote, pk=pk, company=company)

    modeles = QuoteTemplate.objects.filter(company=company, is_active=True)
    demande = request.GET.get('modele')
    modele = None
    if demande:
        # Le queryset est deja borne a l'entreprise : un identifiant venu
        # d'une autre societe ne designe rien.
        modele = modeles.filter(pk=demande).first()
    if modele is None:
        modele = modeles.filter(is_default=True).first() or modeles.first()

    if modele is None:
        messages.error(
            request,
            'Aucun modèle de devis actif. Déposez votre devis vierge en '
            'PDF dans Ventes ▸ Modèles de devis, puis revenez ici.')
        return redirect('btp:quote_detail', pk=pk)

    try:
        tampon = devis_pdf.remplir_le_modele(quote, modele)
    except ModeleDevisError as exc:
        messages.error(request, str(exc))
        return redirect('btp:quote_detail', pk=pk)

    reponse = HttpResponse(tampon.getvalue(), content_type='application/pdf')
    reponse['Content-Disposition'] = (
        f'inline; filename="{quote.number or "devis"}.pdf"')
    return reponse


@login_required
def quote_delete(request, pk):
    company = request.current_company
    quote = get_object_or_404(BTPQuote, pk=pk, company=company)
    if request.method == 'POST':
        quote.delete()
        messages.success(request, 'Devis BTP supprimé.')
        return redirect('btp:quote_list')
    return render(request, 'btp/quote_confirm_delete.html', {'quote': quote})


# --- Situations ---

@login_required
def situation_list(request):
    company = request.current_company
    project_id = request.GET.get('project', '')
    situations = SituationOfWorks.objects.filter(company=company)
    if project_id:
        situations = situations.filter(project_id=project_id)
    projects = BTPProject.objects.filter(company=company, status='in_progress')
    ctx = {'situations': situations, 'projects': projects, 'project_id': project_id}
    return render(request, 'btp/situation_list.html', ctx)


@login_required
def situation_detail(request, pk):
    company = request.current_company
    situation = get_object_or_404(SituationOfWorks, pk=pk, company=company)
    ctx = {'situation': situation}
    return render(request, 'btp/situation_detail.html', ctx)


@login_required
def situation_create(request):
    company = request.current_company
    if request.method == 'POST':
        form = SituationForm(request.POST)
        if form.is_valid():
            sit = form.save(commit=False)
            sit.company = company
            sit.period_amount = sit.cumulative_amount - sit.previous_amount
            if sit.project.retention_rate:
                sit.retention_amount = sit.period_amount * sit.project.retention_rate / 100
            sit.save()
            messages.success(request, f'Situation n°{sit.number} créée.')
            return redirect('btp:situation_detail', pk=sit.pk)
    else:
        form = SituationForm()
        form.fields['project'].queryset = BTPProject.objects.filter(company=company)
    return render(request, 'btp/situation_form.html', {'form': form, 'action': 'create'})


@login_required
def situation_delete(request, pk):
    company = request.current_company
    situation = get_object_or_404(SituationOfWorks, pk=pk, company=company)
    if request.method == 'POST':
        situation.delete()
        messages.success(request, 'Situation supprimée.')
        return redirect('btp:situation_list')
    return render(request, 'btp/situation_confirm_delete.html', {'situation': situation})


# --- Timesheets ---

@login_required
def timesheet_list(request):
    company = request.current_company
    project_id = request.GET.get('project', '')
    timesheets = BTPTimesheet.objects.filter(company=company)
    if project_id:
        timesheets = timesheets.filter(project_id=project_id)
    projects = BTPProject.objects.filter(company=company)
    ctx = {
        'timesheets': timesheets[:100],
        'projects': projects,
        'project_id': project_id,
    }
    return render(request, 'btp/timesheet_list.html', ctx)


@login_required
def timesheet_create(request):
    company = request.current_company
    if request.method == 'POST':
        # company= passe aussi au POST : c'est tout l'objet du bornage dans
        # __init__. L'omettre ici reproduirait exactement la fuite corrigee.
        form = BTPTimesheetForm(request.POST, company=company)
        if form.is_valid():
            ts = form.save(commit=False)
            ts.company = company
            ts.save()
            messages.success(request, 'Pointage enregistré.')
            return redirect('btp:timesheet_list')
    else:
        form = BTPTimesheetForm(company=company)
    return render(request, 'btp/timesheet_form.html', {'form': form, 'action': 'create'})


# ─── Validation des pointages ─────────────────────────────────────────────────
#
# Ces quatre vues etaient des _stub renvoyant « En cours de developpement »,
# alors que templates/btp/timesheet_list.html affichait de vrais boutons
# « Valider » et « Refuser » qui pointaient dessus. Le champ is_validated
# existait sur le modele et rien ne l'ecrivait jamais : des boutons casses,
# et un indicateur toujours faux.


def _peut_valider(request):
    """Valider les heures d'autrui demande d'encadrer.

    Sans ce controle, un salarie validerait ses propres heures, et la
    validation ne vaudrait plus rien -- autant retirer la colonne.
    """
    if request.user.is_superuser:
        return True
    profil = getattr(request.user, 'profile', None)
    role = getattr(profil, 'role', '') or ''
    return role in ('admin', 'superadmin', 'manager', 'hr_manager')


@login_required
@require_POST
def timesheet_validate(request, pk):
    company = request.current_company
    if not _peut_valider(request):
        messages.error(request, 'Seul un responsable peut valider des heures.')
        return redirect('btp:timesheet_list')
    ts = get_object_or_404(BTPTimesheet, pk=pk, company=company)
    ts.is_validated = True
    ts.validated_by = request.user
    ts.save(update_fields=['is_validated', 'validated_by'])
    messages.success(request, 'Pointage validé.')
    return redirect('btp:timesheet_list')


@login_required
@require_POST
def timesheet_reject(request, pk):
    """Retire la validation. Ne supprime pas le pointage.

    Un pointage « refuse » doit rester visible pour etre corrige : le
    detruire effacerait la seule trace de ce que le salarie avait declare,
    et la discussion n'aurait plus d'objet.
    """
    company = request.current_company
    if not _peut_valider(request):
        messages.error(request, 'Seul un responsable peut refuser des heures.')
        return redirect('btp:timesheet_list')
    ts = get_object_or_404(BTPTimesheet, pk=pk, company=company)
    ts.is_validated = False
    ts.validated_by = None
    ts.save(update_fields=['is_validated', 'validated_by'])
    messages.info(request, 'Validation retirée : le pointage reste à corriger.')
    return redirect('btp:timesheet_list')


@login_required
@require_POST
def timesheet_validate_bulk(request):
    company = request.current_company
    if not _peut_valider(request):
        messages.error(request, 'Seul un responsable peut valider des heures.')
        return redirect('btp:timesheet_list')

    # Les identifiants viennent du formulaire : le filtre sur company est
    # ce qui empeche de valider, par identifiant forge, les heures d'une
    # autre entreprise.
    ids = [valeur for valeur in request.POST.getlist('timesheet_ids') if valeur.isdigit()]
    if not ids:
        messages.warning(request, 'Aucun pointage sélectionné.')
        return redirect('btp:timesheet_list')

    nombre = BTPTimesheet.objects.filter(
        company=company, pk__in=ids, is_validated=False
    ).update(is_validated=True, validated_by=request.user)
    messages.success(request, f'{nombre} pointage(s) validé(s).')
    return redirect('btp:timesheet_list')


@login_required
def timesheet_detail(request, pk):
    company = request.current_company
    ts = get_object_or_404(
        BTPTimesheet.objects.select_related('project', 'employee', 'validated_by'),
        pk=pk, company=company)
    return render(request, 'btp/timesheet_detail.html', {
        'ts': ts,
        'peut_valider': _peut_valider(request),
        'page_title': f'Pointage du {ts.work_date:%d/%m/%Y}',
    })


def _stub(request, *args, **kwargs):
    from django.http import HttpResponse
    return HttpResponse('<h3 style="font-family:sans-serif;padding:2rem">En cours de developpement.</h3>')
quote_send = login_required(_stub)
quote_convert = login_required(_stub)

