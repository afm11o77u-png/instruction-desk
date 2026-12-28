(() => {
  'use strict';

  const $ = (sel) => document.querySelector(sel);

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

  $('#cs-scan-form').addEventListener('submit', async (event) => {
    event.preventDefault();
    const barcode = ($('#cs-barcode').value || '').trim();
    if (!barcode) {
      showMessage('バーコードを入力してください。', 'bad');
      return;
    }
    try {
      const saved = await api('/api/cleaning-sort/barcode-delete', { barcode });
      renderResult(saved);
      showMessage(saved.message || '削除の印を付けました。', 'ok');
      $('#cs-barcode').value = '';
      $('#cs-barcode').focus();
    } catch (error) {
      renderResult(null);
      showMessage(error.message, 'bad');
    }
  });

  async function boot() {
    try {
      const me = await fetch('/api/me', { cache: 'no-store' });
      const payload = await me.json();
      if (!payload.user || payload.user.must_change) {
        location.replace('/');
        return;
      }
      $('#cs-user-name').textContent = payload.user.name || '';
      $('#cs-barcode').focus();
    } catch (error) {
      showMessage(error.message, 'bad');
    }
  }

  boot();
})();
