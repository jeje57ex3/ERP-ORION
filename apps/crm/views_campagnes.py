# -*- coding: utf-8 -*-
"""Les écrans des campagnes commerciales.

**TOUT EST BORNÉ À `request.current_company`.** C'est la première chose que
ce dépôt vérifie depuis ses audits : une campagne qu'on pourrait ouvrir en
changeant le numéro dans l'URL, c'est le fichier client d'un autre
locataire — et la possibilité d'écrire en son nom.

**LES ÉCRANS SONT RÉSERVÉS AUX ADMINISTRATEURS.** Écrire à tous les clients
de l'entreprise engage celle-ci ; la règle est reprise de
`apps/website_shop_settings/permissions.py`, qui posait déjà la même
question, plutôt que réinventée.
"""

import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.crm.models import (
    CADENCE_CHOIX, CIBLE_CHOIX, CampagneEmail, DesabonnementEmail,
)
from apps.crm.services import campagnes as service

journal = logging.getLogger('orion')


def _est_administrateur(request):
    """Reprend la règle de `shop_settings_access_required`.

    Le superadmin de l'installation passe toujours. Pour les autres, on
    compare le **code** du rôle : filtrer `role__in=('admin', 'owner')`
    ferait lever à Django « Field 'id' expected a number but got 'admin' »
    — une erreur 500 pour tout non-superadmin. Le défaut a déjà été commis
    une fois dans ce dépôt.
    """
    utilisateur = getattr(request, 'user', None)
    if not (utilisateur and utilisateur.is_authenticated):
        return False
    if utilisateur.is_superuser:
        return True
    profil = getattr(utilisateur, 'profile', None)
    if profil and profil.role in ('admin', 'superadmin'):
        return True
    company = getattr(request, 'current_company', None)
    if company and hasattr(utilisateur, 'company_accesses'):
        return utilisateur.company_accesses.filter(
            company=company, role__code__in=('admin', 'owner'),
            is_active=True).exists()
    return False


def _garde(request):
    """Rend `(company, None)` si l'accès est permis, sinon `(None, reponse)`."""
    if not _est_administrateur(request):
        messages.error(
            request, 'Les campagnes commerciales sont réservées aux '
                     'administrateurs : un envoi engage l’entreprise.')
        return None, redirect('crm:customer_list')

    company = getattr(request, 'current_company', None)
    if company is None:
        messages.error(
            request, 'Choisissez une entreprise avant d’ouvrir les '
                     'campagnes : une campagne appartient à une entreprise.')
        return None, redirect('core:dashboard')
    return company, None


def _campagne_de_l_entreprise(company, pk):
    """La campagne, bornée. 404 si elle est à quelqu'un d'autre."""
    return get_object_or_404(CampagneEmail, pk=pk, company=company)


@login_required
def liste(request):
    company, refus = _garde(request)
    if refus is not None:
        return refus

    campagnes = CampagneEmail.objects.filter(company=company)
    return render(request, 'crm/campagnes/liste.html', {
        'page_title': 'Campagnes commerciales',
        'campagnes': campagnes,
        'desabonnes': DesabonnementEmail.objects.filter(
            company=company).count(),
    })


@login_required
def editer(request, pk=None):
    """Compose ou modifie une campagne.

    **L'APERÇU DU NOMBRE DE DESTINATAIRES EST CALCULÉ À L'OUVERTURE**, et
    non promis pour plus tard : « cette campagne partira à 143 personnes »
    est la seule information qui empêche d'activer par mégarde quelque
    chose qui part à tout le fichier.
    """
    company, refus = _garde(request)
    if refus is not None:
        return refus

    campagne = _campagne_de_l_entreprise(company, pk) if pk else None

    if request.method == 'POST':
        nom = (request.POST.get('nom') or '').strip()
        objet = (request.POST.get('objet') or '').strip()
        corps = (request.POST.get('corps') or '').strip()
        cible = (request.POST.get('cible') or '').strip()
        cadence = (request.POST.get('cadence') or '').strip()

        # ON REFUSE EN NOMMANT LE CHAMP. Un formulaire qui se recharge sans
        # rien dire se lit comme une panne — c'est arrivé plusieurs fois
        # dans cet ERP.
        erreurs = []
        if not nom:
            erreurs.append('Donnez un nom interne à la campagne.')
        if not objet:
            erreurs.append('L’objet du courriel est ce que le destinataire '
                           'voit en premier : il est obligatoire.')
        if not corps:
            erreurs.append('Le message est vide.')
        if cible not in dict(CIBLE_CHOIX):
            erreurs.append('Choisissez des destinataires.')
        if cadence not in dict(CADENCE_CHOIX):
            erreurs.append('Choisissez un rythme d’envoi.')

        if erreurs:
            for erreur in erreurs:
                messages.error(request, erreur)
        else:
            if campagne is None:
                campagne = CampagneEmail(company=company,
                                         creee_par=request.user)
            campagne.nom = nom
            campagne.objet = objet
            campagne.corps = corps
            campagne.cible = cible
            campagne.cadence = cadence
            campagne.save()
            messages.success(
                request,
                'Campagne « %s » enregistrée. Elle ne part pas encore : '
                'faites un essai, puis activez-la.' % campagne.nom)
            return redirect('crm_campagnes:editer', pk=campagne.pk)

    apercu = []
    if campagne is not None:
        apercu = service.destinataires(campagne)

    return render(request, 'crm/campagnes/editer.html', {
        'page_title': campagne.nom if campagne else 'Nouvelle campagne',
        'campagne': campagne,
        'cibles': CIBLE_CHOIX,
        'cadences': CADENCE_CHOIX,
        'nombre_destinataires': len(apercu),
        'exemples': apercu[:5],
    })


@login_required
@require_POST
def basculer(request, pk):
    """Active ou désactive l'envoi.

    EN POST, parce qu'un GET qui met une campagne commerciale en marche
    partirait au survol d'un lien, à l'indexation ou au passage d'un
    antivirus — et des centaines de courriels seraient déjà dehors.
    """
    company, refus = _garde(request)
    if refus is not None:
        return refus

    campagne = _campagne_de_l_entreprise(company, pk)

    if not campagne.actif:
        nombre = len(service.destinataires(campagne))
        if not nombre:
            messages.error(
                request,
                'Personne à qui écrire : aucun destinataire de cette cible '
                'n’a d’adresse, ou tous se sont désabonnés. La campagne '
                'reste inactive.')
            return redirect('crm_campagnes:editer', pk=campagne.pk)

        campagne.actif = True
        campagne.prochain_envoi = campagne.prochain_envoi or timezone.now()
        campagne.save(update_fields=['actif', 'prochain_envoi',
                                     'modifiee_le'])
        messages.success(
            request,
            'Campagne activée : elle partira à %d destinataire(s) au '
            'prochain passage de l’automate, par paquets de 50.' % nombre)
    else:
        campagne.actif = False
        campagne.save(update_fields=['actif', 'modifiee_le'])
        messages.success(request, 'Campagne désactivée : plus rien ne part.')

    return redirect('crm_campagnes:editer', pk=campagne.pk)


@login_required
@require_POST
def essai(request, pk):
    """Envoie la campagne à une seule adresse, pour relecture.

    **À SOI-MÊME PAR DÉFAUT.** Un essai qui demande une adresse libre finit
    par partir à un client « pour voir ». Le champ est prérempli avec
    l'adresse du compte, et l'essai n'écrit RIEN dans le journal de la
    campagne : il ne doit pas compter comme un envoi, ni empêcher ce
    destinataire de recevoir la vraie campagne ensuite.
    """
    company, refus = _garde(request)
    if refus is not None:
        return refus

    campagne = _campagne_de_l_entreprise(company, pk)
    adresse = (request.POST.get('adresse') or request.user.email or '').strip()

    if not adresse:
        messages.error(
            request, 'Aucune adresse d’essai : votre compte n’en a pas, '
                     'saisissez-en une.')
        return redirect('crm_campagnes:editer', pk=campagne.pk)

    parti, motif = service.envoyer_a_un_destinataire(
        campagne, adresse, nom='Essai', prenom='Essai',
        base_url=request.build_absolute_uri('/').rstrip('/'))

    if parti:
        messages.success(
            request,
            'Essai envoyé à %s. Relisez-le avant d’activer la campagne — '
            'le lien de désabonnement qu’il porte est réel.' % adresse)
    else:
        messages.error(request, 'Essai NON envoyé (%s).' % motif)

    return redirect('crm_campagnes:editer', pk=campagne.pk)


@login_required
def journal_des_envois(request, pk):
    """Qui a reçu quoi, et pourquoi un envoi a échoué."""
    company, refus = _garde(request)
    if refus is not None:
        return refus

    campagne = _campagne_de_l_entreprise(company, pk)
    pages = Paginator(campagne.envois.all(), 100)
    return render(request, 'crm/campagnes/journal.html', {
        'page_title': 'Envois — %s' % campagne.nom,
        'campagne': campagne,
        'page': pages.get_page(request.GET.get('page')),
    })


@login_required
def desabonnes(request):
    """Les adresses qui ont refusé, pour cette entreprise."""
    company, refus = _garde(request)
    if refus is not None:
        return refus

    pages = Paginator(
        DesabonnementEmail.objects.filter(company=company), 100)
    return render(request, 'crm/campagnes/desabonnes.html', {
        'page_title': 'Désabonnements',
        'page': pages.get_page(request.GET.get('page')),
    })


# ═══════════════════════════════════════════════════════════════════════════
#  La page publique de désabonnement
# ═══════════════════════════════════════════════════════════════════════════

def retirer(request, jeton):
    """Retire une adresse des campagnes d'une entreprise. SANS COMPTE.

    **AUCUNE AUTHENTIFICATION, ET C'EST LE POINT.** Le RGPD exige un moyen
    de refus simple et gratuit ; demander un mot de passe pour se
    désabonner, c'est ne pas en offrir. Le jeton signé remplace le compte :
    il porte l'entreprise et l'adresse, et ne se forge pas sans
    `SECRET_KEY`.

    **LA MÊME RÉPONSE DANS TOUS LES CAS.** Jeton valide, jeton inventé,
    entreprise supprimée : la page dit « c'est fait » ou « ce lien n'est
    plus valable », jamais si l'adresse existait. Distinguer les deux
    ferait de cette page un oracle sur le fichier client.

    **LE RETRAIT SE FAIT SUR LE GET**, contrairement à la règle générale de
    ce dépôt. C'est délibéré : un client de messagerie qui n'affiche pas le
    bouton, ou un destinataire qui ne clique qu'une fois, doit être
    désabonné quand même. Un POST obligatoire ferait échouer le refus chez
    ceux qui en ont le plus besoin — et l'opération est idempotente, donc
    un préchargement d'URL ne cause aucun dommage.
    """
    from apps.core.models import Company

    company_id, email = service.lire_un_jeton(jeton)
    company = None
    if company_id is not None:
        company = Company.objects.filter(pk=company_id).first()

    fait = False
    if company is not None and email:
        service.desabonner(company, email, motif='lien')
        fait = True

    return render(request, 'crm/campagnes/desabonnement.html', {
        'fait': fait,
        'email': email if fait else '',
        'company': company if fait else None,
    })
