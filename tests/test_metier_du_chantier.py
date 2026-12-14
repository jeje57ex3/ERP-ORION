# -*- coding: utf-8 -*-
"""Le metier d'un chantier : electricite, etancheite, domotique, informatique.

Un selecteur, et rien de plus. Ce fichier surveille les trois facons dont
un champ de ce genre rate :

1. IL N'EST PAS SUR L'ECRAN. Ajoute au modele et au formulaire mais oublie
   dans le gabarit, il ne se voit nulle part -- defaut deja rencontre dans
   ce depot : le code est juste, et rien ne l'appelle.
2. IL NE SE RELIT PAS. Rempli puis jamais reaffiche, il ne repond pas a la
   question posee (« savoir le type de chantier »).
3. IL AFFIRME QUELQUE CHOSE SUR LES ANCIENS. Un metier par defaut
   attribuerait un metier a des centaines de chantiers que personne n'a
   jamais classes.
"""
from datetime import date

import pytest
from django.urls import reverse

pytestmark = pytest.mark.django_db


def _decor(client, django_user_model, slug):
    from apps.core.models import Company
    from apps.crm.models import Customer

    societe = Company.objects.create(name='Martin SA', slug=slug)
    acheteur = Customer.objects.create(company=societe, name='Mme Martin')
    personne = django_user_model.objects.create_user(
        username=f'chef-{slug}', password='motdepasse-jetable')
    personne.profile.companies.add(societe)
    personne.profile.current_company = societe
    personne.profile.save()
    client.force_login(personne)
    return societe, acheteur


def _chantier(societe, acheteur, **extra):
    from apps.btp.models import BTPProject
    return BTPProject.objects.create(
        company=societe, name='Renovation Metz', customer=acheteur,
        start_date=date(2026, 3, 2), **extra)


# ─── 1. Les quatre metiers demandes ──────────────────────────────────────────

def test_les_quatre_metiers_sont_proposes():
    from apps.btp.models import BTPProject

    codes = [code for code, _ in BTPProject.METIER_CHOICES]

    assert 'electricite' in codes
    assert 'etancheite' in codes
    assert 'domotique' in codes
    assert 'informatique' in codes


def test_un_chantier_sans_metier_reste_sans_metier():
    """Aucun metier par defaut.

    Les chantiers deja ouverts n'ont pas de metier. Leur en attribuer un
    d'office affirmerait quelque chose que personne n'a saisi -- et la
    migration en classerait des centaines d'un coup, sans rien dire.
    """
    from apps.btp.models import BTPProject

    assert BTPProject._meta.get_field('metier').default == ''
    assert BTPProject._meta.get_field('metier').blank is True
    assert ('', 'Non précisé') in BTPProject.METIER_CHOICES


# ─── 2. La saisie ────────────────────────────────────────────────────────────

@pytest.mark.parametrize('code', ['electricite', 'etancheite', 'domotique',
                                  'informatique'])
def test_on_enregistre_chacun_des_metiers(client, django_user_model, code):
    from apps.btp.models import BTPProject
    societe, acheteur = _decor(client, django_user_model, f'martin-{code}')

    reponse = client.post(reverse('btp:project_create'), {
        'name': 'Renovation Metz', 'customer': acheteur.pk,
        'status': 'study', 'metier': code, 'retention_rate': '5',
        'estimated_budget': '0'})

    assert reponse.status_code == 302, reponse.context['form'].errors
    assert BTPProject.objects.get(company=societe).metier == code


def test_on_peut_laisser_le_metier_vide(client, django_user_model):
    """Le champ est facultatif : un chantier dont on ne sait pas encore le
    metier doit pouvoir s'ouvrir quand meme."""
    from apps.btp.models import BTPProject
    societe, acheteur = _decor(client, django_user_model, 'martin-vide')

    reponse = client.post(reverse('btp:project_create'), {
        'name': 'Renovation Metz', 'customer': acheteur.pk,
        'status': 'study', 'metier': '', 'retention_rate': '5',
        'estimated_budget': '0'})

    assert reponse.status_code == 302, reponse.context['form'].errors
    assert BTPProject.objects.get(company=societe).metier == ''


def test_un_metier_invente_est_refuse(client, django_user_model):
    """Un code hors liste recopie dans la requete ne doit pas entrer.

    Sans cette validation, « plomberie » s'enregistrerait et s'afficherait
    comme une chaine vide -- un chantier classe nulle part, sans que rien
    ne le signale.
    """
    from apps.btp.models import BTPProject
    societe, acheteur = _decor(client, django_user_model, 'martin-invente')

    reponse = client.post(reverse('btp:project_create'), {
        'name': 'Renovation Metz', 'customer': acheteur.pk,
        'status': 'study', 'metier': 'plomberie', 'retention_rate': '5',
        'estimated_budget': '0'})

    assert reponse.status_code == 200
    assert 'metier' in reponse.context['form'].errors
    assert not BTPProject.objects.filter(company=societe).exists()


def test_on_change_le_metier_d_un_chantier_existant(client,
                                                    django_user_model):
    societe, acheteur = _decor(client, django_user_model, 'martin-change')
    chantier = _chantier(societe, acheteur, metier='electricite')

    reponse = client.post(
        reverse('btp:project_edit', args=[chantier.pk]), {
            'name': chantier.name, 'customer': acheteur.pk,
            'status': 'study', 'metier': 'domotique', 'retention_rate': '5',
            'estimated_budget': '0'})

    assert reponse.status_code == 302, reponse.context['form'].errors
    chantier.refresh_from_db()
    assert chantier.metier == 'domotique'


# ─── 3. L'ecran ──────────────────────────────────────────────────────────────

def test_le_selecteur_est_sur_le_formulaire(client, django_user_model):
    """Un champ absent du gabarit ne se voit pas, et ne se saisit pas."""
    _decor(client, django_user_model, 'martin-ecran')

    html = client.get(reverse('btp:project_create')).content.decode()

    debut = html.index('name="metier"')
    selecteur = html[html.rindex('<select', 0, debut):
                     html.index('</select>', debut)]
    assert 'Étanchéité' in selecteur
    assert 'Domotique' in selecteur
    assert 'Informatique' in selecteur


def test_le_metier_se_relit_sur_la_fiche_du_chantier(client,
                                                     django_user_model):
    """UN SELECTEUR QU'ON NE RELIT JAMAIS NE REPOND PAS A LA QUESTION.

    « Savoir le type de chantier » suppose de le LIRE, pas seulement de le
    saisir.
    """
    societe, acheteur = _decor(client, django_user_model, 'martin-relit')
    chantier = _chantier(societe, acheteur, metier='etancheite')

    html = client.get(
        reverse('btp:project_detail', args=[chantier.pk])).content.decode()

    assert 'Étanchéité' in html


def test_la_fiche_n_invente_rien_quand_le_metier_est_vide(client,
                                                          django_user_model):
    """Garde-fou du test precedent : sans lui, une fiche qui afficherait un
    metier en dur passerait aussi."""
    societe, acheteur = _decor(client, django_user_model, 'martin-rien')
    chantier = _chantier(societe, acheteur)

    html = client.get(
        reverse('btp:project_detail', args=[chantier.pk])).content.decode()

    assert chantier.name in html, (
        'garde-fou : si la fiche ne s affiche pas, l absence du metier ne '
        'prouve rien')
    assert 'Étanchéité' not in html
    assert 'Domotique' not in html


def test_le_metier_choisi_revient_selectionne_en_modification(
        client, django_user_model):
    """Rouvrir un chantier doit reafficher son metier.

    Sans cela, enregistrer a nouveau le remettrait a vide EN SILENCE : le
    champ est facultatif, donc aucune erreur ne serait levee.
    """
    societe, acheteur = _decor(client, django_user_model, 'martin-reouvre')
    chantier = _chantier(societe, acheteur, metier='informatique')

    html = client.get(
        reverse('btp:project_edit', args=[chantier.pk])).content.decode()

    debut = html.index('name="metier"')
    selecteur = html[html.rindex('<select', 0, debut):
                     html.index('</select>', debut)]
    ligne = [l for l in selecteur.splitlines() if 'informatique' in l]
    assert ligne and 'selected' in ligne[0], (
        f'le metier enregistre ne revient pas selectionne : {ligne}')
