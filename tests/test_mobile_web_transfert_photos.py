# -*- coding: utf-8 -*-
"""Le transfert des photos depuis le telephone, et le mur de 20 Mo.

CE QUI N'ARRIVAIT PAS, ET POURQUOI

La page annoncait « 10 au maximum, 12 Mo chacune », soit 120 Mo. Le vrai
plafond est ailleurs : `apps/core/upload_guard.py` refuse toute requete
dont le CORPS depasse `ORION_TAILLE_MAX_TELEVERSEMENT` (20 Mo par defaut),
et il la refuse avant d'avoir lu un octet -- c'est tout l'interet d'un
gestionnaire de televersement. Mesure faite sur cette vue :

    1 photo  de  8 Mo  ( 8 Mo) -> 302, 1 document
    2 photos de  8 Mo  (16 Mo) -> 302, 2 documents
    3 photos de  8 Mo  (24 Mo) -> 400, 0 document
    2 photos de 11 Mo  (22 Mo) -> 400, 0 document   (chacune sous les 12 Mo)

Le 400 est la page d'erreur brute de Django : aucun message n'atteignait le
telephone. Pire, la file hors ligne traite un 400 comme un refus definitif
et RETIRE l'envoi -- les photos prises dans un sous-sol disparaissaient donc
avec un « Envoi refuse par le serveur » sans motif.

Ce que la correction change : la page connait les DEUX plafonds et decoupe
ses envois pour tenir dans celui de la requete. Le serveur, lui, apprend a
numeroter un lot arrive en plusieurs requetes.

A SAVOIR POUR LIRE CES TESTS

Le client de test de Django passe par le vrai analyseur multipart et par
`FILE_UPLOAD_HANDLERS` : un POST trop gros y rend bien un 400, exactement
comme en production. C'est ce qui permet de MESURER le mur ici plutot que
de le supposer.
"""
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings

from tests.test_mobile_web import (  # noqa: F401  (fixtures reutilisees)
    chantier_a, connecte, entreprise_a, utilisateur)

pytestmark = pytest.mark.django_db

MO = 1024 * 1024
GABARIT = 'apps/mobile_web/templates/mobile_web/photo.html'
FILE_JS = 'static/js/orion-file-photos.js'


def _photo(nom, octets):
    return SimpleUploadedFile(nom, b'\xff\xd8\xff' + b'0' * octets,
                              content_type='image/jpeg')


def _envoyer(client, chantier, fichiers, **extra):
    donnees = {'libelle': 'Facade', 'description': '',
               'chantier': str(chantier.pk), 'photos': fichiers}
    donnees.update(extra)
    return client.post('/m/photo/', donnees)


def _lire(chemin):
    import io
    import os
    from django.conf import settings
    with io.open(os.path.join(settings.BASE_DIR, chemin),
                 encoding='utf-8') as f:
        return f.read()


# ─── 1. Le mur, mesure ───────────────────────────────────────────────────────

def test_un_envoi_sous_le_plafond_passe(connecte, chantier_a):
    """Le temoin de la mesure : deux photos de 8 Mo tiennent dans 20 Mo."""
    from apps.btp.models import ProjectDocument

    reponse = _envoyer(connecte, chantier_a,
                       [_photo('a.jpg', 8 * MO), _photo('b.jpg', 8 * MO)])

    assert reponse.status_code == 302
    assert ProjectDocument.objects.count() == 2


def test_un_envoi_au_dessus_du_plafond_meurt_sans_un_mot(connecte, chantier_a):
    """LA PANNE, TELLE QU'ELLE SE PRODUIT SI LA PAGE NE DECOUPE PAS.

    Trois photos de 8 Mo : chacune est sous la limite par photo, leur somme
    ne l'est pas. Le 400 n'est pas negociable cote serveur -- le
    gestionnaire refuse avant que la vue existe -- et c'est precisement
    pourquoi le decoupage doit se faire sur le telephone.
    """
    from apps.btp.models import ProjectDocument

    reponse = _envoyer(connecte, chantier_a, [
        _photo('a.jpg', 8 * MO), _photo('b.jpg', 8 * MO),
        _photo('c.jpg', 8 * MO)])

    assert reponse.status_code == 400
    assert ProjectDocument.objects.count() == 0


def test_le_meme_lot_passe_decoupe_en_deux_requetes(connecte, chantier_a):
    """LA CORRECTION, DE BOUT EN BOUT.

    Les trois memes photos, envoyees 2 puis 1 comme le fait desormais la
    page : tout arrive, et la numerotation reste celle du lot entier.
    """
    from apps.btp.models import ProjectDocument

    premiere = _envoyer(connecte, chantier_a,
                        [_photo('a.jpg', 8 * MO), _photo('b.jpg', 8 * MO)],
                        lot_debut='1', lot_total='3')
    seconde = _envoyer(connecte, chantier_a, [_photo('c.jpg', 8 * MO)],
                       lot_debut='3', lot_total='3')

    assert (premiere.status_code, seconde.status_code) == (302, 302)
    assert sorted(ProjectDocument.objects.values_list('name', flat=True)) == [
        'Facade (1/3)', 'Facade (2/3)', 'Facade (3/3)']


# ─── 2. Les deux plafonds, et leur coherence ─────────────────────────────────

def test_le_budget_derive_du_plafond_reel_du_depot():
    """Pas un chiffre recopie : si le plafond change dans `.env`, le budget
    suit. Un second chiffre en dur finirait par mentir."""
    from apps.core.upload_guard import plafond_configure
    from apps.mobile_web.views import MARGE_MULTIPART, budget_d_un_envoi

    assert budget_d_un_envoi() == plafond_configure() - MARGE_MULTIPART


@override_settings(ORION_TAILLE_MAX_TELEVERSEMENT=0)
def test_sans_plafond_le_budget_est_illimite():
    """0 desactive la protection ; la page ne doit alors decouper en rien."""
    from apps.mobile_web.views import budget_d_un_envoi, taille_max_photo

    assert budget_d_un_envoi() == 0
    # La limite par photo reste la sienne : c'est une limite de bon sens,
    # pas une consequence du plafond.
    assert taille_max_photo() == 12 * MO


@override_settings(ORION_TAILLE_MAX_TELEVERSEMENT=5 * 1024 * 1024)
def test_la_limite_par_photo_ne_depasse_jamais_le_budget():
    """SANS CELA, LA PAGE PROMETTRAIT CE QU'ELLE NE PEUT PAS ENVOYER.

    Si l'exploitant abaisse le plafond a 5 Mo, annoncer 12 Mo par photo
    ramenerait exactement le 400 muet qu'on vient de supprimer.
    """
    from apps.mobile_web.views import budget_d_un_envoi, taille_max_photo

    assert taille_max_photo() == budget_d_un_envoi()
    assert taille_max_photo() < 12 * MO


class _FauxFichier:
    """Juste ce que `_verifier_photo` regarde : une taille, un nom, un type.

    Eprouve en unitaire et non par une requete : au-dela du budget, le
    gestionnaire de televersement refuse AVANT la vue, et le message de
    celle-ci ne serait jamais rendu. C'est la contrainte meme qu'on
    documente -- elle rend ce message inobservable par HTTP des que le
    plafond est bas.
    """

    def __init__(self, taille, nom='a.jpg', type_mime='image/jpeg'):
        self.size = taille
        self.name = nom
        self.content_type = type_mime


@override_settings(ORION_TAILLE_MAX_TELEVERSEMENT=5 * 1024 * 1024)
def test_le_refus_nomme_la_limite_du_jour_et_non_douze():
    """Le message doit citer la limite qui s'applique vraiment, sans quoi on
    cherchera pourquoi une photo de 6 Mo est refusee « au-dela de 12 Mo »."""
    from apps.mobile_web.views import _verifier_photo

    message = _verifier_photo(_FauxFichier(6 * MO))

    assert '12 Mo' not in message
    assert message == 'a.jpg fait 6.0 Mo, au-delà de la limite de 5 Mo.'


def test_le_refus_cite_douze_mo_au_plafond_par_defaut():
    """Le pendant du test precedent : au plafond livre, la limite par photo
    est bien celle annoncee. Sans ce temoin, le test ci-dessus passerait
    meme si le message citait n'importe quel nombre."""
    from apps.mobile_web.views import _verifier_photo

    assert _verifier_photo(_FauxFichier(13 * MO)) == (
        'a.jpg fait 13.0 Mo, au-delà de la limite de 12 Mo.')


def test_une_photo_dans_la_limite_ne_recoit_aucun_motif():
    """La chaine vide EST le signal d'acceptation : un message non vide
    refuse. Une inversion ici refuserait toutes les photos."""
    from apps.mobile_web.views import _verifier_photo

    assert _verifier_photo(_FauxFichier(2 * MO)) == ''


def test_une_photo_trop_lourde_est_refusee_avec_un_motif(connecte, chantier_a):
    """13 Mo : au-dessus de la limite par photo, mais SOUS le plafond de la
    requete. La vue a donc la main, et elle explique -- a distinguer du 400
    muet, ou elle ne l'a pas."""
    from apps.btp.models import ProjectDocument

    reponse = _envoyer(connecte, chantier_a, [_photo('a.jpg', 13 * MO)])

    assert reponse.status_code == 200
    assert 'au-delà de la limite de 12 Mo.' in reponse.content.decode()
    assert ProjectDocument.objects.count() == 0


# ─── 3. Ce que la page emporte pour decouper ─────────────────────────────────

def test_la_page_porte_les_deux_plafonds_en_octets(connecte, chantier_a):
    """Le decoupage se fait dans le navigateur : sans ces deux nombres, le
    script ne peut que deviner."""
    from apps.mobile_web.views import budget_d_un_envoi, taille_max_photo

    corps = connecte.get('/m/photo/').content.decode()

    assert 'data-max-photo="%d"' % taille_max_photo() in corps
    assert 'data-budget="%d"' % budget_d_un_envoi() in corps


def test_la_page_n_annonce_plus_douze_mo_en_dur():
    """Le texte lu par l'utilisateur vient du plafond, pas d'une constante
    recopiee dans le gabarit -- c'est ce mensonge qui a produit la panne."""
    gabarit = _lire(GABARIT)

    assert '12 Mo' not in gabarit
    assert 'taille_max_photo|filesizeformat' in gabarit


@override_settings(ORION_TAILLE_MAX_TELEVERSEMENT=5 * 1024 * 1024)
def test_le_texte_d_aide_suit_le_plafond(connecte, chantier_a):
    """Preuve rendue : abaisser le plafond change ce que la page annonce."""
    corps = connecte.get('/m/photo/').content.decode()

    assert '12,0' not in corps and '12.0' not in corps
    assert 'data-max-photo="%d"' % (5 * MO - 64 * 1024) in corps


def test_la_file_sait_grouper_et_deposer_par_lots():
    """Les deux fonctions sur lesquelles s'appuie le gabarit. Exportees par
    la file pour que le decoupage n'existe qu'a UN endroit : le dupliquer
    dans le gabarit le ferait diverger du chemin hors ligne."""
    source = _lire(FILE_JS)

    assert 'function grouper(fichiers, budget)' in source
    assert 'grouper: grouper,' in source
    assert 'deposerLots: function (champs, fichiers, budget, options)' in source


def test_le_gabarit_utilise_le_decoupage_de_la_file():
    """Un decoupage ecrit mais jamais appele ne corrige rien. Ce depot en a
    deja fait l'experience."""
    gabarit = _lire(GABARIT)

    assert 'File.grouper(lot, BUDGET)' in gabarit
    assert 'File.deposerLots(' in gabarit
    assert "corps.append('lot_debut'" in gabarit
    assert "corps.append('lot_total'" in gabarit


def test_le_gabarit_ne_depose_plus_un_lot_entier_sans_le_decouper():
    """La garde de la regression : hors ligne, l'ancien code mettait les dix
    photos dans UN seul envoi, qui se heurtait au meme mur au retour du
    reseau."""
    gabarit = _lire(GABARIT)

    assert 'File.deposer(champsDuFormulaire(), lot)' not in gabarit


# ─── 4. La numerotation d'un lot decoupe ─────────────────────────────────────

def test_sans_reperes_la_numerotation_ne_change_pas(connecte, chantier_a):
    """Garde de non-regression : un envoi ordinaire, sans `lot_debut`, doit
    numeroter exactement comme avant le decoupage."""
    from apps.btp.models import ProjectDocument

    _envoyer(connecte, chantier_a,
             [_photo('a.jpg', 2048), _photo('b.jpg', 2048)])

    assert sorted(ProjectDocument.objects.values_list('name', flat=True)) == [
        'Facade (1/2)', 'Facade (2/2)']


def test_une_photo_seule_dans_un_lot_de_sept_est_numerotee(connecte,
                                                           chantier_a):
    """Le cas du dernier groupe : une seule photo dans la requete, mais
    septieme du lot. Sans les reperes, elle s'appellerait « Facade » tout
    court et se confondrait avec les autres envois du jour."""
    from apps.btp.models import ProjectDocument

    _envoyer(connecte, chantier_a, [_photo('g.jpg', 2048)],
             lot_debut='7', lot_total='7')

    assert ProjectDocument.objects.get().name == 'Facade (7/7)'


def test_un_lot_d_une_seule_photo_reste_sans_numero(connecte, chantier_a):
    """Numeroter « (1/1) » serait du bruit."""
    from apps.btp.models import ProjectDocument

    _envoyer(connecte, chantier_a, [_photo('a.jpg', 2048)],
             lot_debut='1', lot_total='1')

    assert ProjectDocument.objects.get().name == 'Facade'


@pytest.mark.parametrize('debut,total', [
    ('abc', '3'), ('1', 'xyz'), ('-4', '3'), ('', ''), ('0', '0'),
])
def test_des_reperes_forges_ne_font_pas_un_500(connecte, chantier_a, debut,
                                               total):
    """Ces deux champs viennent du navigateur. Un `int()` nu dessus
    transformait une valeur bricolee en erreur 500."""
    reponse = _envoyer(connecte, chantier_a, [_photo('a.jpg', 2048)],
                       lot_debut=debut, lot_total=total)

    assert reponse.status_code == 302


def test_des_reperes_forges_retombent_sur_le_comportement_normal(connecte,
                                                                 chantier_a):
    """Et pas seulement « ne plante pas » : une valeur illisible doit valoir
    absence de repere, donc la numerotation d'un lot ordinaire."""
    from apps.btp.models import ProjectDocument

    _envoyer(connecte, chantier_a,
             [_photo('a.jpg', 2048), _photo('b.jpg', 2048)],
             lot_debut='abc', lot_total='zzz')

    assert sorted(ProjectDocument.objects.values_list('name', flat=True)) == [
        'Facade (1/2)', 'Facade (2/2)']


# ─── 5. La page le dit aussi aux navigateurs sans fetch ──────────────────────

def test_la_page_refuse_un_lot_trop_lourd_sans_fetch():
    """Sans `fetch`, le decoupage est impossible : il reste a refuser le lot
    EN LE DISANT, plutot que de le laisser mourir en 400 muet."""
    gabarit = _lire(GABARIT)

    assert 'if (!window.fetch)' in gabarit
    assert 'Envoyez-les en plusieurs fois.' in gabarit


# ─── 6. Le decoupage lui-meme, execute et non seulement cherche ──────────────

def _sonde_js():
    """Execute la file sous Node et rend son rapport.

    POURQUOI EXECUTER PLUTOT QUE LIRE LA SOURCE

    Les tests de la section 3 verifient que `grouper` existe et qu'elle est
    appelee. Ils ne verifient pas qu'elle DECOUPE : une mutation la rendant
    toujours un seul groupe les laissait tous passer. Le decoupage est la
    correction elle-meme ; il faut donc le faire tourner.
    """
    import json
    import shutil
    import subprocess
    from django.conf import settings

    node = shutil.which('node')
    if not node:
        pytest.skip('Node absent : le decoupage JS ne peut pas etre execute')
    sortie = subprocess.run(
        [node, 'tests/js/sonde_file_photos.js'], cwd=str(settings.BASE_DIR),
        capture_output=True, text=True)
    assert sortie.returncode == 0, sortie.stdout + sortie.stderr
    return json.loads(sortie.stdout)


def test_trois_photos_de_huit_mo_sont_coupees_en_deux_envois():
    """LE CŒUR DE LA CORRECTION, EXECUTE.

    Exactement le lot qui mourait en 400 : 24 Mo contre un plafond de 20.
    Il doit ressortir en 2 + 1.
    """
    assert _sonde_js()['groupes_8mo'] == [['a', 'b'], ['c']]


def test_sans_plafond_rien_n_est_decoupe():
    """Budget 0 : la protection est desactivee, decouper serait du zele --
    et multiplierait les requetes pour rien."""
    assert _sonde_js()['sans_budget'] == [3]


def test_une_photo_plus_lourde_que_le_budget_forme_son_groupe():
    """Elle sera refusee par le serveur, avec un motif. La faire disparaitre
    ici serait une photo perdue sans explication -- le defaut d'origine,
    deplace d'un cran."""
    assert _sonde_js()['photo_enorme'] == [1]


def test_un_lot_vide_ne_fabrique_aucun_envoi():
    """Sinon une requete partirait sans photo, et le serveur repondrait
    « aucune photo recue » a quelqu'un qui n'a rien demande."""
    assert _sonde_js()['lot_vide'] == 0


def test_le_depot_numerote_les_groupes_dans_le_lot_entier():
    """Hors ligne, chaque groupe part dans sa propre requete : sans ces
    reperes, les trois photos d'une serie s'appelleraient « (1/2) »,
    « (2/2) » puis « (1/1) »."""
    depot = _sonde_js()['depot_simple']

    assert [(e['debut'], e['total'], e['noms']) for e in depot] == [
        ('1', '3', ['a', 'b']),
        ('3', '3', ['c']),
    ]


def test_la_reprise_garde_la_place_et_la_cle_de_la_tentative_directe():
    """LE DOUBLON QUE LA CLE EMPECHE.

    Le reseau tombe apres que le serveur a enregistre un groupe mais avant
    sa reponse. Le reste repart dans la file -- et s'il y portait une cle
    neuve, le groupe deja enregistre le serait une seconde fois. C'est
    precisement le doublon contre lequel la cle d'envoi existe.
    """
    reprise = _sonde_js()['depot_reprise']

    assert len(reprise) == 1
    assert reprise[0]['cle'] == 'd-42-2'
    assert (reprise[0]['debut'], reprise[0]['total']) == ('2', '3')


def test_le_gabarit_renvoie_le_reste_avec_la_cle_de_la_soumission():
    """La cle est inutile si le gabarit ne la transmet pas. Ce depot a deja
    livre du code juste que rien n'appelait."""
    gabarit = _lire(GABARIT)

    assert 'prefixe: envoiEnCours' in gabarit
    assert "corps.append('cle_envoi', cleDuGroupe(debut));" in gabarit


# ─── 7. Les bords du plafond ─────────────────────────────────────────────────

@override_settings(ORION_TAILLE_MAX_TELEVERSEMENT=32 * 1024)
def test_un_plafond_minuscule_n_est_pas_l_absence_de_plafond():
    """32 Ko, c'est moins que la marge multipart.

    Si le budget retombait a 0, la page lirait « aucun plafond » et
    annoncerait 12 Mo par photo sous un plafond de 32 Ko : chaque envoi
    mourrait en 400, c'est-a-dire la panne d'origine, en pire.
    """
    from apps.mobile_web.views import budget_d_un_envoi, taille_max_photo

    assert budget_d_un_envoi() > 0
    assert taille_max_photo() == budget_d_un_envoi()


def test_un_repere_negatif_ne_numerote_pas_a_rebours(connecte, chantier_a):
    """`lot_debut=-4` vient du navigateur. Sans le filtre sur le signe, la
    photo s'appellerait « Facade (-4/3) »."""
    from apps.btp.models import ProjectDocument

    _envoyer(connecte, chantier_a,
             [_photo('a.jpg', 2048), _photo('b.jpg', 2048)],
             lot_debut='-4', lot_total='2')

    assert sorted(ProjectDocument.objects.values_list('name', flat=True)) == [
        'Facade (1/2)', 'Facade (2/2)']


def test_la_cle_imposee_prime_sur_une_cle_neuve():
    """Verifie la SOURCE, faute de pouvoir l'executer.

    `deposer` ecrit dans IndexedDB, que Node n'a pas : la sonde JS remplace
    cette fonction par un espion, et ne traverse donc jamais son corps. Une
    mutation y remettant `cleNouvelle()` inconditionnellement survit a tous
    les autres tests de ce fichier -- constate, pas suppose.

    C'est la limite assumee de ce controle. La propriete qu'il garde est
    pourtant celle qui evite les photos en double : une cle imposee doit
    primer.
    """
    assert 'cle: cle || cleNouvelle(),' in _lire(FILE_JS)
