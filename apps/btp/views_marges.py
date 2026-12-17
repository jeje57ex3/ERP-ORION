# -*- coding: utf-8 -*-
"""L'écran « Marges et tarifs » : ce que l'entreprise paie, ce qu'elle vend.

UN SEUL ÉCRAN POUR TROIS CHOSES QUI NE SE LISENT PAS SÉPARÉMENT

Les charges régulières, le déboursé annuel prévu et les coefficients de
vente forment un calcul unique. Les mettre sur trois pages obligerait à
retenir deux chiffres pour comprendre le troisième — et c'est exactement
ce qu'on cherche à éviter : savoir, en une page, pourquoi on vend à
ce prix-là.

TOUT SE PILOTE D'ICI, SANS LIGNE DE COMMANDE

Création, modification et suppression des charges comme des coefficients,
ainsi que l'application de la marge à un devis. Aucune de ces opérations
n'a de commande `manage.py` : le terminal n'est pas un écran.

CE QUE CET ÉCRAN NE FAIT PAS

Il n'applique aucun coefficient tout seul. La suggestion est affichée, et
c'est l'exploitant qui la recopie — ou non — dans ses coefficients. Voir
`apps/btp/marges.py` pour la raison : une marge qui s'appliquerait sans
avoir été acceptée serait une marge cachée.
"""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from . import marges
from .forms import (
    ChargeReguliereForm,
    CoefficientDeVenteForm,
    ReglagesDeMargeForm,
)
from .models import BTPQuote, ChargeReguliere, CoefficientDeVente


# ─── La page ─────────────────────────────────────────────────────────────────

@login_required
def marges_dashboard(request):
    """Les charges, le taux de frais généraux et les coefficients.

    Le POST ne concerne que le déboursé annuel prévu : les charges et les
    coefficients ont leurs propres écrans, parce qu'un seul formulaire
    pour trente lignes rendrait impossible de dire laquelle est invalide.
    """
    company = request.current_company
    reglages = marges.reglages_de_marge(company)

    if request.method == 'POST':
        form = ReglagesDeMargeForm(request.POST, instance=reglages)
        if form.is_valid():
            form.save()
            messages.success(request, 'Déboursé annuel prévu enregistré.')
            return redirect('btp:marges_dashboard')
        messages.error(request, 'Le déboursé annuel prévu n’a pas été enregistré.')
    else:
        form = ReglagesDeMargeForm(instance=reglages)

    contexte = marges.tableau_de_bord(company)
    contexte.update({
        'form': form,
        'active_subnav': 'marges',
        'page_title': 'Marges et tarifs',
    })
    return render(request, 'btp/marges.html', contexte)


# ─── Les charges régulières ──────────────────────────────────────────────────

@login_required
def charge_create(request):
    company = request.current_company
    form = ChargeReguliereForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        charge = form.save(commit=False)
        # L'ENTREPRISE VIENT DE LA SESSION, JAMAIS DU FORMULAIRE. Un champ
        # `company` posté se choisit dans la requête : une charge pourrait
        # être écrite chez le voisin, et surtout gonfler SES frais
        # généraux, donc ses prix.
        charge.company = company
        charge.save()
        messages.success(
            request,
            f'Charge « {charge.label} » enregistrée : '
            f'{charge.montant_annuel:.2f} € par an.')
        return redirect('btp:marges_dashboard')
    return render(request, 'btp/charge_form.html', {
        'form': form,
        'action': 'create',
        'page_title': 'Nouvelle charge régulière',
        'active_subnav': 'marges',
    })


@login_required
def charge_edit(request, pk):
    company = request.current_company
    charge = get_object_or_404(ChargeReguliere, pk=pk, company=company)
    form = ChargeReguliereForm(request.POST or None, instance=charge)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, f'Charge « {charge.label} » mise à jour.')
        return redirect('btp:marges_dashboard')
    return render(request, 'btp/charge_form.html', {
        'form': form,
        'charge': charge,
        'action': 'edit',
        'page_title': 'Modifier la charge',
        'active_subnav': 'marges',
    })


@login_required
@require_POST
def charge_delete(request, pk):
    """Supprime une charge.

    POST et non GET : un lien destructeur se déclenche au survol, à
    l'indexation ou au passage d'un antivirus.

    L'écran propose d'abord de DÉSACTIVER (voir
    `ChargeReguliere.is_active`) : une charge résiliée en cours d'année a
    bien été payée, et l'effacer réécrit le passé. La suppression reste
    possible pour une ligne saisie par erreur.
    """
    company = request.current_company
    charge = get_object_or_404(ChargeReguliere, pk=pk, company=company)
    libelle = charge.label
    charge.delete()
    messages.success(request, f'Charge « {libelle} » supprimée.')
    return redirect('btp:marges_dashboard')


# ─── Les coefficients de vente ───────────────────────────────────────────────

@login_required
def coefficient_create(request):
    company = request.current_company
    form = CoefficientDeVenteForm(request.POST or None, company=company)
    if request.method == 'POST' and form.is_valid():
        coefficient = form.save(commit=False)
        coefficient.company = company
        coefficient.save()
        messages.success(
            request,
            f'Coefficients de « {coefficient.libelle_du_metier} » '
            f'enregistrés.')
        return redirect('btp:marges_dashboard')
    return render(request, 'btp/coefficient_form.html', {
        'form': form,
        'action': 'create',
        'page_title': 'Nouveaux coefficients',
        'active_subnav': 'marges',
    })


@login_required
def coefficient_edit(request, pk):
    company = request.current_company
    coefficient = get_object_or_404(CoefficientDeVente, pk=pk,
                                    company=company)
    form = CoefficientDeVenteForm(request.POST or None,
                                  instance=coefficient, company=company)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(
            request,
            f'Coefficients de « {coefficient.libelle_du_metier} » mis à '
            f'jour. Les devis déjà établis gardent les coefficients avec '
            f'lesquels ils ont été chiffrés.')
        return redirect('btp:marges_dashboard')
    return render(request, 'btp/coefficient_form.html', {
        'form': form,
        'coefficient': coefficient,
        'action': 'edit',
        'page_title': 'Modifier les coefficients',
        'active_subnav': 'marges',
    })


@login_required
@require_POST
def coefficient_delete(request, pk):
    company = request.current_company
    coefficient = get_object_or_404(CoefficientDeVente, pk=pk,
                                    company=company)
    libelle = coefficient.libelle_du_metier
    coefficient.delete()
    messages.success(
        request,
        f'Coefficients de « {libelle} » supprimés. Les devis à venir pour '
        f'ces travaux partiront au prix de revient tant qu’aucune règle ne '
        f'les couvre.')
    return redirect('btp:marges_dashboard')


# ─── Appliquer la marge à un devis ───────────────────────────────────────────

@login_required
@require_POST
def quote_appliquer_marge(request, pk):
    """Recalcule les prix du devis depuis les déboursés et les coefficients.

    IDEMPOTENT : chaque prix unitaire repart du déboursé de sa ligne, donc
    presser deux fois ce bouton donne le même devis. C'est ce qui permet
    de corriger un coefficient et de ré-appliquer sans que les marges se
    composent entre elles.

    Aucune ligne de marge n'est écrite sur le devis : le coefficient entre
    dans les prix unitaires, et le client lit des prix.
    """
    company = request.current_company
    quote = get_object_or_404(BTPQuote, pk=pk, company=company)
    rapport = marges.appliquer_les_coefficients(quote)

    if not rapport.applique:
        messages.warning(
            request,
            'Aucun coefficient ne couvre ce devis. Créez au moins la règle '
            '« Tous les travaux » sur l’écran « Marges et tarifs ».')
        return redirect('btp:quote_detail', pk=quote.pk)

    resume = rapport.resume()
    if resume:
        messages.success(request, resume)
    else:
        messages.info(
            request,
            'Aucune ligne de ce devis ne porte de déboursé : il n’y avait '
            'rien à recalculer.')
    for alerte in rapport.avertissements():
        messages.warning(request, alerte)
    return redirect('btp:quote_detail', pk=quote.pk)
