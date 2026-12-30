"""Le tunnel qui porte le trafic, enfin dans le diagnostic.

CE QUI MANQUAIT

`apps/domain_diagnostics` vérifiait la zone, l'enregistrement DNS, le mode
SSL, la réponse HTTP et nginx. Vérifié sur tout le module : ZÉRO occurrence
du mot « tunnel ». Or sur cette installation nginx n'est pas sur le chemin —
un tunnel cloudflared parle directement à gunicorn. Quand un site tombait,
les cinq contrôles passaient au vert et le diagnostic s'arrêtait exactement
avant la cause.

CE QUE CES TESTS NE FONT PAS

Ils n'appellent pas Cloudflare. Le client est remplacé par un double qui
rend les formes de réponse de l'API ; ce qu'on mesure est la LECTURE qu'en
fait le diagnostic, pas la joignabilité du réseau. Un test qui dépend d'un
tunnel réel échouerait le jour où il tombe — c'est-à-dire le jour où l'on a
le plus besoin de lui faire confiance.
"""
import pytest

from apps.domain_diagnostics import services
from apps.domain_diagnostics.cloudflare import CloudflareClient


# ─── Le lien entre un domaine et son tunnel ──────────────────────────────────

def test_l_identifiant_du_tunnel_se_lit_dans_le_cname():
    """C'est le SEUL lien entre un domaine et son tunnel : il n'existe nulle
    part ailleurs dans l'API."""
    lire = CloudflareClient.tunnel_id_depuis_cname
    assert lire('abc-123.cfargotunnel.com') == 'abc-123'
    assert lire('ABC-123.CFARGOTUNNEL.COM') == 'abc-123'
    assert lire('abc-123.cfargotunnel.com.') == 'abc-123'


def test_un_cname_ordinaire_ne_designe_aucun_tunnel():
    lire = CloudflareClient.tunnel_id_depuis_cname
    assert lire('siecle.elysiums.fr') is None
    assert lire('1.2.3.4') is None
    assert lire('') is None
    assert lire(None) is None


# ─── Le double du client ─────────────────────────────────────────────────────

class ClientFactice:
    """Rend les formes que l'API Cloudflare renvoie réellement."""

    def __init__(self, enregistrements=None, tunnel=None, connecteurs=None,
                 ingress=None, compte='compte-1'):
        self._enregistrements = enregistrements or []
        self._tunnel = tunnel
        self._connecteurs = connecteurs or []
        self._ingress = ingress or []
        self._compte = compte

    def get_zone_id(self, nom):
        return 'zone-1'

    def list_dns_records(self, zone_id, name=None, record_type=None):
        return self._enregistrements

    def premier_compte_id(self):
        return self._compte

    def get_tunnel(self, account_id, tunnel_id):
        return self._tunnel

    def list_tunnel_connections(self, account_id, tunnel_id):
        return self._connecteurs

    def get_tunnel_configuration(self, account_id, tunnel_id):
        return {'config': {'ingress': self._ingress}}

    # Ces deux-là sont de VRAIES méthodes du client, pas des inventions du
    # double : on exécute celles du dépôt. Les simuler reviendrait à
    # vérifier que le test est d'accord avec lui-même.
    regle_d_ingress = CloudflareClient.regle_d_ingress
    # `staticmethod(...)` est indispensable : recopiée telle quelle dans un
    # corps de classe, la fonction redeviendrait une méthode d'instance et
    # recevrait `self` comme premier argument.
    tunnel_id_depuis_cname = staticmethod(
        CloudflareClient.tunnel_id_depuis_cname)


CNAME_DE_TUNNEL = [{'type': 'CNAME', 'content': 'tun-42.cfargotunnel.com'}]
TUNNEL_SAIN = {'name': 'orion', 'status': 'healthy'}
UN_CONNECTEUR = [{'id': 'c1'}]


@pytest.fixture
def cible(db, company):
    from apps.domain_diagnostics.models import DomainDiagnosticTarget
    return DomainDiagnosticTarget.objects.create(
        company=company, domain='siecle.elysiums.fr')


def _executer(monkeypatch, cible, client):
    from apps.domain_diagnostics.models import DomainDiagnosticRun
    monkeypatch.setattr(services, 'CloudflareClient', lambda *a, **k: client)
    run = DomainDiagnosticRun.objects.create(
        company=cible.company, target=cible)
    resultat = services.check_cloudflare_tunnel(run)
    return run, resultat


def _types(run):
    return set(run.issues.values_list('issue_type', flat=True))


# ─── Les cas ─────────────────────────────────────────────────────────────────

@pytest.mark.django_db
def test_un_domaine_sans_tunnel_est_laisse_tranquille(monkeypatch, cible):
    """Le contrôle ne doit pas transformer une autre architecture en
    problème : sans CNAME cfargotunnel, il se retire sans rien dire."""
    run, resultat = _executer(monkeypatch, cible, ClientFactice(
        enregistrements=[{'type': 'A', 'content': '1.2.3.4'}]))
    assert resultat['skipped'] is True
    assert _types(run) == set()


@pytest.mark.django_db
def test_un_tunnel_supprime_puis_recree_laisse_un_cname_orphelin(
        monkeypatch, cible):
    """Un tunnel recréé change d'identifiant : l'ancien CNAME continue de
    résoudre et ne mène plus nulle part."""
    run, _ = _executer(monkeypatch, cible, ClientFactice(
        enregistrements=CNAME_DE_TUNNEL, tunnel=None))
    assert 'tunnel_introuvable' in _types(run)
    assert run.issues.get(issue_type='tunnel_introuvable').severity == 'critical'


@pytest.mark.django_db
def test_un_tunnel_jamais_connecte_se_distingue_d_une_panne(
        monkeypatch, cible):
    """« inactive » est une configuration jamais finie, « down » est une
    panne. La différence change ce qu'il faut aller faire."""
    run, _ = _executer(monkeypatch, cible, ClientFactice(
        enregistrements=CNAME_DE_TUNNEL,
        tunnel={'name': 'orion', 'status': 'inactive'},
        ingress=[{'hostname': 'siecle.elysiums.fr', 'service': 'http://127.0.0.1:9000'}]))
    probleme = run.issues.get(issue_type='tunnel_hors_service')
    assert 'jamais' in probleme.description.lower()
    assert probleme.severity == 'critical'


@pytest.mark.django_db
def test_un_tunnel_sans_connecteur_est_hors_service(monkeypatch, cible):
    """Cloudflare reçoit les requêtes et n'a personne à qui les passer :
    c'est l'erreur 1033 que voit le visiteur. L'état annoncé peut rester
    « healthy » un moment après la chute du dernier connecteur, d'où le
    comptage."""
    run, resultat = _executer(monkeypatch, cible, ClientFactice(
        enregistrements=CNAME_DE_TUNNEL, tunnel=TUNNEL_SAIN, connecteurs=[],
        ingress=[{'hostname': 'siecle.elysiums.fr', 'service': 'http://127.0.0.1:9000'}]))
    assert 'tunnel_hors_service' in _types(run)
    assert resultat['connecteurs'] == 0


@pytest.mark.django_db
def test_un_tunnel_degrade_avertit_sans_alarmer(monkeypatch, cible):
    run, _ = _executer(monkeypatch, cible, ClientFactice(
        enregistrements=CNAME_DE_TUNNEL,
        tunnel={'name': 'orion', 'status': 'degraded'},
        connecteurs=UN_CONNECTEUR,
        ingress=[{'hostname': 'siecle.elysiums.fr', 'service': 'http://127.0.0.1:9000'}]))
    assert run.issues.get(issue_type='tunnel_degrade').severity == 'warning'


@pytest.mark.django_db
def test_un_tunnel_vert_sans_regle_pour_ce_domaine(monkeypatch, cible):
    """Le cas qui ressemble le plus à « le DNS est bon et le site ne répond
    pas » : tout est vert, et la requête tombe sur l'attrape-tout."""
    run, _ = _executer(monkeypatch, cible, ClientFactice(
        enregistrements=CNAME_DE_TUNNEL, tunnel=TUNNEL_SAIN,
        connecteurs=UN_CONNECTEUR,
        ingress=[{'hostname': 'autre.elysiums.fr', 'service': 'http://127.0.0.1:9000'},
                 {'service': 'http_status:404'}]))
    assert 'tunnel_ingress_manquant' in _types(run)


@pytest.mark.django_db
def test_l_attrape_tout_ne_compte_pas_comme_une_regle(monkeypatch, cible):
    """La dernière règle d'un tunnel n'a pas de nom d'hôte et prend tout ce
    qui reste. La rendre comme « la règle de ce domaine » ferait croire que
    le domaine est configuré alors qu'il ne l'est pas."""
    run, resultat = _executer(monkeypatch, cible, ClientFactice(
        enregistrements=CNAME_DE_TUNNEL, tunnel=TUNNEL_SAIN,
        connecteurs=UN_CONNECTEUR,
        ingress=[{'service': 'http_status:404'}]))
    assert 'tunnel_ingress_manquant' in _types(run)
    assert resultat['service'] == ''


@pytest.mark.django_db
def test_une_regle_joker_couvre_bien_le_sous_domaine(monkeypatch, cible):
    run, resultat = _executer(monkeypatch, cible, ClientFactice(
        enregistrements=CNAME_DE_TUNNEL, tunnel=TUNNEL_SAIN,
        connecteurs=UN_CONNECTEUR,
        ingress=[{'hostname': '*.elysiums.fr', 'service': 'http://127.0.0.1:9000'}]))
    assert 'tunnel_ingress_manquant' not in _types(run)
    assert resultat['service'] == 'http://127.0.0.1:9000'


@pytest.mark.django_db
def test_une_regle_reprise_d_un_autre_site_est_signalee(monkeypatch, cible):
    """Même nom d'hôte, mauvais service : le domaine résout, le tunnel est
    vert, et la page ne vient pas du bon endroit."""
    cible.expected_tunnel_service = 'http://127.0.0.1:9000'
    cible.save()
    run, _ = _executer(monkeypatch, cible, ClientFactice(
        enregistrements=CNAME_DE_TUNNEL, tunnel=TUNNEL_SAIN,
        connecteurs=UN_CONNECTEUR,
        ingress=[{'hostname': 'siecle.elysiums.fr', 'service': 'http://127.0.0.1:5173'}]))
    probleme = run.issues.get(issue_type='tunnel_ingress_inattendu')
    assert '5173' in probleme.description and '9000' in probleme.description


@pytest.mark.django_db
def test_sans_service_attendu_on_rapporte_sans_juger(monkeypatch, cible):
    """Le champ est vide par défaut. Inventer une valeur attendue
    produirait un avertissement sur toutes les installations existantes dès
    la première exécution."""
    assert cible.expected_tunnel_service == ''
    run, resultat = _executer(monkeypatch, cible, ClientFactice(
        enregistrements=CNAME_DE_TUNNEL, tunnel=TUNNEL_SAIN,
        connecteurs=UN_CONNECTEUR,
        ingress=[{'hostname': 'siecle.elysiums.fr', 'service': 'http://127.0.0.1:5173'}]))
    assert 'tunnel_ingress_inattendu' not in _types(run)
    assert resultat['service'] == 'http://127.0.0.1:5173'


@pytest.mark.django_db
def test_tout_va_bien_ne_cree_aucun_probleme(monkeypatch, cible):
    cible.expected_tunnel_service = 'http://127.0.0.1:9000'
    cible.save()
    run, resultat = _executer(monkeypatch, cible, ClientFactice(
        enregistrements=CNAME_DE_TUNNEL, tunnel=TUNNEL_SAIN,
        connecteurs=UN_CONNECTEUR,
        ingress=[{'hostname': 'siecle.elysiums.fr', 'service': 'http://127.0.0.1:9000'}]))
    assert _types(run) == set()
    assert resultat['ok'] is True


@pytest.mark.django_db
def test_un_jeton_sans_droit_sur_les_tunnels_le_dit(monkeypatch, cible):
    """Lire un tunnel demande « Cloudflare Tunnel: Read » au niveau du
    COMPTE, pas de la zone. Sans cette précision, un défaut de droits
    ressemble à « aucun tunnel »."""
    client = ClientFactice(enregistrements=CNAME_DE_TUNNEL, compte=None)
    run, _ = _executer(monkeypatch, cible, client)
    probleme = run.issues.get(issue_type='tunnel_non_verifie')
    assert 'Tunnel: Read' in probleme.description
    assert probleme.severity == 'warning'


# ─── La place du contrôle dans l'enchaînement ────────────────────────────────

def test_le_tunnel_est_verifie_avant_le_http():
    """Quand le tunnel est à terre, le HTTP échoue forcément. Lire « erreur
    HTTP » puis « tunnel hors service » laisse croire à deux problèmes ;
    dans cet ordre, la cause se lit avant sa conséquence.
    """
    import inspect

    source = inspect.getsource(services.run_domain_diagnostic)
    assert source.index('check_cloudflare_tunnel') < source.index('check_http(')


# ─── L'affichage ─────────────────────────────────────────────────────────────

@pytest.mark.django_db
def test_l_ecran_montre_vers_quoi_le_domaine_mene(company):
    """La question qu'on se pose devant un site qui ne répond pas tient en
    trois lignes : le tunnel est-il debout, combien de connecteurs lui
    restent, et vers quel service CE domaine est routé. Elles étaient
    noyées dans le bloc de résultat brut.
    """
    from django.template.loader import render_to_string
    from apps.domain_diagnostics.models import (DomainDiagnosticRun,
                                                DomainDiagnosticTarget)

    cible = DomainDiagnosticTarget.objects.create(
        company=company, domain='siecle.elysiums.fr')
    run = DomainDiagnosticRun.objects.create(
        company=company, target=cible, status='ok',
        raw_results={'cloudflare_tunnel': {
            'skipped': False, 'tunnel_id': 'tun-42', 'nom': 'orion',
            'etat': 'healthy', 'connecteurs': 2,
            'service': 'http://127.0.0.1:9000', 'error': ''}})

    rendu = render_to_string('domain_diagnostics/scan_result.html',
                             {'run': run, 'issues': []})
    assert 'Tunnel Cloudflare' in rendu
    assert 'orion' in rendu and 'tun-42' in rendu
    assert 'En service' in rendu
    assert '2 connecteurs actifs' in rendu
    assert 'http://127.0.0.1:9000' in rendu


@pytest.mark.django_db
def test_l_ecran_se_tait_pour_un_domaine_sans_tunnel(company):
    """Un domaine servi autrement ne doit pas afficher un panneau vide."""
    from django.template.loader import render_to_string
    from apps.domain_diagnostics.models import (DomainDiagnosticRun,
                                                DomainDiagnosticTarget)

    cible = DomainDiagnosticTarget.objects.create(
        company=company, domain='direct.elysiums.fr')
    run = DomainDiagnosticRun.objects.create(
        company=company, target=cible, status='ok',
        raw_results={'cloudflare_tunnel': {'skipped': True}})

    rendu = render_to_string('domain_diagnostics/scan_result.html',
                             {'run': run, 'issues': []})
    assert 'Tunnel Cloudflare' not in rendu


def test_le_champ_du_service_attendu_est_bien_a_l_ecran():
    """Le gabarit du formulaire nomme ses champs UN PAR UN.

    Un champ ajouté au formulaire et oublié dans le gabarit n'apparaît
    jamais, sans la moindre erreur pour le signaler : le réglage existe en
    base, le diagnostic le lit, et personne ne peut le saisir.
    """
    import io as _io

    from apps.domain_diagnostics.forms import DomainDiagnosticTargetForm

    assert 'expected_tunnel_service' in DomainDiagnosticTargetForm.Meta.fields
    gabarit = _io.open(
        'apps/domain_diagnostics/templates/domain_diagnostics/domain_form.html',
        encoding='utf-8').read()
    assert '{{ form.expected_tunnel_service }}' in gabarit
