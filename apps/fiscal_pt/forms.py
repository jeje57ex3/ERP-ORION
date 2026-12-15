"""apps/fiscal_pt/forms.py — La saisie des paramètres de conformité."""

from decimal import Decimal

from django import forms
from django.utils import timezone

from apps.core.form_widgets import DateISO

from . import isencao, it4billing, saft_import, tipos
from .models import (ConnexionIT4Billing, ParametresFiscauxPT,
                     SerieFiscale)


class ParametresForm(forms.ModelForm):
    class Meta:
        model = ParametresFiscauxPT
        fields = ('est_actif', 'nif', 'numero_de_certificat',
                  'region_par_defaut', 'regime_simplifiee',
                  'titre_impic', 'numero_impic', 'titre_impic_valide_jusquau',
                  'derniere_revue_tva',
                  'nom_editeur', 'nif_editeur', 'version_produit')
        widgets = {
            'nif': forms.TextInput(attrs={'class': 'form-control',
                                          'placeholder': '123456789'}),
            'numero_de_certificat': forms.TextInput(
                attrs={'class': 'form-control', 'placeholder': '0'}),
            'region_par_defaut': forms.Select(attrs={'class': 'form-select'}),
            'regime_simplifiee': forms.Select(attrs={'class': 'form-select'}),
            'nom_editeur': forms.TextInput(attrs={'class': 'form-control'}),
            'nif_editeur': forms.TextInput(attrs={'class': 'form-control'}),
            'version_produit': forms.TextInput(attrs={'class': 'form-control'}),
            'est_actif': forms.CheckboxInput(
                attrs={'class': 'form-check-input'}),
            'titre_impic': forms.Select(attrs={'class': 'form-select'}),
            'numero_impic': forms.TextInput(
                attrs={'class': 'form-control',
                       'placeholder': 'PT-00000/2026'}),
            # TYPE « DATE », ET PAS UN CHAMP DE TEXTE.
            #
            # Une date de validité saisie « 31/12/2027 » dans une case
            # libre part en base au format américain une fois sur dix, et
            # un titre valable jusqu'en décembre se met à bloquer les
            # factures dès janvier.
            'titre_impic_valide_jusquau': DateISO(
                attrs={'class': 'form-control', 'type': 'date'}),
            'derniere_revue_tva': DateISO(
                attrs={'class': 'form-control', 'type': 'date'}),
        }


class SerieForm(forms.ModelForm):
    """La série, et son code de validation.

    `prochain_numero` n'est PAS modifiable ici. Le laisser à la main
    ouvrirait deux portes qu'on ne peut pas refermer : reculer le compteur
    produit des numéros en doublon, l'avancer laisse un trou permanent
    dans la série. Les deux sont des manquements que le contrôle relève.
    """

    class Meta:
        model = SerieFiscale
        fields = ('type_document', 'nom', 'region', 'code_de_validation',
                  'cle', 'est_active')
        widgets = {
            'type_document': forms.Select(attrs={'class': 'form-select'}),
            'nom': forms.TextInput(attrs={'class': 'form-control',
                                          'placeholder': 'A'}),
            'region': forms.Select(attrs={'class': 'form-select'}),
            'code_de_validation': forms.TextInput(
                attrs={'class': 'form-control',
                       'placeholder': 'CSDF7T5H — rendu par l’AT'}),
            'cle': forms.Select(attrs={'class': 'form-select'}),
            'est_active': forms.CheckboxInput(
                attrs={'class': 'form-check-input'}),
        }

    def __init__(self, company, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.company = company

        # La liste des clés est restreinte à l'entreprise courante.
        #
        # Sans ce filtrage, le menu déroulant d'un ModelChoiceField propose
        # TOUTES les clés de l'installation : une entreprise pourrait
        # signer ses factures avec la clé d'une autre, et la fuite ne se
        # verrait nulle part à l'écran.
        from .models import CleDeSignature
        self.fields['cle'].queryset = CleDeSignature.objects.filter(
            company=company).order_by('-version')
        self.fields['cle'].empty_label = 'Clé active de l’entreprise'


class PeriodeForm(forms.Form):
    """La période d'un export SAF-T."""

    debut = forms.DateField(label='Du', widget=DateISO(
        attrs={'class': 'form-control'}))
    fin = forms.DateField(label='Au', widget=DateISO(
        attrs={'class': 'form-control'}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.is_bound:
            aujourdhui = timezone.now().date()
            self.fields['debut'].initial = aujourdhui.replace(month=1, day=1)
            self.fields['fin'].initial = aujourdhui

    def clean(self):
        donnees = super().clean()
        debut, fin = donnees.get('debut'), donnees.get('fin')
        if debut and fin and debut > fin:
            raise forms.ValidationError(
                'La date de début est postérieure à la date de fin.')
        return donnees


class LigneDeNoteDeDebitForm(forms.Form):
    """Une ligne de note de débit, saisie à la main.

    POURQUOI ELLE N'EST PAS RECOPIÉE DE LA FACTURE

    Une note de débit facture ce qui MANQUAIT à la facture : une
    révision de prix, une quantité sous-évaluée, une prestation oubliée.
    Reprendre les lignes d'origine facturerait la même chose une seconde
    fois, et le document serait signé avant que quiconque s'en aperçoive.
    """

    description = forms.CharField(
        label='Désignation', max_length=200, required=False,
        widget=forms.TextInput(attrs={'class': 'form-control',
                                      'placeholder': 'Révision de prix'}))
    quantite = forms.DecimalField(
        label='Qté', max_digits=12, decimal_places=3, required=False,
        widget=forms.NumberInput(attrs={'class': 'form-control',
                                        'step': '0.001'}))
    prix_unitaire = forms.DecimalField(
        label='Prix unitaire', max_digits=12, decimal_places=2,
        required=False,
        widget=forms.NumberInput(attrs={'class': 'form-control',
                                        'step': '0.01'}))
    taux = forms.DecimalField(
        label='TVA %', max_digits=5, decimal_places=2, required=False,
        widget=forms.NumberInput(attrs={'class': 'form-control',
                                        'step': '0.01'}))
    code_exoneration = forms.ChoiceField(
        label='Motif d’exonération', required=False,
        choices=[('', '—')] + list(isencao.choix()),
        widget=forms.Select(attrs={'class': 'form-select'}))

    def clean(self):
        donnees = super().clean()

        # UNE LIGNE VIDE EST UNE LIGNE VIDE, pas une ligne à zéro euro.
        #
        # Le formulaire propose trois lignes ; on en remplit souvent une.
        # Sans ce retour anticipé, les deux autres seraient validées, puis
        # facturées à zéro euro sans désignation — sur un document que la
        # signature rend définitif.
        if not any(donnees.get(nom) for nom in
                   ('description', 'quantite', 'prix_unitaire')):
            self.cleaned_data = {}
            return {}

        if not donnees.get('description'):
            raise forms.ValidationError(
                'Cette ligne porte un montant sans désignation. Le SAF-T '
                'exige « ProductDescription » sur chaque ligne.')

        quantite = donnees.get('quantite') or Decimal('1')
        prix = donnees.get('prix_unitaire')
        if prix is None:
            raise forms.ValidationError(
                'Cette ligne n’a pas de prix unitaire : il n’y a rien à '
                'réclamer.')

        taux = donnees.get('taux')
        if taux is None:
            raise forms.ValidationError(
                'Cette ligne n’a pas de taux de TVA. Pour une opération '
                'exonérée, saisissez 0 et choisissez le motif : une ligne '
                'sans TVA et sans motif fait rejeter le SAF-T.')

        donnees['quantite'] = quantite
        donnees['base'] = (quantite * prix).quantize(Decimal('0.01'))
        donnees['tva'] = (donnees['base'] * taux
                          / Decimal('100')).quantize(Decimal('0.01'))
        return donnees


LignesDeNoteDeDebitFormSet = forms.formset_factory(
    LigneDeNoteDeDebitForm, extra=3, can_delete=False)


class MoyenDePaiementForm(forms.Form):
    """Un moyen de paiement parmi plusieurs sur le même document.

    POURQUOI LE MONTANT EST FACULTATIF ICI, ET OBLIGATOIRE À PARTIR DE DEUX

    Un seul moyen sans montant vaut LE TOTAL du document — et c'est la
    seule valeur légale, que l'émission remplit depuis les lignes figées
    qu'elle vient de calculer. Le faire saisir à l'écran ferait entrer ici
    le cumul tenu par la facture de l'ERP, qui dérive d'un centime après
    une suppression de ligne ; au Portugal ce centime est signé.

    À partir de deux moyens, chacun doit porter le sien : « le total »
    réparti sur plusieurs n'a pas de valeur par défaut, et le schéma rend
    `PaymentAmount` obligatoire. C'est `tipos.valider_les_paiements` qui
    le refuse, au même endroit que la règle d'égalité des sommes — on ne
    la recopie pas ici, pour qu'il n'y ait jamais deux versions de la
    règle à maintenir.
    """

    # AUCUNE VALEUR PAR DÉFAUT, ET C'EST DÉLIBÉRÉ.
    #
    # `initial` s'applique à CHAQUE rangée d'un formset. Pré-remplir au
    # virement aurait donné trois moyens de paiement sur un reçu dont une
    # seule rangée est remplie — dont deux sans montant, ce que la règle
    # refuse. L'écran aurait été inutilisable dans son cas le plus
    # courant.
    #
    # Et le choix vide n'est pas qu'une commodité technique : une
    # quittance qui ne dit pas comment la somme est arrivée ne prouve pas
    # grand-chose. Mieux vaut un choix à faire qu'un défaut qui se glisse
    # dans un document signé.
    mecanisme = forms.ChoiceField(
        label='Moyen', required=False,
        choices=(('', '— Choisir le moyen —'),)
                + tuple(tipos.MECANISMES_DE_PAIEMENT),
        widget=forms.Select(attrs={'class': 'form-select form-select-sm'}))
    montant = forms.DecimalField(
        label='Montant', max_digits=14, decimal_places=2, required=False,
        min_value=Decimal('0.01'),
        widget=forms.NumberInput(attrs={'class': 'form-control '
                                                 'form-control-sm',
                                        'step': '0.01',
                                        'placeholder': 'Le total'}))

    def clean(self):
        donnees = super().clean()

        # UNE LIGNE AVEC UN MONTANT ET SANS MOYEN EST UN OUBLI, PAS UN VIDE.
        #
        # Le formset ignore les lignes entièrement vides — c'est ainsi
        # qu'on offre trois rangées sans en imposer trois. Mais une rangée
        # où quelqu'un a tapé 40 € en oubliant de choisir le moyen ne doit
        # pas disparaître en silence : la somme encaissée serait alors
        # inférieure au total, et le refus parlerait d'un écart de 40 €
        # sans dire d'où il vient.
        if donnees.get('montant') is not None and not donnees.get('mecanisme'):
            raise forms.ValidationError(
                'Ce montant n’a pas de moyen de paiement. Choisissez-en un, '
                'ou videz le montant.')
        return donnees


class BaseMoyensDePaiement(forms.BaseFormSet):
    """Au moins un moyen, et le contrôle est posé ici.

    POURQUOI SUR LE JEU ET NON SUR UNE RANGÉE

    « Au moins un » n'a de sens que pour l'ensemble : une rangée ne sait
    rien des deux autres. Rendre le champ obligatoire rangée par rangée
    en imposerait trois ; le laisser facultatif partout sans contrôle
    d'ensemble laisserait émettre un document qui n'atteste aucun moyen.

    `validate_min` de Django ne suffit pas : il compte les formulaires
    soumis, pas ceux qui portent un moyen — trois rangées vides le
    satisfont.
    """

    def clean(self):
        super().clean()
        if any(self.errors):
            # Une rangée déjà fautive dira ce qui lui manque. Ajouter
            # « choisissez un moyen » par-dessus enverrait corriger
            # ailleurs que là où le message précis est affiché.
            return

        remplis = [formulaire for formulaire in self.forms
                   if formulaire.cleaned_data.get('mecanisme')]
        if not remplis:
            raise forms.ValidationError(
                'Choisissez au moins un moyen de paiement. Une quittance '
                'qui ne dit pas comment la somme est arrivée ne prouve pas '
                'grand-chose, et le SAF-T attend le code du moyen.')


#: Trois rangées offertes, aucune imposée — et la première suffit.
MoyensDePaiementFormSet = forms.formset_factory(
    MoyenDePaiementForm, formset=BaseMoyensDePaiement, extra=3,
    can_delete=False)


def moyens_saisis(formset, date_par_defaut):
    """Les moyens réellement remplis, prêts pour l'émission.

    Rend `None` quand rien n'est saisi : l'appelant garde alors son
    comportement d'avant — un virement par défaut — au lieu de recevoir
    une liste vide, qui ferait refuser le document pour absence de
    paiement sur un écran où personne n'a rien demandé.
    """
    moyens = []
    for formulaire in formset:
        if not formulaire.cleaned_data:
            continue
        mecanisme = formulaire.cleaned_data.get('mecanisme')
        if not mecanisme:
            continue
        moyen = {'mecanisme': mecanisme, 'date': date_par_defaut}
        montant = formulaire.cleaned_data.get('montant')
        if montant is not None:
            moyen['montant'] = montant
        moyens.append(moyen)

    if not moyens:
        return None

    # UN SEUL MOYEN : ON RETIRE LE MONTANT SAISI S'IL ÉGALE LE TOTAL ?
    # Non — on ne retire rien. Si l'utilisateur a saisi un montant, il
    # est validé contre le total par la règle, qui dira l'écart. Le
    # défaut « le total » ne joue que sur un champ laissé vide, et c'est
    # exactement ce que fait l'absence de la clé « montant ».
    return moyens


class RecuForm(forms.Form):
    """L'encaissement qu'un reçu séparé atteste.

    POURQUOI LE MONTANT EST PRÉ-REMPLI ET NON IMPOSÉ

    Le défaut est le RESTE À ENCAISSER, parce que c'est le cas courant :
    on quittance ce qu'on vient de recevoir, et c'est le solde. Mais un
    acompte est précisément le cas où ce n'est pas le solde — c'est même
    la raison d'être du reçu séparé. Le champ reste donc modifiable, et
    c'est l'émission qui refuse un montant supérieur au reste : un reçu
    qui dépasse la créance atteste un argent que personne ne devait.
    """

    # LE MOYEN DE PAIEMENT N'EST PLUS UN CHAMP UNIQUE ICI.
    #
    # Il est porté par `MoyensDePaiementFormSet`, parce qu'un encaissement
    # peut arriver par plusieurs moyens à la fois — moitié en espèces,
    # moitié par carte — ce que le modèle, la règle et le SAF-T
    # acceptaient déjà, et que cet écran seul interdisait.
    montant = forms.DecimalField(
        label='Montant reçu', max_digits=14, decimal_places=2,
        min_value=Decimal('0.01'),
        widget=forms.NumberInput(attrs={'class': 'form-control',
                                        'step': '0.01'}))
    date_encaissement = forms.DateField(
        label='Date de l’encaissement',
        widget=DateISO(attrs={'class': 'form-control'}))
    description = forms.CharField(
        label='Précision (facultatif)', max_length=200, required=False,
        widget=forms.TextInput(
            attrs={'class': 'form-control',
                   'placeholder': 'Ex. « Acompte de 30 % »'}))

    def __init__(self, *args, reste=None, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.is_bound:
            self.fields['montant'].initial = reste
            self.fields['date_encaissement'].initial = timezone.now().date()


class ConnexionIT4BillingForm(forms.ModelForm):
    """Les réglages de la liaison, et le mot de passe qu'on ne réaffiche pas.

    LE PIÈGE QUE CE FORMULAIRE ÉVITE

    Un `PasswordInput` rendu avec sa valeur renverrait le mot de passe en
    clair dans le HTML de la page, à chaque affichage. Un `PasswordInput`
    rendu vide, lui, écraserait le mot de passe enregistré dès qu'on
    corrige un autre champ — par exemple le type de document. Les deux
    sont faux.

    D'où un champ HORS MODÈLE, facultatif, dont le vide signifie
    explicitement « ne change rien ». L'écran le dit, parce qu'un champ
    vide qui conserve une valeur n'a rien d'évident.
    """

    mot_de_passe = forms.CharField(
        label='Mot de passe IT4Billing', required=False,
        widget=forms.PasswordInput(attrs={'class': 'form-control',
                                          'autocomplete': 'new-password'},
                                   render_value=False),
        help_text='Laissez vide pour conserver le mot de passe déjà '
                  'enregistré. Il est chiffré en base et n’est jamais '
                  'réaffiché.')
    #: Vider volontairement, ce qui n'est pas la même chose que « ne rien
    #: changer ». Sans cette case, le seul moyen d'effacer un mot de passe
    #: serait d'en saisir un faux.
    effacer_le_mot_de_passe = forms.BooleanField(
        label='Effacer le mot de passe enregistré', required=False,
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}))

    class Meta:
        model = ConnexionIT4Billing
        fields = ('est_active', 'url_de_base', 'compte', 'utilisateur',
                  'type_de_document', 'moyen_de_paiement',
                  'id_taux_normal', 'id_taux_reduit', 'id_taux_intermediaire',
                  'id_taux_exonere', 'intervalle_minimal_ms')
        widgets = {
            'est_active': forms.CheckboxInput(
                attrs={'class': 'form-check-input'}),
            'url_de_base': forms.TextInput(
                attrs={'class': 'form-control',
                       'placeholder': it4billing.URL_PAR_DEFAUT}),
            'compte': forms.TextInput(attrs={'class': 'form-control',
                                             'placeholder': '123456789'}),
            'utilisateur': forms.TextInput(
                attrs={'class': 'form-control',
                       'placeholder': 'liaison-orion@exemple.pt',
                       'autocomplete': 'off'}),
            'type_de_document': forms.TextInput(
                attrs={'class': 'form-control',
                       'placeholder': 'Fatura-Recibo'}),
            'moyen_de_paiement': forms.TextInput(
                attrs={'class': 'form-control'}),
            'id_taux_normal': forms.NumberInput(
                attrs={'class': 'form-control', 'min': 0}),
            'id_taux_reduit': forms.NumberInput(
                attrs={'class': 'form-control', 'min': 0}),
            'id_taux_intermediaire': forms.NumberInput(
                attrs={'class': 'form-control', 'min': 0}),
            'id_taux_exonere': forms.NumberInput(
                attrs={'class': 'form-control', 'min': 0}),
            'intervalle_minimal_ms': forms.NumberInput(
                attrs={'class': 'form-control', 'min': 500}),
        }

    def clean(self):
        donnees = super().clean()
        if donnees.get('mot_de_passe') and donnees.get(
                'effacer_le_mot_de_passe'):
            raise forms.ValidationError(
                'Vous demandez à la fois d’effacer le mot de passe et d’en '
                'enregistrer un nouveau. Choisissez l’un des deux.')
        # Activer la liaison sans aucun mot de passe donnerait un écran
        # « actif » qui ne peut rien faire. On le refuse ICI et non dans le
        # modèle : le modèle ne voit pas la case « effacer », donc il ne
        # peut pas juger de l'état dans lequel l'enregistrement va finir.
        if donnees.get('est_active'):
            restera = (donnees.get('mot_de_passe')
                       or (self.instance.mot_de_passe_enregistre
                           and not donnees.get('effacer_le_mot_de_passe')))
            if not restera:
                self.add_error(
                    'mot_de_passe',
                    'La liaison ne peut pas être active sans mot de passe : '
                    'aucune session ne pourrait s’ouvrir.')
        return donnees

    def save(self, commit=True):
        connexion = super().save(commit=False)
        if self.cleaned_data.get('effacer_le_mot_de_passe'):
            connexion.mot_de_passe = ''
        elif self.cleaned_data.get('mot_de_passe'):
            connexion.mot_de_passe = self.cleaned_data['mot_de_passe']
        # Sinon : ON NE TOUCHE À RIEN. C'est tout l'objet de ce formulaire.
        if commit:
            connexion.save()
        return connexion


class ImportSAFTForm(forms.Form):
    """Le dépôt d'un fichier SAF-T produit par un autre logiciel.

    LA TAILLE EST CONTRÔLÉE ICI *ET* DANS LE LECTEUR, et ce n'est pas un
    doublon : ce formulaire protège l'écran, le lecteur protège toute
    autre entrée qui viendrait l'appeler. Une garde posée à un seul
    endroit n'est une garde que pour les appelants qu'on connaît
    aujourd'hui.
    """

    fichier = forms.FileField(
        label='Fichier SAF-T (XML)',
        widget=forms.ClearableFileInput(attrs={'class': 'form-control',
                                               'accept': '.xml,text/xml'}),
        help_text='L’export SAF-T de votre logiciel de facturation. Le même '
                  'fichier peut être redéposé sans risque : seuls les '
                  'documents encore inconnus sont ajoutés.')

    def clean_fichier(self):
        depose = self.cleaned_data['fichier']
        if depose.size > saft_import.LIMITE_OCTETS:
            raise forms.ValidationError(
                f'Le fichier pèse {depose.size // (1024 * 1024)} Mo, au-delà '
                f'de {saft_import.LIMITE_OCTETS // (1024 * 1024)} Mo.')
        if not depose.name.lower().endswith('.xml'):
            # On AVERTIT sur l'extension sans s'y fier : c'est le contenu
            # qui tranche, juste apres. Mais un fichier manifestement autre
            # merite un refus lisible plutot qu'une erreur d'analyse XML.
            raise forms.ValidationError(
                f'« {depose.name} » n’est pas un fichier XML. Un SAF-T est '
                'un fichier XML, parfois livré dans une archive qu’il faut '
                'ouvrir d’abord.')
        return depose
