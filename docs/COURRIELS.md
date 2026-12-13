# Les courriels d'Orion ERP

Où les régler, comment savoir pourquoi ils n'arrivent pas, et pourquoi un
envoi réussi ne garantit pas une remise.

## Où ça se règle

**`/orion-admin/courriels/`** — menu Super Admin → Courriels.

Le serveur SMTP, le port, le chiffrement, l'identifiant, le mot de passe et
l'adresse d'expédition sont stockés en base de données. Aucun accès SSH,
aucun redémarrage de service. Le mot de passe est chiffré avec la clé
`ORION_SECRET_ENCRYPTION_KEY` générée au provisionnement.

Les variables `EMAIL_*` du fichier `.env` subsistent comme **repli**, employé
tant que la case « Envoyer réellement les courriels » n'est pas cochée.

## Mettre en route

Deux chemins. Le premier est plus simple et arrive à destination ; le second
ne dépend de personne.

### Chemin 1 — un service d'envoi tiers (recommandé)

Brevo, Mailgun, Amazon SES, OVH, Scaleway : tous donnent un hôte, un port, un
identifiant et un mot de passe. Les enregistrements d'authentification à
poser dans votre DNS sont fournis par le service, et la question du DNS
inverse (voir plus bas) est déjà réglée de leur côté.

1. Créez le compte, relevez les quatre valeurs SMTP.
2. Reportez-les sur `/orion-admin/courriels/`.
3. Cliquez **Enregistrer et envoyer un test**. L'erreur du serveur, s'il y en
   a une, s'affiche mot pour mot.
4. Une fois le test réussi, cochez « Envoyer réellement les courriels ».
5. Ajoutez les enregistrements SPF et DKIM que le service indique.

### Chemin 2 — le relais auto-hébergé

Le dépôt fournit `deployment/proxmox-appliance/scripts/setup_mail_relay.sh`,
qui installe Postfix et OpenDKIM en mode « envoi seul » : l'écoute se limite
à `127.0.0.1:25`, donc le relais ne peut pas devenir ouvert.

```
pct exec 100 -- env DOMAIN=votre-domaine.fr \
  MAIL_HOSTNAME=mail.votre-domaine.fr \
  /bin/bash /opt/orion/backend/deployment/proxmox-appliance/scripts/setup_mail_relay.sh
```

Le script affiche ensuite les enregistrements SPF, DKIM et DMARC exacts à
ajouter. Puis, sur `/orion-admin/courriels/` : hôte `127.0.0.1`, port `25`,
chiffrement « Aucun », pas d'identifiant.

**Le prérequis qui bloque le plus souvent** est le PTR, ci-dessous.

## Pourquoi un courriel part sans arriver

Un test réussi prouve seulement que votre serveur a **accepté** le message.
La remise dépend ensuite de quatre choses, toutes dans le DNS :

| | Ce que c'est | Qui le pose |
|---|---|---|
| **SPF** | Autorise votre serveur à écrire au nom du domaine | Vous, dans votre DNS |
| **DKIM** | Signature cryptographique du message | Le relais ou le service le génère ; vous publiez la clé |
| **DMARC** | Ce que le destinataire doit faire si SPF ou DKIM échoue | Vous |
| **PTR** | L'IP d'envoi se résout vers le nom du serveur de mail | **L'hébergeur de la machine** |

Le PTR, ou DNS inverse, est celui sur lequel l'auto-hébergement échoue. Il ne
se configure pas sur le serveur : il se demande à qui possède l'adresse IP.
Une ligne résidentielle ne l'obtient généralement pas, et Gmail comme Outlook
rejettent ou classent en indésirable un expéditeur sans PTR cohérent. C'est la
raison principale de préférer le chemin 1.

À noter pour l'appliance : l'enregistrement A du nom de mail doit être en
**DNS-only**, pas proxifié par Cloudflare — le proxy Cloudflare ne relaie pas
le SMTP.

## Diagnostiquer

**La page elle-même** garde le résultat de la dernière tentative, réussie ou
non, avec le message du serveur. Ce motif survit à la requête : un envoi
déclenché par une tâche de fond échoue loin de tout écran, et la trace reste
lisible ici.

**Le contrôle de santé** (`apps/system_observability`) ouvre une vraie
connexion SMTP et remonte l'erreur. Il signale aussi — et c'est nouveau — le
cas où l'ERP n'envoie **rien** : un backend « console » ou « mémoire » était
auparavant déclaré en bon état, avec la mention « pas de SMTP à vérifier ».

**Les journaux.** Quatre endroits du code envoient avec `fail_silently=True`,
pour qu'un courriel manqué ne fasse pas échouer l'opération qui le déclenche —
une invitation au portail client ne doit pas annuler l'inscription. L'échec
est désormais journalisé quand même, sous le logger `orion`. Avant, Django
l'absorbait dans son propre backend et il n'en sortait rien : c'est l'origine
de « les mails ne fonctionnent pas » sans aucune indication.

## L'apparence — la charte des e-mails

**`/erp/charte-email/`** — menu Paramètres → Charte des e-mails. **Une par
entreprise**, à la différence du serveur d'envoi ci-dessus qui est unique
pour la machine.

Logo et son emplacement, couleurs (en-tête, fond, carte, texte, titres,
liens, boutons, bordures), arrondis, largeur, police, taille du texte,
en-tête et pied de page.

### Ce que la charte habille, exactement

| Courriel | Habillé |
|---|---|
| Code d'accès à l'ERP (`accounts`) | oui |
| Code d'accès à l'espace client (`portals`) | oui |
| Confirmation d'adresse, attente, validation, refus (`portals`) | oui |
| Notification interne de nouvelle demande | oui |
| Campagnes commerciales (avec blocs) | oui |
| Confirmation de commande des boutiques | **non** — identité de marque |
| Réinitialisation de mot de passe des boutiques | sans objet — texte seul |
| Automatisations (`smart_automations`) | sans objet — texte seul |

**Ni les devis ni les factures**, et ce n'est pas un oubli : aucun module ne
les envoie par courriel. Ce sont des PDF que l'on télécharge ou imprime.

### La partie texte n'est plus vide

Les cinq courriels d'inscription au portail partaient avec une partie texte
**vide** (`message=''`). Deux conséquences : les filtres anti-indésirables
notent défavorablement un message HTML sans équivalent texte — et ces
messages portent le lien de confirmation sans lequel aucun compte ne se crée
— et les messageries d'entreprise qui bloquent l'affichage HTML, ce que
plusieurs font par défaut, n'affichaient rien du tout.

Une version texte est maintenant dérivée du HTML rendu, **avec les adresses
des boutons listées à la fin** : sans elles, le texte serait lisible et
inutilisable, un bouton ne gardant que son libellé. Ce n'est pas aussi
propre qu'un gabarit texte écrit à la main, et cela ne prétend pas l'être :
c'est ce qu'on peut garantir pour tout gabarit HTML existant sans en
réécrire sept. L'aperçu de droite se met à jour en réglant, sans
rien enregistrer, et **« M'envoyer un essai »** expédie le message pour de
vrai à l'adresse du compte connecté.

**Rien n'est obligatoire.** Chaque couleur laissée vide reprend celle de
l'entreprise (`primary_color`, `secondary_color`), déjà saisie sur sa fiche.
Une charte vide rend donc un courriel correct : personne n'est obligé de
remplir trente champs pour envoyer un message.

**Videz un champ pour revenir à l'automatique.** Le carré de couleur sert à
choisir, pas à effacer — un sélecteur de couleur natif ne peut pas être vide
(le standard HTML impose un `#rrggbb`), c'est pourquoi la valeur se saisit
dans le champ texte à côté.

### Pourquoi quatre polices seulement

Gmail, Outlook et Apple Mail ignorent `@font-face` et la plupart des
`<link>`. Une police web donnerait un rendu impeccable à l'écran de
conception et un rendu de repli chez le destinataire. Les quatre choix
proposés sont des piles de polices présentes sur les systèmes.

Le **code d'accès au portail** reste en largeur fixe quelle que soit la
charte : en police à empattements, un « 5 » et un « S » se confondent, et ce
code se recopie à la main.

### Un aperçu n'est pas une preuve

Outlook sur Windows rend avec le moteur de Word : il ignore `box-shadow`, ne
connaît ni `flex` ni `grid`, et coupe la carte au-delà de 600 pixels de large
au lieu de la réduire. Gmail supprime la balise `<style>` dans sa version
mobile. Le cadre d'aperçu, lui, est un navigateur moderne et affiche tout.
**Faites un essai réel avant d'annoncer la charte posée.**

## Les campagnes commerciales et leurs blocs

**`/crm/campagnes/`** — menu CRM → Campagnes e-mail.

Le message se compose en **blocs** : titre, paragraphe, liste à puces, image,
bouton, séparateur, espace, ajoutés et réordonnés à l'écran, avec aperçu.

**Pourquoi des blocs et non un éditeur de texte enrichi.** Un éditeur riche
produit du HTML saisi par l'exploitant, envoyé dans le courriel de ses
clients : c'est une injection, et c'est pour l'éviter que ces campagnes ne
partaient qu'en texte brut. Avec des blocs, l'exploitant saisit des
*valeurs* ; le HTML est assemblé par l'ERP, qui échappe chacune. La mise en
forme devient possible sans que personne n'écrive de balise.

**Sans bloc, rien ne change** : la campagne part en texte simple, avec le
contenu du champ « Message ». C'est le cas des campagnes composées avant la
charte, et elles ne doivent pas changer d'apparence.

Dès qu'il y a un bloc, le courriel part en **deux versions**, HTML et texte.
Un courriel HTML sans équivalent texte est noté défavorablement par la
plupart des filtres, et le texte est la seule version que lisent les
destinataires dont la messagerie bloque l'affichage HTML. L'adresse des
boutons y est écrite en entier : un « cliquez ici » sans adresse est
inutilisable.

Le lien de désabonnement et la mention de relation commerciale sont apposés
**par le code**, dans les deux versions, sans qu'on puisse les oublier.

## Qui envoie quoi

| Endroit | Message |
|---|---|
| `apps/portals/services/signup_service.py` | Inscription au portail client |
| `apps/ecommerce/auth_views.py` | Réinitialisation de mot de passe des boutiques |
| `apps/ecommerce/order_emails.py` | Confirmation de commande |
| `apps/smart_automations/services.py` | Automatisations |
| `apps/launch/views.py` | Avertissement aux administrateurs |
| `apps/portals/services/acces_portail.py` | Code d'accès à l'espace client |
| `apps/accounts/services/code_provisoire.py` | Code d'accès à l'ERP |
| `apps/crm/services/campagnes.py` | Campagnes commerciales |

Les boutiques composent leur propre expéditeur par marque
(`no-reply@siecle.fr`, `no-reply@lunea.fr`). L'adresse d'expédition de la page
ne les remplace pas : elle ne s'applique qu'aux messages qui n'ont rien
choisi. Un seul serveur d'envoi avec plusieurs adresses d'expéditeur est le
montage habituel.

## Ce qui n'est pas fait

- **Un SMTP par entreprise.** Les réglages sont uniques pour l'appliance. Le
  serveur est commun à toutes les sociétés hébergées, et seule l'adresse
  d'expédition varie. Un serveur par entreprise serait une extension.
- **Le relais installable depuis l'interface.** `setup_mail_relay.sh` demande
  les droits root et des enregistrements DNS que vous devez créer de toute
  façon.
- **Une file d'attente avec réessais.** Un courriel manqué est journalisé,
  pas rejoué.
- **Les confirmations de commande des boutiques ne passent pas par la
  charte.** `templates/emails/siecle/` et `templates/emails/lunea/` portent
  l'identité de leur marque, qui n'est pas celle d'une entreprise de l'ERP :
  les habiller avec la charte effacerait précisément ce qui les distingue.
- **`portal_account_invite.html` n'est envoyé par aucun code.** C'est un
  reste du mécanisme d'invitation par lien, remplacé par le code provisoire
  parce que ce lien ouvrait une session à qui possédait l'URL. Le gabarit a
  été converti à la charte au cas où il serait rebranché, mais rien ne le
  déclenche aujourd'hui.
