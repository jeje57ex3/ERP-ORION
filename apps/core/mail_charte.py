# -*- coding: utf-8 -*-
"""Fabrique le HTML d'un courriel à partir de la charte et de blocs.

CE MODULE EST LA SEULE CHOSE QUI ÉCRIT DU HTML DE COURRIEL. Les gabarits
Django ne conviennent pas ici, et pour une raison précise : un courriel
n'est pas une page. Il n'a pas de feuille de style — Gmail supprime la
balise `<style>` dans sa version mobile — il n'a pas de `flex`, et Outlook
sur Windows utilise encore le moteur de rendu de Word. Tout s'écrit donc en
tableaux imbriqués et en styles EN LIGNE, ce qui est pénible à la main et se
fabrique très bien par programme.

TROIS RÈGLES DE SÛRETÉ, ET AUCUNE N'EST THÉORIQUE

1. **Tout texte fourni par l'exploitant est échappé.** Le corps d'une
   campagne part chez les clients de l'entreprise : y laisser passer du HTML
   serait leur offrir une injection, et la décision d'origine de n'envoyer
   que du texte brut venait de là (voir `apps/crm/services/campagnes.py`).
   Le HTML est désormais possible parce que c'est NOUS qui l'écrivons, à
   partir de blocs typés — jamais l'exploitant.

2. **Les adresses sont filtrées sur leur schéma.** Un `href` en
   `javascript:` est inerte dans la plupart des messageries, mais pas dans
   toutes les visionneuses web, et un `data:` sert à masquer une
   destination. Seuls `http`, `https` et `mailto` passent ; le reste est
   remplacé par `#`, et le bloc reste affiché — un bouton muet se remarque,
   un bloc disparu ne se remarque pas.

3. **Les couleurs sont validées.** Elles finissent dans un attribut
   `style` : une valeur libre y refermerait la porte que l'échappement
   vient de fermer. Seul `#rgb` ou `#rrggbb` est accepté.

LE TEXTE BRUT N'EST PAS UN BONUS. `rendre_texte()` produit la version sans
mise en forme, envoyée en même temps que le HTML. Un courriel HTML sans
équivalent texte est noté comme indésirable par la plupart des filtres, et
c'est la seule version que lisent les lecteurs d'écran en mode texte.
"""
import re

from django.utils.html import escape

SCHEMAS_AUTORISES = ('http://', 'https://', 'mailto:')

_COULEUR = re.compile(r'^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$')

#: Les valeurs de repli, utilisées quand ni la charte ni l'entreprise ne
#: disent rien. Ce sont celles des gabarits d'origine, pour qu'une charte
#: vide ne change l'apparence de rien.
REPLIS = {
    'fond': '#F9FAFB',
    'carte': '#FFFFFF',
    'texte': '#374151',
    'bordure': '#E5E7EB',
    'pied': '#9CA3AF',
}


# ─── Lecture de la charte ───────────────────────────────────────────────────

def charte_de(company):
    """La charte de cette entreprise, créée en mémoire si elle n'existe pas.

    **AUCUNE ÉCRITURE EN BASE.** Composer un courriel est une opération de
    lecture ; un `get_or_create` ici créerait des lignes au fil des envois,
    y compris depuis une tâche de fond, et rendrait le premier envoi d'une
    entreprise plus lent que les suivants sans que personne comprenne
    pourquoi.
    """
    from apps.core.models import CharteEmail

    if company is None:
        return CharteEmail()
    charte = CharteEmail.objects.filter(company=company).first()
    if charte is not None:
        return charte
    return CharteEmail(company=company)


def _couleur(valeur, repli):
    """Une couleur sûre : celle fournie si elle est valide, sinon le repli."""
    propre = (valeur or '').strip()
    if _COULEUR.match(propre):
        return propre
    return repli


def _luminosite(couleur):
    """0 (noir) à 1 (blanc). Sert à choisir un texte lisible sur un fond."""
    valeur = couleur.lstrip('#')
    if len(valeur) == 3:
        valeur = ''.join(c * 2 for c in valeur)
    try:
        rouge = int(valeur[0:2], 16)
        vert = int(valeur[2:4], 16)
        bleu = int(valeur[4:6], 16)
    except (ValueError, IndexError):
        return 1.0
    # Coefficients de luminance perçue : l'œil est bien plus sensible au
    # vert qu'au bleu. Une moyenne arithmétique donnerait du texte noir sur
    # un fond bleu foncé, donc illisible.
    return (0.299 * rouge + 0.587 * vert + 0.114 * bleu) / 255.0


def texte_lisible_sur(fond):
    """Blanc ou presque noir, selon ce qui se lit sur ce fond."""
    return '#111111' if _luminosite(fond) > 0.6 else '#FFFFFF'


def palette(charte):
    """Les couleurs effectives, chaque vide résolu.

    L'ordre est toujours le même : la charte, puis l'entreprise, puis le
    repli. C'est ce qui permet à une entreprise de changer sa couleur
    primaire et de la voir dans ses courriels sans toucher à la charte.
    """
    societe = getattr(charte, 'company', None)
    primaire = _couleur(getattr(societe, 'primary_color', ''), '#2563EB')
    secondaire = _couleur(getattr(societe, 'secondary_color', ''), '#0F172A')

    entete = _couleur(charte.couleur_entete, secondaire)
    carte = _couleur(charte.couleur_carte, REPLIS['carte'])
    bouton = _couleur(charte.couleur_bouton, primaire)

    return {
        'entete': entete,
        'entete_texte': _couleur(charte.couleur_entete_texte,
                                 texte_lisible_sur(entete)),
        'fond': _couleur(charte.couleur_fond, REPLIS['fond']),
        'carte': carte,
        'texte': _couleur(charte.couleur_texte, REPLIS['texte']),
        'titre': _couleur(charte.couleur_titre, secondaire),
        'lien': _couleur(charte.couleur_lien, primaire),
        'bouton': bouton,
        'bouton_texte': _couleur(charte.couleur_bouton_texte,
                                 texte_lisible_sur(bouton)),
        'bordure': _couleur(charte.couleur_bordure, REPLIS['bordure']),
        'pied': REPLIS['pied'],
    }


# ─── Assainissement ─────────────────────────────────────────────────────────

def adresse_sure(valeur):
    """L'adresse si son schéma est autorisé, sinon « # »."""
    propre = (valeur or '').strip()
    if not propre:
        return '#'
    minuscule = propre.lower()
    if minuscule.startswith(SCHEMAS_AUTORISES):
        return propre
    # Une adresse sans schéma est un oubli courant : « exemple.fr » plutôt
    # que « https://exemple.fr ». On la complète au lieu de la refuser,
    # mais seulement si elle ne ressemble pas à un autre schéma.
    if ':' not in minuscule.split('/')[0]:
        return 'https://%s' % propre
    return '#'


def _nombre(valeur, defaut, mini=0, maxi=9999):
    try:
        entier = int(valeur)
    except (TypeError, ValueError):
        return defaut
    return max(mini, min(maxi, entier))


#: Ce qu'un bloc peut porter, par type. Tout le reste est jeté.
CLES_PAR_TYPE = {
    'titre': ('texte', 'niveau'),
    'paragraphe': ('texte',),
    'liste': ('lignes',),
    'image': ('url', 'alt', 'lien'),
    'bouton': ('texte', 'url', 'alignement'),
    'code': ('texte', 'etiquette'),
    'separateur': (),
    'espace': ('hauteur',),
}

#: Des bornes, parce que ces valeurs viennent du navigateur. Un POST direct
#: n'est pas tenu par le formulaire : sans plafond, 10 000 blocs portant
#: chacun 2 Mo de texte seraient acceptés, écrits en base, puis rendus à
#: chaque destinataire.
MAX_BLOCS = 60
MAX_TEXTE = 5000
MAX_LIGNES = 40
MAX_LIGNE = 300


def nettoyer_blocs(donnees):
    """Des blocs sûrs à écrire en base, à partir de ce que le navigateur envoie.

    **CETTE FONCTION EXISTE PARCE QUE L'ÉCRAN NE PROUVE RIEN.** Le
    compositeur de blocs est du JavaScript ; ce qui arrive au serveur est un
    JSON que n'importe qui peut écrire à la main. Un type inconnu, une clé
    en trop, une valeur de 10 Mo ou une liste de 100 000 blocs doivent donc
    être refusés ici, et pas à l'affichage.

    Les textes ne sont PAS échappés ici : ils sont stockés tels que saisis,
    et échappés au rendu. Échapper au stockage afficherait
    « Dupont &amp; Fils » dans le formulaire de modification, puis
    « Dupont &amp;amp; Fils » dans le courriel au deuxième enregistrement.
    """
    propres = []
    for bloc in (donnees or [])[:MAX_BLOCS]:
        if not isinstance(bloc, dict):
            continue
        genre = bloc.get('type')
        if genre not in CLES_PAR_TYPE:
            continue

        garde = {'type': genre}
        for cle in CLES_PAR_TYPE[genre]:
            valeur = bloc.get(cle)
            if cle == 'lignes':
                if not isinstance(valeur, list):
                    continue
                garde['lignes'] = [
                    str(ligne)[:MAX_LIGNE] for ligne in valeur[:MAX_LIGNES]
                    if isinstance(ligne, (str, int, float))
                    and str(ligne).strip()]
            elif cle in ('niveau', 'hauteur'):
                if valeur not in (None, ''):
                    garde[cle] = _nombre(valeur, 2 if cle == 'niveau' else 16,
                                         1, 120)
            elif valeur is not None:
                garde[cle] = str(valeur)[:MAX_TEXTE]

        propres.append(garde)
    return propres


# ─── Les blocs ──────────────────────────────────────────────────────────────

def _bloc_titre(bloc, charte, couleurs):
    texte = escape((bloc.get('texte') or '').strip())
    if not texte:
        return ''
    niveau = _nombre(bloc.get('niveau'), 2, 1, 3)
    tailles = {1: 26, 2: 20, 3: 17}
    return (
        '<tr><td style="padding:0 0 12px;text-align:%s">'
        '<div style="margin:0;color:%s;font-size:%dpx;font-weight:700;'
        'line-height:1.3">%s</div></td></tr>'
        % (charte.alignement_titres, couleurs['titre'], tailles[niveau], texte)
    )


def _bloc_paragraphe(bloc, charte, couleurs):
    texte = (bloc.get('texte') or '').strip()
    if not texte:
        return ''
    # LES RETOURS À LA LIGNE SONT CONSERVÉS. Un exploitant qui saisit deux
    # paragraphes dans un bloc attend deux paragraphes ; sans cela, tout se
    # collait en une seule coulée, et le défaut ne se voyait qu'à la
    # réception.
    morceaux = [escape(part).replace('\n', '<br>')
                for part in re.split(r'\n\s*\n', texte) if part.strip()]
    corps = ''.join(
        '<p style="margin:0 0 12px;color:%s;font-size:%dpx;line-height:1.6">'
        '%s</p>' % (couleurs['texte'], charte.taille_texte, part)
        for part in morceaux
    )
    return '<tr><td style="padding:0 0 8px">%s</td></tr>' % corps


def _bloc_liste(bloc, charte, couleurs):
    lignes = [escape(l.strip()) for l in (bloc.get('lignes') or []) if l.strip()]
    if not lignes:
        return ''
    puces = ''.join(
        '<li style="margin:0 0 6px">%s</li>' % ligne for ligne in lignes)
    return (
        '<tr><td style="padding:0 0 16px">'
        '<ul style="margin:0;padding:0 0 0 20px;color:%s;font-size:%dpx;'
        'line-height:1.6">%s</ul></td></tr>'
        % (couleurs['texte'], charte.taille_texte, puces)
    )


def _bloc_image(bloc, charte, couleurs):
    source = adresse_sure(bloc.get('url'))
    if source == '#':
        return ''
    remplacement = escape((bloc.get('alt') or '').strip())
    lien = (bloc.get('lien') or '').strip()
    # `width:100%` ET l'attribut `width` : Outlook ignore le style et lit
    # l'attribut, les messageries modernes font l'inverse. Sans les deux,
    # l'image sort à sa taille réelle chez l'un ou l'autre.
    largeur = charte.largeur_max - 80
    balise = (
        '<img src="%s" alt="%s" width="%d" style="display:block;width:100%%;'
        'max-width:%dpx;height:auto;border:0;border-radius:%dpx" />'
        % (source, remplacement, largeur, largeur, charte.rayon_image)
    )
    if lien:
        balise = '<a href="%s" style="text-decoration:none">%s</a>' % (
            adresse_sure(lien), balise)
    return '<tr><td style="padding:0 0 16px">%s</td></tr>' % balise


def _bloc_bouton(bloc, charte, couleurs):
    libelle = escape((bloc.get('texte') or '').strip())
    if not libelle:
        return ''
    cible = adresse_sure(bloc.get('url'))
    alignement = bloc.get('alignement') or 'center'
    if alignement not in ('left', 'center', 'right'):
        alignement = 'center'

    # UN BOUTON DE COURRIEL EST UN TABLEAU, pas un `<div>` stylé. Outlook
    # n'applique ni `padding` ni `border-radius` à une balise `<a>` : le
    # bouton se réduisait au texte, sans fond cliquable autour.
    largeur = ' width="100%"' if charte.bouton_pleine_largeur else ''
    return (
        '<tr><td style="padding:4px 0 20px" align="%s">'
        '<table border="0" cellpadding="0" cellspacing="0"%s>'
        '<tr><td align="center" bgcolor="%s" '
        'style="border-radius:%dpx;background:%s">'
        '<a href="%s" style="display:inline-block;padding:13px 30px;'
        'color:%s;font-size:%dpx;font-weight:600;text-decoration:none;'
        'border-radius:%dpx">%s</a>'
        '</td></tr></table></td></tr>'
        % (alignement, largeur, couleurs['bouton'], charte.rayon_bouton,
           couleurs['bouton'], cible, couleurs['bouton_texte'],
           charte.taille_texte, charte.rayon_bouton, libelle)
    )


def _bloc_code(bloc, charte, couleurs):
    """Un code à recopier à la main, dans un encadré.

    LA POLICE NE VIENT PAS DE LA CHARTE, et c'est une mesure de lisibilité,
    pas une préférence. Une entreprise qui choisit Georgia pour ses
    courriels ne doit pas, par ce choix, rendre son code d'accès ambigu :
    en police à empattements, un « 5 » et un « S » se confondent, de même
    qu'un « 1 » et un « l ». Même raison que dans
    `templates/client_portal/emails/acces_portail_code.html`.

    `user-select:all` permet de sélectionner le code d'un seul clic sur les
    clients de messagerie qui l'autorisent.
    """
    code = escape((bloc.get('texte') or '').strip())
    if not code:
        return ''
    etiquette = escape((bloc.get('etiquette') or '').strip())
    entete = ''
    if etiquette:
        entete = ('<div style="margin:0 0 6px;color:%s;font-size:11.5px;'
                  'text-transform:uppercase;letter-spacing:.06em">%s</div>'
                  % (couleurs['pied'], etiquette))
    return (
        '<tr><td style="padding:0 0 20px">'
        '<table width="100%%" cellpadding="0" cellspacing="0" border="0"><tr>'
        '<td style="background:%s;border:1px solid %s;border-radius:12px;'
        'padding:18px 22px">%s'
        '<div style="margin:0;color:%s;font-size:22px;font-weight:700;'
        # PAS DE « Courier New » ICI, ET CE N'EST PAS UN OUBLI. Un nom de
        # police contenant une espace doit être cité en CSS, et le seul
        # guillemet disponible — le double — refermerait l'attribut
        # `style="…"` au milieu. `Courier`, sans espace, se passe de
        # citation et existe sur Windows comme sur macOS.
        'font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,Courier,'
        'monospace;letter-spacing:.12em;user-select:all">'
        '%s</div></td></tr></table></td></tr>'
        % (couleurs['fond'], couleurs['bordure'], entete,
           couleurs['titre'], code)
    )


def _bloc_separateur(bloc, charte, couleurs):
    return (
        '<tr><td style="padding:8px 0 20px">'
        '<div style="height:1px;background:%s;line-height:1px">&nbsp;</div>'
        '</td></tr>' % couleurs['bordure']
    )


def _bloc_espace(bloc, charte, couleurs):
    hauteur = _nombre(bloc.get('hauteur'), 16, 2, 120)
    return ('<tr><td style="height:%dpx;line-height:%dpx">&nbsp;</td></tr>'
            % (hauteur, hauteur))


FABRIQUES = {
    'titre': _bloc_titre,
    'paragraphe': _bloc_paragraphe,
    'liste': _bloc_liste,
    'image': _bloc_image,
    'bouton': _bloc_bouton,
    'code': _bloc_code,
    'separateur': _bloc_separateur,
    'espace': _bloc_espace,
}


# ─── L'enveloppe ────────────────────────────────────────────────────────────

def _entete(charte, couleurs, base_url=''):
    if not charte.afficher_entete:
        return ''

    societe = getattr(charte, 'company', None)
    aligne = {'gauche': 'left', 'droite': 'right'}.get(
        charte.logo_position, 'center')

    morceaux = []
    if charte.logo_position != 'aucun':
        fichier = charte.logo or getattr(societe, 'logo', None)
        adresse = ''
        if fichier:
            try:
                adresse = fichier.url
            except Exception:
                adresse = ''
        if adresse:
            if adresse.startswith('/') and base_url:
                adresse = '%s%s' % (base_url.rstrip('/'), adresse)
            morceaux.append(
                '<img src="%s" alt="%s" height="%d" style="display:inline-block;'
                'height:%dpx;width:auto;border:0;margin:0 0 10px" />'
                % (escape(adresse), escape(str(societe or '')),
                   charte.logo_hauteur, charte.logo_hauteur))

    titre = charte.entete_titre or str(societe or '')
    if titre.strip():
        morceaux.append(
            '<div style="margin:0;color:%s;font-size:21px;font-weight:700">'
            '%s</div>' % (couleurs['entete_texte'], escape(titre)))
    if charte.entete_sous_titre.strip():
        morceaux.append(
            '<div style="margin:6px 0 0;color:%s;font-size:13px;opacity:.85">'
            '%s</div>' % (couleurs['entete_texte'],
                          escape(charte.entete_sous_titre)))

    if not morceaux:
        return ''
    return (
        '<tr><td bgcolor="%s" style="background:%s;padding:28px 40px;'
        'text-align:%s">%s</td></tr>'
        % (couleurs['entete'], couleurs['entete'], aligne, ''.join(morceaux))
    )


def _pied(charte, couleurs, lien_desabonnement=''):
    societe = getattr(charte, 'company', None)
    lignes = []

    if charte.pied_signature.strip():
        lignes.append(
            '<div style="margin:0 0 14px;color:%s;font-size:%dpx">%s</div>'
            % (couleurs['texte'], charte.taille_texte,
               escape(charte.pied_signature)))

    texte = charte.pied_texte.strip()
    if not texte:
        parties = [str(societe or '')]
        adresse = getattr(societe, 'address', '') or ''
        if adresse:
            parties.append(adresse)
        texte = ' · '.join(p for p in parties if p)
    if texte:
        lignes.append(
            '<div style="color:%s;font-size:12px;line-height:1.6">%s</div>'
            % (couleurs['pied'], escape(texte).replace('\n', '<br>')))

    if lien_desabonnement:
        lignes.append(
            '<div style="margin:10px 0 0;font-size:12px">'
            '<a href="%s" style="color:%s">Se désabonner</a></div>'
            % (adresse_sure(lien_desabonnement), couleurs['pied']))

    if not lignes:
        return ''
    return ('<tr><td style="padding:22px 40px 30px;text-align:center">%s'
            '</td></tr>' % ''.join(lignes))


def rendre_html(charte, blocs, lien_desabonnement='', base_url='',
                titre_document=''):
    """Le courriel complet, prêt à partir.

    `blocs` est une liste de dictionnaires ; un type inconnu est ignoré.
    """
    couleurs = palette(charte)
    corps = ''.join(
        FABRIQUES[bloc.get('type')](bloc, charte, couleurs)
        for bloc in (blocs or [])
        if isinstance(bloc, dict) and bloc.get('type') in FABRIQUES
    )

    bordure = ('border:1px solid %s;' % couleurs['bordure']
               if charte.bordure_carte else '')
    ombre = ('box-shadow:0 2px 20px rgba(0,0,0,.08);'
             if charte.ombre_carte else '')

    return (
        '<!DOCTYPE html>\n'
        '<html lang="fr"><head><meta charset="UTF-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>%(titre)s</title></head>'
        '<body style="margin:0;padding:0;background:%(fond)s;'
        'font-family:%(police)s">'
        '<table width="100%%" cellpadding="0" cellspacing="0" border="0" '
        'style="background:%(fond)s;padding:32px 16px">'
        '<tr><td align="center">'
        '<table width="100%%" cellpadding="0" cellspacing="0" border="0" '
        'style="max-width:%(largeur)dpx;background:%(carte)s;'
        'border-radius:%(rayon)dpx;%(bordure)s%(ombre)soverflow:hidden">'
        '%(entete)s'
        '<tr><td style="padding:32px 40px 8px">'
        '<table width="100%%" cellpadding="0" cellspacing="0" border="0">'
        '%(corps)s</table></td></tr>'
        '%(pied)s'
        '</table></td></tr></table></body></html>'
        % {
            'titre': escape(titre_document or str(
                getattr(charte, 'company', '') or 'Courriel')),
            'fond': couleurs['fond'],
            'carte': couleurs['carte'],
            'police': charte.pile_de_polices,
            'largeur': charte.largeur_max,
            'rayon': charte.rayon_carte,
            'bordure': bordure,
            'ombre': ombre,
            'entete': _entete(charte, couleurs, base_url=base_url),
            'corps': corps,
            'pied': _pied(charte, couleurs,
                          lien_desabonnement=lien_desabonnement),
        }
    )


def rendre_texte(charte, blocs, lien_desabonnement=''):
    """La version sans mise en forme, envoyée en même temps que le HTML."""
    lignes = []
    for bloc in (blocs or []):
        if not isinstance(bloc, dict):
            continue
        genre = bloc.get('type')
        if genre == 'titre':
            texte = (bloc.get('texte') or '').strip()
            if texte:
                lignes += [texte, '-' * min(len(texte), 60), '']
        elif genre == 'paragraphe':
            texte = (bloc.get('texte') or '').strip()
            if texte:
                lignes += [texte, '']
        elif genre == 'liste':
            for ligne in (bloc.get('lignes') or []):
                if ligne.strip():
                    lignes.append('- %s' % ligne.strip())
            lignes.append('')
        elif genre == 'bouton':
            libelle = (bloc.get('texte') or '').strip()
            cible = adresse_sure(bloc.get('url'))
            if libelle:
                # L'ADRESSE EST ÉCRITE EN ENTIER. Un « cliquez ici » sans
                # adresse est inutilisable en version texte, et c'est la
                # version que lisent les clients qui bloquent le HTML.
                lignes += ['%s : %s' % (libelle, cible), '']
        elif genre == 'code':
            code = (bloc.get('texte') or '').strip()
            etiquette = (bloc.get('etiquette') or '').strip()
            if code:
                lignes += ['%s%s' % ('%s : ' % etiquette if etiquette else '',
                                     code), '']
        elif genre == 'image':
            remplacement = (bloc.get('alt') or '').strip()
            if remplacement:
                lignes += ['[%s]' % remplacement, '']
        elif genre == 'separateur':
            lignes += ['-' * 40, '']

    societe = getattr(charte, 'company', None)
    if charte.pied_signature.strip():
        lignes += [charte.pied_signature.strip(), '']
    pied = charte.pied_texte.strip() or str(societe or '')
    if pied:
        lignes += [pied]
    if lien_desabonnement:
        lignes += ['', 'Pour ne plus recevoir ces messages : %s'
                   % adresse_sure(lien_desabonnement)]

    return '\n'.join(lignes).strip() + '\n'


# ─── La charte pour les gabarits Django ─────────────────────────────────────

def contexte_de_charte(company, base_url=''):
    """Les valeurs de la charte, prêtes pour un gabarit d'e-mail.

    POURQUOI CETTE FONCTION PLUTÔT QU'UN PROCESSEUR DE CONTEXTE. Un
    processeur de contexte ne s'applique qu'au rendu d'une *requête* ; la
    plupart de ces courriels partent d'une tâche de fond, sans requête. Les
    valeurs doivent donc être passées explicitement par l'appelant.

    `charte_logo` est ABSOLU ou vide. Une messagerie ne sait pas résoudre
    `/media/logo.png` : l'image apparaîtrait cassée chez le destinataire
    alors qu'elle s'affiche très bien dans l'aperçu du navigateur, qui lui
    connaît l'origine.
    """
    charte = charte_de(company)
    couleurs = palette(charte)

    adresse_logo = ''
    if charte.logo_position != 'aucun':
        fichier = charte.logo or getattr(company, 'logo', None)
        if fichier:
            try:
                adresse_logo = fichier.url
            except Exception:
                adresse_logo = ''
        if adresse_logo.startswith('/') and base_url:
            adresse_logo = '%s%s' % (base_url.rstrip('/'), adresse_logo)

    return {
        'charte': charte,
        'charte_couleurs': couleurs,
        'charte_police': charte.pile_de_polices,
        'charte_logo': adresse_logo,
        'charte_aligne_logo': {'gauche': 'left', 'droite': 'right'}.get(
            charte.logo_position, 'center'),
        'charte_entete_titre': (charte.entete_titre
                                or str(company or '')).strip(),
        'charte_pied_texte': (
            charte.pied_texte.strip()
            or ' · '.join(p for p in (str(company or ''),
                                      getattr(company, 'address', '') or '')
                          if p)),
    }


def texte_depuis_html(html):
    """Une version texte lisible, tirée d'un courriel HTML déjà rendu.

    POURQUOI ELLE EXISTE. Les cinq courriels d'inscription au portail
    partaient avec `message=''` : leur partie texte était **vide**. Deux
    conséquences, toutes deux mesurables :

    * les filtres anti-indésirables notent défavorablement un message HTML
      sans équivalent texte, et ces courriels portent un lien de
      confirmation sans lequel aucun compte ne se crée ;
    * les messageries d'entreprise qui bloquent l'affichage HTML — plusieurs
      le font par défaut — n'affichaient donc rien du tout.

    **LES ADRESSES SONT RAJOUTÉES À LA FIN**, et c'est la partie qui compte.
    `strip_tags` seul garde le libellé d'un bouton (« Confirmer mon email »)
    et jette sa destination : le texte serait lisible mais inutilisable. On
    relève donc les `href` en http(s) et on les liste.

    Ce n'est pas aussi propre qu'un gabarit texte écrit à la main, et ça ne
    prétend pas l'être : c'est ce qu'on peut garantir pour tout gabarit HTML
    existant sans en réécrire sept.
    """
    from django.utils.html import strip_tags

    propre = strip_tags(html or '')
    propre = propre.replace('&nbsp;', ' ')
    propre = re.sub(r'[ \t]+', ' ', propre)
    propre = re.sub(r'\n[ \t]+', '\n', propre)
    propre = re.sub(r'\n{3,}', '\n\n', propre).strip()

    # DÉDOUBLONNÉES EN GARDANT L'ORDRE : une adresse écrite à la fois dans un
    # bouton et en clair sous lui ne doit pas être listée deux fois.
    adresses = []
    for trouvee in re.findall(r'href="(https?://[^"]+)"', html or ''):
        if trouvee not in adresses and trouvee not in propre:
            adresses.append(trouvee)

    if adresses:
        propre += '\n\n— — —\nLiens de ce message :\n' + '\n'.join(
            '- %s' % adresse for adresse in adresses)
    return propre + '\n'
