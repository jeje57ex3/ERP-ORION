from django import forms
from django.core.exceptions import ValidationError

from .models import Company


class CompanyForm(forms.ModelForm):
    """Les paramètres d'une entreprise.

    LE NIF N'EST PAS UN CHAMP DE CE MODÈLE, ET C'EST VOULU

    Il existait déjà, sur `fiscal_pt.ParametresFiscauxPT.nif` : c'est LUI
    que lisent le code QR des factures et l'en-tête du SAF-T. En ajouter un
    second sur `Company` aurait donné deux sources pour le même numéro
    légal — et le jour où l'un des deux seulement serait rempli, les
    factures seraient émises avec un NIF vide sans que rien ne le signale.

    Cette case ÉCRIT donc dans le champ existant. Elle ne fait que le
    rendre saisissable là où on le cherche, sans le dédoubler.
    """

    nif = forms.CharField(
        label='NIF de l’entreprise', required=False, max_length=20,
        help_text='Neuf chiffres, sans préfixe de pays. Même numéro que '
                  'celui de l’écran Fiscalité PT : il part dans le code QR '
                  'des factures et dans le SAF-T.',
        widget=forms.TextInput(attrs={'placeholder': '123456789',
                                      'inputmode': 'numeric'}))

    class Meta:
        model = Company
        fields = [
            'name', 'sector', 'email', 'phone', 'address', 'city',
            'zip_code', 'country', 'siret', 'vat_number', 'legal_form',
            'capital', 'logo', 'primary_color', 'secondary_color', 'accent_color',
            'currency', 'default_vat_rate', 'invoice_prefix', 'quote_prefix',
            'bank_name', 'iban', 'bic', 'website_url', 'is_active',
        ]
        widgets = {
            'address': forms.Textarea(attrs={'rows': 3}),
            'primary_color': forms.TextInput(attrs={'type': 'color'}),
            'secondary_color': forms.TextInput(attrs={'type': 'color'}),
            'accent_color': forms.TextInput(attrs={'type': 'color'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # La valeur affichée vient du réglage fiscal, seule source du NIF.
        # Sans cela, rouvrir l'écran montrerait une case vide alors qu'un
        # NIF est bien enregistré -- et l'enregistrement suivant
        # l'effacerait en silence.
        if self.instance.pk and not self.is_bound:
            self.fields['nif'].initial = self._nif_enregistre()

    def _nif_enregistre(self):
        reglages = self._reglages_fiscaux()
        return reglages.nif if reglages is not None else ''

    def _reglages_fiscaux(self):
        """Les réglages fiscaux de cette entreprise, s'ils existent.

        Import tardif, et par le nom de l'application : `core` est socle,
        `fiscal_pt` en dépend. L'importer en tête inverserait la dépendance.
        """
        from apps.fiscal_pt.models import ParametresFiscauxPT
        return ParametresFiscauxPT.objects.filter(
            company=self.instance).first()

    def clean_nif(self):
        """Le chiffre de contrôle est vérifié ICI, à la saisie.

        Deux chiffres intervertis respectent le format et désignent
        quelqu'un d'autre. L'erreur n'apparaîtrait alors qu'au moment où
        l'administration ne retrouve pas l'entreprise, des mois plus tard.
        On réutilise le validateur du module fiscal plutôt que d'en écrire
        un second qui finirait par diverger.
        """
        from apps.fiscal_pt.models import valider_nif
        valeur = (self.cleaned_data.get('nif') or '').strip()
        if not valeur:
            # Vide reste permis : toutes les entreprises de cet ERP ne sont
            # pas portugaises.
            return ''
        try:
            return valider_nif(valeur, obligatoire=False)
        except ValidationError as exc:
            raise forms.ValidationError(exc.messages)

    def save(self, commit=True):
        entreprise = super().save(commit=commit)
        if commit:
            self._enregistrer_le_nif(entreprise)
        return entreprise

    def _enregistrer_le_nif(self, entreprise):
        """Écrit le NIF dans les réglages fiscaux, et nulle part ailleurs.

        La ligne de réglages n'est CRÉÉE que si un NIF est saisi : en
        fabriquer une à chaque enregistrement doterait de paramètres
        fiscaux portugais toutes les entreprises françaises de la base.
        """
        from apps.fiscal_pt.models import ParametresFiscauxPT
        valeur = self.cleaned_data.get('nif') or ''
        reglages = ParametresFiscauxPT.objects.filter(
            company=entreprise).first()

        if reglages is None:
            if not valeur:
                return
            ParametresFiscauxPT.objects.create(company=entreprise, nif=valeur)
            return

        if reglages.nif != valeur:
            reglages.nif = valeur
            reglages.save(update_fields=['nif'])
