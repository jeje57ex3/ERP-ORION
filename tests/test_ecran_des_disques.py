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
def test_demonter_n_agit_que_sur_demande_de_cette_page(superuser_client,
                                                      company):
    """Il n'y a plus rien à recopier — mais la requête doit PROUVER qu'elle
    vient du bouton de la page.

    Démonter n'efface rien : la garde qui compte est celle du test suivant,
    qui refuse si l'ERP range quoi que ce soit sur le volume. Recopier
    « /mnt/orion-donnees » au caractère près n'ajoutait aucune sûreté à
    celle-là ; c'était la friction qui faisait renoncer.

    Le champ caché reste exigé, et il porte le point de montage : un POST
    réémis sur un AUTRE volume, ou un formulaire venu d'ailleurs, ne passe
    donc pas.

    `company` n'est pas décoratif : sans entreprise en base, le middleware
    d'installation détourne toute requête vers /setup/ et la vue testée
    n'est jamais atteinte — le test passerait à côté de son sujet.
    """
    reponse = superuser_client.post(
        reverse('system_health:stockage_demonter'),
        {'point_de_montage': '/mnt/orion-donnees',
         'confirmation': '/mnt/orion-archives'},
        follow=True)
    texte = reponse.content.decode('utf-8', 'replace')
    assert 'non demand' in texte


@pytest.mark.django_db
def test_demonter_refuse_une_requete_sans_le_champ_cache(superuser_client,
                                                        company):
    """Le cas du POST rejoué : rien d'autre que le bouton ne démonte."""
    reponse = superuser_client.post(
        reverse('system_health:stockage_demonter'),
        {'point_de_montage': '/mnt/orion-donnees'},
        follow=True)
    assert 'non demand' in reponse.content.decode('utf-8', 'replace')


def test_le_bouton_demonter_porte_le_point_de_montage_en_clair():
    """Le pendant du test précédent, côté gabarit : si le champ caché
    disparaissait du formulaire, le bouton cesserait de marcher et les deux
    tests ci-dessus continueraient de passer."""
    gabarit = _gabarit_des_disques()
    assert ('<input type="hidden" name="confirmation" '
            'value="{{ d.mountpoint }}">' in gabarit), (
        'le bouton Démonter doit porter son point de montage')
    assert 'name="etiquette"' not in gabarit, (
        'plus aucun nom de volume ne se saisit')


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
    # Les TITRES, et non les phrases : « Placement des fichiers » est
    # maintenant cité plus haut, dans un commentaire de la carte des
    # volumes, et chercher la phrase nue trouvait cette mention-là. Le test
    # tombait alors sur un ordre qui n'avait pas changé.
    carte = gabarit.index('id="ajouter-un-disque"')
    placement = gabarit.index('</i>Placement des fichiers</h2>')
    operations = gabarit.index('</i>Opérations de stockage</h2>')
    assert carte < placement < operations


# ─── Le nom du volume, et ce qu'il devient ───────────────────────────────────

def _gabarit_des_disques():
    return io.open(
        'apps/system_health/templates/system_health/disk_dashboard.html',
        encoding='utf-8').read()


def test_un_seul_formulaire_de_preparation_par_disque():
    """UN bouton sous le disque, pas deux formulaires côte à côte.

    Il y en avait deux : « ce disque est vierge » et « ce disque contient
    des données ». Les deux demandaient un nom de volume, et le second une
    recopie de « /dev/sdb » au caractère près. C'est maintenant un seul
    formulaire dont le SERVEUR choisit la branche, et le disque ne porte
    plus qu'un bouton.
    """
    gabarit = _gabarit_des_disques()
    debut = gabarit.index('id="ajouter-un-disque"')
    carte = gabarit[debut:gabarit.index('<!-- Allocations', debut)]
    assert carte.count('<form') == 1, (
        'un seul formulaire de préparation, dont le serveur choisit la '
        'branche')
    assert carte.count('stockage_preparer_disque') == 1
    # Deux boutons DANS LE GABARIT, un seul RENDU : les deux branches du
    # `{% if %}` s'excluent. Le compte vaut donc 2 ici, et c'est la seule
    # lecture juste — compter les boutons rendus demanderait la page, pas
    # le gabarit.
    assert carte.count('type="submit"') == 2, (
        'une branche vierge, une branche « contient des données », pas '
        'plus')


def test_seule_la_branche_des_donnees_porte_l_intention_d_effacer():
    """`effacer=oui` est l'intention, et elle ne se devine pas.

    La vue refuse tout POST qui ne le porte pas. Un disque vierge n'a rien
    à effacer : sa branche ne doit donc PAS l'envoyer, sinon le garde-fou
    ne garderait plus rien.
    """
    gabarit = _gabarit_des_disques()
    debut = gabarit.index('id="ajouter-un-disque"')
    carte = gabarit[debut:gabarit.index('<!-- Allocations', debut)]
    champ = '<input type="hidden" name="effacer" value="oui">'
    assert carte.count(champ) == 1
    # Le champ vit dans la branche « contient des données », donc entre le
    # `{% if d.contient_des_donnees %}` du CORPS et son `{% else %}`. On
    # part du dernier champ caché commun : le même `{% if %}` apparaît plus
    # haut, à l'intérieur du `confirm()`, et le viser produirait un verdict
    # qui ne porte sur rien.
    corps = carte[carte.index('name="numero_de_serie"'):]
    condition = corps.index('{% if d.contient_des_donnees %}')
    assert condition < corps.index(champ) < corps.index('{% else %}',
                                                        condition)


def test_le_point_de_montage_est_imprime_et_non_saisi():
    """Ce que le disque devient se LIT, au lieu de se taper.

    « Nom du volume » refusait les majuscules en silence : un nom corrigé
    en « Donnees » bloquait l'envoi sans rien dire, et faisait conclure que
    le bouton ne marchait pas. Le serveur calcule désormais l'étiquette, et
    la page imprime le chemin obtenu sous le bouton.
    """
    gabarit = _gabarit_des_disques()
    debut = gabarit.index('id="ajouter-un-disque"')
    carte = gabarit[debut:gabarit.index('<!-- Allocations', debut)]
    assert '<input' not in carte.replace('<input type="hidden"', ''), (
        'plus aucun champ à remplir dans la carte du disque')
    assert carte.count('/mnt/orion-{{ etiquette_proposee }}') == 2, (
        'les deux branches doivent montrer le chemin obtenu')


def test_l_apercu_du_nom_a_ete_retire_avec_son_champ():
    """Un script qui ne trouve plus sa cible ne lève rien et ne dit rien :
    il reste, et on croit qu'il travaille encore. Celui-ci surveillait le
    champ du nom, qui n'existe plus."""
    gabarit = _gabarit_des_disques()
    assert 'data-apercu-montage' not in gabarit
    assert "'/mnt/orion-' + nom" not in gabarit
