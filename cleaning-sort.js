(() => {
  'use strict';

  const $ = (sel) => document.querySelector(sel);
  const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (ch) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[ch]));

  function direction() {
    return document.querySelector('input[name="cs-direction"]:checked')?.value || '';
  }

  function setScanEnabled() {
    const ready = !!direction();
    $('#cs-barcode').disabled = !ready;
    $('#cs-record').disabled = !ready;
    if (ready) $('#cs-barcode').focus();
  }

  function showMessage(text, kind) {
    const node = $('#cs-message');
    node.textContent = text || '';
    node.className = kind || '';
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
    const body = $('#cs-history-rows');
    const empty = $('#cs-history-empty');
    body.innerHTML = (rows || []).map((row) => (
      '<tr data-record-id="' + esc(row.id) + '">'
      + '<td>' + esc(row.recorded_at) + '</td>'
      + '<td>' + esc(row.direction) + '</td>'
      + '<td>' + esc(row.barcode) + '</td>'
      + '<td>' + esc(row.customer_name || '—') + '</td>'
      + '<td>' + esc(row.wearer_name || '着用者なし') + '</td>'
      + '<td>' + esc(row.product_name || '—') + '</td>'
      + '<td>' + esc(row.size || '—') + '</td>'
      + '<td>' + esc(row.site_name || '—') + '</td>'
      + '<td><button type="button" data-cancel-id="' + esc(row.id) + '">取り消す</button></td>'
      + '</tr>'
    )).join('');
    empty.hidden = !!(rows && rows.length);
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
    renderHistory(data.rows || []);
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
      await loadHistory();
    } catch (error) {
      showMessage(error.message, 'bad');
    }
  }

  document.querySelectorAll('input[name="cs-direction"]').forEach((input) => {
    input.addEventListener('change', setScanEnabled);
  });

  $('#cs-scan-form').addEventListener('submit', async (event) => {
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
    try {
      const row = await api('/api/cleaning-sort/record', { direction: kind, barcode });
      showMessage(kind + 'を記録しました。', 'ok');
      showResult(row);
      $('#cs-barcode').value = '';
      $('#cs-barcode').focus();
      await loadHistory();
    } catch (error) {
      showResult(null);
      showMessage(error.message, 'bad');
      $('#cs-barcode').select();
    }
  });

  $('#cs-history-rows').addEventListener('click', async (event) => {
    const button = event.target.closest('[data-cancel-id]');
    if (!button) return;
    if (!confirm('この記録を取り消しますか？')) return;
    try {
      await api('/api/cleaning-sort/cancel', { id: Number(button.dataset.cancelId) });
      showMessage('記録を取り消しました。', 'ok');
      await loadHistory();
    } catch (error) {
      showMessage(error.message, 'bad');
    }
  });

  setScanEnabled();
  boot();
})();
