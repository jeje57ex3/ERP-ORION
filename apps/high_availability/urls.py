from django.urls import path
from apps.high_availability.health import (
    health_view,
    liaison_view,
    public_health_view,
    vote_view,
)
from apps.high_availability import views

app_name = 'high_availability'

urlpatterns = [
    # ── Points d'entrée entre serveurs ──────────────────────────────────────
    # Pas d'authentification de session : l'appelant est un autre serveur, et
    # il présente la clé de la grappe dans l'en-tête X-Orion-HA-Secret.
    path('ha/health/', health_view, name='health'),
    path('ha/public-health/', public_health_view, name='public_health'),

    # Échange de cartes d'identité : l'appelant dépose la sienne, reçoit celle
    # d'en face. UN SEUL ALLER-RETOUR relie les deux serveurs et échange leurs
    # clés WireGuard. Remplace « /ha/join-check/ », qui ne faisait que valider
    # la réciprocité de la liaison sans rien enregistrer, et laissait donc
    # l'échange de clés à la main.
    path('ha/liaison/', liaison_view, name='liaison'),

    # Voix accordée à un candidat lors d'une bascule automatique. C'est ce
    # point d'entrée qui rend cette bascule sûre : sans majorité, un serveur
    # isolé par une coupure réseau se promouvait sur sa seule vue, en même
    # temps que les autres isolés.
    path('ha/vote/', vote_view, name='vote'),

    # ── Interface Super Admin ───────────────────────────────────────────────
    path('orion-admin/ha/settings/', views.ha_settings_view, name='admin_settings'),
    path('orion-admin/ha/liaison/', views.ha_liaison_view, name='admin_liaison'),
    path('orion-admin/ha/repartition/', views.ha_repartition_view, name='admin_repartition'),
    path('orion-admin/ha/reseau-prive/', views.ha_mesh_view, name='admin_mesh'),
    path('orion-admin/ha/nodes/', views.ha_nodes_view, name='admin_nodes'),
    path('orion-admin/ha/nodes/<int:pk>/', views.ha_node_detail_view, name='admin_node_detail'),
    path('orion-admin/ha/replication/', views.ha_replication_view, name='admin_replication'),
    path('orion-admin/ha/failover/', views.ha_failover_view, name='admin_failover'),
    path('orion-admin/ha/failover/run/', views.ha_run_failover_view, name='admin_run_failover'),
    path('orion-admin/ha/events/', views.ha_events_view, name='admin_events'),
    path('orion-admin/ha/check-nodes/', views.ha_check_nodes_view, name='admin_check_nodes'),
]
