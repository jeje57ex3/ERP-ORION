"""
apps/btp/models.py — Chantiers BTP, Devis, Situations, Pointage
"""
from decimal import Decimal

from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone
from apps.core.models import Company

# LES LISTES DE CHOIX VIENNENT DU MOTEUR, ELLES NE SONT PAS RECOPIEES.
#
# Le mot ecrit en base et le mot que la regle teste doivent etre le MEME.
# Un `choices` recopie a la main finit par porter « art_9 » la ou la
# regle attend « art9 », et la condition devient silencieusement toujours
# fausse -- sans erreur, sans test rouge, juste un taux qui ne s'applique
# jamais.
from apps.fiscal_pt.regime_tva import (
    DESTINATIONS_242 as REGIME_DESTINATIONS_242,
    INTERVENTIONS as REGIME_INTERVENTIONS,
    NATURES as REGIME_NATURES,
    USAGES as REGIME_USAGES,
)
from apps.fiscal_pt.taxas import REGIONS as TAXAS_REGIONS
from apps.crm.models import Customer, Prospect


class BTPProject(models.Model):
    """Chantier BTP."""

    METIER_CHOICES = [
        ('', 'Non précisé'),
        ('electricite', 'Électricité'),
        ('etancheite', 'Étanchéité'),
        ('domotique', 'Domotique'),
        ('informatique', 'Informatique & Réseaux'),
    ]
    """Le métier du chantier.

    Les codes repris tels quels du vocabulaire déjà employé ailleurs dans
    ce module (`electricite`, `etancheite`, `domotique`, `informatique`) :
    en inventer un second jeu pour la même idée rendrait faux tout écran
    qui croiserait les deux un jour. Rien d'autre n'est modifié pour
    autant — ces quatre chaînes vivent ici, et ici seulement.

    `''` reste une valeur, et c'est délibéré : les chantiers déjà ouverts
    n'ont pas de métier, et leur en attribuer un d'office affirmerait
    quelque chose que personne n'a saisi.
    """

    STATUS_CHOICES = [
        ('study', 'Étude'),
        ('quoted', 'Devis envoyé'),
        ('won', 'Gagné'),
        ('in_progress', 'En cours'),
        ('completed', 'Terminé'),
        ('invoiced', 'Facturé'),
        ('guaranteed', 'En garantie'),
        ('lost', 'Perdu'),
        ('cancelled', 'Annulé'),
    ]

    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='btp_projects')
    code = models.CharField('Code chantier', max_length=30, blank=True)
    name = models.CharField('Nom du chantier', max_length=200)
    metier = models.CharField(
        'Métier', max_length=20, choices=METIER_CHOICES, blank=True,
        default='',
        help_text='La nature des travaux de ce chantier.')
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name='btp_projects')
    status = models.CharField('Statut', max_length=20, choices=STATUS_CHOICES, default='study')
    description = models.TextField('Description', blank=True)
    address = models.TextField('Adresse du chantier', blank=True)
    city = models.CharField('Ville', max_length=100, blank=True)
    zip_code = models.CharField('CP', max_length=10, blank=True)

    # Responsables
    project_manager = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='managed_btp_projects')
    site_foreman = models.CharField('Chef de chantier', max_length=100, blank=True)

    # Dates
    start_date = models.DateField('Début prévu', null=True, blank=True)
    end_date = models.DateField('Fin prévue', null=True, blank=True)
    actual_start_date = models.DateField('Début réel', null=True, blank=True)
    actual_end_date = models.DateField('Fin réelle', null=True, blank=True)

    # Budget
    estimated_budget = models.DecimalField('Budget prévu HT', max_digits=14, decimal_places=2, default=0)
    actual_cost = models.DecimalField('Coût réel HT', max_digits=14, decimal_places=2, default=0)
    invoiced_amount = models.DecimalField('Montant facturé HT', max_digits=14, decimal_places=2, default=0)
    retention_rate = models.DecimalField('Retenue garantie %', max_digits=5, decimal_places=2, default=5)

    # Marché
    # ─── Ce que la TVA portugaise demande de savoir d'un chantier ────────
    #
    # SEPT CHAMPS QUI NE DECIDENT RIEN TOUT SEULS. Chacun repond a une
    # question de l'arbre de `fiscal_pt.regime_tva`, et c'est l'ordre des
    # questions qui decide. Les laisser vides ne donne pas « taux
    # normal » : cela BLOQUE la facture, parce qu'un champ vide est un
    # oubli et qu'un oubli ne doit pas choisir un taux.
    #
    # Ils restent vides pour une entreprise francaise, ou ils ne changent
    # rien a la facturation existante.
    region_fiscale = models.CharField(
        'Région fiscale de l’immeuble', max_length=10, blank=True,
        choices=TAXAS_REGIONS,
        help_text='Les taux diffèrent entre le continent, les Açores et '
                  'Madère. C’est la région de l’IMMEUBLE, pas celle du '
                  'siège de l’entreprise.')
    usage_immeuble = models.CharField(
        'Usage de l’immeuble', max_length=30, blank=True,
        choices=REGIME_USAGES,
        help_text='Le taux réduit de la verba 2.27 suppose un logement '
                  'occupé avant et après les travaux.')
    type_intervention = models.CharField(
        'Type d’intervention', max_length=30, blank=True,
        choices=REGIME_INTERVENTIONS,
        help_text='Sépare la construction neuve de la réhabilitation et '
                  'de l’entretien : les trois n’ont pas le même taux.')
    en_aru = models.BooleanField(
        'Immeuble situé en ARU', default=False,
        help_text='Zone de réhabilitation urbaine. Ouvre le taux réduit '
                  'de la verba 2.23, sur attestation de la mairie.')
    attestation_aru = models.FileField(
        'Attestation ARU', upload_to='btp/chantiers/aru/%Y/%m/',
        blank=True, null=True,
        help_text='Délivrée par la mairie. Sans elle, le taux réduit de '
                  'la verba 2.23 est refusé à l’émission.')
    destination_verba_242 = models.CharField(
        'Destination (verba 2.42)', max_length=40, blank=True,
        choices=REGIME_DESTINATIONS_242,
        help_text='Vente en résidence principale ou location '
                  'd’habitation à prix modérés : le client autoliquide '
                  'alors au taux réduit (code M35).')
    justificatifs_verba_242 = models.FileField(
        'Justificatifs verba 2.42',
        upload_to='btp/chantiers/verba242/%Y/%m/', blank=True, null=True,
        help_text='Pièces établissant la destination des logements.')
    contrat_empreitada = models.BooleanField(
        'Contrat d’empreitada', default=False,
        help_text='La verba 2.27 ne vise QUE l’empreitada. Une vente de '
                  'matériel, même posé, n’en relève pas.')

    market_type = models.CharField('Type marché', max_length=100, blank=True)
    market_number = models.CharField('N° marché', max_length=50, blank=True)

    notes = models.TextField('Notes', blank=True)
    is_active = models.BooleanField('Actif', default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Chantier BTP'
        verbose_name_plural = 'Chantiers BTP'
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.code} — {self.name}' if self.code else self.name

    @property
    def margin(self):
        if self.estimated_budget > 0:
            return ((self.estimated_budget - self.actual_cost) / self.estimated_budget) * 100
        return 0

    @property
    def total_fournitures(self):
        """Somme HT des fournitures et matériel achetés pour ce chantier.

        Volontairement une propriété, et non un report automatique dans
        `actual_cost` : ce champ est saisi à la main et peut déjà contenir
        autre chose — main-d'œuvre, sous-traitance, location de matériel.
        L'écraser à chaque achat détruirait une donnée que personne n'a
        demandé de remplacer. Le report est une action explicite
        (`btp:project_report_supplies`).
        """
        return self.supplies.aggregate(
            total=models.Sum('total_ht'))['total'] or Decimal('0')

    @property
    def total_main_doeuvre(self):
        """Somme HT de la main-d'œuvre saisie à la main sur ce chantier.

        Tenue À PART du total des fournitures, et non ajoutée dedans : un
        chantier qui dérape sur les heures et un chantier qui dérape sur
        les matériaux ne se corrigent pas de la même façon. Les deux se
        rejoignent dans `total_debourse`, qui porte ce nom pour qu'on ne
        confonde pas la somme avec l'un de ses deux termes.
        """
        return self.labours.aggregate(
            total=models.Sum('total_ht'))['total'] or Decimal('0')

    @property
    def total_main_doeuvre_tva(self):
        """La TVA de la main-d'œuvre, ligne par ligne.

        Vaut zéro sur un chantier fait uniquement d'heures de salarié —
        leur taux est à zéro — et devient le montant des factures d'intérim
        ou de sous-traitance dès qu'il y en a.
        """
        return self._somme_de_la_tva(self.labours)

    @property
    def total_main_doeuvre_ttc(self):
        return self.total_main_doeuvre + self.total_main_doeuvre_tva

    @property
    def total_main_doeuvre_supplementaire(self):
        """La part des heures que le devis n'avait pas prévue."""
        return self.labours.filter(is_extra=True).aggregate(
            total=models.Sum('total_ht'))['total'] or Decimal('0')

    @property
    def total_debourse(self):
        """Fournitures + main-d'œuvre : ce que le chantier a coûté, justifié.

        DISTINCT DE `actual_cost`, qui est saisi à la main et peut contenir
        autre chose (sous-traitance, location). Celui-ci est une somme de
        lignes qu'on peut rouvrir une par une.
        """
        return self.total_fournitures + self.total_main_doeuvre

    @property
    def total_debourse_tva(self):
        """La TVA de tout le déboursé."""
        return self.total_fournitures_tva + self.total_main_doeuvre_tva

    @property
    def total_debourse_ttc(self):
        """Ce que le chantier a réellement coûté à payer, TVA comprise.

        À NE PAS CONFONDRE AVEC LE HT, qui sert à comparer au budget. Le
        TTC est ce qui est sorti du compte en banque ; le HT est ce que le
        chantier coûte à l'entreprise une fois la TVA récupérée. Les deux
        sont affichés parce qu'ils répondent à deux questions différentes,
        et les confondre fait soit croire à un dépassement de budget qui
        n'existe pas, soit oublier une trésorerie à sortir.
        """
        return self.total_fournitures_ttc + self.total_main_doeuvre_ttc

    @staticmethod
    def _somme_de_la_tva(lignes):
        """Somme la TVA d'un lot de lignes, chacune à SON taux.

        Partagée entre les fournitures et la main-d'œuvre, parce que les
        deux ont exactement le même besoin : deux copies de cette
        expression finiraient par arrondir différemment, et le chantier
        afficherait deux TVA incohérentes pour les mêmes lignes.

        Sans arrondi par ligne, comme `BTPQuote.recalculer` le fait déjà
        pour les lignes de devis.
        """
        total = lignes.aggregate(
            total=models.Sum(
                models.ExpressionWrapper(
                    models.F('total_ht') * models.F('vat_rate') / Decimal('100'),
                    output_field=models.DecimalField(max_digits=18,
                                                     decimal_places=6))))
        return total['total'] or Decimal('0')

    @property
    def total_fournitures_tva(self):
        """La TVA des fournitures, ligne par ligne.

        LE TAUX N'EST PAS LE MÊME SUR TOUTES LES LIGNES

        Chaque `ProjectSupply` porte son propre `vat_rate`, déduit de
        l'article du catalogue : 23 % au Portugal, 20 % en France, 5,5 % sur
        certains travaux, 0 % sur un achat hors champ. Multiplier le total
        HT par « le » taux du chantier donnerait donc un montant faux dès
        qu'un chantier mélange deux taux — ce qui est le cas courant.

        La somme se fait sans arrondir chaque ligne, comme
        `BTPQuote.recalculer` le fait déjà pour les lignes de devis : deux
        conventions d'arrondi dans le même module finiraient par afficher
        deux TVA différentes pour les mêmes lignes.
        """
        return self._somme_de_la_tva(self.supplies)

    @property
    def total_fournitures_ttc(self):
        """Ce que les fournitures ont réellement coûté à payer.

        C'est le montant des factures du négoce, celui qui sort du compte
        en banque — là où le HT est celui qui sert à comparer au budget.
        Les deux sont affichés, parce que les deux servent à des questions
        différentes.
        """
        return self.total_fournitures + self.total_fournitures_tva

    @property
    def total_fournitures_supplementaires(self):
        """La part des fournitures que le devis n'avait pas prévue.

        Une case à cocher qu'on ne totalise nulle part ne sert à rien :
        c'est ce montant, comparé au total, qui dit si un chantier dérape
        et de combien. Il est VOLONTAIREMENT une part du total et non un
        montant à côté : ces achats ont bien été payés, les additionner
        deux fois gonflerait le coût du chantier.
        """
        return self.supplies.filter(is_extra=True).aggregate(
            total=models.Sum('total_ht'))['total'] or Decimal('0')

    @property
    def completion_rate(self):
        if not self.start_date or not self.end_date:
            return 0
        from datetime import date
        today = date.today()
        total_days = (self.end_date - self.start_date).days
        elapsed_days = (today - self.start_date).days
        if total_days <= 0:
            return 100
        return min(100, max(0, int(elapsed_days / total_days * 100)))


class BTPPhase(models.Model):
    """Phase d'un chantier."""
    project = models.ForeignKey(BTPProject, on_delete=models.CASCADE, related_name='phases')
    name = models.CharField('Nom de la phase', max_length=200)
    order = models.PositiveIntegerField('Ordre', default=0)
    start_date = models.DateField('Début', null=True, blank=True)
    end_date = models.DateField('Fin', null=True, blank=True)
    budget = models.DecimalField('Budget HT', max_digits=14, decimal_places=2, default=0)
    is_completed = models.BooleanField('Terminée', default=False)

    class Meta:
        ordering = ['order']

    def __str__(self):
        return f'{self.project.name} — {self.name}'


class WorkLibrary(models.Model):
    """Bibliothèque d'ouvrages BTP."""
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='work_library')
    code = models.CharField('Code ouvrage', max_length=30, blank=True)
    name = models.CharField('Désignation', max_length=300)
    category = models.CharField('Catégorie', max_length=100, blank=True)
    unit = models.CharField('Unité', max_length=20, default='m²')
    unit_price = models.DecimalField('Prix unitaire HT', max_digits=12, decimal_places=4, default=0)
    description = models.TextField('Détail', blank=True)
    is_active = models.BooleanField('Actif', default=True)

    class Meta:
        verbose_name = 'Ouvrage BTP'
        verbose_name_plural = 'Bibliothèque ouvrages'
        ordering = ['code', 'name']

    def __str__(self):
        return f'{self.code} — {self.name}' if self.code else self.name


class Material(models.Model):
    """Matériau ou fourniture du catalogue BTP.

    Distinct de WorkLibrary, qui porte des OUVRAGES — une prestation
    complète, main-d'œuvre comprise, facturée au m² ou au ml. Ici ce sont les
    articles qu'on ACHÈTE : un sac de ciment, une gaine, une boîte de vis.
    Les deux ne se mélangent pas dans un devis et n'ont pas le même prix de
    référence.

    **Deux prix, et c'est la raison d'être de ce modèle.** `purchase_price`
    est ce que l'entreprise paie — il sert au coût du chantier. `sale_price`
    est ce qu'elle facture — il sert à la ligne de devis. Un seul prix
    forcerait à choisir entre suivre sa marge et chiffrer un devis.

    `purchase_price`, `supplier` et la marge sont des données INTERNES :
    elles n'ont rien à faire dans un devis remis au client, ni dans le
    portail client.
    """

    KIND_CHOICES = [
        ('material', 'Matériau'),
        ('supply', 'Fourniture'),
        ('action', 'Action'),
    ]
    """Trois natures, dans le MEME catalogue.

    L'action -- poser, déposer, raccorder -- rejoint les matériaux et les
    fournitures plutôt que la bibliothèque d'ouvrages (WorkLibrary), parce
    que cette dernière n'a aucun écran : son sélecteur serait vide en
    permanence. Ici l'écran existe déjà, et les deux prix gardent un sens
    pour une action : `purchase_price` est le coût horaire interne,
    `sale_price` le taux facturé.
    """

    company = models.ForeignKey(
        Company, on_delete=models.CASCADE, related_name='btp_materials')
    kind = models.CharField('Nature', max_length=20, choices=KIND_CHOICES,
                            default='material')
    reference = models.CharField('Référence', max_length=30, blank=True)
    name = models.CharField('Désignation', max_length=300)
    category = models.CharField('Catégorie', max_length=100, blank=True)
    unit = models.CharField('Unité', max_length=20, default='u')

    purchase_price = models.DecimalField(
        "Prix d'achat HT", max_digits=12, decimal_places=4, default=0,
        help_text="Ce que vous payez. Sert au coût du chantier.")
    sale_price = models.DecimalField(
        'Prix de vente HT', max_digits=12, decimal_places=4, default=0,
        help_text='Ce que vous facturez. Repris dans les lignes de devis.')
    vat_rate = models.DecimalField('TVA %', max_digits=5, decimal_places=2,
                                   default=20)

    # ─── Ce que la TVA portugaise demande de savoir d'un article ─────────
    #
    # LE TAUX CI-DESSUS NE SUFFIT PAS, et c'est tout le sujet. Un taux
    # recopie du catalogue est un taux de catalogue : il ignore le
    # client, le chantier et le contrat. Ces trois champs-la disent ce
    # que l'article EST, et c'est a partir de cela que
    # `fiscal_pt.regime_tva` decide du taux reel de la ligne.
    nature_fiscale = models.CharField(
        'Nature fiscale (TVA PT)', max_length=30, blank=True,
        choices=REGIME_NATURES,
        help_text='Main-d’œuvre ou matériau incorporé entrent dans la '
                  'règle des 20 % ; une vente sans pose et un service '
                  'informatique en sortent, au taux normal.')
    integre_au_batiment = models.BooleanField(
        'Intégré au bâtiment de façon permanente', default=False,
        help_text='C’est ce qui distingue une POSE (travaux de '
                  'construction) d’une vente avec montage démontable. '
                  'Décisif pour la domotique et le réseau : un appareil '
                  'simplement configuré reste une vente à taux normal.')
    exclu_verba_227 = models.BooleanField(
        'Exclu de la verba 2.27', default=False,
        help_text='Piscine, sauna, tennis, golf, espaces verts, '
                  'nettoyage : ces travaux restent au taux normal même '
                  'dans une empreitada sur un logement.')

    supplier = models.ForeignKey(
        'purchases.Supplier', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='btp_materials', verbose_name='Fournisseur habituel')
    supplier_reference = models.CharField('Réf. fournisseur', max_length=100,
                                          blank=True)

    description = models.TextField('Détail', blank=True)

    # Un prix de REPERE, pas un prix ferme.
    #
    # Les prix relevés sur un site fabricant ou dans un PDF public servent à
    # chiffrer en attendant le tarif négocié. Sans ce drapeau, rien ne
    # distingue plus, six mois après, un prix confirmé par le fournisseur
    # d'un prix recopié d'une page web — et un devis part avec le second en
    # croyant le premier.
    #
    # Il ne bloque rien : il se voit, et il se cherche (filtre « à
    # tarifer » sur le catalogue).
    prix_indicatif = models.BooleanField(
        'Prix indicatif, à confirmer', default=False,
        help_text='Prix de repère relevé sur un site ou un PDF public, en '
                  'attendant le tarif négocié. Décochez quand le prix est '
                  'confirmé.')

    # D'ou vient cet article. Renseigne seulement pour ceux qu'un import a
    # crees : sans ce lien, impossible de dire ce qu'une source gere -- ni
    # de signaler les articles qu'elle ne publie plus, ni d'empecher deux
    # sources de se disputer le meme article.
    #
    # Chaine de caracteres pour la cible, car CatalogueSource est defini
    # PLUS BAS dans ce module.
    catalogue_source = models.ForeignKey(
        'btp.CatalogueSource', on_delete=models.SET_NULL, null=True,
        blank=True, related_name='articles',
        verbose_name='Importé depuis')

    is_active = models.BooleanField('Actif', default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Article de catalogue'
        verbose_name_plural = 'Catalogue : matériaux, fournitures, actions'
        ordering = ['category', 'name']
        # L'unicite de la reference par entreprise est verifiee dans le
        # FORMULAIRE, pas ici. Une reference peut rester vide, et une
        # contrainte unique conditionnelle serait IGNOREE par MySQL et
        # MariaDB, qui ne connaissent pas les index partiels : appliquee en
        # test (SQLite) et absente en production -- le pire des deux.

    def __str__(self):
        return f'{self.reference} — {self.name}' if self.reference else self.name

    @property
    def marge(self):
        """Marge en %, ou None si aucun prix d'achat n'est renseigné.

        None et pas 0 : sans prix d'achat la marge est inconnue, pas nulle.
        Afficher « 0 % » laisserait croire qu'on vend à prix coûtant.
        """
        if not self.purchase_price:
            return None
        return ((self.sale_price - self.purchase_price)
                / self.purchase_price) * 100


class CatalogueSource(models.Model):
    """Un catalogue fournisseur publié sur le web, à importer dans le catalogue.

    Le fournisseur met un fichier en ligne — CSV, Excel ou JSON — à une
    adresse fixe ; l'ERP le télécharge et en met à jour les articles. Un
    seul mécanisme sert tous les fournisseurs : ce qui change d'un à
    l'autre, ce sont les noms de colonnes, et c'est précisément ce que
    `colonnes` décrit.

    **Pourquoi ces modèles sont ici et non dans integration_center.** Cette
    application porte bien un `IntegrationConfig` générique et un
    `IntegrationSyncLog`. Mais son journal ne compte que « synchronisés » et
    « échoués », là où un import de tarifs doit distinguer les articles
    CRÉÉS, ceux dont le PRIX A CHANGÉ et ceux qui n'ont pas bougé — c'est la
    seule information utile après une synchro nocturne. Et elle n'a pas de
    formulaire de création. Les modèles vivent donc à côté de `Material`,
    leur cible, où on les trouve.
    """

    FORMATS = [
        ('csv', 'CSV / texte séparé'),
        ('excel', 'Excel (.xlsx)'),
        ('json', 'JSON'),
    ]

    CHAMPS_IMPORTABLES = {
        'reference': 'Référence',
        'nom': 'Désignation',
        'categorie': 'Catégorie',
        'unite': 'Unité',
        'prix_achat': "Prix d'achat HT",
        'prix_vente': 'Prix de vente HT',
        'nature': 'Nature (matériau / fourniture / action)',
        'reference_fournisseur': 'Référence fournisseur',
        'description': 'Détail',
    }
    """Ce qu'on sait importer, et le libellé de chaque champ.

    `nom` est le seul indispensable : sans désignation, un article ne se
    lit pas. `reference` est la clé de rapprochement -- sans elle, on
    retombe sur le nom, ce qui marche mais rapproche moins sûrement.
    """

    company = models.ForeignKey(
        Company, on_delete=models.CASCADE, related_name='catalogue_sources')
    name = models.CharField('Nom de la source', max_length=200,
                            help_text='Exemple : « Point P — tarifs 2026 ».')
    # FACULTATIVE. Un tarif de fabricant -- Schneider, Legrand,
    # Hager, Soprema -- se telecharge a la main depuis un portail
    # protege par identifiants : il n'a aucune adresse publique, et
    # exiger une URL rendait ces sources impossibles a creer. Elles
    # s'alimentent par depot de fichier.
    url = models.URLField(
        'Adresse du fichier', max_length=500, blank=True,
        help_text='Adresse publique du CSV, de l’Excel ou du JSON publié '
                  'par le fournisseur.')
    format = models.CharField('Format', max_length=10, choices=FORMATS,
                              default='csv')

    delimiteur = models.CharField(
        'Séparateur', max_length=4, default=';',
        help_text='Pour un CSV. Les exports français utilisent le '
                  'point-virgule ; laissez vide pour le deviner.')
    encodage = models.CharField(
        'Encodage', max_length=20, default='auto',
        help_text='« auto » essaie UTF-8 puis Windows-1252, dans cet ordre. '
                  'Les tarifs des négoces français sont souvent en '
                  'Windows-1252.')

    colonnes = models.JSONField(
        'Correspondance des colonnes', default=dict, blank=True,
        help_text='Quel nom de colonne du fichier alimente quel champ.')

    nature_par_defaut = models.CharField(
        'Nature par défaut', max_length=20, choices=Material.KIND_CHOICES,
        default='material',
        help_text='Appliquée aux lignes dont le fichier ne dit pas la '
                  'nature.')

    supplier = models.ForeignKey(
        'purchases.Supplier', on_delete=models.SET_NULL, null=True,
        blank=True, related_name='catalogue_sources',
        verbose_name='Fournisseur')

    is_active = models.BooleanField('Active', default=True)
    intervalle_minutes = models.PositiveIntegerField(
        'Intervalle (minutes)', default=1440,
        help_text='1440 = une fois par jour. L’import programmé ne '
                  'repasse pas avant ce délai.')
    derniere_execution = models.DateTimeField('Dernier import', null=True,
                                              blank=True)

    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True,
                                   blank=True,
                                   related_name='catalogue_sources_creees')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Catalogue web à importer'
        verbose_name_plural = 'Catalogues web à importer'
        ordering = ['name']
        unique_together = [('company', 'name')]

    def __str__(self):
        return self.name

    @property
    def colonne_du_champ(self):
        """La correspondance, nettoyée : ni clés inconnues, ni valeurs vides."""
        brut = self.colonnes or {}
        return {
            champ: str(colonne).strip()
            for champ, colonne in brut.items()
            if champ in self.CHAMPS_IMPORTABLES and str(colonne or '').strip()
        }


class CatalogueImport(models.Model):
    """Ce qu'un import a fait. Une ligne par exécution, essais à blanc compris.

    Les compteurs sont séparés parce qu'ils ne se valent pas : « 400
    inchangés, 3 prix modifiés » est une synchro rassurante, « 0 inchangé,
    403 modifiés » veut dire que le fichier ou la correspondance des
    colonnes a changé, et qu'il faut regarder avant de s'en servir.
    """

    STATUTS = [
        ('succes', 'Succès'),
        ('partiel', 'Partiel'),
        ('echec', 'Échec'),
    ]

    source = models.ForeignKey(CatalogueSource, on_delete=models.CASCADE,
                               related_name='imports')
    a_blanc = models.BooleanField(
        'Essai à blanc', default=False,
        help_text='Un essai à blanc lit et compte, mais n’écrit rien.')
    statut = models.CharField('Statut', max_length=20, choices=STATUTS,
                              default='succes')

    lignes_lues = models.PositiveIntegerField('Lignes lues', default=0)
    crees = models.PositiveIntegerField('Articles créés', default=0)
    mis_a_jour = models.PositiveIntegerField('Articles modifiés', default=0)
    inchanges = models.PositiveIntegerField('Inchangés', default=0)
    ignores = models.PositiveIntegerField('Lignes ignorées', default=0)

    erreurs = models.JSONField('Erreurs', default=list, blank=True)
    message = models.CharField('Message', max_length=300, blank=True)

    demarre_le = models.DateTimeField(auto_now_add=True)
    termine_le = models.DateTimeField('Terminé le', null=True, blank=True)
    lance_par = models.ForeignKey(User, on_delete=models.SET_NULL, null=True,
                                  blank=True,
                                  related_name='catalogue_imports')

    class Meta:
        verbose_name = 'Import de catalogue'
        verbose_name_plural = 'Imports de catalogue'
        ordering = ['-demarre_le']

    def __str__(self):
        return f'{self.source.name} — {self.get_statut_display()}'


class ProjectSupply(models.Model):
    """Fourniture ou matériel acheté pour un chantier.

    Une ligne = un achat réel, pas une prévision. Le prix enregistré est
    celui payé, recopié au moment de la saisie : si le catalogue change de
    prix six mois plus tard, le coût du chantier ne doit pas bouger
    rétroactivement. C'est pourquoi `description`, `unit` et `unit_price`
    sont stockés ici, et pas seulement lus à travers `material`.

    `material` peut rester vide : un achat d'appoint chez le négoce du coin
    n'a pas à entrer au catalogue pour être compté.
    """

    project = models.ForeignKey(BTPProject, on_delete=models.CASCADE,
                                related_name='supplies')
    material = models.ForeignKey(
        Material, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='project_supplies', verbose_name='Article du catalogue')

    description = models.CharField('Désignation', max_length=300)
    reference = models.CharField('Référence', max_length=30, blank=True)
    quantity = models.DecimalField('Quantité', max_digits=12,
                                   decimal_places=3, default=1)
    unit = models.CharField('Unité', max_length=20, default='u')
    unit_price = models.DecimalField("Prix d'achat unitaire HT",
                                     max_digits=12, decimal_places=4,
                                     default=0)
    vat_rate = models.DecimalField('TVA %', max_digits=5, decimal_places=2,
                                   default=20)
    total_ht = models.DecimalField('Total HT', max_digits=14,
                                   decimal_places=2, default=0)

    is_extra = models.BooleanField(
        'Fourniture supplémentaire (non prévue)', default=False,
        help_text="Un achat que le devis n'avait pas prévu : imprévu de "
                  'chantier, demande en cours de route, casse, erreur de '
                  'métré.')
    """Ce qui n'était pas prévu, marqué AU MOMENT DE L'ACHAT.

    Un dépassement se lit toujours trop tard : à la fin du chantier,
    personne ne sait plus quelle part des fournitures le devis avait
    chiffrée et quelle part est venue en plus. La case se coche quand on
    saisit l'achat, pendant qu'on sait encore pourquoi on l'a fait.

    CE N'EST PAS UN AVENANT. Un avenant (`ClientChangeRequest`) est une
    demande du client, chiffrée et validée. Ici on constate une dépense,
    rien de plus : elle peut finir en avenant, être absorbée sur la marge,
    ou n'être qu'une casse. Les confondre ferait croire qu'un imprévu est
    déjà refacturable.

    `default=False` et non `null` : une fourniture dont personne n'a rien
    dit est prévue. Un troisième état « on ne sait pas » n'apporterait
    qu'un total impossible à lire.
    """

    supplier = models.ForeignKey(
        'purchases.Supplier', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='btp_project_supplies', verbose_name='Fournisseur')
    purchase_date = models.DateField("Date d'achat", default=timezone.now)
    invoice_reference = models.CharField('N° facture / bon de livraison',
                                         max_length=60, blank=True)
    notes = models.TextField('Notes', blank=True)

    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True,
                                   blank=True,
                                   related_name='btp_supplies_saisies')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Fourniture de chantier'
        verbose_name_plural = 'Fournitures et matériel de chantier'
        ordering = ['-purchase_date', '-id']

    def __str__(self):
        return f'{self.description} — {self.project.name}'

    def save(self, *args, **kwargs):
        self.total_ht = (self.quantity or 0) * (self.unit_price or 0)
        super().save(*args, **kwargs)

    @property
    def total_tva(self):
        return self.total_ht * self.vat_rate / 100

    @property
    def total_ttc(self):
        """Ce qui a été payé pour cette ligne, facture en main."""
        return self.total_ht + self.total_tva


class ProjectLabour(models.Model):
    """Main-d'œuvre saisie à la main sur un chantier, avec son prix.

    POURQUOI UN MODÈLE À PART, ET PAS UNE FOURNITURE DE PLUS

    `ProjectSupply` compte ce qu'on ACHÈTE. Y ranger des heures ferait
    entrer la main-d'œuvre dans « Total fournitures HT », et le chantier
    perdrait la seule distinction qui rend son coût lisible : déboursé
    matériaux d'un côté, main-d'œuvre de l'autre. Un chantier qui dérape
    sur les heures et un chantier qui dérape sur les matériaux ne se
    corrigent pas de la même façon.

    POURQUOI À LA MAIN, ALORS QUE LE POINTAGE EXISTE

    `BTPTimesheet` et `TimeEntry` enregistrent des HEURES, et aucun des
    deux ne porte de prix : les heures du chantier existaient donc sans que
    leur coût existe. Valoriser le pointage demanderait un taux par
    salarié, des charges, un historique de taux -- et ne dirait toujours
    rien d'un intérimaire ou d'un sous-traitant. Une ligne saisie à la main
    dit le coût tout de suite, sans rien présupposer.

    Le total est RECOPIÉ à l'enregistrement, comme pour une fourniture :
    un taux horaire qui change l'an prochain ne doit pas réécrire le coût
    d'un chantier déjà soldé.
    """

    project = models.ForeignKey(BTPProject, on_delete=models.CASCADE,
                                related_name='labours')

    description = models.CharField(
        'Intitulé', max_length=300,
        help_text="Qui, ou quel poste : « Maçon », « Chef d'équipe », "
                  "« Intérimaire — reprise d'enduit ».")
    work_date = models.DateField('Date', default=timezone.now)
    hours = models.DecimalField('Heures', max_digits=9, decimal_places=2,
                                default=1)
    hourly_rate = models.DecimalField('Taux horaire HT', max_digits=10,
                                      decimal_places=2, default=0)
    vat_rate = models.DecimalField(
        'TVA %', max_digits=5, decimal_places=2, default=0, blank=True,
        help_text='0 pour des heures de salarié. Le taux de la facture '
                  'pour un intérimaire ou un sous-traitant.')
    """ZÉRO PAR DÉFAUT, ET C'EST L'INVERSE DES FOURNITURES.

    `blank=True` n'est pas une commodité : les écrans et les tests qui
    enregistraient une ligne AVANT ce champ n'envoient pas de taux. Sans
    lui, chacun recevrait « Ce champ est obligatoire. » pour une heure de
    salarié — c'est-à-dire pour le cas ordinaire. Vide signifie zéro.

    Une fourniture par défaut à 20 % : tout achat chez un négoce porte de
    la TVA. Une heure, non — une heure de salarié est un coût interne, sans
    TVA déductible, et c'est le cas le plus fréquent de cette table. Mettre
    20 par défaut ferait apparaître, sur chaque chantier, une TVA
    récupérable qui n'existe pas.

    Le taux existe quand même parce que cette même table sert aux
    intérimaires et aux sous-traitants : leur facture, elle, porte bien de
    la TVA. Un taux unique pour tout le chantier serait faux dès qu'il mêle
    les deux, ce qui est le cas courant.
    """

    total_ht = models.DecimalField('Total HT', max_digits=14,
                                   decimal_places=2, default=0)

    is_extra = models.BooleanField(
        "Main-d'œuvre supplémentaire (non prévue)", default=False,
        help_text="Des heures que le devis n'avait pas prévues : imprévu, "
                  'reprise, demande en cours de route.')
    notes = models.TextField('Notes', blank=True)

    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True,
                                   blank=True,
                                   related_name='btp_mains_doeuvre_saisies')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Main-d'œuvre de chantier"
        verbose_name_plural = "Main-d'œuvre de chantier"
        ordering = ['-work_date', '-id']

    def __str__(self):
        return f'{self.description} — {self.project.name}'

    def save(self, *args, **kwargs):
        self.total_ht = (self.hours or 0) * (self.hourly_rate or 0)
        super().save(*args, **kwargs)

    @property
    def total_tva(self):
        """La TVA de CETTE ligne, à son propre taux.

        Ce calcul rendait auparavant zéro sans condition : une heure de
        salarié n'est pas une dépense à TVA déductible, et c'est toujours
        vrai — mais c'est le taux de la ligne, à zéro par défaut, qui le
        dit maintenant, plutôt qu'un zéro gravé dans le code. La facture
        d'un sous-traitant peut ainsi porter sa TVA sans que celle d'un
        salarié en invente une.
        """
        return self.total_ht * (self.vat_rate or 0) / 100

    @property
    def total_ttc(self):
        return self.total_ht + self.total_tva


class BTPQuote(models.Model):
    """Devis BTP."""
    STATUS_CHOICES = [
        ('draft', 'Brouillon'),
        ('sent', 'Envoyé'),
        ('accepted', 'Accepté'),
        ('refused', 'Refusé'),
        ('expired', 'Expiré'),
    ]

    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='btp_quotes')
    project = models.ForeignKey(BTPProject, on_delete=models.CASCADE, null=True, blank=True, related_name='quotes')
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name='btp_quotes')
    number = models.CharField('Numéro', max_length=30, blank=True)
    status = models.CharField('Statut', max_length=20, choices=STATUS_CHOICES, default='draft')
    issue_date = models.DateField('Date', default=timezone.now)
    validity_date = models.DateField('Validité', null=True, blank=True)
    subject = models.CharField('Objet', max_length=300, blank=True)
    notes = models.TextField('Notes', blank=True)
    total_ht = models.DecimalField('Total HT', max_digits=14, decimal_places=2, default=0)
    total_tva = models.DecimalField('Total TVA', max_digits=14, decimal_places=2, default=0)
    total_ttc = models.DecimalField('Total TTC', max_digits=14, decimal_places=2, default=0)

    # ─── La marge appliquee a CE devis ───────────────────────────────────
    #
    # RECOPIES, et non lus dans les reglages au moment de l'affichage. Un
    # devis envoye le 3 mars a ete chiffre avec les coefficients du 3
    # mars ; si l'exploitant les releve en juin, la marge affichee sur ce
    # devis-la doit rester celle qu'il a reellement accordee. Lire les
    # reglages a chaque fois reecrirait l'histoire de tous les devis
    # passes a chaque revision de tarif.
    #
    # Zero -- et non 1 -- signifie « aucun coefficient n'a jamais ete
    # applique ». Un devis saisi a la main, ou plus ancien que cette
    # fonctionnalite, porte donc zero, et l'ecran n'affiche aucune marge
    # plutot que d'en affirmer une de 0 %.
    coefficient_main_doeuvre = models.DecimalField(
        "Coefficient main-d'œuvre appliqué", max_digits=6, decimal_places=3,
        default=0)
    coefficient_materiaux = models.DecimalField(
        'Coefficient matériaux appliqué', max_digits=6, decimal_places=3,
        default=0)
    marge_appliquee_le = models.DateTimeField(
        'Coefficients appliqués le', null=True, blank=True)

    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Devis BTP'
        verbose_name_plural = 'Devis BTP'
        ordering = ['-issue_date']

    def __str__(self):
        return f'{self.number or "DEV-BTP"} — {self.customer.name}'

    def calculate_totals(self):
        """Recalcule les totaux depuis les lignes.

        Les lignes de section sont exclues : elles portent un intitulé de
        sous-total, pas un montant à additionner. Les compter doublerait le
        devis.

        Ce modèle stockait déjà total_ht / total_tva / total_ttc sans que
        rien ne les calcule jamais : un devis BTP affichait 0 € quelles que
        soient ses lignes.
        """
        lignes = [ligne for ligne in self.lines.all() if not ligne.is_section]
        self.total_ht = sum((ligne.total_ht for ligne in lignes),
                            Decimal('0'))
        self.total_tva = sum(
            (ligne.total_ht * ligne.vat_rate / 100 for ligne in lignes),
            Decimal('0'))
        self.total_ttc = self.total_ht + self.total_tva
        self.save(update_fields=['total_ht', 'total_tva', 'total_ttc'])


class BTPQuoteLine(models.Model):
    """Ligne de devis BTP."""
    quote = models.ForeignKey(BTPQuote, on_delete=models.CASCADE, related_name='lines')
    phase = models.ForeignKey(BTPPhase, on_delete=models.SET_NULL, null=True, blank=True)
    work_item = models.ForeignKey(WorkLibrary, on_delete=models.SET_NULL, null=True, blank=True)
    # D'ou vient la ligne : un ouvrage, un article du catalogue, ou rien du
    # tout (saisie libre). SET_NULL et pas CASCADE : retirer un article du
    # catalogue ne doit pas effacer une ligne d'un devis deja envoye.
    material = models.ForeignKey(
        Material, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='quote_lines', verbose_name='Article du catalogue')
    description = models.TextField('Désignation')
    unit = models.CharField('Unité', max_length=20, default='m²')
    quantity = models.DecimalField('Quantité', max_digits=12, decimal_places=3, default=0)
    unit_price = models.DecimalField('PU HT', max_digits=12, decimal_places=4, default=0)
    cost_price = models.DecimalField(
        'Déboursé unitaire HT', max_digits=12, decimal_places=4, default=0,
        help_text='Ce que cette ligne coûte à l’entreprise, hors marge. '
                  'Interne : ne figure jamais sur le devis remis au client.')
    """LE PRIX DE REVIENT DE LA LIGNE, ET C'EST CE QUI REND LA MARGE POSSIBLE.

    Sans lui, appliquer un coefficient reviendrait a multiplier un prix
    deja majore : une seconde application donnerait 1,45 x 1,45 = 2,10, et
    personne ne saurait dire combien de fois le bouton a ete presse. En
    partant toujours du debourse, `unit_price = cost_price x coefficient`
    rend le meme resultat qu'on l'applique une fois ou dix.

    Il porte aussi la seule chose que le devis ne disait pas : la marge
    reellement degagee. `total_ht - quantite x cost_price`, ligne a ligne.

    ZERO SIGNIFIE « INCONNU ». Une ligne tapee a la main n'a pas de
    debourse, et lui en inventer un ferait croire a une marge qui n'a
    jamais ete calculee. Le coefficient laisse ces lignes-la intactes, et
    l'ecran les compte pour le dire.

    JAMAIS IMPRIME. `apps/btp/devis_pdf.py` construit ses lignes avec
    `__slots__` et six champs nommes un par un : un champ ajoute ici ne
    peut pas fuir dans le PDF par inadvertance.
    """

    total_ht = models.DecimalField('Total HT', max_digits=14, decimal_places=2, default=0)
    vat_rate = models.DecimalField('TVA %', max_digits=5, decimal_places=2, default=20)
    order = models.PositiveIntegerField('Ordre', default=0)
    is_section = models.BooleanField('Sous-total section', default=False)

    NATURES = [
        ('materiel', 'Matériel'),
        ('fourniture', 'Fourniture'),
        ('action', "Main-d'œuvre"),
    ]
    """Les trois blocs de detail du devis imprime.

    Recopiees de `sales.QuoteDetailLine.NATURES` -- un test verifie que les
    deux listes concordent. Les importer ferait dependre `apps.btp.models`,
    charge tres tot, de `apps.sales.models`, qui pointe deja vers
    `btp.Material` : le cycle ne se verrait qu'au demarrage.

    Le libelle differe sur un point : « Main-d'oeuvre » plutot que
    « Action ». Le code reste `action` -- c'est la meme chose, et c'est le
    mot que l'exploitant emploie.
    """

    nature_detail = models.CharField(
        'Nature (bloc du devis imprimé)', max_length=20, choices=NATURES,
        blank=True, default='',
        help_text='Dans quel bloc du devis imprimé cette ligne apparaît. '
                  'Vide : déduite de l’article du catalogue, et à défaut '
                  'rangée en fourniture.')
    """CE QUI SE DEVINAIT, ET QUI SE DECLARE.

    Le bloc de detail etait choisi d'apres le `kind` de l'article du
    catalogue, et toute ligne sans article tombait en fourniture. Une
    ligne de main-d'oeuvre tapee a la main -- « EXECUTION DE FINITIONS
    VERTICALES, 30 ML » -- s'imprimait donc parmi les fournitures, et rien
    a l'ecran ne permettait de la deplacer.

    Vide et non « fourniture » par defaut : une ligne qui porte un article
    doit suivre son catalogue, meme si le catalogue change de nature plus
    tard. Une valeur ecrite ici l'emporte et ne bouge plus -- c'est une
    decision de l'exploitant, pas une deduction.
    """

    class Meta:
        ordering = ['order']

    def save(self, *args, **kwargs):
        if not self.is_section:
            self.total_ht = self.quantity * self.unit_price
        super().save(*args, **kwargs)


class SituationOfWorks(models.Model):
    """Situation de travaux (facturation avancement)."""
    STATUS_CHOICES = [
        ('draft', 'Brouillon'),
        ('submitted', 'Soumise'),
        ('approved', 'Approuvée'),
        ('invoiced', 'Facturée'),
        ('rejected', 'Rejetée'),
    ]

    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='situations')
    project = models.ForeignKey(BTPProject, on_delete=models.CASCADE, related_name='situations')
    number = models.PositiveIntegerField('N° situation', default=1)
    status = models.CharField('Statut', max_length=20, choices=STATUS_CHOICES, default='draft')
    period_start = models.DateField('Début période')
    period_end = models.DateField('Fin période')
    cumulative_amount = models.DecimalField('Montant cumulé HT', max_digits=14, decimal_places=2, default=0)
    previous_amount = models.DecimalField('Montant précédent HT', max_digits=14, decimal_places=2, default=0)
    period_amount = models.DecimalField('Montant période HT', max_digits=14, decimal_places=2, default=0)
    retention_amount = models.DecimalField('Retenue garantie HT', max_digits=14, decimal_places=2, default=0)
    notes = models.TextField('Notes', blank=True)
    validated_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='validated_situations')
    validated_at = models.DateTimeField('Validée le', null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Situation de travaux'
        verbose_name_plural = 'Situations de travaux'
        unique_together = ['project', 'number']
        ordering = ['-period_end']

    def __str__(self):
        return f'Situation n°{self.number} — {self.project.name}'


class BTPTimesheet(models.Model):
    """Pointage chantier."""
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='btp_timesheets')
    # Chantier FACULTATIF. Il etait obligatoire, ce qui rendait inexprimable
    # l'heure qui n'appartient a aucun chantier : atelier, entretien du
    # materiel, trajet, reunion, formation. Ces heures existent, sont payees,
    # et etaient donc soit absentes du pointage soit imputees a un chantier
    # au hasard -- ce qui faussait le cout du chantier en question.
    #
    # Attention en lecture : ts.project peut etre None. Voir le garde dans
    # templates/btp/timesheet_list.html.
    project = models.ForeignKey(
        BTPProject, on_delete=models.CASCADE, related_name='timesheets',
        null=True, blank=True, verbose_name='Chantier',
        help_text='Laisser vide pour une heure sans chantier (atelier, trajet, réunion).')
    employee = models.ForeignKey(User, on_delete=models.CASCADE, related_name='btp_timesheets')
    work_date = models.DateField('Date')
    hours = models.DecimalField('Heures', max_digits=5, decimal_places=2, default=8)
    overtime_hours = models.DecimalField('Heures sup', max_digits=5, decimal_places=2, default=0)
    task_description = models.CharField('Tâche', max_length=200, blank=True)
    notes = models.TextField('Notes', blank=True)
    is_validated = models.BooleanField('Validé', default=False)
    validated_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='validated_timesheets')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Pointage'
        verbose_name_plural = 'Pointages'
        ordering = ['-work_date']

    def __str__(self):
        return f'{self.employee.get_full_name()} — {self.project.name} — {self.work_date}'


# ─── ÉLECTRICITÉ : BIBLIOTHÈQUE DE PRIX ───────────────────────────────────────

class ElectricityPriceLibrary(models.Model):
    CATEGORY_CHOICES = [
        ('deplacement', 'Déplacement'), ('diagnostic', 'Diagnostic'),
        ('depannage', 'Dépannage'), ('installation', 'Installation'),
        ('tableau', 'Tableau électrique'), ('prise_interrupteur', 'Prise / Interrupteur'),
        ('eclairage', 'Éclairage'), ('borne_recharge', 'Borne de recharge'),
        ('domotique', 'Domotique'), ('vmc', 'VMC'), ('reseau', 'Réseau informatique'),
        ('chauffage', 'Chauffage électrique'), ('alarme', 'Alarme / Sécurité'),
        ('main_oeuvre', 'Main-d\'œuvre'), ('renovation', 'Rénovation'),
        ('mise_normes', 'Mise aux normes'), ('forfait', 'Forfait'), ('autre', 'Autre'),
    ]
    UNIT_CHOICES = [
        ('u', 'Unité'), ('h', 'Heure'), ('m2', 'm²'), ('ml', 'Mètre linéaire'),
        ('forfait', 'Forfait'), ('point', 'Point'), ('circuit', 'Circuit'),
    ]
    COMPLEXITY_CHOICES = [('simple', 'Simple'), ('medium', 'Intermédiaire'), ('complex', 'Complexe')]
    METIER_CHOICES = [
        ('', 'Interne uniquement (main-d\'œuvre, déplacement...)'),
        ('electricite', 'Électricité générale'), ('domotique', 'Domotique'),
        ('etancheite', 'Étanchéité'), ('informatique', 'Informatique & Réseaux'),
        ('renovation', 'Rénovation'), ('maintenance', 'Maintenance'),
    ]
    QUALITY_LEVEL_CHOICES = [
        ('standard', 'Standard'), ('premium', 'Premium'), ('luxe', 'Luxe / Haut de gamme'),
    ]

    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='electricity_price_library')
    code = models.CharField('Code', max_length=30, blank=True)
    name = models.CharField('Désignation', max_length=200)
    category = models.CharField('Catégorie', max_length=30, choices=CATEGORY_CHOICES, default='autre')
    description = models.TextField('Description', blank=True)
    unit = models.CharField('Unité', max_length=20, choices=UNIT_CHOICES, default='u')
    price_min = models.DecimalField('Prix minimum HT', max_digits=10, decimal_places=2, default=0)
    price_avg = models.DecimalField('Prix moyen HT', max_digits=10, decimal_places=2, default=0)
    price_max = models.DecimalField('Prix maximum HT', max_digits=10, decimal_places=2, default=0)
    duration_hours = models.DecimalField('Durée estimée (h)', max_digits=5, decimal_places=2, default=0)
    complexity = models.CharField('Complexité', max_length=10, choices=COMPLEXITY_CHOICES, default='medium')
    is_active = models.BooleanField('Actif', default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    # ── Catalogue produit (configurateurs publics multi-métiers, ex: NÉOSTRUCTURA) ──
    metier = models.CharField(
        'Métier (configurateur public)', max_length=20, choices=METIER_CHOICES, blank=True, default='',
    )
    product_family = models.CharField(
        'Famille de produit', max_length=100, blank=True, default='',
        help_text='Regroupe plusieurs gammes du même équipement (ex: "Prise / interrupteur") '
                   'dans le configurateur public. Laisser vide si ce poste n\'a qu\'une seule gamme.',
    )
    quality_level = models.CharField('Gamme', max_length=10, choices=QUALITY_LEVEL_CHOICES, default='standard')
    brand = models.CharField('Marque', max_length=100, blank=True, default='')
    reference = models.CharField('Référence produit', max_length=100, blank=True, default='')

    class Meta:
        verbose_name = 'Poste tarif électricité'
        verbose_name_plural = 'Bibliothèque prix électricité'
        ordering = ['category', 'name']

    def __str__(self):
        return f'{self.name} ({self.get_unit_display()})'

    @property
    def family_label(self):
        return self.product_family or self.name


# ─── DEMANDE GUIDÉE ───────────────────────────────────────────────────────────

class GuidedQuoteRequest(models.Model):
    REQUEST_TYPE_CHOICES = [
        ('depannage', 'Dépannage'), ('travaux', 'Travaux'),
        ('renovation', 'Rénovation'), ('mise_normes', 'Mise aux normes'),
        ('installation_neuve', 'Installation neuve'), ('autre', 'Autre'),
    ]
    STATUS_CHOICES = [
        ('new', 'Nouvelle'), ('to_analyze', 'À analyser'),
        ('complement_asked', 'Complément demandé'), ('estimate_sent', 'Pré-devis envoyé'),
        ('quote_created', 'Devis créé'), ('accepted', 'Acceptée'),
        ('refused', 'Refusée'), ('converted', 'Transformée en chantier'),
        ('archived', 'Archivée'),
    ]
    URGENCY_CHOICES = [('urgent', 'Urgent'), ('normal', 'Normal'), ('flexible', 'Flexible')]
    PROPERTY_TYPE_CHOICES = [
        ('apartment', 'Appartement'), ('house', 'Maison'), ('commercial', 'Local commercial'),
        ('office', 'Bureau'), ('workshop', 'Atelier'), ('building', 'Immeuble'), ('other', 'Autre'),
    ]
    QUALITY_LEVEL_CHOICES = [
        ('standard', 'Standard'), ('premium', 'Premium'), ('luxe', 'Luxe'),
    ]

    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='guided_quote_requests')
    reference = models.CharField('Référence', max_length=30, blank=True)
    request_type = models.CharField('Type de demande', max_length=30, choices=REQUEST_TYPE_CHOICES)
    status = models.CharField('Statut', max_length=30, choices=STATUS_CHOICES, default='new')
    urgency = models.CharField('Urgence', max_length=10, choices=URGENCY_CHOICES, default='normal')

    # Client info
    client_first_name = models.CharField('Prénom', max_length=100)
    client_last_name = models.CharField('Nom', max_length=100)
    client_email = models.EmailField('Email')
    client_phone = models.CharField('Téléphone', max_length=20, blank=True)
    create_portal_account = models.BooleanField('Créer espace client', default=False)

    # Adresse intervention
    address = models.CharField('Adresse', max_length=200, blank=True)
    zip_code = models.CharField('Code postal', max_length=10, blank=True)
    city = models.CharField('Ville', max_length=100, blank=True)
    floor = models.CharField('Étage', max_length=20, blank=True)
    digicode = models.CharField('Digicode', max_length=20, blank=True)
    parking = models.BooleanField('Parking disponible', default=False)
    # Coordonnées du chantier, mises en cache au premier géocodage pour ne pas
    # réinterroger le service à chaque recalcul d'estimation.
    site_latitude = models.DecimalField('Latitude chantier', max_digits=9, decimal_places=6, null=True, blank=True)
    site_longitude = models.DecimalField('Longitude chantier', max_digits=9, decimal_places=6, null=True, blank=True)

    # Bien
    property_type = models.CharField('Type de bien', max_length=20, choices=PROPERTY_TYPE_CHOICES, blank=True)
    surface = models.CharField('Surface', max_length=30, blank=True)
    quality_level = models.CharField('Niveau de gamme', max_length=10, choices=QUALITY_LEVEL_CHOICES, default='standard')

    # Réponses formulaire (JSON flexible — pièces, équipements, plan, etc.)
    answers = models.JSONField('Réponses', default=dict, blank=True)

    # Notes
    client_notes = models.TextField('Message client', blank=True)
    internal_notes = models.TextField('Notes internes', blank=True)

    # Liens ERP
    btp_project = models.ForeignKey(BTPProject, on_delete=models.SET_NULL, null=True, blank=True, related_name='guided_requests')
    btp_quote = models.ForeignKey(BTPQuote, on_delete=models.SET_NULL, null=True, blank=True, related_name='guided_requests')
    crm_customer_id = models.PositiveIntegerField('ID client CRM', null=True, blank=True)
    crm_prospect = models.ForeignKey(Prospect, on_delete=models.SET_NULL, null=True, blank=True, related_name='guided_quote_requests')
    assigned_to = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='assigned_guided_requests')

    # Créneaux souhaités
    preferred_slots = models.TextField('Créneaux souhaités', blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Demande guidée'
        verbose_name_plural = 'Demandes guidées'
        ordering = ['-created_at']

    def save(self, *args, **kwargs):
        if not self.reference:
            count = GuidedQuoteRequest.objects.filter(company=self.company).count()
            self.reference = f'DG-{count + 1:05d}'
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.reference} — {self.client_last_name} ({self.get_request_type_display()})'

    @property
    def client_full_name(self):
        return f'{self.client_first_name} {self.client_last_name}'.strip()

    @property
    def is_urgent(self):
        return self.urgency == 'urgent'


class GuidedQuotePhoto(models.Model):
    request = models.ForeignKey(GuidedQuoteRequest, on_delete=models.CASCADE, related_name='photos')
    photo = models.ImageField('Photo', upload_to='guided_quotes/photos/')
    caption = models.CharField('Légende', max_length=200, blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Photo demande'


class GuidedQuoteDocument(models.Model):
    request = models.ForeignKey(GuidedQuoteRequest, on_delete=models.CASCADE, related_name='documents')
    file = models.FileField('Fichier', upload_to='guided_quotes/docs/')
    name = models.CharField('Nom', max_length=200, blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Document demande'


# ─── PRÉ-DEVIS ESTIMATIF ──────────────────────────────────────────────────────

class GuidedQuoteEstimate(models.Model):
    request = models.OneToOneField(GuidedQuoteRequest, on_delete=models.CASCADE, related_name='estimate')
    # Montants
    amount_min_ht = models.DecimalField('Minimum HT', max_digits=12, decimal_places=2, default=0)
    amount_avg_ht = models.DecimalField('Estimé HT', max_digits=12, decimal_places=2, default=0)
    amount_max_ht = models.DecimalField('Maximum HT', max_digits=12, decimal_places=2, default=0)
    labor_amount = models.DecimalField('Main-d\'œuvre HT', max_digits=12, decimal_places=2, default=0)
    materials_amount = models.DecimalField('Fournitures HT', max_digits=12, decimal_places=2, default=0)
    travel_amount = models.DecimalField('Déplacement HT', max_digits=12, decimal_places=2, default=0)
    travel_distance_km = models.DecimalField(
        'Distance aller (km)', max_digits=7, decimal_places=1, default=0,
        help_text='Distance entreprise → chantier ; le déplacement est facturé aller-retour.',
    )
    urgency_surcharge = models.DecimalField('Majoration urgence HT', max_digits=10, decimal_places=2, default=0)
    vat_rate = models.DecimalField('TVA %', max_digits=5, decimal_places=2, default=20)
    total_ttc = models.DecimalField('Total TTC estimé', max_digits=12, decimal_places=2, default=0)
    duration_min_days = models.DecimalField('Durée min (jours)', max_digits=5, decimal_places=1, default=0)
    duration_max_days = models.DecimalField('Durée max (jours)', max_digits=5, decimal_places=1, default=0)
    complexity_level = models.CharField('Complexité', max_length=10, choices=[('simple', 'Simple'), ('medium', 'Intermédiaire'), ('complex', 'Complexe')], default='medium')
    disclaimer = models.TextField('Avertissement', default='Ce pré-devis est une estimation indicative basée sur les informations fournies. Le montant final pourra être ajusté après analyse technique, visite sur site ou validation par un responsable.')
    sent_to_client = models.BooleanField('Envoyé au client', default=False)
    sent_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Pré-devis estimatif'

    def __str__(self):
        return f'Estimation {self.request.reference}'


class GuidedQuoteEstimateItem(models.Model):
    estimate = models.ForeignKey(GuidedQuoteEstimate, on_delete=models.CASCADE, related_name='items')
    price_item = models.ForeignKey(ElectricityPriceLibrary, on_delete=models.SET_NULL, null=True, blank=True)
    description = models.CharField('Désignation', max_length=300)
    quantity = models.DecimalField('Quantité', max_digits=8, decimal_places=2, default=1)
    unit = models.CharField('Unité', max_length=20, default='u')
    unit_price_avg = models.DecimalField('PU moyen HT', max_digits=10, decimal_places=2, default=0)
    total_avg = models.DecimalField('Total moyen HT', max_digits=12, decimal_places=2, default=0)
    order = models.PositiveIntegerField('Ordre', default=0)

    class Meta:
        ordering = ['order']

    def save(self, *args, **kwargs):
        self.total_avg = self.quantity * self.unit_price_avg
        super().save(*args, **kwargs)


# ─── AFFECTATION SALARIÉ SUR CHANTIER ─────────────────────────────────────────

class SiteAssignment(models.Model):
    ROLE_CHOICES = [
        ('project_manager', 'Responsable chantier'), ('electrician', 'Électricien'),
        ('team_leader', 'Chef d\'équipe'), ('apprentice', 'Apprenti'),
        ('technician', 'Technicien'), ('works_manager', 'Conducteur de travaux'),
        ('business_manager', 'Chargé d\'affaires'), ('subcontractor', 'Sous-traitant'),
    ]

    project = models.ForeignKey(BTPProject, on_delete=models.CASCADE, related_name='site_assignments')
    employee = models.ForeignKey('hr.Employee', on_delete=models.CASCADE, related_name='site_assignments')
    role = models.CharField('Rôle', max_length=30, choices=ROLE_CHOICES, default='electrician')
    start_date = models.DateField('Début affectation', null=True, blank=True)
    end_date = models.DateField('Fin affectation', null=True, blank=True)
    planned_days = models.TextField('Jours d\'intervention prévus', blank=True)

    # Visibilité côté client
    visible_to_client = models.BooleanField('Visible par le client', default=True)
    client_can_contact = models.BooleanField('Client peut contacter', default=False)
    show_phone_to_client = models.BooleanField('Afficher téléphone au client', default=False)
    show_email_to_client = models.BooleanField('Afficher email au client', default=False)

    notes = models.TextField('Notes', blank=True)
    is_active = models.BooleanField('Actif', default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Affectation chantier'
        verbose_name_plural = 'Affectations chantier'
        unique_together = ['project', 'employee']

    def __str__(self):
        return f'{self.employee} — {self.project.name} ({self.get_role_display()})'


# ─── HEURES SAISIES SUR CHANTIER ──────────────────────────────────────────────

class TimeEntry(models.Model):
    STATUS_CHOICES = [
        ('draft', 'Saisi'), ('validated', 'Validé en interne'),
        ('client_visible', 'Visible client'), ('disputed', 'Contesté'), ('invoiced', 'Facturé'),
    ]

    project = models.ForeignKey(BTPProject, on_delete=models.CASCADE, related_name='time_entries')
    employee = models.ForeignKey('hr.Employee', on_delete=models.CASCADE, related_name='time_entries')
    work_date = models.DateField('Date')
    hours = models.DecimalField('Heures', max_digits=5, decimal_places=2)
    task_description = models.CharField('Tâche réalisée', max_length=300, blank=True)
    internal_comment = models.TextField('Commentaire interne', blank=True)
    client_comment = models.TextField('Commentaire visible client', blank=True)
    status = models.CharField('Statut', max_length=20, choices=STATUS_CHOICES, default='draft')
    visible_to_client = models.BooleanField('Visible client', default=False)
    validated_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Saisie d\'heures'
        verbose_name_plural = 'Saisies d\'heures'
        ordering = ['-work_date']

    def __str__(self):
        return f'{self.employee} — {self.project.name} — {self.work_date} ({self.hours}h)'


# ─── MESSAGERIE CLIENT ────────────────────────────────────────────────────────

class ClientConversation(models.Model):
    STATUS_CHOICES = [
        ('open', 'Ouverte'), ('waiting_client', 'En attente client'),
        ('waiting_manager', 'En attente responsable'), ('resolved', 'Traitée'), ('closed', 'Fermée'),
    ]

    project = models.ForeignKey(BTPProject, on_delete=models.CASCADE, related_name='conversations')
    subject = models.CharField('Sujet', max_length=200, default='Message chantier')
    status = models.CharField('Statut', max_length=20, choices=STATUS_CHOICES, default='open')
    created_by_client = models.BooleanField('Créé par le client', default=True)
    unread_by_client = models.PositiveIntegerField('Non lus (client)', default=0)
    unread_by_manager = models.PositiveIntegerField('Non lus (responsable)', default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    # ── La corbeille ──────────────────────────────────────────
    #
    # Un échange avec un client peut être réclamé en cas de litige : ce
    # qu'on a promis, et quand. Le bouton Supprimer MASQUE donc la ligne et
    # garde qui l'a retirée et quand, plutôt que de l'effacer. Même choix,
    # et même paire de champs, que la corbeille des photos de chantier.
    #
    # ATTENTION À CHAQUE LECTURE. Ce champ ne filtre rien tout seul. Les
    # lecteurs sont NOMMÉS dans tests/test_corbeille_messages_clients.py,
    # qui échoue si l'un d'eux est oublié — et ils sont des deux côtés :
    # l'ERP (`apps/btp/guided_quote_erp_views.py`) ET l'espace client
    # (`apps/portals/client_views.py`). Masquer d'un côté seulement
    # laisserait le client lire ce que l'ERP croit avoir retiré.
    corbeille_le = models.DateTimeField(
        'Mis à la corbeille le', null=True, blank=True, db_index=True)
    corbeille_par = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='+', verbose_name='Mis à la corbeille par')

    class Meta:
        verbose_name = 'Conversation client'
        ordering = ['-updated_at']

    def __str__(self):
        return f'{self.subject} — {self.project.name}'


class ClientMessage(models.Model):
    conversation = models.ForeignKey(ClientConversation, on_delete=models.CASCADE, related_name='messages')
    sender_name = models.CharField('Expéditeur', max_length=100)
    is_from_client = models.BooleanField('Message du client', default=True)
    is_internal = models.BooleanField('Note interne (non visible client)', default=False)
    content = models.TextField('Message')
    is_read_by_client = models.BooleanField('Lu par le client', default=False)
    is_read_by_manager = models.BooleanField('Lu par le responsable', default=False)
    created_task = models.BooleanField('Transformé en tâche', default=False)
    created_reservation = models.BooleanField('Transformé en réserve', default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    # ── La corbeille ──────────────────────────────────────────
    #
    # Un échange avec un client peut être réclamé en cas de litige : ce
    # qu'on a promis, et quand. Le bouton Supprimer MASQUE donc la ligne et
    # garde qui l'a retirée et quand, plutôt que de l'effacer. Même choix,
    # et même paire de champs, que la corbeille des photos de chantier.
    #
    # ATTENTION À CHAQUE LECTURE. Ce champ ne filtre rien tout seul. Les
    # lecteurs sont NOMMÉS dans tests/test_corbeille_messages_clients.py,
    # qui échoue si l'un d'eux est oublié — et ils sont des deux côtés :
    # l'ERP (`apps/btp/guided_quote_erp_views.py`) ET l'espace client
    # (`apps/portals/client_views.py`). Masquer d'un côté seulement
    # laisserait le client lire ce que l'ERP croit avoir retiré.
    corbeille_le = models.DateTimeField(
        'Mis à la corbeille le', null=True, blank=True, db_index=True)
    corbeille_par = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='+', verbose_name='Mis à la corbeille par')

    class Meta:
        verbose_name = 'Message client'
        ordering = ['created_at']

    def __str__(self):
        return f'{self.sender_name} — {self.created_at:%d/%m/%Y %H:%M}'


class MessageAttachment(models.Model):
    message = models.ForeignKey(ClientMessage, on_delete=models.CASCADE, related_name='attachments')
    file = models.FileField('Fichier', upload_to='client_messages/')
    name = models.CharField('Nom', max_length=200, blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)


# ─── DOCUMENTS CHANTIER ───────────────────────────────────────────────────────

class DocumentCategory(models.Model):
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='doc_categories')
    name = models.CharField('Nom', max_length=100)
    icon = models.CharField('Icône Bootstrap', max_length=50, default='file-earmark')
    order = models.PositiveIntegerField('Ordre', default=0)

    class Meta:
        ordering = ['order', 'name']

    def __str__(self):
        return self.name


class ProjectDocument(models.Model):
    DOC_TYPE_CHOICES = [
        ('quote', 'Devis'), ('invoice', 'Facture'), ('plan', 'Plan'),
        ('photo', 'Photo'), ('diagnostic', 'Diagnostic électrique'),
        ('attestation', 'Attestation'), ('pv_reception', 'PV de réception'),
        ('notice', 'Notice technique'), ('warranty', 'Garantie'),
        ('doe', 'DOE'), ('diuo', 'DIUO'), ('contract', 'Contrat'),
        ('amendment', 'Avenant'), ('work_order', 'Bon d\'intervention'),
        ('daily_report', 'Rapport journalier'), ('certificate', 'Certificat'),
        ('client_doc', 'Document client'), ('other', 'Autre'),
    ]

    project = models.ForeignKey(BTPProject, on_delete=models.CASCADE, related_name='project_documents')
    category = models.ForeignKey(DocumentCategory, on_delete=models.SET_NULL, null=True, blank=True)
    doc_type = models.CharField('Type', max_length=30, choices=DOC_TYPE_CHOICES, default='other')
    name = models.CharField('Nom', max_length=200)
    file = models.FileField('Fichier', upload_to='project_documents/')
    description = models.TextField('Description', blank=True)
    version = models.CharField('Version', max_length=20, default='1.0')

    # Visibilité et droits
    visible_to_client = models.BooleanField('Visible client', default=False)
    client_can_download = models.BooleanField('Client peut télécharger', default=True)
    client_can_comment = models.BooleanField('Client peut commenter', default=False)
    is_mandatory = models.BooleanField('Document obligatoire', default=False)
    requires_signature = models.BooleanField('Signature requise', default=False)
    is_signed = models.BooleanField('Signé', default=False)

    added_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    added_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    # ── La corbeille ─────────────────────────────────────────────────────
    #
    # Une photo retirée d'un chantier n'est pas détruite tout de suite :
    # elle est datée ici et reste récupérable pendant deux semaines. Une
    # photo de chantier peut servir de preuve en cas de litige, et un clic
    # de trop ne doit pas la faire disparaître à jamais.
    #
    # Un horodatage plutôt qu'un booléen, et ce n'est pas un détail : la
    # date de mise à la corbeille est ce qui permet d'afficher le temps
    # restant et de purger automatiquement au bon moment. Un booléen
    # obligerait à ajouter cette date ensuite, ou à ne jamais purger.
    #
    # ATTENTION À CHAQUE LECTURE. Ce champ ne filtre rien tout seul : les
    # endroits qui listent des documents doivent exclure explicitement
    # `corbeille_le__isnull=False`. Ils sont peu nombreux et nommés dans
    # tests/test_corbeille_photos.py, qui échoue si l'un est oublié.
    corbeille_le = models.DateTimeField(
        'Mis à la corbeille le', null=True, blank=True, db_index=True)
    corbeille_par = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='+', verbose_name='Mis à la corbeille par')

    class Meta:
        verbose_name = 'Document chantier'
        verbose_name_plural = 'Documents chantier'
        ordering = ['-added_at']

    def __str__(self):
        return f'{self.name} — {self.project.name}'


# ─── PLANNING CHANTIER ────────────────────────────────────────────────────────

class ProjectPlanStep(models.Model):
    STATUS_CHOICES = [
        ('pending', 'À venir'), ('in_progress', 'En cours'),
        ('waiting_client', 'En attente client'), ('waiting_material', 'En attente matériel'),
        ('done', 'Terminée'), ('delayed', 'Retardée'),
    ]
    STEP_TYPE_CHOICES = [
        ('technical_visit', 'Visite technique'), ('quote_validation', 'Validation devis'),
        ('material_prep', 'Préparation matériel'), ('work_start', 'Début travaux'),
        ('cable_pass', 'Passage câbles'), ('fitting', 'Pose appareillage'),
        ('panel', 'Tableau électrique'), ('tests', 'Tests'),
        ('commissioning', 'Mise en service'), ('cleaning', 'Nettoyage'),
        ('reception', 'Réception chantier'), ('reserve_lifting', 'Levée de réserves'), ('other', 'Autre'),
    ]

    project = models.ForeignKey(BTPProject, on_delete=models.CASCADE, related_name='plan_steps')
    name = models.CharField('Étape', max_length=200)
    step_type = models.CharField('Type', max_length=30, choices=STEP_TYPE_CHOICES, default='other')
    order = models.PositiveIntegerField('Ordre', default=0)
    planned_date = models.DateField('Date prévue', null=True, blank=True)
    actual_date = models.DateField('Date réelle', null=True, blank=True)
    status = models.CharField('Statut', max_length=20, choices=STATUS_CHOICES, default='pending')
    progress_percent = models.PositiveIntegerField('Avancement %', default=0)
    responsible = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    client_comment = models.TextField('Commentaire visible client', blank=True)
    visible_to_client = models.BooleanField('Visible client', default=True)
    client_can_validate = models.BooleanField('Client peut valider', default=False)
    validated_by_client = models.BooleanField('Validé par le client', default=False)
    validated_by_client_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'Étape planning'
        verbose_name_plural = 'Planning chantier'
        ordering = ['order']

    def __str__(self):
        return f'{self.project.name} — {self.name}'


# ─── AVENANTS CLIENT ──────────────────────────────────────────────────────────

class ClientChangeRequest(models.Model):
    STATUS_CHOICES = [
        ('requested', 'Demandée'), ('analyzing', 'En analyse'),
        ('quoting', 'Chiffrage en cours'), ('amendment_proposed', 'Avenant proposé'),
        ('accepted', 'Acceptée'), ('refused', 'Refusée'), ('integrated', 'Intégrée'),
    ]

    project = models.ForeignKey(BTPProject, on_delete=models.CASCADE, related_name='change_requests')
    reference = models.CharField('Référence', max_length=30, blank=True)
    title = models.CharField('Titre', max_length=200)
    description = models.TextField('Description')
    status = models.CharField('Statut', max_length=25, choices=STATUS_CHOICES, default='requested')
    requested_by_client = models.BooleanField('Demandé par le client', default=True)
    estimated_amount = models.DecimalField('Montant estimé HT', max_digits=12, decimal_places=2, null=True, blank=True)
    btp_quote = models.ForeignKey(BTPQuote, on_delete=models.SET_NULL, null=True, blank=True, related_name='change_request_amendments')
    internal_notes = models.TextField('Notes internes', blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Demande de modification'
        verbose_name_plural = 'Demandes de modification'
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.reference or "MOD"} — {self.title}'


class ChangeRequestItem(models.Model):
    change_request = models.ForeignKey(ClientChangeRequest, on_delete=models.CASCADE, related_name='items')
    description = models.CharField('Description', max_length=300)
    quantity = models.DecimalField('Quantité', max_digits=8, decimal_places=2, default=1)
    unit = models.CharField('Unité', max_length=20, blank=True)
    unit_price = models.DecimalField('PU HT', max_digits=10, decimal_places=2, null=True, blank=True)

    def __str__(self):
        return self.description


# ─── RÉSERVES CLIENT ──────────────────────────────────────────────────────────

class ProjectReservation(models.Model):
    IMPORTANCE_CHOICES = [('low', 'Faible'), ('medium', 'Moyenne'), ('high', 'Importante'), ('blocking', 'Bloquante')]
    STATUS_CHOICES = [
        ('new', 'Nouvelle'), ('analyzing', 'En analyse'), ('accepted', 'Acceptée'),
        ('refused', 'Refusée'), ('planned', 'Planifiée'), ('corrected', 'Corrigée'),
        ('lifted', 'Levée'), ('closed', 'Clôturée'),
    ]

    project = models.ForeignKey(BTPProject, on_delete=models.CASCADE, related_name='reservations')
    reference = models.CharField('Référence', max_length=30, blank=True)
    title = models.CharField('Titre', max_length=200)
    description = models.TextField('Description')
    room = models.CharField('Pièce concernée', max_length=100, blank=True)
    importance = models.CharField('Importance', max_length=10, choices=IMPORTANCE_CHOICES, default='medium')
    status = models.CharField('Statut', max_length=20, choices=STATUS_CHOICES, default='new')
    reported_by_client = models.BooleanField('Signalée par le client', default=True)
    assigned_to = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    planned_correction_date = models.DateField('Date correction prévue', null=True, blank=True)
    corrected_at = models.DateTimeField('Corrigée le', null=True, blank=True)
    validated_by_client = models.BooleanField('Validée par le client', default=False)
    internal_notes = models.TextField('Notes internes', blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Réserve'
        verbose_name_plural = 'Réserves'
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.reference or "RES"} — {self.title}'


class ReservationPhoto(models.Model):
    reservation = models.ForeignKey(ProjectReservation, on_delete=models.CASCADE, related_name='photos')
    photo = models.ImageField('Photo', upload_to='reservations/')
    caption = models.CharField('Légende', max_length=200, blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    # Même corbeille que ProjectDocument — voir le commentaire qui y
    # accompagne ce champ. La RÉSERVE, elle, n'est jamais mise à la
    # corbeille avec sa photo : c'est une malfaçon signalée, et elle reste
    # à traiter même sans son image.
    corbeille_le = models.DateTimeField(
        'Mis à la corbeille le', null=True, blank=True, db_index=True)
    corbeille_par = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='+', verbose_name='Mis à la corbeille par')


# ─── NOTIFICATIONS CLIENT ─────────────────────────────────────────────────────

class ClientNotification(models.Model):
    NOTIF_TYPE_CHOICES = [
        ('message', 'Nouveau message'), ('document', 'Nouveau document'),
        ('planning', 'Planning mis à jour'), ('project', 'Chantier mis à jour'),
        ('quote', 'Devis disponible'), ('invoice', 'Facture disponible'),
        ('amendment', 'Avenant à valider'), ('reservation', 'Réserve traitée'),
        ('intervention', 'Intervention planifiée'), ('hours', 'Heures mises à jour'),
    ]

    project = models.ForeignKey(BTPProject, on_delete=models.CASCADE, related_name='client_notifications', null=True, blank=True)
    client_email = models.EmailField('Email client')
    notif_type = models.CharField('Type', max_length=20, choices=NOTIF_TYPE_CHOICES)
    title = models.CharField('Titre', max_length=200)
    message = models.TextField('Message')
    link = models.CharField('Lien', max_length=300, blank=True)
    is_read = models.BooleanField('Lu', default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Notification client'
        verbose_name_plural = 'Notifications client'
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.get_notif_type_display()} — {self.client_email}'


# ─── Modèles de chantier : étapes et points de contrôle ──────────────────────
#
# POURQUOI CES QUATRE MODÈLES.
#
# ProjectPlanStep existait déjà — treize types d'étapes, dates, avancement,
# visibilité client — mais RIEN ne le remplissait : project_create
# enregistrait le chantier et s'arrêtait là, et seul le portail client savait
# lire ces étapes. Aucun écran ERP ne permettait d'en créer.
#
# Et il manquait l'essentiel : les POINTS À REMPLIR dans chaque étape, pour
# ne pas oublier ce qui compte — l'accès camion, le besoin d'une nacelle, la
# hauteur sous plafond. Aucune liste de contrôle n'existait dans le projet.
#
# Deux niveaux, et c'est délibéré :
#
#   ProjectTemplate / ...Step / ...Item   le MODÈLE, qu'on écrit une fois
#   ProjectPlanStep / ProjectStepItem     le CHANTIER, copie du modèle
#
# La copie est un INSTANTANÉ. Modifier le modèle plus tard ne doit pas
# réécrire les chantiers en cours : la question posée à un chef de chantier
# le mois dernier ne peut pas changer sous sa réponse. Le libellé, le type et
# le caractère obligatoire sont donc recopiés sur chaque point de chantier, et
# non lus à travers une clé vers le modèle.


class ProjectTemplate(models.Model):
    """Un modèle de chantier : ses étapes et leurs points de contrôle.

    Exemple : « Électricité neuf », « Rénovation d'appartement ». On le
    rédige une fois, et chaque nouveau chantier le copie.
    """

    company = models.ForeignKey(
        Company, on_delete=models.CASCADE, related_name='project_templates')
    name = models.CharField('Nom du modèle', max_length=150)
    description = models.TextField('Description', blank=True)
    # Appliqué quand l'utilisateur n'en choisit pas à la création. Un seul par
    # entreprise : le save() ci-dessous s'en assure.
    is_default = models.BooleanField('Modèle par défaut', default=False)
    is_active = models.BooleanField('Actif', default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Modèle de chantier'
        verbose_name_plural = 'Modèles de chantier'
        ordering = ['-is_default', 'name']
        unique_together = ['company', 'name']

    def __str__(self):
        return f'{self.name}{" (par défaut)" if self.is_default else ""}'

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if self.is_default:
            # Un seul modèle par défaut par entreprise. Sans cela, le choix
            # à la création d'un chantier dépendrait de l'ordre de tri —
            # donc du hasard.
            ProjectTemplate.objects.filter(
                company=self.company, is_default=True
            ).exclude(pk=self.pk).update(is_default=False)

    @property
    def nombre_de_points(self):
        return ProjectTemplateItem.objects.filter(step__template=self).count()


class ProjectTemplateStep(models.Model):
    """Une étape du modèle : « Visite technique », « Commande matériel »."""

    template = models.ForeignKey(
        ProjectTemplate, on_delete=models.CASCADE, related_name='steps')
    name = models.CharField('Étape', max_length=200)
    step_type = models.CharField(
        'Type', max_length=30, choices=ProjectPlanStep.STEP_TYPE_CHOICES,
        default='other')
    order = models.PositiveIntegerField('Ordre', default=0)
    # Décalage en jours depuis la date de début du chantier, pour proposer
    # une date prévue. Nul = pas de date proposée, l'étape sera datée à la
    # main.
    offset_days = models.IntegerField(
        'Décalage (jours)', null=True, blank=True,
        help_text='Nombre de jours après le début du chantier. '
                  'Laisser vide pour ne pas proposer de date.')
    visible_to_client = models.BooleanField('Visible client', default=True)
    client_can_validate = models.BooleanField(
        'Client peut valider', default=False)

    class Meta:
        verbose_name = 'Étape de modèle'
        verbose_name_plural = 'Étapes de modèle'
        ordering = ['order', 'pk']

    def __str__(self):
        return f'{self.template.name} — {self.name}'


ANSWER_TYPE_CHOICES = [
    ('yes_no', 'Oui / Non'),
    ('text', 'Texte'),
    ('number', 'Nombre'),
    ('date', 'Date'),
    ('choice', 'Choix dans une liste'),
    ('photo', 'Photo'),
    # Les deux derniers ne demandent pas de SAISIR une référence, ils
    # demandent de DÉSIGNER une fiche de l'ERP. Un numéro de devis recopié
    # à la main se trompe d'un chiffre, ne se clique pas, et ne se met pas
    # à jour quand le devis change de numéro. Désigner la fiche donne le
    # lien, le montant et le statut, et survit à la renumérotation.
    ('quote', 'Devis de l\'entreprise'),
    ('supplier', 'Fiche fournisseur'),
]


class ProjectTemplateItem(models.Model):
    """Un point à remplir dans une étape du modèle.

    « Nacelle nécessaire ? » en oui/non, « hauteur sous plafond » en nombre
    de mètres, « état de l'existant » en photo.
    """

    step = models.ForeignKey(
        ProjectTemplateStep, on_delete=models.CASCADE, related_name='items')
    label = models.CharField('Question', max_length=250)
    help_text = models.CharField('Précision', max_length=250, blank=True)
    answer_type = models.CharField(
        'Type de réponse', max_length=10, choices=ANSWER_TYPE_CHOICES,
        default='yes_no')
    unit = models.CharField(
        'Unité', max_length=20, blank=True,
        help_text='Pour un nombre : m, m², kg, A…')
    # Pour le type « choice ». JSONField et non texte à séparateurs : une
    # option contenant une virgule casserait le découpage.
    options = models.JSONField(
        'Options', default=list, blank=True,
        help_text='Liste des choix possibles, pour une réponse de type liste.')
    is_required = models.BooleanField('Obligatoire', default=False)
    order = models.PositiveIntegerField('Ordre', default=0)

    class Meta:
        verbose_name = 'Point de modèle'
        verbose_name_plural = 'Points de modèle'
        ordering = ['order', 'pk']

    def __str__(self):
        return self.label


class ProjectStepItem(models.Model):
    """Un point de contrôle d'un CHANTIER, avec sa réponse.

    La définition est RECOPIÉE du modèle et non lue à travers lui : voir
    l'en-tête de cette section. Un modèle retouché ne doit pas changer la
    question à laquelle on a déjà répondu.

    Les réponses vont dans des colonnes TYPÉES et non dans un JSON unique,
    et c'est le point qui compte : on veut pouvoir retrouver tous les
    chantiers où une nacelle est nécessaire, ou dont la hauteur sous plafond
    dépasse trois mètres. Un JSON opaque ne se filtre pas.
    """

    step = models.ForeignKey(
        ProjectPlanStep, on_delete=models.CASCADE, related_name='items')

    # ── Définition recopiée du modèle ────────────────────────────────────
    label = models.CharField('Question', max_length=250)
    help_text = models.CharField('Précision', max_length=250, blank=True)
    answer_type = models.CharField(
        'Type de réponse', max_length=10, choices=ANSWER_TYPE_CHOICES,
        default='yes_no')
    unit = models.CharField('Unité', max_length=20, blank=True)
    options = models.JSONField('Options', default=list, blank=True)
    is_required = models.BooleanField('Obligatoire', default=False)
    order = models.PositiveIntegerField('Ordre', default=0)

    # ── La réponse ───────────────────────────────────────────────────────
    answer_boolean = models.BooleanField('Oui / Non', null=True, blank=True)
    answer_text = models.TextField('Réponse', blank=True)
    answer_number = models.DecimalField(
        'Valeur', max_digits=12, decimal_places=3, null=True, blank=True)
    answer_date = models.DateField('Date', null=True, blank=True)
    answer_choice = models.CharField('Choix', max_length=250, blank=True)
    answer_photo = models.ImageField(
        'Photo', upload_to='btp/checklists/', null=True, blank=True)

    # La corbeille, pour la PHOTO seule. Le point de contrôle, lui, n'est
    # jamais supprimé : la question reste, et elle redevient « non
    # renseignée » — donc comptée par l'avertisseur de l'onglet Étapes.
    # Supprimer le point ferait disparaître du contrôle une case qu'il
    # faut encore remplir, et personne ne saurait qu'elle manque.
    #
    # C'est pour cela que `is_answered` consulte ce champ : une photo à la
    # corbeille ne répond plus à la question.
    photo_corbeille_le = models.DateTimeField(
        'Photo mise à la corbeille le', null=True, blank=True, db_index=True)
    photo_corbeille_par = models.ForeignKey(
        'auth.User', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='+', verbose_name='Photo retirée par')

    # Deux réponses qui DÉSIGNENT une fiche au lieu d'en recopier le
    # numéro. `related_name='+'` : ni un devis ni un fournisseur n'a
    # besoin de lister les points de contrôle qui le citent, et un
    # accesseur inverse de plus sur BTPQuote n'aiderait personne.
    #
    # SET_NULL et non PROTECT : supprimer un devis ne doit pas être
    # empêché parce qu'une case de chantier le cite. La case redevient
    # vide, donc « non renseigné », donc signalée — ce qui est le bon
    # comportement : le devis n'existe plus, la réponse non plus.
    answer_quote = models.ForeignKey(
        'btp.BTPQuote', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='+', verbose_name='Devis')
    answer_supplier = models.ForeignKey(
        'purchases.Supplier', on_delete=models.SET_NULL, null=True,
        blank=True, related_name='+', verbose_name='Fiche fournisseur')

    comment = models.CharField('Commentaire', max_length=300, blank=True)

    filled_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True,
        verbose_name='Rempli par')
    filled_at = models.DateTimeField('Rempli le', null=True, blank=True)

    class Meta:
        verbose_name = 'Point de contrôle'
        verbose_name_plural = 'Points de contrôle'
        ordering = ['order', 'pk']
        indexes = [
            # Pour « quels chantiers demandent une nacelle ? » : on filtre
            # sur le type et la réponse.
            models.Index(fields=['answer_type', 'answer_boolean']),
        ]

    def __str__(self):
        return f'{self.label} — {self.reponse_affichable or "non rempli"}'

    @property
    def is_answered(self):
        """Ce point a-t-il une réponse ?

        Un booléen à False EST une réponse — « nacelle nécessaire : non »
        n'est pas un oubli. D'où le test sur None et non sur la fausseté,
        qui est le piège de ce genre de propriété.
        """
        if self.answer_type == 'yes_no':
            return self.answer_boolean is not None
        if self.answer_type == 'number':
            return self.answer_number is not None
        if self.answer_type == 'date':
            return self.answer_date is not None
        if self.answer_type == 'photo':
            # Une photo à la corbeille ne répond plus à la question : le
            # point redevient « non renseigné » et le compteur de l'onglet
            # Étapes le signale. Sans cette condition, retirer une photo
            # laisserait le point compté comme rempli alors qu'il ne l'est
            # plus, et l'oubli dormirait jusqu'à la réception du chantier.
            return bool(self.answer_photo) and self.photo_corbeille_le is None
        if self.answer_type == 'choice':
            return bool(self.answer_choice)
        # `_id` et non l'objet : tester la clé évite une requête, et
        # surtout ne lève pas si la fiche visée a été supprimée.
        if self.answer_type == 'quote':
            return self.answer_quote_id is not None
        if self.answer_type == 'supplier':
            return self.answer_supplier_id is not None
        return bool((self.answer_text or '').strip())

    @property
    def reponse_affichable(self):
        """La réponse telle qu'on la montre, unité comprise."""
        if not self.is_answered:
            return ''
        if self.answer_type == 'yes_no':
            return 'Oui' if self.answer_boolean else 'Non'
        if self.answer_type == 'number':
            nombre = format(self.answer_number.normalize(), 'f')
            return f'{nombre} {self.unit}'.strip()
        if self.answer_type == 'date':
            return self.answer_date.strftime('%d/%m/%Y')
        if self.answer_type == 'photo':
            return 'Photo fournie'
        if self.answer_type == 'choice':
            return self.answer_choice
        if self.answer_type == 'quote':
            devis = self.answer_quote
            if devis is None:
                return ''
            numero = devis.number or 'Devis sans numéro'
            return f'{numero} — {devis.total_ht:.2f} € HT'
        if self.answer_type == 'supplier':
            fiche = self.answer_supplier
            return fiche.name if fiche else ''
        return self.answer_text


# ─── Les marges et les tarifs de l'entreprise ────────────────────────────────
#
# TROIS TABLES POUR UNE SEULE QUESTION : « a quel prix dois-je vendre ? »
#
# Le chantier sait ce qu'il COUTE -- fournitures achetees, heures passees.
# Le devis dit ce qu'on FACTURE. Entre les deux il manquait tout : les
# assurances, le loyer de l'atelier, le credit du fourgon, l'expert-comptable.
# Ces depenses-la ne s'imputent sur aucun chantier en particulier, et elles
# sont pourtant payees par les chantiers -- par tous les chantiers.
#
# `ChargeReguliere` les enumere. `ReglagesDeMarge` dit sur quel volume
# d'affaires elles se repartissent. `CoefficientDeVente` porte le resultat :
# le nombre par lequel on multiplie un debourse pour obtenir un prix de
# vente, par metier, parce qu'un chantier d'electricite et une etancheite
# n'ont ni la meme part de main-d'oeuvre ni la meme marge.

class ChargeReguliere(models.Model):
    """Une sortie d'argent qui revient : assurance, loyer, vehicule, logiciel.

    CE QUE CE N'EST PAS : un achat de chantier. `ProjectSupply` enregistre
    ce qu'on achete POUR un chantier, et son cout s'impute sur ce chantier.
    Ici ce sont les depenses qui tombent qu'il y ait du travail ou non, et
    qu'aucun chantier ne porte : la RC decennale, le credit du fourgon, le
    comptable, l'abonnement telephonique. Les confondre ferait compter deux
    fois les memes euros -- une fois sur le chantier, une fois dans le
    coefficient.

    LA PERIODICITE EST PORTEE PAR LA LIGNE, pas convertie a la saisie. Une
    assurance se paie 1 840 € par an et un loyer 650 € par mois : demander
    a l'exploitant de tout ramener a l'annee, c'est lui demander de faire
    treize multiplications et de les refaire a chaque revision de prix. Le
    montant reste celui de l'echeance qu'il recoit, et c'est le code qui
    annualise.
    """

    CATEGORIES = [
        ('assurance', 'Assurances'),
        ('vehicule', 'Véhicules et carburant'),
        ('materiel', 'Matériel, outillage et location'),
        ('local', 'Local, atelier, dépôt'),
        ('personnel', 'Personnel non imputé aux chantiers'),
        ('administratif', 'Comptable, banque, logiciels'),
        ('communication', 'Téléphone, internet, publicité'),
        ('impots', 'Impôts et taxes'),
        ('financier', 'Emprunts et crédits-bails'),
        ('autre', 'Autre'),
    ]
    """Dix familles, et pas un champ libre.

    Un champ libre produit « Assurance », « assurances » et « ASSUR. » dans
    la meme liste, et le total par famille devient illisible des la
    deuxieme annee. Dix suffisent a couvrir les frais generaux d'une
    entreprise du batiment ; « Autre » recueille le reste sans forcer
    personne a mentir sur la nature d'une depense.
    """

    PERIODICITES = [
        ('month', 'Par mois'),
        ('quarter', 'Par trimestre'),
        ('semester', 'Par semestre'),
        ('year', 'Par an'),
    ]

    #: Combien de fois par an tombe une echeance de chaque periodicite.
    #: Un dictionnaire et non une suite de `if` : la liste ci-dessus et
    #: cette table doivent avoir exactement les memes cles, et un test le
    #: verifie. Un `if` oublie rendrait zero sans rien dire.
    ECHEANCES_PAR_AN = {
        'month': 12,
        'quarter': 4,
        'semester': 2,
        'year': 1,
    }

    company = models.ForeignKey(Company, on_delete=models.CASCADE,
                                related_name='btp_charges_regulieres')
    label = models.CharField(
        'Désignation', max_length=200,
        help_text='Ce que vous payez : « RC décennale », « Loyer de '
                  'l’atelier », « Crédit-bail fourgon ».')
    category = models.CharField('Famille', max_length=20, choices=CATEGORIES,
                                default='autre')
    amount = models.DecimalField(
        'Montant HT', max_digits=12, decimal_places=2, default=0,
        help_text='Le montant de L’ÉCHÉANCE, pas du total annuel.')
    periodicity = models.CharField('Périodicité', max_length=10,
                                   choices=PERIODICITES, default='month')
    notes = models.TextField('Notes', blank=True)
    is_active = models.BooleanField(
        'Active', default=True,
        help_text='Décochez une charge qui ne court plus. Elle reste '
                  'visible mais sort du total.')
    """DESACTIVER PLUTOT QUE SUPPRIMER, et la case existe pour cela.

    Un contrat resilie en septembre a bien ete paye de janvier a aout. Le
    supprimer efface cette annee-la ; le laisser actif gonfle le
    coefficient de l'annee prochaine. La case le sort du total sans
    effacer la ligne.
    """

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Charge régulière'
        verbose_name_plural = 'Charges régulières'
        ordering = ['category', 'label']

    def __str__(self):
        return f'{self.label} — {self.amount:.2f} € {self.get_periodicity_display().lower()}'

    @property
    def montant_annuel(self):
        """Ce que cette charge coûte sur douze mois.

        Une périodicité inconnue rend zéro plutôt que de lever : une valeur
        écrite en base par une version antérieure ne doit pas faire tomber
        l'écran des marges. Le total sera trop bas, et c'est visible ;
        une erreur 500 ne l'est pas.
        """
        par_an = self.ECHEANCES_PAR_AN.get(self.periodicity, 0)
        return (self.amount or Decimal('0')) * par_an


class ReglagesDeMarge(models.Model):
    """Sur quel volume d'affaires les charges régulières se répartissent.

    UNE SEULE FICHE PAR ENTREPRISE, et un seul chiffre qui compte :
    `debourse_annuel_prevu`. Les frais généraux ne veulent rien dire tout
    seuls -- 60 000 € de charges, c'est écrasant pour un artisan seul et
    négligeable pour une entreprise de quinze personnes. Le taux de frais
    généraux est le rapport des deux, et c'est lui qui entre dans le
    coefficient.

    POURQUOI LE DÉBOURSÉ ET NON LE CHIFFRE D'AFFAIRES. Le déboursé est ce
    que l'entreprise prévoit de DÉPENSER en matériaux et en heures sur
    l'année -- la matière sur laquelle le coefficient s'applique. Répartir
    les frais généraux sur le chiffre d'affaires donnerait un taux à
    appliquer sur... le chiffre d'affaires, qu'on cherche justement à
    calculer. Le serpent se mordrait la queue, et le coefficient sortirait
    trop bas.

    POURQUOI UNE TABLE À PART ET NON UN CHAMP SUR `CompanySettings`.
    `CompanySettings` est partagé par tout l'ERP ; y ajouter un chiffre qui
    ne sert qu'au BTP ferait migrer une table que douze modules lisent. Le
    périmètre reste ici.
    """

    company = models.OneToOneField(
        Company, on_delete=models.CASCADE, related_name='btp_reglages_marge')

    debourse_annuel_prevu = models.DecimalField(
        'Déboursé annuel prévu HT', max_digits=14, decimal_places=2,
        default=0,
        help_text='Ce que vous prévoyez de dépenser dans l’année en '
                  'matériaux, fournitures et heures de chantier — hors '
                  'charges régulières. C’est la base sur laquelle les '
                  'charges se répartissent.')
    """ZÉRO EST UNE VALEUR, ET ELLE SIGNIFIE « JE N'AI PAS RÉPONDU ».

    Le taux de frais généraux est une division par ce nombre. À zéro, il
    n'existe pas -- et le code rend `None`, pas l'infini ni zéro. L'écran
    dit alors « renseignez votre déboursé annuel prévu » au lieu
    d'afficher un coefficient suggéré faux.
    """

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Réglages de marge'
        verbose_name_plural = 'Réglages de marge'

    def __str__(self):
        return f'Marges — {self.company.name}'


class CoefficientDeVente(models.Model):
    """Par quoi multiplier un déboursé pour obtenir un prix de vente.

    DEUX COEFFICIENTS ET NON UN SEUL. La main-d'œuvre et les matériaux ne
    portent pas la même charge : les heures supportent l'encadrement, les
    véhicules, les assurances de personnel ; un sac de ciment n'y est
    presque pour rien. Une entreprise qui applique 1,45 sur ses heures et
    1,20 sur ses achats a raison, et un coefficient unique l'obligerait à
    se tromper deux fois.

    UNE LIGNE PAR MÉTIER, et le métier vient de `BTPProject.METIER_CHOICES`
    -- pas d'un second jeu de codes inventé ici. Le devis connaît son
    chantier, le chantier connaît son métier : le lien est automatique,
    sans rien à choisir au moment du devis.

    `metier = ''` N'EST PAS UN TROU, c'est la ligne « Tous les travaux » :
    celle qui s'applique à un chantier sans métier déclaré, à un métier qui
    n'a pas sa propre ligne, et à un devis sans chantier du tout. Sans
    elle, la majorité des devis ne recevrait aucune marge.
    """

    company = models.ForeignKey(Company, on_delete=models.CASCADE,
                                related_name='btp_coefficients')
    metier = models.CharField(
        'Type de travaux', max_length=20, blank=True, default='',
        help_text='Vide : s’applique à tous les travaux qui n’ont pas '
                  'leur propre ligne.')
    """Les codes sont ceux de `BTPProject.METIER_CHOICES`.

    `choices` n'est volontairement PAS déclaré ici. Le premier couple de
    cette liste est `('', 'Non précisé')` : Django considérerait alors
    qu'un champ vide porte déjà un choix valide nommé « Non précisé »,
    et l'écran afficherait ce libellé-là pour la ligne qui veut dire
    « Tous les travaux ». Le formulaire pose la liste avec son propre
    premier libellé ; un test vérifie que tout code enregistré ici
    appartient bien à `METIER_CHOICES`.
    """

    coefficient_main_doeuvre = models.DecimalField(
        "Coefficient main-d'œuvre", max_digits=6, decimal_places=3,
        default=Decimal('1.000'),
        help_text='1,45 signifie : une heure qui coûte 30 € est vendue '
                  '43,50 €.')
    coefficient_materiaux = models.DecimalField(
        'Coefficient matériaux et fournitures', max_digits=6,
        decimal_places=3, default=Decimal('1.000'),
        help_text='1,20 signifie : un article acheté 100 € est vendu '
                  '120 €.')
    """UN À TROIS DÉCIMALES, ET LA VALEUR PAR DÉFAUT EST 1.

    1,000 veut dire « je vends à prix coûtant » -- c'est faux pour toute
    entreprise, mais c'est ce que fait l'ERP tant que personne n'a rien
    saisi, et il vaut mieux que l'écran l'affiche crûment qu'il n'invente
    une marge. Trois décimales parce que 1,428 n'est pas 1,43 : sur un
    chantier à 80 000 € de déboursé, l'arrondi au centième coûte 160 €.
    """

    marge_visee = models.DecimalField(
        'Marge visée sur le prix de vente %', max_digits=5, decimal_places=2,
        default=0,
        help_text='Ce que vous voulez qu’il reste APRÈS les charges '
                  'régulières. Sert à calculer le coefficient suggéré ; '
                  'n’entre dans aucun devis.')
    """CE CHAMP NE CHIFFRE AUCUN DEVIS, et c'est important de le dire.

    Il alimente la suggestion affichée à l'écran. Les deux coefficients
    ci-dessus, eux seuls, touchent un devis. Si l'exploitant saisit 25 %
    de marge visée et laisse ses coefficients à 1, aucun devis ne portera
    de marge -- parce que personne n'a validé la suggestion. Un chiffre
    qui s'appliquerait sans avoir été accepté serait exactement la marge
    cachée que ce module refuse.
    """

    notes = models.TextField('Notes', blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Coefficient de vente'
        verbose_name_plural = 'Coefficients de vente'
        ordering = ['metier']
        constraints = [
            models.UniqueConstraint(
                fields=['company', 'metier'],
                name='btp_un_coefficient_par_metier'),
        ]
        """Un seul coefficient par métier et par entreprise.

        Deux lignes pour le même métier rendraient le choix du code
        dépendant de l'ordre de la base : deux devis identiques
        sortiraient à deux prix. La contrainte est en base et non dans le
        formulaire seul, parce que l'écran n'est pas le seul chemin
        d'écriture.
        """

    def __str__(self):
        return f'{self.libelle_du_metier} — ×{self.coefficient_main_doeuvre}'

    @property
    def libelle_du_metier(self):
        """« Tous les travaux » pour la ligne par défaut, le métier sinon.

        Pas `get_metier_display()` : le champ ne porte pas de `choices`,
        pour la raison dite plus haut. Le libellé est donc cherché dans
        `METIER_CHOICES`, et un code inconnu se voit tel quel plutôt que
        de disparaître.
        """
        if not self.metier:
            return 'Tous les travaux'
        for code, libelle in BTPProject.METIER_CHOICES:
            if code and code == self.metier:
                return libelle
        return self.metier
