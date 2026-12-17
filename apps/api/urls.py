from django.urls import path
from . import views
from apps.websites import api_neostructura
from apps.configurator import public_api as neo_configurator
from apps.portals import client_api as neo_portal
from apps.ecommerce.api.siecle_api import (
    ProductListView, ProductDetailView, CollectionListView,
    CartValidateView, CreateCheckoutSessionView, StripeWebhookView,
    NewsletterSubscribeView,
    WatchCustomizationOptionsView, WatchValidateCustomizationView, WatchAddCustomToCartView,
)
from apps.ecommerce.api.customer_api import (
    RegisterView, LoginView, LogoutView, MeView,
    CustomerAccountView, CustomerOrdersView,
    CustomerRewardsView, UseRewardView,
    CustomerAffiliateView, CreateAffiliateCodeView,
    GiftCardCheckView, ApplyGiftCardView, ApplyRewardPointsView,
)
from apps.ecommerce.api.siecle_extended_api import (
    SearchView, CategoriesView,
    DropsView, DropRegisterView,
    PacksView, AddPackToCartView,
    LooksView, AddLookToCartView,
    GiftCardDesignsView, CreateGiftCardView,
    IdentityQuizView,
    BeautyQuizView, ShadeFinderView,
    CommunityPostsView,
    WatchConfigurationsView, WatchCertificateView,
)

app_name = 'api'

urlpatterns = [
    # ── SIECLE Store API ─────────────────────────────────────────────────────
    path('siecle/products/',                   ProductListView.as_view(),          name='siecle_products'),
    path('siecle/products/<slug:slug>/',       ProductDetailView.as_view(),        name='siecle_product_detail'),
    path('siecle/collections/',               CollectionListView.as_view(),       name='siecle_collections'),
    path('siecle/cart/validate/',             CartValidateView.as_view(),         name='siecle_cart_validate'),
    path('siecle/cart/apply-gift-card/',      ApplyGiftCardView.as_view(),        name='siecle_apply_gift_card'),
    path('siecle/cart/apply-reward/',         ApplyRewardPointsView.as_view(),    name='siecle_apply_reward'),
    path('siecle/create-checkout-session/',   CreateCheckoutSessionView.as_view(),name='siecle_checkout'),
    path('siecle/stripe/webhook/',            StripeWebhookView.as_view(),        name='siecle_stripe_webhook'),
    # L'ADRESSE DE WEBHOOK PROPRE A UNE BOUTIQUE. Le secret de signature
    # appartient a la boutique, et il faut le connaitre AVANT de pouvoir
    # lire l'evenement : la boutique ne peut donc pas etre deduite du corps
    # de la requete, elle doit etre nommee dans l'adresse. C'est celle-ci
    # qu'on declare dans le tableau de bord Stripe ; la route sans slug
    # ci-dessus ne sert plus que les installations dont les cles vivent
    # encore dans le fichier du serveur.
    path('siecle/stripe/webhook/<slug:slug>/', StripeWebhookView.as_view(),
         name='siecle_stripe_webhook_site'),

    # ── SIECLE Auth ──────────────────────────────────────────────────────────
    path('siecle/auth/register/',             RegisterView.as_view(),             name='siecle_register'),
    path('siecle/auth/login/',                LoginView.as_view(),                name='siecle_login'),
    path('siecle/auth/logout/',               LogoutView.as_view(),               name='siecle_logout'),
    path('siecle/auth/me/',                   MeView.as_view(),                   name='siecle_me'),

    # ── SIECLE Customer ───────────────────────────────────────────────────────
    path('siecle/customer/account/',           CustomerAccountView.as_view(),      name='siecle_customer_account'),
    path('siecle/customer/orders/',            CustomerOrdersView.as_view(),       name='siecle_customer_orders'),
    path('siecle/customer/rewards/',           CustomerRewardsView.as_view(),      name='siecle_customer_rewards'),
    path('siecle/customer/rewards/use/',       UseRewardView.as_view(),            name='siecle_use_reward'),
    path('siecle/customer/affiliate/',         CustomerAffiliateView.as_view(),    name='siecle_customer_affiliate'),
    path('siecle/customer/affiliate/create-code/', CreateAffiliateCodeView.as_view(), name='siecle_create_affiliate_code'),

    # ── SIECLE Gift Cards ─────────────────────────────────────────────────────
    path('siecle/gift-card/<str:code>/',       GiftCardCheckView.as_view(),        name='siecle_gift_card_check'),

    # ── SIECLE Newsletter ─────────────────────────────────────────────────────
    path('siecle/newsletter/',                  NewsletterSubscribeView.as_view(),  name='siecle_newsletter'),

    # ── SIECLE Watch Configurator ─────────────────────────────────────────────
    path('siecle/products/<slug:slug>/customization-options/',
         WatchCustomizationOptionsView.as_view(),    name='siecle_watch_customization_options'),
    path('siecle/products/<slug:slug>/validate-customization/',
         WatchValidateCustomizationView.as_view(),   name='siecle_watch_validate_customization'),
    path('siecle/cart/add-custom-watch/',
         WatchAddCustomToCartView.as_view(),         name='siecle_add_custom_watch'),

    # ── SIECLE Extended ───────────────────────────────────────────────────────
    path('siecle/search/',                           SearchView.as_view(),              name='siecle_search'),
    path('siecle/categories/',                       CategoriesView.as_view(),          name='siecle_categories'),
    path('siecle/drops/',                            DropsView.as_view(),               name='siecle_drops'),
    path('siecle/drops/<int:pk>/register/',          DropRegisterView.as_view(),        name='siecle_drop_register'),
    path('siecle/packs/',                            PacksView.as_view(),               name='siecle_packs'),
    path('siecle/cart/add-pack/',                    AddPackToCartView.as_view(),       name='siecle_add_pack'),
    path('siecle/looks/',                            LooksView.as_view(),               name='siecle_looks'),
    path('siecle/cart/add-look/',                    AddLookToCartView.as_view(),       name='siecle_add_look'),
    path('siecle/giftcards/designs/',                GiftCardDesignsView.as_view(),     name='siecle_giftcard_designs'),
    path('siecle/giftcards/create/',                 CreateGiftCardView.as_view(),      name='siecle_giftcard_create'),
    path('siecle/identity-quiz/',                    IdentityQuizView.as_view(),        name='siecle_identity_quiz'),
    path('siecle/beauty/quiz/',                      BeautyQuizView.as_view(),          name='siecle_beauty_quiz'),
    path('siecle/beauty/shade-finder/',              ShadeFinderView.as_view(),         name='siecle_shade_finder'),
    path('siecle/community/posts/',                  CommunityPostsView.as_view(),      name='siecle_community_posts'),
    path('siecle/customer/watch-configurations/',    WatchConfigurationsView.as_view(), name='siecle_watch_configs'),
    path('siecle/watches/certificate/<str:watch_id>/', WatchCertificateView.as_view(), name='siecle_watch_certificate'),

    # ── NÉOSTRUCTURA (site vitrine) ────────────────────────────────────────────
    path('neostructura/contact/', api_neostructura.contact, name='neostructura_contact'),
    path('neostructura/configurateur/domaines/', neo_configurator.list_domains, name='neostructura_configurator_domains'),
    path('neostructura/configurateur/domaines/<slug:domain_code>/services/', neo_configurator.list_services, name='neostructura_configurator_services'),
    path('neostructura/configurateur/services/<slug:service_code>/questions/', neo_configurator.service_questions, name='neostructura_configurator_questions'),
    path('neostructura/configurateur/estimer/', neo_configurator.estimate, name='neostructura_configurator_estimate'),
    path('neostructura/configurateur/soumettre/', neo_configurator.submit, name='neostructura_configurator_submit'),
    path('neostructura/configurateur/soumettre-projet/', neo_configurator.submit_project, name='neostructura_configurator_submit_project'),
    path('neostructura/configurateur/session/', neo_configurator.session_start, name='neostructura_configurator_session_start'),
    path('neostructura/configurateur/session/<uuid:session_key>/', neo_configurator.session_detail, name='neostructura_configurator_session_detail'),
    path('neostructura/configurateur/session/<uuid:session_key>/lots/', neo_configurator.session_lots, name='neostructura_configurator_session_lots'),
    path('neostructura/configurateur/session/<uuid:session_key>/lots/<int:lot_id>/', neo_configurator.session_lot_detail, name='neostructura_configurator_session_lot_detail'),
    path('neostructura/configurateur/<str:reference>/photos/', neo_configurator.upload_photo, name='neostructura_configurator_upload_photo'),
    path('neostructura/portail/connexion/', neo_portal.portal_login, name='neostructura_portal_login'),
    path('neostructura/portail/deconnexion/', neo_portal.portal_logout, name='neostructura_portal_logout'),
    path('neostructura/portail/moi/', neo_portal.portal_me, name='neostructura_portal_me'),
    path('neostructura/portail/tableau-de-bord/', neo_portal.portal_dashboard, name='neostructura_portal_dashboard'),
]
