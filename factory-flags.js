(() => {
  'use strict';

  const $ = (sel) => document.querySelector(sel);
  const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (ch) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[ch]));

  const STATES = [
    '工場入荷',
    '染み抜き',
    '染み抜き完了',
    '修理中',
    '修理完了',
    '破損交換',
    '履歴無し',
    '客先',
  ];
  const FLOW = '履歴無し → 工場入荷 → 染み抜き → 染み抜き完了 → 修理中 → 修理完了または破損交換 → 客先';

  let current = null;
  let selected = '';
  const pageAbort = new AbortController();
  window.addEventListener('pagehide', () => pageAbort.abort());

  function aborted(error) {
    return Boolean(error && (error.name === 'AbortError' || pageAbort.signal.aborted));
  }

  function showMessage(text, kind) {
    const node = $('#ff-message');
    node.textContent = text || '';
    node.className = kind || '';
  }

  function renderStates() {
    const box = $('#ff-states');
    box.innerHTML = STATES.map((status) => (
      '<button type="button" data-factory-flag="' + esc(status) + '"'
      + (selected === status ? ' class="is-current"' : '')
      + '>' + esc(status) + '</button>'
    )).join('');
  }

  function renderResult(row) {
    const box = $('#ff-result');
    if (!row) {
      box.hidden = true;
      $('#ff-result-barcode').textContent = '';
      $('#ff-result-product').textContent = '';
      $('#ff-result-flag').textContent = '';
      return;
    }
    box.hidden = false;
    $('#ff-result-barcode').textContent = row.barcode || '';
    $('#ff-result-product').textContent = row.product_name || '';
    $('#ff-result-flag').textContent = row.factory_flag || '履歴無し';
  }

  function dash(value) {
    const text = String(value ?? '').trim();
    return text || '—';
  }

  function wearerName(value) {
    const text = String(value ?? '').trim();
    return text || '着用者なし';
  }

  function fillCellTitles(root) {
    if (!root) return;
    const table = root.closest('table.cs-fit-table') || root;
    table.querySelectorAll('th,td').forEach((cell) => {
      if (cell.textContent) cell.title = cell.textContent;
    });
  }

  function undoCell(row) {
    if (row && row.undone) return '取り消し済み';
    if (!row || !row.id) return '';
    return '<button type="button" data-undo-id="' + esc(row.id) + '">取り消す</button>';
  }

  function renderHistory(rows) {
    const list = rows || [];
    const wrap = $('#ff-history-wrap');
    const empty = $('#ff-history-empty');
    $('#ff-history-rows').innerHTML = list.map((row) => (
      '<tr data-id="' + esc(row.id) + '" data-barcode="' + esc(row.barcode) + '">'
      + '<td>' + esc(dash(row.barcode)) + '</td>'
      + '<td>' + esc(dash(row.customer_name)) + '</td>'
      + '<td>' + esc(dash(row.site_name)) + '</td>'
      + '<td>' + esc(dash(row.department)) + '</td>'
      + '<td>' + esc(wearerName(row.wearer_name)) + '</td>'
      + '<td>' + esc(dash(row.product_name)) + '</td>'
      + '<td>' + esc(dash(row.size)) + '</td>'
      + '<td>' + esc(row.factory_flag || '履歴無し') + '</td>'
      + '<td>' + esc(dash(row.acted_at)) + '</td>'
      + '<td>' + undoCell(row) + '</td>'
      + '</tr>'
    )).join('');
    fillCellTitles($('#ff-history-table'));
    wrap.hidden = !list.length;
    empty.hidden = !!list.length;
  }

  function renderList(payload) {
    const rows = ((payload && payload.rows) || []).slice().sort((left, right) => (
      String(left.barcode || '').localeCompare(String(right.barcode || ''))
    ));
    const root = $('#ff-groups');
    const empty = $('#ff-list-empty');
    const body = rows.map((row) => (
      '<tr data-barcode="' + esc(row.barcode) + '">'
      + '<td>' + esc(dash(row.barcode)) + '</td>'
      + '<td>' + esc(dash(row.customer_name)) + '</td>'
      + '<td>' + esc(dash(row.site_name)) + '</td>'
      + '<td>' + esc(dash(row.department)) + '</td>'
      + '<td>' + esc(wearerName(row.wearer_name)) + '</td>'
      + '<td>' + esc(dash(row.product_name)) + '</td>'
      + '<td>' + esc(dash(row.size)) + '</td>'
      + '<td>' + esc(row.factory_flag || '履歴無し') + '</td>'
      + '</tr>'
    )).join('');
    root.innerHTML = '<div class="ff-table-wrap"><table id="ff-list-table" class="cs-fit-table cs-cols-flags"><thead><tr>'
      + '<th>バーコード</th><th>顧客名</th><th>拠点名</th><th>部署名</th>'
      + '<th>個人名</th><th>商品名</th><th>サイズ</th><th>状態</th>'
      + '</tr></thead><tbody>' + body + '</tbody></table></div>';
    fillCellTitles(root);
    empty.hidden = !!rows.length;
  }

  async function api(url, body) {
    const response = await fetch(url, body
      ? { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Desk-Request': '1' }, body: JSON.stringify(body), signal: pageAbort.signal }
      : { cache: 'no-store', signal: pageAbort.signal });
    const result = await response.json().catch(() => ({}));
    if (response.status === 401) {
      location.replace('/');
      throw Error(result.error || 'ログインしてから工場フラグを開いてください。');
    }
    if (!response.ok) throw Error(result.error || '処理できませんでした。');
    return result;
  }

  async function loadList() {
    const payload = await api('/api/factory-flags');
    renderList(payload);
    renderHistory(payload.history || []);
  }

  async function undoAction(id) {
    if (!confirm('この操作を取り消しますか？')) return;
    try {
      await api('/api/factory-flags/undo', { id: Number(id) });
      showMessage('', '');
      if (current && current.barcode) {
        try {
          current = await api('/api/factory-flags/lookup?barcode=' + encodeURIComponent(current.barcode));
          renderResult(current);
        } catch (error) {
          if (aborted(error)) return;
        }
      }
      await loadList();
    } catch (error) {
      if (aborted(error)) return;
      showMessage(error.message, 'bad');
    }
  }

  async function lookup(barcode) {
    const row = await api('/api/factory-flags/lookup?barcode=' + encodeURIComponent(barcode));
    if (!selected) {
      current = row;
      renderResult(row);
      renderStates();
      showMessage('状態を選んでいません。', 'bad');
      return;
    }
    const saved = await api('/api/factory-flags/set', {
      barcode: row.barcode,
      status: selected,
    });
    current = saved;
    renderResult(saved);
    renderStates();
    showMessage('工場フラグを設定しました。', 'ok');
    await loadList();
  }

  $('#ff-flow').textContent = FLOW;
  renderStates();

  $('#ff-scan-form').addEventListener('submit', async (event) => {
    event.preventDefault();
    const barcode = ($('#ff-barcode').value || '').trim();
    if (!barcode) {
      showMessage('バーコードを入力してください。', 'bad');
      return;
    }
    try {
      await lookup(barcode);
      $('#ff-barcode').value = '';
      $('#ff-barcode').focus();
    } catch (error) {
      if (aborted(error)) return;
      current = null;
      renderResult(null);
      renderStates();
      showMessage(error.message, 'bad');
    }
  });

  $('#ff-states').addEventListener('click', (event) => {
    const button = event.target.closest('[data-factory-flag]');
    if (!button) return;
    selected = button.dataset.factoryFlag;
    renderStates();
  });

  $('#ff-history-rows').addEventListener('click', (event) => {
    const button = event.target.closest('[data-undo-id]');
    if (!button) return;
    undoAction(button.dataset.undoId);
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
      await loadList();
      $('#ff-barcode').focus();
    } catch (error) {
      if (aborted(error)) return;
      showMessage(error.message, 'bad');
    }
  }

  boot();
})();
