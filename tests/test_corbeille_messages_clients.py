# -*- coding: utf-8 -*-
"""Supprimer un message client : on MASQUE, on n'efface pas.

CE QUE « SUPPRIMER » VEUT DIRE ICI

Un echange avec un client peut etre reclame en cas de litige : ce qu'on a
promis, et quand. Le bouton date donc le retrait et garde qui l'a fait,
exactement comme la corbeille des photos de chantier. Rien ne quitte la
base.

LE PIEGE CENTRAL : DEUX COTES, UNE SEULE DONNEE

Les memes lignes sont lues par l'ERP ET par l'espace client. Masquer d'un
seul cote serait le PIRE resultat : l'entreprise croirait avoir retire un
message que le client continue de lire. Ce fichier NOMME donc chaque point
de lecture, et echoue si l'un est oublie :

  ERP   -- apps/btp/guided_quote_erp_views.py
          . le compteur du tableau de bord chef de chantier
          . la liste des conversations
          . le detail d'une conversation, et ses messages
          . le telechargement d'une piece jointe
  CLIENT -- apps/portals/client_views.py
          . le compteur de non-lus du tableau de bord
          . les conversations sur la fiche du chantier
          . la liste des conversations
          . le marquage comme lu
          . le detail d'une conversation, et ses messages
          . le telechargement d'une piece jointe

Et un piege a part, qui ne se voit dans aucune liste : l'envoi d'un
nouveau message par le client passait par `get_or_create` sur le sujet. Une
conversation retiree portant le meme sujet aurait ete RESSUSCITEE, et le
message aurait atterri dans un fil que plus aucun ecran n'affiche.
"""
from datetime import date

import pytest
from django.urls import reverse

pytestmark = pytest.mark.django_db


# ─── Le decor ────────────────────────────────────────────────────────────────

def _entreprise(nom, slug):
    from apps.core.models import Company
    return Company.objects.create(name=nom, slug=slug)


def _salarie(client, django_user_model, entreprise, nom):
    personne = django_user_model.objects.create_user(
        username=f'salarie-{nom}', password='motdepasse-jetable')
    personne.profile.companies.add(entreprise)
    personne.profile.current_company = entreprise
    personne.profile.save()
    client.force_login(personne)
    return personne


def _chantier_et_client(client_web, django_user_model, entreprise, courriel,
                        nom='Martin'):
    """Un chantier, son client CRM, et un navigateur connecte au portail."""
    from apps.btp.models import BTPProject
    from apps.crm.models import Customer
    from apps.portals.models import ClientPortalAccount

    utilisateur = django_user_model.objects.create_user(
        username=courriel, email=courriel, password='motdepasse-jetable')
    ClientPortalAccount.objects.create(
        company=entreprise, user=utilisateur, email=courriel,
        first_name='Paul', last_name=nom, can_message=True)
    acheteur = Customer.objects.create(
        company=entreprise, name=nom, email=courriel)
    chantier = BTPProject.objects.create(
        company=entreprise, name=f'Chantier {nom}', customer=acheteur,
        start_date=date(2026, 3, 2))

    navigateur = client_web.__class__()
    navigateur.force_login(utilisateur)
    return chantier, navigateur


def _conversation(chantier, sujet='Fuite au sous-sol', nb_messages=2):
    from apps.btp.models import ClientConversation, ClientMessage
    conv = ClientConversation.objects.create(
        project=chantier, subject=sujet, unread_by_manager=1)
    messages = [
        ClientMessage.objects.create(
            conversation=conv, sender_name='Paul Martin',
            is_from_client=True, content=f'Message numero {i}')
        for i in range(nb_messages)
    ]
    return conv, messages


# ─── 1. Masquer, et non effacer ──────────────────────────────────────────────

def test_la_conversation_reste_en_base_avec_qui_l_a_retiree(
        client, django_user_model):
    """MASQUER, ET NON EFFACER.

    C'est tout l'interet du choix : la ligne quitte les ecrans mais reste
    reclamable. Sans la trace de l'auteur et de la date, le retrait serait
    irreprochable a personne.
    """
    from apps.btp.models import ClientConversation
    entreprise = _entreprise('Martin SA', 'martin-trace')
    chantier, _ = _chantier_et_client(client, django_user_model, entreprise,
                                      'paul@exemple.test')
    conv, _ = _conversation(chantier)
    personne = _salarie(client, django_user_model, entreprise, 'trace')

    reponse = client.post(
        reverse('btp:client_conversation_delete', args=[conv.pk]))

    assert reponse.status_code == 302
    conv.refresh_from_db()
    assert ClientConversation.objects.filter(pk=conv.pk).exists()
    assert conv.corbeille_le is not None
    assert conv.corbeille_par == personne


def test_les_messages_de_la_conversation_restent_eux_aussi(
        client, django_user_model):
    """Retirer la conversation ne detruit pas ses messages.

    Ils deviennent inatteignables par l'ecran -- la conversation qui les
    porte est masquee -- mais l'echange reste entier en base.
    """
    from apps.btp.models import ClientMessage
    entreprise = _entreprise('Martin SA', 'martin-msg-restent')
    chantier, _ = _chantier_et_client(client, django_user_model, entreprise,
                                      'paul@exemple.test')
    conv, messages = _conversation(chantier, nb_messages=3)
    _salarie(client, django_user_model, entreprise, 'msg-restent')

    client.post(reverse('btp:client_conversation_delete', args=[conv.pk]))

    assert ClientMessage.objects.filter(conversation=conv).count() == 3


def test_un_message_retire_reste_en_base(client, django_user_model):
    from apps.btp.models import ClientMessage
    entreprise = _entreprise('Martin SA', 'martin-un-msg')
    chantier, _ = _chantier_et_client(client, django_user_model, entreprise,
                                      'paul@exemple.test')
    conv, messages = _conversation(chantier)
    personne = _salarie(client, django_user_model, entreprise, 'un-msg')

    reponse = client.post(reverse('btp:client_message_delete',
                                  args=[conv.pk, messages[0].pk]))

    assert reponse.status_code == 302
    retire = ClientMessage.objects.get(pk=messages[0].pk)
    assert retire.corbeille_le is not None
    assert retire.corbeille_par == personne


# ─── 2. Les lecteurs de l'ERP ────────────────────────────────────────────────

def test_erp_la_conversation_quitte_la_liste(client, django_user_model):
    entreprise = _entreprise('Martin SA', 'martin-liste-erp')
    chantier, _ = _chantier_et_client(client, django_user_model, entreprise,
                                      'paul@exemple.test')
    conv, _ = _conversation(chantier)
    _salarie(client, django_user_model, entreprise, 'liste-erp')

    # On vise le LIEN de la conversation, et non son sujet : le bandeau de
    # confirmation cite le sujet, et le chercher dans la page ferait
    # echouer un retrait parfaitement effectue. Constate en ecrivant ce
    # test.
    lien = reverse('btp:client_conversation_detail', args=[conv.pk])

    avant = client.get(reverse('btp:client_messages_list')).content.decode()
    assert lien in avant, (
        'garde-fou : si la conversation n est pas listee au depart, sa '
        'disparition ne prouve rien')

    client.post(reverse('btp:client_conversation_delete', args=[conv.pk]))

    apres = client.get(reverse('btp:client_messages_list')).content.decode()
    assert lien not in apres


def test_erp_la_conversation_retiree_repond_404(client, django_user_model):
    """404 et non une page vide : l'adresse reste devinable, et un ecran
    ouvert sur rien ferait croire a une panne."""
    entreprise = _entreprise('Martin SA', 'martin-404-erp')
    chantier, _ = _chantier_et_client(client, django_user_model, entreprise,
                                      'paul@exemple.test')
    conv, _ = _conversation(chantier)
    _salarie(client, django_user_model, entreprise, '404-erp')

    client.post(reverse('btp:client_conversation_delete', args=[conv.pk]))

    reponse = client.get(
        reverse('btp:client_conversation_detail', args=[conv.pk]))
    assert reponse.status_code == 404


def test_erp_le_message_retire_quitte_le_fil(client, django_user_model):
    entreprise = _entreprise('Martin SA', 'martin-fil-erp')
    chantier, _ = _chantier_et_client(client, django_user_model, entreprise,
                                      'paul@exemple.test')
    conv, messages = _conversation(chantier)
    _salarie(client, django_user_model, entreprise, 'fil-erp')

    client.post(reverse('btp:client_message_delete',
                        args=[conv.pk, messages[0].pk]))

    html = client.get(
        reverse('btp:client_conversation_detail', args=[conv.pk])
    ).content.decode()
    assert 'Message numero 0' not in html
    assert 'Message numero 1' in html, (
        'retirer un message ne doit pas emporter les autres')


def test_erp_le_compteur_du_tableau_de_bord_ignore_la_corbeille(
        client, django_user_model):
    """Sans ce filtre, le tableau de bord annoncerait durablement un
    message non lu qu'aucun ecran ne peut plus ouvrir."""
    entreprise = _entreprise('Martin SA', 'martin-kpi')
    chantier, _ = _chantier_et_client(client, django_user_model, entreprise,
                                      'paul@exemple.test')
    conv, _ = _conversation(chantier)
    _salarie(client, django_user_model, entreprise, 'kpi')

    avant = client.get(reverse('btp:site_manager_dashboard'))
    assert avant.context['kpis']['unread_messages'] == 1, (
        'garde-fou : si le compteur est deja a zero, le filtre ne prouve '
        'rien')

    client.post(reverse('btp:client_conversation_delete', args=[conv.pk]))

    apres = client.get(reverse('btp:site_manager_dashboard'))
    assert apres.context['kpis']['unread_messages'] == 0


# ─── 3. Les lecteurs de l'espace client ──────────────────────────────────────

def test_client_la_conversation_retiree_disparait_de_son_espace(
        client, django_user_model):
    """LE PIRE RESULTAT SERAIT ICI.

    Masquer cote ERP seulement laisserait le client lire ce que
    l'entreprise croit avoir retire.
    """
    entreprise = _entreprise('Martin SA', 'martin-portail')
    chantier, navigateur = _chantier_et_client(
        client, django_user_model, entreprise, 'paul@exemple.test')
    conv, _ = _conversation(chantier)

    adresse = reverse('client_portal:project_messages', args=[chantier.pk])
    avant = navigateur.get(adresse).content.decode()
    assert conv.subject in avant, (
        'garde-fou : si le client ne voit pas la conversation au depart, '
        'sa disparition ne prouve rien')

    _salarie(client, django_user_model, entreprise, 'portail')
    client.post(reverse('btp:client_conversation_delete', args=[conv.pk]))

    apres = navigateur.get(adresse).content.decode()
    assert conv.subject not in apres


def test_client_la_conversation_retiree_repond_404_dans_son_espace(
        client, django_user_model):
    entreprise = _entreprise('Martin SA', 'martin-portail-404')
    chantier, navigateur = _chantier_et_client(
        client, django_user_model, entreprise, 'paul@exemple.test')
    conv, _ = _conversation(chantier)
    _salarie(client, django_user_model, entreprise, 'portail-404')
    client.post(reverse('btp:client_conversation_delete', args=[conv.pk]))

    reponse = navigateur.get(reverse('client_portal:conversation_detail',
                                     args=[chantier.pk, conv.pk]))
    assert reponse.status_code == 404


def test_client_le_message_retire_disparait_de_son_fil(client,
                                                       django_user_model):
    entreprise = _entreprise('Martin SA', 'martin-portail-msg')
    chantier, navigateur = _chantier_et_client(
        client, django_user_model, entreprise, 'paul@exemple.test')
    conv, messages = _conversation(chantier)
    _salarie(client, django_user_model, entreprise, 'portail-msg')
    client.post(reverse('btp:client_message_delete',
                        args=[conv.pk, messages[0].pk]))

    html = navigateur.get(reverse('client_portal:conversation_detail',
                                  args=[chantier.pk, conv.pk])).content.decode()
    assert 'Message numero 0' not in html
    assert 'Message numero 1' in html


def test_client_la_fiche_du_chantier_ignore_la_conversation_retiree(
        client, django_user_model):
    """CE TEST A D ABORD PASSE A VIDE, ET LA MUTATION L A REVELE.

    Il cherchait le SUJET de la conversation dans la page. Or cette page
    n'affiche qu'un COMPTE (« 1 conversation ») : le sujet n'y figure
    jamais, si bien que le test restait vert meme en retirant le filtre.
    On compte donc, et on lit le texte rendu.
    """
    entreprise = _entreprise('Martin SA', 'martin-portail-fiche')
    chantier, navigateur = _chantier_et_client(
        client, django_user_model, entreprise, 'paul@exemple.test')
    conv, _ = _conversation(chantier)

    adresse = reverse('client_portal:project_detail', args=[chantier.pk])
    avant = navigateur.get(adresse)
    assert len(avant.context['conversations']) == 1, (
        'garde-fou : sans conversation au depart, sa disparition ne '
        'prouve rien')
    assert '1 conversation' in avant.content.decode()

    _salarie(client, django_user_model, entreprise, 'portail-fiche')
    client.post(reverse('btp:client_conversation_delete', args=[conv.pk]))

    apres = navigateur.get(adresse)
    assert apres.status_code == 200
    assert len(apres.context['conversations']) == 0
    assert '0 conversation' in apres.content.decode()


def test_client_le_compteur_de_non_lus_ignore_la_corbeille(client,
                                                           django_user_model):
    from apps.btp.models import ClientConversation
    entreprise = _entreprise('Martin SA', 'martin-portail-kpi')
    chantier, navigateur = _chantier_et_client(
        client, django_user_model, entreprise, 'paul@exemple.test')
    conv, _ = _conversation(chantier)
    ClientConversation.objects.filter(pk=conv.pk).update(unread_by_client=2)

    avant = navigateur.get(reverse('client_portal:dashboard'))
    assert avant.context['unread_messages'] == 1, (
        'garde-fou : si le compteur est deja a zero, le filtre ne prouve '
        'rien')

    _salarie(client, django_user_model, entreprise, 'portail-kpi')
    client.post(reverse('btp:client_conversation_delete', args=[conv.pk]))

    apres = navigateur.get(reverse('client_portal:dashboard'))
    assert apres.context['unread_messages'] == 0


# ─── 4. Les pieces jointes suivent le message ────────────────────────────────

def _piece_jointe(message, nom='plan.txt'):
    from django.core.files.uploadedfile import SimpleUploadedFile
    from apps.btp.models import MessageAttachment
    return MessageAttachment.objects.create(
        message=message, name=nom,
        file=SimpleUploadedFile(nom, b'contenu', content_type='text/plain'))


def test_la_piece_jointe_d_un_message_retire_n_est_plus_telechargeable(
        client, django_user_model):
    """Une adresse de telechargement est un acces direct.

    Sans ce filtre, la piece jointe d'un message retire resterait
    atteignable par son URL -- ce que l'ecran ne montre plus, mais que le
    lien livre quand meme.
    """
    entreprise = _entreprise('Martin SA', 'martin-piece')
    chantier, navigateur = _chantier_et_client(
        client, django_user_model, entreprise, 'paul@exemple.test')
    conv, messages = _conversation(chantier)
    piece = _piece_jointe(messages[0])
    _salarie(client, django_user_model, entreprise, 'piece')

    adresse_erp = reverse('btp:client_message_attachment_download',
                          args=[conv.pk, piece.pk])
    assert client.get(adresse_erp).status_code == 200, (
        'garde-fou : si la piece n est pas telechargeable au depart, son '
        'refus ensuite ne prouve rien')

    client.post(reverse('btp:client_message_delete',
                        args=[conv.pk, messages[0].pk]))

    assert client.get(adresse_erp).status_code == 404
    assert navigateur.get(
        reverse('client_portal:message_attachment_download',
                args=[chantier.pk, conv.pk, piece.pk])).status_code == 404


# ─── 5. Le piege du sujet ressuscite ─────────────────────────────────────────

def test_un_nouveau_message_ne_ressuscite_pas_une_conversation_retiree(
        client, django_user_model):
    """LE PIEGE QUI NE SE VOIT DANS AUCUNE LISTE.

    L'envoi passait par `get_or_create(project, subject)`. Une conversation
    retiree portant le meme sujet aurait ete reprise telle quelle : le
    message du client serait tombe dans un fil que plus aucun ecran
    n'affiche -- ni le sien, ni celui de l'entreprise. Le message aurait
    disparu sans que personne ne sache pourquoi.
    """
    from apps.btp.models import ClientConversation
    entreprise = _entreprise('Martin SA', 'martin-ressuscite')
    chantier, navigateur = _chantier_et_client(
        client, django_user_model, entreprise, 'paul@exemple.test')
    conv, _ = _conversation(chantier, sujet='Fuite au sous-sol')
    _salarie(client, django_user_model, entreprise, 'ressuscite')
    client.post(reverse('btp:client_conversation_delete', args=[conv.pk]))

    navigateur.post(
        reverse('client_portal:project_messages', args=[chantier.pk]),
        {'subject': 'Fuite au sous-sol', 'content': 'Toujours pas repare'})

    retiree = ClientConversation.objects.get(pk=conv.pk)
    assert retiree.corbeille_le is not None, (
        'la conversation retiree a ete reprise au lieu d en ouvrir une '
        'nouvelle')
    neuve = ClientConversation.objects.filter(
        project=chantier, corbeille_le__isnull=True).first()
    assert neuve is not None, 'aucune conversation visible apres l envoi'
    assert neuve.pk != conv.pk
    assert neuve.messages.filter(
        content='Toujours pas repare').exists()


# ─── 6. Le bouton lui-meme ───────────────────────────────────────────────────

def test_le_bouton_est_sur_la_liste_des_conversations(client,
                                                      django_user_model):
    entreprise = _entreprise('Martin SA', 'martin-bouton-liste')
    chantier, _ = _chantier_et_client(client, django_user_model, entreprise,
                                      'paul@exemple.test')
    conv, _ = _conversation(chantier)
    _salarie(client, django_user_model, entreprise, 'bouton-liste')

    html = client.get(reverse('btp:client_messages_list')).content.decode()

    assert reverse('btp:client_conversation_delete', args=[conv.pk]) in html


def test_le_bouton_est_sur_chaque_message_du_fil(client, django_user_model):
    entreprise = _entreprise('Martin SA', 'martin-bouton-fil')
    chantier, _ = _chantier_et_client(client, django_user_model, entreprise,
                                      'paul@exemple.test')
    conv, messages = _conversation(chantier)
    _salarie(client, django_user_model, entreprise, 'bouton-fil')

    html = client.get(
        reverse('btp:client_conversation_detail', args=[conv.pk])
    ).content.decode()

    for message in messages:
        assert reverse('btp:client_message_delete',
                       args=[conv.pk, message.pk]) in html


def test_le_bouton_de_la_liste_n_est_pas_dans_le_lien_de_la_ligne(
        client, django_user_model):
    """Un <form> place DANS un <a> est invalide, et le clic partirait sur la
    conversation au lieu de soumettre. On regarde les octets rendus."""
    entreprise = _entreprise('Martin SA', 'martin-imbrique')
    chantier, _ = _chantier_et_client(client, django_user_model, entreprise,
                                      'paul@exemple.test')
    conv, _ = _conversation(chantier)
    _salarie(client, django_user_model, entreprise, 'imbrique')

    html = client.get(reverse('btp:client_messages_list')).content.decode()
    position = html.index(
        reverse('btp:client_conversation_delete', args=[conv.pk]))
    avant = html[:position]

    assert avant.count('<a ') == avant.count('</a>'), (
        'le formulaire de suppression est a l interieur d un <a> encore '
        'ouvert')


@pytest.mark.parametrize('gabarit', [
    'templates/btp/client_messages_list.html',
    'templates/btp/client_conversation_detail.html',
])
def test_aucune_apostrophe_ne_casse_le_confirm(gabarit):
    """Une apostrophe droite dans un `confirm('...')` referme la chaine
    JavaScript au milieu, et le bouton cesse de fonctionner -- sans erreur
    visible ailleurs que dans la console. Defaut deja rencontre ici."""
    import io
    import re

    source = io.open(gabarit, encoding='utf-8').read()
    confirms = re.findall(r"confirm\(\s*'(.*?)'\s*\)", source, re.S)
    assert confirms, f'garde-fou : aucun confirm trouve dans {gabarit}'
    for argument in confirms:
        texte = re.sub(r'\{%.*?%\}|\{\{.*?\}\}', '', argument, flags=re.S)
        assert "'" not in texte, f'{gabarit} : {argument[:80]!r}'


# ─── 7. Ce que la suppression refuse ─────────────────────────────────────────

def test_la_suppression_refuse_un_GET(client, django_user_model):
    """Un GET destructeur se declenche au survol, a l'indexation ou au
    passage d'un antivirus."""
    from apps.btp.models import ClientConversation
    entreprise = _entreprise('Martin SA', 'martin-get')
    chantier, _ = _chantier_et_client(client, django_user_model, entreprise,
                                      'paul@exemple.test')
    conv, messages = _conversation(chantier)
    _salarie(client, django_user_model, entreprise, 'get')

    assert client.get(reverse('btp:client_conversation_delete',
                              args=[conv.pk])).status_code == 405
    assert client.get(reverse('btp:client_message_delete',
                              args=[conv.pk, messages[0].pk])).status_code == 405
    assert ClientConversation.objects.get(pk=conv.pk).corbeille_le is None


def test_on_ne_retire_pas_la_conversation_d_une_autre_societe(
        client, django_user_model):
    from apps.btp.models import ClientConversation
    nous = _entreprise('Nous', 'nous-cloison')
    eux = _entreprise('Eux', 'eux-cloison')
    chantier_voisin, _ = _chantier_et_client(
        client, django_user_model, eux, 'voisin@exemple.test', nom='Voisin')
    conv, messages = _conversation(chantier_voisin)
    _salarie(client, django_user_model, nous, 'cloison')

    assert client.post(reverse('btp:client_conversation_delete',
                              args=[conv.pk])).status_code == 404
    assert client.post(reverse('btp:client_message_delete',
                              args=[conv.pk, messages[0].pk])).status_code == 404
    assert ClientConversation.objects.get(pk=conv.pk).corbeille_le is None


def test_retirer_deux_fois_la_meme_conversation_repond_404(
        client, django_user_model):
    """La premiere date de retrait ne doit pas etre reecrite par un second
    envoi -- un double clic, ou un bouton Precedent."""
    from apps.btp.models import ClientConversation
    entreprise = _entreprise('Martin SA', 'martin-deux-fois')
    chantier, _ = _chantier_et_client(client, django_user_model, entreprise,
                                      'paul@exemple.test')
    conv, _ = _conversation(chantier)
    _salarie(client, django_user_model, entreprise, 'deux-fois')

    client.post(reverse('btp:client_conversation_delete', args=[conv.pk]))
    premiere_date = ClientConversation.objects.get(pk=conv.pk).corbeille_le

    reponse = client.post(
        reverse('btp:client_conversation_delete', args=[conv.pk]))

    assert reponse.status_code == 404
    assert ClientConversation.objects.get(
        pk=conv.pk).corbeille_le == premiere_date
