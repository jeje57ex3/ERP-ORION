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

import json
import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import Http404, HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.core import mail_charte
from apps.core.garde_entreprise import est_administrateur_entreprise
from apps.crm.models import (
    CADENCE_CHOIX, CIBLE_CHOIX, CampagneEmail, DesabonnementEmail,
)
from apps.crm.services import campagnes as service

journal = logging.getLogger('orion')


#: LA RÈGLE A DÉMÉNAGÉ, ELLE N'A PAS CHANGÉ. Son corps est désormais dans
#: `apps/core/garde_entreprise.py`, parce que la charte des courriels pose
#: exactement la même question — et qu'une règle d'accès recopiée une
#: troisième fois finit par diverger, ce qui est déjà arrivé entre ce
#: fichier et `website_shop_settings` (voir le fichier commun).
_est_administrateur = est_administrateur_entreprise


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


def _blocs_postes(request):
    """Les blocs du formulaire, nettoyés. Rend `(blocs, message d'erreur)`.

    **UN JSON ILLISIBLE NE DOIT PAS EFFACER LES BLOCS EN SILENCE.** Si le
    champ caché arrive abîmé — extension de navigateur, copier-coller,
    requête écrite à la main — enregistrer une liste vide ferait perdre le
    message composé sans rien dire. On refuse l'enregistrement en le
    nommant, ce qui laisse la page telle quelle.
    """
    brut = (request.POST.get('blocs_json') or '').strip()
    if not brut:
        return [], ''
    try:
        donnees = json.loads(brut)
    except ValueError:
        return [], ('Les blocs du message n’ont pas pu être relus. Rien n’a '
                    'été enregistré : votre composition est toujours à '
                    'l’écran.')
    if not isinstance(donnees, list):
        return [], ('Les blocs du message sont arrivés dans un format '
                    'inattendu. Rien n’a été enregistré.')
    return mail_charte.nettoyer_blocs(donnees), ''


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
        blocs, souci_blocs = _blocs_postes(request)

        # ON REFUSE EN NOMMANT LE CHAMP. Un formulaire qui se recharge sans
        # rien dire se lit comme une panne — c'est arrivé plusieurs fois
        # dans cet ERP.
        erreurs = []
        if not nom:
            erreurs.append('Donnez un nom interne à la campagne.')
        if not objet:
            erreurs.append('L’objet du courriel est ce que le destinataire '
                           'voit en premier : il est obligatoire.')
        # LE TEXTE N'EST PLUS OBLIGATOIRE **SI** DES BLOCS LE REMPLACENT.
        #
        # Quand une campagne porte des blocs, la version texte du courriel
        # est tirée des blocs eux-mêmes et le champ « Message » ne sert à
        # rien : l'exiger obligeait à remplir un champ que l'envoi n'ouvre
        # jamais. Mais l'un des deux doit exister, sinon la campagne part
        # vide — et un courriel vide, lui, part vraiment.
        if not corps and not blocs:
            erreurs.append('Le message est vide : écrivez un texte, ou '
                           'composez-le en blocs.')
        if cible not in dict(CIBLE_CHOIX):
            erreurs.append('Choisissez des destinataires.')
        if cadence not in dict(CADENCE_CHOIX):
            erreurs.append('Choisissez un rythme d’envoi.')
        if souci_blocs:
            erreurs.append(souci_blocs)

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
            campagne.blocs = blocs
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
        # LE JSON EST PASSÉ À PART, ET NON LU DEPUIS `campagne.blocs` DANS
        # LE GABARIT. `{{ campagne.blocs }}` rendrait la représentation
        # Python d'une liste — guillemets simples, `True`, `None` — que
        # `JSON.parse` refuse. Le compositeur resterait vide à l'ouverture
        # d'une campagne déjà composée, sans erreur visible.
        'blocs_json': json.dumps(campagne.blocs if campagne else [],
                                 ensure_ascii=False),
        # DEUX ADRESSES D'APERÇU, selon que la campagne existe ou non. Une
        # seule route avec un `pk` facultatif aurait obligé le gabarit à
        # construire l'URL lui-même, ce que `{% url %}` ne sait pas faire
        # proprement avec un argument absent.
        'url_apercu': reverse(
            'crm_campagnes:apercu', kwargs={'pk': campagne.pk})
        if campagne else reverse('crm_campagnes:apercu_nouvelle'),
    })


@login_required
@require_POST
def apercu(request, pk=None):
    """Le courriel tel qu'il partira, rendu depuis les blocs du formulaire.

    SUR LA CAMPAGNE NON ENREGISTRÉE, comme pour la charte : composer
    demande de voir le résultat avant d'enregistrer, sinon chaque essai
    laisse une version en base.

    Les marqueurs sont remplacés par un exemple — « Camille » plutôt que
    « {prenom} » — parce qu'un aperçu qui montre les marqueurs ne dit pas
    si la phrase se lit bien une fois remplie.
    """
    company, refus = _garde(request)
    if refus is not None:
        return HttpResponseBadRequest('Accès refusé.')

    blocs, souci = _blocs_postes(request)
    if souci:
        return HttpResponseBadRequest(souci)

    campagne = _campagne_de_l_entreprise(company, pk) if pk else CampagneEmail(
        company=company)
    campagne.blocs = blocs
    campagne.objet = (request.POST.get('objet') or 'Aperçu').strip() or 'Aperçu'
    campagne.corps = (request.POST.get('corps') or '')

    url_refus = 'https://exemple.fr/ne-plus-recevoir/'
    html, _texte = service.composer_en_deux_versions(
        campagne, 'Dupont & Fils', 'Camille', url_refus)

    if html is None:
        # AUCUN BLOC : on montre ce qui partira VRAIMENT, c'est-à-dire le
        # texte brut, et non une version HTML embellie qui n'existe pas.
        from django.utils.html import escape
        html = (
            '<!DOCTYPE html><html lang="fr"><head><meta charset="UTF-8">'
            '<title>Aperçu</title></head>'
            '<body style="margin:0;padding:24px;background:#F9FAFB;'
            'font-family:ui-monospace,Menlo,Consolas,monospace">'
            '<p style="margin:0 0 14px;font-family:system-ui,sans-serif;'
            'font-size:13px;color:#6B7280">Aucun bloc : ce message partira '
            'en <strong>texte simple</strong>, tel quel.</p>'
            '<pre style="margin:0;padding:18px;background:#fff;'
            'border:1px solid #E5E7EB;border-radius:10px;font-size:13px;'
            'white-space:pre-wrap;color:#374151">%s</pre></body></html>'
            % escape(service.composer(campagne, 'Dupont & Fils', 'Camille',
                                      url_refus))
        )

    return HttpResponse(html, content_type='text/html; charset=utf-8')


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
