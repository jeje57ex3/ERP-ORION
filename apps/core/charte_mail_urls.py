# -*- coding: utf-8 -*-
"""Routes de la charte des courriels.

Relatives : le préfixe « erp/charte-email/ » est porté au point de montage
dans erp_btp/urls.py, comme pour apps/core/mail_urls.py.

PAS SOUS « orion-admin/ », À LA DIFFÉRENCE DES RÉGLAGES D'ENVOI. Le serveur
SMTP est unique pour l'appliance et ne concerne que le superadmin ; la
charte appartient à UNE entreprise, et chacune a la sienne. Les mettre au
même endroit aurait donné à penser qu'il n'y en a qu'une.
"""
from django.urls import path

from apps.core import views_charte_mail

app_name = 'core_charte_mail'

urlpatterns = [
    path('', views_charte_mail.charte_email_view, name='charte'),
    path('apercu/', views_charte_mail.apercu_charte_view, name='apercu'),
    path('essai/', views_charte_mail.essai_charte_view, name='essai'),
]
