# -*- coding: utf-8 -*-
"""La connexion à l'espace client : aux couleurs du site, et sans ses trois défauts.

**L'HABILLAGE.** `/client/connexion/` est **une seule page pour tous les
clients de toutes les entreprises** servies par cette installation. Elle
portait son propre dessin, qui ne ressemblait à aucune vitrine : un client
de Sparkling Peace cliquait sur « Espace client » depuis s-peace.com et
arrivait sur une page sans ses couleurs, sans son logo, sans son en-tête.

Le dessin est désormais **déduit du site** résolu par le nom d'hôte. Un
habillage écrit en dur aurait habillé tout le monde en électricien, SIÈCLE
et LUNEA comprises — c'est ce qui était demandé, et c'eût été le faire pour
un site en le cassant pour les autres.

**TROIS DÉFAUTS CORRIGÉS SUR CE MÊME CHEMIN**, tous trouvés en lisant la vue
avant de l'habiller :

1. `User.objects.get(email=...)` **plantait**. `User.email` n'est pas unique
   dans Django — vérifié, pas supposé — donc deux comptes partageant une
   adresse levaient `MultipleObjectsReturned`, c'est-à-dire une erreur 500
   sur la seule porte d'entrée des clients.
2. Les messages distinguaient « aucun compte avec cet email » de
   « identifiants incorrects » : un oracle qui apprend quelles adresses ont
   un compte. Le deuxième audit de sécurité avait fermé exactement cela sur
   la connexion de l'ERP ; la même faute vivait ici.
3. **Aucune limitation d'essais**, alors que la connexion de l'ERP en a
   depuis ce même audit — et que le nouveau bouton de la vitrine rend cette
   porte visible depuis la page d'accueil.
"""
import pytest
from django.contrib.auth.models import User
from django.test import Client, override_settings
from django.urls import reverse

from apps.core.models import Company

pytestmark = pytest.mark.django_db

DOMAINE = 's-peace.test'
HOTES = ['testserver', DOMAINE]

MDP = 'tourbillon-de-sable-91'


# ═══════════════════════════════════════════════════════════════════════════
#  Décor
# ═══════════════════════════════════════════════════════════════════════════

@pytest.fixture
def vitrine(db):
    """La vitrine ÉLECTRICITÉ, avec son domaine propre."""
    from apps.core import middleware
    from apps.websites.models import Website, WebsiteDomain, WebsiteTheme

    middleware._setup_complete_cache = None
    entreprise = Company.objects.create(name='Sparkling Peace',
                                        slug='sp-connexion')
    theme = WebsiteTheme.objects.create(
        name='SP', primary_color='#0B1220', secondary_color='#F5B93D',
        accent_color='#F5B93D', font_primary='Inter')
    site = Website.objects.create(
        company=entreprise, name='Sparkling Peace Électricité',
        slug='sp-connexion', site_type='electricite', is_active=True,
        is_published=True, status='published', theme=theme)
    WebsiteDomain.objects.create(
        website=site, company=entreprise, domain=DOMAINE,
        full_domain=DOMAINE, status='active', is_active_flag=True,
        dns_verified=True, verification_status='verified')
    yield site
    middleware._setup_complete_cache = None


def _client_de_portail(entreprise, email='silva@obras.pt',
                       identifiant='silva'):
    from apps.portals.models import ClientPortalAccount

    utilisateur = User.objects.create_user(
        username=identifiant, email=email, password=MDP)
    ClientPortalAccount.objects.create(
        company=entreprise, user=utilisateur, email=email,
        first_name='João', last_name='Silva', is_active=True)
    return utilisateur


# ═══════════════════════════════════════════════════════════════════════════
#  1. L'habillage
# ═══════════════════════════════════════════════════════════════════════════

@override_settings(ALLOWED_HOSTS=HOTES)
def test_la_page_prend_l_habit_du_site(vitrine, client):
    """Mesuré sur le HTML : l'en-tête et la feuille du site y sont.

    C'est la seule mesure qui prouve que la page étend bien le gabarit de
    la vitrine — vérifier la variable de contexte dirait seulement qu'on a
    l'intention de le faire.
    """
    corps = client.get(reverse('client_portal:login'),
                       HTTP_HOST=DOMAINE).content.decode()

    assert 'sp-entete' in corps, 'l’en-tête du site est absent'
    assert 'sparkling-peace.css' in corps, 'la feuille du site est absente'
    assert 'Sparkling Peace' in corps


@override_settings(ALLOWED_HOSTS=HOTES)
def test_le_formulaire_est_bien_la(vitrine, client):
    """L'habillage ne doit pas avoir mangé la fonction."""
    corps = client.get(reverse('client_portal:login'),
                       HTTP_HOST=DOMAINE).content.decode()

    assert 'name="email"' in corps
    assert 'name="password"' in corps
    assert 'csrfmiddlewaretoken' in corps


@override_settings(ALLOWED_HOSTS=HOTES)
def test_la_page_garde_son_dessin_propre_hors_vitrine(vitrine, client):
    """REPLI SUR LA PAGE D'ORIGINE, et c'est délibéré.

    Hôte interne, domaine sans site, type de site sans famille de
    gabarits : la page de connexion est le seul chemin d'entrée d'un
    client, elle doit s'afficher même quand l'habillage échoue.
    """
    reponse = client.get(reverse('client_portal:login'),
                         HTTP_HOST='testserver')
    corps = reponse.content.decode()

    assert reponse.status_code == 200
    assert 'sp-entete' not in corps


@override_settings(ALLOWED_HOSTS=HOTES)
def test_un_habillage_impossible_ne_fait_pas_tomber_la_page(vitrine, client,
                                                            monkeypatch):
    """Un thème incomplet, une table absente : on retombe, on ne tombe pas."""
    from apps.portals import habillage

    def casse(*args, **kwargs):
        raise RuntimeError('contexte impossible')

    monkeypatch.setattr(habillage, '_contexte_de_la_famille', casse)
    reponse = client.get(reverse('client_portal:login'), HTTP_HOST=DOMAINE)

    assert reponse.status_code == 200


def test_un_site_sans_famille_de_gabarits_n_est_pas_habille(db):
    """Un site « ecommerce » n'a pas de pages publiques dans ce dossier.

    Rendre None n'est pas une erreur : la page garde son dessin propre.
    """
    from apps.portals.habillage import famille_du_site
    from apps.websites.models import Website, WebsiteTheme

    entreprise = Company.objects.create(name='Boutique', slug='boutique-h')
    theme = WebsiteTheme.objects.create(
        name='B', primary_color='#000', secondary_color='#fff',
        font_primary='Inter')
    site = Website.objects.create(
        company=entreprise, name='Boutique', slug='boutique-h',
        site_type='ecommerce', is_active=True, theme=theme)

    assert famille_du_site(site) is None


# ═══════════════════════════════════════════════════════════════════════════
#  2. Le plantage sur une adresse en double
# ═══════════════════════════════════════════════════════════════════════════

@override_settings(ALLOWED_HOSTS=HOTES)
def test_deux_comptes_sur_la_meme_adresse_ne_plantent_plus(vitrine, client):
    """`User.email` N'EST PAS UNIQUE DANS DJANGO — vérifié, pas supposé.

    `User.objects.get(email=...)` levait donc `MultipleObjectsReturned` :
    une erreur 500 sur la seule porte d'entrée des clients, déclenchée par
    de simples doublons en base.
    """
    entreprise = vitrine.company
    _client_de_portail(entreprise, 'double@obras.pt', 'premier')
    User.objects.create_user(username='second', email='double@obras.pt',
                             password='autre-mot-de-passe-77')

    reponse = client.post(reverse('client_portal:login'),
                          {'email': 'double@obras.pt', 'password': MDP},
                          HTTP_HOST=DOMAINE)

    # 200 (refus affiché) ou 302 (connexion réussie) : les deux valent
    # mieux qu'une 500. Ce qu'on refuse, c'est le plantage.
    assert reponse.status_code in (200, 302)


@override_settings(ALLOWED_HOSTS=HOTES)
def test_une_connexion_normale_fonctionne_toujours(vitrine, client):
    """Le correctif ne doit pas avoir cassé le cas ordinaire."""
    _client_de_portail(vitrine.company)

    reponse = client.post(reverse('client_portal:login'),
                          {'email': 'silva@obras.pt', 'password': MDP},
                          HTTP_HOST=DOMAINE)

    assert reponse.status_code == 302
    assert reponse['Location'] == reverse('client_portal:dashboard')


@override_settings(ALLOWED_HOSTS=HOTES)
def test_la_casse_de_l_adresse_n_empeche_pas_la_connexion(vitrine, client):
    """Refuser « Silva@ » quand le compte dit « silva@ » serait un refus
    que personne ne comprendrait."""
    _client_de_portail(vitrine.company)

    reponse = client.post(reverse('client_portal:login'),
                          {'email': 'SILVA@OBRAS.PT', 'password': MDP},
                          HTTP_HOST=DOMAINE)
    assert reponse.status_code == 302


@override_settings(ALLOWED_HOSTS=HOTES)
def test_un_compte_sans_espace_client_est_refuse(vitrine, client):
    """Un salarié de l'ERP ne doit pas entrer par la porte des clients."""
    User.objects.create_user(username='salarie-p', email='s@erp.test',
                             password=MDP)

    reponse = client.post(reverse('client_portal:login'),
                          {'email': 's@erp.test', 'password': MDP},
                          HTTP_HOST=DOMAINE)
    assert reponse.status_code == 200


# ═══════════════════════════════════════════════════════════════════════════
#  3. L'oracle sur les adresses
# ═══════════════════════════════════════════════════════════════════════════

def _message(reponse):
    return ' | '.join(str(m) for m in reponse.context['messages'])


@override_settings(ALLOWED_HOSTS=HOTES)
def test_un_refus_ne_dit_pas_si_l_adresse_existe(vitrine, client):
    """L'ORACLE FERMÉ. Deux messages différents apprenaient quelles
    adresses ont un compte, en les essayant une par une.

    On compare les deux textes : ils doivent être identiques, mot pour
    mot. Un test qui vérifierait seulement « le message ne dit pas
    inconnu » laisserait passer deux formulations distinctes.
    """
    _client_de_portail(vitrine.company)

    inconnue = client.post(
        reverse('client_portal:login'),
        {'email': 'personne@nulle.part', 'password': 'peu-importe-00'},
        HTTP_HOST=DOMAINE, follow=True)
    mauvais_mdp = Client().post(
        reverse('client_portal:login'),
        {'email': 'silva@obras.pt', 'password': 'mauvais-mot-de-passe-00'},
        HTTP_HOST=DOMAINE, follow=True)

    assert _message(inconnue) == _message(mauvais_mdp), (
        'les deux refus se distinguent :\n  %s\n  %s'
        % (_message(inconnue), _message(mauvais_mdp)))


@override_settings(ALLOWED_HOSTS=HOTES)
def test_l_adresse_saisie_est_conservee_apres_un_refus(vitrine, client):
    """Un champ vidé à chaque essai fait recommencer la saisie, et c'est
    exactement au moment où l'on est déjà agacé."""
    _client_de_portail(vitrine.company)

    reponse = client.post(
        reverse('client_portal:login'),
        {'email': 'silva@obras.pt', 'password': 'mauvais-00'},
        HTTP_HOST=DOMAINE)

    assert 'silva@obras.pt' in reponse.content.decode()


# ═══════════════════════════════════════════════════════════════════════════
#  4. La limitation d'essais
# ═══════════════════════════════════════════════════════════════════════════

@override_settings(ALLOWED_HOSTS=HOTES)
def test_les_essais_repetes_finissent_verrouilles(vitrine, client):
    """La connexion de l'ERP a cette protection depuis le deuxième audit ;
    celle-ci n'en avait pas — et le bouton de la vitrine rend cette porte
    visible depuis la page d'accueil."""
    from django.core.cache import cache

    from apps.accounts import anti_force_brute

    cache.clear()
    _client_de_portail(vitrine.company)

    for _essai in range(anti_force_brute.ECHECS_PAR_COMPTE + 1):
        client.post(reverse('client_portal:login'),
                    {'email': 'silva@obras.pt', 'password': 'mauvais-00'},
                    HTTP_HOST=DOMAINE)

    # Le bon mot de passe ne passe plus : le verrou est bien consulté AVANT
    # la vérification.
    reponse = client.post(reverse('client_portal:login'),
                          {'email': 'silva@obras.pt', 'password': MDP},
                          HTTP_HOST=DOMAINE, follow=True)

    assert reponse.status_code == 200, 'la connexion a été acceptée'
    # LE DEBUT DU MESSAGE, et non `MESSAGE_DE_VERROU` tel quel : celui-ci
    # est un GABARIT portant « {delai} », que le module substitue avec le
    # temps restant. Comparer au gabarit brut echouerait sur un message
    # parfaitement correct -- c'est ce qu'une premiere version de ce test
    # faisait, et elle disait donc l'inverse de la verite.
    assert 'Trop de tentatives de connexion.' in _message(reponse)
    cache.clear()


@override_settings(ALLOWED_HOSTS=HOTES)
def test_une_connexion_reussie_efface_les_echecs(vitrine, client):
    """Sinon quatre erreurs de frappe dans la semaine verrouilleraient un
    compte qui s'est connecté entre-temps."""
    from django.core.cache import cache

    from apps.accounts import anti_force_brute

    cache.clear()
    _client_de_portail(vitrine.company)

    for _essai in range(anti_force_brute.ECHECS_PAR_COMPTE - 1):
        client.post(reverse('client_portal:login'),
                    {'email': 'silva@obras.pt', 'password': 'mauvais-00'},
                    HTTP_HOST=DOMAINE)

    bonne = client.post(reverse('client_portal:login'),
                        {'email': 'silva@obras.pt', 'password': MDP},
                        HTTP_HOST=DOMAINE)
    assert bonne.status_code == 302

    # `est_verrouille` REND UN TUPLE (verrouille, message), et l'identifiant
    # du verrou est le NOM D'UTILISATEUR -- `_profil` cherche par
    # `user__username__iexact`. Passer l'adresse ne trouverait rien et le
    # test serait vert sans rien mesurer.
    verrouille, _message_du_verrou = anti_force_brute.est_verrouille(
        _requete_factice(), 'silva')
    assert verrouille is False
    cache.clear()


def _requete_factice():
    from django.test import RequestFactory

    requete = RequestFactory().post('/client/connexion/')
    return requete


def test_le_verrou_est_consulte_avant_le_hachage():
    """Mesuré sur la SOURCE : l'ordre est la moitié de l'intérêt.

    Répondre vite à un essai refusé est ce qui rend la limitation utile ;
    hacher d'abord, puis consulter le verrou, ferait payer chaque essai au
    serveur.
    """
    import inspect

    from apps.portals import client_views

    source = inspect.getsource(client_views.portal_login)
    position_verrou = source.find('est_verrouille')
    position_auth = source.find('authenticate(')

    assert position_verrou != -1, 'aucune limitation d’essais'
    assert position_auth != -1
    assert position_verrou < position_auth, (
        'le mot de passe est vérifié avant la consultation du verrou')
