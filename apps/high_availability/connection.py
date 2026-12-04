"""Diagnostic de la liaison avec un serveur Orion.

Ce module ne relie plus rien de lui-même : c'est `liaison.py` qui mène le
geste. Il ne reste ici que le DIAGNOSTIC, et il reste parce qu'il a de la
valeur quel que soit le mécanisme de liaison au-dessus.

Le diagnostic ci-dessous existe parce que six causes très différentes
produisent le même symptôme — « le serveur ne répond pas » — et que les
distinguer à l'œil coûte des heures : nom de domaine qui ne résout pas,
service arrêté, domaine absent d'ALLOWED_HOSTS (400), clé de grappe
différente (403), connecteur Cloudflare absent (530), ou proxy debout devant
une application tombée (502).

Il relève aussi le `node_id` **depuis le serveur lui-même**. C'est essentiel :
`HAActiveNodeWriteProtectionMiddleware` compare l'identité locale au verrou de
grappe. Un identifiant qui diffère de celui que la machine porte réellement
donne un serveur qui refuse toutes les écritures sans que rien n'explique
pourquoi.
"""

import socket
from urllib.parse import urlsplit

import requests

from apps.high_availability.models import OrionHANode

DELAI_SECONDES = 6


def normaliser_base_url(brut):
    """Retourne (origine, hôte). Le chemin est volontairement écarté.

    L'adresse d'un nœud est une ORIGINE, pas une page : elle sert de préfixe à
    « /ha/health/ ». Coller l'URL d'une page de l'ERP — réflexe naturel de qui
    copie sa barre d'adresse — produisait sinon une sonde absurde du genre
    « …/orion-admin/ha/nodes/2/ha/public-health/ », un 404, et un message
    accusant le serveur distant d'être antérieur au module de haute
    disponibilité au lieu de désigner la saisie. Constaté en production.

    Un déploiement sous sous-chemin n'existe pas : les URL de l'ERP sont
    montées à la racine. Écarter le chemin est donc toujours correct, et
    `chemin_ignore()` permet de le signaler plutôt que de le faire en silence.
    """
    valeur = (brut or '').strip()
    if not valeur:
        return '', ''
    if '://' not in valeur:
        valeur = f'https://{valeur}'
    decoupe = urlsplit(valeur)
    hote = (decoupe.hostname or '').strip('.').lower()
    if not hote:
        return '', ''
    return f'{decoupe.scheme}://{decoupe.netloc}', hote


def hote_du_noeud(node):
    """Hôte d'un serveur, tiré de l'adresse à laquelle on le joint.

    Remplace la déduction par convention de nommage : l'hôte d'un serveur est
    simplement celui de son adresse. Deux serveurs peuvent donc enfin vivre
    sur deux domaines sans rapport — ce que la convention « serveur{n}.base »
    interdisait, puisqu'elle supposait un domaine commun à toute la grappe.

    Défini ici, et non dans `liaison.py`, parce que `mesh.py` en a besoin
    aussi : le passer par `liaison` créerait un cycle d'imports entre le
    calcul du réseau privé et le geste de liaison qui s'en sert.
    """
    if node is None:
        return ''
    _url, hote = normaliser_base_url(getattr(node, 'base_url', '') or '')
    return hote


def chemin_ignore(brut):
    """Partie de l'adresse saisie qui a été écartée, vide s'il n'y en a pas."""
    valeur = (brut or '').strip()
    if not valeur:
        return ''
    if '://' not in valeur:
        valeur = f'https://{valeur}'
    decoupe = urlsplit(valeur)
    reste = decoupe.path.rstrip('/')
    if decoupe.query:
        reste = f'{reste}?{decoupe.query}'
    return reste


def _etape(nom, ok, detail, remede=''):
    return {'name': nom, 'ok': ok, 'detail': detail, 'remedy': remede}


def _diagnostic_reseau(exc, hote):
    """Traduit une exception requests en cause probable et en remède.

    Sans cette traduction, l'interface affichait la représentation brute de
    l'exception — illisible, et identique pour des causes qui n'ont rien à
    voir entre elles.
    """
    if isinstance(exc, requests.exceptions.SSLError):
        return (
            'Certificat TLS refusé.',
            f'Le certificat de {hote} est invalide ou expiré. En interne, '
            'utilisez http:// plutôt que https://.',
        )
    if isinstance(exc, requests.exceptions.ConnectTimeout):
        return (
            f'Aucune réponse de {hote} dans le délai imparti.',
            'Un pare-feu filtre probablement la connexion : rien ne répond, '
            'et rien ne refuse non plus.',
        )
    if isinstance(exc, requests.exceptions.ReadTimeout):
        return (
            'Connexion établie, mais le serveur ne répond pas.',
            "L'application est probablement bloquée ou saturée. Vérifiez "
            'orion-backend sur ce serveur.',
        )
    if isinstance(exc, requests.exceptions.ConnectionError):
        return (
            f'Connexion refusée par {hote}.',
            'Le nom résout bien, mais rien n\'écoute sur ce port : Nginx ou '
            'orion-backend est arrêté sur ce serveur.',
        )
    return (f'Échec réseau : {exc}', '')


def _interpreter_code(code, url):
    """Cause probable d'un code HTTP inattendu sur un point de santé."""
    if code == 400:
        return (
            "Le serveur rejette son propre nom de domaine (400).",
            'Son domaine manque à ALLOWED_HOSTS. Renseignez ORION_NODE_DOMAIN '
            'dans son .env et redémarrez orion-backend.',
        )
    if code in (401, 403):
        return (
            'Accès refusé au point de santé public (403).',
            'Une protection en amont (Cloudflare Access, règle WAF) bloque '
            'la requête avant Orion.',
        )
    if code == 404:
        return (
            "Le serveur répond, mais n'expose pas le point de santé Orion.",
            f"Soit {url} ne pointe pas vers un Orion ERP, soit sa version est "
            'antérieure au module de haute disponibilité : mettez-le à jour.',
        )
    if code in (502, 503, 504):
        return (
            f'Le proxy répond, pas l\'application ({code}).',
            'Nginx est debout mais orion-backend est arrêté ou en échec sur '
            'ce serveur.',
        )
    if code == 530:
        return (
            'Cloudflare ne trouve aucun connecteur (530).',
            'Le tunnel de ce serveur est arrêté : démarrez cloudflared.',
        )
    return (f'Réponse inattendue : HTTP {code}.', '')


def diagnose_node_connection(base_url, node=None, cle=None):
    """Éprouve la liaison avec un serveur Orion, étape par étape.

    Retourne un dictionnaire avec `steps` (la liste des contrôles), `payload`
    (le bilan de santé distant si obtenu), `node_id` (relevé sur le serveur)
    et `ok` (tous les contrôles bloquants sont passés).

    `node` sert à exclure le nœud courant du contrôle d'unicité : sans lui,
    tester un serveur déjà enregistré signalerait son propre identifiant
    comme déjà pris.

    `cle` est la clé à présenter. Elle existe pour le cas qui compte le plus :
    la PREMIÈRE liaison, où la clé vient d'être collée depuis un jeton et
    n'est pas encore celle de ce serveur. Sans ce paramètre, le diagnostic
    éprouvait la liaison avec l'ancienne clé — et rapportait un échec
    d'authentification sur un jeton parfaitement valide. Omise, c'est la clé
    de la grappe qui sert.
    """
    etapes = []
    payload = None
    node_id = ''
    identite_ok = False

    url, hote = normaliser_base_url(base_url)
    if not hote:
        etapes.append(_etape(
            'Adresse du serveur', False,
            'Adresse vide ou illisible.',
            'Indiquez le sous-domaine du serveur, par exemple '
            'serveur2.exemple.fr.',
        ))
        return {'steps': etapes, 'payload': None, 'node_id': '', 'ok': False,
                'identity_ok': False, 'url': url}

    # Signalé, pas corrigé en silence : l'exploitant doit savoir que le champ
    # attend une origine, sinon il recollera la même URL de page la fois
    # suivante.
    ecarte = chemin_ignore(base_url)
    if ecarte:
        etapes.append(_etape(
            'Adresse du serveur', True,
            f'{url} (hôte : {hote})',
            f'Le chemin « {ecarte} » a été ignoré : ce champ attend l\'adresse '
            "d'un serveur, pas celle d'une page. Corrigez-le pour éviter toute "
            'ambiguïté.',
        ))
    else:
        etapes.append(_etape('Adresse du serveur', True, f'{url} (hôte : {hote})'))

    # ── Résolution du nom ────────────────────────────────────────────────────
    try:
        socket.getaddrinfo(hote, None)
        etapes.append(_etape('Résolution DNS', True, f'{hote} résout correctement.'))
    except socket.gaierror as exc:
        etapes.append(_etape(
            'Résolution DNS', False,
            f'{hote} ne résout pas ({exc.strerror or exc}).',
            "Vérifiez l'orthographe du nom, ou créez l'enregistrement DNS "
            'correspondant.',
        ))
        return {'steps': etapes, 'payload': None, 'node_id': '', 'ok': False,
                'identity_ok': False, 'url': url}

    # ── Point de santé public : prouve qu'un Orion répond ───────────────────
    try:
        reponse = requests.get(f'{url}/ha/public-health/', timeout=DELAI_SECONDES)
    except requests.RequestException as exc:
        detail, remede = _diagnostic_reseau(exc, hote)
        etapes.append(_etape('Joignabilité', False, detail, remede))
        return {'steps': etapes, 'payload': None, 'node_id': '', 'ok': False,
                'identity_ok': False, 'url': url}

    if reponse.status_code != 200:
        detail, remede = _interpreter_code(reponse.status_code, url)
        etapes.append(_etape('Joignabilité', False, detail, remede))
        return {'steps': etapes, 'payload': None, 'node_id': '', 'ok': False,
                'identity_ok': False, 'url': url}

    try:
        public = reponse.json()
    except ValueError:
        etapes.append(_etape(
            'Joignabilité', False,
            'Le serveur répond, mais pas en JSON.',
            f'{url} sert probablement autre chose qu\'un Orion ERP — une page '
            'de maintenance ou un portail captif, par exemple.',
        ))
        return {'steps': etapes, 'payload': None, 'node_id': '', 'ok': False,
                'identity_ok': False, 'url': url}

    node_id = (public.get('node_id') or '').strip()
    etapes.append(_etape(
        'Joignabilité', True,
        f"Orion répond — identifiant « {node_id or 'inconnu'} », rôle déclaré "
        f"« {public.get('role', '?')} ».",
    ))

    # ── Clé de la grappe ─────────────────────────────────────────────────────
    if cle is not None:
        secret_local = (cle or '').strip()
    else:
        from apps.high_availability.models import OrionHASettings
        secret_local = OrionHASettings.get_solo().cle_grappe

    if not secret_local:
        etapes.append(_etape(
            'Clé de la grappe', False,
            "Aucune clé n'a été fournie pour joindre ce serveur.",
            'Collez le jeton de liaison affiché par le serveur en place, ou sa '
            'clé de grappe.',
        ))
    else:
        try:
            prive = requests.get(
                f'{url}/ha/health/',
                headers={'X-Orion-HA-Secret': secret_local},
                timeout=DELAI_SECONDES,
            )
        except requests.RequestException as exc:
            detail, remede = _diagnostic_reseau(exc, hote)
            etapes.append(_etape('Clé de la grappe', False, detail, remede))
            prive = None

        if prive is not None:
            if prive.status_code == 200:
                try:
                    payload = prive.json()
                except ValueError:
                    payload = None
                etapes.append(_etape(
                    'Clé de la grappe', True,
                    'Le serveur distant accepte cette clé.',
                ))
            elif prive.status_code == 403:
                etapes.append(_etape(
                    'Clé de la grappe', False,
                    'Le serveur distant refuse cette clé (403).',
                    'Le jeton vient peut-être d\'un autre serveur, ou la clé de '
                    'la grappe a été régénérée depuis qu\'il a été copié. '
                    'Reprenez le jeton sur la page « Clé de liaison » du '
                    'serveur en place.',
                ))
            else:
                detail, remede = _interpreter_code(prive.status_code, url)
                etapes.append(_etape('Clé de la grappe', False, detail, remede))

    # ── Identité : unicité de l'identifiant relevé ──────────────────────────
    if not node_id:
        etapes.append(_etape(
            'Identité du serveur', False,
            "Le serveur ne communique pas d'identifiant.",
            "Ouvrez sa page « Clé de liaison » : l'identifiant y est engendré "
            'tout seul au premier affichage. Un serveur qui n\'en a pas est '
            'resté sur une version antérieure.',
        ))
    else:
        doublon = OrionHANode.objects.filter(node_id=node_id)
        if node is not None and node.pk:
            doublon = doublon.exclude(pk=node.pk)
        existant = doublon.first()
        if existant:
            etapes.append(_etape(
                'Identité du serveur', False,
                f"L'identifiant « {node_id} » est déjà pris par "
                f'« {existant.name} ».',
                'Deux serveurs ne peuvent pas partager un identifiant : la '
                'protection en écriture ne saurait plus lequel a la main. '
                'Cela arrive quand une machine a été clonée depuis une autre. '
                'Renommez-la depuis sa page « Clé de liaison ».',
            ))
        else:
            identite_ok = True
            etapes.append(_etape(
                'Identité du serveur', True,
                f'Identifiant « {node_id} », relevé sur le serveur lui-même.',
            ))

    # ── État de la base, informatif mais décisif pour la bascule ────────────
    if payload:
        lecture_seule = payload.get('read_only')
        retard = payload.get('replication_lag_seconds')
        role_bdd = payload.get('database_role', 'inconnu')

        if payload.get('database') != 'ok':
            etapes.append(_etape(
                'Base de données', False,
                'Le serveur ne joint pas sa propre base.',
                'Vérifiez MySQL sur ce serveur : il ne pourra jamais prendre '
                'la main dans cet état.',
            ))
        elif lecture_seule is False:
            etapes.append(_etape(
                'Base de données', False,
                f'Base inscriptible (rôle « {role_bdd} »).',
                'Un serveur secondaire doit être en lecture seule. Deux bases '
                'inscriptibles finissent par diverger et ne se fusionnent '
                'pas. Passez-la en réplica avant de la raccorder.',
            ))
        else:
            detail = f'Base joignable, rôle « {role_bdd} »'
            detail += f', retard de réplication {retard} s.' if retard is not None else ', retard inconnu.'
            etapes.append(_etape('Base de données', True, detail))

    return {
        'steps': etapes,
        'payload': payload,
        'node_id': node_id,
        'ok': all(e['ok'] for e in etapes),
        'identity_ok': identite_ok,
        'url': url,
    }


def prochain_rang_libre():
    """Rang de préséance suivant, pour pré-remplir le formulaire."""
    dernier = OrionHANode.objects.order_by('-priority').first()
    return (dernier.priority + 1) if dernier else 1
