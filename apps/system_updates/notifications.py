"""Prévenir les administrateurs qu'une mise à jour attend.

DEUX DÉFAUTS CORRIGÉS ICI

1. `notify_update_event` n'était appelée de NULLE PART. Elle existait,
   elle était juste, et aucun chemin du code ne passait par elle.

2. Elle n'aurait de toute façon pas fonctionné : elle créait un
   `SmartAlert` avec `company=None`, or `SmartAlert.company` est un
   ForeignKey NON NULLABLE. L'appel aurait levé une IntegrityError —
   avalée en silence par le `except Exception: pass` qui l'entourait.
   Rien ne serait apparu, et rien ne l'aurait dit.

Le bon destinataire d'une mise à jour disponible n'est pas une
entreprise : c'est l'exploitant de l'installation. On écrit donc dans
`notifications.Notification`, dont la cloche est déjà dans l'en-tête de
toutes les pages, pour chaque superutilisateur actif.

LE COURRIEL EST UN SUPPLÉMENT, PAS LE CANAL

La remise de courriel de cette installation retombe sur localhost:25 où
rien n'écoute. Un envoi qui échoue ne doit donc pas empêcher la
notification interne, qui elle arrive toujours. L'ordre compte : on
écrit en base D'ABORD, on tente le courriel ENSUITE.
"""
import logging

from django.conf import settings

logger = logging.getLogger('system_updates')

LIEN_TABLEAU_DE_BORD = '/orion-admin/system-updates/'


def _destinataires():
    """Les superutilisateurs actifs — les seuls à pouvoir lancer une maj."""
    from django.contrib.auth.models import User
    return list(User.objects.filter(is_superuser=True, is_active=True))


def _url_absolue(chemin):
    base = (getattr(settings, 'ORION_PUBLIC_ERP_URL', '')
            or getattr(settings, 'ORION_PRIMARY_URL', '') or '')
    if not base:
        return chemin
    return base.rstrip('/') + chemin


def notifier_les_admins(titre, message, niveau='info',
                        lien=LIEN_TABLEAU_DE_BORD, courriel=True):
    """Notification interne à tous les admins, puis courriel si demandé.

    Rend le nombre de notifications internes réellement créées : c'est la
    seule mesure qui dit si quelqu'un a été prévenu.
    """
    from apps.notifications.models import Notification

    # NOTIFICATION_TYPES ne contient PAS « success » : une valeur hors
    # choix passerait l'insertion en base sans erreur, puis afficherait
    # une icône vide. On la ramène donc sur « info ».
    correspondance = {
        'info': 'info', 'success': 'info',
        'warning': 'warning', 'error': 'error', 'danger': 'error',
    }
    type_notif = correspondance.get(niveau, 'system')
    priorite = 'high' if niveau in ('warning', 'error', 'danger') else 'normal'

    admins = _destinataires()
    if not admins:
        logger.warning(
            'Mise a jour a signaler mais aucun superutilisateur actif : %s',
            titre)
        return 0

    Notification.objects.bulk_create([
        Notification(
            user=admin,
            title=titre,
            message=message,
            notification_type=type_notif,
            priority=priorite,
            link_url=lien,
            link_label='Ouvrir les mises à jour',
            icon='bi-arrow-repeat',
            source_module='system_updates',
        )
        for admin in admins
    ], ignore_conflicts=True)
    cree = len(admins)

    if courriel:
        _tenter_le_courriel(titre, message, lien, admins)

    return cree


def _tenter_le_courriel(titre, message, lien, admins):
    """Envoi best-effort. Un échec est journalisé, jamais propagé."""
    from apps.system_updates.models import SystemUpdateSettings

    try:
        reglages = SystemUpdateSettings.get_solo()
    except Exception:
        return

    if not reglages.notify_admins:
        return

    adresses = []
    if reglages.notify_email:
        adresses.append(reglages.notify_email)
    adresses.extend(a.email for a in admins if a.email)
    adresses = sorted({a for a in adresses if a})
    if not adresses:
        return

    corps = '%s\n\n%s' % (message, _url_absolue(lien))
    try:
        from django.core.mail import send_mail
        send_mail(
            subject='[Orion ERP] %s' % titre,
            message=corps,
            from_email=getattr(settings, 'DEFAULT_FROM_EMAIL', None),
            recipient_list=adresses,
            fail_silently=False,
        )
    except Exception as exc:
        # On ne remonte pas : la notification interne est déjà partie.
        logger.warning('Courriel de mise a jour non remis (%s)', exc)


def notify_update_event(title, message, level='info'):
    """Ancienne porte d'entrée, conservée et désormais fonctionnelle."""
    try:
        return notifier_les_admins(title, message, niveau=level)
    except Exception as exc:
        logger.exception('Notification de mise a jour impossible : %s', exc)
        return 0
