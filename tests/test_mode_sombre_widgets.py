# -*- coding: utf-8 -*-
"""Le mode sombre des widgets du tableau de bord.

RAPPORTÉ DEPUIS L'ÉCRAN : « problème mode sombre sur les widgets »
(30/12/2026). Mesuré sur capture : les cartes de widgets restaient
**blanches** sur une page sombre, pendant que la barre latérale, la barre
du haut et le fond suivaient correctement le thème.

LA CAUSE N'EST PAS CELLE QU'ON CROIT. `orion-neo.css` documente un vol de
variables : `:root` et `[data-theme="dark"]` ont la même spécificité, donc
une feuille chargée plus tard reprend la variable au thème sombre. Ici il
ne s'agit pas d'un vol mais d'une **absence** : `static/css/dashboard.css`
déclare sa PROPRE palette (`--dashboard-*`), que personne d'autre ne
définit — et elle n'avait aucun bloc sombre. Les widgets se peignaient donc
en clair quel que soit le thème.

CE QUE CE FICHIER GARDE, et pourquoi chaque point a sa raison :

1. Toute variable de la palette a une valeur sombre. Une seule oubliée
   suffit à rendre une carte blanche.
2. Le bloc sombre reste APRÈS `:root`. Même spécificité, donc seul l'ordre
   tranche : remonté au-dessus, il ne s'appliquerait jamais — et la règle
   aurait pourtant l'air juste à la lecture. C'est exactement le défaut
   décrit dans `orion-neo.css`, reproduit ici par mégarde si l'on réordonne
   le fichier.
3. Aucune teinte claire n'est réécrite en dur dans une règle. C'est par là
   que le thème fuyait même une fois la palette corrigée.
"""
import io
import os
import re

import pytest

FEUILLE = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    'static', 'css', 'dashboard.css')


def _sans_commentaires(css):
    return re.sub(r'/\*.*?\*/', '', css, flags=re.DOTALL)


def _blocs(css):
    """(sélecteurs, corps, position) pour chaque règle de premier niveau.

    Les sélecteurs sont rendus en LISTE découpée sur les virgules, et non
    en chaîne : chercher un sélecteur par sous-chaîne laisse `.form-control`
    capturer `.form-control::placeholder`, et le test reste alors vert sur
    le défaut — constaté par mutation sur un test voisin.
    """
    css = _sans_commentaires(css)
    trouves = []
    for correspondance in re.finditer(r'([^{}]+)\{([^{}]*)\}', css):
        selecteurs = [s.strip() for s in correspondance.group(1).split(',')]
        selecteurs = [s for s in selecteurs if s]
        trouves.append((selecteurs, correspondance.group(2),
                        correspondance.start()))
    return trouves


def _variables(corps):
    return {m.group(1): m.group(2).strip() for m in
            re.finditer(r'(--dashboard-[\w-]+)\s*:\s*([^;]+);', corps)}


@pytest.fixture(scope='module')
def css():
    return io.open(FEUILLE, encoding='utf-8').read()


def _bloc_unique(css, selecteur):
    """Le bloc dont la liste de sélecteurs est EXACTEMENT celle demandée."""
    trouves = [b for b in _blocs(css) if b[0] == [selecteur]]
    assert len(trouves) == 1, (
        'attendu un seul bloc « %s », trouve %d' % (selecteur, len(trouves)))
    return trouves[0]


# ── 1. La palette sombre existe, et elle est complete ───────────────────────

def test_chaque_variable_de_la_palette_a_une_valeur_sombre(css):
    """Une seule variable oubliee suffit a rendre une carte blanche.

    `--dashboard-surface` etait la plus visible, mais `--dashboard-text`
    aurait donne l'inverse : une carte sombre a texte sombre, illisible.
    """
    clair = _variables(_bloc_unique(css, ':root')[1])
    sombre = _variables(_bloc_unique(css, '[data-theme="dark"]')[1])

    assert clair, 'la palette claire a disparu'
    # Le rayon et les autres jetons non coloriels n'ont pas a changer.
    sans_couleur = {'--dashboard-radius'}
    manquantes = sorted(set(clair) - set(sombre) - sans_couleur)
    assert not manquantes, (
        'sans valeur sombre, ces variables restent claires : %s'
        % ', '.join(manquantes))


def test_la_palette_sombre_ne_recopie_aucune_valeur_claire(css):
    """Recopier une valeur claire dans le bloc sombre donne une regle qui a
    l'air faite, et qui ne fait rien."""
    clair = _variables(_bloc_unique(css, ':root')[1])
    sombre = _variables(_bloc_unique(css, '[data-theme="dark"]')[1])

    identiques = sorted(cle for cle, valeur in sombre.items()
                        if clair.get(cle) == valeur)
    assert not identiques, (
        'valeurs claires recopiees telles quelles en sombre : %s'
        % ', '.join(identiques))


# ── 2. L'ORDRE, qui est tout le piege ───────────────────────────────────────

def test_le_bloc_sombre_vient_apres_la_palette_claire(css):
    """LE TEST QUI COMPTE LE PLUS DANS CE FICHIER.

    `:root` et `[data-theme="dark"]` ont EXACTEMENT la meme specificite --
    pseudo-classe contre selecteur d'attribut, (0,1,0). Seul l'ordre de
    declaration tranche. Un bloc sombre remonte au-dessus de `:root` ne
    s'applique JAMAIS, et rien ne le signale : la regle est bien ecrite,
    bien orthographiee, et sans effet.

    C'est le defaut deja mesure dans `orion-design-system.css`, ou quinze
    variables du theme sombre sont reprises par des `:root` charges apres
    lui.
    """
    _, _, position_claire = _bloc_unique(css, ':root')
    _, _, position_sombre = _bloc_unique(css, '[data-theme="dark"]')

    assert position_claire < position_sombre, (
        'le bloc sombre passe AVANT `:root` : meme specificite, donc il ne '
        "s'applique plus")


def test_le_degrade_d_accueil_ne_depend_pas_de_l_encre_forte(css):
    """`--dashboard-primary` sert d'encre forte et s'eclaircit en sombre.

    Le bandeau d'accueil en faisait le depart de son degrade : laisse tel
    quel, il irait du blanc au noir. Il doit donc etre redonne a part.
    """
    blocs = [b for b in _blocs(css)
             if '[data-theme="dark"] .dashboard-welcome' in b[0]]
    assert blocs, 'le bandeau d-accueil n-a pas de variante sombre'
    assert 'linear-gradient' in blocs[0][1]
    assert 'var(--dashboard-primary)' not in blocs[0][1], (
        "le degrade sombre ne doit pas repartir de l'encre forte")


# ── 3. Plus aucune teinte claire ecrite en dur ──────────────────────────────

def test_aucune_teinte_claire_n_est_ecrite_en_dur_dans_une_regle(css):
    """Une couleur en dur ne suit aucun theme.

    Quatre filets `rgba(206,215,229,…)` et deux fonds
    `rgba(240,244,249,…)` restaient clairs meme une fois la palette
    corrigee : les separateurs d'en-tete, de pied et de liste se voyaient
    en blanc sur une carte sombre.
    """
    nu = _sans_commentaires(css)
    for teinte in ('rgba(206, 215, 229', 'rgba(240, 244, 249'):
        occurrences = [b for b in _blocs(nu) if teinte in b[1]
                       and b[0] != [':root']]
        assert not occurrences, (
            '%s est encore ecrite dans %s' % (teinte, occurrences[0][0]))


def test_les_fonds_pastel_en_ligne_sont_rattrapes_en_sombre(css):
    """Un style en ligne bat toute feuille : seul `!important` l'atteint.

    Environ quatre-vingt-dix fonds pastel sont ecrits dans l'attribut
    `style` de 34 gabarits de widgets. Sans ces regles, une pastille
    « #FEE2E2 » reste rose vif au milieu d'une carte sombre.
    """
    nu = _sans_commentaires(css)
    for teinte in ('#fee2e2', '#fef3c7', '#dcfce7', '#f0f4f9'):
        motif = '[style*="background:%s" i]' % teinte
        assert motif in nu, 'aucune reprise sombre pour %s' % teinte

    # Et UNIQUEMENT en sombre : en clair ces pastilles font partie du
    # dessin, et un `!important` global les effacerait partout.
    for selecteurs, corps, _ in _blocs(nu):
        if any('[style*=' in s for s in selecteurs):
            assert all(s.startswith('[data-theme="dark"]')
                       for s in selecteurs), selecteurs
            assert '!important' in corps


def test_les_reprises_pastel_ne_debordent_pas_hors_d_un_widget(css):
    """`[style*="background:#f8f9fa"]` est un selecteur tres large : porte
    sur toute la page, il repeindrait n'importe quel element dote d'un
    style en ligne. Il reste donc sous `.dashboard-widget`."""
    for selecteurs, _, _ in _blocs(_sans_commentaires(css)):
        for selecteur in selecteurs:
            if '[style*=' in selecteur:
                assert '.dashboard-widget ' in selecteur, selecteur
