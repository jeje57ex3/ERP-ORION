# -*- coding: utf-8 -*-
"""apps/ecommerce/reglages_boutique.py — Les reglages d'une boutique, et d'ou ils viennent.

CE QUI MANQUAIT

`apps/website_shop_settings/` porte un ecran complet de reglages de
boutique : cles Stripe chiffrees par entreprise, franco de port, taux de
TVA, montants de commande minimum et maximum. Il etait LU PAR PERSONNE.

L'API de paiement lisait ses cles dans `settings.STRIPE_SECRET_KEY`,
c'est-a-dire dans le `.env` du serveur. Consequence mesurable : changer de
cle, ou passer du mode test au mode reel, imposait d'ouvrir un terminal
sur la VM et d'editer un fichier -- exactement ce qu'une regle de ce
projet interdit. L'ecran existait, il etait rempli, et il ne commandait
rien.

L'ORDRE DE LECTURE EST DELIBERE, ET IL EST NOMME

Les reglages de la boutique d'abord, le `.env` en REPLI seulement. Dans ce
sens, et jamais l'inverse : si le `.env` l'emportait, une cle saisie dans
l'ecran serait ignoree sans qu'aucun message ne le dise, et la boutique
encaisserait sur le mauvais compte Stripe.

Chaque fonction renvoie aussi D'OU vient la valeur. Ce n'est pas du
confort de journalisation : c'est la seule chose qui permette a un ecran
de diagnostic de dire « vos cles viennent du fichier du serveur, pas de
cet ecran » plutot que de laisser croire que la saisie a pris effet.

LES PRIX SONT TTC, ET LA TVA NE S'AJOUTE DONC PAS

`StoreProduct.price` s'intitule « Prix TTC », et `TaxSettings` pose
`prices_include_tax = True` par defaut. La part de TVA se DEDUIT du total,
elle ne s'y ajoute pas. L'ajouter gonflerait de 20 % ce que le client voit
affiche sur la fiche produit, au moment de payer.

TOUT EST EN Decimal

Un seul `float` dans une chaine de calcul d'argent suffit a produire un
total qui differe d'un centime de la somme des lignes, et Stripe encaisse
au centime. Les conversions se font donc depuis la chaine de caracteres
(`Decimal(str(x))`), jamais depuis un `float`.
"""
from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings

#: Ce que vaut un centime, pour arrondir une somme d'argent.
CENTIME = Decimal('0.01')

#: Les sources possibles d'un reglage, nommees pour l'affichage.
SOURCE_BOUTIQUE = 'boutique'
SOURCE_ENV = 'env'
SOURCE_ABSENTE = 'absente'
#: Une cle EST saisie dans l'ecran, mais elle ne se dechiffre pas.
SOURCE_ILLISIBLE = 'illisible'


def arrondi(montant):
    """Un montant d'argent, arrondi au centime comme une caisse le fait.

    ROUND_HALF_UP et non le defaut de Python. `Decimal` arrondit par
    defaut au pair le plus proche (« banker's rounding ») : 0,125 devient
    0,12 et 0,135 devient 0,14. Ce n'est pas ce qu'un client attend de son
    ticket, et surtout ce n'est pas ce que Stripe fait de son cote -- deux
    arrondis differents sur la meme commande donnent deux totaux qui ne se
    recoupent pas.
    """
    return Decimal(montant).quantize(CENTIME, rounding=ROUND_HALF_UP)


def reglages_du_site(site):
    """Les reglages de boutique attaches a ce site, ou None.

    La relation porte sur `WebsiteShopSettings.website`. On ne retombe PAS
    sur la marque (`brand_key`) ni sur l'entreprise quand le site n'en a
    pas : deux sites de la meme entreprise peuvent encaisser sur deux
    comptes Stripe differents, et deviner lequel reviendrait a encaisser
    au hasard.

    LU UNE SEULE FOIS PAR SITE. Un passage en caisse interroge quatre blocs
    de reglages (paiement, livraison, taxes, bornes) ; sans cette memoire,
    chacun relirait la meme ligne, soit quatre requetes la ou une suffit.

    La memoire retient AUSSI l'absence. Le temoin est `Ellipsis` et non
    `None`, parce que « pas de reglages » est une reponse valide qu'il faut
    retenir : avec `None` pour temoin, c'est precisement le site qui n'a
    aucun reglage -- donc celui qui repose entierement sur le repli -- qui
    referait la requete a chaque appel.
    """
    if site is None:
        return None

    deja_lu = getattr(site, '_reglages_boutique_lus', Ellipsis)
    if deja_lu is not Ellipsis:
        return deja_lu

    from apps.website_shop_settings.models import WebsiteShopSettings
    # LES TROIS BLOCS SONT RAMENES AVEC LA FICHE. Mesure le 17/12/2026 :
    # sans eux, un passage en caisse faisait QUATRE requetes -- une pour la
    # fiche, puis une par bloc interroge, chacune etant une relation
    # « un a un » inverse que Django ne charge pas d'office.
    trouve = (WebsiteShopSettings.objects
              .filter(website=site)
              .select_related('payment_settings', 'shipping_settings', 'tax_settings')
              .first())
    try:
        site._reglages_boutique_lus = trouve
    except (AttributeError, TypeError):
        # Un objet aux attributs figes reste lisible, simplement sans
        # memoire : mieux vaut quatre requetes qu'une erreur en caisse.
        pass
    return trouve


def _bloc(site, nom):
    """Un bloc de reglages (`payment_settings`, `shipping_settings`...), ou None."""
    reglages = reglages_du_site(site)
    if reglages is None:
        return None
    return getattr(reglages, nom, None)


def cles_stripe(site):
    """Les cles Stripe a utiliser pour ce site.

    Renvoie un dictionnaire : `secret`, `webhook`, `publiable`, `mode`,
    `source`, `actif`.

    `source` dit d'ou viennent les cles, et c'est la valeur qu'un ecran de
    diagnostic doit afficher. `actif` dit si le paiement est ouvert : une
    cle presente mais `stripe_enabled = False` ne doit RIEN encaisser, et
    c'est le seul interrupteur qui permette de fermer la caisse depuis
    l'interface sans effacer les cles.
    """
    from apps.website_shop_settings.crypto import decrypt_secret

    paiement = _bloc(site, 'payment_settings')
    if paiement is not None and paiement.stripe_enabled:
        chiffre = paiement.stripe_secret_key_encrypted or ''
        secret = decrypt_secret(chiffre)

        # UNE CLE SAISIE MAIS ILLISIBLE N'EST PAS UNE CLE ABSENTE, et c'est
        # la distinction qui compte le plus ici. `decrypt_secret` rend une
        # chaine vide pour tout echec -- cle de chiffrement absente, jeton
        # abime, mot de passe change -- et sur ce projet
        # `ORION_SECRET_ENCRYPTION_KEY` vaut '' par defaut : sur une
        # installation qui ne l'a pas posee, TOUTE saisie est illisible.
        #
        # Sans ce controle, la boutique retomberait alors en silence sur la
        # cle du fichier du serveur -- c'est-a-dire, possiblement, sur un
        # AUTRE compte Stripe que celui que l'exploitant a saisi. Encaisser
        # chez quelqu'un d'autre est pire que ne pas encaisser du tout.
        if chiffre and not secret:
            return {
                'secret': '', 'webhook': '', 'publiable': '',
                'mode': paiement.stripe_mode or 'test',
                'succes': '', 'annulation': '',
                'source': SOURCE_ILLISIBLE, 'actif': False,
            }

        if secret:
            return {
                'secret':    secret,
                'webhook':   decrypt_secret(paiement.stripe_webhook_secret_encrypted or ''),
                'publiable': paiement.stripe_publishable_key or '',
                'mode':      paiement.stripe_mode or 'test',
                'succes':    paiement.stripe_success_url or '',
                'annulation': paiement.stripe_cancel_url or '',
                'source':    SOURCE_BOUTIQUE,
                'actif':     bool(paiement.payments_enabled),
            }

    secret_env = (getattr(settings, 'STRIPE_SECRET_KEY', '') or '').strip()
    if secret_env:
        return {
            'secret':    secret_env,
            'webhook':   (getattr(settings, 'STRIPE_WEBHOOK_SECRET', '') or '').strip(),
            'publiable': (getattr(settings, 'STRIPE_PUBLIC_KEY', '') or '').strip(),
            # Le mode se LIT dans la cle elle-meme : Stripe prefixe ses cles
            # de test par « sk_test_ ». Le deduire evite de demander deux
            # fois la meme information et d'afficher « mode reel » sur une
            # installation qui encaisse en test.
            'mode':      'test' if secret_env.startswith('sk_test_') else 'live',
            'succes':    '',
            'annulation': '',
            'source':    SOURCE_ENV,
            'actif':     True,
        }

    return {
        'secret': '', 'webhook': '', 'publiable': '',
        'mode': 'test', 'succes': '', 'annulation': '',
        'source': SOURCE_ABSENTE, 'actif': False,
    }


def frais_de_port(site, sous_total):
    """Les frais de port pour ce sous-total, en Decimal.

    Trois cas, dans cet ordre :
      1. la livraison est desactivee pour cette boutique -> zero ;
      2. le franco de port est atteint -> zero ;
      3. sinon le tarif par defaut de la boutique.

    LE SEUIL EST COMPARE AU SOUS-TOTAL, pas au total. Le comparer au total
    frais compris ferait dependre les frais d'eux-memes : une commande
    juste sous le seuil basculerait au-dessus en y ajoutant les frais, qui
    disparaitraient alors, la faisant repasser en dessous.

    Sans reglages, zero plutot qu'un tarif invente. Facturer un port que
    personne n'a saisi serait pris sur le client.
    """
    livraison = _bloc(site, 'shipping_settings')
    if livraison is None or not livraison.shipping_enabled:
        return Decimal('0.00')

    sous_total = Decimal(str(sous_total))
    if livraison.free_shipping_enabled:
        seuil = Decimal(str(livraison.free_shipping_threshold or 0))
        if seuil > 0 and sous_total >= seuil:
            return Decimal('0.00')

    return arrondi(livraison.default_shipping_price or 0)


def tva_incluse(site, total_ttc):
    """La part de TVA contenue dans ce total TTC, en Decimal.

    Formule : TTC - TTC / (1 + taux). Et non « TTC x taux », qui est
    l'erreur courante : appliquer 20 % a un total qui les contient deja
    surestime la taxe d'un sixieme.

    Zero quand les taxes sont desactivees, et zero aussi quand les prix
    sont declares hors taxe -- dans ce dernier cas la TVA s'ajoute au lieu
    de se deduire, et la calculer ici la ferait compter deux fois. Ce
    projet n'affiche que des prix TTC ; le jour ou un site passera en HT,
    c'est le calcul du total qui devra changer, pas cette fonction, et le
    zero rendu ici le rendra visible plutot que faux.
    """
    taxes = _bloc(site, 'tax_settings')
    if taxes is None or not taxes.taxes_enabled or not taxes.prices_include_tax:
        return Decimal('0.00')

    taux = Decimal(str(taxes.default_tax_rate or 0))
    if taux <= 0:
        return Decimal('0.00')

    total_ttc = Decimal(str(total_ttc))
    return arrondi(total_ttc - (total_ttc / (Decimal('1') + taux / Decimal('100'))))


def montant_refuse(site, total):
    """Le motif de refus de ce total, ou une chaine vide s'il est accepte.

    Les deux bornes de `PaymentSettings` existaient sans etre lues. Elles
    servent a deux choses reelles : un minimum evite de payer 0,30 EUR de
    frais Stripe sur une commande de 1 EUR, un maximum limite ce qu'une
    fraude peut passer en une fois.

    Un maximum nul ou absent ne borne RIEN. Zero y signifie « pas de
    plafond » et non « plafond a zero », qui refuserait toute commande --
    c'est la valeur par defaut du champ, donc le cas de toute installation
    qui n'y a jamais touche.
    """
    paiement = _bloc(site, 'payment_settings')
    if paiement is None:
        return ''

    total = Decimal(str(total))
    minimum = Decimal(str(paiement.minimum_order_amount or 0))
    if minimum > 0 and total < minimum:
        return f'Commande minimum : {minimum:.2f} EUR.'

    # UNE SEULE GARDE, et elle est la meme que celle du minimum juste
    # au-dessus : « > 0 ». La premiere version en avait deux -- un `if
    # maximum:` puis un `maximum > 0` a l'interieur -- et la campagne de
    # mutation a montre qu'elles etaient indiscernables l'une de l'autre :
    # aucun test ne pouvait dire laquelle faisait le travail. Deux gardes
    # pour le meme danger, dont une que rien n'eprouve, valent moins
    # qu'une seule dont un test dit ce qu'elle fait.
    maximum = Decimal(str(paiement.maximum_order_amount or 0))
    if maximum > 0 and total > maximum:
        return f'Commande maximum : {maximum:.2f} EUR.'

    return ''
