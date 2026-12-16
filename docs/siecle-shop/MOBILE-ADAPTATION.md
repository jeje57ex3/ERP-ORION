# SIÈCLE — version mobile

Cette archive conserve la version Cloudflare précédente et ajoute une adaptation responsive ciblant les écrans de 320 à 680 px.

## Changements

- En-tête mobile sur deux lignes avec logo centré et navigation horizontale accessible.
- Accueil : visuel de l'Ensemble Signature présenté en premier, puis son texte et ses appels à l'action.
- Catalogue : recherche large, filtres horizontaux et grille de produits sur deux colonnes.
- Fiches produit : galerie prioritaire, détails et achat empilés verticalement.
- Page Ensembles, Lookbook et fiche Ensemble Signature adaptées aux écrans tactiles.
- Onglets, tailles, favoris, commandes et boutons agrandis pour le toucher.
- Panier, formulaires et pied de page réorganisés pour une lecture verticale.

## Déploiement

Le projet demeure un site statique Cloudflare. Déployer le contenu de cette archive comme pour la version précédente, sans changer les réglages de production si le Worker/Pages actuel fonctionne déjà.

## Vérifications

CSS analysé, JavaScript contrôlé avec `node --check`, identifiants HTML contrôlés et références locales vérifiées. Tester également sur un iPhone et un Android réels avant publication définitive.
