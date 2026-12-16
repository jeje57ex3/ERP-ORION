"""
apps/websites/tunnel_service.py — Service Cloudflare Tunnel pour Orion ERP

Fonctions utilitaires pour :
- Générer un config.yml à partir des règles d'ingress
- Écrire le config.yml sur disque
- Vérifier si cloudflared tourne (Windows et Linux)
- Synchroniser les enregistrements DNS CNAME via l'API Cloudflare
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .models_domains import CloudflareTunnel, TunnelIngressRule


# --- Chemins par defaut --------------------------------------------------

def default_cloudflared_paths() -> dict:
    """Emplacements habituels de cloudflared selon la plateforme.

    Ces chemins etaient codes en dur sur le poste de developpement
    (C:\\<dev>\\.cloudflared), ce qui les rendait absurdes sur
    l'appliance Linux ou cloudflared s'installe dans /etc/cloudflared.
    """
    if sys.platform == 'win32':
        base = Path(os.path.expanduser('~')) / '.cloudflared'
    else:
        # PurePosixPath et non Path : evaluee depuis Windows, Path produirait
        # des antislashs pour un chemin Linux.
        base = PurePosixPath('/etc/cloudflared')
    return {
        'dir': str(base),
        'config': str(base / 'config.yml'),
        'credentials': str(base / '<tunnel-id>.json'),
    }


def path_is_foreign(raw: str) -> bool:
    """Vrai si ce chemin appartient a une AUTRE plateforme que l'hote.

    Un chemin Windows sur un hote POSIX n'est pas vu comme absolu : Path le
    traite comme un nom de fichier relatif contenant des antislashs.
    write_config_yml creait alors un fichier litteralement nomme
    "C:[...]config.yml" dans le repertoire de travail de Django et renvoyait
    un SUCCES, alors que cloudflared ne voyait jamais la configuration.
    Cas reel : base importee d'un poste Windows vers l'appliance Linux, ou
    les chemins stockes en base restent ceux du poste d'origine.
    """
    raw = (raw or "").strip()
    if not raw:
        return False
    if sys.platform == 'win32':
        return raw.startswith('/')
    return bool(re.match(r'^[A-Za-z]:[\\/]', raw)) or raw.startswith(chr(92) * 2)


# ─── Génération config.yml ────────────────────────────────────────────────────

def generate_config_yml(tunnel: "CloudflareTunnel") -> str:
    """
    Génère le contenu d'un fichier config.yml pour cloudflared.
    Seules les règles actives sont incluses, triées par ordre.
    La dernière règle est toujours le catch-all http_status:404.
    """
    lines = []

    if tunnel.tunnel_id:
        lines.append(f'tunnel: {tunnel.tunnel_id}')
    if tunnel.credentials_file:
        creds = tunnel.credentials_file.replace('\\', '/')
        lines.append(f'credentials-file: {creds}')

    lines.append('')
    lines.append('ingress:')

    active_rules = tunnel.ingress_rules.filter(is_active=True).order_by('order', 'hostname')
    for rule in active_rules:
        lines.append(f'  - hostname: {rule.hostname}')
        lines.append(f'    service: {rule.service}')

    # catch-all obligatoire
    lines.append('  - service: http_status:404')

    return '\n'.join(lines) + '\n'


def write_config_yml(tunnel: "CloudflareTunnel") -> tuple[bool, str]:
    """
    Écrit le config.yml sur disque au chemin défini dans tunnel.config_file.
    Retourne (success, message).
    """
    if not tunnel.config_file:
        return False, "Aucun chemin de config.yml défini sur ce tunnel."

    if path_is_foreign(tunnel.config_file):
        attendu = default_cloudflared_paths()['config']
        return False, (
            f"Le chemin « {tunnel.config_file} » appartient à une autre "
            f"plateforme que ce serveur. Sans ce contrôle, un fichier portant "
            f"ce nom littéral serait créé dans le répertoire de travail et "
            f"cloudflared ne le lirait jamais. Corrigez le champ « Fichier "
            f"config.yml » du tunnel, par exemple : {attendu}"
        )

    try:
        content = generate_config_yml(tunnel)
        path = Path(tunnel.config_file)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding='utf-8')
        return True, f"config.yml écrit : {tunnel.config_file}"
    except Exception as exc:
        return False, f"Erreur écriture config.yml : {exc}"


# ─── Manipulation directe du config.yml (toggle hostname) ───────────────────

def toggle_hostname_in_config(config_path: str, hostname: str, enabled: bool) -> tuple[bool, str]:
    """
    Active (enabled=True) ou désactive (enabled=False) une règle hostname
    dans le config.yml cloudflared en modifiant le fichier directement.

    Les règles désactivées sont conservées sous forme de commentaires :
        # [disabled] - hostname: lunea.elysiums.fr
        # [disabled]   service: http://localhost:5174

    Retourne (success, message).
    """
    path = Path(config_path)
    if not path.exists():
        return False, f'config.yml introuvable : {config_path}'

    try:
        lines = path.read_text(encoding='utf-8').splitlines(keepends=True)
        new_lines: list[str] = []
        i = 0
        found = False

        while i < len(lines):
            line = lines[i]
            bare = line.rstrip('\r\n')

            if not enabled:
                # Cherche la règle active :  "  - hostname: <hostname>"
                if bare in (f'  - hostname: {hostname}',):
                    service_line = lines[i + 1] if i + 1 < len(lines) else ''
                    new_lines.append(f'  # [disabled] - hostname: {hostname}\n')
                    new_lines.append(f'  # [disabled]   {service_line.lstrip()}')
                    i += 2
                    found = True
                    continue
            else:
                # Cherche la règle commentée : "  # [disabled] - hostname: <hostname>"
                if f'# [disabled] - hostname: {hostname}' in bare:
                    service_line = lines[i + 1] if i + 1 < len(lines) else ''
                    svc = service_line.replace('# [disabled]', '').strip()
                    new_lines.append(f'  - hostname: {hostname}\n')
                    new_lines.append(f'    {svc}\n')
                    i += 2
                    found = True
                    continue

            new_lines.append(line)
            i += 1

        if not found:
            verb = 'activer' if enabled else 'désactiver'
            return False, f'Règle {hostname} non trouvée à {verb} dans config.yml.'

        path.write_text(''.join(new_lines), encoding='utf-8')
        verb = 'activée' if enabled else 'désactivée'
        return True, f'Règle {hostname} {verb} dans config.yml.'

    except Exception as exc:
        return False, f'Erreur modification config.yml : {exc}'


def regles_pour_publication(tunnel: "CloudflareTunnel") -> list[dict]:
    """Les regles actives du tunnel, dans la forme attendue par l'API.

    Memes regles et meme tri que generate_config_yml() : ce qui part chez
    Cloudflare et ce qu'ecrit le config.yml local doivent decrire le meme
    routage, sinon le comportement du site dependrait de la facon dont le
    connecteur a ete lance.
    """
    return [
        {'hostname': regle.hostname, 'service': regle.service}
        for regle in tunnel.ingress_rules.filter(is_active=True)
                                         .order_by('order', 'hostname')
        if regle.hostname and regle.service
    ]


def publier_ingress_du_tunnel(tunnel: "CloudflareTunnel",
                              a_blanc: bool = False) -> dict:
    """Publie les regles du tunnel dans la configuration distante Cloudflare.

    Pendant complementaire de write_config_yml() : celui-ci ne sert qu'un
    connecteur lance avec « --config », tandis qu'un connecteur lance par
    jeton applique la configuration distante et ignore le fichier. Les deux
    voies existent donc, et celle-ci etait la seule absente.
    """
    vide = {'ajouts': [], 'modifications': [], 'inchangees': [],
            'conserves': [], 'config': {}, 'source': '', 'avertissement': '',
            'a_blanc': a_blanc}

    account = tunnel.cloudflare_account
    if account is None:
        return {**vide, 'success': False, 'error': (
            "Aucun compte Cloudflare rattaché à ce tunnel. Rattachez-le dans "
            "« Modifier le tunnel » : la publication passe par l'API, donc "
            "par le jeton de ce compte.")}
    if not tunnel.tunnel_id:
        return {**vide, 'success': False, 'error': (
            "Ce tunnel n'a pas d'UUID renseigné — l'API ne peut pas savoir "
            "quelle configuration écrire.")}

    regles = regles_pour_publication(tunnel)
    if not regles:
        return {**vide, 'success': False, 'error': (
            "Aucune règle d'ingress active sur ce tunnel : il n'y a rien à "
            "publier. Publier une liste vide effacerait la configuration "
            "distante, ce qui est refusé.")}

    # Les hotes a defendre sont lus EN BASE, sur les regles elles-memes, et
    # non deduits d'un reglage : l'exploitant coche « Regle protegee » depuis
    # l'interface, et c'est sa decision qui fait foi.
    hotes_proteges = list(
        tunnel.ingress_rules.filter(protegee=True)
        .exclude(hostname='')
        .values_list('hostname', flat=True))

    from .cloudflare_service import publier_ingress
    return publier_ingress(account, tunnel.tunnel_id, regles, a_blanc=a_blanc,
                           hotes_proteges=hotes_proteges)


def install_connector_from_account(tunnel) -> tuple[bool, str]:
    """Installe et démarre le connecteur local depuis le compte Cloudflare.

    Évite de copier à la main le fichier de credentials depuis la machine où
    le tunnel a été créé : le jeton de connecteur est récupéré par l'API avec
    le compte déjà enregistré dans l'ERP. En mode jeton, l'ingress vient du
    dashboard Zero Trust et non du config.yml local.

    Le jeton transite en argument de « cloudflared service install », faute
    d'option d'entrée standard côté cloudflared : il est donc visible une
    fraction de seconde dans la liste des processus locaux. Il n'y a en
    revanche aucune trace en historique de shell, et cloudflared l'inscrit
    ensuite lui-même dans l'unité systemd, lisible par root seul.

    Retourne (success, message).
    """
    account = getattr(tunnel, 'cloudflare_account', None)
    if account is None:
        return False, ("Aucun compte Cloudflare rattaché à ce tunnel. "
                       "Associez-en un pour récupérer son jeton de connecteur.")
    if not tunnel.tunnel_id:
        return False, "Ce tunnel n'a pas d'identifiant (UUID) renseigné."

    from .cloudflare_service import fetch_tunnel_token
    resultat = fetch_tunnel_token(account, tunnel.tunnel_id)
    if not resultat['success']:
        return False, (f"Jeton de connecteur indisponible : {resultat['error']}. "
                       "Le jeton d'API doit porter la permission "
                       "« Cloudflare Tunnel: Edit ».")

    return _installer_connecteur(resultat['token'], origine='le compte Cloudflare')


def install_connector_with_token(token: str) -> tuple[bool, str]:
    """Installe le connecteur avec un jeton copié à la main.

    Voie de secours quand l'API n'est pas exploitable : jeton d'API sans
    portée de compte (« Not authorized » sur /cfd_tunnel/<uuid>/token), ou
    tunnel appartenant à un autre compte que celui enregistré dans l'ERP. Le
    jeton se copie dans Zero Trust > Networks > Tunnels > Configure >
    Install connector.

    Retourne (success, message).
    """
    token = (token or '').strip()
    if not token:
        return False, 'Jeton de connecteur vide.'
    # Un jeton de connecteur est un blob base64 d'environ 180 caracteres. Ce
    # controle distingue surtout un JETON D'API (~40) collé par erreur.
    if len(token) < 80:
        return False, (f'Jeton trop court ({len(token)} caractères). Un jeton de '
                       'connecteur fait environ 180 caractères et se copie dans '
                       'Zero Trust > Tunnels > Configure > Install connector. '
                       "Un jeton d'API (~40 caractères) ne convient pas ici.")
    return _installer_connecteur(token, origine='le jeton fourni')


def _installer_connecteur(token: str, origine: str) -> tuple[bool, str]:
    """Pose l'unité systemd cloudflared avec ce jeton, la démarre, la vérifie.

    Le jeton transite en argument de « cloudflared service install », faute
    d'option d'entrée standard côté cloudflared : il est donc visible une
    fraction de seconde dans la liste des processus locaux. Il n'y a en
    revanche aucune trace en historique de shell (subprocess sans shell), et
    cloudflared l'inscrit ensuite lui-même dans l'unité systemd, lisible par
    root seul.
    """
    exe = shutil.which('cloudflared')
    if not exe:
        return False, "cloudflared n'est pas installé sur ce serveur."

    # systemctl et « service install » exigent root ; Django tourne sous
    # l'utilisateur applicatif, qui dispose de sudo sans mot de passe.
    prefixe = [] if (os.name == 'posix' and os.geteuid() == 0) else ['sudo', '-n']
    try:
        # Une unité déjà installée porte l'ancienne configuration — typiquement
        # « --config /etc/cloudflared/config.yml », donc le mode FICHIER. La
        # conserver ferait redémarrer cloudflared sur cette configuration et le
        # jeton ne serait jamais utilisé : « service install » refuse d'ailleurs
        # d'écraser, avec « cloudflared service is already installed at ... ».
        # On désinstalle donc avant de reposer l'unité. Échec ignoré : il n'y a
        # simplement rien à désinstaller la première fois.
        subprocess.run(
            prefixe + [exe, 'service', 'uninstall'],
            capture_output=True, text=True, timeout=60,
        )

        pose = subprocess.run(
            prefixe + [exe, 'service', 'install', token],
            capture_output=True, text=True, timeout=60,
        )
        if pose.returncode != 0:
            detail = (pose.stderr or pose.stdout).strip()[:300]
            # Les deux formulations rencontrées selon les versions de
            # cloudflared ; « already installed » est celle observée en
            # production. Ni l'une ni l'autre n'est un échec à ce stade.
            deja = ('already exists' in detail.lower()
                    or 'already installed' in detail.lower())
            if not deja:
                return False, f"Installation du service échouée : {detail}"

        for cmd in (['systemctl', 'enable', 'cloudflared'],
                    ['systemctl', 'restart', 'cloudflared']):
            subprocess.run(prefixe + cmd, capture_output=True, text=True, timeout=30)

        etat = subprocess.run(
            ['systemctl', 'is-active', 'cloudflared'],
            capture_output=True, text=True, timeout=10,
        )
        if etat.stdout.strip() == 'active':
            return True, (f"Connecteur installé et démarré depuis {origine}. "
                          "En mode jeton, déclarez les hostnames dans Zero Trust "
                          "(Tunnels > Public Hostname).")
        return False, ("Service installé mais inactif. Journal : "
                       "journalctl -u cloudflared -n 20")
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f"Erreur lors de l'installation du connecteur : {exc}"


# ─── Reload / restart cloudflared ────────────────────────────────────────────

def reload_cloudflared() -> tuple[bool, str]:
    """
    Redémarre cloudflared pour appliquer le nouveau config.yml.
    Windows : tente service (Restart-Service), sinon kill + relaunch du processus.
    Linux   : systemctl restart cloudflared.
    Retourne (success, message).
    """
    import time

    try:
        if sys.platform == 'win32':
            # Tentative 1 : service Windows
            r = subprocess.run(
                ['powershell', '-Command', 'Restart-Service cloudflared -ErrorAction Stop'],
                capture_output=True, text=True, timeout=30,
            )
            if r.returncode == 0:
                return True, 'cloudflared redémarré (service Windows).'

            # Tentative 2 : processus autonome — récupère la commande exacte via CIM
            r_cmd = subprocess.run(
                ['powershell', '-Command',
                 "(Get-CimInstance Win32_Process -Filter \"Name='cloudflared.exe'\").CommandLine"],
                capture_output=True, text=True, timeout=10,
            )
            cmdline = r_cmd.stdout.strip()

            subprocess.run(
                ['taskkill', '/F', '/IM', 'cloudflared.exe'],
                capture_output=True, timeout=10,
            )
            time.sleep(2)

            if cmdline:
                # Start-Process lance cloudflared indépendamment du processus Python/Django
                ps_cmd = f'Start-Process -FilePath "{exe}" -ArgumentList "tunnel", "run" -WindowStyle Hidden'
                # Extraire le chemin de l'exécutable depuis la cmdline
                import re as _re
                exe_match = _re.match(r'"([^"]+)"', cmdline)
                exe = exe_match.group(1) if exe_match else 'cloudflared'
                ps_cmd = (
                    f'Start-Process -FilePath "{exe}" '
                    f'-ArgumentList "tunnel", "run" -WindowStyle Hidden'
                )
                subprocess.run(
                    ['powershell', '-Command', ps_cmd],
                    capture_output=True, timeout=10,
                )
                return True, 'cloudflared redémarré (processus détaché).'

            return (
                False,
                'cloudflared arrêté mais ligne de commande introuvable — relancez-le manuellement.',
            )

        else:
            # systemctl exige les droits root. Django tourne sous
            # l'utilisateur applicatif (orion sur l'appliance), qui dispose
            # de sudo sans mot de passe : sans sudo, systemctl repond
            # « Interactive authentication required » et le redemarrage
            # echouait systematiquement.
            tentatives = [['systemctl', 'restart', 'cloudflared']]
            if os.geteuid() != 0:
                tentatives.insert(
                    0, ['sudo', '-n', 'systemctl', 'restart', 'cloudflared'])
            detail = ''
            for cmd in tentatives:
                r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
                if r.returncode == 0:
                    return True, 'cloudflared redémarré (systemctl).'
                detail = (r.stderr or r.stdout).strip() or f'code {r.returncode}'
            return False, f'systemctl restart cloudflared : {detail}'

    except Exception as exc:
        return False, f'Erreur lors du redémarrage cloudflared : {exc}'


# ─── Statut cloudflared ───────────────────────────────────────────────────────

def get_cloudflared_status() -> dict:
    """
    Vérifie si cloudflared.exe est en cours d'exécution.
    Fonctionne sur Windows (tasklist) et Linux/Mac (pgrep).
    Retourne un dict: {running: bool, pids: list[str], error: str|None}
    """
    try:
        if sys.platform == 'win32':
            result = subprocess.run(
                ['tasklist', '/FI', 'IMAGENAME eq cloudflared.exe', '/FO', 'CSV', '/NH'],
                capture_output=True, text=True, timeout=5,
            )
            lines = [l for l in result.stdout.strip().splitlines() if 'cloudflared' in l.lower()]
            pids = []
            for line in lines:
                parts = line.strip('"').split('","')
                if len(parts) >= 2:
                    pids.append(parts[1])
            return {'running': bool(pids), 'pids': pids, 'error': None}
        else:
            result = subprocess.run(['pgrep', '-x', 'cloudflared'], capture_output=True, text=True, timeout=5)
            pids = result.stdout.strip().splitlines()
            return {'running': bool(pids), 'pids': pids, 'error': None}
    except Exception as exc:
        return {'running': False, 'pids': [], 'error': str(exc)}


# ─── Import depuis config.yml ────────────────────────────────────────────────

def parse_config_yml(path: str) -> dict:
    """
    Parse un fichier config.yml cloudflared sans dépendance externe.
    Retourne: {success, tunnel_id, credentials_file, config_file, ingress: [{hostname, service}], error}
    """
    try:
        content = Path(path).read_text(encoding='utf-8')
    except Exception as exc:
        return {'success': False, 'error': f'Impossible de lire le fichier : {exc}'}

    tunnel_id = ''
    credentials_file = ''
    ingress = []
    in_ingress = False
    pending_hostname = None

    for raw_line in content.splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped.startswith('#'):
            continue

        if stripped.startswith('tunnel:'):
            tunnel_id = stripped[len('tunnel:'):].strip()
        elif stripped.startswith('credentials-file:'):
            credentials_file = stripped[len('credentials-file:'):].strip()
        elif stripped == 'ingress:':
            in_ingress = True
        elif in_ingress:
            if '- hostname:' in stripped:
                pending_hostname = stripped.split('- hostname:', 1)[1].strip()
            elif stripped.startswith('service:') and pending_hostname:
                service_val = stripped[len('service:'):].strip()
                ingress.append({'hostname': pending_hostname, 'service': service_val})
                pending_hostname = None
            elif '- service:' in stripped and not pending_hostname:
                # catch-all — ignoré
                pass

    return {
        'success': True,
        'tunnel_id': tunnel_id,
        'credentials_file': credentials_file,
        'config_file': path,
        'ingress': ingress,
    }


# ─── Sync DNS Cloudflare API ─────────────────────────────────────────────────

def _cf_headers(api_token: str) -> dict:
    """Les en-têtes d'authentification Cloudflare, jeton NETTOYÉ.

    TROIS COPIES DE CET EN-TÊTE EXISTAIENT, ET UNE SEULE NETTOYAIT.
    `cloudflare_service._headers` applique `.strip()` depuis longtemps,
    avec une raison écrite noir sur blanc : un jeton copié depuis le
    tableau de bord arrive souvent avec une espace ou un retour à la
    ligne, ce qui rend l'en-tête Authorization invalide. Celle-ci et celle
    de `CloudflareAccount.get_zones` ne le faisaient pas.

    Le même jeton pouvait donc être accepté par un écran d'Orion et refusé
    par un autre, sans que rien ne relie les deux — on conclut alors que
    le jeton « a tout » puisque le premier écran le dit.

    On délègue désormais à l'unique implémentation, plutôt que d'en
    maintenir une quatrième : deux écritures de la même règle finissent
    toujours par diverger, et c'est précisément ce qui s'est produit ici.
    """
    from .cloudflare_service import _headers
    return _headers(api_token)


def _get_zone_id(api_token: str, zone_name: str) -> str | None:
    """Trouve l'ID de zone Cloudflare pour un nom de zone EXACT."""
    zone, _ = _trouver_la_zone(api_token, zone_name)
    return zone['id'] if zone else None


def _trouver_la_zone(api_token: str, hostname: str):
    """La zone Cloudflare qui contient ce nom d'hôte.

    POURQUOI ON NE DÉCOUPE PLUS LE NOM

    La version précédente prenait « les deux derniers segments » comme nom
    de zone. C'est faux dès que le suffixe en compte deux : « .co.uk »,
    « .com.br », « .asso.fr »… Pour « boutique.exemple.co.uk » elle
    cherchait la zone « co.uk », qui n'existe évidemment pas, et concluait
    « zone introuvable ».

    On demande donc à Cloudflare SES zones, et on retient la plus longue
    qui termine le nom d'hôte. Le plus long l'emporte : si le compte
    héberge « exemple.fr » ET « client.exemple.fr », c'est la seconde qui
    gouverne « www.client.exemple.fr ».

    Rend (zone, erreur). L'erreur est une PHRASE EXPLOITABLE, jamais None
    silencieux : la version précédente avalait toute exception — jeton
    invalide, réseau coupé, délai dépassé — et rendait None, si bien qu'un
    problème d'authentification se lisait « zone introuvable ». On
    cherchait alors un domaine mal orthographié pendant que le vrai
    coupable était le jeton.
    """
    try:
        import requests
    except ImportError:
        return None, "Le package 'requests' n'est pas installé."

    hostname = (hostname or '').strip().rstrip('.').lower()
    if not hostname:
        return None, "Nom d'hôte vide."

    zones = []
    page = 1
    while True:
        try:
            reponse = requests.get(
                'https://api.cloudflare.com/client/v4/zones',
                params={'per_page': 50, 'page': page},
                headers=_cf_headers(api_token),
                timeout=10,
            )
        except Exception as exc:
            return None, f"Cloudflare injoignable : {exc}"

        try:
            data = reponse.json()
        except ValueError:
            return None, (f"Réponse illisible de Cloudflare "
                          f"(code HTTP {reponse.status_code}).")

        if not data.get('success'):
            erreurs = data.get('errors') or []
            detail = erreurs[0].get('message') if erreurs else 'erreur inconnue'
            # 9109 / 10000 : jeton invalide ou droits insuffisants. Le dire,
            # plutot que de laisser chercher un domaine mal ecrit.
            return None, (f"Cloudflare refuse la lecture des zones : {detail}. "
                          "Vérifiez le jeton d’API et ses permissions "
                          "(Zone → DNS → Modifier).")

        lot = data.get('result') or []
        zones.extend(lot)

        infos = data.get('result_info') or {}
        if page >= (infos.get('total_pages') or 1) or not lot:
            break
        page += 1

    if not zones:
        return None, ("Aucune zone n’est visible avec ce jeton d’API. "
                      "Le jeton doit avoir accès à la zone du domaine.")

    candidates = [
        z for z in zones
        if hostname == (z.get('name') or '').lower()
        or hostname.endswith('.' + (z.get('name') or '').lower())
    ]
    if not candidates:
        connues = ', '.join(sorted((z.get('name') or '') for z in zones)[:8])
        return None, (f"Aucune zone Cloudflare ne contient « {hostname} ». "
                      f"Zones visibles avec ce jeton : {connues}.")

    # La plus longue l'emporte : « client.exemple.fr » prime sur
    # « exemple.fr » pour « www.client.exemple.fr ».
    return max(candidates, key=lambda z: len(z.get('name') or '')), ""



# ─── L'erreur 1000 : un nom qui pointe vers Cloudflare elle-même ─────────────

PLAGES_DE_CLOUDFLARE = (
    # IPv4 — https://www.cloudflare.com/ips-v4
    '173.245.48.0/20', '103.21.244.0/22', '103.22.200.0/22',
    '103.31.4.0/22', '141.101.64.0/18', '108.162.192.0/18',
    '190.93.240.0/20', '188.114.96.0/20', '197.234.240.0/22',
    '198.41.128.0/17', '162.158.0.0/15', '104.16.0.0/13',
    '104.24.0.0/14', '172.64.0.0/13', '131.0.72.0/22',
    # IPv6 — https://www.cloudflare.com/ips-v6
    '2400:cb00::/32', '2606:4700::/32', '2803:f800::/32',
    '2405:b500::/32', '2405:8100::/32', '2a06:98c0::/29',
    '2c0f:f248::/32',
)
"""Les plages publiques de Cloudflare, écrites ici et non demandées en ligne.

POURQUOI PAS L'API : ce verdict ne sert qu'à ENRICHIR un message d'erreur.
Lui faire dépendre d'un appel réseau le rendrait muet exactement quand
Cloudflare va mal — c'est-à-dire au moment où on le lit.

CES PLAGES BOUGENT, rarement mais elles bougent. Le message reste donc
utile sans ce verdict : il nomme l'enregistrement, son contenu et le geste
qui le remplace. Un faux négatif retire une phrase d'explication, jamais
l'action à faire.
"""


def _enregistrements_du_nom(account, hostname: str):
    """Les enregistrements DNS de ce nom chez Cloudflare, ou None.

    None ET NON UNE LISTE VIDE, et la distinction porte tout le sens : une
    liste vide signifie « ce nom n'a aucun enregistrement », un verdict
    exploitable ; None signifie « on n'a pas pu savoir ». Les confondre
    ferait annoncer « le nom ne résout nulle part » à un jeton sans droit
    sur la zone — et l'on irait créer un enregistrement qui existe.

    MÊME LECTURE QUE `sync_tunnel_dns`, delibérément : si les deux
    divergeaient, le diagnostic décrirait un DNS que la synchronisation ne
    verrait pas.
    """
    try:
        import requests
    except ImportError:
        return None

    zone, _erreur = _trouver_la_zone(account.api_token, hostname)
    if zone is None:
        return None

    try:
        reponse = requests.get(
            f"https://api.cloudflare.com/client/v4/zones/{zone['id']}"
            "/dns_records",
            params={'name': hostname}, headers=_cf_headers(account.api_token),
            timeout=10)
        donnees = reponse.json()
    except Exception:
        return None

    if not donnees.get('success'):
        return None
    return donnees.get('result') or []


def est_une_ip_de_cloudflare(valeur: str) -> bool:
    """Cette adresse appartient-elle au réseau de Cloudflare ?

    C'EST LA CAUSE EXACTE DE L'ERREUR 1000 (« DNS points to prohibited
    IP »). Un nom proxifié dont l'enregistrement A pointe vers une IP de
    Cloudflare se renvoie à lui-même : Cloudflare refuse la boucle et
    n'atteint jamais l'origine. Le site est alors totalement mort, ce qui
    n'a rien d'un simple « conflit d'enregistrement » — or c'est ainsi
    qu'on le lisait, et on cherchait un serveur d'origine en panne.

    Le cas vécu : « siecle.shop » portait un A vers 104.21.24.160, dans
    104.16.0.0/13. L'erreur 1000 ne se lève qu'au moment de la visite, bien
    après le refus d'Orion, et rien ne reliait les deux.
    """
    import ipaddress

    texte = (valeur or '').strip()
    if not texte:
        return False
    try:
        adresse = ipaddress.ip_address(texte)
    except ValueError:
        return False
    for plage in PLAGES_DE_CLOUDFLARE:
        reseau = ipaddress.ip_network(plage)
        if adresse.version == reseau.version and adresse in reseau:
            return True
    return False


# ─── Le nom du geste de remplacement, écran par écran ────────────────────────
#
# UN MESSAGE NE PEUT PAS DEVINER DEPUIS QUEL ÉCRAN ON L'A DÉCLENCHÉ, et le
# refus ci-dessous disait « Employez « Remplacer » » quel que soit
# l'appelant. Ce libellé n'existe QUE sur l'écran d'un tunnel. Depuis
# l'écran d'un domaine, le bouton porte une tout autre phrase : l'exploitant
# lisait une consigne exacte désignant un bouton introuvable, et cherchait
# un « Remplacer » qui n'était pas sur sa page.
#
# Les deux libellés vivent donc ICI, et chaque appelant passe le sien. Un
# test vérifie que chaque gabarit contient bien le libellé qu'il annonce :
# sans cette garde, renommer un bouton rétablirait le défaut en silence,
# puisque rien en Python ne peut lire un gabarit.
LIBELLE_REMPLACER_TUNNEL = "Remplacer"
LIBELLE_REMPLACER_DOMAINE = "Propager en remplaçant l'enregistrement A existant"


def sync_tunnel_dns(rule: "TunnelIngressRule", remplacer: bool = False,
                    libelle_remplacement: str = LIBELLE_REMPLACER_TUNNEL,
                    ) -> tuple[bool, str]:
    """
    Crée ou met à jour l'enregistrement DNS CNAME pour cette règle d'ingress
    chez Cloudflare (hostname → <tunnel_id>.cfargotunnel.com).

    Nécessite que le tunnel soit lié à un CloudflareAccount actif.

    `libelle_remplacement` est le nom du bouton, SUR L'ÉCRAN APPELANT, qui
    relance l'opération en effaçant l'enregistrement A/AAAA qui bloque. Le
    défaut est celui de l'écran du tunnel, seul appelant pendant longtemps.
    """
    from django.utils import timezone

    tunnel = rule.tunnel
    account = tunnel.cloudflare_account
    if not account or not account.api_token:
        return False, "Aucun compte Cloudflare associé à ce tunnel."
    if not tunnel.tunnel_id:
        return False, "L'ID du tunnel est manquant."

    try:
        import requests
    except ImportError:
        return False, "Le package 'requests' n'est pas installé."

    hostname = (rule.hostname or '').strip().rstrip('.').lower()
    if not hostname:
        return False, "Cette règle n’a pas de nom d’hôte."

    zone, erreur = _trouver_la_zone(account.api_token, hostname)
    if zone is None:
        return False, erreur

    zone_id = zone['id']
    cname_target = f'{tunnel.tunnel_id}.cfargotunnel.com'
    headers = _cf_headers(account.api_token)
    list_url = f'https://api.cloudflare.com/client/v4/zones/{zone_id}/dns_records'

    # On cherche TOUS les types, pas seulement les CNAME.
    #
    # La version precedente ne listait que les CNAME. Quand un
    # enregistrement A existait deja pour ce nom — le cas courant d'un
    # domaine qui pointait vers un serveur avant de passer au tunnel —
    # elle n'en trouvait aucun, tentait de CREER un CNAME, et Cloudflare
    # refusait : un nom ne peut pas porter a la fois un A et un CNAME. Le
    # message renvoye parlait de conflit d'enregistrement, sans dire lequel
    # ni ou le trouver.
    try:
        reponse = requests.get(list_url, params={'name': hostname},
                               headers=headers, timeout=10)
        donnees = reponse.json()
    except Exception as exc:
        return False, f"Cloudflare injoignable : {exc}"

    if not donnees.get('success'):
        erreurs = donnees.get('errors') or []
        detail = erreurs[0].get('message') if erreurs else 'erreur inconnue'
        return False, f"Lecture DNS refusee par Cloudflare : {detail}"

    existants = donnees.get('result') or []
    cname = next((e for e in existants if e.get('type') == 'CNAME'), None)
    bloquant = next(
        (e for e in existants if e.get('type') in ('A', 'AAAA')), None)

    if bloquant is not None and not remplacer:
        # ON NE SUPPRIME RIEN SANS QU'ON L'AIT DEMANDE.
        #
        # Cet enregistrement A peut servir a autre chose que ce tunnel : un
        # serveur de courriel, un hote historique, un service qu'on a
        # oublie. L'effacer d'office reglerait ce symptome-ci en en creant
        # un autre, ailleurs, sans trace. On nomme donc ce qui bloque, et
        # on laisse decider.
        # L'ERREUR 1000 EST UN CAS A PART, et la confondre avec un simple
        # conflit coute cher : un A vers une IP de Cloudflare ne « bloque »
        # pas seulement la creation du CNAME, il rend le nom TOTALEMENT
        # mort cote visiteur (« DNS points to prohibited IP »). Sans le
        # dire, on lit « conflit d'enregistrement » et l'on va chercher un
        # serveur d'origine en panne, alors que le remede est ici.
        contenu = bloquant.get('content') or ''
        if est_une_ip_de_cloudflare(contenu):
            precision = (
                f" Cette adresse appartient au reseau de Cloudflare : le nom "
                "se renvoie a lui-meme, et le visiteur recoit « Error 1000 — "
                "DNS points to prohibited IP ». Le site est mort tant que cet "
                "enregistrement est la.")
        else:
            precision = ''

        return False, (
            f"Un enregistrement {bloquant.get('type')} existe déjà pour "
            f"« {hostname} » (il pointe vers {contenu}).{precision} "
            "Un tunnel exige un CNAME, et Cloudflare interdit les deux sur "
            f"le même nom. Employez « {libelle_remplacement} », sur cet "
            "écran, pour le supprimer et poser le CNAME à sa place.")

    from .cloudflare_service import AIDE_PERMISSION_DNS, est_un_refus_de_droit

    charge = {'type': 'CNAME', 'name': hostname,
              'content': cname_target, 'proxied': True}

    # ÉCRIRE D'ABORD, SUPPRIMER ENSUITE. L'ORDRE N'EST PAS UN DÉTAIL.
    #
    # La version précédente supprimait les A/AAAA, PUIS créait le CNAME. Si
    # la création échouait — un jeton qui lit sans pouvoir écrire suffit —
    # le nom se retrouvait SANS AUCUN ENREGISTREMENT : il ne résolvait plus
    # du tout, et le message ne disait rien de cet état. On partait d'un
    # site en erreur 1000 pour arriver à un site qui n'existe plus, en
    # croyant avoir tenté une réparation.
    #
    # Cloudflare permet d'ÉCRASER un enregistrement existant en changeant
    # son type : un seul PUT transforme le A en CNAME. Aucun instant ne
    # laisse alors le nom vide, et un refus de droit échoue sans rien
    # avoir détruit. C'est le cas courant — un nom porte un A et un seul.
    #
    # Les A/AAAA SURNUMÉRAIRES sont retirés APRÈS, et leur échec n'est plus
    # fatal : le CNAME est déjà en place, donc le nom résout. On le signale
    # sans prétendre que rien ne s'est passé.
    a_traiter = [e for e in existants if e.get('type') in ('A', 'AAAA')]
    a_ecraser = None
    if cname is not None:
        a_ecraser = cname
    elif remplacer and a_traiter:
        a_ecraser = a_traiter[0]

    try:
        if a_ecraser is not None:
            resp = requests.put(f"{list_url}/{a_ecraser['id']}", json=charge,
                                headers=headers, timeout=10)
            action = ('mis à jour' if a_ecraser is cname
                      else 'posé à la place de l’enregistrement existant')
        else:
            resp = requests.post(list_url, json=charge, headers=headers,
                                 timeout=10)
            action = 'créé'
        data = resp.json()
    except Exception as exc:
        return False, f"Cloudflare injoignable : {exc}"

    if not data.get('success'):
        errors = data.get('errors') or []
        msg = errors[0].get('message', 'Erreur inconnue') if errors else 'Erreur inconnue'
        aide = ''
        if est_un_refus_de_droit(resp, data):
            # NOMMER LA ZONE ET LE COMPTE, car le conseil est inapplicable
            # sans eux. « Vérifiez que la zone est bien incluse dans Zone
            # Resources » ne dit pas LAQUELLE, et Orion peut détenir
            # plusieurs comptes Cloudflare, donc plusieurs jetons : on
            # corrige alors le mauvais, on reteste, et l'on conclut que le
            # message ment. Le libellé du compte est celui de l'écran des
            # comptes, pour qu'il se retrouve sans chercher.
            #
            # L'identifiant de zone est public — il figure sur la page
            # d'accueil de la zone chez Cloudflare — et c'est lui qui permet
            # de verifier qu'on regarde bien la meme. Le jeton, lui, n'est
            # jamais montre, meme tronque.
            ou = (f" Zone concernée : « {zone.get('name')} » "
                  f"(identifiant {zone.get('id')}), atteinte avec le compte "
                  f"Orion « {account.label} ».")
            aide = f' — {AIDE_PERMISSION_DNS}{ou}'
        # RASSURER SUR L'ÉTAT EST PART DU MESSAGE : sans cette phrase, on ne
        # sait pas si l'échec a laissé le DNS à moitié défait, et l'on
        # n'ose plus rien retenter.
        return False, (f"Écriture du CNAME refusée par Cloudflare : {msg}"
                       f"{aide} Aucun enregistrement n'a été supprimé : le "
                       "DNS est resté tel qu'il était.")

    # Les A/AAAA en trop, une fois le CNAME en place. Leur retrait est
    # desormais sans risque pour la resolution du nom.
    restants = [e for e in a_traiter if e is not a_ecraser] if remplacer else []
    retires, non_retires = [], []
    for enregistrement in restants:
        try:
            reponse = requests.delete(f"{list_url}/{enregistrement['id']}",
                                      headers=headers, timeout=10)
            resultat = reponse.json()
        except Exception:
            resultat = {'success': False}
        if resultat.get('success'):
            retires.append(enregistrement)
        else:
            non_retires.append(enregistrement)

    supprimes = ', '.join(f"{e.get('type')} → {e.get('content')}"
                          for e in ([a_ecraser] if (remplacer and a_ecraser
                                                    is not None
                                                    and a_ecraser is not cname)
                                    else []) + retires)
    reste = ''
    if non_retires:
        reste = (" Attention : " + ', '.join(
            f"{e.get('type')} → {e.get('content')}" for e in non_retires)
            + " n'a pas pu être retiré. Le CNAME est en place, mais "
              "Cloudflare refuse un nom qui porte les deux : retirez-le "
              "depuis le tableau de bord Cloudflare.")

    rule.dns_synced = True
    rule.dns_synced_at = timezone.now()
    rule.save(update_fields=['dns_synced', 'dns_synced_at'])

    # LE DNS NE SUFFIT PAS, ET C'EST LA SECONDE MOITIE DU PROBLEME.
    #
    # Un tunnel lance PAR JETON ignore le config.yml local : sa liste de
    # routes est detenue par Cloudflare. Le CNAME peut donc etre parfait et
    # le nom repondre « erreur 1033 » tant que la regle d'ingress n'a pas
    # ete PUBLIEE chez Cloudflare. On le dit dans le message de succes,
    # sans quoi on croit la synchronisation terminee.
    # Le rappel est INCONDITIONNEL, et c'est volontaire : aucun champ ne
    # retient si l'ingress a ete publie chez Cloudflare. Pretendre le
    # savoir — en testant un attribut qui n'existe pas — donnerait un
    # silence rassurant dans le cas meme ou l'avertissement est utile.
    rappel = (" Si le connecteur est lance par jeton, pensez a publier "
              "l’ingress chez Cloudflare : sans cette route, le nom "
              "repondra « erreur 1033 » malgre un DNS correct.")

    prefixe = ''
    if supprimes:
        prefixe = f"Enregistrement(s) remplace(s) : {supprimes}. "

    return True, (f"{prefixe}Enregistrement DNS CNAME {action} : {hostname} → "
                  f"{cname_target} (zone {zone.get('name')}).{reste}{rappel}")


# ─── Diagnostic de l'erreur 1033 ─────────────────────────────────────────────

def sonder_le_service_local(service: str) -> tuple:
    """Quelque chose écoute-t-il vraiment au bout de cette règle ?

    POURQUOI CETTE SONDE EXISTE

    L'étape « Service local » jugeait le port par son NUMÉRO : elle
    signalait 5173 comme un port de frontend et déclarait « ok » tout le
    reste. Un « ok » qui ne prouvait rien — un port correct derrière lequel
    rien n'écoute donne exactement la même ligne verte, et le diagnostic
    renvoyait alors l'exploitant vers le DNS ou le connecteur, qui n'y
    étaient pour rien.

    Or c'est la seule étape qu'Orion peut VÉRIFIER plutôt que supposer : le
    diagnostic tourne sur la machine même où le service est censé écouter.

    CE QUE LA SONDE FAIT, ET CE QU'ELLE NE FAIT PAS. Elle ouvre une
    connexion TCP et la referme — elle n'envoie aucune requête HTTP, pour ne
    pas occuper un worker ni laisser de trace dans les journaux. Elle dit
    donc « quelque chose écoute », pas « l'application répond
    correctement ».

    Retourne (écoute, détail). `écoute` vaut None quand la question n'a pas
    de sens : service vide, ou service sans hôte ni port (« http_status:404 »,
    « hello_world »), qui sont servis par cloudflared lui-même.
    """
    import socket
    from urllib.parse import urlsplit

    brut = (service or '').strip()
    if not brut:
        return None, 'Aucun service à sonder.'

    decoupe = urlsplit(brut)
    hote = decoupe.hostname
    if not hote:
        return None, (
            f"« {brut} » est servi par cloudflared lui-même : il n'y a "
            "aucun port local à sonder.")

    port = decoupe.port
    if port is None:
        port = 443 if decoupe.scheme in ('https', 'tcp+tls') else 80

    try:
        with socket.create_connection((hote, port), timeout=2):
            return True, f'Quelque chose écoute bien sur {hote}:{port}.'
    except (OSError, ValueError) as exc:
        return False, (
            f"Rien n'écoute sur {hote}:{port} depuis ce serveur ({exc}). "
            "Le tunnel relaie la requête et ne reçoit pas de réponse : le "
            "visiteur voit une page vide ou « Bad gateway », alors que le "
            "DNS, le connecteur et la route sont tous corrects.")


def diagnostiquer_hote(rule: "TunnelIngressRule") -> list[dict]:
    """Pourquoi ce nom d'hôte ne répond-il pas ? Étape par étape.

    POURQUOI CE DIAGNOSTIC EXISTE

    « Error 1033 — Cloudflare is currently unable to resolve it » ne dit pas
    laquelle de ses deux causes s'applique :

      — aucun connecteur n'est relié au tunnel ;
      — le tunnel tourne, mais sa configuration DISTANTE ne contient aucune
        route pour ce nom d'hôte.

    Les deux produisent le même écran. Sans les distinguer, on redémarre un
    connecteur qui tournait déjà, ou l'on republie une route qui existait.

    Brancher un domaine demande cinq maillons (DNS, connecteur, route,
    service local, domaine déclaré). Cette fonction les interroge tous et
    rend, pour chacun, un verdict et ce qu'il reste à faire.

    Chaque étape est indépendante : une étape qui échoue n'empêche pas les
    suivantes d'être évaluées. Un diagnostic qui s'arrête au premier défaut
    oblige à autant d'allers-retours qu'il y a de défauts.
    """
    from .cloudflare_service import (fetch_cf_tunnels, fetch_tunnel_ingress,
                                     _normaliser_hostname)

    tunnel = rule.tunnel
    account = tunnel.cloudflare_account
    hostname = _normaliser_hostname(rule.hostname or '')
    etapes = []

    def etape(nom, etat, detail, action=''):
        etapes.append({'nom': nom, 'etat': etat, 'detail': detail,
                       'action': action})

    # ── 1. Le compte et l'UUID ───────────────────────────────────────────
    if account is None or not account.api_token:
        etape('Compte Cloudflare', 'erreur',
              "Aucun compte rattaché à ce tunnel.",
              "Rattachez un compte dans « Modifier le tunnel ».")
        return etapes
    if not tunnel.tunnel_id:
        etape('Identifiant du tunnel', 'erreur',
              "Ce tunnel n'a pas d'UUID.",
              "Renseignez-le, ou réimportez le tunnel depuis Cloudflare.")
        return etapes
    etape('Compte Cloudflare', 'ok', f'Compte « {account.label} » rattaché.')

    # ── 2. Le connecteur est-il relie ? ──────────────────────────────────
    #
    # C'est la PREMIERE des deux causes de l'erreur 1033, et la plus
    # trompeuse : « cloudflared actif » sur la machine ne prouve pas que le
    # processus parle a CE tunnel-ci. On demande donc son avis a Cloudflare.
    liste = fetch_cf_tunnels(account)
    if not liste.get('success'):
        etape('Connecteur', 'inconnu',
              f"Cloudflare n'a pas répondu : {liste.get('error')}",
              "Vérifiez le jeton d'API du compte.")
    else:
        distant = next((t for t in liste['tunnels']
                        if t.get('id') == tunnel.tunnel_id), None)
        if distant is None:
            etape('Connecteur', 'erreur',
                  "Ce tunnel n'existe pas (ou plus) chez Cloudflare.",
                  "Vérifiez l'UUID, ou recréez le tunnel.")
        else:
            statut = (distant.get('status') or '').lower()
            connexions = distant.get('connections') or []
            if statut == 'healthy' or connexions:
                etape('Connecteur', 'ok',
                      f"Tunnel « {distant.get('name')} » : {statut or 'connecté'}"
                      f" ({len(connexions)} connexion(s)).")
            else:
                # LE VERDICT EST RÉFUTABLE, et il doit le dire. Un connecteur
                # arrêté coupe TOUS les noms du tunnel, pas seulement
                # celui-ci : si un autre répond, ce statut est faux ou
                # périmé, et chercher du côté du connecteur ferait perdre du
                # temps. Cloudflare rend parfois « down » pour un tunnel qui
                # transporte, le temps que ses connexions soient recomptées.
                etape('Connecteur', 'erreur',
                      f"Aucun connecteur relié (statut : {statut or 'inconnu'}). "
                      "C'est l'une des deux causes de l'erreur 1033. "
                      "VÉRIFIEZ-LE : un connecteur arrêté coupe TOUS les noms "
                      "de ce tunnel. Si un autre de ses noms répond, ce "
                      "statut est faux ou périmé et la cause est ailleurs.",
                      "Démarrez le service depuis la carte « Démarrage » "
                      "de cet écran.")

    # ── 3. La route existe-t-elle chez Cloudflare ? ──────────────────────
    #
    # SECONDE cause de l'erreur 1033, et la plus frequente ici : un tunnel
    # lance par jeton ignore le config.yml local. Sa liste de routes est
    # detenue par Cloudflare, et tant que la regle n'y est pas PUBLIEE, le
    # nom ne mene nulle part — meme avec un DNS parfait.
    ingress = fetch_tunnel_ingress(account, tunnel.tunnel_id)
    if not ingress.get('success'):
        etape('Route distante', 'inconnu',
              f"Configuration illisible : {ingress.get('error')}",
              "Le jeton doit pouvoir lire « Cloudflare Tunnel ».")
    else:
        regles = ingress.get('ingress') or ingress.get('rules') or []
        hotes = {_normaliser_hostname(r.get('hostname') or '')
                 for r in regles if r.get('hostname')}
        if hostname in hotes:
            # UNE ROUTE PUBLIÉE NE PROUVE RIEN SI LE CONNECTEUR NE LA LIT
            # PAS. Un connecteur lancé avec un `config.yml` local ignore
            # entièrement la configuration distante : Orion peut y publier
            # vingt noms, le connecteur n'en servira que ceux de son
            # fichier. Cette étape était VERTE dans ce cas, et le
            # diagnostic validait ainsi le maillon qui ne compte pas.
            #
            # Le cas mesuré : sur cinq noms du tunnel, un seul répondait
            # (login.elysiums.fr, 302) ; les quatre autres — dont
            # siecle.shop — rendaient 530, c'est-à-dire l'erreur 1033. La
            # configuration distante les contenait tous.
            if (ingress.get('source') or '') == 'local':
                etape('Route distante', 'attention',
                      f"« {hostname} » figure dans la configuration distante, "
                      "MAIS ce tunnel est en configuration LOCALE : son "
                      "connecteur lit son propre config.yml et ignore ce "
                      "qu'Orion publie. La route existe chez Cloudflare et "
                      "n'est pas appliquée.",
                      "Relancez le connecteur par jeton "
                      "(cloudflared tunnel run --token-file …) pour qu'il "
                      "suive la configuration distante, ou ajoutez ce nom "
                      "dans le config.yml du connecteur. Tant que les deux "
                      "configurations coexistent, publier depuis Orion reste "
                      "sans effet.")
            else:
                etape('Route distante', 'ok',
                      f"« {hostname} » figure dans la configuration "
                      "distante.")
        else:
            connus = ', '.join(sorted(h for h in hotes if h)) or 'aucun'

            # CONSEILLER « PUBLIER » SANS VÉRIFIER QUE CETTE RÈGLE PARTIRA
            # ÉTAIT LE DÉFAUT. `regles_pour_publication` n'envoie que les
            # règles ACTIVES et pourvues d'un hostname ET d'un service : une
            # règle inactive, ou sans service, est écartée EN SILENCE. On
            # lisait donc « ABSENT de la configuration distante » suivi de
            # « Cliquez Publier » — un geste qui réussit, ne touche pas à
            # cette route, et laisse l'exploitant republier indéfiniment une
            # règle qui ne part jamais. C'est exactement ce que ce
            # diagnostic existe pour éviter.
            #
            # LA QUESTION EST POSÉE À `regles_pour_publication` ELLE-MÊME,
            # et non en recopiant sa condition : deux écritures de la même
            # règle finissent toujours par diverger, et c'est la divergence
            # qui ferait mentir le conseil.
            partira = any(
                _normaliser_hostname(r['hostname']) == hostname
                for r in regles_pour_publication(tunnel))

            if partira:
                action = "Cliquez « Publier chez Cloudflare » sur cet écran."
            elif not rule.is_active:
                action = ("Activez d'abord cette règle : la publication "
                          "n'envoie que les règles actives, donc « Publier » "
                          "ne poserait pas cette route.")
            else:
                action = ("Renseignez d'abord le service local de cette "
                          "règle : la publication écarte toute règle sans "
                          "service, donc « Publier » ne poserait pas cette "
                          "route.")

            etape('Route distante', 'erreur',
                  f"« {hostname} » est ABSENT de la configuration distante. "
                  f"C'est la cause la plus fréquente de l'erreur 1033. "
                  f"Noms actuellement publiés : {connus}.",
                  action)

    # ── 4. Le service local vise-t-il le bon port ? ──────────────────────
    #
    # On ne peut pas savoir ce qui ecoute derriere, mais on peut signaler
    # une incoherence frequente : une vitrine est rendue par DJANGO, et
    # Django n'ecoute pas sur les ports des frontends compiles.
    service = (rule.service or '').strip()
    if rule.website_id and any(f':{port}' in service for port in (5172, 5173, 5174)):
        etape('Service local', 'attention',
              f"La règle vise « {service} », un port de frontend compilé. "
              "Une vitrine rendue par Django répond sur le port du backend.",
              "Vérifiez le port : le backend Django écoute sur 9000.")
    elif not service:
        etape('Service local', 'erreur', "Aucun service local renseigné.",
              "Indiquez par exemple « http://localhost:9000 ».")
    else:
        # ON MESURE AU LIEU DE SUPPOSER. Le diagnostic tourne sur la machine
        # où ce service est censé écouter : c'est la seule étape qui peut
        # être vérifiée, et elle se contentait de répéter la règle.
        ecoute, detail = sonder_le_service_local(service)
        if ecoute is True:
            etape('Service local', 'ok',
                  f"La règle vise « {service} ». {detail}")
        elif ecoute is False:
            # ORION SAIT VERS QUOI CORRIGER, et ne le disait pas. Le service
            # où Django écoute se lit sur la règle de l'hôte de l'ERP : la
            # même information qui sert déjà à avertir d'une route
            # détournée. Dire « corrigez » sans nommer la cible laisse
            # chercher un numéro de port que l'écran a sous la main.
            from .cloudflare_service import meme_point_d_arrivee
            from .propagation_dns import service_de_l_erp
            attendu = service_de_l_erp(tunnel)
            # `meme_point_d_arrivee` et non une comparaison de texte :
            # « localhost:9000 » et « 127.0.0.1:9000 » sont le même service,
            # et conseiller de remplacer l'un par l'autre ferait chercher un
            # défaut qui n'existe pas.
            if attendu and not meme_point_d_arrivee(attendu, service):
                remede = (
                    f"L'ERP de ce tunnel écoute sur « {attendu} » — lu sur "
                    "la règle de son propre nom d'hôte, ce n'est pas une "
                    "supposition. Un site géré par Orion, qu'il soit rendu "
                    "depuis la base ou servi depuis son dossier, est servi "
                    "PAR Orion : modifiez cette règle pour viser "
                    f"« {attendu} », puis republiez.")
            else:
                remede = (
                    "Lancez le service attendu sur ce port, ou corrigez le "
                    "service de cette règle pour viser celui qui écoute.")
            etape('Service local', 'erreur',
                  f"La règle vise « {service} ». {detail}", remede)
        else:
            etape('Service local', 'ok',
                  f"La règle vise « {service} ». {detail}")

    # ── 4 bis. L'enregistrement DNS mene-t-il au tunnel ? ────────────────
    #
    # LE PREMIER MAILLON MANQUAIT A CE DIAGNOSTIC. Il interrogeait le
    # connecteur, la route, le service et le domaine — tout sauf le DNS,
    # c'est-a-dire le seul maillon que le VISITEUR rencontre en premier. Un
    # nom peut donc avoir un tunnel sain, une route publiee et un service
    # correct, et ne jamais y arriver.
    #
    # Le cas vecu : « siecle.shop » portait un A vers 104.21.24.160, une IP
    # de Cloudflare. Le visiteur recevait « Error 1000 — DNS points to
    # prohibited IP », un ecran qui ne ressemble a aucune des deux causes de
    # l'erreur 1033 et qu'aucune etape ne savait expliquer.
    cible = f'{tunnel.tunnel_id}.cfargotunnel.com'
    enregistrements = _enregistrements_du_nom(account, hostname)
    if enregistrements is None:
        etape('Enregistrement DNS', 'inconnu',
              "Cloudflare n'a pas répondu sur la zone de ce nom.",
              "Le jeton doit pouvoir lire « Zone > DNS ».")
    else:
        cname = next((e for e in enregistrements
                      if e.get('type') == 'CNAME'), None)
        bloquant = next((e for e in enregistrements
                         if e.get('type') in ('A', 'AAAA')), None)
        if bloquant is not None:
            contenu = bloquant.get('content') or ''
            if est_une_ip_de_cloudflare(contenu):
                detail = (
                    f"« {hostname} » porte un enregistrement "
                    f"{bloquant.get('type')} vers {contenu}, une adresse du "
                    "réseau de Cloudflare : le nom se renvoie à lui-même et "
                    "le visiteur reçoit « Error 1000 — DNS points to "
                    "prohibited IP ». Le site est mort, quel que soit l'état "
                    "du tunnel.")
            else:
                detail = (
                    f"« {hostname} » porte un enregistrement "
                    f"{bloquant.get('type')} vers {contenu} au lieu du CNAME "
                    "du tunnel. Cloudflare interdit les deux sur un même "
                    "nom, et la requête ne passera jamais par le tunnel.")
            etape('Enregistrement DNS', 'erreur', detail,
                  "Employez le bouton de remplacement : il supprime cet "
                  "enregistrement et pose le CNAME à sa place.")
        elif cname is None:
            etape('Enregistrement DNS', 'erreur',
                  f"Aucun enregistrement DNS pour « {hostname} » : le nom ne "
                  "résout nulle part.",
                  "Employez « Sync DNS » pour poser le CNAME du tunnel.")
        elif (cname.get('content') or '').strip().rstrip('.').lower() != cible:
            etape('Enregistrement DNS', 'erreur',
                  f"Le CNAME de « {hostname} » vise "
                  f"{cname.get('content')} et non {cible} : il mène à un "
                  "autre tunnel, ou ailleurs.",
                  "Employez « Sync DNS » pour le faire pointer vers ce "
                  "tunnel-ci.")
        else:
            etape('Enregistrement DNS', 'ok',
                  f"CNAME correct : {hostname} → {cible}.")

    # ── 5. Le domaine est-il declare dans l'ERP ? ────────────────────────
    #
    # Sans WebsiteDomain actif, Django repond 400 DisallowedHost et le site
    # n'est pas resolu : le tunnel aurait beau fonctionner, la page serait
    # une erreur.
    from .models import WebsiteDomain
    from django.db.models import Q

    declare = WebsiteDomain.objects.filter(
        Q(status='active') | Q(dns_verified=True), domain=hostname).exists()
    if declare:
        etape('Domaine dans l’ERP', 'ok',
              f"« {hostname} » est déclaré et actif.")
    else:
        etape('Domaine dans l’ERP', 'erreur',
              f"Aucun domaine actif « {hostname} » dans l'ERP. Django "
              "refusera la requête (400) même si le tunnel fonctionne.",
              "Ajoutez-le dans « Domaines » et passez-le en actif.")

    return etapes
