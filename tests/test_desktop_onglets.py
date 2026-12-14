# -*- coding: utf-8 -*-
"""Orion ERP Desktop : plusieurs onglets dans la même fenêtre.

L'APPLICATION DE BUREAU N'EST PAS DJANGO

`desktop/orion_desktop_app/` est une application PySide6 autonome, avec ses
propres imports à plat (`from config import ...`). Elle ne peut pas être
importée dans le processus de pytest : QtWebEngine démarre un moteur de
rendu avec ses processus auxiliaires et son contexte OpenGL partagé, et il
n'y a qu'une `QApplication` par processus. L'y mêler exposerait les
centaines de tests Django qui suivent à une anomalie Qt.

Ces tests pilotent donc `tests/qt/sonde_onglets.py`, qui FAIT TOURNER
l'application hors écran dans son propre processus et rend ses mesures en
JSON. Ce sont de vraies vues web, de vrais onglets, une vraie barre.

CE QUE LES ONGLETS CORRIGENT AU PASSAGE

`QWebEnginePage.createWindow` n'était pas redéfinie : tout lien
« target=_blank » ne faisait STRICTEMENT RIEN dans l'application de bureau
— pas d'erreur, pas de page, le clic restait sans effet.
"""
import json
import os
import shutil
import subprocess
import sys

import pytest

from django.conf import settings

SONDE = os.path.join('tests', 'qt', 'sonde_onglets.py')
DELAI = 300


@pytest.fixture(scope='module')
def mesures():
    """Fait tourner l'application une seule fois, et partage ses mesures.

    Portée module : chaque démarrage lance QtWebEngine et ouvre une
    vingtaine de vues. Une par test prendrait des minutes pour mesurer
    exactement la même chose.
    """
    try:
        import PySide6  # noqa: F401
    except ImportError:
        pytest.skip('PySide6 absent : l’application de bureau ne peut pas '
                    'être lancée ici')

    chemin = os.path.join(str(settings.BASE_DIR), SONDE)
    if not os.path.exists(chemin):
        pytest.skip('sonde absente : %s' % SONDE)

    sortie = subprocess.run(
        [sys.executable, SONDE], cwd=str(settings.BASE_DIR),
        capture_output=True, timeout=DELAI)

    assert sortie.returncode == 0, (
        sortie.stdout.decode('utf-8', 'replace')
        + sortie.stderr.decode('utf-8', 'replace'))
    return json.loads(sortie.stdout.decode('utf-8'))


# ─── 1. Ouvrir, fermer, circuler ─────────────────────────────────────────────

def test_l_application_s_ouvre_sur_un_onglet(mesures):
    """Et sur l'accueil : une fenêtre à onglets qui démarre vide obligerait
    à cliquer avant de pouvoir travailler."""
    assert mesures['onglets_au_demarrage'] == 1
    assert mesures['url_du_premier'].startswith('https://login.elysiums.fr')


def test_on_peut_ouvrir_plusieurs_onglets(mesures):
    """LA DEMANDE ELLE-MÊME : consulter une fiche chantier sans quitter le
    devis en cours de saisie."""
    assert mesures['apres_deux_ouvertures'] == 3


def test_un_onglet_ouvert_passe_au_premier_plan(mesures):
    """Celui qu'on vient d'ouvrir est celui qu'on veut voir."""
    assert mesures['courant_apres_ouverture'] == 2


def test_une_ouverture_en_arriere_plan_ne_vole_pas_l_ecran(mesures):
    """C'est le Ctrl+clic. Un devis en cours de saisie ne doit pas être
    quitté par un clic sur un lien."""
    assert mesures['total_apres_arriere_plan'] == 4
    assert mesures['courant_apres_arriere_plan'] == 2


def test_un_onglet_se_ferme(mesures):
    assert mesures['apres_une_fermeture'] == 3


def test_les_onglets_bouclent(mesures):
    """Le suivant du dernier est le premier, et le précédent du premier est
    le dernier — comme dans un navigateur. S'arrêter au bout obligerait à
    reprendre la souris."""
    assert mesures['suivant_du_dernier'] == 0
    assert mesures['precedent_du_premier'] == 3


# ─── 2. Le dernier onglet ────────────────────────────────────────────────────

def test_le_dernier_onglet_ne_se_ferme_pas(mesures):
    """UN QTabWidget VIDE EST UNE FENÊTRE BLANCHE.

    Ni une application fermée, ni une application utilisable : une barre
    d'outils au-dessus de rien. Et dans un ERP où l'on saisit, un Ctrl+W de
    trop ne doit pas vider l'écran.
    """
    assert mesures['dernier_onglet_resiste'] == 1


def test_la_croix_du_dernier_onglet_est_masquee(mesures):
    """Une croix qui ne ferme rien se lit comme une panne."""
    assert mesures['croix_du_dernier_visible'] is False


def test_la_croix_revient_des_le_deuxieme_onglet(mesures):
    """Le pendant du test précédent : sans lui, un masquage définitif
    passerait inaperçu et plus aucun onglet ne se fermerait à la souris."""
    assert mesures['croix_revient_a_deux'] is True


# ─── 3. Les liens « target=_blank » ──────────────────────────────────────────

def test_un_lien_nouvelle_fenetre_ouvre_un_onglet(mesures):
    """LE DÉFAUT CORRIGÉ AU PASSAGE.

    Sans `createWindow`, Qt rend `None` et le clic n'a aucun effet : pas de
    page, pas de message, rien. C'était le cas dans l'application de bureau.
    """
    assert mesures['createWindow_rend_une_page'] is True
    assert mesures['createWindow_ouvre_un_onglet'] == 1


def test_un_ctrl_clic_ouvre_derriere(mesures):
    assert mesures['createWindow_arriere_plan_ne_vole_pas'] is True


# ─── 4. Les titres ───────────────────────────────────────────────────────────

def test_le_titre_de_l_onglet_est_borne(mesures):
    """« Chantier CH-2026-014 — Renovation complete de la toiture et de la
    zinguerie — Orion ERP » remplirait la barre à lui seul et écraserait
    tous les autres onglets."""
    assert len(mesures['titre_onglet']) <= 28
    assert mesures['titre_onglet'].endswith('…')


def test_l_infobulle_garde_le_titre_entier(mesures):
    """Le titre borné ne doit pas être le seul : sans l'infobulle, on ne
    saurait plus lequel des quatre chantiers ouverts est lequel."""
    assert 'zinguerie' in mesures['infobulle_onglet']
    assert len(mesures['infobulle_onglet']) > 28


# ─── 5. Le plafond d'onglets ─────────────────────────────────────────────────

def test_le_plafond_est_tenu(mesures):
    """Chaque onglet est un moteur de rendu complet en mémoire. Vingt vues
    QtWebEngine occupent déjà plusieurs gigaoctets : au-delà, l'application
    devient plus lente que le navigateur qu'elle remplace."""
    assert mesures['au_plafond'] == 20
    assert mesures['au_dela_du_plafond_rend_rien'] is True
    assert mesures['apres_refus'] == 20


def test_le_refus_ne_passe_pas_par_une_boite_modale():
    """MESURÉ : UN QMessageBox ICI FIGEAIT L'APPLICATION.

    Une boîte modale bloque la boucle d'évènements tant que personne ne
    clique. Or l'ouverture peut venir d'un `createWindow` — un lien
    « target=_blank » — c'est-à-dire sans qu'aucun humain n'attende devant
    l'écran. La sonde restait bloquée indéfiniment avant la correction.
    """
    import io
    chemin = os.path.join(str(settings.BASE_DIR), 'desktop',
                          'orion_desktop_app', 'browser_window.py')
    source = io.open(chemin, encoding='utf-8').read()

    assert 'QMessageBox' not in source.replace('`QMessageBox`', '')


# ─── 6. La session ───────────────────────────────────────────────────────────

def test_les_onglets_ouverts_sont_enregistres_a_la_fermeture(mesures):
    """Sans cela, l'intérêt des onglets s'arrête à la fermeture : on
    retrouverait l'accueil seul et il faudrait rouvrir à la main les écrans
    sur lesquels on travaillait."""
    assert mesures['adresses_ouvertes'] == mesures['session_enregistree']
    assert len(mesures['session_enregistree']) == 2


def test_une_adresse_etrangere_n_est_pas_rouverte_au_demarrage(mesures):
    """LE FICHIER DE RÉGLAGES SE MODIFIE À LA MAIN.

    Il est en clair dans AppData. Y glisser une adresse ferait ouvrir, au
    démarrage et dans l'application signée, une page que personne n'a
    demandée — avec les cookies de session d'Orion dans le même profil.
    Les adresses restaurées sont donc revalidées contre les domaines
    autorisés.
    """
    assert mesures['restauration_filtree'] == [
        'https://login.elysiums.fr/erp/a/']


def test_la_restauration_peut_etre_coupee(mesures):
    """Un poste partagé n'a pas forcément à rouvrir les écrans du
    précédent."""
    assert mesures['sans_restauration'] == 1
    assert mesures['sans_restauration_url'].startswith(
        'https://login.elysiums.fr')


# ─── 7. Le titre borné, éprouvé directement ──────────────────────────────────

@pytest.mark.parametrize('entree,attendu', [
    ('', 'Nouvel onglet'),
    ('   ', 'Nouvel onglet'),
    ('Devis', 'Devis'),
    ('Devis   DEV-2026-0042', 'Devis DEV-2026-0042'),
])
def test_le_titre_court_sans_qt(entree, attendu):
    """`titre_court` ne dépend ni de Qt ni d'une fenêtre : on l'éprouve
    directement, sans payer un démarrage de QtWebEngine.

    Un titre vide devient « Nouvel onglet » : un onglet sans libellé est
    une case grise qu'on ne sait pas désigner.
    """
    dossier = os.path.join(str(settings.BASE_DIR), 'desktop',
                           'orion_desktop_app')
    if dossier not in sys.path:
        sys.path.insert(0, dossier)
    from tabs import titre_court

    assert titre_court(entree) == attendu


def test_le_module_de_la_barre_d_onglets_n_a_pas_besoin_du_web():
    """La barre ne sait rien des pages : c'est ce qui la rend éprouvable
    sans moteur de rendu. Si elle importait un jour QtWebEngine, ces
    quatre tests coûteraient un démarrage complet."""
    import io
    chemin = os.path.join(str(settings.BASE_DIR), 'desktop',
                          'orion_desktop_app', 'tabs.py')
    source = io.open(chemin, encoding='utf-8').read()

    assert 'QtWebEngine' not in source


# ─── 8. Les gestes de la barre, à la Opera GX ────────────────────────────────

def test_les_onglets_se_glissent_pour_etre_reordonnes(mesures):
    """Réordonner à la souris est le geste qui distingue une vraie barre
    d'onglets d'une simple liste."""
    assert mesures['barre_glissable'] is True


def test_chaque_onglet_porte_sa_croix(mesures):
    assert mesures['onglets_fermables'] is True


def test_le_clic_du_milieu_ferme_un_onglet(mesures):
    """Le geste de fermeture le plus rapide d'un navigateur.

    Il ne demande AUCUN code : Qt l'implémente dès que `tabsClosable` est
    vrai. Mesuré sur un `QTabWidget` nu — 3 onglets deviennent 2 avec
    `tabsClosable=True`, et restent 3 sans. Une redéfinition écrite ici
    au départ a survécu à sa mutation : la supprimer ne changeait rien.

    Le test reste, parce que la propriété n'est pas acquise pour autant :
    elle dépend de `tabsClosable`, qu'un réglage de l'écran pourrait
    éteindre.
    """
    assert mesures['clic_du_milieu_ferme'] == 1


def test_le_clic_du_milieu_protege_aussi_le_dernier_onglet(mesures):
    """LA RAISON DE NE PAS AVOIR REECRIT CE GESTE.

    Qt passe par `tabCloseRequested`, donc par `fermer_onglet`, donc par la
    protection du dernier onglet. La redéfinition supprimée émettait son
    propre signal : un second chemin de fermeture, à côté de celui que la
    fenêtre contrôle.
    """
    assert mesures['clic_du_milieu_sur_le_dernier'] == 0


def test_le_double_clic_sur_le_vide_ouvre_un_onglet(mesures):
    """Sur la zone libre à droite des onglets."""
    assert mesures['double_clic_sur_le_vide_ouvre'] == 1


def test_le_double_clic_sur_un_onglet_n_ouvre_rien(mesures):
    """Le pendant du test précédent, et il compte : ailleurs ce geste sert à
    RENOMMER un onglet. L'intercepter partout ouvrirait une page à chaque
    fois que quelqu'un essaie de renommer."""
    assert mesures['double_clic_sur_un_onglet_n_ouvre_pas'] is True


# ─── 9. Un nouvel onglet arrive sur Orion ────────────────────────────────────
#
# LE TROU QUE LES AUTRES TESTS LAISSAIENT
#
# Toutes les mesures ci-dessus ouvrent leurs onglets en FOURNISSANT
# l'adresse. Elles ne traversaient donc jamais le branchement des commandes
# de l'interface — lequel était faux : les trois étaient reliées à
# `nouvel_onglet`, appelée sans adresse, et chaque nouvel onglet s'ouvrait
# VIDE au lieu d'Orion. Signalé à l'usage, pas par les tests.
#
# Ceux-ci passent donc par le GESTE (`click()`, `trigger()`), qui traverse
# le branchement.

@pytest.mark.parametrize('mesure,geste', [
    ('bouton_plus_url', 'le bouton +'),
    ('ctrl_t_url', 'Ctrl+T'),
    ('bouton_barre_url', 'le bouton « ＋ Onglet » de la barre'),
    ('double_clic_url', 'le double-clic sur le vide de la barre'),
])
def test_un_nouvel_onglet_affiche_orion(mesures, mesure, geste):
    """Un onglet vide n'est utilisable qu'après avoir tapé une adresse — ce
    que cette application existe justement pour éviter."""
    assert mesures[mesure].startswith('https://login.elysiums.fr'), (
        '%s ouvre un onglet vide' % geste)


def test_un_lien_nouvelle_fenetre_laisse_son_onglet_vide(mesures):
    """LE PENDANT, ET IL COMPTE.

    Sans lui, « un onglet ne doit jamais être vide » se corrigerait en
    chargeant l'accueil partout — y compris dans l'onglet d'un lien
    « target=_blank », où Qt va charger la vraie adresse juste après.
    L'accueil clignoterait avant chaque page ouverte par un lien.
    """
    assert mesures['onglet_de_lien_reste_vide'] is True
