"""L'espace client aux couleurs du site d'où vient le visiteur.

**LE PROBLÈME.** `/client/connexion/` est **une seule page pour tous les
clients de toutes les entreprises** servies par cette installation. Elle
portait son propre dessin — fond `#1C120A`, or `#D4A843` — qui ne ressemble
à aucun des sites vitrines. Un client de Sparkling Peace clique sur
« Espace client » depuis `s-peace.com` et arrive sur une page qui n'a ni
les couleurs, ni le logo, ni l'en-tête du site qu'il quittait. Rien ne lui
dit qu'il est toujours chez le même électricien.

**POURQUOI PAS UN HABILLAGE « SPARKLING PEACE » ÉCRIT EN DUR.** C'est ce
qui était demandé, et ce serait le faire pour un site en le cassant pour
les autres : la même page sert SIÈCLE, LUNEA et les autres vitrines BTP.
Le dessin est donc **déduit du site**, par son nom d'hôte. Sur
`s-peace.com` la page prend l'habit de Sparkling Peace ; sur un autre
domaine, celui de ce domaine-là. Un site branché demain est habillé sans
qu'on retouche au code.

**LA CORRESPONDANCE TYPE → FAMILLE EST REPRISE DE
`domaine_vitrine_middleware._prefixe_public`**, et non réécrite. Ce dépôt a
déjà payé le prix de deux endroits qui décident du même routage avec des
règles différentes : la première version de ce middleware ne connaissait
que la vitrine étanchéité, et un site « electricite » était servi par le
mauvais dessin sans que rien ne le signale. Ici le symptôme serait une
page de connexion habillée en étanchéité sur un site d'électricité.

**ET LE REPLI EST LA PAGE D'ORIGINE.** Hôte interne, domaine sans site,
type de site sans famille de gabarits, contexte impossible à construire :
dans tous ces cas on rend la page autonome telle qu'elle était. Une page de
connexion est le seul chemin d'entrée d'un client — elle doit s'afficher
même quand l'habillage échoue.
"""

import logging

journal = logging.getLogger('orion')

#: site_type → famille de gabarits publics. Mêmes clés que
#: `_prefixe_public`, et pour les mêmes raisons.
FAMILLES = {
    'electricite': 'websites/public/electricite',
    'btp': 'websites/public/btp',
}

#: La vitrine étanchéité est reconnue à son SLUG : elle n'a pas de
#: `site_type` dédié. C'est la même exception que dans `_prefixe_public`.
FAMILLE_ETANCHEITE = 'websites/public/etancheite'


def famille_du_site(site):
    """Le dossier de gabarits de ce site, ou None s'il n'en a pas.

    None n'est pas une erreur : un site de type « ecommerce » ou
    « showcase » n'a pas de famille de pages publiques dans ce dossier, et
    l'espace client garde alors son dessin propre.
    """
    try:
        from apps.websites.vitrine_etancheite import SLUG as SLUG_ETANCHEITE
    except Exception:
        SLUG_ETANCHEITE = None

    if SLUG_ETANCHEITE and site.slug == SLUG_ETANCHEITE:
        return FAMILLE_ETANCHEITE
    return FAMILLES.get(getattr(site, 'site_type', ''))


def _contexte_de_la_famille(site, famille):
    """Le contexte que le gabarit de cette famille attend.

    Chaque famille a son constructeur, et les appeler est la seule façon
    d'obtenir un en-tête complet : `_elec_context` pose le thème, les
    couleurs déduites, les langues et les menus. Reconstruire ces valeurs
    ici les ferait diverger du site lui-même.
    """
    if famille == FAMILLES['electricite']:
        from apps.websites.electricite_public_views import _elec_context
        return _elec_context(site)

    if famille == FAMILLES['btp']:
        from apps.websites.btp_public_views import _base_context
        return _base_context(site)

    from apps.websites.public_views import _base_context
    return _base_context(site)


#: famille → nom de la route « demander un accès », quand elle existe.
ROUTES_DEMANDE_ACCES = {
    FAMILLES['electricite']: 'public_websites:electricite_client_access',
    FAMILLES['btp']: 'public_websites:btp_client_access',
}


def _url_demande_acces(site, famille):
    """L'adresse de la page « demander un accès », ou None.

    RENVOYÉE PLUTÔT QUE CONSTRUITE DANS LE GABARIT. Un `{% url %}` écrit en
    dur dans la page de connexion ferait tomber celle-ci par
    `NoReverseMatch` sur toute famille qui n'a pas cette route — et ce
    serait la seule porte d'entrée des clients qui se fermerait.

    `reverse` est rattrapé pour la même raison : une route renommée doit
    faire disparaître un lien, pas une page.
    """
    nom = ROUTES_DEMANDE_ACCES.get(famille)
    if not nom:
        return None
    try:
        from django.urls import reverse

        return reverse(nom, kwargs={'site_slug': site.public_slug})
    except Exception:
        return None


def habillage_du_site(request):
    """Le contexte d'habillage pour cette requête, ou None.

    Rend un dictionnaire portant `gabarit_parent` — le `{% extends %}` que
    la page de l'espace client suivra — et tout ce que ce gabarit attend.

    N'ÉCHOUE JAMAIS. Un thème incomplet, une table absente, un site
    supprimé entre deux requêtes : on rend None et la page garde son
    dessin propre. Une exception ici fermerait la seule porte d'entrée des
    clients.
    """
    site = getattr(request, 'website', None)
    if site is None:
        return None

    famille = famille_du_site(site)
    if famille is None:
        return None

    try:
        contexte = _contexte_de_la_famille(site, famille)
    except Exception as exc:
        journal.warning(
            'Habillage de l’espace client impossible pour %s : %s',
            getattr(site, 'slug', '?'), exc)
        return None

    contexte['gabarit_parent'] = '%s/base.html' % famille
    contexte['url_demande_acces'] = _url_demande_acces(site, famille)
    # L'en-tête de la famille électricité se pose sur la photo du hero
    # UNIQUEMENT sur l'accueil. Ici il n'y a pas de photo derrière : opaque.
    #
    # Opaque ne veut PAS dire clair : l'état opaque peint le fond en
    # « --site-sombre » (#222220). Le texte de l'en-tête reste clair dans
    # les deux cas. Cette ligne disait le contraire, et le lien « Espace
    # client » en avait tiré du noir sur noir.
    contexte['entete_sur_photo'] = False
    contexte['page_courante'] = 'espace-client'
    return contexte
