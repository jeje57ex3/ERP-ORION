# -*- coding: utf-8 -*-
"""La charte graphique des courriels, une par entreprise.

POURQUOI CE MODÈLE EXISTE

Les couleurs des courriels étaient ÉCRITES EN DUR dans chaque gabarit :
`#1C120A` et `#D4A843` dans `templates/client_portal/emails/`, d'autres
valeurs dans les deux confirmations de commande. Changer l'apparence d'un
courriel demandait donc de modifier un fichier du dépôt, de le pousser et
d'attendre une mise à jour — c'est-à-dire exactement ce que
`ReglagesMail` a corrigé pour le serveur d'envoi, mais laissé en place pour
l'apparence.

Et comme chaque gabarit portait ses propres valeurs, une entreprise n'avait
aucun moyen d'avoir SES couleurs : toutes recevaient celles de la première
marque pour laquelle le gabarit avait été écrit.

DEUX RÈGLES QUI COMMANDENT TOUT LE RESTE

1. **Rien n'est obligatoire.** Chaque couleur laissée vide retombe sur celle
   de l'entreprise (`Company.primary_color` et ses deux voisines), déjà
   saisies ailleurs. Une charte vide rend donc un courriel correct, et
   personne n'est obligé de remplir trente champs pour envoyer un message.

2. **Aucune police web.** Gmail, Outlook et Apple Mail ignorent `@font-face`
   et la majorité des `<link>` : une police web donnerait un rendu
   impeccable à l'écran de conception et un rendu de repli chez le
   destinataire. Les quatre choix proposés sont des piles de polices
   présentes sur les systèmes, ce qui est la seule façon d'obtenir le même
   rendu partout.

LES FORMES SONT DES NOMBRES, PAS DES CLASSES CSS. Un courriel ne peut pas
compter sur une feuille de style : tout est en style en ligne, et les coins
arrondis s'écrivent `border-radius:16px` dans l'attribut. Les champs portent
donc des pixels, que le moteur de rendu recopie.
"""
from django.db import models

#: Les piles de polices, par nom lisible. La valeur est recopiée telle
#: quelle dans l'attribut `style` : elle doit donc rester une liste de
#: polices système, jamais un nom de police web.
POLICES_COURRIEL = [
    ('systeme', 'Système (recommandé)'),
    ('sans', 'Sans empattement (Arial)'),
    ('serif', 'Avec empattements (Georgia)'),
    ('mono', 'Largeur fixe (Courier)'),
]

PILES_DE_POLICES = {
    'systeme': ("-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,"
                "Helvetica,Arial,sans-serif"),
    'sans': 'Arial,Helvetica,sans-serif',
    'serif': "Georgia,'Times New Roman',Times,serif",
    'mono': "'Courier New',Courier,monospace",
}

#: Où se place le logo dans l'en-tête. « aucun » couvre le cas d'une
#: entreprise qui n'en a pas et ne veut pas d'un cadre vide.
POSITIONS_LOGO = [
    ('centre', 'Centré'),
    ('gauche', 'À gauche'),
    ('droite', 'À droite'),
    ('aucun', 'Ne pas afficher de logo'),
]

ALIGNEMENTS = [
    ('left', 'À gauche'),
    ('center', 'Centré'),
]


class CharteEmail(models.Model):
    """L'apparence des courriels d'UNE entreprise.

    Une ligne par entreprise, créée à la demande. `charte_de()` dans
    `apps/core/mail_charte.py` rend une instance NON ENREGISTRÉE quand la
    ligne n'existe pas : composer un courriel ne doit pas écrire en base,
    sinon un envoi déclenché par une tâche de fond créerait des lignes au
    fil de l'eau, et le premier envoi d'une entreprise serait plus lent que
    les suivants sans raison visible.
    """

    company = models.OneToOneField(
        'core.Company', on_delete=models.CASCADE,
        related_name='charte_email', verbose_name='Entreprise',
    )

    # ─── L'en-tête et le logo ───────────────────────────────────────────────
    afficher_entete = models.BooleanField(
        'Afficher un en-tête', default=True,
        help_text='Décoché, le courriel commence directement par son '
                  'contenu — utile pour un message qui doit ressembler à un '
                  'courriel personnel.',
    )
    logo = models.ImageField(
        'Logo du courriel', upload_to='charte_email/logos/',
        blank=True, null=True,
        help_text='Laissé vide, le logo de l’entreprise est utilisé. Un '
                  'PNG sur fond transparent fonctionne mieux sur un en-tête '
                  'coloré.',
    )
    logo_position = models.CharField(
        'Emplacement du logo', max_length=10,
        choices=POSITIONS_LOGO, default='centre',
    )
    logo_hauteur = models.PositiveIntegerField(
        'Hauteur du logo (pixels)', default=44,
        help_text='La largeur suit. Au-delà de 60 pixels, l’en-tête occupe '
                  'une part notable de l’aperçu des messageries mobiles.',
    )
    entete_titre = models.CharField(
        'Titre de l’en-tête', max_length=120, blank=True,
        help_text='Laissé vide, le nom de l’entreprise est utilisé. Mettez '
                  'un espace seul pour n’afficher aucun titre.',
    )
    entete_sous_titre = models.CharField(
        'Sous-titre de l’en-tête', max_length=160, blank=True,
    )

    # ─── Les couleurs ───────────────────────────────────────────────────────
    #
    # TOUTES VIDES PAR DÉFAUT, et c'est volontaire : une chaîne vide veut
    # dire « prends celle de l'entreprise ». Un défaut en dur ici aurait
    # figé la couleur du jour où la charte a été créée, et une entreprise
    # qui change sa couleur primaire ne l'aurait pas vue dans ses courriels.
    couleur_entete = models.CharField(
        'Fond de l’en-tête', max_length=7, blank=True,
        help_text='Vide : couleur secondaire de l’entreprise.',
    )
    couleur_entete_texte = models.CharField(
        'Texte de l’en-tête', max_length=7, blank=True,
        help_text='Vide : blanc, ou noir si le fond est clair — calculé sur '
                  'la luminosité du fond.',
    )
    couleur_fond = models.CharField(
        'Fond de la page', max_length=7, blank=True,
        help_text='Vide : gris très clair. C’est la couleur autour de la '
                  'carte, visible sur grand écran.',
    )
    couleur_carte = models.CharField(
        'Fond du contenu', max_length=7, blank=True,
        help_text='Vide : blanc.',
    )
    couleur_texte = models.CharField(
        'Texte courant', max_length=7, blank=True,
    )
    couleur_titre = models.CharField(
        'Titres', max_length=7, blank=True,
        help_text='Vide : couleur secondaire de l’entreprise.',
    )
    couleur_lien = models.CharField(
        'Liens', max_length=7, blank=True,
        help_text='Vide : couleur primaire de l’entreprise.',
    )
    couleur_bouton = models.CharField(
        'Fond des boutons', max_length=7, blank=True,
        help_text='Vide : couleur primaire de l’entreprise.',
    )
    couleur_bouton_texte = models.CharField(
        'Texte des boutons', max_length=7, blank=True,
    )
    couleur_bordure = models.CharField(
        'Bordures et séparateurs', max_length=7, blank=True,
    )

    # ─── Les formes ─────────────────────────────────────────────────────────
    largeur_max = models.PositiveIntegerField(
        'Largeur du contenu (pixels)', default=600,
        help_text='600 est la valeur sûre : au-delà, Outlook sur Windows '
                  'coupe la carte au lieu de la réduire.',
    )
    rayon_carte = models.PositiveIntegerField(
        'Arrondi de la carte (pixels)', default=16,
        help_text='0 pour des angles droits.',
    )
    rayon_bouton = models.PositiveIntegerField(
        'Arrondi des boutons (pixels)', default=10,
        help_text='Mettez une grande valeur, 999 par exemple, pour un '
                  'bouton en forme de pilule.',
    )
    rayon_image = models.PositiveIntegerField(
        'Arrondi des images (pixels)', default=12,
    )
    bouton_pleine_largeur = models.BooleanField(
        'Boutons sur toute la largeur', default=False,
    )
    bordure_carte = models.BooleanField(
        'Bordure autour de la carte', default=False,
    )
    ombre_carte = models.BooleanField(
        'Ombre sous la carte', default=True,
        help_text='Ignorée par Outlook, qui ne connaît pas box-shadow : le '
                  'courriel reste correct, simplement plus plat.',
    )

    # ─── La typographie ─────────────────────────────────────────────────────
    police = models.CharField(
        'Police', max_length=10, choices=POLICES_COURRIEL, default='systeme',
    )
    taille_texte = models.PositiveIntegerField(
        'Taille du texte (pixels)', default=15,
        help_text='15 ou 16 pour rester lisible sur téléphone.',
    )
    alignement_titres = models.CharField(
        'Alignement des titres', max_length=10,
        choices=ALIGNEMENTS, default='left',
    )

    # ─── Le pied de page ────────────────────────────────────────────────────
    pied_texte = models.TextField(
        'Texte du pied de page', blank=True,
        help_text='Adresse, numéro de TVA, mentions. Laissé vide, le nom de '
                  'l’entreprise et son adresse sont utilisés.',
    )
    pied_signature = models.CharField(
        'Signature', max_length=160, blank=True,
        help_text='Par exemple « L’équipe commerciale ». Placée avant le '
                  'pied de page.',
    )

    modifiee_le = models.DateTimeField('Modifiée le', auto_now=True)
    modifiee_par = models.ForeignKey(
        'auth.User', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='chartes_email_modifiees', verbose_name='Modifiée par',
    )

    class Meta:
        verbose_name = 'Charte des courriels'
        verbose_name_plural = 'Chartes des courriels'

    def __str__(self):
        return 'Charte des courriels — %s' % self.company

    @property
    def pile_de_polices(self):
        """La valeur à recopier dans l'attribut `style`."""
        return PILES_DE_POLICES.get(self.police, PILES_DE_POLICES['systeme'])
