/* Bascule clair / sombre de la page de connexion ReLoop Market. Aucune donnée n'est envoyée : le choix est mémorisé dans le navigateur (localStorage, en essai/erreur). */
(function () {
  var KEY = 'reloop-theme';
  var root = document.documentElement;
  var media = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;
  function stored() { try { var v = window.localStorage.getItem(KEY); return v === 'light' || v === 'dark' ? v : null; } catch (e) { return null; } }
  function current() { return stored() || (media && media.matches ? 'dark' : 'light'); }
  function apply(theme, animate) {
    if (animate && !(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches)) {
      root.classList.add('rl-theme-anim');
      setTimeout(function () { root.classList.remove('rl-theme-anim'); }, 400);
    }
    root.setAttribute('data-theme', theme);
    root.classList.toggle('pf-v5-theme-dark', theme === 'dark');
    var b = document.getElementById('rl-theme-toggle');
    if (b) {
      b.setAttribute('aria-pressed', theme === 'dark' ? 'true' : 'false');
      var en = (root.lang || '').indexOf('en') === 0;   // langue choisie par Keycloak (ui_locales transmis par l'application)
      b.setAttribute('aria-label', theme === 'dark' ? (en ? 'Switch to light theme' : 'Passer au thème clair') : (en ? 'Switch to dark theme' : 'Passer au thème sombre'));
      b.querySelector('span').textContent = theme === 'dark' ? (en ? 'Dark theme' : 'Thème sombre') : (en ? 'Light theme' : 'Thème clair');
      b.querySelector('svg').innerHTML = theme === 'dark'
        ? '<circle cx="12" cy="12" r="4"></circle><line x1="12" y1="2" x2="12" y2="4"></line><line x1="12" y1="20" x2="12" y2="22"></line><line x1="2" y1="12" x2="4" y2="12"></line><line x1="20" y1="12" x2="22" y2="12"></line><line x1="4.9" y1="4.9" x2="6.3" y2="6.3"></line><line x1="17.7" y1="17.7" x2="19.1" y2="19.1"></line><line x1="4.9" y1="19.1" x2="6.3" y2="17.7"></line><line x1="17.7" y1="6.3" x2="19.1" y2="4.9"></line>'
        : '<path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"></path>';
    }
  }
  apply(current(), false);
  function mount() {
    if (document.getElementById('rl-theme-toggle')) return;
    var b = document.createElement('button');
    b.id = 'rl-theme-toggle';
    b.type = 'button';
    b.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"></svg><span></span>';
    b.addEventListener('click', function () {
      var next = current() === 'dark' ? 'light' : 'dark';
      try { window.localStorage.setItem(KEY, next); } catch (e) { /* choix non mémorisé */ }
      apply(next, true);
    });
    document.body.appendChild(b);
    apply(current(), false);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mount); else mount();
  if (media && media.addEventListener) media.addEventListener('change', function () { if (!stored()) apply(current(), true); });
})();
