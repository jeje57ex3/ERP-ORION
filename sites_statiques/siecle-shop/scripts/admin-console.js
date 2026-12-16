(() => {
  'use strict';
  const KEYS = {
    submissions: 'scl-community-design-submissions-v1',
    creators: 'scl-public-creators-v1',
    winner: 'scl-creator-award-winner-v1',
    scores: 'scl-creator-award-scores-v1',
    schedule: 'scl-creator-awards-schedule-v2',
    results: 'scl-creator-awards-results-v1'
  };
  const $ = (s, root = document) => root.querySelector(s);
  const read = (key, fallback) => {
    try { const value = localStorage.getItem(key); return value === null ? fallback : JSON.parse(value); }
    catch { return fallback; }
  };
  const write = (key, value) => {
    try { localStorage.setItem(key, JSON.stringify(value)); return true; }
    catch { return false; }
  };
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const date = value => {
    if (!value) return '—';
    const parsed = new Date(value);
    return Number.isNaN(parsed.getTime()) ? '—' : parsed.toLocaleString('fr-FR', { dateStyle:'medium', timeStyle:'short' });
  };
  const selected = item => /sélection/i.test(String(item?.status || ''));
  const STATUSES = [
    'Reçue · démo locale', 'En examen · démo locale', 'Sélectionnée · démo locale',
    'Non retenue · démo locale', 'En développement · démo locale', 'Prototype en cours · démo locale', 'Drop confirmé · démo locale'
  ];
  const DEFAULT_AWARD_CONFIG = window.SCLCreatorAwardsConfig || { edition: '2027', timezone: 'Europe/Paris', sessions: [], finaleAt: null, scoring: { community: 60, jury: 40 } };
  const parisDateParts = value => {
    const parsed = new Date(value);
    if (Number.isNaN(parsed.getTime())) return null;
    const parts = new Intl.DateTimeFormat('en-CA', {
      timeZone: 'Europe/Paris', year: 'numeric', month: '2-digit', day: '2-digit',
      hour: '2-digit', minute: '2-digit', hourCycle: 'h23'
    }).formatToParts(parsed);
    return Object.fromEntries(parts.map(part => [part.type, part.value]));
  };
  const toDateInput = value => {
    const parts = parisDateParts(value);
    return parts ? `${parts.year}-${parts.month}-${parts.day}T${parts.hour}:${parts.minute}` : '';
  };
  const toDateOnlyInput = value => {
    const parts = parisDateParts(value);
    return parts ? `${parts.year}-${parts.month}-${parts.day}` : '';
  };
  const parisWallTimeToISO = value => {
    const match = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})$/.exec(String(value || ''));
    if (!match) return null;
    const [, year, month, day, hour, minute] = match;
    const wallAsUtc = Date.UTC(Number(year), Number(month) - 1, Number(day), Number(hour), Number(minute));
    const probe = new Date(wallAsUtc);
    const parts = new Intl.DateTimeFormat('en-CA', {
      timeZone: 'Europe/Paris', year: 'numeric', month: '2-digit', day: '2-digit',
      hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23'
    }).formatToParts(probe);
    const values = Object.fromEntries(parts.map(part => [part.type, part.value]));
    const parisAsUtc = Date.UTC(Number(values.year), Number(values.month) - 1, Number(values.day), Number(values.hour), Number(values.minute), Number(values.second));
    const offset = parisAsUtc - wallAsUtc;
    return new Date(wallAsUtc - offset).toISOString();
  };
  const parisEndOfDayISO = value => parisWallTimeToISO(`${String(value || '').trim()}T23:59`)
    ? new Date(new Date(parisWallTimeToISO(`${String(value || '').trim()}T23:59`)).getTime() + 59000).toISOString()
    : null;
  const getSchedule = () => {
    const stored = read(KEYS.schedule, null);
    const baseSessions = Array.isArray(DEFAULT_AWARD_CONFIG.sessions) ? DEFAULT_AWARD_CONFIG.sessions : [];
    const overrideSessions = Array.isArray(stored?.sessions) ? stored.sessions : null;
    return {
      edition: String(stored?.edition || DEFAULT_AWARD_CONFIG.edition || '2027'),
      timezone: String(stored?.timezone || DEFAULT_AWARD_CONFIG.timezone || 'Europe/Paris'),
      sessions: baseSessions.map((session, index) => ({ ...session, ...(overrideSessions?.[index] || {}) })),
      finaleAt: stored?.finaleAt ?? DEFAULT_AWARD_CONFIG.finaleAt ?? null,
      scoring: stored?.scoring || DEFAULT_AWARD_CONFIG.scoring || { community: 60, jury: 40 }
    };
  };
  const getAll = () => {
    const submissions = read(KEYS.submissions, []);
    const creators = read(KEYS.creators, []);
    const scores = read(KEYS.scores, []);
    return {
      submissions: Array.isArray(submissions) ? submissions : [],
      creators: Array.isArray(creators) ? creators : [],
      scores: Array.isArray(scores) ? scores : [],
      winner: read(KEYS.winner, null),
      schedule: read(KEYS.schedule, null),
      results: read(KEYS.results, null)
    };
  };
  const statusOptions = current => STATUSES.map(status => `<option value="${esc(status)}" ${current === status ? 'selected' : ''}>${esc(status.replace(' · démo locale',''))}</option>`).join('');
  const normalizeSocial = value => {
    const url = String(value || '').trim();
    return /^https:\/\/(?:www\.)?(?:instagram\.com|tiktok\.com)\/[A-Za-z0-9._/-]+\/?$/i.test(url) ? url : '';
  };
  const downloadJSON = (data, filename) => {
    const blob = new Blob([JSON.stringify(data, null, 2)], { type:'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a'); a.href = url; a.download = filename; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1200);
  };

  function renderSubmissions(submissions) {
    if (!submissions.length) return `<div class="scl-admin-empty"><span>01</span><div><h3>Aucune candidature sur cet appareil.</h3><p>Les propositions envoyées depuis le Design Studio sur ce même navigateur apparaîtront ici. Les soumissions faites ailleurs ne sont pas synchronisées dans cette démo.</p></div></div>`;
    return submissions.map(item => {
      const history = Array.isArray(item.statusHistory) ? item.statusHistory : [];
      const storedCreators = read(KEYS.creators, []);
      const profile = (Array.isArray(storedCreators) ? storedCreators : []).find(x => x.submissionId === item.id);
      return `<article class="scl-admin-submission" data-submission-card="${esc(item.id)}">
        <div class="scl-admin-submission-head"><div><span class="scl-admin-kicker">${esc(item.id || 'CANDIDATURE')}</span><h3>${esc(item.title || 'Création sans titre')}</h3><p>${esc(item.creator || 'Créateur')} · ${esc(item.accountEmail || 'E-mail non renseigné')} · ${date(item.submittedAt)}</p></div><span class="scl-admin-state">${esc(String(item.status || 'Reçue').replace(' · démo locale',''))}</span></div>
        <div class="scl-admin-submission-body"><div><span class="scl-admin-label">PRÉSENTATION</span><p>${esc(item.description || 'Aucune description')}</p><span class="scl-admin-label">RÉSEAUX PRIVÉS · NE PAS PUBLIER SANS ACCORD</span><p>${esc(item.social || 'Non renseignés')}</p><span class="scl-admin-label">PROJET FIGÉ À LA SOUMISSION</span><p>${esc(item.project?.name || item.project?.garment || 'Fichier de projet disponible dans la candidature')}</p></div>
          <div class="scl-admin-controls"><label>Statut<select data-admin-status="${esc(item.id)}">${statusOptions(item.status || STATUSES[0])}</select></label><label>Retour privé au créateur<textarea rows="3" data-admin-feedback="${esc(item.id)}" placeholder="Commentaire visible dans son Creator Space">${esc(item.feedback || '')}</textarea></label><button class="scl-admin-button" type="button" data-save-submission="${esc(item.id)}">Enregistrer le suivi</button><small>Étapes enregistrées : ${history.length || 0}</small></div></div>
        <details class="scl-admin-publish" ${profile ? 'open' : ''}><summary>${profile ? 'Profil public associé' : 'Préparer un profil public (création sélectionnée uniquement)'}</summary>
          ${selected(item) ? `<div class="scl-admin-profile-form">
            <label>Pseudonyme public<input data-profile-name="${esc(item.id)}" value="${esc(profile?.name || item.creator || '')}" maxlength="60"></label>
            <label>Présentation publique<textarea data-profile-bio="${esc(item.id)}" rows="3" maxlength="600">${esc(profile?.bio || item.description || '')}</textarea></label>
            <label>Portrait public · URL HTTPS ou fichier dans assets/<input data-profile-image="${esc(item.id)}" value="${esc(profile?.image || profile?.portrait || '')}" placeholder="assets/images/portrait-createur.webp"></label>
            <label>Visuel public du vêtement DROP · URL HTTPS ou fichier dans assets/<input data-profile-drop-image="${esc(item.id)}" value="${esc(profile?.dropImage || '')}" placeholder="assets/images/drop-01.webp"></label>
            <label>Session gagnée · désigner le gagnant d'un DROP<select data-profile-session="${esc(item.id)}"><option value="">Profil public simple · aucun podium</option><option value="01" ${profile?.sessionId === '01' ? 'selected' : ''}>Session 01 · DROP 01 · Février</option><option value="02" ${profile?.sessionId === '02' ? 'selected' : ''}>Session 02 · DROP 02 · Juillet</option><option value="03" ${profile?.sessionId === '03' ? 'selected' : ''}>Session 03 · DROP 03 · Novembre</option></select></label>
            <label>Collection complète · nom<input data-profile-collection-title="${esc(item.id)}" value="${esc(profile?.collection?.title || profile?.collectionTitle || '')}" placeholder="Nom de la collection"></label>
            <label>Collection complète · présentation<textarea data-profile-collection-description="${esc(item.id)}" rows="3" maxlength="1200" placeholder="Présente l'univers et la direction de la collection.">${esc(profile?.collection?.description || profile?.collectionDescription || '')}</textarea></label>
            <label class="scl-admin-profile-wide">Pièces de la collection · une par ligne : Titre | Description | Image (facultative)<textarea data-profile-collection-items="${esc(item.id)}" rows="5" placeholder="Veste signature | Coupe structurée, coton épais. | assets/images/veste.webp&#10;Pantalon assorti | Volume ample et détails brodés.">${esc((Array.isArray(profile?.collection?.items) ? profile.collection.items : []).map(piece => `${piece.title || ''}${piece.description ? ` | ${piece.description}` : ''}${piece.image ? ` | ${piece.image}` : ''}`).join('\n'))}</textarea></label>
            <label class="scl-admin-check"><input type="checkbox" data-profile-consent="${esc(item.id)}" ${profile?.publicConsent ? 'checked' : ''}> Le créateur a expressément accepté la publication de son profil et de cette création.</label>
            <label class="scl-admin-check"><input type="checkbox" data-social-consent="${esc(item.id)}" ${profile?.socialUrl ? 'checked' : ''}> Le créateur a aussi autorisé l'affichage de son réseau social.</label>
            <label>Compte public autorisé<input data-profile-social="${esc(item.id)}" value="${esc(profile?.socialUrl || '')}" placeholder="https://www.instagram.com/…"></label>
            <label class="scl-admin-check"><input type="checkbox" data-featured="${esc(item.id)}" ${profile?.featured ? 'checked' : ''}> Mettre ce créateur à la une de The Creators.</label>
            <div class="scl-admin-profile-actions"><button class="scl-admin-button" type="button" data-publish-profile="${esc(item.id)}">${profile?.published ? 'Mettre à jour le profil' : 'Publier le profil avec accord'}</button>${profile?.published ? `<button class="scl-admin-button is-quiet" type="button" data-unpublish-profile="${esc(item.id)}">Dépublier</button>` : ''}</div>
            <small>Un profil associé à une session devient le gagnant public du DROP correspondant. Le classement final reste masqué jusqu'à la cérémonie du 18 décembre 2027 à 20 h.</small>
          </div>` : `<p class="scl-admin-muted">Le profil public ne peut être préparé qu'après le passage au statut « Sélectionnée ».</p>`}
        </details>
      </article>`;
    }).join('');
  }

  function renderProfiles(creators) {
    const visible = creators.filter(c => c && c.published === true && c.publicConsent === true && (c.selected === true || c.selectionStatus === 'selected'));
    if (!visible.length) return `<div class="scl-admin-empty"><span>02</span><div><h3>Aucun profil public.</h3><p>Les profils apparaîtront ici après sélection officielle et accord explicite du créateur.</p></div></div>`;
    return `<div class="scl-admin-profile-grid">${visible.map(c => `<article><span class="scl-admin-kicker">${c.sessionId ? `GAGNANT · SESSION ${esc(c.sessionId)} · DROP ${esc(c.sessionId)}` : (c.featured ? 'À LA UNE' : 'SELECTED BY SIÈCLE')}</span><h3>${esc(c.name || 'Créateur')}</h3><p>${esc(c.bio || '')}</p><small>${(Array.isArray(c.creations) ? c.creations : []).length} création(s) · ${c.collection?.items?.length || 0} pièce(s) de collection · ${c.socialUrl ? 'Réseau autorisé' : 'Sans réseau public'}</small><button class="scl-admin-button is-quiet" type="button" data-remove-creator="${esc(c.id)}">Dépublier le profil</button></article>`).join('')}</div>`;
  }

  function renderScheduleEditor() {
    const schedule = getSchedule();
    const sessionFields = schedule.sessions.map((session, index) => `<div class="scl-admin-session-fields"><span class="scl-admin-kicker">SESSION ${esc(session.id || String(index + 1).padStart(2, '0'))} · ${esc(session.month || '')}</span><label>Ouverture · date et heure<input type="datetime-local" name="session${index + 1}OpenAt" value="${esc(toDateInput(session.openAt))}" required></label><label>Clôture · dernier jour<input type="date" name="session${index + 1}CloseDate" value="${esc(toDateOnlyInput(session.closeAt))}" required></label></div>`).join('');
    return `<section class="scl-admin-panel scl-admin-schedule-panel"><span class="scl-admin-kicker">CALENDRIER OFFICIEL DE L’ÉDITION ${esc(schedule.edition)}</span><h3>Les trois sessions et la grande finale.</h3><p>Les horaires sont exprimés en heure de Paris. La clôture d’une session intervient à 23 h 59 min 59 s le dernier jour indiqué.</p><form id="sclAwardScheduleForm"><div class="scl-admin-sessions-grid">${sessionFields}</div><label class="scl-admin-finale-field">Grande finale · date et heure<input type="datetime-local" name="finaleAt" value="${esc(toDateInput(schedule.finaleAt))}" required></label><div class="scl-admin-form-actions"><button class="scl-admin-button">Enregistrer le calendrier local</button><button class="scl-admin-button is-quiet" type="button" id="sclScheduleExport">Exporter le calendrier JSON ↗</button><button class="scl-admin-button is-quiet" type="button" id="sclScheduleReset">Restaurer les dates officielles</button></div></form><p class="scl-admin-footnote">La configuration publique par défaut contient déjà les dates officielles 2027. Les modifications faites ici restent locales à ce navigateur ; elles ne seront pas synchronisées entre visiteurs sans backend.</p></section>`;
  }

  function renderAwards(creators, scores, winner, results) {
    const available = creators.filter(c => c && c.selected === true && c.publicConsent === true && c.published === true && ['01','02','03'].includes(String(c.sessionId || '')));
    const options = available.map(c => `<option value="${esc(c.id)}">Session ${esc(c.sessionId)} · ${esc(c.name || 'Créateur')} — ${esc(c.creations?.[0]?.title || 'Création')}</option>`).join('');
    const scoreRows = scores.map(s => {
      const creator = available.find(c => c.id === s.creatorId);
      return creator ? `<div class="scl-admin-score-row"><strong>${esc(creator.name)}</strong><span>Communauté ${Number(s.communityScore).toFixed(1)} / 100</span><span>Jury ${Number(s.juryScore).toFixed(1)} / 100</span><b>${Number(s.totalScore).toFixed(2)} / 100</b></div>` : '';
    }).join('');
    const readySessionCount = ['01','02','03'].filter(sessionId => {
      const creator = available.find(item => String(item.sessionId) === sessionId);
      const hasScore = creator && scores.some(score => score.creatorId === creator.id);
      const hasCollection = Boolean(creator?.collection?.title && Array.isArray(creator.collection.items) && creator.collection.items.length);
      return hasScore && hasCollection;
    }).length;
    const resultsPanel = results?.published ? `<section class="scl-admin-panel scl-admin-winner-panel"><span class="scl-admin-kicker">RÉSULTATS OFFICIELS PRÉPARÉS</span><h3>Classement final enregistré.</h3><p>Les trois places sont conservées dans cette session locale et ne seront visibles sur la page publique qu’à partir de la grande finale.</p><button class="scl-admin-button is-quiet" type="button" id="sclUnpublishResults">Retirer la publication des résultats</button></section>` : `<section class="scl-admin-panel scl-admin-winner-panel"><span class="scl-admin-kicker">CLASSEMENT FINAL · PUBLICATION PROGRAMMÉE</span><h3>Préparer le podium officiel.</h3><p>Le classement utilise les scores internes 60 / 40. Il reste masqué au public jusqu’au 18 décembre 2027 à 20 h.</p><button class="scl-admin-button" type="button" id="sclPublishFinalResults" ${readySessionCount < 3 ? 'disabled' : ''}>Calculer et publier le podium des trois créateurs</button><small>Il faut les gagnants des sessions 01, 02 et 03, chacun avec son score 60 / 40, un titre de collection et au moins une pièce renseignée.</small></section>`;
    return `${renderScheduleEditor()}${resultsPanel}<div class="scl-admin-award-grid"><section class="scl-admin-panel"><span class="scl-admin-kicker">FORMULE OFFICIELLE PRÉVUE</span><div class="scl-admin-weights"><strong>60 %<small>Communauté</small></strong><strong>40 %<small>Jury SIÈCLE</small></strong></div><p>Les trois gagnants des sessions 01, 02 et 03 sont les finalistes de la grande finale. Le score communautaire doit provenir d'un vote contrôlé ; dans ce prototype local, il est saisi manuellement après vérification. Aucun vote réel n'est collecté par ce panneau.</p><form id="sclAwardScoreForm"><label>Créateur sélectionné<select name="creatorId" required ${available.length ? '' : 'disabled'}><option value="">Choisir un gagnant de session…</option>${options}</select></label><div class="scl-admin-score-inputs"><label>Score communauté (0–100)<input name="communityScore" type="number" min="0" max="100" step="0.01" required></label><label>Score jury (0–100)<input name="juryScore" type="number" min="0" max="100" step="0.01" required></label></div><button class="scl-admin-button" ${available.length ? '' : 'disabled'}>Enregistrer les scores 60 / 40</button></form></section><section class="scl-admin-panel"><span class="scl-admin-kicker">CLASSEMENT INTERNE · NON PUBLIC</span>${scoreRows || '<p class="scl-admin-muted">Aucun score enregistré.</p>'}<p class="scl-admin-footnote">Total = score communauté × 0,60 + score jury × 0,40.</p></section></div>
      <section class="scl-admin-panel scl-admin-winner-panel"><span class="scl-admin-kicker">TROPHÉE OR · CREATOR OF THE YEAR</span>${winner?.published && winner?.publicConsent ? `<h3>${esc(winner.name || 'Créateur')} · lauréat enregistré.</h3><p>Le titre est lié au podium final calculé à partir des trois gagnants de session. La page publique attend la date officielle du samedi 18 décembre 2027 à 20 h.</p>` : `<h3>Le grand gagnant sera déterminé par le podium final.</h3><p>Une fois les scores des trois gagnants de session validés, le calcul 60 % communauté et 40 % jury SIÈCLE enregistre automatiquement le Creator of the Year.</p>`}</section>`;
  }

  function render(host) {
    const data = getAll();
    const published = data.creators.filter(c => c?.published && c?.publicConsent && (c?.selected || c?.selectionStatus === 'selected')).length;
    const selectedCount = data.submissions.filter(selected).length;
    host.innerHTML = `<section class="scl-admin-page">
      <header class="scl-admin-hero"><div><span class="eyebrow">SIÈCLE · CONSOLE INTERNE</span><h1>ADMIN<br><em>STUDIO.</em></h1><p>Gérer les candidatures, les profils publics et la préparation des Creator Awards.</p></div><div class="scl-admin-hero-mark">SCL<br><small>CONTROL DESK</small></div></header>
      <div class="scl-admin-warning"><strong>Prototype local — non sécurisé.</strong> Cette console lit et modifie uniquement le stockage du navigateur utilisé. Elle n'est pas protégée par une authentification administrateur, ne synchronise pas les données entre appareils et ne doit pas servir à gérer de vraies candidatures ou de vrais votes en production.</div>
      <div class="scl-admin-stats"><article><span>CANDIDATURES</span><strong>${data.submissions.length}</strong></article><article><span>SÉLECTIONNÉES</span><strong>${selectedCount}</strong></article><article><span>PROFILS PUBLICS</span><strong>${published}</strong></article><article><span>NOTATION AWARDS</span><strong>${data.scores.length}</strong></article></div>
      <nav class="scl-admin-tabs" aria-label="Rubriques de la console"><button class="is-active" type="button" data-admin-tab="submissions">Candidatures</button><button type="button" data-admin-tab="profiles">Profils publics</button><button type="button" data-admin-tab="awards">Creator Awards</button><button type="button" data-admin-tab="backup">Sauvegardes</button></nav>
      <section class="scl-admin-tab-panel is-active" data-admin-panel="submissions"><div class="scl-admin-section-head"><div><span class="eyebrow">01 / COMMUNITY DESIGN</span><h2>Examiner les candidatures.</h2></div><span>${data.submissions.length} DOSSIER(S)</span></div><div class="scl-admin-list">${renderSubmissions(data.submissions)}</div></section>
      <section class="scl-admin-tab-panel" data-admin-panel="profiles" hidden><div class="scl-admin-section-head"><div><span class="eyebrow">02 / THE CREATORS</span><h2>Profils publiés.</h2></div><span>${published} PROFIL(S)</span></div>${renderProfiles(data.creators)}</section>
      <section class="scl-admin-tab-panel" data-admin-panel="awards" hidden><div class="scl-admin-section-head"><div><span class="eyebrow">03 / CREATOR OF THE YEAR</span><h2>Préparer le résultat.</h2></div><span>60 / 40</span></div>${renderAwards(data.creators, data.scores, data.winner, data.results)}</section>
      <section class="scl-admin-tab-panel" data-admin-panel="backup" hidden><div class="scl-admin-section-head"><div><span class="eyebrow">04 / DONNÉES LOCALES</span><h2>Exporter une sauvegarde.</h2></div><span>JSON</span></div><div class="scl-admin-panel"><p>Exporter une copie des candidatures, profils publics, scores et lauréat stockés dans ce navigateur. Ce fichier peut contenir des informations privées : conserve-le dans un emplacement sécurisé.</p><button class="scl-admin-button" type="button" id="sclAdminExport">Exporter la sauvegarde complète ↗</button></div></section>
      <p class="scl-admin-bottom-note">SIÈCLE · YOUR CREATIVITY LEAVES A MARK. · Console de démonstration locale</p>
    </section>`;

    host.querySelectorAll('[data-admin-tab]').forEach(button => button.addEventListener('click', () => {
      host.querySelectorAll('[data-admin-tab]').forEach(b => b.classList.toggle('is-active', b === button));
      host.querySelectorAll('[data-admin-panel]').forEach(panel => { panel.hidden = panel.dataset.adminPanel !== button.dataset.adminTab; panel.classList.toggle('is-active', !panel.hidden); });
    }));

    host.querySelectorAll('[data-save-submission]').forEach(button => button.addEventListener('click', () => {
      const id = button.dataset.saveSubmission;
      const all = getAll().submissions;
      const item = all.find(x => x.id === id);
      if (!item) return alert('Candidature introuvable.');
      const status = $(`[data-admin-status="${CSS.escape(id)}"]`, host)?.value || item.status;
      const feedback = $(`[data-admin-feedback="${CSS.escape(id)}"]`, host)?.value.trim() || '';
      const changed = status !== item.status || feedback !== (item.feedback || '');
      item.status = status; item.feedback = feedback; item.updatedAt = new Date().toISOString();
      item.statusHistory = Array.isArray(item.statusHistory) ? item.statusHistory : [];
      if (changed) item.statusHistory.push({ status, feedback, at:item.updatedAt });
      if (!write(KEYS.submissions, all)) return alert('Impossible d’enregistrer : stockage local saturé.');
      alert('Suivi enregistré sur cet appareil.'); render(host);
    }));

    host.querySelectorAll('[data-publish-profile]').forEach(button => button.addEventListener('click', () => {
      const id = button.dataset.publishProfile;
      const allData = getAll();
      const item = allData.submissions.find(x => x.id === id);
      if (!item || !selected(item)) return alert('La candidature doit être au statut « Sélectionnée ».');
      const consent = $(`[data-profile-consent="${CSS.escape(id)}"]`, host)?.checked;
      if (!consent) return alert('Confirme d’abord l’accord explicite du créateur pour publier son profil.');
      const socialConsent = $(`[data-social-consent="${CSS.escape(id)}"]`, host)?.checked;
      const socialInput = $(`[data-profile-social="${CSS.escape(id)}"]`, host)?.value || '';
      const socialUrl = socialConsent ? normalizeSocial(socialInput) : '';
      if (socialConsent && !socialUrl) return alert('Le lien social autorisé doit être une URL Instagram ou TikTok valide en HTTPS.');
      const name = $(`[data-profile-name="${CSS.escape(id)}"]`, host)?.value.trim();
      if (!name) return alert('Ajoute un pseudonyme public.');
      const bio = $(`[data-profile-bio="${CSS.escape(id)}"]`, host)?.value.trim() || '';
      const imageInput = $(`[data-profile-image="${CSS.escape(id)}"]`, host)?.value.trim() || '';
      const safeImage = /^(?:assets\/[a-z0-9_./-]+\.(?:png|jpe?g|webp|svg)|https:\/\/[a-z0-9.-]+\/[^\s]+)$/i.test(imageInput) ? imageInput : '';
      if (imageInput && !safeImage) return alert('Le portrait doit être un fichier image dans assets/ ou une URL HTTPS valide.');
      const dropImageInput = $(`[data-profile-drop-image="${CSS.escape(id)}"]`, host)?.value.trim() || '';
      const dropImage = /^(?:assets\/[a-z0-9_./-]+\.(?:png|jpe?g|webp|svg)|https:\/\/[a-z0-9.-]+\/[^\s]+)$/i.test(dropImageInput) ? dropImageInput : '';
      if (dropImageInput && !dropImage) return alert('Le visuel du vêtement doit être un fichier image dans assets/ ou une URL HTTPS valide.');
      const sessionId = $(`[data-profile-session="${CSS.escape(id)}"]`, host)?.value || '';
      const sessionMeta = { '01': 'FÉVRIER', '02': 'JUILLET', '03': 'NOVEMBRE' };
      const collectionTitle = $(`[data-profile-collection-title="${CSS.escape(id)}"]`, host)?.value.trim() || '';
      const collectionDescription = $(`[data-profile-collection-description="${CSS.escape(id)}"]`, host)?.value.trim() || '';
      const collectionRaw = $(`[data-profile-collection-items="${CSS.escape(id)}"]`, host)?.value || '';
      let invalidPieceImage = false;
      const collectionItems = collectionRaw.split(/\r?\n/).map(line => line.trim()).filter(Boolean).map(line => {
        const [title = '', description = '', image = ''] = line.split('|').map(value => value.trim());
        const safePieceImage = /^(?:assets\/[a-z0-9_./-]+\.(?:png|jpe?g|webp|svg)|https:\/\/[a-z0-9.-]+\/[^\s]+)$/i.test(image) ? image : '';
        if (image && !safePieceImage) invalidPieceImage = true;
        return { title, description, ...(safePieceImage ? { image:safePieceImage } : {}) };
      }).filter(piece => piece.title);
      if (invalidPieceImage) return alert('Chaque visuel de collection doit être un fichier image dans assets/ ou une URL HTTPS valide.');
      const creators = allData.creators;
      const existing = creators.find(x => x.submissionId === id);
      if (sessionId && !['01','02','03'].includes(sessionId)) return alert('Choisis une session valide.');
      if (sessionId && collectionTitle && collectionItems.length === 0) return alert('Ajoute au moins une pièce à la collection complète du finaliste.');
      if (sessionId) creators.forEach(profile => { if (profile.sessionId === sessionId && profile.submissionId !== id) profile.sessionId = ''; });
      const collection = (collectionTitle || collectionDescription || collectionItems.length) ? { title:collectionTitle || `Collection de ${name}`, description:collectionDescription, items:collectionItems } : (existing?.collection || null);
      const dropName = sessionId ? `DROP ${sessionId} · ${sessionMeta[sessionId]}` : 'Community Design';
      const creator = {
        ...(existing || {}), id: existing?.id || `creator-${id}`, submissionId:id,
        name, bio, image:safeImage, portrait:safeImage, selected:true, selectionStatus:'selected', published:true, publicConsent:true,
        featured: $(`[data-featured="${CSS.escape(id)}"]`, host)?.checked === true,
        socialUrl, sessionId:sessionId || null, dropImage,
        creations:[{ title:item.title || 'Création sélectionnée', description:item.description || '', dropName, ...(dropImage ? { image:dropImage } : {}) }],
        ...(collection ? { collection, collectionTitle:collection.title, collectionDescription:collection.description } : {}),
        selectedAt: existing?.selectedAt || new Date().toISOString(), publishedAt:new Date().toISOString()
      };
      const index = creators.findIndex(x => x.submissionId === id);
      if (index >= 0) creators[index] = creator; else creators.push(creator);
      if (!write(KEYS.creators, creators)) return alert('Impossible de publier : stockage local saturé.');
      alert('Profil publié dans la galerie locale THE CREATORS. Pense à confirmer que l’accord du créateur est bien archivé.'); render(host);
    }));

    host.querySelectorAll('[data-unpublish-profile]').forEach(button => button.addEventListener('click', () => {
      if (!confirm('Dépublier ce profil de THE CREATORS ?')) return;
      const creators = getAll().creators.filter(x => x.id !== button.dataset.unpublishProfile);
      if (!write(KEYS.creators, creators)) return alert('Impossible d’enregistrer.');
      render(host);
    }));
    host.querySelectorAll('[data-remove-creator]').forEach(button => button.addEventListener('click', () => {
      if (!confirm('Dépublier ce profil ?')) return;
      const creators = getAll().creators.filter(x => x.id !== button.dataset.removeCreator);
      write(KEYS.creators, creators); render(host);
    }));

    $('#sclAwardScheduleForm', host)?.addEventListener('submit', event => {
      event.preventDefault();
      const form = new FormData(event.currentTarget);
      const sessions = [];
      for (let index = 1; index <= 3; index++) {
        const openValue = String(form.get(`session${index}OpenAt`) || '').trim();
        const closeDate = String(form.get(`session${index}CloseDate`) || '').trim();
        if (!openValue || !closeDate) return alert(`Renseigne l’ouverture et la clôture de la session ${String(index).padStart(2, '0')}.`);
        const openISO = parisWallTimeToISO(openValue);
        const closeISO = parisEndOfDayISO(closeDate);
        const openAt = openISO ? new Date(openISO) : null;
        const closeAt = closeISO ? new Date(closeISO) : null;
        if (!openAt || !closeAt || Number.isNaN(openAt.getTime()) || Number.isNaN(closeAt.getTime()) || closeAt <= openAt) return alert(`Les dates de la session ${String(index).padStart(2, '0')} ne sont pas valides.`);
        const base = DEFAULT_AWARD_CONFIG.sessions?.[index - 1] || {};
        sessions.push({ id: String(index).padStart(2, '0'), month: base.month || '', drop: base.drop || `DROP 0${index}`, openAt: openAt.toISOString(), closeAt: closeAt.toISOString() });
      }
      for (let index = 1; index < sessions.length; index++) {
        if (new Date(sessions[index].openAt) <= new Date(sessions[index - 1].closeAt)) return alert('Chaque nouvelle session doit ouvrir après la clôture de la précédente.');
      }
      const finaleValue = String(form.get('finaleAt') || '').trim();
      const finaleISO = finaleValue ? parisWallTimeToISO(finaleValue) : null;
      const finaleAt = finaleISO ? new Date(finaleISO) : null;
      if (!finaleAt || Number.isNaN(finaleAt.getTime()) || finaleAt <= new Date(sessions[2].closeAt)) return alert('La grande finale doit être programmée après la clôture de la troisième session.');
      const schedule = { edition: String(DEFAULT_AWARD_CONFIG.edition || '2027'), timezone: 'Europe/Paris', sessions, finaleAt: finaleAt.toISOString(), scoring: DEFAULT_AWARD_CONFIG.scoring || { community: 60, jury: 40 }, updatedAt: new Date().toISOString() };
      if (!write(KEYS.schedule, schedule)) return alert('Impossible d’enregistrer le calendrier dans ce navigateur.');
      alert('Calendrier enregistré sur cet appareil. Pour les dates publiques, les valeurs par défaut du thème sont déjà renseignées.');
      render(host);
    });
    $('#sclScheduleExport', host)?.addEventListener('click', () => {
      const schedule = getSchedule();
      downloadJSON({ edition: schedule.edition, timezone: schedule.timezone, sessions: schedule.sessions, finaleAt: schedule.finaleAt, scoring: schedule.scoring }, `siecle-community-design-calendar-${schedule.edition}.json`);
    });
    $('#sclScheduleReset', host)?.addEventListener('click', () => {
      if (!confirm('Restaurer les dates officielles 2027 sur cet appareil ?')) return;
      localStorage.removeItem(KEYS.schedule);
      render(host);
    });

    $('#sclAwardScoreForm', host)?.addEventListener('submit', event => {
      event.preventDefault();
      const form = new FormData(event.currentTarget);
      const creatorId = String(form.get('creatorId') || '');
      const communityScore = Number(form.get('communityScore'));
      const juryScore = Number(form.get('juryScore'));
      if (!creatorId || !Number.isFinite(communityScore) || !Number.isFinite(juryScore) || communityScore < 0 || communityScore > 100 || juryScore < 0 || juryScore > 100) return alert('Saisis un créateur et deux scores compris entre 0 et 100.');
      const scores = getAll().scores;
      const score = { creatorId, communityScore, juryScore, totalScore:communityScore * .6 + juryScore * .4, updatedAt:new Date().toISOString(), calculation:'community 60% + jury 40%' };
      const index = scores.findIndex(x => x.creatorId === creatorId);
      if (index >= 0) scores[index] = score; else scores.push(score);
      if (!write(KEYS.scores, scores)) return alert('Impossible d’enregistrer les scores.');
      alert('Scores 60 / 40 enregistrés localement. Vérifie la source et la validité des votes communautaires avant toute annonce.'); render(host);
    });

    $('#sclPublishFinalResults', host)?.addEventListener('click', () => {
      const data = getAll();
      const sessionWinners = ['01','02','03'].map(sessionId => data.creators.find(item => item && item.sessionId === sessionId && item.selected === true && item.publicConsent === true && item.published === true));
      if (sessionWinners.some(item => !item)) return alert('Désigne et publie le gagnant de chacune des trois sessions (01, 02 et 03) avec son accord.');
      if (sessionWinners.some(item => !item.collection?.title || !Array.isArray(item.collection?.items) || item.collection.items.length === 0)) return alert('Ajoute le titre de la collection complète et au moins une pièce pour chacun des trois finalistes.');
      const ranked = sessionWinners
        .map(creator => ({ creator, score: data.scores.find(score => score.creatorId === creator.id) }))
        .filter(row => row.score && Number.isFinite(Number(row.score.totalScore)))
        .sort((a, b) => Number(b.score.totalScore) - Number(a.score.totalScore));
      if (ranked.length !== 3) return alert('Les trois gagnants de session (01, 02 et 03) doivent avoir chacun un score 60 / 40 valide.');
      const ranking = ranked.map((row, index) => {
        const creator = row.creator;
        const score = row.score;
        const pieces = Array.isArray(creator.collection?.items) ? creator.collection.items : (Array.isArray(creator.creations) ? creator.creations : []);
        return {
          rank: index + 1,
          creatorId: creator.id,
          name: creator.name || 'Créateur SIÈCLE',
          bio: creator.bio || '',
          image: creator.image || creator.portrait || '',
          communityScore: Number(score.communityScore),
          juryScore: Number(score.juryScore),
          totalScore: Number(score.totalScore),
          collection: {
            title: creator.collection?.title || creator.collectionTitle || pieces[0]?.dropName || `Collection de ${creator.name || 'créateur'}`,
            description: creator.collection?.description || creator.collectionDescription || '',
            items: pieces
          },
          creations: pieces
        };
      });
      const publishedResults = { edition: String(DEFAULT_AWARD_CONFIG.edition || '2027'), published: true, publishedAt: new Date().toISOString(), ranking, scoring: { community: 60, jury: 40 } };
      if (!write(KEYS.results, publishedResults)) return alert('Impossible d’enregistrer les résultats.');
      const first = ranking[0];
      write(KEYS.winner, { name: first.name, bio: first.bio, image: first.image, year: publishedResults.edition, published: true, publicConsent: true, creatorId: first.creatorId, score: first.totalScore, publishedAt: publishedResults.publishedAt });
      alert('Podium final enregistré : les trois gagnants de session sont classés selon la formule 60 / 40. Le podium reste masqué au public jusqu’au samedi 18 décembre 2027 à 20 h. Les résultats sont stockés localement sur cet appareil.');
      render(host);
    });
    $('#sclUnpublishResults', host)?.addEventListener('click', () => {
      if (!confirm('Retirer les résultats officiels de la publication ?')) return;
      const current = getAll().results;
      if (current) { current.published = false; write(KEYS.results, current); }
      const winner = getAll().winner;
      if (winner) { winner.published = false; write(KEYS.winner, winner); }
      render(host);
    });

    $('#sclWinnerForm', host)?.addEventListener('submit', event => {
      event.preventDefault();
      const form = new FormData(event.currentTarget);
      if (!form.get('consent')) return alert('L’accord du créateur est nécessaire pour publier son nom.');
      const data = getAll();
      const creator = data.creators.find(x => x.id === String(form.get('creatorId')) && x.selected === true && x.publicConsent === true);
      if (!creator) return alert('Choisis un créateur sélectionné avec un profil public autorisé.');
      const score = data.scores.find(x => x.creatorId === creator.id);
      if (!score) return alert('Enregistre d’abord les scores 60 / 40 pour ce créateur.');
      const winner = { name:creator.name, bio:creator.bio, image:creator.image || '', year:String(form.get('year') || '').trim(), published:true, publicConsent:true, creatorId:creator.id, score:score.totalScore, publishedAt:new Date().toISOString() };
      if (!write(KEYS.winner, winner)) return alert('Impossible d’enregistrer le lauréat.');
      alert('Lauréat publié dans la page Creator Awards de cette démo locale.'); render(host);
    });
    $('#sclUnpublishWinner', host)?.addEventListener('click', () => {
      if (!confirm('Retirer l’annonce publique du lauréat ?')) return;
      const current = getAll().winner;
      if (current) { current.published = false; write(KEYS.winner, current); }
      render(host);
    });
    $('#sclAdminExport', host)?.addEventListener('click', () => {
      const data = getAll();
      downloadJSON({ exportedAt:new Date().toISOString(), version:1, warning:'Contient potentiellement des données personnelles et des réseaux sociaux privés.', ...data }, `siecle-community-backup-${new Date().toISOString().slice(0,10)}.json`);
    });
  }
  window.SCLAdminConsole = { render };
})();
