"""
apps/websites/electricite_wizard_views.py — Configurateurs publics du site
Électricité (chantier + dépannage), scopés par site (site_slug dans l'URL).

Contrairement au wizard BTP global (apps.btp.guided_quote_views, monté sur
/devis-guide/), celui-ci résout l'entreprise via le site public visité plutôt
que via request.current_company (qui dépend de la session d'un utilisateur
ERP connecté et ne fonctionne pas pour un visiteur anonyme multi-tenant).
Réutilise directement les modèles et briques de apps.btp / apps.crm.
"""
import secrets

from django.contrib import messages
from django.contrib.auth.models import User
from django.http import Http404, FileResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _, override

from apps.btp.guided_quote_pdf import generate_guided_quote_pdf
from apps.btp.models import (
    BTPQuote, BTPQuoteLine, ElectricityPriceLibrary, GuidedQuoteDocument,
    GuidedQuoteEstimate, GuidedQuoteEstimateItem, GuidedQuoteRequest,
    GuidedQuotePhoto,
)
from apps.core.numbering import next_number
from apps.crm.models import Customer, Opportunity, Prospect

from .btp_public_views import _notify_erp
from .models import Website
from .public_views import _base_context, _get_ip

# ─── LES LIBELLÉS QUE LE VISITEUR LIT ───────────────────────────────────────
#
# **LE DÉFAUT CORRIGÉ.** Les sept gabarits du configurateur chargent `i18n`
# et portent une centaine de `{% trans %}` : les titres, les boutons, les
# intitulés de champs étaient donc bien traduits. Mais les CHOIX — c'est-à-
# dire tout ce que le visiteur lit et clique réellement — étaient rendus par
# `{{ label }}`, et ces libellés arrivaient du contexte en chaînes de
# caractères ordinaires. Le configurateur s'affichait ainsi avec des titres
# portugais et des options françaises.
#
# C'est le piège habituel de la traduction côté gabarit : `{% trans %}` ne
# peut traduire qu'un littéral écrit DANS le gabarit. Une valeur qui vient
# du contexte le traverse intacte, et rien ne le signale — la page s'affiche,
# simplement pas dans la bonne langue.
#
# **`gettext_lazy` et non `gettext`.** Ces listes sont évaluées à l'import du
# module, donc une fois pour toute la durée du processus, bien avant qu'on
# sache quelle langue le visiteur demande. `gettext` figerait la langue
# active au démarrage de gunicorn — en pratique le français, pour tout le
# monde et jusqu'au redémarrage. Le paresseux ne se résout qu'au moment du
# rendu.
#
# **ATTENTION SI VOUS AJOUTEZ UN LIBELLÉ ICI :** il ne sera traduit que
# lorsqu'il figurera dans les cinq catalogues de `locale/`. Enveloppé mais
# absent du catalogue, `gettext_lazy` rend le français sans broncher.

ROOM_CHOICES = [
    ('salon', _('Salon')), ('cuisine', _('Cuisine')), ('chambre', _('Chambre')),
    ('salle_de_bain', _('Salle de bain')), ('garage', _('Garage')),
    ('terrasse', _('Terrasse')), ('jardin', _('Jardin')),
    ('local_technique', _('Local technique')),
]

EQUIPMENT_CHOICES = [
    ('prises', _('Prises'), 'prise_interrupteur'),
    ('interrupteurs', _('Interrupteurs'), 'prise_interrupteur'),
    ('rj45', _('RJ45'), 'reseau'),
    ('baie_informatique', _('Baie informatique'), 'reseau'),
    ('camera', _('Caméra'), 'alarme'),
    ('alarme', _('Alarme'), 'alarme'),
    ('domotique', _('Domotique'), 'domotique'),
    ('volets_roulants', _('Volets roulants'), 'domotique'),
    ('eclairage_led', _('Éclairage LED'), 'eclairage'),
    ('spots', _('Spots'), 'eclairage'),
    ('detecteurs', _('Détecteurs'), 'alarme'),
    ('interphone', _('Interphone'), 'reseau'),
    ('visiophone', _('Visiophone'), 'reseau'),
    ('borne_ve', _('Borne de recharge VE'), 'borne_recharge'),
    ('panneaux_photovoltaiques', _('Panneaux photovoltaïques'), 'autre'),
    ('batterie', _('Batterie de stockage'), 'autre'),
]
EQUIPMENT_CATEGORY_MAP = {key: category for key, _l, category in EQUIPMENT_CHOICES}

# Le libellé par clé, pour le code qui a besoin du texte et non de la liste.
# Une seule source : deux dictionnaires écrits séparément finiraient par ne
# plus dire la même chose.
LIBELLE_EQUIPEMENT = {key: libelle for key, libelle, _c in EQUIPMENT_CHOICES}

QUALITY_MULTIPLIERS = {'standard': 1.0, 'premium': 1.25, 'luxe': 1.6}

BUILDING_TYPE_CHOICES = [
    ('house', _('Maison')), ('apartment', _('Appartement')),
    ('commercial', _('Commerce')), ('workshop', _('Industrie')),
    ('office', _('Bureau')), ('building', _('Entrepôt')),
    ('other', _('Local technique')),
]
PROJECT_TYPE_CHOICES = [
    ('installation_neuve', _('Construction')), ('renovation', _('Rénovation')),
    ('travaux', _('Extension')), ('depannage', _('Dépannage')),
    ('mise_normes', _('Maintenance')),
]

# LES GAMMES SONT REDITES ICI, et c'est un choix.
#
# `GuidedQuoteRequest.QUALITY_LEVEL_CHOICES` porte les mêmes clés avec des
# libellés français non traduits. Les envelopper SUR LE MODÈLE obligerait à
# une migration — Django voit un changement de `choices` — pour un effet nul
# en base, et changerait du même coup l'affichage dans l'ERP, qui n'est pas
# le sujet ici.
#
# Le risque de cette duplication est qu'elle divorce du modèle sans que
# personne ne le voie. `test_configurateur_traduit.py` compare donc les clés
# des deux listes et échoue si elles divergent.
GAMMES_CHOICES = [
    ('standard', _('Standard')),
    ('premium', _('Premium')),
    ('luxe', _('Luxe')),
]

# REMONTÉES AU NIVEAU DU MODULE depuis le corps de `wizard_step2`, où elles
# étaient reconstruites à chaque requête. Deux raisons :
#
# 1. `gettext_lazy` dans un corps de fonction fonctionnerait, mais la liste
#    serait recréée à chaque affichage pour un contenu immuable.
# 2. Surtout, un libellé écrit au milieu d'une vue échappe au regard : ces
#    six-là étaient les seuls du configurateur à n'être nulle part ailleurs,
#    et c'est précisément pour cela qu'on ne les voyait pas.
PANNES_CHOICES = [
    ('no_power_all', _('Plus de courant dans tout le logement')),
    ('no_power_room', _('Plus de courant dans une pièce')),
    ('breaker', _('Disjoncteur qui saute')),
    ('dead_outlet', _('Prise qui ne fonctionne plus')),
    ('panel_issue', _('Tableau électrique problématique')),
    ('other', _('Autre problème')),
]


def _get_electricite_site(site_slug):
    """Le site électricité désigné par cette adresse.

    QUATRE TENTATIVES, ET C'EST UNE CORRECTION.

    Cette fonction ne cherchait que par le slug de l'ENTREPRISE, alors que
    les pages génériques du même préfixe (`_get_site` dans public_views)
    acceptent d'abord le slug du SITE puis celui de l'entreprise. Un site
    dont le slug diffère de celui de son entreprise était donc joignable
    sur « /sites/<slug>/ » et rendait 404 sur « /sites/<slug>/electricite/ »
    — pour la même machine, la même entreprise, à un segment près.

    On essaie donc les deux désignations, en préférant à chaque fois un
    site réellement de type « electricite » : servir ce dessin à une
    boutique afficherait une page d'électricien sur un site de vente.
    """
    recherches = (
        {'slug': site_slug, 'site_type': 'electricite'},
        {'company__slug': site_slug, 'site_type': 'electricite'},
        {'slug': site_slug},
        {'company__slug': site_slug},
    )
    for criteres in recherches:
        site = Website.objects.filter(is_active=True, **criteres).first()
        if site is not None:
            return site
    raise Http404


def _wizard_context(site):
    ctx = _base_context(site)
    ctx.update({
        'room_choices': ROOM_CHOICES,
        'equipment_choices': EQUIPMENT_CHOICES,
        'building_type_choices': BUILDING_TYPE_CHOICES,
        'project_type_choices': PROJECT_TYPE_CHOICES,
        'quality_choices': GAMMES_CHOICES,
    })
    return ctx


# ─── STEP 1 : type de bâtiment + type de projet ────────────────────────────────

def wizard_start(request, site_slug):
    site = _get_electricite_site(site_slug)
    if request.method == 'POST':
        request.session['elec_building_type'] = request.POST.get('building_type', '')
        request.session['elec_request_type'] = request.POST.get('request_type', 'depannage')
        request.session['elec_answers'] = {}
        return redirect('public_websites:electricite_wizard_step2', site_slug=site_slug)
    return render(request, 'websites/public/electricite/wizard/step1_type.html', _wizard_context(site))


# ─── STEP 2 : dépannage (court) OU configurateur de chantier (9 sous-étapes) ───

def wizard_step2(request, site_slug):
    site = _get_electricite_site(site_slug)
    request_type = request.session.get('elec_request_type', 'depannage')

    if request.method == 'POST':
        answers = request.session.get('elec_answers', {})
        if request_type == 'depannage':
            answers.update({
                'urgency': request.POST.get('urgency', 'normal'),
                'problem_type': request.POST.get('problem_type', ''),
                'safety_issue': request.POST.get('safety_issue', 'no'),
                'has_photo': bool(request.POST.get('has_photo')),
                'availability': request.POST.get('availability', ''),
            })
        else:
            answers.update({
                'surface': request.POST.get('surface', ''),
                'rooms': {key: request.POST.get(f'room_{key}', '0') for key, _libelle in ROOM_CHOICES},
                'equipments': request.POST.getlist('equipments'),
                'comments': request.POST.get('comments', ''),
            })
            request.session['elec_quality_level'] = request.POST.get('quality_level', 'standard')
        request.session['elec_answers'] = answers
        request.session['elec_urgency'] = answers.get('urgency', 'normal')
        return redirect('public_websites:electricite_wizard_step3', site_slug=site_slug)

    ctx = _wizard_context(site)
    ctx['request_type'] = request_type
    ctx['building_type'] = request.session.get('elec_building_type', '')
    ctx['problem_type_choices'] = PANNES_CHOICES
    tpl = 'step2_depannage.html' if request_type == 'depannage' else 'step2_chantier.html'
    return render(request, f'websites/public/electricite/wizard/{tpl}', ctx)


# ─── STEP 3 : contact ───────────────────────────────────────────────────────────

def wizard_step3(request, site_slug):
    site = _get_electricite_site(site_slug)
    if request.method == 'POST':
        request.session['elec_contact'] = {
            'first_name': request.POST.get('first_name', ''),
            'last_name': request.POST.get('last_name', ''),
            'email': request.POST.get('email', ''),
            'phone': request.POST.get('phone', ''),
            'address': request.POST.get('address', ''),
            'zip_code': request.POST.get('zip_code', ''),
            'city': request.POST.get('city', ''),
            'client_notes': request.POST.get('client_notes', ''),
            'create_portal': request.POST.get('create_portal') == 'on',
        }
        return redirect('public_websites:electricite_wizard_step4', site_slug=site_slug)
    ctx = _wizard_context(site)
    ctx['request_type'] = request.session.get('elec_request_type', 'depannage')
    return render(request, 'websites/public/electricite/wizard/step3_contact.html', ctx)


# ─── STEP 4 : récapitulatif + envoi (calcul + sync CRM + devis + PDF) ─────────

def wizard_step4(request, site_slug):
    site = _get_electricite_site(site_slug)
    company = site.company
    request_type = request.session.get('elec_request_type', 'depannage')
    answers = request.session.get('elec_answers', {})
    contact = request.session.get('elec_contact', {})
    building_type = request.session.get('elec_building_type', '')
    quality_level = request.session.get('elec_quality_level', 'standard')

    if request.method == 'POST':
        quote_request = GuidedQuoteRequest.objects.create(
            company=company,
            request_type=request_type,
            urgency=answers.get('urgency', 'normal'),
            client_first_name=contact.get('first_name', ''),
            client_last_name=contact.get('last_name', ''),
            client_email=contact.get('email', ''),
            client_phone=contact.get('phone', ''),
            address=contact.get('address', ''),
            zip_code=contact.get('zip_code', ''),
            city=contact.get('city', ''),
            property_type=building_type,
            surface=answers.get('surface', ''),
            quality_level=quality_level,
            answers=answers,
            client_notes=contact.get('client_notes', ''),
            create_portal_account=contact.get('create_portal', False),
        )

        if contact.get('create_portal') and contact.get('email'):
            _create_portal_account(company, contact, request)

        estimate = _calculate_electricite_estimate(company, quote_request)
        _create_crm_lead_from_guided_quote(company, quote_request)
        _auto_create_btp_quote(company, quote_request, estimate)

        _notify_erp(
            site,
            title=f'Nouvelle demande {quote_request.get_request_type_display()} — {quote_request.reference}',
            message=f'{quote_request.client_full_name} ({quote_request.client_phone or quote_request.client_email})',
            notif_type_label='Demande électricité',
            source='electricite_wizard',
            priority='urgent' if quote_request.is_urgent else 'normal',
        )

        for k in ['elec_building_type', 'elec_request_type', 'elec_answers', 'elec_contact', 'elec_urgency', 'elec_quality_level']:
            request.session.pop(k, None)
        request.session['elec_last_request_pk'] = quote_request.pk
        return redirect('public_websites:electricite_wizard_success', site_slug=site_slug)

    ctx = _wizard_context(site)
    ctx.update({
        'request_type': request_type, 'answers': answers, 'contact': contact,
        'building_type': building_type, 'quality_level': quality_level,
    })
    return render(request, 'websites/public/electricite/wizard/step4_recap.html', ctx)


def _create_portal_account(company, contact, request=None):
    """Ouvre l'espace client du prospect et LUI ENVOIE SON CODE.

    CE QUE CETTE FONCTION FAISAIT, ET QUI ÉTAIT UN DÉFAUT COMPLET :

        pwd = secrets.token_urlsafe(12)
        user = User.objects.create_user(..., password=pwd, ...)

    `pwd` était une variable locale, jamais envoyée nulle part et perdue à
    la sortie. Chaque prospect qui remplissait ce configurateur recevait
    donc un compte d'espace client ACTIF auquel il ne pouvait JAMAIS se
    connecter. Rien ne le signalait — ni à lui, ni à l'entreprise.

    `apps/btp/guided_quote_views.py` portait la même fonction, au même
    défaut, à l'espacement près. Les deux appellent désormais un seul
    service, qui engendre le code, le pose, et l'envoie par courriel.
    """
    from apps.portals.services.acces_portail import (
        creer_un_compte_depuis_un_devis,
    )

    creer_un_compte_depuis_un_devis(company, contact, request=request)


def _calculate_electricite_estimate(company, quote_request):
    """Calcul étendu : pièces, équipements (multi), niveau de gamme, dépannage."""
    answers = quote_request.answers or {}
    multiplier = QUALITY_MULTIPLIERS.get(quote_request.quality_level, 1.0)
    items = []
    total_min = total_avg = total_max = 0.0

    def add(category, desc, qty=1, name_filter=None):
        nonlocal total_min, total_avg, total_max
        qs = ElectricityPriceLibrary.objects.filter(company=company, category=category, is_active=True)
        if name_filter:
            qs = qs.filter(name__icontains=name_filter)
        price_item = qs.first()
        if not price_item or not qty:
            return
        items.append({'item': price_item, 'qty': qty, 'desc': desc})
        total_min += float(price_item.price_min) * qty
        total_avg += float(price_item.price_avg) * qty
        total_max += float(price_item.price_max) * qty

    if quote_request.request_type == 'depannage':
        add('deplacement', 'Déplacement')
        add('diagnostic', 'Diagnostic panne')
        if quote_request.urgency == 'urgent':
            add('forfait', 'Majoration urgence', name_filter='urgent')
        add('main_oeuvre', "Main-d'œuvre estimée (1h)")
    else:
        # CE QUI EST ENREGISTRÉ RESTE EN FRANÇAIS, et c'est délibéré.
        #
        # `add()` écrit ces libellés dans des `GuidedQuoteEstimateItem`, donc
        # en base : ils deviennent les lignes du devis que l'exploitant lit
        # dans l'ERP et qui partent dans le PDF. Depuis que
        # `EQUIPMENT_CHOICES` porte des libellés traduits paresseusement, la
        # simple conversion en chaîne les résoudrait dans la langue du
        # VISITEUR — un devis en portugais ou en allemand dans un ERP tenu
        # en français, selon qui a rempli le formulaire ce jour-là.
        #
        # `override` fixe donc la langue du texte stocké. La traduction sert
        # à l'écran du visiteur ; l'enregistrement sert à l'entreprise, et
        # les deux n'ont pas le même lecteur.
        #
        # `settings.LANGUAGE_CODE` plutôt que « fr » en dur : si
        # l'installation change de langue de référence, les devis suivent.
        from django.conf import settings as reglages

        plan = (answers.get('plan_3d') or {}).get('objets') or []

        if plan:
            # ── LE PLAN A COMPTÉ, ON NE RECOMPTE PAS ──────────────────────
            #
            # `plan3d_vers_le_devis` remplit AUSSI `answers['equipments']`
            # avec les catégories posées, pour que les étapes suivantes du
            # configurateur restent lisibles. Passer malgré tout dans la
            # boucle ci-dessous ajouterait une ligne de bibliothèque par
            # catégorie EN PLUS des lignes du plan : douze prises posées
            # seraient facturées douze fois, plus une fois « prises ».
            #
            # Les quantités viennent donc du plan, une ligne par couple
            # matériel + finition. Le prix aussi : il est ferme, il sort du
            # catalogue de l'entreprise, et non d'une fourchette.
            groupes = {}
            for objet in plan:
                cle = (objet.get('produit'), objet.get('finition'))
                groupe = groupes.setdefault(cle, {
                    'desc': f"{objet.get('produit_nom', '')} — "
                            f"{objet.get('finition_nom', '')}".strip(' —'),
                    'categorie': objet.get('categorie') or 'autre',
                    'pu': float(objet.get('prix_ht') or 0),
                    'qty': 0,
                })
                groupe['qty'] += 1

            for groupe in groupes.values():
                pu = groupe['pu']
                if not pu:
                    # Un matériel laissé à zéro dans le catalogue n'est pas
                    # un matériel gratuit : on retombe sur la bibliothèque
                    # de prix de sa catégorie plutôt que d'offrir la ligne.
                    repli = ElectricityPriceLibrary.objects.filter(
                        company=company, category=groupe['categorie'],
                        is_active=True).first()
                    if repli is None:
                        continue
                    pu = float(repli.price_avg)
                montant = pu * groupe['qty']
                items.append({'item': None, 'qty': groupe['qty'],
                              'desc': groupe['desc'], 'pu': pu, 'unite': 'u'})
                total_min += montant
                total_avg += montant
                total_max += montant
        else:
            for eq_key in answers.get('equipments', []):
                category = EQUIPMENT_CATEGORY_MAP.get(eq_key, 'autre')
                with override(reglages.LANGUAGE_CODE):
                    label = str(LIBELLE_EQUIPEMENT.get(eq_key, eq_key))
                add(category, label)

        rooms = answers.get('rooms', {}) or {}
        nb_rooms = sum(int(v or 0) for v in rooms.values())
        if nb_rooms:
            add('installation', f'Installation électrique par pièce ({nb_rooms} pièce(s))', qty=nb_rooms)

        if not items:
            surface_key = answers.get('surface', '')
            qty = 50 if 'less' in surface_key or '30' in surface_key else 80 if '60' in surface_key else 100
            add('renovation', f'Rénovation électrique (estimation {qty} m²)', qty=qty)

    total_min *= multiplier
    total_avg *= multiplier
    total_max *= multiplier

    vat = 0.20
    estimate = GuidedQuoteEstimate.objects.create(
        request=quote_request,
        amount_min_ht=round(total_min, 2), amount_avg_ht=round(total_avg, 2), amount_max_ht=round(total_max, 2),
        labor_amount=round(total_avg * 0.6, 2), materials_amount=round(total_avg * 0.4, 2),
        travel_amount=round(50 if quote_request.request_type == 'depannage' else 0, 2),
        urgency_surcharge=round(total_avg * 0.25 if quote_request.urgency == 'urgent' else 0, 2),
        total_ttc=round(total_avg * (1 + vat), 2),
        duration_min_days=0.5 if quote_request.request_type == 'depannage' else 1,
        duration_max_days=1 if quote_request.request_type == 'depannage' else 5,
    )
    for order, it in enumerate(items):
        # UNE LIGNE DU PLAN N'A PAS D'ARTICLE DE BIBLIOTHÈQUE, et le champ
        # l'autorise (`SET_NULL`). Lire `it['item'].unit` sans distinction
        # levait donc une AttributeError sur la toute première ligne venue
        # du plan — c'est-à-dire exactement sur le chemin qu'on vient
        # d'ouvrir. Le prix du plan est déjà ferme : le multiplicateur de
        # gamme s'y applique comme ailleurs, mais il ne se relit pas dans
        # une fourchette qui n'existe pas.
        article = it['item']
        if article is None:
            unite = it.get('unite', 'u')
            pu = float(it.get('pu', 0))
        else:
            unite = article.unit
            pu = float(article.price_avg)
        GuidedQuoteEstimateItem.objects.create(
            estimate=estimate, price_item=article, description=it['desc'],
            quantity=it['qty'], unit=unite,
            unit_price_avg=round(pu * multiplier, 2), order=order,
        )
    return estimate


def _create_crm_lead_from_guided_quote(company, quote_request):
    """Crée Customer (requis par BTPQuote) + Prospect/Opportunity (suivi commercial)."""
    try:
        customer = Customer.objects.create(
            company=company, customer_type='individual',
            name=quote_request.client_full_name or quote_request.client_email,
            contact_name=quote_request.client_full_name,
            email=quote_request.client_email, phone=quote_request.client_phone,
            address=quote_request.address, city=quote_request.city, zip_code=quote_request.zip_code,
            notes=f'Créé automatiquement depuis le configurateur — {quote_request.reference}',
        )
        quote_request.crm_customer_id = customer.pk

        prospect = Prospect.objects.create(
            company=company, name=quote_request.client_full_name,
            contact_name=quote_request.client_full_name,
            email=quote_request.client_email, phone=quote_request.client_phone,
            city=quote_request.city, status='qualified', source='website_electricite',
            notes=f'Demande {quote_request.get_request_type_display()} — {quote_request.client_notes}',
        )
        quote_request.crm_prospect = prospect

        Opportunity.objects.create(
            company=company, name=f'{quote_request.get_request_type_display()} — {quote_request.reference}',
            prospect=prospect, stage='prospecting', probability=20,
            notes=quote_request.client_notes,
        )
        quote_request.save(update_fields=['crm_customer_id', 'crm_prospect'])
    except Exception:
        pass


def _auto_create_btp_quote(company, quote_request, estimate):
    """Auto-génère un devis BTP brouillon à partir de l'estimation, avec ses lignes."""
    if not quote_request.crm_customer_id:
        return None
    try:
        quote = BTPQuote.objects.create(
            company=company, customer_id=quote_request.crm_customer_id,
            number=next_number(company, 'quote') or '',
            subject=f'Devis suite demande {quote_request.reference}',
            status='draft',
            validity_date=timezone.now().date(),
            notes=f'Généré automatiquement depuis le configurateur en ligne ({quote_request.reference}).',
        )
        if estimate:
            for order, item in enumerate(estimate.items.all().order_by('order')):
                BTPQuoteLine.objects.create(
                    quote=quote, description=item.description, unit=item.unit,
                    quantity=item.quantity, unit_price=item.unit_price_avg,
                    total_ht=item.total_avg, order=order,
                )
            quote.total_ht = estimate.amount_avg_ht
            quote.total_tva = round(float(estimate.amount_avg_ht) * 0.20, 2)
            quote.total_ttc = estimate.total_ttc
            quote.save(update_fields=['total_ht', 'total_tva', 'total_ttc'])
        quote_request.btp_quote = quote
        quote_request.status = 'quote_created'
        quote_request.save(update_fields=['btp_quote', 'status'])
        return quote
    except Exception:
        return None


def wizard_success(request, site_slug):
    site = _get_electricite_site(site_slug)
    quote_pk = request.session.get('elec_last_request_pk')
    quote_request = None
    estimate = None
    if quote_pk:
        try:
            quote_request = GuidedQuoteRequest.objects.get(pk=quote_pk, company=site.company)
            estimate = getattr(quote_request, 'estimate', None)
        except GuidedQuoteRequest.DoesNotExist:
            pass
    ctx = _wizard_context(site)
    ctx.update({'quote_request': quote_request, 'estimate': estimate})
    return render(request, 'websites/public/electricite/wizard/success.html', ctx)


def wizard_upload_photos(request, site_slug, pk):
    site = _get_electricite_site(site_slug)
    quote_request = get_object_or_404(GuidedQuoteRequest, pk=pk, company=site.company)
    if request.method == 'POST':
        for f in request.FILES.getlist('photos'):
            GuidedQuotePhoto.objects.create(request=quote_request, photo=f, caption=request.POST.get('caption', ''))
        for f in request.FILES.getlist('documents'):
            GuidedQuoteDocument.objects.create(request=quote_request, file=f, name=f.name)
        messages.success(request, 'Fichiers ajoutés avec succès.')
        return redirect('public_websites:electricite_wizard_success', site_slug=site_slug)
    ctx = _wizard_context(site)
    ctx['quote_request'] = quote_request
    return render(request, 'websites/public/electricite/wizard/upload_photos.html', ctx)


def wizard_pdf(request, site_slug, pk):
    site = _get_electricite_site(site_slug)
    quote_request = get_object_or_404(GuidedQuoteRequest, pk=pk, company=site.company)
    public_url = request.build_absolute_uri(
        reverse('public_websites:electricite_wizard_success', args=[site_slug])
    )
    buf = generate_guided_quote_pdf(quote_request, public_url=public_url)
    return FileResponse(buf, as_attachment=True, filename=f'pre-devis-{quote_request.reference}.pdf',
                         content_type='application/pdf')
