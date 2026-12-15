"""
apps/crm/models.py — CRM : Clients, Prospects, Opportunités, Contacts
"""
from django.db import models
from django.contrib.auth.models import User
from apps.core.models import Company
from apps.fiscal_pt import regime_tva


class Customer(models.Model):
    """Client de l'entreprise."""
    TYPE_CHOICES = [('individual', 'Particulier'), ('company', 'Société')]

    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='customers')
    customer_type = models.CharField('Type', max_length=20, choices=TYPE_CHOICES, default='company')
    code = models.CharField('Code client', max_length=20, blank=True)
    name = models.CharField('Nom / Raison sociale', max_length=200)
    contact_name = models.CharField('Nom contact', max_length=100, blank=True)
    email = models.EmailField('Email', blank=True)
    phone = models.CharField('Téléphone', max_length=20, blank=True)
    mobile = models.CharField('Mobile', max_length=20, blank=True)
    address = models.TextField('Adresse', blank=True)
    city = models.CharField('Ville', max_length=100, blank=True)
    zip_code = models.CharField('CP', max_length=10, blank=True)
    country = models.CharField('Pays', max_length=100, default='France')
    siret = models.CharField('SIRET', max_length=14, blank=True)
    vat_number = models.CharField('N° TVA', max_length=20, blank=True)
    # « blank=True » est ce qui rend le champ FACULTATIF au formulaire. Une
    # valeur par defaut ne le ferait pas : elle ne fournit que la valeur
    # initiale, et le champ resterait obligatoire — le formulaire refuserait
    # alors tout client sans NIF, en silence pour qui ne lit pas l'erreur.
    #
    # Trente caracteres : un NIF n'a pas la meme longueur d'un pays a
    # l'autre (neuf chiffres au Portugal et en Espagne, davantage ailleurs).
    # Calibrer sur un seul pays obligerait a migrer des qu'on en ajoute un.
    nif = models.CharField(
        'NIF', max_length=30, blank=True,
        help_text='Numéro d’identification fiscale du client.')
    # ─── Ce que la TVA portugaise demande de savoir d'un client ──────────
    #
    # Ces six champs ne servent QU'A la conformite portugaise et restent
    # vides pour une entreprise francaise, ou ils ne changent rien. Ils
    # sont ici et non sur un modele a part parce que l'arbre de decision
    # les lit sur la fiche du client : les mettre ailleurs obligerait a
    # ouvrir deux ecrans pour repondre a une seule question.
    qualite_tva = models.CharField(
        'Qualité (TVA PT)', max_length=20, blank=True,
        choices=regime_tva.QUALITES,
        help_text='Consommateur ou professionnel. Décide de la branche de '
                  'l’arbre de décision de la TVA.')
    statut_tva = models.CharField(
        'Statut TVA (PT)', max_length=20, blank=True,
        choices=regime_tva.STATUTS_TVA,
        help_text='C’est lui qui décide entre l’autoliquidation et la TVA '
                  'facturée. Obligatoire pour un client professionnel.')
    pays_etablissement = models.CharField(
        'Pays d’établissement (TVA)', max_length=10, blank=True,
        choices=(('PT', 'Portugal'), ('autre', 'Autre pays')),
        help_text='L’autoliquidation ne joue qu’entre assujettis ÉTABLIS '
                  'au Portugal. À ne pas confondre avec le pays de '
                  'l’adresse postale, qui peut différer.')
    preuve_statut_tva = models.FileField(
        'Preuve du statut TVA', upload_to='crm/preuves_tva/%Y/%m/',
        blank=True, null=True,
        help_text='Attestation du statut, pour le contrôle.')
    preuve_statut_tva_date = models.DateField(
        'Date de la preuve', null=True, blank=True)
    declare_verba_242 = models.BooleanField(
        'Déclare relever de la verba 2.42', default=False,
        help_text='Depuis le Decreto-Lei 97/2026, un client exonéré '
                  '(article 9.º ou 53.º) autoliquide aussi les travaux '
                  'verba 2.42 — mais il doit EN INFORMER l’entreprise. '
                  'Cochez la case quand il l’a fait.')

    website = models.URLField('Site web', blank=True)
    payment_terms = models.PositiveIntegerField('Délai paiement (j)', default=30)
    credit_limit = models.DecimalField('Limite crédit', max_digits=12, decimal_places=2, null=True, blank=True)
    discount_rate = models.DecimalField('Remise %', max_digits=5, decimal_places=2, default=0)
    notes = models.TextField('Notes', blank=True)
    salesperson = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='customers')
    is_active = models.BooleanField('Actif', default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='created_customers')

    class Meta:
        verbose_name = 'Client'
        verbose_name_plural = 'Clients'
        ordering = ['name']

    def __str__(self):
        return self.name


class Prospect(models.Model):
    """Prospect commercial."""
    STATUS_CHOICES = [
        ('new', 'Nouveau'),
        ('contacted', 'Contacté'),
        ('qualified', 'Qualifié'),
        ('proposal', 'Proposition'),
        ('negotiation', 'Négociation'),
        ('won', 'Gagné'),
        ('lost', 'Perdu'),
        ('inactive', 'Inactif'),
    ]

    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='prospects')
    name = models.CharField('Nom / Société', max_length=200)
    contact_name = models.CharField('Contact', max_length=100, blank=True)
    email = models.EmailField('Email', blank=True)
    phone = models.CharField('Téléphone', max_length=20, blank=True)
    city = models.CharField('Ville', max_length=100, blank=True)
    status = models.CharField('Statut', max_length=20, choices=STATUS_CHOICES, default='new')
    source = models.CharField('Source', max_length=100, blank=True)
    estimated_value = models.DecimalField('Valeur estimée', max_digits=12, decimal_places=2, null=True, blank=True)
    notes = models.TextField('Notes', blank=True)
    salesperson = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    next_action_date = models.DateField('Prochaine action', null=True, blank=True)
    converted_to_customer = models.ForeignKey(Customer, on_delete=models.SET_NULL, null=True, blank=True)
    is_active = models.BooleanField('Actif', default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Prospect'
        verbose_name_plural = 'Prospects'
        ordering = ['-created_at']

    def __str__(self):
        return self.name


class Contact(models.Model):
    """Contact associé à un client ou prospect."""
    company = models.ForeignKey(Company, on_delete=models.CASCADE)
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, null=True, blank=True, related_name='contacts')
    prospect = models.ForeignKey(Prospect, on_delete=models.CASCADE, null=True, blank=True, related_name='contacts')
    first_name = models.CharField('Prénom', max_length=100)
    last_name = models.CharField('Nom', max_length=100)
    job_title = models.CharField('Poste', max_length=100, blank=True)
    email = models.EmailField('Email', blank=True)
    phone = models.CharField('Téléphone', max_length=20, blank=True)
    mobile = models.CharField('Mobile', max_length=20, blank=True)
    is_primary = models.BooleanField('Contact principal', default=False)
    notes = models.TextField('Notes', blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Contact'
        verbose_name_plural = 'Contacts'

    def __str__(self):
        return f'{self.first_name} {self.last_name}'


class Opportunity(models.Model):
    """Opportunité commerciale."""
    STAGE_CHOICES = [
        ('prospecting', 'Prospection'),
        ('qualification', 'Qualification'),
        ('proposal', 'Proposition'),
        ('negotiation', 'Négociation'),
        ('closed_won', 'Gagné'),
        ('closed_lost', 'Perdu'),
    ]

    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='opportunities')
    name = models.CharField('Nom opportunité', max_length=200)
    customer = models.ForeignKey(Customer, on_delete=models.SET_NULL, null=True, blank=True, related_name='opportunities')
    prospect = models.ForeignKey(Prospect, on_delete=models.SET_NULL, null=True, blank=True, related_name='opportunities')
    stage = models.CharField('Étape', max_length=20, choices=STAGE_CHOICES, default='prospecting')
    probability = models.PositiveIntegerField('Probabilité %', default=10)
    expected_revenue = models.DecimalField('CA prévu', max_digits=12, decimal_places=2, null=True, blank=True)
    close_date = models.DateField('Date clôture prévue', null=True, blank=True)
    salesperson = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    notes = models.TextField('Notes', blank=True)
    lost_reason = models.TextField('Raison perte', blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Opportunité'
        verbose_name_plural = 'Opportunités'
        ordering = ['-created_at']

    def __str__(self):
        return self.name

    @property
    def weighted_revenue(self):
        if self.expected_revenue:
            return self.expected_revenue * self.probability / 100
        return 0


class CRMActivity(models.Model):
    """Historique d'activité CRM."""
    TYPE_CHOICES = [
        ('call', 'Appel téléphonique'),
        ('email', 'Email'),
        ('meeting', 'Réunion'),
        ('visit', 'Visite'),
        ('note', 'Note'),
        ('task', 'Tâche'),
    ]

    company = models.ForeignKey(Company, on_delete=models.CASCADE)
    activity_type = models.CharField('Type', max_length=20, choices=TYPE_CHOICES)
    subject = models.CharField('Sujet', max_length=200)
    description = models.TextField('Description', blank=True)
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, null=True, blank=True, related_name='activities')
    prospect = models.ForeignKey(Prospect, on_delete=models.CASCADE, null=True, blank=True, related_name='activities')
    opportunity = models.ForeignKey(Opportunity, on_delete=models.CASCADE, null=True, blank=True, related_name='activities')
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    date = models.DateTimeField('Date')
    duration_minutes = models.PositiveIntegerField('Durée (min)', default=0)
    is_done = models.BooleanField('Fait', default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Activité CRM'
        verbose_name_plural = 'Activités CRM'
        ordering = ['-date']

    def __str__(self):
        return f'{self.get_activity_type_display()} — {self.subject}'


# ─── Les campagnes de courriel commercial ────────────────────────────────────
#
# IMPORTEES EN FIN DE FICHIER, comme `apps/websites/models.py` le fait pour
# ses modeles de domaines. Django ne decouvre un modele que si son module est
# charge : le declarer dans un fichier a part sans l'importer ici le
# laisserait invisible -- pas de migration, pas de table, et une erreur a la
# premiere requete. Voir apps/crm/models_campagnes.py pour le detail.
from .models_campagnes import (  # noqa: E402,F401
    CADENCE_CHOIX,
    CIBLE_CHOIX,
    JOURS_PAR_CADENCE,
    TAILLE_DE_PAQUET,
    CampagneEmail,
    DesabonnementEmail,
    EnvoiDeCampagne,
)
