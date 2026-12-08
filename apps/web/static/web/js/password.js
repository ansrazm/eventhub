// Progressive enhancement: show/hide toggle on password inputs and a live checklist on sign-up.
(function () {
  var template = document.getElementById('eye-template');
  document.querySelectorAll('input[type=password]').forEach(function (input) {
    var wrap = document.createElement('div');
    wrap.className = 'relative';
    input.parentNode.insertBefore(wrap, input);
    wrap.appendChild(input);
    input.style.paddingRight = '2.75rem';
    var button = template.content.firstElementChild.cloneNode(true);
    wrap.appendChild(button);
    button.addEventListener('click', function () {
      var show = input.type === 'password';
      input.type = show ? 'text' : 'password';
      button.setAttribute('aria-pressed', String(show));
      button.setAttribute('aria-label', show ? 'Hide password' : 'Show password');
      button.querySelector('[data-slash]').style.display = show ? '' : 'none';
    });
  });

  var list = document.querySelector('[data-password-rules]');
  var first = document.getElementById('id_password1');
  var second = document.getElementById('id_password2');
  if (!list || !first || !second) return;
  var rules = {
    length: function (v) { return v.length >= 8; },
    numeric: function (v) { return v !== '' && !/^\d+$/.test(v); },
    match: function (v) { return v !== '' && v === second.value; }
  };
  function update() {
    list.querySelectorAll('[data-rule]').forEach(function (item) {
      var ok = rules[item.dataset.rule](first.value);
      item.style.color = ok ? '#047857' : '';
      item.querySelector('[data-mark]').textContent = ok ? '✓' : '○';
    });
  }
  first.addEventListener('input', update);
  second.addEventListener('input', update);
})();
