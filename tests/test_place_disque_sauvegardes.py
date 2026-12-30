"""Une sauvegarde peut échouer ; elle ne doit pas emporter le serveur.

CE QUI S'EST PASSÉ EN PRODUCTION, LE 12/12/2026

La racine de la VM est tombée à zéro octet libre : 130 Go de sauvegardes
sous `storage/backups`, plus 2,1 Go dans un dossier nommé
« D:\\SAUVEGARDE-ERP » créé par une destination saisie avec un chemin
Windows. À zéro octet, Django ne peut plus écrire de session, Redis ne peut
plus écrire son journal, et toute l'application répond 500 — y compris la
page de connexion, donc y compris l'écran de santé qui montrait le problème.

Trois défauts se sont additionnés, et ces tests couvrent les deux premiers :

1. `apps/backups/services.py` n'a jamais regardé la place restante avant
   d'écrire.
2. `_compute_status()` renvoie « unknown » tant qu'aucun `AlertThreshold`
   n'existe, et la commande qui crée ces lignes n'a aucun appelant : aucun
   capteur n'a donc jamais pu valoir « critique ».
3. (hors de ces tests) l'alerte ne sort pas de l'application qu'elle
   surveille.

CE QUE CES TESTS NE FONT PAS

Ils ne remplissent pas un vrai disque. La place libre est lue par
`shutil.disk_usage` dans `place_libre_go()` ; c'est cette fonction qu'on
remplace. Mesurer le refus vaut mieux que mesurer l'octet.
"""
import pytest

from apps.backups import services


# ─── Le plancher ─────────────────────────────────────────────────────────────

@pytest.mark.django_db
def test_le_plancher_vient_du_seuil_reglable_dans_l_interface():
    """Pas d'un réglage de plus : du seuil que l'écran permet déjà d'éditer."""
    from apps.system_health.models import AlertThreshold

    AlertThreshold.objects.update_or_create(
        sensor_type='disk_free_gb',
        defaults={'comparison': 'lt', 'warning_threshold': 12,
                  'critical_threshold': 3, 'enabled': True},
    )
    assert services.plancher_libre_go() == 12.0


@pytest.mark.django_db
def test_un_seuil_desactive_ne_sert_pas_de_plancher():
    """Désactiver l'alerte ne doit pas désactiver la garde : on retombe sur
    la valeur par défaut, jamais sur « aucun plancher »."""
    from apps.system_health.models import AlertThreshold

    AlertThreshold.objects.update_or_create(
        sensor_type='disk_free_gb',
        defaults={'comparison': 'lt', 'warning_threshold': 12,
                  'critical_threshold': 3, 'enabled': False},
    )
    assert services.plancher_libre_go() == services.PLANCHER_LIBRE_GO_PAR_DEFAUT


@pytest.mark.django_db
def test_sans_aucun_seuil_le_plancher_vaut_la_valeur_par_defaut(settings):
    assert services.plancher_libre_go() == 5.0


# ─── Le refus ────────────────────────────────────────────────────────────────

@pytest.mark.django_db
def test_disque_plein_la_sauvegarde_est_refusee(monkeypatch, tmp_path):
    monkeypatch.setattr(services, 'place_libre_go', lambda chemin: 0.4)
    with pytest.raises(services.EspaceDisqueInsuffisant):
        services.verifier_la_place(tmp_path)


@pytest.mark.django_db
def test_disque_large_la_sauvegarde_passe(monkeypatch, tmp_path):
    monkeypatch.setattr(services, 'place_libre_go', lambda chemin: 120.0)
    services.verifier_la_place(tmp_path)  # ne lève pas


@pytest.mark.django_db
def test_la_taille_attendue_est_retranchee_avant_de_comparer(monkeypatch, tmp_path):
    """40 Go libres paraissent confortables — pas pour une archive de 38 Go.

    C'est exactement le cas qui a rempli le disque : chaque sauvegarde
    passait la veille, et la dernière est partie sur un disque qu'elle ne
    pouvait pas finir de remplir.
    """
    monkeypatch.setattr(services, 'place_libre_go', lambda chemin: 40.0)
    services.verifier_la_place(tmp_path, taille_attendue_go=10.0)
    with pytest.raises(services.EspaceDisqueInsuffisant):
        services.verifier_la_place(tmp_path, taille_attendue_go=38.0)


@pytest.mark.django_db
def test_le_message_de_refus_dit_ou_aller(monkeypatch, tmp_path):
    """Il sera lu dans l'interface par quelqu'un qui n'a pas de terminal."""
    monkeypatch.setattr(services, 'place_libre_go', lambda chemin: 0.4)
    with pytest.raises(services.EspaceDisqueInsuffisant) as refus:
        services.verifier_la_place(tmp_path)
    message = str(refus.value)
    assert 'Disques' in message
    assert 'Seuils' in message
    assert '0.4' in message


# ─── L'estimation ────────────────────────────────────────────────────────────

@pytest.mark.django_db
def test_sans_precedent_on_n_estime_rien():
    """Une première sauvegarde ne doit pas être bloquée par une estimation
    qu'on n'a pas. Le plancher, lui, s'applique quand même."""
    assert services.taille_estimee_go('core_database', None) == 0.0


@pytest.mark.django_db
def test_l_estimation_part_de_la_derniere_reussie():
    from apps.backups.models import BackupJob

    BackupJob.objects.create(
        name='precedente', backup_type='manual', scope='core_database',
        status='success', file_size=2_000_000_000,
    )
    estimee = services.taille_estimee_go('core_database', None)
    assert estimee == pytest.approx(2.0 * services.MARGE_D_ESTIMATION)


@pytest.mark.django_db
def test_une_sauvegarde_ratee_ne_sert_pas_d_estimation():
    """Son fichier est tronqué ou absent : sa taille ne dit rien de la
    prochaine."""
    from apps.backups.models import BackupJob

    BackupJob.objects.create(
        name='ratee', backup_type='manual', scope='core_database',
        status='failed', file_size=9_000_000_000,
    )
    assert services.taille_estimee_go('core_database', None) == 0.0


# ─── Le branchement : la garde est-elle vraiment sur le chemin ? ─────────────

@pytest.mark.django_db
def test_la_sauvegarde_de_base_s_arrete_avant_mysqldump(monkeypatch):
    """La preuve qui compte : mysqldump ne doit même pas être appelé, et la
    ligne doit rester visible dans le Centre sauvegardes avec sa raison."""
    appels = []
    monkeypatch.setattr(services, 'place_libre_go', lambda chemin: 0.2)
    monkeypatch.setattr(services, '_run_mysqldump',
                        lambda *a, **k: appels.append(a) or (True, ''))

    job = services.create_database_backup(scope='core_database')

    assert appels == [], 'mysqldump a tourné alors que le disque est plein'
    assert job.status == 'failed'
    assert 'place' in job.error_message.lower()
    assert job.finished_at is not None


@pytest.mark.django_db
def test_la_sauvegarde_des_medias_s_arrete_aussi(monkeypatch):
    monkeypatch.setattr(services, 'place_libre_go', lambda chemin: 0.2)
    job = services.create_media_backup()
    assert job.status == 'failed'
    assert 'place' in job.error_message.lower()


@pytest.mark.django_db
def test_l_export_portable_s_arrete_aussi(monkeypatch):
    monkeypatch.setattr(services, 'place_libre_go', lambda chemin: 0.2)
    job = services.create_portable_backup()
    assert job.status == 'failed'
    assert 'place' in job.error_message.lower()


@pytest.mark.django_db
def test_l_import_compte_double_la_taille_annoncee(monkeypatch):
    """L'archive est écrite PUIS décompressée à côté : il faut deux fois sa
    taille. C'est ce chemin qui a laissé 556 Mo sur le disque de production.
    """
    from django.core.files.uploadedfile import SimpleUploadedFile

    monkeypatch.setattr(services, 'place_libre_go', lambda chemin: 6.0)

    archive = SimpleUploadedFile('export.zip', b'x')
    # `size` est posé sur l'INSTANCE par SimpleUploadedFile.__init__, à
    # partir du contenu réel : un attribut de classe ne le masque pas, et
    # la garde se serait mesurée sur un octet au lieu de trois giga-octets.
    archive.size = 3_000_000_000
    # 6 Go libres, 3 Go annoncés : 3 Go restants avec un comptage simple,
    # ce qui passerait le plancher de 5 Go de justesse en apparence. En
    # comptant double il ne resterait rien : l'import doit être refusé.
    with pytest.raises(services.EspaceDisqueInsuffisant):
        services.import_portable_backup(archive)


# ─── Les seuils semés par migration ──────────────────────────────────────────

@pytest.fixture
def migrations_jouees(request):
    """Ces deux tests portent sur des lignes créées par un `RunPython`.

    Lancée avec `--no-migrations`, la suite construit le schéma sans jouer
    les migrations : les tables existent, les données semées non. Les voir
    échouer selon le mode d'exécution donnerait un signal faux ; on dit
    donc explicitement ce dont ils ont besoin.
    """
    if request.config.getvalue('nomigrations'):
        pytest.skip('demande les migrations : les seuils sont semés par un '
                    'RunPython (migration system_health 0011)')


@pytest.mark.django_db
def test_les_seuils_existent_sans_qu_on_ait_rien_lance(migrations_jouees):
    """Une installation neuve doit avoir ses seuils. Sans eux,
    `_compute_status` renvoie « unknown » et aucune alerte ne part jamais.
    """
    from apps.system_health.models import AlertThreshold

    for capteur in ('disk_usage', 'disk_free_gb', 'disk_usage_max',
                    'disk_free_min_gb'):
        assert AlertThreshold.objects.filter(
            sensor_type=capteur, enabled=True).exists(), (
            f'aucun seuil pour {capteur} : le capteur ne pourra jamais '
            f'valoir « critique »')


@pytest.mark.django_db
def test_un_disque_a_97_pourcent_est_bien_critique(migrations_jouees):
    """Le bout qui manquait : la valeur mesurée doit produire un statut."""
    from apps.system_health.services import _compute_status

    assert _compute_status('disk_usage', 97) == 'critical'
    assert _compute_status('disk_usage', 85) == 'warning'
    assert _compute_status('disk_usage', 40) == 'ok'


#: Toute migration qui sème des seuils doit figurer ici, sans quoi ses
#: lignes passeraient pour une divergence.
MIGRATIONS_SEMEUSES_DE_SEUILS = [
    'apps.system_health.migrations.0011_semer_les_seuils',
    'apps.system_health.migrations.0013_seuils_des_mises_a_jour',
]


def test_la_migration_et_la_commande_ne_divergent_pas():
    """Deux sources de seuils existent. Si elles s'écartent, une installation
    neuve et une installation rattrapée à la main n'alertent pas pareil.

    La comparaison porte sur un dictionnaire et non sur deux listes : les
    seuils sont semés par PLUSIEURS migrations successives, dont l'ordre
    de concaténation n'a aucune raison de suivre celui de la commande.
    Seules les valeurs comptent.
    """
    import importlib

    from apps.system_health.management.commands.setup_health_thresholds import (
        DEFAULT_THRESHOLDS,
    )

    semes = {}
    for chemin in MIGRATIONS_SEMEUSES_DE_SEUILS:
        migration = importlib.import_module(chemin)
        for ligne in migration.SEUILS:
            assert ligne[0] not in semes, (
                'le seuil %s est semé par deux migrations' % ligne[0])
            semes[ligne[0]] = tuple(ligne)

    attendus = {ligne[0]: tuple(ligne) for ligne in DEFAULT_THRESHOLDS}

    assert semes == attendus, (
        'les seuils semés par les migrations et ceux de '
        'setup_health_thresholds ont divergé ; manquants côté migrations : '
        '%s' % sorted(set(attendus) - set(semes)))
