# -*- coding: utf-8 -*-
"""« Connexion Cloudflare OK » ne voulait rien dire sur les ecritures.

LE SILENCE RASSURANT, ET CE QU'IL A COUTE

`test_token` ne verifie qu'une chose : que le jeton est reconnu et qu'il
peut lire un compte. Il repond donc « reussi » a un jeton qui n'a AUCUN
droit d'ecriture. L'ecran affichait « Connexion Cloudflare OK -- N zone(s)
accessible(s) » pendant que la propagation DNS et la publication d'ingress
echouaient toutes les deux, chacune avec son propre message d'authen-
tification. On cherchait la panne ailleurs, puisque la connexion etait
« bonne ».

CE QUI EST MESURE ICI, ET CE QUI NE PEUT PAS L'ETRE

Seules des LECTURES sont exercees. Un echec de lecture est un verdict
CERTAIN : qui ne peut pas lire ne pourra pas ecrire. Un succes ne promet
rien -- « Read » et « Edit » sont deux permissions distinctes.

Aucune ECRITURE n'est testee, et c'est delibere : il faudrait ecrire dans
le DNS de production ou dans la configuration du tunnel. Un bouton
« tester » n'a pas a modifier la production. On le DIT, plutot que de
laisser croire.

Aucune requete ne part vers Cloudflare dans ces tests.
"""
import pytest

pytestmark = pytest.mark.django_db


@pytest.fixture
def compte(db):
    from apps.core.models import Company
    from apps.websites.models_domains import CloudflareAccount

    entreprise = Company.objects.create(name='SIECLE', slug='siecle-jeton')
    return CloudflareAccount.objects.create(
        company=entreprise, label='Compte', api_token='jeton-de-test',
        account_id='compte-abc', is_active=True)


class FausseReponse:
    def __init__(self, charge):
        self._charge = charge
        self.status_code = 200

    def json(self):
        return self._charge


def _nomme(constats, nom):
    return next(c for c in constats if c['nom'] == nom)


def _tout_va_bien(monkeypatch):
    """Zones lues, DNS lu, tunnels lus : le decor nominal."""
    import requests

    from apps.websites import cloudflare_service

    monkeypatch.setattr(cloudflare_service, 'get_zones',
                        lambda t, page=1: {
                            'success': True, 'total': 1,
                            'zones': [{'id': 'z1', 'name': 'siecle.shop'}]})
    monkeypatch.setattr(cloudflare_service, 'fetch_cf_tunnels',
                        lambda a: {'success': True, 'tunnels': [{'id': 't1'}]})
    monkeypatch.setattr(requests, 'get',
                        lambda *a, **k: FausseReponse(
                            {'success': True, 'result': []}))


# ═══ 1. LE CONSTAT QU'ON NE PEUT PAS FAIRE ══════════════════════════════════

def test_les_droits_d_ecriture_sont_annonces_comme_non_verifies(compte,
                                                                monkeypatch):
    """LE CONSTAT LE PLUS IMPORTANT DE TOUS. Sans lui, trois lignes vertes
    laisseraient croire que tout fonctionnera -- exactement l'erreur que ce
    module corrige."""
    from apps.websites.cloudflare_service import droits_du_jeton

    _tout_va_bien(monkeypatch)
    constats = droits_du_jeton(compte)

    ecriture = _nomme(constats, 'Droits d’écriture')
    assert ecriture['ok'] is False
    assert 'NON VÉRIFIÉS' in ecriture['detail']
    assert 'Zone > DNS > Edit' in ecriture['action']
    assert 'Cloudflare Tunnel > Edit' in ecriture['action']


def test_aucune_ecriture_n_est_emise(compte, monkeypatch):
    """UN BOUTON « TESTER » NE MODIFIE PAS LA PRODUCTION. La garantie se
    mesure sur les verbes HTTP reellement employes, et non sur l'intention
    ecrite dans la docstring."""
    import requests

    from apps.websites.cloudflare_service import droits_du_jeton

    interdits = []
    for verbe in ('post', 'put', 'patch', 'delete'):
        monkeypatch.setattr(requests, verbe,
                            lambda *a, _v=verbe, **k: interdits.append(_v))

    _tout_va_bien(monkeypatch)
    droits_du_jeton(compte)

    assert interdits == [], f'ecritures emises : {interdits}'


# ═══ 2. UN ECHEC DE LECTURE EST UN VERDICT CERTAIN ══════════════════════════

def test_un_jeton_sans_aucune_zone_est_arrete_net(compte, monkeypatch):
    """UN JETON VALIDE QUI NE VOIT AUCUNE ZONE ne pourra jamais ecrire un
    enregistrement, quelle que soit sa permission : c'est « Zone Resources »
    qui est vide. Continuer le diagnostic donnerait des constats sur une
    zone qui n'existe pas."""
    from apps.websites import cloudflare_service
    from apps.websites.cloudflare_service import droits_du_jeton

    monkeypatch.setattr(cloudflare_service, 'get_zones',
                        lambda t, page=1: {'success': True, 'total': 0,
                                           'zones': []})

    constats = droits_du_jeton(compte)

    assert len(constats) == 1
    assert constats[0]['ok'] is False
    assert 'Zone Resources' in constats[0]['action']


def test_une_lecture_de_zones_refusee_est_nommee(compte, monkeypatch):
    from apps.websites import cloudflare_service
    from apps.websites.cloudflare_service import droits_du_jeton

    monkeypatch.setattr(cloudflare_service, 'get_zones',
                        lambda t, page=1: {'success': False, 'zones': [],
                                           'error': 'Invalid API Token'})

    constats = droits_du_jeton(compte)

    assert len(constats) == 1
    assert 'Invalid API Token' in constats[0]['detail']


def test_lire_une_zone_n_implique_pas_de_lire_son_dns(compte, monkeypatch):
    """DEUX PERMISSIONS DIFFERENTES, et c'est tout le propos : un jeton peut
    voir une zone sans voir ses enregistrements. Deduire l'une de l'autre
    ferait annoncer un droit qu'on n'a pas constate."""
    import requests

    from apps.websites import cloudflare_service
    from apps.websites.cloudflare_service import droits_du_jeton

    _tout_va_bien(monkeypatch)
    monkeypatch.setattr(requests, 'get', lambda *a, **k: FausseReponse(
        {'success': False, 'errors': [{'message': 'Authentication error'}]}))

    constats = droits_du_jeton(compte)

    assert _nomme(constats, 'Lecture des zones')['ok'] is True
    dns = _nomme(constats, 'Lecture du DNS')
    assert dns['ok'] is False
    assert 'Authentication error' in dns['detail']
    assert 'Zone > DNS > Read' in dns['action']


def test_les_tunnels_sont_une_permission_de_compte(compte, monkeypatch):
    """UN JETON TAILLE POUR LE DNS ECHOUE ICI sans que rien ne le relie au
    DNS : la permission porte sur le COMPTE, pas sur la zone."""
    from apps.websites import cloudflare_service
    from apps.websites.cloudflare_service import droits_du_jeton

    _tout_va_bien(monkeypatch)
    monkeypatch.setattr(cloudflare_service, 'fetch_cf_tunnels',
                        lambda a: {'success': False, 'tunnels': [],
                                   'error': 'Not authorized'})

    tunnels = _nomme(droits_du_jeton(compte), 'Lecture des tunnels')

    assert tunnels['ok'] is False
    assert 'Account > Cloudflare Tunnel' in tunnels['action']


def test_le_cas_nominal_laisse_les_lectures_au_vert(compte, monkeypatch):
    """LA NON-REGRESSION : un jeton complet ne doit pas etre accuse. Seul le
    constat des ecritures reste orange, et il le restera toujours."""
    from apps.websites.cloudflare_service import droits_du_jeton

    _tout_va_bien(monkeypatch)
    constats = droits_du_jeton(compte)

    for nom in ('Lecture des zones', 'Lecture du DNS', 'Lecture des tunnels'):
        assert _nomme(constats, nom)['ok'] is True, nom
    assert 'siecle.shop' in _nomme(constats, 'Lecture des zones')['detail']


def test_un_reseau_coupe_ne_fait_pas_tomber_l_ecran(compte, monkeypatch):
    """UN DIAGNOSTIC EST LU QUAND TOUT VA MAL : lever ici remplacerait un
    constat par une page 500."""
    import requests

    from apps.websites.cloudflare_service import droits_du_jeton

    _tout_va_bien(monkeypatch)

    def tombe(*a, **k):
        raise requests.ConnectionError('coupe')

    monkeypatch.setattr(requests, 'get', tombe)

    dns = _nomme(droits_du_jeton(compte), 'Lecture du DNS')
    assert dns['ok'] is False
    assert 'coupe' in dns['detail']


# ═══ 3. LE CONSTAT DOIT ARRIVER A L'ECRAN ═══════════════════════════════════

def test_le_bouton_tester_montre_les_constats(client, compte, monkeypatch,
                                              django_user_model):
    """UN DIAGNOSTIC QUE LA VUE CALCULE ET QUE PERSONNE NE VOIT NE SERT A
    RIEN. C'est deja arrive dans ce module, dans l'autre sens."""
    from django.urls import reverse

    from apps.websites import views_cloudflare

    _tout_va_bien(monkeypatch)
    # On remplace la fonction TELLE QUE LA VUE LA VOIT : elle l'a importee
    # dans son propre module, donc patcher cloudflare_service n'aurait
    # aucun effet sur l'appel reel.
    monkeypatch.setattr(views_cloudflare, 'refresh_account',
                        lambda a: {'success': True, 'zones_count': 1,
                                   'account_name': 'SIECLE', 'zones': []})

    personne = django_user_model.objects.create_user(
        username='patron-jeton', password='motdepasse-jetable')
    personne.profile.companies.add(compte.company)
    personne.profile.current_company = compte.company
    personne.profile.save()
    client.force_login(personne)

    reponse = client.post(
        reverse('websites:cloudflare_test', args=[compte.pk]),
        follow=True)

    bandeaux = [m.message for m in reponse.context['messages']]
    joints = ' | '.join(bandeaux)
    assert 'Connexion Cloudflare OK' in joints
    assert 'NON VÉRIFIÉS' in joints, (
        'le constat des ecritures doit arriver a l ecran : ' + joints)
