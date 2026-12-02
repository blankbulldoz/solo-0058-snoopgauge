export const get = id => document.getElementById(id);

export function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

export function notice(target, message = '') {
  target.textContent = message;
  target.hidden = !message;
}

export function table(headers, rows) {
  if (!rows.length) return el('p', '当前条件下没有记录', 'empty');
  const result = el('table', undefined, 'records');
  const headings = result.createTHead().insertRow();
  headers.forEach(heading => {
    const cell = el('th', heading);
    cell.scope = 'col';
    headings.append(cell);
  });
  const body = result.createTBody();
  for (const row of rows) {
    const tr = body.insertRow();
    tr.classList.toggle('selected', Boolean(row.selected));
    for (const value of row.cells) tr.insertCell().append(value ?? '—');
  }
  return result;
}

export function rowButton(value, action, selected = false) {
  const link = el('button', value, 'row-link mono');
  link.setAttribute('aria-pressed', String(selected));
  link.addEventListener('click', action);
  return link;
}
