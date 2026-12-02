# -*- coding: utf-8 -*-
"""Le plafond de nginx doit laisser passer ce que Django exempte.

**LA CONTRADICTION MESURÉE (02/12/2026).** `apps/core/upload_guard.py` pose
un plafond de téléversement et en exempte expressément trois usages qui
manipulent de gros fichiers : l'import d'une sauvegarde portable (base +
médias), le second centre de sauvegarde, et le dépôt de l'installeur
Windows de l'application PC — lequel pèse environ 169 Mo.

Or `deployment/quick-install/nginx.conf.tmpl` déclarait
`client_max_body_size 20M`, et `deployment/appliance/.../nginx.conf` 100M.
**nginx refuse avant que Django ne voie la requête** : un corps plus gros
repart en 413 sans jamais atteindre `upload_guard`. Les trois exemptions
étaient donc décoratives sur ces installations.

C'est exactement le motif que ce dépôt rencontre à chaque audit — un
contrôle juste, et le chemin réel des octets qui le contredit — et cette
fois il portait sur mon propre travail : j'avais écrit les exemptions côté
Django sans vérifier le serveur web devant.

**CE QUE CES TESTS GARDENT.** Que les deux moitiés restent d'accord. Si
quelqu'un ajoute un usage exempté sans relever le plafond du serveur, ou
rabaisse le plafond du serveur en laissant les exemptions, le test le dit —
et nomme les deux fichiers, parce que la panne ne se voit dans aucun des
deux pris séparément.
"""
import os
import re

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEPLOIEMENT = os.path.join(RACINE, 'deployment')

#: L'installeur de l'application PC pèse ~169 Mo. On exige de quoi le
#: passer, avec de la marge : un installeur grossit, il ne maigrit pas.
MINIMUM_OCTETS = 200 * 1024 * 1024

MULTIPLICATEURS = {'k': 1024, 'm': 1024 ** 2, 'g': 1024 ** 3, '': 1}

MOTIF = re.compile(r'client_max_body_size\s+(\d+)([kKmMgG]?)\s*;')


def _en_octets(nombre, suffixe):
    return int(nombre) * MULTIPLICATEURS[suffixe.lower()]


def _fichiers_nginx():
    """Tous les fichiers de déploiement qui configurent nginx.

    Cherchés par CONTENU et non par extension : les gabarits du dépôt
    s'appellent `.conf`, `.conf.tmpl` et `.tmpl.yml`, et une garde qui ne
    connaîtrait qu'une extension manquerait le prochain.
    """
    trouves = []
    for racine, _d, fichiers in os.walk(DEPLOIEMENT):
        for nom in fichiers:
            chemin = os.path.join(racine, nom)
            try:
                with open(chemin, encoding='utf-8', errors='replace') as flux:
                    contenu = flux.read()
            except OSError:
                continue
            if 'client_max_body_size' in contenu or (
                    'location ' in contenu and 'server' in contenu):
                trouves.append((chemin, contenu))
    return trouves


def test_il_y_a_bien_des_configurations_a_verifier():
    """La garde doit échouer si elle ne trouve plus rien à garder.

    Sans ce test, renommer `deployment/` rendrait les suivants verts en
    n'examinant aucun fichier — une garde qui ne garde plus rien et qui
    l'annonce comme un succès.
    """
    fichiers = _fichiers_nginx()
    assert fichiers, 'aucune configuration nginx trouvée sous deployment/'
    avec_plafond = [c for c, contenu in fichiers if MOTIF.search(contenu)]
    assert avec_plafond, 'aucun client_max_body_size déclaré nulle part'


def test_les_exemptions_de_django_existent_toujours():
    """Si la liste se vidait, ces tests n'auraient plus d'objet.

    Et leur message mentirait : ils parlent d'usages exemptés.
    """
    from apps.core.upload_guard import CHEMINS_SANS_PLAFOND

    assert CHEMINS_SANS_PLAFOND
    assert '/orion-admin/application-pc/' in CHEMINS_SANS_PLAFOND


def test_aucun_plafond_nginx_ne_bloque_un_usage_exempte():
    """LE DÉFAUT CORRIGÉ : 20M devant une exemption qui attend 169 Mo.

    Le message nomme les deux côtés, parce que la panne ne se voit dans
    aucun des deux fichiers pris séparément : Django dit « pas de
    plafond », nginx dit « 20M », et l'exploitant lit un 413 sans savoir
    lequel des deux parle.
    """
    from apps.core.upload_guard import CHEMINS_SANS_PLAFOND

    trop_bas = []
    for chemin, contenu in _fichiers_nginx():
        for nombre, suffixe in MOTIF.findall(contenu):
            octets = _en_octets(nombre, suffixe)
            if octets < MINIMUM_OCTETS:
                trop_bas.append('%s : client_max_body_size %s%s (%d Mo)'
                                % (os.path.relpath(chemin, RACINE), nombre,
                                   suffixe, octets // (1024 ** 2)))

    assert not trop_bas, (
        'Ces plafonds nginx refusent des téléversements que Django exempte '
        '(%s) :\n  %s\n'
        'nginx répond 413 avant que upload_guard ne voie la requête : '
        'l’exemption est alors décorative.'
        % (', '.join(CHEMINS_SANS_PLAFOND), '\n  '.join(trop_bas)))


def test_le_plafond_reel_reste_celui_de_django():
    """nginx large, Django précis — et pas l'inverse.

    Le plafond par usage doit rester en Python : lisible, testé, et
    modifiable sans éditer `/etc/nginx`, ce qu'une mise à jour ne fait pas
    et ce que les règles de ce projet écartent pour un réglage
    d'exploitation.
    """
    from django.conf import settings

    from apps.core.upload_guard import plafond_configure

    assert plafond_configure() > 0, (
        'le plafond Django est désactivé : nginx étant large, plus rien ne '
        'borne les téléversements')
    assert plafond_configure() < MINIMUM_OCTETS, (
        'le plafond Django a rejoint celui de nginx : ce n’est plus lui qui '
        'décide')
    assert settings.FILE_UPLOAD_HANDLERS[0] == \
        'apps.core.upload_guard.PlafondDeTaille'


def test_le_depot_ne_porte_pas_l_installeur():
    """169 Mo de binaire n'ont pas leur place dans un dépôt git.

    `VersionApplicationBureau` a été conçu pour cela : l'exploitant dépose
    le fichier depuis l'interface, ou renseigne `url_externe`. Un
    installeur commité changerait à chaque version et alourdirait chaque
    clone pour toujours — un dépôt ne se dégonfle pas.
    """
    import subprocess

    sortie = subprocess.run(
        ['git', 'ls-files', 'desktop/'], cwd=RACINE,
        capture_output=True, text=True)
    if sortie.returncode != 0:
        import pytest
        pytest.skip('git indisponible')

    lourds = [ligne for ligne in sortie.stdout.splitlines()
              if ligne.endswith(('.exe', '.msi', '.pkg', '.pyz'))]
    assert not lourds, (
        'Ces binaires sont suivis par git :\n  ' + '\n  '.join(lourds))
