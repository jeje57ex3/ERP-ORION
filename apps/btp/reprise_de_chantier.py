# -*- coding: utf-8 -*-
"""Reprendre sur un devis ce que le chantier a déjà enregistré.

POURQUOI CE MODULE EXISTE

Un chantier porte trois listes que quelqu'un a déjà saisies, ligne à
ligne : les fournitures achetées, la main-d'œuvre passée, et les étapes
du planning. Jusqu'ici un devis créé sur ce chantier repartait d'une
page blanche : il fallait retaper les mêmes désignations, les mêmes
quantités, les mêmes unités. Retaper, c'est se tromper — et c'est
surtout oublier la moitié des lignes.

CE QU'IL NE FAIT PAS, ET C'EST DÉLIBÉRÉ

Il ne décide d'aucun prix de vente. Un chantier enregistre ce qu'on
PAIE ; un devis dit ce qu'on FACTURE. Les deux ne sont jamais le même
nombre, et aucun coefficient caché ne doit les relier dans le dos de
l'exploitant. Le module reprend donc le prix de vente du catalogue
quand l'article en a un, à défaut recopie le prix d'achat — et le
DIT, en comptant les lignes concernées pour que l'écran puisse
avertir. Une marge inventée ici serait une marge que personne n'a
décidée.

CE QUI A CHANGÉ : LE DÉBOURSÉ EST MAINTENANT ENREGISTRÉ

Chaque ligne reprise porte désormais son `cost_price` — ce que la
ligne coûte réellement : le prix payé pour une fourniture, le taux de
revient pour une heure. La phrase ci-dessus reste vraie mot pour
mot : ce module n'applique toujours AUCUN coefficient. Il se contente
de ne plus perdre le coût, de sorte que `apps/btp/marges.py` puisse
appliquer, sur demande explicite, les coefficients que l'exploitant a
saisis une fois pour toutes sur l'écran « Marges et tarifs ».

La différence tient en un mot : la marge n'est pas inventée ici, elle
est DÉCIDÉE ailleurs, sur un écran, et appliquée quand on le demande.
Sans ce déboursé, l'appliquer reviendrait à majorer un prix de vente
déjà majoré — autant de fois qu'on presse le bouton.

Il n'enregistre rien non plus tant que `reprendre_le_chantier` n'est
pas appelé : `lignes_du_chantier` construit des objets en mémoire. Cela
rend la décision vérifiable sans base de données, exactement comme
`fiscal_pt.regime_tva`.
"""

from dataclasses import dataclass
from decimal import Decimal

from .models import BTPQuoteLine

# Les intitulés des trois sections. Constantes, parce qu'un test, un
# gabarit et un message doivent parler du même libellé : trois chaînes
# recopiées finissent toujours par diverger d'une majuscule.
SECTION_FOURNITURES = 'Fournitures et matériel'
SECTION_MAIN_DOEUVRE = "Main-d'œuvre"
SECTION_ETAPES = 'Étapes du chantier'

UNITE_HEURE = 'h'
UNITE_ETAPE = 'forfait'

NATURE_MAIN_DOEUVRE = 'action'
"""Le bloc du devis imprime ou vont les heures et les etapes.

Lu sur le modele plutot qu'ecrit ici : une seconde chaine « action »
recopiee divergerait le jour ou les natures changeraient de code, et la
ligne tomberait alors silencieusement dans le bloc par defaut.
"""
assert NATURE_MAIN_DOEUVRE in dict(BTPQuoteLine.NATURES)


def taux_de_vente_par_defaut():
    """Le taux de TVA d'une ligne de devis, lu sur le modèle.

    Pas un 20 écrit ici : le jour où la maison change son taux par
    défaut, une deuxième valeur recopiée dans ce module continuerait à
    sortir l'ancienne, sur des devis déjà imprimés.
    """
    return BTPQuoteLine._meta.get_field('vat_rate').default


def _pluriel(nombre, singulier, pluriel):
    return singulier if nombre <= 1 else pluriel


@dataclass
class Reprise:
    """Ce qui a été repris, et ce qu'il reste à faire à la main.

    Les compteurs servent aux messages de l'écran. `au_prix_d_achat`
    n'est pas un détail : c'est le seul endroit où l'on apprend qu'une
    ligne part à prix coûtant.
    """

    fournitures: int = 0
    main_doeuvre: int = 0
    etapes: int = 0
    au_prix_d_achat: int = 0

    @property
    def total(self):
        """Les lignes de prestation, sections exclues.

        Les sections ne sont pas comptées : elles portent un intitulé,
        pas une prestation. Les additionner ferait annoncer « 9 lignes
        reprises » pour six achats et trois titres.
        """
        return self.fournitures + self.main_doeuvre + self.etapes

    def resume(self):
        """Une phrase, ou une chaîne vide s'il n'y avait rien à reprendre."""
        morceaux = []
        if self.fournitures:
            morceaux.append(
                f'{self.fournitures} '
                f'{_pluriel(self.fournitures, "fourniture", "fournitures")}')
        if self.main_doeuvre:
            morceaux.append(
                f'{self.main_doeuvre} '
                f'{_pluriel(self.main_doeuvre, "ligne", "lignes")} '
                f"de main-d'œuvre")
        if self.etapes:
            morceaux.append(
                f'{self.etapes} '
                f'{_pluriel(self.etapes, "étape", "étapes")}')
        if not morceaux:
            return ''
        if len(morceaux) == 1:
            liste = morceaux[0]
        else:
            liste = ', '.join(morceaux[:-1]) + ' et ' + morceaux[-1]
        return f'{liste} {_pluriel(self.total, "reprise", "reprises")} du chantier.'

    def avertissements(self, marge_appliquee=False):
        """Ce que l'exploitant doit relire avant d'envoyer le devis.

        Trois avertissements, pas un seul fourre-tout : chacun désigne
        une action différente, et un message qui dit tout ne dit rien.

        `marge_appliquee` TAIT LES DEUX PREMIERS, et c'est nécessaire :
        ils disent « ajoutez votre marge avant d'envoyer le devis ». Si
        les coefficients viennent d'être appliqués, la marge EST ajoutée,
        et afficher les deux messages côte à côte — « marge appliquée :
        12 lignes ×1,35 » et « ajoutez votre marge » — laisserait
        l'exploitant sans savoir lequel croire.

        Le troisième reste dans tous les cas : une étape de planning ne
        porte aucun déboursé, donc aucun coefficient ne peut la chiffrer.
        Elle est à zéro avant comme après.
        """
        alertes = []
        if self.au_prix_d_achat and not marge_appliquee:
            alertes.append(
                f'{self.au_prix_d_achat} '
                f'{_pluriel(self.au_prix_d_achat, "fourniture est reprise", "fournitures sont reprises")} '
                f"à son prix d'achat : aucun prix de vente n'est renseigné "
                f'au catalogue pour '
                f'{_pluriel(self.au_prix_d_achat, "cet article", "ces articles")}. '
                f'Vérifiez la marge avant d’envoyer le devis.')
        if self.main_doeuvre and not marge_appliquee:
            alertes.append(
                "La main-d'œuvre est reprise à son taux de revient, celui "
                'saisi sur le chantier. Ajoutez votre marge avant '
                'd’envoyer le devis.')
        if self.etapes:
            alertes.append(
                f'{self.etapes} '
                f'{_pluriel(self.etapes, "étape est ajoutée", "étapes sont ajoutées")} '
                f'sans prix : une étape de planning ne porte aucun montant, '
                f'il reste à le chiffrer.')
        return alertes


def _prix_de_vente(fourniture):
    """Le prix unitaire à porter au devis, et s'il vient du prix d'achat.

    `Material.sale_price` est le champ dont l'aide dit « Repris dans les
    lignes de devis » : c'est lui qui porte la marge. `unit_price` de la
    fourniture est un PRIX D'ACHAT — le mettre au devis vend à prix
    coûtant. On ne s'en sert qu'en dernier recours, et le second membre
    du couple est là pour que l'écran le signale.
    """
    article = fourniture.material
    if article is not None and article.sale_price:
        return article.sale_price, False
    return (fourniture.unit_price or Decimal('0')), True


def lignes_du_chantier(project, fournitures=True, main_doeuvre=True,
                       etapes=True, depart=0):
    """Construit les lignes de devis d'un chantier, SANS rien enregistrer.

    Renvoie `(lignes, reprise)`. Les lignes sont des `BTPQuoteLine` non
    sauvegardées et sans devis : c'est l'appelant qui les rattache. Rien
    n'est écrit ici, ce qui permet de vérifier la décision — l'ordre, les
    sections, les prix — sans toucher à la base.

    `depart` est le dernier numéro d'ordre déjà utilisé : les lignes
    reprises se rangent à la suite, jamais au rang 0, sans quoi elles
    s'empileraient toutes au même endroit.
    """
    lignes = []
    reprise = Reprise()
    ordre = depart

    def _section(intitule):
        nonlocal ordre
        ordre += 1
        return BTPQuoteLine(description=intitule, is_section=True,
                            order=ordre, quantity=0, unit_price=0, unit='')

    if fournitures:
        # Du plus ancien au plus récent : l'ordre d'un devis est
        # chronologique, alors que l'écran des achats montre les derniers
        # d'abord. Reprendre l'ordre d'affichage mettrait le devis à
        # l'envers.
        achats = list(project.supplies.order_by('purchase_date', 'id'))
        if achats:
            lignes.append(_section(SECTION_FOURNITURES))
            for achat in achats:
                prix, au_prix_d_achat = _prix_de_vente(achat)
                if au_prix_d_achat:
                    reprise.au_prix_d_achat += 1
                ordre += 1
                lignes.append(BTPQuoteLine(
                    material=achat.material,
                    # Laissee vide : une ligne qui porte un article suit
                    # son catalogue. Voir BTPQuoteLine.nature_detail.
                    description=achat.description,
                    unit=achat.unit or 'u',
                    quantity=achat.quantity or 0,
                    unit_price=prix,
                    # LE PRIX PAYÉ, et non celui du catalogue. Un achat
                    # d'appoint se négocie, se solde ou se paie plus cher
                    # qu'au tarif : c'est `ProjectSupply.unit_price` qui
                    # porte la facture en main, et c'est sur lui que la
                    # marge de CE chantier se mesure.
                    cost_price=achat.unit_price or 0,
                    vat_rate=achat.vat_rate,
                    order=ordre))
                reprise.fournitures += 1

    if main_doeuvre:
        heures = list(project.labours.order_by('work_date', 'id'))
        if heures:
            lignes.append(_section(SECTION_MAIN_DOEUVRE))
            for heure in heures:
                ordre += 1
                lignes.append(BTPQuoteLine(
                    description=heure.description,
                    # DECLAREE, et non deduite de l'unite « h » : une
                    # heure saisie en « jour » ou en « forfait » est
                    # toujours de la main-d'oeuvre, et s'imprimait
                    # pourtant parmi les fournitures.
                    nature_detail=NATURE_MAIN_DOEUVRE,
                    unit=UNITE_HEURE,
                    quantity=heure.hours or 0,
                    unit_price=heure.hourly_rate or 0,
                    # Le prix unitaire ET le déboursé portent le même
                    # nombre, et ce n'est pas une redondance : le premier
                    # est destiné à bouger dès qu'on applique un
                    # coefficient, le second ne bouge jamais. Les écrire
                    # tous les deux est ce qui rend l'opération répétable.
                    cost_price=heure.hourly_rate or 0,
                    # UN ZÉRO N'EST PAS UN TAUX DE VENTE. Sur le
                    # chantier, 0 % signifie « heure de salarié, pas de
                    # TVA déductible » : c'est un fait de comptabilité
                    # interne. Le recopier enverrait au client un devis
                    # dont la main-d'œuvre ne porte aucune TVA. Un taux
                    # réellement saisi (intérimaire, sous-traitant) est
                    # lui respecté.
                    vat_rate=heure.vat_rate or taux_de_vente_par_defaut(),
                    order=ordre))
                reprise.main_doeuvre += 1

    if etapes:
        planning = list(project.plan_steps.all())
        if planning:
            lignes.append(_section(SECTION_ETAPES))
            for etape in planning:
                ordre += 1
                # Une vraie ligne, et non une section de plus : une
                # section ne peut pas porter de prix, et c'est
                # précisément pour les chiffrer qu'on veut les étapes au
                # devis. Elles arrivent donc à zéro, et
                # `avertissements()` le dit.
                lignes.append(BTPQuoteLine(
                    description=etape.name,
                    # Une etape de chantier est du TRAVAIL : « depose de
                    # l'ancienne etancheite », « nettoyage du support ».
                    # Rangee en fourniture, elle faisait lire au client
                    # une liste de materiaux ou figurent des taches.
                    nature_detail=NATURE_MAIN_DOEUVRE,
                    unit=UNITE_ETAPE,
                    quantity=1,
                    unit_price=0,
                    # Pas de déboursé non plus : une étape de planning ne
                    # porte aucun coût connu. Elle échappe donc aussi aux
                    # coefficients, qui la compteront dans
                    # « lignes sans déboursé » — ce qui est la vérité.
                    cost_price=0,
                    vat_rate=taux_de_vente_par_defaut(),
                    order=ordre))
                reprise.etapes += 1

    return lignes, reprise


def reprendre_le_chantier(quote, fournitures=True, main_doeuvre=True,
                          etapes=True):
    """Écrit sur `quote` les lignes de son chantier et recalcule les totaux.

    Sans chantier lié, il n'y a rien à reprendre et la fonction ne fait
    rien : un devis libre reste libre.
    """
    project = quote.project
    if project is None:
        return Reprise()

    dernier = quote.lines.order_by('-order').values_list(
        'order', flat=True).first() or 0
    lignes, reprise = lignes_du_chantier(
        project, fournitures=fournitures, main_doeuvre=main_doeuvre,
        etapes=etapes, depart=dernier)

    # Une par une, et non `bulk_create` : c'est `BTPQuoteLine.save()` qui
    # calcule `total_ht = quantité × prix unitaire`. Une création en lot
    # saute `save()` et laisserait toutes les lignes à 0 € — un devis qui
    # affiche ses prix unitaires et un total nul.
    for ligne in lignes:
        ligne.quote = quote
        ligne.save()

    if lignes:
        quote.calculate_totals()
    return reprise
