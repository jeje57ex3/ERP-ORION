# Marges et tarifs

**Écran : BTP ▸ Marges et tarifs** — adresse `/btp/marges/`

Cette page répond à une seule question : **à quel prix dois-je vendre ?**

Le chantier sait ce qu'il coûte — fournitures achetées, heures passées. Le
devis dit ce que vous facturez. Entre les deux il manquait tout : les
assurances, le loyer de l'atelier, le crédit du fourgon, le comptable. Ces
dépenses-là ne s'imputent sur aucun chantier en particulier, et elles sont
pourtant payées par tous les chantiers.

---

## En trois étapes

### 1. Saisir vos sorties d'argent régulières

Tout ce qui se paie **qu'il y ait du travail ou non**, et qu'aucun chantier
ne porte :

| Famille | Exemples |
|---|---|
| Assurances | RC décennale, multirisque, flotte |
| Véhicules et carburant | crédit-bail, entretien, gazole |
| Matériel, outillage, location | échafaudage, nacelle, petit outillage |
| Local, atelier, dépôt | loyer, électricité, alarme |
| Personnel non imputé | secrétariat, conducteur de travaux |
| Comptable, banque, logiciels | expert-comptable, frais bancaires, Orion |
| Téléphone, internet, publicité | forfaits, site web, encarts |
| Impôts et taxes | CFE, taxe foncière |
| Emprunts et crédits-bails | annuités |

**Saisissez le montant de l'échéance que vous recevez**, pas un total
annuel : 650 € pour un loyer mensuel, 1 840 € pour une assurance annuelle.
C'est la périodicité qui dit laquelle, et l'ERP qui annualise.

> Un contrat résilié en cours d'année : **décochez « Active »** plutôt que de
> le supprimer. Il a bien été payé de janvier à août ; l'effacer réécrirait
> le passé, le laisser actif gonflerait le coefficient de l'an prochain.

### 2. Indiquer votre déboursé annuel prévu

Ce que vous prévoyez de dépenser dans l'année **en matériaux, fournitures et
heures de chantier** — hors charges régulières.

Les charges ne veulent rien dire toutes seules : 42 000 € écrasent un artisan
seul et ne pèsent presque rien pour quinze personnes. C'est le rapport des
deux que la page affiche :

```
taux de frais généraux = charges annuelles ÷ déboursé annuel prévu
```

42 000 € sur 140 000 € : **30 %**. Chaque euro dépensé sur un chantier porte
donc 30 % de frais généraux.

> Tant que ce chiffre n'est pas renseigné, la page ne suggère aucun
> coefficient — et le dit. Elle n'affiche pas « 0 % » : votre taux est
> inconnu, pas nul.

### 3. Fixer vos coefficients, par type de travaux

Un coefficient est le nombre par lequel on multiplie un déboursé pour obtenir
un prix de vente. **Deux coefficients, pas un seul :**

- **Main-d'œuvre** — les heures supportent l'encadrement, les véhicules, les
  assurances de personnel. 1,45 signifie : une heure qui coûte 30 € est
  vendue 43,50 €.
- **Matériaux et fournitures** — un sac de ciment n'y est presque pour rien.
  1,20 signifie : un article acheté 100 € est vendu 120 €.

Une ligne par type de travaux (électricité, étanchéité, domotique,
informatique), plus la ligne **« Tous les travaux »** — celle qui s'applique
aux chantiers dont le métier n'a pas sa propre ligne, et aux devis sans
chantier. **Commencez par celle-là** : sans elle, la plupart de vos devis ne
recevront aucune marge.

#### Les deux colonnes de droite

- **Suggéré** — ce que vos charges impliquent :
  `(1 + taux de frais généraux) ÷ (1 − marge visée)`. Avec 30 % de frais
  généraux et 10 % de marge visée : 1,30 ÷ 0,90 = **1,444**.
  **Il ne s'applique pas tout seul** : recopiez-le dans les deux coefficients
  si vous le retenez.
- **Marge réelle** — ce que *vos* coefficients laissent une fois les frais
  généraux payés. Un coefficient rond de 1,40 avec 30 % de frais généraux ne
  laisse pas 10 % mais **7,14 %**. C'est ce chiffre-là qui finira sur votre
  compte de résultat ; s'il est négatif, il s'affiche en rouge.

> La **marge visée** ne chiffre aucun devis. Elle sert uniquement au
> coefficient suggéré. Si vous saisissez 25 % de marge visée et laissez vos
> coefficients à 1, aucun devis ne portera de marge — parce que personne n'a
> validé la suggestion.

---

## Comment la marge entre dans un devis

### À la création du devis

Un devis créé depuis un chantier reprend ses fournitures et ses heures avec
leur **déboursé** — ce que la ligne coûte vraiment. La case **« Appliquer les
coefficients de marge »**, cochée par défaut, transforme alors chaque prix
unitaire :

```
prix unitaire = déboursé × coefficient
```

selon que la ligne est de la main-d'œuvre ou du matériel.

### Depuis la fiche du devis

L'encadré **« Marge de ce devis »**, à droite, affiche le déboursé, le vendu,
la marge en euros et en pourcentage. Le bouton **« Appliquer les
coefficients »** recalcule tout.

**Vous pouvez le presser autant de fois que vous voulez.** Le calcul repart
toujours du déboursé : deux clics donnent le même devis qu'un seul. C'est ce
qui permet de corriger un coefficient et de ré-appliquer sans que les marges
se composent entre elles.

### Aucune ligne « marge » n'apparaît sur le devis

Le client lit des prix, comme sur n'importe quel devis. La marge est **diluée
dans l'ensemble** : elle vit à l'intérieur de chaque prix unitaire.

Une ligne « Marge 18 % — 4 320 € » sur un devis est une invitation à la
négocier.

Le déboursé, lui, **ne sort jamais** : ni dans le PDF remis au client, ni
dans le portail client, ni même dans le tableau des lignes à l'écran. Il
n'apparaît que dans l'encadré interne et dans le formulaire d'une ligne.

---

## Les lignes que les coefficients ne touchent pas

Trois cas, signalés par l'écran plutôt que devinés :

1. **Une ligne sans déboursé** — une prestation tapée à la main, un ouvrage
   de la bibliothèque de prix. La multiplier reviendrait à majorer un prix de
   vente déjà saisi, une fois de plus à chaque clic. Pour qu'elle porte la
   marge, renseignez son **déboursé unitaire** dans le formulaire de la
   ligne.
2. **Une étape de planning** — elle ne porte aucun coût connu. Elle arrive au
   devis à zéro, et reste à chiffrer.
3. **Une ligne de section** — c'est un intitulé, pas une prestation.

Quand une partie des lignes échappe au calcul, l'encadré de marge le dit : le
chiffre affiché est alors un **maximum**, puisque ces lignes comptent dans le
vendu et pour zéro dans le déboursé.

---

## Deux points à connaître

**Appliquer les coefficients remplace un prix de vente saisi à la main**, y
compris un prix repris du catalogue. C'est voulu : un coefficient qui ne
s'appliquerait qu'à la moitié des lignes afficherait une marge que vous
n'obtiendriez pas. Si une ligne doit garder son prix négocié, appliquez les
coefficients d'abord, puis corrigez cette ligne-là.

**Un devis garde les coefficients avec lesquels il a été chiffré.** Relever
vos tarifs en juin ne réécrit pas un devis de mars : la fiche du devis
affiche la date d'application et les deux coefficients employés ce jour-là.

---

## Tout se pilote depuis l'interface

Création, modification et suppression des charges comme des coefficients,
déboursé annuel prévu, application de la marge à un devis : aucune de ces
opérations ne passe par un terminal.
