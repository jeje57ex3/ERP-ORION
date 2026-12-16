# -*- coding: utf-8 -*-
"""Coche « Règle protégée » sur la règle qui donne accès à l'ERP.

POURQUOI UN RATTRAPAGE, ET NON UN SIMPLE DÉFAUT DE CHAMP

Le champ naît à False, ce qui est le bon défaut pour une règle nouvelle :
protéger d'office obligerait à décocher avant chaque modification
ordinaire. Mais les règles DÉJÀ en base, elles, ont été créées avant que
la protection existe — dont justement celle de l'ERP. Ajouter le champ ne
protège donc rien tant que personne ne va cocher à la main, et la
première publication reste capable d'emporter l'accès à l'ERP.

CE QU'ELLE NE FAIT PAS

Elle ne coche QUE l'hôte de l'ERP, jamais un site web : séparer les deux
est tout le propos.

Le filtre « protegee=False » est une ÉCONOMIE DE PARCOURS, et non une
garde : cocher ce qui est déjà coché ne changerait rien, et la mutation
l'a confirmé en survivant à son retrait. Il ne préserve donc pas une
décision contraire — une règle de l'ERP volontairement décochée serait
recochée ici. C'est assumé : ce rattrapage ne passe qu'une fois, à la
migration, et l'exploitant peut décocher ensuite depuis l'écran.

L'hôte est recopié ici plutôt qu'importé de `hote_de_l_erp` : une
migration doit donner le même résultat dans dix ans, quand le module
aura changé de nom ou de règle de déduction. Un test vérifie que les deux
restent d'accord.
"""
from django.db import migrations

#: Le même repli que `hote_de_l_erp.HOTE_PAR_DEFAUT`, recopié.
HOTE_DE_L_ERP = 'login.elysiums.fr'


def _nom_d_hote(valeur):
    """Forme comparable d'un nom d'hôte, recopiée de `hote_de_l_erp`."""
    brut = (valeur or '').strip().lower()
    if '//' in brut:
        brut = brut.split('//', 1)[1]
    return brut.split('/')[0].split(':')[0].rstrip('.')


def proteger(apps, schema_editor):
    from django.conf import settings

    TunnelIngressRule = apps.get_model('websites', 'TunnelIngressRule')

    reglage = getattr(settings, 'ORION_PUBLIC_LOGIN_URL', '') or ''
    attendu = _nom_d_hote(reglage) or HOTE_DE_L_ERP
    if not attendu or '.' not in attendu or '*' in attendu:
        # Rien de sûr à désigner : ne rien cocher vaut mieux que protéger
        # un hôte au hasard, qui bloquerait des publications légitimes.
        return

    a_proteger = [
        regle.pk
        for regle in TunnelIngressRule.objects.filter(protegee=False)
        if _nom_d_hote(regle.hostname) == attendu
    ]
    if a_proteger:
        TunnelIngressRule.objects.filter(pk__in=a_proteger).update(protegee=True)


def ne_rien_defaire(apps, schema_editor):
    """Irréversible à dessein : décocher rendrait l'accès à l'ERP de nouveau
    exposé, ce qu'un retour en arrière de migration ne devrait jamais faire
    en silence."""


class Migration(migrations.Migration):

    dependencies = [
        ('websites', '0033_regle_d_ingress_protegee'),
    ]

    operations = [
        migrations.RunPython(proteger, ne_rien_defaire),
    ]
