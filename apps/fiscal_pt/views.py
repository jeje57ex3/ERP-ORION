"""apps/fiscal_pt/views.py — L'écran de conformité portugaise.

TOUT SE PILOTE ICI, ET C'EST VOLONTAIRE

Créer une clé de signature, déclarer une série, saisir le code de
validation rendu par l'AT, vérifier la chaîne, produire le SAF-T : rien
de cela ne demande un accès au serveur. Une obligation fiscale qui
exigerait une ligne de commande serait une obligation qu'on n'honore pas
le jour où il le faut.
"""

import io
from xml.etree import ElementTree

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
# POST SEULEMENT pour l'annulation : un GET qui annulerait un document
# fiscal partirait au survol d'un lien, à l'indexation ou au passage
# d'un antivirus.
from django.db.models import Sum
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import coherence, export, it4billing, qr, saft_import, schema, tipos
from . import regime_tva
from .forms import (ConnexionIT4BillingForm, ImportSAFTForm, ParametresForm,
                    PeriodeForm, SerieForm)
from .models import (CleDeSignature, ConnexionIT4Billing, DocumentFiscal,
                     DocumentImporte, ImportSAFT, ParametresFiscauxPT,
                     RecuFiscal, SerieFiscale)
from .saft import ETATS_HORS_TOTAUX as ETATS_SANS_MONTANT


def _company(request):
    return request.current_company


@login_required
def index(request):
    """L'état de la conformité, en un écran.

    L'ordre des points suit celui dans lequel ils doivent être remplis :
    le NIF, puis la clé, puis les séries, puis la communication à l'AT.
    Une liste non ordonnée laisserait l'utilisateur deviner par quoi
    commencer, et la réponse n'est pas évidente.
    """
    company = _company(request)
    parametres = ParametresFiscauxPT.de(company)
    cle = CleDeSignature.objects.filter(company=company,
                                        est_active=True).first()
    series = SerieFiscale.objects.filter(company=company).order_by(
        'type_document', 'nom')
    documents = DocumentFiscal.objects.filter(company=company)
    liaison = ConnexionIT4Billing.de(company)

    non_communiquees = [s for s in series if not s.est_communiquee]

    etapes = [
        {
            'titre': 'NIF de l’entreprise',
            'fait': bool(parametres.nif),
            'detail': parametres.nif or 'Absent — il figure dans le code QR '
                                        'et dans l’en-tête du SAF-T.',
            'lien': 'fiscal_pt:parametres',
        },
        {
            'titre': 'Clé de signature RSA-1024',
            'fait': cle is not None,
            'detail': (f'Version {cle.version}, créée le '
                       f'{cle.cree_le:%d/%m/%Y}' if cle else
                       'Aucune clé active : aucun document ne peut être signé.'),
            'lien': 'fiscal_pt:cles',
        },
        {
            'titre': 'Séries de documents',
            'fait': series.exists(),
            # Le detail NOMME les types declares, et pas seulement leur
            # nombre. « 2 series » ne dit pas lesquelles, et c'est
            # pourtant la seule chose utile : sans serie « NC » on ne peut
            # pas emettre d'avoir, sans serie « FR » pas de facture-recu,
            # et le refus n'arrive qu'au moment de l'emission.
            'detail': (
                ('Types déclarés : '
                 + ', '.join(sorted({s.type_document for s in series}))
                 + '. Manquants : '
                 + (', '.join(code for code, _ in tipos.TYPES_DE_SERIE
                              if code not in {s.type_document
                                              for s in series})
                    or 'aucun'))
                if series else
                'Aucune série : il en faut au moins une par type de '
                'document émis — « FT » pour facturer, « NC » pour un '
                'avoir, « ND » pour une note de débit, « RG » pour un '
                'reçu.'),
            'lien': 'fiscal_pt:series',
        },
        {
            'titre': 'Codes de validation de l’AT',
            'fait': bool(series) and not non_communiquees,
            'detail': (
                'Toutes les séries sont communiquées'
                if series and not non_communiquees else
                f'{len(non_communiquees)} série(s) sans code de validation : '
                'leurs documents portent un ATCUD « 0 ».'),
            'lien': 'fiscal_pt:series',
        },
        {
            'titre': 'Numéro de certificat AT',
            'fait': parametres.numero_de_certificat not in ('', '0'),
            'detail': (
                f'N° {parametres.numero_de_certificat}'
                if parametres.numero_de_certificat not in ('', '0') else
                'Pas encore attribué. « 0 » est la valeur correcte tant que '
                'le logiciel n’est pas certifié — ce n’est pas une erreur à '
                'corriger ici, mais une démarche à mener auprès de l’AT.'),
            'lien': 'fiscal_pt:parametres',
        },
        {
            # CETTE ÉTAPE EST LA CONSÉQUENCE DE LA PRÉCÉDENTE, ET ELLE EST
            # PLACÉE JUSTE APRÈS POUR ÇA. Tant que le certificat vaut « 0 »,
            # une facture portugaise émise par Orion n'est pas un document
            # légal ; la liaison vers un logiciel certifié est la réponse
            # praticable, pas un réglage parmi d'autres.
            'titre': 'Liaison IT4Billing',
            'fait': bool(liaison.est_active
                         and liaison.derniere_verification_reussie),
            'detail': (
                f'Active et vérifiée le '
                f'{liaison.derniere_verification:%d/%m/%Y à %H:%M}'
                if liaison.est_active and liaison.derniere_verification_reussie
                else 'Active, mais la dernière vérification n’a pas abouti.'
                if liaison.est_active and liaison.derniere_verification
                else 'Active, jamais vérifiée.' if liaison.est_active
                else 'Inactive. Orion ne contacte pas IT4Billing. Utile tant '
                     'que le numéro de certificat ci-dessus vaut « 0 ».'),
            'lien': 'fiscal_pt:it4billing',
        },
    ]

    return render(request, 'fiscal_pt/index.html', {
        'page_title': 'Conformite Portugal',
        'page_subtitle': 'Signature des documents, ATCUD, code QR et SAF-T',
        'parametres': parametres,
        'cle': cle,
        'series': series,
        'etapes': etapes,
        'prets': sum(1 for e in etapes if e['fait']),
        'total_etapes': len(etapes),
        'nombre_documents': documents.count(),
        'dernier': documents.order_by('-cree_le').first(),
        'nombre_recus': RecuFiscal.objects.filter(company=company).count(),
        'liaison': liaison,
    })


@login_required
def parametres(request):
    company = _company(request)
    objet = ParametresFiscauxPT.de(company)

    if request.method == 'POST':
        form = ParametresForm(request.POST, instance=objet)
        if form.is_valid():
            form.save()
            messages.success(request, 'Paramètres de conformité enregistrés.')
            return redirect('fiscal_pt:index')
    else:
        form = ParametresForm(instance=objet)

    return render(request, 'fiscal_pt/parametres.html', {
        'page_title': 'Parametres de conformite',
        'form': form,
        # LE NEUVIEME CONTROLE, SUR L'ECRAN OU ON PEUT Y REPONDRE.
        #
        # « Revoir les regles chaque 1er janvier » dans une note de
        # procedure ne sert a personne. Affiche ici, a cote de la case
        # qui date la revue, l'avertissement est a un clic de sa reponse.
        'revue': regime_tva.revue_a_refaire(objet.derniere_revue_tva),
    })


# ── Les clés ─────────────────────────────────────────────────────────────────

@login_required
def cles(request):
    company = _company(request)
    return render(request, 'fiscal_pt/cles.html', {
        'page_title': 'Cles de signature',
        'page_subtitle': 'RSA-1024 et SHA-1, imposes par le Despacho 8632/2014',
        'cles': CleDeSignature.objects.filter(company=company).order_by(
            '-version'),
    })


@login_required
def cle_creer(request):
    """Fabrique une paire de clés conforme.

    Créer une clé DÉSACTIVE la précédente, et les documents déjà signés
    restent vérifiables avec elle — c'est tout l'intérêt du numéro de
    version. On le dit à l'écran, parce qu'une rotation de clé faite sans
    le savoir ressemble à une perte d'historique.
    """
    if request.method != 'POST':
        return redirect('fiscal_pt:cles')

    company = _company(request)
    try:
        cle = CleDeSignature.creer(
            company, commentaire=request.POST.get('commentaire', '')[:300])
    except Exception as exc:
        messages.error(request, f'Création impossible : {exc}')
        return redirect('fiscal_pt:cles')

    messages.success(
        request,
        f'Clé v{cle.version} créée. Les documents signés avec les versions '
        'précédentes restent vérifiables.')
    return redirect('fiscal_pt:cles')


# ── Les séries ───────────────────────────────────────────────────────────────

@login_required
def series(request):
    company = _company(request)
    return render(request, 'fiscal_pt/series.html', {
        'page_title': 'Series fiscales',
        'page_subtitle': 'Une serie par type de document, communiquee a AT',
        'series': SerieFiscale.objects.filter(company=company).order_by(
            'type_document', 'nom'),
    })


@login_required
def serie_creer(request):
    company = _company(request)

    if request.method == 'POST':
        form = SerieForm(company, request.POST)
        if form.is_valid():
            serie = form.save()
            messages.success(request, f'Série {serie} créée.')
            return redirect('fiscal_pt:series')
    else:
        form = SerieForm(company)

    return render(request, 'fiscal_pt/serie_form.html', {
        'page_title': 'Nouvelle serie',
        'form': form, 'titre': 'Nouvelle série'})


@login_required
def serie_modifier(request, pk):
    company = _company(request)
    serie = get_object_or_404(SerieFiscale, pk=pk, company=company)

    if request.method == 'POST':
        form = SerieForm(company, request.POST, instance=serie)
        if form.is_valid():
            form.save()
            messages.success(request, f'Série {serie} enregistrée.')
            return redirect('fiscal_pt:series')
    else:
        form = SerieForm(company, instance=serie)

    return render(request, 'fiscal_pt/serie_form.html', {
        'page_title': f'Serie {serie}',
        'form': form, 'serie': serie, 'titre': f'Série {serie}'})


# ── Les documents ────────────────────────────────────────────────────────────

@login_required
def documents(request):
    company = _company(request)
    liste = (DocumentFiscal.objects.filter(company=company)
             .select_related('serie')
             .order_by('-date_document', '-numero_sequentiel')[:200])
    return render(request, 'fiscal_pt/documents.html', {
        'page_title': 'Documents fiscaux',
        'page_subtitle': 'Signes, chaines et immuables',
        'documents': liste,
    })


@login_required
def document_detail(request, pk):
    company = _company(request)
    document = get_object_or_404(DocumentFiscal.objects.select_related('serie'),
                                 pk=pk, company=company)
    parametres = ParametresFiscauxPT.de(company)

    return render(request, 'fiscal_pt/document_detail.html', {
        'page_title': document.numero,
        'page_subtitle': 'Document signe, non modifiable',
        'document': document,
        'verifie': document.verifier(),
        'mention': document.mention_legale(
            parametres.numero_de_certificat or '0'),
    })


@login_required
@require_POST
def annuler_un_document(request, pk):
    """Annule un document emis : etat « A », motif, date du changement.

    EN POST SEULEMENT. Un GET qui annulerait un document fiscal partirait
    au survol d'un lien, a l'indexation ou au passage d'un antivirus --
    sur un document que plus rien ne modifie ensuite.

    LE CONTENU N'EST PAS TOUCHE. `MixinAnnulation.annuler` ecrit trois
    colonnes par un `update()` de requete : l'interdiction de modifier un
    document emis reste absolue, et sa signature reste valable puisqu'elle
    couvre ce que le document DISAIT, pas son etat administratif -- que le
    SAF-T porte a part dans `DocumentStatus`.
    """
    company = _company(request)
    document = get_object_or_404(DocumentFiscal, pk=pk, company=company)

    try:
        document.annuler(request.POST.get('motif', ''))
    except ValidationError as refus:
        messages.error(request, refus.messages[0] if refus.messages
                       else str(refus))
    else:
        messages.success(
            request,
            f'Document {document.numero} annule. Il reste dans le SAF-T -- '
            f'la serie ne doit sauter aucun numero -- et son montant ne '
            f'compte plus dans les totaux.')

    return redirect('fiscal_pt:document_detail', pk=pk)


@login_required
@require_POST
def annuler_un_recu(request, pk):
    """Annule un recu. Deux etats seulement dans sa table : « N » et « A »."""
    company = _company(request)
    recu = get_object_or_404(RecuFiscal, pk=pk, company=company)

    try:
        recu.annuler(request.POST.get('motif', ''))
    except ValidationError as refus:
        messages.error(request, refus.messages[0] if refus.messages
                       else str(refus))
    else:
        messages.success(request, f'Recu {recu.numero} annule.')

    return redirect('fiscal_pt:recu_detail', pk=pk)


@login_required
def document_qr(request, pk):
    """L'image du code QR, en PNG."""
    company = _company(request)
    document = get_object_or_404(DocumentFiscal, pk=pk, company=company)

    try:
        image = qr.image(document.contenu_qr)
    except qr.ErreurQR as exc:
        raise Http404(str(exc))

    tampon = io.BytesIO()
    image.save(tampon, format='PNG')
    tampon.seek(0)
    return FileResponse(tampon, content_type='image/png',
                        filename=f'qr-{document.numero_sequentiel}.png')


@login_required
def verifier_les_chaines(request):
    """Revérifie toutes les signatures, série par série.

    C'est l'opération que fait l'administration au contrôle. La proposer
    d'un bouton change ce qu'elle coûte : une chaîne cassée se découvre
    bien mieux chez soi que devant un inspecteur.
    """
    company = _company(request)
    rapport = []

    for serie in SerieFiscale.objects.filter(company=company).order_by(
            'type_document', 'nom'):
        # LA SÉRIE DIT DANS QUELLE TABLE CHERCHER, et l'oublier serait
        # pire que de ne rien vérifier.
        #
        # Les reçus vivent dans leur propre table. Une boucle qui ne
        # regarderait que les documents de facturation trouverait une
        # série de reçus VIDE — zéro document, aucune rupture, aucun
        # trou — et l'afficherait donc « intacte ». L'écran dirait que
        # tout va bien de ce qu'il n'a pas regardé, ce qui est exactement
        # ce qu'un contrôle de conformité ne doit jamais faire.
        modele = RecuFiscal if tipos.est_un_recu(serie.type_document) \
            else DocumentFiscal
        liste = list(modele.objects.filter(serie=serie)
                     .order_by('numero_sequentiel'))

        ruptures = []
        attendu = ''
        for document in liste:
            if not document.verifier():
                ruptures.append(
                    f'{document.numero} : signature invalide')
            elif document.signature_precedente != attendu:
                # Un maillon qui ne désigne pas son prédécesseur : la
                # signature est bonne, mais la CHAÎNE est rompue. Les deux
                # contrôles sont distincts, et seul le second repère un
                # document retiré du milieu de la série.
                ruptures.append(
                    f'{document.numero} : ne suit pas le document précédent')
            attendu = document.signature

        trous = [n for n in range(1, len(liste) + 1)
                 if n not in {d.numero_sequentiel for d in liste}]

        rapport.append({
            'serie': serie,
            'nombre': len(liste),
            'ruptures': ruptures,
            'trous': trous,
            'intacte': not ruptures and not trous,
        })

    return render(request, 'fiscal_pt/verification.html', {
        'page_title': 'Verification des chaines',
        'page_subtitle': 'Signatures et continuite, serie par serie',
        'rapport': rapport,
        'tout_intact': all(ligne['intacte'] for ligne in rapport) and bool(rapport),
    })


# ── Le SAF-T ─────────────────────────────────────────────────────────────────

@login_required
def export_saft(request):
    company = _company(request)
    form = PeriodeForm(request.POST or None)

    if request.method == 'POST' and form.is_valid():
        debut = form.cleaned_data['debut']
        fin = form.cleaned_data['fin']
        try:
            contenu = export.composer(company, debut, fin)
        except Exception as exc:
            messages.error(request, f'Export impossible : {exc}')
            return render(request, 'fiscal_pt/export.html', {
                'page_title': 'Export SAF-T (PT)', 'form': form})

        # Le fichier est compare au schema de l'AT AVANT d'etre remis.
        #
        # Decouvrir un element deplace ici coute une minute ; le decouvrir
        # dans le courriel de rejet coute une remise, et le message de
        # l'AT designe l'element SUIVANT, ce qui envoie chercher la cause
        # au mauvais endroit.
        #
        # On ne BLOQUE pas : le fichier reste telechargeable d'un second
        # clic. Un validateur qui empeche de recuperer son propre travail
        # se fait contourner, et c'est alors plus personne qui verifie.
        anomalies = []
        resume = ''
        try:
            racine = ElementTree.fromstring(contenu)
        except ElementTree.ParseError as exc:
            messages.error(request, f'Fichier produit illisible : {exc}')
            return render(request, 'fiscal_pt/export.html', {
                'page_title': 'Export SAF-T (PT)', 'form': form})

        try:
            # Le XML n'est analyse QU'UNE FOIS, et les deux controles
            # travaillent sur le meme arbre. Les laisser analyser chacun
            # de leur cote donnerait deux messages pour un fichier
            # illisible, et doublerait le travail sur les gros exports.
            anomalies = schema.valider(racine)

            # La coherence ne se verifie QUE si la structure tient.
            #
            # Sur un fichier dont les elements manquent, les controles
            # arithmetiques crieraient a l'incoherence pour chaque total
            # absent -- une avalanche de messages dont aucun ne designe la
            # cause reelle.
            if not anomalies:
                anomalies = coherence.verifier(racine)
                resume = coherence.resume(anomalies)
            else:
                resume = schema.resume(anomalies)
        except schema.ErreurDeSchema as exc:
            messages.warning(
                request,
                f'Verification impossible, fichier produit tel quel : {exc}')

        if anomalies and not request.POST.get('ignorer_les_anomalies'):
            return render(request, 'fiscal_pt/export.html', {
                'page_title': 'Export SAF-T (PT)',
                'page_subtitle': 'Version 1.04_01, facturation',
                'form': form,
                'anomalies': anomalies,
                'resume': resume,
                'debut': debut.isoformat(),
                'fin': fin.isoformat(),
            })

        reponse = HttpResponse(contenu, content_type='application/xml')
        nom = export.nom_de_fichier(company, debut, fin)
        reponse['Content-Disposition'] = f'attachment; filename="{nom}"'
        if not anomalies:
            reponse['X-Orion-Schema'] = 'conforme-1.04_01'
            reponse['X-Orion-Coherence'] = 'verifiee'
        return reponse

    return render(request, 'fiscal_pt/export.html', {
        'page_title': 'Export SAF-T (PT)',
        'page_subtitle': 'Version 1.04_01, facturation',
        'form': form,
    })


@login_required
def note_de_credit(request, pk):
    """Emet l'avoir qui rectifie une facture signee.

    POURQUOI CET ECRAN EXISTE

    Un document emis ne se modifie plus : sa signature couvre son contenu,
    et tous les suivants de la serie signent la sienne. La seule voie
    legale de correction est l'avoir -- et le message d'erreur du modele
    le dit deja. Sans cet ecran, il designerait une fonction inexistante.
    """
    from apps.sales.models import Invoice

    from .facturation import ConformiteInactive, emettre_une_note_de_credit

    company = _company(request)
    facture = get_object_or_404(Invoice, pk=pk, company=company)
    origine = facturation_document(facture)

    if request.method == 'POST':
        motif = (request.POST.get('motif') or '').strip()
        try:
            avoir = emettre_une_note_de_credit(facture, motif)
        except ConformiteInactive:
            messages.error(
                request,
                'La conformite portugaise n\'est pas activee : il n\'y a pas '
                'de document signe a rectifier.')
            return redirect('sales:invoice_detail', pk=facture.pk)
        except Exception as exc:
            messages.error(request, f'Avoir non emis : {exc}')
            return render(request, 'fiscal_pt/note_de_credit.html', {
                'page_title': f'Avoir sur {facture.number}',
                'facture': facture, 'origine': origine, 'motif': motif})

        messages.success(
            request,
            f'Note de credit {avoir.numero} emise (ATCUD {avoir.atcud}).')
        return redirect('fiscal_pt:document_detail', pk=avoir.pk)

    return render(request, 'fiscal_pt/note_de_credit.html', {
        'page_title': f'Avoir sur {facture.number}',
        'page_subtitle': 'La seule voie legale de correction d\'un document emis',
        'facture': facture,
        'origine': origine,
    })


def facturation_document(invoice):
    """Le document fiscal d'une facture, importe tardivement.

    `facturation` importe `models`, qui importe `saft` : l'importer en
    tete de ce module creerait une boucle a l'initialisation de Django.
    """
    from .facturation import document_pour
    return document_pour(invoice)


@login_required
def note_de_debit(request, pk):
    """Emet la note de debit qui AUGMENTE ce que le client doit.

    POURQUOI CET ECRAN EST PLUS EXIGEANT QUE CELUI DE L'AVOIR

    Un avoir sans precision annule la facture entiere : le raccourci est
    sur, parce que le pire qu'il produise est un credit de trop qu'un
    second document corrige. Une note de debit sans precision n'a, elle,
    aucun defaut raisonnable -- reprendre les lignes de la facture
    reclamerait la meme prestation une seconde fois, et le client
    recevrait un document signe lui demandant le double.

    On exige donc de SAISIR ce qui est facture en plus. C'est plus long,
    et c'est le seul moyen de ne pas se tromper de facon irreversible.
    """
    from apps.sales.models import Invoice

    from .facturation import ConformiteInactive, emettre_une_note_de_debit
    from .forms import LignesDeNoteDeDebitFormSet

    company = _company(request)
    facture = get_object_or_404(Invoice, pk=pk, company=company)
    origine = facturation_document(facture)

    motif = (request.POST.get('motif') or '').strip()
    formset = LignesDeNoteDeDebitFormSet(
        request.POST if request.method == 'POST' else None)

    if request.method == 'POST' and formset.is_valid():
        # Les formulaires VIDES sont ecartes ici, et non dans le modele.
        #
        # L'ecran propose trois lignes ; on en remplit souvent une. Sans
        # ce filtrage, les deux autres partiraient a l'emission comme des
        # lignes a zero euro sans designation -- sur un document que la
        # signature rend definitif.
        lignes = [f.cleaned_data for f in formset.forms if f.cleaned_data]
        try:
            note = emettre_une_note_de_debit(facture, motif, lignes)
        except ConformiteInactive:
            messages.error(
                request,
                'La conformite portugaise n\'est pas activee : il n\'y a pas '
                'de document signe a rectifier.')
            return redirect('sales:invoice_detail', pk=facture.pk)
        except Exception as exc:
            messages.error(request, f'Note de debit non emise : {exc}')
        else:
            messages.success(
                request,
                f'Note de debit {note.numero} emise (ATCUD {note.atcud}).')
            for avertissement in getattr(note, 'avertissements', ()) or ():
                messages.warning(request, avertissement)
            return redirect('fiscal_pt:document_detail', pk=note.pk)

    return render(request, 'fiscal_pt/note_de_debit.html', {
        'page_title': f'Note de debit sur {facture.number}',
        'page_subtitle': 'Reclamer ce qui manquait a une facture deja signee',
        'facture': facture,
        'origine': origine,
        'motif': motif,
        'formset': formset,
    })


# ── Les reçus (table 4.4 du SAF-T) ───────────────────────────────────────────

@login_required
def recus(request):
    liste = (RecuFiscal.objects.filter(company=_company(request))
             .select_related('serie')
             .order_by('-date_document', '-numero_sequentiel')[:200])
    return render(request, 'fiscal_pt/recus.html', {
        'page_title': 'Reçus',
        'page_subtitle': 'Quittances d’encaissement — table 4.4 du SAF-T',
        'recus': liste,
    })


@login_required
def recu_detail(request, pk):
    company = _company(request)
    recu = get_object_or_404(RecuFiscal.objects.select_related('serie'),
                             pk=pk, company=company)
    parametres = ParametresFiscauxPT.de(company)

    return render(request, 'fiscal_pt/recu_detail.html', {
        'page_title': recu.numero,
        'page_subtitle': 'Reçu émis, non modifiable',
        'recu': recu,
        'verifie': recu.verifier(),
        'mentions': recu.mentions_legales(
            parametres.numero_de_certificat or '0'),
        'encaissements': [
            {'montant': paiement.get('montant'),
             'date': paiement.get('date'),
             'libelle': tipos.libelle_de_mecanisme(paiement.get('mecanisme'))}
            for paiement in (recu.paiements or [])
        ],
    })


@login_required
def recu_qr(request, pk):
    """L'image du code QR d'un reçu.

    Un reçu porte un code QR comme une facture : les spécifications de
    l'AT nomment la table 4.4 à propos du champ I1, et la Portaria
    195/2020 impose le code aux « faturas e demais documentos fiscalmente
    relevantes », dont les reçus font partie.
    """
    company = _company(request)
    recu = get_object_or_404(RecuFiscal, pk=pk, company=company)

    try:
        image = qr.image(recu.contenu_qr)
    except qr.ErreurQR as exc:
        raise Http404(str(exc))

    tampon = io.BytesIO()
    image.save(tampon, format='PNG')
    tampon.seek(0)
    return FileResponse(tampon, content_type='image/png',
                        filename=f'qr-recu-{recu.numero_sequentiel}.png')


@login_required
def recu_sur_facture(request, pk):
    """Émet le reçu d'un encaissement sur une facture déjà signée.

    POURQUOI CET ÉCRAN EXISTE À CÔTÉ DE LA FACTURE-REÇU

    La facture-reçu « FR » vaut quittance DE SON TOTAL, et le logiciel
    refuse qu'elle atteste une autre somme. Elle ne couvre donc que la
    facture payée au moment où elle est émise. Un acompte, un règlement
    partiel, un paiement reçu trois semaines plus tard : tout cela passe
    par un reçu séparé, qui est un document à part, dans sa propre série,
    et qui va dans une autre table du SAF-T.

    Le montant proposé est le RESTE À ENCAISSER, et il reste modifiable —
    un acompte est précisément le cas où ce n'est pas le solde.
    """
    from apps.sales.models import Invoice

    from .facturation import (ConformiteInactive, document_pour,
                              emettre_un_recu, reste_a_encaisser, recus_de)
    from .forms import MoyensDePaiementFormSet, RecuForm, moyens_saisis

    company = _company(request)
    facture = get_object_or_404(Invoice, pk=pk, company=company)
    origine = document_pour(facture)
    reste = reste_a_encaisser(facture, origine) if origine else None

    formulaire = RecuForm(request.POST or None, reste=reste)

    # PLUSIEURS MOYENS DE PAIEMENT SUR UN MÊME ENCAISSEMENT.
    #
    # Un acompte réglé moitié en espèces, moitié par carte est une
    # situation ordinaire que le modèle, la règle et le SAF-T acceptaient
    # depuis le début — un `paiements` en liste, un bloc `Payment` par
    # élément. Seul cet écran n'en offrait qu'un.
    moyens = MoyensDePaiementFormSet(request.POST or None,
                                     prefix='moyens')

    if request.method == 'POST' and formulaire.is_valid() and moyens.is_valid():
        quand = formulaire.cleaned_data['date_encaissement']
        try:
            recu = emettre_un_recu(
                facture,
                montant=formulaire.cleaned_data['montant'],
                date_encaissement=quand,
                description=formulaire.cleaned_data.get('description') or '',
                moyens=moyens_saisis(moyens, quand),
            )
        except ConformiteInactive:
            messages.error(
                request,
                'La conformité portugaise n’est pas activée : il n’y a pas '
                'de document signé à quittancer.')
            return redirect('sales:invoice_detail', pk=facture.pk)
        except Exception as exc:
            messages.error(request, f'Reçu non émis : {exc}')
        else:
            messages.success(
                request, f'Reçu {recu.numero} émis (ATCUD {recu.atcud}).')
            for avertissement in getattr(recu, 'avertissements', ()) or ():
                messages.warning(request, avertissement)
            return redirect('fiscal_pt:recu_detail', pk=recu.pk)

    return render(request, 'fiscal_pt/recu.html', {
        'page_title': f'Reçu sur {facture.number}',
        'page_subtitle': 'Quittancer un encaissement sur une facture signée',
        'facture': facture,
        'origine': origine,
        'reste': reste,
        'deja': list(recus_de(facture)) if origine else [],
        'formulaire': formulaire,
        'moyens': moyens,
    })


# ── La liaison avec IT4Billing ───────────────────────────────────────────────

@login_required
def connexion_it4billing(request):
    """L'écran de la liaison : des réglages, et de quoi les éprouver.

    POURQUOI « ENREGISTRER » ET « TESTER » SONT DEUX GESTES

    Enregistrer ne contacte personne. Tester envoie une requête, et sa
    seconde étape envoie un mot de passe — un échec répété peut
    verrouiller le compte IT4Billing. Les fondre en un seul bouton ferait
    partir des tentatives de connexion à chaque correction de virgule.
    """
    company = _company(request)
    connexion = ConnexionIT4Billing.de(company)

    if request.method == 'POST':
        form = ConnexionIT4BillingForm(request.POST, instance=connexion)
        if form.is_valid():
            form.save()
            messages.success(request, 'Liaison IT4Billing enregistrée.')
            return redirect('fiscal_pt:it4billing')
    else:
        form = ConnexionIT4BillingForm(instance=connexion)

    return render(request, 'fiscal_pt/it4billing.html',
                  _contexte_it4billing(connexion, form))


def _contexte_it4billing(connexion, form, etapes=None):
    """Ce que l'écran montre, rassemblé en un seul endroit.

    Les deux vues le composent à l'identique : la seconde ne fait
    qu'ajouter le résultat du test. Dupliquer ce dictionnaire laisserait
    l'une des deux pages perdre un avertissement sans que rien ne le
    signale.
    """
    return {
        'page_title': 'Liaison IT4Billing',
        'page_subtitle': 'Le logiciel de facturation certifie qui emet les '
                         'documents portugais',
        'form': form,
        'connexion': connexion,
        'etapes': etapes,
        'adresse': connexion.adresse,
    }


@login_required
@require_POST
def tester_it4billing(request):
    """Éprouve la liaison, en une ou deux étapes selon la demande.

    EN POST, ET POUR LA MÊME RAISON QUE L'ANNULATION D'UN DOCUMENT : un
    GET qui tenterait une connexion partirait au survol d'un lien, à
    l'indexation ou au passage d'un antivirus. Ici cela consommerait des
    tentatives de connexion sur un compte tiers.
    """
    company = _company(request)
    connexion = ConnexionIT4Billing.de(company)
    avec_identifiants = bool(request.POST.get('avec_identifiants'))

    etapes = it4billing.verifier(
        connexion, connexion.mot_de_passe,
        avec_identifiants=avec_identifiants)

    # On ne retient un verdict que sur les étapes CONCLUANTES. Une étape
    # « non vérifiée » n'est ni un succès ni un échec, et la compter pour
    # un échec afficherait une liaison en défaut alors qu'on a seulement
    # choisi de ne pas envoyer le mot de passe.
    jugees = [e for e in etapes if e['ok'] is not None]
    connexion.derniere_verification = timezone.now()
    connexion.derniere_verification_reussie = (
        all(e['ok'] for e in jugees) if jugees else None)
    connexion.dernier_verdict = '\n'.join(
        f'{e["nom"]} : {"oui" if e["ok"] else ("non" if e["ok"] is False else "non vérifié")} — {e["detail"]}'
        for e in etapes)
    connexion.save(update_fields=['derniere_verification',
                                  'derniere_verification_reussie',
                                  'dernier_verdict', 'modifie_le'])

    if connexion.derniere_verification_reussie:
        messages.success(request, 'IT4Billing répond comme attendu.')
    else:
        messages.warning(request, 'La vérification n’a pas abouti : le '
                                  'détail figure sur cette page.')

    return render(request, 'fiscal_pt/it4billing.html',
                  _contexte_it4billing(
                      connexion, ConnexionIT4BillingForm(instance=connexion),
                      etapes=etapes))


# ── L'import d'un SAF-T produit ailleurs ─────────────────────────────────────

@login_required
def import_saft(request):
    """Ramener dans Orion ce qu'un autre logiciel a émis.

    POURQUOI IL N'Y A PAS D'APERÇU AVANT CONFIRMATION

    L'import est idempotent et n'écrase jamais rien : redéposer le même
    fichier n'ajoute que ce qui manquait. Un aperçu obligerait à garder le
    fichier entre deux requêtes pour un gain nul, et ferait croire que le
    geste est risqué alors qu'il ne l'est pas. Le compte rendu dit après
    coup exactement ce qui est entré, ce qui était déjà là, et ce qui a
    été écarté.
    """
    company = _company(request)
    rapport = None

    if request.method == 'POST':
        form = ImportSAFTForm(request.POST, request.FILES)
        if form.is_valid():
            depose = form.cleaned_data['fichier']
            try:
                rapport = saft_import.importer(
                    company, depose.read(), depose.name,
                    utilisateur=request.user)
            except saft_import.ErreurImport as exc:
                # L'ERREUR EST POSÉE SUR LE CHAMP, pas en bandeau : elle
                # parle du fichier déposé, et c'est à côté de lui qu'on la
                # cherche.
                form.add_error('fichier', str(exc))
            else:
                messages.success(
                    request,
                    f'{rapport.documents_crees} document(s) importé(s), '
                    f'{rapport.documents_deja_connus} déjà connu(s).')
    else:
        form = ImportSAFTForm()

    importes = DocumentImporte.objects.filter(company=company)
    comptes = importes.exclude(etat__in=ETATS_SANS_MONTANT).aggregate(
        base=Sum('total_base'), tva=Sum('total_tva'), ttc=Sum('total_ttc'))

    return render(request, 'fiscal_pt/import_saft.html', {
        'page_title': 'Import SAF-T',
        'page_subtitle': 'Ramener dans Orion les documents emis par un '
                         'autre logiciel',
        'form': form,
        'rapport': rapport,
        'imports': ImportSAFT.objects.filter(company=company)[:10],
        'derniers': importes.select_related('import_saft')[:25],
        'nombre': importes.count(),
        'nombre_annules': importes.filter(
            etat__in=ETATS_SANS_MONTANT).count(),
        'totaux': comptes,
    })


@login_required
def document_importe_detail(request, pk):
    """Le détail d'un document venu d'ailleurs, ses lignes comprises.

    EN LECTURE SEULE, et il n'y a pas d'écran pour le modifier : un
    document fiscal émis ne change plus, et celui-ci a été émis par un
    autre logiciel, qui l'a déjà déclaré à l'AT. Le corriger ici ne
    corrigerait rien là-bas — cela ne ferait que faire diverger les deux.
    """
    company = _company(request)
    document = get_object_or_404(DocumentImporte, pk=pk, company=company)
    return render(request, 'fiscal_pt/document_importe.html', {
        'page_title': document.numero,
        'document': document,
    })
