"""apps/fiscal_pt/saft_import.py — Lire le SAF-T d'un AUTRE logiciel.

À QUOI ÇA SERT

IT4Billing émet les documents portugais, parce qu'il est certifié et
qu'Orion ne l'est pas encore (le numéro de l'AT reste à obtenir). Ces
documents n'existent donc nulle part dans l'ERP : le chiffre d'affaires
affiché ignore tout ce qui a été facturé ailleurs, et rien n'est rattaché
aux chantiers.

Le SAF-T est le seul format que les deux logiciels partagent déjà. Il va
dans UN SEUL SENS — c'est un fichier de déclaration, produit par le
logiciel de facturation, pas un format d'échange. On ne fait donc pas
émettre une facture en donnant un SAF-T ; on ramène ce qui a été émis.

CE QUE CE MODULE NE FAIT PAS, ET C'EST LE POINT LE PLUS IMPORTANT

Il **n'écrit jamais dans `DocumentFiscal`**. Ce modèle signe, chaîne et
numérote les documents qu'Orion ÉMET, et `export.rassembler` le relit pour
composer le SAF-T qu'Orion remet à l'AT. Y verser des documents venus d'un
autre logiciel aurait deux conséquences, toutes deux graves :

  - Orion redéclarerait à l'AT des documents qu'il n'a pas émis, déjà
    déclarés par IT4Billing ;
  - la chaîne de signatures serait rompue, puisque ces documents portent
    la signature d'une autre clé.

Les documents importés vivent donc dans `DocumentImporte`, que rien dans
la chaîne d'émission ne lit. Un test le vérifie en produisant un export
après un import.

LE FICHIER VIENT DE L'EXTÉRIEUR, ET IL EST TRAITÉ COMME TEL

`xml.etree.ElementTree` n'étend pas les entités externes, mais il reste
vulnérable à l'expansion d'entités internes — « billion laughs » : une
poignée d'octets qui se déplient en gigaoctets et épuisent la mémoire du
serveur. `defusedxml` n'est pas installé ici, donc la garde est explicite :
toute déclaration `DOCTYPE` ou `ENTITY` fait refuser le fichier avant
l'analyse, et la taille est plafonnée.
"""

import re
from datetime import date
from decimal import Decimal, InvalidOperation
from xml.etree import ElementTree

from .saft import ESPACE_DE_NOMS, ETATS_HORS_TOTAUX

#: Au-delà, on refuse sans lire. Un SAF-T de facturation d'une PME pèse
#: quelques mégaoctets ; trente-deux laissent une marge confortable tout
#: en bornant ce qu'un fichier hostile peut faire allouer.
LIMITE_OCTETS = 32 * 1024 * 1024

#: Ce qui n'a rien à faire dans un SAF-T et sert aux attaques par
#: expansion. On cherche dans le PROLOGUE seulement : « <!ENTITY » ne peut
#: apparaître que dans une DTD, et chercher dans tout le fichier ferait
#: refuser un document dont une description contient ce texte.
MOTIF_DANGEREUX = re.compile(rb'<!(?:DOCTYPE|ENTITY)\b', re.I)
TAILLE_DU_PROLOGUE = 8192

ZERO = Decimal('0.00')


class ErreurImport(Exception):
    """Ce qui empêche de lire le fichier, dit en termes exploitables."""


def _etiquette(nom):
    return f'{{{ESPACE_DE_NOMS}}}{nom}'


def _texte(element, nom, defaut=''):
    if element is None:
        return defaut
    trouve = element.find(_etiquette(nom))
    if trouve is None or trouve.text is None:
        return defaut
    return trouve.text.strip()


def _montant(element, nom):
    """Un montant du fichier, ou zéro.

    On ne lève PAS sur un montant illisible : un document isolé mal formé
    ne doit pas faire perdre les quatre-vingt-dix-neuf autres. L'anomalie
    est relevée et remonte à l'écran.
    """
    brut = _texte(element, nom)
    if not brut:
        return ZERO
    try:
        return Decimal(brut)
    except InvalidOperation:
        raise ErreurImport(f'« {nom} » vaut « {brut} », qui n’est pas un '
                           'montant.')


def _date(brut, nom):
    if not brut:
        return None
    try:
        return date.fromisoformat(brut[:10])
    except ValueError:
        raise ErreurImport(f'« {nom} » vaut « {brut} », qui n’est pas une '
                           'date au format AAAA-MM-JJ.')


def _verifier_l_innocuite(contenu):
    if len(contenu) > LIMITE_OCTETS:
        raise ErreurImport(
            f'Le fichier pèse {len(contenu) // (1024 * 1024)} Mo, au-delà de '
            f'{LIMITE_OCTETS // (1024 * 1024)} Mo. Un SAF-T de facturation '
            'n’atteint pas cette taille : vérifiez qu’il s’agit bien du bon '
            'fichier.')
    if MOTIF_DANGEREUX.search(contenu[:TAILLE_DU_PROLOGUE]):
        raise ErreurImport(
            'Le fichier déclare une DTD ou des entités XML. Un SAF-T n’en '
            'comporte pas, et c’est le moyen habituel de faire épuiser la '
            'mémoire d’un serveur par un fichier de quelques kilo-octets. '
            'Il est refusé sans être lu.')


def _client(racine):
    """Les clients du référentiel, indexés par `CustomerID`.

    Les documents ne portent que l'identifiant ; le nom et le NIF sont
    dans `MasterFiles`. Sans cette table, chaque document importé
    n'afficherait qu'un code de client, et le rattachement serait à faire
    à la main.
    """
    table = {}
    referentiels = racine.find(_etiquette('MasterFiles'))
    if referentiels is None:
        return table
    for client in referentiels.findall(_etiquette('Customer')):
        identifiant = _texte(client, 'CustomerID')
        if identifiant:
            table[identifiant] = {
                'nom': _texte(client, 'CompanyName'),
                'nif': _texte(client, 'CustomerTaxID'),
            }
    return table


def _lignes(document):
    lignes = []
    for ligne in document.findall(_etiquette('Line')):
        taxe = ligne.find(_etiquette('Tax'))
        # LE SENS DU MONTANT EST PORTÉ PAR LE NOM DE L'ÉLÉMENT, et un seul
        # des deux est présent. Une note de crédit porte au débit ce qu'une
        # facture porte au crédit ; lire « CreditAmount » seul rendrait
        # toutes les notes de crédit à zéro.
        credit = _montant(ligne, 'CreditAmount')
        debit = _montant(ligne, 'DebitAmount')
        lignes.append({
            'numero': _texte(ligne, 'LineNumber'),
            'code_produit': _texte(ligne, 'ProductCode'),
            'description': (_texte(ligne, 'Description')
                            or _texte(ligne, 'ProductDescription')),
            'quantite': _texte(ligne, 'Quantity'),
            'prix_unitaire': _texte(ligne, 'UnitPrice'),
            'montant': str(credit if credit else -debit),
            'code_taux': _texte(taxe, 'TaxCode'),
            'pourcentage_taux': _texte(taxe, 'TaxPercentage'),
            'motif_exoneration': _texte(ligne, 'TaxExemptionReason'),
        })
    return lignes


def _documents(racine, clients, anomalies):
    """La table 4.1 : les documents de vente."""
    documents = []
    chemin = (f'{_etiquette("SourceDocuments")}/'
              f'{_etiquette("SalesInvoices")}')
    table = racine.find(chemin)
    if table is None:
        return documents

    for document in table.findall(_etiquette('Invoice')):
        numero = _texte(document, 'InvoiceNo')
        if not numero:
            anomalies.append('Un document sans « InvoiceNo » a été ignoré : '
                             'rien ne permettrait de le reconnaître lors '
                             'd’un second import.')
            continue
        etat = document.find(_etiquette('DocumentStatus'))
        totaux = document.find(_etiquette('DocumentTotals'))
        identifiant = _texte(document, 'CustomerID')
        connu = clients.get(identifiant, {})
        try:
            documents.append({
                'numero': numero,
                'type_document': _texte(document, 'InvoiceType'),
                'atcud': _texte(document, 'ATCUD'),
                'empreinte': _texte(document, 'Hash'),
                'date_document': _date(_texte(document, 'InvoiceDate'),
                                       'InvoiceDate'),
                'etat': _texte(etat, 'InvoiceStatus', 'N'),
                'client_identifiant': identifiant,
                'client_nom': connu.get('nom', ''),
                'client_nif': connu.get('nif', ''),
                'total_tva': _montant(totaux, 'TaxPayable'),
                'total_base': _montant(totaux, 'NetTotal'),
                'total_ttc': _montant(totaux, 'GrossTotal'),
                'lignes': _lignes(document),
            })
        except ErreurImport as exc:
            anomalies.append(f'Document « {numero} » ignoré : {exc}')
    return documents


def _recus(racine, clients, anomalies):
    """La table 4.4 : les reçus.

    ELLE N'EST PAS LA TABLE 4.1 SOUS D'AUTRES NOMS. Son numéro s'appelle
    `PaymentRefNo`, son état `PaymentStatus`, sa date `TransactionDate`.
    Réemployer les noms de la facture donnerait une table vide — sans la
    moindre erreur, puisque `find` rend simplement `None`.
    """
    recus = []
    chemin = f'{_etiquette("SourceDocuments")}/{_etiquette("Payments")}'
    table = racine.find(chemin)
    if table is None:
        return recus

    for recu in table.findall(_etiquette('Payment')):
        numero = _texte(recu, 'PaymentRefNo')
        if not numero:
            anomalies.append('Un reçu sans « PaymentRefNo » a été ignoré.')
            continue
        etat = recu.find(_etiquette('DocumentStatus'))
        totaux = recu.find(_etiquette('DocumentTotals'))
        identifiant = _texte(recu, 'CustomerID')
        connu = clients.get(identifiant, {})
        try:
            recus.append({
                'numero': numero,
                'type_document': _texte(recu, 'PaymentType') or 'RG',
                'atcud': _texte(recu, 'ATCUD'),
                'empreinte': '',
                'date_document': _date(_texte(recu, 'TransactionDate'),
                                       'TransactionDate'),
                'etat': _texte(etat, 'PaymentStatus', 'N'),
                'client_identifiant': identifiant,
                'client_nom': connu.get('nom', ''),
                'client_nif': connu.get('nif', ''),
                'total_tva': _montant(totaux, 'TaxPayable'),
                'total_base': _montant(totaux, 'NetTotal'),
                'total_ttc': _montant(totaux, 'GrossTotal'),
                'lignes': [],
            })
        except ErreurImport as exc:
            anomalies.append(f'Reçu « {numero} » ignoré : {exc}')
    return recus


def lire(contenu):
    """Le contenu d'un SAF-T, rendu en structures Python.

    Rend un dictionnaire : `entete`, `documents`, `recus`, `anomalies`.
    Les anomalies ne sont pas des erreurs — ce sont les lignes qu'on a
    choisi d'écarter en continuant, et l'écran les montre pour qu'on sache
    ce qui n'est PAS entré.
    """
    _verifier_l_innocuite(contenu)
    try:
        racine = ElementTree.fromstring(contenu)
    except ElementTree.ParseError as exc:
        raise ErreurImport(
            f'Le fichier n’est pas du XML lisible ({exc}). Un SAF-T exporté '
            'puis ouvert dans un tableur est souvent réenregistré dans un '
            'autre format.')

    if not racine.tag.startswith(f'{{{ESPACE_DE_NOMS}}}'):
        raise ErreurImport(
            'Ce fichier n’est pas un SAF-T (PT) version 1.04_01 : son espace '
            f'de noms est « {racine.tag.split("}")[0].lstrip("{")} ». Un '
            'SAF-T d’un autre pays ou d’une autre version n’a ni les mêmes '
            'éléments ni les mêmes règles.')

    entete_xml = racine.find(_etiquette('Header'))
    if entete_xml is None:
        raise ErreurImport('Le fichier n’a pas d’en-tête : impossible de '
                           'savoir de quelle entreprise il parle.')

    anomalies = []
    clients = _client(racine)
    entete = {
        'nif': _texte(entete_xml, 'TaxRegistrationNumber'),
        'nom': _texte(entete_xml, 'CompanyName'),
        'debut': _date(_texte(entete_xml, 'StartDate'), 'StartDate'),
        'fin': _date(_texte(entete_xml, 'EndDate'), 'EndDate'),
        'logiciel': _texte(entete_xml, 'ProductID'),
        'version': _texte(entete_xml, 'ProductVersion'),
        'base_comptable': _texte(entete_xml, 'TaxAccountingBasis'),
    }
    if not entete['nif']:
        raise ErreurImport(
            'L’en-tête ne porte pas de NIF (« TaxRegistrationNumber »). Sans '
            'lui, rien ne garantit que ce fichier concerne votre entreprise.')

    return {
        'entete': entete,
        'documents': _documents(racine, clients, anomalies),
        'recus': _recus(racine, clients, anomalies),
        'anomalies': anomalies,
    }


def compte_dans_les_totaux(etat):
    """Un document annulé reste au fichier, mais son montant ne compte plus.

    Portaria n.º 302/2016 : `NumberOfEntries` compte les états « A » et
    « F », `TotalDebit` et `TotalCredit` les excluent. Les deux règles
    portent sur les MÊMES documents, et c'est voulu — un document annulé
    prouve qu'aucun numéro ne manque dans la série.

    On applique ici la même règle au chiffre d'affaires importé : sans
    elle, une facture annulée gonflerait le total d'Orion alors qu'elle ne
    gonfle pas celui que l'AT a reçu.
    """
    return etat not in ETATS_HORS_TOTAUX


def importer(company, contenu, nom_du_fichier, utilisateur=None):
    """Lit le fichier et range ce qu'il contient. Idempotent.

    LA GARDE DU NIF EST LA PLUS IMPORTANTE DE CETTE FONCTION

    Un SAF-T ne dit pas « je suis le vôtre ». Rien, dans un fichier
    déposé, ne distingue l'export de votre compte IT4Billing de celui
    d'une autre entreprise — un fichier reçu par courriel, un fichier de
    démonstration, l'export d'un confrère. Sans ce contrôle, un dépôt
    malheureux verserait le chiffre d'affaires de quelqu'un d'autre dans
    vos tableaux de bord, et plus rien ensuite ne dirait d'où il vient.

    POURQUOI L'IMPORT EST IDEMPOTENT

    Les périodes d'un SAF-T se chevauchent : on exporte volontiers
    « depuis le début de l'année ». Sans unicité sur le numéro, le dépôt
    de février redoublerait tout janvier. On compte donc séparément ce qui
    est créé et ce qui était déjà connu, et l'écran montre les deux — un
    fichier qui n'apporte rien est une information, pas un silence.
    """
    from django.db import transaction

    from .models import DocumentImporte, ImportSAFT, ParametresFiscauxPT

    lecture = lire(contenu)
    entete = lecture['entete']

    attendu = (ParametresFiscauxPT.de(company).nif or '').strip()
    if not attendu:
        raise ErreurImport(
            'Le NIF de votre entreprise n’est pas renseigné. Sans lui, rien '
            'ne permet de vérifier que ce fichier vous concerne. '
            'Renseignez-le dans Conformité Portugal → Paramètres.')
    if entete['nif'] != attendu:
        raise ErreurImport(
            f'Ce fichier déclare le NIF {entete["nif"]} '
            f'({entete["nom"] or "entreprise inconnue"}), et votre entreprise '
            f'porte le NIF {attendu}. Rien n’a été importé : les documents '
            'd’une autre entreprise fausseraient durablement vos totaux.')

    crees = 0
    deja = 0
    with transaction.atomic():
        trace = ImportSAFT.objects.create(
            company=company, nom_du_fichier=nom_du_fichier[:255],
            nif_du_fichier=entete['nif'], logiciel=entete['logiciel'][:120],
            periode_debut=entete['debut'], periode_fin=entete['fin'],
            anomalies=lecture['anomalies'], importe_par=utilisateur)

        for donnees in lecture['documents'] + lecture['recus']:
            _, cree = DocumentImporte.objects.get_or_create(
                company=company, numero=donnees['numero'],
                defaults={
                    'import_saft': trace,
                    'type_document': (donnees['type_document'] or '')[:10],
                    'date_document': donnees['date_document'],
                    'etat': (donnees['etat'] or 'N')[:1],
                    'atcud': (donnees['atcud'] or '')[:70],
                    'empreinte': (donnees['empreinte'] or '')[:200],
                    'client_identifiant': (
                        donnees['client_identifiant'] or '')[:60],
                    'client_nom': (donnees['client_nom'] or '')[:200],
                    'client_nif': (donnees['client_nif'] or '')[:20],
                    'total_base': donnees['total_base'],
                    'total_tva': donnees['total_tva'],
                    'total_ttc': donnees['total_ttc'],
                    'lignes': donnees['lignes'],
                })
            if cree:
                crees += 1
            else:
                # ON NE MET PAS À JOUR L'EXISTANT, ET C'EST VOULU. Un
                # document fiscal émis ne change plus ; s'il diffère de ce
                # qui est en base, ce n'est pas une mise à jour qu'il faut,
                # c'est une anomalie qu'il faut voir.
                deja += 1

        trace.documents_crees = crees
        trace.documents_deja_connus = deja
        trace.save(update_fields=['documents_crees', 'documents_deja_connus'])

    return trace
