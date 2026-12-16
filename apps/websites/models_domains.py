"""
apps/websites/models_domains.py — Modèles complémentaires pour la gestion des domaines Orion ERP
"""
from django.db import models
from django.contrib.auth.models import User
from apps.core.models import Company


class DomainDNSRecord(models.Model):
    """Enregistrement DNS attendu et détecté pour un domaine."""

    RECORD_TYPES = [
        ('A',     'A — Adresse IPv4'),
        ('AAAA',  'AAAA — Adresse IPv6'),
        ('CNAME', 'CNAME — Alias'),
        ('TXT',   'TXT — Texte'),
        ('MX',    'MX — Mail'),
        ('CAA',   'CAA — Autorité certificat'),
    ]
    STATUS_CHOICES = [
        ('pending', 'En attente'),
        ('valid',   'Valide'),
        ('invalid', 'Invalide'),
        ('missing', 'Manquant'),
    ]

    domain = models.ForeignKey(
        'websites.WebsiteDomain',
        on_delete=models.CASCADE,
        related_name='dns_records',
        verbose_name='Domaine',
    )
    record_type = models.CharField('Type', max_length=10, choices=RECORD_TYPES)
    name = models.CharField('Nom', max_length=253, help_text='Ex: @, www, _orion-verification')
    expected_value = models.CharField('Valeur attendue', max_length=500)
    detected_value = models.CharField('Valeur détectée', max_length=500, blank=True)
    status = models.CharField('Statut', max_length=20, choices=STATUS_CHOICES, default='pending')
    last_checked_at = models.DateTimeField('Dernier check', null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = 'websites'
        verbose_name = 'Enregistrement DNS'
        verbose_name_plural = 'Enregistrements DNS'
        ordering = ['record_type', 'name']

    def __str__(self):
        return f'{self.record_type} {self.name} — {self.domain.domain}'

    @property
    def is_valid(self):
        return self.status == 'valid'


class DomainRedirect(models.Model):
    """Redirection HTTP/HTTPS pour un domaine ou chemin."""

    REDIRECT_TYPES = [
        ('301', 'Redirection permanente (301)'),
        ('302', 'Redirection temporaire (302)'),
    ]

    company = models.ForeignKey(
        Company,
        on_delete=models.CASCADE,
        related_name='domain_redirects',
        verbose_name='Entreprise',
    )
    domain = models.ForeignKey(
        'websites.WebsiteDomain',
        on_delete=models.CASCADE,
        related_name='redirects',
        verbose_name='Domaine source',
    )
    source_path = models.CharField(
        'Chemin source',
        max_length=500,
        default='/',
        help_text='Ex: / pour tout le domaine, /ancienne-page pour une page spécifique',
    )
    target_url = models.CharField(
        'URL cible',
        max_length=500,
        help_text='Ex: https://nouveaudomaine.fr ou /nouvelle-page',
    )
    redirect_type = models.CharField('Type', max_length=3, choices=REDIRECT_TYPES, default='301')
    description = models.CharField('Description', max_length=200, blank=True)
    is_active = models.BooleanField('Active', default=True)
    hit_count = models.PositiveIntegerField('Utilisations', default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = 'websites'
        verbose_name = 'Redirection domaine'
        verbose_name_plural = 'Redirections domaine'
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.domain.domain}{self.source_path} → {self.target_url} ({self.redirect_type})'


class DomainConnectionLog(models.Model):
    """Historique complet des actions sur les domaines."""

    ACTION_CHOICES = [
        ('created',          'Domaine créé'),
        ('dns_checked',      'DNS vérifié (tentative)'),
        ('dns_verified',     'DNS validé'),
        ('dns_failed',       'DNS invalide'),
        ('dns_propagated',   'DNS propagé chez Cloudflare'),
        ('ssl_requested',    'SSL demandé'),
        ('ssl_active',       'SSL actif'),
        ('ssl_expired',      'SSL expiré'),
        ('set_primary',      'Défini comme principal'),
        ('disabled',         'Désactivé'),
        ('enabled',          'Réactivé'),
        ('deleted',          'Supprimé'),
        ('redirect_created', 'Redirection créée'),
        ('redirect_deleted', 'Redirection supprimée'),
        ('target_changed',   'Cible modifiée'),
        ('error',            'Erreur'),
    ]
    STATUS_CHOICES = [
        ('success', 'Succès'),
        ('error',   'Erreur'),
        ('info',    'Info'),
        ('warning', 'Avertissement'),
    ]

    company = models.ForeignKey(
        Company,
        on_delete=models.CASCADE,
        related_name='domain_logs',
        verbose_name='Entreprise',
        null=True,
        blank=True,
    )
    domain = models.ForeignKey(
        'websites.WebsiteDomain',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='logs',
        verbose_name='Domaine',
    )
    domain_name = models.CharField(
        'Nom domaine',
        max_length=253,
        blank=True,
        help_text='Copie pour historique après suppression du domaine',
    )
    action = models.CharField('Action', max_length=30, choices=ACTION_CHOICES)
    message = models.TextField('Message', blank=True)
    details = models.JSONField('Détails', default=dict, blank=True)
    status = models.CharField('Statut', max_length=20, choices=STATUS_CHOICES, default='info')
    created_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='domain_logs',
        verbose_name='Auteur',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = 'websites'
        verbose_name = 'Journal domaine'
        verbose_name_plural = 'Journal domaines'
        ordering = ['-created_at']

    def __str__(self):
        name = self.domain_name or (self.domain.domain if self.domain else '?')
        return f'{name} — {self.get_action_display()} ({self.created_at:%d/%m/%Y %H:%M})'

    def save(self, *args, **kwargs):
        if self.domain and not self.domain_name:
            self.domain_name = self.domain.domain
        if self.domain and not self.company_id:
            try:
                self.company = self.domain.company
            except Exception:
                pass
        super().save(*args, **kwargs)


class CloudflareAccount(models.Model):
    """
    Intégration Cloudflare optionnelle.
    Permet la gestion DNS automatique via l'API Cloudflare.
    Non activé par défaut.
    """

    company = models.ForeignKey(
        Company,
        on_delete=models.CASCADE,
        related_name='cloudflare_accounts',
        verbose_name='Entreprise',
    )
    api_token = models.CharField(
        'Token API Cloudflare',
        # 500 et non 200 : Django derive un maxlength HTML de cette valeur, et
        # le navigateur TRONQUE silencieusement tout collage au-dela. Le champ
        # etant de type password, la valeur est masquee : impossible de voir
        # que le jeton a ete coupe. Constate en production, avec un jeton
        # refuse sans explication.
        max_length=500,
        help_text=(
            "Jeton d'API (Mon profil > Jetons d'API), ~40 caractères. Zone > DNS > Edit pour les enregistrements. Pour piloter les tunnels, il faut EN PLUS une portée de compte : Account > Cloudflare Tunnel > Edit, avec le compte coché dans Account Resources."
        ),
    )
    account_id = models.CharField('ID compte Cloudflare', max_length=100, blank=True)
    email = models.EmailField('Email Cloudflare', blank=True)
    label = models.CharField('Libellé', max_length=100, blank=True, default='Principal')
    is_active = models.BooleanField('Actif', default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = 'websites'
        verbose_name = 'Compte Cloudflare'
        verbose_name_plural = 'Comptes Cloudflare'

    def __str__(self):
        return f'Cloudflare — {self.company.name} ({self.label})'

    def save(self, *args, **kwargs):
        """Nettoie le jeton À L'ENREGISTREMENT, pas seulement à l'usage.

        POURQUOI ICI ET PAS SEULEMENT DANS LES EN-TÊTES

        Chaque constructeur d'en-têtes applique déjà `.strip()`, mais il y
        en avait TROIS, et une seule le faisait. Nettoyer à la source est la
        seule place qui ne peut pas diverger : ce qui est en base est propre,
        quel que soit le chemin qui le relira ensuite.

        CE QUE CELA CORRIGE CONCRÈTEMENT : un jeton collé depuis le tableau
        de bord de Cloudflare emporte souvent une espace ou un retour à la
        ligne. Le champ est de type mot de passe, donc la valeur est masquée
        — on ne peut pas voir le caractère de trop. Cloudflare répond alors
        « Authentication error », exactement comme pour un jeton sans
        droits, et l'on cherche la panne du côté des permissions.
        """
        if self.api_token:
            self.api_token = self.api_token.strip()
        if self.account_id:
            # L'identifiant de compte entre dans l'URL : une espace y serait
            # encodée en %20 et désignerait un compte qui n'existe pas.
            self.account_id = self.account_id.strip()
        return super().save(*args, **kwargs)

    def get_zones(self) -> list:
        """Liste les zones Cloudflare (nécessite l'API token)."""
        try:
            import requests

            # TROISIEME COPIE DU MEME EN-TETE, et elle ne nettoyait pas le
            # jeton. Un jeton colle depuis le tableau de bord porte souvent
            # une espace ou un retour a la ligne : il etait alors accepte
            # par un ecran d'Orion et refuse par un autre. On delegue a
            # l'unique implementation.
            from .cloudflare_service import _headers
            headers = _headers(self.api_token)
            r = requests.get('https://api.cloudflare.com/client/v4/zones', headers=headers, timeout=10)
            data = r.json()
            if data.get('success'):
                return data.get('result', [])
        except Exception:
            pass
        return []


class CloudflareTunnel(models.Model):
    """
    Tunnel Cloudflare (cloudflared) — restaurée après suppression accidentelle
    (classe retirée de ce fichier sans migration ni nettoyage des vues
    apps/websites/views_cloudflare.py et views_tunnel.py, alors que la table
    websites_cloudflaretunnel existait toujours en base avec des données
    réelles). Champs identiques à la migration d'origine
    (0013_cloudflare_tunnel, jamais commitée sur git).
    """
    company = models.ForeignKey(
        Company,
        on_delete=models.CASCADE,
        related_name='cloudflare_tunnels',
        verbose_name='Entreprise',
    )
    cloudflare_account = models.ForeignKey(
        CloudflareAccount,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='tunnels',
        verbose_name='Compte Cloudflare',
    )
    tunnel_id = models.CharField(
        'ID Tunnel', max_length=100, blank=True,
        help_text='UUID du tunnel (ex: 00000000-0000-0000-0000-000000000000)',
    )
    name = models.CharField('Nom', max_length=100)
    credentials_file = models.CharField(
        'Fichier credentials', max_length=500, blank=True,
        help_text='Chemin du .json de credentials cloudflared. Linux : /etc/cloudflared/<uuid>.json — Windows : %USERPROFILE%/.cloudflared/<uuid>.json',
    )
    config_file = models.CharField(
        'Fichier config.yml', max_length=500, blank=True,
        help_text='Chemin du config.yml. Linux : /etc/cloudflared/config.yml — Windows : %USERPROFILE%/.cloudflared/config.yml',
    )
    is_active = models.BooleanField('Actif', default=True)
    notes = models.TextField('Notes', blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = 'websites'
        verbose_name = 'Tunnel Cloudflare'
        verbose_name_plural = 'Tunnels Cloudflare'
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.name} ({self.tunnel_id[:8]})' if self.tunnel_id else self.name


class TunnelIngressRule(models.Model):
    """Règle d'ingress d'un tunnel Cloudflare — restaurée, voir CloudflareTunnel."""

    tunnel = models.ForeignKey(
        CloudflareTunnel,
        on_delete=models.CASCADE,
        related_name='ingress_rules',
        verbose_name='Tunnel',
    )
    website = models.ForeignKey(
        'websites.Website',
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='tunnel_rules',
        verbose_name='Site associé',
    )
    hostname = models.CharField(
        'Hostname', max_length=253,
        help_text='Ex: login.elysiums.fr (sans https://)',
    )
    service = models.CharField(
        'Service local', max_length=200,
        help_text='Ex: http://localhost:8000',
    )
    order = models.PositiveSmallIntegerField('Ordre', default=0)
    # SÉPARER L'ACCÈS À L'ERP DES SITES WEB.
    #
    # Une publication remplace la configuration ENTIÈRE du tunnel : une
    # erreur sur un site web peut donc emporter la règle par laquelle
    # l'ERP lui-même est joignable — et l'écran qui permettrait de la
    # réparer devient alors inaccessible, ce qui n'est rattrapable que
    # depuis le tableau de bord Cloudflare.
    #
    # Ce drapeau est volontairement porté par la RÈGLE et non déduit d'un
    # réglage : l'exploitant n'a pas de terminal, il doit pouvoir le
    # cocher et le décocher depuis l'interface. Deux réglages voisins
    # (`ORION_PUBLIC_LOGIN_URL`, `SIECLE_STORE_DOMAIN`) existent d'ailleurs
    # sans être lus par aucun settings — s'y fier donnerait une protection
    # qui ne protège rien.
    protegee = models.BooleanField(
        'Règle protégée', default=False,
        help_text="Empêche une publication de supprimer cette règle ou d'en "
                  "changer le service. À cocher pour le domaine par lequel "
                  "l'ERP est joignable.",
    )
    is_active = models.BooleanField('Actif', default=True)
    dns_synced = models.BooleanField('DNS synchronisé', default=False)
    dns_synced_at = models.DateTimeField('DNS sync à', null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = 'websites'
        verbose_name = "Règle d'ingress"
        verbose_name_plural = "Règles d'ingress"
        ordering = ['order', 'hostname']

    def __str__(self):
        return f'{self.hostname} → {self.service}'

    @property
    def local_port(self):
        """Port extrait de service si c'est un localhost (ex: http://localhost:9000 -> 9000),
        sinon None — utilisé par TunnelIngressRuleForm comme raccourci de saisie."""
        import re
        match = re.match(r'^https?://localhost:(\d+)/?$', self.service or '')
        return int(match.group(1)) if match else None
