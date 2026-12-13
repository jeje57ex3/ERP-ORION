# -*- coding: utf-8 -*-
"""L'écran de la charte des courriels.

TROIS ROUTES, ET LA DEUXIÈME EST LA RAISON D'ÊTRE DE L'ÉCRAN

* `charte` — le formulaire. Enregistre.
* `apercu` — rend le courriel de démonstration à partir du formulaire **non
  enregistré**, pour l'`<iframe>` de droite. Sans elle, régler une charte
  voudrait dire enregistrer, s'envoyer un courriel, attendre, regarder,
  recommencer : une boucle de plusieurs minutes par couleur.
* `essai` — s'envoie le courriel pour de vrai, parce qu'un aperçu dans un
  navigateur n'est pas une preuve. Gmail et Outlook retirent des styles que
  Chrome affiche très bien ; la seule vérification qui vaut est un message
  reçu dans la messagerie visée.

POURQUOI L'APERÇU EST UNE PAGE SÉPARÉE ET NON UN BLOC DANS L'ÉCRAN

Le courriel rendu porte ses propres `<html>`, `<body>` et un fond de page.
Inséré dans le gabarit de l'ERP, son `<body>` serait ignoré, ses styles se
mêleraient à ceux de l'écran, et l'aperçu montrerait autre chose que ce qui
part. Un `<iframe>` est le seul contenant qui rende un document complet tel
qu'il est.
"""
import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, HttpResponseBadRequest
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from apps.core import mail_charte
from apps.core.forms_charte_mail import CHAMPS_COULEUR, FormulaireCharteEmail
from apps.core.garde_entreprise import garde_entreprise
from apps.core.models import CharteEmail

journal = logging.getLogger('orion')

MOTIF = ('La charte des courriels est réservée aux administrateurs : elle '
         'change l’apparence de tous les messages envoyés par l’entreprise.')

#: Le courriel de démonstration. Il contient UN BLOC DE CHAQUE TYPE, pour
#: qu'un réglage sans effet visible se remarque tout de suite — un arrondi
#: de bouton ne se juge pas sur une page qui n'a pas de bouton.
BLOCS_DE_DEMONSTRATION = [
    {'type': 'titre', 'texte': 'Votre devis est prêt', 'niveau': 2},
    {'type': 'paragraphe', 'texte':
        'Bonjour Camille,\n\nVoici le devis demandé pour les travaux du '
        '12 rue des Lilas. Il reste valable trente jours.'},
    {'type': 'liste', 'lignes': [
        'Montant total : 4 820,00 €',
        'Validité : 30 jours',
        'Acompte demandé : 30 %',
    ]},
    {'type': 'bouton', 'texte': 'Voir le devis', 'url': 'https://exemple.fr/devis'},
    {'type': 'separateur'},
    {'type': 'paragraphe', 'texte':
        'Une question ? Répondez simplement à ce message.'},
]


def _charte_du_formulaire(formulaire, instance):
    """Une `CharteEmail` portant les valeurs saisies, enregistrée ou non.

    `is_valid()` peut échouer sur un seul champ ; l'aperçu doit quand même
    montrer le reste, sinon une faute de frappe dans une couleur fait
    disparaître l'aperçu entier et l'exploitant ne sait plus où il en est.
    On part donc de l'instance et on recopie ce qui a passé la validation.

    LE LOGO EST REMIS À SA VALEUR ENREGISTRÉE, et voici ce qui a été mesuré
    plutôt que supposé. `is_valid()` appelle `construct_instance`, qui pose
    le fichier téléversé sur l'instance. Lire son `.url` **ne lève pas** —
    je l'avais d'abord écrit, c'était faux — il rend `/media/logo.png`,
    c'est-à-dire :

    * une adresse qui n'existe pas, le fichier n'ayant pas été écrit ;
    * et même pas celle qu'il aura après enregistrement, qui vivra sous
      `charte_email/logos/`.

    L'aperçu affichait donc une image cassée à l'instant précis où
    l'exploitant venait de choisir son logo — et rien ne lui disait si le
    problème venait de son fichier ou de l'aperçu. On montre le logo
    enregistré, et l'écran annonce que le nouveau paraîtra après
    enregistrement.
    """
    stocke = None
    if instance.pk:
        stocke = CharteEmail.objects.filter(pk=instance.pk).values_list(
            'logo', flat=True).first()

    formulaire.is_valid()
    charte = instance
    for nom, valeur in (formulaire.cleaned_data or {}).items():
        if nom == 'logo':
            continue
        setattr(charte, nom, valeur)

    charte.logo = stocke or None
    return charte


def _instance(company):
    """La ligne de cette entreprise, ou une instance neuve non enregistrée."""
    return (CharteEmail.objects.filter(company=company).first()
            or CharteEmail(company=company))


def _base_url(request):
    """La racine absolue, pour que les images du courriel soient joignables.

    Un courriel ne peut pas porter d'adresse relative : `/media/logo.png`
    n'existe pas dans une messagerie.
    """
    return '%s://%s' % (request.scheme, request.get_host())


@login_required
def charte_email_view(request):
    company, refus = garde_entreprise(request, MOTIF)
    if refus is not None:
        return refus

    instance = _instance(company)

    if request.method == 'POST':
        formulaire = FormulaireCharteEmail(
            request.POST, request.FILES, instance=instance)
        if formulaire.is_valid():
            charte = formulaire.save(commit=False)
            charte.company = company
            charte.modifiee_par = request.user
            charte.save()
            messages.success(
                request, 'Charte enregistrée. Tous les courriels de '
                         'l’entreprise l’utilisent dès maintenant.')
            return redirect('core_charte_mail:charte')
        messages.error(request, 'La charte n’a pas été enregistrée : '
                                'corrigez les champs signalés.')
    else:
        formulaire = FormulaireCharteEmail(instance=instance)

    return render(request, 'core/charte_mail.html', {
        'formulaire': formulaire,
        'charte': instance,
        'champs_couleur': [formulaire[nom] for nom in CHAMPS_COULEUR],
        'palette_effective': mail_charte.palette(instance),
        'company': company,
        'deja_enregistree': instance.pk is not None,
    })


@login_required
@require_POST
def apercu_charte_view(request):
    """Le courriel de démonstration, rendu depuis le formulaire non enregistré.

    LE HTML EST RENDU, PAS AFFICHÉ DANS UN CADRE. L'écran le reçoit comme du
    texte et le pose dans l'attribut `srcdoc` de son `<iframe>`. C'est ce qui
    permet de ne pas toucher à la politique d'affichage en cadre du dépôt :
    un `srcdoc` est du contenu en ligne, aucun `X-Frame-Options` n'entre en
    jeu. Pointer l'`<iframe>` sur cette adresse, en revanche, demanderait
    une exception — et le cadre resterait blanc sans elle, sans message ni
    trace dans le journal.
    """
    company, refus = garde_entreprise(request, MOTIF)
    if refus is not None:
        return HttpResponseBadRequest('Accès refusé.')

    instance = _instance(company)
    formulaire = FormulaireCharteEmail(
        request.POST, request.FILES, instance=instance)
    charte = _charte_du_formulaire(formulaire, instance)

    html = mail_charte.rendre_html(
        charte, BLOCS_DE_DEMONSTRATION,
        base_url=_base_url(request),
        titre_document='Aperçu',
        lien_desabonnement='https://exemple.fr/ne-plus-recevoir/',
    )
    return HttpResponse(html, content_type='text/html; charset=utf-8')


@login_required
@require_POST
def essai_charte_view(request):
    """S'envoie le courriel de démonstration, à soi-même uniquement.

    **L'ADRESSE N'EST PAS DEMANDÉE**, et c'est volontaire : un champ libre
    ici serait un formulaire d'envoi de courriel à n'importe qui, hébergé
    sur l'ERP et signé par son serveur. On écrit à l'adresse du compte
    connecté, point.
    """
    company, refus = garde_entreprise(request, MOTIF)
    if refus is not None:
        return refus

    destinataire = (request.user.email or '').strip()
    if not destinataire:
        messages.error(
            request, 'Votre compte n’a pas d’adresse e-mail : renseignez-la '
                     'dans « Mon profil » pour recevoir un essai.')
        return redirect('core_charte_mail:charte')

    from django.conf import settings
    from django.core.mail import EmailMultiAlternatives

    charte = _instance(company)
    html = mail_charte.rendre_html(
        charte, BLOCS_DE_DEMONSTRATION, base_url=_base_url(request),
        titre_document='Essai de charte')
    texte = mail_charte.rendre_texte(charte, BLOCS_DE_DEMONSTRATION)

    try:
        message = EmailMultiAlternatives(
            subject='[Essai] Charte des courriels — %s' % company,
            body=texte,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[destinataire],
        )
        message.attach_alternative(html, 'text/html')
        message.send(fail_silently=False)
    except Exception as souci:
        # LE DÉTAIL EST AFFICHÉ. Un « échec de l'envoi » sans cause oblige à
        # ouvrir un journal sur le serveur, ce que cet écran existe
        # précisément pour éviter.
        journal.warning('Essai de charte non envoyé : %s', souci)
        messages.error(
            request, 'L’essai n’est pas parti : %s — vérifiez le serveur '
                     'd’envoi dans « Réglages des courriels ».' % souci)
        return redirect('core_charte_mail:charte')

    messages.success(request, 'Essai envoyé à %s.' % destinataire)
    return redirect('core_charte_mail:charte')
