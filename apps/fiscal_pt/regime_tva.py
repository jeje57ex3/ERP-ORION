# -*- coding: utf-8 -*-
"""apps/fiscal_pt/regime_tva.py — Quel régime de TVA s'applique à une ligne.

CE QUE CE MODULE DÉCIDE

Pour chaque ligne d'un devis ou d'une facture de travaux, il choisit un
régime parmi cinq et en tire trois sorties : le taux (ou 0 %), les codes
SAF-T (`TaxCode` et, s'il y a lieu, `TaxExemptionCode`) et la mention à
imprimer sur le document.

    Régime     Cas visé                                    TVA facturée
    ───────────────────────────────────────────────────────────────────
    AL-M31     travaux pour un assujetti avec droit à      0 %
               déduction
    AL-M35     travaux verba 2.42 : logements vendus en    0 %
               résidence principale ou loués à prix modéré
    RED-223    réhabilitation d'un bâtiment en ARU         réduit
    RED-227    rénovation, réparation, entretien d'un      réduit
               logement, en empreitada
    NOR        tout le reste                               normal

LE CHOIX NE SE SAISIT PAS

C'est le point de ce module. Un taux choisi à la main dans une liste
déroulante est faux une fois sur dix, et l'erreur ne se voit qu'au
contrôle — la facture, elle, est signée et ne se modifie plus. Le régime
découle donc des FICHES (entreprise, client, chantier, article) et d'un
ordre de questions fixe, et de rien d'autre.

LES ENTRÉES SONT DES DONNÉES PLATES, PAS DES MODÈLES DJANGO

`decider()` ne connaît ni `Customer`, ni `BTPProject`, ni `Invoice`. Trois
raisons :

1. Le même moteur sert un devis, une facture, un acompte et une
   simulation. Le brancher sur un modèle précis obligerait à le recopier
   pour les trois autres.
2. Un cas de recette s'écrit en six lignes, sans base de données. Les
   douze cas officiels du cahier des charges tiennent ainsi dans un
   fichier de tests qui s'exécute en une seconde.
3. Les fiches changeront. Un champ renommé casse l'adaptateur
   (`regime_tva_fiches.py`), pas la règle fiscale.

LES TAUX NE SONT PAS RECOPIÉS ICI

Ils viennent de `taxas.PALIERS_PAR_REGION`, qui est déjà la table dont
dépend le code QR. Deux tables de taux dans le même logiciel finiraient
par diverger, et une facture serait alors émise à un taux que le QR ne
saurait pas classer — `TauxInconnu` des mois plus tard, à l'export.

De même, les mentions et les dates d'entrée en vigueur de M31 et M35
viennent de `isencao`, qui porte la table officielle de l'AT.

RÈGLES EN VIGUEUR AU 15/12/2026, À FAIRE VALIDER PAR LE CONTABILISTA
CERTIFICADO AVANT LA MISE EN PRODUCTION.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from . import isencao, taxas

# ─── 1. Les valeurs que portent les fiches ───────────────────────────────────
#
# Elles sont nommées ici et importées par les modèles, pour que le mot écrit
# en base et le mot que la règle teste soient le MÊME. Un `choices` recopié
# à la main dans un modèle finit par porter « art_9 » là où la règle attend
# « art9 », et la condition devient silencieusement toujours fausse.

#: Qualité du client.
CONSOMMATEUR = 'consommateur'
PROFESSIONNEL = 'professionnel'
QUALITES = ((CONSOMMATEUR, 'Consommateur'), (PROFESSIONNEL, 'Professionnel'))

#: Statut TVA du client.
TVA_DEDUCTION = 'deduction'
TVA_ART9 = 'art9'
TVA_ART53 = 'art53'
TVA_NON_ASSUJETTI = 'non_assujetti'
STATUTS_TVA = (
    (TVA_DEDUCTION, 'Assujetti avec droit à déduction (total ou partiel)'),
    (TVA_ART9, 'Assujetti exonéré — article 9.º'),
    (TVA_ART53, 'Régime d’exonération — article 53.º'),
    (TVA_NON_ASSUJETTI, 'Non assujetti'),
)

#: Usage de l'immeuble.
HABITATION_OCCUPEE = 'habitation_occupee'
LOGEMENT_VACANT = 'logement_vacant'
USAGE_AUTRE = 'autre'
USAGES = (
    (HABITATION_OCCUPEE, 'Habitation occupée avant et après les travaux'),
    (LOGEMENT_VACANT, 'Logement vacant (à louer ou à vendre)'),
    (USAGE_AUTRE, 'Autre'),
)

#: Type d'intervention.
CONSTRUCTION_NEUVE = 'construction_neuve'
REHABILITATION = 'rehabilitation'
RENOVATION_ENTRETIEN = 'renovation_entretien'
INTERVENTION_AUTRE = 'autre'
INTERVENTIONS = (
    (CONSTRUCTION_NEUVE, 'Construction neuve'),
    (REHABILITATION, 'Réhabilitation'),
    (RENOVATION_ENTRETIEN, 'Rénovation, réparation, entretien'),
    (INTERVENTION_AUTRE, 'Autre'),
)

#: Destination verba 2.42.
VENTE_RESIDENCE_PRINCIPALE = 'vente_residence_principale'
LOCATION_HABITATION = 'location_habitation'
DESTINATION_AUCUNE = 'aucune'
DESTINATIONS_242 = (
    (DESTINATION_AUCUNE, 'Aucune'),
    (VENTE_RESIDENCE_PRINCIPALE, 'Vente en résidence principale'),
    (LOCATION_HABITATION, 'Location d’habitation'),
)

#: Nature fiscale d'un article.
MAIN_DOEUVRE = 'main_doeuvre'
MATERIAU_INCORPORE = 'materiau_incorpore'
VENTE_SANS_POSE = 'vente_sans_pose'
SERVICE_INFORMATIQUE = 'service_informatique'
PRIX_GLOBAL = 'prix_global'
NATURES = (
    (MAIN_DOEUVRE, 'Main-d’œuvre'),
    (MATERIAU_INCORPORE, 'Matériau incorporé'),
    (VENTE_SANS_POSE, 'Vente de matériel sans pose'),
    (SERVICE_INFORMATIQUE, 'Service informatique'),
    (PRIX_GLOBAL, 'Prix global (non détaillé)'),
)
"""POURQUOI « PRIX GLOBAL » EST UNE NATURE ET NON UNE ABSENCE DE NATURE.

Une empreitada facturée en un seul prix, sans distinguer la main-d'œuvre
des matériaux, PERD la verba 2.27 : tout part au taux normal (informação
vinculativa 21328). Il faut donc pouvoir le dire. Laisser le champ vide
ne le dirait pas — un champ vide est un oubli, et un oubli ne doit pas
décider d'un taux.
"""

#: Titre IMPIC de l'entreprise.
ALVARA = 'alvara'
CERTIFICADO = 'certificado'
TITRES_IMPIC = ((ALVARA, 'Alvará'), (CERTIFICADO, 'Certificado'))


# ─── 2. Les cinq régimes ─────────────────────────────────────────────────────

@dataclass(frozen=True)
class Regime:
    """Un régime : ce qu'il vaut, ce qu'il imprime, d'où il vient."""

    code: str
    libelle: str
    palier: str
    code_exoneration: str
    base_legale: str
    mention_propre: str = ''

    def mention(self):
        """Le texte imprimé sur la facture.

        Pour les régimes autoliquidés, il vient de `isencao` et non d'une
        chaîne recopiée : c'est une mention LÉGALE, et la table de l'AT
        est le seul endroit où elle doit vivre.
        """
        if self.code_exoneration:
            return isencao.mencao(self.code_exoneration)
        return self.mention_propre


AL_M31 = 'AL-M31'
AL_M35 = 'AL-M35'
RED_223 = 'RED-223'
RED_227 = 'RED-227'
NOR = 'NOR'

REGIMES = {
    AL_M31: Regime(
        code=AL_M31,
        libelle='Autoliquidation — travaux de construction',
        palier='isenta', code_exoneration='M31',
        base_legale='CIVA art. 2.º, n.º 1, al. j)'),
    AL_M35: Regime(
        code=AL_M35,
        libelle='Autoliquidation — travaux verba 2.42',
        palier='isenta', code_exoneration='M35',
        base_legale='CIVA art. 2.º, n.º 1, al. j) — verba 2.42'),
    RED_223: Regime(
        code=RED_223,
        libelle='Taux réduit — verba 2.23 (réhabilitation en ARU)',
        palier='reduzida', code_exoneration='',
        base_legale='Lista I, verba 2.23',
        mention_propre='Taxa reduzida ao abrigo da verba 2.23 da Lista I '
                       'anexa ao CIVA'),
    RED_227: Regime(
        code=RED_227,
        libelle='Taux réduit — verba 2.27 (empreitada sur logement)',
        palier='reduzida', code_exoneration='',
        base_legale='Lista I, verba 2.27',
        mention_propre='Taxa reduzida ao abrigo da verba 2.27 da Lista I '
                       'anexa ao CIVA'),
    NOR: Regime(
        code=NOR, libelle='Taux normal',
        palier='normal', code_exoneration='',
        base_legale='CIVA art. 18.º'),
}

CHOIX_DE_REGIME = tuple((code, REGIMES[code].libelle)
                        for code in (AL_M31, AL_M35, RED_223, RED_227, NOR))

#: Les régimes sans TVA sur la facture : le client la déclare lui-même.
AUTOLIQUIDES = (AL_M31, AL_M35)


class RegionInconnue(Exception):
    """La région du chantier n'est pas une des trois régions fiscales."""


def taux(code_regime, region):
    """Le taux d'un régime dans une région, lu dans `taxas`.

    L'INVERSE DE `taxas.palier` : celui-là traduit un taux en palier pour
    le code QR, celui-ci traduit un palier en taux pour l'émission. Les
    deux lisent la MÊME table, et c'est la seule façon qu'un taux émis
    soit toujours un taux que le QR sait classer.
    """
    table = taxas.PALIERS_PAR_REGION.get(region)
    if table is None:
        raise RegionInconnue(
            f'Région fiscale inconnue : « {region} ». Les trois régions '
            f'portugaises sont {taxas.CONTINENT} (continent), '
            f'{taxas.ACORES} (Açores) et {taxas.MADERE} (Madère).')

    vise = REGIMES[code_regime].palier
    for valeur, nom in table.items():
        if nom == vise:
            return valeur

    raise RegionInconnue(
        f'Le palier « {vise} » n’a pas de taux en région {region}. '
        'Complétez taxas.PALIERS_PAR_REGION : sans lui, le régime '
        f'{code_regime} ne peut pas être facturé dans cette région.')


# ─── 2 bis. La revue des règles ──────────────────────────────────────────────

def revue_a_refaire(derniere_revue, aujourdhui=None):
    """Le neuvième contrôle : les règles ont-elles été revues depuis ?

    DEUX ECHEANCES, ET AUCUNE N'EST UN RAPPEL DANS UN AGENDA.

    1. La table des motifs de l'AT a une date de publication. Une revue
       antérieure à cette date n'a pas vu la table en vigueur.
    2. La loi de finances change au 1er janvier. Une revue de l'an
       dernier n'a pas vu les taux de cette année.

    Rend un `Anomalie` non bloquant, ou `None`. NON BLOQUANT parce qu'une
    revue en retard ne rend pas la facture du jour irrégulière — elle
    rend le logiciel incertain, ce qui se corrige en regardant, pas en
    arrêtant l'entreprise de facturer.
    """
    aujourdhui = aujourdhui or date.today()

    if derniere_revue is None:
        return Anomalie(
            REVUE_A_FAIRE,
            'Les règles de TVA n’ont jamais été revues depuis la mise en '
            'service. Comparez la table des codes à la table des motifs de '
            f'l’AT (version {isencao.VERSION_DE_LA_TABLE} du '
            f'{isencao.PUBLIEE_LE:%d/%m/%Y}) puis datez la revue dans '
            'Conformité Portugal → Paramètres.',
            bloquant=False)

    if derniere_revue < isencao.PUBLIEE_LE:
        return Anomalie(
            REVUE_A_FAIRE,
            f'La dernière revue des règles de TVA date du '
            f'{derniere_revue:%d/%m/%Y}, avant la publication de la table '
            f'des motifs de l’AT en vigueur (version '
            f'{isencao.VERSION_DE_LA_TABLE} du {isencao.PUBLIEE_LE:%d/%m/%Y}).',
            bloquant=False)

    if derniere_revue < date(aujourdhui.year, 1, 1):
        return Anomalie(
            REVUE_A_FAIRE,
            f'La dernière revue des règles de TVA date du '
            f'{derniere_revue:%d/%m/%Y}, donc d’avant la loi de finances '
            f'{aujourdhui.year}. Les taux et les verbas sont à vérifier.',
            bloquant=False)

    return None


# ─── 3. Les faits, tels que les fiches les portent ───────────────────────────

@dataclass(frozen=True)
class Entreprise:
    """Ce que la fiche de l'entreprise apporte à la décision."""

    titre_impic: str = ''
    titre_valide_jusquau: date = None
    numero_impic: str = ''

    def titre_est_valide(self, le_jour):
        """Un titre vaut à la date du DOCUMENT, pas à celle du jour.

        Une facture d'octobre émise en décembre se juge sur octobre : le
        titre était valide quand les travaux ont été faits et facturés.
        Juger sur « aujourd'hui » bloquerait une facture parfaitement
        régulière, et débloquerait une facture antidatée.
        """
        if self.titre_impic not in (ALVARA, CERTIFICADO):
            return False
        if self.titre_valide_jusquau is None:
            return False
        return self.titre_valide_jusquau >= le_jour


@dataclass(frozen=True)
class Client:
    """Ce que la fiche du client apporte à la décision."""

    qualite: str = ''
    nif: str = ''
    pays: str = ''
    statut_tva: str = ''
    declare_verba_242: bool = False
    preuve_du_statut: bool = False

    def est_etabli_au_portugal(self):
        return str(self.pays or '').strip().upper() in ('PT', 'PORTUGAL')

    def est_assujetti_au_portugal(self):
        """Assujetti ÉTABLI au Portugal et identifié par un NIF.

        Les trois conditions vont ensemble : l'autoliquidation de
        l'article 2.º n.º 1 al. j) ne joue qu'entre assujettis établis au
        Portugal, et le NIF du client est obligatoire sur le document.
        """
        return bool(
            self.est_etabli_au_portugal()
            and str(self.nif or '').strip()
            and self.statut_tva in (TVA_DEDUCTION, TVA_ART9, TVA_ART53))

    def a_droit_a_deduction(self):
        return self.statut_tva == TVA_DEDUCTION


@dataclass(frozen=True)
class Chantier:
    """Ce que la fiche du chantier apporte à la décision."""

    region: str = ''
    region_par_defaut: str = ''
    """La région de l'entreprise, employée SEULEMENT en l'absence de
    travaux. Une facture de service informatique n'a pas d'immeuble, donc
    pas de région d'immeuble, et il lui faut pourtant un taux. Pour des
    travaux, elle n'est jamais atteinte : le contrôle exige alors la
    région de l'IMMEUBLE, et bloque avant."""
    usage: str = ''
    intervention: str = ''
    en_aru: bool = False
    attestation_aru: bool = False
    destination_242: str = DESTINATION_AUCUNE
    justificatifs_242: bool = False
    empreitada: bool = False

    def region_applicable(self):
        return self.region or self.region_par_defaut

    def releve_de_la_verba_242(self):
        return self.destination_242 in (VENTE_RESIDENCE_PRINCIPALE,
                                        LOCATION_HABITATION)

    def releve_de_la_verba_223(self):
        return bool(self.intervention == REHABILITATION and self.en_aru)

    def releve_de_la_verba_227(self):
        """Empreitada, sur un logement occupé, en rénovation ou entretien.

        LES TROIS CONDITIONS SONT CUMULATIVES. La verba 2.27 vise les
        « empreitadas de beneficiação, remodelação, renovação, restauro,
        reparação ou conservação de imóveis ou partes autónomas destes
        afetos à habitação ». Une vente de matériel, un immeuble de
        bureaux ou une construction neuve en sortent, chacun par une
        condition différente.
        """
        return bool(self.empreitada
                    and self.usage == HABITATION_OCCUPEE
                    and self.intervention == RENOVATION_ENTRETIEN)


@dataclass(frozen=True)
class Ligne:
    """Une ligne, telle que le catalogue la qualifie."""

    libelle: str = ''
    base: Decimal = Decimal('0')
    nature: str = ''
    integre_au_batiment: bool = False
    exclu_verba_227: bool = False

    def est_un_travail_de_construction(self):
        """La pose intégrée compte, la vente avec montage démontable non.

        C'EST LE CHAMP « INTÉGRÉ AU BÂTIMENT » QUI TRANCHE, et c'est tout
        le sujet de la domotique et du réseau : une baie brassée et fixée
        dans le gros œuvre est un travail de construction ; le même
        appareil livré et configuré reste une vente ou un service, à taux
        normal.
        """
        if self.nature in (MAIN_DOEUVRE, MATERIAU_INCORPORE, PRIX_GLOBAL):
            return True
        return bool(self.integre_au_batiment)


# ─── 4. Ce que la décision rend ──────────────────────────────────────────────

#: Les codes d'anomalie, nommés pour que les tests et l'écran parlent de la
#: même chose sans recopier un message.
TITRE_IMPIC = 'titre_impic'
STATUT_CLIENT = 'statut_client'
NIF_MANQUANT = 'nif_manquant'
REGION_MANQUANTE = 'region_manquante'
MELANGE = 'melange'
JUSTIFICATIF = 'justificatif'
MATERIAUX_AU_DELA = 'materiaux_au_dela'
TRAVAUX_EXCLUS = 'travaux_exclus'
PRIX_NON_DETAILLE = 'prix_non_detaille'
NATURE_MANQUANTE = 'nature_manquante'
REVUE_A_FAIRE = 'revue_a_faire'


@dataclass(frozen=True)
class Anomalie:
    """Un contrôle qui a parlé.

    `bloquant` distingue le refus de l'avertissement. Une facture
    certifiée NE SE MODIFIE PLUS — elle ne peut qu'être corrigée par un
    autre document —, donc tout ce qui peut être refusé doit l'être AVANT
    l'émission, pas signalé après.
    """

    code: str
    message: str
    bloquant: bool = True


@dataclass(frozen=True)
class LigneDecidee:
    """Une ligne et le régime qui lui est tombé dessus."""

    ligne: Ligne
    regime: str
    taux: Decimal
    code_exoneration: str
    mention: str

    @property
    def montant_tva(self):
        return self.ligne.base * self.taux / Decimal('100')


@dataclass(frozen=True)
class Decision:
    """Le verdict du moteur sur un document entier."""

    lignes: tuple = ()
    anomalies: tuple = ()
    part_materiaux: Decimal = None

    @property
    def bloquee(self):
        return any(a.bloquant for a in self.anomalies)

    @property
    def blocages(self):
        return tuple(a for a in self.anomalies if a.bloquant)

    @property
    def alertes(self):
        return tuple(a for a in self.anomalies if not a.bloquant)

    @property
    def codes(self):
        return tuple(a.code for a in self.anomalies)

    @property
    def regimes(self):
        return tuple(sorted({ligne.regime for ligne in self.lignes}))

    @property
    def mentions(self):
        """Les mentions à imprimer, sans doublon et dans l'ordre vu.

        Un `set` les rendrait dans un ordre qui change d'un appel à
        l'autre : la même facture rééditée n'aurait pas le même pied de
        page, ce qui est très exactement ce qu'un document signé ne doit
        pas faire.
        """
        vues, ordre = set(), []
        for ligne in self.lignes:
            if ligne.mention and ligne.mention not in vues:
                vues.add(ligne.mention)
                ordre.append(ligne.mention)
        return tuple(ordre)

    @property
    def total_base(self):
        return sum((l.ligne.base for l in self.lignes), Decimal('0'))

    @property
    def total_tva(self):
        return sum((l.montant_tva for l in self.lignes), Decimal('0'))


# ─── 5. La règle des 20 % de matériaux ───────────────────────────────────────

SEUIL_MATERIAUX = Decimal('20')


def part_des_materiaux(lignes):
    """La part des matériaux dans la valeur globale de l'empreitada.

                        matériaux incorporés
        part = ───────────────────────────────────────
               main-d'œuvre + matériaux incorporés

    LES TRAVAUX EXCLUS SORTENT DU CALCUL. Une piscine dans un devis de
    rénovation n'est pas de l'empreitada 2.27 : la compter au
    dénominateur ferait baisser la part des matériaux et ferait passer au
    taux réduit une facture qui n'y a pas droit.

    Rend `None` quand il n'y a rien à mesurer — ni main-d'œuvre ni
    matériau. Zéro voudrait dire « une empreitada sans aucun matériau »,
    ce qui est un fait, pas une absence de fait.
    """
    materiaux = Decimal('0')
    main_doeuvre = Decimal('0')

    for ligne in lignes:
        if ligne.exclu_verba_227:
            continue
        if ligne.nature == MATERIAU_INCORPORE:
            materiaux += Decimal(str(ligne.base or 0))
        elif ligne.nature == MAIN_DOEUVRE:
            main_doeuvre += Decimal(str(ligne.base or 0))

    total = materiaux + main_doeuvre
    if total <= 0:
        return None
    return materiaux * Decimal('100') / total


# ─── 6. L'arbre de décision ──────────────────────────────────────────────────

def _regime_du_document(entreprise, client, chantier, lignes, date_document):
    """Les quatre premières questions, qui se posent sur le DOCUMENT entier.

    POURQUOI LE DOCUMENT ET NON LA LIGNE

    Quand une opération comprend des services de construction,
    l'autoliquidation s'applique à TOUTE l'opération, matériel compris
    (Ofício-Circulado 25117/2026). Décider ligne par ligne produirait une
    facture moitié autoliquidée moitié taxée — précisément ce que le
    contrôle n° 5 refuse.

    Rend `None` quand aucun régime ne se décide à ce niveau : les
    questions 5 et 6 prennent alors le relais, ligne par ligne.
    """
    # Q1 — Y a-t-il des travaux de construction sur un immeuble ?
    if not any(ligne.est_un_travail_de_construction() for ligne in lignes):
        return NOR

    # Q2 — L'entreprise a-t-elle un titre IMPIC valide ?
    #
    # Ce n'est pas qu'une condition de l'autoliquidation : sans alvará ni
    # certificado, les travaux eux-mêmes sont interdits. Le blocage est
    # posé par `_controles_prealables`, qui le dit avec son motif.
    if not entreprise.titre_est_valide(date_document):
        return None

    # Q3 — Client assujetti établi au Portugal ET travaux verba 2.42 ?
    #
    # L'ORDRE COMPTE, et c'est ici qu'il compte le plus : un promoteur
    # assujetti avec droit à déduction sur un chantier 2.42 relève des
    # DEUX autoliquidations. M35 est posé en premier parce qu'il porte
    # l'information la plus précise — le client autoliquide AU TAUX
    # RÉDUIT. M31 lui ferait autoliquider au taux normal.
    if (client.est_assujetti_au_portugal()
            and chantier.releve_de_la_verba_242()
            and _m35_est_en_vigueur(date_document)):
        # Le client exonéré (article 9.º ou 53.º) n'autoliquide que s'il
        # a DÉCLARÉ relever de la verba 2.42 : l'entreprise ne peut pas
        # le deviner, et le Decreto-Lei 97/2026 met cette information à
        # la charge du client.
        if client.a_droit_a_deduction() or client.declare_verba_242:
            return AL_M35

    # Q4 — Client assujetti établi au Portugal avec droit à déduction ?
    if client.est_assujetti_au_portugal() and client.a_droit_a_deduction():
        return AL_M31

    return None


def _m35_est_en_vigueur(date_document):
    """M35 ne s'applique qu'aux factures émises à partir du 01/07/2026.

    La date vit dans `isencao.EN_VIGUEUR_DEPUIS` et non ici : c'est la
    table officielle de l'AT qui la porte, et l'employer avant est un
    refus assuré à la remise du SAF-T.
    """
    try:
        isencao.valider('M35', date_document)
    except isencao.MotifInvalide:
        return False
    return True


def _regime_de_la_ligne(chantier, ligne):
    """Les questions 5 et 6, qui se posent LIGNE PAR LIGNE.

    Les taux réduits sont des régimes de ligne parce qu'une même facture
    peut légalement porter de la rénovation de logement à 6 % et la
    réfection de la piscine à 23 %.
    """
    # Q5 — Réhabilitation d'un bâtiment en ARU ?
    if chantier.releve_de_la_verba_223():
        return RED_223

    # Q6 — Empreitada sur un logement occupé, hors travaux exclus ?
    if chantier.releve_de_la_verba_227() and not ligne.exclu_verba_227:
        return RED_227

    return NOR


def decider(entreprise, client, chantier, lignes, date_document=None,
            lignes_de_reference=None):
    """La décision complète d'un document : un régime par ligne.

    L'ORDRE DES SIX QUESTIONS EST LA RÈGLE, pas un détail d'écriture. Une
    ligne qui relève de plusieurs cas prend le PREMIER régime atteint, et
    inverser deux questions change le taux de factures parfaitement
    ordinaires sans rien casser ailleurs.

    `lignes_de_reference` est la VALEUR GLOBALE DE L'EMPREITADA, quand
    elle ne se lit pas sur le document en cours : la part des matériaux
    se mesure sur l'ensemble du devis ou du contrat, puis le même
    découpage s'applique à chaque facture, acomptes compris. Sans elle,
    un acompte de main-d'œuvre seule afficherait 0 % de matériaux et
    passerait tout entier au taux réduit, alors que le contrat qu'il
    règle est à 40 %.
    """
    date_document = date_document or date.today()
    lignes = tuple(lignes)

    anomalies = list(_controles_prealables(entreprise, client, chantier,
                                           lignes, date_document))
    if any(a.bloquant for a in anomalies):
        # ON NE DÉCIDE PAS SOUS UNE FICHE INCOMPLÈTE. Calculer un taux à
        # partir d'une région vide ou d'un statut client inconnu
        # donnerait un nombre — et un nombre a l'air d'une réponse.
        return Decision(lignes=(), anomalies=tuple(anomalies))

    du_document = _regime_du_document(entreprise, client, chantier, lignes,
                                      date_document)

    part = None
    if du_document is not None:
        decidees = [(ligne, du_document) for ligne in lignes]
    else:
        decidees = [(ligne, _regime_de_la_ligne(chantier, ligne))
                    for ligne in lignes]
        decidees, part, alerte = _appliquer_la_regle_des_20(
            decidees, lignes_de_reference)
        if alerte is not None:
            anomalies.append(alerte)

    anomalies.extend(_controles_sur_la_decision(chantier, decidees))

    region = chantier.region_applicable()
    rendues = tuple(
        LigneDecidee(
            ligne=ligne, regime=regime, taux=taux(regime, region),
            code_exoneration=REGIMES[regime].code_exoneration,
            mention=REGIMES[regime].mention())
        for ligne, regime in decidees)

    anomalies.extend(_controle_du_melange(client, rendues))

    return Decision(lignes=rendues, anomalies=tuple(anomalies),
                    part_materiaux=part)


def _appliquer_la_regle_des_20(decidees, lignes_de_reference=None):
    """Au-delà de 20 % de matériaux, les matériaux passent au taux normal.

    Et SEULEMENT les matériaux : la main-d'œuvre garde le taux réduit.
    C'est le point qu'on rate en appliquant « tout ou rien », et il porte
    sur la moitié de la facture.

    La part se mesure sur `lignes_de_reference` — le devis ou le contrat —
    quand on les a, et sur les lignes du document sinon.
    """
    concernees = [ligne for ligne, regime in decidees if regime == RED_227]
    if not concernees:
        return decidees, None, None

    part = part_des_materiaux(
        lignes_de_reference if lignes_de_reference else concernees)
    if part is None or part <= SEUIL_MATERIAUX:
        return decidees, part, None

    corrigees = [
        (ligne, NOR if (regime == RED_227
                        and ligne.nature == MATERIAU_INCORPORE) else regime)
        for ligne, regime in decidees]

    alerte = Anomalie(
        MATERIAUX_AU_DELA,
        f'Les matériaux représentent {part:.1f} % de l’empreitada, au-delà '
        f'du seuil de {SEUIL_MATERIAUX:.0f} %. La main-d’œuvre garde le taux '
        'réduit de la verba 2.27 ; les matériaux passent au taux normal. La '
        'facture doit afficher séparément le total main-d’œuvre et le total '
        'matériaux.',
        bloquant=False)

    return corrigees, part, alerte


# ─── 7. Les neuf contrôles ───────────────────────────────────────────────────

def _est_une_facture_de_travaux(lignes):
    return any(ligne.est_un_travail_de_construction() for ligne in lignes)


def _controles_prealables(entreprise, client, chantier, lignes, date_document):
    """Ce qui doit être renseigné AVANT qu'un taux puisse être calculé.

    UN CHAMP VIDE BLOQUE LA FACTURE PLUTÔT QUE DE LAISSER LE TAUX PAR
    DÉFAUT. C'est la règle de tout ce module : une fiche incomplète qui
    produirait 23 % donnerait une facture plausible et fausse, et une
    facture certifiée ne se modifie plus.
    """
    travaux = _est_une_facture_de_travaux(lignes)

    # 1 — Titre IMPIC absent ou expiré, sur une facture de travaux.
    if travaux and not entreprise.titre_est_valide(date_document):
        # TROIS MESSAGES, PARCE QUE CE SONT TROIS SITUATIONS.
        #
        # « Pas de titre », « titre sans date » et « titre expiré »
        # demandent trois gestes différents, et les confondre en un seul
        # message enverrait chercher un alvará qu'on possède déjà. Le cas
        # du milieu a d'ailleurs été trouvé par une campagne de mutation :
        # la version précédente formatait `None` comme une date et levait
        # `TypeError` au moment précis où elle devait expliquer.
        if entreprise.titre_impic not in (ALVARA, CERTIFICADO):
            yield Anomalie(
                TITRE_IMPIC,
                'L’entreprise n’a pas d’alvará ni de certificado IMPIC '
                'enregistré. Les travaux de construction sont interdits sans '
                'titre, et son numéro doit figurer sur la facture (Lei '
                '41/2015, art. 17.º, n.º 3). Renseignez-le dans Conformité '
                'Portugal → Paramètres.')
        elif entreprise.titre_valide_jusquau is None:
            yield Anomalie(
                TITRE_IMPIC,
                'Le titre IMPIC de l’entreprise n’a pas de date de '
                'validité. Sans elle, rien ne dira jamais qu’il a expiré, '
                'et l’ERP émettrait des factures de travaux des années '
                'après. Renseignez-la dans Conformité Portugal → '
                'Paramètres.')
        else:
            yield Anomalie(
                TITRE_IMPIC,
                'Le titre IMPIC de l’entreprise a expiré le '
                f'{entreprise.titre_valide_jusquau:%d/%m/%Y}, avant la date '
                f'du document ({date_document:%d/%m/%Y}). Renouvelez-le ou '
                'corrigez sa date de validité avant d’émettre.')

    # 4 — Région non renseignée.
    #
    # Posée avant le statut du client : sans région, aucun taux n'existe,
    # pas même le taux normal.
    #
    # DEUX MESSAGES, PARCE QUE CE N'EST PAS LA MÊME RÉGION. Pour des
    # travaux, c'est celle de l'IMMEUBLE, et le défaut de l'entreprise ne
    # peut pas en tenir lieu : un chantier à Madère facturé depuis Lisbonne
    # porterait les taux du continent. Hors travaux, il n'y a pas
    # d'immeuble, et le défaut de l'entreprise est la bonne réponse.
    if travaux and chantier.region not in dict(taxas.REGIONS):
        yield Anomalie(
            REGION_MANQUANTE,
            'La région fiscale du chantier n’est pas renseignée. Les taux '
            'diffèrent entre le continent, les Açores et Madère : sans elle, '
            'aucun taux ne peut être calculé. Elle se saisit sur la fiche du '
            'chantier, et c’est la région de l’IMMEUBLE, pas celle du siège.')
    elif chantier.region_applicable() not in dict(taxas.REGIONS):
        yield Anomalie(
            REGION_MANQUANTE,
            'Aucune région fiscale n’est connue pour ce document. '
            'Renseignez la région par défaut de l’entreprise dans '
            'Conformité Portugal → Paramètres.')

    # 2 — Statut TVA du client non renseigné, pour un client professionnel.
    if client.qualite == PROFESSIONNEL and not client.statut_tva:
        yield Anomalie(
            STATUT_CLIENT,
            'Le statut TVA de ce client professionnel n’est pas renseigné. '
            'C’est lui qui décide entre l’autoliquidation et la TVA '
            'facturée — le laisser vide ferait facturer 23 % à un client qui '
            'doit autoliquider, ou l’inverse. Il se saisit sur la fiche du '
            'client.')

    # Une ligne de travaux sans nature fiscale ne peut pas être classée.
    for ligne in lignes:
        if not ligne.nature:
            yield Anomalie(
                NATURE_MANQUANTE,
                f'La ligne « {ligne.libelle or "sans libellé"} » n’a pas de '
                'nature fiscale (main-d’œuvre, matériau incorporé, vente '
                'sans pose, service informatique). Sans elle, ni la règle '
                'des 20 % ni le champ de la construction ne peuvent être '
                'appliqués. La nature se saisit sur la fiche de l’article.')


def _controles_sur_la_decision(chantier, decidees):
    """Ce qui se vérifie une fois le régime connu."""
    regimes = {regime for _, regime in decidees}

    # 6 — Taux réduit ou autoliquidation 2.42 sans justificatif au dossier.
    if RED_223 in regimes and not chantier.attestation_aru:
        yield Anomalie(
            JUSTIFICATIF,
            'Le taux réduit de la verba 2.23 suppose une attestation de la '
            'mairie confirmant que l’immeuble est situé en zone de '
            'réhabilitation urbaine (ARU). Elle n’est pas au dossier du '
            'chantier.')

    if AL_M35 in regimes and not chantier.justificatifs_242:
        yield Anomalie(
            JUSTIFICATIF,
            'L’autoliquidation de la verba 2.42 suppose les justificatifs de '
            'la destination des logements (vente en résidence principale ou '
            'location d’habitation à prix modérés). Ils ne sont pas au '
            'dossier du chantier.')

    if RED_227 in regimes:
        # 8 — Une ligne de travaux exclus dans une empreitada 2.27.
        #
        # Le passage au taux normal est déjà fait par l'arbre (question
        # 6) ; l'alerte existe pour que le chef de chantier le VOIE,
        # sinon il lit une facture où deux lignes voisines portent deux
        # taux sans raison apparente.
        for ligne, _ in decidees:
            if ligne.exclu_verba_227:
                yield Anomalie(
                    TRAVAUX_EXCLUS,
                    f'La ligne « {ligne.libelle or "sans libellé"} » porte '
                    'des travaux exclus de la verba 2.27 (piscine, sauna, '
                    'tennis, golf, espaces verts, nettoyage). Elle est '
                    'facturée au taux normal, à part du reste de '
                    'l’empreitada.',
                    bloquant=False)

        # Une empreitada facturée en un seul prix global PERD la verba
        # 2.27 : tout partirait au taux normal.
        for ligne, regime in decidees:
            if regime == RED_227 and ligne.nature == PRIX_GLOBAL:
                yield Anomalie(
                    PRIX_NON_DETAILLE,
                    'Cette empreitada est facturée en un seul prix global. '
                    'La verba 2.27 exige que la facture détaille la '
                    'main-d’œuvre et les matériaux : sans ce détail, toute '
                    'la facture part au taux normal (informação vinculativa '
                    '21328). Détaillez les lignes avant d’émettre.')


def _controle_du_melange(client, rendues):
    """5 et 3 — ce qu'une ligne autoliquidée ne peut pas côtoyer.

    L'ARBRE NE PEUT PAS PRODUIRE LE MÉLANGE : l'autoliquidation se décide
    sur le document entier, question 1 comprise. Le contrôle est un filet
    pour une ligne dont le régime aurait été imposé à la main, et le test
    `test_l_arbre_ne_produit_jamais_de_melange` est ce qui dit que le
    filet n'est pas le mécanisme.
    """
    autoliquidees = {ligne.regime in AUTOLIQUIDES for ligne in rendues}
    if len(autoliquidees) > 1:
        yield Anomalie(
            MELANGE,
            'Ce document mêle des lignes autoliquidées (sans TVA, que le '
            'client déclare) et des lignes avec TVA. Les deux ne peuvent pas '
            'coexister sur une même facture : émettez deux factures '
            'distinctes.')

    for ligne in rendues:
        if ligne.regime in AUTOLIQUIDES and ligne.taux != 0:
            yield Anomalie(
                MELANGE,
                f'La ligne « {ligne.ligne.libelle or "sans libellé"} » est '
                f'autoliquidée mais porte un taux de {ligne.taux} %. Une '
                'ligne autoliquidée se facture à 0 % : c’est le client qui '
                'déclare la taxe.')

    # 3 — NIF absent ou client non établi au Portugal, sous AL-M31/AL-M35.
    #
    # L'arbre l'exige déjà pour atteindre ces deux régimes — ce contrôle
    # est le filet du régime imposé à la main, comme celui du mélange.
    if any(ligne.regime in AUTOLIQUIDES for ligne in rendues):
        if not client.est_etabli_au_portugal():
            yield Anomalie(
                NIF_MANQUANT,
                'L’autoliquidation ne joue qu’entre assujettis ÉTABLIS au '
                'Portugal. Le client est établi ailleurs : la TVA doit être '
                'facturée, ou l’opération relève d’un autre régime.')
        elif not str(client.nif or '').strip():
            yield Anomalie(
                NIF_MANQUANT,
                'Le NIF du client est obligatoire sur une facture '
                'autoliquidée : c’est lui qui déclarera la taxe, et le SAF-T '
                'rejette le document sans ce numéro.')
