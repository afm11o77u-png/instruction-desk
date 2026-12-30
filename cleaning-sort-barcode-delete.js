(() => {
  'use strict';

  const $ = (sel) => document.querySelector(sel);
  const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (ch) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[ch]));
  const scanQueue = [];
  let saving = false;
  let historyRequest = 0;
  const pageAbort = new AbortController();
  window.addEventListener('pagehide', () => pageAbort.abort());

  function aborted(error) {
    return Boolean(error && (error.name === 'AbortError' || pageAbort.signal.aborted));
  }

  function showMessage(text, kind) {
    const node = $('#cs-message');
    node.textContent = text || '';
    node.className = kind || '';
  }

  function renderResult(row) {
    const box = $('#cs-result');
    if (!row) {
      box.hidden = true;
      $('#cs-result-barcode').textContent = '';
      $('#cs-result-product').textContent = '';
      return;
    }
    box.hidden = false;
    $('#cs-result-barcode').textContent = row.barcode || '';
    $('#cs-result-product').textContent = row.product_name || '';
  }

  async function api(url, body) {
    const response = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Desk-Request': '1' },
      body: JSON.stringify(body),
    });
    const result = await response.json().catch(() => ({}));
    if (response.status === 401) {
      location.replace('/');
      throw Error(result.error || 'ログインしてからクリーニング仕分けを開いてください。');
    }
    if (!response.ok) throw Error(result.error || '処理できませんでした。');
    return result;
  }

  function dash(value) {
    const text = String(value ?? '').trim();
    return text || '—';
  }

  function wearerName(value) {
    const text = String(value ?? '').trim();
    return text || '着用者なし';
  }

  function undoCell(row) {
    if (row && row.undone) return '取り消し済み';
    if (!row || !row.id) return '';
    return '<button type="button" data-undo-id="' + esc(row.id) + '">取り消す</button>';
  }

  function renderHistory(payload) {
    const rows = (payload && payload.rows) || [];
    const wrap = $('#cs-action-wrap');
    const empty = $('#cs-action-empty');
    $('#cs-action-rows').innerHTML = rows.map((row) => (
      '<tr data-id="' + esc(row.id) + '" data-barcode="' + esc(row.barcode) + '">'
      + '<td>' + esc(dash(row.barcode)) + '</td>'
      + '<td>' + esc(dash(row.customer_name)) + '</td>'
      + '<td>' + esc(dash(row.site_name)) + '</td>'
      + '<td>' + esc(dash(row.department)) + '</td>'
      + '<td>' + esc(wearerName(row.wearer_name)) + '</td>'
      + '<td>' + esc(dash(row.product_name)) + '</td>'
      + '<td>' + esc(dash(row.size)) + '</td>'
      + '<td>' + esc(dash(row.deleted_at)) + '</td>'
      + '<td>' + undoCell(row) + '</td>'
      + '</tr>'
    )).join('');
    $('#cs-action-table').querySelectorAll('th,td').forEach((cell) => {
      if (cell.textContent) cell.title = cell.textContent;
    });
    wrap.hidden = !rows.length;
    wrap.scrollTop = 0;
    empty.textContent = 'まだありません。';
    empty.hidden = !!rows.length;
  }

  async function loadHistory() {
    const request = ++historyRequest;
    try {
      const response = await fetch('/api/cleaning-sort/barcode-delete', { cache: 'no-store', signal: pageAbort.signal });
      const result = await response.json().catch(() => ({}));
      if (response.status === 401) {
        location.replace('/');
        return;
      }
      if (!response.ok) throw Error(result.error || '一覧を読み込めませんでした。');
      if (request !== historyRequest || pageAbort.signal.aborted) return;
      renderHistory(result);
    } catch (error) {
      if (aborted(error) || request !== historyRequest) return;
      const empty = $('#cs-action-empty');
      empty.textContent = error.message;
      empty.hidden = false;
    }
  }

  async function drainQueue() {
    if (saving) return;
    saving = true;
    while (scanQueue.length) {
      const barcode = scanQueue.shift();
      try {
        const saved = await api('/api/cleaning-sort/barcode-delete', { barcode });
        renderResult(saved);
        showMessage(saved.message || '削除の印を付けました。', 'ok');
        loadHistory();
      } catch (error) {
        renderResult(null);
        showMessage(error.message, 'bad');
      }
    }
    saving = false;
    $('#cs-barcode').focus();
  }

  async function undoAction(id) {
    if (!confirm('この操作を取り消しますか？')) return;
    try {
      await api('/api/cleaning-sort/barcode-delete/undo', { id: Number(id) });
      showMessage('', '');
      loadHistory();
    } catch (error) {
      showMessage(error.message, 'bad');
    }
  }

  $('#cs-action-rows').addEventListener('click', (event) => {
    const button = event.target.closest('[data-undo-id]');
    if (!button) return;
    undoAction(button.dataset.undoId);
  });

  $('#cs-scan-form').addEventListener('submit', (event) => {
    event.preventDefault();
    const barcode = ($('#cs-barcode').value || '').trim();
    if (!barcode) {
      showMessage('バーコードを入力してください。', 'bad');
      return;
    }
    scanQueue.push(barcode);
    $('#cs-barcode').value = '';
    $('#cs-barcode').focus();
    drainQueue();
  });

  async function boot() {
    try {
      const me = await fetch('/api/me', { cache: 'no-store', signal: pageAbort.signal });
      const payload = await me.json();
      if (!payload.user || payload.user.must_change) {
        location.replace('/');
        return;
      }
      $('#cs-user-name').textContent = payload.user.name || '';
      $('#cs-barcode').focus();
      loadHistory();
    } catch (error) {
      if (aborted(error)) return;
      showMessage(error.message, 'bad');
    }
  }

  boot();
})();
