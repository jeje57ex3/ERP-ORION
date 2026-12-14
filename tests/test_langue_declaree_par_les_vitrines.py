# -*- coding: utf-8 -*-
"""`<html lang>` doit porter la langue RÉELLEMENT servie.

CE QUI ÉTAIT FAUX, ET QUAND ÇA DEVIENT GRAVE

`templates/websites/public/electricite/base.html` — le gabarit de
**s-peace.com** — écrivait `<html lang="fr">` en dur, alors que ce site
sert cinq langues. La page annonçait donc du français en affichant du
portugais. Même chose dans la famille `btp`. La famille `etancheite`
lisait `site.language`, qui n'est pas la langue servie non plus : c'est un
champ du site, que le bouton de traduction ne change pas.

Tant que la langue par défaut était le français, l'attribut se trouvait
juste par accident. **Le jour où la langue par défaut passe au portugais,
il devient faux pour tous les visiteurs** — et c'est précisément ce qui a
été demandé pour s-peace.com.

CE QUE ÇA CASSE CONCRÈTEMENT

Un lecteur d'écran prononce le portugais avec la phonétique française ;
les outils de traduction du navigateur se trompent de langue source et
proposent de traduire une page déjà dans la langue du lecteur ; les
moteurs de recherche indexent la page sous la mauvaise langue.

POURQUOI « LANGUAGE_CODE » ET PAS AUTRE CHOSE

C'est la langue que `OrionLanguageMiddleware` a **activée** pour cette
requête — donc celle dans laquelle les `{% trans %}` du gabarit viennent
d'être rendus. Toute autre source (le champ du site, un réglage
d'entreprise) peut diverger de ce qui est à l'écran, et divergerait en
silence.
"""
import os
import re

import pytest

pytestmark = pytest.mark.django_db

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GABARITS_DE_SITE = os.path.join(RACINE, 'templates', 'websites', 'public')


def _langues():
    """Crée les cinq langues du site.

    ELLES VIENNENT D'UNE MIGRATION DE DONNÉES
    (`translations/0002_cinq_langues_du_site`), donc elles n'existent pas
    sous `--no-migrations`. Un test qui s'en remettrait à la migration
    échouerait dans ce mode pour une raison sans rapport avec ce qu'il
    mesure — c'est déjà le cas de deux fichiers de ce dépôt.
    """
    from apps.translations.models import Language

    noms = {'fr': ('Français', '🇫🇷'), 'en': ('English', '🇬🇧'),
            'de': ('Deutsch', '🇩🇪'), 'es': ('Español', '🇪🇸'),
            'pt': ('Português', '🇵🇹')}
    langues = {}
    for ordre, (code, (natif, drapeau)) in enumerate(noms.items()):
        langues[code], _ = Language.objects.get_or_create(
            code=code,
            defaults={'name': natif, 'native_name': natif,
                      'flag_icon': drapeau, 'is_active': True,
                      'order': ordre})
    return langues


def _site_electricite(code_par_defaut='fr'):
    """La vitrine ÉLECTRICITÉ, celle que sert s-peace.com.

    Pas la générique, pas l'étanchéité : le slug et la route sont ceux
    relevés sur le site en ligne.
    """
    from apps.core.models import Company
    from apps.translations.models import WebsiteLanguageSettings
    from apps.websites.models import Website, WebsiteTheme

    langues = _langues()
    entreprise = Company.objects.create(name='Sparkling Peace', slug='sp-lang')
    theme = WebsiteTheme.objects.create(
        company=entreprise, name='Sparkling Peace',
        primary_color='#0B1220', accent_color='#F5B93D')
    site = Website.objects.create(
        company=entreprise, name='Sparkling Peace',
        slug='sparkling-peace-electricite', site_type='showcase',
        status='published', is_active=True, is_published=True, theme=theme)

    reglages, _cree = WebsiteLanguageSettings.objects.get_or_create(
        website=site)
    reglages.enabled_languages.set(langues.values())
    reglages.default_language = langues[code_par_defaut]
    reglages.save()
    return site


def _langue_declaree(contenu):
    trouve = re.search(r'<html[^>]*\blang="([^"]*)"', contenu)
    return trouve.group(1) if trouve else None


def _accueil(client, site, **params):
    reponse = client.get('/sites/%s/electricite/' % site.slug, params)
    assert reponse.status_code == 200, reponse.status_code
    return reponse.content.decode('utf-8')


# ── 1. Le défaut, sur le site concerné ───────────────────────────────────────

def test_la_vitrine_declare_le_francais_quand_c_est_sa_langue(client):
    """Garde-fou : sans lui, un attribut vide passerait les tests suivants."""
    site = _site_electricite('fr')

    assert _langue_declaree(_accueil(client, site)) == 'fr'


def test_la_vitrine_declare_le_portugais_quand_c_est_sa_langue(client):
    """LE CAS DEMANDÉ POUR s-peace.com.

    C'est ici que l'attribut figé se voyait : la page servait du portugais
    et annonçait du français.
    """
    site = _site_electricite('pt')

    assert _langue_declaree(_accueil(client, site)) == 'pt'


def test_le_choix_du_visiteur_change_la_langue_declaree(client):
    """Le bouton de traduction passe par « ?lang= », puis la session.

    Un attribut déduit du CHAMP du site resterait figé ici : le visiteur
    lirait du portugais dans une page annoncée en français — le défaut
    corrigé dans la famille étanchéité.
    """
    site = _site_electricite('fr')

    assert _langue_declaree(_accueil(client, site, lang='pt')) == 'pt'


def test_une_langue_non_activee_ne_s_impose_pas(client):
    """Le résolveur ne retient qu'une langue activée pour CE site.

    Sans cette garantie, « ?lang=ar » déclarerait l'arabe sur une page
    française.
    """
    from apps.translations.models import Language, WebsiteLanguageSettings

    site = _site_electricite('fr')
    arabe, _ = Language.objects.get_or_create(
        code='ar', defaults={'name': 'العربية', 'native_name': 'العربية',
                             'is_active': True, 'is_rtl': True})
    reglages = WebsiteLanguageSettings.objects.get(website=site)
    assert arabe not in reglages.enabled_languages.all()

    assert _langue_declaree(_accueil(client, site, lang='ar')) == 'fr'


# ── 2. Les trois familles, à la source ───────────────────────────────────────

def test_aucun_gabarit_de_vitrine_ne_fige_sa_langue():
    """L'INVARIANT DURABLE, et il vaut pour les trois familles.

    Rendre chaque famille demanderait ses propres fixtures — thèmes,
    pages, sections. On lit donc la source : un `lang` figé s'y voit, et
    une quatrième famille créée demain tombera sur ce test.

    Les pages d'erreur sont exclues : un gabarit 500 est rendu sans
    processeurs de contexte, donc sans `LANGUAGE_CODE`, et y mettre une
    variable vide produirait `lang=""` — pire qu'un code en dur.
    """
    fautifs = []
    for dossier, _sous, fichiers in os.walk(GABARITS_DE_SITE):
        for nom in fichiers:
            if not nom.endswith('.html') or nom in ('404.html', '500.html',
                                                    'maintenance.html'):
                continue
            chemin = os.path.join(dossier, nom)
            with open(chemin, encoding='utf-8') as fichier:
                contenu = fichier.read()
            for balise in re.findall(r'<html[^>]*>', contenu):
                langue = re.search(r'\blang="([^"]*)"', balise)
                if langue and '{{' not in langue.group(1):
                    fautifs.append(
                        f'{os.path.relpath(chemin, RACINE)} : '
                        f'lang="{langue.group(1)}"')

    assert not fautifs, (
        'ces gabarits annoncent une langue figée alors que leur site peut '
        f'en servir plusieurs : {fautifs}')


def test_les_familles_lisent_bien_la_langue_activee():
    """Garde-fou du test précédent : une variable, mais LAQUELLE.

    `{{ site.language }}` passerait le test ci-dessus — il contient
    « {{ » — et serait pourtant faux : ce champ ne bouge pas quand le
    visiteur change de langue. On exige donc `LANGUAGE_CODE` en tête.
    """
    familles = ['base.html', 'electricite/base.html', 'btp/base.html',
                'etancheite/base.html']
    for relatif in familles:
        chemin = os.path.join(GABARITS_DE_SITE, *relatif.split('/'))
        with open(chemin, encoding='utf-8') as fichier:
            contenu = fichier.read()
        balise = re.search(r'<html[^>]*>', contenu)
        assert balise, f'{relatif} : aucune balise <html>'
        langue = re.search(r'\blang="([^"]*)"', balise.group(0))
        assert langue, f'{relatif} : aucun attribut lang'
        assert langue.group(1).lstrip('{ ').startswith('LANGUAGE_CODE'), (
            f'{relatif} : lang="{langue.group(1)}" ne part pas de '
            'LANGUAGE_CODE, donc il peut diverger de ce que la page rend')
