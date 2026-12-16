"""
Orion ERP — Configuration de base (partagée tous environnements)
"""
from pathlib import Path
from decouple import config

BASE_DIR = Path(__file__).resolve().parent.parent.parent

SECRET_KEY = config('SECRET_KEY', default='django-insecure-erp-btp-dev-key-change-in-production')
ALLOWED_HOSTS = config('ALLOWED_HOSTS', default='localhost,127.0.0.1').split(',')
# [o for o in ... if o] : une valeur d'env vide donne [''] via .split(','),
# pas [] — Django (4_0.E001) rejette cette chaîne vide comme origine sans
# schéma. Se produit en pratique sur l'appliance Proxmox quand aucun domaine
# n'est fourni au déploiement (accès par IP uniquement).
CSRF_TRUSTED_ORIGINS = [o for o in config('CSRF_TRUSTED_ORIGINS', default='').split(',') if o]

# ─── Applications ──────────────────────────────────────────────────────────────
DJANGO_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.humanize',
]

THIRD_PARTY_APPS = [
    'crispy_forms',
    'crispy_bootstrap5',
    'widget_tweaks',
    'django_filters',
    'django_extensions',
    'simple_history',
    'rest_framework',
    'corsheaders',
    'import_export',
    'django_celery_beat',
]

LOCAL_APPS = [
    'apps.core',
    'apps.private_saas.apps.PrivateSaaSConfig',
    'apps.accounts',
    'apps.access_control',
    # Double authentification, codes de recuperation, appareils de
    # confiance. Elle complete accounts.UserProfile.two_factor_enabled, qui
    # n'etait qu'une case a cocher sans rien derriere : l'utilisateur
    # l'activait et il ne se passait rien.
    'apps.user_security',
    'apps.crm',
    'apps.sales',
    'apps.accounting',
    'apps.fiscal_pt',
    'apps.purchases',
    'apps.inventory',
    'apps.documents',
    'apps.hr',
    'apps.payroll',
    'apps.support',
    'apps.workflow',
    'apps.portals',
    'apps.btp',
    'apps.configurator',
    'apps.ecommerce',
    'apps.commerce',
    'apps.production',
    'apps.audio',
    'apps.bi',
    'apps.api',
    'apps.websites',
    # Editeur visuel de pages (glisser-deposer de sections) pour les
    # sites de apps.websites. Etait sur le disque, complete -- quatre
    # modeles, dix modules de rendu, cinq gabarits -- et absente de
    # LOCAL_APPS comme des URLs.
    'apps.site_builder',
    'apps.dashboard',
    'apps.notifications',
    'apps.translations',
    'apps.backups.apps.BackupsConfig',
    'apps.competitor_intelligence.apps.CompetitorIntelligenceConfig',
    'apps.lunea.apps.LuneaConfig',

    # ── Phase 1 — Modules innovants ───────────────────────────────────────────
    'apps.smart_alerts',
    'apps.smart_automations',
    'apps.audit_compliance',
    'apps.customer_360',

    # ── Phase 2 — Opérations & Documents ─────────────────────────────────────
    'apps.workflow_center',
    'apps.smart_documents',
    'apps.smart_planning',
    'apps.quality_incidents',

    # ── Phase 3 — Intelligence & API ─────────────────────────────────────────
    'apps.orion_assistant',
    'apps.predictive_analytics',
    'apps.api_webhooks',
    'apps.integration_center',

    # ── Phase 4 — Système & Infrastructure ───────────────────────────────────
    'apps.backup_center',
    'apps.system_observability',

    # ── Phase 5 — Modules Métier Spécialisés ─────────────────────────────────
    'apps.siecle_creations',
    'apps.lunea_beauty_profile',
    'apps.btp_smart_site_log',

    # ── Launch — Waitlist & Contact ───────────────────────────────────────────
    'apps.launch',

    # ── Infrastructure — Haute disponibilité ─────────────────────────────────
    'apps.high_availability.apps.HighAvailabilityConfig',

    # ── Système — Mises à jour ────────────────────────────────────────────────
    'apps.system_updates.apps.SystemUpdatesConfig',

    # ── Sites web — Paramètres boutique ──────────────────────────────────────
    'apps.website_shop_settings.apps.WebsiteShopSettingsConfig',

    # ── Intelligence Artificielle ─────────────────────────────────────────────
    'apps.orion_ai.apps.OrionAIConfig',
    'apps.mobile_web.apps.MobileWebConfig',

    # ── Amélioration continue PDCA ────────────────────────────────────────────
    'apps.continuous_improvement.apps.ContinuousImprovementConfig',

    # ── Dashboard Widgets ─────────────────────────────────────────────────────
    'apps.dashboard_widgets.apps.DashboardWidgetsConfig',

    # ── Diagnostic Domaines & Cloudflare ──────────────────────────────────────
    'apps.domain_diagnostics.apps.DomainDiagnosticsConfig',

    # ── Santé du système ───────────────────────────────────────────────────────
    'apps.system_health.apps.SystemHealthConfig',

    # ── Site vitrine Orion et mesure des performances ─────────────────────────
    #
    # Les deux dernieres applications dormantes. orion_website est le site
    # vitrine PUBLIC du produit (onze pages, aucun modele, aucune garde) :
    # ses pages telechargement et installation etaient inaccessibles, donc
    # personne ne pouvait recuperer l'application de bureau ni la mobile.
    # performance_monitor enregistre des mesures de performance et les
    # affiche a l'equipe (@staff_member_required).
    'apps.orion_website.apps.OrionWebsiteConfig',
    'apps.performance_monitor.apps.PerformanceMonitorConfig',

    # ── Personnalisation des sites, domaines, commandes ───────────────────────
    #
    # Trois dernieres applications gardees par require_company_module et
    # jamais declarees : site_customization (quinze vues, quatre modeles),
    # domain_manager (six vues, un modele, code module « domains ») et
    # orders (quatre vues, sans modele propre -- elle lit ceux de la
    # boutique).
    'apps.site_customization.apps.SiteCustomizationConfig',
    'apps.domain_manager.apps.DomainManagerConfig',
    'apps.orders.apps.OrdersConfig',

    # ── Planning et temps dedies ──────────────────────────────────────────────
    #
    # Sept modeles, trente-six routes, vingt-deux gabarits, un ordonnanceur
    # automatique et une bibliotheque de filtres de gabarit. Vingt-huit de
    # ses vues sont gardees par require_company_module('work_planning') --
    # le plus gros ensemble de vues rendues inaccessibles par le code
    # module manquant.
    'apps.work_planning.apps.WorkPlanningConfig',

    # ── Formations internes ───────────────────────────────────────────────────
    #
    # Six modeles, dix-neuf vues, huit gabarits, une API et une commande de
    # donnees d'exemple, sur le disque et jamais declares. Ses dix-neuf
    # vues sont gardees par require_company_module('internal_training'),
    # code qui etait lui aussi absent de ALL_MODULE_CODES : meme branchee,
    # l'application aurait refuse toutes ses pages.
    'apps.internal_training.apps.InternalTrainingConfig',

    # ── Observabilité, fiabilité et opérations ────────────────────────────────
    #
    # Quatorze modeles, sept services, quatre taches Celery, vingt vues et
    # quinze gabarits etaient sur le disque sans que l'application soit
    # declaree. Ses 25 tests etaient les SEULS echecs de la suite, et ils
    # echouaient tous sur la meme erreur :
    #
    #   RuntimeError: Model class apps.orion_ops.models.ServiceComponent
    #   doesn't declare an explicit app_label and isn't in an application
    #   in INSTALLED_APPS.
    #
    # Autrement dit, ils n'avaient jamais pu tourner.
    'apps.orion_ops.apps.OrionOpsConfig',
]

INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS

# ─── Middleware ────────────────────────────────────────────────────────────────
# ─── Mesure de la latence ─────────────────────────────────────────────────────
#
# ORION_SLOW_REQUEST_MS : au-dela, la requete est jugee LENTE, journalisee
# et toujours enregistree.
#
# ORION_PERF_SAMPLE_RATE : une requete sur N est enregistree meme si elle est
# rapide. C'est ce qui donne une LATENCE -- mediane, 95e centile, maximum --
# et non un simple journal des incidents. Tout enregistrer serait plus simple
# et intenable : plusieurs dizaines de milliers de lignes par jour pour
# mesurer un ERP qui se porte bien.
#
# A 20, une installation a 10 000 requetes par jour produit environ 500
# lignes quotidiennes : assez pour une mediane fiable, assez peu pour que la
# purge hebdomadaire suffise.
ORION_SLOW_REQUEST_MS = config('ORION_SLOW_REQUEST_MS', default=800, cast=int)
ORION_PERF_SAMPLE_RATE = config('ORION_PERF_SAMPLE_RATE', default=20, cast=int)

MIDDLEWARE = [
    # EN PREMIER, et c'est indispensable : Django refuse un hote inconnu
    # (400 DisallowedHost) des le premier appel a get_host(). Ce middleware
    # doit donc avoir autorise le domaine AVANT que quoi que ce soit ne
    # l'interroge.
    'apps.websites.domaine_vitrine_middleware.HotesDesSitesMiddleware',
    # AUSSI HAUT QUE POSSIBLE, c'est-a-dire juste apres celui du dessus et
    # AVANT SecurityMiddleware : place plus bas, il ne mesurerait que ce qui
    # reste apres les middlewares qui le precedent, et une lenteur venue de
    # l'un d'eux serait invisible -- precisement celle qu'on cherche. Ici, la
    # duree mesuree est celle que le navigateur subit reellement, y compris
    # la redirection vers HTTPS que SecurityMiddleware peut rendre seul.
    #
    # Il n'etait declare NULLE PART. L'application figurait dans
    # INSTALLED_APPS, son modele, sa vue et son gabarit existaient -- mais
    # rien ne mesurait quoi que ce soit, donc la page de performance
    # n'affichait rien et paraissait cassee.
    #
    # PUIS IL A GLISSE. Ajoute en position 1 par f1534c8, il est passe en
    # position 2 quand 3fade63 a insere HotesDesSitesMiddleware devant lui --
    # pour une bonne raison, et sans voir qu'il repoussait celui-ci. La
    # mesure excluait donc de nouveau deux middlewares. Un test le disait
    # depuis ce jour-la ; il faut onze minutes de suite complete pour
    # l'entendre. Si un middleware doit un jour passer en tete, qu'il passe
    # APRES celui-ci.
    'apps.performance_monitor.middleware.PerformanceMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'apps.core.middleware.SetupRequiredMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.locale.LocaleMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    # APRES AuthenticationMiddleware, et c'est indispensable.
    #
    # Il etait place juste apres SetupRequiredMiddleware, donc AVANT que
    # request.user n'existe : son exemption « sauf les Super Admin » lisait
    # getattr(request, 'user', None) -> None, et ne s'appliquait donc
    # JAMAIS. Pendant une maintenance, l'administrateur se verrouillait
    # dehors avec tout le monde -- il ne lui restait que /admin/ et
    # /orion-admin/, exemptes par chemin. Defaut constate par un test.
    'apps.core.middleware.MaintenanceModeMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'simple_history.middleware.HistoryRequestMiddleware',
    # APRES AuthenticationMiddleware, comme MaintenanceModeMiddleware et
    # pour la meme raison : il lit request.user, qui n'existe pas avant.
    #
    # Et APRES CompanyMiddleware n'aurait pas d'importance ici -- mais
    # AVANT lui evite de resoudre l'entreprise courante pour une requete
    # qui va de toute facon etre redirigee vers la verification 2FA.
    'apps.user_security.middleware.RequireTwoFactorMiddleware',
    # APRES la 2FA, et c'est l'ordre qui compte.
    #
    # Un compte cree depuis accounts:user_create porte un code provisoire
    # recu par courriel, et doit le remplacer. Place AVANT la verification
    # 2FA, ce passage oblige serait un contournement de la 2FA : on
    # changerait son mot de passe sans avoir presente son second facteur.
    #
    # Il lui faut MessageMiddleware (plus haut) pour poser son bandeau, et
    # AuthenticationMiddleware pour request.user.
    'apps.accounts.middleware.changement_de_mot_de_passe.'
    'ChangementDeMotDePasseRequisMiddleware',
    'apps.core.middleware.CompanyMiddleware',
    'apps.core.middleware.AuditLogMiddleware',
    'apps.translations.middleware.OrionLanguageMiddleware',
    'apps.websites.middleware.WebsiteResolverMiddleware',
    # APRES le resolveur, qui pose « request.website » : celui-ci s'en sert
    # pour reecrire « / » vers la vitrine du site attache au nom d'hote.
    # Sans lui, un domaine branche sur un site arrivait sur la racine de
    # l'ERP — l'ecran de connexion — et non sur le site.
    # ENTRE LE RESOLVEUR ET LA VITRINE, et les deux cotes comptent.
    #
    # APRES le resolveur : il lit « request.website », et herite ainsi de
    # ce que celui-ci decide deja -- maintenance, publication.
    #
    # AVANT la vitrine : celle-ci reecrirait le chemin vers
    # « /sites/<slug>/... », une adresse qui ne correspond a aucune route
    # pour un site livre en fichiers. Le site rendrait alors 404 sur son
    # propre domaine.
    'apps.websites.site_statique.SiteStatiqueMiddleware',
    # AVANT la reecriture des vitrines, qui enverrait vers « /sites/<slug>/ »
    # une adresse sans route pour le site de presentation d'Orion. APRES
    # `WebsiteResolverMiddleware`, dont il lit « request.website ».
    'apps.orion_website.domaine_middleware.SiteOrionParDomaineMiddleware',
    'apps.websites.domaine_vitrine_middleware.VitrineParDomaineMiddleware',
    'apps.high_availability.middleware.HAActiveNodeWriteProtectionMiddleware',
    'apps.core.middleware.NoCacheMiddleware',
]

ROOT_URLCONF = 'erp_btp.urls'

# ─── Templates ────────────────────────────────────────────────────────────────
TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.template.context_processors.i18n',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'apps.core.context_processors.erp_context',
                'apps.core.context_processors.navigation_context',
                'apps.access_control.context_processors.available_modules',
                'apps.access_control.context_processors.current_company_permissions',
                'apps.core.context_processors.brand_context',
                'apps.orion_ai.context_processors.orion_ai_context',
            ],
        },
    },
]

WSGI_APPLICATION = 'erp_btp.wsgi.application'

# ─── Base de données ──────────────────────────────────────────────────────────
DATABASES = {
    'default': {
        'ENGINE': config('DB_ENGINE', default='django.db.backends.mysql'),
        'NAME': config('DB_NAME', default='orion_core'),
        'USER': config('DB_USER', default='root'),
        'PASSWORD': config('DB_PASSWORD', default=''),
        'HOST': config('DB_HOST', default='127.0.0.1'),
        'PORT': config('DB_PORT', default='3306'),
        'OPTIONS': {
            'charset': 'utf8mb4',
            'init_command': "SET sql_mode='STRICT_TRANS_TABLES'",
        },
        'CONN_MAX_AGE': 60,
        # INDISPENSABLE des que CONN_MAX_AGE est non nul.
        #
        # Avec CONN_MAX_AGE a 60, chaque worker gunicorn garde sa connexion
        # MySQL ouverte et la reutilise. Django appelle bien
        # close_if_unusable_or_obsolete() au debut de chaque requete, mais
        # -- source de Django lue -- cette methode ne teste la connexion
        # QUE si une erreur s'est deja produite, ou si l'age depasse
        # CONN_MAX_AGE. Une connexion coupee cote serveur, jeune et sans
        # erreur, passe donc pour saine.
        #
        # Consequence constatee en production : apres un redemarrage du
        # serveur ou de MariaDB, la PREMIERE requete de chaque worker
        # echoue en erreur 500 (« MySQL server has gone away »). Cette
        # erreur marque la connexion, la requete suivante la ferme, et tout
        # revient a la normale -- d'ou un 500 qui disparait au rechargement
        # et ne laisse aucune trace comprehensible.
        #
        # Avec ce reglage (Django 4.1+), Django verifie la connexion une
        # fois par requete et se reconnecte en silence. Cout : un aller-
        # retour leger par requete, contre une erreur 500 a chaque
        # redemarrage.
        'CONN_HEALTH_CHECKS': True,
    }
}

# ─── Double authentification ──────────────────────────────────────────────────
#
# A FAUX par defaut, et c'est un choix delibere. Le code de user_security
# defaut a True : enregistrer l'application aurait force TOUS les super
# administrateurs a configurer la 2FA des la requete suivante, sur un ERP
# en service. Si quoi que ce soit cloche dans ce parcours -- gabarit,
# horloge decalee, telephone indisponible -- l'administrateur se retrouve
# verrouille dehors de son propre outil, par une mise a jour qu'il n'a pas
# demandee.
#
# La 2FA reste disponible et s'active compte par compte depuis
# /account/security/. Passez ce reglage a True quand VOUS decidez de
# l'imposer, et apres l'avoir essayee sur votre propre compte.
ORION_2FA_REQUIRED_FOR_SUPERUSERS = config(
    'ORION_2FA_REQUIRED_FOR_SUPERUSERS', default=False, cast=bool)

DATABASE_ROUTERS = ['apps.core.db_router.CompanyDatabaseRouter']

# ─── Cache ────────────────────────────────────────────────────────────────────
#
# Il n'y en avait AUCUN, et ce n'etait pas un manque de vitesse : c'etait un
# defaut de correction.
#
# Sans reglage, Django retombe sur LocMemCache -- un cache par PROCESSUS.
# orion-backend lance gunicorn avec « --workers 3 » : trois caches, chacun
# invisible aux deux autres, tous perdus a chaque redemarrage. Or le cache
# porte deja, dans ce depot, des choses qui ne supportent pas cela :
#
#   * apps/ecommerce/auth_views.py stocke le jeton de reinitialisation de mot
#     de passe des boutiques UNIQUEMENT dans le cache. Le courriel est ecrit
#     par un worker, le clic du client atterrit sur un autre : deux fois sur
#     trois, « Lien expire ou invalide » sur un lien parfaitement valide. Et
#     tout redemarrage d'orion-backend annule les liens en attente.
#   * apps/websites/security.py et apps/configurator/public_api.py limitent le
#     debit des formulaires publics. Un compteur par processus ne limite pas :
#     la limite reelle valait jusqu'au triple de celle qui est ecrite (10
#     soumissions par heure et par IP devenaient 30).
#   * apps/websites/services/domain_resolver.py invalide par cache.delete().
#     Un seul worker sur trois recevait l'invalidation ; les deux autres
#     servaient l'ancien domaine jusqu'a expiration.
#
# Le defaut reste LocMemCache ICI, pour qu'un poste de developpement et la
# suite de tests fonctionnent sans installer Redis. production.py le remplace
# par le Redis qui tourne deja sur la VM.
CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
        'LOCATION': 'orion-local',
    }
}

# ─── Auth ─────────────────────────────────────────────────────────────────────
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LOGIN_URL = '/accounts/login/'
LOGIN_REDIRECT_URL = '/dashboard/'
LOGOUT_REDIRECT_URL = '/accounts/login/'

# ─── Internationalisation ─────────────────────────────────────────────────────
LANGUAGE_CODE = 'fr'
TIME_ZONE = 'Europe/Paris'
USE_I18N = True
USE_L10N = True
USE_TZ = True

LANGUAGES = [
    ('fr', 'Français'),
    ('en', 'English'),
    ('es', 'Español'),
    ('de', 'Deutsch'),
    ('it', 'Italiano'),
    ('nl', 'Nederlands'),
    ('pt', 'Português'),
]

LOCALE_PATHS = [BASE_DIR / 'locale']

# ─── Emplacements de stockage ─────────────────────────────────────────────────
#
# `emplacement()` accepte un chemin RELATIF (interprete sous BASE_DIR, le
# comportement historique) ou ABSOLU (/mnt/donnees/media), ce qui permet de
# poser une categorie de fichiers sur un autre disque sans toucher au code.
#
# Avant, MEDIA_ROOT et STATIC_ROOT etaient ecrits « BASE_DIR / 'media' » :
# codes en dur, donc impossibles a deplacer autrement qu'avec un lien
# symbolique pose a la main en SSH -- ce que fait l'appliance aujourd'hui
# ($ORION_HOME/uploads <- backend/media).
#
# BACKUP_DIR et LOG_DIR etaient ecrits « BASE_DIR / config(...) ». Un chemin
# absolu y fonctionnait DEJA, mais par accident : `Path('/a/b') / '/c/d'`
# rend `/c/d`, pathlib remplacant la base. On ne s'appuie plus sur cet
# effet de bord, on l'ecrit.
#
# Les noms de cles sont ceux que le provisioning ecrit DEJA dans le .env de
# l'appliance (voir deployment/proxmox-appliance/provisioning/02-deploy-orion.sh,
# « MEDIA_ROOT=... » et « STATIC_ROOT=... ») : ces deux lignes y figuraient et
# Django ne les lisait nulle part. Reutiliser ces noms rend le .env existant
# effectif, plutot que d'ajouter une deuxieme cle concurrente.
def emplacement(cle, defaut):
    """Un repertoire de stockage, relatif a BASE_DIR ou absolu."""
    from pathlib import Path as _Path

    brut = str(config(cle, default=defaut) or defaut).strip()
    chemin = _Path(brut).expanduser()
    return chemin if chemin.is_absolute() else (BASE_DIR / chemin)


# ─── Fichiers statiques ───────────────────────────────────────────────────────
STATIC_URL = '/static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = emplacement('STATIC_ROOT', 'staticfiles')
STATICFILES_STORAGE = 'whitenoise.storage.CompressedManifestStaticFilesStorage'

MEDIA_URL = '/media/'
# Les medias sont le premier candidat au deplacement : photos, PDF,
# documents RH prives, images du builder, APK mobiles -- jamais purges,
# grossissent indefiniment.
MEDIA_ROOT = emplacement('MEDIA_ROOT', 'media')

# Ou l'installeur de l'application PC est attendu. Sous MEDIA_ROOT par defaut :
# c'est le volume persistant de l'appliance (/opt/orion/uploads), donc un
# emplacement qui survit aux mises a jour et qui est deja sauvegarde. Un
# chemin hors de ce volume serait perdu au premier redeploiement.
ORION_DESKTOP_DIR = config('ORION_DESKTOP_DIR', default='')

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# ─── Crispy Forms ─────────────────────────────────────────────────────────────
CRISPY_ALLOWED_TEMPLATE_PACKS = 'bootstrap5'
CRISPY_TEMPLATE_PACK = 'bootstrap5'

# ─── DRF ──────────────────────────────────────────────────────────────────────
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'rest_framework.authentication.SessionAuthentication',
    ],
    'DEFAULT_PERMISSION_CLASSES': [
        'rest_framework.permissions.IsAuthenticated',
    ],
    'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.PageNumberPagination',
    'PAGE_SIZE': 25,
    'DEFAULT_THROTTLE_CLASSES': [
        'rest_framework.throttling.AnonRateThrottle',
        'rest_framework.throttling.UserRateThrottle',
    ],
    'DEFAULT_THROTTLE_RATES': {
        'anon': '100/hour',
        'user': '1000/hour',
    },
}

# ─── CORS ─────────────────────────────────────────────────────────────────────
# Filtre les entrées vides (cf. CSRF_TRUSTED_ORIGINS plus haut) : une valeur
# d'env présente mais vide (ex: CORS_ALLOWED_ORIGINS= dans le .env de
# l'appliance Proxmox sans domaine fourni) N'utilise PAS le default ci-dessous
# — decouple ne retombe sur le default que si la clé est absente, pas vide.
CORS_ALLOWED_ORIGINS = [o for o in config(
    'CORS_ALLOWED_ORIGINS',
    default='http://localhost:3000,http://127.0.0.1:3000,http://localhost:5173,http://127.0.0.1:5173'
).split(',') if o]

CORS_ALLOW_CREDENTIALS = True

# ─── Stripe ───────────────────────────────────────────────────────────────────
STRIPE_PUBLIC_KEY     = config('STRIPE_PUBLIC_KEY',     default='')
STRIPE_SECRET_KEY     = config('STRIPE_SECRET_KEY',     default='')
STRIPE_WEBHOOK_SECRET = config('STRIPE_WEBHOOK_SECRET', default='')

# ─── Session ──────────────────────────────────────────────────────────────────
SESSION_ENGINE = 'django.contrib.sessions.backends.db'
SESSION_COOKIE_AGE = 86400 * 30
SESSION_SAVE_EVERY_REQUEST = True
SESSION_COOKIE_HTTPONLY = True

# ─── Messages ─────────────────────────────────────────────────────────────────
#
# `StockageTraduit` DERIVE DE SessionStorage, pas du FallbackStorage de
# Django : ce projet a choisi de garder les messages cote serveur, et un
# repli en cookie les ferait traverser le reseau. Ajouter une traduction ne
# doit rien changer d'autre.
#
# Il traduit les bandeaux A L'AFFICHAGE, selon la langue de l'interface.
# Sur 721 appels a messages.success/error/warning/info de ce depot, CINQ
# passaient par gettext : une interface en portugais servait donc des pages
# portugaises surmontees de bandeaux francais. Le stockage est le seul point
# par lequel ils passent tous, quel que soit le gabarit qui les affiche.
#
# Voir apps/translations/messages_auto.py pour l'ordre des sources.
MESSAGE_STORAGE = 'apps.translations.message_storage.StockageTraduit'

# ─── Email ────────────────────────────────────────────────────────────────────
# ─── Courriels ────────────────────────────────────────────────────────────────
#
# Le backend passe par apps.core.mail, qui lit les reglages EN BASE
# (core.ReglagesMail, page /orion-admin/courriels/) et retombe sur le repli
# ci-dessous quand aucun n'est actif. Motif : EMAIL_HOST et les siens
# n'existaient que dans le .env du serveur, donc modifiables seulement par
# SSH et apres un redemarrage de gunicorn -- une fonction d'administration
# qui exige un terminal n'est pas administrable.
#
# development.py et testing.py ecrasent EMAIL_BACKEND (console et memoire),
# donc ni le poste de developpement ni la suite de tests ne passent par ce
# backend.
EMAIL_BACKEND = 'apps.core.mail.BackendMailOrion'

# Ce que fait l'ERP tant qu'aucun reglage n'est actif en base.
#
# La cle lue est « EMAIL_BACKEND » du .env, et c'est voulu : elle y etait
# documentee depuis toujours (.env.example la mentionne) et RIEN NE LA
# LISAIT -- base.py ne la declarait pas et production.py ecrasait le backend
# en dur. Un operateur qui y posait le backend « console » n'obtenait aucun
# effet. Elle gouverne desormais le repli, c'est-a-dire exactement ce
# qu'elle pretendait gouverner.
ORION_MAIL_BACKEND_DE_REPLI = config(
    'EMAIL_BACKEND', default='django.core.mail.backends.smtp.EmailBackend')

DEFAULT_FROM_EMAIL = config('DEFAULT_FROM_EMAIL', default='no-reply@orion-erp.local')
EMAIL_HOST = config('EMAIL_HOST', default='localhost')
EMAIL_PORT = config('EMAIL_PORT', default=25, cast=int)
EMAIL_USE_TLS = config('EMAIL_USE_TLS', default=False, cast=bool)
EMAIL_HOST_USER = config('EMAIL_HOST_USER', default='')
EMAIL_HOST_PASSWORD = config('EMAIL_HOST_PASSWORD', default='')

# ─── Upload fichiers ──────────────────────────────────────────────────────────
#
# ATTENTION : CES DEUX LIGNES NE PLAFONNENT AUCUN TELEVERSEMENT.
#
# Elles portaient la meme valeur sous ce titre, ce qui se lit comme « les
# fichiers sont limites a 20 Mo ». Ce n'etait le cas d'aucune des deux.
#
#   FILE_UPLOAD_MAX_MEMORY_SIZE est le seuil au-dela duquel un fichier passe
#   de la memoire a un fichier temporaire sur disque. Il decide OU le fichier
#   atterrit, pas s'il est accepte.
#
#   DATA_UPLOAD_MAX_MEMORY_SIZE borne le corps d'une requete, mais les
#   parties « fichier » n'y sont PAS comptees : dans
#   django/http/multipartparser.py, la comptabilite d'octets et sa
#   verification sont a l'interieur de `if item_type == FIELD:`, et la
#   branche FILE ne controle qu'un NOMBRE de fichiers.
#
# Le plafond reel est pose par apps/core/upload_guard.py, qui compte pendant
# la lecture et refuse avant d'ecrire. Voir sa docstring pour les chemins
# exemptes (import de sauvegarde, installeur de l'application PC).
FILE_UPLOAD_MAX_MEMORY_SIZE = 20 * 1024 * 1024  # seuil memoire -> disque
DATA_UPLOAD_MAX_MEMORY_SIZE = 20 * 1024 * 1024  # corps hors fichiers

# Le vrai plafond, en octets. 0 le desactive.
ORION_TAILLE_MAX_TELEVERSEMENT = config(
    'ORION_TAILLE_MAX_TELEVERSEMENT', default=20 * 1024 * 1024, cast=int)

# `PlafondDeTaille` doit venir EN PREMIER : les gestionnaires recoivent les
# blocs dans l'ordre, et il doit refuser avant que TemporaryFileUploadHandler
# ait ecrit sur le disque.
FILE_UPLOAD_HANDLERS = [
    'apps.core.upload_guard.PlafondDeTaille',
    'django.core.files.uploadhandler.MemoryFileUploadHandler',
    'django.core.files.uploadhandler.TemporaryFileUploadHandler',
]

# ─── Sécurité commune ─────────────────────────────────────────────────────────
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = 'DENY'

# ─── Répertoires applicatifs ──────────────────────────────────────────────────
BACKUP_DIR = emplacement('BACKUP_DIR', 'backups')
LOG_DIR = emplacement('LOG_DIR', 'logs')

# ─── SaaS Privé Multi-Entreprises ────────────────────────────────────────────
ORION_PRIVATE_SAAS_MODE       = True
ORION_PUBLIC_SIGNUP_ENABLED   = False
ORION_SUPER_ADMIN_REQUIRED    = True

# ─── Gestion des domaines Orion ERP ──────────────────────────────────────────
ORION_PUBLIC_IP                    = config('ORION_PUBLIC_IP',                   default='0.0.0.0')
ORION_SITES_CNAME                  = config('ORION_SITES_CNAME',                 default='sites.orion-erp.com')
ORION_ERP_CNAME                    = config('ORION_ERP_CNAME',                   default='erp.orion-erp.com')
ORION_CLIENT_PORTAL_CNAME          = config('ORION_CLIENT_PORTAL_CNAME',         default='client.orion-erp.com')
ORION_DOMAIN_VERIFICATION_PREFIX   = 'orion-verification'
ORION_TEMP_DOMAIN_SUFFIX           = config('ORION_TEMP_DOMAIN_SUFFIX',          default='orion-sites.local')

# ─── Haute disponibilité (HA) ─────────────────────────────────────────────────
ORION_HA_ENABLED    = config('ORION_HA_ENABLED',    default=False, cast=bool)

ORION_NODE_ID       = config('ORION_NODE_ID',       default='orion-primary')
ORION_NODE_ROLE     = config('ORION_NODE_ROLE',     default='primary')
ORION_NODE_PRIORITY = config('ORION_NODE_PRIORITY', default=1, cast=int)
ORION_NODE_REGION   = config('ORION_NODE_REGION',   default='local')

# Sous-domaine propre à CE serveur (ex. serveur1.exemple.fr). Distinct des
# domaines de service : il désigne la machine, pas l'application, et sert de
# cible stable à l'enregistrement d'indirection de la bascule. Il doit figurer
# dans ALLOWED_HOSTS, sinon les battements de cœur entre nœuds sont rejetés en
# 400 DisallowedHost — et tous les nœuds paraissent hors ligne.
ORION_NODE_DOMAIN   = config('ORION_NODE_DOMAIN',   default='')

ORION_PRIMARY_URL     = config('ORION_PRIMARY_URL',     default='')
ORION_SECONDARY_1_URL = config('ORION_SECONDARY_1_URL', default='')
ORION_SECONDARY_2_URL = config('ORION_SECONDARY_2_URL', default='')
ORION_PUBLIC_ERP_URL  = config('ORION_PUBLIC_ERP_URL',  default='')

ORION_HA_SECRET = config('ORION_HA_SECRET', default='CHANGE_ME')

# Cle privee du compte orion, utilisee par rsync pour pousser les medias vers
# les autres serveurs. Sans elle, la copie echoue en demandant un mot de passe
# -- que BatchMode refuse de fournir, donc sans message utile. Posee par
# « orion-mesh.sh media-key ».
ORION_MEDIA_SYNC_SSH_KEY = config(
    'ORION_MEDIA_SYNC_SSH_KEY',
    default='/opt/orion/.ssh/id_ed25519',
)

ORION_HA_FAILOVER_AFTER_SECONDS         = config('ORION_HA_FAILOVER_AFTER_SECONDS',         default=120,  cast=int)
ORION_HA_MAX_REPLICATION_LAG_SECONDS    = config('ORION_HA_MAX_REPLICATION_LAG_SECONDS',    default=10,   cast=int)
ORION_HA_REQUIRE_MANUAL_CONFIRMATION    = config('ORION_HA_REQUIRE_MANUAL_CONFIRMATION',    default=True, cast=bool)
ORION_HA_AUTOMATIC_FAILOVER_ENABLED     = config('ORION_HA_AUTOMATIC_FAILOVER_ENABLED',     default=False, cast=bool)

ORION_HA_SECONDARY_COUNT = 2

ORION_HA_NODE_URLS = {
    'orion-primary':     ORION_PRIMARY_URL,
    'orion-secondary-1': ORION_SECONDARY_1_URL,
    'orion-secondary-2': ORION_SECONDARY_2_URL,
}

# ─── Mises à jour système ─────────────────────────────────────────────────────
ORION_UPDATES_ENABLED = config('ORION_UPDATES_ENABLED', default=False, cast=bool)
ORION_UPDATE_MODE     = config('ORION_UPDATE_MODE',     default='manual')

ORION_PROJECT_ROOT          = config('ORION_PROJECT_ROOT',          default='')
ORION_BACKEND_PATH          = config('ORION_BACKEND_PATH',          default='')
ORION_FRONTEND_SIECLE_PATH  = config('ORION_FRONTEND_SIECLE_PATH',  default='')
ORION_FRONTEND_LUNEA_PATH   = config('ORION_FRONTEND_LUNEA_PATH',   default='')

ORION_GIT_REMOTE = config('ORION_GIT_REMOTE', default='origin')
ORION_GIT_BRANCH = config('ORION_GIT_BRANCH', default='main')

ORION_UPDATE_REQUIRE_BACKUP       = config('ORION_UPDATE_REQUIRE_BACKUP',       default=True,  cast=bool)
ORION_UPDATE_REQUIRE_HEALTH_CHECK = config('ORION_UPDATE_REQUIRE_HEALTH_CHECK', default=True,  cast=bool)
ORION_UPDATE_ALLOW_ROLLBACK       = config('ORION_UPDATE_ALLOW_ROLLBACK',       default=True,  cast=bool)

ORION_UPDATE_BACKUP_COMMAND           = config('ORION_UPDATE_BACKUP_COMMAND',           default='')
ORION_UPDATE_RESTART_COMMAND          = config('ORION_UPDATE_RESTART_COMMAND',          default='')
ORION_UPDATE_CELERY_RESTART_COMMAND   = config('ORION_UPDATE_CELERY_RESTART_COMMAND',   default='')
ORION_UPDATE_CELERY_BEAT_RESTART_COMMAND = config('ORION_UPDATE_CELERY_BEAT_RESTART_COMMAND', default='')

ORION_UPDATE_FRONTEND_BUILD_ENABLED = config('ORION_UPDATE_FRONTEND_BUILD_ENABLED', default=True, cast=bool)
ORION_UPDATE_FRONTEND_BUILD_COMMAND = config('ORION_UPDATE_FRONTEND_BUILD_COMMAND', default='npm run build')

# ─── Celery / Redis ──────────────────────────────────────────────────────────
# REDIS_URL était déjà déclaré dans .env(.example) mais jamais lu nulle part :
# erp_btp/celery.py charge la config Celery depuis les settings Django
# (namespace CELERY_) — sans ces clés, aucun broker n'est configuré et
# `current_app.control.ping()` (apps.system_observability.services.check_queue)
# ne peut jamais aboutir.
CELERY_BROKER_URL = config('REDIS_URL', default='redis://127.0.0.1:6379/0')
CELERY_RESULT_BACKEND = config('REDIS_URL', default='redis://127.0.0.1:6379/0')
CELERY_ACCEPT_CONTENT = ['json']
CELERY_TASK_SERIALIZER = 'json'
CELERY_RESULT_SERIALIZER = 'json'
CELERY_TIMEZONE = TIME_ZONE
CELERY_BEAT_SCHEDULER = 'django_celery_beat.schedulers:DatabaseScheduler'

# ─── Fiabilite des taches ────────────────────────────────────────────────────
#
# Ces quatre cles etaient ABSENTES, et le score Celery de la page Sante les
# note : _check_celery_retry_config() dans apps/system_health/services.py
# accorde 2 + 1 + 1 + 1 points. Il en donnait donc 0 sur 5. Mais elles ne
# sont pas ajoutees pour le score -- elles repondent a un risque reel sur
# cette appliance.
#
# ACKS_LATE : l'accuse de reception part APRES l'execution, non avant. Sans
# cela, une tache perdue avec son worker est perdue pour de bon. Sur une VM
# de 8 Go qui heberge aussi MySQL, Redis et un modele de langage de 3 Go, le
# noyau tue des processus -- c'est le scenario central, pas une hypothese.
#
# REJECT_ON_WORKER_LOST : complete le precedent. La tache interrompue par la
# mort du worker retourne dans la file au lieu d'etre comptee comme echouee.
#
# Ces deux reglages rendent une tache REJOUABLE, ce qui serait dangereux
# pour une preparation de disque ou une copie de fichiers. Ce n'est pas le
# cas ici : _executer_l_operation() dans apps/system_health/tasks.py refuse
# toute operation qui n'est plus en « en_attente ». Une tache relivree apres
# la mort d'un worker trouve donc « en_cours » et s'arrete -- elle ne
# reformate pas un disque et ne recopie pas par-dessus une bascule faite.
#
# TIME_LIMIT a 24 heures, et c'est volontairement tres large. La tentation
# est de mettre une heure ; elle tuerait copier_puis_basculer() au milieu
# d'une copie de plusieurs teraoctets, c'est-a-dire exactement au moment ou
# une interruption coute le plus cher. Une limite n'est la que pour arreter
# ce qui est VRAIMENT bloque, et une tache figee depuis 24 heures l'est.
CELERY_TASK_ACKS_LATE = True
CELERY_TASK_REJECT_ON_WORKER_LOST = True
CELERY_TASK_TIME_LIMIT = 86400

# Recycle le processus enfant apres 100 taches : borne les fuites de memoire
# d'une dependance tierce. Le recyclage a lieu ENTRE deux taches, donc il
# n'interrompt jamais une copie en cours.
CELERY_WORKER_MAX_TASKS_PER_CHILD = 100

# Borner les opérations réseau vers le courtier.
#
# Ces clés protègent du cas « Redis répond à la connexion mais ne répond
# plus ensuite » : sans elles, une lecture peut attendre indéfiniment.
#
# Elles NE règlent PAS, en revanche, le cas « Redis arrêté ». Mesuré :
# avec ces trois clés en place, un `.delay()` met toujours **64 secondes**
# à rendre la main, parce que le délai ne vient pas de la connexion mais
# des RÉESSAIS d'acquisition de connexion, gouvernés par
# `broker_connection_max_retries` (défaut : 100). Et `retry=False` passé à
# `apply_async` ne gouverne pas cette étape-là.
#
# Abaisser `broker_connection_max_retries` ici réglerait le symptôme et en
# créerait un autre : le worker et beat ont BESOIN de réessayer pour
# survivre à un redémarrage de Redis. Le délai n'est donc borné que du
# côté des requêtes HTTP, appel par appel — voir `_mettre_en_file` dans
# apps/system_health/views.py.
CELERY_BROKER_CONNECTION_TIMEOUT = 3
CELERY_BROKER_TRANSPORT_OPTIONS = {
    'socket_connect_timeout': 3,
    'socket_timeout': 5,
    'retry_on_timeout': False,
}

# ─── Intégrations externes ────────────────────────────────────────────────────
# apps.domain_diagnostics.cloudflare.CloudflareClient lit déjà cette clé via
# getattr(settings, ...) mais rien ne la déclarait ici : jamais lue depuis
# .env, donc toujours vide quel que soit le contenu du fichier.
ORION_CLOUDFLARE_API_TOKEN = config('ORION_CLOUDFLARE_API_TOKEN', default='')

ORION_UPDATE_LOCK_FILE = config('ORION_UPDATE_LOCK_FILE', default='/tmp/orion_update.lock')

# ─── Chiffrement secrets boutique (Fernet) ────────────────────────────────────
ORION_SECRET_ENCRYPTION_KEY = config('ORION_SECRET_ENCRYPTION_KEY', default='')

# ─── Intelligence Artificielle Orion ─────────────────────────────────────────
ORION_AI_ENABLED                        = config('ORION_AI_ENABLED',                        default=False, cast=bool)
# Local par defaut ET par interdiction : voir OrionAISettings.local_only.
ORION_AI_LOCAL_ONLY                     = config('ORION_AI_LOCAL_ONLY',                     default=True,  cast=bool)
ORION_AI_DEFAULT_PROVIDER               = config('ORION_AI_DEFAULT_PROVIDER',               default='local')
ORION_AI_DEFAULT_MODEL                  = config('ORION_AI_DEFAULT_MODEL',                  default='qwen3.5:4b-q4_K_M')
ORION_AI_MAX_INPUT_CHARS                = config('ORION_AI_MAX_INPUT_CHARS',                default=20000, cast=int)
ORION_AI_MAX_HISTORY_MESSAGES           = config('ORION_AI_MAX_HISTORY_MESSAGES',           default=20,    cast=int)
ORION_AI_LOG_CONVERSATIONS              = config('ORION_AI_LOG_CONVERSATIONS',              default=True,  cast=bool)
ORION_AI_ALLOW_TOOLS                    = config('ORION_AI_ALLOW_TOOLS',                    default=True,  cast=bool)
ORION_AI_ALLOW_DANGEROUS_ACTIONS        = config('ORION_AI_ALLOW_DANGEROUS_ACTIONS',        default=False, cast=bool)
ORION_AI_SYSTEM_NAME                    = config('ORION_AI_SYSTEM_NAME',                    default='Orion')
ORION_AI_SUPPORT_EMAIL                  = config('ORION_AI_SUPPORT_EMAIL',                  default='')

OPENAI_API_KEY      = config('OPENAI_API_KEY',      default='')
ANTHROPIC_API_KEY   = config('ANTHROPIC_API_KEY',   default='')
LOCAL_AI_BASE_URL   = config('LOCAL_AI_BASE_URL',   default='http://localhost:11434')
