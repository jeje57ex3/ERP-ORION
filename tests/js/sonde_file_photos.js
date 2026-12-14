/* Sonde de la file de photos, executee par Node.
 *
 * Le decoupage en groupes est la correction elle-meme : un test qui se
 * contente de chercher le nom de la fonction dans la source passerait alors
 * meme si elle rendait toujours UN seul groupe -- mutation constatee. On
 * execute donc le vrai code, hors navigateur.
 *
 * Rend un JSON lu par tests/test_mobile_web_transfert_photos.py.
 */
'use strict';

global.window = {};
require('../../static/js/orion-file-photos.js');
var File = global.window.OrionFilePhotos;

function photo(nom, mo) { return { name: nom, size: Math.round(mo * 1024 * 1024) }; }

var resultat = {};

// Trois photos de 8 Mo contre un budget de 20 Mo : 2 + 1.
resultat.groupes_8mo = File.grouper(
  [photo('a', 8), photo('b', 8), photo('c', 8)], 20 * 1024 * 1024
).map(function (g) { return g.map(function (f) { return f.name; }); });

// Budget 0 : aucun plafond, un seul groupe.
resultat.sans_budget = File.grouper(
  [photo('a', 8), photo('b', 8), photo('c', 8)], 0
).map(function (g) { return g.length; });

// Une photo seule plus lourde que le budget forme quand meme son groupe :
// la perdre en silence serait pire que la laisser refuser par le serveur.
resultat.photo_enorme = File.grouper(
  [photo('enorme', 50)], 20 * 1024 * 1024
).map(function (g) { return g.length; });

resultat.lot_vide = File.grouper([], 20 * 1024 * 1024).length;

// deposerLots : on remplace l'ecriture en base par un espion, IndexedDB
// n'existant pas sous Node.
var deposes = [];
File.deposer = function (champs, fichiers, cle) {
  deposes.push({
    cle: cle,
    debut: champs.lot_debut,
    total: champs.lot_total,
    noms: fichiers.map(function (f) { return f.name; }),
  });
  return Promise.resolve();
};

var lot = [photo('a', 8), photo('b', 8), photo('c', 8)];

File.deposerLots({ libelle: 'Facade' }, lot, 20 * 1024 * 1024)
  .then(function () {
    resultat.depot_simple = deposes.slice();
    deposes.length = 0;
    // Le reste d'un envoi interrompu : les photos 2 et 3 d'un lot de 3,
    // avec la cle de la tentative directe.
    return File.deposerLots({ libelle: 'Facade' }, lot.slice(1),
                            20 * 1024 * 1024,
                            { prefixe: 'd-42', debut: 2, total: 3 });
  })
  .then(function () {
    resultat.depot_reprise = deposes.slice();
    process.stdout.write(JSON.stringify(resultat));
  })
  .catch(function (e) {
    process.stdout.write(JSON.stringify({ erreur: String(e) }));
    process.exitCode = 1;
  });
