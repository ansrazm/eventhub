/*
 * Event list filters: city dropdown applies on change, and the search box suggests events as you type.
 * Everything here is progressive enhancement: without JS the Filter button and Enter still submit the form.
 */
(function () {
  'use strict';

  var form = document.querySelector('[data-event-search]');
  if (!form) return;

  var input = form.querySelector('input[name="q"]');
  var city = form.querySelector('select[name="city"]');
  var when = form.querySelector('input[name="when"]');
  var date = form.querySelector('input[name="date"]');
  var list = form.querySelector('[data-suggestions]');
  var live = form.querySelector('[data-suggestions-live]');
  var url = form.getAttribute('data-suggest-url');

  var MIN_CHARS = 2;
  var DELAY_MS = 200;
  var timer = null;
  var controller = null;
  var options = [];
  var active = -1;

  function submit() {
    if (form.requestSubmit) form.requestSubmit();
    else form.submit();
  }

  if (city) city.addEventListener('change', submit);
  if (!input || !list || !url || !window.fetch || !window.URLSearchParams) return;

  input.setAttribute('role', 'combobox');
  input.setAttribute('aria-autocomplete', 'list');
  input.setAttribute('aria-expanded', 'false');
  input.setAttribute('aria-controls', list.id);

  function isOpen() { return !list.hidden; }

  function close() {
    list.hidden = true;
    input.setAttribute('aria-expanded', 'false');
    input.removeAttribute('aria-activedescendant');
    setActive(-1);
  }

  function open() {
    list.hidden = false;
    input.setAttribute('aria-expanded', 'true');
  }

  function setActive(index) {
    options.forEach(function (li, i) {
      var on = i === index;
      li.setAttribute('aria-selected', on ? 'true' : 'false');
      li.classList.toggle('bg-indigo-50', on);
    });
    active = index;
    if (index >= 0) {
      input.setAttribute('aria-activedescendant', options[index].id);
      options[index].scrollIntoView({ block: 'nearest' });
    } else {
      input.removeAttribute('aria-activedescendant');
    }
  }

  function text(tag, className, value) {
    var el = document.createElement(tag);
    el.className = className;
    el.textContent = value; // textContent only: event titles are user content
    return el;
  }

  // Like text(), with every occurrence of the query wrapped in <mark>.
  function highlighted(tag, className, value, q) {
    var el = text(tag, className, '');
    var lower = value.toLowerCase();
    var needle = q.toLowerCase();
    var from = 0;
    var at = lower.indexOf(needle);
    while (needle && at !== -1) {
      el.appendChild(document.createTextNode(value.slice(from, at)));
      el.appendChild(text('mark', 'bg-transparent font-bold text-indigo-600', value.slice(at, at + q.length)));
      from = at + q.length;
      at = lower.indexOf(needle, from);
    }
    el.appendChild(document.createTextNode(value.slice(from)));
    return el;
  }

  function option(id, href, children) {
    var li = document.createElement('li');
    li.id = id;
    li.setAttribute('role', 'option');
    li.setAttribute('aria-selected', 'false');
    var a = document.createElement('a');
    a.href = href;
    a.tabIndex = -1;
    a.className = 'flex items-center gap-3 px-4 py-2.5 hover:bg-slate-50';
    children.forEach(function (child) { a.appendChild(child); });
    li.appendChild(a);
    return li;
  }

  function allResultsUrl() {
    var params = new URLSearchParams(new FormData(form));
    Array.from(params.keys()).forEach(function (key) {
      if (!params.get(key)) params.delete(key);
    });
    var qs = params.toString();
    return window.location.pathname + (qs ? '?' + qs : '');
  }

  function render(data) {
    list.textContent = '';
    options = [];
    active = -1;
    input.removeAttribute('aria-activedescendant');

    if (!data.results.length) {
      var empty = document.createElement('li');
      empty.setAttribute('role', 'presentation');
      empty.className = 'px-4 py-3 text-sm text-slate-500';
      empty.textContent = 'No events match “' + data.q + '”.';
      list.appendChild(empty);
      if (live) live.textContent = 'No suggestions.';
      open();
      return;
    }

    data.results.forEach(function (r, i) {
      var meta = r.date + (r.place ? ' · ' + r.place : '');
      var thumb = document.createElement(r.image ? 'img' : 'span');
      thumb.className = 'h-11 w-11 shrink-0 rounded-lg bg-indigo-100 object-cover';
      if (r.image) {
        thumb.src = r.image;
        thumb.alt = '';
      }
      var body = text('span', 'min-w-0', '');
      body.appendChild(highlighted('span', 'block text-sm font-medium text-slate-900', r.title, data.q));
      body.appendChild(highlighted('span', 'block text-xs text-slate-500', meta, data.q));
      if (r.match) body.appendChild(highlighted('span', 'block truncate text-xs text-slate-500', r.match, data.q));
      options.push(option('event-suggestion-' + i, r.url, [thumb, body]));
    });
    var more = data.total > data.results.length
      ? 'See all ' + data.total + ' results for “' + data.q + '”'
      : 'See results for “' + data.q + '”';
    options.push(option('event-suggestion-all', allResultsUrl(), [
      text('span', 'block text-sm font-medium text-indigo-600', more + ' →'),
    ]));
    options.forEach(function (li) { list.appendChild(li); });
    if (live) live.textContent = data.results.length + ' suggestion' + (data.results.length === 1 ? '' : 's') + ' available.';
    open();
  }

  function fetchSuggestions(q) {
    if (controller) controller.abort();
    controller = new AbortController();
    var params = new URLSearchParams({ q: q });
    if (city && city.value) params.set('city', city.value);
    if (when && when.value) params.set('when', when.value);
    if (date && date.value) params.set('date', date.value);
    fetch(url + '?' + params.toString(), {
      signal: controller.signal,
      credentials: 'same-origin',
      headers: { Accept: 'application/json' },
    })
      .then(function (res) { return res.ok ? res.json() : Promise.reject(new Error('bad status')); })
      .then(function (data) {
        if (input.value.trim() === q) render(data); // ignore answers for text that was edited since
      })
      .catch(function () { /* aborted or offline: the plain Filter button still works */ });
  }

  input.addEventListener('input', function () {
    window.clearTimeout(timer);
    var q = input.value.trim();
    if (q.length < MIN_CHARS) {
      if (controller) controller.abort();
      close();
      return;
    }
    timer = window.setTimeout(function () { fetchSuggestions(q); }, DELAY_MS);
  });

  input.addEventListener('focus', function () {
    if (options.length && input.value.trim().length >= MIN_CHARS) open();
  });

  input.addEventListener('keydown', function (e) {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      if (!options.length) return;
      e.preventDefault();
      if (!isOpen()) open();
      var step = e.key === 'ArrowDown' ? 1 : -1;
      setActive(active === -1 ? (step === 1 ? 0 : options.length - 1) : (active + step + options.length) % options.length);
    } else if (e.key === 'Enter') {
      if (isOpen() && active >= 0) {
        e.preventDefault();
        window.location.href = options[active].querySelector('a').href;
      }
    } else if (e.key === 'Escape') {
      if (isOpen()) {
        e.preventDefault(); // keep the text: the search field would otherwise clear itself
        close();
      }
    } else if (e.key === 'Tab') {
      close();
    }
  });

  // Keep focus in the input while a suggestion is pressed, so the click still lands.
  list.addEventListener('mousedown', function (e) { e.preventDefault(); });

  document.addEventListener('click', function (e) {
    if (!list.parentNode.contains(e.target)) close();
  });

  form.addEventListener('submit', function () {
    window.clearTimeout(timer);
    if (controller) controller.abort();
    close();
  });
})();
