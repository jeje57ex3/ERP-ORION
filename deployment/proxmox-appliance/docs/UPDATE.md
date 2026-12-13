# Mises à jour

## Commande

```bash
sudo /opt/orion/scripts/update_orion.sh
```

Étapes effectuées :

1. `apt-get update && apt-get upgrade` — paquets système Ubuntu.
2. `docker compose pull` + redémarrage — images MySQL/Redis.
3. Mise à jour des paquets Node globaux et des dépendances Python du venv
   (`pip install -r requirements.txt`).
4. `manage.py run_system_update --no-confirm` — délègue à
   `apps.system_updates` (sauvegarde préventive, `git pull`, migrations,
   vérifications). En cas d'échec, repli sur une mise à jour **directe**
   (`git pull` + `migrate` + `collectstatic`) qui ne dépend d'aucun
   mécanisme applicatif : un défaut dans le mécanisme de mise à jour serait
   sinon irrécupérable, son propre correctif ne pouvant arriver que par lui.
   Puis `/opt/orion/scripts/` est reposé depuis le dépôt.
5. **Les poses système**, par `scripts/orion-appliquer-systeme.sh` : règles
   sudo de `sudoers/`, assistant disque privilégié, unités systemd et leurs
   fragments, clés de `.env` apparues après l'installation.

   **C'est le même script que l'installation appelle.** Il n'existe qu'un
   texte pour ces quatre poses, et il ne tient aucune liste de fichiers
   sudoers : il parcourt le dossier. Avant, l'installation et la mise à jour
   portaient chacune leur copie et leur propre liste ; les deux ont divergé,
   dans les deux sens, sans que rien ne le signale — `orion-mesh.sh` n'a
   jamais eu de règle sudo, et `ORION_NODE_ID` manquait à toute machine
   installée avant son introduction.

   Suivent l'import des relevés de catalogues fabricants et
   `compilemessages`. Dans cet ordre, et pas l'inverse : l'import interroge
   des sites de fabricants et dure des minutes. Placé avant, il retardait la
   pose de `orion-update.service`, au point que `systemctl start` répondait
   encore « Unit not found » alors que la mise à jour tournait.
6. Redémarrage du backend et de Celery. **Avant** les builds npm : Django met
   ses gabarits en cache dès que `DEBUG` est faux, donc le redémarrage n'est
   pas une finition, c'est l'étape qui rend la mise à jour effective.
7. Reconstruction des frontends SIÈCLE / LUNEA / NÉOSTRUCTURA, redémarrage
   des services de frontend et rechargement de Nginx.

Puis `orion-verifier.sh` contrôle ce qu'un navigateur verrait, au lieu
d'annoncer un succès sur la seule foi des commandes passées.

## Rollback

En cas de problème après une mise à jour :

```bash
sudo -u orion /opt/orion/backend/.venv/bin/python \
  /opt/orion/backend/manage.py rollback_system_update
```

## Nettoyage

```bash
sudo /opt/orion/scripts/cleanup.sh
```

Purge : logs applicatifs > 30 jours, journaux systemd (> 2 semaines / 500 Mo),
caches npm/pip, ressources Docker inutilisées, sauvegardes expirées, paquets
APT orphelins.

## Fréquence recommandée

Pas de mise à jour automatique programmée par défaut (contrairement aux
sauvegardes) — `update_orion.sh` modifie des composants sensibles (DB, code
applicatif) et mérite une exécution supervisée. L'ajouter à un cron si un
fonctionnement pleinement automatisé est souhaité :

```
# /etc/cron.d/orion-update (à créer manuellement si désiré)
0 4 * * 0 root /opt/orion/scripts/update_orion.sh >> /opt/orion/logs/update.log 2>&1
```
