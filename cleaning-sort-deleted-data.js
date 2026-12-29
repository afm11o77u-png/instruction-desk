(() => {
  'use strict';

  const $ = (sel) => document.querySelector(sel);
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

  function fillCustomers(customers, selected) {
    const select = $('#cs-deleted-customer');
    const current = selected == null ? select.value : String(selected);
    select.innerHTML = '';
    const all = document.createElement('option');
    all.value = '';
    all.textContent = 'すべて';
    select.appendChild(all);
    (customers || []).forEach((customer) => {
      const option = document.createElement('option');
      option.value = customer.id == null ? '' : String(customer.id);
      option.textContent = customer.name || '';
      select.appendChild(option);
    });
    const values = [...select.options].map((option) => option.value);
    select.value = values.includes(current) ? current : '';
  }

  function fillCellTitles(root) {
    if (!root) return;
    const table = root.closest('table.cs-fit-table') || root;
    table.querySelectorAll('th,td').forEach((cell) => {
      if (cell.textContent) cell.title = cell.textContent;
    });
  }

  function renderRows(rows) {
    const body = $('#cs-deleted-rows');
    const empty = $('#cs-deleted-empty');
    body.innerHTML = '';
    (rows || []).forEach((row) => {
      const tr = document.createElement('tr');
      ['barcode', 'customer_name', 'product_name', 'size', 'inseam_cm', 'discarded_on'].forEach((key) => {
        const td = document.createElement('td');
        td.textContent = row[key] == null ? '' : String(row[key]);
        tr.appendChild(td);
      });
      body.appendChild(tr);
    });
    fillCellTitles(body);
    empty.hidden = Boolean(rows && rows.length);
  }

  async function loadList() {
    const month = $('#cs-deleted-month').value || '';
    const customerId = $('#cs-deleted-customer').value || '';
    const params = new URLSearchParams();
    if (month) params.set('month', month);
    if (customerId) params.set('customer_id', customerId);
    const query = params.toString();
    const response = await fetch('/api/cleaning-sort/deleted-data' + (query ? '?' + query : ''), { cache: 'no-store', signal: pageAbort.signal });
    const payload = await response.json().catch(() => ({}));
    if (response.status === 401) {
      location.replace('/');
      throw Error(payload.error || 'ログインしてからクリーニング仕分けを開いてください。');
    }
    if (!response.ok) throw Error(payload.error || '削除したデータを読めませんでした。');
    if (payload.month) $('#cs-deleted-month').value = payload.month;
    fillCustomers(payload.customers, customerId);
    renderRows(payload.rows || []);
    showMessage('');
  }

  $('#cs-deleted-month').addEventListener('change', () => {
    loadList().catch((error) => {
      if (!aborted(error)) showMessage(error.message, 'bad');
    });
  });
  $('#cs-deleted-customer').addEventListener('change', () => {
    loadList().catch((error) => {
      if (!aborted(error)) showMessage(error.message, 'bad');
    });
  });

  document.querySelectorAll('table.cs-fit-table').forEach(fillCellTitles);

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
    } catch (error) {
      if (aborted(error)) return;
      showMessage(error.message, 'bad');
    }
  }

  boot();
})();
