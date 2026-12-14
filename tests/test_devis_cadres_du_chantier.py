# -*- coding: utf-8 -*-
"""Trois cadres de plus sur le modèle de devis : chantier, lieu, délais.

CE QU'UN CADRE EXIGE POUR NE PAS RESTER VIDE

Un cadre de modèle de devis est un emplacement sur le PDF, plus une clé
disant quelle valeur y écrire. Ajouter la clé ne suffit donc pas : il faut
aussi, d'un bout à l'autre,

  1. un endroit où saisir la valeur (le formulaire du devis),
  2. un champ où elle est rangée (le modèle `Quote`),
  3. une entrée dans le dictionnaire des valeurs (`quote_pdf`).

Sans la troisième, le cadre se place à l'écran et n'imprime rien — du code
juste que rien n'alimente, le piège déjà rencontré dans ce dépôt. Chacun
des trois maillons a donc son test, et le dernier vérifie le PDF LUI-MÊME,
pas le dictionnaire.

POURQUOI CES CHAMPS SONT SUR LE DEVIS ET NON SUR LE CHANTIER

Un devis est émis avant qu'un chantier existe. Les lire depuis
`btp.BTPProject` laisserait ces trois cadres vides sur tout devis de
prospection, c'est-à-dire sur la plupart.
"""
import io
from decimal import Decimal

import pytest
from django.core.files.base import ContentFile
from django.urls import reverse

from tests.test_modeles_de_devis import (  # noqa: F401  (fixtures réutilisées)
    autre_entreprise, client_erp, devis, entreprise, modele)
from tests.test_modeles_de_devis import _champ, _texte_du_pdf

pytestmark = pytest.mark.django_db


# ─── 1. La clé existe et est proposée ────────────────────────────────────────

@pytest.mark.parametrize('cle,libelle', [
    ('type_de_chantier', 'Type de chantier'),
    ('lieu_du_chantier', 'Lieu du chantier'),
    ('delais', 'Délais'),
])
def test_les_trois_cadres_sont_placables(cle, libelle):
    from apps.sales.models import QuoteTemplateField

    assert (cle, libelle) in QuoteTemplateField.CLES


@pytest.mark.parametrize('cle', [
    'type_de_chantier', 'lieu_du_chantier', 'delais'])
def test_chaque_cadre_a_une_valeur_a_ecrire(devis, cle):
    """LA GARDE CENTRALE DE CE FICHIER.

    Une clé sans entrée dans `valeurs_du_devis` donne un cadre qu'on place,
    qu'on déplace, qu'on enregistre — et qui n'imprime jamais rien. Rien ne
    le signalerait : le PDF sort valide, simplement incomplet.
    """
    from apps.sales.quote_pdf import valeurs_du_devis

    assert cle in valeurs_du_devis(devis)


def test_aucune_cle_placable_n_est_sans_valeur(devis):
    """La même garde, pour TOUTES les clés — celles d'aujourd'hui comme
    celles de demain. Le test précédent ne couvre que les trois ajoutées."""
    from apps.sales.models import QuoteTemplateField
    from apps.sales.quote_pdf import valeurs_du_devis

    valeurs = valeurs_du_devis(devis)
    manquantes = [cle for cle, _ in QuoteTemplateField.CLES
                  if cle not in valeurs]

    assert manquantes == [], (
        'ces cadres se placent mais n’écrivent rien : %s' % manquantes)


# ─── 2. La valeur se saisit ──────────────────────────────────────────────────

def test_le_formulaire_du_devis_porte_les_trois_champs():
    from apps.sales.forms import QuoteForm

    champs = QuoteForm().fields
    for nom in ('type_de_chantier', 'lieu_du_chantier', 'delais'):
        assert nom in champs, '%s ne se saisit nulle part' % nom


def test_les_trois_champs_sont_sur_l_ecran_de_saisie(client,
                                                     django_user_model,
                                                     entreprise, client_erp):
    """Un champ dans le formulaire mais absent du gabarit ne se saisit pas :
    ce gabarit nomme ses champs un par un, il ne les boucle pas."""
    personne = django_user_model.objects.create_superuser(
        username='commercial', email='', password='motdepasse-jetable')
    personne.profile.companies.add(entreprise)
    personne.profile.current_company = entreprise
    personne.profile.save()
    client.force_login(personne)

    html = client.get(reverse('sales:quote_create')).content.decode()

    assert 'name="type_de_chantier"' in html
    assert 'name="lieu_du_chantier"' in html
    assert 'name="delais"' in html


def test_les_trois_champs_sont_facultatifs():
    """Tous les devis ne concernent pas un chantier. Les rendre obligatoires
    bloquerait la saisie d'un devis de fourniture seule."""
    from apps.sales.forms import QuoteForm

    champs = QuoteForm().fields
    for nom in ('type_de_chantier', 'lieu_du_chantier', 'delais'):
        assert champs[nom].required is False


def test_le_type_de_chantier_propose_les_memes_metiers_que_le_chantier():
    """Un devis « étanchéité » doit pouvoir devenir un chantier
    « étanchéité ». Les codes sont recopiés, pas importés — mais s'ils
    divergeaient, le rapprochement des deux écrans deviendrait faux."""
    from apps.btp.models import BTPProject
    from apps.sales.models import Quote

    codes_devis = {code for code, _ in Quote.TYPE_CHANTIER_CHOICES}
    codes_chantier = {code for code, _ in BTPProject.METIER_CHOICES}

    assert codes_devis == codes_chantier


# ─── 3. La valeur arrive sur le PDF ──────────────────────────────────────────

def test_les_trois_valeurs_s_impriment_sur_le_modele(modele, devis):
    """LA PREUVE DE BOUT EN BOUT : le texte est relu dans le PDF produit,
    pas dans le dictionnaire qui l'alimente."""
    from apps.sales.quote_pdf import remplir_modele

    devis.type_de_chantier = 'etancheite'
    devis.lieu_du_chantier = '12 rue des Lilas, 57000 Metz'
    devis.delais = '3 semaines a compter de la commande'
    devis.save()

    _champ(modele, 'type_de_chantier', y=740)
    _champ(modele, 'lieu_du_chantier', y=720)
    _champ(modele, 'delais', y=640)

    texte = _texte_du_pdf(remplir_modele(devis, modele).getvalue())

    assert 'Étanchéité' in texte
    assert '12 rue des Lilas, 57000 Metz' in texte
    assert '3 semaines a compter de la commande' in texte


def test_le_type_imprime_son_libelle_et_non_son_code(modele, devis):
    """« etancheite » sur un devis remis au client serait lu comme une
    erreur de saisie. C'est le libellé qui doit sortir."""
    from apps.sales.quote_pdf import remplir_modele

    devis.type_de_chantier = 'etancheite'
    devis.save()
    _champ(modele, 'type_de_chantier', y=740)

    texte = _texte_du_pdf(remplir_modele(devis, modele).getvalue())

    assert 'etancheite' not in texte
    assert 'Étanchéité' in texte


def test_un_type_non_precise_n_imprime_rien(modele, devis):
    """Un cadre sans valeur reste vide — il n'écrit pas « Non précisé » sur
    le devis du client, ce que `get_..._display` rendrait pourtant."""
    from apps.sales.quote_pdf import valeurs_du_devis

    devis.type_de_chantier = ''
    devis.save()

    assert valeurs_du_devis(devis)['type_de_chantier'] == ''


def test_un_devis_d_apercu_sans_enregistrement_ne_fait_pas_tomber_le_pdf(
        entreprise, client_erp, modele):
    """L'aperçu construit un devis en mémoire, sans pk.

    Ce dépôt a déjà cassé l'impression sur ce cas-là. Les trois valeurs
    doivent s'en accommoder, quitte à rester vides.
    """
    from apps.sales.models import Quote
    from apps.sales.quote_pdf import remplir_modele

    apercu = Quote(company=entreprise, customer=client_erp,
                   number='APERCU', subject='Aperçu',
                   total_ht=Decimal('100'), total_tva=Decimal('20'),
                   total_ttc=Decimal('120'),
                   type_de_chantier='domotique',
                   lieu_du_chantier='Sur site', delais='Sous 10 jours')

    _champ(modele, 'type_de_chantier', y=740)
    _champ(modele, 'lieu_du_chantier', y=720)
    _champ(modele, 'delais', y=700)

    texte = _texte_du_pdf(remplir_modele(apercu, modele).getvalue())

    assert 'Domotique' in texte
    assert 'Sur site' in texte
    assert 'Sous 10 jours' in texte


# ─── 4. La valeur se relit sur la fiche ──────────────────────────────────────

def test_la_fiche_du_devis_montre_ce_qui_part_sur_le_pdf(client,
                                                         django_user_model,
                                                         entreprise, devis):
    """Sans cela, verifier ce qui a été imprimé supposerait de rouvrir le
    PDF à chaque fois."""
    devis.type_de_chantier = 'informatique'
    devis.lieu_du_chantier = 'Siège social, 3e étage'
    devis.delais = 'Livraison sous 15 jours ouvrés'
    devis.save()

    personne = django_user_model.objects.create_superuser(
        username='lecteur', email='', password='motdepasse-jetable')
    personne.profile.companies.add(entreprise)
    personne.profile.current_company = entreprise
    personne.profile.save()
    client.force_login(personne)

    html = client.get(
        reverse('sales:quote_detail', args=[devis.pk])).content.decode()

    assert 'Informatique &amp; Réseaux' in html or 'Informatique' in html
    assert 'Siège social, 3e étage' in html
    assert 'Livraison sous 15 jours ouvrés' in html
