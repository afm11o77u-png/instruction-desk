(() => {
  'use strict';

  const $ = (sel) => document.querySelector(sel);
  const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (ch) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[ch]));
  const scanQueue = [];
  let saving = false;
  let historyApi = null;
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

  function siteLabel(value) {
    const text = String(value ?? '').trim();
    return text || '拠点未設定';
  }

  function wearerName(value) {
    const text = String(value ?? '').trim();
    return text || '着用者なし';
  }

  function undoCell(row) {
    if (row.undone) return '<td class="cs-history-action cs-undone">取り消し済み</td>';
    if (row.can_undo && row.id) {
      return '<td class="cs-history-action"><button type="button" data-undo-id="' + esc(row.id) + '">取り消す</button></td>';
    }
    return '<td class="cs-history-action"></td>';
  }

  function renderHistory(rows) {
    const wrap = $('#cs-action-wrap');
    const empty = $('#cs-action-empty');
    $('#cs-action-rows').innerHTML = (rows || []).map((row) => (
      '<tr data-barcode="' + esc(row.barcode) + '">'
      + '<td>' + esc(dash(row.barcode)) + '</td>'
      + '<td>' + esc(dash(row.customer_name)) + '</td>'
      + '<td>' + esc(siteLabel(row.site_name)) + '</td>'
      + '<td>' + esc(dash(row.department)) + '</td>'
      + '<td>' + esc(wearerName(row.wearer_name)) + '</td>'
      + '<td>' + esc(dash(row.product_name)) + '</td>'
      + '<td>' + esc(dash(row.size)) + '</td>'
      + '<td>' + esc(dash(row.inseam_cm)) + '</td>'
      + '<td>' + esc(dash(row.discarded_on)) + '</td>'
      + '<td>' + esc(dash(row.deleted_at)) + '</td>'
      + undoCell(row)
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

  async function drainQueue() {
    if (saving) return;
    saving = true;
    while (scanQueue.length) {
      const barcode = scanQueue.shift();
      try {
        const saved = await api('/api/cleaning-sort/barcode-delete', { barcode });
        renderResult(saved);
        showMessage(saved.message || '削除の印を付けました。', 'ok');
        if (historyApi) historyApi.reload();
      } catch (error) {
        renderResult(null);
        showMessage(error.message, 'bad');
      }
    }
    saving = false;
    $('#cs-barcode').focus();
  }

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
      historyApi = window.CleaningSortActionHistory.attach({
        historyUrl: '/api/cleaning-sort/barcode-delete',
        undoUrl: '/api/cleaning-sort/barcode-delete/undo',
        signal: pageAbort.signal,
        showMessage,
        render: renderHistory,
        onLoadError(error) {
          const empty = $('#cs-action-empty');
          empty.textContent = error.message;
          empty.hidden = false;
        },
      });
      historyApi.reload();
    } catch (error) {
      if (aborted(error)) return;
      showMessage(error.message, 'bad');
    }
  }

  boot();
})();
