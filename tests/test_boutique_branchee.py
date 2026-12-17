# -*- coding: utf-8 -*-
"""tests/test_boutique_branchee.py — La boutique du site branchee sur l'ERP.

CE QUI EST MESURE ICI

Quatre morceaux, et les quatre defauts qu'ils reparent :

  1. `apps/ecommerce/reglages_boutique.py` -- les cles Stripe viennent de
     l'ecran de reglages, et non plus du fichier du serveur.
  2. `apps/websites/import_catalogue.py` -- le catalogue ecrit dans le
     dossier livre du site devient celui de l'ERP.
  3. `apps/websites/catalogue_servi.py` -- l'ERP rend ce catalogue au
     site, dans la forme exacte que son JavaScript attend.
  4. `apps/ecommerce/api/siecle_api.py` -- un paiement ne peut plus etre
     encaisse sans commande, ni porter sur l'article d'une autre boutique,
     ni decrementer le stock deux fois.

CHAQUE TEST MESURE UNE PRESENCE, PAS UNE ABSENCE

Verifier qu'une page « ne contient pas » la mauvaise valeur passe aussi
quand la page est une erreur 404, qui ne contient rien du tout. Les
assertions portent donc sur ce qui DOIT etre la.
"""
import io
import json
import os
from decimal import Decimal
from unittest.mock import patch, MagicMock

import pytest
from cryptography.fernet import Fernet
from django.test import Client, TestCase, override_settings

from apps.core.models import Company
from apps.websites.models import (
    Website, StoreCategory, StoreProduct, StoreProductImage,
    StoreOrder, StoreOrderItem,
)
from apps.website_shop_settings.models import (
    WebsiteShopSettings, PaymentSettings, ShippingSettings, TaxSettings,
)
from apps.website_shop_settings.crypto import encrypt_secret

from apps.ecommerce import reglages_boutique as reglages
from apps.websites import catalogue_servi, import_catalogue

STATICFILES_STORAGE = 'django.contrib.staticfiles.storage.StaticFilesStorage'

#: Une vraie cle Fernet, generee une fois pour toute la campagne.
#: Une cle inventee ferait echouer `encrypt_secret` avant meme le test, et
#: la cle du projet est vide par defaut -- ce qui fait silencieusement
#: rendre une chaine vide a `decrypt_secret`.
CLE_DE_TEST = Fernet.generate_key().decode()


def _decor(slug='boutique-test', dossier=''):
    """Une entreprise, un site, une categorie et deux articles publies."""
    entreprise = Company.objects.create(name=f'Maison {slug}', slug=f'c-{slug}')
    site = Website.objects.create(
        company=entreprise, name=f'Site {slug}', slug=slug,
        site_type='ecommerce', is_active=True, dossier_statique=dossier,
    )
    categorie = StoreCategory.objects.create(
        website=site, name='Streetwear', slug='streetwear')
    hoodie = StoreProduct.objects.create(
        website=site, category=categorie, name='Hoodie Sun Fade',
        slug='hoodie-sun-fade', sku='1540445529941696512',
        price=Decimal('89.90'), stock_quantity=10, status='published',
        available_sizes=['S', 'M', 'L'], badge='Disponible',
        image_livree='assets/products/hoodie-sun-fade-face.webp',
    )
    ensemble = StoreProduct.objects.create(
        website=site, category=categorie, name='Ensemble Azur',
        slug='ensemble-azur', sku='ensemble-azur-001',
        price=Decimal('140.00'), stock_quantity=3, status='published',
        available_sizes=['M'], badge='Set signature',
    )
    return entreprise, site, categorie, hoodie, ensemble


def _reglages(site, **blocs):
    """Les reglages de boutique du site, avec les blocs demandes."""
    fiche = WebsiteShopSettings.objects.create(
        company=site.company, website=site, brand_key='siecle',
        site_name=site.name)
    if 'paiement' in blocs:
        PaymentSettings.objects.create(shop_settings=fiche, **blocs['paiement'])
    if 'livraison' in blocs:
        ShippingSettings.objects.create(shop_settings=fiche, **blocs['livraison'])
    if 'taxes' in blocs:
        TaxSettings.objects.create(shop_settings=fiche, **blocs['taxes'])
    return fiche


# ═══════════════════════════════════════════════════════════════════════════
# 1. D'OU VIENNENT LES CLES
# ═══════════════════════════════════════════════════════════════════════════

@override_settings(STATICFILES_STORAGE=STATICFILES_STORAGE,
                   ORION_SECRET_ENCRYPTION_KEY=CLE_DE_TEST)
class OuSontLesCles(TestCase):

    def test_les_cles_de_l_ecran_l_emportent_sur_le_fichier_du_serveur(self):
        """C'est le defaut reparé : l'ecran existait et ne commandait rien."""
        _, site, *_ = _decor()
        _reglages(site, paiement={
            'payments_enabled': True, 'stripe_enabled': True,
            'stripe_mode': 'live',
            'stripe_secret_key_encrypted': encrypt_secret('sk_live_de_l_ecran'),
        })
        with override_settings(STRIPE_SECRET_KEY='sk_test_du_fichier'):
            cles = reglages.cles_stripe(site)
        assert cles['secret'] == 'sk_live_de_l_ecran'
        assert cles['source'] == reglages.SOURCE_BOUTIQUE
        assert cles['mode'] == 'live'

    def test_sans_reglages_on_retombe_sur_le_fichier_du_serveur(self):
        _, site, *_ = _decor()
        with override_settings(STRIPE_SECRET_KEY='sk_test_du_fichier'):
            cles = reglages.cles_stripe(site)
        assert cles['secret'] == 'sk_test_du_fichier'
        assert cles['source'] == reglages.SOURCE_ENV

    def test_le_mode_est_lu_dans_la_cle_du_fichier(self):
        """« sk_test_ » dit le mode : le demander deux fois inviterait a mentir."""
        _, site, *_ = _decor()
        with override_settings(STRIPE_SECRET_KEY='sk_test_abc'):
            assert reglages.cles_stripe(site)['mode'] == 'test'
        with override_settings(STRIPE_SECRET_KEY='sk_live_abc'):
            assert reglages.cles_stripe(site)['mode'] == 'live'

    def test_stripe_desactive_dans_l_ecran_fait_retomber_sur_le_fichier(self):
        _, site, *_ = _decor()
        _reglages(site, paiement={
            'payments_enabled': True, 'stripe_enabled': False,
            'stripe_secret_key_encrypted': encrypt_secret('sk_live_ignoree'),
        })
        with override_settings(STRIPE_SECRET_KEY='sk_test_du_fichier'):
            cles = reglages.cles_stripe(site)
        assert cles['secret'] == 'sk_test_du_fichier'

    def test_la_caisse_se_ferme_sans_effacer_les_cles(self):
        """`payments_enabled` est le seul interrupteur pilotable depuis l'ecran."""
        _, site, *_ = _decor()
        _reglages(site, paiement={
            'payments_enabled': False, 'stripe_enabled': True,
            'stripe_secret_key_encrypted': encrypt_secret('sk_live_presente'),
        })
        cles = reglages.cles_stripe(site)
        assert cles['secret'] == 'sk_live_presente'
        assert cles['actif'] is False

    def test_une_cle_saisie_mais_illisible_n_encaisse_sur_personne(self):
        """`decrypt_secret` rend une chaine vide pour TOUT echec, et sur ce
        projet `ORION_SECRET_ENCRYPTION_KEY` vaut '' par defaut : sur une
        installation qui ne l'a pas posee, toute saisie est illisible.

        Retomber alors sur la cle du fichier du serveur encaisserait
        possiblement sur un AUTRE compte Stripe que celui saisi. Encaisser
        chez quelqu'un d'autre est pire que ne pas encaisser."""
        _, site, *_ = _decor()
        with override_settings(ORION_SECRET_ENCRYPTION_KEY=CLE_DE_TEST):
            _reglages(site, paiement={
                'payments_enabled': True, 'stripe_enabled': True,
                'stripe_secret_key_encrypted': encrypt_secret('sk_live_du_client'),
            })
        # La cle de chiffrement a change : le jeton devient indechiffrable.
        site = Website.objects.get(pk=site.pk)
        with override_settings(ORION_SECRET_ENCRYPTION_KEY=Fernet.generate_key().decode(),
                               STRIPE_SECRET_KEY='sk_live_d_un_autre_compte'):
            cles = reglages.cles_stripe(site)
        assert cles['source'] == reglages.SOURCE_ILLISIBLE
        assert cles['secret'] == ''
        assert cles['actif'] is False

    def test_un_champ_de_cle_vide_laisse_bien_le_repli_agir(self):
        """La distinction porte sur « rempli mais illisible », et non sur
        « vide » : une boutique qui n'a jamais saisi de cle doit continuer
        de fonctionner avec celle du serveur."""
        _, site, *_ = _decor()
        _reglages(site, paiement={
            'payments_enabled': True, 'stripe_enabled': True,
            'stripe_secret_key_encrypted': '',
        })
        with override_settings(STRIPE_SECRET_KEY='sk_test_du_fichier'):
            cles = reglages.cles_stripe(site)
        assert cles['source'] == reglages.SOURCE_ENV
        assert cles['secret'] == 'sk_test_du_fichier'

    def test_sans_cle_nulle_part_la_source_est_nommee_absente(self):
        _, site, *_ = _decor()
        with override_settings(STRIPE_SECRET_KEY=''):
            cles = reglages.cles_stripe(site)
        assert cles['source'] == reglages.SOURCE_ABSENTE
        assert cles['actif'] is False

    def test_les_trois_branches_rendent_la_meme_forme(self):
        """Un dictionnaire dont les clefs changent selon la branche est un piege."""
        _, site_sans, *_ = _decor('sans-reglages')
        _, site_avec, *_ = _decor('avec-reglages')
        _reglages(site_avec, paiement={
            'payments_enabled': True, 'stripe_enabled': True,
            'stripe_secret_key_encrypted': encrypt_secret('sk_test_x'),
        })
        with override_settings(STRIPE_SECRET_KEY='sk_test_env'):
            formes = [set(reglages.cles_stripe(site_avec)),
                      set(reglages.cles_stripe(site_sans))]
        with override_settings(STRIPE_SECRET_KEY=''):
            formes.append(set(reglages.cles_stripe(site_sans)))
        assert formes[0] == formes[1] == formes[2]

    def test_les_reglages_ne_sont_lus_qu_une_fois_par_site(self):
        _, site, *_ = _decor()
        _reglages(site, paiement={'payments_enabled': True},
                  livraison={'shipping_enabled': True},
                  taxes={'taxes_enabled': True})
        site = Website.objects.get(pk=site.pk)
        with self.assertNumQueries(1):
            reglages.cles_stripe(site)
            reglages.frais_de_port(site, Decimal('10'))
            reglages.tva_incluse(site, Decimal('10'))
            reglages.montant_refuse(site, Decimal('10'))

    def test_un_bloc_absent_ne_fait_pas_tomber_la_caisse(self):
        """Une fiche sans bloc de paiement est le cas de toute boutique qui
        vient d'etre creee. La relation « un a un » inverse leve quand elle
        est vide ; c'est `getattr(..., None)` qui l'absorbe, et rien ne
        garantissait que ce soit vrai -- Django fait heriter cette
        exception d'`AttributeError` precisement pour cela, mais c'est une
        propriete du framework, pas de notre code."""
        _, site, *_ = _decor()
        _reglages(site)  # la fiche, et aucun bloc
        site = Website.objects.get(pk=site.pk)
        assert reglages.frais_de_port(site, Decimal('50')) == Decimal('0.00')
        assert reglages.tva_incluse(site, Decimal('50')) == Decimal('0.00')
        assert reglages.montant_refuse(site, Decimal('50')) == ''
        with override_settings(STRIPE_SECRET_KEY=''):
            assert reglages.cles_stripe(site)['source'] == reglages.SOURCE_ABSENTE

    def test_l_absence_de_reglages_est_retenue_elle_aussi(self):
        """Avec `None` pour temoin, le site sans reglages relirait a chaque appel."""
        _, site, *_ = _decor()
        site = Website.objects.get(pk=site.pk)
        with self.assertNumQueries(1):
            reglages.reglages_du_site(site)
            reglages.reglages_du_site(site)
            reglages.reglages_du_site(site)


# ═══════════════════════════════════════════════════════════════════════════
# 2. LES FRAIS DE PORT, LA TVA ET LES BORNES
# ═══════════════════════════════════════════════════════════════════════════

@override_settings(STATICFILES_STORAGE=STATICFILES_STORAGE)
class CeQueCouteLaCommande(TestCase):

    def test_sans_reglages_aucun_port_n_est_facture(self):
        """Facturer un port que personne n'a saisi serait pris sur le client."""
        _, site, *_ = _decor()
        assert reglages.frais_de_port(site, Decimal('50')) == Decimal('0.00')

    def test_le_tarif_par_defaut_s_applique_sous_le_seuil(self):
        _, site, *_ = _decor()
        _reglages(site, livraison={
            'shipping_enabled': True, 'free_shipping_enabled': True,
            'free_shipping_threshold': Decimal('180'),
            'default_shipping_price': Decimal('6.90'),
        })
        assert reglages.frais_de_port(site, Decimal('179.99')) == Decimal('6.90')

    def test_le_franco_de_port_annule_les_frais(self):
        _, site, *_ = _decor()
        _reglages(site, livraison={
            'shipping_enabled': True, 'free_shipping_enabled': True,
            'free_shipping_threshold': Decimal('180'),
            'default_shipping_price': Decimal('6.90'),
        })
        assert reglages.frais_de_port(site, Decimal('180')) == Decimal('0.00')

    def test_un_seuil_a_zero_n_offre_pas_la_livraison(self):
        """Zero y veut dire « pas de seuil saisi », pas « offert des le premier euro »."""
        _, site, *_ = _decor()
        _reglages(site, livraison={
            'shipping_enabled': True, 'free_shipping_enabled': True,
            'free_shipping_threshold': Decimal('0'),
            'default_shipping_price': Decimal('6.90'),
        })
        assert reglages.frais_de_port(site, Decimal('5')) == Decimal('6.90')

    def test_la_livraison_desactivee_n_en_facture_aucune(self):
        _, site, *_ = _decor()
        _reglages(site, livraison={
            'shipping_enabled': False, 'default_shipping_price': Decimal('6.90'),
        })
        assert reglages.frais_de_port(site, Decimal('10')) == Decimal('0.00')

    def test_la_tva_se_deduit_du_ttc_et_ne_s_y_ajoute_pas(self):
        """« TTC x 20 % » surestime la taxe d'un sixieme -- l'erreur courante."""
        _, site, *_ = _decor()
        _reglages(site, taxes={
            'taxes_enabled': True, 'prices_include_tax': True,
            'default_tax_rate': Decimal('20'),
        })
        # 120 TTC a 20 % contient 20 de TVA, et non 24.
        assert reglages.tva_incluse(site, Decimal('120.00')) == Decimal('20.00')

    def test_les_taxes_desactivees_ne_rendent_aucune_tva(self):
        _, site, *_ = _decor()
        _reglages(site, taxes={'taxes_enabled': False,
                               'default_tax_rate': Decimal('20')})
        assert reglages.tva_incluse(site, Decimal('120')) == Decimal('0.00')

    def test_des_prix_hors_taxe_ne_contiennent_pas_de_tva_a_deduire(self):
        _, site, *_ = _decor()
        _reglages(site, taxes={
            'taxes_enabled': True, 'prices_include_tax': False,
            'default_tax_rate': Decimal('20'),
        })
        assert reglages.tva_incluse(site, Decimal('120')) == Decimal('0.00')

    def test_le_minimum_de_commande_refuse_un_total_trop_faible(self):
        _, site, *_ = _decor()
        _reglages(site, paiement={'minimum_order_amount': Decimal('15')})
        assert 'minimum' in reglages.montant_refuse(site, Decimal('14.99')).lower()
        assert reglages.montant_refuse(site, Decimal('15')) == ''

    def test_un_maximum_a_zero_ne_borne_rien(self):
        """Zero est la valeur par defaut du champ : la lire comme un plafond
        refuserait toute commande de toute installation qui n'y a pas touche."""
        _, site, *_ = _decor()
        _reglages(site, paiement={'maximum_order_amount': None})
        assert reglages.montant_refuse(site, Decimal('99999')) == ''

    def test_un_maximum_saisi_a_zero_ne_borne_rien_non_plus(self):
        """Zero est aussi ce qu'on saisit quand on veut dire « pas de
        plafond ». Le lire comme un plafond refuserait TOUTE commande, et le
        message parlerait d'un maximum de 0,00 EUR."""
        _, site, *_ = _decor()
        _reglages(site, paiement={'maximum_order_amount': Decimal('0')})
        assert reglages.montant_refuse(site, Decimal('1')) == ''
        assert reglages.montant_refuse(site, Decimal('99999')) == ''

    def test_le_maximum_de_commande_refuse_un_total_trop_eleve(self):
        _, site, *_ = _decor()
        _reglages(site, paiement={'maximum_order_amount': Decimal('500')})
        assert 'maximum' in reglages.montant_refuse(site, Decimal('500.01')).lower()

    def test_l_arrondi_suit_la_caisse_et_non_le_banquier(self):
        """`Decimal` arrondit par defaut au pair le plus proche : 0,125 -> 0,12."""
        assert reglages.arrondi(Decimal('0.125')) == Decimal('0.13')
        assert reglages.arrondi(Decimal('0.135')) == Decimal('0.14')


# ═══════════════════════════════════════════════════════════════════════════
# 3. REPRENDRE LE CATALOGUE ECRIT DANS LE SITE
# ═══════════════════════════════════════════════════════════════════════════

def _poser_un_site_de_fichiers(racine, nom, contenu):
    """Ecrit un faux dossier de site livre, et rend la racine a declarer.

    `BASE_DIR` est redirige plutot que d'ecrire dans « sites_statiques/ » du
    depot : un test qui depose des fichiers dans l'arbre versionne les y
    laisse quand il echoue, et le suivant lit alors les restes du precedent.
    """
    dossier = os.path.join(str(racine), 'sites_statiques', nom, 'scripts', 'data')
    os.makedirs(dossier, exist_ok=True)
    chemin = os.path.join(dossier, 'products.js')
    with open(chemin, 'w', encoding='utf-8') as sortie:
        sortie.write(contenu)
    return chemin


CATALOGUE_MINIMAL = """window.SIEcleData = window.SIEcleData || {};
window.SIEcleData.products =
[
  {
    "name": "Hoodie Sun Fade",
    "sizes": ["S", "M", "L"],
    "category": "Streetwear",
    "group": "Streetwear",
    "price": 89.9,
    "priceLabel": "89,90 \\u20ac",
    "technique": "DTG",
    "colorCount": 2,
    "suspended": false,
    "id": "1540445529941696512",
    "image": "assets/products/hoodie-sun-fade-face.webp",
    "badge": "Disponible",
    "stock": 100,
    "gallery": ["assets/products/hoodie-sun-fade-face.webp",
                "assets/products/hoodie-sun-fade-dos.webp"]
  },
  {
    "name": "Ensemble Azur",
    "sizes": ["M"],
    "category": "Ensembles",
    "price": 140.0,
    "suspended": true,
    "id": "ensemble-azur-001",
    "image": "assets/azur-shirt.svg",
    "badge": "Set signature",
    "stock": 5,
    "gallery": []
  }
];
"""


@pytest.mark.django_db
class TestReprendreLeCatalogue:

    def _site_avec_catalogue(self, tmp_path, contenu=CATALOGUE_MINIMAL, nom='boutique-livree'):
        entreprise = Company.objects.create(name='Maison livree', slug='maison-livree')
        site = Website.objects.create(
            company=entreprise, name='Site livre', slug='site-livre',
            site_type='ecommerce', is_active=True, dossier_statique=nom)
        _poser_un_site_de_fichiers(tmp_path, nom, contenu)
        return site

    def test_le_vrai_catalogue_du_depot_est_lisible(self):
        """La preuve materielle : le fichier reellement livre, pas un decor.

        41 articles mesures le 17/12/2026. Le nombre n'est pas fige dans
        l'assertion -- il changera -- mais sa presence l'est : zero article
        voudrait dire que le decoupage ne trouve plus le tableau.
        """
        entreprise = Company.objects.create(name='SIECLE', slug='siecle-reel')
        site = Website.objects.create(
            company=entreprise, name='SIECLE', slug='siecle-shop',
            site_type='ecommerce', is_active=True, dossier_statique='siecle-shop')
        articles = import_catalogue.lire_le_catalogue(site)
        assert len(articles) > 30
        assert all(str(a.get('id') or '').strip() for a in articles)

    def test_un_site_sans_dossier_nomme_ce_qui_manque(self, tmp_path):
        entreprise = Company.objects.create(name='Sans dossier', slug='sans-dossier')
        site = Website.objects.create(
            company=entreprise, name='Sans dossier', slug='sans-dossier',
            site_type='ecommerce', is_active=True, dossier_statique='')
        with pytest.raises(import_catalogue.CatalogueIllisible) as refus:
            import_catalogue.lire_le_catalogue(site)
        assert 'products.js' in str(refus.value)

    def test_un_catalogue_mal_forme_nomme_la_ligne_fautive(self, tmp_path, settings):
        settings.BASE_DIR = str(tmp_path)
        site = self._site_avec_catalogue(
            tmp_path, 'window.SIEcleData.products =\n[ { "name": "casse", } ];\n')
        with pytest.raises(import_catalogue.CatalogueIllisible) as refus:
            import_catalogue.lire_le_catalogue(site)
        assert 'ligne' in str(refus.value)

    def test_un_fichier_sans_crochets_est_refuse(self, tmp_path, settings):
        settings.BASE_DIR = str(tmp_path)
        site = self._site_avec_catalogue(tmp_path, 'window.SIEcleData = {};\n')
        with pytest.raises(import_catalogue.CatalogueIllisible):
            import_catalogue.lire_le_catalogue(site)

    def test_le_decoupage_prend_le_dernier_crochet_fermant(self, tmp_path, settings):
        """S'arreter au premier « ] » couperait au premier article illustre."""
        settings.BASE_DIR = str(tmp_path)
        site = self._site_avec_catalogue(tmp_path)
        articles = import_catalogue.lire_le_catalogue(site)
        assert len(articles) == 2

    def test_l_import_cree_les_articles_et_les_categories(self, tmp_path, settings):
        settings.BASE_DIR = str(tmp_path)
        site = self._site_avec_catalogue(tmp_path)
        compte = import_catalogue.importer_le_catalogue(site)
        assert compte['crees'] == 2
        assert compte['categories_creees'] == 2
        hoodie = StoreProduct.objects.get(website=site, sku='1540445529941696512')
        assert hoodie.name == 'Hoodie Sun Fade'
        assert hoodie.price == Decimal('89.90')
        assert hoodie.available_sizes == ['S', 'M', 'L']
        assert hoodie.badge == 'Disponible'
        assert hoodie.image_livree == 'assets/products/hoodie-sun-fade-face.webp'
        assert len(hoodie.galerie_livree) == 2
        assert hoodie.category.name == 'Streetwear'
        assert hoodie.status == 'published'

    def test_un_article_suspendu_devient_archive(self, tmp_path, settings):
        settings.BASE_DIR = str(tmp_path)
        site = self._site_avec_catalogue(tmp_path)
        import_catalogue.importer_le_catalogue(site)
        azur = StoreProduct.objects.get(website=site, sku='ensemble-azur-001')
        assert azur.status == 'archived'

    def test_un_article_remis_en_vente_redevient_publie(self, tmp_path, settings):
        """Ne traiter qu'un sens laisserait hors ligne, pour toujours, un
        article que la source a remis en vente."""
        settings.BASE_DIR = str(tmp_path)
        site = self._site_avec_catalogue(tmp_path)
        import_catalogue.importer_le_catalogue(site)
        assert StoreProduct.objects.get(website=site, sku='ensemble-azur-001').status == 'archived'

        _poser_un_site_de_fichiers(
            tmp_path, 'boutique-livree',
            CATALOGUE_MINIMAL.replace('"suspended": true', '"suspended": false'))
        import_catalogue.importer_le_catalogue(site)
        assert StoreProduct.objects.get(website=site, sku='ensemble-azur-001').status == 'published'

    def test_un_second_import_met_a_jour_sans_dupliquer(self, tmp_path, settings):
        settings.BASE_DIR = str(tmp_path)
        site = self._site_avec_catalogue(tmp_path)
        import_catalogue.importer_le_catalogue(site)
        compte = import_catalogue.importer_le_catalogue(site)
        assert compte['crees'] == 0
        assert compte['mis_a_jour'] == 2
        assert StoreProduct.objects.filter(website=site).count() == 2

    def test_le_stock_vendu_n_est_pas_ecrase_par_un_import(self, tmp_path, settings):
        """Le fichier porte « 100 » pour tout le monde : une valeur de
        depart, pas un inventaire. L'ecraser annulerait les ventes."""
        settings.BASE_DIR = str(tmp_path)
        site = self._site_avec_catalogue(tmp_path)
        import_catalogue.importer_le_catalogue(site)
        hoodie = StoreProduct.objects.get(website=site, sku='1540445529941696512')
        hoodie.stock_quantity = 7
        hoodie.save(update_fields=['stock_quantity'])

        import_catalogue.importer_le_catalogue(site)
        hoodie.refresh_from_db()
        assert hoodie.stock_quantity == 7

    def test_un_article_sans_identifiant_est_laisse_de_cote(self, tmp_path, settings):
        settings.BASE_DIR = str(tmp_path)
        site = self._site_avec_catalogue(
            tmp_path,
            'window.SIEcleData.products =\n'
            '[{"name": "Sans id", "price": 10}, '
            ' {"name": "Avec id", "price": 10, "id": "abc"}];\n')
        compte = import_catalogue.importer_le_catalogue(site)
        assert compte['crees'] == 1
        assert compte['ignores'] == 1
        assert 'Sans id' in compte['sans_identifiant']

    def test_un_article_sans_prix_arrive_en_brouillon(self, tmp_path, settings):
        """Zero ferait un article vendable a zero euro."""
        settings.BASE_DIR = str(tmp_path)
        site = self._site_avec_catalogue(
            tmp_path,
            'window.SIEcleData.products =\n'
            '[{"name": "Sans prix", "id": "x1", "category": "Streetwear"}];\n')
        compte = import_catalogue.importer_le_catalogue(site)
        assert compte['sans_prix'] == ['Sans prix']
        assert StoreProduct.objects.get(website=site, sku='x1').status == 'draft'

    def test_deux_noms_qui_donnent_le_meme_slug_ne_se_heurtent_pas(self, tmp_path, settings):
        """Les noms du fichier sont tronques : les collisions sont frequentes,
        et `StoreProduct` impose l'unicite de (site, slug)."""
        settings.BASE_DIR = str(tmp_path)
        site = self._site_avec_catalogue(
            tmp_path,
            'window.SIEcleData.products =\n'
            '[{"name": "T-shirt ample", "id": "a1", "price": 10},'
            ' {"name": "T-shirt ample", "id": "a2", "price": 12}];\n')
        compte = import_catalogue.importer_le_catalogue(site)
        assert compte['crees'] == 2
        slugs = set(StoreProduct.objects.filter(website=site).values_list('slug', flat=True))
        assert len(slugs) == 2

    def test_la_technique_d_impression_est_rangee_dans_les_details(self, tmp_path, settings):
        settings.BASE_DIR = str(tmp_path)
        site = self._site_avec_catalogue(tmp_path)
        import_catalogue.importer_le_catalogue(site)
        hoodie = StoreProduct.objects.get(website=site, sku='1540445529941696512')
        details = dict(hoodie.technical_details)
        assert details["Technique d'impression"] == 'DTG'
        assert details['Nombre de couleurs'] == '2'

    def test_un_fichier_trop_gros_est_refuse_avant_d_etre_charge(self, tmp_path, settings):
        settings.BASE_DIR = str(tmp_path)
        site = self._site_avec_catalogue(
            tmp_path,
            'window.SIEcleData.products =\n[' + '0,' * 600000 + '0];\n')
        with pytest.raises(import_catalogue.CatalogueIllisible) as refus:
            import_catalogue.lire_le_catalogue(site)
        assert 'octets' in str(refus.value)

    def test_un_import_qui_echoue_n_ecrit_rien(self, tmp_path, settings):
        """La transaction : une boutique a moitie importee serait pire qu'aucune."""
        settings.BASE_DIR = str(tmp_path)
        site = self._site_avec_catalogue(tmp_path)
        avant = StoreProduct.objects.filter(website=site).count()

        # LA PANNE DOIT SURVENIR APRES LA PREMIERE ECRITURE, sinon le test
        # passe avec ou sans transaction -- il n'y aurait rien a annuler.
        # Mesure : la campagne de mutation a vu survivre le retrait de
        # `@transaction.atomic` tant que l'exception tombait au premier
        # article.
        appels = {'n': 0}

        def panne_au_second(article):
            appels['n'] += 1
            if appels['n'] >= 2:
                raise RuntimeError('panne au milieu')
            return []

        with patch('apps.websites.import_catalogue._description_technique',
                   side_effect=panne_au_second):
            with pytest.raises(RuntimeError):
                import_catalogue.importer_le_catalogue(site)
        assert appels['n'] >= 2, "la panne n'est pas tombee apres une ecriture"
        assert StoreProduct.objects.filter(website=site).count() == avant


# ═══════════════════════════════════════════════════════════════════════════
# 4. L'ERP REND LE CATALOGUE AU SITE
# ═══════════════════════════════════════════════════════════════════════════

@override_settings(STATICFILES_STORAGE=STATICFILES_STORAGE)
class LeCatalogueRenduAuSite(TestCase):

    def test_un_erp_sans_article_ne_rend_rien(self):
        """LA GARDE PRINCIPALE. Rendre un tableau vide afficherait une
        boutique intacte et sans un seul article, sans rien dire."""
        entreprise = Company.objects.create(name='Vide', slug='vide')
        site = Website.objects.create(
            company=entreprise, name='Vide', slug='vide',
            site_type='ecommerce', is_active=True)
        assert catalogue_servi.catalogue_en_javascript(site) is None

    def test_les_articles_en_brouillon_ne_sortent_pas(self):
        _, site, categorie, *_ = _decor()
        StoreProduct.objects.create(
            website=site, category=categorie, name='Brouillon',
            slug='brouillon', sku='br-1', price=Decimal('10'),
            status='draft')
        noms = [a['name'] for a in catalogue_servi.articles_du_site(site)]
        assert 'Brouillon' not in noms
        assert 'Hoodie Sun Fade' in noms

    def test_les_quatorze_clefs_attendues_sont_toutes_la(self):
        """Une clef manquante ne leve rien en JavaScript : elle vaut
        `undefined`, et l'article s'affiche avec un trou a la place du prix."""
        _, site, *_ = _decor()
        article = catalogue_servi.articles_du_site(site)[0]
        for clef in ('name', 'sizes', 'category', 'group', 'price',
                     'priceLabel', 'technique', 'colorCount', 'suspended',
                     'id', 'image', 'badge', 'stock', 'gallery', 'slug'):
            assert clef in article, clef

    def test_l_etiquette_de_prix_garde_les_deux_formes_du_site(self):
        """Afficher « 140,00 € » la ou le site ecrivait « 140 € » serait un
        changement visible, et il n'a pas ete demande."""
        _, site, _, hoodie, ensemble = _decor()
        par_nom = {a['name']: a for a in catalogue_servi.articles_du_site(site)}
        assert par_nom['Hoodie Sun Fade']['priceLabel'] == '89,90 €'
        assert par_nom['Ensemble Azur']['priceLabel'] == '140 €'

    def test_un_article_archive_reste_visible_mais_ne_s_achete_plus(self):
        """« suspended » est ce qui empeche l'ajout au panier cote site."""
        _, site, _, hoodie, _ = _decor()
        hoodie.status = 'archived'
        hoodie.save(update_fields=['status'])
        par_nom = {a['name']: a for a in catalogue_servi.articles_du_site(site)}
        assert par_nom['Hoodie Sun Fade']['suspended'] is True
        assert par_nom['Ensemble Azur']['suspended'] is False

    def test_une_image_televersee_dans_l_erp_passe_avant_celle_du_dossier(self):
        """Sinon une image remplacee depuis l'ecran produit ne s'afficherait
        jamais, et personne ne saurait dire pourquoi."""
        from django.core.files.uploadedfile import SimpleUploadedFile
        _, site, _, hoodie, _ = _decor()
        StoreProductImage.objects.create(
            product=hoodie, is_primary=True,
            image=SimpleUploadedFile('remplacement.png', b'octets', content_type='image/png'))
        par_nom = {a['name']: a for a in catalogue_servi.articles_du_site(site)}
        image = par_nom['Hoodie Sun Fade']['image']
        assert image.startswith('/media/')
        assert 'assets/products' not in image

    def test_sans_image_dans_l_erp_le_chemin_du_dossier_livre_est_rendu(self):
        _, site, *_ = _decor()
        par_nom = {a['name']: a for a in catalogue_servi.articles_du_site(site)}
        assert par_nom['Hoodie Sun Fade']['image'] == \
            'assets/products/hoodie-sun-fade-face.webp'

    def test_le_slug_est_ajoute_pour_que_la_caisse_retrouve_l_article(self):
        """Sans lui, le panier ne pourrait nommer que des libelles, et deux
        articles homonymes seraient indiscernables au moment d'encaisser."""
        _, site, *_ = _decor()
        slugs = {a['slug'] for a in catalogue_servi.articles_du_site(site)}
        assert 'hoodie-sun-fade' in slugs

    def test_le_javascript_pose_bien_les_deux_objets_que_le_site_lit(self):
        _, site, *_ = _decor()
        with override_settings(STRIPE_SECRET_KEY=''):
            rendu = catalogue_servi.catalogue_en_javascript(site)
        assert 'window.SIEcleData = window.SIEcleData || {};' in rendu
        assert 'window.SIEcleData.products =' in rendu
        assert 'window.SIEcleData.boutique = ' in rendu

    def test_la_caisse_est_annoncee_fermee_sans_cle_stripe(self):
        _, site, *_ = _decor()
        with override_settings(STRIPE_SECRET_KEY=''):
            rendu = catalogue_servi.catalogue_en_javascript(site)
        debut = rendu.index('window.SIEcleData.boutique = ') + len('window.SIEcleData.boutique = ')
        boutique = json.loads(rendu[debut:rendu.index(';\n', debut)])
        assert boutique['paiement'] is False
        assert boutique['slug'] == site.slug

    def test_la_caisse_est_annoncee_ouverte_avec_une_cle(self):
        _, site, *_ = _decor()
        with override_settings(STRIPE_SECRET_KEY='sk_test_ouverte'):
            rendu = catalogue_servi.catalogue_en_javascript(site)
        debut = rendu.index('window.SIEcleData.boutique = ') + len('window.SIEcleData.boutique = ')
        boutique = json.loads(rendu[debut:rendu.index(';\n', debut)])
        assert boutique['paiement'] is True
        assert boutique['mode'] == 'test'

    def test_la_cle_secrete_ne_sort_jamais_dans_le_javascript(self):
        """Le site n'a pas besoin d'en savoir plus que « la caisse est ouverte »."""
        _, site, *_ = _decor()
        with override_settings(STRIPE_SECRET_KEY='sk_test_ne_doit_pas_sortir'):
            rendu = catalogue_servi.catalogue_en_javascript(site)
        assert 'sk_test_ne_doit_pas_sortir' not in rendu
        assert 'sk_' not in rendu

    def test_une_balise_de_fermeture_dans_un_nom_est_neutralisee(self):
        _, site, categorie, *_ = _decor()
        StoreProduct.objects.create(
            website=site, category=categorie, name='Piege </script> ici',
            slug='piege', sku='piege-1', price=Decimal('10'), status='published')
        with override_settings(STRIPE_SECRET_KEY=''):
            rendu = catalogue_servi.catalogue_en_javascript(site)
        assert '</script>' not in rendu
        assert '<\\/script>' in rendu

    def test_un_detail_technique_mal_saisi_ne_fait_pas_tomber_le_catalogue(self):
        """`technical_details` est modifiable depuis l'ecran produit : son
        contenu n'est garanti par rien, et depaqueter chaque element en deux
        variables ferait tomber TOUT le catalogue sur une seule ligne fautive."""
        _, site, _, hoodie, _ = _decor()
        hoodie.technical_details = [['Technique d\'impression', 'DTG'],
                                    ['une seule valeur'], 'pas une paire', None]
        hoodie.save(update_fields=['technical_details'])
        articles = catalogue_servi.articles_du_site(site)
        par_nom = {a['name']: a for a in articles}
        assert par_nom['Hoodie Sun Fade']['technique'] == 'DTG'


# ═══════════════════════════════════════════════════════════════════════════
# 5. LE SITE RECOIT CE CATALOGUE, SUR SON PROPRE CHEMIN
# ═══════════════════════════════════════════════════════════════════════════

HOTE_DU_SITE = 'siecle.shop'


@pytest.fixture
def site_livre(db):
    from apps.websites.models import WebsiteDomain
    entreprise = Company.objects.create(name='SIECLE Paris', slug='siecle-paris-t')
    site = Website.objects.create(
        company=entreprise, name='SIÈCLE Paris', slug='siecle-shop',
        site_type='ecommerce', dossier_statique='siecle-shop',
        domain=HOTE_DU_SITE, is_active=True, is_published=True,
        status='published')
    WebsiteDomain.objects.create(
        company=entreprise, website=site, domain=HOTE_DU_SITE,
        domain_type='root', target_type='shop', status='active',
        is_primary=True)
    return site


@pytest.mark.django_db
class TestLeCatalogueArriveAuSite:

    def test_sans_article_dans_l_erp_le_fichier_livre_est_servi(self, client, site_livre):
        """LE REPLI. Le jour ou l'import n'a pas encore ete lance, le site
        continue de vendre ce qu'il affichait la veille."""
        reponse = client.get('/scripts/data/products.js', HTTP_HOST=HOTE_DU_SITE)
        assert reponse.status_code == 200
        corps = b''.join(reponse.streaming_content).decode('utf-8')
        assert 'window.SIEcleData.products' in corps
        assert 'servi par Orion ERP' not in corps

    def test_avec_des_articles_l_erp_sert_le_catalogue(self, client, site_livre):
        categorie = StoreCategory.objects.create(
            website=site_livre, name='Streetwear', slug='streetwear')
        StoreProduct.objects.create(
            website=site_livre, category=categorie, name='Article de l ERP',
            slug='article-de-l-erp', sku='erp-1', price=Decimal('42.00'),
            stock_quantity=5, status='published')

        reponse = client.get('/scripts/data/products.js', HTTP_HOST=HOTE_DU_SITE)
        assert reponse.status_code == 200
        corps = reponse.content.decode('utf-8')
        assert 'servi par Orion ERP' in corps
        assert 'Article de l ERP' in corps
        assert 'window.SIEcleData.boutique' in corps

    def test_le_catalogue_est_servi_en_javascript_et_non_en_texte(self, client, site_livre):
        """Un script servi en « text/plain » n'est pas execute : la boutique
        s'afficherait sans aucun comportement, sans rien dire."""
        categorie = StoreCategory.objects.create(
            website=site_livre, name='C', slug='c')
        StoreProduct.objects.create(
            website=site_livre, category=categorie, name='A', slug='a',
            sku='a-1', price=Decimal('10'), status='published')
        reponse = client.get('/scripts/data/products.js', HTTP_HOST=HOTE_DU_SITE)
        assert reponse['Content-Type'].startswith('text/javascript')

    def test_le_catalogue_n_est_pas_mis_en_cache(self, client, site_livre):
        """Un prix corrige dans l'ERP et un navigateur qui garde la veille
        donneraient un prix que la caisse refuserait ensuite."""
        categorie = StoreCategory.objects.create(
            website=site_livre, name='C', slug='c')
        StoreProduct.objects.create(
            website=site_livre, category=categorie, name='A', slug='a',
            sku='a-1', price=Decimal('10'), status='published')
        reponse = client.get('/scripts/data/products.js', HTTP_HOST=HOTE_DU_SITE)
        assert reponse['Cache-Control'] == 'no-store'

    def test_les_autres_fichiers_du_site_sortent_toujours_du_disque(self, client, site_livre):
        """Le detournement ne porte que sur un chemin, et rien d'autre."""
        categorie = StoreCategory.objects.create(
            website=site_livre, name='C', slug='c')
        StoreProduct.objects.create(
            website=site_livre, category=categorie, name='A', slug='a',
            sku='a-1', price=Decimal('10'), status='published')
        reponse = client.get('/index.html', HTTP_HOST=HOTE_DU_SITE)
        assert reponse.status_code == 200
        corps = b''.join(reponse.streaming_content)
        assert b'SI\xc3\x88CLE' in corps

    def test_le_catalogue_de_l_erp_est_du_javascript_valide(self, client, site_livre):
        """Mesure sur le rendu, pas sur le code : un nom d'article contenant
        une apostrophe ou un guillemet produirait sinon un fichier que le
        navigateur refuse -- et une boutique entierement blanche, puisque le
        script du site s'arrete a sa troisieme ligne sans `products`."""
        categorie = StoreCategory.objects.create(
            website=site_livre, name='Streetwear', slug='streetwear')
        StoreProduct.objects.create(
            website=site_livre, category=categorie,
            name='L\'article "piege" \\ et son antislash',
            slug='piege', sku='p-1', price=Decimal('10'), status='published')
        reponse = client.get('/scripts/data/products.js', HTTP_HOST=HOTE_DU_SITE)
        corps = reponse.content.decode('utf-8')
        debut = corps.index('window.SIEcleData.products =') + len('window.SIEcleData.products =')
        articles = json.loads(corps[debut:corps.rindex(']') + 1])
        assert articles[0]['name'] == 'L\'article "piege" \\ et son antislash'


# ═══════════════════════════════════════════════════════════════════════════
# 6. LA CAISSE : CE QU'ELLE REFUSE DESORMAIS
# ═══════════════════════════════════════════════════════════════════════════

CHEMIN_CAISSE = '/api/v1/siecle/create-checkout-session/'


def _session_stripe(identifiant='cs_test_1'):
    fausse = MagicMock()
    fausse.url = f'https://checkout.stripe.com/pay/{identifiant}'
    fausse.id = identifiant
    return fausse


@override_settings(STATICFILES_STORAGE=STATICFILES_STORAGE,
                   STRIPE_SECRET_KEY='sk_test_de_campagne')
class LaCaisseRefuse(TestCase):

    def setUp(self):
        self.entreprise, self.site, self.categorie, self.hoodie, self.ensemble = \
            _decor('caisse-test')
        self.navigateur = Client()

    def _payer(self, **remplace):
        corps = {
            'site': 'caisse-test',
            'email': 'client@exemple.fr',
            'items': [{'slug': 'hoodie-sun-fade', 'quantity': 1, 'size': 'M'}],
        }
        corps.update(remplace)
        return self.navigateur.post(CHEMIN_CAISSE, data=json.dumps(corps),
                                    content_type='application/json')

    @patch('apps.ecommerce.api.siecle_api.stripe')
    def test_sans_site_rien_n_est_encaisse(self, faux_stripe):
        """LE DEFAUT REPARÉ. Sans site reconnu, l'ancien code appelait quand
        meme Stripe et ne creait aucune commande : le client payait, et rien
        dans l'ERP ne savait que sa commande existait."""
        reponse = self._payer(site='')
        assert reponse.status_code == 400
        assert StoreOrder.objects.count() == 0
        faux_stripe.checkout.Session.create.assert_not_called()

    @patch('apps.ecommerce.api.siecle_api.stripe')
    def test_un_slug_inconnu_n_encaisse_rien_non_plus(self, faux_stripe):
        """Une faute de frappe dans le slug suffisait a declencher le defaut."""
        reponse = self._payer(site='bo-tique-test')
        assert reponse.status_code == 400
        assert StoreOrder.objects.count() == 0
        faux_stripe.checkout.Session.create.assert_not_called()

    @patch('apps.ecommerce.api.siecle_api.stripe')
    def test_l_article_d_une_autre_boutique_est_refuse(self, faux_stripe):
        """LA FUITE REPARÉE. `StoreProduct.objects.get(slug=...)` sans filtre
        laissait acheter, sur cette boutique, l'article d'un autre client --
        a son prix, en decrementant son stock."""
        _, autre_site, autre_cat, *_ = _decor('boutique-voisine')
        StoreProduct.objects.create(
            website=autre_site, category=autre_cat, name='Article du voisin',
            slug='article-du-voisin', sku='voisin-1',
            price=Decimal('1.00'), stock_quantity=99, status='published')

        reponse = self._payer(items=[{'slug': 'article-du-voisin', 'quantity': 1}])
        assert reponse.status_code == 422
        assert StoreOrder.objects.count() == 0
        faux_stripe.checkout.Session.create.assert_not_called()

    @patch('apps.ecommerce.api.siecle_api.stripe')
    def test_une_taille_que_l_atelier_ne_fabrique_pas_est_refusee(self, faux_stripe):
        """La taille arrive du navigateur, donc d'un endroit ou n'importe qui
        peut ecrire n'importe quoi."""
        reponse = self._payer(
            items=[{'slug': 'hoodie-sun-fade', 'quantity': 1, 'size': 'XXXL'}])
        assert reponse.status_code == 422
        assert 'XXXL' in reponse.json()['error']

    @patch('apps.ecommerce.api.siecle_api.stripe')
    def test_un_article_sans_tailles_declarees_se_commande_sans_taille(self, faux_stripe):
        faux_stripe.checkout.Session.create.return_value = _session_stripe()
        self.hoodie.available_sizes = []
        self.hoodie.save(update_fields=['available_sizes'])
        reponse = self._payer(
            items=[{'slug': 'hoodie-sun-fade', 'quantity': 1, 'size': ''}])
        assert reponse.status_code == 200

    @patch('apps.ecommerce.api.siecle_api.stripe')
    def test_la_caisse_fermee_dans_l_ecran_refuse_le_paiement(self, faux_stripe):
        with override_settings(ORION_SECRET_ENCRYPTION_KEY=CLE_DE_TEST):
            _reglages(self.site, paiement={
                'payments_enabled': False, 'stripe_enabled': True,
                'stripe_secret_key_encrypted': encrypt_secret('sk_live_x'),
            })
            reponse = self._payer()
        assert reponse.status_code == 503
        assert StoreOrder.objects.count() == 0
        faux_stripe.checkout.Session.create.assert_not_called()

    @patch('apps.ecommerce.api.siecle_api.stripe')
    def test_la_commande_porte_le_port_et_la_tva(self, faux_stripe):
        faux_stripe.checkout.Session.create.return_value = _session_stripe()
        _reglages(self.site,
                  livraison={'shipping_enabled': True,
                             'default_shipping_price': Decimal('6.90')},
                  taxes={'taxes_enabled': True, 'prices_include_tax': True,
                         'default_tax_rate': Decimal('20')})

        reponse = self._payer()
        assert reponse.status_code == 200
        commande = StoreOrder.objects.get()
        assert commande.subtotal == Decimal('89.90')
        assert commande.shipping_total == Decimal('6.90')
        assert commande.grand_total == Decimal('96.80')
        # 96,80 TTC a 20 % contient 16,13 de TVA.
        assert commande.tax_total == Decimal('16.13')

    @patch('apps.ecommerce.api.siecle_api.stripe')
    def test_le_port_passe_en_frais_de_livraison_et_non_en_article(self, faux_stripe):
        """En ligne d'article, le client lirait « Livraison » au milieu de ses
        vetements, et le montant compterait comme du chiffre d'affaires
        produit dans les rapports Stripe."""
        faux_stripe.checkout.Session.create.return_value = _session_stripe()
        _reglages(self.site, livraison={'shipping_enabled': True,
                                        'default_shipping_price': Decimal('6.90')})
        self._payer()
        arguments = faux_stripe.checkout.Session.create.call_args.kwargs
        assert 'shipping_options' in arguments
        assert arguments['shipping_options'][0]['shipping_rate_data'][
            'fixed_amount']['amount'] == 690
        libelles = [l['price_data']['product_data']['name']
                    for l in arguments['line_items']]
        assert 'Livraison' not in libelles

    @patch('apps.ecommerce.api.siecle_api.stripe')
    def test_sans_frais_de_port_aucune_option_de_livraison_n_est_envoyee(self, faux_stripe):
        faux_stripe.checkout.Session.create.return_value = _session_stripe()
        self._payer()
        arguments = faux_stripe.checkout.Session.create.call_args.kwargs
        assert 'shipping_options' not in arguments

    @patch('apps.ecommerce.api.siecle_api.stripe')
    def test_la_commande_minimum_est_refusee_avant_stripe(self, faux_stripe):
        _reglages(self.site, paiement={'minimum_order_amount': Decimal('200')})
        reponse = self._payer()
        assert reponse.status_code == 422
        faux_stripe.checkout.Session.create.assert_not_called()

    @patch('apps.ecommerce.api.siecle_api.stripe')
    def test_la_commande_retient_le_nom_et_l_adresse_du_client(self, faux_stripe):
        faux_stripe.checkout.Session.create.return_value = _session_stripe()
        self._payer(name='Camille Dupont',
                    shipping_address='12 rue des Lilas, 59000, Lille',
                    phone='0601020304')
        commande = StoreOrder.objects.get()
        assert commande.customer_name == 'Camille Dupont'
        assert 'rue des Lilas' in commande.shipping_address
        assert commande.customer_phone == '0601020304'

    @patch('apps.ecommerce.api.siecle_api.stripe')
    def test_les_lignes_de_commande_portent_la_taille_choisie(self, faux_stripe):
        faux_stripe.checkout.Session.create.return_value = _session_stripe()
        self._payer(items=[{'slug': 'hoodie-sun-fade', 'quantity': 2, 'size': 'L'}])
        ligne = StoreOrderItem.objects.get()
        assert ligne.selected_size == 'L'
        assert ligne.quantity == 2
        assert ligne.total_price == Decimal('179.80')

    @patch('apps.ecommerce.api.siecle_api.stripe')
    def test_le_numero_de_commande_voyage_dans_les_metadonnees(self, faux_stripe):
        """Sans lui, le webhook ne saurait pas quelle commande confirmer --
        c'est exactement ce qui arrivait quand aucune commande n'etait creee."""
        faux_stripe.checkout.Session.create.return_value = _session_stripe()
        self._payer()
        commande = StoreOrder.objects.get()
        arguments = faux_stripe.checkout.Session.create.call_args.kwargs
        assert arguments['metadata']['order_id'] == str(commande.pk)


# ═══════════════════════════════════════════════════════════════════════════
# 7. LE WEBHOOK : LA SIGNATURE, ET L'EVENEMENT REJOUE
# ═══════════════════════════════════════════════════════════════════════════

@override_settings(STATICFILES_STORAGE=STATICFILES_STORAGE)
class LeWebhookSeDefend(TestCase):

    def setUp(self):
        self.entreprise, self.site, self.categorie, self.hoodie, _ = \
            _decor('webhook-test')
        self.navigateur = Client()
        self.commande = StoreOrder.objects.create(
            website=self.site, company=self.entreprise,
            order_number='SCL-WH00001', status='checkout_started',
            payment_status='pending', subtotal=Decimal('89.90'),
            grand_total=Decimal('89.90'), payment_method='stripe')
        StoreOrderItem.objects.create(
            order=self.commande, product=self.hoodie,
            product_name=self.hoodie.name, quantity=3,
            unit_price=self.hoodie.price,
            total_price=self.hoodie.price * 3)

    def _evenement(self, type_evenement='checkout.session.completed'):
        return {
            'type': type_evenement,
            'data': {'object': {
                'id': 'cs_test_wh',
                'payment_intent': 'pi_test_wh',
                'metadata': {'order_id': str(self.commande.pk)},
            }},
        }

    def _poster(self, evenement, chemin='/api/v1/siecle/stripe/webhook/'):
        with patch('apps.ecommerce.api.siecle_api.stripe.Webhook.construct_event',
                   return_value=evenement):
            return self.navigateur.post(
                chemin, data=json.dumps(evenement),
                content_type='application/json',
                HTTP_STRIPE_SIGNATURE='signature_de_test')

    def test_sans_secret_de_signature_le_webhook_refuse(self):
        """LA FAILLE REPARÉE. L'ancien code construisait alors l'evenement
        SANS verifier la signature : cette adresse etant publique, n'importe
        qui pouvait faire passer une commande en « payee » sans rien payer."""
        with override_settings(STRIPE_WEBHOOK_SECRET=''):
            reponse = self._poster(self._evenement())
        assert reponse.status_code == 400
        self.commande.refresh_from_db()
        assert self.commande.payment_status == 'pending'

    @override_settings(STRIPE_WEBHOOK_SECRET='whsec_de_campagne')
    def test_un_paiement_confirme_decremente_le_stock_une_seule_fois(self):
        assert self.hoodie.stock_quantity == 10
        self._poster(self._evenement())
        self.hoodie.refresh_from_db()
        assert self.hoodie.stock_quantity == 7

    @override_settings(STRIPE_WEBHOOK_SECRET='whsec_de_campagne')
    def test_un_evenement_rejoue_ne_decremente_pas_le_stock_deux_fois(self):
        """STRIPE REJOUE SES EVENEMENTS, c'est documente et normal. L'ancien
        code faisait alors disparaitre deux articles du magasin pour une
        seule vente."""
        self._poster(self._evenement())
        reponse = self._poster(self._evenement())
        assert reponse.status_code == 200
        self.hoodie.refresh_from_db()
        assert self.hoodie.stock_quantity == 7

    @override_settings(STRIPE_WEBHOOK_SECRET='whsec_de_campagne')
    def test_un_paiement_confirme_passe_la_commande_en_payee(self):
        self._poster(self._evenement())
        self.commande.refresh_from_db()
        assert self.commande.status == 'confirmed'
        assert self.commande.payment_status == 'paid'
        assert self.commande.stripe_payment_intent == 'pi_test_wh'

    @override_settings(STRIPE_WEBHOOK_SECRET='whsec_de_campagne')
    def test_un_echec_de_carte_ne_declasse_pas_une_commande_deja_payee(self):
        """Stripe envoie « payment_failed » sur une premiere carte refusee,
        puis « completed » quand le client en presente une autre -- et rien
        ne garantit l'ordre d'arrivee des deux."""
        self._poster(self._evenement())
        self.commande.refresh_from_db()
        assert self.commande.stripe_payment_intent == 'pi_test_wh'

        # L'EVENEMENT D'ECHEC DOIT PORTER L'IDENTIFIANT DE L'INTENTION, et
        # non celui de la session : `_handle_payment_failed` retrouve la
        # commande par `stripe_payment_intent`. La premiere version de ce
        # test envoyait « cs_test_wh » ; le filtre ne trouvait alors AUCUNE
        # commande, et le test passait quelle que soit la garde -- la
        # campagne de mutation l'a montre en voyant survivre son retrait.
        echec = {
            'type': 'payment_intent.payment_failed',
            'data': {'object': {'id': 'pi_test_wh'}},
        }
        self._poster(echec)
        self.commande.refresh_from_db()
        assert self.commande.payment_status == 'paid'
        assert self.commande.status == 'confirmed'

    @override_settings(STRIPE_WEBHOOK_SECRET='whsec_de_campagne')
    def test_une_session_expiree_annule_la_commande(self):
        self._poster(self._evenement('checkout.session.expired'))
        self.commande.refresh_from_db()
        assert self.commande.status == 'cancelled'

    def test_l_adresse_par_site_lit_le_secret_de_cette_boutique(self):
        """Le secret appartient a la boutique, et il faut le connaitre AVANT
        de pouvoir lire l'evenement -- dont les metadonnees nommeraient
        justement la boutique."""
        with override_settings(ORION_SECRET_ENCRYPTION_KEY=CLE_DE_TEST):
            _reglages(self.site, paiement={
                'payments_enabled': True, 'stripe_enabled': True,
                'stripe_secret_key_encrypted': encrypt_secret('sk_live_site'),
                'stripe_webhook_secret_encrypted': encrypt_secret('whsec_du_site'),
            })
            with override_settings(STRIPE_WEBHOOK_SECRET=''):
                reponse = self._poster(
                    self._evenement(),
                    f'/api/v1/siecle/stripe/webhook/{self.site.slug}/')
        assert reponse.status_code == 200
        self.commande.refresh_from_db()
        assert self.commande.payment_status == 'paid'


# ═══════════════════════════════════════════════════════════════════════════
# 8. LE CLIENT EST CONFIRME, ET LE SITE NE MENT PLUS
# ═══════════════════════════════════════════════════════════════════════════

@override_settings(STATICFILES_STORAGE=STATICFILES_STORAGE,
                   EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class LaConfirmationArriveAuClient(TestCase):
    """Le courriel de confirmation ne partait JAMAIS.

    `apps/ecommerce/order_emails.py` lisait `order.total_ttc` et
    `order.customer`, que `StoreOrder` ne porte pas. Le premier levait
    `AttributeError` dans la construction du corps du message, donc avant
    tout envoi -- et le webhook, qui enveloppe l'appel dans un
    `except Exception`, n'en gardait qu'une ligne de journal.
    """

    def setUp(self):
        self.entreprise, self.site, self.categorie, self.hoodie, _ = _decor('mail-test')
        self.commande = StoreOrder.objects.create(
            website=self.site, company=self.entreprise,
            order_number='SCL-MAIL001', status='confirmed',
            payment_status='paid', customer_email='client@exemple.fr',
            customer_name='Camille', subtotal=Decimal('89.90'),
            shipping_total=Decimal('6.90'), grand_total=Decimal('96.80'),
            shipping_address='12 rue des Lilas, 59000 Lille')
        StoreOrderItem.objects.create(
            order=self.commande, product=self.hoodie,
            product_name='Hoodie Sun Fade', quantity=2,
            unit_price=Decimal('89.90'), total_price=Decimal('179.80'))

    def test_la_confirmation_part_vraiment(self):
        from django.core import mail
        from apps.ecommerce.order_emails import send_order_confirmation
        assert send_order_confirmation(self.commande) is True
        assert len(mail.outbox) == 1
        assert mail.outbox[0].to == ['client@exemple.fr']
        assert 'SCL-MAIL001' in mail.outbox[0].subject

    def test_le_corps_porte_le_total_reel_de_la_commande(self):
        """`order.total_ttc` n'existe pas : le total etait introuvable."""
        from django.core import mail
        from apps.ecommerce.order_emails import send_order_confirmation
        send_order_confirmation(self.commande)
        assert '96.80' in mail.outbox[0].body

    def test_le_gabarit_html_affiche_le_total_et_les_lignes(self):
        """Dans un gabarit Django, un attribut absent ne leve RIEN : il rend
        une chaine vide. Le client recevait donc un courriel au total vide
        et sans une seule ligne, et rien ne le signalait."""
        from django.core import mail
        from apps.ecommerce.order_emails import send_order_confirmation
        send_order_confirmation(self.commande)
        html = mail.outbox[0].alternatives[0][0]
        # « 96,80 » : un gabarit Django localise ses nombres, la ou le corps
        # en texte brut vient d'une f-string Python et garde le point.
        assert '96,80' in html
        assert 'Hoodie Sun Fade' in html
        assert '179,80' in html

    def test_une_commande_sans_adresse_client_ne_fait_pas_tomber_le_webhook(self):
        from apps.ecommerce.order_emails import send_order_confirmation
        self.commande.customer_email = ''
        self.commande.save(update_fields=['customer_email'])
        assert send_order_confirmation(self.commande) is False

    def test_un_envoi_refuse_n_est_pas_annonce_comme_reussi(self):
        """Sur cette installation, le repli de messagerie est un relais local
        qui ACCEPTE sans remettre : l'ERP a deja annonce « envoye » a tort.
        Le `except Exception: pass` d'origine ne distinguait pas « remis »
        de « refuse », et son appelant n'avait aucun moyen de le savoir."""
        from apps.ecommerce.order_emails import send_order_confirmation
        with patch('apps.ecommerce.order_emails.EmailMultiAlternatives.send',
                   side_effect=OSError('relais injoignable')):
            assert send_order_confirmation(self.commande) is False

    def test_la_marque_est_lue_sur_le_site_de_la_commande(self):
        """`getattr(order, 'brand_key', 'siecle')` renvoyait toujours
        « siecle », y compris pour une commande LUNEA."""
        from apps.ecommerce.order_emails import _marque_de_la_commande
        assert _marque_de_la_commande(self.commande) == 'siecle'
        self.site.slug = 'lunea-boutique'
        self.site.save(update_fields=['slug'])
        self.commande.refresh_from_db()
        assert _marque_de_la_commande(self.commande) == 'lunea'


@override_settings(STATICFILES_STORAGE=STATICFILES_STORAGE)
class OuvrirLesReglagesDepuisLEcran(TestCase):
    """Les reglages ne pouvaient naitre que d'une commande de terminal.

    `seed_website_shop_settings` est leur seul createur, et il ne les
    rattache a AUCUN site. `reglages_du_site` ne trouvait donc jamais rien,
    et la caisse retombait en silence sur les cles du fichier du serveur.
    """

    def setUp(self):
        from django.contrib.auth import get_user_model
        self.entreprise, self.site, *_ = _decor('siecle-reglages')
        self.utilisateur = get_user_model().objects.create_user(
            username='gerant', password='mot-de-passe-de-test', is_staff=True,
            is_superuser=True)
        self.navigateur = Client()
        self.navigateur.force_login(self.utilisateur)

    def _ouvrir(self, site=None, **extra):
        from django.urls import reverse
        adresse = reverse('websites:store_reglages_ouvrir',
                          args=[(site or self.site).pk])
        return self.navigateur.post(adresse, **extra)

    def test_le_bouton_cree_les_reglages_rattaches_a_ce_site(self):
        assert WebsiteShopSettings.objects.filter(website=self.site).count() == 0
        reponse = self._ouvrir()
        assert reponse.status_code == 302
        fiche = WebsiteShopSettings.objects.get(website=self.site)
        assert fiche.company == self.entreprise
        assert fiche.brand_key == 'siecle'
        # Les blocs que la caisse lit doivent exister des la creation.
        assert PaymentSettings.objects.filter(shop_settings=fiche).exists()
        assert ShippingSettings.objects.filter(shop_settings=fiche).exists()
        assert TaxSettings.objects.filter(shop_settings=fiche).exists()

    def test_l_ecran_affiche_l_adresse_exacte_du_webhook(self):
        """Affichee plutot que decrite : la recopie de cette adresse est
        l'erreur la plus probable de la mise en service, et sans webhook
        les commandes restent eternellement en « Checkout demarre » --
        payees chez Stripe, en attente dans l'ERP."""
        self.site.domain = 'siecle.shop'
        self.site.save(update_fields=['domain'])
        reponse = self._ouvrir(follow=True)
        corps = reponse.content.decode('utf-8')
        assert f'https://siecle.shop/api/v1/siecle/stripe/webhook/{self.site.slug}/' in corps
        assert 'checkout.session.completed' in corps

    def test_une_fiche_orpheline_est_rattachee_plutot_que_doublee(self):
        """`unique_together` interdit deux fiches de meme marque pour une
        entreprise : en creer une seconde echouerait sans rien expliquer."""
        orpheline = WebsiteShopSettings.objects.create(
            company=self.entreprise, website=None, brand_key='siecle',
            site_name='Reglages existants')
        self._ouvrir()
        orpheline.refresh_from_db()
        assert orpheline.website_id == self.site.pk
        assert WebsiteShopSettings.objects.filter(
            company=self.entreprise, brand_key='siecle').count() == 1

    def test_un_second_appel_n_en_cree_pas_une_deuxieme(self):
        self._ouvrir()
        self._ouvrir()
        assert WebsiteShopSettings.objects.filter(website=self.site).count() == 1

    def test_un_second_appel_n_annonce_pas_une_creation(self):
        """LE DOUBLON EST DEJA EMPECHE PLUS BAS, par le `get_or_create` de
        `create_default_shop_settings` : compter les fiches ne distingue donc
        pas la lecture d'entree de son absence -- la campagne de mutation l'a
        montre en voyant survivre son retrait.

        Ce qui se voit, c'est le MESSAGE. Sans cette lecture, le second
        clic annoncerait « reglages crees » alors que rien ne l'a ete, et
        l'utilisateur croirait avoir efface ce qu'il venait de saisir."""
        # LE PREMIER APPEL EST SUIVI, LUI AUSSI. Sans cela son message de
        # creation reste en file et s'affiche au second : le test mesurerait
        # le message du premier appel, echouerait toujours, et « tuerait »
        # alors n'importe quel mutant sans rien mesurer du tout.
        premiere = self._ouvrir(follow=True)
        assert any('cre' in str(m).lower() for m in premiere.context['messages'])

        reponse = self._ouvrir(follow=True)
        textes = [str(m) for m in reponse.context['messages']]
        assert not any('cre' in t.lower() for t in textes), textes

    def test_une_marque_inconnue_est_refusee_en_le_disant(self):
        """Inventer une troisieme valeur de `brand_key` passerait l'ORM --
        qui ne verifie pas les `choices` -- et donnerait une boutique sans
        aucun reglage par defaut."""
        _, autre, *_ = _decor('maison-inconnue')
        reponse = self._ouvrir(autre, follow=True)
        assert WebsiteShopSettings.objects.filter(website=autre).count() == 0
        textes = [str(m) for m in reponse.context['messages']]
        assert any('SIECLE' in t and 'LUNEA' in t for t in textes), textes

    def test_le_bouton_refuse_une_requete_en_lecture(self):
        """Sur un lien, un prechargement de navigateur suffirait a creer
        les reglages d'un site."""
        from django.urls import reverse
        reponse = self.navigateur.get(
            reverse('websites:store_reglages_ouvrir', args=[self.site.pk]))
        assert reponse.status_code == 405

    def test_le_site_d_une_autre_entreprise_reste_inaccessible(self):
        autre_entreprise = Company.objects.create(name='Voisine', slug='voisine')
        autre_site = Website.objects.create(
            company=autre_entreprise, name='Siecle voisin', slug='siecle-voisin',
            site_type='ecommerce', is_active=True)
        reponse = self._ouvrir(autre_site)
        assert reponse.status_code == 404
        assert WebsiteShopSettings.objects.filter(website=autre_site).count() == 0


class LeSiteNeMentPlus:
    """Les textes commerciaux du site suivent l'etat reel de la caisse.

    Ces tests lisent le JavaScript livre : un client qui lit « aucun
    paiement reel » juste avant de payer vraiment est trompe, et c'est le
    mensonge le plus cher d'une boutique.
    """

    def _source(self):
        from django.conf import settings
        chemin = os.path.join(str(settings.BASE_DIR), 'sites_statiques',
                              'siecle-shop', 'scripts', 'app.js')
        return io.open(chemin, encoding='utf-8').read()


@pytest.mark.django_db
class TestLeSiteNeMentPlus(LeSiteNeMentPlus):

    def test_une_seule_fonction_dit_si_la_caisse_est_ouverte(self):
        """Des copies separees finiraient par diverger, et il suffit d'en
        oublier une."""
        source = self._source()
        assert source.count('const caisseOuverte = ()') == 1

    def test_chaque_mention_de_demonstration_commerciale_est_conditionnee(self):
        source = self._source()
        for mention in (
                'Ce site ne traite aucun paiement r\u00e9el',
                'Site de d\u00e9monstration \u00b7 les informations commerciales',
                'aucun paiement r\u00e9el ni traitement de commande',
                'Ils sont indicatifs et doivent \u00eatre confirm\u00e9s'):
            position = source.index(mention)
            # La mention doit se trouver dans une expression qui interroge
            # la caisse : on remonte de 400 caracteres, ce qui couvre la
            # plus longue des quatre branches ternaires.
            contexte = source[max(0, position - 400):position]
            assert 'caisseOuverte()' in contexte, mention

    def test_le_parcours_de_paiement_appelle_bien_l_api_de_l_erp(self):
        source = self._source()
        assert "fetch('/api/v1/siecle/create-checkout-session/'" in source
        assert 'boutique.slug' in source

    def test_le_panier_n_est_vide_qu_au_retour_d_un_paiement_abouti(self):
        """Le vider au depart vers Stripe ferait retrouver une boutique
        vide a qui renonce et revient en arriere."""
        source = self._source()
        depart = source.index("location.href = data.checkout_url;")
        # Entre la preparation du paiement et la redirection, aucun vidage.
        preparation = source.index("note.textContent = 'Pr\u00e9paration du paiement")
        assert 'cart = []' not in source[preparation:depart]
        # Et le retour « payee », lui, le vide.
        retour = source.index("if (etat === 'payee')")
        assert 'cart = []' in source[retour:retour + 300]
