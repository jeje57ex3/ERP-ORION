# -*- coding: utf-8 -*-
"""Un devis cree sur un chantier part avec ce que le chantier contient.

CE QUI MANQUAIT

La fiche chantier porte un bouton « Nouveau devis » qui passe
`?project=<pk>` depuis toujours. L'ecran de creation ne lisait pas ce
parametre : on arrivait sur une liste deroulante vide, et il fallait
retrouver son propre chantier a la main -- sur un ecran ouvert depuis ce
chantier. Puis le devis s'ouvrait vierge, alors que le chantier portait
deja ses fournitures, ses heures et ses etapes, saisies ligne a ligne.

LES DEUX PRIX, ET POURQUOI ON NE PEUT PAS LES CONFONDRE

`ProjectSupply.unit_price` est un PRIX D'ACHAT -- l'aide du champ le dit.
`Material.sale_price` est le prix de vente, « Repris dans les lignes de
devis ». Reprendre le premier vend a prix coutant. La reprise lit donc le
catalogue quand l'article en fait partie, et ne retombe sur le prix
d'achat qu'a defaut, EN LE COMPTANT pour que l'ecran avertisse.

LE ZERO QUI N'EST PAS UN TAUX

`ProjectLabour.vat_rate` vaut 0 par defaut : une heure de salarie n'a pas
de TVA deductible. Recopier ce zero sur un devis enverrait au client une
main-d'oeuvre sans TVA. Un taux REELLEMENT saisi (interimaire,
sous-traitant) est lui respecte -- les deux cas vivent dans la meme table.
"""
from datetime import date
from decimal import Decimal

import pytest
from django.urls import reverse

pytestmark = pytest.mark.django_db


# ─── Le decor ────────────────────────────────────────────────────────────────

def _decor(client, django_user_model, slug):
    from apps.btp.models import BTPProject
    from apps.core.models import Company
    from apps.crm.models import Customer

    societe = Company.objects.create(name='Martin SA', slug=slug)
    acheteur = Customer.objects.create(company=societe, name='Mme Martin')
    chantier = BTPProject.objects.create(
        company=societe, name='Renovation Metz', customer=acheteur,
        start_date=date(2026, 3, 2))

    personne = django_user_model.objects.create_user(
        username=f'chef-{slug}', password='motdepasse-jetable')
    personne.profile.companies.add(societe)
    personne.profile.current_company = societe
    personne.profile.save()
    client.force_login(personne)
    return societe, acheteur, chantier, personne


def _achat(chantier, description='Ciment', prix='12', tva='20',
           quantite='3', **extra):
    from apps.btp.models import ProjectSupply
    valeurs = dict(description=description, quantity=Decimal(quantite),
                   unit_price=Decimal(prix), vat_rate=Decimal(tva),
                   purchase_date=date(2026, 3, 2))
    valeurs.update(extra)
    return ProjectSupply.objects.create(project=chantier, **valeurs)


def _heures(chantier, description='Macon', h='8', taux='38.50', tva='0',
            **extra):
    from apps.btp.models import ProjectLabour
    valeurs = dict(description=description, hours=Decimal(h),
                   hourly_rate=Decimal(taux), vat_rate=Decimal(tva),
                   work_date=date(2026, 3, 2))
    valeurs.update(extra)
    return ProjectLabour.objects.create(project=chantier, **valeurs)


def _etape(chantier, nom='Passage cables', ordre=1, **extra):
    from apps.btp.models import ProjectPlanStep
    valeurs = dict(name=nom, order=ordre)
    valeurs.update(extra)
    return ProjectPlanStep.objects.create(project=chantier, **valeurs)


def _article(societe, nom='Ciment', achat='12', vente='18', **extra):
    from apps.btp.models import Material
    valeurs = dict(name=nom, purchase_price=Decimal(achat),
                   sale_price=Decimal(vente))
    valeurs.update(extra)
    return Material.objects.create(company=societe, **valeurs)


def _devis(societe, acheteur, chantier=None):
    from apps.btp.models import BTPQuote
    return BTPQuote.objects.create(
        company=societe, customer=acheteur, project=chantier,
        number='DEVBTP-0001')


def _champs(**extra):
    """Ce que poste le formulaire de creation, cases cochees."""
    valeurs = {'status': 'draft', 'issue_date': '2026-03-02',
               'subject': 'Renovation', 'notes': '',
               'reprendre_fournitures': 'on',
               'reprendre_main_doeuvre': 'on',
               'reprendre_etapes': 'on'}
    valeurs.update(extra)
    return valeurs


# ─── 1. LE MOTEUR : CE QUI EST CONSTRUIT, SANS RIEN ENREGISTRER ──────────────

def test_rien_a_reprendre_ne_produit_aucune_ligne(client, django_user_model):
    from apps.btp import reprise_de_chantier as r
    _, _, chantier, _ = _decor(client, django_user_model, 'vide')
    lignes, reprise = r.lignes_du_chantier(chantier)
    assert lignes == []
    assert reprise.total == 0
    assert reprise.resume() == ''


def test_une_section_par_groupe_et_pas_de_section_vide(client,
                                                       django_user_model):
    """Une section n'apparait que si son groupe a quelque chose.

    Trois titres en tete d'un devis dont deux ne couvrent rien, c'est du
    bruit : le lecteur cherche les lignes manquantes.
    """
    from apps.btp import reprise_de_chantier as r
    _, _, chantier, _ = _decor(client, django_user_model, 'une-section')
    _achat(chantier)

    lignes, _ = r.lignes_du_chantier(chantier)
    sections = [l.description for l in lignes if l.is_section]
    assert sections == [r.SECTION_FOURNITURES]


def test_les_trois_sections_dans_l_ordre_annonce(client, django_user_model):
    from apps.btp import reprise_de_chantier as r
    _, _, chantier, _ = _decor(client, django_user_model, 'trois-sections')
    _achat(chantier)
    _heures(chantier)
    _etape(chantier)

    lignes, reprise = r.lignes_du_chantier(chantier)
    sections = [l.description for l in lignes if l.is_section]
    assert sections == [r.SECTION_FOURNITURES, r.SECTION_MAIN_DOEUVRE,
                        r.SECTION_ETAPES]
    assert (reprise.fournitures, reprise.main_doeuvre, reprise.etapes) == \
        (1, 1, 1)


def test_chaque_case_decochee_retire_son_groupe(client, django_user_model):
    """Trois cases, trois effets separes -- verifies un par un.

    Les tester toutes cochees ensemble ne prouve rien : si la case des
    etapes ne commandait rien du tout, le decor resterait vert.
    """
    from apps.btp import reprise_de_chantier as r
    _, _, chantier, _ = _decor(client, django_user_model, 'cases')
    _achat(chantier)
    _heures(chantier)
    _etape(chantier)

    sans_fournitures, _ = r.lignes_du_chantier(chantier, fournitures=False)
    assert r.SECTION_FOURNITURES not in [l.description for l in
                                         sans_fournitures]
    assert r.SECTION_MAIN_DOEUVRE in [l.description for l in sans_fournitures]

    sans_heures, _ = r.lignes_du_chantier(chantier, main_doeuvre=False)
    assert r.SECTION_MAIN_DOEUVRE not in [l.description for l in sans_heures]
    assert r.SECTION_FOURNITURES in [l.description for l in sans_heures]

    sans_etapes, _ = r.lignes_du_chantier(chantier, etapes=False)
    assert r.SECTION_ETAPES not in [l.description for l in sans_etapes]
    assert r.SECTION_FOURNITURES in [l.description for l in sans_etapes]


def test_les_trois_cases_decochees_ne_reprennent_rien(client,
                                                      django_user_model):
    from apps.btp import reprise_de_chantier as r
    _, _, chantier, _ = _decor(client, django_user_model, 'rien')
    _achat(chantier)
    _heures(chantier)
    _etape(chantier)

    lignes, reprise = r.lignes_du_chantier(
        chantier, fournitures=False, main_doeuvre=False, etapes=False)
    assert lignes == []
    assert reprise.total == 0


def test_les_ordres_se_suivent_sans_doublon(client, django_user_model):
    """Toutes au rang 0, et le devis perd son ordre d'affichage.

    `BTPQuoteLine.Meta.ordering` vaut `['order']` : des rangs egaux
    laissent la base ranger les lignes comme elle veut, et une section
    peut passer sous les lignes qu'elle annonce.
    """
    from apps.btp import reprise_de_chantier as r
    _, _, chantier, _ = _decor(client, django_user_model, 'ordres')
    _achat(chantier, description='Ciment')
    _achat(chantier, description='Gaine')
    _heures(chantier)
    _etape(chantier)

    lignes, _ = r.lignes_du_chantier(chantier)
    ordres = [l.order for l in lignes]
    assert ordres == sorted(ordres)
    assert len(set(ordres)) == len(ordres)
    assert min(ordres) >= 1


def test_le_depart_range_les_lignes_a_la_suite(client, django_user_model):
    from apps.btp import reprise_de_chantier as r
    _, _, chantier, _ = _decor(client, django_user_model, 'depart')
    _achat(chantier)

    lignes, _ = r.lignes_du_chantier(chantier, depart=7)
    assert min(l.order for l in lignes) == 8


def test_les_achats_sortent_du_plus_ancien_au_plus_recent(
        client, django_user_model):
    """L'ecran des achats montre les derniers d'abord ; un devis, non.

    `ProjectSupply.Meta.ordering` vaut `['-purchase_date', '-id']`.
    Reprendre cet ordre-la mettrait le devis a l'envers de la
    chronologie du chantier.
    """
    from apps.btp import reprise_de_chantier as r
    _, _, chantier, _ = _decor(client, django_user_model, 'chrono')
    _achat(chantier, description='Second', purchase_date=date(2026, 5, 1))
    _achat(chantier, description='Premier', purchase_date=date(2026, 3, 1))

    lignes, _ = r.lignes_du_chantier(chantier, main_doeuvre=False,
                                     etapes=False)
    designations = [l.description for l in lignes if not l.is_section]
    assert designations == ['Premier', 'Second']


# ─── 2. LES PRIX : VENTE, ACHAT, ET CE QU'ON EN DIT ──────────────────────────

def test_le_prix_de_vente_du_catalogue_est_prefere_au_prix_d_achat(
        client, django_user_model):
    from apps.btp import reprise_de_chantier as r
    societe, _, chantier, _ = _decor(client, django_user_model, 'vente')
    article = _article(societe, achat='12', vente='18')
    _achat(chantier, prix='12', material=article)

    lignes, reprise = r.lignes_du_chantier(chantier, main_doeuvre=False,
                                           etapes=False)
    ligne = [l for l in lignes if not l.is_section][0]
    assert ligne.unit_price == Decimal('18')
    assert reprise.au_prix_d_achat == 0


def test_sans_article_au_catalogue_le_prix_d_achat_est_repris_et_signale(
        client, django_user_model):
    from apps.btp import reprise_de_chantier as r
    _, _, chantier, _ = _decor(client, django_user_model, 'achat')
    _achat(chantier, prix='12')

    lignes, reprise = r.lignes_du_chantier(chantier, main_doeuvre=False,
                                           etapes=False)
    ligne = [l for l in lignes if not l.is_section][0]
    assert ligne.unit_price == Decimal('12')
    assert reprise.au_prix_d_achat == 1
    assert any("prix d'achat" in a for a in reprise.avertissements())


def test_un_article_sans_prix_de_vente_compte_aussi_comme_prix_d_achat(
        client, django_user_model):
    """Un `sale_price` a zero n'est pas un prix de vente.

    Le prendre pour tel mettrait la ligne a 0 € sur le devis -- du travail
    offert, qu'aucun avertissement ne signalerait.
    """
    from apps.btp import reprise_de_chantier as r
    societe, _, chantier, _ = _decor(client, django_user_model, 'vente-zero')
    article = _article(societe, achat='12', vente='0')
    _achat(chantier, prix='12', material=article)

    lignes, reprise = r.lignes_du_chantier(chantier, main_doeuvre=False,
                                           etapes=False)
    ligne = [l for l in lignes if not l.is_section][0]
    assert ligne.unit_price == Decimal('12')
    assert reprise.au_prix_d_achat == 1


def test_l_article_du_catalogue_reste_attache_a_la_ligne(
        client, django_user_model):
    from apps.btp import reprise_de_chantier as r
    societe, _, chantier, _ = _decor(client, django_user_model, 'lien')
    article = _article(societe)
    _achat(chantier, material=article)

    lignes, _ = r.lignes_du_chantier(chantier, main_doeuvre=False,
                                     etapes=False)
    ligne = [l for l in lignes if not l.is_section][0]
    assert ligne.material_id == article.pk


def test_quantite_unite_et_taux_de_l_achat_sont_recopies(
        client, django_user_model):
    from apps.btp import reprise_de_chantier as r
    _, _, chantier, _ = _decor(client, django_user_model, 'recopie')
    _achat(chantier, quantite='7', tva='5.5', unit='ml')

    lignes, _ = r.lignes_du_chantier(chantier, main_doeuvre=False,
                                     etapes=False)
    ligne = [l for l in lignes if not l.is_section][0]
    assert ligne.quantity == Decimal('7')
    assert ligne.unit == 'ml'
    assert ligne.vat_rate == Decimal('5.5')


def test_sans_avertissement_quand_tout_vient_du_catalogue(
        client, django_user_model):
    """Le decor ou rien ne cloche doit rester muet.

    Sans ce cas, un `avertissements()` qui renverrait toujours ses trois
    phrases passerait tous les autres tests.
    """
    from apps.btp import reprise_de_chantier as r
    societe, _, chantier, _ = _decor(client, django_user_model, 'muet')
    _achat(chantier, material=_article(societe))

    _, reprise = r.lignes_du_chantier(chantier, main_doeuvre=False,
                                      etapes=False)
    assert reprise.avertissements() == []


# ─── 3. LA MAIN-D'OEUVRE : HEURES, TAUX, ET LE ZERO ──────────────────────────

def test_les_heures_deviennent_quantite_et_le_taux_prix_unitaire(
        client, django_user_model):
    from apps.btp import reprise_de_chantier as r
    _, _, chantier, _ = _decor(client, django_user_model, 'heures')
    _heures(chantier, h='8', taux='38.50')

    lignes, _ = r.lignes_du_chantier(chantier, fournitures=False,
                                     etapes=False)
    ligne = [l for l in lignes if not l.is_section][0]
    assert ligne.quantity == Decimal('8')
    assert ligne.unit_price == Decimal('38.50')
    assert ligne.unit == r.UNITE_HEURE


def test_une_heure_de_salarie_ne_part_pas_a_zero_pour_cent(
        client, django_user_model):
    """Le zero du chantier est un fait interne, pas un taux de vente."""
    from apps.btp import reprise_de_chantier as r
    _, _, chantier, _ = _decor(client, django_user_model, 'salarie')
    _heures(chantier, tva='0')

    lignes, _ = r.lignes_du_chantier(chantier, fournitures=False,
                                     etapes=False)
    ligne = [l for l in lignes if not l.is_section][0]
    assert ligne.vat_rate == r.taux_de_vente_par_defaut()
    assert ligne.vat_rate != Decimal('0')


def test_le_taux_d_un_sous_traitant_est_lui_respecte(client,
                                                     django_user_model):
    """Un taux reellement saisi n'est pas ecrase par le defaut.

    Sans ce test, remplacer le taux de CHAQUE ligne de main-d'oeuvre par
    le defaut passerait inapercu.
    """
    from apps.btp import reprise_de_chantier as r
    _, _, chantier, _ = _decor(client, django_user_model, 'sous-traitant')
    _heures(chantier, tva='23')

    lignes, _ = r.lignes_du_chantier(chantier, fournitures=False,
                                     etapes=False)
    ligne = [l for l in lignes if not l.is_section][0]
    assert ligne.vat_rate == Decimal('23')


def test_le_taux_par_defaut_est_celui_du_modele_et_non_une_seconde_valeur():
    """Une deuxieme valeur recopiee sortirait l'ancien taux apres un
    changement de defaut -- sur des devis deja imprimes."""
    from apps.btp import reprise_de_chantier as r
    from apps.btp.models import BTPQuoteLine
    assert r.taux_de_vente_par_defaut() == \
        BTPQuoteLine._meta.get_field('vat_rate').default


def test_la_main_doeuvre_est_toujours_signalee_comme_prix_de_revient(
        client, django_user_model):
    from apps.btp import reprise_de_chantier as r
    _, _, chantier, _ = _decor(client, django_user_model, 'revient')
    _heures(chantier)

    _, reprise = r.lignes_du_chantier(chantier, fournitures=False,
                                      etapes=False)
    assert any('revient' in a for a in reprise.avertissements())


# ─── 4. LES ETAPES ───────────────────────────────────────────────────────────

def test_une_etape_devient_une_ligne_chiffrable_et_non_un_titre(
        client, django_user_model):
    """Une section ne peut pas porter de prix.

    C'est precisement pour les chiffrer qu'on veut les etapes au devis :
    en faire des sections les rendrait impossibles a valoriser avec
    l'ecran de modification de ligne.
    """
    from apps.btp import reprise_de_chantier as r
    _, _, chantier, _ = _decor(client, django_user_model, 'etape-ligne')
    _etape(chantier, nom='Tableau electrique')

    lignes, _ = r.lignes_du_chantier(chantier, fournitures=False,
                                     main_doeuvre=False)
    ligne = [l for l in lignes if not l.is_section][0]
    assert ligne.description == 'Tableau electrique'
    assert ligne.is_section is False
    assert ligne.quantity == 1
    assert ligne.unit == r.UNITE_ETAPE
    assert ligne.unit_price == 0


def test_les_etapes_gardent_l_ordre_du_planning(client, django_user_model):
    from apps.btp import reprise_de_chantier as r
    _, _, chantier, _ = _decor(client, django_user_model, 'planning')
    _etape(chantier, nom='Reception', ordre=3)
    _etape(chantier, nom='Visite', ordre=1)
    _etape(chantier, nom='Pose', ordre=2)

    lignes, _ = r.lignes_du_chantier(chantier, fournitures=False,
                                     main_doeuvre=False)
    noms = [l.description for l in lignes if not l.is_section]
    assert noms == ['Visite', 'Pose', 'Reception']


def test_les_etapes_sans_prix_sont_signalees(client, django_user_model):
    from apps.btp import reprise_de_chantier as r
    _, _, chantier, _ = _decor(client, django_user_model, 'etape-alerte')
    _etape(chantier)

    _, reprise = r.lignes_du_chantier(chantier, fournitures=False,
                                      main_doeuvre=False)
    assert any('sans prix' in a for a in reprise.avertissements())


# ─── 5. L'ECRITURE : LES LIGNES, LES TOTAUX ──────────────────────────────────

def test_reprendre_ecrit_les_lignes_et_recalcule_les_totaux(
        client, django_user_model):
    from apps.btp import reprise_de_chantier as r
    societe, acheteur, chantier, _ = _decor(client, django_user_model,
                                            'ecriture')
    _achat(chantier, quantite='3', prix='12', tva='20')
    devis = _devis(societe, acheteur, chantier)

    reprise = r.reprendre_le_chantier(devis, main_doeuvre=False, etapes=False)
    devis.refresh_from_db()

    assert reprise.fournitures == 1
    assert devis.lines.count() == 2          # la section et l'achat
    assert devis.total_ht == Decimal('36.00')
    assert devis.total_tva == Decimal('7.20')
    assert devis.total_ttc == Decimal('43.20')


def test_les_lignes_portent_leur_total_et_non_zero(client,
                                                   django_user_model):
    """`bulk_create` sauterait `save()`, qui calcule `total_ht`.

    Un devis afficherait alors ses prix unitaires et un total nul.
    """
    from apps.btp import reprise_de_chantier as r
    societe, acheteur, chantier, _ = _decor(client, django_user_model,
                                            'total-ligne')
    _achat(chantier, quantite='3', prix='12')
    devis = _devis(societe, acheteur, chantier)

    r.reprendre_le_chantier(devis, main_doeuvre=False, etapes=False)
    ligne = devis.lines.filter(is_section=False).first()
    assert ligne.total_ht == Decimal('36.00')


def test_une_section_n_ajoute_rien_au_total(client, django_user_model):
    """Trois sections comptees comme des lignes gonfleraient le devis."""
    from apps.btp import reprise_de_chantier as r
    societe, acheteur, chantier, _ = _decor(client, django_user_model,
                                            'section-total')
    _achat(chantier, quantite='1', prix='100', tva='20')
    _etape(chantier)
    devis = _devis(societe, acheteur, chantier)

    r.reprendre_le_chantier(devis, main_doeuvre=False)
    devis.refresh_from_db()
    # L'etape est a zero : le total ne vient que de l'achat.
    assert devis.total_ht == Decimal('100.00')


def test_un_devis_sans_chantier_ne_reprend_rien(client, django_user_model):
    from apps.btp import reprise_de_chantier as r
    societe, acheteur, chantier, _ = _decor(client, django_user_model,
                                            'sans-chantier')
    _achat(chantier)
    devis = _devis(societe, acheteur, chantier=None)

    reprise = r.reprendre_le_chantier(devis)
    assert reprise.total == 0
    assert devis.lines.count() == 0


def test_la_reprise_se_range_apres_les_lignes_deja_presentes(
        client, django_user_model):
    from apps.btp import reprise_de_chantier as r
    from apps.btp.models import BTPQuoteLine
    societe, acheteur, chantier, _ = _decor(client, django_user_model,
                                            'apres')
    _achat(chantier)
    devis = _devis(societe, acheteur, chantier)
    BTPQuoteLine.objects.create(quote=devis, description='Deja la',
                                quantity=1, unit_price=10, order=5)

    r.reprendre_le_chantier(devis, main_doeuvre=False, etapes=False)
    premieres = list(devis.lines.values_list('description', flat=True))
    assert premieres[0] == 'Deja la'
    assert min(devis.lines.exclude(description='Deja la').values_list(
        'order', flat=True)) > 5


# ─── 6. LES PHRASES ──────────────────────────────────────────────────────────

def test_le_resume_accorde_le_singulier_et_le_pluriel():
    from apps.btp.reprise_de_chantier import Reprise
    une = Reprise(fournitures=1)
    assert une.resume() == '1 fourniture reprise du chantier.'

    plusieurs = Reprise(fournitures=3)
    assert plusieurs.resume() == '3 fournitures reprises du chantier.'


def test_le_resume_enumere_les_trois_groupes():
    from apps.btp.reprise_de_chantier import Reprise
    phrase = Reprise(fournitures=3, main_doeuvre=2, etapes=4).resume()
    assert '3 fournitures' in phrase
    assert "2 lignes de main-d'œuvre" in phrase
    assert '4 étapes' in phrase
    assert ' et ' in phrase


def test_le_total_ne_compte_pas_les_sections():
    from apps.btp.reprise_de_chantier import Reprise
    assert Reprise(fournitures=6, etapes=3).total == 9


# ─── 7. L'ECRAN : LE CHANTIER PRESELECTIONNE, LES CASES, LA CREATION ─────────

def test_le_bouton_du_chantier_preselectionne_le_chantier_et_son_client(
        client, django_user_model):
    societe, acheteur, chantier, _ = _decor(client, django_user_model,
                                            'preselection')
    reponse = client.get(
        reverse('btp:quote_create') + f'?project={chantier.pk}')
    assert reponse.status_code == 200
    formulaire = reponse.context['form']
    assert formulaire.initial['project'] == chantier.pk
    assert formulaire.initial['customer'] == acheteur.pk


def test_un_pk_de_chantier_farfelu_ne_casse_pas_l_ecran(client,
                                                        django_user_model):
    """Un pk non numerique ferait lever ValueError au filtre : une 500."""
    _decor(client, django_user_model, 'farfelu')
    reponse = client.get(reverse('btp:quote_create') + '?project=abc')
    assert reponse.status_code == 200
    assert reponse.context['chantier'] is None


def test_le_chantier_d_une_autre_entreprise_n_est_pas_preselectionne(
        client, django_user_model):
    from apps.btp.models import BTPProject
    from apps.core.models import Company
    from apps.crm.models import Customer

    _decor(client, django_user_model, 'cloison')
    autre = Company.objects.create(name='Autre SA', slug='cloison-autre')
    client_autre = Customer.objects.create(company=autre, name='M. Autre')
    chantier_autre = BTPProject.objects.create(
        company=autre, name='Chez le voisin', customer=client_autre)

    reponse = client.get(
        reverse('btp:quote_create') + f'?project={chantier_autre.pk}')
    assert reponse.status_code == 200
    assert reponse.context['chantier'] is None
    assert 'Chez le voisin' not in reponse.content.decode()


def test_les_trois_cases_sont_a_l_ecran_de_creation(client,
                                                    django_user_model):
    _, _, chantier, _ = _decor(client, django_user_model, 'cases-ecran')
    reponse = client.get(
        reverse('btp:quote_create') + f'?project={chantier.pk}')
    texte = reponse.content.decode()
    for champ in ('reprendre_fournitures', 'reprendre_main_doeuvre',
                  'reprendre_etapes'):
        assert f'name="{champ}"' in texte
        assert 'checked' in texte


def test_les_cases_ne_sont_pas_a_l_ecran_de_modification(client,
                                                         django_user_model):
    """Les recocher sur un devis existant doublerait ses lignes."""
    societe, acheteur, chantier, _ = _decor(client, django_user_model,
                                            'cases-modif')
    devis = _devis(societe, acheteur, chantier)
    reponse = client.get(reverse('btp:quote_edit', args=[devis.pk]))
    texte = reponse.content.decode()
    assert 'name="reprendre_fournitures"' not in texte


def test_creer_un_devis_depuis_le_chantier_en_remplit_les_lignes(
        client, django_user_model):
    """Le parcours complet, tel que l'exploitant le fait."""
    from apps.btp.models import BTPQuote
    societe, acheteur, chantier, _ = _decor(client, django_user_model,
                                            'parcours')
    _achat(chantier, description='Ciment', quantite='3', prix='12')
    _heures(chantier, description='Macon', h='8', taux='38.50')
    _etape(chantier, nom='Reception')

    reponse = client.post(
        reverse('btp:quote_create'),
        _champs(project=str(chantier.pk), customer=str(acheteur.pk)),
        follow=True)
    assert reponse.status_code == 200

    devis = BTPQuote.objects.get(company=societe)
    designations = list(devis.lines.values_list('description', flat=True))
    assert 'Ciment' in designations
    assert 'Macon' in designations
    assert 'Reception' in designations
    assert devis.total_ht > 0


def test_les_cases_decochees_a_l_ecran_ne_reprennent_pas_leur_groupe(
        client, django_user_model):
    from apps.btp.models import BTPQuote
    societe, acheteur, chantier, _ = _decor(client, django_user_model,
                                            'decoche')
    _achat(chantier, description='Ciment')
    _heures(chantier, description='Macon')

    champs = _champs(project=str(chantier.pk), customer=str(acheteur.pk))
    del champs['reprendre_main_doeuvre']
    client.post(reverse('btp:quote_create'), champs, follow=True)

    devis = BTPQuote.objects.get(company=societe)
    designations = list(devis.lines.values_list('description', flat=True))
    assert 'Ciment' in designations
    assert 'Macon' not in designations


def test_l_ecran_annonce_ce_qu_il_a_repris_et_ce_qu_il_faut_relire(
        client, django_user_model):
    societe, acheteur, chantier, _ = _decor(client, django_user_model,
                                            'messages')
    _achat(chantier)
    _heures(chantier)

    reponse = client.post(
        reverse('btp:quote_create'),
        _champs(project=str(chantier.pk), customer=str(acheteur.pk)),
        follow=True)
    bandeaux = [m.message for m in reponse.context['messages']]
    assert any('reprises du chantier' in b for b in bandeaux)
    assert any("prix d'achat" in b for b in bandeaux)
    assert any('revient' in b for b in bandeaux)


def test_un_devis_sans_chantier_se_cree_toujours(client, django_user_model):
    """La reprise ne doit pas rendre le chantier obligatoire."""
    from apps.btp.models import BTPQuote
    societe, acheteur, _, _ = _decor(client, django_user_model, 'libre')

    client.post(reverse('btp:quote_create'),
                _champs(customer=str(acheteur.pk)), follow=True)
    devis = BTPQuote.objects.get(company=societe)
    assert devis.project_id is None
    assert devis.lines.count() == 0


# ─── 8. LA CLOISON ENTRE ENTREPRISES ─────────────────────────────────────────

def test_on_ne_peut_pas_poster_le_chantier_d_une_autre_entreprise(
        client, django_user_model):
    """Un queryset borne a l'affichage seulement laisse passer le POST.

    Le nom ne figurerait dans aucune liste deroulante -- et le devis
    serait pourtant cree sur le chantier du voisin.
    """
    from apps.btp.models import BTPProject, BTPQuote
    from apps.core.models import Company
    from apps.crm.models import Customer

    _, acheteur, _, _ = _decor(client, django_user_model, 'post-cloison')
    autre = Company.objects.create(name='Autre SA', slug='post-cloison-autre')
    client_autre = Customer.objects.create(company=autre, name='M. Autre')
    chantier_autre = BTPProject.objects.create(
        company=autre, name='Chez le voisin', customer=client_autre)

    reponse = client.post(
        reverse('btp:quote_create'),
        _champs(project=str(chantier_autre.pk), customer=str(acheteur.pk)))
    assert reponse.status_code == 200          # le formulaire est refuse
    assert BTPQuote.objects.count() == 0


def test_on_ne_peut_pas_poster_le_client_d_une_autre_entreprise(
        client, django_user_model):
    from apps.btp.models import BTPQuote
    from apps.core.models import Company
    from apps.crm.models import Customer

    _decor(client, django_user_model, 'post-client')
    autre = Company.objects.create(name='Autre SA', slug='post-client-autre')
    client_autre = Customer.objects.create(company=autre, name='M. Autre')

    reponse = client.post(reverse('btp:quote_create'),
                          _champs(customer=str(client_autre.pk)))
    assert reponse.status_code == 200
    assert BTPQuote.objects.count() == 0


def test_modifier_un_devis_dont_le_client_est_archive_reste_possible(
        client, django_user_model):
    """Borner le POST ne doit pas verrouiller les vieux devis.

    Le queryset d'affichage filtre `is_active=True`. L'appliquer tel quel
    en validation rendrait impossible la modification de tout devis dont
    le client a ete archive depuis.
    """
    societe, acheteur, chantier, _ = _decor(client, django_user_model,
                                            'archive')
    devis = _devis(societe, acheteur, chantier)
    acheteur.is_active = False
    acheteur.save(update_fields=['is_active'])

    reponse = client.post(
        reverse('btp:quote_edit', args=[devis.pk]),
        {'status': 'draft', 'issue_date': '2026-03-02', 'subject': 'Suite',
         'notes': '', 'customer': str(acheteur.pk),
         'project': str(chantier.pk)})
    assert reponse.status_code == 302
    devis.refresh_from_db()
    assert devis.subject == 'Suite'
