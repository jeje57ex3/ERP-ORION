from django.conf import settings
from django.db import models
from django.utils import timezone


class OrionHANode(models.Model):
    ROLE_CHOICES = [
        ('primary', 'Principal'),
        ('secondary', 'Secondaire'),
        ('observer', 'Observateur'),
    ]

    STATUS_CHOICES = [
        ('unknown', 'Inconnu'),
        ('healthy', 'Sain'),
        ('warning', 'Avertissement'),
        ('down', 'Hors ligne'),
        ('maintenance', 'Maintenance'),
        ('active', 'Actif'),
        ('passive', 'Passif'),
        ('promoting', 'Promotion en cours'),
        ('disabled', 'Désactivé'),
    ]

    node_id = models.SlugField(max_length=120, unique=True)
    name = models.CharField(max_length=180)

    role = models.CharField(max_length=40, choices=ROLE_CHOICES, default='secondary')
    status = models.CharField(max_length=40, choices=STATUS_CHOICES, default='unknown')

    base_url = models.URLField(blank=True)
    public_ip = models.GenericIPAddressField(null=True, blank=True)
    private_ip = models.GenericIPAddressField(null=True, blank=True)

    region = models.CharField(max_length=80, blank=True)

    # Rang de préséance, et NON le rôle courant. Les deux étaient confondus :
    # le rôle se déplace à chaque bascule, la préséance est une décision
    # d'exploitation qui ne bouge pas. Un ancien principal rétrogradé garde
    # donc sa priorité 1, ce qui est précisément ce qui le désigne pour
    # reprendre la main quand il revient.
    priority = models.PositiveIntegerField(
        default=100,
        verbose_name='Rang de préséance',
        help_text='1 = reprend la main en priorité, 2 = secours, 3 = dernier '
                  'recours. Indépendant du rôle courant.',
    )

    is_enabled = models.BooleanField(
        default=True,
        verbose_name='Serveur actif dans la grappe',
        help_text='Décoché, ce serveur est retiré de la grappe : il n’est '
                  'plus interrogé, ne peut plus recevoir la main, et ne '
                  'compte plus dans la majorité requise pour une bascule '
                  'automatique. C’est ainsi qu’on retire un serveur — le '
                  'laisser simplement éteint le garde dans le décompte, et '
                  'peut bloquer les écritures sur le survivant.',
    )
    is_current_active = models.BooleanField(default=False)
    is_failover_target = models.BooleanField(
        default=False,
        verbose_name='Peut recevoir la main',
        help_text='Décoché, ce serveur ne sera jamais promu, même seul '
                  'survivant.',
    )
    allow_auto_failover = models.BooleanField(
        default=True,
        verbose_name='Promotion automatique autorisée',
        help_text='Décoché, ce serveur ne peut être promu que par un '
                  'administrateur, jamais par la surveillance.',
    )

    last_heartbeat_at = models.DateTimeField(null=True, blank=True)

    # Date du RETOUR en bon état, pas du dernier battement de cœur. Permet
    # d'exiger une stabilité durable avant de rendre la main à un serveur qui
    # revient : un serveur qui oscille entre marche et panne satisferait
    # sinon le contrôle à chacun de ses passages en bon état.
    healthy_since = models.DateTimeField(
        'En bon état depuis', null=True, blank=True,
        help_text='Réinitialisée à chaque passage hors ligne.',
    )
    last_health_payload = models.JSONField(default=dict, blank=True)

    app_version = models.CharField(max_length=80, blank=True)
    git_commit = models.CharField(max_length=80, blank=True)

    database_role = models.CharField(max_length=40, default='unknown')
    database_status = models.CharField(max_length=40, default='unknown')
    replication_lag_seconds = models.PositiveIntegerField(null=True, blank=True)

    media_sync_status = models.CharField(max_length=40, default='unknown')
    media_last_sync_at = models.DateTimeField(null=True, blank=True)

    # ─── Répartition de charge ───────────────────────────────────────────────
    # Le poids et le rôle de trafic sont SÉPARÉS du rang de préséance, qui ne
    # concerne que la bascule. Les confondre serait une erreur de conception :
    # un serveur peut parfaitement encaisser la moitié des lectures tout en
    # étant le dernier qu'on veut voir prendre la main, et l'inverse se
    # rencontre tout autant.
    ROLE_TRAFIC_CHOICES = [
        ('lectures_ecritures', 'Lectures et écritures'),
        ('lectures_seules', 'Lectures seules'),
        ('secours', 'Secours — aucun trafic tant que tout va bien'),
        ('hors_rotation', 'Hors rotation — jamais de trafic'),
    ]

    role_trafic = models.CharField(
        max_length=24, choices=ROLE_TRAFIC_CHOICES, default='secours',
        verbose_name='Rôle dans la répartition',
        help_text='« Secours » est le défaut : un serveur neuf ne reçoit pas '
                  'de trafic avant que vous le décidiez.',
    )

    poids_repartition = models.PositiveSmallIntegerField(
        default=10,
        verbose_name='Poids',
        help_text='Part relative du trafic. Deux serveurs à 10 et 30 se '
                  'partagent 25 % / 75 %. Ignoré par le DNS, qui ne sait pas '
                  'exprimer de poids.',
    )

    # ─── Réseau privé : clés échangées par la liaison ────────────────────────
    # Ces deux champs sont ce qui a supprimé l'échange de clés à la main.
    # Auparavant il fallait, sur chaque machine, afficher sa clé publique
    # WireGuard, la recopier sur l'autre, et recommencer dans l'autre sens —
    # pour chaque paire de serveurs. Avec n serveurs, n(n−1) copies.
    #
    # La liaison les relève désormais toute seule auprès du serveur distant et
    # les consigne ici. Comme la base est répliquée, un troisième serveur
    # relié au premier reçoit du même coup les clés de tous les autres.
    cle_wireguard = models.CharField(
        max_length=64, blank=True,
        verbose_name='Clé publique WireGuard',
        help_text='Relevée automatiquement lors de la liaison.',
    )

    endpoint_wireguard = models.CharField(
        max_length=200, blank=True,
        verbose_name='Point de contact WireGuard',
        help_text='Hôte et port UDP, relevés lors de la liaison.',
    )

    notes = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = 'high_availability'
        ordering = ['priority', 'name']
        indexes = [
            models.Index(fields=['role', 'priority']),
            models.Index(fields=['is_current_active']),
            models.Index(fields=['is_failover_target']),
            models.Index(fields=['status']),
        ]

    def __str__(self):
        return f'{self.name} ({self.node_id})'

    @property
    def heartbeat_age_seconds(self):
        if not self.last_heartbeat_at:
            return None
        return int((timezone.now() - self.last_heartbeat_at).total_seconds())

    @property
    def is_stale(self):
        age = self.heartbeat_age_seconds
        return age is None or age > 120

    @property
    def stable_healthy_seconds(self):
        """Durée du bon état courant, ou None s'il n'est pas en bon état."""
        if not self.healthy_since:
            return None
        return int((timezone.now() - self.healthy_since).total_seconds())

    @property
    def can_be_failover_target(self):
        return (
            self.is_enabled
            and self.is_failover_target
            and self.role == 'secondary'
            and self.status in ('healthy', 'passive', 'warning')
        )

    @property
    def sert_du_trafic(self):
        """Ce serveur a-t-il vocation à recevoir du trafic de visiteurs ?

        Ne regarde QUE la volonté de l'exploitant, pas la santé du serveur :
        les deux questions se posent séparément et se répondent à des moments
        différents. `repartition.membres_de_la_rotation` combine les deux, et
        c'est là que l'état du moment entre en jeu.
        """
        return self.is_enabled and self.role_trafic in (
            'lectures_ecritures', 'lectures_seules',
        )

    @property
    def claims_to_be_writable(self):
        """Le serveur se dit inscriptible d'après son dernier bilan de santé.

        Sert à repérer un ancien principal qui revient sans avoir été
        rétrogradé : sa base accepte encore les écritures alors que le cluster
        a donné la main à un autre. C'est la situation à ne jamais laisser
        s'installer — deux bases divergentes, impossibles à fusionner.
        """
        lecture_seule = (self.last_health_payload or {}).get('read_only')
        return lecture_seule is False


class OrionHASettings(models.Model):
    failover_enabled = models.BooleanField(default=True)

    automatic_failover_enabled = models.BooleanField(
        default=False,
        help_text='Ne pas activer avant tests complets.',
    )

    require_manual_confirmation = models.BooleanField(default=True)
    failover_after_seconds = models.PositiveIntegerField(default=120)
    max_allowed_replication_lag_seconds = models.PositiveIntegerField(default=10)

    minimum_healthy_secondaries = models.PositiveIntegerField(
        default=1,
        help_text='Nombre minimal de serveurs secondaires disponibles.',
    )

    preferred_secondary_node = models.ForeignKey(
        OrionHANode,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='preferred_by_settings',
        help_text='Serveur secondaire préféré pour la bascule.',
    )

    allow_failover_to_secondary_2 = models.BooleanField(
        default=True,
        help_text='Autoriser la bascule vers le second serveur secondaire si le premier est indisponible.',
    )

    # ─── Clé de la grappe ────────────────────────────────────────────────────
    # LA CLÉ A QUITTÉ LE FICHIER .env POUR LA BASE, ET C'EST TOUT L'OBJET.
    #
    # Elle vivait dans `ORION_HA_SECRET`, à poser à l'identique dans le `.env`
    # de chaque machine, suivi d'un redémarrage de `orion-backend`. Trois
    # conséquences :
    #
    #   1. Aucune page ne pouvait la lire, la montrer ni la changer. Relier un
    #      serveur exigeait un terminal — alors que tout le reste de
    #      l'administration se fait depuis l'interface.
    #   2. Sa valeur par défaut, « CHANGE_ME », faisait paraître la haute
    #      disponibilité réglée alors qu'elle refusait tout.
    #   3. Deux valeurs différentes donnaient un 403 que rien ne distinguait
    #      d'un pare-feu.
    #
    # En base, elle est RÉPLIQUÉE : la poser une fois la porte à tous les
    # serveurs de la grappe. Seule la toute première liaison doit la
    # transporter à la main, par le jeton.
    #
    # EN CLAIR, ET DÉLIBÉRÉMENT. La chiffrer supposerait
    # `ORION_SECRET_ENCRYPTION_KEY` dans le `.env` — c'est-à-dire exactement
    # la dépendance qu'on vient de supprimer, déplacée d'un cran. Son exposition
    # est celle d'un `.env` lisible par qui a la machine : inchangée.
    cle_grappe = models.CharField(
        max_length=128, blank=True,
        verbose_name='Clé de la grappe',
        help_text='Engendrée automatiquement. Tous les serveurs reliés '
                  'partagent cette clé.',
    )

    cle_grappe_posee_le = models.DateTimeField(null=True, blank=True)

    # ─── Répartition de charge ───────────────────────────────────────────────
    # L'ERP est ce qu'on répartit : il ne peut pas se répartir lui-même. Deux
    # leviers, et ils ne font pas la même chose — d'où deux interrupteurs
    # séparés plutôt qu'un seul :
    #
    #   DNS    : plusieurs enregistrements pour un même nom. Assure la
    #            DISPONIBILITÉ (un serveur tombé quitte le tour) mais ignore
    #            les poids : trois serveurs donnent trois parts égales.
    #   nginx  : un bloc « upstream » sur le serveur de tête. Applique les
    #            POIDS pour de vrai, mais fait de ce serveur le point de
    #            passage de tout le trafic.
    #
    # Les deux ensemble donnent ce qu'on attend : le DNS écarte les serveurs
    # morts, nginx distribue le reste selon les poids.
    repartition_active = models.BooleanField(
        default=False,
        verbose_name='Répartir la charge entre les serveurs',
        help_text='Décoché, tout le trafic va au seul serveur actif, comme '
                  'avant.',
    )

    STRATEGIE_CHOICES = [
        ('poids', 'Selon les poids — chaque serveur reçoit sa part'),
        ('tourniquet', 'Tour de rôle — parts égales, poids ignorés'),
        ('moindre_charge', 'Au moins chargé — vers qui a le moins de connexions'),
        ('ip_collante', 'Par client — un visiteur garde son serveur'),
    ]

    repartition_strategie = models.CharField(
        max_length=20, choices=STRATEGIE_CHOICES, default='poids',
        verbose_name='Règle de répartition',
        help_text='« Par client » est nécessaire si les sessions ne sont pas '
                  'partagées entre serveurs.',
    )

    repartition_dns_active = models.BooleanField(
        default=False,
        verbose_name='Répartir par le DNS (Cloudflare)',
        help_text='Plusieurs enregistrements pour un même nom. Les poids ne '
                  "s'appliquent pas : le DNS ne sait pas les exprimer.",
    )

    repartition_dns_nom = models.CharField(
        max_length=180, blank=True,
        verbose_name='Nom à faire tourner',
        help_text='Ex. « app » ou « app.exemple.fr ». Vos domaines publics '
                  'pointent vers ce nom par CNAME.',
    )

    repartition_nginx_active = models.BooleanField(
        default=False,
        verbose_name='Répartir par nginx (poids réels)',
        help_text='Pose un bloc « upstream » sur CE serveur. Il devient alors '
                  'le point de passage du trafic.',
    )

    repartition_nginx_port = models.PositiveIntegerField(
        default=9000,
        verbose_name='Port applicatif des serveurs',
        help_text='Port sur lequel nginx joint Orion sur chaque serveur.',
    )

    repartition_retrait_auto = models.BooleanField(
        default=True,
        verbose_name='Retirer du tour un serveur en panne',
        help_text='Un serveur que la surveillance voit tomber quitte la '
                  'rotation, et y revient de lui-même. À décocher ferait '
                  'servir des erreurs à une part de vos visiteurs.',
    )

    # ─── Réseau privé entre sites ────────────────────────────────────────────
    # En production les serveurs ne partagent aucun réseau local. Il leur faut
    # un chemin privé unique, sur lequel passe TOUT : battements de cœur,
    # validation d'adhésion, réplication MySQL, synchronisation des médias.
    # Deux mécanismes séparés feraient deux fois plus de choses à casser — et
    # la réplication, elle, ne peut pas voyager en clair sur Internet.
    #
    # L'adresse privée se déduit du rang, comme le nom : rang 2 donne
    # 10.10.0.2. Un seul chiffre à retenir par serveur.
    mesh_subnet = models.CharField(
        max_length=40, default='10.10.0.0/24',
        verbose_name='Sous-réseau privé',
        help_text='Le dernier octet est le rang du serveur : rang 2 → 10.10.0.2.',
    )

    mesh_port = models.PositiveIntegerField(
        default=51820,
        verbose_name='Port WireGuard (UDP)',
        help_text='À ouvrir sur le pare-feu de chaque site.',
    )

    # ─── Retour d'un serveur (failback) ──────────────────────────────────────
    # Ce qui se passe quand un serveur tombé revient en bon état. Sans règle,
    # il revenait simplement « sain » dans la liste sans que rien ne tranche :
    # le serveur promu gardait la main indéfiniment, et le rang de préséance
    # ne servait plus à rien après la première bascule.
    FAILBACK_POLICY_CHOICES = [
        ('manual', 'Manuel — proposer, et attendre un administrateur'),
        ('never', 'Jamais — le serveur promu garde la main'),
        ('automatic', 'Automatique — le mieux classé reprend la main'),
    ]

    failback_policy = models.CharField(
        max_length=20,
        choices=FAILBACK_POLICY_CHOICES,
        default='manual',
        verbose_name="Au retour d'un serveur",
        help_text='« Automatique » ne rend la main que si le serveur est mieux '
                  'classé, stable depuis assez longtemps et sa réplication à '
                  'jour.',
    )

    failback_min_stable_seconds = models.PositiveIntegerField(
        default=300,
        verbose_name='Stabilité exigée avant de rendre la main',
        help_text='En secondes. Empêche un serveur qui oscille entre marche '
                  'et panne de reprendre la main à chaque passage en bon état.',
    )

    media_sync_enabled = models.BooleanField(default=True)
    database_replication_check_enabled = models.BooleanField(default=True)

    # Redirection du trafic par indirection : tous les domaines publics
    # pointent par CNAME vers l'enregistrement nommé ci-dessous, et la bascule
    # ne déplace que lui. Voir apps/high_availability/failover.py pour le
    # schéma complet, et docs/HAUTE-DISPONIBILITE.md pour la mise en place.
    cloudflare_failover_enabled = models.BooleanField(
        default=False,
        verbose_name='Déplacer les domaines à la bascule',
        help_text="Sans cette option, la bascule promeut la base mais le trafic "
                  "continue d'aller vers l'ancien serveur.",
    )
    cloudflare_zone_id = models.CharField(
        max_length=180, blank=True,
        verbose_name='Identifiant de zone Cloudflare',
        help_text='Facultatif si le nom ci-dessous est un domaine complet : la '
                  'zone est alors déduite automatiquement.',
    )
    cloudflare_dns_record_id = models.CharField(
        max_length=180, blank=True,
        verbose_name="Identifiant de l'enregistrement",
        help_text='Facultatif. Laissez vide pour retrouver automatiquement '
                  "l'enregistrement par son nom.",
    )
    cloudflare_record_name = models.CharField(
        max_length=180, default='erp',
        verbose_name="Nom de l'enregistrement d'indirection",
        help_text="Enregistrement que la bascule déplace, et vers lequel TOUS "
                  'vos domaines doivent pointer par CNAME (ex. « actif » ou '
                  '« actif.exemple.fr »). Il doit déjà exister dans la zone, '
                  'pointé vers le sous-domaine du serveur actif.',
    )

    notify_admins = models.BooleanField(default=True)
    notify_email = models.EmailField(blank=True)

    split_brain_protection_enabled = models.BooleanField(default=True)
    maintenance_mode_enabled = models.BooleanField(default=False)

    # ─── Élection : arbitrage de la bascule automatique ──────────────────────
    # La bascule automatique décidait sur la seule vue du serveur qui
    # l'exécute : « je ne joins plus le principal, donc je prends la main ».
    # Lors d'une coupure réseau, chaque serveur isolé tient ce raisonnement en
    # même temps — et deux serveurs se croient actifs. C'est la divergence
    # (split-brain), et elle est bien pire qu'une panne : deux bases acceptent
    # des écritures qu'aucune réconciliation automatique ne pourra fusionner.
    #
    # Un candidat doit donc obtenir la voix d'une MAJORITÉ des serveurs, et
    # chaque serveur ne vote qu'une fois par époque. Deux candidats ne peuvent
    # alors pas réunir une majorité dans la même époque : c'est la propriété
    # de sûreté d'une élection de chef, et c'est ce qui rend la divergence
    # structurellement impossible plutôt que simplement improbable.
    election_epoch = models.PositiveIntegerField(
        default=0,
        help_text="Numéro d'élection de CE serveur, strictement croissant.",
    )

    vote_epoch = models.PositiveIntegerField(
        default=0,
        help_text='Époque de la dernière voix accordée par ce serveur.',
    )

    vote_node_id = models.CharField(
        max_length=120,
        blank=True,
        help_text='Candidat à qui ce serveur a accordé sa voix.',
    )

    vote_at = models.DateTimeField(null=True, blank=True)

    # ─── Clôture du serveur actif privé de majorité ──────────────────────────
    # Exiger une majorité pour PROMOUVOIR interdit à une minorité d'élire un
    # nouveau chef. Cela ne suffit pourtant pas : le serveur DÉJÀ actif qui se
    # retrouve du mauvais côté d'une coupure continue, lui, de se croire actif
    # et d'accepter des écritures. Pendant ce temps, la majorité en élit un
    # autre — légitimement. Deux serveurs écrivent alors, et c'est la
    # divergence par un autre chemin.
    #
    # D'où cette clôture : le serveur actif vérifie périodiquement qu'il voit
    # encore une majorité de la grappe. S'il ne la voit plus, il refuse les
    # écritures jusqu'à la retrouver. Perdre l'écriture sur le serveur isolé
    # est le prix à payer, et c'est le bon : une indisponibilité s'attend et se
    # répare, une divergence se répare à la main, ligne par ligne.
    quorum_perdu = models.BooleanField(
        default=False,
        verbose_name='Majorité perdue',
        help_text='Posé automatiquement : ce serveur actif ne voit plus une '
                  'majorité de la grappe, et refuse donc les écritures.',
    )

    quorum_perdu_depuis = models.DateTimeField(null=True, blank=True)

    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = 'high_availability'
        verbose_name = 'Paramètres haute disponibilité'
        verbose_name_plural = 'Paramètres haute disponibilité'

    def __str__(self):
        return 'Paramètres haute disponibilité Orion'

    @classmethod
    def get_solo(cls):
        obj, _ = cls.objects.get_or_create(id=1)
        # La clé est posée à la première lecture, jamais laissée vide. Sans
        # cela, la haute disponibilité s'affichait réglée tout en refusant
        # chaque appel, parce que `ORION_HA_SECRET` valait encore
        # « CHANGE_ME » — un état qu'aucun écran ne nommait.
        if not obj.cle_grappe:
            obj.poser_cle(cls._cle_de_reprise(), tracer=False)
        return obj

    @staticmethod
    def _cle_de_reprise():
        """Clé reprise de l'ancien `.env`, ou tirée au sort.

        Reprendre `ORION_HA_SECRET` est ce qui permet à une grappe DÉJÀ en
        service de passer à ce mécanisme sans se couper : les deux serveurs
        lisent la même valeur de leur `.env`, l'adoptent chacun, et continuent
        de se parler. Sans cette reprise, le déploiement de cette version
        rendait les serveurs muets l'un à l'autre jusqu'à une nouvelle liaison
        manuelle.
        """
        from django.conf import settings as reglages

        ancien = (getattr(reglages, 'ORION_HA_SECRET', '') or '').strip()

        # TOUT CE QUI COMMENCE PAR « CHANGE_ME » EST UN GABARIT, PAS UNE CLÉ.
        #
        # Le test portait sur l'égalité exacte avec « CHANGE_ME », qui est le
        # défaut de `base.py`. Mais le gabarit livré,
        # deployment/appliance/templates/.env.example, porte
        # « CHANGE_ME_HA_SECRET » — une valeur différente, qu'une égalité
        # stricte adopte comme une vraie clé. Deux appliances déployées depuis
        # ce gabarit auraient alors partagé une clé publiquement connue, en se
        # parlant parfaitement : rien n'aurait signalé le problème.
        if ancien and not ancien.upper().startswith('CHANGE_ME'):
            return ancien
        return OrionHASettings.engendrer_cle()

    @staticmethod
    def engendrer_cle():
        """Clé de grappe neuve : 43 caractères, 256 bits d'entropie."""
        import secrets

        return secrets.token_urlsafe(32)

    def poser_cle(self, cle, tracer=True):
        """Écrit la clé de grappe et la date de pose."""
        self.cle_grappe = (cle or '').strip()
        self.cle_grappe_posee_le = timezone.now() if tracer else self.cle_grappe_posee_le
        self.save(update_fields=['cle_grappe', 'cle_grappe_posee_le'])
        return self.cle_grappe

    def regenerer_cle(self):
        """Remplace la clé par une neuve.

        Coupe la grappe jusqu'à ce que chaque autre serveur reçoive la
        nouvelle — par la réplication s'ils la reçoivent, par un nouveau jeton
        sinon. L'interface le dit avant d'agir.
        """
        return self.poser_cle(self.engendrer_cle())

    @property
    def cle_abregee(self):
        """Clé réduite à ses extrémités, pour l'affichage.

        Montrer la clé entière sur un écran qu'on partage, qu'on photographie
        ou qu'on projette la divulgue. Les extrémités suffisent à vérifier que
        deux serveurs portent la même.
        """
        cle = self.cle_grappe or ''
        if len(cle) <= 12:
            return '•' * len(cle)
        return f'{cle[:6]}…{cle[-4:]}'


class OrionHAReplicationStatus(models.Model):
    node = models.OneToOneField(
        OrionHANode,
        on_delete=models.CASCADE,
        related_name='replication_status',
    )

    database_status = models.CharField(max_length=40, default='unknown')
    io_thread_running = models.BooleanField(default=False)
    sql_thread_running = models.BooleanField(default=False)

    seconds_behind_primary = models.PositiveIntegerField(null=True, blank=True)

    primary_log_file = models.CharField(max_length=180, blank=True)
    primary_log_position = models.CharField(max_length=80, blank=True)

    checked_at = models.DateTimeField(auto_now=True)
    payload = models.JSONField(default=dict, blank=True)

    class Meta:
        app_label = 'high_availability'
        ordering = ['node__priority']

    def __str__(self):
        return f'Réplication {self.node.node_id}'


class OrionHAFailoverEvent(models.Model):
    EVENT_TYPE_CHOICES = [
        ('manual_failover', 'Bascule manuelle'),
        ('automatic_failover', 'Bascule automatique'),
        ('manual_failback', 'Retour manuel'),
        ('test', 'Test'),
    ]

    STATUS_CHOICES = [
        ('planned', 'Planifié'),
        ('running', 'En cours'),
        ('success', 'Succès'),
        ('failed', 'Échec'),
        ('cancelled', 'Annulé'),
        ('refused', 'Refusé faute de majorité'),
    ]

    event_type = models.CharField(max_length=60, choices=EVENT_TYPE_CHOICES)
    status = models.CharField(max_length=40, choices=STATUS_CHOICES, default='planned')

    from_node = models.ForeignKey(
        OrionHANode,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='failover_from_events',
    )
    to_node = models.ForeignKey(
        OrionHANode,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='failover_to_events',
    )

    reason = models.TextField(blank=True)
    steps = models.JSONField(default=list, blank=True)
    result_payload = models.JSONField(default=dict, blank=True)
    error_message = models.TextField(blank=True)

    started_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
    )

    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        app_label = 'high_availability'
        ordering = ['-started_at']

    def __str__(self):
        return f'{self.event_type} — {self.status}'


class OrionHAClusterLock(models.Model):
    active_node_id = models.CharField(max_length=120)
    lock_token = models.CharField(max_length=255, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = 'high_availability'
        verbose_name = 'Verrou cluster HA'

    def __str__(self):
        return f'Lock → {self.active_node_id}'

    @classmethod
    def get_lock(cls):
        obj, _ = cls.objects.get_or_create(
            id=1,
            defaults={
                'active_node_id': 'orion-primary',
                'lock_token': '',
            },
        )
        return obj
