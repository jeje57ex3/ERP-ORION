"""
apps/backups/storage.py — Envoi/lecture des fichiers de sauvegarde vers/depuis
une destination externe (autre disque local, ou partage réseau SMB/CIFS).

Les commandes de sauvegarde (mysqldump, zip) écrivent toujours d'abord un
fichier temporaire local (storage/backups/... — disque toujours disponible,
pas de dépendance réseau pendant l'opération elle-même) ; ce module se
charge ensuite de le publier vers la destination configurée par défaut, si
une destination active existe.

Le partage SMB utilise smbprotocol (client SMB2/3 pur Python, pas de
montage OS requis — fonctionne identiquement en dev Windows et sur
l'appliance Proxmox/Linux en production).
"""
import os
import shutil
import logging
from pathlib import Path

logger = logging.getLogger('backups')


def get_default_destination():
    from .models import BackupDestination
    return BackupDestination.objects.filter(is_active=True, is_default=True).first()


def valider_chemin_local(valeur):
    """Dit pourquoi ce chemin local ne convient pas, ou rend une chaîne vide.

    LE DÉFAUT QUI A REMPLI UN DISQUE DE 145 Go, MESURÉ LE 12/12/2026.

    « D:\\SAUVEGARDE-ERP » avait été saisi dans ce champ — en suivant
    l'exemple que l'écran donnait lui-même. Sous Linux, l'antislash n'est
    pas un séparateur : ce texte est un NOM DE FICHIER RELATIF parfaitement
    valable. `Path(...).mkdir(parents=True)` l'a donc créé sans un mot,
    sous le répertoire de travail du processus, c'est-à-dire
    « /opt/orion/backend/D:\\SAUVEGARDE-ERP ». Les sauvegardes s'y sont
    empilées jusqu'à 101 Go, hors de portée de la purge, jusqu'à remplir le
    disque. Redis, premier service à devoir écrire, est alors passé en
    MISCONF et l'ERP entier a répondu « Server Error (500) » sur toutes ses
    pages.

    POURQUOI `is_absolute` EST LE BON TEST, ET PAS UNE LISTE DE MOTIFS.
    Il dépend de la plateforme, et c'est précisément ce qu'on veut :
    « E:\\Sauvegardes » est absolu sur un poste Windows de développement et
    relatif sur l'appliance Linux, où il ne désigne effectivement rien.
    Aucune liste de préfixes à tenir à jour, et aucun refus à tort sur la
    plateforme où le chemin est légitime.

    LE MESSAGE NOMME LA CONSÉQUENCE, pas seulement la règle. « Chemin
    invalide » aurait laissé l'exploitant chercher ce qui cloche dans un
    chemin qui, sur son poste, est parfaitement correct.
    """
    brut = (valeur or '').strip()
    if not brut:
        return 'Chemin requis pour une destination locale.'

    if Path(brut).is_absolute():
        return ''

    if os.name == 'nt':
        attendu = ('une lettre de lecteur, par exemple E:\\Sauvegardes')
    else:
        attendu = ('« / », par exemple /mnt/sauvegardes')

    return (
        f'« {brut} » n’est pas un chemin absolu sur ce serveur : il y serait '
        'créé comme un sous-dossier de l’ERP, où la purge des anciennes '
        'sauvegardes ne le trouverait jamais — jusqu’à saturer le disque. '
        f'Indiquez un chemin complet, commençant par {attendu}. Un chemin '
        'Windows tel que « D:\\Sauvegardes » ne désigne rien ici.'
    )


def _chemin_local_resolu(chemin):
    """Un chemin local trouvable, même s'il a été écrit avant la validation.

    LES CHEMINS RELATIFS DÉJÀ EN BASE. Avant que `valider_chemin_local`
    n'existe, une destination pouvait porter un chemin relatif, et les
    BackupJob écrits à travers elle ont gardé ce chemin tel quel. Résolu
    depuis le répertoire de travail du worker Celery qui exécute la purge
    — pas forcément celui du worker gunicorn qui l'a écrit —, un tel
    fichier devenait introuvable : ni téléchargeable, ni supprimable. C'est
    ainsi que 101 Go ont survécu à toutes les purges.

    On les résout donc sous BASE_DIR, qui est le répertoire de travail des
    services de l'appliance, donc l'endroit où ils ont réellement été
    écrits. Les chemins déjà absolus ressortent inchangés.

    N'EST PAS APPELÉ POUR UNE DESTINATION SMB : un chemin UNC
    (« \\\\serveur\\partage\\... ») n'est pas absolu au sens de pathlib sous
    POSIX, et le résoudre sous BASE_DIR serait absurde. Chaque appelant
    traite le cas SMB avant d'arriver ici.
    """
    from django.conf import settings

    local = Path(chemin)
    if local.is_absolute():
        return local
    return Path(settings.BASE_DIR) / local


def _smb_session(destination):
    import smbclient
    smbclient.register_session(
        destination.smb_server,
        username=destination.smb_username or None,
        password=destination.smb_password or None,
        # smbprotocol accepte "DOMAIN\\user" — plus simple de laisser le
        # domaine dans smb_username que d'ajouter un paramètre non standard.
    )
    return smbclient


def _smb_remote_path(destination, filename):
    sub = destination.smb_path.strip('\\/').replace('/', '\\')
    base = f'\\\\{destination.smb_server}\\{destination.smb_share}'
    return f'{base}\\{sub}\\{filename}' if sub else f'{base}\\{filename}'


def publish(local_path: str, destination=None) -> str:
    """Envoie le fichier local vers la destination (si configurée) et
    retourne le chemin final à stocker dans BackupJob.file_path. Supprime
    le fichier temporaire local une fois transféré. Si aucune destination
    n'est configurée, laisse le fichier en place et retourne son chemin
    inchangé."""
    destination = destination if destination is not None else get_default_destination()
    if destination is None:
        return local_path

    filename = Path(local_path).name

    if destination.destination_type == 'local':
        # ON REFUSE PLUTÔT QUE DE CRÉER N'IMPORTE QUOI. Le formulaire pose
        # déjà ce contrôle, mais une destination peut venir de l'admin
        # Django, d'une fixture, ou dater d'avant ce contrôle. L'appelant,
        # lui, garde le fichier local et enregistre le message : la
        # sauvegarde n'est pas perdue, et elle dit pourquoi elle n'est pas
        # partie.
        probleme = valider_chemin_local(destination.local_path)
        if probleme:
            raise ValueError(probleme)

        dest_dir = Path(destination.local_path)
        dest_dir.mkdir(parents=True, exist_ok=True)
        final_path = dest_dir / filename
        shutil.move(local_path, final_path)
        return str(final_path)

    if destination.destination_type == 'smb':
        smbclient = _smb_session(destination)
        remote_dir = _smb_remote_path(destination, '').rstrip('\\')
        smbclient.makedirs(remote_dir, exist_ok=True)
        remote_path = _smb_remote_path(destination, filename)
        with open(local_path, 'rb') as src, smbclient.open_file(remote_path, mode='wb') as dst:
            shutil.copyfileobj(src, dst)
        os.remove(local_path)
        return remote_path

    return local_path


def open_read(job):
    """Fichier ouvert en lecture binaire pour un BackupJob, quelle que soit
    sa destination (utilisé par le téléchargement et la restauration)."""
    if job.destination_id and job.destination.destination_type == 'smb':
        smbclient = _smb_session(job.destination)
        return smbclient.open_file(job.file_path, mode='rb')
    return open(_chemin_local_resolu(job.file_path), 'rb')


def path_exists(job) -> bool:
    if not job.file_path:
        return False
    if job.destination_id and job.destination.destination_type == 'smb':
        try:
            smbclient = _smb_session(job.destination)
            return smbclient.path.exists(job.file_path)
        except Exception:
            return False
    return os.path.exists(_chemin_local_resolu(job.file_path))


def delete_file(job):
    if not job.file_path:
        return
    if job.destination_id and job.destination.destination_type == 'smb':
        try:
            smbclient = _smb_session(job.destination)
            smbclient.remove(job.file_path)
        except Exception:
            logger.exception('Suppression SMB impossible pour %s', job.file_path)
        return
    try:
        local = _chemin_local_resolu(job.file_path)
        if os.path.exists(local):
            os.remove(local)
    except OSError:
        logger.exception('Suppression locale impossible pour %s', job.file_path)


def test_destination(destination):
    """Écrit puis supprime un petit fichier témoin. Retourne (ok, message)."""
    probe_name = '.orion_backup_test'
    try:
        if destination.destination_type == 'local':
            # AVANT TOUTE ÉCRITURE, et c'est le cœur du second défaut : ce
            # test créait le dossier et réussissait, puisque `mkdir` réussit
            # sur un nom relatif. Il confirmait donc comme bon le réglage
            # exact qui allait remplir le disque.
            probleme = valider_chemin_local(destination.local_path)
            if probleme:
                return False, probleme

            dest_dir = Path(destination.local_path)
            dest_dir.mkdir(parents=True, exist_ok=True)
            probe = dest_dir / probe_name
            probe.write_text('orion backup connectivity test')
            probe.unlink()
            return True, f'Écriture OK dans {destination.local_path}.'

        if destination.destination_type == 'smb':
            smbclient = _smb_session(destination)
            remote_dir = _smb_remote_path(destination, '').rstrip('\\')
            smbclient.makedirs(remote_dir, exist_ok=True)
            remote_probe = _smb_remote_path(destination, probe_name)
            with smbclient.open_file(remote_probe, mode='wb') as f:
                f.write(b'orion backup connectivity test')
            smbclient.remove(remote_probe)
            return True, f'Connexion et écriture OK sur {destination.smb_unc_root}.'

        return False, 'Type de destination inconnu.'
    except Exception as exc:
        return False, str(exc)
