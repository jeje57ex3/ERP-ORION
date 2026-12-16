# -*- coding: utf-8 -*-
"""Le site de presentation d'Orion sur son propre domaine.

CE QUI EXISTAIT, ET CE QUI MANQUAIT

Le site de presentation est deploye et repond : mesure le 16/12/2026,
« login.elysiums.fr/orion/ » rend 200 (9 177 octets), « /orion/modules/ »
200 (42 456 octets), « /orion/downloads/ » 200 (4 538 octets).

Mais il ne repondait QUE la, c'est-a-dire sous le domaine de connexion a
l'ERP et sous ce prefixe. Sur son propre domaine, la racine ouvrait la page
d'accueil de l'ERP : le site existait sans etre publie.

POURQUOI UN Website ET NON UN REGLAGE

Le nom d'hote doit etre accepte par `HotesDesSitesMiddleware`, qui
n'autorise que les noms portant un WebsiteDomain actif ou verifie. Un
reglage dans le `.env` aurait exige un terminal et un redemarrage de
gunicorn pour brancher un domaine -- exactement ce que ce middleware a ete
ecrit pour eviter.
"""
import pytest
from django.urls import reverse

pytestmark = pytest.mark.django_db


@pytest.fixture
def site_orion(db, settings):
    from apps.core.models import Company
    from apps.websites.models import Website, WebsiteDomain

    entreprise = Company.objects.create(name='Orion', slug='orion-presentation')
    site = Website.objects.create(
        company=entreprise, name='Presentation Orion', slug='orion-vitrine',
        site_type='orion', status='published', is_published=True,
        is_active=True)
    WebsiteDomain.objects.create(website=site, domain='orion.test',
                                 status='active', is_primary=True)
    settings.ALLOWED_HOSTS = list(settings.ALLOWED_HOSTS) + ['orion.test']
    return site


# ═══ 1. LA RACINE DU DOMAINE OUVRE LA PRÉSENTATION ══════════════════════════

def test_la_racine_rend_la_page_d_accueil_de_la_presentation(client,
                                                             site_orion):
    """LE DEFAUT CORRIGE. Sans la reecriture, « / » rendait l'accueil de
    l'ERP sur le domaine du site de presentation."""
    reponse = client.get('/', HTTP_HOST='orion.test')

    assert reponse.status_code == 200
    gabarits = [t.name for t in reponse.templates if t.name]
    assert any('orion_website' in n for n in gabarits), gabarits


def test_un_chemin_interne_est_prefixe(client, site_orion):
    """« /modules/ » sur ce domaine doit mener a « /orion/modules/ »."""
    reponse = client.get('/modules/', HTTP_HOST='orion.test')

    assert reponse.status_code == 200
    assert len(reponse.content) > 1000, 'la page des modules est volumineuse'


def test_un_chemin_deja_prefixe_n_est_pas_reprefixe(client, site_orion):
    """LE DETAIL QUI DECIDE SI LA LIVRAISON FONCTIONNE.

    Les gabarits construisent leurs liens avec `{% url %}`, qui rend
    « /orion/modules/ ». Un visiteur qui clique depuis la page d'accueil
    demande donc ce chemin-la. Re-prefixer donnerait
    « /orion/orion/modules/ » : un 404 sur CHAQUE lien interne de la page
    d'accueil, alors que la page d'accueil elle-meme s'afficherait
    parfaitement.
    """
    reponse = client.get('/orion/modules/', HTTP_HOST='orion.test')

    assert reponse.status_code == 200


def test_les_deux_formes_rendent_la_meme_page(client, site_orion):
    a = client.get('/modules/', HTTP_HOST='orion.test')
    b = client.get('/orion/modules/', HTTP_HOST='orion.test')

    assert a.status_code == b.status_code == 200
    assert a.content == b.content


# ═══ 2. CE QUI NE DOIT PAS ÊTRE DÉTOURNÉ ════════════════════════════════════

def test_l_erp_reste_joignable_depuis_ce_domaine(client, site_orion):
    """MEME RAISON QUE POUR LES VITRINES : sans cela, une erreur de reglage
    se reparerait depuis un ecran devenu lui-meme inaccessible."""
    reponse = client.get('/accounts/login/', HTTP_HOST='orion.test')

    assert reponse.status_code == 200
    assert b'/orion/accounts/' not in reponse.content


def test_les_fichiers_statiques_ne_sont_pas_reecrits(client, site_orion):
    """« /static/… » prefixe deviendrait « /orion/static/… » : plus aucune
    feuille de style ni image sur la page d'accueil."""
    reponse = client.get('/static/css/inexistant.css', HTTP_HOST='orion.test')

    assert reponse.status_code in (301, 302, 404)
    assert '/orion/static/' not in reponse.get('Location', '')


# ═══ 3. LE MIDDLEWARE NE TOUCHE QUE CE SITE ═════════════════════════════════

def test_un_autre_type_de_site_n_est_pas_reecrit(client, db, settings):
    """UN SEUL TYPE EST CONCERNE. Reecrire pour tous enverrait chaque
    vitrine vers les pages d'Orion."""
    from apps.core.models import Company
    from apps.websites.models import Website, WebsiteDomain

    entreprise = Company.objects.create(name='V', slug='v-autre-type')
    site = Website.objects.create(
        company=entreprise, name='Vitrine', slug='vitrine-autre',
        site_type='showcase', status='published', is_published=True,
        is_active=True)
    WebsiteDomain.objects.create(website=site, domain='vitrine.test',
                                 status='active', is_primary=True)
    settings.ALLOWED_HOSTS = list(settings.ALLOWED_HOSTS) + ['vitrine.test']

    reponse = client.get('/', HTTP_HOST='vitrine.test')

    # MESURER L'ABSENCE DU GABARIT D'ORION NE SUFFISAIT PAS : une
    # reecriture fautive produit un 404, qui ne contient pas davantage ce
    # gabarit. Le mutant survivait. On exige donc que la vitrine rende SA
    # page.
    assert reponse.status_code == 200, 'la vitrine doit rendre sa page'
    gabarits = [t.name for t in reponse.templates if t.name]
    assert any('websites/public' in n for n in gabarits), gabarits
    assert not any('orion_website' in n for n in gabarits), gabarits


def test_sans_site_resolu_rien_n_est_reecrit(client, db):
    """Sur l'adresse interne, `request.website` n'est pas pose : la requete
    doit suivre son cours normal vers l'ERP."""
    from apps.orion_website.domaine_middleware import (
        SiteOrionParDomaineMiddleware)

    class Fausse:
        path_info = '/'
        path = '/'
        website = None

    requete = Fausse()
    SiteOrionParDomaineMiddleware(lambda r: None).process_request(requete)

    assert requete.path_info == '/'


# ═══ 4. CE QUE LES ÉCRANS PEUVENT AFFIRMER ══════════════════════════════════

def test_le_site_est_declare_publie_quand_un_domaine_actif_existe(site_orion):
    from apps.orion_website.domaine_middleware import (
        site_de_presentation_est_publie, hote_du_site_de_presentation)

    assert site_de_presentation_est_publie() is True
    assert hote_du_site_de_presentation() == 'orion.test'


def test_sans_domaine_actif_rien_n_est_promis(db):
    """AFFIRMER « LE SITE EST EN LIGNE » SANS L'AVOIR CONSTATE etait le
    defaut repete de toute cette serie."""
    from apps.orion_website.domaine_middleware import (
        site_de_presentation_est_publie, hote_du_site_de_presentation)

    assert site_de_presentation_est_publie() is False
    assert hote_du_site_de_presentation() == ''


def test_un_domaine_inactif_ne_compte_pas(db, site_orion):
    from apps.orion_website.domaine_middleware import (
        site_de_presentation_est_publie)
    from apps.websites.models import WebsiteDomain

    WebsiteDomain.objects.filter(website=site_orion).update(
        status='pending', dns_verified=False)

    assert site_de_presentation_est_publie() is False


def test_le_domaine_principal_est_prefere(db, site_orion):
    """Plusieurs domaines peuvent mener au meme site ; l'ecran doit nommer
    celui qui fait foi."""
    from apps.orion_website.domaine_middleware import (
        hote_du_site_de_presentation)
    from apps.websites.models import WebsiteDomain

    # Le domaine principal est cree EN DERNIER : un tri par cle primaire
    # seule rendrait l'ancien, et le test passerait sans rien mesurer.
    WebsiteDomain.objects.filter(website=site_orion).update(is_primary=False)
    WebsiteDomain.objects.create(website=site_orion, domain='zzz-orion.test',
                                 status='active', is_primary=True)

    assert hote_du_site_de_presentation() == 'zzz-orion.test'


# ═══ 5. LE TYPE EXISTE DANS L'INTERFACE ═════════════════════════════════════

def test_le_type_est_proposable_a_l_ecran():
    """Un type absent des choix ne serait selectionnable nulle part : le
    middleware ne se declencherait jamais, et le code serait juste sans que
    rien ne l'appelle."""
    from apps.websites.models import Website

    codes = [code for code, _libelle in Website.SITE_TYPES]

    assert 'orion' in codes


def test_le_type_porte_un_libelle_francais_accentue():
    from apps.websites.models import Website

    libelle = dict(Website.SITE_TYPES)['orion']

    assert 'présentation' in libelle


def test_path_et_path_info_restent_d_accord(db, site_orion):
    """DJANGO ROUTE DEPUIS path_info ET CONSTRUIT SES ADRESSES DEPUIS path.

    Les laisser diverger donne des pages qui s'affichent et des liens qui
    ne menent nulle part -- un defaut qui ne se voit pas sur la page
    d'accueil, seulement au premier clic.
    """
    from apps.orion_website.domaine_middleware import (
        SiteOrionParDomaineMiddleware)

    class Fausse:
        path_info = '/modules/'
        path = '/modules/'
        website = site_orion

    requete = Fausse()
    SiteOrionParDomaineMiddleware(lambda r: None).process_request(requete)

    assert requete.path_info == '/orion/modules/'
    assert requete.path == requete.path_info


def test_un_site_desactive_n_est_pas_tenu_pour_publie(db, site_orion):
    """`is_active` EST LE DERNIER MAILLON. Un site decoche mais dont le
    domaine reste actif serait annonce en ligne alors que le resolveur ne
    le pose plus."""
    from apps.orion_website.domaine_middleware import (
        site_de_presentation_est_publie)
    from apps.websites.models import Website

    Website.objects.filter(pk=site_orion.pk).update(is_active=False)

    assert site_de_presentation_est_publie() is False
