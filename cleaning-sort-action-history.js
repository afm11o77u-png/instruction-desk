(() => {
  'use strict';

  const PAGE_SIZE = 200;
  const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (ch) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[ch]));

  function queryString(state, offset) {
    const params = new URLSearchParams();
    if (state.from) params.set('from', state.from);
    if (state.to) params.set('to', state.to);
    if (state.customerId) params.set('customer_id', state.customerId);
    if (offset) params.set('offset', String(offset));
    const text = params.toString();
    return text ? '?' + text : '';
  }

  window.CleaningSortActionHistory = {
    pageSize: PAGE_SIZE,
    attach(options) {
      const $ = (sel) => document.querySelector(sel);
      const state = { from: '', to: '', customerId: '', customerName: '', offset: 0, rows: [] };
      let pickerChoices = [];
      let requestId = 0;

      function aborted(error) {
        return Boolean(error && (error.name === 'AbortError' || options.signal.aborted));
      }

      function show(text, kind) {
        if (options.showMessage) options.showMessage(text, kind);
      }

      function render() {
        options.render(state.rows, Boolean(state.rows.length));
        const more = $('#cs-history-more');
        if (more) more.hidden = !state.hasMore;
      }

      async function load(reset) {
        const current = ++requestId;
        const offset = reset ? 0 : state.rows.length;
        try {
          const response = await fetch(options.historyUrl + queryString(state, offset), {
            cache: 'no-store',
            signal: options.signal,
          });
          const payload = await response.json().catch(() => ({}));
          if (response.status === 401) {
            location.replace('/');
            throw Error(payload.error || 'ログインしてからクリーニング仕分けを開いてください。');
          }
          if (!response.ok) throw Error(payload.error || '一覧を読み込めませんでした。');
          if (current !== requestId || options.signal.aborted) return;
          const rows = payload.rows || [];
          state.rows = reset ? rows : state.rows.concat(rows);
          state.hasMore = Boolean(payload.has_more);
          state.offset = state.rows.length;
          render();
        } catch (error) {
          if (aborted(error) || current !== requestId) return;
          if (options.onLoadError) options.onLoadError(error);
          else show(error.message, 'bad');
        }
      }

      function customerQuery() {
        return ($('#cs-customer-search').value || '').normalize('NFKC').toLowerCase();
      }

      function renderPicker() {
        const list = $('#cs-customer-list');
        const q = customerQuery();
        const found = pickerChoices.filter((row) => {
          const hay = [row.name, row.kana].join(' ').normalize('NFKC').toLowerCase();
          return !q || hay.includes(q);
        });
        const all = '<button type="button" data-pick-customer-id="">すべて</button>';
        if (!found.length) {
          list.innerHTML = all + '<p class="cs-popup-empty">該当する顧客がありません。</p>';
          return;
        }
        list.innerHTML = all + found.map((row) => (
          '<button type="button" data-pick-customer-id="' + esc(row.id) + '">' + esc(row.name || '—') + '</button>'
        )).join('');
      }

      function paintCustomer() {
        const name = $('#cs-history-customer-name');
        const clear = $('#cs-history-customer-clear');
        const selected = Boolean(state.customerId);
        if (name) {
          name.hidden = !selected;
          name.textContent = selected ? (state.customerName || '—') : '';
        }
        if (clear) clear.hidden = !selected;
      }

      async function openPicker() {
        const popup = $('#cs-customer-popup');
        popup.hidden = false;
        $('#cs-customer-search').value = '';
        $('#cs-customer-list').innerHTML = '';
        try {
          const response = await fetch('/api/cleaning-sort/customers', { cache: 'no-store', signal: options.signal });
          const payload = await response.json().catch(() => ({}));
          if (!response.ok) throw Error(payload.error || '顧客を読めませんでした。');
          pickerChoices = payload.customers || [];
        } catch (error) {
          popup.hidden = true;
          if (!aborted(error)) show(error.message, 'bad');
          return;
        }
        renderPicker();
        $('#cs-customer-search').focus();
      }

      function closePicker() {
        const popup = $('#cs-customer-popup');
        if (popup) popup.hidden = true;
      }

      function applyFilters() {
        state.from = ($('#cs-history-from') && $('#cs-history-from').value) || '';
        state.to = ($('#cs-history-to') && $('#cs-history-to').value) || '';
        paintCustomer();
        load(true);
      }

      if ($('#cs-history-from')) $('#cs-history-from').addEventListener('change', applyFilters);
      if ($('#cs-history-to')) $('#cs-history-to').addEventListener('change', applyFilters);
      if ($('#cs-history-customer-pick')) $('#cs-history-customer-pick').addEventListener('click', openPicker);
      if ($('#cs-history-customer-clear')) {
        $('#cs-history-customer-clear').addEventListener('click', () => {
          state.customerId = '';
          state.customerName = '';
          applyFilters();
        });
      }
      if ($('#cs-customer-close')) $('#cs-customer-close').addEventListener('click', closePicker);
      if ($('#cs-customer-search')) $('#cs-customer-search').addEventListener('input', renderPicker);
      if ($('#cs-customer-list')) {
        $('#cs-customer-list').addEventListener('click', (event) => {
          const button = event.target.closest('[data-pick-customer-id]');
          if (!button) return;
          state.customerId = button.getAttribute('data-pick-customer-id') || '';
          state.customerName = state.customerId ? button.textContent : '';
          closePicker();
          applyFilters();
        });
      }
      if ($('#cs-history-more')) {
        $('#cs-history-more').addEventListener('click', () => load(false));
      }
      document.addEventListener('click', async (event) => {
        const button = event.target.closest('[data-undo-id]');
        if (!button) return;
        if (!window.confirm('この操作を取り消しますか？')) return;
        try {
          const response = await fetch(options.undoUrl, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'X-Desk-Request': '1' },
            body: JSON.stringify({ id: Number(button.getAttribute('data-undo-id')) }),
            signal: options.signal,
          });
          const payload = await response.json().catch(() => ({}));
          if (response.status === 401) {
            location.replace('/');
            return;
          }
          if (!response.ok) throw Error(payload.error || '取り消せませんでした。');
          if (options.afterUndo) await options.afterUndo(payload);
          await load(true);
        } catch (error) {
          if (!aborted(error)) show(error.message, 'bad');
        }
      });

      paintCustomer();
      return {
        reload() { return load(true); },
        state,
      };
    },
  };
})();
