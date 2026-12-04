"""Identité de CE serveur : un fichier local, jamais la base de données.

POURQUOI UN FICHIER, ET NON UNE TABLE.

L'identifiant d'un serveur doit être différent sur chaque machine — c'est
exactement ce qui permet à `HAActiveNodeWriteProtectionMiddleware` de savoir
laquelle a la main. Or les serveurs d'une grappe Orion partagent une base
RÉPLIQUÉE : une colonne y contiendrait la même valeur partout, les deux
serveurs se croiraient simultanément actifs ou simultanément passifs, et la
protection en écriture s'effondrerait sans rien signaler.

L'identité vit donc dans un fichier local, hors de la base et hors de
`media/` (que la synchronisation recopie d'un serveur à l'autre). Le fichier
est créé tout seul au premier accès : rien à saisir, rien à poser à la main.

CE QUI A CHANGÉ, ET POURQUOI.

L'identité venait de `ORION_NODE_ID` dans le `.env` de chaque machine. Trois
conséquences, toutes payées :

1. Aucune des pages d'administration ne pouvait la lire ni la changer — il
   fallait un terminal sur le serveur, puis un redémarrage de `orion-backend`.
2. Un `.env` recopié d'un serveur à l'autre — le réflexe naturel quand on
   installe le second — donnait deux serveurs portant le même identifiant.
   Symptôme : l'un des deux refuse toutes les écritures, et rien ne dit
   pourquoi.
3. La valeur par défaut, `orion-primary`, était la même sur toutes les
   installations neuves.

La reprise de l'existant est volontairement conservatrice : si
`ORION_NODE_ID` est posé dans l'environnement — MÊME à sa valeur par défaut —
il est adopté tel quel dans le fichier au premier accès. Un serveur en
production garde donc l'identifiant que le verrou de grappe connaît déjà, et
la protection en écriture ne bronche pas. Ce n'est qu'une installation neuve,
sans `.env`, qui reçoit un identifiant tiré au sort.
"""

import json
import os
import secrets
from datetime import datetime, timezone as tz

from django.conf import settings

# Taille de la part aléatoire d'un identifiant engendré. Huit octets donnent
# seize caractères hexadécimaux : assez pour qu'une collision entre deux
# installations soit hors de portée, assez court pour être lu au téléphone.
OCTETS_IDENTIFIANT = 8


def chemin_du_fichier():
    """Emplacement du fichier d'identité.

    Réglable par `ORION_HA_IDENTITE_FICHIER`, pour les tests et pour les
    installations qui préfèrent `/etc/orion/`. Le défaut est `var/` à la
    racine du projet : hors du dépôt (ignoré par git) et hors de `media/`,
    donc jamais recopié vers un autre serveur par la synchronisation.
    """
    defaut = os.path.join(str(settings.BASE_DIR), 'var', 'orion-node.json')
    return str(getattr(settings, 'ORION_HA_IDENTITE_FICHIER', '') or defaut)


def _lire():
    """Contenu du fichier, ou None s'il est absent ou illisible.

    Un fichier tronqué ou corrompu est traité comme absent plutôt que de
    faire remonter une exception : l'identité est consultée par le middleware
    sur CHAQUE écriture, et une erreur de lecture y arrêterait tout l'ERP.
    Un fichier illisible est donc remplacé, et l'identifiant change — ce qui
    se voit et se corrige, là où une pile d'appels sur la page d'accueil ne
    se corrige pas.
    """
    try:
        with open(chemin_du_fichier(), 'r', encoding='utf-8') as fichier:
            donnees = json.load(fichier)
    except (OSError, ValueError):
        return None
    if not isinstance(donnees, dict) or not donnees.get('node_id'):
        return None
    return donnees


def _ecrire(donnees):
    chemin = chemin_du_fichier()
    dossier = os.path.dirname(chemin)
    if dossier:
        os.makedirs(dossier, exist_ok=True)
    # Écriture en deux temps : un fichier temporaire puis un remplacement
    # atomique. Sans cela, une coupure au milieu de l'écriture laisserait un
    # fichier tronqué — et donc, d'après `_lire`, un serveur qui change
    # d'identifiant au redémarrage.
    provisoire = f'{chemin}.part'
    with open(provisoire, 'w', encoding='utf-8') as fichier:
        json.dump(donnees, fichier, ensure_ascii=False, indent=2)
    os.replace(provisoire, chemin)
    return donnees


def engendrer_identifiant():
    """Identifiant unique pour une installation neuve."""
    return f'orion-{secrets.token_hex(OCTETS_IDENTIFIANT)}'


def identite_locale():
    """Identité de ce serveur, créée au premier appel.

    Retourne un dictionnaire : `node_id`, `rang`, `cree_le`, et `origine`
    (« environnement » si reprise du `.env`, « engendree » sinon). `origine`
    est affichée dans l'interface : elle dit à l'exploitant si son
    identifiant vient encore d'un fichier qu'il devra entretenir à la main.
    """
    donnees = _lire()
    if donnees is not None:
        return donnees

    # Reprise de l'existant : le `.env` a la priorité sur un tirage au sort,
    # sans quoi un serveur en production changerait d'identifiant au premier
    # déploiement de cette version et se verrait refuser toutes ses écritures.
    depuis_env = (getattr(settings, 'ORION_NODE_ID', '') or '').strip()

    return _ecrire({
        'node_id': depuis_env or engendrer_identifiant(),
        'rang': int(getattr(settings, 'ORION_NODE_PRIORITY', 1) or 1),
        'cree_le': datetime.now(tz.utc).isoformat(),
        'origine': 'environnement' if depuis_env else 'engendree',
    })


def identifiant_local():
    """Raccourci : l'identifiant seul."""
    return identite_locale()['node_id']


def rang_local():
    """Rang de préséance de ce serveur, tel que le fichier le porte."""
    return int(identite_locale().get('rang') or 1)


def poser_rang(rang):
    """Change le rang de préséance de ce serveur."""
    rang = int(rang)
    if rang < 1:
        raise ValueError('Un rang de préséance commence à 1.')
    donnees = dict(identite_locale())
    donnees['rang'] = rang
    return _ecrire(donnees)


def renommer(node_id):
    """Impose un identifiant à ce serveur.

    Sert à réparer la situation que l'ancien système rendait facile : deux
    serveurs portant le même identifiant, parce qu'on a recopié un `.env`.
    """
    node_id = (node_id or '').strip()
    if not node_id:
        raise ValueError("Un identifiant de serveur ne peut pas être vide.")
    donnees = dict(identite_locale())
    donnees['node_id'] = node_id
    donnees['origine'] = 'saisie'
    return _ecrire(donnees)
