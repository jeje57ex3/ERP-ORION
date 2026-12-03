# -*- coding: utf-8 -*-
"""L'automate des campagnes : qui est dû, et par paquets.

**CE FICHIER S'APPELLE `tasks.py`, ET CE N'EST PAS UN DÉTAIL.**
`erp_btp/celery.py` appelle `app.autodiscover_tasks()` sans argument :
Celery ne cherche alors QUE le module nommé `tasks` de chaque
application installée. Nommé `tasks_campagnes.py`, ce fichier n'aurait
jamais été importé par le worker : la tâche ne se serait pas
enregistrée, et beat aurait planifié un nom que Celery ignore
(« Received unregistered task »). La ligne `PeriodicTask` aurait
existé, l'écran l'aurait montrée active, et rien ne serait parti.
Vérifié en demandant à Celery la liste de ses tâches.

**CE QUI REND « AUTOMATIQUEMENT » VRAI ICI.** `orion-celery.service` et
`orion-celery-beat.service` sont provisionnés sur l'appliance, et les
horaires vivent en base (`CELERY_BEAT_SCHEDULER` vaut le
`DatabaseScheduler`, et aucun `CELERY_BEAT_SCHEDULE` n'existe dans les
réglages). La ligne `PeriodicTask` est donc posée par une **migration de
données** — comme `apps/system_health/migrations/0007_planifier_les_taches.py`
le fait pour les siennes.

C'est ce qui distingue cette tâche du déclencheur « Planifié (CRON) » de
`apps/smart_automations`, qui existe dans une liste de choix et qu'**aucune
tâche n'appelle** : il ne se déclenche jamais.

**UNE HEURE, PAS UNE MINUTE.** Un courriel commercial n'a pas besoin de
partir à la minute près, et un passage par heure borne les dégâts d'une
campagne mal réglée : au pire, un paquet de cinquante.

**LA TÂCHE NE LÈVE PAS.** Une campagne qui échoue ne doit pas empêcher les
suivantes de partir — ni faire réessayer tout le lot par Celery, ce qui
réécrirait aux destinataires déjà servis de ce passage.
"""

import logging

from celery import shared_task
from django.utils import timezone

journal = logging.getLogger('orion')


def campagnes_dues(maintenant=None):
    """Les campagnes actives dont l'heure est venue.

    `prochain_envoi` VIDE VAUT « DÈS QUE POSSIBLE », et non « jamais » :
    c'est le cas d'une campagne qu'on vient d'activer sans choisir de date,
    et le défaut le plus utile est celui qui fait ce que l'exploitant
    attend après avoir coché « Envoi activé ».
    """
    from apps.crm.models import CampagneEmail

    maintenant = maintenant or timezone.now()
    from django.db.models import Q

    return (CampagneEmail.objects
            .filter(actif=True)
            .filter(Q(prochain_envoi__isnull=True)
                    | Q(prochain_envoi__lte=maintenant))
            .select_related('company')
            .order_by('prochain_envoi', 'pk'))


def _replanifier(campagne, rapport, maintenant):
    """Décide de la suite pour cette campagne.

    TROIS CAS, ET CHACUN A SA RAISON :

    * Il reste des destinataires → on repasse au prochain tour, sans
      toucher au rythme. C'est la reprise du paquet suivant.
    * Terminée et récurrente → on reporte d'une semaine ou d'un mois, et on
      **efface le journal des envois réussis** : sans cela, la prochaine
      lettre d'information n'irait à personne, puisque tout le monde
      figurerait déjà comme servi.
    * Terminée et ponctuelle → on **désactive**. Une campagne « une seule
      fois » qui resterait active repartirait au premier client ajouté
      après coup, des mois plus tard, avec un message périmé.
    """
    from apps.crm.models import JOURS_PAR_CADENCE

    if not rapport['termine']:
        campagne.prochain_envoi = maintenant
        campagne.save(update_fields=['prochain_envoi', 'modifiee_le'])
        return 'paquet suivant'

    if campagne.est_recurrente:
        from datetime import timedelta

        jours = JOURS_PAR_CADENCE[campagne.cadence]
        campagne.prochain_envoi = maintenant + timedelta(days=jours)
        campagne.save(update_fields=['prochain_envoi', 'modifiee_le'])
        campagne.envois.filter(succes=True).delete()
        return 'reportee de %d jours' % jours

    campagne.actif = False
    campagne.prochain_envoi = None
    campagne.save(update_fields=['actif', 'prochain_envoi', 'modifiee_le'])
    return 'terminee et desactivee'


@shared_task(name='crm.envoyer_les_campagnes_dues')
def envoyer_les_campagnes_dues():
    """Envoie un paquet pour chaque campagne due. Rend un compte rendu.

    Le compte rendu est **rendu** et non seulement journalisé : Celery le
    conserve, et c'est ce qu'on lit quand on se demande pourquoi une
    campagne n'est pas partie.
    """
    from apps.crm.services import campagnes as service

    maintenant = timezone.now()
    comptes = {'campagnes': 0, 'partis': 0, 'echoues': 0, 'details': []}

    for campagne in campagnes_dues(maintenant):
        try:
            rapport = service.envoyer_un_paquet(campagne)
            suite = _replanifier(campagne, rapport, maintenant)
        except Exception as exc:
            # UNE CAMPAGNE QUI TOMBE N'ARRÊTE PAS LES AUTRES, et on ne
            # laisse pas Celery réessayer le lot : il réécrirait aux
            # destinataires déjà servis de ce passage.
            journal.warning('Campagne %s en echec : %s', campagne.pk, exc)
            comptes['details'].append({
                'campagne': campagne.pk, 'erreur': str(exc)[:200]})
            continue

        comptes['campagnes'] += 1
        comptes['partis'] += rapport['partis']
        comptes['echoues'] += rapport['echoues']
        comptes['details'].append({
            'campagne': campagne.pk, 'nom': campagne.nom,
            'entreprise': campagne.company.name,
            'partis': rapport['partis'], 'echoues': rapport['echoues'],
            'restants': rapport['restants'], 'suite': suite,
        })

    if comptes['campagnes'] or comptes['details']:
        journal.info('Campagnes : %d traitee(s), %d courriel(s) parti(s)',
                     comptes['campagnes'], comptes['partis'])
    return comptes
