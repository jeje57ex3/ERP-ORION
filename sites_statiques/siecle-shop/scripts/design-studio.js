(() => {
  'use strict';

  const STORE_KEY = 'scl-design-studio-projects-v1';
  const DRAFT_KEY = 'scl-design-studio-current-v1';
  const SUBMISSIONS_KEY = 'scl-community-design-submissions-v1';
  const $ = (root, id) => root.querySelector(`#${id}`);
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const colors = {
    black:'#171717', charcoal:'#343434', grey:'#777777', silver:'#BFC2C4', white:'#E9E8E4',
    red:'#783A3D', blue:'#344C64', olive:'#515545', beige:'#B6A991'
  };
  const presets = [
    ['hoodie','Hoodie'], ['tshirt','T-shirt'], ['jacket','Veste'], ['sweatshirt','Sweatshirt'],
    ['trousers','Pantalon'], ['shorts','Short'], ['skirt','Jupe'], ['bag','Sac'],
    ['cap','Casquette'], ['sneaker','Sneaker'], ['concept','Concept libre']
  ];
  const defaultState = () => ({
    id: `draft-${Date.now()}`, name:'Ma création SIÈCLE', garment:'hoodie', material:'cotton',
    creationMode:'custom', mode:'zone', zoom:1, activeZone:'body', tool:'select', globalColor:'#202020',
    zoneColors:{ body:'#202020', sleeves:'#202020', hood:'#202020', cuffs:'#202020', pocket:'#202020', collar:'#202020', legs:'#202020', waistband:'#202020', strap:'#202020', sole:'#202020', upper:'#202020', details:'#BFC2C4' },
    graphics:[], strokes:[], selectedGraphic:null, yaw:-0.32, pitch:0.03,
    title:'', description:'', creatorName:'', projectSavedAt:null
  });

  function readJSON(key, fallback) { try { const raw = localStorage.getItem(key); return raw ? JSON.parse(raw) : fallback; } catch { return fallback; } }
  function writeJSON(key, value) { try { localStorage.setItem(key, JSON.stringify(value)); return true; } catch { return false; } }

  function communityPage(host) {
    host.innerHTML = `
      <section class="community-landing">
        <div class="community-hero">
          <div class="community-hero-copy">
            <span class="eyebrow">SIÈCLE · COMMUNITY DESIGN</span>
            <h1 class="chrome-text">ET SI TON DESSIN<br>DEVENAIT LE<br>PROCHAIN SIÈCLE ?</h1>
            <p>Une idée peut devenir une pièce. Propose ton vêtement, imagine librement et participe aux prochains Community Drops.</p>
            <div class="community-hero-actions"><a class="button dark" href="#design-studio">Entrer dans le Design Studio ↗</a><a class="quiet-link" href="#community-design-process">Comprendre le programme ↓</a></div>
          </div>
          <div class="community-hero-visual"><div class="sketch-frame"><span>STUDIO Nº 001</span><div class="sketch-garment" aria-hidden="true"><svg viewBox="0 0 360 420"><path d="M128 65 84 87 36 145l42 35 27-32-3 190h156l-3-190 27 32 42-35-48-58-44-22-35 25h-34z" fill="none" stroke="currentColor" stroke-width="2.2"/><path d="M128 65c2 48 102 48 104 0M150 91l30 39 30-39M180 130v207M111 214h138M112 230h136" fill="none" stroke="currentColor" stroke-width="1.3" stroke-dasharray="5 5"/><path d="M84 88 115 176M276 88l-31 88M105 338h150" fill="none" stroke="currentColor" stroke-width="1.4"/></svg></div><b>YOUR IDEA.<br>YOUR CREATION.</b><small>FORME · MATIÈRE · MOUVEMENT</small></div>
        </div>
        <div class="community-entry-grid">
          <a class="community-entry-card" href="#design-studio"><span class="eyebrow">01 / CUSTOM STUDIO</span><h2>Partir d'un vêtement.</h2><p>Choisis une base 3D et personnalise ses zones, ses couleurs, ses matières et ses graphismes.</p><span class="entry-arrow">Ouvrir l'éditeur ↗</span></a>
          <a class="community-entry-card" href="#design-studio" data-studio-mode="free"><span class="eyebrow">02 / FREE DESIGN</span><h2>Partir de zéro.</h2><p>Utilise la toile de création libre, importe tes dessins ou imagine un concept qui n'existe pas encore.</p><span class="entry-arrow">Créer librement ↗</span></a>
        </div>
        <section class="community-process" id="community-design-process">
          <div class="process-heading"><span class="eyebrow">DE L'IDÉE AU DROP</span><h2>La création ne s'arrête pas au dessin.</h2><p>Les propositions retenues passent ensuite par une étude de faisabilité, un prototype et une éventuelle phase de précommandes.</p></div>
          <div class="process-steps"><article><span>01</span><h3>Imagine</h3><p>Crée avec notre éditeur ou envoie ton propre croquis.</p></article><article><span>02</span><h3>Propose</h3><p>Soumets ta création depuis ton espace créateur.</p></article><article><span>03</span><h3>Participe</h3><p>Les créations publiées peuvent être découvertes et soutenues par la communauté.</p></article><article><span>04</span><h3>Donne vie</h3><p>SIÈCLE étudie les créations sélectionnées pour de futurs drops.</p></article></div>
          <p class="community-note">La participation ne garantit pas une sélection ni une fabrication. Les droits, les modalités de collaboration et les éventuelles précommandes seront précisés dans un règlement avant l'ouverture officielle.</p>
        </section>
        <section class="community-calendar-cta">
          <div><span class="eyebrow">CALENDRIER ANNUEL · 2027</span><h2>Les dates à retenir.</h2><p>Les trois sessions Community Design et la grande finale sont réunies dans un calendrier unique, avec chaque ouverture et chaque clôture.</p></div>
          <a class="button dark" href="#events">Consulter le calendrier 2027 ↗</a>
        </section>
        <section class="community-bottom-cta"><span class="eyebrow">YOUR CREATIVITY LEAVES A MARK.</span><h2>Prêt à laisser ton empreinte ?</h2><a class="button" href="#design-studio">Commencer une création ↗</a></section>
      </section>`;
    host.querySelectorAll('[data-studio-mode="free"]').forEach(link => link.addEventListener('click', () => {
      try { sessionStorage.setItem('scl-studio-start-mode','free'); } catch {}
    }));
  }

  function editorPage(host) {
    host.innerHTML = `
      <section class="studio-page">
        <header class="studio-heading"><div><span class="eyebrow">SIÈCLE · COMMUNITY DESIGN</span><h1 class="chrome-text">DESIGN STUDIO.</h1><p>Imagine ta pièce en volume. Personnalise-la, dessine directement dessus et sauvegarde ton projet.</p></div><div class="studio-heading-meta"><span class="studio-live-dot"></span>ATELIER DE CRÉATION · BÊTA LOCALE</div></header>
        <div class="studio-demo-notice"><strong>Prototype de démonstration.</strong> Les projets et candidatures sont enregistrés uniquement dans ce navigateur. Ils ne sont pas encore transmis à SIÈCLE et l'aperçu 3D est un modèle volumétrique stylisé, pas une simulation textile de fabrication.</div>
        <div class="studio-workspace">
          <aside class="studio-tools-panel">
            <div class="studio-panel-heading"><span class="eyebrow">01 / CRÉATION</span><h2>Ton vêtement</h2></div>
            <label class="studio-field">Type de pièce<select id="studioGarment">${presets.map(([v,l])=>`<option value="${v}">${l}</option>`).join('')}</select></label>
            <div class="studio-mode-switch" role="group" aria-label="Mode de création"><button type="button" class="is-active" data-studio-mode="custom">Personnaliser</button><button type="button" data-studio-mode="free">Création libre</button></div>
            <div class="studio-divider"></div>
            <div class="studio-panel-heading"><span class="eyebrow">02 / MATIÈRE & COULEUR</span><h2>Apparence</h2></div>
            <label class="studio-field">Mode de personnalisation<select id="studioEditMode"><option value="zone">Zone par zone</option><option value="global">Vêtement entier</option></select></label>
            <label class="studio-field" id="studioZoneWrap">Zone à modifier<select id="studioZone"><option value="body">Corps principal</option><option value="sleeves">Manches</option><option value="hood">Capuche / col</option><option value="cuffs">Poignets / bord-côtes</option><option value="pocket">Poche</option><option value="legs">Jambes</option><option value="waistband">Ceinture / taille</option><option value="strap">Anses / sangles</option><option value="upper">Tige / dessus</option><option value="sole">Semelle</option><option value="details">Détails</option></select></label>
            <label class="studio-color-field">Couleur <input id="studioColor" type="color" value="#202020"></label>
            <label class="studio-field">Rendu matière<select id="studioMaterial"><option value="cotton">Coton épais</option><option value="fleece">Molleton</option><option value="denim">Denim</option><option value="leather">Cuir</option><option value="nylon">Nylon technique</option><option value="knit">Maille</option><option value="satin">Satin</option></select></label>
            <div class="studio-swatch-row" aria-label="Couleurs rapides">${Object.entries(colors).map(([name,value])=>`<button type="button" class="studio-swatch" data-swatch="${value}" style="--swatch:${value}" aria-label="Couleur ${name}"></button>`).join('')}</div>
            <div class="studio-divider"></div>
            <div class="studio-panel-heading"><span class="eyebrow">03 / GRAPHISME</span><h2>Personnalise</h2></div>
            <div class="studio-tool-grid"><button type="button" class="studio-tool-button is-active" data-tool="select"><span>↖</span>Sélection</button><button type="button" class="studio-tool-button" data-tool="brush"><span>✎</span>Dessiner</button><button type="button" class="studio-tool-button" data-tool="move"><span>⌖</span>Déplacer</button><button type="button" class="studio-tool-button" data-tool="erase"><span>⌫</span>Gomme</button></div>
            <label class="studio-field">Couleur du dessin<input id="studioInkColor" type="color" value="#D8D8D8"></label>
            <label class="studio-field">Épaisseur du trait<input id="studioBrushSize" type="range" min="1" max="22" value="5"></label>
            <div class="studio-text-entry"><label class="studio-field" for="studioText">Ajouter une inscription</label><input id="studioText" type="text" maxlength="24" placeholder="Ex. TIME LEAVES A MARK."><button type="button" class="button small" id="studioAddText">Ajouter le texte ↗</button></div>
            <label class="studio-upload-button">Importer un motif ou un logo<input id="studioUpload" type="file" accept="image/png,image/jpeg,image/webp"><span>Importer PNG / JPG / WebP · 2 Mo max.</span></label>
            <div class="studio-divider"></div>
            <div class="studio-panel-heading"><span class="eyebrow">04 / PROJET</span><h2>Mes créations</h2></div>
            <label class="studio-field">Nom du projet<input id="studioProjectName" type="text" maxlength="60" value="Ma création SIÈCLE"></label>
            <div class="studio-project-actions"><button type="button" class="button small" id="studioSave">Enregistrer</button><select id="studioProjectList" aria-label="Charger un projet"><option value="">Mes projets sauvegardés</option></select><button type="button" class="quiet-link" id="studioHistory">Restaurer la version précédente ↶</button><button type="button" class="quiet-link" id="studioNew">Nouveau projet +</button></div>
            <div class="studio-save-state" id="studioSaveState" aria-live="polite">Brouillon sauvegardé automatiquement sur cet appareil.</div>
          </aside>
          <section class="studio-stage-panel" aria-label="Aperçu 3D et outils de vue">
            <div class="studio-stage-top"><div><span class="eyebrow">3D GARMENT PREVIEW</span><strong id="studioStageTitle">HOODIE · VUE 3D</strong></div><div class="studio-stage-controls"><button type="button" id="studioResetView" title="Réinitialiser la vue">Réinitialiser</button><button type="button" id="studioTurn" title="Faire tourner le vêtement">360°</button><button type="button" id="studioExportPng">PNG</button><button type="button" id="studioExportProject">Projet</button></div></div>
            <div class="studio-canvas-wrap" id="studioCanvasWrap"><canvas id="studioCanvas" aria-label="Modèle de vêtement 3D manipulable à la souris ou au toucher"></canvas><div class="studio-canvas-hint" id="studioCanvasHint">Fais glisser pour tourner · Molette pour zoomer</div><div class="studio-canvas-badge">SCL · 3D STUDIO</div></div>
            <div class="studio-view-row"><button type="button" data-view="front" class="is-active">Avant</button><button type="button" data-view="back">Arrière</button><button type="button" data-view="left">Côté gauche</button><button type="button" data-view="right">Côté droit</button><button type="button" data-view="reset">Vue libre</button></div>
            <div class="studio-stage-bottom"><span id="studioAngleLabel">ANGLE · 000°</span><span id="studioMaterialLabel">COTON ÉPAIS · APERÇU</span><span id="studioModelLabel">MODÈLE VOLUMÉTRIQUE</span></div>
            <div class="studio-selected-graphic" id="studioGraphicControls" hidden><strong>Élément sélectionné</strong><label>Échelle <input id="studioGraphicScale" type="range" min="40" max="220" value="100"></label><label>Rotation <input id="studioGraphicRotation" type="range" min="-180" max="180" value="0"></label><button type="button" id="studioDeleteGraphic">Supprimer l'élément</button></div>
          </section>
          <aside class="studio-submit-panel">
            <span class="eyebrow">05 / SOUMISSION</span><h2>Ton idée mérite d'être vue.</h2><p>Quand ton concept est prêt, prépare ta candidature pour SIÈCLE Community Design.</p>
            <div class="studio-submit-checks"><span>✓ Projet enregistrable</span><span>✓ Aperçu et dessin</span><span>✓ Informations créateur</span></div>
            <button type="button" class="button dark studio-submit-trigger" id="studioSubmitOpen">Préparer ma candidature ↗</button>
            <div class="studio-submit-form" id="studioSubmitForm" hidden>
              <label class="studio-field">Pseudonyme public<input id="studioCreatorName" maxlength="40" placeholder="Ton nom de créateur"></label>
              <label class="studio-field">Titre de la création<input id="studioSubmissionTitle" maxlength="70" placeholder="Nom de ta pièce"></label>
              <label class="studio-field">Présente ton idée<textarea id="studioDescription" rows="4" maxlength="700" placeholder="L'inspiration, les détails, ce qui rend ta pièce unique..."></textarea></label>
              <label class="studio-field">Instagram ou TikTok (privé)<input id="studioSocial" maxlength="120" placeholder="@toncompte ou lien"></label>
              <label class="studio-consent"><input type="checkbox" id="studioRights"> Je confirme être l'auteur ou détenir les droits sur les éléments de cette création, et j'accepte que SIÈCLE examine ma proposition. Cette soumission de démonstration ne cède aucun droit de fabrication.</label>
              <button type="button" class="button" id="studioSubmit">Continuer avec mon SIÈCLE ID ↗</button>
              <p class="studio-form-status" id="studioSubmitStatus" role="status">Prototype local : aucune candidature n'est envoyée à SIÈCLE.</p>
            </div>
            <div class="studio-rights-note"><strong>Important</strong><p>La soumission réelle, les autorisations de publication, les droits d'exploitation et les conditions d'une éventuelle fabrication devront être encadrés par un règlement et un accord distincts.</p></div>
            <a class="studio-back-link" href="#community-design">← Retour à Community Design</a>
          </aside>
        </div>
        <div class="studio-bottom-note"><span>YOUR CREATIVITY LEAVES A MARK.</span><span>SIÈCLE DESIGN STUDIO · CONCEPT BÊTA</span></div>
      </section>`;

    const state = readJSON(DRAFT_KEY, defaultState()) || defaultState();
    if (!state.zoneColors) state.zoneColors = defaultState().zoneColors;
    if (!state.creationMode) state.creationMode = 'custom';
    if (!Number.isFinite(state.zoom)) state.zoom = 1;
    if (!Array.isArray(state.graphics)) state.graphics = [];
    if (!Array.isArray(state.strokes)) state.strokes = [];
    if (!state.yaw && state.yaw !== 0) state.yaw = -0.32;
    let canvas, ctx, raf = 0, drag = null, drawing = false, autoSaveTimer = 0, imageCache = new Map();
    const root = host;

    function setStatus(message, bad=false) { const el = $('studioSaveState', root); if (el) { el.textContent = message; el.classList.toggle('is-error', bad); } }
    function updateProjectList() {
      const select = $('studioProjectList', root); if (!select) return;
      const projects = readJSON(STORE_KEY, []);
      select.innerHTML = '<option value="">Mes projets sauvegardés</option>' + projects.map(p => `<option value="${esc(p.id)}">${esc(p.name || 'Projet sans titre')}</option>`).join('');
    }
    function saveDraft(showMessage=false) {
      const copy = JSON.parse(JSON.stringify(state)); copy.projectSavedAt = new Date().toISOString();
      const ok = writeJSON(DRAFT_KEY, copy);
      if (showMessage) setStatus(ok ? 'Projet enregistré sur cet appareil.' : 'Stockage local saturé : exporte ton projet avant de quitter.', !ok);
      else if (!ok) setStatus('Sauvegarde impossible : stockage local saturé.', true);
      return ok;
    }
    function saveProject() {
      state.name = $('studioProjectName', root)?.value.trim() || state.name || 'Ma création SIÈCLE';
      const projects = readJSON(STORE_KEY, []);
      const existing = projects.findIndex(p => p.id === state.id);
      const copy = JSON.parse(JSON.stringify(state)); copy.projectSavedAt = new Date().toISOString();
      const activeAccount = readJSON('scl-account', null);
      if (activeAccount?.email) copy.ownerEmail = String(activeAccount.email).toLowerCase();
      if (existing >= 0) {
        const previous = JSON.parse(JSON.stringify(projects[existing]));
        const versions = Array.isArray(previous.versions) ? previous.versions.slice() : [];
        delete previous.versions;
        versions.push(previous);
        copy.versions = versions.slice(-10);
        projects[existing] = copy;
      } else { copy.versions = []; projects.unshift(copy); }
      const ok = writeJSON(STORE_KEY, projects.slice(0,30)); saveDraft(false); updateProjectList();
      setStatus(ok ? `Projet enregistré · ${copy.versions?.length || 0} version(s) précédente(s) conservée(s).` : 'Impossible d’enregistrer : stockage local saturé.', !ok);
    }
    function autoSave() { clearTimeout(autoSaveTimer); autoSaveTimer = setTimeout(() => { saveDraft(false); }, 450); }
    function restoreProject(id) {
      const p = readJSON(STORE_KEY, []).find(x => x.id === id); if (!p) return;
      Object.keys(state).forEach(k => delete state[k]); Object.assign(state, p);
      if (!state.zoneColors) state.zoneColors = defaultState().zoneColors;
      if (!Array.isArray(state.graphics)) state.graphics=[]; if (!Array.isArray(state.strokes)) state.strokes=[];
      syncControls(); render(); setStatus('Projet chargé.');
    }
    function restorePreviousVersion() {
      const projects=readJSON(STORE_KEY,[]),record=projects.find(p=>p.id===state.id);
      if(!record||!Array.isArray(record.versions)||!record.versions.length){setStatus('Aucune version précédente enregistrée.',true);return;}
      const versions=record.versions.slice(),previous=versions.pop();
      Object.keys(state).forEach(k=>delete state[k]);Object.assign(state,previous);state.versions=versions;
      syncControls();render();saveDraft(false);setStatus('Version précédente restaurée dans le brouillon. Clique sur Enregistrer pour la conserver.');
    }
    function newProject() {
      const fresh = defaultState(); Object.keys(state).forEach(k=>delete state[k]); Object.assign(state,fresh);
      syncControls(); render(); saveDraft(false); setStatus('Nouveau projet prêt.');
    }
    function downloadBlob(blob, filename) { const url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download=filename;a.click();setTimeout(()=>URL.revokeObjectURL(url),1200); }
    function exportPng() { try { downloadBlob(dataURLBlob(canvas.toDataURL('image/png')), `${(state.name||'creation-siecle').toLowerCase().replace(/[^a-z0-9]+/g,'-')}.png`);setStatus('Aperçu PNG exporté.'); } catch { setStatus('Export PNG impossible sur ce navigateur.',true); } }
    function dataURLBlob(dataURL) { const parts=dataURL.split(','),mime=parts[0].match(/:(.*?);/)[1],binary=atob(parts[1]),bytes=new Uint8Array(binary.length);for(let i=0;i<binary.length;i++)bytes[i]=binary.charCodeAt(i);return new Blob([bytes],{type:mime}); }
    function exportProject() { const project=JSON.stringify({...state,exportedAt:new Date().toISOString()},null,2);downloadBlob(new Blob([project],{type:'application/json'}),`${(state.name||'creation-siecle').toLowerCase().replace(/[^a-z0-9]+/g,'-')}.json`);setStatus('Fichier projet JSON exporté.'); }
    function syncControls() {
      $('studioGarment',root).value = state.garment; $('studioEditMode',root).value = state.mode; $('studioZone',root).value = state.activeZone;
      $('studioColor',root).value = state.mode === 'global' ? state.globalColor : (state.zoneColors[state.activeZone] || state.globalColor);
      $('studioMaterial',root).value = state.material; $('studioProjectName',root).value = state.name;
      root.querySelectorAll('[data-studio-mode]').forEach(b=>b.classList.toggle('is-active',b.dataset.studioMode===state.creationMode));
      root.querySelectorAll('[data-tool]').forEach(b=>b.classList.toggle('is-active',b.dataset.tool===state.tool));
      $('studioZoneWrap',root).hidden = state.mode === 'global';
      $('studioStageTitle',root).textContent = `${(presets.find(p=>p[0]===state.garment)||['','CONCEPT'])[1] || 'CONCEPT'} · VUE 3D`;
      $('studioMaterialLabel',root).textContent = `${$('studioMaterial',root).selectedOptions[0].text.toUpperCase()} · APERÇU`;
      $('studioGraphicControls',root).hidden = state.selectedGraphic === null || !state.graphics[state.selectedGraphic];
      if (state.selectedGraphic !== null && state.graphics[state.selectedGraphic]) {
        $('studioGraphicScale',root).value = Math.round(state.graphics[state.selectedGraphic].scale*100);
        $('studioGraphicRotation',root).value = state.graphics[state.selectedGraphic].rotation || 0;
      }
      updateProjectList();
    }

    function polygonPart(name, zone, points, depth=.2, baseZ=0) { return {name, zone, points, depth, baseZ}; }
    function garmentParts(type) {
      const body = [[-.54,1.28],[-.72,1.0],[-.68,-.96],[-.55,-1.12],[.55,-1.12],[.68,-.96],[.72,1.0],[.54,1.28],[.28,1.38],[-.28,1.38]];
      const leftSleeve = [[-.55,1.22],[-.89,1.04],[-1.30,-.10],[-1.10,-.27],[-.53,.61]];
      const rightSleeve = leftSleeve.map(([x,y])=>[-x,y]).reverse();
      const shortSleeve = [[-.55,1.22],[-.92,1.05],[-1.05,.42],[-.78,.30],[-.48,.67]];
      const shortSleeveR = shortSleeve.map(([x,y])=>[-x,y]).reverse();
      const parts=[];
      if (['hoodie','jacket','sweatshirt','tshirt','concept'].includes(type)) {
        const withHood = type==='hoodie' || type==='concept';
        const sleeves = type==='tshirt' ? [shortSleeve,shortSleeveR] : [leftSleeve,rightSleeve];
        if (withHood) parts.push(polygonPart('Capuche','hood',[[-.34,1.28],[-.45,1.54],[-.27,1.86],[.27,1.86],[.45,1.54],[.34,1.28]],.27,-.01));
        parts.push(polygonPart('Manche gauche','sleeves',sleeves[0],.22));
        parts.push(polygonPart('Manche droite','sleeves',sleeves[1],.22));
        parts.push(polygonPart('Corps','body',body,.26));
        if (withHood) parts.push(polygonPart('Poche kangourou','pocket',[[-.39,-.18],[-.32,-.57],[.32,-.57],[.39,-.18]],.025,.145));
        if (type==='jacket') parts.push(polygonPart('Col','collar',[[-.32,1.28],[-.2,1.43],[.2,1.43],[.32,1.28],[.18,1.12],[-.18,1.12]],.04,.17));
        if (type==='tshirt') parts.push(polygonPart('Col','collar',[[-.25,1.36],[-.17,1.44],[.17,1.44],[.25,1.36],[.16,1.25],[-.16,1.25]],.035,.16));
        parts.push(polygonPart('Poignet gauche','cuffs',[[-1.30,-.10],[-1.10,-.27],[-1.05,-.12],[-1.24,.03]],.035,.01));
        parts.push(polygonPart('Poignet droit','cuffs',[[1.30,-.10],[1.10,-.27],[1.05,-.12],[1.24,.03]],.035,.01));
      } else if (['trousers','shorts'].includes(type)) {
        parts.push(polygonPart('Jambe gauche','legs',[[-.48,.86],[-.06,.82],[-.13,-1.78],[-.62,-1.78],[-.65,-.10]],.22));
        parts.push(polygonPart('Jambe droite','legs',[[.06,.82],[.48,.86],[.65,-.10],[.62,-1.78],[.13,-1.78]],.22));
        parts.push(polygonPart('Taille','waistband',[[-.49,.88],[-.49,.62],[.49,.62],[.49,.88]],.24,.02));
        if (type==='shorts') {
          parts[0].points=[[-.48,.86],[-.06,.82],[-.10,-.25],[-.62,-.25],[-.65,-.10]];
          parts[1].points=[[.06,.82],[.48,.86],[.65,-.10],[.62,-.25],[.10,-.25]];
        }
      } else if (type==='skirt') {
        parts.push(polygonPart('Jupe','body',[[-.43,.88],[.43,.88],[.72,-1.30],[-.72,-1.30]],.22));
        parts.push(polygonPart('Taille','waistband',[[-.43,.93],[-.43,.68],[.43,.68],[.43,.93]],.24,.02));
      } else if (type==='bag') {
        parts.push(polygonPart('Corps du sac','body',[[-.76,.75],[-.68,-.92],[.68,-.92],[.76,.75]],.45));
        parts.push(polygonPart('Anse','strap',[[-.42,.75],[-.38,1.32],[-.21,1.58],[.21,1.58],[.38,1.32],[.42,.75],[.23,.75],[.22,1.25],[.12,1.38],[-.12,1.38],[-.22,1.25],[-.23,.75]],.16,-.02));
      } else if (type==='cap') {
        parts.push(polygonPart('Calotte','body',[[-.68,.22],[-.54,.70],[-.24,.92],[.24,.92],[.54,.70],[.68,.22],[.42,-.02],[-.42,-.02]],.34));
        parts.push(polygonPart('Visière','details',[[-.42,-.02],[.42,-.02],[.88,-.25],[.58,-.40],[-.58,-.40],[-.88,-.25]],.15,.03));
      } else if (type==='sneaker') {
        parts.push(polygonPart('Tige','upper',[[-1.05,-.30],[-.86,.10],[-.25,.25],[.28,.10],[.72,-.05],[1.02,-.26],[.94,-.52],[-.92,-.52]],.38));
        parts.push(polygonPart('Semelle','sole',[[-1.05,-.50],[.96,-.50],[1.06,-.70],[-.94,-.70]],.42,.02));
      }
      return parts;
    }
    function transformPoint(p) {
      const cy=Math.cos(state.yaw), sy=Math.sin(state.yaw), cx=Math.cos(state.pitch), sx=Math.sin(state.pitch);
      const x=p[0], y=p[1], z=p[2];
      const xr=x*cy + z*sy, zr=-x*sy + z*cy;
      const yr=y*cx - zr*sx, zf=y*sx + zr*cx;
      return [xr,yr,zf];
    }
    function projectPoint(p) {
      const t=transformPoint(p), distance=6.2, perspective=distance/(distance-t[2]);
      const scale=Math.min(canvas.width,canvas.height)*.30*(state.zoom||1);
      return {x:canvas.width*.5 + t[0]*scale*perspective, y:canvas.height*.50 - (t[1]-.1)*scale*perspective, z:t[2], scale:perspective};
    }
    function currentColor(zone) { return state.zoneColors[zone] || state.globalColor || '#202020'; }
    function shade(hex, amount) {
      const v=hex.replace('#',''); const n=parseInt(v.length===3?v.split('').map(x=>x+x).join(''):v,16);
      let r=(n>>16)+amount,g=((n>>8)&255)+amount,b=(n&255)+amount;
      r=Math.max(0,Math.min(255,r));g=Math.max(0,Math.min(255,g));b=Math.max(0,Math.min(255,b));
      return `rgb(${r},${g},${b})`;
    }
    function render() {
      if (!canvas || !ctx) return;
      const w=canvas.width,h=canvas.height; ctx.clearRect(0,0,w,h);
      const bg=ctx.createLinearGradient(0,0,0,h);bg.addColorStop(0,'#1b1b1b');bg.addColorStop(1,'#0c0c0c');ctx.fillStyle=bg;ctx.fillRect(0,0,w,h);
      ctx.save();ctx.strokeStyle='rgba(255,255,255,.045)';ctx.lineWidth=1;
      for(let y=h*.78;y<h;y+=26){ctx.beginPath();ctx.moveTo(0,y);ctx.lineTo(w,y);ctx.stroke();}
      for(let x=w*.18;x<w;x+=44){ctx.beginPath();ctx.moveTo(w*.5,h*.62);ctx.lineTo(x,h);ctx.stroke();}ctx.restore();
      // soft studio spotlight
      const light=ctx.createRadialGradient(w*.48,h*.42,2,w*.48,h*.42,Math.min(w,h)*.48);light.addColorStop(0,'rgba(255,255,255,.10)');light.addColorStop(1,'rgba(255,255,255,0)');ctx.fillStyle=light;ctx.fillRect(0,0,w,h);
      const parts=garmentParts(state.garment), faces=[];
      parts.forEach(part=>{
        const zf=part.baseZ+part.depth/2, zb=part.baseZ-part.depth/2;
        const front=part.points.map(p=>projectPoint([p[0],p[1],zf]));
        const back=part.points.map(p=>projectPoint([p[0],p[1],zb]));
        const centerZ=front.reduce((s,p)=>s+p.z,0)/front.length;
        faces.push({points:front,zone:part.zone,depth:centerZ,kind:'front'});
        faces.push({points:back,zone:part.zone,depth:back.reduce((s,p)=>s+p.z,0)/back.length,kind:'back'});
        part.points.forEach((p,i)=>{const j=(i+1)%part.points.length;faces.push({points:[front[i],front[j],back[j],back[i]],zone:part.zone,depth:(front[i].z+front[j].z+back[j].z+back[i].z)/4,kind:'side'});});
      });
      faces.sort((a,b)=>a.depth-b.depth);
      faces.forEach(face=>{
        const pts=face.points; if (!pts.length) return;
        const zoneColor=currentColor(face.zone); const offset=face.kind==='front'?12:face.kind==='back'?-22:-8;
        const color=shade(zoneColor,offset);
        const minX=Math.min(...pts.map(p=>p.x)),maxX=Math.max(...pts.map(p=>p.x)),minY=Math.min(...pts.map(p=>p.y)),maxY=Math.max(...pts.map(p=>p.y));
        const grad=ctx.createLinearGradient(minX,minY,maxX,maxY);grad.addColorStop(0,shade(color,18));grad.addColorStop(.48,color);grad.addColorStop(1,shade(color,-19));
        ctx.beginPath();ctx.moveTo(pts[0].x,pts[0].y);pts.slice(1).forEach(p=>ctx.lineTo(p.x,p.y));ctx.closePath();ctx.fillStyle=grad;ctx.fill();ctx.strokeStyle='rgba(225,225,225,.25)';ctx.lineWidth=Math.max(1,canvas.width/900);ctx.stroke();
        if(face.kind==='front') drawMaterialTexture(face,zoneColor);
      });
      // Seam lines and construction details
      drawSeams(parts);
      drawGraphics();
      drawBrushStrokes();
      const deg=((Math.round(state.yaw*180/Math.PI)%360)+360)%360;
      const label=$('studioAngleLabel',root);if(label) label.textContent=`ANGLE · ${String(deg).padStart(3,'0')}°`;
      const count=$('studioModelLabel',root);if(count) count.textContent='MODÈLE VOLUMÉTRIQUE · APERÇU';
    }
    function drawMaterialTexture(face, base) {
      const pts=face.points;const minX=Math.min(...pts.map(p=>p.x)),maxX=Math.max(...pts.map(p=>p.x)),minY=Math.min(...pts.map(p=>p.y)),maxY=Math.max(...pts.map(p=>p.y));
      ctx.save();ctx.beginPath();ctx.moveTo(pts[0].x,pts[0].y);pts.slice(1).forEach(p=>ctx.lineTo(p.x,p.y));ctx.closePath();ctx.clip();
      const alpha=state.material==='leather'?.12:state.material==='nylon'?.085:state.material==='denim'?.09:.055;
      if(state.material==='denim'||state.material==='knit'){
        ctx.strokeStyle=`rgba(255,255,255,${alpha})`;ctx.lineWidth=1;
        for(let x=minX-80;x<maxX+80;x+=8){ctx.beginPath();ctx.moveTo(x,maxY+12);ctx.lineTo(x+Math.max(30,maxY-minY),minY-12);ctx.stroke();}
      } else if(state.material==='leather'||state.material==='satin'){
        const shine=ctx.createLinearGradient(minX,minY,maxX,maxY);shine.addColorStop(0,'rgba(255,255,255,0)');shine.addColorStop(.47,`rgba(255,255,255,${alpha})`);shine.addColorStop(.58,'rgba(255,255,255,0)');shine.addColorStop(1,'rgba(255,255,255,0)');ctx.fillStyle=shine;ctx.fillRect(minX,minY,maxX-minX,maxY-minY);
      } else {
        ctx.fillStyle=`rgba(255,255,255,${alpha})`;
        for(let y=minY;y<maxY;y+=6)for(let x=minX;x<maxX;x+=9){ctx.fillRect(x+((y/6)%2)*2,y,1,1);}
      }
      ctx.restore();
    }
    function projectSurface(x,y,z=.145){return projectPoint([x,y,z]);}
    function drawSeams(parts){
      ctx.save();ctx.lineWidth=1.15;ctx.strokeStyle='rgba(235,235,235,.25)';
      const type=state.garment;
      if(['hoodie','sweatshirt','tshirt','jacket','concept'].includes(type)){
        const left=projectSurface(-.52,1.16,.145),right=projectSurface(.52,1.16,.145),bottomL=projectSurface(-.56,-1.05,.145),bottomR=projectSurface(.56,-1.05,.145);
        ctx.beginPath();ctx.moveTo(left.x,left.y);ctx.lineTo(bottomL.x,bottomL.y);ctx.moveTo(right.x,right.y);ctx.lineTo(bottomR.x,bottomR.y);ctx.stroke();
        if(type==='jacket'){const a=projectSurface(0,1.18,.15),b=projectSurface(0,-1.04,.15);ctx.strokeStyle='rgba(220,220,220,.55)';ctx.beginPath();ctx.moveTo(a.x,a.y);ctx.lineTo(b.x,b.y);ctx.stroke();}
        if(type==='hoodie'||type==='concept'){
          const p1=projectSurface(-.35,-.18,.18),p2=projectSurface(.35,-.18,.18),p3=projectSurface(.31,-.55,.18),p4=projectSurface(-.31,-.55,.18);
          ctx.beginPath();ctx.moveTo(p1.x,p1.y);[p2,p3,p4,p1].forEach(p=>ctx.lineTo(p.x,p.y));ctx.stroke();
          const cord1=projectSurface(-.12,1.17,.18),cord2=projectSurface(-.15,.65,.18),cord3=projectSurface(.12,1.17,.18),cord4=projectSurface(.15,.65,.18);
          ctx.beginPath();ctx.moveTo(cord1.x,cord1.y);ctx.lineTo(cord2.x,cord2.y);ctx.moveTo(cord3.x,cord3.y);ctx.lineTo(cord4.x,cord4.y);ctx.stroke();
        }
      }
      ctx.restore();
    }
    function drawGraphics(){
      if(Math.cos(state.yaw)<-.15)return;
      const angle=Math.cos(state.yaw);
      state.graphics.forEach((g,i)=>{
        const p=projectSurface(g.x||0,g.y||.25,.205);const size=Math.min(canvas.width,canvas.height)*.15*(g.scale||1)*Math.max(.15,Math.abs(angle));
        ctx.save();ctx.translate(p.x,p.y);ctx.rotate((g.rotation||0)*Math.PI/180);ctx.globalAlpha=.96;
        if(g.type==='text'){
          ctx.font=`700 ${Math.max(12,size*.22)}px Arial`;ctx.textAlign='center';ctx.textBaseline='middle';ctx.fillStyle=g.color||'#ececec';ctx.fillText(g.value||'',0,0,canvas.width*.35);
        } else if(g.type==='image'){
          let img=imageCache.get(g.value);if(!img){img=new Image();img.onload=()=>render();img.src=g.value;imageCache.set(g.value,img);}
          if(img.complete&&img.naturalWidth){const aspect=img.naturalWidth/img.naturalHeight;ctx.drawImage(img,-size*.5,-size*.5/aspect,size,size/aspect);}
        }
        if(state.selectedGraphic===i){ctx.strokeStyle='rgba(255,255,255,.9)';ctx.setLineDash([5,4]);ctx.strokeRect(-size*.55,-size*.28,size*1.1,size*.56);}
        ctx.restore();
      });
    }
    function drawBrushStrokes(){
      if(Math.cos(state.yaw)<-.1)return;
      state.strokes.forEach(stroke=>{
        if(!stroke.points||stroke.points.length<1)return;
        ctx.save();ctx.strokeStyle=stroke.color||'#e8e8e8';ctx.lineWidth=stroke.width||3;ctx.lineCap='round';ctx.lineJoin='round';ctx.beginPath();
        stroke.points.forEach((p,i)=>{const q=projectSurface(p.x,p.y,.212);if(i===0)ctx.moveTo(q.x,q.y);else ctx.lineTo(q.x,q.y);});if(stroke.points.length===1){const q=projectSurface(stroke.points[0].x,stroke.points[0].y,.212);ctx.lineTo(q.x+1,q.y+1);}ctx.stroke();ctx.restore();
      });
    }
    function resizeCanvas(){
      const rect=canvas.getBoundingClientRect(),dpr=Math.min(window.devicePixelRatio||1,2);
      canvas.width=Math.max(320,Math.floor(rect.width*dpr));canvas.height=Math.max(350,Math.floor(rect.height*dpr));render();
    }
    function pointOnFront(clientX,clientY){
      const r=canvas.getBoundingClientRect(),sx=(clientX-r.left)*canvas.width/r.width,sy=(clientY-r.top)*canvas.height/r.height;
      const scale=Math.min(canvas.width,canvas.height)*.30*(state.zoom||1), distance=6.2, yaw=state.yaw, pitch=state.pitch;
      const xProjected=(sx-canvas.width*.5)/scale, yProjected=-(sy-canvas.height*.5)/scale+.1;
      // Reverse the small perspective offset, then undo view rotations for the front design plane.
      const camX=xProjected,camY=yProjected;
      const cy=Math.cos(yaw),syaw=Math.sin(yaw),cx=Math.cos(pitch),sxaw=Math.sin(pitch);
      const y1=camY, z1=.20;
      const yRot=y1*cx+z1*sxaw, zRot=-y1*sxaw+z1*cx;
      const x=camX*cy-zRot*syaw;
      return {x:Math.max(-.62,Math.min(.62,x)),y:Math.max(-.98,Math.min(1.2,yRot))};
    }
    function addGraphic(type,value){
      state.graphics.push({type,value,x:0,y:.18,scale:1,rotation:0,color:$('studioInkColor',root).value});
      state.selectedGraphic=state.graphics.length-1;syncControls();render();autoSave();
    }
    function bindCanvas(){
      canvas.addEventListener('pointerdown',e=>{
        canvas.setPointerCapture(e.pointerId);
        const p=pointOnFront(e.clientX,e.clientY);
        if(state.tool==='brush'||state.tool==='erase'){
          if(Math.cos(state.yaw)<.45){setStatus('Tourne le vêtement vers l’avant pour dessiner.');return;}
          if(state.tool==='erase'){
            let nearest=-1,best=.22;
            state.strokes.forEach((stroke,i)=>stroke.points?.forEach(q=>{const d=Math.hypot(q.x-p.x,q.y-p.y);if(d<best){best=d;nearest=i;}}));
            if(nearest>=0){state.strokes.splice(nearest,1);render();autoSave();setStatus('Trait supprimé.');}
            return;
          }
          drawing=true;const stroke={color:$('studioInkColor',root).value,width:Number($('studioBrushSize',root).value)*(canvas.width/Math.max(400,canvas.clientWidth)),points:[p]};state.strokes.push(stroke);drag={kind:'stroke',stroke};render();return;
        }
        if(state.tool==='move'&&state.selectedGraphic!==null){drag={kind:'graphic',start:p,origin:{x:state.graphics[state.selectedGraphic].x,y:state.graphics[state.selectedGraphic].y}};return;}
        if(state.tool==='select'){
          let nearest=-1,best=Infinity;state.graphics.forEach((g,i)=>{const d=Math.hypot((g.x||0)-p.x,(g.y||0)-p.y);if(d<best){best=d;nearest=i;}});
          state.selectedGraphic=best<.48?nearest:null;syncControls();render();
        }
        drag={kind:'rotate',x:e.clientX,y:e.clientY,yaw:state.yaw,pitch:state.pitch};
      });
      canvas.addEventListener('pointermove',e=>{
        if(!drag)return;
        if(drag.kind==='stroke'){
          const p=pointOnFront(e.clientX,e.clientY);drag.stroke.points.push(p);render();return;
        }
        if(drag.kind==='graphic'&&state.selectedGraphic!==null){const p=pointOnFront(e.clientX,e.clientY);const g=state.graphics[state.selectedGraphic];g.x=drag.origin.x+(p.x-drag.start.x);g.y=drag.origin.y+(p.y-drag.start.y);render();return;}
        if(drag.kind==='rotate'){state.yaw=drag.yaw+(e.clientX-drag.x)*.009;state.pitch=Math.max(-.55,Math.min(.55,drag.pitch+(e.clientY-drag.y)*.005));render();}
      });
      const finish=()=>{if(drag){drag=null;drawing=false;autoSave();}};
      canvas.addEventListener('pointerup',finish);canvas.addEventListener('pointercancel',finish);canvas.addEventListener('wheel',e=>{e.preventDefault();state.zoom=Math.max(.72,Math.min(1.45,(state.zoom||1)-e.deltaY*.0006));render();autoSave();}, {passive:false});
      if('ResizeObserver'in window){new ResizeObserver(resizeCanvas).observe(canvas);}else window.addEventListener('resize',resizeCanvas);
    }
    function bindControls(){
      $('studioGarment',root).addEventListener('change',e=>{state.garment=e.target.value;syncControls();render();autoSave();});
      $('studioEditMode',root).addEventListener('change',e=>{state.mode=e.target.value;syncControls();autoSave();});
      $('studioZone',root).addEventListener('change',e=>{state.activeZone=e.target.value;$('studioColor',root).value=currentColor(state.activeZone);autoSave();});
      $('studioColor',root).addEventListener('input',e=>{if(state.mode==='global'){state.globalColor=e.target.value;Object.keys(state.zoneColors).forEach(k=>state.zoneColors[k]=e.target.value);}else state.zoneColors[state.activeZone]=e.target.value;render();autoSave();});
      $('studioMaterial',root).addEventListener('change',e=>{state.material=e.target.value;syncControls();render();autoSave();});
      root.querySelectorAll('[data-swatch]').forEach(b=>b.addEventListener('click',()=>{$('studioColor',root).value=b.dataset.swatch;$('studioColor',root).dispatchEvent(new Event('input',{bubbles:true}));}));
      root.querySelectorAll('[data-tool]').forEach(b=>b.addEventListener('click',()=>{state.tool=b.dataset.tool;root.querySelectorAll('[data-tool]').forEach(x=>x.classList.toggle('is-active',x===b));$('studioCanvasHint',root).textContent=state.tool==='brush'?'Dessine sur l’avant du vêtement':'Fais glisser pour tourner · Molette pour zoomer';}));
      root.querySelectorAll('[data-studio-mode]').forEach(b=>b.addEventListener('click',()=>{const mode=b.dataset.studioMode==='free'?'free':'custom';state.creationMode=mode;root.querySelectorAll('[data-studio-mode]').forEach(x=>x.classList.toggle('is-active',x===b));if(mode==='free'){state.garment='concept';$('studioGarment',root).value='concept';setStatus('Mode libre : utilise la base neutre ou importe ton propre croquis.');}else{if(state.garment==='concept'){state.garment='hoodie';$('studioGarment',root).value='hoodie';}setStatus('Mode personnalisation activé.');}syncControls();render();autoSave();}));
      root.querySelectorAll('[data-view]').forEach(b=>b.addEventListener('click',()=>{const v=b.dataset.view;state.yaw=v==='front'?0:v==='back'?Math.PI:v==='left'?-Math.PI/2:v==='right'?Math.PI/2:state.yaw;state.pitch=0;root.querySelectorAll('[data-view]').forEach(x=>x.classList.toggle('is-active',x===b));render();autoSave();}));
      $('studioResetView',root).addEventListener('click',()=>{state.yaw=-.32;state.pitch=.03;render();});
      $('studioTurn',root).addEventListener('click',()=>{state.yaw+=Math.PI/2;render();autoSave();});
      $('studioAddText',root).addEventListener('click',()=>{const text=$('studioText',root).value.trim();if(!text)return;addGraphic('text',text);$('studioText',root).value='';});
      $('studioUpload',root).addEventListener('change',e=>{const file=e.target.files?.[0];if(!file)return;if(file.size>2*1024*1024){setStatus('Fichier trop lourd. Taille maximale : 2 Mo.',true);e.target.value='';return;}if(!/^image\/(png|jpeg|webp)$/.test(file.type)){setStatus('Format non accepté. Utilise PNG, JPG ou WebP.',true);e.target.value='';return;}const reader=new FileReader();reader.onload=()=>addGraphic('image',reader.result);reader.onerror=()=>setStatus('Impossible de lire ce fichier.',true);reader.readAsDataURL(file);e.target.value='';});
      $('studioGraphicScale',root).addEventListener('input',e=>{if(state.selectedGraphic===null)return;state.graphics[state.selectedGraphic].scale=Number(e.target.value)/100;render();autoSave();});
      $('studioGraphicRotation',root).addEventListener('input',e=>{if(state.selectedGraphic===null)return;state.graphics[state.selectedGraphic].rotation=Number(e.target.value);render();autoSave();});
      $('studioDeleteGraphic',root).addEventListener('click',()=>{if(state.selectedGraphic===null)return;state.graphics.splice(state.selectedGraphic,1);state.selectedGraphic=null;syncControls();render();autoSave();});
      $('studioSave',root).addEventListener('click',saveProject);
      $('studioProjectName',root).addEventListener('input',e=>{state.name=e.target.value;autoSave();});
      $('studioProjectList',root).addEventListener('change',e=>restoreProject(e.target.value));
      $('studioNew',root).addEventListener('click',newProject);
      $('studioHistory',root).addEventListener('click',restorePreviousVersion);
      $('studioExportPng',root).addEventListener('click',exportPng);
      $('studioExportProject',root).addEventListener('click',exportProject);
      $('studioSubmitOpen',root).addEventListener('click',()=>{$('studioSubmitForm',root).hidden=!$('studioSubmitForm',root).hidden;});
      $('studioSubmit',root).addEventListener('click',submitProject);
    }
    function submitProject(){
      const user=readJSON('scl-account',null);
      const status=$('studioSubmitStatus',root);
      if(!user){status.innerHTML='Pour soumettre une création et suivre sa candidature, connecte-toi d’abord à ton <a href="#siecle-id">SIÈCLE ID</a>. La soumission restera une démonstration locale.';return;}
      const creator=$('studioCreatorName',root).value.trim(),title=$('studioSubmissionTitle',root).value.trim(),description=$('studioDescription',root).value.trim(),rights=$('studioRights',root).checked;
      if(!creator||!title||!description||!rights){status.textContent='Complète le pseudonyme, le titre, la présentation et la confirmation de droits.';return;}
      state.name=$('studioProjectName',root).value.trim()||title;saveProject();
      const submissions=readJSON(SUBMISSIONS_KEY,[]);const frozen=JSON.parse(JSON.stringify(state));submissions.unshift({id:`submission-${Date.now()}`,creator,title,description,social:$('studioSocial',root).value.trim(),project:frozen,status:'Reçue · démo locale',submittedAt:new Date().toISOString(),accountEmail:user.email||''});
      const ok=writeJSON(SUBMISSIONS_KEY,submissions);
      status.textContent=ok?'Candidature de démonstration enregistrée sur cet appareil. Elle n’a pas été envoyée à SIÈCLE.':'Stockage local saturé : candidature non enregistrée.';
    }

    canvas=$('studioCanvas',root);ctx=canvas.getContext('2d');
    bindControls();bindCanvas();syncControls();
    const startMode=sessionStorage.getItem('scl-studio-start-mode');if(startMode==='free'){state.garment='concept';state.creationMode='free';sessionStorage.removeItem('scl-studio-start-mode');}
    syncControls();resizeCanvas();
  }

  function render(host,path){ if(path==='community-design') communityPage(host); else if(path==='design-studio') editorPage(host); }
  window.SCLDesignStudio = { render };
})();
