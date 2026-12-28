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

  function personalName(value) {
    const text = String(value ?? '').trim();
    return text || '着用者なし';
  }

  function renderList(payload) {
    const rows = ((payload && payload.rows) || []).slice().sort((left, right) => {
      const a = String(left.barcode || '');
      const b = String(right.barcode || '');
      return a < b ? -1 : a > b ? 1 : 0;
    });
    const wrap = $('#ff-groups');
    const body = $('#ff-list-rows');
    const empty = $('#ff-list-empty');
    body.innerHTML = rows.map((row) => (
      '<tr data-barcode="' + esc(row.barcode) + '">'
      + '<td>' + esc(row.barcode) + '</td>'
      + '<td>' + esc(dash(row.customer_name)) + '</td>'
      + '<td>' + esc(dash(row.site_name)) + '</td>'
      + '<td>' + esc(dash(row.department)) + '</td>'
      + '<td>' + esc(personalName(row.wearer_name)) + '</td>'
      + '<td>' + esc(dash(row.product_name)) + '</td>'
      + '<td>' + esc(dash(row.size)) + '</td>'
      + '<td>' + esc(row.factory_flag || '履歴無し') + '</td>'
      + '</tr>'
    )).join('');
    wrap.hidden = !rows.length;
    empty.hidden = !!rows.length;
  }

  async function api(url, body) {
    const response = await fetch(url, body
      ? { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Desk-Request': '1' }, body: JSON.stringify(body) }
      : { cache: 'no-store' });
    const result = await response.json().catch(() => ({}));
    if (response.status === 401) {
      location.replace('/');
      throw Error(result.error || 'ログインしてから工場フラグを開いてください。');
    }
    if (!response.ok) throw Error(result.error || '処理できませんでした。');
    return result;
  }

  async function loadList() {
    renderList(await api('/api/factory-flags'));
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

  async function boot() {
    try {
      const me = await fetch('/api/me', { cache: 'no-store' });
      const payload = await me.json();
      if (!payload.user || payload.user.must_change) {
        location.replace('/');
        return;
      }
      $('#cs-user-name').textContent = payload.user.name || '';
      await loadList();
      $('#ff-barcode').focus();
    } catch (error) {
      showMessage(error.message, 'bad');
    }
  }

  boot();
})();
