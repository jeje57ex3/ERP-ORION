/* ═══════════════════════════════════════════════════════════════════════════
 * Configurateur — poser du matériel sur une photographie de mur.
 * ═══════════════════════════════════════════════════════════════════════════
 *
 * LE MUR EST UNE PHOTO, PAS UN DESSIN. Il n'y a donc plus de perspective à
 * calculer, plus d'inclinaison à régler : la zone posable est un rectangle
 * relevé SUR l'image, et un clic y tombe directement en coordonnées de mur.
 * Tout le code de rotation a disparu avec le pan dessiné qu'il servait.
 *
 * ON TRAVAILLE UNE SURFACE À LA FOIS. Les sélecteurs de pièce et de surface
 * ne changent pas la photo — ils changent le JEU D'OBJETS affiché. Chaque
 * mur de chaque pièce garde les siens, et le récapitulatif les compte tous.
 *
 * RIEN N'EST PERDU EN CHANGEANT DE SURFACE. Les objets posés ailleurs
 * restent dans `etat.objets` avec leur pièce et leur surface ; ils ne sont
 * simplement pas dessinés tant qu'on n'y est pas revenu. Le récapitulatif,
 * lui, les compte TOUS — sans quoi le total baisserait en changeant de mur.
 *
 * CE QUE LE NAVIGATEUR FAIT POUR NOUS. Un clic sur le pan incliné arrive
 * dans `offsetX`/`offsetY` déjà exprimé dans le repère du mur : le moteur a
 * appliqué l'inverse de la transformation. C'est ce qui remplace le lancer
 * de rayon d'une scène WebGL.
 *
 * TOUT EST EN POURCENTAGE DE LA FACE. Un objet posé à 40 % / 25 % reste au
 * même endroit quand la pièce change de taille ou la fenêtre de largeur.
 *
 * LE PRIX AFFICHÉ EST UN CONFORT. Le serveur refait la somme depuis le
 * catalogue en base au moment du devis : un total juste à l'écran et faux
 * en base serait pire que pas de total du tout.
 */
(function () {
  'use strict';

  var racine = document.querySelector('.p3d');
  if (!racine) { return; }

  var donneesCatalogue = document.getElementById('p3d-catalogue-data');
  var donneesPieces = document.getElementById('p3d-pieces-data');
  if (!donneesCatalogue || !donneesPieces) { return; }

  var CATALOGUE = JSON.parse(donneesCatalogue.textContent);
  var PIECES = JSON.parse(donneesPieces.textContent);

  // Index plat par identifiant : la colonne de gauche est groupée par
  // famille, mais un objet posé ne connaît que son produit.
  var PRODUITS = {};
  Object.keys(CATALOGUE).forEach(function (famille) {
    CATALOGUE[famille].forEach(function (p) { PRODUITS[p.id] = p; });
  });

  var scene = document.getElementById('p3dScene');
  var panneau = document.getElementById('p3dPanneau');
  var face = document.getElementById('p3dFace');
  if (!scene || !panneau || !face) { return; }

  var selecteurPiece = document.getElementById('p3dChoixPiece');
  var selecteurSurface = document.getElementById('p3dSurface');
  var selecteurGamme = document.getElementById('p3dGamme');
  var teintes = document.getElementById('p3dTeintes');
  var teinteLibre = document.getElementById('p3dTeinteLibre');
  var voile = document.getElementById('p3dVoile');

  var vueMur = document.getElementById('p3dVueMur');
  var vueDetail = document.getElementById('p3dVueDetail');
  var eclate = document.getElementById('p3dEclate');
  var eclateScene = document.getElementById('p3dEclateScene');
  var eclatePied = document.getElementById('p3dEclatePied');
  var eclateVide = document.getElementById('p3dEclateVide');
  var catalogue = document.getElementById('p3dCatalogue');
  var boutonReplier = document.getElementById('p3dReplier');

  var listeRecap = document.getElementById('p3dListe');
  var listeVide = document.getElementById('p3dListeVide');
  var totalAffiche = document.getElementById('p3dTotal');
  var boutonEnvoyer = document.getElementById('p3dEnvoyer');
  var zoneErreur = document.getElementById('p3dErreur');
  var astuce = document.getElementById('p3dAstuce');

  var blocFinitions = document.getElementById('p3dFinitions');
  var titreFinitions = document.getElementById('p3dFinitionsTitre');
  var pastilles = document.getElementById('p3dPastilles');
  var consigne = document.getElementById('p3dConsigne');
  var boutonAnnuler = document.getElementById('p3dAnnulerSelection');
  var recherche = document.getElementById('p3dRecherche');

  /* ── L'état ─────────────────────────────────────────────────────────── */
  var etat = {
    piece: (selecteurPiece && selecteurPiece.value) || 'salon',
    surface: 'mur',
    mur: 'nord',
    produit: null,
    finition: null,
    objets: []         // {cle, produit, finition, piece, surface, mur, x, y}
  };
  var compteur = 0;

  /* ── L'échelle de la photographie ───────────────────────────────────── */
  /* CE N'EST PLUS LA PIÈCE QUI DONNE L'ÉCHELLE, C'EST L'IMAGE.
   *
   * Sur un mur dessiné, la face valait les 5,00 m du salon et une plaque
   * de 80 mm y faisait 1,6 % de large. Sur la photographie, la zone
   * posable ne montre qu'environ 1,60 m de mur : y appliquer l'ancienne
   * règle aurait donné des prises de six pixels à côté d'un vase qui, lui,
   * fait 60 cm à l'écran. Les deux dimensions sont lues dans la feuille de
   * style (`--p3d-zone-l`, `--p3d-zone-h`), là où le cadrage est décrit.
   *
   * Les dimensions de la pièce restent utilisées AILLEURS : le serveur en
   * a besoin pour chiffrer, et le sélecteur de surface continue de séparer
   * les objets mur par mur. */
  var ZONE_DEFAUT = { l: 1600, h: 1000 };

  function dimensionsDeLaFace() {
    var style = getComputedStyle(racine);
    var l = parseFloat(style.getPropertyValue('--p3d-zone-l'));
    var h = parseFloat(style.getPropertyValue('--p3d-zone-h'));
    return {
      l: (isFinite(l) && l > 0) ? l : ZONE_DEFAUT.l,
      h: (isFinite(h) && h > 0) ? h : ZONE_DEFAUT.h
    };
  }

  function appliquerLaSurface() {
    face.dataset.surface = etat.surface;
    face.dataset.mur = (etat.surface === 'mur') ? etat.mur : '';
    redessinerLesObjets();
  }

  /* IL N'Y A PLUS RIEN À FAIRE GLISSER. Le mur est une photographie prise
   * de face : l'incliner reviendrait à déformer l'image. Les quelque
   * soixante lignes de rotation, de bornes d'angle et de capture de
   * pointeur qui vivaient ici ont été retirées avec le pan dessiné
   * qu'elles servaient — un réglage sans effet visible est pire qu'absent.
   * `glisse` reste déclaré à faux : la pose le consulte pour ne pas poser
   * un objet à la fin d'un geste. */
  var glisse = null;

  /* ── La couleur du mur ──────────────────────────────────────────────── */
  /* UNE PASTILLE SANS TEINTE REND SA COULEUR À LA PHOTO. Sans elle, le
   * visiteur qui essayait « terracotta » ne pouvait plus revenir au mur
   * d'origine : il n'existait aucune valeur signifiant « pas de voile ».
   * C'est `--p3d-teinte-force` qui décide, pas la couleur elle-même. */
  function poserLaTeinte(couleur, pastille) {
    var nue = !couleur;
    racine.style.setProperty('--p3d-teinte-force', nue ? '0' : '.62');
    if (!nue) { racine.style.setProperty('--p3d-mur-couleur', couleur); }
    if (voile) { voile.hidden = false; }
    if (teintes) {
      teintes.querySelectorAll('.p3d-teinte').forEach(function (b) {
        b.classList.toggle('actif', b === pastille);
      });
    }
    if (teinteLibre && pastille !== teinteLibre && couleur) {
      teinteLibre.value = couleur;
    }
  }

  if (teintes) {
    teintes.querySelectorAll('.p3d-teinte').forEach(function (bouton) {
      bouton.addEventListener('click', function () {
        poserLaTeinte(bouton.dataset.teinte, bouton);
      });
    });
  }
  if (teinteLibre) {
    teinteLibre.addEventListener('input', function () {
      poserLaTeinte(teinteLibre.value, teinteLibre);
    });
  }

  /* ── Choisir un matériel ────────────────────────────────────────────── */
  function choisirLeProduit(id) {
    var produit = PRODUITS[id];
    if (!produit) { return; }
    etat.produit = produit;
    etat.finition = produit.finitions.filter(function (f) { return f.defaut; })[0]
                    || produit.finitions[0];

    document.querySelectorAll('.p3d-article').forEach(function (b) {
      b.classList.toggle('actif', String(b.dataset.produit) === String(id));
    });

    titreFinitions.textContent = produit.nom;
    pastilles.innerHTML = '';
    produit.finitions.forEach(function (f) {
      var bouton = pastilleDeFinition(f, etat.finition.id, function () {
        etat.finition = f;
        consigne.textContent = messageDePose(produit, f);
        peindreLesVignettes();
        if (eclate && !eclate.hidden) { rafraichirLEclate(); }
      });
      pastilles.appendChild(bouton);
    });

    consigne.textContent = messageDePose(produit, etat.finition);
    blocFinitions.hidden = false;
    // Le liseré de la zone posable n'apparaît QUE lorsqu'un matériel est
    // pris : un cadre en pointillés permanent abîmerait la photographie
    // pour ne rien apprendre à personne.
    racine.classList.add('p3d-arme');
  }

  function pastilleDeFinition(f, idActif, auClic) {
    var bouton = document.createElement('button');
    bouton.type = 'button';
    bouton.className = 'p3d-pastille' + (f.id === idActif ? ' actif' : '');
    bouton.style.setProperty('--plaque', f.plaque);
    bouton.style.setProperty('--mecanisme', f.mecanisme);
    bouton.title = f.nom + (f.supplement_ht
      ? ' (+' + f.supplement_ht.toFixed(0) + ' €)' : '');
    bouton.setAttribute('aria-label', f.nom);
    bouton.addEventListener('click', function () {
      bouton.parentNode.querySelectorAll('.p3d-pastille')
        .forEach(function (p) { p.classList.remove('actif'); });
      bouton.classList.add('actif');
      auClic();
    });
    return bouton;
  }

  function messageDePose(produit, finition) {
    var ou = { mur: 'le mur', plafond: 'le plafond', sol: 'le sol',
               exterieur: 'le mur' }[produit.support] || 'le mur';
    return 'Finition ' + finition.nom + ' — posé au centre. Cliquez sur '
         + ou + ' pour en ajouter un autre.';
  }

  document.querySelectorAll('.p3d-article').forEach(function (bouton) {
    bouton.addEventListener('click', function () {
      choisirLeProduit(bouton.dataset.produit);
      // SI LA SURFACE NE CONVIENT PAS, ON Y VA. Choisir un spot puis
      // s'entendre dire « ça se pose au plafond » sans y être emmené
      // laissait le visiteur chercher le bon réglage dans la barre.
      allerSurLaSurfaceDe(PRODUITS[bouton.dataset.produit]);
      poserAuCentre(PRODUITS[bouton.dataset.produit]);
      peindreLesVignettes();
      if (eclate && !eclate.hidden) { rafraichirLEclate(); }
    });
  });

  function allerSurLaSurfaceDe(produit) {
    if (!produit || !selecteurSurface) { return; }
    var attendu = (produit.support === 'exterieur') ? 'mur' : produit.support;
    if (attendu === etat.surface) { return; }
    var valeur = (attendu === 'mur') ? 'mur:nord' : attendu + ':';
    var existe = Array.prototype.some.call(
      selecteurSurface.options, function (o) { return o.value === valeur; });
    if (!existe) { return; }
    selecteurSurface.value = valeur;
    lireLaSurfaceChoisie();
    appliquerLaSurface();
  }

  boutonAnnuler.addEventListener('click', function () {
    etat.produit = null; etat.finition = null;
    blocFinitions.hidden = true;
    racine.classList.remove('p3d-arme');
    document.querySelectorAll('.p3d-article.actif')
      .forEach(function (b) { b.classList.remove('actif'); });
  });

  /* ── Rechercher ─────────────────────────────────────────────────────── */
  if (recherche) {
    recherche.addEventListener('input', function () {
      var terme = recherche.value.trim().toLowerCase();
      var visibles = 0;
      document.querySelectorAll('.p3d-article').forEach(function (article) {
        var correspond = !terme
          || article.dataset.recherche.indexOf(terme) !== -1;
        article.hidden = !correspond;
        if (correspond) { visibles += 1; }
      });
      // Une famille dont tous les articles sont masqués ne doit pas laisser
      // son titre seul au milieu de la colonne.
      document.querySelectorAll('.p3d-famille').forEach(function (famille) {
        famille.hidden = famille.querySelectorAll(
          '.p3d-article:not([hidden])').length === 0;
      });
      document.querySelector('.p3d-aucun-resultat').hidden = visibles !== 0;
    });
  }

  /* ── Poser ──────────────────────────────────────────────────────────── */
  face.addEventListener('click', function (ev) {
    if (glisse || ev.target.closest('.p3d-objet')) { return; }
    if (!etat.produit) {
      signaler('Choisissez d\u2019abord un matériel dans la colonne de gauche.');
      return;
    }
    var attendu = etat.produit.support === 'exterieur' ? 'mur'
                                                       : etat.produit.support;
    if (etat.surface !== attendu) {
      signaler(etat.produit.nom + ' se pose sur '
               + ({ mur: 'un mur', plafond: 'le plafond',
                    sol: 'le sol' }[attendu] || 'un mur')
               + ' : choisissez cette surface au-dessus.');
      return;
    }

    // offsetX/offsetY sont DÉJÀ dans le repère de la face : le navigateur a
    // appliqué l'inverse de la transformation pour nous.
    var largeurFace = face.offsetWidth || 1;
    var hauteurFace = face.offsetHeight || 1;
    var x = (ev.offsetX / largeurFace) * 100;
    var y = 100 - (ev.offsetY / hauteurFace) * 100;   // compté depuis le bas

    compteur += 1;
    var pose = borner(x, y, etat.produit);
    etat.objets.push({
      cle: 'o' + compteur,
      produit: etat.produit.id,
      finition: etat.finition.id,
      piece: etat.piece,
      surface: etat.surface,
      mur: (etat.surface === 'mur') ? etat.mur : '',
      x: pose.x,
      y: pose.y
    });
    effacerErreur();
    if (astuce) { astuce.classList.add('p3d-efface'); }
    redessinerLesObjets();
    rafraichirLeRecap();
  });

  function borner(x, y, produit) {
    /* UN OBJET NE DÉBORDE PAS DU MUR, ET C'EST UNE MESURE, PAS UN GOÛT.
     *
     * L'objet est centré sur le point cliqué : sa demi-largeur dépasse
     * donc le bord dès qu'on clique près de l'arête. Un tableau
     * électrique de 450 mm posé à 98 % passait à moitié derrière le
     * retour de mur — et le pré-devis, lui, le comptait entier.
     *
     * Les marges se calculent en pourcentage DE LA FACE, puisque c'est
     * l'unité dans laquelle l'objet est placé. */
    var dim = dimensionsDeLaFace();
    var demiL = (produit.largeur_mm / dim.l) * 50;
    var demiH = (produit.hauteur_mm / dim.h) * 50;
    return {
      x: Math.max(demiL, Math.min(100 - demiL, x)),
      y: Math.max(demiH, Math.min(100 - demiH, y))
    };
  }

  /* ── Se poser tout seul, au milieu du mur ──────────────────────────── */
  /* POURQUOI LE MATÉRIEL SE POSE SANS QU'ON CLIQUE SUR LE MUR.
   *
   * Prendre une référence dans le catalogue puis devoir viser la
   * photographie demandait au visiteur de faire confiance à une vignette
   * de 46 px avant de voir quoi que ce soit. Désormais le premier
   * exemplaire apparaît immédiatement au centre, à sa taille réelle et
   * dans sa finition : on voit CE QU'ON PREND. Le clic sur le mur reste
   * là pour en poser d'autres où l'on veut, et le « − » du
   * récapitulatif pour défaire en un geste.
   *
   * LE CENTRE N'EST PAS TOUJOURS LIBRE. Deux références posées
   * automatiquement l'une sur l'autre se seraient masquées, et le
   * visiteur aurait conclu que la seconde n'avait pas marché. On
   * s'écarte donc du centre, alternativement à droite puis à gauche,
   * d'une largeur et demie à chaque fois, puis d'une rangée. */
  function placeLibre(produit) {
    var dim = dimensionsDeLaFace();
    var pasX = (produit.largeur_mm / dim.l) * 130;
    var pasY = (produit.hauteur_mm / dim.h) * 160;
    var occupes = etat.objets.filter(surCetteSurface);

    function libre(x, y) {
      return !occupes.some(function (o) {
        return Math.abs(o.x - x) < pasX * 0.7
            && Math.abs(o.y - y) < pasY * 0.7;
      });
    }

    for (var rangee = 0; rangee < 6; rangee += 1) {
      for (var k = 0; k < 9; k += 1) {
        var dx = Math.ceil(k / 2) * pasX * ((k % 2) ? 1 : -1);
        var place = borner(50 + dx, 50 - rangee * pasY, produit);
        if (libre(place.x, place.y)) { return place; }
      }
    }
    return borner(50, 50, produit);
  }

  function poserAuCentre(produit) {
    if (!produit || !etat.finition) { return; }
    // La surface a déjà été ajustée par `allerSurLaSurfaceDe` ; si elle ne
    // correspond toujours pas — un spot alors que le plafond n'est pas
    // proposé — on ne pose rien plutôt que de poser au mauvais endroit.
    var attendu = (produit.support === 'exterieur') ? 'mur' : produit.support;
    if (etat.surface !== attendu) { return; }

    var place = placeLibre(produit);
    compteur += 1;
    etat.objets.push({
      cle: 'o' + compteur,
      produit: produit.id,
      finition: etat.finition.id,
      piece: etat.piece,
      surface: etat.surface,
      mur: (etat.surface === 'mur') ? etat.mur : '',
      x: place.x,
      y: place.y
    });
    effacerErreur();
    if (astuce) { astuce.classList.add('p3d-efface'); }
    redessinerLesObjets();
    rafraichirLeRecap();
  }

  function surCetteSurface(objet) {
    return objet.piece === etat.piece
        && objet.surface === etat.surface
        && (etat.surface !== 'mur' || objet.mur === etat.mur);
  }

  function finitionDe(produit, idFinition) {
    return produit.finitions.filter(function (f) {
      return f.id === idFinition;
    })[0] || produit.finitions[0];
  }

  function redessinerLesObjets() {
    face.querySelectorAll('.p3d-objet').forEach(function (n) { n.remove(); });
    var dim = dimensionsDeLaFace();

    etat.objets.forEach(function (objet) {
      if (!surCetteSurface(objet)) { return; }
      var produit = PRODUITS[objet.produit];
      if (!produit) { return; }
      var finition = finitionDe(produit, objet.finition);

      var el = document.createElement('div');
      // Un objet de plafond est rond (un spot) ; un appareillage mural est
      // une plaque. C'est le support qui le dit — la vue n'envoie pas la
      // catégorie au navigateur, elle ne s'en sert que pour le chiffrage.
      el.className = 'p3d-objet'
        + (produit.support === 'plafond' ? ' p3d-objet-rond' : '');
      el.style.setProperty('--plaque', finition.plaque);
      el.style.setProperty('--mecanisme', finition.mecanisme);

      // L'IMAGE DU CATALOGUE PASSE DEVANT LE DESSIN. C'est la seule chose
      // qui distingue un va-et-vient d'un variateur : deux plaques de
      // 80 mm de la même finition, que le dessin rend identiques.
      // Le dessin reste pour les références sans photo — un catalogue ne
      // peut pas être invisible tant que toutes les images ne sont pas là.
      if (finition.image) {
        el.classList.add('p3d-objet-photo');
        var photo = document.createElement('img');
        photo.src = finition.image;
        photo.alt = '';
        photo.loading = 'lazy';
        photo.draggable = false;
        el.appendChild(photo);
      }
      // L'ÉCHELLE RÉELLE : la part de la face qu'occupe l'objet est le
      // rapport des millimètres, pas une taille choisie à l'œil.
      el.style.width = (produit.largeur_mm / dim.l * 100) + '%';
      el.style.height = (produit.hauteur_mm / dim.h * 100) + '%';
      el.style.left = objet.x + '%';
      el.style.bottom = objet.y + '%';
      el.title = produit.nom + ' — ' + finition.nom;

      var retirer = document.createElement('button');
      retirer.type = 'button';
      retirer.className = 'p3d-objet-retirer';
      retirer.innerHTML = '&times;';
      retirer.setAttribute('aria-label', 'Retirer ' + produit.nom);
      retirer.addEventListener('click', function (ev) {
        ev.stopPropagation();
        retirerUn(objet.cle);
      });
      el.appendChild(retirer);
      face.appendChild(el);
    });
  }

  function retirerUn(cle) {
    etat.objets = etat.objets.filter(function (o) { return o.cle !== cle; });
    redessinerLesObjets();
    rafraichirLeRecap();
  }

  /* ── Ajouter ou retirer un poste sans retourner sur le mur ─────────── */
  /* POURQUOI CES DEUX BOUTONS. Compter des prises, c'est « encore une,
   * encore une » — pas viser un point précis sur une photo. Le « + »
   * repose le même produit dans la même finition, décalé d'une largeur et
   * demie pour qu'il ne se superpose pas au précédent ; `borner` ramène le
   * doublon dans le mur quand on arrive au bord. */
  function ajouterUn(lot) {
    var modele = lot.objets[lot.objets.length - 1];
    var dim = dimensionsDeLaFace();
    var pas = (lot.produit.largeur_mm / dim.l) * 150;
    compteur += 1;
    var pose = borner(modele.x + pas, modele.y, lot.produit);
    // Au bord, le décalage est annulé : on redescend alors d'une hauteur
    // et demie plutôt que d'empiler deux objets au même endroit.
    if (Math.abs(pose.x - modele.x) < 0.3) {
      pose = borner(modele.x - pas, modele.y, lot.produit);
    }
    etat.objets.push({
      cle: 'o' + compteur,
      produit: modele.produit,
      finition: modele.finition,
      piece: modele.piece,
      surface: modele.surface,
      mur: modele.mur,
      x: pose.x,
      y: pose.y
    });
    redessinerLesObjets();
    rafraichirLeRecap();
  }

  function boutonDePas(signe, titre, auClic) {
    var b = document.createElement('button');
    b.type = 'button';
    b.className = 'p3d-pas';
    b.textContent = signe;
    b.title = titre;
    b.setAttribute('aria-label', titre);
    b.addEventListener('click', auClic);
    return b;
  }

  /* ── Regrouper : le récapitulatif et la vue détaillée en vivent ─────── */
  function groupes() {
    var par = {};
    var ordre = [];
    etat.objets.forEach(function (objet) {
      var produit = PRODUITS[objet.produit];
      if (!produit) { return; }
      var cle = objet.produit + ':' + objet.finition;
      if (!par[cle]) {
        par[cle] = { cle: cle, produit: produit,
                     finition: finitionDe(produit, objet.finition),
                     objets: [] };
        ordre.push(cle);
      }
      par[cle].objets.push(objet);
    });
    return ordre.map(function (k) { return par[k]; });
  }

  function prixDuGroupe(g) {
    return (g.produit.prix_ht + g.finition.supplement_ht) * g.objets.length;
  }

  /* ── Le récapitulatif ───────────────────────────────────────────────── */
  function rafraichirLeRecap() {
    var lots = groupes();
    var total = 0;

    listeRecap.innerHTML = '';
    lots.forEach(function (g) {
      total += prixDuGroupe(g);
      var li = document.createElement('li');
      li.className = 'p3d-ligne';
      li.style.setProperty('--plaque', g.finition.plaque);
      li.innerHTML =
        '<span class="p3d-ligne-puce"></span>' +
        '<span class="p3d-ligne-texte">' +
          '<span class="p3d-ligne-nom"></span>' +
          '<span class="p3d-ligne-sous"></span>' +
        '</span>' +
        '<span class="p3d-compteur">' +
          '<span class="p3d-ligne-qte"></span>' +
        '</span>';
      // textContent et non innerHTML : le nom vient du catalogue, donc de
      // l'exploitant, mais rien ne justifie de lui laisser poser du HTML
      // dans une page publique.
      li.querySelector('.p3d-ligne-nom').textContent = g.produit.nom;
      li.querySelector('.p3d-ligne-sous').textContent = g.finition.nom;
      li.querySelector('.p3d-ligne-qte').textContent = g.objets.length;

      var lot = g;
      var compteurLigne = li.querySelector('.p3d-compteur');
      compteurLigne.insertBefore(
        boutonDePas('\u2212', 'Retirer un ' + g.produit.nom, function () {
          retirerUn(lot.objets[lot.objets.length - 1].cle);
        }),
        compteurLigne.firstChild);
      compteurLigne.appendChild(
        boutonDePas('+', 'Ajouter un ' + g.produit.nom, function () {
          ajouterUn(lot);
        }));

      listeRecap.appendChild(li);
    });

    listeVide.hidden = lots.length > 0;
    totalAffiche.textContent =
      total.toLocaleString('fr-FR', { maximumFractionDigits: 0 }) + ' €';
    boutonEnvoyer.disabled = etat.objets.length === 0;

    if (eclate && !eclate.hidden) { rafraichirLEclate(); }
  }

  /* ── La vue éclatée ────────────────────────────────────────────────── */
  /* LES CINQ PIÈCES D'UN APPAREILLAGE, écartées dans l'axe. C'est le
   * dessin d'une notice de pose, et il répond à la question que le
   * visiteur se pose vraiment : « qu'est-ce que j'achète, au juste ».
   *
   * LE SUJET EST LE MATÉRIEL SÉLECTIONNÉ, et à défaut le premier posé.
   * Afficher une vue éclatée vide alors qu'une installation existe déjà
   * aurait eu l'air d'une panne.
   */
  var COUCHES = [
    { classe: 'p3d-couche-boite',     z: 0,   nom: 'Boîte d\u2019encastrement' },
    { classe: 'p3d-couche-griffe',    z: 62,  nom: 'Support et griffes' },
    { classe: 'p3d-couche-mecanisme', z: 124, nom: 'Mécanisme' },
    { classe: 'p3d-couche-cadre',     z: 192, nom: 'Cadre' },
    { classe: 'p3d-couche-face',      z: 252, nom: 'Enjoliveur' }
  ];

  function sujetDeLEclate() {
    if (etat.produit) {
      return { produit: etat.produit, finition: etat.finition };
    }
    var lots = groupes();
    return lots.length ? { produit: lots[0].produit, finition: lots[0].finition }
                       : null;
  }

  function rafraichirLEclate() {
    var sujet = sujetDeLEclate();
    eclateScene.innerHTML = '';
    eclatePied.innerHTML = '';
    eclateVide.hidden = !!sujet;
    if (!sujet) { return; }

    var produit = sujet.produit;
    var finition = sujet.finition || produit.finitions[0];
    var rond = (produit.support === 'plafond');

    var montage = document.createElement('div');
    montage.className = 'p3d-montage';
    montage.style.setProperty('--plaque', finition.plaque);
    montage.style.setProperty('--mecanisme', finition.mecanisme);

    COUCHES.forEach(function (c, rang) {
      var couche = document.createElement('div');
      couche.className = 'p3d-couche ' + c.classe + (rond ? ' rond' : '');
      couche.style.setProperty('--z', c.z + 'px');
      // Le rang sert à l'étiquette, qui descend d'un cran par couche.
      couche.style.setProperty('--i', COUCHES.length - 1 - rang);
      // LA DERNIÈRE COUCHE EST CE QU'ON VOIT UNE FOIS POSÉ : c'est donc
      // elle, et elle seule, qui porte la photographie. Les quatre autres
      // sont ce qui disparaît dans le mur, et aucune photo de catalogue ne
      // les montre.
      if (rang === COUCHES.length - 1 && finition.image) {
        couche.classList.add('p3d-couche-photo');
        var vignette = document.createElement('img');
        vignette.src = finition.image; vignette.alt = '';
        couche.appendChild(vignette);
      }
      var nom = document.createElement('span');
      nom.className = 'p3d-couche-nom';
      nom.textContent = c.nom;
      couche.appendChild(nom);
      montage.appendChild(couche);
    });
    eclateScene.appendChild(montage);

    // Le pied : ce qu'on regarde, dans quelle finition, et à quel prix.
    var texte = document.createElement('div');
    var titre = document.createElement('div');
    titre.className = 'p3d-eclate-titre';
    titre.textContent = produit.nom;
    var sous = document.createElement('div');
    sous.className = 'p3d-eclate-sous';
    sous.textContent = (produit.marque ? produit.marque + ' · ' : '')
      + finition.nom + ' · '
      + produit.largeur_mm + '×' + produit.hauteur_mm + ' mm';
    texte.appendChild(titre); texte.appendChild(sous);
    eclatePied.appendChild(texte);

    // LES FINITIONS SE CHANGENT ICI, parce que c'est ici qu'on les voit.
    // Le changement suit le matériel sélectionné ET tous ses exemplaires
    // déjà posés : poser douze prises puis devoir en changer douze une à
    // une serait la raison pour laquelle personne n'essaierait autre chose.
    var choix = document.createElement('div');
    choix.className = 'p3d-pastilles';
    produit.finitions.forEach(function (f) {
      choix.appendChild(pastilleDeFinition(f, finition.id, function () {
        if (etat.produit && etat.produit.id === produit.id) { etat.finition = f; }
        etat.objets.forEach(function (o) {
          if (o.produit === produit.id && o.finition === finition.id) {
            o.finition = f.id;
          }
        });
        peindreLesVignettes();
        redessinerLesObjets();
        rafraichirLeRecap();
        rafraichirLEclate();
      }));
    });
    eclatePied.appendChild(choix);

    var prix = document.createElement('span');
    prix.className = 'p3d-eclate-prix';
    prix.textContent = (produit.prix_ht + finition.supplement_ht)
      .toLocaleString('fr-FR', { maximumFractionDigits: 0 }) + ' €';
    eclatePied.appendChild(prix);
  }

  /* ── Les vignettes du catalogue ─────────────────────────────────────── */
  /* Elles sont peintes par le script et non par le gabarit : la finition
   * d'un matériel change en cours de route, et une vignette figée au
   * rendu afficherait alors une couleur que plus rien ne porte. */
  function peindreLesVignettes() {
    document.querySelectorAll('[data-vignette]').forEach(function (vue) {
      var produit = PRODUITS[vue.dataset.vignette];
      if (!produit || !produit.finitions.length) { return; }
      var posee = etat.objets.filter(function (o) {
        return String(o.produit) === String(produit.id);
      })[0];
      var finition = posee ? finitionDe(produit, posee.finition)
        : (produit.finitions.filter(function (f) { return f.defaut; })[0]
           || produit.finitions[0]);
      vue.style.setProperty('--plaque', finition.plaque);
      vue.style.setProperty('--mecanisme', finition.mecanisme);
      vue.classList.toggle('rond', produit.support === 'plafond');

      // La tuile montre la MÊME image que le mur, donc ce que le visiteur
      // prend est ce qu'il verra apparaître. Une vignette dessinée à côté
      // d'un mur photographié donnait deux objets différents pour une
      // seule référence.
      var ancienne = vue.querySelector('img');
      if (finition.image) {
        vue.classList.add('p3d-tuile-photo');
        if (ancienne) {
          if (ancienne.getAttribute('src') !== finition.image) {
            ancienne.src = finition.image;
          }
        } else {
          var img = document.createElement('img');
          img.src = finition.image; img.alt = ''; img.loading = 'lazy';
          vue.appendChild(img);
        }
      } else {
        vue.classList.remove('p3d-tuile-photo');
        if (ancienne) { ancienne.remove(); }
      }
    });
  }

  function montrerLaVue(nom) {
    var surLeMur = (nom === 'mur');
    scene.hidden = !surLeMur;
    eclate.hidden = surLeMur;
    vueMur.classList.toggle('actif', surLeMur);
    vueDetail.classList.toggle('actif', !surLeMur);
    if (surLeMur) { appliquerLaSurface(); } else { rafraichirLEclate(); }
  }

  vueMur.addEventListener('click', function () { montrerLaVue('mur'); });
  vueDetail.addEventListener('click', function () { montrerLaVue('eclate'); });

  /* ── Replier le catalogue ───────────────────────────────────────────── */
  /* Le panneau couvre le haut gauche du mur. Translucide, il laisse voir
   * ce qu'il recouvre — mais pas assez pour y poser une prise. Le replier
   * dégage la surface sans quitter la page. */
  if (boutonReplier) {
    boutonReplier.addEventListener('click', function () {
      var replie = catalogue.classList.toggle('replie');
      boutonReplier.setAttribute('aria-expanded', replie ? 'false' : 'true');
      boutonReplier.querySelector('i').className =
        replie ? 'bi bi-chevron-down' : 'bi bi-chevron-up';
    });
  }

  /* ── Changer de pièce ou de surface ─────────────────────────────────── */
  function lireLaSurfaceChoisie() {
    var morceaux = (selecteurSurface.value || 'mur:nord').split(':');
    etat.surface = morceaux[0];
    etat.mur = morceaux[1] || '';
  }

  if (selecteurPiece) {
    selecteurPiece.addEventListener('change', function () {
      etat.piece = selecteurPiece.value;
      appliquerLaSurface();
      rafraichirLeRecap();
    });
  }
  if (selecteurSurface) {
    selecteurSurface.addEventListener('change', function () {
      lireLaSurfaceChoisie();
      appliquerLaSurface();
    });
  }

  // La scène se redimensionne avec la fenêtre, donc l'échelle aussi : sans
  // cela, réduire la fenêtre laissait le pan déborder de son cadre.
  if (window.ResizeObserver) {
    new ResizeObserver(function () {
      if (!scene.hidden) { appliquerLaSurface(); }
    }).observe(scene);
  }

  /* ── Erreurs ────────────────────────────────────────────────────────── */
  function signaler(message) {
    zoneErreur.textContent = message;
    zoneErreur.hidden = false;
  }
  function effacerErreur() { zoneErreur.hidden = true; }

  /* ── Partir au devis ────────────────────────────────────────────────── */
  function jeton() {
    var champ = document.querySelector('[name=csrfmiddlewaretoken]');
    if (champ) { return champ.value; }
    var trouve = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
    return trouve ? decodeURIComponent(trouve[1]) : '';
  }

  boutonEnvoyer.addEventListener('click', function () {
    if (!etat.objets.length) { return; }
    boutonEnvoyer.disabled = true;
    effacerErreur();

    var commentaire = document.getElementById('p3dCommentaire');
    fetch(racine.dataset.urlDevis, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': jeton() },
      credentials: 'same-origin',
      body: JSON.stringify({
        gamme: selecteurGamme ? selecteurGamme.value : 'standard',
        commentaire: commentaire ? commentaire.value : '',
        objets: etat.objets.map(function (o) {
          return {
            produit: o.produit, finition: o.finition, piece: o.piece,
            surface: o.surface, x_pct: o.x, y_pct: o.y
          };
        })
      })
    }).then(function (reponse) {
      return reponse.json().then(function (corps) {
        return { ok: reponse.ok, corps: corps };
      });
    }).then(function (resultat) {
      if (resultat.ok && resultat.corps.ok) {
        window.location.href = resultat.corps.suite;
        return;
      }
      signaler(resultat.corps.erreur || 'Envoi impossible. Réessayez.');
      boutonEnvoyer.disabled = false;
    }).catch(function () {
      signaler('Connexion interrompue. Votre plan est toujours à l\u2019écran.');
      boutonEnvoyer.disabled = false;
    });
  });

  /* ── Démarrage ──────────────────────────────────────────────────────── */
  if (selecteurSurface) { lireLaSurfaceChoisie(); }
  appliquerLaSurface();
  peindreLesVignettes();
  rafraichirLeRecap();
})();
