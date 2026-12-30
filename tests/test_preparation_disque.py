# -*- coding: utf-8 -*-
"""Préparer un disque neuf doit être un bouton, pas un formulaire.

RAPPORTÉ DEPUIS L'ÉCRAN : « je n'ai toujours pas de bouton pour formater ou
préparer les nouveaux disques de manière simple et rapide ».

C'était exact. Le formulaire exigeait DEUX saisies — un nom de volume, et
la recopie exacte de « /dev/sdb » — y compris pour un disque sorti de son
emballage, sans partition ni système de fichiers, où il n'y a rigoureusement
rien à perdre.

LA FRICTION EST DÉSORMAIS PROPORTIONNELLE AU RISQUE.

* **Disque vierge** — « Formater et monter », avec une confirmation du
  navigateur qui nomme le disque et sa taille.
* **Disque qui contient quelque chose** — « Effacer, formater et monter »,
  en rouge, et la fenêtre du navigateur énumère ce qui sera perdu.

PLUS AUCUNE CASE À REMPLIR (30/12/2026). Les deux saisies ont disparu :
le serveur CALCULE le nom du volume, et l'intention d'effacer est portée
par le bouton lui-même (« effacer=oui »). Ce champ caché n'est pas une
friction — l'utilisateur ne le voit pas — mais une requête qui ne le porte
pas n'a pas été envoyée par ce bouton : un POST réémis, ou un onglet resté
ouvert sur un disque qui a changé, ne peut donc pas effacer.

ET C'EST LE SERVEUR QUI TRANCHE. Il redemande l'inventaire à l'assistant
root plutôt que de croire le formulaire : une page restée ouverte pendant
qu'on branche un autre disque proposerait sinon un raccourci sur un disque
devenu plein. Le test qui forge une requête le vérifie.
"""

import copy

import pytest
from django.urls import reverse

from tests.test_stockage_affichage import (  # noqa: F401  (fixtures pytest)
    DISQUES_REELS, VOLUMES_UN_SEUL_DISQUE, _assistant_qui_repond, _machine,
    _super_admin)

pytestmark = pytest.mark.django_db

URL_PREPARER = 'system_health:stockage_preparer_disque'


def _inventaire(contient_des_donnees=False, montages=()):
    """L'inventaire réel de la machine, ajusté pour le cas testé."""
    reponse = copy.deepcopy(DISQUES_REELS)
    for disque in reponse['disques']:
        if disque['peripherique'] == '/dev/sdb':
            disque['contient_des_donnees'] = contient_des_donnees
            disque['systemes_de_fichiers'] = (
                ['ext4'] if contient_des_donnees else [])
    reponse['montages_orion'] = list(montages)
    return reponse


@pytest.fixture
def file_acceptee(monkeypatch):
    """Celery n'est pas joignable en test : on ne mesure pas sa file."""
    monkeypatch.setattr(
        'apps.system_health.views._mettre_en_file',
        lambda tache, operation: True)


def _page(client):
    reponse = client.get(reverse('system_health:disk_dashboard'))
    assert reponse.status_code == 200
    return reponse.content.decode()


def _operations():
    from apps.system_health.models import OperationDeStockage
    return OperationDeStockage.objects.all()


# ─── L'écran : un bouton pour un disque vierge ────────────────────────────

def test_un_disque_vierge_propose_un_bouton_sans_rien_a_remplir(
        client, django_user_model, monkeypatch):
    _assistant_qui_repond(monkeypatch, _inventaire(False))
    _machine(monkeypatch, VOLUMES_UN_SEUL_DISQUE, VOLUMES_UN_SEUL_DISQUE[0])
    _super_admin(client, django_user_model)

    contenu = _page(client)

    assert 'Formater et monter' in contenu
    assert 'vierge' in contenu
    assert 'name="confirmation"' not in contenu, (
        'recopier le nom du disque n-a aucun sens quand il n-y a rien a '
        'perdre : c-est ce qui faisait dire qu-il n-y avait pas de bouton')
    assert 'name="etiquette"' not in contenu, (
        'le nom du volume est calcule par le serveur, plus saisi')
    # Rien a effacer, donc pas d-intention d-effacer : sinon le garde-fou
    # du POST ne garderait plus rien.
    assert 'name="effacer"' not in contenu


def test_le_nom_du_volume_est_calcule_et_affiche(client, django_user_model,
                                                monkeypatch):
    """Il était pré-rempli dans une case ; il est maintenant imprimé.

    Pré-remplie, la case restait modifiable — et son motif HTML refusait
    les majuscules en SILENCE : un nom corrigé en « Donnees » bloquait
    l'envoi sans rien expliquer. Le chemin obtenu se lit désormais sous le
    bouton, ce qui dit aussi ce que le nom devient : un dossier.
    """
    _assistant_qui_repond(monkeypatch, _inventaire(False))
    _machine(monkeypatch, VOLUMES_UN_SEUL_DISQUE, VOLUMES_UN_SEUL_DISQUE[0])
    _super_admin(client, django_user_model)

    contenu = _page(client)

    assert '/mnt/orion-donnees' in contenu
    assert 'value="donnees"' not in contenu, 'la case est revenue'


def test_un_disque_qui_contient_des_donnees_a_son_propre_bouton(
        client, django_user_model, monkeypatch):
    """C'est là que l'erreur coûte — mais la friction n'est plus une case.

    Elle est dans le bouton : rouge, nommé « Effacer », et sa confirmation
    énumère les systèmes de fichiers qui seront perdus. Une case à recopier
    n'ajoutait rien à cela, sinon le renoncement.
    """
    _assistant_qui_repond(monkeypatch, _inventaire(True))
    _machine(monkeypatch, VOLUMES_UN_SEUL_DISQUE, VOLUMES_UN_SEUL_DISQUE[0])
    _super_admin(client, django_user_model)

    contenu = _page(client)

    assert 'Effacer, formater et monter' in contenu
    assert 'name="effacer" value="oui"' in contenu
    assert 'name="confirmation"' not in contenu
    assert 'tout sera perdu' in contenu


# ─── Le POST : le serveur décide ──────────────────────────────────────────

def test_un_disque_vierge_se_prepare_en_un_clic(client, django_user_model,
                                                monkeypatch, file_acceptee):
    """La requête porte `etiquette`, que la page n'envoie PLUS.

    C'est voulu : une page ouverte avant la mise à jour en poste encore
    une, et la refuser donnerait un bouton mort le jour de la bascule. Ce
    test garde donc ce chemin de compatibilité — le suivant garde celui
    d'aujourd'hui, où rien n'est envoyé.
    """
    _assistant_qui_repond(monkeypatch, _inventaire(False))
    _machine(monkeypatch, VOLUMES_UN_SEUL_DISQUE, VOLUMES_UN_SEUL_DISQUE[0])
    _super_admin(client, django_user_model)

    reponse = client.post(reverse(URL_PREPARER), {
        'peripherique': '/dev/sdb',
        'numero_de_serie': 'QM00013',
        'etiquette': 'donnees',
    })

    assert reponse.status_code == 302
    assert _operations().count() == 1
    operation = _operations().first()
    assert operation.peripherique == '/dev/sdb'
    assert operation.volume_cible == 'donnees'


def test_sans_nom_de_volume_le_serveur_en_propose_un(client,
                                                     django_user_model,
                                                     monkeypatch,
                                                     file_acceptee):
    """Le champ reste facultatif : un bouton ne doit rien exiger."""
    _assistant_qui_repond(monkeypatch, _inventaire(False))
    _machine(monkeypatch, VOLUMES_UN_SEUL_DISQUE, VOLUMES_UN_SEUL_DISQUE[0])
    _super_admin(client, django_user_model)

    client.post(reverse(URL_PREPARER), {
        'peripherique': '/dev/sdb', 'numero_de_serie': 'QM00013'})

    assert _operations().first().volume_cible == 'donnees'


def test_un_disque_plein_refuse_le_raccourci(client, django_user_model,
                                             monkeypatch, file_acceptee):
    """LE test qui compte : le formulaire ne décide pas, l'inventaire oui.

    Une page restée ouverte pendant qu'on branche un autre disque, ou une
    requête forgée, proposerait sinon le parcours en un clic sur un disque
    devenu plein.
    """
    _assistant_qui_repond(monkeypatch, _inventaire(True))
    _machine(monkeypatch, VOLUMES_UN_SEUL_DISQUE, VOLUMES_UN_SEUL_DISQUE[0])
    _super_admin(client, django_user_model)

    reponse = client.post(reverse(URL_PREPARER), {
        'peripherique': '/dev/sdb',
        'numero_de_serie': 'QM00013',
        'etiquette': 'donnees',
    })

    assert reponse.status_code == 302
    assert _operations().count() == 0, (
        'un disque contenant des donnees a ete prepare sans confirmation')


def test_un_disque_plein_se_prepare_avec_l_intention_d_effacer(
        client, django_user_model, monkeypatch, file_acceptee):
    """Le pendant du test précédent : avec « effacer=oui », ça passe."""
    _assistant_qui_repond(monkeypatch, _inventaire(True))
    _machine(monkeypatch, VOLUMES_UN_SEUL_DISQUE, VOLUMES_UN_SEUL_DISQUE[0])
    _super_admin(client, django_user_model)

    client.post(reverse(URL_PREPARER), {
        'peripherique': '/dev/sdb',
        'numero_de_serie': 'QM00013',
        'effacer': 'oui',
    })

    assert _operations().count() == 1
    assert _operations().first().volume_cible == 'donnees', (
        'le nom du volume doit etre calcule, puisque rien ne l-envoie')


def test_un_disque_absent_de_l_inventaire_est_refuse(client,
                                                     django_user_model,
                                                     monkeypatch,
                                                     file_acceptee):
    """Un nom inventé, ou un disque débranché depuis l'affichage."""
    _assistant_qui_repond(monkeypatch, _inventaire(False))
    _machine(monkeypatch, VOLUMES_UN_SEUL_DISQUE, VOLUMES_UN_SEUL_DISQUE[0])
    _super_admin(client, django_user_model)

    reponse = client.post(reverse(URL_PREPARER), {
        'peripherique': '/dev/sdz', 'etiquette': 'donnees'})

    assert reponse.status_code == 302
    assert _operations().count() == 0


# ─── Le nom proposé ───────────────────────────────────────────────────────

def test_le_nom_propose_evite_ceux_deja_pris(monkeypatch):
    """Deux volumes « donnees » ne peuvent pas coexister."""
    from apps.system_health.views import etiquette_proposee

    assert etiquette_proposee(_inventaire(False)) == 'donnees'
    assert etiquette_proposee(
        _inventaire(False, montages=['/mnt/orion-donnees'])) == 'donnees-2'
    assert etiquette_proposee(_inventaire(
        False,
        montages=['/mnt/orion-donnees', '/mnt/orion-donnees-2'])) == 'donnees-3'


def test_le_nom_propose_tient_sans_assistant(monkeypatch):
    """Il ne doit jamais lever : il sert à remplir une case."""
    from apps.system_health.views import etiquette_proposee

    monkeypatch.setattr(
        'apps.system_health.stockage_privilegie.est_disponible',
        lambda: False)

    assert etiquette_proposee() == 'donnees'
