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
  let selectedKey = null;
  let detail = null;
  let customers = [];
  let factories = [];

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

  function rowKey(row) {
    return String(row.confirmation_id) + ':' + String(row.site_id || '');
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

  function renderList() {
    const body = $('#cs-delivery-rows');
    const empty = $('#cs-delivery-empty');
    const rows = visibleRows();
    body.innerHTML = rows.map((row) => (
      '<tr class="cs-delivery-row' + (selectedKey === rowKey(row) ? ' is-current' : '') + '" data-confirmation-id="' + esc(row.confirmation_id) + '" data-site-id="' + esc(row.site_id || '') + '" data-row-key="' + esc(rowKey(row)) + '">'
      + '<td class="cs-delivery-check"><input type="checkbox" data-row-key="' + esc(rowKey(row)) + '" data-confirmation-id="' + esc(row.confirmation_id) + '"></td>'
      + '<td>' + esc(row.customer_name || '') + '</td>'
      + '<td>' + esc(row.site_name || '') + '</td>'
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
    return '<article class="cs-slip-sheet" data-confirmation-id="' + esc(row.confirmation_id) + '" data-site-id="' + esc(row.site_id || '') + '">'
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

  async function loadDetail(confirmationId, siteId) {
    const data = await api('/api/cleaning-sort/delivery-slip?confirmation_id=' + encodeURIComponent(confirmationId) + '&site_id=' + encodeURIComponent(siteId || ''));
    selectedKey = String(confirmationId) + ':' + String(siteId || '');
    detail = data;
    renderList();
    renderDetail();
  }

  function fillFactoryOptions(selected) {
    const select = $('#cs-delivery-factory');
    if (!select) return;
    select.innerHTML = '<option value="">我支店</option>' + factories.map((row) => (
      '<option value="' + esc(row.auth_code) + '"' + (selected === row.auth_code ? ' selected' : '') + '>' + esc(row.name || row.auth_code) + '</option>'
    )).join('');
  }

  async function loadSites(customerId) {
    const select = $('#cs-delivery-site');
    select.innerHTML = '';
    if (!customerId) return;
    const data = await api('/api/cleaning-sort/sites?customer_id=' + encodeURIComponent(customerId));
    select.innerHTML = (data.sites || []).map((site) => (
      '<option value="' + esc(site.id) + '">' + esc(site.name || site.id) + '</option>'
    )).join('');
    await loadSetting();
  }

  async function loadSetting() {
    const customerId = $('#cs-delivery-customer').value;
    const siteId = $('#cs-delivery-site').value;
    if (!customerId || !siteId) return;
    const data = await api('/api/cleaning-sort/site-delivery-setting?customer_id=' + encodeURIComponent(customerId) + '&site_id=' + encodeURIComponent(siteId));
    fillFactoryOptions(data.factory_auth_code || '');
    $('#cs-delivery-copy-flag').value = String(data.copy_flag ? 1 : 0);
  }

  function renderCustomerChoices() {
    const query = String($('#cs-delivery-customer-search').value || '').trim();
    const select = $('#cs-delivery-customer');
    const rows = customers.filter((row) => !query || String(row.name || '').includes(query));
    select.innerHTML = rows.map((row) => (
      '<option value="' + esc(row.id) + '">' + esc(row.name || '') + '</option>'
    )).join('');
  }

  async function saveSetting() {
    await api('/api/cleaning-sort/site-delivery-setting', {
      customer_id: Number($('#cs-delivery-customer').value),
      site_id: $('#cs-delivery-site').value,
      factory_auth_code: $('#cs-delivery-factory').value,
      copy_flag: $('#cs-delivery-copy-flag').value,
    });
    showMessage('保存しました。');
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
    loadDetail(Number(row.dataset.confirmationId), row.dataset.siteId || '').catch((error) => showMessage(error.message, 'bad'));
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
  $('#cs-delivery-import').addEventListener('click', () => {
    importFlags().catch((error) => showMessage(error.message, 'bad'));
  });
  $('#cs-delivery-save-setting').addEventListener('click', () => {
    saveSetting().catch((error) => showMessage(error.message, 'bad'));
  });
  $('#cs-delivery-customer-search').addEventListener('input', () => {
    renderCustomerChoices();
    loadSites($('#cs-delivery-customer').value).catch((error) => showMessage(error.message, 'bad'));
  });
  $('#cs-delivery-customer').addEventListener('change', () => {
    loadSites($('#cs-delivery-customer').value).catch((error) => showMessage(error.message, 'bad'));
  });
  $('#cs-delivery-site').addEventListener('change', () => {
    loadSetting().catch((error) => showMessage(error.message, 'bad'));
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
      const manage = payload.user.role === 'owner' || payload.user.manage;
      $('#cs-delivery-import-card').hidden = !manage;
      if (manage) {
        const customerData = await api('/api/cleaning-sort/customers');
        customers = customerData.customers || [];
        const factoryData = await api('/api/cleaning-sort/subcontractor-options');
        factories = factoryData.rows || [];
        fillFactoryOptions('');
        renderCustomerChoices();
        await loadSites($('#cs-delivery-customer').value);
      }
      await loadList();
    } catch (error) {
      if (aborted(error)) return;
      showMessage(error.message, 'bad');
    }
  }

  boot();
})();
