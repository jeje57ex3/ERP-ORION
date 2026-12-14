"""La barre d'onglets, et ce qu'elle doit a Opera GX.

CE QUE Qt FAIT DEJA, ET QU'IL NE FAUT PAS REECRIRE

Le clic du milieu ferme un onglet **sans une ligne de code** : des que
`tabsClosable` est vrai, `QTabBar.mouseReleaseEvent` emet lui-meme
`tabCloseRequested`. Mesure, sur un `QTabWidget` nu :

    tabsClosable=True  : 3 onglets -> 2   (ferme de lui-meme)
    tabsClosable=False : 3 onglets -> 3

Ce fichier a d'abord porte une redefinition qui refaisait ce travail. Elle
etait non seulement inutile, mais NUISIBLE : elle emettait son propre
signal au lieu de `tabCloseRequested`, donc un second chemin de fermeture
a cote de celui que la fenetre controle. Une mutation l'a revelee -- la
supprimer entierement ne changeait rien au comportement.

CE QUE Qt NE FAIT PAS

**Le double-clic sur le vide de la barre n'ouvre rien.** C'est le seul
geste qui manque, et c'est donc le seul que cette classe ajoute.

Separe de la fenetre parce qu'il se decrit et s'eprouve sans navigateur
web : la barre ne sait rien des pages.
"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QTabBar


class BarreOnglets(QTabBar):
    """Une barre d'onglets qui s'ouvre au double-clic sur son vide.

    Le clic du milieu n'est pas ici : Qt le traite deja, et par
    `tabCloseRequested` -- donc par `fermer_onglet`, qui protege le dernier
    onglet. Le refaire ouvrirait un chemin de fermeture non protege.
    """

    ouverture_demandee = Signal()

    def mouseDoubleClickEvent(self, evenement):
        if (evenement.button() == Qt.MouseButton.LeftButton
                and self.tabAt(evenement.position().toPoint()) < 0):
            # Uniquement sur le VIDE : un double-clic sur un onglet sert a le
            # renommer dans d'autres applications, l'intercepter la serait
            # une surprise.
            self.ouverture_demandee.emit()
            return
        super().mouseDoubleClickEvent(evenement)


def titre_court(titre, longueur=28):
    """Le titre d'un onglet, borne.

    Sans cela, un titre long etire son onglet et ecrase tous les autres --
    les pages d'Orion s'intitulent « Chantier CH-2026-014 — Renovation de la
    toiture — Orion ERP », ce qui remplit la barre a lui seul.

    L'elision de Qt agit a l'affichage ; on borne aussi le texte, pour que
    l'infobulle garde le titre entier et reste la ou on le lit.
    """
    propre = ' '.join((titre or '').split())
    if not propre:
        return 'Nouvel onglet'
    if len(propre) <= longueur:
        return propre
    return propre[:longueur - 1].rstrip() + '…'
