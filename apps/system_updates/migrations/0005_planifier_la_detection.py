"""Met le capteur de mises à jour à l'horaire, qui n'en avait aucun.

LE DÉFAUT CORRIGÉ

`check_for_updates` était complète et juste. Elle n'était appelée que de
deux endroits : le bouton « Vérifier » de la page des mises à jour, et
`manage.py check_updates` — une commande en terminal, donc hors d'usage
sur cette installation. Résultat mesurable : tant que personne n'ouvrait
la page, l'ERP ne savait pas qu'une version l'attendait, et personne
n'était prévenu. Une mise à jour corrigeant une faille pouvait rester
des semaines sans être vue.

C'est le troisième cas du même genre dans ce module de santé, après les
capteurs non planifiés (system_health 0007) et les seuils jamais semés
(system_health 0011) : du code juste que rien n'appelle.

POURQUOI UNE PASSE PAR HEURE ALORS QUE LE RÉGLAGE DIT SIX

Parce que l'horaire vit en base, sans écran pour l'éditer : changer la
période demanderait un terminal, ce que cette installation n'a pas. La
tâche tourne donc toutes les heures et s'abstient d'elle-même tant que
`SystemUpdateSettings.auto_check_interval_hours` n'est pas écoulé. La
fréquence réelle se règle depuis la page des mises à jour, et une passe
qui s'abstient ne coûte qu'une lecture en base — aucun accès réseau.

CE QU'ELLE NE FAIT PAS

Elle ne met rien à jour. `detecter_les_mises_a_jour` fait un `git fetch`
et compare ; elle ne tire pas, ne migre pas, ne redémarre rien. Le
réglage `manual_only`, qui gouverne l'installation, reste donc entier.

IDEMPOTENTE ET RÉVERSIBLE

`get_or_create` sur le nom : rejouer ne crée pas de doublon, et une tâche
que l'exploitant aurait désactivée à la main n'est PAS réactivée. La
marche arrière supprime exactement la ligne créée ici.
"""
from django.db import migrations


NOM = 'Mises à jour — détection automatique'
TACHE = 'system_updates.detecter_les_mises_a_jour'
DESCRIPTION = (
    'Interroge le dépôt et prévient les administrateurs dès qu\'une '
    'version est publiée. La fréquence réelle se règle sur la page des '
    'mises à jour (intervalle de détection) : cette passe horaire '
    's\'abstient tant qu\'il n\'est pas écoulé. Ne met rien à jour.'
)


def planifier(apps, schema_editor):
    IntervalSchedule = apps.get_model('django_celery_beat', 'IntervalSchedule')
    PeriodicTask = apps.get_model('django_celery_beat', 'PeriodicTask')

    intervalle, _ = IntervalSchedule.objects.get_or_create(
        every=1, period='hours')
    PeriodicTask.objects.get_or_create(
        name=NOM,
        defaults={
            'task': TACHE,
            'interval': intervalle,
            'enabled': True,
            'description': DESCRIPTION,
        },
    )


def deplanifier(apps, schema_editor):
    PeriodicTask = apps.get_model('django_celery_beat', 'PeriodicTask')
    PeriodicTask.objects.filter(name=NOM).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('system_updates', '0004_systemupdatesettings_auto_check_enabled_and_more'),
        # Les tables d'horaires doivent exister avant qu'on y écrive.
        ('django_celery_beat', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(planifier, deplanifier),
    ]
