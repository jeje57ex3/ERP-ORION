# -*- coding: utf-8 -*-
"""Les campagnes de courriel commercial, une par entreprise.

**CE QUE CE MODULE PERMET.** Composer un courriel commercial depuis l'ERP,
choisir à qui il part, et le faire envoyer automatiquement — à une date, ou
tous les N jours. Chaque entreprise a ses campagnes, ses destinataires et
ses désabonnements : rien n'est partagé.

**POURQUOI PAS DANS `apps/smart_automations`.** Cette app porte un moteur
d'automatisation générique — événement, conditions, actions en JSON — et son
déclencheur « Planifié (CRON) » n'est **appelé par aucune tâche
périodique** : il est décoratif. Surtout, sa forme ne convient pas à une
campagne : pas de liste de destinataires, pas de journal par envoi, et
aucune notion de désabonnement. Les campagnes vivent donc ici, près des
clients qu'elles visent.

**LE DÉSABONNEMENT EST LE CŒUR DE CE MODULE, ET NON UN ORNEMENT.**

Un courriel commercial non sollicité engage l'entreprise qui l'envoie. Le
RGPD exige un moyen de refus simple et gratuit dans **chaque** message, et
tout fournisseur de messagerie traite l'absence de lien de désabonnement
comme un signal de courrier indésirable — le domaine entier finit alors en
liste noire, y compris pour les factures et les devis.

Trois décisions en découlent :

1. **Le refus vit dans sa propre table**, pas dans une case sur la fiche
   client. Il doit survivre à la suppression puis à la recréation d'une
   fiche, et couvrir une adresse qui n'est dans aucune fiche — un prospect,
   un client de portail, quelqu'un à qui on a écrit par erreur. La clé est
   `(entreprise, adresse)`.
2. **Il est opposable sans compte.** Le lien du courriel porte un jeton
   signé et n'exige aucune connexion : demander un mot de passe pour se
   désabonner, c'est ne pas offrir de moyen simple.
3. **Il vaut pour l'entreprise, pas pour l'installation.** Se désabonner
   des offres d'un électricien ne doit pas couper celles d'une autre
   entreprise servie par le même ERP — ce sont deux responsables de
   traitement distincts.
"""

from django.conf import settings
from django.db import models

from apps.core.models import Company

#: Qui recevra la campagne. Volontairement court : trois cibles qu'un
#: exploitant comprend sans explication valent mieux qu'un constructeur de
#: segments que personne n'ouvre.
CIBLE_CHOIX = [
    ('clients_actifs', 'Clients actifs'),
    ('tous_clients', 'Tous les clients, actifs ou non'),
    ('prospects', 'Prospects'),
]

#: À quel rythme. « Une seule fois » couvre l'annonce ponctuelle, les deux
#: autres la lettre d'information.
CADENCE_CHOIX = [
    ('une_fois', 'Une seule fois'),
    ('hebdomadaire', 'Toutes les semaines'),
    ('mensuelle', 'Tous les mois'),
]

JOURS_PAR_CADENCE = {'hebdomadaire': 7, 'mensuelle': 30}

#: Par passage de la tâche. Un envoi en masse qui part d'un coup fait
#: traiter le serveur SMTP comme une source d'indésirables, et une coupure
#: au milieu laisserait la moitié des destinataires sans savoir lesquels.
#: On avance par paquets, et le journal dit où on en est.
TAILLE_DE_PAQUET = 50


class DesabonnementEmail(models.Model):
    """Une adresse qui ne veut plus de courriel commercial de cette entreprise.

    **PAR ENTREPRISE, et c'est juridique autant que technique.** Deux
    entreprises servies par le même ERP sont deux responsables de
    traitement : se désabonner de l'une ne vous retire pas de l'autre.

    **L'ADRESSE EST STOCKÉE EN MINUSCULES** et comparée ainsi. Les adresses
    ne sont pas sensibles à la casse en pratique, et un désabonnement que
    « Jean@exemple.fr » contournerait après « jean@exemple.fr » ne serait
    pas un désabonnement.
    """

    company = models.ForeignKey(
        Company, on_delete=models.CASCADE, related_name='desabonnements_email')
    email = models.EmailField('Adresse')
    motif = models.CharField(
        'Origine', max_length=40, default='lien',
        help_text='« lien » : le destinataire s’est désabonné lui-même. '
                  '« manuel » : un salarié l’a retiré à sa demande.')
    campagne_source = models.CharField(
        'Campagne d’origine', max_length=180, blank=True,
        help_text='Le nom de la campagne qui portait le lien, pour savoir '
                  'ce qui a fait partir ce destinataire.')
    desabonne_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = 'crm'
        verbose_name = 'Désabonnement courriel'
        verbose_name_plural = 'Désabonnements courriel'
        # UNIQUE PAR ENTREPRISE ET PAR ADRESSE : un second clic sur le même
        # lien ne doit pas créer une seconde ligne, ni lever.
        unique_together = [('company', 'email')]
        ordering = ['-desabonne_le']

    def __str__(self):
        return '%s — %s' % (self.email, self.company.name)

    def save(self, *args, **kwargs):
        self.email = (self.email or '').strip().lower()
        return super().save(*args, **kwargs)


class CampagneEmail(models.Model):
    """Un courriel commercial, sa cible et son rythme d'envoi.

    **`actif` NE SIGNIFIE PAS « ENVOYÉ ».** Une campagne se compose, se
    relit, s'essaie sur sa propre adresse, et ne part que lorsqu'on
    l'active. Le défaut est donc faux : rien ne quitte l'ERP parce que
    quelqu'un a enregistré un brouillon.
    """

    company = models.ForeignKey(
        Company, on_delete=models.CASCADE, related_name='campagnes_email')

    nom = models.CharField(
        'Nom interne', max_length=180,
        help_text='Ce que vous lirez dans la liste. N’apparaît pas dans le '
                  'courriel.')
    objet = models.CharField(
        'Objet du courriel', max_length=200,
        help_text='Ce que le destinataire voit avant d’ouvrir.')
    corps = models.TextField(
        'Message',
        help_text='Texte simple. « {prenom} », « {nom} » et « {entreprise} » '
                  'sont remplacés pour chaque destinataire.')

    # ─── Les blocs visuels ─────────────────────────────────────────────────
    #
    # VIDE PAR DÉFAUT, ET C'EST CE QUI PROTÈGE LES CAMPAGNES EXISTANTES.
    # Quand cette liste est vide, l'envoi se fait exactement comme avant :
    # le texte de `corps`, en clair, sans HTML. Elle n'est pas un
    # remplacement de `corps` mais une couche au-dessus : dès qu'elle
    # contient un bloc, le courriel part en deux versions — le HTML
    # fabriqué à partir des blocs, et le texte brut tiré des mêmes blocs.
    #
    # `corps` reste donc utile : c'est la version texte des campagnes qui
    # n'ont pas de blocs, et le brouillon de celles qui en ont.
    #
    # AUCUN HTML N'EST STOCKÉ ICI. Chaque bloc est un dictionnaire de
    # valeurs ({'type': 'titre', 'texte': '…'}), et le HTML est fabriqué à
    # l'envoi par `apps/core/mail_charte.py`, qui échappe tout. C'est ce qui
    # permet d'offrir une mise en forme sans ouvrir une injection dans le
    # courriel des clients de l'exploitant.
    blocs = models.JSONField(
        'Blocs du message', default=list, blank=True,
        help_text='Composés à l’écran. Laissés vides, le courriel part en '
                  'texte simple avec le contenu du champ « Message ».')

    cible = models.CharField(
        'Destinataires', max_length=30, choices=CIBLE_CHOIX,
        default='clients_actifs')
    cadence = models.CharField(
        'Rythme', max_length=20, choices=CADENCE_CHOIX, default='une_fois')

    actif = models.BooleanField(
        'Envoi activé', default=False,
        help_text='Tant que c’est décoché, rien ne part. Relisez et faites '
                  'un essai avant d’activer.')
    prochain_envoi = models.DateTimeField(
        'Prochain envoi', null=True, blank=True,
        help_text='Laissé vide, la campagne part au prochain passage de '
                  'l’automate (toutes les heures).')
    dernier_envoi = models.DateTimeField(
        'Dernier envoi', null=True, blank=True)
    envois_reussis = models.PositiveIntegerField('Courriels partis', default=0)
    envois_echoues = models.PositiveIntegerField('Échecs', default=0)

    creee_par = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='campagnes_email_creees')
    creee_le = models.DateTimeField(auto_now_add=True)
    modifiee_le = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = 'crm'
        verbose_name = 'Campagne de courriel'
        verbose_name_plural = 'Campagnes de courriel'
        ordering = ['-creee_le']

    def __str__(self):
        return '%s (%s)' % (self.nom, self.company.name)

    @property
    def est_recurrente(self):
        return self.cadence in JOURS_PAR_CADENCE

    def resume_de_cible(self):
        return dict(CIBLE_CHOIX).get(self.cible, self.cible)


class EnvoiDeCampagne(models.Model):
    """Un courriel parti, ou refusé, pour une campagne et une adresse.

    **UNE LIGNE PAR DESTINATAIRE, et c'est ce qui rend l'envoi reprenable.**
    La tâche avance par paquets ; sans ce journal, une coupure au milieu
    laisserait l'exploitant sans savoir qui a reçu quoi, et un second
    passage écrirait deux fois aux mêmes.

    C'est aussi ce qui permet de répondre à « ce client dit n'avoir rien
    reçu » autrement que par une supposition.
    """

    campagne = models.ForeignKey(
        CampagneEmail, on_delete=models.CASCADE, related_name='envois')
    email = models.EmailField('Adresse')
    nom_affiche = models.CharField('Destinataire', max_length=200, blank=True)
    succes = models.BooleanField('Parti', default=False)
    motif = models.TextField(
        'Motif de l’échec', blank=True,
        help_text='Le texte rendu par le serveur de courriel, conservé tel '
                  'quel : « échec » sans motif n’apprend rien.')
    envoye_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = 'crm'
        verbose_name = 'Envoi de campagne'
        verbose_name_plural = 'Envois de campagne'
        ordering = ['-envoye_le']
        indexes = [
            # L'index qui compte : la tâche demande « cette adresse a-t-elle
            # déjà reçu cette campagne ? » pour chaque destinataire de chaque
            # paquet. Sans lui, c'est un parcours complet de la table à
            # chaque courriel.
            models.Index(fields=['campagne', 'email'],
                         name='crm_envoi_campagne_email'),
        ]

    def __str__(self):
        return '%s → %s' % (self.campagne.nom, self.email)
