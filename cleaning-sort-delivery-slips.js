(() => {
  'use strict';

  const $ = (sel) => document.querySelector(sel);
  const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (ch) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[ch]));

  const SLIP_TITLES = ['売上伝票', '受領書', '納品書'];
  const ISSUER_NAME = '株式会社　エンパイアー　札幌発寒支店';
  const ISSUER_ADDRESS = '札幌市西区発寒16条2丁目3番30　TEL(011)215-5703';
  const VERTICAL_NOTE = '左記の通り納品しますので御引合わせ願います。';
  const LEFT_ROWS = 5;
  const RIGHT_ITEM_ROWS = 4;
  const PAGE_ITEMS = LEFT_ROWS + RIGHT_ITEM_ROWS;

  let listRows = [];
  let selectedKey = null;
  let detail = null;

  function todayValue() {
    const now = new Date();
    const month = String(now.getMonth() + 1).padStart(2, '0');
    const day = String(now.getDate()).padStart(2, '0');
    return now.getFullYear() + '-' + month + '-' + day;
  }

  function validDate(value) {
    const text = String(value || '').trim();
    if (!/^\d{4}-\d{2}-\d{2}$/.test(text)) return false;
    const parts = text.split('-').map(Number);
    const parsed = new Date(parts[0], parts[1] - 1, parts[2]);
    return parsed.getFullYear() === parts[0]
      && parsed.getMonth() === parts[1] - 1
      && parsed.getDate() === parts[2];
  }

  function showMessage(text, kind) {
    const node = $('#cs-message');
    node.textContent = text || '';
    node.className = kind || '';
  }

  function searchValue() {
    return String($('#cs-delivery-search').value || '').trim();
  }

  function visibleRows() {
    const query = searchValue();
    if (!query) return listRows.slice();
    return listRows.filter((row) => (
      String(row.customer_name || '').includes(query)
      || String(row.party_name || '').includes(query)
      || String(row.site_name || '').includes(query)
      || String(row.department || '').includes(query)
    ));
  }

  function rowKey(row) {
    if (row && row.slip_key) return String(row.slip_key);
    return String(row.confirmation_id) + ':' + String(row.site_id || '') + ':' + String(row.department || '');
  }

  function checkedKeys() {
    return [...document.querySelectorAll('#cs-delivery-rows input[data-row-key]:checked')]
      .map((input) => input.dataset.rowKey);
  }

  function fillCellTitles(root) {
    if (!root) return;
    const table = root.closest('table.cs-fit-table') || root;
    table.querySelectorAll('th,td').forEach((cell) => {
      if (cell.textContent) cell.title = cell.textContent;
    });
  }

  function spacedTitle(title) {
    return String(title || '').split('').join(' ');
  }

  function slashDate(value) {
    const text = String(value || '').trim();
    if (/^\d{4}-\d{2}-\d{2}$/.test(text)) return text.replace(/-/g, '/');
    return text;
  }

  function formatNumber(value) {
    if (value === '' || value == null) return '';
    const number = Number(value);
    if (!Number.isFinite(number)) return '';
    return String(number);
  }

  function siteLabel(row) {
    return row.site_name || '拠点未設定';
  }

  function renderList() {
    const body = $('#cs-delivery-rows');
    const empty = $('#cs-delivery-empty');
    const rows = visibleRows();
    body.innerHTML = rows.map((row) => (
      '<tr class="cs-delivery-row' + (selectedKey === rowKey(row) ? ' is-current' : '') + '" data-confirmation-id="' + esc(row.confirmation_id) + '" data-site-id="' + esc(row.site_id || '') + '" data-department="' + esc(row.department || '') + '" data-row-key="' + esc(rowKey(row)) + '">'
      + '<td class="cs-delivery-check"><input type="checkbox" data-row-key="' + esc(rowKey(row)) + '" data-confirmation-id="' + esc(row.confirmation_id) + '"></td>'
      + '<td>' + esc(row.customer_name || '') + '</td>'
      + '<td>' + esc(siteLabel(row)) + '</td>'
      + '<td>' + esc(row.department || '') + '</td>'
      + '<td>' + esc(row.outbound_count) + '</td>'
      + '</tr>'
    )).join('');
    fillCellTitles(body);
    empty.hidden = !!rows.length;
  }

  function renderDetail() {
    const section = $('#cs-delivery-detail');
    const body = $('#cs-delivery-detail-rows');
    const empty = $('#cs-delivery-detail-empty');
    if (!detail) {
      section.hidden = true;
      body.innerHTML = '';
      return;
    }
    section.hidden = false;
    const rows = detail.rows || [];
    body.innerHTML = rows.map((row) => (
      '<tr>'
      + '<td>' + esc(row.barcode || '') + '</td>'
      + '<td>' + esc(row.department || '') + '</td>'
      + '<td>' + esc(row.wearer_name || '') + '</td>'
      + '<td>' + esc(row.product_name || '') + '</td>'
      + '<td>' + esc(row.size || '') + '</td>'
      + '<td>' + esc(row.direction || '') + '</td>'
      + '</tr>'
    )).join('');
    fillCellTitles(body);
    empty.hidden = !!rows.length;
  }

  function blankUnderline(value) {
    return '<span class="cs-slip-blank">' + esc(value || '') + '</span>';
  }

  function itemCells(line) {
    if (!line) return '<td></td><td></td><td></td><td></td>';
    return '<td>' + esc(line.product_name || '') + '</td>'
      + '<td class="cs-slip-num">' + esc(formatNumber(line.quantity)) + '</td>'
      + '<td class="cs-slip-num">' + esc(formatNumber(line.unit_price)) + '</td>'
      + '<td class="cs-slip-num">' + esc(formatNumber(line.amount)) + '</td>';
  }

  function leftTable(lines) {
    const head = '<tr><th>品　　名</th><th>数 量</th><th>単　価</th><th>金額（円）：税別</th></tr>';
    const rows = [];
    for (let i = 0; i < LEFT_ROWS; i += 1) {
      rows.push('<tr>' + itemCells(lines[i]) + '</tr>');
    }
    return '<table><thead>' + head + '</thead><tbody>' + rows.join('') + '</tbody></table>';
  }

  function rightTable(lines, totals) {
    const head = '<tr><th>品　　名</th><th>数 量</th><th>単　価</th><th>金額（円）：税別</th></tr>';
    const rows = [];
    for (let i = 0; i < RIGHT_ITEM_ROWS; i += 1) {
      rows.push('<tr>' + itemCells(lines[i]) + '</tr>');
    }
    if (totals) {
      rows.push(
        '<tr class="cs-slip-total-row"><td>合　計</td>'
        + '<td class="cs-slip-num">' + esc(formatNumber(totals.quantity)) + '</td>'
        + '<td></td>'
        + '<td class="cs-slip-num">' + esc(formatNumber(totals.amount)) + '</td></tr>'
      );
    } else {
      rows.push('<tr class="cs-slip-total-row"><td>合　計</td><td></td><td></td><td></td></tr>');
    }
    return '<table><thead>' + head + '</thead><tbody>' + rows.join('') + '</tbody></table>';
  }

  function slipPages(lines) {
    const items = Array.isArray(lines) ? lines : [];
    if (!items.length) return [[]];
    const pages = [];
    for (let i = 0; i < items.length; i += PAGE_ITEMS) {
      pages.push(items.slice(i, i + PAGE_ITEMS));
    }
    return pages;
  }

  function slipCopy(title, row, pageLines, pageNo, pageCount, showTotals) {
    const rightNote = title === '受領書'
      ? '<div class="cs-slip-note-box cs-slip-stamp">受領印</div>'
      : '<div class="cs-slip-note-box">摘要</div>';
    const leftLines = pageLines.slice(0, LEFT_ROWS);
    const rightLines = pageLines.slice(LEFT_ROWS, PAGE_ITEMS);
    const totals = showTotals
      ? { quantity: row.quantity_total, amount: row.amount_total }
      : null;
    return '<section class="cs-slip-copy" data-slip-title="' + esc(title) + '">'
      + '<div class="cs-slip-head">'
      + '<h2 class="cs-slip-title">' + esc(spacedTitle(title)) + '</h2>'
      + '<div class="cs-slip-meta">'
      + '<div>コード:' + blankUnderline(row.customer_code) + '</div>'
      + '<div>号車:' + blankUnderline(row.vehicle_no) + '</div>'
      + '<div class="cs-slip-page">' + esc(pageNo) + ' / ' + esc(pageCount) + '</div>'
      + '</div></div>'
      + '<div class="cs-slip-tables">'
      + '<div class="cs-slip-col">'
      + '<div class="cs-slip-address">' + esc(row.address || '') + '</div>'
      + '<div class="cs-slip-party-line"><span class="cs-slip-party-name">' + esc(row.party_name || row.customer_name || '') + '</span></div>'
      + leftTable(leftLines)
      + '</div>'
      + '<div class="cs-slip-col">'
      + '<div class="cs-slip-address">' + esc(row.address || '') + '</div>'
      + '<div class="cs-slip-party-line"><span class="cs-slip-party-name">' + esc(row.party_name || row.customer_name || '') + '</span>'
      + '<span class="cs-slip-date">' + esc(slashDate(row.delivery_date)) + '</span></div>'
      + rightTable(rightLines, totals)
      + '</div></div>'
      + '<div class="cs-slip-notes"><div class="cs-slip-note-box">摘要</div>' + rightNote + '</div>'
      + '<div class="cs-slip-issuer"><div class="cs-slip-issuer-name">' + ISSUER_NAME + '</div><div>' + ISSUER_ADDRESS + '</div></div>'
      + '<div class="cs-slip-vertical">' + VERTICAL_NOTE + '</div>'
      + '</section>';
  }

  function slipSheet(row, pageLines, pageNo, pageCount, showTotals) {
    return '<article class="cs-slip-sheet" data-confirmation-id="' + esc(row.confirmation_id) + '" data-site-id="' + esc(row.site_id || '') + '" data-department="' + esc(row.department || '') + '" data-page="' + esc(pageNo) + '">'
      + SLIP_TITLES.map((title) => slipCopy(title, row, pageLines, pageNo, pageCount, showTotals)).join('')
      + '</article>';
  }

  function sheetsForRow(row) {
    const pages = slipPages(row.lines || []);
    return pages.map((pageLines, index) => slipSheet(
      row,
      pageLines,
      index + 1,
      pages.length,
      index === pages.length - 1,
    )).join('');
  }

  function printRows(rows) {
    const root = $('#cs-delivery-print');
    if (!rows.length) {
      showMessage('印刷する確定がありません。', 'bad');
      return;
    }
    root.hidden = false;
    root.innerHTML = rows.map(sheetsForRow).join('');
    window.print();
  }

  const pageAbort = new AbortController();
  window.addEventListener('pagehide', () => pageAbort.abort());

  function aborted(error) {
    return Boolean(error && (error.name === 'AbortError' || pageAbort.signal.aborted));
  }

  async function api(url, body) {
    const options = body
      ? { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Desk-Request': '1' }, body: JSON.stringify(body), cache: 'no-store', signal: pageAbort.signal }
      : { cache: 'no-store', signal: pageAbort.signal };
    const response = await fetch(url, options);
    const result = await response.json().catch(() => ({}));
    if (response.status === 401) {
      location.replace('/');
      throw Error(result.error || 'ログインしてからクリーニング仕分けを開いてください。');
    }
    if (!response.ok) throw Error(result.error || '処理できませんでした。');
    return result;
  }

  async function loadList() {
    const date = String($('#cs-delivery-slip-date').value || '').trim();
    selectedKey = null;
    detail = null;
    renderDetail();
    if (!validDate(date)) {
      listRows = [];
      renderList();
      showMessage('日付を確認してください。', 'bad');
      return;
    }
    const data = await api('/api/cleaning-sort/delivery-slips?delivery_date=' + encodeURIComponent(date));
    if (data.delivery_date) $('#cs-delivery-slip-date').value = data.delivery_date;
    listRows = data.rows || [];
    renderList();
    showMessage('');
  }

  async function loadDetail(row) {
    const data = await api(
      '/api/cleaning-sort/delivery-slip?confirmation_id=' + encodeURIComponent(row.confirmation_id)
      + '&site_id=' + encodeURIComponent(row.site_id || '')
      + '&department=' + encodeURIComponent(row.department || '')
    );
    selectedKey = rowKey(row);
    detail = data;
    renderList();
    renderDetail();
  }

  $('#cs-delivery-slip-date').addEventListener('change', () => {
    loadList().catch((error) => showMessage(error.message, 'bad'));
  });
  $('#cs-delivery-search').addEventListener('input', () => {
    renderList();
  });
  $('#cs-delivery-rows').addEventListener('click', (event) => {
    if (event.target.closest('input[type="checkbox"]')) return;
    const node = event.target.closest('[data-row-key]');
    if (!node) return;
    const row = listRows.find((item) => rowKey(item) === node.dataset.rowKey);
    if (!row) return;
    loadDetail(row).catch((error) => showMessage(error.message, 'bad'));
  });
  $('#cs-delivery-print-all').addEventListener('click', () => {
    printRows(listRows);
  });
  $('#cs-delivery-print-checked').addEventListener('click', () => {
    const keys = new Set(checkedKeys());
    printRows(listRows.filter((row) => keys.has(rowKey(row))));
  });
  $('#cs-delivery-print-one').addEventListener('click', () => {
    if (!detail) return;
    printRows([detail]);
  });

  document.querySelectorAll('table.cs-fit-table').forEach(fillCellTitles);

  async function boot() {
    $('#cs-delivery-slip-date').value = todayValue();
    try {
      const me = await fetch('/api/me', { cache: 'no-store', signal: pageAbort.signal });
      const payload = await me.json();
      if (!payload.user || payload.user.must_change) {
        location.replace('/');
        return;
      }
      $('#cs-user-name').textContent = payload.user.name || '';
      await loadList();
    } catch (error) {
      if (aborted(error)) return;
      showMessage(error.message, 'bad');
    }
  }

  boot();
})();
