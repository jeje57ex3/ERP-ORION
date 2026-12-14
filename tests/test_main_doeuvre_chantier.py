# -*- coding: utf-8 -*-
"""Ajouter a la main la main-d'oeuvre d'un chantier, avec son prix.

LE MANQUE QUE CET ECRAN COMBLE

Deux modeles enregistraient deja des heures de chantier -- `BTPTimesheet`
(le pointage) et `TimeEntry` -- et AUCUN DES DEUX ne portait de prix. Les
heures du chantier existaient donc sans que leur cout existe, et
`actual_cost`, saisi a la main, etait le seul endroit ou la main-d'oeuvre
pouvait apparaitre : melangee a tout le reste, sans ligne a rouvrir.

POURQUOI PAS UNE FOURNITURE DE PLUS

`ProjectSupply` compte ce qu'on ACHETE. Y ranger des heures ferait entrer
la main-d'oeuvre dans « Total fournitures HT », et le chantier perdrait la
distinction qui rend son cout lisible : debourse materiaux d'un cote,
main-d'oeuvre de l'autre. Les deux se rejoignent dans `total_debourse`,
qui porte ce nom pour qu'on ne le confonde pas avec un de ses deux termes.

CE QUE CE FICHIER SURVEILLE

Un total recopie peut mentir de trois facons : ne pas se recalculer quand
on corrige la ligne, accepter un facteur negatif qui FAIT BAISSER le cout,
ou s'additionner deux fois. Chacune a son test.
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


def _heures(chantier, description='Macon', h='8', taux='38.50', **extra):
    from apps.btp.models import ProjectLabour
    valeurs = dict(description=description, hours=Decimal(h),
                   hourly_rate=Decimal(taux), work_date=date(2026, 3, 2))
    valeurs.update(extra)
    return ProjectLabour.objects.create(project=chantier, **valeurs)


# ─── 1. La saisie ────────────────────────────────────────────────────────────

def test_on_enregistre_des_heures_et_leur_prix(client, django_user_model):
    from apps.btp.models import ProjectLabour
    _, chantier, personne = _decor(client, django_user_model, 'martin-saisie')

    reponse = client.post(
        reverse('btp:project_labour_create', args=[chantier.pk]),
        {'description': "Macon — reprise d'enduit", 'work_date': '2026-03-02',
         'hours': '8', 'hourly_rate': '38.50'})

    assert reponse.status_code == 302, reponse.context['form'].errors
    ligne = ProjectLabour.objects.get(project=chantier)
    assert ligne.hours == Decimal('8.00')
    assert ligne.hourly_rate == Decimal('38.50')
    assert ligne.total_ht == Decimal('308.00')
    assert ligne.created_by == personne


def test_le_total_est_recalcule_quand_on_corrige_la_ligne(client,
                                                          django_user_model):
    """UN TOTAL RECOPIE QUI NE SE RECOPIE PAS EST UN FAUX TOTAL.

    C'est le defaut classique d'un montant stocke : il est juste a la
    creation et se fige. Corriger 8 h en 6 h laisserait 308 € sur une
    ligne qui en vaut 231 -- et le chantier porterait la difference sans
    que rien ne le signale.
    """
    _, chantier, _ = _decor(client, django_user_model, 'martin-corrige')
    ligne = _heures(chantier)
    assert ligne.total_ht == Decimal('308.00')

    reponse = client.post(
        reverse('btp:project_labour_edit', args=[ligne.pk]),
        {'description': 'Macon', 'work_date': '2026-03-02',
         'hours': '6', 'hourly_rate': '38.50'})

    assert reponse.status_code == 302, reponse.context['form'].errors
    ligne.refresh_from_db()
    assert ligne.total_ht == Decimal('231.00')


@pytest.mark.parametrize('champ,valeur', [
    ('hours', '-2'),
    ('hours', '0'),
    ('hourly_rate', '-38.50'),
])
def test_un_facteur_qui_ferait_baisser_le_cout_est_refuse(
        client, django_user_model, champ, valeur):
    """Le plus silencieux des faux totaux.

    Des heures negatives, ou un taux negatif, RETRANCHENT du cout du
    chantier. Rien ne clignote : le chantier a simplement l'air plus
    rentable qu'il ne l'est. Zero heure est refuse pour une autre raison --
    la ligne n'apprendrait rien.
    """
    from apps.btp.models import ProjectLabour
    _, chantier, _ = _decor(client, django_user_model,
                            f'martin-{champ}-{valeur}'.replace('.', '-'))

    donnees = {'description': 'Macon', 'work_date': '2026-03-02',
               'hours': '8', 'hourly_rate': '38.50'}
    donnees[champ] = valeur

    reponse = client.post(
        reverse('btp:project_labour_create', args=[chantier.pk]), donnees)

    assert reponse.status_code == 200
    assert champ in reponse.context['form'].errors
    assert not ProjectLabour.objects.filter(project=chantier).exists()


def test_un_taux_a_zero_reste_permis(client, django_user_model):
    """Du benevolat, un geste commercial, des heures payees ailleurs.

    Le pendant du test precedent : interdire le negatif ne doit pas
    interdire le zero, qui est une saisie legitime et garde sa valeur de
    trace.
    """
    from apps.btp.models import ProjectLabour
    _, chantier, _ = _decor(client, django_user_model, 'martin-zero-taux')

    reponse = client.post(
        reverse('btp:project_labour_create', args=[chantier.pk]),
        {'description': 'Geste commercial', 'work_date': '2026-03-02',
         'hours': '4', 'hourly_rate': '0'})

    assert reponse.status_code == 302, reponse.context['form'].errors
    assert ProjectLabour.objects.get(project=chantier).total_ht == Decimal('0')


def test_une_ligne_ordinaire_s_enregistre_sans_cocher_la_case(
        client, django_user_model):
    """Meme piege que sur les fournitures : une case decochee n'est pas
    envoyee, et un champ obligatoire refuserait toute saisie ordinaire."""
    from apps.btp.models import ProjectLabour
    _, chantier, _ = _decor(client, django_user_model, 'martin-mo-ordinaire')

    reponse = client.post(
        reverse('btp:project_labour_create', args=[chantier.pk]),
        {'description': 'Macon', 'work_date': '2026-03-02',
         'hours': '8', 'hourly_rate': '38.50'})

    assert reponse.status_code == 302, reponse.context['form'].errors
    assert ProjectLabour.objects.get(project=chantier).is_extra is False


# ─── 2. Les totaux, et le piege du double comptage ───────────────────────────

def test_la_main_doeuvre_ne_se_melange_pas_aux_fournitures(client,
                                                           django_user_model):
    """LA RAISON D'ETRE DU MODELE SEPARE.

    Si les heures entraient dans « Total fournitures HT », on ne pourrait
    plus lire sur quoi un chantier derape.
    """
    from apps.btp.models import ProjectSupply
    _, chantier, _ = _decor(client, django_user_model, 'martin-separe')
    ProjectSupply.objects.create(
        project=chantier, description='Sac de ciment', quantity=Decimal('1'),
        unit='u', unit_price=Decimal('100'), vat_rate=Decimal('20'),
        purchase_date=date(2026, 3, 2))
    _heures(chantier, h='10', taux='40')

    assert chantier.total_fournitures == Decimal('100.00')
    assert chantier.total_main_doeuvre == Decimal('400.00')
    assert chantier.total_debourse == Decimal('500.00')


def test_le_debourse_est_la_somme_et_non_un_double_comptage(client,
                                                            django_user_model):
    _, chantier, _ = _decor(client, django_user_model, 'martin-debourse')
    _heures(chantier, h='10', taux='40')

    assert chantier.total_debourse == (chantier.total_fournitures
                                       + chantier.total_main_doeuvre)
    assert chantier.total_debourse == Decimal('400.00')


def test_un_chantier_sans_main_doeuvre_totalise_zero(client,
                                                     django_user_model):
    """`Sum` rend None sur un ensemble vide. Sans le repli, le deborse
    leverait une erreur a l'addition."""
    _, chantier, _ = _decor(client, django_user_model, 'martin-mo-vide')

    assert chantier.total_main_doeuvre == Decimal('0')
    assert chantier.total_debourse == Decimal('0')


def test_le_total_des_heures_supplementaires_ne_compte_que_celles_la(
        client, django_user_model):
    _, chantier, _ = _decor(client, django_user_model, 'martin-mo-supp')
    _heures(chantier, 'Macon', h='10', taux='40')
    _heures(chantier, 'Reprise imprevue', h='5', taux='40', is_extra=True)

    assert chantier.total_main_doeuvre == Decimal('600.00')
    assert chantier.total_main_doeuvre_supplementaire == Decimal('200.00')


def test_le_total_ne_franchit_pas_le_chantier(client, django_user_model):
    _, chantier, _ = _decor(client, django_user_model, 'martin-mo-cloison')
    _, autre, _ = _decor(client, django_user_model, 'martin-mo-cloison-2')
    _heures(chantier, h='10', taux='40')
    _heures(autre, h='99', taux='99')

    assert chantier.total_main_doeuvre == Decimal('400.00')


# ─── 3. L'ecran ──────────────────────────────────────────────────────────────

def test_l_onglet_affiche_les_lignes_et_les_totaux(client,
                                                   django_user_model):
    _, chantier, _ = _decor(client, django_user_model, 'martin-mo-ecran')
    _heures(chantier, "Macon — reprise d'enduit", h='8', taux='38.50')

    html = client.get(reverse('btp:project_detail', args=[chantier.pk]),
                      {'tab': 'labour'}).content.decode()

    assert 'reprise d' in html
    # La page est rendue en francais : `floatformat` suit la langue active
    # et sort une VIRGULE decimale. Exiger le point ferait echouer un
    # affichage parfaitement juste -- deja constate en ecrivant ce test.
    assert '38,50' in html or '38.50' in html
    assert '308,00' in html or '308.00' in html
    assert "Déboursé total HT" in html


def test_l_onglet_existe_depuis_la_fiche_du_chantier(client,
                                                     django_user_model):
    """Un ecran qu'aucun lien n'atteint n'existe pas.

    Defaut deja rencontre dans ce depot : le code est juste, et rien ne
    l'appelle.
    """
    _, chantier, _ = _decor(client, django_user_model, 'martin-mo-lien')

    html = client.get(reverse('btp:project_detail',
                             args=[chantier.pk])).content.decode()

    assert '?tab=labour' in html
    assert reverse('btp:project_labour_create', args=[chantier.pk]) not in html


def test_le_bouton_d_ajout_est_dans_l_onglet(client, django_user_model):
    _, chantier, _ = _decor(client, django_user_model, 'martin-mo-bouton')

    html = client.get(reverse('btp:project_detail', args=[chantier.pk]),
                      {'tab': 'labour'}).content.decode()

    assert reverse('btp:project_labour_create', args=[chantier.pk]) in html


def test_aucune_apostrophe_ne_casse_le_confirm_de_suppression(
        client, django_user_model):
    """PREUVE MATERIELLE, ET UN PIEGE RENCONTRE EN ECRIVANT CET ECRAN.

    « Retirer cette main-d'oeuvre ? » part dans un `confirm('...')` pose en
    attribut HTML. Django echappe l'apostroph e droite en « &#x27; », que
    le navigateur REDECODE en apostrophe avant de lire le JavaScript : la
    chaine se referme au milieu, et le bouton Supprimer cesse de
    fonctionner -- sans erreur visible ailleurs que dans la console.

    On regarde donc les octets de l'attribut.
    """
    _, chantier, _ = _decor(client, django_user_model, 'martin-mo-confirm')
    ligne = _heures(chantier)

    html = client.get(reverse('btp:project_detail', args=[chantier.pk]),
                      {'tab': 'labour'}).content.decode()

    # `onsubmit` vient APRES `action` dans la balise : on lit donc vers
    # l'avant, jusqu'a la fin de la balise.
    debut = html.index(f'/main-doeuvre/{ligne.pk}/supprimer/')
    attribut = html[debut:html.index('>', debut)]
    assert 'onsubmit' in attribut, (
        'garde-fou : si le formulaire ne porte plus de confirm, ce test ne '
        'prouve rien')
    # On lit l'ARGUMENT du confirm, pas la balise entiere : l'attribut est
    # lui-meme delimite par des guillemets doubles, et c'est l'apostrophe
    # a l'interieur des simples qui casse.
    texte = attribut.split("confirm('")[1].split("')")[0]
    assert texte, 'garde-fou : argument du confirm introuvable'
    assert "'" not in texte and '&#x27;' not in texte, (
        'une apostrophe dans le confirm referme la chaine JavaScript au '
        f'milieu, et le bouton Supprimer cesse de fonctionner : {texte!r}')


# ─── 4. Le cloisonnement ─────────────────────────────────────────────────────

def test_on_n_ajoute_pas_de_main_doeuvre_au_chantier_d_une_autre_societe(
        client, django_user_model):
    from apps.btp.models import ProjectLabour
    _, chantier, _ = _decor(client, django_user_model, 'martin-mo-nous')
    _, voisin, _ = _decor(client, django_user_model, 'martin-mo-eux')
    # On est connecte comme le dernier decor cree : le chantier « chantier »
    # appartient donc a une AUTRE societe.

    reponse = client.post(
        reverse('btp:project_labour_create', args=[chantier.pk]),
        {'description': 'Macon', 'work_date': '2026-03-02',
         'hours': '8', 'hourly_rate': '38.50'})

    assert reponse.status_code == 404
    assert not ProjectLabour.objects.filter(project=chantier).exists()


def test_on_ne_modifie_pas_la_main_doeuvre_d_une_autre_societe(
        client, django_user_model):
    _, chantier, _ = _decor(client, django_user_model, 'martin-mod-nous')
    ligne = _heures(chantier)
    _, _, _ = _decor(client, django_user_model, 'martin-mod-eux')

    reponse = client.get(
        reverse('btp:project_labour_edit', args=[ligne.pk]))

    assert reponse.status_code == 404


def test_on_ne_supprime_pas_la_main_doeuvre_d_une_autre_societe(
        client, django_user_model):
    from apps.btp.models import ProjectLabour
    _, chantier, _ = _decor(client, django_user_model, 'martin-sup-nous')
    ligne = _heures(chantier)
    _, _, _ = _decor(client, django_user_model, 'martin-sup-eux')

    reponse = client.post(
        reverse('btp:project_labour_delete', args=[ligne.pk]))

    assert reponse.status_code == 404
    assert ProjectLabour.objects.filter(pk=ligne.pk).exists()


def test_la_suppression_refuse_un_GET(client, django_user_model):
    """Un GET destructeur se declenche au survol, a l'indexation ou au
    passage d'un antivirus."""
    from apps.btp.models import ProjectLabour
    _, chantier, _ = _decor(client, django_user_model, 'martin-sup-get')
    ligne = _heures(chantier)

    reponse = client.get(
        reverse('btp:project_labour_delete', args=[ligne.pk]))

    assert reponse.status_code == 405
    assert ProjectLabour.objects.filter(pk=ligne.pk).exists()


def test_aucun_confirm_de_la_page_ne_contient_d_apostrophe(client,
                                                           django_user_model):
    """Le defaut ci-dessus peut revenir a la prochaine phrase ecrite.

    « main-d'oeuvre », « l'achat », « n'est pas » : la langue francaise est
    pleine d'apostrophes, et chacune, posee dans un `confirm('...')`,
    referme la chaine au milieu. On regarde donc TOUS les confirm de la
    fiche chantier, pas seulement celui qu'on vient de corriger.
    """
    import re
    _, chantier, _ = _decor(client, django_user_model, 'martin-tous-confirm')
    _heures(chantier)

    for onglet in ('info', 'labour', 'supplies'):
        html = client.get(reverse('btp:project_detail', args=[chantier.pk]),
                          {'tab': onglet}).content.decode()
        for texte in re.findall(r"confirm\('([^\"]*?)'\)", html):
            assert "'" not in texte and '&#x27;' not in texte, (
                f'onglet « {onglet} » : {texte!r} casse sa chaine JavaScript')


def test_une_heure_ne_porte_pas_de_tva(client, django_user_model):
    """`ProjectSupply` expose `total_tva` ; `ProjectLabour` aussi, a zero.

    Une heure de salarie n'est pas une depense soumise a TVA deductible :
    c'est un cout interne. Lui coller un taux ferait croire a une TVA
    recuperable qui n'existe pas. La propriete existe quand meme, pour
    qu'un ecran qui parcourt les deux sortes de lignes ne tombe pas sur une
    AttributeError -- et elle est testee pour ne pas etre du code juste que
    personne n'exerce.
    """
    _, chantier, _ = _decor(client, django_user_model, 'martin-mo-tva')
    ligne = _heures(chantier, h='8', taux='38.50')

    assert ligne.total_ht == Decimal('308.00')
    assert ligne.total_tva == Decimal('0')
