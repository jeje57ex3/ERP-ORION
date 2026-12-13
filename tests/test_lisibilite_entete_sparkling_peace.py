"""« Le bouton espace client est illisible. » — Sparkling Peace, 13/12/2026.

CE QUI S'EST PASSÉ

Le lien « Espace client » de l'en-tête portait `color: var(--site-text)`,
soit **#1C1A18**, et une bordure `rgba(34, 34, 32, .22)`. Une exception
`.sp-entete:not(.sp-entete--opaque)` le repassait au blanc — c'est-à-dire
UNIQUEMENT sur la page d'accueil, là où l'en-tête est posé sur la photo du
hero.

Sur toutes les autres pages l'en-tête est « opaque ». Et c'est là qu'est
l'erreur : opaque ne veut pas dire clair. La règle
`.sp-entete--opaque { background: var(--site-sombre) }` peint le fond en
**#222220**, presque noir. L'exception rendait donc le lien lisible là où
il l'était déjà, et le laissait en NOIR SUR NOIR partout ailleurs.

MESURES (luminance WCAG, calculée dans ce fichier)

  - texte du lien, pages intérieures : #1C1A18 sur #222220 → **1,09:1**
    (le seuil du texte courant est 4,5:1) ;
  - sa bordure : `rgba(34, 34, 32, .22)` composée sur #222220 donne
    exactement #222220 → **1,00:1**. Il n'y avait donc même pas de pastille
    visible, rien qu'un vide ;
  - au survol, le fond passait à `rgba(255, 255, 255, .55)` → 6,31:1. Le
    libellé n'apparaissait qu'une fois le curseur posé dessus, ce qui
    explique qu'il ait pu passer inaperçu si longtemps.

LA FEUILLE PORTAIT DÉJÀ SA PROPRE RÉFUTATION

Le logo (`color: #FFFFFF`) et les entrées de menu
(`rgba(255, 255, 255, .92)`) ne distinguent PAS les deux états de
l'en-tête. Si l'état opaque était clair, le menu entier serait invisible
sur les pages intérieures — pas seulement ce lien. `.sp-connexion` était le
seul élément de la rangée à traiter l'état opaque comme un fond clair.

La fausse prémisse était écrite en toutes lettres à trois endroits —
`sparkling-peace.css`, `header.html` et `habillage.py` — et c'est pour ça
qu'elle a tenu : chaque relecture la trouvait confirmée par la précédente.

CE QUE CES TESTS SURVEILLENT

Pas une couleur en dur. Ils RÉSOLVENT la cascade — spécificité puis ordre,
comme le navigateur — pour chaque élément de l'en-tête, puis composent les
couleurs semi-transparentes sur le fond réel et mesurent le contraste. Un
test qui se contenterait de chercher `#FFFFFF` dans le fichier passerait
alors même qu'une règle plus spécifique, posée plus bas, l'annulerait.
"""
import re
from pathlib import Path

import pytest
from django.conf import settings


#: Seuil WCAG AA du texte courant.
CONTRASTE_TEXTE = 4.5
#: Seuil WCAG AA des éléments non textuels (bordures, contours).
CONTRASTE_BORDURE = 3.0


@pytest.fixture(scope='module')
def feuille():
    chemin = (Path(settings.BASE_DIR) / 'static' / 'css' / 'sites'
              / 'sparkling-peace.css')
    assert chemin.exists(), f'feuille introuvable : {chemin}'
    return chemin.read_text(encoding='utf-8')


# ── Lecture de la feuille ─────────────────────────────────────────────────

def _sans_commentaires(css):
    return re.sub(r'/\*.*?\*/', '', css, flags=re.S)


def _regles_de_premier_niveau(css):
    """Les règles hors `@media`, dans l'ordre du fichier.

    On suit la profondeur des accolades : le corps d'une requête média
    contient lui-même des blocs, qu'une expression régulière confondrait
    avec des règles ordinaires. Ces blocs-là sont écartés — l'en-tête de
    bureau ne les traverse pas.
    """
    css = _sans_commentaires(css)
    regles = []
    i = 0
    while i < len(css):
        ouverture = css.find('{', i)
        if ouverture == -1:
            break
        prelude = css[i:ouverture].strip()
        profondeur, j = 1, ouverture + 1
        while j < len(css) and profondeur:
            if css[j] == '{':
                profondeur += 1
            elif css[j] == '}':
                profondeur -= 1
            j += 1
        if not prelude.startswith('@'):
            regles.append((prelude, css[ouverture + 1:j - 1]))
        i = j
    return regles


def _specificite(selecteur):
    """(identifiants, classes, éléments), comme le calcule un navigateur.

    `:not(...)` ne compte pas pour lui-même : c'est le contenu de ses
    parenthèses qui pèse. Sans ça,
    `.sp-entete:not(.sp-entete--opaque) .sp-connexion` serait sous-évaluée
    et le test désignerait la mauvaise règle gagnante.
    """
    sel = selecteur
    interieurs = re.findall(r':not\(([^)]*)\)', sel)
    sel = re.sub(r':not\([^)]*\)', ' ', sel)

    ids = len(re.findall(r'#[\w-]+', sel))
    classes = (len(re.findall(r'\.[\w-]+', sel))
               + len(re.findall(r'\[[^\]]*\]', sel))
               + len(re.findall(r'(?<!:):(?!:)[\w-]+', sel)))
    elements = (len(re.findall(r'(?:^|[\s>+~])([a-zA-Z][\w-]*)', sel))
                + len(re.findall(r'::[\w-]+', sel)))

    for inner in interieurs:
        a, b, c = _specificite(inner)
        ids, classes, elements = ids + a, classes + b, elements + c
    return (ids, classes, elements)


def _peut_toucher_l_entete_opaque(selecteur):
    """Ce sélecteur peut-il s'appliquer quand l'en-tête EST opaque ?

    SANS CE FILTRE, LE TEST MESURE LA MAUVAISE RÈGLE — et c'est exactement
    le défaut qu'il doit attraper. `:not(.sp-entete--opaque)` est plus
    spécifique que la règle de base, donc elle l'emporterait au classement ;
    mais elle ne s'applique QUE sur la page d'accueil. En la retenant, on
    déclarait lisible la seule page qui l'était déjà.

    Mesuré : sans ce filtre, remettre l'ancienne paire de règles passait les
    cinq tests.
    """
    return ':not(.sp-entete--opaque)' not in selecteur.replace(' ', '')


def _declaration_gagnante(css, cible, propriete, etat='', opaque=True):
    """La valeur que le navigateur retiendrait pour `propriete` sur `cible`.

    `cible` est la classe sujet, par exemple `.sp-connexion`. `etat` filtre
    sur une pseudo-classe (`:hover`) ou l'exclut quand il est vide : une
    règle de survol ne décide pas de l'apparence au repos. `opaque` écarte
    les règles réservées à l'en-tête posé sur la photo du hero.
    """
    candidats = []
    for ordre, (prelude, corps) in enumerate(_regles_de_premier_niveau(css)):
        for selecteur in prelude.split(','):
            selecteur = selecteur.strip()
            if not selecteur.endswith(cible + etat):
                continue
            if not etat and ':' in selecteur.rsplit(cible, 1)[-1]:
                continue
            if opaque and not _peut_toucher_l_entete_opaque(selecteur):
                continue
            trouve = re.search(
                r'(?:^|;)\s*' + re.escape(propriete) + r'\s*:\s*([^;]+)',
                corps)
            if trouve:
                candidats.append(
                    (_specificite(selecteur), ordre, selecteur,
                     trouve.group(1).strip()))
    if not candidats:
        return None, None
    candidats.sort(key=lambda c: (c[0], c[1]))
    _, _, selecteur, valeur = candidats[-1]
    return selecteur, valeur


def _jetons_racine(css):
    """Les variables du bloc `:root`, dernière valeur gagnante."""
    jetons = {}
    for prelude, corps in _regles_de_premier_niveau(css):
        if ':root' not in prelude:
            continue
        for nom, valeur in re.findall(r'(--[\w-]+)\s*:\s*([^;]+)', corps):
            jetons[nom] = valeur.strip()
    return jetons


def _resolue(valeur, jetons):
    """Déplie `var(--x, repli)` jusqu'à obtenir une couleur."""
    for _ in range(5):
        trouve = re.fullmatch(r'var\(\s*(--[\w-]+)\s*(?:,\s*(.+?)\s*)?\)',
                              valeur.strip())
        if not trouve:
            return valeur.strip()
        nom, repli = trouve.group(1), trouve.group(2)
        valeur = jetons.get(nom) or repli or ''
    return valeur.strip()


# ── Mesure du contraste ───────────────────────────────────────────────────

def _canaux(couleur):
    couleur = couleur.strip()
    if couleur.startswith('#'):
        h = couleur[1:]
        if len(h) == 3:
            h = ''.join(c * 2 for c in h)
        return [int(h[i:i + 2], 16) for i in (0, 2, 4)], 1.0
    trouve = re.fullmatch(
        r'rgba?\(\s*([\d.]+)[\s,]+([\d.]+)[\s,]+([\d.]+)'
        r'(?:[\s,/]+([\d.]+))?\s*\)', couleur)
    assert trouve, f'couleur illisible : {couleur!r}'
    canaux = [float(trouve.group(i)) for i in (1, 2, 3)]
    alpha = float(trouve.group(4)) if trouve.group(4) else 1.0
    return canaux, alpha


def _compose(couleur, fond):
    """Aplatit une couleur semi-transparente sur son fond.

    Sans cette étape, `rgba(34, 34, 32, .22)` paraîtrait très sombre — alors
    que posée sur #222220 elle rend exactement #222220, donc rien.
    """
    dessus, alpha = _canaux(couleur)
    dessous, _ = _canaux(fond)
    return [alpha * dessus[i] + (1 - alpha) * dessous[i] for i in range(3)]


def _luminance(canaux):
    c = [x / 255 for x in canaux]
    c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4
         for x in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def _contraste(couleur, fond):
    la = _luminance(_compose(couleur, fond))
    lb = _luminance(_canaux(fond)[0])
    haut, bas = max(la, lb), min(la, lb)
    return (haut + 0.05) / (bas + 0.05)


# ── Les tests ─────────────────────────────────────────────────────────────

def test_la_feuille_se_lit_bien(feuille):
    """Garde-fou : sans règles ni jetons lus, tous les tests passeraient."""
    regles = _regles_de_premier_niveau(feuille)
    jetons = _jetons_racine(feuille)

    assert len(regles) >= 50, f'seulement {len(regles)} regles lues'
    assert '--site-sombre' in jetons, 'jeton --site-sombre introuvable'
    assert '--site-text' in jetons, 'jeton --site-text introuvable'


def test_l_entete_opaque_est_bien_sombre(feuille):
    """LA PRÉMISSE QUI ÉTAIT FAUSSE, posée noir sur blanc.

    Trois commentaires affirmaient que l'état opaque est clair. S'il le
    devenait vraiment un jour, ce test tomberait le premier — et les
    suivants, qui exigent du texte CLAIR, deviendraient faux : il faudrait
    alors tout reprendre ensemble, pas en corriger un seul.
    """
    jetons = _jetons_racine(feuille)
    _, fond = _declaration_gagnante(feuille, '.sp-entete--opaque',
                                    'background')

    assert fond is not None, 'la regle de fond de l en-tete opaque a disparu'
    fond = _resolue(fond, jetons)
    assert _luminance(_canaux(fond)[0]) < 0.1, (
        f'le fond de l en-tete opaque ({fond}) n est plus sombre : les '
        'couleurs claires du logo, du menu et du lien client sont a revoir '
        'ENSEMBLE')


def test_le_lien_espace_client_est_lisible_sur_les_pages_interieures(feuille):
    """LE DÉFAUT SIGNALÉ : 1,09:1, du noir sur du noir."""
    jetons = _jetons_racine(feuille)
    fond = _resolue(
        _declaration_gagnante(feuille, '.sp-entete--opaque', 'background')[1],
        jetons)
    selecteur, couleur = _declaration_gagnante(feuille, '.sp-connexion',
                                               'color')

    assert couleur is not None, 'aucune regle ne colore le lien client'
    couleur = _resolue(couleur, jetons)
    mesure = _contraste(couleur, fond)
    assert mesure >= CONTRASTE_TEXTE, (
        f'« {selecteur} » pose {couleur} sur le fond {fond} : contraste '
        f'{mesure:.2f}:1, en dessous de {CONTRASTE_TEXTE}:1. Le lien '
        '« Espace client » est illisible sur toutes les pages interieures')


def test_la_pastille_du_lien_client_se_voit(feuille):
    """La bordure mesurait 1,00:1 : exactement la couleur du fond.

    Un libellé lisible dans un cadre invisible ne ressemble plus à un
    bouton — c'est ce qui le faisait passer pour du texte perdu dans la
    rangée.
    """
    jetons = _jetons_racine(feuille)
    fond = _resolue(
        _declaration_gagnante(feuille, '.sp-entete--opaque', 'background')[1],
        jetons)
    selecteur, bordure = _declaration_gagnante(feuille, '.sp-connexion',
                                               'border')

    assert bordure is not None, 'le lien client n a plus de bordure declaree'
    couleur = re.sub(r'^\s*[\d.]+px\s+\w+\s+', '', bordure)
    couleur = _resolue(couleur, jetons)
    mesure = _contraste(couleur, fond)
    assert mesure >= CONTRASTE_BORDURE, (
        f'« {selecteur} » borde le lien en {couleur} sur le fond {fond} : '
        f'contraste {mesure:.2f}:1, en dessous de {CONTRASTE_BORDURE}:1')


def test_les_deux_regles_de_couleur_du_lien_client_s_accordent(feuille):
    """LES DEUX DOIVENT DIRE LA MÊME CHOSE, et la feuille le dit déjà.

    `.sp-connexion` (0,1,0) est toujours battue par `.sp-site a.sp-connexion`
    (0,2,1) : le `body` de la vitrine porte `sp-site` sans condition. La
    couleur du bloc de base ne peint donc jamais rien — elle sert à se
    relire. Si les deux divergent, le prochain lecteur corrigera celle qui
    n'a aucun effet et croira avoir corrigé le défaut.
    """
    jetons = _jetons_racine(feuille)
    # ON LIT LES DEUX BLOCS NOMMÉMENT. Passer par `_declaration_gagnante`
    # rendrait DEUX FOIS la règle qualifiée — c'est elle qui gagne — et le
    # test se comparerait à lui-même. Mesuré : il passait alors même que le
    # bloc de base était remis à `var(--site-text)`.
    textuelles = {}
    for prelude, corps in _regles_de_premier_niveau(feuille):
        if prelude.strip() in ('.sp-connexion', '.sp-site a.sp-connexion'):
            trouve = re.search(r'(?:^|;)\s*color\s*:\s*([^;]+)', corps)
            if trouve:
                textuelles[prelude.strip()] = trouve.group(1).strip()
    base = textuelles.get('.sp-connexion')
    qualifiee = textuelles.get('.sp-site a.sp-connexion')

    assert base is not None, 'le bloc « .sp-connexion » ne pose plus de couleur'
    assert qualifiee is not None, (
        'la regle qualifiee « .sp-site a.sp-connexion » a disparu : sans '
        'elle, « .orion-site a { color: inherit } » reprend la main')
    assert _canaux(_resolue(base, jetons))[0] == \
        _canaux(_resolue(qualifiee, jetons))[0], (
        f'le bloc de base pose {base} et la regle qualifiee {qualifiee} : '
        'seule la seconde peint quoi que ce soit')


def test_le_lien_client_se_lit_comme_ses_voisins(feuille):
    """L'INVARIANT DE FOND, et la réfutation que la feuille portait déjà.

    Le logo et les entrées de menu ne distinguent pas les deux états de
    l'en-tête. Le lien client ne doit pas non plus : c'est précisément en
    s'en distinguant — par une exception `:not(.sp-entete--opaque)` — qu'il
    est devenu invisible ailleurs que sur l'accueil.
    """
    jetons = _jetons_racine(feuille)
    fond = _resolue(
        _declaration_gagnante(feuille, '.sp-entete--opaque', 'background')[1],
        jetons)

    for cible, seuil in (('.sp-connexion', CONTRASTE_TEXTE),
                         ('.sp-nav a', CONTRASTE_TEXTE),
                         ('.sp-logo', CONTRASTE_TEXTE)):
        selecteur, couleur = _declaration_gagnante(feuille, cible, 'color')
        assert couleur is not None, f'aucune couleur pour {cible}'
        couleur = _resolue(couleur, jetons)
        mesure = _contraste(couleur, fond)
        assert mesure >= seuil, (
            f'« {selecteur} » pose {couleur} sur le fond {fond} de '
            f'l en-tete opaque : contraste {mesure:.2f}:1. Les trois '
            'elements de l en-tete doivent se lire dans le MEME etat')
