# -*- coding: utf-8 -*-
"""L'ecran d'ajout d'une fourniture ne porte plus le catalogue entier.

CE QUI A ETE MESURE, ET POURQUOI CE N'ETAIT PAS UN N+1

Le `<select>` des articles ecrivait TOUT le catalogue actif dans la page,
chaque option portant sept attributs « data- ». Mesure, a chaud :

      10 articles ->    26 ms,   37 Ko, 20 requetes
   1 000 articles ->   294 ms,  274 Ko, 20 requetes
   8 000 articles -> 2 414 ms, 1 955 Ko, 21 requetes

Le nombre de requetes ne bougeait pas : la base n'y etait pour rien. Le
cout etait le poids de la page elle-meme, et il montait avec le catalogue
sans jamais redescendre -- avant meme le transfert, et avant que le
navigateur n'ait a construire 8 000 noeuds.

CE QUE CE FICHIER PROTEGE

Rendre moins d'options est facile ; le faire sans rien casser l'est moins.
Trois choses pouvaient se briser en silence, et chacune a son test :

1. ACCEPTER CE QU'ON NE REND PAS. La queryset de validation reste
   entiere : un article jamais ecrit dans la page doit pouvoir etre
   enregistre. Sinon la recherche proposerait des articles que
   l'enregistrement refuserait.
2. SANS ELARGIR CE QU'ON ACCEPTE. L'article d'une AUTRE societe doit
   rester refuse, a l'enregistrement comme a la recherche.
3. NE PAS PERDRE UN CHOIX DEJA FAIT. Rouvrir un achat, ou corriger un
   POST refuse, doit reafficher son article. Sans cela l'enregistrement
   suivant le detacherait sans rien dire.

Et la frontiere que le correctif ne doit pas deplacer : le prix de VENTE
et la marge ne sortent ni dans la page, ni dans le JSON.
"""
from datetime import date
from decimal import Decimal

import pytest
from django.urls import reverse

pytestmark = pytest.mark.django_db


# ─── Le decor ────────────────────────────────────────────────────────────────

def _societe(nom, slug):
    from apps.core.models import Company
    return Company.objects.create(name=nom, slug=slug)


def _salarie(django_user_model, societe, nom='salarie'):
    utilisateur = django_user_model.objects.create_user(
        username=nom, password='motdepasse-jetable')
    utilisateur.profile.companies.add(societe)
    utilisateur.profile.current_company = societe
    utilisateur.profile.save()
    return utilisateur


def _chantier(societe, nom='Rue des Lilas'):
    from apps.btp.models import BTPProject
    from apps.crm.models import Customer
    acheteur = Customer.objects.create(company=societe, name='Mme Martin')
    return BTPProject.objects.create(company=societe, name=nom,
                                     customer=acheteur,
                                     start_date=date(2026, 3, 2))


def _article(societe, nom, **extra):
    from apps.btp.models import Material
    valeurs = dict(
        reference='REF-001', unit='ml', category='Electricite',
        purchase_price=Decimal('12.3400'), sale_price=Decimal('49.9900'),
        vat_rate=Decimal('23.00'), is_active=True)
    valeurs.update(extra)
    return Material.objects.create(company=societe, name=nom, **valeurs)


def _beaucoup_d_articles(societe, nombre):
    from apps.btp.models import Material
    Material.objects.bulk_create([
        Material(company=societe, name=f'Article {i:05d}',
                 reference=f'REF-{i:05d}', unit='u', category='Divers',
                 purchase_price=Decimal('12.3400'),
                 sale_price=Decimal('49.9900'),
                 vat_rate=Decimal('23.00'), is_active=True)
        for i in range(nombre)
    ])


def _options_du_select(html):
    """Les options du `<select>` des articles, et elles seules.

    La page porte d'autres listes (le fournisseur, par exemple). On
    decoupe donc sur l'identifiant du champ plutot que de compter les
    `<option` de toute la page, ce qui melangerait les deux.
    """
    debut = html.index('id="id_material"')
    fin = html.index('</select>', debut)
    return html[debut:fin].count('<option')


# ─── Le poids de la page ─────────────────────────────────────────────────────

def test_la_page_ne_porte_plus_le_catalogue_entier(client, django_user_model):
    societe = _societe('Elec', 'elec-poids')
    _beaucoup_d_articles(societe, 400)
    chantier = _chantier(societe)
    client.force_login(_salarie(django_user_model, societe))

    reponse = client.get(
        reverse('btp:project_supply_create', args=[chantier.pk]))

    assert reponse.status_code == 200
    html = reponse.content.decode()
    # L'entree vide, et rien d'autre : aucun article n'est encore choisi.
    assert _options_du_select(html) == 1, (
        'la page ecrit encore des articles dans le select')


def test_le_poids_de_la_page_ne_depend_plus_du_catalogue(client,
                                                         django_user_model):
    """Le vrai critere : la taille du catalogue ne doit plus se voir.

    On compare des OCTETS et non des millisecondes : une duree varie avec
    la machine, un poids de page non.
    """
    petite = _societe('Petite', 'petite-poids')
    grande = _societe('Grande', 'grande-poids')
    _beaucoup_d_articles(petite, 5)
    _beaucoup_d_articles(grande, 1500)

    poids = {}
    for societe, nom in ((petite, 'petit'), (grande, 'grand')):
        chantier = _chantier(societe)
        client.force_login(_salarie(django_user_model, societe,
                                    nom=f'salarie-{nom}'))
        reponse = client.get(
            reverse('btp:project_supply_create', args=[chantier.pk]))
        assert reponse.status_code == 200
        poids[nom] = len(reponse.content)

    ecart = abs(poids['grand'] - poids['petit'])
    assert ecart < 2048, (
        'la page grossit encore avec le catalogue : '
        f"{poids['petit']} octets pour 5 articles contre {poids['grand']} "
        f'pour 1 500 ({ecart} octets d ecart)')


def test_la_liste_annonce_l_adresse_de_recherche(client, django_user_model):
    """Sans cette adresse, la barre de recherche ne cherche rien.

    Le script s'arrete net si l'attribut manque -- sans erreur visible.
    L'ecran afficherait alors une liste vide en permanence, ce qu'aucun
    test de rendu ne distinguerait d'un catalogue vide.
    """
    societe = _societe('Elec', 'elec-adresse')
    _article(societe, 'Gaine ICTA 20')
    chantier = _chantier(societe)
    client.force_login(_salarie(django_user_model, societe))

    html = client.get(
        reverse('btp:project_supply_create', args=[chantier.pk])
    ).content.decode()

    attendue = reverse('btp:material_search')
    assert f'data-recherche-url="{attendue}"' in html


# ─── La recherche ────────────────────────────────────────────────────────────

def test_la_recherche_rend_les_articles_qui_correspondent(client,
                                                          django_user_model):
    societe = _societe('Elec', 'elec-cherche')
    _article(societe, 'Gaine ICTA 20', reference='GN-020')
    _article(societe, 'Disjoncteur 16A', reference='DJ-016')
    client.force_login(_salarie(django_user_model, societe))

    reponse = client.get(reverse('btp:material_search'), {'q': 'gaine'})

    assert reponse.status_code == 200
    donnees = reponse.json()
    assert donnees['total'] == 1
    assert [a['designation'] for a in donnees['articles']] == ['Gaine ICTA 20']


@pytest.mark.parametrize('terme', ['icta', 'GN-020', 'Electricite', 'Rexel'])
def test_on_cherche_sur_les_quatre_memes_colonnes_qu_avant(
        client, django_user_model, terme):
    """Le filtre d'avant portait sur ces quatre-la, reunies dans la page.

    Les deplacer cote serveur sans en garder une seule serait une
    regression qu'aucun chronometre ne montrerait.
    """
    from apps.purchases.models import Supplier
    societe = _societe('Elec', f'elec-colonnes-{terme}')
    negoce = Supplier.objects.create(company=societe, name='Rexel')
    _article(societe, 'Gaine ICTA 20', reference='GN-020',
             category='Electricite', supplier=negoce)
    client.force_login(_salarie(django_user_model, societe,
                                nom=f'salarie-{terme}'))

    donnees = client.get(reverse('btp:material_search'),
                         {'q': terme}).json()

    assert donnees['total'] == 1, f'« {terme} » ne trouve plus rien'


def test_la_recherche_est_bornee_et_dit_combien_il_en_manque(
        client, django_user_model):
    """Une troncature SILENCIEUSE ferait conclure qu'un article n'existe pas.

    L'ecran a besoin du total VRAI pour pouvoir le dire ; la liste, elle,
    reste courte.
    """
    from apps.btp.views_materials import LIMITE_RECHERCHE
    societe = _societe('Elec', 'elec-borne')
    _beaucoup_d_articles(societe, LIMITE_RECHERCHE + 40)
    client.force_login(_salarie(django_user_model, societe))

    donnees = client.get(reverse('btp:material_search'),
                         {'q': 'Article'}).json()

    assert len(donnees['articles']) == LIMITE_RECHERCHE
    assert donnees['total'] == LIMITE_RECHERCHE + 40
    assert donnees['total'] > len(donnees['articles'])


def test_la_recherche_a_vide_rend_un_debut_de_catalogue(client,
                                                        django_user_model):
    """Sous la limite, la liste s'ouvre complete -- comme avant le correctif.

    C'est ce qui rend le changement invisible pour la plupart des
    catalogues : seuls les gros paient la recherche.
    """
    societe = _societe('Elec', 'elec-vide')
    _beaucoup_d_articles(societe, 6)
    client.force_login(_salarie(django_user_model, societe))

    donnees = client.get(reverse('btp:material_search')).json()

    assert donnees['total'] == 6
    assert len(donnees['articles']) == 6


def test_la_recherche_ignore_les_articles_retires_du_catalogue(
        client, django_user_model):
    societe = _societe('Elec', 'elec-inactif')
    _article(societe, 'Gaine ICTA 20')
    _article(societe, 'Gaine ICTA 25', is_active=False)
    client.force_login(_salarie(django_user_model, societe))

    donnees = client.get(reverse('btp:material_search'), {'q': 'gaine'}).json()

    assert [a['designation'] for a in donnees['articles']] == ['Gaine ICTA 20']


def test_la_recherche_ne_voit_pas_le_catalogue_d_une_autre_societe(
        client, django_user_model):
    nous = _societe('Nous', 'nous-cherche')
    eux = _societe('Eux', 'eux-cherche')
    _article(eux, 'Gaine ICTA 20 du voisin')
    client.force_login(_salarie(django_user_model, nous))

    donnees = client.get(reverse('btp:material_search'), {'q': 'gaine'}).json()

    assert donnees['total'] == 0
    assert donnees['articles'] == []


def test_la_recherche_demande_d_etre_connecte(client):
    reponse = client.get(reverse('btp:material_search'), {'q': 'gaine'})
    assert reponse.status_code == 302
    assert '/login' in reponse['Location'] or 'connexion' in reponse['Location']


# ─── La frontiere : ce qui ne doit pas sortir ────────────────────────────────

def test_le_prix_de_vente_ne_part_ni_dans_le_json_ni_dans_la_page(
        client, django_user_model):
    """Les deux chemins passent par `donnees_de_l_article`. On verifie les deux.

    Le prix de vente et la marge sont des donnees internes : un ecran
    ouvert a tout salarie n'a pas a les porter. Un seul des deux chemins
    qui les laisserait passer suffirait a annuler la regle.
    """
    from apps.btp.models import ProjectSupply
    societe = _societe('Elec', 'elec-marge')
    article = _article(societe, 'Gaine ICTA 20',
                       purchase_price=Decimal('12.3400'),
                       sale_price=Decimal('49.9900'))
    chantier = _chantier(societe)
    client.force_login(_salarie(django_user_model, societe))

    # Chemin 1 : le JSON de la recherche.
    donnees = client.get(reverse('btp:material_search'), {'q': 'gaine'}).json()
    brut = str(donnees)
    assert '12.34' in brut, (
        'garde-fou : si le prix d achat n y est pas non plus, l absence du '
        'prix de vente ne prouve rien')
    assert '49.99' not in brut
    assert 'sale' not in brut and 'marge' not in brut

    # Chemin 2 : l'option rendue pour l'article deja choisi. On passe par
    # un achat EXISTANT, seul cas ou le serveur rend une option : la page
    # de creation ne lit pas « ?material= » (son formulaire est non lie).
    achat = ProjectSupply.objects.create(
        project=chantier, material=article, description='Gaine',
        quantity=Decimal('3'), unit='ml', unit_price=Decimal('12.34'),
        vat_rate=Decimal('23.00'), purchase_date=date(2026, 3, 2))
    html = client.get(
        reverse('btp:project_supply_edit', args=[achat.pk])).content.decode()
    assert '49.99' not in html
    assert 'data-prix="12.3400"' in html, (
        'garde-fou : sans le prix d achat dans l option, le remplissage '
        'automatique ne marche plus et le test ne prouve rien')


# ─── Accepter ce qu'on ne rend pas, sans elargir ce qu'on accepte ────────────

def test_un_article_jamais_rendu_dans_la_page_est_quand_meme_enregistre(
        client, django_user_model):
    """LE POINT CRUCIAL DU CORRECTIF.

    La page n'ecrit plus l'article : c'est la recherche qui l'apporte. Si
    la validation s'etait reduite en meme temps que le rendu, la recherche
    proposerait des articles que l'enregistrement refuserait -- et le
    message d'erreur parlerait d'un « choix invalide » pour un article
    parfaitement valide.

    PIEGE RENCONTRE EN MUTANT CE TEST. Reduire la queryset a
    `articles.filter(pk=choisi.pk)` ne le fait PAS tomber : `choisi` est
    lui-meme retrouve en lisant le POST a travers la queryset entiere, si
    bien que l'article soumis se re-autorise tout seul. Mutation
    equivalente, pas un trou. La reduction qui mord vraiment est celle qui
    IGNORE le POST (`pk=self.instance.material_id`) -- et celle-la, ce
    test la tue.
    """
    from apps.btp.models import ProjectSupply
    societe = _societe('Elec', 'elec-accepte')
    _beaucoup_d_articles(societe, 60)
    article = _article(societe, 'Zzz tout au bout du catalogue',
                       reference='ZZ-999')
    chantier = _chantier(societe)
    client.force_login(_salarie(django_user_model, societe))

    adresse = reverse('btp:project_supply_create', args=[chantier.pk])
    html = client.get(adresse).content.decode()
    assert str(article.pk) not in html.split('</select>')[0], (
        'garde-fou : si la page rendait deja cet article, le test ne '
        'prouverait rien sur ce qu elle accepte sans le rendre')

    reponse = client.post(adresse, {
        'material': article.pk,
        'quantity': '3',
        'purchase_date': '2026-03-02',
    })

    assert reponse.status_code == 302, reponse.context['form'].errors
    achat = ProjectSupply.objects.get(project=chantier)
    assert achat.material_id == article.pk


def test_le_serveur_deduit_toujours_l_article_choisi(client,
                                                     django_user_model):
    """La deduction ne tient pas au JavaScript, et c'est ce qui la sauve.

    Le remplissage dans la page n'est qu'un apercu. C'est `clean()` qui
    recopie la designation, l'unite, le prix d'achat et la TVA -- donc
    l'ecran reste juste meme quand la liste est remplie par la recherche.
    """
    from apps.btp.models import ProjectSupply
    societe = _societe('Elec', 'elec-deduit')
    article = _article(societe, 'Gaine ICTA 20', unit='ml',
                       purchase_price=Decimal('12.3400'),
                       vat_rate=Decimal('23.00'))
    chantier = _chantier(societe)
    client.force_login(_salarie(django_user_model, societe))

    reponse = client.post(
        reverse('btp:project_supply_create', args=[chantier.pk]),
        {'material': article.pk, 'quantity': '3',
         'purchase_date': '2026-03-02'})

    assert reponse.status_code == 302, reponse.context['form'].errors
    achat = ProjectSupply.objects.get(project=chantier)
    assert achat.description == 'Gaine ICTA 20'
    assert achat.unit == 'ml'
    assert achat.unit_price == Decimal('12.3400')
    assert achat.vat_rate == Decimal('23.00')


def test_l_article_d_une_autre_societe_reste_refuse(client,
                                                    django_user_model):
    """Borner le rendu ne devait pas relacher la validation.

    C'est le risque exact de ce correctif : si on avait borne la queryset
    au lieu des options, on aurait pu etre tente de la relacher pour
    accepter ce que la recherche renvoie.
    """
    from apps.btp.models import ProjectSupply
    nous = _societe('Nous', 'nous-refus')
    eux = _societe('Eux', 'eux-refus')
    article = _article(eux, 'Gaine du voisin')
    chantier = _chantier(nous)
    client.force_login(_salarie(django_user_model, nous))

    reponse = client.post(
        reverse('btp:project_supply_create', args=[chantier.pk]),
        {'material': article.pk, 'quantity': '3',
         'purchase_date': '2026-03-02'})

    assert reponse.status_code == 200
    assert 'material' in reponse.context['form'].errors
    assert not ProjectSupply.objects.filter(project=chantier).exists()


# ─── Ne pas perdre un choix deja fait ────────────────────────────────────────

def test_rouvrir_un_achat_reaffiche_son_article(client, django_user_model):
    """Sans cela, enregistrer a nouveau detacherait l'article EN SILENCE.

    Le champ est facultatif : un `material` absent du POST ne provoque
    aucune erreur. Il met simplement l'achat a nu.
    """
    from apps.btp.models import ProjectSupply
    societe = _societe('Elec', 'elec-rouvre')
    _beaucoup_d_articles(societe, 60)
    article = _article(societe, 'Zzz tout au bout', reference='ZZ-999')
    chantier = _chantier(societe)
    achat = ProjectSupply.objects.create(
        project=chantier, material=article, description='Gaine',
        quantity=Decimal('3'), unit='ml', unit_price=Decimal('12.34'),
        vat_rate=Decimal('23.00'), purchase_date=date(2026, 3, 2))
    client.force_login(_salarie(django_user_model, societe))

    html = client.get(
        reverse('btp:project_supply_edit', args=[achat.pk])).content.decode()

    debut = html.index('id="id_material"')
    select = html[debut:html.index('</select>', debut)]
    assert f'value="{article.pk}"' in select
    assert 'selected' in select


def test_un_post_refuse_garde_l_article_choisi(client, django_user_model):
    """Corriger une quantite ne doit pas obliger a rechoisir l'article."""
    societe = _societe('Elec', 'elec-refuse')
    _beaucoup_d_articles(societe, 60)
    article = _article(societe, 'Zzz tout au bout', reference='ZZ-999')
    chantier = _chantier(societe)
    client.force_login(_salarie(django_user_model, societe))

    reponse = client.post(
        reverse('btp:project_supply_create', args=[chantier.pk]),
        {'material': article.pk, 'quantity': '',
         'purchase_date': '2026-03-02'})

    assert reponse.status_code == 200
    html = reponse.content.decode()
    debut = html.index('id="id_material"')
    select = html[debut:html.index('</select>', debut)]
    assert f'value="{article.pk}"' in select
    assert 'selected' in select


def test_la_tva_vient_de_l_article_et_non_des_20_pour_cent_du_modele(
        client, django_user_model):
    """DEFAUT TROUVE EN ECRIVANT CE FICHIER, ET IL PRECEDE LE CORRECTIF.

    `_recopier_depuis_article` recopiait la designation, la reference et
    l'unite -- jamais la TVA. `_completer_les_defauts` tamponnait alors
    20 % sur un article a 23, sans rien dire. Le remplissage dans la page
    le masquait tant qu'on passait par la liste ; un achat saisi sans
    JavaScript, ou dont on vide la case TVA, partait faux.

    Au Portugal, ou le taux normal EST 23 %, cela touchait chaque
    fourniture du catalogue -- et le cout d'un chantier avec.
    """
    from apps.btp.models import ProjectSupply
    societe = _societe('Elec', 'elec-tva')
    article = _article(societe, 'Gaine ICTA 20', vat_rate=Decimal('23.00'))
    chantier = _chantier(societe)
    client.force_login(_salarie(django_user_model, societe))

    reponse = client.post(
        reverse('btp:project_supply_create', args=[chantier.pk]),
        {'material': article.pk, 'quantity': '3',
         'purchase_date': '2026-03-02'})

    assert reponse.status_code == 302, reponse.context['form'].errors
    assert ProjectSupply.objects.get(project=chantier).vat_rate == Decimal(
        '23.00')


def test_un_taux_de_tva_a_zero_saisi_expres_est_conserve(client,
                                                         django_user_model):
    """0 % est un taux, pas une absence.

    La correction ci-dessus devait tester `is None` et non la faussete :
    une exoneration saisie a la main ne doit pas etre remplacee par les
    23 % du catalogue. Le meme defaut, en sens inverse.
    """
    from apps.btp.models import ProjectSupply
    societe = _societe('Elec', 'elec-tva-zero')
    article = _article(societe, 'Gaine ICTA 20', vat_rate=Decimal('23.00'))
    chantier = _chantier(societe)
    client.force_login(_salarie(django_user_model, societe))

    reponse = client.post(
        reverse('btp:project_supply_create', args=[chantier.pk]),
        {'material': article.pk, 'quantity': '3', 'vat_rate': '0',
         'purchase_date': '2026-03-02'})

    assert reponse.status_code == 302, reponse.context['form'].errors
    assert ProjectSupply.objects.get(project=chantier).vat_rate == Decimal('0')
