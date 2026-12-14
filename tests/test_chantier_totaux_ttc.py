# -*- coding: utf-8 -*-
"""Les totaux du chantier, taxe comprise.

CE QUI MANQUAIT

Le chantier affichait « Total fournitures HT » et « Total main-d'oeuvre »,
et rien d'autre. Or le montant qui sort du compte en banque n'est pas le
HT : c'est le TTC. Le HT sert a comparer au budget et au devis, le TTC a
retrouver les factures -- les deux repondent a des questions differentes,
et l'ecran n'en portait qu'une.

LE DEFAUT QU'IL FALLAIT NE PAS ECRIRE

Un TTC s'obtient en multipliant un HT par un taux. La tentation est de
prendre LE taux du chantier et de l'appliquer au total. Un chantier
melange couramment 20 %, 23 %, 5,5 % et 0 % -- la TVA doit donc se sommer
LIGNE PAR LIGNE, et ce fichier le verifie en montant un chantier a quatre
taux differents dont le resultat est faux sous n'importe quel taux unique.

LE CHOIX FAIT SUR LA MAIN-D'OEUVRE

`ProjectLabour.total_tva` renvoyait `Decimal('0')` en dur. Une heure de
salarie n'a en effet pas de TVA deductible -- mais la meme table sert aux
interimaires et aux sous-traitants, dont la facture en porte. Le taux est
donc devenu un champ par ligne, A ZERO PAR DEFAUT : l'inverse des
fournitures, et c'est voulu.
"""
from datetime import date
from decimal import Decimal

import pytest
from django.urls import reverse

pytestmark = pytest.mark.django_db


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
    return societe, chantier, personne


def _achat(chantier, prix, tva, quantite='1', **extra):
    from apps.btp.models import ProjectSupply
    valeurs = dict(description='Ciment', quantity=Decimal(quantite),
                   unit_price=Decimal(prix), vat_rate=Decimal(tva),
                   purchase_date=date(2026, 3, 2))
    valeurs.update(extra)
    return ProjectSupply.objects.create(project=chantier, **valeurs)


def _heures(chantier, h='8', taux='38.50', tva='0', **extra):
    from apps.btp.models import ProjectLabour
    valeurs = dict(description='Macon', hours=Decimal(h),
                   hourly_rate=Decimal(taux), vat_rate=Decimal(tva),
                   work_date=date(2026, 3, 2))
    valeurs.update(extra)
    return ProjectLabour.objects.create(project=chantier, **valeurs)


def _champs(**extra):
    valeurs = {'description': 'Macon', 'work_date': '2026-03-02',
               'hours': '8', 'hourly_rate': '38.50'}
    valeurs.update(extra)
    return valeurs


# ─── 1. Une ligne porte son propre TTC ───────────────────────────────────────

def test_une_fourniture_porte_son_total_ttc(client, django_user_model):
    _, chantier, _ = _decor(client, django_user_model, 'martin-f-ttc')
    achat = _achat(chantier, '100', '20')

    assert achat.total_ht == Decimal('100.00')
    assert achat.total_tva == Decimal('20.00')
    assert achat.total_ttc == Decimal('120.00')


def test_une_heure_de_salarie_a_un_ttc_egal_a_son_ht(client,
                                                     django_user_model):
    """ET CE N'EST PAS UN DEFAUT D'AFFICHAGE.

    Zero pour cent est le cas le plus frequent de cette table. Voir le TTC
    egal au HT EST l'information -- ces heures ne portent pas de TVA.
    """
    _, chantier, _ = _decor(client, django_user_model, 'martin-salarie')
    ligne = _heures(chantier, tva='0')

    assert ligne.total_ht == Decimal('308.00')
    assert ligne.total_tva == Decimal('0')
    assert ligne.total_ttc == ligne.total_ht


def test_un_sous_traitant_porte_la_tva_de_sa_facture(client,
                                                     django_user_model):
    """LE TAUX EN DUR, LUI, NE POUVAIT PAS DIRE CA.

    `total_tva` renvoyait `Decimal('0')` quoi qu'il arrive. Une facture de
    sous-traitant a 20 % apparaissait donc hors taxe sur le chantier, et
    le TTC du chantier etait faux de ce montant-la.
    """
    _, chantier, _ = _decor(client, django_user_model, 'martin-st')
    ligne = _heures(chantier, h='10', taux='50', tva='20')

    assert ligne.total_ht == Decimal('500.00')
    assert ligne.total_tva == Decimal('100.00')
    assert ligne.total_ttc == Decimal('600.00')


# ─── 2. Le total du chantier, ligne par ligne ────────────────────────────────

def test_la_tva_des_fournitures_se_somme_a_chaque_taux(client,
                                                       django_user_model):
    """LE TEST QUI INTERDIT « HT x LE taux ».

    Quatre lignes, quatre taux. Le resultat juste est 68,75 ; applique au
    total HT de 430, aucun taux unique ne le donne -- ni 20 (86), ni 23
    (98,90), ni 5,5 (23,65). Un total obtenu par un taux global echouerait
    donc ici, quel que soit le taux choisi.
    """
    _, chantier, _ = _decor(client, django_user_model, 'martin-melange')
    _achat(chantier, '100', '20')     # 20,00
    _achat(chantier, '200', '23')     # 46,00
    _achat(chantier, '50', '5.5')     # 2,75
    _achat(chantier, '80', '0')       # 0,00

    assert chantier.total_fournitures == Decimal('430.00')
    assert chantier.total_fournitures_tva == Decimal('68.75')
    assert chantier.total_fournitures_ttc == Decimal('498.75')


def test_la_tva_des_fournitures_vaut_ce_que_python_calcule_ligne_a_ligne(
        client, django_user_model):
    """LA SOMME EST FAITE EN SQL, LE TEMOIN EST FAIT EN PYTHON.

    `_somme_de_la_tva` agrege avec un `ExpressionWrapper` : c'est la base
    qui multiplie et divise, avec ses propres regles d'arrondi. Ce test
    recalcule le meme montant en Python, ligne par ligne, et exige
    l'egalite -- la seule preuve que l'expression SQL honore bien le taux
    de CHAQUE ligne et non celui de la derniere.
    """
    _, chantier, _ = _decor(client, django_user_model, 'martin-temoin')
    for prix, tva in (('100', '20'), ('200', '23'), ('50', '5.5'), ('80', '0')):
        _achat(chantier, prix, tva)

    en_python = sum((ligne.total_ht * ligne.vat_rate / 100
                     for ligne in chantier.supplies.all()), Decimal('0'))

    assert chantier.total_fournitures_tva == en_python


def test_la_tva_de_la_main_doeuvre_se_somme_aussi_par_ligne(
        client, django_user_model):
    """Des salaries a zero et un interimaire a 20 % sur le meme chantier."""
    _, chantier, _ = _decor(client, django_user_model, 'martin-mo-melange')
    _heures(chantier, h='8', taux='38.50', tva='0')     # 308,00 HT, 0 TVA
    _heures(chantier, h='10', taux='50', tva='20')      # 500,00 HT, 100 TVA

    assert chantier.total_main_doeuvre == Decimal('808.00')
    assert chantier.total_main_doeuvre_tva == Decimal('100.00')
    assert chantier.total_main_doeuvre_ttc == Decimal('908.00')


def test_la_main_doeuvre_sans_aucun_taux_a_un_ttc_egal_au_ht(
        client, django_user_model):
    _, chantier, _ = _decor(client, django_user_model, 'martin-mo-zero')
    _heures(chantier, tva='0')
    _heures(chantier, h='4', taux='30', tva='0')

    assert chantier.total_main_doeuvre == Decimal('428.00')
    assert chantier.total_main_doeuvre_tva == Decimal('0')
    assert chantier.total_main_doeuvre_ttc == chantier.total_main_doeuvre


def test_un_chantier_vide_n_a_pas_de_tva_plutot_que_none(client,
                                                         django_user_model):
    """`Sum` sur une table vide renvoie `None`, pas zero.

    Un `None` qui remonte jusqu'au gabarit n'y affiche rien du tout : le
    chantier perdrait ses deux lignes de total au lieu d'afficher 0,00.
    """
    _, chantier, _ = _decor(client, django_user_model, 'martin-vide')

    assert chantier.total_fournitures_tva == Decimal('0')
    assert chantier.total_main_doeuvre_tva == Decimal('0')
    assert chantier.total_fournitures_ttc == Decimal('0')
    assert chantier.total_main_doeuvre_ttc == Decimal('0')
    assert chantier.total_debourse_ttc == Decimal('0')


# ─── 3. Le debourse total ────────────────────────────────────────────────────

def test_le_debourse_ttc_est_la_somme_des_deux_ttc(client, django_user_model):
    """ET C'EST LE SEUL TOTAL QUI PEUT ETRE ADDITIONNE DEUX FOIS.

    Le debourse porte ce nom pour qu'on ne le confonde pas avec un de ses
    deux termes. Son TTC doit donc valoir exactement la somme des deux
    autres TTC -- ni le HT plus une TVA globale, ni un des deux.
    """
    _, chantier, _ = _decor(client, django_user_model, 'martin-debourse')
    _achat(chantier, '100', '20')                   # 100 HT, 20 TVA
    _achat(chantier, '200', '23')                   # 200 HT, 46 TVA
    _heures(chantier, h='10', taux='50', tva='20')  # 500 HT, 100 TVA
    _heures(chantier, h='8', taux='38.50', tva='0')  # 308 HT, 0 TVA

    assert chantier.total_debourse == Decimal('1108.00')
    assert chantier.total_debourse_tva == Decimal('166.00')
    assert chantier.total_debourse_ttc == Decimal('1274.00')
    assert (chantier.total_debourse_ttc
            == chantier.total_fournitures_ttc + chantier.total_main_doeuvre_ttc)


def test_le_debourse_ttc_n_est_pas_le_debourse_ht(client, django_user_model):
    """Le temoin d'une erreur de cablage : les deux doivent differer.

    Si `total_debourse_ttc` avait ete branche sur le HT -- une erreur de
    copie plausible, les deux noms ne different que de trois lettres --
    tous les tests ci-dessus a taux zero passeraient encore.
    """
    _, chantier, _ = _decor(client, django_user_model, 'martin-pas-ht')
    _achat(chantier, '100', '20')

    assert chantier.total_debourse_ttc > chantier.total_debourse


# ─── 4. L'ecran du chantier ──────────────────────────────────────────────────
#
# LES TABLEAUX VIVENT DANS DES ONGLETS, ET LES TESTS DOIVENT LES OUVRIR.
#
# `project_detail` rend « ?tab=info » par defaut, et le gabarit n'ecrit les
# tableaux des fournitures et de la main-d'oeuvre que sous « ?tab=supplies »
# et « ?tab=labour ». Un test qui demande la page nue ne voit donc AUCUN de
# ces totaux -- et prendrait son propre oubli pour une absence de code.

def _onglet(client, chantier, onglet):
    page = client.get(
        reverse('btp:project_detail', args=[chantier.pk]) + f'?tab={onglet}')
    assert page.status_code == 200
    return page.content.decode()


def test_l_onglet_fournitures_affiche_son_total_ttc(client,
                                                    django_user_model):
    _, chantier, _ = _decor(client, django_user_model, 'martin-ecran-f')
    _achat(chantier, '100', '20')

    texte = _onglet(client, chantier, 'supplies')

    assert 'TVA sur les fournitures' in texte
    assert 'Total fournitures TTC' in texte


def test_l_onglet_main_doeuvre_affiche_les_trois_totaux_ttc(
        client, django_user_model):
    """Les trois, parce que c'est la que le chantier se totalise.

    L'onglet « Main-d'oeuvre » est le seul endroit ou les deux deboursés
    se rejoignent : il porte donc aussi le rappel du TTC des fournitures
    et le debourse total.
    """
    _, chantier, _ = _decor(client, django_user_model, 'martin-ecran-mo')
    _achat(chantier, '100', '20')
    _heures(chantier, h='10', taux='50', tva='20')

    texte = _onglet(client, chantier, 'labour')

    assert "TVA sur la main-d'œuvre" in texte
    assert "Total main-d'œuvre TTC" in texte
    assert 'Total fournitures TTC' in texte
    assert 'Déboursé total TTC' in texte


def test_l_ecran_affiche_les_montants_taxe_comprise(client,
                                                    django_user_model):
    """Les nombres, pas seulement les libelles.

    Un libelle pose au-dessus d'une case vide ne dit rien. Les montants
    attendus ici sont absents du HT : ils ne peuvent venir que du calcul
    TTC.

    DEUX LIGNES ET NON UNE, ET C'EST LA MOITIE DU TEST. Avec une seule
    fourniture, le TTC de la ligne et le total du pied valent le meme
    nombre : chercher « 120,00 » serait satisfait par l'un OU par l'autre,
    et une colonne qui afficherait le HT passerait inapercue. Les trois
    montants exiges ici -- 120,00 sur la premiere ligne, 246,00 sur la
    seconde, 366,00 dans le pied -- sont distincts entre eux ET distincts
    des HT correspondants (100, 200, 300). Chacun ne peut venir que de son
    propre endroit.

    LA VIRGULE N'EST PAS UN DETAIL D'ECRITURE. Le gabarit rend « 120,00 € »
    et non « 120.00 » : `floatformat` passe par la locale, qui est le
    francais. Chercher « 120.00 » ferait echouer ce test sur un affichage
    parfaitement juste -- la sonde qui a mesure ces octets est ce qui a
    tranche entre les deux.
    """
    _, chantier, _ = _decor(client, django_user_model, 'martin-montants')
    _achat(chantier, '100', '20')                    # 100 HT -> 120 TTC
    _achat(chantier, '200', '23')                    # 200 HT -> 246 TTC
    _heures(chantier, h='10', taux='50', tva='20')   # 500 HT -> 600 TTC
    _heures(chantier, h='8', taux='38.50', tva='0')  # 308 HT -> 308 TTC

    fournitures = _onglet(client, chantier, 'supplies')
    main_doeuvre = _onglet(client, chantier, 'labour')

    assert '120,00' in fournitures        # la premiere ligne, TTC
    assert '246,00' in fournitures        # la seconde ligne, TTC
    assert '366,00' in fournitures        # leur total TTC
    assert '600,00' in main_doeuvre       # la ligne de sous-traitance, TTC
    assert '908,00' in main_doeuvre       # le total main-d'oeuvre TTC
    assert '1274,00' in main_doeuvre      # le debourse TTC


def test_le_pied_du_tableau_ne_recopie_pas_une_ligne(client,
                                                     django_user_model):
    """LE PIED ET LES LIGNES SONT DEUX ENDROITS, ET DEUX DEFAUTS POSSIBLES.

    Un pied branche sur le HT et des lignes justes se lisent comme un
    tableau ou la derniere addition est fausse ; des lignes branchees sur
    le HT et un pied juste se lisent comme un total qui sort de nulle
    part. Ce test exige que le pied porte un nombre qu'AUCUNE ligne ne
    porte -- 366,00 n'est ni 120,00 ni 246,00, et n'est surtout pas
    300,00, le total HT.
    """
    _, chantier, _ = _decor(client, django_user_model, 'martin-pied')
    _achat(chantier, '100', '20')
    _achat(chantier, '200', '23')

    texte = _onglet(client, chantier, 'supplies')
    pied = texte[texte.index('Total fournitures HT'):]

    assert '366,00' in pied               # le TTC, dans le pied
    assert '300,00' in pied               # le HT, dans le meme pied
    assert '66,00' in pied                # la TVA, entre les deux


def test_chaque_ligne_affiche_son_taux_et_son_ttc(client, django_user_model):
    """Le total ne se verifie pas sans voir les lignes qui le composent.

    Un chef de chantier qui trouve le TTC trop haut doit pouvoir retrouver
    LAQUELLE des lignes porte 23 % -- sinon il n'a qu'un nombre a croire
    ou a refuser en bloc. Les deux tableaux portent donc la colonne, celui
    des fournitures comme celui des heures.
    """
    _, chantier, _ = _decor(client, django_user_model, 'martin-lignes')
    _achat(chantier, '200', '23')
    _heures(chantier, h='10', taux='50', tva='20')

    fournitures = _onglet(client, chantier, 'supplies')
    main_doeuvre = _onglet(client, chantier, 'labour')

    lignes_f = fournitures[:fournitures.index('Total fournitures HT')]
    lignes_mo = main_doeuvre[:main_doeuvre.index("Total main-d")]

    assert '23 %' in lignes_f             # le taux, SUR la ligne
    assert '246,00' in lignes_f           # son TTC, sur la meme ligne
    assert '20 %' in lignes_mo            # le taux de la main-d'oeuvre
    assert '600,00' in lignes_mo          # son TTC


def test_une_heure_de_salarie_affiche_zero_pour_cent_et_non_un_tiret(
        client, django_user_model):
    """UN TIRET SE LIT « ON NE SAIT PAS », UN ZERO SE LIT « PAS DE TVA ».

    C'est la difference entre une information et un trou, sur la ligne la
    plus frequente du tableau.
    """
    _, chantier, _ = _decor(client, django_user_model, 'martin-zero-affiche')
    _heures(chantier, tva='0')

    texte = _onglet(client, chantier, 'labour')

    assert '0 %' in texte
    assert '308,00' in texte              # son TTC, egal a son HT


# ─── 5. La saisie du taux ────────────────────────────────────────────────────

def test_l_ecran_de_saisie_propose_le_taux_de_tva(client, django_user_model):
    _, chantier, _ = _decor(client, django_user_model, 'martin-saisie-tva')

    page = client.get(
        reverse('btp:project_labour_create', args=[chantier.pk]))
    texte = page.content.decode()

    assert page.status_code == 200
    assert 'name="vat_rate"' in texte
    assert 'id="total-ttc-apercu"' in texte


def test_on_enregistre_un_sous_traitant_avec_son_taux(client,
                                                      django_user_model):
    from apps.btp.models import ProjectLabour
    _, chantier, _ = _decor(client, django_user_model, 'martin-post-st')

    reponse = client.post(
        reverse('btp:project_labour_create', args=[chantier.pk]),
        _champs(hours='10', hourly_rate='50', vat_rate='20'))

    assert reponse.status_code == 302, reponse.context['form'].errors
    ligne = ProjectLabour.objects.get(project=chantier)
    assert ligne.vat_rate == Decimal('20.00')
    assert ligne.total_ttc == Decimal('600.00')


def test_une_case_de_tva_vide_vaut_zero_et_non_un_refus(client,
                                                        django_user_model):
    """LE CAS ORDINAIRE NE DOIT PAS DEMANDER UNE SAISIE DE PLUS.

    Une heure de salarie n'a pas de TVA. Exiger « 0 » a chaque ligne
    ajouterait un geste a la saisie la plus frequente de l'ecran -- et
    tous les ecrans qui enregistraient une ligne avant ce champ
    recevraient un refus.
    """
    from apps.btp.models import ProjectLabour
    _, chantier, _ = _decor(client, django_user_model, 'martin-vide-tva')

    reponse = client.post(
        reverse('btp:project_labour_create', args=[chantier.pk]),
        _champs(vat_rate=''))

    assert reponse.status_code == 302, reponse.context['form'].errors
    assert ProjectLabour.objects.get(project=chantier).vat_rate == Decimal('0')


def test_un_taux_negatif_est_refuse(client, django_user_model):
    """Il FERAIT BAISSER le TTC sous le HT, le plus silencieux des faux."""
    from apps.btp.models import ProjectLabour
    _, chantier, _ = _decor(client, django_user_model, 'martin-tva-negative')

    reponse = client.post(
        reverse('btp:project_labour_create', args=[chantier.pk]),
        _champs(vat_rate='-20'))

    assert reponse.status_code == 200
    assert 'vat_rate' in reponse.context['form'].errors
    assert not ProjectLabour.objects.filter(project=chantier).exists()


def test_un_montant_saisi_a_la_place_du_taux_est_refuse(client,
                                                        django_user_model):
    """LE PIEGE DE CE CHAMP, ET LA RAISON DE SA BORNE.

    La case est juste a cote du taux horaire. « 28 » y a l'air plausible,
    et rien dans le calcul ne s'en plaindrait : le chantier afficherait
    28 % de TVA sur de la main-d'oeuvre, et personne ne le verrait avant
    le bilan. Au-dela de 100, c'est un montant, pas un pourcentage.
    """
    from apps.btp.models import ProjectLabour
    _, chantier, _ = _decor(client, django_user_model, 'martin-tva-montant')

    reponse = client.post(
        reverse('btp:project_labour_create', args=[chantier.pk]),
        _champs(vat_rate='280'))

    assert reponse.status_code == 200
    assert 'pourcentage' in str(reponse.context['form'].errors['vat_rate'])
    assert not ProjectLabour.objects.filter(project=chantier).exists()


def test_cent_pour_cent_reste_accepte(client, django_user_model):
    """La borne est inclusive : 100 % est absurde en pratique mais LEGAL.

    Refuser 100 ferait de la borne une regle metier inventee, alors
    qu'elle ne sert qu'a distinguer un taux d'un montant.
    """
    from apps.btp.models import ProjectLabour
    _, chantier, _ = _decor(client, django_user_model, 'martin-tva-cent')

    reponse = client.post(
        reverse('btp:project_labour_create', args=[chantier.pk]),
        _champs(vat_rate='100'))

    assert reponse.status_code == 302, reponse.context['form'].errors
    assert ProjectLabour.objects.get(project=chantier).vat_rate == Decimal('100')


# ─── 6. Ce que le champ ne doit pas avoir change ─────────────────────────────

def test_le_taux_par_defaut_de_la_main_doeuvre_est_zero(client,
                                                        django_user_model):
    """L'INVERSE DES FOURNITURES, ET C'EST VOULU.

    Une fourniture par defaut a 20 % : tout achat chez un negoce porte de
    la TVA. Une heure, non. Mettre 20 par defaut ferait apparaitre sur
    chaque chantier une TVA recuperable qui n'existe pas.
    """
    from apps.btp.models import ProjectLabour, ProjectSupply
    _, chantier, _ = _decor(client, django_user_model, 'martin-defauts')

    assert ProjectLabour._meta.get_field('vat_rate').default == 0
    assert ProjectSupply._meta.get_field('vat_rate').default == 20


def test_les_totaux_ht_n_ont_pas_bouge(client, django_user_model):
    """Le garde-fou de cette livraison.

    Ajouter du TTC ne doit rien changer au HT : c'est lui qui se compare
    au devis et au budget, et un chantier dont le HT bouge d'une version a
    l'autre perd toute comparaison dans le temps.
    """
    _, chantier, _ = _decor(client, django_user_model, 'martin-ht-stable')
    _achat(chantier, '100', '20')
    _achat(chantier, '200', '23')
    _heures(chantier, h='10', taux='50', tva='20')

    assert chantier.total_fournitures == Decimal('300.00')
    assert chantier.total_main_doeuvre == Decimal('500.00')
    assert chantier.total_debourse == Decimal('800.00')
