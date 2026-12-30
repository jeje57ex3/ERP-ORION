"""L'écran des disques : ce qui s'affiche, et ce qu'on peut y faire.

LE DÉFAUT PRINCIPAL, ET IL N'ÉTAIT PAS OÙ ON LE CHERCHAIT

« Impossible de gérer de nouveaux disques », « pas de bouton de formatage ».
Les boutons existaient pourtant depuis le 27/10, servis dans le HTML. Ils
n'arrivaient simplement jamais à l'écran : `convertDjangoMessages()` dans
`static/js/orion-ui.js` prenait TOUTE alerte Bootstrap de la page, la
changeait en notification volante et la RETIRAIT du DOM.

Mesuré sur /orion-admin/sante-systeme/disques/ : la carte des disques
arrivait avec 3 201 caractères dans le HTML servi et ressortait vide du
DOM. Et le formulaire de préparation d'un disque contenant des données est
écrit DANS une `.alert-danger` — l'encadré rouge qui prévient que le
formatage efface tout. Le bouton de formatage partait avec elle.

Ces tests gardent les trois corrections : le script ne mange plus que les
vrais messages du framework, le démontage existe enfin de bout en bout, et
le recensement coûteux ne bloque plus l'affichage.
"""
import io
import re

import pytest
from django.urls import reverse


LE_SCRIPT = 'static/js/orion-ui.js'


def _source_du_script():
    return io.open(LE_SCRIPT, encoding='utf-8').read()


# ─── Le script qui mangeait les encadrés ─────────────────────────────────────

def test_seuls_les_messages_du_framework_deviennent_des_notifications():
    """Le sélecteur doit être borné au conteneur des messages.

    Non borné, il emporte les encadrés explicatifs de n'importe quel écran.
    """
    source = _source_du_script()
    assert "'.erp-alert, .alert'" not in source, (
        'le sélecteur global est revenu : toute alerte de toute page sera '
        'de nouveau supprimée du DOM')
    assert '.messages-container .alert' in source


def test_une_alerte_interactive_n_est_jamais_supprimee():
    """La deuxième garde, celle qui protège les écrans à venir.

    Une alerte qui porte un formulaire ou un bouton n'est pas un message :
    c'est une partie de la page. Sans cette règle, il suffit qu'un écran
    pose un bouton dans un encadré hors du conteneur des messages pour que
    le défaut revienne, et personne ne se souviendra de la règle.
    """
    source = _source_du_script()
    assert 'INTERACTIF' in source
    bloc = source[source.index('const INTERACTIF'):]
    assert 'form' in bloc[:200] and 'button' in bloc[:200]
    assert 'querySelector(INTERACTIF)' in bloc, (
        'la garde est déclarée mais ne protège rien')


def test_les_vrais_messages_du_framework_deviennent_bien_des_notifications():
    """Le piège de la garde précédente.

    `erp_base.html` pose un `<button class="btn-close">` DANS chaque
    message Django. Une règle « je ne touche pas aux alertes interactives »
    écrite naïvement les aurait donc tous écartés, et supprimé d'un coup
    toutes les notifications de l'ERP — en corrigeant un défaut on en
    aurait créé un plus large.
    """
    source = _source_du_script()
    bloc = source[source.index('const INTERACTIF'):]
    assert "!el.closest('.messages-container')" in bloc, (
        'la garde interactive mord sur les messages du framework, qui '
        'portent tous un bouton de fermeture')


# ─── Le démontage, qui n'avait aucune porte d'entrée ─────────────────────────

def test_la_route_de_demontage_existe():
    """`demonter` était autorisé par sudoers et implémenté dans l'assistant
    root depuis le 27/10, sans aucune vue pour l'atteindre."""
    assert reverse('system_health:stockage_demonter')


@pytest.mark.django_db
def test_demonter_exige_la_recopie_du_point_de_montage(superuser_client, company):
    # `company` n'est pas décoratif : sans entreprise en base, le middleware
    # d'installation détourne toute requête vers /setup/ et la vue testée
    # n'est jamais atteinte — le test passerait à côté de son sujet.
    reponse = superuser_client.post(reverse('system_health:stockage_demonter'),
                          {'point_de_montage': '/mnt/orion-donnees',
                           'confirmation': 'autre chose'},
                          follow=True)
    texte = reponse.content.decode('utf-8', 'replace')
    assert 'recopiez' in texte.lower()


@pytest.mark.django_db
def test_on_ne_demonte_pas_un_volume_qui_porte_les_donnees_de_l_erp(
        superuser_client, company, monkeypatch):
    """Le refus qui compte vraiment.

    Démonter le volume des médias ou des sauvegardes casse l'application en
    cours de route : le lien de la catégorie pointerait dans le vide et les
    écritures suivantes échoueraient une à une, sans rien dire.
    """
    from apps.system_health import stockage_actions

    monkeypatch.setattr(stockage_actions, 'cible_actuelle',
                        lambda cle: '/mnt/orion-donnees/media')

    reponse = superuser_client.post(
        reverse('system_health:stockage_demonter'),
        {'point_de_montage': '/mnt/orion-donnees',
         'confirmation': '/mnt/orion-donnees'},
        follow=True)
    texte = reponse.content.decode('utf-8', 'replace')
    assert 'Impossible de démonter' in texte
    assert 'Placement des fichiers' in texte


# ─── Le recensement sorti du rendu ───────────────────────────────────────────

def test_le_recensement_a_sa_propre_adresse():
    """Trente secondes mesurées avant le premier pixel quand il était rendu
    avec la page — sur le seul écran d'où l'on peut agir quand un disque se
    remplit."""
    assert reverse('system_health:stockage_repartition')


def test_la_page_ne_calcule_plus_le_recensement():
    """La preuve qui compte : le contexte de la vue ne doit plus le porter."""
    source = io.open('apps/system_health/views.py', encoding='utf-8').read()
    debut = source.index('def disk_dashboard(')
    fin = source.index('def _contexte_de_stockage(')
    assert "'breakdown': get_storage_breakdown()" not in source[debut:fin], (
        'le recensement est revenu dans le rendu de la page')


def test_le_gabarit_attend_le_fragment():
    gabarit = io.open(
        'apps/system_health/templates/system_health/disk_dashboard.html',
        encoding='utf-8').read()
    assert 'id="ou-vont-les-donnees"' in gabarit
    assert "{% url 'system_health:stockage_repartition' %}" in gabarit


# ─── L'ordre de la page ──────────────────────────────────────────────────────

def test_les_disques_passent_avant_les_tableaux():
    """La carte des disques était la DERNIÈRE de la page, sous deux grands
    tableaux et le journal des opérations — c'est-à-dire hors écran. Elle
    porte pourtant les seules actions matérielles de l'interface.

    La bande du haut ne montre que les systèmes de fichiers MONTÉS : un
    disque neuf, sans partition, n'y figure jamais et n'apparaît que dans
    cette carte. La mettre en bas revenait à cacher le seul endroit où un
    disque neuf se voit.
    """
    gabarit = io.open(
        'apps/system_health/templates/system_health/disk_dashboard.html',
        encoding='utf-8').read()
    carte = gabarit.index('id="ajouter-un-disque"')
    placement = gabarit.index('Placement des fichiers')
    operations = gabarit.index('Opérations de stockage')
    assert carte < placement < operations


# ─── Le nom du volume, et ce qu'il devient ───────────────────────────────────

def _gabarit_des_disques():
    return io.open(
        'apps/system_health/templates/system_health/disk_dashboard.html',
        encoding='utf-8').read()


def test_les_formulaires_de_preparation_vivent_dans_des_alertes():
    """Ce test documente POURQUOI la garde du script compte.

    Les deux formulaires de préparation sont écrits dans des `.alert` :
    l'encadré rouge qui prévient qu'un disque contenant des données va être
    effacé, et l'encadré clair qui confirme qu'un disque est vierge. Tant
    que c'est le cas, un script qui supprime les alertes supprime les
    boutons — c'est exactement ce qui se passait.

    Si un jour ces formulaires sortent des alertes, ce test tombera : il
    faudra alors relire `convertDjangoMessages()` avant de relâcher sa
    garde, pas après.
    """
    gabarit = _gabarit_des_disques()
    debut = gabarit.index('id="ajouter-un-disque"')
    carte = gabarit[debut:gabarit.index('<!-- Allocations', debut)]
    assert 'alert alert-danger' in carte
    assert 'alert alert-light' in carte
    assert carte.count('stockage_preparer_disque') == 2


def test_le_champ_du_nom_montre_le_chemin_obtenu():
    """« Nom du volume » ne disait pas ce que le nom devient : un dossier,
    /mnt/orion-<nom>, sous lequel le volume apparaîtra ensuite dans
    « Déplacer vers ». On ne savait ni quoi écrire, ni où le disque
    atterrirait."""
    gabarit = _gabarit_des_disques()
    # Avec le guillemet : sans lui on compterait aussi le sélecteur
    # `[data-apercu-montage]` du script, et le test passerait avec un seul
    # champ équipé.
    assert gabarit.count('data-apercu-montage="') == 2, (
        'les deux branches de préparation doivent montrer le chemin')
    assert gabarit.count('sera monté sur') == 2
    assert "'/mnt/orion-' + nom" in gabarit, (
        "l'aperçu ne se met pas à jour pendant la frappe")


def test_l_apercu_met_le_nom_en_minuscules():
    """Le motif HTML du champ refuse les majuscules, et son refus est MUET.
    L'aperçu les abaisse sous les yeux de l'utilisateur, pour que la règle
    se voie avant de bloquer l'envoi."""
    gabarit = _gabarit_des_disques()
    assert 'toLowerCase()' in gabarit
    assert "replace(/[^a-z0-9-]/g, '')" in gabarit
