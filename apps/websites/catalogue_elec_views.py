# -*- coding: utf-8 -*-
"""Le catalogue électricité, tenu depuis l'ERP.

POURQUOI CES ÉCRANS EXISTENT. Le plan 3D du site public ne propose que ce
qui est enregistré ici. Sans écran, le catalogue ne serait alimentable que
par une migration ou un shell — c'est-à-dire par moi, et à chaque ajout de
référence. Un catalogue qu'on ne peut pas tenir est un catalogue qui se
périme.

LES FINITIONS SE SAISISSENT AVEC LE PRODUIT, et pas sur un écran séparé.
Un matériel sans finition est INVISIBLE sur le plan : la vue publique
l'écarte, puisqu'elle ne saurait pas de quelle couleur le dessiner. Les
séparer aurait donc produit, de façon routinière, des références créées
puis introuvables sur le site, sans le moindre message d'erreur.
"""
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.forms import inlineformset_factory
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.text import slugify
from django.views.decorators.http import require_POST

from .models_catalogue_elec import CATEGORIES_DE_CHIFFRAGE, ElecProduct, ElecProductFinish


class ElecProductForm(forms.ModelForm):
    """La fiche d'un matériel.

    `company` N'EST PAS UN CHAMP. Elle vient de la requête, jamais du
    formulaire : exposée, elle permettrait de déposer une référence dans le
    catalogue d'une autre entreprise en modifiant une valeur postée.
    """

    class Meta:
        model = ElecProduct
        fields = ['name', 'brand', 'reference', 'category', 'mounting',
                  'description', 'image', 'icon', 'width_mm', 'height_mm',
                  'unit_price_ht', 'position', 'is_active']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control form-control-sm'}),
            'brand': forms.TextInput(attrs={'class': 'form-control form-control-sm'}),
            'reference': forms.TextInput(attrs={'class': 'form-control form-control-sm'}),
            'category': forms.Select(attrs={'class': 'form-select form-select-sm'}),
            'mounting': forms.Select(attrs={'class': 'form-select form-select-sm'}),
            'description': forms.TextInput(attrs={'class': 'form-control form-control-sm'}),
            'image': forms.ClearableFileInput(
                attrs={'class': 'form-control form-control-sm',
                       'accept': 'image/*'}),
            'icon': forms.TextInput(attrs={'class': 'form-control form-control-sm'}),
            'width_mm': forms.NumberInput(attrs={'class': 'form-control form-control-sm'}),
            'height_mm': forms.NumberInput(attrs={'class': 'form-control form-control-sm'}),
            'unit_price_ht': forms.NumberInput(attrs={'class': 'form-control form-control-sm',
                                                      'step': '0.01'}),
            'position': forms.NumberInput(attrs={'class': 'form-control form-control-sm'}),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }


class ElecProductFinishForm(forms.ModelForm):

    def has_changed(self):
        """UNE LIGNE SANS NOM EST UNE LIGNE VIDE, même si elle est remplie.

        Un `<input type="color">` POSTE TOUJOURS UNE VALEUR — « #000000 »
        quand l'utilisateur n'y touche pas. Les trois lignes offertes en
        plus arrivent donc toujours « modifiées » aux yeux de Django, qui
        les valide et exige leur nom. Résultat sans ce correctif : on ne
        peut pas enregistrer un matériel en ne remplissant qu'une seule
        finition, et le message reproche un champ qu'on n'avait pas
        l'intention de remplir.
        """
        if not (self.data.get(self.add_prefix('name')) or '').strip():
            return False
        return super().has_changed()

    class Meta:
        model = ElecProductFinish
        fields = ['name', 'image', 'color_hex', 'accent_hex',
                  'price_supplement_ht', 'is_default', 'position']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control form-control-sm'}),
            'image': forms.ClearableFileInput(
                attrs={'class': 'form-control form-control-sm',
                       'accept': 'image/*'}),
            # UN SÉLECTEUR DE COULEUR NE PEUT PAS ÊTRE VIDE : il renvoie
            # toujours une valeur, « #000000 » par défaut. Les deux champs
            # portent donc un `initial` lisible plutôt que du noir, qui
            # passerait pour un choix.
            'color_hex': forms.TextInput(attrs={'type': 'color',
                                                'class': 'form-control form-control-color'}),
            'accent_hex': forms.TextInput(attrs={'type': 'color',
                                                 'class': 'form-control form-control-color'}),
            'price_supplement_ht': forms.NumberInput(
                attrs={'class': 'form-control form-control-sm', 'step': '0.01'}),
            'is_default': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'position': forms.NumberInput(attrs={'class': 'form-control form-control-sm'}),
        }


FinitionFormSet = inlineformset_factory(
    ElecProduct, ElecProductFinish, form=ElecProductFinishForm,
    extra=3, can_delete=True, min_num=0, validate_min=False,
)


@login_required
def catalogue_elec_list(request):
    """La liste, avec le nombre de finitions — qui dit la visibilité."""
    company = request.current_company
    produits = (ElecProduct.objects
                .filter(company=company)
                .annotate(nb_finitions=Count('finishes'))
                .order_by('category', 'position', 'name'))

    recherche = (request.GET.get('q') or '').strip()
    if recherche:
        produits = produits.filter(Q(name__icontains=recherche)
                                   | Q(brand__icontains=recherche)
                                   | Q(reference__icontains=recherche))

    produits = list(produits)
    return render(request, 'websites/catalogue_elec_list.html', {
        'page_title': 'Catalogue électricité',
        'produits': produits,
        'recherche': recherche,
        'total': len(produits),
        'actifs': sum(1 for p in produits if p.is_active),
        # CE CHIFFRE EST LE PLUS UTILE DE L'ÉCRAN : ce sont les références
        # que le plan public n'affichera pas, faute de savoir les dessiner.
        'sans_finition': sum(1 for p in produits if not p.nb_finitions),
        'categories': CATEGORIES_DE_CHIFFRAGE,
    })


def _enregistrer(request, produit, titre):
    company = request.current_company
    if request.method == 'POST':
        # `request.FILES` DOIT ÊTRE PASSÉ AUX DEUX. Sans lui, un
        # formulaire multipart valide silencieusement sans enregistrer
        # aucun fichier : la page revient avec un message de succès et
        # l'image n'existe nulle part.
        form = ElecProductForm(request.POST, request.FILES, instance=produit)
        formset = FinitionFormSet(request.POST, request.FILES,
                                  instance=produit)
        if form.is_valid() and formset.is_valid():
            produit = form.save(commit=False)
            produit.company = company
            if not produit.slug:
                base = slugify(f'{produit.brand} {produit.name}'.strip()) or 'materiel'
                # Le slug entre dans une contrainte d'unicité par
                # entreprise : on le décale plutôt que de refuser la
                # saisie pour une raison que l'utilisateur ne voit pas.
                candidat, n = base, 2
                while ElecProduct.objects.filter(
                        company=company, slug=candidat).exclude(
                        pk=produit.pk).exists():
                    candidat, n = f'{base}-{n}', n + 1
                produit.slug = candidat
            produit.save()
            formset.instance = produit
            formset.save()
            _une_seule_finition_par_defaut(produit)
            messages.success(request, f'Matériel « {produit.name } » enregistré.')
            return redirect('websites:catalogue_elec_list')
    else:
        form = ElecProductForm(instance=produit)
        formset = FinitionFormSet(instance=produit)

    return render(request, 'websites/catalogue_elec_form.html', {
        'form': form, 'formset': formset, 'produit': produit,
        'titre': titre, 'page_title': titre,
    })


def _une_seule_finition_par_defaut(produit):
    """Garde l'unicité du défaut, sans jamais laisser le produit sans aucun.

    POURQUOI PAS UNE CONTRAINTE EN BASE. « Au plus une par défaut » est
    exprimable ; « au moins une » ne l'est pas tant que le produit peut
    n'avoir aucune finition. On range donc ici, après l'enregistrement, et
    la vue publique n'a plus à arbitrer entre deux défauts concurrents.
    """
    finitions = list(produit.finishes.order_by('position', 'pk'))
    if not finitions:
        return
    defauts = [f for f in finitions if f.is_default]
    garde = defauts[0] if defauts else finitions[0]
    for finition in finitions:
        voulu = (finition.pk == garde.pk)
        if finition.is_default != voulu:
            finition.is_default = voulu
            finition.save(update_fields=['is_default'])


@login_required
def catalogue_elec_create(request):
    return _enregistrer(request, ElecProduct(), 'Nouveau matériel')


@login_required
def catalogue_elec_edit(request, pk):
    produit = get_object_or_404(ElecProduct, pk=pk,
                                company=request.current_company)
    return _enregistrer(request, produit, f'Modifier « {produit.name} »')


@login_required
@require_POST
def catalogue_elec_delete(request, pk):
    produit = get_object_or_404(ElecProduct, pk=pk,
                                company=request.current_company)
    nom = produit.name
    produit.delete()
    messages.success(request, f'Matériel « {nom} » supprimé.')
    return redirect('websites:catalogue_elec_list')


@login_required
@require_POST
def catalogue_elec_toggle(request, pk):
    produit = get_object_or_404(ElecProduct, pk=pk,
                                company=request.current_company)
    produit.is_active = not produit.is_active
    produit.save(update_fields=['is_active', 'updated_at'])
    messages.success(request, 'Matériel %s.'
                     % ('affiché sur le plan' if produit.is_active
                        else 'retiré du plan'))
    return redirect('websites:catalogue_elec_list')
