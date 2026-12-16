"""apps/websites/domaine_vitrine_middleware.py — Servir un site à la racine de son domaine.

LE CHAÎNON QUI MANQUAIT

Un site vitrine vit sous « /sites/<slug>/… ». Brancher un domaine dessus
demandait donc quatre choses, et seules trois existaient :

  1. un enregistrement WebsiteDomain  — l'écran des domaines le crée ;
  2. un CNAME chez Cloudflare         — le « Sync DNS » du tunnel le pose ;
  3. une règle d'ingress vers Django  — l'écran du tunnel la publie ;
  4. **quelque chose qui serve la vitrine quand on demande « / »**.

Faute du quatrième, « https://s-peace.com/ » arrivait sur la racine de
l'ERP — l'écran de connexion — et non sur le site. Les trois premières
étapes pouvaient être parfaites, le résultat restait faux. C'est ce module.

COMMENT, ET POURQUOI AINSI

On RÉÉCRIT le chemin plutôt que de rediriger. Une redirection afficherait
« /sites/electricite-etancheite/etancheite/ » dans la barre d'adresse du
visiteur : le domaine qu'on vient de brancher disparaîtrait à la première
page. La réécriture garde l'adresse publique et laisse le routeur Django
travailler normalement.

Le lien domaine → site est LU EN BASE, jamais écrit en dur : brancher un
second domaine ne demandera pas de toucher au code, seulement de remplir
l'écran des domaines.

CE QU'ON NE TOUCHE PAS

Les chemins techniques (statiques, médias, API, administration) passent
sans réécriture : servir un fichier CSS depuis la vitrine n'aurait pas de
sens, et couper l'accès à l'ERP depuis un domaine mal réglé serait pire que
le défaut qu'on corrige.
"""

from django.utils.deprecation import MiddlewareMixin

from .middleware import _is_internal_host

# ─── LE CACHE NE DOIT JAMAIS COUPER LE SITE ───────────────────────────────
#
# MESURÉ EN PRODUCTION LE 12/12/2026. Redis ne pouvait plus écrire son
# instantané sur le disque. Dans cet état il répond « MISCONF ... stop-
# writes-on-bgsave-error » à TOUTE commande d'écriture, et le `cache.set`
# de HotesDesSitesMiddleware levait. Ce middleware étant le PREMIER de la
# chaîne, ce qu'il lève parvient au visiteur en « Server Error (500) » —
# sur toutes les pages à la fois, y compris depuis l'adresse IP interne,
# celle dont on se sert justement pour réparer. La base de données, elle,
# se portait parfaitement bien.
#
# LE GARDE-FOU ÉTAIT À L'ENVERS. La lecture en base, juste en dessous,
# avait son `try/except` ; les deux appels au cache n'en avaient aucun. La
# protection était donc posée sur la source de vérité et absente de la
# simple optimisation.
#
# CE QU'ON PERD PENDANT LA PANNE, et c'est assumé : la mise en cache des
# réponses NÉGATIVES disparaît avec le reste, donc la protection décrite
# dans la docstring de HotesDesSitesMiddleware aussi — des noms d'hôte
# envoyés au hasard déclenchent de nouveau une lecture en base chacun. Une
# base qui travaille trop vaut mieux qu'un ERP entièrement injoignable, et
# l'état est transitoire : les lignes ci-dessous le disent au journal.

_cache_en_panne = False


def _signaler(exc, revenu=False):
    """Une ligne de journal au CHANGEMENT d'état, jamais à chaque requête.

    Une panne de cache concerne toutes les requêtes : en journaliser une
    par requête remplirait `errors.log` en quelques minutes et noierait la
    cause sous ses propres conséquences — c'est exactement ce qui s'est
    passé le 12/12/2026. On n'écrit donc qu'à l'entrée en panne et au
    retour.

    Le drapeau est propre au processus. Chaque worker gunicorn signale le
    sien, et c'est utile plutôt que redondant : on lit alors dans le
    journal que la panne les touche tous, et non un seul.
    """
    global _cache_en_panne
    import logging

    journal = logging.getLogger('orion')
    if revenu:
        if _cache_en_panne:
            journal.warning('Cache de nouveau disponible.')
            _cache_en_panne = False
        return
    if not _cache_en_panne:
        journal.warning(
            'Cache indisponible (%s) : les hôtes des sites sont relus en '
            'base à chaque requête. Les sites restent servis.', exc)
        _cache_en_panne = True


def _cache_lecture(cle):
    """Lit le cache, ou répond comme s'il était vide."""
    from django.core.cache import cache

    try:
        return cache.get(cle)
    except Exception as exc:
        _signaler(exc)
        return None


def _cache_ecriture(cle, valeur, duree):
    """Écrit dans le cache, ou renonce.

    LE RETOUR DE PANNE SE CONSTATE ICI, PAS À LA LECTURE, et ce n'est pas
    un détail : le défaut mesuré refusait les ÉCRITURES en laissant les
    lectures passer. Un retour constaté sur un `cache.get` réussi aurait
    donc remis le drapeau à zéro à chaque requête, et le `cache.set` qui
    échoue juste après aurait journalisé à chaque requête — précisément le
    flot qu'on veut éviter.
    """
    from django.core.cache import cache

    try:
        cache.set(cle, valeur, duree)
    except Exception as exc:
        _signaler(exc)
    else:
        _signaler(None, revenu=True)


# Les préfixes qui ne doivent JAMAIS être réécrits. L'ERP doit rester
# joignable même depuis un domaine de site mal configuré — sans quoi une
# erreur de réglage se répare... depuis l'écran devenu inaccessible.
#: Le type de Website rendu par `apps.orion_website` et non par des pages
#: en base. Écrit ici plutôt qu'importé : `apps.websites` ne doit pas
#: dépendre de `apps.orion_website`, qui dépend déjà de lui.
#: La cible de domaine qui ouvre le site de présentation d'Orion. Écrite
#: ici plutôt qu'importée : `apps.websites` ne doit pas dépendre de
#: `apps.orion_website`, qui dépend déjà de lui.
CIBLE_SITE_ORION = 'orion_site'

CHEMINS_RESERVES = (
    '/static/', '/media/', '/api/', '/admin/', '/orion-admin/',
    '/accounts/', '/sites/', '/i18n/', '/__debug__/', '/health',
    # ─── L'ESPACE CLIENT ────────────────────────────────────────────────
    #
    # Mesuré le 23/11/2026 : « /client/connexion/ » demandé sur un domaine
    # de vitrine rendait **404**, et 200 sur un hôte interne. La cause est
    # ici — sans ce préfixe, la réécriture transformait le chemin en
    # « /sites/<slug>/client/connexion/ », qui ne correspond à aucune
    # route.
    #
    # Le défaut n'avait aucune conséquence visible tant qu'aucun site ne
    # pointait vers l'espace client : il n'était atteignable que depuis
    # l'adresse interne, et c'est ainsi qu'on l'essaie quand on le
    # développe. Il se serait manifesté le jour où un client aurait cliqué
    # sur « Espace client » depuis s-peace.com — c'est-à-dire chez la
    # seule personne pour qui ce bouton existe.
    '/client/',
    # ─── LE DESABONNEMENT, ajoute PREVENTIVEMENT ────────────────────────
    #
    # Meme raison que « /client/ » juste au-dessus, et le defaut n'a pas
    # ete attendu cette fois : sans ce prefixe, un lien de desabonnement
    # ouvert depuis un domaine de vitrine serait reecrit en
    # « /sites/<slug>/ne-plus-recevoir/... » et rendrait 404.
    #
    # Un lien de desabonnement casse est le pire des liens casses : le
    # destinataire excede signale alors le message comme indesirable, et
    # c'est le domaine entier qui en paie le prix -- factures et devis
    # compris.
    '/ne-plus-recevoir/',
)


def _prefixe_public(site):
    """Le chemin sous lequel ce site est servi.

    LE TYPE D'ABORD, LE SLUG ENSUITE — ET C'EST UNE CORRECTION.

    La premiere version ne connaissait qu'un seul cas, la vitrine
    « etancheite », reconnue a son slug. Tout le reste tombait sur les vues
    publiques generiques. Un site de type « electricite » — « SPARKLING
    PEACE – Electricite », par exemple — etait donc servi par le mauvais
    dessin, sans que rien ne le signale : la page s'affichait, simplement
    ce n'etait pas la bonne.

    On s'aligne desormais sur « home_redirect » (erp_btp/urls.py), qui
    route deja par site_type a la racine. Deux endroits qui decident du
    meme routage avec des regles differentes finissent toujours par se
    contredire ; ici, le symptome aurait ete une page d'accueil correcte et
    des pages internes fausses.

    « public_slug » et non « slug » : un site sans slug retombe sur celui
    de son entreprise, et c'est ce que les adresses publiques emploient.
    """
    from .vitrine_etancheite import SLUG as SLUG_ETANCHEITE

    slug = site.public_slug

    # La vitrine etancheite a ses propres adresses, reconnues au slug : elle
    # n'a pas de site_type dedie.
    if site.slug == SLUG_ETANCHEITE:
        return f'/sites/{slug}/etancheite/'

    if site.site_type == 'electricite':
        return f'/sites/{slug}/electricite/'

    if site.site_type == 'btp':
        return f'/sites/{slug}/btp/'

    return f'/sites/{slug}/'


class VitrineParDomaineMiddleware(MiddlewareMixin):
    """Réécrit « / » vers la vitrine du site attaché à ce nom d'hôte."""

    def process_request(self, request):
        chemin = request.path_info

        if any(chemin.startswith(prefixe) for prefixe in CHEMINS_RESERVES):
            return None

        host = request.get_host()
        if _is_internal_host(host):
            return None

        # « request.website » est pose par WebsiteResolverMiddleware, qui
        # tourne avant celui-ci. On s'en sert plutot que de refaire la
        # requete : deux lectures de la meme ligne a chaque appel seraient
        # deux fois le cout pour le meme resultat.
        site = getattr(request, 'website', None)
        if site is None:
            return None

        # LE SITE DE PRÉSENTATION D'ORION N'EST PAS RENDU DEPUIS LA BASE.
        # Ses pages sont des vues Django montées sous « /orion/ », et
        # `SiteOrionParDomaineMiddleware` — qui tourne juste avant — a déjà
        # réécrit le chemin vers ce préfixe. Réécrire par-dessus donnerait
        # « /sites/<slug>/orion/ », une adresse sans route : TOUTES ses
        # pages rendaient 404 sur leur propre domaine, y compris celles
        # qu'on n'avait pas touchées.
        #
        # L'ORDRE DES MIDDLEWARES NE SUFFISAIT PAS, et c'est la leçon : être
        # placé avant ne protège pas d'être défait après.
        if getattr(request, 'cible_du_domaine', '') == CIBLE_SITE_ORION:
            return None

        prefixe = _prefixe_public(site)

        # Deja sous le bon prefixe : ne rien faire. Sans ce garde, une page
        # interne du site rejouerait la reecriture a chaque requete et
        # empilerait les prefixes.
        if chemin.startswith(prefixe):
            return None

        request.path_info = prefixe.rstrip('/') + chemin
        # « path » sert a l'affichage et aux comparaisons ailleurs dans
        # Django : le laisser diverger de path_info donnerait des
        # comportements qui dependent de la fonction consultee.
        request.path = request.path_info
        return None


class HotesDesSitesMiddleware(MiddlewareMixin):
    """Autorise les noms d'hôte que l'exploitant a connectés à un site.

    LE CINQUIÈME CHAÎNON

    `ALLOWED_HOSTS` est figé au provisionnement de l'appliance, à partir des
    domaines connus ce jour-là. Un domaine branché ensuite depuis l'écran
    des domaines n'y figure pas : Django répond **400 DisallowedHost** avant
    même d'atteindre la moindre vue, et le message ne parle ni du site ni du
    domaine.

    Le corriger demandait d'éditer le `.env` en SSH puis de redémarrer
    gunicorn. Une fonction d'administration qui exige un terminal n'est pas
    administrable.

    CE QUI EST AUTORISÉ, ET CE QUI NE L'EST PAS

    On n'ouvre PAS `ALLOWED_HOSTS`. On y ajoute uniquement les noms qui
    portent, en base, un WebsiteDomain **actif ou vérifié** — c'est-à-dire
    des domaines que quelqu'un a délibérément connectés depuis l'interface.
    Un nom inconnu reste refusé, exactement comme avant : la protection
    contre l'empoisonnement de l'en-tête Host demeure.

    POURQUOI UN CACHE, ET PAS SEULEMENT POUR LA VITESSE

    Sans lui, chaque requête portant un hôte inconnu déclencherait une
    lecture en base. Il suffirait d'envoyer des noms au hasard pour faire
    travailler la base à volonté. Les réponses NÉGATIVES sont donc mises en
    cache elles aussi — c'est le cas qu'un attaquant provoque, pas le cas
    nominal.
    """

    DUREE_CACHE = 300          # 5 minutes : un domaine fraîchement branché
                               # devient joignable sans redémarrage.
    DUREE_CACHE_REFUS = 60

    def process_request(self, request):
        from django.conf import settings

        # On lit l'en-tête BRUT : « request.get_host() » validerait déjà
        # contre ALLOWED_HOSTS et lèverait avant qu'on ait pu décider.
        brut = request.META.get('HTTP_HOST') or request.META.get('SERVER_NAME') or ''
        hote = brut.split(':')[0].strip().rstrip('.').lower()

        # ON NE COURT-CIRCUITE PLUS SUR ALLOWED_HOSTS, et c'est délibéré.
        # Tant que ce middleware ne servait qu'à AUTORISER un hôte, sortir
        # tôt pour un hôte déjà autorisé était gratuit. Il détermine
        # désormais aussi la CIBLE du domaine, dont les middlewares suivants
        # ont besoin : sortir tôt laissait `cible_du_domaine` vide pour tout
        # domaine inscrit en dur dans le `.env`, et le site de présentation
        # d'Orion n'y aurait pas été servi — un comportement qui aurait
        # dépendu de l'endroit où le domaine est déclaré, c'est-à-dire
        # exactement le genre d'incohérence qui coûte des heures.
        #
        # Le coût est une lecture CACHÉE (5 min) par hôte, négligeable
        # devant les dizaines de requêtes d'une page d'ERP.
        if not hote:
            return None

        cle = f'hote-de-site:{hote}'
        connu = _cache_lecture(cle)

        if connu is None:
            from .models import WebsiteDomain
            from django.db.models import Q

            try:
                # ON NE MET PLUS EN CACHE UN BOOLÉEN MAIS LA CIBLE, parce
                # qu'un seul bit ne pouvait pas distinguer deux hôtes
                # autorisés pour des raisons différentes. Le site de
                # présentation d'Orion n'a PAS de Website — ses pages sont
                # des vues Django — et la condition
                # « website__is_active=True » le refusait donc toujours :
                # Django répondait 400 DisallowedHost sur un domaine que
                # l'écran affichait pourtant comme actif.
                #
                # '' = refusé. Toute autre valeur = autorisé, et dit
                # POURQUOI, ce dont `SiteOrionParDomaineMiddleware` se sert
                # ensuite sans refaire la requête.
                trouve = (WebsiteDomain.objects
                          .filter(Q(status='active') | Q(dns_verified=True),
                                  Q(website__is_active=True)
                                  | Q(target_type=CIBLE_SITE_ORION),
                                  domain=hote)
                          .values_list('target_type', flat=True)
                          .first())
                connu = (trouve or 'autre') if trouve is not None else ''
            except Exception:
                # Base indisponible : on ne prend pas le risque d'autoriser
                # un hôte sur une erreur. Le refus reste le défaut.
                return None

            _cache_ecriture(
                cle, connu,
                self.DUREE_CACHE if connu else self.DUREE_CACHE_REFUS)

        # La cible voyage avec la requête : les middlewares suivants
        # l'utilisent sans relire la base.
        request.cible_du_domaine = connu or ''

        if connu and hote not in settings.ALLOWED_HOSTS:
            # La liste est propre au processus : chaque worker gunicorn
            # l'apprend de son côté, ce qui est sans conséquence puisque la
            # source de vérité reste la base.
            settings.ALLOWED_HOSTS.append(hote)

        return None
