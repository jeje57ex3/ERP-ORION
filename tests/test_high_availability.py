"""
tests/test_high_availability.py — Module Haute Disponibilité Orion ERP
"""
import pytest
from django.utils import timezone
from django.test import RequestFactory

from apps.high_availability.models import (
    OrionHANode,
    OrionHASettings,
    OrionHAClusterLock,
    OrionHAFailoverEvent,
)
from apps.high_availability import services
from apps.high_availability.failover import (
    FailoverTrafficError,
    _hote_du_noeud,
    run_manual_failover_to_node,
    validate_failover_target,
)
from apps.high_availability.automatic import check_and_run_automatic_failover
from apps.high_availability.forms import OrionHASettingsForm, OrionHANodeForm

pytestmark = pytest.mark.django_db


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def _identite_isolee(settings, tmp_path):
    """Un fichier d'identité NEUF pour chaque test de ce module.

    POURQUOI C'EST NÉCESSAIRE ICI, ET SEULEMENT ICI.

    L'identité locale vit dans un fichier — elle ne peut pas vivre en base,
    qui est répliquée entre les serveurs d'une grappe. Le réglage de
    `testing.py` en désigne un seul pour toute la suite, ce qui convient
    partout ailleurs : une identité est censée être stable.

    Mais ces tests-ci la CHANGENT : ils renomment le serveur, posent son
    rang, en font tantôt l'actif tantôt le passif. Avec un fichier partagé,
    chacun laisse sa valeur au suivant, et l'on obtient des tests qui ne
    passent que dans un certain ordre — le défaut que conftest.py décrit pour
    SetupRequiredMiddleware, reproduit un cran plus loin.

    Le fichier étant neuf, la première lecture le crée depuis
    `ORION_NODE_ID` : un test peut donc poser cette valeur et obtenir
    l'identité correspondante, comme avant.
    """
    settings.ORION_HA_IDENTITE_FICHIER = str(tmp_path / 'orion-node.json')
    return settings


@pytest.fixture
def primary_node(db):
    return OrionHANode.objects.create(
        node_id='orion-primary',
        name='Orion Principal',
        role='primary',
        priority=1,
        status='active',
        is_current_active=True,
        is_failover_target=False,
        is_enabled=True,
    )


@pytest.fixture
def secondary_1(db):
    return OrionHANode.objects.create(
        node_id='orion-secondary-1',
        name='Orion Secondaire 1',
        role='secondary',
        priority=2,
        status='healthy',
        is_current_active=False,
        is_failover_target=True,
        is_enabled=True,
    )


@pytest.fixture
def secondary_2(db):
    return OrionHANode.objects.create(
        node_id='orion-secondary-2',
        name='Orion Secondaire 2',
        role='secondary',
        priority=3,
        status='healthy',
        is_current_active=False,
        is_failover_target=True,
        is_enabled=True,
    )


@pytest.fixture
def ha_settings(db):
    return OrionHASettings.get_solo()


@pytest.fixture
def cluster_lock(db):
    return OrionHAClusterLock.get_lock()


# ── OrionHANode — modèle ──────────────────────────────────────────────────────

def test_node_str(primary_node):
    assert 'orion-primary' in str(primary_node)
    assert 'Orion Principal' in str(primary_node)


def test_node_heartbeat_age_none_when_no_heartbeat(primary_node):
    assert primary_node.heartbeat_age_seconds is None


def test_node_is_stale_when_no_heartbeat(primary_node):
    assert primary_node.is_stale is True


def test_node_is_not_stale_with_fresh_heartbeat(primary_node):
    primary_node.last_heartbeat_at = timezone.now()
    primary_node.save()
    assert primary_node.is_stale is False


def test_node_is_stale_with_old_heartbeat(primary_node):
    from datetime import timedelta
    primary_node.last_heartbeat_at = timezone.now() - timedelta(seconds=200)
    primary_node.save()
    assert primary_node.is_stale is True


def test_secondary_can_be_failover_target(secondary_1):
    assert secondary_1.can_be_failover_target is True


def test_primary_cannot_be_failover_target(primary_node):
    assert primary_node.can_be_failover_target is False


def test_disabled_node_cannot_be_failover_target(secondary_1):
    secondary_1.is_enabled = False
    secondary_1.save()
    assert secondary_1.can_be_failover_target is False


def test_down_node_cannot_be_failover_target(secondary_1):
    secondary_1.status = 'down'
    secondary_1.save()
    assert secondary_1.can_be_failover_target is False


# ── OrionHASettings — singleton ───────────────────────────────────────────────

def test_ha_settings_singleton(db):
    s1 = OrionHASettings.get_solo()
    s2 = OrionHASettings.get_solo()
    assert s1.pk == s2.pk == 1


def test_ha_settings_defaults(ha_settings):
    assert ha_settings.failover_enabled is True
    assert ha_settings.automatic_failover_enabled is False
    assert ha_settings.require_manual_confirmation is True
    assert ha_settings.split_brain_protection_enabled is True
    assert ha_settings.failover_after_seconds == 120
    assert ha_settings.max_allowed_replication_lag_seconds == 10


# ── OrionHAClusterLock — singleton ───────────────────────────────────────────

def test_cluster_lock_singleton(db):
    l1 = OrionHAClusterLock.get_lock()
    l2 = OrionHAClusterLock.get_lock()
    assert l1.pk == l2.pk == 1


def test_cluster_lock_default_node(cluster_lock):
    assert cluster_lock.active_node_id == 'orion-primary'


# ── La fiche de CE serveur, creee par la page ────────────────────────────────
# `seed_default_ha_nodes` creait TROIS serveurs aux identifiants figes, dont
# deux n'existaient pas, et posait le verrou de grappe sur « orion-primary »
# quel que soit l'identifiant reel de la machine -- ce qui faisait refuser
# toutes ses ecritures a tout serveur portant un autre identifiant. Remplacee
# par `liaison.assurer_fiche_locale`, qui ne cree que la fiche de la machine
# sur laquelle on se trouve.

def test_la_fiche_locale_est_creee_pour_CE_serveur(db):
    from apps.high_availability import identite, liaison

    node, cree = liaison.assurer_fiche_locale(adresse='serveur1.exemple.fr')
    assert cree is True
    assert node.node_id == identite.identifiant_local()
    assert node.base_url == 'https://serveur1.exemple.fr'
    assert OrionHANode.objects.count() == 1, (
        'une seule fiche : celle de cette machine, et aucune fiction'
    )


def test_la_fiche_locale_prend_la_main_si_personne_ne_l_a(db):
    from apps.high_availability import liaison

    node, _ = liaison.assurer_fiche_locale(adresse='serveur1.exemple.fr')
    assert node.is_current_active is True
    assert OrionHAClusterLock.get_lock().active_node_id == node.node_id


def test_la_fiche_locale_ne_prend_pas_la_main_a_un_autre(db, secondary_1):
    """REGRESSION QUI COUTAIT UN SERVEUR MUET.

    `ha_seed` posait le verrou sur « orion-primary » sans regarder qui etait
    actif. Afficher une page ne doit pas deplacer la main.
    """
    from apps.high_availability import liaison

    secondary_1.is_current_active = True
    secondary_1.save()

    node, _ = liaison.assurer_fiche_locale(adresse='serveur1.exemple.fr')
    assert node.is_current_active is False
    secondary_1.refresh_from_db()
    assert secondary_1.is_current_active is True


def test_la_fiche_locale_est_idempotente(db):
    from apps.high_availability import liaison

    liaison.assurer_fiche_locale(adresse='serveur1.exemple.fr')
    node, cree = liaison.assurer_fiche_locale(adresse='serveur1.exemple.fr')
    assert cree is False
    assert OrionHANode.objects.count() == 1


def test_la_fiche_locale_corrige_une_adresse_changee(db):
    from apps.high_availability import liaison

    liaison.assurer_fiche_locale(adresse='ancien.exemple.fr')
    node, _ = liaison.assurer_fiche_locale(adresse='nouveau.exemple.fr')
    assert node.base_url == 'https://nouveau.exemple.fr'


# ── Services — get_active_node ───────────────────────────────────────────────

def test_get_active_node_returns_primary(primary_node, secondary_1):
    active = services.get_active_node()
    assert active.node_id == 'orion-primary'


def test_get_active_node_none_when_no_active(db):
    OrionHANode.objects.create(
        node_id='orion-primary', name='P', role='primary',
        priority=1, is_current_active=False, is_enabled=True,
    )
    assert services.get_active_node() is None


# ── Services — count_healthy_secondaries ─────────────────────────────────────

def test_count_healthy_secondaries(primary_node, secondary_1, secondary_2):
    assert services.count_healthy_secondaries() == 2


def test_count_healthy_excludes_down(primary_node, secondary_1, secondary_2):
    secondary_2.status = 'down'
    secondary_2.save()
    assert services.count_healthy_secondaries() == 1


def test_count_healthy_excludes_disabled(primary_node, secondary_1, secondary_2):
    secondary_1.is_enabled = False
    secondary_1.save()
    secondary_2.is_enabled = False
    secondary_2.save()
    assert services.count_healthy_secondaries() == 0


# ── Services — select_best_failover_target ───────────────────────────────────

def test_select_best_returns_preferred(primary_node, secondary_1, secondary_2, ha_settings):
    ha_settings.preferred_secondary_node = secondary_1
    ha_settings.save()
    target = services.select_best_failover_target()
    assert target.node_id == 'orion-secondary-1'


def test_select_best_skips_preferred_if_down(primary_node, secondary_1, secondary_2, ha_settings):
    ha_settings.preferred_secondary_node = secondary_1
    ha_settings.save()
    secondary_1.status = 'down'
    secondary_1.save()
    target = services.select_best_failover_target()
    assert target.node_id == 'orion-secondary-2'


def test_select_best_skips_high_lag(primary_node, secondary_1, secondary_2, ha_settings):
    ha_settings.preferred_secondary_node = secondary_1
    ha_settings.max_allowed_replication_lag_seconds = 10
    ha_settings.save()
    secondary_1.replication_lag_seconds = 60
    secondary_1.save()
    target = services.select_best_failover_target()
    assert target.node_id == 'orion-secondary-2'


def test_select_best_returns_none_when_all_down(primary_node, secondary_1, secondary_2):
    secondary_1.status = 'down'
    secondary_1.save()
    secondary_2.status = 'down'
    secondary_2.save()
    assert services.select_best_failover_target() is None


# ── Services — set_active_node ────────────────────────────────────────────────

def test_set_active_node_switches_lock(primary_node, secondary_1, cluster_lock):
    services.set_active_node(secondary_1, lock_token='tok123')
    secondary_1.refresh_from_db()
    primary_node.refresh_from_db()
    lock = OrionHAClusterLock.get_lock()
    assert secondary_1.is_current_active is True
    assert primary_node.is_current_active is False
    assert lock.active_node_id == 'orion-secondary-1'
    assert lock.lock_token == 'tok123'


# ── Failover — validate_failover_target ──────────────────────────────────────

def test_validate_target_raises_when_failover_disabled(secondary_1, ha_settings):
    ha_settings.failover_enabled = False
    ha_settings.save()
    with pytest.raises(RuntimeError, match='désactivé'):
        validate_failover_target(secondary_1)


def test_validate_target_raises_when_not_secondary(primary_node, ha_settings):
    with pytest.raises(RuntimeError, match='secondaire'):
        validate_failover_target(primary_node)


def test_validate_target_raises_when_not_failover_target(secondary_1, ha_settings):
    secondary_1.is_failover_target = False
    secondary_1.save()
    with pytest.raises(RuntimeError, match='autorisé'):
        validate_failover_target(secondary_1)


def test_validate_target_raises_when_lag_too_high(secondary_1, ha_settings):
    ha_settings.max_allowed_replication_lag_seconds = 5
    ha_settings.save()
    secondary_1.replication_lag_seconds = 30
    secondary_1.save()
    with pytest.raises(RuntimeError, match='retard'):
        validate_failover_target(secondary_1)


def test_validate_target_passes_for_healthy_secondary(secondary_1, ha_settings):
    assert validate_failover_target(secondary_1) is True


# ── Failover — run_manual_failover_to_node ───────────────────────────────────

def test_run_failover_creates_event(primary_node, secondary_1, ha_settings, superuser):
    event = run_manual_failover_to_node(
        target_node=secondary_1,
        started_by=superuser,
        reason='Test bascule',
    )
    assert event.status == 'success'
    assert event.to_node == secondary_1
    assert event.from_node == primary_node
    assert event.started_by == superuser


def test_run_failover_switches_active_node(primary_node, secondary_1, ha_settings):
    run_manual_failover_to_node(target_node=secondary_1, reason='Test')
    secondary_1.refresh_from_db()
    assert secondary_1.is_current_active is True


def test_run_failover_fails_on_disabled_target(primary_node, secondary_1, ha_settings):
    secondary_1.is_enabled = False
    secondary_1.save()
    # L'evenement d'echec est desormais enregistre : la bascule n'est plus
    # englobee dans une transaction atomique qui le perdait au rollback.
    with pytest.raises(RuntimeError):
        run_manual_failover_to_node(target_node=secondary_1, reason='Test')


# ── Automatic failover ────────────────────────────────────────────────────────

def test_automatic_failover_skipped_when_disabled(primary_node, ha_settings):
    ha_settings.failover_enabled = False
    ha_settings.save()
    result = check_and_run_automatic_failover()
    assert result['skipped'] is True


def test_automatic_failover_skipped_when_auto_disabled(primary_node, ha_settings):
    ha_settings.automatic_failover_enabled = False
    ha_settings.save()
    result = check_and_run_automatic_failover()
    assert result['skipped'] is True


def test_automatic_failover_skipped_when_manual_confirmation(primary_node, ha_settings):
    ha_settings.automatic_failover_enabled = True
    ha_settings.require_manual_confirmation = True
    ha_settings.save()
    result = check_and_run_automatic_failover()
    assert result['skipped'] is True


def test_automatic_failover_skipped_when_active_healthy(primary_node, ha_settings):
    ha_settings.automatic_failover_enabled = True
    ha_settings.require_manual_confirmation = False
    ha_settings.save()
    primary_node.last_heartbeat_at = timezone.now()
    primary_node.status = 'active'
    primary_node.save()
    result = check_and_run_automatic_failover()
    assert result['skipped'] is True


# ── Forms — OrionHASettingsForm ───────────────────────────────────────────────

def test_settings_form_valid(ha_settings):
    data = {
        'failover_enabled': True,
        'automatic_failover_enabled': False,
        'require_manual_confirmation': True,
        'failover_after_seconds': 120,
        'max_allowed_replication_lag_seconds': 10,
        'minimum_healthy_secondaries': 1,
        'allow_failover_to_secondary_2': True,
        'failback_policy': 'manual',
        'failback_min_stable_seconds': 300,
        'media_sync_enabled': True,
        'database_replication_check_enabled': True,
        'cloudflare_failover_enabled': False,
        'cloudflare_record_name': 'erp',
        'notify_admins': True,
        'split_brain_protection_enabled': True,
        'maintenance_mode_enabled': False,
    }
    form = OrionHASettingsForm(data=data, instance=ha_settings)
    assert form.is_valid(), form.errors


def test_settings_form_rejects_auto_with_manual_confirmation(ha_settings):
    data = {
        'failover_enabled': True,
        'automatic_failover_enabled': True,
        'require_manual_confirmation': True,
        'failover_after_seconds': 120,
        'max_allowed_replication_lag_seconds': 10,
        'minimum_healthy_secondaries': 1,
        'allow_failover_to_secondary_2': True,
        'failback_policy': 'manual',
        'failback_min_stable_seconds': 300,
        'media_sync_enabled': True,
        'database_replication_check_enabled': True,
        'cloudflare_failover_enabled': False,
        'cloudflare_record_name': 'erp',
        'notify_admins': True,
        'split_brain_protection_enabled': True,
        'maintenance_mode_enabled': False,
    }
    form = OrionHASettingsForm(data=data, instance=ha_settings)
    assert not form.is_valid()
    assert 'automatique' in str(form.errors).lower() or '__all__' in form.errors


def test_settings_form_rejects_failover_under_60s(ha_settings):
    data = {
        'failover_enabled': True,
        'automatic_failover_enabled': False,
        'require_manual_confirmation': True,
        'failover_after_seconds': 30,
        'max_allowed_replication_lag_seconds': 10,
        'minimum_healthy_secondaries': 1,
        'allow_failover_to_secondary_2': True,
        'failback_policy': 'manual',
        'failback_min_stable_seconds': 300,
        'media_sync_enabled': True,
        'database_replication_check_enabled': True,
        'cloudflare_failover_enabled': False,
        'cloudflare_record_name': 'erp',
        'notify_admins': True,
        'split_brain_protection_enabled': True,
        'maintenance_mode_enabled': False,
    }
    form = OrionHASettingsForm(data=data, instance=ha_settings)
    assert not form.is_valid()


# ── Forms — OrionHANodeForm ───────────────────────────────────────────────────

def test_node_form_rejects_active_node_without_primary_role(primary_node):
    """Le rang n'est plus lie au role, mais l'actif doit porter le role principal."""
    data = {
        'node_id': 'orion-primary',
        'name': 'Principal',
        'role': 'secondary',
        'status': 'active',
        'priority': 1,
        'is_enabled': True,
        'is_current_active': True,
        'is_failover_target': False,
        'allow_auto_failover': False,
    }
    form = OrionHANodeForm(data=data, instance=primary_node)
    assert not form.is_valid()


def test_node_form_accepts_demoted_primary_keeping_its_rank(primary_node):
    """Cas normal apres une bascule : rang 1 conserve, role secondaire.

    Les deux anciennes regles de couplage le rejetaient, rendant inediteable
    tout serveur ayant connu une bascule.
    """
    data = {
        'node_id': 'orion-primary',
        'name': 'Principal',
        'role': 'secondary',
        'status': 'passive',
        'priority': 1,
        'is_enabled': True,
        'is_current_active': False,
        'is_failover_target': True,
        'allow_auto_failover': True,
        'role_trafic': 'secours',
        'poids_repartition': 10,
    }
    form = OrionHANodeForm(data=data, instance=primary_node)
    assert form.is_valid(), form.errors


def test_node_form_rejects_duplicate_active(primary_node, secondary_1):
    data = {
        'node_id': 'orion-secondary-1',
        'name': 'Secondaire 1',
        'role': 'secondary',
        'status': 'healthy',
        'priority': 2,
        'is_enabled': True,
        'is_current_active': True,
        'is_failover_target': True,
        'allow_auto_failover': True,
    }
    form = OrionHANodeForm(data=data, instance=secondary_1)
    assert not form.is_valid()


# ── Views — permissions ───────────────────────────────────────────────────────

def test_settings_view_requires_superuser(client, staff_user, entreprise):
    """super_admin_required redirige, il ne renvoie pas 403.

    Le test affirmait un 403 que le decorateur n'a jamais produit : il
    redirige vers le tableau de bord avec un message, par choix
    d'ergonomie. On eprouve donc la propriete de securite -- la page
    n'est pas servie -- plutot qu'un code de statut imaginaire.
    """
    client.force_login(staff_user)
    response = client.get('/orion-admin/ha/settings/')
    assert response.status_code == 302
    assert '/orion-admin/ha/' not in response.url


def test_settings_view_accessible_to_superuser(client, superuser, entreprise):
    client.force_login(superuser)
    response = client.get('/orion-admin/ha/settings/')
    assert response.status_code == 200


def test_nodes_view_accessible_to_superuser(client, superuser, primary_node, entreprise):
    client.force_login(superuser)
    response = client.get('/orion-admin/ha/nodes/')
    assert response.status_code == 200


def test_failover_view_accessible_to_superuser(client, superuser, entreprise):
    client.force_login(superuser)
    response = client.get('/orion-admin/ha/failover/')
    assert response.status_code == 200


def test_events_view_accessible_to_superuser(client, superuser, entreprise):
    client.force_login(superuser)
    response = client.get('/orion-admin/ha/events/')
    assert response.status_code == 200


# ── Points d'entree entre serveurs ──────────────────────────────────────────
# La cle a quitte `ORION_HA_SECRET` dans le `.env` pour la base, ou elle est
# repliquee : la poser une fois la porte a toute la grappe.

def test_health_view_refuse_sans_cle(client, db):
    assert client.get('/ha/health/').status_code == 403


def test_health_view_accepte_la_cle_de_la_grappe(client, db):
    cle = OrionHASettings.get_solo().cle_grappe
    assert cle, 'la cle est posee des la premiere lecture, jamais laissee vide'
    reponse = client.get('/ha/health/', HTTP_X_ORION_HA_SECRET=cle)
    assert reponse.status_code == 200
    donnees = reponse.json()
    assert 'status' in donnees
    assert 'node_id' in donnees


def test_health_view_refuse_une_autre_cle(client, db):
    OrionHASettings.get_solo()
    reponse = client.get('/ha/health/', HTTP_X_ORION_HA_SECRET='pas-la-bonne')
    assert reponse.status_code == 403


def test_la_cle_est_reprise_de_l_ancien_env(db, settings):
    """REPRISE DE L'EXISTANT, et non une cle neuve.

    Sans cela, le deploiement de cette version posait une cle DIFFERENTE sur
    chaque serveur -- chacun appliquant ses migrations sur sa propre base
    avant que la replication ne les reconcilie. Les serveurs se refusaient
    alors mutuellement en 403, la surveillance voyait tout le monde hors
    ligne, et la bascule automatique se declenchait sur une grappe saine.
    """
    settings.ORION_HA_SECRET = 'ancien-secret-du-env'
    OrionHASettings.objects.all().delete()
    assert OrionHASettings.get_solo().cle_grappe == 'ancien-secret-du-env'


def test_change_me_n_est_pas_repris(db, settings):
    """« CHANGE_ME » faisait paraitre le module regle alors qu'il refusait
    tout. Une cle veritable est engendree a sa place."""
    settings.ORION_HA_SECRET = 'CHANGE_ME'
    OrionHASettings.objects.all().delete()
    cle = OrionHASettings.get_solo().cle_grappe
    assert cle and cle != 'CHANGE_ME'
    assert len(cle) >= 40


def test_la_cle_abregee_ne_divulgue_pas_la_cle(db):
    reglages = OrionHASettings.get_solo()
    abregee = reglages.cle_abregee
    assert abregee != reglages.cle_grappe
    assert reglages.cle_grappe not in abregee
    assert len(abregee) < 20


def test_regenerer_la_cle_la_change(db):
    reglages = OrionHASettings.get_solo()
    ancienne = reglages.cle_grappe
    nouvelle = reglages.regenerer_cle()
    assert nouvelle != ancienne
    assert reglages.cle_grappe_posee_le is not None


def test_public_health_view_no_auth(client, db):
    response = client.get('/ha/public-health/')
    assert response.status_code == 200
    data = response.json()
    assert 'status' in data
    assert 'role' in data


# ── Bascule : redirection du trafic par indirection DNS ──────────────────────
# Tous les domaines publics pointent par CNAME vers un seul nom d'indirection
# (actif.exemple.fr), lui-même pointé vers le sous-domaine du serveur actif.
# La bascule ne doit modifier QUE cet enregistrement.

class _FauxCloudflare:
    """Client Cloudflare en double, pour éprouver la bascule sans réseau."""

    def __init__(self, enregistrements=None, zone_nom='exemple.fr'):
        self.zone_nom = zone_nom
        self.patchs = []
        self.enregistrements = enregistrements if enregistrements is not None else [
            {'id': 'rec-actif', 'type': 'CNAME', 'name': 'actif.exemple.fr',
             'content': 'serveur1.exemple.fr', 'proxied': True},
        ]

    def get_zone(self, zone_id):
        return {'id': zone_id, 'name': self.zone_nom}

    def list_zones(self, name=None):
        return [{'id': 'zone-1', 'name': name}] if name == self.zone_nom else []

    def list_dns_records(self, zone_id, name=None, record_type=None):
        return [r for r in self.enregistrements if name is None or r['name'] == name]

    def patch_dns_record(self, zone_id, record_id, **payload):
        self.patchs.append((zone_id, record_id, payload))
        for r in self.enregistrements:
            if r['id'] == record_id:
                r.update(payload)
                return r
        return None


@pytest.fixture
def faux_cloudflare(monkeypatch):
    """Substitue le client Cloudflare, importé paresseusement par failover.py."""
    faux = _FauxCloudflare()
    monkeypatch.setattr(
        'apps.domain_diagnostics.cloudflare.CloudflareClient',
        lambda *a, **k: faux,
    )
    return faux


@pytest.fixture
def ha_cloudflare(ha_settings):
    ha_settings.cloudflare_failover_enabled = True
    ha_settings.cloudflare_zone_id = 'zone-1'
    ha_settings.cloudflare_record_name = 'actif'
    ha_settings.save()
    return ha_settings


@pytest.fixture
def secondary_avec_sous_domaine(secondary_1):
    secondary_1.base_url = 'https://serveur2.exemple.fr'
    secondary_1.save()
    return secondary_1


# ── _hote_du_noeud ───────────────────────────────────────────────────────────

@pytest.mark.parametrize('valeur,attendu', [
    ('https://serveur2.exemple.fr', 'serveur2.exemple.fr'),
    ('https://serveur2.exemple.fr/', 'serveur2.exemple.fr'),
    ('http://Serveur2.Exemple.FR:9000/ha/', 'serveur2.exemple.fr'),
    ('serveur2.exemple.fr', 'serveur2.exemple.fr'),
    ('', ''),
])
def test_hote_du_noeud_extrait_le_sous_domaine(valeur, attendu, secondary_1):
    secondary_1.base_url = valeur
    assert _hote_du_noeud(secondary_1) == attendu


# ── Repointage de l'indirection ──────────────────────────────────────────────

def test_bascule_repointe_l_indirection_vers_le_noeud_cible(
    primary_node, secondary_avec_sous_domaine, ha_cloudflare, faux_cloudflare,
):
    event = run_manual_failover_to_node(target_node=secondary_avec_sous_domaine)

    assert faux_cloudflare.patchs == [
        ('zone-1', 'rec-actif', {'content': 'serveur2.exemple.fr'}),
    ]
    dns = event.result_payload['dns']
    assert dns['changed'] is True
    assert dns['previous'] == 'serveur1.exemple.fr'
    assert dns['content'] == 'serveur2.exemple.fr'


def test_bascule_ne_modifie_pas_les_domaines_publics(
    primary_node, secondary_avec_sous_domaine, ha_cloudflare, monkeypatch,
):
    """Le gain du modèle d'indirection : un seul appel, quel que soit le parc."""
    faux = _FauxCloudflare(enregistrements=[
        {'id': 'rec-actif', 'type': 'CNAME', 'name': 'actif.exemple.fr',
         'content': 'serveur1.exemple.fr'},
        {'id': 'rec-erp', 'type': 'CNAME', 'name': 'erp.exemple.fr',
         'content': 'actif.exemple.fr'},
        {'id': 'rec-siecle', 'type': 'CNAME', 'name': 'siecle.exemple.fr',
         'content': 'actif.exemple.fr'},
        {'id': 'rec-client', 'type': 'CNAME', 'name': 'client-x.exemple.fr',
         'content': 'actif.exemple.fr'},
    ])
    monkeypatch.setattr(
        'apps.domain_diagnostics.cloudflare.CloudflareClient', lambda *a, **k: faux,
    )
    run_manual_failover_to_node(target_node=secondary_avec_sous_domaine)

    assert [p[1] for p in faux.patchs] == ['rec-actif']
    for rec in faux.enregistrements:
        if rec['id'] != 'rec-actif':
            assert rec['content'] == 'actif.exemple.fr'


def test_bascule_est_idempotente_si_deja_pointe(
    primary_node, secondary_avec_sous_domaine, ha_cloudflare, monkeypatch,
):
    faux = _FauxCloudflare(enregistrements=[
        {'id': 'rec-actif', 'type': 'CNAME', 'name': 'actif.exemple.fr',
         'content': 'serveur2.exemple.fr'},
    ])
    monkeypatch.setattr(
        'apps.domain_diagnostics.cloudflare.CloudflareClient', lambda *a, **k: faux,
    )
    event = run_manual_failover_to_node(target_node=secondary_avec_sous_domaine)

    assert faux.patchs == []
    assert event.result_payload['dns']['changed'] is False


def test_nom_complet_accepte_un_fqdn_sans_identifiant_de_zone(
    primary_node, secondary_avec_sous_domaine, ha_settings, faux_cloudflare,
):
    ha_settings.cloudflare_failover_enabled = True
    ha_settings.cloudflare_zone_id = ''
    ha_settings.cloudflare_record_name = 'actif.exemple.fr'
    ha_settings.save()

    run_manual_failover_to_node(target_node=secondary_avec_sous_domaine)
    assert faux_cloudflare.patchs[0][0] == 'zone-1'


def test_enregistrement_a_recoit_l_ip_publique(
    primary_node, secondary_1, ha_cloudflare, monkeypatch,
):
    """Sans tunnel devant, l'indirection est un A : un nom d'hôte n'y a pas sa place."""
    secondary_1.base_url = 'https://serveur2.exemple.fr'
    secondary_1.public_ip = '203.0.113.7'
    secondary_1.save()
    faux = _FauxCloudflare(enregistrements=[
        {'id': 'rec-actif', 'type': 'A', 'name': 'actif.exemple.fr',
         'content': '203.0.113.1'},
    ])
    monkeypatch.setattr(
        'apps.domain_diagnostics.cloudflare.CloudflareClient', lambda *a, **k: faux,
    )
    run_manual_failover_to_node(target_node=secondary_1)
    assert faux.patchs == [('zone-1', 'rec-actif', {'content': '203.0.113.7'})]


def test_cloudflare_desactive_laisse_la_bascule_passer(
    primary_node, secondary_1, ha_settings,
):
    event = run_manual_failover_to_node(target_node=secondary_1)
    assert event.status == 'success'
    assert event.result_payload['dns']['skipped'] is True


# ── Échecs de redirection : la bascule doit être refusée ─────────────────────

def test_bascule_refusee_si_noeud_sans_sous_domaine(
    primary_node, secondary_1, ha_cloudflare, faux_cloudflare,
):
    with pytest.raises(FailoverTrafficError, match="URL de base"):
        run_manual_failover_to_node(target_node=secondary_1)


def test_bascule_refuse_un_cname_sur_lui_meme(
    primary_node, secondary_1, ha_cloudflare, faux_cloudflare,
):
    secondary_1.base_url = 'https://actif.exemple.fr'
    secondary_1.save()
    with pytest.raises(FailoverTrafficError, match='lui-même'):
        run_manual_failover_to_node(target_node=secondary_1)


def test_bascule_refusee_si_enregistrement_absent(
    primary_node, secondary_avec_sous_domaine, ha_cloudflare, monkeypatch,
):
    faux = _FauxCloudflare(enregistrements=[])
    monkeypatch.setattr(
        'apps.domain_diagnostics.cloudflare.CloudflareClient', lambda *a, **k: faux,
    )
    with pytest.raises(FailoverTrafficError, match='Aucun enregistrement'):
        run_manual_failover_to_node(target_node=secondary_avec_sous_domaine)


def test_noeud_actif_inchange_quand_la_redirection_echoue(
    primary_node, secondary_1, ha_cloudflare, faux_cloudflare,
):
    """Propriété de sûreté : mieux vaut refuser que déclarer actif un nœud
    que personne ne joint. Les domaines pointent encore vers l'ancien."""
    with pytest.raises(FailoverTrafficError):
        run_manual_failover_to_node(target_node=secondary_1)

    primary_node.refresh_from_db()
    secondary_1.refresh_from_db()
    assert primary_node.is_current_active is True
    assert secondary_1.is_current_active is False


def test_echec_de_redirection_est_journalise(
    primary_node, secondary_1, ha_cloudflare, faux_cloudflare,
):
    """Possible seulement depuis que la trace est écrite hors transaction
    englobante : l'ancienne version la perdait au rollback."""
    with pytest.raises(FailoverTrafficError):
        run_manual_failover_to_node(target_node=secondary_1, reason='Test trace')

    event = OrionHAFailoverEvent.objects.latest('started_at')
    assert event.status == 'failed'
    assert event.to_node == secondary_1
    assert event.from_node == primary_node
    assert 'URL de base' in event.error_message
    assert event.steps == [
        'Validation du serveur cible',
        'Promotion base de données',
        'Redirection du trafic (DNS Cloudflare)',
    ]


def test_type_evenement_est_personnalisable(primary_node, secondary_1, ha_settings):
    """La bascule automatique doit pouvoir se distinguer d'une bascule manuelle."""
    event = run_manual_failover_to_node(
        target_node=secondary_1, event_type='automatic_failover',
    )
    assert event.event_type == 'automatic_failover'


# ── Préséance et retour de main ──────────────────────────────────────────────
# Le rang de préséance (priority) est indépendant du rôle courant : le rôle se
# déplace à chaque bascule, le rang est une décision d'exploitation.

from datetime import timedelta

from apps.high_availability.takeover import (
    evaluate_returning_node,
    precedence_order,
    preferred_primary,
    run_failback_to_node,
)


def _rendre_revenant(node, stable_depuis=3600, read_only=True):
    """Place un serveur dans l'état d'un revenant en bon état et stable."""
    node.status = 'healthy'
    node.healthy_since = timezone.now() - timedelta(seconds=stable_depuis)
    node.last_health_payload = {'read_only': read_only}
    node.save()
    return node


# ── Rétrogradation : sans elle, aucun retour n'est possible ──────────────────

def test_bascule_retrograde_l_ancien_principal(primary_node, secondary_1, ha_settings):
    run_manual_failover_to_node(target_node=secondary_1)

    primary_node.refresh_from_db()
    assert primary_node.role == 'secondary'
    assert primary_node.is_current_active is False
    assert primary_node.status == 'passive'
    # Il a déjà porté la main : rien ne justifie de l'écarter pour la suite.
    assert primary_node.is_failover_target is True


def test_le_rang_de_preseance_survit_a_la_bascule(primary_node, secondary_1, ha_settings):
    run_manual_failover_to_node(target_node=secondary_1)

    primary_node.refresh_from_db()
    secondary_1.refresh_from_db()
    assert primary_node.priority == 1
    assert secondary_1.priority == 2
    assert preferred_primary().node_id == 'orion-primary'


def test_un_serveur_hors_ligne_reste_hors_ligne_apres_bascule(
    primary_node, secondary_1, ha_settings,
):
    """Le repasser en « passif » laisserait croire qu'il est disponible."""
    primary_node.status = 'down'
    primary_node.save()
    run_manual_failover_to_node(target_node=secondary_1)

    primary_node.refresh_from_db()
    assert primary_node.status == 'down'


def test_ancien_principal_redevient_cible_eligible(primary_node, secondary_1, ha_settings):
    run_manual_failover_to_node(target_node=secondary_1)
    primary_node.refresh_from_db()
    _rendre_revenant(primary_node)

    assert primary_node.can_be_failover_target is True
    assert validate_failover_target(primary_node) is True


# ── Ordre de préséance ───────────────────────────────────────────────────────

def test_preseance_classee_par_rang(primary_node, secondary_1, secondary_2, ha_settings):
    ordre = [ligne['node'].node_id for ligne in precedence_order()]
    assert ordre == ['orion-primary', 'orion-secondary-1', 'orion-secondary-2']


def test_preseance_explique_pourquoi_un_serveur_est_ecarte(
    primary_node, secondary_1, secondary_2, ha_settings,
):
    secondary_1.is_failover_target = False
    secondary_1.save()
    secondary_2.status = 'down'
    secondary_2.save()

    par_id = {l['node'].node_id: l for l in precedence_order()}
    assert par_id['orion-primary']['is_active'] is True
    assert par_id['orion-primary']['eligible'] is False
    assert 'actif' in par_id['orion-primary']['reason'].lower()
    assert par_id['orion-secondary-1']['eligible'] is False
    assert 'recevoir la main' in par_id['orion-secondary-1']['reason']
    assert par_id['orion-secondary-2']['eligible'] is False
    assert 'Hors ligne' in par_id['orion-secondary-2']['reason']


def test_preseance_signale_le_retard_de_replication(
    primary_node, secondary_1, ha_settings,
):
    ha_settings.max_allowed_replication_lag_seconds = 10
    ha_settings.save()
    secondary_1.replication_lag_seconds = 45
    secondary_1.save()

    ligne = [l for l in precedence_order() if l['node'].pk == secondary_1.pk][0]
    assert ligne['eligible'] is False
    assert '45' in ligne['reason']


def test_promotion_automatique_interdite_ecarte_le_serveur(
    primary_node, secondary_1, secondary_2, ha_settings,
):
    """Ce drapeau existait sans être lu : le décocher ne protégeait de rien."""
    secondary_1.allow_auto_failover = False
    secondary_1.save()

    assert services.select_best_failover_target().node_id == 'orion-secondary-1'
    assert services.select_best_failover_target(automatic=True).node_id == 'orion-secondary-2'


# ── healthy_since : la stabilité, pas la fraîcheur du battement ──────────────

def test_healthy_since_pose_au_premier_bon_etat(secondary_1):
    assert secondary_1.healthy_since is None
    services.update_node_from_health(secondary_1, {'status': 'healthy'})
    assert secondary_1.healthy_since is not None


def test_healthy_since_non_ecrase_aux_bilans_suivants(secondary_1):
    services.update_node_from_health(secondary_1, {'status': 'healthy'})
    premier = secondary_1.healthy_since
    services.update_node_from_health(secondary_1, {'status': 'healthy'})
    assert secondary_1.healthy_since == premier


def test_healthy_since_remis_a_zero_quand_le_serveur_tombe(secondary_1):
    services.update_node_from_health(secondary_1, {'status': 'healthy'})
    assert secondary_1.healthy_since is not None
    services.update_node_from_health(secondary_1, {'status': 'down'})
    assert secondary_1.healthy_since is None


# ── Politique de retour ──────────────────────────────────────────────────────

def test_retour_jamais_laisse_la_main_au_promu(primary_node, secondary_1, ha_settings):
    ha_settings.failback_policy = 'never'
    ha_settings.save()
    run_manual_failover_to_node(target_node=secondary_1)
    primary_node.refresh_from_db()
    _rendre_revenant(primary_node)

    decision = evaluate_returning_node(primary_node)
    assert decision['failback'] is False
    assert decision['proposed'] is False
    assert 'jamais' in decision['reason']


def test_retour_manuel_propose_sans_agir(primary_node, secondary_1, ha_settings):
    ha_settings.failback_policy = 'manual'
    ha_settings.save()
    run_manual_failover_to_node(target_node=secondary_1)
    primary_node.refresh_from_db()
    _rendre_revenant(primary_node)

    decision = evaluate_returning_node(primary_node)
    assert decision['proposed'] is True
    assert decision['failback'] is False
    secondary_1.refresh_from_db()
    assert secondary_1.is_current_active is True


def test_retour_automatique_rend_la_main(primary_node, secondary_1, ha_settings):
    ha_settings.failback_policy = 'automatic'
    ha_settings.save()
    run_manual_failover_to_node(target_node=secondary_1)
    primary_node.refresh_from_db()
    _rendre_revenant(primary_node)

    decision = evaluate_returning_node(primary_node)
    assert decision['failback'] is True

    primary_node.refresh_from_db()
    secondary_1.refresh_from_db()
    assert primary_node.is_current_active is True
    assert primary_node.role == 'primary'
    assert secondary_1.is_current_active is False
    assert secondary_1.role == 'secondary'


def test_retour_refuse_a_un_serveur_moins_bien_classe(
    primary_node, secondary_1, secondary_2, ha_settings,
):
    ha_settings.failback_policy = 'automatic'
    ha_settings.save()
    run_manual_failover_to_node(target_node=secondary_1)
    secondary_2.refresh_from_db()
    _rendre_revenant(secondary_2)

    decision = evaluate_returning_node(secondary_2)
    assert decision['failback'] is False
    assert 'moins bien classé' in decision['reason']


def test_retour_refuse_a_un_serveur_qui_oscille(primary_node, secondary_1, ha_settings):
    ha_settings.failback_policy = 'automatic'
    ha_settings.failback_min_stable_seconds = 600
    ha_settings.save()
    run_manual_failover_to_node(target_node=secondary_1)
    primary_node.refresh_from_db()
    _rendre_revenant(primary_node, stable_depuis=30)

    decision = evaluate_returning_node(primary_node)
    assert decision['failback'] is False
    assert 'stable depuis 30' in decision['reason']


def test_retour_refuse_si_la_replication_est_en_retard(
    primary_node, secondary_1, ha_settings,
):
    ha_settings.failback_policy = 'automatic'
    ha_settings.max_allowed_replication_lag_seconds = 10
    ha_settings.save()
    run_manual_failover_to_node(target_node=secondary_1)
    primary_node.refresh_from_db()
    _rendre_revenant(primary_node)
    primary_node.replication_lag_seconds = 120
    primary_node.save()

    decision = evaluate_returning_node(primary_node)
    assert decision['failback'] is False
    assert '120' in decision['reason']


def test_revenant_inscriptible_est_signale_comme_divergence(
    primary_node, secondary_1, ha_settings,
):
    """Deux bases acceptant des écritures ne se fusionnent pas : on alerte,
    on ne bascule jamais."""
    ha_settings.failback_policy = 'automatic'
    ha_settings.save()
    run_manual_failover_to_node(target_node=secondary_1)
    primary_node.refresh_from_db()
    _rendre_revenant(primary_node, read_only=False)

    decision = evaluate_returning_node(primary_node)
    assert decision['split_brain_suspected'] is True
    assert decision['failback'] is False
    assert 'lecture seule' in decision['reason']

    secondary_1.refresh_from_db()
    assert secondary_1.is_current_active is True


def test_etat_inconnu_n_est_pas_tenu_pour_inscriptible(secondary_1):
    """« read_only » absent du bilan ne doit pas valoir « inscriptible »."""
    secondary_1.last_health_payload = {}
    assert secondary_1.claims_to_be_writable is False


def test_retour_trace_comme_un_retour_et_non_une_bascule(
    primary_node, secondary_1, ha_settings,
):
    run_manual_failover_to_node(target_node=secondary_1)
    primary_node.refresh_from_db()
    _rendre_revenant(primary_node)

    event = run_failback_to_node(target_node=primary_node)
    assert event.event_type == 'manual_failback'
    assert event.status == 'success'
    assert event.to_node == primary_node


# ── Raccordement d'un serveur et diagnostic de liaison ──────────────────────
# Six causes très différentes donnent le même symptôme — « le serveur ne
# répond pas ». Le diagnostic doit les distinguer, et surtout proposer le bon
# remède : c'est toute sa raison d'être.

import requests

from apps.high_availability.connection import (
    chemin_ignore,
    diagnose_node_connection,
    normaliser_base_url,
    prochain_rang_libre,
)


class _FausseReponse:
    def __init__(self, status_code=200, donnees=None, texte=''):
        self.status_code = status_code
        self._donnees = donnees
        self._texte = texte

    def json(self):
        if self._donnees is None:
            raise ValueError('pas du JSON')
        return self._donnees


def _etape(resultat, nom):
    for etape in resultat['steps']:
        if etape['name'] == nom:
            return etape
    return None


SANTE_PUBLIQUE = {'status': 'healthy', 'node_id': 'orion-secondary-9', 'role': 'secondary'}
SANTE_PRIVEE = {
    'status': 'healthy', 'node_id': 'orion-secondary-9', 'role': 'secondary',
    'database': 'ok', 'database_role': 'replica', 'read_only': True,
    'replication_lag_seconds': 2,
}


@pytest.fixture
def dns_resolvable(monkeypatch):
    monkeypatch.setattr(
        'apps.high_availability.connection.socket.getaddrinfo',
        lambda *a, **k: [('AF_INET', None, None, '', ('203.0.113.9', 0))],
    )


@pytest.fixture
def secret_pose(db):
    """Pose la cle de la grappe EN BASE, et non plus dans le `.env`.

    C'est tout le changement : la cle est desormais une donnee de
    l'application, lisible et modifiable depuis l'interface, repliquee vers
    les autres serveurs. Elle ne demande plus de terminal ni de redemarrage.
    """
    reglages = OrionHASettings.get_solo()
    reglages.poser_cle('secret-partage-de-test')
    return reglages


def _brancher_http(monkeypatch, par_chemin):
    """Remplace requests.get par une table chemin -> réponse (ou exception)."""
    appels = []

    def faux_get(url, **kwargs):
        appels.append((url, kwargs))
        for fragment, reponse in par_chemin.items():
            if fragment in url:
                if isinstance(reponse, Exception):
                    raise reponse
                return reponse
        raise AssertionError(f'URL non prévue par le test : {url}')

    monkeypatch.setattr('apps.high_availability.connection.requests.get', faux_get)
    return appels


# ── normaliser_base_url ──────────────────────────────────────────────────────

@pytest.mark.parametrize('brut,url,hote', [
    ('serveur2.exemple.fr', 'https://serveur2.exemple.fr', 'serveur2.exemple.fr'),
    ('https://serveur2.exemple.fr/', 'https://serveur2.exemple.fr', 'serveur2.exemple.fr'),
    ('http://Serveur2.Exemple.FR:9000', 'http://Serveur2.Exemple.FR:9000', 'serveur2.exemple.fr'),
    # URL d'une page de l'ERP, collee depuis la barre d'adresse : le chemin
    # doit etre ecarte, sinon la sonde interroge
    # .../orion-admin/ha/nodes/2/ha/public-health/ et renvoie un 404 que le
    # diagnostic imputait a tort a la version du serveur distant.
    ('https://login.exemple.fr/orion-admin/ha/nodes/2',
     'https://login.exemple.fr', 'login.exemple.fr'),
    ('https://login.exemple.fr/orion-admin/ha/nodes/2/?x=1',
     'https://login.exemple.fr', 'login.exemple.fr'),
    ('', '', ''),
])
def test_normaliser_base_url(brut, url, hote):
    assert normaliser_base_url(brut) == (url, hote)


@pytest.mark.parametrize('brut,attendu', [
    ('serveur2.exemple.fr', ''),
    ('https://serveur2.exemple.fr', ''),
    ('https://serveur2.exemple.fr/', ''),
    ('https://login.exemple.fr/orion-admin/ha/nodes/2', '/orion-admin/ha/nodes/2'),
    ('https://login.exemple.fr/a/b/?x=1', '/a/b?x=1'),
])
def test_chemin_ignore(brut, attendu):
    assert chemin_ignore(brut) == attendu


def test_url_de_page_sonde_la_bonne_adresse_et_le_signale(
    db, monkeypatch, dns_resolvable, secret_pose,
):
    """Le chemin colle est ecarte, la sonde atteint la bonne URL, et
    l'exploitant est averti au lieu d'etre envoye sur une fausse piste."""
    appels = _brancher_http(monkeypatch, {
        '/ha/public-health/': _FausseReponse(200, SANTE_PUBLIQUE),
        '/ha/health/': _FausseReponse(200, SANTE_PRIVEE),
    })
    resultat = diagnose_node_connection(
        'https://login.exemple.fr/orion-admin/ha/nodes/2'
    )

    assert appels[0][0] == 'https://login.exemple.fr/ha/public-health/'
    assert resultat['identity_ok'] is True
    etape = _etape(resultat, 'Adresse du serveur')
    assert etape['ok'] is True
    assert '/orion-admin/ha/nodes/2' in etape['remedy']
    assert 'pas celle d' in etape['remedy']


def test_adresse_vide_est_refusee_sans_appel_reseau(db):
    resultat = diagnose_node_connection('')
    assert resultat['ok'] is False
    assert resultat['identity_ok'] is False
    assert _etape(resultat, 'Adresse du serveur')['ok'] is False


# ── Liaison complète ─────────────────────────────────────────────────────────

def test_liaison_complete_releve_l_identifiant(
    db, monkeypatch, dns_resolvable, secret_pose,
):
    """L'identifiant vient du serveur, jamais d'une saisie : c'est lui que
    compare la protection en écriture."""
    _brancher_http(monkeypatch, {
        '/ha/public-health/': _FausseReponse(200, SANTE_PUBLIQUE),
        '/ha/health/': _FausseReponse(200, SANTE_PRIVEE),
    })
    resultat = diagnose_node_connection('serveur2.exemple.fr')

    assert resultat['ok'] is True
    assert resultat['identity_ok'] is True
    assert resultat['node_id'] == 'orion-secondary-9'
    assert resultat['payload']['replication_lag_seconds'] == 2
    assert all(e['ok'] for e in resultat['steps'])


def test_le_secret_local_est_envoye_en_entete(
    db, monkeypatch, dns_resolvable, secret_pose,
):
    appels = _brancher_http(monkeypatch, {
        '/ha/public-health/': _FausseReponse(200, SANTE_PUBLIQUE),
        '/ha/health/': _FausseReponse(200, SANTE_PRIVEE),
    })
    diagnose_node_connection('serveur2.exemple.fr')

    prive = [a for a in appels if '/ha/health/' in a[0]][0]
    assert prive[1]['headers']['X-Orion-HA-Secret'] == 'secret-partage-de-test'


def test_une_cle_fournie_prime_sur_celle_de_ce_serveur(
    db, monkeypatch, dns_resolvable, secret_pose,
):
    """LE CAS QUI COMPTE LE PLUS : LA PREMIERE LIAISON.

    La cle vient d'etre collee depuis un jeton et n'est pas encore celle de ce
    serveur. Sans le parametre `cle`, le diagnostic eprouvait la liaison avec
    l'ANCIENNE cle et rapportait un echec d'authentification sur un jeton
    parfaitement valide -- en accusant la machine d'en face.
    """
    appels = _brancher_http(monkeypatch, {
        '/ha/public-health/': _FausseReponse(200, SANTE_PUBLIQUE),
        '/ha/health/': _FausseReponse(200, SANTE_PRIVEE),
    })
    diagnose_node_connection('serveur2.exemple.fr', cle='cle-du-jeton-colle')

    prive = [a for a in appels if '/ha/health/' in a[0]][0]
    assert prive[1]['headers']['X-Orion-HA-Secret'] == 'cle-du-jeton-colle'


# ── Les six causes, distinguées ──────────────────────────────────────────────

def test_nom_qui_ne_resout_pas(db, monkeypatch):
    import socket as vrai_socket
    monkeypatch.setattr(
        'apps.high_availability.connection.socket.getaddrinfo',
        lambda *a, **k: (_ for _ in ()).throw(vrai_socket.gaierror('introuvable')),
    )
    resultat = diagnose_node_connection('serveur-inexistant.exemple.fr')
    etape = _etape(resultat, 'Résolution DNS')
    assert etape['ok'] is False
    assert 'orthographe' in etape['remedy']


def test_connexion_refusee_pointe_vers_un_service_arrete(db, monkeypatch, dns_resolvable):
    _brancher_http(monkeypatch, {
        '/ha/public-health/': requests.exceptions.ConnectionError('refused'),
    })
    etape = _etape(diagnose_node_connection('serveur2.exemple.fr'), 'Joignabilité')
    assert etape['ok'] is False
    assert 'orion-backend' in etape['remedy']


def test_delai_depasse_pointe_vers_un_pare_feu(db, monkeypatch, dns_resolvable):
    _brancher_http(monkeypatch, {
        '/ha/public-health/': requests.exceptions.ConnectTimeout('timeout'),
    })
    etape = _etape(diagnose_node_connection('serveur2.exemple.fr'), 'Joignabilité')
    assert etape['ok'] is False
    assert 'pare-feu' in etape['remedy']


def test_certificat_invalide_est_nomme(db, monkeypatch, dns_resolvable):
    _brancher_http(monkeypatch, {
        '/ha/public-health/': requests.exceptions.SSLError('bad cert'),
    })
    etape = _etape(diagnose_node_connection('serveur2.exemple.fr'), 'Joignabilité')
    assert etape['ok'] is False
    assert 'Certificat' in etape['detail']


def test_400_renvoie_vers_allowed_hosts(db, monkeypatch, dns_resolvable):
    """Le piège documenté : le serveur rejette son propre nom de domaine."""
    _brancher_http(monkeypatch, {
        '/ha/public-health/': _FausseReponse(400),
    })
    etape = _etape(diagnose_node_connection('serveur2.exemple.fr'), 'Joignabilité')
    assert etape['ok'] is False
    assert 'ORION_NODE_DOMAIN' in etape['remedy']
    assert 'ALLOWED_HOSTS' in etape['remedy']


def test_404_signale_que_ce_n_est_pas_un_orion(db, monkeypatch, dns_resolvable):
    _brancher_http(monkeypatch, {'/ha/public-health/': _FausseReponse(404)})
    etape = _etape(diagnose_node_connection('serveur2.exemple.fr'), 'Joignabilité')
    assert etape['ok'] is False
    assert 'mettez-le à jour' in etape['remedy']


def test_502_distingue_le_proxy_de_l_application(db, monkeypatch, dns_resolvable):
    _brancher_http(monkeypatch, {'/ha/public-health/': _FausseReponse(502)})
    etape = _etape(diagnose_node_connection('serveur2.exemple.fr'), 'Joignabilité')
    assert etape['ok'] is False
    assert 'Nginx est debout' in etape['remedy']


def test_530_renvoie_au_connecteur_cloudflare(db, monkeypatch, dns_resolvable):
    _brancher_http(monkeypatch, {'/ha/public-health/': _FausseReponse(530)})
    etape = _etape(diagnose_node_connection('serveur2.exemple.fr'), 'Joignabilité')
    assert etape['ok'] is False
    assert 'cloudflared' in etape['remedy']


def test_reponse_non_json_signale_un_autre_service(db, monkeypatch, dns_resolvable):
    _brancher_http(monkeypatch, {
        '/ha/public-health/': _FausseReponse(200, donnees=None, texte='<html>'),
    })
    etape = _etape(diagnose_node_connection('serveur2.exemple.fr'), 'Joignabilité')
    assert etape['ok'] is False
    assert 'JSON' in etape['detail']


# ── Cle de la grappe ────────────────────────────────────────────────────────

def test_cle_refusee_est_nommee_precisement(
    db, monkeypatch, dns_resolvable, secret_pose,
):
    _brancher_http(monkeypatch, {
        '/ha/public-health/': _FausseReponse(200, SANTE_PUBLIQUE),
        '/ha/health/': _FausseReponse(403),
    })
    resultat = diagnose_node_connection('serveur2.exemple.fr')
    etape = _etape(resultat, 'Clé de la grappe')
    assert etape['ok'] is False
    # Le remede renvoie vers la page, et non plus vers un fichier .env a
    # editer par un terminal.
    assert 'jeton' in etape['remedy']
    assert '.env' not in etape['remedy']
    # L'identite reste exploitable : la liaison demeure possible.
    assert resultat['identity_ok'] is True
    assert resultat['ok'] is False


def test_cle_vide_fournie_est_signalee(db, monkeypatch, dns_resolvable):
    _brancher_http(monkeypatch, {
        '/ha/public-health/': _FausseReponse(200, SANTE_PUBLIQUE),
    })
    etape = _etape(
        diagnose_node_connection('serveur2.exemple.fr', cle=''),
        'Clé de la grappe',
    )
    assert etape['ok'] is False
    assert 'jeton' in etape['remedy']


# ── Identité ─────────────────────────────────────────────────────────────────

def test_identifiant_deja_pris_est_refuse(
    db, monkeypatch, dns_resolvable, secret_pose, secondary_1,
):
    """Deux serveurs de même identifiant : la protection en écriture ne
    saurait plus lequel a la main."""
    _brancher_http(monkeypatch, {
        '/ha/public-health/': _FausseReponse(200, {**SANTE_PUBLIQUE, 'node_id': secondary_1.node_id}),
        '/ha/health/': _FausseReponse(200, SANTE_PRIVEE),
    })
    resultat = diagnose_node_connection('serveur2.exemple.fr')
    etape = _etape(resultat, 'Identité du serveur')
    assert etape['ok'] is False
    assert resultat['identity_ok'] is False
    assert secondary_1.name in etape['detail']
    # Le remede designe la page, non un .env : une machine clonee se renomme
    # depuis l'interface.
    assert 'clonée' in etape['remedy']


def test_tester_un_serveur_deja_enregistre_ne_signale_pas_son_propre_id(
    db, monkeypatch, dns_resolvable, secret_pose, secondary_1,
):
    secondary_1.base_url = 'https://serveur2.exemple.fr'
    secondary_1.save()
    _brancher_http(monkeypatch, {
        '/ha/public-health/': _FausseReponse(200, {**SANTE_PUBLIQUE, 'node_id': secondary_1.node_id}),
        '/ha/health/': _FausseReponse(200, SANTE_PRIVEE),
    })
    resultat = diagnose_node_connection(secondary_1.base_url, node=secondary_1)
    assert resultat['identity_ok'] is True


def test_serveur_sans_identifiant_renvoie_vers_sa_page(
    db, monkeypatch, dns_resolvable, secret_pose,
):
    """Le remede ne renvoie plus vers un fichier .env a editer.

    L'identifiant est engendre tout seul au premier affichage de la page
    « Cle de liaison » : un serveur qui n'en a pas est reste sur une version
    anterieure, et c'est cela qu'il faut dire.
    """
    _brancher_http(monkeypatch, {
        '/ha/public-health/': _FausseReponse(200, {'status': 'healthy', 'role': 'secondary'}),
        '/ha/health/': _FausseReponse(200, SANTE_PRIVEE),
    })
    etape = _etape(diagnose_node_connection('serveur2.exemple.fr'), 'Identité du serveur')
    assert etape['ok'] is False
    assert 'Clé de liaison' in etape['remedy']
    assert 'ORION_NODE_ID' not in etape['remedy']


# ── État de la base ──────────────────────────────────────────────────────────

def test_secondaire_inscriptible_est_signale(
    db, monkeypatch, dns_resolvable, secret_pose,
):
    _brancher_http(monkeypatch, {
        '/ha/public-health/': _FausseReponse(200, SANTE_PUBLIQUE),
        '/ha/health/': _FausseReponse(200, {**SANTE_PRIVEE, 'read_only': False}),
    })
    resultat = diagnose_node_connection('serveur2.exemple.fr')
    etape = _etape(resultat, 'Base de données')
    assert etape['ok'] is False
    assert 'diverger' in etape['remedy']
    # Grave, mais la fiche du serveur reste enregistrable.
    assert resultat['identity_ok'] is True


def test_base_injoignable_est_signalee(db, monkeypatch, dns_resolvable, secret_pose):
    _brancher_http(monkeypatch, {
        '/ha/public-health/': _FausseReponse(200, SANTE_PUBLIQUE),
        '/ha/health/': _FausseReponse(200, {**SANTE_PRIVEE, 'database': 'error'}),
    })
    etape = _etape(diagnose_node_connection('serveur2.exemple.fr'), 'Base de données')
    assert etape['ok'] is False
    assert 'MySQL' in etape['remedy']


# ── prochain_rang_libre ──────────────────────────────────────────────────────

def test_prochain_rang_sur_cluster_vide(db):
    assert prochain_rang_libre() == 1


def test_prochain_rang_suit_le_dernier(primary_node, secondary_1, secondary_2):
    assert prochain_rang_libre() == 4


# ── Vues de liaison ─────────────────────────────────────────────────────────

@pytest.fixture
def entreprise(db):
    """Une Company doit exister, sinon SetupRequiredMiddleware renvoie toute
    requête vers /setup/ — cause des 302 qui rendaient les tests de vues HA
    inopérants : ils affirmaient un 200 et recevaient une redirection."""
    from apps.core.models import Company
    return Company.objects.create(name='Entreprise de test')


# ── Réseau privé entre sites ────────────────────────────────────────────────
# L'adresse privée se déduit du rang, comme le nom d'hôte : rang 2 donne
# 10.10.0.2. Les trois identités ne peuvent donc plus se contredire.

from apps.high_availability.mesh import (
    MeshConfigError,
    adresse_overlay,
    config_locale,
    entrees_hosts,
    pairs_attendus,
    reseau,
)
from apps.high_availability.media_sync import (
    cibles_de_synchronisation,
    construire_commande,
    synchroniser,
)
from apps.high_availability.replication import (
    appliquer_etat,
    parse_replica_status,
)
from apps.high_availability.models import OrionHAReplicationStatus


@pytest.fixture
def mesh(ha_settings):
    """Reglages du reseau prive, sans convention de nommage.

    La fixture dependait de `grappe`, qui posait un domaine et un motif
    « serveur{n} ». Les noms d'hote viennent desormais de l'adresse
    enregistree de chaque serveur : deux serveurs peuvent enfin vivre sur deux
    domaines sans rapport.
    """
    ha_settings.mesh_subnet = '10.10.0.0/24'
    ha_settings.mesh_port = 51820
    ha_settings.save()
    return ha_settings


@pytest.fixture
def ce_serveur(db):
    """Fait de `primary_node` l'identite de CETTE machine.

    Les pairs attendus sont desormais ecartes par IDENTIFIANT et non par rang
    -- deux serveurs peuvent porter le meme rang le temps qu'on demele une
    installation clonee, et ce serveur-ci se retirait alors de ses propres
    pairs attendus en meme temps que l'autre.
    """
    from apps.high_availability import identite

    identite.renommer('orion-primary')
    identite.poser_rang(1)
    return identite.identite_locale()


def test_adresse_deduite_du_rang(mesh):
    assert adresse_overlay(mesh, 1) == '10.10.0.1'
    assert adresse_overlay(mesh, 2) == '10.10.0.2'
    assert adresse_overlay(mesh, 12) == '10.10.0.12'


def test_adresse_suit_un_autre_sous_reseau(mesh):
    mesh.mesh_subnet = '172.31.9.0/24'
    mesh.save()
    assert adresse_overlay(mesh, 3) == '172.31.9.3'


def test_rang_zero_refuse(mesh):
    """Le rang 0 donnerait l'adresse du réseau lui-même."""
    with pytest.raises(MeshConfigError, match='Rang invalide'):
        adresse_overlay(mesh, 0)


def test_rang_hors_du_sous_reseau_refuse(mesh):
    mesh.mesh_subnet = '10.10.0.0/30'  # 2 hôtes utilisables
    mesh.save()
    assert adresse_overlay(mesh, 2) == '10.10.0.2'
    with pytest.raises(MeshConfigError, match='ne tient pas'):
        adresse_overlay(mesh, 9)


def test_sous_reseau_illisible_est_nomme(mesh):
    mesh.mesh_subnet = 'pas-un-reseau'
    mesh.save()
    with pytest.raises(MeshConfigError, match='illisible'):
        reseau(mesh)


def test_sous_reseau_absent_est_nomme(mesh):
    mesh.mesh_subnet = ''
    mesh.save()
    with pytest.raises(MeshConfigError, match='Aucun sous-réseau'):
        reseau(mesh)


def test_entrees_hosts_viennent_de_l_adresse_des_serveurs(
    mesh, primary_node, secondary_1,
):
    """Les noms ne sont plus deduits d'un motif, mais lus sur chaque fiche.

    Consequence voulue : les deux serveurs peuvent porter des domaines sans
    aucun rapport, ce que « serveur{n}.domaine-commun » interdisait.
    """
    primary_node.base_url = 'https://siege.lille.example'
    primary_node.save()
    secondary_1.base_url = 'https://secours.marseille.autre-domaine.test'
    secondary_1.save()

    entrees = dict((h, a) for a, h in entrees_hosts(mesh))
    assert entrees['siege.lille.example'] == '10.10.0.1'
    assert entrees['secours.marseille.autre-domaine.test'] == '10.10.0.2'


def test_un_serveur_sans_adresse_n_entre_pas_dans_hosts(
    mesh, primary_node, secondary_1,
):
    """L'ANCIENNE VERSION FABRIQUAIT DES ENTREES POUR DES MACHINES ABSENTES.

    Elle explorait les rangs 1 a N d'apres la convention et posait une ligne
    par rang, existant ou non : /etc/hosts se remplissait de noms qui ne
    resolvaient vers rien, et un diagnostic reseau y perdait son temps.
    """
    primary_node.base_url = 'https://serveur1.exemple.fr'
    primary_node.save()
    # secondary_1 reste sans adresse.
    entrees = entrees_hosts(mesh)
    assert [h for _a, h in entrees] == ['serveur1.exemple.fr']


def test_config_locale_suit_l_identite_de_ce_serveur(mesh, secondary_1):
    """Le rang vient du fichier d'identite local, non de ORION_NODE_PRIORITY.

    C'est ce qui rend le rang modifiable depuis l'interface : il vivait dans
    le `.env`, donc inaccessible a toute page.
    """
    from apps.high_availability import identite

    identite.renommer(secondary_1.node_id)
    identite.poser_rang(2)
    secondary_1.base_url = 'https://serveur2.exemple.fr'
    secondary_1.save()

    cfg = config_locale(mesh)
    assert cfg['ORION_MESH_ADDRESS'] == '10.10.0.2'
    assert cfg['ORION_MESH_PREFIX'] == '24'
    assert cfg['ORION_MESH_SUBNET'] == '10.10.0.0/24'
    assert cfg['ORION_MESH_PORT'] == '51820'
    assert cfg['ORION_MESH_RANK'] == '2'
    assert cfg['ORION_MESH_HOST'] == 'serveur2.exemple.fr'


def test_config_locale_sans_fiche_ne_leve_pas(mesh):
    """Le reseau prive s'initialise AVANT que les liaisons existent.

    Une installation neuve n'a pas encore de fiche : l'hote absent est rendu
    par une chaine vide, et non par une erreur qui bloquerait l'initialisation.
    """
    cfg = config_locale(mesh)
    assert cfg['ORION_MESH_HOST'] == ''
    assert cfg['ORION_MESH_ADDRESS'] == '10.10.0.1'


def test_pairs_attendus_excluent_ce_serveur(mesh, ce_serveur, primary_node, secondary_1):
    pairs = pairs_attendus(mesh)
    assert [p['rang'] for p in pairs] == [2]
    assert pairs[0]['adresse'] == '10.10.0.2'


def test_pairs_attendus_ecartent_par_identifiant_et_non_par_rang(
    mesh, ce_serveur, primary_node, secondary_1,
):
    """REGRESSION : UNE LIAISON MANQUANTE QUE RIEN N'AFFICHAIT.

    L'exclusion se faisait par RANG. Deux serveurs partageant le meme rang --
    ce qui arrive le temps de demeler une installation clonee -- faisaient
    donc que ce serveur-ci se retirait de ses propres pairs attendus en meme
    temps que l'autre. Le tableau des pairs n'affichait alors meme pas la
    liaison qui manquait.
    """
    secondary_1.priority = 1
    secondary_1.save()
    assert [p['node_id'] for p in pairs_attendus(mesh)] == [secondary_1.node_id]


def test_pairs_attendus_portent_la_cle_echangee(mesh, ce_serveur, primary_node, secondary_1):
    """La cle vient de la liaison, non d'une saisie : le tableau peut donc
    distinguer « pas encore echangee » de « echangee mais sans reponse »."""
    secondary_1.cle_wireguard = 'A' * 43 + '='
    secondary_1.endpoint_wireguard = 'serveur2.exemple.fr:51820'
    secondary_1.save()

    pair = pairs_attendus(mesh)[0]
    assert pair['cle_wireguard'] == 'A' * 43 + '='
    assert pair['endpoint_wireguard'] == 'serveur2.exemple.fr:51820'


def test_pairs_attendus_excluent_un_serveur_desactive(
    mesh, ce_serveur, primary_node, secondary_1, secondary_2,
):
    secondary_2.is_enabled = False
    secondary_2.save()
    assert [p['rang'] for p in pairs_attendus(mesh)] == [2]


# ── Analyse de SHOW REPLICA STATUS ──────────────────────────────────────────
# MySQL 8.0.22 a renommé la commande ET ses colonnes ; MariaDB ne connaît que
# les anciens noms. Les deux familles doivent être comprises.

def test_serveur_autonome_n_est_pas_une_erreur():
    etat = parse_replica_status({})
    assert etat['is_replica'] is False
    assert etat['status'] == 'standalone'
    assert etat['lag_seconds'] is None


def test_colonnes_mysql_8():
    etat = parse_replica_status({
        'Replica_IO_Running': 'Yes',
        'Replica_SQL_Running': 'Yes',
        'Seconds_Behind_Source': 3,
        'Source_Log_File': 'bin.000007',
        'Read_Source_Log_Pos': 1543,
        'Source_Host': '10.10.0.1',
    })
    assert etat['is_replica'] is True
    assert etat['status'] == 'ok'
    assert etat['io_running'] is True
    assert etat['sql_running'] is True
    assert etat['lag_seconds'] == 3
    assert etat['log_file'] == 'bin.000007'
    assert etat['log_position'] == '1543'
    assert etat['source_host'] == '10.10.0.1'


def test_colonnes_mariadb():
    etat = parse_replica_status({
        'Slave_IO_Running': 'Yes',
        'Slave_SQL_Running': 'Yes',
        'Seconds_Behind_Master': 0,
        'Master_Log_File': 'bin.000002',
        'Read_Master_Log_Pos': 99,
        'Master_Host': '10.10.0.1',
    })
    assert etat['status'] == 'ok'
    assert etat['lag_seconds'] == 0
    assert etat['log_file'] == 'bin.000002'
    assert etat['source_host'] == '10.10.0.1'


def test_retard_nul_distingue_de_retard_inconnu():
    """NULL veut dire « réplication arrêtée », pas « aucun retard ».

    Les confondre ferait passer une réplication morte pour parfaite — le genre
    de faux positif qui ne se découvre qu'au moment de la bascule.
    """
    a_jour = parse_replica_status({
        'Replica_IO_Running': 'Yes', 'Replica_SQL_Running': 'Yes',
        'Seconds_Behind_Source': 0,
    })
    arretee = parse_replica_status({
        'Replica_IO_Running': 'Yes', 'Replica_SQL_Running': 'Yes',
        'Seconds_Behind_Source': None,
    })
    assert a_jour['lag_seconds'] == 0
    assert a_jour['status'] == 'ok'
    assert arretee['lag_seconds'] is None
    assert arretee['status'] == 'warning'


def test_fil_arrete_est_une_erreur():
    etat = parse_replica_status({
        'Replica_IO_Running': 'Yes',
        'Replica_SQL_Running': 'No',
        'Seconds_Behind_Source': 0,
    })
    assert etat['status'] == 'error'
    assert etat['sql_running'] is False


def test_erreur_rapportee_est_remontee():
    etat = parse_replica_status({
        'Replica_IO_Running': 'Yes', 'Replica_SQL_Running': 'Yes',
        'Seconds_Behind_Source': 0,
        'Last_SQL_Error': "Duplicate entry '7' for key 'PRIMARY'",
    })
    assert etat['status'] == 'error'
    assert any('Duplicate entry' in e for e in etat['errors'])


@pytest.mark.parametrize('brut,attendu', [
    ('Yes', True), ('yes', True), ('YES', True), (1, True), (True, True),
    ('No', False), ('', False), (None, False), (0, False),
])
def test_lecture_des_booleens_du_serveur(brut, attendu):
    etat = parse_replica_status({
        'Replica_IO_Running': brut, 'Replica_SQL_Running': 'Yes',
        'Seconds_Behind_Source': 0,
    })
    assert etat['io_running'] is attendu


# ── Consignation de l'état de réplication ───────────────────────────────────

def test_etat_consigne_pour_un_noeud(secondary_1):
    """La page Réplication affichait un tableau que rien ne remplissait."""
    assert OrionHAReplicationStatus.objects.count() == 0

    appliquer_etat(secondary_1, parse_replica_status({
        'Replica_IO_Running': 'Yes', 'Replica_SQL_Running': 'Yes',
        'Seconds_Behind_Source': 4,
        'Source_Log_File': 'bin.000003', 'Read_Source_Log_Pos': 77,
    }))

    objet = OrionHAReplicationStatus.objects.get(node=secondary_1)
    assert objet.database_status == 'ok'
    assert objet.io_thread_running is True
    assert objet.sql_thread_running is True
    assert objet.seconds_behind_primary == 4
    assert objet.primary_log_file == 'bin.000003'
    assert objet.primary_log_position == '77'
    assert objet.payload['releve_a']


def test_consignation_est_idempotente(secondary_1):
    etat = parse_replica_status({'Replica_IO_Running': 'Yes', 'Replica_SQL_Running': 'Yes'})
    appliquer_etat(secondary_1, etat)
    appliquer_etat(secondary_1, etat)
    assert OrionHAReplicationStatus.objects.filter(node=secondary_1).count() == 1


def test_bilan_de_sante_alimente_la_replication(secondary_1):
    """Le chemin complet : un nœud distant rapporte, on consigne."""
    services.update_node_from_health(secondary_1, {
        'status': 'healthy',
        'replication': parse_replica_status({
            'Slave_IO_Running': 'Yes', 'Slave_SQL_Running': 'Yes',
            'Seconds_Behind_Master': 12,
        }),
    })
    objet = OrionHAReplicationStatus.objects.get(node=secondary_1)
    assert objet.seconds_behind_primary == 12
    assert objet.database_status == 'ok'


# ── Synchronisation des médias ──────────────────────────────────────────────

def test_commande_rsync_ne_supprime_jamais():
    """Décision de conception : pas de --delete.

    Un fichier absent de la source peut provenir d'une bascule précédente, où
    l'autre serveur a reçu des téléversements. Supprimer serait irréversible.
    """
    commande = construire_commande(
        '10.10.0.2', source_dir='/opt/orion/uploads', dest_dir='/opt/orion/uploads',
    )
    assert '--delete' not in commande
    assert '-a' in commande
    assert '--partial' in commande


def test_commande_rsync_pousse_le_contenu_du_repertoire():
    """La barre finale sur la source compte : sans elle, rsync imbriquerait
    le répertoire dans la destination."""
    commande = construire_commande(
        '10.10.0.2', source_dir='/opt/orion/uploads', dest_dir='/opt/orion/uploads',
    )
    assert '/opt/orion/uploads/' in commande
    assert 'orion@10.10.0.2:/opt/orion/uploads/' in commande


def test_commande_rsync_porte_la_cle_ssh():
    commande = construire_commande(
        '10.10.0.2', source_dir='/m', dest_dir='/m', cle_ssh='/etc/orion/id_sync', port=2222,
    )
    transport = commande[commande.index('-e') + 1]
    assert '-p 2222' in transport
    assert '/etc/orion/id_sync' in transport
    assert 'BatchMode=yes' in transport


def test_pas_de_cible_sans_serveur_actif(db, mesh):
    cibles, motif = cibles_de_synchronisation(mesh)
    assert cibles == []
    assert 'Aucun serveur actif' in motif


def test_un_serveur_passif_ne_pousse_rien(mesh, settings, primary_node, secondary_1):
    """Pousser depuis un passif écraserait du récent par de l'ancien."""
    settings.ORION_NODE_ID = 'orion-secondary-1'
    cibles, motif = cibles_de_synchronisation(mesh)
    assert cibles == []
    assert "n'est pas l'actif" in motif


def test_le_serveur_actif_pousse_vers_les_autres(mesh, settings, primary_node, secondary_1):
    settings.ORION_NODE_ID = 'orion-primary'
    cibles, motif = cibles_de_synchronisation(mesh)
    assert motif == ''
    assert [c['node'].node_id for c in cibles] == ['orion-secondary-1']
    assert cibles[0]['adresse'] == '10.10.0.2'


def test_synchronisation_desactivee_ne_fait_rien(mesh, settings, primary_node, secondary_1):
    settings.ORION_NODE_ID = 'orion-primary'
    mesh.media_sync_enabled = False
    mesh.save()
    res = synchroniser(mesh)
    assert res['skipped'] is True
    assert 'désactivée' in res['reason']


def test_mode_constat_ne_copie_rien(mesh, settings, primary_node, secondary_1, monkeypatch):
    settings.ORION_NODE_ID = 'orion-primary'
    settings.MEDIA_ROOT = '/opt/orion/uploads'

    appels = []
    monkeypatch.setattr(
        'apps.high_availability.media_sync.subprocess.run',
        lambda *a, **k: appels.append(a) or None,
    )
    res = synchroniser(mesh, executer=False)

    assert appels == []
    assert res['resultats'][0]['ok'] is None
    assert 'rsync' in res['resultats'][0]['commande'][0]


def test_statut_consigne_sur_le_noeud_destination(
    mesh, settings, primary_node, secondary_1, monkeypatch,
):
    """C'est le contenu de la DESTINATION qui est à jour ou non."""
    settings.ORION_NODE_ID = 'orion-primary'
    settings.MEDIA_ROOT = '/opt/orion/uploads'

    class _Proc:
        returncode = 0
        stdout = 'sent 12 bytes'
        stderr = ''

    monkeypatch.setattr(
        'apps.high_availability.media_sync.subprocess.run', lambda *a, **k: _Proc(),
    )
    synchroniser(mesh)

    secondary_1.refresh_from_db()
    assert secondary_1.media_sync_status == 'ok'
    assert secondary_1.media_last_sync_at is not None


def test_echec_de_rsync_est_consigne(mesh, settings, primary_node, secondary_1, monkeypatch):
    settings.ORION_NODE_ID = 'orion-primary'
    settings.MEDIA_ROOT = '/opt/orion/uploads'

    class _Proc:
        returncode = 23
        stdout = ''
        stderr = 'rsync: connection unexpectedly closed'

    monkeypatch.setattr(
        'apps.high_availability.media_sync.subprocess.run', lambda *a, **k: _Proc(),
    )
    res = synchroniser(mesh)

    secondary_1.refresh_from_db()
    assert secondary_1.media_sync_status == 'error'
    assert secondary_1.media_last_sync_at is None
    assert res['resultats'][0]['ok'] is False
    assert 'connection unexpectedly closed' in res['resultats'][0]['detail']


def test_rsync_absent_est_dit_clairement(mesh, settings, primary_node, secondary_1, monkeypatch):
    settings.ORION_NODE_ID = 'orion-primary'
    settings.MEDIA_ROOT = '/opt/orion/uploads'
    monkeypatch.setattr(
        'apps.high_availability.media_sync.subprocess.run',
        lambda *a, **k: (_ for _ in ()).throw(FileNotFoundError()),
    )
    res = synchroniser(mesh)
    assert "rsync n'est pas installé" in res['resultats'][0]['detail']


# ── Commandes d'exploitation ─────────────────────────────────────────────────
# Eprouvees ici plutot que sur la base de developpement : celle-ci peut etre
# en retard de migrations, et l'echec serait alors imputable a elle et non au
# code qu'on veut verifier.

from io import StringIO

from django.core.management import call_command


def test_commande_mesh_config_affiche_les_cles(mesh, secondary_1):
    """L'hôte vient de la fiche du serveur, non d'un motif de nommage.

    Conséquence : la commande doit trouver la fiche de CETTE machine. Sans
    elle, l'hôte est vide — et ce n'est pas une erreur, puisque le réseau
    privé s'initialise avant que les liaisons existent.
    """
    from apps.high_availability import identite

    identite.renommer(secondary_1.node_id)
    identite.poser_rang(2)
    secondary_1.base_url = 'https://serveur2.exemple.fr'
    secondary_1.save()

    sortie = StringIO()
    call_command('ha_mesh_config', stdout=sortie)
    texte = sortie.getvalue()

    assert 'ORION_MESH_ADDRESS=10.10.0.2' in texte
    assert 'ORION_MESH_PREFIX=24' in texte
    assert 'ORION_MESH_PORT=51820' in texte
    assert 'ORION_MESH_HOST=serveur2.exemple.fr' in texte
    # Sourcable par un shell : une cle par ligne, aucun espace autour du =.
    for ligne in texte.strip().splitlines():
        assert ligne.count('=') >= 1
        assert ' = ' not in ligne


def test_commande_mesh_config_hosts(mesh, primary_node, secondary_1):
    primary_node.base_url = 'https://serveur1.exemple.fr'
    primary_node.save()
    secondary_1.base_url = 'https://serveur2.exemple.fr'
    secondary_1.save()

    sortie = StringIO()
    call_command('ha_mesh_config', '--hosts', stdout=sortie)
    lignes = sortie.getvalue().strip().splitlines()
    assert '10.10.0.1 serveur1.exemple.fr' in lignes
    assert '10.10.0.2 serveur2.exemple.fr' in lignes


def test_commande_mesh_config_refuse_un_sous_reseau_invalide(mesh):
    from django.core.management.base import CommandError
    mesh.mesh_subnet = 'pas-un-reseau'
    mesh.save()
    with pytest.raises(CommandError, match='illisible'):
        call_command('ha_mesh_config', stdout=StringIO())


def test_commande_replication_status_sans_consigner(db, secondary_1):
    sortie = StringIO()
    call_command('ha_replication_status', '--no-save', stdout=sortie)
    # SQLite n'a pas de replication : l'etat autonome est le bon resultat.
    assert 'autonome' in sortie.getvalue()
    assert OrionHAReplicationStatus.objects.count() == 0


def test_commande_replication_status_consigne_le_noeud_courant(
    db, secondary_1, settings,
):
    settings.ORION_NODE_ID = secondary_1.node_id
    sortie = StringIO()
    call_command('ha_replication_status', stdout=sortie)
    assert OrionHAReplicationStatus.objects.filter(node=secondary_1).exists()
    assert 'Consigné' in sortie.getvalue()


def test_commande_replication_status_sans_noeud_correspondant(db, settings):
    """Un serveur pas encore raccorde ne doit pas faire echouer la commande."""
    settings.ORION_NODE_ID = 'serveur-inconnu'
    sortie = StringIO()
    call_command('ha_replication_status', stdout=sortie)
    assert 'Non consigné' in sortie.getvalue()
    assert OrionHAReplicationStatus.objects.count() == 0


def test_commande_sync_media_constat(mesh, settings, primary_node, secondary_1):
    settings.ORION_NODE_ID = 'orion-primary'
    settings.MEDIA_ROOT = '/opt/orion/uploads'
    sortie = StringIO()
    call_command('ha_sync_media', '--constat', stdout=sortie)
    texte = sortie.getvalue()
    assert 'orion-secondary-1' in texte
    assert 'rsync' in texte
    assert '--delete' not in texte


def test_commande_sync_media_explique_son_refus(mesh, settings, primary_node, secondary_1):
    settings.ORION_NODE_ID = 'orion-secondary-1'
    sortie = StringIO()
    call_command('ha_sync_media', stdout=sortie)
    assert "n'est pas l'actif" in sortie.getvalue()


# ── Page du réseau privé ─────────────────────────────────────────────────────
# Tout ceci n'existait qu'en ligne de commande, et les deux réglages
# (sous-réseau, port) n'étaient exposés dans aucun formulaire.

from apps.high_availability import mesh_service
from apps.high_availability.mesh import parse_wg_dump

TAB = chr(9)


def _dump_wg(pairs):
    """Construit une sortie `wg show dump` : en-tête d'interface puis pairs."""
    lignes = [TAB.join(['cle-privee', 'cle-publique-locale', '51820', 'off'])]
    for p in pairs:
        lignes.append(TAB.join([
            p['cle'], '(none)', p.get('endpoint', '(none)'),
            p.get('allowed', ''), str(p.get('poignee', 0)),
            str(p.get('rx', 0)), str(p.get('tx', 0)), '25',
        ]))
    return chr(10).join(lignes) + chr(10)


def _etat_fige(pairs=(), active=True, raison=''):
    return lambda: {
        'active': active, 'raison': raison, 'interface': {},
        'pairs': parse_wg_dump(_dump_wg(list(pairs)))['pairs'] if pairs else [],
    }


def test_dump_vide_ne_casse_pas():
    assert parse_wg_dump('') == {'interface': {}, 'pairs': []}
    assert parse_wg_dump(None) == {'interface': {}, 'pairs': []}


def test_dump_lit_l_interface_et_les_pairs():
    donnees = parse_wg_dump(_dump_wg([
        {'cle': 'AAA=', 'endpoint': '203.0.113.9:51820',
         'allowed': '10.10.0.2/32', 'poignee': 1760000000, 'rx': 120, 'tx': 80},
    ]))
    assert donnees['interface']['public_key'] == 'cle-publique-locale'
    assert donnees['interface']['listen_port'] == '51820'
    assert len(donnees['pairs']) == 1

    pair = donnees['pairs'][0]
    assert pair['public_key'] == 'AAA='
    assert pair['endpoint'] == '203.0.113.9:51820'
    assert pair['allowed_ips'] == '10.10.0.2/32'
    assert pair['a_repondu'] is True
    assert pair['rx'] == 120


def test_pair_sans_poignee_de_main_n_a_jamais_repondu():
    """« Déclaré » et « fonctionne » sont deux choses différentes.

    Les confondre fait croire à une liaison là où il n'y a qu'une déclaration
    — faux positif qui ne se découvre qu'au moment de la bascule.
    """
    donnees = parse_wg_dump(_dump_wg([
        {'cle': 'BBB=', 'allowed': '10.10.0.3/32', 'poignee': 0},
    ]))
    assert donnees['pairs'][0]['a_repondu'] is False
    assert donnees['pairs'][0]['endpoint'] == ''


def test_dump_ignore_une_ligne_tronquee():
    texte = _dump_wg([{'cle': 'CCC=', 'allowed': '10.10.0.2/32', 'poignee': 1}])
    texte += 'ligne-incomplete' + chr(10)
    assert len(parse_wg_dump(texte)['pairs']) == 1


def test_tableau_des_pairs_distingue_les_trois_etats(
    mesh, settings, primary_node, secondary_1, secondary_2, monkeypatch,
):
    settings.ORION_NODE_PRIORITY = 1
    monkeypatch.setattr(mesh_service, 'etat_interface', _etat_fige([
        {'cle': 'AAA=', 'endpoint': '203.0.113.9:51820',
         'allowed': '10.10.0.2/32', 'poignee': 1760000000},
    ]))
    resultat = mesh_service.tableau_des_pairs(mesh)
    par_rang = {l['rang']: l for l in resultat['lignes']}

    assert par_rang[2]['etat'] == 'ok'
    assert par_rang[3]['etat'] == 'absent'
    assert 'Jamais déclaré' in par_rang[3]['detail']


def test_tableau_des_pairs_signale_un_pair_muet(
    mesh, settings, primary_node, secondary_1, monkeypatch,
):
    settings.ORION_NODE_PRIORITY = 1
    monkeypatch.setattr(mesh_service, 'etat_interface', _etat_fige([
        {'cle': 'AAA=', 'allowed': '10.10.0.2/32', 'poignee': 0},
    ]))
    ligne = mesh_service.tableau_des_pairs(mesh)['lignes'][0]
    assert ligne['etat'] == 'muet'
    assert 'pare-feu' in ligne['detail']


def test_page_reseau_prive_accessible(client, superuser, entreprise, mesh, monkeypatch):
    monkeypatch.setattr(
        mesh_service, 'etat_interface',
        _etat_fige(active=False, raison="WireGuard n'est pas installé sur ce serveur."),
    )
    client.force_login(superuser)
    reponse = client.get('/orion-admin/ha/reseau-prive/')
    assert reponse.status_code == 200

    corps = reponse.content.decode()
    assert 'Réseau privé' in corps
    # Adresse déduite du rang de ce serveur, affichée sans rien saisir.
    assert '10.10.0.1' in corps


def test_page_enregistre_les_reglages(client, superuser, entreprise, mesh, monkeypatch):
    monkeypatch.setattr(mesh_service, 'etat_interface', _etat_fige(active=False))
    client.force_login(superuser)
    reponse = client.post('/orion-admin/ha/reseau-prive/', {
        'action': 'save', 'mesh_subnet': '10.20.0.0/24', 'mesh_port': 51821,
    })
    assert reponse.status_code == 302

    mesh.refresh_from_db()
    assert mesh.mesh_subnet == '10.20.0.0/24'
    assert mesh.mesh_port == 51821


def test_page_refuse_un_sous_reseau_public(client, superuser, entreprise, mesh, monkeypatch):
    """Une plage publique détournerait du trafic qui ne nous appartient pas."""
    monkeypatch.setattr(mesh_service, 'etat_interface', _etat_fige(active=False))
    client.force_login(superuser)
    reponse = client.post('/orion-admin/ha/reseau-prive/', {
        'action': 'save', 'mesh_subnet': '8.8.8.0/24', 'mesh_port': 51820,
    })
    assert reponse.status_code == 200
    assert 'plage privée' in reponse.content.decode()

    mesh.refresh_from_db()
    assert mesh.mesh_subnet == '10.10.0.0/24'


def test_page_refuse_une_cle_qui_n_en_est_pas_une(
    client, superuser, entreprise, mesh, monkeypatch,
):
    """Une clé invalide écrite dans la configuration laisserait wg-quick
    échouer et l'interface inactive, sans rapport apparent avec la saisie."""
    monkeypatch.setattr(mesh_service, 'etat_interface', _etat_fige(active=False))
    appels = []
    monkeypatch.setattr(
        mesh_service, 'ajouter_pair',
        lambda *a, **k: appels.append(a) or (True, 'ok'),
    )
    client.force_login(superuser)
    reponse = client.post('/orion-admin/ha/reseau-prive/', {
        'action': 'add-peer', 'rang': 2,
        'cle_publique': 'ssh-ed25519 AAAAC3Nz pas-une-cle-wireguard',
    })
    assert reponse.status_code == 200
    assert appels == []
    assert '44 caractères' in reponse.content.decode()


def test_page_declare_un_pair_valide(client, superuser, entreprise, mesh, monkeypatch):
    monkeypatch.setattr(mesh_service, 'etat_interface', _etat_fige(active=False))
    appels = []
    monkeypatch.setattr(
        mesh_service, 'ajouter_pair',
        lambda *a, **k: appels.append(a) or (True, 'Pair de rang 2 ajoute.'),
    )
    client.force_login(superuser)
    cle = 'A' * 43 + '='
    reponse = client.post('/orion-admin/ha/reseau-prive/', {
        'action': 'add-peer', 'rang': 2, 'cle_publique': cle,
        'endpoint': 'serveur2.exemple.fr:51820',
    })
    assert reponse.status_code == 302
    assert appels == [(2, cle, 'serveur2.exemple.fr:51820')]


def test_bash_injoignable_est_dit_clairement(monkeypatch):
    monkeypatch.setattr(mesh_service.os.path, 'exists', lambda chemin: True)

    def _absent(*a, **k):
        raise FileNotFoundError()

    monkeypatch.setattr(mesh_service.subprocess, 'run', _absent)
    ok, sortie = mesh_service.initialiser()
    assert ok is False
    assert 'bash' in sortie


# ── Résolution du script d'exploitation ─────────────────────────────────────
# La page et le script viennent du même dépôt mais arrivent par deux chemins
# différents : le code par `git pull`, les scripts par la mise à jour qui les
# recopie dans /opt/orion/scripts. Un `git pull` seul laissait donc une page
# neuve pilotant un script absent, et tous les boutons répondaient
# « command not found » — message qui ne désigne pas la cause.

def test_repli_sur_la_copie_du_depot(monkeypatch):
    """Le script est forcément là : il est livré par le même commit que la
    page qui l'appelle."""
    monkeypatch.setattr(
        mesh_service.os.path, 'exists',
        lambda chemin: 'deployment' in chemin,
    )
    chemin = mesh_service._chemin_script()
    assert chemin
    assert 'deployment' in chemin
    assert chemin.endswith('orion-mesh.sh')


def test_la_copie_deployee_a_la_priorite(monkeypatch):
    """Celle de /opt/orion/scripts est la version d'exploitation : elle gagne."""
    monkeypatch.setattr(mesh_service.os.path, 'exists', lambda chemin: True)
    assert mesh_service._chemin_script() == mesh_service.SCRIPT_DEPLOYE


def test_aucun_script_donne_un_message_utile(monkeypatch):
    monkeypatch.setattr(mesh_service.os.path, 'exists', lambda chemin: False)
    ok, sortie = mesh_service.initialiser()
    assert ok is False
    assert 'introuvable' in sortie
    assert 'appliance Orion' in sortie


def test_le_script_est_lance_PAR_bash(monkeypatch):
    """Ni le bit exécutable ni la forme du shebang n'entrent alors en jeu.

    Les deux ont déjà cassé ce genre d'appel : un fichier versionné sans bit
    d'exécution, un shebang terminé par un retour chariot.
    """
    monkeypatch.setattr(mesh_service.os.path, 'exists', lambda chemin: True)
    vues = {}

    class _Proc:
        returncode = 0
        stdout = 'fait'
        stderr = ''

    def _faux_run(commande, **kwargs):
        vues['commande'] = commande
        return _Proc()

    monkeypatch.setattr(mesh_service.subprocess, 'run', _faux_run)
    ok, _ = mesh_service.initialiser()

    assert ok is True
    commande = vues['commande']
    assert 'bash' in commande
    assert commande[commande.index('bash') + 1] == mesh_service.SCRIPT_DEPLOYE
    assert commande[-1] == 'init'


def test_les_arguments_ne_sont_jamais_concatenes(monkeypatch):
    """Une clé publique est une saisie extérieure : passée en argument séparé,
    elle ne peut pas être interprétée comme du shell."""
    monkeypatch.setattr(mesh_service.os.path, 'exists', lambda chemin: True)
    vues = {}

    class _Proc:
        returncode = 0
        stdout = ''
        stderr = ''

    monkeypatch.setattr(
        mesh_service.subprocess, 'run',
        lambda commande, **k: (vues.update(commande=commande), _Proc())[1],
    )
    mesh_service.ajouter_pair(2, 'CLE= ; rm -rf /', 'hote:51820')

    commande = vues['commande']
    assert 'CLE= ; rm -rf /' in commande
    assert not any(isinstance(a, str) and a.startswith('add-peer 2') for a in commande)


# ── Refus de se déclarer soi-même comme pair ────────────────────────────────
# WireGuard refuse un pair portant la clé de l'interface, et l'interface reste
# alors arrêtée — donc TOUS les serveurs injoignables, pour une clé collée au
# mauvais endroit. La page affichant la clé locale juste au-dessus du
# formulaire, c'est l'erreur naturelle.

from apps.high_availability.forms import OrionHAPeerForm

CLE_VALIDE = 'A' * 43 + '='
AUTRE_CLE = 'B' * 43 + '='


def test_formulaire_refuse_notre_propre_rang():
    form = OrionHAPeerForm(
        data={'rang': 1, 'cle_publique': AUTRE_CLE},
        rang_local='1', cle_locale=CLE_VALIDE,
    )
    assert not form.is_valid()
    assert 'CE serveur' in str(form.errors['rang'])


def test_formulaire_refuse_notre_propre_cle():
    form = OrionHAPeerForm(
        data={'rang': 2, 'cle_publique': CLE_VALIDE},
        rang_local='1', cle_locale=CLE_VALIDE,
    )
    assert not form.is_valid()
    # Portion sans apostrophe : Django rend form.errors en HTML et echappe
    # les apostrophes en &#x27;, qu'aucune recherche litterale ne retrouve.
    assert 'WireGuard refuse un pair' in str(form.errors['cle_publique'])


def test_formulaire_accepte_un_vrai_pair():
    form = OrionHAPeerForm(
        data={'rang': 2, 'cle_publique': AUTRE_CLE, 'endpoint': 'h:51820'},
        rang_local='1', cle_locale=CLE_VALIDE,
    )
    assert form.is_valid(), form.errors
    assert form.cleaned_data['rang'] == 2


def test_formulaire_sans_contexte_local_reste_utilisable():
    """Avant toute initialisation, la clé locale n'existe pas encore."""
    form = OrionHAPeerForm(data={'rang': 2, 'cle_publique': AUTRE_CLE})
    assert form.is_valid(), form.errors


def test_page_refuse_notre_propre_cle(client, superuser, entreprise, mesh, monkeypatch):
    """Bout en bout : rien n'est écrit, et le message désigne la cause."""
    monkeypatch.setattr(mesh_service, 'etat_interface', _etat_fige(active=True))
    monkeypatch.setattr(mesh_service, 'cle_publique_locale', lambda: CLE_VALIDE)
    appels = []
    monkeypatch.setattr(
        mesh_service, 'ajouter_pair',
        lambda *a, **k: appels.append(a) or (True, 'ok'),
    )
    client.force_login(superuser)
    reponse = client.post('/orion-admin/ha/reseau-prive/', {
        'action': 'add-peer', 'rang': 2, 'cle_publique': CLE_VALIDE,
    })

    assert reponse.status_code == 200
    assert appels == []
    assert 'WireGuard refuse un pair' in reponse.content.decode()


def test_page_refuse_notre_propre_rang(client, superuser, entreprise, mesh, monkeypatch, settings):
    settings.ORION_NODE_PRIORITY = 1
    monkeypatch.setattr(mesh_service, 'etat_interface', _etat_fige(active=True))
    monkeypatch.setattr(mesh_service, 'cle_publique_locale', lambda: CLE_VALIDE)
    appels = []
    monkeypatch.setattr(
        mesh_service, 'ajouter_pair',
        lambda *a, **k: appels.append(a) or (True, 'ok'),
    )
    client.force_login(superuser)
    reponse = client.post('/orion-admin/ha/reseau-prive/', {
        'action': 'add-peer', 'rang': 1, 'cle_publique': AUTRE_CLE,
    })

    assert reponse.status_code == 200
    assert appels == []
    assert 'CE serveur' in reponse.content.decode()
