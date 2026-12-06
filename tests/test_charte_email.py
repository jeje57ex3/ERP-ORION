# -*- coding: utf-8 -*-
"""La charte des courriels : une apparence par entreprise, et aucune injection.

**CE QUI EST LIVRÉ.** Un écran où chaque entreprise règle l'apparence de ses
courriels — logo et son emplacement, couleurs, arrondis, police, en-tête,
pied de page — avec un aperçu qui se met à jour en composant, et un envoi
d'essai. L'apparence s'applique aux courriels du portail client, aux
campagnes commerciales, et à tout courriel ajouté ensuite. Les campagnes
gagnent un compositeur de blocs (titre, paragraphe, liste, image, bouton,
séparateur, espace) et partent désormais en deux versions, HTML et texte.

**CE QUE CES TESTS SURVEILLENT EN PRIORITÉ, et dans cet ordre :**

1. **L'absence d'injection.** Le corps d'une campagne part chez les clients
   de l'entreprise. C'est pour cette raison que ces envois étaient en texte
   brut seulement. Le HTML est maintenant possible parce que l'ERP
   l'assemble et échappe chaque valeur saisie ; si cette propriété tombe,
   l'exploitant peut écrire du HTML — voire du script — dans le courriel de
   ses propres clients. Trois surfaces : le texte des blocs, les adresses
   (`javascript:`), et les couleurs (qui finissent dans un attribut
   `style`).
2. **Qu'aucune couleur ne soit plus écrite en dur.** C'était le défaut
   d'origine : `#1C120A` et `#D4A843` dans les sept gabarits du portail,
   donc l'identité d'une seule marque imposée à toutes les entreprises.
3. **Qu'écrire un courriel n'écrive pas en base.** `charte_de()` rend une
   instance non enregistrée quand la ligne manque ; un `get_or_create`
   créerait des lignes au fil des envois, depuis une tâche de fond.
4. **Que les campagnes existantes ne changent pas.** Sans blocs, l'envoi
   doit rester identique : texte seul, par le même appel.
"""
import json

import pytest
from django.contrib.auth.models import User
from django.core import mail
from django.template.loader import render_to_string
from django.test import Client, override_settings
from django.urls import reverse

from apps.core import mail_charte
from apps.core.forms_charte_mail import CHAMPS_COULEUR, FormulaireCharteEmail
from apps.core.models import CharteEmail, Company
from apps.crm.models import CampagneEmail, Customer
from apps.crm.services import campagnes as service

pytestmark = pytest.mark.django_db

HOTES = ['testserver']

class FausseDemande:
    """Ce que `admin_new_client_signup.html` attend sous le nom `signup`.

    Un objet factice et non un `ClientPortalSignupRequest` réel : ce test
    mesure le rendu d'un gabarit, pas la création d'une demande. Passer
    `None` rendrait toutes ses lignes vides, et le gabarit paraîtrait
    correct alors qu'il n'aurait rien affiché.
    """
    first_name = 'Camille'
    last_name = 'Durand'
    email = 'camille@exemple.fr'
    phone = '06 12 34 56 78'
    company_name = 'Durand & Fils'
    message = 'Bonjour, je souhaite suivre mon chantier.'
    created_at = None


#: Les gabarits convertis, avec le contexte que chacun attend.
GABARITS_DU_PORTAIL = {
    'client_portal/emails/client_verify_email.html': {
        'first_name': 'Camille', 'verification_url': 'https://x.fr/v/abc'},
    'client_portal/emails/client_signup_approved.html': {
        'first_name': 'Camille', 'login_url': 'https://x.fr/connexion'},
    'client_portal/emails/client_signup_pending_admin.html': {
        'first_name': 'Camille'},
    'client_portal/emails/client_signup_rejected.html': {
        'first_name': 'Camille', 'reason': 'Dossier incomplet'},
    # CE GABARIT N'EST ENVOYÉ PAR AUCUN CODE AUJOURD'HUI. Mesuré : aucune
    # vue, aucun service, aucune tâche ne le nomme. C'est un reste du
    # mécanisme d'invitation par lien de définition de mot de passe, remplacé
    # par le code provisoire — voir l'en-tête de `acces_portail_code.html`,
    # qui explique pourquoi ce lien a été retiré (il ouvrait une session sans
    # rien demander d'autre que de posséder l'URL).
    #
    # Il est converti et vérifié ici quand même, pour deux raisons : il
    # reste dans le dépôt, et s'il est un jour rebranché il ne doit pas
    # revenir avec les couleurs d'une autre marque. Mais personne ne doit
    # croire qu'un test vert ici veut dire que cet e-mail part.
    'client_portal/emails/portal_account_invite.html': {
        'first_name': 'Camille', 'set_password_url': 'https://x.fr/mdp/abc'},
    'client_portal/emails/admin_new_client_signup.html': {
        'signup': FausseDemande(), 'admin_url': 'https://x.fr/admin/d/1'},
}

#: Les couleurs de la marque qui étaient écrites en dur. Aucune ne doit
#: réapparaître dans un rendu dont la charte dit autre chose.
TEINTES_DE_LA_MARQUE = ('#1c120a', '#d4a843', '#1a0e05')


# ═══════════════════════════════════════════════════════════════════════════
#  Décor
# ═══════════════════════════════════════════════════════════════════════════

@pytest.fixture
def entreprise(db):
    from apps.core import middleware

    middleware._setup_complete_cache = None
    societe = Company.objects.create(
        name='Élysiums Élec', slug='elys-charte',
        primary_color='#B2492C', secondary_color='#0B3D2C',
        address='12 rue des Lilas')
    yield societe
    middleware._setup_complete_cache = None


@pytest.fixture
def voisine(db):
    return Company.objects.create(name='Voisine SARL', slug='voisine-charte')


def _admin(entreprise, client, identifiant='patronne-charte'):
    """Un administrateur de cette entreprise, connecté.

    Le profil est modifié par `utilisateur.profile` : les signaux de
    `apps/accounts/signals.py` réenregistrent le profil entier à chaque
    sauvegarde de `User`, et `force_login` met `last_login` à jour — un
    rôle posé sur une autre instance serait réécrit.
    """
    utilisateur = User.objects.create_user(
        username=identifiant, email='%s@elys.test' % identifiant,
        password='tourbillon-de-sable-91')
    utilisateur.profile.role = 'admin'
    utilisateur.profile.companies.add(entreprise)
    utilisateur.profile.current_company = entreprise
    utilisateur.profile.save()
    client.force_login(utilisateur)
    return client, utilisateur


@pytest.fixture
def patron(entreprise, client):
    return _admin(entreprise, client)[0]


def _charte(entreprise, **extra):
    return CharteEmail.objects.create(company=entreprise, **extra)


def _formulaire_complet(**extra):
    """Les champs que le formulaire exige, pour un POST valable."""
    donnees = {
        'afficher_entete': 'on',
        'logo_position': 'centre',
        'logo_hauteur': '44',
        'entete_titre': '',
        'entete_sous_titre': '',
        'largeur_max': '600',
        'rayon_carte': '16',
        'rayon_bouton': '10',
        'rayon_image': '12',
        'ombre_carte': 'on',
        'police': 'systeme',
        'taille_texte': '15',
        'alignement_titres': 'left',
        'pied_texte': '',
        'pied_signature': '',
    }
    for nom in CHAMPS_COULEUR:
        donnees[nom] = ''
    donnees.update(extra)
    return donnees


# ═══════════════════════════════════════════════════════════════════════════
#  1. L'injection — la partie qui atteint les clients de l'exploitant
# ═══════════════════════════════════════════════════════════════════════════

def test_le_html_saisi_par_l_exploitant_ne_devient_pas_du_html(entreprise):
    """CE QUI RENDAIT L'ENVOI EN TEXTE BRUT NÉCESSAIRE, ET CE QUI L'A LEVÉ.

    Le corps d'une campagne part chez les clients de l'entreprise. Si une
    balise saisie dans un bloc arrivait vivante dans le courriel, un
    exploitant — ou quiconque obtiendrait son compte — écrirait du script
    dans la boîte de ses propres clients. Le HTML n'est permis que parce que
    c'est l'ERP qui l'assemble.
    """
    charte = CharteEmail(company=entreprise)
    blocs = [
        {'type': 'titre', 'texte': '<script>alert(1)</script>'},
        {'type': 'paragraphe', 'texte': 'Salut <img src=x onerror=alert(1)>'},
        {'type': 'liste', 'lignes': ['<b>gras</b>', '</td></tr></table><h1>x']},
        {'type': 'bouton', 'texte': '"><script>x</script>',
         'url': 'https://ok.fr'},
        {'type': 'image', 'url': 'https://ok.fr/i.png',
         'alt': '" onload="alert(1)'},
    ]
    html = mail_charte.rendre_html(charte, blocs)

    assert '<script' not in html.lower()
    assert '<img src=x' not in html.lower()
    assert '<b>gras</b>' not in html
    assert '<h1>' not in html.lower()
    # Le texte est bien là, mais échappé : il s'affiche, il n'agit pas.
    assert '&lt;script&gt;alert(1)&lt;/script&gt;' in html
    assert 'onload=&quot;alert(1)' in html or '&quot; onload=' in html


@pytest.mark.parametrize('adresse', [
    'javascript:alert(1)',
    'JaVaScRiPt:alert(1)',
    'data:text/html,<script>alert(1)</script>',
    'vbscript:msgbox(1)',
    'file:///etc/passwd',
])
def test_une_adresse_a_schema_non_permis_devient_inerte(adresse):
    """LE BLOC RESTE, LE LIEN NE MÈNE NULLE PART.

    `javascript:` est inerte dans la plupart des messageries, mais pas dans
    toutes les visionneuses web, et `data:` sert à masquer une destination.
    On remplace par « # » plutôt que de retirer le bloc : un bouton muet se
    remarque à la relecture, un bloc disparu ne se remarque pas.
    """
    assert mail_charte.adresse_sure(adresse) == '#'


def test_une_adresse_sans_schema_est_completee_et_non_refusee():
    """« exemple.fr » est un oubli courant, pas une attaque."""
    assert mail_charte.adresse_sure('exemple.fr/devis') == \
        'https://exemple.fr/devis'
    assert mail_charte.adresse_sure('https://ok.fr') == 'https://ok.fr'
    assert mail_charte.adresse_sure('mailto:a@b.fr') == 'mailto:a@b.fr'


@pytest.mark.parametrize('valeur', [
    'red; } body{display:none',
    '#FFF" onload="alert(1)',
    'url(javascript:alert(1))',
    'bleu',
    '#12345',
    '#GGGGGG',
])
def test_une_couleur_non_valable_retombe_sur_le_repli(valeur):
    """LES COULEURS FINISSENT DANS UN ATTRIBUT `style`.

    C'est la troisième surface, et la moins visible : une valeur libre y
    refermerait la porte que l'échappement du texte vient de fermer, en
    sortant du guillemet de l'attribut.
    """
    assert mail_charte._couleur(valeur, '#123456') == '#123456'


def test_une_couleur_non_valable_est_refusee_a_l_enregistrement(entreprise):
    """Le moteur retombe en silence ; le formulaire doit le DIRE.

    Les deux sont nécessaires : le repli évite un courriel cassé, le refus
    évite qu'une faute de frappe reste invisible jusqu'à ce que quelqu'un
    remarque que la couleur n'a pas changé.

    **LA VALEUR D'ESSAI TIENT EN SEPT CARACTÈRES, ET C'EST ESSENTIEL.**
    Mesuré par mutation : avec « rouge foncé » (onze caractères), ce test
    passait même en ayant retiré toute la validation du formulaire — c'est
    le `max_length=7` du modèle qui refusait, pas la règle écrite ici. Le
    test mesurait donc une contrainte que je n'avais pas posée.
    """
    for mauvaise in ('rouge', '#12345', '#GGG'):
        formulaire = FormulaireCharteEmail(
            data=_formulaire_complet(couleur_entete=mauvaise),
            instance=CharteEmail(company=entreprise))
        assert len(mauvaise) <= 7, 'sinon max_length refuserait à notre place'
        assert not formulaire.is_valid(), mauvaise
        assert 'couleur_entete' in formulaire.errors, mauvaise


# ═══════════════════════════════════════════════════════════════════════════
#  2. Plus aucune couleur écrite en dur
# ═══════════════════════════════════════════════════════════════════════════

def test_une_charte_vide_prend_les_couleurs_de_l_entreprise(entreprise):
    """RIEN N'EST OBLIGATOIRE, et une charte vide rend un courriel correct.

    Un défaut en dur dans le modèle aurait figé la couleur du jour où la
    charte a été créée : une entreprise qui change sa couleur primaire ne
    l'aurait pas vue dans ses courriels.
    """
    couleurs = mail_charte.palette(CharteEmail(company=entreprise))
    assert couleurs['bouton'] == '#B2492C'   # primary_color
    assert couleurs['entete'] == '#0B3D2C'   # secondary_color
    assert couleurs['titre'] == '#0B3D2C'


def test_la_charte_prend_le_pas_sur_l_entreprise(entreprise):
    couleurs = mail_charte.palette(CharteEmail(
        company=entreprise, couleur_bouton='#E0A500'))
    assert couleurs['bouton'] == '#E0A500'


@pytest.mark.parametrize('gabarit', sorted(GABARITS_DU_PORTAIL))
def test_aucun_gabarit_du_portail_ne_porte_plus_la_marque_en_dur(
        entreprise, gabarit):
    """LE DÉFAUT D'ORIGINE, SURVEILLÉ GABARIT PAR GABARIT.

    Les sept gabarits portaient `#1C120A` et `#D4A843` — l'identité d'une
    marque précise — si bien que toutes les entreprises recevaient celle-là.
    Ce test ne lit pas les fichiers : il REND le gabarit avec une charte qui
    dit autre chose, et vérifie que la marque n'apparaît pas. Un `grep` sur
    les sources passerait alors même que l'enveloppe serait restée en dur.
    """
    charte = _charte(entreprise, couleur_entete='#111827',
                     couleur_bouton='#E0A500', couleur_titre='#111827')
    contexte = dict(mail_charte.contexte_de_charte(entreprise))
    contexte['company'] = entreprise
    contexte.update(GABARITS_DU_PORTAIL[gabarit])

    html = render_to_string(gabarit, contexte)

    for teinte in TEINTES_DE_LA_MARQUE:
        assert teinte not in html.lower(), (
            '%s porte encore %s' % (gabarit, teinte))

    # LA COULEUR VÉRIFIÉE EST CELLE DE L'EN-TÊTE, pas celle du bouton.
    # Mesuré : `client_signup_pending_admin` et `client_signup_rejected`
    # n'ont jamais porté de bouton — ils annoncent une attente et un refus,
    # il n'y a rien à aller voir. Exiger la couleur de bouton partout faisait
    # échouer ces deux-là pour une raison qui n'a rien à voir avec la charte.
    assert '#111827' in html, (
        '%s n’a pas pris la couleur d’en-tête de la charte' % gabarit)
    assert charte.pk is not None
    # Le contenu est bien rendu : un bloc `corps` vide donnerait une
    # enveloppe correcte et un message vide, ce que l'absence de teinte de
    # marque ne détecterait pas.
    assert 'Camille' in html, '%s n’a rien affiché du contenu' % gabarit


def test_le_gabarit_du_code_provisoire_garde_sa_police_a_largeur_fixe(
        entreprise):
    """UNE EXCEPTION ASSUMÉE, ET MESURÉE.

    Le code d'accès se recopie à la main. Une entreprise qui choisit Georgia
    pour ses courriels ne doit pas, par ce choix, rendre son code ambigu :
    en police à empattements un « 5 » et un « S » se confondent. La largeur
    fixe est ici une mesure de lisibilité, pas une préférence — donc elle ne
    vient pas de la charte.
    """
    _charte(entreprise, police='serif')

    class FauxCompte:
        email = 'camille@exemple.fr'

    contexte = dict(mail_charte.contexte_de_charte(entreprise))
    contexte.update({'company': entreprise, 'prenom': 'Camille',
                     'compte': FauxCompte(), 'code': 'K7M4QX',
                     'url_connexion': 'https://x.fr/connexion'})
    html = render_to_string('client_portal/emails/acces_portail_code.html',
                            contexte)

    assert 'Georgia' in html, 'la police de la charte devrait habiller le reste'
    indice = html.index('K7M4QX')
    bloc_du_code = html[max(0, indice - 400):indice]
    assert 'monospace' in bloc_du_code, (
        'le code doit rester en largeur fixe quelle que soit la charte')


# ═══════════════════════════════════════════════════════════════════════════
#  3. Un courriel qu'on compose n'écrit pas en base
# ═══════════════════════════════════════════════════════════════════════════

def test_composer_un_courriel_ne_cree_aucune_ligne(entreprise):
    """`charte_de()` rend une instance NON ENREGISTRÉE quand la ligne manque.

    Un `get_or_create` ici créerait des lignes au fil des envois, y compris
    depuis une tâche de fond, et rendrait le premier envoi d'une entreprise
    plus lent que les suivants sans que personne comprenne pourquoi.
    """
    assert CharteEmail.objects.count() == 0

    charte = mail_charte.charte_de(entreprise)
    mail_charte.rendre_html(charte, [{'type': 'titre', 'texte': 'Bonjour'}])

    assert charte.pk is None
    assert CharteEmail.objects.count() == 0


def test_charte_de_rend_la_ligne_quand_elle_existe(entreprise):
    enregistree = _charte(entreprise, couleur_bouton='#E0A500')
    assert mail_charte.charte_de(entreprise).pk == enregistree.pk


def test_la_charte_est_bornee_a_son_entreprise(entreprise, voisine):
    """UNE CHARTE PAR ENTREPRISE, sans fuite d'une vers l'autre."""
    _charte(entreprise, couleur_bouton='#E0A500')
    assert mail_charte.charte_de(voisine).pk is None
    assert mail_charte.palette(mail_charte.charte_de(voisine))['bouton'] \
        != '#E0A500'


# ═══════════════════════════════════════════════════════════════════════════
#  4. Les campagnes existantes ne changent pas
# ═══════════════════════════════════════════════════════════════════════════

def _campagne(company, **extra):
    donnees = {
        'nom': 'Offre de printemps',
        'objet': 'Vos installations, révisées',
        'corps': 'Bonjour {prenom}, voici notre offre pour {nom}.',
        'cible': 'clients_actifs',
        'cadence': 'une_fois',
    }
    donnees.update(extra)
    return CampagneEmail.objects.create(company=company, **donnees)


@override_settings(ALLOWED_HOSTS=HOTES,
                   EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
def test_sans_blocs_la_campagne_part_en_texte_seul(entreprise):
    """UNE CAMPAGNE ENREGISTRÉE HIER NE DOIT PAS CHANGER D'APPARENCE.

    C'est la raison du défaut `list` sur le champ : la liste vide est le cas
    normal des campagnes existantes, et elle doit emprunter exactement le
    chemin d'avant.
    """
    campagne = _campagne(entreprise)
    Customer.objects.create(company=entreprise, name='Durand',
                            email='d@exemple.fr', is_active=True)
    mail.outbox.clear()

    parti, motif = service.envoyer_a_un_destinataire(
        campagne, 'd@exemple.fr', 'Durand', 'Camille')

    assert parti, motif
    assert len(mail.outbox) == 1
    assert mail.outbox[0].alternatives == [] or \
        not getattr(mail.outbox[0], 'alternatives', None)
    assert 'Bonjour Camille' in mail.outbox[0].body


@override_settings(ALLOWED_HOSTS=HOTES,
                   EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
def test_avec_des_blocs_la_campagne_part_en_deux_versions(entreprise):
    """DEUX VERSIONS, PAS UNE.

    Un courriel HTML sans équivalent texte est noté défavorablement par la
    plupart des filtres, et c'est la seule version que lisent les
    destinataires dont la messagerie bloque l'affichage HTML.
    """
    campagne = _campagne(entreprise, blocs=[
        {'type': 'titre', 'texte': 'Bonjour {prenom}'},
        {'type': 'bouton', 'texte': 'Voir', 'url': 'https://ok.fr/offre'},
    ])
    mail.outbox.clear()

    parti, motif = service.envoyer_a_un_destinataire(
        campagne, 'd@exemple.fr', 'Durand & Fils', 'Camille')

    assert parti, motif
    message = mail.outbox[0]
    assert len(message.alternatives) == 1
    html, genre = message.alternatives[0]
    assert genre == 'text/html'

    # Le marqueur est remplacé dans les DEUX versions.
    assert 'Bonjour Camille' in html
    assert 'Bonjour Camille' in message.body
    # L'adresse du bouton est écrite en entier dans la version texte : un
    # « cliquez ici » sans adresse est inutilisable sans le HTML.
    assert 'https://ok.fr/offre' in message.body
    # Le lien de désabonnement est dans les deux, apposé par le code.
    assert 'ne-plus-recevoir' in html
    assert 'ne-plus-recevoir' in message.body


def test_le_nom_d_un_client_ne_peut_pas_injecter_de_html(entreprise):
    """LA SUBSTITUTION PRÉCÈDE L'ÉCHAPPEMENT, et c'est le bon ordre.

    Un nom de fiche client est une donnée, pas du balisage. « Dupont & Fils »
    doit s'afficher tel quel — donc échappé une seule fois — et une fiche
    nommée `<script>` ne doit pas devenir une balise.
    """
    campagne = _campagne(entreprise, blocs=[
        {'type': 'paragraphe', 'texte': 'Bonjour {nom}'}])
    html, texte = service.composer_en_deux_versions(
        campagne, '<script>alert(1)</script>', 'Camille',
        'https://x.fr/stop')

    assert '<script' not in html.lower()
    assert 'Dupont' not in html
    html2, _t = service.composer_en_deux_versions(
        campagne, 'Dupont & Fils', 'Camille', 'https://x.fr/stop')
    assert 'Dupont &amp; Fils' in html2
    assert '&amp;amp;' not in html2, 'échappé deux fois'


def test_un_marqueur_n_est_pas_substitue_dans_une_adresse(entreprise):
    """`url` N'EST PAS PERSONNALISABLE, délibérément.

    Substituer dans une adresse permettrait de fabriquer une destination à
    partir du nom d'un client — donc de faire pointer un bouton ailleurs
    selon le destinataire, sans que cela se voie à la relecture.
    """
    campagne = _campagne(entreprise, blocs=[
        {'type': 'bouton', 'texte': 'Voir',
         'url': 'https://ok.fr/{prenom}'}])
    html, _texte = service.composer_en_deux_versions(
        campagne, 'Durand', 'Camille', 'https://x.fr/stop')
    assert 'https://ok.fr/%7Bprenom%7D' in html or \
        'https://ok.fr/{prenom}' in html
    assert 'https://ok.fr/Camille' not in html


def test_la_mention_legale_est_ajoutee_aux_blocs_par_le_code(entreprise):
    """ELLE NE PEUT PAS ÊTRE OUBLIÉE.

    Un bloc de pied de page qu'il faudrait penser à composer soi-même
    manquerait un jour, et ce jour-là le message est illégal et le domaine
    se fait signaler — factures comprises.
    """
    campagne = _campagne(entreprise, blocs=[
        {'type': 'paragraphe', 'texte': 'Notre offre.'}])
    html, texte = service.composer_en_deux_versions(
        campagne, 'Durand', 'Camille', 'https://x.fr/stop')

    assert 'relation commerciale' in html
    assert 'relation commerciale' in texte
    assert 'https://x.fr/stop' in html
    assert 'https://x.fr/stop' in texte


# ═══════════════════════════════════════════════════════════════════════════
#  5. Les blocs reçus du navigateur sont nettoyés
# ═══════════════════════════════════════════════════════════════════════════

def test_un_type_de_bloc_inconnu_est_jete():
    """L'ÉCRAN NE PROUVE RIEN : le JSON s'écrit à la main."""
    propres = mail_charte.nettoyer_blocs([
        {'type': 'titre', 'texte': 'ok'},
        {'type': 'formulaire', 'action': 'https://voleur.fr'},
        {'type': 'script', 'texte': 'alert(1)'},
        'pas un dictionnaire',
        None,
    ])
    assert [b['type'] for b in propres] == ['titre']


def test_les_cles_en_trop_sont_jetees():
    """Une clé inconnue pourrait devenir un attribut si le rendu évoluait."""
    propres = mail_charte.nettoyer_blocs([
        {'type': 'bouton', 'texte': 'Voir', 'url': 'https://ok.fr',
         'onclick': 'alert(1)', 'style': 'position:fixed', 'target': '_blank'},
    ])
    assert set(propres[0]) == {'type', 'texte', 'url'}


def test_les_volumes_sont_plafonnes():
    """SANS PLAFOND, un POST direct ferait écrire en base puis rendre à
    chaque destinataire une liste de 100 000 blocs."""
    propres = mail_charte.nettoyer_blocs(
        [{'type': 'paragraphe', 'texte': 'x' * 50000}] * 500)
    assert len(propres) == mail_charte.MAX_BLOCS
    assert len(propres[0]['texte']) == mail_charte.MAX_TEXTE

    liste = mail_charte.nettoyer_blocs(
        [{'type': 'liste', 'lignes': ['y' * 900] * 200}])
    assert len(liste[0]['lignes']) == mail_charte.MAX_LIGNES
    assert len(liste[0]['lignes'][0]) == mail_charte.MAX_LIGNE


def test_les_blocs_ne_sont_pas_echappes_au_stockage():
    """ÉCHAPPER AU STOCKAGE ÉCHAPPERAIT DEUX FOIS.

    Mesuré : le formulaire de modification afficherait « Dupont &amp; Fils »,
    et le deuxième enregistrement produirait « Dupont &amp;amp; Fils » dans
    le courriel.
    """
    propres = mail_charte.nettoyer_blocs([
        {'type': 'paragraphe', 'texte': 'Dupont & Fils <b>'}])
    assert propres[0]['texte'] == 'Dupont & Fils <b>'


# ═══════════════════════════════════════════════════════════════════════════
#  6. Le HTML produit tient dans une messagerie
# ═══════════════════════════════════════════════════════════════════════════

def test_le_courriel_n_emploie_rien_qu_une_messagerie_ignore(entreprise):
    """CE QUI NE FONCTIONNE PAS DANS UN COURRIEL, et pourquoi.

    * `<style>` : Gmail le supprime dans sa version mobile.
    * `<link>` : aucune messagerie ne charge une feuille externe.
    * `flex` et `grid` : Outlook sur Windows rend avec le moteur de Word.
    * `@font-face` : ignoré par Gmail, Outlook et Apple Mail.
    """
    charte = CharteEmail(company=entreprise)
    html = mail_charte.rendre_html(charte, [
        {'type': 'titre', 'texte': 'T'},
        {'type': 'paragraphe', 'texte': 'P'},
        {'type': 'liste', 'lignes': ['a', 'b']},
        {'type': 'image', 'url': 'https://ok.fr/i.png', 'alt': 'i'},
        {'type': 'bouton', 'texte': 'B', 'url': 'https://ok.fr'},
        {'type': 'separateur'},
        {'type': 'espace', 'hauteur': 20},
    ])
    minuscule = html.lower()
    for interdit in ('<style', '<link ', 'display:flex', 'display:grid',
                     '@font-face', 'position:absolute'):
        assert interdit not in minuscule, interdit


def test_la_largeur_est_bornee_a_ce_qu_outlook_supporte(entreprise):
    """Au-delà de 600 px, Outlook sur Windows COUPE la carte au lieu de la
    réduire. Le formulaire refuse donc une valeur plus grande que 800, et le
    défaut reste 600."""
    formulaire = FormulaireCharteEmail(
        data=_formulaire_complet(largeur_max='1200'),
        instance=CharteEmail(company=entreprise))
    assert not formulaire.is_valid()
    assert 'largeur_max' in formulaire.errors


def test_le_texte_de_l_entete_est_choisi_sur_la_luminosite():
    """UNE MOYENNE ARITHMÉTIQUE DONNERAIT DU NOIR SUR UN BLEU FONCÉ.

    L'œil est bien plus sensible au vert qu'au bleu : sans les coefficients
    de luminance perçue, `#2563EB` passait pour clair et recevait un texte
    noir, illisible.
    """
    assert mail_charte.texte_lisible_sur('#0B3D2C') == '#FFFFFF'
    assert mail_charte.texte_lisible_sur('#2563EB') == '#FFFFFF'
    assert mail_charte.texte_lisible_sur('#FFFFFF') == '#111111'
    assert mail_charte.texte_lisible_sur('#D4A843') == '#111111'
    # La forme courte doit être comprise, sinon elle passerait pour sombre.
    assert mail_charte.texte_lisible_sur('#FFF') == '#111111'


def test_la_version_texte_porte_les_adresses_en_entier(entreprise):
    texte = mail_charte.rendre_texte(CharteEmail(company=entreprise), [
        {'type': 'titre', 'texte': 'Votre devis'},
        {'type': 'bouton', 'texte': 'Voir le devis',
         'url': 'https://ok.fr/devis'},
    ])
    assert 'Votre devis' in texte
    assert 'https://ok.fr/devis' in texte
    assert '<' not in texte, 'la version texte ne doit porter aucune balise'


# ═══════════════════════════════════════════════════════════════════════════
#  7. L'écran — atteignable, borné, et son aperçu
# ═══════════════════════════════════════════════════════════════════════════

@override_settings(ALLOWED_HOSTS=HOTES)
def test_l_ecran_s_ouvre_pour_un_administrateur(patron):
    reponse = patron.get(reverse('core_charte_mail:charte'))
    assert reponse.status_code == 200
    assert 'Charte des e-mails' in reponse.content.decode()


@override_settings(ALLOWED_HOSTS=HOTES)
def test_l_entree_de_menu_est_vraiment_dans_la_page(patron):
    """ATTEIGNABLE, PAS SEULEMENT JOIGNABLE.

    `reverse()` réussit même si aucun lien ne mène à la page : ce dépôt
    avait déjà un écran de réplication que rien ne désignait. On cherche donc
    l'adresse dans le HTML rendu.
    """
    reponse = patron.get(reverse('core:dashboard'))
    assert reponse.status_code == 200
    assert reverse('core_charte_mail:charte') in reponse.content.decode()


@override_settings(ALLOWED_HOSTS=HOTES)
def test_un_non_administrateur_est_refuse(entreprise, client):
    utilisateur = User.objects.create_user(
        username='ouvrier-charte', email='o@elys.test',
        password='tourbillon-de-sable-91')
    utilisateur.profile.role = 'user'
    utilisateur.profile.companies.add(entreprise)
    utilisateur.profile.current_company = entreprise
    utilisateur.profile.save()
    client.force_login(utilisateur)

    reponse = client.get(reverse('core_charte_mail:charte'))
    assert reponse.status_code == 302


@override_settings(ALLOWED_HOSTS=HOTES)
def test_l_ecran_enregistre_et_note_qui_a_modifie(entreprise, client):
    client, utilisateur = _admin(entreprise, client)
    reponse = client.post(
        reverse('core_charte_mail:charte'),
        _formulaire_complet(couleur_bouton='#E0A500', police='serif'))

    assert reponse.status_code == 302
    charte = CharteEmail.objects.get(company=entreprise)
    assert charte.couleur_bouton == '#E0A500'
    assert charte.police == 'serif'
    assert charte.modifiee_par_id == utilisateur.pk


@override_settings(ALLOWED_HOSTS=HOTES)
def test_une_couleur_laissee_vide_reste_vide(entreprise, patron):
    """LE PIÈGE DU SÉLECTEUR DE COULEUR NATIF.

    Un `<input type="color">` ne peut pas être vide : le standard impose un
    `#rrggbb`, et laissé intact il poste `#000000`. Or la chaîne vide veut
    dire ici « prends celle de l'entreprise », et c'est le défaut de dix
    champs. Un sélecteur natif seul aurait donc transformé, au premier
    enregistrement, dix couleurs automatiques en dix noirs.
    """
    patron.post(reverse('core_charte_mail:charte'), _formulaire_complet())

    charte = CharteEmail.objects.get(company=entreprise)
    for nom in CHAMPS_COULEUR:
        assert getattr(charte, nom) == '', nom
    assert mail_charte.palette(charte)['bouton'] == '#B2492C'


@override_settings(ALLOWED_HOSTS=HOTES)
def test_l_apercu_montre_les_valeurs_NON_enregistrees(entreprise, patron):
    """SANS CELA, régler une charte voudrait dire enregistrer, s'envoyer un
    courriel, attendre, regarder, recommencer — plusieurs minutes par
    couleur."""
    reponse = patron.post(reverse('core_charte_mail:apercu'),
                          _formulaire_complet(couleur_bouton='#E0A500'))

    assert reponse.status_code == 200
    assert '#E0A500' in reponse.content.decode()
    assert not CharteEmail.objects.exists(), \
        'un aperçu ne doit rien enregistrer'


@override_settings(ALLOWED_HOSTS=HOTES)
def test_l_apercu_reste_visible_malgre_une_faute_de_frappe(entreprise, patron):
    """UNE SEULE COULEUR FAUSSE NE DOIT PAS FAIRE DISPARAÎTRE L'APERÇU.

    Sinon l'exploitant perd le seul repère qu'il a au moment où il se
    trompe, et ne sait plus quel réglage a produit quoi.
    """
    reponse = patron.post(
        reverse('core_charte_mail:apercu'),
        _formulaire_complet(couleur_entete='rouge', couleur_bouton='#E0A500'))

    assert reponse.status_code == 200
    contenu = reponse.content.decode()
    assert '#E0A500' in contenu
    assert 'rouge' not in contenu


@override_settings(ALLOWED_HOSTS=HOTES)
def test_l_apercu_est_refuse_a_qui_n_est_pas_administrateur(
        entreprise, client):
    utilisateur = User.objects.create_user(
        username='ouvrier-apercu', email='o2@elys.test',
        password='tourbillon-de-sable-91')
    utilisateur.profile.role = 'user'
    utilisateur.profile.companies.add(entreprise)
    utilisateur.profile.current_company = entreprise
    utilisateur.profile.save()
    client.force_login(utilisateur)

    reponse = client.post(reverse('core_charte_mail:apercu'),
                          _formulaire_complet())
    assert reponse.status_code == 400


@override_settings(ALLOWED_HOSTS=HOTES,
                   EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
def test_l_essai_part_a_l_adresse_du_compte_et_pas_ailleurs(
        entreprise, client):
    """AUCUN CHAMP D'ADRESSE, et c'est volontaire : un champ libre ici serait
    un formulaire d'envoi de courriel à n'importe qui, hébergé sur l'ERP et
    signé par son serveur."""
    client, utilisateur = _admin(entreprise, client)
    mail.outbox.clear()

    reponse = client.post(reverse('core_charte_mail:essai'),
                          {'adresse': 'victime@ailleurs.fr'})

    assert reponse.status_code == 302
    assert len(mail.outbox) == 1
    assert mail.outbox[0].to == [utilisateur.email]
    assert len(mail.outbox[0].alternatives) == 1


# ═══════════════════════════════════════════════════════════════════════════
#  8. Le compositeur de blocs dans l'écran des campagnes
# ═══════════════════════════════════════════════════════════════════════════

@override_settings(ALLOWED_HOSTS=HOTES)
def test_l_ecran_de_campagne_enregistre_les_blocs(entreprise, patron):
    reponse = patron.post(reverse('crm_campagnes:nouvelle'), {
        'nom': 'Offre', 'objet': 'Objet', 'corps': 'Texte de repli',
        'cible': 'clients_actifs', 'cadence': 'une_fois',
        'blocs_json': json.dumps([
            {'type': 'titre', 'texte': 'Bonjour {prenom}'},
            {'type': 'bouton', 'texte': 'Voir', 'url': 'https://ok.fr'},
        ]),
    })
    assert reponse.status_code == 302
    campagne = CampagneEmail.objects.get(company=entreprise)
    assert [b['type'] for b in campagne.blocs] == ['titre', 'bouton']


@override_settings(ALLOWED_HOSTS=HOTES)
def test_un_json_abime_ne_vide_pas_la_composition(entreprise, patron):
    """ENREGISTRER UNE LISTE VIDE FERAIT PERDRE LE MESSAGE SANS RIEN DIRE.

    Le champ caché peut arriver abîmé : extension de navigateur,
    copier-coller, requête écrite à la main. On refuse en le nommant, ce qui
    laisse la page telle quelle.
    """
    campagne = _campagne(entreprise, blocs=[
        {'type': 'titre', 'texte': 'À garder'}])

    reponse = patron.post(
        reverse('crm_campagnes:editer', kwargs={'pk': campagne.pk}), {
            'nom': 'Offre', 'objet': 'Objet', 'corps': 'Texte',
            'cible': 'clients_actifs', 'cadence': 'une_fois',
            'blocs_json': '{ceci n’est pas du JSON',
        })

    assert reponse.status_code == 200
    campagne.refresh_from_db()
    assert campagne.blocs == [{'type': 'titre', 'texte': 'À garder'}]


@override_settings(ALLOWED_HOSTS=HOTES)
def test_l_apercu_de_campagne_remplit_les_marqueurs(entreprise, patron):
    reponse = patron.post(reverse('crm_campagnes:apercu_nouvelle'), {
        'objet': 'Objet', 'corps': '',
        'blocs_json': json.dumps([
            {'type': 'paragraphe', 'texte': 'Bonjour {prenom}'}]),
    })
    assert reponse.status_code == 200
    contenu = reponse.content.decode()
    assert 'Bonjour Camille' in contenu
    assert '{prenom}' not in contenu


@override_settings(ALLOWED_HOSTS=HOTES)
def test_l_apercu_de_campagne_sans_bloc_montre_le_texte_brut(
        entreprise, patron):
    """IL MONTRE CE QUI PARTIRA VRAIMENT, et non une version embellie qui
    n'existe pas."""
    reponse = patron.post(reverse('crm_campagnes:apercu_nouvelle'), {
        'objet': 'Objet', 'corps': 'Bonjour {prenom}, notre offre.',
        'blocs_json': '[]',
    })
    contenu = reponse.content.decode()
    assert 'texte simple' in contenu
    assert 'Bonjour Camille' in contenu


@override_settings(ALLOWED_HOSTS=HOTES)
def test_l_apercu_d_une_campagne_voisine_est_refuse(entreprise, voisine,
                                                    patron):
    """BORNÉ À L'ENTREPRISE, comme tout le reste de cet écran."""
    etrangere = _campagne(voisine, blocs=[{'type': 'titre', 'texte': 'x'}])
    reponse = patron.post(
        reverse('crm_campagnes:apercu', kwargs={'pk': etrangere.pk}),
        {'objet': 'o', 'corps': '', 'blocs_json': '[]'})
    assert reponse.status_code == 404


# ═══════════════════════════════════════════════════════════════════════════
#  9. L'en-tête de l'enveloppe commune — un comportement subtil, verrouillé
# ═══════════════════════════════════════════════════════════════════════════

def _rendre_enveloppe(contexte):
    from django.template import Context, Template

    return Template(
        '{% extends "emails/charte_base.html" %}'
        '{% block corps %}CORPS{% endblock %}'
    ).render(Context(contexte))


def test_l_entete_parait_par_defaut(entreprise):
    html = _rendre_enveloppe(dict(
        mail_charte.contexte_de_charte(entreprise), company=entreprise))
    assert 'Élysiums Élec' in html
    assert 'CORPS' in html


def test_l_entete_disparait_quand_on_le_decoche(entreprise):
    """« Décoché, le courriel commence directement par son contenu » — utile
    pour un message qui doit ressembler à un courriel personnel."""
    _charte(entreprise, afficher_entete=False)
    html = _rendre_enveloppe(dict(
        mail_charte.contexte_de_charte(entreprise), company=entreprise))
    assert 'CORPS' in html
    assert '#0B3D2C' not in html, 'le bandeau d’en-tête est encore là'


def test_sans_contexte_de_charte_l_entete_reste_present():
    """LE CAS DÉGRADÉ, MESURÉ PLUTÔT QUE SUPPOSÉ.

    Si un expéditeur ajouté demain oublie d'injecter les valeurs de la
    charte, le courriel doit rester lisible — en-tête compris — avec les
    teintes de repli, et non perdre son bandeau en silence.

    La condition du gabarit s'appuie sur `charte.afficher_entete is None`.
    Vérifié : dans un gabarit Django, une variable ABSENTE est bien égale à
    `None` (`smartif` résout avec `ignore_failures=True`), tandis que
    `False` ne l'est pas. Les deux cas se distinguent donc, et c'est ce que
    ce test fixe — une lecture rapide du gabarit pourrait conclure l'inverse.
    """
    html = _rendre_enveloppe({'charte_entete_titre': 'Sans charte'})
    assert 'CORPS' in html
    assert 'Sans charte' in html


@override_settings(ALLOWED_HOSTS=HOTES)
def test_l_apercu_ne_plante_pas_quand_un_logo_vient_d_etre_choisi(
        entreprise, patron):
    """UN FICHIER TOUT JUSTE CHOISI MÈNE À UNE ADRESSE QUI N'EXISTE PAS.

    Mesuré, après m'être trompé une première fois : lire le `.url` d'un
    fichier téléversé mais non enregistré **ne lève pas**. Il rend
    `/media/logo.png` — une adresse que rien ne sert, et pas même celle
    qu'aura le fichier après enregistrement (`charte_email/logos/…`).

    L'aperçu montrait donc une image cassée à l'instant précis où
    l'exploitant venait de choisir son logo, sans rien qui lui dise si le
    problème venait de son fichier ou de l'aperçu. Il montre maintenant le
    logo DÉJÀ enregistré : c'est celui qui partirait si un courriel était
    expédié maintenant, donc la seule chose honnête à afficher.
    """
    from django.core.files.uploadedfile import SimpleUploadedFile

    # Un PNG 1×1 valide : `ImageField` refuse un fichier qui n'est pas une
    # image, et l'aperçu doit être mesuré sur le chemin normal.
    png = bytes.fromhex(
        '89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489'
        '0000000a49444154789c63000100000500010d0a2db40000000049454e44ae4260'
        '82')
    donnees = _formulaire_complet(couleur_bouton='#E0A500')
    donnees['logo'] = SimpleUploadedFile('logo.png', png,
                                         content_type='image/png')

    reponse = patron.post(reverse('core_charte_mail:apercu'), donnees)

    assert reponse.status_code == 200
    contenu = reponse.content.decode()
    assert '#E0A500' in contenu
    assert '/media/logo.png' not in contenu, (
        'l’aperçu pointe sur une adresse que rien ne sert')
    assert not CharteEmail.objects.exists()


# ═══════════════════════════════════════════════════════════════════════════
#  10. Le code d'accès à l'ERP — habillé, mais jamais au prix de l'accès
# ═══════════════════════════════════════════════════════════════════════════

@override_settings(ALLOWED_HOSTS=HOTES,
                   EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
def test_le_code_d_acces_a_l_erp_part_habille_et_en_texte(entreprise):
    from apps.accounts.services import code_provisoire

    _charte(entreprise, couleur_bouton='#E0A500')
    utilisateur = User.objects.create_user(
        username='nouvelle-recrue', email='recrue@elys.test',
        password='tourbillon-de-sable-91')
    utilisateur.profile.companies.add(entreprise)
    utilisateur.profile.current_company = entreprise
    utilisateur.profile.save()
    mail.outbox.clear()

    parti, motif = code_provisoire.envoyer_le_code(utilisateur, 'K7M4QX')

    assert parti, motif
    message = mail.outbox[0]
    assert len(message.alternatives) == 1
    html = message.alternatives[0][0]

    # Le code est dans les deux versions, et en largeur fixe dans le HTML.
    assert 'K7M4QX' in message.body
    assert 'K7M4QX' in html
    indice = html.index('K7M4QX')
    assert 'monospace' in html[max(0, indice - 400):indice], (
        'le code doit rester en largeur fixe : en police à empattements, '
        'un « 5 » et un « S » se confondent')
    assert '#E0A500' in html, 'la charte n’habille pas ce courriel'


@override_settings(ALLOWED_HOSTS=HOTES,
                   EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
def test_un_compte_sans_entreprise_recoit_quand_meme_son_code(db):
    """UNE APPARENCE ABSENTE NE DOIT PAS RETENIR UN ACCÈS.

    Un superadmin de l'appliance, ou un compte tout juste créé, n'a pas
    d'entreprise courante — donc pas de charte. Le courriel repart alors en
    texte seul, exactement comme avant la charte. Ce message porte un code
    d'accès : il ne doit jamais échouer à cause de son habillage.
    """
    from apps.accounts.services import code_provisoire

    utilisateur = User.objects.create_user(
        username='sans-entreprise', email='seul@elys.test',
        password='tourbillon-de-sable-91')
    mail.outbox.clear()

    parti, motif = code_provisoire.envoyer_le_code(utilisateur, 'K7M4QX')

    assert parti, motif
    assert len(mail.outbox) == 1
    assert not getattr(mail.outbox[0], 'alternatives', None)
    assert 'K7M4QX' in mail.outbox[0].body


@override_settings(ALLOWED_HOSTS=HOTES)
def test_une_campagne_en_blocs_n_exige_plus_de_texte(entreprise, patron):
    """LE CHAMP « MESSAGE » NE SERT À RIEN QUAND IL Y A DES BLOCS.

    La version texte du courriel est alors tirée des blocs eux-mêmes :
    exiger ce champ obligeait à remplir une case que l'envoi n'ouvre jamais.
    """
    reponse = patron.post(reverse('crm_campagnes:nouvelle'), {
        'nom': 'Offre', 'objet': 'Objet', 'corps': '',
        'cible': 'clients_actifs', 'cadence': 'une_fois',
        'blocs_json': json.dumps([
            {'type': 'paragraphe', 'texte': 'Tout est dans les blocs.'}]),
    })
    assert reponse.status_code == 302
    campagne = CampagneEmail.objects.get(company=entreprise)
    assert campagne.corps == ''
    assert campagne.blocs


@override_settings(ALLOWED_HOSTS=HOTES)
def test_une_campagne_sans_texte_ni_blocs_est_refusee(entreprise, patron):
    """L'UN DES DEUX DOIT EXISTER : un courriel vide, lui, part vraiment."""
    reponse = patron.post(reverse('crm_campagnes:nouvelle'), {
        'nom': 'Offre', 'objet': 'Objet', 'corps': '',
        'cible': 'clients_actifs', 'cadence': 'une_fois',
        'blocs_json': '[]',
    })
    assert reponse.status_code == 200
    assert not CampagneEmail.objects.exists()


# ═══════════════════════════════════════════════════════════════════════════
#  11. Deux listes de types ne doivent pas diverger
# ═══════════════════════════════════════════════════════════════════════════

def test_les_deux_tables_de_types_de_blocs_s_accordent():
    """LE MÊME DÉFAUT QUE DEUX SCRIPTS QUI ÉNUMÈRENT LEURS FICHIERS.

    `FABRIQUES` dit comment rendre chaque type ; `CLES_PAR_TYPE` dit ce
    qu'il peut porter. Un type présent dans l'une et absent de l'autre ne
    lève pas :

    * absent de `CLES_PAR_TYPE`, il est silencieusement jeté par
      `nettoyer_blocs` — l'exploitant compose un bloc, enregistre, et il a
      disparu ;
    * absent de `FABRIQUES`, il est accepté et stocké, puis ignoré au
      rendu — il n'apparaît jamais dans le courriel.

    Dans les deux cas rien ne s'affiche et rien ne s'écrit dans un journal.
    """
    assert set(mail_charte.FABRIQUES) == set(mail_charte.CLES_PAR_TYPE), (
        'FABRIQUES: %s / CLES_PAR_TYPE: %s'
        % (sorted(mail_charte.FABRIQUES), sorted(mail_charte.CLES_PAR_TYPE)))


def test_chaque_type_de_bloc_sait_se_rendre_en_texte(entreprise):
    """SINON LE BLOC DISPARAÎT DE LA VERSION TEXTE, en silence.

    `rendre_texte` traite les types un par un. Un type ajouté au HTML sans
    l'être ici donnerait un courriel complet en HTML et amputé en texte —
    c'est-à-dire pour les destinataires dont la messagerie bloque le HTML.
    """
    charte = CharteEmail(company=entreprise)
    exemples = {
        'titre': {'texte': 'MARQUEUR-TITRE'},
        'paragraphe': {'texte': 'MARQUEUR-PARAGRAPHE'},
        'liste': {'lignes': ['MARQUEUR-LISTE']},
        'image': {'url': 'https://ok.fr/i.png', 'alt': 'MARQUEUR-IMAGE'},
        'bouton': {'texte': 'MARQUEUR-BOUTON', 'url': 'https://ok.fr/b'},
        'code': {'texte': 'MARQUEUR-CODE', 'etiquette': 'Code'},
        'separateur': {},
        'espace': {},
    }
    assert set(exemples) == set(mail_charte.FABRIQUES), (
        'un type de bloc n’est pas couvert par ce test')

    for genre, valeurs in exemples.items():
        bloc = dict(valeurs, type=genre)
        html = mail_charte.rendre_html(charte, [bloc])
        texte = mail_charte.rendre_texte(charte, [bloc])
        marqueur = next(
            (v for v in valeurs.values()
             if isinstance(v, str) and v.startswith('MARQUEUR')), None)
        if marqueur is None and valeurs.get('lignes'):
            marqueur = valeurs['lignes'][0]
        if marqueur is None:
            # Séparateur et espace ne portent pas de texte : on vérifie
            # seulement qu'ils produisent quelque chose en HTML.
            assert '<tr>' in html, genre
            continue
        assert marqueur in html, '%s absent du HTML' % genre
        assert marqueur in texte, '%s absent de la version texte' % genre


# ═══════════════════════════════════════════════════════════════════════════
#  12. La partie texte des courriels du portail n'est plus vide
# ═══════════════════════════════════════════════════════════════════════════

def test_le_texte_derive_garde_les_adresses_des_boutons(entreprise):
    """CE QUE `strip_tags` SEUL PERDRAIT.

    Il garde le libellé d'un bouton (« Confirmer mon email ») et jette sa
    destination : le texte serait lisible et inutilisable. Les adresses sont
    donc relevées et listées à la fin.
    """
    contexte = dict(mail_charte.contexte_de_charte(entreprise))
    contexte.update({'company': entreprise, 'first_name': 'Camille',
                     'login_url': 'https://x.fr/connexion-unique'})
    html = render_to_string(
        'client_portal/emails/client_signup_approved.html', contexte)

    texte = mail_charte.texte_depuis_html(html)

    assert 'Camille' in texte
    assert 'espace client' in texte
    assert '<' not in texte, 'le texte ne doit porter aucune balise'
    assert 'https://x.fr/connexion-unique' in texte, (
        'l’adresse du bouton a disparu : le message serait inutilisable')


def test_le_texte_derive_ne_repete_pas_une_adresse_deja_ecrite(entreprise):
    """L'e-mail de confirmation écrit son lien DEUX fois : dans le bouton et
    en clair sous lui. Le lister une troisième fois serait du bruit."""
    contexte = dict(mail_charte.contexte_de_charte(entreprise))
    contexte.update({'company': entreprise, 'first_name': 'Camille',
                     'verification_url': 'https://x.fr/v/abc'})
    html = render_to_string(
        'client_portal/emails/client_verify_email.html', contexte)

    texte = mail_charte.texte_depuis_html(html)
    assert texte.count('https://x.fr/v/abc') == 1


@override_settings(ALLOWED_HOSTS=HOTES,
                   EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
def test_un_courriel_d_inscription_part_avec_une_partie_texte(entreprise):
    """ELLE ÉTAIT VIDE : `message=''`.

    Deux conséquences mesurables : les filtres notent défavorablement un
    message HTML sans équivalent texte — et ces courriels portent le lien de
    confirmation sans lequel aucun compte ne se crée — et les messageries
    qui bloquent le HTML n'affichaient rien du tout.
    """
    from apps.portals.services import signup_service

    mail.outbox.clear()
    signup_service._send_email(
        subject='Confirmez votre adresse',
        template='client_portal/emails/client_verify_email.html',
        context={'company': entreprise, 'first_name': 'Camille',
                 'verification_url': 'https://x.fr/v/abc'},
        recipient='camille@exemple.fr')

    assert len(mail.outbox) == 1
    message = mail.outbox[0]
    assert message.body.strip(), 'la partie texte est encore vide'
    assert 'Camille' in message.body
    assert 'https://x.fr/v/abc' in message.body
    assert message.alternatives[0][1] == 'text/html'
