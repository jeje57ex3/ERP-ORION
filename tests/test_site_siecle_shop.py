# -*- coding: utf-8 -*-
"""Le site SIÈCLE est servi en fichiers, à la racine de siecle.shop.

CE QUI MANQUAIT

L'ERP savait rendre un site de deux façons : des pages construites en base,
ou une SPA React dont on sert l'`index.html` pour toutes les routes. Un
site livré tel quel — HTML, CSS, JavaScript, images, sans compilation —
n'entrait dans aucune des deux. Lui servir son `index.html` pour tout ne
marche pas : ses ressources sont en chemins RELATIFS, donc demander
« styles/main.css » recevrait la page d'accueil, et le navigateur
l'appliquerait comme du CSS — c'est-à-dire pas du tout.

CE QUE CES TESTS SURVEILLENT EN PRIORITÉ

1. LA TRAVERSÉE DE CHEMIN. Un chemin d'URL devient un chemin de fichier.
   C'est le seul endroit de cette livraison où un défaut ne donne pas une
   page cassée mais une fuite de secrets. Les tests attaquent le dossier
   par « .. », par son équivalent encodé, par un dossier frère au préfixe
   commun et par un fichier caché.

2. LA COMPLÉTUDE DE LA COPIE. Le site a été copié fichier par fichier dans
   le dépôt. Un fichier oublié ne casse pas le démarrage, ne lève aucune
   erreur et ne se voit qu'à l'œil sur la page publiée : d'où un test qui
   relit `index.html` et exige que chaque ressource référencée existe.

3. LE TYPE MIME. `mimetypes.guess_type` lit la base du système — sous
   Windows, le registre, qui rend régulièrement « text/plain » pour un
   .js. Un script servi en text/plain n'est pas exécuté : le site
   s'afficherait sans aucun comportement, sans rien dire.
"""
import io
import json
import os
import re

import pytest
from django.urls import reverse

pytestmark = pytest.mark.django_db

HOTE = 'siecle.shop'


# ─── Le decor ────────────────────────────────────────────────────────────────

@pytest.fixture
def entreprise(db):
    from apps.core.models import Company
    return Company.objects.create(name='SIECLE Paris', slug='siecle-paris')


@pytest.fixture
def site(entreprise):
    from apps.websites.models import Website
    return Website.objects.create(
        company=entreprise, name='SIÈCLE Paris', slug='siecle-shop',
        site_type='ecommerce', dossier_statique='siecle-shop',
        domain=HOTE, is_active=True, is_published=True, status='published')


@pytest.fixture
def domaine(entreprise, site):
    from apps.websites.models import WebsiteDomain
    return WebsiteDomain.objects.create(
        company=entreprise, website=site, domain=HOTE, domain_type='root',
        target_type='shop', status='active', is_primary=True)


def _racine():
    from django.conf import settings
    from apps.websites.site_statique import RACINE_DES_SITES
    return os.path.join(str(settings.BASE_DIR), RACINE_DES_SITES,
                        'siecle-shop')


def _sert_le_site(reponse):
    """Cette reponse vient-elle du dossier du site ?

    LES TROIS PREMIERS TESTS « N'EST PAS SERVI » NE MESURAIENT RIEN, et
    c'est la campagne de mutation qui l'a dit. Ils lisaient
    `reponse.content` -- or le middleware rend un `FileResponse`, qui est
    une reponse en FLOT : `.content` n'y existe pas, le `getattr` rendait
    b'' et l'assertion « le corps ne contient pas le site » etait donc
    vraie meme quand le site etait servi.

    On regarde le flot lui-meme : le middleware rend TOUJOURS un fichier,
    et aucune vue de l'ERP n'en rend sur ces adresses.
    """
    return bool(getattr(reponse, 'streaming', False))


# ═══ 1. LE DOSSIER DU SITE EST COMPLET ══════════════════════════════════════

def test_le_dossier_du_site_existe_avec_sa_page_d_accueil():
    from apps.websites.site_statique import PAGE_D_ACCUEIL

    assert os.path.isdir(_racine()), (
        'le dossier sites_statiques/siecle-shop/ est absent du depot')
    assert os.path.isfile(os.path.join(_racine(), PAGE_D_ACCUEIL))


def test_toutes_les_ressources_de_la_page_existent():
    """LE TEST QUI SURVEILLE LA COPIE.

    Un fichier oublie ne leve rien : la page s'affiche, simplement sans sa
    feuille de style, sans son script ou avec une image vide. Cela ne se
    voit qu'a l'oeil, sur le site publie.
    """
    page = io.open(os.path.join(_racine(), 'index.html'),
                   encoding='utf-8').read()

    references = set()
    for attribut in ('href', 'src'):
        for valeur in re.findall(r'%s="([^"]+)"' % attribut, page):
            # Les ancres internes (« #collections ») ne sont pas des
            # fichiers : le site route ses pages par fragment.
            if valeur.startswith('#') or valeur.startswith('http'):
                continue
            references.add(valeur.split('?')[0].split('#')[0])

    assert references, 'aucune ressource relevee : le relevé est casse'
    manquantes = [chemin for chemin in sorted(references)
                  if not os.path.isfile(os.path.join(_racine(), *chemin.split('/')))]
    assert manquantes == []


def test_les_images_du_catalogue_existent():
    """Le catalogue nomme ses photos dans un fichier de donnees, que
    `index.html` ne mentionne pas : le test precedent ne les voit pas."""
    source = io.open(os.path.join(_racine(), 'scripts', 'data',
                                  'products.js'), encoding='utf-8').read()

    images = set(re.findall(r'["\'](assets/[^"\']+)["\']', source))
    assert len(images) > 20, 'releve des photos du catalogue casse'

    manquantes = [chemin for chemin in sorted(images)
                  if not os.path.isfile(os.path.join(_racine(), *chemin.split('/')))]
    assert manquantes == []


def test_le_fichier_de_donnees_de_la_carte_est_lisible():
    """`events.js` le lit par `fetch` et se rabat silencieusement sur une
    liste vide en cas d'erreur : un JSON casse ne se verrait pas."""
    chemin = os.path.join(_racine(), 'data', 'golden-map-locations.json')
    assert os.path.isfile(chemin)
    charge = json.loads(io.open(chemin, encoding='utf-8').read())
    assert isinstance(charge.get('locations'), list)


# ═══ 2. LA TRAVERSEE DE CHEMIN ══════════════════════════════════════════════

@pytest.mark.parametrize('attaque', [
    '/../erp_btp/settings/base.py',
    '/../../.env',
    '/assets/../../manage.py',
    '/styles/../../../erp_btp/settings/base.py',
    '/..%2f..%2f.env',
    '/....//.env',
])
def test_aucun_chemin_ne_sort_du_dossier(attaque):
    """LE DANGER DE CE MODULE. Un chemin d'URL devient un chemin de
    fichier : sans garde, « /../../.env » servirait les secrets de
    l'installation — cle Django, mots de passe de base, jetons Cloudflare.

    La garde porte sur le chemin RESOLU. Refuser la chaine « .. » a
    l'entree laisserait passer son equivalent encode, les separateurs
    Windows et un lien symbolique qui sort sans contenir le moindre point.
    """
    from apps.websites.site_statique import fichier_demande

    assert fichier_demande(_racine(), attaque) is None


def test_un_dossier_frere_au_prefixe_commun_est_refuse(tmp_path):
    """« siecle-shop-prive » commence par « siecle-shop ».

    Comparer les chemins sans le separateur final laisserait passer tout
    dossier voisin dont le nom commence par celui du site.
    """
    from apps.websites.site_statique import fichier_demande

    (tmp_path / 'site').mkdir()
    (tmp_path / 'site' / 'index.html').write_text('<!doctype html>')
    (tmp_path / 'site-prive').mkdir()
    (tmp_path / 'site-prive' / 'secrets.html').write_text('x')

    assert fichier_demande(str(tmp_path / 'site'),
                           '/../site-prive/secrets.html') is None


def test_un_fichier_cache_n_est_pas_servi(tmp_path):
    """Un fichier qui commence par un point est une configuration, un
    reste d'outil ou un fichier d'hebergeur — jamais une ressource du
    site."""
    from apps.websites.site_statique import fichier_demande

    (tmp_path / '.env.html').write_text('SECRET=1')

    assert fichier_demande(str(tmp_path), '/.env.html') is None


def test_le_fichier_headers_de_cloudflare_n_est_pas_servi():
    """« _headers » est une configuration d'hebergeur. Il n'a pas d'
    extension connue, donc il n'est pas servi — et ce test le fige, parce
    que le rendre public reviendrait a publier la configuration."""
    from apps.websites.site_statique import fichier_demande

    assert os.path.isfile(os.path.join(_racine(), '_headers'))
    assert fichier_demande(_racine(), '/_headers') is None


@pytest.mark.parametrize('nom', ['notes.md', 'export.csv', 'script.py',
                                 'sauvegarde.bak', 'archive.zip'])
def test_les_extensions_inconnues_ne_sont_pas_servies(tmp_path, nom):
    """LISTE BLANCHE ET NON LISTE NOIRE. Un dossier de site finit toujours
    par contenir autre chose que le site, et une liste noire oublie
    toujours un cas."""
    from apps.websites.site_statique import fichier_demande

    (tmp_path / nom).write_text('contenu')

    assert fichier_demande(str(tmp_path), '/' + nom) is None


def test_un_fichier_du_site_est_bien_trouve():
    """La contrepartie : a force de refuser, il faut verifier qu'on sert
    encore quelque chose."""
    from apps.websites.site_statique import fichier_demande

    trouve = fichier_demande(_racine(), '/styles/main.css')
    assert trouve is not None
    assert trouve.endswith(os.path.join('styles', 'main.css'))


def test_une_racine_non_normalisee_sert_quand_meme_le_site():
    """LE DOSSIER EST RESOLU LUI AUSSI, et ce n'est pas une symetrie
    d'ecriture.

    Comparer un chemin resolu a une racine qui ne l'est pas refuserait
    TOUT -- le site ne serait plus servi du tout, et rien dans la page ne
    dirait pourquoi. Le cas arrive des que l'installation vit derriere un
    lien symbolique, ce qui est l'ordinaire d'un deploiement.
    """
    from apps.websites.site_statique import fichier_demande

    detournee = os.path.join(_racine(), 'styles', '..')

    assert fichier_demande(detournee, '/styles/main.css') is not None


def test_un_dossier_rend_sa_page_d_accueil():
    from apps.websites.site_statique import fichier_demande

    assert fichier_demande(_racine(), '/').endswith('index.html')
    assert fichier_demande(_racine(), '').endswith('index.html')


# ═══ 3. LE TYPE MIME, ECRIT ET NON DEVINE ═══════════════════════════════════

@pytest.mark.parametrize('fichier,attendu', [
    ('page.html', 'text/html; charset=utf-8'),
    ('app.js', 'text/javascript; charset=utf-8'),
    ('main.css', 'text/css; charset=utf-8'),
    ('photo.webp', 'image/webp'),
    ('logo.png', 'image/png'),
    ('carte.json', 'application/json; charset=utf-8'),
])
def test_le_type_mime_est_celui_du_tableau(fichier, attendu):
    """`mimetypes.guess_type` lit la base du SYSTEME — sous Windows, le
    registre, qui rend regulierement « text/plain » pour un .js. Un script
    servi en text/plain n'est pas execute par le navigateur : le site
    s'afficherait sans aucun comportement, et rien ne dirait pourquoi."""
    from apps.websites.site_statique import type_du_fichier

    assert type_du_fichier('/un/chemin/' + fichier) == attendu


def test_l_extension_est_lue_sans_tenir_compte_de_la_casse():
    from apps.websites.site_statique import type_du_fichier

    assert type_du_fichier('PHOTO.WEBP') == 'image/webp'


# ═══ 4. LE DOSSIER LU SUR LE SITE ═══════════════════════════════════════════

def test_un_site_sans_dossier_reste_rendu_par_orion(site):
    """None et non une chaine vide : chercher un dossier vide a la racine
    du depot servirait le depot lui-meme."""
    from apps.websites.site_statique import dossier_du_site

    site.dossier_statique = ''
    assert dossier_du_site(site) is None


@pytest.mark.parametrize('valeur', ['../erp_btp', '..', 'a/b', '.cache',
                                    'inexistant'])
def test_un_dossier_fautif_ne_resout_jamais(site, valeur):
    """Le champ est un SlugField, mais une ligne ecrite par une migration,
    un import ou l'admin Django ne passe par aucun formulaire."""
    from apps.websites.site_statique import dossier_du_site

    site.dossier_statique = valeur
    assert dossier_du_site(site) is None


def test_le_dossier_du_site_siecle_resout(site):
    from apps.websites.site_statique import dossier_du_site

    assert dossier_du_site(site) == _racine()


# ═══ 5. LES EN-TETES DE SECURITE ════════════════════════════════════════════

def test_les_en_tetes_concordent_avec_le_fichier_du_site():
    """« _headers » est lu par Cloudflare, jamais par Orion.

    Servi ici, personne ne lit ce fichier : les en-tetes disparaitraient
    sans que rien ne le signale, et la protection annoncee dans le depot
    du site n'existerait plus en production. Les deux listes sont donc
    recopiees, et ce test les tient ensemble.
    """
    from apps.websites.site_statique import EN_TETES_DE_SECURITE

    brut = io.open(os.path.join(_racine(), '_headers'),
                   encoding='utf-8').read()

    dans_le_fichier = {}
    for ligne in brut.splitlines():
        if ':' in ligne and not ligne.strip().startswith('/'):
            nom, valeur = ligne.split(':', 1)
            dans_le_fichier[nom.strip()] = valeur.strip()

    assert dans_le_fichier == EN_TETES_DE_SECURITE


def test_la_reponse_porte_les_en_tetes_de_securite():
    from apps.websites.site_statique import (EN_TETES_DE_SECURITE,
                                             reponse_du_fichier)

    reponse = reponse_du_fichier(os.path.join(_racine(), 'index.html'))
    try:
        for nom, valeur in EN_TETES_DE_SECURITE.items():
            assert reponse[nom] == valeur
    finally:
        reponse.close()


# ═══ 6. LE SITE SERVI DE BOUT EN BOUT ═══════════════════════════════════════

def test_la_racine_du_domaine_rend_la_page_du_site(client, domaine):
    """LE TEST DE LA DEMANDE : « siecle.shop » doit ouvrir le site, et non
    l'ecran de connexion de l'ERP."""
    reponse = client.get('/', HTTP_HOST=HOTE)

    assert reponse.status_code == 200
    assert reponse['Content-Type'] == 'text/html; charset=utf-8'
    corps = b''.join(reponse.streaming_content)
    assert b'SI\xc3\x88CLE' in corps


def test_la_feuille_de_style_arrive_en_css(client, domaine):
    """CE QUI AURAIT CASSE SI ON AVAIT COPIE LE MOYEN DE LA SPA.

    La SPA rend son index.html pour TOUTES les routes. Ici les ressources
    sont en chemins relatifs : la feuille de style serait arrivee en HTML,
    et le navigateur l'aurait ignoree sans un mot.
    """
    reponse = client.get('/styles/main.css', HTTP_HOST=HOTE)

    assert reponse.status_code == 200
    assert reponse['Content-Type'] == 'text/css; charset=utf-8'


def test_le_script_arrive_en_javascript(client, domaine):
    reponse = client.get('/scripts/app.js', HTTP_HOST=HOTE)

    assert reponse.status_code == 200
    assert reponse['Content-Type'] == 'text/javascript; charset=utf-8'


def test_une_image_du_catalogue_est_servie(client, domaine):
    reponse = client.get('/assets/logo.png', HTTP_HOST=HOTE)

    assert reponse.status_code == 200
    assert reponse['Content-Type'] == 'image/png'


def test_le_fichier_json_de_la_carte_est_servi(client, domaine):
    """`events.js` le demande par `fetch` et se rabat silencieusement sur
    une liste vide : s'il arrivait en HTML, la carte serait simplement
    vide, sans erreur."""
    reponse = client.get('/data/golden-map-locations.json', HTTP_HOST=HOTE)

    assert reponse.status_code == 200
    assert reponse['Content-Type'] == 'application/json; charset=utf-8'


def test_une_adresse_profonde_ouvre_le_site(client, domaine):
    """Le site route ses pages par fragment (« #collections ») : le serveur
    ne voit que « / ». Une adresse tapee a la main doit quand meme ouvrir
    le site plutot qu'une erreur de l'ERP."""
    reponse = client.get('/collections', HTTP_HOST=HOTE)

    assert reponse.status_code == 200
    assert reponse['Content-Type'] == 'text/html; charset=utf-8'


def test_une_ressource_absente_rend_404_et_non_la_page_d_accueil(client,
                                                                 domaine):
    """Renvoyer la page d'accueil en 200 a la place d'une image absente
    masquerait le defaut, et un script manquant arriverait en HTML — le
    navigateur echouerait alors sur une erreur de syntaxe incomprehensible
    au lieu d'un franc 404."""
    reponse = client.get('/scripts/inexistant.js', HTTP_HOST=HOTE)

    assert reponse.status_code == 404


@pytest.mark.parametrize('chemin', ['/admin/', '/api/', '/orion-admin/',
                                    '/client/', '/i18n/'])
def test_l_erp_reste_joignable_depuis_le_domaine_du_site(client, domaine,
                                                         chemin):
    """Sans ce garde, une erreur de reglage se reparerait depuis un ecran
    devenu lui-meme inaccessible.

    UN CHEMIN SANS EXTENSION, et c'est tout le test. La premiere version
    demandait « /static/css/orion.css » : avec ou sans le garde, ce
    fichier est absent du dossier du site, donc la reponse etait 404 dans
    les deux cas et la mutation survivait. Un chemin sans extension, lui,
    tombe sur le repli vers la page d'accueil -- c'est la que le
    detournement se voit.
    """
    reponse = client.get(chemin, HTTP_HOST=HOTE)

    assert not _sert_le_site(reponse), (
        'le chemin reserve %s a ete detourne vers le site' % chemin)


def test_un_hote_interne_n_est_pas_detourne(client, domaine):
    """L'ERP s'administre aussi par son adresse interne : y servir le site
    rendrait l'ERP injoignable depuis la seule adresse qui reste quand un
    domaine est mal regle."""
    reponse = client.get('/', HTTP_HOST='localhost')

    assert not _sert_le_site(reponse)


def test_un_site_non_publie_n_est_pas_servi(client, domaine, site):
    """Herite du resolveur, qui ne pose « request.website » que pour un
    site publie. Refaire cette decision ici aurait fini par la
    contredire."""
    site.is_published = False
    site.save()

    reponse = client.get('/', HTTP_HOST=HOTE)

    assert not _sert_le_site(reponse)


def test_un_domaine_inconnu_ne_sert_pas_le_site(client, domaine):
    reponse = client.get('/', HTTP_HOST='autre-domaine.example')

    assert not _sert_le_site(reponse)


# ═══ 7. LA MISE EN PLACE PAR LA MIGRATION ═══════════════════════════════════

def _poser_le_site():
    from django.apps import apps as registre

    module = __import__('apps.websites.migrations.0031_site_siecle_shop',
                        fromlist=['poser_le_site'])
    module.poser_le_site(registre, None)


def test_la_migration_pose_le_site_sur_l_entreprise_siecle(entreprise):
    from apps.websites.models import Website, WebsiteDomain

    _poser_le_site()

    site = Website.objects.get(slug='siecle-shop')
    assert site.company_id == entreprise.pk
    assert site.dossier_statique == 'siecle-shop'
    assert site.is_published is True
    assert site.status == 'published'

    nom = WebsiteDomain.objects.get(domain=HOTE)
    assert nom.website_id == site.pk
    assert nom.status == 'active'
    assert nom.is_primary is True


def test_la_migration_ne_cree_aucune_entreprise(db):
    """Creer une entreprise engage le cloisonnement, les modules et la
    facturation : c'est une decision, pas un effet de bord d'une mise a
    jour."""
    from apps.core.models import Company
    from apps.websites.models import Website

    _poser_le_site()

    assert Company.objects.count() == 0
    assert Website.objects.filter(slug='siecle-shop').count() == 0


def test_la_migration_se_rejoue_sans_rien_dupliquer(entreprise):
    """Une migration de donnees se rejoue sur une base restauree, et la
    mise a jour peut la relancer."""
    from apps.websites.models import Website, WebsiteDomain

    _poser_le_site()
    _poser_le_site()

    assert Website.objects.filter(slug='siecle-shop').count() == 1
    assert WebsiteDomain.objects.filter(domain=HOTE).count() == 1


def test_la_migration_publie_un_site_deja_cree_mais_non_publie(entreprise):
    """Un site cree sans etre publie laisserait « siecle.shop » sur
    l'ecran de connexion de l'ERP — ce qu'on ne distingue pas d'une
    panne."""
    from apps.websites.models import Website

    Website.objects.create(company=entreprise, name='Ancien',
                           slug='siecle-shop', is_published=False,
                           status='draft')

    _poser_le_site()

    site = Website.objects.get(slug='siecle-shop')
    assert site.is_published is True
    assert site.dossier_statique == 'siecle-shop'


def test_un_domaine_deja_pris_ailleurs_n_est_pas_deplace(entreprise):
    """Deplacer silencieusement un domaine deja rattache couperait le site
    qui s'en sert, et personne ne saurait pourquoi."""
    from apps.websites.models import Website, WebsiteDomain

    autre = Website.objects.create(company=entreprise, name='Autre',
                                   slug='autre-site')
    WebsiteDomain.objects.create(company=entreprise, website=autre,
                                 domain=HOTE, status='active')

    _poser_le_site()

    assert WebsiteDomain.objects.get(domain=HOTE).website_id == autre.pk


def test_l_entreprise_est_retrouvee_par_le_site_siecle_existant(db):
    """La boutique React « siecle » existe depuis longtemps et porte, elle,
    le bon rattachement : s'y raccrocher evite de creer le nouveau site
    sous une entreprise etrangere si quelqu'un a renomme la sienne."""
    from apps.core.models import Company
    from apps.websites.models import Website

    maison = Company.objects.create(name='Maison M', slug='maison-m')
    Website.objects.create(company=maison, name='Boutique', slug='siecle')

    _poser_le_site()

    assert Website.objects.get(slug='siecle-shop').company_id == maison.pk


# ═══ 8. LE CHAMP SE REGLE DEPUIS L'ECRAN ════════════════════════════════════

def test_le_formulaire_du_site_expose_le_dossier():
    """Sans terminal : un dossier qui ne se corrige qu'en base n'est pas
    administrable."""
    from apps.websites.forms import WebsiteAdminForm

    assert 'dossier_statique' in WebsiteAdminForm().fields


def test_l_ecran_du_site_affiche_le_champ(client, entreprise, site,
                                          django_user_model):
    """Ce gabarit nomme ses champs UN PAR UN : un champ ajoute au
    formulaire sans etre ajoute au gabarit reste invisible, donc sans
    effet, et rien ne le signale.

    LE RENDU, ET NON LA SOURCE. La premiere version cherchait
    « form.dossier_statique » dans le fichier du gabarit -- une chaine qui
    survit a sa propre mise en commentaire. La campagne de mutation l'a
    montre : commenter la ligne laissait le test vert.
    """
    personne = django_user_model.objects.create_user(
        username='patron-web', password='motdepasse-jetable')
    personne.profile.companies.add(entreprise)
    personne.profile.current_company = entreprise
    personne.profile.save()
    client.force_login(personne)

    reponse = client.get(reverse('websites:website_edit', args=[site.pk]))

    assert reponse.status_code == 200
    assert 'name="dossier_statique"' in reponse.content.decode('utf-8')


def test_le_champ_refuse_un_chemin(site):
    """SlugField : la valeur devient un morceau de chemin de fichier. Un
    champ libre accepterait « ../.. » et servirait le depot entier."""
    from apps.websites.forms import WebsiteAdminForm

    donnees = {'name': 'SIÈCLE', 'site_type': 'ecommerce',
               'status': 'published', 'language': 'fr', 'currency': 'EUR',
               'country': 'France', 'dossier_statique': '../erp_btp'}
    formulaire = WebsiteAdminForm(donnees, instance=site)

    assert not formulaire.is_valid()
    assert 'dossier_statique' in formulaire.errors


def test_le_middleware_est_declare_avant_la_vitrine():
    """L'ORDRE EST LE REGLAGE. Place apres, la vitrine aurait deja reecrit
    le chemin vers « /sites/<slug>/... » — une adresse qui ne correspond a
    aucune route pour un site livre en fichiers, donc 404 sur son propre
    domaine."""
    from django.conf import settings

    liste = list(settings.MIDDLEWARE)
    statique = 'apps.websites.site_statique.SiteStatiqueMiddleware'
    resolveur = 'apps.websites.middleware.WebsiteResolverMiddleware'
    vitrine = ('apps.websites.domaine_vitrine_middleware.'
               'VitrineParDomaineMiddleware')

    assert statique in liste
    assert liste.index(resolveur) < liste.index(statique) < liste.index(vitrine)


# =============================================================================
# 7. LE DIAGNOSTIC, PLUTOT QU'UN TERMINAL
# =============================================================================
#
# CINQ CONDITIONS decident si Orion sert le dossier, et quand l'une manque le
# visiteur voit l'ERP -- ou rien -- sans qu'aucun ecran ne dise laquelle. Le
# cas vecu : dossier depose, domaine branche, route d'ingress posee, et
# toujours aucune page. Trouver la cause demandait de lire la base et le
# disque en ligne de commande, ce qui n'est pas administrer.
#
# Ce que ce diagnostic NE fait PAS : du reseau. Il repond a une seule
# question -- Orion, lui, servirait-il ce dossier ?


def _titres(constats):
    return ' | '.join(c['titre'] for c in constats)


def test_un_site_qui_n_est_pas_livre_en_fichiers_n_a_aucun_constat(entreprise):
    """LA LISTE VIDE EST CE QUI MASQUE LE BLOC. Le gabarit ne decide de
    rien : il boucle. Un constat rendu ici pour un site ordinaire
    afficherait un diagnostic de fichiers sur un site qui n'en a pas."""
    from apps.websites.models import Website
    from apps.websites.site_statique import diagnostic_du_site

    ordinaire = Website.objects.create(
        company=entreprise, name='Vitrine', slug='vitrine-diag')

    assert diagnostic_du_site(ordinaire) == []


def test_le_site_siecle_passe_tous_les_constats(site, domaine):
    """LE DECOR EST L'ETAT REEL VOULU : dossier present, page d'accueil,
    site publie, domaine actif. Tous les constats doivent etre au vert --
    sinon le diagnostic accuserait une installation correcte."""
    from apps.websites.site_statique import diagnostic_du_site

    constats = diagnostic_du_site(site)

    assert constats, 'un site livre en fichiers doit produire des constats'
    assert all(c['ok'] for c in constats), _titres(constats)


def test_un_dossier_absent_du_serveur_est_nomme(entreprise):
    """LE CAS LE PLUS TROMPEUR. Un dossier versionne dans le depot n'est pas
    un dossier present sur l'appliance tant que la mise a jour n'a pas ete
    tiree : le champ est juste, l'ecran affiche « En fichiers », et il n'y a
    aucun fichier a servir."""
    from apps.websites.models import Website
    from apps.websites.site_statique import diagnostic_du_site

    fantome = Website.objects.create(
        company=entreprise, name='Fantome', slug='site-fantome',
        dossier_statique='dossier-qui-n-existe-pas', is_active=True,
        is_published=True, status='published')

    constats = diagnostic_du_site(fantome)

    assert len(constats) == 1, (
        'on s arrete au premier constat : les suivants parleraient du '
        'contenu d un dossier absent')
    assert constats[0]['ok'] is False
    assert 'dossier-qui-n-existe-pas' in constats[0]['detail']
    assert 'mise à jour' in constats[0]['detail']


def test_un_dossier_sans_page_d_accueil_est_nomme(entreprise, tmp_path,
                                                  monkeypatch):
    """LE PIEGE DU DOSSIER PARENT. L'archive livree contenait
    « SIECLE-site-v24-.../siecle-site/index.html » : deposer le dossier
    PARENT donne un dossier qui existe, sans index.html a sa racine."""
    from django.conf import settings
    from apps.websites.models import Website
    from apps.websites import site_statique

    racine = tmp_path / site_statique.RACINE_DES_SITES / 'sans-accueil'
    (racine / 'siecle-site').mkdir(parents=True)
    (racine / 'siecle-site' / 'index.html').write_text('<html></html>',
                                                       encoding='utf-8')
    monkeypatch.setattr(settings, 'BASE_DIR', str(tmp_path))

    parent = Website.objects.create(
        company=entreprise, name='Parent', slug='site-parent',
        dossier_statique='sans-accueil', is_active=True, is_published=True,
        status='published')

    constats = site_statique.diagnostic_du_site(parent)

    manques = [c for c in constats if not c['ok']]
    assert any('accueil' in c['titre'] for c in manques), _titres(constats)
    assert any('dossier parent' in c['detail'] for c in manques)


def test_un_site_non_publie_est_nomme(site, domaine):
    """SANS PUBLICATION, `WebsiteResolverMiddleware` NE POSE PAS
    `request.website`, et le middleware des fichiers sort a sa premiere
    ligne -- dossier ou pas. Le dossier serait parfait et le site muet."""
    from apps.websites.site_statique import diagnostic_du_site

    site.is_published = False
    site.save(update_fields=['is_published'])

    manques = [c for c in diagnostic_du_site(site) if not c['ok']]

    assert any('publié' in c['titre'] for c in manques)


def test_un_domaine_a_configurer_n_est_pas_resolvable(site, domaine):
    """LE MAILLON QU'AUCUN ECRAN NE FORMULAIT AINSI. `get_website_by_host`
    n'accepte qu'un domaine « actif » OU « DNS verifie ». On lit « A
    configurer » sans savoir que cela signifie « ce nom ne menera nulle
    part », meme avec un CNAME parfait chez Cloudflare."""
    from apps.websites.site_statique import diagnostic_du_site

    domaine.status = 'pending'
    domaine.dns_verified = False
    domaine.save(update_fields=['status', 'dns_verified'])

    manques = [c for c in diagnostic_du_site(site) if not c['ok']]

    assert any('résolvable' in c['titre'] for c in manques), _titres(
        diagnostic_du_site(site))
    detail = next(c['detail'] for c in manques if 'résolvable' in c['titre'])
    assert 'siecle.shop' in detail
    assert 'Cloudflare' in detail


def test_un_domaine_verifie_sans_etre_actif_resout(site, domaine):
    """LES DEUX VOIES COMPTENT, et c'est la condition exacte de
    `get_website_by_host` : « actif » OU « DNS verifie ». N'en garder qu'une
    accuserait un domaine qu'Orion sert pourtant."""
    from apps.websites.site_statique import diagnostic_du_site

    domaine.status = 'dns_verified'
    domaine.dns_verified = True
    domaine.save(update_fields=['status', 'dns_verified'])

    constats = diagnostic_du_site(site)

    assert all(c['ok'] for c in constats), _titres(constats)


def test_un_site_sans_aucun_domaine_est_nomme(site):
    """L'ADRESSE INTERNE NE SERT JAMAIS LE SITE, et c'est voulu : depuis
    « localhost:8000 » c'est l'ERP qui repond. Sans domaine declare, le
    dossier n'est atteignable par personne."""
    from apps.websites.site_statique import diagnostic_du_site

    manques = [c for c in diagnostic_du_site(site) if not c['ok']]

    assert any('Aucun domaine déclaré' in c['titre'] for c in manques)
    detail = next(c['detail'] for c in manques
                  if 'Aucun domaine déclaré' in c['titre'])
    assert 'adresse interne' in detail


def test_l_ecran_du_site_affiche_le_diagnostic(client, entreprise, site,
                                               domaine, django_user_model):
    """LE DIAGNOSTIC NE SERT A RIEN S'IL N'EST PAS A L'ECRAN. La vue peut
    le calculer parfaitement et le gabarit ne jamais le rendre -- c'est
    arrive au bloc de la boutique Vite, dans l'autre sens."""
    from django.urls import reverse

    personne = django_user_model.objects.create_user(
        username='patron-diag', password='motdepasse-jetable')
    personne.profile.companies.add(entreprise)
    personne.profile.current_company = entreprise
    personne.profile.save()
    client.force_login(personne)

    reponse = client.get(reverse('websites:website_detail', args=[site.pk]))

    page = reponse.content.decode('utf-8')
    assert 'Site livré en fichiers' in page
    assert 'Dossier trouvé' in page
    assert 'siecle.shop' in page


def test_un_site_ordinaire_n_affiche_pas_le_bloc(client, entreprise,
                                                 django_user_model):
    """LA NON-REGRESSION : un diagnostic de fichiers sur un site construit
    dans Orion ferait chercher un dossier qui n'a pas lieu d'exister."""
    from django.urls import reverse

    from apps.websites.models import Website

    ordinaire = Website.objects.create(
        company=entreprise, name='Vitrine', slug='vitrine-sans-bloc')
    personne = django_user_model.objects.create_user(
        username='patron-sans-bloc', password='motdepasse-jetable')
    personne.profile.companies.add(entreprise)
    personne.profile.current_company = entreprise
    personne.profile.save()
    client.force_login(personne)

    reponse = client.get(reverse('websites:website_detail',
                                 args=[ordinaire.pk]))

    assert 'Site livré en fichiers' not in reponse.content.decode('utf-8')


def test_le_calendrier_du_site_est_livre():
    """LE SEUL FICHIER UTILE QUI MANQUAIT. Le dossier source en contenait 71
    hors notes ; 70 avaient ete copies. Le « .ics » figure dans les
    extensions servies et fait partie du site livre -- l'omettre laissait un
    dossier incomplet sans que rien ne le signale."""
    chemin = os.path.join(_racine(), 'SIECLE_Calendrier_2027_Apple.ics')

    assert os.path.isfile(chemin), 'le calendrier du site est absent'
    with open(chemin, encoding='utf-8') as fichier:
        assert fichier.readline().startswith('BEGIN:VCALENDAR')


def test_le_calendrier_du_site_est_servi(client, domaine):
    """LIVRE N'EST PAS SERVI, et la mutation l'a montre : retirer « .ics »
    des extensions servies ne faisait tomber aucun test. Le fichier etait
    sur le disque, le dossier complet, et Orion aurait rendu 404 -- un
    dossier parfait et une ressource muette."""
    reponse = client.get('/SIECLE_Calendrier_2027_Apple.ics', HTTP_HOST=HOTE)

    assert reponse.status_code == 200
    assert _sert_le_site(reponse)
    assert reponse['Content-Type'].startswith('text/calendar')


# =============================================================================
# 8. LES ADRESSES QUE LES ECRANS PROMETTENT
# =============================================================================
#
# LE SYMPTOME « AUCUNE PAGE » VENAIT DE LA, et non du dossier.
#
# La carte du site et l'ecran de detail proposaient tous deux
# « /sites/<slug>/ » -- affiche « http://127.0.0.1:8000/sites/<slug>/ » sur
# le detail -- comme adresse du site. MESURE : cette adresse rend
# « websites/public/home.html », la vitrine Django construite sur les
# WebsitePage. Un site livre en fichiers n'en a AUCUNE : la page revient en
# 200, vide, sans une ligne du dossier.
#
# C'est le lien le plus visible des deux ecrans. On l'ouvre, on voit une
# page qui n'est pas le site, et on conclut que rien ne fonctionne. Le
# dossier n'est servi que par SiteStatiqueMiddleware, sur un nom d'hote
# EXTERNE ; depuis l'adresse interne c'est l'ERP qui repond, et c'est voulu.


@pytest.fixture
def connecte(client, entreprise, django_user_model):
    personne = django_user_model.objects.create_user(
        username='patron-adresses', password='motdepasse-jetable')
    personne.profile.companies.add(entreprise)
    personne.profile.current_company = entreprise
    personne.profile.save()
    client.force_login(personne)
    return client


def test_l_adresse_locale_ne_rend_pas_le_site_livre(client, site):
    """LA MESURE QUI FONDE TOUTE CETTE SECTION. Si cette adresse rendait le
    site, il n'y aurait rien a corriger -- c'est donc elle qu'on verifie,
    et non l'intention qu'on prete au gabarit."""
    reponse = client.get(f'/sites/{site.public_slug}/', HTTP_HOST='localhost')

    assert reponse.status_code == 200, 'elle ne tombe meme pas en 404'
    assert 'TIME LEAVES' not in reponse.content.decode('utf-8', 'replace'), (
        'si le site etait rendu ici, ce bloc de tests n aurait pas lieu')
    assert any(g.name == 'websites/public/home.html'
               for g in reponse.templates), [g.name for g in reponse.templates]


def test_la_carte_du_site_ne_promet_pas_l_adresse_locale(connecte, site):
    """L'ECRAN DE LA CAPTURE. Le premier lien de la carte menait a une page
    vide ; il est remplace par le nom du dossier, sans lien."""
    from django.urls import reverse

    page = connecte.get(reverse('websites:website_list')).content.decode('utf-8')

    assert f'/sites/{site.public_slug}/' not in page
    assert 'siecle-shop/' in page, 'le dossier doit rester nomme'


def test_la_carte_du_site_ne_promet_pas_la_boutique_vite(connecte, site):
    """LE MEME DEFAUT QUE SUR L'ECRAN DE DETAIL, A UN AUTRE ENDROIT. Il y
    avait ete corrige ; cette carte-ci ne l'avait pas ete, et c'est elle que
    l'exploitant regardait."""
    from django.urls import reverse

    page = connecte.get(reverse('websites:website_list')).content.decode('utf-8')

    assert 'localhost:5173' not in page
    assert 'REACT' not in page


def test_l_ecran_de_detail_ne_promet_pas_le_port_8000(connecte, site):
    """« j'ai bien le site en port 8000 » : c'est CET ecran qui donnait
    l'adresse, copier-coller compris."""
    from django.urls import reverse

    page = connecte.get(reverse('websites:website_detail',
                                args=[site.pk])).content.decode('utf-8')

    assert '127.0.0.1:8000/sites/' not in page
    assert f'/sites/{site.public_slug}/' not in page
    assert 'dossier' in page.lower()


def test_un_site_ordinaire_garde_ses_adresses(connecte, entreprise):
    """LA NON-REGRESSION, et elle compte : pour un site construit DANS
    Orion, « /sites/<slug>/ » est la bonne adresse et la seule. La retirer
    pour tout le monde aurait soigne le symptome en cassant le cas
    nominal."""
    from django.urls import reverse

    from apps.websites.models import Website

    vitrine = Website.objects.create(
        company=entreprise, name='Vitrine', slug='vitrine-adresses',
        is_active=True, is_published=True, status='published')

    liste = connecte.get(reverse('websites:website_list')).content.decode('utf-8')
    detail = connecte.get(reverse('websites:website_detail',
                                  args=[vitrine.pk])).content.decode('utf-8')

    assert f'/sites/{vitrine.public_slug}/' in liste
    assert f'/sites/{vitrine.public_slug}/' in detail
    assert '127.0.0.1:8000/sites/' in detail


def test_une_boutique_react_garde_son_bloc_dans_la_liste(connecte, entreprise):
    """L'AUTRE NON-REGRESSION : une vraie boutique React, servie par Vite,
    doit garder son raccourci."""
    from django.urls import reverse

    from apps.websites.models import Website

    Website.objects.create(
        company=entreprise, name='Boutique', slug='boutique-liste',
        site_type='ecommerce', is_active=True, is_published=True,
        status='published')

    page = connecte.get(reverse('websites:website_list')).content.decode('utf-8')

    assert 'localhost:5173' in page


def test_une_vitrine_en_fichiers_ne_promet_pas_ses_quatre_pages(connecte,
                                                                entreprise):
    """LA MUTATION L'A TROUVE. Le decor de cette section est une boutique
    (site_type='ecommerce'), donc le bloc « Pages du site » -- reserve aux
    NON-boutiques -- n'y apparaissait jamais : rien ne le surveillait.

    Or `site_statique` n'est specifique a aucun site : une vitrine livree en
    fichiers est le cas general. Elle affichait alors quatre liens vers
    « /sites/<slug>/ », « /blog/ », « /contact/ » et « /devis/ » -- quatre
    pages vides en 200, et quatre occasions de conclure que le site est
    casse."""
    from django.urls import reverse

    from apps.websites.models import Website

    vitrine = Website.objects.create(
        company=entreprise, name='Vitrine livrée', slug='vitrine-fichiers',
        dossier_statique='siecle-shop', is_active=True, is_published=True,
        status='published')

    page = connecte.get(reverse('websites:website_detail',
                                args=[vitrine.pk])).content.decode('utf-8')

    assert 'Pages du site' not in page
    assert f'/sites/{vitrine.public_slug}/blog/' not in page


def test_une_vitrine_ordinaire_garde_ses_quatre_pages(connecte, entreprise):
    """LA NON-REGRESSION de la precedente : pour une vitrine construite dans
    Orion, ces quatre adresses sont justes et utiles."""
    from django.urls import reverse

    from apps.websites.models import Website

    vitrine = Website.objects.create(
        company=entreprise, name='Vitrine Orion', slug='vitrine-orion',
        is_active=True, is_published=True, status='published')

    page = connecte.get(reverse('websites:website_detail',
                                args=[vitrine.pk])).content.decode('utf-8')

    assert 'Pages du site' in page
    assert f'/sites/{vitrine.public_slug}/blog/' in page
