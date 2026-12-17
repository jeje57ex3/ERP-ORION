# -*- coding: utf-8 -*-
"""Les marges de l'entreprise, et comment elles entrent dans un devis.

LE CALCUL, EN TROIS TEMPS

1. LES CHARGES RÉGULIÈRES. Assurances, loyer, véhicules, comptable,
   logiciels : tout ce qui se paie qu'il y ait du travail ou non, et
   qu'aucun chantier ne porte. Chacune est saisie à l'échéance que
   l'entreprise reçoit (650 € par mois, 1 840 € par an) et annualisée ici.

2. LE TAUX DE FRAIS GÉNÉRAUX. Ces charges rapportées au déboursé annuel
   prévu — ce que l'entreprise compte dépenser dans l'année en matériaux
   et en heures. 42 000 € de charges sur 140 000 € de déboursé : 30 %. Ce
   taux-là ne veut rien dire tout seul, et c'est pourquoi les deux
   chiffres sont demandés ensemble.

3. LE COEFFICIENT DE VENTE. Prix de revient = déboursé × (1 + taux de
   frais généraux). Prix de vente = prix de revient ÷ (1 − marge visée).
   Le coefficient est le rapport du prix de vente au déboursé :

       coefficient = (1 + taux de frais généraux) / (1 − marge visée)

   La marge visée est un pourcentage DU PRIX DE VENTE, pas du déboursé :
   c'est la convention du bâtiment, et c'est elle qui rend le calcul
   cohérent avec un compte de résultat. 30 % de frais généraux et 10 % de
   marge visée donnent 1,30 / 0,90 = 1,444.

CE QUE CE MODULE NE FAIT PAS

Il n'applique rien tout seul. Le coefficient suggéré par le calcul
ci-dessus est AFFICHÉ ; ce sont les deux coefficients saisis par
l'exploitant qui touchent un devis, et eux seuls. Un chiffre qui
s'appliquerait sans avoir été accepté serait la marge cachée que
`reprise_de_chantier` refuse d'inventer — la décision a seulement changé
d'endroit : elle se prend maintenant une fois, sur un écran, au lieu de se
retaper sur chaque devis.

POURQUOI LA MARGE NE FAIT PAS DE LIGNE

Une ligne « Marge 18 % — 4 320 € » sur un devis est une invitation à la
négocier. Le coefficient entre donc dans le PRIX UNITAIRE de chaque
ligne : il est dilué dans l'ensemble, et le client lit des prix, comme
sur n'importe quel devis. C'est `BTPQuoteLine.cost_price` qui garde le
déboursé de la ligne, et c'est lui qui rend la marge relisible en
interne — et l'opération répétable sans se composer avec elle-même.
"""

from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP

from django.db import transaction
from django.utils import timezone

from .models import (
    BTPProject,
    ChargeReguliere,
    CoefficientDeVente,
    ReglagesDeMarge,
)

CENT = Decimal('100')
UN = Decimal('1')

#: Les prix unitaires de devis ont quatre décimales (`BTPQuoteLine.unit_price`).
#: Arrondir au centime écraserait la précision du champ : un article à
#: 0,0875 € l'unité, acheté par milliers, tomberait à 0,09 €.
QUATRE_DECIMALES = Decimal('0.0001')
CENTIME = Decimal('0.01')

#: Les natures de ligne, telles que `devis_pdf` les nomme. Importées et non
#: recopiées : deux jeux de chaînes pour la même idée divergeraient, et une
#: ligne de main-d'œuvre recevrait alors le coefficient des matériaux sans
#: que rien ne le signale.
from .devis_pdf import ACTION as NATURE_MAIN_DOEUVRE  # noqa: E402


def arrondi(montant, pas=QUATRE_DECIMALES):
    """Arrondi commercial, au pas demandé.

    ROUND_HALF_UP et non le défaut de Python (ROUND_HALF_EVEN) : 0,125
    s'arrondit à 0,13 comme l'attend une facture, pas à 0,12.
    """
    return Decimal(montant).quantize(pas, rounding=ROUND_HALF_UP)


# ─── 1. Ce que l'entreprise paie tous les mois ───────────────────────────────

def charges_de_l_entreprise(company):
    """Les charges régulières ACTIVES, de la plus lourde à la plus légère.

    Les inactives sont exclues du total mais restent affichées par l'écran,
    qui les demande séparément : une charge résiliée a existé, et
    l'effacer réécrirait le passé.
    """
    return list(ChargeReguliere.objects.filter(company=company,
                                               is_active=True))


def charges_annuelles(company):
    """Le total annualisé des charges régulières actives.

    La somme est faite en Python et non par la base : l'annualisation
    dépend de `periodicity`, et un `Sum` SQL additionnerait 650 € de loyer
    mensuel avec 1 840 € d'assurance annuelle comme s'ils pesaient
    pareil — 2 490 € au lieu de 9 640 €.
    """
    return sum((charge.montant_annuel for charge in charges_de_l_entreprise(company)),
               Decimal('0'))


def charges_par_famille(company):
    """Le total annuel par famille, de la plus lourde à la plus légère.

    Pour l'écran : savoir que les assurances pèsent 11 000 € et le
    téléphone 900 € dit où regarder quand le coefficient paraît trop haut.
    Un total global ne le dit pas.
    """
    familles = {}
    for charge in charges_de_l_entreprise(company):
        familles.setdefault(charge.category, Decimal('0'))
        familles[charge.category] += charge.montant_annuel
    libelles = dict(ChargeReguliere.CATEGORIES)
    lignes = [{'code': code,
               'libelle': libelles.get(code, code),
               'total': total}
              for code, total in familles.items()]
    lignes.sort(key=lambda ligne: ligne['total'], reverse=True)
    return lignes


def reglages_de_marge(company):
    """La fiche de réglages de l'entreprise, créée si elle manque.

    `get_or_create` et non `filter().first()` : l'écran doit pouvoir
    afficher et enregistrer sans qu'on ait jamais rien saisi. Une fiche
    absente ferait tomber le formulaire sur une entreprise créée avant
    cette fonctionnalité — c'est-à-dire sur toutes.
    """
    fiche, _cree = ReglagesDeMarge.objects.get_or_create(company=company)
    return fiche


def taux_de_frais_generaux(company):
    """Les charges annuelles rapportées au déboursé prévu, ou None.

    None et non zéro quand le déboursé prévu n'est pas renseigné : sans
    lui le taux n'existe pas, il n'est pas nul. Rendre zéro ferait
    afficher « frais généraux : 0 % » à une entreprise qui paie 42 000 €
    d'assurances, et suggérerait un coefficient faux.

    Rendu en pourcentage (30 pour 30 %), comme les champs de saisie :
    deux conventions dans le même module obligent à se demander, à chaque
    lecture, laquelle on tient.
    """
    fiche = reglages_de_marge(company)
    base = fiche.debourse_annuel_prevu or Decimal('0')
    if base <= 0:
        return None
    return arrondi(charges_annuelles(company) / base * CENT, CENTIME)


# ─── 2. Le coefficient que ces chiffres suggèrent ────────────────────────────

def coefficient_suggere(taux_fg, marge_visee):
    """(1 + frais généraux) / (1 − marge visée), ou None si indécidable.

    FONCTION PURE : ni base de données, ni entreprise, ni requête. C'est
    le seul calcul de ce module qui décide d'un nombre, et il doit pouvoir
    se vérifier sur une table de valeurs, sans décor.

    None dans trois cas, et chacun pour une raison différente :

    - `taux_fg is None` : le déboursé prévu n'est pas renseigné, le taux
      n'existe pas. Suggérer un coefficient reviendrait à affirmer que
      l'entreprise n'a aucun frais général.
    - marge visée ≥ 100 % : le dénominateur serait nul ou négatif. Une
      marge de 100 % du prix de vente signifierait un déboursé nul ; à
      120 %, le coefficient deviendrait négatif, donc un prix de vente
      négatif. Mieux vaut ne rien suggérer que suggérer cela.
    - marge visée < 0 : vendre à perte volontairement. Ce n'est pas un
      réglage, c'est une faute de frappe.
    """
    if taux_fg is None:
        return None
    marge = Decimal(marge_visee or 0)
    if marge < 0 or marge >= CENT:
        return None
    numerateur = UN + Decimal(taux_fg) / CENT
    denominateur = UN - marge / CENT
    return arrondi(numerateur / denominateur, Decimal('0.001'))


def marge_impliquee(coefficient, taux_fg):
    """La marge que ce coefficient dégage RÉELLEMENT, en % du prix de vente.

    L'inverse de `coefficient_suggere` : l'exploitant saisit souvent un
    coefficient rond (1,40) plutôt que la suggestion (1,444), et il doit
    pouvoir lire ce que son chiffre à lui laisse une fois les frais
    généraux payés. 1,40 avec 30 % de frais généraux ne laisse pas 10 %
    mais 7,14 % — et c'est précisément le genre d'écart qu'on ne voit
    jamais sans l'afficher.

    Peut être NÉGATIVE, et on la rend telle quelle : un coefficient de
    1,10 avec 30 % de frais généraux vend à perte, et arrondir cela à
    zéro serait mentir.
    """
    if taux_fg is None:
        return None
    coef = Decimal(coefficient or 0)
    if coef <= 0:
        return None
    revient = UN + Decimal(taux_fg) / CENT
    return arrondi((UN - revient / coef) * CENT, CENTIME)


# ─── 3. Quel coefficient s'applique à quel chantier ──────────────────────────

def coefficients_de_l_entreprise(company):
    """Toutes les lignes de coefficient, la ligne « Tous les travaux » en tête.

    L'ordre compte à l'écran : la ligne par défaut est celle qui chiffre la
    majorité des devis, et elle doit se lire en premier. `metier` vide trie
    naturellement avant le reste.
    """
    return list(CoefficientDeVente.objects.filter(company=company)
                .order_by('metier'))


def coefficient_applicable(company, metier=''):
    """La ligne de coefficient qui s'applique à ce métier, ou None.

    DEUX NIVEAUX, dans cet ordre :

    1. la ligne du métier exact, si elle existe ;
    2. la ligne « Tous les travaux » (`metier=''`), sinon.

    Pas de troisième niveau : un coefficient inventé par défaut serait une
    marge que personne n'a décidée. Sans aucune ligne, la fonction rend
    None, et l'appelant n'applique rien — le devis reste au prix de
    revient, et l'écran le dit.

    Une seule requête quand le métier est vide, deux au plus sinon : la
    table compte cinq lignes par entreprise au grand maximum, un
    `select_related` n'aurait rien à précharger.
    """
    metier = (metier or '').strip()
    if metier:
        exact = CoefficientDeVente.objects.filter(
            company=company, metier=metier).first()
        if exact is not None:
            return exact
    return CoefficientDeVente.objects.filter(company=company,
                                             metier='').first()


def coefficient_du_devis(quote):
    """La ligne de coefficient qui s'applique à CE devis.

    Le métier vient du chantier du devis. Un devis sans chantier — une
    vente directe, un dépannage — tombe sur la ligne « Tous les travaux »,
    ce qui est exactement ce qu'elle désigne.
    """
    metier = ''
    if quote.project_id:
        metier = (quote.project.metier or '').strip()
    return coefficient_applicable(quote.company, metier)


# ─── 4. Appliquer la marge au devis, sans y écrire de ligne ──────────────────

@dataclass
class Application:
    """Ce que l'application des coefficients a changé, et ce qu'elle n'a pas pu.

    `sans_debourse` est le seul chiffre qui demande une action : ces
    lignes-là n'ont pas de prix de revient enregistré, donc aucune marge
    calculable. Le coefficient ne les touche pas — les multiplier
    reviendrait à majorer un prix de vente déjà saisi, une deuxième fois à
    chaque passage.
    """

    main_doeuvre: int = 0
    materiaux: int = 0
    sans_debourse: int = 0
    sections: int = 0
    coefficient_main_doeuvre: Decimal = field(default_factory=lambda: Decimal('0'))
    coefficient_materiaux: Decimal = field(default_factory=lambda: Decimal('0'))
    applique: bool = False

    @property
    def total(self):
        return self.main_doeuvre + self.materiaux

    def resume(self):
        """Une phrase pour l'écran, ou une chaîne vide si rien n'a bougé."""
        if not self.applique:
            return ''
        if not self.total:
            return ''
        morceaux = []
        if self.materiaux:
            morceaux.append(
                f'{self.materiaux} '
                f'{"ligne" if self.materiaux == 1 else "lignes"} '
                f'de matériel et fournitures ×{self.coefficient_materiaux}')
        if self.main_doeuvre:
            morceaux.append(
                f'{self.main_doeuvre} '
                f'{"ligne" if self.main_doeuvre == 1 else "lignes"} '
                f"de main-d'œuvre ×{self.coefficient_main_doeuvre}")
        return 'Marge appliquée : ' + ', '.join(morceaux) + '.'

    def avertissements(self):
        alertes = []
        if self.sans_debourse:
            alertes.append(
                f'{self.sans_debourse} '
                f'{"ligne n’a pas de déboursé" if self.sans_debourse == 1 else "lignes n’ont pas de déboursé"} '
                f'enregistré : leur prix est resté tel quel. Renseignez le '
                f'déboursé unitaire de ces lignes pour qu’elles portent '
                f'elles aussi la marge.')
        return alertes


def est_de_la_main_doeuvre(ligne):
    """Vrai si cette ligne reçoit le coefficient main-d'œuvre.

    La nature est résolue par `devis_pdf._nature_de_la_ligne` — la même
    cascade que le PDF imprimé : ce qui est déclaré, puis le catalogue,
    puis l'unité. Deux cascades distinctes pour la même question feraient
    tôt ou tard apparaître une ligne dans le bloc « Main-d'œuvre » du PDF
    tout en recevant le coefficient des matériaux.

    Rend un BOOLÉEN et non le coefficient lui-même : l'appelant a besoin
    des deux choses — quel nombre appliquer, et dans quel compteur ranger
    la ligne. Une fonction qui ne rendait que le coefficient obligeait à
    retrouver la nature en comparant des Decimal, ce qui devient faux dès
    que les deux coefficients portent la même valeur.
    """
    from .devis_pdf import _nature_de_la_ligne
    return _nature_de_la_ligne(ligne) == NATURE_MAIN_DOEUVRE


@transaction.atomic
def appliquer_les_coefficients(quote, coefficient=None):
    """Recalcule chaque prix unitaire du devis depuis son déboursé.

    TOUT OU RIEN. Un devis dont la moitié des lignes porte la nouvelle
    marge et l'autre l'ancienne est pire qu'un devis qu'on n'a pas
    touché : les prix ne se comparent plus entre eux, et rien à l'écran
    ne dirait où la coupure a eu lieu.

    `unit_price = cost_price × coefficient`, jamais
    `unit_price × coefficient` : l'opération part TOUJOURS du déboursé,
    et rend donc le même devis qu'on la lance une fois ou dix. C'est ce
    qui permet de changer un coefficient et de ré-appliquer sans que les
    marges se composent entre elles.

    Les lignes de section ne portent pas de prix : elles sont comptées et
    laissées intactes. Les lignes sans déboursé non plus — voir
    `Application.sans_debourse`.

    `coefficient` est la ligne de `CoefficientDeVente` à employer ; par
    défaut celle du chantier du devis. Sans aucune ligne applicable, rien
    n'est écrit et `applique` reste faux : un devis ne doit pas se voir
    modifié par un réglage qui n'existe pas.
    """
    if coefficient is None:
        coefficient = coefficient_du_devis(quote)
    rapport = Application()
    if coefficient is None:
        return rapport

    coef_mo = Decimal(coefficient.coefficient_main_doeuvre or 0)
    coef_mat = Decimal(coefficient.coefficient_materiaux or 0)
    rapport.coefficient_main_doeuvre = coef_mo
    rapport.coefficient_materiaux = coef_mat
    rapport.applique = True

    # `select_related('material')` : la nature d'une ligne se lit sur son
    # article du catalogue. Sans cela, un devis de cinquante lignes
    # declencherait cinquante requetes de plus -- une par acces a
    # `ligne.material` dans `est_de_la_main_doeuvre`.
    for ligne in quote.lines.select_related('material'):
        if ligne.is_section:
            rapport.sections += 1
            continue
        debourse = Decimal(ligne.cost_price or 0)
        if debourse <= 0:
            rapport.sans_debourse += 1
            continue
        main_doeuvre = est_de_la_main_doeuvre(ligne)
        coef = coef_mo if main_doeuvre else coef_mat
        ligne.unit_price = arrondi(debourse * coef)
        # `save()` complet et non `update_fields` : c'est `save()` qui
        # recalcule `total_ht = quantité × prix unitaire`. Une écriture
        # partielle laisserait le total de l'ancien prix, et le devis
        # afficherait des prix unitaires qui ne font pas son total.
        ligne.save()
        if main_doeuvre:
            rapport.main_doeuvre += 1
        else:
            rapport.materiaux += 1

    quote.coefficient_main_doeuvre = coef_mo
    quote.coefficient_materiaux = coef_mat
    quote.marge_appliquee_le = timezone.now()
    quote.save(update_fields=['coefficient_main_doeuvre',
                              'coefficient_materiaux',
                              'marge_appliquee_le'])
    quote.calculate_totals()
    return rapport


# ─── 5. Relire la marge d'un devis, sans jamais l'imprimer ───────────────────

@dataclass
class MargeDuDevis:
    """Le déboursé, le prix de vente et ce qui reste entre les deux.

    POUR L'ÉCRAN INTERNE UNIQUEMENT. Aucun de ces montants ne part dans le
    PDF : `devis_pdf` construit ses lignes avec `__slots__` et six champs
    nommés un par un, et les trois coûts qu'il imprime viennent des prix
    de VENTE des lignes (voir son en-tête).
    """

    debourse: Decimal = field(default_factory=lambda: Decimal('0'))
    vente: Decimal = field(default_factory=lambda: Decimal('0'))
    lignes_chiffrees: int = 0
    lignes_sans_debourse: int = 0

    @property
    def marge(self):
        """En euros. Peut être négative — un devis peut vendre à perte."""
        return self.vente - self.debourse

    @property
    def taux(self):
        """La marge en % DU PRIX DE VENTE, ou None si rien n'est chiffré.

        En pourcentage du prix de vente, et non du déboursé : c'est la
        convention du bâtiment, celle de `coefficient_suggere`, et celle
        d'un compte de résultat. Deux conventions dans le même écran
        feraient lire 44 % là où il y a 30 %.

        None quand aucune ligne n'a de déboursé : la marge est alors
        inconnue, pas nulle.
        """
        if not self.lignes_chiffrees or self.vente <= 0:
            return None
        return arrondi(self.marge / self.vente * CENT, CENTIME)

    @property
    def partielle(self):
        """Vrai si des lignes échappent au calcul : la marge est sous-estimée.

        Une ligne sans déboursé compte dans la vente et pour zéro dans le
        déboursé : elle gonfle la marge apparente. L'écran doit dire que
        le chiffre est un maximum, pas un résultat.
        """
        return self.lignes_sans_debourse > 0


def marge_du_devis(quote):
    """Ce que ce devis rapporte, ligne à ligne, déboursés en main.

    Ne compte que les lignes qui portent un déboursé pour le déboursé, et
    TOUTES les lignes non-section pour la vente : le total vendu est celui
    du devis, et une marge calculée sur un sous-ensemble du chiffre
    d'affaires ne voudrait rien dire. L'écart est signalé par
    `partielle`.
    """
    resultat = MargeDuDevis()
    for ligne in quote.lines.all():
        if ligne.is_section:
            continue
        quantite = Decimal(ligne.quantity or 0)
        resultat.vente += Decimal(ligne.total_ht or 0)
        debourse = Decimal(ligne.cost_price or 0)
        if debourse > 0:
            resultat.debourse += arrondi(debourse * quantite, CENTIME)
            resultat.lignes_chiffrees += 1
        else:
            resultat.lignes_sans_debourse += 1
    resultat.debourse = arrondi(resultat.debourse, CENTIME)
    resultat.vente = arrondi(resultat.vente, CENTIME)
    return resultat


# ─── 6. Ce que l'écran des marges a besoin de savoir d'un coup ───────────────

def tableau_de_bord(company):
    """Tout ce que la page « Marges et tarifs » affiche, en un appel.

    Rassemblé ici et non dans la vue : la même lecture sert au gabarit et
    aux tests, et une vue qui recalcule à sa façon finit par afficher un
    total que personne ne peut reproduire.
    """
    fiche = reglages_de_marge(company)
    taux = taux_de_frais_generaux(company)
    lignes = coefficients_de_l_entreprise(company)
    detail = []
    for ligne in lignes:
        suggere = coefficient_suggere(taux, ligne.marge_visee)
        detail.append({
            'ligne': ligne,
            'suggere': suggere,
            'marge_main_doeuvre': marge_impliquee(
                ligne.coefficient_main_doeuvre, taux),
            'marge_materiaux': marge_impliquee(
                ligne.coefficient_materiaux, taux),
        })
    return {
        'reglages': fiche,
        'charges': ChargeReguliere.objects.filter(company=company)
                                  .order_by('category', 'label'),
        'charges_annuelles': charges_annuelles(company),
        'charges_par_famille': charges_par_famille(company),
        'taux_frais_generaux': taux,
        'coefficients': detail,
        'metiers': [couple for couple in BTPProject.METIER_CHOICES
                    if couple[0]],
        'familles': ChargeReguliere.CATEGORIES,
        'periodicites': ChargeReguliere.PERIODICITES,
    }
