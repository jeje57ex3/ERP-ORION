# -*- coding: utf-8 -*-
"""Les douze cas de recette du cahier des charges « Regles de TVA ».

CE QUE CE FICHIER EST

La recette, ecrite telle que le document la pose. Elle est validee quand
les douze cas donnent le resultat attendu SANS AUCUNE CORRECTION
MANUELLE -- c'est la phrase du cahier des charges, et c'est la seule
mesure qui compte : un regime juste qu'il faut corriger a la main une
fois sur dix n'est pas un regime juste.

POURQUOI CES TESTS NE TOUCHENT PAS LA BASE DE DONNEES

`regime_tva.decider` ne connait aucun modele Django : il prend des
donnees plates. Les douze cas tiennent donc dans un fichier qui s'execute
en une seconde, et chacun se lit comme la ligne du tableau dont il vient.
Les tests qui VERIFIENT LE BRANCHEMENT -- que les fiches alimentent bien
le moteur, et que l'emission refuse -- sont a part, en section 4, et eux
ouvrent la base.

LE PIEGE QUE CE DECOUPAGE EVITE : un moteur juste que rien n'appelle. La
section 4 existe pour cela et pour rien d'autre.
"""
from datetime import date
from decimal import Decimal

import pytest

from apps.fiscal_pt import regime_tva as r
from apps.fiscal_pt import taxas

AOUT_2026 = date(2026, 8, 12)
DECEMBRE_2026 = date(2026, 12, 15)


# ─── Les decors, nommes comme le cahier des charges les nomme ────────────────

def _entreprise(valide_jusquau=date(2027, 12, 31), titre=r.ALVARA):
    return r.Entreprise(titre_impic=titre, titre_valide_jusquau=valide_jusquau,
                        numero_impic='PT-98765')


def _professionnel(statut=r.TVA_DEDUCTION, **extra):
    valeurs = dict(qualite=r.PROFESSIONNEL, nif='501234567', pays='PT',
                   statut_tva=statut)
    valeurs.update(extra)
    return r.Client(**valeurs)


def _particulier(**extra):
    valeurs = dict(qualite=r.CONSOMMATEUR, pays='PT',
                   statut_tva=r.TVA_NON_ASSUJETTI)
    valeurs.update(extra)
    return r.Client(**valeurs)


def _chantier(**extra):
    valeurs = dict(region=taxas.CONTINENT, usage=r.USAGE_AUTRE,
                   intervention=r.CONSTRUCTION_NEUVE)
    valeurs.update(extra)
    return r.Chantier(**valeurs)


def _logement_en_renovation(**extra):
    """Le decor de la verba 2.27 : les trois conditions reunies."""
    valeurs = dict(region=taxas.CONTINENT, usage=r.HABITATION_OCCUPEE,
                   intervention=r.RENOVATION_ENTRETIEN, empreitada=True)
    valeurs.update(extra)
    return r.Chantier(**valeurs)


def _mo(montant, libelle='Main-d’œuvre', **extra):
    return r.Ligne(libelle=libelle, base=Decimal(montant),
                   nature=r.MAIN_DOEUVRE, **extra)


def _materiau(montant, libelle='Matériaux', **extra):
    return r.Ligne(libelle=libelle, base=Decimal(montant),
                   nature=r.MATERIAU_INCORPORE, **extra)


def _taux_de(decision, index=0):
    return decision.lignes[index].taux


def _regimes(decision):
    return [ligne.regime for ligne in decision.lignes]


# ═══ 1. LES DOUZE CAS DE RECETTE ═════════════════════════════════════════════

def test_cas_1_sous_traitance_pour_un_assujetti_avec_droit_a_deduction():
    """AL-M31, 0 %, « IVA - autoliquidação ».

    Le cas courant de la sous-traitance de chantier, et celui que le
    taux du catalogue ne peut pas trouver : l'article est a 23 % partout
    ailleurs, et c'est le STATUT DU CLIENT qui le met a zero.
    """
    decision = r.decider(
        _entreprise(), _professionnel(), _chantier(),
        [_mo('6000', 'Installation électrique — main-d’œuvre'),
         _materiau('2000', 'Câbles et appareillage')],
        DECEMBRE_2026)

    assert not decision.bloquee, decision.blocages
    assert _regimes(decision) == [r.AL_M31, r.AL_M31]
    assert all(ligne.taux == 0 for ligne in decision.lignes)
    assert all(ligne.code_exoneration == 'M31' for ligne in decision.lignes)
    assert decision.mentions == ('IVA - autoliquidação',)
    assert decision.total_tva == 0


def test_cas_2_un_acompte_herite_du_regime_du_contrat():
    """AL-M31, 0 % — et c'est l'acompte de 30 % sur le cas 1.

    L'acompte suit la meme regle : l'entreprise emet sans TVA et le
    client autoliquide dans sa declaration de la periode (informação
    vinculativa 30163). Ici l'heritage est STRUCTUREL et non recopie --
    l'acompte porte le meme chantier et le meme client, donc l'arbre
    rend le meme regime. Rien a synchroniser, rien a oublier.
    """
    acompte = r.Ligne(libelle='Acompte 30 % — installation électrique',
                      base=Decimal('2400'), nature=r.PRIX_GLOBAL)

    decision = r.decider(_entreprise(), _professionnel(), _chantier(),
                         [acompte], DECEMBRE_2026)

    assert not decision.bloquee, decision.blocages
    assert _regimes(decision) == [r.AL_M31]
    assert _taux_de(decision) == 0


def test_cas_3_promoteur_et_logements_loues_a_loyer_modere():
    """AL-M35, 0 % — la verba 2.42, et elle passe AVANT M31.

    Le promoteur est assujetti avec droit a deduction : il releve aussi
    de M31. M35 gagne parce qu'il porte l'information la plus precise --
    le client autoliquide AU TAUX REDUIT. Sous M31 il autoliquiderait au
    taux normal, et la facture serait juste a zero tout en faisant
    declarer un montant faux au client.
    """
    decision = r.decider(
        _entreprise(),
        _professionnel(),
        _chantier(destination_242=r.LOCATION_HABITATION,
                  justificatifs_242=True),
        [_mo('120000', 'Gros œuvre'), _materiau('80000', 'Matériaux')],
        AOUT_2026)

    assert not decision.bloquee, decision.blocages
    assert _regimes(decision) == [r.AL_M35, r.AL_M35]
    assert all(ligne.code_exoneration == 'M35' for ligne in decision.lignes)
    assert decision.total_tva == 0


def test_cas_4_renovation_de_salle_de_bains_sous_le_seuil():
    """RED-227 sur tout : 600 € de TVA.

    8 500 € de main-d'œuvre et 1 500 € de matériaux : 15 % de matériaux,
    sous le seuil. Toute la facture passe au taux réduit, matériaux
    compris, et c'est 6 % sur 10 000 €.
    """
    decision = r.decider(
        _entreprise(), _particulier(), _logement_en_renovation(),
        [_mo('8500'), _materiau('1500')], DECEMBRE_2026)

    assert not decision.bloquee, decision.blocages
    assert _regimes(decision) == [r.RED_227, r.RED_227]
    assert decision.part_materiaux == 15
    assert decision.total_base == Decimal('10000')
    assert decision.total_tva == Decimal('600')


def test_cas_5_au_dela_du_seuil_seuls_les_materiaux_montent():
    """Main-d'œuvre RED-227 (360 €), matériaux NOR (920 €).

    6 000 € et 4 000 € : 40 % de matériaux. LA MAIN-D'ŒUVRE GARDE LE
    TAUX REDUIT. C'est le point qu'on rate en appliquant « tout ou
    rien », et il porte ici sur 6 000 € des 10 000 € de la facture.
    """
    decision = r.decider(
        _entreprise(), _particulier(), _logement_en_renovation(),
        [_mo('6000'), _materiau('4000')], DECEMBRE_2026)

    assert not decision.bloquee, decision.blocages
    assert _regimes(decision) == [r.RED_227, r.NOR]
    assert decision.part_materiaux == 40
    assert decision.lignes[0].montant_tva == Decimal('360')
    assert decision.lignes[1].montant_tva == Decimal('920')
    assert decision.total_tva == Decimal('1280')


def test_cas_5_bis_le_depassement_est_signale_sans_bloquer():
    """Le requalification est AUTOMATIQUE, l'alerte est là pour la voir.

    Sans elle, le chef de chantier lit une facture où deux lignes
    voisines portent deux taux sans raison apparente.
    """
    decision = r.decider(
        _entreprise(), _particulier(), _logement_en_renovation(),
        [_mo('6000'), _materiau('4000')], DECEMBRE_2026)

    assert not decision.bloquee
    assert r.MATERIAUX_AU_DELA in decision.codes
    assert '40.0 %' in decision.alertes[0].message


def test_cas_6_un_prix_global_est_refuse():
    """Blocage : détail obligatoire, sinon tout en NOR.

    Une empreitada facturée en un seul prix PERD la verba 2.27
    (informação vinculativa 21328). Le blocage vaut mieux que la perte :
    la facture est encore modifiable, le taux non.
    """
    globale = r.Ligne(libelle='Rénovation de salle de bains, forfait',
                      base=Decimal('10000'), nature=r.PRIX_GLOBAL)

    decision = r.decider(_entreprise(), _particulier(),
                         _logement_en_renovation(), [globale], DECEMBRE_2026)

    assert decision.bloquee
    assert r.PRIX_NON_DETAILLE in decision.codes


def test_cas_7_la_refection_d_une_piscine_reste_au_taux_normal():
    """NOR, 23 % — même sur un logement, même en empreitada.

    La piscine est dans la liste des travaux exclus de la verba 2.27, au
    même titre que le sauna, le tennis, le golf, les espaces verts et le
    nettoyage.
    """
    decision = r.decider(
        _entreprise(), _particulier(), _logement_en_renovation(),
        [_mo('9000', 'Réfection de la piscine', exclu_verba_227=True)],
        DECEMBRE_2026)

    assert not decision.bloquee, decision.blocages
    assert _regimes(decision) == [r.NOR]
    assert _taux_de(decision) == 23


def test_cas_8_rehabilitation_en_aru_avec_attestation():
    """RED-223, 6 %."""
    decision = r.decider(
        _entreprise(), _particulier(),
        _chantier(intervention=r.REHABILITATION, en_aru=True,
                  attestation_aru=True),
        [_mo('40000', 'Réhabilitation de façade')], DECEMBRE_2026)

    assert not decision.bloquee, decision.blocages
    assert _regimes(decision) == [r.RED_223]
    assert _taux_de(decision) == 6
    assert 'verba 2.23' in decision.mentions[0]


def test_cas_9_a_madere_le_taux_reduit_est_celui_de_madere():
    """RED-227 au taux réduit de Madère.

    LE TAUX N'EST PAS ÉCRIT DANS CE TEST, et c'est volontaire : il est
    lu dans `taxas`, la table dont dépend déjà le code QR. Écrire « 4 »
    ici ferait de ce test la seconde source de vérité des taux, et les
    deux divergeraient le jour où l'une des deux serait corrigée.

    Ce que le test exige vraiment : que le taux de Madère NE SOIT PAS
    celui du continent. Un moteur qui ignorerait la région passerait
    tous les autres cas de cette recette, qui sont tous sur le
    continent.
    """
    decision = r.decider(
        _entreprise(), _particulier(),
        _logement_en_renovation(region=taxas.MADERE),
        [_mo('3000', 'Réparation d’étanchéité')], DECEMBRE_2026)

    assert not decision.bloquee, decision.blocages
    assert _regimes(decision) == [r.RED_227]
    assert _taux_de(decision) == r.taux(r.RED_227, taxas.MADERE)
    assert _taux_de(decision) != r.taux(r.RED_227, taxas.CONTINENT)


def test_cas_10_une_clinique_exoneree_se_voit_facturer_la_tva():
    """NOR, 23 % facturé.

    L'ARTICLE 9.º N'EST PAS L'AUTOLIQUIDATION. La clinique est bien
    assujettie, mais sans droit à déduction : la question 4 la laisse
    passer, et ses locaux ne sont pas un logement, donc la question 6
    aussi. C'est le cas où confondre « assujetti » et « avec droit à
    déduction » met toute une facture à zéro.
    """
    decision = r.decider(
        _entreprise(), _professionnel(statut=r.TVA_ART9),
        _chantier(intervention=r.RENOVATION_ENTRETIEN),
        [_mo('12000', 'Étanchéité des locaux')], DECEMBRE_2026)

    assert not decision.bloquee, decision.blocages
    assert _regimes(decision) == [r.NOR]
    assert _taux_de(decision) == 23
    assert decision.total_tva == Decimal('2760')


def test_cas_11_un_service_informatique_sort_du_champ_de_la_construction():
    """NOR, 23 % facturé — et le client est pourtant un assujetti.

    La question 1 arrête tout : sans travaux de construction sur un
    immeuble, l'autoliquidation ne s'applique pas, quel que soit le
    client. C'est le champ « intégré au bâtiment » qui tranche, et un
    réseau simplement configuré n'y est pas.
    """
    service = r.Ligne(libelle='Configuration du réseau',
                      base=Decimal('4000'), nature=r.SERVICE_INFORMATIQUE,
                      integre_au_batiment=False)

    decision = r.decider(_entreprise(), _professionnel(),
                         _chantier(), [service], DECEMBRE_2026)

    assert not decision.bloquee, decision.blocages
    assert _regimes(decision) == [r.NOR]
    assert _taux_de(decision) == 23


def test_cas_12_un_titre_impic_expire_la_veille_bloque():
    """Blocage — et c'est la veille, pas un mois avant.

    La borne est testée au jour près parce qu'un titre « valable
    jusqu'au » est valable CE JOUR-LÀ. Une comparaison stricte
    bloquerait les factures du dernier jour de validité, qui sont
    parfaitement régulières.
    """
    expire = r.decider(
        _entreprise(valide_jusquau=DECEMBRE_2026.replace(day=14)),
        _professionnel(), _chantier(), [_mo('5000')], DECEMBRE_2026)

    assert expire.bloquee
    assert r.TITRE_IMPIC in expire.codes

    le_dernier_jour = r.decider(
        _entreprise(valide_jusquau=DECEMBRE_2026),
        _professionnel(), _chantier(), [_mo('5000')], DECEMBRE_2026)

    assert not le_dernier_jour.bloquee, le_dernier_jour.blocages


# ═══ 2. LES NEUF CONTROLES ═══════════════════════════════════════════════════

def test_controle_1_sans_titre_impic_du_tout():
    decision = r.decider(r.Entreprise(), _professionnel(), _chantier(),
                         [_mo('5000')], DECEMBRE_2026)

    assert decision.bloquee
    assert r.TITRE_IMPIC in decision.codes
    assert 'alvará' in decision.blocages[0].message


def test_controle_2_un_professionnel_sans_statut_tva():
    """Le laisser vide ferait facturer 23 % à qui doit autoliquider."""
    decision = r.decider(
        _entreprise(), r.Client(qualite=r.PROFESSIONNEL, nif='501234567',
                                pays='PT'),
        _chantier(), [_mo('5000')], DECEMBRE_2026)

    assert decision.bloquee
    assert r.STATUT_CLIENT in decision.codes


def test_controle_2_bis_un_particulier_n_a_pas_a_declarer_un_statut():
    """Le contrôle ne vise QUE les professionnels.

    L'étendre aux particuliers bloquerait toutes les factures de
    rénovation chez l'habitant — c'est-à-dire la moitié de l'activité —
    pour une information que le client ne peut pas fournir.
    """
    decision = r.decider(_entreprise(), _particulier(),
                         _logement_en_renovation(), [_mo('5000')],
                         DECEMBRE_2026)

    assert not decision.bloquee, decision.blocages
    assert r.STATUT_CLIENT not in decision.codes


def test_controle_3_une_ligne_autoliquidee_exige_le_nif_du_client():
    """Le filet, pas le mécanisme.

    L'arbre exige déjà le NIF pour ATTEINDRE l'autoliquidation : un
    client sans NIF n'y arrive jamais. Ce contrôle attrape le régime qui
    aurait été imposé à la main, et le test qui suit prouve que l'arbre
    n'en a pas besoin.
    """
    sans_nif = _professionnel(nif='')
    decision = r.decider(_entreprise(), sans_nif, _chantier(),
                         [_mo('5000')], DECEMBRE_2026)

    # L'arbre ne l'a pas autoliquidée : elle est au taux normal.
    assert _regimes(decision) == [r.NOR]
    assert r.NIF_MANQUANT not in decision.codes

    # Et le filet, lui, parle sur un régime imposé.
    forcee = (r.LigneDecidee(ligne=_mo('5000'), regime=r.AL_M31,
                             taux=Decimal('0'), code_exoneration='M31',
                             mention='IVA - autoliquidação'),)
    anomalies = list(r._controle_du_melange(sans_nif, forcee))
    assert any(a.code == r.NIF_MANQUANT for a in anomalies)


def test_controle_3_bis_un_client_etabli_hors_du_portugal():
    """L'autoliquidation ne joue qu'entre assujettis ÉTABLIS au Portugal."""
    francais = _professionnel(pays='autre')
    decision = r.decider(_entreprise(), francais, _chantier(),
                         [_mo('5000')], DECEMBRE_2026)

    assert _regimes(decision) == [r.NOR]
    assert _taux_de(decision) == 23


def test_controle_4_la_region_du_chantier_manque():
    decision = r.decider(_entreprise(), _professionnel(),
                         _chantier(region=''), [_mo('5000')], DECEMBRE_2026)

    assert decision.bloquee
    assert r.REGION_MANQUANTE in decision.codes
    assert 'IMMEUBLE' in decision.blocages[0].message


def test_controle_4_bis_le_defaut_de_l_entreprise_ne_tient_pas_lieu_de_region():
    """UN CHANTIER A MADERE FACTURE DEPUIS LISBONNE.

    Si le défaut de l'entreprise comblait le vide, cette facture
    porterait 23 % au lieu du taux de Madère, et le total serait
    plausible. C'est pour ce cas précis que le contrôle exige la région
    de l'immeuble et non une région quelconque.
    """
    decision = r.decider(
        _entreprise(), _professionnel(),
        _chantier(region='', region_par_defaut=taxas.CONTINENT),
        [_mo('5000')], DECEMBRE_2026)

    assert decision.bloquee
    assert r.REGION_MANQUANTE in decision.codes


def test_controle_4_ter_hors_travaux_le_defaut_de_l_entreprise_sert():
    """Une facture de service informatique n'a pas d'immeuble.

    Lui exiger une région de chantier bloquerait une facture qui n'a
    aucune raison d'en avoir une.
    """
    service = r.Ligne(libelle='Configuration du réseau',
                      base=Decimal('4000'), nature=r.SERVICE_INFORMATIQUE)

    decision = r.decider(
        _entreprise(), _professionnel(),
        r.Chantier(region='', region_par_defaut=taxas.CONTINENT),
        [service], DECEMBRE_2026)

    assert not decision.bloquee, decision.blocages
    assert _taux_de(decision) == 23


def test_controle_5_l_arbre_ne_produit_jamais_de_melange():
    """LE TEST QUI DIT QUE LE FILET N'EST PAS LE MECANISME.

    Quand une opération comprend des services de construction,
    l'autoliquidation s'applique à TOUTE l'opération, matériel compris
    (Ofício-Circulado 25117/2026). Une facture de sous-traitance qui
    porte aussi un service informatique doit donc être autoliquidée en
    entier, et non coupée en deux.
    """
    melange = [_mo('6000', 'Installation électrique'),
               r.Ligne(libelle='Paramétrage de la baie',
                       base=Decimal('900'), nature=r.SERVICE_INFORMATIQUE)]

    decision = r.decider(_entreprise(), _professionnel(), _chantier(),
                         melange, DECEMBRE_2026)

    assert not decision.bloquee, decision.blocages
    assert _regimes(decision) == [r.AL_M31, r.AL_M31]
    assert r.MELANGE not in decision.codes


def test_controle_5_bis_un_melange_impose_a_la_main_est_refuse():
    rendues = (
        r.LigneDecidee(ligne=_mo('6000'), regime=r.AL_M31, taux=Decimal('0'),
                       code_exoneration='M31', mention='IVA - autoliquidação'),
        r.LigneDecidee(ligne=_materiau('2000'), regime=r.NOR,
                       taux=Decimal('23'), code_exoneration='', mention=''),
    )
    anomalies = list(r._controle_du_melange(_professionnel(), rendues))

    assert any(a.code == r.MELANGE and a.bloquant for a in anomalies)
    assert 'deux factures' in anomalies[0].message


def test_controle_6_le_taux_reduit_aru_sans_attestation_est_refuse():
    decision = r.decider(
        _entreprise(), _particulier(),
        _chantier(intervention=r.REHABILITATION, en_aru=True,
                  attestation_aru=False),
        [_mo('40000')], DECEMBRE_2026)

    assert decision.bloquee
    assert r.JUSTIFICATIF in decision.codes
    assert 'mairie' in decision.blocages[0].message


def test_controle_6_bis_la_verba_242_sans_justificatifs_est_refusee():
    decision = r.decider(
        _entreprise(), _professionnel(),
        _chantier(destination_242=r.VENTE_RESIDENCE_PRINCIPALE,
                  justificatifs_242=False),
        [_mo('120000')], AOUT_2026)

    assert decision.bloquee
    assert r.JUSTIFICATIF in decision.codes


def test_controle_8_les_travaux_exclus_sont_signales_a_cote_du_reduit():
    """Deux taux sur la même facture, et la raison écrite à côté."""
    decision = r.decider(
        _entreprise(), _particulier(), _logement_en_renovation(),
        [_mo('8500', 'Reprise de la salle de bains'),
         _mo('3000', 'Réfection de la piscine', exclu_verba_227=True)],
        DECEMBRE_2026)

    assert not decision.bloquee, decision.blocages
    assert _regimes(decision) == [r.RED_227, r.NOR]
    assert r.TRAVAUX_EXCLUS in decision.codes
    assert all(not a.bloquant for a in decision.alertes)


def test_une_ligne_sans_nature_fiscale_bloque():
    """Sans elle, ni la règle des 20 % ni le champ de la construction.

    Un champ vide bloque la facture plutôt que de laisser le taux par
    défaut : 23 % sur une ligne non qualifiée est un nombre plausible et
    faux, et la facture signée ne se modifie plus.
    """
    muette = r.Ligne(libelle='Divers', base=Decimal('500'), nature='')

    decision = r.decider(_entreprise(), _particulier(),
                         _logement_en_renovation(), [muette], DECEMBRE_2026)

    assert decision.bloquee
    assert r.NATURE_MANQUANTE in decision.codes


def test_sous_blocage_aucun_regime_n_est_rendu():
    """ON NE DÉCIDE PAS SOUS UNE FICHE INCOMPLÈTE.

    Rendre quand même un taux donnerait un nombre — et un nombre a l'air
    d'une réponse. Un écran qui n'afficherait que le taux, sans lire les
    blocages, présenterait alors un régime inventé.
    """
    decision = r.decider(r.Entreprise(), _professionnel(), _chantier(),
                         [_mo('5000')], DECEMBRE_2026)

    assert decision.bloquee
    assert decision.lignes == ()
    assert decision.total_tva == 0


# ═══ 3. CE QUE LA TABLE DES CODES DOIT TENIR ═════════════════════════════════

def test_les_cinq_regimes_existent_et_portent_leur_code_saft():
    attendus = {r.AL_M31: 'M31', r.AL_M35: 'M35',
                r.RED_223: '', r.RED_227: '', r.NOR: ''}
    for code, exoneration in attendus.items():
        assert r.REGIMES[code].code_exoneration == exoneration


def test_chaque_regime_a_une_mention_sauf_le_taux_normal():
    """Le taux normal n'a AUCUNE mention propre, et c'est une information.

    Lui en inventer une mettrait une phrase de plus au bas de la plupart
    des factures, pour ne rien dire.
    """
    assert r.REGIMES[r.NOR].mention() == ''
    for code in (r.AL_M31, r.AL_M35, r.RED_223, r.RED_227):
        assert r.REGIMES[code].mention()


def test_les_deux_autoliquidations_portent_la_meme_mention_legale():
    """« IVA - autoliquidação », pour M31 comme pour M35.

    Elle vient de `isencao` dans les deux cas, et non d'une chaîne
    recopiée : c'est une mention légale du document.
    """
    assert (r.REGIMES[r.AL_M31].mention()
            == r.REGIMES[r.AL_M35].mention()
            == 'IVA - autoliquidação')


@pytest.mark.parametrize('region', [taxas.CONTINENT, taxas.ACORES,
                                    taxas.MADERE])
def test_chaque_regime_a_un_taux_dans_chaque_region(region):
    for code in r.REGIMES:
        valeur = r.taux(code, region)
        assert valeur >= 0


def test_les_taux_sont_ceux_de_taxas_et_non_une_seconde_table():
    """LE GARDE QUI INTERDIT LA SECONDE SOURCE DE VÉRITÉ.

    `taxas.PALIERS_PAR_REGION` est déjà la table dont dépend le code QR.
    Un taux émis par ce moteur mais absent de cette table-là donnerait
    une facture que `taxas.palier` ne saurait pas classer — `TauxInconnu`
    des mois plus tard, à l'export du SAF-T, sur des documents signés.
    """
    for region in dict(taxas.REGIONS):
        for code in r.REGIMES:
            valeur = r.taux(code, region)
            assert taxas.palier(valeur, region) == r.REGIMES[code].palier


def test_les_neuf_taux_regionaux_sont_ceux_en_vigueur():
    """LES CHIFFRES EUX-MÊMES, ÉCRITS UNE FOIS DANS UN TEST.

    Le garde ci-dessus interdit une SECONDE table, mais il resterait vert
    si la seule table portait des taux périmés : il vérifie la cohérence,
    pas l'exactitude. C'est exactement ce qui est arrivé — Madère y
    figurait à 5 %, son taux d'avant le 1er octobre 2024 (Decreto
    Legislativo Regional n.º 6/2024/M, article 21, qui l'a porté à 4 %).

    L'erreur était cohérente avec elle-même : la table sert à CHOISIR le
    taux et à le CLASSER pour le code QR, si bien qu'un 5 % émis était un
    5 % parfaitement classé. Rien ne l'aurait signalée avant un contrôle.
    D'où ce test, qui écrit les neuf nombres en toutes lettres.
    """
    attendu = {
        taxas.CONTINENT: {'normal': 23, 'intermedia': 13, 'reduzida': 6},
        taxas.ACORES: {'normal': 16, 'intermedia': 9, 'reduzida': 4},
        taxas.MADERE: {'normal': 22, 'intermedia': 12, 'reduzida': 4},
    }
    for region, paliers in attendu.items():
        for nom, valeur in paliers.items():
            trouve = [t for t, p in
                      taxas.PALIERS_PAR_REGION[region].items() if p == nom]
            assert trouve == [Decimal(valeur)], (
                f'{region} / {nom} : {trouve} au lieu de [{valeur}]')


def test_le_taux_reduit_de_madere_vaut_quatre_pour_cent():
    """Le cas de recette n° 9, en chiffres plutôt qu'en comparaison.

    Le test du cas 9 compare Madère au continent sans écrire de nombre :
    il resterait vert avec n'importe quel taux madérien différent de 6 %.
    Celui-ci dit lequel.
    """
    assert r.taux(r.RED_227, taxas.MADERE) == Decimal('4')
    assert r.taux(r.RED_223, taxas.MADERE) == Decimal('4')


def test_une_region_inconnue_leve_plutot_que_de_deviner():
    with pytest.raises(r.RegionInconnue):
        r.taux(r.NOR, 'PT-XX')


def test_m35_ne_s_applique_pas_avant_le_1er_juillet_2026():
    """La date vit dans `isencao`, pas ici.

    Une facture de juin 2026 sur un chantier verba 2.42 retombe sur M31
    si le client y a droit : elle n'est pas bloquée, elle est
    simplement autoliquidée au taux normal, ce qui était le droit
    applicable ce mois-là.
    """
    juin = r.decider(
        _entreprise(), _professionnel(),
        _chantier(destination_242=r.LOCATION_HABITATION,
                  justificatifs_242=True),
        [_mo('120000')], date(2026, 6, 30))

    assert _regimes(juin) == [r.AL_M31]

    juillet = r.decider(
        _entreprise(), _professionnel(),
        _chantier(destination_242=r.LOCATION_HABITATION,
                  justificatifs_242=True),
        [_mo('120000')], date(2026, 7, 1))

    assert _regimes(juillet) == [r.AL_M35]


# ═══ 4. LA REGLE DES 20 % ════════════════════════════════════════════════════

def test_le_seuil_est_inclusif():
    """Exactement 20 % reste au taux réduit.

    « Si les matériaux NE DÉPASSENT PAS 20 % » : la borne est du côté du
    taux réduit. Une comparaison stricte ferait basculer au taux normal
    des factures pile au seuil, et le seuil est un chiffre rond que les
    devis atteignent exprès.
    """
    decision = r.decider(
        _entreprise(), _particulier(), _logement_en_renovation(),
        [_mo('8000'), _materiau('2000')], DECEMBRE_2026)

    assert decision.part_materiaux == 20
    assert _regimes(decision) == [r.RED_227, r.RED_227]


def test_les_travaux_exclus_sortent_du_calcul_de_la_part():
    """ET LES COMPTER CHANGERAIT LE TAUX DU RESTE DE LA FACTURE.

    Mise en chiffres : 6 000 € de main-d'œuvre, 4 000 € de matériaux et
    10 000 € de piscine. En comptant la piscine au dénominateur, la part
    tomberait à 20 % et les matériaux resteraient au taux réduit — un
    gain de 680 € de TVA obtenu en ajoutant au devis une ligne qui n'a
    rien à y faire.
    """
    decision = r.decider(
        _entreprise(), _particulier(), _logement_en_renovation(),
        [_mo('6000'), _materiau('4000'),
         _mo('10000', 'Piscine', exclu_verba_227=True)],
        DECEMBRE_2026)

    assert decision.part_materiaux == 40
    assert _regimes(decision) == [r.RED_227, r.NOR, r.NOR]


def test_la_part_se_mesure_sur_le_contrat_et_non_sur_l_acompte():
    """UN ACOMPTE DE MAIN-D'ŒUVRE SEULE N'EST PAS UNE EMPREITADA À 0 %.

    Mesurée sur l'acompte, la part vaudrait 0 % et tout passerait au
    taux réduit. Mesurée sur le contrat — 6 000 € et 4 000 € —, elle
    vaut 40 %, et le même découpage s'applique à chaque facture.
    """
    contrat = [_mo('6000'), _materiau('4000')]
    acompte = [_mo('1800', 'Acompte sur main-d’œuvre'),
               _materiau('1200', 'Acompte sur matériaux')]

    decision = r.decider(_entreprise(), _particulier(),
                         _logement_en_renovation(), acompte, DECEMBRE_2026,
                         lignes_de_reference=contrat)

    assert decision.part_materiaux == 40
    assert _regimes(decision) == [r.RED_227, r.NOR]


def test_sans_contrat_la_part_se_mesure_sur_la_facture():
    """Et c'est juste : une facture unique EST le contrat."""
    decision = r.decider(
        _entreprise(), _particulier(), _logement_en_renovation(),
        [_mo('6000'), _materiau('4000')], DECEMBRE_2026,
        lignes_de_reference=None)

    assert decision.part_materiaux == 40


def test_une_empreitade_sans_rien_a_mesurer_ne_rend_pas_zero():
    """`None` et non zéro.

    Zéro voudrait dire « une empreitada sans aucun matériau », ce qui est
    un fait. L'absence de fait est `None`, et le pied de facture ne doit
    pas afficher « 0,0 % de matériaux » quand il n'y a rien à mesurer.
    """
    assert r.part_des_materiaux([]) is None
    assert r.part_des_materiaux([_mo('0'), _materiau('0')]) is None
    assert r.part_des_materiaux([_materiau('1000')]) == 100


# ═══ 5. CE QUE LA CAMPAGNE DE MUTATION A DECOUVERT ═══════════════════════════
#
# Dix mutants ont survecu a la premiere version de ce fichier. Chacun
# designait la meme faiblesse : des decors ou TOUTES les conditions sont
# reunies a la fois. Une regle a trois conditions cumulatives teste alors
# « les trois ensemble » et jamais « deux sur trois » -- et supprimer la
# troisieme ne casse rien.
#
# Les tests ci-dessous font varier UNE condition a la fois.

def test_sans_empreitada_le_taux_reduit_ne_s_applique_pas():
    """MUTANT M7. Une vente de materiel POSE n'est pas une empreitada.

    Le logement est occupe, l'intervention est de la renovation, et
    pourtant la verba 2.27 ne joue pas : elle ne vise QUE les
    « empreitadas ». Sans cette condition, toute fourniture posee chez un
    particulier tomberait a 6 % -- l'erreur la plus courante et la plus
    chere de cette liste.
    """
    decision = r.decider(
        _entreprise(), _particulier(),
        _logement_en_renovation(empreitada=False),
        [_mo('8500'), _materiau('1500')], DECEMBRE_2026)

    assert _regimes(decision) == [r.NOR, r.NOR]
    assert _taux_de(decision) == 23


def test_sur_un_local_qui_n_est_pas_un_logement_le_taux_reduit_tombe():
    """MUTANT M8. L'empreitada et la renovation ne suffisent pas.

    La verba 2.27 vise les immeubles « afetos à habitação ». Des bureaux
    renoves en empreitada restent au taux normal, et c'est exactement le
    cas de la clinique du cas de recette n° 10.
    """
    for usage in (r.LOGEMENT_VACANT, r.USAGE_AUTRE):
        decision = r.decider(
            _entreprise(), _particulier(),
            _logement_en_renovation(usage=usage),
            [_mo('8500')], DECEMBRE_2026)

        assert _regimes(decision) == [r.NOR], usage


def test_une_construction_neuve_n_est_pas_de_la_renovation():
    """MUTANT M8 (seconde condition). Le neuf sort de la verba 2.27.

    Elle vise la « beneficiação, remodelação, renovação, restauro,
    reparação ou conservação ». Batir n'en fait pas partie.
    """
    decision = r.decider(
        _entreprise(), _particulier(),
        _logement_en_renovation(intervention=r.CONSTRUCTION_NEUVE),
        [_mo('80000')], DECEMBRE_2026)

    assert _regimes(decision) == [r.NOR]


def test_l_aru_seule_ne_donne_pas_le_taux_reduit():
    """MUTANT M9. L'adresse ne suffit pas, il faut REHABILITER.

    Un immeuble situe en zone de rehabilitation urbaine n'ouvre la verba
    2.23 que pour des travaux de rehabilitation. Y poser une cuisine
    reste du taux normal -- sans cette condition, toute une ville
    passerait a 6 %.
    """
    decision = r.decider(
        _entreprise(), _particulier(),
        _chantier(intervention=r.CONSTRUCTION_NEUVE, en_aru=True,
                  attestation_aru=True),
        [_mo('40000')], DECEMBRE_2026)

    assert _regimes(decision) == [r.NOR]
    assert _taux_de(decision) == 23


def test_la_rehabilitation_hors_aru_reste_au_taux_normal():
    """MUTANT M9 (l'autre moitie). Rehabiliter ne suffit pas non plus."""
    decision = r.decider(
        _entreprise(), _particulier(),
        _chantier(intervention=r.REHABILITATION, en_aru=False,
                  attestation_aru=True),
        [_mo('40000')], DECEMBRE_2026)

    assert _regimes(decision) == [r.NOR]


def test_les_travaux_exclus_du_contrat_sortent_aussi_de_la_part():
    """MUTANT M12. LE CAS OU LE FILTRE AMONT NE JOUE PLUS.

    Sur une facture seule, les lignes exclues sont deja ecartees avant
    le calcul : elles ne portent pas le regime 2.27. Mais quand la part
    se mesure sur le CONTRAT, les lignes de reference arrivent telles
    quelles -- et une piscine de 10 000 € au denominateur ferait tomber
    la part de 40 % a 20 %, remettant les materiaux au taux reduit.
    Soit 680 € de TVA gagnes en ajoutant au contrat une ligne qui n'y a
    rien a faire.
    """
    contrat = [_mo('6000'), _materiau('4000'),
               _mo('10000', 'Piscine', exclu_verba_227=True)]

    decision = r.decider(
        _entreprise(), _particulier(), _logement_en_renovation(),
        [_mo('6000'), _materiau('4000')], DECEMBRE_2026,
        lignes_de_reference=contrat)

    assert decision.part_materiaux == 40
    assert _regimes(decision) == [r.RED_227, r.NOR]


def test_le_contrat_et_la_facture_donnent_des_parts_DIFFERENTES():
    """MUTANT M13. ET C'EST TOUT LE POINT DU PARAMETRE.

    Le premier test de ce couple employait un acompte dont la part
    valait, par hasard, celle du contrat : supprimer le parametre ne
    changeait donc rien et le mutant survivait. Ici les deux parts sont
    choisies pour differer de part et d'autre du seuil -- 10 % sur
    l'acompte, 40 % sur le contrat.
    """
    contrat = [_mo('6000'), _materiau('4000')]            # 40 %
    acompte = [_mo('2700', 'Acompte main-d’œuvre'),
               _materiau('300', 'Acompte matériaux')]      # 10 %

    sur_le_contrat = r.decider(
        _entreprise(), _particulier(), _logement_en_renovation(),
        acompte, DECEMBRE_2026, lignes_de_reference=contrat)

    sur_la_facture = r.decider(
        _entreprise(), _particulier(), _logement_en_renovation(),
        acompte, DECEMBRE_2026)

    assert sur_le_contrat.part_materiaux == 40
    assert sur_la_facture.part_materiaux == 10
    assert _regimes(sur_le_contrat) == [r.RED_227, r.NOR]
    assert _regimes(sur_la_facture) == [r.RED_227, r.RED_227]


def test_un_titre_impic_sans_date_de_validite_ne_vaut_pas():
    """MUTANT M21. « Je l'ai, mais je ne sais plus jusqu'a quand. »

    C'est le cas d'une fiche remplie a moitie, et il doit bloquer :
    sans date, rien ne dira jamais que le titre a expire, et l'ERP
    emettrait des factures de travaux des annees apres.
    """
    decision = r.decider(
        _entreprise(valide_jusquau=None), _professionnel(), _chantier(),
        [_mo('5000')], DECEMBRE_2026)

    assert decision.bloquee
    assert r.TITRE_IMPIC in decision.codes
    assert 'date de validité' in decision.blocages[0].message


def test_un_particulier_sans_aucun_statut_tva_ne_bloque_pas():
    """MUTANT M23. LE CONTROLE NE VISE QUE LES PROFESSIONNELS.

    Le premier test de ce couple donnait au particulier le statut
    « non assujetti » : la case etait remplie, donc le controle se
    taisait de toute facon. Ici elle est VIDE, ce qui est le cas reel --
    un particulier n'a pas de statut TVA a declarer, et bloquer la
    moitie des chantiers chez l'habitant pour une information que le
    client ne peut pas fournir serait un ERP inutilisable.
    """
    nu = r.Client(qualite=r.CONSOMMATEUR, pays='PT', statut_tva='')

    decision = r.decider(_entreprise(), nu, _logement_en_renovation(),
                         [_mo('5000')], DECEMBRE_2026)

    assert not decision.bloquee, decision.blocages
    assert _regimes(decision) == [r.RED_227]


def test_un_appareil_integre_au_batiment_est_un_travail_de_construction():
    """MUTANT M33. LA DOMOTIQUE ET LE RESEAU, CAS PAR CAS.

    Une baie de brassage fixee dans le gros œuvre est une POSE : le
    document entre dans le champ de la construction et s'autoliquide.
    Le meme appareil livre et configure reste une vente, a 23 %. Rien
    d'autre que cette case ne distingue les deux, et le libelle de la
    ligne est souvent identique.
    """
    posee = r.Ligne(libelle='Baie de brassage scellée',
                    base=Decimal('4000'), nature=r.VENTE_SANS_POSE,
                    integre_au_batiment=True)
    livree = r.Ligne(libelle='Baie de brassage', base=Decimal('4000'),
                     nature=r.VENTE_SANS_POSE, integre_au_batiment=False)

    avec = r.decider(_entreprise(), _professionnel(), _chantier(),
                     [posee], DECEMBRE_2026)
    sans = r.decider(_entreprise(), _professionnel(), _chantier(),
                     [livree], DECEMBRE_2026)

    assert _regimes(avec) == [r.AL_M31]
    assert _regimes(sans) == [r.NOR]
    assert _taux_de(sans) == 23


def test_le_titre_impic_est_tenu_par_le_controle_et_non_par_l_arbre():
    """MUTANT M3. UNE REDONDANCE ASSUMEE, ET DITE.

    La question 2 de l'arbre s'arrete sur un titre invalide, mais le
    controle prealable a DEJA bloque la decision avant qu'on y arrive :
    la question est donc inatteignable par `decider`. Elle reste ecrite
    parce que l'arbre doit se lire comme le cahier des charges le pose,
    et ce test la mesure directement pour que la redondance soit
    verifiee plutot que supposee.
    """
    sans_titre = r.Entreprise()
    assert r._regime_du_document(
        sans_titre, _professionnel(), _chantier(), [_mo('5000')],
        DECEMBRE_2026) is None

    avec_titre = _entreprise()
    assert r._regime_du_document(
        avec_titre, _professionnel(), _chantier(), [_mo('5000')],
        DECEMBRE_2026) == r.AL_M31
