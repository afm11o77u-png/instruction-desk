(() => {
  'use strict';
  const uniformsPage = /^\/rental\/uniforms\/?$/.test(location.pathname);
  const wearersPage = /^\/rental\/wearers\/?$/.test(location.pathname);
  if (!uniformsPage && !wearersPage) return;

  const $ = (s, root = document) => root.querySelector(s);
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[c]));

  const FACTORY_STATES = [
    '工場入荷', '染み抜き', '染み抜き完了', '修理中', '修理完了', '破損交換', '履歴無し', '客先',
  ];
  const RETURN_STATES = ['返却済', '貸与中'];

  let catalog = { customers: [], products: [], handles: [], sites: [], canWrite: false };
  let current = null;
  let busy = false;

  async function api(url, body) {
    const response = await fetch(url, body
      ? { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Desk-Request': '1' }, body: JSON.stringify(body) }
      : { cache: 'no-store' });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) {
      const err = Error(result.error || '処理できませんでした。');
      err.status = response.status;
      throw err;
    }
    if (body) notifyRentalDataChanged();
    return result;
  }

  function notifyRentalDataChanged() {
    const event = new CustomEvent('rental-data-changed');
    window.dispatchEvent(event);
    try {
      if (window.parent && window.parent !== window) window.parent.dispatchEvent(new CustomEvent('rental-data-changed'));
    } catch (_) { /* cross-origin parent */ }
  }

  function dash(value) {
    const text = String(value ?? '').trim();
    return text || '';
  }

  function formatInseam(value) {
    if (value == null || value === '') return '';
    const text = String(value).trim();
    if (!text) return '';
    return Number.isFinite(Number(text)) ? text + 'cm' : text;
  }

  function optionHtml(values, selected) {
    return values.map((value) => (
      '<option value="' + esc(value) + '"' + (value === selected ? ' selected' : '') + '>' + esc(value) + '</option>'
    )).join('');
  }

  function returnSelectValue(flag) {
    if (flag === '返却済') return '返却済';
    return '貸与中';
  }

  function mountButton() {
    if ($('#barcode-product-open')) return;
    const host = $('#menu-customer-name');
    if (!host) return;
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.id = 'barcode-product-open';
    btn.className = 'rental-menu-action';
    btn.textContent = '商品情報';
    host.after(btn);
    btn.onclick = openPanel;
  }

  function mountDialog() {
    if ($('#barcode-product-dialog')) return;
    const dlg = document.createElement('dialog');
    dlg.id = 'barcode-product-dialog';
    dlg.innerHTML = '<div class="dialog-header"><h2>商品情報</h2><button type="button" id="barcode-product-close">閉じる</button></div>'
      + '<div id="barcode-product-body">'
      + '<form id="barcode-product-form"><input id="barcode-product-code" type="text" maxlength="150" autocomplete="off" placeholder="バーコード">'
      + '<button type="submit" class="primary">表示</button></form>'
      + '<p id="barcode-product-error" role="alert"></p>'
      + '<div id="barcode-product-result" hidden>'
      + '<dl id="barcode-product-grid"></dl>'
      + '<div id="barcode-product-flags">'
      + '<label>工場フラグ<select id="barcode-product-factory"></select></label>'
      + '<label>返却フラグ<select id="barcode-product-return"></select></label>'
      + '</div>'
      + '<div id="barcode-product-actions">'
      + '<button type="button" id="barcode-product-reissue">再発行</button>'
      + '<button type="button" id="barcode-product-exchange">廃棄交換</button>'
      + '<button type="button" id="barcode-product-delete">削除</button>'
      + '<button type="button" id="barcode-product-wearer">個人表示</button>'
      + '</div></div></div>';
    document.body.append(dlg);
    $('#barcode-product-close').onclick = () => dlg.close();
    $('#barcode-product-form').onsubmit = (e) => {
      e.preventDefault();
      lookup($('#barcode-product-code').value);
    };
    $('#barcode-product-factory').onchange = () => changeFactory();
    $('#barcode-product-return').onchange = () => changeReturn();
    $('#barcode-product-reissue').onclick = () => reissue();
    $('#barcode-product-exchange').onclick = () => exchange();
    $('#barcode-product-delete').onclick = () => removeUnit();
    $('#barcode-product-wearer').onclick = () => openWearer();
  }

  function openPanel() {
    mountDialog();
    const dlg = $('#barcode-product-dialog');
    $('#barcode-product-error').textContent = '';
    if (!dlg.open) dlg.showModal();
    const input = $('#barcode-product-code');
    input.value = '';
    input.focus();
  }

  function setBusy(next) {
    busy = next;
    ['barcode-product-factory', 'barcode-product-return', 'barcode-product-reissue',
      'barcode-product-exchange', 'barcode-product-delete', 'barcode-product-wearer'].forEach((id) => {
      const el = $('#' + id);
      if (el && next) el.disabled = true;
    });
    if (!next) syncActions();
  }

  function syncActions() {
    const perm = (current && current.permissions) || {};
    const factory = $('#barcode-product-factory');
    const ret = $('#barcode-product-return');
    if (factory) factory.disabled = busy || !perm.can_factory;
    if (ret) ret.disabled = busy || !perm.can_return;
    const reissue = $('#barcode-product-reissue');
    const exchange = $('#barcode-product-exchange');
    const del = $('#barcode-product-delete');
    const wearer = $('#barcode-product-wearer');
    if (reissue) {
      reissue.hidden = !perm.can_reissue;
      reissue.disabled = busy || !current;
    }
    if (exchange) {
      exchange.hidden = !catalog.canWrite;
      exchange.disabled = busy || !perm.can_exchange;
    }
    if (del) {
      del.hidden = false;
      del.disabled = busy || !perm.can_delete;
    }
    if (wearer) wearer.disabled = busy || !perm.can_wearer;
  }

  function render(info) {
    current = info;
    const box = $('#barcode-product-result');
    const grid = $('#barcode-product-grid');
    if (!info) {
      box.hidden = true;
      grid.innerHTML = '';
      return;
    }
    const rows = [
      ['顧客名', info.customer_name],
      ['拠点名', info.site_name],
      ['部署名', info.department],
      ['個人名', info.wearer_name],
      ['サイズ', info.size],
      ['総丈', formatInseam(info.inseam_cm)],
      ['状態フラグ', info.status_flag],
      ['返却フラグ', info.return_flag],
      ['登録年月日', info.acquired_date],
      ['最終入荷日', info.last_inbound_date],
      ['最終出荷日', info.last_outbound_date],
      ['洗濯回数', info.wash_count == null ? '0' : String(info.wash_count)],
      ['削除フラグ', info.deleted_flag],
    ];
    grid.innerHTML = rows.map(([label, value]) => (
      '<dt>' + esc(label) + '</dt><dd>' + esc(dash(value)) + '</dd>'
    )).join('');
    const factoryChoices = (info.factory_flag_choices && info.factory_flag_choices.length)
      ? info.factory_flag_choices : FACTORY_STATES;
    const returnChoices = (info.return_flag_choices && info.return_flag_choices.length)
      ? info.return_flag_choices : RETURN_STATES;
    $('#barcode-product-factory').innerHTML = optionHtml(factoryChoices, info.factory_flag);
    $('#barcode-product-return').innerHTML = optionHtml(returnChoices, returnSelectValue(info.return_flag));
    box.hidden = false;
    syncActions();
  }

  async function lookup(barcode) {
    const code = String(barcode || '').trim();
    $('#barcode-product-error').textContent = '';
    if (!code) {
      $('#barcode-product-error').textContent = 'バーコードを入力してください。';
      return;
    }
    setBusy(true);
    try {
      const info = await api('/api/rental/barcode-product?barcode=' + encodeURIComponent(code));
      render(info);
    } catch (err) {
      render(null);
      $('#barcode-product-error').textContent = err.message;
    } finally {
      setBusy(false);
      $('#barcode-product-code').focus();
    }
  }

  async function reload() {
    if (!current || !current.barcode) return;
    const info = await api('/api/rental/barcode-product?barcode=' + encodeURIComponent(current.barcode));
    render(info);
  }

  async function changeFactory() {
    if (!current || busy) return;
    const next = $('#barcode-product-factory').value;
    if (next === current.factory_flag) return;
    if (!confirm('工場フラグを変更しますか？')) {
      $('#barcode-product-factory').value = current.factory_flag;
      return;
    }
    setBusy(true);
    try {
      const info = await api('/api/rental/barcode-product', {
        action: 'factory_flag', barcode: current.barcode, status: next,
      });
      render(info);
    } catch (err) {
      $('#barcode-product-error').textContent = err.message;
      $('#barcode-product-factory').value = current.factory_flag;
    } finally {
      setBusy(false);
    }
  }

  async function changeReturn() {
    if (!current || busy) return;
    const next = $('#barcode-product-return').value;
    if (next === returnSelectValue(current.return_flag)) return;
    if (!confirm('返却フラグを変更しますか？')) {
      $('#barcode-product-return').value = returnSelectValue(current.return_flag);
      return;
    }
    setBusy(true);
    try {
      const info = await api('/api/rental/barcode-product', {
        action: 'return_flag', barcode: current.barcode, status: next,
      });
      render(info);
    } catch (err) {
      $('#barcode-product-error').textContent = err.message;
      $('#barcode-product-return').value = returnSelectValue(current.return_flag);
    } finally {
      setBusy(false);
    }
  }

  function customerForPrint(info) {
    return (catalog.customers || []).find((c) => Number(c.id) === Number(info.customer_id)) || {
      id: info.customer_id, name: info.customer_name,
    };
  }

  function printUnit(unit, info) {
    const apiLabel = window;
    if (!apiLabel.openBarcodeLabelPrint || !apiLabel.resolveLayout || !apiLabel.prepareUnitFields) {
      alert('ラベル印刷の準備ができていません。再読み込みしてください。');
      return;
    }
    const customer = customerForPrint(info || current || {});
    const fields = apiLabel.prepareUnitFields(unit, customer, catalog);
    if (!fields) return;
    fields.employee_code = unit.wearer_employee_code || fields.employee_code || '';
    fields.wearer_name = unit.name_label || unit.wearer_name_label || unit.wearer_name || fields.wearer_name || '';
    const siteId = unit.wearer_site_id || null;
    const site = siteId ? (catalog.sites || []).find((s) => s.id === siteId && Number(s.customer_id) === Number(customer.id)) : null;
    const layoutRaw = (site && Object.prototype.hasOwnProperty.call(site, 'barcode_label_layout') && site.barcode_label_layout != null)
      ? site.barcode_label_layout
      : (customer.barcodeLabelLayout ?? null);
    apiLabel.openBarcodeLabelPrint(apiLabel.resolveLayout(layoutRaw), [fields]);
  }

  async function reissue() {
    if (!current || busy) return;
    setBusy(true);
    try {
      const saved = await api('/api/rental/barcode-product', { action: 'reissue', barcode: current.barcode });
      printUnit(saved.print_unit || current.print_unit, saved);
      await reload();
    } catch (err) {
      $('#barcode-product-error').textContent = err.message;
    } finally {
      setBusy(false);
    }
  }

  async function exchange() {
    if (!current || busy) return;
    if (!confirm('このバーコードを返却済にし、同じ内容で新しいバーコードを発行しますか？')) return;
    setBusy(true);
    try {
      const saved = await api('/api/rental/barcode-product', { action: 'exchange', barcode: current.barcode });
      if (saved.print_unit) printUnit(saved.print_unit, saved.info || saved);
      if (saved.info) render(saved.info);
      else await reload();
      if (saved.barcode) $('#barcode-product-code').value = saved.barcode;
    } catch (err) {
      $('#barcode-product-error').textContent = err.message;
      try { await reload(); } catch (_) { /* keep current */ }
    } finally {
      setBusy(false);
    }
  }

  async function removeUnit() {
    if (!current || busy) return;
    if (!confirm('このバーコードを削除しますか？')) return;
    setBusy(true);
    try {
      const info = await api('/api/rental/barcode-product', { action: 'delete', barcode: current.barcode });
      render(info);
    } catch (err) {
      $('#barcode-product-error').textContent = err.message;
    } finally {
      setBusy(false);
    }
  }

  function wearerTargetUrl(info) {
    const url = new URL('/rental/wearers', location.origin);
    if (new URLSearchParams(location.search).get('embed') === '1') url.searchParams.set('embed', '1');
    if (info.customer_id) url.searchParams.set('customer_id', String(info.customer_id));
    if (info.site_id) url.searchParams.set('site_id', String(info.site_id));
    if (info.department) url.searchParams.set('department', String(info.department));
    if (info.wearer_id) url.searchParams.set('wearer_id', String(info.wearer_id));
    return url;
  }

  function openWearer() {
    if (!current || !current.wearer_id) return;
    const target = wearerTargetUrl(current);
    if (window.parent && window.parent !== window) {
      const parentUrl = new URL('/?module=desk&view=rental-wearers', location.origin);
      parentUrl.searchParams.set('customer_id', String(current.customer_id || ''));
      if (current.site_id) parentUrl.searchParams.set('site_id', String(current.site_id));
      if (current.department) parentUrl.searchParams.set('department', String(current.department));
      parentUrl.searchParams.set('wearer_id', String(current.wearer_id));
      try {
        window.parent.location.href = parentUrl.pathname + parentUrl.search;
        return;
      } catch (_) { /* fall through */ }
    }
    location.href = target.pathname + target.search;
  }

  function focusParams() {
    const own = new URLSearchParams(location.search);
    let parent = null;
    try {
      if (window.parent && window.parent !== window) parent = new URLSearchParams(window.parent.location.search);
    } catch (_) { parent = null; }
    const get = (key) => own.get(key) || (parent && parent.get(key)) || '';
    return {
      siteId: get('site_id'),
      department: get('department'),
      wearerId: get('wearer_id'),
    };
  }

  async function waitFor(selector, tries = 40) {
    for (let i = 0; i < tries; i++) {
      const node = $(selector);
      if (node) return node;
      await new Promise((r) => setTimeout(r, 50));
    }
    return null;
  }

  async function applyWearerFocus() {
    const want = focusParams();
    if (!want.wearerId && !want.siteId && !want.department) return;
    if (want.siteId) {
      const btn = await waitFor('#wearer-site-btn');
      if (btn && !btn.closest('[hidden]')) {
        btn.click();
        const opt = await waitFor('[data-wearer-site="' + want.siteId.replace(/"/g, '') + '"]');
        if (opt) opt.click();
      }
    }
    if (want.department) {
      await waitFor('#wearer-department-btn');
      const deptBtn = $('#wearer-department-btn');
      if (deptBtn) {
        deptBtn.click();
        const opt = await waitFor('[data-wearer-department="' + want.department.replace(/"/g, '') + '"]');
        if (opt) opt.click();
      }
    }
    if (!want.wearerId) return;
    const row = await waitFor('tr[data-roster-wearer="' + String(want.wearerId).replace(/"/g, '') + '"]', 60);
    if (!row) return;
    row.classList.add('barcode-product-focus');
    row.focus();
    if (typeof row.scrollIntoView === 'function') row.scrollIntoView({ block: 'nearest' });
  }

  async function boot() {
    try {
      catalog = window.__rentalCatalogRequest
        ? await window.__rentalCatalogRequest
        : await api('/api/rental/catalog');
    } catch (_) {
      catalog = { customers: [], products: [], handles: [], sites: [], canWrite: false };
    }
    if (uniformsPage) {
      mountButton();
      mountDialog();
    }
    if (wearersPage) applyWearerFocus();
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
