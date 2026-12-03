# -*- coding: utf-8 -*-
"""Les routes des campagnes commerciales.

DEUX ESPACES DE NOMS, ET C'EST VOULU. Les ecrans d'administration vivent
sous « crm_campagnes » et exigent un compte ; la page de desabonnement vit
sous « crm_desabonnement » et n'en exige AUCUN -- le RGPD demande un moyen
de refus simple et gratuit. Les separer rend cette difference lisible dans
les adresses elles-memes, plutot que cachee dans un decorateur.
"""
from django.urls import path

from apps.crm import views_campagnes as v

app_name = 'crm_campagnes'

urlpatterns = [
    path('', v.liste, name='liste'),
    path('nouvelle/', v.editer, name='nouvelle'),
    path('<int:pk>/', v.editer, name='editer'),
    path('<int:pk>/basculer/', v.basculer, name='basculer'),
    path('<int:pk>/essai/', v.essai, name='essai'),
    path('<int:pk>/envois/', v.journal_des_envois, name='journal'),
    path('desabonnes/', v.desabonnes, name='desabonnes'),
]
