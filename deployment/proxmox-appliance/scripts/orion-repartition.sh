#!/usr/bin/env bash
#
# orion-repartition.sh — pose le bloc nginx de répartition de charge.
#
# Appelé par l'interface Orion (Haute disponibilité › Répartition de charge),
# via apps/high_availability/mesh_service.py::executer_repartition.
#
# POURQUOI UN SCRIPT, ET NON DU PYTHON.
#
# orion-backend.service tourne sous « User=orion », qui n'est pas
# administrateur : il ne peut ni écrire dans /etc/nginx ni recharger un
# service. Le script est donc le seul passage possible, et sudo n'autorise
# que lui — voir deployment/proxmox-appliance/sudoers/orion-reseau.
#
# LA CONFIGURATION ARRIVE PAR L'ENTRÉE STANDARD, jamais en argument. Un bloc
# nginx tient sur des dizaines de lignes : en argument, il apparaîtrait dans
# la table des processus (visible de tout utilisateur de la machine) et
# buterait sur la longueur maximale d'une ligne de commande.
#
# L'ORDRE DES OPÉRATIONS EST LE POINT CRITIQUE. On valide AVANT de recharger,
# et on remet l'ancien fichier si la validation échoue. Dans l'autre ordre, un
# bloc fautif coupe nginx — et avec lui la page web qui permettrait de le
# réparer. On se retrouve alors à devoir un accès shell au serveur, ce que
# toute cette fonctionnalité existe précisément pour éviter.
#
# Usage :
#   orion-repartition.sh apply   < bloc.conf    pose, valide, recharge
#   orion-repartition.sh show                    affiche le bloc en place
#   orion-repartition.sh clear                   retire le bloc et recharge

set -euo pipefail

CIBLE='/etc/nginx/conf.d/orion-repartition.conf'
SAUVEGARDE="${CIBLE}.precedent"

# conf.d est inclus par nginx.conf AU NIVEAU « http », et c'est exactement ce
# qu'il faut : une directive « upstream » n'est valide qu'à ce niveau. La
# placer dans sites-available/orion.conf, qui ouvre un bloc « server », la
# ferait refuser par nginx avec « upstream directive is not allowed here » —
# message exact, mais qui ne dit pas où la mettre.

dire()     { echo "[repartition] $*"; }
echouer()  { echo "[repartition] ERREUR : $*" >&2; exit 1; }

exige_root() {
  if [ "$(id -u)" -ne 0 ]; then
    echouer "ce script doit être lancé en root (sudo)."
  fi
}

exige_nginx() {
  command -v nginx >/dev/null 2>&1 \
    || echouer "nginx n'est pas installé sur ce serveur : rien à configurer."
}

recharger() {
  # « reload » et non « restart » : reload ne coupe aucune connexion en cours.
  # Un restart interromprait les téléversements et les requêtes longues en
  # train de s'exécuter, pour un changement qui ne le justifie pas.
  if systemctl reload nginx 2>/dev/null; then
    dire 'nginx rechargé.'
    return 0
  fi
  # Le rechargement peut échouer parce que nginx n'est pas démarré du tout.
  # Dans ce cas on le démarre, ce qui est le résultat attendu.
  if systemctl start nginx 2>/dev/null; then
    dire 'nginx démarré.'
    return 0
  fi
  echouer "nginx n'a pu être ni rechargé ni démarré. Voir « journalctl -u nginx »."
}

action="${1:-}"

case "$action" in

  apply)
    exige_root
    exige_nginx

    # Lecture AVANT toute écriture : si l'entrée standard est vide — appel
    # sans redirection, tube rompu — on s'arrête sans avoir touché au
    # fichier en place. Écraser d'abord puis découvrir l'entrée vide
    # laisserait nginx sans bloc amont, et tous les visiteurs sur une
    # impasse.
    nouveau="$(cat)"
    if [ -z "${nouveau//[[:space:]]/}" ]; then
      echouer "configuration vide reçue sur l'entrée standard : rien n'a été modifié."
    fi

    # Contrôle de forme minimal, avant même nginx : l'entrée vient de
    # l'application, mais une erreur de génération ne doit pas pouvoir
    # atteindre /etc/nginx.
    case "$nouveau" in
      *upstream*) : ;;
      *) echouer "la configuration reçue ne contient aucun bloc « upstream » : refusée." ;;
    esac

    mkdir -p "$(dirname "$CIBLE")"

    if [ -f "$CIBLE" ]; then
      cp -p "$CIBLE" "$SAUVEGARDE"
      avait_un_precedent=1
    else
      avait_un_precedent=0
    fi

    # Écriture atomique : un fichier temporaire puis un déplacement. Sans
    # cela, une coupure au milieu de l'écriture laisserait un bloc tronqué
    # que nginx refuserait au prochain rechargement — y compris un
    # rechargement déclenché par tout autre chose.
    provisoire="$(mktemp "${CIBLE}.XXXXXX")"
    printf '%s\n' "$nouveau" > "$provisoire"
    chmod 0644 "$provisoire"
    mv -f "$provisoire" "$CIBLE"

    if ! sortie_test="$(nginx -t 2>&1)"; then
      # RETOUR EN ARRIÈRE. C'est la raison d'être de la sauvegarde : sans
      # elle, un bloc refusé laisserait /etc/nginx dans un état où le
      # PROCHAIN rechargement, déclenché par n'importe quelle autre
      # opération, couperait le site.
      if [ "$avait_un_precedent" -eq 1 ]; then
        mv -f "$SAUVEGARDE" "$CIBLE"
        dire 'configuration précédente remise en place.'
      else
        rm -f "$CIBLE"
        dire 'fichier retiré : il n y en avait aucun avant.'
      fi
      echo "$sortie_test" >&2
      echouer "nginx a refusé la configuration. Rien n'a changé pour vos visiteurs."
    fi

    rm -f "$SAUVEGARDE"
    recharger
    dire "bloc de répartition posé dans $CIBLE."
    ;;

  show)
    # Pas d'exigence de root : lire le fichier n'en demande pas, et la page
    # doit pouvoir afficher l'état sans réclamer de privilège.
    if [ -f "$CIBLE" ]; then
      cat "$CIBLE"
    else
      dire "aucun bloc de répartition n'est posé sur ce serveur."
    fi
    ;;

  clear)
    exige_root
    exige_nginx
    if [ -f "$CIBLE" ]; then
      rm -f "$CIBLE"
      if ! sortie_test="$(nginx -t 2>&1)"; then
        echo "$sortie_test" >&2
        echouer "nginx refuse la configuration SANS le bloc de répartition : un autre fichier y renvoie encore. Corrigez-le avant de retirer celui-ci."
      fi
      recharger
      dire 'bloc de répartition retiré.'
    else
      dire 'aucun bloc à retirer.'
    fi
    ;;

  *)
    cat <<'AIDE'
orion-repartition.sh — bloc nginx de répartition de charge Orion.

  apply   pose la configuration lue sur l'entrée standard, la valide, recharge
  show    affiche la configuration en place
  clear   retire la configuration et recharge

La validation précède toujours le rechargement, et l'ancien fichier est remis
si elle échoue : un bloc fautif ne peut pas couper le site.
AIDE
    exit 1
    ;;
esac
