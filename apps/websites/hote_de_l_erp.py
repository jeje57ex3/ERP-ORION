# -*- coding: utf-8 -*-
"""apps/websites/hote_de_l_erp.py — Quel nom d'hôte mène à l'ERP.

À QUOI SERT CETTE RÉPONSE

À suggérer quelle règle d'ingress protéger. Une publication remplace la
configuration ENTIÈRE du tunnel : une erreur commise sur un site web peut
emporter la règle par laquelle l'ERP lui-même est joignable — et l'écran
qui permettrait de la réparer devient alors inaccessible.

LA SUGGESTION N'EST PAS LA PROTECTION

La protection réelle est le drapeau `TunnelIngressRule.protegee`, coché
depuis l'interface. Ce module ne fait que proposer où le cocher. La
distinction compte : un réglage peut être absent, renommé ou faux, alors
qu'un drapeau coché par l'exploitant dit ce qu'il voulait dire.

POURQUOI UNE SEULE SOURCE, ET NON TROIS

La tentation est de réunir `ORION_PUBLIC_LOGIN_URL`, `ALLOWED_HOSTS` et
`CSRF_TRUSTED_ORIGINS`. C'est un piège, et la configuration réelle de
l'exploitant le montre : son `CSRF_TRUSTED_ORIGINS` contient
« siecle.elysiums.fr » et « lunea.elysiums.fr », qui sont des SITES WEB,
pas l'ERP. Les réunir ferait donc suggérer de protéger les sites — or
c'est exactement d'eux qu'on veut séparer l'ERP. Et `ALLOWED_HOSTS` y
mêle `localhost` et des motifs génériques (« .elysiums.fr ») qui ne
désignent aucun hôte précis : protéger tous les hôtes revient à n'en
protéger aucun, la publication devenant impossible au lieu de prudente.

Reste donc `ORION_PUBLIC_LOGIN_URL` : l'adresse de connexion à l'ERP, qui
par définition ne désigne que lui.
"""

from urllib.parse import urlparse

from django.conf import settings

#: Repli quand le réglage est absent. La même valeur que celle écrite dans
#: `apps/orion_website/context.py`, d'où elle est recopiée : un seul des
#: deux endroits la portait, et un réglage qu'aucun settings ne définit
#: vaut '' partout ailleurs.
HOTE_PAR_DEFAUT = 'login.elysiums.fr'

#: Ce qui n'est pas un nom d'hôte public, même cité par un réglage.
NON_PUBLICS = {'localhost', '127.0.0.1', '::1', '[::1]', '*', ''}


def nom_d_hote(valeur: str) -> str:
    """Le nom d'hôte nu contenu dans `valeur`, ou ''.

    Accepte aussi bien « login.exemple.fr » qu'une URL complète : le
    réglage porte une URL de connexion, les règles d'ingress portent un
    hostname, et comparer les deux formes ne donnerait jamais d'égalité.
    """
    brut = (valeur or '').strip().lower()
    if not brut:
        return ''
    if '//' in brut:
        brut = urlparse(brut).netloc or ''
    brut = brut.split('/')[0].split(':')[0].rstrip('.')
    if brut.startswith('.') or '*' in brut:
        return ''
    if brut in NON_PUBLICS or '.' not in brut:
        return ''
    return brut


def hote_de_l_erp() -> str:
    """Le nom d'hôte par lequel l'ERP est joignable, ou ''.

    Vide est un résultat légitime — une installation peut n'être servie
    que par son adresse IP — et doit alors ne RIEN suggérer, plutôt que de
    désigner un hôte au hasard.
    """
    regle = getattr(settings, 'ORION_PUBLIC_LOGIN_URL', '') or ''
    hote = nom_d_hote(str(regle))
    return hote or nom_d_hote(HOTE_PAR_DEFAUT)


def est_l_hote_de_l_erp(hostname: str) -> bool:
    """Vrai si ce nom d'hôte est celui qui mène à l'ERP."""
    hote = nom_d_hote(hostname)
    return bool(hote) and hote == hote_de_l_erp()
