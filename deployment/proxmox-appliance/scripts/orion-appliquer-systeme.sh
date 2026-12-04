#!/usr/bin/env bash
# Orion ERP — poses systeme, COMMUNES a l'installation et a la mise a jour.
#
# POURQUOI CE SCRIPT EXISTE.
#
# Quatre choses ne vivent pas dans le code applicatif : les regles sudo, les
# unites systemd, l'assistant disque privilegie, et les cles de .env. Elles
# etaient posees DEUX FOIS, par deux textes differents -- une fois par
# provisioning/02-deploy-orion.sh (installation) et une fois par
# update_orion.sh (mise a jour) -- avec, dans chaque texte, SA PROPRE LISTE
# ecrite a la main.
#
# Deux listes jumelles finissent toujours par diverger, et ici la divergence
# est muette des deux cotes :
#
#   * un fichier sudoers ajoute a la liste de la mise a jour seulement
#     n'arrive jamais sur une machine NEUVE ;
#   * un fichier ajoute a celle de l'installation seulement n'arrive jamais
#     sur une machine DEJA EN SERVICE ;
#   * une cle de .env ajoutee a l'installation seulement manque a toutes les
#     machines plus anciennes, et son absence se manifeste des mois apres,
#     loin de sa cause.
#
# Les trois cas se sont produits. orion-mesh.sh n'a eu aucune regle sudo
# pendant toute sa mise en service : les boutons de l'ecran « Reseau prive »
# repondaient « orion is not in the sudoers file », message qui ne parle pas
# de WireGuard. ORION_NODE_ID manquait sur une appliance installee avant son
# introduction, et la protection anti-divergence de la haute disponibilite
# comparait une valeur VIDE au verrou de grappe.
#
# Il n'y a donc plus qu'un texte, et plus AUCUNE liste de fichiers sudoers :
# le dossier est parcouru. Ajouter un fichier suffit a l'installer, des deux
# cotes, sans toucher a ce script.
#
# CE SCRIPT EST REJOUABLE. Chaque pose est inconditionnelle sauf la
# completion du .env, qui n'ecrit que les cles ABSENTES -- jamais une valeur
# deja presente, que l'exploitant a pu changer volontairement.
#
# PAS DE « set -e », DELIBEREMENT. Chaque etape est verifiee et signalee
# separement. Une pose facultative en echec ne doit pas emporter les
# suivantes : c'est exactement ainsi qu'un « chown » sur un dossier absent a
# tue quatre mises a jour consecutives juste avant le redemarrage du backend.
#
# Usage : orion-appliquer-systeme.sh [chemin_du_depot] [section...]
#
#   chemin_du_depot : defaut, devine depuis l'emplacement de ce script,
#                     sinon /opt/orion/backend.
#   section         : sudo | disque | unites | env. Aucune = les quatre.
#
# Les sections existent pour UN appelant : l'etape 03 du provisioning, qui a
# besoin des unites systemd avant de demarrer les services, et de rien
# d'autre -- le reste vient d'etre pose par l'etape 02. Sans elles, 03
# garderait sa propre copie de la pose des fragments d'unite, et ce serait
# une TROISIEME copie du meme geste.

set -uo pipefail

ORION_HOME="${ORION_HOME:-/opt/orion}"

dire() { echo "  $*"; }
alerter() { echo "  ATTENTION: $*" >&2; }

# ─── Ou est le depot ─────────────────────────────────────────────────────────
#
# Ce script est appele depuis DEUX endroits, et le depot n'est pas au meme
# endroit relatif dans les deux cas :
#
#   * a l'installation, il est lance depuis le clone lui-meme
#     (<depot>/deployment/proxmox-appliance/scripts/) ;
#   * a la mise a jour, il est lance depuis /opt/orion/scripts/, ou il a ete
#     recopie a plat -- et son emplacement ne dit alors rien du depot.
#
# D'ou l'ordre : argument explicite, puis deduction depuis l'emplacement,
# puis le chemin d'installation standard.
trouver_le_depot() {
  if [ "$#" -ge 1 ] && [ -n "${1:-}" ] && [ -d "${1:-}" ]; then
    echo "$1"
    return 0
  fi
  local ici
  ici="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
  local candidat="$ici/../../.."
  if [ -d "$candidat/deployment/proxmox-appliance/sudoers" ]; then
    (cd "$candidat" && pwd)
    return 0
  fi
  echo "$ORION_HOME/backend"
}

DEPOT="$(trouver_le_depot "$@")"
APPLIANCE="$DEPOT/deployment/proxmox-appliance"
ENV_FILE="${ENV_FILE:-$DEPOT/.env}"

# Les sections demandees : tout ce qui n'est pas un dossier existant est un
# nom de section. Le premier argument est donc lu comme un depot s'il en est
# un, et comme une section sinon -- « orion-appliquer-systeme.sh unites »
# fonctionne sans avoir a nommer le depot.
SECTIONS=()
for argument in "$@"; do
  [ -d "$argument" ] && continue
  SECTIONS+=("$argument")
done
[ "${#SECTIONS[@]}" -eq 0 ] && SECTIONS=(sudo disque unites env)

demandee() {
  local cherchee="$1" presente
  for presente in "${SECTIONS[@]}"; do
    [ "$presente" = "$cherchee" ] && return 0
  done
  return 1
}

echo "[systeme] Poses communes a l'installation et a la mise a jour."
dire "depot : $DEPOT"
dire "sections : ${SECTIONS[*]}"

if [ ! -d "$APPLIANCE" ]; then
  alerter "$APPLIANCE introuvable : aucune pose systeme effectuee."
  exit 1
fi

# ─── 1. Les regles sudo ──────────────────────────────────────────────────────
#
# AUCUNE LISTE : le dossier est parcouru. C'est le coeur de la correction --
# une liste ecrite a la main dans deux fichiers est precisement ce qui a
# laisse orion-mesh.sh sans droits.
#
# visudo -c AVANT mise en place, et c'est imperatif : un fichier malforme
# dans /etc/sudoers.d/ casse sudo pour TOUT LE MONDE, y compris pour le
# reparer. On ecrit donc dans un fichier temporaire, on le fait verifier, et
# on ne le met en place qu'ensuite.
installer_les_regles_sudo() {
  local dossier="$APPLIANCE/sudoers"
  if [ ! -d "$dossier" ]; then
    dire "regles sudo : dossier absent, ignore."
    return 0
  fi

  local poses=0 refuses=0 src nom tmp
  for src in "$dossier"/*; do
    [ -f "$src" ] || continue
    nom="$(basename "$src")"

    tmp="$(mktemp)"
    if ! install -m 0440 -o root -g root "$src" "$tmp"; then
      alerter "$nom non prepare, conserve en l'etat."
      rm -f "$tmp" || true
      refuses=$((refuses + 1))
      continue
    fi
    if ! visudo -c -f "$tmp" >/dev/null 2>&1; then
      alerter "$nom refuse par visudo -c, conserve en l'etat."
      rm -f "$tmp" || true
      refuses=$((refuses + 1))
      continue
    fi
    if install -m 0440 -o root -g root "$tmp" "/etc/sudoers.d/$nom"; then
      poses=$((poses + 1))
    else
      alerter "$nom non installe dans /etc/sudoers.d/."
      refuses=$((refuses + 1))
    fi
    rm -f "$tmp" || true
  done

  dire "regles sudo : $poses installee(s), $refuses en echec."
  if [ "$poses" -eq 0 ]; then
    alerter "aucune regle sudo posee : les boutons de l'ERP qui touchent au"
    alerter "systeme repondront « orion is not in the sudoers file »."
  fi
}

# ─── 2. L'assistant disque privilegie ────────────────────────────────────────
#
# Mode 0750, groupe orion : executable par le compte de service, jamais
# inscriptible par lui. S'il pouvait reecrire ce fichier, la regle sudo qui
# l'autorise equivaudrait a un acces root complet, puisqu'il suffirait de le
# reecrire avant de l'appeler.
installer_l_assistant_disque() {
  local src="$APPLIANCE/scripts/orion-stockage"
  if [ ! -f "$src" ]; then
    dire "assistant disque : source absente, ignore."
    return 0
  fi
  if install -o root -g orion -m 0750 "$src" /usr/local/sbin/orion-stockage; then
    dire "assistant disque : /usr/local/sbin/orion-stockage installe."
  else
    alerter "assistant disque non installe ; la preparation d'un disque"
    alerter "restera indisponible dans l'ERP."
  fi
  # sgdisk vient de gdisk, partprobe de parted : sans eux, la preparation
  # d'un disque echoue au MILIEU plutot qu'au depart.
  if ! command -v sgdisk >/dev/null 2>&1 || ! command -v partprobe >/dev/null 2>&1; then
    DEBIAN_FRONTEND=noninteractive apt-get install -y -qq gdisk parted >/dev/null 2>&1 \
      || alerter "gdisk/parted non installes, preparation de disque indisponible."
  fi
}

# ─── 3. Les unites systemd et leurs fragments ────────────────────────────────
#
# Un cp suffit, contrairement aux scripts : systemd relit les unites au
# daemon-reload et ne tient pas de descripteur ouvert sur le fichier.
#
# Les FRAGMENTS (« drop-ins ») completent des unites que ce depot ne possede
# pas. cloudflared.service est installe par cloudflared lui-meme : le
# remplacer serait ecrase a sa prochaine mise a jour. Systemd lit
# /etc/systemd/system/<unite>.d/*.conf PAR-DESSUS l'unite d'origine, ce qui
# permet d'ajouter « Restart=always » a une unite dont on n'est pas
# proprietaire. C'est ainsi que le tunnel se releve seul : le 09/11/2026,
# l'acces a l'ERP a ete perdu parce que cloudflared etait tombe et que rien
# ne le relevait.
rafraichir_les_unites_systemd() {
  local source_unites="$APPLIANCE/systemd"
  if [ ! -d "$source_unites" ]; then
    dire "unites systemd : absentes du depot, ignorees."
    return 0
  fi
  cp "$source_unites"/*.service /etc/systemd/system/ 2>/dev/null || true
  cp "$source_unites"/*.timer   /etc/systemd/system/ 2>/dev/null || true

  if [ -d "$source_unites/dropins" ]; then
    local poses=0 dossier cible
    for dossier in "$source_unites"/dropins/*/; do
      [ -d "$dossier" ] || continue
      cible="/etc/systemd/system/$(basename "$dossier")"
      if ! mkdir -p "$cible" 2>/dev/null; then
        alerter "$cible non cree, fragment ignore."
        continue
      fi
      if cp "$dossier"*.conf "$cible"/ 2>/dev/null; then
        poses=$((poses + 1))
      else
        alerter "fragments de $(basename "$dossier") non poses."
      fi
    done
    dire "unites systemd : $poses fragment(s) pose(s)."
  fi

  systemctl daemon-reload || alerter "daemon-reload a echoue."
  dire "unites systemd rafraichies depuis le depot."
}

# ─── 4. Les cles de .env ─────────────────────────────────────────────────────
#
# LA TABLE CI-DESSOUS EST LA SEULE LISTE DE REFERENCE, et un test du depot
# la compare a ce que 02-deploy-orion.sh ecrit : une cle ajoutee a
# l'installation sans valeur de rattrapage ici fait echouer la suite.
#
# UN RATTRAPAGE N'EST PAS UNE RECONFIGURATION, et la regle de tri est la :
# une cle n'entre ici QUE si l'ecrire alors qu'elle est absente ne change
# rien d'autre que de rendre une fonctionnalite disponible. Autrement dit,
# sa valeur doit etre celle que les settings prennent DEJA par defaut --
# sauf quand le defaut prive la machine d'un geste qu'une installation neuve
# sait faire, comme le redemarrage de Celery.
#
# TROIS FAMILLES SONT EXCLUES, et chacune l'est pour une raison mesuree dans
# erp_btp/settings/ -- pas par precaution de principe :
#
#   * LES SECRETS ET LES VALEURS PROPRES AU DEPLOIEMENT. SECRET_KEY, les mots
#     de passe, la cle Fernet, la cle de grappe, ALLOWED_HOSTS, les cinq
#     domaines. Les inventer apres coup couperait la machine de ses propres
#     donnees : une cle Fernet neuve rend illisible tout ce qu'elle a
#     chiffre. Le verificateur de l'appliance les signale a part.
#
#   * LA BASE ET LES FILES. « DB_USER » vaut « orion » a l'installation,
#     mais « root » par defaut dans base.py. Sur une machine dont le .env
#     n'a pas cette cle, l'ERP se connecte donc aujourd'hui en root et
#     fonctionne ; ecrire « orion » changerait de compte sans changer le mot
#     de passe, et couperait la base. Pareil pour DB_NAME, DB_HOST, DB_PORT,
#     REDIS_URL et CACHE_URL : une machine qui tourne a deja une
#     configuration valide, et la « completer » serait la reconfigurer.
#
#   * LES TROIS DRAPEAUX DE SECURITE. SECURE_SSL_REDIRECT,
#     SESSION_COOKIE_SECURE et CSRF_COOKIE_SECURE valent False a
#     l'installation -- cloudflared termine TLS et parle en clair a
#     gunicorn -- mais True par defaut dans production.py. Les ecrire
#     DESACTIVERAIT la redirection HTTPS et l'attribut Secure des cookies
#     sur une machine qui les applique aujourd'hui. Un rattrapage ne baisse
#     pas une protection dans le dos de l'exploitant.
#
#   * BACKUP_DIR. L'installation ecrit « /opt/orion/backups/ », le defaut
#     rend « <depot>/backups ». Ce ne sont pas les memes dossiers, et
#     l'ecrire DEPLACERAIT les sauvegardes : les anciennes deviendraient
#     invisibles a l'ecran Sauvegardes. LOG_DIR pointe lui au meme endroit
#     par le lien symbolique que l'etape 02 pose, mais on ne s'appuie pas
#     sur un lien pour decider.
CLES_DE_RATTRAPAGE=(
  # Identite du noeud. « orion-primary » et rang 1 sont a la fois ce qu'une
  # installation sans --node-domain ecrit ET le defaut des settings : aucune
  # machine ne change de comportement. Elles restent rattrapees parce que le
  # verificateur de l'appliance les exige, et parce que leur absence faisait
  # comparer une valeur VIDE au verrou de grappe.
  'ORION_NODE_ID=orion-primary'
  'ORION_NODE_ROLE=primary'
  'ORION_NODE_PRIORITY=1'
  # Depot suivi : identiques aux defauts de base.py.
  'ORION_GIT_REMOTE=origin'
  'ORION_GIT_BRANCH=main'
  # LA SEULE EXCEPTION ASSUMEE A LA REGLE. Le defaut de ces deux cles est la
  # chaine VIDE, c'est-a-dire « ne redemarre pas Celery » : apres une mise a
  # jour lancee depuis l'interface, les taches de fond continuaient de
  # tourner sur l'ancien code. Une installation neuve, elle, sait le faire.
  # La commande exige la regle sudo orion-maj, que ce meme script pose juste
  # au-dessus -- les deux arrivent donc ensemble ou pas du tout.
  'ORION_UPDATE_CELERY_RESTART_COMMAND=sudo -n systemctl restart orion-celery'
  'ORION_UPDATE_CELERY_BEAT_RESTART_COMMAND=sudo -n systemctl restart orion-celery-beat'
  # Emplacements de stockage : valeurs identiques aux defauts, ecrites pour
  # que le .env dise ou vont les fichiers au lieu de le laisser deviner.
  'MEDIA_ROOT=media/'
  'STATIC_ROOT=staticfiles/'
  # Lu par aucun code Python : pure indication d'environnement.
  'ORION_ENV=production'
)

completer_le_env() {
  if [ ! -f "$ENV_FILE" ]; then
    dire ".env : $ENV_FILE absent, rien a completer."
    return 0
  fi
  if [ ! -w "$ENV_FILE" ]; then
    alerter "$ENV_FILE non inscriptible, aucune cle rattrapee."
    return 0
  fi

  local ajoutees=0 paire cle valeur
  for paire in "${CLES_DE_RATTRAPAGE[@]}"; do
    cle="${paire%%=*}"
    valeur="${paire#*=}"
    if grep -qE "^[[:space:]]*${cle}=" "$ENV_FILE" 2>/dev/null; then
      continue
    fi
    if printf '%s="%s"\n' "$cle" "$valeur" >> "$ENV_FILE"; then
      dire ".env complete : $cle (absente depuis l'installation)"
      ajoutees=$((ajoutees + 1))
    else
      alerter "$cle n'a pas pu etre ajoutee a $ENV_FILE."
    fi
  done

  if [ "$ajoutees" -eq 0 ]; then
    dire ".env : aucune cle manquante."
  fi
}

demandee sudo   && installer_les_regles_sudo
demandee disque && installer_l_assistant_disque
demandee unites && rafraichir_les_unites_systemd
demandee env    && completer_le_env

echo "[systeme] Termine."
exit 0
