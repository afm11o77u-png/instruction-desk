/* 指示書デスク・営業用クリーニング料金表（見るだけ） */
(() => {
  'use strict';
  const $ = (s) => document.querySelector(s);
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[c]));
  const formatFee = (v) => (v == null || v === '' ? '未設定' : Number(v).toLocaleString('ja-JP') + '円');

  let customers = [];
  let sites = [];
  let busy = false;

  function canOpen() {
    const u = window.currentUser;
    if (!u) return false;
    return u.role === 'owner' || u.role === 'sales' || !!u.manage;
  }

  async function api(body) {
    const r = await fetch('/api/web-request/settings', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Desk-Request': '1' },
      body: JSON.stringify(body),
    });
    const result = await r.json().catch(() => ({}));
    if (!r.ok) throw Error(result.error || '読み込みに失敗しました。');
    return result;
  }

  async function loadCustomers() {
    const r = await fetch('/api/web-request/settings', { headers: { 'X-Desk-Request': '1' } });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw Error(data.error || '読み込みに失敗しました。');
    customers = data.customers || [];
    const org = data.organizations || { nodes: [] };
    const allowed = new Set(data.allowedNodeIds || []);
    sites = (org.nodes || []).filter((n) => n.kind === 'site' && (!allowed.size || allowed.has(n.id)));
    const sel = $('#cleaning-fee-customer');
    if (!sel) return;
    const old = sel.value;
    sel.innerHTML = '<option value="">会社を選択</option>' + customers.map((c) =>
      `<option value="${c.id}">${esc(c.name)}</option>`).join('');
    if ([...sel.options].some((o) => o.value === old)) sel.value = old;
  }

  function selectedSiteIds() {
    return [...document.querySelectorAll('#cleaning-fee-sites-pop input:checked')].map((x) => x.value);
  }

  function fillSites(customerId) {
    const pop = $('#cleaning-fee-sites-pop');
    const btn = $('#cleaning-fee-sites-btn');
    if (!pop || !btn) return;
    const list = sites.filter((n) => String(n.customer_id) === String(customerId));
    pop.innerHTML = list.length
      ? list.map((n) => `<label class="check"><input type="checkbox" value="${esc(n.id)}" checked> ${esc(n.name)}</label>`).join('')
      : '<p class="small">拠点がありません（会社全体の契約を表示します）</p>';
    syncSitesBtn();
  }

  function syncSitesBtn() {
    const btn = $('#cleaning-fee-sites-btn');
    if (!btn) return;
    const all = [...document.querySelectorAll('#cleaning-fee-sites-pop input[type=checkbox]')];
    const checked = all.filter((x) => x.checked);
    if (!all.length) btn.textContent = '会社全体';
    else if (checked.length === all.length) btn.textContent = '全拠点（' + all.length + '）';
    else btn.textContent = checked.length + '／' + all.length + '拠点';
  }

  function renderRows(rows) {
    const box = $('#cleaning-fee-rows');
    if (!rows.length) {
      box.innerHTML = '<p class="small">表示できる料金はありません。</p>';
      return;
    }
    box.innerHTML = '<table class="cleaning-fee-table"><thead><tr><th>部署</th><th>契約</th><th>取引区分</th><th>商品</th><th>料金</th></tr></thead><tbody>'
      + rows.map((x) => `<tr><td>${esc(x.department_name || '')}</td><td>${esc(x.contract_name || '')}</td><td>${esc(x.service_type || '')}</td><td>${esc(x.product_label || '')}</td><td>${esc(x.cleaning_fee_label || formatFee(x.cleaning_fee))}</td></tr>`).join('')
      + '</tbody></table>';
  }

  function renderHistory(rows) {
    const box = $('#cleaning-fee-history');
    box.innerHTML = '<h3>変更履歴</h3>' + (rows.length
      ? '<table class="cleaning-fee-history"><thead><tr><th>日時</th><th>担当</th><th>契約</th><th>商品</th><th>変更</th></tr></thead><tbody>'
        + rows.map((h) => `<tr><td>${esc(h.at || '')}</td><td>${esc(h.actor || '')}</td><td>${esc(h.department_name || '')} / ${esc(h.contract_name || '')}</td><td>${esc(h.product_label || '')}</td><td>${esc(h.old_fee_label || formatFee(h.old_fee))} → ${esc(h.new_fee_label || formatFee(h.new_fee))}</td></tr>`).join('')
        + '</tbody></table>'
      : '<p class="small">まだ変更履歴はありません。</p>');
  }

  async function reload() {
    if (!canOpen() || busy) return;
    const cid = Number($('#cleaning-fee-customer')?.value || 0);
    const err = $('#cleaning-fee-error');
    if (err) err.textContent = '';
    if (!cid) {
      $('#cleaning-fee-rows').innerHTML = '<p class="small">会社を選んでください。</p>';
      $('#cleaning-fee-history').innerHTML = '';
      return;
    }
    busy = true;
    try {
      const siteIds = selectedSiteIds();
      const body = { action: 'cleaning_fees_desk', customer_id: cid };
      if (siteIds.length) body.node_ids = siteIds;
      const r = await api(body);
      renderRows(r.rows || []);
      renderHistory(r.history || []);
    } catch (e) {
      if (err) err.textContent = e.message;
    } finally {
      busy = false;
    }
  }

  function bind() {
    const section = $('#cleaningfeesdesk');
    if (!section || section.dataset.bound) return;
    section.dataset.bound = '1';
    $('#cleaning-fee-customer')?.addEventListener('change', () => {
      fillSites(Number($('#cleaning-fee-customer').value || 0));
      reload();
    });
    const btn = $('#cleaning-fee-sites-btn');
    const pop = $('#cleaning-fee-sites-pop');
    btn?.addEventListener('click', (e) => {
      e.preventDefault();
      if (!pop) return;
      pop.hidden = !pop.hidden;
      btn.setAttribute('aria-expanded', String(!pop.hidden));
    });
    pop?.addEventListener('change', () => { syncSitesBtn(); reload(); });
    document.addEventListener('click', (e) => {
      if (!pop || pop.hidden) return;
      if (e.target.closest('#cleaning-fee-sites-btn') || e.target.closest('#cleaning-fee-sites-pop')) return;
      pop.hidden = true;
      btn?.setAttribute('aria-expanded', 'false');
    });
    $('#cleaning-fee-reload')?.addEventListener('click', () => reload());
  }

  async function show() {
    if (!canOpen()) return;
    bind();
    try {
      await loadCustomers();
      const cid = Number($('#cleaning-fee-customer')?.value || 0);
      if (cid) fillSites(cid);
      await reload();
    } catch (e) {
      const err = $('#cleaning-fee-error');
      if (err) err.textContent = e.message;
    }
  }

  function reset() {
    const err = $('#cleaning-fee-error');
    if (err) err.textContent = '';
  }

  window.loadCleaningFeesDesk = show;
  window.resetCleaningFeesDesk = reset;
})();
