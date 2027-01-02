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
  let compareSeq = 0;
  let counts = { unconfirmed_inbound: 0, unconfirmed_outbound: 0 };
  let historyRows = [];
  let unconfirmedOutboundRows = [];
  let inboundCategory = '';
  let inboundScope = emptyScope();
  let outboundScope = emptyScope();
  let outboundCompare = null;
  let pendingSeq = 0;
  let pendingInbound = [];
  let pendingCustomerFilter = null;
  let pickerKind = 'customer';
  let pickerChoices = [];
  let exchangeArmed = false;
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
      locked: '',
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

  function pendingInboundDateValue() {
    const input = $('#cs-pending-inbound-date');
    return input ? String(input.value || '').trim() : '';
  }

  function initPendingInboundDate() {
    const input = $('#cs-pending-inbound-date');
    if (input) input.value = todayValue();
  }

  function unconfirmedInboundUrl() {
    const day = pendingInboundDateValue();
    if (!day) return '/api/cleaning-sort/unconfirmed-inbound';
    return '/api/cleaning-sort/unconfirmed-inbound?inbound_date=' + encodeURIComponent(day);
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

  function scopeFromInbound(data) {
    return {
      level: data.inbound_scope_level || '',
      customer_id: data.inbound_customer_id == null ? null : data.inbound_customer_id,
      customer_name: data.inbound_customer_name || '',
      site_id: data.inbound_site_id || '',
      site_name: data.inbound_site_name || '',
      department: data.inbound_department || '',
      locked: data.inbound_scope_locked || '',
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
      inbound_date: data.outbound_inbound_date || '',
      category: data.outbound_category || '',
      batch_selected: !!data.outbound_batch_selected,
    };
  }

  function outboundBatchSelected(scope) {
    return !!(scope && scope.customer_id != null && scope.inbound_date);
  }

  function batchKey(row) {
    return [
      row && row.customer_id,
      row && (row.inbound_date || ''),
      (row && (row.site_id || row.site_name)) || '',
      (row && row.department) || '',
      (row && row.category) || '',
    ].join('|');
  }

  function selectedBatchKey() {
    if (!outboundBatchSelected(outboundScope)) return '';
    return batchKey(outboundScope);
  }

  function pendingSearchQuery() {
    const input = $('#cs-pending-inbound-search');
    return input ? String(input.value || '').normalize('NFKC').toLowerCase() : '';
  }

  function visiblePendingInbound() {
    const query = pendingSearchQuery();
    return pendingInbound.filter((row) => {
      if (pendingCustomerFilter != null && String(row.customer_id) !== String(pendingCustomerFilter)) return false;
      if (!query) return true;
      const hay = [row.customer_name, row.site_name, row.department].join(' ').normalize('NFKC').toLowerCase();
      return hay.includes(query);
    });
  }

  function applyCustomer(data) {
    if (!INBOUND_PAGE) return;
    if (!data || !('inbound_customer_id' in data || 'inbound_scope_level' in data)) return;
    inboundScope = scopeFromInbound(data);
    inboundCategory = data.inbound_category || '';
    renderCustomer();
  }

  function applyOutboundCustomer(data) {
    if (!OUTBOUND_PAGE) return;
    if (!data || !('outbound_customer_id' in data || 'outbound_scope_level' in data)) return;
    outboundScope = scopeFromOutbound(data);
    renderCustomer();
    renderPendingInbound();
  }

  function applySession(data) {
    applyCustomer(data);
    applyOutboundCustomer(data);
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
      const customerName = selected ? (rangeLabel(scope) || scope.customer_name || '—') : '';
      name.hidden = !customerName;
      name.textContent = customerName;
      clear.hidden = !selected;
      return;
    }
    if (!pick) return;
    pick.hidden = scope.customer_id != null;
    const locked = scope.locked || '';
    if (sitePick) sitePick.hidden = scope.customer_id == null || (!!scope.site_id && !locked);
    if (departmentPick) departmentPick.hidden = !scope.site_id || locked === 'site' || (!!scope.department && locked !== 'department');
    const label = rangeLabel(scope);
    name.hidden = !label;
    name.textContent = label;
    clear.hidden = !scopeHasRange(scope);
    if (departmentClear) departmentClear.hidden = !scope.department || locked === 'department';
    if (siteClear) siteClear.hidden = !scope.site_id || !!locked;
    const category = $('.cs-category');
    if (category) category.hidden = scope.customer_id == null;
    const categoryValue = $('#cs-category-value');
    if (categoryValue) categoryValue.textContent = inboundCategory || 'すべて';
  }

  function closeCustomerPopup() {
    const popup = $('#cs-customer-popup');
    if (popup) popup.hidden = true;
  }

  function closeOutboundBarcodesPopup() {
    const popup = $('#cs-outbound-barcodes-popup');
    if (popup) popup.hidden = true;
  }

  function closeUnconfirmedOutboundPopup() {
    const popup = $('#cs-unconfirmed-outbound-popup');
    if (popup) popup.hidden = true;
  }

  function batchFromPendingRow(row) {
    return {
      customer_id: Number(row.dataset.pendingCustomerId),
      inbound_date: row.dataset.pendingInboundDate || '',
      site_id: row.dataset.pendingSiteId || '',
      site_name: row.dataset.pendingSiteName || '',
      department: row.dataset.pendingDepartment || '',
      category: row.dataset.pendingCategory || '',
    };
  }

  async function selectPendingBatch(row) {
    pendingCustomerFilter = null;
    applySession(await api(SCOPE_URL, Object.assign({ action: 'select_batch' }, batchFromPendingRow(row))));
    await loadOutboundCompare();
    if (!$('#cs-barcode').disabled) $('#cs-barcode').focus();
  }

  async function afterCustomerSelected() {
    const customerId = outboundScope.customer_id;
    const matches = pendingInbound.filter((row) => String(row.customer_id) === String(customerId));
    if (outboundBatchSelected(outboundScope) || matches.length === 1) {
      pendingCustomerFilter = matches.length > 1 ? customerId : null;
      if (!outboundBatchSelected(outboundScope) && matches.length === 1) {
        const rowEl = [...document.querySelectorAll('#cs-pending-inbound-rows tr')].find((node) => (
          String(node.dataset.pendingCustomerId) === String(matches[0].customer_id)
          && (node.dataset.pendingInboundDate || '') === (matches[0].inbound_date || '')
          && (node.dataset.pendingSiteId || '') === (matches[0].site_id || '')
          && (node.dataset.pendingDepartment || '') === (matches[0].department || '')
          && (node.dataset.pendingCategory || '') === (matches[0].category || '')
        ));
        if (rowEl) {
          await selectPendingBatch(rowEl);
          return;
        }
        applySession(await api(SCOPE_URL, {
          action: 'select_batch',
          customer_id: matches[0].customer_id,
          inbound_date: matches[0].inbound_date,
          site_id: matches[0].site_id,
          site_name: matches[0].site_name,
          department: matches[0].department,
          category: matches[0].category,
        }));
      }
    } else if (matches.length > 1) {
      pendingCustomerFilter = customerId;
    } else {
      pendingCustomerFilter = customerId;
    }
    renderPendingInbound();
    await loadOutboundCompare();
  }

  function setExchangeArmed(on) {
    exchangeArmed = !!on;
    const button = $('#cs-exchange');
    if (button) button.classList.toggle('is-armed', exchangeArmed);
  }

  function closeExchangeListPopup() {
    const popup = $('#cs-exchange-list-popup');
    if (popup) popup.hidden = true;
  }

  function exchangeStatusText(row) {
    if (row.status === '発行済み' && row.new_barcode) return '発行済み ' + row.new_barcode;
    return row.status || '交換待ち';
  }

  function renderExchangeList(rows) {
    const body = $('#cs-exchange-list-rows');
    const empty = $('#cs-exchange-list-empty');
    if (!body || !empty) return;
    const list = rows || [];
    body.innerHTML = list.map((row) => (
      '<tr>'
      + '<td>' + esc(row.old_barcode) + '</td>'
      + '<td>' + esc(row.customer_name || '—') + '</td>'
      + '<td>' + esc(row.wearer_name || '着用者なし') + '</td>'
      + '<td>' + esc(row.product_name || '—') + '</td>'
      + '<td>' + esc(row.size || '—') + '</td>'
      + '<td>' + esc(row.accepted_at || '—') + '</td>'
      + '<td>' + esc(exchangeStatusText(row)) + '</td>'
      + '<td class="cs-history-action">'
      + (row.can_cancel ? '<button type="button" data-exchange-cancel-id="' + esc(row.id) + '">取り消す</button>' : '')
      + '</td>'
      + '</tr>'
    )).join('');
    fillCellTitles(body);
    empty.hidden = !!list.length;
  }

  function showExchangeListMessage(text) {
    const node = $('#cs-exchange-list-message');
    if (!node) return;
    node.textContent = text || '';
    node.hidden = !text;
  }

  async function loadExchangeList() {
    const data = await api('/api/cleaning-sort/exchanges');
    renderExchangeList(data.rows || []);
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
      + (outboundDeletable(row) ? '<button type="button" data-cancel-id="' + esc(row.id) + '">出荷取消</button>' : '')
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

  function showUnconfirmedOutboundMessage(text) {
    const node = $('#cs-unconfirmed-outbound-message');
    if (!node) return;
    node.textContent = text || '';
    node.hidden = !text;
  }

  function outboundDateOf(row) {
    return String((row && row.recorded_at) || '').slice(0, 10);
  }

  function unconfirmedOutboundList(rows) {
    return (rows || []).filter((row) => (
      row
      && row.direction === '出荷'
      && !row.confirmed
      && row.confirmation_id == null
      && !row.cancelled
    )).slice().sort((a, b) => {
      const customer = String(a.customer_name || '').localeCompare(String(b.customer_name || ''), 'ja');
      if (customer) return customer;
      const date = outboundDateOf(b).localeCompare(outboundDateOf(a));
      if (date) return date;
      return Number(b.id || 0) - Number(a.id || 0);
    });
  }

  function renderUnconfirmedOutboundPopup() {
    const body = $('#cs-unconfirmed-outbound-rows');
    const empty = $('#cs-unconfirmed-outbound-empty');
    if (!body || !empty) return;
    body.innerHTML = unconfirmedOutboundRows.map((row) => (
      '<tr>'
      + '<td>' + esc(row.barcode) + '</td>'
      + '<td>' + esc(row.customer_name || '—') + '</td>'
      + '<td>' + esc(siteLabel(row.site_name)) + '</td>'
      + '<td>' + esc(row.department || '') + '</td>'
      + '<td>' + esc(row.product_name || '—') + '</td>'
      + '<td>' + esc(row.size || '—') + '</td>'
      + '<td>' + esc(outboundDateOf(row) || '—') + '</td>'
      + '<td class="cs-history-action">'
      + (outboundDeletable(row) ? '<button type="button" data-cancel-id="' + esc(row.id) + '">出荷取消</button>' : '')
      + '</td>'
      + '</tr>'
    )).join('');
    fillCellTitles(body);
    empty.hidden = !!unconfirmedOutboundRows.length;
  }

  function applyUnconfirmedOutboundRows(rows) {
    unconfirmedOutboundRows = unconfirmedOutboundList(rows);
    const popup = $('#cs-unconfirmed-outbound-popup');
    if (popup && !popup.hidden) renderUnconfirmedOutboundPopup();
  }

  async function loadUnconfirmedOutboundPopup() {
    const data = await api('/api/cleaning-sort/history');
    applyCounts(data);
    applyUnconfirmedOutboundRows(data.rows || []);
    renderUnconfirmedOutboundPopup();
    return data;
  }

  function renderPendingInbound() {
    if (!OUTBOUND_PAGE) return;
    const body = $('#cs-pending-inbound-rows');
    const empty = $('#cs-pending-inbound-empty');
    if (!body || !empty) return;
    const rows = visiblePendingInbound();
    const currentKey = selectedBatchKey();
    body.innerHTML = rows.map((row) => {
      const current = currentKey && batchKey(row) === currentKey;
      return '<tr class="cs-pending-row' + (current ? ' is-current' : '') + '"'
        + ' data-pending-customer-id="' + esc(row.customer_id) + '"'
        + ' data-pending-inbound-date="' + esc(row.inbound_date || '') + '"'
        + ' data-pending-site-id="' + esc(row.site_id || '') + '"'
        + ' data-pending-site-name="' + esc(row.site_name || '') + '"'
        + ' data-pending-department="' + esc(row.department || '') + '"'
        + ' data-pending-category="' + esc(row.category || '') + '"'
        + ' tabindex="0"' + (current ? ' aria-current="true"' : '') + '>'
        + '<td>' + esc(row.customer_name || '—') + '</td>'
        + '<td>' + esc(siteLabel(row.site_name)) + '</td>'
        + '<td>' + esc(row.department || '') + '</td>'
        + '<td>' + esc(row.category || '') + '</td>'
        + '<td>' + esc(row.count) + '</td>'
        + '<td>' + esc(row.inbound_date || '—') + '</td>'
        + '</tr>';
    }).join('');
    fillCellTitles(body);
    empty.textContent = pendingInboundDateValue()
      ? 'この日の未確定の入荷はありません。'
      : '未確定の入荷はありません。';
    empty.hidden = !!rows.length;
  }

  function outboundProductRows(data) {
    if (Array.isArray(data && data.products) && data.products.length) return data.products;
    const products = {};
    (data && data.inbound_barcodes || []).forEach((row) => {
      const key = row.product_name || '—';
      products[key] = products[key] || { product_name: key, inbound_count: 0, outbound_count: 0, matched: false };
      products[key].inbound_count += 1;
    });
    (data && data.outbound_barcodes || []).forEach((row) => {
      const key = row.product_name || '—';
      products[key] = products[key] || { product_name: key, inbound_count: 0, outbound_count: 0, matched: false };
      products[key].outbound_count += 1;
    });
    return Object.keys(products).sort().map((name) => {
      const row = products[name];
      row.matched = row.inbound_count === row.outbound_count;
      return row;
    });
  }

  function productJudgeOk(row) {
    return Number(row.inbound_count) === Number(row.outbound_count) || !!row.matched;
  }

  function renderOutboundProductRows(rows) {
    const body = $('#cs-outbound-product-rows');
    if (!body) return;
    body.innerHTML = (rows || []).map((row) => (
      '<tr>'
      + '<td>' + esc(row.product_name || '—') + '</td>'
      + '<td>' + esc(row.inbound_count) + '</td>'
      + '<td>' + esc(row.outbound_count) + '</td>'
      + '<td>' + (productJudgeOk(row) ? '◎' : '×') + '</td>'
      + '</tr>'
    )).join('');
    fillCellTitles(body);
  }

  function renderOutboundBarcodesPopup() {
    const body = $('#cs-outbound-barcode-rows');
    const empty = $('#cs-outbound-barcode-empty');
    if (!body || !empty) return;
    const outboundRows = (outboundCompare && outboundCompare.outbound_barcodes) || [];
    renderOutboundBarcodeRows(body, outboundRows);
    empty.hidden = !!outboundRows.length;
  }

  function renderOutboundCompare() {
    if (!OUTBOUND_PAGE) return;
    const card = $('#cs-outbound-compare');
    if (!card) return;
    const selected = outboundBatchSelected(outboundScope);
    card.hidden = !selected;
    const confirmButton = $('#cs-confirm');
    if (!selected) {
      outboundCompare = null;
      closeOutboundBarcodesPopup();
      if (confirmButton) confirmButton.disabled = true;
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
    const productRows = outboundProductRows(data);
    renderOutboundProductRows(productRows);
    const remainingRows = remainingInboundRows(data);
    const remainingCount = $('#cs-outbound-remaining-count');
    if (remainingCount) remainingCount.textContent = '未出荷: ' + remainingRows.length + '点';
    renderBarcodeRows($('#cs-outbound-inbound-rows'), remainingRows);
    $('#cs-outbound-inbound-empty').hidden = !!remainingRows.length;
    renderOutboundBarcodesPopup();
    if (confirmButton) {
      confirmButton.disabled = !productRows.length || productRows.some((row) => !productJudgeOk(row));
    }
  }

  function showResult(row) {
    const box = $('#cs-result');
    if (!box) return;
    if (OUTBOUND_PAGE || !row) {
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
      + '<div><dt>拠点</dt><dd>' + esc(siteLabel(row.site_name)) + '</dd></div>'
      + '</dl>';
  }

  function dash(value) {
    const text = String(value ?? '').trim();
    return text || '—';
  }

  function siteLabel(value) {
    const text = String(value ?? '').trim();
    return text || '拠点未設定';
  }

  function historyHeadHtml() {
    return '<thead><tr class="cs-history-head">'
      + '<th>バーコード</th>'
      + (INBOUND_PAGE ? '<th>顧客名</th><th>拠点名</th>' : '')
      + '<th>部署名</th><th>管理番号</th><th>個人名</th>'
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
      + (INBOUND_PAGE
        ? '<td>' + esc(dash(row.customer_name)) + '</td><td>' + esc(siteLabel(row.site_name)) + '</td>'
        : '')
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
      + '<td>' + esc(row.site_name || '') + '</td>'
      + '<td>' + esc(row.department || '') + '</td>'
      + '<td>' + esc(row.inbound_count) + '</td>'
      + '<td>' + esc(row.outbound_count) + '</td>'
      + '<td>' + esc(row.exchange_count || 0) + '</td>'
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
    applyUnconfirmedOutboundRows(data.rows || []);
  }

  async function loadConfirmations() {
    if (!$('#cs-confirm-rows')) return;
    const data = await api('/api/cleaning-sort/confirmations');
    renderConfirmations(data.rows || []);
  }

  function refreshPendingInbound() {
    if (!OUTBOUND_PAGE || !$('#cs-pending-inbound-rows')) return;
    const seq = ++pendingSeq;
    api(unconfirmedInboundUrl()).then((data) => {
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
    if (!outboundBatchSelected(outboundScope)) {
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
        if (OUTBOUND_PAGE && $('#cs-unconfirmed-outbound-popup') && !$('#cs-unconfirmed-outbound-popup').hidden) {
          await loadUnconfirmedOutboundPopup();
        }
        if (row.duplicate) {
          showMessage(PAGE_DIRECTION + 'はすでに未確定で格納されています。', 'ok');
        } else {
          showMessage(PAGE_DIRECTION + 'を記録しました。', 'ok');
        }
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
      const bootLoads = [loadHistory(), loadConfirmations()];
      if (INBOUND_PAGE) {
        bootLoads.push(api('/api/cleaning-sort/inbound-customer').then(applyCustomer));
      }
      if (OUTBOUND_PAGE) {
        bootLoads.push((async () => {
          applyOutboundCustomer(await api('/api/cleaning-sort/outbound-customer'));
          await loadOutboundCompare();
        })());
      }
      await Promise.all(bootLoads);
      refreshPendingInbound();
    } catch (error) {
      if (aborted(error)) return;
      showMessage(error.message, 'bad');
    }
  }

  if (INBOUND_PAGE && $('#cs-category-pick')) {
    const categoryPopup = $('#cs-category-popup');
    const categoryList = $('#cs-category-list');
    const closeCategoryPopup = () => {
      categoryPopup.hidden = true;
      if (!$('#cs-barcode').disabled) $('#cs-barcode').focus();
    };
    $('#cs-category-pick').addEventListener('click', () => {
      categoryList.querySelectorAll('[data-pick-category]').forEach((button) => {
        const current = button.dataset.pickCategory === inboundCategory;
        button.classList.toggle('is-current', current);
        button.setAttribute('aria-pressed', current ? 'true' : 'false');
      });
      categoryPopup.hidden = false;
    });
    $('#cs-category-close').addEventListener('click', closeCategoryPopup);
    categoryPopup.addEventListener('click', (event) => {
      if (event.target === categoryPopup) closeCategoryPopup();
    });
    categoryList.addEventListener('click', async (event) => {
      const button = event.target.closest('[data-pick-category]');
      if (!button) return;
      try {
        applySession(await api(SCOPE_URL, { action: 'select_category', category: button.dataset.pickCategory }));
        closeCategoryPopup();
      } catch (error) {
        closeCategoryPopup();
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
    if (OUTBOUND_PAGE && body && body.action === 'select') {
      await afterCustomerSelected();
    } else {
      pendingCustomerFilter = null;
      await loadOutboundCompare();
    }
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
      pendingCustomerFilter = null;
      renderPendingInbound();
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
    const pendingRows = $('#cs-pending-inbound-rows');
    const pickPending = async (event) => {
      const row = event.target.closest('[data-pending-customer-id]');
      if (!row) return;
      try {
        await selectPendingBatch(row);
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

    const pendingDate = $('#cs-pending-inbound-date');
    if (pendingDate) {
      pendingDate.addEventListener('change', () => refreshPendingInbound());
    }
    const pendingSearch = $('#cs-pending-inbound-search');
    if (pendingSearch) {
      pendingSearch.addEventListener('input', () => renderPendingInbound());
    }

    if ($('#cs-count') && OUTBOUND_PAGE) {
      $('#cs-count').addEventListener('click', async () => {
        const popup = $('#cs-unconfirmed-outbound-popup');
        if (!popup) return;
        showUnconfirmedOutboundMessage('');
        try {
          await loadUnconfirmedOutboundPopup();
          popup.hidden = false;
        } catch (error) {
          showMessage(error.message, 'bad');
        }
      });
    }
    if ($('#cs-unconfirmed-outbound-close')) {
      $('#cs-unconfirmed-outbound-close').addEventListener('click', () => {
        closeUnconfirmedOutboundPopup();
        if (!$('#cs-barcode').disabled) $('#cs-barcode').focus();
      });
    }
    if ($('#cs-unconfirmed-outbound-popup')) {
      $('#cs-unconfirmed-outbound-popup').addEventListener('click', (event) => {
        if (event.target === $('#cs-unconfirmed-outbound-popup')) {
          closeUnconfirmedOutboundPopup();
          if (!$('#cs-barcode').disabled) $('#cs-barcode').focus();
          return;
        }
        const button = event.target.closest('[data-cancel-id]');
        if (button) cancelRecord(button, 'この出荷を取り消しますか？');
      });
    }

    if ($('#cs-outbound-barcodes-open')) {
      $('#cs-outbound-barcodes-open').addEventListener('click', () => {
        const popup = $('#cs-outbound-barcodes-popup');
        if (!popup) return;
        showOutboundBarcodeMessage('');
        renderOutboundBarcodesPopup();
        popup.hidden = false;
      });
    }
    if ($('#cs-outbound-barcodes-close')) {
      $('#cs-outbound-barcodes-close').addEventListener('click', () => {
        closeOutboundBarcodesPopup();
        if (!$('#cs-barcode').disabled) $('#cs-barcode').focus();
      });
    }
    if ($('#cs-outbound-barcodes-popup')) {
      $('#cs-outbound-barcodes-popup').addEventListener('click', (event) => {
        if (event.target === $('#cs-outbound-barcodes-popup')) {
          closeOutboundBarcodesPopup();
          if (!$('#cs-barcode').disabled) $('#cs-barcode').focus();
          return;
        }
        const button = event.target.closest('[data-cancel-id]');
        if (button) cancelRecord(button, 'この出荷を取り消しますか？');
      });
    }

    const confirmButton = $('#cs-confirm');
    if (confirmButton) {
      confirmButton.addEventListener('click', async () => {
        if (confirmButton.disabled) return;
        const deliveryDate = deliveryDateValue();
        if (!validRecordDate(deliveryDate)) {
          showMatchMessage('日付を確認してください。', 'bad');
          return;
        }
        try {
          const result = await api('/api/cleaning-sort/confirm', {
            batches: [{
              customer_id: outboundScope.customer_id,
              inbound_date: outboundScope.inbound_date,
              site_id: outboundScope.site_id,
              site_name: outboundScope.site_name,
              department: outboundScope.department,
              category: outboundScope.category,
            }],
            delivery_date: deliveryDate,
          });
          applyCounts(result);
          renderHistory(result.rows || []);
          applyUnconfirmedOutboundRows(result.rows || []);
          showMatchMessage('確定しました。納品日 ' + (result.confirmation && result.confirmation.delivery_date || ''), 'ok');
          pendingCustomerFilter = null;
          await loadConfirmations();
          refreshPendingInbound();
          await loadOutboundCompare();
        } catch (error) {
          showMatchMessage(error.message, 'bad');
        }
      });
    }
    if ($('#cs-exchange-list-open')) {
      $('#cs-exchange-list-open').addEventListener('click', async () => {
        const popup = $('#cs-exchange-list-popup');
        if (!popup) return;
        showExchangeListMessage('');
        try {
          await loadExchangeList();
          popup.hidden = false;
        } catch (error) {
          showMessage(error.message, 'bad');
        }
      });
    }
    if ($('#cs-exchange-list-close')) {
      $('#cs-exchange-list-close').addEventListener('click', () => {
        closeExchangeListPopup();
        if (!$('#cs-barcode').disabled) $('#cs-barcode').focus();
      });
    }
    if ($('#cs-exchange-list-popup')) {
      $('#cs-exchange-list-popup').addEventListener('click', async (event) => {
        if (event.target === $('#cs-exchange-list-popup')) {
          closeExchangeListPopup();
          if (!$('#cs-barcode').disabled) $('#cs-barcode').focus();
          return;
        }
        const button = event.target.closest('[data-exchange-cancel-id]');
        if (!button) return;
        if (!confirm('この交換を取り消しますか？')) return;
        showExchangeListMessage('');
        try {
          await api('/api/cleaning-sort/exchange-cancel', { id: Number(button.dataset.exchangeCancelId) });
          await loadExchangeList();
          refreshPendingInbound();
          await loadOutboundCompare();
        } catch (error) {
          showExchangeListMessage(error.message);
        }
      });
    }
  }

  if ($('#cs-exchange')) {
    $('#cs-exchange').addEventListener('click', () => {
      setExchangeArmed(true);
      if (!$('#cs-barcode').disabled) $('#cs-barcode').focus();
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
    if (exchangeArmed) {
      setExchangeArmed(false);
      api('/api/cleaning-sort/exchanges', { barcode, page: PAGE_DIRECTION }).then((row) => {
        showResult({
          barcode: row.old_barcode,
          direction: '交換',
          customer_name: row.customer_name,
          wearer_name: row.wearer_name,
          product_name: row.product_name,
          size: row.size,
          site_name: row.site_name,
        });
        showMessage('交換待ち', 'ok');
        refreshPendingInbound();
        loadOutboundCompare();
      }).catch((error) => {
        showResult(null);
        showMessage(error.message, 'bad');
      });
      return;
    }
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
      refreshPendingInbound();
      await loadOutboundCompare();
      if ($('#cs-unconfirmed-outbound-popup') && !$('#cs-unconfirmed-outbound-popup').hidden) {
        renderUnconfirmedOutboundPopup();
      }
    } catch (error) {
      showMessage(error.message, 'bad');
      showOutboundBarcodeMessage(error.message);
      showUnconfirmedOutboundMessage(error.message);
    }
  }

  if ($('#cs-history-rows')) {
    $('#cs-history-rows').addEventListener('click', (event) => {
      const button = event.target.closest('[data-cancel-id]');
      if (button) cancelRecord(button, 'この記録を取り消しますか？');
    });
  }

  document.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape') return;
    const popup = $('#cs-unconfirmed-outbound-popup');
    if (!popup || popup.hidden) return;
    closeUnconfirmedOutboundPopup();
    if (!$('#cs-barcode').disabled) $('#cs-barcode').focus();
  });

  initRecordDate();
  initDeliveryDate();
  initPendingInboundDate();
  setScanEnabled();
  renderCustomer();
  renderOutboundCompare();
  boot();
})();
