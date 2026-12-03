# -*- coding: utf-8 -*-
"""La page publique de desabonnement.

MONTEE A LA RACINE ET NON SOUS /crm/, pour que l'adresse du lien reste
courte dans un courriel : plusieurs clients de messagerie coupent les
longues URL, et un lien tronque est un desabonnement impossible.

Sans authentification, a dessein : voir `views_campagnes.retirer`.
"""
from django.urls import path

from apps.crm import views_campagnes as v

app_name = 'crm_desabonnement'

urlpatterns = [
    path('<str:jeton>/', v.retirer, name='retirer'),
]
