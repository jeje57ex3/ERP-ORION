# -*- coding: utf-8 -*-
"""Sonde des onglets d'Orion ERP Desktop, executee dans son PROPRE processus.

POURQUOI UN SOUS-PROCESSUS

QtWebEngine demarre un moteur de rendu complet, avec ses processus
auxiliaires et son contexte OpenGL partage, et il n'y a qu'une
`QApplication` par processus. L'instancier dans le processus de pytest
melerait ce moteur a tous les tests Django qui suivent, et une anomalie
Qt ferait tomber la suite entiere au lieu de ce seul fichier.

Rend un JSON lu par tests/test_desktop_onglets.py.
"""
import json
import os
import pathlib
import sys
import tempfile

DOSSIER = pathlib.Path(__file__).resolve().parents[2] / 'desktop' / 'orion_desktop_app'
sys.path.insert(0, str(DOSSIER))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import settings_store  # noqa: E402

# Les reglages reels vivent dans AppData de l'utilisateur : la sonde ne doit
# ni les lire ni les ecraser.
_tmp = pathlib.Path(tempfile.mkdtemp())
settings_store.APP_DIR = _tmp
settings_store.SETTINGS_FILE = _tmp / 'settings.json'

# QtWebEngineWidgets AVANT la QApplication : son import pose l'attribut de
# contexte OpenGL partage, que Qt refuse de poser apres coup.
from PySide6.QtWebEngineWidgets import QWebEngineView  # noqa: E402,F401
from PySide6.QtCore import QUrl  # noqa: E402
from PySide6.QtWebEngineCore import QWebEnginePage  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QTabBar  # noqa: E402

_app = QApplication(sys.argv)

from browser_window import ONGLETS_MAX, OrionDesktopWindow  # noqa: E402

ERP = 'https://login.elysiums.fr'
r = {}

f = OrionDesktopWindow()
r['onglets_au_demarrage'] = f.onglets.count()
r['url_du_premier'] = f.onglets.widget(0).url().toString()

# LE GESTE, et non un appel direct a la methode.
#
# `click()` et `trigger()` traversent le branchement du signal. C'est tout
# ce qui compte ici : les trois commandes etaient branchees sur
# `nouvel_onglet`, donc appelees sans adresse, et ouvraient un onglet VIDE.
# Tous les autres tests de cette sonde passaient quand meme, parce qu'ils
# fournissaient l'adresse eux-memes -- c'est exactement le trou qu'ils
# laissaient.

def _url_courante():
    return f.onglets.widget(f.onglets.currentIndex()).url().toString()

f.bouton_plus.click()
r['bouton_plus_url'] = _url_courante()

f.action_nouvel_onglet.trigger()
r['ctrl_t_url'] = _url_courante()

f.action_barre_onglet.trigger()
r['bouton_barre_url'] = _url_courante()

f.barre_onglets.ouverture_demandee.emit()
r['double_clic_url'] = _url_courante()

# Un lien « target=_blank », lui, doit rester VIDE : c'est Qt qui charge
# ensuite l'adresse dans la page rendue. Lui imposer l'accueil le ferait
# clignoter avant la vraie page.
_vue_lien = f.nouvel_onglet(url=None)
r['onglet_de_lien_reste_vide'] = (_vue_lien.url().toString() == '')

while f.onglets.count() > 1:
    f.fermer_onglet(1)

f.nouvel_onglet(url=ERP + '/erp/')
f.nouvel_onglet(url=ERP + '/erp/chantiers/')
r['apres_deux_ouvertures'] = f.onglets.count()
r['courant_apres_ouverture'] = f.onglets.currentIndex()

f.nouvel_onglet(url=ERP + '/x/', au_premier_plan=False)
r['courant_apres_arriere_plan'] = f.onglets.currentIndex()
r['total_apres_arriere_plan'] = f.onglets.count()

f._aller_a(f.onglets.count() - 1)
f._aller_de(1)
r['suivant_du_dernier'] = f.onglets.currentIndex()
f._aller_de(-1)
r['precedent_du_premier'] = f.onglets.currentIndex()

f.fermer_onglet(1)
r['apres_une_fermeture'] = f.onglets.count()

while f.onglets.count() > 1:
    f.fermer_onglet(0)
f.fermer_onglet(0)
r['dernier_onglet_resiste'] = f.onglets.count()
croix = f.barre_onglets.tabButton(0, QTabBar.ButtonPosition.RightSide)
r['croix_du_dernier_visible'] = None if croix is None else croix.isVisible()

f.nouvel_onglet(url=ERP + '/erp/a/')
croix2 = f.barre_onglets.tabButton(0, QTabBar.ButtonPosition.RightSide)
r['croix_revient_a_deux'] = None if croix2 is None else croix2.isVisible()

# « target=_blank » : Qt appelle createWindow et charge l'adresse dans la
# page rendue. Sans redefinition, il rendait None et le clic etait sans
# effet.
avant = f.onglets.count()
page = f.onglets.widget(0).page()
r['createWindow_rend_une_page'] = (
    page.createWindow(QWebEnginePage.WebWindowType.WebBrowserTab) is not None)
r['createWindow_ouvre_un_onglet'] = f.onglets.count() - avant

avant = f.onglets.currentIndex()
page.createWindow(QWebEnginePage.WebWindowType.WebBrowserBackgroundTab)
r['createWindow_arriere_plan_ne_vole_pas'] = (
    f.onglets.currentIndex() == avant)

# Les gestes de la barre : glisser pour reordonner, croix sur chaque
# onglet, clic du milieu pour fermer, double-clic sur le vide pour ouvrir.
r['barre_glissable'] = f.onglets.isMovable()
r['onglets_fermables'] = f.onglets.tabsClosable()

from PySide6.QtCore import QEvent, QPointF  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402

while f.onglets.count() < 3:
    f.nouvel_onglet(url=ERP + '/erp/b/', au_premier_plan=False)
_avant_milieu = f.onglets.count()
_point = QPointF(f.barre_onglets.tabRect(1).center())
f.barre_onglets.mouseReleaseEvent(QMouseEvent(
    QEvent.Type.MouseButtonRelease, _point,
    f.barre_onglets.mapToGlobal(_point), Qt.MouseButton.MiddleButton,
    Qt.MouseButton.MiddleButton, Qt.KeyboardModifier.NoModifier))
r['clic_du_milieu_ferme'] = _avant_milieu - f.onglets.count()

# Le meme geste sur le DERNIER onglet ne doit rien fermer : Qt passe par
# `tabCloseRequested`, donc par la protection de la fenetre.
while f.onglets.count() > 1:
    f.fermer_onglet(0)
_point = QPointF(f.barre_onglets.tabRect(0).center())
f.barre_onglets.mouseReleaseEvent(QMouseEvent(
    QEvent.Type.MouseButtonRelease, _point,
    f.barre_onglets.mapToGlobal(_point), Qt.MouseButton.MiddleButton,
    Qt.MouseButton.MiddleButton, Qt.KeyboardModifier.NoModifier))
r['clic_du_milieu_sur_le_dernier'] = 1 - f.onglets.count()
while f.onglets.count() < 3:
    f.nouvel_onglet(url=ERP + '/erp/b/', au_premier_plan=False)

# Double-clic sur le VIDE a droite des onglets : ouvre. Sur un onglet, non --
# ailleurs ce geste sert a renommer, l'intercepter serait une surprise.
_avant_double = f.onglets.count()
_vide = QPointF(f.barre_onglets.width() - 4, f.barre_onglets.height() / 2)
f.barre_onglets.mouseDoubleClickEvent(QMouseEvent(
    QEvent.Type.MouseButtonDblClick, _vide,
    f.barre_onglets.mapToGlobal(_vide), Qt.MouseButton.LeftButton,
    Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
r['double_clic_sur_le_vide_ouvre'] = f.onglets.count() - _avant_double

_avant_double = f.onglets.count()
_sur_onglet = QPointF(f.barre_onglets.tabRect(0).center())
f.barre_onglets.mouseDoubleClickEvent(QMouseEvent(
    QEvent.Type.MouseButtonDblClick, _sur_onglet,
    f.barre_onglets.mapToGlobal(_sur_onglet), Qt.MouseButton.LeftButton,
    Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
r['double_clic_sur_un_onglet_n_ouvre_pas'] = (
    f.onglets.count() == _avant_double)

while f.onglets.count() > 1:
    f.fermer_onglet(0)
f.nouvel_onglet(url=ERP + '/erp/a/', au_premier_plan=False)

# Titres : l'onglet est borne, l'infobulle ne l'est pas.
long_titre = ('Chantier CH-2026-014 — Renovation complete de la toiture '
              'et de la zinguerie — Orion ERP')
f._titre_change(f.onglets.widget(0), long_titre)
r['titre_onglet'] = f.onglets.tabText(0)
r['infobulle_onglet'] = f.onglets.tabToolTip(0)

# Le plafond d'onglets, annonce et tenu.
while f.onglets.count() < ONGLETS_MAX:
    f.nouvel_onglet(url=ERP + '/erp/', au_premier_plan=False)
r['au_plafond'] = f.onglets.count()
r['au_dela_du_plafond_rend_rien'] = (
    f.nouvel_onglet(url=ERP + '/erp/') is None)
r['apres_refus'] = f.onglets.count()

while f.onglets.count() > 1:
    f.fermer_onglet(0)

# La session : enregistree a la fermeture, relue au demarrage.
f.onglets.widget(0).setUrl(QUrl(ERP + '/erp/devis/'))
f.nouvel_onglet(url=ERP + '/erp/clients/')
r['adresses_ouvertes'] = f.adresses_ouvertes()
f.close()
r['session_enregistree'] = json.loads(
    (_tmp / 'settings.json').read_text(encoding='utf-8')).get('open_tabs')

# Une adresse etrangere glissee dans le fichier de reglages ne doit pas etre
# ouverte : c'est un fichier modifiable a la main.
reglages = json.loads((_tmp / 'settings.json').read_text(encoding='utf-8'))
reglages['open_tabs'] = [ERP + '/erp/a/', 'https://exemple-etranger.test/x']
(_tmp / 'settings.json').write_text(json.dumps(reglages), encoding='utf-8')
g = OrionDesktopWindow()
r['restauration_filtree'] = g.adresses_ouvertes()
g.close()

# Restauration desactivee : on repart de l'accueil seul.
reglages['restore_tabs'] = False
reglages['open_tabs'] = [ERP + '/erp/a/', ERP + '/erp/b/']
(_tmp / 'settings.json').write_text(json.dumps(reglages), encoding='utf-8')
h = OrionDesktopWindow()
r['sans_restauration'] = h.onglets.count()
r['sans_restauration_url'] = h.onglets.widget(0).url().toString()
h.close()

# En UTF-8 explicite, et non par `sys.stdout` : la sortie standard de
# Windows encode en cp1252, et le tiret cadratin des titres d'onglets en
# sortait sur un octet 0x97 que le lecteur JSON refusait. Mesure : la sonde
# produisait 1072 octets corrects, illisibles a la lecture.
sys.stdout.buffer.write(json.dumps(r, ensure_ascii=False).encode('utf-8'))
sys.stdout.buffer.flush()

# SORTIE SANS DEMONTAGE, ET C'EST DELIBERE.
#
# QtWebEngine laisse tomber son moteur de rendu quand l'interpreteur detruit
# les trois fenetres de cette sonde : segmentation fault a l'extinction,
# APRES que tout le JSON soit ecrit (constate). Ce n'est pas ce qu'on
# mesure, et un code de sortie 139 ferait echouer des tests dont le
# resultat, lui, est complet et juste.
#
# `os._exit` rend la main au systeme sans executer la fin de vie de Python.
# Acceptable ici parce que cette sonde n'ecrit qu'un JSON deja vide, et
# parce que la seule alternative serait de taire un code d'erreur.
os._exit(0)
