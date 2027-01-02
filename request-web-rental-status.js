/* WEB依頼：貸与状況タブ（閲覧専用）と、バーコードからの交換依頼入力 */
(function (root) {
  'use strict';
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
  let cache = null;
  let selectedWearerId = null;
  let siteId = '';
  let search = '';

  function desk() {
    return root.WebRequestDeskBridge || {};
  }

  function previewQuery() {
    const data = desk().getData ? desk().getData() : {};
    const q = new URLSearchParams();
    if (!data.customerSession) {
      if (data.previewAccountId) q.set('account_id', String(data.previewAccountId));
      if (data.previewPageId) q.set('page_id', data.previewPageId);
      if (data.previewCustomerId) q.set('preview_customer', String(data.previewCustomerId));
    }
    const cid = desk().customerId ? desk().customerId() : 0;
    if (cid) q.set('customer_id', String(cid));
    if (siteId) q.set('site_id', siteId);
    return q.toString();
  }

  async function fetchStatus() {
    const api = desk().api;
    if (!api) throw new Error('読み込みに失敗しました。');
    cache = await api(null, '/api/web-request/rental-status?' + previewQuery());
    return cache;
  }

  function groupedWearers(rows) {
    const term = search.trim().toLowerCase();
    const groups = new Map();
    (rows || []).forEach((w) => {
      if (term && !(w.name || '').toLowerCase().includes(term)) return;
      const dept = (w.department || '').trim() || '未設定';
      if (!groups.has(dept)) groups.set(dept, []);
      groups.get(dept).push(w);
    });
    return groups;
  }

  function statusHtml(item) {
    const main = esc(item.status || '貸与中');
    const extra = item.cleaning && item.status !== 'クリーニング中' ? '<small class="rental-status-note">クリーニング中</small>' : '';
    return main + extra;
  }

  function render() {
    const rootEl = document.querySelector('#rental-status');
    if (!rootEl || rootEl.hidden) return;
    const sites = (cache && cache.sites) || [];
    const field = document.querySelector('#rental-status-site-field');
    const sel = document.querySelector('#rental-status-site');
    if (field && sel) {
      field.hidden = sites.length <= 1;
      const old = siteId;
      sel.innerHTML = sites.map((s) => `<option value="${esc(s.id)}">${esc(s.name)}</option>`).join('');
      if (sites.some((s) => s.id === old)) sel.value = old;
      else if (sites[0]) {
        siteId = sites.length === 1 ? sites[0].id : (sel.value || '');
        if (siteId) sel.value = siteId;
      }
    }
    const summary = document.querySelector('#rental-status-summary');
    if (summary) summary.textContent = `着用者 ${cache ? cache.wearer_count : 0}人 ／ 貸与 ${cache ? cache.loan_count : 0}点`;
    const list = document.querySelector('#rental-status-wearer-list');
    const itemsBox = document.querySelector('#rental-status-item-list');
    if (!list || !itemsBox) return;
    const groups = groupedWearers(cache && cache.wearers);
    if (![...groups.values()].some((rows) => rows.length)) {
      list.innerHTML = '<p class="small">表示できる着用者はいません。</p>';
    } else {
      list.innerHTML = [...groups.entries()].map(([dept, rows]) =>
        `<p class="rental-status-dept">${esc(dept)}</p>` + rows.map((w) =>
          `<button type="button" class="rental-status-wearer${selectedWearerId === w.id ? ' active' : ''}" data-rental-wearer="${w.id}"><strong>${esc(w.name)}</strong><small>${esc(w.department || '')}</small><span>${w.loan_count}点</span></button>`
        ).join('')
      ).join('');
    }
    const wearer = (cache && cache.wearers || []).find((w) => w.id === selectedWearerId);
    if (!wearer) {
      itemsBox.innerHTML = '<p class="small">着用者を選ぶと、貸与中のバーコードが表示されます。</p>';
      return;
    }
    const canExchange = cache.can_request !== false && !(desk().getData && desk().getData().previewCanRequest === false);
    itemsBox.innerHTML = `<p><strong>${esc(wearer.name)}</strong>　${esc(wearer.department || '')}</p><table class="rental-status-table"><thead><tr><th>バーコード</th><th>品目</th><th>サイズ</th><th>貸与日</th><th>状態</th><th></th></tr></thead><tbody>${
      (wearer.items || []).map((item) => `<tr><td>${esc(item.barcode)}</td><td>${esc(item.product_name)}</td><td>${esc(item.size)}</td><td>${esc(item.issued_date)}</td><td>${statusHtml(item)}</td><td>${canExchange && !item.exchange_unreturned ? `<button type="button" data-rental-exchange="${esc(item.barcode)}">交換</button>` : ''}</td></tr>`).join('')
    }</tbody></table>`;
  }

  async function loadAndRender() {
    const box = document.querySelector('#rental-status-wearer-list');
    if (box) box.innerHTML = '<p class="small">読み込み中…</p>';
    try {
      await fetchStatus();
      if (selectedWearerId && !(cache.wearers || []).some((w) => w.id === selectedWearerId)) selectedWearerId = null;
      render();
    } catch (e) {
      if (box) box.innerHTML = `<p class="small">${esc(e.message || '貸与状況を読み込めませんでした。')}</p>`;
    }
  }

  function fillSize(select, size) {
    if (!select) return;
    if (![...select.options].some((o) => o.value === size || o.textContent === size)) {
      const opt = document.createElement('option');
      opt.value = size;
      opt.textContent = size;
      select.append(opt);
    }
    select.value = size;
  }

  async function startExchange(barcode) {
    const bridge = desk();
    if (bridge.getData && bridge.getData().previewCanRequest === false) {
      bridge.notify && bridge.notify('この利用者は閲覧のみです。');
      return;
    }
    const q = new URLSearchParams(previewQuery());
    q.set('barcode', barcode);
    q.delete('site_id');
    const info = await bridge.api(null, '/api/web-request/rental-status?' + q.toString());
    if (bridge.tab) bridge.tab('order');
    const scopeSel = document.querySelector('#scope-select');
    const wearerSite = info.site_id || '';
    if (scopeSel && [...scopeSel.options].some((o) => o.value === wearerSite)) {
      scopeSel.value = wearerSite;
      scopeSel.dispatchEvent(new Event('change'));
    }
    const typeSel = document.querySelector('#request-type');
    if (typeSel && [...typeSel.options].some((o) => o.value === 'サイズ交換')) {
      typeSel.value = 'サイズ交換';
      typeSel.dispatchEvent(new Event('change'));
    }
    if (bridge.syncExchangeFields) bridge.syncExchangeFields();
    const wearer = document.querySelector('#wearer');
    if (wearer) wearer.value = info.wearer_name || '';
    const depSel = document.querySelector('#department');
    if (depSel && info.department) {
      const hit = [...depSel.options].find((o) => o.textContent.trim() === String(info.department).trim());
      if (hit) {
        depSel.value = hit.value;
        depSel.dispatchEvent(new Event('change'));
      }
    }
    const inp = document.querySelector('#barcode-pick-input');
    if (inp) inp.value = info.barcode || barcode;
    const st = document.querySelector('#barcode-pick-status');
    const products = bridge.getProducts ? bridge.getProducts() : [];
    const product = products.find((p) => Number(p.customer_product_id) === Number(info.customer_product_id) || Number(p.product_id) === Number(info.product_id));
    if (!product) {
      if (st) st.textContent = 'このバーコードの制服を依頼一覧から確認してください。';
      return info;
    }
    fillSize(document.querySelector(`[data-old-size="${product.id}"]`), info.size || '');
    fillSize(document.querySelector(`[data-size="${product.id}"]`), info.size || '');
    const qty = document.querySelector(`[data-qty="${product.id}"]`);
    if (qty) qty.value = '1';
    if (bridge.setCart) {
      bridge.setCart([{
        id: product.id,
        name: product.name,
        stock_name: product.stock_name || product.name,
        code: product.code || '',
        color: product.color,
        size: info.size || '',
        old_size: info.size || '',
        qty: 1,
        customer_product_id: product.customer_product_id,
        product_id: product.product_id,
        embroidery: product.embroidery,
        default_qty: product.contract_qty,
        hem_processing: !!product.hem_processing,
        processing_days: product.hem_processing ? Number(product.processing_days) || 0 : 0,
        barcode: info.barcode || barcode,
      }]);
    }
    if (bridge.renderCart) bridge.renderCart();
    if (st) st.textContent = `バーコード「${info.barcode || barcode}」を選びました。`;
    return info;
  }

  async function pickBarcode() {
    const inp = document.querySelector('#barcode-pick-input');
    const st = document.querySelector('#barcode-pick-status');
    const code = (inp && inp.value || '').trim();
    if (!code) {
      if (st) st.textContent = 'バーコード番号を入力してください。';
      inp && inp.focus();
      return;
    }
    try {
      await startExchange(code);
    } catch (e) {
      if (st) st.textContent = e.message || 'バーコードを確認できませんでした。';
    }
  }

  function bind() {
    const rootEl = document.querySelector('#rental-status');
    if (!rootEl || rootEl.dataset.bound) return;
    rootEl.dataset.bound = '1';
    rootEl.addEventListener('click', (e) => {
      const wearerBtn = e.target.closest('[data-rental-wearer]');
      if (wearerBtn) {
        selectedWearerId = Number(wearerBtn.dataset.rentalWearer);
        render();
        return;
      }
      const ex = e.target.closest('[data-rental-exchange]');
      if (ex) startExchange(ex.dataset.rentalExchange).catch((err) => desk().notify && desk().notify(err.message));
    });
    document.querySelector('#rental-status-search')?.addEventListener('input', (e) => {
      search = e.target.value || '';
      render();
    });
    document.querySelector('#rental-status-site')?.addEventListener('change', (e) => {
      siteId = e.target.value || '';
      selectedWearerId = null;
      loadAndRender();
    });
  }

  root.WebRequestRentalStatus = {
    bind,
    render,
    loadAndRender,
    startExchange,
    pickBarcode,
    groupedWearers,
    statusHtml,
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', bind);
  else bind();
})(typeof window !== 'undefined' ? window : globalThis);
