# -*- coding: utf-8 -*-
"""Les campagnes de courriel commercial : une par entreprise, et un refus qui tient.

**CE QUI EST LIVRÉ.** Un écran pour composer un courriel commercial, choisir
à qui il part, l'essayer, puis l'activer — après quoi une tâche Celery
horaire l'envoie par paquets de cinquante. Chaque entreprise a ses
campagnes, ses destinataires et ses désabonnements.

**CE QUE CES TESTS SURVEILLENT EN PRIORITÉ, et dans cet ordre :**

1. **Le désabonnement.** Un courriel commercial sans moyen de refus simple
   est illégal (RGPD) et fait classer le domaine entier comme indésirable
   — factures comprises. Le lien est donc apposé **par le code**, à chaque
   message, sans que l'exploitant puisse l'oublier ; et une adresse qui a
   refusé est exclue de **toutes** les campagnes suivantes.
2. **L'isolation entre entreprises.** Une campagne qui atteindrait les
   clients d'un autre locataire serait une fuite de fichier client et de la
   prospection au nom de quelqu'un d'autre. C'est le défaut que les audits
   de ce dépôt ont trouvé le plus souvent.
3. **Que « automatiquement » soit vrai.** La tâche doit être *enregistrée
   auprès de Celery* et *planifiée en base*. `apps/smart_automations` porte
   un déclencheur « Planifié (CRON) » qu'aucune tâche n'appelle : il figure
   dans une liste de choix et ne se déclenche jamais.
"""
import pytest
from django.contrib.auth.models import User
from django.core import mail
from django.test import Client, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.core.models import Company
from apps.crm.models import (
    CampagneEmail, Customer, DesabonnementEmail, EnvoiDeCampagne, Prospect,
)
from apps.crm.services import campagnes as service

pytestmark = pytest.mark.django_db

HOTES = ['testserver']


# ═══════════════════════════════════════════════════════════════════════════
#  Décor
# ═══════════════════════════════════════════════════════════════════════════

@pytest.fixture
def entreprise(db):
    from apps.core import middleware

    middleware._setup_complete_cache = None
    societe = Company.objects.create(name='Élysiums Élec', slug='elys-camp')
    yield societe
    middleware._setup_complete_cache = None


@pytest.fixture
def voisine(db):
    return Company.objects.create(name='Voisine SARL', slug='voisine-camp')


def _admin(entreprise, client, identifiant='patronne-camp'):
    """Un administrateur de cette entreprise, connecté.

    Le profil est modifié par `utilisateur.profile` : les signaux de
    `apps/accounts/signals.py` réenregistrent le profil entier à chaque
    sauvegarde de `User`, et `force_login` met `last_login` à jour — un
    rôle posé sur une autre instance serait réécrit.
    """
    utilisateur = User.objects.create_user(
        username=identifiant, email='%s@elys.test' % identifiant,
        password='tourbillon-de-sable-91')
    utilisateur.profile.role = 'admin'
    utilisateur.profile.companies.add(entreprise)
    utilisateur.profile.current_company = entreprise
    utilisateur.profile.save()
    client.force_login(utilisateur)
    return client


@pytest.fixture
def patron(entreprise, client):
    return _admin(entreprise, client)


def _client_crm(company, nom, email, actif=True, contact=''):
    return Customer.objects.create(
        company=company, name=nom, email=email, is_active=actif,
        contact_name=contact)


def _campagne(company, **extra):
    donnees = {
        'nom': 'Offre de printemps',
        'objet': 'Vos installations électriques, révisées',
        'corps': 'Bonjour {prenom}, voici notre offre pour {nom}.',
        'cible': 'clients_actifs',
        'cadence': 'une_fois',
    }
    donnees.update(extra)
    return CampagneEmail.objects.create(company=company, **donnees)


# ═══════════════════════════════════════════════════════════════════════════
#  1. Le désabonnement — la partie qui engage juridiquement
# ═══════════════════════════════════════════════════════════════════════════

def test_chaque_message_porte_un_lien_de_desabonnement(entreprise):
    """APPOSÉ PAR LE CODE, PAS PAR L'EXPLOITANT.

    Un lien qu'il faudrait penser à coller soi-même manquerait un jour — et
    ce jour-là le message est illégal et le domaine se fait signaler.
    """
    campagne = _campagne(entreprise)
    corps = service.composer(campagne, 'Durand', 'Alice',
                             'https://exemple.fr/ne-plus-recevoir/JETON/')

    assert 'https://exemple.fr/ne-plus-recevoir/JETON/' in corps
    assert 'ne plus recevoir' in corps.lower()


def test_le_corps_ne_peut_pas_omettre_le_pied_de_page(entreprise):
    """Même un corps vide sort avec son lien : il n'est pas interpolé dans
    le texte de l'exploitant, il est ajouté après."""
    campagne = _campagne(entreprise, corps='')
    corps = service.composer(campagne, 'X', 'Y', 'https://x.test/refus/')
    assert 'https://x.test/refus/' in corps


@override_settings(ALLOWED_HOSTS=HOTES)
def test_le_lien_retire_vraiment_l_adresse(entreprise, client):
    """Mesuré de bout en bout : on suit le lien et on vérifie la base."""
    jeton = service.jeton_de_desabonnement(entreprise.pk, 'alice@durand.fr')
    reponse = client.get(
        reverse('crm_desabonnement:retirer', kwargs={'jeton': jeton}))

    assert reponse.status_code == 200
    assert DesabonnementEmail.objects.filter(
        company=entreprise, email='alice@durand.fr').exists()


@override_settings(ALLOWED_HOSTS=HOTES)
def test_le_desabonnement_ne_demande_aucun_compte(entreprise, client):
    """LE POINT DE DROIT. Demander un mot de passe pour se désabonner,
    c'est ne pas offrir de moyen simple et gratuit."""
    jeton = service.jeton_de_desabonnement(entreprise.pk, 'anonyme@ailleurs.fr')
    reponse = client.get(
        reverse('crm_desabonnement:retirer', kwargs={'jeton': jeton}))

    assert reponse.status_code == 200, (
        'la page redirige vers une connexion : statut %s' % reponse.status_code)
    assert 'fait' in reponse.content.decode().lower()


@override_settings(ALLOWED_HOSTS=HOTES)
def test_un_second_clic_ne_casse_rien(entreprise, client):
    """Plusieurs clients de messagerie préchargent les URL d'un message.

    Un `create` au lieu d'un `get_or_create` lèverait sur l'unicité, et le
    destinataire verrait une erreur en croyant que son refus a échoué.
    """
    jeton = service.jeton_de_desabonnement(entreprise.pk, 'alice@durand.fr')
    url = reverse('crm_desabonnement:retirer', kwargs={'jeton': jeton})
    client.get(url)
    reponse = client.get(url)

    assert reponse.status_code == 200
    assert DesabonnementEmail.objects.filter(
        company=entreprise, email='alice@durand.fr').count() == 1


@override_settings(ALLOWED_HOSTS=HOTES)
@pytest.mark.parametrize('jeton', [
    'nimportequoi', '', 'eyJjIjoxLCJlIjoieEB5LmZyIn0', 'a.b.c',
])
def test_un_jeton_forge_ne_desabonne_personne(entreprise, client, jeton):
    """SIGNÉ, DONC NON FORGEABLE. Sans la signature, l'adresse du lien
    suffirait à désabonner n'importe qui : il suffirait d'essayer."""
    reponse = client.get(
        reverse('crm_desabonnement:retirer', kwargs={'jeton': jeton or 'x'}))

    assert reponse.status_code == 200, 'la page doit rester polie, pas 500'
    assert DesabonnementEmail.objects.count() == 0


@override_settings(ALLOWED_HOSTS=HOTES)
def test_la_page_ne_dit_pas_si_l_adresse_existait(entreprise, client):
    """Distinguer les deux ferait de cette page un oracle sur le fichier
    client : on essaierait des adresses pour savoir lesquelles sont là."""
    _client_crm(entreprise, 'Durand', 'alice@durand.fr')

    jeton_connu = service.jeton_de_desabonnement(entreprise.pk,
                                                 'alice@durand.fr')
    jeton_inconnu = service.jeton_de_desabonnement(entreprise.pk,
                                                   'jamais-vue@nulle.part')

    connue = client.get(reverse('crm_desabonnement:retirer',
                                kwargs={'jeton': jeton_connu}))
    inconnue = Client().get(reverse('crm_desabonnement:retirer',
                                    kwargs={'jeton': jeton_inconnu}))

    assert connue.status_code == inconnue.status_code == 200
    assert 'fait' in connue.content.decode().lower()
    assert 'fait' in inconnue.content.decode().lower(), (
        'la page distingue une adresse connue d’une inconnue : elle devient '
        'un oracle sur le fichier client')


def test_un_desabonnement_vaut_pour_une_seule_entreprise(entreprise, voisine):
    """DEUX RESPONSABLES DE TRAITEMENT DISTINCTS.

    Se désabonner des offres d'un électricien ne doit pas couper celles
    d'une autre entreprise servie par le même ERP.
    """
    service.desabonner(entreprise, 'alice@durand.fr')

    assert service.est_desabonne(entreprise.pk, 'alice@durand.fr') is True
    assert service.est_desabonne(voisine.pk, 'alice@durand.fr') is False


def test_la_casse_ne_contourne_pas_un_refus(entreprise):
    """Un désabonnement que « Alice@ » contournerait après « alice@ » ne
    serait pas un désabonnement."""
    service.desabonner(entreprise, 'Alice@Durand.FR')

    assert service.est_desabonne(entreprise.pk, 'alice@durand.fr') is True
    assert DesabonnementEmail.objects.get(company=entreprise).email == \
        'alice@durand.fr'


def test_un_desabonne_est_exclu_de_toutes_les_campagnes(entreprise):
    """EXCLU PAR `destinataires`, EN UNE REQUÊTE, et non testé dans la
    boucle d'envoi : un appelant qui l'oublierait ne pourrait pas écrire à
    quelqu'un qui a refusé."""
    _client_crm(entreprise, 'Durand', 'alice@durand.fr')
    _client_crm(entreprise, 'Martin', 'bob@martin.fr')
    service.desabonner(entreprise, 'alice@durand.fr')

    adresses = [ligne[0] for ligne in service.destinataires(_campagne(entreprise))]

    assert 'bob@martin.fr' in adresses
    assert 'alice@durand.fr' not in adresses


def test_le_lien_de_desabonnement_est_absolu(entreprise):
    """Un courriel se lit ailleurs que dans l'ERP : un chemin relatif n'y
    mène nulle part."""
    url = service.url_de_desabonnement(entreprise.pk, 'a@b.fr',
                                       base_url='https://erp.exemple.fr')
    assert url.startswith('https://erp.exemple.fr/ne-plus-recevoir/')


def test_le_chemin_du_desabonnement_echappe_a_la_reecriture_des_vitrines():
    """SANS CELA, UN LIEN OUVERT DEPUIS UN DOMAINE DE VITRINE RENDRAIT 404.

    Le même défaut a frappé `/client/` : la réécriture transforme le chemin
    en « /sites/<slug>/… ». Un lien de désabonnement cassé est le pire des
    liens cassés — le destinataire signale alors le message comme
    indésirable.
    """
    from apps.websites.domaine_vitrine_middleware import CHEMINS_RESERVES

    assert '/ne-plus-recevoir/' in CHEMINS_RESERVES


# ═══════════════════════════════════════════════════════════════════════════
#  2. L'isolation entre entreprises
# ═══════════════════════════════════════════════════════════════════════════

def test_une_campagne_n_atteint_que_les_clients_de_son_entreprise(entreprise,
                                                                   voisine):
    """LE DÉFAUT QUE LES AUDITS DE CE DÉPÔT ONT TROUVÉ LE PLUS SOUVENT.

    Écrire aux clients d'un autre locataire, c'est une fuite de son fichier
    client ET de la prospection en son nom.
    """
    _client_crm(entreprise, 'Mien', 'mien@chez-moi.fr')
    _client_crm(voisine, 'Leur', 'leur@chez-eux.fr')

    adresses = [l[0] for l in service.destinataires(_campagne(entreprise))]

    assert adresses == ['mien@chez-moi.fr']


@override_settings(ALLOWED_HOSTS=HOTES)
def test_la_campagne_d_une_autre_entreprise_est_hors_de_portee(patron,
                                                                voisine):
    """Changer le numéro dans l'URL ne doit rien ouvrir."""
    etrangere = _campagne(voisine, nom='Campagne voisine')

    for nom in ('crm_campagnes:editer', 'crm_campagnes:journal'):
        reponse = patron.get(reverse(nom, args=[etrangere.pk]))
        assert reponse.status_code == 404, nom


@override_settings(ALLOWED_HOSTS=HOTES)
def test_on_ne_peut_pas_activer_la_campagne_d_un_autre(patron, voisine):
    """Le POST compte plus que le GET : lui seul met des courriels en
    route."""
    etrangere = _campagne(voisine)
    reponse = patron.post(
        reverse('crm_campagnes:basculer', args=[etrangere.pk]))

    etrangere.refresh_from_db()
    assert reponse.status_code == 404
    assert etrangere.actif is False


@override_settings(ALLOWED_HOSTS=HOTES)
def test_un_salarie_ordinaire_ne_peut_pas_ecrire_aux_clients(entreprise,
                                                              client):
    """Écrire à tous les clients engage l'entreprise : c'est une action
    d'administration."""
    salarie = User.objects.create_user(
        username='salarie-camp', email='s@elys.test', password='x')
    salarie.profile.companies.add(entreprise)
    salarie.profile.current_company = entreprise
    salarie.profile.save()
    client.force_login(salarie)

    campagne = _campagne(entreprise)
    reponse = client.post(
        reverse('crm_campagnes:basculer', args=[campagne.pk]))

    campagne.refresh_from_db()
    assert campagne.actif is False
    assert reponse.status_code == 302


# ═══════════════════════════════════════════════════════════════════════════
#  3. Les destinataires
# ═══════════════════════════════════════════════════════════════════════════

def test_les_clients_inactifs_sont_exclus_de_la_cible_active(entreprise):
    _client_crm(entreprise, 'Actif', 'actif@x.fr', actif=True)
    _client_crm(entreprise, 'Inactif', 'inactif@x.fr', actif=False)

    actifs = [l[0] for l in service.destinataires(
        _campagne(entreprise, cible='clients_actifs'))]
    tous = [l[0] for l in service.destinataires(
        _campagne(entreprise, cible='tous_clients'))]

    assert actifs == ['actif@x.fr']
    assert sorted(tous) == ['actif@x.fr', 'inactif@x.fr']


def test_les_prospects_sont_une_cible_distincte(entreprise):
    _client_crm(entreprise, 'Client', 'client@x.fr')
    Prospect.objects.create(company=entreprise, name='Prospect',
                            email='prospect@x.fr')

    adresses = [l[0] for l in service.destinataires(
        _campagne(entreprise, cible='prospects'))]

    assert adresses == ['prospect@x.fr']


def test_une_adresse_en_double_ne_recoit_qu_une_fois(entreprise):
    """Deux fiches partagent souvent l'adresse du même gérant. Lui écrire
    deux fois le même jour est le plus sûr moyen d'être signalé."""
    _client_crm(entreprise, 'Société A', 'gerant@groupe.fr')
    _client_crm(entreprise, 'Société B', 'gerant@groupe.fr')

    adresses = [l[0] for l in service.destinataires(_campagne(entreprise))]
    assert adresses == ['gerant@groupe.fr']


def test_un_client_sans_adresse_est_ignore_sans_bruit(entreprise):
    """`Customer.email` est `blank=True` : un client pris au téléphone n'en
    a souvent pas. Ce n'est pas une erreur."""
    _client_crm(entreprise, 'Sans adresse', '')
    _client_crm(entreprise, 'Avec', 'avec@x.fr')

    adresses = [l[0] for l in service.destinataires(_campagne(entreprise))]
    assert adresses == ['avec@x.fr']


# ═══════════════════════════════════════════════════════════════════════════
#  4. L'envoi, par paquets et reprenable
# ═══════════════════════════════════════════════════════════════════════════

def test_un_paquet_envoie_et_journalise(entreprise):
    mail.outbox = []
    for index in range(3):
        _client_crm(entreprise, 'C%d' % index, 'c%d@x.fr' % index)
    campagne = _campagne(entreprise)

    rapport = service.envoyer_un_paquet(campagne)

    assert rapport['partis'] == 3
    assert rapport['termine'] is True
    assert len(mail.outbox) == 3
    assert EnvoiDeCampagne.objects.filter(
        campagne=campagne, succes=True).count() == 3


def test_l_envoi_avance_par_paquets(entreprise):
    """UN ENVOI EN MASSE D'UN SEUL COUP fait traiter le serveur SMTP comme
    une source d'indésirables."""
    mail.outbox = []
    for index in range(5):
        _client_crm(entreprise, 'C%d' % index, 'c%d@x.fr' % index)
    campagne = _campagne(entreprise)

    premier = service.envoyer_un_paquet(campagne, limite=2)

    assert premier['partis'] == 2
    assert premier['restants'] == 3
    assert premier['termine'] is False
    assert len(mail.outbox) == 2


def test_un_second_passage_ne_reecrit_pas_aux_memes(entreprise):
    """LES DÉJÀ-SERVIS SONT EXCLUS PAR LE JOURNAL, pas par un compteur :
    un compteur se désynchronise, une ligne par destinataire ne mentit
    pas. C'est ce qui rend la reprise sûre après une coupure."""
    mail.outbox = []
    for index in range(4):
        _client_crm(entreprise, 'C%d' % index, 'c%d@x.fr' % index)
    campagne = _campagne(entreprise)

    service.envoyer_un_paquet(campagne, limite=2)
    premiers = {m.to[0] for m in mail.outbox}

    mail.outbox = []
    service.envoyer_un_paquet(campagne, limite=2)
    seconds = {m.to[0] for m in mail.outbox}

    assert premiers and seconds
    assert premiers.isdisjoint(seconds), (
        'des destinataires ont reçu le message deux fois')


def test_un_echec_est_journalise_avec_son_motif(entreprise, monkeypatch):
    """« Échec » sans motif n'apprend rien : on conserve le texte du
    serveur."""
    _client_crm(entreprise, 'C', 'c@x.fr')
    campagne = _campagne(entreprise)

    def refuse(*args, **kwargs):
        raise OSError('serveur SMTP injoignable')

    monkeypatch.setattr(service, 'send_mail', refuse)
    rapport = service.envoyer_un_paquet(campagne)

    envoi = EnvoiDeCampagne.objects.get(campagne=campagne)
    assert rapport['echoues'] == 1
    assert envoi.succes is False
    assert 'SMTP' in envoi.motif


def test_un_backend_muet_n_est_pas_lu_comme_un_succes(entreprise,
                                                       monkeypatch):
    """Zéro destinataire accepté n'est pas un envoi — le défaut que ce
    dépôt a corrigé partout ailleurs."""
    _client_crm(entreprise, 'C', 'c@x.fr')
    campagne = _campagne(entreprise)

    monkeypatch.setattr(service, 'send_mail', lambda *a, **k: 0)
    rapport = service.envoyer_un_paquet(campagne)

    assert rapport['partis'] == 0
    assert EnvoiDeCampagne.objects.get(campagne=campagne).succes is False


def test_les_marqueurs_sont_remplaces(entreprise):
    mail.outbox = []
    _client_crm(entreprise, 'Durand SARL', 'alice@durand.fr',
                contact='Alice Durand')
    campagne = _campagne(
        entreprise,
        corps='Bonjour {prenom}, chez {nom}, de la part de {entreprise}.')

    service.envoyer_un_paquet(campagne)
    corps = mail.outbox[0].body

    assert 'Bonjour Alice' in corps
    assert 'Durand SARL' in corps
    assert 'Élysiums Élec' in corps
    assert '{prenom}' not in corps


def test_une_accolade_dans_le_corps_ne_fait_pas_tomber_l_envoi(entreprise):
    """`str.format` AURAIT LEVÉ. Un corps saisi par l'exploitant contient
    tôt ou tard une accolade — un prix, un extrait de code — et l'envoi
    s'arrêterait au milieu pour un texte parfaitement légitime."""
    mail.outbox = []
    _client_crm(entreprise, 'C', 'c@x.fr')
    campagne = _campagne(
        entreprise, corps='Remise de {remise} % et {inconnu} pour {prenom}.')

    rapport = service.envoyer_un_paquet(campagne)

    assert rapport['partis'] == 1
    assert '{remise}' in mail.outbox[0].body


# ═══════════════════════════════════════════════════════════════════════════
#  5. « Automatiquement » doit être vrai
# ═══════════════════════════════════════════════════════════════════════════

def test_la_tache_est_enregistree_aupres_de_celery():
    """LE PIÈGE ÉVITÉ. `autodiscover_tasks()` ne cherche QUE le module
    nommé `tasks` : un fichier `tasks_campagnes.py` n'aurait jamais été
    importé par le worker, beat aurait planifié un nom inconnu, et l'écran
    aurait montré une campagne active dont rien ne partait."""
    from erp_btp.celery import app

    app.autodiscover_tasks(force=True)
    assert 'crm.envoyer_les_campagnes_dues' in app.tasks


def test_la_tache_est_planifiee_en_base(db):
    """TOUS LES HORAIRES DE CE PROJET VIVENT EN BASE : `CELERY_BEAT_SCHEDULER`
    vaut le `DatabaseScheduler` et aucun `CELERY_BEAT_SCHEDULE` n'existe.
    La migration de données est donc ce qui rend l'envoi automatique — et
    elle s'applique à la mise à jour, sans terminal."""
    from django_celery_beat.models import PeriodicTask

    tache = PeriodicTask.objects.filter(
        task='crm.envoyer_les_campagnes_dues').first()

    assert tache is not None, 'la migration n’a pas planifié la tâche'
    assert tache.enabled is True
    assert tache.interval is not None
    assert (tache.interval.every, tache.interval.period) == (1, 'hours')


def test_la_migration_n_active_aucune_campagne(db):
    """C'est l'AUTOMATE qu'on allume, pas les envois. La migration ne doit
    faire partir aucun message."""
    assert CampagneEmail.objects.filter(actif=True).count() == 0


def test_seules_les_campagnes_dues_sont_prises(entreprise):
    from apps.crm.tasks import campagnes_dues
    from datetime import timedelta

    maintenant = timezone.now()
    sans_date = _campagne(entreprise, nom='Sans date', actif=True)
    passee = _campagne(entreprise, nom='Passée', actif=True,
                       prochain_envoi=maintenant - timedelta(hours=1))
    future = _campagne(entreprise, nom='Future', actif=True,
                       prochain_envoi=maintenant + timedelta(days=1))
    inactive = _campagne(entreprise, nom='Inactive', actif=False)

    dues = set(campagnes_dues(maintenant).values_list('pk', flat=True))

    assert sans_date.pk in dues, (
        'une campagne activée sans date doit partir : c’est ce que '
        'l’exploitant attend après avoir coché « Envoi activé »')
    assert passee.pk in dues
    assert future.pk not in dues
    assert inactive.pk not in dues


def test_une_campagne_ponctuelle_se_desactive_apres_envoi(entreprise):
    """Sinon elle repartirait au premier client ajouté des mois plus tard,
    avec un message périmé."""
    from apps.crm.tasks import envoyer_les_campagnes_dues

    mail.outbox = []
    _client_crm(entreprise, 'C', 'c@x.fr')
    campagne = _campagne(entreprise, actif=True, cadence='une_fois')

    envoyer_les_campagnes_dues()
    campagne.refresh_from_db()

    assert campagne.actif is False
    assert campagne.prochain_envoi is None


def test_une_campagne_recurrente_est_reportee_et_son_journal_vide(entreprise):
    """SANS LE VIDAGE, la prochaine lettre d'information n'irait à
    personne : tout le monde figurerait déjà comme servi."""
    from apps.crm.tasks import envoyer_les_campagnes_dues

    mail.outbox = []
    _client_crm(entreprise, 'C', 'c@x.fr')
    campagne = _campagne(entreprise, actif=True, cadence='hebdomadaire')

    envoyer_les_campagnes_dues()
    campagne.refresh_from_db()

    assert campagne.actif is True
    assert campagne.prochain_envoi > timezone.now()
    assert campagne.envois.filter(succes=True).count() == 0
    assert campagne.envois_reussis == 1, (
        'le compteur cumulé doit survivre au vidage du journal')


def test_une_campagne_qui_echoue_n_arrete_pas_les_autres(entreprise,
                                                          monkeypatch):
    """Et Celery ne doit pas réessayer le lot : il réécrirait aux
    destinataires déjà servis de ce passage."""
    from apps.crm import tasks

    _client_crm(entreprise, 'C', 'c@x.fr')
    premiere = _campagne(entreprise, nom='Casse', actif=True)
    seconde = _campagne(entreprise, nom='Marche', actif=True)

    vrai = tasks.__dict__.get('_replanifier')
    appels = {'n': 0}

    def parfois_casse(campagne, rapport, maintenant):
        appels['n'] += 1
        if campagne.pk == premiere.pk:
            raise RuntimeError('cassé exprès')
        return vrai(campagne, rapport, maintenant)

    monkeypatch.setattr(tasks, '_replanifier', parfois_casse)
    comptes = tasks.envoyer_les_campagnes_dues()

    assert appels['n'] == 2, 'la seconde campagne n’a pas été traitée'
    assert comptes['campagnes'] == 1
    seconde.refresh_from_db()
    assert seconde.actif is False


# ═══════════════════════════════════════════════════════════════════════════
#  6. L'écran
# ═══════════════════════════════════════════════════════════════════════════

@override_settings(ALLOWED_HOSTS=HOTES)
def test_la_page_s_ouvre_et_avertit_de_la_responsabilite(patron):
    """L'ERP ne peut pas vérifier le consentement des destinataires, et il
    doit le dire — avant qu'on écrive, pas après."""
    corps = patron.get(reverse('crm_campagnes:liste')).content.decode()

    assert 'Campagnes' in corps
    assert 'désabonnement' in corps.lower()
    assert 'votre responsabilité' in corps.lower()


@override_settings(ALLOWED_HOSTS=HOTES)
def test_une_campagne_se_cree_depuis_l_ecran(patron, entreprise):
    reponse = patron.post(reverse('crm_campagnes:nouvelle'), {
        'nom': 'Relance hiver',
        'objet': 'Pensez à votre entretien',
        'corps': 'Bonjour {prenom},',
        'cible': 'clients_actifs',
        'cadence': 'une_fois',
    })

    campagne = CampagneEmail.objects.filter(nom='Relance hiver').first()
    assert reponse.status_code == 302
    assert campagne is not None
    assert campagne.company_id == entreprise.pk
    assert campagne.actif is False, (
        'une campagne enregistrée ne doit PAS partir : on relit, on essaie, '
        'puis on active')


@override_settings(ALLOWED_HOSTS=HOTES)
def test_un_champ_manquant_est_refuse_en_le_nommant(patron):
    """Un formulaire qui se recharge sans rien dire se lit comme une
    panne."""
    reponse = patron.post(reverse('crm_campagnes:nouvelle'), {
        'nom': '', 'objet': '', 'corps': '',
        'cible': 'clients_actifs', 'cadence': 'une_fois',
    }, follow=True)

    textes = ' '.join(str(m) for m in reponse.context['messages'])
    assert CampagneEmail.objects.count() == 0
    assert 'nom interne' in textes.lower()
    assert 'objet' in textes.lower()


@override_settings(ALLOWED_HOSTS=HOTES)
def test_l_ecran_annonce_le_nombre_de_destinataires(patron, entreprise):
    """« Cette campagne partira à N personnes » est la seule information
    qui empêche d'activer par mégarde un envoi à tout le fichier."""
    for index in range(7):
        _client_crm(entreprise, 'C%d' % index, 'c%d@x.fr' % index)
    campagne = _campagne(entreprise)

    corps = patron.get(
        reverse('crm_campagnes:editer', args=[campagne.pk])).content.decode()

    assert '7' in corps
    assert 'destinataire' in corps.lower()


@override_settings(ALLOWED_HOSTS=HOTES)
def test_on_ne_peut_pas_activer_une_campagne_sans_destinataire(patron,
                                                                entreprise):
    """Activer un envoi vers personne donnerait une campagne « active »
    qui ne part jamais, et on chercherait la panne ailleurs."""
    campagne = _campagne(entreprise)

    patron.post(reverse('crm_campagnes:basculer', args=[campagne.pk]))
    campagne.refresh_from_db()

    assert campagne.actif is False


@override_settings(ALLOWED_HOSTS=HOTES)
def test_l_essai_ne_compte_pas_comme_un_envoi(patron, entreprise):
    """Il ne doit pas empêcher ce destinataire de recevoir la vraie
    campagne ensuite."""
    mail.outbox = []
    campagne = _campagne(entreprise)

    patron.post(reverse('crm_campagnes:essai', args=[campagne.pk]),
                {'adresse': 'moi@elys.test'})

    assert len(mail.outbox) == 1
    assert EnvoiDeCampagne.objects.filter(campagne=campagne).count() == 0


@override_settings(ALLOWED_HOSTS=HOTES)
def test_le_basculement_refuse_en_GET(patron, entreprise):
    """Un GET qui met une campagne commerciale en marche partirait au
    survol d'un lien ou au passage d'un antivirus — et des centaines de
    courriels seraient déjà dehors."""
    campagne = _campagne(entreprise)
    reponse = patron.get(
        reverse('crm_campagnes:basculer', args=[campagne.pk]))

    assert reponse.status_code == 405


# ═══════════════════════════════════════════════════════════════════════════
#  7. La page est ATTEIGNABLE — le défaut récurrent de ce dépôt
# ═══════════════════════════════════════════════════════════════════════════

def test_le_menu_crm_mene_aux_campagnes():
    """SANS CETTE ENTRÉE, LA PAGE N'EXISTE QUE POUR QUI CONNAÎT SON URL.

    C'est le défaut que ce dépôt a payé trois fois — du code juste que rien
    n'appelle. Une route montée, une vue qui répond 200, et aucun écran qui
    y conduise : la fonctionnalité est livrée et invisible, sans erreur ni
    trace pour le signaler.

    L'entrée est un ENFANT de la section CRM, et c'est délibéré :
    `filter_nav_modules` ne filtre que les entrées de premier niveau. Placée
    là, elle aurait exigé qu'un module du même nom soit activé pour
    l'entreprise — la page serait restée dormante une seconde fois, pour une
    autre raison.
    """
    from apps.core.context_processors import NAV_MODULES

    crm = next(m for m in NAV_MODULES if m['id'] == 'crm')
    cibles = [enfant['url_name'] for enfant in crm.get('children', [])]

    assert 'crm_campagnes:liste' in cibles, (
        'le menu CRM ne mène pas aux campagnes : %s' % cibles)


@override_settings(ALLOWED_HOSTS=HOTES)
def test_la_liste_des_clients_porte_le_bouton(patron, entreprise):
    """MESURÉ DANS LE HTML RENDU, pas dans le gabarit.

    Un `{% url %}` placé dans une branche jamais prise ne s'évalue même
    pas : il ne lève pas, il n'affiche rien. C'est ainsi que le bouton
    « Créer un compte espace client » est resté invisible alors qu'il était
    commité.
    """
    reponse = patron.get(reverse('crm:customer_list'))
    corps = reponse.content.decode()

    assert reponse.status_code == 200
    assert reverse('crm_campagnes:liste') in corps
    assert 'Campagnes e-mail' in corps


@override_settings(ALLOWED_HOSTS=HOTES)
def test_les_quatre_ecrans_repondent(patron, entreprise):
    """Chaque adresse montée est ouverte pour de vrai.

    Un gabarit absent du dépôt rend 500 sur une page que rien ne visite en
    développement — c'est arrivé à `/portails/`. Ces quatre requêtes le
    verraient.
    """
    campagne = _campagne(entreprise)

    for nom, args in (
            ('crm_campagnes:liste', []),
            ('crm_campagnes:nouvelle', []),
            ('crm_campagnes:editer', [campagne.pk]),
            ('crm_campagnes:journal', [campagne.pk]),
            ('crm_campagnes:desabonnes', []),
    ):
        reponse = patron.get(reverse(nom, args=args))
        assert reponse.status_code == 200, '%s rend %s' % (
            nom, reponse.status_code)
