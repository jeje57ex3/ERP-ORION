"""« Mes sauvegardes vont sur D:\\SAUVEGARDE-ERP » — et le disque s'est rempli.

CE QUI S'EST PASSÉ, MESURÉ LE 12/12/2026 SUR L'APPLIANCE DE PRODUCTION.

Le champ « Chemin local » de l'écran des destinations de sauvegarde avait
reçu « D:\\SAUVEGARDE-ERP », en suivant l'exemple que l'écran donnait
lui-même : « Ex: E:\\Sauvegardes (Windows) ou /mnt/backup-disk (Linux) ».

Sous Linux, l'antislash n'est pas un séparateur de chemin. « D:\\SAUVEGARDE-ERP »
est donc un NOM DE FICHIER RELATIF parfaitement valable, et
`Path(...).mkdir(parents=True, exist_ok=True)` l'a créé sans un mot — sous
le répertoire de travail du processus, c'est-à-dire
« /opt/orion/backend/D:\\SAUVEGARDE-ERP ».

TROIS MÉCANISMES ONT ENSUITE CONSPIRÉ :

  1. rien ne validait le chemin à la saisie ;
  2. le bouton « Tester » RÉUSSISSAIT, puisque `mkdir` réussit — il
     confirmait donc comme bon le réglage qui allait remplir le disque ;
  3. la purge cherchait ces fichiers par un chemin relatif, résolu depuis
     le répertoire de travail du worker Celery et non celui du worker
     gunicorn qui les avait écrits : elle ne les trouvait jamais.

101 Go s'y sont empilés. Le disque a atteint 100 %. Redis, premier service
à devoir écrire, est passé en « MISCONF ... stop-writes-on-bgsave-error »,
et comme le premier middleware de la chaîne écrit dans le cache, l'ERP
entier a répondu « Server Error (500) » sur toutes ses pages, y compris
depuis l'adresse IP interne.

POURQUOI CES TESTS NE CITENT PAS « D:\\... » PARTOUT

Un chemin n'est absolu que relativement à une plateforme : « D:\\x » est
absolu sur le poste Windows où l'on développe et relatif sur l'appliance
Linux où l'on déploie. Un test qui exigerait son refus échouerait donc en
développement. On teste l'invariant réel — « ce qui n'est pas absolu ICI
est refusé » — et le cas Windows-sur-Linux a son propre test, ignoré
ailleurs.
"""
import os
from pathlib import Path

import pytest


# Un nom relatif sur TOUTES les plateformes, pour les tests génériques.
RELATIF_PARTOUT = 'sauvegardes-erp'

# Le chemin réellement saisi en production.
CHEMIN_DE_PRODUCTION = 'D:\\SAUVEGARDE-ERP'

ABSOLU_ICI = 'C:\\Sauvegardes' if os.name == 'nt' else '/mnt/sauvegardes'


def _destination(chemin, type_de_destination='local'):
    """Une destination NON ENREGISTRÉE : aucun de ces tests n'a besoin de la base."""
    from apps.backups.models import BackupDestination

    return BackupDestination(name='Disque de sauvegarde',
                             destination_type=type_de_destination,
                             local_path=chemin)


# ── 1. La règle elle-même ────────────────────────────────────────────────────

def test_un_chemin_absolu_est_accepte():
    from apps.backups.storage import valider_chemin_local

    assert valider_chemin_local(ABSOLU_ICI) == ''


def test_un_chemin_relatif_est_refuse():
    from apps.backups.storage import valider_chemin_local

    assert valider_chemin_local(RELATIF_PARTOUT) != ''


def test_un_chemin_vide_est_refuse():
    from apps.backups.storage import valider_chemin_local

    assert valider_chemin_local('') != ''
    assert valider_chemin_local(None) != ''
    assert valider_chemin_local('   ') != ''


@pytest.mark.skipif(os.name == 'nt',
                    reason='« D:\\x » EST absolu sur Windows : le refuser '
                           'y serait un faux refus. Ce test décrit '
                           "l'appliance, qui est toujours Linux.")
def test_le_chemin_saisi_en_production_est_refuse_sur_linux():
    """LE CAS MESURÉ, repris tel quel."""
    from apps.backups.storage import valider_chemin_local

    assert valider_chemin_local(CHEMIN_DE_PRODUCTION) != '', (
        'le chemin exact qui a rempli un disque de 145 Go passe encore')


def test_le_message_nomme_la_consequence_et_pas_seulement_la_regle():
    """« Chemin invalide » aurait laissé l'exploitant chercher longtemps.

    Sur son poste, le chemin qu'il a saisi est parfaitement correct. Le
    message doit donc dire ce qui se passerait ICI, et quoi saisir à la
    place.
    """
    from apps.backups.storage import valider_chemin_local

    message = valider_chemin_local(RELATIF_PARTOUT)

    assert RELATIF_PARTOUT in message, 'le message ne cite pas le chemin saisi'
    assert 'sous-dossier' in message, (
        'le message ne dit pas que le dossier serait cree sous l’ERP')
    assert 'purge' in message, (
        'le message ne dit pas que la purge ne le trouverait pas — c’est '
        'pourtant la raison pour laquelle le disque s’est rempli')


# ── 2. Le bouton « Tester » ──────────────────────────────────────────────────

def test_le_bouton_tester_refuse_au_lieu_de_confirmer(tmp_path, monkeypatch):
    """LE DEUXIÈME DÉFAUT, et le plus trompeur des trois.

    Le test écrivait un fichier témoin après un `mkdir(parents=True)`. Sur
    un chemin relatif, les deux réussissent : l'écran annonçait « Écriture
    OK » sur le réglage même qui allait saturer le disque.
    """
    from apps.backups.storage import test_destination

    monkeypatch.chdir(tmp_path)
    ok, message = test_destination(_destination(RELATIF_PARTOUT))

    assert ok is False, 'le test de destination confirme encore un chemin relatif'
    assert 'sous-dossier' in message


def test_le_bouton_tester_ne_cree_rien_quand_il_refuse(tmp_path, monkeypatch):
    """Refuser APRÈS avoir créé le dossier ne servirait à rien : le dossier
    parasite serait déjà là, et les sauvegardes suivantes le rempliraient."""
    from apps.backups.storage import test_destination

    monkeypatch.chdir(tmp_path)
    test_destination(_destination(RELATIF_PARTOUT))

    assert not (tmp_path / RELATIF_PARTOUT).exists(), (
        'le dossier parasite a ete cree avant le refus')


# ── 3. La publication ────────────────────────────────────────────────────────

def test_la_publication_refuse_un_chemin_relatif(tmp_path, monkeypatch):
    """Le formulaire n'est pas le seul chemin d'entrée : l'admin Django,
    une fixture, ou une destination enregistrée avant ce contrôle."""
    from apps.backups.storage import publish

    monkeypatch.chdir(tmp_path)
    fichier = tmp_path / 'orion_backup.sql.gz'
    fichier.write_bytes(b'donnees')

    with pytest.raises(ValueError):
        publish(str(fichier), destination=_destination(RELATIF_PARTOUT))


def test_la_sauvegarde_locale_survit_au_refus(tmp_path, monkeypatch):
    """ON NE PERD PAS LA SAUVEGARDE EN REFUSANT DE LA DÉPLACER.

    L'appelant garde le fichier local et enregistre le message dans
    `BackupJob.error_message`. Un refus qui détruirait la sauvegarde serait
    pire que le défaut corrigé.
    """
    from apps.backups.storage import publish

    monkeypatch.chdir(tmp_path)
    fichier = tmp_path / 'orion_backup.sql.gz'
    fichier.write_bytes(b'donnees')

    with pytest.raises(ValueError):
        publish(str(fichier), destination=_destination(RELATIF_PARTOUT))

    assert fichier.exists(), 'la sauvegarde a ete perdue en refusant la destination'
    assert fichier.read_bytes() == b'donnees'


def test_une_destination_absolue_fonctionne_toujours(tmp_path):
    """La correction ne doit pas casser le cas nominal."""
    from apps.backups.storage import publish

    source = tmp_path / 'orion_backup.sql.gz'
    source.write_bytes(b'donnees')
    cible = tmp_path / 'cible'

    final = publish(str(source), destination=_destination(str(cible)))

    assert Path(final) == cible / 'orion_backup.sql.gz'
    assert Path(final).read_bytes() == b'donnees'
    assert not source.exists(), 'le fichier temporaire local n’a pas ete deplace'


# ── 4. Retrouver ce qui a déjà été écrit de travers ──────────────────────────

def test_un_chemin_relatif_deja_en_base_est_resolu_sous_base_dir():
    """LES 101 Go EXISTANTS.

    Les BackupJob écrits avant ce contrôle portent toujours leur chemin
    relatif. Sans résolution, la purge ne les trouve pas et ils survivent à
    tout — c'est exactement ce qui est arrivé.

    AVEC UN CHEMIN RELATIF *ICI*, ET C'EST UNE CORRECTION DU TEST. La
    première version utilisait « D:\\SAUVEGARDE-ERP », qui est absolu sur
    Windows. La fonction le rendait donc inchangé, et l'attendu
    `Path(BASE_DIR) / 'D:\\...'` valait lui aussi « D:\\... » puisque pathlib
    remplace la base dès qu'on lui concatène un autre lecteur. Les deux
    côtés étaient égaux quelle que soit l'implémentation : constaté par
    mutation, le test passait même en supprimant la résolution.
    """
    from django.conf import settings
    from apps.backups.storage import _chemin_local_resolu

    resolu = _chemin_local_resolu(f'{RELATIF_PARTOUT}/orion_backup.sql.gz')

    assert resolu == Path(settings.BASE_DIR) / RELATIF_PARTOUT / 'orion_backup.sql.gz'


@pytest.mark.skipif(os.name == 'nt',
                    reason='« D:\\x » est absolu sur Windows, donc rien n’y '
                           'est a resoudre. Ce test decrit l’appliance.')
def test_le_chemin_de_production_est_resolu_sous_base_dir_sur_linux():
    """LE CAS MESURÉ : c'est ainsi que la purge retrouvera les 101 Go."""
    from django.conf import settings
    from apps.backups.storage import _chemin_local_resolu

    resolu = _chemin_local_resolu(f'{CHEMIN_DE_PRODUCTION}/orion_backup.sql.gz')

    assert resolu == (Path(settings.BASE_DIR) / CHEMIN_DE_PRODUCTION
                      / 'orion_backup.sql.gz')


def test_un_chemin_absolu_ressort_inchange():
    from apps.backups.storage import _chemin_local_resolu

    assert _chemin_local_resolu(ABSOLU_ICI) == Path(ABSOLU_ICI)


# ── 5. La purge et le partage réseau ─────────────────────────────────────────

@pytest.mark.django_db
def test_la_purge_passe_par_le_helper_qui_connait_le_smb():
    """LE QUATRIÈME DÉFAUT, trouvé en corrigeant les trois autres.

    La purge appelait `os.remove(job.file_path)` en direct. Sur une
    destination SMB, `file_path` est un chemin UNC : `os.remove` échouait,
    l'exception était avalée par un `except OSError: pass`, et la ligne en
    base était supprimée quand même. Le fichier restait donc sur le partage
    réseau pour toujours, sans plus rien en base pour le désigner — une
    fuite silencieuse et définitive.
    """
    from datetime import timedelta
    from unittest.mock import patch

    from django.utils import timezone

    from apps.core.models import Company
    from apps.backups.models import BackupJob, BackupSchedule
    from apps.backups.services import cleanup_old_backups

    entreprise = Company.objects.create(name='Volt SARL', slug='volt-purge')
    BackupSchedule.objects.create(
        company=entreprise, name='Quotidienne', scope='company_database',
        frequency='daily', retention_days=7, is_active=True,
    )
    travail = BackupJob.objects.create(
        company=entreprise, name='vieille', backup_type='automatic',
        scope='company_database', status='success',
        file_path='\\\\nas.local\\sauvegardes\\orion_backup.sql.gz',
    )
    BackupJob.objects.filter(pk=travail.pk).update(
        created_at=timezone.now() - timedelta(days=30))

    # ON RELÈVE LE pk PENDANT L'APPEL, et non après. `job.delete()` remet
    # `pk` à None sur l'instance, et le mock n'en garde qu'une référence :
    # relu à la fin, le pk vaut None et l'assertion mesure autre chose que
    # ce qu'elle annonce.
    vus = []
    with patch('apps.backups.storage.delete_file',
               side_effect=lambda job: vus.append(job.pk)) as supprimer:
        supprimes = cleanup_old_backups()

    assert supprimes == 1
    assert supprimer.call_count == 1, (
        'la purge ne passe pas par storage.delete_file : un fichier SMB '
        'resterait sur le partage pour toujours')
    assert vus == [travail.pk]


# ── 6. L'écran ne propose plus l'exemple qui a causé le défaut ───────────────

def test_l_ecran_ne_propose_plus_un_chemin_windows_en_exemple():
    """L'EXPLOITANT A SUIVI L'EXEMPLE QU'ON LUI DONNAIT.

    Le reproche ne lui revient pas : l'aide du champ disait « Ex:
    E:\\Sauvegardes (Windows) ». Tant que cet exemple reste, la validation
    ne fait que refuser ce que le logiciel suggère — on corrige donc les
    deux.
    """
    from apps.backups.forms import BackupDestinationForm
    from apps.backups.models import BackupDestination

    aide = BackupDestination._meta.get_field('local_path').help_text
    gabarit = BackupDestinationForm.Meta.widgets['local_path'].attrs.get(
        'placeholder', '')

    assert 'E:\\Sauvegardes' not in aide
    assert 'E:\\Sauvegardes' not in gabarit
    assert 'ABSOLU' in aide, (
        'l’aide du champ ne dit pas que le chemin doit etre absolu')


@pytest.mark.django_db
def test_le_formulaire_refuse_le_chemin_relatif():
    from apps.backups.forms import BackupDestinationForm

    formulaire = BackupDestinationForm(data={
        'name': 'Disque de sauvegarde',
        'destination_type': 'local',
        'local_path': RELATIF_PARTOUT,
        'is_active': True,
    })

    assert not formulaire.is_valid()
    assert 'local_path' in formulaire.errors
    assert 'sous-dossier' in ' '.join(formulaire.errors['local_path'])


@pytest.mark.django_db
def test_le_formulaire_accepte_un_chemin_absolu():
    """Le cas nominal reste passant — sans quoi la correction aurait rendu
    l'écran inutilisable."""
    from apps.backups.forms import BackupDestinationForm

    formulaire = BackupDestinationForm(data={
        'name': 'Disque de sauvegarde',
        'destination_type': 'local',
        'local_path': ABSOLU_ICI,
        'is_active': True,
    })

    assert formulaire.is_valid(), formulaire.errors
