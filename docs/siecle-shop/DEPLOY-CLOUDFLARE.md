# Déploiement SIÈCLE sur Cloudflare Workers

## Type de projet

Le dossier contient un site statique en HTML, CSS et JavaScript natifs. Il n'y a pas de commande de build, de dépendances npm, ni de code serveur. Il se déploie comme un Worker **assets-only** avec Workers Static Assets.

## Première publication

Prérequis : Node.js installé et accès à un compte Cloudflare.

```bash
npm install --global cf
cf auth login
```

Extraire l'archive, ouvrir un terminal dans le dossier `siecle-site/`, puis :

```bash
cf deploy .
```

La CLI déploie directement les fichiers présents dans le dossier et affiche l'URL générée. Aucun `npm install` ou `npm run build` n'est nécessaire pour ce site statique.

## Attention au nom du Worker

En l'absence de `cloudflare.config.ts`, `cf` déduit le nom du Worker du nom du projet/dossier. Avec ce dossier, le nom par défaut sera `siecle-site`. Vérifiez dans le tableau de bord Cloudflare que c'est bien le Worker à créer. Pour mettre à jour un Worker déjà existant avec un autre nom, configurez le projet pour utiliser exactement son nom avant le déploiement. Ne publiez pas à l'aveugle si vous devez remplacer un Worker de production.

## Sécurité et en-têtes

Le fichier `_headers` est placé à la racine des fichiers statiques. Workers Static Assets prend en charge ce fichier et applique ses règles aux réponses des ressources statiques.

## Développement local facultatif

Pour tester dans un navigateur avant publication :

```bash
python -m http.server 8000
```

Ouvrir ensuite `http://localhost:8000`. Ceci ne publie rien sur Cloudflare : c'est uniquement un serveur local de prévisualisation.

## Références officielles

- https://developers.cloudflare.com/cf/get-started/
- https://developers.cloudflare.com/cf/projects/
- https://developers.cloudflare.com/workers/static-assets/
- https://developers.cloudflare.com/workers/static-assets/headers/


## Mise à jour mobile — accueil compact

Le hero d’accueil est réduit sur les écrans de 680 px et moins : visuel moins haut, titre et texte resserrés, CTA plus compact. Le rendu desktop reste inchangé. Le paramètre de version CSS a été incrémenté pour éviter de réutiliser l’ancienne feuille depuis le cache.
