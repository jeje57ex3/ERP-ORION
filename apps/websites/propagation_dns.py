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

from .tunnel_service import sync_tunnel_dns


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


def service_par_defaut(tunnel):
    """Le service local à reprendre pour une nouvelle règle, ou (None, raison).

    LU SUR LES RÈGLES EXISTANTES, JAMAIS INVENTÉ. Le port de gunicorn
    change d'une installation à l'autre. Écrire « http://localhost:8000 »
    par défaut poserait une règle qui répond 502 — et un 502 derrière un
    DNS correct est beaucoup plus difficile à diagnostiquer qu'un nom qui
    ne résout pas.

    Le plus FRÉQUENT, et non le premier : une installation a souvent une
    règle particulière (un service annexe, un port de test) à côté de
    plusieurs règles qui pointent toutes vers l'ERP. Prendre le premier
    venu tomberait sur l'exception une fois sur deux.
    """
    services = [regle.service for regle in tunnel.ingress_rules.all()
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

    succes, message = sync_tunnel_dns(regle, remplacer=remplacer)
    log_domain_action(website_domain, 'dns_propagated', message,
                      'success' if succes else 'error', user)
    return succes, message
