"""Crée les seuils d'alerte, pour que les capteurs aient quelque chose à dire.

LE DÉFAUT CORRIGÉ

`apps/system_health/services.py` évalue chaque capteur ainsi :

    def _compute_status(sensor_type, value):
        try:
            threshold = AlertThreshold.objects.get(sensor_type=..., enabled=True)
            return threshold.compute_status(value)
        except AlertThreshold.DoesNotExist:
            return 'unknown'

Sans ligne en base, un capteur ne vaut donc jamais « critique », quelle que
soit sa valeur. Et `check_and_alert()` ne regarde que les capteurs
critiques : aucune alerte ne part. Les lectures sont bien prises toutes les
cinq minutes, l'écran les affiche, et rien ne se déclenche.

Les valeurs par défaut existaient pourtant, dans
`manage.py setup_health_thresholds`. Vérifié sur tout le dépôt : AUCUN
appelant — ni script de pose, ni étape de mise à jour, ni migration ; seul
un test l'importe. Une installation neuve n'a donc jamais eu de seuils.
C'est le même défaut que les capteurs non planifiés (0007) et les
sauvegardes non déclenchées (0010) : du code juste que rien n'appelle.

POURQUOI UNE MIGRATION ET NON UNE COMMANDE

Parce qu'une commande suppose un terminal sur le serveur, ce que cette
installation n'a pas. Les horaires de ce projet vivent déjà en base
(`CELERY_BEAT_SCHEDULER` vaut le `DatabaseScheduler`) ; les seuils
l'accompagnent. L'écran Santé système › Seuils reste la référence pour les
modifier ensuite.

CE QUE CETTE MIGRATION NE FAIT PAS

Elle ne touche à aucun seuil déjà saisi : `get_or_create` par `sensor_type`.
Un exploitant qui a baissé « Espace disque libre » à 2 Go le garde à 2 Go.
Et elle ne supprime rien au retour en arrière — défaire la création d'un
seuil qu'on a peut-être modifié depuis ferait plus de dégâts que de laisser
une ligne en trop.
"""
from django.db import migrations


# (type de capteur, comparaison, attention, critique)
# Repris tel quel de setup_health_thresholds.DEFAULT_THRESHOLDS, qui reste
# la source lisible de ces valeurs ; un test vérifie que les deux listes ne
# divergent pas.
SEUILS = [
    # Serveur
    ('cpu_usage',             'gt', 70,    90),
    ('memory_usage',          'gt', 75,    90),
    ('disk_usage',            'gt', 80,    95),
    ('disk_free_gb',          'lt', 5,     2),
    ('disk_usage_max',        'gt', 80,    95),
    ('disk_free_min_gb',      'lt', 5,     2),
    ('load_average',          'gt', 2.0,   4.0),
    ('open_files',            'gt', 1000,  2000),
    # Application
    ('avg_response_ms',       'gt', 800,   2000),
    ('max_response_ms',       'gt', 3000,  8000),
    ('error_rate_pct',        'gt', 1,     5),
    ('slow_requests_1h',      'gt', 20,    100),
    ('requests_per_min',      'gt', 500,   1000),
    # Base de données
    ('db_connections',        'gt', 50,    90),
    ('db_pending_migrations', 'gt', 0,     1),
    ('db_size_gb',            'gt', 10,    20),
    ('db_slow_queries_1h',    'gt', 10,    50),
    # Sauvegardes
    ('backup_age_hours',      'gt', 26,    50),
    ('backup_test_age_days',  'gt', 30,    60),
    # Sécurité
    ('failed_logins_1h',      'gt', 10,    30),
    ('locked_accounts',       'gt', 2,     5),
    ('open_errors',           'gt', 10,    50),
    # File Celery
    ('queue_failed_1h',       'gt', 5,     20),
    ('queue_pending',         'gt', 100,   500),
    ('queue_workers',         'lt', 1,     None),
]


def semer(apps, schema_editor):
    AlertThreshold = apps.get_model('system_health', 'AlertThreshold')
    for sensor_type, comparison, attention, critique in SEUILS:
        AlertThreshold.objects.get_or_create(
            sensor_type=sensor_type,
            defaults={
                'comparison':           comparison,
                'warning_threshold':    attention,
                'critical_threshold':   critique,
                'enabled':              True,
                'escalation_after_min': 30,
            },
        )


def ne_rien_defaire(apps, schema_editor):
    """Retour en arrière volontairement vide : voir l'en-tête."""


class Migration(migrations.Migration):

    dependencies = [
        ('system_health', '0010_planifier_les_sauvegardes'),
    ]

    operations = [
        migrations.RunPython(semer, ne_rien_defaire),
    ]
