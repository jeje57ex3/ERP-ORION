# -*- coding: utf-8 -*-
"""Imprimer un devis BTP sur le modèle PDF de l'exploitant.

POURQUOI UN ADAPTATEUR ET NON UN SECOND MOTEUR

`apps/sales/quote_pdf.py` sait déjà poser des valeurs sur un PDF fourni :
la superposition reportlab/pypdf, les cadres, la réduction de police, le
format français des montants, et surtout les pièges déjà payés — l'espace
fine U+202F qui s'imprime en carré noir hors WinAnsi, le calque à zéro
page quand aucun champ ne porte de valeur, le devis d'aperçu sans pk dont
les lignes ne peuvent pas être lues. Réécrire tout cela pour le devis BTP
reviendrait à repayer chacun de ces défauts, sur le document qui part
chez le client.

Ce module ne dessine donc rien. Il PRÉSENTE un `BTPQuote` sous la forme
que `valeurs_du_devis` et `images_du_devis` savent lire : un objet qui
porte les mêmes attributs, et dont les lignes se laissent interroger de
la même façon.

LE PIÈGE QU'IL FALLAIT NE PAS ÉCRIRE

`Quote.cout_materiels`, `cout_fournitures` et `cout_main_oeuvre` sont
documentés « Pour affichage sur le devis » : ils expliquent au CLIENT
comment son prix est composé. Les remplir avec le déboursé du chantier —
`total_fournitures`, `total_main_doeuvre`, qui sont des prix d'ACHAT —
imprimerait le coût de revient sur le document remis au client, et
donnerait la marge à lire. Ces trois montants viennent donc des LIGNES DU
DEVIS, c'est-à-dire de prix de vente.
"""

from decimal import Decimal

from apps.sales.models import QuoteDetailLine

from . import reprise_de_chantier

#: Les trois natures, telles que le moteur PDF les attend.
MATERIEL = 'materiel'
FOURNITURE = 'fourniture'
ACTION = 'action'

NATURE_PAR_DEFAUT = FOURNITURE
"""Où vont les lignes qu'aucun article ne classe.

TOUTE ligne non-section reçoit une nature, et c'est la propriété qui
compte : les trois coûts imprimés s'additionnent alors EXACTEMENT au
total HT du devis. Trois montants qui ne font pas le total, sur un
document remis au client, se lisent comme une erreur de calcul — et
personne ne saura dire laquelle des trois est fausse.

« Fourniture » plutôt que « matériel » pour ce reste : l'écran du
chantier s'appelle « Fournitures et matériel », et une ligne tapée à la
main sur un devis BTP est plus souvent un consommable qu'un équipement.
"""


def _nature_de_la_ligne(ligne):
    """La nature d'une ligne de devis BTP, du plus sûr au moins sûr.

    1. CE QUI EST DÉCLARÉ. `nature_detail` est une décision de
       l'exploitant : elle l'emporte sur toute déduction, y compris sur
       le catalogue. C'est le seul moyen de ranger une ligne de
       main-d'œuvre tapée à la main — « exécution de finitions
       verticales, 30 ML » — ailleurs que dans les fournitures.
    2. CE QUE DIT LE CATALOGUE. `BTPQuoteLine` porte ce que `QuoteLine`
       n'a pas : un article, et donc son `kind`. C'est ce qui rend ici
       légitime une déduction que le devis Ventes s'interdit. Une action
       du catalogue EST de la main-d'œuvre : son `sale_price` est « le
       taux facturé » (voir `Material.KIND_CHOICES`).
    3. CE QUE DIT L'UNITÉ. Pour les lignes écrites avant que la nature
       existe : des heures reprises d'un chantier portent l'unité « h ».
       Sans ce repli, tous les devis déjà enregistrés verraient leur
       main-d'œuvre repasser dans les fournitures.
    4. À DÉFAUT, fourniture — voir `NATURE_PAR_DEFAUT`.
    """
    declaree = (getattr(ligne, 'nature_detail', '') or '').strip()
    if declaree:
        return declaree

    article = ligne.material
    if article is not None:
        nature = QuoteDetailLine.NATURE_DEPUIS_KIND.get(article.kind)
        if nature:
            return nature
    # Les heures reprises du chantier n'ont pas d'article : c'est leur
    # unité qui les désigne, et c'est celle que la reprise écrit.
    if (ligne.unit or '').strip().lower() == reprise_de_chantier.UNITE_HEURE:
        return ACTION
    return NATURE_PAR_DEFAUT


def _lieu_du_chantier(project):
    """L'adresse des travaux sur une seule ligne.

    `BTPProject.address` est un TextField : il contient des retours à la
    ligne, et le cadre « Lieu du chantier » est une ligne simple. Un
    retour non traité y serait imprimé tel quel par reportlab, au mieux
    comme un espace, au pire comme un glyphe.
    """
    if project is None:
        return ''
    adresse = ' '.join((project.address or '').split())
    parties = [p for p in (adresse, project.zip_code or '',
                           project.city or '') if p]
    return ', '.join(parties)


def _delais(project):
    """Les délais en clair, déduits des dates du chantier.

    Le champ attendu est une phrase (« 3 semaines à compter de la
    commande »), pas une date : on écrit donc une phrase, et rien du tout
    si le chantier ne porte aucune date — un cadre vide ne s'imprime pas,
    là où « Du None au None » partirait chez le client.
    """
    if project is None:
        return ''
    debut, fin = project.start_date, project.end_date
    if debut and fin:
        return f'Du {debut:%d/%m/%Y} au {fin:%d/%m/%Y}'
    if debut:
        return f'À compter du {debut:%d/%m/%Y}'
    if fin:
        return f'Jusqu’au {fin:%d/%m/%Y}'
    return ''


def _taches_principales(project):
    """Les étapes du planning, une par ligne.

    Le cadre demande « une tâche par ligne » : les étapes du chantier sont
    exactement cela, déjà saisies et déjà ordonnées.
    """
    if project is None:
        return ''
    return '\n'.join(
        etape.name for etape in project.plan_steps.all() if etape.name)


class _LigneDeDetail:
    """Une ligne telle que `_detail_des_lignes` la lit.

    `total_ht` EN FAIT PARTIE, et l'oublier coutait cher : le moteur
    retombe alors sur quantite x prix unitaire, c'est-a-dire sur un
    recalcul. Or c'est `BTPQuoteLine.total_ht` -- un champ, pas un calcul
    -- que `BTPQuote.calculate_totals` additionne pour faire le total du
    devis. Les deux chiffres s'accordent presque toujours ; le jour ou ils
    divergent, le PDF imprimerait des lignes dont la somme ne ferait pas
    le total affiche en bas, sans qu'aucune ligne paraisse fausse.
    """

    __slots__ = ('nature', 'designation', 'quantity', 'unit', 'unit_price',
                 'total_ht')

    def __init__(self, nature, designation, quantity, unit, unit_price,
                 total_ht):
        self.nature = nature
        self.designation = designation
        self.quantity = quantity
        self.unit = unit
        self.unit_price = unit_price
        self.total_ht = total_ht


class _LigneFacturee:
    """Une ligne telle que `_taux_tva_appliques` la lit.

    `line_type` n'existe pas sur `BTPQuoteLine` : une section y est un
    booléen. La traduction importe — le moteur écarte les sous-totaux
    précisément pour qu'un taux par défaut n'apparaisse pas comme un taux
    réellement appliqué.
    """

    __slots__ = ('line_type', 'vat_rate')

    def __init__(self, line_type, vat_rate):
        self.line_type = line_type
        self.vat_rate = vat_rate


class _Lignes:
    """Le strict nécessaire d'un gestionnaire de relation : `.all()`."""

    __slots__ = ('_lignes',)

    def __init__(self, lignes):
        self._lignes = list(lignes)

    def all(self):
        return self._lignes


class DevisBTPPourImpression:
    """Un devis BTP présenté comme le moteur PDF l'attend.

    Les attributs sont figés à la construction, et c'est voulu : le moteur
    les lit plusieurs fois, et une valeur recalculée entre deux lectures
    ferait un document incohérent avec lui-même.
    """

    def __init__(self, quote):
        self.pk = quote.pk
        self.devis = quote
        project = quote.project

        self.number = quote.number or ''
        self.issue_date = quote.issue_date
        self.validity_date = quote.validity_date
        self.customer = quote.customer
        self.subject = quote.subject or ''

        # `BTPQuote` n'a pas de commercial : l'auteur fait office, et c'est
        # la même règle que dans le devis Ventes quand le champ est vide.
        self.salesperson = None
        self.created_by = quote.created_by

        # Le métier du chantier EST son type : le moteur n'imprime que le
        # libellé, jamais le code.
        self._type_de_chantier = (project.metier or '') if project else ''
        self._type_de_chantier_libelle = (
            project.get_metier_display() if project and project.metier else '')

        self.lieu_du_chantier = _lieu_du_chantier(project)
        self.delais = _delais(project)
        self.taches_principales = _taches_principales(project)

        # `BTPQuote` ne porte pas de délai de paiement. Le cadre reste
        # vide plutôt que d'annoncer un délai que personne n'a accordé.
        self.payment_terms = ''

        self.total_ht = quote.total_ht
        self.total_tva = quote.total_tva
        self.total_ttc = quote.total_ttc

        lignes = list(quote.lines.all()) if quote.pk else []
        prestations = [l for l in lignes if not l.is_section]

        self.lines = _Lignes(
            _LigneFacturee('subtotal' if l.is_section else 'product',
                           l.vat_rate)
            for l in lignes)

        detail, couts = [], {MATERIEL: Decimal('0'),
                             FOURNITURE: Decimal('0'),
                             ACTION: Decimal('0')}
        for ligne in prestations:
            nature = _nature_de_la_ligne(ligne)
            couts[nature] += Decimal(str(ligne.total_ht or 0))
            detail.append(_LigneDeDetail(
                nature=nature,
                # La désignation est un TextField : repliée sur une ligne,
                # comme le lieu du chantier, pour la même raison.
                designation=' '.join((ligne.description or '').split()),
                quantity=ligne.quantity,
                unit=ligne.unit or '',
                unit_price=ligne.unit_price,
                total_ht=ligne.total_ht))
        self.detail_lines = _Lignes(detail)

        self.cout_materiels = couts[MATERIEL]
        self.cout_fournitures = couts[FOURNITURE]
        self.cout_main_oeuvre = couts[ACTION]

    def get_type_de_chantier_display(self):
        return self._type_de_chantier_libelle

    @property
    def type_de_chantier(self):
        return self._type_de_chantier


def valeurs_du_devis_btp(quote):
    """Les valeurs imprimables d'un devis BTP, pour un test ou un aperçu."""
    from apps.sales.quote_pdf import valeurs_du_devis
    return valeurs_du_devis(DevisBTPPourImpression(quote))


def remplir_le_modele(quote, template, champs=None):
    """Le PDF du devis BTP, posé sur le modèle de l'exploitant.

    Lève `ModeleDevisError` comme son homologue des ventes : la vue
    affiche le message tel quel, et le devis n'est pas produit à moitié.
    """
    from apps.sales.quote_pdf import remplir_modele
    return remplir_modele(DevisBTPPourImpression(quote), template,
                          champs=champs)
