# -*- coding: utf-8 -*-
"""Le plan 3D : poser son matériel sur les murs, et en sortir un devis.

CE QUE CETTE PAGE REMPLACE. Le configurateur demandait « cochez les
équipements souhaités » puis comptait UNE unité par case cochée, quelle que
soit la réalité : douze prises et une prise donnaient le même chiffre. Le
plan pose les objets un par un, donc il COMPTE — et c'est ce comptage, bien
plus que l'effet visuel, qui change le pré-devis.

POURQUOI PAS DE WEBGL. Une pièce est une boîte, et un appareillage est une
plaque posée à plat sur une face. Les transformations 3D de CSS font
exactement cela, et elles apportent trois choses qu'une scène WebGL aurait
rendues coûteuses :

  1. LE CLIC. Le navigateur applique lui-même la transformation inverse :
     `offsetX`/`offsetY` d'un clic sur un mur pivoté arrivent déjà dans le
     repère du mur. En WebGL il aurait fallu lancer un rayon.
  2. LA LISIBILITÉ. Les objets sont des éléments du document : ils héritent
     des polices, se lisent par un lecteur d'écran, s'impriment.
  3. LA VÉRIFICATION. Une capture d'écran sans carte graphique rend une
     scène WebGL noire ; ici elle rend la pièce.

Le prix de ce choix est assumé : pas d'ombres portées calculées, pas de
caméra libre. On tourne autour de la pièce et on la regarde de dessus, ce
qui est ce qu'un plan demande.

L'ÉCHELLE EST RÉELLE, AVEC UN PLANCHER. Les pièces sont en millimètres, les
matériels aussi (`ElecProduct.width_mm`), et une borne de recharge fait donc
bien cinq fois une prise plutôt que la même vignette. Le dessin s'arrête
cependant de rétrécir à 18 pixels : en deçà, un appareillage de 80 mm sur un
mur de 5 m est invisible et surtout impossible à viser pour le retirer. Le
plancher est posé dans la feuille de style, pas ici, et il ne touche que les
plus petits articles.
"""
import json

from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_POST

from .electricite_wizard_views import (
    GAMMES_CHOICES, ROOM_CHOICES, _get_electricite_site, _wizard_context,
)
from .models_catalogue_elec import SUPPORTS

# Les dimensions intérieures, en millimètres : largeur, profondeur, hauteur
# sous plafond. Des valeurs de logement courant, que le visiteur retrouve
# chez lui — une pièce de 3 m sur 3 m pour tout ferait un plan abstrait.
DIMENSIONS_DES_PIECES = {
    'salon':          (5000, 4000, 2500),
    'cuisine':        (3500, 3000, 2500),
    'chambre':        (4000, 3500, 2500),
    'salle_de_bain':  (2500, 2000, 2500),
    'garage':         (6000, 3000, 2500),
    'terrasse':       (4000, 3000, 2600),
    'jardin':         (6000, 5000, 2600),
    'local_technique': (2500, 2000, 2400),
}

# Les quatre murs, dans le sens horaire vu de dessus. Le libellé sert à
# l'utilisateur ; la clé voyage jusqu'au devis, donc elle ne se traduit pas.
MURS = [
    ('nord', 'Mur du fond'),
    ('est', 'Mur de droite'),
    ('sud', 'Mur de face'),
    ('ouest', 'Mur de gauche'),
]

SURFACES_POSABLES = dict(SUPPORTS)

# Un plan plus grand que cela ne vient pas d'un visiteur mais d'un script :
# on refuse avant de parcourir la liste, pas pendant.
MAX_OBJETS_POSES = 400


def _catalogue(site):
    """Le catalogue de l'entreprise du site, finitions comprises.

    BORNÉ À L'ENTREPRISE DU SITE, et pas à une entreprise reçue du
    navigateur : cette page est publique. Le catalogue d'un électricien ne
    doit pas pouvoir s'afficher sur le site d'un autre parce qu'on a changé
    un paramètre d'URL.
    """
    from .models_catalogue_elec import ElecProduct

    produits = (ElecProduct.objects
                .filter(company=site.company, is_active=True)
                .prefetch_related('finishes'))

    def url_de(fichier):
        """L'adresse d'une image, ou rien — jamais une exception.

        `ImageField.url` LÈVE `ValueError` QUAND LE CHAMP EST VIDE, au lieu
        de rendre une chaîne vide. Sur une page publique, un seul produit
        sans photo aurait donc rendu un 500 pour tout le catalogue. Le
        `bool()` est ce qui empêche cela, et il n'est pas superflu.
        """
        return fichier.url if fichier else ''

    familles = {}
    for produit in produits:
        finitions = list(produit.finishes.all())
        if not finitions:
            # Un matériel sans finition ne peut pas se dessiner : il serait
            # pose en gris sur le mur et le visiteur croirait a une panne.
            continue
        familles.setdefault(produit.get_category_display(), []).append({
            'id': produit.pk,
            'slug': produit.slug,
            'nom': produit.name,
            'marque': produit.brand,
            'reference': produit.reference,
            'description': produit.description,
            # L'IMAGE EST LA PREMIÈRE CHOSE QUE LE SCRIPT REGARDE ; l'icône
            # ne sert que si elle manque, et le dessin si les deux manquent.
            'image': url_de(produit.image),
            'icone': produit.icon,
            'support': produit.mounting,
            'support_libelle': SURFACES_POSABLES.get(produit.mounting, ''),
            'largeur_mm': produit.width_mm,
            'hauteur_mm': produit.height_mm,
            'hauteur_de_pose_mm': produit.hauteur_de_pose_mm,
            'prix_ht': float(produit.unit_price_ht),
            'finitions': [{
                'id': f.pk,
                'nom': f.name,
                'plaque': f.color_hex,
                'mecanisme': f.accent_hex,
                # L'image propre à la finition ; à défaut celle du produit,
                # choisie ici plutôt que dans le navigateur pour que le
                # script n'ait jamais qu'une seule adresse à consulter.
                'image': url_de(f.image) or url_de(produit.image),
                'supplement_ht': float(f.price_supplement_ht),
                'defaut': f.is_default,
            } for f in finitions],
        })
    return familles


def contexte_du_plan(site):
    """Tout ce que le composant « plan3d_atelier.html » attend.

    EXTRAIT DE LA VUE PARCE QUE L'ACCUEIL S'EN SERT AUSSI. Le plan est la
    pièce maîtresse du site : il est rendu sur sa page dédiée ET sur la
    page d'accueil. Deux constructions de contexte auraient fini par
    diverger — l'accueil proposant un matériel que la page dédiée ignore,
    ou l'inverse — sans qu'aucun test ne les compare.
    """
    familles = _catalogue(site)
    return {
        'familles': familles,
        # `familles` sert DEUX FOIS : le gabarit en tire la colonne de
        # gauche, et `json_script` le redonne au script. Une seule
        # construction, donc la colonne ne peut pas proposer un matériel que
        # la pièce ne saurait pas dessiner — ce qui serait arrivé avec deux
        # sérialisations écrites séparément.
        #
        # `json_script` prend l'OBJET et l'échappe lui-même (`<` et `&`
        # compris) : lui passer une chaîne déjà sérialisée produirait une
        # chaîne JSON contenant du JSON, que le script lirait comme du texte.
        'pieces': {
            cle: {'libelle': str(libelle),
                  'largeur_mm': DIMENSIONS_DES_PIECES[cle][0],
                  'profondeur_mm': DIMENSIONS_DES_PIECES[cle][1],
                  'hauteur_mm': DIMENSIONS_DES_PIECES[cle][2]}
            for cle, libelle in ROOM_CHOICES if cle in DIMENSIONS_DES_PIECES
        },
        'murs': MURS,
        'room_choices': [(c, l) for c, l in ROOM_CHOICES
                         if c in DIMENSIONS_DES_PIECES],
        'gammes_choices': GAMMES_CHOICES,
        'catalogue_vide': not familles,
    }


@ensure_csrf_cookie
def plan3d(request, site_slug):
    """L'écran : la photographie du mur en pleine page.

    `ensure_csrf_cookie` N'EST PAS DÉCORATIF. Cette page ne contient aucun
    `<form>`, donc Django n'a aucune raison de poser le témoin `csrftoken` ;
    sans ce décorateur, l'envoi du plan partirait sans jeton et repartirait
    en 403 — une page qui marche à l'œil et refuse au dernier clic.
    """
    site = _get_electricite_site(site_slug)
    ctx = _wizard_context(site)
    ctx.update(contexte_du_plan(site))
    ctx.update({
        'page_title': 'Configurateur',
        'page_courante': 'plan3d',
        # LE PLEIN ÉCRAN NE VAUT QUE SUR CETTE PAGE. Le même composant est
        # inclus par l'accueil, où une section de 100 vh avalerait toute la
        # page d'accueil et masquerait ce qui la suit.
        'plein_ecran': True,
    })
    return render(request, 'websites/public/electricite/plan3d.html', ctx)


def _plan_recu(charge_utile, site):
    """Relit le plan envoyé par le navigateur, et n'en garde que le sûr.

    RIEN DE CE QUI ARRIVE ICI N'EST CRU. Le prix n'est PAS relu du message :
    il est repris du catalogue en base à partir de l'identifiant. Sinon un
    visiteur poserait une borne de recharge à un euro, et le pré-devis — qui
    part dans l'ERP et devient une ligne de devis — porterait son chiffre.
    """
    from .models_catalogue_elec import ElecProduct, ElecProductFinish

    objets = charge_utile.get('objets') or []
    if not isinstance(objets, list) or len(objets) > MAX_OBJETS_POSES:
        return None, 'Plan illisible ou trop volumineux.'

    produits = {p.pk: p for p in ElecProduct.objects.filter(
        company=site.company, is_active=True)}
    finitions = {f.pk: f for f in ElecProductFinish.objects.filter(
        product__company=site.company)}

    retenus = []
    for objet in objets:
        try:
            produit = produits.get(int(objet.get('produit')))
            finition = finitions.get(int(objet.get('finition')))
        except (TypeError, ValueError):
            continue
        # La finition doit appartenir AU produit pose : un identifiant pris
        # ailleurs dans le catalogue donnerait un supplement sans rapport.
        if produit is None or finition is None or finition.product_id != produit.pk:
            continue
        piece = objet.get('piece')
        if piece not in DIMENSIONS_DES_PIECES:
            continue
        retenus.append({
            'produit': produit.pk,
            'produit_nom': produit.name,
            'categorie': produit.category,
            'finition': finition.pk,
            'finition_nom': finition.name,
            'piece': piece,
            'surface': str(objet.get('surface') or '')[:16],
            'x_pct': max(0.0, min(100.0, float(objet.get('x_pct') or 0))),
            'y_pct': max(0.0, min(100.0, float(objet.get('y_pct') or 0))),
            'prix_ht': float(produit.unit_price_ht
                             + finition.price_supplement_ht),
        })

    if not retenus:
        return None, 'Aucun matériel posé : ajoutez au moins un élément.'
    return retenus, ''


@require_POST
def plan3d_vers_le_devis(request, site_slug):
    """Range le plan dans la session, puis entre dans le configurateur.

    POURQUOI LA SESSION ET NON UN ENREGISTREMENT. Le visiteur n'a pas encore
    donné son nom : créer une demande ici remplirait l'ERP de plans anonymes
    abandonnés. Le plan devient une donnée en base au moment où il devient
    une demande, à l'étape du contact — pas avant.
    """
    site = _get_electricite_site(site_slug)

    try:
        charge_utile = json.loads(request.body.decode('utf-8') or '{}')
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({'ok': False, 'erreur': 'Plan illisible.'},
                            status=400)

    objets, erreur = _plan_recu(charge_utile, site)
    if objets is None:
        return JsonResponse({'ok': False, 'erreur': erreur}, status=400)

    gamme = charge_utile.get('gamme')
    if gamme not in dict(GAMMES_CHOICES):
        gamme = 'standard'

    # On alimente AUSSI `rooms` et `equipments`, que le reste du
    # configurateur lit déjà. Le plan est la source ; ces deux clés en sont
    # la traduction dans le vocabulaire des étapes suivantes, qui n'ont pas
    # à savoir qu'un plan existe.
    pieces = {}
    for objet in objets:
        pieces[objet['piece']] = pieces.get(objet['piece'], 0) + 1
    categories = sorted({o['categorie'] for o in objets})

    answers = request.session.get('elec_answers', {}) or {}
    answers['plan_3d'] = {'objets': objets}
    answers['rooms'] = {cle: str(1 if cle in pieces else 0)
                        for cle, _l in ROOM_CHOICES}
    answers['equipments'] = categories
    answers['comments'] = charge_utile.get('commentaire', '')[:2000]

    request.session['elec_answers'] = answers
    request.session['elec_request_type'] = 'travaux'
    request.session['elec_quality_level'] = gamme
    request.session['elec_building_type'] = (
        request.session.get('elec_building_type') or 'house')

    # `reverse` et non un chemin écrit à la main : les URLs publiques sont
    # montées sous un préfixe (« sites/ » aujourd'hui) depuis erp_btp/urls.py.
    # Un chemin en dur survivrait à un déplacement du montage sans cesser de
    # pointer là où plus rien ne répond.
    return JsonResponse({
        'ok': True,
        'suite': reverse('public_websites:electricite_wizard_step3',
                         kwargs={'site_slug': site_slug}),
        'objets': len(objets),
    })


def plan3d_reprendre(request, site_slug):
    """Revenir au plan depuis le configurateur, sans l'avoir perdu.

    L'appel à `_get_electricite_site` ne sert pas à obtenir le site mais à
    REFUSER une adresse qui n'en désigne aucun : le helper lève lui-même un
    404, donc tester son retour serait du code mort.
    """
    _get_electricite_site(site_slug)
    return redirect('public_websites:electricite_plan3d', site_slug=site_slug)
