# SIÈCLE Paris — site statique de démonstration

Site éditorial et boutique de démonstration en HTML, CSS et JavaScript natifs. Aucune dépendance npm, aucun framework et aucun service externe ne sont nécessaires pour l'afficher.

## Déployer sur Cloudflare Workers

Ce projet est un site statique HTML/CSS/JavaScript. Pour un nouveau site statique, Cloudflare recommande **Workers Static Assets**. Le dossier `siecle-site/` peut être déployé directement, sans compilation ni dépendances npm.

Depuis le terminal, placez-vous dans ce dossier puis exécutez :

```bash
# À faire une seule fois sur votre ordinateur
npm install --global cf
cf auth login

# Depuis le dossier siecle-site
cf deploy .
```

La commande publie le contenu du dossier comme un Worker statique et affiche l'URL de déploiement. Sans configuration Cloudflare dédiée, le nom du Worker est déduit du nom du dossier (`siecle-site`). Vérifiez ce nom avant de publier : pour mettre à jour un Worker existant qui porte un autre nom, il faut configurer le projet avec ce nom au lieu de créer un Worker distinct.

Le fichier `_headers` est inclus à la racine du dossier et définit les en-têtes de sécurité utilisés par Cloudflare Workers Static Assets.

Documentation officielle : [Cloudflare CLI — déployer un dossier statique](https://developers.cloudflare.com/cf/projects/) et [Workers Static Assets](https://developers.cloudflare.com/workers/static-assets/).

## Prévisualiser en local (facultatif)

Depuis le dossier du projet, lancez un serveur statique :

```bash
python -m http.server 8000
```

Puis ouvrez `http://localhost:8000` dans votre navigateur. Évitez d'ouvrir `index.html` directement : les scripts et ressources locales doivent être servis par HTTP.

## Structure

```text
siecle-site/
├── index.html
├── _headers
├── styles/
│   ├── main.css
│   └── design-studio.css
├── scripts/
│   ├── app.js
│   ├── design-studio.js
│   ├── creator-space.js
│   ├── intro-fallback.js
│   └── data/
│       ├── products.js
│       └── translations.js
├── assets/
│   ├── images/
│   └── products/
├── catalogue_verification.csv
└── recap_photos.csv
```

- `index.html` contient la structure des pages.
- `styles/main.css` contient les styles, les variantes responsive et les animations.
- `scripts/app.js` gère les routes, le rendu des pages, le catalogue, le panier, les formulaires de démonstration et les interactions.
- `scripts/data/products.js` contient les fiches du catalogue.
- `scripts/data/translations.js` contient les traductions de l'interface (français, anglais, espagnol, allemand, italien, portugais et arabe).
- `scripts/intro-fallback.js` permet de fermer l'introduction même si l'application principale ne démarre pas.
- `assets/` est le répertoire canonique des images et illustrations utilisées par le site.


## Accueil éditorial — version campagne

- Accueil retravaillé autour d’un carrousel de trois campagnes : Streetwear, Élégance et Ensembles. Le visiteur arrive directement sur la campagne, sans écran d’introduction plein écran.
- Le monogramme officiel `assets/logo.png` est conservé dans l’en-tête. Le mot « SIÈCLE » vertical est uniquement une signature typographique à l’intérieur du carrousel et disparaît avec lui au défilement.
- Carrousel avec changement automatique toutes les 7 secondes, commandes manuelles, compteur, pause au survol/focus et respect de la préférence de réduction des animations.
- Les trois univers sont présentés sous le carrousel dans une grille éditoriale.
- Les visuels du carrousel proviennent des ressources déjà présentes dans `assets/`.

## Parcours présents

Accueil, collections filtrables et recherchables, fiches produit, page Ensembles (deux tenues), fiches détaillées Ensemble SIÈCLE Signature et Look 001 Blue in Motion, Journal, Drop Room, Archive, Your Style, Community, Community Design, Design Studio, SIÈCLE ID de démonstration, panier et tunnel de commande fictifs, livraison, retours, FAQ et contact.

## Fiches produits

Toutes les cartes du catalogue ouvrent désormais un modèle de fiche éditoriale commun : présentation de la pièce, galerie photo avec navigation, choix de taille, état de disponibilité, ajout au panier et sections détaillées (description, matières/fabrication, dimensions/coupe, entretien, livraison/retours et avis). Les deux fiches spéciales des ensembles conservent leur présentation dédiée.

Les informations qui ne sont pas présentes dans le catalogue — composition exacte, grammage, lieu de fabrication, mesures détaillées, délais ou modalités définitives — sont indiquées comme à confirmer et ne sont pas inventées.

## Catalogue

Le site affiche 42 entrées : les 41 fiches actives du catalogue, dont Ensemble Azur, plus le bandana ajouté dynamiquement. Le 7 décembre 2026, l’utilisateur a confirmé après vérification auprès du fournisseur que les 41 références actives sont disponibles. Elles sont donc présentées comme « Disponible » et peuvent être ajoutées au panier de démonstration. Cette information provient de la vérification de l’utilisateur et n’est pas synchronisée en direct avec le fournisseur. Toutes les fiches actives disposent d’une photographie réelle ; aucun visuel générique « VISUEL À VENIR » ne subsiste dans le catalogue actif.

Les affectations d'images existantes ont été conservées. Les images dupliquées à la racine ont été supprimées ; les fichiers canoniques restent dans `assets/`.

## Démonstration — limites à connaître

- Les prix, tailles, couleurs, techniques, matières, délais, frais, zones desservies, conditions de livraison et de retour sont indicatifs ou à confirmer par la maison.
- Le panier, les favoris, le profil local, les préférences et les commandes fictives sont conservés dans le `localStorage` du navigateur.
- Le profil SIÈCLE ID est volontairement une démonstration locale sans mot de passe ni authentification serveur. Ne saisissez pas de données sensibles.
- Le tunnel de commande ne traite aucun paiement. Le catalogue affiche un stock initial de démonstration de 100 unités par référence, toutes tailles confondues, et le panier limite chaque référence à 100 unités. Ce compteur n'est pas un inventaire réel : il n'est pas synchronisé entre visiteurs, appareils ou fournisseur et ne réserve ni ne décrémente les quantités. Il n'y a pas de gestion de stock ou de commande connectée.
- Les formulaires newsletter, contact et retours ne transmettent aucune donnée.
- Le questionnaire Your Style applique des règles déterministes et n'utilise pas d'intelligence artificielle.
- Aucun avis client vérifié n'est publié. Le nombre d'avis fictif a été retiré de la fiche Ensemble Signature.
- Les visuels manquants ne sont pas remplacés par des photos attribuées au hasard.

## Avant une mise en production commerciale

Connecter un backend pour les comptes et les commandes, un catalogue/stock fiable, un prestataire de paiement, les formulaires, la livraison et les e-mails transactionnels. Valider chaque prix, chaque disponibilité, toutes les caractéristiques produit, les textes juridiques et les traductions. Configurer les domaines, les politiques de sécurité et les outils d'analyse avant la publication.


## Dernière mise à jour du catalogue

Le catalogue contient maintenant 41 références après retrait du T-shirt Raglan slim à manches longues, de Vintage Wash Heavyweight Denim, des Jeans vintage pour hommes à large jambe et du Costume SIÈCLE 001. Toutes les références actives ont une photographie réelle ; aucun placeholder produit n’est utilisé.


## Dernière mise à jour catalogue

La référence `1540788805102166016` (« Jeans vintage vintage en denim… ») possède désormais deux images réelles : face et dos. Voir `catalogue_verification.csv` et `recap_photos.csv` pour le suivi des visuels.


### Dernière mise à jour des visuels

Le T-shirt en coton ample teinté (réf. `1521651385828098048`) dispose maintenant de deux vues réelles dans sa galerie. Son statut a été mis à jour comme disponible après confirmation de l’utilisateur le 7 décembre 2026.


La référence `1561602650431164416` (« Vintage Wash Heavyweight Denim… ») a été retirée du catalogue actif à la demande de l’utilisateur. Les deux images reçues pour cette référence ne sont pas publiées.


Mise à jour des visuels : les **Leggings de yoga lycra pour femmes** (`1663671075085096960`) disposent maintenant de deux vues réelles dans leur galerie. La fiche conserve le statut « Disponible ». Trois fiches utilisent encore le visuel générique.


Mise à jour des visuels : le **T-shirt d’entraînement pour hommes** (`1863665726725310848`) dispose désormais de deux vues réelles dans sa galerie.


### Dernière mise à jour catalogue — retrait des fiches sans photo

- Suppression de **Jeans vintage pour hommes à large…** (`1524540595840983040`).
- Suppression de **Costume SIÈCLE 001** (fiche sans identifiant fournisseur).
- Le catalogue passe de 43 à 41 fiches actives ; les 2 fiches qui utilisaient `assets/product.svg` sont retirées.
- La boutique affiche désormais 42 entrées avec le bandana ajouté dynamiquement.

### Animation du logo
Le monogramme central de l'en-tête présente une ondulation très légère en continu. L'effet respecte le paramètre système `prefers-reduced-motion` et s'arrête pour les visiteurs qui demandent une réduction des animations.


### Animation du logo
Le logo central présente une ondulation chromée continue, réalisée en CSS avec un reflet masqué sur la forme du logo. L’animation respecte `prefers-reduced-motion`.


## Disponibilité catalogue — confirmation utilisateur — 7 décembre 2026

Après vérification directe auprès du fournisseur, l’utilisateur confirme que toutes les 41 références actives du catalogue sont disponibles. Les 21 fiches qui portaient auparavant le statut « Indisponible · TAG SUSPENDU » ont été mises à jour en « Disponible » dans le catalogue, les fiches produits et le fichier de vérification. Les deux références retirées précédemment restent supprimées. Les quantités exactes par taille/couleur et la synchronisation automatique des stocks ne sont pas disponibles dans cette version.


## Stock initial de démonstration — 100 unités par article

Toutes les références actives affichent 100 unités disponibles par article, tailles cumulées. Le panier empêche d'ajouter plus de 100 unités d'une même référence, même si plusieurs tailles sont sélectionnées. Le stock reste une valeur de démonstration statique, locale au code : il ne se décrémente pas à la commande fictive et n'est pas partagé entre visiteurs. Un backend de stock sera nécessaire avant toute vente réelle.


## Visuels portés à contrôler

Trois fiches reçoivent désormais des vues éditoriales sur modèle, avec les photos fournisseur conservées dans leurs galeries. Voir `VISUELS-PORTES-A-VERIFIER.md` pour les associations et les points de contrôle avant publication.


## Lookbooks portés SIÈCLE

Plusieurs fiches produits disposent de nouvelles vues sur modèle et de détails éditoriaux. Les vues fournisseur d’origine restent disponibles dans les galeries. Consulter `VISUELS-PORTES-A-VERIFIER.md` avant publication.


## SIÈCLE Community Design / Design Studio — prototype V1

- Ajout de la page `#community-design` : présentation du programme, des deux modes de création et du parcours de proposition.
- Ajout de la page `#design-studio` : atelier de création sans dépendance externe.
- Prévisualisation volumétrique stylisée sur Canvas 2D avec projection en perspective, rotation libre par glisser, vues avant/arrière/côtés et zoom molette. Ce n'est pas encore un moteur textile 3D avec simulation de drapé, patronage ou rendu de production.
- Modèles de base disponibles : hoodie, T-shirt, veste, sweatshirt, pantalon, short, jupe, sac, casquette, sneaker et concept libre.
- Personnalisation globale ou zone par zone, couleur, rendu matière indicatif, ajout de texte, import PNG/JPG/WebP (2 Mo max), dessin direct sur la face avant, déplacement des éléments, échelle et rotation.
- Sauvegarde locale automatique du brouillon, enregistrement de plusieurs projets, historique simplifié des versions, export d'aperçu PNG et export de projet JSON.
- Le formulaire de candidature exige un profil SIÈCLE ID de démonstration ; les candidatures sont stockées localement dans le navigateur et ne sont pas transmises à SIÈCLE. Les coordonnées sociales ne sont pas affichées publiquement.
- Aucun backend, compte serveur, galerie publique, vote, file d'attente ou workflow d'examen réel n'est connecté dans cette version. Avant le lancement public, il faudra un backend sécurisé, une authentification réelle, du stockage de fichiers, des règles de droits et un dispositif de modération.


## Creator Space — démonstration locale

- Accès à l'espace depuis la navigation ou SIÈCLE ID ; une session locale SIÈCLE ID est requise.
- Tableau de bord affichant les projets enregistrés, les candidatures associées à l'adresse du profil, les statuts locaux, les actualités dérivées des candidatures, le pseudonyme et les préférences de notification.
- Les projets et candidatures sont lus depuis le stockage local du navigateur. Les paramètres du profil et les préférences de notification y sont également conservés.
- Le profil public n'est proposé qu'après sélection d'une création ; sa publication et l'affichage des réseaux sociaux nécessiteront une autorisation distincte du créateur.
- Limite : il ne s'agit pas d'une authentification serveur. Les notifications e-mail, la synchronisation multi-appareils, le suivi par l'équipe SIÈCLE, les décisions réelles et la galerie publique ne sont pas connectés. Ne pas utiliser cette démo pour des données sensibles ou de vraies candidatures.

## Visuels produits

Les fichiers photo du dossier `assets/products/` ne sont pas inclus dans cette version du site : les fiches et cartes produits utilisent le visuel neutre `assets/product.svg` tant que de nouvelles photos nettes et validées ne sont pas prêtes. Les images du site d'origine restent dans l'archive V5 séparée et ne sont pas supprimées de cette sauvegarde.


## Console de gestion SIÈCLE (prototype local)

- Accès de démonstration : lien « Console SIÈCLE (démo) » en bas de page ou route `#siecle-admin`.
- Gestion locale des statuts et retours de candidatures.
- Préparation d'un profil public uniquement après passage au statut « Sélectionnée » et confirmation d'un accord explicite.
- Préparation des scores Creator of the Year selon la formule 60 % communauté / 40 % jury. Le score communautaire est saisi manuellement dans ce prototype ; aucun système de vote réel n'est connecté.
- Publication ou retrait du lauréat et export JSON des données locales.

**Limite importante :** cette console n'est pas une véritable administration sécurisée. Toutes les données restent dans le `localStorage` du navigateur et ne sont ni partagées entre appareils ni transmises à SIÈCLE. Ne pas utiliser pour traiter de vraies candidatures, stocker des documents sensibles ou publier de vraies données de créateurs. Une version de production nécessitera une authentification administrateur, une API serveur, une base de données, des journaux d'audit et des contrôles de consentement côté serveur.

## Creator Awards — calendrier, compte à rebours et révélation (V9)

- La page `#creator-awards` inclut un compte à rebours jours/heures/minutes/secondes vers la prochaine étape configurée, un calendrier des quatre phases, des états automatiques (à venir, période planifiée, terminée) et une section dédiée à la fenêtre du vote.
- Les dates de l'édition 2027 sont à renseigner dans `scripts/data/creator-awards-config.js` (format ISO 8601 avec fuseau, par exemple `2027-05-14T19:00:00+02:00`). Elles restent `null` tant que SIÈCLE ne les a pas validées.
- La console `#siecle-admin` > `Creator Awards` inclut un éditeur de calendrier de démonstration. Les dates sauvegardées dans cette console sont locales à l'appareil/navigateur ; on peut les exporter en JSON, mais elles ne sont pas publiées aux autres visiteurs. Pour rendre le calendrier public, mettre à jour le fichier de configuration puis redéployer.
- La page peut masquer un lauréat prépublié jusqu'à `winnerRevealAt` et joue alors une animation de révélation à l'heure prévue.
- Le vote réel n'est pas activé dans cette version. Les profils finalistes peuvent être affichés, mais aucune voix n'est enregistrée. Un backend et une authentification sécurisés restent nécessaires pour collecter et vérifier les votes, empêcher les votes multiples et synchroniser le résultat entre visiteurs.


## Rubrique Événements — V11

- La navigation principale regroupe désormais les rendez-vous de la maison sous une entrée « Événements ».
- Une barre secondaire contextuelle apparaît sous l'en-tête sur les pages Événements, Grand Show, Community Design, The Creators, Creator Awards, Golden Card, Billetterie et Live. Elle reste masquée sur les autres pages.
- La page de vue d'ensemble rassemble les différents volets avec des liens vers leurs pages dédiées.
- Ajout des pages de présentation Grand Show, Golden Card, Billetterie et Live. Les tarifs, la capacité, les invitations et le partenariat Muse sont explicitement présentés comme des propositions ou des éléments à confirmer.
- Les pages existantes Community Design, The Creators et Creator Awards sont réutilisées : leurs parcours et prototypes ne sont pas dupliqués.
- La barre secondaire défile horizontalement sur mobile et conserve l'état actif selon la page ouverte.


## Rubrique Événements — V12 Calendrier 2027

- La page d'entrée Événements devient un calendrier annuel simple, chronologique et responsive.
- Les dates Community Design sont reprises depuis la configuration 2027 : ouvertures les 12 février, 2 juillet et 5 novembre à 20 h ; clôtures les 28 février, 18 juillet et 21 novembre à 23 h 59 min 59 s (heure de Paris).
- La grande finale et le SIÈCLE Grand Show sont affichés le samedi 18 décembre 2027 à 20 h ; le lieu reste à confirmer. Le tirage Golden Card est indiqué comme prévu pendant la soirée, sous réserve de finalisation du règlement.
- La barre secondaire est réduite à deux entrées : « Calendrier 2027 » et « Grand Show ». Les pages Community Design, The Creators, Creator Awards, Golden Card, Billetterie et Live restent accessibles depuis le calendrier, sans encombrer la navigation.
- Les dates non encore fixées (ouverture de la billetterie, période d'enregistrement Golden Card, informations de lieu) restent indiquées comme à annoncer.

- La page Community Design ne répète plus les trois cartes de dates : elle renvoie vers le calendrier annuel central. La page Creator Awards utilise le même calendrier au lieu d'afficher une seconde table de sessions.


## Rubrique Événements — V13
- `#events` : page de présentation de l'écosystème Événements SIÈCLE.
- `#event-calendar` : calendrier annuel 2027 et toutes les dates de sessions/finale.
- `#grand-show` : présentation du rendez-vous annuel.
- Barre secondaire : Présentation / Calendrier 2027 / Grand Show.
Les modules de billetterie, Golden Card, votes et diffusion restent des présentations de prototype tant que leurs systèmes réels ne sont pas connectés.


## Billetterie — V15 compte à rebours

La page **Événements → Billetterie** affiche un compte à rebours réel jusqu'au 1er octobre 2027 à 20h00, heure de Paris. Les ventes ne sont pas déclenchées automatiquement à zéro : l'ouverture réelle nécessitera une activation explicite après validation du lieu, de la jauge, des tarifs et des services de paiement.

Le parcours interactif de salle d'attente et de réservation simulée reste accessible localement avec l'adresse `http://localhost:8000/?ticket-demo=1#event-tickets`. Il ne réalise aucun paiement et n'envoie aucun billet.


## V16 — calendrier 2027 synchronisé
La page « Événements → Calendrier 2027 » reprend maintenant les 63 échéances du fichier `SIECLE_Calendrier_2027_Apple.ics` accepté : préparation Muse, trois sessions Community Design, trois Drops, Golden Card, invitations, billetterie, Creator Awards et Grand Show. Le compte à rebours de billetterie reste fixé au 1er octobre 2027 à 20h00 (heure de Paris). Les dates demeurent prévisionnelles et soumises aux validations indiquées.


## V17 — Drop Room et dates prévisionnelles 2027

- La page `#drop-room` présente les trois sorties prévues à partir du calendrier Apple 2027.
- DROP 01 : lancement prévu le vendredi 7 mai 2027 à 20 h (heure de Paris).
- DROP 02 : lancement prévu le vendredi 13 août 2027 à 20 h (heure de Paris).
- DROP 03 : présentation en avant-première au SIÈCLE Grand Show le 18 décembre 2027, puis lancement commercial prévu le dimanche 19 décembre 2027 à 10 h (heure de Paris).
- Chaque carte affiche les grandes périodes de conception, de prototypage, de production et de campagne photo/communication, selon le calendrier 2027 enregistré.
- Un compte à rebours réel indique le temps restant avant le prochain lancement prévisionnel.
- Les dates restent indicatives et sont soumises à la validation des prototypes, des fournisseurs et de la logistique.


## V19 — Navigation Événements harmonisée

- La navigation secondaire Événements est limitée aux trois entrées retenues : Présentation, Calendrier 2027 et Grand Show.
- La Billetterie, Golden Card et Live restent accessibles depuis les liens contextuels des pages concernées et du calendrier ; ils ne surchargent pas la navigation secondaire.
- Cette version reste un site de démonstration local : aucune connexion de paiement, de réservation, d'e-mail ou de données partagées n'est activée.


## Golden Map — distribution régionale prévisionnelle (V20)

- Ajout de la page `#event-golden-map`, accessible depuis la page Événements, le Calendrier et la page Golden Card.
- Carte schématique interactive avec neuf zones de distribution ciblées, recherche par ville/zone, filtres Moselle / Meurthe-et-Moselle et panneau de détail.
- Répartition cible affichée : 10 000 flyers au total. Les volumes par zone sont des objectifs de planification, pas des quantités imprimées ou distribuées.
- Suivi des Golden Cards séparé du suivi des flyers ; aucun quota de cartes ni point de dépôt de cartes n'est inventé.
- Les adresses, commerces partenaires, types de lieux, dates exactes et statuts de chaque dépôt restent à renseigner après autorisation. La carte ne publie aucun commerce partenaire non confirmé.
- Ouverture de la carte prévue le 1er septembre 2027 ; les vagues de septembre, octobre et novembre et le maintien de la consultation après le 15 novembre sont présentés comme prévisionnels.
- La carte est une vue schématique, non conçue pour la navigation GPS. Les points affichés sont des repères de zone et ne représentent pas des adresses exactes.

### Golden Map V21 — Google Maps
The Golden Map is now prepared for the Google Maps JavaScript API and Google Places photos. Setup instructions, API key restrictions and the distribution-record JSON schema are documented in `GOLDEN-MAP-GOOGLE.md`. The API key is intentionally blank, and no store locations are preloaded: real stores appear only after a completed distribution is recorded and public display is authorized.
