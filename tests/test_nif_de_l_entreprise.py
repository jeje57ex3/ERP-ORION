# -*- coding: utf-8 -*-
"""Le NIF de l'entreprise, saisissable depuis ses parametres.

UN SEUL NUMERO, PAS DEUX

Le NIF existait deja : `fiscal_pt.ParametresFiscauxPT.nif`. C'est LUI que
lisent le code QR des factures et l'en-tete du SAF-T. Cette case ne fait
que le rendre saisissable depuis les parametres de l'entreprise, la ou on
le cherche.

En ajouter un second sur `Company` aurait donne deux sources pour le meme
numero legal. Le jour ou l'un des deux seulement serait rempli, les
factures partiraient avec un NIF vide -- et rien ne le signalerait, parce
que la case des parametres, elle, aurait bien l'air remplie. Un test garde
cette invariance.
"""
import pytest
from django.urls import reverse

pytestmark = pytest.mark.django_db

# Ce NIF est valide : son chiffre de controle (9) est juste. Celui qui
# finit par 0 ne l'est pas -- deux chiffres intervertis suffisent, et c'est
# precisement ce que le modulo 11 attrape.
NIF_VALIDE = '123456789'
NIF_FAUX = '123456780'


def _decor(client, django_user_model, slug):
    from apps.core.models import Company
    entreprise = Company.objects.create(name='Martin SA', slug=slug)
    personne = django_user_model.objects.create_superuser(
        username=f'patron-{slug}', email='', password='motdepasse-jetable')
    personne.profile.companies.add(entreprise)
    personne.profile.current_company = entreprise
    personne.profile.save()
    client.force_login(personne)
    return entreprise


def _champs(entreprise, **extra):
    """Le POST complet du formulaire : il refuserait un champ obligatoire
    manquant, et le test echouerait pour la mauvaise raison."""
    donnees = {
        'name': entreprise.name, 'sector': 'other', 'email': '', 'phone': '',
        'address': '', 'city': '', 'zip_code': '', 'country': 'France',
        'siret': '', 'vat_number': '', 'legal_form': '', 'capital': '0',
        'primary_color': '#2563EB', 'secondary_color': '#0F172A',
        'accent_color': '#38BDF8', 'currency': 'EUR',
        'default_vat_rate': '20', 'invoice_prefix': 'FAC',
        'quote_prefix': 'DEV', 'bank_name': '', 'iban': '', 'bic': '',
        'website_url': '', 'is_active': 'on',
    }
    donnees.update(extra)
    return donnees


# ─── 1. L'invariance : un seul endroit ou le NIF est range ───────────────────

def test_le_modele_entreprise_ne_porte_pas_de_second_nif():
    """LA GARDE CENTRALE DE CE FICHIER.

    Si un `Company.nif` apparait un jour, les deux numeros divergeront, et
    les factures pourront partir avec un NIF vide pendant que l'ecran des
    parametres en affiche un.
    """
    from apps.core.models import Company

    champs = {champ.name for champ in Company._meta.get_fields()}
    assert 'nif' not in champs, (
        'un second NIF est apparu sur Company : le QR et le SAF-T lisent '
        'ParametresFiscauxPT.nif, les deux vont diverger')


def test_le_nif_saisi_atterrit_dans_les_reglages_fiscaux(client,
                                                         django_user_model):
    from apps.fiscal_pt.models import ParametresFiscauxPT
    entreprise = _decor(client, django_user_model, 'martin-nif-ecrit')

    reponse = client.post(reverse('core:company_edit', args=[entreprise.pk]),
                          _champs(entreprise, nif=NIF_VALIDE))

    assert reponse.status_code == 302, reponse.context['form'].errors
    assert ParametresFiscauxPT.objects.get(
        company=entreprise).nif == NIF_VALIDE


# ─── 2. La saisie ────────────────────────────────────────────────────────────

def test_la_case_est_sur_l_ecran_des_parametres(client, django_user_model):
    """Un champ ajoute au formulaire mais absent de l'ecran ne se saisit
    pas. Le gabarit rend tout le formulaire, mais on le verifie."""
    entreprise = _decor(client, django_user_model, 'martin-nif-ecran')

    html = client.get(
        reverse('core:company_edit', args=[entreprise.pk])).content.decode()

    assert 'name="nif"' in html


def test_le_nif_enregistre_revient_dans_la_case(client, django_user_model):
    """SANS CELA, LE NIF S'EFFACERAIT AU PROCHAIN ENREGISTREMENT.

    La case est facultative : rouvrir l'ecran sur une case vide, puis
    enregistrer autre chose, viderait le NIF sans la moindre erreur. Le
    code QR des factures partirait alors sans NIF.
    """
    from apps.fiscal_pt.models import ParametresFiscauxPT
    entreprise = _decor(client, django_user_model, 'martin-nif-relit')
    ParametresFiscauxPT.objects.create(company=entreprise, nif=NIF_VALIDE)

    html = client.get(
        reverse('core:company_edit', args=[entreprise.pk])).content.decode()

    debut = html.index('name="nif"')
    balise = html[html.rindex('<input', 0, debut):html.index('>', debut)]
    assert f'value="{NIF_VALIDE}"' in balise, (
        f'la case ne reaffiche pas le NIF enregistre : {balise}')


def test_un_nif_au_chiffre_de_controle_faux_est_refuse(client,
                                                       django_user_model):
    """Deux chiffres intervertis respectent le format et designent
    quelqu'un d'autre. L'erreur ne se decouvrirait qu'au moment ou
    l'administration ne retrouve pas l'entreprise, des mois plus tard."""
    from apps.fiscal_pt.models import ParametresFiscauxPT
    entreprise = _decor(client, django_user_model, 'martin-nif-faux')

    reponse = client.post(reverse('core:company_edit', args=[entreprise.pk]),
                          _champs(entreprise, nif=NIF_FAUX))

    assert reponse.status_code == 200
    assert 'nif' in reponse.context['form'].errors
    assert not ParametresFiscauxPT.objects.filter(
        company=entreprise).exists()


def test_le_nif_de_ces_tests_est_bien_valide():
    """Garde-fou des deux tests precedents.

    Surprise deja rencontree dans ce depot : « 123456789 » EST un NIF
    portugais valide (son chiffre de controle vaut 9). Si l'un des deux
    jeux changeait sans qu'on verifie, les tests ci-dessus prouveraient
    l'inverse de ce qu'ils annoncent.
    """
    from django.core.exceptions import ValidationError
    from apps.fiscal_pt.models import valider_nif

    assert valider_nif(NIF_VALIDE) == NIF_VALIDE
    with pytest.raises(ValidationError):
        valider_nif(NIF_FAUX)


@pytest.mark.parametrize('saisie', ['12345678', '1234567890', 'PT123456789',
                                    '12 34 56 789abc'])
def test_un_nif_mal_forme_est_refuse(client, django_user_model, saisie):
    """Ni huit chiffres, ni dix, ni un prefixe de pays : le schema de l'AT
    exige neuf chiffres nus."""
    entreprise = _decor(client, django_user_model,
                        f'martin-nif-{abs(hash(saisie)) % 99999}')

    reponse = client.post(reverse('core:company_edit', args=[entreprise.pk]),
                          _champs(entreprise, nif=saisie))

    assert reponse.status_code == 200
    assert 'nif' in reponse.context['form'].errors


# ─── 3. Le cas des entreprises non portugaises ───────────────────────────────

def test_une_case_vide_ne_cree_aucun_reglage_fiscal(client,
                                                    django_user_model):
    """Toutes les entreprises de cet ERP ne sont pas portugaises.

    Fabriquer une ligne de parametres fiscaux a chaque enregistrement
    doterait de reglages portugais toutes les entreprises francaises de la
    base -- et ferait croire, ecran par ecran, que la conformite PT les
    concerne.
    """
    from apps.fiscal_pt.models import ParametresFiscauxPT
    entreprise = _decor(client, django_user_model, 'martin-nif-vide')

    reponse = client.post(reverse('core:company_edit', args=[entreprise.pk]),
                          _champs(entreprise, nif=''))

    assert reponse.status_code == 302, reponse.context['form'].errors
    assert not ParametresFiscauxPT.objects.filter(
        company=entreprise).exists()


def test_vider_la_case_efface_le_nif_enregistre(client, django_user_model):
    """Le pendant du test precedent : si on retire le NIF, il doit partir.

    Un NIF qu'on croit avoir efface et qui reste en base continuerait a
    partir dans le code QR.
    """
    from apps.fiscal_pt.models import ParametresFiscauxPT
    entreprise = _decor(client, django_user_model, 'martin-nif-efface')
    ParametresFiscauxPT.objects.create(company=entreprise, nif=NIF_VALIDE)

    reponse = client.post(reverse('core:company_edit', args=[entreprise.pk]),
                          _champs(entreprise, nif=''))

    assert reponse.status_code == 302, reponse.context['form'].errors
    assert ParametresFiscauxPT.objects.get(company=entreprise).nif == ''


def test_enregistrer_le_nif_ne_touche_a_rien_d_autre(client,
                                                     django_user_model):
    """Les autres reglages fiscaux ne sont pas du ressort de cet ecran.

    `est_actif`, le numero de certificat AT, la region : y toucher depuis
    les parametres generaux activerait la conformite portugaise sans que
    personne ne l'ait demande.
    """
    from apps.fiscal_pt.models import ParametresFiscauxPT
    entreprise = _decor(client, django_user_model, 'martin-nif-intact')
    reglages = ParametresFiscauxPT.objects.create(
        company=entreprise, nif=NIF_VALIDE, est_actif=True,
        numero_de_certificat='1234')

    client.post(reverse('core:company_edit', args=[entreprise.pk]),
                _champs(entreprise, nif='999999990'))

    reglages.refresh_from_db()
    assert reglages.nif == '999999990'
    assert reglages.est_actif is True
    assert reglages.numero_de_certificat == '1234'


def test_le_nif_de_remplacement_est_bien_valide():
    """Garde-fou du test precedent : si « 999999990 » etait invalide, le
    formulaire l'aurait refuse et le test passerait en ne changeant rien."""
    from apps.fiscal_pt.models import valider_nif

    assert valider_nif('999999990') == '999999990'


# ─── 4. La creation d'une entreprise ─────────────────────────────────────────

def test_le_nif_se_saisit_des_la_creation(client, django_user_model):
    """L'ecran sert aussi a creer. Sans le rattachement apres save(), le
    NIF saisi a la creation serait perdu en silence."""
    from apps.core.models import Company
    from apps.fiscal_pt.models import ParametresFiscauxPT
    _decor(client, django_user_model, 'martin-nif-creation')

    reponse = client.post(reverse('core:company_create'), _champs(
        Company(name='Nouvelle SA'), nif=NIF_VALIDE, slug='nouvelle-sa'))

    assert reponse.status_code == 302, reponse.context['form'].errors
    neuve = Company.objects.get(name='Nouvelle SA')
    assert ParametresFiscauxPT.objects.get(company=neuve).nif == NIF_VALIDE
