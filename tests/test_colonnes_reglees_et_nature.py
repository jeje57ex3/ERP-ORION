# -*- coding: utf-8 -*-
"""Les colonnes se calent sur les titres, et la main-d'oeuvre quitte les fournitures.

CE QUI N'ALLAIT PAS, SUR LE DOCUMENT IMPRIME

1. LES TITRES ET LES CHIFFRES NE SE REPONDAIENT PAS. Les en-tetes
   « QTD. / UN. / PRECO UN. / TOTAL » sont imprimes sur le modele vierge de
   l'exploitant : Orion ne les dessine pas, il ne peut donc pas les
   deplacer. Les colonnes, elles, se calaient toutes seules a partir du
   bord DROIT du cadre, chacune a la largeur de son contenu -- un calage
   coherent avec lui-meme, mais sans aucun rapport avec les titres deja
   imprimes. Resultat : des nombres decales de plusieurs millimetres sous
   le mauvais en-tete.

   D'ou `QuoteTemplateField.colonnes` : quatre abscisses saisies une fois
   pour le modele, mesurees sur la grille de calage. Le reglage prime sur
   le calcul automatique ; vide, le calcul automatique reste.

2. LA MAIN-D'OEUVRE ET LES ETAPES S'IMPRIMAIENT DANS LES FOURNITURES.
   `_nature_de_la_ligne` ne savait lire que l'article du catalogue, et une
   ligne saisie a la main n'en a pas : elle retombait sur « fourniture ».
   Le cadre des fournitures melangeait donc les rouleaux d'etancheite, les
   heures de pose et les etapes du chantier a 0,00 EUR.

   D'ou `BTPQuoteLine.nature_detail` : une DECLARATION, qui prime sur toute
   deduction. `reprise_de_chantier` la pose sur la main-d'oeuvre et sur les
   etapes, et l'ecran de la ligne la laisse corriger a la main.

CE QUE CES TESTS MESURENT

Les abscisses sont lues sur le FLUX DESSINE de la page, pas sur le
dictionnaire de valeurs : une chaine a tabulations serait identique que
les colonnes tombent au bon endroit ou non.
"""
import io
import json
from datetime import date
from decimal import Decimal

import pytest
from django.urls import reverse

from tests.test_cadre_detail_en_colonnes import (
    _cellules_dessinees, _largeur, _par_rang)

pytestmark = pytest.mark.django_db


# ─── Le decor ────────────────────────────────────────────────────────────────

@pytest.fixture
def entreprise(db):
    from apps.core.models import Company
    return Company.objects.create(name='Dupont SA', slug='dupont-sa')


@pytest.fixture
def acheteur(entreprise):
    from apps.crm.models import Customer
    return Customer.objects.create(company=entreprise, name='Client Test')


@pytest.fixture
def devis(entreprise, acheteur):
    from apps.sales.models import Quote
    return Quote.objects.create(
        company=entreprise, customer=acheteur, number='DEV-2027-0001')


@pytest.fixture
def chantier(entreprise, acheteur):
    from apps.btp.models import BTPProject
    return BTPProject.objects.create(
        company=entreprise, customer=acheteur, name='Renovation Metz',
        city='Metz', start_date=date(2027, 3, 2))


@pytest.fixture
def devis_btp(entreprise, acheteur, chantier):
    from apps.btp.models import BTPQuote
    return BTPQuote.objects.create(
        company=entreprise, customer=acheteur, project=chantier,
        number='DEVBTP-0042', issue_date=date(2027, 3, 2))


class Cadre:
    """Un cadre de modele, avec le reglage des colonnes.

    Recopie du decor de `test_cadre_detail_en_colonnes` et non importe :
    celui-la ne porte pas `colonnes`, et c'est precisement ce qui se regle
    ici.
    """

    def __init__(self, **kw):
        defauts = dict(cle='designation_materiels', page=1, x=50, y=500,
                       largeur=400, hauteur=80, taille=10, gras=False,
                       alignement='left', couleur='#000000', multiligne=True,
                       colonnes='', prefixe='', suffixe='')
        defauts.update(kw)
        self.__dict__.update(defauts)


def _ligne(devis, designation, quantite, unite, prix, ordre=0,
           nature='materiel'):
    from apps.sales.models import QuoteDetailLine
    return QuoteDetailLine.objects.create(
        quote=devis, nature=nature, designation=designation,
        quantity=Decimal(quantite), unit=unite,
        unit_price=Decimal(prix), order=ordre)


def _valeurs(devis):
    from apps.sales.quote_pdf import valeurs_du_devis
    return valeurs_du_devis(devis)


def _ligne_btp(devis, description='Carrelage', quantite='2', prix='30',
               ordre=1, **extra):
    from apps.btp.models import BTPQuoteLine
    valeurs = dict(description=description, quantity=Decimal(quantite),
                   unit_price=Decimal(prix), vat_rate=Decimal('20'),
                   order=ordre, unit='u')
    valeurs.update(extra)
    ligne = BTPQuoteLine.objects.create(quote=devis, **valeurs)
    devis.calculate_totals()
    devis.refresh_from_db()
    return ligne


def _valeurs_btp(devis):
    from apps.btp.devis_pdf import valeurs_du_devis_btp
    return valeurs_du_devis_btp(devis)


def _designations(valeurs, cle):
    """Les designations imprimees dans un bloc, sans les autres colonnes."""
    from apps.sales.quote_pdf import SEPARATEUR_COLONNE

    bloc = valeurs[cle]
    if not bloc:
        return []
    return [rang.split(SEPARATEUR_COLONNE)[0] for rang in bloc.split('\n')]


# ═══ 1. LA LECTURE DU REGLAGE ═══════════════════════════════════════════════

@pytest.mark.parametrize('saisie', [
    '180, 230, 280, 360',
    '180,230,280,360',
    '180 230 280 360',
    '180; 230; 280; 360',
    '  180 ,  230 ,280,  360  ',
])
def test_les_separateurs_courants_sont_tous_acceptes(saisie):
    """Un champ de texte ne dit pas quel separateur il attend.

    Refuser la virgule parce qu'on attendait l'espace donnerait un reglage
    ignore sans un mot, et l'exploitant conclurait que la fonction ne
    marche pas.
    """
    from apps.sales.quote_pdf import colonnes_demandees

    assert colonnes_demandees(Cadre(colonnes=saisie), 400) == [
        180.0, 230.0, 280.0, 360.0]


def test_les_decimales_sont_gardees():
    """Un point PDF vaut 0,35 mm : arrondir au point entier deplacerait la
    colonne d'un tiers de millimetre, ce qui se voit sur une colonne de
    chiffres."""
    from apps.sales.quote_pdf import colonnes_demandees

    assert colonnes_demandees(Cadre(colonnes='180.5 230 280 360.25'),
                              400) == [180.5, 230.0, 280.0, 360.25]


def test_sans_reglage_le_calage_reste_automatique():
    """None et non une liste vide.

    Une liste vide se lirait comme « un tableau a zero colonne » et
    poserait les quatre colonnes a la meme abscisse. L'absence de reglage
    doit rendre le comportement d'avant, pas un tableau degenere.
    """
    from apps.sales.quote_pdf import colonnes_demandees

    assert colonnes_demandees(Cadre(colonnes=''), 400) is None
    assert colonnes_demandees(Cadre(colonnes='   '), 400) is None


def test_un_cadre_sans_le_champ_du_tout_reste_automatique():
    """Le dessin recoit parfois un objet qui n'est pas un
    `QuoteTemplateField` -- l'apercu en construit un a la volee. Lever
    AttributeError ferait tomber l'ecran de calage."""
    from apps.sales.quote_pdf import colonnes_demandees

    class SansColonnes:
        pass

    assert colonnes_demandees(SansColonnes(), 400) is None


@pytest.mark.parametrize('saisie,pourquoi', [
    ('180, 230, 280', 'trois valeurs : une colonne manque'),
    ('180, 230, 280, 360, 400', 'cinq valeurs : une colonne en trop'),
    ('180, abc, 280, 360', 'une valeur illisible'),
    ('180, 230, 280, 36o', 'un zero tape comme la lettre o'),
    ('230, 180, 280, 360', 'bords dans le desordre'),
    ('0, 230, 280, 360', 'premier bord sur le bord gauche du cadre'),
    ('-10, 230, 280, 360', 'bord negatif, hors du cadre'),
    ('180, 230, 280, 420', 'dernier bord au-dela de la largeur du cadre'),
])
def test_un_reglage_fautif_annule_le_reglage_entier(saisie, pourquoi):
    """TOUT OU RIEN, et c'est delibere.

    Garder la moitie d'un reglage donnerait un tableau a moitie cale :
    deux colonnes sous leur titre, deux ailleurs. Pire qu'automatique, et
    beaucoup plus difficile a diagnostiquer. En annulant tout, l'exploitant
    voit que rien n'a bouge et sait que sa saisie n'a pas ete comprise.
    """
    from apps.sales.quote_pdf import colonnes_demandees

    assert colonnes_demandees(Cadre(colonnes=saisie), 400) is None, pourquoi


def test_un_bord_egal_a_la_largeur_est_refuse():
    """A la largeur exacte, la colonne commencerait sur le bord droit du
    cadre et son contenu sortirait entierement du cadre."""
    from apps.sales.quote_pdf import colonnes_demandees

    assert colonnes_demandees(Cadre(colonnes='180, 230, 280, 400'),
                              400) is None


def test_sans_largeur_connue_les_bords_ne_sont_pas_bornes():
    """Un cadre de largeur nulle ou negative veut dire « largeur inconnue »
    dans ce moteur. Borner sur zero refuserait alors tout reglage."""
    from apps.sales.quote_pdf import colonnes_demandees

    assert colonnes_demandees(Cadre(colonnes='180, 230, 280, 360'), 0) == [
        180.0, 230.0, 280.0, 360.0]


# ═══ 2. CE QUI EST REELLEMENT DESSINE ═══════════════════════════════════════

def test_les_colonnes_tombent_aux_abscisses_demandees(devis):
    """LE TEST CENTRAL : les quatre reglages se retrouvent sur la page.

    Les colonnes 2 a 5 sont alignees a DROITE, et reportlab pose
    `drawRightString(x)` en ecrivant un `Tm` a `x - largeur`. Leur bord
    droit vaut donc abscisse + largeur, et c'est lui qui doit tomber juste
    avant le debut de la colonne suivante -- le bord GAUCHE demande est
    celui ou la colonne commence.
    """
    _ligne(devis, 'Carrelage', '40', 'm2', '25', ordre=1)
    _ligne(devis, 'Plinthe assortie grand format', '137.5', 'ml', '6.4',
           ordre=2)

    cadre = Cadre(x=50, largeur=400, colonnes='180, 230, 280, 340')
    cellules, taille = _cellules_dessinees(cadre, _valeurs(devis))
    rangs = _par_rang(cellules)

    assert len(rangs) == 2
    for rang in rangs:
        assert len(rang) == 5
        # Chaque colonne reglee commence a l'abscisse voulue : le bord
        # gauche demande, compte depuis la gauche du cadre.
        for index, bord in enumerate((180, 230, 280, 340), start=1):
            x, texte = rang[index]
            assert x >= 50 + bord - 0.01, (
                'colonne %d posee avant son bord' % index)


def test_les_colonnes_reglees_sont_les_memes_a_chaque_ligne(devis):
    """Deux lignes de longueurs tres inegales.

    Si le reglage etait ignore au profit du calcul automatique, les bords
    droits resteraient alignes mais ne tomberaient pas aux abscisses
    demandees -- d'ou le test precedent. Ici on verifie l'autre moitie :
    le reglage ne doit pas non plus varier d'un rang a l'autre.
    """
    _ligne(devis, 'Vis', '2', 'u', '3.2', ordre=1)
    _ligne(devis, 'Membrane d etancheite bitumineuse armee', '137.5', 'ml',
           '64.25', ordre=2)

    cadre = Cadre(x=50, largeur=400, colonnes='180, 230, 290, 360')
    cellules, taille = _cellules_dessinees(cadre, _valeurs(devis))
    rangs = _par_rang(cellules)

    from apps.sales.quote_pdf import ALIGNEMENTS_DU_DETAIL

    for index in range(1, 5):
        # LE BORD QUI DOIT ETRE CONSTANT DEPEND DE L'ALIGNEMENT. Une
        # unite calee a gauche garde son abscisse ; un nombre cale a
        # droite garde son abscisse PLUS sa largeur, reportlab posant
        # `drawRightString(x)` par un `Tm` a `x - largeur`. Comparer les
        # abscisses brutes d'une colonne a droite echouerait sur un code
        # juste, et l'inverse pour une colonne a gauche.
        a_droite = ALIGNEMENTS_DU_DETAIL[index] == 'right'
        bords = {round(x + (_largeur(texte, taille) if a_droite else 0), 2)
                 for x, texte in (rang[index] for rang in rangs)}
        assert len(bords) == 1, 'colonne %d non alignee' % index


def test_un_reglage_vide_laisse_le_calage_automatique(devis):
    """La non-regression : ce fichier ajoute un chemin, il n'en remplace
    aucun. Sans reglage, les colonnes se posent toujours a partir du bord
    DROIT du cadre."""
    _ligne(devis, 'Carrelage', '40', 'm2', '25', ordre=1)

    cadre = Cadre(x=50, largeur=400, colonnes='')
    cellules, taille = _cellules_dessinees(cadre, _valeurs(devis))
    rangs = _par_rang(cellules)

    x, texte = rangs[0][4]
    # La derniere colonne finit sur le bord droit du cadre.
    assert abs((x + _largeur(texte, taille)) - 450) < 0.5


def test_les_colonnes_reglees_different_du_calage_automatique(devis):
    """Sans cette mesure, les deux tests precedents passeraient aussi sur
    un reglage totalement ignore -- il suffirait que l'automatique tombe
    a droite des bords demandes."""
    _ligne(devis, 'Carrelage', '40', 'm2', '25', ordre=1)

    valeurs = _valeurs(devis)
    auto, _ = _cellules_dessinees(Cadre(x=50, largeur=400), valeurs)
    regle, _ = _cellules_dessinees(
        Cadre(x=50, largeur=400, colonnes='120, 170, 220, 300'), valeurs)

    # La colonne des QUANTITES, et non celle des totaux : la derniere
    # colonne se termine au bord droit du cadre dans les deux cas, reglage
    # ou non. Les comparer la ne prouverait rien.
    assert _par_rang(auto)[0][1][0] != _par_rang(regle)[0][1][0]


def test_les_colonnes_reglees_ne_se_chevauchent_pas(devis):
    """Des bords serres : la gouttiere doit toujours separer deux
    cellules, faute de quoi un prix long viendrait coller la quantite et
    les deux nombres se liraient comme un seul."""
    _ligne(devis, 'Membrane bitumineuse', '1375.5', 'ml', '264.25', ordre=1)

    cadre = Cadre(x=50, largeur=400, colonnes='150, 220, 290, 330')
    cellules, taille = _cellules_dessinees(cadre, _valeurs(devis))
    rang = _par_rang(cellules)[0]

    for index in range(len(rang) - 1):
        fin = rang[index][0] + _largeur(rang[index][1], taille)
        assert fin <= rang[index + 1][0] + 0.01, (
            'la cellule %d mord sur la suivante' % index)


def test_une_designation_trop_longue_est_tronquee_avant_la_colonne(devis):
    """La designation prend ce qui reste a gauche du premier bord. Une
    designation plus longue doit etre coupee, pas poussee sous la colonne
    des quantites."""
    _ligne(devis, 'Membrane bitumineuse armee polyester autoprotegee '
                  'ardoisee pour toiture terrasse accessible', '1', 'ml',
           '12', ordre=1)

    cadre = Cadre(x=50, largeur=400, colonnes='180, 230, 290, 360')
    cellules, taille = _cellules_dessinees(cadre, _valeurs(devis))
    rang = _par_rang(cellules)[0]

    assert rang[0][0] + _largeur(rang[0][1], taille) <= 50 + 180 + 0.01


def test_un_montant_trop_large_pour_sa_colonne_reduit_la_police(devis):
    """LE DEFAUT QUE CE FICHIER A TROUVE.

    Les colonnes reglees ne se deplacent pas, et c'est voulu. Mais la
    premiere version n'en tirait pas la conclusion : elle laissait le
    contenu deborder. Or un montant cale a DROITE deborde vers la GAUCHE
    -- « 1 738 975,88 EUR » dans une colonne de 30 points venait se
    superposer au prix unitaire, deux nombres l'un sur l'autre.

    Reduire la police est gratuit ici, justement parce que les bords
    viennent du reglage et non de la mesure : les colonnes restent sous
    leurs titres, le texte y tient.
    """
    _ligne(devis, 'Membrane', '1375.5', 'ml', '1264.25', ordre=1)

    cadre = Cadre(x=50, largeur=400, hauteur=200, taille=10,
                  colonnes='150, 230, 290, 340')
    cellules, taille = _cellules_dessinees(cadre, _valeurs(devis))

    assert taille < 10
    rang = _par_rang(cellules)[0]
    for index in range(len(rang) - 1):
        fin = rang[index][0] + _largeur(rang[index][1], taille)
        assert fin <= rang[index + 1][0] + 0.01, (
            'la cellule %d mord toujours sur la suivante' % index)


def test_un_montant_n_est_jamais_tronque_meme_a_l_etroit(devis):
    """Cinq points est le plancher, et il peut ne pas suffire.

    Quand meme la police minimale ne fait pas tenir le montant dans la
    colonne demandee, il DEBORDE. Le couper -- « 1 738 97... » -- ecrirait
    un faux prix sur un document remis au client, ce qui ne se rattrape
    pas ; un debordement se voit et se corrige en elargissant le reglage.
    """
    _ligne(devis, 'Membrane', '1375.5', 'ml', '1264.25', ordre=1)

    cadre = Cadre(x=50, largeur=400, hauteur=200, taille=10,
                  colonnes='150, 220, 290, 390')
    cellules, _ = _cellules_dessinees(cadre, _valeurs(devis))

    dessine = _par_rang(cellules)[0][4][1]
    # Les espaces du montant sont insecables : comparer sur les chiffres,
    # c'est la troncature qu'on cherche, pas l'encodage.
    assert dessine.replace('\u00a0', ' ') == '1 738 975,88 \u20ac'


def test_la_police_reduite_laisse_les_colonnes_a_leur_place(devis):
    """Reduire la police ne doit pas servir de pretexte a recalculer les
    bords : le reglage perdrait son seul interet."""
    _ligne(devis, 'Membrane', '1375.5', 'ml', '1264.25', ordre=1)

    cadre = Cadre(x=50, largeur=400, hauteur=200, taille=10,
                  colonnes='150, 230, 290, 340')
    cellules, taille = _cellules_dessinees(cadre, _valeurs(devis))
    rang = _par_rang(cellules)[0]

    # L'unite est calee a gauche : son abscisse est le debut exact de sa
    # colonne, celui qu'on a demande.
    assert abs(rang[2][0] - (50 + 230)) < 0.01


def test_un_cadre_trop_bas_reduit_encore_la_police(devis):
    """La hauteur commande toujours, meme avec des colonnes reglees : un
    bloc qui deborde du cadre ecrirait par-dessus ce qui est imprime en
    dessous."""
    for rang in range(12):
        _ligne(devis, 'Article %d' % rang, '1', 'u', '10', ordre=rang + 1)

    cadre = Cadre(x=50, largeur=400, hauteur=40, taille=10,
                  colonnes='180, 230, 290, 360')
    _, taille = _cellules_dessinees(cadre, _valeurs(devis))

    assert taille < 10


def test_une_gouttiere_separe_toujours_deux_colonnes_reglees():
    """Le contact n'est pas un chevauchement, et c'est ce qui manquait.

    Sans gouttiere, la colonne des quantites finit exactement la ou celle
    des unites commence : aucun test de chevauchement ne s'en apercoit,
    et pourtant « 40m2 » se lit comme un seul mot sur le document. La
    separation se mesure donc ici, sur la geometrie elle-meme.
    """
    from apps.sales.quote_pdf import _colonnes_imposees

    bords, largeurs = _colonnes_imposees(
        [150.0, 220.0, 290.0, 360.0], 50.0, 450.0, 6.0, 5)

    for index in range(1, 4):
        debut_suivante = bords[index + 1] - largeurs[index + 1]
        assert debut_suivante - bords[index] >= 0.5, (
            'colonnes %d et %d collees' % (index, index + 1))


def test_les_colonnes_imposees_commencent_ou_on_l_a_demande():
    """La geometrie, verifiee hors de tout dessin : le debut d'une colonne
    vaut son bord droit moins sa largeur, et c'est l'abscisse saisie."""
    from apps.sales.quote_pdf import _colonnes_imposees

    bords, largeurs = _colonnes_imposees(
        [150.0, 220.0, 290.0, 360.0], 50.0, 450.0, 6.0, 5)

    debuts = [bords[index] - largeurs[index] for index in range(1, 5)]
    assert debuts == [200.0, 270.0, 340.0, 410.0]


# ═══ 3. LE REGLAGE SURVIT A L'ECRAN ═════════════════════════════════════════

@pytest.fixture
def modele_de_devis(entreprise):
    from tests.test_modeles_de_devis import _pdf_vierge
    from django.core.files.base import ContentFile
    from apps.sales.models import QuoteTemplate

    objet = QuoteTemplate.objects.create(
        company=entreprise, name='Devis standard', is_default=True)
    objet.pdf.save('modele.pdf', ContentFile(_pdf_vierge()), save=True)
    return objet


@pytest.fixture
def connecte(client, entreprise, django_user_model):
    personne = django_user_model.objects.create_user(
        username='patron', password='motdepasse-jetable')
    personne.profile.companies.add(entreprise)
    personne.profile.current_company = entreprise
    personne.profile.save()
    client.force_login(personne)
    return client


def test_l_editeur_visuel_enregistre_les_colonnes(connecte, modele_de_devis):
    """L'enregistrement REMPLACE tous les cadres.

    Un reglage que l'editeur ne renvoie pas serait donc efface au premier
    deplacement de cadre a la souris -- silencieusement, et l'exploitant
    conclurait que le reglage ne tient pas.
    """
    from apps.sales.models import QuoteTemplateField

    reponse = connecte.post(
        reverse('sales:quote_template_save_frames',
                args=[modele_de_devis.pk]),
        data=json.dumps({'cadres': [{
            'cle': 'designation_fournitures', 'page': 1, 'x': 40, 'y': 500,
            'largeur': 500, 'hauteur': 200, 'taille': 9, 'multiligne': True,
            'colonnes': '180, 230, 280, 360',
        }]}),
        content_type='application/json')

    assert reponse.status_code == 200, reponse.content
    champ = QuoteTemplateField.objects.get(template=modele_de_devis)
    assert champ.colonnes == '180, 230, 280, 360'


def test_un_cadre_sans_colonnes_enregistre_une_chaine_vide(connecte,
                                                           modele_de_devis):
    """`None` en base sur un CharField non nul : le champ est
    `blank=True, default=''`, et une valeur nulle ferait lever au premier
    `.strip()`."""
    from apps.sales.models import QuoteTemplateField

    connecte.post(
        reverse('sales:quote_template_save_frames',
                args=[modele_de_devis.pk]),
        data=json.dumps({'cadres': [{
            'cle': 'total_ttc', 'page': 1, 'x': 40, 'y': 500,
            'largeur': 100, 'hauteur': 20, 'taille': 9,
        }]}),
        content_type='application/json')

    assert QuoteTemplateField.objects.get(
        template=modele_de_devis).colonnes == ''


def test_l_editeur_relit_les_colonnes_posees(connecte, modele_de_devis):
    """L'ecran de calage doit reafficher le reglage : sans cela, rouvrir
    l'editeur puis enregistrer l'effacerait."""
    from apps.sales.models import QuoteTemplateField

    QuoteTemplateField.objects.create(
        template=modele_de_devis, cle='designation_fournitures',
        x=40, y=500, largeur=500, hauteur=200, colonnes='180, 230, 280, 360')

    reponse = connecte.get(reverse('sales:quote_template_editor',
                                   args=[modele_de_devis.pk]))

    assert reponse.status_code == 200
    assert '180, 230, 280, 360' in reponse.content.decode('utf-8')


def test_le_formulaire_du_cadre_expose_les_colonnes():
    """Le reglage doit aussi se saisir au clavier : l'editeur visuel ne
    sert a rien pour recopier une valeur mesuree sur la grille."""
    from apps.sales.forms import QuoteTemplateFieldForm

    assert 'colonnes' in QuoteTemplateFieldForm().fields


def test_l_ecran_de_calage_propose_les_colonnes_sur_les_bons_cadres():
    """Les trois cles de detail de l'ecran, et elles seules.

    Proposer le reglage sur « nom_client » donnerait un champ sans effet ;
    l'oublier sur un cadre de detail cacherait la fonction. La liste est
    recopiee en JavaScript, ce test verifie qu'elle concorde.
    """
    import re

    source = io.open('static/js/orion-cadres-devis.js',
                     encoding='utf-8').read()
    bloc = re.search(r'CLES_DE_DETAIL = \[(.*?)\]', source, re.S).group(1)
    dans_l_ecran = set(re.findall(r"'([a-z_]+)'", bloc))

    from apps.sales.models import QuoteTemplateField
    attendues = {cle for cle, _ in QuoteTemplateField.CLES
                 if cle.startswith('designation_')}

    assert dans_l_ecran == attendues


# ═══ 4. LA MAIN-D'OEUVRE QUITTE LES FOURNITURES ═════════════════════════════

def test_une_nature_declaree_prime_sur_le_catalogue(entreprise, devis_btp):
    """LE POINT DE LA DEMANDE : une ligne rangee a la main doit le rester.

    L'article du catalogue dit « fourniture », la ligne declare
    « main-d'oeuvre » : c'est la declaration qui gagne, parce qu'elle est
    une decision et non une deduction.
    """
    from apps.btp.models import Material

    article = Material.objects.create(
        company=entreprise, kind='supply', name='Rouleau',
        purchase_price=Decimal('10'), sale_price=Decimal('30'))
    _ligne_btp(devis_btp, description='Pose du rouleau', material=article,
               nature_detail='action')

    valeurs = _valeurs_btp(devis_btp)
    assert _designations(valeurs, 'designation_actions') == [
        'Pose du rouleau']
    assert _designations(valeurs, 'designation_fournitures') == []


def test_sans_declaration_le_catalogue_decide_toujours(entreprise, devis_btp):
    """La non-regression : les lignes deja enregistrees n'ont pas de
    declaration, et doivent continuer a suivre leur article."""
    from apps.btp.models import Material

    article = Material.objects.create(
        company=entreprise, kind='supply', name='Rouleau',
        purchase_price=Decimal('10'), sale_price=Decimal('30'))
    _ligne_btp(devis_btp, description='Rouleau', material=article)

    valeurs = _valeurs_btp(devis_btp)
    assert _designations(valeurs, 'designation_fournitures') == ['Rouleau']


def test_une_ligne_ecrite_a_la_main_se_range_ou_on_l_a_dit(devis_btp):
    """« EXECUCAO DE REMATES VERTICAIS » n'a pas d'article, pas d'unite
    « h » : c'est exactement la ligne qui s'imprimait dans les fournitures
    sans que rien ne permette de la sortir."""
    _ligne_btp(devis_btp, description='EXECUCAO DE REMATES VERTICAIS',
               unit='vg', nature_detail='action')

    valeurs = _valeurs_btp(devis_btp)
    assert _designations(valeurs, 'designation_actions') == [
        'EXECUCAO DE REMATES VERTICAIS']
    assert _designations(valeurs, 'designation_fournitures') == []


def test_la_reprise_declare_la_main_d_oeuvre(entreprise, chantier,
                                             devis_btp):
    """Reprendre un chantier ne doit pas melanger ses heures a ses
    fournitures : c'est la que la declaration se pose, une fois, au lieu
    d'etre a corriger ligne par ligne."""
    from apps.btp.models import ProjectLabour
    from apps.btp.reprise_de_chantier import reprendre_le_chantier

    ProjectLabour.objects.create(
        project=chantier, work_date=date(2027, 3, 3), description='Pose',
        hours=Decimal('8'), hourly_rate=Decimal('45'))

    reprendre_le_chantier(devis_btp, fournitures=False, etapes=False)

    valeurs = _valeurs_btp(devis_btp)
    assert _designations(valeurs, 'designation_fournitures') == []
    assert _designations(valeurs, 'designation_actions') != []

    # ET LA DECLARATION EST EN BASE. Sans cette seconde assertion, le test
    # passait aussi sans declaration du tout : la reprise force l'unite
    # « h », et le repli par unite rangeait la ligne au bon endroit par
    # accident. Or ce repli est explicitement reserve aux lignes ecrites
    # avant que le champ existe -- s'y fier pour les nouvelles ferait
    # basculer en fourniture la premiere heure saisie en « jour ».
    heure = devis_btp.lines.filter(is_section=False).first()
    assert heure.nature_detail == 'action'


def test_la_reprise_declare_aussi_les_etapes(chantier, devis_btp):
    """Les etapes partaient dans les fournitures a 0,00 EUR -- des lignes
    francaises au milieu des rouleaux, ce qu'on voyait sur le document
    remis au client."""
    from apps.btp.models import ProjectPlanStep
    from apps.btp.reprise_de_chantier import reprendre_le_chantier

    ProjectPlanStep.objects.create(
        project=chantier, name='Nettoyage de la surface', order=1)

    reprendre_le_chantier(devis_btp, fournitures=False, main_doeuvre=False)

    valeurs = _valeurs_btp(devis_btp)
    assert _designations(valeurs, 'designation_fournitures') == []
    assert _designations(valeurs, 'designation_actions') == [
        'Nettoyage de la surface']


def test_la_nature_se_corrige_depuis_l_ecran_de_la_ligne():
    """Sans le champ au formulaire, une ligne mal rangee ne se rattraperait
    qu'en base -- et l'exploitant n'a pas de ligne de commande."""
    from apps.btp.forms import BTPQuoteLineForm

    assert 'nature_detail' in BTPQuoteLineForm().fields


def test_les_natures_du_BTP_concordent_avec_celles_du_moteur():
    """La liste est RECOPIEE : l'importer ferait dependre `apps.btp.models`
    de `apps.sales.models`, qui pointe deja vers `btp.Material`.

    Une recopie qui derive -- « main_oeuvre » ici, « action » la -- rangerait
    la ligne dans un bloc que le moteur ne connait pas : elle
    disparaitrait du devis imprime, sans erreur ni test rouge.
    """
    from apps.btp.models import BTPQuoteLine
    from apps.sales.models import QuoteDetailLine

    assert ([code for code, _ in BTPQuoteLine.NATURES]
            == [code for code, _ in QuoteDetailLine.NATURES])


def test_les_trois_couts_font_toujours_le_total(entreprise, devis_btp):
    """L'invariant du devis imprime, verifie avec des declarations.

    Trois montants qui ne font pas le total se lisent comme une erreur de
    calcul sur le document remis au client. Deplacer une ligne d'un bloc a
    l'autre ne doit rien en perdre.
    """
    _ligne_btp(devis_btp, description='Rouleau', quantite='3', prix='40',
               ordre=1, nature_detail='fourniture')
    _ligne_btp(devis_btp, description='Pose', quantite='8', prix='45',
               ordre=2, nature_detail='action')
    _ligne_btp(devis_btp, description='Nacelle', quantite='1', prix='250',
               ordre=3, nature_detail='materiel')

    from apps.btp.devis_pdf import DevisBTPPourImpression

    imprime = DevisBTPPourImpression(devis_btp)

    assert imprime.cout_fournitures == Decimal('120')
    assert imprime.cout_main_oeuvre == Decimal('360')
    assert imprime.cout_materiels == Decimal('250')
    assert (imprime.cout_fournitures + imprime.cout_main_oeuvre
            + imprime.cout_materiels) == devis_btp.total_ht


# ═══ 5. LE RATTRAPAGE DES DEVIS DEJA ENREGISTRES ════════════════════════════
#
# Mettre le code a jour ne suffisait pas. Les devis deja enregistres
# portent des lignes sans declaration : une etape -- unite « forfait »,
# aucun article, aucune heure -- retombe donc sur la nature par defaut,
# c'est-a-dire dans le cadre des fournitures. C'est une DONNEE, pas un
# comportement, et seule une migration de donnees la corrige.


def _declarer():
    """La fonction de la migration 0024, sur le registre reel."""
    from django.apps import apps as registre

    module = __import__(
        'apps.btp.migrations.0024_declarer_les_lignes_deja_reprises',
        fromlist=['declarer'])
    module.declarer(registre, None)


def _section(devis, intitule, ordre):
    from apps.btp.models import BTPQuoteLine
    return BTPQuoteLine.objects.create(
        quote=devis, description=intitule, is_section=True, order=ordre,
        quantity=0, unit_price=0, unit='')


def test_une_etape_deja_enregistree_quitte_les_fournitures(devis_btp):
    """LE TEST DE LA DEMANDE : « j'ai les etapes en forfait dans le cadre
    fournitures ». Ce devis-la existait avant que le champ existe."""
    _section(devis_btp, 'Étapes du chantier', 1)
    etape = _ligne_btp(devis_btp, description='Nettoyage de la surface',
                       quantite='1', prix='0', ordre=2, unit='forfait')

    _declarer()

    etape.refresh_from_db()
    assert etape.nature_detail == 'action'
    valeurs = _valeurs_btp(devis_btp)
    assert _designations(valeurs, 'designation_fournitures') == []
    assert _designations(valeurs, 'designation_actions') == [
        'Nettoyage de la surface']


def test_la_main_d_oeuvre_deja_enregistree_est_declaree_aussi(devis_btp):
    """Elle tombait deja au bon endroit par son unite « h ». La declarer
    la rend independante de ce repli, qui n'existe que pour l'ancien."""
    _section(devis_btp, "Main-d'œuvre", 1)
    heure = _ligne_btp(devis_btp, description='Macon', quantite='8',
                       prix='45', ordre=2, unit='h')

    _declarer()

    heure.refresh_from_db()
    assert heure.nature_detail == 'action'


def test_les_fournitures_ne_sont_pas_touchees(devis_btp):
    """La section des fournitures est la premiere ecrite par la reprise :
    la confondre basculerait tout le devis en main-d'oeuvre."""
    _section(devis_btp, 'Fournitures et matériel', 1)
    rouleau = _ligne_btp(devis_btp, description='SOPRALENE', quantite='12',
                         prix='38', ordre=2, unit='m2')

    _declarer()

    rouleau.refresh_from_db()
    assert rouleau.nature_detail == ''
    assert _designations(_valeurs_btp(devis_btp),
                         'designation_fournitures') == ['SOPRALENE']


def test_le_bloc_se_referme_a_la_section_suivante(devis_btp):
    """Le drapeau doit se REMETTRE a faux. Sans cela, tout ce qui suit la
    premiere section de main-d'oeuvre partirait en main-d'oeuvre, y
    compris des fournitures ajoutees ensuite a la main."""
    _section(devis_btp, 'Étapes du chantier', 1)
    _ligne_btp(devis_btp, description='Nettoyage', quantite='1', prix='0',
               ordre=2, unit='forfait')
    _section(devis_btp, 'Fournitures et matériel', 3)
    rouleau = _ligne_btp(devis_btp, description='SOPRALENE', quantite='12',
                         prix='38', ordre=4, unit='m2')

    _declarer()

    rouleau.refresh_from_db()
    assert rouleau.nature_detail == ''


def test_une_declaration_posee_a_la_main_n_est_jamais_ecrasee(devis_btp):
    """Écraser un choix délibéré au nom d'un rattrapage est precisement ce
    qu'une migration de donnees ne doit pas faire. L'exploitant peut avoir
    range une etape en fourniture pour de bonnes raisons."""
    _section(devis_btp, 'Étapes du chantier', 1)
    etape = _ligne_btp(devis_btp, description='Fourniture de la nacelle',
                       quantite='1', prix='250', ordre=2, unit='forfait',
                       nature_detail='materiel')

    _declarer()

    etape.refresh_from_db()
    assert etape.nature_detail == 'materiel'


def test_un_devis_sans_sections_n_est_pas_touche(devis_btp):
    """Un devis tape a la main n'a pas ces sections : rien ne permet d'y
    deviner quoi que ce soit, et une migration ne devine pas."""
    ligne = _ligne_btp(devis_btp, description='Prestation', quantite='1',
                       prix='500', ordre=1, unit='forfait')

    _declarer()

    ligne.refresh_from_db()
    assert ligne.nature_detail == ''


def test_les_sections_elles_memes_ne_sont_pas_declarees(devis_btp):
    """Une section n'apparait dans aucun bloc de detail : lui poser une
    nature n'aurait aucun effet, mais la ferait entrer dans les comptes
    si un jour le filtre sur `is_section` disparaissait."""
    section = _section(devis_btp, 'Étapes du chantier', 1)
    _ligne_btp(devis_btp, description='Nettoyage', quantite='1', prix='0',
               ordre=2, unit='forfait')

    _declarer()

    section.refresh_from_db()
    assert section.nature_detail == ''


def test_le_rattrapage_ne_change_aucun_total(devis_btp):
    """Il deplace des lignes d'un cadre a l'autre, il ne retouche aucun
    prix : les trois couts s'additionnent toujours au total HT."""
    from apps.btp.devis_pdf import DevisBTPPourImpression

    _section(devis_btp, 'Étapes du chantier', 1)
    _ligne_btp(devis_btp, description='Nettoyage', quantite='1', prix='120',
               ordre=2, unit='forfait')
    _section(devis_btp, 'Fournitures et matériel', 3)
    _ligne_btp(devis_btp, description='SOPRALENE', quantite='12', prix='38',
               ordre=4, unit='m2')

    avant = devis_btp.total_ht
    _declarer()
    devis_btp.refresh_from_db()

    assert devis_btp.total_ht == avant
    imprime = DevisBTPPourImpression(devis_btp)
    assert (imprime.cout_materiels + imprime.cout_fournitures
            + imprime.cout_main_oeuvre) == devis_btp.total_ht
    assert imprime.cout_main_oeuvre == Decimal('120')
    assert imprime.cout_fournitures == Decimal('456')
