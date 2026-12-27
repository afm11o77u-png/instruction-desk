(() => {
  'use strict';

  const $ = (sel) => document.querySelector(sel);
  const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (ch) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[ch]));

  const queue = [];
  let saving = false;
  let matchSeq = 0;

  function direction() {
    return document.querySelector('input[name="io-direction"]:checked')?.value || '';
  }

  function setScanEnabled() {
    const ready = !!direction();
    $('#io-barcode').disabled = !ready;
    $('#io-record').disabled = !ready;
    if (ready) $('#io-barcode').focus();
    updateCountLabel();
    toggleMatchCard();
  }

  function showMessage(text, kind) {
    const node = $('#io-message');
    node.textContent = text || '';
    node.className = kind || '';
  }

  function updateCountLabel(count) {
    const kind = direction();
    const node = $('#io-count');
    if (!kind) {
      node.textContent = '未確定の点数: —';
      return;
    }
    if (count == null) {
      node.textContent = '未確定の' + kind + ': 確認中';
      return;
    }
    node.textContent = '未確定の' + kind + ': ' + count + '点';
  }

  function showResult(row) {
    const box = $('#io-result');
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
    const body = $('#io-history-rows');
    const empty = $('#io-history-empty');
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
      + '<td>' + (row.confirmed ? '確定済' : '未確定') + '</td>'
      + '</tr>'
    )).join('');
    empty.hidden = !!(rows && rows.length);
  }

  function toggleMatchCard() {
    const card = $('#io-match-card');
    card.hidden = direction() !== '出荷';
  }

  function renderMatches(rows) {
    const list = $('#io-match-list');
    const empty = $('#io-match-empty');
    list.innerHTML = (rows || []).map((row) => {
      const status = row.matched ? '一致しています。' : '一致していません。';
      const statusClass = row.matched ? 'ok' : 'bad';
      return '<article class="io-match-item" data-customer-id="' + esc(row.customer_id) + '">'
        + '<h3>' + esc(row.customer_name || '顧客') + '</h3>'
        + '<p>未確定の入荷: ' + esc(row.inbound_count) + '点</p>'
        + '<p>未確定の出荷: ' + esc(row.outbound_count) + '点</p>'
        + '<p class="' + statusClass + '">' + status + '</p>'
        + '<button type="button" class="primary" data-confirm-id="' + esc(row.customer_id) + '"'
        + (row.can_confirm ? '' : ' disabled') + '>確定する</button>'
        + '</article>';
    }).join('');
    empty.hidden = !!(rows && rows.length);
  }

  async function api(url, body) {
    const response = await fetch(url, body
      ? { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Desk-Request': '1' }, body: JSON.stringify(body) }
      : { cache: 'no-store' });
    const result = await response.json().catch(() => ({}));
    if (response.status === 401) {
      location.replace('/');
      throw Error(result.error || 'ログインしてから入出荷を開いてください。');
    }
    if (!response.ok) throw Error(result.error || '処理できませんでした。');
    return result;
  }

  async function loadHistory() {
    const data = await api('/api/inbound-outbound/history');
    renderHistory(data.rows || []);
  }

  async function loadCount() {
    const kind = direction();
    if (!kind) {
      updateCountLabel();
      return;
    }
    const data = await api('/api/inbound-outbound/count?direction=' + encodeURIComponent(kind));
    if (direction() === kind) updateCountLabel(data.count);
  }

  function scheduleMatch() {
    if (direction() !== '出荷') return;
    const seq = ++matchSeq;
    api('/api/inbound-outbound/match').then((data) => {
      if (seq !== matchSeq || direction() !== '出荷') return;
      renderMatches(data.rows || []);
    }).catch((error) => {
      if (seq !== matchSeq) return;
      showMessage(error.message, 'bad');
    });
  }

  async function processQueue() {
    if (saving) return;
    saving = true;
    while (queue.length) {
      const job = queue.shift();
      try {
        const row = await api('/api/inbound-outbound/record', { direction: job.direction, barcode: job.barcode });
        showResult(row);
        if (row.duplicate) {
          showMessage(row.message || 'このバーコードは、同じ向きの未確定記録にすでにあります。', 'bad');
        } else {
          showMessage(job.direction + 'を記録しました。', 'ok');
        }
        if (direction() === job.direction && row.unconfirmed_count != null) {
          updateCountLabel(row.unconfirmed_count);
        } else {
          loadCount().catch(() => {});
        }
        loadHistory().catch(() => {});
        scheduleMatch();
      } catch (error) {
        showResult(null);
        showMessage(error.message, 'bad');
      }
    }
    saving = false;
    $('#io-barcode').focus();
  }

  async function boot() {
    try {
      const me = await fetch('/api/me', { cache: 'no-store' });
      const payload = await me.json();
      if (!payload.user || payload.user.must_change) {
        location.replace('/');
        return;
      }
      $('#io-user-name').textContent = payload.user.name || '';
      await loadHistory();
      await loadCount();
      scheduleMatch();
    } catch (error) {
      showMessage(error.message, 'bad');
    }
  }

  document.querySelectorAll('input[name="io-direction"]').forEach((input) => {
    input.addEventListener('change', () => {
      setScanEnabled();
      loadCount().catch((error) => showMessage(error.message, 'bad'));
      scheduleMatch();
    });
  });

  $('#io-scan-form').addEventListener('submit', (event) => {
    event.preventDefault();
    const kind = direction();
    const barcode = $('#io-barcode').value.trim();
    if (!kind) {
      showMessage('入荷か出荷を選んでください。', 'bad');
      return;
    }
    if (!barcode) {
      showMessage('バーコードを入力してください。', 'bad');
      return;
    }
    queue.push({ direction: kind, barcode });
    $('#io-barcode').value = '';
    $('#io-barcode').focus();
    processQueue();
  });

  $('#io-match-list').addEventListener('click', async (event) => {
    const button = event.target.closest('[data-confirm-id]');
    if (!button || button.disabled) return;
    try {
      const result = await api('/api/inbound-outbound/confirm', { customer_id: Number(button.dataset.confirmId) });
      const box = $('#io-confirm-result');
      box.hidden = false;
      box.textContent = (result.customer_name || '顧客') + 'を確定しました。納品日: ' + result.delivery_date;
      showMessage('確定しました。', 'ok');
      await loadHistory();
      await loadCount();
      scheduleMatch();
    } catch (error) {
      showMessage(error.message, 'bad');
    }
  });

  setScanEnabled();
  boot();
})();
