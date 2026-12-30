/* ═══════════════════════════════════════════════════════════════════════════
 * Plan 3D — poser du matériel sur un pan de mur.
 * ═══════════════════════════════════════════════════════════════════════════
 *
 * ON TRAVAILLE UNE SURFACE À LA FOIS. La première version dessinait la
 * pièce entière : deux murs sur quatre étaient vus de biais, et une plaque
 * de 80 mm y devenait un trait. Or la finition est exactement ce que le
 * visiteur est venu regarder. Le pan est donc presque de face, et le
 * sélecteur de surface remplace la rotation.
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
  var plinthe = document.getElementById('p3dPlinthe');
  var cote = document.getElementById('p3dCote');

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
    objets: [],        // {cle, produit, finition, piece, surface, mur, x, y}
    rx: 2,
    ry: -11
  };
  var compteur = 0;

  /* ── Quelle face, et de quelle taille ───────────────────────────────── */
  function dimensionsDeLaFace() {
    var d = PIECES[etat.piece];
    if (!d) { return { l: 5000, h: 2500 }; }
    if (etat.surface === 'mur') {
      // LES MURS LATÉRAUX FONT LA PROFONDEUR DE LARGE, pas la largeur.
      // Les confondre donnait une salle de bain aussi large que longue.
      var lateral = (etat.mur === 'est' || etat.mur === 'ouest');
      return { l: lateral ? d.profondeur_mm : d.largeur_mm, h: d.hauteur_mm };
    }
    // Le plafond et le sol se regardent à plat : largeur × profondeur.
    return { l: d.largeur_mm, h: d.profondeur_mm };
  }

  var mesure = null;

  function appliquerLaSurface() {
    var dim = dimensionsDeLaFace();
    racine.style.setProperty('--p3d-face-l', dim.l);
    racine.style.setProperty('--p3d-face-h', dim.h);

    // L'ÉCHELLE S'ADAPTE À LA SURFACE. Fixe, un mur de garage de 6 m
    // débordait de la scène pendant qu'une salle de bain y flottait.
    var cadre = scene.getBoundingClientRect();
    var placeL = Math.max(320, (cadre.width || 900) - 190);
    var placeH = Math.max(200, (cadre.height || 520) - 150);
    var echelle = Math.min(placeL / dim.l, placeH / dim.h);
    racine.style.setProperty('--p3d-echelle', echelle.toFixed(5));

    face.dataset.surface = etat.surface;
    face.dataset.mur = (etat.surface === 'mur') ? etat.mur : '';
    face.classList.toggle('p3d-est-plafond', etat.surface === 'plafond');
    face.classList.toggle('p3d-est-sol', etat.surface === 'sol');

    // Plinthe et retour de mur n'ont de sens que sur un MUR : au plafond
    // ils raconteraient une géométrie qui n'existe pas.
    var surUnMur = (etat.surface === 'mur');
    if (plinthe) { plinthe.hidden = !surUnMur; }
    if (cote) { cote.hidden = !surUnMur; }

    if (!mesure) {
      mesure = document.createElement('p');
      mesure.className = 'p3d-mesure';
      scene.appendChild(mesure);
    }
    mesure.textContent = (dim.l / 1000).toFixed(2).replace('.', ',') + ' m × '
                       + (dim.h / 1000).toFixed(2).replace('.', ',') + ' m';

    redessinerLesObjets();
  }

  function appliquerLInclinaison(sansTransition) {
    panneau.classList.toggle('p3d-sans-transition', !!sansTransition);
    racine.style.setProperty('--p3d-rx', etat.rx + 'deg');
    racine.style.setProperty('--p3d-ry', etat.ry + 'deg');
  }

  /* ── Incliner un peu, jamais basculer ───────────────────────────────── */
  var glisse = null;

  scene.addEventListener('pointerdown', function (ev) {
    if (ev.target.closest('.p3d-objet')) { return; }
    glisse = { x: ev.clientX, y: ev.clientY, rx: etat.rx, ry: etat.ry,
               bouge: false };
    scene.classList.add('p3d-glisse');
    scene.setPointerCapture(ev.pointerId);
  });

  scene.addEventListener('pointermove', function (ev) {
    if (!glisse) { return; }
    var dx = ev.clientX - glisse.x;
    var dy = ev.clientY - glisse.y;
    if (Math.abs(dx) + Math.abs(dy) > 4) { glisse.bouge = true; }
    // ON BORNE SERRÉ. Au-delà d'une vingtaine de degrés une plaque carrée
    // devient un losange : le visiteur ne peut plus juger la finition,
    // qui est la seule raison d'être de cet écran.
    etat.ry = Math.max(-26, Math.min(26, glisse.ry + dx * 0.16));
    etat.rx = Math.max(-14, Math.min(14, glisse.rx + dy * 0.12));
    appliquerLInclinaison(true);
  });

  function finDeGlisse(ev) {
    if (!glisse) { return; }
    if (glisse.bouge && astuce) { astuce.classList.add('p3d-efface'); }
    glisse = null;
    scene.classList.remove('p3d-glisse');
    if (ev && ev.pointerId !== undefined) {
      try { scene.releasePointerCapture(ev.pointerId); } catch (e) { /* relâché */ }
    }
  }
  scene.addEventListener('pointerup', finDeGlisse);
  scene.addEventListener('pointercancel', finDeGlisse);
  scene.addEventListener('pointerleave', finDeGlisse);

  scene.addEventListener('keydown', function (ev) {
    var pas = ev.shiftKey ? 8 : 3;
    if (ev.key === 'ArrowLeft') { etat.ry = Math.max(-26, etat.ry - pas); }
    else if (ev.key === 'ArrowRight') { etat.ry = Math.min(26, etat.ry + pas); }
    else if (ev.key === 'ArrowUp') { etat.rx = Math.min(14, etat.rx + pas); }
    else if (ev.key === 'ArrowDown') { etat.rx = Math.max(-14, etat.rx - pas); }
    else { return; }
    ev.preventDefault();
    appliquerLInclinaison(false);
  });

  /* ── La couleur du mur ──────────────────────────────────────────────── */
  function poserLaTeinte(couleur, pastille) {
    racine.style.setProperty('--p3d-mur-couleur', couleur);
    if (teintes) {
      teintes.querySelectorAll('.p3d-teinte').forEach(function (b) {
        b.classList.toggle('actif', b === pastille);
      });
    }
    if (teinteLibre && pastille !== teinteLibre) { teinteLibre.value = couleur; }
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
    var ou = { mur: 'un mur', plafond: 'le plafond', sol: 'le sol',
               exterieur: 'un mur' }[produit.support] || 'un mur';
    return 'Finition ' + finition.nom + ' — cliquez sur ' + ou + ' pour poser.';
  }

  document.querySelectorAll('.p3d-article').forEach(function (bouton) {
    bouton.addEventListener('click', function () {
      choisirLeProduit(bouton.dataset.produit);
      // SI LA SURFACE NE CONVIENT PAS, ON Y VA. Choisir un spot puis
      // s'entendre dire « ça se pose au plafond » sans y être emmené
      // laissait le visiteur chercher le bon réglage dans la barre.
      allerSurLaSurfaceDe(PRODUITS[bouton.dataset.produit]);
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
        '<span class="p3d-ligne-qte"></span>';
      // textContent et non innerHTML : le nom vient du catalogue, donc de
      // l'exploitant, mais rien ne justifie de lui laisser poser du HTML
      // dans une page publique.
      li.querySelector('.p3d-ligne-nom').textContent = g.produit.nom;
      li.querySelector('.p3d-ligne-sous').textContent = g.finition.nom;
      li.querySelector('.p3d-ligne-qte').textContent = '×' + g.objets.length;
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
  appliquerLInclinaison(true);
  peindreLesVignettes();
  rafraichirLeRecap();
})();
