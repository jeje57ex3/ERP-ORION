# Orion ERP Desktop

Application Windows WebView pour utiliser Orion ERP comme une application native.

## Principe

L'application ne duplique pas l'ERP.
Elle charge le serveur Orion ERP dans une WebView.

Toutes les données restent sur le serveur.

## Installation développement

```powershell
cd desktop\orion_desktop_app
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

## Générer l'application Windows

```powershell
python build_exe.py
```

Le fichier sera généré dans :

```text
desktop/orion_desktop_app/dist/OrionERP-Desktop/OrionERP-Desktop.exe
```

## Onglets

Plusieurs écrans d'Orion dans la même fenêtre : consulter une fiche chantier
sans quitter le devis en cours de saisie.

| Geste | Effet |
|---|---|
| `Ctrl+T`, bouton `+`, double-clic sur le vide de la barre | Nouvel onglet |
| `Ctrl+W`, croix, clic du milieu | Fermer l'onglet |
| `Ctrl+Tab` / `Ctrl+Maj+Tab`, `Ctrl+PagePréc` / `Ctrl+PageSuiv` | Onglet précédent / suivant (en boucle) |
| `Ctrl+1` … `Ctrl+8` | Aller à l'onglet *n* |
| `Ctrl+9` | Dernier onglet |
| Glisser un onglet | Le réordonner |
| `Ctrl+clic` sur un lien | Ouvrir derrière, sans quitter la page |

Trois points à connaître :

- **Le dernier onglet ne se ferme pas.** Une fenêtre à onglets vide est une
  barre d'outils au-dessus de rien, et dans un ERP où l'on saisit, un
  `Ctrl+W` de trop ne doit pas vider l'écran. Pour quitter, fermez la
  fenêtre.
- **Vingt onglets au maximum.** Chaque onglet est un moteur de rendu complet
  en mémoire. Au-delà, l'application devient plus lente que le navigateur
  qu'elle remplace ; le refus s'affiche dans la barre d'état.
- **Les onglets sont rouverts au démarrage.** La liste est enregistrée dans
  `settings.json` (clé `open_tabs`) et revalidée contre les domaines
  autorisés avant d'être ouverte. Pour couper la restauration, mettre
  `"restore_tabs": false` dans ce fichier.

Tous les onglets partagent la même session : on se connecte une fois.

## URL par défaut

```text
https://login.elysiums.fr
```

## Fonctionnement

```text
Application Windows → WebView → Serveur Orion ERP → Base de données serveur
```

## Cloudflare Tunnel

Le tunnel doit pointer vers :

```text
http://localhost:9000
```

Et Django doit être lancé :

```powershell
python manage.py runserver 127.0.0.1:9000
```
