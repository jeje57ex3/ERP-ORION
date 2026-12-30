# -*- coding: utf-8 -*-
"""Un catalogue de départ, pour que le plan 3D ne s'ouvre pas vide.

POURQUOI UNE MIGRATION ET NON UNE COMMANDE. Un écran qui s'ouvre sur rien ne
se distingue pas d'un écran en panne : le visiteur voit une colonne vide et
s'en va. La commande de peuplement, elle, demanderait un terminal — ce que
cette installation n'a pas, et ne doit pas avoir.

SEULES LES ENTREPRISES QUI ONT UN SITE ÉLECTRICITÉ sont servies. Peupler
toutes les entreprises mettrait un catalogue de prises dans une société
d'audio ou de cosmétique, qui devrait ensuite l'effacer ligne à ligne.

CE CATALOGUE EST UN POINT DE DÉPART, PAS UNE VÉRITÉ. Les désignations sont
génériques et les marques volontairement vides : inventer « Legrand Céliane
réf. 099xxx » donnerait un catalogue qui a l'air d'être le vôtre sans l'être,
et les prix seraient faux. L'écran « Matériels » de l'ERP sert à les
remplacer par vos vraies références. Rien ici n'est recréé si une entreprise
possède déjà un matériel : la migration ne repasse jamais sur votre travail.

LA MARCHE ARRIÈRE n'efface QUE ce qu'elle a posé, repéré par `slug`. Un
matériel que vous auriez créé avec le même identifiant survivrait donc à un
retour en arrière, et c'est voulu : rien de ce que vous avez saisi ne doit
disparaître parce qu'on redescend d'une version.
"""
from django.db import migrations

BLANC = ('Blanc', '#F2F2F0', '#E3E3DF')
ANTHRACITE = ('Anthracite', '#3A3D42', '#26282C')
TITANE = ('Titane', '#B9BCC0', '#90959B')
NOIR_MAT = ('Noir mat', '#232326', '#131315')
INOX = ('Inox brossé', '#C9CDD2', '#A1A7AE')

PLAQUES = [BLANC, ANTHRACITE, TITANE, NOIR_MAT, INOX]
COFFRETS = [BLANC, ANTHRACITE]

# (slug, désignation, catégorie, icône, support, largeur, hauteur, prix,
#  finitions)
CATALOGUE = [
    ('prise-2p-t', 'Prise 2P+T', 'prise_interrupteur', 'bi-outlet',
     'mur', 80, 80, 38, PLAQUES),
    ('prise-2p-t-double', 'Prise 2P+T double', 'prise_interrupteur',
     'bi-outlet', 'mur', 150, 80, 62, PLAQUES),
    ('interrupteur-va-et-vient', 'Interrupteur va-et-vient',
     'prise_interrupteur', 'bi-toggle-on', 'mur', 80, 80, 34, PLAQUES),
    ('variateur-lumiere', 'Variateur de lumière', 'prise_interrupteur',
     'bi-sliders', 'mur', 80, 80, 72, PLAQUES),
    ('prise-rj45-cat6', 'Prise RJ45 catégorie 6', 'reseau', 'bi-ethernet',
     'mur', 80, 80, 55, PLAQUES),
    ('commande-volet-roulant', 'Commande de volet roulant', 'domotique',
     'bi-arrow-down-up', 'mur', 80, 80, 58, PLAQUES),
    ('thermostat-connecte', 'Thermostat connecté', 'domotique',
     'bi-thermometer-half', 'mur', 100, 100, 180, [BLANC, NOIR_MAT]),
    ('spot-led-encastre', 'Spot LED encastré', 'eclairage', 'bi-lightbulb',
     'plafond', 85, 85, 45, [BLANC, TITANE, NOIR_MAT]),
    ('applique-murale-led', 'Applique murale LED', 'eclairage', 'bi-lamp',
     'mur', 120, 220, 95, [BLANC, ANTHRACITE, INOX]),
    ('detecteur-de-mouvement', 'Détecteur de mouvement', 'alarme',
     'bi-broadcast', 'mur', 70, 70, 88, [BLANC, ANTHRACITE]),
    ('camera-ip', 'Caméra IP', 'alarme', 'bi-camera-video', 'mur',
     110, 70, 240, [BLANC, ANTHRACITE]),
    ('borne-de-recharge-74', 'Borne de recharge 7,4 kW', 'borne_recharge',
     'bi-ev-station', 'mur', 300, 450, 1190, COFFRETS),
    ('tableau-electrique-3-rangees', 'Tableau électrique 3 rangées',
     'tableau', 'bi-grid-3x3', 'mur', 450, 600, 680, COFFRETS),
]

IDENTIFIANTS = [ligne[0] for ligne in CATALOGUE]


def _entreprises_electriciennes(apps):
    Website = apps.get_model('websites', 'Website')
    return sorted(set(
        Website.objects.filter(site_type='electricite')
        .values_list('company_id', flat=True)))


def poser_le_catalogue(apps, schema_editor):
    ElecProduct = apps.get_model('websites', 'ElecProduct')
    ElecProductFinish = apps.get_model('websites', 'ElecProductFinish')

    for company_id in _entreprises_electriciennes(apps):
        # Une entreprise qui a deja saisi un materiel a commence son propre
        # catalogue : on n'y ajoute rien.
        if ElecProduct.objects.filter(company_id=company_id).exists():
            continue

        for rang, (slug, nom, categorie, icone, support,
                   largeur, hauteur, prix, finitions) in enumerate(CATALOGUE):
            produit = ElecProduct.objects.create(
                company_id=company_id, slug=slug, name=nom,
                category=categorie, icon=icone, mounting=support,
                width_mm=largeur, height_mm=hauteur,
                unit_price_ht=prix, position=rang, is_active=True)
            for ordre, (libelle, plaque, mecanisme) in enumerate(finitions):
                ElecProductFinish.objects.create(
                    product=produit, name=libelle, color_hex=plaque,
                    accent_hex=mecanisme, position=ordre,
                    is_default=(ordre == 0))


def retirer_le_catalogue(apps, schema_editor):
    ElecProduct = apps.get_model('websites', 'ElecProduct')
    # Les finitions partent en cascade avec leur produit.
    ElecProduct.objects.filter(slug__in=IDENTIFIANTS).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('websites', '0038_elecproduct_elecproductfinish'),
    ]

    operations = [
        migrations.RunPython(poser_le_catalogue, retirer_le_catalogue),
    ]
