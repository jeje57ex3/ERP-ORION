from django.urls import path, include
from . import views
from . import catalogue_elec_views as cat_elec

app_name = 'websites'

urlpatterns = [
    path('', views.index, name='index'),

    # ─── Sites web ────────────────────────────────────────────────────────────
    path('sites/', views.website_list, name='website_list'),
    # Creation en un clic du site vitrine Electricite & Etancheite.
    # Le code arrive par la mise a jour ; la creation reste un geste.
    path('sites/creer/vitrine-etancheite/', views.creer_vitrine_etancheite,
         name='creer_vitrine_etancheite'),
    path('sites/creer/electricite/', views.creer_site_electricite,
         name='creer_site_electricite'),
    path('sites/nouveau/', views.website_create, name='website_create'),
    path('sites/nouveau/vitrine/', views.website_create_showcase, name='website_create_showcase'),
    path('sites/nouveau/boutique/', views.website_create_store, name='website_create_store'),
    path('sites/<int:pk>/', views.website_detail, name='website_detail'),
    path('sites/<int:pk>/modifier/', views.website_edit, name='website_edit'),
    path('sites/<int:pk>/publier/', views.website_publish, name='website_publish'),
    path('sites/<int:pk>/depublier/', views.website_unpublish, name='website_unpublish'),
    path('sites/<int:pk>/archiver/', views.website_archive, name='website_archive'),
    path('sites/<int:pk>/dupliquer/', views.website_duplicate, name='website_duplicate'),

    # ─── Catalogue électricité (ce que le plan 3D propose) ────────────────
    # Monté sur le module « websites » et non sur un site précis : le
    # catalogue appartient à l'ENTREPRISE, et le même matériel sert à
    # plusieurs vitrines si elle en tient plusieurs.
    path('catalogue-electricite/', cat_elec.catalogue_elec_list,
         name='catalogue_elec_list'),
    path('catalogue-electricite/nouveau/', cat_elec.catalogue_elec_create,
         name='catalogue_elec_create'),
    path('catalogue-electricite/<int:pk>/modifier/', cat_elec.catalogue_elec_edit,
         name='catalogue_elec_edit'),
    path('catalogue-electricite/<int:pk>/supprimer/', cat_elec.catalogue_elec_delete,
         name='catalogue_elec_delete'),
    path('catalogue-electricite/<int:pk>/afficher/', cat_elec.catalogue_elec_toggle,
         name='catalogue_elec_toggle'),

    # ─── Pages ────────────────────────────────────────────────────────────────
    path('pages/', views.page_list, name='page_list'),
    path('pages/nouvelle/', views.page_create, name='page_create'),
    path('pages/<int:pk>/modifier/', views.page_edit, name='page_edit'),

    # ─── Blog ─────────────────────────────────────────────────────────────────
    path('blog/', views.blog_list, name='blog_list'),
    path('blog/nouveau/', views.blog_create, name='blog_create'),
    path('blog/<int:pk>/modifier/', views.blog_edit, name='blog_edit'),

    # ─── Messages & Devis ─────────────────────────────────────────────────────
    path('messages/', views.message_list, name='message_list'),
    # Le corps du message : la liste ne le montrait pas, et aucune vue de
    # detail n'existait.
    path('messages/<int:pk>/', views.message_detail, name='message_detail'),
    path('devis/', views.quote_request_list, name='quote_request_list'),

    # ─── Dashboard boutique ───────────────────────────────────────────────────
    # Les langues du site : regler une langue demandait un terminal.
    path('sites/<int:pk>/langues/', views.website_languages,
         name='website_languages'),

    path('sites/<int:pk>/boutique/', views.store_dashboard, name='store_dashboard'),

    # ─── Catégories boutique ──────────────────────────────────────────────────
    path('sites/<int:pk>/boutique/categories/', views.store_category_list, name='store_category_list'),
    path('sites/<int:pk>/boutique/categories/nouvelle/', views.store_category_create, name='store_category_create'),
    path('sites/<int:pk>/boutique/categories/<int:cat_pk>/modifier/', views.store_category_edit, name='store_category_edit'),

    # ─── Produits boutique ────────────────────────────────────────────────────
    path('sites/<int:pk>/boutique/produits/', views.store_product_list, name='store_product_list'),
    path('sites/<int:pk>/boutique/produits/nouveau/', views.store_product_create, name='store_product_create'),
    path('sites/<int:pk>/boutique/produits/importer-erp/', views.store_product_import_erp, name='store_product_import_erp'),
    path('sites/<int:pk>/boutique/produits/importer-du-site/',
         views.store_catalogue_import_livre, name='store_catalogue_import_livre'),
    path('sites/<int:pk>/boutique/reglages/',
         views.store_reglages_ouvrir, name='store_reglages_ouvrir'),
    path('sites/<int:pk>/boutique/produits/<int:prod_pk>/modifier/', views.store_product_edit, name='store_product_edit'),
    path('sites/<int:pk>/boutique/produits/<int:prod_pk>/supprimer/', views.store_product_delete, name='store_product_delete'),
    path('sites/<int:pk>/boutique/produits/<int:prod_pk>/toggle/', views.store_product_toggle_status, name='store_product_toggle'),

    # ─── Commandes boutique ───────────────────────────────────────────────────
    path('sites/<int:pk>/boutique/commandes/', views.store_order_list, name='store_order_list'),
    path('sites/<int:pk>/boutique/commandes/<int:order_pk>/', views.store_order_detail, name='store_order_detail'),

    # ─── Domaines ────────────────────────────────────────────────────────────
    path('sites/<int:pk>/domaines/', views.domain_settings, name='domain_settings'),

    # Module gestion domaines — dashboard global multi-sites
    path('domaines/', include('apps.websites.urls_domains')),

    # ─── Cloudflare (comptes) ─────────────────────────────────────────────────
    path('cloudflare/', include('apps.websites.urls_cloudflare')),

    # ─── Tunnels Cloudflare ───────────────────────────────────────────────────
    path('tunnels/', include('apps.websites.urls_tunnel')),

    #─── Médiathèque ──────────────────────────────────────────────────────────
    path('sites/<int:pk>/medias/', views.media_library, name='media_library'),

    # ─── Page builder ─────────────────────────────────────────────────────────
    path('sites/<int:pk>/pages/<int:page_pk>/builder/', views.page_builder, name='page_builder'),

    # ─── Checklist publication ────────────────────────────────────────────────
    path('sites/<int:pk>/publier/', views.publish_checklist, name='publish_checklist'),

    # ─── SEO ─────────────────────────────────────────────────────────────────
    path('sites/<int:pk>/seo/', views.seo_dashboard, name='seo_dashboard'),
    path('sites/<int:pk>/seo/pages/<int:page_pk>/', views.seo_page_edit, name='seo_page_edit'),
    path('sites/<int:pk>/sitemap.xml', views.sitemap_view, name='sitemap'),
    path('sites/<int:pk>/robots.txt', views.robots_view, name='robots'),

    # ─── Analytics ────────────────────────────────────────────────────────────
    path('sites/<int:pk>/analytics/', views.website_analytics, name='website_analytics'),

    # ─── Thèmes ───────────────────────────────────────────────────────────────
    path('sites/<int:pk>/themes/', views.theme_list, name='theme_list'),
    path('sites/<int:pk>/themes/<int:theme_pk>/appliquer/', views.theme_apply, name='theme_apply'),
    path('sites/<int:pk>/themes/parametres/', views.theme_settings, name='theme_settings'),

    # ─── Prévisualisation ────────────────────────────────────────────────────
    path('sites/<int:pk>/preview/', views.website_preview, name='website_preview'),
]
