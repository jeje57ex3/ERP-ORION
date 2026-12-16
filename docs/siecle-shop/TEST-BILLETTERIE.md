# Tester la billetterie SIÈCLE — mode démonstration

Cette version ajoute un parcours de billetterie de démonstration au site SIÈCLE. Elle ne permet aucune vente réelle.

## Lancer le site

1. Décompresser l’archive complète.
2. Ouvrir un terminal dans le dossier `siecle-site`.
3. Sous Windows, double-cliquer sur `LANCER-TEST.bat` (Python doit être installé). Sur Mac/Linux, lancer `python3 -m http.server 8000` dans ce dossier.
4. Ouvrir `http://localhost:8000` dans le navigateur si la page ne s’ouvre pas automatiquement.
5. Aller dans **Événements → Billetterie**.

## Compte à rebours public

La page **Événements → Billetterie** affiche par défaut un compte à rebours réel jusqu'au **1er octobre 2027 à 20h00, heure de Paris**. Le temps restant est recalculé chaque seconde depuis l'horloge du navigateur. À zéro, la page signale que l'échéance prévue est atteinte, mais n'active pas les ventes automatiquement.

## Parcours de démonstration

Pour garder le parcours de test disponible sans l'afficher aux visiteurs, ajoute `?ticket-demo=1` à l'adresse locale :

`http://localhost:8000/?ticket-demo=1#event-tickets`

1. Cliquer sur **Rejoindre la salle d’attente**.
2. Observer le numéro de file et la progression. Le passage se fait automatiquement en 14 secondes. Pour aller plus vite, cliquer sur **Passer à l’accès · test accéléré**.
3. Cliquer sur **Accéder aux billets**.
4. Choisir un tarif, une quantité et saisir un nom ainsi qu’une adresse e-mail de test.
5. Pour tester une invitation Golden Card, choisir l’option correspondante et utiliser le code fictif `GOLDEN-TEST`.
6. Cliquer sur **Simuler le paiement**.
7. Vérifier la confirmation et tester le bouton de renvoi d’e-mail.
8. Utiliser **Réinitialiser le test** pour recommencer.

## Limites de sécurité — à lire avant toute publication

- Le compte à rebours public vise le 1er octobre 2027 à 20h00, mais cette date reste conditionnelle à la validation du lieu et de la jauge. Le parcours de démonstration est accessible seulement avec `?ticket-demo=1`.
- La file est simulée dans le navigateur : elle ne coordonne pas réellement plusieurs visiteurs, ne protège pas contre les robots et ne garantit aucune équité de passage.
- Le paiement est fictif : aucune carte bancaire n’est demandée et aucun encaissement n’a lieu.
- Aucun billet PDF ni QR code n’est créé ou montré sur le site. Aucun e-mail n’est envoyé ; l’interface simule simplement le statut d’un envoi.
- Pour la production, prévoir une file d’attente côté serveur, une réservation temporaire du stock de places, un prestataire de paiement, une génération de billet et de QR code à usage unique, un service d’e-mail transactionnel, une procédure de renvoi sécurisée et un système de scan à l’entrée.
- Les tarifs et le quota de billets devront être confirmés après accord écrit sur le lieu, la jauge et les conditions d’accueil.
