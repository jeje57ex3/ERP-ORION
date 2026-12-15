# -*- coding: utf-8 -*-
"""Range dans la main-d'œuvre les lignes déjà reprises d'un chantier.

POURQUOI UNE MIGRATION DE DONNÉES, ET PAS SEULEMENT DU CODE

`nature_detail` est arrivé avec la migration 0023, et la reprise de
chantier le pose désormais sur la main-d'œuvre et sur les étapes. Mais
les devis DÉJÀ enregistrés portent des lignes sans déclaration : elles
continuent donc de suivre la déduction, et une étape — unité « forfait »,
pas d'article de catalogue, aucune heure — retombe sur la nature par
défaut, c'est-à-dire dans le cadre des fournitures. Mettre le code à jour
n'y change rien : c'est une donnée, pas un comportement.

COMMENT ON RECONNAÎT CES LIGNES

Par la SECTION qui les précède. La reprise écrit « Main-d'œuvre » et
« Étapes du chantier » comme lignes de section, puis les lignes
correspondantes juste en dessous. Reconnaître une étape à son unité
« forfait » et à son prix nul serait beaucoup plus fragile : un forfait
de déplacement à 0 € saisi à la main le serait aussi, et basculerait en
main-d'œuvre sans que personne l'ait demandé.

Un devis qui n'est pas issu d'une reprise n'a pas ces sections : il n'est
pas touché du tout.

LES DEUX GARDES

1. Une ligne qui porte DÉJÀ une déclaration n'est pas touchée. C'est une
   décision prise à la main, et une migration de données qui l'écrase au
   nom d'un rattrapage est précisément ce qu'une migration ne doit pas
   faire.
2. Les intitulés sont RECOPIÉS ici, et non importés de
   `reprise_de_chantier`. Une migration doit continuer à faire exactement
   ce qu'elle faisait le jour où elle a été écrite : importer la constante
   la ferait changer de sens le jour où l'intitulé change, et rejouer
   l'historique sur une base neuve ne donnerait plus le même résultat.
"""
from django.db import migrations

SECTIONS_DE_MAIN_DOEUVRE = {"Main-d'œuvre", 'Étapes du chantier'}
NATURE = 'action'


def declarer(apps, schema_editor):
    BTPQuoteLine = apps.get_model('btp', 'BTPQuoteLine')

    devis = (BTPQuoteLine.objects
             .filter(is_section=True,
                     description__in=SECTIONS_DE_MAIN_DOEUVRE)
             .values_list('quote_id', flat=True)
             .distinct())

    for quote_id in list(devis):
        a_declarer = []
        dans_le_bloc = False
        # L'ordre du devis, et l'identifiant pour départager : c'est celui
        # dans lequel la reprise a écrit, donc celui qui dit quelle ligne
        # dépend de quelle section.
        for ligne in BTPQuoteLine.objects.filter(
                quote_id=quote_id).order_by('order', 'id'):
            if ligne.is_section:
                dans_le_bloc = ((ligne.description or '').strip()
                                in SECTIONS_DE_MAIN_DOEUVRE)
                continue
            if dans_le_bloc and not (ligne.nature_detail or '').strip():
                a_declarer.append(ligne.pk)

        if a_declarer:
            BTPQuoteLine.objects.filter(pk__in=a_declarer).update(
                nature_detail=NATURE)


def ne_rien_defaire(apps, schema_editor):
    """Irréversible, et c'est volontaire.

    Remettre les déclarations à vide effacerait aussi celles que
    l'exploitant aura posées à la main entre-temps : rien ne distingue
    plus les unes des autres une fois écrites. Un retour en arrière laisse
    donc les lignes rangées, ce qui n'empêche aucune migration antérieure
    de s'appliquer.
    """


class Migration(migrations.Migration):

    dependencies = [
        ('btp', '0023_nature_des_lignes_de_devis'),
    ]

    operations = [
        migrations.RunPython(declarer, ne_rien_defaire),
    ]
