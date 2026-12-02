# -*- coding: utf-8 -*-
"""Déposer un installeur de 169 Mo depuis l'interface, par morceaux.

**LE PROBLÈME.** L'installeur Windows de l'application PC pèse 169 Mo et ne
pouvait pas être déposé :

* **Cloudflare** plafonne le corps d'une requête à 100 Mo sur les offres
  gratuite et Pro et répond 413 — seul Enterprise peut relever ce plafond.
  L'ERP étant servi par un tunnel Cloudflare, l'envoi était refusé avant
  d'atteindre la machine.
* `client_max_body_size` de nginx valait 20 Mo sur cette installation.

Les contournements connus demandaient tous un terminal ou un hébergement
externe. Le fichier est donc découpé **dans le navigateur** en tranches de
16 Mo : chaque requête reste sous tous les plafonds, aucun n'a besoin d'être
relevé, et rien ne sort de l'ERP.

**CE QUE CES TESTS ATTAQUENT EN PRIORITÉ.** `recevoir_morceau` écrit sur le
disque un chemin dont deux éléments viennent du client : l'identifiant de
l'envoi, qui nomme un dossier, et le nom du fichier, qui nomme un fichier.
Un `..` ou un séparateur accepté serait une écriture arbitraire sur le
serveur, avec les droits de l'ERP. La moitié de ce fichier essaie donc de
sortir du dossier.
"""
import os

import pytest
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse

from apps.core.models import Company
from apps.core.televersement_morceaux import (
    ErreurDeMorceau, MORCEAUX_MAXIMUM, TAILLE_MORCEAU_MAXIMALE, assembler,
    identifiant_valide, nettoyer_les_restes, nom_de_fichier_valide, oublier,
    recevoir_un_morceau,
)

pytestmark = pytest.mark.django_db

HOTES = ['testserver']

ID = 'a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6'


def _morceau(contenu, nom='morceau'):
    return SimpleUploadedFile(nom, contenu,
                              content_type='application/octet-stream')


# ═══════════════════════════════════════════════════════════════════════════
#  1. Ce qui nomme un chemin sur le disque
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize('valeur', [
    '../../../etc/passwd',
    '..',
    'a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6/../../x',
    'a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d/',          # 31 + slash
    'A1B2C3D4E5F6A7B8C9D0E1F2A3B4C5D6X',         # 33
    'a1b2c3d4-e5f6-a7b8-c9d0-e1f2a3b4c5d6',      # tirets
    'a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5dZ',          # non hexa
    '', '   ', None,
])
def test_un_identifiant_forge_est_refuse(valeur):
    """VALIDÉ PAR UNE LISTE CLOSE, et non nettoyé.

    Retirer les caractères gênants laisse toujours un cas qu'on n'avait pas
    prévu. Trente-deux caractères hexadécimaux ne peuvent contenir ni
    séparateur, ni point, ni espace.
    """
    assert identifiant_valide(valeur) is None


def test_un_identifiant_normal_passe():
    """Et la casse est normalisée : refuser des majuscules serait un refus
    que personne ne comprendrait."""
    assert identifiant_valide(ID) == ID
    assert identifiant_valide(ID.upper()) == ID


@pytest.mark.parametrize('valeur', [
    '../../evil.exe',
    '..\\..\\evil.exe',
    '/etc/cron.d/orion.exe',
    'C:\\Windows\\System32\\drivers\\etc\\hosts.exe',
    'setup.exe\x00.txt',
    '.hidden.exe',
    'setup.sh', 'setup.bat', 'setup.ps1', 'setup',
    'a' * 130 + '.exe',
    '', None,
])
def test_un_nom_de_fichier_forge_est_refuse(valeur):
    """`basename` d'abord, puis une liste close d'extensions, puis un motif.

    Les trois ensemble : `basename` seul laisserait passer « setup.sh », la
    liste d'extensions seule laisserait passer « ../x.exe » une fois le
    chemin recollé ailleurs.
    """
    assert nom_de_fichier_valide(valeur) is None


@pytest.mark.parametrize('valeur', [
    'OrionERP-Desktop-Setup.exe',
    'OrionERP-Desktop-User-Setup.exe',
    'orion_1.4.2.msi',
    'paquet.zip',
])
def test_un_nom_normal_passe(valeur):
    assert nom_de_fichier_valide(valeur) == valeur


def test_le_chemin_du_dossier_ne_sort_jamais_de_la_racine(tmp_path):
    """La ceinture ET les bretelles : l'identifiant est déjà validé, et
    `_dossier` revérifie par `realpath` qu'on reste sous la racine.

    Deux contrôles pour la même chose, parce que le prix d'une erreur est
    une écriture arbitraire sur le serveur.
    """
    from apps.core import televersement_morceaux as tm

    with override_settings(MEDIA_ROOT=str(tmp_path)):
        racine = os.path.realpath(
            os.path.join(str(tmp_path), '.televersements'))
        chemin = tm._dossier(ID)
        assert chemin.startswith(racine + os.sep)

        with pytest.raises(ErreurDeMorceau):
            tm._dossier('../../ailleurs')


# ═══════════════════════════════════════════════════════════════════════════
#  2. Les bornes
# ═══════════════════════════════════════════════════════════════════════════

def test_un_morceau_trop_gros_est_refuse(tmp_path):
    """Un morceau plus gros que prévu annule l'intérêt du découpage — et se
    ferait refuser par le réseau de toute façon."""
    with override_settings(MEDIA_ROOT=str(tmp_path)):
        with pytest.raises(ErreurDeMorceau, match='trop gros'):
            recevoir_un_morceau(ID, 0, 1,
                                _morceau(b'x' * (TAILLE_MORCEAU_MAXIMALE + 1)))


def test_trop_de_morceaux_est_refuse(tmp_path):
    """Un million de morceaux de dix octets ferait un million d'écritures
    pour dix mégaoctets."""
    with override_settings(MEDIA_ROOT=str(tmp_path)):
        with pytest.raises(ErreurDeMorceau, match='hors limites'):
            recevoir_un_morceau(ID, 0, MORCEAUX_MAXIMUM + 1, _morceau(b'x'))


@pytest.mark.parametrize('index,total', [(-1, 3), (3, 3), (5, 3)])
def test_un_index_hors_serie_est_refuse(tmp_path, index, total):
    with override_settings(MEDIA_ROOT=str(tmp_path)):
        with pytest.raises(ErreurDeMorceau, match='hors de la série'):
            recevoir_un_morceau(ID, index, total, _morceau(b'x'))


def test_la_somme_des_morceaux_est_bornee(tmp_path):
    """LA BORNE QUE LE DÉCOUPAGE CONTOURNERAIT SANS ELLE.

    `upload_guard` borne une REQUÊTE. Ici chaque requête est petite et
    c'est leur somme qui remplirait le disque : la protection doit donc
    être recomptée ici, sur le cumul.
    """
    from apps.core import televersement_morceaux as tm

    with override_settings(MEDIA_ROOT=str(tmp_path)):
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(tm, 'TAILLE_MAXIMALE', 100)
            tm.recevoir_un_morceau(ID, 0, 3, _morceau(b'x' * 60))
            with pytest.raises(ErreurDeMorceau, match='totale dépassée'):
                tm.recevoir_un_morceau(ID, 1, 3, _morceau(b'y' * 60))


def test_un_morceau_absent_est_refuse(tmp_path):
    with override_settings(MEDIA_ROOT=str(tmp_path)):
        with pytest.raises(ErreurDeMorceau, match='absent'):
            recevoir_un_morceau(ID, 0, 1, None)


# ═══════════════════════════════════════════════════════════════════════════
#  3. L'assemblage
# ═══════════════════════════════════════════════════════════════════════════

def test_les_morceaux_sont_recolles_dans_l_ordre(tmp_path):
    """Nommés par leur INDEX, pas ajoutés à la queue.

    Un navigateur qui relance un morceau après une coupure ne décale alors
    rien, et l'ordre d'arrivée n'a pas d'importance. On les envoie ici À
    L'ENVERS pour le prouver.
    """
    with override_settings(MEDIA_ROOT=str(tmp_path)):
        recevoir_un_morceau(ID, 2, 3, _morceau(b'CCC'))
        recevoir_un_morceau(ID, 0, 3, _morceau(b'AAA'))
        recevoir_un_morceau(ID, 1, 3, _morceau(b'BBB'))

        fichier = assembler(ID, 3, 'OrionERP-Setup.exe')
        try:
            assert fichier.read() == b'AAABBBCCC'
            assert fichier.name == 'OrionERP-Setup.exe'
        finally:
            fichier.close()


def test_un_morceau_renvoye_remplace_au_lieu_de_doubler(tmp_path):
    """Un réessai ne doit pas dupliquer : le fichier serait corrompu, et
    l'ERP le proposerait au téléchargement comme s'il était bon."""
    with override_settings(MEDIA_ROOT=str(tmp_path)):
        recevoir_un_morceau(ID, 0, 2, _morceau(b'XXX'))
        recevoir_un_morceau(ID, 0, 2, _morceau(b'AAA'))   # le meme, refait
        recevoir_un_morceau(ID, 1, 2, _morceau(b'BBB'))

        fichier = assembler(ID, 2, 'setup.exe')
        try:
            assert fichier.read() == b'AAABBB'
        finally:
            fichier.close()


def test_une_serie_incomplete_est_refusee(tmp_path):
    """UN FICHIER RECOLLÉ AVEC UN TROU EST UN INSTALLEUR CORROMPU, que
    l'ERP proposerait ensuite au téléchargement. Mieux vaut refuser et
    redemander le morceau manquant."""
    with override_settings(MEDIA_ROOT=str(tmp_path)):
        recevoir_un_morceau(ID, 0, 3, _morceau(b'AAA'))
        recevoir_un_morceau(ID, 2, 3, _morceau(b'CCC'))

        with pytest.raises(ErreurDeMorceau, match='manquant'):
            assembler(ID, 3, 'setup.exe')


def test_oublier_efface_tout(tmp_path):
    from apps.core import televersement_morceaux as tm

    with override_settings(MEDIA_ROOT=str(tmp_path)):
        recevoir_un_morceau(ID, 0, 1, _morceau(b'AAA'))
        dossier = tm._dossier(ID)
        assert os.path.isdir(dossier)
        oublier(ID)
        assert not os.path.isdir(dossier)


def test_les_envois_interrompus_sont_nettoyes(tmp_path):
    """Un navigateur fermé au milieu laisse ses morceaux pour toujours.

    C'est le genre de dossier que personne ne regarde avant que la
    partition ne soit pleine.
    """
    from apps.core import televersement_morceaux as tm

    with override_settings(MEDIA_ROOT=str(tmp_path)):
        recevoir_un_morceau(ID, 0, 2, _morceau(b'AAA'))
        dossier = tm._dossier(ID)
        # Vieilli de deux jours.
        vieux = os.path.getmtime(dossier) - 48 * 3600
        os.utime(dossier, (vieux, vieux))

        assert nettoyer_les_restes(age_heures=24) == 1
        assert not os.path.isdir(dossier)


def test_un_envoi_recent_n_est_pas_nettoye(tmp_path):
    """Sinon le ménage effacerait l'envoi en cours."""
    from apps.core import televersement_morceaux as tm

    with override_settings(MEDIA_ROOT=str(tmp_path)):
        recevoir_un_morceau(ID, 0, 2, _morceau(b'AAA'))
        assert nettoyer_les_restes(age_heures=24) == 0
        assert os.path.isdir(tm._dossier(ID))


# ═══════════════════════════════════════════════════════════════════════════
#  4. La vue, et qui peut l'appeler
# ═══════════════════════════════════════════════════════════════════════════

@pytest.fixture
def entreprise(db):
    from apps.core import middleware

    middleware._setup_complete_cache = None
    societe = Company.objects.create(name='Co', slug='co-morceaux')
    yield societe
    middleware._setup_complete_cache = None


@pytest.fixture
def exploitant(db, client, entreprise):
    utilisateur = User.objects.create_superuser(
        username='ops-morceaux', email='ops@m.test', password='x')
    utilisateur.profile.companies.add(entreprise)
    utilisateur.profile.current_company = entreprise
    utilisateur.profile.save()
    client.force_login(utilisateur)
    return client


@override_settings(ALLOWED_HOSTS=HOTES)
def test_la_vue_accepte_un_morceau(exploitant, tmp_path):
    with override_settings(MEDIA_ROOT=str(tmp_path)):
        reponse = exploitant.post(
            reverse('core_application_pc:morceau'),
            {'id': ID, 'index': '0', 'total': '1',
             'morceau': _morceau(b'AAA')})

    assert reponse.status_code == 200
    assert reponse.json() == {'ok': True, 'recus': 1}


@override_settings(ALLOWED_HOSTS=HOTES)
def test_la_vue_rend_le_motif_du_refus(exploitant, tmp_path):
    """UN 400 NU OBLIGERAIT LE SCRIPT À INVENTER UN MESSAGE.

    L'exploitant lirait « erreur » sans savoir si son fichier est trop
    gros, son envoi interrompu, ou son identifiant refusé.
    """
    with override_settings(MEDIA_ROOT=str(tmp_path)):
        reponse = exploitant.post(
            reverse('core_application_pc:morceau'),
            {'id': '../evil', 'index': '0', 'total': '1',
             'morceau': _morceau(b'AAA')})

    assert reponse.status_code == 400
    corps = reponse.json()
    assert corps['ok'] is False
    assert corps['motif']


@override_settings(ALLOWED_HOSTS=HOTES)
def test_un_salarie_ne_peut_pas_ecrire_sur_le_disque(client, entreprise,
                                                     tmp_path):
    """C'EST LE POINT LE PLUS IMPORTANT DE CE FICHIER.

    Cette vue écrit des fichiers. L'ouvrir à tout compte connecté serait
    donner l'écriture de fichiers sur le serveur à n'importe quel salarié.
    """
    salarie = User.objects.create_user(
        username='salarie-morceaux', email='s@m.test', password='x')
    salarie.profile.companies.add(entreprise)
    salarie.profile.current_company = entreprise
    salarie.profile.save()
    client.force_login(salarie)

    with override_settings(MEDIA_ROOT=str(tmp_path)):
        reponse = client.post(
            reverse('core_application_pc:morceau'),
            {'id': ID, 'index': '0', 'total': '1',
             'morceau': _morceau(b'AAA')})

    assert reponse.status_code == 403
    racine = os.path.join(str(tmp_path), '.televersements')
    assert not os.path.isdir(os.path.join(racine, ID))


@override_settings(ALLOWED_HOSTS=HOTES)
def test_un_anonyme_est_renvoye_a_la_connexion(client, entreprise, tmp_path):
    with override_settings(MEDIA_ROOT=str(tmp_path)):
        reponse = client.post(
            reverse('core_application_pc:morceau'),
            {'id': ID, 'index': '0', 'total': '1',
             'morceau': _morceau(b'AAA')})
    assert reponse.status_code in (302, 403)


@override_settings(ALLOWED_HOSTS=HOTES)
def test_la_vue_refuse_en_GET(exploitant):
    """Un GET qui écrit un fichier partirait au survol d'un lien."""
    reponse = exploitant.get(reverse('core_application_pc:morceau'))
    assert reponse.status_code == 405


# ═══════════════════════════════════════════════════════════════════════════
#  5. De bout en bout : le dépôt d'une version
# ═══════════════════════════════════════════════════════════════════════════

@override_settings(ALLOWED_HOSTS=HOTES)
def test_une_version_se_publie_depuis_des_morceaux(exploitant, tmp_path):
    """LA MESURE QUI COMPTE : trois morceaux, puis une version publiée dont
    le fichier porte le contenu complet."""
    from apps.core.models import VersionApplicationBureau

    with override_settings(MEDIA_ROOT=str(tmp_path)):
        for index, bloc in enumerate((b'AAA', b'BBB', b'CCC')):
            exploitant.post(reverse('core_application_pc:morceau'),
                            {'id': ID, 'index': str(index), 'total': '3',
                             'morceau': _morceau(bloc)})

        exploitant.post(reverse('core_application_pc:publier'), {
            'version': '1.4.2',
            'televersement_id': ID,
            'televersement_total': '3',
            'televersement_nom': 'OrionERP-Desktop-Setup.exe',
            'notes': 'Essai',
        })

        version = VersionApplicationBureau.objects.filter(
            version='1.4.2').first()
        assert version is not None, 'la version n’a pas été créée'
        assert version.fichier, 'la version n’a pas de fichier'
        with version.fichier.open('rb') as flux:
            assert flux.read() == b'AAABBBCCC'


@override_settings(ALLOWED_HOSTS=HOTES)
def test_les_morceaux_sont_effaces_apres_la_publication(exploitant, tmp_path):
    """Sinon 169 Mo restent en double sur le disque à chaque version."""
    from apps.core import televersement_morceaux as tm

    with override_settings(MEDIA_ROOT=str(tmp_path)):
        exploitant.post(reverse('core_application_pc:morceau'),
                        {'id': ID, 'index': '0', 'total': '1',
                         'morceau': _morceau(b'AAA')})
        exploitant.post(reverse('core_application_pc:publier'), {
            'version': '1.4.3', 'televersement_id': ID,
            'televersement_total': '1',
            'televersement_nom': 'setup.exe',
        })
        assert not os.path.isdir(tm._dossier(ID))


@override_settings(ALLOWED_HOSTS=HOTES)
def test_une_serie_incomplete_ne_publie_rien_et_le_dit(exploitant, tmp_path):
    """Et les morceaux déjà reçus sont CONSERVÉS : l'exploitant ne doit pas
    renvoyer 169 Mo parce qu'un seul morceau manquait."""
    from apps.core import televersement_morceaux as tm
    from apps.core.models import VersionApplicationBureau

    with override_settings(MEDIA_ROOT=str(tmp_path)):
        exploitant.post(reverse('core_application_pc:morceau'),
                        {'id': ID, 'index': '0', 'total': '2',
                         'morceau': _morceau(b'AAA')})

        reponse = exploitant.post(reverse('core_application_pc:publier'), {
            'version': '1.4.4', 'televersement_id': ID,
            'televersement_total': '2',
            'televersement_nom': 'setup.exe',
        }, follow=True)

        assert not VersionApplicationBureau.objects.filter(
            version='1.4.4').exists()
        assert any('manquant' in str(m)
                   for m in reponse.context['messages'])
        assert os.path.isdir(tm._dossier(ID)), (
            'les morceaux reçus ont été effacés : il faudrait tout renvoyer')


@override_settings(ALLOWED_HOSTS=HOTES)
def test_un_petit_fichier_passe_toujours_par_le_champ_ordinaire(exploitant,
                                                                tmp_path):
    """PAS DE RÉGRESSION. Le script ne prend la main qu'au-delà de 16 Mo ;
    en dessous, et sans JavaScript, le champ de fichier fait l'affaire."""
    from apps.core.models import VersionApplicationBureau

    with override_settings(MEDIA_ROOT=str(tmp_path)):
        exploitant.post(reverse('core_application_pc:publier'), {
            'version': '1.4.5',
            'fichier': SimpleUploadedFile('petit.exe', b'MZ' * 50,
                                          content_type='application/exe'),
        })
        assert VersionApplicationBureau.objects.filter(
            version='1.4.5').exists()


# ═══════════════════════════════════════════════════════════════════════════
#  6. Gardes de régression
# ═══════════════════════════════════════════════════════════════════════════

def test_le_chemin_des_morceaux_n_est_pas_servi_par_media():
    """Les fragments d'un installeur ne doivent pas être téléchargeables.

    `media_access` refuse par défaut tout préfixe non déclaré ; ce test
    garde que personne ne déclare celui-là par mégarde.
    """
    from apps.core.media_access import niveau_requis

    assert niveau_requis('.televersements/%s/00000.part' % ID) == 'interdit'


def test_le_script_retire_le_nom_du_champ_de_fichier():
    """SANS CELA, LES 169 Mo REPARTIRAIENT DANS LA SOUMISSION FINALE.

    Le navigateur renverrait le fichier entier avec le formulaire, et
    Cloudflare refuserait cette requête-là — après que tous les morceaux
    soient déjà arrivés. L'exploitant verrait l'envoi réussir puis la
    publication échouer, sans comprendre.
    """
    chemin = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        'templates', 'core', 'application_pc.html')
    with open(chemin, encoding='utf-8') as flux:
        contenu = flux.read()

    assert "removeAttribute('name')" in contenu
    assert 'televersement_id' in contenu


def test_le_morceau_du_script_tient_sous_le_plafond_du_serveur():
    """Les deux moitiés doivent s'accorder : le script découpe, le serveur
    borne. Un script qui enverrait des tranches plus grosses que
    `TAILLE_MORCEAU_MAXIMALE` se ferait refuser chaque morceau."""
    import re

    chemin = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        'templates', 'core', 'application_pc.html')
    with open(chemin, encoding='utf-8') as flux:
        contenu = flux.read()

    trouve = re.search(r'TAILLE_MORCEAU\s*=\s*(\d+)\s*\*\s*1024\s*\*\s*1024',
                       contenu)
    assert trouve, 'la taille de morceau du script est introuvable'
    octets = int(trouve.group(1)) * 1024 * 1024
    assert octets <= TAILLE_MORCEAU_MAXIMALE, (
        'le script envoie des morceaux de %d Mo, le serveur en accepte %d'
        % (octets // (1024 ** 2),
           TAILLE_MORCEAU_MAXIMALE // (1024 ** 2)))
    assert octets < 100 * 1024 * 1024, (
        'un morceau de %d Mo approche la limite de Cloudflare'
        % (octets // (1024 ** 2)))
