"""
apps/core/models.py — Modèles fondamentaux ERP
Entreprises, configuration, audit, connecteurs, multi-base
"""
from django.db import models
from django.conf import settings
from django.contrib.auth.models import User
from django.utils.text import slugify
from django.urls import reverse


# ─── Choix secteur ────────────────────────────────────────────────────────────
SECTOR_CHOICES = [
    ('btp', 'BTP / Construction'),
    ('ecommerce', 'E-commerce'),
    ('commerce', 'Commerce / Négoce'),
    ('production', 'Production / Industrie'),
    ('audio', 'Audio / Audiovisuel'),
    ('services', 'Services'),
    ('other', 'Autre'),
]

SECTOR_COLORS = {
    'btp': '#F59E0B',
    'ecommerce': '#7C3AED',
    'commerce': '#2563EB',
    'production': '#16A34A',
    'audio': '#DB2777',
    'services': '#0891B2',
    'other': '#6B7280',
}


class Company(models.Model):
    """Entreprise / société dans l'ERP multi-tenant."""

    name = models.CharField('Nom', max_length=200)
    slug = models.SlugField('Slug', unique=True, blank=True)
    sector = models.CharField('Secteur', max_length=50, choices=SECTOR_CHOICES, default='other')
    logo = models.ImageField('Logo', upload_to='companies/logos/', blank=True, null=True)
    favicon = models.ImageField('Favicon', upload_to='companies/favicons/', blank=True, null=True)

    # Coordonnées
    email = models.EmailField('Email', blank=True)
    phone = models.CharField('Téléphone', max_length=20, blank=True)
    address = models.TextField('Adresse', blank=True)
    city = models.CharField('Ville', max_length=100, blank=True)
    zip_code = models.CharField('Code postal', max_length=10, blank=True)
    country = models.CharField('Pays', max_length=100, default='France')

    # Identifiants légaux
    siret = models.CharField('SIRET', max_length=14, blank=True)
    siren = models.CharField('SIREN', max_length=9, blank=True)
    vat_number = models.CharField('N° TVA intracommunautaire', max_length=20, blank=True)
    rcs = models.CharField('RCS', max_length=100, blank=True)
    capital = models.DecimalField('Capital social', max_digits=12, decimal_places=2, null=True, blank=True)
    legal_form = models.CharField('Forme juridique', max_length=50, blank=True)

    # Branding
    primary_color = models.CharField('Couleur primaire', max_length=7, default='#2563EB')
    secondary_color = models.CharField('Couleur secondaire', max_length=7, default='#0F172A')
    accent_color = models.CharField('Couleur accent', max_length=7, default='#38BDF8')

    # Paramètres
    currency = models.CharField('Devise', max_length=3, default='EUR')
    timezone = models.CharField('Fuseau horaire', max_length=50, default='Europe/Paris')
    date_format = models.CharField('Format date', max_length=20, default='%d/%m/%Y')
    invoice_prefix = models.CharField('Préfixe facture', max_length=10, default='FAC')
    quote_prefix = models.CharField('Préfixe devis', max_length=10, default='DEV')
    order_prefix = models.CharField('Préfixe commande', max_length=10, default='CMD')
    default_vat_rate = models.DecimalField('Taux TVA défaut', max_digits=5, decimal_places=2, default=20.00)

    # Bancaire
    bank_name = models.CharField('Banque', max_length=100, blank=True)
    iban = models.CharField('IBAN', max_length=34, blank=True)
    bic = models.CharField('BIC / SWIFT', max_length=11, blank=True)

    # Web
    website_url = models.URLField('Site web', blank=True)

    # ── Informations légales supplémentaires ──────────────────────────────────
    legal_name = models.CharField('Raison sociale', max_length=300, blank=True)

    # ── Statut entreprise ─────────────────────────────────────────────────────
    STATUS_CHOICES = [
        ('active', 'Active'),
        ('suspended', 'Suspendue'),
        ('archived', 'Archivée'),
        ('deleting', 'En suppression'),
        ('deleted', 'Supprimée'),
    ]
    status = models.CharField('Statut', max_length=20, choices=STATUS_CHOICES, default='active')
    is_active = models.BooleanField('Active', default=True)

    # ── Base de données dédiée ────────────────────────────────────────────────
    database_name = models.CharField('Nom base de données', max_length=100, blank=True)
    database_host = models.CharField('Hôte base', max_length=200, blank=True, default='127.0.0.1')
    database_user = models.CharField('Utilisateur base', max_length=100, blank=True, default='root')
    database_password = models.CharField('Mot de passe base', max_length=200, blank=True)
    database_port = models.PositiveIntegerField('Port base', default=3306)
    database_created = models.BooleanField('Base créée', default=False)
    database_created_at = models.DateTimeField('Base créée le', null=True, blank=True)
    database_archived = models.BooleanField('Base archivée', default=False)
    database_archived_at = models.DateTimeField('Base archivée le', null=True, blank=True)
    database_deleted = models.BooleanField('Base supprimée', default=False)
    database_deleted_at = models.DateTimeField('Base supprimée le', null=True, blank=True)

    created_at = models.DateTimeField('Créée le', auto_now_add=True)
    updated_at = models.DateTimeField('Modifiée le', auto_now=True)

    class Meta:
        verbose_name = 'Entreprise'
        verbose_name_plural = 'Entreprises'
        ordering = ['name']

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse('core:company_detail', kwargs={'pk': self.pk})

    @property
    def sector_color(self):
        return SECTOR_COLORS.get(self.sector, '#6B7280')

    @property
    def sector_label(self):
        return dict(SECTOR_CHOICES).get(self.sector, 'Autre')

    @property
    def full_address(self):
        parts = [self.address, self.zip_code, self.city, self.country]
        return ', '.join(p for p in parts if p)

    @property
    def db_alias(self):
        if self.database_name:
            return f'company_{self.pk}'
        return 'default'

    @property
    def status_color(self):
        return {
            'active': 'success', 'suspended': 'warning',
            'archived': 'secondary', 'deleting': 'danger', 'deleted': 'dark',
        }.get(self.status, 'secondary')


class CompanySettings(models.Model):
    """Paramètres étendus par entreprise."""
    company = models.OneToOneField(Company, on_delete=models.CASCADE, related_name='settings')
    # Numérotation — séquences gérées atomiquement par core/numbering.py
    next_invoice_number = models.PositiveIntegerField(default=1)
    next_quote_number = models.PositiveIntegerField(default=1)
    next_order_number = models.PositiveIntegerField(default=1)
    next_purchase_order_number = models.PositiveIntegerField(default=1)
    next_project_number = models.PositiveIntegerField(default=1)
    next_ticket_number = models.PositiveIntegerField(default=1)
    next_expense_report_number = models.PositiveIntegerField(default=1)
    next_delivery_number = models.PositiveIntegerField(default=1)
    next_return_number = models.PositiveIntegerField(default=1)
    next_credit_note_number = models.PositiveIntegerField(default=1)
    next_journal_entry_number = models.PositiveIntegerField(default=1)
    # Paiement
    payment_terms_days = models.PositiveIntegerField('Délai paiement (jours)', default=30)
    late_payment_rate = models.DecimalField('Taux pénalité retard', max_digits=5, decimal_places=2, default=10.00)
    # Mentions légales
    invoice_footer = models.TextField('Pied de facture', blank=True)
    quote_validity_days = models.PositiveIntegerField('Validité devis (jours)', default=30)

    # ── Frais de déplacement (devis guidé) ────────────────────────────────
    # Le coût est calculé à partir de la distance entreprise → chantier et du
    # prix du carburant, au lieu du forfait codé en dur historique.
    travel_billing_enabled = models.BooleanField('Facturer les déplacements', default=True)
    travel_base_address = models.CharField(
        'Adresse de départ', max_length=250, blank=True,
        help_text="Point de départ des interventions. Vide = adresse de l'entreprise.",
    )
    travel_base_zip_code = models.CharField('Code postal de départ', max_length=10, blank=True)
    travel_base_city = models.CharField('Ville de départ', max_length=100, blank=True)
    travel_country_code = models.CharField(
        'Code pays (ISO 2)', max_length=2, default='pt',
        help_text='Utilisé pour cibler le géocodage (pt = Portugal, fr = France).',
    )
    travel_base_latitude = models.DecimalField(
        'Latitude de départ', max_digits=9, decimal_places=6, null=True, blank=True,
        help_text='Rempli automatiquement par le géocodage de l\'adresse de départ.',
    )
    travel_base_longitude = models.DecimalField(
        'Longitude de départ', max_digits=9, decimal_places=6, null=True, blank=True,
    )
    fuel_price_per_liter = models.DecimalField(
        'Prix du carburant (€/L)', max_digits=6, decimal_places=3, default=1.800,
    )
    vehicle_consumption_l_per_100km = models.DecimalField(
        'Consommation véhicule (L/100 km)', max_digits=5, decimal_places=2, default=8.00,
    )
    travel_road_factor = models.DecimalField(
        'Coefficient routier', max_digits=4, decimal_places=2, default=1.30,
        help_text='Rapport entre distance routière réelle et distance à vol d\'oiseau (≈1.3).',
    )

    class Meta:
        verbose_name = 'Paramètres entreprise'
        verbose_name_plural = 'Paramètres entreprises'

    def __str__(self):
        return f'Paramètres — {self.company.name}'


class AuditLog(models.Model):
    """Journal d'audit des actions importantes."""
    ACTION_CHOICES = [
        ('create', 'Création'),
        ('update', 'Modification'),
        ('delete', 'Suppression'),
        ('login', 'Connexion'),
        ('logout', 'Déconnexion'),
        ('view', 'Consultation'),
        ('export', 'Export'),
        ('import', 'Import'),
        ('validate', 'Validation'),
        ('reject', 'Rejet'),
        ('payment', 'Paiement'),
        ('download', 'Téléchargement'),
        ('upload', 'Upload'),
        ('permission_change', 'Changement permission'),
        ('db_create', 'Création base'),
        ('db_delete', 'Suppression base'),
        ('db_backup', 'Sauvegarde base'),
        ('other', 'Autre'),
    ]

    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, verbose_name='Utilisateur')
    company = models.ForeignKey(Company, on_delete=models.SET_NULL, null=True, blank=True, verbose_name='Entreprise')
    action = models.CharField('Action', max_length=20, choices=ACTION_CHOICES)
    module = models.CharField('Module', max_length=50, blank=True)
    model_name = models.CharField('Modèle', max_length=100, blank=True)
    object_id = models.CharField('ID objet', max_length=50, blank=True)
    object_repr = models.CharField('Description objet', max_length=200, blank=True)
    old_values = models.JSONField('Anciennes valeurs', null=True, blank=True)
    new_values = models.JSONField('Nouvelles valeurs', null=True, blank=True)
    description = models.TextField('Description', blank=True)
    ip_address = models.GenericIPAddressField('Adresse IP', null=True, blank=True)
    user_agent = models.CharField('User Agent', max_length=500, blank=True)
    created_at = models.DateTimeField('Date', auto_now_add=True)

    class Meta:
        verbose_name = 'Journal d\'audit'
        verbose_name_plural = 'Journal d\'audit'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['company', 'created_at'], name='audit_comp_cre_idx'),
            models.Index(fields=['user', 'action'], name='audit_usr_act_idx'),
            models.Index(fields=['model_name', 'object_id'], name='audit_mod_obj_idx'),
        ]

    def __str__(self):
        return f'{self.get_action_display()} — {self.object_repr} — {self.created_at:%d/%m/%Y %H:%M}'


class Connector(models.Model):
    """Connecteurs vers services externes (Shopify, Stripe, etc.)."""
    CONNECTOR_TYPES = [
        ('shopify', 'Shopify'),
        ('woocommerce', 'WooCommerce'),
        ('prestashop', 'PrestaShop'),
        ('magento', 'Magento'),
        ('stripe', 'Stripe'),
        ('paypal', 'PayPal'),
        ('alma', 'Alma'),
        ('klarna', 'Klarna'),
        ('colissimo', 'Colissimo'),
        ('chronopost', 'Chronopost'),
        ('dhl', 'DHL'),
        ('bank', 'Banque'),
        ('ocr', 'OCR Factures'),
        ('esign', 'Signature électronique'),
        ('google_analytics', 'Google Analytics'),
        ('meta_pixel', 'Meta Pixel'),
        ('other', 'Autre'),
    ]

    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='connectors')
    connector_type = models.CharField('Type', max_length=30, choices=CONNECTOR_TYPES)
    name = models.CharField('Nom', max_length=100)
    api_url = models.URLField('URL API', blank=True)
    api_key = models.TextField('Clé API (chiffrée)', blank=True)
    api_secret = models.TextField('Secret API (chiffré)', blank=True)
    extra_config = models.JSONField('Configuration supplémentaire', default=dict, blank=True)
    is_active = models.BooleanField('Actif', default=False)
    last_sync = models.DateTimeField('Dernière sync', null=True, blank=True)
    sync_log = models.TextField('Log de sync', blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Connecteur'
        verbose_name_plural = 'Connecteurs'
        unique_together = ['company', 'connector_type']

    def __str__(self):
        return f'{self.get_connector_type_display()} — {self.company.name}'


class CompanyDatabase(models.Model):
    """Configuration et état de la base de données dédiée à une entreprise."""

    STATUS_CHOICES = [
        ('to_create', 'À créer'),
        ('created', 'Créée'),
        ('migration_pending', 'Migration en attente'),
        ('active', 'Active'),
        ('archived', 'Archivée'),
        ('error', 'Erreur'),
        ('deleted', 'Supprimée'),
    ]
    ENGINE_CHOICES = [
        ('django.db.backends.mysql', 'MySQL / MariaDB'),
        ('django.db.backends.postgresql', 'PostgreSQL'),
        ('django.db.backends.sqlite3', 'SQLite'),
    ]

    company = models.OneToOneField(Company, on_delete=models.CASCADE, related_name='company_database')
    database_alias = models.CharField('Alias Django', max_length=100, unique=True)
    database_name = models.CharField('Nom base', max_length=100)
    database_engine = models.CharField('Moteur', max_length=100, choices=ENGINE_CHOICES, default='django.db.backends.mysql')
    host = models.CharField('Hôte', max_length=200, default='127.0.0.1')
    port = models.PositiveIntegerField('Port', default=3306)
    user = models.CharField('Utilisateur', max_length=100, default='root')
    password_encrypted = models.TextField('Mot de passe (chiffré)', blank=True)
    status = models.CharField('Statut', max_length=30, choices=STATUS_CHOICES, default='to_create')
    is_active = models.BooleanField('Active', default=False)
    created_at = models.DateTimeField('Créée le', auto_now_add=True)
    last_migration_at = models.DateTimeField('Dernière migration', null=True, blank=True)
    last_backup_at = models.DateTimeField('Dernière sauvegarde', null=True, blank=True)
    last_error = models.TextField('Dernière erreur', blank=True)
    size_mb = models.FloatField('Taille estimée (Mo)', default=0)

    class Meta:
        verbose_name = 'Base de données entreprise'
        verbose_name_plural = 'Bases de données entreprises'

    def __str__(self):
        return f'{self.database_name} ({self.get_status_display()})'

    @property
    def status_color(self):
        return {
            'to_create': 'secondary', 'created': 'info', 'migration_pending': 'warning',
            'active': 'success', 'archived': 'secondary', 'error': 'danger', 'deleted': 'dark',
        }.get(self.status, 'secondary')


class CompanyAccess(models.Model):
    """Accès étendu d'un utilisateur à une entreprise (avec droits DB)."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='extended_company_accesses')
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='extended_accesses')
    role = models.CharField('Rôle', max_length=30, choices=[
        ('viewer', 'Lecteur'),
        ('user', 'Utilisateur'),
        ('manager', 'Responsable'),
        ('admin', 'Administrateur'),
        ('owner', 'Propriétaire'),
    ], default='user')
    is_active = models.BooleanField('Actif', default=True)
    is_default_company = models.BooleanField('Entreprise par défaut', default=False)
    can_manage_company = models.BooleanField('Peut gérer l\'entreprise', default=False)
    can_delete_company_database = models.BooleanField('Peut supprimer la base', default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Accès entreprise (étendu)'
        verbose_name_plural = 'Accès entreprises (étendus)'
        unique_together = ['user', 'company']

    def __str__(self):
        return f'{self.user.username} → {self.company.name} ({self.role})'


class Notification(models.Model):
    """Notifications internes utilisateurs."""
    LEVEL_CHOICES = [
        ('info', 'Information'),
        ('success', 'Succès'),
        ('warning', 'Avertissement'),
        ('danger', 'Alerte'),
    ]

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='core_notifications')
    company = models.ForeignKey(Company, on_delete=models.CASCADE, null=True, blank=True, related_name='core_notifications')
    title = models.CharField('Titre', max_length=200)
    message = models.TextField('Message')
    level = models.CharField('Niveau', max_length=10, choices=LEVEL_CHOICES, default='info')
    link = models.CharField('Lien', max_length=300, blank=True)
    is_read = models.BooleanField('Lu', default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Notification'
        ordering = ['-created_at']

    def __str__(self):
        return self.title


class SavedView(models.Model):
    """Vue sauvegardée par un utilisateur pour un module donné."""
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='saved_views',
    )
    company = models.ForeignKey(
        Company,
        on_delete=models.CASCADE,
        related_name='saved_views',
    )
    module = models.CharField('Module', max_length=50)
    name = models.CharField('Nom de la vue', max_length=100)
    filters_json = models.JSONField('Filtres', default=dict, blank=True)
    columns_json = models.JSONField('Colonnes', default=list, blank=True)
    sort_json = models.JSONField('Tri', default=dict, blank=True)
    is_default = models.BooleanField('Par défaut', default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Vue sauvegardée'
        verbose_name_plural = 'Vues sauvegardées'
        unique_together = [('user', 'company', 'module', 'name')]
        ordering = ['module', 'name']

    def __str__(self):
        return f'{self.module} — {self.name}'

    def save(self, *args, **kwargs):
        if self.is_default:
            SavedView.objects.filter(
                user=self.user,
                company=self.company,
                module=self.module,
                is_default=True,
            ).exclude(pk=self.pk).update(is_default=False)
        super().save(*args, **kwargs)


class UserPreference(models.Model):
    """Préférences UI par utilisateur."""
    THEME_CHOICES = [
        ('light', 'Clair'),
        ('dark', 'Sombre'),
        ('system', 'Système'),
    ]

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='preference',
    )
    theme = models.CharField('Thème', max_length=10, choices=THEME_CHOICES, default='light')
    compact_mode = models.BooleanField('Mode compact', default=False)
    sidebar_collapsed = models.BooleanField('Sidebar réduite', default=False)
    default_dashboard = models.CharField('Dashboard par défaut', max_length=50, blank=True)
    items_per_page = models.PositiveIntegerField('Éléments par page', default=25)
    language = models.CharField('Langue', max_length=10, default='fr')
    email_notifications = models.BooleanField('Notif. email', default=True)
    erp_notifications = models.BooleanField('Notif. ERP', default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Préférences utilisateur'
        verbose_name_plural = 'Préférences utilisateurs'

    def __str__(self):
        return f'Préférences de {self.user.username}'

    @classmethod
    def get_for_user(cls, user):
        pref, _ = cls.objects.get_or_create(user=user)
        return pref


class MaintenanceAnnonce(models.Model):
    """Ce qu'on annonce aux utilisateurs avant et pendant une interruption.

    **Pas de rattachement à une entreprise, et c'est délibéré** — contrairement
    à presque tout le reste de ce module. Le serveur est le même pour toutes
    les sociétés hébergées : une mise à jour les interrompt toutes, et une
    annonce par entreprise laisserait les autres dans le noir.

    **Deux mécanismes complémentaires, et non redondants.** Le fichier
    `maintenance.lock` est l'INTERRUPTEUR : il bloque l'accès, et il
    fonctionne même quand la base de données est indisponible — ce qui est
    précisément le cas pendant une migration. Cette annonce porte
    l'INFORMATION : le motif, l'heure, la durée attendue. Fusionner les deux
    dans la base rendrait la page de maintenance dépendante de ce qui est
    justement en train d'être modifié.

    Une annonce dont le début est à venir sert à PRÉVENIR : un bandeau
    s'affiche, sans rien bloquer. Le blocage, lui, ne vient que du verrou.
    """

    MOTIFS = [
        ('mise_a_jour', 'Mise à jour'),
        ('redemarrage', 'Redémarrage du serveur'),
        ('maintenance', 'Maintenance'),
    ]

    motif = models.CharField('Motif', max_length=20, choices=MOTIFS,
                             default='maintenance')
    message = models.TextField(
        'Message aux utilisateurs', blank=True,
        help_text='Facultatif. Ce qui s’affiche en plus du motif et de '
                  'l’heure — par exemple ce qui change, ou qui contacter.')

    debut_prevu = models.DateTimeField(
        'Début prévu',
        help_text='Le bandeau d’avertissement s’affiche dès maintenant, et '
                  'jusqu’à cette heure.')
    duree_minutes = models.PositiveIntegerField(
        'Durée attendue (minutes)', default=15,
        help_text='Sert à annoncer une heure de retour. Une estimation large '
                  'vaut mieux qu’une estimation optimiste.')

    active = models.BooleanField('Active', default=True)

    cree_par = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='annonces_maintenance', verbose_name='Annoncée par')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Annonce de maintenance'
        verbose_name_plural = 'Annonces de maintenance'
        ordering = ['-debut_prevu']
        indexes = [models.Index(fields=['active', 'debut_prevu'])]

    def __str__(self):
        return f'{self.get_motif_display()} — {self.debut_prevu:%d/%m/%Y %H:%M}'

    @property
    def fin_prevue(self):
        from datetime import timedelta
        return self.debut_prevu + timedelta(minutes=self.duree_minutes or 0)

    @property
    def a_commence(self):
        from django.utils import timezone
        return timezone.now() >= self.debut_prevu

    @property
    def est_terminee(self):
        from django.utils import timezone
        return timezone.now() > self.fin_prevue

    @classmethod
    def courante(cls):
        """L'annonce à afficher, ou None.

        Jamais d'exception : cette méthode est appelée depuis un processeur
        de contexte, donc sur CHAQUE page. Une table absente — entre le
        déploiement du code et l'application de la migration — ne doit pas
        rendre l'ERP inaccessible.
        """
        from django.utils import timezone

        try:
            return (cls.objects
                    .filter(active=True)
                    .filter(debut_prevu__lte=timezone.now()
                            + timezone.timedelta(days=7))
                    .order_by('debut_prevu')
                    .first())
        except Exception:
            return None


# ─── Réglages d'envoi des courriels ──────────────────────────────────────────

CHIFFREMENT_MAIL_CHOIX = [
    ('tls', 'STARTTLS (port 587, le cas le plus courant)'),
    ('ssl', 'SSL/TLS direct (port 465)'),
    ('aucun', 'Aucun (relais local sur 127.0.0.1:25)'),
]


class ReglagesMail(models.Model):
    """Le serveur SMTP par lequel l'ERP envoie ses courriels.

    **Pourquoi en base et non dans le .env.** Les réglages EMAIL_* n'existaient
    que dans `/opt/orion/backend/.env`, donc modifiables uniquement par SSH,
    suivis d'un redémarrage de gunicorn. Une fonction d'administration qui
    exige un terminal n'est pas administrable.

    **Pourquoi un seul jeu pour toute l'appliance.** L'adresse d'expédition,
    elle, varie déjà par marque — apps/ecommerce/order_emails.py et
    auth_views.py composent « no-reply@<marque>.fr ». Un serveur d'envoi
    unique avec plusieurs adresses d'expéditeur est le montage habituel, et
    c'est celui que le code fait déjà. Un SMTP par entreprise serait une
    extension, pas une correction.

    **Le mot de passe est chiffré** avec la même clé Fernet que les secrets de
    boutique (ORION_SECRET_ENCRYPTION_KEY, générée au provisioning). Il n'est
    jamais réaffiché : le formulaire le laisse vide et un champ vide conserve
    ce qui est enregistré — sinon enregistrer la page pour changer le port
    effacerait le mot de passe.
    """

    actif = models.BooleanField(
        default=False,
        verbose_name='Envoyer réellement les courriels',
        help_text='Tant que cette case est décochée, l’ERP utilise le mode de '
                  'repli (voir la page) et n’envoie rien vers l’extérieur.',
    )

    hote = models.CharField(
        max_length=255, blank=True,
        verbose_name='Serveur SMTP',
        help_text='Exemple : smtp-relay.brevo.com, ou 127.0.0.1 pour le '
                  'relais local installé par setup_mail_relay.sh.',
    )
    port = models.PositiveIntegerField(
        default=587,
        verbose_name='Port',
        help_text='587 pour STARTTLS, 465 pour SSL direct, 25 pour un relais '
                  'local.',
    )
    chiffrement = models.CharField(
        max_length=10, choices=CHIFFREMENT_MAIL_CHOIX, default='tls',
        verbose_name='Chiffrement',
    )
    utilisateur = models.CharField(
        max_length=255, blank=True,
        verbose_name='Identifiant',
        help_text='Vide si le serveur n’exige pas d’authentification, ce qui '
                  'est le cas d’un relais local.',
    )
    mot_de_passe_chiffre = models.TextField(
        blank=True, default='',
        verbose_name='Mot de passe (chiffré en base)',
    )

    adresse_expediteur = models.CharField(
        max_length=255, blank=True,
        verbose_name='Adresse d’expédition par défaut',
        help_text='Utilisée quand l’appel ne précise rien. Doit appartenir au '
                  'domaine autorisé par votre SPF, sinon le courriel part et '
                  'finit en indésirable.',
    )
    delai_secondes = models.PositiveIntegerField(
        default=10,
        verbose_name='Délai d’attente (secondes)',
        help_text='Au-delà, la tentative est abandonnée. Sans délai, un '
                  'serveur injoignable fait attendre la page entière.',
    )

    # ── Mémoire du dernier diagnostic ───────────────────────────────────────
    #
    # Le motif de la panne doit survivre à la page qui l'a provoquée. « Les
    # mails ne fonctionnent pas » sans message est précisément la situation
    # qu'on corrige : un échec constaté par un envoi réel, parfois des heures
    # plus tôt et dans une tâche de fond, doit rester lisible ici.
    dernier_test_le = models.DateTimeField(null=True, blank=True)
    dernier_test_reussi = models.BooleanField(null=True, blank=True)
    derniere_erreur = models.TextField(blank=True, default='')

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Réglages d’envoi des courriels'
        verbose_name_plural = 'Réglages d’envoi des courriels'

    def __str__(self):
        if not self.actif:
            return 'Courriels — envoi désactivé'
        return f'Courriels — {self.hote}:{self.port}'

    @classmethod
    def get_global(cls):
        """L'unique jeu de réglages, créé au besoin."""
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    @classmethod
    def courants(cls):
        """Les réglages, ou None si on ne peut pas les lire.

        Jamais d'exception : appelée depuis le backend d'envoi, donc
        potentiellement avant que la migration ne soit passée. Un courriel
        qui ne part pas vaut mieux qu'une erreur 500 sur la page qui le
        déclenche.
        """
        try:
            return cls.objects.filter(pk=1).first()
        except Exception:
            return None

    # ── Mot de passe ────────────────────────────────────────────────────────

    @property
    def mot_de_passe(self):
        """Le mot de passe en clair, ou '' s'il n'y en a pas / s'il est illisible.

        `decrypt_secret` rend '' aussi bien pour « aucun mot de passe » que
        pour « clé Fernet changée », deux situations différentes. D'où
        `mot_de_passe_illisible` ci-dessous, pour que la page puisse les
        distinguer au lieu d'afficher un champ vide dans les deux cas.
        """
        if not self.mot_de_passe_chiffre:
            return ''
        from apps.website_shop_settings.crypto import decrypt_secret
        return decrypt_secret(self.mot_de_passe_chiffre)

    @mot_de_passe.setter
    def mot_de_passe(self, valeur):
        if not valeur:
            self.mot_de_passe_chiffre = ''
            return
        from apps.website_shop_settings.crypto import encrypt_secret
        self.mot_de_passe_chiffre = encrypt_secret(valeur)

    @property
    def mot_de_passe_enregistre(self):
        """Un mot de passe est stocké (lisible ou non)."""
        return bool(self.mot_de_passe_chiffre)

    @property
    def mot_de_passe_illisible(self):
        """Stocké mais indéchiffrable : la clé de chiffrement a changé.

        Arrive après une restauration de base sur une appliance dont le .env
        a été régénéré. Sans ce signal, la page affiche « mot de passe
        enregistré » et l'authentification échoue sans raison visible.
        """
        return bool(self.mot_de_passe_chiffre) and not self.mot_de_passe

    # ── Aptitude à servir ───────────────────────────────────────────────────

    @property
    def utilisable(self):
        """Assez de réglages pour tenter un envoi.

        Le mot de passe n'en fait pas partie : un relais local sur
        127.0.0.1:25 n'en demande aucun.
        """
        return bool(self.actif and self.hote and self.port)

    @property
    def use_tls(self):
        return self.chiffrement == 'tls'

    @property
    def use_ssl(self):
        return self.chiffrement == 'ssl'


class VersionApplicationBureau(models.Model):
    """Une version publiée de l'application PC d'Orion ERP.

    POURQUOI UN MODÈLE PLUTÔT QU'UN LIEN EN DUR

    L'installeur est produit sur un poste Windows (voir
    `desktop/orion_desktop_app/installer/*.iss`) et n'a pas sa place dans le
    dépôt : c'est un binaire de plusieurs dizaines de méga-octets, qui
    changerait à chaque version. Écrire son adresse en dur dans un gabarit
    obligerait à livrer une mise à jour du code pour publier une version de
    l'application — autrement dit, à passer par un développeur.

    L'exploitant dépose donc le fichier depuis l'interface, et le bouton de
    téléchargement apparaît de lui-même.

    POURQUOI PLUSIEURS LIGNES ET NON UN RÉGLAGE UNIQUE

    Garder l'historique permet de republier la version précédente quand la
    dernière pose problème — sans quoi il faudrait retrouver l'ancien
    fichier ailleurs, au pire moment.
    """

    version = models.CharField(
        'Version', max_length=40,
        help_text='Par exemple « 1.4.2 ». Affichée à côté du bouton.')

    # DEUX FACONS DE PUBLIER, ET LA SECONDE N'EST PAS UN LUXE.
    #
    # L'application pese 673 Mo decompressee, dont 639 Mo de PySide6 (Qt et
    # son navigateur embarque). Meme comprimee par Inno Setup, elle depasse
    # largement les 100 Mo que le plan Cloudflare accepte par requete — or
    # l'ERP est servi par un tunnel Cloudflare. Un televersement depuis
    # l'interface serait donc REFUSE AVANT d'atteindre Django, et le message
    # viendrait de Cloudflare, pas de nous.
    #
    # Une version peut donc designer un fichier heberge ailleurs (une
    # « release » GitHub, par exemple : 2 Go par fichier, servis par leur
    # reseau). Le bouton y renvoie, et rien de lourd ne transite ni par
    # git, ni par le tunnel, ni par media/.
    fichier = models.FileField(
        'Fichier d’installation', upload_to='application-bureau/', blank=True,
        help_text='Pour un fichier de moins de 100 Mo. Au-delà, le tunnel '
                  'Cloudflare refuse l’envoi : utilisez plutôt le lien.')

    url_externe = models.URLField(
        'Lien de téléchargement', max_length=500, blank=True,
        help_text='L’adresse du fichier hébergé ailleurs (release GitHub, '
                  'serveur de fichiers…). À employer pour les installeurs '
                  'volumineux.')

    notes = models.TextField(
        'Nouveautés', blank=True,
        help_text='Ce que cette version apporte. Affiché aux utilisateurs.')

    # « blank=True » n'a pas de sens sur une case à cocher : une case non
    # cochée vaut False, elle n'est jamais « vide ». C'est « default » qui
    # compte ici.
    est_publiee = models.BooleanField(
        'Publiée', default=True,
        help_text='Décochez pour retirer cette version du bouton de '
                  'téléchargement sans la supprimer.')

    deposee_par = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
        blank=True, related_name='versions_application_deposees')
    deposee_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Version de l’application PC'
        verbose_name_plural = 'Versions de l’application PC'
        ordering = ['-deposee_le']

    def __str__(self):
        return f'Orion ERP {self.version}'

    def clean(self):
        """Un fichier OU un lien, mais pas rien.

        Sans cette verification, on pourrait publier une version qui ne
        mene nulle part : le bouton s'afficherait et ne telechargerait
        rien. C'est precisement le genre de panne qu'on ne voit qu'au
        moment ou quelqu'un en a besoin.
        """
        from django.core.exceptions import ValidationError

        if not self.fichier and not self.url_externe:
            raise ValidationError(
                'Indiquez un fichier d’installation ou un lien de '
                'téléchargement.')

    @property
    def lien_de_telechargement(self):
        """Ce vers quoi le bouton doit mener, quelle que soit la methode."""
        if self.url_externe:
            return self.url_externe
        if self.fichier:
            from django.urls import reverse
            return reverse('core_application_pc:telecharger')
        return ''

    @property
    def est_hebergee_ailleurs(self):
        return bool(self.url_externe and not self.fichier)

    @property
    def taille_lisible(self):
        """La taille du fichier, ou une chaîne vide s'il a disparu.

        Un fichier référencé en base mais absent du disque (restauration
        partielle, media/ non sauvegardé) ferait lever `FileNotFoundError`
        au rendu de la page. Un écran qui tombe pour afficher une taille
        serait un mauvais échange.
        """
        if not self.fichier:
            return ''
        try:
            octets = self.fichier.size
        except (OSError, ValueError):
            return ''
        for unite in ('o', 'Ko', 'Mo', 'Go'):
            if octets < 1024 or unite == 'Go':
                return f'{octets:.0f} {unite}' if unite == 'o' else f'{octets:.1f} {unite}'
            octets /= 1024
        return ''

    @classmethod
    def courante(cls):
        """La version à proposer au téléchargement, ou None.

        Rend None plutôt que de lever : tant qu'aucune version n'est
        déposée, le bouton ne doit pas s'afficher — pas faire tomber la
        page qui le porte.
        """
        return cls.objects.filter(est_publiee=True).first()


# ─── La charte graphique des courriels ──────────────────────────────────────
#
# Importée ici et non définie ici : ce fichier passe 900 lignes, et Django ne
# découvre les modèles que dans `models.py` ou dans ce qu'il importe. Même
# montage que `apps/crm/models_campagnes.py`.
from .models_charte_mail import (  # noqa: E402,F401
    ALIGNEMENTS,
    PILES_DE_POLICES,
    POLICES_COURRIEL,
    POSITIONS_LOGO,
    CharteEmail,
)
