"""« Je ne vois pas ce que je tape dans les champs de connexion. »

CE QUI S'EST PASSÉ, MESURÉ LE 13/12/2026.

`orion-design-system.css` habille les champs du mode sombre ainsi :

    [data-theme="dark"] .form-control {
      background: var(--orion-brown-900);
      color: var(--orion-text);          <-- le défaut était là
    }

et déclare, quelques lignes plus haut :

    [data-theme="dark"] { --orion-text: #F0F4F9; }   /* clair */

La règle avait donc l'air parfaitement correcte. **Elle ne s'appliquait
jamais.** `:root` et `[data-theme="dark"]` ont la MÊME spécificité, (0,1,0)
— une pseudo-classe contre un sélecteur d'attribut — et c'est donc l'ordre
de chargement qui tranche. `base.html` charge `orion-desktop.css` puis
`orion-ui.css` APRÈS cette feuille, et toutes deux reposent
`:root { --orion-text: #16243A }`, une couleur sombre faite pour un fond
clair. Le mode sombre perdait.

Le fond, lui, s'affichait correctement : il est écrit en dur
(`--orion-brown-900`), pas pris à une variable volée. **C'est cette
asymétrie qui a rendu le défaut invisible à la relecture** — on tapait son
mot de passe sur un contraste de 1,07:1.

POURQUOI UN TEST QUI RÉSOUT LA CASCADE, ET PAS UNE CHAÎNE ATTENDUE

Affirmer « la règle contient #F0F4F9 » n'aurait rien prouvé : la version
fautive contenait, elle, une déclaration tout aussi plausible. Ce qui
compte est la couleur RÉELLEMENT obtenue une fois la cascade résolue dans
l'ordre où `base.html` charge les feuilles. C'est donc ce que ce test
calcule, puis il mesure le contraste.
"""
import re
from pathlib import Path

import pytest
from django.conf import settings


SEUIL_WCAG_AA = 4.5


# ── Lecture des feuilles, dans l'ordre où base.html les charge ───────────────

def _ordre_de_chargement():
    """Les feuilles de `static/css/`, dans l'ordre des <link> de base.html.

    L'ordre est la moitié du sujet : à spécificité égale, c'est lui qui
    décide. Le relire depuis base.html plutôt que de le recopier évite que
    le test et la page divergent.
    """
    base = Path(settings.BASE_DIR) / 'templates' / 'base.html'
    html = base.read_text(encoding='utf-8')
    noms = re.findall(r"""static\s+['"]css/([A-Za-z0-9_.-]+\.css)['"]""", html)
    dossier = Path(settings.BASE_DIR) / 'static' / 'css'
    return [(nom, (dossier / nom).read_text(encoding='utf-8'))
            for nom in noms if (dossier / nom).exists()]


def _variables_racine(feuilles):
    """La valeur gagnante de chaque variable déclarée dans un `:root`.

    Le dernier `:root` chargé l'emporte, puisque tous ont la même
    spécificité.
    """
    gagnantes = {}
    for _nom, contenu in feuilles:
        for bloc in re.findall(r':root\s*\{([^}]*)\}', contenu):
            for variable, valeur in re.findall(
                    r'(--[a-z0-9-]+)\s*:\s*([^;]+);', bloc):
                gagnantes[variable] = valeur.strip()
    return gagnantes


def _declarations_du_bloc(feuilles, selecteur):
    """Les déclarations des blocs dont la liste de sélecteurs contient CELUI-CI.

    COMPARAISON EXACTE, ET C'EST UNE CORRECTION DU TEST. La première
    version cherchait le sélecteur suivi de `[^{}]*\\{`, ce qui laissait
    « .form-control » capturer aussi « .form-control::placeholder » — et,
    comme elle gardait la DERNIÈRE correspondance, la couleur du texte
    indicatif écrasait celle du texte saisi. Le test mesurait donc la
    mauvaise règle, et laissait passer le défaut d'origine : constaté par
    mutation, il restait vert en remettant `color: var(--orion-text)`.

    On découpe désormais la liste de sélecteurs sur les virgules et on
    compare chaque entrée telle quelle.
    """
    trouvees = {}
    for _nom, contenu in feuilles:
        sans_commentaires = re.sub(r'/\*.*?\*/', '', contenu, flags=re.S)
        for liste, corps in re.findall(r'([^{}]+)\{([^{}]*)\}', sans_commentaires):
            entrees = [s.strip() for s in liste.split(',')]
            if selecteur not in entrees:
                continue
            for propriete, valeur in re.findall(
                    r'([a-z-]+)\s*:\s*([^;]+);', corps):
                trouvees[propriete.strip()] = valeur.strip()
    return trouvees


def _resoudre(valeur, variables, profondeur=0):
    """Remplace les `var(--x)` par leur valeur gagnante."""
    if profondeur > 10:
        return valeur
    correspondance = re.search(r'var\(\s*(--[a-z0-9-]+)\s*(?:,[^)]*)?\)', valeur)
    if not correspondance:
        return valeur.strip()
    remplacement = variables.get(correspondance.group(1), '')
    return _resoudre(valeur.replace(correspondance.group(0), remplacement),
                     variables, profondeur + 1)


# ── Contraste WCAG ──────────────────────────────────────────────────────────

def _canal(valeur):
    valeur /= 255
    return valeur / 12.92 if valeur <= 0.03928 else ((valeur + 0.055) / 1.055) ** 2.4


def _luminance(couleur):
    couleur = couleur.strip().lstrip('#')
    if len(couleur) == 3:
        couleur = ''.join(c * 2 for c in couleur)
    r, v, b = (int(couleur[i:i + 2], 16) for i in (0, 2, 4))
    return 0.2126 * _canal(r) + 0.7152 * _canal(v) + 0.0722 * _canal(b)


def _contraste(avant, arriere):
    la, lb = _luminance(avant), _luminance(arriere)
    clair, sombre = max(la, lb), min(la, lb)
    return (clair + 0.05) / (sombre + 0.05)


# ── Le test qui compte ──────────────────────────────────────────────────────

@pytest.fixture(scope='module')
def feuilles():
    return _ordre_de_chargement()


def test_la_cascade_est_bien_celle_qu_on_croit(feuilles):
    """Garde-fou du test lui-même : sans feuilles lues, tout passerait."""
    noms = [nom for nom, _ in feuilles]

    assert 'orion-design-system.css' in noms
    assert len(noms) >= 10, f'seulement {len(noms)} feuilles lues : {noms}'


def test_la_variable_de_texte_du_mode_sombre_est_bien_volee(feuilles):
    """LE MÉCANISME, décrit explicitement pour qu'il ne se redécouvre pas.

    Ce test ne demande pas qu'on le corrige — le corriger repeindrait l'ERP
    entier. Il CONSTATE le vol, pour que la règle des champs ci-dessous
    n'ait pas l'air d'une précaution gratuite.
    """
    racine = _variables_racine(feuilles)

    assert racine.get('--orion-text', '').lower() == '#16243a', (
        'la valeur gagnante de --orion-text a change : relire si les '
        'regles du mode sombre peuvent de nouveau s’y fier')


def test_le_texte_saisi_reste_lisible_en_mode_sombre(feuilles):
    """L'INVARIANT : ce qu'on tape doit se voir.

    On résout la couleur du texte et celle du fond comme le navigateur le
    ferait, puis on mesure. La version fautive donnait 1,07:1.
    """
    racine = _variables_racine(feuilles)
    regle = _declarations_du_bloc(feuilles, '[data-theme="dark"] .form-control')

    assert regle, 'la regle des champs en mode sombre est introuvable'

    texte = _resoudre(regle['color'], racine)
    fond = _resoudre(regle['background'], racine)
    mesure = _contraste(texte, fond)

    assert mesure >= SEUIL_WCAG_AA, (
        f'texte {texte} sur fond {fond} : contraste {mesure:.2f}:1, '
        f'sous le seuil de {SEUIL_WCAG_AA}:1 — on tape en aveugle')


def test_le_texte_indicatif_reste_lisible_en_mode_sombre(feuilles):
    """Le texte indicatif (« Votre identifiant ») a le droit d'être plus
    discret que le texte saisi, mais pas d'être invisible. Seuil abaissé à
    3:1, celui des éléments non essentiels."""
    racine = _variables_racine(feuilles)
    champ = _declarations_du_bloc(feuilles, '[data-theme="dark"] .form-control')
    indicatif = _declarations_du_bloc(
        feuilles, '[data-theme="dark"] .form-control::placeholder')

    assert indicatif, 'la regle du texte indicatif est introuvable'

    mesure = _contraste(_resoudre(indicatif['color'], racine),
                        _resoudre(champ['background'], racine))

    assert mesure >= 3.0, f'texte indicatif a {mesure:.2f}:1'


def test_aucune_couleur_de_ces_regles_ne_depend_d_une_variable_volee(feuilles):
    """LA PROTECTION CONTRE LA RECHUTE.

    Le contraste pourrait redevenir correct par accident, puis se recasser
    au prochain réglage de palette. Tant que ces deux règles écrivent leur
    couleur de texte en dur, elles ne peuvent plus être victimes du vol.
    """
    racine = _variables_racine(feuilles)
    volees = {v for v in racine if v in {'--orion-text', '--orion-muted'}}

    for selecteur in ('[data-theme="dark"] .form-control',
                      '[data-theme="dark"] .form-control::placeholder'):
        couleur = _declarations_du_bloc(feuilles, selecteur).get('color', '')
        for variable in volees:
            assert f'var({variable}' not in couleur.replace(' ', ''), (
                f'{selecteur} reprend {variable}, dont la valeur gagnante '
                'est celle du mode CLAIR')
