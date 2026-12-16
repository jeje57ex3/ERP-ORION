(() => {
  'use strict';

  const CREATOR_KEY = 'scl-public-creators-v1';
  const AWARD_KEY = 'scl-creator-award-winner-v1';
  const SCHEDULE_KEY = 'scl-creator-awards-schedule-v2';
  const RESULTS_KEY = 'scl-creator-awards-results-v1';
  const DEFAULT_AWARD_CONFIG = window.SCLCreatorAwardsConfig || { edition: '2027', timezone: 'Europe/Paris', sessions: [], finaleAt: null, scoring: { community: 60, jury: 40 } };
  const $ = (selector, root = document) => root.querySelector(selector);
  const esc = value => String(value ?? '').replace(/[&<>"']/g, char => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
  const read = key => {
    try { return JSON.parse(localStorage.getItem(key) || 'null'); }
    catch { return null; }
  };
  const safeMedia = value => {
    const src = String(value || '').trim();
    if (/^assets\/[a-z0-9_./-]+\.(?:png|jpe?g|webp|svg)$/i.test(src)) return src;
    if (/^https:\/\/[a-z0-9.-]+\//i.test(src)) return src;
    return '';
  };
  const safeSocial = value => {
    const url = String(value || '').trim();
    return /^https:\/\/(?:www\.)?(?:instagram\.com|tiktok\.com)\//i.test(url) ? url : '';
  };
  const isPublicCreator = creator => {
    if (!creator || typeof creator !== 'object') return false;
    const selected = creator.selected === true || creator.selectionStatus === 'selected';
    return creator.published === true && creator.publicConsent === true && selected;
  };
  const creators = () => {
    const data = read(CREATOR_KEY);
    return Array.isArray(data) ? data.filter(isPublicCreator) : [];
  };
  const winner = () => {
    const data = read(AWARD_KEY);
    return data && data.published === true && data.publicConsent === true ? data : null;
  };

  const getSchedule = () => {
    const stored = read(SCHEDULE_KEY);
    const baseSessions = Array.isArray(DEFAULT_AWARD_CONFIG.sessions) ? DEFAULT_AWARD_CONFIG.sessions : [];
    const overrideSessions = Array.isArray(stored?.sessions) ? stored.sessions : null;
    const sessions = baseSessions.map((session, index) => ({
      ...session,
      ...(overrideSessions?.[index] || {})
    }));
    return {
      edition: String(stored?.edition || DEFAULT_AWARD_CONFIG.edition || '2027'),
      timezone: String(stored?.timezone || DEFAULT_AWARD_CONFIG.timezone || 'Europe/Paris'),
      sessions,
      finaleAt: stored?.finaleAt ?? DEFAULT_AWARD_CONFIG.finaleAt ?? null,
      scoring: stored?.scoring || DEFAULT_AWARD_CONFIG.scoring || { community: 60, jury: 40 }
    };
  };
  const dateValue = value => {
    if (!value) return null;
    const parsed = new Date(value);
    return Number.isNaN(parsed.getTime()) ? null : parsed;
  };
  const finalResults = () => {
    const data = read(RESULTS_KEY);
    return data && data.published === true && Array.isArray(data.ranking) && data.ranking.length >= 3 ? data : null;
  };
  const formatDate = (value, timezone = 'Europe/Paris', options = { day: 'numeric', month: 'long', year: 'numeric' }) => {
    const parsed = dateValue(value);
    return parsed ? parsed.toLocaleDateString('fr-FR', { timeZone: timezone, ...options }) : 'Date à confirmer';
  };
  const formatOpening = (value, timezone = 'Europe/Paris') => {
    const parsed = dateValue(value);
    if (!parsed) return '—';
    const day = parsed.toLocaleDateString('fr-FR', { timeZone: timezone, day: 'numeric', month: 'long' });
    const hour = parsed.toLocaleTimeString('fr-FR', { timeZone: timezone, hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
    const [hours, minutes] = hour.split(':');
    return `${day} · ${hours} h${minutes === '00' ? '' : ` ${minutes}`}`;
  };
  const formatClosing = (value, timezone = 'Europe/Paris') => formatDate(value, timezone, { day: 'numeric', month: 'long' });
  const formatFinale = (value, timezone = 'Europe/Paris') => {
    const parsed = dateValue(value);
    if (!parsed) return 'Date à confirmer';
    const day = parsed.toLocaleDateString('fr-FR', { timeZone: timezone, weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' });
    const hour = parsed.toLocaleTimeString('fr-FR', { timeZone: timezone, hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
    const [hours, minutes] = hour.split(':');
    return `${day} · ${hours} h${minutes === '00' ? '' : ` ${minutes}`}`;
  };
  const sessionState = (session, now = Date.now()) => {
    const open = dateValue(session?.openAt);
    const close = dateValue(session?.closeAt);
    if (!open || !close || close <= open) return { state: 'incomplete', label: 'DATES À VÉRIFIER' };
    if (now < open.getTime()) return { state: 'upcoming', label: 'À VENIR' };
    if (now <= close.getTime()) return { state: 'active', label: 'CANDIDATURES OUVERTES' };
    return { state: 'done', label: 'CANDIDATURES FERMÉES' };
  };
  const countdownInfo = (schedule, now = Date.now()) => {
    for (const session of schedule.sessions) {
      const state = sessionState(session, now);
      if (state.state === 'active') {
        return {
          state: 'active',
          badge: `CANDIDATURES OUVERTES · SESSION ${session.id}`,
          label: 'CLÔTURE DES CANDIDATURES DANS',
          detail: `Session ${session.id} · clôture le ${formatClosing(session.closeAt, schedule.timezone)} ${schedule.edition}`,
          target: dateValue(session.closeAt)
        };
      }
      const opening = dateValue(session.openAt);
      if (opening && opening.getTime() > now) {
        return {
          state: 'closed',
          badge: 'CANDIDATURES FERMÉES',
          label: 'PROCHAINE OUVERTURE DANS',
          detail: `Session ${session.id} · ${formatOpening(session.openAt, schedule.timezone)} ${schedule.edition}`,
          target: opening
        };
      }
    }
    const finale = dateValue(schedule.finaleAt);
    if (finale && finale.getTime() > now) {
      return {
        state: 'finale-upcoming',
        badge: 'CANDIDATURES FERMÉES',
        label: 'GRANDE FINALE DANS',
        detail: formatFinale(schedule.finaleAt, schedule.timezone),
        target: finale
      };
    }
    return {
      state: 'finale',
      badge: `SIÈCLE CREATOR AWARDS · ${schedule.edition}`,
      label: 'LA GRANDE RÉVÉLATION',
      detail: `Cérémonie prévue le ${formatFinale(schedule.finaleAt, schedule.timezone)}`,
      target: null
    };
  };
  function renderAwardCountdown(schedule) {
    const info = countdownInfo(schedule);
    return `<section class="scl-award-countdown scl-award-reveal" aria-label="Compte à rebours SIÈCLE Community Design">
      <div class="scl-award-countdown-copy"><span class="scl-award-countdown-state" data-award-countdown-state>${esc(info.badge)}</span><h2 data-award-countdown-label>${esc(info.label)}</h2><p data-award-countdown-date>${esc(info.detail)}</p></div>
      <div class="scl-award-countdown-units" data-award-countdown aria-label="Compte à rebours"><div><strong data-award-days>—</strong><small>JOURS</small></div><div><strong data-award-hours>—</strong><small>HEURES</small></div><div><strong data-award-minutes>—</strong><small>MIN</small></div><div><strong data-award-seconds>—</strong><small>SEC</small></div></div>
    </section>`;
  }
  function renderAwardTimeline(schedule, now = Date.now()) {
    const rows = schedule.sessions.map(session => {
      const state = sessionState(session, now);
      return `<tr class="is-${state.state}"><th scope="row">${esc(session.id)}</th><td><strong>${esc(formatOpening(session.openAt, schedule.timezone))}</strong><small>${esc(state.label)}</small></td><td>${esc(formatClosing(session.closeAt, schedule.timezone))}</td></tr>`;
    }).join('');
    return `<div class="scl-award-calendar-table-wrap"><table class="scl-award-calendar-table"><thead><tr><th>Session</th><th>Ouverture</th><th>Clôture</th></tr></thead><tbody>${rows}</tbody></table></div>`;
  }
  function renderAnnualProgram(schedule) {
    const drops = [
      { number: '01', month: 'FÉVRIER', sessionId: '01', title: 'Vêtement créé par le gagnant de la session 1.' },
      { number: '02', month: 'JUILLET', sessionId: '02', title: 'Vêtement créé par le gagnant de la session 2.' },
      { number: '03', month: 'NOVEMBRE', sessionId: '03', title: 'Vêtement créé par le gagnant de la session 3.' }
    ];
    const publicCreators = creators();
    return `<section class="scl-award-program scl-award-reveal"><div class="scl-section-heading"><div><span class="eyebrow">LE PROGRAMME ANNUEL</span><h2>SIÈCLE COMMUNITY DESIGN.</h2></div><p>Trois sessions rythment l'année. Chaque gagnant donne naissance à un vêtement SIÈCLE.</p></div><div class="scl-award-drop-grid">${drops.map(item => {
      const creator = publicCreators.find(profile => String(profile.sessionId || '') === item.sessionId);
      const creation = creator?.creations?.[0] || {};
      const portrait = safeMedia(creator?.image || creator?.portrait);
      const garmentImage = safeMedia(creator?.dropImage || creation.image);
      return `<article class="scl-award-drop-card"><span class="scl-award-drop-tag">DROP ${item.number} · ${item.month}</span>${garmentImage ? `<img class="scl-award-drop-product" src="${esc(garmentImage)}" alt="Vêtement du DROP ${item.number}" loading="lazy">` : ''}<h3>${creator ? esc(creation.title || item.title) : item.title}</h3><p>Le vêtement est produit et commercialisé par SIÈCLE.</p>${creator ? `<div class="scl-award-drop-winner">${portrait ? `<img src="${esc(portrait)}" alt="Portrait de ${esc(creator.name || 'créateur')}" loading="lazy">` : ''}<span>GAGNANT DE LA SESSION ${item.sessionId}</span><strong>${esc(creator.name || 'Créateur SIÈCLE')}</strong></div>` : `<div class="scl-award-drop-pending">Le gagnant de la session ${item.sessionId} sera présenté ici après validation de son profil public.</div>`}</article>`;
    }).join('')}</div><article class="scl-award-grand-finale-card"><span class="scl-award-drop-tag">GRANDE FINALE · CREATOR OF THE YEAR</span><h3>Trois gagnants. Trois collections. Un grand nom.</h3><p>Les trois gagnants créent chacun leur propre collection complète. La communauté et le jury désignent le grand gagnant. Sa collection complète est ensuite produite et commercialisée par SIÈCLE.</p><strong>1 COLLECTION GAGNANTE</strong></article></section>`;
  }
  function renderCeremonyRoadmap(schedule) {
    const steps = [
      ['Le compte à rebours', 'Une page noire, le monogramme SCL, une ambiance sonore cinématographique et le chrono jusqu’à la révélation.'],
      ['L’ouverture de la cérémonie', 'Le chrono arrive à zéro. L’écran s’assombrit, le logo apparaît et le titre CREATOR OF THE YEAR 2027 prend place.'],
      ['Le rappel de l’année', 'Présentation des trois sessions et des trois vêtements issus de la communauté.'],
      ['La présentation des finalistes', 'Les trois créateurs apparaissent individuellement, avec leur pseudonyme, leur portrait et leur collection complète.'],
      ['Le podium', 'Révélation du troisième, puis du deuxième, avec leurs trophées bronze et argent.'],
      ['Le grand moment', 'Suspense, silence, apparition du trophée d’or, puis révélation du CREATOR OF THE YEAR et présentation de sa collection gagnante.'],
      ['Les résultats officiels', 'Classement complet, scores, trois fiches de créateurs et leurs collections consultables individuellement.']
    ];
    return `<section class="scl-award-ceremony-plan scl-award-reveal"><div class="scl-section-heading"><div><span class="eyebrow">18 DÉCEMBRE ${esc(schedule.edition)} · 20 H</span><h2>Le déroulement de la grande révélation.</h2></div><p>${esc(formatFinale(schedule.finaleAt, schedule.timezone))}</p></div><ol class="scl-award-ceremony-steps">${steps.map((step, index) => `<li><span class="scl-award-ceremony-number">${index + 1}</span><div><h3>${esc(step[0])}</h3><p>${esc(step[1])}</p></div></li>`).join('')}</ol></section>`;
  }
  function renderAwardResultsPlaceholder(schedule) {
    return `<section class="scl-award-official-results scl-award-reveal" data-award-results><div class="scl-section-heading"><div><span class="eyebrow">APRÈS LA GRANDE FINALE</span><h2>Les résultats officiels.</h2></div><span class="scl-award-results-lock">SOUS SCELLÉ JUSQU’AU ${esc(formatDate(schedule.finaleAt, schedule.timezone, { day: 'numeric', month: 'long', year: 'numeric' }).toUpperCase())}</span></div><div class="scl-award-results-pending"><strong>Les résultats restent confidentiels.</strong><p>Aucun résultat intermédiaire ne sera affiché. Le classement complet, les scores, les trois profils et leurs collections seront publiés après la révélation officielle.</p></div></section>`;
  }
  function renderAwardResults(schedule, now = Date.now()) {
    const finale = dateValue(schedule.finaleAt);
    const results = finalResults();
    if (!finale || now < finale.getTime() || !results) return renderAwardResultsPlaceholder(schedule);
    const ranking = results.ranking.slice(0, 3);
    const positions = ['1ER · OR', '2E · ARGENT', '3E · BRONZE'];
    const cards = ranking.map((item, index) => {
      const collection = item.collection && typeof item.collection === 'object' ? item.collection : {};
      const pieces = Array.isArray(collection.items) ? collection.items : (Array.isArray(item.creations) ? item.creations : []);
      const image = safeMedia(item.image || item.portrait);
      return `<article class="scl-award-result-card rank-${index + 1}"><div class="scl-award-result-rank">${positions[index]}</div>${image ? `<img src="${esc(image)}" alt="Portrait de ${esc(item.name || 'créateur')}">` : '<div class="scl-award-result-avatar">SCL</div>'}<div class="scl-award-result-copy"><span class="eyebrow">${index === 0 ? 'CREATOR OF THE YEAR' : 'FINALIST'}</span><h3>${esc(item.name || 'Créateur SIÈCLE')}</h3>${item.bio ? `<p>${esc(item.bio)}</p>` : ''}<div class="scl-award-result-score"><span>Communauté ${Number(item.communityScore ?? 0).toFixed(2)} / 100</span><span>Jury ${Number(item.juryScore ?? 0).toFixed(2)} / 100</span><strong>Total ${Number(item.totalScore ?? item.score ?? 0).toFixed(2)} / 100</strong></div><div class="scl-award-result-collection"><strong>${esc(collection.title || 'Collection du créateur')}</strong>${collection.description ? `<p>${esc(collection.description)}</p>` : ''}${pieces.length ? `<ul>${pieces.map(piece => `<li>${safeMedia(piece.image) ? `<img src="${esc(safeMedia(piece.image))}" alt="${esc(piece.title || 'Pièce de la collection')}" loading="lazy">` : ''}<b>${esc(piece.title || 'Pièce de la collection')}</b>${piece.description ? ` — ${esc(piece.description)}` : ''}</li>`).join('')}</ul>` : '<p>La présentation détaillée de la collection sera ajoutée ici.</p>'}</div></div></article>`;
    }).join('');
    return `<section class="scl-award-official-results scl-award-reveal is-published" data-award-results><div class="scl-section-heading"><div><span class="eyebrow">SIÈCLE CREATOR AWARDS · ${esc(schedule.edition)}</span><h2>Les résultats officiels.</h2></div><span class="scl-award-results-lock">RÉSULTATS PUBLIÉS</span></div><p class="scl-award-results-intro">Le classement final est révélé. Retrouve les scores validés, les trois créateurs et leurs collections.</p><div class="scl-award-results-grid">${cards}</div></section>`;
  }
  function updateAwardCountdown(page, schedule) {
    const now = Date.now();
    const info = countdownInfo(schedule, now);
    const label = $('[data-award-countdown-label]', page);
    const dateLine = $('[data-award-countdown-date]', page);
    const state = $('[data-award-countdown-state]', page);
    const fields = { days: $('[data-award-days]', page), hours: $('[data-award-hours]', page), minutes: $('[data-award-minutes]', page), seconds: $('[data-award-seconds]', page) };
    if (label) label.textContent = info.label;
    if (dateLine) dateLine.textContent = info.detail;
    if (state) state.textContent = info.badge;
    if (info.target) {
      let seconds = Math.max(0, Math.floor((info.target.getTime() - now) / 1000));
      const days = Math.floor(seconds / 86400); seconds %= 86400;
      const hours = Math.floor(seconds / 3600); seconds %= 3600;
      const minutes = Math.floor(seconds / 60); seconds %= 60;
      if (fields.days) fields.days.textContent = String(days).padStart(2, '0');
      if (fields.hours) fields.hours.textContent = String(hours).padStart(2, '0');
      if (fields.minutes) fields.minutes.textContent = String(minutes).padStart(2, '0');
      if (fields.seconds) fields.seconds.textContent = String(seconds).padStart(2, '0');
    } else {
      Object.values(fields).forEach(field => { if (field) field.textContent = '00'; });
    }
    const timeline = $('[data-award-timeline]', page);
    if (timeline) timeline.innerHTML = renderAwardTimeline(schedule, now);
    const finale = dateValue(schedule.finaleAt);
    const canReveal = Boolean(finale && now >= finale.getTime() && finalResults());
    const startButton = $('[data-ceremony-start]', page);
    const noResults = $('[data-ceremony-awaiting-results]', page);
    if (startButton) startButton.hidden = !canReveal;
    if (noResults) noResults.hidden = !(finale && now >= finale.getTime() && !finalResults());
    const resultsHost = $('[data-award-results-host]', page);
    if (resultsHost) {
      const shouldShow = Boolean(finale && now >= finale.getTime() && finalResults());
      if (shouldShow && resultsHost.dataset.ready !== 'true') {
        resultsHost.innerHTML = renderAwardResults(schedule, now);
        resultsHost.dataset.ready = 'true';
        const revealedResults = $('[data-award-results]', resultsHost);
        if (revealedResults) revealedResults.classList.add('is-visible');
      }
    }
  }
  function setupAwardCountdown(host, schedule) {
    const page = $('.scl-awards-page', host);
    if (!page) return;
    if (window.__sclAwardsCountdownTimer) window.clearInterval(window.__sclAwardsCountdownTimer);
    updateAwardCountdown(page, schedule);
    window.__sclAwardsCountdownTimer = window.setInterval(() => {
      if (!page.isConnected) { window.clearInterval(window.__sclAwardsCountdownTimer); window.__sclAwardsCountdownTimer = null; return; }
      updateAwardCountdown(page, schedule);
    }, 1000);
  }

  function renderPodiumTrophy(position, tone, name, schedule) {
    const title = position === 1 ? 'CREATOR OF THE YEAR' : position === 2 ? '2ND PLACE' : '3RD PLACE';
    return `<article class="scl-ceremony-podium-card tone-${tone}"><div class="scl-ceremony-trophy-art"><svg viewBox="0 0 220 270" role="img" aria-label="Trophée ${title}"><path d="M105 16 C92 66 44 100 59 148 C68 177 106 192 99 222 L133 222 C127 187 159 168 165 136 C173 94 127 77 131 25 C119 63 119 95 132 120 C143 145 121 171 111 184 C94 163 82 149 88 125 C95 96 122 67 105 16Z" fill="currentColor" stroke="rgba(255,255,255,.55)" stroke-width="2"/><path d="M63 224 H157 L169 243 H51Z" fill="#161616" stroke="currentColor" stroke-width="3"/><path d="M51 243 H169 L158 263 H62Z" fill="#080808" stroke="currentColor" stroke-width="2"/></svg></div><div class="scl-ceremony-podium-base"><strong>SCL</strong><span>${title}</span><small>${schedule.edition}</small></div><h3>${esc(name || 'Nom révélé lors de la cérémonie')}</h3></article>`;
  }
  function renderCeremonyStage(index, results, schedule) {
    const ranking = results.ranking.slice(0, 3);
    const first = ranking[0] || {};
    const second = ranking[1] || {};
    const third = ranking[2] || {};
    const getCollection = item => item.collection?.title || item.collectionTitle || item.creations?.[0]?.dropName || 'Collection complète';
    const finalistOrder = ranking.slice().sort((a, b) => String(a.name || '').localeCompare(String(b.name || ''), 'fr'));
    const finalistCards = finalistOrder.map((item, i) => {
      const collection = item.collection && typeof item.collection === 'object' ? item.collection : {};
      const pieces = Array.isArray(collection.items) ? collection.items : (Array.isArray(item.creations) ? item.creations : []);
      const portrait = safeMedia(item.image || item.portrait);
      return `<article class="scl-ceremony-finalist"><span>FINALISTE 0${i + 1}</span><h4>${esc(item.name || 'Créateur SIÈCLE')}</h4>${portrait ? `<img src="${esc(portrait)}" alt="Portrait de ${esc(item.name || 'créateur')}">` : ''}<p class="scl-ceremony-finalist-collection">${esc(getCollection(item))}</p>${collection.description ? `<p>${esc(collection.description)}</p>` : ''}${pieces.length ? `<ul>${pieces.map(piece => `<li>${safeMedia(piece.image) ? `<img src="${esc(safeMedia(piece.image))}" alt="${esc(piece.title || 'Pièce de collection')}" loading="lazy">` : ''}<strong>${esc(piece.title || 'Pièce de collection')}</strong>${piece.description ? ` — ${esc(piece.description)}` : ''}</li>`).join('')}</ul>` : '<small>Les pièces de la collection seront détaillées dans les résultats officiels.</small>'}</article>`;
    }).join('');
    const titleByStep = [
      'L’ouverture de la cérémonie',
      'Le rappel de l’année',
      'La présentation des finalistes',
      'Le podium · troisième place',
      'Le podium · deuxième place',
      'Le grand moment · Creator of the Year',
      'Les résultats officiels'
    ];
    let body = '';
    if (index === 0) body = `<div class="scl-ceremony-opening"><span class="scl-ceremony-monogram">SCL</span><p>SIÈCLE PRESENTS</p><h3>CREATOR OF THE YEAR</h3><strong>${esc(schedule.edition)}</strong></div>`;
    if (index === 1) body = `<div class="scl-ceremony-recap"><p>Trois sessions ont rythmé l’année. Trois créations sont devenues des vêtements SIÈCLE, produits et commercialisés par la maison.</p><div class="scl-ceremony-recap-drops"><span>DROP 01 · FÉVRIER</span><span>DROP 02 · JUILLET</span><span>DROP 03 · NOVEMBRE</span></div></div>`;
    if (index === 2) body = `<div class="scl-ceremony-finalists">${finalistCards}</div>`;
    if (index === 3) body = renderPodiumTrophy(3, 'bronze', third.name, schedule);
    if (index === 4) body = renderPodiumTrophy(2, 'silver', second.name, schedule);
    if (index === 5) body = `<div class="scl-ceremony-winner">${renderPodiumTrophy(1, 'gold', first.name, schedule)}<div class="scl-ceremony-winner-collection"><span class="eyebrow">COLLECTION GAGNANTE</span><h4>${esc(getCollection(first))}</h4><p>${esc(first.collection?.description || first.bio || 'La collection complète du Creator of the Year.')}</p></div></div>`;
    if (index === 6) body = renderAwardResults(schedule, Date.now());
    return `<article class="scl-ceremony-stage is-active" aria-live="polite"><span class="eyebrow">SCÈNE 0${index + 1} / 07</span><h3>${titleByStep[index]}</h3>${body}<div class="scl-ceremony-controls"><button type="button" class="scl-ceremony-control is-quiet" data-ceremony-prev ${index === 0 ? 'disabled' : ''}>Précédent</button><button type="button" class="scl-ceremony-control" data-ceremony-audio>♪ Activer l’ambiance sonore</button><button type="button" class="scl-ceremony-control" data-ceremony-next>${index === 6 ? 'Terminer la cérémonie' : 'Continuer ↗'}</button></div></article>`;
  }
  function setupAwardCeremony(host, schedule) {
    const page = $('.scl-awards-page', host);
    if (!page) return;
    const launch = $('[data-ceremony-start]', page);
    const player = $('[data-ceremony-player]', page);
    if (!launch || !player) return;
    let currentStage = 0;
    let audioContext = null;
    let audioMaster = null;
    let audioOscillators = [];
    const stopAudio = () => {
      if (!audioContext || !audioMaster) return;
      const context = audioContext;
      const master = audioMaster;
      try {
        master.gain.cancelScheduledValues(context.currentTime);
        master.gain.setTargetAtTime(0.0001, context.currentTime, 0.25);
        audioOscillators.forEach(oscillator => { try { oscillator.stop(context.currentTime + 1); } catch {} });
        window.setTimeout(() => { try { context.close(); } catch {} }, 1200);
      } catch {}
      audioContext = null;
      audioMaster = null;
      audioOscillators = [];
    };
    const startAudio = async () => {
      const AudioContextClass = window.AudioContext || window.webkitAudioContext;
      if (!AudioContextClass) return false;
      audioContext = new AudioContextClass();
      await audioContext.resume();
      audioMaster = audioContext.createGain();
      audioMaster.gain.setValueAtTime(0.0001, audioContext.currentTime);
      audioMaster.gain.exponentialRampToValueAtTime(0.022, audioContext.currentTime + 2.2);
      const filter = audioContext.createBiquadFilter();
      filter.type = 'lowpass';
      filter.frequency.value = 240;
      audioMaster.connect(filter);
      filter.connect(audioContext.destination);
      [55, 82.41, 110].forEach((frequency, index) => {
        const oscillator = audioContext.createOscillator();
        const voiceGain = audioContext.createGain();
        oscillator.type = index === 1 ? 'triangle' : 'sine';
        oscillator.frequency.value = frequency;
        voiceGain.gain.value = index === 0 ? 0.8 : 0.25;
        oscillator.connect(voiceGain);
        voiceGain.connect(audioMaster);
        oscillator.start();
        audioOscillators.push(oscillator);
      });
      return true;
    };
    const draw = () => {
      const results = finalResults();
      if (!results) return;
      player.innerHTML = renderCeremonyStage(currentStage, results, schedule);
      player.hidden = false;
      launch.hidden = true;
      player.scrollIntoView({ behavior: 'smooth', block: 'center' });
    };
    launch.addEventListener('click', () => {
      const finale = dateValue(schedule.finaleAt);
      if (!finale || Date.now() < finale.getTime() || !finalResults()) return;
      currentStage = 0;
      draw();
    });
    player.addEventListener('click', async event => {
      const audioButton = event.target.closest('[data-ceremony-audio]');
      if (audioButton) {
        if (audioContext) {
          stopAudio();
          audioButton.textContent = '♪ Activer l’ambiance sonore';
        } else {
          const started = await startAudio();
          audioButton.textContent = started ? '♪ Couper l’ambiance sonore' : 'Audio non disponible sur ce navigateur';
        }
        return;
      }
      const next = event.target.closest('[data-ceremony-next]');
      const prev = event.target.closest('[data-ceremony-prev]');
      if (next) {
        if (currentStage >= 6) {
          player.hidden = true;
          launch.hidden = false;
          launch.textContent = 'Revoir la cérémonie ↗';
          stopAudio();
          return;
        }
        currentStage += 1;
        draw();
      }
      if (prev && currentStage > 0) {
        currentStage -= 1;
        draw();
      }
    });
  }

  function creatorCard(creator, index) {
    const image = safeMedia(creator.image || creator.portrait);
    const creations = Array.isArray(creator.creations) ? creator.creations.filter(item => item && typeof item === 'object') : [];
    const social = safeSocial(creator.socialUrl);
    const initials = esc(String(creator.name || 'S').trim().slice(0, 2).toUpperCase());
    return `<article class="scl-creator-card" data-creator-card data-search="${esc([creator.name, creator.bio, ...(creations.map(item => item.title || ''))].join(' ').toLowerCase())}">
      <div class="scl-creator-card-media">${image ? `<img src="${esc(image)}" alt="Portrait de ${esc(creator.name || 'créateur SIÈCLE')}" loading="lazy">` : `<div class="scl-creator-avatar" aria-hidden="true">${initials}</div>`}<span class="scl-creator-index">${String(index + 1).padStart(2, '0')} / SELECTED</span></div>
      <div class="scl-creator-card-copy"><div><span class="eyebrow">SELECTED BY SIÈCLE</span><h3>${esc(creator.name || 'Créateur SIÈCLE')}</h3></div><p>${esc(creator.bio || 'Une vision singulière, devenue une création SIÈCLE.')}</p>
      <div class="scl-creator-card-meta"><span>${creations.length} création${creations.length > 1 ? 's' : ''} sélectionnée${creations.length > 1 ? 's' : ''}</span><button type="button" class="scl-text-button" data-creator-toggle="${esc(creator.id || index)}" aria-expanded="false">Découvrir ↗</button></div>
      <div class="scl-creator-card-detail" data-creator-detail="${esc(creator.id || index)}" hidden>${creations.length ? `<div class="scl-creator-works">${creations.map(item => `<div><span>${esc(item.dropName || 'COMMUNITY DESIGN')}</span><strong>${esc(item.title || 'Création sélectionnée')}</strong>${item.description ? `<p>${esc(item.description)}</p>` : ''}</div>`).join('')}</div>` : '<p>La création sélectionnée sera présentée ici lors de la publication de sa campagne.</p>'}${social ? `<a href="${esc(social)}" target="_blank" rel="noopener noreferrer">Découvrir son univers ↗</a>` : ''}</div></div>
    </article>`;
  }

  function renderCreators(host) {
    const all = creators();
    const featured = all.find(item => item.featured === true) || all[0] || null;
    host.innerHTML = `
      <section class="scl-creators-page">
        <header class="scl-creators-hero">
          <div class="scl-creators-hero-copy"><span class="eyebrow">SIÈCLE · COMMUNITY DESIGN</span><h1>THE<br><em>CREATORS.</em></h1><p>Les esprits derrière les créations. Des visions singulières, sélectionnées et mises en lumière par SIÈCLE.</p><div class="scl-creators-hero-actions"><a class="button dark" href="#community-design">Découvrir le programme ↗</a><a class="scl-quiet-link" href="#creator-awards">Voir les Creator Awards</a></div></div>
          <div class="scl-creators-hero-art" role="img" aria-label="Composition éditoriale SIÈCLE, détails d'une silhouette et d'un vêtement"><div class="scl-hero-art-grid"></div><span class="scl-hero-art-mark">SCL</span><span class="scl-hero-art-side">YOUR CREATIVITY LEAVES A MARK.</span><span class="scl-hero-art-caption">FORME · MATIÈRE · MOUVEMENT</span></div>
        </header>
        ${featured ? `<section class="scl-featured-creator"><div class="scl-featured-copy"><span class="eyebrow">À LA UNE · SELECTED CREATOR</span><h2>${esc(featured.name || 'Créateur SIÈCLE')}</h2><p>${esc(featured.bio || 'Une vision singulière, devenue une création SIÈCLE.')}</p><a class="scl-text-button" href="#creator-awards">Découvrir les distinctions ↗</a></div>${safeMedia(featured.campaignImage || featured.image || featured.portrait) ? `<img src="${esc(safeMedia(featured.campaignImage || featured.image || featured.portrait))}" alt="Campagne de ${esc(featured.name || 'créateur SIÈCLE')}" loading="lazy">` : `<div class="scl-featured-placeholder"><span>SELECTED</span><strong>CREATOR<br>SPOTLIGHT</strong></div>`}</section>` : `<section class="scl-creators-intro"><span class="eyebrow">THE PEOPLE BEHIND THE PIECES</span><h2>Chaque création raconte<br>une vision.</h2><p>Les profils publics apparaîtront ici après la sélection officielle d'une création et l'accord de publication du créateur. Les candidatures et les comptes sociaux restent privés tant que ces conditions ne sont pas réunies.</p><div class="scl-creators-intro-foot"><span>01 — DISCOVER</span><span>02 — CREATE</span><span>03 — SELECT</span></div></section>`}
        <section class="scl-creators-gallery"><div class="scl-section-heading"><div><span class="eyebrow">SELECTED BY SIÈCLE</span><h2>Les créateurs.</h2></div><span class="scl-count">${String(all.length).padStart(2, '0')} PROFIL${all.length > 1 ? 'S' : ''} PUBLIC${all.length > 1 ? 'S' : ''}</span></div>
          ${all.length ? `<div class="scl-creator-toolbar"><label class="scl-creator-search"><span class="sr-only">Rechercher un créateur</span><input type="search" id="sclCreatorSearch" placeholder="Rechercher un créateur ou une création…"></label><span>Profils publiés avec accord</span></div><div class="scl-creator-grid" id="sclCreatorGrid">${all.map(creatorCard).join('')}</div><p class="scl-creator-no-results" id="sclCreatorNoResults" hidden>Aucun profil ne correspond à cette recherche.</p>` : `<div class="scl-empty-creators"><span class="scl-empty-number">01</span><div><h3>Les premiers profils arrivent bientôt.</h3><p>La galerie accueillera uniquement les créateurs dont une création aura été officiellement retenue et qui auront donné leur accord pour publier leur profil.</p></div><a class="scl-text-button" href="#community-design">Proposer une création ↗</a></div>`}
        </section>
        <section class="scl-creators-bottom"><div><span class="eyebrow">YOUR CREATIVITY LEAVES A MARK.</span><h2>La prochaine vision<br>peut être la tienne.</h2><p>Community Design est ouvert aux idées originales. Tu peux commencer à créer librement depuis le Design Studio.</p></div><a class="button" href="#community-design">Entrer dans Community Design ↗</a></section>
      </section>`;

    const grid = $('#sclCreatorGrid', host);
    $('#sclCreatorSearch', host)?.addEventListener('input', event => {
      const query = event.target.value.trim().toLowerCase();
      let visible = 0;
      grid?.querySelectorAll('[data-creator-card]').forEach(card => {
        const match = !query || (card.dataset.search || '').includes(query);
        card.hidden = !match;
        if (match) visible++;
      });
      const noResults = $('#sclCreatorNoResults', host);
      if (noResults) noResults.hidden = visible > 0;
    });
    host.querySelectorAll('[data-creator-toggle]').forEach(button => button.addEventListener('click', () => {
      const detail = host.querySelector(`[data-creator-detail="${CSS.escape(button.dataset.creatorToggle)}"]`);
      if (!detail) return;
      const open = detail.hidden;
      detail.hidden = !open;
      button.setAttribute('aria-expanded', String(open));
      button.textContent = open ? 'Réduire ↑' : 'Découvrir ↗';
    }));
  }


  function setupAwardMotion(host) {
    const page = $('.scl-awards-page', host);
    if (!page) return;

    page.classList.add('scl-awards-motion-ready');
    const revealItems = [
      $('.scl-awards-hero-copy', page),
      $('.scl-awards-trophy-wrap', page),
      $('.scl-award-countdown', page),
      $('.scl-award-calendar', page),
      $('.scl-award-program', page),
      $('.scl-award-main', page),
      $('.scl-award-method', page),
      $('.scl-award-privacy', page),
      $('.scl-award-ceremony-plan', page),
      $('.scl-award-ceremony-live', page),
      $('[data-award-results]', page),
      $('.scl-award-journey', page),
      $('.scl-award-bottom', page)
    ].filter(Boolean);
    revealItems.forEach((item, index) => {
      item.classList.add('scl-award-reveal');
      item.style.setProperty('--scl-reveal-delay', `${Math.min(index * 90, 360)}ms`);
    });

    const reduceMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches === true;
    if (reduceMotion || !('IntersectionObserver' in window)) {
      revealItems.forEach(item => item.classList.add('is-visible'));
      page.classList.add('scl-awards-entered');
    } else {
      const observer = new IntersectionObserver(entries => {
        entries.forEach(entry => {
          if (!entry.isIntersecting) return;
          entry.target.classList.add('is-visible');
          observer.unobserve(entry.target);
        });
      }, { threshold: 0.14, rootMargin: '0px 0px -6% 0px' });
      revealItems.forEach(item => observer.observe(item));
      requestAnimationFrame(() => page.classList.add('scl-awards-entered'));
    }

    const stage = $('.scl-awards-trophy-wrap', page);
    const sculpture = $('.scl-award-trophy', page);
    const finePointer = window.matchMedia?.('(hover: hover) and (pointer: fine)')?.matches === true;
    if (stage && sculpture && finePointer && !reduceMotion) {
      stage.addEventListener('pointermove', event => {
        const bounds = stage.getBoundingClientRect();
        const x = (event.clientX - bounds.left) / bounds.width - 0.5;
        const y = (event.clientY - bounds.top) / bounds.height - 0.5;
        sculpture.style.setProperty('--scl-tilt-x', `${(-y * 5).toFixed(2)}deg`);
        sculpture.style.setProperty('--scl-tilt-y', `${(x * 7).toFixed(2)}deg`);
      }, { passive: true });
      stage.addEventListener('pointerleave', () => {
        sculpture.style.setProperty('--scl-tilt-x', '0deg');
        sculpture.style.setProperty('--scl-tilt-y', '0deg');
      });
    }
  }

  function renderAwards(host) {
    const schedule = getSchedule();
    const finale = dateValue(schedule.finaleAt);
    const resultsReady = Boolean(finale && Date.now() >= finale.getTime() && finalResults());
    const trophy = `<svg class="scl-award-trophy" viewBox="0 0 520 650" role="img" aria-label="Trophée doré SIÈCLE Creator of the Year 2027, sculpture métallique sur socle en marbre noir" xmlns="http://www.w3.org/2000/svg">
      <defs>
        <linearGradient id="sclGold" x1="0" y1="0" x2="1" y2=".18"><stop offset="0" stop-color="#6d3e0a"/><stop offset=".16" stop-color="#f5cb70"/><stop offset=".31" stop-color="#a96819"/><stop offset=".48" stop-color="#fff0ad"/><stop offset=".64" stop-color="#bd7b22"/><stop offset=".82" stop-color="#f4c66b"/><stop offset="1" stop-color="#70400d"/></linearGradient>
        <linearGradient id="sclGoldEdge" x1="0" y1="0" x2="1" y2="0"><stop stop-color="#6b3b0a"/><stop offset=".35" stop-color="#ffe6a0"/><stop offset=".58" stop-color="#a86b20"/><stop offset=".8" stop-color="#fff0b5"/><stop offset="1" stop-color="#6b3b0a"/></linearGradient>
        <linearGradient id="sclMarble" x1="0" y1="0" x2=".92" y2="1"><stop stop-color="#292522"/><stop offset=".28" stop-color="#090909"/><stop offset=".63" stop-color="#171412"/><stop offset="1" stop-color="#030303"/></linearGradient>
        <linearGradient id="sclBaseSide" x1="0" y1="0" x2="0" y2="1"><stop stop-color="#28231d"/><stop offset=".12" stop-color="#090909"/><stop offset=".82" stop-color="#11100e"/><stop offset="1" stop-color="#030303"/></linearGradient>
        <filter id="sclTrophyShadow" x="-40%" y="-30%" width="180%" height="180%"><feGaussianBlur stdDeviation="14"/></filter>
        <filter id="sclGoldGlow" x="-40%" y="-30%" width="180%" height="180%"><feGaussianBlur stdDeviation="5" result="blur"/><feMerge><feMergeNode in="blur"/><feMergeNode in="SourceGraphic"/></feMerge></filter>
      </defs>
      <ellipse cx="260" cy="638" rx="154" ry="13" fill="#000" opacity=".8" filter="url(#sclTrophyShadow)"/>
      <g class="scl-trophy-ribbons" filter="url(#sclGoldGlow)">
        <path class="scl-trophy-ribbon scl-trophy-ribbon-left" d="M254 48 C235 111 184 171 157 226 C125 294 151 343 207 391 C238 417 256 448 250 493 L296 493 C311 443 280 398 244 359 C204 315 184 286 201 239 C219 188 269 139 284 92 Z" fill="url(#sclGold)" stroke="#f9d98e" stroke-opacity=".6" stroke-width="2" stroke-linejoin="round"/>
        <path class="scl-trophy-ribbon scl-trophy-ribbon-right" d="M285 91 C281 158 313 201 347 245 C391 302 377 346 331 390 C300 420 286 453 294 493 L340 493 C337 444 389 405 409 354 C434 289 388 224 347 181 C321 153 319 119 319 66 Z" fill="url(#sclGold)" stroke="#f9d98e" stroke-opacity=".55" stroke-width="2" stroke-linejoin="round"/>
        <path d="M254 50 C222 166 171 225 173 274 C176 330 232 363 264 420" fill="none" stroke="#fff0bd" stroke-opacity=".8" stroke-width="4" stroke-linecap="round"/>
        <path d="M316 83 C300 190 378 238 388 295 C399 344 356 385 317 427" fill="none" stroke="#fff2c7" stroke-opacity=".65" stroke-width="3" stroke-linecap="round"/>
        <path d="M284 112 C267 202 255 280 281 345 C291 370 303 388 311 407" fill="none" stroke="#75450f" stroke-opacity=".8" stroke-width="5" stroke-linecap="round"/>
      </g>
      <path d="M147 495 L373 495 L396 533 L124 533 Z" fill="url(#sclMarble)" stroke="url(#sclGoldEdge)" stroke-width="3"/>
      <path d="M124 533 H396 L376 630 H144 Z" fill="url(#sclBaseSide)" stroke="#77501e" stroke-width="2"/>
      <path d="M136 547 H384 M145 617 H375" stroke="#d5ad66" stroke-opacity=".25" stroke-width="1"/>
      <path d="M159 574 C190 581 208 567 228 574 S265 582 287 573 S330 565 359 575" fill="none" stroke="#b9a17c" stroke-opacity=".16" stroke-width="1.5"/>
      <path d="M174 604 C193 593 208 613 226 602 S259 594 278 605 S320 612 344 598" fill="none" stroke="#b9a17c" stroke-opacity=".12" stroke-width="1"/>
      <path d="M126 533 H394" stroke="#ffe2a0" stroke-width="4"/>
      <text x="260" y="562" text-anchor="middle" fill="#f4cf84" font-size="18" letter-spacing="3" font-family="Georgia,serif">SCL</text>
      <path d="M208 570 H312" stroke="#c58b36" stroke-opacity=".8" stroke-width="1"/>
      <text x="260" y="592" text-anchor="middle" fill="#f6e5c1" font-size="13" letter-spacing="2.1" font-family="Arial,sans-serif">CREATOR</text>
      <text x="260" y="610" text-anchor="middle" fill="#f6e5c1" font-size="13" letter-spacing="2.1" font-family="Arial,sans-serif">OF THE YEAR</text>
      <text x="260" y="628" text-anchor="middle" fill="#d5ad66" font-size="10" letter-spacing="4" font-family="Arial,sans-serif">2027</text>
    </svg>`;
    host.innerHTML = `
      <section class="scl-awards-page">
        <header class="scl-awards-hero">
          <div class="scl-awards-hero-copy"><span class="eyebrow">SIÈCLE · COMMUNITY DESIGN</span><h1>CREATOR<br><em>AWARDS.</em></h1><p>Trois sessions. Trois vêtements issus de la communauté. Trois collections pour la grande finale. Une seule collection remportera le titre Creator of the Year.</p><span class="scl-awards-edition">ÉDITION ${esc(schedule.edition)} · 3 SESSIONS · GRANDE FINALE LE 18.12.${esc(schedule.edition)}</span></div>
          <div class="scl-awards-trophy-wrap"><div class="scl-award-orbit" aria-hidden="true"></div><span class="scl-award-spark scl-award-spark-one" aria-hidden="true"></span><span class="scl-award-spark scl-award-spark-two" aria-hidden="true"></span><div class="scl-trophy-object">${trophy}<span class="scl-trophy-glint" aria-hidden="true"></span></div><span class="scl-trophy-caption">THREE TROPHIES · ONE TITLE · ONE STORY</span></div>
        </header>
        ${renderAwardCountdown(schedule)}
        <section class="scl-award-calendar-link scl-award-reveal"><div><span class="eyebrow">CALENDRIER OFFICIEL · ${esc(schedule.edition)}</span><h2>Toutes les dates, au même endroit.</h2><p>Retrouve les ouvertures, les clôtures des trois sessions et la date de la grande finale dans le calendrier annuel SIÈCLE.</p></div><a class="scl-text-button" href="#events">Consulter le calendrier 2027 ↗</a></section>
        ${renderAnnualProgram(schedule)}
        <section class="scl-award-main"><div class="scl-award-main-copy"><span class="eyebrow">LA DISTINCTION ANNUELLE</span><h2>CREATOR<br>OF THE YEAR.</h2><p>Les trois gagnants des sessions créent chacun une collection complète. La communauté et le jury SIÈCLE désignent ensemble le grand gagnant de l'année.</p><div class="scl-award-pending"><span class="scl-pending-mark">RÉVÉLATION · 18.12.${esc(schedule.edition)}</span><div><strong>Le nom du Creator of the Year reste confidentiel jusqu'à la cérémonie.</strong><p>${esc(formatFinale(schedule.finaleAt, schedule.timezone))} · Remise des trophées et annonce de la collection gagnante.</p></div></div></div><div class="scl-award-quote"><span>01</span><p>« Your creativity leaves a mark. »</p><small>SIÈCLE · COMMUNITY DESIGN</small></div></section>
        <section class="scl-award-method"><div class="scl-section-heading"><div><span class="eyebrow">UNE DÉCISION PARTAGÉE</span><h2>Le résultat, ensemble.</h2></div><p>Le choix final associe la voix de la communauté et le regard du jury SIÈCLE.</p></div><div class="scl-award-score-grid"><article><strong>${Number(schedule.scoring.community || 60)}<small>%</small></strong><h3>La communauté</h3><p>La communauté participe au choix de la collection gagnante.</p></article><article><strong>${Number(schedule.scoring.jury || 40)}<small>%</small></strong><h3>Le jury SIÈCLE</h3><p>Le jury apporte son évaluation créative et professionnelle.</p></article></div></section>
        <section class="scl-award-privacy"><span class="eyebrow">RÈGLE DE CONFIDENTIALITÉ</span><h2>Aucun résultat intermédiaire visible publiquement.</h2><ul><li>Aucun nombre de likes affiché.</li><li>Aucun compteur de votes.</li><li>Aucun classement provisoire.</li><li>Aucune barre de progression.</li><li>Aucun pourcentage indiquant qui est en tête.</li></ul><p>Les créations restent consultables dans la galerie, mais personne ne peut connaître leur position dans la compétition. Le classement et les scores ne seront dévoilés qu'après la grande révélation officielle.</p></section>
        ${renderCeremonyRoadmap(schedule)}
        <section class="scl-award-ceremony-live scl-award-reveal"><div class="scl-award-live-intro"><span class="eyebrow">18 DÉCEMBRE ${esc(schedule.edition)} · 20 H</span><h2>La grande révélation.</h2><p>Le déroulement de la cérémonie pourra être rejoué étape par étape après l'heure officielle, une fois le classement final validé et publié.</p><button class="scl-ceremony-launch" type="button" data-ceremony-start hidden>Entrer dans la cérémonie ↗</button><p class="scl-ceremony-awaiting" data-ceremony-awaiting-results hidden>La cérémonie est passée. Les résultats restent sous vérification et ne sont pas encore publiés.</p></div><div class="scl-ceremony-player" data-ceremony-player hidden></div></section>
        <div data-award-results-host data-ready="${resultsReady ? 'true' : 'false'}">${resultsReady ? renderAwardResults(schedule) : renderAwardResultsPlaceholder(schedule)}</div>
        <section class="scl-award-journey"><div><span class="eyebrow">AU-DELÀ DU TROPHÉE</span><h2>Une histoire<br>qui continue.</h2></div><div class="scl-award-journey-copy"><p>Les créations gagnantes prennent vie avec SIÈCLE : production, commercialisation et mise en lumière des créateurs au sein de la maison.</p><a class="scl-text-button" href="#the-creators">Découvrir The Creators ↗</a></div></section>
        <section class="scl-award-bottom"><span class="eyebrow">YOUR CREATIVITY LEAVES A MARK.</span><h2>La prochaine histoire<br>commence par une idée.</h2><a class="button" href="#community-design">Participer à Community Design ↗</a></section>
      </section>`;
    setupAwardMotion(host);
    setupAwardCountdown(host, schedule);
    setupAwardCeremony(host, schedule);
  }

  function render(host, path) {
    if (!host) return;
    if (path === 'the-creators') renderCreators(host);
    else if (path === 'creator-awards') renderAwards(host);
  }

  window.SCLCreatorsPages = { render };
})();
