function addExpenseBox() {
  var container = document.getElementById('expense-boxes');
  var newBox = container.firstElementChild.cloneNode(true);
  newBox.querySelectorAll('input').forEach(function(el) { el.value = ''; });
  container.appendChild(newBox);
  updateNumbers();
  newBox.querySelector('select').focus();
}
function removeExpenseBox(btn) {
  var container = document.getElementById('expense-boxes');
  if (container.children.length > 1) {
    btn.closest('.expense-box').remove();
    updateNumbers();
  }
}
function updateNumbers() {
  var boxes = document.querySelectorAll('#expense-boxes .expense-box');
  boxes.forEach(function(box, i) {
    box.querySelector('.box-number').textContent = 'Voce ' + (i + 1);
    var button = box.querySelector('.remove-btn');
    button.disabled = boxes.length === 1;
    button.setAttribute('aria-label', 'Rimuovi voce ' + (i + 1));
  });
}
(function() {
  var histories = JSON.parse(document.getElementById('category-history-data').textContent);
  var panel = document.getElementById('category-popover');
  var body = panel.querySelector('.category-popover-body');
  var active = null, timer;
  function close() {
    clearTimeout(timer);
    panel.hidden = true;
    if (active) active.setAttribute('aria-expanded', 'false');
    active = null;
  }
  function scheduleClose() {
    clearTimeout(timer);
    timer = setTimeout(function() {
      if (!panel.contains(document.activeElement) && document.activeElement !== active) close();
    }, 180);
  }
  function position() {
    if (!active) return;
    var rect = active.getBoundingClientRect();
    var width = panel.offsetWidth, height = panel.offsetHeight;
    panel.style.left = Math.max(12, Math.min(rect.left, window.innerWidth - width - 12)) + 'px';
    var top = rect.bottom + 8;
    if (top + height > window.innerHeight - 12) top = rect.top - height - 8;
    panel.style.top = Math.max(12, Math.min(top, window.innerHeight - height - 12)) + 'px';
  }
  function show(button) {
    clearTimeout(timer);
    if (active && active !== button) active.setAttribute('aria-expanded', 'false');
    active = button;
    button.setAttribute('aria-expanded', 'true');
    var category = button.dataset.category;
    document.getElementById('category-popover-title').textContent = category.replace(/_/g, ' ');
    body.replaceChildren();
    var entries = histories[category] || [];
    if (!entries.length) {
      var empty = document.createElement('p');
      empty.className = 'muted';
      empty.textContent = 'Nessun movimento in questa categoria per il mese selezionato.';
      body.appendChild(empty);
    }
    entries.forEach(function(entry) {
      var row = document.createElement('div');
      row.className = 'popover-transaction';
      var detail = document.createElement('div');
      var note = document.createElement('p');
      note.textContent = entry.note || 'Senza nota';
      var date = document.createElement('small');
      date.className = 'muted';
      date.textContent = entry.timestamp.slice(8, 10) + '/' + entry.timestamp.slice(5, 7) + ' · ' + entry.timestamp.slice(11, 16) + (entry.is_default ? ' · Default' : '');
      detail.append(note, date);
      var amount = document.createElement('strong');
      amount.textContent = '€ ' + entry.amount.toFixed(2);
      row.append(detail, amount);
      body.appendChild(row);
    });
    panel.hidden = false;
    position();
  }
  document.querySelectorAll('.category-trigger').forEach(function(button) {
    button.addEventListener('mouseenter', function() { show(button); });
    button.addEventListener('mouseleave', scheduleClose);
    button.addEventListener('focus', function() { show(button); });
    button.addEventListener('blur', scheduleClose);
    button.addEventListener('click', function() { show(button); });
  });
  panel.addEventListener('mouseenter', function() { clearTimeout(timer); });
  panel.addEventListener('mouseleave', scheduleClose);
  panel.addEventListener('focusout', scheduleClose);
  panel.querySelector('.popover-close').addEventListener('click', close);
  document.addEventListener('keydown', function(e) {
    if (e.key === 'Escape' && active) {
      var trigger = active;
      trigger.focus();
      close();
    }
  });
  document.addEventListener('click', function(e) {
    if (!panel.contains(e.target) && !e.target.closest('.category-trigger')) close();
  });
  window.addEventListener('resize', position);
  window.addEventListener('scroll', function(e) { if (!panel.contains(e.target)) close(); }, true);
  var table = document.getElementById('category-table-scroll');
  var toggle = document.getElementById('toggle-category-table');
  toggle.addEventListener('click', function() {
    var expanded = toggle.getAttribute('aria-expanded') !== 'true';
    toggle.setAttribute('aria-expanded', String(expanded));
    table.classList.toggle('show-all', expanded);
    toggle.querySelector('.expand-label').hidden = expanded;
    toggle.querySelector('.collapse-label').hidden = !expanded;
    toggle.querySelector('[aria-hidden="true"]').textContent = expanded ? '⌃' : '⌄';
  });
  updateNumbers();
})();
