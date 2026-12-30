# -*- coding: utf-8 -*-
"""Un tableau de bord neuf est vide, et chacun compose le sien.

CE QUI CHANGE, ET POURQUOI

`get_or_create_default_dashboard` posait quatre widgets d'office à la
première ouverture — raccourcis favoris, mes demandes, mes notifications,
mes validations. Personne ne les avait choisis, et il fallait les
supprimer un par un pour arriver à l'écran qu'on voulait. Pire,
« Réinitialiser » les reposait : le bouton censé remettre à zéro rendait
un écran garni, ce qui est le contraire de ce que son libellé annonce.

CE QUE CES TESTS SURVEILLENT

1. QU'UN COMPTE NEUF N'AIT RIEN. C'est la demande, et c'est la seule
   chose qu'une régression silencieuse pourrait défaire : il suffirait de
   remettre un code dans `DEFAULT_WIDGETS_BY_CODE` pour que les quatre
   reviennent sans qu'aucune autre alerte ne se déclenche.

2. QUE VIDER NE DÉBORDE PAS SUR LES AUTRES. Le tableau de bord est
   personnel ; une suppression qui franchirait la frontière du compte ou
   de l'entreprise serait irréparable.

3. QUE LE CHOIX SOIT RÉELLEMENT PERSONNEL. Deux utilisateurs de la même
   entreprise ne doivent pas se voir l'un l'autre.
"""
import pytest
from django.urls import reverse

pytestmark = pytest.mark.django_db


# ─── Le décor ────────────────────────────────────────────────────────────────

@pytest.fixture
def entreprise(db):
    from apps.core.models import Company
    return Company.objects.create(name='BTP Lefevre', slug='btp-lefevre')


@pytest.fixture
def autre_entreprise(db):
    from apps.core.models import Company
    return Company.objects.create(name='Second Oeuvre', slug='second-oeuvre')


def _employe(django_user_model, entreprise, nom):
    """Un compte interne. `is_staff` est indispensable : `DashboardView`
    renvoie tout non-staff vers le portail client, et le test mesurerait
    alors une redirection au lieu d'un tableau de bord.

    Les réglages passent par `user.profile` et JAMAIS par une autre
    instance : un `User.save()` ultérieur réécrit le profil depuis un
    signal, ce qui annulerait l'entreprise courante posée ici.
    """
    personne = django_user_model.objects.create_user(
        username=nom, password='motdepasse-jetable', is_staff=True)
    personne.profile.companies.add(entreprise)
    personne.profile.current_company = entreprise
    personne.profile.save()
    return personne


@pytest.fixture
def employe(django_user_model, entreprise):
    return _employe(django_user_model, entreprise, 'chef-de-chantier')


@pytest.fixture
def collegue(django_user_model, entreprise):
    return _employe(django_user_model, entreprise, 'conductrice-de-travaux')


@pytest.fixture
def widget(db):
    """Un widget du catalogue dont le GABARIT EXISTE vraiment.

    `_widgets_dont_le_gabarit_existe` écarte toute ligne dont le
    `template_name` est introuvable : un faux nom ferait disparaître le
    widget de la page et le test conclurait à tort que rien n'a été
    ajouté.
    """
    from apps.dashboard.models import DashboardWidget
    return DashboardWidget.objects.create(
        name='Mes notifications', code='my_notifications',
        template_name='dashboard/partials/widget_notifications.html',
        widget_type='list', is_active=True, requires_permission=False)


@pytest.fixture
def connecte(client, employe):
    client.force_login(employe)
    return client


# ═══ 1. UN COMPTE NEUF N'A RIEN ═════════════════════════════════════════════

def test_un_profil_neuf_ne_pose_aucun_widget(employe, entreprise, widget):
    """LA DEMANDE, mesurée au plus près : à la création du profil, zéro
    ligne `UserDashboardWidget`. Le widget du décor est bien présent au
    catalogue, donc le vide ne vient pas d'un catalogue vide."""
    from apps.dashboard.models import DashboardWidget
    from apps.dashboard.services import get_or_create_default_dashboard

    assert DashboardWidget.objects.filter(is_active=True).exists()

    profil = get_or_create_default_dashboard(employe, entreprise)

    assert profil is not None
    assert profil.user_widgets.count() == 0


def test_aucun_code_n_est_pose_d_office(widget):
    """LA RÉGRESSION LA PLUS FACILE À COMMETTRE. Remettre un seul code
    dans cette liste suffirait à faire revenir les widgets imposés, sans
    qu'aucun autre test ne s'en aperçoive."""
    from apps.dashboard.services import DEFAULT_WIDGETS_BY_CODE

    assert list(DEFAULT_WIDGETS_BY_CODE) == [], (
        'un tableau de bord neuf doit être vide : cette liste ne doit '
        'nommer aucun widget')


def test_l_ecran_vide_explique_quoi_faire(connecte, entreprise):
    """Un écran vide sans issue serait pire qu'un écran garni. On vérifie
    le HTML RENDU, pas l'intention."""
    reponse = connecte.get(reverse('dashboard:home'))

    assert reponse.status_code == 200
    html = reponse.content.decode('utf-8')
    assert 'Votre tableau de bord vous attend.' in html
    assert reverse('dashboard:widget_catalog') in html
    assert reverse('dashboard:shortcut_create') in html


def test_le_bouton_vider_ne_s_affiche_pas_sur_un_tableau_vide(
        connecte, entreprise):
    """Proposer de vider ce qui est déjà vide fait douter de l'état réel
    de la page."""
    reponse = connecte.get(reverse('dashboard:home'))
    html = reponse.content.decode('utf-8')

    assert '>Vider' not in html


# ═══ 2. CHACUN COMPOSE LE SIEN ══════════════════════════════════════════════

def test_un_widget_ajoute_s_affiche(connecte, employe, entreprise, widget):
    from apps.dashboard.services import get_or_create_default_dashboard
    from apps.dashboard.models import UserDashboardWidget

    profil = get_or_create_default_dashboard(employe, entreprise)
    UserDashboardWidget.objects.create(
        dashboard_profile=profil, widget=widget, is_visible=True)

    reponse = connecte.get(reverse('dashboard:home'))
    html = reponse.content.decode('utf-8')

    assert reponse.status_code == 200
    assert 'Votre tableau de bord vous attend.' not in html
    assert '>Vider' in html, (
        'le bouton de vidage doit apparaître dès qu\'il y a quelque chose '
        'à vider')


def test_le_choix_d_un_utilisateur_ne_deborde_pas_sur_un_autre(
        client, employe, collegue, entreprise, widget):
    """MÊME ENTREPRISE, MÊME WIDGET AU CATALOGUE, DEUX ÉCRANS DISTINCTS.
    C'est tout le sens de « chacun met les widgets qu'il veut »."""
    from apps.dashboard.models import UserDashboardWidget
    from apps.dashboard.services import get_or_create_default_dashboard

    profil = get_or_create_default_dashboard(employe, entreprise)
    UserDashboardWidget.objects.create(
        dashboard_profile=profil, widget=widget, is_visible=True)

    client.force_login(collegue)
    html = client.get(reverse('dashboard:home')).content.decode('utf-8')

    assert 'Votre tableau de bord vous attend.' in html, (
        'le collègue voit les widgets choisis par quelqu’un d’autre')


# ═══ 3. VIDER NE DÉBORDE PAS ════════════════════════════════════════════════

def test_vider_supprime_sans_rien_reposer(employe, entreprise, widget):
    """`reset_user_dashboard` reposait les quatre widgets par défaut : le
    bouton « réinitialiser » rendait un écran garni que l'utilisateur
    n'avait pas plus choisi que le premier."""
    from apps.dashboard.models import UserDashboardWidget
    from apps.dashboard.services import (
        get_or_create_default_dashboard, reset_user_dashboard,
    )

    profil = get_or_create_default_dashboard(employe, entreprise)
    UserDashboardWidget.objects.create(
        dashboard_profile=profil, widget=widget, is_visible=True)
    assert profil.user_widgets.count() == 1

    reset_user_dashboard(employe, entreprise)

    profil.refresh_from_db()
    assert profil.user_widgets.count() == 0


def test_vider_ne_touche_pas_au_tableau_du_collegue(
        employe, collegue, entreprise, widget):
    """UNE SUPPRESSION QUI FRANCHIRAIT LA FRONTIÈRE DU COMPTE SERAIT
    IRRÉPARABLE : il n'y a aucune corbeille pour ces lignes."""
    from apps.dashboard.models import UserDashboardWidget
    from apps.dashboard.services import (
        get_or_create_default_dashboard, reset_user_dashboard,
    )

    for personne in (employe, collegue):
        profil = get_or_create_default_dashboard(personne, entreprise)
        UserDashboardWidget.objects.create(
            dashboard_profile=profil, widget=widget, is_visible=True)

    reset_user_dashboard(employe, entreprise)

    profil_collegue = get_or_create_default_dashboard(collegue, entreprise)
    assert profil_collegue.user_widgets.count() == 1


def test_vider_ne_touche_pas_a_l_autre_entreprise(
        employe, entreprise, autre_entreprise, widget):
    """Un même utilisateur a un tableau par entreprise. Vider celui d'un
    chantier ne doit pas vider celui de l'autre société."""
    from apps.dashboard.models import UserDashboardWidget
    from apps.dashboard.services import (
        get_or_create_default_dashboard, reset_user_dashboard,
    )

    employe.profile.companies.add(autre_entreprise)
    for societe in (entreprise, autre_entreprise):
        profil = get_or_create_default_dashboard(employe, societe)
        UserDashboardWidget.objects.create(
            dashboard_profile=profil, widget=widget, is_visible=True)

    reset_user_dashboard(employe, entreprise)

    profil_ailleurs = get_or_create_default_dashboard(employe,
                                                     autre_entreprise)
    assert profil_ailleurs.user_widgets.count() == 1


def test_le_bouton_vider_passe_par_un_post(connecte, employe, entreprise,
                                           widget):
    """Une suppression déclenchable en GET partirait sur un préchargement
    de navigateur ou un robot d'indexation."""
    from apps.dashboard.models import UserDashboardWidget
    from apps.dashboard.services import get_or_create_default_dashboard

    profil = get_or_create_default_dashboard(employe, entreprise)
    UserDashboardWidget.objects.create(
        dashboard_profile=profil, widget=widget, is_visible=True)

    assert connecte.get(reverse('dashboard:reset')).status_code == 405
    assert profil.user_widgets.count() == 1

    connecte.post(reverse('dashboard:reset'))
    assert profil.user_widgets.count() == 0


# ═══ 4. C'EST BIEN L'ÉCRAN QUE L'UTILISATEUR VOIT ═══════════════════════════
#
# LE PIÈGE QUI A FAILLI COÛTER TOUT LE TRAVAIL. Le système de widgets par
# utilisateur était complet — modèles, catalogue, personnalisation,
# glisser-déposer — mais servi sur « /mon-dashboard/ », que rien n'ouvre.
# Le menu et la redirection de la racine mènent tous les deux à
# « core:dashboard », qui affichait des indicateurs figés sans aucun widget.
# Vider le mauvais écran n'aurait rien changé pour personne.

def test_l_accueil_sert_le_tableau_composable(connecte):
    """« core:dashboard » est l'écran d'accueil réel : 47 fichiers y
    renvoient. C'est lui qui doit être composable."""
    reponse = connecte.get(reverse('core:dashboard'))

    assert reponse.status_code == 200
    assert 'dashboard/dashboard.html' in [t.name for t in reponse.templates]


def test_l_accueil_n_affiche_plus_d_indicateurs_imposes(connecte):
    """Les sept agrégations de `_get_company_stats` ne doivent plus rien
    poser sur l'écran : on vérifie l'absence de leurs variables dans le
    contexte, pas seulement celle de leur dessin."""
    reponse = connecte.get(reverse('core:dashboard'))

    for impose in ('monthly_revenue', 'unpaid_invoices', 'pending_quotes',
                   'total_customers', 'total_prospects', 'open_tickets',
                   'low_stock_products', 'recent_activity'):
        assert impose not in reponse.context, (
            f'« {impose} » est encore calculé et posé d’office sur '
            "l'écran le plus visité de l'ERP")


def test_les_deux_adresses_servent_le_meme_ecran(connecte, employe,
                                                 entreprise, widget):
    """Sinon l'utilisateur composerait un tableau sur une adresse et en
    verrait un autre sur celle que le menu ouvre."""
    from apps.dashboard.models import UserDashboardWidget
    from apps.dashboard.services import get_or_create_default_dashboard

    profil = get_or_create_default_dashboard(employe, entreprise)
    UserDashboardWidget.objects.create(
        dashboard_profile=profil, widget=widget, is_visible=True)

    for nom in ('core:dashboard', 'dashboard:home'):
        html = connecte.get(reverse(nom)).content.decode('utf-8')
        assert 'Votre tableau de bord vous attend.' not in html, (
            f'{nom} ne montre pas les widgets choisis')


def test_vider_depuis_l_accueil_y_revient(connecte, employe, entreprise,
                                          widget):
    """Les deux adresses servant le même écran, un retour en dur sur
    « dashboard:home » déplacerait celui qui a cliqué depuis l'accueil."""
    from apps.dashboard.models import UserDashboardWidget
    from apps.dashboard.services import get_or_create_default_dashboard

    profil = get_or_create_default_dashboard(employe, entreprise)
    UserDashboardWidget.objects.create(
        dashboard_profile=profil, widget=widget, is_visible=True)

    accueil = reverse('core:dashboard')
    reponse = connecte.post(reverse('dashboard:reset'), {'next': accueil})

    assert reponse.status_code == 302
    assert reponse['Location'] == accueil
    assert profil.user_widgets.count() == 0
