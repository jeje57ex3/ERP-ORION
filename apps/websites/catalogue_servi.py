# -*- coding: utf-8 -*-
"""apps/websites/catalogue_servi.py — Rendre au site le catalogue tenu dans l'ERP.

LE POINT D'INJECTION EST LE FICHIER QUE LE SITE CHARGE DEJA

« index.html » du site contient, sans que nous l'ayons ecrit :

    <script src="scripts/data/products.js"></script>

et « app.js » lit `window.SIEcleData.products` des sa troisieme ligne. Il
suffit donc de servir CE chemin depuis la base au lieu du disque : le site
affiche alors le catalogue de l'ERP sans qu'une seule ligne de son
JavaScript change, et son apparence reste identique au pixel.

L'autre voie -- reecrire « app.js » pour qu'il appelle l'API en JSON --
aurait demande de modifier un fichier livre par un tiers, de gerer un
catalogue qui arrive apres le premier rendu, et d'afficher quelque chose
pendant l'attente. Pour le meme resultat visible.

LE REPLI SUR LE FICHIER DU DISQUE EST LA GARDE PRINCIPALE

Si l'ERP n'a aucun produit publie pour ce site, on ne rend RIEN et le
fichier livre est servi comme avant. Rendre un tableau vide serait pire
qu'une panne : la boutique s'afficherait, intacte et sans un seul article,
et rien dans la page ne dirait pourquoi. Le jour ou l'import n'a pas
encore ete lance, ou ou quelqu'un depublie tout le catalogue par erreur,
le site continue de vendre ce qu'il affichait la veille.

LE JAVASCRIPT EST GENERE PAR `json.dumps`, PAS PAR DES CONCATENATIONS

Un nom d'article contient des apostrophes, des accents, parfois un
guillemet. Construire le fichier a la main produirait tot ou tard un
script que le navigateur refuse de lire -- et une boutique entierement
blanche, puisque « app.js » s'arrete a sa troisieme ligne si
`window.SIEcleData.products` n'existe pas. `json.dumps` echappe tout, et
`</` est neutralise ci-dessous pour qu'un nom d'article ne puisse pas
fermer la balise <script> qui le contient.
"""
import json

#: Le chemin, dans le site, que ce module prend en charge.
CHEMIN_SERVI = 'scripts/data/products.js'


def _etiquette_de_prix(prix):
    """Le prix tel que le site l'ecrit : « 39,90 € », ou « 140 € » si rond.

    Repris du fichier livre, ou les deux formes coexistent. Afficher
    « 140,00 € » la ou le site ecrivait « 140 € » serait un changement
    visible, et il n'a pas ete demande.
    """
    centimes = int(round(float(prix) * 100))
    if centimes % 100 == 0:
        return f'{centimes // 100} €'
    return f'{centimes // 100},{centimes % 100:02d} €'


def _image_du_produit(produit):
    """L'adresse de l'image principale, et la galerie, pour ce produit.

    L'ORDRE EST : image televersee dans l'ERP d'abord, chemin du dossier
    livre ensuite. Dans ce sens, sinon une image remplacee depuis l'ecran
    produit ne s'afficherait jamais, et personne ne saurait dire pourquoi.

    Les deux adresses cohabitent sans conflit : celle de l'ERP commence
    par « /media/ », donc par une barre, et le navigateur la resout depuis
    la racine du domaine ; celle du dossier livre est relative et se
    resout depuis le site. Le site sert les deux.
    """
    televersees = [i.image.url for i in produit.images.all() if i.image]
    if televersees:
        return televersees[0], televersees

    galerie = [c for c in (produit.galerie_livree or []) if c]
    return (produit.image_livree or ''), galerie


def articles_du_site(site):
    """Les articles de ce site, dans la forme que « app.js » attend.

    Les quatorze clefs sont celles que les scripts du site lisent, et
    elles ont ete relevees dans ces scripts une par une -- pas devinees
    d'apres le fichier livre. Une clef manquante ne provoque pas d'erreur
    en JavaScript : elle vaut `undefined`, et l'article s'affiche avec un
    trou a la place du prix ou de la taille.
    """
    from .models import StoreProduct

    produits = (StoreProduct.objects
                .filter(website=site)
                .exclude(status='draft')
                .select_related('category')
                .prefetch_related('images')
                .order_by('display_order', 'name'))

    articles = []
    for produit in produits:
        image, galerie = _image_du_produit(produit)
        nom_categorie = produit.category.name if produit.category else ''
        # `technical_details` est un champ JSON que l'ecran produit laisse
        # modifier : son contenu n'est garanti par rien. Depaqueter chaque
        # element en deux variables ferait tomber TOUT le catalogue sur une
        # seule ligne mal saisie -- et la boutique avec, puisque sans
        # `products` le script du site s'arrete a sa troisieme ligne.
        details = {}
        for paire in (produit.technical_details or []):
            if (isinstance(paire, (list, tuple)) and len(paire) == 2
                    and isinstance(paire[0], str)):
                details[paire[0]] = paire[1]
        articles.append({
            'name':       produit.name,
            'sizes':      list(produit.available_sizes or []),
            'category':   nom_categorie,
            # `group` et `category` portent la meme valeur dans le fichier
            # livre, et les scripts lisent tantot l'un tantot l'autre.
            'group':      nom_categorie,
            'price':      float(produit.price),
            'priceLabel': _etiquette_de_prix(produit.price),
            'technique':  details.get("Technique d'impression", '—'),
            'colorCount': _entier_ou_rien(details.get('Nombre de couleurs')),
            # « suspended » est ce qui empeche l'ajout au panier cote site.
            # Il doit donc suivre le statut de l'ERP : un article archive
            # reste visible mais ne s'achete plus.
            'suspended':  produit.status != 'published',
            'id':         produit.sku or str(produit.pk),
            'image':      image,
            'badge':      produit.badge,
            'stock':      produit.stock_quantity,
            'gallery':    galerie,
            # AJOUTE PAR L'ERP, et absent du fichier livre : le slug est ce
            # que l'API de paiement attend pour retrouver l'article. Sans
            # lui, le panier ne pourrait nommer que des libelles, et deux
            # articles homonymes seraient indiscernables au moment d'encaisser.
            'slug':       produit.slug,
        })
    return articles


def _entier_ou_rien(valeur):
    """Un entier, ou None. Le site teste `colorCount` comme un booleen.

    None et non zero : « 0 couleur » s'afficherait, alors que None fait
    disparaitre la mention -- ce que le fichier livre obtient deja en
    ecrivant `null` sur les articles qui n'impriment rien.
    """
    try:
        return int(valeur)
    except (TypeError, ValueError):
        return None


def catalogue_en_javascript(site):
    """Le contenu de « products.js » pour ce site, ou None.

    None quand l'ERP n'a rien a servir : l'appelant sert alors le fichier
    du dossier livre. Voir l'en-tete du module -- c'est la garde qui evite
    une boutique vide.
    """
    articles = articles_du_site(site)
    if not articles:
        return None

    # ─── CE QUI OUVRE LA CAISSE ──────────────────────────────────────────
    #
    # Le script du site n'affiche un bouton « Payer » que si cet objet est
    # présent ET que `paiement` vaut vrai. Il n'est écrit que par ce
    # module : servi depuis son propre dossier de fichiers, le site ne le
    # reçoit pas et conserve son parcours de démonstration.
    #
    # C'est la seule façon correcte de dégrader. Un site qui afficherait
    # « Payer » sans boutique derrière enverrait son client vers une
    # adresse qui refuse, ou pire, encaisserait sans qu'aucune commande ne
    # soit enregistrée — ce que l'ancien code de l'API faisait déjà.
    #
    # LA CLÉ SECRÈTE NE SORT JAMAIS D'ICI. Seule l'information
    # « la caisse est ouverte » est publiée ; le site n'a pas besoin d'en
    # savoir plus, puisque c'est le serveur qui crée la session Stripe.
    from apps.ecommerce.reglages_boutique import cles_stripe
    cles = cles_stripe(site)
    boutique = {
        'slug': site.slug,
        'paiement': bool(cles['secret'] and cles['actif']),
        'mode': cles['mode'],
    }

    corps = json.dumps(articles, ensure_ascii=False, indent=2)
    # `</script>` ecrit dans un nom d'article fermerait la balise qui
    # contient ce fichier. Le fichier est servi comme ressource et non
    # inline, donc le danger est theorique ici -- mais il cesserait de
    # l'etre le jour ou quelqu'un collerait ce meme corps dans une page.
    corps = corps.replace('</', '<\\/')
    entete = json.dumps(boutique, ensure_ascii=False).replace('</', '<\\/')
    return (
        '/* Catalogue servi par Orion ERP — ne pas modifier a la main. */\n'
        'window.SIEcleData = window.SIEcleData || {};\n'
        f'window.SIEcleData.boutique = {entete};\n'
        f'window.SIEcleData.products =\n{corps};\n'
    )
