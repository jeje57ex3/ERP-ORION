# -*- coding: utf-8 -*-
"""Marquer une fourniture comme supplementaire (non prevue).

POURQUOI AU MOMENT DE L'ACHAT

Un depassement se lit toujours trop tard : a la fin du chantier, personne
ne sait plus quelle part des fournitures le devis avait chiffree et quelle
part est venue en plus. La case se coche pendant qu'on sait encore
pourquoi on a fait cette depense.

LES TROIS FACONS DONT UNE CASE A COCHER RATE

1. ELLE BLOQUE L'ENREGISTREMENT. Un navigateur n'envoie RIEN pour une case
   decochee. Un champ rendu obligatoire refuse alors toute fourniture
   ordinaire, en reclamant une case que l'ecran presente comme facultative.
2. ELLE NE SE REVOIT NULLE PART. Cochee puis invisible dans la liste, la
   saisie est perdue : on ne peut ni la verifier ni la corriger.
3. ELLE NE SE TOTALISE PAS. C'est le montant, compare au total, qui dit
   si un chantier derape. Sans lui la case n'est qu'une decoration.

Un test par defaut, plus celui du total qui ne doit pas s'ajouter deux
fois.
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
    return societe, chantier


def _achat(chantier, description, total, **extra):
    from apps.btp.models import ProjectSupply
    valeurs = dict(description=description, quantity=Decimal('1'), unit='u',
                   unit_price=Decimal(total), vat_rate=Decimal('20'),
                   purchase_date=date(2026, 3, 2))
    valeurs.update(extra)
    return ProjectSupply.objects.create(project=chantier, **valeurs)


# ─── 1. La case ne doit pas bloquer l'enregistrement ─────────────────────────

def test_une_fourniture_ordinaire_s_enregistre_sans_cocher_la_case(
        client, django_user_model):
    """LE PIEGE PRINCIPAL D'UNE CASE A COCHER.

    Le navigateur n'envoie rien pour une case decochee. Si le champ etait
    obligatoire, l'ecran refuserait toute fourniture ordinaire -- c'est-a-
    dire la quasi-totalite des saisies -- en reclamant une case presentee
    comme facultative.
    """
    from apps.btp.models import ProjectSupply
    _, chantier = _decor(client, django_user_model, 'martin-ordinaire')

    reponse = client.post(
        reverse('btp:project_supply_create', args=[chantier.pk]),
        {'description': 'Sac de ciment', 'quantity': '4',
         'unit_price': '7.50', 'purchase_date': '2026-03-02'})

    assert reponse.status_code == 302, reponse.context['form'].errors
    assert ProjectSupply.objects.get(project=chantier).is_extra is False


def test_cocher_la_case_marque_bien_la_fourniture(client, django_user_model):
    from apps.btp.models import ProjectSupply
    _, chantier = _decor(client, django_user_model, 'martin-cochee')

    reponse = client.post(
        reverse('btp:project_supply_create', args=[chantier.pk]),
        {'description': 'Gaine en plus', 'quantity': '2',
         'unit_price': '12.00', 'purchase_date': '2026-03-02',
         'is_extra': 'on'})

    assert reponse.status_code == 302, reponse.context['form'].errors
    assert ProjectSupply.objects.get(project=chantier).is_extra is True


def test_decocher_la_case_revient_en_arriere(client, django_user_model):
    """Une marque posee par erreur doit pouvoir s'enlever.

    C'est le pendant du premier test : une case que l'absence de valeur
    laisse a `True` serait un sens unique, et le total ne redescendrait
    jamais.
    """
    _, chantier = _decor(client, django_user_model, 'martin-decoche')
    achat = _achat(chantier, 'Gaine en plus', '12.00', is_extra=True)

    reponse = client.post(
        reverse('btp:project_supply_edit', args=[achat.pk]),
        {'description': 'Gaine en plus', 'quantity': '1',
         'unit_price': '12.00', 'purchase_date': '2026-03-02'})

    assert reponse.status_code == 302, reponse.context['form'].errors
    achat.refresh_from_db()
    assert achat.is_extra is False


def test_la_case_est_bien_sur_l_ecran_et_decochee_par_defaut(
        client, django_user_model):
    """Un champ ajoute au formulaire mais absent du gabarit ne se voit pas.

    Defaut deja rencontre dans ce depot : le code est juste, et rien ne
    l'appelle. On regarde donc le HTML rendu.
    """
    _, chantier = _decor(client, django_user_model, 'martin-ecran')

    html = client.get(
        reverse('btp:project_supply_create', args=[chantier.pk])
    ).content.decode()

    assert 'name="is_extra"' in html, 'la case n est pas sur l ecran'
    assert 'name="is_extra"' in html and 'checked' not in html.split(
        'name="is_extra"')[1].split('>')[0], (
        'la case sort cochee : toute fourniture serait supplementaire par '
        'defaut')


# ─── 2. La marque doit se revoir dans la liste ───────────────────────────────

def test_la_liste_du_chantier_montre_la_marque(client, django_user_model):
    _, chantier = _decor(client, django_user_model, 'martin-liste')
    _achat(chantier, 'Gaine en plus', '12.00', is_extra=True)

    html = client.get(
        reverse('btp:project_detail', args=[chantier.pk]),
        {'tab': 'supplies'}).content.decode()

    assert 'Supplémentaire' in html


def test_la_liste_ne_marque_pas_une_fourniture_ordinaire(client,
                                                         django_user_model):
    """Garde-fou du test precedent : sans lui, un gabarit qui afficherait la
    marque sur CHAQUE ligne passerait aussi."""
    _, chantier = _decor(client, django_user_model, 'martin-liste-nette')
    _achat(chantier, 'Sac de ciment', '7.50')

    html = client.get(
        reverse('btp:project_detail', args=[chantier.pk]),
        {'tab': 'supplies'}).content.decode()

    assert 'Sac de ciment' in html, (
        'garde-fou : si la fourniture elle-meme n est pas affichee, '
        'l absence de la marque ne prouve rien')
    assert 'Supplémentaire' not in html


# ─── 3. Le total, et le piege du double comptage ─────────────────────────────

def test_le_total_des_supplementaires_ne_compte_que_celles_la(
        client, django_user_model):
    _, chantier = _decor(client, django_user_model, 'martin-total')
    _achat(chantier, 'Sac de ciment', '100.00')
    _achat(chantier, 'Gaine en plus', '30.00', is_extra=True)
    _achat(chantier, 'Casse carrelage', '20.00', is_extra=True)

    assert chantier.total_fournitures_supplementaires == Decimal('50.00')


def test_les_supplementaires_sont_une_PART_du_total_et_non_un_ajout(
        client, django_user_model):
    """Ces achats ont bien ete payes : les additionner deux fois gonflerait
    le cout du chantier. L'ecran dit « dont », et le calcul doit le dire
    aussi."""
    _, chantier = _decor(client, django_user_model, 'martin-part')
    _achat(chantier, 'Sac de ciment', '100.00')
    _achat(chantier, 'Gaine en plus', '30.00', is_extra=True)

    assert chantier.total_fournitures == Decimal('130.00')
    assert chantier.total_fournitures_supplementaires == Decimal('30.00')
    assert (chantier.total_fournitures_supplementaires
            < chantier.total_fournitures)


def test_un_chantier_sans_supplementaire_totalise_zero(client,
                                                       django_user_model):
    """`Sum` rend None sur un ensemble vide. Sans le repli, l'ecran
    afficherait « None € » ou leverait une erreur a l'addition."""
    _, chantier = _decor(client, django_user_model, 'martin-zero')
    _achat(chantier, 'Sac de ciment', '100.00')

    assert chantier.total_fournitures_supplementaires == Decimal('0')


def test_le_total_s_affiche_sur_la_page_du_chantier(client,
                                                    django_user_model):
    _, chantier = _decor(client, django_user_model, 'martin-affiche')
    _achat(chantier, 'Sac de ciment', '100.00')
    _achat(chantier, 'Gaine en plus', '30.00', is_extra=True)

    html = client.get(
        reverse('btp:project_detail', args=[chantier.pk]),
        {'tab': 'supplies'}).content.decode()

    assert 'dont supplémentaires' in html
    assert '30.00' in html or '30,00' in html


def test_la_ligne_du_total_disparait_quand_il_n_y_a_rien_a_dire(
        client, django_user_model):
    """Une ligne « dont supplémentaires : 0,00 € » sur chaque chantier
    ajouterait du bruit a un tableau qu'on lit en diagonale."""
    _, chantier = _decor(client, django_user_model, 'martin-sans')
    _achat(chantier, 'Sac de ciment', '100.00')

    html = client.get(
        reverse('btp:project_detail', args=[chantier.pk]),
        {'tab': 'supplies'}).content.decode()

    assert 'Total fournitures HT' in html, (
        'garde-fou : si le bloc des totaux est absent, l absence de la '
        'ligne ne prouve rien')
    assert 'dont supplémentaires' not in html


# ─── 4. Le cloisonnement, comme partout dans ce module ───────────────────────

def test_le_total_ne_franchit_pas_le_chantier(client, django_user_model):
    """`total_fournitures_supplementaires` part de `self.supplies` : il est
    borne au chantier par construction. On le verifie plutot que de le
    supposer."""
    _, chantier = _decor(client, django_user_model, 'martin-cloison')
    _, autre = _decor(client, django_user_model, 'martin-cloison-2')
    _achat(chantier, 'Gaine en plus', '30.00', is_extra=True)
    _achat(autre, 'Gaine du voisin', '999.00', is_extra=True)

    assert chantier.total_fournitures_supplementaires == Decimal('30.00')
