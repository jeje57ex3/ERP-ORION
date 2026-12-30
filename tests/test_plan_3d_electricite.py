# -*- coding: utf-8 -*-
"""Le plan 3D de la vitrine électricité, et ce qu'il envoie au devis.

CE QUE CE FICHIER GARDE EN PRIORITÉ — et ce n'est pas le dessin.

Le plan est une page PUBLIQUE qui alimente un pré-devis, lequel devient une
demande dans l'ERP puis une ligne de devis. Trois choses peuvent donc mal
tourner sans que rien ne s'affiche en rouge :

1. **Le prix pourrait venir du navigateur.** Il vient du catalogue en base.
   Un visiteur qui poste une borne de recharge à un euro doit voir le prix
   du catalogue, pas le sien.
2. **Le catalogue d'une autre entreprise pourrait fuir.** L'adresse porte un
   slug ; le catalogue est borné à l'entreprise DU SITE, jamais à un
   paramètre reçu.
3. **Les quantités pourraient être comptées deux fois.** Le plan remplit
   aussi `answers['equipments']`, que l'ancien chiffrage parcourait. Douze
   prises posées seraient facturées douze fois, PLUS une fois « prises ».

Le reste — la pièce, les murs, les finitions — est vérifié parce qu'un
matériel invisible sur le plan est un matériel qu'on ne vend pas.
"""
import io
import json
import os
import re

import pytest
from django.urls import reverse

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# ─── Décor ──────────────────────────────────────────────────────────────────

@pytest.fixture
def vitrine(db):
    """Un site électricité, son catalogue, et une AUTRE entreprise à côté.

    La seconde entreprise n'est pas décorative : sans elle, aucun test de
    cloisonnement ne mesure quoi que ce soit — tout appartiendrait à la
    seule entreprise existante et une requête non filtrée passerait.
    """
    from apps.core.models import Company
    from apps.websites.models import Website
    from apps.websites.models_catalogue_elec import ElecProduct, ElecProductFinish

    maison = Company.objects.create(name='Sparkling Peace', slug='s-peace')
    ailleurs = Company.objects.create(name='Autre Élec', slug='autre-elec')

    site = Website.objects.create(
        company=maison, name='SPARKLING PEACE', slug='s-peace-elec',
        site_type='electricite', is_active=True)
    site_ailleurs = Website.objects.create(
        company=ailleurs, name='AUTRE', slug='autre-elec-site',
        site_type='electricite', is_active=True)

    def materiel(company, nom, **extra):
        produit = ElecProduct.objects.create(
            company=company, name=nom, slug=nom.lower().replace(' ', '-'),
            category=extra.pop('category', 'prise_interrupteur'),
            mounting=extra.pop('mounting', 'mur'),
            width_mm=extra.pop('width_mm', 80),
            height_mm=extra.pop('height_mm', 80),
            unit_price_ht=extra.pop('unit_price_ht', 38),
            **extra)
        return produit

    prise = materiel(maison, 'Prise 2P+T')
    blanc = ElecProductFinish.objects.create(
        product=prise, name='Blanc', color_hex='#F2F2F0',
        accent_hex='#E3E3DF', is_default=True)
    titane = ElecProductFinish.objects.create(
        product=prise, name='Titane', color_hex='#B9BCC0',
        accent_hex='#90959B', price_supplement_ht=7)

    spot = materiel(maison, 'Spot LED', category='eclairage',
                    mounting='plafond', unit_price_ht=45)
    spot_blanc = ElecProductFinish.objects.create(
        product=spot, name='Blanc', color_hex='#FFFFFF',
        accent_hex='#EEEEEE', is_default=True)

    # Un matériel SANS finition : la vue publique doit l'écarter.
    muet = materiel(maison, 'Materiel sans finition', unit_price_ht=99)

    # Et le catalogue du voisin, qui ne doit jamais apparaître.
    voisin = materiel(ailleurs, 'Prise du voisin', unit_price_ht=1234)
    voisin_finition = ElecProductFinish.objects.create(
        product=voisin, name='Rouge', color_hex='#FF0000',
        accent_hex='#AA0000', is_default=True)

    return {
        'maison': maison, 'ailleurs': ailleurs,
        'site': site, 'site_ailleurs': site_ailleurs,
        'prise': prise, 'blanc': blanc, 'titane': titane,
        'spot': spot, 'spot_blanc': spot_blanc,
        'muet': muet, 'voisin': voisin, 'voisin_finition': voisin_finition,
    }


def _url_plan(site):
    return reverse('public_websites:electricite_plan3d',
                   kwargs={'site_slug': site.slug})


def _url_devis(site):
    return reverse('public_websites:electricite_plan3d_devis',
                   kwargs={'site_slug': site.slug})


def _poser(produit, finition, piece='salon', surface='mur', x=50, y=30):
    return {'produit': produit.pk, 'finition': finition.pk, 'piece': piece,
            'surface': surface, 'x_pct': x, 'y_pct': y}


# ─── 1. Le cloisonnement, d'abord ───────────────────────────────────────────

@pytest.mark.django_db
def test_le_catalogue_d_une_autre_entreprise_n_apparait_jamais(client, vitrine):
    """LA GARANTIE LA PLUS IMPORTANTE DE CE FICHIER."""
    reponse = client.get(_url_plan(vitrine['site']))

    assert reponse.status_code == 200
    contenu = reponse.content.decode('utf-8')
    assert 'Prise 2P+T' in contenu
    assert 'Prise du voisin' not in contenu
    assert '1234' not in contenu


@pytest.mark.django_db
def test_un_materiel_du_voisin_poste_sur_ce_site_est_ignore(client, vitrine):
    """Le filtre ne tient pas qu'à l'affichage : il tient aussi à l'envoi."""
    reponse = client.post(
        _url_devis(vitrine['site']),
        data=json.dumps({'objets': [_poser(vitrine['voisin'],
                                           vitrine['voisin_finition'])]}),
        content_type='application/json')

    # Aucun objet retenu : la demande est refusée plutôt que vidée en
    # silence, sans quoi le visiteur partirait au devis avec un plan nu.
    assert reponse.status_code == 400
    assert reponse.json()['ok'] is False


# ─── 2. Le prix ne vient jamais du navigateur ───────────────────────────────

@pytest.mark.django_db
def test_le_prix_poste_par_le_visiteur_est_ignore(client, vitrine):
    """Un prix reçu du navigateur ne doit JAMAIS entrer dans le pré-devis."""
    charge = {'objets': [dict(_poser(vitrine['prise'], vitrine['blanc']),
                              prix_ht=1, produit_nom='Gratuit')]}
    reponse = client.post(_url_devis(vitrine['site']),
                          data=json.dumps(charge),
                          content_type='application/json')

    assert reponse.status_code == 200
    plan = client.session['elec_answers']['plan_3d']['objets']
    assert len(plan) == 1
    # 38 € du catalogue, et non 1 € du message.
    assert plan[0]['prix_ht'] == pytest.approx(38.0)
    assert plan[0]['produit_nom'] == 'Prise 2P+T'


@pytest.mark.django_db
def test_le_supplement_de_finition_vient_aussi_de_la_base(client, vitrine):
    client.post(_url_devis(vitrine['site']),
                data=json.dumps({'objets': [_poser(vitrine['prise'],
                                                   vitrine['titane'])]}),
                content_type='application/json')

    plan = client.session['elec_answers']['plan_3d']['objets']
    assert plan[0]['prix_ht'] == pytest.approx(45.0)  # 38 + 7


@pytest.mark.django_db
def test_une_finition_d_un_autre_produit_est_refusee(client, vitrine):
    """Le couple produit/finition se vérifie, il ne se fait pas confiance.

    La finition « Blanc » du spot existe bel et bien, et appartient bien à
    l'entreprise du site : seul le RATTACHEMENT est faux. C'est exactement
    le cas qu'un filtre par entreprise seul laisserait passer, et il
    donnerait un supplément sans rapport avec le matériel posé.
    """
    reponse = client.post(
        _url_devis(vitrine['site']),
        data=json.dumps({'objets': [_poser(vitrine['prise'],
                                           vitrine['spot_blanc'])]}),
        content_type='application/json')

    assert reponse.status_code == 400


# ─── 3. Le plan compte, et il ne compte qu'une fois ─────────────────────────

@pytest.mark.django_db
def test_douze_prises_posees_font_douze_prises_au_devis(client, vitrine):
    """CE QUE LE PLAN APPORTE, ET QUE LES CASES À COCHER NE FAISAIENT PAS.

    L'ancien configurateur comptait UNE unité par case cochée : douze
    prises et une prise donnaient le même pré-devis.
    """
    from apps.btp.models import GuidedQuoteRequest
    from apps.websites.electricite_wizard_views import (
        _calculate_electricite_estimate,
    )

    objets = [_poser(vitrine['prise'], vitrine['blanc']) for _ in range(12)]
    client.post(_url_devis(vitrine['site']),
                data=json.dumps({'objets': objets}),
                content_type='application/json')

    demande = GuidedQuoteRequest.objects.create(
        company=vitrine['maison'], request_type='travaux',
        quality_level='standard',
        answers=client.session['elec_answers'])
    estimation = _calculate_electricite_estimate(vitrine['maison'], demande)

    lignes = list(estimation.items.all())
    materiel = [l for l in lignes if 'Prise 2P+T' in l.description]
    assert len(materiel) == 1, 'un seul regroupement produit + finition'
    assert materiel[0].quantity == 12
    assert float(materiel[0].unit_price_avg) == pytest.approx(38.0)
    assert float(materiel[0].total_avg) == pytest.approx(456.0)


@pytest.mark.django_db
def test_le_plan_ne_se_recompte_pas_par_les_cases_d_equipement(client, vitrine):
    """LE DOUBLE COMPTAGE, QUI NE SE SERAIT VU QU'À LA FACTURE.

    `plan3d_vers_le_devis` remplit aussi `answers['equipments']`, pour que
    les étapes suivantes restent lisibles. L'ancienne boucle de chiffrage
    aurait ajouté une ligne de bibliothèque PAR CATÉGORIE, en plus des
    lignes du plan.
    """
    from apps.btp.models import ElectricityPriceLibrary, GuidedQuoteRequest
    from apps.websites.electricite_wizard_views import (
        _calculate_electricite_estimate,
    )

    # Une bibliothèque de prix existe, et c'est elle qui aurait servi.
    ElectricityPriceLibrary.objects.create(
        company=vitrine['maison'], name='Prises (forfait)', category='prise_interrupteur',
        price_min=100, price_avg=200, price_max=300, unit='u', is_active=True)

    client.post(_url_devis(vitrine['site']),
                data=json.dumps({'objets': [
                    _poser(vitrine['prise'], vitrine['blanc'])]}),
                content_type='application/json')

    answers = client.session['elec_answers']
    assert 'prise_interrupteur' in answers['equipments'], \
        'le decor du test manquerait sa cible'

    demande = GuidedQuoteRequest.objects.create(
        company=vitrine['maison'], request_type='travaux',
        quality_level='standard', answers=answers)
    estimation = _calculate_electricite_estimate(vitrine['maison'], demande)

    descriptions = [l.description for l in estimation.items.all()]
    assert not [d for d in descriptions if 'forfait' in d.lower()], descriptions


@pytest.mark.django_db
def test_la_gamme_choisie_s_applique_au_prix_du_plan(client, vitrine):
    from apps.btp.models import GuidedQuoteRequest
    from apps.websites.electricite_wizard_views import (
        QUALITY_MULTIPLIERS, _calculate_electricite_estimate,
    )

    client.post(_url_devis(vitrine['site']),
                data=json.dumps({'gamme': 'luxe', 'objets': [
                    _poser(vitrine['prise'], vitrine['blanc'])]}),
                content_type='application/json')

    assert client.session['elec_quality_level'] == 'luxe'

    demande = GuidedQuoteRequest.objects.create(
        company=vitrine['maison'], request_type='travaux',
        quality_level='luxe', answers=client.session['elec_answers'])
    estimation = _calculate_electricite_estimate(vitrine['maison'], demande)

    ligne = [l for l in estimation.items.all() if 'Prise' in l.description][0]
    attendu = 38.0 * QUALITY_MULTIPLIERS['luxe']
    assert float(ligne.unit_price_avg) == pytest.approx(attendu, abs=0.01)


@pytest.mark.django_db
def test_une_ligne_du_plan_n_a_pas_d_article_de_bibliotheque(client, vitrine):
    """Le champ l'autorise (`SET_NULL`), et le code doit en tenir compte.

    Lire `price_item.unit` sans distinction levait une AttributeError sur
    la toute première ligne venue du plan.
    """
    from apps.btp.models import GuidedQuoteRequest
    from apps.websites.electricite_wizard_views import (
        _calculate_electricite_estimate,
    )

    client.post(_url_devis(vitrine['site']),
                data=json.dumps({'objets': [
                    _poser(vitrine['prise'], vitrine['blanc'])]}),
                content_type='application/json')

    demande = GuidedQuoteRequest.objects.create(
        company=vitrine['maison'], request_type='travaux',
        quality_level='standard', answers=client.session['elec_answers'])
    estimation = _calculate_electricite_estimate(vitrine['maison'], demande)

    ligne = [l for l in estimation.items.all() if 'Prise' in l.description][0]
    assert ligne.price_item is None
    assert ligne.unit == 'u'


# ─── 4. Ce qui est posé est dessinable ──────────────────────────────────────

@pytest.mark.django_db
def test_un_materiel_sans_finition_n_est_pas_propose(client, vitrine):
    """Il serait dessiné en gris, et le visiteur croirait à une panne."""
    reponse = client.get(_url_plan(vitrine['site']))
    assert 'Materiel sans finition' not in reponse.content.decode('utf-8')


@pytest.mark.django_db
def test_le_catalogue_envoye_au_script_porte_les_couleurs(client, vitrine):
    """Les données du script sont lues telles quelles : on les vérifie."""
    reponse = client.get(_url_plan(vitrine['site']))
    contenu = reponse.content.decode('utf-8')

    brut = re.search(r'<script id="p3d-catalogue-data"[^>]*>(.*?)</script>',
                     contenu, re.S).group(1)
    catalogue = json.loads(brut.replace('\\u0022', '"')
                           .replace('&lt;', '<').replace('&gt;', '>')
                           .replace('&amp;', '&'))

    tous = [p for produits in catalogue.values() for p in produits]
    prise = [p for p in tous if p['nom'] == 'Prise 2P+T'][0]
    assert prise['largeur_mm'] == 80 and prise['hauteur_mm'] == 80
    assert prise['support'] == 'mur'
    assert {f['nom'] for f in prise['finitions']} == {'Blanc', 'Titane'}
    assert [f for f in prise['finitions'] if f['defaut']][0]['nom'] == 'Blanc'
    assert [f for f in prise['finitions']
            if f['nom'] == 'Blanc'][0]['plaque'] == '#F2F2F0'


@pytest.mark.django_db
def test_un_catalogue_vide_le_dit_au_lieu_de_montrer_une_piece_nue(client, vitrine):
    from apps.websites.models_catalogue_elec import ElecProduct

    ElecProduct.objects.filter(company=vitrine['maison']).delete()
    reponse = client.get(_url_plan(vitrine['site']))

    contenu = reponse.content.decode('utf-8')
    assert 'catalogue est vide' in contenu.lower()
    assert 'id="p3dScene"' not in contenu


# ─── 5. La garde des catégories ─────────────────────────────────────────────

def test_les_categories_du_catalogue_existent_dans_la_bibliotheque_de_prix():
    """CE QUI RELIE LE PLAN AU CHIFFRAGE, et qui ne se voit nulle part.

    La catégorie d'un matériel sert à retrouver un prix de repli dans
    `ElectricityPriceLibrary` quand le catalogue laisse un prix à zéro. Une
    clé qui n'existe pas des deux côtés ne lèverait aucune erreur : la
    requête de repli ne trouverait simplement rien, et la ligne
    disparaîtrait du devis.
    """
    from apps.btp.models import ElectricityPriceLibrary
    from apps.websites.models_catalogue_elec import CATEGORIES_DE_CHIFFRAGE

    connues = {cle for cle, _l in ElectricityPriceLibrary.CATEGORY_CHOICES}
    nos_cles = {cle for cle, _l in CATEGORIES_DE_CHIFFRAGE}

    inconnues = sorted(nos_cles - connues)
    assert not inconnues, (
        'ces categories du catalogue 3D n\'existent pas dans la '
        'bibliotheque de prix : %s' % inconnues)


# ─── 6. Les écrans de l'ERP ─────────────────────────────────────────────────

@pytest.fixture
def exploitant(vitrine, client, django_user_model):
    """Un utilisateur connecté sur l'entreprise du site."""
    from apps.accounts.models import UserProfile
    from apps.private_saas.models import ALL_MODULE_CODES, CompanyModule

    for code in ALL_MODULE_CODES:
        CompanyModule.objects.update_or_create(
            company=vitrine['maison'], module_code=code,
            defaults={'is_enabled': True})

    utilisateur = django_user_model.objects.create_user(
        'exploitant', password='x', is_staff=True)
    profil, _ = UserProfile.objects.get_or_create(user=utilisateur)
    profil.role = 'admin'
    profil.save()
    profil.companies.add(vitrine['maison'])
    client.force_login(utilisateur)
    session = client.session
    session['current_company_id'] = vitrine['maison'].pk
    session.save()
    return client


@pytest.mark.django_db
def test_l_ecran_du_catalogue_liste_les_materiels_de_l_entreprise(exploitant, vitrine):
    reponse = exploitant.get(reverse('websites:catalogue_elec_list'))

    assert reponse.status_code == 200
    contenu = reponse.content.decode('utf-8')
    assert 'Prise 2P+T' in contenu
    assert 'Prise du voisin' not in contenu


@pytest.mark.django_db
def test_l_ecran_avertit_des_materiels_sans_finition(exploitant, vitrine):
    """L'AVERTISSEMENT EST LE SERVICE RENDU PAR CET ÉCRAN.

    Sans lui, l'exploitant voit sa référence dans l'ERP, ne la voit pas sur
    le site, et n'a aucun moyen de comprendre pourquoi.
    """
    reponse = exploitant.get(reverse('websites:catalogue_elec_list'))

    assert reponse.context['sans_finition'] == 1
    assert 'finition' in reponse.content.decode('utf-8').lower()


@pytest.mark.django_db
def test_un_materiel_se_cree_depuis_l_ecran_avec_sa_finition(exploitant, vitrine):
    """PAS DE LIGNE DE COMMANDE : la création doit tenir dans un écran."""
    from apps.websites.models_catalogue_elec import ElecProduct

    reponse = exploitant.post(reverse('websites:catalogue_elec_create'), {
        'name': 'Interrupteur double', 'brand': 'Legrand', 'reference': 'X1',
        'category': 'prise_interrupteur', 'mounting': 'mur',
        'description': '',
        'icon': 'bi-toggle-on', 'width_mm': 80, 'height_mm': 80,
        'unit_price_ht': '42.50', 'position': 0, 'is_active': 'on',
        'finishes-TOTAL_FORMS': '3', 'finishes-INITIAL_FORMS': '0',
        'finishes-MIN_NUM_FORMS': '0', 'finishes-MAX_NUM_FORMS': '1000',
        'finishes-0-name': 'Blanc', 'finishes-0-color_hex': '#FFFFFF',
        'finishes-0-accent_hex': '#EEEEEE',
        'finishes-0-price_supplement_ht': '0', 'finishes-0-position': '0',
        'finishes-1-name': '', 'finishes-1-color_hex': '#000000',
        'finishes-1-accent_hex': '#000000',
        'finishes-1-price_supplement_ht': '0', 'finishes-1-position': '0',
        'finishes-2-name': '', 'finishes-2-color_hex': '#000000',
        'finishes-2-accent_hex': '#000000',
        'finishes-2-price_supplement_ht': '0', 'finishes-2-position': '0',
    })

    assert reponse.status_code == 302, getattr(reponse, 'context', None)
    cree = ElecProduct.objects.get(company=vitrine['maison'],
                                   name='Interrupteur double')
    assert cree.slug, 'le slug se derive seul, il ne se saisit pas'
    assert cree.finishes.count() == 1
    # Une seule finition : elle devient le défaut, même non cochée — sans
    # quoi la vue publique n'aurait aucune couleur à dessiner.
    assert cree.finishes.first().is_default is True


@pytest.mark.django_db
def test_on_ne_modifie_pas_le_materiel_d_une_autre_entreprise(exploitant, vitrine):
    reponse = exploitant.get(reverse('websites:catalogue_elec_edit',
                                     args=[vitrine['voisin'].pk]))
    assert reponse.status_code == 404


@pytest.mark.django_db
def test_on_ne_supprime_pas_le_materiel_d_une_autre_entreprise(exploitant, vitrine):
    from apps.websites.models_catalogue_elec import ElecProduct

    reponse = exploitant.post(reverse('websites:catalogue_elec_delete',
                                      args=[vitrine['voisin'].pk]))
    assert reponse.status_code == 404
    assert ElecProduct.objects.filter(pk=vitrine['voisin'].pk).exists()


# ─── 7. L'accueil porte le plan, et une seule fois ──────────────────────────

@pytest.mark.django_db
def test_l_accueil_porte_l_atelier(client, vitrine):
    """LA DÉCISION PRISE : le 3D est la pièce maîtresse du site."""
    reponse = client.get(reverse('public_websites:electricite_home',
                                 kwargs={'site_slug': vitrine['site'].slug}))

    assert reponse.status_code == 200
    contenu = reponse.content.decode('utf-8')
    assert 'id="p3dScene"' in contenu
    assert 'Prise 2P+T' in contenu


@pytest.mark.django_db
def test_l_atelier_n_est_inclus_qu_une_fois_dans_l_accueil(client, vitrine):
    """DEUX FOIS, LE SCRIPT NE PILOTERAIT QUE LE PREMIER.

    Les identifiants du composant sont uniques dans la page. Une seconde
    inclusion donnerait un deuxième plan muet, sans aucune erreur.
    """
    contenu = client.get(reverse(
        'public_websites:electricite_home',
        kwargs={'site_slug': vitrine['site'].slug})).content.decode('utf-8')

    for identifiant in ('id="p3dScene"', 'id="p3dListe"', 'id="p3dEnvoyer"',
                        'id="p3d-catalogue-data"'):
        assert contenu.count(identifiant) == 1, identifiant


@pytest.mark.django_db
def test_le_menu_du_site_mene_au_plan(client, vitrine):
    contenu = client.get(reverse(
        'public_websites:electricite_home',
        kwargs={'site_slug': vitrine['site'].slug})).content.decode('utf-8')

    assert _url_plan(vitrine['site']) in contenu


@pytest.mark.django_db
def test_les_pages_qui_portent_le_plan_posent_le_temoin_csrf(client, vitrine):
    """SANS TÉMOIN, L'ENVOI PART SANS JETON ET REVIENT EN 403.

    Ni l'accueil ni la page du plan ne contiennent de `<form>` : Django
    n'aurait aucune raison de poser `csrftoken` de lui-même. Le défaut ne
    se verrait qu'au tout dernier clic.
    """
    for url in (_url_plan(vitrine['site']),
                reverse('public_websites:electricite_home',
                        kwargs={'site_slug': vitrine['site'].slug})):
        reponse = client.get(url)
        assert 'csrftoken' in reponse.cookies, url


# ─── 8. Le piège des commentaires de gabarit ────────────────────────────────

def test_aucun_commentaire_mono_ligne_ne_s_etale_sur_plusieurs_lignes():
    """UN DÉFAUT RENCONTRÉ DEUX FOIS EN ÉCRIVANT CETTE PAGE.

    « {# … #} » ne tient que sur UNE ligne. Étalé sur plusieurs, Django
    n'y voit pas un commentaire : il EXÉCUTE ce qu'il contient et imprime
    le reste dans la page. La première fois, une balise d'URL citée en
    exemple a rendu la page en erreur 500 ; la seconde, trois lignes de
    prose se sont affichées au milieu du catalogue.
    """
    dossier = os.path.join(RACINE, 'templates', 'websites', 'public',
                           'electricite')
    fautifs = []
    for courant, _sous, fichiers in os.walk(dossier):
        for nom in sorted(fichiers):
            if not nom.endswith('.html'):
                continue
            chemin = os.path.join(courant, nom)
            for n, ligne in enumerate(
                    io.open(chemin, encoding='utf-8').read().split('\n'), 1):
                if '{#' in ligne and '#}' not in ligne:
                    fautifs.append('%s:%d' % (
                        os.path.relpath(chemin, RACINE), n))

    assert not fautifs, (
        'commentaire « {# … #} » ouvert sans etre referme sur la meme '
        'ligne : son contenu sera execute puis imprime.\n  %s'
        % '\n  '.join(fautifs))


# ─── 9. Les bornes de l'envoi ───────────────────────────────────────────────

@pytest.mark.django_db
def test_un_plan_vide_est_refuse_avec_un_motif(client, vitrine):
    reponse = client.post(_url_devis(vitrine['site']),
                          data=json.dumps({'objets': []}),
                          content_type='application/json')
    assert reponse.status_code == 400
    assert 'ajoutez' in reponse.json()['erreur'].lower()


@pytest.mark.django_db
def test_un_plan_illisible_ne_leve_pas_d_erreur_serveur(client, vitrine):
    reponse = client.post(_url_devis(vitrine['site']),
                          data='ceci n est pas du json',
                          content_type='application/json')
    assert reponse.status_code == 400


@pytest.mark.django_db
def test_un_plan_demesure_est_refuse_avant_d_etre_parcouru(client, vitrine):
    from apps.websites.electricite_plan3d_views import MAX_OBJETS_POSES

    objets = [_poser(vitrine['prise'], vitrine['blanc'])
              for _ in range(MAX_OBJETS_POSES + 1)]
    reponse = client.post(_url_devis(vitrine['site']),
                          data=json.dumps({'objets': objets}),
                          content_type='application/json')
    assert reponse.status_code == 400


@pytest.mark.django_db
def test_une_piece_inconnue_est_ecartee(client, vitrine):
    reponse = client.post(
        _url_devis(vitrine['site']),
        data=json.dumps({'objets': [
            _poser(vitrine['prise'], vitrine['blanc'], piece='sous-marin')]}),
        content_type='application/json')
    assert reponse.status_code == 400


@pytest.mark.django_db
def test_l_envoi_refuse_une_requete_en_lecture(client, vitrine):
    assert client.get(_url_devis(vitrine['site'])).status_code == 405


@pytest.mark.django_db
def test_l_envoi_conduit_a_l_etape_suivante_du_configurateur(client, vitrine):
    reponse = client.post(_url_devis(vitrine['site']),
                          data=json.dumps({'objets': [
                              _poser(vitrine['prise'], vitrine['blanc'])]}),
                          content_type='application/json')

    suite = reponse.json()['suite']
    assert suite == reverse('public_websites:electricite_wizard_step3',
                            kwargs={'site_slug': vitrine['site'].slug})
    # ET ELLE RÉPOND : une adresse juste qui mène à une 404 serait pire
    # qu'un chemin en dur, parce qu'elle a l'air correcte.
    assert client.get(suite).status_code in (200, 302)


@pytest.mark.django_db
def test_l_ecran_du_catalogue_offre_le_bouton_de_creation(exploitant, vitrine):
    """LE BOUTON A DÉJÀ DISPARU UNE FOIS, ET L'ÉCRAN AVAIT L'AIR CORRECT.

    Dans « erp_base.html », le bloc « page_actions » est IMBRIQUÉ dans
    « page_header ». Un gabarit qui redéfinit l'en-tête pour y mettre son
    propre titre emporte donc les actions avec lui : la page se rend, le
    titre est juste, et plus rien ne permet d'ajouter une référence.
    """
    reponse = exploitant.get(reverse('websites:catalogue_elec_list'))
    contenu = reponse.content.decode('utf-8')

    assert reverse('websites:catalogue_elec_create') in contenu
    assert 'Catalogue électricité' in contenu


# ═══════════════════════════════════════════════════════════════════════════
# LES IMAGES DU CATALOGUE
# ═══════════════════════════════════════════════════════════════════════════


def _catalogue_du_navigateur(contenu):
    """La charge JSON que le script lira, telle qu'elle part dans la page.

    Lue sur le HTML RENDU et non sur la vue : c'est ce que le navigateur
    reçoit qui décide de ce qu'il affiche, et `json_script` échappe les
    signes qu'on détourne ici.
    """
    brut = re.search(r'<script id="p3d-catalogue-data"[^>]*>(.*?)</script>',
                     contenu, re.S).group(1)
    return json.loads(brut.replace('\\u0022', '"')
                      .replace('&lt;', '<').replace('&gt;', '>')
                      .replace('&amp;', '&'))


def _tous_les_produits(catalogue):
    return [p for produits in catalogue.values() for p in produits]


def _png_minuscule(nom='prise.png'):
    """Un PNG 1×1 valide, assez pour qu'`ImageField` l'accepte.

    `ImageField.clean` OUVRE le fichier avec Pillow : un `SimpleUploadedFile`
    contenant « du texte » est refusé avec « Téléversez une image valide ».
    Ces 70 octets sont donc le plus petit fichier qui passe réellement la
    validation, et c'est ce qu'il faut pour que le test mesure le
    téléversement plutôt que le message d'erreur.
    """
    import base64

    from django.core.files.uploadedfile import SimpleUploadedFile

    octets = base64.b64decode(
        b'iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAYAAABytg0kAAAAFElEQVR4nG'
        b'P8//8/AwgwgUkGBgYAMAYDAQGHVfcAAAAASUVORK5CYII=')
    return SimpleUploadedFile(nom, octets, content_type='image/png')


@pytest.mark.django_db
def test_l_image_du_produit_arrive_au_navigateur(client, vitrine):
    """CE QUE LE VISITEUR VOIT SUR LE MUR VIENT DE L'ERP.

    L'image est le seul élément qui distingue un va-et-vient d'un
    variateur : deux plaques de 80 mm de la même finition, que le dessin
    rend identiques. Si son adresse ne traverse pas la vue, l'écran
    retombe sur le dessin sans rien dire — exactement le genre de panne
    silencieuse qu'un test doit porter.
    """
    prise = vitrine['prise']
    prise.image = _png_minuscule()
    prise.save()

    contenu = client.get(_url_plan(vitrine['site'])).content.decode('utf-8')
    charge = _catalogue_du_navigateur(contenu)
    fiche = [p for p in _tous_les_produits(charge)
             if p['nom'] == 'Prise 2P+T'][0]

    assert fiche['image'], "l'adresse de l'image n'est pas partie"
    assert 'websites/catalogue_elec/' in fiche['image']
    # LA FINITION PORTE LA MÊME, parce que le script ne consulte qu'elle :
    # choisir entre deux adresses dans le navigateur aurait dupliqué, en
    # JavaScript, un repli que le serveur sait faire une fois pour toutes.
    for finition in fiche['finitions']:
        assert finition['image'] == fiche['image']


@pytest.mark.django_db
def test_un_produit_sans_image_ne_fait_pas_tomber_la_page(client, vitrine):
    """LE PIÈGE EST DANS DJANGO, PAS DANS LE GABARIT.

    `ImageField.url` LÈVE `ValueError` quand le champ est vide — il ne rend
    pas une chaîne vide. Une seule référence sans photo aurait donc rendu
    un 500 pour TOUT le catalogue, sur une page publique. Le catalogue de
    cette fixture n'a aucune image : la page doit se rendre quand même, et
    envoyer une adresse vide plutôt qu'aucune clé.
    """
    reponse = client.get(_url_plan(vitrine['site']))
    assert reponse.status_code == 200

    charge = _catalogue_du_navigateur(reponse.content.decode('utf-8'))
    produits = _tous_les_produits(charge)
    assert produits
    for fiche in produits:
        assert fiche['image'] == ''
        for finition in fiche['finitions']:
            assert finition['image'] == ''


@pytest.mark.django_db
def test_l_image_d_une_finition_l_emporte_sur_celle_du_produit(client,
                                                               vitrine):
    """UNE FINITION EST UN AUTRE OBJET À L'ŒIL.

    Un interrupteur anthracite ne se devine pas depuis la photo du blanc.
    Quand la finition a la sienne, c'est elle qu'on montre ; les autres
    finitions du même produit gardent la photo du produit.
    """
    prise = vitrine['prise']
    prise.image = _png_minuscule('produit.png')
    prise.save()
    titane = vitrine['titane']
    titane.image = _png_minuscule('titane.png')
    titane.save()

    contenu = client.get(_url_plan(vitrine['site'])).content.decode('utf-8')
    fiche = [p for p in _tous_les_produits(_catalogue_du_navigateur(contenu))
             if p['nom'] == 'Prise 2P+T'][0]

    par_nom = {f['nom']: f['image'] for f in fiche['finitions']}
    assert 'titane' in par_nom['Titane']
    assert 'produit' in par_nom['Blanc']
    assert par_nom['Titane'] != par_nom['Blanc']


@pytest.mark.django_db
def test_l_image_se_televerse_depuis_l_erp(exploitant, vitrine, settings,
                                           tmp_path):
    """LE FORMULAIRE DOIT ÊTRE MULTIPART, ET CELA NE SE VOIT PAS À L'ŒIL.

    Sans `enctype="multipart/form-data"` sur le gabarit ni `request.FILES`
    dans la vue, la fiche s'enregistre, le message de succès s'affiche, et
    AUCUN octet n'est écrit. Le défaut ne se constate que plus tard, sur la
    page publique. Ce test poste un vrai fichier et vérifie qu'il atterrit
    sous le préfixe public de la politique d'accès aux médias.
    """
    settings.MEDIA_ROOT = str(tmp_path)

    reponse = exploitant.post(
        reverse('websites:catalogue_elec_create'),
        {
            'name': 'Interrupteur photographié',
            'brand': 'Legrand', 'reference': 'X1',
            'category': 'prise_interrupteur', 'mounting': 'mur',
            'description': '', 'icon': 'bi-toggle-on',
            'width_mm': 80, 'height_mm': 80, 'unit_price_ht': '34.00',
            'position': 0, 'is_active': 'on',
            'image': _png_minuscule('interrupteur.png'),
            'finishes-TOTAL_FORMS': '3', 'finishes-INITIAL_FORMS': '0',
            'finishes-MIN_NUM_FORMS': '0', 'finishes-MAX_NUM_FORMS': '1000',
            'finishes-0-name': 'Blanc',
            'finishes-0-color_hex': '#FFFFFF',
            'finishes-0-accent_hex': '#EEEEEE',
            'finishes-0-price_supplement_ht': '0',
            'finishes-0-is_default': 'on', 'finishes-0-position': '0',
            'finishes-1-name': '', 'finishes-1-color_hex': '#000000',
            'finishes-1-accent_hex': '#000000',
            'finishes-1-price_supplement_ht': '0', 'finishes-1-position': '0',
            'finishes-2-name': '', 'finishes-2-color_hex': '#000000',
            'finishes-2-accent_hex': '#000000',
            'finishes-2-price_supplement_ht': '0', 'finishes-2-position': '0',
        })

    assert reponse.status_code == 302, reponse.content.decode('utf-8')[:3000]

    from apps.websites.models_catalogue_elec import ElecProduct

    cree = ElecProduct.objects.get(company=vitrine['maison'],
                                   name='Interrupteur photographié')
    assert cree.image, "aucun octet n'a ete enregistre"
    assert cree.image.name.startswith('websites/catalogue_elec/')


def test_le_prefixe_des_images_est_public():
    """SINON LES IMAGES NE S'AFFICHENT NULLE PART, ET SANS MESSAGE.

    `apps/core/media_access.py` refuse par défaut : un `upload_to` qui n'a
    pas reçu de décision rend 404. Ces images-ci sont faites pour des
    visiteurs ANONYMES d'une vitrine — c'est leur fonction, et c'est ce que
    le niveau public veut dire.
    """
    from apps.core.media_access import niveau_requis

    assert niveau_requis('websites/catalogue_elec/') == 'public'


@pytest.mark.django_db
def test_le_gabarit_de_la_fiche_est_multipart(exploitant):
    """La moitié visible du test précédent, pour que l'échec soit lisible.

    Si quelqu'un retire l'`enctype`, c'est ici que ça se dira — et non
    dans un test de téléversement dont le message parlerait d'octets
    manquants sans en donner la cause.
    """
    contenu = exploitant.get(
        reverse('websites:catalogue_elec_create')).content.decode('utf-8')
    assert 'enctype="multipart/form-data"' in contenu
    assert 'name="image"' in contenu
