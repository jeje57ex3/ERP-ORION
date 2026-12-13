from django.contrib import admin
from .models import (
    AuditLog, CharteEmail, Company, CompanySettings, Connector, Notification,
)


class CompanySettingsInline(admin.StackedInline):
    model = CompanySettings
    extra = 0


@admin.register(Company)
class CompanyAdmin(admin.ModelAdmin):
    list_display = ['name', 'sector', 'city', 'email', 'is_active', 'created_at']
    list_filter = ['sector', 'is_active', 'country']
    search_fields = ['name', 'email', 'siret']
    prepopulated_fields = {'slug': ('name',)}
    inlines = [CompanySettingsInline]
    fieldsets = (
        ('Identité', {'fields': ('name', 'slug', 'sector', 'logo', 'is_active')}),
        ('Coordonnées', {'fields': ('email', 'phone', 'address', 'city', 'zip_code', 'country')}),
        ('Légal', {'fields': ('siret', 'siren', 'vat_number', 'rcs', 'legal_form', 'capital')}),
        ('Branding', {'fields': ('primary_color', 'secondary_color', 'accent_color')}),
        ('Paramètres', {'fields': ('currency', 'default_vat_rate', 'invoice_prefix', 'quote_prefix')}),
        ('Bancaire', {'fields': ('bank_name', 'iban', 'bic')}),
    )


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ['created_at', 'user', 'company', 'action', 'module', 'model_name', 'object_repr', 'ip_address']
    list_filter = ['action', 'module', 'company', 'created_at']
    search_fields = ['user__username', 'object_repr', 'description', 'ip_address']
    readonly_fields = [
        'created_at', 'user', 'company', 'action', 'module',
        'model_name', 'object_id', 'object_repr',
        'old_values', 'new_values', 'description', 'ip_address', 'user_agent',
    ]
    date_hierarchy = 'created_at'

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser


@admin.register(Connector)
class ConnectorAdmin(admin.ModelAdmin):
    list_display = ['company', 'connector_type', 'name', 'is_active', 'last_sync']
    list_filter = ['connector_type', 'is_active', 'company']


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ['user', 'title', 'level', 'is_read', 'created_at']
    list_filter = ['level', 'is_read']


# ─── La charte des courriels ───────────────────────────────────────────────
#
# L'ÉCRAN DÉDIÉ RESTE LA PORTE NORMALE : « Paramètres → Charte des e-mails »,
# avec son aperçu en direct et son envoi d'essai. Cette fiche existe pour le
# superadmin de l'appliance, qui doit pouvoir regarder la charte d'une
# entreprise sans basculer dessus — par exemple pour comprendre un courriel
# dont un client se plaint.
#
# `readonly_fields` sur la trace de modification : la recopier à la main
# ferait mentir l'historique.
@admin.register(CharteEmail)
class CharteEmailAdmin(admin.ModelAdmin):
    list_display = ('company', 'police', 'largeur_max', 'modifiee_le',
                    'modifiee_par')
    list_filter = ('police', 'afficher_entete', 'logo_position')
    search_fields = ('company__name', 'entete_titre')
    readonly_fields = ('modifiee_le',)
    fieldsets = (
        (None, {'fields': ('company',)}),
        ('En-tête et logo', {'fields': (
            'afficher_entete', 'logo', 'logo_position', 'logo_hauteur',
            'entete_titre', 'entete_sous_titre')}),
        ('Couleurs — vide = celle de l’entreprise', {'fields': (
            'couleur_entete', 'couleur_entete_texte', 'couleur_fond',
            'couleur_carte', 'couleur_texte', 'couleur_titre',
            'couleur_lien', 'couleur_bouton', 'couleur_bouton_texte',
            'couleur_bordure')}),
        ('Formes', {'fields': (
            'largeur_max', 'rayon_carte', 'rayon_bouton', 'rayon_image',
            'bouton_pleine_largeur', 'bordure_carte', 'ombre_carte')}),
        ('Texte', {'fields': ('police', 'taille_texte',
                              'alignement_titres')}),
        ('Pied de page', {'fields': ('pied_signature', 'pied_texte')}),
        ('Trace', {'fields': ('modifiee_le', 'modifiee_par')}),
    )
