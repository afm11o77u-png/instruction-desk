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
  const DETAIL_ROWS = 6;

  let listRows = [];
  let selectedId = null;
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
    return listRows.filter((row) => String(row.customer_name || '').includes(query));
  }

  function checkedIds() {
    return [...document.querySelectorAll('#cs-delivery-rows input[data-confirmation-id]:checked')]
      .map((input) => Number(input.dataset.confirmationId));
  }

  function renderList() {
    const body = $('#cs-delivery-rows');
    const empty = $('#cs-delivery-empty');
    const rows = visibleRows();
    body.innerHTML = rows.map((row) => (
      '<tr class="cs-delivery-row' + (selectedId === row.confirmation_id ? ' is-current' : '') + '" data-confirmation-id="' + esc(row.confirmation_id) + '">'
      + '<td class="cs-delivery-check"><input type="checkbox" data-confirmation-id="' + esc(row.confirmation_id) + '"></td>'
      + '<td>' + esc(row.customer_name || '') + '</td>'
      + '<td>' + esc(row.outbound_count) + '</td>'
      + '</tr>'
    )).join('');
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
    empty.hidden = !!rows.length;
  }

  function blank() {
    return '<span class="cs-slip-blank"></span>';
  }

  function detailTable() {
    const head = '<tr><th>品名</th><th>数量</th><th>単価</th><th>金額（円）：税別</th></tr>';
    const row = '<tr><td></td><td></td><td></td><td></td></tr>';
    return '<table><thead>' + head + '</thead><tbody>' + row.repeat(DETAIL_ROWS) + '</tbody></table>';
  }

  function slipCopy(title, deliveryDate) {
    const stamp = title === '受領書'
      ? '<div class="cs-slip-stamp">受領印</div>'
      : '';
    return '<section class="cs-slip-copy" data-slip-title="' + esc(title) + '">'
      + '<div class="cs-slip-head">'
      + '<h2 class="cs-slip-title">' + esc(title) + '</h2>'
      + '<div class="cs-slip-meta">'
      + '<span>コード' + blank() + '</span>'
      + '<span>号車' + blank() + '</span>'
      + '<span>ページ' + blank() + '</span>'
      + '</div></div>'
      + '<div class="cs-slip-party">'
      + '<div class="cs-slip-line"><b>住所</b>' + blank() + '</div>'
      + '<div class="cs-slip-line"><b>氏名</b>' + blank() + '<b>日付</b><span class="cs-slip-date">' + esc(deliveryDate || '') + '</span></div>'
      + '</div>'
      + '<div class="cs-slip-tables">' + detailTable() + detailTable() + '</div>'
      + '<div class="cs-slip-foot"><span>合計' + blank() + '</span><span>合計数量' + blank() + '</span></div>'
      + '<div class="cs-slip-note"><div class="cs-slip-note-box">摘要' + blank() + '</div>' + stamp + '</div>'
      + '<div class="cs-slip-issuer"><div>' + ISSUER_NAME + '</div><div>' + ISSUER_ADDRESS + '</div></div>'
      + '<div class="cs-slip-vertical">' + VERTICAL_NOTE + '</div>'
      + '</section>';
  }

  function slipSheet(row) {
    const date = row.delivery_date || '';
    return '<article class="cs-slip-sheet" data-confirmation-id="' + esc(row.confirmation_id) + '">'
      + SLIP_TITLES.map((title) => slipCopy(title, date)).join('')
      + '</article>';
  }

  function printRows(rows) {
    const root = $('#cs-delivery-print');
    if (!rows.length) {
      showMessage('印刷する確定がありません。', 'bad');
      return;
    }
    root.hidden = false;
    root.innerHTML = rows.map(slipSheet).join('');
    window.print();
  }

  async function api(url, body) {
    const options = body
      ? { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Desk-Request': '1' }, body: JSON.stringify(body), cache: 'no-store' }
      : { cache: 'no-store' };
    const response = await fetch(url, options);
    const result = await response.json().catch(() => ({}));
    if (response.status === 401) {
      location.replace('/');
      throw Error(result.error || 'ログインしてからクリーニング仕分けを開いてください。');
    }
    if (!response.ok) throw Error(result.error || '処理できませんでした。');
    return result;
  }

  function readFilePayload(file) {
    return new Promise((resolve, reject) => {
      const name = String(file.name || '').toLowerCase();
      const reader = new FileReader();
      reader.onerror = () => reject(Error('取り込むファイルを確認してください。'));
      if (name.endsWith('.xlsx')) {
        reader.onload = () => {
          const bytes = new Uint8Array(reader.result);
          let binary = '';
          bytes.forEach((value) => { binary += String.fromCharCode(value); });
          resolve({ xlsx_base64: btoa(binary), filename: file.name });
        };
        reader.readAsArrayBuffer(file);
        return;
      }
      reader.onload = () => resolve({ csv: String(reader.result || ''), filename: file.name });
      reader.readAsText(file);
    });
  }

  async function importFlags() {
    const input = $('#cs-delivery-import-file');
    const file = input && input.files && input.files[0];
    if (!file) {
      showMessage('取り込むファイルを確認してください。', 'bad');
      return;
    }
    const payload = await readFilePayload(file);
    await api('/api/cleaning-sort/customer-delivery-flags', payload);
    input.value = '';
    await loadList();
    showMessage('取り込みました。');
  }

  async function loadList() {
    const date = String($('#cs-delivery-slip-date').value || '').trim();
    selectedId = null;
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

  async function loadDetail(confirmationId) {
    const data = await api('/api/cleaning-sort/delivery-slip?confirmation_id=' + encodeURIComponent(confirmationId));
    selectedId = confirmationId;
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
    const row = event.target.closest('[data-confirmation-id]');
    if (!row) return;
    loadDetail(Number(row.dataset.confirmationId)).catch((error) => showMessage(error.message, 'bad'));
  });
  $('#cs-delivery-print-all').addEventListener('click', () => {
    printRows(listRows);
  });
  $('#cs-delivery-print-checked').addEventListener('click', () => {
    const ids = new Set(checkedIds());
    printRows(listRows.filter((row) => ids.has(row.confirmation_id)));
  });
  $('#cs-delivery-print-one').addEventListener('click', () => {
    if (!detail) return;
    printRows([detail]);
  });
  $('#cs-delivery-import').addEventListener('click', () => {
    importFlags().catch((error) => showMessage(error.message, 'bad'));
  });

  async function boot() {
    $('#cs-delivery-slip-date').value = todayValue();
    try {
      const me = await fetch('/api/me', { cache: 'no-store' });
      const payload = await me.json();
      if (!payload.user || payload.user.must_change) {
        location.replace('/');
        return;
      }
      $('#cs-user-name').textContent = payload.user.name || '';
      const manage = payload.user.role === 'owner' || payload.user.manage;
      $('#cs-delivery-import-card').hidden = !manage;
      await loadList();
    } catch (error) {
      showMessage(error.message, 'bad');
    }
  }

  boot();
})();
