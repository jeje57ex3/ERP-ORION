(() => {
  'use strict';
  const PROJECTS_KEY = 'scl-design-studio-projects-v1';
  const SUBMISSIONS_KEY = 'scl-community-design-submissions-v1';
  const PROFILE_KEY = 'scl-creator-profile-v1';
  const PREFS_KEY = 'scl-creator-notification-preferences-v1';
  const $ = (id, root) => root.querySelector(`#${id}`);
  const read = (key, fallback) => {
    try { const raw = localStorage.getItem(key); return raw === null ? fallback : JSON.parse(raw); }
    catch { return fallback; }
  };
  const write = (key, value) => { try { localStorage.setItem(key, JSON.stringify(value)); return true; } catch { return false; } };
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const date = value => {
    if (!value) return 'Date non disponible';
    const parsed = new Date(value);
    return Number.isNaN(parsed.getTime()) ? 'Date non disponible' : parsed.toLocaleDateString('fr-FR', {day:'2-digit', month:'long', year:'numeric'});
  };
  const statusClass = status => {
    const value = String(status || '').toLowerCase();
    if (value.includes('sélection')) return 'is-selected';
    if (value.includes('retenue')) return 'is-refused';
    if (value.includes('développement') || value.includes('prototype') || value.includes('drop')) return 'is-progress';
    if (value.includes('examen')) return 'is-review';
    return 'is-received';
  };
  const statusLabel = status => {
    const value = String(status || 'Reçue').replace('· démo locale','').trim();
    return value || 'Reçue';
  };

  function render(host) {
    const account = read('scl-account', null);
    if (!account || !account.email) {
      host.innerHTML = `
        <section class="creator-space creator-gate">
          <div class="creator-space-head"><span class="eyebrow">SIÈCLE · COMMUNITY DESIGN</span><h1 class="chrome-text">CREATOR SPACE.</h1><p>Ton atelier, tes projets et le suivi de tes candidatures au même endroit.</p></div>
          <div class="creator-gate-panel"><span class="eyebrow">ACCÈS CRÉATEUR</span><h2>Connecte-toi pour retrouver ton espace.</h2><p>Un SIÈCLE ID est nécessaire pour sauvegarder tes projets en ligne, soumettre une création et suivre son évolution. Tu peux toujours découvrir le Design Studio sans compte.</p><div class="creator-gate-actions"><a class="button dark" href="#siecle-id">Se connecter / créer un SIÈCLE ID ↗</a><a class="quiet-link" href="#design-studio">Continuer à créer sans compte</a></div><p class="creator-demo-note">Prototype local : l'identification actuelle est une démonstration dans ce navigateur, sans authentification serveur.</p></div>
        </section>`;
      return;
    }

    const email = String(account.email).toLowerCase();
    const allSubmissions = read(SUBMISSIONS_KEY, []);
    const submissions = Array.isArray(allSubmissions) ? allSubmissions.filter(item => String(item.accountEmail || '').toLowerCase() === email) : [];
    const allProjects = read(PROJECTS_KEY, []);
    const projects = Array.isArray(allProjects) ? allProjects.filter(project => !project.ownerEmail || String(project.ownerEmail).toLowerCase() === email) : [];
    const profile = read(PROFILE_KEY, {});
    const prefs = { receipt:true, review:true, decision:true, development:true, marketing:false, ...read(PREFS_KEY, {}) };
    const selected = submissions.filter(item => String(item.status || '').toLowerCase().includes('sélection'));
    const inReview = submissions.filter(item => /examen|reçue/i.test(item.status || '')).length;
    const selectedProfile = selected.length > 0;
    const creatorName = profile.publicName || submissions[0]?.creator || account.name || 'Créateur SIÈCLE';
    const initial = esc((creatorName.trim()[0] || 'S').toUpperCase());

    host.innerHTML = `
      <section class="creator-space">
        <header class="creator-space-head">
          <div><span class="eyebrow">SIÈCLE · ESPACE PERSONNEL</span><h1 class="chrome-text">CREATOR SPACE.</h1><p>Un espace pour suivre tes idées, tes créations et tes candidatures.</p></div>
          <div class="creator-head-meta"><span class="creator-live-dot"></span><span>SESSION LOCALE · DÉMONSTRATION</span></div>
        </header>
        <section class="creator-welcome">
          <div class="creator-avatar" aria-hidden="true">${initial}</div>
          <div class="creator-welcome-copy"><span class="eyebrow">BIENVENUE DANS TON ESPACE</span><h2>Bonjour, ${esc(creatorName)}.</h2><p>${esc(account.email)}</p></div>
          <a class="button dark" href="#design-studio">+ Nouvelle création</a>
        </section>
        <div class="creator-stat-grid" aria-label="Résumé de ton espace">
          <article><span>PROJETS ENREGISTRÉS</span><strong>${projects.length}</strong><small>Sur cet appareil</small></article>
          <article><span>CANDIDATURES</span><strong>${submissions.length}</strong><small>Envoyées depuis ce profil</small></article>
          <article><span>EN EXAMEN</span><strong>${inReview}</strong><small>Réceptionnées ou en cours d'étude</small></article>
          <article><span>CRÉATIONS RETENUES</span><strong>${selected.length}</strong><small>Décisions enregistrées localement</small></article>
        </div>
        <div class="creator-dashboard-grid">
          <section class="creator-panel creator-project-panel">
            <div class="creator-panel-heading"><div><span class="eyebrow">01 / DESIGN STUDIO</span><h2>Mes créations.</h2></div><a href="#design-studio">Ouvrir le studio ↗</a></div>
            ${projects.length ? `<div class="creator-project-list">${projects.slice(0,8).map((project,index)=>`<article class="creator-project-row"><div class="creator-project-icon">${String(index+1).padStart(2,'0')}</div><div class="creator-project-info"><strong>${esc(project.name || 'Création sans titre')}</strong><span>${esc(project.garment || 'Concept')} · Modifié le ${date(project.projectSavedAt)}</span></div><span class="creator-project-tag">BROUILLON</span></article>`).join('')}</div><p class="creator-panel-footnote">Pour reprendre un projet, ouvre le Design Studio puis sélectionne-le dans « Mes créations ».</p>` : `<div class="creator-empty"><span class="creator-empty-mark">＋</span><h3>Ton premier projet commence ici.</h3><p>Crée un vêtement en 3D, personnalise-le et sauvegarde ton travail pour le retrouver ici.</p><a class="button" href="#design-studio">Commencer une création ↗</a></div>`}
          </section>
          <section class="creator-panel creator-submission-panel">
            <div class="creator-panel-heading"><div><span class="eyebrow">02 / COMMUNITY DESIGN</span><h2>Mes candidatures.</h2></div><a href="#community-design">Le programme ↗</a></div>
            ${submissions.length ? `<div class="creator-submission-list">${submissions.slice(0,8).map(item=>`<article class="creator-submission-row"><div class="creator-submission-main"><strong>${esc(item.title || 'Création sans titre')}</strong><span>${esc(item.creator || 'Créateur')} · Envoyée le ${date(item.submittedAt)}</span></div><span class="creator-status ${statusClass(item.status)}">${esc(statusLabel(item.status))}</span><p>${esc(item.feedback || 'Aucun commentaire de SIÈCLE pour le moment.')}</p></article>`).join('')}</div>` : `<div class="creator-empty"><span class="creator-empty-mark">01</span><h3>Aucune candidature pour le moment.</h3><p>Quand tu seras prêt, envoie une création depuis le Design Studio. Elle apparaîtra ici avec son statut.</p><a class="button" href="#design-studio">Préparer une candidature ↗</a></div>`}
            <p class="creator-panel-footnote">Les statuts et retours affichés sont ceux enregistrés dans cette démonstration locale. Aucune équipe SIÈCLE ne reçoit encore les candidatures.</p>
          </section>
        </div>
        <div class="creator-dashboard-grid creator-dashboard-grid-lower">
          <section class="creator-panel">
            <div class="creator-panel-heading"><div><span class="eyebrow">03 / PROFIL</span><h2>Mon identité créateur.</h2></div><span class="creator-private-pill">PRIVÉ</span></div>
            <form id="creatorProfileForm" class="creator-profile-form">
              <label>Nom de créateur public<input id="creatorPublicName" maxlength="40" value="${esc(profile.publicName || '')}" placeholder="Ex. NOX DESIGN"></label>
              <label>Présentation de ton univers<textarea id="creatorBio" rows="3" maxlength="400" placeholder="Présente ton approche et tes inspirations...">${esc(profile.bio || '')}</textarea></label>
              <div class="creator-profile-status">${selectedProfile ? 'Au moins une création est retenue. Un profil public pourra être préparé avec ton accord.' : 'Ton profil public n’est pas encore activé. Il sera proposé uniquement si une création est officiellement retenue.'}</div>
              <button class="button" type="submit">Enregistrer mon profil privé</button>
              <p class="creator-form-feedback" id="creatorProfileFeedback" role="status"></p>
            </form>
          </section>
          <section class="creator-panel">
            <div class="creator-panel-heading"><div><span class="eyebrow">04 / NOTIFICATIONS</span><h2>Mes préférences.</h2></div><span class="creator-private-pill">PARAMÈTRES</span></div>
            <form id="creatorPrefsForm" class="creator-prefs-form">
              <p>Les préférences choisies seront conservées sur cet appareil. Les e-mails ne sont pas encore envoyés par le site.</p>
              ${[['receipt','Réception et suivi des candidatures'],['review','Étapes d’examen'],['decision','Résultats de sélection'],['development','Prototypes et Community Drops'],['marketing','Actualités et événements SIÈCLE']].map(([key,label])=>`<label class="creator-toggle"><span>${label}</span><input type="checkbox" name="${key}" ${prefs[key]?'checked':''}><i aria-hidden="true"></i></label>`).join('')}
              <button class="button" type="submit">Enregistrer mes préférences</button><p class="creator-form-feedback" id="creatorPrefsFeedback" role="status"></p>
            </form>
          </section>
        </div>
        <section class="creator-panel creator-notification-panel">
          <div class="creator-panel-heading"><div><span class="eyebrow">05 / ACTUALITÉS PERSONNELLES</span><h2>Notifications récentes.</h2></div><span class="creator-private-pill">ESPACE PRIVÉ</span></div>
          ${submissions.length ? `<div class="creator-notification-list">${submissions.slice(0,5).map(item=>`<article><span class="creator-notification-mark">↗</span><div><strong>${esc(item.title || 'Ta création')}</strong><p>${esc(statusLabel(item.status))} · candidature enregistrée le ${date(item.submittedAt)}.</p></div></article>`).join('')}</div>` : `<p class="creator-notification-empty">Aucune notification pour le moment. Les mises à jour de tes candidatures apparaîtront ici.</p>`}
          <p class="creator-panel-footnote">Les notifications sont générées à partir des informations locales de tes candidatures. Aucun e-mail n'est envoyé dans cette version.</p>
        </section>
        <section class="creator-bottom-note"><div><span class="eyebrow">YOUR CREATIVITY LEAVES A MARK.</span><h2>Continue à imaginer.</h2><p>Les projets restent privés. Les pages publiques de créateurs seront proposées uniquement aux personnes dont une création est retenue, après leur accord.</p></div><a class="button dark" href="#community-design">Découvrir Community Design ↗</a></section>
        <p class="creator-demo-disclaimer">Démonstration locale uniquement : les données sont stockées dans le navigateur. Il n'y a pas encore de vraie authentification, de base de données partagée, de notification e-mail ni de suivi administrateur connecté.</p>
      </section>`;

    $('creatorProfileForm', host).addEventListener('submit', event => {
      event.preventDefault();
      const next = { publicName: $('creatorPublicName', host).value.trim(), bio: $('creatorBio', host).value.trim(), updatedAt: new Date().toISOString() };
      const ok = write(PROFILE_KEY, next);
      $('creatorProfileFeedback', host).textContent = ok ? 'Profil privé enregistré sur cet appareil.' : 'Enregistrement impossible : espace de stockage indisponible.';
    });
    $('creatorPrefsForm', host).addEventListener('submit', event => {
      event.preventDefault();
      const form = new FormData(event.currentTarget);
      const next = Object.fromEntries(['receipt','review','decision','development','marketing'].map(key => [key, form.get(key) === 'on']));
      const ok = write(PREFS_KEY, next);
      $('creatorPrefsFeedback', host).textContent = ok ? 'Préférences enregistrées sur cet appareil.' : 'Enregistrement impossible.';
    });
  }

  window.SCLCreatorSpace = { render };
})();
