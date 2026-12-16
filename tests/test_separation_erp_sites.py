# -*- coding: utf-8 -*-
"""Sépare l'accès à l'ERP des domaines des sites web.

CE QU'ON DÉFEND ICI

Une publication d'ingress remplace la configuration ENTIÈRE du tunnel.
Une erreur commise sur un site web peut donc emporter la règle par
laquelle l'ERP lui-même est joignable — et l'écran qui permettrait de la
réparer devient alors inaccessible : il ne reste que le tableau de bord
Cloudflare.

Deux gardes, et elles ne se recouvrent pas : la DISPARITION d'un hôte
était déjà contrôlée ; le DÉTOURNEMENT ne l'était pas. Un hôte qui reste
présent mais dont le service pointe ailleurs donne un ERP qui répond 502
sur sa propre adresse, ce qui ressemble à une panne de serveur.
"""
import pytest
from django.test import override_settings
from django.urls import reverse

from apps.websites.cloudflare_service import publier_ingress
from apps.websites.hote_de_l_erp import (est_l_hote_de_l_erp, hote_de_l_erp,
                                         nom_d_hote)


class CompteFactice:
    def __init__(self, account_id='cpt-1', api_token='jeton-de-test'):
        self.account_id = account_id
        self.api_token = api_token


class ReponseFactice:
    def __init__(self, charge, status_code=200):
        self._charge = charge
        self.status_code = status_code

    def json(self):
        return self._charge


#: La configuration réelle de l'exploitant, telle qu'il l'a fournie. Elle
#: porte le défaut qui rendait son site invisible : « siecle.shop » dirigé
#: vers le port 5173, celui du serveur de développement de Vite, alors que
#: l'ERP écoute sur 9000.
CONFIG_DE_L_EXPLOITANT = {
    'ingress': [
        {'hostname': 'login.elysiums.fr', 'service': 'http://127.0.0.1:9000'},
        {'hostname': 'orion.elysiums.fr', 'service': 'http://127.0.0.1:5172'},
        {'hostname': 'siecle.elysiums.fr', 'service': 'http://127.0.0.1:5173'},
        {'hostname': 'siecle.shop', 'service': 'http://localhost:5173'},
        {'hostname': 'lunea.elysiums.fr', 'service': 'http://127.0.0.1:5174'},
        {'hostname': 'ns.elysiums.fr', 'service': 'http://127.0.0.1:80'},
        {'service': 'http_status:404'},
    ],
}


@pytest.fixture
def compte():
    return CompteFactice()


@pytest.fixture
def reseau(monkeypatch):
    """Intercepte requests.get / requests.put ; aucun appel ne sort."""
    import requests

    journal = {'get': [], 'put': []}
    etat = {'config': CONFIG_DE_L_EXPLOITANT}

    def faux_get(url, **kwargs):
        journal['get'].append(url)
        return ReponseFactice({
            'success': True,
            'result': {'config': etat['config'], 'source': 'cloudflare'},
        })

    def faux_put(url, **kwargs):
        journal['put'].append({'url': url, 'kwargs': kwargs})
        return ReponseFactice({'success': True, 'result': {}})

    monkeypatch.setattr(requests, 'get', faux_get)
    monkeypatch.setattr(requests, 'put', faux_put)
    return {'journal': journal, 'etat': etat}


# ═══ 1. QUEL HÔTE EST CELUI DE L'ERP ════════════════════════════════════════

@override_settings(ORION_PUBLIC_LOGIN_URL='https://login.exemple.fr/login/')
def test_l_hote_est_tire_de_l_url_de_connexion():
    """Le réglage porte une URL, les règles d'ingress portent un hostname :
    comparer les deux formes ne donnerait jamais d'égalité."""
    assert hote_de_l_erp() == 'login.exemple.fr'
    assert est_l_hote_de_l_erp('login.exemple.fr') is True


@override_settings(ORION_PUBLIC_LOGIN_URL='https://login.exemple.fr/login/')
def test_les_variantes_du_meme_nom_sont_reconnues():
    """« LOGIN.Exemple.fr », « login.exemple.fr. » et le nom avec un port
    désignent le même hôte. Les traiter comme trois noms différents ferait
    passer une règle protégée pour une règle ordinaire."""
    for variante in ('LOGIN.Exemple.fr', 'login.exemple.fr.',
                     'login.exemple.fr:443', 'https://login.exemple.fr'):
        assert est_l_hote_de_l_erp(variante) is True, variante


@override_settings(
    ORION_PUBLIC_LOGIN_URL='https://login.elysiums.fr/login/',
    CSRF_TRUSTED_ORIGINS=['https://login.elysiums.fr',
                          'https://siecle.elysiums.fr',
                          'https://lunea.elysiums.fr'],
    ALLOWED_HOSTS=['localhost', '127.0.0.1', 'login.elysiums.fr',
                   '.elysiums.fr'])
def test_les_domaines_des_sites_ne_sont_pas_l_erp():
    """LA DÉCISION DE CONCEPTION, ET C'EST TOUT LE PROPOS.

    Réunir ORION_PUBLIC_LOGIN_URL, CSRF_TRUSTED_ORIGINS et ALLOWED_HOSTS
    serait tentant. Mais le CSRF de l'exploitant contient « siecle » et
    « lunea », qui sont des SITES WEB : les réunir ferait suggérer de
    protéger les sites, c'est-à-dire exactement ce dont on veut séparer
    l'ERP. Protéger tous les hôtes revient d'ailleurs à n'en protéger
    aucun — la publication deviendrait impossible au lieu de prudente."""
    assert hote_de_l_erp() == 'login.elysiums.fr'
    assert est_l_hote_de_l_erp('siecle.elysiums.fr') is False
    assert est_l_hote_de_l_erp('lunea.elysiums.fr') is False
    assert est_l_hote_de_l_erp('siecle.shop') is False


def test_un_motif_generique_ne_designe_aucun_hote():
    """« .elysiums.fr » couvrirait TOUS les sites de l'exploitant."""
    assert nom_d_hote('.elysiums.fr') == ''
    assert nom_d_hote('*.elysiums.fr') == ''
    assert nom_d_hote('*') == ''


def test_une_adresse_locale_n_est_pas_un_hote_public():
    """Aucune règle d'ingress ne porte « localhost » comme nom d'hôte."""
    for local in ('localhost', '127.0.0.1', 'http://localhost:9000'):
        assert nom_d_hote(local) == '', local


@override_settings(ORION_PUBLIC_LOGIN_URL='')
def test_sans_reglage_le_repli_est_connu_et_non_vide():
    """Le réglage n'est défini dans AUCUN settings du dépôt — seul un repli
    écrit dans `apps/orion_website/context.py` existait. Rendre '' ici
    ferait silencieusement ne rien protéger du tout."""
    assert hote_de_l_erp() == 'login.elysiums.fr'


# ═══ 2. LA PUBLICATION REFUSE DE TOUCHER UNE RÈGLE PROTÉGÉE ═════════════════

def test_un_detournement_de_la_regle_de_l_erp_est_refuse(compte, reseau):
    """LE CAS QUE L'ANCIEN CONTRÔLE NE VOYAIT PAS. L'hôte ne disparaît
    pas : il reste présent, mais son service pointe ailleurs. L'ERP répond
    alors 502 sur sa propre adresse, ce qui se lit comme une panne de
    serveur et non comme une publication malheureuse."""
    rapport = publier_ingress(
        compte, 'uuid-1',
        [{'hostname': 'login.elysiums.fr', 'service': 'http://localhost:5173'}],
        hotes_proteges=['login.elysiums.fr'])

    assert rapport['success'] is False
    assert 'protégée' in rapport['error']
    assert 'login.elysiums.fr' in rapport['error']
    # Et surtout : RIEN n'a été écrit.
    assert reseau['journal']['put'] == []


def test_une_variante_d_ecriture_protege_quand_meme(compte, reseau):
    """Un hostname saisi a la main porte souvent une majuscule, un point
    final ou un port. Sans forme comparable des deux cotes, la garde ne
    reconnait pas l'hote dans la configuration distante et laisse passer le
    detournement -- une protection qui ne protege rien, et qui a l'air
    active dans l'interface."""
    rapport = publier_ingress(
        compte, 'uuid-1',
        [{'hostname': 'login.elysiums.fr', 'service': 'http://localhost:5173'}],
        hotes_proteges=['LOGIN.Elysiums.fr.'])

    assert rapport['success'] is False
    assert 'protégée' in rapport['error']
    assert reseau['journal']['put'] == []


def test_la_publication_d_un_site_passe_sans_entrave(compte, reseau):
    """La garde ne doit pas tout bloquer : poser le bon service sur
    « siecle.shop » ne touche pas l'ERP et doit aboutir."""
    rapport = publier_ingress(
        compte, 'uuid-1',
        [{'hostname': 'siecle.shop', 'service': 'http://127.0.0.1:9000'}],
        hotes_proteges=['login.elysiums.fr'])

    assert rapport['success'] is True, rapport['error']
    assert len(reseau['journal']['put']) == 1


def test_une_regle_protegee_absente_ne_bloque_rien(compte, reseau):
    """Protégée mais pas encore chez Cloudflare : il n'y a rien à défendre,
    et refuser ici empêcherait justement de la poser."""
    rapport = publier_ingress(
        compte, 'uuid-1',
        [{'hostname': 'siecle.shop', 'service': 'http://127.0.0.1:9000'}],
        hotes_proteges=['pas-encore.elysiums.fr'])

    assert rapport['success'] is True, rapport['error']


def test_sans_hotes_proteges_le_comportement_est_inchange(compte, reseau):
    """La non-régression : les appels qui ne passent pas d'hôtes protégés
    (il en existe ailleurs dans le code) doivent continuer de fonctionner."""
    rapport = publier_ingress(
        compte, 'uuid-1',
        [{'hostname': 'login.elysiums.fr', 'service': 'http://localhost:5173'}])

    assert rapport['success'] is True, rapport['error']


def test_le_refus_nomme_le_service_avant_et_apres(compte, reseau):
    """Un refus qui ne dit pas CE QUI aurait changé oblige à comparer deux
    configurations à la main pour comprendre."""
    rapport = publier_ingress(
        compte, 'uuid-1',
        [{'hostname': 'login.elysiums.fr', 'service': 'http://localhost:5173'}],
        hotes_proteges=['login.elysiums.fr'])

    assert 'http://127.0.0.1:9000' in rapport['error']
    assert 'http://localhost:5173' in rapport['error']
    # Et la sortie de secours doit être nommée, sinon la garde devient un
    # mur : l'exploitant doit savoir qu'il peut décocher la protection.
    assert 'décochez' in rapport['error'].lower()


def test_la_garde_vaut_aussi_a_blanc(compte, reseau):
    """L'aperçu doit annoncer le refus. Un aperçu qui dit « tout va bien »
    puis une publication qui échoue serait pire que pas d'aperçu."""
    rapport = publier_ingress(
        compte, 'uuid-1',
        [{'hostname': 'login.elysiums.fr', 'service': 'http://localhost:5173'}],
        hotes_proteges=['login.elysiums.fr'], a_blanc=True)

    assert rapport['success'] is False


# ═══ 3. LES HÔTES PROTÉGÉS SONT LUS EN BASE ═════════════════════════════════

@pytest.fixture
def entreprise(db):
    from apps.core.models import Company
    return Company.objects.create(name='SIECLE Paris', slug='siecle-paris')


@pytest.fixture
def tunnel(entreprise):
    from apps.websites.models_domains import (CloudflareAccount,
                                              CloudflareTunnel)
    # « account_id » est indispensable : sans lui, lire_configuration refuse
    # AVANT d'arriver a la garde, et le test mesure alors tout autre chose.
    compte = CloudflareAccount.objects.create(
        company=entreprise, label='Compte', is_active=True,
        account_id='cpt-1', api_token='jeton-de-test-sans-valeur')
    return CloudflareTunnel.objects.create(
        company=entreprise, cloudflare_account=compte, name='orion',
        tunnel_id='aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee', is_active=True)


def test_la_publication_du_tunnel_transmet_les_hotes_proteges(tunnel, reseau):
    """Le drapeau est porté par la RÈGLE, et non déduit d'un réglage : c'est
    la décision prise depuis l'interface qui fait foi. Encore faut-il que
    la publication aille la lire."""
    from apps.websites.tunnel_service import publier_ingress_du_tunnel

    # Le service en base DIFFÈRE de celui lu chez Cloudflare (9000) : c'est
    # cette divergence qui constitue le détournement. Avec le même service
    # des deux côtés, la fusion ne change rien et il n'y a rien à refuser —
    # une publication sans effet n'est pas un danger.
    tunnel.ingress_rules.create(hostname='login.elysiums.fr',
                                service='http://localhost:5173',
                                order=1, is_active=True, protegee=True)
    tunnel.ingress_rules.create(hostname='siecle.shop',
                                service='http://127.0.0.1:9000',
                                order=2, is_active=True)

    rapport = publier_ingress_du_tunnel(tunnel)

    assert rapport['success'] is False
    assert 'protégée' in rapport['error']


def test_desactiver_une_regle_ne_retire_pas_son_hote(tunnel, reseau):
    """MESURÉ, ET CONTRE-INTUITIF. On pourrait craindre que décocher
    « actif » sur la règle de l'ERP la fasse disparaître de la
    configuration distante à la publication suivante, et contourne ainsi la
    protection. Ce n'est pas le cas : une règle inactive n'est simplement
    pas DEMANDÉE, et la fusion conserve alors l'entrée distante telle
    quelle. L'accès à l'ERP survit donc, et la publication aboutit.

    Deux gardes le confirment chacune à leur tour : celle des hôtes perdus
    refuserait une disparition, celle des règles protégées un
    détournement. Ici il n'y a ni l'un ni l'autre."""
    from apps.websites.tunnel_service import publier_ingress_du_tunnel

    tunnel.ingress_rules.create(hostname='login.elysiums.fr',
                                service='http://127.0.0.1:9000',
                                order=1, is_active=False, protegee=True)
    tunnel.ingress_rules.create(hostname='siecle.shop',
                                service='http://127.0.0.1:9000',
                                order=2, is_active=True)

    rapport = publier_ingress_du_tunnel(tunnel)

    assert rapport['success'] is True, rapport['error']
    envoye = reseau['journal']['put'][0]['kwargs']['json']['config']
    hotes = [e.get('hostname') for e in envoye['ingress'] if e.get('hostname')]
    assert 'login.elysiums.fr' in hotes


# ═══ 4. LE SERVICE D'UN SITE EST CELUI DE L'ERP ═════════════════════════════

@override_settings(ORION_PUBLIC_LOGIN_URL='https://login.elysiums.fr/login/')
def test_le_service_repris_est_celui_de_l_erp(tunnel):
    """LA CAUSE MESURÉE DU SITE INVISIBLE. Un site géré par Orion est servi
    PAR Orion : son nom d'hôte doit arriver là où Django écoute. La
    configuration de l'exploitant dirigeait « siecle.shop » vers le port
    5173, celui du serveur de développement de Vite — la requête
    n'atteignait jamais Django et le dossier livré ne pouvait pas être
    servi."""
    from apps.websites.propagation_dns import service_par_defaut

    tunnel.ingress_rules.create(hostname='login.elysiums.fr',
                                service='http://127.0.0.1:9000', order=1)
    # Trois règles vers 5173 : « le plus fréquent » désignerait Vite.
    for index, hote in enumerate(('a.elysiums.fr', 'b.elysiums.fr',
                                  'c.elysiums.fr'), start=2):
        tunnel.ingress_rules.create(hostname=hote,
                                    service='http://127.0.0.1:5173',
                                    order=index)

    service, raison = service_par_defaut(tunnel)

    assert service == 'http://127.0.0.1:9000', raison


@override_settings(ORION_PUBLIC_LOGIN_URL='https://login.elysiums.fr/login/')
def test_sans_regle_pour_l_erp_le_plus_frequent_reprend(tunnel):
    """Le repli doit rester : toutes les installations n'exposent pas l'ERP
    par ce tunnel."""
    from apps.websites.propagation_dns import service_par_defaut

    tunnel.ingress_rules.create(hostname='a.elysiums.fr',
                                service='http://127.0.0.1:9000', order=1)
    tunnel.ingress_rules.create(hostname='b.elysiums.fr',
                                service='http://127.0.0.1:9000', order=2)
    tunnel.ingress_rules.create(hostname='c.elysiums.fr',
                                service='http://127.0.0.1:5173', order=3)

    service, _ = service_par_defaut(tunnel)

    assert service == 'http://127.0.0.1:9000'


# ═══ 5. LE RATTRAPAGE DES RÈGLES DÉJÀ EN BASE ═══════════════════════════════

def _proteger():
    module = __import__(
        'apps.websites.migrations.0034_proteger_la_regle_de_l_erp',
        fromlist=['proteger'])
    return module.proteger


@override_settings(ORION_PUBLIC_LOGIN_URL='https://login.elysiums.fr/login/')
def test_la_migration_coche_la_regle_de_l_erp(tunnel):
    """AJOUTER LE CHAMP NE PROTÈGE RIEN. Les règles déjà en base — dont
    celle de l'ERP — sont nées avant la protection : sans rattrapage, la
    première publication reste capable d'emporter l'accès à l'ERP."""
    from django.apps import apps as registre

    erp = tunnel.ingress_rules.create(hostname='login.elysiums.fr',
                                      service='http://127.0.0.1:9000', order=1)
    site = tunnel.ingress_rules.create(hostname='siecle.shop',
                                       service='http://localhost:5173', order=2)

    _proteger()(registre, None)

    erp.refresh_from_db()
    site.refresh_from_db()
    assert erp.protegee is True
    # Et SURTOUT pas le site : séparer les deux est tout le propos.
    assert site.protegee is False


@override_settings(ORION_PUBLIC_LOGIN_URL='https://login.elysiums.fr/login/')
def test_la_migration_reconnait_les_variantes_d_ecriture(tunnel):
    """Un hostname saisi à la main porte souvent une majuscule, un point
    final ou un schéma. Comparer les chaînes brutes laisserait la règle de
    l'ERP sans protection, sans que rien ne le signale."""
    from django.apps import apps as registre

    regle = tunnel.ingress_rules.create(hostname='LOGIN.Elysiums.fr.',
                                        service='http://127.0.0.1:9000',
                                        order=1)

    _proteger()(registre, None)

    regle.refresh_from_db()
    assert regle.protegee is True


def test_un_reglage_generique_ou_local_ne_fait_rien_cocher(tunnel, settings):
    """Proteger un hote au hasard bloquerait des publications legitimes
    sans que personne comprenne pourquoi.

    DEUX FORMES A ECARTER, et il faut une regle qui CORRESPONDE a chacune
    pour que le test morde : un motif generique (« *.elysiums.fr »), et une
    adresse locale (« localhost »), qui n'est le nom d'hote public
    d'aucune regle d'ingress."""
    from django.apps import apps as registre

    motif = tunnel.ingress_rules.create(hostname='*.elysiums.fr',
                                        service='http://127.0.0.1:9000',
                                        order=1)
    local = tunnel.ingress_rules.create(hostname='localhost',
                                        service='http://127.0.0.1:9000',
                                        order=2)

    for reglage in ('https://*.elysiums.fr/', 'http://localhost:8000/login/'):
        settings.ORION_PUBLIC_LOGIN_URL = reglage
        _proteger()(registre, None)

    motif.refresh_from_db()
    local.refresh_from_db()
    assert motif.protegee is False
    assert local.protegee is False


# ═══ 6. LES DEUX ÉCRANS ═════════════════════════════════════════════════════

@pytest.fixture
def connecte(client, entreprise, django_user_model):
    personne = django_user_model.objects.create_user(
        username='patron-tunnel', password='motdepasse-jetable')
    personne.profile.companies.add(entreprise)
    personne.profile.current_company = entreprise
    personne.profile.save()
    client.force_login(personne)
    return client


def test_le_formulaire_de_regle_porte_la_case(connecte, tunnel):
    """Ce gabarit nomme ses champs un par un : un champ ajouté au
    formulaire sans être écrit dans le gabarit reste invisible, donc
    inaccessible à l'exploitant, qui n'a pas de terminal."""
    reponse = connecte.get(reverse('websites:ingress_create',
                                   args=[tunnel.pk]))

    page = reponse.content.decode('utf-8')
    assert 'name="protegee"' in page
    assert 'Règle protégée' in page


def test_la_liste_du_tunnel_signale_une_regle_protegee(connecte, tunnel):
    """La séparation doit se VOIR avant de lancer une publication qui
    remplace toute la configuration."""
    tunnel.ingress_rules.create(hostname='login.elysiums.fr',
                                service='http://127.0.0.1:9000',
                                order=1, protegee=True)

    reponse = connecte.get(reverse('websites:tunnel_detail',
                                   args=[tunnel.pk]))

    assert 'Protégée' in reponse.content.decode('utf-8')


def test_une_regle_ordinaire_ne_porte_pas_le_badge(connecte, tunnel):
    """La non-régression : un badge sur toutes les lignes ne distinguerait
    plus rien."""
    tunnel.ingress_rules.create(hostname='siecle.shop',
                                service='http://127.0.0.1:9000', order=1)

    reponse = connecte.get(reverse('websites:tunnel_detail',
                                   args=[tunnel.pk]))

    assert 'Protégée' not in reponse.content.decode('utf-8')
