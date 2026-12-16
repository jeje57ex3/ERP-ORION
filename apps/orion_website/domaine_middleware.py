# -*- coding: utf-8 -*-
"""Donne un domaine propre au site de présentation d'Orion.

LE BESOIN, ET CE QUI MANQUAIT

Le site de présentation existe, il est déployé et il répond — mais
uniquement sous « login.elysiums.fr/orion/ », c'est-à-dire sous le domaine
de connexion à l'ERP, et seulement sur ce préfixe. Sur son propre domaine,
la racine ouvrait la page d'accueil de l'ERP.

`VitrineParDomaineMiddleware` sait déjà donner un domaine à un site, mais
il réécrit vers « /sites/<slug>/… », une adresse qui n'existe que pour les
sites rendus depuis la base. Le site de présentation n'en est pas un : ses
pages sont des vues Django, montées sous « /orion/ ».
"""
from django.utils.deprecation import MiddlewareMixin

from apps.websites.domaine_vitrine_middleware import (CHEMINS_RESERVES,
                                                      CIBLE_SITE_ORION)

#: Le préfixe sous lequel `apps.orion_website` monte ses routes.
PREFIXE_ORION = '/orion/'


class SiteOrionParDomaineMiddleware(MiddlewareMixin):
    """Fait ouvrir le site de présentation à la racine de son domaine.

    PLACÉ APRÈS `WebsiteResolverMiddleware`, qui pose `request.website`, et
    AVANT `VitrineParDomaineMiddleware`, qui réécrirait vers
    « /sites/<slug>/ » — une adresse sans route pour ce site-ci.

    ON NE RE-PRÉFIXE JAMAIS UN CHEMIN DÉJÀ PRÉFIXÉ, et c'est le détail qui
    décide si la livraison fonctionne. Les gabarits du site construisent
    leurs liens avec `{% url %}`, qui rend « /orion/modules/ ». Sur son
    domaine, un visiteur qui clique obtiendrait donc « /orion/modules/ » ;
    re-préfixer donnerait « /orion/orion/modules/ », c'est-à-dire un 404 sur
    chaque lien interne de la page d'accueil. Les deux formes mènent au même
    endroit, et c'est voulu.

    LES CHEMINS RÉSERVÉS SONT CEUX DES VITRINES, et la même liste : l'ERP
    doit rester joignable depuis le domaine du site, sans quoi une erreur de
    réglage se répare depuis un écran devenu lui-même inaccessible.
    """

    def process_request(self, request):
        # LA DÉCISION EST PORTÉE PAR LE DOMAINE, PAS PAR UN Website.
        # `HotesDesSitesMiddleware` a déjà lu la cible et l'a mise en cache
        # pour autoriser l'hôte : on la réutilise plutôt que de relire la
        # base à chaque requête.
        if getattr(request, 'cible_du_domaine', '') != CIBLE_SITE_ORION:
            return None

        chemin = request.path_info
        if any(chemin.startswith(prefixe) for prefixe in CHEMINS_RESERVES):
            return None

        # Déjà sous « /orion/ » (ou égal à « /orion ») : rien à faire.
        if chemin == PREFIXE_ORION.rstrip('/') or chemin.startswith(
                PREFIXE_ORION):
            return None

        request.path_info = PREFIXE_ORION.rstrip('/') + chemin
        # `path` et `path_info` doivent rester d'accord : Django construit
        # ses adresses inverses depuis l'un et route depuis l'autre. Les
        # laisser diverger donnerait des liens qui ne mènent nulle part.
        request.path = request.path_info
        return None


def site_de_presentation_est_publie() -> bool:
    """Un domaine actif mène-t-il au site de présentation ? Sans exception.

    Sert aux écrans de diagnostic : affirmer « le site est en ligne » sans
    l'avoir constaté était le défaut répété de cette série.
    """
    from django.db.models import Q

    from apps.websites.models import WebsiteDomain

    try:
        return WebsiteDomain.objects.filter(
            Q(status='active') | Q(dns_verified=True),
            target_type=CIBLE_SITE_ORION,
        ).exists()
    except Exception:
        # Base indisponible : on ne promet rien plutôt que de lever dans un
        # écran dont le rôle est justement de rapporter des pannes.
        return False


def hote_du_site_de_presentation() -> str:
    """Le domaine branché au site de présentation, ou ''.

    Lu en base et jamais déduit d'un réglage : c'est l'écran des domaines
    qui fait foi, puisque c'est lui qui rend le nom acceptable pour
    `HotesDesSitesMiddleware`.
    """
    from django.db.models import Q

    from apps.websites.models import WebsiteDomain

    try:
        domaine = (WebsiteDomain.objects
                   .filter(Q(status='active') | Q(dns_verified=True),
                           target_type=CIBLE_SITE_ORION)
                   .order_by('-is_primary', 'pk')
                   .first())
    except Exception:
        return ''
    return (domaine.domain if domaine else '') or ''
