"""La fenetre d'Orion ERP Desktop, et ses onglets.

POURQUOI DES ONGLETS

Une seule vue obligeait a faire les choses l'une apres l'autre : consulter
une fiche chantier en saisissant un devis supposait de quitter le devis, de
revenir, et de ressaisir ce que le navigateur avait oublie. L'ERP s'utilise
en croisant des ecrans -- un devis, le catalogue, la fiche du client -- et
c'est exactement ce qu'un onglet sert a tenir ouvert.

CE QUE LES ONGLETS CORRIGENT AU PASSAGE

`QWebEnginePage.createWindow` n'etait pas redefinie. Tout lien en
`target="_blank"` ne faisait donc STRICTEMENT RIEN dans l'application de
bureau : pas d'erreur, pas de page, le clic restait sans effet. Le meme lien
ouvre desormais un onglet.

UNE SEULE SESSION POUR TOUS LES ONGLETS

Les vues partagent `QWebEngineProfile.defaultProfile()`, donc les memes
cookies : on est connecte une fois, dans tous les onglets. Un profil par
onglet redemanderait l'identification a chaque ouverture.
"""

import webbrowser

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QMainWindow,
    QStatusBar,
    QTabBar,
    QTabWidget,
    QToolBar,
    QToolButton,
)
from PySide6.QtWebEngineCore import (
    QWebEnginePage,
    QWebEngineProfile,
    QWebEngineSettings,
)
from PySide6.QtWebEngineWidgets import QWebEngineView

from config import APP_NAME, APP_VERSION, ALLOWED_DOMAINS
from credential_store import get_username, get_password, has_credentials
from health import normalize_url
from settings_store import load_settings, save_settings
from tabs import BarreOnglets, titre_court

LOGIN_PATH = "/accounts/login/"

ONGLETS_MAX = 20
"""Au-dela, chaque onglet est un moteur de rendu complet en memoire.

Ce n'est pas une limite de confort : vingt vues QtWebEngine occupent deja
plusieurs gigaoctets, et l'application devient plus lente que le navigateur
qu'elle remplace. On refuse en le DISANT, plutot que de laisser la machine
ralentir sans cause visible.
"""


class OrionWebPage(QWebEnginePage):
    """
    Garde la navigation dans les domaines Orion autorisés.
    Les liens externes s'ouvrent dans le navigateur système.
    """

    def __init__(self, profile, parent=None, fenetre=None):
        super().__init__(profile, parent)
        # La fenetre, pour pouvoir lui demander un onglet. Garde en attribut
        # prive : `parent()` est la VUE, pas la fenetre, et remonter la
        # hierarchie casserait des qu'on insere un conteneur.
        self._fenetre = fenetre

    def acceptNavigationRequest(self, url, navigation_type, is_main_frame):
        host = url.host().lower()

        if not host:
            return True

        allowed = any(
            host == domain or host.endswith("." + domain)
            for domain in ALLOWED_DOMAINS
        )

        if allowed:
            return True

        webbrowser.open(url.toString())
        return False

    def createWindow(self, window_type):
        """Un lien « target=_blank » ouvre un onglet.

        Sans cette redefinition, Qt rend `None` et le clic n'a AUCUN effet :
        ni page, ni message. C'etait le cas dans l'application de bureau.

        Les deux types « onglet d'arriere-plan » ouvrent sans voler le
        premier plan -- c'est le Ctrl+clic, et un devis en cours de saisie
        ne doit pas etre quitte par un clic sur un lien.
        """
        if self._fenetre is None:
            return None

        arriere_plan = window_type in (
            QWebEnginePage.WebWindowType.WebBrowserBackgroundTab,
        )
        vue = self._fenetre.nouvel_onglet(
            url=None, au_premier_plan=not arriere_plan)
        if vue is None:
            return None
        return vue.page()


class OrionDesktopWindow(QMainWindow):
    def __init__(self):
        super().__init__()

        self.settings_data = load_settings()
        self.erp_url = normalize_url(self.settings_data.get("erp_url"))

        self.setWindowTitle(f"{APP_NAME} v{APP_VERSION}")
        self.resize(
            int(self.settings_data.get("window_width", 1400)),
            int(self.settings_data.get("window_height", 900)),
        )

        self.profile = QWebEngineProfile.defaultProfile()
        # La version vient de `config`, pas d'une chaine recopiee : un
        # « 1.0 » fige dans l'agent utilisateur ferait croire aux journaux du
        # serveur que tout le parc est reste en 1.0.
        self.profile.setHttpUserAgent(
            f"OrionERPDesktop/{APP_VERSION} " + self.profile.httpUserAgent()
        )
        self.profile.setPersistentCookiesPolicy(
            QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies
        )

        # Posee en premier : l'ouverture d'un onglet peut vouloir y ecrire
        # (plafond atteint), et `statusBar()` en fabriquerait alors une autre
        # que celle-ci remplacerait aussitot.
        self.setStatusBar(QStatusBar())

        self._construire_les_onglets()
        self._build_toolbar()
        self._poser_les_raccourcis()

        if self.settings_data.get("start_maximized", True):
            self.showMaximized()

        self._restaurer_la_session()

    # ── Les onglets ─────────────────────────────────────────────────────────

    def _construire_les_onglets(self):
        self.onglets = QTabWidget()
        self.barre_onglets = BarreOnglets(self.onglets)
        self.onglets.setTabBar(self.barre_onglets)

        self.onglets.setTabsClosable(True)
        self.onglets.setMovable(True)          # glisser pour reordonner
        self.onglets.setDocumentMode(True)
        self.onglets.setElideMode(Qt.TextElideMode.ElideRight)
        self.onglets.setUsesScrollButtons(True)

        # UN SEUL chemin de fermeture, et c'est voulu : la croix comme le
        # clic du milieu passent tous deux par `tabCloseRequested`, donc par
        # `fermer_onglet`, donc par la protection du dernier onglet.
        self.onglets.tabCloseRequested.connect(self.fermer_onglet)
        self.barre_onglets.ouverture_demandee.connect(self.ouvrir_un_onglet)
        self.onglets.currentChanged.connect(self._onglet_courant_change)

        # Garde en attribut pour que la sonde puisse CLIQUER dessus : un test
        # qui appelle la methode a la main ne verifie pas le branchement, et
        # c'est le branchement qui etait faux.
        self.bouton_plus = QToolButton()
        self.bouton_plus.setText("+")
        self.bouton_plus.setToolTip("Nouvel onglet (Ctrl+T)")
        self.bouton_plus.setAutoRaise(True)
        self.bouton_plus.clicked.connect(self.ouvrir_un_onglet)
        self.onglets.setCornerWidget(
            self.bouton_plus, Qt.Corner.TopRightCorner)

        self.setCentralWidget(self.onglets)

    def ouvrir_un_onglet(self, *args):
        """Nouvel onglet SUR L'ACCUEIL. Le point d'entree de l'interface.

        POURQUOI L'INTERFACE NE PEUT PAS ETRE BRANCHEE SUR `nouvel_onglet`

        `nouvel_onglet(url=None)` laisse la page VIDE, et c'est voulu : un
        lien « target=_blank » passe par `createWindow`, et c'est Qt qui
        charge ensuite l'adresse dans la page qu'on lui rend. Lui imposer
        l'accueil ferait clignoter l'accueil avant la vraie page.

        Mais les trois commandes de l'interface -- Ctrl+T, le bouton « + »,
        le double-clic -- etaient branchees sur cette meme methode, donc
        appelees SANS adresse. CHAQUE nouvel onglet s'ouvrait vide au lieu
        d'Orion. Signale a l'usage, puis reproduit : au demarrage l'accueil,
        puis `nouvel_onglet()` -> vide.

        `*args` par prudence, et non parce qu'un argument arrive : mesure,
        sous PySide6 `QToolButton.clicked` et `QAction.triggered` ne
        transmettent RIEN au slot (il recoit `()`). C'est en C++ et sous
        PyQt qu'ils portent un booleen `checked` -- lequel serait pris pour
        une adresse par une signature qui en attend une.
        """
        return self.nouvel_onglet(url=self.erp_url)

    def nouvel_onglet(self, url=None, au_premier_plan=True):
        """Ouvre un onglet et rend sa vue.

        `url=None` laisse la page vide : c'est le cas d'un lien
        « target=_blank », dont Qt chargera l'adresse lui-meme dans la page
        qu'on lui rend. Lui imposer l'accueil ferait clignoter l'accueil
        avant la vraie page.
        """
        if self.onglets.count() >= ONGLETS_MAX:
            # La barre d'etat, et NON une boite de dialogue.
            #
            # Une boite modale bloque la boucle d'evenements tant que
            # personne ne clique : mesure, un `QMessageBox` ici figeait
            # l'application entiere quand l'ouverture venait d'un
            # `createWindow` (un lien « target=_blank »), c'est-a-dire sans
            # qu'aucun humain attende devant l'ecran. Et pour une reponse a
            # un clic sur « + », un message suffit -- on n'interrompt pas
            # quelqu'un pour lui dire qu'il a trop d'onglets.
            self.statusBar().showMessage(
                f"{ONGLETS_MAX} onglets sont deja ouverts. Fermez-en un "
                "avant d'en ouvrir un autre : chaque onglet garde une page "
                "complete en memoire.", 8000)
            return None

        vue = QWebEngineView()
        page = OrionWebPage(self.profile, vue, fenetre=self)
        vue.setPage(page)
        self._configurer_la_vue(vue)

        index = self.onglets.addTab(vue, "Nouvel onglet")

        # Les signaux portent la VUE, pas l'index : un onglet deplace a la
        # souris change d'index, et un titre irait alors sur son voisin.
        vue.loadStarted.connect(lambda v=vue: self._chargement_commence(v))
        vue.loadFinished.connect(
            lambda ok, v=vue: self._chargement_fini(v, ok))
        vue.titleChanged.connect(
            lambda titre, v=vue: self._titre_change(v, titre))
        vue.iconChanged.connect(lambda icone, v=vue: self._icone_changee(v, icone))

        if url:
            vue.setUrl(QUrl(url))

        if au_premier_plan:
            self.onglets.setCurrentIndex(index)

        self._ajuster_la_fermeture()
        return vue

    def fermer_onglet(self, index):
        """Ferme un onglet, sauf s'il est le dernier.

        Un `QTabWidget` vide laisse une fenetre blanche surmontee d'une
        barre d'outils : ni fermee, ni utilisable. Et dans un ERP ou l'on
        saisit, un Ctrl+W de trop ne doit pas vider l'ecran.
        """
        if self.onglets.count() <= 1:
            return

        vue = self.onglets.widget(index)
        self.onglets.removeTab(index)
        if vue is not None:
            # Sans cela, le moteur de rendu de l'onglet reste en memoire :
            # vingt ouvertures-fermetures et l'application occupe autant que
            # si les vingt onglets etaient restes ouverts.
            vue.setParent(None)
            vue.deleteLater()

        self._ajuster_la_fermeture()

    def _ajuster_la_fermeture(self):
        """Masque la croix du dernier onglet.

        Une croix qui ne ferme rien se lit comme une panne. Mieux vaut
        qu'elle ne soit pas la.
        """
        seul = self.onglets.count() <= 1
        # Les deux cotes : Qt place la croix a droite sous Windows, a gauche
        # sous macOS. Ne traiter qu'un cote laisserait une croix morte sur
        # l'autre plateforme.
        cotes = (QTabBar.ButtonPosition.LeftSide,
                 QTabBar.ButtonPosition.RightSide)
        for index in range(self.onglets.count()):
            for cote in cotes:
                bouton = self.barre_onglets.tabButton(index, cote)
                if bouton is not None:
                    bouton.setVisible(not seul)

    def vue_courante(self):
        return self.onglets.currentWidget()

    def _configurer_la_vue(self, vue):
        s = vue.settings()
        s.setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, True)
        s.setAttribute(QWebEngineSettings.WebAttribute.LocalStorageEnabled, True)
        s.setAttribute(QWebEngineSettings.WebAttribute.PluginsEnabled, True)
        s.setAttribute(QWebEngineSettings.WebAttribute.FullScreenSupportEnabled, True)
        s.setAttribute(QWebEngineSettings.WebAttribute.ScrollAnimatorEnabled, True)

    # ── Les raccourcis ──────────────────────────────────────────────────────

    def _poser_les_raccourcis(self):
        """Les raccourcis d'un navigateur, parce qu'on en attend les gestes.

        Ctrl+1..8 vont a l'onglet n, Ctrl+9 au DERNIER : c'est la convention
        de tous les navigateurs, et « 9 = le neuvieme » surprendrait.
        """
        self.action_nouvel_onglet = self._action(
            "Nouvel onglet", "Ctrl+T", self.ouvrir_un_onglet)
        self._action("Fermer l'onglet", "Ctrl+W", self._fermer_le_courant)
        self._action("Onglet suivant", "Ctrl+Tab",
                     lambda: self._aller_de(1))
        self._action("Onglet precedent", "Ctrl+Shift+Tab",
                     lambda: self._aller_de(-1))
        self._action("Onglet suivant (bis)", "Ctrl+PgDown",
                     lambda: self._aller_de(1))
        self._action("Onglet precedent (bis)", "Ctrl+PgUp",
                     lambda: self._aller_de(-1))
        for numero in range(1, 9):
            self._action(f"Onglet {numero}", f"Ctrl+{numero}",
                         lambda n=numero: self._aller_a(n - 1))
        self._action("Dernier onglet", "Ctrl+9",
                     lambda: self._aller_a(self.onglets.count() - 1))

    def _action(self, libelle, raccourci, fonction):
        action = QAction(libelle, self)
        action.setShortcut(QKeySequence(raccourci))
        # Sur la FENETRE : une action portee par la vue web ne se declenche
        # plus des que le focus est dans un champ de la page.
        action.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        action.triggered.connect(fonction)
        self.addAction(action)
        return action

    def _fermer_le_courant(self):
        self.fermer_onglet(self.onglets.currentIndex())

    def _aller_de(self, pas):
        total = self.onglets.count()
        if total < 2:
            return
        # Modulo : le suivant du dernier est le premier, comme dans un
        # navigateur. S'arreter au bout obligerait a repartir a la souris.
        self.onglets.setCurrentIndex(
            (self.onglets.currentIndex() + pas) % total)

    def _aller_a(self, index):
        if 0 <= index < self.onglets.count():
            self.onglets.setCurrentIndex(index)

    # ── La barre d'outils ───────────────────────────────────────────────────

    def _build_toolbar(self):
        toolbar = QToolBar("Navigation")
        toolbar.setMovable(False)
        self.addToolBar(toolbar)

        back_action = QAction("←", self)
        back_action.setToolTip("Retour")
        back_action.triggered.connect(lambda: self._sur_la_vue("back"))
        toolbar.addAction(back_action)

        forward_action = QAction("→", self)
        forward_action.setToolTip("Avancer")
        forward_action.triggered.connect(lambda: self._sur_la_vue("forward"))
        toolbar.addAction(forward_action)

        refresh_action = QAction("⟳", self)
        refresh_action.setToolTip("Rafraîchir (F5)")
        refresh_action.setShortcut(QKeySequence("F5"))
        refresh_action.triggered.connect(self._hard_reload)
        toolbar.addAction(refresh_action)

        home_action = QAction("⌂  Accueil", self)
        home_action.setToolTip("Retour à l'accueil Orion ERP")
        home_action.triggered.connect(self.load_erp)
        toolbar.addAction(home_action)

        tab_action = QAction("＋  Onglet", self)
        tab_action.setToolTip("Ouvrir un nouvel onglet (Ctrl+T)")
        tab_action.triggered.connect(self.ouvrir_un_onglet)
        self.action_barre_onglet = tab_action
        toolbar.addAction(tab_action)

        print_action = QAction("Imprimer", self)
        print_action.triggered.connect(self._print_page)
        toolbar.addAction(print_action)

        creds_action = QAction("🔑  Identifiants", self)
        creds_action.setToolTip("Sauvegarder les identifiants de connexion (coffre Windows)")
        creds_action.triggered.connect(self._open_credentials)
        toolbar.addAction(creds_action)

        settings_action = QAction("⚙  Paramètres", self)
        settings_action.setToolTip("Paramètres de l'application")
        settings_action.triggered.connect(self._open_settings)
        toolbar.addAction(settings_action)

    def _sur_la_vue(self, nom):
        """Applique une action a l'onglet COURANT.

        La barre d'outils ne peut plus viser une vue fixe : elle en a
        maintenant plusieurs, et agir sur la premiere ferait reculer un
        onglet qu'on ne regarde pas.
        """
        vue = self.vue_courante()
        if vue is not None:
            getattr(vue, nom)()

    def load_erp(self):
        """Charge l'accueil dans l'onglet courant, ou en ouvre un."""
        vue = self.vue_courante()
        if vue is None:
            self.nouvel_onglet(url=self.erp_url)
            return
        vue.setUrl(QUrl(self.erp_url))

    def _hard_reload(self):
        """Recharge en ignorant le cache — un ERP ne doit jamais afficher de données/UI obsolètes."""
        vue = self.vue_courante()
        if vue is not None:
            vue.triggerPageAction(
                QWebEnginePage.WebAction.ReloadAndBypassCache)

    def _open_credentials(self):
        from credential_dialog import CredentialDialog
        CredentialDialog(self).exec()

    def _open_settings(self):
        from settings_dialog import DesktopSettingsDialog
        dialog = DesktopSettingsDialog(self)
        dialog.exec()
        if dialog.settings_changed:
            refreshed = load_settings()
            new_url = normalize_url(refreshed.get("erp_url", self.erp_url))
            if new_url:
                self.erp_url = new_url
            self.load_erp()

    def _print_page(self):
        vue = self.vue_courante()
        if vue is not None:
            vue.page().runJavaScript("window.print();")

    # ── Les signaux des pages ───────────────────────────────────────────────

    def _index_de(self, vue):
        return self.onglets.indexOf(vue)

    def _est_courant(self, vue):
        return vue is not None and vue is self.onglets.currentWidget()

    def _chargement_commence(self, vue):
        index = self._index_de(vue)
        if index >= 0 and not (vue.title() or '').strip():
            self.onglets.setTabText(index, "Chargement…")
        if self._est_courant(vue):
            self.statusBar().showMessage("Chargement Orion ERP...")

    def _chargement_fini(self, vue, ok):
        if ok:
            # Le message ne concerne QUE l'onglet regarde : un onglet
            # d'arriere-plan qui finit de charger ecraserait sinon
            # « Chargement… » de celui qu'on attend.
            if self._est_courant(vue):
                self.statusBar().showMessage("Orion ERP chargé.")
            self._try_autofill(vue)
        else:
            if self._est_courant(vue):
                self.statusBar().showMessage("Erreur de chargement.")
            self._show_offline_page(vue)

    def _titre_change(self, vue, titre):
        index = self._index_de(vue)
        if index >= 0:
            self.onglets.setTabText(index, titre_court(titre))
            self.onglets.setTabToolTip(index, titre or "")
        if self._est_courant(vue):
            self._titrer_la_fenetre(titre)

    def _icone_changee(self, vue, icone):
        index = self._index_de(vue)
        if index >= 0 and not icone.isNull():
            self.onglets.setTabIcon(index, icone)

    def _onglet_courant_change(self, index):
        vue = self.onglets.widget(index)
        self._titrer_la_fenetre(vue.title() if vue is not None else "")

    def _titrer_la_fenetre(self, titre):
        if titre:
            self.setWindowTitle(f"{titre} — {APP_NAME}")
        else:
            self.setWindowTitle(f"{APP_NAME} v{APP_VERSION}")

    def _try_autofill(self, vue):
        if vue is None:
            return
        path = vue.url().path()
        if LOGIN_PATH not in path:
            return
        if not has_credentials():
            return

        username = get_username().replace("\\", "\\\\").replace("'", "\\'")
        password = get_password().replace("\\", "\\\\").replace("'", "\\'")

        js = f"""
(function() {{
  var u = document.getElementById('id_username');
  var p = document.getElementById('id_password');
  var r = document.getElementById('rememberMe');
  if (u) {{
    u.value = '{username}';
    u.dispatchEvent(new Event('input', {{bubbles: true}}));
    u.dispatchEvent(new Event('change', {{bubbles: true}}));
  }}
  if (p) {{
    p.value = '{password}';
    p.dispatchEvent(new Event('input', {{bubbles: true}}));
    p.dispatchEvent(new Event('change', {{bubbles: true}}));
  }}
  if (r) {{ r.checked = true; }}
}})();
"""
        vue.page().runJavaScript(js)

    # ── La session ──────────────────────────────────────────────────────────

    def _restaurer_la_session(self):
        """Rouvre les onglets de la derniere fois.

        Sans cela, l'interet des onglets s'arrete a la fermeture : on
        retrouverait l'accueil seul, et il faudrait rouvrir a la main les
        quatre ecrans sur lesquels on travaillait.

        Toute adresse enregistree est revalidee contre les domaines
        autorises : un fichier de reglages modifie a la main ne doit pas
        faire ouvrir n'importe quoi au demarrage.
        """
        adresses = []
        if self.settings_data.get("restore_tabs", True):
            brutes = self.settings_data.get("open_tabs") or []
            if isinstance(brutes, list):
                adresses = [a for a in brutes
                            if isinstance(a, str) and self._adresse_sure(a)]

        for adresse in adresses[:ONGLETS_MAX]:
            self.nouvel_onglet(url=adresse, au_premier_plan=False)

        if self.onglets.count() == 0:
            self.nouvel_onglet(url=self.erp_url)

        self.onglets.setCurrentIndex(0)

    def _adresse_sure(self, adresse):
        hote = QUrl(adresse).host().lower()
        if not hote:
            return False
        return any(hote == domaine or hote.endswith("." + domaine)
                   for domaine in ALLOWED_DOMAINS)

    def adresses_ouvertes(self):
        adresses = []
        for index in range(self.onglets.count()):
            vue = self.onglets.widget(index)
            if vue is None:
                continue
            adresse = vue.url().toString()
            if adresse and adresse != "about:blank":
                adresses.append(adresse)
        return adresses

    def closeEvent(self, evenement):
        try:
            reglages = load_settings()
            reglages["open_tabs"] = self.adresses_ouvertes()
            save_settings(reglages)
        except Exception:
            # Une session non enregistree n'est pas une raison d'empecher la
            # fermeture : on perdrait l'application au lieu d'une liste.
            pass
        super().closeEvent(evenement)

    # ── La page hors ligne ──────────────────────────────────────────────────

    def _show_offline_page(self, vue=None):
        cible = vue if vue is not None else self.vue_courante()
        if cible is None:
            return
        html = f"""<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<style>
  body {{
    margin: 0;
    min-height: 100vh;
    display: flex;
    align-items: center;
    justify-content: center;
    background: #0B0B0D;
    color: #F7F2E7;
    font-family: "Segoe UI", Arial, sans-serif;
  }}
  .card {{
    width: min(680px, 90vw);
    padding: 34px;
    border: 1px solid rgba(214,179,106,.28);
    border-radius: 24px;
    background: #17171B;
    box-shadow: 0 18px 50px rgba(0,0,0,.32);
  }}
  .label {{
    color: #D6B36A;
    text-transform: uppercase;
    font-weight: 800;
    letter-spacing: .12em;
    font-size: 11px;
    margin: 0 0 16px;
  }}
  h1 {{ margin: 0 0 16px; font-size: 30px; }}
  p {{ color: #B9B2A3; line-height: 1.65; margin: 0 0 12px; }}
  code {{
    color: #F1DFA8;
    background: rgba(214,179,106,.1);
    padding: 2px 6px;
    border-radius: 4px;
  }}
  ul {{ color: #B9B2A3; padding-left: 20px; line-height: 1.8; margin: 0; }}
</style>
</head>
<body>
<div class="card">
  <p class="label">Orion ERP Desktop</p>
  <h1>Serveur Orion inaccessible</h1>
  <p>
    L'application Windows fonctionne correctement,
    mais elle ne peut pas joindre le serveur ERP à l'adresse :
    <br><br>
    <code>{self.erp_url}</code>
  </p>
  <p>Causes possibles :</p>
  <ul>
    <li>Connexion internet coupée</li>
    <li>Tunnel Cloudflare arrêté</li>
    <li>Serveur Django non lancé</li>
    <li>Erreur 502 / 503</li>
    <li>Domaine mal configuré</li>
  </ul>
</div>
</body>
</html>"""

        cible.setHtml(html)
