(() => {
  'use strict';

  const $ = (sel) => document.querySelector(sel);
  const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (ch) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[ch]));

  const PAGE_DIRECTION = document.body.dataset.csDirection === '出荷' ? '出荷' : '入荷';
  const INBOUND_PAGE = PAGE_DIRECTION === '入荷';
  const OUTBOUND_PAGE = PAGE_DIRECTION === '出荷';

  const scanQueue = [];
  let saving = false;
  let matchSeq = 0;
  let compareSeq = 0;
  let counts = { unconfirmed_inbound: 0, unconfirmed_outbound: 0 };
  let historyRows = [];
  let groupInbound = { active: false, customer_id: null, customer_name: '', category: '' };
  let inboundCustomer = { customer_id: null, customer_name: '' };
  let outboundCustomer = { customer_id: null, customer_name: '' };
  let outboundCompare = null;
  let customerChoices = [];
  let customersLoaded = false;

  function direction() {
    return PAGE_DIRECTION;
  }

  function pageHistory(rows) {
    return (rows || []).filter((row) => row.direction === PAGE_DIRECTION);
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
    node.textContent = text || '';
    node.className = kind || '';
  }

  function renderCount() {
    const kind = direction();
    const node = $('#cs-count');
    const n = kind === '入荷' ? counts.unconfirmed_inbound : counts.unconfirmed_outbound;
    node.textContent = '未確定の' + kind + ': ' + n + '点';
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

  function applyCustomer(data) {
    if (!INBOUND_PAGE) return;
    if (!data || !('inbound_customer_id' in data)) return;
    inboundCustomer = {
      customer_id: data.inbound_customer_id == null ? null : data.inbound_customer_id,
      customer_name: data.inbound_customer_name || '',
    };
    renderCustomer();
  }

  function applyOutboundCustomer(data) {
    if (!OUTBOUND_PAGE) return;
    if (!data || !('outbound_customer_id' in data)) return;
    outboundCustomer = {
      customer_id: data.outbound_customer_id == null ? null : data.outbound_customer_id,
      customer_name: data.outbound_customer_name || '',
    };
    renderCustomer();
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

  function selectedCustomer() {
    return OUTBOUND_PAGE ? outboundCustomer : inboundCustomer;
  }

  function renderCustomer() {
    const inbound = INBOUND_PAGE ? !groupInbound.active : OUTBOUND_PAGE;
    const bar = $('#cs-customer-bar');
    const pick = $('#cs-customer-pick');
    const name = $('#cs-customer-name');
    const clear = $('#cs-customer-clear');
    if (!bar || !pick || !name || !clear) return;
    bar.hidden = !inbound;
    if (!inbound) {
      closeCustomerPopup();
      return;
    }
    const current = selectedCustomer();
    const decided = current.customer_id != null;
    pick.hidden = decided;
    name.hidden = !decided;
    name.textContent = decided ? (current.customer_name || '—') : '';
    clear.hidden = !decided;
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

  function renderCustomerChoices() {
    const list = $('#cs-customer-list');
    const q = customerQuery();
    const found = customerChoices.filter((row) => {
      const hay = [row.name, row.kana].join(' ').normalize('NFKC').toLowerCase();
      return !q || hay.includes(q);
    });
    if (!found.length) {
      list.innerHTML = '<p class="cs-popup-empty">該当する顧客がありません。</p>';
      return;
    }
    list.innerHTML = found.map((row) => (
      '<button type="button" data-pick-customer-id="' + esc(row.id) + '">' + esc(row.name || '—') + '</button>'
    )).join('');
  }

  async function openCustomerPopup() {
    const popup = $('#cs-customer-popup');
    popup.hidden = false;
    $('#cs-customer-search').value = '';
    if (!customersLoaded) {
      $('#cs-customer-list').innerHTML = '';
      try {
        const data = await api('/api/cleaning-sort/customers');
        customerChoices = data.customers || [];
        customersLoaded = true;
      } catch (error) {
        closeCustomerPopup();
        showMessage(error.message, 'bad');
        return;
      }
    }
    renderCustomerChoices();
    $('#cs-customer-search').focus();
  }

  function markClass(matched) {
    return matched ? 'cs-match-ok' : 'cs-match-ng';
  }

  function markText(matched) {
    return matched ? '◎' : '×';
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
  }

  function renderOutboundCompare() {
    if (!OUTBOUND_PAGE) return;
    const card = $('#cs-outbound-compare');
    if (!card) return;
    const decided = outboundCustomer.customer_id != null;
    card.hidden = !decided;
    if (!decided) {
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
    productEmpty.hidden = !!products.length;
    $('#cs-outbound-inbound-total').textContent = String(data.inbound_count || 0);
    $('#cs-outbound-outbound-total').textContent = String(data.outbound_count || 0);
    const totalMark = $('#cs-outbound-total-mark');
    totalMark.textContent = markText(!!data.matched);
    totalMark.className = markClass(!!data.matched);
    const inboundRows = data.inbound_barcodes || [];
    renderBarcodeRows($('#cs-outbound-inbound-rows'), inboundRows);
    $('#cs-outbound-inbound-empty').hidden = !!inboundRows.length;
    const outboundRows = data.outbound_barcodes || [];
    renderBarcodeRows($('#cs-outbound-barcode-rows'), outboundRows);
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

  function renderHistory(rows) {
    historyRows = pageHistory(rows);
    const body = $('#cs-history-rows');
    const empty = $('#cs-history-empty');
    body.innerHTML = historyRows.map((row) => (
      '<tr data-record-id="' + esc(row.id) + '">'
      + '<td>' + esc(row.recorded_at) + '</td>'
      + '<td>' + esc(row.direction) + '</td>'
      + '<td>' + esc(row.barcode) + '</td>'
      + '<td>' + esc(row.customer_name || '—') + '</td>'
      + '<td>' + esc(row.wearer_name || '着用者なし') + '</td>'
      + '<td>' + esc(row.product_name || '—') + '</td>'
      + '<td>' + esc(row.size || '—') + '</td>'
      + '<td>' + esc(row.site_name || '—') + '</td>'
      + '<td>' + (row.confirmed
        ? '確定済'
        : '<button type="button" data-cancel-id="' + esc(row.id) + '">取り消す</button>')
      + '</td>'
      + '</tr>'
    )).join('');
    empty.hidden = !!historyRows.length;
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
    const list = customers || [];
    body.innerHTML = list.map((row) => {
      const matched = !!row.matched;
      return '<tr data-customer-id="' + esc(row.customer_id) + '">'
        + '<td>' + esc(row.customer_name || '—') + '</td>'
        + '<td>' + esc(row.inbound_count) + '</td>'
        + '<td>' + esc(row.outbound_count) + '</td>'
        + '<td class="' + (matched ? 'cs-match-ok' : 'cs-match-ng') + '">' + (matched ? '一致' : '不一致') + '</td>'
        + '<td><button type="button" class="primary cs-confirm" data-confirm-id="' + esc(row.customer_id) + '"'
        + (matched ? '' : ' disabled') + '>確定する</button></td>'
        + '</tr>';
    }).join('');
    empty.hidden = !!list.length;
  }

  function renderConfirmations(rows) {
    const body = $('#cs-confirm-rows');
    const empty = $('#cs-confirm-empty');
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
    empty.hidden = !!list.length;
  }

  async function api(url, body) {
    const response = await fetch(url, body
      ? { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Desk-Request': '1' }, body: JSON.stringify(body) }
      : { cache: 'no-store' });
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
    const data = await api('/api/cleaning-sort/confirmations');
    renderConfirmations(data.rows || []);
  }

  function refreshMatch() {
    const seq = ++matchSeq;
    api('/api/cleaning-sort/match').then((data) => {
      if (seq !== matchSeq) return;
      renderMatch(data.customers || []);
    }).catch((error) => {
      if (seq !== matchSeq) return;
      showMatchMessage(error.message, 'bad');
    });
  }

  async function loadOutboundCompare() {
    if (!OUTBOUND_PAGE) return;
    const seq = ++compareSeq;
    if (outboundCustomer.customer_id == null) {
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
      if (seq !== compareSeq) return;
      showMessage(error.message, 'bad');
    }
  }

  async function drainQueue() {
    if (saving) return;
    saving = true;
    while (scanQueue.length) {
      const item = scanQueue.shift();
      try {
        const row = await api('/api/cleaning-sort/record', { direction: PAGE_DIRECTION, barcode: item.barcode });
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
        await loadOutboundCompare();
      } catch (error) {
        showResult(null);
        showMessage(error.message, 'bad');
      }
    }
    saving = false;
  }

  async function boot() {
    try {
      const me = await fetch('/api/me', { cache: 'no-store' });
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
    } catch (error) {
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

  if (INBOUND_PAGE || OUTBOUND_PAGE) {
    $('#cs-customer-pick').addEventListener('click', () => {
      openCustomerPopup();
    });

    $('#cs-customer-close').addEventListener('click', () => {
      closeCustomerPopup();
      if (!$('#cs-barcode').disabled) $('#cs-barcode').focus();
    });

    $('#cs-customer-popup').addEventListener('click', (event) => {
      if (event.target === $('#cs-customer-popup')) {
        closeCustomerPopup();
        if (!$('#cs-barcode').disabled) $('#cs-barcode').focus();
      }
    });

    $('#cs-customer-search').addEventListener('input', renderCustomerChoices);

    $('#cs-customer-list').addEventListener('click', async (event) => {
      const button = event.target.closest('[data-pick-customer-id]');
      if (!button) return;
      try {
        const url = OUTBOUND_PAGE ? '/api/cleaning-sort/outbound-customer' : '/api/cleaning-sort/inbound-customer';
        applySession(await api(url, {
          action: 'select',
          customer_id: Number(button.dataset.pickCustomerId),
        }));
        closeCustomerPopup();
        await loadOutboundCompare();
        if (!$('#cs-barcode').disabled) $('#cs-barcode').focus();
      } catch (error) {
        showMessage(error.message, 'bad');
      }
    });

    $('#cs-customer-clear').addEventListener('click', async () => {
      try {
        const url = OUTBOUND_PAGE ? '/api/cleaning-sort/outbound-customer' : '/api/cleaning-sort/inbound-customer';
        applySession(await api(url, { action: 'clear' }));
        await loadOutboundCompare();
        if (!$('#cs-barcode').disabled) $('#cs-barcode').focus();
      } catch (error) {
        showMessage(error.message, 'bad');
      }
    });
  }

  if (OUTBOUND_PAGE) {
    $('#cs-outbound-barcodes-open').addEventListener('click', async () => {
      try {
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
    scanQueue.push({ direction: PAGE_DIRECTION, barcode });
    $('#cs-barcode').value = '';
    $('#cs-barcode').focus();
    drainQueue();
  });

  $('#cs-history-rows').addEventListener('click', async (event) => {
    const button = event.target.closest('[data-cancel-id]');
    if (!button) return;
    if (!confirm('この記録を取り消しますか？')) return;
    try {
      const result = await api('/api/cleaning-sort/cancel', { id: Number(button.dataset.cancelId) });
      applyCounts(result);
      showMessage('記録を取り消しました。', 'ok');
      await loadHistory();
      refreshMatch();
      await loadOutboundCompare();
    } catch (error) {
      showMessage(error.message, 'bad');
    }
  });

  $('#cs-match-rows').addEventListener('click', async (event) => {
    const button = event.target.closest('[data-confirm-id]');
    if (!button || button.disabled) return;
    try {
      const result = await api('/api/cleaning-sort/confirm', { customer_id: Number(button.dataset.confirmId) });
      applyCounts(result);
      renderHistory(result.rows || []);
      showMatchMessage('確定しました。納品日 ' + (result.confirmation && result.confirmation.delivery_date || ''), 'ok');
      await loadConfirmations();
      refreshMatch();
      await loadOutboundCompare();
    } catch (error) {
      showMatchMessage(error.message, 'bad');
      refreshMatch();
    }
  });

  setScanEnabled();
  renderGroup();
  renderCustomer();
  renderOutboundCompare();
  boot();
})();
