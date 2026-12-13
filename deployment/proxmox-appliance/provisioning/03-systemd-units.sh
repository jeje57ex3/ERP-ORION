#!/usr/bin/env bash
# Orion ERP Appliance — Stage A / 03
# Installe les unités systemd, démarre l'infrastructure (MySQL/Redis) et le
# backend Django (migrations + collectstatic déjà faisables ici, backend.env
# généré par 02-deploy-orion.sh) puis build+démarre les frontends SIÈCLE/LUNEA
# si un domaine Login a été fourni au déploiement (deploy-info.env).
# Aucune étape interactive : le compte administrateur se crée ensuite via le
# navigateur (/setup/).

set -euo pipefail

# shellcheck source=lib/commun.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib/commun.sh"
ORION_ETAPE='03'
journaliser_vers_fichier_et_console

echo "=== [03] Unités systemd + démarrage des services — $(date -u +%FT%TZ) ==="

PAYLOAD_DIR="/opt/orion-appliance"
ORION_HOME="/opt/orion"
ENV_FILE="$ORION_HOME/backend/.env"
VENV_PY="$ORION_HOME/backend/.venv/bin/python"
MANAGE="$ORION_HOME/backend/manage.py"

# Les unites systemd et leurs fragments : POSEES PAR LE SCRIPT COMMUN.
#
# Cette etape en portait sa propre copie, et update_orion.sh la sienne. Un
# commentaire disait « meme traitement que dans update_orion.sh, pour qu'une
# machine neuve et une machine mise a jour soient dans le meme etat » : c'est
# exactement l'aveu d'une copie a maintenir a la main. Le texte unique vit
# dans scripts/orion-appliquer-systeme.sh.
#
# Seule la section « unites » est demandee : les regles sudo, l'assistant
# disque et les cles de .env viennent d'etre poses par l'etape 02.
#
# Depuis le CLONE et non le payload, comme la mise a jour : une seule source
# pour les deux chemins. Le clone existe, l'etape 02 l'a fait.
POSES_SYSTEME="$ORION_HOME/backend/deployment/proxmox-appliance/scripts/orion-appliquer-systeme.sh"
if [ -f "$POSES_SYSTEME" ]; then
  bash "$POSES_SYSTEME" "$ORION_HOME/backend" unites     || echo "[03] ATTENTION : unites systemd non rafraichies." >&2
else
  echo "[03] ERREUR : $POSES_SYSTEME introuvable ; repli sur le payload." >&2
  cp "$PAYLOAD_DIR"/systemd/*.service "$PAYLOAD_DIR"/systemd/*.timer /etc/systemd/system/
  systemctl daemon-reload
fi

# ─── Lecture du .env, sans l'exécuter ─────────────────────────────────────────
# L'étape sourçait ce fichier (« set -a; . .env »), c'est-à-dire qu'elle en
# EXÉCUTAIT le contenu. Une seule valeur à espaces non citée
# (ORION_UPDATE_CELERY_RESTART_COMMAND=sudo -n ...) a donc tué le
# provisioning d'une VM neuve en exit 127, sur un « -n: command not found »
# qui ne nommait ni la clé ni le fichier, et dont le symptôme final — toutes
# les pages en 500 — n'avait aucun rapport apparent.
#
# normaliser_env (lib/commun.sh) répare les installations déjà en place ;
# charger_env rend l'accident structurellement impossible pour les suivantes.
normaliser_env "$ENV_FILE"
charger_env "$ENV_FILE"

# ─── Infrastructure MySQL / Redis ──────────────────────────────────────────────
echo "[03] Démarrage MySQL / Redis..."
systemctl enable --now orion-db-stack.service
"$PAYLOAD_DIR/scripts/wait_for_port.sh" 127.0.0.1 6379 60

# L'image MySQL officielle démarre un serveur TEMPORAIRE pour le bootstrap
# (création base/utilisateur) qui n'écoute QUE sur le socket Unix local, pas
# sur le port 3306 (confirmé dans les logs du conteneur : "port: 0"). Le
# healthcheck docker-compose.yml utilise `-h localhost`, donc mysqladmin s'y
# connecte via CE socket et peut répondre "healthy" alors que le port 3306
# (celui que Django utilise réellement, DB_HOST=127.0.0.1) ne sera prêt que
# quelques secondes plus tard, une fois le VRAI serveur démarré. On teste
# donc ici exactement le même chemin que Django : une vraie connexion TCP.
echo "[03] Attente de MySQL sur le port TCP 3306 (pas juste le socket local)..."
DB_READY=0
for i in $(seq 1 100); do
  if docker exec orion-db mysqladmin ping -h 127.0.0.1 -P 3306 \
      -u"${DB_USER:-orion}" -p"${DB_PASSWORD:-}" --silent >/dev/null 2>&1; then
    DB_READY=1
    break
  fi
  sleep 3
done
if [ "$DB_READY" -ne 1 ]; then
  echo "ATTENTION: MySQL ne répond pas sur le port 3306 après ~300s — on continue quand même." >&2
fi

# ─── Migrations + fichiers statiques ───────────────────────────────────────────
echo "[03] Migrations Django..."

# Filet de sécurité supplémentaire : même le test TCP ci-dessus pourrait dans
# de rares cas taper une micro-coupure ("Lost connection to MySQL server
# during query"). On réessaie plutôt que d'essayer d'affiner encore le
# timing.
MIGRATE_OK=0
for attempt in 1 2 3 4 5 6 7 8; do
  if sudo -u orion -E "$VENV_PY" "$MANAGE" migrate --noinput; then
    MIGRATE_OK=1
    break
  fi
  echo "[03] migrate a échoué (tentative $attempt/8) — nouvelle tentative dans 15s..." >&2
  sleep 15
done
# L’echec de migrate n’interrompt PLUS l’etape. collectstatic ne depend
# d’aucune base, et son absence a une consequence disproportionnee : le
# stockage a manifeste (CompressedManifestStaticFilesStorage) fait lever une
# erreur a chaque {% static %} sans entree, donc TOUTE page renvoie 500 et
# les statiques 404. Le symptome visible se retrouve a trois etapes en aval
# de la panne reelle, et ne la designe pas du tout -- diagnostic egare
# constate en production sur une VM de test.
#
# Mieux vaut un ERP qui demarre et journalise clairement
# « Table orion_core.core_company doesn’t exist » qu’une appliance muette
# dont chaque page echoue pour une raison sans rapport apparent.
if [ "$MIGRATE_OK" -ne 1 ]; then
  echo "[03] ERREUR: migrate a échoué après 8 tentatives — schéma absent." >&2
  echo "[03] L’étape continue : les travaux indépendants de la base sont" >&2
  echo "[03] effectués, et l’échec est signalé à la fin." >&2
fi

echo "[03] Collecte des fichiers statiques..."
sudo -u orion -E "$VENV_PY" "$MANAGE" collectstatic --noinput \
  || retenir_defaut "collectstatic a échoué."

# Vérifié et non supposé : le stockage à manifeste
# (CompressedManifestStaticFilesStorage) lève une erreur à chaque {% static %}
# sans entrée dans staticfiles.json. Ce fichier manquant, TOUTE page de l'ERP
# renvoie 500 et les statiques 404 -- c'est exactement la panne constatée, et
# son symptôme ne désignait rien de ce qui l'avait causée : trois étapes
# séparaient la cause de l'effet.
MANIFESTE="$ORION_HOME/backend/staticfiles/staticfiles.json"
if [ -s "$MANIFESTE" ]; then
  dire "statiques collectés : $(find "$ORION_HOME/backend/staticfiles" -type f | wc -l) fichiers, manifeste présent."
else
  retenir_defaut "staticfiles.json absent -- toutes les pages renverraient 500. Rejouez : sudo -u orion -E $VENV_PY $MANAGE collectstatic --noinput"
fi

if [ "$MIGRATE_OK" -eq 1 ]; then
  echo "[03] Peuplement du catalogue de widgets dashboard..."
  sudo -u orion -E "$VENV_PY" "$MANAGE" seed_dashboard_widgets
else
  echo "[03] Peuplement des widgets ignoré : schéma absent." >&2
fi

# Les .po sont versionnes, les .mo non : ce sont des binaires generes, qui
# se desynchroniseraient silencieusement de leurs sources. Sans cette
# compilation, le selecteur de langue enregistre bien la preference mais
# aucune chaine n'est traduite, et rien dans l'interface ne le signale.
echo "[03] Compilation des catalogues de traduction..."
sudo -u orion -E "$VENV_PY" "$MANAGE" compilemessages \
  || echo "[03] ATTENTION: compilemessages a echoue (gettext absent ?)." >&2

if [ "$MIGRATE_OK" -eq 1 ]; then
  echo "[03] Peuplement des langues (sélecteur de langue ERP)..."
  sudo -u orion -E "$VENV_PY" "$MANAGE" seed_languages

  echo "[03] Paramètres mises à jour (+ jeton GitHub si dépôt privé)..."
  sudo -u orion -E "$VENV_PY" "$MANAGE" seed_system_updates
else
  echo "[03] Peuplements langues/mises à jour ignorés : schéma absent." >&2
fi

# ─── Backend Django ─────────────────────────────────────────────────────────────
echo "[03] Démarrage orion-backend..."
systemctl enable --now orion-backend.service
systemctl enable --now orion-frontend.service

# Celery : indispensable aux traitements planifiés (sauvegardes programmées,
# capteurs de santé, checks d'observabilité, alertes). Son absence se voyait
# dans la page Observabilité, « Aucun worker Celery ne répond », et aucune
# tâche planifiée ne s'exécutait.
echo "[03] Démarrage Celery (worker + beat)..."
systemctl enable --now orion-celery.service
systemctl enable --now orion-celery-beat.service

# ─── Frontends SIÈCLE / LUNEA (nécessitent un domaine Login connu) ─────────────
if [ -n "${LOGIN_DOMAIN:-}" ]; then
  echo "[03] Build des frontends SIÈCLE / LUNEA (API: https://$LOGIN_DOMAIN/api/v1)..."
  mkdir -p "$ORION_HOME/siecle" "$ORION_HOME/lunea"

  if [ -d "$ORION_HOME/backend/frontend/siecle-store" ]; then
    (cd "$ORION_HOME/backend/frontend/siecle-store" && \
      VITE_API_BASE_URL="https://$LOGIN_DOMAIN/api/v1" npm run build) \
      && rm -rf "$ORION_HOME/siecle"/* \
      && cp -r "$ORION_HOME/backend/frontend/siecle-store/dist/." "$ORION_HOME/siecle/" \
      && { chown -R orion:orion "$ORION_HOME/siecle"; systemctl enable --now siecle-frontend.service; } \
      || echo "ATTENTION: build SIÈCLE échoué — service non démarré."
  fi

  if [ -d "$ORION_HOME/backend/frontend/lunea-store" ]; then
    (cd "$ORION_HOME/backend/frontend/lunea-store" && \
      VITE_API_BASE_URL="https://$LOGIN_DOMAIN/api/v1" npm run build) \
      && rm -rf "$ORION_HOME/lunea"/* \
      && cp -r "$ORION_HOME/backend/frontend/lunea-store/dist/." "$ORION_HOME/lunea/" \
      && { chown -R orion:orion "$ORION_HOME/lunea"; systemctl enable --now lunea-frontend.service; } \
      || echo "ATTENTION: build LUNEA échoué — service non démarré."
  fi
else
  echo "[03] Aucun domaine Login fourni au déploiement — frontends SIÈCLE/LUNEA non construits."
  echo "     (les construire plus tard une fois un domaine configuré, voir PROXMOX.md)"
fi

# ─── Site NÉOSTRUCTURA (SPA statique servie par Nginx) ─────────────────────────
# Volontairement NON conditionné à LOGIN_DOMAIN, contrairement aux boutiques :
# son client API utilise des chemins relatifs (src/api/configurator.js), il n'y
# a donc aucune URL d'API à injecter au moment du build. Le site se construit
# et se déploie même sans aucun domaine fourni, et reste joignable par l'IP.
NS_SRC="$ORION_HOME/backend/frontend/neostructura-site"
if [ -d "$NS_SRC" ]; then
  echo "[03] Build du site NÉOSTRUCTURA..."
  mkdir -p "$ORION_HOME/neostructura"
  if (cd "$NS_SRC" && npm run build); then
    rm -rf "$ORION_HOME/neostructura"/*
    cp -r "$NS_SRC/dist/." "$ORION_HOME/neostructura/"
    chown -R orion:orion "$ORION_HOME/neostructura"
    # Nginx (www-data) lit ces fichiers directement, sans passer par un
    # service applicatif : ils doivent être lisibles par tous.
    chmod -R a+rX "$ORION_HOME/neostructura"
    echo "[03] NÉOSTRUCTURA déployé dans $ORION_HOME/neostructura."
  else
    echo "ATTENTION: build NÉOSTRUCTURA échoué — son domaine renverra 404." >&2
  fi
else
  echo "[03] ATTENTION : $NS_SRC introuvable — site NÉOSTRUCTURA ignoré."
fi

systemctl enable --now orion-health.timer

if [ "$MIGRATE_OK" -ne 1 ]; then
  retenir_defaut "schéma de base absent : migrate a échoué 8 fois."
  echo "[03] ÉCHEC : le schéma de base n’a pas été créé. Les services sont" >&2
  echo "[03] démarrés mais l’ERP est inutilisable. Rejouez :" >&2
  echo "[03]   sudo -u orion -E $VENV_PY $MANAGE migrate --noinput" >&2
  echo "[03] puis relancez cette étape pour les peuplements." >&2
  exit 1
fi

# Un récapitulatif groupé : chaque anomalie tolérée plus haut est répétée ici,
# au lieu d'être noyée au milieu de centaines de lignes de journal.
verdict_etape
