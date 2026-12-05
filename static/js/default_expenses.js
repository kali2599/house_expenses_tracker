(() => {
  const form = document.getElementById('default-expenses-form');
  if (!form) return;
  const rows = document.getElementById('default-expense-rows');
  const empty = document.getElementById('default-empty');
  const displayMonth = value => {
    const [year, month] = value.split('-');
    return `${month}/${year}`;
  };
  function update(row) {
    const start = row.querySelector('[name="start[]"]');
    const end = row.querySelector('[name="end[]"]');
    const limited = row.querySelector('.default-duration').value === 'limited';
    row.querySelector('.default-end').hidden = !limited;
    end.required = limited;
    if (!limited) end.value = '';

    end.setCustomValidity(end.value && start.value && end.value < start.value
      ? 'La scadenza deve essere successiva o uguale al mese iniziale.' : '');
    row.querySelector('.default-validity').textContent =
      (start.value ? `Dal ${displayMonth(start.value)}` : 'Dal prossimo mese (regola esistente)') +
      (limited ? (end.value ? ` al ${displayMonth(end.value)} (incluso)` : ' · scegli una scadenza') : ' · senza scadenza');
  }
  rows.querySelectorAll('.default-expense-row').forEach(update);
  rows.querySelectorAll('.default-month-menu').forEach(menu => { menu.dataset.previous = menu.value; });
  rows.addEventListener('change', event => {
    const menu = event.target;
    if (menu.matches('.default-month-menu')) {
      if (menu.value === '__more__') {
        const lastYear = Number(menu.dataset.lastYear);
        const nextLastYear = Math.min(lastYear + 10, 9999);
        const more = menu.querySelector('[value="__more__"]');
        const formatter = new Intl.DateTimeFormat('it-IT', { month: 'long' });
        for (let year = lastYear + 1; year <= nextLastYear; year++) {
          const group = document.createElement('optgroup');
          group.label = String(year);
          for (let month = 1; month <= 12; month++) {
            const name = formatter.format(new Date(year, month - 1, 1));
            group.append(new Option(`${name[0].toUpperCase()}${name.slice(1)} ${year}`,
              `${year}-${String(month).padStart(2, '0')}`));
          }
          menu.insertBefore(group, more);
        }
        menu.dataset.lastYear = String(nextLastYear);
        menu.value = menu.dataset.previous || '';
        if (nextLastYear === 9999) more.remove();
      } else {
        menu.dataset.previous = menu.value;
      }
    }
    update(menu.closest('.default-expense-row'));
  });
  rows.addEventListener('click', event => {
    if (!event.target.closest('.default-remove')) return;
    const row = event.target.closest('.default-expense-row');
    const next = row.nextElementSibling || row.previousElementSibling;
    row.remove();
    empty.hidden = !!rows.children.length;
    (next ? next.querySelector('input:not([type="hidden"]), select') : document.getElementById('add-default-expense')).focus();
  });
  document.getElementById('add-default-expense').addEventListener('click', () => {
    const fragment = document.getElementById('default-expense-template').content.cloneNode(true);
    rows.append(fragment);
    empty.hidden = true;
    rows.lastElementChild.querySelectorAll('.default-month-menu').forEach(menu => { menu.dataset.previous = menu.value; });
    update(rows.lastElementChild);
    rows.lastElementChild.querySelector('select').focus();
  });
})();
