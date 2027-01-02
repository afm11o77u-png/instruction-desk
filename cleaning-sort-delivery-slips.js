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
  const RECEIPT_ISSUER_NAME = '㈱エンパイアー札幌発寒支店';
  const RECEIPT_ISSUER_POSTAL = '〒 063-0836';
  const RECEIPT_ISSUER_ADDRESS = '札幌市西区発寒１６条２丁目３-３０';
  const RECEIPT_ISSUER_TEL = 'TEL：011-215-5703';
  const RECEIPT_PAGE_ITEMS = 25;
  const RECEIPT_ROW_MM = 5.7;
  const RECEIPT_TABLE_TOP_MM = 49.4;
  const RECEIPT_STAMP_TOP_MM = 207.6;
  const SLIP_LINE_LIMIT = 200;
  const SLIP_NAME_LIMIT = 80;
  const SLIP_COUNT_LIMIT = 999999;
  const SLIP_PRICE_LIMIT = 9999999;

  let listRows = [];
  let copyRows = [];
  let dateListRows = [];
  let dateCopyRows = [];
  let selectedKey = null;
  let detail = null;
  let listMode = 'date';
  let editState = null;

  function dateValue(date) {
    const month = String(date.getMonth() + 1).padStart(2, '0');
    const day = String(date.getDate()).padStart(2, '0');
    return date.getFullYear() + '-' + month + '-' + day;
  }

  function todayValue() {
    return dateValue(new Date());
  }

  function monthAgoValue(now) {
    const date = now || new Date();
    const year = date.getMonth() === 0 ? date.getFullYear() - 1 : date.getFullYear();
    const month = date.getMonth() === 0 ? 11 : date.getMonth() - 1;
    const lastDay = new Date(year, month + 1, 0).getDate();
    return dateValue(new Date(year, month, Math.min(date.getDate(), lastDay)));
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
    if (listMode !== 'date') return listRows.slice();
    const query = searchValue();
    if (!query) return listRows.slice();
    return listRows.filter((row) => String(row.customer_name || '').includes(query));
  }

  function slipEdited(row) {
    return Boolean(row && (row.receipt_edited || row.copy_edited || row.edited));
  }

  function overrideBody(row, format, action, lines, note) {
    return {
      action: action,
      format: format,
      delivery_date: row.delivery_date,
      customer_id: row.customer_id,
      scope_level: row.scope_level,
      site_id: row.site_id || '',
      department: row.department || '',
      lines: lines,
      note: note,
    };
  }

  function rowKey(row) {
    const base = row && row.slip_key
      ? String(row.slip_key)
      : String(row.confirmation_id) + ':' + String(row.site_id || '') + ':' + String(row.department || '');
    return String(row && row.delivery_date || '') + ':' + base;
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

  function copySlipAllowed(row) {
    return Number(row && row.copy_flag) === 1;
  }

  function slipGroupKey(row) {
    const scope = String(row && row.scope_level || '');
    return [
      String(row && row.delivery_date || ''),
      String(row && row.customer_id || ''),
      scope,
      scope === 'customer' ? '' : String(row && row.site_id || ''),
      scope === 'department' ? String(row && row.department || '') : '',
    ].join(':');
  }

  function copyRowsFor(rows) {
    const keys = new Set((rows || []).map(slipGroupKey));
    return copyRows.filter((row) => keys.has(slipGroupKey(row)));
  }

  function printedAt(now) {
    const date = now || new Date();
    const pad = (value) => String(value).padStart(2, '0');
    return date.getFullYear() + '/' + pad(date.getMonth() + 1) + '/' + pad(date.getDate())
      + ' ' + pad(date.getHours()) + ':' + pad(date.getMinutes()) + ':' + pad(date.getSeconds());
  }

  function renderList() {
    const body = $('#cs-delivery-rows');
    const empty = $('#cs-delivery-empty');
    const rows = visibleRows();
    let lastDate = '';
    body.innerHTML = rows.map((row) => {
      const group = listMode === 'search' && row.delivery_date !== lastDate
        ? '<tr class="cs-delivery-date-group"><td colspan="6">' + esc(slashDate(row.delivery_date)) + '</td></tr>'
        : '';
      lastDate = row.delivery_date || lastDate;
      return group
      + '<tr class="cs-delivery-row' + (selectedKey === rowKey(row) ? ' is-current' : '') + '" data-confirmation-id="' + esc(row.confirmation_id) + '" data-site-id="' + esc(row.site_id || '') + '" data-department="' + esc(row.department || '') + '" data-row-key="' + esc(rowKey(row)) + '">'
      + '<td class="cs-delivery-check"><input type="checkbox" data-row-key="' + esc(rowKey(row)) + '" data-confirmation-id="' + esc(row.confirmation_id) + '"></td>'
      + '<td>' + esc(row.customer_name || '') + (slipEdited(row) ? '<span class="cs-delivery-edited">修正あり</span>' : '') + '</td>'
      + '<td>' + esc(siteLabel(row)) + '</td>'
      + '<td>' + esc(row.department || '') + '</td>'
      + '<td>' + esc(row.outbound_count) + '</td>'
      + '<td class="cs-delivery-row-print">'
      + '<button type="button" data-print-format="receipt" data-row-key="' + esc(rowKey(row)) + '">納品書</button>'
      + (copySlipAllowed(row)
        ? '<button type="button" data-print-format="copy" data-row-key="' + esc(rowKey(row)) + '">納品書(三枚複写)</button>'
        : '')
      + '<button type="button" data-edit-format="receipt" data-row-key="' + esc(rowKey(row)) + '">修正</button>'
      + (copySlipAllowed(row)
        ? '<button type="button" data-edit-format="copy" data-row-key="' + esc(rowKey(row)) + '">修正(三枚複写)</button>'
        : '')
      + '</td>'
      + '</tr>';
    }).join('');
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
      const copyButton = $('#cs-delivery-print-one');
      if (copyButton) copyButton.hidden = false;
      return;
    }
    section.hidden = false;
    const copyButton = $('#cs-delivery-print-one');
    if (copyButton) copyButton.hidden = !copySlipAllowed(detail);
    const rows = detail.rows || [];
    body.innerHTML = rows.map((row) => (
      '<tr>'
      + '<td>' + esc(row.barcode || '') + '</td>'
      + '<td>' + esc(row.site_name || '') + '</td>'
      + '<td>' + esc(row.department || '') + '</td>'
      + '<td>' + esc(row.wearer_name || '') + '</td>'
      + '<td>' + esc(row.product_name || '') + '</td>'
      + '<td>' + esc(row.size || '') + '</td>'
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
    const noteText = row.note ? esc(row.note) : '摘要';
    const rightNote = title === '受領書'
      ? '<div class="cs-slip-note-box cs-slip-stamp">受領印</div>'
      : '<div class="cs-slip-note-box">' + noteText + '</div>';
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
      + '<div class="cs-slip-notes"><div class="cs-slip-note-box">' + noteText + '</div>' + rightNote + '</div>'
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

  function receiptPages(lines) {
    const items = Array.isArray(lines) ? lines : [];
    if (!items.length) return [[]];
    const pages = [];
    for (let i = 0; i < items.length; i += RECEIPT_PAGE_ITEMS) {
      pages.push(items.slice(i, i + RECEIPT_PAGE_ITEMS));
    }
    return pages;
  }

  function receiptSheet(row, pageLines, pageNo, printed) {
    const party = String(row.party_name || row.customer_name || '');
    const body = pageLines.map((line) => (
      '<tr>'
      + '<td>' + esc(line.product_name || '') + '</td>'
      + '<td>' + esc(formatNumber(line.inbound_count)) + '</td>'
      + '<td>⇒</td>'
      + '<td>' + esc(formatNumber(line.outbound_count)) + '</td>'
      + '</tr>'
    )).join('');
    return '<article class="cs-receipt-sheet" data-confirmation-id="' + esc(row.confirmation_id) + '" data-site-id="' + esc(row.site_id || '') + '" data-department="' + esc(row.department || '') + '" data-page="' + esc(pageNo) + '">'
      + '<div class="cs-receipt-head">'
      + '<h2 class="cs-receipt-title">納 品 書</h2>'
      + '<div class="cs-receipt-date">納品日: ' + esc(slashDate(row.delivery_date)) + '</div>'
      + '<div class="cs-receipt-party">' + esc(party) + '　御中</div>'
      + '<div class="cs-receipt-issuer">'
      + '<div>' + RECEIPT_ISSUER_NAME + '</div>'
      + '<div>' + RECEIPT_ISSUER_POSTAL + '</div>'
      + '<div>' + RECEIPT_ISSUER_ADDRESS + '</div>'
      + '<div>' + RECEIPT_ISSUER_TEL + '</div>'
      + '</div></div>'
      + '<table class="cs-receipt-table"><thead><tr><th>品名</th><th>預り数</th><th></th><th>納品数</th></tr></thead><tbody>'
      + body
      + '</tbody></table>'
      + '<div class="cs-receipt-foot">'
      + '<div class="cs-receipt-stamp">印</div>'
      + '<div class="cs-receipt-printed">' + esc(printed) + '</div>'
      + '<div class="cs-receipt-note">' + esc(row.note || '') + '</div>'
      + '<div class="cs-receipt-page">' + esc(pageNo) + '</div>'
      + '</div></article>';
  }

  function receiptSheetsForRow(row, printed) {
    const pages = receiptPages(row.receipt_lines || []);
    return pages.map((pageLines, index) => receiptSheet(row, pageLines, index + 1, printed)).join('');
  }

  function printRows(rows, format) {
    const root = $('#cs-delivery-print');
    const kind = format === 'receipt' ? 'receipt' : 'copy';
    const printable = rows.slice();
    if (!printable.length) {
      showMessage('印刷する確定がありません。', 'bad');
      return;
    }
    root.hidden = false;
    if (kind === 'receipt') {
      const printed = printedAt();
      root.innerHTML = printable.map((row) => receiptSheetsForRow(row, printed)).join('');
    } else {
      root.innerHTML = printable.map(sheetsForRow).join('');
    }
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

  function closeEdit() {
    editState = null;
    const section = $('#cs-delivery-edit');
    if (section) section.hidden = true;
  }

  function nonNegInt(value) {
    const text = String(value ?? '').trim();
    if (!/^(0|[1-9]\d*)$/.test(text)) return null;
    const number = Number(text);
    if (number > SLIP_COUNT_LIMIT) return null;
    return number;
  }

  function nonNegPrice(value) {
    const text = String(value ?? '').trim();
    if (!text) return null;
    const number = Number(text);
    if (!Number.isFinite(number) || number < 0 || number > SLIP_PRICE_LIMIT) return null;
    return number;
  }

  function validateEditLines(format, lines) {
    if (!Array.isArray(lines)) return '明細を確認してください。';
    if (lines.length > SLIP_LINE_LIMIT) return '明細の行数を確認してください。';
    for (const line of lines) {
      const name = String(line.product_name || '').trim();
      if (!name || name.length > SLIP_NAME_LIMIT) return '品名を確認してください。';
      if (format === 'receipt') {
        if (nonNegInt(line.inbound_count) == null || nonNegInt(line.outbound_count) == null) {
          return '数量を確認してください。';
        }
      } else if (nonNegInt(line.quantity) == null || nonNegPrice(line.unit_price) == null) {
        return nonNegInt(line.quantity) == null ? '数量を確認してください。' : '単価を確認してください。';
      }
    }
    return '';
  }

  function editLinesFromDom() {
    return [...document.querySelectorAll('#cs-delivery-edit-rows tr')].map((row) => {
      if (editState.format === 'receipt') {
        return {
          product_name: row.querySelector('[data-field="product_name"]').value,
          inbound_count: row.querySelector('[data-field="inbound_count"]').value,
          outbound_count: row.querySelector('[data-field="outbound_count"]').value,
        };
      }
      return {
        product_name: row.querySelector('[data-field="product_name"]').value,
        quantity: row.querySelector('[data-field="quantity"]').value,
        unit_price: row.querySelector('[data-field="unit_price"]').value,
      };
    });
  }

  function renderEditRows(lines) {
    const body = $('#cs-delivery-edit-rows');
    const receipt = editState.format === 'receipt';
    body.innerHTML = (lines || []).map((line, index) => {
      if (receipt) {
        return '<tr data-edit-index="' + index + '">'
          + '<td><input data-field="product_name" value="' + esc(line.product_name || '') + '"></td>'
          + '<td><input data-field="inbound_count" type="number" min="0" value="' + esc(line.inbound_count || 0) + '"></td>'
          + '<td><input data-field="outbound_count" type="number" min="0" value="' + esc(line.outbound_count || 0) + '"></td>'
          + '<td><button type="button" data-edit-delete="' + index + '">削除</button></td>'
          + '</tr>';
      }
      const quantity = Number(line.quantity || 0);
      const price = Number(line.unit_price || 0);
      return '<tr data-edit-index="' + index + '">'
        + '<td><input data-field="product_name" value="' + esc(line.product_name || '') + '"></td>'
        + '<td><input data-field="quantity" type="number" min="0" value="' + esc(quantity) + '"></td>'
        + '<td><input data-field="unit_price" type="number" min="0" value="' + esc(price) + '"></td>'
        + '<td class="cs-delivery-edit-amount">' + esc(quantity * price) + '</td>'
        + '<td><button type="button" data-edit-delete="' + index + '">削除</button></td>'
        + '</tr>';
    }).join('');
  }

  function openEdit(row, format) {
    const source = format === 'copy' ? (row.copy_slip || copyRowsFor([row])[0] || row) : row;
    editState = { row: row, source: source, format: format };
    $('#cs-delivery-edit').hidden = false;
    $('#cs-delivery-edit-format').textContent = format === 'copy' ? '納品書(三枚複写)' : '納品書';
    $('#cs-delivery-edit-note-label').childNodes[0].textContent = format === 'copy' ? '摘要' : '備考';
    $('#cs-delivery-edit-head').innerHTML = format === 'receipt'
      ? '<tr><th>品名</th><th>預り数</th><th>納品数</th><th></th></tr>'
      : '<tr><th>品名</th><th>数量</th><th>単価</th><th>金額</th><th></th></tr>';
    renderEditRows(format === 'receipt' ? (source.receipt_lines || []) : (source.lines || []));
    $('#cs-delivery-edit-note').value = source.note || '';
  }

  async function loadList() {
    const date = String($('#cs-delivery-slip-date').value || '').trim();
    selectedKey = null;
    detail = null;
    listMode = 'date';
    closeEdit();
    renderDetail();
    if (!validDate(date)) {
      listRows = [];
      copyRows = [];
      dateListRows = [];
      dateCopyRows = [];
      renderList();
      showMessage('日付を確認してください。', 'bad');
      return;
    }
    const data = await api('/api/cleaning-sort/delivery-slips?delivery_date=' + encodeURIComponent(date));
    if (data.delivery_date) $('#cs-delivery-slip-date').value = data.delivery_date;
    listRows = data.rows || [];
    copyRows = data.copy_rows || listRows.filter(copySlipAllowed);
    dateListRows = listRows.slice();
    dateCopyRows = copyRows.slice();
    renderList();
    showMessage('');
  }

  async function loadPeriodSearch() {
    const start = String($('#cs-delivery-from').value || '').trim();
    const end = String($('#cs-delivery-to').value || '').trim();
    selectedKey = null;
    detail = null;
    listMode = 'search';
    closeEdit();
    renderDetail();
    if (!validDate(start) || !validDate(end)) {
      listRows = [];
      copyRows = [];
      renderList();
      showMessage('日付を確認してください。', 'bad');
      return;
    }
    const data = await api(
      '/api/cleaning-sort/delivery-slips?date_from=' + encodeURIComponent(start)
      + '&date_to=' + encodeURIComponent(end)
      + '&customer_name=' + encodeURIComponent(String($('#cs-delivery-period-customer').value || '').trim())
      + '&site_name=' + encodeURIComponent(String($('#cs-delivery-period-site').value || '').trim())
      + '&department=' + encodeURIComponent(String($('#cs-delivery-period-department').value || '').trim())
    );
    listRows = data.rows || [];
    copyRows = data.copy_rows || listRows.filter(copySlipAllowed);
    renderList();
    showMessage('');
  }

  async function refreshDatePrintRows() {
    const date = String($('#cs-delivery-slip-date').value || '').trim();
    if (!validDate(date)) {
      dateListRows = [];
      dateCopyRows = [];
      return;
    }
    const data = await api('/api/cleaning-sort/delivery-slips?delivery_date=' + encodeURIComponent(date));
    dateListRows = data.rows || [];
    dateCopyRows = data.copy_rows || dateListRows.filter(copySlipAllowed);
  }

  async function reloadCurrentList() {
    if (listMode === 'search') {
      await loadPeriodSearch();
      await refreshDatePrintRows();
    } else {
      await loadList();
    }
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
    const printButton = event.target.closest('button[data-print-format]');
    if (printButton) {
      const row = listRows.find((item) => rowKey(item) === printButton.dataset.rowKey);
      if (!row) return;
      if (printButton.dataset.printFormat === 'copy') {
        printRows(copyRowsFor([row]), 'copy');
      } else {
        printRows([row], 'receipt');
      }
      return;
    }
    const editButton = event.target.closest('button[data-edit-format]');
    if (editButton) {
      const row = listRows.find((item) => rowKey(item) === editButton.dataset.rowKey);
      if (!row) return;
      loadDetail(row).then(() => openEdit(detail || row, editButton.dataset.editFormat)).catch((error) => showMessage(error.message, 'bad'));
      return;
    }
    const node = event.target.closest('[data-row-key]');
    if (!node) return;
    const row = listRows.find((item) => rowKey(item) === node.dataset.rowKey);
    if (!row) return;
    loadDetail(row).catch((error) => showMessage(error.message, 'bad'));
  });
  $('#cs-delivery-period-search').addEventListener('click', () => {
    loadPeriodSearch().catch((error) => showMessage(error.message, 'bad'));
  });
  $('#cs-delivery-edit-add').addEventListener('click', () => {
    if (!editState) return;
    const lines = editLinesFromDom();
    lines.push(editState.format === 'receipt'
      ? { product_name: '', inbound_count: 0, outbound_count: 0 }
      : { product_name: '', quantity: 0, unit_price: 0, amount: 0 });
    renderEditRows(lines);
  });
  $('#cs-delivery-edit-rows').addEventListener('click', (event) => {
    const button = event.target.closest('button[data-edit-delete]');
    if (!button || !editState) return;
    const lines = editLinesFromDom();
    lines.splice(Number(button.dataset.editDelete), 1);
    renderEditRows(lines);
  });
  $('#cs-delivery-edit-rows').addEventListener('input', (event) => {
    if (!editState || editState.format !== 'copy') return;
    const row = event.target.closest('tr');
    if (!row) return;
    const quantity = Number(row.querySelector('[data-field="quantity"]').value || 0);
    const price = Number(row.querySelector('[data-field="unit_price"]').value || 0);
    row.querySelector('.cs-delivery-edit-amount').textContent = String(quantity * price);
  });
  $('#cs-delivery-edit-save').addEventListener('click', () => {
    if (!editState) return;
    const lines = editLinesFromDom();
    const error = validateEditLines(editState.format, lines);
    if (error) {
      showMessage(error, 'bad');
      return;
    }
    api('/api/cleaning-sort/delivery-slip-override', overrideBody(
      editState.source,
      editState.format,
      'save',
      lines,
      $('#cs-delivery-edit-note').value,
    )).then(() => reloadCurrentList()).then(() => closeEdit()).catch((error) => showMessage(error.message, 'bad'));
  });
  $('#cs-delivery-edit-reset').addEventListener('click', () => {
    if (!editState) return;
    api('/api/cleaning-sort/delivery-slip-override', overrideBody(
      editState.source,
      editState.format,
      'reset',
      [],
      '',
    )).then(() => reloadCurrentList()).then(() => closeEdit()).catch((error) => showMessage(error.message, 'bad'));
  });
  $('#cs-delivery-edit-close').addEventListener('click', () => {
    closeEdit();
  });
  $('#cs-delivery-print-all').addEventListener('click', () => {
    printRows(dateCopyRows, 'copy');
  });
  $('#cs-delivery-print-checked').addEventListener('click', () => {
    const keys = new Set(checkedKeys());
    printRows(copyRowsFor(listRows.filter((row) => keys.has(rowKey(row)) && copySlipAllowed(row))), 'copy');
  });
  $('#cs-delivery-print-one').addEventListener('click', () => {
    if (!detail) return;
    printRows(detail.copy_slip ? [detail.copy_slip] : copyRowsFor([detail]), 'copy');
  });
  $('#cs-delivery-print-all-receipt').addEventListener('click', () => {
    printRows(dateListRows, 'receipt');
  });
  $('#cs-delivery-print-checked-receipt').addEventListener('click', () => {
    const keys = new Set(checkedKeys());
    printRows(listRows.filter((row) => keys.has(rowKey(row))), 'receipt');
  });
  $('#cs-delivery-print-one-receipt').addEventListener('click', () => {
    if (!detail) return;
    printRows([detail], 'receipt');
  });

  document.querySelectorAll('table.cs-fit-table').forEach(fillCellTitles);

  async function boot() {
    $('#cs-delivery-slip-date').value = todayValue();
    $('#cs-delivery-from').value = monthAgoValue();
    $('#cs-delivery-to').value = todayValue();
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
