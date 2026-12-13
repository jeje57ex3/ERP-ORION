"""« Le bouton traduction est sur l'onglet contact. » — Sparkling Peace.

CE QUI S'EST PASSÉ, SIGNALÉ LE 13/12/2026.

L'en-tête de la vitrine replie ses cinq liens dans un bouton de menu
en-dessous d'une certaine largeur. Ce seuil valait **860 px**, et le
commentaire qui l'accompagnait disait pourquoi : « cinq entrées et DEUX
BOUTONS ne tiennent plus sur une ligne ».

Depuis ce calibrage, **trois éléments** ont été ajoutés à l'en-tête —
chacun documenté comme un ajout ultérieur dans `header.html` : le bouton de
traduction, l'accès à l'espace client, et le bouton de menu lui-même.
Personne n'a recalculé le seuil.

Entre 861 et 1050 px, l'en-tête devait donc loger le logo, cinq liens, le
sélecteur de langue, l'accès client, la pastille de téléphone et le bouton
de devis sur UNE ligne. Et comme `.sp-entete__inner > * { min-width: 0 }`
autorise la navigation à rétrécir — une correction utile, posée contre le
débordement latéral — ce n'est plus la page qui glisse : c'est « Contact »
qui se fait écraser contre le bouton de traduction.

LE SYMPTÔME NE DÉSIGNAIT PAS SA CAUSE. Rien ne cloche dans le bouton de
traduction, ni dans son placement : il est bien après la navigation, dans
`.sp-entete__actions`. C'est le NOMBRE d'éléments de la rangée qui a changé
sans que le seuil suive.

CE QUE CES TESTS SURVEILLENT

Pas la valeur du seuil pour elle-même — elle pourra évoluer. Les deux
invariants qui, eux, ne doivent jamais casser :

  1. la navigation et le bouton de menu basculent ENSEMBLE. Les dissocier
     redonne le défaut d'origine de cet en-tête, documenté dans
     `header.html` : « sous 680 px la navigation était simplement cachée,
     sans rien à la place. Au téléphone, aucune page du site n'était
     atteignable depuis l'accueil » ;

  2. le bouton de devis ne disparaît pas AVANT que les liens ne se replient.
     Une fois les cinq liens dans le bouton de menu, la rangée est largement
     assez courte pour le garder — le masquer plus tôt ôterait l'appel à
     l'action de la page sur des écrans où il tient sans peine.
"""
import re
from pathlib import Path

import pytest
from django.conf import settings


#: En-dessous de cette largeur, les cinq liens ne tiennent plus à côté des
#: quatre éléments d'action. Mesuré sur l'en-tête tel qu'il est aujourd'hui.
LARGEUR_MINIMALE_DE_REPLI = 1050


@pytest.fixture(scope='module')
def feuille():
    chemin = (Path(settings.BASE_DIR) / 'static' / 'css' / 'sites'
              / 'sparkling-peace.css')
    assert chemin.exists(), f'feuille introuvable : {chemin}'
    return chemin.read_text(encoding='utf-8')


def _requetes_media(css):
    """Les blocs `@media (max-width: Npx)`, avec leur corps.

    On suit la profondeur des accolades plutôt que d'utiliser une
    expression régulière : le corps d'une requête média contient lui-même
    des blocs, et `[^}]*` s'arrêterait au premier d'entre eux.
    """
    css = re.sub(r'/\*.*?\*/', '', css, flags=re.S)
    blocs = []
    for debut in (m.start() for m in re.finditer(r'@media', css)):
        ouverture = css.find('{', debut)
        if ouverture == -1:
            continue
        prelude = css[debut:ouverture]
        largeur = re.search(r'max-width:\s*(\d+)px', prelude)
        if not largeur:
            continue
        profondeur, i = 1, ouverture + 1
        while i < len(css) and profondeur:
            if css[i] == '{':
                profondeur += 1
            elif css[i] == '}':
                profondeur -= 1
            i += 1
        blocs.append((int(largeur.group(1)), css[ouverture + 1:i - 1]))
    return blocs


def _seuil_contenant(blocs, motif):
    """La plus grande largeur dont le bloc contient cette règle."""
    largeurs = [largeur for largeur, corps in blocs
                if re.search(motif, corps)]
    return max(largeurs) if largeurs else None


def test_la_feuille_se_lit_bien(feuille):
    """Garde-fou du test : sans requêtes média lues, tout passerait."""
    blocs = _requetes_media(feuille)

    assert len(blocs) >= 3, f'seulement {len(blocs)} requetes media lues'


def test_le_menu_se_replie_avant_que_la_rangee_ne_s_entasse(feuille):
    """LE DÉFAUT MESURÉ : le seuil était resté à 860 px."""
    blocs = _requetes_media(feuille)
    seuil = _seuil_contenant(blocs, r'\.sp-burger\s*\{[^}]*display:\s*inline-flex')

    assert seuil is not None, 'aucune requete media ne montre le bouton de menu'
    assert seuil >= LARGEUR_MINIMALE_DE_REPLI, (
        f'les liens ne se replient qu a {seuil} px : entre {seuil} et '
        f'{LARGEUR_MINIMALE_DE_REPLI} px, la rangee s entasse et le bouton '
        'de traduction mord sur « Contact »')


def test_la_navigation_et_le_bouton_de_menu_basculent_ensemble(feuille):
    """L'INVARIANT LE PLUS IMPORTANT DES DEUX.

    Les dissocier redonne le défaut d'origine de cet en-tête : une
    navigation cachée sans rien à la place, donc un site dont aucune page
    n'est atteignable depuis l'accueil.
    """
    blocs = _requetes_media(feuille)
    cache_la_nav = _seuil_contenant(
        blocs, r'\.sp-nav\s*\{[^}]*display:\s*none')
    montre_le_bouton = _seuil_contenant(
        blocs, r'\.sp-burger\s*\{[^}]*display:\s*inline-flex')

    assert cache_la_nav == montre_le_bouton, (
        f'la navigation disparait a {cache_la_nav} px et le bouton de menu '
        f'apparait a {montre_le_bouton} px : entre les deux, le visiteur n a '
        'NI menu NI bouton pour l ouvrir')


def test_le_bouton_de_devis_survit_tant_que_les_liens_sont_la(feuille):
    """Le masquer avant le repli ôterait l'appel à l'action pour rien.

    Une fois les cinq liens dans le bouton de menu, la rangée est assez
    courte pour garder son bouton de devis. C'est pourquoi les deux seuils
    sont distincts et non remontés ensemble.
    """
    blocs = _requetes_media(feuille)
    repli = _seuil_contenant(
        blocs, r'\.sp-burger\s*\{[^}]*display:\s*inline-flex')
    masque_le_devis = _seuil_contenant(
        blocs, r'\.sp-entete__actions\s+\.sp-btn\s*\{[^}]*display:\s*none')

    assert masque_le_devis is not None, (
        'la regle qui masque le bouton de devis est introuvable')
    assert masque_le_devis < repli, (
        f'le bouton de devis disparait des {masque_le_devis} px alors que '
        f'les liens ne se replient qu a {repli} px : il s evanouit sur des '
        'ecrans ou il tient sans peine')
