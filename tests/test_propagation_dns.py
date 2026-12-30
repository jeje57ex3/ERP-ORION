# -*- coding: utf-8 -*-
"""Un domaine se propage jusqu'à Cloudflare depuis sa propre fiche.

CE QUI MANQUAIT, ET CE QUI NE MANQUAIT PAS

Orion savait écrire un CNAME chez Cloudflare. `tunnel_service.sync_tunnel_dns`
le fait très bien : elle cherche la bonne zone, pagine, nomme le jeton qui
manque de droits, détecte l'enregistrement A qui bloque un CNAME et refuse
de l'effacer sans qu'on le demande.

Mais elle prend une `TunnelIngressRule`, et n'avait qu'UN SEUL appelant :
un bouton dans l'écran de détail d'un tunnel, règle par règle. Côté
domaines, `domain_create` créait une ligne puis affichait « Configurez vos
DNS » — aucun appel réseau, aucun signal (il n'y a aucun `post_save` dans
l'app). Un domaine ajouté depuis l'écran des domaines ne déclenchait donc
jamais rien, quel que soit l'état du compte Cloudflare.

Les deux objets ne se connaissaient pas. C'est tout ce qui manquait.

CE QUE CES TESTS SURVEILLENT EN PRIORITÉ

1. QU'ON N'ÉCRIVE JAMAIS CHEZ CLOUDFLARE PAR ACCIDENT. Cette fonction
   touche au DNS de production : un GET déclenchable par un prefetch de
   navigateur, un tunnel choisi au hasard ou un port inventé coûteraient
   bien plus cher que le défaut qu'on corrige. Aucun test n'appelle le
   réseau — `sync_tunnel_dns` est remplacée.

2. QU'ON NE DEVINE RIEN. Plusieurs tunnels, aucun compte relié, aucune
   règle existante : chaque cas doit rendre une phrase qui dit quoi faire
   et dans quel écran, jamais un « échec » muet.
"""
from unittest.mock import patch

import pytest
from django.urls import reverse

pytestmark = pytest.mark.django_db


# ─── Le decor ────────────────────────────────────────────────────────────────

@pytest.fixture
def entreprise(db):
    from apps.core.models import Company
    return Company.objects.create(name='SIECLE Paris', slug='siecle-paris')


@pytest.fixture
def site(entreprise):
    from apps.websites.models import Website
    return Website.objects.create(
        company=entreprise, name='SIÈCLE Paris', slug='siecle-shop',
        dossier_statique='siecle-shop', is_active=True, is_published=True,
        status='published')


@pytest.fixture
def domaine(entreprise, site):
    from apps.websites.models import WebsiteDomain
    return WebsiteDomain.objects.create(
        company=entreprise, website=site, domain='siecle.shop',
        domain_type='root', target_type='shop', status='pending')


@pytest.fixture
def compte(entreprise):
    from apps.websites.models_domains import CloudflareAccount
    # « label » et non « name » : le modele n'a pas de champ name, et le
    # lui passer leve TypeError au decor -- toute la campagne tombe sans
    # qu'aucune assertion n'ait ete evaluee.
    return CloudflareAccount.objects.create(
        company=entreprise, label='Compte SIÈCLE', is_active=True,
        api_token='jeton-de-test-sans-valeur')


@pytest.fixture
def tunnel(entreprise, compte):
    from apps.websites.models_domains import CloudflareTunnel
    return CloudflareTunnel.objects.create(
        company=entreprise, cloudflare_account=compte, name='orion',
        tunnel_id='aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee', is_active=True)


@pytest.fixture
def regle_existante(tunnel):
    """Une regle deja posee : c'est d'elle que le service local est lu."""
    return tunnel.ingress_rules.create(
        hostname='erp.exemple.fr', service='http://localhost:9000',
        order=1, is_active=True)


@pytest.fixture
def connecte(client, entreprise, django_user_model):
    personne = django_user_model.objects.create_user(
        username='patron-dns', password='motdepasse-jetable')
    personne.profile.companies.add(entreprise)
    personne.profile.current_company = entreprise
    personne.profile.save()
    client.force_login(personne)
    return client


# ═══ 1. LE TUNNEL NE SE DEVINE PAS ══════════════════════════════════════════

def test_sans_tunnel_la_raison_nomme_l_ecran(entreprise):
    """Une phrase exploitable, jamais None silencieux : sans elle,
    l'exploitant lit « echec » et ne sait pas s'il manque un tunnel, un
    compte ou un jeton."""
    from apps.websites.propagation_dns import tunnel_pour_propager

    trouve, raison = tunnel_pour_propager(entreprise)

    assert trouve is None
    assert 'Tunnels' in raison


def test_un_tunnel_sans_compte_cloudflare_est_nomme(entreprise):
    """LE CAS QUE L'EXPLOITANT VIT SANS LE SAVOIR.

    « CloudflareTunnel.cloudflare_account » est nullable : un compte peut
    etre relie a Orion sans etre relie AU TUNNEL. Les deux manques se
    reparent dans deux ecrans differents, donc ils ne doivent pas rendre
    le meme message.
    """
    from apps.websites.models_domains import CloudflareTunnel
    from apps.websites.propagation_dns import tunnel_pour_propager

    CloudflareTunnel.objects.create(
        company=entreprise, name='orion', tunnel_id='x', is_active=True,
        cloudflare_account=None)

    trouve, raison = tunnel_pour_propager(entreprise)

    assert trouve is None
    assert 'orion' in raison
    assert 'Compte Cloudflare' in raison


def test_plusieurs_tunnels_ne_se_departagent_pas(entreprise, compte, tunnel):
    """EN CHOISIR UN AU HASARD POSERAIT LA ROUTE SUR LE MAUVAIS
    CONNECTEUR : le DNS serait correct et le nom repondrait « erreur
    1033 » -- ce qui ressemble exactement a un DNS absent."""
    from apps.websites.models_domains import CloudflareTunnel
    from apps.websites.propagation_dns import tunnel_pour_propager

    CloudflareTunnel.objects.create(
        company=entreprise, cloudflare_account=compte, name='secours',
        tunnel_id='y', is_active=True)

    trouve, raison = tunnel_pour_propager(entreprise)

    assert trouve is None
    assert 'orion' in raison and 'secours' in raison


def test_un_tunnel_inactif_n_est_pas_retenu(entreprise, tunnel):
    from apps.websites.propagation_dns import tunnel_pour_propager

    tunnel.is_active = False
    tunnel.save()

    assert tunnel_pour_propager(entreprise)[0] is None


def test_le_tunnel_d_une_autre_entreprise_n_est_jamais_pris(entreprise,
                                                            tunnel):
    """Le cloisonnement : propager depuis l'entreprise A ne doit pas
    poser une route sur le tunnel de l'entreprise B."""
    from apps.core.models import Company
    from apps.websites.propagation_dns import tunnel_pour_propager

    voisine = Company.objects.create(name='Voisine', slug='voisine')

    assert tunnel_pour_propager(voisine)[0] is None


def test_un_seul_tunnel_actif_est_retenu(entreprise, tunnel):
    from apps.websites.propagation_dns import tunnel_pour_propager

    trouve, raison = tunnel_pour_propager(entreprise)

    assert trouve == tunnel
    assert raison == ''


# ═══ 2. LE SERVICE LOCAL NE S'INVENTE PAS ═══════════════════════════════════

def test_sans_regle_existante_le_service_n_est_pas_devine(tunnel):
    """ÉCRIRE « http://localhost:8000 » PAR DEFAUT POSERAIT UNE REGLE QUI
    REPOND 502. Un 502 derriere un DNS correct se diagnostique bien plus
    mal qu'un nom qui ne resout pas : le nom repond, le certificat est
    bon, et seul le contenu est faux."""
    from apps.websites.propagation_dns import service_par_defaut

    service, raison = service_par_defaut(tunnel)

    assert service is None
    assert 'aucune règle' in raison


def test_le_service_est_lu_sur_les_regles_existantes(tunnel,
                                                     regle_existante):
    from apps.websites.propagation_dns import service_par_defaut

    assert service_par_defaut(tunnel)[0] == 'http://localhost:9000'


def test_une_regle_au_service_vide_ne_fournit_pas_de_service(tunnel):
    """Une regle d'ingress sans service est invalide pour cloudflared. La
    recopier sur une nouvelle regle poserait un nom qui resout, une route
    qui existe, et rien au bout : le pire des trois etats."""
    from apps.websites.propagation_dns import service_par_defaut

    tunnel.ingress_rules.create(hostname='vide.exemple.fr', service='',
                                order=1, is_active=True)
    tunnel.ingress_rules.create(hostname='blanc.exemple.fr', service='   ',
                                order=2, is_active=True)

    service, raison = service_par_defaut(tunnel)

    assert service is None
    assert 'aucune r\u00e8gle' in raison


def test_le_service_retenu_est_le_plus_frequent(tunnel, regle_existante):
    """LE PLUS FREQUENT, ET NON LE PREMIER : une installation a souvent
    une regle particuliere -- un service annexe, un port de test -- a cote
    de plusieurs regles qui pointent toutes vers l'ERP. Prendre le premier
    venu tomberait sur l'exception une fois sur deux."""
    tunnel.ingress_rules.create(hostname='a.exemple.fr',
                                service='http://localhost:9000', order=2)
    tunnel.ingress_rules.create(hostname='test.exemple.fr',
                                service='http://localhost:7777', order=0)

    from apps.websites.propagation_dns import service_par_defaut

    assert service_par_defaut(tunnel)[0] == 'http://localhost:9000'


# ═══ 3. LA PROPAGATION ELLE-MEME ════════════════════════════════════════════

def test_la_regle_est_posee_puis_le_dns_ecrit(domaine, tunnel,
                                              regle_existante):
    """L'ORDRE COMPTE. Un CNAME sans route donne « erreur 1033 » : un nom
    qui repond, mais pas le site -- bien plus difficile a diagnostiquer
    qu'un nom muet."""
    from apps.websites.propagation_dns import propager_le_domaine

    with patch('apps.websites.propagation_dns.sync_tunnel_dns',
               return_value=(True, 'CNAME créé.')) as synchro:
        succes, message = propager_le_domaine(domaine)

    assert succes is True
    assert message == 'CNAME créé.'

    posee = tunnel.ingress_rules.get(hostname='siecle.shop')
    assert posee.service == 'http://localhost:9000'
    assert posee.website_id == domaine.website_id
    assert posee.is_active is True
    # La regle est bien celle passee a la synchronisation, et non une
    # autre : sans cette verification, poser la route et synchroniser un
    # nom different passerait inapercu.
    assert synchro.call_args[0][0].pk == posee.pk


def test_une_regle_existante_est_reutilisee_et_non_dupliquee(domaine, tunnel,
                                                             regle_existante):
    """Deux regles pour le meme nom rendent l'ingress ambigu, et c'est la
    PREMIERE dans l'ordre qui gagne -- donc pas forcement celle qu'on
    vient de poser."""
    from apps.websites.propagation_dns import propager_le_domaine

    deja = tunnel.ingress_rules.create(
        hostname='siecle.shop', service='http://localhost:9000', order=5)

    with patch('apps.websites.propagation_dns.sync_tunnel_dns',
               return_value=(True, 'CNAME mis à jour.')):
        propager_le_domaine(domaine)

    assert tunnel.ingress_rules.filter(hostname='siecle.shop').count() == 1
    assert tunnel.ingress_rules.get(hostname='siecle.shop').pk == deja.pk


def test_la_nouvelle_regle_passe_apres_les_existantes(domaine, tunnel,
                                                      regle_existante):
    """L'ordre decide quelle route gagne quand deux motifs se recouvrent :
    passer devant detournerait un nom deja servi."""
    from apps.websites.propagation_dns import propager_le_domaine

    with patch('apps.websites.propagation_dns.sync_tunnel_dns',
               return_value=(True, 'ok')):
        propager_le_domaine(domaine)

    posee = tunnel.ingress_rules.get(hostname='siecle.shop')
    assert posee.order > regle_existante.order


def test_aucune_regle_n_est_posee_si_le_tunnel_manque(domaine, entreprise):
    """Poser la route avant de savoir qu'on ne pourra pas synchroniser
    laisserait une regle orpheline dans l'ingress."""
    from apps.websites.models_domains import TunnelIngressRule
    from apps.websites.propagation_dns import propager_le_domaine

    succes, message = propager_le_domaine(domaine)

    assert succes is False
    assert TunnelIngressRule.objects.count() == 0


def test_aucune_regle_n_est_posee_si_le_service_est_inconnu(domaine, tunnel):
    from apps.websites.models_domains import TunnelIngressRule
    from apps.websites.propagation_dns import propager_le_domaine

    succes, message = propager_le_domaine(domaine)

    assert succes is False
    assert TunnelIngressRule.objects.count() == 0


def test_le_nom_d_hote_est_normalise(domaine, tunnel, regle_existante):
    """L'en-tete et la saisie portent parfois une majuscule ou un point
    final. Une regle « SIECLE.shop. » ne correspondrait a aucun nom
    demande."""
    from apps.websites.propagation_dns import propager_le_domaine

    domaine.domain = 'SIECLE.shop.'
    domaine.save()

    with patch('apps.websites.propagation_dns.sync_tunnel_dns',
               return_value=(True, 'ok')):
        propager_le_domaine(domaine)

    assert tunnel.ingress_rules.filter(hostname='siecle.shop').exists()


def test_le_remplacement_est_transmis_tel_quel(domaine, tunnel,
                                               regle_existante):
    """« remplacer » SUPPRIME un enregistrement DNS. Le perdre en route
    ferait croire a un echec de conflit alors que l'exploitant a
    explicitement demande le remplacement."""
    from apps.websites.propagation_dns import propager_le_domaine

    with patch('apps.websites.propagation_dns.sync_tunnel_dns',
               return_value=(True, 'ok')) as synchro:
        propager_le_domaine(domaine, remplacer=True)

    assert synchro.call_args[1]['remplacer'] is True


def test_sans_demande_aucun_enregistrement_n_est_remplace(domaine, tunnel,
                                                          regle_existante):
    """LE SENS INVERSE COMPTE AUTANT. Un « remplacer » force a True
    effacerait l'enregistrement A a chaque clic ordinaire -- un A qui
    peut servir un courriel ou un hote historique sans rapport avec ce
    domaine. Le defaut doit etre de NE PAS detruire."""
    from apps.websites.propagation_dns import propager_le_domaine

    with patch('apps.websites.propagation_dns.sync_tunnel_dns',
               return_value=(True, 'ok')) as synchro:
        propager_le_domaine(domaine)

    assert synchro.call_args[1]['remplacer'] is False


def test_l_echec_est_consigne_au_journal_du_domaine(domaine, tunnel,
                                                    regle_existante):
    """Le journal du domaine est le seul endroit ou l'exploitant retrouve
    ce que Cloudflare a repondu une fois le bandeau disparu."""
    from apps.websites.models_domains import DomainConnectionLog
    from apps.websites.propagation_dns import propager_le_domaine

    with patch('apps.websites.propagation_dns.sync_tunnel_dns',
               return_value=(False, 'Cloudflare refuse : jeton invalide.')):
        propager_le_domaine(domaine)

    trace = DomainConnectionLog.objects.get(domain=domaine)
    assert trace.status == 'error'
    assert 'jeton invalide' in trace.message


def test_l_absence_de_tunnel_est_consignee_elle_aussi(domaine):
    """L'echec le plus frequent est celui-la, et c'est celui qui ne passe
    jamais par Cloudflare : s'il ne laisse rien au journal, l'exploitant
    qui rouvre l'ecran plus tard ne voit qu'un domaine inerte, sans trace
    de sa tentative ni de ce qui lui manquait."""
    from apps.websites.models_domains import DomainConnectionLog
    from apps.websites.propagation_dns import propager_le_domaine

    succes, message = propager_le_domaine(domaine)

    assert succes is False
    trace = DomainConnectionLog.objects.get(domain=domaine)
    assert trace.status == 'error'
    assert trace.action == 'dns_propagated'
    assert 'Tunnels' in trace.message


def test_l_action_du_journal_a_un_libelle(domaine, tunnel, regle_existante):
    """Un code absent de ACTION_CHOICES s'ecrit quand meme en base --
    Django ne valide pas au save() -- et `get_action_display()` rend alors
    le code brut dans le journal."""
    from apps.websites.models_domains import DomainConnectionLog
    from apps.websites.propagation_dns import propager_le_domaine

    with patch('apps.websites.propagation_dns.sync_tunnel_dns',
               return_value=(True, 'ok')):
        propager_le_domaine(domaine)

    trace = DomainConnectionLog.objects.get(domain=domaine)
    assert trace.get_action_display() != trace.action


def test_un_domaine_sans_nom_ne_propage_rien(domaine, tunnel,
                                             regle_existante):
    from apps.websites.propagation_dns import propager_le_domaine

    domaine.domain = '   '
    domaine.save()

    with patch('apps.websites.propagation_dns.sync_tunnel_dns') as synchro:
        succes, _ = propager_le_domaine(domaine)

    assert succes is False
    assert synchro.call_count == 0


# ═══ 4. LE BOUTON, ET CE QU'IL NE DOIT PAS ETRE ═════════════════════════════

def test_le_bouton_propage_depuis_la_fiche_du_domaine(connecte, domaine,
                                                      tunnel,
                                                      regle_existante):
    """LE TEST DE LA DEMANDE : propager sans quitter l'ecran du domaine."""
    with patch('apps.websites.propagation_dns.sync_tunnel_dns',
               return_value=(True, 'CNAME créé.')) as synchro:
        reponse = connecte.post(
            reverse('websites:domain_propagate_dns', args=[domaine.pk]))

    assert reponse.status_code == 302
    assert synchro.call_count == 1


def test_le_bouton_simple_ne_remplace_pas(connecte, domaine, tunnel,
                                          regle_existante):
    """Le premier bouton POSTE sans « remplacer ». Si la vue forcait le
    remplacement, les DEUX boutons effaceraient l'enregistrement A et la
    confirmation du second ne protegerait plus rien."""
    with patch('apps.websites.propagation_dns.sync_tunnel_dns',
               return_value=(True, 'CNAME pose.')) as synchro:
        connecte.post(reverse('websites:domain_propagate_dns',
                              args=[domaine.pk]))

    assert synchro.call_args[1]['remplacer'] is False


def test_le_second_bouton_transmet_le_remplacement(connecte, domaine, tunnel,
                                                   regle_existante):
    """Et reciproquement : le champ cache doit bien arriver jusqu'a
    Cloudflare, sans quoi le second bouton ne fait rien de plus que le
    premier et le conflit d'enregistrement A reste insoluble depuis
    l'interface."""
    with patch('apps.websites.propagation_dns.sync_tunnel_dns',
               return_value=(True, 'CNAME pose.')) as synchro:
        connecte.post(reverse('websites:domain_propagate_dns',
                              args=[domaine.pk]), {'remplacer': '1'})

    assert synchro.call_args[1]['remplacer'] is True


def test_la_propagation_refuse_le_GET(connecte, domaine, tunnel,
                                      regle_existante):
    """CETTE VUE ECRIT DANS LE DNS DE PRODUCTION. Une adresse joignable en
    GET serait declenchable par un lien, un prefetch de navigateur ou un
    robot d'indexation -- sans que personne n'ait rien demande."""
    with patch('apps.websites.propagation_dns.sync_tunnel_dns') as synchro:
        reponse = connecte.get(
            reverse('websites:domain_propagate_dns', args=[domaine.pk]))

    assert reponse.status_code == 405
    assert synchro.call_count == 0


def test_le_domaine_d_une_autre_entreprise_est_introuvable(connecte,
                                                           tunnel):
    """Propager le domaine d'une autre entreprise ecrirait dans SON DNS."""
    from apps.core.models import Company
    from apps.websites.models import WebsiteDomain

    voisine = Company.objects.create(name='Voisine', slug='voisine')
    etranger = WebsiteDomain.objects.create(
        company=voisine, domain='voisine.example', status='pending')

    with patch('apps.websites.propagation_dns.sync_tunnel_dns') as synchro:
        reponse = connecte.post(
            reverse('websites:domain_propagate_dns', args=[etranger.pk]))

    assert reponse.status_code == 404
    assert synchro.call_count == 0


def test_la_fiche_du_domaine_porte_les_deux_boutons(connecte, domaine):
    """Le second — « en remplaçant » — doit exister, mais separement : un
    seul bouton qui remplace d'office effacerait un enregistrement A sans
    qu'on l'ait demande."""
    reponse = connecte.get(reverse('websites:domain_detail',
                                   args=[domaine.pk]))

    page = reponse.content.decode('utf-8')
    adresse = reverse('websites:domain_propagate_dns', args=[domaine.pk])
    assert page.count('action="%s"' % adresse) == 2
    assert 'name="remplacer" value="1"' in page


def test_le_second_bouton_demande_confirmation(connecte, domaine):
    """Supprimer un enregistrement DNS peut couper un service sans
    rapport : un serveur de courriel, un hote historique."""
    reponse = connecte.get(reverse('websites:domain_detail',
                                   args=[domaine.pk]))

    assert 'confirm(' in reponse.content.decode('utf-8')


def test_une_traduction_a_apostrophe_ne_casse_pas_le_bouton(connecte, domaine):
    """LE LIBELLE EST TRADUIT, ET LE PORTUGAIS PORTE DES APOSTROPHES. Une
    apostrophe non echappee fermerait la chaine JavaScript du confirm() :
    le bouton deviendrait inerte -- un clic sans effet, sans message et
    sans trace au journal, donc indiscernable d'un Cloudflare muet.

    On instrumente gettext plutot que de deposer un catalogue : c'est la
    traduction REELLE du gabarit qu'on veut voir traverser escapejs."""
    def traduire(message, *a, **k):
        if 'AAAA' in message:
            return "Apagar o registo d'este nome?"
        return message

    # C'est « django.template.base.gettext_lazy » qui traduit un
    # {% trans "..." %} : Variable.resolve l'appelle quand translate est
    # vrai. Patcher le module i18n des templatetags ne change rien -- le
    # test passerait alors en prouvant uniquement que le francais n'a pas
    # d'apostrophe, ce qu'on savait deja.
    with patch('django.template.base.gettext_lazy', side_effect=traduire):
        reponse = connecte.get(reverse('websites:domain_detail',
                                       args=[domaine.pk]))

    import re

    page = reponse.content.decode('utf-8')
    attributs = [a for a in re.findall(r'onsubmit="([^"]*)"', page)
                 if 'Apagar' in a]
    assert len(attributs) == 1, attributs

    # L'INVARIANT EST LA, et non dans la forme de l'echappement : la chaine
    # JavaScript du confirm doit rester FERMEE. Deux quotes simples, pas
    # trois. Une apostrophe nue en ferait trois et le bouton ne ferait
    # plus rien du tout.
    assert attributs[0].count("'") == 2, attributs[0]
    assert "d'este" not in attributs[0]


# ═══ 5. L'ECRAN NE DIT PLUS QU'UN SITE EN FICHIERS EST VIDE ═════════════════

def test_l_ecran_des_pages_explique_un_site_livre_en_fichiers(connecte,
                                                              site):
    """LE SECOND POINT SIGNALE : « Orion me dit qu'il n'y a aucune page ».

    C'est exact, et c'est normal -- les pages sont dans le dossier. Mais
    l'ecran affichait « Creez votre premiere page web », ce qui laisse
    croire a une livraison ratee. Pire : une page creee la n'aurait AUCUN
    effet sur le site, puisque le middleware sert les fichiers.
    """
    reponse = connecte.get('%s?site=%s' % (
        reverse('websites:page_list'), site.pk))

    page = reponse.content.decode('utf-8')
    assert 'Site livré en fichiers' in page
    assert 'siecle-shop' in page
    assert 'Créez votre première page web' not in page


def test_un_site_ordinaire_garde_son_invitation(connecte, entreprise):
    """La non-regression : un site construit dans Orion et reellement vide
    doit toujours proposer de creer sa premiere page."""
    from apps.websites.models import Website

    ordinaire = Website.objects.create(
        company=entreprise, name='Vitrine', slug='vitrine')

    reponse = connecte.get('%s?site=%s' % (
        reverse('websites:page_list'), ordinaire.pk))

    page = reponse.content.decode('utf-8')
    assert 'Créez votre première page web' in page
    assert 'Site livré en fichiers' not in page


def test_la_fiche_du_site_ne_montre_pas_zero_page(connecte, site):
    """Un « 0 » sans explication se lit comme une panne."""
    reponse = connecte.get(reverse('websites:website_detail',
                                   args=[site.pk]))

    page = reponse.content.decode('utf-8')
    assert 'En fichiers' in page
    assert 'siecle-shop' in page


def test_un_site_en_fichiers_ne_montre_pas_la_boutique_vite(connecte, site):
    """LE SITE EN FICHIERS N'EST PAS SERVI PAR VITE. Le bloc « Boutique
    React (Vite) » pointe vers http://localhost:5173/, le serveur de
    developpement : depuis le navigateur de l'exploitant, cette adresse
    designe SA PROPRE machine, ou rien n'ecoute. L'afficher sur un site
    livre en fichiers promet une boutique qui ne repondra jamais.

    La migration du site SIECLE pose « site_type=ecommerce », donc la
    condition de ce bloc etait vraie : c'est bien ce site-la qui le
    montrait."""
    site.site_type = 'ecommerce'
    site.save(update_fields=['site_type'])

    reponse = connecte.get(reverse('websites:website_detail',
                                   args=[site.pk]))

    page = reponse.content.decode('utf-8')
    assert 'localhost:5173' not in page
    assert 'Boutique React' not in page


def test_une_boutique_react_garde_son_bloc(connecte, entreprise):
    """La non-regression : une vraie boutique React, elle, doit toujours
    afficher ses adresses -- sans quoi on aurait soigne le symptome en
    retirant le bloc pour tout le monde."""
    from apps.websites.models import Website

    boutique = Website.objects.create(
        company=entreprise, name='Boutique', slug='boutique-react',
        site_type='ecommerce')

    reponse = connecte.get(reverse('websites:website_detail',
                                   args=[boutique.pk]))

    assert 'localhost:5173' in reponse.content.decode('utf-8')


def test_un_site_ordinaire_garde_son_compte_de_pages(connecte, entreprise):
    """La non-regression de l'autre cote : annoncer « En fichiers » sur un
    site construit dans Orion cacherait son vrai nombre de pages, et donc
    une page perdue."""
    from apps.websites.models import Website

    ordinaire = Website.objects.create(
        company=entreprise, name='Vitrine', slug='vitrine-compte')

    reponse = connecte.get(reverse('websites:website_detail',
                                   args=[ordinaire.pk]))

    assert 'En fichiers' not in reponse.content.decode('utf-8')


# =============================================================================
# 7. LE REFUS NOMME UN BOUTON QUI EXISTE SUR L'ECRAN OU ON LE LIT
# =============================================================================
#
# Le defaut mesure : le refus disait « Employez "Remplacer" » quel que soit
# l'appelant. Ce libelle n'existe QUE sur l'ecran d'un tunnel. Depuis la
# fiche d'un domaine, le bouton porte « Propager en remplacant
# l'enregistrement A existant ». L'exploitant lisait donc une consigne
# precise designant un bouton introuvable sur sa page.


def test_le_refus_du_domaine_cite_le_bouton_de_son_ecran(domaine, tunnel,
                                                         regle_existante):
    """Vu depuis la fiche d'un domaine, bout en bout : le refus doit citer
    le bouton de CET ecran, et surtout pas celui de l'ecran du tunnel."""
    from apps.websites import tunnel_service
    from apps.websites.propagation_dns import propager_le_domaine

    def refuse(regle, remplacer=False, libelle_remplacement='Remplacer'):
        return False, f'Un A existe. Employez « {libelle_remplacement} ».'

    with patch('apps.websites.propagation_dns.sync_tunnel_dns', refuse):
        succes, message = propager_le_domaine(domaine)

    assert succes is False
    assert tunnel_service.LIBELLE_REMPLACER_DOMAINE in message


# =============================================================================
# 8. LE DNS N'EST QUE LA MOITIE DU CHEMIN
# =============================================================================
#
# LE DEFAUT MESURE, ET IL EXPLIQUE « AUCUNE PAGE »
#
# `propager_le_domaine` REUTILISE une regle deja posee pour ce nom d'hote --
# a raison : deux regles pour un meme nom rendent l'ingress ambigu. Mais
# elle ne regardait jamais VERS QUOI cette regle pointe.
#
# Le cas reel : « siecle.shop » existait deja, dirige vers
# « http://localhost:5173 », le serveur de developpement de Vite. Le CNAME
# pouvait donc etre ecrit parfaitement, le tunnel repondre, et la requete
# n'atteindre jamais Django -- un domaine joignable, et aucune page.
# L'exploitant lisait « Enregistrement DNS CNAME cree », croyait l'affaire
# close, et n'avait aucun moyen de relier ce succes au site reste blanc.
#
# ON AVERTIT, ON NE CORRIGE PAS : changer le service d'une regle existante
# est une decision, ce port desservant peut-etre autre chose.


@pytest.fixture
def regle_de_l_erp(tunnel):
    """LA REGLE QUI DESIGNE L'ERP, et son nom d'hote compte.

    « regle_existante » porte « erp.exemple.fr » : un nom qui RESSEMBLE a
    celui de l'ERP sans en etre un. `service_de_l_erp` ne le reconnait donc
    pas -- a raison -- et le decor le plus evident mesurait alors le
    silence, non l'avertissement. Le nom est lu sur `hote_de_l_erp()` et
    non ecrit en dur : le figer ici ferait tomber ce test sur une
    installation qui a configure un autre hote.
    """
    from apps.websites.hote_de_l_erp import hote_de_l_erp

    return tunnel.ingress_rules.create(
        hostname=hote_de_l_erp(), service='http://localhost:9000',
        order=1, is_active=True)


@pytest.fixture
def regle_vers_vite(tunnel, site):
    """LA CONFIGURATION REELLE DE L'EXPLOITANT, a l'identique."""
    return tunnel.ingress_rules.create(
        hostname='siecle.shop', service='http://localhost:5173',
        website=site, order=2, is_active=True)


def test_une_route_vers_vite_est_signalee_malgre_un_dns_reussi(
        domaine, tunnel, regle_de_l_erp, regle_vers_vite):
    """LE TEST CENTRAL DE CETTE SECTION. Le DNS reussit, et c'est
    precisement ce qui rend le silence dangereux : sans avertissement,
    l'ecran dit « cree » et le site reste blanc."""
    from apps.websites.propagation_dns import propager_le_domaine

    with patch('apps.websites.propagation_dns.sync_tunnel_dns',
               lambda *a, **k: (True, 'Enregistrement DNS CNAME cree.')):
        succes, message = propager_le_domaine(domaine)

    assert succes is True, "le DNS a reussi : l'avertissement n'est pas un echec"
    assert 'localhost:5173' in message, 'le service fautif doit etre nomme'
    assert 'http://localhost:9000' in message, (
        'le service attendu doit etre nomme, sans quoi on sait qu il faut '
        'corriger mais pas vers quoi')
    assert 'aucune page' in message


def test_une_route_vers_vite_est_signalee_aussi_quand_le_dns_echoue(
        domaine, tunnel, regle_de_l_erp, regle_vers_vite):
    """LES DEUX RUPTURES SONT INDEPENDANTES. Taire la seconde tant que la
    premiere dure ferait reparer le DNS, croire l'affaire finie, puis
    recommencer le diagnostic depuis zero."""
    from apps.websites.propagation_dns import propager_le_domaine

    with patch('apps.websites.propagation_dns.sync_tunnel_dns',
               lambda *a, **k: (False, 'Un A existe deja.')):
        succes, message = propager_le_domaine(domaine)

    assert succes is False
    assert 'localhost:5173' in message


def test_une_route_correcte_ne_declenche_aucun_avertissement(
        domaine, tunnel, regle_de_l_erp, site):
    """LA NON-REGRESSION. Avertir a chaque propagation rendrait
    l'avertissement invisible a force d'etre la."""
    from apps.websites.propagation_dns import propager_le_domaine

    tunnel.ingress_rules.create(
        hostname='siecle.shop', service='http://localhost:9000',
        website=site, order=2, is_active=True)

    with patch('apps.websites.propagation_dns.sync_tunnel_dns',
               lambda *a, **k: (True, 'CNAME cree.')):
        succes, message = propager_le_domaine(domaine)

    assert succes is True
    assert 'Attention' not in message


def test_un_service_ecrit_autrement_reste_le_meme_service(
        domaine, tunnel, regle_de_l_erp, site):
    """« http://Localhost:9000/ » EST le service de l'ERP. Comparer deux
    chaines brutes ferait crier au loup sur une barre oblique finale ou une
    majuscule -- et un avertissement faux use la confiance plus vite qu'un
    avertissement absent."""
    from apps.websites.propagation_dns import propager_le_domaine

    tunnel.ingress_rules.create(
        hostname='siecle.shop', service='http://Localhost:9000/',
        website=site, order=2, is_active=True)

    with patch('apps.websites.propagation_dns.sync_tunnel_dns',
               lambda *a, **k: (True, 'CNAME cree.')):
        _, message = propager_le_domaine(domaine)

    assert 'Attention' not in message


def test_un_site_qui_n_est_pas_livre_en_fichiers_ne_declenche_rien(
        entreprise, tunnel, regle_de_l_erp):
    """ON NE PARLE QUE DES SITES LIVRES EN FICHIERS, parce que la seulement
    l'ecart est une CERTITUDE : un dossier sur le disque ne peut etre servi
    que par le processus qui le lit. Pour un site rendu autrement, un
    service different peut etre parfaitement voulu."""
    from apps.websites.models import Website, WebsiteDomain
    from apps.websites.propagation_dns import propager_le_domaine

    autre = Website.objects.create(
        company=entreprise, name='Vitrine', slug='vitrine-base')
    domaine_autre = WebsiteDomain.objects.create(
        company=entreprise, website=autre, domain='vitrine.exemple.fr',
        domain_type='root', target_type='website', status='pending')
    tunnel.ingress_rules.create(
        hostname='vitrine.exemple.fr', service='http://localhost:7000',
        website=autre, order=2, is_active=True)

    with patch('apps.websites.propagation_dns.sync_tunnel_dns',
               lambda *a, **k: (True, 'CNAME cree.')):
        _, message = propager_le_domaine(domaine_autre)

    assert 'Attention' not in message


def test_sans_regle_pour_l_erp_on_ne_recommande_aucun_port(
        entreprise, compte, site, domaine):
    """LE SILENCE A UN SENS, et c'est pourquoi `service_de_l_erp` est
    separee de `service_par_defaut`. Quand aucune regle ne designe l'ERP,
    `service_par_defaut` rend le service le plus frequent : un pis-aller
    acceptable pour CREER une regle, mais une reference sans valeur pour en
    JUGER une. Comparer a un pis-aller ferait dire a Orion « corrigez ceci
    vers cela » en designant une adresse tiree au sort."""
    from apps.websites.models_domains import CloudflareTunnel
    from apps.websites.propagation_dns import propager_le_domaine

    isole = CloudflareTunnel.objects.create(
        company=entreprise, cloudflare_account=compte, name='sans-erp',
        tunnel_id='ffffffff-0000-0000-0000-000000000000', is_active=True)
    isole.ingress_rules.create(
        hostname='siecle.shop', service='http://localhost:5173',
        website=site, order=1, is_active=True)
    # DEUX REGLES ANNEXES VERS UN MEME PORT, et c'est ce qui rend ce test
    # significatif. La MUTATION l'a montre : avec une seule regle dans le
    # tunnel, le pis-aller de `service_par_defaut` -- « le service le plus
    # frequent » -- tombait sur celui de « siecle.shop » lui-meme. Les deux
    # services coincidaient, aucun avertissement n'etait emis, et le test
    # passait meme en remplacant `service_de_l_erp` par le pis-aller : il
    # mesurait une egalite fortuite, pas le silence voulu. Avec deux regles
    # vers 7777, le pis-aller vaut 7777, DIFFERE de 5173, et le mutant se
    # met a recommander un port tire au sort -- ce que ce test refuse.
    for n, nom in enumerate(('annexe-a.exemple.fr', 'annexe-b.exemple.fr'), 2):
        isole.ingress_rules.create(
            hostname=nom, service='http://localhost:7777',
            order=n, is_active=True)

    with patch('apps.websites.propagation_dns.sync_tunnel_dns',
               lambda *a, **k: (True, 'CNAME cree.')):
        _, message = propager_le_domaine(domaine)

    assert 'Attention' not in message
    assert '7777' not in message, (
        'un port tire au sort a ete recommande comme cible a corriger')


def test_l_avertissement_est_consigne_au_journal(
        domaine, tunnel, regle_de_l_erp, regle_vers_vite):
    """Le bandeau disparait au rechargement suivant. Si l'avertissement ne
    vit que la, il est perdu des qu'on quitte l'ecran -- et le journal du
    domaine, qu'on consulte justement pour comprendre pourquoi un site ne
    s'affiche pas, n'en garde aucune trace."""
    from apps.websites.models_domains import DomainConnectionLog
    from apps.websites.propagation_dns import propager_le_domaine

    with patch('apps.websites.propagation_dns.sync_tunnel_dns',
               lambda *a, **k: (True, 'CNAME cree.')):
        propager_le_domaine(domaine)

    trace = DomainConnectionLog.objects.filter(
        domain=domaine, action='dns_propagated').first()
    assert trace is not None
    assert 'localhost:5173' in trace.message


# ═══ 5. PROPAGER, C'EST VERIFIER ════════════════════════════════════════════
#
# LE DEFAUT MESURE LE 30/12/2026 SUR « s-peace.com ».
#
# `propager_le_domaine` ecrivait la regle d'ingress ET l'enregistrement DNS,
# puis rendait « succes » sans toucher au statut de la fiche. Or
# `HotesDesSitesMiddleware` n'autorise un hote que si sa fiche est `active`
# OU `dns_verified`. Resultat constate en production : Cloudflare servait le
# domaine, cloudflared le portait jusqu'a gunicorn, Django le recevait --
# et repondait **400 DisallowedHost**, sur un domaine dont Orion venait
# lui-meme de poser le DNS et la route.
#
# Et aucun autre bouton de l'interface ne pouvait le debloquer : les deux
# tests de la fin de cette section documentent cette impasse.

def _requete(hote):
    from django.test import RequestFactory
    return RequestFactory().get('/', HTTP_HOST=hote)


def _hote_autorise(hote):
    """Vrai si le middleware autorise cet hote. Vide le cache d'abord :
    un refus y reste 60 secondes, et un test qui le subirait mesurerait
    le cache et non la base."""
    from django.conf import settings
    from django.core.cache import cache

    from apps.websites.domaine_vitrine_middleware import HotesDesSitesMiddleware

    cache.clear()
    avant = list(settings.ALLOWED_HOSTS)
    try:
        # ON RETIRE L'HOTE AVANT DE MESURER. `ALLOWED_HOSTS` est un etat
        # GLOBAL que le middleware lui-meme alimente : tout test anterieur
        # ayant ouvert une page sur cet hote l'y a laisse, et sans ce
        # nettoyage cette fonction rendrait True sans que le middleware ait
        # rien autorise. Mesure : lancee seule la suite passait, lancee
        # apres `test_site_siecle_shop.py` deux tests echouaient -- la
        # sonde mesurait la trace du voisin.
        settings.ALLOWED_HOSTS[:] = [h for h in avant if h != hote]
        requete = _requete(hote)
        HotesDesSitesMiddleware(lambda r: None).process_request(requete)
        return hote in settings.ALLOWED_HOSTS
    finally:
        settings.ALLOWED_HOSTS[:] = avant


def test_une_propagation_reussie_leve_le_refus_d_hote(domaine, tunnel,
                                                      regle_existante):
    """LE TEST QUI AURAIT ÉVITÉ LA PANNE. On ne vérifie pas seulement un
    champ : on redemande au middleware s'il autorise l'hôte."""
    from apps.websites.propagation_dns import propager_le_domaine

    assert domaine.status == 'pending'
    assert _hote_autorise('siecle.shop') is False

    with patch('apps.websites.propagation_dns.sync_tunnel_dns',
               return_value=(True, 'Enregistrement DNS CNAME créé.')):
        succes, _ = propager_le_domaine(domaine)

    assert succes is True
    domaine.refresh_from_db()
    assert domaine.dns_verified is True
    assert domaine.dns_verified_at is not None
    assert domaine.status == 'dns_verified'
    assert _hote_autorise('siecle.shop') is True


def test_une_propagation_echouee_n_autorise_rien(domaine, tunnel,
                                                 regle_existante):
    """Un DNS non écrit ne prouve rien. Autoriser l'hôte sur un échec
    ouvrirait `ALLOWED_HOSTS` à un nom que personne ne contrôle."""
    from apps.websites.propagation_dns import propager_le_domaine

    with patch('apps.websites.propagation_dns.sync_tunnel_dns',
               return_value=(False, 'Jeton sans droit DNS:Edit.')):
        succes, _ = propager_le_domaine(domaine)

    assert succes is False
    domaine.refresh_from_db()
    assert domaine.dns_verified is False
    assert domaine.status == 'pending'
    assert _hote_autorise('siecle.shop') is False


def test_un_domaine_deja_actif_ne_redescend_pas(domaine, tunnel,
                                                regle_existante):
    """« active » porte aussi le SSL, que `mark_ssl_active` décide. Le
    repasser à « dns_verified » ferait régresser la fiche à chaque clic
    sur Propager."""
    from apps.websites.propagation_dns import propager_le_domaine

    domaine.status = 'active'
    domaine.save(update_fields=['status'])

    with patch('apps.websites.propagation_dns.sync_tunnel_dns',
               return_value=(True, 'Enregistrement DNS CNAME créé.')):
        propager_le_domaine(domaine)

    domaine.refresh_from_db()
    assert domaine.status == 'active'
    assert domaine.dns_verified is True


def test_le_ssl_ne_peut_pas_activer_un_domaine_non_verifie(domaine):
    """L'IMPASSE, documentée. `mark_ssl_active` est le seul écrivain de
    `status='active'` de toute l'application — et il exige déjà
    `dns_verified`. Tant que la propagation ne l'accordait pas, aucun
    bouton de l'interface ne pouvait lever le refus d'hôte.
    """
    from apps.websites.services.ssl_service import mark_ssl_active

    assert domaine.dns_verified is False
    mark_ssl_active(domaine)

    domaine.refresh_from_db()
    assert domaine.ssl_status == 'active'
    assert domaine.status != 'active', (
        'un domaine non vérifié ne doit pas devenir actif par le SSL')


def test_un_domaine_racine_ne_se_verifie_pas_par_resolveur(domaine):
    """POURQUOI « Vérifier » ne pouvait pas servir de porte de secours.

    Pour un domaine RACINE, `check_dns_record` cherche un TXT
    « _orion-verification.<domaine> » que rien dans Orion ne publie. Pour
    un sous-domaine, il cherche un CNAME que l'aplatissement de Cloudflare
    rend invisible à l'apex. On vérifie ici la branche empruntée, SANS
    toucher au réseau : le faux résolveur lève au premier appel.
    """
    import sys
    import types
    from unittest.mock import patch as patch_modules

    from apps.websites import domain_services

    assert domaine.domain_type == 'root'
    consultes = []

    def resolve(nom, type_):
        consultes.append((nom, type_))
        raise RuntimeError('aucun reseau dans un test')

    faux_resolver = types.ModuleType('dns.resolver')
    faux_resolver.resolve = resolve
    faux_dns = types.ModuleType('dns')
    faux_dns.resolver = faux_resolver

    with patch_modules.dict(sys.modules,
                            {'dns': faux_dns, 'dns.resolver': faux_resolver}):
        resultat = domain_services.check_dns_record(domaine)

    assert resultat['verified'] is False
    assert consultes, 'aucune consultation DNS : la branche a changé'
    nom, type_ = consultes[0]
    assert type_ == 'TXT'
    assert nom.startswith('_orion-verification.'), (
        'un domaine racine est vérifié par TXT ; rien dans Orion ne publie '
        'cet enregistrement')
