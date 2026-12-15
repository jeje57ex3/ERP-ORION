# -*- coding: utf-8 -*-
"""apps/fiscal_pt/regime_tva_fiches.py — Du modèle Django vers le moteur.

CE QUE CE MODULE EST, ET CE QU'IL N'EST PAS

Il ne décide rien. Il lit les fiches — entreprise, client, chantier,
article — et les traduit en données plates que `regime_tva.decider` sait
lire. Toute la règle fiscale vit là-bas ; ici il n'y a que des
correspondances de champs.

POURQUOI LA SÉPARATION EXISTE

Un champ renommé casse ce fichier, qui est court et dont les erreurs se
voient tout de suite. Si l'arbre de décision lisait `customer.statut_tva`
directement, un renommage le casserait aussi — mais au milieu de la règle
fiscale, où l'on ne va pas regarder.

CE QU'IL ÉCRIT SUR LA FACTURE

`appliquer_a_la_facture` pose sur chaque ligne le taux, le code
d'exonération, le régime et la mention légale, puis recalcule les totaux.
Il REFUSE au lieu d'écrire quand un contrôle bloque : une facture
certifiée ne se modifie plus, elle ne peut qu'être corrigée par un autre
document, donc tout ce qui peut être refusé doit l'être avant.
"""

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction

from . import regime_tva as moteur


class FactureBloquee(ValidationError):
    """Un ou plusieurs contrôles refusent l'émission.

    Hérite de `ValidationError` pour que les écrans qui attrapent déjà
    les refus de `facturation` l'attrapent sans changement : un nouveau
    type d'exception obligerait à toucher chaque vue, et celle qu'on
    oublierait laisserait passer la facture.
    """

    def __init__(self, decision):
        self.decision = decision
        super().__init__([anomalie.message for anomalie in decision.blocages])


# ─── 1. Lire les fiches ──────────────────────────────────────────────────────

def entreprise_de(company):
    """Le titre IMPIC de l'entreprise, depuis ses paramètres portugais."""
    from .models import ParametresFiscauxPT

    reglages = ParametresFiscauxPT.de(company)
    return moteur.Entreprise(
        titre_impic=reglages.titre_impic or '',
        titre_valide_jusquau=reglages.titre_impic_valide_jusquau,
        numero_impic=reglages.numero_impic or '')


def client_de(customer):
    """La qualité et le statut TVA du client.

    LE PAYS D'ÉTABLISSEMENT N'EST PAS DÉDUIT DE L'ADRESSE POSTALE. Une
    société portugaise peut avoir une adresse de correspondance en
    France, et un client français peut faire livrer à Lisbonne. Deviner
    l'un à partir de l'autre ferait autoliquider des factures qui ne le
    doivent pas — et l'erreur ne se verrait qu'au contrôle.
    """
    if customer is None:
        return moteur.Client()

    return moteur.Client(
        qualite=customer.qualite_tva or '',
        nif=customer.nif or '',
        pays=customer.pays_etablissement or '',
        statut_tva=customer.statut_tva or '',
        declare_verba_242=bool(customer.declare_verba_242),
        preuve_du_statut=bool(customer.preuve_statut_tva))


def chantier_de(project, region_par_defaut=''):
    """L'immeuble et le contrat, depuis la fiche du chantier.

    `region_par_defaut` est celle de l'entreprise. Elle ne sert QUE
    lorsqu'il n'y a pas de travaux — une facture de service informatique
    n'a pas d'immeuble et a besoin d'un taux. Pour des travaux, le
    contrôle exige la région de l'immeuble et bloque avant.
    """
    if project is None:
        return moteur.Chantier(region_par_defaut=region_par_defaut)

    return moteur.Chantier(
        region=project.region_fiscale or '',
        region_par_defaut=region_par_defaut,
        usage=project.usage_immeuble or '',
        intervention=project.type_intervention or '',
        en_aru=bool(project.en_aru),
        attestation_aru=bool(project.attestation_aru),
        destination_242=(project.destination_verba_242
                         or moteur.DESTINATION_AUCUNE),
        justificatifs_242=bool(project.justificatifs_verba_242),
        empreitada=bool(project.contrat_empreitada))


def ligne_de(ligne_de_facture):
    """Une ligne de facture, telle que sa nature figée la qualifie."""
    return moteur.Ligne(
        libelle=(ligne_de_facture.description
                 or ligne_de_facture.reference or ''),
        base=Decimal(str(ligne_de_facture.total_ht or 0)),
        nature=ligne_de_facture.nature_fiscale or '',
        integre_au_batiment=bool(ligne_de_facture.integre_au_batiment),
        exclu_verba_227=bool(ligne_de_facture.exclu_verba_227))


def recopier_depuis_l_article(ligne_de_facture, article):
    """Fige la nature fiscale de l'article sur la ligne.

    RECOPIE ET NE RÉFÉRENCE PAS, comme le prix juste à côté : requalifier
    un article du catalogue six mois plus tard ne doit pas changer le
    régime de factures déjà signées. Ce qui est déjà saisi n'est jamais
    écrasé — on a pu corriger la nature exprès pour cette ligne-là.
    """
    if article is None:
        return ligne_de_facture

    if not ligne_de_facture.nature_fiscale:
        ligne_de_facture.nature_fiscale = article.nature_fiscale or ''
        ligne_de_facture.integre_au_batiment = bool(
            article.integre_au_batiment)
        ligne_de_facture.exclu_verba_227 = bool(article.exclu_verba_227)

    return ligne_de_facture


# ─── 2. Décider pour une facture ─────────────────────────────────────────────

def _lignes_de_reference(invoice):
    """La valeur globale de l'empreitada, quand on peut la lire.

    La part des matériaux se mesure sur l'ENSEMBLE du devis ou du
    contrat, puis le même découpage s'applique à chaque facture,
    acomptes compris. Sans cela, un acompte de main-d'œuvre seule
    afficherait 0 % de matériaux et passerait au taux réduit alors que le
    contrat qu'il règle est à 40 %.

    Rend `None` quand aucun devis ne porte le contrat : la part se mesure
    alors sur la facture elle-même, ce qui est le cas d'une facture
    unique — et qui est juste, puisque la facture EST le contrat.
    """
    devis = getattr(invoice, 'quote', None)
    if devis is None:
        return None

    lignes = [ligne_de(ligne) for ligne in devis.lines.all()
              if getattr(ligne, 'nature_fiscale', '')]
    return lignes or None


def _region_par_defaut(company):
    from .models import ParametresFiscauxPT
    return ParametresFiscauxPT.de(company).region_par_defaut or ''


def decider_pour_la_facture(invoice):
    """Le verdict du moteur sur une facture de l'ERP."""
    return moteur.decider(
        entreprise=entreprise_de(invoice.company),
        client=client_de(invoice.customer),
        chantier=chantier_de(invoice.chantier,
                             _region_par_defaut(invoice.company)),
        lignes=[ligne_de(ligne)
                for ligne in invoice.lines.all().order_by('order', 'pk')],
        date_document=invoice.issue_date,
        lignes_de_reference=_lignes_de_reference(invoice))


def est_concernee(invoice):
    """Vrai quand la TVA portugaise a quelque chose à dire sur ce document.

    DEUX CONDITIONS, ET LA SECONDE EST LA PLUS IMPORTANTE. La conformité
    portugaise doit être active — sinon rien ne change pour une
    entreprise française — ET la facture doit porter des informations
    fiscales. Une facture de fournitures sans chantier ni nature n'a rien
    à décider : la passer au moteur la bloquerait pour une région de
    chantier qu'elle n'a aucune raison d'avoir.
    """
    from .models import ParametresFiscauxPT

    reglages = ParametresFiscauxPT.de(invoice.company)
    if not reglages.est_actif:
        return False

    if invoice.chantier_id:
        return True

    return any(ligne.nature_fiscale for ligne in invoice.lines.all())


@transaction.atomic
def appliquer_a_la_facture(invoice):
    """Écrit le régime décidé sur chaque ligne, ou refuse.

    Rend la `Decision`. Lève `FactureBloquee` si un contrôle bloque, et
    n'écrit alors RIEN : une facture à moitié requalifiée serait pire que
    la facture d'origine, parce qu'elle aurait l'air d'avoir été traitée.
    """
    decision = decider_pour_la_facture(invoice)

    if decision.bloquee:
        raise FactureBloquee(decision)

    lignes = list(invoice.lines.all().order_by('order', 'pk'))
    for ligne, decidee in zip(lignes, decision.lignes):
        ligne.vat_rate = decidee.taux
        ligne.code_exoneration = decidee.code_exoneration
        ligne.regime_tva = decidee.regime
        ligne.mention_tva = decidee.mention
        # `save()` recalcule `total_tva` à partir du taux : c'est lui qui
        # fait descendre la décision jusqu'au montant.
        ligne.save()

    _recalculer_les_totaux(invoice, lignes)
    return decision


def _recalculer_les_totaux(invoice, lignes):
    """Remonte les lignes vers l'en-tête.

    Les trois totaux sont relus depuis les lignes ENREGISTRÉES et non
    depuis la décision : c'est `InvoiceLine.save()` qui arrondit, et deux
    arrondis différents donneraient un en-tête qui ne vaut pas la somme
    de ses lignes — l'écart de un centime qu'aucun client n'accepte.
    """
    total_ht = sum((Decimal(str(l.total_ht or 0)) for l in lignes),
                   Decimal('0'))
    total_tva = sum((Decimal(str(l.total_tva or 0)) for l in lignes),
                    Decimal('0'))

    invoice.total_ht = total_ht
    invoice.total_tva = total_tva
    invoice.total_ttc = total_ht + total_tva
    invoice.save(update_fields=['total_ht', 'total_tva', 'total_ttc'])


# ─── 3. Ce que la facture imprime ────────────────────────────────────────────

def mentions_de(invoice):
    """Les mentions légales à imprimer en pied de facture.

    Elles sont relues sur les LIGNES ENREGISTRÉES et non recalculées :
    une facture rééditée doit porter exactement le pied de page qu'elle
    portait le jour de l'émission, même si les fiches ont changé depuis.
    """
    vues, ordre = set(), []
    for ligne in invoice.lines.all().order_by('order', 'pk'):
        texte = (ligne.mention_tva or '').strip()
        if texte and texte not in vues:
            vues.add(texte)
            ordre.append(texte)

    titre = _mention_du_titre_impic(invoice.company)
    if titre:
        ordre.append(titre)

    return tuple(ordre)


def _mention_du_titre_impic(company):
    """Le numéro d'alvará ou de certificado, sur toute facture de travaux.

    La Lei 41/2015 (art. 17.º, n.º 3) l'impose sur les documents
    comptables. Il n'est pas dans la table des régimes parce qu'il ne
    dépend pas du régime : il figure sur TOUTES les factures de travaux,
    y compris celles au taux normal, qui n'ont par ailleurs aucune
    mention propre.
    """
    from .models import ParametresFiscauxPT

    reglages = ParametresFiscauxPT.de(company)
    if not reglages.titre_impic or not reglages.numero_impic:
        return ''

    libelle = dict(moteur.TITRES_IMPIC).get(reglages.titre_impic,
                                            reglages.titre_impic)
    return f'{libelle} n.º {reglages.numero_impic}'
