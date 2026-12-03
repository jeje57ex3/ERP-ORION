# -*- coding: utf-8 -*-
"""Pose la ligne `PeriodicTask` qui fait partir les campagnes.

**POURQUOI UNE MIGRATION ET NON UN RÉGLAGE.** `CELERY_BEAT_SCHEDULER` vaut
`django_celery_beat.schedulers:DatabaseScheduler` et aucun
`CELERY_BEAT_SCHEDULE` n'existe dans les réglages : **tous les horaires de
ce projet vivent en base.** Une migration de données les pose, et une mise
à jour les applique sans qu'on ouvre un terminal — ce que les règles de ce
projet exigent pour toute fonction d'exploitation.

C'est le même montage que `apps/system_health/migrations/0007_planifier_les_taches.py`,
et il est repris tel quel plutôt que réinventé.

**UNE HEURE.** Un courriel commercial n'a pas besoin de partir à la minute
près, et un passage par heure borne les dégâts d'une campagne mal réglée :
au pire un paquet de cinquante avant qu'on la désactive.

**`enabled=True`, MAIS AUCUNE CAMPAGNE N'EST ACTIVE PAR DÉFAUT.** C'est
l'automate qu'on allume, pas les envois : `CampagneEmail.actif` vaut faux
à la création. Cette migration ne fait donc partir aucun message — elle
rend seulement possible qu'un message parte quand quelqu'un l'aura voulu.
"""

from django.db import migrations

NOM = 'Campagnes commerciales — envoi des campagnes dues'
TACHE = 'crm.envoyer_les_campagnes_dues'


def planifier(apps, schema_editor):
    # Les modèles passent par `apps` et non par un import direct : une
    # migration doit voir le schéma TEL QU'IL ÉTAIT.
    IntervalSchedule = apps.get_model('django_celery_beat', 'IntervalSchedule')
    PeriodicTask = apps.get_model('django_celery_beat', 'PeriodicTask')

    intervalle, _cree = IntervalSchedule.objects.get_or_create(
        every=1, period='hours')
    PeriodicTask.objects.get_or_create(
        name=NOM,
        defaults={
            'task': TACHE,
            'interval': intervalle,
            'enabled': True,
            'description': (
                'Envoie un paquet de 50 courriels pour chaque campagne '
                'active dont l’heure est venue. Les campagnes se règlent '
                'dans CRM › Campagnes.'),
        },
    )


def deplanifier(apps, schema_editor):
    PeriodicTask = apps.get_model('django_celery_beat', 'PeriodicTask')
    PeriodicTask.objects.filter(name=NOM).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('crm', '0006_campagneemail_envoidecampagne_desabonnementemail'),
        ('django_celery_beat', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(planifier, deplanifier),
    ]
