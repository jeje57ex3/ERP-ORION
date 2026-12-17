from decimal import Decimal

from django import forms
from django.urls import reverse

from .models import (
    BTPPhase,
    BTPProject,
    BTPQuote,
    BTPQuoteLine,
    BTPTimesheet,
    ChargeReguliere,
    CoefficientDeVente,
    Material,
    ProjectLabour,
    ProjectSupply,
    ReglagesDeMarge,
    SituationOfWorks,
    WorkLibrary,
)


from apps.core.form_widgets import DateISO

class BTPProjectForm(forms.ModelForm):
    """Création et modification d'un chantier.

    Deux ajouts par rapport à la version précédente.

    1. **Un modèle d'étapes** à la création. Le chantier naissait nu : ni
       étapes, ni points à vérifier. Choisir ici un modèle fait créer
       l'enchaînement « analyse sur place → commande du matériel → … » avec
       ses questions, au moment où l'on ouvre le chantier — c'est-à-dire au
       seul moment où personne n'a encore oublié d'y penser.

    2. **Les listes déroulantes sont bornées dans __init__**, donc à la
       VALIDATION. Elles ne l'étaient que dans la branche GET des vues :

           form = BTPProjectForm()
           form.fields['customer'].queryset = Customer.objects.filter(...)

       Au POST le formulaire était reconstruit sans ce filtre, et un
       identifiant de client recopié d'une autre entreprise passait la
       validation — le chantier était alors enregistré sous l'entreprise
       courante au nom du client d'une autre société. Même piège que sur le
       pointage, même correction.
    """

    template = forms.ModelChoiceField(
        queryset=None, required=False, label='Modèle d’étapes',
        empty_label='— Aucun modèle —',
        widget=forms.Select(attrs={'class': 'form-select'}),
        help_text='Crée les étapes du chantier et leurs points à vérifier. '
                  'Modifiable ensuite chantier par chantier.')

    class Meta:
        model = BTPProject
        fields = [
            'code', 'name', 'metier', 'customer', 'status', 'description',
            'address', 'city', 'zip_code', 'project_manager', 'site_foreman',
            'start_date', 'end_date', 'actual_start_date', 'actual_end_date',
            'estimated_budget', 'retention_rate', 'market_type', 'market_number',
            'region_fiscale', 'usage_immeuble', 'type_intervention',
            'en_aru', 'attestation_aru', 'destination_verba_242',
            'justificatifs_verba_242', 'contrat_empreitada',
            'notes',
        ]
        widgets = {
            'code': forms.TextInput(attrs={'class': 'form-control'}),
            'name': forms.TextInput(attrs={'class': 'form-control'}),
            'metier': forms.Select(attrs={'class': 'form-select'}),
            'customer': forms.Select(attrs={'class': 'form-select'}),
            'status': forms.Select(attrs={'class': 'form-select'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
            'address': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
            'city': forms.TextInput(attrs={'class': 'form-control'}),
            'zip_code': forms.TextInput(attrs={'class': 'form-control'}),
            'project_manager': forms.Select(attrs={'class': 'form-select'}),
            'site_foreman': forms.TextInput(attrs={'class': 'form-control'}),
            'start_date': DateISO(attrs={'class': 'form-control', 'type': 'date'}),
            'end_date': DateISO(attrs={'class': 'form-control', 'type': 'date'}),
            'actual_start_date': DateISO(attrs={'class': 'form-control', 'type': 'date'}),
            'actual_end_date': DateISO(attrs={'class': 'form-control', 'type': 'date'}),
            'estimated_budget': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}),
            'retention_rate': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}),
            'market_type': forms.TextInput(attrs={'class': 'form-control'}),
            'market_number': forms.TextInput(attrs={'class': 'form-control'}),
            'region_fiscale': forms.Select(attrs={'class': 'form-select'}),
            'usage_immeuble': forms.Select(attrs={'class': 'form-select'}),
            'type_intervention': forms.Select(attrs={'class': 'form-select'}),
            'destination_verba_242': forms.Select(
                attrs={'class': 'form-select'}),
            'en_aru': forms.CheckboxInput(
                attrs={'class': 'form-check-input'}),
            'contrat_empreitada': forms.CheckboxInput(
                attrs={'class': 'form-check-input'}),
            'attestation_aru': forms.ClearableFileInput(
                attrs={'class': 'form-control'}),
            'justificatifs_verba_242': forms.ClearableFileInput(
                attrs={'class': 'form-control'}),
            'notes': forms.Textarea(attrs={'class': 'form-control', 'rows': 4}),
        }

    def __init__(self, *args, company=None, **kwargs):
        from django.contrib.auth.models import User

        from apps.crm.models import Customer

        from .models import ProjectTemplate

        super().__init__(*args, **kwargs)
        self.company = company

        if company is not None:
            self.fields['customer'].queryset = Customer.objects.filter(
                company=company, is_active=True).order_by('name')
            self.fields['project_manager'].queryset = User.objects.filter(
                employee_profile__company=company,
                employee_profile__is_active=True,
            ).order_by('last_name', 'first_name', 'username')
            modeles = ProjectTemplate.objects.filter(
                company=company, is_active=True)
        else:
            # `none()` et non « tout » : sans entreprise connue, le choix
            # sûr est de ne rien proposer. Ouvrir la liste entière
            # exposerait les clients de toutes les sociétés.
            self.fields['customer'].queryset = Customer.objects.none()
            self.fields['project_manager'].queryset = User.objects.none()
            modeles = ProjectTemplate.objects.none()

        self.fields['project_manager'].required = False
        self.fields['template'].queryset = modeles

        # Le modèle ne se choisit QU'À la création. Le réappliquer sur un
        # chantier en cours doublerait ses étapes ou effacerait les réponses
        # déjà saisies ; cela se fait depuis la page des étapes, qui
        # demande confirmation.
        if self.instance.pk:
            del self.fields['template']
        elif not self.is_bound:
            defaut = modeles.filter(is_default=True).first()
            if defaut:
                self.initial['template'] = defaut.pk


class BTPQuoteForm(forms.ModelForm):
    """Le devis BTP, et ce qu'il reprend du chantier a sa creation.

    LES TROIS CASES NE SONT PAS DES CHAMPS DU MODELE, et c'est voulu :
    elles disent ce qu'il faut FAIRE une fois le devis cree, pas ce que le
    devis EST. Les enregistrer donnerait a chaque devis trois colonnes qui
    ne veulent plus rien dire le lendemain de sa creation -- et qui
    laisseraient croire qu'on peut les recocher pour tout reprendre une
    seconde fois, en doublant les lignes.

    Elles sont cochees par defaut : quelqu'un qui cree un devis DEPUIS un
    chantier veut ce que le chantier contient. L'ecran de modification ne
    les affiche pas (voir templates/btp/quote_form.html).
    """

    reprendre_fournitures = forms.BooleanField(
        label='Reprendre les fournitures et le matériel',
        required=False, initial=True,
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        help_text="Au prix de vente du catalogue quand l'article en a un.")
    reprendre_main_doeuvre = forms.BooleanField(
        label="Reprendre la main-d'œuvre",
        required=False, initial=True,
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        help_text='Heures et taux horaire saisis sur le chantier, à leur '
                  'prix de revient.')
    reprendre_etapes = forms.BooleanField(
        label='Reprendre les étapes du planning',
        required=False, initial=True,
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        help_text='Une ligne par étape, sans montant : une étape ne porte '
                  'aucun prix.')
    appliquer_les_coefficients = forms.BooleanField(
        label='Appliquer les coefficients de marge',
        required=False, initial=True,
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        help_text='Les prix de vente sont calculés depuis le déboursé de '
                  'chaque ligne, avec les coefficients de l’écran '
                  '« Marges et tarifs ». Aucune ligne de marge n’apparaît '
                  'sur le devis : elle est diluée dans les prix.')
    """COCHEE PAR DEFAUT, ET SANS EFFET TANT QU'AUCUN COEFFICIENT N'EXISTE.

    Une entreprise qui n'a rien saisi n'a pas de ligne de
    `CoefficientDeVente` : `appliquer_les_coefficients` ne trouve rien a
    appliquer, n'ecrit rien, et le devis sort exactement comme avant. La
    case ne peut donc pas majorer un devis a l'insu de quelqu'un qui n'a
    jamais ouvert l'ecran des marges.

    Elle vit avec les trois cases de reprise et pour la meme raison : elle
    dit ce qu'il faut FAIRE une fois le devis cree, pas ce que le devis
    EST. L'ecran de modification ne l'affiche pas -- reappliquer se fait
    depuis la fiche du devis, ou le resultat est visible.
    """

    class Meta:
        model = BTPQuote
        fields = ['project', 'customer', 'status', 'issue_date', 'validity_date', 'subject', 'notes']
        widgets = {
            'project': forms.Select(attrs={'class': 'form-select'}),
            'customer': forms.Select(attrs={'class': 'form-select'}),
            'status': forms.Select(attrs={'class': 'form-select'}),
            'issue_date': DateISO(attrs={'class': 'form-control', 'type': 'date'}),
            'validity_date': DateISO(attrs={'class': 'form-control', 'type': 'date'}),
            'subject': forms.TextInput(attrs={'class': 'form-control'}),
            'notes': forms.Textarea(attrs={'class': 'form-control', 'rows': 4}),
        }


class SituationForm(forms.ModelForm):
    class Meta:
        model = SituationOfWorks
        fields = ['project', 'number', 'status', 'period_start', 'period_end', 'cumulative_amount', 'previous_amount', 'notes']
        widgets = {
            'project': forms.Select(attrs={'class': 'form-select'}),
            'number': forms.NumberInput(attrs={'class': 'form-control'}),
            'status': forms.Select(attrs={'class': 'form-select'}),
            'period_start': DateISO(attrs={'class': 'form-control', 'type': 'date'}),
            'period_end': DateISO(attrs={'class': 'form-control', 'type': 'date'}),
            'cumulative_amount': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}),
            'previous_amount': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}),
            'notes': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
        }


class BTPTimesheetForm(forms.ModelForm):
    """Pointage d'heures.

    Les listes deroulantes sont bornees dans __init__, donc a la
    VALIDATION. Elles ne l'etaient que dans la branche GET de la vue :

        form = BTPTimesheetForm()
        form.fields['project'].queryset = BTPProject.objects.filter(...)

    Au POST le formulaire etait reconstruit sans ce filtre, et un
    identifiant de chantier recopie depuis une autre entreprise passait la
    validation. Le pointage etait alors enregistre sous l'entreprise
    courante en designant le chantier d'une autre -- c'est-a-dire en
    ajoutant des heures au cout d'un chantier qui ne nous appartient pas.
    Le champ « employee » n'etait, lui, borne nulle part.
    """

    class Meta:
        model = BTPTimesheet
        fields = ['project', 'employee', 'work_date', 'hours', 'overtime_hours', 'task_description', 'notes']
        widgets = {
            'project': forms.Select(attrs={'class': 'form-select'}),
            'employee': forms.Select(attrs={'class': 'form-select'}),
            'work_date': DateISO(attrs={'class': 'form-control', 'type': 'date'}),
            'hours': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.25'}),
            'overtime_hours': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.25'}),
            'task_description': forms.TextInput(attrs={'class': 'form-control'}),
            'notes': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
        }

    def __init__(self, *args, company=None, **kwargs):
        super().__init__(*args, **kwargs)
        # Le chantier est facultatif : une heure d'atelier, de trajet ou de
        # reunion n'appartient a aucun chantier, et l'imputer au hasard
        # faussait le cout de celui qui la recevait.
        self.fields['project'].required = False
        self.fields['project'].empty_label = '— Sans chantier —'

        if company is not None:
            self.fields['project'].queryset = BTPProject.objects.filter(
                company=company)
            # Les salaries de l'entreprise, c'est-a-dire les comptes
            # rattaches a une fiche salarie de cette entreprise.
            from django.contrib.auth.models import User
            self.fields['employee'].queryset = User.objects.filter(
                employee_profile__company=company,
                employee_profile__is_active=True,
            ).order_by('last_name', 'first_name', 'username')


# ─── Matériaux et fournitures ────────────────────────────────────────────────
#
# Trois formulaires, une règle commune : **toute liste déroulante est bornée
# à l'entreprise dans __init__**, donc à la VALIDATION et pas seulement à
# l'affichage. Restreindre le seul affichage laisse accepter un identifiant
# forgé, et un chantier d'une autre société se retrouverait rattaché.


def _rendre_deductibles(form, noms):
    """Lève l'obligation sur les champs que clean() remplit lui-même.

    Sans cela la déduction est INATTEIGNABLE : un champ obligatoire laissé
    vide échoue à la validation du champ, et clean() n'est jamais atteint —
    le formulaire refuse de valider en réclamant précisément ce que le
    catalogue savait déjà. Erreur commise ici, attrapée par les tests.
    """
    for nom in noms:
        if nom in form.fields:
            form.fields[nom].required = False


def _completer_les_defauts(donnees):
    """Remet les valeurs par défaut du modèle là où rien n'a été déduit.

    Un champ non obligatoire laissé vide vaut None dans cleaned_data, or la
    colonne n'accepte pas NULL : sans ce passage, enregistrer lèverait une
    IntegrityError au lieu d'afficher une erreur de saisie.
    """
    if donnees.get('unit') in (None, ''):
        donnees['unit'] = 'u'
    if donnees.get('unit_price') is None:
        donnees['unit_price'] = Decimal('0')
    # `cost_price` n'existe que sur la ligne de devis. Le test
    # d'appartenance -- et non un simple `.get(...) is None` -- evite
    # d'ajouter la clef aux formulaires qui ne portent pas ce champ :
    # `quantity` juste en dessous est garde de la meme facon, et pour la
    # meme raison. Sans ce passage, une ligne enregistree sans debourse
    # leverait une IntegrityError : la colonne porte un defaut, mais
    # n'accepte pas NULL.
    if 'cost_price' in donnees and donnees.get('cost_price') is None:
        donnees['cost_price'] = Decimal('0')
    if donnees.get('vat_rate') is None:
        donnees['vat_rate'] = Decimal('20')
    if 'quantity' in donnees and donnees.get('quantity') is None:
        donnees['quantity'] = Decimal('0')
    return donnees


def _recopier_depuis_article(article, donnees):
    """Complète les champs laissés vides avec ceux de l'article du catalogue.

    Recopie et ne référence pas : le prix d'un achat passé ne doit pas
    bouger parce que le catalogue a changé six mois plus tard. Ce qui est
    déjà saisi n'est jamais écrasé — l'utilisateur a pu corriger le prix
    exprès, c'est même le cas courant (remise de négoce, promotion).
    """
    if donnees.get('description') in (None, ''):
        donnees['description'] = article.name
    if donnees.get('reference') in (None, ''):
        donnees['reference'] = article.reference
    if donnees.get('unit') in (None, ''):
        donnees['unit'] = article.unit
    return donnees


class MaterialForm(forms.ModelForm):
    class Meta:
        model = Material
        fields = ['kind', 'reference', 'name', 'category', 'unit',
                  'purchase_price', 'sale_price', 'vat_rate',
                  'nature_fiscale', 'integre_au_batiment', 'exclu_verba_227',
                  'supplier', 'supplier_reference', 'description',
                  'prix_indicatif', 'is_active']
        widgets = {
            'kind': forms.Select(attrs={'class': 'form-select'}),
            'reference': forms.TextInput(attrs={'class': 'form-control',
                                                'placeholder': 'CIM-35'}),
            'name': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Ciment CEM II 35 kg'}),
            'category': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Gros œuvre, Électricité, Plomberie…'}),
            'unit': forms.TextInput(attrs={'class': 'form-control',
                                           'placeholder': 'u, sac, ml, m²'}),
            'purchase_price': forms.NumberInput(attrs={'class': 'form-control',
                                                       'step': '0.0001'}),
            'sale_price': forms.NumberInput(attrs={'class': 'form-control',
                                                   'step': '0.0001'}),
            'vat_rate': forms.NumberInput(attrs={'class': 'form-control',
                                                 'step': '0.01'}),
            'nature_fiscale': forms.Select(attrs={'class': 'form-select'}),
            'integre_au_batiment': forms.CheckboxInput(
                attrs={'class': 'form-check-input'}),
            'exclu_verba_227': forms.CheckboxInput(
                attrs={'class': 'form-check-input'}),
            'supplier': forms.Select(attrs={'class': 'form-select'}),
            'supplier_reference': forms.TextInput(attrs={'class': 'form-control'}),
            'description': forms.Textarea(attrs={'class': 'form-control',
                                                 'rows': 2}),
            'prix_indicatif': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }

    def __init__(self, *args, company=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.company = company
        from apps.purchases.models import Supplier
        self.fields['supplier'].queryset = Supplier.objects.filter(
            company=company, is_active=True).order_by('name')
        self.fields['supplier'].required = False

    def clean_reference(self):
        """Refuse une référence déjà prise dans cette entreprise.

        C'est fait ici et pas en contrainte de base : la référence peut
        rester vide, et une contrainte unique conditionnelle est ignorée par
        MySQL/MariaDB, qui ne connaissent pas les index partiels. Une
        référence en double rendrait le choix ambigu au moment de piocher
        dans le catalogue.
        """
        reference = (self.cleaned_data.get('reference') or '').strip()
        if not reference:
            return reference
        doublons = Material.objects.filter(company=self.company,
                                           reference__iexact=reference)
        if self.instance.pk:
            doublons = doublons.exclude(pk=self.instance.pk)
        if doublons.exists():
            raise forms.ValidationError(
                'Cette référence est déjà utilisée par « %s ».'
                % doublons.first().name)
        return reference


def donnees_de_l_article(article):
    """Ce qu'un article laisse voir dans l'écran de saisie — et rien de plus.

    UNE SEULE DÉFINITION POUR DEUX CHEMINS. Ces valeurs partent soit en
    attributs « data- » sur une option déjà rendue, soit en JSON vers la
    barre de recherche. Les écrire deux fois, ce serait accepter qu'un
    jour l'un des deux laisse passer ce que l'autre retient.

    CE QUI N'EST PAS EXPOSÉ

    Le prix de VENTE et la marge n'y figurent pas. Seul le prix d'ACHAT
    part dans la page, parce que c'est lui que le chantier coûte et que la
    saisie demande. Exposer la marge dans le HTML d'un écran accessible à
    tout salarié serait un choix, pas un oubli — et ce n'est pas celui
    qu'on fait.
    """
    return {
        'id': article.pk,
        'libelle': str(article),
        'designation': article.name or '',
        'reference': article.reference or '',
        'unite': article.unit or 'u',
        'prix': str(article.purchase_price or 0),
        'tva': str(article.vat_rate or 0),
        'fournisseur': str(article.supplier_id or ''),
    }


class SelectArticleCatalogue(forms.Select):
    """Une liste d'articles qui PORTE les valeurs des articles qu'elle rend.

    POURQUOI LES DONNÉES VOYAGENT AVEC L'OPTION

    Choisir un article remplit la désignation, l'unité, le prix d'achat et
    la TVA. Ces valeurs sont posées en attributs « data- » sur l'option :
    le formulaire se remplit alors sans aller-retour.

    CE QU'ELLE NE REND PAS

    Elle ne reçoit que les articles que la page doit porter à son
    ouverture — c'est-à-dire celui déjà choisi, et lui seul. Rendre le
    catalogue entier coûtait 2,4 s de serveur et 1,9 Mo de HTML à 8 000
    articles, mesurés ; les suivants arrivent par la recherche, au fur et
    à mesure. La VALIDATION, elle, reste adossée au catalogue complet :
    voir `ProjectSupplyForm.__init__`.
    """

    def __init__(self, *args, articles=None, **kwargs):
        super().__init__(*args, **kwargs)
        # On garde la SOURCE et non une carte deja construite : batie dans
        # __init__, elle forcait une requete a chaque instanciation du
        # formulaire, y compris quand aucune option n'est rendue (une
        # simple validation de POST, par exemple).
        self._source = articles
        self._carte_articles = None

    def _carte(self):
        if self._carte_articles is None:
            self._carte_articles = {
                str(article.pk): article for article in (self._source or [])
            }
        return self._carte_articles

    def create_option(self, name, value, label, selected, index,
                      subindex=None, attrs=None):
        option = super().create_option(
            name, value, label, selected, index, subindex=subindex, attrs=attrs)

        article = self._carte().get(str(value))
        if article is not None:
            valeurs = donnees_de_l_article(article)
            option['attrs'].update({
                'data-designation': valeurs['designation'],
                'data-reference': valeurs['reference'],
                'data-unite': valeurs['unite'],
                'data-prix': valeurs['prix'],
                'data-tva': valeurs['tva'],
                'data-fournisseur': valeurs['fournisseur'],
            })
        return option


class ProjectSupplyForm(forms.ModelForm):
    """Un achat réel rattaché à un chantier."""

    class Meta:
        model = ProjectSupply
        fields = ['material', 'description', 'reference', 'quantity', 'unit',
                  'unit_price', 'vat_rate', 'is_extra', 'supplier',
                  'purchase_date', 'invoice_reference', 'notes']
        widgets = {
            'material': forms.Select(attrs={'class': 'form-select'}),
            'description': forms.TextInput(attrs={'class': 'form-control'}),
            'reference': forms.TextInput(attrs={'class': 'form-control'}),
            'quantity': forms.NumberInput(attrs={'class': 'form-control',
                                                 'step': '0.001'}),
            'unit': forms.TextInput(attrs={'class': 'form-control'}),
            'unit_price': forms.NumberInput(attrs={'class': 'form-control',
                                                   'step': '0.0001'}),
            'vat_rate': forms.NumberInput(attrs={'class': 'form-control',
                                                 'step': '0.01'}),
            # Une case a cocher, et surtout PAS un champ obligatoire :
            # Django rend d'office `required=False` sur un BooleanField de
            # modele, parce qu'un navigateur n'envoie rien pour une case
            # decochee. Une case qui bloquerait l'enregistrement tant
            # qu'on ne la coche pas serait le defaut classique ici.
            'is_extra': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'supplier': forms.Select(attrs={'class': 'form-select'}),
            'purchase_date': DateISO(attrs={'class': 'form-control',
                                                    'type': 'date'}),
            'invoice_reference': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'N° de facture ou de bon de livraison'}),
            'notes': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
        }

    def __init__(self, *args, company=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.company = company
        from apps.purchases.models import Supplier
        articles = (Material.objects
                    .filter(company=company, is_active=True)
                    .select_related('supplier'))
        # CE QUI EST ACCEPTE N'EST PLUS CE QUI EST RENDU.
        #
        # Cette queryset reste ENTIERE : c'est elle qui valide l'article
        # recu et le borne a la societe. Un identifiant forge atteint
        # toujours le meme mur. Seules les options ECRITES dans la page
        # sont reduites -- parce que les ecrire toutes coutait, mesure :
        #
        #     10 articles ->   26 ms et  37 Ko ... 8 000 ->  2,4 s et 1,9 Mo
        #
        # a nombre de requetes SQL constant. Ce n'etait donc pas un N+1 :
        # c'etait le poids de la page elle-meme. Les articles arrivent
        # desormais par `material_search`, au fur et a mesure de la
        # frappe.
        self.fields['material'].queryset = articles
        choisi = self._article_deja_choisi(articles)
        self.fields['material'].widget = SelectArticleCatalogue(
            attrs={'class': 'form-select', 'id': 'id_material',
                   'data-recherche-url': reverse('btp:material_search')},
            articles=[choisi] if choisi is not None else [],
        )
        # SANS CETTE LIGNE LA LISTE SORT VIDE. Les choix d'un
        # ModelChoiceField sont poses sur le widget au moment ou la
        # queryset lui est affectee ; remplacer le widget ensuite les
        # laisse derriere. Le champ paraissait alors n'avoir aucun article.
        #
        # On ne lui repasse plus `self.fields['material'].choices`, qui
        # parcourait tout le catalogue : seulement l'entree vide et
        # l'article deja choisi.
        choix = [('', self.fields['material'].empty_label or '---------')]
        if choisi is not None:
            choix.append((choisi.pk, str(choisi)))
        self.fields['material'].widget.choices = choix
        self.fields['material'].required = False
        self.fields['material'].label = 'Article du catalogue'
        self.fields['material'].help_text = (
            'Tapez dans la recherche ci-dessus pour retrouver un article. '
            'Laissez vide pour un achat ponctuel hors catalogue.')
        self.fields['supplier'].queryset = Supplier.objects.filter(
            company=company, is_active=True).order_by('name')
        self.fields['supplier'].required = False
        # La désignation, l'unité, le prix et la TVA se déduisent de
        # l'article choisi : les exiger obligerait à retaper ce que le
        # catalogue sait déjà — et rendrait la déduction inatteignable.
        #
        # `quantity` reste obligatoire, et c'est délibéré : c'est le seul
        # nombre qu'aucun catalogue ne peut deviner. En supposer 1 fausserait
        # un coût de chantier en silence.
        _rendre_deductibles(self, ('description', 'unit', 'unit_price',
                                   'vat_rate'))

    def _article_deja_choisi(self, articles):
        """L'article que la page doit porter en option des son ouverture.

        Sans lui, rouvrir un achat ou corriger un POST refuse afficherait
        « aucun article » alors qu'un article est bien rattache -- et
        l'enregistrement suivant l'effacerait en silence. C'est le seul
        article que le serveur rend : les autres viennent de la recherche.
        """
        valeur = None
        if self.is_bound:
            valeur = self.data.get(self.add_prefix('material'))
        if not valeur:
            valeur = self.initial.get('material')
        if not valeur:
            valeur = getattr(self.instance, 'material_id', None)
        if not valeur:
            return None
        try:
            return articles.get(pk=valeur)
        except (Material.DoesNotExist, ValueError, TypeError):
            return None

    def clean(self):
        donnees = super().clean()
        article = donnees.get('material')

        if article:
            _recopier_depuis_article(article, donnees)
            # Prix d'ACHAT ici : c'est ce que le chantier coûte, pas ce
            # qu'on le facture.
            if not donnees.get('unit_price'):
                donnees['unit_price'] = article.purchase_price
            # LA TVA DE L'ARTICLE, ET NON LES 20 % DU MODELE.
            #
            # Elle manquait : `_completer_les_defauts` tamponnait alors
            # 20 % sur un article a 23, en silence. Le remplissage dans la
            # page masquait le defaut tant qu'on passait par la liste --
            # mais un achat saisi sans JavaScript, ou dont on vide la case
            # TVA, partait faux. Au Portugal, ou le taux normal EST 23 %,
            # chaque fourniture du catalogue etait concernee.
            #
            # `is None` et non `not` : 0 % est un taux, pas une absence
            # (exoneration). L'ecraser serait le meme defaut en sens
            # inverse.
            if donnees.get('vat_rate') is None:
                donnees['vat_rate'] = article.vat_rate
            if not donnees.get('supplier'):
                donnees['supplier'] = article.supplier
        elif not (donnees.get('description') or '').strip():
            self.add_error(
                'description',
                'Indiquez une désignation, ou choisissez un article du '
                'catalogue.')

        return _completer_les_defauts(donnees)


class ProjectLabourForm(forms.ModelForm):
    """Des heures et un taux, saisis à la main.

    Deux champs obligatoires, et c'est tout ce qu'on peut exiger
    honnêtement : les heures et le taux. Sans l'un des deux il n'y a pas de
    coût, et en supposer un fausserait le chantier en silence -- même
    raisonnement que pour la quantité d'une fourniture.
    """

    class Meta:
        model = ProjectLabour
        fields = ['description', 'work_date', 'hours', 'hourly_rate',
                  'vat_rate', 'is_extra', 'notes']
        widgets = {
            'description': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': "Maçon — reprise d'enduit"}),
            'work_date': DateISO(attrs={'class': 'form-control',
                                        'type': 'date'}),
            'hours': forms.NumberInput(attrs={'class': 'form-control',
                                              'step': '0.25', 'min': '0'}),
            'hourly_rate': forms.NumberInput(attrs={'class': 'form-control',
                                                    'step': '0.01',
                                                    'min': '0'}),
            'vat_rate': forms.NumberInput(attrs={'class': 'form-control',
                                                 'step': '0.01', 'min': '0',
                                                 'max': '100'}),
            'is_extra': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'notes': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
        }

    def clean_vat_rate(self):
        """Un taux, pas un montant.

        LE PIÈGE DE CE CHAMP : il est juste à côté du taux horaire, et
        « 28 » y a l'air d'un chiffre plausible. Rien dans le calcul ne
        s'en plaindrait — le chantier afficherait simplement 28 % de TVA
        sur de la main-d'œuvre, et personne ne le verrait avant le bilan.
        On borne donc à 100 : au-delà, c'est un montant qu'on a saisi, pas
        un pourcentage.

        Vide vaut zéro, et non « non renseigné » : le cas le plus fréquent
        de cette table est une heure de salarié, sans TVA. Refuser le vide
        obligerait à taper 0 à chaque ligne.
        """
        taux = self.cleaned_data.get('vat_rate')
        if taux is None:
            return Decimal('0')
        if taux < 0:
            raise forms.ValidationError('Le taux de TVA ne peut pas être négatif.')
        if taux > 100:
            raise forms.ValidationError(
                'Un taux de TVA se saisit en pourcentage (0, 20, 23…), '
                'pas en euros.')
        return taux

    def clean_hours(self):
        """Zéro heure n'est pas une saisie, et un négatif encore moins.

        Une ligne à zéro ne coûte rien et n'apprend rien ; un négatif
        FERAIT BAISSER le coût du chantier, ce qui est le plus silencieux
        des faux totaux.
        """
        heures = self.cleaned_data.get('hours')
        if heures is not None and heures <= 0:
            raise forms.ValidationError(
                "Indiquez un nombre d'heures supérieur à zéro.")
        return heures

    def clean_hourly_rate(self):
        """Un taux négatif ferait baisser le coût du chantier.

        Zéro reste permis : du bénévolat, un geste commercial ou des heures
        déjà payées ailleurs se saisissent à zéro, et la ligne garde sa
        valeur de trace.
        """
        taux = self.cleaned_data.get('hourly_rate')
        if taux is not None and taux < 0:
            raise forms.ValidationError(
                'Le taux horaire ne peut pas être négatif.')
        return taux


class BTPQuoteLineForm(forms.ModelForm):
    """Une ligne de devis BTP : ouvrage, article du catalogue ou saisie libre."""

    class Meta:
        model = BTPQuoteLine
        fields = ['is_section', 'material', 'work_item', 'phase',
                  'description', 'nature_detail', 'unit', 'quantity',
                  'unit_price', 'cost_price', 'vat_rate']
        widgets = {
            'is_section': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'material': forms.Select(attrs={'class': 'form-select'}),
            'work_item': forms.Select(attrs={'class': 'form-select'}),
            'phase': forms.Select(attrs={'class': 'form-select'}),
            'description': forms.TextInput(attrs={'class': 'form-control'}),
            'nature_detail': forms.Select(attrs={'class': 'form-select'}),
            'unit': forms.TextInput(attrs={'class': 'form-control'}),
            'quantity': forms.NumberInput(attrs={'class': 'form-control',
                                                 'step': '0.001'}),
            'unit_price': forms.NumberInput(attrs={'class': 'form-control',
                                                   'step': '0.0001'}),
            'cost_price': forms.NumberInput(attrs={'class': 'form-control',
                                                   'step': '0.0001',
                                                   'min': '0'}),
            'vat_rate': forms.NumberInput(attrs={'class': 'form-control',
                                                 'step': '0.01'}),
        }

    def __init__(self, *args, quote=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.quote = quote
        company = quote.company if quote else None

        self.fields['material'].queryset = Material.objects.filter(
            company=company, is_active=True)
        self.fields['work_item'].queryset = WorkLibrary.objects.filter(
            company=company, is_active=True)
        # Les phases du chantier de CE devis, pas de tous les chantiers.
        if quote and quote.project_id:
            self.fields['phase'].queryset = BTPPhase.objects.filter(
                project=quote.project)
        else:
            self.fields['phase'].queryset = BTPPhase.objects.none()

        # Tout ce qui se déduit d'un article, d'un ouvrage, ou n'a pas de
        # sens sur une ligne de section.
        _rendre_deductibles(self, ('material', 'work_item', 'phase',
                                   'description', 'unit', 'unit_price',
                                   'cost_price', 'vat_rate', 'quantity'))
        self.fields['material'].label = 'Article du catalogue'
        self.fields['work_item'].label = 'Ouvrage'

    def clean(self):
        donnees = super().clean()
        article = donnees.get('material')
        ouvrage = donnees.get('work_item')

        if article and ouvrage:
            # Les deux rempliraient la même ligne avec deux prix différents.
            # Choisir en silence tromperait sur le montant du devis.
            self.add_error(
                'work_item',
                'Choisissez un ouvrage OU un article du catalogue, pas les '
                'deux.')
            return donnees

        if donnees.get('is_section'):
            # Une section n'est qu'un intitulé : ni quantité, ni prix.
            if not (donnees.get('description') or '').strip():
                self.add_error('description',
                               'Donnez un intitulé à la section.')
            donnees['quantity'] = Decimal('0')
            donnees['unit_price'] = Decimal('0')
            return _completer_les_defauts(donnees)

        if article:
            _recopier_depuis_article(article, donnees)
            # Prix de VENTE ici : un devis se chiffre à ce qu'on facture.
            # Reprendre le prix d'achat exposerait le coût au client et
            # supprimerait la marge.
            if not donnees.get('unit_price'):
                donnees['unit_price'] = article.sale_price
            # LE DEBOURSE, LUI, EST BIEN LE PRIX D'ACHAT. Les deux
            # coexistent sur la meme ligne sans se contredire : l'un part
            # chez le client, l'autre reste a l'ERP et sert a mesurer la
            # marge -- et a la recalculer quand on applique un
            # coefficient. Sans lui, une ligne piochee au catalogue
            # echapperait aux coefficients alors que son cout est connu.
            if not donnees.get('cost_price'):
                donnees['cost_price'] = article.purchase_price
            if not donnees.get('vat_rate'):
                donnees['vat_rate'] = article.vat_rate
        elif ouvrage:
            if donnees.get('description') in (None, ''):
                donnees['description'] = ouvrage.name
            if donnees.get('unit') in (None, ''):
                donnees['unit'] = ouvrage.unit
            if not donnees.get('unit_price'):
                donnees['unit_price'] = ouvrage.unit_price
            # PAS DE DEBOURSE DEDUIT D'UN OUVRAGE, et c'est delibere.
            # `WorkLibrary.unit_price` est un prix de VENTE -- « Prix
            # unitaire HT » d'une prestation complete, main-d'oeuvre
            # comprise. Le recopier en debourse afficherait une marge de
            # 0 % sur un ouvrage qui en degage, puis la ramenerait
            # vraiment a zero des qu'on appliquerait un coefficient. Un
            # ouvrage reste donc sans debourse tant que personne n'en
            # saisit un, et l'ecran le compte pour le dire.
        elif not (donnees.get('description') or '').strip():
            self.add_error(
                'description',
                'Indiquez une désignation, ou choisissez un ouvrage ou un '
                'article du catalogue.')

        return _completer_les_defauts(donnees)


# ─── Les marges et les tarifs de l'entreprise ────────────────────────────────

class ChargeReguliereForm(forms.ModelForm):
    """Une sortie d'argent régulière : assurance, loyer, véhicule, logiciel.

    Le montant saisi est celui de L'ÉCHÉANCE, et la périodicité dit
    laquelle. Demander un montant annuel obligerait l'exploitant à
    multiplier lui-même — et à refaire le calcul à chaque révision de
    prix, sur chaque ligne.
    """

    class Meta:
        model = ChargeReguliere
        fields = ['label', 'category', 'amount', 'periodicity', 'is_active',
                  'notes']
        widgets = {
            'label': forms.TextInput(attrs={'class': 'form-control'}),
            'category': forms.Select(attrs={'class': 'form-select'}),
            'amount': forms.NumberInput(attrs={'class': 'form-control',
                                               'step': '0.01', 'min': '0'}),
            'periodicity': forms.Select(attrs={'class': 'form-select'}),
            'is_active': forms.CheckboxInput(
                attrs={'class': 'form-check-input'}),
            'notes': forms.Textarea(attrs={'class': 'form-control',
                                           'rows': 2}),
        }

    def clean_amount(self):
        """Un montant négatif n'est pas une charge, c'est une recette.

        Le laisser passer ferait BAISSER les frais généraux, donc le
        coefficient, donc les prix : une faute de frappe au signe se
        paierait sur tous les devis suivants, sans rien afficher
        d'anormal.
        """
        montant = self.cleaned_data.get('amount')
        if montant is not None and montant < 0:
            raise forms.ValidationError(
                'Un montant négatif ferait baisser vos frais généraux. '
                'Saisissez la dépense, pas son signe comptable.')
        return montant


class CoefficientDeVenteForm(forms.ModelForm):
    """Les deux coefficients d'un type de travaux.

    LE PREMIER LIBELLÉ DE LA LISTE EST POSÉ ICI, et c'est la raison pour
    laquelle `CoefficientDeVente.metier` ne déclare pas de `choices` :
    `BTPProject.METIER_CHOICES` commence par `('', 'Non précisé')`, et ce
    libellé-là serait faux sur cet écran. La ligne sans métier n'est pas
    un oubli, c'est la règle qui s'applique à tous les travaux qui n'ont
    pas la leur.
    """

    LIBELLE_PAR_DEFAUT = 'Tous les travaux (règle par défaut)'

    class Meta:
        model = CoefficientDeVente
        fields = ['metier', 'coefficient_main_doeuvre',
                  'coefficient_materiaux', 'marge_visee', 'notes']
        widgets = {
            'coefficient_main_doeuvre': forms.NumberInput(
                attrs={'class': 'form-control', 'step': '0.001',
                       'min': '0'}),
            'coefficient_materiaux': forms.NumberInput(
                attrs={'class': 'form-control', 'step': '0.001',
                       'min': '0'}),
            'marge_visee': forms.NumberInput(
                attrs={'class': 'form-control', 'step': '0.01',
                       'min': '0', 'max': '99.99'}),
            'notes': forms.Textarea(attrs={'class': 'form-control',
                                           'rows': 2}),
        }

    def __init__(self, *args, company=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.company = company
        self.fields['metier'] = forms.ChoiceField(
            label='Type de travaux',
            required=False,
            choices=[('', self.LIBELLE_PAR_DEFAUT)] + [
                couple for couple in BTPProject.METIER_CHOICES if couple[0]],
            widget=forms.Select(attrs={'class': 'form-select'}),
            help_text='La règle par défaut chiffre tout chantier dont le '
                      'métier n’a pas sa propre ligne, et tout devis sans '
                      'chantier.')

    def clean_metier(self):
        """Un seul coefficient par métier et par entreprise.

        La contrainte existe aussi en base (`btp_un_coefficient_par_metier`)
        — ici c'est pour que l'écran dise lequel existe déjà au lieu de
        renvoyer une erreur d'intégrité. Les deux sont nécessaires : le
        formulaire n'est pas le seul chemin d'écriture, et une erreur
        d'intégrité n'est pas un message.
        """
        metier = (self.cleaned_data.get('metier') or '').strip()
        if self.company is None:
            return metier
        deja = CoefficientDeVente.objects.filter(company=self.company,
                                                 metier=metier)
        if self.instance.pk:
            deja = deja.exclude(pk=self.instance.pk)
        if deja.exists():
            nom = (self.LIBELLE_PAR_DEFAUT if not metier
                   else dict(BTPProject.METIER_CHOICES).get(metier, metier))
            raise forms.ValidationError(
                f'« {nom} » a déjà ses coefficients. Modifiez la ligne '
                f'existante plutôt que d’en créer une seconde : deux '
                f'règles pour le même métier donneraient deux prix '
                f'différents au même devis.')
        return metier

    def clean_marge_visee(self):
        """Une marge de 100 % du prix de vente supposerait un déboursé nul.

        Au-delà, le coefficient suggéré deviendrait négatif — un prix de
        vente négatif. Le champ est borné à l'écran (`max`), et ici pour
        de bon : l'attribut HTML ne vaut que dans un navigateur.
        """
        marge = self.cleaned_data.get('marge_visee')
        if marge is None:
            return marge
        if marge < 0:
            raise forms.ValidationError(
                'Une marge négative revient à vendre à perte volontairement.')
        if marge >= 100:
            raise forms.ValidationError(
                'Une marge de 100 % du prix de vente supposerait un '
                'déboursé nul. Saisissez la part du prix de vente que vous '
                'voulez conserver, par exemple 12.')
        return marge


class ReglagesDeMargeForm(forms.ModelForm):
    """Le déboursé annuel prévu, sur lequel les charges se répartissent."""

    class Meta:
        model = ReglagesDeMarge
        fields = ['debourse_annuel_prevu']
        widgets = {
            'debourse_annuel_prevu': forms.NumberInput(
                attrs={'class': 'form-control', 'step': '0.01',
                       'min': '0'}),
        }

    def clean_debourse_annuel_prevu(self):
        montant = self.cleaned_data.get('debourse_annuel_prevu')
        if montant is not None and montant < 0:
            raise forms.ValidationError(
                'Un déboursé prévu négatif n’a pas de sens.')
        return montant
