/* Trial: a short welcome splash on the events page, once per tab. Add ?splash to the URL to replay it. */
(function () {
  'use strict';

  // Moving around the site (filters, chips, calendar, pagination) never replays it, even if ?splash is still
  // in a link: only an entry from outside the site (typed URL, new tab, other site) can show it.
  var inSite = false;
  try { inSite = !!document.referrer && new URL(document.referrer).origin === window.location.origin; } catch (e) { /* ignore */ }
  if (inSite) return;

  var replay = new URLSearchParams(window.location.search).has('splash');
  try {
    if (!replay && sessionStorage.getItem('eventhub-splash')) return;
    sessionStorage.setItem('eventhub-splash', '1');
  } catch (e) { /* storage blocked: just show it */ }
  if (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;

  var style = document.createElement('style');
  style.textContent = [
    '.eh-splash{position:fixed;inset:0;z-index:2000;display:flex;flex-direction:column;align-items:center;justify-content:center;overflow:hidden;background:#0f0e1a;color:#fff;animation:eh-out .5s ease 1.7s forwards;cursor:pointer}',
    '.eh-glow{position:absolute;width:26rem;height:26rem;border-radius:50%;filter:blur(90px);opacity:.55;animation:eh-drift 2.2s ease-in-out infinite alternate}',
    '.eh-logo{position:relative;width:5rem;height:5rem;animation:eh-pop .6s cubic-bezier(.2,1.4,.4,1) both}',
    '.eh-title{position:relative;margin-top:1.25rem;font-size:1.5rem;font-weight:700;animation:eh-up .5s ease .25s both}',
    '.eh-sub{position:relative;margin-top:.25rem;opacity:.7;animation:eh-up .5s ease .45s both}',
    '@keyframes eh-pop{from{transform:scale(.4);opacity:0}to{transform:scale(1);opacity:1}}',
    '@keyframes eh-up{from{transform:translateY(12px);opacity:0}}',
    '@keyframes eh-drift{from{transform:translate(-3rem,-2rem)}to{transform:translate(3rem,2rem)}}',
    '@keyframes eh-out{to{opacity:0;visibility:hidden}}'
  ].join('');

  var splash = document.createElement('div');
  splash.className = 'eh-splash';
  splash.setAttribute('aria-hidden', 'true');
  // Static markup only, nothing here comes from users.
  splash.innerHTML =
    '<div class="eh-glow" style="background:#4f46e5;margin:-8rem 0 0 -8rem"></div>' +
    '<div class="eh-glow" style="background:#db2777;margin:6rem 0 0 10rem;animation-delay:-1s"></div>' +
    '<svg class="eh-logo" viewBox="20 16 64 64"><rect x="20" y="16" width="64" height="64" rx="16" fill="#4f46e5"/>' +
    '<path d="M52 48L38 36M52 48L68 38M52 48L50 66" stroke="#fff" stroke-width="4"/>' +
    '<g fill="#fff"><circle cx="52" cy="48" r="9"/><circle cx="38" cy="36" r="6"/><circle cx="68" cy="38" r="6"/><circle cx="50" cy="66" r="6"/></g></svg>' +
    '<div class="eh-title">Welcome to EventHub</div>' +
    '<div class="eh-sub">Technical events &amp; conferences</div>';

  function remove() { splash.remove(); style.remove(); }
  splash.addEventListener('click', remove);
  splash.addEventListener('animationend', function (e) { if (e.animationName === 'eh-out') remove(); });

  document.head.appendChild(style);
  document.body.appendChild(splash);
})();
