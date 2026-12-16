# Animation du logo SIÈCLE

La première version basée sur un filtre SVG animé appliqué à une balise `<img>` n'était pas fiable dans tous les navigateurs. Elle a été remplacée par une animation CSS :

- un reflet argenté traverse continuellement le logo, masqué avec la transparence du PNG ;
- une déformation 3D très légère donne une ondulation au monogramme ;
- le logo conserve sa place et sa taille générale dans la navigation ;
- l'animation respecte le réglage système `prefers-reduced-motion`.

Le lien de la feuille de style utilise un paramètre de version (`?v=logo-wave-fix-2`) pour éviter que le navigateur conserve l'ancienne CSS après redéploiement.

Si l'animation reste absente après publication, vérifier que le dernier ZIP a bien été déployé et que la réduction des animations n'est pas activée dans les réglages d'accessibilité du système.
