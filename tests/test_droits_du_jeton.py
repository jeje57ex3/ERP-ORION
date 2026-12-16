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


JETON_ACTIF = {'success': True, 'result': {'id': 'tok', 'status': 'active'}}


def _aiguille(suite):
    """Repond a /user/tokens/verify, et delegue tout le reste a `suite`.

    POURQUOI CE DECOR EXISTE. `droits_du_jeton` commence par verifier que
    le jeton est RECONNU -- le seul point d'acces de Cloudflare qui ne
    demande aucune permission, et donc le seul ou « Authentication error »
    a une cause unique. Un decor qui renvoie la meme reponse a TOUTES les
    URL faisait echouer cette premiere etape, et le diagnostic s'arretait
    la : tous les constats suivants disparaissaient, y compris ceux que le
    test voulait mesurer.

    C'est le meme piege qu'un decor trop uniforme a deja tendu ici : une
    fausse reponse unique ne represente pas une API qui a plusieurs points
    d'acces aux exigences differentes.
    """
    def get(url, *a, **k):
        if '/user/tokens/verify' in str(url):
            return FausseReponse(JETON_ACTIF)
        return suite(url, *a, **k)
    return get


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
    monkeypatch.setattr(requests, 'get', _aiguille(
        lambda *a, **k: FausseReponse({'success': True, 'result': []})))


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
    import requests

    from apps.websites import cloudflare_service
    from apps.websites.cloudflare_service import droits_du_jeton

    monkeypatch.setattr(cloudflare_service, 'get_zones',
                        lambda t, page=1: {'success': True, 'total': 0,
                                           'zones': []})
    # Sans ce decor, `verifier_le_jeton` partirait VRAIMENT sur le reseau :
    # ce fichier promet qu'aucune requete ne sort.
    monkeypatch.setattr(requests, 'get', _aiguille(
        lambda *a, **k: FausseReponse({'success': True, 'result': []})))

    constats = droits_du_jeton(compte)

    # Les constats de RECONNAISSANCE et de FORME precedent celui des zones :
    # on mesure donc le dernier, et surtout qu'aucun constat de DROIT ne
    # suit.
    assert [c['nom'] for c in constats] == [
        'Forme du jeton', 'Jeton reconnu par Cloudflare',
        'Lecture des zones']
    assert constats[-1]['ok'] is False
    assert 'Zone Resources' in constats[-1]['action']


def test_une_lecture_de_zones_refusee_est_nommee(compte, monkeypatch):
    import requests

    from apps.websites import cloudflare_service
    from apps.websites.cloudflare_service import droits_du_jeton

    monkeypatch.setattr(cloudflare_service, 'get_zones',
                        lambda t, page=1: {'success': False, 'zones': [],
                                           'error': 'Invalid API Token'})
    monkeypatch.setattr(requests, 'get', _aiguille(
        lambda *a, **k: FausseReponse({'success': True, 'result': []})))

    constats = droits_du_jeton(compte)

    assert [c['nom'] for c in constats] == [
        'Forme du jeton', 'Jeton reconnu par Cloudflare',
        'Lecture des zones']
    assert 'Invalid API Token' in constats[-1]['detail']


def test_lire_une_zone_n_implique_pas_de_lire_son_dns(compte, monkeypatch):
    """DEUX PERMISSIONS DIFFERENTES, et c'est tout le propos : un jeton peut
    voir une zone sans voir ses enregistrements. Deduire l'une de l'autre
    ferait annoncer un droit qu'on n'a pas constate."""
    import requests

    from apps.websites import cloudflare_service
    from apps.websites.cloudflare_service import droits_du_jeton

    _tout_va_bien(monkeypatch)
    monkeypatch.setattr(requests, 'get', _aiguille(
        lambda *a, **k: FausseReponse(
            {'success': False,
             'errors': [{'message': 'Authentication error'}]})))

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

    monkeypatch.setattr(requests, 'get', _aiguille(tombe))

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


# ═══ 4. TOUTES LES ZONES, ET LE COMPTE QUI SERT ═════════════════════════════
#
# DEUX MANQUES QUI RENDAIENT LE DIAGNOSTIC INAPPLICABLE.
#
# 1. Seule la PREMIERE zone etait sondee. Un jeton porte souvent des droits
#    differents selon la zone : « elysiums.fr » en Edit et « siecle.shop »
#    absente des ressources. Le constat disait alors « Lecture du DNS : OK »
#    sur une zone qui n'est pas celle qui pose probleme. L'ordre de la liste
#    vient de Cloudflare, pas de nous.
#
# 2. Ni le compte ni la zone n'etaient nommes. « Verifiez que la zone est
#    bien incluse dans Zone Resources » ne dit pas LAQUELLE, et Orion peut
#    detenir plusieurs comptes Cloudflare, donc plusieurs jetons : on corrige
#    le mauvais, on reteste, et l'on conclut que le message ment.


def _zones_multiples(monkeypatch, refusees=()):
    """Deux zones, dont une eventuellement refusee en lecture DNS."""
    import requests

    from apps.websites import cloudflare_service

    monkeypatch.setattr(cloudflare_service, 'get_zones',
                        lambda t, page=1: {
                            'success': True, 'total': 2, 'zones': [
                                {'id': 'z-ely', 'name': 'elysiums.fr'},
                                {'id': 'z-scl', 'name': 'siecle.shop'}]})
    monkeypatch.setattr(cloudflare_service, 'fetch_cf_tunnels',
                        lambda a: {'success': True, 'tunnels': []})

    def get(url, **k):
        if any(f'/zones/{i}/' in url for i in refusees):
            return FausseReponse({'success': False, 'errors': [
                {'message': 'Authentication error'}]})
        return FausseReponse({'success': True, 'result': []})

    monkeypatch.setattr(requests, 'get', _aiguille(get))


def test_une_seconde_zone_refusee_ne_passe_pas_inapercue(compte, monkeypatch):
    """LE CAS QUI RENDAIT LE DIAGNOSTIC FAUX : la premiere zone se lit, la
    seconde non. Ne sonder que la premiere donnait un feu vert sur la zone
    qui n'etait pas en cause."""
    from apps.websites.cloudflare_service import droits_du_jeton

    _zones_multiples(monkeypatch, refusees=('z-scl',))

    dns = _nomme(droits_du_jeton(compte), 'Lecture du DNS')

    assert dns['ok'] is False
    assert 'siecle.shop' in dns['detail']
    assert 'elysiums.fr' in dns['detail'], (
        'les zones LUES doivent aussi etre nommees : sans elles on ne sait '
        'pas si le jeton est muet ou seulement partiel')
    assert 'CHAQUE zone' in dns['action']


def test_toutes_les_zones_lues_restent_au_vert(compte, monkeypatch):
    """LA NON-REGRESSION : deux zones lisibles ne doivent accuser personne,
    et le constat doit les nommer toutes les deux."""
    from apps.websites.cloudflare_service import droits_du_jeton

    _zones_multiples(monkeypatch)

    dns = _nomme(droits_du_jeton(compte), 'Lecture du DNS')

    assert dns['ok'] is True
    assert 'elysiums.fr' in dns['detail']
    assert 'siecle.shop' in dns['detail']


def test_le_compte_orion_est_nomme(compte, monkeypatch):
    """PLUSIEURS COMPTES, PLUSIEURS JETONS. Sans le libelle, on corrige le
    jeton d'un autre compte et l'on conclut que le diagnostic ment."""
    from apps.websites.cloudflare_service import droits_du_jeton

    _zones_multiples(monkeypatch)

    zones = _nomme(droits_du_jeton(compte), 'Lecture des zones')

    assert compte.label in zones['detail']


def test_un_refus_d_ecriture_nomme_la_zone_et_le_compte(db, monkeypatch):
    """LE CONSEIL EST INAPPLICABLE SANS EUX : « verifiez que la zone est
    incluse dans Zone Resources » ne dit pas laquelle."""
    import requests

    from apps.core.models import Company
    from apps.websites import tunnel_service
    from apps.websites.models_domains import (CloudflareAccount,
                                              CloudflareTunnel,
                                              TunnelIngressRule)

    entreprise = Company.objects.create(name='E', slug='e-zone-nommee')
    cf = CloudflareAccount.objects.create(
        # UNE VALEUR RECONNAISSABLE, et non « jeton » : ce mot figure
        # legitimement dans le texte d'aide (« votre jeton ▸ Edit »), donc
        # le chercher dans le message ne prouvait rien. Le decor doit
        # rendre le secret IDENTIFIABLE pour qu'on puisse affirmer son
        # absence.
        company=entreprise, label='Compte SIÈCLE',
        api_token='SECRET-QUI-NE-DOIT-JAMAIS-SORTIR-9f3a',
        account_id='acc', is_active=True)
    tunnel = CloudflareTunnel.objects.create(
        company=entreprise, cloudflare_account=cf, name='T',
        tunnel_id='640137d9-fd65-4d2b-bda7-ba1de14c82a8')
    regle = TunnelIngressRule.objects.create(
        tunnel=tunnel, hostname='siecle.shop',
        service='http://localhost:9000')

    def get(url, **k):
        if url.endswith('/zones'):
            return FausseReponse({
                'success': True, 'result': [{'id': 'z-scl',
                                             'name': 'siecle.shop'}],
                'result_info': {'total_pages': 1}})
        return FausseReponse({'success': True, 'result': []})

    monkeypatch.setattr(requests, 'get', _aiguille(get))
    monkeypatch.setattr(requests, 'post', lambda *a, **k: FausseReponse(
        {'success': False,
         'errors': [{'code': 10000, 'message': 'Authentication error'}]}))

    ok, message = tunnel_service.sync_tunnel_dns(regle)

    assert ok is False
    assert 'siecle.shop' in message
    assert 'z-scl' in message, "l'identifiant de zone permet de verifier"
    assert 'Compte SIÈCLE' in message
    assert 'SECRET-QUI-NE-DOIT-JAMAIS-SORTIR' not in message
    assert '9f3a' not in message, (
        'le secret ne doit jamais apparaitre, meme tronque')


# ═══ 5. LA PREUVE PAR L'ECRITURE ════════════════════════════════════════════
#
# `droits_du_jeton` n'exerce que des lectures et l'annonce honnetement. Exact,
# mais cela laisse sans reponse la seule question qui compte quand
# l'exploitant affirme « le jeton possede tout » : qui se trompe, de
# l'interface de Cloudflare ou d'Orion ? Aucune lecture ne peut trancher.
#
# Il n'y a qu'une facon de savoir si l'on peut ecrire : ecrire. On le fait
# donc, sur « _orion-verification-ecriture.<zone> » -- le souligne initial le
# place hors de l'espace des noms servis par le web -- et on le retire
# aussitot. AUCUN enregistrement existant n'est touche.


def _ecriture(monkeypatch, succes_post=True, succes_delete=True,
              refus_sur=()):
    """Deux zones. « refus_sur » nomme celles ou l'ecriture est refusee."""
    import requests

    from apps.websites import cloudflare_service

    monkeypatch.setattr(cloudflare_service, 'get_zones',
                        lambda t, page=1: {
                            'success': True, 'total': 2, 'zones': [
                                {'id': 'z-ely', 'name': 'elysiums.fr'},
                                {'id': 'z-scl', 'name': 'siecle.shop'}]})

    envoyes, supprimes = [], []

    def post(url, json=None, **k):
        envoyes.append((url, json))
        if any(f'/zones/{i}/' in url for i in refus_sur) or not succes_post:
            return FausseReponse({'success': False, 'errors': [
                {'code': 10000, 'message': 'Authentication error'}]})
        return FausseReponse({'success': True, 'result': {'id': 'tmp-1'}})

    def delete(url, **k):
        supprimes.append(url)
        return FausseReponse({'success': bool(succes_delete)})

    monkeypatch.setattr(requests, 'post', post)
    monkeypatch.setattr(requests, 'delete', delete)
    return envoyes, supprimes


def test_l_ecriture_est_prouvee_puis_retiree(compte, monkeypatch):
    """LE CAS NOMINAL, et la garantie tient en deux points : on ecrit, et
    on retire ce qu'on a ecrit."""
    from apps.websites.cloudflare_service import (NOM_DE_VERIFICATION,
                                                  tester_ecriture_dns)

    envoyes, supprimes = _ecriture(monkeypatch)
    constats = tester_ecriture_dns(compte)

    assert all(c['ok'] for c in constats), [c['detail'] for c in constats]
    assert len(envoyes) == 2, 'chaque zone doit etre testee separement'
    assert len(supprimes) == 2, 'tout ce qui est cree doit etre retire'
    for _url, charge in envoyes:
        assert charge['type'] == 'TXT'
        assert charge['name'].startswith(NOM_DE_VERIFICATION + '.')


def test_aucun_enregistrement_existant_n_est_touche(compte, monkeypatch):
    """LA GARANTIE LA PLUS IMPORTANTE. Un test qui modifie un
    enregistrement de production n'est pas un test. On le mesure sur les
    identifiants reellement supprimes : seuls ceux qu'on vient de creer."""
    from apps.websites.cloudflare_service import tester_ecriture_dns

    _envoyes, supprimes = _ecriture(monkeypatch)
    tester_ecriture_dns(compte)

    assert all(url.endswith('/tmp-1') for url in supprimes), supprimes


def test_une_seule_zone_refusee_est_nommee(compte, monkeypatch):
    """LE CAS QUI MOTIVE TOUT : « Edit » sur une zone, rien sur l'autre. Un
    verdict global masquerait justement celle qui refuse."""
    from apps.websites.cloudflare_service import tester_ecriture_dns

    _ecriture(monkeypatch, refus_sur=('z-scl',))
    constats = tester_ecriture_dns(compte)

    par_nom = {c['nom']: c for c in constats}
    assert par_nom['Écriture sur elysiums.fr']['ok'] is True
    refuse = par_nom['Écriture sur siecle.shop']
    assert refuse['ok'] is False
    assert 'refus de DROIT' in refuse['action']
    assert 'siecle.shop' in refuse['action']


def test_une_zone_refusee_n_empeche_pas_de_tester_les_autres(compte,
                                                             monkeypatch):
    """S'arreter au premier refus demanderait autant d'allers-retours qu'il
    y a de zones fautives."""
    from apps.websites.cloudflare_service import tester_ecriture_dns

    envoyes, _ = _ecriture(monkeypatch, refus_sur=('z-ely',))
    constats = tester_ecriture_dns(compte)

    assert [c['nom'] for c in constats] == [
        'Écriture sur elysiums.fr', 'Écriture sur siecle.shop',
        'Lecture et écriture comparées']
    assert len(envoyes) == 2


def test_un_reste_non_supprime_est_avoue(compte, monkeypatch):
    """TAIRE UN RESTE QU'ON A SOI-MEME CREE serait la pire facon de finir un
    test. Le droit est pourtant confirme : on le dit aussi."""
    from apps.websites.cloudflare_service import tester_ecriture_dns

    _ecriture(monkeypatch, succes_delete=False)
    constat = tester_ecriture_dns(compte)[0]

    assert constat['ok'] is False
    assert '_orion-verification-ecriture' in constat['detail']
    assert 'droit' in constat['action'].lower()


def test_sans_zone_visible_on_ne_tente_rien(compte, monkeypatch):
    import requests

    from apps.websites import cloudflare_service
    from apps.websites.cloudflare_service import tester_ecriture_dns

    monkeypatch.setattr(cloudflare_service, 'get_zones',
                        lambda t, page=1: {'success': True, 'zones': []})
    envoyes = []
    monkeypatch.setattr(requests, 'post',
                        lambda *a, **k: envoyes.append(a))

    constats = tester_ecriture_dns(compte)

    assert len(constats) == 1
    assert constats[0]['ok'] is False
    assert envoyes == []


def test_le_bouton_d_ecriture_est_un_POST(client, compte, monkeypatch,
                                          django_user_model):
    """UNE ADRESSE QUI ECRIT NE DOIT PAS ETRE JOIGNABLE EN GET : un prefetch
    de navigateur la declencherait."""
    from django.urls import reverse

    personne = django_user_model.objects.create_user(
        username='patron-ecriture', password='motdepasse-jetable')
    personne.profile.companies.add(compte.company)
    personne.profile.current_company = compte.company
    personne.profile.save()
    client.force_login(personne)

    adresse = reverse('websites:cloudflare_test_ecriture', args=[compte.pk])
    assert client.get(adresse).status_code == 405


def test_le_bouton_d_ecriture_rend_ses_constats(client, compte, monkeypatch,
                                                django_user_model):
    from django.urls import reverse

    _ecriture(monkeypatch, refus_sur=('z-scl',))

    personne = django_user_model.objects.create_user(
        username='patron-ecriture-2', password='motdepasse-jetable')
    personne.profile.companies.add(compte.company)
    personne.profile.current_company = compte.company
    personne.profile.save()
    client.force_login(personne)

    reponse = client.post(
        reverse('websites:cloudflare_test_ecriture', args=[compte.pk]),
        follow=True)

    joints = ' | '.join(m.message for m in reponse.context['messages'])
    assert 'Écriture sur siecle.shop' in joints
    assert 'refus de DROIT' in joints


# ═══ 6. UN SEUL CONSTRUCTEUR D'EN-TETES ═════════════════════════════════════

def test_les_en_tetes_nettoient_le_jeton_partout():
    """TROIS COPIES EXISTAIENT, UNE SEULE NETTOYAIT.

    `cloudflare_service._headers` applique `.strip()` depuis longtemps, avec
    sa raison ecrite : un jeton colle depuis le tableau de bord arrive
    souvent avec une espace ou un retour a la ligne, ce qui rend l'en-tete
    Authorization invalide. `tunnel_service._cf_headers` et
    `CloudflareAccount.get_zones` ne le faisaient pas.

    Le MEME jeton pouvait donc etre accepte par un ecran d'Orion et refuse
    par un autre, sans que rien ne relie les deux -- on conclut alors que le
    jeton « possede tout », puisque le premier ecran le dit.
    """
    from apps.websites.cloudflare_service import _headers
    from apps.websites.tunnel_service import _cf_headers

    sale = '  mon-jeton-avec-espaces \n'
    attendu = 'Bearer mon-jeton-avec-espaces'

    assert _headers(sale)['Authorization'] == attendu
    assert _cf_headers(sale)['Authorization'] == attendu, (
        'tunnel_service doit nettoyer comme cloudflare_service')


def test_le_modele_nettoie_aussi_son_jeton(db, monkeypatch):
    """LA TROISIEME COPIE, dans le modele lui-meme."""
    import requests

    from apps.core.models import Company
    from apps.websites.models_domains import CloudflareAccount

    entreprise = Company.objects.create(name='E', slug='e-entetes')
    compte = CloudflareAccount.objects.create(
        company=entreprise, label='C', api_token=' jeton-sale \n',
        is_active=True)

    vus = {}
    monkeypatch.setattr(requests, 'get',
                        lambda url, headers=None, **k: vus.update(headers or {})
                        or FausseReponse({'success': True, 'result': []}))

    compte.get_zones()

    assert vus.get('Authorization') == 'Bearer jeton-sale'


def test_le_nom_de_verification_est_hors_de_l_espace_servi():
    """LE SOULIGNE INITIAL N'EST PAS UN ORNEMENT.

    Un nom comme « orion-verification-ecriture.siecle.shop » serait un
    sous-domaine ordinaire : joignable, indexable, et visible de quiconque
    enumere la zone. Prefixe d'un souligne, il entre dans l'espace reserve
    aux enregistrements de service (RFC 8552) : aucun navigateur ne le
    resout, aucun certificat ne le couvre.
    """
    from apps.websites.cloudflare_service import NOM_DE_VERIFICATION

    assert NOM_DE_VERIFICATION.startswith('_'), (
        'le nom de test doit vivre dans l’espace souligne, pas dans '
        'l’espace des noms servis')
    assert 'orion' in NOM_DE_VERIFICATION, (
        'un reste doit se reconnaitre comme venant d’Orion')


def test_l_ecriture_part_avec_un_jeton_nettoye(compte, monkeypatch):
    """LE DEFAUT QUI A MOTIVE LA RELECTURE, mesure sur CE chemin-ci.

    Verifier que `_headers` nettoie ne prouve rien si cette fonction-ci
    reconstruit ses en-tetes de son cote -- c'est exactement ce que
    faisaient les deux autres copies.
    """
    from apps.websites.cloudflare_service import tester_ecriture_dns

    compte.api_token = f' {compte.api_token} \n'
    compte.save()

    envoyes, _ = _ecriture(monkeypatch)
    import requests
    vus = {}
    vrai_post = requests.post
    monkeypatch.setattr(
        requests, 'post',
        lambda url, json=None, headers=None, **k: (
            vus.update(headers or {}),
            vrai_post(url, json=json, headers=headers, **k))[1])

    tester_ecriture_dns(compte)

    assert vus['Authorization'] == 'Bearer jeton-de-test', (
        'les espaces et le retour a la ligne du jeton colle doivent avoir '
        'ete retires AVANT de partir dans l’en-tete Authorization')
    assert '\n' not in vus['Authorization']


# ═══ 7. LA FORME DU JETON, AVANT SES DROITS ═════════════════════════════════
#
# « Authentication error » est le message de Cloudflare pour DEUX causes sans
# rapport : un jeton mal forme, et un jeton sans la permission demandee. Tant
# que l'ecran ne les distingue pas, on regle des permissions deja correctes
# -- ce qui s'est produit : l'exploitant a mis « Read » et « Edit », et
# l'ecriture a continue d'etre refusee.

def test_un_jeton_borde_d_espaces_est_denonce(compte, monkeypatch):
    """LE DEFAUT INVISIBLE. Le champ est de type mot de passe : le caractere
    de trop ne se voit nulle part a l'ecran."""
    from apps.websites.cloudflare_service import droits_du_jeton

    _tout_va_bien(monkeypatch)
    # On contourne `save()`, qui nettoie desormais : on reproduit l'etat
    # d'un enregistrement fait AVANT ce correctif.
    compte.api_token = ' jeton-de-test\n'

    forme = _nomme(droits_du_jeton(compte), 'Forme du jeton')

    assert forme['ok'] is False
    assert 'espaces' in forme['detail'] or 'retour' in forme['detail']


def test_le_jeton_n_apparait_jamais_dans_le_constat_de_forme(compte,
                                                             monkeypatch):
    """LA REGLE QUI NE SOUFFRE AUCUNE EXCEPTION : diagnostiquer un secret ne
    doit jamais l'afficher. On nomme le DEFAUT, pas la valeur."""
    from apps.websites.cloudflare_service import droits_du_jeton

    _tout_va_bien(monkeypatch)
    secret = 'SECRET-QUI-NE-DOIT-JAMAIS-SORTIR-9f3a'
    compte.api_token = f' {secret} '

    joints = ' '.join(f"{c['detail']} {c['action']}"
                      for c in droits_du_jeton(compte))

    assert secret not in joints
    assert secret[:12] not in joints


def test_un_caractere_impossible_est_nomme(compte, monkeypatch):
    """UN JETON RECOPIE A LA MAIN, ou passe par un traitement de texte, peut
    emporter une apostrophe typographique ou un espace insecable. Cloudflare
    repond « Authentication error », sans dire quoi."""
    from apps.websites.cloudflare_service import droits_du_jeton

    _tout_va_bien(monkeypatch)
    compte.api_token = 'jeton de’test'

    forme = _nomme(droits_du_jeton(compte), 'Forme du jeton')

    assert forme['ok'] is False
    assert ' ' in forme['detail']
    assert '’' in forme['detail']


def test_un_jeton_de_la_bonne_longueur_ne_reclame_rien(compte, monkeypatch):
    from apps.websites.cloudflare_service import droits_du_jeton

    _tout_va_bien(monkeypatch)
    compte.api_token = 'a' * 40

    forme = _nomme(droits_du_jeton(compte), 'Forme du jeton')

    assert forme['ok'] is True
    assert forme['action'] == '', (
        'un jeton conforme ne doit pas porter de reserve inutile')


def test_une_longueur_inattendue_est_signalee_sans_bloquer(compte,
                                                           monkeypatch):
    """LA TRONCATURE AU COLLAGE a deja ete constatee sur ce champ (le
    maxlength de 200 coupait silencieusement). On le signale, mais sans
    declarer le jeton fautif : Cloudflare pourrait changer de format."""
    from apps.websites.cloudflare_service import droits_du_jeton

    _tout_va_bien(monkeypatch)
    compte.api_token = 'a' * 37

    forme = _nomme(droits_du_jeton(compte), 'Forme du jeton')

    assert forme['ok'] is True, 'une longueur inhabituelle n’est pas un refus'
    assert '40' in forme['action']


def test_un_compte_sans_jeton_le_dit(compte, monkeypatch):
    from apps.websites.cloudflare_service import droits_du_jeton

    _tout_va_bien(monkeypatch)
    compte.api_token = ''

    forme = _nomme(droits_du_jeton(compte), 'Forme du jeton')

    assert forme['ok'] is False
    assert 'Aucun jeton' in forme['detail']


def test_l_enregistrement_nettoie_le_jeton(db):
    """LA SOURCE, et non plus seulement l'usage.

    Trois constructeurs d'en-tetes appliquaient `.strip()` -- enfin, un
    seul le faisait. Nettoyer a l'enregistrement est la seule place qui ne
    peut pas diverger : ce qui est en base est propre quel que soit le
    chemin qui le relira.
    """
    from apps.core.models import Company
    from apps.websites.models_domains import CloudflareAccount

    entreprise = Company.objects.create(name='E', slug='e-nettoyage')
    compte = CloudflareAccount.objects.create(
        company=entreprise, label='C', api_token='  mon-jeton \n',
        account_id=' compte-abc \t', is_active=True)

    relu = CloudflareAccount.objects.get(pk=compte.pk)

    assert relu.api_token == 'mon-jeton'
    assert relu.account_id == 'compte-abc', (
        'l’identifiant de compte entre dans une URL : une espace y serait '
        'encodee en %20 et designerait un compte inexistant')


def test_le_tiret_et_le_souligne_sont_admis(compte, monkeypatch):
    """LES JETONS DE CLOUDFLARE EN CONTIENNENT. Un controle d'alphabet trop
    strict denoncerait des jetons parfaitement valides -- et l'ecran
    enverrait alors chercher une faute inexistante, ce qui est pire qu'un
    ecran muet."""
    from apps.websites.cloudflare_service import droits_du_jeton

    _tout_va_bien(monkeypatch)
    compte.api_token = 'v1_A-bC_dEf-23' + 'x' * 26

    forme = _nomme(droits_du_jeton(compte), 'Forme du jeton')

    assert forme['ok'] is True, forme['detail']


# ═══ 8. L'ÉCART ENTRE CE QU'IL LIT ET CE QU'IL ÉCRIT ════════════════════════
#
# Les constats par zone sont exacts mais ne se lisent pas : il faut les
# comparer de l'oeil pour voir que le jeton LIT plus de zones qu'il n'en
# ECRIT. Or c'est cet ecart qui designe la cause -- un jeton a DEUX groupes
# de permissions, « Read » sur toutes les zones et « DNS Edit » sur une
# seule. L'interface de Cloudflare ne le montre pas d'un coup d'oeil, et
# l'exploitant qui a coche « Edit » quelque part croit legitimement avoir
# tout donne.

def test_l_ecart_entre_lecture_et_ecriture_est_nomme(compte, monkeypatch):
    from apps.websites.cloudflare_service import tester_ecriture_dns

    _ecriture(monkeypatch, refus_sur=('z-scl',))
    synthese = _nomme(tester_ecriture_dns(compte),
                      'Lecture et écriture comparées')

    assert synthese['ok'] is False
    assert 'siecle.shop' in synthese['detail']
    assert 'elysiums.fr' in synthese['detail']
    assert 'Zone Resources' in synthese['action']


def test_aucune_zone_ecrivable_designe_la_permission_elle_meme(compte,
                                                               monkeypatch):
    """DEUX CAUSES QUI DEMANDENT DEUX GESTES DIFFERENTS. Si une seule zone
    refuse, c'est la liste « Zone Resources » du groupe « Edit » qui est
    incomplete. Si TOUTES refusent, c'est la permission qui dit « Read ».
    Confondre les deux envoie chercher au mauvais endroit."""
    from apps.websites.cloudflare_service import tester_ecriture_dns

    _ecriture(monkeypatch, refus_sur=('z-ely', 'z-scl'))
    synthese = _nomme(tester_ecriture_dns(compte),
                      'Lecture et écriture comparées')

    assert 'AUCUNE' in synthese['detail']
    assert 'Read' in synthese['action'] and 'Edit' in synthese['action']
    # Le texte NOMME la fausse piste pour l'ecarter, ce qui est utile au
    # lecteur. Ce qu'il ne doit pas faire, c'est y envoyer : on mesure donc
    # la negation, et non l'absence du terme.
    assert "pas une liste « Zone Resources » incomplète" in synthese['action']


def test_tout_ecrivable_ne_produit_aucune_synthese(compte, monkeypatch):
    """LE SILENCE ATTENDU : rien a comparer, rien a dire."""
    from apps.websites.cloudflare_service import tester_ecriture_dns

    _ecriture(monkeypatch)
    noms = [c['nom'] for c in tester_ecriture_dns(compte)]

    assert 'Lecture et écriture comparées' not in noms


def test_une_zone_en_attente_est_signalee(compte, monkeypatch):
    """CE QUE LA REPONSE DISAIT DEJA. Le statut de la zone arrive dans la
    MEME reponse que sa liste : on l'avait, on ne le disait pas. Une zone
    dont les serveurs de noms ne sont pas bascules n'est pas pleinement
    pilotable, et le refus serait impute aux permissions."""
    import requests

    from apps.websites import cloudflare_service
    from apps.websites.cloudflare_service import tester_ecriture_dns

    monkeypatch.setattr(cloudflare_service, 'get_zones',
                        lambda t, page=1: {'success': True, 'zones': [
                            {'id': 'z-scl', 'name': 'siecle.shop',
                             'status': 'pending',
                             'account': {'name': 'Un autre compte'}}]})
    monkeypatch.setattr(requests, 'post', lambda *a, **k: FausseReponse(
        {'success': False, 'errors': [{'code': 10000,
                                       'message': 'Authentication error'}]}))

    constat = tester_ecriture_dns(compte)[0]

    assert 'pending' in constat['action']
    assert 'Un autre compte' in constat['action']


def test_une_zone_active_n_ajoute_pas_de_bruit(compte, monkeypatch):
    from apps.websites.cloudflare_service import _contexte_de_la_zone

    assert _contexte_de_la_zone('active', '') == ''


# ═══ 9. CE QU'UN JETON PEUT DIRE DE LUI-MÊME ════════════════════════════════

def test_un_refus_de_lire_ses_permissions_est_explique(compte, monkeypatch):
    """L'ANCIENNE VERSION RENVOYAIT UNE LISTE VIDE dans DEUX situations
    opposees : aucune permission, et refus de repondre. Un `except: pass`
    les rendait indistinguables -- et la fonction n'etait appelee par
    personne, ce qui a longtemps cache le defaut."""
    import requests

    from apps.websites.cloudflare_service import lire_les_permissions

    monkeypatch.setattr(requests, 'get', lambda *a, **k: FausseReponse(
        {'success': False, 'errors': [{'code': 9109,
                                       'message': 'Unauthorized'}]}))

    lecture = lire_les_permissions('jeton-de-test')

    assert lecture['lisible'] is False
    assert 'Unauthorized' in lecture['raison']
    assert 'API Tokens' in lecture['raison']


def test_un_jeton_revoque_est_distingue_d_un_jeton_sans_droits(compte,
                                                               monkeypatch):
    """/user/tokens/verify NE DEMANDE AUCUNE PERMISSION. Un refus la ne
    peut donc pas venir des droits : c'est le seul endroit ou « Authen-
    tication error » a une cause unique."""
    import requests

    from apps.websites.cloudflare_service import verifier_le_jeton

    monkeypatch.setattr(requests, 'get', lambda *a, **k: FausseReponse(
        {'success': False, 'errors': [{'code': 1000,
                                       'message': 'Invalid API Token'}]}))

    verdict = verifier_le_jeton('jeton-de-test')

    assert verdict['valide'] is False
    assert 'AUCUNE permission' in verdict['detail']
    assert 'révoqué' in verdict['detail'] or 'expiré' in verdict['detail']


def test_un_jeton_actif_est_reconnu(monkeypatch):
    import requests

    from apps.websites.cloudflare_service import verifier_le_jeton

    monkeypatch.setattr(requests, 'get', lambda *a, **k: FausseReponse(
        {'success': True, 'result': {'id': 'abc', 'status': 'active'}}))

    assert verifier_le_jeton('jeton-de-test')['valide'] is True


def test_un_jeton_suspendu_n_est_pas_tenu_pour_actif(monkeypatch):
    """SUCCESS N'EST PAS ACTIVE. Cloudflare repond « success » en declarant
    un jeton « disabled » ou « expired » : se fier au drapeau de succes
    ferait annoncer valide un jeton qui ne l'est plus."""
    import requests

    from apps.websites.cloudflare_service import verifier_le_jeton

    for statut in ('disabled', 'expired'):
        monkeypatch.setattr(requests, 'get', lambda *a, **k: FausseReponse(
            {'success': True, 'result': {'status': statut}}))
        verdict = verifier_le_jeton('jeton-de-test')
        assert verdict['valide'] is False, statut
        assert statut in verdict['detail']


def test_get_token_permissions_ne_ment_plus_par_omission(monkeypatch):
    """La fonction historique est conservee -- elle est publique -- mais
    elle delegue desormais, au lieu d'avaler l'echec."""
    import requests

    from apps.websites.cloudflare_service import get_token_permissions

    monkeypatch.setattr(requests, 'get', lambda *a, **k: FausseReponse(
        {'success': False, 'errors': [{'message': 'Unauthorized'}]}))

    assert get_token_permissions('jeton-de-test') == []


def test_un_jeton_non_reconnu_arrete_le_diagnostic(compte, monkeypatch):
    """CONTINUER SERAIT NUISIBLE. Si le jeton n'est pas reconnu, tous les
    constats suivants seront rouges pour la meme raison, et l'ecran
    donnerait quatre pistes de permissions alors qu'aucune n'est en cause.
    """
    import requests

    from apps.websites import cloudflare_service
    from apps.websites.cloudflare_service import droits_du_jeton

    appels = []
    monkeypatch.setattr(cloudflare_service, 'get_zones',
                        lambda t, page=1: appels.append('zones') or {
                            'success': True, 'zones': []})
    monkeypatch.setattr(requests, 'get', lambda *a, **k: FausseReponse(
        {'success': False, 'errors': [{'message': 'Invalid API Token'}]}))

    constats = droits_du_jeton(compte)

    assert [c['nom'] for c in constats] == ['Forme du jeton',
                                            'Jeton reconnu par Cloudflare']
    assert appels == [], 'inutile d’interroger les zones d’un jeton refusé'
    assert 'aucun réglage de permission' in constats[-1]['action']


def test_un_jeton_reconnu_nomme_son_identifiant(compte, monkeypatch):
    """LA QUESTION QUI RESTAIT SANS REPONSE : « ai-je modifie LE jeton
    qu'Orion utilise ? » Un compte peut en porter plusieurs, aux noms
    voisins. Regler les permissions d'un homonyme ne change rien, et rien a
    l'ecran ne permettait de s'en apercevoir -- alors que l'identifiant
    etait deja dans la reponse lue, simplement non affiche."""
    from apps.websites.cloudflare_service import droits_du_jeton

    _tout_va_bien(monkeypatch)

    reconnu = _nomme(droits_du_jeton(compte), 'Jeton reconnu par Cloudflare')

    assert reconnu['ok'] is True
    assert 'tok' in reconnu['detail'], "l'identifiant doit etre lisible"
    assert 'tok' in reconnu['action']
    assert compte.label in reconnu['action'], (
        'la fiche Orion concernee doit etre nommee, sinon la comparaison '
        'porte sur un jeton qu’on ne sait pas rattacher')


def test_l_identifiant_n_est_pas_la_valeur_du_jeton(compte, monkeypatch):
    """L'IDENTIFIANT EST PUBLIC, LE JETON NE L'EST PAS. Les confondre
    afficherait le secret en croyant afficher une reference."""
    import requests

    from apps.websites.cloudflare_service import droits_du_jeton

    _tout_va_bien(monkeypatch)
    secret = 'SECRET-QUI-NE-DOIT-JAMAIS-SORTIR-9f3a'
    compte.api_token = secret
    monkeypatch.setattr(requests, 'get', _aiguille(
        lambda *a, **k: FausseReponse({'success': True, 'result': []})))

    joints = ' '.join(f"{c['detail']} {c['action']}"
                      for c in droits_du_jeton(compte))

    assert secret not in joints
    assert 'tok' in joints, "l'identifiant public, lui, doit apparaitre"


def test_un_jeton_sans_identifiant_ne_reclame_rien(compte, monkeypatch):
    """CLOUDFLARE PEUT REPONDRE SANS IDENTIFIANT. Inventer une consigne de
    comparaison sans rien a comparer enverrait chercher dans le vide."""
    import requests

    from apps.websites.cloudflare_service import droits_du_jeton

    _tout_va_bien(monkeypatch)
    monkeypatch.setattr(requests, 'get', lambda url, *a, **k: FausseReponse(
        {'success': True, 'result': {'status': 'active'}}
        if '/user/tokens/verify' in str(url)
        else {'success': True, 'result': []}))

    reconnu = _nomme(droits_du_jeton(compte), 'Jeton reconnu par Cloudflare')

    assert reconnu['ok'] is True
    assert reconnu['action'] == ''


# ═══ 10. QUELLE FICHE EST RÉELLEMENT UTILISÉE ═══════════════════════════════
#
# La propagation DNS prend « le premier compte actif de l'entreprise ». Le
# bouton de test, lui, porte sur la fiche qu'on vient d'ouvrir. On peut donc
# regler les permissions du jeton d'une fiche et propager avec celui d'une
# autre -- et aucun ecran ne le disait.

def _seconde_fiche(compte, active=True, label='Secondaire'):
    from apps.websites.models_domains import CloudflareAccount

    return CloudflareAccount.objects.create(
        company=compte.company, label=label, api_token='autre-jeton',
        account_id='compte-xyz', is_active=active)


def test_une_fiche_unique_ne_produit_aucun_constat(compte, monkeypatch):
    """LE SILENCE ATTENDU : rien a confondre, rien a dire."""
    from apps.websites.cloudflare_service import droits_du_jeton

    _tout_va_bien(monkeypatch)
    noms = [c['nom'] for c in droits_du_jeton(compte)]

    assert 'Fiche Cloudflare utilisée' not in noms


def test_tester_une_fiche_inactive_est_signale(compte, monkeypatch):
    """LE CAS QUI FAIT PERDRE DES HEURES : les droits constates ne sont pas
    ceux qui serviront."""
    from apps.websites.cloudflare_service import droits_du_jeton

    compte.is_active = False
    compte.save()
    _seconde_fiche(compte, active=True, label='Celle qui sert')
    _tout_va_bien(monkeypatch)

    fiche = _nomme(droits_du_jeton(compte), 'Fiche Cloudflare utilisée')

    assert fiche['ok'] is False
    assert 'Celle qui sert' in fiche['action']
    assert compte.label in fiche['action']


def test_tester_la_fiche_active_est_confirme(compte, monkeypatch):
    from apps.websites.cloudflare_service import droits_du_jeton

    _seconde_fiche(compte, active=False)
    _tout_va_bien(monkeypatch)

    fiche = _nomme(droits_du_jeton(compte), 'Fiche Cloudflare utilisée')

    assert fiche['ok'] is True
    assert fiche['action'] == ''
    assert '2 fiches' in fiche['detail']
