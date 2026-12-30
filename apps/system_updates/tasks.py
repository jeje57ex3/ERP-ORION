"""apps/system_updates/tasks.py — Le capteur de mises à jour.

CE QUE CE FICHIER CORRIGE

`check_for_updates` savait déjà tout faire : récupérer le dépôt, compter
les commits de retard, lire le journal des modifications. Mais elle
n'était appelée que par un bouton. Tant que personne n'ouvrait
« /orion-admin/system-updates/ », l'ERP ignorait qu'une version
l'attendait — y compris une version corrigeant une faille.

Détecter n'est pas installer. Cette tâche ne tire RIEN et ne redémarre
RIEN : elle fait un `git fetch`, compare, et prévient. Le réglage
`manual_only`, qui gouverne l'INSTALLATION, ne la concerne donc pas et
n'est volontairement pas consulté ici.

POURQUOI UNE PASSE PAR HEURE ET NON UN HORAIRE AU PAS VOULU

L'horaire vit dans `django_celery_beat`, en base, sans écran pour
l'éditer : changer la fréquence demanderait un terminal. La tâche tourne
donc toutes les heures et s'abstient d'elle-même tant que
`auto_check_interval_hours` n'est pas écoulé. La fréquence se règle
depuis la page des mises à jour, et la passe horaire ne coûte qu'une
lecture en base quand il n'y a rien à faire.

UNE VERSION, UNE NOTIFICATION

Une détection toutes les six heures signalerait quatre fois par jour la
même version, et au bout d'une semaine l'administrateur ne lirait plus
la cloche. Le dédoublonnage porte sur `remote_commit` : la notification
part au PREMIER constat d'un commit distant inédit, et plus jamais pour
celui-là. Quand la mise à jour est faite, le statut repasse à
« up_to_date » et la marque est effacée — la version suivante sera donc
bien signalée à son tour.
"""
import logging

from celery import shared_task
from django.utils import timezone

logger = logging.getLogger('system_updates')

#: Une détection qui échoue est elle aussi une information — mais une
#: panne de réseau durable ne doit pas produire une alerte par passe.
DELAI_ENTRE_DEUX_ECHECS_SIGNALES = 24  # heures


def intervalle_ecoule(reglages, maintenant=None):
    """Vrai si l'on peut relancer une détection.

    Jamais détecté => vrai. C'est voulu : la toute première passe après
    l'installation doit mesurer, pas attendre six heures.
    """
    if reglages.last_auto_check_at is None:
        return True
    maintenant = maintenant or timezone.now()
    heures = max(1, reglages.auto_check_interval_hours or 1)
    ecoule = (maintenant - reglages.last_auto_check_at).total_seconds() / 3600
    return ecoule >= heures


def _resume_du_journal(changelog, lignes=5):
    if not changelog:
        return ''
    extrait = [l.strip() for l in changelog.splitlines() if l.strip()][:lignes]
    return '\n'.join('• %s' % l for l in extrait)


def signaler_la_detection(check, reglages=None, force=False):
    """Envoie au plus UNE notification pour l'état constaté.

    Rend un dict décrivant ce qui a été fait, pour que la tâche, les
    tests et le journal disent tous la même chose.
    """
    from apps.system_updates.models import SystemUpdateSettings
    from apps.system_updates.notifications import notifier_les_admins

    reglages = reglages or SystemUpdateSettings.get_solo()
    maintenant = timezone.now()

    if check.status == 'update_available':
        # La clé du dédoublonnage. Si le commit distant est inconnu (dépôt
        # répondant sans le donner), on retombe sur le nombre de commits
        # de retard : moins précis, mais toujours mieux que notifier à
        # chaque passe.
        cle = check.remote_commit or 'retard-%s' % check.commits_behind
        if reglages.last_notified_commit == cle and not force:
            return {'notifie': False, 'raison': 'version deja signalee',
                    'cle': cle}

        retard = check.commits_behind
        titre = 'Mise à jour disponible — %s commit%s de retard' % (
            retard, 's' if retard > 1 else '')
        message = (
            "Une nouvelle version d'Orion ERP est publiée sur « %s ».\n"
            'Version installée : %s (%s)\n'
            'Version distante : %s\n'
            '%s commit%s à appliquer.'
            % (check.branch or 'la branche suivie',
               check.current_version or 'inconnue',
               (check.current_commit or '')[:8] or 'inconnu',
               (check.remote_commit or '')[:8] or 'inconnue',
               retard, 's' if retard > 1 else ''))
        resume = _resume_du_journal(check.changelog)
        if resume:
            message += '\n\nDernières modifications :\n%s' % resume

        envoyees = notifier_les_admins(titre, message, niveau='info')

        reglages.last_notified_commit = cle
        reglages.last_notified_at = maintenant
        reglages.save(update_fields=['last_notified_commit',
                                     'last_notified_at'])
        return {'notifie': True, 'destinataires': envoyees, 'cle': cle,
                'retard': retard}

    if check.status == 'failed':
        dernier = reglages.last_failure_notified_at
        if dernier and not force:
            heures = (maintenant - dernier).total_seconds() / 3600
            if heures < DELAI_ENTRE_DEUX_ECHECS_SIGNALES:
                return {'notifie': False,
                        'raison': 'echec deja signale il y a %.1f h' % heures}

        envoyees = notifier_les_admins(
            'Détection de mise à jour impossible',
            "L'ERP n'a pas pu savoir si une mise à jour l'attend.\n\n%s"
            % (check.error_message or 'Aucun détail fourni par git.'),
            niveau='warning')

        reglages.last_failure_notified_at = maintenant
        reglages.save(update_fields=['last_failure_notified_at'])
        return {'notifie': True, 'destinataires': envoyees, 'echec': True}

    if check.status == 'up_to_date':
        # Remise à zéro de la mémoire : la mise à jour a été appliquée (ou
        # la branche a rattrapé son retard). Sans cet effacement, une
        # version qui réapparaîtrait sous le même commit resterait muette.
        champs = []
        if reglages.last_notified_commit:
            reglages.last_notified_commit = ''
            champs.append('last_notified_commit')
        if reglages.last_failure_notified_at:
            reglages.last_failure_notified_at = None
            champs.append('last_failure_notified_at')
        if champs:
            reglages.save(update_fields=champs)
        return {'notifie': False, 'raison': 'a jour'}

    return {'notifie': False, 'raison': 'statut %s' % check.status}


@shared_task(name='system_updates.detecter_les_mises_a_jour',
             bind=True, max_retries=1)
def detecter_les_mises_a_jour(self, force=False):
    """Interroge le dépôt, puis prévient les administrateurs si besoin."""
    from apps.system_updates.models import SystemUpdateSettings
    from apps.system_updates.services import check_for_updates

    try:
        reglages = SystemUpdateSettings.get_solo()

        if not reglages.auto_check_enabled and not force:
            return {'skipped': 'detection automatique desactivee'}

        if not intervalle_ecoule(reglages) and not force:
            return {'skipped': 'intervalle de %sh non ecoule'
                               % reglages.auto_check_interval_hours}

        check = check_for_updates(user=None)

        # On enregistre le passage AVANT de notifier : si la notification
        # échouait, la passe suivante ne referait pas un `git fetch` dans
        # l'heure.
        reglages.last_auto_check_at = timezone.now()
        reglages.save(update_fields=['last_auto_check_at'])

        resultat = signaler_la_detection(check, reglages=reglages)
        logger.info('Detection de mise a jour : %s — %s',
                    check.status, resultat)
        return {'status': check.status,
                'commits_behind': check.commits_behind,
                **resultat}

    except Exception as exc:
        logger.exception('detecter_les_mises_a_jour a echoue : %s', exc)
        raise self.retry(exc=exc, countdown=300)
