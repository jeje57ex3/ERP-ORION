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


@pytest.fixture(autouse=True)
def cache_vide():
    """Le cache des hotes survit d'un test a l'autre et masquerait les
    changements de cible faits dans le test suivant."""
    from django.core.cache import cache
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def site_orion(db):
    """UN DOMAINE SANS Website, ce qui est le cas reel.

    Le site de presentation n'apparait pas dans la liste des sites web, et
    pour cause : il n'en est pas un. Ses pages sont des vues Django. Exiger
    une fiche de site vide pour designer un site qui existe deja etait une
    conception a l'envers -- et `HotesDesSitesMiddleware` refusait de toute
    facon un domaine sans Website actif, donc Django aurait rendu 400
    DisallowedHost sur un domaine que l'ecran affichait comme actif.

    L'hote n'est VOLONTAIREMENT PAS ajoute a ALLOWED_HOSTS : c'est le
    middleware qui doit l'autoriser, et le mesurer ici est le seul moyen de
    savoir qu'il le fait.
    """
    from apps.core.models import Company
    from apps.websites.models import WebsiteDomain

    entreprise = Company.objects.create(name='Orion', slug='orion-presentation')
    return WebsiteDomain.objects.create(
        company=entreprise, domain='orion.test', target_type='orion_site',
        status='active', is_primary=True)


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

    WebsiteDomain.objects.filter(pk=site_orion.pk).update(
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
    WebsiteDomain.objects.filter(pk=site_orion.pk).update(is_primary=False)
    WebsiteDomain.objects.create(company=site_orion.company,
                                 domain='zzz-orion.test',
                                 target_type='orion_site',
                                 status='active', is_primary=True)

    assert hote_du_site_de_presentation() == 'zzz-orion.test'


# ═══ 5. LE TYPE EXISTE DANS L'INTERFACE ═════════════════════════════════════

def test_la_cible_est_proposable_a_l_ecran_des_domaines():
    """UNE CIBLE ABSENTE DES CHOIX ne serait selectionnable nulle part : le
    middleware ne se declencherait jamais, et le code serait juste sans que
    rien ne l'appelle -- le piege deja rencontre avec
    `get_token_permissions`.

    Elle est posee sur le DOMAINE et non sur un Website, parce que c'est la
    que l'exploitant la cherche.
    """
    from apps.websites.models import WebsiteDomain

    codes = [code for code, _libelle in WebsiteDomain.TARGET_TYPES]

    assert 'orion_site' in codes


def test_la_cible_porte_un_libelle_francais_accentue():
    from apps.websites.models import WebsiteDomain

    libelle = dict(WebsiteDomain.TARGET_TYPES)['orion_site']

    assert 'présentation' in libelle


def test_aucun_type_de_site_n_a_ete_laisse_derriere():
    """LA CONCEPTION A CHANGE EN COURS DE ROUTE, et laisser les deux
    mecanismes aurait donne deux facons de declarer la meme chose -- dont
    une qui exige de creer une fiche vide. Le `site_type` ajoute d'abord a
    ete retire."""
    from apps.websites.models import Website

    codes = [code for code, _libelle in Website.SITE_TYPES]

    assert 'orion' not in codes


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
        cible_du_domaine = 'orion_site'

    requete = Fausse()
    SiteOrionParDomaineMiddleware(lambda r: None).process_request(requete)

    assert requete.path_info == '/orion/modules/'
    assert requete.path == requete.path_info


def test_une_autre_cible_sur_le_meme_domaine_ne_compte_pas(db, site_orion):
    """LA CIBLE EST LE SEUL CRITERE. Un domaine actif pointe vers l'ERP, le
    portail client ou une vitrine : le declarer publie ferait annoncer en
    ligne un site de presentation que personne ne sert."""
    from apps.orion_website.domaine_middleware import (
        site_de_presentation_est_publie)
    from apps.websites.models import WebsiteDomain

    WebsiteDomain.objects.filter(pk=site_orion.pk).update(target_type='erp')

    assert site_de_presentation_est_publie() is False


def test_un_domaine_sans_site_est_autorise_par_le_middleware(client,
                                                             site_orion,
                                                             settings):
    """LE DEFAUT QUI RENDAIT LA CHOSE IMPOSSIBLE.

    `HotesDesSitesMiddleware` exigeait « website__is_active=True » : un
    domaine sans Website n'etait JAMAIS autorise, et Django repondait 400
    DisallowedHost sur un domaine que l'ecran des domaines affichait
    pourtant comme actif.
    """
    # LE MIDDLEWARE AJOUTE L'HOTE A `ALLOWED_HOSTS` EN PLACE, et cette
    # mutation survit a tout le processus de test : asserter son absence
    # prealable rendait ce test dependant de l'ordre d'execution. On repart
    # donc d'une liste propre.
    settings.ALLOWED_HOSTS = ['testserver', 'localhost', '127.0.0.1']

    reponse = client.get('/', HTTP_HOST='orion.test')

    assert reponse.status_code == 200, (
        'un domaine declare actif doit etre accepte sans passer par le .env')
    assert 'orion.test' in settings.ALLOWED_HOSTS, (
        "c'est bien le middleware qui l'a autorise")


def test_un_domaine_inconnu_reste_refuse(client, db, settings):
    """LA PROTECTION NE DOIT PAS AVOIR SAUTE. Autoriser un nom inconnu
    rouvrirait l'empoisonnement de l'en-tete Host."""
    settings.ALLOWED_HOSTS = ['testserver', 'localhost', '127.0.0.1']

    reponse = client.get('/', HTTP_HOST='inconnu.test')

    assert reponse.status_code == 400


# ═══ 6. LE CAS MIXTE : UNE CIBLE ORION *ET* UN SITE RATTACHÉ ════════════════
#
# Rien n'empeche de rattacher un Website a un domaine dont la cible est le
# site de presentation : `WebsiteDomain.website` existe et reste utilisable.
# Alors `request.website` EST pose, `VitrineParDomaineMiddleware` ne sort
# plus tot, et sans sa garde il reecrit vers « /sites/<slug>/orion/ » -- une
# adresse sans route. La garde n'est exercee QUE par ce cas-la : sans ce
# test, un mutant la supprimait sans rien casser.

def test_une_cible_orion_avec_un_site_rattache_sert_quand_meme_la_presentation(
        client, db):
    from apps.core.models import Company
    from apps.websites.models import Website, WebsiteDomain

    entreprise = Company.objects.create(name='O', slug='o-mixte')
    site = Website.objects.create(
        company=entreprise, name='Fiche', slug='fiche-mixte',
        site_type='showcase', status='published', is_published=True,
        is_active=True)
    WebsiteDomain.objects.create(
        website=site, company=entreprise, domain='mixte.test',
        target_type='orion_site', status='active', is_primary=True)

    reponse = client.get('/', HTTP_HOST='mixte.test')

    assert reponse.status_code == 200
    gabarits = [t.name for t in reponse.templates if t.name]
    assert any('orion_website' in n for n in gabarits), gabarits
    assert not any('sites/' in n for n in gabarits), gabarits


def test_une_cible_vide_reste_un_hote_autorise(client, db, settings):
    """UNE LIGNE TROUVEE N'EST PAS UNE LIGNE REFUSEE.

    Le cache distingue '' (refuse) de toute autre valeur (autorise). Si l'on
    y range directement le `target_type`, un domaine dont ce champ est vide
    -- possible par une mise a jour directe, ou par une migration passee --
    se retrouverait refuse alors qu'il est actif et rattache a un site.
    """
    from apps.core.models import Company
    from apps.websites.models import Website, WebsiteDomain

    entreprise = Company.objects.create(name='V', slug='v-cible-vide')
    site = Website.objects.create(
        company=entreprise, name='V', slug='v-cible-vide-site',
        site_type='showcase', status='published', is_published=True,
        is_active=True)
    domaine = WebsiteDomain.objects.create(
        website=site, company=entreprise, domain='vide.test',
        status='active', is_primary=True)
    WebsiteDomain.objects.filter(pk=domaine.pk).update(target_type='')
    settings.ALLOWED_HOSTS = ['testserver', 'localhost', '127.0.0.1']

    reponse = client.get('/', HTTP_HOST='vide.test')

    assert reponse.status_code != 400, (
        'un domaine actif ne doit pas devenir injoignable parce que sa '
        'cible est vide')
    assert 'vide.test' in settings.ALLOWED_HOSTS
