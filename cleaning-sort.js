(() => {
  'use strict';

  const $ = (sel) => document.querySelector(sel);
  const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (ch) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[ch]));

  const PAGE_DIRECTION = document.body.dataset.csDirection === '出荷' ? '出荷' : '入荷';
  const INBOUND_PAGE = PAGE_DIRECTION === '入荷';
  const OUTBOUND_PAGE = PAGE_DIRECTION === '出荷';
  const SCOPE_URL = OUTBOUND_PAGE ? '/api/cleaning-sort/outbound-customer' : '/api/cleaning-sort/inbound-customer';

  const scanQueue = [];
  let saving = false;
  let matchSeq = 0;
  let compareSeq = 0;
  let counts = { unconfirmed_inbound: 0, unconfirmed_outbound: 0 };
  let historyRows = [];
  let groupInbound = { active: false, customer_id: null, customer_name: '', category: '' };
  let inboundScope = emptyScope();
  let outboundScope = emptyScope();
  let outboundCompare = null;
  let matchCustomers = [];
  let pendingSeq = 0;
  let pendingInbound = [];
  let pickerKind = 'customer';
  let pickerChoices = [];
  const pageAbort = new AbortController();
  window.addEventListener('pagehide', () => pageAbort.abort());

  function aborted(error) {
    return Boolean(error && (error.name === 'AbortError' || pageAbort.signal.aborted));
  }

  function emptyScope() {
    return {
      level: '',
      customer_id: null,
      customer_name: '',
      site_id: '',
      site_name: '',
      department: '',
    };
  }

  function direction() {
    return PAGE_DIRECTION;
  }

  function todayValue() {
    const now = new Date();
    const month = String(now.getMonth() + 1).padStart(2, '0');
    const day = String(now.getDate()).padStart(2, '0');
    return now.getFullYear() + '-' + month + '-' + day;
  }

  function validRecordDate(value) {
    const text = String(value || '').trim();
    if (!/^\d{4}-\d{2}-\d{2}$/.test(text)) return false;
    const parts = text.split('-').map(Number);
    const parsed = new Date(parts[0], parts[1] - 1, parts[2]);
    return parsed.getFullYear() === parts[0]
      && parsed.getMonth() === parts[1] - 1
      && parsed.getDate() === parts[2];
  }

  function recordDateValue() {
    const input = $('#cs-record-date');
    return input ? String(input.value || '').trim() : '';
  }

  function initRecordDate() {
    const input = $('#cs-record-date');
    if (input) input.value = todayValue();
  }

  function deliveryDateValue() {
    const input = $('#cs-delivery-date');
    return input ? String(input.value || '').trim() : '';
  }

  function initDeliveryDate() {
    const input = $('#cs-delivery-date');
    if (input) input.value = todayValue();
  }

  function pageHistory(rows) {
    return (rows || []).filter((row) => row.direction === PAGE_DIRECTION);
  }

  function currentScope() {
    return OUTBOUND_PAGE ? outboundScope : inboundScope;
  }

  function scopeHasRange(scope) {
    return scope.customer_id != null || !!scope.site_id || !!scope.department;
  }

  function setScanEnabled() {
    $('#cs-barcode').disabled = false;
    $('#cs-record').disabled = false;
    $('#cs-barcode').focus();
    renderCount();
    renderCustomer();
  }

  function showMessage(text, kind) {
    const node = $('#cs-message');
    node.textContent = text || '';
    node.className = kind || '';
  }

  function showMatchMessage(text, kind) {
    const node = $('#cs-match-message');
    if (!node) return;
    node.textContent = text || '';
    node.className = kind || '';
  }

  function renderCount() {
    const kind = direction();
    const node = $('#cs-count');
    const n = kind === '入荷' ? counts.unconfirmed_inbound : counts.unconfirmed_outbound;
    node.textContent = (kind === '入荷' ? '入荷: ' : '未確定の出荷: ') + n + '点';
  }

  function applyCounts(data) {
    if (!data) return;
    if (typeof data.unconfirmed_inbound === 'number') counts.unconfirmed_inbound = data.unconfirmed_inbound;
    if (typeof data.unconfirmed_outbound === 'number') counts.unconfirmed_outbound = data.unconfirmed_outbound;
    renderCount();
  }

  function applyGroup(data) {
    if (!INBOUND_PAGE) return;
    if (!data || typeof data.group_inbound !== 'boolean') return;
    groupInbound = {
      active: !!data.group_inbound,
      customer_id: data.group_customer_id == null ? null : data.group_customer_id,
      customer_name: data.group_customer_name || '',
      category: data.group_category || '',
    };
    renderGroup();
    renderCustomer();
  }

  function scopeFromInbound(data) {
    return {
      level: data.inbound_scope_level || '',
      customer_id: data.inbound_customer_id == null ? null : data.inbound_customer_id,
      customer_name: data.inbound_customer_name || '',
      site_id: data.inbound_site_id || '',
      site_name: data.inbound_site_name || '',
      department: data.inbound_department || '',
    };
  }

  function scopeFromOutbound(data) {
    return {
      level: data.outbound_scope_level || '',
      customer_id: data.outbound_customer_id == null ? null : data.outbound_customer_id,
      customer_name: data.outbound_customer_name || '',
      site_id: data.outbound_site_id || '',
      site_name: data.outbound_site_name || '',
      department: data.outbound_department || '',
    };
  }

  function applyCustomer(data) {
    if (!INBOUND_PAGE) return;
    if (!data || !('inbound_customer_id' in data || 'inbound_scope_level' in data)) return;
    inboundScope = scopeFromInbound(data);
    renderCustomer();
  }

  function applyOutboundCustomer(data) {
    if (!OUTBOUND_PAGE) return;
    if (!data || !('outbound_customer_id' in data || 'outbound_scope_level' in data)) return;
    outboundScope = scopeFromOutbound(data);
    renderCustomer();
    renderMatch(matchCustomers);
    renderPendingInbound();
  }

  function applySession(data) {
    applyGroup(data);
    applyCustomer(data);
    applyOutboundCustomer(data);
  }

  function renderGroup() {
    if (!INBOUND_PAGE) return;
    const start = $('#cs-group-start');
    const clear = $('#cs-group-clear');
    const box = $('#cs-group');
    if (!start || !clear || !box) return;
    start.hidden = !!groupInbound.active;
    clear.hidden = !groupInbound.active;
    if (groupInbound.active && groupInbound.customer_id != null && groupInbound.category) {
      box.hidden = false;
      box.textContent = (groupInbound.customer_name || '—') + ' / ' + groupInbound.category;
    } else if (groupInbound.active && groupInbound.customer_id != null) {
      box.hidden = false;
      box.textContent = groupInbound.customer_name || '—';
    } else {
      box.hidden = true;
      box.textContent = '';
    }
  }

  function rangeLabel(scope) {
    const parts = [];
    if (scope.customer_id != null) parts.push(scope.customer_name || '—');
    if (scope.site_id) parts.push(scope.site_name || '—');
    if (scope.department) parts.push(scope.department);
    return parts.join(' / ');
  }

  function inboundScopeLabel(level) {
    if (level === 'customer') return '入荷時の区分け: 顧客まで';
    if (level === 'site') return '入荷時の区分け: 拠点まで';
    if (level === 'department') return '入荷時の区分け: 部署まで';
    return '';
  }

  function outboundCustomerSelected(scope) {
    return !!(scope && scope.customer_id != null);
  }

  function outboundRangeDecided(scope) {
    if (!outboundCustomerSelected(scope)) return false;
    if (scope.level === 'customer') return true;
    if (scope.level === 'site') return !!scope.site_id;
    if (scope.level === 'department') return !!scope.site_id && !!scope.department;
    return false;
  }

  function renderCustomer() {
    const bar = $('#cs-customer-bar');
    const pick = $('#cs-customer-pick');
    const sitePick = $('#cs-site-pick');
    const departmentPick = $('#cs-department-pick');
    const name = $('#cs-customer-name');
    const clear = $('#cs-customer-clear');
    const departmentClear = $('#cs-department-clear');
    const siteClear = $('#cs-site-clear');
    const inboundScope = $('#cs-inbound-scope');
    if (!bar || !name || !clear) return;
    const locked = INBOUND_PAGE && groupInbound.active;
    bar.hidden = false;
    const scope = currentScope();
    if (OUTBOUND_PAGE) {
      const selected = outboundCustomerSelected(scope);
      const decided = outboundRangeDecided(scope);
      if (inboundScope) {
        const label = decided ? inboundScopeLabel(scope.level) : '';
        inboundScope.hidden = !label;
        inboundScope.textContent = label;
      }
      if (pick) pick.hidden = selected;
      const customerName = selected ? (scope.customer_name || '—') : '';
      name.hidden = !customerName;
      name.textContent = customerName;
      clear.hidden = !selected;
      const matchClear = $('#cs-match-customer-clear');
      if (matchClear) matchClear.hidden = !selected;
      return;
    }
    if (!pick) return;
    pick.hidden = locked || scope.customer_id != null;
    pick.disabled = locked;
    if (sitePick) {
      sitePick.hidden = locked || scope.customer_id == null || !!scope.site_id;
      sitePick.disabled = locked;
    }
    if (departmentPick) {
      departmentPick.hidden = locked || !scope.site_id || !!scope.department;
      departmentPick.disabled = locked;
    }
    const label = rangeLabel(scope);
    name.hidden = !label;
    name.textContent = label;
    clear.hidden = locked || !scopeHasRange(scope);
    if (departmentClear) departmentClear.hidden = locked || !scope.department;
    if (siteClear) siteClear.hidden = locked || !scope.site_id;
    if (locked) closeCustomerPopup();
  }

  function closeCustomerPopup() {
    const popup = $('#cs-customer-popup');
    if (popup) popup.hidden = true;
  }

  function closeOutboundBarcodesPopup() {
    const popup = $('#cs-outbound-barcodes-popup');
    if (popup) popup.hidden = true;
  }

  function customerQuery() {
    return ($('#cs-customer-search').value || '').normalize('NFKC').toLowerCase();
  }

  function renderPickerChoices() {
    const list = $('#cs-customer-list');
    const q = customerQuery();
    const found = pickerChoices.filter((row) => {
      const hay = [row.name, row.kana].join(' ').normalize('NFKC').toLowerCase();
      return !q || hay.includes(q);
    });
    if (!found.length) {
      const empty = pickerKind === 'site' ? '該当する拠点がありません。' : (pickerKind === 'department' ? '該当する部署がありません。' : '該当する顧客がありません。');
      list.innerHTML = '<p class="cs-popup-empty">' + empty + '</p>';
      return;
    }
    if (pickerKind === 'site') {
      list.innerHTML = found.map((row) => (
        '<button type="button" data-pick-site-id="' + esc(row.id) + '">' + esc(row.name || '—') + '</button>'
      )).join('');
      return;
    }
    if (pickerKind === 'department') {
      list.innerHTML = found.map((row) => (
        '<button type="button" data-pick-department="' + esc(row.name) + '">' + esc(row.name || '—') + '</button>'
      )).join('');
      return;
    }
    list.innerHTML = found.map((row) => (
      '<button type="button" data-pick-customer-id="' + esc(row.id) + '">' + esc(row.name || '—') + '</button>'
    )).join('');
  }

  async function openPicker(kind) {
    pickerKind = kind;
    const popup = $('#cs-customer-popup');
    const title = $('#cs-customer-popup-title');
    popup.hidden = false;
    $('#cs-customer-search').value = '';
    $('#cs-customer-list').innerHTML = '';
    const scope = currentScope();
    try {
      if (kind === 'site') {
        title.textContent = '拠点';
        const data = await api('/api/cleaning-sort/sites?customer_id=' + encodeURIComponent(scope.customer_id));
        pickerChoices = data.sites || [];
      } else if (kind === 'department') {
        title.textContent = '部署';
        const data = await api('/api/cleaning-sort/departments?customer_id=' + encodeURIComponent(scope.customer_id) + '&site_id=' + encodeURIComponent(scope.site_id));
        pickerChoices = data.departments || [];
      } else {
        title.textContent = '顧客';
        const data = await api('/api/cleaning-sort/customers');
        pickerChoices = data.customers || [];
      }
    } catch (error) {
      closeCustomerPopup();
      showMessage(error.message, 'bad');
      return;
    }
    renderPickerChoices();
    $('#cs-customer-search').focus();
  }

  function markClass(matched) {
    return matched ? 'cs-match-ok' : 'cs-match-ng';
  }

  function markText(matched) {
    return matched ? '◎' : '×';
  }

  function remainingInboundRows(data) {
    if (Array.isArray(data && data.remaining_inbound_barcodes)) {
      return data.remaining_inbound_barcodes;
    }
    const shipped = new Set((data && data.outbound_barcodes || []).map((row) => row.barcode));
    return (data && data.inbound_barcodes || []).filter((row) => !shipped.has(row.barcode));
  }

  function fillCellTitles(root) {
    if (!root) return;
    const table = root.closest('table.cs-fit-table') || root;
    table.querySelectorAll('th,td').forEach((cell) => {
      if (cell.textContent) cell.title = cell.textContent;
    });
  }

  function renderBarcodeRows(body, rows) {
    body.innerHTML = (rows || []).map((row) => (
      '<tr>'
      + '<td>' + esc(row.barcode) + '</td>'
      + '<td>' + esc(row.wearer_name || '着用者なし') + '</td>'
      + '<td>' + esc(row.product_name || '—') + '</td>'
      + '<td>' + esc(row.size || '—') + '</td>'
      + '</tr>'
    )).join('');
    fillCellTitles(body);
  }

  function outboundDeletable(row) {
    return row.id != null && !row.confirmed && row.confirmation_id == null;
  }

  function renderOutboundBarcodeRows(body, rows) {
    body.innerHTML = (rows || []).map((row) => (
      '<tr>'
      + '<td>' + esc(row.barcode) + '</td>'
      + '<td>' + esc(row.wearer_name || '着用者なし') + '</td>'
      + '<td>' + esc(row.product_name || '—') + '</td>'
      + '<td>' + esc(row.size || '—') + '</td>'
      + '<td class="cs-history-action">'
      + (outboundDeletable(row) ? '<button type="button" data-cancel-id="' + esc(row.id) + '">削除</button>' : '')
      + '</td>'
      + '</tr>'
    )).join('');
    fillCellTitles(body);
  }

  function showOutboundBarcodeMessage(text) {
    const node = $('#cs-outbound-barcode-message');
    if (!node) return;
    node.textContent = text || '';
    node.hidden = !text;
  }

  function renderPendingInbound() {
    if (!OUTBOUND_PAGE) return;
    const body = $('#cs-pending-inbound-rows');
    const empty = $('#cs-pending-inbound-empty');
    if (!body || !empty) return;
    body.innerHTML = pendingInbound.map((row) => {
      const current = outboundCustomerSelected(outboundScope) && String(row.customer_id) === String(outboundScope.customer_id);
      return '<tr class="cs-pending-row' + (current ? ' is-current' : '') + '" data-pending-customer-id="' + esc(row.customer_id) + '"'
        + ' tabindex="0"' + (current ? ' aria-current="true"' : '') + '>'
        + '<td>' + esc(row.customer_name || '—') + '</td>'
        + '<td>' + esc(row.count) + '</td>'
        + '<td>' + esc(row.inbound_date || '—') + '</td>'
        + '</tr>';
    }).join('');
    fillCellTitles(body);
    empty.hidden = !!pendingInbound.length;
  }

  function renderOutboundCompare() {
    if (!OUTBOUND_PAGE) return;
    const card = $('#cs-outbound-compare');
    if (!card) return;
    const selected = outboundCustomerSelected(outboundScope);
    card.hidden = !selected;
    if (!selected) {
      outboundCompare = null;
      closeOutboundBarcodesPopup();
      return;
    }
    const data = outboundCompare || {
      products: [],
      inbound_count: 0,
      outbound_count: 0,
      matched: false,
      inbound_barcodes: [],
      outbound_barcodes: [],
    };
    const products = data.products || [];
    const productBody = $('#cs-outbound-product-rows');
    const productEmpty = $('#cs-outbound-product-empty');
    productBody.innerHTML = products.map((row) => (
      '<tr data-product-name="' + esc(row.product_name) + '">'
      + '<td>' + esc(row.product_name || '—') + '</td>'
      + '<td>' + esc(row.inbound_count) + '</td>'
      + '<td>' + esc(row.outbound_count) + '</td>'
      + '<td class="' + markClass(!!row.matched) + '">' + markText(!!row.matched) + '</td>'
      + '</tr>'
    )).join('');
    fillCellTitles(productBody);
    productEmpty.hidden = !!products.length;
    $('#cs-outbound-inbound-total').textContent = String(data.inbound_count || 0);
    $('#cs-outbound-outbound-total').textContent = String(data.outbound_count || 0);
    const totalMark = $('#cs-outbound-total-mark');
    totalMark.textContent = markText(!!data.matched);
    totalMark.className = markClass(!!data.matched);
    const remainingRows = remainingInboundRows(data);
    const remainingCount = $('#cs-outbound-remaining-count');
    if (remainingCount) remainingCount.textContent = '入荷: ' + remainingRows.length + '点';
    renderBarcodeRows($('#cs-outbound-inbound-rows'), remainingRows);
    $('#cs-outbound-inbound-empty').hidden = !!remainingRows.length;
    const outboundRows = data.outbound_barcodes || [];
    renderOutboundBarcodeRows($('#cs-outbound-barcode-rows'), outboundRows);
    $('#cs-outbound-barcode-empty').hidden = !!outboundRows.length;
  }

  function showResult(row) {
    const box = $('#cs-result');
    if (!row) {
      box.hidden = true;
      box.innerHTML = '';
      return;
    }
    box.hidden = false;
    box.innerHTML = '<dl>'
      + '<div><dt>バーコード</dt><dd>' + esc(row.barcode) + '</dd></div>'
      + '<div><dt>入荷か出荷か</dt><dd>' + esc(row.direction) + '</dd></div>'
      + '<div><dt>顧客</dt><dd>' + esc(row.customer_name || '—') + '</dd></div>'
      + '<div><dt>着用者</dt><dd>' + esc(row.wearer_name || '着用者なし') + '</dd></div>'
      + '<div><dt>商品</dt><dd>' + esc(row.product_name || '—') + '</dd></div>'
      + '<div><dt>サイズ</dt><dd>' + esc(row.size || '—') + '</dd></div>'
      + '<div><dt>拠点</dt><dd>' + esc(row.site_name || '—') + '</dd></div>'
      + '</dl>';
  }

  function dash(value) {
    const text = String(value ?? '').trim();
    return text || '—';
  }

  function historyHeadHtml() {
    return '<thead><tr class="cs-history-head">'
      + '<th>バーコード</th><th>部署名</th><th>管理番号</th><th>個人名</th>'
      + '<th>商品名</th><th>サイズ</th><th>状態</th><th></th>'
      + '</tr></thead>';
  }

  function historyActionHtml(row) {
    return row.confirmed
      ? '確定済'
      : '<button type="button" data-cancel-id="' + esc(row.id) + '">取り消す</button>';
  }

  function historyRowHtml(row) {
    const action = '<td class="cs-history-action">' + historyActionHtml(row) + '</td>';
    return '<tr class="cs-history-item" data-record-id="' + esc(row.id) + '">'
      + '<td>' + esc(dash(row.barcode)) + '</td>'
      + '<td>' + esc(dash(row.department)) + '</td>'
      + '<td>' + esc(dash(row.employee_code)) + '</td>'
      + '<td>' + esc(row.wearer_name || '着用者なし') + '</td>'
      + '<td>' + esc(dash(row.product_name)) + '</td>'
      + '<td>' + esc(dash(row.size)) + '</td>'
      + '<td>工場入荷</td>'
      + action
      + '</tr>';
  }

  function renderHistory(rows) {
    historyRows = pageHistory(rows);
    const body = $('#cs-history-rows');
    const empty = $('#cs-history-empty');
    if (!body || !empty) return;
    if (!historyRows.length) {
      body.innerHTML = '';
      empty.hidden = false;
      return;
    }
    body.innerHTML = '<table class="cs-history-table cs-fit-table">'
      + historyHeadHtml()
      + '<tbody>' + historyRows.map(historyRowHtml).join('') + '</tbody>'
      + '</table>';
    fillCellTitles(body);
    empty.hidden = true;
  }

  function prependHistory(row) {
    if (!row || row.duplicate) {
      renderHistory(historyRows);
      return;
    }
    if (row.direction !== PAGE_DIRECTION) {
      renderHistory(historyRows);
      return;
    }
    historyRows = [row].concat(historyRows.filter((item) => item.id !== row.id));
    renderHistory(historyRows);
  }

  function renderMatch(customers) {
    const body = $('#cs-match-rows');
    const empty = $('#cs-match-empty');
    if (!body || !empty) return;
    matchCustomers = customers || [];
    const selected = outboundCustomerSelected(outboundScope);
    const list = selected
      ? matchCustomers.filter((row) => String(row.customer_id) === String(outboundScope.customer_id))
      : [];
    empty.textContent = selected ? '突き合わせる未確定の記録はありません。' : '顧客を選んでください。';
    body.innerHTML = list.map((row) => {
      const matched = !!row.matched;
      const products = row.products || [];
      const productRows = products.map((item) => (
        '<tr data-product-name="' + esc(item.product_name) + '">'
        + '<td>' + esc(item.product_name || '—') + '</td>'
        + '<td>' + esc(item.inbound_count) + '</td>'
        + '<td>' + esc(item.outbound_count) + '</td>'
        + '<td class="' + markClass(!!item.matched) + '">' + markText(!!item.matched) + '</td>'
        + '</tr>'
      )).join('');
      return '<div class="cs-match-customer" data-customer-id="' + esc(row.customer_id) + '">'
        + '<div class="cs-match-head">'
        + '<strong>' + esc(row.customer_name || '—') + '</strong>'
        + '<button type="button" class="primary cs-confirm" data-confirm-id="' + esc(row.customer_id) + '"'
        + (matched ? '' : ' disabled') + '>確定する</button>'
        + '</div>'
        + '<div class="cs-table-wrap"><table class="cs-fit-table cs-cols-match"><thead><tr>'
        + '<th>商品名</th><th>入荷枚数</th><th>出荷枚数</th><th>判定</th>'
        + '</tr></thead><tbody>' + productRows + '</tbody></table></div>'
        + '</div>';
    }).join('');
    fillCellTitles(body);
    empty.hidden = !!list.length;
  }

  function renderConfirmations(rows) {
    const body = $('#cs-confirm-rows');
    const empty = $('#cs-confirm-empty');
    if (!body || !empty) return;
    const list = rows || [];
    body.innerHTML = list.map((row) => (
      '<tr data-confirmation-id="' + esc(row.id) + '">'
      + '<td>' + esc(row.delivery_date) + '</td>'
      + '<td>' + esc(row.confirmed_at) + '</td>'
      + '<td>' + esc(row.customer_name || '—') + '</td>'
      + '<td>' + esc(row.inbound_count) + '</td>'
      + '<td>' + esc(row.outbound_count) + '</td>'
      + '</tr>'
    )).join('');
    fillCellTitles(body);
    empty.hidden = !!list.length;
  }

  async function api(url, body) {
    const response = await fetch(url, body
      ? { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Desk-Request': '1' }, body: JSON.stringify(body), signal: pageAbort.signal }
      : { cache: 'no-store', signal: pageAbort.signal });
    const result = await response.json().catch(() => ({}));
    if (response.status === 401) {
      location.replace('/');
      throw Error(result.error || 'ログインしてからクリーニング仕分けを開いてください。');
    }
    if (!response.ok) throw Error(result.error || '処理できませんでした。');
    return result;
  }

  async function loadHistory() {
    const data = await api('/api/cleaning-sort/history');
    applyCounts(data);
    renderHistory(data.rows || []);
  }

  async function loadConfirmations() {
    if (!$('#cs-confirm-rows')) return;
    const data = await api('/api/cleaning-sort/confirmations');
    renderConfirmations(data.rows || []);
  }

  function refreshMatch() {
    if (!$('#cs-match-rows')) return;
    const seq = ++matchSeq;
    api('/api/cleaning-sort/match').then((data) => {
      if (seq !== matchSeq) return;
      renderMatch(data.customers || []);
    }).catch((error) => {
      if (seq !== matchSeq || aborted(error)) return;
      showMatchMessage(error.message, 'bad');
    });
  }

  function refreshPendingInbound() {
    if (!OUTBOUND_PAGE || !$('#cs-pending-inbound-rows')) return;
    const seq = ++pendingSeq;
    api('/api/cleaning-sort/unconfirmed-inbound').then((data) => {
      if (seq !== pendingSeq) return;
      pendingInbound = data.rows || [];
      renderPendingInbound();
    }).catch((error) => {
      if (seq !== pendingSeq || aborted(error)) return;
      showMessage(error.message, 'bad');
    });
  }

  async function loadOutboundCompare() {
    if (!OUTBOUND_PAGE) return;
    const seq = ++compareSeq;
    if (!outboundCustomerSelected(outboundScope)) {
      outboundCompare = null;
      renderOutboundCompare();
      return;
    }
    try {
      const data = await api('/api/cleaning-sort/outbound-compare');
      if (seq !== compareSeq) return;
      applyOutboundCustomer(data);
      outboundCompare = data;
      renderOutboundCompare();
    } catch (error) {
      if (seq !== compareSeq || aborted(error)) return;
      showMessage(error.message, 'bad');
    }
  }

  async function drainQueue() {
    if (saving) return;
    saving = true;
    while (scanQueue.length) {
      const item = scanQueue.shift();
      try {
        const row = await api('/api/cleaning-sort/record', {
          direction: PAGE_DIRECTION,
          barcode: item.barcode,
          recorded_date: item.recorded_date,
        });
        applyCounts(row);
        applySession(row);
        showResult(row);
        prependHistory(row);
        if (row.duplicate) {
          showMessage(PAGE_DIRECTION + 'はすでに未確定で格納されています。', 'ok');
        } else {
          showMessage(PAGE_DIRECTION + 'を記録しました。', 'ok');
        }
        refreshMatch();
        refreshPendingInbound();
        await loadOutboundCompare();
      } catch (error) {
        showResult(null);
        showMessage(error.message, 'bad');
      }
    }
    saving = false;
  }

  document.querySelectorAll('table.cs-fit-table').forEach(fillCellTitles);

  async function boot() {
    try {
      const me = await fetch('/api/me', { cache: 'no-store', signal: pageAbort.signal });
      const payload = await me.json();
      if (!payload.user || payload.user.must_change) {
        location.replace('/');
        return;
      }
      $('#cs-user-name').textContent = payload.user.name || '';
      if (INBOUND_PAGE) {
        applySession(await api('/api/cleaning-sort/group-inbound'));
        applyCustomer(await api('/api/cleaning-sort/inbound-customer'));
      }
      if (OUTBOUND_PAGE) {
        applyOutboundCustomer(await api('/api/cleaning-sort/outbound-customer'));
        await loadOutboundCompare();
      }
      await loadHistory();
      await loadConfirmations();
      refreshMatch();
      refreshPendingInbound();
    } catch (error) {
      if (aborted(error)) return;
      showMessage(error.message, 'bad');
    }
  }

  if (INBOUND_PAGE) {
    $('#cs-group-start').addEventListener('click', async () => {
      try {
        applySession(await api('/api/cleaning-sort/group-inbound', { action: 'start' }));
        if (!$('#cs-barcode').disabled) $('#cs-barcode').focus();
      } catch (error) {
        showMessage(error.message, 'bad');
      }
    });

    $('#cs-group-clear').addEventListener('click', async () => {
      try {
        applySession(await api('/api/cleaning-sort/group-inbound', { action: 'clear' }));
        if (!$('#cs-barcode').disabled) $('#cs-barcode').focus();
      } catch (error) {
        showMessage(error.message, 'bad');
      }
    });
  }

  if ($('#cs-customer-pick')) {
    $('#cs-customer-pick').addEventListener('click', () => {
      openPicker('customer');
    });
  }

  if ($('#cs-site-pick')) {
    $('#cs-site-pick').addEventListener('click', () => {
      openPicker('site');
    });
  }

  if ($('#cs-department-pick')) {
    $('#cs-department-pick').addEventListener('click', () => {
      openPicker('department');
    });
  }

  if ($('#cs-customer-close')) {
    $('#cs-customer-close').addEventListener('click', () => {
      closeCustomerPopup();
      if (!$('#cs-barcode').disabled) $('#cs-barcode').focus();
    });
  }

  if ($('#cs-customer-popup')) {
    $('#cs-customer-popup').addEventListener('click', (event) => {
      if (event.target === $('#cs-customer-popup')) {
        closeCustomerPopup();
        if (!$('#cs-barcode').disabled) $('#cs-barcode').focus();
      }
    });
  }

  if ($('#cs-customer-search')) {
    $('#cs-customer-search').addEventListener('input', renderPickerChoices);
  }

  async function selectScope(body) {
    applySession(await api(SCOPE_URL, body));
    closeCustomerPopup();
    await loadOutboundCompare();
    if (!$('#cs-barcode').disabled) $('#cs-barcode').focus();
  }

  if ($('#cs-customer-list')) {
    $('#cs-customer-list').addEventListener('click', async (event) => {
    const customerButton = event.target.closest('[data-pick-customer-id]');
    const siteButton = event.target.closest('[data-pick-site-id]');
    const departmentButton = event.target.closest('[data-pick-department]');
    try {
      if (customerButton) {
        await selectScope({
          action: 'select',
          customer_id: Number(customerButton.dataset.pickCustomerId),
        });
      } else if (siteButton) {
        await selectScope({
          action: 'select_site',
          site_id: siteButton.dataset.pickSiteId,
        });
      } else if (departmentButton) {
        await selectScope({
          action: 'select_department',
          department: departmentButton.dataset.pickDepartment,
        });
      }
    } catch (error) {
      showMessage(error.message, 'bad');
    }
    });
  }

  async function clearCustomer() {
    try {
      applySession(await api(SCOPE_URL, { action: 'clear' }));
      await loadOutboundCompare();
      if (!$('#cs-barcode').disabled) $('#cs-barcode').focus();
    } catch (error) {
      showMessage(error.message, 'bad');
    }
  }

  $('#cs-customer-clear').addEventListener('click', clearCustomer);

  if ($('#cs-department-clear')) {
    $('#cs-department-clear').addEventListener('click', async () => {
      try {
        applySession(await api(SCOPE_URL, { action: 'clear_department' }));
        if (!$('#cs-barcode').disabled) $('#cs-barcode').focus();
      } catch (error) {
        showMessage(error.message, 'bad');
      }
    });
  }

  if ($('#cs-site-clear')) {
    $('#cs-site-clear').addEventListener('click', async () => {
      try {
        applySession(await api(SCOPE_URL, { action: 'clear_site' }));
        if (!$('#cs-barcode').disabled) $('#cs-barcode').focus();
      } catch (error) {
        showMessage(error.message, 'bad');
      }
    });
  }

  if (OUTBOUND_PAGE) {
    $('#cs-match-customer-pick').addEventListener('click', () => {
      openPicker('customer');
    });
    $('#cs-match-customer-clear').addEventListener('click', clearCustomer);

    const pendingRows = $('#cs-pending-inbound-rows');
    const pickPending = async (event) => {
      const row = event.target.closest('[data-pending-customer-id]');
      if (!row) return;
      try {
        await selectScope({ action: 'select', customer_id: Number(row.dataset.pendingCustomerId) });
      } catch (error) {
        showMessage(error.message, 'bad');
      }
    };
    pendingRows.addEventListener('click', pickPending);
    pendingRows.addEventListener('keydown', (event) => {
      if (event.key !== 'Enter' && event.key !== ' ') return;
      event.preventDefault();
      pickPending(event);
    });

    $('#cs-outbound-barcode-rows').addEventListener('click', (event) => {
      const button = event.target.closest('[data-cancel-id]');
      if (button) cancelRecord(button, 'この出荷記録を削除しますか？');
    });

    $('#cs-outbound-barcodes-open').addEventListener('click', async () => {
      try {
        showOutboundBarcodeMessage('');
        await loadOutboundCompare();
        $('#cs-outbound-barcodes-popup').hidden = false;
      } catch (error) {
        showMessage(error.message, 'bad');
      }
    });

    $('#cs-outbound-barcodes-close').addEventListener('click', () => {
      closeOutboundBarcodesPopup();
      if (!$('#cs-barcode').disabled) $('#cs-barcode').focus();
    });

    $('#cs-outbound-barcodes-popup').addEventListener('click', (event) => {
      if (event.target === $('#cs-outbound-barcodes-popup')) {
        closeOutboundBarcodesPopup();
        if (!$('#cs-barcode').disabled) $('#cs-barcode').focus();
      }
    });
  }

  $('#cs-scan-form').addEventListener('submit', (event) => {
    event.preventDefault();
    const barcode = $('#cs-barcode').value.trim();
    if (!barcode) {
      showMessage('バーコードを入力してください。', 'bad');
      return;
    }
    const recordedDate = recordDateValue();
    $('#cs-barcode').value = '';
    $('#cs-barcode').focus();
    if (!validRecordDate(recordedDate)) {
      showMessage('日付を確認してください。', 'bad');
      return;
    }
    scanQueue.push({ direction: PAGE_DIRECTION, barcode, recorded_date: recordedDate });
    drainQueue();
  });

  async function cancelRecord(button, question) {
    if (!confirm(question)) return;
    showOutboundBarcodeMessage('');
    try {
      const result = await api('/api/cleaning-sort/cancel', { id: Number(button.dataset.cancelId) });
      applyCounts(result);
      showMessage('記録を取り消しました。', 'ok');
      await loadHistory();
      refreshMatch();
      refreshPendingInbound();
      await loadOutboundCompare();
    } catch (error) {
      showMessage(error.message, 'bad');
      showOutboundBarcodeMessage(error.message);
    }
  }

  if ($('#cs-history-rows')) {
    $('#cs-history-rows').addEventListener('click', (event) => {
      const button = event.target.closest('[data-cancel-id]');
      if (button) cancelRecord(button, 'この記録を取り消しますか？');
    });
  }

  if ($('#cs-match-rows')) {
    $('#cs-match-rows').addEventListener('click', async (event) => {
      const button = event.target.closest('[data-confirm-id]');
      if (!button || button.disabled) return;
      const deliveryDate = deliveryDateValue();
      if (!validRecordDate(deliveryDate)) {
        showMatchMessage('日付を確認してください。', 'bad');
        return;
      }
      try {
        const result = await api('/api/cleaning-sort/confirm', { customer_id: Number(button.dataset.confirmId), delivery_date: deliveryDate });
        applyCounts(result);
        renderHistory(result.rows || []);
        showMatchMessage('確定しました。納品日 ' + (result.confirmation && result.confirmation.delivery_date || ''), 'ok');
        await loadConfirmations();
        refreshMatch();
        refreshPendingInbound();
        await loadOutboundCompare();
      } catch (error) {
        showMatchMessage(error.message, 'bad');
        refreshMatch();
      }
    });
  }

  initRecordDate();
  initDeliveryDate();
  setScanEnabled();
  renderGroup();
  renderCustomer();
  renderOutboundCompare();
  boot();
})();
