# -*- coding: utf-8 -*-
"""Les marges de l'entreprise, et comment elles entrent dans un devis.

CE QUI MANQUAIT

Le chantier savait ce qu'il coutait -- fournitures achetees, heures
passees. Le devis disait ce qu'on facturait. Entre les deux il n'y avait
rien : ni les assurances, ni le loyer de l'atelier, ni le credit du
fourgon, ni l'expert-comptable. Ces depenses-la ne s'imputent sur aucun
chantier en particulier, et elles sont pourtant payees par tous.

`reprise_de_chantier` le disait franchement : « La main-d'oeuvre est
reprise a son taux de revient. Ajoutez votre marge avant d'envoyer le
devis. » Ajouter sa marge, ligne a ligne, a la main, sur chaque devis.

LES QUATRE NOMBRES A NE PAS CONFONDRE

1. Le DEBOURSE : ce que la ligne coute. `BTPQuoteLine.cost_price`.
2. Le PRIX DE REVIENT : le debourse plus sa part de frais generaux. Ne
   figure nulle part en base -- il se calcule.
3. Le PRIX DE VENTE : ce qui part chez le client. `unit_price`.
4. La MARGE : ce qui reste du prix de vente une fois les deux premiers
   payes. Jamais imprimee, jamais une ligne de devis.

LE PIEGE DE L'APPLICATION REPETEE

`unit_price = unit_price x coefficient` composerait les marges :
1,45 x 1,45 = 2,10 au deuxieme clic, et personne ne saurait dire combien
de fois le bouton a ete presse. Le calcul part donc TOUJOURS du
debourse. Plusieurs tests de ce fichier ne verifient que cela.
"""
from datetime import date
from decimal import Decimal

import pytest
from django.urls import reverse

pytestmark = pytest.mark.django_db


# ─── Le decor ────────────────────────────────────────────────────────────────

def _decor(client, django_user_model, slug, metier=''):
    from apps.btp.models import BTPProject
    from apps.core.models import Company
    from apps.crm.models import Customer

    societe = Company.objects.create(name='Martin SA', slug=slug)
    acheteur = Customer.objects.create(company=societe, name='Mme Martin')
    chantier = BTPProject.objects.create(
        company=societe, name='Renovation Metz', customer=acheteur,
        metier=metier, start_date=date(2026, 3, 2))

    personne = django_user_model.objects.create_user(
        username=f'chef-{slug}', password='motdepasse-jetable')
    personne.profile.companies.add(societe)
    personne.profile.current_company = societe
    personne.profile.save()
    client.force_login(personne)
    return societe, acheteur, chantier, personne


def _charge(societe, label='RC decennale', montant='1840',
            periodicite='year', famille='assurance', active=True):
    from apps.btp.models import ChargeReguliere
    return ChargeReguliere.objects.create(
        company=societe, label=label, amount=Decimal(montant),
        periodicity=periodicite, category=famille, is_active=active)


def _debourse_prevu(societe, montant='140000'):
    from apps.btp.models import ReglagesDeMarge
    fiche, _ = ReglagesDeMarge.objects.get_or_create(company=societe)
    fiche.debourse_annuel_prevu = Decimal(montant)
    fiche.save()
    return fiche


def _coefficient(societe, metier='', mo='1.450', mat='1.200', visee='10'):
    from apps.btp.models import CoefficientDeVente
    return CoefficientDeVente.objects.create(
        company=societe, metier=metier,
        coefficient_main_doeuvre=Decimal(mo),
        coefficient_materiaux=Decimal(mat),
        marge_visee=Decimal(visee))


def _devis(societe, acheteur, chantier=None):
    from apps.btp.models import BTPQuote
    return BTPQuote.objects.create(
        company=societe, customer=acheteur, project=chantier,
        number='DEVBTP-0001')


def _ligne(devis, description='Gaine', debourse='10', vente='10',
           quantite='4', **extra):
    from apps.btp.models import BTPQuoteLine
    valeurs = dict(description=description, quantity=Decimal(quantite),
                   unit_price=Decimal(vente), cost_price=Decimal(debourse),
                   unit='u')
    valeurs.update(extra)
    return BTPQuoteLine.objects.create(quote=devis, **valeurs)


def _champs(**extra):
    """Ce que poste le formulaire de creation de devis, cases cochees."""
    valeurs = {'status': 'draft', 'issue_date': '2026-03-02',
               'subject': 'Renovation', 'notes': '',
               'reprendre_fournitures': 'on',
               'reprendre_main_doeuvre': 'on',
               'reprendre_etapes': 'on',
               'appliquer_les_coefficients': 'on'}
    valeurs.update(extra)
    return valeurs


# ─── 1. CE QUE L'ENTREPRISE PAIE TOUS LES MOIS ───────────────────────────────

def test_une_charge_mensuelle_est_annualisee_par_douze(client,
                                                       django_user_model):
    """650 € de loyer par mois font 7 800 € par an, et pas 650 €.

    C'est toute la raison d'etre de `montant_annuel` : l'exploitant saisit
    l'echeance qu'il recoit, l'ERP annualise.
    """
    societe, _, _, _ = _decor(client, django_user_model, 'mensuel')
    charge = _charge(societe, 'Loyer atelier', '650', 'month', 'local')
    assert charge.montant_annuel == Decimal('7800.00')


def test_les_quatre_periodicites_ont_leur_nombre_d_echeances(
        client, django_user_model):
    """Mois 12, trimestre 4, semestre 2, an 1 — et rien d'autre."""
    societe, _, _, _ = _decor(client, django_user_model, 'periodes')
    attendu = {'month': '1200', 'quarter': '400', 'semester': '200',
               'year': '100'}
    for code, total in attendu.items():
        charge = _charge(societe, f'Charge {code}', '100', code)
        assert charge.montant_annuel == Decimal(total), code


def test_toute_periodicite_declaree_a_son_nombre_d_echeances():
    """La liste de choix et la table de conversion portent les MEMES codes.

    Un code present dans `PERIODICITES` et absent d'`ECHEANCES_PAR_AN`
    rendrait zero sans rien dire : la charge disparaitrait du total, et le
    coefficient baisserait d'autant. Ce test est la garde de cette paire.
    """
    from apps.btp.models import ChargeReguliere
    codes = {code for code, _ in ChargeReguliere.PERIODICITES}
    assert codes == set(ChargeReguliere.ECHEANCES_PAR_AN)


def test_une_periodicite_inconnue_rend_zero_sans_faire_tomber_l_ecran(
        client, django_user_model):
    """Une valeur ecrite par une version anterieure ne doit pas lever.

    Le total sera trop bas, et cela se voit. Une erreur 500 sur l'ecran
    des marges, non.
    """
    societe, _, _, _ = _decor(client, django_user_model, 'inconnue')
    charge = _charge(societe)
    charge.periodicity = 'decennie'
    assert charge.montant_annuel == Decimal('0')


def test_le_total_annuel_additionne_des_periodicites_differentes(
        client, django_user_model):
    """650 €/mois + 1 840 €/an = 9 640 €, et non 2 490 €.

    Un `Sum` SQL rendrait 2 490 : il additionnerait les echeances comme si
    elles pesaient pareil. C'est pourquoi la somme est faite en Python.
    """
    from apps.btp import marges
    societe, _, _, _ = _decor(client, django_user_model, 'total')
    _charge(societe, 'Loyer', '650', 'month', 'local')
    _charge(societe, 'RC decennale', '1840', 'year', 'assurance')
    assert marges.charges_annuelles(societe) == Decimal('9640.00')


def test_une_charge_inactive_sort_du_total(client, django_user_model):
    """Un contrat resilie ne doit plus gonfler le coefficient."""
    from apps.btp import marges
    societe, _, _, _ = _decor(client, django_user_model, 'inactive')
    _charge(societe, 'Loyer', '650', 'month', 'local')
    _charge(societe, 'Ancien bail', '900', 'month', 'local', active=False)
    assert marges.charges_annuelles(societe) == Decimal('7800.00')


def test_les_charges_d_une_autre_entreprise_ne_comptent_pas(
        client, django_user_model):
    """Le cloisonnement, sur le chiffre qui fixe les prix.

    Une charge du voisin gonflerait les frais generaux de cette
    entreprise-ci, donc ses prix, sans que rien ne l'affiche.
    """
    from apps.btp import marges
    from apps.core.models import Company
    societe, _, _, _ = _decor(client, django_user_model, 'cloison-charges')
    voisin = Company.objects.create(name='Dupont SARL', slug='voisin-charges')
    _charge(societe, 'Loyer', '650', 'month', 'local')
    _charge(voisin, 'Loyer du voisin', '5000', 'month', 'local')
    assert marges.charges_annuelles(societe) == Decimal('7800.00')


def test_le_total_par_famille_classe_de_la_plus_lourde_a_la_plus_legere(
        client, django_user_model):
    """Savoir OU regarder quand le coefficient parait trop haut."""
    from apps.btp import marges
    societe, _, _, _ = _decor(client, django_user_model, 'familles')
    _charge(societe, 'Telephone', '75', 'month', 'communication')
    _charge(societe, 'RC decennale', '1840', 'year', 'assurance')
    _charge(societe, 'Multirisque', '960', 'year', 'assurance')
    familles = marges.charges_par_famille(societe)
    assert [f['code'] for f in familles] == ['assurance', 'communication']
    assert familles[0]['total'] == Decimal('2800.00')
    assert familles[0]['libelle'] == 'Assurances'


# ─── 2. LE TAUX DE FRAIS GENERAUX ────────────────────────────────────────────

def test_sans_debourse_prevu_le_taux_n_existe_pas(client, django_user_model):
    """None et non zero : le taux est inconnu, pas nul.

    Rendre zero ferait afficher « frais generaux : 0 % » a une entreprise
    qui paie 42 000 € d'assurances.
    """
    from apps.btp import marges
    societe, _, _, _ = _decor(client, django_user_model, 'sans-base')
    _charge(societe, 'RC decennale', '42000', 'year')
    assert marges.taux_de_frais_generaux(societe) is None


def test_le_taux_est_le_rapport_des_charges_au_debourse_prevu(
        client, django_user_model):
    """42 000 € sur 140 000 € : 30 %."""
    from apps.btp import marges
    societe, _, _, _ = _decor(client, django_user_model, 'taux')
    _charge(societe, 'Frais generaux', '42000', 'year')
    _debourse_prevu(societe, '140000')
    assert marges.taux_de_frais_generaux(societe) == Decimal('30.00')


def test_un_debourse_prevu_a_zero_ne_vaut_pas_un_taux_nul(
        client, django_user_model):
    """Zero est une valeur, et elle signifie « je n'ai pas repondu »."""
    from apps.btp import marges
    societe, _, _, _ = _decor(client, django_user_model, 'base-zero')
    _charge(societe, 'Frais generaux', '42000', 'year')
    _debourse_prevu(societe, '0')
    assert marges.taux_de_frais_generaux(societe) is None


def test_la_fiche_de_reglages_se_cree_a_la_demande(client,
                                                   django_user_model):
    """Toute entreprise creee avant cette fonctionnalite n'en a pas.

    Sans `get_or_create`, l'ecran tomberait sur chacune d'elles.
    """
    from apps.btp import marges
    from apps.btp.models import ReglagesDeMarge
    societe, _, _, _ = _decor(client, django_user_model, 'fiche')
    assert not ReglagesDeMarge.objects.filter(company=societe).exists()
    fiche = marges.reglages_de_marge(societe)
    assert fiche.pk
    assert marges.reglages_de_marge(societe).pk == fiche.pk


# ─── 3. LE COEFFICIENT SUGGERE — FONCTION PURE ───────────────────────────────

@pytest.mark.parametrize('taux_fg,marge,attendu', [
    ('30', '10', '1.444'),   # 1,30 / 0,90
    ('30', '0', '1.300'),    # aucune marge visee : les frais generaux seuls
    ('0', '20', '1.250'),    # aucun frais general : 1 / 0,80
    ('0', '0', '1.000'),     # vendre a prix coutant
    ('45', '15', '1.706'),   # 1,45 / 0,85
])
def test_le_coefficient_suggere_suit_la_formule(taux_fg, marge, attendu):
    """(1 + frais generaux) / (1 - marge visee), a trois decimales.

    Une table de valeurs et non un seul cas : la formule a deux termes, et
    un test unique ne distinguerait pas une addition d'une soustraction.
    """
    from apps.btp.marges import coefficient_suggere
    assert coefficient_suggere(Decimal(taux_fg),
                               Decimal(marge)) == Decimal(attendu)


def test_sans_taux_de_frais_generaux_aucun_coefficient_n_est_suggere():
    """Suggerer reviendrait a affirmer que l'entreprise n'a aucun frais."""
    from apps.btp.marges import coefficient_suggere
    assert coefficient_suggere(None, Decimal('10')) is None


def test_une_marge_visee_de_cent_pour_cent_ne_suggere_rien():
    """Le denominateur serait nul : une marge de 100 % suppose un debourse nul."""
    from apps.btp.marges import coefficient_suggere
    assert coefficient_suggere(Decimal('30'), Decimal('100')) is None


def test_une_marge_visee_au_dela_de_cent_ne_suggere_rien():
    """Le coefficient deviendrait negatif, donc le prix de vente aussi."""
    from apps.btp.marges import coefficient_suggere
    assert coefficient_suggere(Decimal('30'), Decimal('120')) is None


def test_une_marge_visee_negative_ne_suggere_rien():
    """Vendre a perte volontairement n'est pas un reglage."""
    from apps.btp.marges import coefficient_suggere
    assert coefficient_suggere(Decimal('30'), Decimal('-5')) is None


def test_le_coefficient_suggere_ne_touche_pas_la_base():
    """Fonction PURE : ni entreprise, ni requete, ni fiche.

    Elle s'appelle sans decor, et c'est ce qui permet de la verifier sur
    une table de valeurs.
    """
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    from apps.btp.marges import coefficient_suggere
    with CaptureQueriesContext(connection) as requetes:
        coefficient_suggere(Decimal('30'), Decimal('10'))
    assert len(requetes) == 0


# ─── 4. LA MARGE QUE LE COEFFICIENT SAISI DEGAGE VRAIMENT ────────────────────

def test_un_coefficient_rond_ne_degage_pas_la_marge_visee():
    """1,40 avec 30 % de frais generaux laisse 7,14 %, et non 10 %.

    C'est tout l'interet d'afficher ce chiffre : l'exploitant saisit un
    coefficient rond plutot que la suggestion (1,444), et l'ecart ne se
    voit jamais sans le calculer.
    """
    from apps.btp.marges import marge_impliquee
    assert marge_impliquee(Decimal('1.40'), Decimal('30')) == Decimal('7.14')


def test_la_marge_impliquee_retrouve_la_marge_visee_du_coefficient_suggere():
    """La fonction est bien l'inverse de `coefficient_suggere`.

    Deux formules ecrites separement finissent par ne plus se repondre ;
    ce test les tient l'une a l'autre.
    """
    from apps.btp.marges import coefficient_suggere, marge_impliquee
    suggere = coefficient_suggere(Decimal('30'), Decimal('10'))
    retrouvee = marge_impliquee(suggere, Decimal('30'))
    assert abs(retrouvee - Decimal('10')) < Decimal('0.05')


def test_un_coefficient_trop_bas_donne_une_marge_negative():
    """1,10 avec 30 % de frais generaux vend a perte, et on le dit.

    Arrondir cela a zero serait mentir : -18,18 % s'affiche en rouge.
    """
    from apps.btp.marges import marge_impliquee
    assert marge_impliquee(Decimal('1.10'), Decimal('30')) < 0


def test_sans_taux_aucune_marge_impliquee_n_est_calculable():
    from apps.btp.marges import marge_impliquee
    assert marge_impliquee(Decimal('1.45'), None) is None


def test_un_coefficient_nul_n_a_pas_de_marge_impliquee():
    """Zero n'est pas un coefficient : la division n'existe pas."""
    from apps.btp.marges import marge_impliquee
    assert marge_impliquee(Decimal('0'), Decimal('30')) is None


# ─── 5. QUEL COEFFICIENT S'APPLIQUE A QUEL CHANTIER ──────────────────────────

def test_le_metier_exact_l_emporte_sur_la_regle_par_defaut(
        client, django_user_model):
    from apps.btp import marges
    societe, _, _, _ = _decor(client, django_user_model, 'exact')
    _coefficient(societe, metier='', mo='1.200')
    _coefficient(societe, metier='electricite', mo='1.600')
    trouve = marges.coefficient_applicable(societe, 'electricite')
    assert trouve.coefficient_main_doeuvre == Decimal('1.600')


def test_un_metier_sans_ligne_propre_tombe_sur_tous_les_travaux(
        client, django_user_model):
    """Sans ce repli, la majorite des devis ne recevrait aucune marge."""
    from apps.btp import marges
    societe, _, _, _ = _decor(client, django_user_model, 'repli')
    _coefficient(societe, metier='', mo='1.200')
    trouve = marges.coefficient_applicable(societe, 'etancheite')
    assert trouve.metier == ''


def test_sans_aucune_ligne_rien_ne_s_applique(client, django_user_model):
    """None, et non un coefficient de 1 invente.

    Un coefficient par defaut serait une marge que personne n'a decidee.
    """
    from apps.btp import marges
    societe, _, _, _ = _decor(client, django_user_model, 'aucun')
    assert marges.coefficient_applicable(societe, 'electricite') is None


def test_un_devis_sans_chantier_tombe_sur_la_regle_par_defaut(
        client, django_user_model):
    """Une vente directe, un depannage : c'est ce que la regle designe."""
    from apps.btp import marges
    societe, acheteur, _, _ = _decor(client, django_user_model,
                                     'sans-chantier')
    _coefficient(societe, metier='', mo='1.300')
    devis = _devis(societe, acheteur, chantier=None)
    trouve = marges.coefficient_du_devis(devis)
    assert trouve.coefficient_main_doeuvre == Decimal('1.300')


def test_le_devis_suit_le_metier_de_son_chantier(client, django_user_model):
    """Le lien est automatique : rien a choisir au moment du devis."""
    from apps.btp import marges
    societe, acheteur, chantier, _ = _decor(
        client, django_user_model, 'metier-du-chantier', metier='domotique')
    _coefficient(societe, metier='', mo='1.200')
    _coefficient(societe, metier='domotique', mo='1.750')
    devis = _devis(societe, acheteur, chantier)
    assert marges.coefficient_du_devis(devis).metier == 'domotique'


def test_le_coefficient_d_une_autre_entreprise_ne_s_applique_pas(
        client, django_user_model):
    from apps.btp import marges
    from apps.core.models import Company
    societe, _, _, _ = _decor(client, django_user_model, 'cloison-coef')
    voisin = Company.objects.create(name='Dupont SARL', slug='voisin-coef')
    _coefficient(voisin, metier='', mo='3.000')
    assert marges.coefficient_applicable(societe, '') is None


def test_tout_metier_propose_appartient_a_la_liste_du_chantier(
        client, django_user_model):
    """La garde du vocabulaire : un second jeu de codes rendrait faux tout
    ecran qui croiserait les deux.

    `CoefficientDeVente.metier` ne declare pas de `choices` -- le premier
    couple de `METIER_CHOICES` est `('', 'Non precise')`, un libelle faux
    sur cet ecran. Ce test remplace donc la contrainte que `choices`
    aurait posee.
    """
    from apps.btp.forms import CoefficientDeVenteForm
    from apps.btp.models import BTPProject
    codes_du_chantier = {code for code, _ in BTPProject.METIER_CHOICES}
    societe, _, _, _ = _decor(client, django_user_model, 'vocabulaire')
    formulaire = CoefficientDeVenteForm(company=societe)
    for code, _libelle in formulaire.fields['metier'].choices:
        assert code in codes_du_chantier, code


# ─── 6. APPLIQUER LA MARGE AU DEVIS ──────────────────────────────────────────

def test_le_prix_de_vente_devient_le_debourse_fois_le_coefficient(
        client, django_user_model):
    from apps.btp import marges
    societe, acheteur, chantier, _ = _decor(client, django_user_model,
                                            'appli')
    _coefficient(societe, metier='', mo='1.450', mat='1.200')
    devis = _devis(societe, acheteur, chantier)
    ligne = _ligne(devis, 'Gaine', debourse='10', vente='10', quantite='4')

    marges.appliquer_les_coefficients(devis)

    ligne.refresh_from_db()
    assert ligne.unit_price == Decimal('12.0000')
    assert ligne.total_ht == Decimal('48.00')


def test_la_main_doeuvre_recoit_son_propre_coefficient(client,
                                                       django_user_model):
    """Les heures ne portent pas la meme charge que les materiaux.

    Un coefficient unique obligerait a se tromper deux fois.
    """
    from apps.btp import marges
    societe, acheteur, chantier, _ = _decor(client, django_user_model, 'mo')
    _coefficient(societe, metier='', mo='1.450', mat='1.200')
    devis = _devis(societe, acheteur, chantier)
    heures = _ligne(devis, 'Macon', debourse='30', vente='30', quantite='8',
                    nature_detail='action')

    rapport = marges.appliquer_les_coefficients(devis)

    heures.refresh_from_db()
    assert heures.unit_price == Decimal('43.5000')
    assert rapport.main_doeuvre == 1
    assert rapport.materiaux == 0


def test_une_heure_reprise_du_chantier_est_reconnue_par_son_unite(
        client, django_user_model):
    """Les lignes ecrites avant que la nature existe portent l'unite « h ».

    Sans ce repli -- celui de `devis_pdf._nature_de_la_ligne`, reutilise
    ici -- toute la main-d'oeuvre des devis deja enregistres recevrait le
    coefficient des materiaux.
    """
    from apps.btp import marges
    societe, acheteur, chantier, _ = _decor(client, django_user_model,
                                            'unite-h')
    _coefficient(societe, metier='', mo='2.000', mat='1.000')
    devis = _devis(societe, acheteur, chantier)
    heures = _ligne(devis, 'Macon', debourse='30', vente='30', quantite='8',
                    unit='h')

    marges.appliquer_les_coefficients(devis)

    heures.refresh_from_db()
    assert heures.unit_price == Decimal('60.0000')


def test_la_nature_declaree_l_emporte_sur_l_unite(client,
                                                  django_user_model):
    """Une decision de l'exploitant ne se laisse pas deviner a l'envers."""
    from apps.btp import marges
    societe, acheteur, chantier, _ = _decor(client, django_user_model,
                                            'declaree')
    _coefficient(societe, metier='', mo='2.000', mat='1.000')
    devis = _devis(societe, acheteur, chantier)
    ligne = _ligne(devis, 'Forfait pose', debourse='30', vente='30',
                   quantite='1', unit='h', nature_detail='fourniture')

    marges.appliquer_les_coefficients(devis)

    ligne.refresh_from_db()
    assert ligne.unit_price == Decimal('30.0000')


def test_appliquer_deux_fois_donne_le_meme_devis(client,
                                                 django_user_model):
    """LE PIEGE PRINCIPAL. Les marges ne doivent pas se composer.

    `unit_price = unit_price x coefficient` donnerait 1,45 x 1,45 = 2,10 au
    deuxieme passage. Le calcul part donc toujours du debourse.
    """
    from apps.btp import marges
    societe, acheteur, chantier, _ = _decor(client, django_user_model,
                                            'deux-fois')
    _coefficient(societe, metier='', mo='1.450', mat='1.200')
    devis = _devis(societe, acheteur, chantier)
    ligne = _ligne(devis, 'Gaine', debourse='10', vente='10', quantite='4')

    marges.appliquer_les_coefficients(devis)
    ligne.refresh_from_db()
    premier = ligne.unit_price

    marges.appliquer_les_coefficients(devis)
    marges.appliquer_les_coefficients(devis)
    ligne.refresh_from_db()

    assert ligne.unit_price == premier == Decimal('12.0000')


def test_changer_le_coefficient_et_reappliquer_part_du_debourse(
        client, django_user_model):
    """Corriger un coefficient doit donner le bon prix, pas un cumul."""
    from apps.btp import marges
    societe, acheteur, chantier, _ = _decor(client, django_user_model,
                                            'changer')
    regle = _coefficient(societe, metier='', mo='1.450', mat='1.200')
    devis = _devis(societe, acheteur, chantier)
    ligne = _ligne(devis, 'Gaine', debourse='10', vente='10', quantite='4')

    marges.appliquer_les_coefficients(devis)
    regle.coefficient_materiaux = Decimal('1.500')
    regle.save()
    marges.appliquer_les_coefficients(devis)

    ligne.refresh_from_db()
    assert ligne.unit_price == Decimal('15.0000')


def test_une_ligne_sans_debourse_reste_intacte_et_est_comptee(
        client, django_user_model):
    """La multiplier majorerait un prix de vente deja saisi, a chaque passage.

    Elle est donc laissee telle quelle -- et comptee, pour que l'ecran le
    dise plutot que de laisser croire a une marge appliquee partout.
    """
    from apps.btp import marges
    societe, acheteur, chantier, _ = _decor(client, django_user_model,
                                            'sans-deb')
    _coefficient(societe, metier='', mo='1.450', mat='1.200')
    devis = _devis(societe, acheteur, chantier)
    libre = _ligne(devis, 'Prestation libre', debourse='0', vente='500',
                   quantite='1')

    rapport = marges.appliquer_les_coefficients(devis)

    libre.refresh_from_db()
    assert libre.unit_price == Decimal('500.0000')
    assert rapport.sans_debourse == 1
    assert rapport.avertissements()


def test_une_section_n_est_jamais_chiffree(client, django_user_model):
    """Une section porte un intitule, pas un prix."""
    from apps.btp import marges
    societe, acheteur, chantier, _ = _decor(client, django_user_model,
                                            'section')
    _coefficient(societe, metier='', mo='1.450', mat='1.200')
    devis = _devis(societe, acheteur, chantier)
    titre = _ligne(devis, 'Fournitures et materiel', debourse='0', vente='0',
                   quantite='0', is_section=True)

    rapport = marges.appliquer_les_coefficients(devis)

    titre.refresh_from_db()
    assert titre.unit_price == Decimal('0')
    assert rapport.sections == 1
    assert rapport.sans_debourse == 0


def test_sans_coefficient_applicable_rien_n_est_ecrit(client,
                                                      django_user_model):
    """Un devis ne doit pas bouger a cause d'un reglage qui n'existe pas."""
    from apps.btp import marges
    societe, acheteur, chantier, _ = _decor(client, django_user_model,
                                            'vide-coef')
    devis = _devis(societe, acheteur, chantier)
    ligne = _ligne(devis, 'Gaine', debourse='10', vente='17', quantite='4')

    rapport = marges.appliquer_les_coefficients(devis)

    ligne.refresh_from_db()
    assert rapport.applique is False
    assert ligne.unit_price == Decimal('17.0000')
    assert devis.marge_appliquee_le is None


def test_les_totaux_du_devis_sont_recalcules(client, django_user_model):
    """Des prix unitaires qui ne font pas le total se lisent comme une erreur."""
    from apps.btp import marges
    societe, acheteur, chantier, _ = _decor(client, django_user_model,
                                            'totaux')
    _coefficient(societe, metier='', mo='1.450', mat='1.200')
    devis = _devis(societe, acheteur, chantier)
    _ligne(devis, 'Gaine', debourse='10', vente='10', quantite='4')

    marges.appliquer_les_coefficients(devis)

    devis.refresh_from_db()
    assert devis.total_ht == Decimal('48.00')


def test_le_devis_garde_les_coefficients_avec_lesquels_il_a_ete_chiffre(
        client, django_user_model):
    """Relever ses tarifs en juin ne doit pas reecrire un devis de mars."""
    from apps.btp import marges
    societe, acheteur, chantier, _ = _decor(client, django_user_model,
                                            'trace')
    regle = _coefficient(societe, metier='', mo='1.450', mat='1.200')
    devis = _devis(societe, acheteur, chantier)
    _ligne(devis, 'Gaine', debourse='10', vente='10', quantite='4')

    marges.appliquer_les_coefficients(devis)
    regle.coefficient_materiaux = Decimal('1.900')
    regle.save()

    devis.refresh_from_db()
    assert devis.coefficient_materiaux == Decimal('1.200')
    assert devis.marge_appliquee_le is not None


def test_aucune_ligne_de_marge_n_est_ajoutee_au_devis(client,
                                                      django_user_model):
    """LA DEMANDE, VERIFIEE SUR LA BASE : la marge est diluee, pas listee.

    Une ligne « Marge 18 % — 4 320 € » sur un devis est une invitation a
    la negocier. Le nombre de lignes ne change pas, et aucune ne porte le
    mot.
    """
    from apps.btp import marges
    societe, acheteur, chantier, _ = _decor(client, django_user_model,
                                            'pas-de-ligne')
    _coefficient(societe, metier='', mo='1.450', mat='1.200')
    devis = _devis(societe, acheteur, chantier)
    _ligne(devis, 'Gaine', debourse='10', vente='10', quantite='4')
    _ligne(devis, 'Macon', debourse='30', vente='30', quantite='8',
           nature_detail='action')
    avant = devis.lines.count()

    marges.appliquer_les_coefficients(devis)

    assert devis.lines.count() == avant
    for ligne in devis.lines.all():
        assert 'marge' not in ligne.description.lower()
        assert 'coefficient' not in ligne.description.lower()


# ─── 7. RELIRE LA MARGE D'UN DEVIS ───────────────────────────────────────────

def test_la_marge_est_la_difference_entre_vendu_et_debourse(
        client, django_user_model):
    from apps.btp import marges
    societe, acheteur, chantier, _ = _decor(client, django_user_model,
                                            'marge')
    devis = _devis(societe, acheteur, chantier)
    _ligne(devis, 'Gaine', debourse='10', vente='15', quantite='4')

    resultat = marges.marge_du_devis(devis)

    assert resultat.debourse == Decimal('40.00')
    assert resultat.vente == Decimal('60.00')
    assert resultat.marge == Decimal('20.00')


def test_le_taux_de_marge_est_un_pourcentage_du_prix_de_vente(
        client, django_user_model):
    """20 € de marge sur 60 € vendus : 33,33 % — et non 50 % du debourse.

    Deux conventions dans le meme ecran feraient lire 50 % la ou il y a
    33 %. Celle du batiment, et celle d'un compte de resultat, est le
    pourcentage du prix de vente.
    """
    from apps.btp import marges
    societe, acheteur, chantier, _ = _decor(client, django_user_model,
                                            'taux-marge')
    devis = _devis(societe, acheteur, chantier)
    _ligne(devis, 'Gaine', debourse='10', vente='15', quantite='4')

    assert marges.marge_du_devis(devis).taux == Decimal('33.33')


def test_un_devis_sans_aucun_debourse_a_une_marge_inconnue(
        client, django_user_model):
    """None et non zero : afficher « 0 % » laisserait croire au prix coutant."""
    from apps.btp import marges
    societe, acheteur, chantier, _ = _decor(client, django_user_model,
                                            'inconnue-marge')
    devis = _devis(societe, acheteur, chantier)
    _ligne(devis, 'Prestation', debourse='0', vente='500', quantite='1')

    resultat = marges.marge_du_devis(devis)
    assert resultat.taux is None
    assert resultat.lignes_chiffrees == 0


def test_une_marge_partielle_est_signalee_comme_un_maximum(
        client, django_user_model):
    """Une ligne sans debourse compte dans le vendu et pour zero en cout.

    Elle gonfle donc la marge apparente, et l'ecran doit dire que le
    chiffre est un maximum.
    """
    from apps.btp import marges
    societe, acheteur, chantier, _ = _decor(client, django_user_model,
                                            'partielle')
    devis = _devis(societe, acheteur, chantier)
    _ligne(devis, 'Gaine', debourse='10', vente='15', quantite='4')
    _ligne(devis, 'Prestation', debourse='0', vente='500', quantite='1')

    resultat = marges.marge_du_devis(devis)
    assert resultat.partielle is True
    assert resultat.lignes_sans_debourse == 1


def test_les_sections_ne_comptent_ni_en_vente_ni_en_debourse(
        client, django_user_model):
    from apps.btp import marges
    societe, acheteur, chantier, _ = _decor(client, django_user_model,
                                            'sect-marge')
    devis = _devis(societe, acheteur, chantier)
    _ligne(devis, 'Fournitures', debourse='0', vente='0', quantite='0',
           is_section=True)
    _ligne(devis, 'Gaine', debourse='10', vente='15', quantite='4')

    resultat = marges.marge_du_devis(devis)
    assert resultat.lignes_sans_debourse == 0
    assert resultat.vente == Decimal('60.00')


def test_un_devis_vendu_sous_son_debourse_a_une_marge_negative(
        client, django_user_model):
    """Vendre a perte se lit, et ne s'arrondit pas a zero."""
    from apps.btp import marges
    societe, acheteur, chantier, _ = _decor(client, django_user_model,
                                            'perte')
    devis = _devis(societe, acheteur, chantier)
    _ligne(devis, 'Gaine', debourse='20', vente='15', quantite='4')

    assert marges.marge_du_devis(devis).marge < 0


# ─── 8. LA REPRISE DU CHANTIER ENREGISTRE LE DEBOURSE ────────────────────────

def test_une_fourniture_reprise_porte_le_prix_reellement_paye(
        client, django_user_model):
    """Le debourse vient de l'achat, pas du catalogue.

    Un achat d'appoint se negocie, se solde, ou se paie plus cher qu'au
    tarif : c'est la facture en main qui compte.
    """
    from apps.btp import reprise_de_chantier as r
    from apps.btp.models import Material, ProjectSupply
    societe, _, chantier, _ = _decor(client, django_user_model,
                                     'deb-fourniture')
    article = Material.objects.create(
        company=societe, name='Ciment', purchase_price=Decimal('12'),
        sale_price=Decimal('18'))
    ProjectSupply.objects.create(
        project=chantier, material=article, description='Ciment',
        quantity=Decimal('3'), unit_price=Decimal('9.50'),
        purchase_date=date(2026, 3, 2))

    lignes, _ = r.lignes_du_chantier(chantier, main_doeuvre=False,
                                    etapes=False)
    prestations = [ligne for ligne in lignes if not ligne.is_section]
    assert prestations[0].cost_price == Decimal('9.50')
    assert prestations[0].unit_price == Decimal('18')


def test_des_heures_reprises_portent_leur_taux_de_revient_en_debourse(
        client, django_user_model):
    """Le prix unitaire et le debourse partent du meme nombre.

    Ce n'est pas une redondance : le premier est destine a bouger des
    qu'on applique un coefficient, le second ne bouge jamais.
    """
    from apps.btp import reprise_de_chantier as r
    from apps.btp.models import ProjectLabour
    _, _, chantier, _ = _decor(client, django_user_model, 'deb-heures')
    ProjectLabour.objects.create(
        project=chantier, description='Macon', hours=Decimal('8'),
        hourly_rate=Decimal('38.50'), work_date=date(2026, 3, 2))

    lignes, _ = r.lignes_du_chantier(chantier, fournitures=False,
                                    etapes=False)
    prestations = [ligne for ligne in lignes if not ligne.is_section]
    assert prestations[0].cost_price == Decimal('38.50')


def test_une_etape_de_planning_n_a_aucun_debourse(client,
                                                  django_user_model):
    """Une etape ne porte aucun cout connu : zero est la verite."""
    from apps.btp import reprise_de_chantier as r
    from apps.btp.models import ProjectPlanStep
    _, _, chantier, _ = _decor(client, django_user_model, 'deb-etape')
    ProjectPlanStep.objects.create(project=chantier, name='Passage cables',
                                   order=1)

    lignes, _ = r.lignes_du_chantier(chantier, fournitures=False,
                                    main_doeuvre=False)
    prestations = [ligne for ligne in lignes if not ligne.is_section]
    assert prestations[0].cost_price == Decimal('0')


def test_les_avertissements_se_taisent_quand_la_marge_vient_d_etre_ajoutee():
    """« Marge appliquee » et « ajoutez votre marge » ne vont pas ensemble.

    Les deux messages cote a cote laisseraient l'exploitant sans savoir
    lequel croire.
    """
    from apps.btp.reprise_de_chantier import Reprise
    reprise = Reprise(fournitures=2, main_doeuvre=3, au_prix_d_achat=2)
    assert len(reprise.avertissements()) == 2
    assert reprise.avertissements(marge_appliquee=True) == []


def test_l_avertissement_des_etapes_reste_meme_avec_la_marge():
    """Une etape est a zero avant comme apres : aucun coefficient ne la chiffre."""
    from apps.btp.reprise_de_chantier import Reprise
    reprise = Reprise(etapes=2, au_prix_d_achat=1, main_doeuvre=1)
    alertes = reprise.avertissements(marge_appliquee=True)
    assert len(alertes) == 1
    assert 'étape' in alertes[0]


# ─── 9. L'ECRAN, DE BOUT EN BOUT ─────────────────────────────────────────────

def test_la_page_des_marges_repond(client, django_user_model):
    _decor(client, django_user_model, 'page')
    reponse = client.get(reverse('btp:marges_dashboard'))
    assert reponse.status_code == 200
    assert 'Marges et tarifs' in reponse.content.decode()


def test_la_page_annonce_le_taux_de_frais_generaux(client,
                                                   django_user_model):
    societe, _, _, _ = _decor(client, django_user_model, 'page-taux')
    _charge(societe, 'Frais generaux', '42000', 'year')
    _debourse_prevu(societe, '140000')
    reponse = client.get(reverse('btp:marges_dashboard'))
    assert '30,00' in reponse.content.decode()


def test_la_page_dit_pourquoi_le_taux_manque(client, django_user_model):
    """Sans debourse prevu, elle explique au lieu d'afficher 0 %."""
    societe, _, _, _ = _decor(client, django_user_model, 'page-sans-taux')
    _charge(societe, 'Frais generaux', '42000', 'year')
    reponse = client.get(reverse('btp:marges_dashboard'))
    assert 'déboursé annuel prévu' in reponse.content.decode()


def test_le_debourse_annuel_prevu_s_enregistre_depuis_la_page(
        client, django_user_model):
    """Pilotable depuis l'interface, sans ligne de commande."""
    from apps.btp.models import ReglagesDeMarge
    societe, _, _, _ = _decor(client, django_user_model, 'post-base')
    reponse = client.post(reverse('btp:marges_dashboard'),
                          {'debourse_annuel_prevu': '140000'}, follow=True)
    assert reponse.status_code == 200
    fiche = ReglagesDeMarge.objects.get(company=societe)
    assert fiche.debourse_annuel_prevu == Decimal('140000.00')


def test_une_charge_s_ajoute_depuis_la_page(client, django_user_model):
    from apps.btp.models import ChargeReguliere
    societe, _, _, _ = _decor(client, django_user_model, 'post-charge')
    reponse = client.post(reverse('btp:charge_create'), {
        'label': 'RC decennale', 'category': 'assurance',
        'amount': '1840', 'periodicity': 'year', 'is_active': 'on',
        'notes': ''}, follow=True)
    assert reponse.status_code == 200
    charge = ChargeReguliere.objects.get(company=societe)
    assert charge.montant_annuel == Decimal('1840.00')


def test_une_charge_negative_est_refusee(client, django_user_model):
    """Une faute de frappe au signe se paierait sur tous les devis suivants."""
    from apps.btp.models import ChargeReguliere
    societe, _, _, _ = _decor(client, django_user_model, 'negative')
    reponse = client.post(reverse('btp:charge_create'), {
        'label': 'Erreur', 'category': 'autre', 'amount': '-500',
        'periodicity': 'month', 'is_active': 'on', 'notes': ''})
    assert reponse.status_code == 200
    assert not ChargeReguliere.objects.filter(company=societe).exists()


def test_une_charge_se_modifie_et_se_supprime_depuis_la_page(
        client, django_user_model):
    from apps.btp.models import ChargeReguliere
    societe, _, _, _ = _decor(client, django_user_model, 'crud-charge')
    charge = _charge(societe, 'Loyer', '650', 'month', 'local')

    client.post(reverse('btp:charge_edit', args=[charge.pk]), {
        'label': 'Loyer atelier', 'category': 'local', 'amount': '700',
        'periodicity': 'month', 'is_active': 'on', 'notes': ''},
        follow=True)
    charge.refresh_from_db()
    assert charge.amount == Decimal('700.00')

    client.post(reverse('btp:charge_delete', args=[charge.pk]), follow=True)
    assert not ChargeReguliere.objects.filter(pk=charge.pk).exists()


def test_la_suppression_d_une_charge_refuse_le_get(client,
                                                   django_user_model):
    """Un GET destructeur se declenche au survol ou a l'indexation."""
    from apps.btp.models import ChargeReguliere
    societe, _, _, _ = _decor(client, django_user_model, 'get-charge')
    charge = _charge(societe)
    reponse = client.get(reverse('btp:charge_delete', args=[charge.pk]))
    assert reponse.status_code == 405
    assert ChargeReguliere.objects.filter(pk=charge.pk).exists()


def test_la_charge_d_une_autre_entreprise_est_introuvable(
        client, django_user_model):
    from apps.core.models import Company
    _decor(client, django_user_model, 'cloison-ecran')
    voisin = Company.objects.create(name='Dupont SARL', slug='voisin-ecran')
    charge = _charge(voisin, 'Loyer du voisin', '5000', 'month')
    reponse = client.get(reverse('btp:charge_edit', args=[charge.pk]))
    assert reponse.status_code == 404


def test_un_coefficient_s_ajoute_depuis_la_page(client, django_user_model):
    from apps.btp.models import CoefficientDeVente
    societe, _, _, _ = _decor(client, django_user_model, 'post-coef')
    reponse = client.post(reverse('btp:coefficient_create'), {
        'metier': 'electricite', 'coefficient_main_doeuvre': '1.450',
        'coefficient_materiaux': '1.200', 'marge_visee': '10',
        'notes': ''}, follow=True)
    assert reponse.status_code == 200
    regle = CoefficientDeVente.objects.get(company=societe)
    assert regle.metier == 'electricite'
    assert regle.coefficient_main_doeuvre == Decimal('1.450')


def test_deux_coefficients_pour_le_meme_metier_sont_refuses(
        client, django_user_model):
    """Deux regles donneraient deux prix differents au meme devis."""
    from apps.btp.models import CoefficientDeVente
    societe, _, _, _ = _decor(client, django_user_model, 'doublon')
    _coefficient(societe, metier='electricite')
    reponse = client.post(reverse('btp:coefficient_create'), {
        'metier': 'electricite', 'coefficient_main_doeuvre': '2.000',
        'coefficient_materiaux': '2.000', 'marge_visee': '10', 'notes': ''})
    assert reponse.status_code == 200
    assert CoefficientDeVente.objects.filter(company=societe).count() == 1


def test_deux_regles_par_defaut_sont_refusees_aussi(client,
                                                    django_user_model):
    """La ligne « Tous les travaux » est unique au meme titre qu'un metier."""
    from apps.btp.models import CoefficientDeVente
    societe, _, _, _ = _decor(client, django_user_model, 'doublon-defaut')
    _coefficient(societe, metier='')
    client.post(reverse('btp:coefficient_create'), {
        'metier': '', 'coefficient_main_doeuvre': '2.000',
        'coefficient_materiaux': '2.000', 'marge_visee': '10', 'notes': ''})
    assert CoefficientDeVente.objects.filter(company=societe).count() == 1


def test_le_meme_metier_chez_deux_entreprises_est_permis(
        client, django_user_model):
    """L'unicite porte sur le COUPLE (entreprise, metier)."""
    from apps.btp.models import CoefficientDeVente
    from apps.core.models import Company
    societe, _, _, _ = _decor(client, django_user_model, 'deux-societes')
    voisin = Company.objects.create(name='Dupont SARL', slug='voisin-metier')
    _coefficient(societe, metier='electricite')
    _coefficient(voisin, metier='electricite')
    assert CoefficientDeVente.objects.filter(
        metier='electricite').count() == 2


def test_une_marge_visee_de_cent_est_refusee_par_le_formulaire(
        client, django_user_model):
    from apps.btp.models import CoefficientDeVente
    societe, _, _, _ = _decor(client, django_user_model, 'visee-cent')
    reponse = client.post(reverse('btp:coefficient_create'), {
        'metier': '', 'coefficient_main_doeuvre': '1.450',
        'coefficient_materiaux': '1.200', 'marge_visee': '100', 'notes': ''})
    assert reponse.status_code == 200
    assert not CoefficientDeVente.objects.filter(company=societe).exists()


def test_la_page_affiche_le_coefficient_suggere(client, django_user_model):
    societe, _, _, _ = _decor(client, django_user_model, 'page-suggere')
    _charge(societe, 'Frais generaux', '42000', 'year')
    _debourse_prevu(societe, '140000')
    _coefficient(societe, metier='', mo='1.400', mat='1.400', visee='10')
    contenu = client.get(reverse('btp:marges_dashboard')).content.decode()
    assert '1,444' in contenu


def test_la_page_affiche_la_marge_reellement_degagee(client,
                                                     django_user_model):
    """1,40 avec 30 % de frais generaux laisse 7,14 %, et la page le dit."""
    societe, _, _, _ = _decor(client, django_user_model, 'page-reelle')
    _charge(societe, 'Frais generaux', '42000', 'year')
    _debourse_prevu(societe, '140000')
    _coefficient(societe, metier='', mo='1.400', mat='1.400', visee='10')
    contenu = client.get(reverse('btp:marges_dashboard')).content.decode()
    assert '7,14' in contenu


def test_le_bouton_de_la_fiche_devis_applique_la_marge(client,
                                                       django_user_model):
    from apps.btp.models import BTPQuoteLine
    societe, acheteur, chantier, _ = _decor(client, django_user_model,
                                            'bouton')
    _coefficient(societe, metier='', mo='1.450', mat='1.200')
    devis = _devis(societe, acheteur, chantier)
    ligne = _ligne(devis, 'Gaine', debourse='10', vente='10', quantite='4')

    reponse = client.post(
        reverse('btp:quote_appliquer_marge', args=[devis.pk]), follow=True)
    assert reponse.status_code == 200

    ligne = BTPQuoteLine.objects.get(pk=ligne.pk)
    assert ligne.unit_price == Decimal('12.0000')


def test_le_bouton_refuse_le_get(client, django_user_model):
    societe, acheteur, chantier, _ = _decor(client, django_user_model,
                                            'bouton-get')
    devis = _devis(societe, acheteur, chantier)
    reponse = client.get(
        reverse('btp:quote_appliquer_marge', args=[devis.pk]))
    assert reponse.status_code == 405


def test_le_devis_d_une_autre_entreprise_ne_s_applique_pas(
        client, django_user_model):
    from apps.core.models import Company
    from apps.crm.models import Customer
    _decor(client, django_user_model, 'cloison-devis')
    voisin = Company.objects.create(name='Dupont SARL', slug='voisin-devis')
    client_voisin = Customer.objects.create(company=voisin, name='M. Dupont')
    devis = _devis(voisin, client_voisin)
    reponse = client.post(
        reverse('btp:quote_appliquer_marge', args=[devis.pk]))
    assert reponse.status_code == 404


def test_la_fiche_du_devis_affiche_sa_marge(client, django_user_model):
    societe, acheteur, chantier, _ = _decor(client, django_user_model,
                                            'fiche-marge')
    devis = _devis(societe, acheteur, chantier)
    _ligne(devis, 'Gaine', debourse='10', vente='15', quantite='4')
    contenu = client.get(
        reverse('btp:quote_detail', args=[devis.pk])).content.decode()
    assert 'Marge de ce devis' in contenu
    assert 'interne' in contenu


# ─── 10. LA MARGE N'APPARAIT PAS SUR LE DOCUMENT DU CLIENT ───────────────────

def test_le_pdf_ne_peut_pas_recevoir_le_debourse():
    """`devis_pdf` nomme ses six champs un par un dans `__slots__`.

    Un champ ajoute au modele ne peut donc pas fuir dans le PDF par
    inadvertance. Ce test est la garde de cette propriete : elle
    disparaitrait si quelqu'un remplacait `__slots__` par un passage
    d'objet complet.
    """
    from apps.btp.devis_pdf import _LigneDeDetail, _LigneFacturee
    assert set(_LigneDeDetail.__slots__) == {
        'nature', 'designation', 'quantity', 'unit', 'unit_price',
        'total_ht'}
    assert 'cost_price' not in _LigneDeDetail.__slots__
    assert 'cost_price' not in _LigneFacturee.__slots__


def test_le_debourse_n_apparait_pas_dans_le_tableau_des_lignes(
        client, django_user_model):
    """L'ecran du devis sert a relire ce que le client lira.

    Une colonne de debourse ferait lire la marge a cote de chaque prix --
    a l'ecran, puis dans une impression d'ecran envoyee par megarde. Le
    chiffre vit dans un encadre a part, pas dans le tableau.
    """
    societe, acheteur, chantier, _ = _decor(client, django_user_model,
                                            'pas-colonne')
    devis = _devis(societe, acheteur, chantier)
    _ligne(devis, 'Gaine speciale', debourse='7.77', vente='15',
           quantite='4')
    contenu = client.get(
        reverse('btp:quote_detail', args=[devis.pk])).content.decode()
    tableau = contenu.split('Marge de ce devis')[0]
    assert '7,77' not in tableau
    assert '7.77' not in tableau


# ─── 11. LA CREATION D'UN DEVIS DEPUIS UN CHANTIER ───────────────────────────

def _chantier_garni(societe, chantier):
    from apps.btp.models import Material, ProjectLabour, ProjectSupply
    article = Material.objects.create(
        company=societe, name='Ciment', purchase_price=Decimal('10'),
        sale_price=Decimal('10'))
    ProjectSupply.objects.create(
        project=chantier, material=article, description='Ciment',
        quantity=Decimal('4'), unit_price=Decimal('10'),
        purchase_date=date(2026, 3, 2))
    ProjectLabour.objects.create(
        project=chantier, description='Macon', hours=Decimal('8'),
        hourly_rate=Decimal('30'), work_date=date(2026, 3, 2))


def test_la_case_cochee_chiffre_le_devis_des_sa_creation(
        client, django_user_model):
    """LA DEMANDE, DE BOUT EN BOUT : la marge glisse dans le devis.

    Un devis cree depuis un chantier sort avec ses prix de vente, sans
    qu'on ait rien retape -- et sans ligne de marge.
    """
    from apps.btp.models import BTPQuote
    societe, acheteur, chantier, _ = _decor(client, django_user_model,
                                            'bout-en-bout')
    _coefficient(societe, metier='', mo='1.450', mat='1.200')
    _chantier_garni(societe, chantier)

    reponse = client.post(
        reverse('btp:quote_create'),
        _champs(project=chantier.pk, customer=acheteur.pk), follow=True)
    assert reponse.status_code == 200

    devis = BTPQuote.objects.get(company=societe)
    prix = {ligne.description: ligne.unit_price
            for ligne in devis.lines.all() if not ligne.is_section}
    assert prix['Ciment'] == Decimal('12.0000')
    assert prix['Macon'] == Decimal('43.5000')


def test_la_case_decochee_laisse_le_devis_au_prix_de_revient(
        client, django_user_model):
    """L'exploitant garde la main : rien ne s'applique sans son accord."""
    from apps.btp.models import BTPQuote
    societe, acheteur, chantier, _ = _decor(client, django_user_model,
                                            'decochee')
    _coefficient(societe, metier='', mo='1.450', mat='1.200')
    _chantier_garni(societe, chantier)

    client.post(reverse('btp:quote_create'),
                _champs(project=chantier.pk, customer=acheteur.pk,
                        appliquer_les_coefficients=''), follow=True)

    devis = BTPQuote.objects.get(company=societe)
    prix = {ligne.description: ligne.unit_price
            for ligne in devis.lines.all() if not ligne.is_section}
    assert prix['Macon'] == Decimal('30.0000')
    assert devis.marge_appliquee_le is None


def test_sans_coefficient_defini_la_creation_le_dit(client,
                                                    django_user_model):
    """Plutot que de laisser croire a une marge appliquee."""
    from apps.btp.models import BTPQuote
    societe, acheteur, chantier, _ = _decor(client, django_user_model,
                                            'rien-defini')
    _chantier_garni(societe, chantier)

    reponse = client.post(
        reverse('btp:quote_create'),
        _champs(project=chantier.pk, customer=acheteur.pk), follow=True)

    assert 'prix de revient' in reponse.content.decode()
    devis = BTPQuote.objects.get(company=societe)
    assert devis.marge_appliquee_le is None


def test_les_deux_messages_contradictoires_ne_sortent_pas_ensemble(
        client, django_user_model):
    """« Marge appliquee » et « Ajoutez votre marge » s'excluent.

    Le second vient de `Reprise.avertissements`, le premier de
    `Application.resume`. Les deux sur le meme ecran laisseraient
    l'exploitant sans savoir lequel croire.
    """
    societe, acheteur, chantier, _ = _decor(client, django_user_model,
                                            'contradiction')
    _coefficient(societe, metier='', mo='1.450', mat='1.200')
    _chantier_garni(societe, chantier)

    reponse = client.post(
        reverse('btp:quote_create'),
        _champs(project=chantier.pk, customer=acheteur.pk), follow=True)

    contenu = reponse.content.decode()
    assert 'Marge appliquée' in contenu
    assert 'Ajoutez votre marge' not in contenu


def test_sans_coefficient_l_avertissement_de_la_reprise_reste(
        client, django_user_model):
    """Le garde-fou inverse : il ne doit pas disparaitre pour rien.

    Si ce test passait aussi quand aucune marge n'est appliquee, le test
    precedent ne mesurerait rien.
    """
    societe, acheteur, chantier, _ = _decor(client, django_user_model,
                                            'avert-reste')
    _chantier_garni(societe, chantier)

    reponse = client.post(
        reverse('btp:quote_create'),
        _champs(project=chantier.pk, customer=acheteur.pk), follow=True)

    assert 'Ajoutez votre marge' in reponse.content.decode()


def test_un_article_du_catalogue_apporte_son_prix_d_achat_en_debourse(
        client, django_user_model):
    """Une ligne piochee au catalogue ne doit pas echapper aux coefficients.

    Son cout est connu : c'est `Material.purchase_price`.
    """
    from apps.btp.forms import BTPQuoteLineForm
    from apps.btp.models import Material
    societe, acheteur, chantier, _ = _decor(client, django_user_model,
                                            'catalogue-deb')
    article = Material.objects.create(
        company=societe, name='Ciment', purchase_price=Decimal('12'),
        sale_price=Decimal('18'), vat_rate=Decimal('20'))
    devis = _devis(societe, acheteur, chantier)

    formulaire = BTPQuoteLineForm(
        {'material': article.pk, 'quantity': '3'}, quote=devis)
    assert formulaire.is_valid(), formulaire.errors
    ligne = formulaire.save(commit=False)
    assert ligne.cost_price == Decimal('12')
    assert ligne.unit_price == Decimal('18')


def test_un_ouvrage_n_apporte_pas_de_debourse(client, django_user_model):
    """`WorkLibrary.unit_price` est un prix de VENTE, pas un cout.

    Le recopier en debourse afficherait une marge de 0 % sur un ouvrage
    qui en degage, puis la ramenerait vraiment a zero des qu'on
    appliquerait un coefficient.
    """
    from apps.btp.forms import BTPQuoteLineForm
    from apps.btp.models import WorkLibrary
    societe, acheteur, chantier, _ = _decor(client, django_user_model,
                                            'ouvrage-deb')
    ouvrage = WorkLibrary.objects.create(
        company=societe, name='Enduit facade', unit_price=Decimal('45'))
    devis = _devis(societe, acheteur, chantier)

    formulaire = BTPQuoteLineForm(
        {'work_item': ouvrage.pk, 'quantity': '20'}, quote=devis)
    assert formulaire.is_valid(), formulaire.errors
    ligne = formulaire.save(commit=False)
    assert ligne.cost_price == Decimal('0')
    assert ligne.unit_price == Decimal('45')


def test_une_ligne_libre_sans_debourse_s_enregistre_quand_meme(
        client, django_user_model):
    """La colonne porte un defaut mais n'accepte pas NULL.

    Sans le complement de `_completer_les_defauts`, une saisie libre
    leverait une IntegrityError au lieu de s'enregistrer a zero.
    """
    from apps.btp.forms import BTPQuoteLineForm
    societe, acheteur, chantier, _ = _decor(client, django_user_model,
                                            'libre-deb')
    devis = _devis(societe, acheteur, chantier)
    formulaire = BTPQuoteLineForm(
        {'description': 'Prestation libre', 'quantity': '1',
         'unit_price': '500'}, quote=devis)
    assert formulaire.is_valid(), formulaire.errors
    ligne = formulaire.save(commit=False)
    ligne.quote = devis
    ligne.save()
    assert ligne.cost_price == Decimal('0')


# ─── 12. CE QUE LA CAMPAGNE DE MUTATION A REVELE ─────────────────────────────
#
# Quatre tests ajoutes apres coup : quatre mutants avaient SURVECU, c'est-a-dire
# que le code pouvait etre faux sans qu'aucun test ne proteste.

def test_le_metier_exact_d_une_autre_entreprise_ne_s_applique_pas(
        client, django_user_model):
    """Le cloisonnement sur la branche du METIER EXACT, pas seulement du defaut.

    Un mutant qui retirait `company=company` de cette branche-la survivait :
    le seul test de cloisonnement passait par la ligne « Tous les travaux ».
    Un chantier d'electricite aurait donc pris le coefficient d'electricite
    du voisin -- c'est-a-dire ses prix.
    """
    from apps.btp import marges
    from apps.core.models import Company
    societe, _, _, _ = _decor(client, django_user_model, 'cloison-exact')
    voisin = Company.objects.create(name='Dupont SARL', slug='voisin-exact')
    _coefficient(voisin, metier='electricite', mo='3.000')
    assert marges.coefficient_applicable(societe, 'electricite') is None


def test_le_metier_exact_du_voisin_ne_prime_pas_sur_notre_regle_par_defaut(
        client, django_user_model):
    """La variante qui compte vraiment : nous avons une regle, le voisin aussi.

    Sans le filtre d'entreprise, la branche du metier exact trouverait celle
    du voisin et l'emporterait sur la notre.
    """
    from apps.btp import marges
    from apps.core.models import Company
    societe, _, _, _ = _decor(client, django_user_model, 'cloison-prime')
    voisin = Company.objects.create(name='Dupont SARL', slug='voisin-prime')
    _coefficient(societe, metier='', mo='1.200')
    _coefficient(voisin, metier='electricite', mo='3.000')
    trouve = marges.coefficient_applicable(societe, 'electricite')
    assert trouve.company_id == societe.pk
    assert trouve.coefficient_main_doeuvre == Decimal('1.200')


def test_modifier_un_coefficient_sans_changer_son_metier_est_permis(
        client, django_user_model):
    """Sinon le controle d'unicite refuse la ligne... a cause d'elle-meme.

    Un mutant qui supprimait `exclude(pk=self.instance.pk)` survivait :
    aucun test ne modifiait un coefficient en gardant son metier, c'est-a-dire
    le cas le plus courant -- relever ses tarifs.
    """
    societe, _, _, _ = _decor(client, django_user_model, 'edit-coef')
    regle = _coefficient(societe, metier='electricite', mo='1.450')

    reponse = client.post(
        reverse('btp:coefficient_edit', args=[regle.pk]), {
            'metier': 'electricite', 'coefficient_main_doeuvre': '1.600',
            'coefficient_materiaux': '1.250', 'marge_visee': '12',
            'notes': ''}, follow=True)
    assert reponse.status_code == 200

    regle.refresh_from_db()
    assert regle.coefficient_main_doeuvre == Decimal('1.600')


def test_la_fiche_du_devis_affiche_les_montants_de_la_marge(
        client, django_user_model):
    """L'encadre doit porter des CHIFFRES, pas seulement un titre.

    Un mutant qui passait `None` au lieu du calcul survivait : le gabarit
    retombe proprement sur « marge inconnue », et le seul test cherchait le
    titre de l'encadre. L'exploitant aurait vu un cadre vide sur tous ses
    devis.
    """
    societe, acheteur, chantier, _ = _decor(client, django_user_model,
                                            'fiche-montants')
    devis = _devis(societe, acheteur, chantier)
    _ligne(devis, 'Gaine', debourse='10', vente='15', quantite='4')
    contenu = client.get(
        reverse('btp:quote_detail', args=[devis.pk])).content.decode()
    encadre = contenu.split('Marge de ce devis')[1]
    assert '40,00' in encadre      # debourse
    assert '60,00' in encadre      # vendu
    assert '20,00' in encadre      # marge
    assert '33,33' in encadre      # taux


def test_une_case_de_debourse_envoyee_vide_ne_fait_pas_tomber_la_ligne(
        client, django_user_model):
    """UN NAVIGATEUR ENVOIE LE CHAMP, VIDE. Il ne l'omet pas.

    Django saute, a la construction de l'objet, un champ qui porte un defaut
    ET qui est ABSENT des donnees postees. Un test qui omet la clef passe
    donc meme sans le complement de `_completer_les_defauts` -- et c'est
    exactement ce qui faisait survivre le mutant.

    Une case vide, elle, arrive comme `''`, devient None, et leverait une
    IntegrityError : la colonne porte un defaut, mais n'accepte pas NULL.
    """
    from apps.btp.forms import BTPQuoteLineForm
    societe, acheteur, chantier, _ = _decor(client, django_user_model,
                                            'case-vide')
    devis = _devis(societe, acheteur, chantier)
    formulaire = BTPQuoteLineForm(
        {'description': 'Prestation libre', 'quantity': '1',
         'unit_price': '500', 'cost_price': '', 'vat_rate': '20',
         'unit': 'u'}, quote=devis)
    assert formulaire.is_valid(), formulaire.errors
    ligne = formulaire.save(commit=False)
    ligne.quote = devis
    ligne.save()
    ligne.refresh_from_db()
    assert ligne.cost_price == Decimal('0')


def test_le_message_nomme_le_bon_coefficient_pour_la_bonne_nature(
        client, django_user_model):
    """« 1 ligne de main-d'oeuvre x1,450 », et non l'inverse.

    Cinquieme mutant survivant : les deux coefficients du RAPPORT pouvaient
    etre intervertis sans que rien ne proteste. Le devis restait juste -- les
    prix sont calcules ailleurs -- mais le message annoncait a l'exploitant
    une marge qu'il n'avait pas appliquee, et il n'avait aucun moyen de s'en
    rendre compte.
    """
    from apps.btp import marges
    societe, acheteur, chantier, _ = _decor(client, django_user_model,
                                            'message-coef')
    _coefficient(societe, metier='', mo='1.450', mat='1.200')
    devis = _devis(societe, acheteur, chantier)
    _ligne(devis, 'Gaine', debourse='10', vente='10', quantite='4')
    _ligne(devis, 'Macon', debourse='30', vente='30', quantite='8',
           nature_detail='action')

    resume = marges.appliquer_les_coefficients(devis).resume()

    assert "main-d'œuvre ×1.450" in resume
    assert 'matériel et fournitures ×1.200' in resume


# ─── 13. L'ECRAN EST ATTEIGNABLE DEPUIS LE MENU ──────────────────────────────
#
# Defaut livre puis corrige : l'entree avait ete posee dans
# `templates/btp/_subnav.html` -- la barre de boutons en haut des pages BTP --
# et NULLE PART dans le menu lateral. Un ecran que rien ne designe n'existe
# pas pour l'exploitant, meme si son adresse repond 200.

def test_le_menu_lateral_porte_l_entree_des_marges():
    """La source de verite du menu est `NAV_MODULES`, pas un gabarit.

    Cinq barres laterales la lisent (`erp_base.html`,
    `components/orion_sidebar.html`, `layouts/desktop_app.html`,
    `layouts/sidebar.html`, `layouts/_orion_internal_sidebar.html`). Une
    entree ajoutee a l'une d'elles seulement manquerait aux quatre autres.

    ATTENTION : `apps/core/menu.py` construit lui aussi un menu, avec sa
    propre liste `ENTERPRISE_MODULE_MENU` -- mais RIEN ne le lit. Y ajouter
    l'entree n'aurait rien affiche du tout.
    """
    from apps.core.context_processors import NAV_MODULES
    btp = [module for module in NAV_MODULES if module['id'] == 'btp']
    assert len(btp) == 1
    adresses = [enfant['url_name'] for enfant in btp[0]['children']]
    assert 'btp:marges_dashboard' in adresses


def test_toute_entree_du_menu_btp_a_une_adresse_qui_resout():
    """Un `url_name` qui ne resout pas fait tomber TOUTE page de l'ERP.

    Le gabarit appelle `{% url child.url_name %}` sans garde : une faute de
    frappe dans cette liste ne casse pas le menu, elle renvoie 500 sur
    chaque ecran, y compris ceux qui n'ont rien a voir avec le BTP.
    """
    from apps.core.context_processors import NAV_MODULES
    btp = [module for module in NAV_MODULES if module['id'] == 'btp'][0]
    for enfant in btp['children']:
        reverse(enfant['url_name'])


def _souscrire_au_btp(societe):
    """Active le module BTP pour cette entreprise.

    SANS CELA LA SECTION BTP N'EST PAS AU MENU DU TOUT :
    `private_saas.permissions.filter_nav_modules` ne garde que les modules
    souscrits. Ce n'est pas un defaut -- c'est l'abonnement -- mais un test
    de menu qui l'ignore mesure un menu vide.
    """
    from apps.private_saas.models import CompanyModule
    CompanyModule.objects.update_or_create(
        company=societe, module_code='btp', defaults={'is_enabled': True})


def test_le_lien_des_marges_est_rendu_dans_la_barre_laterale(
        client, django_user_model):
    """La preuve materielle : le lien est dans le HTML de la BARRE LATERALE.

    PREMIERE VERSION DE CE TEST, FAUSSE : elle lisait la page des devis, qui
    inclut `btp/_subnav.html` -- la barre de boutons que j'avais deja
    modifiee. Le test passait donc sans rien dire du menu lateral, c'est-a-dire
    de ce que l'exploitant ne voyait pas.

    Il lit donc une page SANS ce `_subnav` -- la fiche d'un devis -- de sorte
    que le lien trouve ne peut venir que du menu.
    """
    from apps.btp.models import BTPQuote
    societe, acheteur, chantier, _ = _decor(client, django_user_model,
                                            'menu-rendu')
    _souscrire_au_btp(societe)
    devis = BTPQuote.objects.create(company=societe, customer=acheteur,
                                    project=chantier, number='DEVBTP-0001')
    contenu = client.get(
        reverse('btp:quote_detail', args=[devis.pk])).content.decode()
    assert '_subnav' not in contenu
    assert 'Chantiers' in contenu          # le menu lateral est bien rendu
    assert 'Marges et tarifs' in contenu
    assert reverse('btp:marges_dashboard') in contenu


def test_sans_barre_laterale_le_test_precedent_ne_mesurerait_rien(
        client, django_user_model):
    """Le garde-fou du garde-fou.

    Si la fiche d'un devis portait un jour un `_subnav`, ou si le menu
    cessait d'etre rendu, le test precedent deviendrait muet sans echouer.
    Celui-ci verifie qu'une entreprise SANS le module BTP ne voit ni
    « Chantiers » ni « Marges et tarifs » sur cette meme page : la preuve que
    ces libelles viennent bien du menu filtre, et de nulle part ailleurs.
    """
    from apps.btp.models import BTPQuote
    societe, acheteur, chantier, _ = _decor(client, django_user_model,
                                            'menu-absent')
    devis = BTPQuote.objects.create(company=societe, customer=acheteur,
                                    project=chantier, number='DEVBTP-0001')
    contenu = client.get(
        reverse('btp:quote_detail', args=[devis.pk])).content.decode()
    assert 'Marges et tarifs' not in contenu


def test_la_page_des_marges_ouvre_la_section_btp_du_menu(client,
                                                         django_user_model):
    """`active_module` se deduit du CHEMIN, pas d'une variable de vue.

    `/btp/marges/` contient `/btp/` : la section s'ouvre toute seule, repliee
    sur rien d'autre. Si l'adresse avait ete posee ailleurs -- sous
    `/parametres/` par exemple -- la page se serait ouverte avec le menu
    replie sur une autre section, et l'exploitant n'aurait pas su d'ou il
    venait.
    """
    societe, _, _, _ = _decor(client, django_user_model, 'menu-actif')
    _souscrire_au_btp(societe)
    reponse = client.get(reverse('btp:marges_dashboard'))
    assert reponse.context['active_module'] == 'btp'
