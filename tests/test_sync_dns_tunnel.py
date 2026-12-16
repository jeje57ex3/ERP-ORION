"""« Le sync DNS se déclenche mais ne marche pas pour les tunnels Cloudflare. »

TROIS DÉFAUTS, ET LE PREMIER EXPLIQUE LE SYMPTÔME

1. LA ZONE ÉTAIT DEVINÉE EN DÉCOUPANT LE NOM. « les deux derniers
   segments » donne « exemple.fr » pour « orion.exemple.fr » — juste — mais
   « co.uk » pour « boutique.exemple.co.uk », qui n'existe pas. On demande
   désormais ses zones à Cloudflare et on retient la plus longue qui
   termine le nom d'hôte.

2. TOUTE EXCEPTION ÉTAIT AVALÉE. `_get_zone_id` enveloppait son appel dans
   un « except Exception: pass » et rendait None. Un jeton invalide, un
   réseau coupé ou un délai dépassé se lisaient donc tous « Zone Cloudflare
   introuvable » — et l'on cherchait un domaine mal orthographié pendant
   que le vrai coupable était le jeton.

3. SEULS LES CNAME ÉTAIENT CHERCHÉS. Quand un enregistrement A existait
   déjà pour ce nom — le cas courant d'un domaine qui pointait vers un
   serveur avant de passer au tunnel — aucun n'était trouvé, un CNAME était
   créé, et Cloudflare refusait : un nom ne peut pas porter les deux.

Les réponses de Cloudflare sont SIMULÉES ici. On ne teste pas Cloudflare :
on teste que chaque réponse possible produit un message exploitable plutôt
qu'un verdict trompeur.
"""
import pytest
import requests

from apps.websites import tunnel_service

# « requests » est importe DANS les fonctions de tunnel_service, pas au
# niveau du module : il n'y a donc pas d'attribut « requests »
# a remplacer. On agit sur le module lui-meme, que l'import local retrouve
# dans sys.modules — on patche ainsi le code reel, sans l'avoir modifie
# pour les besoins du test.


class FausseReponse:
    def __init__(self, charge, status_code=200):
        self._charge = charge
        self.status_code = status_code

    def json(self):
        if self._charge is _ILLISIBLE:
            raise ValueError('pas du JSON')
        return self._charge


_ILLISIBLE = object()


def _zones(*noms):
    return {'success': True,
            'result': [{'id': f'id-{n}', 'name': n} for n in noms],
            'result_info': {'total_pages': 1}}


# ── 1. Trouver la bonne zone ─────────────────────────────────────────────────

def test_une_zone_a_suffixe_double_est_trouvee(monkeypatch):
    """LE CAS QUE LE DÉCOUPAGE RATAIT : « .co.uk » compte deux segments."""
    monkeypatch.setattr(requests, 'get',
                        lambda *a, **k: FausseReponse(_zones('exemple.co.uk')))

    zone, erreur = tunnel_service._trouver_la_zone('jeton',
                                                   'boutique.exemple.co.uk')

    assert erreur == ''
    assert zone['name'] == 'exemple.co.uk'


def test_la_zone_la_plus_longue_l_emporte(monkeypatch):
    """Si le compte heberge « exemple.fr » ET « client.exemple.fr », c'est la
    seconde qui gouverne « www.client.exemple.fr »."""
    monkeypatch.setattr(
        requests, 'get',
        lambda *a, **k: FausseReponse(_zones('exemple.fr', 'client.exemple.fr')))

    zone, _ = tunnel_service._trouver_la_zone('jeton', 'www.client.exemple.fr')

    assert zone['name'] == 'client.exemple.fr'


def test_le_nom_de_zone_lui_meme_est_accepte(monkeypatch):
    monkeypatch.setattr(requests, 'get',
                        lambda *a, **k: FausseReponse(_zones('exemple.fr')))

    zone, _ = tunnel_service._trouver_la_zone('jeton', 'exemple.fr')

    assert zone['name'] == 'exemple.fr'


def test_un_suffixe_partiel_ne_compte_pas(monkeypatch):
    """« pasexemple.fr » ne doit pas tomber dans la zone « exemple.fr » : un
    « endswith » nu les confondrait."""
    monkeypatch.setattr(requests, 'get',
                        lambda *a, **k: FausseReponse(_zones('exemple.fr')))

    zone, erreur = tunnel_service._trouver_la_zone('jeton', 'pasexemple.fr')

    assert zone is None
    assert 'Aucune zone' in erreur


# ── 2. Dire la vraie cause ───────────────────────────────────────────────────

def test_un_jeton_refuse_le_dit(monkeypatch):
    """LE DÉFAUT CENTRAL : ceci se lisait « zone introuvable »."""
    monkeypatch.setattr(
        requests, 'get',
        lambda *a, **k: FausseReponse(
            {'success': False,
             'errors': [{'code': 9109, 'message': 'Invalid access token'}]}))

    zone, erreur = tunnel_service._trouver_la_zone('mauvais', 'a.exemple.fr')

    assert zone is None
    assert 'Invalid access token' in erreur
    assert 'jeton' in erreur.lower()


def test_un_reseau_coupe_le_dit(monkeypatch):
    def tombe(*a, **k):
        raise OSError('connexion refusée')

    monkeypatch.setattr(requests, 'get', tombe)

    zone, erreur = tunnel_service._trouver_la_zone('jeton', 'a.exemple.fr')

    assert zone is None
    assert 'injoignable' in erreur.lower()


def test_une_reponse_illisible_ne_fait_pas_tomber_l_ecran(monkeypatch):
    monkeypatch.setattr(requests, 'get',
                        lambda *a, **k: FausseReponse(_ILLISIBLE, 502))

    zone, erreur = tunnel_service._trouver_la_zone('jeton', 'a.exemple.fr')

    assert zone is None
    assert '502' in erreur


def test_un_jeton_sans_zone_visible_le_dit(monkeypatch):
    monkeypatch.setattr(
        requests, 'get',
        lambda *a, **k: FausseReponse(
            {'success': True, 'result': [], 'result_info': {'total_pages': 1}}))

    zone, erreur = tunnel_service._trouver_la_zone('jeton', 'a.exemple.fr')

    assert zone is None
    assert 'Aucune zone' in erreur


def test_les_zones_sont_lues_sur_plusieurs_pages(monkeypatch):
    """Un compte de plus de cinquante zones : la seconde page doit etre lue,
    sinon la zone cherchee peut n'etre jamais vue."""
    pages = {
        1: {'success': True,
            'result': [{'id': 'a', 'name': 'autre.fr'}],
            'result_info': {'total_pages': 2}},
        2: {'success': True,
            'result': [{'id': 'b', 'name': 'exemple.fr'}],
            'result_info': {'total_pages': 2}},
    }
    monkeypatch.setattr(
        requests, 'get',
        lambda *a, **k: FausseReponse(pages[k['params']['page']]))

    zone, erreur = tunnel_service._trouver_la_zone('jeton', 'www.exemple.fr')

    assert erreur == ''
    assert zone['name'] == 'exemple.fr'


# ── 3. Le conflit avec un enregistrement A ───────────────────────────────────

@pytest.fixture
def regle(db):
    from apps.core.models import Company
    from apps.websites.models_domains import (CloudflareAccount,
                                              CloudflareTunnel,
                                              TunnelIngressRule)

    entreprise = Company.objects.create(name='Martin SA', slug='martin-sa')
    compte = CloudflareAccount.objects.create(
        company=entreprise, label='Compte', api_token='jeton', is_active=True)
    tunnel = CloudflareTunnel.objects.create(
        company=entreprise, cloudflare_account=compte, name='Tunnel',
        tunnel_id='640137d9-fd65-4d2b-bda7-ba1de14c82a8')
    return TunnelIngressRule.objects.create(
        tunnel=tunnel, hostname='orion.exemple.fr', service='http://localhost:9000')


@pytest.mark.django_db
def test_un_enregistrement_A_existant_est_nomme(regle, monkeypatch):
    """LE TROISIÈME DÉFAUT.

    Cloudflare interdit un A et un CNAME sur le même nom. L'ancienne
    version ne cherchait que les CNAME, n'en trouvait aucun, tentait de
    créer — et le refus ne disait ni quel enregistrement gênait, ni où.
    """
    def get(url, **k):
        if url.endswith('/zones'):
            return FausseReponse(_zones('exemple.fr'))
        return FausseReponse({'success': True, 'result': [
            {'id': 'r1', 'type': 'A', 'content': '203.0.113.7'}]})

    monkeypatch.setattr(requests, 'get', get)

    ok, message = tunnel_service.sync_tunnel_dns(regle)

    assert ok is False
    assert 'A' in message and '203.0.113.7' in message
    assert 'CNAME' in message


@pytest.mark.django_db
def test_un_cname_existant_est_mis_a_jour(regle, monkeypatch):
    appels = {}

    def get(url, **k):
        if url.endswith('/zones'):
            return FausseReponse(_zones('exemple.fr'))
        return FausseReponse({'success': True, 'result': [
            {'id': 'r1', 'type': 'CNAME', 'content': 'ancien.cfargotunnel.com'}]})

    def put(url, json=None, **k):
        appels['put'] = (url, json)
        return FausseReponse({'success': True})

    monkeypatch.setattr(requests, 'get', get)
    monkeypatch.setattr(requests, 'put', put)

    ok, message = tunnel_service.sync_tunnel_dns(regle)

    assert ok is True, message
    url, charge = appels['put']
    assert url.endswith('/r1')
    assert charge['content'] == '640137d9-fd65-4d2b-bda7-ba1de14c82a8.cfargotunnel.com'
    # « proxied » est indispensable : un CNAME vers cfargotunnel.com non
    # proxifie ne resout rien.
    assert charge['proxied'] is True

    regle.refresh_from_db()
    assert regle.dns_synced is True


@pytest.mark.django_db
def test_le_succes_rappelle_de_publier_l_ingress(regle, monkeypatch):
    """LA SECONDE MOITIÉ DU PROBLÈME.

    Un tunnel lancé par jeton ignore le config.yml local : ses routes sont
    détenues par Cloudflare. Le CNAME peut être parfait et le nom répondre
    « erreur 1033 » tant que l'ingress n'a pas été publié. Le message de
    succès doit le dire, sans quoi on croit la synchronisation terminée.
    """
    def get(url, **k):
        if url.endswith('/zones'):
            return FausseReponse(_zones('exemple.fr'))
        return FausseReponse({'success': True, 'result': []})

    monkeypatch.setattr(requests, 'get', get)
    monkeypatch.setattr(requests, 'post',
                        lambda *a, **k: FausseReponse({'success': True}))

    ok, message = tunnel_service.sync_tunnel_dns(regle)

    assert ok is True
    assert '1033' in message


@pytest.mark.django_db
def test_sans_compte_cloudflare_le_message_est_clair(regle):
    regle.tunnel.cloudflare_account = None
    regle.tunnel.save()

    ok, message = tunnel_service.sync_tunnel_dns(regle)

    assert ok is False
    assert 'compte Cloudflare' in message


# ── 4. Remplacer l'enregistrement qui bloque ─────────────────────────────────

"""LE CAS REELLEMENT RENCONTRE

    Cloudflare API : An A, AAAA, or CNAME record with that host already
    exists.

Un enregistrement existait deja sur « s-peace.com ». Savoir pourquoi ne
suffit pas : il faut pouvoir le regler depuis l'interface. Un second bouton
« Remplacer » supprime l'enregistrement bloquant puis pose le CNAME.

Il est SEPARE du premier, et c'est tout le propos : cet enregistrement peut
servir a autre chose que ce tunnel.
"""


def _get_avec_A(url, **k):
    if url.endswith('/zones'):
        return FausseReponse(_zones('exemple.fr'))
    return FausseReponse({'success': True, 'result': [
        {'id': 'r1', 'type': 'A', 'content': '203.0.113.7'},
        {'id': 'r2', 'type': 'AAAA', 'content': '2001:db8::1'},
    ]})


@pytest.mark.django_db
def test_sans_demande_explicite_rien_n_est_supprime(regle, monkeypatch):
    """LA GARANTIE LA PLUS IMPORTANTE DE CETTE SECTION."""
    suppressions = []
    monkeypatch.setattr(requests, 'get', _get_avec_A)
    monkeypatch.setattr(requests, 'delete',
                        lambda *a, **k: suppressions.append(a) or FausseReponse({'success': True}))

    ok, message = tunnel_service.sync_tunnel_dns(regle)

    assert ok is False
    assert suppressions == [], 'un enregistrement a ete supprime sans demande'
    assert 'Remplacer' in message


@pytest.mark.django_db
def test_remplacer_traite_tous_les_enregistrements_bloquants(regle, monkeypatch):
    """TOUS, pas seulement le premier : un nom peut porter un A ET un AAAA,
    et en laisser un suffirait a faire echouer la creation du CNAME.

    L'ORDRE A CHANGE, ET CE TEST AVEC LUI. Le premier bloquant est ECRASE
    par un PUT qui le transforme en CNAME ; les surnumeraires sont
    supprimes ensuite. Le nom n'est donc jamais sans enregistrement, et le
    resultat observable est le meme : un CNAME, plus aucun A ni AAAA."""
    ecrases, supprimes = [], []

    monkeypatch.setattr(requests, 'get', _get_avec_A)
    monkeypatch.setattr(requests, 'delete',
                        lambda url, **k: supprimes.append(url.rsplit('/', 1)[-1])
                        or FausseReponse({'success': True}))
    monkeypatch.setattr(requests, 'put',
                        lambda url, **k: ecrases.append(url.rsplit('/', 1)[-1])
                        or FausseReponse({'success': True}))

    ok, message = tunnel_service.sync_tunnel_dns(regle, remplacer=True)

    assert ok is True, message
    assert ecrases == ['r1'], 'le premier bloquant doit etre transforme'
    assert supprimes == ['r2'], 'le surnumeraire doit etre retire ensuite'
    assert '203.0.113.7' in message, 'le message doit dire ce qui a ete remplace'


@pytest.mark.django_db
def test_un_surnumeraire_non_retire_est_signale_sans_faire_echouer(regle,
                                                                   monkeypatch):
    """CE TEST A CHANGE DE SENS, ET C'EST LA CORRECTION MEME.

    Avant, un refus de suppression faisait echouer toute l'operation --
    logique quand la suppression precedait la creation. Desormais le CNAME
    est DEJA pose quand on retire les surnumeraires : echouer la rendrait
    invisible alors que le nom resout. On signale donc, sans annuler.

    Le signalement n'est pas facultatif : Cloudflare refuse un nom qui
    porte un CNAME et un AAAA, et sans cette phrase on croirait l'affaire
    reglee."""
    monkeypatch.setattr(requests, 'get', _get_avec_A)
    monkeypatch.setattr(requests, 'put',
                        lambda *a, **k: FausseReponse({'success': True}))
    monkeypatch.setattr(
        requests, 'delete',
        lambda *a, **k: FausseReponse(
            {'success': False,
             'errors': [{'message': 'Record is locked'}]}))

    ok, message = tunnel_service.sync_tunnel_dns(regle, remplacer=True)

    assert ok is True, 'le CNAME est pose : le nom resout'
    assert '2001:db8::1' in message, 'le surnumeraire restant doit etre nomme'
    assert 'Attention' in message


@pytest.mark.django_db
def test_remplacer_sans_rien_a_supprimer_fonctionne(regle, monkeypatch):
    """Cliquer « Remplacer » alors qu'aucun enregistrement ne bloque doit
    simplement creer le CNAME, pas echouer."""
    def get(url, **k):
        if url.endswith('/zones'):
            return FausseReponse(_zones('exemple.fr'))
        return FausseReponse({'success': True, 'result': []})

    monkeypatch.setattr(requests, 'get', get)
    monkeypatch.setattr(requests, 'post',
                        lambda *a, **k: FausseReponse({'success': True}))

    ok, message = tunnel_service.sync_tunnel_dns(regle, remplacer=True)

    assert ok is True, message


def test_l_ecran_propose_les_deux_boutons_separement():
    """Le remplacement ne doit pas pouvoir se declencher par megarde : deux
    formulaires distincts, et une confirmation sur le second."""
    from pathlib import Path

    gabarit = Path('templates/websites/tunnel/tunnel_detail.html').read_text(
        encoding='utf-8')

    assert 'name="remplacer" value="1"' in gabarit
    assert 'onclick="return confirm(' in gabarit


# ── 5. Le diagnostic de l'erreur 1033 ────────────────────────────────────────

"""« Error 1033 — Cloudflare is currently unable to resolve it » ne dit pas
laquelle de ses deux causes s'applique : aucun connecteur relie, ou aucune
route publiee pour ce nom. Les deux produisent le meme ecran. Sans les
distinguer, on redemarre un connecteur qui tournait deja, ou l'on republie
une route qui existait.
"""


def _verdict(etapes, nom):
    return next(e for e in etapes if e['nom'] == nom)


# La VRAIE sonde, capturee avant toute neutralisation : la section 7 la
# mesure directement, alors que tous les autres tests doivent l'ignorer.
VRAIE_SONDE = tunnel_service.sonder_le_service_local


@pytest.fixture(autouse=True)
def sonde_muette(monkeypatch):
    """AUCUN TEST NE DOIT DEPENDRE DES PORTS DE LA MACHINE.

    `diagnostiquer_hote` ouvre desormais une connexion TCP vers le service
    de la regle. Sans ce decor, chaque test du diagnostic attendait le
    delai de la sonde -- la suite est passee de 10 a 73 secondes -- et son
    resultat dependait de ce qui ecoutait par hasard sur la machine.
    """
    monkeypatch.setattr(tunnel_service, 'sonder_le_service_local',
                        lambda service: (None, 'sonde neutralisée'))


@pytest.mark.django_db
def test_une_route_absente_est_nommee_comme_cause(regle, monkeypatch):
    """LA CAUSE LA PLUS FRÉQUENTE : le tunnel tourne, la route manque."""
    from apps.websites import cloudflare_service

    monkeypatch.setattr(cloudflare_service, 'fetch_cf_tunnels',
                        lambda c: {'success': True, 'tunnels': [
                            {'id': regle.tunnel.tunnel_id, 'name': 'T',
                             'status': 'healthy', 'connections': [{}]}]})
    monkeypatch.setattr(cloudflare_service, 'fetch_tunnel_ingress',
                        lambda c, t: {'success': True, 'ingress': [
                            {'hostname': 'autre.exemple.fr',
                             'service': 'http://localhost:9000'}]})

    etapes = tunnel_service.diagnostiquer_hote(regle)

    assert _verdict(etapes, 'Connecteur')['etat'] == 'ok'
    route = _verdict(etapes, 'Route distante')
    assert route['etat'] == 'erreur'
    assert 'Publier' in route['action']
    # Les noms REELLEMENT publies sont cites : sans eux on ne sait pas si
    # l'on s'est trompe de tunnel ou de nom d'hote.
    assert 'autre.exemple.fr' in route['detail']


@pytest.mark.django_db
def test_un_connecteur_absent_est_distingue_de_la_route(regle, monkeypatch):
    """L'AUTRE CAUSE. « cloudflared actif » sur la machine ne prouve pas que
    le processus parle a CE tunnel : on demande son avis a Cloudflare."""
    from apps.websites import cloudflare_service

    monkeypatch.setattr(cloudflare_service, 'fetch_cf_tunnels',
                        lambda c: {'success': True, 'tunnels': [
                            {'id': regle.tunnel.tunnel_id, 'name': 'T',
                             'status': 'down', 'connections': []}]})
    monkeypatch.setattr(cloudflare_service, 'fetch_tunnel_ingress',
                        lambda c, t: {'success': True, 'ingress': [
                            {'hostname': regle.hostname,
                             'service': 'http://localhost:9000'}]})

    etapes = tunnel_service.diagnostiquer_hote(regle)

    assert _verdict(etapes, 'Connecteur')['etat'] == 'erreur'
    assert _verdict(etapes, 'Route distante')['etat'] == 'ok'


@pytest.mark.django_db
def test_toutes_les_etapes_sont_evaluees_malgre_un_echec(regle, monkeypatch):
    """Un diagnostic qui s'arrete au premier defaut oblige a autant
    d'allers-retours qu'il y a de defauts."""
    from apps.websites import cloudflare_service

    monkeypatch.setattr(cloudflare_service, 'fetch_cf_tunnels',
                        lambda c: {'success': False, 'tunnels': [],
                                   'error': 'jeton invalide'})
    monkeypatch.setattr(cloudflare_service, 'fetch_tunnel_ingress',
                        lambda c, t: {'success': False, 'ingress': [],
                                      'error': 'illisible'})

    etapes = tunnel_service.diagnostiquer_hote(regle)

    noms = {e['nom'] for e in etapes}
    assert {'Connecteur', 'Route distante', 'Service local'} <= noms


@pytest.mark.django_db
def test_un_port_de_frontend_est_signale(regle, monkeypatch):
    """Le piege rencontre : une vitrine est rendue par DJANGO, et Django
    n'ecoute pas sur les ports des frontends compiles."""
    from apps.core.models import Company
    from apps.websites import cloudflare_service
    from apps.websites.models import Website

    site = Website.objects.create(
        company=regle.tunnel.company, name='Sparkling Peace', slug='sp')
    regle.website = site
    regle.service = 'http://localhost:5172'
    regle.save()

    monkeypatch.setattr(cloudflare_service, 'fetch_cf_tunnels',
                        lambda c: {'success': True, 'tunnels': []})
    monkeypatch.setattr(cloudflare_service, 'fetch_tunnel_ingress',
                        lambda c, t: {'success': True, 'ingress': []})

    etapes = tunnel_service.diagnostiquer_hote(regle)
    service = _verdict(etapes, 'Service local')

    assert service['etat'] == 'attention'
    assert '9000' in service['action']


@pytest.mark.django_db
def test_un_domaine_absent_de_l_ERP_est_signale(regle, monkeypatch):
    """Sans WebsiteDomain actif, Django repond 400 : le tunnel aurait beau
    fonctionner, la page serait une erreur."""
    from apps.websites import cloudflare_service

    monkeypatch.setattr(cloudflare_service, 'fetch_cf_tunnels',
                        lambda c: {'success': True, 'tunnels': []})
    monkeypatch.setattr(cloudflare_service, 'fetch_tunnel_ingress',
                        lambda c, t: {'success': True, 'ingress': []})

    etapes = tunnel_service.diagnostiquer_hote(regle)

    assert _verdict(etapes, 'Domaine dans l’ERP')['etat'] == 'erreur'


def test_les_actions_restent_visibles_une_fois_le_dns_synchronise():
    """LE DEFAUT RAPPORTE : « je n'ai pas de bouton diagnostic ».

    « Remplacer » et « Diagnostic » etaient places dans la branche
    « {% else %} » de « {% if rule.dns_synced %} ». Des que la
    synchronisation avait reussi, ils disparaissaient — c'est-a-dire
    PRECISEMENT quand on en a besoin : un CNAME pose ne garantit ni que le
    connecteur tourne, ni que la route est publiee, ni que le CNAME vise le
    bon tunnel.

    Le cas reel : un CNAME correct vers un tunnel sans connecteur. Le badge
    affichait « Sync », le site repondait 1033, et le bouton qui l'aurait
    explique etait cache.

    Le test lit la STRUCTURE du gabarit : le lien de diagnostic doit se
    trouver APRES la fermeture du bloc conditionnel.
    """
    from pathlib import Path

    gabarit = Path('templates/websites/tunnel/tunnel_detail.html').read_text(
        encoding='utf-8')

    debut = gabarit.index('{% if rule.dns_synced %}')
    fin = gabarit.index('{% endif %}', debut)
    conditionnel = gabarit[debut:fin]

    assert 'ingress_diagnostic' not in conditionnel, (
        'le bouton Diagnostic est cache des que le DNS est synchronise')
    assert 'name="remplacer"' not in conditionnel, (
        'le bouton Remplacer est cache des que le DNS est synchronise')
    # Et ils doivent bien exister quelque part.
    assert 'ingress_diagnostic' in gabarit
    assert 'name="remplacer" value="1"' in gabarit


# -- 6. Le refus nomme un bouton qui existe sur l'ecran ou on le lit ----------
"""LE DEFAUT MESURE

Le refus disait « Employez "Remplacer" » quel que soit l'appelant. Ce
libelle n'existe QUE sur l'ecran d'un tunnel. Depuis la fiche d'un domaine,
le bouton porte « Propager en remplacant l'enregistrement A existant » :
l'exploitant lisait une consigne precise -- donc credible -- designant un
bouton introuvable sur sa page, et cherchait un « Remplacer » qui n'y etait
pas.

Un message ne peut pas deviner d'ou on l'a declenche. Chaque appelant passe
donc le libelle de SON ecran.
"""


@pytest.mark.django_db
def test_le_refus_cite_le_libelle_de_l_ecran_appelant(regle, monkeypatch):
    monkeypatch.setattr(requests, 'get', _get_avec_A)

    ok, message = tunnel_service.sync_tunnel_dns(
        regle, libelle_remplacement='Propager en remplacant le A')

    assert ok is False
    assert 'Propager en remplacant le A' in message


@pytest.mark.django_db
def test_sans_libelle_le_refus_garde_celui_du_tunnel(regle, monkeypatch):
    """LA NON-REGRESSION. L'ecran du tunnel est l'appelant historique : son
    bouton s'appelle « Remplacer », et il ne passe aucun libelle. Un defaut
    mal choisi casserait l'ecran qui, lui, fonctionnait."""
    monkeypatch.setattr(requests, 'get', _get_avec_A)

    ok, message = tunnel_service.sync_tunnel_dns(regle)

    assert ok is False
    assert tunnel_service.LIBELLE_REMPLACER_TUNNEL in message


def test_chaque_gabarit_porte_le_libelle_qu_il_annonce():
    """LA GARDE QUI TIENT DANS LE TEMPS.

    Les libelles vivent a DEUX endroits : la constante Python que le
    message cite, et le bouton du gabarit. Rien en Python ne peut lire un
    gabarit : sans ce test, renommer un bouton retablirait le defaut en
    silence -- le message citerait toujours l'ancien nom, et l'ecran
    afficherait le nouveau.

    On lit le FICHIER SOURCE et non le rendu, a dessein : c'est le msgid qui
    doit correspondre. Un rendu depend de la langue active, et le test
    passerait ou tomberait selon la locale, ce qui n'a rien a voir avec le
    defaut surveille.
    """
    from pathlib import Path

    from django.conf import settings

    racine = Path(settings.BASE_DIR)
    couples = [
        ('templates/websites/tunnel/tunnel_detail.html',
         tunnel_service.LIBELLE_REMPLACER_TUNNEL),
        ('templates/websites/domains/domain_detail.html',
         tunnel_service.LIBELLE_REMPLACER_DOMAINE),
    ]

    for chemin, libelle in couples:
        fichier = racine / chemin
        assert fichier.exists(), f'gabarit introuvable : {chemin}'
        source = fichier.read_text(encoding='utf-8')
        assert libelle in source, (
            f'{chemin} ne contient pas « {libelle} » : le refus cite un '
            'bouton que cet ecran n affiche pas')


# -- 7. « Publier » n'est conseille que si la regle partira vraiment --------
"""LE DEFAUT MESURE, ET C'EST CELUI QUE CE DIAGNOSTIC EXISTE POUR EVITER

« siecle.shop est ABSENT de la configuration distante » etait suivi, sans
condition, de « Cliquez Publier chez Cloudflare ». Or
`regles_pour_publication` n'envoie que les regles ACTIVES pourvues d'un
hostname ET d'un service : une regle inactive, ou sans service, est ecartee
EN SILENCE. Le geste conseille reussit, ne touche pas a cette route, et
l'exploitant republie indefiniment une regle qui ne part jamais -- le
diagnostic lui-meme l'envoyant le faire.

La question est posee a `regles_pour_publication` ELLE-MEME, et non en
recopiant sa condition : deux ecritures de la meme regle finissent toujours
par diverger, et c'est la divergence qui ferait mentir le conseil.
"""


def _cloudflare_sans_la_route(monkeypatch, regle):
    """Le tunnel tourne, la route manque : le decor de la section."""
    from apps.websites import cloudflare_service

    monkeypatch.setattr(cloudflare_service, 'fetch_cf_tunnels',
                        lambda c: {'success': True, 'tunnels': [
                            {'id': regle.tunnel.tunnel_id, 'name': 'T',
                             'status': 'healthy', 'connections': [{}]}]})
    monkeypatch.setattr(cloudflare_service, 'fetch_tunnel_ingress',
                        lambda c, t: {'success': True, 'ingress': [
                            {'hostname': 'autre.exemple.fr',
                             'service': 'http://localhost:9000'}]})


@pytest.mark.django_db
def test_une_regle_inactive_ne_fait_pas_conseiller_publier(regle, monkeypatch):
    """LE CAS CENTRAL. Publier ne poserait pas cette route : le dire est la
    seule facon d'eviter la boucle."""
    _cloudflare_sans_la_route(monkeypatch, regle)
    regle.is_active = False
    regle.save(update_fields=['is_active'])

    route = _verdict(tunnel_service.diagnostiquer_hote(regle),
                     'Route distante')

    assert route['etat'] == 'erreur'
    assert 'Activez' in route['action'], route['action']
    assert 'Publier' not in route['action'] or 'ne poserait pas' in route['action']


@pytest.mark.django_db
def test_une_regle_sans_service_ne_fait_pas_conseiller_publier(regle,
                                                               monkeypatch):
    """L'AUTRE MOTIF D'ECARTEMENT SILENCIEUX, et il n'a pas le meme remede :
    conseiller d'activer une regle deja active enverrait chercher une case
    a cocher qui l'est."""
    _cloudflare_sans_la_route(monkeypatch, regle)
    regle.service = ''
    regle.save(update_fields=['service'])

    route = _verdict(tunnel_service.diagnostiquer_hote(regle),
                     'Route distante')

    assert route['etat'] == 'erreur'
    assert 'service local' in route['action'], route['action']
    assert 'Activez' not in route['action']


@pytest.mark.django_db
def test_une_regle_active_fait_bien_conseiller_publier(regle, monkeypatch):
    """LA NON-REGRESSION. Le conseil reste « Publier » dans le cas nominal :
    sans elle, on aurait soigne le symptome en retirant l'action utile."""
    _cloudflare_sans_la_route(monkeypatch, regle)

    route = _verdict(tunnel_service.diagnostiquer_hote(regle),
                     'Route distante')

    assert route['etat'] == 'erreur'
    assert route['action'] == "Cliquez « Publier chez Cloudflare » sur cet écran."


@pytest.mark.django_db
def test_le_conseil_suit_ce_que_la_publication_enverrait(regle, monkeypatch):
    """LA GARDE CONTRE LA DIVERGENCE. On ne verifie pas une condition
    recopiee, mais l'accord entre le conseil et le contenu reel de
    `regles_pour_publication` -- la seule fonction qui decide."""
    _cloudflare_sans_la_route(monkeypatch, regle)

    for actif in (True, False):
        regle.is_active = actif
        regle.save(update_fields=['is_active'])

        envoyees = {r['hostname'] for r
                    in tunnel_service.regles_pour_publication(regle.tunnel)}
        action = _verdict(tunnel_service.diagnostiquer_hote(regle),
                          'Route distante')['action']

        conseille_publier = action.startswith('Cliquez')
        assert conseille_publier == (regle.hostname in envoyees), (
            f"actif={actif} : conseil et publication en desaccord")


@pytest.mark.django_db
def test_un_connecteur_down_dit_comment_le_refuter(regle, monkeypatch):
    """UN VERDICT RÉFUTABLE. Un connecteur arrete coupe TOUS les noms du
    tunnel : si un autre repond, le statut est faux ou perime et la cause
    est ailleurs. Sans cette phrase, on redemarre un service qui tourne --
    ce que ce diagnostic existe justement pour eviter."""
    from apps.websites import cloudflare_service

    monkeypatch.setattr(cloudflare_service, 'fetch_cf_tunnels',
                        lambda c: {'success': True, 'tunnels': [
                            {'id': regle.tunnel.tunnel_id, 'name': 'T',
                             'status': 'down', 'connections': []}]})
    monkeypatch.setattr(cloudflare_service, 'fetch_tunnel_ingress',
                        lambda c, t: {'success': True, 'ingress': []})

    connecteur = _verdict(tunnel_service.diagnostiquer_hote(regle),
                          'Connecteur')

    assert connecteur['etat'] == 'erreur'
    assert 'TOUS les noms' in connecteur['detail']


@pytest.mark.django_db
def test_un_hote_ecrit_autrement_reste_le_meme_hote(regle, monkeypatch):
    """LA MUTATION L'A TROUVE. `regles_pour_publication` rend le hostname
    BRUT, tel qu'il est en base, tandis que le diagnostic compare un
    hostname normalise. Sans normaliser les deux cotes, « SIECLE.Shop. » ne
    se reconnait pas lui-meme : le conseil devient « Activez d'abord cette
    regle » pour une regle ACTIVE, qui partira -- on envoie cocher une case
    deja cochee, et la vraie cause reste invisible.

    Le formulaire protege la saisie, pas une ligne ecrite par une migration,
    un import ou l'admin Django : meme raison que dans `dossier_du_site`.
    """
    _cloudflare_sans_la_route(monkeypatch, regle)
    regle.hostname = 'ORION.Exemple.FR.'
    regle.save(update_fields=['hostname'])

    route = _verdict(tunnel_service.diagnostiquer_hote(regle),
                     'Route distante')

    assert route['action'].startswith('Cliquez'), (
        'une regle active et pourvue partira : le conseil doit rester '
        f'« Publier », or il dit : {route["action"]}')


# -- 8. L'erreur 1000 : un nom qui pointe vers Cloudflare elle-meme ---------
"""LE CAS VECU, ET IL N'EST PAS UN SIMPLE CONFLIT

    Error 1000 Ray ID: ... — DNS points to prohibited IP
    siecle.shop ... is resolving to an IP address that is creating a
    conflict within Cloudflare's system.

« siecle.shop » portait un enregistrement A vers 104.21.24.160, dans
104.16.0.0/13 : une adresse du reseau de Cloudflare. Le nom se renvoie alors
a lui-meme, Cloudflare refuse la boucle, et le site est TOTALEMENT mort --
pas seulement « en conflit ». Or c'est ainsi qu'on le lisait, et l'on allait
chercher un serveur d'origine en panne.

L'erreur 1000 ne se leve qu'a la VISITE, bien apres le refus d'Orion : rien
ne reliait les deux.
"""


@pytest.mark.parametrize('adresse', [
    '104.21.24.160',      # le cas reel, dans 104.16.0.0/13
    '172.64.1.1',         # 172.64.0.0/13
    '131.0.72.5',         # 131.0.72.0/22
    '2606:4700::1111',    # IPv6
])
def test_une_ip_de_cloudflare_est_reconnue(adresse):
    assert tunnel_service.est_une_ip_de_cloudflare(adresse)


@pytest.mark.parametrize('adresse', [
    '203.0.113.7',        # documentation, hors Cloudflare
    '192.168.1.10',       # prive
    '2001:db8::1',        # documentation IPv6
    '104.15.255.255',     # JUSTE sous 104.16.0.0/13 -- la borne compte
    '104.28.0.1',         # JUSTE au-dessus de 104.24.0.0/14, qui s'arrete
                          # a 104.27.255.255. Ecrit d'abord comme etant du
                          # Cloudflare, et le test a eu raison contre moi :
                          # les deux plages du /104 ne se touchent pas.
])
def test_une_adresse_hors_cloudflare_est_refusee(adresse):
    assert tunnel_service.est_une_ip_de_cloudflare(adresse) is False


@pytest.mark.parametrize('adresse', ['104.16.0.0', '104.23.255.255',
                                     '104.24.0.0', '104.27.255.255'])
def test_les_bornes_des_plages_sont_incluses(adresse):
    """LES EXTREMITES SONT DANS LA PLAGE. Un decalage d'une adresse ferait
    manquer le cas reel sans que rien ne le montre -- les IP anycast de
    Cloudflare se concentrent justement en bas de 104.16.0.0/13."""
    assert tunnel_service.est_une_ip_de_cloudflare(adresse)


@pytest.mark.parametrize('valeur', ['', None, 'pas-une-ip',
                                    'exemple.fr', '999.999.999.999'])
def test_ce_qui_n_est_pas_une_ip_ne_leve_rien(valeur):
    """UN MESSAGE D'ERREUR NE DOIT JAMAIS TOMBER. Le contenu d'un
    enregistrement peut etre un nom (CNAME), un texte (TXT) ou vide : lever
    ici remplacerait un diagnostic par une page 500."""
    assert tunnel_service.est_une_ip_de_cloudflare(valeur) is False


def _get_avec_ip_cloudflare(url, **k):
    if url.endswith('/zones'):
        return FausseReponse(_zones('exemple.fr'))
    return FausseReponse({'success': True, 'result': [
        {'id': 'r1', 'type': 'A', 'content': '104.21.24.160'}]})


@pytest.mark.django_db
def test_le_refus_nomme_l_erreur_1000(regle, monkeypatch):
    """LE MESSAGE DOIT RELIER LE REFUS A L'ECRAN QUE VOIT LE VISITEUR."""
    monkeypatch.setattr(requests, 'get', _get_avec_ip_cloudflare)

    ok, message = tunnel_service.sync_tunnel_dns(regle)

    assert ok is False
    assert '1000' in message
    assert '104.21.24.160' in message


@pytest.mark.django_db
def test_un_conflit_ordinaire_ne_parle_pas_de_l_erreur_1000(regle, monkeypatch):
    """LA NON-REGRESSION, et elle compte : annoncer l'erreur 1000 pour un A
    vers un vrai serveur enverrait chercher une boucle qui n'existe pas."""
    monkeypatch.setattr(requests, 'get', _get_avec_A)

    ok, message = tunnel_service.sync_tunnel_dns(regle)

    assert ok is False
    assert '1000' not in message
    assert '203.0.113.7' in message


# -- 9. Le diagnostic regarde enfin le DNS ---------------------------------
"""LE PREMIER MAILLON MANQUAIT A CE DIAGNOSTIC.

Il interrogeait le connecteur, la route, le service et le domaine -- tout
sauf le DNS, c'est-a-dire le seul maillon que le VISITEUR rencontre en
premier. Un nom pouvait donc avoir un tunnel sain, une route publiee et un
service correct, et ne jamais y arriver.
"""


def _diagnostic_avec_dns(monkeypatch, regle, enregistrements):
    """Le tunnel et la route sont sains : seul le DNS varie."""
    from apps.websites import cloudflare_service

    monkeypatch.setattr(cloudflare_service, 'fetch_cf_tunnels',
                        lambda c: {'success': True, 'tunnels': [
                            {'id': regle.tunnel.tunnel_id, 'name': 'T',
                             'status': 'healthy', 'connections': [{}]}]})
    monkeypatch.setattr(cloudflare_service, 'fetch_tunnel_ingress',
                        lambda c, t: {'success': True, 'ingress': [
                            {'hostname': regle.hostname,
                             'service': regle.service}]})
    monkeypatch.setattr(tunnel_service, '_enregistrements_du_nom',
                        lambda a, h: enregistrements)
    return tunnel_service.diagnostiquer_hote(regle)


@pytest.mark.django_db
def test_le_diagnostic_nomme_l_erreur_1000(regle, monkeypatch):
    """LE CAS VECU, VU PAR LE DIAGNOSTIC. Tunnel sain, route publiee, et le
    site mort quand meme : aucune etape ne savait le dire."""
    etapes = _diagnostic_avec_dns(monkeypatch, regle, [
        {'type': 'A', 'content': '104.21.24.160'}])

    dns = _verdict(etapes, 'Enregistrement DNS')
    assert dns['etat'] == 'erreur'
    assert 'Error 1000' in dns['detail']
    assert 'remplacement' in dns['action']
    # Les autres maillons restent au vert : c'est ce qui rend le defaut
    # introuvable sans cette etape.
    assert _verdict(etapes, 'Connecteur')['etat'] == 'ok'
    assert _verdict(etapes, 'Route distante')['etat'] == 'ok'


@pytest.mark.django_db
def test_un_cname_correct_est_au_vert(regle, monkeypatch):
    cible = f'{regle.tunnel.tunnel_id}.cfargotunnel.com'
    etapes = _diagnostic_avec_dns(monkeypatch, regle, [
        {'type': 'CNAME', 'content': cible}])

    assert _verdict(etapes, 'Enregistrement DNS')['etat'] == 'ok'


@pytest.mark.django_db
def test_un_cname_vers_un_autre_tunnel_est_signale(regle, monkeypatch):
    """LE DEFAUT QUI RESSEMBLE LE PLUS A UN DNS CORRECT : le nom resout, le
    CNAME existe, et il mene au mauvais tunnel. Sans comparer la CIBLE, on
    verrait « CNAME present » et l'on chercherait ailleurs."""
    etapes = _diagnostic_avec_dns(monkeypatch, regle, [
        {'type': 'CNAME', 'content': 'un-autre-uuid.cfargotunnel.com'}])

    dns = _verdict(etapes, 'Enregistrement DNS')
    assert dns['etat'] == 'erreur'
    assert 'un-autre-uuid' in dns['detail']


@pytest.mark.django_db
def test_aucun_enregistrement_est_distingue_d_une_lecture_impossible(
        regle, monkeypatch):
    """LA DISTINCTION QUI PORTE TOUT LE SENS. Une liste vide signifie « ce
    nom n'a aucun enregistrement » ; None signifie « on n'a pas pu savoir ».
    Les confondre ferait annoncer « le nom ne resout nulle part » a un jeton
    sans droit sur la zone, et l'on irait creer ce qui existe deja."""
    vide = _verdict(_diagnostic_avec_dns(monkeypatch, regle, []),
                    'Enregistrement DNS')
    inconnu = _verdict(_diagnostic_avec_dns(monkeypatch, regle, None),
                       'Enregistrement DNS')

    assert vide['etat'] == 'erreur'
    assert 'ne résout nulle part' in vide['detail']
    assert inconnu['etat'] == 'inconnu'
    assert 'Zone > DNS' in inconnu['action']


# -- 10. La lecture DNS elle-meme ------------------------------------------
"""LA MUTATION A MONTRE QUE CETTE FONCTION N'ETAIT TESTEE PAR RIEN.

Les tests du diagnostic remplacent `_enregistrements_du_nom` pour faire
varier le DNS : c'est la bonne facon de tester les VERDICTS, mais elle
laisse la lecture elle-meme hors de portee. Retirer son controle de
`success` ne faisait tomber aucun test -- une lecture refusee par Cloudflare
serait alors devenue « aucun enregistrement », et le diagnostic aurait
annonce « le nom ne resout nulle part » a un jeton sans droit sur la zone.
"""


@pytest.mark.django_db
def test_la_lecture_dns_rend_les_enregistrements(regle, monkeypatch):
    monkeypatch.setattr(requests, 'get', _get_avec_A)

    trouves = tunnel_service._enregistrements_du_nom(
        regle.tunnel.cloudflare_account, 'orion.exemple.fr')

    assert [e['type'] for e in trouves] == ['A', 'AAAA']


@pytest.mark.django_db
def test_une_lecture_refusee_rend_None_et_non_une_liste_vide(regle,
                                                             monkeypatch):
    """LA DISTINCTION DECISIVE : « on n'a pas pu savoir » n'est pas « il n'y
    a rien ». Les confondre enverrait creer un enregistrement qui existe."""
    def refuse(url, **k):
        if url.endswith('/zones'):
            return FausseReponse(_zones('exemple.fr'))
        return FausseReponse({'success': False, 'errors': [
            {'code': 9109, 'message': 'Not authorized'}]}, status_code=403)

    monkeypatch.setattr(requests, 'get', refuse)

    assert tunnel_service._enregistrements_du_nom(
        regle.tunnel.cloudflare_account, 'orion.exemple.fr') is None


@pytest.mark.django_db
def test_un_nom_sans_enregistrement_rend_une_liste_vide(regle, monkeypatch):
    def aucun(url, **k):
        if url.endswith('/zones'):
            return FausseReponse(_zones('exemple.fr'))
        return FausseReponse({'success': True, 'result': []})

    monkeypatch.setattr(requests, 'get', aucun)

    assert tunnel_service._enregistrements_du_nom(
        regle.tunnel.cloudflare_account, 'orion.exemple.fr') == []


@pytest.mark.django_db
def test_une_zone_introuvable_rend_None(regle, monkeypatch):
    """Sans zone, on n'a rien pu lire : c'est « inconnu », pas « vide »."""
    monkeypatch.setattr(requests, 'get',
                        lambda u, **k: FausseReponse(_zones('autre.fr')))

    assert tunnel_service._enregistrements_du_nom(
        regle.tunnel.cloudflare_account, 'orion.exemple.fr') is None


@pytest.mark.django_db
def test_un_reseau_coupe_pendant_la_lecture_rend_None(regle, monkeypatch):
    """UN DIAGNOSTIC NE DOIT JAMAIS TOMBER : il est lu quand tout va mal."""
    def tombe(url, **k):
        if url.endswith('/zones'):
            return FausseReponse(_zones('exemple.fr'))
        raise requests.ConnectionError('coupe')

    monkeypatch.setattr(requests, 'get', tombe)

    assert tunnel_service._enregistrements_du_nom(
        regle.tunnel.cloudflare_account, 'orion.exemple.fr') is None


# -- 11. « Authentication error » : ecrire sans jamais detruire ------------
"""LE CAS VECU, ET IL ETAIT DANGEREUX

    Cloudflare API : Authentication error

Ce message sortait d'UN SEUL endroit : l'ecriture du CNAME. Il ne disait ni
quelle operation avait echoue, ni quelle permission manquait, ni -- surtout
-- dans quel etat le nom etait reste.

Car l'ordre etait : SUPPRIMER les A/AAAA, PUIS creer le CNAME. Un jeton qui
lit sans pouvoir ecrire suffisait alors a laisser le nom SANS AUCUN
ENREGISTREMENT : on partait d'un site en erreur 1000 pour arriver a un nom
qui ne resout plus du tout, en croyant avoir tente une reparation.

Desormais on ECRASE l'enregistrement existant (un seul PUT le transforme en
CNAME) et l'on ne supprime qu'ENSUITE les surnumeraires. Un refus de droit
echoue donc sans avoir rien detruit.
"""


def _refus_d_ecriture(url, **k):
    return FausseReponse(
        {'success': False,
         'errors': [{'code': 10000, 'message': 'Authentication error'}]},
        status_code=403)


@pytest.mark.django_db
def test_un_refus_d_ecriture_ne_detruit_rien(regle, monkeypatch):
    """LA GARANTIE CENTRALE DE CETTE SECTION, et elle se mesure sur les
    appels reellement emis : aucun DELETE ne doit partir."""
    suppressions = []
    monkeypatch.setattr(requests, 'get', _get_avec_A)
    monkeypatch.setattr(requests, 'put', _refus_d_ecriture)
    monkeypatch.setattr(requests, 'post', _refus_d_ecriture)
    monkeypatch.setattr(requests, 'delete',
                        lambda url, **k: suppressions.append(url)
                        or FausseReponse({'success': True}))

    ok, message = tunnel_service.sync_tunnel_dns(regle, remplacer=True)

    assert ok is False
    assert suppressions == [], (
        'un enregistrement a ete supprime alors que le CNAME n a pas pu '
        'etre ecrit : le nom ne resoudrait plus du tout')
    assert "Aucun enregistrement n'a été supprimé" in message


@pytest.mark.django_db
def test_un_refus_d_ecriture_nomme_la_permission_dns(regle, monkeypatch):
    """« Authentication error » tout court n'apprend rien. La permission
    des ECRITURES DNS n'est ni celle des lectures, ni celle des tunnels."""
    monkeypatch.setattr(requests, 'get', _get_avec_A)
    monkeypatch.setattr(requests, 'put', _refus_d_ecriture)
    monkeypatch.setattr(requests, 'post', _refus_d_ecriture)

    ok, message = tunnel_service.sync_tunnel_dns(regle, remplacer=True)

    assert ok is False
    assert 'Zone > DNS > Edit' in message
    assert 'Authentication error' in message, 'le message brut reste lisible'


@pytest.mark.django_db
def test_le_refus_distingue_lecture_et_ecriture(regle, monkeypatch):
    """LE SYMPTOME QUI DESIGNE LE CAS : les lectures passent, les ecritures
    non. C'est la signature d'un jeton « Read » sans « Edit », et le message
    doit la nommer -- sans quoi on retourne verifier un jeton qui marche."""
    monkeypatch.setattr(requests, 'get', _get_avec_A)
    monkeypatch.setattr(requests, 'put', _refus_d_ecriture)
    monkeypatch.setattr(requests, 'post', _refus_d_ecriture)

    _, message = tunnel_service.sync_tunnel_dns(regle, remplacer=True)

    assert 'lectures' in message


@pytest.mark.django_db
def test_une_erreur_ordinaire_ne_parle_pas_de_permission(regle, monkeypatch):
    """LA NON-REGRESSION : renvoyer vers les permissions pour une erreur de
    validation enverrait corriger un jeton correct."""
    monkeypatch.setattr(requests, 'get', _get_avec_A)
    monkeypatch.setattr(requests, 'put', lambda *a, **k: FausseReponse(
        {'success': False,
         'errors': [{'code': 1004, 'message': 'DNS Validation Error'}]}))

    ok, message = tunnel_service.sync_tunnel_dns(regle, remplacer=True)

    assert ok is False
    assert 'DNS Validation Error' in message
    assert 'Zone > DNS > Edit' not in message


@pytest.mark.django_db
def test_sans_remplacer_un_refus_d_ecriture_ne_touche_a_rien(regle,
                                                             monkeypatch):
    """Le chemin sans remplacement ne doit pas non plus laisser de trace :
    il n'y a aucune raison d'ecrire quand on ne peut pas ecrire."""
    def aucun(url, **k):
        if url.endswith('/zones'):
            return FausseReponse(_zones('exemple.fr'))
        return FausseReponse({'success': True, 'result': []})

    suppressions = []
    monkeypatch.setattr(requests, 'get', aucun)
    monkeypatch.setattr(requests, 'post', _refus_d_ecriture)
    monkeypatch.setattr(requests, 'delete',
                        lambda url, **k: suppressions.append(url)
                        or FausseReponse({'success': True}))

    ok, message = tunnel_service.sync_tunnel_dns(regle, remplacer=True)

    assert ok is False
    assert suppressions == []
    assert 'Zone > DNS > Edit' in message


@pytest.mark.django_db
def test_un_cname_existant_est_toujours_mis_a_jour_et_non_duplique(regle,
                                                                   monkeypatch):
    """LA NON-REGRESSION DU CAS NOMINAL : quand un CNAME existe deja, c'est
    LUI qu'on ecrase, et jamais un A -- sans quoi on creerait un second
    CNAME et l'ingress deviendrait ambigu."""
    ecrases = []

    def get(url, **k):
        if url.endswith('/zones'):
            return FausseReponse(_zones('exemple.fr'))
        return FausseReponse({'success': True, 'result': [
            {'id': 'a1', 'type': 'A', 'content': '203.0.113.7'},
            {'id': 'c1', 'type': 'CNAME', 'content': 'vieux.cfargotunnel.com'},
        ]})

    monkeypatch.setattr(requests, 'get', get)
    monkeypatch.setattr(requests, 'put',
                        lambda url, **k: ecrases.append(url.rsplit('/', 1)[-1])
                        or FausseReponse({'success': True}))
    monkeypatch.setattr(requests, 'delete',
                        lambda *a, **k: FausseReponse({'success': True}))

    ok, _ = tunnel_service.sync_tunnel_dns(regle, remplacer=True)

    assert ok is True
    assert ecrases == ['c1'], 'c est le CNAME qui doit etre mis a jour'


# ═══ 7. QUELQUE CHOSE ÉCOUTE-T-IL VRAIMENT AU BOUT ? ════════════════════════
#
# L'etape « Service local » jugeait le port par son NUMERO : elle signalait
# 5173 comme un port de frontend et declarait « ok » tout le reste. Un « ok »
# qui ne prouvait rien -- un port correct derriere lequel rien n'ecoute donne
# la meme ligne verte, et le diagnostic renvoyait alors vers le DNS ou le
# connecteur, qui n'y etaient pour rien.
#
# C'est pourtant la seule etape qu'Orion peut VERIFIER plutot que supposer :
# le diagnostic tourne sur la machine meme ou le service est cense ecouter.

def test_un_port_ferme_est_constate_et_non_suppose():
    """LA MESURE. Le port 1 n'est jamais ouvert : la sonde doit le dire,
    sans lever."""
    ecoute, detail = VRAIE_SONDE('http://127.0.0.1:1')

    assert ecoute is False
    assert '127.0.0.1:1' in detail
    assert 'Bad gateway' in detail or 'page vide' in detail


def test_un_port_ouvert_est_reconnu():
    """On ouvre un vrai socket d'ecoute : la sonde doit le trouver. Mesurer
    sur un port reel evite de tester la sonde contre elle-meme."""
    import socket

    serveur = socket.socket()
    serveur.bind(('127.0.0.1', 0))
    serveur.listen(1)
    port = serveur.getsockname()[1]
    try:
        ecoute, detail = VRAIE_SONDE(f'http://127.0.0.1:{port}')
    finally:
        serveur.close()

    assert ecoute is True
    assert str(port) in detail


def test_un_service_servi_par_cloudflared_n_est_pas_sonde():
    """« http_status:404 » et « hello_world » n'ont aucun port local : les
    declarer en erreur ferait corriger une regle qui fonctionne."""
    for service in ('http_status:404', 'hello_world'):
        ecoute, detail = VRAIE_SONDE(service)
        assert ecoute is None, service
        assert 'cloudflared' in detail


def test_un_service_vide_ne_fait_pas_lever():
    # Le VERDICT ne suffit pas : un service vide et un service servi par
    # cloudflared rendent tous deux None, mais pour des raisons opposees.
    # Dire « servi par cloudflared lui-meme » d'une regle qui n'a aucun
    # service serait faux, et ferait croire qu'elle fonctionne.
    for vide in ('', None, '   '):
        ecoute, detail = VRAIE_SONDE(vide)
        assert ecoute is None, repr(vide)
        assert 'Aucun service' in detail, repr(vide)
        assert 'cloudflared' not in detail, repr(vide)


def test_le_port_implicite_suit_le_schema():
    """UNE REGLE PEUT S'ECRIRE SANS PORT. Sonder le port 0 echouerait
    toujours et accuserait un service qui fonctionne."""
    # 127.0.0.1:443 est ferme ici ; ce qui est mesure, c'est que le port
    # DEDUIT est bien 443 et non 80 ni 0.
    _ecoute, detail = VRAIE_SONDE('https://127.0.0.1')

    assert '127.0.0.1:443' in detail
    _ecoute, detail = VRAIE_SONDE('http://127.0.0.1')
    assert '127.0.0.1:80' in detail


@pytest.mark.django_db
def test_le_diagnostic_rapporte_un_port_ferme(regle, monkeypatch):
    """L'INTEGRATION, qui est le vrai sujet : une sonde juste dont le
    verdict n'arrive pas a l'ecran ne sert a rien. C'est le defaut qu'on
    repare -- l'etape disait « ok » en se contentant de repeter la regle.
    """
    from apps.websites import cloudflare_service

    monkeypatch.setattr(cloudflare_service, 'fetch_cf_tunnels',
                        lambda c: {'success': True, 'tunnels': [
                            {'id': regle.tunnel.tunnel_id, 'name': 'T',
                             'status': 'healthy', 'connections': [{}]}]})
    monkeypatch.setattr(cloudflare_service, 'fetch_tunnel_ingress',
                        lambda c, t: {'success': True, 'ingress': [
                            {'hostname': regle.hostname,
                             'service': regle.service}]})
    monkeypatch.setattr(tunnel_service, 'sonder_le_service_local',
                        lambda service: (False, 'Rien n’écoute sur X:5173.'))

    service = _verdict(tunnel_service.diagnostiquer_hote(regle),
                       'Service local')

    assert service['etat'] == 'erreur'
    assert 'Rien n’écoute' in service['detail']
    assert 'corrigez le service' in service['action']


@pytest.mark.django_db
def test_un_port_ouvert_laisse_l_etape_au_vert(regle, monkeypatch):
    """LA NON-REGRESSION : une sonde qui repond oui ne doit pas inventer un
    probleme."""
    from apps.websites import cloudflare_service

    monkeypatch.setattr(cloudflare_service, 'fetch_cf_tunnels',
                        lambda c: {'success': True, 'tunnels': [
                            {'id': regle.tunnel.tunnel_id, 'name': 'T',
                             'status': 'healthy', 'connections': [{}]}]})
    monkeypatch.setattr(cloudflare_service, 'fetch_tunnel_ingress',
                        lambda c, t: {'success': True, 'ingress': [
                            {'hostname': regle.hostname,
                             'service': regle.service}]})
    monkeypatch.setattr(tunnel_service, 'sonder_le_service_local',
                        lambda service: (True, 'Quelque chose écoute bien.'))

    service = _verdict(tunnel_service.diagnostiquer_hote(regle),
                       'Service local')

    assert service['etat'] == 'ok'
    assert 'écoute bien' in service['detail']


@pytest.mark.django_db
def test_le_port_ferme_nomme_le_service_de_l_erp(regle, monkeypatch):
    """ORION SAIT VERS QUOI CORRIGER. Le service ou Django ecoute se lit sur
    la regle de l'hote de l'ERP -- la meme information qui sert deja a
    avertir d'une route detournee. Dire « corrigez » sans nommer la cible
    laisse chercher un numero de port que l'ecran a sous la main.

    LE CAS VECU : la regle de siecle.shop visait « http://localhost:8000 »,
    ou rien n'ecoute, alors que l'ERP repond sur le 9000.
    """
    from apps.websites import cloudflare_service
    from apps.websites.hote_de_l_erp import hote_de_l_erp

    regle.service = 'http://localhost:8000'
    regle.save()
    regle.tunnel.ingress_rules.create(hostname=hote_de_l_erp(),
                                      service='http://127.0.0.1:9000',
                                      order=9, is_active=True)
    monkeypatch.setattr(cloudflare_service, 'fetch_cf_tunnels',
                        lambda c: {'success': True, 'tunnels': [
                            {'id': regle.tunnel.tunnel_id, 'name': 'T',
                             'status': 'healthy', 'connections': [{}]}]})
    monkeypatch.setattr(cloudflare_service, 'fetch_tunnel_ingress',
                        lambda c, t: {'success': True, 'ingress': [
                            {'hostname': regle.hostname,
                             'service': regle.service}]})
    monkeypatch.setattr(tunnel_service, 'sonder_le_service_local',
                        lambda service: (False, 'Rien n’écoute.'))

    etape = _verdict(tunnel_service.diagnostiquer_hote(regle), 'Service local')

    assert etape['etat'] == 'erreur'
    assert 'http://127.0.0.1:9000' in etape['action']
    assert 'pas une supposition' in etape['action'] or \
           "ce n'est pas une " in etape['action']


@pytest.mark.django_db
def test_sans_regle_pour_l_erp_aucune_cible_n_est_inventee(regle, monkeypatch):
    """LE SILENCE QUI A UN SENS. Sans regle designant l'ERP, Orion ne sait
    pas ou Django ecoute. Proposer un port au hasard enverrait corriger une
    regle vers une adresse tiree au sort."""
    from apps.websites import cloudflare_service

    regle.service = 'http://localhost:8000'
    regle.save()
    monkeypatch.setattr(cloudflare_service, 'fetch_cf_tunnels',
                        lambda c: {'success': True, 'tunnels': [
                            {'id': regle.tunnel.tunnel_id, 'name': 'T',
                             'status': 'healthy', 'connections': [{}]}]})
    monkeypatch.setattr(cloudflare_service, 'fetch_tunnel_ingress',
                        lambda c, t: {'success': True, 'ingress': [
                            {'hostname': regle.hostname,
                             'service': regle.service}]})
    monkeypatch.setattr(tunnel_service, 'sonder_le_service_local',
                        lambda service: (False, 'Rien n’écoute.'))

    etape = _verdict(tunnel_service.diagnostiquer_hote(regle), 'Service local')

    assert '9000' not in etape['action'], 'aucun port ne doit etre invente'
    assert 'Lancez le service attendu' in etape['action']


@pytest.mark.django_db
def test_une_ecriture_equivalente_ne_fait_pas_conseiller_un_changement(
        regle, monkeypatch):
    """« localhost:9000 » et « 127.0.0.1:9000 » sont le MEME service.
    Conseiller de remplacer l'un par l'autre ferait chercher un defaut qui
    n'existe pas -- le port est bon, c'est le service qui ne tourne pas."""
    from apps.websites import cloudflare_service
    from apps.websites.hote_de_l_erp import hote_de_l_erp

    regle.service = 'http://localhost:9000'
    regle.save()
    regle.tunnel.ingress_rules.create(hostname=hote_de_l_erp(),
                                      service='http://127.0.0.1:9000',
                                      order=9, is_active=True)
    monkeypatch.setattr(cloudflare_service, 'fetch_cf_tunnels',
                        lambda c: {'success': True, 'tunnels': [
                            {'id': regle.tunnel.tunnel_id, 'name': 'T',
                             'status': 'healthy', 'connections': [{}]}]})
    monkeypatch.setattr(cloudflare_service, 'fetch_tunnel_ingress',
                        lambda c, t: {'success': True, 'ingress': [
                            {'hostname': regle.hostname,
                             'service': regle.service}]})
    monkeypatch.setattr(tunnel_service, 'sonder_le_service_local',
                        lambda service: (False, 'Rien n’écoute.'))

    etape = _verdict(tunnel_service.diagnostiquer_hote(regle), 'Service local')

    assert 'modifiez cette règle' not in etape['action'].lower()
    assert 'Lancez le service attendu' in etape['action']


# ═══ 8. UNE ROUTE PUBLIÉE QUE LE CONNECTEUR NE LIT PAS ══════════════════════
#
# Un connecteur lance avec un `config.yml` local IGNORE entierement la
# configuration distante : Orion peut y publier vingt noms, le connecteur ne
# servira que ceux de son fichier.
#
# LE CAS MESURE, de bout en bout, sur les cinq noms du tunnel :
#   login.elysiums.fr  -> 302 (repond)
#   orion.elysiums.fr  -> 530
#   siecle.elysiums.fr -> 530
#   lunea.elysiums.fr  -> 530
#   siecle.shop        -> 530   (= erreur 1033)
# La configuration DISTANTE les contenait tous les cinq, et l'etape
# « Route distante » etait VERTE. Le diagnostic validait le maillon qui ne
# compte pas, et renvoyait chercher ailleurs.

def _tunnel_sain(monkeypatch, regle, source):
    from apps.websites import cloudflare_service

    monkeypatch.setattr(cloudflare_service, 'fetch_cf_tunnels',
                        lambda c: {'success': True, 'tunnels': [
                            {'id': regle.tunnel.tunnel_id, 'name': 'T',
                             'status': 'healthy', 'connections': [{}]}]})
    monkeypatch.setattr(cloudflare_service, 'fetch_tunnel_ingress',
                        lambda c, t: {'success': True, 'source': source,
                                      'ingress': [
                                          {'hostname': regle.hostname,
                                           'service': regle.service}]})


@pytest.mark.django_db
def test_une_configuration_locale_degrade_la_route_publiee(regle, monkeypatch):
    """LE DEFAUT MESURE. La route EXISTE chez Cloudflare -- et n'est pas
    appliquee. Un vert ici fait chercher la panne partout ailleurs."""
    _tunnel_sain(monkeypatch, regle, 'local')

    route = _verdict(tunnel_service.diagnostiquer_hote(regle),
                     'Route distante')

    assert route['etat'] == 'attention'
    assert 'LOCALE' in route['detail']
    assert 'config.yml' in route['detail']
    assert "n'est pas appliquée" in route['detail']
    assert 'token-file' in route['action']


@pytest.mark.django_db
def test_une_configuration_distante_reste_au_vert(regle, monkeypatch):
    """LA NON-REGRESSION : quand le connecteur suit bien la configuration
    distante, une route publiee est une route appliquee."""
    _tunnel_sain(monkeypatch, regle, 'cloudflare')

    route = _verdict(tunnel_service.diagnostiquer_hote(regle),
                     'Route distante')

    assert route['etat'] == 'ok'
    assert 'LOCALE' not in route['detail']


@pytest.mark.django_db
def test_une_source_inconnue_ne_fait_pas_crier_au_loup(regle, monkeypatch):
    """Cloudflare peut ne rien dire de la source. Supposer « local » ferait
    avertir a tort sur toutes les installations saines."""
    _tunnel_sain(monkeypatch, regle, '')

    route = _verdict(tunnel_service.diagnostiquer_hote(regle),
                     'Route distante')

    assert route['etat'] == 'ok'


def test_la_source_est_transmise_et_non_jetee(monkeypatch):
    """LE CHAMP VENAIT DEJA DANS LA REPONSE. `fetch_tunnel_ingress` lisait
    la meme charge que `lire_configuration` et jetait `source` : la
    condition du diagnostic aurait ete muette pour toujours."""
    import requests

    from apps.websites.cloudflare_service import fetch_tunnel_ingress

    class Rep:
        status_code = 200

        def json(self):
            return {'success': True, 'result': {
                'source': 'local',
                'config': {'ingress': [
                    {'hostname': 'siecle.shop',
                     'service': 'http://127.0.0.1:9000'},
                    {'service': 'http_status:404'}]}}}

    monkeypatch.setattr(requests, 'get', lambda *a, **k: Rep())

    class Compte:
        account_id = 'abc'
        api_token = 'jeton'

    lecture = fetch_tunnel_ingress(Compte(), 'uuid')

    assert lecture['source'] == 'local'
    assert len(lecture['ingress']) == 1, 'le catch-all reste ignore'
