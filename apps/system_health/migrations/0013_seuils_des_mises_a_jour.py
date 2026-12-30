"""Donne un seuil aux deux capteurs de mise à jour.

POURQUOI CES DEUX LIGNES SONT INDISPENSABLES

`_compute_status` rend « unknown » quand aucun `AlertThreshold` n'existe
pour un capteur. Les deux lectures seraient donc collectées, affichées,
et grises — jamais « attention ». C'est le défaut déjà corrigé par la
migration 0011 pour les vingt-cinq autres capteurs ; ces deux-là
n'existaient pas encore à ce moment.

LES VALEURS, ET POURQUOI

  updates_pending > 0 → attention. Une seule version de retard mérite
  d'être vue : elle peut corriger une faille. > 30 → critique : une
  installation à trente commits du dépôt n'est plus la même que celle
  qu'on teste, et son retour en arrière devient hasardeux.

  update_check_age_hours > 26 → attention, > 72 → critique. Mêmes bornes
  que `backup_age_hours`, et pour la même raison : ce capteur ne mesure
  pas les mises à jour, il mesure LE CAPTEUR. À 9999 (jamais vérifié) il
  passe critique, ce qui est le seul message honnête — un détecteur
  arrêté est pire qu'une mise à jour en retard, parce qu'il ne dit rien.

IDEMPOTENTE, ET SANS MARCHE ARRIÈRE DESTRUCTRICE

`get_or_create` sur `sensor_type` : un seuil déjà réglé à la main n'est
pas réécrit. Le retour en arrière ne supprime rien, pour la raison
donnée dans 0011 — défaire la création d'un seuil modifié depuis ferait
plus de dégâts que de laisser une ligne en trop.
"""
from django.db import migrations


# (type de capteur, comparaison, attention, critique)
# Ces deux lignes complètent setup_health_thresholds.DEFAULT_THRESHOLDS ;
# un test vérifie que l'ensemble des migrations et la commande disent la
# même chose.
SEUILS = [
    ('updates_pending',        'gt', 0,  30),
    ('update_check_age_hours', 'gt', 26, 72),
]


def semer(apps, schema_editor):
    AlertThreshold = apps.get_model('system_health', 'AlertThreshold')
    for sensor_type, comparison, attention, critique in SEUILS:
        AlertThreshold.objects.get_or_create(
            sensor_type=sensor_type,
            defaults={
                'comparison': comparison,
                'warning_threshold': attention,
                'critical_threshold': critique,
                'enabled': True,
            },
        )


def ne_rien_defaire(apps, schema_editor):
    """Volontairement vide — voir l'en-tête."""
    return None


class Migration(migrations.Migration):

    dependencies = [
        ('system_health', '0012_alter_sensorreading_sensor_type'),
    ]

    operations = [
        migrations.RunPython(semer, ne_rien_defaire),
    ]
