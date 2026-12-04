from django import forms
from apps.high_availability.models import OrionHASettings, OrionHANode


class OrionHASettingsForm(forms.ModelForm):
    class Meta:
        model = OrionHASettings
        fields = [
            'failover_enabled',
            'automatic_failover_enabled',
            'require_manual_confirmation',
            'failover_after_seconds',
            'max_allowed_replication_lag_seconds',
            'minimum_healthy_secondaries',
            'preferred_secondary_node',
            'allow_failover_to_secondary_2',
            'failback_policy',
            'failback_min_stable_seconds',
            'media_sync_enabled',
            'database_replication_check_enabled',
            'cloudflare_failover_enabled',
            'cloudflare_zone_id',
            'cloudflare_dns_record_id',
            'cloudflare_record_name',
            'notify_admins',
            'notify_email',
            'split_brain_protection_enabled',
            'maintenance_mode_enabled',
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['preferred_secondary_node'].queryset = OrionHANode.objects.filter(
            role='secondary',
            is_enabled=True,
        ).order_by('priority')

    def clean(self):
        cleaned_data = super().clean()
        automatic = cleaned_data.get('automatic_failover_enabled')
        manual_confirmation = cleaned_data.get('require_manual_confirmation')
        failover_after = cleaned_data.get('failover_after_seconds')
        max_lag = cleaned_data.get('max_allowed_replication_lag_seconds')

        if automatic and manual_confirmation:
            raise forms.ValidationError(
                'Le failover automatique ne peut pas être activé si la confirmation manuelle est obligatoire.'
            )
        if failover_after and failover_after < 60:
            raise forms.ValidationError(
                'Le délai de failover doit être au minimum de 60 secondes.'
            )
        if max_lag is not None and max_lag > 300:
            raise forms.ValidationError(
                'Le retard de réplication maximum ne doit pas dépasser 300 secondes.'
            )
        return cleaned_data


class OrionHANodeForm(forms.ModelForm):
    class Meta:
        model = OrionHANode
        fields = [
            'node_id',
            'name',
            'role',
            'status',
            'base_url',
            'public_ip',
            'private_ip',
            'region',
            'priority',
            'is_enabled',
            'is_current_active',
            'is_failover_target',
            'allow_auto_failover',
            'role_trafic',
            'poids_repartition',
            'cle_wireguard',
            'endpoint_wireguard',
            'notes',
        ]

    def clean(self):
        cleaned_data = super().clean()
        role = cleaned_data.get('role')
        is_current_active = cleaned_data.get('is_current_active')

        # Le rang de préséance n'est PLUS lié au rôle. Les deux règles qui les
        # couplaient ici rendaient inéditable tout serveur ayant connu une
        # bascule : le promu portait le rôle principal avec un rang 2, et
        # l'ancien principal rétrogradé gardait son rang 1 — chacun des deux
        # cas déclenchait une erreur de validation sur une situation
        # parfaitement normale.
        if is_current_active and role != 'primary':
            raise forms.ValidationError(
                'Le serveur actif doit porter le rôle principal.'
            )

        if is_current_active:
            qs = OrionHANode.objects.filter(is_current_active=True)
            if self.instance and self.instance.pk:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise forms.ValidationError('Un autre serveur est déjà marqué comme actif.')

        return cleaned_data


class OrionHALiaisonForm(forms.Form):
    """Relier un serveur : un jeton collé, ou trois champs saisis.

    POURQUOI LES DEUX. Le jeton est la voie normale — une chaîne, un
    collage, rien à retaper. Mais il se perd : on régénère la clé, on reçoit
    l'adresse par téléphone, on répare une liaison depuis une sauvegarde. La
    saisie détaillée est la porte de secours, et une porte de secours
    verrouillée ne sert à rien.

    `clean` tranche entre les deux et renvoie TOUJOURS les trois valeurs sous
    `adresse`, `node_id` et `cle`, si bien que la vue n'a jamais à savoir
    laquelle des deux voies a été prise.
    """

    jeton = forms.CharField(
        label='Jeton de liaison', required=False,
        widget=forms.Textarea(attrs={'rows': 3}),
        help_text='Copié depuis la page « Clé de liaison » de l\'autre '
                  'serveur. Il porte à lui seul l\'adresse, l\'identifiant '
                  'et la clé.',
    )

    adresse = forms.CharField(
        label='Adresse du serveur', max_length=200, required=False,
        help_text='Ex. serveur2.exemple.fr. Le https:// est ajouté si vous '
                  'l\'omettez.',
    )
    node_id = forms.CharField(
        label='Identifiant du serveur', max_length=120, required=False,
        help_text='Facultatif : il est de toute façon relevé sur le serveur '
                  'lui-même. Renseigné, il sert de contrôle.',
    )
    cle = forms.CharField(
        label='Clé de la grappe', max_length=128, required=False,
        help_text='Celle affichée par l\'autre serveur.',
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for champ in self.fields.values():
            if not isinstance(champ.widget, forms.CheckboxInput):
                champ.widget.attrs.setdefault('class', 'orion-form-control')

    def clean(self):
        donnees = super().clean()
        jeton_brut = (donnees.get('jeton') or '').strip()

        if jeton_brut:
            from apps.high_availability.jeton import JetonInvalide, lire_jeton

            try:
                lu = lire_jeton(jeton_brut)
            except JetonInvalide as exc:
                # L'erreur est portée par le champ « jeton » et non par le
                # formulaire entier : c'est là que l'exploitant doit regarder,
                # et un message global le laisserait chercher.
                self.add_error('jeton', str(exc))
                return donnees

            donnees['adresse'] = lu['adresse']
            donnees['node_id'] = lu['node_id']
            donnees['cle'] = lu['cle']
            return donnees

        manquants = [
            etiquette for champ, etiquette in
            (('adresse', 'l\'adresse'), ('cle', 'la clé'))
            if not (donnees.get(champ) or '').strip()
        ]
        if manquants:
            raise forms.ValidationError(
                'Collez un jeton de liaison, ou renseignez au minimum '
                + ' et '.join(manquants) + '.'
            )
        return donnees


class OrionHAAdresseLocaleForm(forms.Form):
    """Adresse à laquelle les AUTRES serveurs joignent celui-ci.

    Demandée séparément parce que ce serveur ne peut pas la deviner : il voit
    l'en-tête Host de la requête en cours, qui peut être un nom interne, une
    adresse IP, ou le nom d'un proxy. Et elle entre dans le jeton — un jeton
    portant une adresse que personne d'autre ne résout ne sert à rien.
    """

    adresse = forms.CharField(
        label='Adresse publique de ce serveur', max_length=200,
        help_text='Son sous-domaine propre, ex. serveur1.exemple.fr. C\'est '
                  'cette adresse qui entre dans le jeton.',
    )
    nom = forms.CharField(
        label='Nom affiché', max_length=180, required=False,
        help_text='Facultatif. Ex. « Siège, Lille ».',
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for champ in self.fields.values():
            champ.widget.attrs.setdefault('class', 'orion-form-control')


class OrionHARepartitionForm(forms.ModelForm):
    """Réglages de la répartition de charge et des serveurs de secours."""

    class Meta:
        model = OrionHASettings
        fields = [
            'repartition_active',
            'repartition_strategie',
            'repartition_retrait_auto',
            'repartition_dns_active',
            'repartition_dns_nom',
            'repartition_nginx_active',
            'repartition_nginx_port',
            'preferred_secondary_node',
            'failback_policy',
            'failback_min_stable_seconds',
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['preferred_secondary_node'].queryset = (
            OrionHANode.objects.filter(is_enabled=True).order_by('priority')
        )
        self.fields['preferred_secondary_node'].label = 'Serveur de secours préféré'
        for champ in self.fields.values():
            if not isinstance(champ.widget, forms.CheckboxInput):
                champ.widget.attrs.setdefault('class', 'orion-form-control')

    def clean_repartition_dns_nom(self):
        nom = (self.cleaned_data.get('repartition_dns_nom') or '').strip()
        nom = nom.strip('.').lower()
        if nom.startswith('http://') or nom.startswith('https://'):
            raise forms.ValidationError(
                "Indiquez le nom seul, sans https:// : c'est un nom DNS, pas "
                'une adresse de page.'
            )
        return nom

    def clean(self):
        donnees = super().clean()

        if donnees.get('repartition_dns_active') and not donnees.get('repartition_dns_nom'):
            # Bloquant, et non un simple avertissement : activer la
            # répartition DNS sans nom à publier donne une case cochée qui ne
            # fait rien, et c'est précisément le genre de réglage qu'on croit
            # en service.
            self.add_error(
                'repartition_dns_nom',
                'Obligatoire dès que la répartition par DNS est activée : '
                "sans nom, il n'y a rien à faire tourner.",
            )

        port = donnees.get('repartition_nginx_port')
        if port is not None and not (1 <= port <= 65535):
            self.add_error(
                'repartition_nginx_port', 'Un port va de 1 à 65535.',
            )

        return donnees


class OrionHAPoidsForm(forms.ModelForm):
    """Poids et rôle de trafic d'UN serveur, édités depuis le tableau.

    Un formulaire par ligne, plutôt qu'un formulaire géant : on règle la
    répartition serveur par serveur, en regardant la part que chacun reçoit.
    """

    class Meta:
        model = OrionHANode
        fields = [
            'role_trafic',
            'poids_repartition',
            'is_failover_target',
            'allow_auto_failover',
            'priority',
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        # UN FORM PLACÉ DANS UN <tr> EST HISSÉ HORS DU TABLEAU PAR LE
        # NAVIGATEUR. C'est la règle d'analyse HTML : un <form> ne peut pas
        # être l'enfant direct d'une ligne de tableau, et le navigateur le
        # déplace avant la table — ses champs se retrouvent alors en dehors,
        # et le bouton envoie un formulaire vide. Le défaut ne se voit pas à
        # la lecture du gabarit, seulement à l'usage.
        #
        # L'attribut `form` du HTML5 résout cela proprement : les champs
        # restent dans leurs cellules et désignent le formulaire par son
        # identifiant, posé dans une seule cellule.
        ancre = f'repartition-{self.instance.pk}' if self.instance.pk else ''

        for champ in self.fields.values():
            if not isinstance(champ.widget, forms.CheckboxInput):
                champ.widget.attrs.setdefault('class', 'orion-form-control')
            if ancre:
                champ.widget.attrs['form'] = ancre

    def clean_poids_repartition(self):
        poids = self.cleaned_data.get('poids_repartition')
        role = (self.data.get('role_trafic') or '').strip()
        if not poids and role in ('lectures_ecritures', 'lectures_seules'):
            raise forms.ValidationError(
                'Un poids nul écarte ce serveur du tour alors que son rôle '
                "l'y inscrit : les deux réglages se contrediraient. Mettez au "
                'moins 1, ou choisissez « Hors rotation ».'
            )
        return poids


class OrionHAMeshForm(forms.ModelForm):
    """Réglages du réseau privé : un sous-réseau, un port.

    Ces deux champs existaient sur le modèle sans être exposés nulle part :
    impossible de les changer autrement qu'en base. Le reste de la
    configuration WireGuard se déduit du rang du serveur.
    """

    class Meta:
        model = OrionHASettings
        fields = ['mesh_subnet', 'mesh_port']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for champ in self.fields.values():
            champ.widget.attrs.setdefault('class', 'orion-form-control')

    def clean_mesh_subnet(self):
        import ipaddress

        brut = (self.cleaned_data.get('mesh_subnet') or '').strip()
        try:
            reseau = ipaddress.ip_network(brut, strict=False)
        except ValueError:
            raise forms.ValidationError(
                'Sous-réseau illisible. Attendu : une notation CIDR comme '
                '10.10.0.0/24.'
            )
        if not reseau.is_private:
            raise forms.ValidationError(
                'Utilisez une plage privée (10.x, 172.16-31.x, 192.168.x) : '
                'une plage publique détournerait du trafic qui ne vous '
                'appartient pas.'
            )
        if reseau.num_addresses < 4:
            raise forms.ValidationError(
                f'{reseau} ne laisse aucune place pour des serveurs. '
                'Élargissez le préfixe.'
            )
        return str(reseau)

    def clean_mesh_port(self):
        port = self.cleaned_data.get('mesh_port') or 0
        if not (1024 <= port <= 65535):
            raise forms.ValidationError(
                'Choisissez un port entre 1024 et 65535.'
            )
        return port


class OrionHAPeerForm(forms.Form):
    """Déclaration d'un pair WireGuard À LA MAIN — porte de secours.

    CE N'EST PLUS LA VOIE NORMALE. Les clés WireGuard sont échangées toutes
    seules par la liaison : on colle un jeton, et les deux serveurs se
    déclarent mutuellement. Ce formulaire n'existe plus que pour les cas où
    cet échange ne peut pas aboutir — WireGuard absent d'un côté au moment de
    la liaison, clé régénérée sur une machine, réparation depuis une
    sauvegarde.

    Il est conservé parce qu'une porte de secours verrouillée ne sert à rien :
    sans elle, une liaison dont l'échange de clés a échoué serait
    irrécupérable depuis l'interface, et il faudrait un terminal.

    L'adresse privée n'est pas demandée : elle se déduit du rang. Demander les
    deux permettrait de les saisir en désaccord.
    """

    rang = forms.IntegerField(
        label='Rang du serveur', min_value=1,
        help_text='Son rang dans la grappe, tel que la liste des serveurs '
                  "reliés l'affiche.",
    )
    cle_publique = forms.CharField(
        label='Clé publique WireGuard',
        help_text="Affichée par « Initialiser » sur l'autre serveur. "
                  'Normalement inutile : la liaison la relève seule.',
    )
    endpoint = forms.CharField(
        label='Adresse publique et port', required=False,
        help_text='Ex. serveur2.exemple.fr:51820. Facultatif si ce serveur-ci '
                  'est derrière un NAT et que l\'autre initie la liaison.',
    )

    def __init__(self, *args, rang_local=None, cle_locale='', **kwargs):
        self.rang_local = str(rang_local or '')
        self.cle_locale = (cle_locale or '').strip()
        super().__init__(*args, **kwargs)
        for champ in self.fields.values():
            champ.widget.attrs.setdefault('class', 'orion-form-control')

    def clean_rang(self):
        rang = self.cleaned_data.get('rang')
        if self.rang_local and str(rang) == self.rang_local:
            raise forms.ValidationError(
                f'Le rang {rang} est celui de CE serveur. Indiquez le rang de '
                "l'AUTRE serveur."
            )
        return rang

    def clean_cle_publique(self):
        cle = (self.cleaned_data.get('cle_publique') or '').strip()
        if self.cle_locale and cle == self.cle_locale:
            raise forms.ValidationError(
                'Cette clé est celle de CE serveur. WireGuard refuse un pair '
                "portant la clé de l'interface, et l'interface resterait "
                "arrêtée. Copiez la clé affichée sur l'AUTRE serveur."
            )
        # Une clé WireGuard est 32 octets en base64, soit 44 caractères finissant
        # par « = ». Le contrôle évite d'écrire dans la configuration une ligne
        # que wg-quick refusera ensuite, en laissant l'interface inactive.
        if len(cle) != 44 or not cle.endswith('='):
            raise forms.ValidationError(
                'Une clé publique WireGuard fait 44 caractères et se termine '
                "par « = ». Vérifiez que vous n'avez pas collé autre chose, "
                "comme une clé SSH ou la sortie complète d'une commande."
            )
        return cle
