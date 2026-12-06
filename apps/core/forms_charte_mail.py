# -*- coding: utf-8 -*-
"""Le formulaire de la charte des courriels.

POURQUOI LES COULEURS NE SONT PAS DES `<input type="color">`

Un sélecteur de couleur natif **ne peut pas être vide**. Le standard HTML
impose à sa valeur d'être un `#rrggbb` valide : laissé intact, il poste
`#000000`. Or dans ce modèle la chaîne vide est une valeur qui veut dire
« prends celle de l'entreprise », et c'est la valeur par défaut de dix
champs. Un sélecteur natif seul aurait donc transformé, au premier
enregistrement, dix couleurs automatiques en dix noirs — sans que personne
ait rien choisi, et sans retour en arrière possible puisque la valeur
d'origine était vide.

Chaque couleur est donc un champ texte, qu'un sélecteur natif pilote dans
le gabarit. Vider le champ rétablit l'automatique ; c'est le seul montage
où « automatique » reste atteignable.

LES VALEURS SONT VALIDÉES ICI AUSSI, et pas seulement à l'affichage. Le
moteur de rendu retombe sur une couleur sûre quand il lit `bleu` ou
`#12345`, ce qui évite un courriel cassé — mais en silence. L'exploitant
qui a fait une faute de frappe doit la voir à l'enregistrement, pas se
demander pourquoi sa couleur n'apparaît pas.
"""
import re

from django import forms

from apps.core.models import CharteEmail

#: Les champs de couleur, dans l'ordre où le gabarit les présente.
CHAMPS_COULEUR = (
    'couleur_entete', 'couleur_entete_texte', 'couleur_fond', 'couleur_carte',
    'couleur_texte', 'couleur_titre', 'couleur_lien', 'couleur_bouton',
    'couleur_bouton_texte', 'couleur_bordure',
)

_COULEUR = re.compile(r'^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$')

#: Les bornes des champs en pixels. Elles ne sont pas décoratives : au-delà
#: de 800 px Outlook sur Windows coupe la carte au lieu de la réduire, et
#: un texte à 8 px est illisible sur téléphone. `min`/`max` dans le gabarit
#: ne suffit pas — un navigateur les applique, un POST direct non.
BORNES = {
    'largeur_max': (320, 800),
    'rayon_carte': (0, 40),
    'rayon_bouton': (0, 999),
    'rayon_image': (0, 40),
    'logo_hauteur': (12, 120),
    'taille_texte': (11, 24),
}


class FormulaireCharteEmail(forms.ModelForm):
    class Meta:
        model = CharteEmail
        fields = [
            'afficher_entete', 'logo', 'logo_position', 'logo_hauteur',
            'entete_titre', 'entete_sous_titre',
            *CHAMPS_COULEUR,
            'largeur_max', 'rayon_carte', 'rayon_bouton', 'rayon_image',
            'bouton_pleine_largeur', 'bordure_carte', 'ombre_carte',
            'police', 'taille_texte', 'alignement_titres',
            'pied_texte', 'pied_signature',
        ]
        widgets = {
            'pied_texte': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        for nom in CHAMPS_COULEUR:
            self.fields[nom].widget = forms.TextInput(attrs={
                'placeholder': 'auto',
                'maxlength': 7,
                'autocomplete': 'off',
                # Lu par le gabarit pour accrocher le sélecteur natif.
                'data-couleur': '1',
            })

        for nom, (mini, maxi) in BORNES.items():
            if nom in self.fields:
                self.fields[nom].widget.attrs.update(
                    {'min': mini, 'max': maxi, 'step': 1})

        for nom, champ in self.fields.items():
            classes = champ.widget.attrs.get('class', '')
            if isinstance(champ.widget, forms.CheckboxInput):
                continue
            champ.widget.attrs['class'] = (classes + ' form-control').strip()

    def clean(self):
        donnees = super().clean()

        for nom in CHAMPS_COULEUR:
            valeur = (donnees.get(nom) or '').strip()
            if valeur and not _COULEUR.match(valeur):
                self.add_error(nom, 'Écrivez une couleur comme #1C120A, ou '
                                    'laissez vide pour reprendre celle de '
                                    'l’entreprise.')
            else:
                donnees[nom] = valeur

        for nom, (mini, maxi) in BORNES.items():
            valeur = donnees.get(nom)
            if valeur is None:
                continue
            if not (mini <= valeur <= maxi):
                self.add_error(nom, 'Choisissez une valeur entre %d et %d.'
                               % (mini, maxi))

        return donnees
