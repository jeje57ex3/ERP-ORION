# -*- coding: utf-8 -*-
"""
Transactional emails for web orders.

DEUX CHAMPS QUI N'EXISTAIENT PAS, ET UN COURRIEL QUI NE PARTAIT JAMAIS

Mesure du 17/12/2026 sur `apps/websites/models.py` : `StoreOrder` ne porte
ni `customer` ni `total_ttc`. Cette fonction lisait les deux.

  * `order.customer` levait `AttributeError` des que l'adresse du client
    etait vide -- precisement le cas ou le repli devait servir ;
  * `order.total_ttc`, lui, levait A CHAQUE FOIS, dans la construction du
    corps du message, donc avant tout envoi.

L'appelant -- le webhook Stripe -- enveloppe cet appel dans un
`except Exception: logger.warning(...)`. Le courriel de confirmation ne
partait donc JAMAIS, et la seule trace etait une ligne de journal que
personne ne lisait. Le client payait et ne recevait rien.

L'ECHEC D'ENVOI EST JOURNALISE, PAS AVALE

Le `except Exception: pass` final ne distinguait pas « envoye » de
« refuse par le relais ». Sur cette installation, le repli de messagerie
est un relais local qui ACCEPTE sans remettre : l'ERP affichait donc
« envoye » a tort. Au moins le journal doit dire ce qui s'est passe.
"""
import logging

from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string

logger = logging.getLogger(__name__)


def _marque_de_la_commande(order):
    """La marque sous laquelle ecrire au client.

    Lue sur le site de la commande, et non sur la commande elle-meme :
    `StoreOrder` n'a pas de champ de marque, et le `getattr(order,
    'brand_key', 'siecle')` d'origine renvoyait donc toujours « siecle »,
    y compris pour une commande LUNEA.
    """
    site = getattr(order, 'website', None)
    repere = f'{getattr(site, "slug", "")} {getattr(site, "name", "")}'.lower()
    return 'lunea' if 'lunea' in repere else 'siecle'


def send_order_confirmation(order):
    customer_email = (getattr(order, 'customer_email', '') or '').strip()
    if not customer_email:
        logger.info('Commande %s : aucune adresse client, pas de confirmation.',
                    order.order_number)
        return False

    brand_key = _marque_de_la_commande(order)
    brand_label = 'LUNEA' if brand_key == 'lunea' else 'SIÈCLE'

    template = f'emails/{brand_key}/order_confirmation.html'
    subject = f'{brand_label} — Confirmation de commande {order.order_number}'

    try:
        html_body = render_to_string(template, {
            'order': order,
            'brand_name': brand_label,
        })
    except Exception:
        # Un gabarit absent ne doit pas empecher le message : le corps en
        # texte brut suffit a confirmer la commande.
        html_body = None

    text_body = (
        f'Merci pour votre commande {order.order_number}.\n'
        f'Total : {order.grand_total} €\n'
        f'Statut : Paiement confirmé\n'
    )

    msg = EmailMultiAlternatives(
        subject=subject,
        body=text_body,
        from_email=None,
        to=[customer_email],
    )
    if html_body:
        msg.attach_alternative(html_body, 'text/html')

    try:
        msg.send()
    except Exception as erreur:
        logger.warning('Confirmation de la commande %s non remise : %s',
                       order.order_number, erreur)
        return False
    logger.info('Confirmation de la commande %s remise au relais.',
                order.order_number)
    return True
