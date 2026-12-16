# SIÈCLE — The Creators & Creator Awards

## Pages ajoutées

- `#the-creators` : galerie éditoriale des créateurs dont une création est officiellement sélectionnée.
- `#creator-awards` : présentation des trois trophées du podium, des trois sessions et de la grande finale **Creator of the Year**.

## Publication des profils publics

La page The Creators ne lit pas directement les candidatures privées. Elle affiche uniquement les entrées explicitement publiées dans `localStorage` sous la clé `scl-public-creators-v1`. Chaque entrée doit contenir au minimum :

```json
{
  "id": "creator-001",
  "name": "Pseudonyme public",
  "bio": "Présentation publique validée par le créateur",
  "selected": true,
  "published": true,
  "publicConsent": true,
  "image": "assets/creators/creator-001.webp",
  "dropImage": "assets/community-design/drop-01.webp",
  "sessionId": "01",
  "collection": {
    "title": "Nom de la collection complète",
    "description": "Présentation de la collection.",
    "items": [
      { "title": "Veste signature", "description": "Détails de la pièce.", "image": "assets/collections/veste.webp" }
    ]
  },
  "socialUrl": "https://www.instagram.com/compte-public",
  "creations": [
    { "title": "Nom de la création", "dropName": "DROP 01 · FÉVRIER", "description": "Présentation publique" }
  ]
}
```

Les trois conditions `selected`, `published` et `publicConsent` sont obligatoires pour être visible. Les comptes sociaux n'apparaissent que si le créateur a expressément autorisé leur affichage. Les candidatures privées ne sont jamais publiées automatiquement.

## Podium Creator of the Year

Les trois finalistes sont les gagnants des sessions 01, 02 et 03, identifiés dans le profil public par `sessionId`. La console empêche de désigner deux gagnants pour une même session. Après saisie des scores, le classement final est calculé avec la formule 60 % communauté et 40 % jury SIÈCLE : troisième place (bronze), deuxième place (argent), puis Creator of the Year (or). Le classement, les scores et les collections complètes ne deviennent publics qu'après la date et l'heure de la finale.

## Règles et calendrier officiels — édition 2027

- Trois sessions de candidatures sont prévues en 2027, en heure de Paris :
  - Session 01 : ouverture le 12 février à 20 h ; clôture le 28 février à 23 h 59 min 59 s.
  - Session 02 : ouverture le 2 juillet à 20 h ; clôture le 18 juillet à 23 h 59 min 59 s.
  - Session 03 : ouverture le 5 novembre à 20 h ; clôture le 21 novembre à 23 h 59 min 59 s.
- Chaque gagnant de session crée un vêtement pour un Community Drop : Drop 01 en février, Drop 02 en juillet et Drop 03 en novembre. Le vêtement est produit et commercialisé par SIÈCLE.
- Les trois gagnants créent chacun leur propre collection complète pour la grande finale.
- La grande finale **SIÈCLE Creator of the Year** est programmée le samedi 18 décembre 2027 à 20 h (Europe/Paris).
- La communauté et le jury SIÈCLE désignent le grand gagnant selon la formule conservée : 60 % communauté et 40 % jury.
- La collection complète du Creator of the Year est ensuite produite et commercialisée par SIÈCLE.
- Le podium est révélé dans cet ordre : troisième place et trophée bronze, deuxième place et trophée argent, puis Creator of the Year et trophée or.

## Confidentialité des résultats

Aucun résultat intermédiaire n'est visible publiquement : aucun nombre de likes, compteur de votes, classement provisoire, barre de progression ou pourcentage indiquant qui est en tête. Les créations peuvent rester consultables dans la galerie, mais leur position dans la compétition reste confidentielle. Le classement complet, les scores, les trois profils de créateurs et leurs collections sont publiés après la révélation officielle.

## Déroulement de la grande révélation

1. Compte à rebours sur une page noire, monogramme SCL et ambiance sonore cinématographique activable par le visiteur.
2. À zéro : ouverture de la cérémonie, apparition du logo et du titre CREATOR OF THE YEAR 2027.
3. Rappel des trois sessions et des trois vêtements issus de la communauté.
4. Présentation individuelle des trois finalistes avec pseudonyme, portrait et collection complète.
5. Révélation de la troisième puis de la deuxième place, avec trophées bronze et argent.
6. Suspense, apparition du trophée or, annonce du Creator of the Year et présentation de sa collection gagnante.
7. Publication du classement final, des scores, des trois fiches créateurs et de leurs collections consultables individuellement.

## Limites techniques

La page publique utilise un compte à rebours dynamique et les états de sessions à partir des dates officielles contenues dans `scripts/data/creator-awards-config.js`. La console permet de désigner un gagnant par session, de renseigner le vêtement du Drop, son portrait, le titre et les pièces de sa collection complète, puis de saisir les scores 60/40. Le podium ne peut être publié que si les gagnants des trois sessions ont chacun une collection complète renseignée et un score. La révélation publique reste verrouillée jusqu'au 18 décembre 2027 à 20 h.

Cette version est un prototype front-end local : la console, les candidatures, les profils, les scores et le podium sont stockés dans le navigateur courant et ne sont pas synchronisés entre visiteurs ou appareils. Les vrais votes communautaires, l'authentification des votants, l'anti-fraude, les notifications, l'administration sécurisée et la synchronisation publique nécessitent un backend sécurisé. Les résultats ne doivent pas être considérés comme une élection réelle tant que ces services ne sont pas connectés.
