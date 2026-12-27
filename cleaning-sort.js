(() => {
  'use strict';

  const $ = (sel) => document.querySelector(sel);
  const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (ch) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[ch]));

  const scanQueue = [];
  let saving = false;
  let matchSeq = 0;
  let counts = { unconfirmed_inbound: 0, unconfirmed_outbound: 0 };
  let historyRows = [];
  let groupInbound = { active: false, customer_id: null, customer_name: '', category: '' };

  function direction() {
    return document.querySelector('input[name="cs-direction"]:checked')?.value || '';
  }

  function setScanEnabled() {
    const ready = !!direction();
    $('#cs-barcode').disabled = !ready;
    $('#cs-record').disabled = !ready;
    if (ready) $('#cs-barcode').focus();
    renderCount();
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
    if (!kind) {
      node.textContent = '未確定の点数: —';
      return;
    }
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
    if (!data || typeof data.group_inbound !== 'boolean') return;
    groupInbound = {
      active: !!data.group_inbound,
      customer_id: data.group_customer_id == null ? null : data.group_customer_id,
      customer_name: data.group_customer_name || '',
      category: data.group_category || '',
    };
    renderGroup();
  }

  function renderGroup() {
    const start = $('#cs-group-start');
    const clear = $('#cs-group-clear');
    const box = $('#cs-group');
    start.hidden = !!groupInbound.active;
    clear.hidden = !groupInbound.active;
    if (groupInbound.active && groupInbound.customer_id != null && groupInbound.category) {
      box.hidden = false;
      box.textContent = (groupInbound.customer_name || '—') + ' / ' + groupInbound.category;
    } else {
      box.hidden = true;
      box.textContent = '';
    }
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
    historyRows = rows || [];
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

  async function drainQueue() {
    if (saving) return;
    saving = true;
    while (scanQueue.length) {
      const item = scanQueue.shift();
      try {
        const row = await api('/api/cleaning-sort/record', { direction: item.direction, barcode: item.barcode });
        applyCounts(row);
        applyGroup(row);
        showResult(row);
        prependHistory(row);
        if (row.duplicate) {
          showMessage(item.direction + 'はすでに未確定で格納されています。', 'ok');
        } else {
          showMessage(item.direction + 'を記録しました。', 'ok');
        }
        refreshMatch();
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
      applyGroup(await api('/api/cleaning-sort/group-inbound'));
      await loadHistory();
      await loadConfirmations();
      refreshMatch();
    } catch (error) {
      showMessage(error.message, 'bad');
    }
  }

  document.querySelectorAll('input[name="cs-direction"]').forEach((input) => {
    input.addEventListener('change', setScanEnabled);
  });

  $('#cs-group-start').addEventListener('click', async () => {
    try {
      applyGroup(await api('/api/cleaning-sort/group-inbound', { action: 'start' }));
      if (!$('#cs-barcode').disabled) $('#cs-barcode').focus();
    } catch (error) {
      showMessage(error.message, 'bad');
    }
  });

  $('#cs-group-clear').addEventListener('click', async () => {
    try {
      applyGroup(await api('/api/cleaning-sort/group-inbound', { action: 'clear' }));
      if (!$('#cs-barcode').disabled) $('#cs-barcode').focus();
    } catch (error) {
      showMessage(error.message, 'bad');
    }
  });

  $('#cs-scan-form').addEventListener('submit', (event) => {
    event.preventDefault();
    const kind = direction();
    const barcode = $('#cs-barcode').value.trim();
    if (!kind) {
      showMessage('入荷か出荷を選んでください。', 'bad');
      return;
    }
    if (!barcode) {
      showMessage('バーコードを入力してください。', 'bad');
      return;
    }
    scanQueue.push({ direction: kind, barcode });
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
    } catch (error) {
      showMatchMessage(error.message, 'bad');
      refreshMatch();
    }
  });

  setScanEnabled();
  renderGroup();
  boot();
})();
