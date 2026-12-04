# -*- coding: utf-8 -*-
"""Liaison par clé, et répartition de charge.

CE QUE CE FICHIER ÉPROUVE, ET POURQUOI DANS CET ORDRE.

Trois mécanismes de liaison superposés ont été remplacés par un seul :
convention de nommage, secret dans le `.env`, échange de clés WireGuard à la
main. Les sections suivent le geste de l'exploitant, parce que c'est là que
les défauts se logent — pas dans les fonctions prises une à une.

  1. L'identité locale. Elle NE PEUT PAS vivre en base, qui est répliquée.
  2. La clé de la grappe. Elle DOIT vivre en base, pour s'y répliquer.
  3. Le jeton. Une chaîne qu'on colle, dont la troncature doit se voir.
  4. La liaison. Symétrique en un aller-retour, ou refusée.
  5. La répartition. Qui sert le trafic, et pourquoi pas.
  6. Les écrans. Du code juste que rien n'appelle ne sert à rien.
"""

import json
import os

import pytest
from django.contrib.auth.models import User
from django.utils import timezone

from apps.core.models import Company
from apps.high_availability import identite, jeton, liaison, repartition
from apps.high_availability.models import (
    OrionHAClusterLock,
    OrionHANode,
    OrionHASettings,
)

pytestmark = pytest.mark.django_db


# ════════════════════════════════════════════════════════════════════════════
#  Fixtures
# ════════════════════════════════════════════════════════════════════════════

@pytest.fixture
def identite_isolee(settings, tmp_path):
    """Détourne le fichier d'identité vers un chemin propre à CE test.

    Nécessaire ici, là où le réglage de `testing.py` suffit ailleurs : ces
    tests RENOMMENT le serveur, et une identité partagée ferait dépendre
    chacun de l'ordre d'exécution — le défaut que conftest.py décrit pour
    SetupRequiredMiddleware.
    """
    settings.ORION_HA_IDENTITE_FICHIER = str(tmp_path / 'node.json')
    return settings


@pytest.fixture
def reglages(db):
    return OrionHASettings.get_solo()


@pytest.fixture
def entreprise(db):
    """SetupRequiredMiddleware renvoie toute requête vers /setup/ sans elle."""
    return Company.objects.create(name='Entreprise de test', slug='ent-liaison')


@pytest.fixture
def superuser(db):
    return User.objects.create_superuser(
        'patron-liaison', 'patron@liaison.test', 'tourbillon-de-sable-91',
    )


@pytest.fixture
def deux_serveurs(db, identite_isolee):
    """Ce serveur, actif, et un second relié en secours."""
    identite.renommer('orion-siege')
    identite.poser_rang(1)

    siege = OrionHANode.objects.create(
        node_id='orion-siege', name='Siège', role='primary', priority=1,
        status='active', is_current_active=True, is_enabled=True,
        base_url='https://siege.exemple.fr',
        role_trafic='lectures_ecritures', poids_repartition=30,
    )
    # LE BATTEMENT DE CŒUR EST POSÉ, ET CE N'EST PAS UN DÉTAIL DE FIXTURE.
    #
    # `is_stale` rend True quand `last_heartbeat_at` est vide, et la
    # répartition écarte du tour un serveur dont la surveillance n'a aucun
    # signe de vie. Sans cette date, la fixture décrirait une grappe où rien
    # n'a jamais répondu — et les tests de parts mesureraient le retrait
    # automatique, pas le calcul des poids.
    secours = OrionHANode.objects.create(
        node_id='orion-secours', name='Secours', role='secondary', priority=2,
        status='healthy', is_enabled=True, is_failover_target=True,
        base_url='https://secours.exemple.fr',
        role_trafic='lectures_ecritures', poids_repartition=10,
        last_heartbeat_at=timezone.now(),
    )
    return siege, secours


class _FausseReponse:
    def __init__(self, status_code=200, donnees=None):
        self.status_code = status_code
        self._donnees = donnees

    def json(self):
        if self._donnees is None:
            raise ValueError('pas du JSON')
        return self._donnees


# ════════════════════════════════════════════════════════════════════════════
#  1. L'identité locale — un fichier, jamais la base
# ════════════════════════════════════════════════════════════════════════════

def test_l_identite_est_creee_au_premier_acces(identite_isolee):
    """Rien à saisir, rien à poser à la main."""
    moi = identite.identite_locale()
    assert moi['node_id']
    assert os.path.exists(identite.chemin_du_fichier())


def test_l_identite_est_stable_entre_deux_appels(identite_isolee):
    premier = identite.identifiant_local()
    assert identite.identifiant_local() == premier


def test_l_identite_n_est_pas_en_base(identite_isolee, reglages):
    """LE POINT DE CONCEPTION QUI GOUVERNE TOUT LE MODULE.

    Les serveurs d'une grappe partagent une base RÉPLIQUÉE. Une colonne y
    contiendrait le même identifiant partout : les deux serveurs se
    croiraient simultanément actifs ou simultanément passifs, et
    `HAActiveNodeWriteProtectionMiddleware` ne saurait plus lequel a la main
    — sans que rien ne le signale.
    """
    champs = {c.name for c in OrionHASettings._meta.get_fields()}
    assert 'node_id' not in champs
    assert 'identifiant_local' not in champs


def test_l_identite_n_est_pas_dans_media(identite_isolee, settings):
    """`media/` est recopié d'un serveur à l'autre par la synchronisation.

    Y poser l'identité la propagerait à tous les serveurs, c'est-à-dire
    exactement le défaut que le fichier local existe pour éviter.
    """
    settings.ORION_HA_IDENTITE_FICHIER = ''
    chemin = os.path.abspath(identite.chemin_du_fichier())
    media = os.path.abspath(str(settings.MEDIA_ROOT))
    assert not chemin.startswith(media + os.sep)


def test_l_identifiant_du_env_est_repris_tel_quel(identite_isolee):
    """REPRISE CONSERVATRICE, ET C'EST LE POINT DÉLICAT.

    Un serveur en production porte un identifiant que le verrou de grappe
    connaît déjà. Lui en engendrer un neuf au premier déploiement de cette
    version lui ferait refuser TOUTES ses écritures, par la protection
    anti-divergence, sans qu'aucun écran ne dise pourquoi.

    La valeur par défaut, « orion-primary », est reprise elle aussi : c'est
    précisément celle que porte la première machine installée.
    """
    identite_isolee.ORION_NODE_ID = 'orion-primary'
    assert identite.identifiant_local() == 'orion-primary'
    assert identite.identite_locale()['origine'] == 'environnement'


def test_sans_env_un_identifiant_est_tire_au_sort(identite_isolee):
    identite_isolee.ORION_NODE_ID = ''
    moi = identite.identite_locale()
    assert moi['node_id'].startswith('orion-')
    assert moi['origine'] == 'engendree'
    # Assez long pour qu'une collision entre installations soit hors de portée.
    assert len(moi['node_id']) >= 20


def test_deux_installations_neuves_ne_partagent_pas_d_identifiant(
    identite_isolee, tmp_path,
):
    """« orion-primary » était le défaut de TOUTES les installations neuves.

    Deux serveurs ainsi nommés : l'un des deux refuse toutes les écritures,
    et rien ne dit lequel ni pourquoi.
    """
    identite_isolee.ORION_NODE_ID = ''

    identite_isolee.ORION_HA_IDENTITE_FICHIER = str(tmp_path / 'a.json')
    premier = identite.identifiant_local()

    identite_isolee.ORION_HA_IDENTITE_FICHIER = str(tmp_path / 'b.json')
    second = identite.identifiant_local()

    assert premier != second


def test_un_fichier_illisible_est_remplace_sans_lever(identite_isolee):
    """L'identité est consultée par le middleware à CHAQUE écriture.

    Une exception y arrêterait l'ERP entier. Un fichier corrompu est donc
    remplacé — ce qui se voit et se corrige — plutôt que de produire une pile
    d'appels sur la page d'accueil.
    """
    identite.identite_locale()
    with open(identite.chemin_du_fichier(), 'w', encoding='utf-8') as f:
        f.write('{ceci n est pas du json')

    moi = identite.identite_locale()
    assert moi['node_id']


def test_un_fichier_sans_identifiant_est_remplace(identite_isolee):
    identite.identite_locale()
    with open(identite.chemin_du_fichier(), 'w', encoding='utf-8') as f:
        json.dump({'rang': 3}, f)
    assert identite.identite_locale()['node_id']


def test_on_peut_renommer_un_serveur_depuis_le_code(identite_isolee):
    """Répare la situation que l'ancien système rendait facile : un `.env`
    recopié, donc deux serveurs de même identifiant."""
    identite.renommer('orion-marseille')
    assert identite.identifiant_local() == 'orion-marseille'
    assert identite.identite_locale()['origine'] == 'saisie'


def test_un_nom_vide_est_refuse(identite_isolee):
    with pytest.raises(ValueError):
        identite.renommer('   ')


def test_le_rang_se_pose_et_se_relit(identite_isolee):
    identite.poser_rang(3)
    assert identite.rang_local() == 3


def test_un_rang_nul_est_refuse(identite_isolee):
    """Le rang 0 serait l'adresse du réseau lui-même côté WireGuard, et un
    rang de préséance commence à 1."""
    with pytest.raises(ValueError):
        identite.poser_rang(0)


# ════════════════════════════════════════════════════════════════════════════
#  2. La clé de la grappe — en base, pour s'y répliquer
# ════════════════════════════════════════════════════════════════════════════

def test_la_cle_n_est_jamais_laissee_vide(db):
    """« CHANGE_ME » faisait paraître le module réglé alors qu'il refusait
    chaque appel, et aucun écran ne nommait cet état."""
    assert OrionHASettings.get_solo().cle_grappe


def test_la_cle_engendree_est_solide(db):
    cle = OrionHASettings.engendrer_cle()
    assert len(cle) >= 40
    assert cle != OrionHASettings.engendrer_cle()


def test_la_cle_n_est_pas_chiffree_et_c_est_delibere(reglages):
    """La chiffrer supposerait `ORION_SECRET_ENCRYPTION_KEY` dans le `.env`.

    C'est-à-dire exactement la dépendance qu'on vient de supprimer, déplacée
    d'un cran — et cette clé vaut `''` par défaut, si bien qu'une
    installation sans elle verrait la haute disponibilité cesser de
    fonctionner entièrement.
    """
    reglages.poser_cle('une-cle-lisible')
    reglages.refresh_from_db()
    assert reglages.cle_grappe == 'une-cle-lisible'


def test_poser_la_cle_date_la_pose(reglages):
    reglages.poser_cle('neuve')
    assert reglages.cle_grappe_posee_le is not None


# ════════════════════════════════════════════════════════════════════════════
#  3. Le jeton — une chaîne, et une troncature qui se voit
# ════════════════════════════════════════════════════════════════════════════

def test_le_jeton_fait_l_aller_retour():
    j = jeton.fabriquer_jeton('https://s2.exemple.fr', 'orion-abc', 'cle-xyz')
    assert jeton.lire_jeton(j) == {
        'adresse': 'https://s2.exemple.fr',
        'node_id': 'orion-abc',
        'cle': 'cle-xyz',
    }


def test_un_jeton_replie_est_accepte():
    """Un jeton collé depuis un courriel ou un terminal arrive replié.

    Le refuser pour un motif de mise en forme serait gratuit.
    """
    j = jeton.fabriquer_jeton('https://s2.exemple.fr', 'orion-abc', 'cle-xyz')
    replie = j[:20] + '\n  ' + j[20:40] + ' \n' + j[40:]
    assert jeton.lire_jeton(replie)['node_id'] == 'orion-abc'


def test_un_jeton_tronque_est_refuse():
    """Une troncature est bien refusée — MAIS PAS PAR L'EMPREINTE.

    Ce test portait d'abord un commentaire attribuant son succès à l'empreinte
    de contrôle. Mesure faite, en retirant du code la vérification
    d'empreinte : il passait quand même. Couper le corps casse l'encodage
    base64 ou le JSON, et c'est ce garde-fou-là qui répond — l'empreinte, ici,
    ne sert à rien. Ce qu'elle tient vraiment est mesuré par le test suivant.
    """
    j = jeton.fabriquer_jeton('https://s2.exemple.fr', 'orion-abc', 'cle-xyz')
    with pytest.raises(jeton.JetonInvalide, match='incomplet|illisible|tronqué'):
        jeton.lire_jeton(j[:-12] + j[-9:])


def test_un_jeton_altere_mais_parfaitement_lisible_est_refuse():
    """CE QUE L'EMPREINTE TIENT, ET QUE RIEN D'AUTRE NE TIENT.

    Un corps dont l'encodage est valide et dont le JSON se lit : ni base64 ni
    `json.loads` n'ont rien à objecter. Seule l'empreinte voit que le contenu
    n'est pas celui qui a été fabriqué. C'est le cas d'un caractère changé en
    route — un client de messagerie qui recompose, une recopie à la main — qui
    rend une clé plausible : acceptée par le formulaire, refusée par le serveur
    d'en face, dont le message accuse alors la machine distante.
    """
    bon = jeton.fabriquer_jeton('https://s2.exemple.fr', 'orion-abc', 'cle-xyz')
    autre = jeton.fabriquer_jeton('https://s2.exemple.fr', 'orion-abc', 'cle-xyZ')

    corps_altere = autre[len(jeton.PREFIXE):].rsplit('.', 1)[0]
    empreinte_du_bon = bon.rsplit('.', 1)[1]
    forge = jeton.PREFIXE + corps_altere + '.' + empreinte_du_bon

    # Le corps forgé est parfaitement lisible : la preuve, il se lit avec sa
    # propre empreinte.
    assert jeton.lire_jeton(autre)['cle'] == 'cle-xyZ'

    with pytest.raises(jeton.JetonInvalide, match='incomplet|altéré'):
        jeton.lire_jeton(forge)


def test_un_jeton_sans_empreinte_est_refuse():
    j = jeton.fabriquer_jeton('https://s2.exemple.fr', 'orion-abc', 'cle-xyz')
    with pytest.raises(jeton.JetonInvalide, match='tronqué'):
        jeton.lire_jeton(j.rsplit('.', 1)[0])


def test_une_adresse_collee_seule_est_nommee_comme_telle():
    """Le refus nomme SA cause, et renvoie vers la saisie détaillée.

    Un message unique pour toutes les formes d'échec renverrait l'exploitant
    à son presse-papiers sans rien lui apprendre.
    """
    with pytest.raises(jeton.JetonInvalide, match='saisie détaillée'):
        jeton.lire_jeton('https://serveur2.exemple.fr')


def test_un_jeton_vide_est_refuse():
    with pytest.raises(jeton.JetonInvalide, match='Aucun jeton'):
        jeton.lire_jeton('')


def test_fabriquer_sans_les_trois_valeurs_est_refuse():
    with pytest.raises(jeton.JetonInvalide):
        jeton.fabriquer_jeton('https://s2.exemple.fr', 'orion-abc', '')


def test_le_jeton_survit_aux_accents_et_aux_signes():
    """Les clés sont en base64url, mais un nom peut porter n'importe quoi."""
    j = jeton.fabriquer_jeton('https://siège.exemple.fr', 'orion-é+/=', 'a=b&c')
    assert jeton.lire_jeton(j)['node_id'] == 'orion-é+/='


# ════════════════════════════════════════════════════════════════════════════
#  4. La liaison — symétrique, ou refusée
# ════════════════════════════════════════════════════════════════════════════

def test_le_jeton_local_porte_les_trois_valeurs(deux_serveurs, reglages):
    j, defaut = liaison.jeton_local(reglages)
    assert defaut == ''
    lu = jeton.lire_jeton(j)
    assert lu['node_id'] == 'orion-siege'
    assert lu['adresse'] == 'https://siege.exemple.fr'
    assert lu['cle'] == reglages.cle_grappe


def test_sans_adresse_le_jeton_est_refuse_avec_son_motif(identite_isolee, reglages):
    """Un jeton sans adresse ne sert à rien : la page demande donc l'adresse
    avant d'en fabriquer un."""
    j, defaut = liaison.jeton_local(reglages)
    assert j == ''
    assert 'adresse' in defaut


def test_relier_son_propre_jeton_est_refuse(deux_serveurs, reglages):
    """L'erreur la plus naturelle : la page affiche le jeton juste au-dessus
    du champ où l'on colle celui de l'autre."""
    with pytest.raises(liaison.LiaisonRefusee, match='CE serveur'):
        liaison.enregistrer_pair({'node_id': 'orion-siege'})


def test_un_pair_relie_arrive_en_secours(identite_isolee, reglages):
    """RELIER N'EST PAS METTRE EN SERVICE, et les deux ne se décident pas au
    même moment.

    L'ancien système raccordait d'emblée en cible de bascule : un serveur à
    peine installé, dont la réplication n'avait pas rattrapé son retard,
    devenait éligible à prendre la main.
    """
    node, cree = liaison.enregistrer_pair({
        'node_id': 'orion-neuf', 'nom': 'Neuf',
        'adresse': 'serveur9.exemple.fr', 'rang': '9',
    })
    assert cree is True
    assert node.role_trafic == 'secours'
    assert node.is_failover_target is False
    assert node.allow_auto_failover is False
    assert node.is_current_active is False
    assert node.base_url == 'https://serveur9.exemple.fr'


def test_une_seconde_liaison_ne_defait_pas_les_decisions(deux_serveurs, reglages):
    """Le nom, le rang et les rôles choisis par l'exploitant sont conservés.

    Seules l'adresse et les clés viennent de la machine elle-même : elles ne
    peuvent pas se tromper, là où les autres sont des décisions.
    """
    _siege, secours = deux_serveurs
    secours.name = 'Secours Marseille'
    secours.role_trafic = 'lectures_seules'
    secours.is_failover_target = True
    secours.save()

    node, cree = liaison.enregistrer_pair({
        'node_id': 'orion-secours', 'nom': 'Un autre nom',
        'adresse': 'nouvelle.exemple.fr', 'rang': '7',
    })
    assert cree is False
    assert node.name == 'Secours Marseille'
    assert node.priority == 2
    assert node.role_trafic == 'lectures_seules'
    assert node.is_failover_target is True
    assert node.base_url == 'https://nouvelle.exemple.fr'


def test_un_rang_deja_pris_est_decale(deux_serveurs, reglages):
    """Deux serveurs installés depuis le même modèle annoncent tous les deux
    le rang 1. Les empiler là brouillerait l'ordre de préséance en silence."""
    node, _ = liaison.enregistrer_pair({
        'node_id': 'orion-troisieme', 'nom': 'Troisième',
        'adresse': 's3.exemple.fr', 'rang': '1',
    })
    assert node.priority == 3


def test_la_carte_locale_porte_l_identite_et_la_cle_wireguard(
    deux_serveurs, reglages, monkeypatch,
):
    monkeypatch.setattr(
        'apps.high_availability.mesh_service.cle_publique_locale',
        lambda: 'K' * 43 + '=',
    )
    carte = liaison.carte_locale(reglages)
    assert carte['node_id'] == 'orion-siege'
    assert carte['adresse'] == 'https://siege.exemple.fr'
    assert carte['rang'] == 1
    assert carte['cle_wireguard'] == 'K' * 43 + '='
    assert carte['endpoint_wireguard'] == 'siege.exemple.fr:51820'


def test_sans_cle_wireguard_il_n_y_a_pas_d_endpoint(deux_serveurs, reglages, monkeypatch):
    """Annoncer un endpoint sans clé ferait déclarer un pair que WireGuard
    refuse, en laissant l'interface arrêtée."""
    monkeypatch.setattr(
        'apps.high_availability.mesh_service.cle_publique_locale', lambda: '',
    )
    assert liaison.carte_locale(reglages)['endpoint_wireguard'] == ''


def test_un_echange_refuse_n_enregistre_rien(deux_serveurs, reglages, monkeypatch):
    """UNE LIAISON QUI NE VAUT QUE DANS UN SENS NE SE DÉCOUVRE QU'À LA BASCULE.

    Le principal joignait le secondaire, l'affichait « sain », mais le
    secondaire ne pouvait pas joindre le principal : pare-feu unilatéral,
    tunnel sortant seul, DNS interne partiel. Rien ne le signalait avant la
    bascule, où le nouveau serveur actif se découvrait incapable de
    surveiller l'ancien.
    """
    monkeypatch.setattr(
        'apps.high_availability.connection.diagnose_node_connection',
        lambda *a, **k: {
            'steps': [], 'payload': None, 'node_id': 'orion-neuf',
            'ok': True, 'identity_ok': True, 'url': 'https://s9.exemple.fr',
        },
    )
    monkeypatch.setattr(
        'apps.high_availability.liaison.diagnose_node_connection',
        lambda *a, **k: {
            'steps': [], 'payload': None, 'node_id': 'orion-neuf',
            'ok': True, 'identity_ok': True, 'url': 'https://s9.exemple.fr',
        },
    )
    monkeypatch.setattr(
        'apps.high_availability.liaison.echanger',
        lambda *a, **k: (None, 'Serveur distant injoignable.'),
    )

    compte = liaison.relier('s9.exemple.fr', 'orion-neuf', reglages.cle_grappe,
                            reglages)
    assert compte['ok'] is False
    assert 'dans un sens' in compte['detail']
    assert not OrionHANode.objects.filter(node_id='orion-neuf').exists()


def test_un_jeton_qui_ne_correspond_pas_a_l_adresse_est_refuse(
    deux_serveurs, reglages, monkeypatch,
):
    """Deux fiches pour une seule machine : ce que la protection en écriture
    ne sait pas démêler."""
    monkeypatch.setattr(
        'apps.high_availability.liaison.diagnose_node_connection',
        lambda *a, **k: {
            'steps': [], 'payload': None, 'node_id': 'orion-autre',
            'ok': True, 'identity_ok': True, 'url': 'https://s9.exemple.fr',
        },
    )
    compte = liaison.relier('s9.exemple.fr', 'orion-annonce',
                            reglages.cle_grappe, reglages)
    assert compte['ok'] is False
    assert 'orion-annonce' in compte['detail']
    assert 'orion-autre' in compte['detail']


def test_rejoindre_remet_la_cle_si_la_liaison_echoue(
    deux_serveurs, reglages, monkeypatch,
):
    """L'ORDRE DES DEUX ÉCRITURES EST LE POINT DÉLICAT.

    La clé est adoptée AVANT l'échange, puisque l'échange s'authentifie avec
    elle. Si l'échange échoue, une clé adoptée pour une grappe qu'on n'a pas
    réussi à joindre couperait ce serveur de celle à laquelle il appartenait
    — sans l'avoir relié à la nouvelle.
    """
    ancienne = reglages.cle_grappe
    monkeypatch.setattr(
        'apps.high_availability.liaison.diagnose_node_connection',
        lambda *a, **k: {
            'steps': [], 'payload': None, 'node_id': '',
            'ok': False, 'identity_ok': False, 'url': '',
        },
    )
    compte = liaison.rejoindre('s9.exemple.fr', 'orion-neuf', 'cle-etrangere',
                               reglages)
    assert compte['ok'] is False
    assert compte['cle_changee'] is False
    reglages.refresh_from_db()
    assert reglages.cle_grappe == ancienne
    assert 'remise comme elle était' in compte['detail']


def test_relier_sans_adresse_locale_est_refuse(identite_isolee, reglages):
    """UNE LIAISON À MOITIÉ AVEUGLE, QUI NE SE VOIT QU'À LA BASCULE.

    L'adresse de ce serveur part dans sa carte : c'est par elle que le
    distant le joindra. Sans elle, l'échange réussit, mais le distant
    enregistre une fiche sans adresse — nous le surveillons, il ne nous
    surveille pas. Exactement le défaut que l'échange symétrique existe pour
    fermer, reproduit par l'autre bout.
    """
    assert liaison.adresse_locale(reglages) == '', 'aucune fiche locale encore'

    compte = liaison.relier('s9.exemple.fr', 'orion-neuf',
                            reglages.cle_grappe, reglages)
    assert compte['ok'] is False
    assert 'adresse publique de CE serveur' in compte['detail']
    assert compte['diagnostic'] is None, "aucun appel réseau n'a été tenté"
    assert not OrionHANode.objects.filter(node_id='orion-neuf').exists()


def test_une_cle_de_gabarit_n_est_pas_adoptee(db, settings):
    """« CHANGE_ME_HA_SECRET » EST UN GABARIT, PAS UNE CLÉ.

    Le contrôle portait sur l'égalité exacte avec « CHANGE_ME », le défaut de
    `base.py`. Mais le gabarit livré, `.env.example`, porte
    « CHANGE_ME_HA_SECRET » — valeur différente, qu'une égalité stricte
    adopte comme une vraie clé. Deux appliances déployées depuis ce gabarit
    auraient alors partagé une clé publiquement connue, en se parlant
    parfaitement : rien ne l'aurait signalé.
    """
    settings.ORION_HA_SECRET = 'CHANGE_ME_HA_SECRET'
    OrionHASettings.objects.all().delete()
    cle = OrionHASettings.get_solo().cle_grappe
    assert 'CHANGE_ME' not in cle.upper()
    assert len(cle) >= 40


def test_rejoindre_sans_cle_est_refuse(deux_serveurs, reglages):
    with pytest.raises(liaison.LiaisonRefusee, match='clé'):
        liaison.rejoindre('s9.exemple.fr', 'orion-neuf', '', reglages)


def test_l_echec_du_reseau_prive_n_annule_pas_la_liaison(
    deux_serveurs, reglages, monkeypatch,
):
    """Deux serveurs d'un même réseau local n'ont aucun besoin de réseau
    privé, et WireGuard n'est pas forcément installé."""
    carte = {
        'node_id': 'orion-neuf', 'nom': 'Neuf',
        'adresse': 'https://s9.exemple.fr', 'rang': '9',
        'cle_wireguard': '', 'endpoint_wireguard': '',
    }
    monkeypatch.setattr(
        'apps.high_availability.liaison.diagnose_node_connection',
        lambda *a, **k: {
            'steps': [], 'payload': None, 'node_id': 'orion-neuf',
            'ok': True, 'identity_ok': True, 'url': 'https://s9.exemple.fr',
        },
    )
    monkeypatch.setattr(
        'apps.high_availability.liaison.echanger',
        lambda *a, **k: (carte, 'Cartes échangées.'),
    )

    compte = liaison.relier('s9.exemple.fr', 'orion-neuf', reglages.cle_grappe,
                            reglages)
    assert compte['ok'] is True
    assert compte['reseau_prive']['ok'] is False
    assert 'en clair' in compte['reseau_prive']['detail']
    assert OrionHANode.objects.filter(node_id='orion-neuf').exists()


def test_la_liaison_echange_les_cles_wireguard(deux_serveurs, reglages, monkeypatch):
    """CE QUI A SUPPRIMÉ n(n−1) COPIES À LA MAIN.

    Il fallait, sur chaque machine, afficher sa clé publique, la recopier sur
    l'autre, et recommencer dans l'autre sens — pour chaque paire.
    """
    poses = []
    monkeypatch.setattr(
        'apps.high_availability.mesh_service.cle_publique_locale',
        lambda: 'L' * 43 + '=',
    )
    monkeypatch.setattr(
        'apps.high_availability.mesh_service.ajouter_pair',
        lambda rang, cle, endpoint='': (poses.append((rang, cle, endpoint)),
                                        (True, 'pair posé'))[1],
    )
    monkeypatch.setattr(
        'apps.high_availability.liaison.diagnose_node_connection',
        lambda *a, **k: {
            'steps': [], 'payload': None, 'node_id': 'orion-neuf',
            'ok': True, 'identity_ok': True, 'url': 'https://s9.exemple.fr',
        },
    )
    monkeypatch.setattr(
        'apps.high_availability.liaison.echanger',
        lambda *a, **k: ({
            'node_id': 'orion-neuf', 'nom': 'Neuf',
            'adresse': 'https://s9.exemple.fr', 'rang': '9',
            'cle_wireguard': 'D' * 43 + '=',
            'endpoint_wireguard': 's9.exemple.fr:51820',
        }, 'Cartes échangées.'),
    )

    compte = liaison.relier('s9.exemple.fr', 'orion-neuf', reglages.cle_grappe,
                            reglages)
    assert compte['ok'] is True
    assert compte['reseau_prive']['ok'] is True
    assert poses == [(9, 'D' * 43 + '=', 's9.exemple.fr:51820')]
    node = OrionHANode.objects.get(node_id='orion-neuf')
    assert node.cle_wireguard == 'D' * 43 + '='


def test_echanger_nomme_une_cle_refusee(deux_serveurs, reglages, monkeypatch):
    monkeypatch.setattr(
        'apps.high_availability.liaison.requests.post',
        lambda *a, **k: _FausseReponse(403),
    )
    carte, detail = liaison.echanger('s9.exemple.fr', 'mauvaise', reglages)
    assert carte is None
    assert 'refuse cette clé' in detail


def test_echanger_distingue_une_version_anterieure(deux_serveurs, reglages, monkeypatch):
    """Un serveur qui n'expose pas ce point d'entrée n'est pas injoignable :
    il est trop ancien, et le remède est de le mettre à jour."""
    monkeypatch.setattr(
        'apps.high_availability.liaison.requests.post',
        lambda *a, **k: _FausseReponse(404),
    )
    carte, detail = liaison.echanger('s9.exemple.fr', reglages.cle_grappe, reglages)
    assert carte is None
    assert 'version' in detail


def test_echanger_refuse_une_reponse_sans_identifiant(deux_serveurs, reglages, monkeypatch):
    monkeypatch.setattr(
        'apps.high_availability.liaison.requests.post',
        lambda *a, **k: _FausseReponse(200, {'detail': 'rien'}),
    )
    carte, detail = liaison.echanger('s9.exemple.fr', reglages.cle_grappe, reglages)
    assert carte is None
    assert 'identifiant' in detail


# ── Le point d'entrée /ha/liaison/ ──────────────────────────────────────────

def test_le_point_d_entree_exige_la_cle(client, deux_serveurs):
    assert client.post('/ha/liaison/').status_code == 403


def test_le_point_d_entree_repond_avant_l_assistant(client, deux_serveurs):
    """UN SERVEUR NEUF N'A PAS D'ENTREPRISE EN BASE, ET C'EST LE CAS NORMAL.

    C'est tout l'intérêt d'un serveur de secours : on l'allume, on colle le
    jeton, la réplication lui apporte la base — Company comprise. Or
    `SetupRequiredMiddleware` redirige tout vers /setup/ tant qu'aucune
    entreprise n'existe. Sa liste d'exemptions nommait `/ha/join-check/`,
    chemin supprimé : le POST de liaison recevait donc un 302 vers /setup/,
    que l'autre bout lit comme « point d'entrée absent ».

    Le cache de l'intergiciel est une variable de module ; ce test le remet à
    zéro lui-même, sinon il ne mesurerait que l'ordre d'exécution de la suite.
    """
    from apps.core import middleware

    middleware._setup_complete_cache = None
    try:
        reponse = client.post('/ha/liaison/')
    finally:
        middleware._setup_complete_cache = None

    assert reponse.status_code == 403, (
        "la cle doit etre reclamee, et non une redirection vers l'assistant"
    )


def test_le_point_d_entree_refuse_un_get(client, deux_serveurs, reglages):
    reponse = client.get('/ha/liaison/',
                         HTTP_X_ORION_HA_SECRET=reglages.cle_grappe)
    assert reponse.status_code == 405


def test_le_point_d_entree_enregistre_et_repond_sa_carte(
    client, deux_serveurs, reglages, monkeypatch,
):
    """UN SEUL ALLER-RETOUR RELIE LES DEUX SERVEURS.

    C'est ce qui remplace trois choses d'un coup : la validation réciproque
    séparée, l'obligation de refaire le raccordement depuis la seconde
    machine, et l'échange manuel des clés WireGuard.
    """
    monkeypatch.setattr(
        'apps.high_availability.mesh_service.cle_publique_locale',
        lambda: 'L' * 43 + '=',
    )
    monkeypatch.setattr(
        'apps.high_availability.mesh_service.ajouter_pair',
        lambda *a, **k: (True, 'posé'),
    )

    reponse = client.post(
        '/ha/liaison/',
        {
            'node_id': 'orion-visiteur', 'nom': 'Visiteur',
            'adresse': 'https://visiteur.exemple.fr', 'rang': '5',
            'cle_wireguard': 'V' * 43 + '=',
            'endpoint_wireguard': 'visiteur.exemple.fr:51820',
        },
        HTTP_X_ORION_HA_SECRET=reglages.cle_grappe,
    )
    assert reponse.status_code == 200
    donnees = reponse.json()

    # Il a enregistré l'appelant…
    assert donnees['pair_enregistre'] is True
    node = OrionHANode.objects.get(node_id='orion-visiteur')
    assert node.cle_wireguard == 'V' * 43 + '='
    # …et rendu sa propre carte.
    assert donnees['node_id'] == 'orion-siege'
    assert donnees['cle_wireguard'] == 'L' * 43 + '='


def test_le_point_d_entree_refuse_notre_propre_identifiant(
    client, deux_serveurs, reglages,
):
    reponse = client.post(
        '/ha/liaison/', {'node_id': 'orion-siege'},
        HTTP_X_ORION_HA_SECRET=reglages.cle_grappe,
    )
    assert reponse.status_code == 200
    assert reponse.json()['pair_enregistre'] is False


def test_le_point_d_entree_est_exempte_de_la_protection_en_ecriture():
    """LA LIAISON EST UN POST QUI ÉCRIT, adressé à un serveur qui n'est PAS
    l'actif — c'est même la définition d'un serveur qu'on relie.

    Sans exemption, un secondaire refusait la liaison qu'on tentait
    d'établir avec lui, et le message parlait d'écriture refusée là où il
    s'agissait d'une adhésion.
    """
    from apps.high_availability.middleware import (
        HAActiveNodeWriteProtectionMiddleware,
    )
    assert '/ha/liaison/' in HAActiveNodeWriteProtectionMiddleware.SAFE_PATHS


# ════════════════════════════════════════════════════════════════════════════
#  5. La répartition de charge
# ════════════════════════════════════════════════════════════════════════════

def test_les_parts_suivent_les_poids(deux_serveurs, reglages):
    tableau = repartition.membres_de_la_rotation(reglages)
    parts = {l['node'].node_id: round(l['part'], 1) for l in tableau['retenus']}
    assert parts == {'orion-siege': 75.0, 'orion-secours': 25.0}


def test_les_parts_sont_calculees_sur_les_seuls_retenus(deux_serveurs, reglages):
    """La part d'un serveur dépend de qui sert RÉELLEMENT à côté de lui, pas
    de qui existe."""
    OrionHANode.objects.create(
        node_id='orion-dormant', name='Dormant', role='secondary', priority=3,
        status='healthy', is_enabled=True, base_url='https://d.exemple.fr',
        role_trafic='hors_rotation', poids_repartition=90,
    )
    tableau = repartition.membres_de_la_rotation(reglages)
    parts = {l['node'].node_id: round(l['part'], 1) for l in tableau['retenus']}
    assert parts == {'orion-siege': 75.0, 'orion-secours': 25.0}


def test_le_tourniquet_ignore_les_poids_et_le_dit(deux_serveurs, reglages):
    """UN MENSONGE D'INTERFACE QUI COÛTE UNE DEMI-JOURNÉE.

    Afficher des parts pondérées alors que la règle choisie ignore les poids
    laisse régler des poids sans effet, sans rien pour s'en apercevoir.
    """
    reglages.repartition_strategie = 'tourniquet'
    reglages.save()
    tableau = repartition.membres_de_la_rotation(reglages)
    assert tableau['poids_appliques'] is False
    assert {round(l['part'], 1) for l in tableau['retenus']} == {50.0}


def test_le_tableau_rend_TOUS_les_serveurs_avec_leur_motif(deux_serveurs, reglages):
    """Un tableau qui n'afficherait que les membres laisserait sans réponse
    la seule question qu'on se pose en le consultant : pourquoi tel serveur
    n'y est pas."""
    _siege, secours = deux_serveurs
    secours.role_trafic = 'hors_rotation'
    secours.save()

    tableau = repartition.membres_de_la_rotation(reglages)
    assert len(tableau['lignes']) == 2
    ecarte = [l for l in tableau['lignes'] if not l['dans_la_rotation']][0]
    assert 'Hors rotation' in ecarte['motif']
    assert ecarte['poids'] == 0


def test_la_sante_prime_sur_la_volonte(deux_serveurs, reglages):
    """Sans ce retrait, une part CONNUE de vos visiteurs reçoit des erreurs
    — la panne la plus pénible à diagnostiquer, puisque l'ERP fonctionne,
    mais pour deux visiteurs sur trois."""
    _siege, secours = deux_serveurs
    secours.status = 'down'
    secours.save()

    tableau = repartition.membres_de_la_rotation(reglages)
    ecarte = [l for l in tableau['lignes'] if l['node'].node_id == 'orion-secours'][0]
    assert ecarte['dans_la_rotation'] is False
    assert 'surveillance' in ecarte['motif']


def test_CE_serveur_n_est_jamais_ecarte_pour_absence_de_battement(
    deux_serveurs, reglages,
):
    """IL N'EN A PAS, ET IL N'EN AURA JAMAIS.

    Rien ne sonde une machine depuis elle-même : `last_heartbeat_at` reste
    vide sur sa propre fiche, et `is_stale` rend donc True. Sans exemption,
    le serveur qui sert la page qu'on est en train de lire se retire de sa
    propre rotation — et sur une installation à un seul serveur, la rotation
    devient vide pour la seule machine dont on sait avec certitude qu'elle
    fonctionne, puisqu'elle vient de répondre.
    """
    siege, _secours = deux_serveurs
    assert siege.last_heartbeat_at is None
    assert siege.is_stale is True, 'la fixture reproduit bien le cas'

    tableau = repartition.membres_de_la_rotation(reglages)
    retenu = [l for l in tableau['lignes'] if l['est_ce_serveur']][0]
    assert retenu['dans_la_rotation'] is True, retenu['motif']


def test_un_serveur_distant_muet_est_bien_ecarte(deux_serveurs, reglages):
    """L'exemption ne vaut QUE pour ce serveur-ci : un distant sans signe de
    vie doit toujours quitter le tour."""
    _siege, secours = deux_serveurs
    secours.last_heartbeat_at = None
    secours.save()

    tableau = repartition.membres_de_la_rotation(reglages)
    ecarte = [l for l in tableau['lignes'] if l['node'].node_id == 'orion-secours'][0]
    assert ecarte['dans_la_rotation'] is False
    assert 'signe de vie' in ecarte['motif']


def test_le_retrait_automatique_peut_etre_desactive(deux_serveurs, reglages):
    reglages.repartition_retrait_auto = False
    reglages.save()
    _siege, secours = deux_serveurs
    secours.status = 'down'
    secours.save()

    tableau = repartition.membres_de_la_rotation(reglages)
    retenus = {l['node'].node_id for l in tableau['retenus']}
    assert 'orion-secours' in retenus


def test_un_avertissement_est_porte_quand_le_retrait_est_desactive(
    deux_serveurs, reglages,
):
    reglages.repartition_active = True
    reglages.repartition_nginx_active = True
    reglages.repartition_retrait_auto = False
    reglages.save()
    avis = ' '.join(repartition.avertissements(reglages))
    assert 'recevra des erreurs' in avis


def test_un_avertissement_nomme_le_cas_du_serveur_decide_mais_tombe(
    deux_serveurs, reglages,
):
    """La volonté et la santé restent DEUX questions séparées, et le motif
    dit laquelle écarte le serveur. Les confondre produisait des tableaux où
    l'on ne savait pas si un serveur était absent parce qu'on l'avait voulu
    ou parce qu'il était tombé."""
    _siege, secours = deux_serveurs
    secours.role_trafic = 'hors_rotation'
    secours.status = 'down'
    secours.save()

    tableau = repartition.membres_de_la_rotation(reglages)
    ecarte = [l for l in tableau['lignes'] if l['node'].node_id == 'orion-secours'][0]
    # Ce qu'on a DÉCIDÉ passe avant ce que la machine impose : on n'attendait
    # pas ce serveur, il n'y a donc pas à le signaler en panne.
    assert 'Hors rotation' in ecarte['motif']
    assert 'surveillance' not in ecarte['motif']


def test_un_poids_nul_equivaut_a_etre_hors_rotation(deux_serveurs, reglages):
    _siege, secours = deux_serveurs
    secours.poids_repartition = 0
    secours.save()
    tableau = repartition.membres_de_la_rotation(reglages)
    ecarte = [l for l in tableau['lignes'] if l['node'].node_id == 'orion-secours'][0]
    assert ecarte['dans_la_rotation'] is False
    assert 'Poids nul' in ecarte['motif']


def test_un_serveur_sans_adresse_ne_peut_pas_entrer_au_tour(deux_serveurs, reglages):
    _siege, secours = deux_serveurs
    secours.base_url = ''
    secours.save()
    tableau = repartition.membres_de_la_rotation(reglages)
    ecarte = [l for l in tableau['lignes'] if l['node'].node_id == 'orion-secours'][0]
    assert 'Aucune adresse' in ecarte['motif']


def test_un_serveur_neuf_ne_recoit_pas_de_trafic_par_defaut(identite_isolee, reglages):
    """« secours » est le défaut du modèle, et c'est voulu : un serveur qu'on
    relie ne doit rien recevoir avant qu'on le décide."""
    node = OrionHANode.objects.create(
        node_id='orion-neuf', name='Neuf', base_url='https://n.exemple.fr',
    )
    assert node.role_trafic == 'secours'
    assert node.sert_du_trafic is False


# ── Les avertissements de réglage ───────────────────────────────────────────

def test_a_l_arret_les_reglages_sont_dits_sans_effet(deux_serveurs, reglages):
    avis = repartition.avertissements(reglages)
    assert any("l'arrêt" in a for a in avis)


def test_des_poids_sans_nginx_sont_signales_comme_sans_effet(deux_serveurs, reglages):
    """LE DNS NE SAIT PAS EXPRIMER DE POIDS.

    Régler 60/30/10 et n'activer que le DNS donne des parts égales. Sans cet
    avertissement, l'écran affiche des poids qui ne s'appliquent pas.
    """
    reglages.repartition_active = True
    reglages.repartition_dns_active = True
    reglages.repartition_dns_nom = 'app.exemple.fr'
    reglages.repartition_nginx_active = False
    reglages.save()

    avis = ' '.join(repartition.avertissements(reglages))
    assert 'parts ÉGALES' in avis


def test_aucun_levier_actif_est_signale(deux_serveurs, reglages):
    reglages.repartition_active = True
    reglages.save()
    avis = ' '.join(repartition.avertissements(reglages))
    assert 'aucun levier' in avis


def test_un_seul_serveur_au_tour_est_signale(deux_serveurs, reglages):
    _siege, secours = deux_serveurs
    secours.role_trafic = 'secours'
    secours.save()
    reglages.repartition_active = True
    reglages.repartition_nginx_active = True
    reglages.save()
    avis = ' '.join(repartition.avertissements(reglages))
    assert 'rien à répartir' in avis


def test_tout_en_lectures_seules_est_signale(deux_serveurs, reglages):
    """Aucun formulaire ne pourrait être enregistré."""
    for node in OrionHANode.objects.all():
        node.role_trafic = 'lectures_seules'
        node.save()
    reglages.repartition_active = True
    reglages.repartition_nginx_active = True
    reglages.save()
    avis = ' '.join(repartition.avertissements(reglages))
    assert 'lectures seules' in avis


def test_la_session_partagee_est_rappelee(deux_serveurs, reglages):
    """Les visiteurs changent de serveur d'une requête à l'autre : sans
    session commune, ils sont déconnectés au hasard."""
    reglages.repartition_active = True
    reglages.repartition_nginx_active = True
    reglages.save()
    avis = ' '.join(repartition.avertissements(reglages))
    assert 'session' in avis


# ── Le bloc nginx ───────────────────────────────────────────────────────────

def test_le_bloc_nginx_porte_les_poids(deux_serveurs, reglages):
    bloc = repartition.config_nginx(reglages)
    assert 'upstream orion_repartition {' in bloc
    assert 'server siege.exemple.fr:9000 weight=30' in bloc
    assert 'server secours.exemple.fr:9000 weight=10' in bloc


def test_le_tourniquet_n_ecrit_pas_de_poids(deux_serveurs, reglages):
    reglages.repartition_strategie = 'tourniquet'
    reglages.save()
    bloc = repartition.config_nginx(reglages)
    assert 'weight=' not in bloc


def test_la_regle_choisie_devient_une_directive(deux_serveurs, reglages):
    reglages.repartition_strategie = 'ip_collante'
    reglages.save()
    assert 'ip_hash;' in repartition.config_nginx(reglages)

    reglages.repartition_strategie = 'moindre_charge'
    reglages.save()
    assert 'least_conn;' in repartition.config_nginx(reglages)


def test_les_lectures_seules_sont_dans_un_amont_separe(deux_serveurs, reglages):
    """UN POST QUI Y ARRIVERAIT SERAIT REFUSÉ PAR LA PROTECTION EN ÉCRITURE.

    Un panier perdu, un devis non enregistré. nginx ne peut pas deviner
    quelles routes écrivent : l'amont est donc déclaré à part, commenté, et
    c'est l'exploitant qui le branche s'il sait.
    """
    _siege, secours = deux_serveurs
    secours.role_trafic = 'lectures_seules'
    secours.save()

    bloc = repartition.config_nginx(reglages)
    assert 'upstream orion_repartition_lecture {' in bloc
    principal = bloc[:bloc.index('upstream orion_repartition_lecture')]
    assert 'secours.exemple.fr' not in principal


def test_un_amont_vide_ne_renvoie_pas_dans_le_vide(deux_serveurs, reglages):
    """Un bloc « upstream » sans serveur est refusé par nginx. Le repli sur
    127.0.0.1 garde une configuration valide, et le bandeau d'avertissement
    dit ce qui manque."""
    for node in OrionHANode.objects.all():
        node.role_trafic = 'hors_rotation'
        node.save()
    bloc = repartition.config_nginx(reglages)
    assert 'server 127.0.0.1:9000;' in bloc
    assert 'AUCUN serveur' in bloc


def test_poser_nginx_sans_l_avoir_active_est_refuse(deux_serveurs, reglages):
    ok, detail = repartition.appliquer_nginx(reglages)
    assert ok is False
    assert "n'est pas activée" in detail


def test_poser_nginx_sans_serveur_est_refuse(deux_serveurs, reglages):
    """Poser ce bloc renverrait tous les visiteurs vers une impasse."""
    reglages.repartition_nginx_active = True
    reglages.save()
    for node in OrionHANode.objects.all():
        node.role_trafic = 'hors_rotation'
        node.save()

    ok, detail = repartition.appliquer_nginx(reglages)
    assert ok is False
    assert 'impasse' in detail


def test_poser_nginx_passe_la_config_par_l_entree_standard(
    deux_serveurs, reglages, monkeypatch,
):
    """JAMAIS EN ARGUMENT DE LIGNE DE COMMANDE.

    Un bloc nginx tient sur des dizaines de lignes : en argument, il
    apparaîtrait dans la table des processus — visible de tout utilisateur de
    la machine — et buterait sur la longueur maximale d'une commande.
    """
    vus = {}

    def faux_executer(*arguments, delai=None, script='', entree=None):
        vus['arguments'] = arguments
        vus['script'] = script
        vus['entree'] = entree
        return True, 'posé'

    monkeypatch.setattr(
        'apps.high_availability.mesh_service._executer', faux_executer,
    )
    reglages.repartition_nginx_active = True
    reglages.save()

    ok, _detail = repartition.appliquer_nginx(reglages)
    assert ok is True
    assert vus['script'] == 'orion-repartition.sh'
    assert vus['arguments'] == ('apply',)
    assert 'upstream orion_repartition' in vus['entree']


# ── La rotation DNS ─────────────────────────────────────────────────────────

def test_le_plan_dns_ne_retient_que_les_serveurs_inscriptibles(deux_serveurs, reglages):
    """LE DNS NE DISTINGUE PAS UNE LECTURE D'UNE ÉCRITURE.

    Un serveur en lecture seule y recevrait des POST, et les refuserait.
    """
    _siege, secours = deux_serveurs
    secours.role_trafic = 'lectures_seules'
    secours.save()
    reglages.repartition_dns_nom = 'app.exemple.fr'
    reglages.save()

    plan = repartition.plan_dns(reglages)
    assert plan['hotes'] == ['siege.exemple.fr']
    assert any(e['hote'] == 'secours.exemple.fr' for e in plan['ecartes'])


def test_publier_le_dns_sans_l_avoir_active_est_refuse(deux_serveurs, reglages):
    resultat = repartition.appliquer_dns(reglages)
    assert resultat['ok'] is False
    assert "n'est pas activée" in resultat['detail']


def test_publier_une_rotation_vide_est_refuse(deux_serveurs, reglages):
    """SUPPRIMER LE DERNIER ENREGISTREMENT REND LE SITE INJOIGNABLE.

    Y compris la page qui permettrait de réparer. Le refus est donc dans le
    code, et pas seulement dans un avertissement d'écran.
    """
    reglages.repartition_dns_active = True
    reglages.repartition_dns_nom = 'app.exemple.fr'
    reglages.save()
    for node in OrionHANode.objects.all():
        node.role_trafic = 'hors_rotation'
        node.save()

    resultat = repartition.appliquer_dns(reglages)
    assert resultat['ok'] is False
    assert 'injoignable' in resultat['detail']
    assert resultat['retires'] == []


class _FauxCloudflare:
    """Client Cloudflare en mémoire, pour éprouver la rotation sans réseau."""

    def __init__(self, enregistrements=()):
        self.enregistrements = list(enregistrements)
        self.crees = []
        self.supprimes = []
        self._suivant = 100

    def get_zone(self, zone_id):
        return {'id': zone_id, 'name': 'exemple.fr'}

    def list_zones(self, name=None):
        return [{'id': 'zone-1', 'name': 'exemple.fr'}]

    def list_dns_records(self, zone_id, name=None, record_type=None):
        return [dict(r) for r in self.enregistrements if r['name'] == name]

    def create_dns_record(self, zone_id, record_type, name, content,
                          proxied=True, ttl=1):
        self._suivant += 1
        enreg = {'id': f'r{self._suivant}', 'type': record_type,
                 'name': name, 'content': content}
        self.enregistrements.append(enreg)
        self.crees.append(content)
        return enreg

    def delete_dns_record(self, zone_id, record_id):
        self.supprimes.append(record_id)
        self.enregistrements = [
            r for r in self.enregistrements if r['id'] != record_id
        ]
        return {'id': record_id}


@pytest.fixture
def dns_branche(deux_serveurs, reglages, monkeypatch):
    def brancher(enregistrements=()):
        faux = _FauxCloudflare(enregistrements)
        monkeypatch.setattr(
            'apps.domain_diagnostics.cloudflare.CloudflareClient',
            lambda *a, **k: faux,
        )
        return faux

    reglages.repartition_dns_active = True
    reglages.repartition_dns_nom = 'app.exemple.fr'
    reglages.cloudflare_zone_id = 'zone-1'
    reglages.save()
    return brancher


def test_la_publication_ajoute_les_serveurs_manquants(dns_branche, reglages):
    faux = dns_branche()
    resultat = repartition.appliquer_dns(reglages)
    assert resultat['ok'] is True
    assert sorted(faux.crees) == ['secours.exemple.fr', 'siege.exemple.fr']


def test_la_publication_retire_un_serveur_sorti_du_tour(dns_branche, reglages):
    faux = dns_branche([
        {'id': 'r1', 'type': 'CNAME', 'name': 'app.exemple.fr',
         'content': 'siege.exemple.fr'},
        {'id': 'r2', 'type': 'CNAME', 'name': 'app.exemple.fr',
         'content': 'ancien.exemple.fr'},
    ])
    resultat = repartition.appliquer_dns(reglages)
    assert resultat['ok'] is True
    assert resultat['retires'] == ['ancien.exemple.fr']
    assert faux.supprimes == ['r2']
    assert resultat['inchanges'] == ['siege.exemple.fr']


def test_la_publication_ajoute_avant_de_retirer(dns_branche, reglages):
    """L'ORDRE N'EST PAS INDIFFÉRENT.

    Retirer avant d'ajouter laisse, le temps de quelques appels réseau, un
    nom qui ne résout vers rien. Dans ce sens-là, il résout toujours vers au
    moins un serveur valide.
    """
    ordre = []
    faux = dns_branche([
        {'id': 'r2', 'type': 'CNAME', 'name': 'app.exemple.fr',
         'content': 'ancien.exemple.fr'},
    ])
    creer, supprimer = faux.create_dns_record, faux.delete_dns_record
    faux.create_dns_record = lambda *a, **k: (ordre.append('ajout'),
                                              creer(*a, **k))[1]
    faux.delete_dns_record = lambda *a, **k: (ordre.append('retrait'),
                                              supprimer(*a, **k))[1]

    repartition.appliquer_dns(reglages)
    assert ordre.index('ajout') < ordre.index('retrait')


def test_la_publication_ne_touche_pas_aux_autres_types(dns_branche, reglages):
    """NE SUPPRIME QUE CE QU'ELLE A VOCATION À GÉRER.

    Un nettoyage plus large effacerait des enregistrements posés à la main
    pour d'autres usages — irréparable sans sauvegarde de zone.
    """
    faux = dns_branche([
        {'id': 'txt-1', 'type': 'TXT', 'name': 'app.exemple.fr',
         'content': 'v=spf1 -all'},
        {'id': 'mx-1', 'type': 'MX', 'name': 'app.exemple.fr',
         'content': 'mail.exemple.fr'},
    ])
    resultat = repartition.appliquer_dns(reglages)
    assert faux.supprimes == []
    assert len(resultat['autres']) == 2
    assert "d'un autre type" in resultat['detail']


def test_la_publication_est_idempotente(dns_branche, reglages):
    dns_branche()
    repartition.appliquer_dns(reglages)
    second = repartition.appliquer_dns(reglages)
    assert second['ajoutes'] == []
    assert second['retires'] == []
    assert sorted(second['inchanges']) == ['secours.exemple.fr',
                                           'siege.exemple.fr']


def test_le_constat_n_ecrit_rien(dns_branche, reglages):
    faux = dns_branche()
    resultat = repartition.appliquer_dns(reglages, executer=False)
    assert resultat['constat'] is True
    assert faux.crees == []
    assert sorted(resultat['ajoutes']) == ['secours.exemple.fr',
                                           'siege.exemple.fr']


def test_une_etiquette_seule_sans_zone_est_refusee(dns_branche, reglages):
    dns_branche()
    reglages.repartition_dns_nom = 'app'
    reglages.cloudflare_zone_id = ''
    reglages.save()
    resultat = repartition.appliquer_dns(reglages)
    assert resultat['ok'] is False
    assert 'étiquette seule' in resultat['detail']


def test_une_etiquette_seule_est_completee_par_la_zone(dns_branche, reglages):
    faux = dns_branche()
    reglages.repartition_dns_nom = 'app'
    reglages.save()
    repartition.appliquer_dns(reglages)
    assert all(r['name'] == 'app.exemple.fr' for r in faux.enregistrements)


# ── Les serveurs de secours ─────────────────────────────────────────────────

def test_l_ordre_de_reprise_est_rendu_avec_ses_motifs(deux_serveurs, reglages):
    ordre = repartition.serveurs_de_secours(reglages)
    par_id = {e['node'].node_id: e for e in ordre}
    assert par_id['orion-siege']['reason'] == 'Serveur actif'
    assert par_id['orion-secours']['eligible'] is True


def test_un_serveur_charge_mais_non_promu_se_voit(deux_serveurs, reglages):
    """LA CONTRADICTION QUE DEUX ÉCRANS SÉPARÉS RENDAIENT INVISIBLE.

    Un serveur qui encaisse une part du trafic et qu'on n'a pas autorisé à
    prendre la main laisse, à sa chute, cette part sans destination.
    """
    _siege, secours = deux_serveurs
    secours.is_failover_target = False
    secours.save()

    tableau = repartition.membres_de_la_rotation(reglages)
    charge = [l for l in tableau['retenus'] if l['node'].node_id == 'orion-secours']
    assert charge, 'il sert du trafic'

    ordre = {e['node'].node_id: e for e in repartition.serveurs_de_secours(reglages)}
    assert ordre['orion-secours']['eligible'] is False
    assert 'recevoir la main' in ordre['orion-secours']['reason']


# ════════════════════════════════════════════════════════════════════════════
#  6. Les écrans — du code juste que rien n'appelle ne sert à rien
# ════════════════════════════════════════════════════════════════════════════

def test_la_page_de_liaison_est_accessible(client, superuser, entreprise, deux_serveurs):
    client.force_login(superuser)
    reponse = client.get('/orion-admin/ha/liaison/')
    assert reponse.status_code == 200
    contenu = reponse.content.decode()
    assert 'ORION1.' in contenu, 'le jeton doit être affiché, il est à copier'


def test_la_page_de_liaison_n_affiche_pas_la_cle_entiere(
    client, superuser, entreprise, deux_serveurs, reglages,
):
    """Un écran qu'on partage, qu'on photographie ou qu'on projette.

    La clé entière n'y figure que DANS le jeton, qui est un bloc qu'on
    reconnaît comme un secret — pas une valeur posée au milieu d'un tableau.
    """
    client.force_login(superuser)
    contenu = client.get('/orion-admin/ha/liaison/').content.decode()
    assert reglages.cle_abregee in contenu
    # La clé n'apparaît qu'encodée dans le jeton, jamais en clair.
    assert f'<code>{reglages.cle_grappe}</code>' not in contenu


def test_la_page_de_liaison_cree_la_fiche_de_ce_serveur(
    client, superuser, entreprise, identite_isolee,
):
    """CE QUI REMPLACE `manage.py ha_seed`.

    Et le seul moyen d'avoir une adresse locale sans passer par un terminal.
    """
    client.force_login(superuser)
    assert OrionHANode.objects.count() == 0
    client.get('/orion-admin/ha/liaison/')
    assert OrionHANode.objects.filter(
        node_id=identite.identifiant_local()).exists()


def test_la_page_de_liaison_enregistre_l_adresse(
    client, superuser, entreprise, identite_isolee,
):
    client.force_login(superuser)
    client.post('/orion-admin/ha/liaison/', {
        'action': 'adresse', 'adresse': 'siege.exemple.fr', 'nom': 'Siège',
    })
    node = OrionHANode.objects.get(node_id=identite.identifiant_local())
    assert node.base_url == 'https://siege.exemple.fr'
    assert node.name == 'Siège'


def test_la_page_de_liaison_regenere_la_cle(
    client, superuser, entreprise, deux_serveurs, reglages,
):
    client.force_login(superuser)
    ancienne = reglages.cle_grappe
    client.post('/orion-admin/ha/liaison/', {'action': 'regenerer'})
    reglages.refresh_from_db()
    assert reglages.cle_grappe != ancienne


def test_tester_depuis_la_page_n_enregistre_rien(
    client, superuser, entreprise, deux_serveurs, reglages, monkeypatch,
):
    monkeypatch.setattr(
        'apps.high_availability.views.diagnose_node_connection',
        lambda *a, **k: {
            'steps': [{'name': 'Joignabilité', 'ok': True, 'detail': 'ok',
                       'remedy': ''}],
            'payload': None, 'node_id': 'orion-neuf', 'ok': True,
            'identity_ok': True, 'url': 'https://s9.exemple.fr',
        },
    )
    client.force_login(superuser)
    avant = OrionHANode.objects.count()
    reponse = client.post('/orion-admin/ha/liaison/', {
        'action': 'tester', 'adresse': 's9.exemple.fr',
        'cle': reglages.cle_grappe,
    })
    assert reponse.status_code == 200
    assert OrionHANode.objects.count() == avant


def test_un_jeton_tronque_colle_dans_la_page_est_nomme(
    client, superuser, entreprise, deux_serveurs, reglages,
):
    """L'erreur est portée par le champ « jeton », là où l'exploitant
    regarde, et non par le formulaire entier."""
    client.force_login(superuser)
    j = jeton.fabriquer_jeton('https://s9.exemple.fr', 'orion-neuf', 'cle')
    reponse = client.post('/orion-admin/ha/liaison/', {
        'action': 'relier', 'jeton': j[:-12] + j[-9:],
    })
    assert reponse.status_code == 200
    assert reponse.context['form'].errors.get('jeton')


def test_la_page_de_repartition_est_accessible(
    client, superuser, entreprise, deux_serveurs,
):
    client.force_login(superuser)
    reponse = client.get('/orion-admin/ha/repartition/')
    assert reponse.status_code == 200
    contenu = reponse.content.decode()
    assert 'upstream orion_repartition' in contenu, (
        'le bloc nginx doit être relu avant d\'être posé'
    )


def test_la_page_de_repartition_enregistre_un_poids(
    client, superuser, entreprise, deux_serveurs,
):
    _siege, secours = deux_serveurs
    client.force_login(superuser)
    client.post('/orion-admin/ha/repartition/', {
        'action': 'serveur', 'node_pk': secours.pk,
        'role_trafic': 'lectures_ecritures', 'poids_repartition': '40',
        'priority': '2',
    })
    secours.refresh_from_db()
    assert secours.poids_repartition == 40


def test_la_page_de_repartition_refuse_un_poids_nul_contradictoire(
    client, superuser, entreprise, deux_serveurs,
):
    """Un poids nul écarte le serveur du tour alors que son rôle l'y
    inscrit : les deux réglages se contrediraient en silence."""
    _siege, secours = deux_serveurs
    client.force_login(superuser)
    reponse = client.post('/orion-admin/ha/repartition/', {
        'action': 'serveur', 'node_pk': secours.pk,
        'role_trafic': 'lectures_ecritures', 'poids_repartition': '0',
        'priority': '2',
    }, follow=True)
    secours.refresh_from_db()
    assert secours.poids_repartition == 10
    messages = [str(m) for m in reponse.context['messages']]
    assert any('Hors rotation' in m for m in messages)


def test_la_repartition_dns_sans_nom_est_refusee_a_l_enregistrement(
    client, superuser, entreprise, deux_serveurs,
):
    """Bloquant, et non un simple avertissement : une case cochée qui ne fait
    rien est précisément le réglage qu'on croit en service."""
    client.force_login(superuser)
    reponse = client.post('/orion-admin/ha/repartition/', {
        'action': 'enregistrer', 'repartition_active': 'on',
        'repartition_strategie': 'poids', 'repartition_dns_active': 'on',
        'repartition_dns_nom': '', 'repartition_nginx_port': '9000',
        'failback_policy': 'manual', 'failback_min_stable_seconds': '300',
    })
    assert reponse.status_code == 200
    assert reponse.context['form'].errors.get('repartition_dns_nom')


def test_les_pages_exigent_le_super_admin(client, entreprise, db):
    simple = User.objects.create_user('employe-liaison', 'e@l.test', 'mdp-91')
    client.force_login(simple)
    for url in ('/orion-admin/ha/liaison/', '/orion-admin/ha/repartition/'):
        assert client.get(url).status_code == 302, url


# ── Atteignabilité : le défaut que ce dépôt a déjà payé ────────────────────

def test_le_menu_mene_aux_deux_pages():
    """DU CODE JUSTE QUE RIEN N'APPELLE NE SERT À RIEN.

    Et « Relier serveurs » pointait sur la grappe par convention, supprimée :
    une entrée de menu vers une URL inexistante lève NoReverseMatch AU RENDU
    DU MENU, donc sur toutes les pages de l'ERP à la fois.
    """
    from apps.core.context_processors import NAV_MODULES

    cibles = set()
    for module in NAV_MODULES:
        for enfant in module.get('children', []):
            if enfant.get('url_name'):
                cibles.add(enfant['url_name'])

    assert 'high_availability:admin_liaison' in cibles
    assert 'high_availability:admin_repartition' in cibles
    assert 'high_availability:admin_cluster' not in cibles


def test_toutes_les_entrees_du_menu_se_resolvent():
    """Le contrôle qui aurait attrapé la régression décrite ci-dessus."""
    from django.urls import NoReverseMatch, reverse
    from apps.core.context_processors import NAV_MODULES

    echecs = []
    for module in NAV_MODULES:
        for cible in [module.get('url_name')] + [
            e.get('url_name') for e in module.get('children', [])
        ]:
            if not cible:
                continue
            try:
                reverse(cible)
            except NoReverseMatch:
                echecs.append(cible)
    assert echecs == [], f'entrées de menu sans URL : {echecs}'


def test_la_page_des_serveurs_mene_a_la_liaison(
    client, superuser, entreprise, deux_serveurs,
):
    client.force_login(superuser)
    contenu = client.get('/orion-admin/ha/nodes/').content.decode()
    assert '/orion-admin/ha/liaison/' in contenu
    assert '/orion-admin/ha/repartition/' in contenu
