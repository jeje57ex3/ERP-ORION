# -*- coding: utf-8 -*-
"""Le catalogue des matériels électriques posés sur le plan 3D.

POURQUOI UN CATALOGUE À PART, et non les 16 équipements du configurateur.

`electricite_wizard_views.EQUIPMENT_CHOICES` énumère des FAMILLES — « prises »,
« interrupteurs », « RJ45 ». Cela suffisait à cocher des cases ; cela ne
suffit pas à dessiner. Sur un mur, le visiteur ne pose pas « une prise » : il
pose UNE RÉFÉRENCE, avec une finition, et c'est la finition qui se voit.

Deux modèles, et la séparation n'est pas cosmétique :

* `ElecProduct` — ce qu'on installe : une référence, une marque, un prix, une
  catégorie de chiffrage, et des dimensions réelles en millimètres (le plan
  est à l'échelle, donc une plaque double ne peut pas occuper la même place
  qu'une simple).
* `ElecProductFinish` — la même référence en blanc, en titane, en graphite.
  Même pose, même encombrement, un supplément de prix parfois, et surtout
  DEUX COULEURS qui servent à la dessiner.

CE QUE LE 3D EXIGE DU MODÈLE, et qu'un catalogue « papier » n'aurait pas :

1. `mounting` — un spot ne se pose pas sur un mur, une borne de recharge ne
   se pose pas au plafond. Sans cette information, le visiteur colle des
   détecteurs de fumée sur les plinthes.
2. `width_mm` / `height_mm` — l'échelle. Le mur fait 2,50 m de haut ; une
   plaque de 80 mm doit en occuper 80/2500.
3. `color_hex` et `accent_hex` — la plaque et son centre. Une seule couleur
   donne un carré plat qui ne ressemble à rien ; deux donnent un objet.

MULTI-ENTREPRISE. `ElecProduct.company` cloisonne le catalogue. La finition
n'a PAS de `company` : elle la tient de son produit, et l'ajouter ouvrirait
la porte à une finition d'une entreprise rattachée au produit d'une autre —
le genre d'incohérence qu'aucune contrainte ne rattrape ensuite. Les
formulaires bornent le queryset du produit à l'entreprise active.
"""
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils.text import slugify

from apps.core.models import Company


# Les catégories de chiffrage sont CELLES DE LA BIBLIOTHÈQUE DE PRIX
# (`apps.btp.models.ElectricityPriceLibrary.CATEGORY_CHOICES`), recopiées ici
# sans import pour ne pas faire dépendre `websites` de `btp` au chargement des
# modèles. `tests/test_plan_3d_electricite.py` compare les deux listes et
# échoue si elles divergent : une catégorie inventée ici ne trouverait aucun
# prix, et le matériel serait pose gratuitement sur le devis.
CATEGORIES_DE_CHIFFRAGE = [
    ('prise_interrupteur', 'Prise / Interrupteur'),
    ('eclairage', 'Éclairage'),
    ('reseau', 'Réseau informatique'),
    ('domotique', 'Domotique'),
    ('alarme', 'Alarme / Sécurité'),
    ('borne_recharge', 'Borne de recharge'),
    ('tableau', 'Tableau électrique'),
    ('chauffage', 'Chauffage électrique'),
    ('vmc', 'VMC'),
    ('autre', 'Autre'),
]

# Où l'objet peut se poser. Le plan refuse les autres surfaces.
SUPPORTS = [
    ('mur', 'Mur'),
    ('plafond', 'Plafond'),
    ('sol', 'Sol'),
    ('exterieur', 'Façade extérieure'),
]

# La hauteur de pose habituelle, en millimètres depuis le sol fini. Sert de
# valeur de départ quand le visiteur dépose l'objet : une prise atterrit à
# 30 cm, un interrupteur à 1,10 m. Il peut ensuite la déplacer.
HAUTEUR_PAR_DEFAUT = {
    'prise_interrupteur': 300,
    'reseau': 300,
    'eclairage': 2400,
    'domotique': 1100,
    'alarme': 2200,
    'borne_recharge': 1200,
    'tableau': 1400,
    'chauffage': 300,
    'vmc': 2300,
    'autre': 1100,
}


class ElecProduct(models.Model):
    """Une référence posable sur le plan."""

    company = models.ForeignKey(
        Company, on_delete=models.CASCADE,
        related_name='elec_products', verbose_name='Entreprise')

    name = models.CharField('Désignation', max_length=160)
    slug = models.SlugField('Identifiant', max_length=180, blank=True)
    brand = models.CharField('Marque', max_length=80, blank=True)
    reference = models.CharField('Référence', max_length=80, blank=True)
    description = models.CharField('Description courte', max_length=250,
                                   blank=True)

    category = models.CharField(
        'Catégorie de chiffrage', max_length=30,
        choices=CATEGORIES_DE_CHIFFRAGE, default='prise_interrupteur',
        help_text='Détermine la ligne de prix utilisée dans le pré-devis.')
    mounting = models.CharField('Support', max_length=12, choices=SUPPORTS,
                                default='mur')

    # L'IMAGE PASSE AVANT TOUT LE RESTE, ET LE RESTE SURVIT.
    #
    # Une photographie détourée du produit est ce qui montre réellement à
    # quoi ressemble un appareillage : aucun dessin en CSS ne distingue un
    # va-et-vient d'un variateur. Mais elle est FACULTATIVE à dessein — un
    # catalogue de quarante références ne peut pas rester invisible tant
    # que quarante fichiers n'ont pas été fournis. Sans image, l'écran
    # retombe sur la plaque dessinée dans la finition choisie, comme avant.
    #
    # `websites/` est déjà un préfixe PUBLIC de la politique d'accès aux
    # médias (apps/core/media_access.py) : ces images sont faites pour être
    # vues par les visiteurs anonymes de la vitrine, c'est leur fonction.
    image = models.ImageField(
        'Image du produit', upload_to='websites/catalogue_elec/',
        blank=True, null=True,
        help_text='Photo détourée sur fond transparent (PNG), vue de face. '
                  'Facultatif : sans image, le matériel est dessiné.')

    # L'ICÔNE SERT ENCORE, et elle est le dernier recours : elle habille la
    # liste de gauche quand aucune image n'a été fournie.
    icon = models.CharField('Icône', max_length=60, default='bi-outlet',
                            help_text='Classe Bootstrap Icons, ex. bi-outlet. '
                                      'Utilisée seulement sans image.')

    width_mm = models.PositiveIntegerField(
        'Largeur (mm)', default=80,
        validators=[MinValueValidator(10), MaxValueValidator(3000)])
    height_mm = models.PositiveIntegerField(
        'Hauteur (mm)', default=80,
        validators=[MinValueValidator(10), MaxValueValidator(3000)])

    unit_price_ht = models.DecimalField(
        'Prix unitaire HT', max_digits=10, decimal_places=2, default=0,
        help_text='Fourniture et pose. Laisser à 0 pour utiliser la '
                  'bibliothèque de prix de la catégorie.')

    is_active = models.BooleanField('Actif', default=True)
    position = models.PositiveSmallIntegerField('Ordre', default=0)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Matériel électrique'
        verbose_name_plural = 'Matériels électriques'
        ordering = ['category', 'position', 'name']
        # Deux références identiques dans la MÊME entreprise se confondraient
        # dans le catalogue de gauche, où seul le nom se lit.
        unique_together = [('company', 'slug')]

    def __str__(self):
        return f'{self.name}' + (f' — {self.brand}' if self.brand else '')

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(f'{self.brand} {self.name}')[:180] or 'materiel'
        super().save(*args, **kwargs)

    @property
    def hauteur_de_pose_mm(self):
        """Où l'objet atterrit quand on le dépose, avant déplacement."""
        return HAUTEUR_PAR_DEFAUT.get(self.category, 1100)

    def finition_par_defaut(self):
        return (self.finishes.filter(is_default=True).first()
                or self.finishes.first())


class ElecProductFinish(models.Model):
    """La même référence, dans une couleur."""

    product = models.ForeignKey(
        ElecProduct, on_delete=models.CASCADE, related_name='finishes',
        verbose_name='Matériel')

    name = models.CharField('Finition', max_length=80)

    # DEUX COULEURS, parce qu'une seule ne dessine rien. `color_hex` est la
    # plaque, `accent_hex` le mécanisme au centre — alvéoles d'une prise,
    # bascule d'un interrupteur. Sur une plaque blanche, un centre blanc est
    # invisible : c'est le contraste entre les deux qui fait l'objet.
    color_hex = models.CharField(
        'Couleur de la plaque', max_length=7, default='#F2F2F0')
    accent_hex = models.CharField(
        'Couleur du mécanisme', max_length=7, default='#D8D8D4')

    # UNE FINITION EST UN AUTRE OBJET À L'ŒIL. Un interrupteur anthracite
    # ne se devine pas depuis la photo du blanc : quand l'image existe pour
    # la finition, c'est elle qu'on montre ; sinon celle du produit ; sinon
    # le dessin. Trois niveaux, et chacun se remplit quand on en a le temps.
    image = models.ImageField(
        'Image de cette finition', upload_to='websites/catalogue_elec/',
        blank=True, null=True,
        help_text='Facultatif. À défaut, l’image du produit est utilisée.')

    price_supplement_ht = models.DecimalField(
        'Supplément HT', max_digits=8, decimal_places=2, default=0)

    is_default = models.BooleanField('Finition par défaut', default=False)
    position = models.PositiveSmallIntegerField('Ordre', default=0)

    class Meta:
        verbose_name = 'Finition'
        verbose_name_plural = 'Finitions'
        ordering = ['position', 'name']
        unique_together = [('product', 'name')]

    def __str__(self):
        return f'{self.product.name} — {self.name}'
