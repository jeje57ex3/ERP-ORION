from django import forms

from apps.system_updates.models import SystemUpdateSettings
from apps.website_shop_settings.crypto import encrypt_secret


class SystemUpdateSettingsForm(forms.ModelForm):
    github_token = forms.CharField(
        required=False,
        widget=forms.PasswordInput(render_value=False),
        label='Jeton d\'accès GitHub',
        help_text="Requis si le dépôt est privé (scope 'repo' en lecture). "
                   "Laisser vide pour conserver le jeton existant.",
    )

    class Meta:
        model = SystemUpdateSettings
        fields = [
            'update_enabled',
            'manual_only',
            'git_remote',
            'git_branch',
            'require_backup_before_update',
            'require_health_check_before_update',
            'allow_rollback',
            'update_backend_enabled',
            'update_frontend_siecle_enabled',
            'update_frontend_lunea_enabled',
            'run_migrations',
            'collect_static',
            'restart_services',
            'maintenance_mode_during_update',
            'notify_admins',
            'notify_email',
            # Le capteur. L'intervalle est un reglage et non un horaire
            # Celery pour qu'il se change ICI, sans terminal.
            'auto_check_enabled',
            'auto_check_interval_hours',
        ]
        widgets = {
            'auto_check_interval_hours': forms.NumberInput(
                attrs={'min': 1, 'max': 168, 'step': 1}),
        }

    def save(self, commit=True):
        instance = super().save(commit=False)
        if self.cleaned_data.get('github_token'):
            instance.github_token_encrypted = encrypt_secret(self.cleaned_data['github_token'])
        if commit:
            instance.save()
        return instance


class ConfirmUpdateForm(forms.Form):
    confirm = forms.BooleanField(
        required=True,
        label='Je confirme vouloir lancer la mise à jour.',
    )
    backup_confirm = forms.BooleanField(
        required=True,
        label='Je confirme qu\'une sauvegarde sera lancée avant la mise à jour.',
    )


class ConfirmRollbackForm(forms.Form):
    confirm = forms.BooleanField(
        required=True,
        label='Je confirme vouloir lancer un rollback.',
    )


class ServerActionConfirmForm(forms.Form):
    confirm_text = forms.CharField(
        widget=forms.TextInput(attrs={'class': 'form-control', 'autocomplete': 'off'}),
    )

    def __init__(self, *args, expected_text='', **kwargs):
        self.expected_text = expected_text
        super().__init__(*args, **kwargs)
        self.fields['confirm_text'].label = f'Tapez {expected_text} pour confirmer'

    def clean_confirm_text(self):
        value = self.cleaned_data['confirm_text'].strip().upper()
        if value != self.expected_text:
            raise forms.ValidationError(f'Tapez exactement {self.expected_text} pour confirmer.')
        return value


class MaintenanceAnnonceForm(forms.ModelForm):
    """Annoncer une interruption à venir.

    `debut_prevu` dans le futur est le cas normal : le bandeau s'affiche
    dès l'enregistrement et jusqu'à l'heure dite, pour que chacun termine
    et enregistre. Une annonce au passé reste possible — on annonce parfois
    une interruption déjà commencée — mais elle ne prévient plus personne,
    et le formulaire le dit.
    """

    class Meta:
        from apps.core.models import MaintenanceAnnonce

        model = MaintenanceAnnonce
        fields = ['motif', 'debut_prevu', 'duree_minutes', 'message']
        widgets = {
            'motif': forms.Select(attrs={'class': 'form-select'}),
            'debut_prevu': forms.DateTimeInput(
                attrs={'class': 'form-control', 'type': 'datetime-local'},
                format='%Y-%m-%dT%H:%M'),
            'duree_minutes': forms.NumberInput(
                attrs={'class': 'form-control', 'min': 1, 'max': 1440}),
            'message': forms.Textarea(attrs={
                'class': 'form-control', 'rows': 3,
                'placeholder': 'Facultatif : ce qui change, ou qui '
                               'contacter pendant l’interruption.'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Le champ datetime-local du navigateur n'envoie pas de secondes :
        # sans ce format, Django refuse la valeur qu'il vient d'afficher.
        self.fields['debut_prevu'].input_formats = [
            '%Y-%m-%dT%H:%M', '%Y-%m-%d %H:%M', '%Y-%m-%dT%H:%M:%S',
        ]

    def clean_duree_minutes(self):
        duree = self.cleaned_data.get('duree_minutes') or 0
        if duree < 1:
            raise forms.ValidationError(
                'Indiquez une durée d’au moins une minute : elle sert à '
                'annoncer une heure de retour.')
        return duree
