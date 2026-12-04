# -*- coding: utf-8 -*-
"""« deploy.sh » : l'installation automatique doit vraiment l'être.

**CE QUI ÉTAIT FAUX.** L'aide du script promet, et `docs/PROXMOX.md` répète,
que « passer au moins une option désactive l'assistant ». La décision ne
lisait pourtant que CINQ options sur vingt-deux — `--vmid`, `--storage`,
`--snippets-storage`, `--bridge`, `--ip` — plus `--rebuild` et
`--skip-build`. Lancer « deploy.sh --name OrionERP » relançait donc
l'assistant interactif et reposait toutes les questions.

**ET CE N'ÉTAIT PAS QU'UNE GÊNE.** L'assistant écrase certaines valeurs déjà
données : `--as-template` était annulé par sa dernière question, et
`--cf-token` par `ask_secret`, qui ne recevait aucune valeur par défaut. Un
jeton Cloudflare passé en ligne de commande était donc perdu dès qu'on
appuyait sur Entrée — et le tunnel restait désactivé **sans aucun message**.
Le symptôme serait apparu bien plus tard, sur un ERP injoignable depuis
l'extérieur, à mille lieues de sa cause.

**COMMENT CES TESTS MESURENT.** `deploy.sh` exige `qm` et enchaîne sur un
build de 6 Go : on ne peut pas le lancer ici. On en extrait donc la partie
qui précède le contrôle de `qm` — celle qui lit les arguments et décide du
mode — et on l'exécute pour de vrai, avec `[ -t 0 ]` forcé à vrai pour
simuler un terminal attaché. C'est le code livré qui est exécuté, pas une
reconstitution de sa logique.
"""
import collections
import io
import os
import shutil
import subprocess
import tempfile

import pytest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(RACINE, 'deployment', 'proxmox-appliance', 'deploy.sh')


def _bash_utilisable():
    try:
        return subprocess.run(['bash', '-c', 'echo pret'],
                              capture_output=True, text=True,
                              timeout=20).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


pytestmark = pytest.mark.skipif(not _bash_utilisable(),
                                reason='aucun shell POSIX')


@pytest.fixture
def atelier():
    """Un dossier de travail DANS L'ARBORESCENCE DU DÉPÔT, puis effacé.

    **ET C'EST UNE CORRECTION, MESURÉE DEUX FOIS.** Deux mécanismes plus
    simples ont été essayés et rendent ce test faux là où il tourne :

    1. `tmp_path` de pytest — le `bash` de la machine de développement ne
       voit pas `AppData\\Local\\Temp` : le fichier existait pour Python
       et bash répondait « No such file or directory ». Même piège que les
       chemins `/tmp` déjà rencontrés dans ce dépôt.
    2. `bash -c <code> <nom> <args>` — mesuré ici, ce bash **ignore les
       arguments** qui suivent le code : `$#` vaut 0 et `$0` vaut
       « /bin/bash ». Or c'est précisément la lecture des arguments qu'on
       teste, donc tous les cas rendaient le même verdict.

    Reste ce qui est prouvé par les tests voisins : un fichier sous la
    racine du dépôt, appelé par un chemin RELATIF, avec ses arguments en
    argv.
    """
    dossier = tempfile.mkdtemp(prefix='.harnais-', dir=RACINE)
    try:
        yield dossier
    finally:
        shutil.rmtree(dossier, ignore_errors=True)


Verdict = collections.namedtuple('Verdict', 'returncode stdout stderr')


def _executer(atelier, code, arguments=(), entree=None):
    """Écrit `code` dans l'atelier et l'exécute avec ses arguments.

    Le chemin est RELATIF à la racine : `bash` lit les antislashs d'un
    chemin Windows comme des échappements, et accuserait le script d'une
    faute qu'il n'a pas.

    **L'ENTRÉE EST ÉCRITE EN OCTETS, PAS EN TEXTE**, et c'est la troisième
    correction de ce harnais. Avec `text=True`, Python traduit le saut de
    ligne en « retour chariot + saut de ligne » sur Windows avant de
    l'écrire dans le tube : `read` recevait donc un retour chariot — une
    valeur **non vide** — et conservait ce caractère au lieu de garder le
    jeton. Le test accusait le script d'un défaut qui n'était que dans sa
    propre simulation d'une touche Entrée.
    """
    chemin = os.path.join(atelier, 'harnais.sh')
    with io.open(chemin, 'w', encoding='utf-8', newline='\n') as fichier:
        fichier.write(code)

    relatif = os.path.relpath(chemin, RACINE).replace(os.sep, '/')
    brut = subprocess.run(
        ['bash', relatif, *arguments], cwd=RACINE,
        input=None if entree is None else entree.encode('utf-8'),
        capture_output=True, timeout=30)
    return Verdict(brut.returncode,
                   brut.stdout.decode('utf-8', 'replace'),
                   brut.stderr.decode('utf-8', 'replace'))


def _mode(atelier, *arguments):
    """Lance la décision de mode du VRAI script et rend « interactif ? ».

    On coupe le script juste avant « command -v qm » : tout ce qui précède
    est la lecture des arguments et le choix du mode, et rien de ce qui
    précède ne touche au système. C'est donc le code livré qui s'exécute,
    pas une reconstitution de sa logique.

    `[ -t 0 ]` devient `true` : sans terminal attaché, le script choisit
    toujours le mode automatique, et le test ne pourrait pas distinguer la
    correction du défaut.
    """
    source = io.open(SCRIPT, encoding='utf-8').read()
    entete = source[:source.index('command -v qm')].replace('[ -t 0 ]', 'true')

    verdict = _executer(atelier, entete + '\necho "INTERACTIF=$INTERACTIVE"\n',
                        arguments)
    assert verdict.returncode == 0, verdict.stderr
    assert verdict.stdout.strip() in ('INTERACTIF=0', 'INTERACTIF=1'), (
        verdict.stdout, verdict.stderr)
    return verdict.stdout.strip() == 'INTERACTIF=1'


def _corps_de_ask_secret():
    source = io.open(SCRIPT, encoding='utf-8').read()
    debut = source.index('ask_secret() {')
    return source[debut:source.index('\n}', debut) + 2]


def _ask_secret(atelier, valeur_actuelle, saisie):
    """Appelle la VRAIE fonction `ask_secret` du script."""
    verdict = _executer(
        atelier, _corps_de_ask_secret() + '\nask_secret "Jeton" "$1"\n',
        [valeur_actuelle], entree=saisie)
    assert verdict.returncode == 0, verdict.stderr
    return verdict.stdout.strip()


# ═══════════════════════════════════════════════════════════════════════════
#  Le mode automatique
# ═══════════════════════════════════════════════════════════════════════════

def test_sans_argument_l_assistant_s_ouvre(atelier):
    """C'est le cas nominal pour un humain devant le Shell du nœud."""
    assert _mode(atelier) is True


@pytest.mark.parametrize('option', [
    ('--name', 'OrionERP'),
    ('--memory', '16384'),
    ('--cores', '8'),
    ('--disk-size', '120G'),
    ('--login-domain', 'login.exemple.fr'),
    ('--cf-token', 'jeton-factice'),
    ('--github-token', 'jeton-factice'),
    ('--as-template',),
    ('--sshkey', '/root/.ssh/id_ed25519.pub'),
    ('--ns-domain', 'ns.exemple.fr'),
    ('--node-domain', 'noeud.exemple.fr'),
])
def test_n_importe_quelle_option_coupe_l_assistant(option, atelier):
    """L'AIDE DU SCRIPT LE PROMET : une option suffit.

    Ces onze options étaient toutes invisibles à l'ancien test, qui n'en
    lisait que cinq. « deploy.sh --name OrionERP » reposait donc les neuf
    questions de l'assistant, et une installation annoncée automatique ne
    l'était pas.
    """
    assert _mode(atelier, *option) is False, (
        '%s ne coupe pas l’assistant' % (option,))


@pytest.mark.parametrize('option', [
    ('--vmid', '9100'), ('--storage', 'local-lvm'), ('--bridge', 'vmbr0'),
    ('--ip', '192.168.1.50/24'), ('--rebuild',), ('--skip-build',),
    ('--snippets-storage', 'local'),
])
def test_les_sept_options_qui_marchaient_deja_marchent_toujours(option, atelier):
    """Une correction qui casse ce qui fonctionnait n'en est pas une."""
    assert _mode(atelier, *option) is False


def test_une_version_seule_coupe_aussi_l_assistant(atelier):
    """L'aide classe « [VERSION] [options] » en mode non-interactif.

    L'assistant demande la version du build en premiere question : la
    reposer a qui vient de la donner en argument n'a pas de sens.
    """
    assert _mode(atelier, '2026.12.03') is False


def test_on_peut_exiger_l_assistant_malgre_des_options(atelier):
    """`-i` doit rester plus fort que tout : c'est la porte de sortie de
    quelqu'un qui veut relire les choix avant de lancer."""
    assert _mode(atelier, '-i', '--name', 'OrionERP') is True
    assert _mode(atelier, '--interactive', '--vmid', '9100') is True


def test_la_decision_ne_depend_plus_de_cinq_options_choisies():
    """LE DÉFAUT VENAIT DE LÀ, et la forme de la correction compte.

    Tester la présence de certaines variables, c'est une liste à maintenir :
    chaque option ajoutée au script devait y être ajoutée aussi, et personne
    ne le savait. Compter les arguments reçus avant tout `shift` ne demande
    rien à qui ajoute une option.
    """
    source = open(SCRIPT, encoding='utf-8').read()

    assert 'ARGC_INITIAL=$#' in source
    assert 'NO_ARGS_GIVEN=$([ "$ARGC_INITIAL" -eq 0 ]' in source
    assert '[ -z "$VMID$STORAGE$SNIPPETS_STORAGE$BRIDGE$STATIC_IP" ]' \
        not in source, 'la liste des cinq options est revenue'


# ═══════════════════════════════════════════════════════════════════════════
#  Un secret donné ne doit pas se perdre
# ═══════════════════════════════════════════════════════════════════════════

def test_un_jeton_deja_fourni_survit_a_la_touche_entree(atelier):
    """LE DÉFAUT QUI AURAIT COÛTÉ LE PLUS CHER.

    `ask_secret` n'avait pas de valeur par défaut. Un `--cf-token` passé en
    ligne de commande était donc effacé par une touche Entrée — et
    l'opérateur appuie précisément sur Entrée quand on lui redemande ce
    qu'il vient de donner. Le tunnel restait désactivé sans un mot, et le
    symptôme — un ERP injoignable de l'extérieur — serait apparu bien loin
    de sa cause.
    """
    assert _ask_secret(atelier, 'jeton-deja-donne', '\n') == \
        'jeton-deja-donne'


def test_une_saisie_remplace_le_jeton(atelier):
    """Conserver ne doit pas vouloir dire figer : on doit pouvoir corriger
    un jeton expiré sans relancer la commande entière."""
    assert _ask_secret(atelier, 'ancien-jeton', 'nouveau-jeton\n') == \
        'nouveau-jeton'


def test_sans_jeton_prealable_entree_laisse_vide(atelier):
    """Le cas nominal : aucun tunnel, et on passe la question."""
    assert _ask_secret(atelier, '', '\n') == ''


def test_le_jeton_n_est_jamais_reaffiche():
    """IL NE DOIT PAS ARRIVER DANS LE DÉFILEMENT DU TERMINAL.

    Sur le Shell du nœud Proxmox, ce défilement vit dans un navigateur. Même
    tronqué, un jeton affiché s'y retrouve — et la saisie elle-même est
    déjà masquée par `read -s`, ce qui serait contredit par une invite qui
    recrache la valeur.
    """
    source = open(SCRIPT, encoding='utf-8').read()
    debut = source.index('ask_secret() {')
    fin = source.index('\n}', debut) + 2
    corps = source[debut:fin]

    invite = [ligne for ligne in corps.splitlines() if 'read -r -s -p' in ligne]
    assert invite, corps
    assert '$actuel' not in invite[0], (
        'l’invite affiche le jeton courant : %s' % invite[0])


def test_les_deux_secrets_du_script_recoivent_leur_valeur_courante():
    """UN APPEL OUBLIÉ REDONNERAIT LE DÉFAUT, sans que rien ne le dise.

    La fonction sait désormais conserver une valeur, mais encore faut-il
    qu'on la lui passe. Les deux seuls appels du script sont verifiés ici
    plutôt que leur comportement : un troisième secret ajouté demain
    tomberait sur ce test.
    """
    source = open(SCRIPT, encoding='utf-8').read()

    appels = [ligne.strip() for ligne in source.splitlines()
              if 'ask_secret "' in ligne]

    assert len(appels) == 2, appels
    for appel in appels:
        assert appel.count('"') >= 4, (
            'appel sans valeur courante : %s' % appel)
    assert any('CF_TOKEN' in a and '"$CF_TOKEN"' in a for a in appels), appels
    assert any('GITHUB_TOKEN' in a and '"$GITHUB_TOKEN"' in a
               for a in appels), appels


# ═══════════════════════════════════════════════════════════════════════════
#  Le script reste exécutable
# ═══════════════════════════════════════════════════════════════════════════

def test_le_script_reste_syntaxiquement_valide():
    """Le chemin est passé en RELATIF : `bash -n` lit les antislashs d'un
    chemin Windows comme des échappements, et accuse alors le script d'une
    faute qu'il n'a pas."""
    relatif = os.path.relpath(SCRIPT, RACINE).replace(os.sep, '/')
    verdict = subprocess.run(['bash', '-n', relatif], cwd=RACINE,
                             capture_output=True, text=True)
    assert verdict.returncode == 0, verdict.stderr


def test_l_aide_s_affiche_et_sort_proprement():
    """`--help` ne doit pas exiger Proxmox : c'est la premiere chose qu'on
    tape sur une machine ou l'on hesite encore."""
    relatif = os.path.relpath(SCRIPT, RACINE).replace(os.sep, '/')
    verdict = subprocess.run(['bash', relatif, '--help'], cwd=RACINE,
                             capture_output=True, text=True, timeout=30)

    assert verdict.returncode == 0, verdict.stderr
    assert '--name' in verdict.stdout
    assert 'non-interactif' in verdict.stdout

# ══════════════════════════════════════════════════════════════════════════
#  Le choix final ne doit pas écraser ce qui a déjà été demandé
# ══════════════════════════════════════════════════════════════════════════

def _choix_final(atelier, as_template, start_vm, saisie):
    """Rejoue le calcul du choix proposé par défaut, puis la question.

    On reprend `choose_from_list` et les quatre lignes qui calculent
    `final_default`, tels qu'ils sont livrés. `AS_TEMPLATE` et `START_VM`
    arrivent en arguments, comme la ligne de commande les aurait posés.
    """
    source = io.open(SCRIPT, encoding='utf-8').read()
    debut = source.index('choose_from_list() {')
    fonction = source[debut:source.index('\n}', debut) + 2]

    debut = source.index('  local final_choice final_default=1')
    bloc = source[debut:source.index('esac', debut) + 4]

    code = (fonction + '\nAS_TEMPLATE=$1\nSTART_VM=$2\n'
            # « local X Y=1 » prive de son « local » devient la COMMANDE
            # « X » avec l'argument « Y=1 » : la variable n'etait jamais
            # posee, le defaut arrivait vide, et la liste rendait son
            # DERNIER element. Le test accusait alors le script d'un
            # defaut qui etait dans sa propre simulation.
            + bloc.replace('  local final_choice final_default=1',
                           '  final_default=1')
            + '\necho "TEMPLATE=$AS_TEMPLATE DEMARRE=$START_VM"\n')

    verdict = _executer(atelier, code, [str(as_template), str(start_vm)],
                        entree=saisie)
    assert verdict.returncode == 0, verdict.stderr
    derniere = verdict.stdout.strip().splitlines()[-1]
    return derniere


def test_as_template_survit_a_la_touche_entree(atelier):
    """LE MÊME DÉFAUT SILENCIEUX QUE LE JETON.

    « deploy.sh -i --as-template » posait la question finale avec
    « démarrer » en premier choix : une touche Entrée annulait l'option, et
    l'opérateur obtenait une VM démarrée là où il voulait un modèle.
    """
    assert _choix_final(atelier, 1, 0, '\n') == 'TEMPLATE=1 DEMARRE=0'


def test_sans_option_le_defaut_reste_demarrer(atelier):
    """Le cas nominal ne doit pas changer : c'est ce que veut l'immense
    majorité de ceux qui déroulent l'assistant."""
    assert _choix_final(atelier, 0, 1, '\n') == 'TEMPLATE=0 DEMARRE=1'


def test_on_peut_toujours_changer_d_avis(atelier):
    """Proposer un défaut ne doit pas empêcher de choisir autrement."""
    assert _choix_final(atelier, 1, 0, '1\n') == 'TEMPLATE=0 DEMARRE=1'
