/*
 * "Draft with AI" on the create-event page: sends the description to the server and fills the form with the
 * reply. Nothing is saved until the organizer submits the form, which is validated as usual.
 */
(function () {
  'use strict';

  var panel = document.querySelector('[data-ai-draft]');
  if (!panel || !window.fetch) return;

  var form = document.querySelector('form[enctype="multipart/form-data"]');
  var prompt = panel.querySelector('[data-ai-prompt]');
  var run = panel.querySelector('[data-ai-run]');
  var status = panel.querySelector('[data-ai-status]');
  var csrf = form && form.querySelector('input[name="csrfmiddlewaretoken"]');
  if (!form || !prompt || !run || !csrf) return;

  function say(text, isError) {
    status.textContent = text;
    status.classList.toggle('text-rose-600', !!isError);
    status.classList.toggle('text-slate-600', !isError);
  }

  function fill(fields) {
    Object.keys(fields).forEach(function (name) {
      var input = form.querySelector('[name="' + name + '"]');
      if (!input) return;
      input.value = fields[name];
      input.dispatchEvent(new Event('input', { bubbles: true }));
    });
  }

  function generate() {
    var text = prompt.value.trim();
    if (!text) { say('Describe your event first.', true); prompt.focus(); return; }
    run.disabled = true;
    run.classList.add('opacity-60', 'cursor-wait');
    say('Drafting…', false);

    var body = new FormData();
    body.append('prompt', text);
    body.append('csrfmiddlewaretoken', csrf.value);

    fetch(panel.getAttribute('data-url'), { method: 'POST', body: body, credentials: 'same-origin' })
      .then(function (response) {
        return response.json().catch(function () { return {}; }).then(function (data) {
          if (!response.ok || !data.fields) throw new Error(data.error || 'Could not draft the event. Try again.');
          return data.fields;
        });
      })
      .then(function (fields) {
        fill(fields);
        say(fields.start_time ? 'Draft filled in. Check the details and times (UTC), then create the event.'
                              : 'Draft filled in, but no usable date came back. Set the times yourself.', false);
      })
      .catch(function (error) { say(error.message, true); })
      .then(function () {
        run.disabled = false;
        run.classList.remove('opacity-60', 'cursor-wait');
      });
  }

  run.addEventListener('click', generate);
  prompt.addEventListener('keydown', function (event) {
    if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) { event.preventDefault(); generate(); }
  });
})();
