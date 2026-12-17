# Mettre la boutique en ligne

Écrit pour : la personne qui exploite la boutique depuis l'ERP — pas pour
un développeur. Aucune de ces étapes ne demande de terminal.

Ce document décrit la mise en service du paiement réel sur un site livré en
fichiers, tel que `siecle.shop`. La chaîne complète est en place : le
catalogue est tenu dans l'ERP, le site l'affiche, le client paie par carte
chez Stripe, et la commande revient dans l'ERP avec son stock décrémenté.

---

## Ce qui se passe, dans l'ordre

1. Le visiteur ouvre le site. Celui-ci charge son fichier de catalogue
   `scripts/data/products.js` — **que l'ERP lui rend depuis la base**, à la
   place du fichier du disque.
2. Il remplit son panier, saisit son adresse, et clique sur « Payer ».
3. Le site appelle l'ERP, qui **vérifie tout à nouveau** : le produit
   appartient bien à cette boutique, le stock suffit, la taille existe, le
   montant respecte vos bornes. Rien de ce que le navigateur annonce n'est
   pris pour argent comptant.
4. L'ERP **enregistre la commande** en « Checkout démarré », puis ouvre une
   session de paiement chez Stripe et y renvoie le client.
5. Le client paie sur la page de Stripe. **Son numéro de carte ne passe
   jamais par votre site ni par l'ERP.**
6. Stripe prévient l'ERP de serveur à serveur. La commande passe en
   « Confirmée / Payé », le stock est décrémenté, et le client reçoit son
   courriel de confirmation.

Le point qui compte : **la commande existe dans l'ERP avant que le client
ne paie**. Un paiement ne peut donc plus être encaissé sans laisser de
trace.

---

## Mise en service, en six étapes

### 1. Reprendre le catalogue du site

Ouvrez **Sites web ▸ votre site ▸ Boutique**, puis cliquez sur
**« Reprendre le catalogue du site »**.

L'ERP lit le fichier de catalogue livré avec le site et en fait des
catégories et des produits. Le compte rendu vous dit combien ont été créés,
combien mis à jour, et nomme ceux qu'il a laissés de côté.

Ce bouton n'apparaît que si le site porte réellement un fichier de
catalogue. Vous pouvez le recliquer à volonté : il met à jour sans
dupliquer, et **il n'écrase jamais le stock** — le fichier du site porte
« 100 » pour tout le monde, ce qui est une valeur de départ, pas un
inventaire.

### 2. Ouvrir les réglages de la boutique

Toujours sur l'écran **Boutique**, cliquez sur **« Paiement et livraison »**.
L'ERP crée les réglages de cette boutique s'ils n'existent pas, les rattache
à ce site, et vous amène à l'écran des paiements.

Ce rattachement est indispensable : sans lui, la caisse retomberait sur les
clés inscrites dans le fichier du serveur, et vos saisies à l'écran ne
commanderaient rien.

### 3. Saisir vos clés Stripe de test

Dans votre tableau de bord Stripe, en **mode test**, relevez :

| Chez Stripe | À reporter dans l'ERP |
|---|---|
| Clé publiable (`pk_test_…`) | Clé publiable Stripe |
| Clé secrète (`sk_test_…`) | Clé secrète Stripe |

Cochez **« Stripe activé »** et **« Paiements activés »**, choisissez le
mode **Test**, puis enregistrez.

La clé secrète est chiffrée en base et n'est jamais réaffichée. Elle ne
sort jamais vers le site : celui-ci n'apprend que « la caisse est ouverte ».

### 4. Déclarer le webhook chez Stripe

C'est l'étape sans laquelle **les commandes resteraient éternellement en
« Checkout démarré »** : c'est le webhook, et lui seul, qui les fait passer
en « Payé ».

Dans Stripe, **Développeurs ▸ Webhooks ▸ Ajouter un point de terminaison** :

- **URL** : `https://<votre-domaine>/api/v1/siecle/stripe/webhook/<slug-du-site>/`
  — pour SIÈCLE : `https://siecle.shop/api/v1/siecle/stripe/webhook/siecle-shop/`
- **Événements** : `checkout.session.completed`,
  `checkout.session.expired`, `payment_intent.payment_failed`

Stripe vous donne alors un **secret de signature** (`whsec_…`). Reportez-le
dans l'ERP, champ **« Secret webhook Stripe »**, et enregistrez.

Sans ce secret, l'ERP **refuse** tous les événements. C'est voulu : cette
adresse est publique, et accepter un événement non signé permettrait à
n'importe qui de faire passer une commande en « payée » sans avoir payé.

### 5. Régler la livraison et la TVA

Sur les écrans **Livraison** et **Taxes** de la même boutique :

- **Livraison** : le tarif par défaut, et le montant à partir duquel elle
  est offerte. Un seuil laissé à zéro signifie « pas de franco de port »,
  et non « offert dès le premier euro ».
- **Taxes** : le taux et la case **« Prix TTC »**. Les prix du site sont
  TTC : la TVA est donc **déduite** du total pour votre comptabilité, elle
  ne s'y ajoute pas. Le client paie le prix affiché sur la fiche.

Vous pouvez aussi borner les commandes depuis l'écran **Paiements** : un
minimum évite de payer des frais fixes sur une commande d'un euro, un
maximum limite ce qu'une fraude passerait en une fois.

### 6. Passer une commande d'essai

Sur le site, ajoutez un article, allez jusqu'au paiement et utilisez une
carte d'essai de Stripe — par exemple `4242 4242 4242 4242`, une date
future, n'importe quel cryptogramme.

Puis vérifiez dans **Sites web ▸ votre site ▸ Boutique ▸ Commandes** :

- la commande est en **Confirmée / Payé** ;
- son total porte les frais de port et la part de TVA ;
- le stock de l'article a baissé ;
- le client a reçu son courriel de confirmation.

Si la commande reste en **« Checkout démarré »**, c'est le webhook : son
adresse ou son secret. Le journal des événements de Stripe vous dira ce
que l'ERP a répondu.

---

## Passer en encaissement réel

Une seule chose change : dans Stripe, repassez en **mode réel**, relevez
les clés `pk_live_…` et `sk_live_…`, **créez un second webhook** (les
secrets de signature diffèrent entre test et réel), puis reportez les trois
valeurs dans l'ERP et choisissez le mode **Live**.

Aucun fichier à modifier sur le serveur, aucune commande à taper.

---

## Ce qu'il faut savoir avant d'ouvrir

**Fermer la caisse sans rien effacer.** Décochez **« Paiements activés »** :
le site retire son bouton « Payer » et revient à son parcours de
démonstration, vos clés restent en place.

**Le site dit la vérité sur son état.** Tant que la caisse est fermée, ses
textes annoncent une démonstration ; dès qu'elle est ouverte, ils annoncent
un paiement réel. Les deux versions suivent le même interrupteur, pour
qu'aucun client ne lise « aucun paiement réel » juste avant de payer.

**Le catalogue se gère dans l'ERP.** Prix, stock, tailles, pastilles,
mise en ligne : tout se modifie depuis **Boutique ▸ Produits**, et le site
l'affiche au rechargement suivant. Il n'est plus mis en cache par le
navigateur, précisément pour cela.

**Si l'ERP n'a aucun produit publié, le site sert son fichier d'origine.**
C'est un repli volontaire : le jour où le catalogue serait vidé par erreur,
la boutique continue d'afficher ce qu'elle montrait la veille plutôt que
de se vider sans explication.

**Les images.** Celles du dossier livré restent servies telles quelles tant
que vous n'en téléversez pas d'autres. Dès qu'une image est ajoutée sur la
fiche produit de l'ERP, c'est elle qui s'affiche.
