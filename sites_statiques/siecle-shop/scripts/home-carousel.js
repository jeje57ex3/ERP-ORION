(() => {
  'use strict';
  const carousel = document.getElementById('campaignCarousel');
  if (!carousel) return;

  const slides = Array.from(carousel.querySelectorAll('[data-campaign-slide]'));
  const dots = Array.from(carousel.querySelectorAll('[data-campaign-go]'));
  const current = carousel.querySelector('#campaignCurrent');
  const previous = carousel.querySelector('[data-campaign-prev]');
  const next = carousel.querySelector('[data-campaign-next]');
  if (slides.length < 2) return;

  const intervalMs = 7000;
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
  let activeIndex = 0;
  let timer = null;
  let paused = false;

  function show(index) {
    activeIndex = (index + slides.length) % slides.length;
    slides.forEach((slide, i) => {
      const active = i === activeIndex;
      slide.classList.toggle('is-active', active);
      slide.setAttribute('aria-hidden', String(!active));
      slide.inert = !active;
    });
    dots.forEach((dot, i) => {
      const active = i === activeIndex;
      dot.classList.toggle('is-active', active);
      dot.setAttribute('aria-current', String(active));
    });
    if (current) current.textContent = String(activeIndex + 1).padStart(2, '0');
  }

  function stopTimer() {
    if (timer !== null) window.clearInterval(timer);
    timer = null;
  }

  function startTimer() {
    stopTimer();
    if (paused || reducedMotion.matches || document.hidden) return;
    timer = window.setInterval(() => show(activeIndex + 1), intervalMs);
  }

  function move(index) {
    show(index);
    startTimer();
  }

  previous?.addEventListener('click', () => move(activeIndex - 1));
  next?.addEventListener('click', () => move(activeIndex + 1));
  dots.forEach(dot => dot.addEventListener('click', () => move(Number(dot.dataset.campaignGo))));

  carousel.addEventListener('mouseenter', () => { paused = true; stopTimer(); });
  carousel.addEventListener('mouseleave', () => { paused = false; startTimer(); });
  carousel.addEventListener('focusin', () => { paused = true; stopTimer(); });
  carousel.addEventListener('focusout', event => {
    if (!carousel.contains(event.relatedTarget)) { paused = false; startTimer(); }
  });
  carousel.addEventListener('keydown', event => {
    if (event.key === 'ArrowLeft') { event.preventDefault(); move(activeIndex - 1); }
    if (event.key === 'ArrowRight') { event.preventDefault(); move(activeIndex + 1); }
  });
  document.addEventListener('visibilitychange', startTimer);
  reducedMotion.addEventListener?.('change', startTimer);
  window.addEventListener('pagehide', stopTimer);

  show(0);
  startTimer();
})();
