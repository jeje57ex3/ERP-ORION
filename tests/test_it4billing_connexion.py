"""La liaison vers IT4Billing : réglages et vérification.

CE QUE CETTE PAGE EST, ET CE QU'ELLE N'EST PAS

`apps/fiscal_pt` sait composer un document portugais conforme, mais le
numéro de certificat de l'AT reste à obtenir — et seule l'entreprise peut
l'obtenir. Tant qu'il vaut « 0 », une facture portugaise émise par Orion
n'est pas un document légal. IT4Billing, lui, est certifié.

**IT4Billing n'a pas d'API publique.** Sa page de fonctionnalités ne
mentionne ni API, ni webservice, ni accès développeur ; le seul
connecteur public connu l'écrit explicitement et rejoue les requêtes de
l'application web. Cet écran enregistre donc une connexion et l'éprouve ;
il n'émet aucun document.

POURQUOI CES TESTS PASSENT PAR DES POST ET LISENT LE HTML

Le dossier porte la trace de six cas de « code juste que rien n'appelle » :
du SAF-T dont les tables étaient composées mais pas lues, un formulaire
d'encaissement sans aucun appelant, des moyens de paiement acceptés par le
modèle et offerts par aucun écran. **Vérifier qu'une fonction accepte
quelque chose ne prouve rien sur ce qu'un utilisateur peut faire.** Ces
tests ouvrent donc les pages, lisent le HTML rendu, et envoient de vrais
POST.

LE RÉSEAU N'EST JAMAIS TOUCHÉ

`requests.Session` est remplacé par un double qui note ce qu'on lui
demande. C'est ce double qui permet la vérification la plus importante du
fichier : **sans la case cochée, aucun mot de passe ne part**.
"""
import pytest
from cryptography.fernet import Fernet
from django.urls import reverse

from apps.core.models import Company
from apps.fiscal_pt import it4billing
from apps.fiscal_pt.models import ConnexionIT4Billing


# ── Les doubles de réseau ────────────────────────────────────────────────────

#: Une page de connexion ASP.NET telle qu'IT4Billing en sert : des champs
#: cachés indispensables, des noms préfixés, et un `<div>` jamais refermé.
#: Le dernier détail n'est pas une coquetterie — le seul connecteur public
#: connu relève « badly closed HTML (a <div> is left open) » sur leurs
#: pages, et c'est la raison pour laquelle on emploie un analyseur
#: tolérant plutôt qu'une expression régulière.
PAGE_DE_CONNEXION = """
<html><body><div class="panneau">
<form method="post" action="./Login.aspx" id="form1">
  <input type="hidden" name="__VIEWSTATE" value="JETON-A-RENVOYER">
  <input type="hidden" name="__EVENTVALIDATION" value="JETON-2">
  <input type="text" name="ctl00$ContentPlaceHolder1$txtUser" value="">
  <input type="password" name="ctl00$ContentPlaceHolder1$txtPassword">
  <input type="submit" name="ctl00$ContentPlaceHolder1$btnEntrar" value="Entrar">
</form>
</body></html>
"""

PAGE_APRES_SUCCES = '<html><body><h1>Documentos</h1><a href="/sair">Sair</a></body></html>'


class _Reponse:
    def __init__(self, status_code=200, text=''):
        self.status_code = status_code
        self.text = text


class _SessionDouble:
    """Note chaque requête, et rend ce qu'on lui a dit de rendre."""

    def __init__(self, page=PAGE_DE_CONNEXION, apres=PAGE_APRES_SUCCES,
                 code_get=200, code_post=200, panne=None):
        self.page = page
        self.apres = apres
        self.code_get = code_get
        self.code_post = code_post
        self.panne = panne
        self.gets = []
        self.posts = []

    def get(self, url, **kwargs):
        self.gets.append((url, kwargs))
        if self.panne:
            raise self.panne
        return _Reponse(self.code_get, self.page)

    def post(self, url, **kwargs):
        self.posts.append((url, kwargs))
        return _Reponse(self.code_post, self.apres)


@pytest.fixture
def reseau(monkeypatch):
    """Remplace `requests.Session` par le double, et le rend au test.

    On remplace la FABRIQUE et non la fonction `verifier` : ainsi tout le
    chemin réel est parcouru — lecture de la page, relevé des champs
    cachés, composition du POST — et c'est précisément ce chemin qu'on
    veut éprouver.
    """
    import requests
    double = _SessionDouble()
    monkeypatch.setattr(requests, 'Session', lambda: double)
    return double


# ── Les fixtures d'écran ─────────────────────────────────────────────────────

@pytest.fixture
def chiffrement(settings):
    settings.ORION_SECRET_ENCRYPTION_KEY = Fernet.generate_key().decode()


@pytest.fixture
def entreprise(db):
    return Company.objects.create(name='Orion Lusitana', slug='orion-it4b')


@pytest.fixture
def utilisateur(db, django_user_model):
    return django_user_model.objects.create_user(
        username='pedro-it4b', password='mot-de-passe-de-test', is_staff=True)


@pytest.fixture
def navigateur(client, utilisateur, entreprise, monkeypatch):
    client.force_login(utilisateur)
    from apps.fiscal_pt import views
    monkeypatch.setattr(views, '_company', lambda request: entreprise)
    return client


#: Un NIF portugais valide — le chiffre de contrôle est calculé, pas
#: inventé : `clean()` refuse un numéro mal formé, et un test qui
#: emploierait « 123456789 » échouerait pour cette raison-là.
def _nif_valide():
    base = '50000000'
    total = sum(int(c) * (9 - i) for i, c in enumerate(base))
    controle = 11 - (total % 11)
    return base + str(0 if controle >= 10 else controle)


NIF = _nif_valide()


def reglages(**surcharges):
    donnees = {
        'url_de_base': it4billing.URL_PAR_DEFAUT,
        'compte': NIF,
        'utilisateur': 'liaison@exemple.pt',
        'type_de_document': 'Fatura-Recibo',
        'moyen_de_paiement': 'Transferência',
        'id_taux_normal': '1', 'id_taux_reduit': '2',
        'id_taux_intermediaire': '3', 'id_taux_exonere': '4',
        'intervalle_minimal_ms': '1500',
    }
    donnees.update(surcharges)
    return donnees


# ── 1. La page existe, et on peut y arriver ──────────────────────────────────

def test_l_ecran_de_conformite_mene_a_la_liaison(navigateur, chiffrement):
    """UNE PAGE QUE RIEN NE RELIE N'EXISTE PAS.

    C'est le défaut que ce dossier a déjà payé six fois : du code juste,
    complet, testé, et qu'aucun écran n'atteint. On lit donc le HTML de
    l'écran de conformité et on y cherche le lien.
    """
    reponse = navigateur.get(reverse('fiscal_pt:index'))
    corps = reponse.content.decode()

    assert reponse.status_code == 200
    assert reverse('fiscal_pt:it4billing') in corps
    assert 'IT4Billing' in corps


def test_la_page_s_ouvre_sans_rien_de_configure(navigateur, chiffrement):
    """C'est l'état dans lequel on l'ouvre la première fois."""
    reponse = navigateur.get(reverse('fiscal_pt:it4billing'))

    assert reponse.status_code == 200
    assert ConnexionIT4Billing.objects.count() == 1


def test_la_page_annonce_l_absence_d_api(navigateur, chiffrement):
    """L'INFORMATION LA PLUS UTILE DE CETTE PAGE.

    Sans elle, l'utilisateur chercherait indéfiniment une « clé d'API
    IT4Billing » qui n'existe pas, et conclurait que l'ERP la demande mal.
    """
    corps = navigateur.get(reverse('fiscal_pt:it4billing')).content.decode()

    assert 'API' in corps
    assert "n’émet aucun document" in corps or "n'émet aucun document" in corps


def test_tous_les_champs_du_formulaire_sont_rendus(navigateur, chiffrement):
    """LE PIÈGE DU GABARIT QUI NOMME SES CHAMPS UN PAR UN.

    Déjà payé dans ce dépôt : un champ ajouté au formulaire n'apparaît
    nulle part à l'écran, et rien ne le signale — le réglage existe, il
    est enregistrable, et personne ne peut le saisir. Ce test compare le
    formulaire au HTML, donc il tombe le jour où le gabarit cesse de
    boucler.
    """
    reponse = navigateur.get(reverse('fiscal_pt:it4billing'))
    corps = reponse.content.decode()
    champs = list(reponse.context['form'].fields)

    assert len(champs) >= 11, f'formulaire inattendu : {champs}'
    manquants = [nom for nom in champs if f'name="{nom}"' not in corps]
    assert not manquants, f'champs absents du HTML rendu : {manquants}'


# ── 2. L'enregistrement ──────────────────────────────────────────────────────

def test_les_reglages_s_enregistrent_par_un_post(navigateur, chiffrement,
                                                 entreprise):
    reponse = navigateur.post(reverse('fiscal_pt:it4billing'), reglages())

    assert reponse.status_code == 302
    connexion = ConnexionIT4Billing.objects.get(company=entreprise)
    assert connexion.compte == NIF
    assert connexion.utilisateur == 'liaison@exemple.pt'
    assert connexion.type_de_document == 'Fatura-Recibo'


def test_une_adresse_en_clair_est_refusee(navigateur, chiffrement):
    """Le champ est libre pour survivre à un changement de domaine, mais
    il désigne la cible d'une requête SORTANTE faite par le serveur."""
    reponse = navigateur.post(
        reverse('fiscal_pt:it4billing'),
        reglages(url_de_base='http://app.it4billing.com'))

    assert reponse.status_code == 200
    assert reponse.context['form'].errors['url_de_base']


@pytest.mark.parametrize('adresse,raison', [
    ('http://app.it4billing.com', 'en clair'),
    ('https://u:p@app.it4billing.com', 'identifiant dans l’adresse'),
    ('https://app.it4billing.com/un/chemin', 'chemin'),
    ('app.it4billing.com', 'sans schéma'),
])
def test_le_garde_fou_de_l_adresse_refuse_les_formes_dangereuses(adresse,
                                                                 raison):
    assert it4billing.hote_autorise(adresse), raison


def test_le_garde_fou_accepte_l_hote_officiel():
    """Garde-fou du garde-fou : s'il refusait tout, les tests ci-dessus
    passeraient sans rien prouver."""
    assert it4billing.hote_autorise(it4billing.URL_PAR_DEFAUT) == ''


def test_le_nif_de_ces_tests_est_bien_valide():
    """GARDE-FOU DU FICHIER, et il a servi.

    Le NIF des tests est CALCULÉ. Une erreur dans ce calcul donnerait un
    numéro refusé par `clean()`, et tous les enregistrements de ce fichier
    échoueraient pour une raison sans rapport avec ce qu'ils mesurent.

    Note au lecteur : « 123456789 » EST un NIF valide — son chiffre de
    contrôle tombe juste. C'est contre-intuitif, et c'est pourquoi le
    numéro invalide employé plus bas est « 123456780 ».
    """
    from apps.fiscal_pt.models import valider_nif

    assert valider_nif(NIF) == NIF


def test_un_compte_mal_forme_est_refuse(navigateur, chiffrement):
    """Le compte est le NIF : un numéro dont le chiffre de contrôle est
    faux ne désigne aucun espace IT4Billing."""
    reponse = navigateur.post(reverse('fiscal_pt:it4billing'),
                              reglages(compte='123456780'))

    assert reponse.status_code == 200
    assert reponse.context['form'].errors['compte']


# ── 3. Le mot de passe ───────────────────────────────────────────────────────

def test_le_mot_de_passe_est_chiffre_en_base(navigateur, chiffrement,
                                             entreprise):
    navigateur.post(reverse('fiscal_pt:it4billing'),
                    reglages(mot_de_passe='secret-it4billing'))

    connexion = ConnexionIT4Billing.objects.get(company=entreprise)
    assert connexion.mot_de_passe == 'secret-it4billing'
    assert 'secret-it4billing' not in connexion.mot_de_passe_chiffre


def test_le_mot_de_passe_ne_reapparait_jamais_dans_la_page(navigateur,
                                                           chiffrement):
    """Un `PasswordInput` rendu avec sa valeur renverrait le mot de passe
    en clair dans le HTML, à chaque affichage de la page."""
    navigateur.post(reverse('fiscal_pt:it4billing'),
                    reglages(mot_de_passe='secret-it4billing'))

    corps = navigateur.get(reverse('fiscal_pt:it4billing')).content.decode()

    assert 'secret-it4billing' not in corps
    assert 'Enregistré' in corps


def test_un_post_refuse_ne_renvoie_pas_le_mot_de_passe_dans_la_page(
        navigateur, chiffrement):
    """LE CHEMIN QUI COMPTE VRAIMENT, et que le test du GET ne couvre pas.

    Sur un formulaire NON LIÉ, le champ de mot de passe n'a aucune valeur
    à réafficher : il est hors modèle et sans valeur initiale. Un
    `render_value=True` y serait donc sans effet, et un test qui ne
    regarderait que la page au repos le laisserait passer — mesuré.

    C'est après un POST REFUSÉ que la différence se voit : le formulaire
    est lié, il porte la valeur envoyée, et un `PasswordInput` qui rend sa
    valeur la réécrirait en clair dans le HTML — juste à côté du message
    d'erreur, là où l'utilisateur regarde.
    """
    reponse = navigateur.post(
        reverse('fiscal_pt:it4billing'),
        reglages(compte='123456780', mot_de_passe='secret-it4billing'))
    corps = reponse.content.decode()

    assert reponse.status_code == 200
    assert reponse.context['form'].errors, 'ce POST doit etre refuse'
    assert 'secret-it4billing' not in corps


def test_un_champ_vide_conserve_le_mot_de_passe(navigateur, chiffrement,
                                                entreprise):
    """LE DÉFAUT QUE CE FORMULAIRE ÉVITE.

    Sans cette règle, corriger le type de document effacerait le mot de
    passe — et la liaison cesserait de fonctionner pour une raison sans
    aucun rapport avec le geste qu'on vient de faire.
    """
    navigateur.post(reverse('fiscal_pt:it4billing'),
                    reglages(mot_de_passe='secret-it4billing'))
    navigateur.post(reverse('fiscal_pt:it4billing'),
                    reglages(type_de_document='Fatura'))

    connexion = ConnexionIT4Billing.objects.get(company=entreprise)
    assert connexion.type_de_document == 'Fatura'
    assert connexion.mot_de_passe == 'secret-it4billing'


def test_la_case_efface_vraiment_le_mot_de_passe(navigateur, chiffrement,
                                                 entreprise):
    """Vider volontairement n'est PAS la même chose que « ne rien
    changer » : sans cette case, le seul moyen d'effacer un mot de passe
    serait d'en saisir un faux."""
    navigateur.post(reverse('fiscal_pt:it4billing'),
                    reglages(mot_de_passe='secret-it4billing'))
    navigateur.post(reverse('fiscal_pt:it4billing'),
                    reglages(effacer_le_mot_de_passe='1'))

    connexion = ConnexionIT4Billing.objects.get(company=entreprise)
    assert not connexion.mot_de_passe_enregistre


def test_effacer_et_enregistrer_a_la_fois_est_refuse(navigateur, chiffrement):
    reponse = navigateur.post(
        reverse('fiscal_pt:it4billing'),
        reglages(mot_de_passe='x', effacer_le_mot_de_passe='1'))

    assert reponse.status_code == 200
    assert reponse.context['form'].non_field_errors()


def test_activer_sans_mot_de_passe_est_refuse(navigateur, chiffrement):
    """Une liaison « active » qui ne peut ouvrir aucune session est un
    état qui ment à l'écran."""
    reponse = navigateur.post(reverse('fiscal_pt:it4billing'),
                              reglages(est_active='1'))

    assert reponse.status_code == 200
    assert reponse.context['form'].errors['mot_de_passe']


def test_activer_avec_un_mot_de_passe_deja_enregistre_est_accepte(
        navigateur, chiffrement, entreprise):
    """Le pendant du test précédent : il ne doit pas exiger de RESAISIR le
    mot de passe à chaque activation."""
    navigateur.post(reverse('fiscal_pt:it4billing'),
                    reglages(mot_de_passe='secret-it4billing'))
    reponse = navigateur.post(reverse('fiscal_pt:it4billing'),
                              reglages(est_active='1'))

    assert reponse.status_code == 302
    assert ConnexionIT4Billing.objects.get(company=entreprise).est_active


def test_un_mot_de_passe_illisible_est_signale(navigateur, chiffrement,
                                               entreprise, settings):
    """Stocké mais indéchiffrable : la clé Fernet a changé.

    Arrive après une restauration de base sur une appliance dont le
    `.env` a été régénéré. Sans ce signal, l'écran annonce « enregistré »
    et la connexion échoue sans raison visible.
    """
    navigateur.post(reverse('fiscal_pt:it4billing'),
                    reglages(mot_de_passe='secret-it4billing'))
    settings.ORION_SECRET_ENCRYPTION_KEY = Fernet.generate_key().decode()

    corps = navigateur.get(reverse('fiscal_pt:it4billing')).content.decode()

    assert 'Illisible' in corps
    assert ConnexionIT4Billing.objects.get(
        company=entreprise).mot_de_passe_illisible


# ── 4. Le test de connexion ──────────────────────────────────────────────────

def test_le_test_refuse_un_get(navigateur, chiffrement):
    """Un GET qui tenterait une connexion partirait au survol d'un lien,
    à l'indexation ou au passage d'un antivirus — et consommerait des
    tentatives sur un compte tiers."""
    reponse = navigateur.get(reverse('fiscal_pt:it4billing_tester'))

    assert reponse.status_code == 405


def test_sans_la_case_aucun_mot_de_passe_ne_part(navigateur, chiffrement,
                                                 reseau):
    """LA VÉRIFICATION LA PLUS IMPORTANTE DE CE FICHIER.

    La première étape est une lecture et ne doit toucher à rien. Si elle
    envoyait les identifiants, un simple test de réglage pourrait
    verrouiller le compte IT4Billing — le seul connecteur public connu ne
    réessaie jamais une connexion refusée, précisément pour cette raison.
    """
    navigateur.post(reverse('fiscal_pt:it4billing'),
                    reglages(mot_de_passe='secret-it4billing'))

    reponse = navigateur.post(reverse('fiscal_pt:it4billing_tester'), {})

    assert reponse.status_code == 200
    assert len(reseau.gets) == 1, 'la page de connexion doit être lue'
    assert reseau.posts == [], 'aucun envoi ne doit partir sans la case'
    etapes = reponse.context['etapes']
    assert etapes[0]['ok'] is True
    assert etapes[1]['ok'] is None


def test_la_premiere_etape_vise_l_adresse_du_compte(navigateur, chiffrement,
                                                    reseau):
    navigateur.post(reverse('fiscal_pt:it4billing'), reglages())
    navigateur.post(reverse('fiscal_pt:it4billing_tester'), {})

    adresse = reseau.gets[0][0]
    assert adresse == f'{it4billing.URL_PAR_DEFAUT}/{NIF}/Login'


def test_les_identifiants_verifies_renvoient_les_champs_caches(
        navigateur, chiffrement, reseau):
    """CE QUE LE POST DOIT CONTENIR, ET POURQUOI.

    Leur application est une application ASP.NET à formulaires : elle
    refuse un envoi qui ne lui rend pas ses champs cachés. Un POST qui ne
    porterait que l'identifiant et le mot de passe échouerait, et
    l'échec ressemblerait à des identifiants faux.
    """
    navigateur.post(reverse('fiscal_pt:it4billing'),
                    reglages(mot_de_passe='secret-it4billing'))

    reponse = navigateur.post(reverse('fiscal_pt:it4billing_tester'),
                              {'avec_identifiants': '1'})

    assert len(reseau.posts) == 1
    envoye = reseau.posts[0][1]['data']
    assert envoye['__VIEWSTATE'] == 'JETON-A-RENVOYER'
    assert envoye['__EVENTVALIDATION'] == 'JETON-2'
    assert envoye['ctl00$ContentPlaceHolder1$txtUser'] == 'liaison@exemple.pt'
    assert (envoye['ctl00$ContentPlaceHolder1$txtPassword']
            == 'secret-it4billing')
    assert reponse.context['etapes'][1]['ok'] is True


def test_un_refus_d_identifiants_dit_de_ne_pas_insister(navigateur,
                                                        chiffrement, reseau):
    """IT4Billing ne dit pas « échec » : il resert son écran de connexion.

    Le message doit porter l'avertissement, parce que le réflexe naturel
    devant un refus est de réessayer — et c'est exactement ce qui
    verrouille le compte.
    """
    reseau.apres = PAGE_DE_CONNEXION
    navigateur.post(reverse('fiscal_pt:it4billing'),
                    reglages(mot_de_passe='mauvais'))

    reponse = navigateur.post(reverse('fiscal_pt:it4billing_tester'),
                              {'avec_identifiants': '1'})

    etape = reponse.context['etapes'][1]
    assert etape['ok'] is False
    assert 'verrouiller' in etape['detail']
    assert 'mauvais' not in reponse.content.decode()


def test_un_compte_inconnu_est_distingue_d_une_panne(navigateur, chiffrement,
                                                     reseau):
    """404 : le réglage est en cause, et l'écran doit le dire."""
    reseau.code_get = 404
    navigateur.post(reverse('fiscal_pt:it4billing'), reglages())

    reponse = navigateur.post(reverse('fiscal_pt:it4billing_tester'), {})

    etape = reponse.context['etapes'][0]
    assert etape['ok'] is False
    assert '404' in etape['detail']


def test_une_panne_de_reseau_n_accuse_pas_le_reglage(navigateur, chiffrement,
                                                     reseau):
    """UN DNS QUI NE RÉSOUT PAS N'EST PAS UN NIF FAUX.

    Confondre les deux enverrait l'utilisateur corriger un réglage
    correct, et il ne trouverait rien à corriger.
    """
    reseau.panne = OSError('nom d’hôte introuvable')
    navigateur.post(reverse('fiscal_pt:it4billing'), reglages())

    reponse = navigateur.post(reverse('fiscal_pt:it4billing_tester'), {})

    etape = reponse.context['etapes'][0]
    assert etape['ok'] is False
    assert 'n’est pas forcément en cause' in etape['detail']


def test_une_page_sans_champ_de_mot_de_passe_est_signalee(navigateur,
                                                          chiffrement, reseau):
    """Servie en 200, mais ce n'est pas l'écran attendu.

    Le prendre pour un succès ferait annoncer « compte joignable » à une
    page d'erreur, et le test de connexion ne vaudrait plus rien.
    """
    reseau.page = '<html><body><h1>Pagina nao encontrada</h1></body></html>'
    navigateur.post(reverse('fiscal_pt:it4billing'), reglages())

    reponse = navigateur.post(reverse('fiscal_pt:it4billing_tester'), {})

    assert reponse.context['etapes'][0]['ok'] is False


def test_verifier_sans_mot_de_passe_enregistre_ne_poste_rien(navigateur,
                                                             chiffrement,
                                                             reseau):
    """La case est désactivée à l'écran, mais un POST forgé la contourne.

    La garde doit donc être dans la vue, et pas seulement dans le HTML.
    """
    navigateur.post(reverse('fiscal_pt:it4billing'), reglages())

    reponse = navigateur.post(reverse('fiscal_pt:it4billing_tester'),
                              {'avec_identifiants': '1'})

    assert reseau.posts == []
    assert reponse.context['etapes'][1]['ok'] is False


# ── 5. Ce que le test laisse derrière lui ────────────────────────────────────

def test_le_verdict_est_conserve_et_reaffiche(navigateur, chiffrement,
                                              entreprise, reseau):
    """On doit pouvoir rouvrir la page et retrouver le dernier résultat
    sans relancer une connexion vers un compte tiers."""
    navigateur.post(reverse('fiscal_pt:it4billing'), reglages())
    navigateur.post(reverse('fiscal_pt:it4billing_tester'), {})

    connexion = ConnexionIT4Billing.objects.get(company=entreprise)
    assert connexion.derniere_verification is not None
    assert 'Compte joignable' in connexion.dernier_verdict

    avant = len(reseau.gets)
    corps = navigateur.get(reverse('fiscal_pt:it4billing')).content.decode()
    assert len(reseau.gets) == avant, 'rouvrir la page ne doit rien contacter'
    assert 'Compte joignable' in corps


def test_une_etape_non_verifiee_ne_compte_pas_pour_un_echec(navigateur,
                                                            chiffrement,
                                                            entreprise,
                                                            reseau):
    """Ne pas avoir envoyé le mot de passe n'est pas un défaut.

    Le compter pour un échec afficherait une liaison en panne alors qu'on
    a seulement choisi de ne pas l'éprouver jusqu'au bout.
    """
    navigateur.post(reverse('fiscal_pt:it4billing'),
                    reglages(mot_de_passe='secret-it4billing'))
    navigateur.post(reverse('fiscal_pt:it4billing_tester'), {})

    connexion = ConnexionIT4Billing.objects.get(company=entreprise)
    assert connexion.derniere_verification_reussie is True


# ── 6. L'isolement entre entreprises ─────────────────────────────────────────

def test_chaque_entreprise_a_sa_propre_liaison(navigateur, chiffrement,
                                               entreprise, monkeypatch):
    """Des identifiants IT4Billing sont des identifiants de facturation :
    une entreprise ne doit jamais voir ceux d'une autre."""
    autre = Company.objects.create(name='Autre', slug='autre-it4b')
    navigateur.post(reverse('fiscal_pt:it4billing'),
                    reglages(mot_de_passe='secret-it4billing'))

    from apps.fiscal_pt import views
    monkeypatch.setattr(views, '_company', lambda request: autre)
    reponse = navigateur.get(reverse('fiscal_pt:it4billing'))

    assert reponse.context['connexion'].company_id == autre.pk
    assert not reponse.context['connexion'].mot_de_passe_enregistre
    assert 'liaison@exemple.pt' not in reponse.content.decode()


# ── 7. L'analyseur de formulaire ─────────────────────────────────────────────

def test_le_lecteur_survit_a_un_div_jamais_referme():
    """Leurs pages en contiennent : une expression régulière s'y perdrait."""
    page = it4billing._lire(PAGE_DE_CONNEXION)

    assert page.action == './Login.aspx'
    assert page.champs['__VIEWSTATE'] == 'JETON-A-RENVOYER'
    assert page.noms_de_mot_de_passe == [
        'ctl00$ContentPlaceHolder1$txtPassword']


def test_le_lecteur_ignore_les_champs_sans_nom():
    """Un champ sans `name` n'est jamais envoyé par un navigateur ; le
    renvoyer quand même ferait diverger notre POST du leur."""
    page = it4billing._lire(
        '<form action="/x"><input type="text"><input name="a" value="1">'
        '<input type="password" name="p"></form>')

    assert list(page.champs) == ['a', 'p']


def test_l_adresse_refuse_un_compte_vide():
    connexion = ConnexionIT4Billing(url_de_base=it4billing.URL_PAR_DEFAUT,
                                    compte='')

    with pytest.raises(it4billing.ErreurIT4Billing):
        it4billing.adresse_de_connexion(connexion)
