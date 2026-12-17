from django.urls import path
from . import views
from . import guided_quote_erp_views as gq
from . import views_materials as vm
from . import views_catalogue as vc
from . import views_detection as vd
from . import views_etapes as ve
from . import views_documents as vdoc
from . import views_marges as vmg

app_name = 'btp'

urlpatterns = [
    path('', views.index, name='index'),

    # Projects (Chantiers)
    path('chantiers/', views.project_list, name='project_list'),
    path('chantiers/nouveau/', views.project_create, name='project_create'),
    path('chantiers/<int:pk>/', views.project_detail, name='project_detail'),
    # Les photos d'un chantier ne passent pas par /media/ : voir
    # views.project_photo et apps/core/media_access.py.
    path('chantiers/<int:pk>/photo/<slug:origine>/<int:photo_pk>/',
         views.project_photo, name='project_photo'),
    path('chantiers/<int:pk>/photo/<slug:origine>/<int:photo_pk>/supprimer/',
         views.project_photo_delete, name='project_photo_delete'),
    path('chantiers/<int:pk>/photo/<slug:origine>/<int:photo_pk>/restaurer/',
         views.project_photo_restore, name='project_photo_restore'),
    path('chantiers/<int:pk>/modifier/', views.project_edit, name='project_edit'),
    path('chantiers/<int:pk>/supprimer/', views.project_delete, name='project_delete'),

    # ─── Étapes de chantier ──────────────────────────────────────────────────
    # « etapes » et « modeles » ne sont pas des entiers : aucune de ces
    # adresses ne peut être capturée par « chantiers/<int:pk>/ » plus haut.
    path('chantiers/<int:pk>/etapes/', ve.project_planning,
         name='project_planning'),
    path('chantiers/<int:pk>/etapes/tout-remplir/', ve.project_fill_all,
         name='project_fill_all'),
    path('chantiers/<int:pk>/etapes/appliquer-un-modele/',
         ve.project_apply_template, name='project_apply_template'),
    path('chantiers/<int:pk>/etapes/ajouter/', ve.step_create,
         name='step_create'),
    path('etapes/<int:pk>/', ve.step_detail, name='step_detail'),
    path('etapes/<int:pk>/supprimer/', ve.step_delete, name='step_delete'),
    # La photo d'un point n'est pas servie par /media/ : voir
    # apps/core/media_access.py.
    path('points/<int:pk>/photo/', ve.step_item_photo, name='step_item_photo'),
    path('points/rechercher/', ve.points_search, name='points_search'),

    # ─── Modèles de chantier ─────────────────────────────────────────────────
    path('modeles-de-chantier/', ve.template_list, name='template_list'),
    path('modeles-de-chantier/nouveau/', ve.template_create,
         name='template_create'),
    path('modeles-de-chantier/installer/', ve.template_install_starter,
         name='template_install_starter'),
    path('modeles-de-chantier/<int:pk>/', ve.template_detail,
         name='template_detail'),
    path('modeles-de-chantier/<int:pk>/modifier/', ve.template_edit,
         name='template_edit'),
    path('modeles-de-chantier/<int:pk>/supprimer/', ve.template_delete,
         name='template_delete'),
    path('modeles-de-chantier/<int:pk>/dupliquer/', ve.template_duplicate,
         name='template_duplicate'),
    path('modeles-de-chantier/<int:pk>/etapes/ajouter/',
         ve.template_step_create, name='template_step_create'),
    path('modeles-de-chantier/etapes/<int:pk>/modifier/',
         ve.template_step_edit, name='template_step_edit'),
    path('modeles-de-chantier/etapes/<int:pk>/supprimer/',
         ve.template_step_delete, name='template_step_delete'),
    path('modeles-de-chantier/etapes/<int:pk>/deplacer/',
         ve.template_step_move, name='template_step_move'),
    path('modeles-de-chantier/etapes/<int:pk>/points/ajouter/',
         ve.template_item_create, name='template_item_create'),
    path('modeles-de-chantier/points/<int:pk>/modifier/',
         ve.template_item_edit, name='template_item_edit'),
    path('modeles-de-chantier/points/<int:pk>/supprimer/',
         ve.template_item_delete, name='template_item_delete'),

    # BTP Quotes
    path('devis/', views.quote_list, name='quote_list'),
    path('devis/nouveau/', views.quote_create, name='quote_create'),
    path('devis/<int:pk>/', views.quote_detail, name='quote_detail'),
    path('devis/<int:pk>/modifier/', views.quote_edit, name='quote_edit'),
    # « pdf » n'est pas un entier : cette adresse ne peut pas etre
    # capturee par « devis/<int:pk>/ » juste au-dessus.
    path('devis/<int:pk>/pdf/', views.quote_pdf, name='quote_pdf'),
    path('devis/<int:pk>/supprimer/', views.quote_delete, name='quote_delete'),

    # Situations
    path('situations/', views.situation_list, name='situation_list'),
    path('situations/nouvelle/', views.situation_create, name='situation_create'),
    path('situations/<int:pk>/', views.situation_detail, name='situation_detail'),
    path('situations/<int:pk>/supprimer/', views.situation_delete, name='situation_delete'),

    # Timesheets
    path('pointage/', views.timesheet_list, name='timesheet_list'),
    path('pointage/nouveau/', views.timesheet_create, name='timesheet_create'),

    # â”€â”€â”€ Demandes guidÃ©es â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    path('demandes-guidees/', gq.guided_quote_list, name='guided_quote_list'),
    path('demandes-guidees/<int:pk>/', gq.guided_quote_detail, name='guided_quote_detail'),
    # Photos et pieces deposees par un prospect : refusees par /media/,
    # voir apps/core/media_access.py.
    path('demandes-guidees/<int:pk>/photos/<int:photo_pk>/',
         gq.guided_quote_photo, name='guided_quote_photo'),
    path('demandes-guidees/<int:pk>/pieces/<int:doc_pk>/',
         gq.guided_quote_document_download,
         name='guided_quote_document_download'),
    path('demandes-guidees/<int:pk>/supprimer/', gq.guided_quote_delete,
         name='guided_quote_delete'),
    path('demandes-guidees/<int:pk>/archiver/', gq.guided_quote_archive,
         name='guided_quote_archive'),

    # BibliothÃ¨que de prix Ã©lectricitÃ©
    path('frais-deplacement/', gq.travel_settings, name='travel_settings'),
    path('tarifs-electricite/', gq.price_library_list, name='price_library_list'),
    path('tarifs-electricite/nouveau/', gq.price_library_create, name='price_library_create'),
    path('tarifs-electricite/<int:pk>/modifier/', gq.price_library_edit, name='price_library_edit'),
    path('tarifs-electricite/<int:pk>/supprimer/', gq.price_library_delete, name='price_library_delete'),

    # Dashboard responsable chantier
    path('responsable/', gq.site_manager_dashboard, name='site_manager_dashboard'),

    # Messagerie client (vue ERP)
    path('messages-clients/', gq.client_messages_list, name='client_messages_list'),
    path('messages-clients/<int:pk>/', gq.client_conversation_detail, name='client_conversation_detail'),
    # Mise a la corbeille : la ligne est masquee des deux cotes (ERP et
    # espace client) et reste conservee. POST uniquement.
    path('messages-clients/<int:pk>/supprimer/',
         gq.client_conversation_delete, name='client_conversation_delete'),
    path('messages-clients/<int:pk>/message/<int:message_pk>/supprimer/',
         gq.client_message_delete, name='client_message_delete'),
    # Les pieces jointes ne sont pas servies par /media/ : voir
    # apps/core/media_access.py.
    path('messages-clients/<int:pk>/pieces/<int:piece_pk>/',
         gq.client_message_attachment_download,
         name='client_message_attachment_download'),

    # Heures visibles client
    path('heures-chantiers/', gq.time_entry_list, name='time_entry_list'),
    path('heures/<int:pk>/toggle-visible/', gq.time_entry_toggle_visible, name='time_entry_toggle_visible'),

    # RÃ©serves
    path('reserves/', gq.reservations_list, name='reservations_list'),
    # reservations/ n'est plus servi par /media/ : la vignette passe par
    # une vue bornee a l'entreprise du chantier.
    path('reserves/photos/<int:photo_pk>/', gq.reservation_photo,
         name='reservation_photo'),
    path('reserves/<int:pk>/statut/', gq.reservation_update_status, name='reservation_update_status'),
    path('devis/<int:pk>/envoyer/', views.quote_send, name='quote_send'),
    path('devis/<int:pk>/convertir/', views.quote_convert, name='quote_convert'),
    path('pointages/<int:pk>/', views.timesheet_detail, name='timesheet_detail'),
    path('pointages/<int:pk>/valider/', views.timesheet_validate, name='timesheet_validate'),
    path('pointages/<int:pk>/refuser/', views.timesheet_reject, name='timesheet_reject'),
    path('pointages/valider-selection/', views.timesheet_validate_bulk, name='timesheet_validate_bulk'),

    # Catalogue des materiaux et fournitures
    path('materiaux/', vm.material_list, name='material_list'),
    # Interrogee par la barre de recherche de l'ecran des fournitures :
    # c'est elle qui remplace le catalogue entier ecrit dans la page.
    path('materiaux/recherche/', vm.material_search, name='material_search'),
    path('materiaux/nouveau/', vm.material_create, name='material_create'),
    path('materiaux/<int:pk>/modifier/', vm.material_edit,
         name='material_edit'),
    path('materiaux/<int:pk>/supprimer/', vm.material_delete,
         name='material_delete'),

    # Catalogues web a importer. « catalogues » avant « <int:pk> » n'est pas
    # necessaire ici -- les deux prefixes sont distincts -- mais l'ordre des
    # routes reste le plus lisible groupe par groupe.
    path('catalogues/', vc.catalogue_source_list,
         name='catalogue_source_list'),
    path('catalogues/nouveau/', vc.catalogue_source_create,
         name='catalogue_source_create'),
    path('catalogues/<int:pk>/', vc.catalogue_source_detail,
         name='catalogue_source_detail'),
    path('catalogues/<int:pk>/modifier/', vc.catalogue_source_edit,
         name='catalogue_source_edit'),
    path('catalogues/<int:pk>/supprimer/', vc.catalogue_source_delete,
         name='catalogue_source_delete'),
    path('catalogues/<int:pk>/importer/', vc.catalogue_source_run,
         name='catalogue_source_run'),
    path('catalogues/<int:pk>/deposer/', vc.catalogue_source_upload,
         name='catalogue_source_upload'),
    path('catalogues/<int:pk>/disparus/', vc.catalogue_source_disparus,
         name='catalogue_source_disparus'),

    # Detection assistee : un PDF ou une page, un apercu, et l'on coche.
    path('detection/', vd.catalogue_detection, name='catalogue_detection'),
    path('detection/importer/', vd.catalogue_detection_import,
         name='catalogue_detection_import'),

    # Documents d'un chantier.
    #
    # Le modele ProjectDocument existait, avec dix-huit types et une
    # visibilite client — mais AUCUN ecran ne le servait. Faute de porte,
    # les factures de chantier finissaient dans le module Documents
    # general, melees aux pieces de l'entreprise.
    path('chantiers/<int:project_pk>/documents/',
         vdoc.project_documents, name='project_documents'),
    path('documents/<int:pk>/telecharger/',
         vdoc.project_document_download, name='project_document_download'),
    path('documents/<int:pk>/supprimer/',
         vdoc.project_document_delete, name='project_document_delete'),

    # Fournitures et materiel achetes pour un chantier
    path('chantiers/<int:project_pk>/fournitures/ajouter/',
         vm.project_supply_create, name='project_supply_create'),
    path('fournitures/<int:pk>/modifier/', vm.project_supply_edit,
         name='project_supply_edit'),
    path('fournitures/<int:pk>/supprimer/', vm.project_supply_delete,
         name='project_supply_delete'),
    # Main-d'oeuvre : des heures et un taux, saisis a la main. Le pointage
    # (BTPTimesheet) compte les heures mais ne porte aucun prix.
    path('chantiers/<int:project_pk>/main-doeuvre/ajouter/',
         vm.project_labour_create, name='project_labour_create'),
    path('main-doeuvre/<int:pk>/modifier/', vm.project_labour_edit,
         name='project_labour_edit'),
    path('main-doeuvre/<int:pk>/supprimer/', vm.project_labour_delete,
         name='project_labour_delete'),
    path('chantiers/<int:pk>/reporter-fournitures/',
         vm.project_report_supplies, name='project_report_supplies'),

    # Lignes de devis BTP. « lignes » n'etant pas un entier, ces adresses
    # ne peuvent pas etre capturees par « devis/<int:pk>/ » plus haut.
    path('devis/<int:quote_pk>/lignes/ajouter/', vm.quote_line_create,
         name='quote_line_create'),
    path('devis/lignes/<int:pk>/modifier/', vm.quote_line_edit,
         name='quote_line_edit'),
    path('devis/lignes/<int:pk>/supprimer/', vm.quote_line_delete,
         name='quote_line_delete'),

    # ─── Marges et tarifs ────────────────────────────────────────────────
    #
    # Les charges regulieres de l'entreprise, le debourse annuel prevu et
    # les coefficients de vente par type de travaux. Un seul ecran : les
    # trois ne se lisent pas separement.
    path('marges/', vmg.marges_dashboard, name='marges_dashboard'),
    path('marges/charges/nouvelle/', vmg.charge_create,
         name='charge_create'),
    path('marges/charges/<int:pk>/modifier/', vmg.charge_edit,
         name='charge_edit'),
    path('marges/charges/<int:pk>/supprimer/', vmg.charge_delete,
         name='charge_delete'),
    path('marges/coefficients/nouveau/', vmg.coefficient_create,
         name='coefficient_create'),
    path('marges/coefficients/<int:pk>/modifier/', vmg.coefficient_edit,
         name='coefficient_edit'),
    path('marges/coefficients/<int:pk>/supprimer/', vmg.coefficient_delete,
         name='coefficient_delete'),
    # « appliquer-la-marge » n'etant pas un entier, cette adresse ne peut
    # pas etre capturee par « devis/<int:pk>/ » plus haut.
    path('devis/<int:pk>/appliquer-la-marge/', vmg.quote_appliquer_marge,
         name='quote_appliquer_marge'),
]

