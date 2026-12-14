"""apps/fiscal_pt/it4billing.py — Le lien vers IT4Billing.

CE QU'IL FAUT SAVOIR AVANT DE LIRE CE FICHIER

**IT4Billing n'a pas d'API.** Ce n'est pas une supposition :

  - sa page de fonctionnalités ne contient ni « API », ni « webservice »,
    ni « integration », ni « developer », ni « SDK », ni « webhook » ;
  - le seul connecteur public connu — un greffon Vendure non officiel —
    l'écrit noir sur blanc : « IT4Billing has no public API: the plugin
    uses the same requests as the IT4Billing web application » ;
  - un mémoire de fin d'études portant sur un point de vente IT4Billing
    note que l'intégration prévue est restée limitée faute d'API publiée.

Il n'y a donc **rien à authentifier avec une clé**. Un écran qui
demanderait une « clé d'API IT4Billing » demanderait une chose qui
n'existe pas, et l'utilisateur chercherait indéfiniment où la trouver.

CE QUE CE MODULE FAIT, ET CE QU'IL NE FAIT PAS

Il **vérifie** qu'un compte IT4Billing est joignable et, si on le lui
demande expressément, que les identifiants enregistrés ouvrent bien une
session. Il **n'émet aucun document** : pousser une vente d'Orion vers
IT4Billing suppose de rejouer les formulaires de leur application, ce qui
se décide à part — c'est fragile par nature, et leurs conditions
d'utilisation sont à lire avant.

POURQUOI LA VÉRIFICATION SE FAIT EN DEUX ÉTAPES SÉPARÉES

La première est une simple lecture : elle ne touche à rien. La seconde
envoie un mot de passe, et **un échec répété peut verrouiller le compte
IT4Billing** — le greffon cité plus haut ne réessaie jamais une connexion
refusée, précisément pour cette raison. Les deux ne sont donc pas
lancées ensemble : la seconde demande un geste explicite.

CE QUE CE MODULE NE PEUT PAS SAVOIR

IT4Billing ne dit pas « connexion réussie ». On le DÉDUIT : si la réponse
sert encore un champ de mot de passe, la connexion a échoué ; sinon elle
a vraisemblablement abouti. C'est une heuristique, elle est présentée
comme telle à l'écran, et elle cassera le jour où IT4Billing changera sa
page de connexion. Le dire est plus utile que de l'habiller en certitude.
"""

from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

#: L'hôte officiel. Réglable à l'écran, parce qu'un éditeur qui change de
#: domaine ne doit pas imposer une mise à jour du logiciel.
URL_PAR_DEFAUT = 'https://app.it4billing.com'

#: Le greffon Vendure note qu'IT4Billing « needs the Mozilla/5.0 token to
#: serve its full pages ». On annonce donc ce jeton, suivi d'un nom de
#: client générique : aucune donnée de l'utilisateur ne part dans cet
#: en-tête.
AGENT = 'Mozilla/5.0 (compatible; OrionERP/1.0)'

#: Au-delà, on rend la main. Un écran de réglages qui attend trente
#: secondes une réponse ressemble à une panne de l'ERP, pas de la
#: liaison.
DELAI_SECONDES = 10


class ErreurIT4Billing(Exception):
    """Ce que la liaison ne peut pas faire, dit en clair à l'écran."""


class _LecteurDeFormulaire(HTMLParser):
    """Relève l'action d'un formulaire et TOUS ses champs.

    POURQUOI TOUS, ET PAS SEULEMENT L'IDENTIFIANT ET LE MOT DE PASSE

    L'application d'IT4Billing est une application ASP.NET à formulaires :
    le journal du greffon Vendure parle d'« UpdatePanel1 » et de corps de
    POST « built from named fields inside the form ». Ces applications
    refusent un envoi qui ne leur rend pas leurs champs cachés
    (`__VIEWSTATE`, `__EVENTVALIDATION`). Les renvoyer tels quels, sans
    chercher à les comprendre, est la seule façon correcte de procéder.

    ON NE SE SERT PAS D'UNE EXPRESSION RÉGULIÈRE : leurs pages contiennent
    du HTML mal fermé — le greffon relève « badly closed HTML (a <div> is
    left open) » sur les écrans clients et articles. Un analyseur tolérant
    passe là où un motif se perd.
    """

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.action = None
        self.champs = {}
        self.noms_de_mot_de_passe = []
        self._dans_un_formulaire = False

    def handle_starttag(self, tag, attrs):
        attributs = dict(attrs)
        if tag == 'form' and not self._dans_un_formulaire:
            self._dans_un_formulaire = True
            self.action = attributs.get('action') or ''
        elif tag == 'input':
            nom = attributs.get('name')
            if not nom:
                return
            genre = (attributs.get('type') or 'text').lower()
            self.champs[nom] = attributs.get('value') or ''
            if genre == 'password':
                self.noms_de_mot_de_passe.append(nom)

    def handle_endtag(self, tag):
        if tag == 'form':
            self._dans_un_formulaire = False


def _lire(html):
    lecteur = _LecteurDeFormulaire()
    lecteur.feed(html or '')
    return lecteur


def adresse_de_connexion(connexion):
    """L'écran de connexion du compte.

    La forme vient de la documentation d'IT4Billing elle-même, qui
    indique à ses clients `https://app.it4billing.com/VotreNIF/Login`.
    Le segment de compte est « normalement le NIF de l'entreprise »
    d'après le greffon Vendure.
    """
    base = (connexion.url_de_base or URL_PAR_DEFAUT).rstrip('/')
    compte = (connexion.compte or '').strip().strip('/')
    if not compte:
        raise ErreurIT4Billing(
            'Aucun compte IT4Billing renseigné : c’est le segment de '
            'l’adresse de votre espace, normalement le NIF de l’entreprise.')
    return f'{base}/{compte}/Login'


def _nom_de_champ(champs, mots):
    """Le premier champ dont le nom contient l'un de ces mots.

    Leur application nomme ses champs avec des préfixes ASP.NET du genre
    `ctl00$ContentPlaceHolder1$txtUser`. On ne peut donc pas les désigner
    par un nom exact : on les reconnaît.
    """
    for nom in champs:
        minuscule = nom.lower()
        if any(mot in minuscule for mot in mots):
            return nom
    return None


def joindre_le_compte(connexion, *, session, delai=DELAI_SECONDES):
    """ÉTAPE 1 — une lecture, qui ne touche à rien.

    Elle répond à la seule question qu'on peut poser sans risque : ce
    compte existe-t-il, et sa page de connexion ressemble-t-elle à ce que
    l'on attend ?
    """
    adresse = adresse_de_connexion(connexion)
    reponse = session.get(adresse, timeout=delai,
                          headers={'User-Agent': AGENT})
    code = getattr(reponse, 'status_code', 0)
    if code != 200:
        raise ErreurIT4Billing(
            f'IT4Billing répond {code} à {adresse}. Un compte inconnu ou un '
            'segment mal orthographié donne ce résultat : vérifiez le NIF '
            'du compte.')

    lecteur = _lire(getattr(reponse, 'text', ''))
    if not lecteur.noms_de_mot_de_passe:
        raise ErreurIT4Billing(
            'La page est servie mais ne contient aucun champ de mot de '
            'passe. Soit l’adresse ne mène pas à l’écran de connexion, '
            'soit IT4Billing a modifié sa page — auquel cas cette '
            'vérification est à revoir avant de s’y fier.')
    return {
        'adresse': adresse,
        'champs': lecteur.champs,
        'action': urljoin(adresse, lecteur.action or ''),
        'champ_mot_de_passe': lecteur.noms_de_mot_de_passe[0],
    }


def verifier_les_identifiants(connexion, page, mot_de_passe, *, session,
                              delai=DELAI_SECONDES):
    """ÉTAPE 2 — on envoie un mot de passe, et ce n'est pas anodin.

    Un échec répété peut verrouiller le compte IT4Billing. Cette fonction
    n'est donc jamais appelée par l'enregistrement du formulaire : il faut
    l'avoir demandée.
    """
    if not mot_de_passe:
        raise ErreurIT4Billing(
            'Aucun mot de passe enregistré : il n’y a rien à vérifier.')
    if not connexion.utilisateur:
        raise ErreurIT4Billing(
            'Aucun utilisateur IT4Billing renseigné.')

    champs = dict(page['champs'])
    nom_utilisateur = _nom_de_champ(champs, ('user', 'email', 'login',
                                             'utilizador'))
    if not nom_utilisateur:
        raise ErreurIT4Billing(
            'Le formulaire ne montre aucun champ d’identifiant '
            'reconnaissable : IT4Billing a vraisemblablement change sa '
            'page de connexion.')
    champs[nom_utilisateur] = connexion.utilisateur
    champs[page['champ_mot_de_passe']] = mot_de_passe

    reponse = session.post(page['action'], data=champs, timeout=delai,
                           headers={'User-Agent': AGENT,
                                    'Referer': page['adresse']})
    code = getattr(reponse, 'status_code', 0)
    if code >= 400:
        raise ErreurIT4Billing(
            f'IT4Billing répond {code} à l’envoi du formulaire.')

    # L'HEURISTIQUE, ET ELLE EST ASSUMÉE. IT4Billing ne dit pas
    # « connexion réussie » : on regarde s'il redemande un mot de passe.
    apres = _lire(getattr(reponse, 'text', ''))
    return not apres.noms_de_mot_de_passe


def verifier(connexion, mot_de_passe, *, avec_identifiants=False,
             session=None, delai=DELAI_SECONDES):
    """Le point d'entrée de l'écran : une liste d'étapes, dans l'ordre.

    Chaque étape porte son propre verdict et son propre détail. Un seul
    « ça ne marche pas » obligerait à deviner laquelle des deux a échoué,
    alors qu'elles n'appellent pas du tout la même correction : un compte
    introuvable se corrige dans le champ du NIF, un refus d'identifiants
    dans IT4Billing.
    """
    if session is None:                      # pragma: no cover - le vrai réseau
        import requests
        session = requests.Session()

    etapes = []
    try:
        page = joindre_le_compte(connexion, session=session, delai=delai)
    except ErreurIT4Billing as exc:
        etapes.append({'nom': 'Compte joignable', 'ok': False,
                       'detail': str(exc)})
        return etapes
    except Exception as exc:
        # Un DNS qui ne résout pas, un délai dépassé, un certificat
        # refusé : ce sont des pannes de réseau, pas des réglages faux.
        # Les confondre enverrait l'utilisateur corriger un NIF correct.
        etapes.append({
            'nom': 'Compte joignable', 'ok': False,
            'detail': f'Impossible d’atteindre IT4Billing ({exc.__class__.__name__} : '
                      f'{exc}). Le réglage n’est pas forcément en cause.'})
        return etapes

    etapes.append({
        'nom': 'Compte joignable', 'ok': True,
        'detail': f'{page["adresse"]} répond et présente son écran de '
                  f'connexion ({len(page["champs"])} champs relevés).'})

    if not avec_identifiants:
        etapes.append({
            'nom': 'Identifiants', 'ok': None,
            'detail': 'Non vérifiés. Cochez la case avant de lancer le test '
                      'pour envoyer le mot de passe enregistré — un échec '
                      'répété peut verrouiller le compte IT4Billing.'})
        return etapes

    try:
        ouvert = verifier_les_identifiants(connexion, page, mot_de_passe,
                                           session=session, delai=delai)
    except ErreurIT4Billing as exc:
        etapes.append({'nom': 'Identifiants', 'ok': False,
                       'detail': str(exc)})
        return etapes
    except Exception as exc:
        etapes.append({
            'nom': 'Identifiants', 'ok': False,
            'detail': f'Échec de l’envoi ({exc.__class__.__name__} : {exc}).'})
        return etapes

    etapes.append({
        'nom': 'Identifiants', 'ok': ouvert,
        'detail': ('IT4Billing ne redemande plus de mot de passe : la '
                   'session s’est vraisemblablement ouverte. IT4Billing ne '
                   'confirme pas explicitement une connexion ; c’est une '
                   'déduction, pas une certitude.')
        if ouvert else
        ('IT4Billing sert à nouveau son écran de connexion : les '
         'identifiants ont été refusés. N’enchaînez pas les essais — le '
         'compte peut se verrouiller.')})
    return etapes


def hote_autorise(url):
    """Un garde-fou sur l'adresse saisie.

    Le champ est libre pour survivre à un changement de domaine de
    l'éditeur, mais il désigne la cible d'une requête sortante faite par
    le serveur. On impose donc HTTPS et un hôte nu : sans cela, le champ
    deviendrait un moyen de faire émettre au serveur des requêtes vers
    l'intérieur du réseau.
    """
    morceaux = urlsplit((url or '').strip())
    if morceaux.scheme != 'https':
        return 'L’adresse doit commencer par « https:// ».'
    if not morceaux.netloc:
        return 'L’adresse ne comporte pas de nom d’hôte.'
    if '@' in morceaux.netloc:
        return ('L’adresse ne doit pas contenir d’identifiant : '
                'l’utilisateur et le mot de passe ont leurs propres champs.')
    if morceaux.path.strip('/'):
        return ('Indiquez seulement l’hôte, par exemple '
                f'« {URL_PAR_DEFAUT} » : le compte se saisit à part.')
    return ''
