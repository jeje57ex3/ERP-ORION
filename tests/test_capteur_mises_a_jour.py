"""Le capteur de mises à jour, et la notification qui en part.

CE QUI EST VÉRIFIÉ ICI, ET POURQUOI

`check_for_updates` était juste depuis le début, mais appelée de nulle
part sinon un bouton. Ces tests portent donc moins sur le calcul que sur
LA CHAÎNE : l'horaire existe, la tâche porte le nom que l'horaire
invoque, elle s'abstient quand il faut, elle prévient quand il faut, et
elle ne prévient qu'une fois par version.

Trois pièges sont couverts explicitement :

  * la notification répétée. Une détection toutes les six heures
    produirait quatre bannières par jour pour la même version ;

  * le zéro qui ment. Quand aucune vérification n'a abouti, écrire
    « updates_pending = 0 » afficherait « à jour » alors que l'ERP n'en
    sait rien ;

  * le nom de tâche. Une ligne `PeriodicTask` qui invoque un nom que
    Celery n'enregistre pas ne tourne jamais, et rien ne le dit.
"""
from datetime import timedelta

import pytest
from django.utils import timezone


# ─── Doubles ──────────────────────────────────────────────────────────────

class VerificationFactice:
    """Tient lieu de `SystemUpdateCheck` : seuls ses champs sont lus."""

    def __init__(self, status, commits_behind=0, remote_commit='',
                 current_commit='abcdef1234', branch='main',
                 current_version='1.2.3', changelog='', error_message=''):
        self.status = status
        self.commits_behind = commits_behind
        self.remote_commit = remote_commit
        self.current_commit = current_commit
        self.branch = branch
        self.current_version = current_version
        self.changelog = changelog
        self.error_message = error_message


@pytest.fixture
def reglages(db):
    from apps.system_updates.models import SystemUpdateSettings
    return SystemUpdateSettings.get_solo()


@pytest.fixture
def migrations_jouees(request):
    """Ces tests portent sur des lignes créées par un `RunPython`.

    Lancée avec `--no-migrations`, la suite construit le schéma sans jouer
    les migrations : les tables existent, les données semées non.
    """
    if request.config.getvalue('nomigrations'):
        pytest.skip('demande les migrations : horaire et seuils sont semés '
                    'par des RunPython')


# ─── L'intervalle ─────────────────────────────────────────────────────────

@pytest.mark.django_db
def test_la_premiere_passe_ne_patiente_pas(reglages):
    """Jamais détecté, donc on détecte. Attendre six heures après la pose
    laisserait l'installation aveugle le temps qu'il faut pour qu'un
    correctif compte.
    """
    from apps.system_updates.tasks import intervalle_ecoule

    assert reglages.last_auto_check_at is None
    assert intervalle_ecoule(reglages) is True


@pytest.mark.django_db
def test_l_intervalle_retient_la_passe_suivante(reglages):
    from apps.system_updates.tasks import intervalle_ecoule

    maintenant = timezone.now()
    reglages.auto_check_interval_hours = 6
    reglages.last_auto_check_at = maintenant - timedelta(hours=2)
    assert intervalle_ecoule(reglages, maintenant) is False

    reglages.last_auto_check_at = maintenant - timedelta(hours=6, minutes=1)
    assert intervalle_ecoule(reglages, maintenant) is True


@pytest.mark.django_db
def test_un_intervalle_a_zero_ne_boucle_pas(reglages):
    """`auto_check_interval_hours` est borné à 1 dans le formulaire, mais
    une valeur écrite à 0 en base ferait un `git fetch` par minute.
    """
    from apps.system_updates.tasks import intervalle_ecoule

    maintenant = timezone.now()
    reglages.auto_check_interval_hours = 0
    reglages.last_auto_check_at = maintenant - timedelta(minutes=5)
    assert intervalle_ecoule(reglages, maintenant) is False


# ─── La tâche ─────────────────────────────────────────────────────────────

@pytest.mark.django_db
def test_la_tache_s_abstient_si_la_detection_est_coupee(
        reglages, monkeypatch):
    """Et surtout : elle ne touche PAS au dépôt. L'appel est espionné."""
    from apps.system_updates import services, tasks

    appels = []
    monkeypatch.setattr(
        services, 'check_for_updates',
        lambda user=None: appels.append(user))

    reglages.auto_check_enabled = False
    reglages.save()

    resultat = tasks.detecter_les_mises_a_jour()
    assert 'skipped' in resultat
    assert appels == [], 'le dépôt a été interrogé alors que la détection '\
                         'est désactivée'


@pytest.mark.django_db
def test_la_tache_s_abstient_avant_l_intervalle(reglages, monkeypatch):
    from apps.system_updates import services, tasks

    appels = []
    monkeypatch.setattr(
        services, 'check_for_updates',
        lambda user=None: appels.append(user))

    reglages.auto_check_enabled = True
    reglages.auto_check_interval_hours = 6
    reglages.last_auto_check_at = timezone.now() - timedelta(hours=1)
    reglages.save()

    resultat = tasks.detecter_les_mises_a_jour()
    assert 'skipped' in resultat
    assert appels == []


@pytest.mark.django_db
def test_la_tache_enregistre_son_passage(reglages, monkeypatch, superuser):
    from apps.system_updates import services, tasks

    monkeypatch.setattr(
        services, 'check_for_updates',
        lambda user=None: VerificationFactice('up_to_date'))

    tasks.detecter_les_mises_a_jour()

    reglages.refresh_from_db()
    assert reglages.last_auto_check_at is not None, (
        'sans trace du passage, la passe suivante referait un git fetch '
        "dans l'heure")


# ─── La notification ──────────────────────────────────────────────────────

@pytest.mark.django_db
def test_une_mise_a_jour_previent_chaque_administrateur(reglages, superuser):
    from apps.notifications.models import Notification
    from apps.system_updates.tasks import signaler_la_detection

    check = VerificationFactice('update_available', commits_behind=3,
                               remote_commit='0123456789abcdef')
    resultat = signaler_la_detection(check, reglages)

    assert resultat['notifie'] is True
    notifs = Notification.objects.filter(source_module='system_updates')
    assert notifs.count() == 1
    notif = notifs.first()
    assert notif.user_id == superuser.id
    assert '3' in notif.title
    assert '/orion-admin/system-updates/' == notif.link_url


@pytest.mark.django_db
def test_la_meme_version_n_est_signalee_qu_une_fois(reglages, superuser):
    """LE PIÈGE PRINCIPAL. Une détection toutes les six heures signalerait
    quatre fois par jour la même version, et la cloche cesserait d'être lue.
    """
    from apps.notifications.models import Notification
    from apps.system_updates.tasks import signaler_la_detection

    check = VerificationFactice('update_available', commits_behind=2,
                               remote_commit='aaaa1111bbbb2222')

    signaler_la_detection(check, reglages)
    reglages.refresh_from_db()
    deuxieme = signaler_la_detection(check, reglages)

    assert deuxieme['notifie'] is False
    assert Notification.objects.filter(
        source_module='system_updates').count() == 1


@pytest.mark.django_db
def test_une_version_inedite_est_signalee_a_son_tour(reglages, superuser):
    from apps.notifications.models import Notification
    from apps.system_updates.tasks import signaler_la_detection

    signaler_la_detection(
        VerificationFactice('update_available', commits_behind=1,
                            remote_commit='aaaa1111'), reglages)
    reglages.refresh_from_db()
    signaler_la_detection(
        VerificationFactice('update_available', commits_behind=4,
                            remote_commit='cccc3333'), reglages)

    assert Notification.objects.filter(
        source_module='system_updates').count() == 2


@pytest.mark.django_db
def test_la_mise_a_jour_faite_efface_la_marque(reglages, superuser):
    """Sans cet effacement, une version réapparaissant sous le même commit
    resterait muette — par exemple après un retour en arrière.
    """
    from apps.system_updates.tasks import signaler_la_detection

    signaler_la_detection(
        VerificationFactice('update_available', commits_behind=1,
                            remote_commit='dddd4444'), reglages)
    reglages.refresh_from_db()
    assert reglages.last_notified_commit == 'dddd4444'

    signaler_la_detection(VerificationFactice('up_to_date'), reglages)
    reglages.refresh_from_db()
    assert reglages.last_notified_commit == ''


@pytest.mark.django_db
def test_sans_commit_distant_le_retard_sert_de_cle(reglages, superuser):
    """Un dépôt qui répond sans donner son commit ne doit pas faire
    retomber le dédoublonnage, sinon on notifie à chaque passe.
    """
    from apps.notifications.models import Notification
    from apps.system_updates.tasks import signaler_la_detection

    check = VerificationFactice('update_available', commits_behind=7,
                               remote_commit='')
    signaler_la_detection(check, reglages)
    reglages.refresh_from_db()
    assert reglages.last_notified_commit == 'retard-7'

    signaler_la_detection(check, reglages)
    assert Notification.objects.filter(
        source_module='system_updates').count() == 1


# ─── Les échecs ───────────────────────────────────────────────────────────

@pytest.mark.django_db
def test_un_echec_de_detection_se_dit(reglages, superuser):
    """Ne pas savoir n'est pas être à jour : le silence serait le pire
    message, puisqu'il dissuade d'aller voir.
    """
    from apps.notifications.models import Notification
    from apps.system_updates.tasks import signaler_la_detection

    check = VerificationFactice(
        'failed', error_message='Comparaison impossible avec origin/main.')
    resultat = signaler_la_detection(check, reglages)

    assert resultat['notifie'] is True
    notif = Notification.objects.get(source_module='system_updates')
    assert notif.notification_type == 'warning'
    assert 'origin/main' in notif.message


@pytest.mark.django_db
def test_une_panne_durable_ne_notifie_pas_a_chaque_passe(reglages, superuser):
    from apps.notifications.models import Notification
    from apps.system_updates.tasks import signaler_la_detection

    check = VerificationFactice('failed', error_message='réseau coupé')

    signaler_la_detection(check, reglages)
    reglages.refresh_from_db()
    signaler_la_detection(check, reglages)
    assert Notification.objects.filter(
        source_module='system_updates').count() == 1

    # Vingt-cinq heures plus tard, la panne mérite d'être redite.
    reglages.last_failure_notified_at = timezone.now() - timedelta(hours=25)
    reglages.save()
    signaler_la_detection(check, reglages)
    assert Notification.objects.filter(
        source_module='system_updates').count() == 2


@pytest.mark.django_db
def test_sans_superutilisateur_actif_rien_ne_casse(reglages):
    """Aucun destinataire n'est un cas réel (comptes désactivés). La tâche
    doit le dire, pas lever.
    """
    from apps.system_updates.notifications import notifier_les_admins

    assert notifier_les_admins('titre', 'message') == 0


@pytest.mark.django_db
def test_l_ancienne_porte_d_entree_fonctionne_enfin(reglages, superuser):
    """RÉGRESSION. `notify_update_event` créait un `SmartAlert` avec
    `company=None`, or ce ForeignKey n'est pas nullable : l'IntegrityError
    était avalée par un `except Exception: pass` et rien n'apparaissait.
    """
    from apps.notifications.models import Notification
    from apps.system_updates.notifications import notify_update_event

    assert notify_update_event('Test', 'Corps du message') == 1
    assert Notification.objects.filter(
        source_module='system_updates', title='Test').exists()


# ─── Le capteur de santé ──────────────────────────────────────────────────

@pytest.mark.django_db
def test_jamais_verifie_ne_vaut_pas_a_jour():
    """LE ZÉRO QUI MENT. Écrire « updates_pending = 0 » sans vérification
    afficherait « à jour » alors que l'ERP n'en sait rien.
    """
    from apps.system_health.models import SensorReading
    from apps.system_health.services import collect_update_sensors

    assert collect_update_sensors() is True

    types = set(SensorReading.objects.values_list('sensor_type', flat=True))
    assert 'update_check_age_hours' in types
    assert 'updates_pending' not in types, (
        'un zéro a été écrit alors qu’aucune vérification n’a abouti'
    )
    age = SensorReading.objects.get(sensor_type='update_check_age_hours')
    assert age.value == 9999


@pytest.mark.django_db
def test_le_capteur_reprend_le_dernier_verdict(migrations_jouees):
    from apps.system_health.models import SensorReading
    from apps.system_health.services import collect_update_sensors
    from apps.system_updates.models import SystemUpdateCheck

    SystemUpdateCheck.objects.create(
        status='update_available', commits_behind=5, branch='main',
        current_commit='aaaaaaaaaaaa', remote_commit='bbbbbbbbbbbb')

    assert collect_update_sensors() is True

    retard = SensorReading.objects.get(sensor_type='updates_pending')
    assert retard.value == 5
    # Le seuil est semé par la migration 0013 : sans lui, « unknown ».
    assert retard.status == 'warning'
    assert retard.metadata['commit_distant'] == 'bbbbbbbbbbbb'


@pytest.mark.django_db
def test_une_verification_en_echec_ne_fait_pas_reference():
    """Un `failed` ne dit rien de l'état de l'installation : le capteur ne
    doit pas s'appuyer dessus pour annoncer un retard de zéro.
    """
    from apps.system_health.models import SensorReading
    from apps.system_health.services import collect_update_sensors
    from apps.system_updates.models import SystemUpdateCheck

    SystemUpdateCheck.objects.create(
        status='failed', commits_behind=0, error_message='git muet')

    collect_update_sensors()

    assert not SensorReading.objects.filter(
        sensor_type='updates_pending').exists()
    assert SensorReading.objects.get(
        sensor_type='update_check_age_hours').value == 9999


@pytest.mark.django_db
def test_le_capteur_ne_touche_pas_au_depot(monkeypatch):
    """Il tourne toutes les cinq minutes : un `git fetch` à ce rythme
    interrogerait GitHub 288 fois par jour. On rend le dépôt explosif.
    """
    from apps.system_updates import git_service
    from apps.system_health.services import collect_update_sensors

    def interdit(*a, **k):
        raise AssertionError('le capteur a interrogé le dépôt')

    monkeypatch.setattr(git_service, 'fetch_remote', interdit)
    monkeypatch.setattr(git_service, 'get_remote_commit', interdit)

    assert collect_update_sensors() is True


# ─── La chaîne : horaire, nom de tâche, écran ─────────────────────────────

@pytest.mark.django_db
def test_la_detection_a_un_horaire(migrations_jouees):
    """Sans ligne `PeriodicTask`, la tâche n'est appelée de nulle part —
    exactement le défaut d'origine.
    """
    from django_celery_beat.models import PeriodicTask

    tache = PeriodicTask.objects.filter(
        task='system_updates.detecter_les_mises_a_jour').first()
    assert tache is not None, 'aucun horaire pour la détection'
    assert tache.interval is not None
    assert (tache.interval.every, tache.interval.period) == (1, 'hours')


def test_le_nom_de_la_tache_est_celui_que_celery_enregistre():
    """LE PIÈGE DU NOM. Une ligne d'horaire qui invoque un nom que Celery
    n'enregistre pas ne tourne jamais, et rien ne le signale.
    """
    import importlib

    from apps.system_updates.tasks import detecter_les_mises_a_jour

    migration = importlib.import_module(
        'apps.system_updates.migrations.0005_planifier_la_detection')
    assert detecter_les_mises_a_jour.name == migration.TACHE


def test_la_collecte_globale_appelle_le_capteur():
    """Le capteur doit être dans la passe de collecte, sinon il n'est
    jamais lu — même défaut, un étage plus bas.
    """
    import inspect

    from apps.system_health import tasks

    source = inspect.getsource(tasks.collect_all_sensors)
    assert 'collect_update_sensors' in source


def test_les_deux_capteurs_sont_declares_et_nommes():
    from apps.system_health.models import SENSOR_TYPE_CHOICES
    from apps.system_health.services import _SENSOR_LABELS

    codes = {code for code, _ in SENSOR_TYPE_CHOICES}
    for capteur in ('updates_pending', 'update_check_age_hours'):
        assert capteur in codes, (
            '%s absent de SENSOR_TYPE_CHOICES' % capteur)
        assert capteur in _SENSOR_LABELS, (
            '%s s’afficherait sous son code technique' % capteur)


def test_la_frequence_se_regle_depuis_l_interface():
    """Pas de ligne de commande : l'intervalle doit être un champ du
    formulaire, et non un horaire à éditer en base.
    """
    from apps.system_updates.forms import SystemUpdateSettingsForm

    champs = SystemUpdateSettingsForm().fields
    assert 'auto_check_enabled' in champs
    assert 'auto_check_interval_hours' in champs


@pytest.mark.django_db
def test_l_ecran_dit_l_etat_du_capteur(superuser_client, company, reglages):
    from django.urls import reverse

    reglages.auto_check_enabled = True
    reglages.auto_check_interval_hours = 6
    reglages.save()

    reponse = superuser_client.get(reverse('system_updates:dashboard'))
    assert reponse.status_code == 200
    html = reponse.content.decode('utf-8')
    assert 'Détection automatique active' in html
    assert 'auto_check_interval_hours' in html
