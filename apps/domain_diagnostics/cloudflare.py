import requests
from django.conf import settings


class CloudflareAPIError(Exception):
    pass


class CloudflareClient:
    BASE_URL = 'https://api.cloudflare.com/client/v4'

    def __init__(self, api_token=None):
        self.api_token = (
            api_token
            or getattr(settings, 'ORION_CLOUDFLARE_API_TOKEN', '')
            or self._jeton_depuis_compte_enregistre()
        )
        if not self.api_token:
            raise CloudflareAPIError(
                'Aucun jeton Cloudflare disponible. Connectez un compte dans '
                "Sites web > Cloudflare, ou renseignez ORION_CLOUDFLARE_API_TOKEN "
                'dans le .env.'
            )

    @staticmethod
    def _jeton_depuis_compte_enregistre():
        """Jeton du compte Cloudflare connecté dans l'interface, à défaut d'env.

        Sans ce repli, la page Observabilité signalait « Token Cloudflare
        manquant » alors qu'un compte était bel et bien connecté et
        fonctionnel : le diagnostic ne lisait que la variable
        d'environnement, jamais la base. Un faux négatif d'autant plus
        trompeur que la variable d'env n'est pas renseignée par le
        provisioning de l'appliance.

        Il s'agit d'une sonde système, consultée par les seuls
        superutilisateurs : on prend le premier compte actif, sans contexte
        d'entreprise — aucune donnée d'entreprise n'est exposée, seule la
        joignabilité de l'API est rapportée.
        """
        try:
            from apps.websites.models_domains import CloudflareAccount
            compte = (CloudflareAccount.objects.filter(is_active=True).first()
                      or CloudflareAccount.objects.first())
        except Exception:
            return ''
        return (compte.api_token or '').strip() if compte else ''

    @property
    def _headers(self):
        return {
            'Authorization': f'Bearer {self.api_token}',
            'Content-Type': 'application/json',
        }

    def _request(self, method, path, **kwargs):
        url = f'{self.BASE_URL}{path}'
        try:
            response = requests.request(method, url, headers=self._headers, timeout=20, **kwargs)
        except requests.RequestException as exc:
            raise CloudflareAPIError(f'Erreur réseau Cloudflare : {exc}')
        try:
            data = response.json()
        except Exception:
            raise CloudflareAPIError(f'Réponse Cloudflare invalide (HTTP {response.status_code})')
        if not data.get('success', False):
            errors = data.get('errors', [])
            msg = '; '.join(e.get('message', str(e)) for e in errors) if errors else str(response.status_code)
            raise CloudflareAPIError(f'Erreur Cloudflare : {msg}')
        return data.get('result')

    def verify_token(self):
        return self._request('GET', '/user/tokens/verify')

    def list_zones(self, name=None):
        params = {}
        if name:
            params['name'] = name
        return self._request('GET', '/zones', params=params) or []

    def get_zone_id(self, zone_name):
        zones = self.list_zones(name=zone_name)
        if not zones:
            raise CloudflareAPIError(f'Zone Cloudflare introuvable : {zone_name}')
        return zones[0]['id']

    def get_zone(self, zone_id):
        """Zone complète depuis son identifiant — l'inverse de get_zone_id.

        Sert notamment à retrouver le nom de la zone pour compléter une
        étiquette seule en nom de domaine (voir la bascule HA, qui n'a souvent
        que « actif » et un identifiant de zone).
        """
        return self._request('GET', f'/zones/{zone_id}')

    def list_dns_records(self, zone_id, name=None, record_type=None):
        params = {}
        if name:
            params['name'] = name
        if record_type:
            params['type'] = record_type
        return self._request('GET', f'/zones/{zone_id}/dns_records', params=params) or []

    def create_dns_record(self, zone_id, record_type, name, content, proxied=True, ttl=1):
        return self._request('POST', f'/zones/{zone_id}/dns_records', json={
            'type': record_type, 'name': name, 'content': content,
            'ttl': ttl, 'proxied': proxied,
        })

    def update_dns_record(self, zone_id, record_id, record_type, name, content, proxied=True, ttl=1):
        return self._request('PUT', f'/zones/{zone_id}/dns_records/{record_id}', json={
            'type': record_type, 'name': name, 'content': content,
            'ttl': ttl, 'proxied': proxied,
        })

    def patch_dns_record(self, zone_id, record_id, **payload):
        return self._request('PATCH', f'/zones/{zone_id}/dns_records/{record_id}', json=payload)

    def delete_dns_record(self, zone_id, record_id):
        """Supprime un enregistrement DNS.

        Ajouté pour la rotation de répartition de charge, qui doit retirer du
        tour le sous-domaine d'un serveur sorti de service. C'est la seule
        opération de ce client qui détruise quelque chose : l'appelant lui
        passe un identifiant d'enregistrement qu'il a lui-même relevé et
        filtré, jamais un nom.
        """
        return self._request('DELETE', f'/zones/{zone_id}/dns_records/{record_id}')

    def get_zone_setting(self, zone_id, setting_name):
        return self._request('GET', f'/zones/{zone_id}/settings/{setting_name}')

    def edit_zone_setting(self, zone_id, setting_name, value):
        return self._request('PATCH', f'/zones/{zone_id}/settings/{setting_name}', json={'value': value})

    def get_ssl_mode(self, zone_id):
        result = self.get_zone_setting(zone_id, 'ssl')
        return result.get('value') if result else None

    def set_ssl_mode(self, zone_id, value):
        valid = {'off', 'flexible', 'full', 'strict', 'origin_pull'}
        if value not in valid:
            raise CloudflareAPIError(f'Mode SSL invalide : {value}. Valeurs acceptées : {", ".join(valid)}')
        return self.edit_zone_setting(zone_id, 'ssl', value)

    def set_always_use_https(self, zone_id, enabled=True):
        return self.edit_zone_setting(zone_id, 'always_use_https', 'on' if enabled else 'off')

    # ─── Les tunnels ─────────────────────────────────────────────────────
    #
    # CE QUI MANQUAIT. Ce client connaissait les zones, les enregistrements
    # DNS et les réglages SSL — tout sauf la pièce qui porte réellement le
    # trafic. Sur cette installation, nginx n'est pas sur le chemin : un
    # tunnel cloudflared parle directement à gunicorn. Quand un site ne
    # répond plus, la zone est verte, l'enregistrement DNS est juste, le
    # mode SSL est correct, et pourtant rien ne passe.
    #
    # Le diagnostic s'arrêtait donc exactement avant la cause. Trois pannes
    # déjà vécues, toutes invisibles depuis l'ERP : un tunnel éteint, un
    # nom d'hôte sans règle d'ingress, et une règle d'ingress reprise d'un
    # autre site qui pointait vers le mauvais service.
    #
    # LE CHEMIN D'ACCÈS. Les tunnels ne vivent pas sous une zone mais sous
    # un COMPTE : /accounts/{id}/cfd_tunnel, et non /zones/{id}/... C'est
    # pour cela qu'il faut d'abord un identifiant de compte, que le client
    # n'avait jamais eu à connaître.
    #
    # LA PERMISSION. Lire un tunnel demande « Cloudflare Tunnel: Read » au
    # niveau du COMPTE. Un jeton taillé pour les zones seules échoue ici
    # avec un message d'autorisation, pas avec une liste vide : le message
    # d'erreur est donc relayé tel quel plutôt qu'avalé, sinon un défaut de
    # droits ressemblerait à « aucun tunnel ».

    def list_accounts(self):
        """Les comptes visibles par ce jeton."""
        return self._request('GET', '/accounts') or []

    def premier_compte_id(self):
        """L'identifiant du compte, quand l'installation n'en a qu'un.

        Renvoie None plutôt que de lever : l'appelant doit pouvoir dire
        « tunnels non vérifiés » sans faire échouer tout le diagnostic.
        """
        try:
            comptes = self.list_accounts()
        except CloudflareAPIError:
            return None
        return comptes[0].get('id') if comptes else None

    def list_tunnels(self, account_id, include_deleted=False):
        """Les tunnels du compte, avec leur état.

        Chaque entrée porte `status` : healthy, degraded, down ou inactive.
        « inactive » veut dire qu'aucun connecteur ne s'est jamais
        présenté ; « down », qu'il y en a eu un et qu'il n'y en a plus.
        La distinction compte : la première est une configuration jamais
        finie, la seconde est une panne.
        """
        params = {} if include_deleted else {'is_deleted': 'false'}
        return self._request(
            'GET', f'/accounts/{account_id}/cfd_tunnel', params=params) or []

    def get_tunnel(self, account_id, tunnel_id):
        return self._request(
            'GET', f'/accounts/{account_id}/cfd_tunnel/{tunnel_id}')

    def list_tunnel_connections(self, account_id, tunnel_id):
        """Les connecteurs actuellement connectés. Vide = rien ne répond."""
        return self._request(
            'GET',
            f'/accounts/{account_id}/cfd_tunnel/{tunnel_id}/connections') or []

    def get_tunnel_configuration(self, account_id, tunnel_id):
        """Les règles d'ingress : quel nom d'hôte va vers quel service.

        C'est ici que se lit « ce domaine mène-t-il où je crois ». Le
        résultat a la forme {'config': {'ingress': [{'hostname': ...,
        'service': ...}, ...]}}, la dernière règle étant l'attrape-tout
        sans nom d'hôte.
        """
        return self._request(
            'GET',
            f'/accounts/{account_id}/cfd_tunnel/{tunnel_id}/configurations')

    @staticmethod
    def tunnel_id_depuis_cname(contenu):
        """Extrait l'identifiant du tunnel d'un CNAME cfargotunnel.

        Un nom d'hôte servi par un tunnel a un enregistrement CNAME vers
        « <uuid>.cfargotunnel.com ». C'est le seul lien entre un domaine et
        son tunnel : il n'existe nulle part ailleurs dans l'API.
        Renvoie None si ce n'est pas un CNAME de tunnel.
        """
        if not contenu:
            return None
        contenu = str(contenu).strip().rstrip('.').lower()
        suffixe = '.cfargotunnel.com'
        if not contenu.endswith(suffixe):
            return None
        return contenu[:-len(suffixe)] or None

    def regle_d_ingress(self, account_id, tunnel_id, hostname):
        """La règle qui sert ce nom d'hôte, ou None s'il n'y en a pas.

        L'attrape-tout final (règle sans hostname) n'est PAS renvoyé : un
        domaine qui ne tombe que sur l'attrape-tout n'est pas configuré,
        et le dire « None » est plus utile que de rendre une règle qui
        mène ailleurs.
        """
        config = self.get_tunnel_configuration(account_id, tunnel_id) or {}
        regles = (config.get('config') or {}).get('ingress') or []
        hostname = (hostname or '').strip().rstrip('.').lower()
        for regle in regles:
            nom = (regle.get('hostname') or '').strip().rstrip('.').lower()
            if not nom:
                continue
            if nom == hostname:
                return regle
            if nom.startswith('*.') and hostname.endswith(nom[1:]):
                return regle
        return None
