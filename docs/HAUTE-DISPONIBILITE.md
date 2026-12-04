# Haute disponibilité — plusieurs serveurs, un seul domaine

Comment faire suivre tous vos domaines quand le serveur actif change, sans
toucher aux domaines eux-mêmes.

## Le principe : un nom d'indirection

Chaque serveur reçoit un sous-domaine qui lui est propre et ne bouge jamais.
Un nom supplémentaire — l'**indirection** — désigne celui qui est actif. Tous
les domaines publics pointent vers cette indirection, jamais vers un serveur.

```
erp.exemple.fr     ─┐
siecle.exemple.fr  ─┤                              serveur1.exemple.fr
lunea.exemple.fr   ─┼─ CNAME ─→ actif.exemple.fr ─→
ns.exemple.fr      ─┤                   ↑           serveur2.exemple.fr
+ domaines clients ─┘        seul enregistrement
                             modifié à la bascule
```

La bascule ne modifie qu'un enregistrement. C'est ce qui la rend fiable : si
chaque domaine pointait directement vers un serveur, il faudrait autant
d'appels à l'API Cloudflare que de domaines, sans possibilité de transaction —
et un échec au milieu de la série laisserait une partie du trafic sur le
serveur mort, l'autre sur le vivant.

Le sous-domaine par serveur sert de cible **stable** : contrairement à une
adresse IP publique, il ne change pas quand le bail DHCP de la machine est
renouvelé.

## Mise en place

### 1. Dans Cloudflare

Créez, une fois pour toutes :

| Enregistrement | Type | Contenu | Proxy |
|---|---|---|---|
| `serveur1` | CNAME ou A | le tunnel ou l'IP du serveur 1 | activé |
| `serveur2` | CNAME ou A | le tunnel ou l'IP du serveur 2 | activé |
| `actif` | CNAME | `serveur1.exemple.fr` | activé |

Puis faites pointer **chaque domaine public** vers `actif.exemple.fr` en CNAME,
proxy activé.

L'enregistrement `actif` doit exister avant la première bascule : l'ERP le
déplace, il ne le crée pas. S'il est absent, la bascule est refusée avec un
message explicite plutôt que de laisser le trafic dans le vide.

### 2. Sur chaque serveur

Le sous-domaine propre à la machine va dans son `backend/.env` :

```
ORION_NODE_DOMAIN=serveur1.exemple.fr
```

Il est posé automatiquement au déploiement avec `--node-domain` :

```bash
./deploy.sh --node-domain serveur1.exemple.fr   # (+ vos autres options)
```

C'est **indispensable**, et pas seulement pour la forme : les autres serveurs
interrogent `/ha/health/` sur ce nom. Absent d'`ALLOWED_HOSTS`, Django rejette
chaque battement de cœur en **400 DisallowedHost**, tous les serveurs se
croient mutuellement hors ligne, et la surveillance affiche l'inverse de la
réalité. `refresh_allowed_hosts.sh` s'en occupe à chaque démarrage de service.

Les domaines de service (`ORION_LOGIN_DOMAIN`, `SIECLE_STORE_DOMAIN`…) doivent
porter les **mêmes valeurs sur tous les serveurs** : après une bascule, c'est
le serveur 2 qui répond pour `erp.exemple.fr`, et il doit l'accepter.

### 3. Relier les serveurs : une clé, un collage

**Super Admin → Haute disponibilité → Clé de liaison.**

Un seul geste. Sur le serveur déjà en place, copiez le **jeton de liaison** —
une chaîne qui commence par `ORION1.` et porte à elle seule l'adresse,
l'identifiant et la clé de la grappe. Sur le nouveau serveur, collez-la et
cliquez **Rejoindre sa grappe**.

C'est tout. Il n'y a rien à recopier d'autre, rien à poser dans un `.env`,
aucun terminal.

#### Ce que remplace ce mécanisme

Trois systèmes se superposaient auparavant pour faire la même chose :

| Ancien mécanisme | Ce qu'il exigeait |
|---|---|
| Convention de nommage | nommer les machines `serveur1`, `serveur2`… sous un domaine commun, et explorer 8 rangs pour en trouver 2 |
| `ORION_HA_SECRET` dans le `.env` | la même valeur sur chaque machine, par un terminal, suivie d'un redémarrage de `orion-backend` |
| Échange de clés WireGuard | afficher sa clé sur une machine, la recopier sur l'autre, recommencer en sens inverse — n(n−1) copies |

Trois conséquences disparaissent avec eux :

- **Deux serveurs peuvent vivre sur deux domaines sans rapport.** La convention
  supposait un domaine commun à toute la grappe.
- **La clé est visible et modifiable depuis une page.** Sa valeur par défaut,
  `CHANGE_ME`, faisait paraître le module réglé alors qu'il refusait chaque
  appel — un état qu'aucun écran ne nommait.
- **Les clés WireGuard s'échangent toutes seules.**

#### La liaison est symétrique en un aller-retour

`/ha/liaison/` n'est pas une interrogation mais un **échange** : l'appelant y
dépose sa carte d'identité et reçoit celle du serveur distant. Chacun
enregistre l'autre, et les clés de réseau privé se croisent au passage.

Cela ferme un défaut qui ne se découvrait qu'au pire moment. Auparavant, le
principal joignait le secondaire, l'enregistrait, l'affichait « sain » — mais
le secondaire, lui, ne pouvait pas joindre le principal : pare-feu unilatéral,
tunnel sortant seul, DNS interne partiel, routage NAT. Rien ne le signalait
jusqu'à la bascule, où le nouveau serveur actif se découvrait incapable de
surveiller l'ancien.

Désormais, **un échange qui n'aboutit pas dans les deux sens n'aboutit pas du
tout**, et la fiche n'est pas écrite.

Et comme la base est répliquée, un troisième serveur relié à n'importe lequel
des deux reçoit du même coup la fiche et la clé de tous les autres.

#### Les deux boutons, et lequel presser

| Bouton | Depuis quelle machine | Ce qu'il fait |
|---|---|---|
| **Relier ce serveur** | celle qui est déjà en service | ajoute l'autre à SA grappe |
| **Rejoindre sa grappe** | la machine neuve | adopte la clé du jeton et entre dans la grappe de l'autre |

Les deux font le même travail, dans des sens opposés. Sur une machine neuve,
**Rejoindre** est le bon choix : c'est l'unique moment où une clé de grappe se
transporte à la main.

Si la liaison échoue, la clé est **remise comme elle était**. Adopter la clé
d'une grappe qu'on n'a pas réussi à joindre couperait ce serveur de celle à
laquelle il appartenait, sans l'avoir relié à la nouvelle.

#### Un serveur relié n'est pas un serveur en service

Un serveur qu'on vient de relier arrive **en secours** : il ne reçoit aucun
trafic et ne peut pas prendre la main. C'est voulu — relier une machine est un
geste d'installation, et la mettre en service une décision qui ne se prend pas
au même moment.

L'ancien système raccordait d'emblée en cible de bascule : un serveur à peine
installé, dont la réplication n'avait pas rattrapé son retard, devenait
éligible à prendre la main.

Vous décidez de son rôle dans **Répartition de charge** (voir plus bas).

#### Éprouver avant de s'engager

Le bouton **Tester** ne modifie rien et passe cinq contrôles :

| Contrôle | Ce qu'il attrape |
|---|---|
| Résolution DNS | nom mal orthographié, enregistrement absent |
| Joignabilité | service arrêté, pare-feu, 400 ALLOWED_HOSTS, 502, 530, certificat |
| Clé de la grappe | jeton venant d'un autre serveur, ou clé régénérée depuis |
| Identité | identifiant absent, ou déjà pris par une machine clonée |
| État de la base | base injoignable, ou secondaire encore inscriptible |

Chaque échec affiche la cause probable **et le remède**. C'est tout l'intérêt
du test : six causes très différentes produisent sinon le même « le serveur ne
répond pas », et les distinguer à la main coûte des heures.

Le test est **refait à l'enregistrement** : un résultat affiché depuis
plusieurs minutes ne prouve plus rien, et un serveur peut être tombé
entre-temps.

#### L'identité d'un serveur

Chaque machine porte un identifiant propre, engendré tout seul au premier
affichage de la page. Il vit dans un **fichier local** — `var/orion-node.json`
— et non en base de données.

Ce n'est pas un détail d'implémentation. Les serveurs d'une grappe partagent
une base **répliquée** : une colonne y contiendrait le même identifiant
partout, les deux serveurs se croiraient simultanément actifs ou simultanément
passifs, et la protection anti-divergence ne saurait plus lequel a la main.

Si `ORION_NODE_ID` figure encore dans votre `.env`, il est **repris tel quel**
au premier démarrage de cette version. Un serveur en production garde donc
l'identité que le verrou de grappe connaît déjà. Il n'y a rien à faire, et le
`.env` peut ensuite être oublié.

#### Si le jeton a fuité

**Régénérer la clé de la grappe** sur la page de liaison. Les serveurs déjà
reliés recevront la nouvelle par la réplication ; ceux dont la réplication ne
fonctionne pas devront être reliés de nouveau avec un jeton frais. La page
l'annonce avant d'agir.

Le jeton se transmet **comme un mot de passe** : qui l'obtient peut relier un
serveur à votre grappe.

### 4. Répartition de charge et serveurs de secours

**Super Admin → Haute disponibilité → Répartition de charge.**

#### Orion est ce qu'on répartit : il ne peut pas se répartir lui-même

C'est l'évidence qui gouverne cette page. Orion ne voit pas les requêtes qui
ne lui parviennent pas : la décision d'envoyer un visiteur vers tel serveur se
prend forcément **en amont** de lui. La page tient donc votre décision, et la
pousse vers les deux seuls endroits où elle peut s'appliquer.

| Levier | Ce qu'il apporte | Ce qu'il ne fait pas |
|---|---|---|
| **DNS** (Cloudflare) | plusieurs enregistrements pour un même nom ; un serveur tombé quitte le tour | les poids — le DNS ne sait pas les exprimer : trois serveurs donnent trois parts égales. Et un résolveur garde sa réponse en cache, donc le retrait d'un serveur mort n'est jamais instantané |
| **nginx** (`upstream`) | les poids pour de vrai, la santé testée activement, un visiteur qui garde son serveur | le serveur qui porte ce bloc devient le point de passage de TOUT le trafic : s'il tombe, les autres ne servent plus à rien |

**Les deux ensemble** donnent ce qu'on attend : le DNS écarte les serveurs
morts, nginx distribue derrière selon les poids.

#### Le rôle de trafic de chaque serveur

| Rôle | Effet |
|---|---|
| **Lectures et écritures** | sert tout le trafic |
| **Lectures seules** | hors de la rotation DNS, et dans un amont nginx **séparé** |
| **Secours** | aucun trafic tant que tout va bien — c'est le défaut d'un serveur neuf |
| **Hors rotation** | jamais de trafic |

Les serveurs en **lectures seules** sont volontairement hors de l'amont
principal. Un POST qui y arriverait serait refusé par la protection en
écriture : un panier perdu, un devis non enregistré. nginx ne peut pas deviner
quelles routes écrivent — l'amont est donc déclaré à part, commenté, et c'est
vous qui le branchez sur les routes dont vous savez qu'elles ne modifient
rien.

#### Les poids

Deux serveurs à 10 et 30 se partagent 25 % / 75 %. La part affichée est
calculée sur les **seuls serveurs retenus** : elle dépend de qui sert
réellement à côté, pas de qui existe.

Choisir **Tour de rôle** ignore les poids — la page le dit, plutôt que
d'afficher des parts pondérées qui ne s'appliquent pas.

Choisir **Par client** (`ip_hash`) est nécessaire si vos sessions ne sont
**pas** partagées entre serveurs. Sans session commune (Redis partagé), un
visiteur qui change de serveur d'une requête à l'autre est déconnecté au
hasard.

#### La santé prime sur la volonté

Un serveur que vous avez mis dans la rotation mais que la surveillance voit
tomber en est **retiré**, et y revient de lui-même.

Sans ce retrait, une part **connue** de vos visiteurs reçoit des erreurs — et
c'est la panne la plus pénible à diagnostiquer, puisque l'ERP paraît
fonctionner : il fonctionne, mais seulement pour deux visiteurs sur trois.

Le tableau dit pour chaque serveur **laquelle des deux** raisons l'écarte :
votre décision, ou son état. Les confondre laissait sans réponse la seule
question qu'on se pose en consultant ce tableau.

#### Publier la rotation DNS

Le bouton montre d'abord ce qu'il écrirait, puis l'écrit. Trois garde-fous :

- **Les ajouts se font avant les retraits.** Dans l'autre sens, le nom ne
  résout vers rien le temps de quelques appels réseau.
- **Seuls les CNAME de ce nom sont touchés.** Les enregistrements d'un autre
  type sont laissés intacts et signalés : ils ont été posés pour autre chose,
  et les effacer serait irréparable sans sauvegarde de zone.
- **Une rotation vide est refusée.** Supprimer le dernier enregistrement
  rendrait le nom insoluble, donc le site injoignable — y compris la page qui
  permettrait de réparer.

Vos domaines publics pointent vers ce nom par CNAME, exactement comme vers
`actif` pour la bascule.

#### Poser le bloc nginx

Le bloc est affiché **avant** d'être posé : il détourne le trafic de
production, et le relire est le minimum.

La configuration est **validée avant le rechargement**, et l'ancien fichier
remis si la validation échoue. Un bloc fautif accepté puis rechargé couperait
le site, et cette page avec lui — on se retrouverait à devoir un accès shell
au serveur, ce que toute cette fonctionnalité existe pour éviter.

Le bloc est écrit dans `/etc/nginx/conf.d/orion-repartition.conf`, inclus au
niveau `http`. C'est le seul niveau où une directive `upstream` est valide.

#### Les serveurs de secours, sur le même écran

Et c'est voulu : les deux se règlent ensemble. Un serveur qui encaisse la
moitié du trafic et que vous n'avez pas autorisé à prendre la main laisse, à
sa chute, la moitié de vos visiteurs sans destination. Deux écrans séparés
rendaient cette contradiction invisible.

Le tableau **Ordre de reprise** dit, pour chaque serveur, s'il peut prendre la
main et sinon pourquoi.

### 5. Les règles du cluster

**Super Admin → Haute disponibilité → Paramètres** :

| Réglage | Valeur |
|---|---|
| Déplacer les domaines à la bascule | activé |
| Nom de l'enregistrement d'indirection | `actif` (ou `actif.exemple.fr`) |
| Identifiant de zone Cloudflare | facultatif si le nom ci-dessus est complet |
| Identifiant de l'enregistrement | facultatif, retrouvé par son nom |

L'URL de base de chaque serveur est posée par la liaison. C'est elle que la
bascule écrit dans l'enregistrement d'indirection : un serveur sans adresse
voit toute bascule vers lui refusée.

Le compte Cloudflare utilisé est celui connecté dans **Sites web → Cloudflare**,
ou `ORION_CLOUDFLARE_API_TOKEN` dans le `.env`. Le jeton doit pouvoir modifier
le DNS de la zone.

## Ce que fait une bascule

Dans cet ordre, et l'ordre compte :

1. **Validation de la cible** — rôle, autorisation, état, retard de réplication.
2. **Promotion de la base** — arrêt de la réplication, levée de la lecture
   seule, puis **vérification** que la base est bien inscriptible.
3. **Redirection du trafic** — l'enregistrement d'indirection est repointé.
4. **Marquage du serveur actif** — verrou de cluster et rôles.
5. **Journalisation** — trace d'audit consultable dans **Événements**.

Deux points méritent d'être connus :

**La promotion précède toute écriture.** La base du serveur cible est en
lecture seule tant qu'elle n'est pas promue : aucune écriture ne peut donc la
précéder, trace d'audit comprise. C'est pourquoi celle-ci est écrite en
dernier.

**Si le trafic ne peut pas suivre, la bascule est refusée** et le serveur actif
reste celui d'avant — là où les domaines pointent encore. Mieux vaut une
bascule refusée, avec un message clair, qu'un serveur déclaré actif que
personne ne joint.

## Qui prend le dessus : le rang de préséance

Chaque serveur porte un **rang** (`priority`) : 1 reprend la main en priorité,
2 est le secours, 3 le dernier recours. Quand le serveur actif tombe, c'est le
mieux classé parmi les serveurs disponibles qui prend le dessus.

Le rang est **indépendant du rôle courant**. Le rôle se déplace à chaque
bascule ; le rang est une décision d'exploitation qui ne bouge pas. C'est ce
qui permet à un ancien principal rétrogradé de rester désigné pour reprendre
la main — sans quoi le rang n'aurait plus aucun sens après la première
bascule.

Trois réglages par serveur affinent la règle, dans **Serveurs** :

| Réglage | Effet quand il est décoché |
|---|---|
| Activé | le serveur est ignoré de bout en bout |
| Peut recevoir la main | il ne sera jamais promu, même seul survivant |
| Promotion automatique autorisée | seul un administrateur peut le promouvoir |

Le **secondaire préféré** des paramètres passe devant le rang, à condition
d'être disponible. Pour voir l'ordre effectif et, surtout, **pourquoi** un
serveur est écarté :

```bash
python manage.py ha_check_nodes
```

Elle affiche le bilan de chaque serveur, puis l'ordre de préséance avec le
motif d'exclusion de chacun. `--no-failback` permet de constater sans rien
changer.

## Quand un serveur revient

Un serveur qui redevient joignable ne reprend pas la main de lui-même. Ce qui
se passe est décidé par **Au retour d'un serveur**, dans les paramètres :

| Politique | Comportement |
|---|---|
| **Manuel** (défaut) | signale qu'un serveur mieux classé est prêt, et attend |
| **Jamais** | le serveur promu garde la main indéfiniment |
| **Automatique** | le mieux classé reprend la main, sous conditions |

En automatique, la main n'est rendue que si **toutes** ces conditions sont
réunies. Chacune correspond à un incident réel qu'elle évite :

1. **Le revenant est strictement mieux classé** que le serveur actif. À rang
   égal, rien ne bouge : deux serveurs de même rang se reprendraient la main
   en boucle.
2. **Il est stable depuis assez longtemps** (*Stabilité exigée*, 5 min par
   défaut). Un serveur qui oscille entre marche et panne satisferait sinon le
   contrôle à chacun de ses passages en bon état. Le compteur repart de zéro à
   chaque chute.
3. **Sa réplication est à jour**, dans la limite du retard toléré.
4. **Sa base est en lecture seule.** Voir ci-dessous.

### La divergence, et pourquoi elle arrête tout

Si un serveur revient en **acceptant encore les écritures** alors que la main
est passée à un autre, l'opération est refusée et signalée comme divergence.
C'est le cas le plus dangereux : deux bases qui acceptent des écritures ne se
fusionnent pas. Il n'existe pas de réparation automatique, seulement un choix
à faire sur les données à perdre.

Repassez la base du revenant en lecture seule et refaites-en un réplica avant
toute autre opération.

L'information vient du bilan de santé, qui lit l'état réel de MySQL
(`@@global.read_only`, `SHOW REPLICA STATUS`). Un état **inconnu** n'est jamais
tenu pour « inscriptible ».

### Déclencher l'évaluation

La règle de retour s'applique à chaque balayage de santé : le bouton
**Vérifier les serveurs** de l'interface, ou la commande `ha_check_nodes`.
C'est le seul moment où l'on constate qu'un serveur tombé répond de nouveau.
Pour une surveillance continue, planifiez la commande — toutes les minutes est
raisonnable.

Pour rendre la main à la demande, utilisez la page **Bascule** en désignant le
serveur revenu. L'opération est tracée comme un *retour*, distinct d'une
bascule subie, dans **Événements**.

## Plusieurs sites : le chemin privé

Tout ce qui précède suppose que les serveurs se joignent. En production ils ne
partagent aucun réseau local, et les relier par leurs adresses publiques
imposerait d'ouvrir des ports à chaque site, de dépendre d'IP qui changent, et
de faire voyager la réplication MySQL en clair sur Internet — ce dernier point
à lui seul l'interdit.

Un seul chemin privé porte donc tout : battements de cœur, validation
d'adhésion, réplication, fichiers.

```
PUBLIC — Cloudflare Tunnel            → les utilisateurs
  erp / siecle / lunea  →  actif.exemple.fr  →  tunnel du serveur actif

PRIVÉ — WireGuard                     → les serveurs entre eux
  serveur1.exemple.fr  →  10.10.0.1
  serveur2.exemple.fr  →  10.10.0.2
```

L'adresse privée se déduit du rang, comme le nom : **rang 2 donne 10.10.0.2**.
Un seul chiffre à retenir par serveur, et les trois identités ne peuvent plus
se contredire.

### Monter le réseau privé

**Super Admin → Réseau privé.** La page affiche l’identité privée de ce
serveur — rang, nom, adresse déduite — sa clé publique à copier, et l’état
de chaque liaison. Trois boutons suffisent : **Initialiser**, **Poser les
noms privés**, **Activer**.

Le tableau des liaisons distingue trois états, et la distinction compte :

| État | Ce que cela veut dire |
|---|---|
| Non déclaré | la clé de ce serveur n’a jamais été saisie ici |
| Sans réponse | déclaré, mais aucune poignée de main : pare-feu, endpoint, ou absence de déclaration réciproque |
| Établie | la liaison fonctionne réellement |

« Déclaré » et « fonctionne » se ressemblent de loin et n’ont ni la même
cause ni le même remède. Les confondre fait croire à une liaison là où il
n’y a qu’une déclaration.

#### Les clés s'échangent toutes seules

**Il n'y a plus de clé à recopier.** La liaison par jeton relève la clé
publique WireGuard du serveur distant, lui donne la sienne, et déclare le pair
des deux côtés — dans le même aller-retour.

C'est ce qui a supprimé n(n−1) copies à la main : il fallait, sur chaque
machine, afficher sa clé publique, la recopier sur l'autre, et recommencer
dans l'autre sens, pour chaque paire de serveurs.

L'ordre normal est donc : **Initialiser** le réseau privé sur chaque machine
d'abord — la clé n'existe pas avant — puis relier les serveurs. Si vous avez
relié avant d'initialiser, relancez simplement la liaison : elle relèvera la
clé cette fois.

Le formulaire de déclaration manuelle reste disponible, replié, comme **porte
de secours** : WireGuard absent d'un côté au moment de la liaison, clé
régénérée sur une machine, réparation depuis une sauvegarde. Il n'est plus la
voie normale, et une porte de secours verrouillée ne servirait à rien.

#### En ligne de commande

Les mêmes opérations, pour qui préfère le shell ou doit intervenir avant que
l’interface soit joignable. Sur **chaque** serveur :

```bash
/opt/orion/scripts/orion-mesh.sh init
```

Il installe WireGuard, pose l'adresse déduite du rang, ouvre le port UDP au
pare-feu, et affiche la **clé publique à communiquer aux autres**.

Puis, sur chaque serveur, déclarez les autres — en indiquant leur rang, leur
clé, et l'adresse publique par laquelle les joindre :

```bash
/opt/orion/scripts/orion-mesh.sh add-peer 2 "CLE_DU_SERVEUR_2" serveur2-public.exemple.fr:51820
/opt/orion/scripts/orion-mesh.sh hosts
/opt/orion/scripts/orion-mesh.sh up
/opt/orion/scripts/orion-mesh.sh status
```

`hosts` pose la résolution privée des noms. `status` affiche les liaisons, les
pairs attendus d'après la grappe, et teste la joignabilité de chacun.

`add-peer` n'est normalement plus nécessaire : la liaison par jeton échange
les clés toute seule. Il reste utile avant que l'interface soit joignable, ou
pour réparer une liaison dont l'échange a échoué.

### Mettre en place la réplication

Sans elle, la haute disponibilité est **décorative** : une bascule promouvrait
une base dépourvue des données de l'autre site.

Sur le serveur **source** (rang 1) :

```bash
/opt/orion/scripts/orion-replication.sh expose
/opt/orion/scripts/orion-replication.sh grant 2
```

`expose` ajoute l'écoute de MySQL sur la seule adresse privée — jamais sur
`0.0.0.0` — sans retirer `127.0.0.1`, par lequel l'ERP accède à sa base.
`grant` crée le compte de réplication, restreint à l'adresse privée du
réplica, et affiche la commande à lancer en face.

Sur le **réplica** :

```bash
/opt/orion/scripts/orion-replication.sh follow 1 'MOT_DE_PASSE_AFFICHE'
/opt/orion/scripts/orion-replication.sh status
```

Le mot de passe n'est affiché qu'une fois et stocké nulle part : relancez
`grant` si vous le perdez, il sera simplement remplacé.

La page **Réplication** se remplit ensuite à chaque vérification des serveurs.
Elle affichait jusqu'ici un tableau que rien n'alimentait.

### Synchroniser les fichiers

La base se réplique, les fichiers non. Une facture dont le PDF manque est une
donnée incomplète.

Sur chaque serveur, une fois :

```bash
/opt/orion/scripts/orion-mesh.sh media-key
```

puis déclarez la clé obtenue sur **l'autre** serveur :

```bash
/opt/orion/scripts/orion-mesh.sh trust 1 "CLE_DU_SERVEUR_1"
```

La clé est liée à l'adresse privée de son pair : même divulguée, elle ne sert
à rien depuis ailleurs.

Vérifiez sans rien copier, puis planifiez sur le serveur actif :

```bash
sudo -u orion /opt/orion/backend/.venv/bin/python /opt/orion/backend/manage.py ha_sync_media --constat
```

La copie part **toujours du serveur actif** vers les autres : lui seul reçoit
des téléversements. Lancée sur un passif, la commande refuse et le dit —
copier dans l'autre sens écraserait des fichiers récents par des anciens.

Elle ne supprime jamais rien côté destination. Un fichier absent de la source
peut provenir d'une bascule précédente, où l'autre serveur a reçu des
téléversements ; la place gagnée ne vaudrait pas ce qu'on risquerait de
perdre.

## La bascule automatique : élection par majorité

La bascule **manuelle** est opérationnelle depuis le début. La bascule
**automatique** l'est désormais aussi, mais seulement à partir de **trois
serveurs** — et cette condition n'est pas une limite d'implémentation, c'est
le fond du problème.

### Pourquoi une majorité est nécessaire

Un serveur qui ne joint plus le principal ne peut pas savoir lequel des deux
cas suivants il observe :

- le principal est réellement tombé ;
- le réseau s'est coupé, et c'est lui-même qui est isolé.

Les deux lui apparaissent exactement de la même façon. S'il se promeut sur
cette seule vue, alors lors d'une coupure réseau **chaque** serveur isolé tient
le même raisonnement au même moment : deux serveurs actifs, deux bases
acceptant des écritures, des devis et des factures différents portant les mêmes
numéros. Aucune réconciliation automatique n'existe pour cela ; la réparation
se fait à la main, ligne par ligne.

La règle qui l'empêche : **un candidat ne prend la main que s'il obtient la
voix d'une majorité stricte des serveurs déclarés, et chaque serveur n'accorde
qu'une voix par élection.** Deux majorités d'un même ensemble ont forcément un
serveur en commun, et celui-ci n'a voté qu'une fois : deux candidats ne peuvent
donc pas gagner la même élection. La divergence devient structurellement
impossible, au lieu d'être simplement improbable.

| Serveurs déclarés | Voix nécessaires | Bascule automatique |
|---|---|---|
| 2 | 2 | impossible — le serveur tombé devrait voter |
| 3 | 2 | oui, si un second serveur répond |
| 4 | 3 | oui, si deux autres répondent |
| 5 | 3 | oui, si deux autres répondent |

Le dénominateur est le nombre de serveurs **déclarés**, jamais le nombre de
serveurs joignables : calculer la majorité sur ce qu'un serveur voit lui
permettrait de former à lui seul « la majorité » de son propre isolement.

En revanche, un serveur **désactivé** ne compte pas : il est retiré de la
grappe par votre décision, le balayage de santé ne l'interroge plus, et il ne
peut plus recevoir la main. C'est ce qui permet de réduire une grappe sans
l'immobiliser.

> **Pour retirer un serveur, décochez `Serveur actif dans la grappe` au lieu
> de le laisser éteint.** Un serveur simplement éteint reste déclaré, et
> continue donc d'être compté dans la majorité : une grappe de trois serveurs
> dont deux sont éteints exigerait encore deux voix, et le survivant se
> clôturerait lui-même.

### À deux serveurs

La bascule automatique est refusée, avec ce motif écrit dans le journal des
événements plutôt qu'un silence. Deux voies pour l'obtenir :

| | Troisième serveur témoin | Contrôles de santé Cloudflare |
|---|---|---|
| Rôle | vote, sans servir de trafic | détecte et détourne depuis l'extérieur |
| Coût | une machine de plus | inclus dans le Load Balancer |
| L'ERP gère | tout | la base seulement |

Un témoin suffit : il n'a pas besoin de servir du trafic, seulement de
répondre au vote. C'est la voie la plus simple si vous disposez d'une petite
machine ailleurs.

### L'autre moitié du problème : le chef isolé

Exiger une majorité pour **promouvoir** interdit à une minorité d'élire un
nouveau chef. Cela ne suffit pas, et il faut le savoir : le serveur **déjà
actif** qui se retrouve du mauvais côté d'une coupure continue, lui, de se
croire actif et d'accepter des écritures — tandis que la majorité, de l'autre
côté, en élit légitimement un autre. Deux serveurs écrivent alors, par un
chemin que l'élection seule ne ferme pas.

D'où la **clôture** : à chaque balayage de santé, le serveur actif vérifie
qu'il voit encore une majorité de la grappe. S'il ne la voit plus, il refuse
les écritures jusqu'à la retrouver, avec ce message :

> Ce serveur Orion ne voit plus une majorité de la grappe : écriture refusée
> pour éviter deux serveurs actifs. Elle reprendra automatiquement au retour de
> la majorité.

La lecture reste possible, et la reprise est automatique — aucune intervention
n'est nécessaire quand le réseau revient.

Perdre l'écriture sur le serveur isolé est le prix de cette garantie, et c'est
le bon prix : une indisponibilité s'attend, s'explique et se répare en
rétablissant le réseau. Une divergence, elle, se répare à la main, ligne par
ligne, en choisissant quelle facture garder.

La clôture ne s'applique pas à **deux** serveurs : le remède y serait pire que
le mal, puisqu'une simple coupure du lien rendrait inutilisable le seul serveur
qui fonctionne. À deux serveurs, la protection repose sur la confirmation
manuelle.

### Activation

Trois réglages, dans cet ordre :

1. `Bascule activée` — déjà vrai par défaut ;
2. décocher `Confirmation manuelle obligatoire` ;
3. cocher `Bascule automatique activée`.

Et sur chaque serveur secondaire, `Promotion automatique autorisée` : un
serveur dont la case est décochée ne sera jamais promu sans intervention
humaine, même s'il est le mieux classé.

Tant que `Confirmation manuelle obligatoire` reste cochée, rien ne se déclenche
tout seul — c'est la valeur par défaut, et elle convient à une installation à
deux serveurs.

### Lire un refus

Chaque élection perdue est journalisée avec le détail des voix : qui a voté
pour, qui a refusé et pourquoi, l'époque, et le nombre de voix requises. Une
bascule qui ne se produit pas sans que rien ne dise pourquoi serait aussi
gênante qu'une bascule à tort : on ne saurait pas si le mécanisme a jugé, ou
s'il dort.

Les refus les plus fréquents :

| Motif | Ce qu'il faut faire |
|---|---|
| « impossible avec 2 serveur(s) » | ajouter un témoin, ou basculer à la main |
| « pas de majorité » | les autres serveurs ne répondent pas : vérifier le réseau privé |
| « le serveur principal reste joignable » | un seul serveur le croit tombé — c'est lui qui est isolé |
| « aucun serveur éligible » | `Promotion automatique autorisée` décochée partout, ou retard de réplication trop élevé |

## Diagnostic

**La bascule dit « n'a pas d'URL de base ».** Le serveur cible n'a pas de
sous-domaine renseigné dans **Serveurs**.

**« Aucun enregistrement CNAME ou A nommé … ».** L'indirection n'existe pas
encore dans la zone. Créez-la, pointée vers le serveur actuellement actif.

**« le CNAME pointerait sur lui-même ».** L'URL de base d'un serveur vaut le
nom d'indirection. Donnez à chaque serveur son propre sous-domaine.

**« restée en lecture seule après la promotion ».** L'utilisateur MySQL n'a pas
le privilège `SUPER`. Rien n'a basculé : l'état est intact.

**Tous les serveurs apparaissent hors ligne.** `ORION_NODE_DOMAIN` manque dans
le `.env`, ou le sous-domaine n'est pas dans `ALLOWED_HOSTS`. Vérifiez les logs
pour un 400 DisallowedHost sur `/ha/health/`.

**Une bascule « réussie » mais les domaines ne suivent pas.** Vérifiez que
« Déplacer les domaines à la bascule » est activé : désactivé, l'étape est
sautée et la trace d'audit l'indique (`"skipped": true`).

**« Liaison refusée » alors que le test passe.** L'échange n'a abouti que
dans un sens : le serveur distant ne joint pas celui-ci, alors que l'inverse
fonctionne. Vérifiez les règles de pare-feu dans CE sens, et que l'**adresse
publique de ce serveur** — en haut de la page Clé de liaison — est bien celle
par laquelle les autres peuvent le joindre. La fiche n'est volontairement pas
enregistrée : une liaison à sens unique ne se découvrirait qu'à la bascule.

**Un pair WireGuard reste injoignable.** `orion-mesh.sh status` teste
chaque adresse privee. Verifiez le port UDP au pare-feu des DEUX cotes, et
que l'`Endpoint` declare est joignable depuis l'autre site. Derriere un NAT,
au moins un des deux doit avoir un endpoint atteignable.

**La replication ne demarre pas.** `orion-replication.sh follow` teste
d'abord la joignabilite du port 3306 prive et le dit explicitement.
Si elle echoue : le reseau prive est-il actif, et `expose` a-t-il ete lance
sur la source ?

**Retard de replication « inconnu ».** La replication est arretee, pas a
jour. C'est une panne, pas une absence de retard : `orion-replication.sh
status` donne les fils arretes et la derniere erreur.

**La synchronisation des medias echoue en silence.** La cle SSH du compte
orion manque, ou n'est pas declaree en face : `orion-mesh.sh media-key`
puis `trust` sur l’autre serveur. `--constat` montre la commande exacte.

**Un serveur ne se relie pas.** Lancez « Tester » sur la page Clé de
liaison : chacun des cinq contrôles nomme sa cause et son remède.

**« Jeton incomplet ou altéré ».** Le jeton a été coupé au copier-coller — le
cas le plus fréquent, parce que les terminaux replient les longues lignes.
Reprenez-le en entier depuis la page Clé de liaison du serveur d'origine. Sans
cette empreinte de contrôle, un jeton tronqué donnait une clé qui ressemblait
à une clé : acceptée par le formulaire, refusée par le serveur distant, et le
message accusait alors la machine d'en face.

**« Le serveur distant refuse cette clé » (403).** Le jeton vient d'un autre
serveur, ou la clé de la grappe a été régénérée depuis qu'il a été copié.

**« L'identifiant est déjà pris ».** Une machine a été clonée depuis une
autre, et les deux portent la même identité. L'une des deux refuse alors
toutes ses écritures. Renommez-la depuis sa page Clé de liaison.

**Les boutons du Réseau privé ou de la Répartition ne font rien.** Le compte
`orion` n'a pas le droit sudo de lancer les scripts. Le message rapporte
`orion is not in the sudoers file`. Vérifiez que
`/etc/sudoers.d/orion-reseau` est installé — c'est le rôle de
`scripts/orion-appliquer-systeme.sh`, appelé aussi bien par l'installation
(`02-deploy-orion.sh`) que par la mise à jour (`update_orion.sh`). Il parcourt
le dossier `sudoers/` : il n'y a aucune liste de noms à tenir à jour, et donc
aucun fichier à oublier. Une mise à jour suffit à poser la règle.

**Des poids réglés qui ne changent rien.** Seul le DNS est activé, et le DNS
ne sait pas exprimer de poids : il sert des parts égales. La page le signale ;
activez nginx pour que les poids comptent.

**Une part de vos visiteurs reçoit des erreurs.** Un serveur en panne est
resté dans le tour : « Retirer du tour un serveur en panne » est décoché.
C'est la panne la plus pénible à diagnostiquer, puisque l'ERP fonctionne —
mais seulement pour deux visiteurs sur trois.

**Un serveur revenu ne reprend jamais la main.** `ha_check_nodes` donne le
motif exact : rang insuffisant, stabilité trop courte, réplication en retard,
politique sur « jamais », ou divergence détectée.

**« accepte les écritures alors que la main est à … ».** Divergence : la base
du revenant n'est pas en lecture seule. Voir la section ci-dessus — ne
basculez pas avant de l'avoir traitée.
