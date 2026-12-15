"""Remplissage d'un modèle de devis fourni en PDF.

Le principe : la mise en page du devis — en-tête, logo, conditions générales,
mentions légales — est fournie par l'exploitant sous forme de PDF, et Orion
n'en redessine rien. Il écrit par-dessus les seules valeurs qui changent d'un
devis à l'autre.

C'est délibérément l'inverse d'un générateur. Redessiner la mise en page
supposerait de reproduire une charte dans du code, de la maintenir à chaque
changement de papier à en-tête, et d'expliquer pourquoi le rendu diffère de
l'original. La superposition laisse le document tel que son auteur l'a voulu.

Deux outils, et chacun fait ce que l'autre ne sait pas faire : reportlab écrit
un PDF mais ne sait pas en relire un, pypdf relit et fusionne mais ne dessine
pas. D'où la combinaison -- une page de texte transparente, fusionnée sur la
page d'origine.
"""

import io
from decimal import Decimal

from django.utils import timezone

CLES_IMAGE = {'signature'}
"""Les cles dont la valeur est une IMAGE et non du texte.

Recopiee de QuoteTemplateField.CLES_IMAGE, et gardee ici pour que ce module
reste eprouvable sans toucher aux modeles -- c'est ce qui permet de tester
le dessin avec de simples objets en memoire. Un test verifie que les deux
listes concordent.
"""


# ─── Les valeurs disponibles ─────────────────────────────────────────────────

def _format_montant(valeur):
    """Format français : espace comme séparateur de milliers, virgule décimale.

    « 12 400,00 » et non « 12400.00 » : un devis est un document commercial
    français, et un montant mal formaté y est lu comme une erreur de saisie.

    Le séparateur est l'espace INSÉCABLE U+00A0, et non l'espace fine U+202F
    que la typographie française préférerait. Vérifié : les polices standard
    du PDF (Helvetica et ses soeurs) utilisent l'encodage WinAnsi, qui ne
    contient pas U+202F — reportlab y substitue alors un carré noir, et le
    devis envoyé au client afficherait « 12■400,00 ». U+00A0 appartient à
    WinAnsi et empêche de la même façon la coupure en fin de ligne.
    """
    if valeur is None:
        return ''
    montant = Decimal(str(valeur)).quantize(Decimal('0.01'))
    entier, _, decimales = f'{montant:.2f}'.partition('.')
    negatif = entier.startswith('-')
    entier = entier.lstrip('-')
    tranches = []
    while len(entier) > 3:
        tranches.insert(0, entier[-3:])
        entier = entier[:-3]
    tranches.insert(0, entier)
    return ('-' if negatif else '') + ' '.join(tranches) + ',' + decimales


def _format_date(valeur):
    return valeur.strftime('%d/%m/%Y') if valeur else ''


def _format_nombre(valeur):
    """Un nombre sans décimale inutile, virgule française.

    « 40 » et non « 40,000 » pour une quantité, « 5,5 » et non « 5,50 »
    pour un taux. Sur un devis, les zéros de remplissage se lisent comme
    une précision affectée.
    """
    nombre = Decimal(str(valeur or 0)).normalize()
    texte = format(nombre, 'f')
    # Le rognage ne vaut QUE pour la partie decimale. Applique sans
    # condition, il transformait « 20 » en « 2 » et « 10 » en « 1 ».
    if '.' in texte:
        texte = texte.rstrip('0').rstrip('.')
    return (texte or '0').replace('.', ',')


def _format_taux(valeur):
    """« 20 % », « 5,5 % » : sans décimale inutile, virgule française."""
    nombre = Decimal(str(valeur or 0)).normalize()
    texte = format(nombre, 'f')
    # Le rognage ne vaut QUE pour la partie decimale. Applique sans
    # condition, il transformait « 20 » en « 2 » et « 10 » en « 1 » :
    # un taux faux imprime sur un devis. Attrape a la verification.
    if '.' in texte:
        texte = texte.rstrip('0').rstrip('.')
    texte = texte or '0'
    return texte.replace('.', ',') + '\u00a0%'


def _taux_tva_appliques(quote):
    """Le ou les taux de TVA réellement appliqués par les lignes.

    Lu sur les lignes, et non saisi : c'est le taux APPLIQUÉ qui est
    demandé, et seules les lignes le portent (QuoteLine.vat_rate). Un champ
    saisi à part pourrait contredire le calcul, et c'est le document remis
    au client qui mentirait.

    Plusieurs taux sur un même devis sont courants en BTP — 10 % en
    rénovation, 20 % en neuf. Ils sont alors tous nommés : n'en afficher
    qu'un ferait du devis une pièce inexacte.

    Les lignes de sous-total et de texte sont exclues : elles ne portent pas
    de TVA, leur taux par défaut ferait apparaître un 20 % imaginaire.
    """
    if quote.pk:
        taux = sorted({
            Decimal(str(ligne.vat_rate or 0))
            for ligne in quote.lines.all()
            if ligne.line_type not in ('subtotal', 'text')
        })
        if taux:
            return ' / '.join(_format_taux(t) for t in taux)

    # Repli : le taux effectif, deduit des totaux.
    #
    # Deux cas l'empruntent. Le devis d'EXEMPLE de l'apercu de modele n'est
    # pas enregistre : interroger ses lignes leve « instance needs to have a
    # primary key » et fait tomber l'ecran qui sert justement a regler les
    # cadres -- constate avant livraison. Et un devis reel sans ligne mais
    # avec des totaux saisis ailleurs doit afficher quelque chose.
    #
    # Le melange de taux n'est pas un risque ici : s'il y avait des lignes,
    # le chemin ci-dessus les aurait nommees une a une.
    total_ht = Decimal(str(quote.total_ht or 0))
    total_tva = Decimal(str(quote.total_tva or 0))
    if total_ht <= 0 or total_tva <= 0:
        return ''
    return _format_taux(
        (total_tva / total_ht * 100).quantize(Decimal('0.01')))


SEPARATEUR_COLONNE = '\t'
"""Ce qui separe deux colonnes dans un bloc de detail.

La TABULATION et non un tiret : c'est un separateur de DONNEES, lu par le
dessin pour poser chaque colonne a son abscisse. Un caractere visible
servirait aussi de decor, et il faudrait alors le distinguer d'un tiret
present dans une designation.

Aucun chemin n'imprime jamais une tabulation telle quelle : le decoupage
d'un paragraphe (`_lignes_du_cadre`) passe par `str.split()`, qui coupe
sur toute espace blanche, et le chemin a une seule ligne la normalise
explicitement. Une tabulation dessinee par reportlab ne produirait rien du
tout -- deux colonnes collees, sans que rien ne le signale.
"""

ALIGNEMENTS_DU_DETAIL = ('left', 'right', 'left', 'right', 'right')
"""Designation, quantite, unite, prix unitaire, total.

L'unite est calee a GAUCHE de sa colonne alors que les nombres le sont a
droite, et ce n'est pas une inconsequence : une unite calee a droite se
colle au nombre qui la precede (« 2 u » puis « 12 ml » ne s'alignent plus
sur rien). A gauche de sa propre colonne, elle forme une colonne nette.
"""


def _total_de_la_ligne(ligne):
    """Le total d'une ligne de detail, sans jamais melanger les types.

    `Decimal(str(...))` des deux cotes : ce depot a deja paye une
    multiplication Decimal par float, qui donne un flottant et imprime
    « 1000.0000000001 » sur un devis. Un total deja stocke (BTPQuoteLine)
    ou deja calcule (QuoteDetailLine.total_ht) est prefere : c'est le
    chiffre qui fait foi ailleurs dans l'ecran.
    """
    total = getattr(ligne, 'total_ht', None)
    if total is not None:
        return Decimal(str(total))
    return (Decimal(str(ligne.quantity or 0))
            * Decimal(str(ligne.unit_price or 0)))


def _detail_des_lignes(quote, nature):
    """Un bloc tabulaire : une ligne par article, cinq colonnes.

    Designation, quantite, unite, prix unitaire, total. Les colonnes sont
    separees par une tabulation et le dessin les aligne verticalement :
    un bloc de texte libre laissait les nombres en escalier, et comparer
    deux prix unitaires y demandait de les chercher.

    Le « € » est écrit dans la cellule, et non laissé au suffixe du cadre :
    le suffixe ne peut se placer qu'à la fin du bloc entier, pas après
    chaque montant.

    La designation est repliee sur une ligne : `designation` peut contenir
    un retour a la ligne ou une tabulation, et l'un comme l'autre
    decalerait les colonnes de cette ligne-la -- le prix imprime se
    retrouverait en face du mauvais article.
    """
    if not quote.pk:
        # Le devis d'exemple de l'apercu n'est pas enregistre : interroger
        # ses lignes leverait « instance needs to have a primary key » et
        # ferait tomber l'ecran qui sert a regler les cadres. Deja paye une
        # fois sur le taux de TVA.
        return ''

    lignes = [
        ligne for ligne in quote.detail_lines.all()
        if ligne.nature == nature
    ]
    return '\n'.join(
        SEPARATEUR_COLONNE.join((
            ' '.join((ligne.designation or '').split()),
            _format_nombre(ligne.quantity),
            ligne.unit or '',
            '%s\u00a0\u20ac' % _format_montant(ligne.unit_price),
            '%s\u00a0\u20ac' % _format_montant(_total_de_la_ligne(ligne)),
        ))
        for ligne in lignes
    )


def images_du_devis(quote):
    """Les valeurs qui sont des IMAGES, et non du texte.

    Pour l'instant la seule est la signature, prise sur le compte de la
    personne qui établit le devis — le commercial s'il est renseigné, sinon
    l'auteur. La même règle que pour le nom du commercial, afin que le nom
    imprimé et la signature apposée désignent toujours la même personne.

    Les octets sont lus une fois et gardés en mémoire : un FieldFile refermé
    ne se réouvre pas, et reportlab lit son image au moment du dessin, bien
    après.
    """
    auteur = quote.salesperson or quote.created_by
    fichier = None
    if auteur is not None:
        try:
            fichier = auteur.profile.signature or None
        except Exception:
            fichier = None

    return {'signature': _octets_de_l_image(fichier)}


def _octets_de_l_image(fichier):
    """Les octets d'un fichier image, ou None.

    Tolérant par construction : une signature manquante, supprimée du
    disque ou illisible ne doit pas empêcher l'édition d'un devis. Le cadre
    reste alors vide, ce qui se voit — plutôt qu'une erreur 500 au moment
    d'imprimer.
    """
    if not fichier:
        return None
    try:
        with fichier.open('rb') as flux:
            octets = flux.read()
    except Exception:
        return None
    return io.BytesIO(octets) if octets else None


def valeurs_du_devis(quote):
    """Les valeurs injectables, prêtes à écrire.

    Un devis sans client est impossible (la clé étrangère est obligatoire),
    mais un client sans code, sans contact ou sans email est courant : chaque
    valeur absente devient une chaîne vide plutôt qu'un « None » imprimé sur
    le document.
    """
    client = quote.customer
    adresse = ', '.join(
        part for part in (
            getattr(client, 'address', '') or '',
            getattr(client, 'zip_code', '') or '',
            getattr(client, 'city', '') or '',
        ) if part
    )

    commercial = quote.salesperson or quote.created_by
    nom_commercial = ''
    if commercial is not None:
        nom_commercial = (
            commercial.get_full_name() or commercial.get_username()
        )

    return {
        'numero_devis': quote.number or '',
        'date': _format_date(quote.issue_date),
        'validite': _format_date(quote.validity_date),
        'numero_client': getattr(client, 'code', '') or '',
        'nom_client': client.name or '',
        'contact_client': getattr(client, 'contact_name', '') or '',
        'adresse_client': adresse,
        'email_client': getattr(client, 'email', '') or '',
        'telephone_client': (
            getattr(client, 'phone', '') or getattr(client, 'mobile', '') or ''
        ),
        # « getattr » et non « client.nif » : le devis peut porter un client
        # d'un autre modele, et une fiche sans NIF ne doit pas faire tomber
        # l'impression. Un cadre sans valeur reste vide (voir
        # _texte_du_champ), il n'imprime pas « None ».
        'nif_client': getattr(client, 'nif', '') or '',
        'objet': quote.subject or '',
        # Le LIBELLE et non le code : un devis imprimant « etancheite » au
        # lieu de « Étanchéité » serait remis au client tel quel.
        # `get_..._display` n'existe pas sur un devis d'apercu construit
        # sans modele, d'ou le repli -- ce depot a deja casse l'impression
        # sur ce cas-la.
        'type_de_chantier': (
            quote.get_type_de_chantier_display()
            if getattr(quote, 'type_de_chantier', '') else ''),
        'lieu_du_chantier': getattr(quote, 'lieu_du_chantier', '') or '',
        'delais': getattr(quote, 'delais', '') or '',
        'total_ht': _format_montant(quote.total_ht),
        'total_tva': _format_montant(quote.total_tva),
        'taux_tva': _taux_tva_appliques(quote),
        'total_ttc': _format_montant(quote.total_ttc),
        # Les trois couts a zero n'impriment rien : un cadre sans valeur
        # reste vide (voir _texte_du_champ). « 0,00 EUR » de materiel sur un
        # devis de maconnerie serait lu comme une erreur, pas comme un
        # champ non renseigne.
        'cout_materiels': (
            _format_montant(quote.cout_materiels)
            if quote.cout_materiels else ''),
        'cout_fournitures': (
            _format_montant(quote.cout_fournitures)
            if quote.cout_fournitures else ''),
        'cout_main_oeuvre': (
            _format_montant(quote.cout_main_oeuvre)
            if quote.cout_main_oeuvre else ''),
        'taches_principales': (quote.taches_principales or '').strip(),
        'designation_materiels': _detail_des_lignes(quote, 'materiel'),
        'designation_fournitures': _detail_des_lignes(quote, 'fourniture'),
        'designation_actions': _detail_des_lignes(quote, 'action'),
        'delai_paiement': str(quote.payment_terms or ''),
        'commercial': nom_commercial,
        # La signature est une IMAGE : sa valeur texte reste vide pour que
        # le chemin texte n'ecrive rien, et le dessin la prend dans
        # images_du_devis(). La cle figure tout de meme ici, car chaque cle
        # placable doit avoir une entree -- sinon un cadre poserait une
        # valeur inexistante.
        'signature': '',
    }


# ─── Le remplissage ──────────────────────────────────────────────────────────

class ModeleDevisError(Exception):
    pass


def _octets_du_modele(template):
    """Le PDF du modèle, en mémoire.

    Les trois fonctions de ce module lisaient le fichier chacune à leur
    façon, avec un `close()` en `finally`. Conséquence : une FieldFile fermée
    ne se réouvre pas toujours (« The file cannot be reopened »), et deux
    opérations successives sur le même modèle échouaient — générer un devis
    puis sa grille, ou générer deux devis d'affilée.

    Un modèle pèse quelques kilo-octets. Le lire entièrement une fois évite
    toute gestion de poignée de fichier, et rend ces fonctions utilisables
    en boucle.
    """
    if not template.pdf:
        raise ModeleDevisError(
            f'Le modèle « {template.name} » n’a pas de fichier PDF.')
    fichier = template.pdf
    try:
        fichier.open('rb')
    except Exception:
        # Deja ouvert, ou flux non reouvrable : on repart de sa position.
        pass
    try:
        fichier.seek(0)
    except Exception:
        pass
    octets = fichier.read()
    if not octets:
        raise ModeleDevisError(
            f'Le modèle « {template.name} » est vide ou illisible.')
    return octets


def _texte_du_champ(champ, valeurs):
    """Ce que ce champ écrira, ou une chaîne vide.

    Un champ sans valeur n'imprime rien -- pas même son préfixe : « Client : »
    suivi du vide ferait croire à une donnée perdue.
    """
    valeur = valeurs.get(champ.cle, '')
    if not valeur:
        return ''
    return f'{champ.prefixe}{valeur}{champ.suffixe}'


def _police(champ):
    return 'Helvetica-Bold' if champ.gras else 'Helvetica'


def _couleur(champ):
    """La couleur du texte, en composantes 0–1 pour reportlab.

    Tolère une valeur absente ou mal formée en retombant sur le noir : un
    réglage douteux ne doit pas faire échouer la génération d'un devis.
    """
    brut = (getattr(champ, 'couleur', '') or '#000000').lstrip('#')
    if len(brut) != 6:
        brut = '000000'
    try:
        rouge, vert, bleu = (int(brut[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        rouge = vert = bleu = 0
    return rouge / 255.0, vert / 255.0, bleu / 255.0


def _lignes_du_cadre(feuille, champ, texte, taille):
    """Découpe le texte en lignes qui tiennent dans la largeur du cadre.

    Les retours à la ligne saisis sont respectés — une liste de tâches est
    écrite une par ligne, et les recoller en un paragraphe perdrait
    l'information. Chaque paragraphe est ensuite coupé aux espaces.

    Un mot plus long que le cadre est laissé sur sa ligne et dépassera : le
    couper au milieu rendrait une référence illisible, et le débordement se
    voit — donc se corrige.
    """
    police = _police(champ)
    largeur = float(champ.largeur or 0)
    lignes = []

    for paragraphe in texte.splitlines():
        paragraphe = paragraphe.strip()
        if not paragraphe:
            lignes.append('')
            continue
        if largeur <= 0:
            lignes.append(paragraphe)
            continue

        courante = ''
        for mot in paragraphe.split():
            essai = f'{courante} {mot}'.strip()
            if feuille.stringWidth(essai, police, taille) <= largeur:
                courante = essai
            else:
                if courante:
                    lignes.append(courante)
                courante = mot
        if courante:
            lignes.append(courante)

    return lignes


def _taille_qui_tient(feuille, champ, texte):
    """La plus grande taille qui tient dans la largeur du cadre.

    Un nom de client long dépassait du cadre et chevauchait ce qui se trouve à
    côté — sur un devis, la colonne voisine. Réduire est préférable à
    déborder : le texte reste lisible et reste chez lui.

    La réduction s'arrête à 5 points. En dessous, le texte serait illisible et
    mieux vaut un débordement visible qu'une ligne qu'on ne peut pas lire :
    l'exploitant doit pouvoir constater que son cadre est trop petit.
    """
    largeur_cadre = float(champ.largeur or 0)
    taille = int(champ.taille or 10)
    if largeur_cadre <= 0:
        return taille

    police = _police(champ)
    while taille > 5:
        if feuille.stringWidth(texte, police, taille) <= largeur_cadre:
            return taille
        taille -= 1
    return taille


INTERLIGNE = 1.22
"""Hauteur d'une ligne, en multiples de la taille du texte.

1,0 collerait les lignes jambages contre accents ; au-dela de 1,3 une liste
de taches se disperse et ne se lit plus comme un bloc.
"""


def _ecrire_ligne(feuille, champ, texte, gauche, ligne_de_base, largeur):
    """Une ligne, posee selon l'alignement du cadre."""
    if champ.alignement == 'right':
        feuille.drawRightString(gauche + largeur, ligne_de_base, texte)
    elif champ.alignement == 'center':
        feuille.drawCentredString(gauche + largeur / 2, ligne_de_base, texte)
    else:
        feuille.drawString(gauche, ligne_de_base, texte)


GOUTTIERE = 0.6
"""Espace entre deux colonnes, en multiples de la taille du texte.

Proportionnel et non fixe : un bloc reduit a 6 points par manque de place
garderait, avec une gouttiere en points absolus, des colonnes aussi
ecartees qu'a 10 points -- et la designation perdrait la largeur dont elle
manque deja.
"""


def _colonnes_du_detail(texte):
    """Les lignes d'un bloc tabulaire, ou None si le bloc n'en est pas un.

    None et non une liste vide : un bloc ordinaire (les taches
    principales, par exemple) doit suivre le chemin du texte libre, et une
    liste vide s'y confondrait avec un tableau sans ligne.
    """
    if SEPARATEUR_COLONNE not in texte:
        return None
    return [ligne.split(SEPARATEUR_COLONNE)
            for ligne in texte.splitlines() if ligne.strip()]


def _largeur_des_colonnes(feuille, police, lignes, taille):
    """La largeur de chaque colonne : celle de son contenu le plus large.

    Mesuree, et non devinee d'apres un nombre de caracteres : Helvetica
    n'est pas a chasse fixe, et « 111,00 » y est sensiblement plus etroit
    que « 888,00 ». Des colonnes calculees au caractere se chevaucheraient
    sur certaines factures et pas sur d'autres.
    """
    nombre = max(len(ligne) for ligne in lignes)
    return [
        max((feuille.stringWidth(ligne[index], police, taille)
             for ligne in lignes if index < len(ligne)), default=0.0)
        for index in range(nombre)
    ]


def _tronque(feuille, police, taille, texte, largeur):
    """Le texte, raccourci avec des points de suspension s'il deborde.

    Reserve a la colonne de designation d'un tableau. Ailleurs, ce depot
    laisse deliberement deborder -- un debordement se voit, donc se
    corrige. Ici il ne se verrait pas comme tel : la designation entrerait
    dans la colonne des quantites, et l'on lirait un tableau faux plutot
    qu'un texte trop long.

    Les points de suspension sont le caractere U+2026, present dans
    WinAnsi -- contrairement a U+202F, qui s'imprimait en carre noir. Un
    test rend la page et relit le caractere.
    """
    if largeur <= 0 or feuille.stringWidth(texte, police, taille) <= largeur:
        return texte
    points = '…'
    court = texte
    while court and feuille.stringWidth(
            court + points, police, taille) > largeur:
        court = court[:-1]
    return (court.rstrip() + points) if court.strip() else ''


def colonnes_demandees(champ, largeur):
    """Les bords gauches des quatre colonnes reglees sur le cadre, ou None.

    None et non une liste vide : l'absence de reglage doit rendre le
    calage AUTOMATIQUE, pas un tableau a quatre colonnes de largeur nulle.

    Tolerant a la saisie -- virgules, points-virgules ou espaces -- parce
    que c'est un champ de texte et que personne ne devine le separateur
    attendu. Toute valeur illisible annule le reglage entier plutot que
    d'en garder la moitie : un tableau a moitie cale serait pire
    qu'automatique, et l'exploitant verrait bien que rien n'a change.

    Les bords doivent etre croissants et tenir dans le cadre. Un reglage
    desordonne poserait les colonnes dans le desordre, ce qui ne se
    rattrape pas a la lecture.
    """
    brut = (getattr(champ, 'colonnes', '') or '').strip()
    if not brut:
        return None
    morceaux = brut.replace(';', ' ').replace(',', ' ').split()
    if len(morceaux) != len(ALIGNEMENTS_DU_DETAIL) - 1:
        return None
    try:
        bords = [float(morceau) for morceau in morceaux]
    except ValueError:
        return None
    if bords != sorted(bords) or bords[0] <= 0:
        return None
    if largeur > 0 and bords[-1] >= largeur:
        return None
    return bords


def _colonnes_imposees(reglees, gauche, droite, gouttiere, nombre):
    """Les bords droits et les largeurs d'un tableau a colonnes reglees.

    Les valeurs saisies sont les DEBUTS des colonnes. Le bord droit de
    l'une est donc le debut de la suivante, moins la gouttiere : sans ce
    retrait, un nombre cale a droite toucherait le premier caractere de la
    colonne d'apres et les deux se liraient comme un seul mot. La derniere
    colonne se termine au bord du cadre.

    Largeurs IMPOSEES et non mesurees : une unite calee a gauche part du
    debut de sa colonne, celui que l'exploitant a donne, et non de la
    largeur de son propre contenu.
    """
    debuts = [gauche + bord for bord in reglees]
    bords = [0.0] * nombre
    for index in range(1, nombre):
        bords[index] = (debuts[index] - gouttiere
                        if index < len(debuts) else droite)
    largeurs = [max(debuts[0] - gouttiere - gauche, 0.0)] + [
        bords[index] - debuts[index - 1] for index in range(1, nombre)]
    return bords, largeurs


def _ecrire_tableau(feuille, champ, lignes, gauche, bas, largeur, hauteur):
    """Le detail des articles, colonnes alignees verticalement.

    La premiere colonne (la designation) est calee a gauche du cadre et
    prend ce qui reste ; les autres sont posees a partir du bord DROIT,
    chacune a la largeur de son contenu le plus large. C'est ce qui aligne
    les quantites entre elles, les unites entre elles, les prix entre eux
    -- un bloc de texte libre les laissait en escalier.

    A partir de la droite, et non de la gauche : ce sont les nombres qui
    doivent s'aligner. Les poser depuis la gauche ferait dependre leur
    position de la longueur de la designation la plus longue, qui change a
    chaque devis.
    """
    police = _police(champ)
    reglees = colonnes_demandees(champ, largeur)
    taille = int(champ.taille or 10)

    while True:
        largeurs = _largeur_des_colonnes(feuille, police, lignes, taille)
        gouttiere = taille * GOUTTIERE
        besoin = len(lignes) * taille * INTERLIGNE
        droite = gauche + (largeur if largeur > 0
                           else sum(largeurs) + gouttiere * len(largeurs))

        if reglees is not None:
            # LES COLONNES NE BOUGENT PAS, LEUR CONTENU DOIT Y TENIR.
            # L'exploitant les a calees sous les titres imprimes sur son
            # papier : reduire la police ne deplace donc rien ici, les
            # bords venant du reglage et non de la mesure. Mais un montant
            # plus large que sa colonne deborde vers la GAUCHE quand il est
            # cale a droite, et vient se superposer au prix unitaire --
            # deux nombres l'un sur l'autre, illisibles, et c'est bien pire
            # qu'un texte d'un point plus petit.
            _, imposees = _colonnes_imposees(
                reglees, gauche, droite, gouttiere, len(largeurs))
            tient_en_largeur = all(
                mesuree <= imposee + 0.01
                for mesuree, imposee in zip(largeurs[1:], imposees[1:]))
        else:
            chiffres = (sum(largeurs[1:])
                        + gouttiere * max(len(largeurs) - 1, 0))
            tient_en_largeur = (largeur <= 0
                                or chiffres + largeurs[0] <= largeur)

        tient = tient_en_largeur and (hauteur <= 0 or besoin <= hauteur)
        if taille <= 5 or tient:
            break
        taille -= 1

    feuille.setFont(police, taille)
    bords = [0.0] * len(largeurs)

    if reglees is not None:
        bords, largeurs = _colonnes_imposees(
            reglees, gauche, droite, gouttiere, len(largeurs))
    else:
        # Depuis le bord DROIT du cadre, chaque colonne a la largeur de
        # son contenu le plus large. Les poser depuis la gauche ferait
        # dependre leur position de la designation la plus longue, qui
        # change a chaque devis. Sans largeur de cadre, on se rabat sur la
        # largeur naturelle du tableau : un cadre non dimensionne ne doit
        # pas tout empiler a l'abscisse zero.
        curseur = droite
        for index in range(len(largeurs) - 1, 0, -1):
            bords[index] = curseur
            curseur -= largeurs[index] + gouttiere
        largeurs[0] = max(curseur - gauche, 0.0)

    largeur_designation = largeurs[0]
    haut = bas + hauteur if hauteur > 0 else bas
    ligne_de_base = haut - taille
    for cellules in lignes:
        for index, cellule in enumerate(cellules):
            if not cellule:
                continue
            if index == 0:
                feuille.drawString(
                    gauche, ligne_de_base,
                    _tronque(feuille, police, taille, cellule,
                             largeur_designation))
                continue
            alignement = (ALIGNEMENTS_DU_DETAIL[index]
                          if index < len(ALIGNEMENTS_DU_DETAIL) else 'right')
            if alignement == 'left':
                feuille.drawString(bords[index] - largeurs[index],
                                   ligne_de_base, cellule)
            else:
                feuille.drawRightString(bords[index], ligne_de_base, cellule)
        ligne_de_base -= taille * INTERLIGNE


def _ecrire_multiligne(feuille, champ, texte, gauche, bas, largeur, hauteur):
    """Un bloc de texte, rempli du HAUT du cadre vers le bas.

    Du haut, et non centre : une liste de taches doit commencer sous le
    coût de main-d'oeuvre, a un endroit previsible. Centree verticalement,
    elle se deplacerait a chaque tache ajoutee.

    La taille est reduite tant que le bloc depasse la hauteur du cadre,
    jusqu'a 5 points. En dessous, on laisse deborder : un debordement se
    voit et se corrige, un texte de 3 points ne se lit pas.
    """
    colonnes = _colonnes_du_detail(texte)
    if colonnes is not None:
        _ecrire_tableau(feuille, champ, colonnes, gauche, bas, largeur,
                        hauteur)
        return

    taille = int(champ.taille or 10)
    while True:
        lignes = _lignes_du_cadre(feuille, champ, texte, taille)
        besoin = len(lignes) * taille * INTERLIGNE
        if taille <= 5 or hauteur <= 0 or besoin <= hauteur:
            break
        taille -= 1

    feuille.setFont(_police(champ), taille)

    # La premiere ligne de base est sous le haut du cadre, de la hauteur
    # d'une majuscule : la poser SUR le haut ferait sortir le texte du
    # cadre dessine a l'ecran.
    haut = bas + hauteur if hauteur > 0 else bas
    ligne_de_base = haut - taille
    for ligne in lignes:
        if ligne:
            _ecrire_ligne(feuille, champ, ligne, gauche, ligne_de_base,
                          largeur)
        ligne_de_base -= taille * INTERLIGNE


def _dessiner_image(feuille, flux, gauche, bas, largeur, hauteur):
    """Pose l'image DANS le cadre, en gardant ses proportions.

    preserveAspectRatio, et c'est le point : une signature etiree a la
    largeur du cadre ne ressemble plus a la signature de personne. Elle est
    donc inscrite dans le cadre et centree, quitte a laisser du vide.

    mask='auto' honore la transparence d'un PNG : sans lui, un fond
    transparent devient blanc et masque le modele en dessous.
    """
    from reportlab.lib.utils import ImageReader

    if largeur <= 0 or hauteur <= 0:
        return
    try:
        flux.seek(0)
        image = ImageReader(flux)
    except Exception:
        # Un fichier illisible ne doit pas empecher d'editer le devis.
        return
    feuille.drawImage(image, gauche, bas, width=largeur, height=hauteur,
                      mask='auto', preserveAspectRatio=True, anchor='c')


def _page_de_texte(champs, valeurs, largeur, hauteur, images=None):
    """Une page transparente ne portant que ce qui se superpose au modèle."""
    from reportlab.pdfgen import canvas

    images = images or {}
    tampon = io.BytesIO()
    feuille = canvas.Canvas(tampon, pagesize=(largeur, hauteur))

    for champ in champs:
        if champ.cle in CLES_IMAGE:
            flux = images.get(champ.cle)
            if flux is not None:
                _dessiner_image(
                    feuille, flux, float(champ.x), float(champ.y),
                    float(champ.largeur or 0), float(champ.hauteur or 0))
            continue

        texte = _texte_du_champ(champ, valeurs)
        if not texte:
            continue

        gauche = float(champ.x)
        bas = float(champ.y)
        largeur_cadre = float(champ.largeur or 0)
        hauteur_cadre = float(champ.hauteur or 0)

        feuille.setFillColorRGB(*_couleur(champ))

        if getattr(champ, 'multiligne', False):
            _ecrire_multiligne(feuille, champ, texte, gauche, bas,
                               largeur_cadre, hauteur_cadre)
            continue

        # Un cadre a une seule ligne recevant un bloc tabulaire
        # dessinerait ses tabulations, c'est-a-dire RIEN : deux colonnes
        # collees, sans que l'ecran ne le signale. Les retours a la ligne
        # posaient deja le meme probleme avant les colonnes.
        texte = ' '.join(texte.split())
        taille = _taille_qui_tient(feuille, champ, texte)
        feuille.setFont(_police(champ), taille)

        # La ligne de base, et non le bord du cadre : poser le texte sur « bas »
        # le ferait reposer sur le bord inferieur, jambages compris, et il
        # paraitrait decale vers le bas par rapport au cadre dessine a l'ecran.
        # On le centre verticalement, en tenant compte de la descente.
        if hauteur_cadre > 0:
            ligne_de_base = bas + (hauteur_cadre - taille) / 2 + taille * 0.22
        else:
            ligne_de_base = bas

        _ecrire_ligne(feuille, champ, texte, gauche, ligne_de_base,
                      largeur_cadre)

    # showPage() AVANT save(), et sans condition : un canvas sur lequel rien
    # n'a ete dessine produit un document de ZERO page, et le fusionneur
    # fait « PdfReader(calque).pages[0] » -- donc IndexError, et toute la
    # generation du devis echoue.
    #
    # L'appelant filtrait deja les champs sans valeur, mais ce filtre ne
    # peut pas tout prevoir : une signature dont le fichier existe mais ne
    # se decode pas passe le filtre, puis ne dessine rien. Mesure faite :
    # showPage() donne exactement une page dans les quatre cas (avec ou sans
    # dessin, avec ou sans appel prealable). La garantie est donc ici, et
    # non plus suspendue a la vigilance du filtre.
    feuille.showPage()
    feuille.save()
    tampon.seek(0)
    return tampon


def remplir_modele(quote, template, champs=None):
    """Rend le PDF du devis : le modèle, avec les valeurs écrites dessus.

    Retourne un tampon, comme le reste des générateurs de ce dépôt : la vue le
    passe tel quel à la réponse HTTP, sans matérialiser le fichier deux fois.

    `champs` permet de passer une liste explicite au lieu de la lire sur le
    modèle. C'est ce qui rend la fonction éprouvable sans base de données --
    et, accessoirement, ce qui permettra de prévisualiser un placement avant
    de l'enregistrer.
    """
    from pypdf import PdfReader, PdfWriter

    valeurs = valeurs_du_devis(quote)
    images = images_du_devis(quote)
    if champs is None:
        champs = list(template.fields.all())
    else:
        champs = list(champs)

    lecteur = PdfReader(io.BytesIO(_octets_du_modele(template)))
    nombre_pages = len(lecteur.pages)

    # Un champ place sur une page qui n'existe pas serait perdu en silence :
    # on le dit AVANT de produire le document, plutot que de livrer un devis
    # auquel il manque une valeur sans explication.
    hors_limites = sorted({c.page for c in champs if c.page > nombre_pages})
    if hors_limites:
        raise ModeleDevisError(
            'Le modèle « %s » n’a que %s page(s), mais des champs sont placés '
            'en page %s.' % (
                template.name, nombre_pages,
                ', '.join(str(p) for p in hors_limites),
            )
        )

    ecrivain = PdfWriter()
    for index, page in enumerate(lecteur.pages, start=1):
        # Les champs PORTEURS DE VALEUR, et non tous ceux de la page.
        # Verifie : un canvas reportlab sur lequel rien n'est dessine produit
        # un document de ZERO page, et « pages[0] » levait alors IndexError --
        # toute la generation echouait pour un client sans code ni email.
        # Les champs PORTEURS DE VALEUR : un texte non vide, OU une image
        # disponible. Le filtre ne regardait que le texte, et la signature
        # -- dont la valeur texte est vide par construction -- aurait ete
        # ecartee ici sans jamais etre dessinee.
        champs_de_la_page = [
            c for c in champs
            if c.page == index and (
                images.get(c.cle) is not None if c.cle in CLES_IMAGE
                else _texte_du_champ(c, valeurs)
            )
        ]
        if champs_de_la_page:
            boite = page.mediabox
            texte = _page_de_texte(
                champs_de_la_page, valeurs,
                float(boite.width), float(boite.height),
                images=images,
            )
            page.merge_page(PdfReader(texte).pages[0])
        ecrivain.add_page(page)

    sortie = io.BytesIO()
    ecrivain.write(sortie)
    sortie.seek(0)
    return sortie


# ─── La grille de calage ─────────────────────────────────────────────────────

def generer_grille_de_calage(template, pas=20):
    """Le modèle, avec un quadrillage coté imprimé dessus.

    Placer un champ demande des coordonnées en points PDF comptées depuis le
    BAS de la page. Personne ne les devine, et les chercher par essais
    successifs -- modifier, regénérer, regarder -- prend un temps
    déraisonnable pour une quinzaine de champs.

    Cette grille supprime le problème : on l'imprime ou on l'ouvre, on lit les
    deux nombres à l'endroit voulu, on les saisit. Une fois.
    """
    from pypdf import PdfReader, PdfWriter
    from reportlab.pdfgen import canvas

    lecteur = PdfReader(io.BytesIO(_octets_du_modele(template)))
    ecrivain = PdfWriter()

    for page in lecteur.pages:
        boite = page.mediabox
        largeur, hauteur = float(boite.width), float(boite.height)

        tampon = io.BytesIO()
        feuille = canvas.Canvas(tampon, pagesize=(largeur, hauteur))
        feuille.setLineWidth(0.25)

        # Lignes fines tous les `pas` points, plus marquées tous les 100 :
        # un quadrillage uniforme devient illisible sur un document charge.
        x = 0
        while x <= largeur:
            fort = int(x) % 100 == 0
            feuille.setStrokeColorRGB(0.85, 0.2, 0.2) if fort \
                else feuille.setStrokeColorRGB(0.6, 0.75, 0.9)
            feuille.setLineWidth(0.5 if fort else 0.2)
            feuille.line(x, 0, x, hauteur)
            if fort:
                feuille.setFont('Helvetica', 6)
                feuille.setFillColorRGB(0.85, 0.2, 0.2)
                feuille.drawString(x + 1, 4, str(int(x)))
            x += pas

        y = 0
        while y <= hauteur:
            fort = int(y) % 100 == 0
            feuille.setStrokeColorRGB(0.85, 0.2, 0.2) if fort \
                else feuille.setStrokeColorRGB(0.6, 0.75, 0.9)
            feuille.setLineWidth(0.5 if fort else 0.2)
            feuille.line(0, y, largeur, y)
            if fort:
                feuille.setFont('Helvetica', 6)
                feuille.setFillColorRGB(0.85, 0.2, 0.2)
                feuille.drawString(2, y + 2, str(int(y)))
            y += pas

        feuille.setFont('Helvetica-Bold', 7)
        feuille.setFillColorRGB(0.85, 0.2, 0.2)
        feuille.drawString(
            12, hauteur - 12,
            'Grille de calage — X vers la droite, Y vers le HAUT '
            '(origine en bas à gauche), en points'
        )
        feuille.save()
        tampon.seek(0)

        page.merge_page(PdfReader(tampon).pages[0])
        ecrivain.add_page(page)

    sortie = io.BytesIO()
    ecrivain.write(sortie)
    sortie.seek(0)
    return sortie


def champs_de_formulaire_detectes(template):
    """Noms des champs de formulaire du PDF, s'il en a.

    Un PDF exporté depuis un traitement de texte est le plus souvent « plat » :
    il n'a aucun champ, et seules des coordonnées permettent d'y écrire. Mais
    un PDF préparé comme formulaire en porte, et les relever permet alors de
    proposer un placement automatique plutôt que de faire saisir des
    coordonnées pour rien.

    Renvoie une liste, vide si le PDF est plat.
    """
    from pypdf import PdfReader

    try:
        lecteur = PdfReader(io.BytesIO(_octets_du_modele(template)))
        return sorted((lecteur.get_fields() or {}).keys())
    except Exception:
        # Un PDF illisible ne doit pas empêcher l'écran de s'afficher : le
        # placement par coordonnées reste disponible.
        return []


def nombre_de_pages(template):
    from pypdf import PdfReader

    try:
        return len(PdfReader(io.BytesIO(_octets_du_modele(template))).pages)
    except Exception:
        return 0


def devis_exemple(company):
    """Un devis non enregistré, pour prévisualiser un modèle.

    Prévisualiser avec de vraies valeurs supposerait d'avoir déjà un devis et
    un client — or on règle un modèle AVANT d'en créer. Cet exemple sert à
    vérifier le placement, pas les montants.
    """
    from apps.crm.models import Customer
    from apps.sales.models import Quote

    client = Customer(
        company=company,
        code='CLI-0042',
        name='Entreprise Exemple SARL',
        contact_name='Jean Dupont',
        address='12 rue des Artisans',
        zip_code='57000',
        city='Metz',
        email='contact@exemple.fr',
        phone='03 87 00 00 00',
    )
    quote = Quote(
        company=company,
        number='DEV-%s-0042' % timezone.now().year,
        customer=client,
        issue_date=timezone.now().date(),
        subject='Exemple de placement des champs',
        payment_terms=30,
        total_ht=Decimal('12400.00'),
        total_tva=Decimal('2480.00'),
        total_ttc=Decimal('14880.00'),
        # Renseignes, sinon les cadres de la decomposition resteraient
        # vides a l'apercu -- et l'on ne pourrait pas verifier leur
        # placement, qui est la seule raison d'etre de cet ecran.
        cout_materiels=Decimal('5200.00'),
        cout_fournitures=Decimal('1450.00'),
        cout_main_oeuvre=Decimal('5750.00'),
        taches_principales=(
            'Depose de l’ancien revetement de sol\n'
            'Ragreage et preparation du support\n'
            'Pose du carrelage grand format\n'
            'Joints et finitions, evacuation des gravats'
        ),
    )
    return quote


# ─── Rendu d'une page en image, pour l'éditeur visuel ────────────────────────

ECHELLE_EDITEUR = 2.0
"""Pixels par point PDF dans l'éditeur.

2.0 donne 144 dpi : net à l'écran, et une page A4 tient en ~1191x1684 pixels,
soit une trentaine de kilo-octets en PNG. Un rapport entier simplifie aussi la
conversion que fait l'éditeur — et une conversion simple est une conversion
qu'on peut vérifier de tête.
"""


def rendre_page_en_png(template, numero_page=1, echelle=ECHELLE_EDITEUR):
    """Une page du modèle, en PNG, pour servir de fond à l'éditeur.

    Rendu côté serveur plutôt que par un visionneur JavaScript embarqué :
    pypdfium2 est une roue pure, sans dépendance système, donc installable sur
    une appliance hors ligne — là où embarquer pdf.js ajouterait un mégaoctet
    de JavaScript à maintenir. Et l'échelle est connue exactement, ce qui rend
    la conversion pixels → points exacte plutôt qu'approchée.
    """
    import pypdfium2 as pdfium

    octets = _octets_du_modele(template)
    try:
        document = pdfium.PdfDocument(io.BytesIO(octets))
    except Exception as exc:
        # pypdfium2 leve PdfiumError, pas ModeleDevisError : sans cette
        # traduction, un fichier corrompu faisait repondre 500 a l'ecran de
        # placement au lieu de dire ce qui n'allait pas.
        raise ModeleDevisError(
            'Le modèle « %s » n’est pas un PDF lisible (%s).'
            % (template.name, exc)
        ) from exc
    try:
        if numero_page < 1 or numero_page > len(document):
            raise ModeleDevisError(
                'Le modèle « %s » n’a pas de page %s.'
                % (template.name, numero_page)
            )
        page = document[numero_page - 1]
        image = page.render(scale=echelle).to_pil()
        sortie = io.BytesIO()
        image.save(sortie, format='PNG')
        sortie.seek(0)
        return sortie, float(page.get_width()), float(page.get_height())
    finally:
        document.close()


def dimensions_des_pages(template):
    """Largeur et hauteur de chaque page, en points.

    L'éditeur en a besoin pour convertir : il travaille en pixels depuis le
    HAUT, le PDF compte en points depuis le BAS.
    """
    import pypdfium2 as pdfium

    # Toute defaillance rend une liste VIDE, et l'ecran l'interprete comme
    # « ce PDF n'est pas lisible » -- un fichier corrompu ne doit pas faire
    # echouer la page, mais le dire.
    try:
        octets = _octets_du_modele(template)
        document = pdfium.PdfDocument(io.BytesIO(octets))
    except Exception:
        return []

    try:
        return [
            {
                'numero': index + 1,
                'largeur': float(document[index].get_width()),
                'hauteur': float(document[index].get_height()),
            }
            for index in range(len(document))
        ]
    finally:
        document.close()
