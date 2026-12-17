# -*- coding: utf-8 -*-
"""apps/websites/site_statique.py — Servir un site livré en fichiers.

CE QUI MANQUAIT

L'ERP savait rendre un site de deux façons, et deux seulement : des pages
construites en base (`WebsitePage` + `WebsiteSection`), ou une SPA React
dont on sert l'`index.html` pour toutes les routes
(`store_spa_middleware`). Un site livré tel quel — du HTML, du CSS, du
JavaScript et des images, sans compilation ni framework — n'entrait dans
aucune des deux.

Servir son `index.html` pour tout, comme la SPA, ne marche pas : ses
ressources sont référencées en chemins RELATIFS (`styles/main.css`,
`scripts/app.js`, `assets/logo.png`). Demander la feuille de style
recevrait alors la page d'accueil, et le navigateur l'appliquerait comme
du CSS — c'est-à-dire pas du tout. Il faut servir l'ARBRE de fichiers.

CE MODULE N'EST PAS SPÉCIFIQUE À UN SITE

Le dossier est lu sur `Website.dossier_statique`, en base. Livrer un
second site ne demandera pas de toucher à ce fichier : déposer son
dossier et remplir le champ depuis l'écran du site suffit.

LA TRAVERSÉE DE CHEMIN EST LE SEUL VRAI DANGER ICI

Un chemin d'URL devient un chemin de fichier. Sans garde,
« /../../erp_btp/settings/base.py » servirait les secrets de
l'installation. La vérification se fait sur le chemin RÉSOLU, et non sur
la chaîne demandée : un test qui se contenterait de refuser « .. »
laisserait passer son équivalent encodé, les séparateurs Windows et les
liens symboliques.

CE QU'ON NE SERT PAS, ET POURQUOI

Les extensions sont une liste BLANCHE. Un dossier de site finit toujours
par contenir autre chose que le site — des notes, un export, une
sauvegarde d'éditeur — et une liste noire oublie toujours un cas. Ici ce
qui n'est pas reconnu n'est pas servi, point.
"""

import os

from django.conf import settings
from django.http import FileResponse, Http404, HttpResponse
from django.utils.deprecation import MiddlewareMixin

from .catalogue_servi import CHEMIN_SERVI as CHEMIN_DU_CATALOGUE
from .domaine_vitrine_middleware import CHEMINS_RESERVES

#: Le dossier du dépôt où les sites livrés en fichiers sont déposés.
RACINE_DES_SITES = 'sites_statiques'

#: Le fichier servi quand l'URL ne désigne pas un fichier précis.
PAGE_D_ACCUEIL = 'index.html'

EXTENSIONS_SERVIES = {
    # Les documents
    '.html': 'text/html; charset=utf-8',
    '.css': 'text/css; charset=utf-8',
    '.js': 'text/javascript; charset=utf-8',
    '.json': 'application/json; charset=utf-8',
    '.txt': 'text/plain; charset=utf-8',
    '.xml': 'application/xml; charset=utf-8',
    '.ics': 'text/calendar; charset=utf-8',
    # Les images
    '.webp': 'image/webp',
    '.png': 'image/png',
    '.jpg': 'image/jpeg',
    '.jpeg': 'image/jpeg',
    '.gif': 'image/gif',
    '.svg': 'image/svg+xml',
    '.ico': 'image/x-icon',
    '.avif': 'image/avif',
    # Les polices
    '.woff': 'font/woff',
    '.woff2': 'font/woff2',
    '.ttf': 'font/ttf',
    '.otf': 'font/otf',
    # Les médias
    '.mp4': 'video/mp4',
    '.webm': 'video/webm',
    '.mp3': 'audio/mpeg',
    '.pdf': 'application/pdf',
}
"""Les types servis, et leur type MIME.

ÉCRIT ICI PLUTÔT QUE DEVINÉ. `mimetypes.guess_type` dépend de la base de
types du système — sous Windows, elle est lue dans le registre, et renvoie
régulièrement « text/plain » pour un fichier .js. Un script servi en
text/plain n'est pas exécuté par le navigateur : le site s'afficherait
sans aucun comportement, et rien dans la page ne dirait pourquoi.
"""

EN_TETES_DE_SECURITE = {
    'X-Content-Type-Options': 'nosniff',
    'Referrer-Policy': 'strict-origin-when-cross-origin',
    'X-Frame-Options': 'DENY',
    'Permissions-Policy': 'camera=(), microphone=(), geolocation=()',
}
"""Les en-têtes que le site déclare dans son fichier « _headers ».

CE FICHIER EST POUR CLOUDFLARE, PAS POUR NOUS. Un site préparé pour
Workers Static Assets décrit ses en-têtes dans « _headers » à sa racine ;
servi par Orion, personne ne lit ce fichier et les en-têtes disparaissent
sans que rien ne le signale — la protection annoncée dans le dépôt du site
n'existerait plus en production.

Un test vérifie que ce tableau et le « _headers » du site concordent : les
recopier sans garde les ferait diverger au premier réglage changé d'un
côté seulement.
"""


def dossier_du_site(site):
    """Le dossier de fichiers de ce site, ou None.

    None et non une chaîne vide : l'absence de dossier doit laisser le site
    au rendu Django habituel, et non chercher un dossier à la racine du
    dépôt — ce qui servirait le dépôt lui-même.
    """
    nom = (getattr(site, 'dossier_statique', '') or '').strip()
    if not nom:
        return None
    # Le champ est un SlugField, donc sans séparateur ni point. On revérifie
    # malgré tout : la validation du formulaire protège la saisie, pas une
    # ligne écrite par une migration, un import ou l'admin Django.
    if '/' in nom or '\\' in nom or nom.startswith('.'):
        return None
    chemin = os.path.join(str(settings.BASE_DIR), RACINE_DES_SITES, nom)
    return chemin if os.path.isdir(chemin) else None


def fichier_demande(dossier, chemin_url):
    """Le fichier à servir pour ce chemin d'URL, ou None.

    UNE SEULE GARDE, ET ELLE PORTE SUR LE CHEMIN RÉSOLU.
    `os.path.realpath` défait « .. », les doubles séparateurs et les liens
    symboliques ; on compare ensuite au dossier lui aussi résolu. Refuser
    la chaîne « .. » à l'entrée laisserait passer « %2e%2e » (Django
    décode avant nous), « ..\\ » sous Windows et un lien symbolique qui
    sort du dossier sans contenir le moindre point.

    UNE SECONDE GARDE A ÉTÉ RETIRÉE. La première version normalisait aussi
    le chemin d'URL avant de le joindre. La campagne de mutation a montré
    que sa présence ne changeait RIEN : aucun test ne la distinguait de
    son absence, parce que `realpath` fait déjà ce travail. Deux gardes
    pour le même danger, dont une que personne ne peut éprouver, valent
    moins qu'une seule dont chaque test dit ce qu'elle fait.

    LE DOSSIER EST RÉSOLU LUI AUSSI, et ce n'est pas une symétrie
    d'écriture : comparer un chemin résolu à une racine qui ne l'est pas
    refuserait TOUT dès que l'installation vit derrière un lien
    symbolique. Le site ne serait alors plus servi du tout, et rien dans
    la page ne dirait pourquoi.

    Le préfixe est comparé avec le séparateur final : sans lui,
    « sites_statiques/siecle-shop-prive » passerait le test de
    « sites_statiques/siecle-shop ».
    """
    relatif = chemin_url.lstrip('/')
    racine = os.path.realpath(dossier)
    candidat = os.path.realpath(os.path.join(racine, *relatif.split('/')))

    if candidat != racine and not candidat.startswith(racine + os.sep):
        return None

    if os.path.isdir(candidat):
        candidat = os.path.join(candidat, PAGE_D_ACCUEIL)

    if not os.path.isfile(candidat):
        return None

    # Un fichier caché n'est jamais une ressource du site : c'est une
    # configuration, un reste d'outil ou un fichier de l'hébergeur. Le
    # « _headers » que Cloudflare lit tombe dans la même catégorie et n'a
    # pas à être public, ce qui est traité juste en dessous.
    if os.path.basename(candidat).startswith('.'):
        return None

    extension = os.path.splitext(candidat)[1].lower()
    if extension not in EXTENSIONS_SERVIES:
        return None

    return candidat


def type_du_fichier(chemin):
    """Le type MIME, lu dans le tableau et jamais deviné."""
    extension = os.path.splitext(chemin)[1].lower()
    return EXTENSIONS_SERVIES.get(extension) or 'application/octet-stream'


def reponse_du_fichier(chemin):
    """La réponse HTTP d'un fichier du site, en-têtes de sécurité compris."""
    reponse = FileResponse(open(chemin, 'rb'),
                           content_type=type_du_fichier(chemin))
    for nom, valeur in EN_TETES_DE_SECURITE.items():
        reponse[nom] = valeur
    return reponse


def reponse_du_catalogue(javascript):
    """La réponse HTTP du catalogue rendu depuis la base.

    Les mêmes en-têtes de sécurité qu'un fichier du site : ce chemin est
    servi au même titre que les autres, et un en-tête qui s'appliquerait à
    quarante ressources sur quarante et une ne protégerait rien.

    LE TYPE EST ÉCRIT, et il est lu dans le même tableau que les fichiers
    du disque. Le déclarer ici en toutes lettres aurait fini par diverger
    du jour où le tableau change ; et un script servi en « text/plain »
    n'est pas exécuté par le navigateur, ce qui rendrait la boutique
    muette sans qu'aucune erreur ne s'affiche.

    SANS CACHE. Le catalogue change dès qu'un prix est corrigé dans l'ERP,
    et un navigateur qui garderait la version de la veille afficherait un
    prix que la caisse refuserait ensuite — l'API revalide tout, elle, sur
    la base. `no-store` plutôt que `no-cache` : le second autorise encore
    la mise en cache, sous réserve de revalidation.
    """
    reponse = HttpResponse(javascript,
                           content_type=EXTENSIONS_SERVIES['.js'])
    for nom, valeur in EN_TETES_DE_SECURITE.items():
        reponse[nom] = valeur
    reponse['Cache-Control'] = 'no-store'
    return reponse


class SiteStatiqueMiddleware(MiddlewareMixin):
    """Sert l'arbre de fichiers du site attaché à ce nom d'hôte.

    PLACÉ APRÈS `WebsiteResolverMiddleware`, qui pose `request.website`, et
    AVANT `VitrineParDomaineMiddleware`, qui réécrirait le chemin vers
    « /sites/<slug>/… » — une adresse qui, pour un site livré en fichiers,
    ne correspond à aucune route.

    On hérite ainsi gratuitement de ce que le résolveur décide déjà : un
    site en maintenance rend sa page de maintenance, un site non publié ne
    pose pas `request.website` et le visiteur retombe sur l'ERP. Refaire
    cette décision ici aurait fini par la contredire.
    """

    def process_request(self, request):
        chemin = request.path_info

        # L'ERP doit rester joignable depuis le domaine du site : sans ce
        # garde, une erreur de réglage se répare depuis un écran devenu
        # lui-même inaccessible. Même raison que dans
        # `VitrineParDomaineMiddleware`, et la même liste.
        if any(chemin.startswith(prefixe) for prefixe in CHEMINS_RESERVES):
            return None

        # L'HÔTE INTERNE EST DÉJÀ TRAITÉ, et le revérifier ici ne changeait
        # rien : `WebsiteResolverMiddleware` ne pose « request.website »
        # que pour un hôte externe, donc une requête venue de l'adresse
        # interne n'atteint jamais la suite. La campagne de mutation l'a
        # montré — retirer ce second contrôle ne faisait échouer aucun
        # test, et une garde que rien n'éprouve est une garde dont
        # personne ne sait si elle marche.
        site = getattr(request, 'website', None)
        if site is None:
            return None

        dossier = dossier_du_site(site)
        if dossier is None:
            return None

        # ─── LE CATALOGUE VIENT DE L'ERP, PAS DU DISQUE ──────────────────
        #
        # Le site charge « scripts/data/products.js » depuis son propre
        # index.html. Servir ce chemin depuis la base met l'ERP a la source
        # du catalogue sans qu'une ligne du JavaScript du site change.
        #
        # PLACE AVANT `fichier_demande` : apres, le fichier du disque
        # serait trouve en premier et rendu, et l'ERP ne servirait jamais
        # de source -- le defaut serait invisible, puisque la boutique
        # afficherait un catalogue parfaitement valide, celui d'hier.
        #
        # `catalogue_en_javascript` rend None quand l'ERP n'a rien a
        # servir, et l'on retombe alors sur le fichier livre.
        if chemin.lstrip('/') == CHEMIN_DU_CATALOGUE:
            from .catalogue_servi import catalogue_en_javascript
            rendu = catalogue_en_javascript(site)
            if rendu is not None:
                return reponse_du_catalogue(rendu)

        fichier = fichier_demande(dossier, chemin)
        if fichier is None:
            # LA PAGE D'ACCUEIL EN REPLI, et seulement pour un chemin qui
            # ne vise aucun fichier. Le site route ses pages par fragment
            # (« #collections ») : le serveur ne voit donc que « / ». Une
            # adresse profonde tapée à la main doit quand même ouvrir le
            # site plutôt qu'une erreur de l'ERP.
            #
            # Mais PAS pour une ressource manquante : renvoyer la page
            # d'accueil en 200 à la place d'une image absente masquerait le
            # défaut, et un script manquant arriverait en HTML.
            if os.path.splitext(chemin)[1]:
                raise Http404('Ressource absente du site.')
            fichier = fichier_demande(dossier, '/')
            if fichier is None:
                return None

        return reponse_du_fichier(fichier)


# ─── Le diagnostic d'un site livré en fichiers ───────────────────────────────

def diagnostic_du_site(site):
    """Pourquoi ce site livré en fichiers ne s'affiche-t-il pas ? Étape par étape.

    POURQUOI CET ÉCRAN EXISTE

    Un site livré en fichiers dépend de CINQ conditions, et quand l'une
    manque, le visiteur voit l'ERP — ou rien — sans qu'aucun écran d'Orion
    ne dise laquelle. Le cas vécu : le dossier déposé, le domaine branché,
    la route d'ingress posée, et toujours aucune page. Chercher la cause
    demandait alors de lire la base et le disque EN LIGNE DE COMMANDE,
    c'est-à-dire d'administrer Orion par un terminal.

    Les cinq conditions, dans l'ordre où le code les évalue :

      1. le champ « dossier du site » est rempli ;
      2. ce dossier existe réellement sous `sites_statiques/` SUR CE
         SERVEUR — un dossier versionné dans le dépôt n'est pas un dossier
         présent sur l'appliance tant que la mise à jour n'a pas été tirée ;
      3. il contient une page d'accueil ;
      4. le site est publié et actif — sinon `WebsiteResolverMiddleware` ne
         pose pas `request.website`, et le middleware des fichiers sort ;
      5. au moins un domaine le DÉSIGNE et est résolvable, c'est-à-dire
         « actif » ou « DNS vérifié » : c'est la condition exacte de
         `get_website_by_host`, et la seule que l'écran des domaines
         n'exprime pas en ces termes.

    CE QUE CE DIAGNOSTIC NE FAIT PAS : du réseau. Il ne dit pas si le
    domaine résout chez Cloudflare ni si la route d'ingress mène au bon
    port — l'écran du tunnel a son propre diagnostic pour cela. Ici, on
    répond à une seule question : Orion, lui, servirait-il ce dossier ?
    """
    constats = []

    nom = (getattr(site, 'dossier_statique', '') or '').strip()
    if not nom:
        return constats

    dossier = dossier_du_site(site)
    attendu = os.path.join(str(settings.BASE_DIR), RACINE_DES_SITES, nom)

    if dossier is None:
        constats.append({
            'ok': False,
            'titre': 'Dossier introuvable sur ce serveur',
            'detail': (
                f"Le champ indique « {nom} », mais {attendu} n'existe pas. "
                "Un dossier présent dans le dépôt n'arrive sur l'appliance "
                "qu'avec la mise à jour : tant qu'elle n'a pas été tirée, le "
                "champ est juste et le site n'a aucun fichier à servir."),
        })
        return constats

    constats.append({'ok': True, 'titre': 'Dossier trouvé',
                     'detail': attendu})

    accueil = os.path.join(dossier, PAGE_D_ACCUEIL)
    if os.path.isfile(accueil):
        nombre = sum(len(f) for _r, _d, f in os.walk(dossier))
        constats.append({
            'ok': True, 'titre': f'Page d’accueil présente ({nombre} fichiers)',
            'detail': PAGE_D_ACCUEIL})
    else:
        constats.append({
            'ok': False, 'titre': 'Aucune page d’accueil',
            'detail': (
                f"« {PAGE_D_ACCUEIL} » est absent à la racine du dossier. "
                "C'est le fichier servi pour « / » : sans lui, le domaine "
                "répond sans afficher de page. Vérifiez que le dossier "
                "déposé est bien celui du site, et non son dossier parent."),
        })

    # Le site doit être publié ET actif : c'est la condition de
    # `WebsiteResolverMiddleware`, qui pose `request.website`. Sans elle le
    # middleware des fichiers sort à la première ligne, dossier ou pas.
    publie = (getattr(site, 'is_published', False)
              and getattr(site, 'status', '') == 'published'
              and getattr(site, 'is_active', False))
    if publie:
        constats.append({'ok': True, 'titre': 'Site publié et actif',
                         'detail': 'Orion accepte de le servir.'})
    else:
        constats.append({
            'ok': False, 'titre': 'Site non publié ou inactif',
            'detail': (
                f"État : publié={getattr(site, 'is_published', False)}, "
                f"statut={getattr(site, 'status', '') or '(vide)'}, "
                f"actif={getattr(site, 'is_active', False)}. Les trois sont "
                "nécessaires : sinon le visiteur retombe sur l'ERP."),
        })

    # LA CONDITION EXACTE DE `get_website_by_host`, recopiée pour être lue :
    # un domaine « actif » OU « DNS vérifié ». Un domaine « à configurer »
    # est invisible pour la résolution, et c'est le maillon qu'aucun écran
    # ne formulait ainsi — on lit « À configurer » sans savoir que cela
    # signifie « ce nom ne mènera nulle part ».
    domaines = list(site.domains.all()) if hasattr(site, 'domains') else []
    resolvables = [d for d in domaines
                   if d.status == 'active' or getattr(d, 'dns_verified', False)]
    if resolvables:
        constats.append({
            'ok': True,
            'titre': 'Domaine résolvable : ' + ', '.join(
                d.domain for d in resolvables),
            'detail': 'Orion reconnaît ce nom d’hôte et servira le dossier.'})
    elif domaines:
        constats.append({
            'ok': False, 'titre': 'Aucun domaine résolvable',
            'detail': (
                'Déclarés : ' + ', '.join(
                    f'{d.domain} ({d.get_status_display()})'
                    for d in domaines)
                + ". Orion ne reconnaît un nom d'hôte que s'il est « Actif » "
                  "ou si son DNS est vérifié. Un domaine « À configurer » ne "
                  "mène nulle part, même avec un CNAME correct chez "
                  "Cloudflare."),
        })
    else:
        constats.append({
            'ok': False, 'titre': 'Aucun domaine déclaré',
            'detail': ("Le dossier ne peut être servi que sur un nom d'hôte "
                       "externe : depuis l'adresse interne de l'ERP, c'est "
                       "l'ERP qui répond, et c'est voulu."),
        })

    return constats
