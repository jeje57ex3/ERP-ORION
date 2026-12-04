"""Jeton de liaison : adresse, identifiant et clé en une seule chaîne.

POURQUOI UN JETON PLUTÔT QUE TROIS CHAMPS.

Relier deux serveurs demande de transporter trois choses de l'un vers
l'autre : où le joindre, sous quel identifiant, et avec quelle clé. Trois
champs à recopier, c'est trois occasions de se tromper — et deux d'entre
elles produisent le même message d'erreur (« refusé »), sans dire laquelle.

Un jeton unique supprime la question. On copie une chaîne, on la colle, et
l'ERP en tire les trois valeurs. Les trois champs restent acceptés en saisie
séparée, pour qui préfère, ou pour réparer un jeton perdu.

CE N'EST PAS DU CHIFFREMENT.

Le jeton est encodé en base64url, pas chiffré : n'importe qui sachant le lire
en tire la clé de la grappe. C'est voulu, et c'est sans conséquence — un
jeton se transmet comme un mot de passe, et le chiffrer demanderait une
seconde clé à transporter, ce qui ne déplace le problème que d'un cran.

L'encodage sert à deux choses, et seulement à celles-là :

1. Faire tenir trois valeurs dans une chaîne qu'on peut coller d'un bloc,
   sans qu'un espace ou un retour à la ligne la coupe en deux.
2. Rendre une troncature DÉTECTABLE. C'est le vrai motif de l'empreinte
   ci-dessous : un jeton coupé au copier-coller — le cas le plus fréquent,
   parce que les terminaux replient les longues lignes — donnait sinon une
   clé qui ressemblait à une clé, acceptée par le formulaire, refusée par le
   serveur distant, et le message accusait alors la machine d'en face.
"""

import base64
import hashlib
import json

PREFIXE = 'ORION1.'

# Longueur de l'empreinte conservée dans le jeton. Elle ne protège de rien —
# qui fabrique un faux jeton recalcule l'empreinte — elle n'atteste que de
# l'intégrité du transport.
TAILLE_EMPREINTE = 8


class JetonInvalide(ValueError):
    """Jeton illisible, tronqué, ou d'un autre format."""


def _empreinte(charge_utile):
    return hashlib.sha256(charge_utile).hexdigest()[:TAILLE_EMPREINTE]


def fabriquer_jeton(adresse, node_id, cle):
    """Assemble le jeton à copier depuis le serveur déjà en place."""
    adresse = (adresse or '').strip()
    node_id = (node_id or '').strip()
    cle = (cle or '').strip()
    if not adresse or not node_id or not cle:
        raise JetonInvalide(
            "Un jeton de liaison exige les trois valeurs : adresse, "
            'identifiant et clé.'
        )

    charge_utile = json.dumps(
        {'a': adresse, 'i': node_id, 'c': cle},
        separators=(',', ':'), ensure_ascii=False,
    ).encode('utf-8')

    corps = base64.urlsafe_b64encode(charge_utile).decode('ascii').rstrip('=')
    return f'{PREFIXE}{corps}.{_empreinte(charge_utile)}'


def lire_jeton(texte):
    """Décompose un jeton. Lève JetonInvalide, et le dit en français.

    Chaque refus nomme SA cause. Un seul message pour toutes les formes
    d'échec renverrait l'exploitant à son presse-papiers sans rien lui
    apprendre, et c'est précisément le moment où il a besoin de savoir si le
    jeton est tronqué ou s'il a collé autre chose.
    """
    brut = (texte or '').strip()
    # Les espaces et retours à la ligne sont retirés : un jeton collé depuis
    # un courriel ou un terminal arrive replié, et refuser cela pour un motif
    # de mise en forme serait gratuit.
    brut = ''.join(brut.split())

    if not brut:
        raise JetonInvalide('Aucun jeton fourni.')

    if not brut.startswith(PREFIXE):
        raise JetonInvalide(
            f'Ce n\'est pas un jeton de liaison Orion : il doit commencer par '
            f'« {PREFIXE} ». Vous avez peut-être collé une adresse ou une clé '
            'seule — dans ce cas, utilisez la saisie détaillée.'
        )

    reste = brut[len(PREFIXE):]
    if '.' not in reste:
        raise JetonInvalide(
            'Jeton tronqué : son empreinte de contrôle manque. Recopiez-le '
            'en entier, il tient sur une seule ligne.'
        )

    corps, _, empreinte_lue = reste.rpartition('.')
    if not corps:
        raise JetonInvalide('Jeton vide après son préfixe.')

    # Le remplissage « = » est remis : il a été retiré à la fabrication pour
    # que le jeton ne finisse pas par un signe que certains clients de
    # messagerie rattachent à la ponctuation suivante.
    rembourrage = '=' * (-len(corps) % 4)
    try:
        charge_utile = base64.urlsafe_b64decode(corps + rembourrage)
    except Exception:
        raise JetonInvalide(
            'Jeton illisible : son corps n\'est pas un encodage valide. Il a '
            'probablement été coupé ou modifié en route.'
        )

    if _empreinte(charge_utile) != empreinte_lue:
        raise JetonInvalide(
            'Jeton incomplet ou altéré : son empreinte de contrôle ne '
            'correspond pas. Recopiez-le depuis la page « Clé de liaison » du '
            'serveur d\'origine, sans le couper.'
        )

    try:
        donnees = json.loads(charge_utile.decode('utf-8'))
    except Exception:
        raise JetonInvalide('Contenu du jeton illisible.')

    if not isinstance(donnees, dict):
        raise JetonInvalide('Contenu du jeton inattendu.')

    adresse = (donnees.get('a') or '').strip()
    node_id = (donnees.get('i') or '').strip()
    cle = (donnees.get('c') or '').strip()

    manquants = [
        nom for nom, valeur in
        (('adresse', adresse), ('identifiant', node_id), ('clé', cle))
        if not valeur
    ]
    if manquants:
        raise JetonInvalide(
            f'Le jeton ne porte pas sa {" ni sa ".join(manquants)}. Il a été '
            'fabriqué par une version incomplète : régénérez-le.'
        )

    return {'adresse': adresse, 'node_id': node_id, 'cle': cle}
