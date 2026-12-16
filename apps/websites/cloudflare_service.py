"""
apps/websites/cloudflare_service.py — Service de connexion Cloudflare pour Orion ERP

Fonctions pour :
- Tester un token API Cloudflare
- Récupérer les infos du compte
- Lister les zones (domaines)
- Vérifier les permissions du token
"""

from __future__ import annotations
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .models_domains import CloudflareAccount

CF_BASE = 'https://api.cloudflare.com/client/v4'


def _headers(api_token: str) -> dict:
    # .strip() : un jeton copié depuis le dashboard arrive souvent avec une
    # espace ou un retour à la ligne, qui rend l'en-tête Authorization
    # invalide et fait répondre « Token invalide » sans autre explication.
    return {
        'Authorization': f'Bearer {(api_token or "").strip()}',
        'Content-Type': 'application/json',
    }


#: Codes d'erreur Cloudflare qui signalent un defaut de DROIT, et non une
#: requete mal formee. Ils arrivent avec des statuts HTTP variables -- 400,
#: 401 ou 403 selon l'endpoint -- d'ou l'inutilite de ne tester que le
#: statut.
CODES_DE_REFUS = {1001, 9109, 10000, 10001}

#: Fragments de message qui disent la meme chose, pour les cas ou Cloudflare
#: ne renvoie aucun code exploitable. En minuscules.
MESSAGES_DE_REFUS = ('not authorized', 'unauthorized', 'authentication error',
                     'forbidden', 'permission')


def est_un_refus_de_droit(reponse, data: dict) -> bool:
    """Vrai quand Cloudflare refuse FAUTE DE DROIT, et non pour autre chose.

    POURQUOI TROIS SIGNAUX. Tester le seul statut HTTP laissait passer le
    cas le plus frequent : sur /cfd_tunnel/..., Cloudflare repond « Not
    authorized » avec un statut qui n'est pas 403. Le message d'aide ne
    s'affichait alors pas, et l'exploitant lisait « Not authorized » sans
    savoir QUELLE permission ajouter ni ou.

    Le code precedent ecrivait « r.status_code in (403, 9109) » : 9109 est
    un code d'erreur Cloudflare, jamais un statut HTTP. Les deux registres
    etaient melanges, et la moitie de la condition ne pouvait pas se
    realiser.
    """
    if getattr(reponse, 'status_code', None) in (401, 403):
        return True
    for erreur in (data.get('errors') or []):
        if not isinstance(erreur, dict):
            continue
        if erreur.get('code') in CODES_DE_REFUS:
            return True
        message = str(erreur.get('message', '')).lower()
        if any(fragment in message for fragment in MESSAGES_DE_REFUS):
            return True
    return False


#: L'explication a donner quand le droit manque. Elle nomme le piege
#: central : le jeton qui ecrit le DNS n'a PAS forcement le droit sur les
#: tunnels. Ce sont deux permissions distinctes, sur deux objets distincts
#: (une zone, un compte) -- un jeton taille pour le DNS fonctionne donc
#: parfaitement pour la propagation et echoue ici.
AIDE_PERMISSION_TUNNEL = (
    "Le jeton d'API doit porter « Account > Cloudflare Tunnel > Edit ». "
    "Attention : ce n'est PAS la même permission que celle du DNS "
    "(« Zone > DNS > Edit »). Un jeton qui écrit vos enregistrements DNS "
    "sans problème peut être refusé ici. Ajoutez la permission dans "
    "Cloudflare ▸ My Profile ▸ API Tokens ▸ votre jeton ▸ Edit, puis "
    "retestez la connexion du compte dans Orion."
)


#: La soeur de la precedente, pour les ECRITURES DNS. Elle existe separement
#: parce que la permission n'est pas la meme et ne se trouve pas au meme
#: endroit dans l'interface de Cloudflare : renvoyer l'exploitant vers
#: « Account > Cloudflare Tunnel » alors que c'est son droit sur la ZONE qui
#: manque lui ferait ajouter une permission sans effet, et conclure que le
#: message ment.
#:
#: LE SYMPTOME QUI DESIGNE CE CAS : toutes les LECTURES passent -- les zones
#: se listent, les enregistrements se lisent, la configuration du tunnel
#: s'affiche -- et seules les ECRITURES echouent. C'est la signature d'un
#: jeton qui porte « Zone > DNS > Read » sans « Edit ».
AIDE_PERMISSION_DNS = (
    "Le jeton d'API doit porter « Zone > DNS > Edit » sur cette zone. "
    "Si vos lectures fonctionnent (les zones s'affichent, les "
    "enregistrements se lisent) mais que l'écriture est refusée, le jeton "
    "n'a que « Read » : ce sont deux permissions distinctes. Attention, ce "
    "n'est pas non plus la même que celle des tunnels "
    "(« Account > Cloudflare Tunnel > Edit »). Corrigez-la dans Cloudflare "
    "▸ My Profile ▸ API Tokens ▸ votre jeton ▸ Edit, vérifiez que la zone "
    "est bien incluse dans « Zone Resources », puis retestez."
)


def _diagnostic_forme_jeton(api_token: str) -> str:
    """Message d'erreur quand le jeton n'a visiblement pas la bonne forme.

    Cloudflare expose deux objets très différents, souvent confondus :
    un JETON D'API (My Profile > API Tokens, ~40 caractères) qui pilote
    l'API, et un JETON DE CONNECTEUR (Zero Trust > Tunnels > Install,
    plus de 150 caractères) qui sert uniquement à lancer cloudflared.
    Seul le premier est attendu ici ; le second échoue sur
    /user/tokens/verify avec un message incompréhensible.

    Retourne '' si la forme est plausible.
    """
    jeton = (api_token or '').strip()
    if not jeton:
        return 'Jeton vide.'
    if len(jeton) > 100:
        return (f'Ce jeton fait {len(jeton)} caractères : il s\'agit probablement d\'un '
                'JETON DE CONNECTEUR (Zero Trust > Tunnels > Install connector), '
                'et non d\'un JETON D\'API. Celui attendu ici se crée dans '
                'Mon profil > Jetons d\'API et fait une quarantaine de caractères.')
    if len(jeton) < 20:
        return (f'Jeton trop court ({len(jeton)} caractères) : copie probablement '
                'incomplète.')
    return ''


def test_token(api_token: str) -> dict:
    """
    Vérifie qu'un token API Cloudflare est valide et retourne les infos associées.
    Retourne : {success, account_id, email, account_name, error}
    """
    # Un jeton vide ne vaut pas un appel réseau. Les autres anomalies de forme
    # ne BLOQUENT pas : elles servent d'indice ajouté au message si le test
    # fonctionnel échoue aussi. Rejeter sur la seule apparence reproduirait le
    # bug corrigé ici — refuser un jeton qui fonctionne.
    indice_forme = _diagnostic_forme_jeton(api_token)
    if not (api_token or '').strip():
        return {'success': False, 'error': indice_forme or 'Jeton vide.'}

    try:
        import requests
        r = requests.get(f'{CF_BASE}/user/tokens/verify', headers=_headers(api_token), timeout=10)
        data = r.json()

        # /user/tokens/verify ne connaît que les jetons d'UTILISATEUR (Mon
        # profil > Jetons d'API). Un jeton de COMPTE (Gérer le compte >
        # Jetons d'API) y répond 401 « Invalid API Token » alors qu'il
        # fonctionne parfaitement sur les endpoints réels. Constaté en
        # production : /zones et /accounts répondaient 200 avec des résultats,
        # pendant que /verify refusait le même jeton — et l'ERP le rejetait
        # donc à l'enregistrement. On valide désormais sur ce que le jeton
        # FAIT, et non sur un seul endpoint de vérification.
        account_info = _get_account_info(api_token)

        if data.get('success'):
            return {
                'success': True,
                'token_status': data.get('result', {}).get('status', 'active'),
                **account_info,
            }

        if account_info.get('account_id'):
            return {
                'success': True,
                'token_status': 'account-scoped',
                **account_info,
            }

        errors = data.get('errors', [])
        msg = errors[0].get('message', 'Token invalide') if errors else 'Token invalide'
        # Le jeton echoue a la fois a la verification ET a la lecture des
        # comptes : la cause est donc reelle.
        if indice_forme:
            # Forme suspecte ET inopérant : l'indice devient l'explication la
            # plus probable (jeton de connecteur collé à la place, copie
            # tronquée).
            msg += f' — {indice_forme}'
        elif 'invalid' in msg.lower():
            msg += (" — le jeton ne permet ni de se vérifier ni de lire un compte. "
                    "Vérifiez qu'il est copié en entier, non révoqué, et qu'il porte "
                    "au moins une permission avec la ressource correspondante "
                    "sélectionnée (Account Resources ou Zone Resources).")
        return {'success': False, 'error': msg}
    except ImportError:
        return {'success': False, 'error': "Le package 'requests' n'est pas installé."}
    except Exception as exc:
        return {'success': False, 'error': f'Erreur réseau : {exc}'}


def _get_account_info(api_token: str) -> dict:
    """Récupère account_id, email, account_name depuis l'API Cloudflare."""
    try:
        import requests
        r = requests.get(f'{CF_BASE}/accounts', headers=_headers(api_token), timeout=10)
        data = r.json()
        if data.get('success') and data.get('result'):
            acc = data['result'][0]
            return {
                'account_id': acc.get('id', ''),
                'account_name': acc.get('name', ''),
            }
    except Exception:
        pass
    return {'account_id': '', 'account_name': ''}


def get_zones(api_token: str, page: int = 1) -> dict:
    """
    Retourne les zones (domaines) accessibles avec ce token.
    Retourne : {success, zones: [...], total, error}
    """
    try:
        import requests
        r = requests.get(
            f'{CF_BASE}/zones',
            params={'page': page, 'per_page': 50},
            headers=_headers(api_token),
            timeout=10,
        )
        data = r.json()
        if data.get('success'):
            return {
                'success': True,
                'zones': data.get('result', []),
                'total': data.get('result_info', {}).get('total_count', 0),
            }
        errors = data.get('errors', [])
        msg = errors[0].get('message', 'Erreur') if errors else 'Erreur'
        return {'success': False, 'zones': [], 'total': 0, 'error': msg}
    except Exception as exc:
        return {'success': False, 'zones': [], 'total': 0, 'error': str(exc)}


def get_token_permissions(api_token: str) -> list[dict]:
    """Permissions du jeton — RAREMENT LISIBLES, et il faut le dire.

    CETTE FONCTION A LONGTEMPS MENTI PAR OMISSION. Elle n'était appelée par
    personne, et son `except: pass` renvoyait une liste vide aussi bien
    quand le jeton n'avait aucune permission que lorsque Cloudflare avait
    refusé de répondre. Deux situations opposées, un seul résultat.

    POURQUOI LE REFUS EST LA NORME : `GET /user/tokens` exige
    « User > API Tokens > Read ». Un jeton créé pour piloter du DNS ne la
    porte presque jamais, et il ne peut donc pas s'interroger lui-même.
    C'est la raison pour laquelle Orion prouve le droit d'écriture en
    ÉCRIVANT (voir `tester_ecriture_dns`) plutôt qu'en lisant une liste de
    permissions : la lecture est le chemin qui n'aboutit pas.

    ON NE DEVINE PLUS LEQUEL EST LE BON JETON. L'ancienne version
    retournait les policies du PREMIER jeton actif de la liste — pas
    forcément celui qui venait de poser la question.
    """
    return lire_les_permissions(api_token).get('policies') or []


def lire_les_permissions(api_token: str) -> dict:
    """Tente la lecture et NOMME son échec. {lisible, policies, raison}."""
    import requests

    try:
        r = requests.get(f'{CF_BASE}/user/tokens',
                         headers=_headers(api_token), timeout=10)
        donnees = r.json()
    except Exception as exc:
        return {'lisible': False, 'policies': [],
                'raison': f'Cloudflare injoignable : {exc}'}

    if not donnees.get('success'):
        erreurs = donnees.get('errors') or []
        msg = (erreurs[0].get('message') if erreurs else 'refus sans message')
        return {'lisible': False, 'policies': [], 'raison': (
            f"{msg} — ce jeton ne peut pas lire sa propre définition "
            "(« User > API Tokens > Read » n'est pas coché). C'est le cas "
            "normal, et c'est pourquoi Orion prouve le droit d'écriture en "
            "écrivant.")}

    return {'lisible': True, 'policies': [], 'raison': (
        "Cloudflare a répondu, mais `GET /user/tokens` renvoie la liste des "
        "jetons de l'utilisateur, sans dire lequel pose la question : on ne "
        "peut pas en déduire les permissions de CELUI-CI.")}


def verifier_le_jeton(api_token: str) -> dict:
    """Interroge /user/tokens/verify. {valide, statut, detail}.

    CE POINT D'ACCÈS-LÀ est ouvert à tout jeton, sans permission : c'est le
    seul qui réponde toujours. Il ne dit rien des droits, mais il dit si le
    jeton est ACTIF — un jeton révoqué, expiré, ou dont la date de début
    n'est pas atteinte répond « Authentication error », exactement comme un
    jeton sans droits.
    """
    import requests

    try:
        r = requests.get(f'{CF_BASE}/user/tokens/verify',
                         headers=_headers(api_token), timeout=10)
        donnees = r.json()
    except Exception as exc:
        return {'valide': False, 'statut': '', 'identifiant': '',
                'detail': f'Cloudflare injoignable : {exc}'}

    if not donnees.get('success'):
        erreurs = donnees.get('errors') or []
        msg = erreurs[0].get('message') if erreurs else 'refus sans message'
        return {'valide': False, 'statut': 'refusé', 'identifiant': '',
                'detail': (
            f"{msg} — ce point d'accès ne demande AUCUNE permission. Un "
            "refus ici ne vient donc pas des droits : le jeton est "
            "révoqué, expiré, mal recopié, ou sa date de début n'est pas "
            "atteinte.")}

    resultat = donnees.get('result') or {}
    statut = resultat.get('status') or ''
    # L'IDENTIFIANT DU JETON N'EST PAS UN SECRET : c'est la référence
    # publique que Cloudflare affiche dans l'URL de la page du jeton. Le
    # taire laissait sans réponse la seule question qui restait — « ai-je
    # modifié LE jeton qu'Orion utilise ? » — alors que la réponse était
    # déjà dans cette réponse-ci, non lue.
    identifiant = resultat.get('id') or ''
    if statut != 'active':
        return {'valide': False, 'statut': statut, 'identifiant': identifiant,
                'detail': (
            f"Cloudflare déclare ce jeton « {statut} » et non « active ».")}
    return {'valide': True, 'statut': statut, 'identifiant': identifiant,
            'detail': 'Jeton reconnu et actif.'
                      + (f" Identifiant du jeton : {identifiant}."
                         if identifiant else '')}


def fetch_cf_tunnels(account: "CloudflareAccount") -> dict:
    """
    Récupère les Named Tunnels depuis l'API Cloudflare pour un compte donné.
    Nécessite account.account_id.
    Retourne: {success, tunnels: [{id, name, status, ...}], error}
    """
    if not account.account_id:
        return {'success': False, 'tunnels': [], 'error': "account_id manquant — testez d'abord la connexion."}
    try:
        import requests
        r = requests.get(
            f'{CF_BASE}/accounts/{account.account_id}/cfd_tunnel',
            params={'is_deleted': 'false', 'per_page': 50},
            headers=_headers(account.api_token),
            timeout=10,
        )
        data = r.json()
        if data.get('success'):
            return {'success': True, 'tunnels': data.get('result', [])}
        errors = data.get('errors', [])
        msg = errors[0].get('message', 'Erreur') if errors else 'Erreur'
        return {'success': False, 'tunnels': [], 'error': msg}
    except Exception as exc:
        return {'success': False, 'tunnels': [], 'error': str(exc)}


def fetch_tunnel_token(account: "CloudflareAccount", tunnel_id: str) -> dict:
    """
    Récupère le jeton de connecteur d'un Named Tunnel.

    C'est la seule donnée de l'API qui permette de FAIRE TOURNER un tunnel :
    lister les tunnels (fetch_cf_tunnels) et lire leur ingress
    (fetch_tunnel_ingress) renseigne l'ERP mais ne démarre rien. Sans ce jeton
    — ou sans le fichier de credentials produit par « cloudflared tunnel
    create » sur la machine d'origine — aucun connecteur ne peut se lancer,
    d'où l'impression trompeuse qu'un compte Cloudflare connecté suffit.

    Le jeton d'API du compte doit porter la permission
    « Cloudflare Tunnel: Edit » ; en lecture seule, Cloudflare refuse cet
    endpoint.

    Retourne: {success, token, error}
    """
    if not account.account_id:
        return {'success': False, 'token': '', 'error': "account_id manquant — testez d'abord la connexion."}
    if not tunnel_id:
        return {'success': False, 'token': '', 'error': 'ID de tunnel manquant.'}
    try:
        import requests
        r = requests.get(
            f'{CF_BASE}/accounts/{account.account_id}/cfd_tunnel/{tunnel_id}/token',
            headers=_headers(account.api_token),
            timeout=10,
        )
        data = r.json()
        if data.get('success'):
            token = data.get('result') or ''
            if not token:
                return {'success': False, 'token': '', 'error': 'Réponse de l\'API sans jeton.'}
            return {'success': True, 'token': token}
        errors = data.get('errors', [])
        msg = errors[0].get('message', 'Erreur') if errors else 'Erreur'
        return {'success': False, 'token': '', 'error': msg}
    except Exception as exc:
        return {'success': False, 'token': '', 'error': str(exc)}


def fetch_tunnel_ingress(account: "CloudflareAccount", tunnel_id: str) -> dict:
    """
    Récupère les règles d'ingress d'un Named Tunnel depuis l'API Cloudflare.
    Retourne: {success, ingress: [{hostname, service}], source, error}

    `source` VENAIT DÉJÀ DANS CETTE RÉPONSE ET ÉTAIT JETÉ. Cloudflare
    indique si la configuration qu'il renvoie est celle que le connecteur
    applique (« cloudflare ») ou si ce connecteur lit son propre config.yml
    (« local »), auquel cas tout ce qu'Orion publie ici est ignoré. Sans ce
    champ, le diagnostic d'un hôte déclarait « la route figure dans la
    configuration distante » — vert — alors que le connecteur ne la lisait
    pas : il validait le maillon qui ne compte pas.
    """
    try:
        import requests
        r = requests.get(
            f'{CF_BASE}/accounts/{account.account_id}/cfd_tunnel/{tunnel_id}/configurations',
            headers=_headers(account.api_token),
            timeout=10,
        )
        data = r.json()
        if data.get('success'):
            resultat = data.get('result', {}) or {}
            config = resultat.get('config', {}) or {}
            ingress = [
                {'hostname': item.get('hostname', ''), 'service': item.get('service', '')}
                for item in config.get('ingress', [])
                if item.get('hostname')  # ignore le catch-all sans hostname
            ]
            return {'success': True, 'ingress': ingress,
                    'source': resultat.get('source', '') or ''}
        return {'success': False, 'ingress': [], 'source': '',
                'error': 'Config ingress introuvable via API.'}
    except Exception as exc:
        return {'success': False, 'ingress': [], 'error': str(exc)}


def lire_configuration(account: "CloudflareAccount", tunnel_id: str) -> dict:
    """Lit la configuration distante BRUTE d'un tunnel, sans rien filtrer.

    Distincte de fetch_tunnel_ingress(), qui ne retourne que les couples
    hostname/service pour l'affichage et JETTE tout le reste : le catch-all
    final (entree sans hostname), les eventuels « path », et les blocs
    « originRequest » (noTLSVerify, httpHostHeader, timeouts...). Publier
    une configuration reconstruite a partir de cette sortie filtree
    DETRUIRAIT ces reglages. Toute ecriture doit donc partir d'ici.

    Retourne {success, config, source, error}.

    config est le dictionnaire tel que Cloudflare le renvoie, ou {} quand le
    tunnel n'a jamais eu de configuration distante -- cas legitime, a
    distinguer d'un echec : seul success permet de trancher, et seul
    success=True autorise une ecriture.

    source vaut 'cloudflare' (configuration distante, celle que le
    connecteur lance par jeton applique) ou 'local' (le connecteur lit son
    propre config.yml et ignorera ce qu'on ecrit ici).
    """
    if not account.account_id:
        return {'success': False, 'config': {}, 'source': '',
                'error': "account_id manquant — testez d'abord la connexion."}
    if not tunnel_id:
        return {'success': False, 'config': {}, 'source': '',
                'error': 'ID de tunnel manquant.'}
    try:
        import requests
        r = requests.get(
            f'{CF_BASE}/accounts/{account.account_id}/cfd_tunnel/{tunnel_id}/configurations',
            headers=_headers(account.api_token),
            timeout=15,
        )
        data = r.json()
        if not data.get('success'):
            errors = data.get('errors', [])
            msg = errors[0].get('message', 'Erreur') if errors else 'Erreur'
            if est_un_refus_de_droit(r, data):
                msg = f'{msg} — {AIDE_PERMISSION_TUNNEL}'
            return {'success': False, 'config': {}, 'source': '', 'error': msg}

        # result peut etre None : tunnel existant jamais configure a distance.
        resultat = data.get('result') or {}
        config = resultat.get('config')
        if not isinstance(config, dict):
            config = {}
        return {'success': True, 'config': config,
                'source': resultat.get('source', '') or '', 'error': ''}
    except Exception as exc:
        return {'success': False, 'config': {}, 'source': '', 'error': str(exc)}


def _normaliser_hostname(valeur: str) -> str:
    """Forme comparable d'un nom d'hote.

    Sans cela « NS.Elysiums.fr », « ns.elysiums.fr. » et
    « https://ns.elysiums.fr » seraient vus comme trois hotes differents, et
    publier l'un creerait un doublon au lieu de modifier l'autre. Cloudflare
    accepterait les deux entrees ; seule la premiere servirait, et le
    changement paraitrait sans effet.
    """
    hote = (valeur or '').strip().lower()
    for prefixe in ('https://', 'http://'):
        if hote.startswith(prefixe):
            hote = hote[len(prefixe):]
    return hote.rstrip('/').rstrip('.')


# ─── Deux écritures, un seul point d'arrivée ─────────────────────────────────
#
# Cloudflare accepte « http://localhost:9000 » et « http://127.0.0.1:9000 »
# indifféremment : cloudflared tourne SUR la machine de destination, les deux
# désignent donc le même service. Mais ce sont deux chaînes différentes, et la
# garde des règles protégées comparait des chaînes.
#
# Conséquence mesurée : la configuration distante portait « localhost », la
# règle enregistrée dans Orion portait « 127.0.0.1 », et toute publication
# était annulée — « elle toucherait une règle protégée ». Aucun détournement
# n'avait lieu ; la garde défendait une différence d'orthographe.
#
# CE QUI N'EST PAS DANS CETTE CLASSE D'ÉQUIVALENCE, ET POURQUOI
#
# `0.0.0.0` en est exclu : c'est une adresse d'ÉCOUTE, pas une destination.
# Les autres 127.x.x.x aussi : un service lié à 127.0.0.1 n'accepte pas
# forcément 127.0.0.2. Élargir au-delà du strict nécessaire transformerait un
# garde-fou en passoire, et c'est l'accès à l'ERP qu'il garde.
HOTES_EQUIVALENTS = {'localhost', '127.0.0.1', '::1', '[::1]'}


def _point_d_arrivee(service: str) -> tuple:
    """Réduit un service à ce qu'il DÉSIGNE, non à son écriture.

    `localhost` et `127.0.0.1` se replient sur un même jeton ; tout le
    reste — schéma, port, chemin — est conservé tel quel, car une
    différence y est une vraie différence de destination.
    """
    from urllib.parse import urlsplit

    brut = (service or '').strip()
    if not brut:
        return ('', '', '', '')

    decoupe = urlsplit(brut)
    if not decoupe.scheme:
        # « tcp://… » mis à part, un service peut s'écrire sans schéma
        # (« hello_world », « http_status:404 ») : on ne l'interprète pas.
        return (brut.lower(), '', '', '')

    hote = (decoupe.hostname or '').lower()
    if hote in HOTES_EQUIVALENTS:
        hote = 'loopback'
    port = decoupe.port
    chemin = (decoupe.path or '').rstrip('/')
    return (decoupe.scheme.lower(), hote, str(port or ''), chemin)


def meme_point_d_arrivee(a: str, b: str) -> bool:
    """Deux services mènent-ils au même endroit ?

    Sert à distinguer, sur une règle protégée, une réécriture inoffensive
    d'un DÉTOURNEMENT. Le port, le schéma et le chemin comptent : seule
    l'écriture de l'hôte local est tenue pour indifférente.

    UN SERVICE VIDE N'EST ÉQUIVALENT À RIEN, et la règle est posée ICI
    plutôt que chez l'appelant. Elle y était d'abord, en ceinture — mais
    une ceinture qu'aucun test ne peut distinguer de son absence est du
    code mort qui a l'air d'une protection. La supprimer d'un hôte protégé
    doit toujours se lire comme une suppression, jamais comme une
    réécriture.
    """
    if not (a or '').strip() or not (b or '').strip():
        return False
    return _point_d_arrivee(a) == _point_d_arrivee(b)


def fusionner_ingress(config: dict, regles: list[dict]) -> dict:
    """Fusionne des regles dans une configuration existante. Sans reseau.

    Fonction pure, et c'est voulu : c'est la piece qui decide ce qui sera
    ecrit, donc celle qui doit etre verifiable sans toucher a Cloudflare.

    Trois garanties, dans cet ordre d'importance :

    1. AUCUN hostname existant n'est supprime. Un PUT remplace la
       configuration entiere ; ecrire la seule regle que l'on veut ajouter
       effacerait les autres -- ici, login.elysiums.fr, c'est-a-dire l'acces
       a l'ERP lui-meme. La fusion part donc toujours de l'existant.
    2. Le catch-all reste en DERNIER. Cloudflare exige une regle finale sans
       hostname ; placee avant les autres, elle les rendrait toutes mortes
       puisque le routage s'arrete a la premiere correspondance.
    3. Les clefs qu'on ne gere pas sont recopiees telles quelles -- les clefs
       de tete (warp-routing...) comme celles de chaque entree (path,
       originRequest).

    Retourne {config, ajouts, modifications, inchangees, conserves}.
    """
    import copy

    base = copy.deepcopy(config) if isinstance(config, dict) else {}
    entrees = base.get('ingress')
    if not isinstance(entrees, list):
        entrees = []

    nommees = [e for e in entrees if isinstance(e, dict) and e.get('hostname')]
    # On garde le premier catch-all rencontre. S'il y en avait plusieurs, les
    # suivants etaient de toute facon inatteignables.
    catch_all = next(
        (e for e in entrees if isinstance(e, dict) and not e.get('hostname')),
        None,
    )

    ajouts, modifications, inchangees = [], [], []

    for regle in regles:
        hote = _normaliser_hostname(regle.get('hostname', ''))
        service = (regle.get('service') or '').strip()
        if not hote or not service:
            continue

        # Une entree porteuse d'un « path » ne vise qu'une partie du site :
        # lui changer son service detournerait une regle qui ne nous
        # concerne pas. On ne modifie donc que l'entree generale de cet
        # hote, et a defaut on en ajoute une -- apres les entrees a path,
        # qui doivent rester prioritaires.
        cible = next(
            (e for e in nommees
             if _normaliser_hostname(e.get('hostname', '')) == hote
             and not e.get('path')),
            None,
        )

        if cible is None:
            nommees.append({'hostname': hote, 'service': service})
            ajouts.append({'hostname': hote, 'service': service})
        elif (cible.get('service') or '') == service:
            inchangees.append({'hostname': hote, 'service': service})
        else:
            modifications.append({
                'hostname': hote,
                'avant': cible.get('service') or '',
                'apres': service,
            })
            cible['service'] = service

    demandes = {_normaliser_hostname(r.get('hostname', '')) for r in regles}
    conserves = [
        {'hostname': e.get('hostname', ''), 'service': e.get('service') or ''}
        for e in nommees
        if _normaliser_hostname(e.get('hostname', '')) not in demandes
    ]

    if catch_all is None:
        catch_all = {'service': 'http_status:404'}
    base['ingress'] = nommees + [catch_all]

    return {
        'config': base,
        'ajouts': ajouts,
        'modifications': modifications,
        'inchangees': inchangees,
        'conserves': conserves,
    }


def publier_ingress(account: "CloudflareAccount", tunnel_id: str,
                    regles: list[dict], a_blanc: bool = False,
                    hotes_proteges: "list[str] | tuple[str, ...]" = ()) -> dict:
    """Publie des regles d'ingress dans la configuration DISTANTE du tunnel.

    C'est la piece qui manquait. L'ERP savait deja ecrire un config.yml
    local et synchroniser le DNS ; mais un connecteur lance par jeton
    (« cloudflared tunnel run --token-file ») applique la configuration
    DISTANTE de Cloudflare et ignore totalement ce config.yml. Les noms
    d'hote renvoyaient donc une erreur 1033 : le DNS pointait vers le
    tunnel, et le tunnel ne savait pas quoi en faire.

    L'API n'offre pas d'ajout d'une regle : seulement le remplacement de la
    configuration entiere (PUT .../configurations). D'ou la sequence
    lecture -> fusion -> ecriture, et le refus d'ecrire si la lecture a
    echoue : publier a l'aveugle effacerait les regles existantes, dont
    celle qui donne acces a l'ERP.

    hotes_proteges separe l'acces a l'ERP des sites web : la publication
    est refusee si elle changerait le service de l'un d'eux, ou le faisait
    disparaitre. C'est la garde demandee pour ne pas « melanger » -- une
    erreur sur un site ne doit pas pouvoir emporter l'adresse par laquelle
    l'ERP, et donc cet ecran meme, reste joignable.

    a_blanc=True calcule et retourne tout sans rien ecrire.

    Retourne {success, error, a_blanc, source, avertissement, config,
              ajouts, modifications, inchangees, conserves}.
    """
    vide = {'ajouts': [], 'modifications': [], 'inchangees': [],
            'conserves': [], 'config': {}, 'source': '', 'avertissement': '',
            'a_blanc': a_blanc}

    if not regles:
        return {**vide, 'success': False,
                'error': 'Aucune règle à publier.'}

    lecture = lire_configuration(account, tunnel_id)
    if not lecture['success']:
        # Refus delibere. Le PUT remplace tout : sans l'etat actuel sous les
        # yeux, la seule ecriture possible serait destructrice.
        return {**vide, 'success': False, 'error': (
            f"Lecture de la configuration impossible : {lecture['error']} — "
            "rien n'a été écrit. La publication remplace la configuration "
            "entière du tunnel ; sans avoir pu lire les règles existantes, "
            "l'écriture les supprimerait, y compris celle qui donne accès "
            "à l'ERP.")}

    avant = lecture['config']
    fusion = fusionner_ingress(avant, regles)

    # Garde-fou : la fusion ne doit jamais faire disparaitre un hote. Ce
    # controle ne protege pas d'une erreur de l'API mais d'une erreur de
    # notre code, dont la consequence serait la meme.
    def _hotes(cfg):
        entrees = cfg.get('ingress') if isinstance(cfg, dict) else None
        return {_normaliser_hostname(e.get('hostname', ''))
                for e in (entrees or []) if isinstance(e, dict) and e.get('hostname')}

    perdus = _hotes(avant) - _hotes(fusion['config'])
    if perdus:
        return {**vide, 'success': False, 'error': (
            'Publication annulée : la fusion aurait supprimé '
            f'{", ".join(sorted(perdus))}. Rien n\'a été écrit.')}

    # ─── Les règles protégées ────────────────────────────────────────────
    #
    # Le contrôle precedent n'attrape qu'une DISPARITION. Un detournement
    # est tout aussi grave et passe inapercu : l'hote reste present, son
    # service pointe ailleurs, et l'ERP repond 502 sur sa propre adresse.
    # On compare donc les services, pas seulement les noms.
    reecritures = []
    proteges = {_normaliser_hostname(h) for h in (hotes_proteges or []) if h}
    if proteges:
        def _services(cfg):
            entrees = cfg.get('ingress') if isinstance(cfg, dict) else None
            return {_normaliser_hostname(e.get('hostname', '')):
                    (e.get('service') or '')
                    for e in (entrees or [])
                    if isinstance(e, dict) and e.get('hostname')}

        services_avant = _services(avant)
        services_apres = _services(fusion['config'])
        touches = []
        for hote in sorted(proteges):
            if hote not in services_avant:
                # Protege mais absent de la configuration distante : rien a
                # defendre, et refuser ici empecherait de poser la regle.
                continue
            service_avant = services_avant[hote]
            service_apres = services_apres.get(hote, '')
            if service_avant == service_apres:
                continue
            if meme_point_d_arrivee(service_avant, service_apres):
                # MEME DESTINATION, AUTRE ORTHOGRAPHE. Bloquer ici
                # interdirait toute publication sans rien defendre : c'est
                # ce qui s'est produit, « localhost » d'un cote et
                # « 127.0.0.1 » de l'autre. On laisse passer -- mais on le
                # DIT, car l'entree change bel et bien chez Cloudflare.
                reecritures.append(
                    f"{hote} ({service_avant} → {service_apres})")
                continue
            touches.append(
                f"{hote} ({service_avant} → "
                f"{service_apres or 'supprimé'})")
        if touches:
            return {**vide, 'success': False, 'error': (
                'Publication annulée : elle toucherait une règle protégée — '
                + '; '.join(touches) + ". Rien n'a été écrit. Ces règles "
                "donnent accès à l'ERP ; pour les modifier malgré tout, "
                "décochez « Règle protégée » sur la règle concernée.")}

    avertissement = ''
    if reecritures:
        # On ne bloque pas, mais on ne le tait pas : une regle protegee
        # change d'ecriture chez Cloudflare, et l'exploitant doit pouvoir
        # reconnaitre cette modification dans son tableau de bord.
        avertissement = (
            "Règle(s) protégée(s) réécrite(s) sans changer de destination : "
            + '; '.join(reecritures) + ". « localhost » et « 127.0.0.1 » "
            "désignent le même service pour le connecteur, qui tourne sur "
            "cette machine. La publication n'a donc pas été bloquée.")
    if lecture['source'] == 'local':
        # CUMUL, ET NON REMPLACEMENT : les deux avertissements portent sur
        # des faits distincts. Écraser le premier ferait disparaître une
        # modification que l'on vient d'autoriser.
        local = (
            "Ce tunnel est en configuration LOCALE : son connecteur lit son "
            "propre config.yml. La configuration écrite ici est enregistrée "
            "chez Cloudflare mais ne sera pas appliquée tant que le "
            "connecteur n'est pas lancé par jeton "
            "(cloudflared tunnel run --token-file).")
        avertissement = f'{avertissement} {local}'.strip()

    resultat = {
        'success': True, 'error': '', 'a_blanc': a_blanc,
        'source': lecture['source'], 'avertissement': avertissement,
        'config': fusion['config'],
        'ajouts': fusion['ajouts'],
        'modifications': fusion['modifications'],
        'inchangees': fusion['inchangees'],
        'conserves': fusion['conserves'],
    }

    if a_blanc:
        return resultat

    if not fusion['ajouts'] and not fusion['modifications']:
        # Rien a changer : on n'ecrit pas. Un PUT inutile reste un PUT, et
        # chaque ecriture est une occasion de casser une configuration qui
        # fonctionne.
        return resultat

    try:
        import requests
        r = requests.put(
            f'{CF_BASE}/accounts/{account.account_id}/cfd_tunnel/{tunnel_id}/configurations',
            headers=_headers(account.api_token),
            json={'config': fusion['config']},
            timeout=20,
        )
        data = r.json()
        if data.get('success'):
            return resultat
        errors = data.get('errors', [])
        msg = errors[0].get('message', 'Erreur') if errors else 'Erreur'
        if est_un_refus_de_droit(r, data):
            msg = f'{msg} — {AIDE_PERMISSION_TUNNEL}'
        return {**vide, 'success': False,
                'error': f'Cloudflare a refusé l\'écriture : {msg}'}
    except Exception as exc:
        return {**vide, 'success': False,
                'error': f'Écriture impossible : {exc}'}


def refresh_account(account: "CloudflareAccount") -> dict:
    """
    Teste la connexion d'un compte CloudflareAccount enregistré et met à jour
    account_id + email si nécessaire.
    Retourne {success, zones_count, error}.
    """
    result = test_token(account.api_token)
    if not result['success']:
        return result

    changed = False
    if result.get('account_id') and not account.account_id:
        account.account_id = result['account_id']
        changed = True

    if changed:
        account.save(update_fields=[f for f in ['account_id', 'email'] if changed])

    zones_result = get_zones(account.api_token)
    return {
        'success': True,
        'account_name': result.get('account_name', ''),
        'zones_count': zones_result.get('total', 0),
        'zones': zones_result.get('zones', []),
    }


# ─── Ce que le jeton sait faire, et ce qu'on n'a pas verifie ────────────────

def droits_du_jeton(account: "CloudflareAccount") -> list[dict]:
    """Les droits REELLEMENT exerçables avec ce jeton, constat par constat.

    POURQUOI : « Connexion Cloudflare OK » ÉTAIT UN SILENCE RASSURANT.

    `test_token` ne vérifie qu'une chose — que le jeton est reconnu et qu'il
    peut lire un compte. Il répond donc « réussi » à un jeton qui n'a aucun
    droit d'écriture, et l'écran affichait « Connexion OK — N zone(s)
    accessible(s) » pendant que la propagation DNS et la publication
    d'ingress échouaient toutes les deux. On cherchait la panne ailleurs,
    puisque la connexion était « bonne ».

    CE QUE CETTE FONCTION MESURE, ET CE QU'ELLE NE MESURE PAS

    Elle n'exerce QUE DES LECTURES. Un échec de lecture est alors un verdict
    CERTAIN : qui ne peut pas lire ne pourra pas écrire. Un succès, lui, ne
    promet rien sur l'écriture — « Read » et « Edit » sont deux permissions
    distinctes, et c'est précisément le piège dans lequel on tombe.

    ON NE TESTE AUCUNE ÉCRITURE, et c'est délibéré. Il faudrait écrire pour
    le savoir : créer puis effacer un enregistrement dans le DNS de
    production de l'exploitant, ou publier une configuration de tunnel. Un
    bouton « tester » qui modifie la production n'est pas un test. On
    préfère dire franchement ce qui n'a pas été vérifié plutôt que de le
    laisser croire — c'est ce silence-là qui a coûté cher.
    """
    constats = []

    def constat(nom, ok, detail, action=''):
        constats.append({'nom': nom, 'ok': ok, 'detail': detail,
                         'action': action})

    # La FORME du jeton avant ses droits : un jeton mal formé est refusé
    # avec le MÊME message qu'un jeton sans permission (« Authentication
    # error »). Tant qu'on ne distingue pas les deux, on règle des
    # permissions déjà correctes.
    brut = account.api_token or ''
    propre = brut.strip()
    hors_alphabet = sorted({c for c in propre
                            if not (c.isalnum() or c in '_-')})
    if not propre:
        constat('Forme du jeton', False, 'Aucun jeton enregistré.',
                "Collez le jeton dans la fiche du compte.")
    elif brut != propre:
        # On nomme le défaut SANS JAMAIS montrer la valeur.
        constat('Forme du jeton', False,
                "Le jeton enregistré porte des espaces ou un retour à la "
                "ligne en bordure.",
                "Rouvrez la fiche du compte et réenregistrez-la : "
                "l'enregistrement nettoie désormais ces caractères. Le "
                "champ étant masqué, ce défaut est invisible à l'écran et "
                "provoque « Authentication error » comme un manque de "
                "droits.")
    elif hors_alphabet:
        constat('Forme du jeton', False,
                "Le jeton contient %d caractère(s) qu'un jeton Cloudflare "
                "ne comporte jamais : %s." % (len(hors_alphabet),
                                              ' '.join(hors_alphabet)),
                "Recopiez le jeton depuis Cloudflare sans le reformater.")
    else:
        constat('Forme du jeton', True,
                "%d caractères, tous admissibles." % len(propre),
                '' if len(propre) == 40 else
                "Un jeton Cloudflare en compte 40 : vérifiez qu'il n'a pas "
                "été tronqué au collage.")

    # PLUSIEURS FICHES, UNE SEULE UTILISÉE. La propagation DNS prend « le
    # premier compte actif de l'entreprise » ; le bouton de test, lui, porte
    # sur la fiche qu'on a ouverte. On peut donc régler les permissions du
    # jeton d'une fiche et propager avec celui d'une autre, sans que rien ne
    # le signale.
    autres = list(type(account).objects
                  .filter(company=account.company)
                  .exclude(pk=account.pk)
                  .values_list('label', 'is_active'))
    if autres:
        retenue = (type(account).objects
                   .filter(company=account.company, is_active=True)
                   .first()
                   or type(account).objects
                   .filter(company=account.company).first())
        meme = retenue is not None and retenue.pk == account.pk
        constat(
            'Fiche Cloudflare utilisée', meme,
            (f"Cette entreprise porte {len(autres) + 1} fiches Cloudflare. "
             f"La propagation DNS utilise « {retenue.label} »."
             if retenue else 'Aucune fiche retenue.'),
            '' if meme else (
                f"Vous testez « {account.label} », mais la propagation "
                f"utilisera « {retenue.label} » : les droits constatés ici "
                "ne sont pas ceux qui serviront. Activez la fiche à tester, "
                "ou testez celle qui est active."))

    # LE SEUL POINT D'ACCÈS QUI NE DEMANDE AUCUNE PERMISSION. Un refus ici
    # ne peut donc pas venir des droits, et c'est ce qui le rend précieux :
    # il sépare « jeton invalide » de « jeton sans droit », deux causes que
    # Cloudflare annonce avec le MÊME « Authentication error ».
    jeton = verifier_le_jeton(account.api_token)
    if jeton['valide'] and jeton.get('identifiant'):
        suite = (
            "VÉRIFIEZ QUE C'EST BIEN CE JETON QUE VOUS MODIFIEZ. Dans "
            "Cloudflare ▸ My Profile ▸ API Tokens, ouvrez le jeton et "
            "comparez l'identifiant de l'URL à celui-ci : "
            f"{jeton['identifiant']}. Un compte peut en porter plusieurs, "
            "aux noms voisins ; régler les permissions d'un homonyme ne "
            f"change rien pour la fiche Orion « {account.label} ».")
    elif jeton['valide']:
        suite = ''
    else:
        suite = ("Tant que ce constat est rouge, aucun réglage de permission "
                 "ne changera quoi que ce soit : c'est le jeton lui-même qui "
                 "est en cause.")
    constat('Jeton reconnu par Cloudflare', jeton['valide'], jeton['detail'],
            suite)
    if not jeton['valide']:
        return constats

    zones = get_zones(account.api_token)
    liste = zones.get('zones') or []
    if not zones.get('success'):
        constat('Lecture des zones', False,
                f"Refusée : {zones.get('error') or 'erreur inconnue'}",
                "Le jeton doit porter « Zone > Zone > Read » au minimum.")
        return constats
    if not liste:
        constat('Lecture des zones', False,
                "Le jeton est valide mais ne voit AUCUNE zone. Les écritures "
                "DNS échoueront toutes, quelle que soit la permission.",
                "Dans le jeton, section « Zone Resources », incluez la ou "
                "les zones concernées.")
        return constats

    # LE LIBELLÉ DU COMPTE EST DANS CHAQUE CONSTAT, et ce n'est pas du
    # bavardage : Orion peut détenir plusieurs comptes Cloudflare, donc
    # plusieurs jetons. Sans lui, on teste un compte, on corrige le jeton
    # d'un autre, on reteste, et l'on conclut que le diagnostic ment.
    constat('Lecture des zones', True,
            f"Compte Orion « {account.label} » : {len(liste)} zone(s) "
            "visible(s) — "
            + ', '.join(sorted(z.get('name', '') for z in liste)[:8]))

    # Les enregistrements : c'est « Zone > DNS > Read ». Lire les zones ne
    # l'implique pas — ce sont deux permissions differentes, et un jeton
    # peut voir une zone sans voir son DNS.
    #
    # TOUTES LES ZONES, ET NON LA PREMIERE. Un jeton porte souvent des
    # droits differents selon la zone : « elysiums.fr » en Edit et
    # « siecle.shop » en Read, ou absente des ressources. Ne sonder que la
    # premiere rendait un verdict sur une zone qui n'est pas celle qui
    # pose probleme — « Lecture du DNS : OK » pendant que la seule zone qui
    # compte etait refusee. L'ordre de la liste n'est pas le notre : il
    # vient de Cloudflare.
    import requests

    lues, refusees = [], []
    for zone in liste:
        try:
            r = requests.get(
                f"{CF_BASE}/zones/{zone.get('id')}/dns_records",
                params={'per_page': 1}, headers=_headers(account.api_token),
                timeout=10)
            donnees = r.json()
        except Exception as exc:
            donnees = {'success': False, 'errors': [{'message': str(exc)}]}

        if donnees.get('success'):
            lues.append(zone.get('name', ''))
        else:
            erreurs = donnees.get('errors') or []
            detail = (erreurs[0].get('message') if erreurs
                      else 'erreur inconnue')
            refusees.append(f"{zone.get('name', '')} ({detail})")

    if refusees:
        constat('Lecture du DNS', False,
                "Refusée sur : " + ', '.join(refusees)
                + (f". Lue sur : {', '.join(lues)}." if lues else ''),
                "Le jeton doit porter « Zone > DNS > Read » sur CHAQUE zone "
                "concernée, et « Edit » pour y propager un domaine.")
    else:
        constat('Lecture du DNS', True,
                f"Les enregistrements se lisent sur {len(lues)} zone(s) : "
                + ', '.join(lues))

    # Les tunnels : permission de COMPTE, pas de zone. Un jeton taille pour
    # le DNS echoue ici sans que rien ne le relie au DNS.
    tunnels = fetch_cf_tunnels(account)
    if tunnels.get('success'):
        constat('Lecture des tunnels', True,
                f"{len(tunnels.get('tunnels') or [])} tunnel(s) visible(s).")
    else:
        constat('Lecture des tunnels', False,
                f"Refusée : {tunnels.get('error')}",
                "Le jeton doit porter « Account > Cloudflare Tunnel > Read », "
                "et « Edit » pour publier l'ingress.")

    # LE CONSTAT LE PLUS IMPORTANT EST CELUI QU'ON NE PEUT PAS FAIRE.
    constat('Droits d’écriture', False,
            "NON VÉRIFIÉS. Tester une écriture demanderait d'écrire "
            "vraiment dans votre DNS ou dans la configuration de votre "
            "tunnel : un bouton « tester » n'a pas à modifier la "
            "production. Les lectures ci-dessus peuvent donc toutes "
            "réussir alors que « Propager le DNS » et « Publier chez "
            "Cloudflare » échouent.",
            "Vérifiez dans le jeton que les permissions portent « Edit » "
            "et non « Read » : « Zone > DNS > Edit » pour le DNS, "
            "« Account > Cloudflare Tunnel > Edit » pour l'ingress.")

    return constats


# ─── La preuve par l'ecriture ───────────────────────────────────────────────

#: Le nom sur lequel on ecrit pour prouver le droit. Le souligne initial le
#: place hors de l'espace des noms d'hote servis par le web : aucun
#: navigateur, aucun certificat, aucun tunnel ne s'y refere. Un TXT y est
#: donc sans effet observable, meme s'il survivait a l'operation.
NOM_DE_VERIFICATION = '_orion-verification-ecriture'


def tester_ecriture_dns(account: "CloudflareAccount") -> list[dict]:
    """Prouve, zone par zone, si ce jeton peut VRAIMENT écrire.

    POURQUOI CETTE FONCTION EXISTE, ALORS QU'ON REFUSAIT DE LA FAIRE

    `droits_du_jeton` n'exerce que des lectures et annonce honnêtement que
    les droits d'écriture ne sont pas vérifiés. C'est exact, mais cela
    laisse sans réponse la seule question qui compte quand l'exploitant
    affirme « le jeton possède tout » : qui se trompe, de l'interface de
    Cloudflare ou d'Orion ? Aucune lecture ne peut trancher.

    Il n'y a qu'une façon de savoir si l'on peut écrire : écrire. On le
    fait donc, mais SUR UN NOM QUI N'EXISTE QUE POUR CELA, et on le
    retire aussitôt.

    CE QUI EST ÉCRIT, ET POURQUOI C'EST SANS DANGER

    Un enregistrement TXT sur « _orion-verification-ecriture.<zone> ». Le
    souligné initial le place hors de l'espace des noms servis par le web :
    aucun navigateur, aucun certificat, aucun tunnel ne s'y réfère. On ne
    touche à AUCUN enregistrement existant — ni lecture destructive, ni
    modification, ni suppression de ce qui était là.

    CHAQUE ZONE EST TESTÉE SÉPARÉMENT, et c'est le point : un jeton porte
    souvent « Edit » sur une zone et rien sur une autre. Un verdict global
    masquerait précisément la zone qui refuse.

    SI LA SUPPRESSION ÉCHOUE APRÈS UNE CRÉATION RÉUSSIE, on le dit et l'on
    nomme le nom à retirer. Taire un reste qu'on a soi-même créé serait la
    pire façon de finir un test.
    """
    import requests
    from django.utils import timezone

    constats = []
    zones = get_zones(account.api_token)
    liste = zones.get('zones') or []
    if not liste:
        return [{'nom': 'Écriture DNS', 'ok': False,
                 'detail': "Aucune zone visible avec ce jeton : il n'y a "
                           "nulle part où essayer d'écrire.",
                 'action': "Incluez la zone dans « Zone Resources » du "
                           "jeton."}]

    marque = timezone.now().strftime('%Y%m%d%H%M%S')
    entetes = _headers(account.api_token)

    lisibles = [z.get('name', '') for z in liste]
    ecrivables = []

    for zone in liste:
        nom_zone = zone.get('name', '')
        # Le statut et le compte viennent de la MÊME réponse que la liste :
        # on les avait déjà, on ne les disait pas. Une zone « pending » ou
        # logée dans un autre compte Cloudflare explique un refus que l'on
        # imputerait sinon aux permissions.
        statut_zone = zone.get('status') or ''
        compte_zone = ((zone.get('account') or {}).get('name') or '')
        url = f"{CF_BASE}/zones/{zone.get('id')}/dns_records"
        charge = {
            'type': 'TXT',
            'name': f'{NOM_DE_VERIFICATION}.{nom_zone}',
            'content': f'orion-test-{marque}',
            'ttl': 60,
        }

        try:
            r = requests.post(url, json=charge, headers=entetes, timeout=10)
            donnees = r.json()
        except Exception as exc:
            constats.append({
                'nom': f'Écriture sur {nom_zone}', 'ok': False,
                'detail': f'Cloudflare injoignable : {exc}', 'action': ''})
            continue

        if not donnees.get('success'):
            erreurs = donnees.get('errors') or []
            detail = (erreurs[0].get('message') if erreurs
                      else 'erreur inconnue')
            action = ''
            if est_un_refus_de_droit(r, donnees):
                action = (
                    f"C'est un refus de DROIT, et il est maintenant prouvé : "
                    f"sur « {nom_zone} », ce jeton lit mais n'écrit pas. "
                    "Dans Cloudflare ▸ API Tokens ▸ ce jeton, la ligne "
                    "« Zone > DNS » doit dire « Edit », et « Zone "
                    f"Resources » doit inclure « {nom_zone} » — inclure la "
                    "zone n'est pas la même chose que lui donner le droit."
                    + _contexte_de_la_zone(statut_zone, compte_zone))
            constats.append({
                'nom': f'Écriture sur {nom_zone}', 'ok': False,
                'detail': f'Refusée : {detail}', 'action': action})
            continue

        # Créé : on retire tout de suite ce qu'on vient de poser.
        identifiant = (donnees.get('result') or {}).get('id')
        retire = False
        if identifiant:
            try:
                rep = requests.delete(f'{url}/{identifiant}', headers=entetes,
                                      timeout=10)
                retire = bool(rep.json().get('success'))
            except Exception:
                retire = False

        if retire:
            ecrivables.append(nom_zone)
            constats.append({
                'nom': f'Écriture sur {nom_zone}', 'ok': True,
                'detail': "Confirmée : un enregistrement de test a été créé "
                          "puis retiré. Ce jeton peut écrire dans cette "
                          "zone.",
                'action': ''})
        else:
            constats.append({
                'nom': f'Écriture sur {nom_zone}', 'ok': False,
                'detail': "L'écriture a RÉUSSI mais le retrait a échoué : "
                          f"« {charge['name']} » (TXT) est resté dans la "
                          "zone.",
                'action': "Supprimez-le depuis le tableau de bord "
                          "Cloudflare. Le droit d'écriture, lui, est "
                          "confirmé."})

    # ─── La synthèse, qui est la seule chose vraiment actionnable ────────
    #
    # Les constats par zone sont exacts mais ne se lisent pas : il faut les
    # comparer de l'œil pour voir que le jeton LIT plus de zones qu'il
    # n'en ÉCRIT. Or c'est précisément cet écart qui désigne la cause — un
    # jeton à deux groupes de permissions, « Read » sur toutes les zones et
    # « DNS Edit » sur une seule, ce que l'interface de Cloudflare ne
    # montre pas d'un coup d'œil.
    refusees = [n for n in lisibles if n and n not in ecrivables]
    if lisibles and refusees and ecrivables:
        constats.append({
            'nom': 'Lecture et écriture comparées', 'ok': False,
            'detail': (
                f"Ce jeton LIT {len(lisibles)} zone(s) et ÉCRIT sur "
                f"{len(ecrivables)} : {', '.join(ecrivables)}. Refus sur : "
                f"{', '.join(refusees)}."),
            'action': (
                "Cet écart désigne la cause : le jeton porte DEUX groupes "
                "de permissions, et celui qui donne « Zone > DNS > Edit » "
                "ne couvre pas toutes les zones. Dans Cloudflare ▸ My "
                "Profile ▸ API Tokens ▸ ce jeton ▸ Edit, regardez la ligne "
                "« Zone > DNS > Edit » et son « Zone Resources » : c'est "
                f"LÀ qu'il faut ajouter {', '.join(refusees)}, et non dans "
                "le groupe de lecture. Un jeton créé pour un domaine ne "
                "couvre pas ceux ajoutés au compte plus tard.")})
    elif lisibles and refusees and not ecrivables:
        constats.append({
            'nom': 'Lecture et écriture comparées', 'ok': False,
            'detail': (
                f"Ce jeton LIT {len(lisibles)} zone(s) et n'écrit sur "
                "AUCUNE."),
            'action': (
                "Aucune zone n'accepte l'écriture : ce n'est donc pas une "
                "liste « Zone Resources » incomplète, mais la permission "
                "elle-même. La ligne « Zone > DNS » du jeton dit « Read » "
                "et doit dire « Edit ». Un jeton existant SE MODIFIE "
                "(Cloudflare ▸ My Profile ▸ API Tokens ▸ ce jeton ▸ Edit), "
                "il n'est pas nécessaire d'en créer un autre — mais "
                "vérifiez que vous modifiez bien celui qui est enregistré "
                "dans Orion, et non un homonyme plus ancien.")})

    return constats


def _contexte_de_la_zone(statut: str, compte: str) -> str:
    """Ce que la réponse de Cloudflare disait déjà sur cette zone.

    Une zone « pending » n'a pas encore ses serveurs de noms basculés, et
    une zone logée dans un AUTRE compte Cloudflare n'est pas couverte par
    un jeton limité à « Account Resources ». Les deux produisent un refus
    qu'on imputerait sinon aux seules permissions DNS.
    """
    morceaux = []
    if statut and statut != 'active':
        morceaux.append(
            f" Cette zone est au statut « {statut} » chez Cloudflare, et "
            "non « active » : tant que ses serveurs de noms ne sont pas "
            "basculés, elle n'est pas pleinement pilotable.")
    if compte:
        morceaux.append(
            f" Zone logée dans le compte Cloudflare « {compte} » : si ce "
            "n'est pas celui que vise le jeton, aucune permission de zone "
            "n'y donnera accès.")
    return ''.join(morceaux)
