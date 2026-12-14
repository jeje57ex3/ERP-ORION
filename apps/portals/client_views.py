"""
Vues espace client chantier — URL namespace: client_portal
"""
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.contrib.auth import login, logout, authenticate
from django.contrib.auth.models import User
from django.contrib.auth.decorators import login_required
from django.utils import timezone
from apps.core.media_access import servir_fichier_autorise
from apps.core.models import Company
from apps.btp.models import (
    BTPProject, ClientConversation, ClientMessage, MessageAttachment,
    ProjectDocument, ProjectPlanStep, ClientChangeRequest, ChangeRequestItem,
    ProjectReservation, ReservationPhoto, ClientNotification, TimeEntry,
    SiteAssignment,
)
from .models import ClientPortalAccount, ClientPortalSettings


def _get_company(request):
    """L'entreprise du client connecté, lue sur son compte portail.

    **Pourquoi pas `request.current_company`.** CompanyMiddleware le résout
    par `request.user.profile.companies`, c'est-à-dire par l'appartenance
    d'un SALARIÉ à une entreprise. Or aucun des trois chemins de création
    d'un compte portail — `signup_service.convert_signup_to_portal_account`,
    `btp/guided_quote_views.py` et `websites/electricite_wizard_views.py` —
    n'ajoute l'entreprise à ce profil. Les trois seuls `companies.add` du
    projet concernent la création d'un utilisateur ERP, les données de
    démonstration et l'installation initiale.

    Résultat mesuré : `request.current_company` restait None pour tout
    client du portail, et chaque page rendait 404. Le portail ne
    fonctionnait qu'avec les comptes de démonstration, dont le profil est
    rattaché par `create_demo_data`.

    **Et surtout : le corriger en ajoutant l'entreprise au profil du client
    serait dangereux.** `profile.companies` est ce qui fait d'un compte un
    membre de l'entreprise côté ERP ; l'y inscrire donnerait à un client
    une appartenance qu'il ne doit pas avoir. `ClientPortalAccount.company`
    porte déjà l'information, et c'est la bonne source : elle dit de quelle
    entreprise ce client est client, et rien de plus.
    """
    account = _get_portal_account(request)
    if account is not None:
        return account.company
    return getattr(request, 'current_company', None)


def _get_portal_account(request):
    if request.user.is_authenticated:
        return getattr(request.user, 'portal_account', None)
    return None


def _require_portal_login(request):
    """Redirige vers login si pas connecté au portail client.

    **UN COMPTE SANS COURRIEL VERRAIT LES CHANTIERS DE TOUT LE MONDE**, et
    c'est la raison d'être de la seconde condition.

    Tout le portail retrouve les chantiers du client par
    `customer__email=account.email`. Or `Customer.email` est déclaré
    `blank=True` — un client de BTP créé au téléphone n'en a souvent pas —
    et `ClientPortalAccount.email` vaut la chaîne vide par défaut au niveau
    de la base, quoi qu'en dise le formulaire.

    Si les deux se rencontrent, le filtre devient `customer__email=''` et
    correspond à TOUS les clients sans courriel de l'entreprise. Le compte
    verrait alors leurs chantiers, leurs documents, leurs messages et leurs
    réserves — sans qu'aucune page n'ait l'air anormale.

    Le contrôle est ici, en un seul endroit, parce que les quatorze vues du
    portail passent toutes par cette fonction. Le poser dans chacune
    reviendrait à en oublier une le jour où l'on en ajoutera une quinzième.
    """
    compte = _get_portal_account(request)
    if not request.user.is_authenticated or not compte:
        return redirect('client_portal:login')

    if not (compte.email or '').strip():
        messages.error(
            request,
            "Ce compte client n'a pas d'adresse email enregistrée. Il ne "
            "peut donc être rattaché à aucun chantier. Contactez votre "
            "interlocuteur pour la renseigner.")
        return redirect('client_portal:login')

    return None


# ─── AUTH PORTAIL ─────────────────────────────────────────────────────────────

def portal_login(request):
    """La connexion a l'espace client, aux couleurs du site visite.

    L'HABILLAGE. Cette page est UNE SEULE page pour tous les clients de
    toutes les entreprises servies par cette installation. Elle portait son
    propre dessin, qui ne ressemblait a aucun site vitrine : un client de
    Sparkling Peace cliquait sur « Espace client » depuis s-peace.com et
    arrivait sur une page sans ses couleurs, sans son logo, sans son
    en-tete. Le dessin est desormais DEDUIT du site resolu par le nom
    d'hote -- voir `apps.portals.habillage`. Un habillage ecrit en dur
    aurait habille tout le monde en electricien, SIECLE et LUNEA comprises.

    TROIS DEFAUTS CORRIGES AU PASSAGE, tous sur le chemin de cette page :

    1. `User.objects.get(email=...)` PLANTAIT. `User.email` n'est pas
       unique dans Django -- verifie, pas suppose -- donc deux comptes
       partageant une adresse levaient `MultipleObjectsReturned`, c'est-a-
       dire une erreur 500 sur la seule porte d'entree des clients. On
       filtre et on prend le premier.

    2. LES MESSAGES DISTINGUAIENT « aucun compte avec cet email » de
       « identifiants incorrects ». C'est un oracle : on apprend quelles
       adresses ont un compte en les essayant une par une. Le deuxieme
       audit de securite a ferme exactement cela sur la connexion de
       l'ERP ; la meme faute vivait ici. Un seul message desormais.

    3. AUCUNE LIMITATION D'ESSAIS. La connexion de l'ERP en a depuis le
       deuxieme audit ; celle-ci n'en avait pas -- et ce bouton la rend
       maintenant visible depuis la page d'accueil du site. On reutilise
       `apps.accounts.anti_force_brute`, le meme module, plutot que d'en
       ecrire un second qui finirait par ne plus dire la meme chose.
    """
    from apps.accounts import anti_force_brute
    from apps.portals.habillage import habillage_du_site

    company = _get_company(request) or getattr(request, 'website_company', None)
    portal_settings = ClientPortalSettings.get_for_company(company)

    email_saisi = ''

    if request.method == 'POST':
        email_saisi = (request.POST.get('email') or '').strip()
        password = request.POST.get('password') or ''

        # LE COMPTE EST CHERCHE D'ABORD, MAIS SANS VERIFIER LE MOT DE PASSE.
        #
        # `.filter().first()` et non `.get()` : voir le point 1 de la
        # docstring. `order_by('pk')` pour que deux requetes identiques
        # designent le meme compte.
        user_obj = User.objects.filter(
            email__iexact=email_saisi).order_by('pk').first()

        # L'IDENTIFIANT DU VERROU EST LE NOM D'UTILISATEUR, PAS L'ADRESSE.
        #
        # `anti_force_brute._profil` cherche par `user__username__iexact` :
        # lui passer une adresse ne trouve rien, et le verrou PAR COMPTE --
        # cinq echecs -- ne s'appliquerait jamais au portail. Seul le
        # compteur par adresse IP jouerait, vingt fois plus permissif.
        #
        # Cette recherche ne revele rien : le message de refus est le meme
        # que le compte existe ou non.
        identifiant = user_obj.username if user_obj else email_saisi

        # LE VERROU EST CONSULTE AVANT LE HACHAGE DU MOT DE PASSE. Repondre
        # vite a un essai refuse est la moitie de l'interet d'une
        # limitation ; une recherche indexee ne coute rien, un hachage si.
        #
        # `est_verrouille` REND UN TUPLE (verrouille, message), et le
        # message est DEJA REDIGE -- avec le delai restant substitue. Une
        # premiere version de ce code lisait le tuple comme un booleen : un
        # tuple non vide etant toujours vrai, TOUTE connexion etait refusee,
        # et le gabarit brut du message s'affichait avec son « {delai} »
        # litteral. Trois tests l'ont dit.
        verrouille, message_du_verrou = anti_force_brute.est_verrouille(
            request, identifiant)

        if verrouille:
            messages.error(request, message_du_verrou)
        else:
            utilisateur = None
            if user_obj is not None:
                utilisateur = authenticate(
                    request, username=user_obj.username, password=password)

            if utilisateur is not None and hasattr(utilisateur,
                                                   'portal_account'):
                anti_force_brute.effacer_les_echecs(request, identifiant)
                login(request, utilisateur)
                compte = utilisateur.portal_account
                compte.last_login = timezone.now()
                compte.save(update_fields=['last_login'])
                return redirect('client_portal:dashboard')

            # UN SEUL MESSAGE POUR TOUS LES REFUS : adresse inconnue, mot
            # de passe faux, compte sans espace client. Les distinguer
            # apprendrait a un inconnu quelles adresses ont un compte.
            #
            # `enregistrer_un_echec` rend le message du verrou s'il vient de
            # se poser, sinon une chaine vide -- et ce message est, lui
            # aussi, le meme pour tous les comptes.
            message_pose = anti_force_brute.enregistrer_un_echec(
                request, identifiant)
            messages.error(
                request,
                message_pose or 'Identifiants incorrects, ou ce compte n’a '
                                'pas d’espace client.')

    contexte = {
        'company': company,
        'portal_settings': portal_settings,
        'email_saisi': email_saisi,
    }

    habillage = habillage_du_site(request)
    if habillage:
        contexte.update(habillage)
        # L'habillage l'emporte sur le `company` devine plus haut : c'est
        # celui du site reellement visite.
        contexte['company'] = habillage.get('site').company
        return render(request, 'client_portal/habille/login.html', contexte)

    return render(request, 'client_portal/login.html', contexte)


def portal_logout(request):
    logout(request)
    return redirect('client_portal:login')


def set_password(request, uidb64, token):
    """Permet à un client invité par un admin de définir son mot de passe."""
    from django.contrib.auth.tokens import default_token_generator
    from django.utils.http import urlsafe_base64_decode
    from django.utils.encoding import force_str

    company = _get_company(request)

    try:
        uid = force_str(urlsafe_base64_decode(uidb64))
        user = User.objects.get(pk=uid)
    except (User.DoesNotExist, ValueError, TypeError, OverflowError):
        user = None

    token_valid = user is not None and default_token_generator.check_token(user, token)

    if not token_valid:
        return render(request, 'client_portal/set_password.html', {
            'company': company,
            'valid': False,
        })

    if request.method == 'POST':
        password1 = request.POST.get('password1', '')
        password2 = request.POST.get('password2', '')
        if len(password1) < 8:
            messages.error(request, 'Le mot de passe doit contenir au moins 8 caractères.')
        elif password1 != password2:
            messages.error(request, 'Les mots de passe ne correspondent pas.')
        else:
            user.set_password(password1)
            user.save(update_fields=['password'])
            account = getattr(user, 'portal_account', None)
            if account:
                account.is_email_verified = True
                account.last_login = timezone.now()
                account.save(update_fields=['is_email_verified', 'last_login'])
            login(request, user)
            messages.success(request, 'Votre mot de passe a été défini. Bienvenue !')
            return redirect('client_portal:dashboard')

    return render(request, 'client_portal/set_password.html', {
        'company': company,
        'valid': True,
    })


# ─── DASHBOARD ────────────────────────────────────────────────────────────────

def dashboard(request):
    redir = _require_portal_login(request)
    if redir:
        return redir
    company = _get_company(request)
    account = _get_portal_account(request)

    projects = list(BTPProject.objects.filter(
        company=company,
        customer__email=account.email,
    ).exclude(status__in=['lost', 'cancelled']))

    notifications = ClientNotification.objects.filter(
        client_email=account.email, is_read=False
    )[:10]

    unread_messages = ClientConversation.objects.filter(
        project__company=company,
        project__customer__email=account.email,
        unread_by_client__gt=0,
        corbeille_le__isnull=True,
    ).count()

    return render(request, 'client_portal/dashboard.html', {
        'account': account,
        'projects': projects,
        'notifications': notifications,
        'unread_messages': unread_messages,
    })


# ─── CHANTIERS ────────────────────────────────────────────────────────────────

def project_list(request):
    redir = _require_portal_login(request)
    if redir:
        return redir
    company = _get_company(request)
    account = _get_portal_account(request)
    projects = BTPProject.objects.filter(company=company, customer__email=account.email)
    return render(request, 'client_portal/project_list.html', {
        'account': account, 'projects': projects,
    })


def project_detail(request, pk):
    redir = _require_portal_login(request)
    if redir:
        return redir
    company = _get_company(request)
    account = _get_portal_account(request)
    project = get_object_or_404(BTPProject, pk=pk, company=company, customer__email=account.email)

    assignments = SiteAssignment.objects.filter(project=project, visible_to_client=True, is_active=True).select_related('employee')
    plan_steps = ProjectPlanStep.objects.filter(project=project, visible_to_client=True)
    # `corbeille_le__isnull=True` : une photo retiree de la galerie du
    # chantier ne doit plus apparaitre ici non plus. Sans ce filtre, un
    # document « supprime » resterait visible du client pendant les deux
    # semaines de conservation -- et telechargeable.
    documents = ProjectDocument.objects.filter(
        project=project, visible_to_client=True,
        corbeille_le__isnull=True)
    reservations = ProjectReservation.objects.filter(project=project)
    change_requests = ClientChangeRequest.objects.filter(project=project)
    conversations = ClientConversation.objects.filter(
        project=project, corbeille_le__isnull=True)
    time_entries = TimeEntry.objects.filter(project=project, visible_to_client=True, status='client_visible')

    status_order = ['study', 'quoted', 'won', 'in_progress', 'completed', 'invoiced']
    project_step = status_order.index(project.status) if project.status in status_order else 0

    return render(request, 'client_portal/project_detail.html', {
        'account': account, 'project': project,
        'assignments': assignments,
        'plan_steps': plan_steps,
        'documents': documents,
        'reservations': reservations,
        'change_requests': change_requests,
        'conversations': conversations,
        'time_entries': time_entries,
        'project_step': project_step,
    })


# ─── PLANNING ─────────────────────────────────────────────────────────────────

def project_planning(request, pk):
    redir = _require_portal_login(request)
    if redir:
        return redir
    company = _get_company(request)
    account = _get_portal_account(request)
    project = get_object_or_404(BTPProject, pk=pk, company=company, customer__email=account.email)
    steps = ProjectPlanStep.objects.filter(project=project, visible_to_client=True)

    if request.method == 'POST':
        step_pk = request.POST.get('validate_step')
        if step_pk:
            step = get_object_or_404(ProjectPlanStep, pk=step_pk, project=project, client_can_validate=True)
            step.validated_by_client = True
            step.validated_by_client_at = timezone.now()
            step.save()
            messages.success(request, f'Étape « {step.name} » validée.')
        return redirect('client_portal:project_planning', pk=pk)

    return render(request, 'client_portal/project_planning.html', {
        'account': account, 'project': project, 'steps': steps,
    })


# ─── DOCUMENTS ────────────────────────────────────────────────────────────────

def project_documents(request, pk):
    redir = _require_portal_login(request)
    if redir:
        return redir
    company = _get_company(request)
    account = _get_portal_account(request)
    project = get_object_or_404(BTPProject, pk=pk, company=company, customer__email=account.email)
    documents = list(
        ProjectDocument.objects.filter(project=project,
                                       visible_to_client=True,
                                       corbeille_le__isnull=True))

    # Quels documents peuvent porter une vignette. Decide ICI et non dans
    # le gabarit, et sur l'EXTENSION seule : poser une balise <img> sans le
    # savoir d'avance afficherait une vignette cassee pour un PDF ou un
    # HEIC -- le defaut que la galerie du chantier vient de corriger.
    from apps.core import miniatures
    for document in documents:
        document.apercu_possible = miniatures.peut_etre_miniaturee(
            getattr(document.file, 'name', ''))

    if request.method == 'POST' and account.can_upload:
        for f in request.FILES.getlist('files'):
            ProjectDocument.objects.create(
                project=project,
                name=f.name,
                file=f,
                doc_type='client_doc',
                visible_to_client=True,
                added_by=request.user,
            )
        messages.success(request, 'Documents ajoutés.')
        return redirect('client_portal:project_documents', pk=pk)

    return render(request, 'client_portal/project_documents.html', {
        'account': account, 'project': project, 'documents': documents,
    })


def project_document_download(request, pk, doc_pk):
    """Télécharge un document de chantier, pour le client qui y a droit.

    `project_documents/` fait partie des préfixes que /media/ refuse : un
    document de chantier appartient à un client et à une entreprise, et
    une URL devinable l'aurait rendu lisible par n'importe qui.

    Le contrôle reproduit EXACTEMENT celui de la page qui affiche la liste
    — même entreprise, même courriel de client, et `visible_to_client` —
    car un bouton de téléchargement plus permissif que la liste qui le
    porte serait une fuite d'autant plus discrète qu'aucune page ne la
    montrerait.
    """
    redir = _require_portal_login(request)
    if redir:
        return redir
    company = _get_company(request)
    account = _get_portal_account(request)
    project = get_object_or_404(
        BTPProject, pk=pk, company=company, customer__email=account.email)
    document = get_object_or_404(
        ProjectDocument, pk=doc_pk, project=project, visible_to_client=True,
        corbeille_le__isnull=True)

    return servir_fichier_autorise(document.file, document.name)


def project_document_thumbnail(request, pk, doc_pk):
    """Rend la miniature d'un document image, pour le client qui y a droit.

    POURQUOI UNE MINIATURE PLUTOT QUE LA PHOTO REDUITE PAR LE NAVIGATEUR.

    Afficher l'original dans une balise de 150 pixels donne le meme
    resultat a l'ecran et ne change rien au cout : le client telecharge
    quand meme quatre megaoctets par photo. Sur vingt photos, depuis un
    telephone, cela fait quatre-vingts megaoctets. La miniature en pese une
    trentaine de kilooctets.

    LE CONTROLE EST LE MEME QUE CELUI DE LA LISTE, mot pour mot : meme
    entreprise, meme courriel de client, et `visible_to_client`. Un apercu
    plus permissif que la page qui le porte serait une fuite d-autant plus
    discrete qu-aucun ecran ne la montrerait -- c-est le raisonnement que
    `project_document_download` applique deja, et il vaut ici a
    l-identique.

    `client_can_download` n-entre PAS dans ce controle, et c-est un choix.
    Les deux champs ne disent pas la meme chose : `visible_to_client`
    autorise a VOIR, `client_can_download` autorise a EMPORTER. Un apercu
    releve du premier. Un document dont le nom, le type et la date sont
    deja listes au client n-est pas rendu plus secret par l-absence de sa
    vignette.
    """
    from django.http import FileResponse, Http404

    from apps.core import miniatures

    redir = _require_portal_login(request)
    if redir:
        return redir
    company = _get_company(request)
    account = _get_portal_account(request)
    project = get_object_or_404(
        BTPProject, pk=pk, company=company, customer__email=account.email)
    document = get_object_or_404(
        ProjectDocument, pk=doc_pk, project=project, visible_to_client=True,
        corbeille_le__isnull=True)

    chemin = miniatures.miniature(document.file)
    if chemin is None:
        # Extension non geree, image illisible, disque plein. 404 et non
        # 500 : le gabarit ne pose une balise <img> que pour les extensions
        # miniaturables, donc ce cas reste rare et ne doit pas faire tomber
        # la page.
        raise Http404('Pas de miniature pour ce document.')

    return FileResponse(open(chemin, 'rb'), content_type='image/jpeg')


def message_attachment_download(request, pk, conv_pk, piece_pk):
    """Télécharge une pièce jointe de conversation, côté client.

    `is_internal=False` est le garde-fou central : une note interne est
    écrite par un salarié POUR ses collègues, à propos du client. La page
    de conversation la masque déjà (`messages.filter(is_internal=False)`)
    ; sans le même filtre ici, ses pièces jointes resteraient
    téléchargeables par le client dont elle parle.
    """
    redir = _require_portal_login(request)
    if redir:
        return redir
    company = _get_company(request)
    account = _get_portal_account(request)
    project = get_object_or_404(
        BTPProject, pk=pk, company=company, customer__email=account.email)
    conv = get_object_or_404(ClientConversation, pk=conv_pk, project=project,
                             corbeille_le__isnull=True)
    piece = get_object_or_404(
        MessageAttachment, pk=piece_pk, message__conversation=conv,
        message__is_internal=False,
        message__corbeille_le__isnull=True)

    return servir_fichier_autorise(piece.file, piece.name)


# ─── MESSAGERIE ───────────────────────────────────────────────────────────────

def project_messages(request, pk):
    redir = _require_portal_login(request)
    if redir:
        return redir
    company = _get_company(request)
    account = _get_portal_account(request)
    project = get_object_or_404(BTPProject, pk=pk, company=company, customer__email=account.email)
    conversations = ClientConversation.objects.filter(
        project=project, corbeille_le__isnull=True)

    if request.method == 'POST' and account.can_message:
        subject = request.POST.get('subject', 'Message chantier')
        content = request.POST.get('content', '')
        if content:
            # PAS get_or_create SUR LE SUJET SEUL. Une conversation du
            # meme sujet mise a la corbeille serait RESSUSCITEE, et le
            # message du client atterrirait dans un fil que plus aucun
            # ecran n'affiche -- ni le sien, ni celui de l'entreprise.
            conv = ClientConversation.objects.filter(
                project=project, subject=subject,
                corbeille_le__isnull=True).first()
            if conv is None:
                conv = ClientConversation.objects.create(
                    project=project, subject=subject,
                    status='open', created_by_client=True)
            msg = ClientMessage.objects.create(
                conversation=conv,
                sender_name=account.full_name,
                is_from_client=True,
                content=content,
            )
            for f in request.FILES.getlist('attachments'):
                MessageAttachment.objects.create(message=msg, file=f, name=f.name)
            conv.unread_by_manager += 1
            conv.save(update_fields=['unread_by_manager', 'updated_at'])
            messages.success(request, 'Message envoyé.')
        return redirect('client_portal:project_messages', pk=pk)

    # Marquer messages comme lus
    ClientConversation.objects.filter(
        project=project, unread_by_client__gt=0, corbeille_le__isnull=True,
    ).update(unread_by_client=0)

    return render(request, 'client_portal/project_messages.html', {
        'account': account, 'project': project, 'conversations': conversations,
    })


def conversation_detail(request, pk, conv_pk):
    redir = _require_portal_login(request)
    if redir:
        return redir
    company = _get_company(request)
    account = _get_portal_account(request)
    project = get_object_or_404(BTPProject, pk=pk, company=company, customer__email=account.email)
    conv = get_object_or_404(ClientConversation, pk=conv_pk, project=project,
                             corbeille_le__isnull=True)
    msgs = conv.messages.filter(
        is_internal=False, corbeille_le__isnull=True).select_related()

    if request.method == 'POST' and account.can_message:
        content = request.POST.get('content', '')
        if content:
            msg = ClientMessage.objects.create(
                conversation=conv,
                sender_name=account.full_name,
                is_from_client=True,
                content=content,
            )
            for f in request.FILES.getlist('attachments'):
                MessageAttachment.objects.create(message=msg, file=f, name=f.name)
            conv.unread_by_manager += 1
            conv.status = 'waiting_manager'
            conv.save()
        return redirect('client_portal:conversation_detail', pk=pk, conv_pk=conv_pk)

    conv.unread_by_client = 0
    conv.save(update_fields=['unread_by_client'])

    return render(request, 'client_portal/conversation_detail.html', {
        'account': account, 'project': project, 'conv': conv, 'msgs': msgs,
    })


# ─── RÉSERVES ─────────────────────────────────────────────────────────────────

def project_reservations(request, pk):
    redir = _require_portal_login(request)
    if redir:
        return redir
    company = _get_company(request)
    account = _get_portal_account(request)
    project = get_object_or_404(BTPProject, pk=pk, company=company, customer__email=account.email)
    reservations = ProjectReservation.objects.filter(project=project)

    if request.method == 'POST' and account.can_report_reservations:
        res = ProjectReservation.objects.create(
            project=project,
            title=request.POST.get('title', ''),
            description=request.POST.get('description', ''),
            room=request.POST.get('room', ''),
            importance=request.POST.get('importance', 'medium'),
            reported_by_client=True,
        )
        for f in request.FILES.getlist('photos'):
            ReservationPhoto.objects.create(reservation=res, photo=f)
        messages.success(request, 'Réserve signalée.')
        return redirect('client_portal:project_reservations', pk=pk)

    return render(request, 'client_portal/project_reservations.html', {
        'account': account, 'project': project, 'reservations': reservations,
    })


def reservation_photo(request, pk, photo_pk):
    """Rend la photo d'une réserve, pour le client qui y a droit.

    `reservations/` ne figure plus parmi les préfixes servis par /media/,
    et c'est en examinant CE gabarit qu'on a vu pourquoi il fallait l'en
    retirer : le niveau « authentifié » n'est pas borné par entreprise, et
    un client de portail est un compte authentifié. L'adresse brute
    laissait donc le client de l'entreprise A lire les photos de réserves
    de l'entreprise B.

    Le contrôle reproduit mot pour mot celui de la page : même entreprise,
    même courriel de client, même chantier. Il passe par le CHANTIER et
    non par la photo seule, pour que changer le numéro de la photo dans
    l'adresse ne suffise pas à sortir du chantier qu'on regarde.

    Au passage, le gabarit du portail ne protégeait pas son `<img>` par un
    `{% if photo.photo %}`, contrairement à celui de l'ERP : une ligne sans
    fichier — téléversement interrompu — faisait lever « The 'photo'
    attribute has no file associated with it » et emportait toute la page.
    Passer par `{% url %}` supprime ce risque, l'adresse ne demandant que
    la clé.
    """
    redir = _require_portal_login(request)
    if redir:
        return redir
    company = _get_company(request)
    account = _get_portal_account(request)
    project = get_object_or_404(
        BTPProject, pk=pk, company=company, customer__email=account.email)
    photo = get_object_or_404(
        ReservationPhoto, pk=photo_pk, reservation__project=project)

    return servir_fichier_autorise(photo.photo, photo.caption or None,
                                   afficher_si_image=True)


# ─── AVENANTS ─────────────────────────────────────────────────────────────────

def project_changes(request, pk):
    redir = _require_portal_login(request)
    if redir:
        return redir
    company = _get_company(request)
    account = _get_portal_account(request)
    project = get_object_or_404(BTPProject, pk=pk, company=company, customer__email=account.email)
    changes = ClientChangeRequest.objects.filter(project=project)

    if request.method == 'POST' and account.can_request_changes:
        cr = ClientChangeRequest.objects.create(
            project=project,
            title=request.POST.get('title', ''),
            description=request.POST.get('description', ''),
            requested_by_client=True,
        )
        messages.success(request, 'Demande de modification envoyée.')
        return redirect('client_portal:project_changes', pk=pk)

    return render(request, 'client_portal/project_changes.html', {
        'account': account, 'project': project, 'changes': changes,
    })


# ─── HEURES ───────────────────────────────────────────────────────────────────

def project_hours(request, pk):
    redir = _require_portal_login(request)
    if redir:
        return redir
    company = _get_company(request)
    account = _get_portal_account(request)
    project = get_object_or_404(BTPProject, pk=pk, company=company, customer__email=account.email)
    time_entries = TimeEntry.objects.filter(
        project=project, visible_to_client=True, status='client_visible'
    ).select_related('employee')
    total_hours = sum(e.hours for e in time_entries)
    return render(request, 'client_portal/project_hours.html', {
        'account': account, 'project': project,
        'time_entries': time_entries, 'total_hours': total_hours,
    })


# ─── INTERVENANTS ─────────────────────────────────────────────────────────────

def project_team(request, pk):
    redir = _require_portal_login(request)
    if redir:
        return redir
    company = _get_company(request)
    account = _get_portal_account(request)
    project = get_object_or_404(BTPProject, pk=pk, company=company, customer__email=account.email)
    assignments = SiteAssignment.objects.filter(
        project=project, visible_to_client=True, is_active=True
    ).select_related('employee', 'employee__skills', 'employee__certifications')
    return render(request, 'client_portal/project_team.html', {
        'account': account, 'project': project, 'assignments': assignments,
    })


# ─── NOTIFICATIONS ────────────────────────────────────────────────────────────

def notifications(request):
    redir = _require_portal_login(request)
    if redir:
        return redir
    account = _get_portal_account(request)
    notifs = ClientNotification.objects.filter(client_email=account.email)

    if request.method == 'POST':
        notif_pk = request.POST.get('mark_read')
        if notif_pk:
            ClientNotification.objects.filter(pk=notif_pk, client_email=account.email).update(is_read=True)
        elif request.POST.get('mark_all_read'):
            ClientNotification.objects.filter(client_email=account.email).update(is_read=True)
        return redirect('client_portal:notifications')

    return render(request, 'client_portal/notifications.html', {
        'account': account, 'notifications': notifs,
    })


# ─── LE PASSAGE OBLIGÉ : CHANGER LE CODE PROVISOIRE ──────────────────────────

def changer_mot_de_passe(request):
    """Le client remplace le code provisoire reçu par courriel.

    POURQUOI UNE VUE DU PORTAIL ET NON CELLE DE L'ERP

    `accounts:changer_mot_de_passe` fait déjà ce travail, mais son gabarit
    étend `erp_base.html` : un client d'espace client y verrait le menu de
    l'ERP, le sélecteur d'entreprise et le fil d'ariane d'un salarié. Il
    n'est pas salarié. `ChangementDeMotDePasseRequisMiddleware` route donc
    les clients de portail ici.

    L'ANCIEN MOT DE PASSE EST EXIGÉ, et ce n'est pas une rigidité : c'est le
    code reçu par courriel, donc son titulaire l'a sous les yeux. L'exiger
    prouve qu'il a bien reçu le message — une session obtenue autrement, un
    poste laissé ouvert, ne suffit pas à s'approprier le compte.

    LE NOUVEAU DOIT DIFFÉRER DE L'ANCIEN. Sans ce contrôle, ressaisir le
    code reçu satisfait le formulaire, lève l'obligation, et laisse en place
    un mot de passe engendré par la machine qui dort dans une boîte de
    réception. L'écran afficherait « mot de passe enregistré » sans que rien
    ne change.

    LES VALIDATEURS DE DJANGO S'APPLIQUENT, via `PasswordChangeForm`. La vue
    `set_password` voisine, elle, se contente de « 8 caractères minimum » :
    « 12345678 » y passe. On ne reproduit pas cette règle-là.
    """
    from django.contrib.auth import update_session_auth_hash

    from apps.accounts.forms import ChangementDeMotDePasseForm

    if not request.user.is_authenticated:
        return redirect('client_portal:login')

    account = _get_portal_account(request)
    if account is None:
        # Un salarié qui atterrirait ici n'a rien à y faire : l'ERP a son
        # propre écran, et le renvoyer dessus vaut mieux qu'un 404.
        return redirect('accounts:changer_mot_de_passe')

    profil = getattr(request.user, 'profile', None)
    obligatoire = bool(profil and profil.doit_changer_de_mot_de_passe)

    form = ChangementDeMotDePasseForm(request.user, request.POST or None)
    for champ in form.fields.values():
        champ.widget.attrs.setdefault('class', 'form-control')
    if obligatoire:
        form.fields['old_password'].label = 'Code provisoire reçu par courriel'

    if request.method == 'POST' and form.is_valid():
        utilisateur = form.save()

        # L'OBLIGATION EST LEVÉE ICI, et seulement si le formulaire a été
        # accepté. La lever à l'affichage suffirait à s'en débarrasser en
        # ouvrant la page et en la quittant.
        if obligatoire:
            profil.doit_changer_de_mot_de_passe = False
            profil.save(update_fields=['doit_changer_de_mot_de_passe'])
            request.session.pop('_avertissement_mdp_provisoire', None)

        # L'ordre compte : l'empreinte est rafraîchie APRÈS l'enregistrement.
        # La session porte une empreinte du mot de passe ; sans cela, Django
        # ferme la session à la requête SUIVANTE et le client est renvoyé à
        # la connexion juste après avoir réussi — ce qu'il lit comme un
        # échec.
        update_session_auth_hash(request, utilisateur)

        # `is_email_verified` passe à vrai : avoir saisi le code reçu par
        # courriel EST la preuve que l'adresse fonctionne. C'est ce que fait
        # déjà `set_password` pour le lien d'invitation.
        if not account.is_email_verified:
            account.is_email_verified = True
            account.save(update_fields=['is_email_verified'])

        messages.success(request, 'Votre mot de passe est enregistré. Bienvenue !')
        return redirect('client_portal:dashboard')

    return render(request, 'client_portal/changer_mot_de_passe.html', {
        'company': _get_company(request),
        'account': account,
        'form': form,
        'obligatoire': obligatoire,
    })
