# -*- coding: utf-8 -*-
"""apps/websites/propagation_dns.py — Propager un domaine jusqu'à Cloudflare.

LE CHAÎNON QUI MANQUAIT, ET CE QU'IL MANQUAIT EXACTEMENT

Orion sait écrire un CNAME chez Cloudflare. `tunnel_service.sync_tunnel_dns`
le fait très bien : elle cherche la bonne zone, pagine, nomme le jeton qui
manque de droits, détecte l'enregistrement A qui bloque un CNAME et refuse
de l'effacer sans qu'on le demande.

Mais elle prend une `TunnelIngressRule`, et n'avait qu'UN SEUL appelant :
un bouton dans l'écran de détail d'un tunnel, règle par règle. Côté
domaines, `domain_create` créait une ligne en base puis affichait
« Configurez vos DNS » — aucun appel réseau, aucun signal. Un domaine
ajouté depuis l'écran des domaines ne déclenchait donc jamais rien, quel
que soit l'état du compte Cloudflare.

Les deux objets ne se connaissaient pas. Ce module les relie.

POURQUOI UN BOUTON, ET NON LA CRÉATION DU DOMAINE

Propager écrit dans le DNS de production de l'exploitant. Le déclencher
en effet de bord d'un formulaire d'enregistrement ferait partir une
écriture chez Cloudflare au moment où l'on croit seulement noter un nom.
Un geste explicite, nommé, est ce que l'exploitant peut comprendre et
refuser.

CE QU'ON NE DEVINE PAS

Le TUNNEL quand il y en a plusieurs, et le SERVICE LOCAL quand aucune
règle n'existe encore. Inventer « http://localhost:8000 » poserait une
règle d'ingress qui répond 502 : le DNS serait parfait, le nom
joignable, et le site répondrait une erreur de passerelle. On préfère
dire ce qui manque.
"""

from collections import Counter

from .tunnel_service import LIBELLE_REMPLACER_DOMAINE, sync_tunnel_dns


def tunnel_pour_propager(company):
    """Le tunnel par lequel propager un domaine, ou (None, raison).

    La raison est une PHRASE EXPLOITABLE, jamais None silencieux : sans
    elle, l'exploitant lit « échec » et n'a aucun moyen de savoir s'il
    manque un tunnel, un compte ou un jeton.

    PLUSIEURS TUNNELS NE SE DÉPARTAGENT PAS TOUT SEULS. En choisir un au
    hasard poserait la route sur le mauvais connecteur : le DNS serait
    correct et le nom répondrait « erreur 1033 », ce qui ressemble
    exactement à un DNS absent.
    """
    from .models_domains import CloudflareTunnel

    tunnels = list(CloudflareTunnel.objects.filter(
        company=company, is_active=True,
        cloudflare_account__isnull=False,
    ).select_related('cloudflare_account'))

    if not tunnels:
        # On distingue les deux manques : « aucun tunnel » et « un tunnel
        # sans compte » se réparent dans deux écrans différents.
        sans_compte = CloudflareTunnel.objects.filter(
            company=company, is_active=True,
            cloudflare_account__isnull=True).first()
        if sans_compte is not None:
            return None, (
                f"Le tunnel « {sans_compte.name} » n'est relié à aucun "
                "compte Cloudflare. Ouvrez Sites web ▸ Tunnels ▸ "
                f"{sans_compte.name} ▸ Modifier et renseignez le champ "
                "« Compte Cloudflare ».")
        return None, ("Aucun tunnel Cloudflare actif pour cette "
                      "entreprise. Créez-le dans Sites web ▸ Tunnels.")

    if len(tunnels) > 1:
        noms = ', '.join(t.name for t in tunnels)
        return None, (
            f"Cette entreprise a plusieurs tunnels actifs ({noms}). Orion "
            "ne choisit pas à votre place : ajoutez la règle depuis "
            "l'écran du tunnel voulu, puis synchronisez son DNS.")

    return tunnels[0], ''


def service_de_l_erp(tunnel):
    """Le service local où Django écoute, lu sur les règles — ou '' si inconnu.

    SÉPARÉE DE `service_par_defaut` PARCE QUE SON SILENCE A UN SENS. Ce que
    `service_par_defaut` rend quand aucune règle ne désigne l'ERP — le
    service le plus fréquent — est un pis-aller acceptable pour CRÉER une
    règle : mieux vaut un port déjà utilisé qu'un port inventé. Mais c'est
    une référence sans valeur pour JUGER une règle existante : comparer un
    service à un pis-aller ferait dire à Orion « corrigez ceci vers cela »
    en désignant une adresse qu'il a lui-même tirée au sort.

    Rendre '' est donc la bonne réponse, et non un échec : on ne sait pas
    où Django écoute, on se tait, plutôt que d'envoyer l'exploitant
    corriger une règle qui marchait vers un port qui ne marchera pas.
    """
    from .hote_de_l_erp import est_l_hote_de_l_erp

    for regle in tunnel.ingress_rules.all():
        if (est_l_hote_de_l_erp(regle.hostname or '')
                and (regle.service or '').strip()):
            return regle.service.strip()
    return ''


def _normaliser_service(valeur):
    """Un service comparable : « http://Localhost:9000/ » == « http://localhost:9000 »."""
    return (valeur or '').strip().rstrip('/').lower()


def avertissement_de_route(regle, website_domain, tunnel):
    """Une règle existante envoie-t-elle ce domaine ailleurs que sur Orion ?

    LE DNS N'EST QUE LA MOITIÉ DU CHEMIN, et c'est le défaut que ceci
    corrige. `propager_le_domaine` RÉUTILISE une règle déjà posée pour ce
    nom d'hôte — à raison, car deux règles pour un même nom rendent
    l'ingress ambigu. Mais elle ne regardait jamais VERS QUOI cette règle
    pointe. Le cas réel : « siecle.shop » existait déjà, dirigé vers
    « http://localhost:5173 », le serveur de développement de Vite. Le
    CNAME pouvait donc être écrit parfaitement, le tunnel répondre, et la
    requête n'atteindre jamais Django — un domaine joignable, et aucune
    page. L'exploitant voyait « Enregistrement DNS CNAME créé », croyait
    l'affaire close, et n'avait aucun moyen de relier ce succès au site
    resté blanc.

    ON AVERTIT, ON NE CORRIGE PAS. Changer le service d'une règle existante
    est une décision : ce port dessert peut-être autre chose, et l'écraser
    sous couvert de « propager un DNS » déplacerait la panne ailleurs, sans
    trace. On nomme donc l'écart et le geste qui le répare.

    ON NE PARLE QUE DES SITES LIVRÉS EN FICHIERS, parce que là seulement
    l'écart est une CERTITUDE et non un soupçon : un dossier sur le disque
    ne peut être servi que par le processus qui le lit, donc par Orion. Pour
    un site rendu autrement, un service différent peut être parfaitement
    voulu, et avertir reviendrait à crier au loup à chaque propagation.
    """
    site = getattr(website_domain, 'website', None)
    if site is None or not (getattr(site, 'dossier_statique', '') or '').strip():
        return ''

    attendu = service_de_l_erp(tunnel)
    if not attendu:
        return ''

    actuel = (regle.service or '').strip()
    if _normaliser_service(actuel) == _normaliser_service(attendu):
        return ''

    return (
        f" Attention : la route de « {regle.hostname} » dans le tunnel pointe "
        f"vers {actuel or '(vide)'}, alors que ce site est livré en fichiers "
        f"(dossier « {site.dossier_statique} ») et ne peut être servi que par "
        f"Orion, sur {attendu}. Tant que cette route n'est pas corrigée puis "
        "publiée, le domaine répondra sans afficher aucune page. Corrigez le "
        "service de la règle depuis l'écran du tunnel, puis publiez l'ingress "
        "chez Cloudflare.")


def service_par_defaut(tunnel):
    """Le service local à reprendre pour une nouvelle règle, ou (None, raison).

    LU SUR LES RÈGLES EXISTANTES, JAMAIS INVENTÉ. Le port de gunicorn
    change d'une installation à l'autre. Écrire « http://localhost:8000 »
    par défaut poserait une règle qui répond 502 — et un 502 derrière un
    DNS correct est beaucoup plus difficile à diagnostiquer qu'un nom qui
    ne résout pas.

    L'ERP D'ABORD, et c'est le point important. Un site géré par Orion —
    qu'il soit rendu depuis la base ou servi depuis son dossier — est servi
    PAR ORION : son nom d'hôte doit donc arriver là où Django écoute, et
    nulle part ailleurs. La configuration réelle de l'exploitant montrait
    « siecle.shop » dirigé vers le port 5173, celui du serveur de
    développement de Vite : la requête n'atteignait jamais Django, et le
    site livré ne pouvait pas être servi — un nom qui résout, un tunnel qui
    répond, et aucune page.

    À défaut de règle pour l'ERP, le plus FRÉQUENT, et non le premier : une
    installation a souvent une règle particulière (un service annexe, un
    port de test) à côté de plusieurs règles qui pointent vers l'ERP.
    Prendre le premier venu tomberait sur l'exception une fois sur deux —
    et quand tous les services diffèrent, comme ici, « le plus fréquent »
    ne départage rien du tout.
    """
    service = service_de_l_erp(tunnel)
    if service:
        return service, ''

    regles = list(tunnel.ingress_rules.all())
    services = [regle.service for regle in regles
                if (regle.service or '').strip()]
    if not services:
        return None, (
            f"Le tunnel « {tunnel.name} » n'a encore aucune règle : Orion "
            "ne peut pas deviner vers quel service local pointer. Créez la "
            "première règle depuis l'écran du tunnel, puis revenez ici.")
    return Counter(services).most_common(1)[0][0], ''


def propager_le_domaine(website_domain, remplacer=False, user=None):
    """Pose la route du domaine puis écrit son CNAME. Rend (succès, message).

    L'ORDRE COMPTE : la règle d'ingress d'abord, le DNS ensuite. Un CNAME
    sans route donne « erreur 1033 » — un nom qui répond, mais pas le
    site, ce qui se diagnostique bien plus mal qu'un nom muet.

    IDEMPOTENT. Une règle existante pour ce nom d'hôte est RÉUTILISÉE et
    non dupliquée : deux règles pour le même nom rendent l'ingress
    ambigu, et c'est la première dans l'ordre qui gagne — donc pas
    forcément celle qu'on vient de poser.

    MAIS RÉUTILISER N'EST PAS APPROUVER, et c'est ce qui manquait. Une
    règle déjà posée n'était jamais examinée : « siecle.shop » dirigé vers
    le port de Vite recevait un CNAME parfait et n'affichait aucune page,
    sous un message de succès. `avertissement_de_route` regarde désormais
    où cette règle mène, et le dit — sans la corriger : voir sa docstring.
    """
    from .domain_services import log_domain_action

    hostname = (website_domain.domain or '').strip().rstrip('.').lower()
    if not hostname:
        return False, "Ce domaine n'a pas de nom d'hôte."

    tunnel, raison = tunnel_pour_propager(website_domain.company)
    if tunnel is None:
        log_domain_action(website_domain, 'dns_propagated', raison, 'error', user)
        return False, raison

    regle = tunnel.ingress_rules.filter(hostname=hostname).first()
    if regle is None:
        service, raison = service_par_defaut(tunnel)
        if service is None:
            log_domain_action(website_domain, 'dns_propagated', raison, 'error',
                              user)
            return False, raison
        regle = tunnel.ingress_rules.create(
            # Pas de « tunnel=tunnel » : le gestionnaire lie deja la
            # regle, et le repasser leve « got multiple values ».
            website=website_domain.website,
            hostname=hostname,
            service=service,
            # APRÈS les règles existantes. L'ordre décide quelle route
            # gagne quand deux motifs se recouvrent : passer devant
            # détournerait un nom déjà servi.
            order=(tunnel.ingress_rules.count() or 0) + 1,
            is_active=True,
        )

    # Le libellé du bouton de remplacement de CET écran, et non celui de
    # l'écran du tunnel : le refus le cite mot pour mot.
    succes, message = sync_tunnel_dns(
        regle, remplacer=remplacer,
        libelle_remplacement=LIBELLE_REMPLACER_DOMAINE)

    # L'avertissement est joint DANS LES DEUX CAS, succès comme échec, et
    # c'est délibéré. En cas de succès il empêche de croire l'affaire close ;
    # en cas d'échec il évite de réparer le DNS pour découvrir ensuite qu'il
    # restait une seconde chose à faire. Les deux ruptures sont
    # indépendantes : l'une n'attend pas que l'autre soit levée.
    message = f"{message}{avertissement_de_route(regle, website_domain, tunnel)}"

    # ─── PROPAGER, C'EST VÉRIFIER ────────────────────────────────────────
    #
    # LE DÉFAUT CORRIGÉ, mesuré sur « s-peace.com » le 30/12/2026.
    #
    # Cette fonction écrivait la règle d'ingress ET l'enregistrement DNS,
    # puis rendait « succès » sans toucher au statut de la fiche. Or
    # `HotesDesSitesMiddleware` n'autorise un hôte que si sa fiche est
    # `active` OU `dns_verified`. Un domaine propagé avec succès restait
    # donc refusé : Django répondait **400 DisallowedHost** sur un domaine
    # dont Orion venait lui-même de poser le DNS et la route.
    #
    # ET AUCUN AUTRE BOUTON NE POUVAIT LE DÉBLOQUER. Vérifié sur tout
    # `apps/websites` : le seul écrivain de `status='active'` est
    # `mark_ssl_active`, qui l'exige déjà `dns_verified` ; et
    # `check_dns_record` cherche, pour un domaine RACINE, un TXT
    # « _orion-verification.<domaine> » que rien ne publie — et, pour un
    # sous-domaine, un CNAME que l'aplatissement de Cloudflare rend
    # invisible à l'apex. Les deux branches échouent. Le domaine était
    # donc irrécupérable depuis l'interface, et seule une écriture en
    # base pouvait le sauver.
    #
    # POURQUOI C'EST LÉGITIME ET NON UN CONTOURNEMENT
    #
    # La vérification DNS existe pour prouver qu'on maîtrise le domaine.
    # Ici, Orion vient D'ÉCRIRE dans sa zone, avec le jeton du compte
    # Cloudflare de l'exploitant. Cette écriture EST la preuve — aller la
    # redemander à un résolveur public ne prouverait rien de plus, et
    # échoue pour les raisons ci-dessus. Le geste reste délibéré : seul un
    # POST sur le bouton « Propager » passe par ici.
    #
    # ON NE MET PAS « active » : ce statut porte aussi le SSL, que
    # `mark_ssl_active` décide. « dns_verified » dit exactement ce qui
    # vient de se passer, et suffit à lever le refus d'hôte.
    if succes:
        from django.utils import timezone

        champs = ['dns_verified', 'dns_verified_at', 'last_error']
        website_domain.dns_verified = True
        website_domain.dns_verified_at = timezone.now()
        website_domain.last_error = ''
        # Un domaine déjà « active » ne redescend pas d'un cran.
        if website_domain.status != 'active':
            website_domain.status = 'dns_verified'
            champs.append('status')
        website_domain.save(update_fields=champs)

    log_domain_action(website_domain, 'dns_propagated', message,
                      'success' if succes else 'error', user)
    return succes, message
