## SIÈCLE Grand Show — billetterie et salle d’attente en mode test — 11/12/2026

- Ajout de l’accès « Billetterie » à la navigation secondaire des événements.
- La page billetterie présente l’ouverture simulée, les quatre catégories de billet prévues et la date d’ouverture publique envisagée au 1er octobre 2027 à 20h00, sous réserve de validation du lieu et de la jauge.
- Ajout d’une salle d’attente interactive de démonstration : numéro de file, progression, compte à rebours court, accès accéléré pour tester le parcours et réinitialisation.
- Ajout d’un parcours de réservation de test avec choix du billet, quantité, coordonnées, total calculé et validation simulée.
- La confirmation n’affiche aucun billet ni QR code. Elle indique uniquement qu’un e-mail aurait été préparé, sans envoyer de message réel.
- Aucun paiement, aucune réservation réelle, aucun billet PDF et aucun QR code ne sont générés. Le code `GOLDEN-TEST` sert uniquement à tester l’option d’invitation Golden Card.
- Une vraie salle d’attente, une file équitable multi-visiteurs, l’encaissement, la génération des billets, l’envoi e-mail et la validation QR nécessiteront un backend et des intégrations sécurisées avant toute mise en production.

## Événements SIÈCLE — calendrier 2027 simplifié — 11/12/2026

- La page d’entrée « Événements » devient un calendrier annuel chronologique, au lieu d’une vue d’ensemble longue composée de nombreux blocs.
- Regroupement des trois périodes Community Design et de la grande finale du 18 décembre 2027 sur une seule page.
- Affichage de chaque date d’ouverture et de clôture avec les heures exactes en heure de Paris.
- Réduction de la navigation secondaire à « Calendrier 2027 » et « Grand Show ». Les pages détaillées restent accessibles depuis le calendrier.
- Les dates encore inconnues (ouverture de la billetterie, période Golden Card et lieu définitif) ne sont pas inventées ; elles sont signalées comme à annoncer ou à confirmer.

## SIÈCLE Creator Awards — animation de la page — 09/12/2026

- Remplacement du visuel SVG statique argenté par un trophée principal doré, avec socle noir et inscriptions SCL / CREATOR OF THE YEAR / 2027.
- Ajout d’une arrivée cinématique, d’un reflet métallique animé, d’un halo orbital, de particules discrètes et d’un flottement très léger.
- Ajout d’une inclinaison 3D subtile pilotée par le pointeur sur ordinateur et de révélations progressives au défilement.
- Respect de la préférence système `prefers-reduced-motion` et adaptation des effets aux petits écrans.
- Animations réalisées en CSS et JavaScript natifs, sans vidéo ni bibliothèque externe.

## SIÈCLE Community Design / Design Studio — prototype V1 — 08/12/2026

- Ajout d'une page de présentation Community Design et d'un accès au Design Studio.
- Ajout d'un atelier de création avec aperçu volumétrique stylisé, rotation, zoom et vues avant/arrière/côtés.
- Ajout de modèles de base pour hoodie, T-shirt, veste, sweatshirt, pantalon, short, jupe, sac, casquette, sneaker et concept libre.
- Ajout de la personnalisation globale ou par zone, de rendus de matières indicatifs, du texte, de l'import PNG/JPG/WebP, du dessin direct sur la surface avant et des contrôles de déplacement, taille et rotation.
- Ajout de la sauvegarde locale automatique, de la gestion de projets, d'un historique simplifié, de l'export PNG et JSON.
- Les soumissions sont des enregistrements locaux de démonstration : aucun backend, aucune authentification serveur et aucune transmission à SIÈCLE ne sont actifs.
- Le modèle 3D est volumétrique et manipulable, mais ne simule pas encore les vrais patrons, coutures, drapés, propriétés physiques ou contraintes industrielles des vêtements.

## Accueil éditorial — 08/12/2026

- Recomposition de l’accueil autour d’un carrousel noir éditorial à trois campagnes : Streetwear, Élégance et Ensembles.
- Suppression de l’écran d’introduction plein écran : le visiteur arrive directement sur la campagne.
- Conservation du logo officiel SCL dans l’en-tête ; ajout du mot « SIÈCLE » vertical uniquement dans la zone du carrousel.
- Ajout des commandes précédent/suivant, indicateurs, compteur et défilement automatique de 7 secondes.
- Pause du carrousel au survol, au focus clavier et lorsque l’onglet est masqué ; prise en compte de `prefers-reduced-motion`.
- Refonte des trois entrées d’univers sous le carrousel.
- Retrait de la promesse de livraison offerte non confirmée dans la bannière supérieure.
- Le panier, les fiches produits, le catalogue et les autres parcours existants sont conservés.

## Modèle de fiche produit unifié — 07/12/2026

- Remplacement de la fiche produit simple par un modèle éditorial réutilisable pour toutes les références ouvertes depuis le catalogue.
- Ajout d'une présentation en trois zones : informations de la pièce, galerie photo avec navigation et panneau d'achat.
- Ajout des sections Description, Matières & Fabrication, Dimensions & Coupe, Entretien, Livraison & Retours et Avis clients.
- Les contenus des sections utilisent uniquement les informations présentes au catalogue ; les données techniques absentes sont explicitement signalées comme restant à confirmer.
- Conservation de la sélection de taille, de l'ajout au panier, de l'état indisponible des références suspendues et des deux fiches spéciales Ensembles.
- Ajout de produits similaires du même univers en bas de fiche.
- Tests statiques : syntaxe JavaScript valide, 42 entrées avec le bandana dynamique, aucun chemin d'image manquant, aucun visuel générique et aucun identifiant HTML dupliqué.

# Journal des modifications

## Version de remise en ordre

- Séparation du HTML, des styles, de la logique applicative et des données catalogue/traductions.
- Ajout du sélecteur de langue manquant qui interrompait le démarrage du JavaScript.
- Suppression de l’ancienne animation Ensemble qui ciblait des éléments inexistants (`#set`, `#unfold`).
- Suppression de l’écouteur de commande dupliqué.
- Sélection d’articles disponibles avec une photographie réelle pour la sélection d’accueil.
- Signalement des fiches qui utilisent encore le visuel générique.
- Retrait du faux compteur d’avis sur l’Ensemble Signature.
- Suppression du mot de passe de démonstration stocké en clair dans le navigateur ; migration des profils locaux existants vers un profil sans mot de passe.
- Suppression des copies d’images identiques à la racine, en conservant les fichiers dans `assets/`.
- Documentation des limites avant toute mise en production.

## Mise à jour photos — 07/12/2026

- Intégration de la photo avant du **T-shirt Crop Dolman pour femmes** (réf. `1540445529941696512`).
- Mise à jour du catalogue de vérification et du récapitulatif des photos.
- Références utilisant encore le visuel générique : 13.

## Mise à jour photos — 07/12/2026 (suite)

- Intégration de deux vues du **Pantalon de yoga évasé pour femmes** (réf. `1540446479100108800`).
- La vue 01 devient l’image principale de la fiche et de la carte catalogue ; les deux vues sont disponibles dans la galerie de détail.
- Références utilisant encore le visuel générique : 12.

## Mise à jour photos — 07/12/2026 (3)

- Intégration de deux vues du **Jeans vintage unisexe à lavage** (réf. `1540447484286029824`).
- La vue de face devient l’image principale de la carte catalogue ; les vues face et dos sont incluses dans la galerie de détail.
- Références précédemment signalées sans photo réelle : 11.


## Mise à jour photos — 07/12/2026 (4)

- Intégration de deux vues du **T-shirt en coton Essential Heavyweight** (réf. `1540793467532431360`).
- La vue de face devient l’image principale de la carte catalogue ; les vues face et dos sont incluses dans la galerie de détail.
- Références utilisant encore le visuel générique : 10.


## Mise à jour photos et catalogue — 07/12/2026 (5)

- Intégration de deux vues du **T-shirt féminin à manches cloches** (réf. `1547424796281802752`).
- La vue avec logo SIÈCLE devient l’image principale ; la seconde vue complète la galerie.
- Suppression du **T-shirt Raglan slim à manches longues** (réf. `1540449262268272640`) du catalogue, à la demande de l’utilisateur.
- Le catalogue passe de 45 à 44 références ; 8 fiches utilisent encore le visuel générique.


## Mise à jour photos — 07/12/2026 (6)

- Intégration de deux vues du **Jeans vintage vintage en denim** (réf. `1540788805102166016`).
- La vue avant avec marquage SIÈCLE MMXXVI devient l’image principale ; la vue arrière avec détail étoile complète la galerie.
- Le produit conserve son statut « Disponible ».
- Références utilisant encore le visuel générique : 7.


## Mise à jour photos — 07/12/2026 (7)

- Intégration de deux vues du **T-shirt en coton ample teinté à l’…** (réf. `1521651385828098048`).
- La face avec logo SIÈCLE devient l’image principale ; le dos complète la galerie.
- Le statut fournisseur « Indisponible · TAG SUSPENDU » est conservé.
- Références utilisant encore le visuel générique : 6.


## Mise à jour catalogue — 07/12/2026 (8)

- Suppression de **Vintage Wash Heavyweight Denim…** (réf. `1561602650431164416`) du catalogue actif, à la demande de l’utilisateur.
- Les images fournies pour cette référence ne sont pas intégrées puisque le produit est retiré.
- Le catalogue passe de 44 à 43 références ; le nombre de fiches utilisant le visuel générique passe de 6 à 5.


## Mise à jour photos — 07/12/2026 (9)

- Intégration de deux vues du **T-shirt de yoga en blocs de couleurs…** (réf. `1561598624101847040`), confirmées par l’utilisateur.
- La vue de face est l’image principale ; la vue arrière complète la galerie.
- Le produit conserve son statut fournisseur « Disponible ».
- Références utilisant encore le visuel générique : 4.


## Mise à jour photos — 07/12/2026 (10)

- Intégration de deux vues des **Leggings de yoga lycra pour femmes** (réf. `1663671075085096960`).
- La vue de face avec logo SIÈCLE est l’image principale ; la vue arrière complète la galerie.
- Le produit conserve son statut « Disponible ».
- Références utilisant encore le visuel générique : 3.


## Mise à jour photos — 07/12/2026 (11)

- Intégration de deux vues du **T-shirt d’entraînement pour hommes** (réf. `1863665726725310848`).
- La vue de face avec zip et logo SIÈCLE est l’image principale ; la vue arrière complète la galerie.
- Le produit conserve son statut « Disponible ».
- Références utilisant encore le visuel générique : 2.


## Mise à jour catalogue — 07/12/2026 (12)

- Suppression de **Jeans vintage pour hommes à large…** (`1524540595840983040`) à la demande de l’utilisateur.
- Suppression de **Costume SIÈCLE 001**, qui ne disposait pas de photographie réelle.
- Retrait des deux lignes correspondantes du catalogue de vérification.
- Le catalogue passe de 43 à 41 références ; les visuels génériques passent de 2 à 0.
- Le compteur statique du site passe de 44 à 42 pièces, bandana inclus.

## Navigation des ensembles — 07/12/2026

- Création d’une page **Ensembles** réunissant les deux tenues complètes dans une même vue.
- Ajout de deux cartes cliquables : **Ensemble SIÈCLE Signature** ouvre `#ensemble-azur` et **Blue in Motion — Look 001** ouvre `#lookbook`.
- Conservation intégrale des deux pages détaillées existantes, de leurs galeries, sélecteurs de tailles et actions d’ajout au panier.
- Remplacement des deux entrées de navigation séparées par une seule entrée **Ensembles**.
- Mise à jour des accès à la section Lookbook depuis l’accueil pour passer par la page commune.
- L’entrée **Ensembles** reste active dans le menu lors de la consultation de l’une des deux fiches détaillées.

## Accueil — mise en avant de l'Ensemble Signature — 07/12/2026

- Remplacement du visuel principal bleu de l'accueil par la photographie détourée des deux modèles en Ensemble SIÈCLE noir.
- Composition du visuel sur le décor du pont au coucher du soleil, déjà utilisé sur la fiche Ensemble Signature, avec cadrage adapté aux écrans mobiles.
- Mise à jour du titre, du texte de présentation et des appels à l'action de l'accueil pour diriger vers la fiche `#ensemble-azur` et la page commune `#ensembles`.
- Mise à jour du titre et de la description de la page pour refléter la Collection Signature.
- Les fiches détaillées Ensemble SIÈCLE et Blue in Motion restent inchangées.

## Adaptation mobile — décembre 2026

- Navigation mobile restructurée sur deux rangées : logo centré, actions essentielles visibles et menu principal défilant horizontalement.
- Accueil réorganisé pour mettre l'Ensemble Signature en avant avec une image plus haute et un bloc éditorial sous le visuel.
- Catalogue optimisé pour téléphone : recherche pleine largeur, filtres défilants, grille de deux produits et contrôles tactiles agrandis.
- Pages Ensembles, Ensemble Signature, Lookbook et fiches produits réorganisées en colonnes verticales.
- Galeries, sélecteurs de taille, boutons d'achat, onglets de détails, panier, formulaires et pied de page ajustés aux petits écrans.
- Ajout de règles spécifiques aux écrans de 390 px et 360 px pour réduire les débordements horizontaux.

Contrôles effectués : analyse syntaxique CSS, vérification syntaxique JavaScript, identifiants HTML uniques et références locales statiques présentes. Le rendu Chrome automatisé n'a pas pu être finalisé dans l'environnement de travail ; une vérification visuelle sur appareil réel reste recommandée avant publication.

## Animation du monogramme — 7 décembre 2026
- Ajout d'une ondulation argentée très légère et continue sur le logo central de l'en-tête.
- Animation réalisée avec un filtre SVG, sans déplacer ni redimensionner le logo.
- L'effet est désactivé lorsque `prefers-reduced-motion: reduce` est activé.


## Correctif logo animé — 7 décembre 2026

- Remplacement du filtre SVG appliqué à une image HTML par un reflet CSS masqué avec l’alpha du logo PNG.
- Ajout d’une ondulation 3D très légère et d’un balayage argenté en continu sur le logo de navigation.
- Animation coupée lorsque `prefers-reduced-motion: reduce` est activé.

- Correctif suivant : animation du logo refaite en CSS avec un reflet masqué sur la transparence du PNG, plus léger et compatible avec la navigation mobile. Version de la feuille de style incrémentée pour contourner le cache navigateur.


## Disponibilité des références — 7 décembre 2026
- L’utilisateur a vérifié directement auprès du fournisseur et confirmé que les 41 références actives sont disponibles.
- Mise à jour des 21 anciennes mentions « Indisponible · TAG SUSPENDU » vers « Disponible » dans les données du catalogue et le tableau de vérification.
- Les contrôles de disponibilité dans les fiches et les boutons d’ajout au panier sont désormais actifs pour ces références.
- Cette disponibilité est issue de la confirmation manuelle de l’utilisateur ; les quantités par taille/couleur ne sont pas synchronisées en temps réel.


## Stock initial de démonstration — 100 unités par référence

- Ajout du champ `stock: 100` à toutes les références du catalogue, y compris l'Ensemble Azur.
- Ajout d'un stock initial de 100 unités au bandana dynamique, à l'Ensemble SIÈCLE Signature et aux pièces du Look 001.
- Affichage de 100 unités disponibles sur les cartes et fiches produit.
- Panier plafonné à 100 unités par référence, toutes tailles confondues ; les quantités déjà enregistrées localement sont ramenées à cette limite.
- Cette valeur est une configuration de démonstration non synchronisée entre visiteurs et non reliée au fournisseur ; les commandes fictives ne décrémentent pas le stock.

## Visuels portés — lot de 3 articles

- Ajout des vues éditoriales sur mannequin pour le T-shirt rose oversize, la chemise rayée et le pantalon noir large.
- Les photos de référence envoyées par l’utilisateur sont conservées en galerie après les vues générées.
- Le pantalon large est rattaché provisoirement à la référence 1562326947214131200 ; contrôle demandé dans `VISUELS-PORTES-A-VERIFIER.md`.

## Lookbooks portés — intégration multi-articles

- Ajout de lookbooks sur 26 fiches supplémentaires, avec vues face/dos/profil et détails.
- Conservation des visuels fournisseur dans chaque galerie pour comparaison.
- Liste des associations à contrôler dans `VISUELS-PORTES-A-VERIFIER.md`.

## Amélioration HD des visuels portés

- Nettoyage, agrandissement et accentuation légère de 133 images portées/détails.
- Suppression des fines bordures de découpe qui créaient des lignes dans certaines images.
- Conservation des originaux dans `assets/products/modeles-sources-originales/`.


## Version 5 — Creator Space

- Ajout de la route `#creator-space` et d'un lien depuis la navigation et SIÈCLE ID.
- Tableau de bord local : projets du Design Studio, candidatures, statuts, notifications dérivées des candidatures, profil créateur privé et préférences configurables.
- Accès au Creator Space soumis à une session SIÈCLE ID locale.
- Les candidatures du Design Studio exigent désormais une session SIÈCLE ID connectée (et non un simple profil de démonstration enregistré).
- Aucun backend, envoi d'e-mail, authentification serveur ou workflow administrateur n'est ajouté dans cette version.


## V6 — The Creators & Creator Awards

- Ajout des routes The Creators et Creator Awards dans la navigation, le pied de page et les espaces de la page d’accueil.
- Page The Creators avec campagne éditoriale, galerie, recherche et fiches développables.
- Les profils publics sont masqués par défaut et ne peuvent apparaître qu’avec sélection, publication et accord explicite.
- Page Creator Awards avec un seul trophée Creator of the Year, formule 60 % communauté / 40 % jury SIÈCLE et état d’attente sans lauréat fictif.
- Ajout de `COMMUNITY-CREATORS-AWARDS.md` qui documente les données de publication et les limites de la démo.
- Exclusion des 210 images du dossier `assets/products/` du paquet du site, conformément à la décision de reporter le travail photo produit ; le catalogue utilise le visuel neutre `assets/product.svg` en attendant de nouveaux visuels validés.


## V7 — Console interne SIÈCLE (prototype local)

- Ajout de `#siecle-admin` et du lien discret « Console SIÈCLE (démo) » en pied de page.
- Vue des candidatures présentes dans le stockage local, avec modification du statut, retours privés et historique des changements.
- Préparation/publication des profils créateurs uniquement si la création est sélectionnée et le consentement confirmé ; consentement social distinct.
- Vue des profils publics et possibilité de les dépublier.
- Saisie manuelle des scores 60/40 et calcul pondéré pour préparer Creator of the Year ; aucun vote réel n'est collecté.
- Publication/retrait du lauréat et export JSON de sauvegarde.
- Avertissement explicite : prototype local non sécurisé, à remplacer par un backend avant toute utilisation réelle.

## V9 — SIÈCLE Creator Awards : première version du parcours événementiel (calendrier générique remplacé en V10)

- Ajout du compte à rebours dynamique vers la prochaine étape planifiée (jours, heures, minutes, secondes).
- Ajout du calendrier des quatre étapes : dépôt des créations, sélection des finalistes, vote communautaire et révélation du lauréat.
- Ajout des états automatiques de phase et de la section de vote avec candidats publiquement autorisés.
- Ajout d'une révélation programmée du Creator of the Year, avec animation, si un lauréat a été publié localement.
- Ajout d'un éditeur de calendrier dans la console locale, avec validations chronologiques, export JSON et réinitialisation.
- Les dates restent non définies par défaut. Les paramètres locaux ne sont pas synchronisés entre visiteurs ; le fichier de configuration doit être mis à jour puis redéployé pour une publication publique.
- Les votes officiels restent désactivés tant qu'une API sécurisée et l'authentification des votants ne sont pas reliées.


## V10 — Calendrier officiel Community Design & cérémonie Creator Awards — 9 décembre 2026

- Intégration du calendrier 2027 confirmé : sessions du 12 au 28 février, du 2 au 18 juillet et du 5 au 21 novembre. Les trois ouvertures ont lieu à 20 h ; les clôtures sont configurées en fin de journée, heure de Paris.
- Grande finale programmée au samedi 18 décembre 2027 à 20 h (Europe/Paris).
- Remplacement de l'ancien calendrier de quatre phases génériques par trois sessions datées, un compte à rebours dynamique vers la prochaine ouverture ou la clôture en cours, puis vers la grande finale.
- Ajout du programme annuel : Drop 01, Drop 02 et Drop 03 ; chaque gagnant de session fait produire et commercialiser son vêtement par SIÈCLE.
- Ajout du parcours des trois collections complètes et de la grande finale Community + jury, formule 60/40 conservée.
- Ajout du déroulement de la cérémonie en sept temps, d'un lecteur de révélation étape par étape et d'une ambiance sonore synthétique activable après interaction utilisateur.
- Ajout des trophées de podium bronze et argent dans les scènes de révélation ; le trophée or reste consacré au Creator of the Year.
- Ajout d'une publication de podium en console : top 3 calculé depuis les scores 60/40 et fiches de collections préparées depuis les profils autorisés. Les résultats restent masqués sur la page publique jusqu'à la date et l'heure de la finale.
- Ajout de la règle « aucun résultat intermédiaire visible publiquement » : aucun compteur de likes ou votes, classement provisoire, barre de progression ni pourcentage de tête. Les scores et classements ne paraissent qu'après la révélation.
- Mise à jour de la page Community Design, de la documentation et des versions de cache des scripts/styles.
- Rappel : le site reste une démonstration locale ; les votes réels, la synchronisation multi-visiteurs et la console sécurisée nécessitent un backend.

## V13 — Présentation de la rubrique Événements
- Ajout d'une page de présentation expliquant le rôle de l'espace Événements, ses programmes et les parcours possibles pour le public.
- Séparation entre la page Présentation (`#events`) et le Calendrier 2027 (`#event-calendar`).
- Navigation secondaire simplifiée : Présentation, Calendrier 2027 et Grand Show.
- Les informations non confirmées (lieu, billetterie, modalités Golden Card) restent signalées comme étant en préparation.

## SIÈCLE Grand Show — compte à rebours réel avant la billetterie — 11/12/2026

- La page publique « Billetterie » affiche désormais un compte à rebours calculé en direct jusqu'au 1er octobre 2027 à 20h00, heure de Paris.
- Le temps restant est recalculé à chaque seconde à partir de l'horloge réelle du navigateur et d'un instant de référence explicite en Europe/Paris (UTC+02:00 à cette date).
- À l'arrivée de l'échéance, le compte à rebours s'arrête à zéro et la page indique que la date prévue est atteinte, sans ouvrir automatiquement les ventes.
- Les tarifs sont présentés comme des propositions non contractuelles. Le lieu, la jauge et les conditions restent à confirmer.
- L'ancien parcours de salle d'attente et d'achat simulé est conservé dans un accès de test local séparé : `?ticket-demo=1#event-tickets`.
- Aucun paiement, aucune réservation, aucun e-mail et aucun billet réel ne sont activés par cette version.


## V17 — Drop Room : programme des sorties 2027

- Remplacement du contenu provisoire de `#drop-room` par une page éditoriale dédiée aux trois drops communautaires de 2027.
- Ajout des dates de lancement prévues : DROP 01 le 7 mai à 20 h, DROP 02 le 13 août à 20 h et DROP 03 le 19 décembre à 10 h (heure de Paris).
- Ajout des principales périodes de conception, prototypes, production et campagne de lancement, reprises du calendrier Apple 2027.
- Ajout d'un compte à rebours dynamique vers le prochain lancement prévu, calculé à partir de l'heure réelle du navigateur et d'un horodatage avec fuseau Europe/Paris.
- Le DROP 03 est indiqué comme présenté lors du Grand Show du 18 décembre avant son lancement commercial prévu le lendemain.
- Les dates sont expressément qualifiées de prévisionnelles ; aucun stock, achat ou accès membre réel n'est activé par la page.


## V18 — Drop Room à quatre chapitres
- Ajout du DROP 04 · GRAND SHOW, édition événementielle du 18 décembre 2027 à 20h00.
- La Drop Room distingue les trois sorties issues de Community Design et le quatrième chapitre présenté sur scène.
- Le compte à rebours choisit désormais chronologiquement le prochain rendez-vous, y compris le Grand Show du 18 décembre avant le lancement commercial du DROP 03 le 19 décembre.
- Précision affichée : le DROP 04 est une présentation événementielle, pas une vente en ligne distincte.


## V19 — Harmonisation de la navigation Événements
- Retrait de l'entrée Billetterie de la barre secondaire.
- Conservation de trois entrées : Présentation, Calendrier 2027 et Grand Show.
- Les accès Billetterie restent disponibles depuis les pages Grand Show, Calendrier et Golden Card.
- Mise à jour des références de cache de la page d'accueil.


## V20 — Golden Map
- Ajout de la page interactive Golden Map, avec neuf zones de distribution ciblées et un objectif de répartition de 10 000 flyers.
- Ajout de la sélection de zone depuis les repères de carte ou les fiches de répartition, des filtres départementaux et de la recherche par ville ou secteur.
- Affichage des informations de dépôt (adresse, type de lieu, date et statut) comme restant à compléter après accord des commerces ; aucun partenaire fictif n'est affiché.
- Séparation explicite du suivi des flyers et des Golden Cards ; les données de répartition des cartes ne sont pas inventées.
- Ouverture prévue de la carte au 1er septembre 2027 et présentation des trois vagues de distribution prévisionnelles.
- La carte est schématique et ne remplace pas un service de navigation GPS.

## V21 — Google Maps Golden Map
- Replaced the schematic SVG with a Google Maps JavaScript API map and clickable city markers for the 21 target municipalities.
- Added separate Flyers and Golden Cards display layers.
- Added data-driven shop pins that only appear for completed, publicly authorized distribution records.
- Added on-demand Google Places photos with returned author attributions.
- Added `data/golden-map-locations.json` and setup notes in `GOLDEN-MAP-GOOGLE.md`.
- Google API key intentionally left blank; real map and store photos require a restricted key, enabled Maps JavaScript API and Places API (New), and billing.


## V22 — Soutenir le SIÈCLE Grand Show
- Ajout d'une page dédiée au soutien participatif du Grand Show 2027.
- Présentation des contributions indicatives (5 €, 10 €, 20 €, 50 €, 100 € et montant libre), sans activer de paiement.
- Ajout d'une explication des postes de dépenses envisagés et d'un engagement de transparence avant et après l'événement.
- Ajout de liens depuis la présentation des événements et la page Grand Show, sans alourdir la navigation secondaire.
- Précision visible : la collecte, la plateforme et les modalités restent à définir ; aucun paiement n'est possible sur cette version.
