# -*- coding: utf-8 -*-
"""Le devis BTP s'imprime sur le modele PDF de l'exploitant.

CE QUI MANQUAIT

Le devis BTP n'avait aucun PDF. `apps/sales/quote_pdf.py` savait poser des
valeurs sur un modele fourni -- superposition reportlab/pypdf, cadres,
format francais des montants -- mais seul `sales.Quote` y avait acces. Un
devis cree sur un chantier ne pouvait donc pas sortir de l'ecran.

LE PIEGE QU'IL FALLAIT NE PAS ECRIRE

`Quote.cout_materiels`, `cout_fournitures` et `cout_main_oeuvre` sont
documentes « Pour affichage sur le devis » : ils expliquent AU CLIENT
comment son prix est compose. Les remplir avec `project.total_fournitures`
et `project.total_main_doeuvre` -- des prix d'ACHAT -- imprimerait le cout
de revient sur le document remis au client, et donnerait la marge a lire.
Ils viennent donc des LIGNES DU DEVIS, c'est-a-dire de prix de vente, et
un test le verifie sur un chantier ou l'achat et la vente different.

L'INVARIANT DES TROIS CADRES

Les trois couts s'additionnent EXACTEMENT au total HT. Trois montants qui
ne font pas le total, sur un document remis au client, se lisent comme une
erreur de calcul -- et personne ne saura dire laquelle des trois est
fausse. C'est ce qui impose qu'une ligne sans article recoive quand meme
une nature.
"""
from datetime import date
from decimal import Decimal

import pytest
from django.urls import reverse

from tests.test_modeles_de_devis import (  # noqa: F401  (fixtures reutilisees)
    entreprise, modele)
from tests.test_modeles_de_devis import _champ, _texte_du_pdf

pytestmark = pytest.mark.django_db


# ─── Le decor ────────────────────────────────────────────────────────────────

@pytest.fixture
def acheteur(entreprise):
    from apps.crm.models import Customer
    return Customer.objects.create(
        company=entreprise, code='CLI-0042', name='Entreprise Exemple SARL',
        contact_name='Jean Dupont', address='12 rue des Artisans',
        zip_code='57000', city='Metz', email='contact@exemple.fr',
        phone='03 87 00 00 00')


@pytest.fixture
def chantier(entreprise, acheteur):
    from apps.btp.models import BTPProject
    return BTPProject.objects.create(
        company=entreprise, customer=acheteur, name='Renovation Metz',
        address='8 impasse des Tilleuls\nBatiment C', zip_code='57070',
        city='Metz', start_date=date(2027, 3, 2), end_date=date(2027, 6, 30))


@pytest.fixture
def devis_btp(entreprise, acheteur, chantier):
    from apps.btp.models import BTPQuote
    return BTPQuote.objects.create(
        company=entreprise, customer=acheteur, project=chantier,
        number='DEVBTP-0042', subject='Renovation salle de bain',
        issue_date=date(2027, 3, 2))


@pytest.fixture
def connecte(client, django_user_model, entreprise):
    personne = django_user_model.objects.create_user(
        username='chef-btp', password='motdepasse-jetable')
    personne.profile.companies.add(entreprise)
    personne.profile.current_company = entreprise
    personne.profile.save()
    client.force_login(personne)
    return client


def _article(entreprise, kind='material', nom='Carrelage', vente='30'):
    from apps.btp.models import Material
    return Material.objects.create(
        company=entreprise, kind=kind, name=nom,
        purchase_price=Decimal('10'), sale_price=Decimal(vente))


def _ligne(devis, description='Carrelage', quantite='2', prix='30',
           tva='20', ordre=1, **extra):
    from apps.btp.models import BTPQuoteLine
    valeurs = dict(description=description, quantity=Decimal(quantite),
                   unit_price=Decimal(prix), vat_rate=Decimal(tva),
                   order=ordre, unit='u')
    valeurs.update(extra)
    ligne = BTPQuoteLine.objects.create(quote=devis, **valeurs)
    devis.calculate_totals()
    devis.refresh_from_db()
    return ligne


def _valeurs(devis):
    from apps.btp.devis_pdf import valeurs_du_devis_btp
    return valeurs_du_devis_btp(devis)


# ─── 1. LA GARDE CENTRALE : AUCUN CADRE PLACABLE SANS VALEUR ─────────────────

def test_aucune_cle_placable_n_est_sans_valeur(devis_btp):
    """Une clé qu'on place, qu'on déplace, qu'on enregistre — et qui
    n'imprime jamais rien. Le PDF sort valide, simplement incomplet, et
    rien ne le signale. Le devis Ventes a le même garde.
    """
    from apps.sales.models import QuoteTemplateField

    valeurs = _valeurs(devis_btp)
    manquantes = [cle for cle, _ in QuoteTemplateField.CLES
                  if cle not in valeurs]
    assert manquantes == []


def test_les_valeurs_sortent_vraiment_sur_le_pdf(modele, devis_btp,
                                                 entreprise):
    """Le PDF LUI-MEME, et non le dictionnaire."""
    from apps.btp.devis_pdf import remplir_le_modele

    _ligne(devis_btp, quantite='2', prix='30')
    _champ(modele, 'numero_devis', y=700)
    _champ(modele, 'numero_client', y=680)
    _champ(modele, 'nom_client', y=660)
    _champ(modele, 'total_ttc', y=200)

    octets = remplir_le_modele(devis_btp, modele).getvalue()
    assert octets.startswith(b'%PDF')

    texte = _texte_du_pdf(octets).replace(' ', ' ')
    assert 'DEVBTP-0042' in texte
    assert 'CLI-0042' in texte
    assert 'Entreprise Exemple SARL' in texte
    assert '72,00' in texte            # 60,00 HT + 20 % de TVA


def test_la_mise_en_page_d_origine_survit(modele, devis_btp):
    """Superposer, et non redessiner : c'est tout l'intérêt."""
    from apps.btp.devis_pdf import remplir_le_modele

    _ligne(devis_btp)
    _champ(modele, 'numero_devis')
    texte = _texte_du_pdf(remplir_le_modele(devis_btp, modele).getvalue())
    assert 'DEVBTP-0042' in texte


# ─── 2. LES TROIS COUTS : PRIX DE VENTE, ET NON DEBOURSE ─────────────────────

def test_les_couts_imprimes_sont_des_prix_de_vente_et_non_le_debourse(
        devis_btp, chantier, entreprise):
    """LE TEST QUI PROTEGE LA MARGE.

    Le chantier a paye 10 € l'unite, le devis la vend 30 €. Le cadre
    « Coût global matériels » est un cadre CLIENT : s'il affichait 20 €
    (deux fois le prix d'achat), le client lirait la marge sur son propre
    devis.
    """
    from apps.btp.models import ProjectSupply

    ProjectSupply.objects.create(
        project=chantier, description='Carrelage', quantity=Decimal('2'),
        unit_price=Decimal('10'), purchase_date=date(2027, 3, 2))
    article = _article(entreprise, kind='material')
    _ligne(devis_btp, quantite='2', prix='30', material=article)

    valeurs = _valeurs(devis_btp)
    assert valeurs['cout_materiels'] == '60,00'
    assert '20,00' not in valeurs['cout_materiels']
    # Le debourse du chantier existe bien, et n'est pas ce qui s'imprime.
    assert chantier.total_fournitures == Decimal('20.00')


def test_les_trois_couts_font_exactement_le_total_ht(devis_btp, entreprise):
    """L'INVARIANT. Trois montants qui ne font pas le total se lisent
    comme une erreur de calcul sur un document remis au client."""
    from apps.btp.devis_pdf import DevisBTPPourImpression

    _ligne(devis_btp, description='Carrelage', quantite='2', prix='30',
           ordre=1, material=_article(entreprise, kind='material'))
    _ligne(devis_btp, description='Colle', quantite='3', prix='10',
           ordre=2, material=_article(entreprise, kind='supply', nom='Colle'))
    _ligne(devis_btp, description='Macon', quantite='8', prix='40',
           ordre=3, unit='h')
    _ligne(devis_btp, description='Ligne libre', quantite='1', prix='15',
           ordre=4)

    vue = DevisBTPPourImpression(devis_btp)
    somme = (vue.cout_materiels + vue.cout_fournitures + vue.cout_main_oeuvre)
    assert somme == devis_btp.total_ht
    assert somme == Decimal('425.00')   # 60 + 30 + 320 + 15


def test_une_ligne_sans_article_entre_quand_meme_dans_un_cout(devis_btp):
    """Sans quoi l'invariant ci-dessus tomberait en silence."""
    from apps.btp.devis_pdf import DevisBTPPourImpression

    _ligne(devis_btp, description='Ligne libre', quantite='1', prix='15')
    vue = DevisBTPPourImpression(devis_btp)
    assert vue.cout_fournitures == Decimal('15.00')
    assert vue.cout_materiels == Decimal('0')
    assert vue.cout_main_oeuvre == Decimal('0')


def test_une_section_n_entre_dans_aucun_cout(devis_btp):
    """LA SECTION PORTE UN TOTAL, ET C'EST CE QUI REND CE TEST UTILE.

    `BTPQuoteLine.save()` ne recalcule `total_ht` que pour les lignes qui
    n'en sont pas une : une section garde donc le montant qu'on lui donne,
    par exemple celui qu'elle portait avant d'être cochée « section ».
    Une section à zéro aurait laissé passer un code qui les compte toutes
    — le défaut ne se serait vu sur aucun chiffre.
    """
    from apps.btp.devis_pdf import DevisBTPPourImpression
    from apps.btp.models import BTPQuoteLine

    BTPQuoteLine.objects.create(quote=devis_btp, description='Fournitures',
                                is_section=True, order=1, quantity=1,
                                unit_price=Decimal('999'),
                                total_ht=Decimal('999'))
    _ligne(devis_btp, quantite='1', prix='100', ordre=2)

    vue = DevisBTPPourImpression(devis_btp)
    somme = (vue.cout_materiels + vue.cout_fournitures + vue.cout_main_oeuvre)
    assert somme == Decimal('100.00')
    assert devis_btp.total_ht == Decimal('100.00')


def test_une_section_n_apparait_pas_dans_le_detail(devis_btp):
    """Son intitulé n'est pas un article : l'imprimer dans le cadre des
    fournitures y ajouterait une ligne sans quantité ni prix."""
    from apps.btp.models import BTPQuoteLine

    BTPQuoteLine.objects.create(quote=devis_btp, description='Fournitures',
                                is_section=True, order=1)
    _ligne(devis_btp, description='Colle', ordre=2)

    valeurs = _valeurs(devis_btp)
    assert 'Colle' in valeurs['designation_fournitures']
    assert 'Fournitures' not in valeurs['designation_fournitures']


# ─── 3. LA NATURE D'UNE LIGNE ────────────────────────────────────────────────

@pytest.mark.parametrize('kind,attendu', [
    ('material', 'materiel'),
    ('supply', 'fourniture'),
    ('action', 'action'),
])
def test_l_article_du_catalogue_classe_la_ligne(devis_btp, entreprise, kind,
                                                attendu):
    from apps.btp.devis_pdf import _nature_de_la_ligne

    ligne = _ligne(devis_btp, material=_article(entreprise, kind=kind))
    assert _nature_de_la_ligne(ligne) == attendu


def test_des_heures_sans_article_sont_de_la_main_doeuvre(devis_btp):
    """La reprise du chantier écrit l'unité « h » : c'est elle qui les
    désigne, faute d'article."""
    from apps.btp.devis_pdf import _nature_de_la_ligne

    ligne = _ligne(devis_btp, description='Macon', unit='h')
    assert _nature_de_la_ligne(ligne) == 'action'


def test_le_pont_avec_le_catalogue_n_est_pas_recopie():
    """`NATURE_DEPUIS_KIND` existe déjà : une seconde table divergerait."""
    from apps.btp import devis_pdf
    from apps.sales.models import QuoteDetailLine

    assert set(QuoteDetailLine.NATURE_DEPUIS_KIND.values()) == {
        devis_pdf.MATERIEL, devis_pdf.FOURNITURE, devis_pdf.ACTION}


def test_chaque_nature_remplit_son_cadre_de_detail(devis_btp, entreprise):
    _ligne(devis_btp, description='Carrelage', ordre=1,
           material=_article(entreprise, kind='material'))
    _ligne(devis_btp, description='Colle', ordre=2,
           material=_article(entreprise, kind='supply', nom='Colle'))
    _ligne(devis_btp, description='Macon', ordre=3, unit='h')

    valeurs = _valeurs(devis_btp)
    assert 'Carrelage' in valeurs['designation_materiels']
    assert 'Colle' in valeurs['designation_fournitures']
    assert 'Macon' in valeurs['designation_actions']
    assert 'Macon' not in valeurs['designation_materiels']


# ─── 4. LE TAUX DE TVA ───────────────────────────────────────────────────────

def test_plusieurs_taux_sont_tous_nommes(devis_btp):
    """N'en afficher qu'un ferait du devis une pièce inexacte."""
    _ligne(devis_btp, tva='20', ordre=1)
    _ligne(devis_btp, tva='10', ordre=2)

    taux = _valeurs(devis_btp)['taux_tva']
    assert '10' in taux and '20' in taux


def test_une_section_n_invente_pas_un_taux(devis_btp):
    """Une section porte le taux par défaut du modèle. Le compter ferait
    apparaître un 20 % imaginaire sur un devis entièrement à 10 %."""
    from apps.btp.models import BTPQuoteLine

    BTPQuoteLine.objects.create(quote=devis_btp, description='Section',
                                is_section=True, vat_rate=Decimal('20'),
                                order=1)
    _ligne(devis_btp, tva='10', ordre=2)

    taux = _valeurs(devis_btp)['taux_tva']
    assert '20' not in taux


# ─── 5. CE QUE LE CHANTIER PREREMPLIT ────────────────────────────────────────

def test_le_lieu_du_chantier_tient_sur_une_ligne(devis_btp):
    """`address` est un TextField : un retour à la ligne non traité
    partirait tel quel dans un cadre à une seule ligne."""
    lieu = _valeurs(devis_btp)['lieu_du_chantier']
    assert '\n' not in lieu
    assert 'Tilleuls' in lieu and 'Batiment C' in lieu
    assert '57070' in lieu and 'Metz' in lieu


def test_les_delais_sont_une_phrase_et_non_des_dates(devis_btp):
    assert _valeurs(devis_btp)['delais'] == 'Du 02/03/2027 au 30/06/2027'


def test_un_chantier_sans_date_n_imprime_pas_de_delais(devis_btp, chantier):
    chantier.start_date = None
    chantier.end_date = None
    chantier.save(update_fields=['start_date', 'end_date'])
    devis_btp.refresh_from_db()
    assert _valeurs(devis_btp)['delais'] == ''


def test_une_seule_date_donne_une_phrase_lisible(devis_btp, chantier):
    chantier.end_date = None
    chantier.save(update_fields=['end_date'])
    devis_btp.refresh_from_db()
    assert _valeurs(devis_btp)['delais'] == 'À compter du 02/03/2027'


def test_les_etapes_du_chantier_deviennent_les_taches_principales(
        devis_btp, chantier):
    from apps.btp.models import ProjectPlanStep

    ProjectPlanStep.objects.create(project=chantier, name='Depose', order=1)
    ProjectPlanStep.objects.create(project=chantier, name='Carrelage',
                                   order=2)
    devis_btp.refresh_from_db()

    taches = _valeurs(devis_btp)['taches_principales']
    assert taches.split('\n') == ['Depose', 'Carrelage']


def test_le_type_de_chantier_imprime_le_libelle_et_non_le_code(devis_btp,
                                                               chantier):
    """« Électricité » et non « electricite » : le document part tel quel
    chez le client.

    Le premier choix de `METIER_CHOICES` est le choix VIDE (« Non
    précisé ») : le prendre ferait passer ce test sur un chantier sans
    métier, c'est-à-dire sur rien.
    """
    from apps.btp.models import BTPProject

    code, libelle = [(c, l) for c, l in BTPProject.METIER_CHOICES if c][0]
    chantier.metier = code
    chantier.save(update_fields=['metier'])
    devis_btp.refresh_from_db()

    valeurs = _valeurs(devis_btp)
    assert valeurs['type_de_chantier'] == libelle
    assert valeurs['type_de_chantier'] != code


def test_un_chantier_sans_metier_n_imprime_rien(devis_btp, chantier):
    """Et surtout pas « Non précisé », qui occuperait le cadre.

    Vérifié SUR L'ADAPTATEUR et non seulement sur le dictionnaire :
    `valeurs_du_devis` n'appelle le libellé que si le code est non vide,
    si bien qu'un adaptateur qui renverrait « Non précisé » resterait
    invisible par ce chemin-là — jusqu'au jour où le moteur changerait
    cette garde.
    """
    from apps.btp.devis_pdf import DevisBTPPourImpression

    assert chantier.metier == ''
    assert _valeurs(devis_btp)['type_de_chantier'] == ''
    assert DevisBTPPourImpression(
        devis_btp).get_type_de_chantier_display() == ''


def test_aucun_delai_de_paiement_n_est_invente(devis_btp):
    """Un devis BTP n'en porte pas : imprimer « 30 » promettrait au
    client un délai que personne ne lui a accordé."""
    assert _valeurs(devis_btp)['delai_paiement'] == ''


def test_une_designation_sur_plusieurs_lignes_est_repliee(devis_btp):
    """Le cadre des fournitures est un bloc d'une ligne PAR ARTICLE.

    Un retour à la ligne dans la désignation y ajoute une ligne de plus,
    et la quantité imprimée se retrouve en face du mauvais article.
    """
    _ligne(devis_btp, description='Carrelage grès\n20 × 20 cm')

    bloc = _valeurs(devis_btp)['designation_fournitures']
    assert bloc.count('\n') == 0
    assert 'Carrelage grès 20 × 20 cm' in bloc


def test_un_devis_sans_chantier_s_imprime_quand_meme(entreprise, acheteur,
                                                     modele):
    """Un devis de prospection n'a pas de chantier : les cadres du
    chantier restent vides, le devis sort."""
    from apps.btp.devis_pdf import remplir_le_modele
    from apps.btp.models import BTPQuote

    libre = BTPQuote.objects.create(
        company=entreprise, customer=acheteur, number='DEVBTP-0099',
        issue_date=date(2027, 3, 2))
    _ligne(libre, quantite='1', prix='50')

    valeurs = _valeurs(libre)
    assert valeurs['lieu_du_chantier'] == ''
    assert valeurs['delais'] == ''
    assert valeurs['taches_principales'] == ''
    assert valeurs['type_de_chantier'] == ''

    _champ(modele, 'numero_devis')
    octets = remplir_le_modele(libre, modele).getvalue()
    assert octets.startswith(b'%PDF')


# ─── 6. L'ECRAN ──────────────────────────────────────────────────────────────

def test_la_vue_rend_un_pdf(connecte, devis_btp, modele):
    _ligne(devis_btp)
    _champ(modele, 'numero_devis')

    reponse = connecte.get(reverse('btp:quote_pdf', args=[devis_btp.pk]))
    assert reponse.status_code == 200
    assert reponse['Content-Type'] == 'application/pdf'
    assert reponse.content.startswith(b'%PDF')
    assert 'DEVBTP-0042' in reponse['Content-Disposition']


def test_sans_modele_actif_l_ecran_le_dit_au_lieu_de_tomber(connecte,
                                                            devis_btp):
    """Une erreur 500 au moment d'imprimer n'explique rien."""
    reponse = connecte.get(
        reverse('btp:quote_pdf', args=[devis_btp.pk]), follow=True)
    assert reponse.status_code == 200
    bandeaux = [m.message for m in reponse.context['messages']]
    assert any('aucun mod' in b.lower() for b in bandeaux)


def test_le_devis_d_une_autre_entreprise_est_introuvable(connecte, modele):
    from apps.btp.models import BTPQuote
    from apps.core.models import Company
    from apps.crm.models import Customer

    autre = Company.objects.create(name='Voisin SA', slug='voisin-sa')
    client_autre = Customer.objects.create(company=autre, name='M. Voisin')
    devis_autre = BTPQuote.objects.create(
        company=autre, customer=client_autre, number='DEVBTP-9999',
        issue_date=date(2027, 3, 2))

    reponse = connecte.get(reverse('btp:quote_pdf', args=[devis_autre.pk]))
    assert reponse.status_code == 404


def test_un_modele_d_une_autre_entreprise_n_est_pas_utilise(
        connecte, devis_btp, modele):
    """`?modele=` ne doit pas ouvrir le papier à en-tête du voisin."""
    from apps.core.models import Company
    from apps.sales.models import QuoteTemplate

    autre = Company.objects.create(name='Voisin SA', slug='voisin-sa')
    etranger = QuoteTemplate.objects.create(
        company=autre, name='Papier du voisin', is_default=True)

    _ligne(devis_btp)
    _champ(modele, 'numero_devis')
    reponse = connecte.get(
        reverse('btp:quote_pdf', args=[devis_btp.pk])
        + f'?modele={etranger.pk}')
    # Repli sur le modele de l'entreprise, et non 500 ni papier etranger.
    assert reponse.status_code == 200
    assert reponse.content.startswith(b'%PDF')


@pytest.mark.parametrize('adresse', ['detail', 'liste', 'chantier'])
def test_le_bouton_pdf_est_a_l_ecran(connecte, devis_btp, chantier, adresse):
    cibles = {
        'detail': reverse('btp:quote_detail', args=[devis_btp.pk]),
        'liste': reverse('btp:quote_list'),
        'chantier': (reverse('btp:project_detail', args=[chantier.pk])
                     + '?tab=quotes'),
    }
    corps = connecte.get(cibles[adresse]).content.decode()
    assert reverse('btp:quote_pdf', args=[devis_btp.pk]) in corps


# ─── 7. DE BOUT EN BOUT : LE CHANTIER, PUIS LE PDF ───────────────────────────

def test_un_devis_repris_du_chantier_sort_rempli(connecte, chantier, modele,
                                                 entreprise, acheteur):
    """LE PARCOURS COMPLET, tel que l'exploitant le fait.

    On crée le devis depuis le chantier — la reprise écrit les lignes —
    puis on l'imprime. Les fournitures, les heures et les étapes doivent
    se retrouver dans le PDF, sans aucune saisie supplémentaire.
    """
    from apps.btp.models import (BTPQuote, ProjectLabour, ProjectPlanStep,
                                 ProjectSupply)

    ProjectSupply.objects.create(
        project=chantier, description='Carrelage', quantity=Decimal('2'),
        unit_price=Decimal('10'), purchase_date=date(2027, 3, 2),
        material=_article(entreprise, kind='material', vente='30'))
    ProjectLabour.objects.create(
        project=chantier, description='Macon', hours=Decimal('8'),
        hourly_rate=Decimal('40'), work_date=date(2027, 3, 2))
    ProjectPlanStep.objects.create(project=chantier, name='Depose', order=1)

    reponse = connecte.post(reverse('btp:quote_create'), {
        'status': 'draft', 'issue_date': '2027-03-02', 'notes': '',
        'subject': 'Renovation', 'project': str(chantier.pk),
        'customer': str(acheteur.pk), 'reprendre_fournitures': 'on',
        'reprendre_main_doeuvre': 'on', 'reprendre_etapes': 'on'},
        follow=True)
    assert reponse.status_code == 200

    devis = BTPQuote.objects.get(company=entreprise)
    for cle in ('designation_materiels', 'designation_actions',
                'taches_principales', 'total_ht'):
        _champ(modele, cle, y=700 - 40 * len(cle) % 300)

    from apps.btp.devis_pdf import remplir_le_modele
    texte = _texte_du_pdf(
        remplir_le_modele(devis, modele).getvalue()).replace(' ', ' ')

    assert 'Carrelage' in texte          # la fourniture, au prix de VENTE
    assert 'Macon' in texte              # les heures
    assert 'Depose' in texte             # l'etape, en tache principale
    assert devis.total_ht == Decimal('380.00')   # 2 × 30 + 8 × 40
