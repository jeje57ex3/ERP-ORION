# -*- coding: utf-8 -*-
"""Ramener dans Orion les documents émis par un AUTRE logiciel.

POURQUOI CET ÉCRAN EXISTE

IT4Billing émet les documents portugais, parce qu'il est certifié et
qu'Orion ne l'est pas encore. Ces documents n'existent donc nulle part
dans l'ERP : le chiffre d'affaires affiché ignore tout ce qui a été
facturé ailleurs, et rien n'est rattaché aux chantiers.

Le SAF-T est le seul format que les deux logiciels partagent déjà. Il va
dans UN SEUL SENS — c'est un fichier de déclaration, produit par le
logiciel de facturation. On ne fait pas émettre une facture en déposant un
SAF-T ; on ramène ce qui a été émis.

LA GARANTIE CENTRALE, ET LE TEST QUI LA TIENT

Les documents importés ne doivent JAMAIS entrer dans `DocumentFiscal` ni
ressortir dans l'export SAF-T d'Orion. Deux conséquences sinon, graves
toutes les deux : Orion redéclarerait à l'AT des documents qu'il n'a pas
émis et qu'IT4Billing a déjà déclarés, et la chaîne de signatures serait
rompue, ces documents portant la signature d'une autre clé.

`test_un_document_importe_ne_ressort_jamais_dans_l_export` compose un
vrai export après un import et vérifie que le fichier n'en porte pas
trace. C'est le test à ne jamais supprimer de ce fichier.

LE FICHIER VIENT DE L'EXTÉRIEUR

Un SAF-T déposé est une entrée hostile comme une autre. Deux tests
portent là-dessus : le refus des déclarations d'entités — « billion
laughs », quelques kilo-octets qui se déplient en gigaoctets — et le
contrôle du NIF, sans lequel un dépôt malheureux verserait le chiffre
d'affaires d'une autre entreprise dans vos tableaux.
"""
from datetime import date
from decimal import Decimal

import pytest

from apps.core.models import Company
from apps.fiscal_pt import saft_import
from apps.fiscal_pt.models import (DocumentFiscal, DocumentImporte,
                                   ImportSAFT, ParametresFiscauxPT)

pytestmark = pytest.mark.django_db

ESPACE = 'urn:OECD:StandardAuditFile-Tax:PT_1.04_01'

#: Un NIF portugais valide. Le chiffre de contrôle est calculé : `clean()`
#: refuse un numéro mal formé, et un numéro inventé ferait échouer la
#: fixture pour une raison sans rapport avec ce qui est mesuré.
def _nif(base='50000000'):
    total = sum(int(c) * (9 - i) for i, c in enumerate(base))
    controle = 11 - (total % 11)
    return base + str(0 if controle >= 10 else controle)


NIF = _nif()
NIF_AUTRE = _nif('50000001')


def _facture(numero='FT A/1', type_document='FT', etat='N',
             date_document='2026-11-04', credit='100.00', tva='23.00',
             ttc='123.00', client='C1'):
    return f"""
  <Invoice>
    <InvoiceNo>{numero}</InvoiceNo>
    <ATCUD>CSDF7T5H-1</ATCUD>
    <DocumentStatus>
      <InvoiceStatus>{etat}</InvoiceStatus>
      <InvoiceStatusDate>{date_document}T10:00:00</InvoiceStatusDate>
      <SourceID>1</SourceID>
      <SourceBilling>P</SourceBilling>
    </DocumentStatus>
    <Hash>abcdEFGH1234</Hash>
    <HashControl>1</HashControl>
    <InvoiceDate>{date_document}</InvoiceDate>
    <InvoiceType>{type_document}</InvoiceType>
    <SourceID>1</SourceID>
    <SystemEntryDate>{date_document}T10:00:00</SystemEntryDate>
    <CustomerID>{client}</CustomerID>
    <Line>
      <LineNumber>1</LineNumber>
      <ProductCode>SRV01</ProductCode>
      <ProductDescription>Instalacao eletrica</ProductDescription>
      <Quantity>1.0000</Quantity>
      <UnitOfMeasure>UN</UnitOfMeasure>
      <UnitPrice>{credit}</UnitPrice>
      <TaxPointDate>{date_document}</TaxPointDate>
      <Description>Instalacao eletrica</Description>
      <CreditAmount>{credit}</CreditAmount>
      <Tax>
        <TaxType>IVA</TaxType>
        <TaxCountryRegion>PT</TaxCountryRegion>
        <TaxCode>NOR</TaxCode>
        <TaxPercentage>23.00</TaxPercentage>
      </Tax>
    </Line>
    <DocumentTotals>
      <TaxPayable>{tva}</TaxPayable>
      <NetTotal>{credit}</NetTotal>
      <GrossTotal>{ttc}</GrossTotal>
    </DocumentTotals>
  </Invoice>"""


def _avoir(numero='NC A/1', debit='40.00'):
    """Une note de crédit : son montant est au DÉBIT, pas au crédit."""
    return f"""
  <Invoice>
    <InvoiceNo>{numero}</InvoiceNo>
    <DocumentStatus><InvoiceStatus>N</InvoiceStatus></DocumentStatus>
    <InvoiceDate>2026-11-10</InvoiceDate>
    <InvoiceType>NC</InvoiceType>
    <CustomerID>C1</CustomerID>
    <Line>
      <LineNumber>1</LineNumber>
      <ProductDescription>Remise</ProductDescription>
      <Quantity>1.0000</Quantity>
      <UnitPrice>{debit}</UnitPrice>
      <Description>Remise</Description>
      <DebitAmount>{debit}</DebitAmount>
      <Tax><TaxType>IVA</TaxType><TaxCountryRegion>PT</TaxCountryRegion>
           <TaxCode>NOR</TaxCode><TaxPercentage>23.00</TaxPercentage></Tax>
    </Line>
    <DocumentTotals><TaxPayable>9.20</TaxPayable><NetTotal>{debit}</NetTotal>
                    <GrossTotal>49.20</GrossTotal></DocumentTotals>
  </Invoice>"""


def _recu(numero='RG A/1'):
    """Table 4.4. Ses noms d'éléments ne sont PAS ceux d'une facture."""
    return f"""
  <Payment>
    <PaymentRefNo>{numero}</PaymentRefNo>
    <ATCUD>XYZ-1</ATCUD>
    <TransactionDate>2026-11-12</TransactionDate>
    <PaymentType>RG</PaymentType>
    <DocumentStatus><PaymentStatus>N</PaymentStatus></DocumentStatus>
    <CustomerID>C1</CustomerID>
    <Line>
      <LineNumber>1</LineNumber>
      <SourceDocumentID><OriginatingON>FT A/1</OriginatingON>
                        <InvoiceDate>2026-11-04</InvoiceDate></SourceDocumentID>
      <CreditAmount>123.00</CreditAmount>
    </Line>
    <DocumentTotals><TaxPayable>23.00</TaxPayable><NetTotal>100.00</NetTotal>
                    <GrossTotal>123.00</GrossTotal></DocumentTotals>
  </Payment>"""


def fichier(documents=None, recus=None, nif=NIF, espace=ESPACE,
            nom_client='Camara de Lagos', nif_client='999999990'):
    """Un SAF-T (PT) complet, bâti avec les noms d'éléments du schéma."""
    documents = _facture() if documents is None else documents
    recus = _recu() if recus is None else recus
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<AuditFile xmlns="{espace}">
  <Header>
    <AuditFileVersion>1.04_01</AuditFileVersion>
    <CompanyID>{nif}</CompanyID>
    <TaxRegistrationNumber>{nif}</TaxRegistrationNumber>
    <TaxAccountingBasis>F</TaxAccountingBasis>
    <CompanyName>Sparkling Peace Lda</CompanyName>
    <FiscalYear>2026</FiscalYear>
    <StartDate>2026-01-01</StartDate>
    <EndDate>2026-12-31</EndDate>
    <CurrencyCode>EUR</CurrencyCode>
    <DateCreated>2026-12-14</DateCreated>
    <TaxEntity>Global</TaxEntity>
    <ProductCompanyTaxID>500000000</ProductCompanyTaxID>
    <SoftwareCertificateNumber>1234</SoftwareCertificateNumber>
    <ProductID>IT4Billing/IT4Billing</ProductID>
    <ProductVersion>3.2</ProductVersion>
  </Header>
  <MasterFiles>
    <Customer>
      <CustomerID>C1</CustomerID>
      <AccountID>Desconhecido</AccountID>
      <CustomerTaxID>{nif_client}</CustomerTaxID>
      <CompanyName>{nom_client}</CompanyName>
    </Customer>
  </MasterFiles>
  <SourceDocuments>
    <SalesInvoices>
      <NumberOfEntries>1</NumberOfEntries>
      <TotalDebit>0.00</TotalDebit>
      <TotalCredit>100.00</TotalCredit>{documents}
    </SalesInvoices>
    <Payments>
      <NumberOfEntries>1</NumberOfEntries>
      <TotalDebit>0.00</TotalDebit>
      <TotalCredit>100.00</TotalCredit>{recus}
    </Payments>
  </SourceDocuments>
</AuditFile>""".encode('utf-8')


@pytest.fixture
def entreprise():
    societe = Company.objects.create(name='Sparkling Peace', slug='sp-saft')
    parametres = ParametresFiscauxPT.de(societe)
    parametres.nif = NIF
    parametres.save()
    return societe


def _document_emis_par_orion(entreprise):
    """Une vraie facture d'Orion : clé, série, signature, chaînage."""
    from apps.fiscal_pt.models import CleDeSignature, SerieFiscale

    cle = CleDeSignature.creer(entreprise)
    serie = SerieFiscale.objects.create(
        company=entreprise, type_document='FT', nom='ORION',
        code_de_validation='CSDF7T5H', cle=cle)
    return DocumentFiscal.emettre(
        serie=serie, date_document=date(2026, 3, 7),
        lignes=[{'description': 'Servico', 'taux': Decimal('23'),
                 'base': Decimal('100.00'), 'tva': Decimal('23.00'),
                 'quantite': Decimal('1'),
                 'prix_unitaire': Decimal('100.00')}],
        nif_emetteur=NIF)


@pytest.fixture
def chiffrement(settings):
    """`CleDeSignature.creer` chiffre la clé privée avec la clé Fernet."""
    from cryptography.fernet import Fernet

    settings.ORION_SECRET_ENCRYPTION_KEY = Fernet.generate_key().decode()


@pytest.fixture
def navigateur(client, django_user_model, entreprise, monkeypatch):
    utilisateur = django_user_model.objects.create_user(
        username='pedro-saft', password='mot-de-passe-de-test', is_staff=True)
    client.force_login(utilisateur)
    from apps.fiscal_pt import views
    monkeypatch.setattr(views, '_company', lambda request: entreprise)
    return client


def _deposer(navigateur, contenu, nom='saft.xml'):
    from django.core.files.uploadedfile import SimpleUploadedFile
    from django.urls import reverse

    return navigateur.post(
        reverse('fiscal_pt:import_saft'),
        {'fichier': SimpleUploadedFile(nom, contenu,
                                       content_type='text/xml')})


# ── 1. La garantie centrale ──────────────────────────────────────────────────

def test_un_document_importe_ne_ressort_jamais_dans_l_export(entreprise,
                                                             chiffrement):
    """LE TEST À NE JAMAIS SUPPRIMER DE CE FICHIER.

    Si les documents importés entraient dans `DocumentFiscal`, Orion
    redéclarerait à l'AT des documents qu'il n'a pas émis et
    qu'IT4Billing a déjà déclarés — et la chaîne de signatures serait
    rompue, ces documents portant la signature d'une autre clé.

    On ne se contente pas de vérifier la table : on compose un VRAI
    export et on cherche le numéro dedans.
    """
    from apps.fiscal_pt import export

    # UN DOCUMENT ÉMIS PAR ORION, POUR QUE L'ABSENCE DES AUTRES SIGNIFIE
    # QUELQUE CHOSE. Sans lui, un export vide — pour n'importe quelle
    # raison — ferait passer ce test sans rien prouver. C'est la forme de
    # test vide la plus facile à écrire sans s'en rendre compte.
    propre = _document_emis_par_orion(entreprise)

    saft_import.importer(entreprise, fichier(), 'saft.xml')
    assert DocumentImporte.objects.filter(company=entreprise).exists()
    assert DocumentFiscal.objects.filter(company=entreprise).count() == 1, (
        'les documents importés ne doivent pas entrer dans DocumentFiscal')

    produit = export.composer(entreprise, date(2026, 1, 1),
                              date(2026, 12, 31)).decode('utf-8')

    assert propre.numero in produit, (
        'garde-fou : si l export ne porte meme pas le document d Orion, '
        'l absence des documents importes ne prouve rien')
    assert 'FT A/1' not in produit
    assert 'RG A/1' not in produit


# ── 2. La garde du NIF ───────────────────────────────────────────────────────

def test_un_fichier_d_une_autre_entreprise_est_refuse(entreprise):
    """Rien, dans un SAF-T déposé, ne dit « je suis le vôtre ».

    Sans ce contrôle, un fichier reçu par courriel ou un export de
    démonstration verserait le chiffre d'affaires de quelqu'un d'autre
    dans les tableaux de bord — et plus rien ensuite ne dirait d'où il
    vient.
    """
    with pytest.raises(saft_import.ErreurImport) as refus:
        saft_import.importer(entreprise, fichier(nif=NIF_AUTRE), 'autre.xml')

    assert NIF_AUTRE in str(refus.value)
    assert DocumentImporte.objects.count() == 0
    assert ImportSAFT.objects.count() == 0, (
        'un refus ne doit pas laisser de trace d import partielle')


def test_sans_nif_d_entreprise_l_import_explique_quoi_faire(db):
    """Refuser sans dire où renseigner le NIF laisserait sans issue."""
    societe = Company.objects.create(name='Sans NIF', slug='sans-nif-saft')

    with pytest.raises(saft_import.ErreurImport) as refus:
        saft_import.importer(societe, fichier(), 'saft.xml')

    assert 'Paramètres' in str(refus.value)


# ── 3. Le fichier comme entrée hostile ───────────────────────────────────────

def test_une_declaration_d_entites_est_refusee_sans_analyse():
    """« Billion laughs » : quelques kilo-octets, des gigaoctets de mémoire.

    `xml.etree` n'étend pas les entités EXTERNES, mais il déplie les
    internes. `defusedxml` n'est pas installé ici, donc la garde est
    explicite — et elle agit AVANT l'analyse, pas pendant.
    """
    bombe = (b'<?xml version="1.0"?>\n<!DOCTYPE lolz [\n'
             b'<!ENTITY lol "lol">\n'
             b'<!ENTITY lol2 "&lol;&lol;&lol;&lol;&lol;">\n]>\n'
             b'<AuditFile xmlns="' + ESPACE.encode() + b'">&lol2;</AuditFile>')

    with pytest.raises(saft_import.ErreurImport) as refus:
        saft_import.lire(bombe)

    assert 'entités' in str(refus.value) or 'DTD' in str(refus.value)


def test_un_fichier_trop_gros_est_refuse_sans_etre_lu():
    enorme = b'x' * (saft_import.LIMITE_OCTETS + 1)

    with pytest.raises(saft_import.ErreurImport) as refus:
        saft_import.lire(enorme)

    assert 'Mo' in str(refus.value)


def test_un_saft_d_un_autre_pays_est_refuse():
    """Un SAF-T angolais ou luxembourgeois n'a ni les mêmes éléments ni
    les mêmes règles : l'analyser produirait des documents vides."""
    with pytest.raises(saft_import.ErreurImport) as refus:
        saft_import.lire(fichier(espace='urn:OECD:StandardAuditFile-Tax:AO_1.01_01'))

    assert 'SAF-T (PT)' in str(refus.value)


def test_un_fichier_illisible_le_dit_en_clair():
    with pytest.raises(saft_import.ErreurImport) as refus:
        saft_import.lire(b'Numero;Date;Total\nFT 1;2026-11-04;123,00\n')

    assert 'XML' in str(refus.value)


# ── 4. Ce que la lecture retient ─────────────────────────────────────────────

def test_le_client_est_resolu_depuis_le_referentiel(entreprise):
    """Les documents ne portent qu'un CODE client ; le nom et le NIF sont
    dans `MasterFiles`. Sans cette jointure, chaque document importé
    n'afficherait qu'un code, et le rattachement serait à faire à la
    main."""
    saft_import.importer(entreprise, fichier(nom_client='Camara de Lagos',
                                             nif_client='501442600'),
                         'saft.xml')

    document = DocumentImporte.objects.get(numero='FT A/1')
    assert document.client_nom == 'Camara de Lagos'
    assert document.client_nif == '501442600'


def test_les_recus_sont_lus_malgre_leurs_noms_differents(entreprise):
    """LA TABLE 4.4 N'EST PAS LA 4.1 SOUS D'AUTRES NOMS.

    Son numéro s'appelle `PaymentRefNo`, son état `PaymentStatus`, sa date
    `TransactionDate`. Réemployer les noms de la facture donnerait une
    table vide — SANS LA MOINDRE ERREUR, puisque `find` rend simplement
    `None`. C'est le genre de défaut qui ne se voit qu'au comptage.
    """
    saft_import.importer(entreprise, fichier(), 'saft.xml')

    recu = DocumentImporte.objects.get(numero='RG A/1')
    assert recu.date_document == date(2026, 11, 12)
    assert recu.total_ttc == Decimal('123.00')


def test_une_note_de_credit_lit_son_montant_au_debit(entreprise):
    """Le sens est porté par le NOM de l'élément, et un seul des deux est
    présent. Lire « CreditAmount » seul rendrait toutes les notes de
    crédit à zéro."""
    saft_import.importer(entreprise,
                         fichier(documents=_facture() + _avoir()),
                         'saft.xml')

    avoir = DocumentImporte.objects.get(numero='NC A/1')
    assert avoir.lignes[0]['montant'] == '-40.00'


def test_les_lignes_sont_conservees(entreprise):
    saft_import.importer(entreprise, fichier(), 'saft.xml')

    document = DocumentImporte.objects.get(numero='FT A/1')
    assert len(document.lignes) == 1
    assert document.lignes[0]['description'] == 'Instalacao eletrica'
    assert document.lignes[0]['code_taux'] == 'NOR'


def test_un_document_sans_numero_est_ecarte_sans_perdre_les_autres(
        entreprise):
    """Un document isolé mal formé ne doit pas faire perdre les 99 autres.

    Mais il ne doit pas non plus entrer en silence : sans numéro, rien ne
    permettrait de le reconnaître lors d'un second import, et chaque dépôt
    le redoublerait.
    """
    sans_numero = _facture().replace('<InvoiceNo>FT A/1</InvoiceNo>', '')
    trace = saft_import.importer(
        entreprise, fichier(documents=_facture('FT A/2') + sans_numero),
        'saft.xml')

    assert trace.documents_crees == 2       # FT A/2 et le recu
    assert trace.anomalies
    assert 'InvoiceNo' in trace.anomalies[0]


# ── 5. L'idempotence ─────────────────────────────────────────────────────────

def test_redeposer_le_meme_fichier_ne_double_rien(entreprise):
    """Les périodes d'un SAF-T se chevauchent : on exporte volontiers
    « depuis le début de l'année ». Sans unicité sur le numéro, le dépôt
    de février redoublerait tout janvier."""
    premier = saft_import.importer(entreprise, fichier(), 'saft.xml')
    second = saft_import.importer(entreprise, fichier(), 'saft.xml')

    assert premier.documents_crees == 2
    assert second.documents_crees == 0
    assert second.documents_deja_connus == 2
    assert DocumentImporte.objects.filter(company=entreprise).count() == 2


def test_un_second_fichier_n_ajoute_que_le_nouveau(entreprise):
    saft_import.importer(entreprise, fichier(), 'saft.xml')
    second = saft_import.importer(
        entreprise, fichier(documents=_facture() + _facture('FT A/2')),
        'saft-2.xml')

    assert second.documents_crees == 1
    assert second.documents_deja_connus == 2


# ── 6. Les montants ──────────────────────────────────────────────────────────

def test_un_document_annule_est_garde_mais_ne_compte_pas(entreprise,
                                                          navigateur):
    """Portaria n.º 302/2016 : les deux règles portent sur les MÊMES
    documents, et c'est voulu. Un document annulé reste au fichier pour
    prouver qu'aucun numéro ne manque dans la série, mais son montant ne
    compte plus. On applique la même règle au total importé."""
    from django.urls import reverse

    saft_import.importer(
        entreprise,
        fichier(documents=_facture() + _facture('FT A/9', etat='A',
                                                credit='500.00',
                                                tva='115.00', ttc='615.00'),
                recus=''),
        'saft.xml')

    annule = DocumentImporte.objects.get(numero='FT A/9')
    assert not annule.compte_dans_le_chiffre_d_affaires

    reponse = navigateur.get(reverse('fiscal_pt:import_saft'))
    assert reponse.context['nombre'] == 2
    assert reponse.context['nombre_annules'] == 1
    assert reponse.context['totaux']['ttc'] == Decimal('123.00')


# ── 7. Les écrans ────────────────────────────────────────────────────────────

def test_l_ecran_de_conformite_mene_a_l_import(navigateur):
    """UNE PAGE QUE RIEN NE RELIE N'EXISTE PAS."""
    from django.urls import reverse

    corps = navigateur.get(reverse('fiscal_pt:index')).content.decode()

    assert reverse('fiscal_pt:import_saft') in corps


def test_l_ecran_it4billing_mene_a_l_import(navigateur, settings):
    """C'est là que la question se pose : l'aller y est réglé, le retour
    passe par l'import."""
    from cryptography.fernet import Fernet
    from django.urls import reverse

    settings.ORION_SECRET_ENCRYPTION_KEY = Fernet.generate_key().decode()
    corps = navigateur.get(reverse('fiscal_pt:it4billing')).content.decode()

    assert reverse('fiscal_pt:import_saft') in corps


def test_l_import_se_fait_par_un_depot_de_fichier(navigateur, entreprise):
    """Le geste doit être possible À L'ÉCRAN, pas seulement en Python."""
    reponse = _deposer(navigateur, fichier())

    assert reponse.status_code == 200
    assert reponse.context['rapport'].documents_crees == 2
    assert DocumentImporte.objects.filter(company=entreprise).count() == 2


def test_un_refus_s_affiche_sur_le_champ_du_fichier(navigateur):
    """L'erreur parle du fichier déposé : c'est à côté de lui qu'on la
    cherche, pas dans un bandeau en haut de page."""
    reponse = _deposer(navigateur, fichier(nif=NIF_AUTRE))

    assert reponse.status_code == 200
    assert reponse.context['form'].errors['fichier']
    assert DocumentImporte.objects.count() == 0


def test_un_fichier_qui_n_est_pas_du_xml_est_refuse_lisiblement(navigateur):
    reponse = _deposer(navigateur, b'nom;total\n', nom='export.csv')

    assert reponse.context['form'].errors['fichier']
    assert 'XML' in str(reponse.context['form'].errors['fichier'])


def test_le_detail_d_un_document_importe_montre_ses_lignes(navigateur,
                                                            entreprise):
    from django.urls import reverse

    saft_import.importer(entreprise, fichier(), 'saft.xml')
    document = DocumentImporte.objects.get(numero='FT A/1')

    corps = navigateur.get(
        reverse('fiscal_pt:document_importe',
                args=[document.pk])).content.decode()

    assert 'Instalacao eletrica' in corps
    assert 'lecture seule' in corps


# ── 8. L'isolement entre entreprises ─────────────────────────────────────────

def test_une_entreprise_ne_voit_pas_les_documents_d_une_autre(
        navigateur, entreprise, monkeypatch):
    """Le chiffre d'affaires d'un client ne doit jamais apparaître chez un
    autre — c'est la même garantie que partout ailleurs dans l'ERP."""
    from django.urls import reverse

    saft_import.importer(entreprise, fichier(), 'saft.xml')

    autre = Company.objects.create(name='Autre', slug='autre-saft')
    parametres = ParametresFiscauxPT.de(autre)
    parametres.nif = NIF_AUTRE
    parametres.save()
    from apps.fiscal_pt import views
    monkeypatch.setattr(views, '_company', lambda request: autre)

    reponse = navigateur.get(reverse('fiscal_pt:import_saft'))

    assert reponse.context['nombre'] == 0
    assert 'FT A/1' not in reponse.content.decode()


def test_deux_entreprises_peuvent_porter_le_meme_numero(entreprise):
    """L'unicité est par ENTREPRISE, pas globale : deux sociétés qui
    facturent chacune leur « FT A/1 » n'ont rien à voir l'une avec
    l'autre, et une contrainte globale empêcherait la seconde d'importer
    sans aucune raison."""
    autre = Company.objects.create(name='Autre', slug='autre-saft-2')
    parametres = ParametresFiscauxPT.de(autre)
    parametres.nif = NIF_AUTRE
    parametres.save()

    saft_import.importer(entreprise, fichier(), 'saft.xml')
    saft_import.importer(autre, fichier(nif=NIF_AUTRE), 'saft.xml')

    assert DocumentImporte.objects.filter(numero='FT A/1').count() == 2
