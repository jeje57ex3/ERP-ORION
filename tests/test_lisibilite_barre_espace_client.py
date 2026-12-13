"""« Le nom du compte dans la barre latérale est illisible. » — 13/12/2026.

CE QUI S'EST PASSÉ

Le nom du client était rendu par `<div class="text-muted small">`. Et dans
**Bootstrap 5.3**, `text-muted` ne vaut plus le gris #6C757D qu'on lui
connaît : elle vaut

    .text-muted { color: var(--bs-secondary-color) !important }

soit `rgba(33, 37, 41, 0.75)` — **presque noir**, parce qu'elle est pensée
pour une page claire. Posée sur le `#0F172A` de la barre latérale, elle
mesurait **1,11:1**, pour un seuil de 4,5:1.

C'est le même défaut que sur le lien « Espace client » de Sparkling Peace,
sous une autre forme : là-bas une règle maison supposait le fond clair, ici
c'est un utilitaire de Bootstrap qui le suppose. Dans les deux cas le fond
est presque noir.

LE PIÈGE DU « !important »

Tant que l'élément garde la classe `text-muted`, **aucune règle ordinaire
ne peut la corriger**, même beaucoup plus spécifique : Bootstrap écrit
`!important`. Une correction écrite comme
`.cp-sidebar .text-muted { color: #94A3B8 }` paraîtrait juste et ne
s'appliquerait jamais. Il faut retirer la classe, pas surenchérir.

UN SECOND DÉFAUT, MESURÉ EN PASSANT

Le lien « Déconnexion » portait `text-danger`, soit #DC3545 : **3,94:1**,
sous le seuil lui aussi. Et son `!important` empêchait
`.cp-nav-link:hover` d'agir, donc le lien ne réagissait pas au survol.

CE QUE CES TESTS SURVEILLENT

Deux choses, dont la seconde compte le plus :

  1. que les couleurs posées par la feuille de la page tiennent le seuil
     sur le fond réel de la barre ;

  2. qu'**aucun utilitaire de couleur Bootstrap pensé pour fond clair** ne
     revienne dans cette barre. C'est l'invariant durable : la barre est
     sombre, la page qui l'entoure est claire, et les classes utilitaires
     ne distinguent pas les deux. Une classe inconnue du tableau ci-dessous
     fait échouer le test plutôt que de passer en silence.
"""
import re
from pathlib import Path

import pytest
from django.conf import settings


CONTRASTE_TEXTE = 4.5

#: LES COULEURS DE BOOTSTRAP 5.3.3, RELEVÉES DANS LA FEUILLE PUBLIÉE le
#: 13/12/2026 (cdn.jsdelivr.net/npm/bootstrap@5.3.3), et non estimées. Elles
#: sont recopiées ici parce qu'un test ne doit pas dépendre du réseau ; le
#: jour où la version du gabarit change, c'est ce tableau qu'il faut relire.
#:
#: Ce sont les valeurs du thème CLAIR. Le gabarit ne pose pas
#: « data-bs-theme », donc c'est bien celui-là qui s'applique — un test le
#: vérifie plus bas, sans quoi tout ce tableau serait faux.
UTILITAIRES_BOOTSTRAP = {
    'text-muted':          'rgba(33, 37, 41, 0.75)',
    'text-body-secondary': 'rgba(33, 37, 41, 0.75)',
    'text-body-tertiary':  'rgba(33, 37, 41, 0.5)',
    'text-body':           'rgb(33, 37, 41)',
    'text-dark':           'rgb(33, 37, 41)',
    'text-black':          'rgb(0, 0, 0)',
    'text-secondary':      'rgb(108, 117, 125)',
    'text-primary':        'rgb(13, 110, 253)',
    'text-success':        'rgb(25, 135, 84)',
    'text-danger':         'rgb(220, 53, 69)',
    'text-info':           'rgb(13, 202, 240)',
    'text-warning':        'rgb(255, 193, 7)',
    'text-light':          'rgb(248, 249, 250)',
    'text-white':          'rgb(255, 255, 255)',
}


@pytest.fixture(scope='module')
def gabarit():
    chemin = (Path(settings.BASE_DIR) / 'templates' / 'client_portal'
              / 'base_client_portal.html')
    assert chemin.exists(), f'gabarit introuvable : {chemin}'
    return chemin.read_text(encoding='utf-8')


# ── Lecture du gabarit ────────────────────────────────────────────────────

def _feuille_en_ligne(gabarit):
    trouve = re.search(r'<style>(.*?)</style>', gabarit, flags=re.S)
    assert trouve, 'aucun bloc <style> dans le gabarit'
    return re.sub(r'/\*.*?\*/', '', trouve.group(1), flags=re.S)


def _barre_laterale(gabarit):
    """Le balisage de `<nav class="cp-sidebar …">` jusqu'à son `</nav>`.

    On borne au `</nav>` de FERMETURE en suivant l'imbrication : la barre
    ne contient pas d'autre `<nav>` aujourd'hui, mais s'en remettre au
    premier `</nav>` rencontré rendrait le test faux le jour où elle en
    contiendrait un.
    """
    debut = gabarit.find('<nav class="cp-sidebar')
    assert debut != -1, 'la barre laterale a disparu du gabarit'
    profondeur, i = 0, debut
    for trouve in re.finditer(r'<(/?)nav\b', gabarit[debut:]):
        profondeur += -1 if trouve.group(1) else 1
        if profondeur == 0:
            i = debut + trouve.end()
            break
    assert i > debut, 'la barre laterale n est pas refermee'
    return gabarit[debut:i]


def _valeur_de_variable(feuille, nom):
    trouve = re.search(re.escape(nom) + r'\s*:\s*([^;}]+)', feuille)
    return trouve.group(1).strip() if trouve else None


def _couleur_de_regle(feuille, selecteur):
    """La couleur du dernier bloc dont le sélecteur est exactement celui-là."""
    valeur = None
    for prelude, corps in re.findall(r'([^{}]+)\{([^{}]*)\}', feuille):
        if prelude.strip() != selecteur:
            continue
        trouve = re.search(r'(?:^|;)\s*color\s*:\s*([^;!]+)', corps)
        if trouve:
            valeur = trouve.group(1).strip()
    return valeur


def _classes_utilisees(balisage):
    classes = set()
    for attribut in re.findall(r'class="([^"]*)"', balisage):
        # Les blocs de gabarit (`{% block … %}`) injectent des classes de
        # navigation, pas des couleurs : on garde les mots simples.
        for mot in re.findall(r'[\w-]+', re.sub(r'\{%.*?%\}', ' ', attribut)):
            classes.add(mot)
    return classes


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
    return ([float(trouve.group(i)) for i in (1, 2, 3)],
            float(trouve.group(4)) if trouve.group(4) else 1.0)


def _luminance(canaux):
    c = [x / 255 for x in canaux]
    c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4
         for x in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def _contraste(couleur, fond):
    """Le contraste réel, la transparence aplatie sur le fond.

    Sans cet aplatissement, `rgba(33, 37, 41, 0.75)` serait jugée sur sa
    couleur nominale et non sur ce que l'œil voit.
    """
    dessus, alpha = _canaux(couleur)
    dessous, _ = _canaux(fond)
    melange = [alpha * dessus[i] + (1 - alpha) * dessous[i] for i in range(3)]
    la, lb = _luminance(melange), _luminance(dessous)
    haut, bas = max(la, lb), min(la, lb)
    return (haut + 0.05) / (bas + 0.05)


# ── Les tests ─────────────────────────────────────────────────────────────

def test_le_gabarit_se_lit_bien(gabarit):
    """Garde-fou : sans fond ni barre lus, tous les tests passeraient."""
    feuille = _feuille_en_ligne(gabarit)
    barre = _barre_laterale(gabarit)

    assert _valeur_de_variable(feuille, '--cp-primary'), 'fond introuvable'
    assert 'cp-nav-link' in barre, 'la barre lue ne contient pas le menu'
    assert len(_classes_utilisees(barre)) >= 5, 'balisage de barre trop court'


def test_le_theme_clair_de_bootstrap_est_bien_celui_qui_s_applique(gabarit):
    """SANS QUOI LE TABLEAU DE COULEURS CI-DESSUS EST FAUX.

    Bootstrap 5.3 publie deux jeux de valeurs : `text-muted` vaut
    `rgba(33, 37, 41, .75)` en clair et `rgba(222, 226, 230, .75)` en
    sombre — le second serait parfaitement lisible sur cette barre. Le
    gabarit ne demande pas le thème sombre ; s'il le demandait un jour, ces
    mesures ne voudraient plus rien dire et il faudrait tout reprendre.
    """
    entete = gabarit[:gabarit.find('<body')]

    assert 'data-bs-theme' not in entete, (
        'le gabarit pose « data-bs-theme » : les valeurs de '
        'UTILITAIRES_BOOTSTRAP sont a relire avant de se fier a ces tests')


def test_le_nom_du_compte_est_lisible(gabarit):
    """LE DÉFAUT SIGNALÉ : 1,11:1, du presque-noir sur du presque-noir."""
    feuille = _feuille_en_ligne(gabarit)
    fond = _valeur_de_variable(feuille, '--cp-primary')
    couleur = _couleur_de_regle(feuille, '.cp-identite')

    assert couleur is not None, (
        'plus aucune regle « .cp-identite » : le nom du compte retombe sur '
        'la couleur heritee de la page, pensee pour un fond clair')
    mesure = _contraste(couleur, fond)
    assert mesure >= CONTRASTE_TEXTE, (
        f'le nom du compte est en {couleur} sur le fond {fond} : contraste '
        f'{mesure:.2f}:1, en dessous de {CONTRASTE_TEXTE}:1')


def test_la_barre_n_emprunte_aucune_couleur_pensee_pour_fond_clair(gabarit):
    """L'INVARIANT DURABLE, et celui qui aurait évité les deux défauts.

    La barre est sombre, la page qui l'entoure est claire. Les utilitaires
    de couleur de Bootstrap ne distinguent pas les deux : ils sont réglés
    pour la page. Les poser ici, c'est écrire sombre sur sombre — et leur
    `!important` interdit ensuite toute correction locale.
    """
    feuille = _feuille_en_ligne(gabarit)
    fond = _valeur_de_variable(feuille, '--cp-primary')
    classes = _classes_utilisees(_barre_laterale(gabarit))

    inconnues = sorted(c for c in classes
                       if c.startswith('text-')
                       and c not in UTILITAIRES_BOOTSTRAP
                       and not re.fullmatch(
                           r'text-(start|end|center|nowrap|wrap|truncate|'
                           r'uppercase|lowercase|capitalize|decoration-\w+|'
                           r'break|opacity-\d+|sm|md|lg|xl|xxl)', c))
    assert not inconnues, (
        f'classes de couleur inconnues du tableau : {inconnues}. Relevez '
        'leur valeur dans la feuille de Bootstrap et ajoutez-les a '
        'UTILITAIRES_BOOTSTRAP, sinon ce test ne les mesure pas')

    fautives = []
    for classe in sorted(classes & set(UTILITAIRES_BOOTSTRAP)):
        mesure = _contraste(UTILITAIRES_BOOTSTRAP[classe], fond)
        if mesure < CONTRASTE_TEXTE:
            fautives.append(
                f'{classe} ({UTILITAIRES_BOOTSTRAP[classe]}) : '
                f'{mesure:.2f}:1')
    assert not fautives, (
        f'sur le fond {fond} de la barre laterale, ces utilitaires '
        f'Bootstrap sont sous le seuil : {fautives}. Leur « !important » '
        'rend toute correction locale sans effet : retirez la classe et '
        'donnez a l element une couleur de cette feuille')


def test_la_pastille_de_notifications_se_lit_sur_son_propre_fond(gabarit):
    """LE TROISIÈME CAS, QUE PERSONNE N'AVAIT SIGNALÉ.

    Elle portait `orion-badge warning text-dark`, et `orion-badge` vient de
    `orion-components.css` — une feuille que ce gabarit ne charge pas.
    Sans fond à elle, son `text-dark` (#212529) tombait sur le `#0F172A` de
    la barre : **1,16:1**.

    Ce test est à part parce que la pastille, elle, a bien un fond
    aujourd'hui : la mesurer contre celui de la barre serait faux. C'est
    aussi pourquoi `--cp-accent` doit rester lisible avec `--cp-primary` —
    les deux jetons se retrouvent sur la pastille d'initiales de la barre
    du haut.
    """
    feuille = _feuille_en_ligne(gabarit)
    barre = _barre_laterale(gabarit)
    classes = _classes_utilisees(barre)

    assert 'cp-badge' in classes, (
        'la pastille n utilise plus « cp-badge » : si elle est revenue a un '
        'utilitaire Bootstrap ou a « orion-badge », elle n a plus de fond '
        'dans ce gabarit')

    bloc = None
    for prelude, corps in re.findall(r'([^{}]+)\{([^{}]*)\}', feuille):
        if prelude.strip() == '.cp-badge':
            bloc = corps
    assert bloc is not None, 'plus de regle « .cp-badge » dans la feuille'

    fond = re.search(r'background\s*:\s*([^;]+)', bloc)
    couleur = re.search(r'(?:^|;)\s*color\s*:\s*([^;]+)', bloc)
    assert fond and couleur, 'la pastille n a plus de fond ou plus de texte'

    jetons = {'var(--cp-accent)': '--cp-accent',
              'var(--cp-primary)': '--cp-primary'}
    resolue = []
    for brut in (couleur.group(1).strip(), fond.group(1).strip()):
        nom = jetons.get(brut)
        resolue.append(_valeur_de_variable(feuille, nom) if nom else brut)

    mesure = _contraste(resolue[0], resolue[1])
    assert mesure >= CONTRASTE_TEXTE, (
        f'la pastille ecrit {resolue[0]} sur {resolue[1]} : contraste '
        f'{mesure:.2f}:1, en dessous de {CONTRASTE_TEXTE}:1')


def test_le_lien_de_deconnexion_se_lit_et_repond_au_survol(gabarit):
    """Le second défaut mesuré : #DC3545 donnait 3,94:1.

    Et son `!important` figeait la couleur, donc `.cp-nav-link:hover` ne
    s'appliquait pas : le lien ne réagissait pas au survol non plus.
    """
    feuille = _feuille_en_ligne(gabarit)
    fond = _valeur_de_variable(feuille, '--cp-primary')
    repos = _couleur_de_regle(feuille, '.cp-nav-link.cp-deconnexion')
    survol = _couleur_de_regle(feuille, '.cp-nav-link.cp-deconnexion:hover')

    assert repos is not None, 'le lien de deconnexion n a plus de couleur'
    assert survol is not None, (
        'le lien de deconnexion n a plus de couleur de survol : c etait '
        'precisement ce que le « !important » de text-danger empechait')
    mesure = _contraste(repos, fond)
    assert mesure >= CONTRASTE_TEXTE, (
        f'« Deconnexion » est en {repos} sur le fond {fond} : contraste '
        f'{mesure:.2f}:1, en dessous de {CONTRASTE_TEXTE}:1')
    assert _contraste(survol, fond) >= CONTRASTE_TEXTE, (
        f'au survol, « Deconnexion » passe a {survol} : '
        f'{_contraste(survol, fond):.2f}:1')
