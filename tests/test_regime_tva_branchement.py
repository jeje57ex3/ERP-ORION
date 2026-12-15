# -*- coding: utf-8 -*-
"""Le moteur de TVA est-il BRANCHE, et pas seulement juste.

LE PIEGE QUE CE FICHIER SURVEILLE

Un moteur de regles juste que rien n'appelle. Il passe tous ses propres
tests, il est documente, il est bon -- et aucune facture ne le traverse.
Le defaut est invisible precisement parce que la partie qu'on regarde
fonctionne.

`tests/test_regime_tva_portugal.py` prouve que la REGLE est juste, sur
des donnees plates et sans base. Celui-ci prouve les quatre liaisons :

1. Les fiches portent les champs, et les ECRANS permettent de les
   remplir -- pas une ligne de commande, pas l'admin Django.
2. L'adaptateur lit bien ces champs-la.
3. La decision est ECRITE sur les lignes de la facture, taux compris.
4. L'emission REFUSE quand un controle bloque, et une entreprise
   francaise ne voit aucune difference.
"""
from datetime import date
from decimal import Decimal

import pytest
from cryptography.fernet import Fernet
from django.core.exceptions import ValidationError
from django.urls import reverse

from apps.btp.models import BTPProject, Material
from apps.core.models import Company
from apps.crm.models import Customer
from apps.fiscal_pt import facturation, regime_tva as r
from apps.fiscal_pt import regime_tva_fiches as fiches
from apps.fiscal_pt.models import (CleDeSignature, ParametresFiscauxPT,
                                   SerieFiscale)
from apps.fiscal_pt import taxas
from apps.sales.models import Invoice, InvoiceLine

pytestmark = pytest.mark.django_db

MARS = date(2026, 3, 7)


# ─── Le décor ────────────────────────────────────────────────────────────────

@pytest.fixture
def chiffrement(settings):
    settings.ORION_SECRET_ENCRYPTION_KEY = Fernet.generate_key().decode()


@pytest.fixture
def entreprise(db):
    return Company.objects.create(name='Orion Lusitana', slug='orion-pt-tva')


@pytest.fixture
def titulaire(entreprise):
    """L'entreprise avec son alvará, prête à facturer des travaux."""
    reglages = ParametresFiscauxPT.de(entreprise)
    reglages.est_actif = True
    reglages.nif = '123456789'
    reglages.titre_impic = r.ALVARA
    reglages.numero_impic = 'PT-00042/2026'
    reglages.titre_impic_valide_jusquau = date(2027, 12, 31)
    reglages.save()
    return reglages


@pytest.fixture
def constructeur(entreprise):
    return Customer.objects.create(
        company=entreprise, name='Construtora Lda', nif='500000000',
        country='Portugal', qualite_tva=r.PROFESSIONNEL,
        pays_etablissement='PT', statut_tva=r.TVA_DEDUCTION)


@pytest.fixture
def chantier(entreprise, constructeur):
    return BTPProject.objects.create(
        company=entreprise, name='Edifício Alfa', customer=constructeur,
        start_date=MARS, region_fiscale=taxas.CONTINENT,
        usage_immeuble=r.USAGE_AUTRE,
        type_intervention=r.CONSTRUCTION_NEUVE)


def _facture(entreprise, client, chantier=None, lignes=(), **extra):
    valeurs = dict(company=entreprise, customer=client, chantier=chantier,
                   number='FAC-2026-0100', issue_date=MARS, status='draft')
    valeurs.update(extra)
    facture = Invoice.objects.create(**valeurs)
    for index, (libelle, montant, nature) in enumerate(lignes):
        InvoiceLine.objects.create(
            invoice=facture, description=libelle, quantity=Decimal('1'),
            unit_price=Decimal(montant), vat_rate=Decimal('23'),
            nature_fiscale=nature, order=index)
    facture.refresh_from_db()
    return facture


@pytest.fixture
def conformite(entreprise, chiffrement, titulaire):
    cle = CleDeSignature.creer(entreprise)
    return SerieFiscale.objects.create(
        company=entreprise, type_document='FT', nom='A',
        code_de_validation='CSDF7T5H', cle=cle)


def _connecte(client, django_user_model, entreprise, nom='chef'):
    personne = django_user_model.objects.create_user(
        username=nom, password='motdepasse-jetable', is_staff=True,
        is_superuser=True)
    personne.profile.companies.add(entreprise)
    personne.profile.current_company = entreprise
    personne.profile.save()
    client.force_login(personne)
    return personne


# ═══ 1. LES ECRANS PORTENT LES CHAMPS ════════════════════════════════════════

def test_l_ecran_du_chantier_demande_la_region_et_l_usage(
        client, django_user_model, entreprise, chantier):
    _connecte(client, django_user_model, entreprise, 'chef-chantier')

    page = client.get(reverse('btp:project_edit', args=[chantier.pk]))
    texte = page.content.decode()

    assert page.status_code == 200
    for champ in ('region_fiscale', 'usage_immeuble', 'type_intervention',
                  'en_aru', 'attestation_aru', 'destination_verba_242',
                  'justificatifs_verba_242', 'contrat_empreitada'):
        assert f'name="{champ}"' in texte, champ


def test_l_ecran_du_chantier_accepte_une_piece_jointe(
        client, django_user_model, entreprise, chantier):
    """`enctype` EST UNE CONDITION, PAS UNE FINITION.

    Sans `multipart/form-data`, le navigateur n'envoie que le NOM du
    fichier : le champ reste vide en base, et le contrôle « taux réduit
    sans justificatif » bloque une facture dont l'attestation a pourtant
    été déposée — sans qu'on comprenne pourquoi.
    """
    _connecte(client, django_user_model, entreprise, 'chef-piece')

    texte = client.get(
        reverse('btp:project_edit', args=[chantier.pk])).content.decode()

    assert 'enctype="multipart/form-data"' in texte


def test_l_ecran_du_client_demande_son_statut_tva(
        client, django_user_model, entreprise, constructeur):
    _connecte(client, django_user_model, entreprise, 'chef-client')

    page = client.get(reverse('crm:customer_edit', args=[constructeur.pk]))
    texte = page.content.decode()

    assert page.status_code == 200
    for champ in ('qualite_tva', 'statut_tva', 'pays_etablissement',
                  'declare_verba_242', 'preuve_statut_tva'):
        assert f'name="{champ}"' in texte, champ
    assert 'enctype="multipart/form-data"' in texte


def test_l_ecran_de_l_article_demande_sa_nature_fiscale(
        client, django_user_model, entreprise):
    _connecte(client, django_user_model, entreprise, 'chef-article')
    article = Material.objects.create(company=entreprise, name='Câble 3G2.5')

    page = client.get(reverse('btp:material_edit', args=[article.pk]))
    texte = page.content.decode()

    assert page.status_code == 200
    for champ in ('nature_fiscale', 'integre_au_batiment',
                  'exclu_verba_227'):
        assert f'name="{champ}"' in texte, champ


def test_l_ecran_des_parametres_demande_le_titre_impic(
        client, django_user_model, entreprise):
    _connecte(client, django_user_model, entreprise, 'chef-parametres')

    page = client.get(reverse('fiscal_pt:parametres'))
    texte = page.content.decode()

    assert page.status_code == 200
    for champ in ('titre_impic', 'numero_impic',
                  'titre_impic_valide_jusquau', 'derniere_revue_tva'):
        assert f'name="{champ}"' in texte, champ


def test_la_saisie_du_chantier_s_enregistre(
        client, django_user_model, entreprise, chantier, constructeur):
    """TOUT SE PILOTE DEPUIS L'INTERFACE.

    Un champ qu'on ne peut remplir que par l'admin Django ou par un
    shell n'est pas livré : le jour où il faut le remplir, c'est une
    facture bloquée et personne pour la débloquer.
    """
    _connecte(client, django_user_model, entreprise, 'chef-saisie')

    reponse = client.post(
        reverse('btp:project_edit', args=[chantier.pk]),
        {'name': 'Edifício Alfa', 'customer': constructeur.pk,
         'status': 'study', 'retention_rate': '5', 'estimated_budget': '0',
         'region_fiscale': taxas.MADERE,
         'usage_immeuble': r.HABITATION_OCCUPEE,
         'type_intervention': r.RENOVATION_ENTRETIEN,
         'destination_verba_242': r.DESTINATION_AUCUNE,
         'contrat_empreitada': 'on'})

    assert reponse.status_code == 302, getattr(
        reponse, 'context', {}) and reponse.context['form'].errors
    chantier.refresh_from_db()
    assert chantier.region_fiscale == taxas.MADERE
    assert chantier.usage_immeuble == r.HABITATION_OCCUPEE
    assert chantier.contrat_empreitada is True


# ═══ 2. L'ADAPTATEUR LIT LES BONNES FICHES ═══════════════════════════════════

def test_l_adaptateur_lit_le_titre_de_l_entreprise(entreprise, titulaire):
    lu = fiches.entreprise_de(entreprise)

    assert lu.titre_impic == r.ALVARA
    assert lu.numero_impic == 'PT-00042/2026'
    assert lu.titre_est_valide(MARS)


def test_l_adaptateur_ne_devine_pas_le_pays_depuis_l_adresse(entreprise):
    """UNE SOCIETE PORTUGAISE PEUT AVOIR UNE ADRESSE EN FRANCE.

    Déduire l'établissement de l'adresse postale ferait autoliquider des
    factures qui ne le doivent pas — et l'inverse. Les deux champs
    existent séparément pour cette raison.
    """
    ambigu = Customer.objects.create(
        company=entreprise, name='Lusa SA', nif='500000001',
        country='France', pays_etablissement='PT',
        qualite_tva=r.PROFESSIONNEL, statut_tva=r.TVA_DEDUCTION)

    assert fiches.client_de(ambigu).est_etabli_au_portugal()

    autre = Customer.objects.create(
        company=entreprise, name='Gallia SARL', nif='',
        country='Portugal', pays_etablissement='autre',
        qualite_tva=r.PROFESSIONNEL, statut_tva=r.TVA_DEDUCTION)

    assert not fiches.client_de(autre).est_etabli_au_portugal()


def test_l_adaptateur_lit_l_immeuble_sur_le_chantier(chantier):
    chantier.usage_immeuble = r.HABITATION_OCCUPEE
    chantier.type_intervention = r.RENOVATION_ENTRETIEN
    chantier.contrat_empreitada = True
    chantier.save()

    lu = fiches.chantier_de(chantier)

    assert lu.region == taxas.CONTINENT
    assert lu.releve_de_la_verba_227()


def test_la_nature_se_recopie_de_l_article_et_ne_le_reference_pas(
        entreprise, constructeur):
    """RECOPIE, COMME LE PRIX JUSTE A COTE.

    Requalifier un article du catalogue six mois plus tard ne doit pas
    changer le régime de factures déjà signées — leur signature, elle,
    ne changerait pas.
    """
    article = Material.objects.create(
        company=entreprise, name='Câble 3G2.5',
        nature_fiscale=r.MATERIAU_INCORPORE, integre_au_batiment=True)
    facture = _facture(entreprise, constructeur)
    ligne = InvoiceLine.objects.create(
        invoice=facture, description='Câble', quantity=Decimal('1'),
        unit_price=Decimal('100'))

    fiches.recopier_depuis_l_article(ligne, article)
    ligne.save()

    article.nature_fiscale = r.VENTE_SANS_POSE
    article.save()
    ligne.refresh_from_db()

    assert ligne.nature_fiscale == r.MATERIAU_INCORPORE


def test_une_nature_deja_saisie_n_est_jamais_ecrasee(entreprise,
                                                     constructeur):
    article = Material.objects.create(
        company=entreprise, name='Baie de brassage',
        nature_fiscale=r.VENTE_SANS_POSE)
    facture = _facture(entreprise, constructeur)
    ligne = InvoiceLine.objects.create(
        invoice=facture, description='Baie posée et scellée',
        quantity=Decimal('1'), unit_price=Decimal('900'),
        nature_fiscale=r.MATERIAU_INCORPORE)

    fiches.recopier_depuis_l_article(ligne, article)

    assert ligne.nature_fiscale == r.MATERIAU_INCORPORE


# ═══ 3. LA DECISION EST ECRITE SUR LA FACTURE ════════════════════════════════

def test_la_decision_ecrit_le_taux_le_code_et_la_mention(
        entreprise, titulaire, constructeur, chantier):
    facture = _facture(
        entreprise, constructeur, chantier,
        [('Instalação elétrica', '6000', r.MAIN_DOEUVRE),
         ('Cabos', '2000', r.MATERIAU_INCORPORE)])

    decision = fiches.appliquer_a_la_facture(facture)

    assert not decision.bloquee, decision.blocages
    lignes = list(facture.lines.all().order_by('order'))
    assert [l.regime_tva for l in lignes] == [r.AL_M31, r.AL_M31]
    assert all(l.vat_rate == 0 for l in lignes)
    assert all(l.code_exoneration == 'M31' for l in lignes)
    assert all(l.mention_tva == 'IVA - autoliquidação' for l in lignes)


def test_les_totaux_de_l_en_tete_suivent_les_lignes(
        entreprise, titulaire, constructeur, chantier):
    """L'EN-TETE DOIT VALOIR LA SOMME DE SES LIGNES.

    La facture partait à 23 % ; l'autoliquidation la met à zéro. Un
    en-tête resté à 1 840 € de TVA sur des lignes à zéro donnerait un
    document dont le total ne vaut pas la somme de ses lignes — l'écart
    qu'aucun client n'accepte, et que le SAF-T rejette.
    """
    facture = _facture(
        entreprise, constructeur, chantier,
        [('Instalação elétrica', '6000', r.MAIN_DOEUVRE),
         ('Cabos', '2000', r.MATERIAU_INCORPORE)])

    fiches.appliquer_a_la_facture(facture)
    facture.refresh_from_db()

    assert facture.total_ht == Decimal('8000')
    assert facture.total_tva == Decimal('0')
    assert facture.total_ttc == Decimal('8000')


def test_un_particulier_en_renovation_passe_au_taux_reduit(
        entreprise, titulaire, chantier):
    particulier = Customer.objects.create(
        company=entreprise, name='Sr. Silva', customer_type='individual',
        qualite_tva=r.CONSOMMATEUR, pays_etablissement='PT',
        statut_tva=r.TVA_NON_ASSUJETTI)
    chantier.usage_immeuble = r.HABITATION_OCCUPEE
    chantier.type_intervention = r.RENOVATION_ENTRETIEN
    chantier.contrat_empreitada = True
    chantier.save()

    facture = _facture(entreprise, particulier, chantier,
                       [('Mão de obra', '8500', r.MAIN_DOEUVRE),
                        ('Materiais', '1500', r.MATERIAU_INCORPORE)])

    fiches.appliquer_a_la_facture(facture)
    facture.refresh_from_db()

    assert all(l.regime_tva == r.RED_227 for l in facture.lines.all())
    assert facture.total_tva == Decimal('600')


def test_une_fiche_incomplete_refuse_et_n_ecrit_rien(
        entreprise, titulaire, constructeur, chantier):
    """RIEN N'EST ECRIT, ET C'EST LA MOITIE DU CONTRAT.

    Une facture à moitié requalifiée serait pire que la facture
    d'origine : elle aurait l'air d'avoir été traitée.
    """
    chantier.region_fiscale = ''
    chantier.save()
    facture = _facture(entreprise, constructeur, chantier,
                       [('Mão de obra', '5000', r.MAIN_DOEUVRE)])
    avant = [l.vat_rate for l in facture.lines.all()]

    with pytest.raises(fiches.FactureBloquee) as refus:
        fiches.appliquer_a_la_facture(facture)

    assert r.REGION_MANQUANTE in refus.value.decision.codes
    assert [l.vat_rate for l in facture.lines.all()] == avant


def test_le_refus_est_une_erreur_de_validation(
        entreprise, titulaire, constructeur, chantier):
    """`FactureBloquee` HERITE DE `ValidationError`.

    Les écrans qui attrapent déjà les refus d'émission l'attrapent sans
    changement. Un nouveau type d'exception obligerait à toucher chaque
    vue, et celle qu'on oublierait laisserait passer la facture.
    """
    chantier.region_fiscale = ''
    chantier.save()
    facture = _facture(entreprise, constructeur, chantier,
                       [('Mão de obra', '5000', r.MAIN_DOEUVRE)])

    with pytest.raises(ValidationError):
        fiches.appliquer_a_la_facture(facture)


# ═══ 4. L'EMISSION REFUSE, ET LA FRANCE NE VOIT RIEN ═════════════════════════

def test_l_emission_applique_le_regime_sans_qu_on_le_demande(
        entreprise, conformite, constructeur, chantier):
    """LE BRANCHEMENT, EN UN TEST.

    Personne n'appelle le moteur : on émet la facture, et elle ressort
    autoliquidée. C'est la différence entre une règle livrée et une
    règle disponible.
    """
    facture = _facture(entreprise, constructeur, chantier,
                       [('Instalação elétrica', '6000', r.MAIN_DOEUVRE)])

    document = facturation.emettre_pour_facture(facture)

    facture.refresh_from_db()
    ligne = facture.lines.first()
    assert ligne.regime_tva == r.AL_M31
    assert ligne.vat_rate == 0
    assert document.total_taxes == Decimal('0')
    assert document.lignes[0]['code_exoneration'] == 'M31'


def test_l_emission_refuse_une_facture_bloquee(
        entreprise, conformite, constructeur, chantier):
    """LE DERNIER POINT OU LA FACTURE PEUT ENCORE ETRE REFUSEE.

    Une fois signée, elle ne se modifie plus : elle ne peut qu'être
    corrigée par un autre document. Tout ce qui peut être refusé doit
    l'être ici.
    """
    from apps.fiscal_pt.models import DocumentFiscal

    chantier.region_fiscale = ''
    chantier.save()
    facture = _facture(entreprise, constructeur, chantier,
                       [('Mão de obra', '5000', r.MAIN_DOEUVRE)])

    with pytest.raises(ValidationError):
        facturation.emettre_pour_facture(facture)

    assert not DocumentFiscal.objects.filter(source_id=facture.pk).exists()


def test_un_titre_impic_expire_arrete_l_emission(
        entreprise, conformite, titulaire, constructeur, chantier):
    titulaire.titre_impic_valide_jusquau = MARS.replace(day=6)
    titulaire.save()
    facture = _facture(entreprise, constructeur, chantier,
                       [('Mão de obra', '5000', r.MAIN_DOEUVRE)])

    with pytest.raises(ValidationError) as refus:
        facturation.emettre_pour_facture(facture)

    assert 'IMPIC' in str(refus.value)


def test_une_facture_francaise_ne_traverse_pas_le_moteur(entreprise,
                                                        constructeur,
                                                        chantier):
    """LA CONDITION POUR QUE CE MODULE PUISSE EXISTER DANS UN ERP GENERALISTE.

    Conformité portugaise décochée : la facture ne doit même pas être
    examinée. La passer au moteur la bloquerait pour une région de
    chantier qu'elle n'a aucune raison d'avoir.

    LA FACTURE DE CE TEST PORTE UN CHANTIER ET DES NATURES, et c'est
    tout le point. Une facture nue serait écartée par la seconde
    condition de `est_concernee` quoi qu'il arrive : elle ne dirait donc
    rien de la case « conformité active », et une campagne de mutation
    l'a montré en débranchant cette case sans faire rougir un seul test.
    """
    reglages = ParametresFiscauxPT.de(entreprise)
    reglages.est_actif = False
    reglages.save()

    facture = _facture(entreprise, constructeur, chantier,
                       [('Pose de cloisons', '5000', r.MAIN_DOEUVRE)])

    assert not fiches.est_concernee(facture)


def test_la_meme_facture_est_examinee_des_que_la_conformite_est_active(
        entreprise, titulaire, constructeur, chantier):
    """Le pendant du test precedent : la case fait bien la difference."""
    facture = _facture(entreprise, constructeur, chantier,
                       [('Pose de cloisons', '5000', r.MAIN_DOEUVRE)])

    assert fiches.est_concernee(facture)


def test_une_facture_sans_chantier_ni_nature_est_laissee_tranquille(
        entreprise, titulaire):
    """La conformité est ACTIVE, et pourtant rien ne s'applique.

    Une facture de fournitures sans chantier n'a pas de régime à
    décider. L'examiner la bloquerait pour une région d'immeuble qui
    n'existe pas.
    """
    client_pt = Customer.objects.create(
        company=entreprise, name='Loja Lda', nif='500000002',
        pays_etablissement='PT')
    facture = _facture(entreprise, client_pt,
                       lignes=[('Vente de consommables', '300', '')])

    assert not fiches.est_concernee(facture)


def test_une_facture_qui_porte_un_chantier_est_concernee(
        entreprise, titulaire, constructeur, chantier):
    facture = _facture(entreprise, constructeur, chantier,
                       [('Mão de obra', '5000', r.MAIN_DOEUVRE)])

    assert fiches.est_concernee(facture)


# ═══ 5. CE QUE LA FACTURE IMPRIME ════════════════════════════════════════════

def test_les_mentions_portent_la_legale_et_le_numero_d_alvara(
        entreprise, titulaire, constructeur, chantier):
    """DEUX MENTIONS, ET LA SECONDE EST SUR TOUTES LES FACTURES DE TRAVAUX.

    La Lei 41/2015 impose le numéro d'alvará sur les documents
    comptables, y compris ceux au taux normal — qui n'ont par ailleurs
    aucune mention propre.
    """
    facture = _facture(entreprise, constructeur, chantier,
                       [('Instalação elétrica', '6000', r.MAIN_DOEUVRE)])
    fiches.appliquer_a_la_facture(facture)

    mentions = fiches.mentions_de(facture)

    assert 'IVA - autoliquidação' in mentions
    assert any('PT-00042/2026' in texte for texte in mentions)


def test_les_mentions_sont_relues_et_non_recalculees(
        entreprise, titulaire, constructeur, chantier):
    """UNE FACTURE REEDITEE PORTE LE PIED DE PAGE DU JOUR DE L'EMISSION.

    Même si les fiches ont changé depuis. Recalculer donnerait deux
    exemplaires différents du même document signé.
    """
    facture = _facture(entreprise, constructeur, chantier,
                       [('Instalação elétrica', '6000', r.MAIN_DOEUVRE)])
    fiches.appliquer_a_la_facture(facture)

    constructeur.statut_tva = r.TVA_NON_ASSUJETTI
    constructeur.save()

    assert 'IVA - autoliquidação' in fiches.mentions_de(facture)


def test_sans_titre_enregistre_aucune_mention_d_alvara_n_est_inventee(
        entreprise, constructeur, chantier):
    reglages = ParametresFiscauxPT.de(entreprise)
    reglages.est_actif = True
    reglages.save()
    facture = _facture(entreprise, constructeur, chantier,
                       [('Mão de obra', '5000', r.MAIN_DOEUVRE)])

    assert fiches.mentions_de(facture) == ()


# ═══ 6. LE NEUVIEME CONTROLE : LA REVUE DES REGLES ═══════════════════════════

def test_une_revue_jamais_faite_est_signalee():
    """ET ELLE NE BLOQUE PAS.

    Une revue en retard ne rend pas la facture du jour irrégulière : elle
    rend le logiciel incertain, ce qui se corrige en regardant, pas en
    arrêtant l'entreprise de facturer.
    """
    anomalie = r.revue_a_refaire(None, date(2026, 12, 15))

    assert anomalie is not None
    assert anomalie.code == r.REVUE_A_FAIRE
    assert not anomalie.bloquant


def test_une_revue_anterieure_a_la_table_de_l_at_est_signalee():
    """LA DATE N'EST PAS RECOPIEE DANS CE TEST.

    Elle est lue dans `isencao`, qui porte la table. L'écrire ici ferait
    de ce fichier la seconde source de vérité de la version officielle,
    et la prochaine publication en corrigerait une sur deux.
    """
    from apps.fiscal_pt import isencao

    veille = isencao.PUBLIEE_LE.replace(day=isencao.PUBLIEE_LE.day - 1)

    assert r.revue_a_refaire(veille, date(2026, 12, 15)) is not None
    assert r.revue_a_refaire(isencao.PUBLIEE_LE, date(2026, 12, 15)) is None


def test_une_revue_de_l_an_dernier_est_signalee():
    """La loi de finances change au 1er janvier."""
    assert r.revue_a_refaire(date(2026, 11, 2), date(2027, 1, 4)) is not None
    assert r.revue_a_refaire(date(2027, 1, 2), date(2027, 1, 4)) is None


def test_l_ecran_des_parametres_affiche_l_avertissement(
        client, django_user_model, entreprise):
    """L'AVERTISSEMENT EST A UN CLIC DE SA REPONSE.

    « Revoir les règles chaque 1er janvier » dans une note de procédure
    ne sert à personne. Affiché ici, à côté de la case qui date la revue,
    il se traite au moment où on le lit.
    """
    _connecte(client, django_user_model, entreprise, 'chef-revue')

    texte = client.get(reverse('fiscal_pt:parametres')).content.decode()

    assert 'jamais été revues' in texte
    assert 'name="derniere_revue_tva"' in texte


def test_une_revue_a_jour_n_affiche_aucun_avertissement(
        client, django_user_model, entreprise):
    from apps.fiscal_pt import isencao

    _connecte(client, django_user_model, entreprise, 'chef-revue-ok')
    reglages = ParametresFiscauxPT.de(entreprise)
    reglages.derniere_revue_tva = max(isencao.PUBLIEE_LE,
                                      date(date.today().year, 1, 2))
    reglages.save()

    texte = client.get(reverse('fiscal_pt:parametres')).content.decode()

    assert 'jamais été revues' not in texte
    assert 'alert-warning' not in texte
