# -*- coding: utf-8 -*-
"""Tout gabarit qu'une vue rend doit être dans le dépôt.

**CE DÉFAUT A FRAPPÉ TROIS FOIS.** À chaque fois, un fichier présent sur le
poste de développement et absent de git : le code fonctionnait chez son
auteur et tombait sur la machine.

1. `apps/private_saas/company_selector.py` — quatre corrections de
   redirection qui ne sont jamais parties.
2. `apps/translations/urls_messages.py` — attrapé par
   `test_depot_complet.py::test_chaque_conf_d_url_incluse_est_versionnee`,
   écrit précisément pour ce motif.
3. **`templates/portals/index.html`** — découvert le 02/12/2026.
   `apps/portals/views.index` le rend, la route `/portails/` est montée, et
   le fichier n'avait jamais été ajouté. La page levait donc
   `TemplateDoesNotExist` sur la VM, soit une erreur 500, depuis bien avant
   qu'on y touche.

La garde des confs d'URL existait ; celle des gabarits manquait. Le prix est
le même — une page qui tombe — et la cause est la même : un `render()` ne
vérifie rien avant la requête, et l'auteur, lui, a le fichier.

**COMMENT CE TEST MESURE.** Il lit les appels `render(..., '<gabarit>')` et
`TemplateResponse(..., '<gabarit>')` dans l'arbre syntaxique de `apps/`, ne
retient que les noms écrits en clair, puis demande à Django de les résoudre
ET à git s'il les suit. Les deux questions sont nécessaires : un gabarit
résolu localement peut être absent du dépôt, et c'est exactement le cas
qu'on cherche.
"""
import ast
import os
import subprocess

import pytest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

#: Les noms construits à l'exécution (variables, f-strings, concaténations)
#: échappent à cette lecture, et c'est assumé : on attrape ce qu'on peut
#: nommer. `apps/portals/habillage.py` construit le sien depuis une
#: correspondance, et c'est son propre test qui le couvre.
APPELS = ('render', 'TemplateResponse', 'render_to_string', 'get_template')


def _gabarits_rendus():
    """Les noms de gabarits écrits en clair dans `apps/`."""
    trouves = {}
    for racine, _d, fichiers in os.walk(os.path.join(RACINE, 'apps')):
        if 'migrations' in racine or '__pycache__' in racine:
            continue
        for nom in fichiers:
            if not nom.endswith('.py'):
                continue
            chemin = os.path.join(racine, nom)
            try:
                with open(chemin, encoding='utf-8') as flux:
                    arbre = ast.parse(flux.read())
            except (SyntaxError, UnicodeDecodeError, OSError):
                continue
            for noeud in ast.walk(arbre):
                if not isinstance(noeud, ast.Call):
                    continue
                appele = (getattr(noeud.func, 'id', None)
                          or getattr(noeud.func, 'attr', None))
                if appele not in APPELS:
                    continue
                for argument in noeud.args:
                    if not (isinstance(argument, ast.Constant)
                            and isinstance(argument.value, str)):
                        continue
                    valeur = argument.value
                    if valeur.endswith(('.html', '.txt', '.xml', '.json')):
                        trouves.setdefault(
                            valeur, os.path.relpath(chemin, RACINE))
    return trouves


def _suivis_par_git():
    sortie = subprocess.run(['git', 'ls-files'], cwd=RACINE,
                            capture_output=True, text=True)
    if sortie.returncode != 0:
        return None
    return {ligne.replace('\\', '/') for ligne in sortie.stdout.splitlines()}


def test_il_y_a_bien_des_gabarits_a_verifier():
    """La garde doit échouer si elle ne trouve plus rien à garder.

    Sans ce test, une erreur dans la lecture de l'arbre rendrait les
    suivants verts en n'examinant aucun appel — et l'annoncerait comme un
    succès.
    """
    rendus = _gabarits_rendus()
    assert len(rendus) > 100, (
        'seulement %d gabarits trouvés : la lecture est cassée'
        % len(rendus))


def test_chaque_gabarit_rendu_est_versionne():
    """LE DÉFAUT EXACT : un gabarit qui n'existe que chez son auteur.

    Le message nomme la vue ET le gabarit, parce qu'aucun des deux ne
    suffit : on cherche quel `render()` va tomber, pas seulement quel
    fichier manque.
    """
    suivis = _suivis_par_git()
    if suivis is None:
        pytest.skip('git indisponible')

    absents = []
    for gabarit, source in sorted(_gabarits_rendus().items()):
        candidats = ['templates/' + gabarit]
        # Un gabarit peut aussi vivre dans le dossier `templates/` d'une
        # application — `apps/core/templates/core/reglages_mail.html` est
        # dans ce cas, et l'oublier ferait crier ce test sur un fichier
        # parfaitement versionné.
        candidats += [chemin for chemin in suivis
                      if chemin.endswith('/templates/' + gabarit)]
        if not any(chemin in suivis for chemin in candidats):
            absents.append('%s  (rendu par %s)' % (gabarit, source))

    assert not absents, (
        'Ces gabarits sont rendus par une vue et ABSENTS du dépôt — la page '
        'lèvera TemplateDoesNotExist sur le serveur :\n  '
        + '\n  '.join(absents))


def test_chaque_gabarit_rendu_se_resout():
    """Et il doit se résoudre : versionné ne suffit pas.

    Un chemin mal écrit — « portals/index.htm », un dossier de trop — est
    dans le dépôt et introuvable quand même. Les deux questions sont
    distinctes, et c'est pour cela qu'il y a deux tests.
    """
    from django.template import TemplateDoesNotExist
    from django.template.loader import get_template

    introuvables = []
    for gabarit, source in sorted(_gabarits_rendus().items()):
        try:
            get_template(gabarit)
        except TemplateDoesNotExist:
            introuvables.append('%s  (rendu par %s)' % (gabarit, source))
        except Exception:
            # Une erreur de syntaxe dans le gabarit est un autre sujet :
            # `test_gabarits_sains.py` s'en charge. Ici on ne juge que
            # l'existence.
            continue

    assert not introuvables, (
        'Ces gabarits sont rendus par une vue et introuvables :\n  '
        + '\n  '.join(introuvables))
