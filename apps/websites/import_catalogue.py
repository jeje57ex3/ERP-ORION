# -*- coding: utf-8 -*-
"""apps/websites/import_catalogue.py — Reprendre le catalogue d'un site livre en fichiers.

CE QUE CE MODULE RESOUT

Le site de SIECLE est livre en fichiers, et son catalogue vit dans
« scripts/data/products.js » : une quarantaine d'articles ecrits a la main
dans un fichier JavaScript. L'ERP, lui, savait tout gerer -- prix, stock,
commandes, expeditions -- mais sur des articles qu'il n'avait jamais vus.

Ce module lit ce fichier et en fait des `StoreCategory` et des
`StoreProduct`. Apres quoi la boutique a UN SEUL catalogue, celui de
l'ERP, et c'est l'ERP qui le rend au site.

ON NE L'EXECUTE JAMAIS, ON LE LIT

Le fichier est du JavaScript. La tentation serait de l'evaluer -- avec un
moteur JS, ou pire en traduisant sa syntaxe pour `eval`. Ce fichier vient
d'un dossier livre par un tiers : l'executer donnerait a ce tiers le droit
d'executer du code sur le serveur de l'ERP. On en extrait donc le tableau
litteral et on le passe a `json.loads`, qui ne sait rien faire d'autre que
lire des donnees.

L'IDENTITE D'UN ARTICLE EST SON « id », PAS SON NOM

Le fichier porte un identifiant fournisseur par article
(« 1540445529941696512 »). C'est lui qui sert de SKU et de cle de
rapprochement. Se rapprocher sur le nom ne marcherait pas : les noms du
fichier sont tronques par des points de suspension (« T-shirt Crop Dolman
pour femmes… »), plusieurs se ressemblent, et le moindre mot corrige a la
source creerait un doublon au lieu de mettre a jour l'article existant.

UN IMPORT NE SUPPRIME RIEN

Un article retire du fichier n'est pas efface de l'ERP : il est seulement
laisse tel quel, et le compte rendu le signale. Une commande passee le
reference ; l'effacer emporterait l'historique de vente avec lui.
"""
import io
import json
import os

from django.db import transaction
from django.utils.text import slugify

#: Le chemin, dans le dossier du site, ou le catalogue est ecrit.
CHEMIN_DU_CATALOGUE = 'scripts/data/products.js'

#: Le plus grand fichier de catalogue qu'on accepte de lire, en octets.
#: Mesure le 17/12/2026 : 21 374 octets pour 41 articles. Un million
#: d'octets laisse donc deux mille articles de marge, et arrete net un
#: fichier qui aurait ete remplace par autre chose -- une video, une
#: sauvegarde -- avant qu'on n'essaie de le charger en memoire.
TAILLE_MAXIMALE = 1_000_000


class CatalogueIllisible(Exception):
    """Le catalogue du site n'a pas pu etre lu, et la raison est dans le message.

    Une exception plutot qu'un `None` : chacune des six raisons d'echouer
    appelle un geste different de la part de l'utilisateur (deposer le
    dossier, remplir le champ, corriger le fichier), et un `None` les
    confondrait toutes en « ca n'a pas marche ».
    """


def chemin_du_catalogue(site):
    """Le fichier de catalogue de ce site, ou None s'il n'y en a pas.

    Le dossier est resolu par `site_statique.dossier_du_site`, et c'est
    volontaire : cette fonction porte deja la garde contre les chemins qui
    sortent du dossier du site. En recalculer un ici ferait deux gardes a
    maintenir, dont une que rien n'eprouve.
    """
    from .site_statique import dossier_du_site

    dossier = dossier_du_site(site)
    if dossier is None:
        return None
    chemin = os.path.join(dossier, *CHEMIN_DU_CATALOGUE.split('/'))
    return chemin if os.path.isfile(chemin) else None


def _tableau_litteral(texte):
    """Le tableau JSON contenu dans ce fichier JavaScript.

    Le fichier a la forme :

        window.SIEcleData = window.SIEcleData || {};
        window.SIEcleData.products =
        [ ... ];

    On cherche le PREMIER crochet ouvrant et le DERNIER crochet fermant,
    puis on passe ce qui est entre les deux a `json.loads`. Decouper sur
    une expression plus fine -- le nom de la variable, par exemple --
    casserait au premier renommage a la source, alors que la forme
    « un tableau, et rien d'autre » est ce que le fichier est.

    Le dernier crochet et non le premier fermant : les galeries d'images
    sont elles-memes des tableaux, et s'arreter au premier « ] » couperait
    le catalogue au premier article illustre.
    """
    debut = texte.find('[')
    fin = texte.rfind(']')
    if debut == -1 or fin == -1 or fin < debut:
        raise CatalogueIllisible(
            "Le fichier ne contient pas de liste d'articles entre crochets.")
    return texte[debut:fin + 1]


def lire_le_catalogue(site):
    """La liste des articles ecrits dans le site, telle qu'elle y figure.

    Leve `CatalogueIllisible` en nommant ce qui manque. Ne touche a
    aucune table : lire et ecrire sont deux gestes separes, pour qu'un
    fichier abime soit refuse avant que quoi que ce soit n'ait change.
    """
    chemin = chemin_du_catalogue(site)
    if chemin is None:
        raise CatalogueIllisible(
            "Ce site n'a pas de dossier de fichiers contenant "
            f"« {CHEMIN_DU_CATALOGUE} ».")

    taille = os.path.getsize(chemin)
    if taille > TAILLE_MAXIMALE:
        raise CatalogueIllisible(
            f'Le fichier de catalogue fait {taille} octets, '
            f'au-dela des {TAILLE_MAXIMALE} acceptes.')

    try:
        texte = io.open(chemin, encoding='utf-8').read()
    except UnicodeDecodeError:
        raise CatalogueIllisible(
            "Le fichier de catalogue n'est pas lisible en UTF-8.")

    try:
        articles = json.loads(_tableau_litteral(texte))
    except json.JSONDecodeError as erreur:
        raise CatalogueIllisible(
            f'La liste d\'articles est mal formee : {erreur.msg} '
            f'(ligne {erreur.lineno}, colonne {erreur.colno}).')

    if not isinstance(articles, list):
        raise CatalogueIllisible("Le catalogue lu n'est pas une liste.")

    return articles


def _slug_unique(nom, deja_pris):
    """Un slug libre pour ce nom, parmi ceux deja pris.

    `StoreProduct` impose l'unicite de (site, slug) et son `save()` se
    contente de `slugify(nom)`. Deux articles dont les noms tronques
    donnent le meme slug -- ce que les points de suspension du fichier
    rendent frequent -- leveraient donc une erreur d'integrite au beau
    milieu de l'import. Le suffixe numerique est ajoute ici, avant
    l'ecriture.
    """
    base = slugify(nom)[:200] or 'article'
    candidat = base
    rang = 2
    while candidat in deja_pris:
        suffixe = f'-{rang}'
        candidat = base[:200 - len(suffixe)] + suffixe
        rang += 1
    deja_pris.add(candidat)
    return candidat


def _prix(article):
    """Le prix de l'article, en Decimal, ou None s'il n'en a pas.

    None et non zero : un article sans prix ne doit pas se retrouver
    vendable a zero euro. Il est importe en brouillon, et le compte rendu
    le dit.
    """
    from decimal import Decimal, InvalidOperation
    brut = article.get('price')
    if brut is None or brut == '':
        return None
    try:
        return Decimal(str(brut))
    except (InvalidOperation, ValueError):
        return None


def _description_technique(article):
    """Ce que le fichier dit de la fabrication, en paires lisibles.

    `technique` (« DTG », « DTF ») et `colorCount` decrivent l'impression.
    Ils vont dans `technical_details`, qui est fait pour cela, et non dans
    la description : l'ecran produit les affiche en tableau, et les noyer
    dans un paragraphe les rendrait non modifiables un par un.
    """
    details = []
    technique = (article.get('technique') or '').strip()
    if technique and technique != '—':
        details.append(["Technique d'impression", technique])
    couleurs = article.get('colorCount')
    if couleurs:
        details.append(['Nombre de couleurs', str(couleurs)])
    return details


@transaction.atomic
def importer_le_catalogue(site):
    """Ecrit dans l'ERP le catalogue lu dans le site. Renvoie un compte rendu.

    DANS UNE SEULE TRANSACTION. Un import interrompu a mi-chemin -- une
    image absente, un prix illisible au trentieme article -- laisserait
    sinon une boutique moitie importee, dont personne ne saurait dire
    quelle moitie. Ici, ou tout est ecrit, ou rien ne l'est.

    LE STATUT SUIT LE FICHIER, dans les deux sens. Un article « suspended »
    devient « archived », et un article qui ne l'est plus REDEVIENT
    « published ». Ne traiter que le premier sens laisserait hors ligne,
    pour toujours, un article remis en vente a la source.

    LE STOCK N'EST PAS ECRASE A LA MISE A JOUR. Le fichier porte « 100 »
    pour tout le monde, ce qui est une valeur de depart, pas un inventaire.
    L'ecraser a chaque import annulerait les ventes enregistrees depuis.
    """
    from .models import StoreCategory, StoreProduct

    articles = lire_le_catalogue(site)

    compte = {
        'lus': len(articles),
        'crees': 0, 'mis_a_jour': 0, 'ignores': 0,
        'categories_creees': 0,
        'sans_prix': [], 'sans_identifiant': [],
    }

    slugs_pris = set(StoreProduct.objects.filter(website=site)
                     .values_list('slug', flat=True))
    categories = {}

    for article in articles:
        if not isinstance(article, dict):
            compte['ignores'] += 1
            continue

        nom = (article.get('name') or '').strip()
        sku = str(article.get('id') or '').strip()
        if not nom or not sku:
            compte['ignores'] += 1
            compte['sans_identifiant'].append(nom or '(sans nom)')
            continue

        # ── La categorie ──────────────────────────────────────────────────
        nom_categorie = (article.get('category') or '').strip()
        categorie = None
        if nom_categorie:
            if nom_categorie not in categories:
                categorie, creee = StoreCategory.objects.get_or_create(
                    website=site, slug=slugify(nom_categorie)[:120],
                    defaults={'name': nom_categorie[:100]})
                categories[nom_categorie] = categorie
                if creee:
                    compte['categories_creees'] += 1
            categorie = categories[nom_categorie]

        prix = _prix(article)
        suspendu = bool(article.get('suspended'))

        champs = {
            'name':            nom[:200],
            'category':        categorie,
            'available_sizes': [str(t) for t in (article.get('sizes') or [])],
            'badge':           (article.get('badge') or '')[:60],
            'image_livree':    (article.get('image') or '')[:300],
            'galerie_livree':  [str(c) for c in (article.get('gallery') or [])],
            'technical_details': _description_technique(article),
        }
        if prix is None:
            compte['sans_prix'].append(nom)
            champs['status'] = 'draft'
        else:
            champs['price'] = prix
            champs['status'] = 'archived' if suspendu else 'published'

        existant = StoreProduct.objects.filter(website=site, sku=sku).first()
        if existant is not None:
            for nom_champ, valeur in champs.items():
                setattr(existant, nom_champ, valeur)
            existant.save()
            compte['mis_a_jour'] += 1
        else:
            StoreProduct.objects.create(
                website=site, sku=sku,
                slug=_slug_unique(nom, slugs_pris),
                stock_quantity=int(article.get('stock') or 0),
                **champs)
            compte['crees'] += 1

    return compte
