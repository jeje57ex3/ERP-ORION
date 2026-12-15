# -*- coding: utf-8 -*-
"""Le cadre « detail des fournitures » aligne ses colonnes verticalement.

CE QUI MANQUAIT

Le bloc etait du texte libre : « Carrelage — 40 m² × 25,00 € ». Chaque
ligne commencait a gauche et les nombres suivaient la longueur de la
designation, donc en escalier. Comparer deux prix unitaires, ou verifier
une quantite, demandait de les chercher ligne a ligne sur le document
remis au client. Et le total de la ligne n'existait pas du tout : le
client lisait une quantite et un prix unitaire, et faisait la
multiplication lui-meme.

CE QUE CE FICHIER MESURE, ET POURQUOI SUR LE PDF

Un alignement ne se verifie pas sur un dictionnaire de valeurs : la chaine
« Carrelage\\t40\\tm²\\t25,00 €\\t1 000,00 € » serait identique que les
colonnes soient alignees ou empilees a la meme abscisse. Les tests lisent
donc le FLUX DESSINE de la page et comparent les abscisses reelles,
largeur de police comprise.

LE DETAIL QUI FAIT TOUT : reportlab pose `drawRightString(x)` en emettant
un `Tm` a `x - largeur_du_texte`. L'abscisse ecrite dans le flux DIFFERE
donc d'une ligne a l'autre pour une colonne pourtant alignee a droite.
C'est le BORD DROIT -- abscisse plus largeur -- qui doit etre constant. Un
test qui comparerait les abscisses brutes echouerait sur un code juste.
"""
import io
from decimal import Decimal

import pytest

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


class Cadre:
    def __init__(self, **kw):
        defauts = dict(cle='designation_materiels', page=1, x=50, y=500,
                       largeur=400, hauteur=80, taille=10, gras=False,
                       alignement='left', couleur='#000000', multiligne=True,
                       prefixe='', suffixe='')
        defauts.update(kw)
        self.__dict__.update(defauts)


def _ligne(devis, designation, quantite, unite, prix, ordre=0,
           nature='materiel'):
    from apps.sales.models import QuoteDetailLine
    return QuoteDetailLine.objects.create(
        quote=devis, nature=nature, designation=designation,
        quantity=Decimal(quantite), unit=unite,
        unit_price=Decimal(prix), order=ordre)


def _decode(texte):
    """Le texte d'une chaine PDF, echappements defaits.

    INDISPENSABLE AVANT TOUTE MESURE. Le flux ecrit l'euro « \\200 » et les
    points de suspension « \\205 » : quatre caracteres la ou il n'y en a
    qu'un. Mesurer la forme echappee donnait 61,16 points de large pour
    « 1 000,00 € » au lieu de 47,26 -- et le test accusait un code juste.
    """
    import re

    texte = re.sub(r'\\([0-7]{1,3})',
                   lambda m: chr(int(m.group(1), 8)), texte)
    texte = texte.replace(r'\(', '(').replace(r'\)', ')')
    # CP1252 ET NON LATIN-1. Les polices standard du PDF encodent en
    # WinAnsi, dont les positions 0x80 a 0x9F portent l'euro, les points
    # de suspension et le tiret cadratin -- latin-1 n'y met que des
    # caracteres de commande. Mesurer « \x80 » au lieu de « € » donnait
    # 49,31 points au lieu de 47,26, et le test accusait un code juste.
    return texte.encode('latin-1', 'replace').decode('cp1252', 'replace')


def _cellules_dessinees(cadre, valeurs):
    """Les cellules reellement posees : (abscisse, ordonnee, texte).

    Lues dans le flux DECOMPRESSE de la page -- reportlab compresse, et
    chercher un operateur dans les octets bruts ne trouverait jamais rien.
    """
    import re

    from pypdf import PdfReader

    from apps.sales.quote_pdf import _page_de_texte

    tampon = _page_de_texte([cadre], valeurs, 595, 842)
    flux = PdfReader(tampon).pages[0].get_contents().get_data().decode(
        'latin-1')

    cellules = []
    for x, y, texte in re.findall(
            r'BT 1 0 0 1 ([\d.]+) ([\d.]+) Tm \((.*?)\) Tj', flux):
        cellules.append((float(x), float(y), _decode(texte)))

    taille = re.findall(r'/F1 ([\d.]+) Tf', flux)
    return cellules, float(taille[-1]) if taille else 0.0


def _largeur(texte, taille, police='Helvetica'):
    """La largeur que reportlab a donnee a ce texte, en points.

    Mesuree avec la meme fonction que le dessin : toute autre estimation
    ferait echouer les tests d'alignement sur un code juste, Helvetica
    n'etant pas a chasse fixe.
    """
    from reportlab.pdfbase.pdfmetrics import stringWidth
    return stringWidth(texte, police, taille)


def _par_rang(cellules):
    """Les cellules regroupees par ligne, de haut en bas."""
    rangs = {}
    for x, y, texte in cellules:
        rangs.setdefault(y, []).append((x, texte))
    return [sorted(rangs[y]) for y in sorted(rangs, reverse=True)]


def _valeurs(devis):
    from apps.sales.quote_pdf import valeurs_du_devis
    return valeurs_du_devis(devis)


# ─── 1. L'ALIGNEMENT, MESURE SUR LE PDF ──────────────────────────────────────

def test_les_quantites_sont_alignees_entre_elles(devis):
    """LE TEST CENTRAL : trois quantites de largeurs differentes.

    « 2 », « 40 » et « 137,5 » n'ont pas la meme largeur en Helvetica. Si
    le bloc etait du texte libre, leurs abscisses suivraient la longueur
    de la designation -- ici volontairement tres inegale.
    """
    _ligne(devis, 'Carrelage', '40', 'm2', '25', ordre=1)
    _ligne(devis, 'Plinthe assortie grand format', '137.5', 'ml', '6.4',
           ordre=2)
    _ligne(devis, 'Croisillon', '2', 'sac', '3.2', ordre=3)

    cellules, taille = _cellules_dessinees(Cadre(), _valeurs(devis))
    rangs = _par_rang(cellules)
    assert len(rangs) == 3

    bords = {round((x + _largeur(texte, taille)), 2)
             for rang in rangs for x, texte in [rang[1]]}
    assert len(bords) == 1, f'les quantites ne sont pas alignees : {bords}'


def test_les_unites_sont_alignees_entre_elles(devis):
    """Calees a GAUCHE de leur colonne : « m2 » et « sac » commencent au
    meme endroit, la ou un calage a droite les collerait au nombre qui
    precede."""
    _ligne(devis, 'Carrelage', '40', 'm2', '25', ordre=1)
    _ligne(devis, 'Croisillon', '2', 'sac', '3.2', ordre=2)

    cellules, _ = _cellules_dessinees(Cadre(), _valeurs(devis))
    rangs = _par_rang(cellules)
    abscisses = {round(rang[2][0], 2) for rang in rangs}
    assert len(abscisses) == 1, f'les unites ne sont pas alignees : {abscisses}'


@pytest.mark.parametrize('colonne,nom', [(3, 'prix unitaire'), (4, 'total')])
def test_les_montants_sont_alignes_entre_eux(devis, colonne, nom):
    _ligne(devis, 'Carrelage', '40', 'm2', '25', ordre=1)
    _ligne(devis, 'Plinthe', '137.5', 'ml', '6.4', ordre=2)
    _ligne(devis, 'Croisillon', '2', 'sac', '3.2', ordre=3)

    cellules, taille = _cellules_dessinees(Cadre(), _valeurs(devis))
    rangs = _par_rang(cellules)
    bords = {round(rang[colonne][0] + _largeur(rang[colonne][1], taille), 2)
             for rang in rangs}
    assert len(bords) == 1, f'le {nom} n\'est pas aligne : {bords}'


def test_les_cinq_colonnes_sont_dans_l_ordre_annonce(devis):
    """Designation, quantite, unite, prix unitaire, total -- de gauche a
    droite, et c'est l'ordre que l'exploitant a demande."""
    _ligne(devis, 'Carrelage', '40', 'm2', '25', ordre=1)

    cellules, _ = _cellules_dessinees(Cadre(), _valeurs(devis))
    rang = _par_rang(cellules)[0]
    assert [texte for _, texte in rang][:3] == ['Carrelage', '40', 'm2']
    abscisses = [x for x, _ in rang]
    assert abscisses == sorted(abscisses)
    assert len(rang) == 5


def test_les_colonnes_ne_sont_pas_empilees_au_meme_endroit(devis):
    """La garde qui attrape un alignement « parfait » mais faux.

    Cinq cellules posees a la meme abscisse seraient alignees entre elles
    sur chaque colonne -- et illisibles. Le test precedent ne le verrait
    pas.
    """
    _ligne(devis, 'Carrelage', '40', 'm2', '25', ordre=1)

    cellules, _ = _cellules_dessinees(Cadre(), _valeurs(devis))
    abscisses = {round(x, 1) for x, _, _ in cellules}
    assert len(abscisses) == 5


def test_le_total_est_cale_sur_le_bord_droit_du_cadre(devis):
    """C'est de la droite du cadre que partent les colonnes : les poser
    depuis la gauche ferait dependre leur place de la designation la plus
    longue, donc du devis."""
    _ligne(devis, 'Carrelage', '40', 'm2', '25', ordre=1)

    cadre = Cadre(x=50, largeur=400)
    cellules, taille = _cellules_dessinees(cadre, _valeurs(devis))
    x, _, texte = cellules[-1]
    assert round(x + _largeur(texte, taille)) == 450


def test_un_cadre_plus_large_ecarte_les_colonnes(devis):
    """Preuve que la largeur du cadre commande vraiment la mise en page."""
    _ligne(devis, 'Carrelage', '40', 'm2', '25', ordre=1)
    valeurs = _valeurs(devis)

    etroit, _ = _cellules_dessinees(Cadre(largeur=300), valeurs)
    large, _ = _cellules_dessinees(Cadre(largeur=500), valeurs)
    assert large[-1][0] > etroit[-1][0]


def test_deux_colonnes_voisines_ne_se_chevauchent_jamais(devis):
    """LA GARDE QUI MANQUAIT AUX AUTRES.

    Les tests d'alignement comparent les bords droits -- or
    `drawRightString` aligne a droite QUOI QU'IL ARRIVE, meme si la
    colonne a ete dimensionnee n'importe comment. Des colonnes trop
    etroites restent donc parfaitement alignees entre elles, et se
    chevauchent.

    Le decor est choisi pour casser une largeur devinee au nombre de
    caracteres : « m² » fait deux caracteres mais pres de quatorze points
    de large, et les quantites vont de « 2 » a « 1 137,5 » -- une largeur
    prise sur la PREMIERE ligne serait trop etroite pour la derniere.
    """
    _ligne(devis, 'Carrelage', '2', 'm²', '25', ordre=1)
    _ligne(devis, 'Plinthe assortie', '1137.5', 'ml', '1234.56', ordre=2)
    _ligne(devis, 'Croisillon', '48', 'sachet', '3.2', ordre=3)

    cellules, taille = _cellules_dessinees(Cadre(largeur=460), _valeurs(devis))
    for rang in _par_rang(cellules):
        for (x, texte), (suivant, _) in zip(rang, rang[1:]):
            fin = x + _largeur(texte, taille)
            assert fin <= suivant, (
                f'« {texte} » deborde sur la colonne suivante '
                f'({fin:.2f} > {suivant:.2f})')


def test_une_gouttiere_separe_les_colonnes(devis):
    """Des colonnes qui se touchent exactement se lisent comme un seul
    nombre : « 1 137,5ml » au lieu de « 1 137,5  ml »."""
    _ligne(devis, 'Carrelage', '2', 'm²', '25', ordre=1)
    _ligne(devis, 'Plinthe assortie', '1137.5', 'ml', '1234.56', ordre=2)

    cellules, taille = _cellules_dessinees(Cadre(largeur=460), _valeurs(devis))
    ecarts = []
    for rang in _par_rang(cellules):
        for (x, texte), (suivant, _) in zip(rang, rang[1:]):
            ecarts.append(suivant - (x + _largeur(texte, taille)))
    assert min(ecarts) > 0.5, f'colonnes collees : {min(ecarts):.2f} point'


def test_le_total_dit_ce_que_le_devis_affiche_et_ne_le_recalcule_pas(
        entreprise, acheteur):
    """Le total de la ligne est LU, jamais reconstruit.

    `BTPQuote.calculate_totals` additionne les `total_ht` des lignes :
    c'est ce chiffre-la qui fait le total du devis, et donc celui que le
    client additionnera. Un PDF qui recalculerait quantite x prix
    imprimerait des lignes dont la somme ne ferait pas le total affiche
    en bas -- sans qu'aucune ligne paraisse fausse.

    Le desaccord est provoque par un `update()`, qui court-circuite
    `save()` : c'est le seul moyen de faire diverger les deux, et c'est
    exactement ce qui arriverait a une migration ou un script de reprise.
    """
    from apps.btp.devis_pdf import valeurs_du_devis_btp
    from apps.btp.models import BTPQuote, BTPQuoteLine
    from apps.sales.quote_pdf import SEPARATEUR_COLONNE

    quote = BTPQuote.objects.create(
        company=entreprise, customer=acheteur, number='DEVBTP-0003')
    ligne = BTPQuoteLine.objects.create(
        quote=quote, description='Carrelage', quantity=Decimal('40'),
        unit='m2', unit_price=Decimal('25'), order=1)
    BTPQuoteLine.objects.filter(pk=ligne.pk).update(total_ht=Decimal('900'))

    bloc = valeurs_du_devis_btp(quote)['designation_fournitures']
    assert bloc.split(SEPARATEUR_COLONNE)[4] == '900,00\u00a0\u20ac'


def test_le_total_calcule_ne_passe_jamais_par_un_flottant():
    """Le chemin de REPLI, celui des lignes sans total stocke.

    LE COUPLE N'EST PAS CHOISI AU HASARD. Passer par un flottant tout en
    repassant par `Decimal(str(...))` est presque toujours sans effet :
    `str()` rend le plus court decimal qui se relit a l'identique, et
    l'arrondi au centime efface le reste. Une recherche sur 400 000
    tirages (quantites a trois decimales, prix a quatre) n'a trouve que
    cinq divergences -- dont celle-ci.

    « Presque toujours » n'est pas « toujours », et l'ecart est d'un
    centime sur une ligne de devis : 50 x 2 810,0417 fait exactement
    140 502,085, que l'arrondi au pair ramene a 140 502,08. Le flottant,
    lui, tombe juste au-dessus et donne 140 502,09.
    """
    from apps.sales.quote_pdf import _format_montant, _total_de_la_ligne

    class LigneSansTotal:
        quantity = Decimal('50')
        unit_price = Decimal('2810.0417')

    total = _total_de_la_ligne(LigneSansTotal())
    assert isinstance(total, Decimal)
    assert _format_montant(total) == '140\u00a0502,08'


def test_la_largeur_d_une_colonne_est_mesuree_et_non_devinee():
    """Helvetica n'est pas a chasse fixe.

    Une largeur estimee d'apres le nombre de caracteres tient par chance
    sur les chiffres -- leur chasse vaut 0,556 em, proche d'une moyenne
    -- et se trompe sur les lettres : « m\u00b2 » fait deux caracteres et pres
    de quatorze points de large a 10 points. La gouttiere absorbe la
    petite erreur, et c'est bien le probleme : le defaut ne se verrait
    qu'au-dela, sur une unite inhabituelle, et sur un seul devis.

    On compare donc la largeur calculee a celle que reportlab donne --
    la meme fonction que celle du dessin, puisque c'est elle qui fait foi.
    """
    from reportlab.pdfbase.pdfmetrics import stringWidth
    from reportlab.pdfgen import canvas

    from apps.sales.quote_pdf import _largeur_des_colonnes

    feuille = canvas.Canvas(io.BytesIO())
    lignes = [
        ['Carrelage', '2', 'm\u00b2', '25,00', '50,00'],
        ['Plinthe assortie grand format', '1137,5', 'sachet',
         '1\u00a0234,56', '1\u00a0404\u00a0392,00'],
    ]
    largeurs = _largeur_des_colonnes(feuille, 'Helvetica', lignes, 10)

    assert len(largeurs) == 5
    for index, largeur in enumerate(largeurs):
        attendu = max(stringWidth(ligne[index], 'Helvetica', 10)
                      for ligne in lignes)
        assert largeur == pytest.approx(attendu), (
            f'colonne {index} : {largeur:.2f} au lieu de {attendu:.2f}')


# ─── 2. CE QUI DOIT RESTER VRAI ──────────────────────────────────────────────

def test_une_designation_trop_longue_est_coupee_et_non_debordee(devis):
    """Un debordement se voit et se corrige -- sauf ici : la designation
    entrerait dans la colonne des quantites, et l'on lirait un tableau
    faux plutot qu'un texte trop long."""
    _ligne(devis, 'Carrelage gres cerame rectifie grand format pose collee '
                  'double encollage sur chape anhydrite fluide',
           '40', 'm2', '25', ordre=1)

    cellules, taille = _cellules_dessinees(Cadre(largeur=260), _valeurs(devis))
    rang = _par_rang(cellules)[0]
    designation, quantite = rang[0], rang[1]
    assert designation[1].endswith('…')
    fin_designation = designation[0] + _largeur(designation[1], taille)
    assert fin_designation <= quantite[0]


def test_un_bloc_sans_colonne_garde_le_chemin_du_texte_libre(devis):
    """Les taches principales sont une liste, pas un tableau : les faire
    passer par le tableau les mettrait toutes en premiere colonne, avec
    quatre colonnes vides a droite."""
    from apps.sales.quote_pdf import _colonnes_du_detail

    assert _colonnes_du_detail('Depose\nCarrelage\nJoints') is None
    assert _colonnes_du_detail('Carrelage\t40\tm2') is not None


def test_les_taches_principales_s_impriment_toujours_une_par_ligne(devis):
    devis.taches_principales = 'Depose\nCarrelage\nJoints'
    devis.save(update_fields=['taches_principales'])

    cadre = Cadre(cle='taches_principales', largeur=400, hauteur=80)
    cellules, _ = _cellules_dessinees(cadre, _valeurs(devis))
    assert [texte for _, _, texte in cellules] == [
        'Depose', 'Carrelage', 'Joints']
    # Une seule colonne : toutes a la meme abscisse.
    assert len({round(x, 2) for x, _, _ in cellules}) == 1


def test_le_bloc_se_reduit_pour_tenir_dans_le_cadre(devis):
    """Un cadre etroit reduit la police plutot que de deborder, comme le
    faisait deja le texte libre."""
    for index in range(1, 7):
        _ligne(devis, f'Article {index} a designation assez longue',
               '137.5', 'ml', '1234.56', ordre=index)

    _, grande = _cellules_dessinees(Cadre(hauteur=200, largeur=500),
                                    _valeurs(devis))
    _, petite = _cellules_dessinees(Cadre(hauteur=40, largeur=200),
                                    _valeurs(devis))
    assert petite < grande


def test_un_cadre_a_une_seule_ligne_n_imprime_pas_de_tabulation(devis):
    """Une tabulation dessinee par reportlab ne produit RIEN : deux
    colonnes collees, sans que l'ecran ne le signale."""
    _ligne(devis, 'Carrelage', '40', 'm2', '25', ordre=1)

    cadre = Cadre(multiligne=False, largeur=400)
    cellules, _ = _cellules_dessinees(cadre, _valeurs(devis))
    textes = [texte for _, _, texte in cellules]
    assert len(textes) == 1
    assert '\t' not in textes[0]
    assert 'Carrelage' in textes[0] and '40' in textes[0]


def test_chaque_nature_garde_son_propre_tableau(devis):
    _ligne(devis, 'Carrelage', '40', 'm2', '25', ordre=1, nature='materiel')
    _ligne(devis, 'Colle', '12', 'sac', '18.5', ordre=1, nature='fourniture')

    valeurs = _valeurs(devis)
    materiels, _ = _cellules_dessinees(Cadre(), valeurs)
    fournitures, _ = _cellules_dessinees(
        Cadre(cle='designation_fournitures'), valeurs)
    assert 'Carrelage' in [t for _, _, t in materiels]
    assert 'Carrelage' not in [t for _, _, t in fournitures]
    assert 'Colle' in [t for _, _, t in fournitures]


# ─── 3. LE DEVIS BTP PASSE PAR LE MEME CADRE ─────────────────────────────────

def test_le_devis_btp_aligne_ses_colonnes_de_la_meme_facon(entreprise,
                                                           acheteur):
    """L'adaptateur BTP nourrit le meme moteur : si les colonnes
    s'alignaient d'un cote et pas de l'autre, c'est qu'un second chemin
    de dessin se serait glisse quelque part."""
    from apps.btp.devis_pdf import valeurs_du_devis_btp
    from apps.btp.models import BTPQuote, BTPQuoteLine

    quote = BTPQuote.objects.create(
        company=entreprise, customer=acheteur, number='DEVBTP-0001')
    BTPQuoteLine.objects.create(quote=quote, description='Carrelage',
                                quantity=Decimal('40'), unit='m2',
                                unit_price=Decimal('25'), order=1)
    BTPQuoteLine.objects.create(quote=quote, description='Croisillon',
                                quantity=Decimal('2'), unit='sac',
                                unit_price=Decimal('3.2'), order=2)

    cadre = Cadre(cle='designation_fournitures')
    cellules, taille = _cellules_dessinees(cadre, valeurs_du_devis_btp(quote))
    rangs = _par_rang(cellules)
    assert len(rangs) == 2
    bords = {round(rang[1][0] + _largeur(rang[1][1], taille), 2)
             for rang in rangs}
    assert len(bords) == 1


def test_le_total_de_la_ligne_btp_vient_du_champ_stocke(entreprise, acheteur):
    """`BTPQuoteLine.total_ht` est un champ, pas un calcul : c'est lui qui
    fait foi ailleurs dans l'ecran, et le PDF doit dire la meme chose."""
    from apps.btp.devis_pdf import valeurs_du_devis_btp
    from apps.btp.models import BTPQuote, BTPQuoteLine
    from apps.sales.quote_pdf import SEPARATEUR_COLONNE

    quote = BTPQuote.objects.create(
        company=entreprise, customer=acheteur, number='DEVBTP-0002')
    ligne = BTPQuoteLine.objects.create(
        quote=quote, description='Carrelage', quantity=Decimal('40'),
        unit='m2', unit_price=Decimal('25'), order=1)

    assert ligne.total_ht == Decimal('1000.00')
    bloc = valeurs_du_devis_btp(quote)['designation_fournitures']
    assert bloc.split(SEPARATEUR_COLONNE)[4] == '1 000,00 €'
