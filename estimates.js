(() => {
  'use strict';

  const $ = (sel) => document.querySelector(sel);
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const yen = (n) => '¥' + Math.round(Number(n) || 0).toLocaleString('ja-JP');

  let currentUser = null;
  let estList = [];
  let state = null;
  let dirty = false;
  let toastTimer = null;

  function toast(msg) {
    const el = $('#est-toast');
    if (!el) return;
    el.textContent = msg;
    el.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.remove('show'), 2600);
  }

  function todayStr(addDays = 0) {
    const d = new Date();
    d.setDate(d.getDate() + addDays);
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  }

  function emptyItem(kind = '商品') {
    const unit = kind === '加工' ? '箇所' : kind === 'レンタル' ? '着/月' : '着';
    return {
      kind,
      maker: '',
      sku: '',
      name: '',
      size: '',
      qty: 1,
      unit,
      listPrice: 0,
      rate: 0,
      unitPrice: 0,
      costPrice: 0,
      note: '',
    };
  }

  function newState() {
    return {
      id: null,
      estimateNo: '',
      mode: 'sales',
      status: '作成中',
      title: '',
      customer: '',
      department: '',
      contact: '',
      issueDate: todayStr(0),
      validUntil: todayStr(30),
      deliveryNote: '',
      paymentNote: '',
      rentalTerm: '',
      issuerStaff: currentUser ? (currentUser.name || currentUser.login || '') : '',
      taxRate: 10,
      taxRounding: 'floor',
      discount: 0,
      note: '',
      items: [emptyItem('商品'), emptyItem('商品'), emptyItem('加工')],
    };
  }

  async function api(url, body) {
    const opt = body !== undefined
      ? { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
      : { credentials: 'same-origin' };
    const res = await fetch(url, opt);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || '通信に失敗しました。');
    return data;
  }

  function setDirty(v) {
    dirty = !!v;
    const badge = $('#est-dirty-badge');
    if (badge) badge.hidden = !dirty;
  }

  function statusClass(st) {
    if (st === '提出済') return 'st-sent';
    if (st === '受注') return 'st-won';
    if (st === '失注') return 'st-lost';
    return 'st-draft';
  }

  function renderList() {
    const q = ($('#est-search').value || '').trim().toLowerCase();
    const stFilter = $('#est-filter-status').value || '';
    const filtered = estList.filter((e) => {
      if (stFilter && e.status !== stFilter) return false;
      if (!q) return true;
      return [e.estimateNo, e.customer, e.department, e.title].some((v) => String(v || '').toLowerCase().includes(q));
    });
    $('#est-list-count').textContent = `${filtered.length}件`;
    const box = $('#est-list');
    if (!filtered.length) {
      box.innerHTML = '<div style="font-size:.8rem;color:#c6dfd0;padding:8px 4px">該当する見積はありません。</div>';
      return;
    }
    box.innerHTML = filtered.map((e) => {
      const active = state && state.id === e.id ? ' active' : '';
      const modeBadge = e.mode === 'rental' ? '<span class="est-badge mode-rental">レンタル</span>' : '';
      return `
        <button type="button" class="est-list-item${active}" data-id="${e.id}">
          <div class="est-list-top">
            <span>${esc(e.estimateNo || '番号未設定')}</span>
            <span>${modeBadge} <span class="est-badge ${statusClass(e.status)}">${esc(e.status)}</span></span>
          </div>
          <div class="est-list-cust">${esc(e.customer || '（顧客名未入力）')}</div>
          <div class="est-list-title">${esc(e.title || '')}</div>
          <div class="est-list-meta">
            <span>${esc(e.issueDate || '')}</span>
            <strong>${yen(e.totalAmount)}</strong>
          </div>
        </button>
      `;
    }).join('');
  }

  function syncModeUi() {
    document.querySelectorAll('input[name="est-mode"]').forEach((r) => {
      r.checked = r.value === state.mode;
    });
    $('#f-rental-wrap').hidden = state.mode !== 'rental';
  }

  function fillForm() {
    $('#est-page-heading').textContent = state.id ? `見積編集：${state.estimateNo || ''}` : '新規見積書';
    $('#est-duplicate').hidden = !state.id;
    $('#est-delete').hidden = !state.id;
    $('#f-estimate-no').value = state.estimateNo || '';
    $('#f-status').value = state.status || '作成中';
    $('#f-issue-date').value = state.issueDate || '';
    $('#f-valid-until').value = state.validUntil || '';
    $('#f-customer').value = state.customer || '';
    $('#f-department').value = state.department || '';
    $('#f-contact').value = state.contact || '';
    $('#f-title').value = state.title || '';
    $('#f-delivery').value = state.deliveryNote || '';
    $('#f-payment').value = state.paymentNote || '';
    $('#f-rental-term').value = state.rentalTerm || '';
    $('#f-issuer-staff').value = state.issuerStaff || '';
    $('#f-tax-rate').value = state.taxRate ?? 10;
    $('#f-tax-rounding').value = state.taxRounding || 'floor';
    $('#f-discount').value = state.discount ?? 0;
    $('#f-note').value = state.note || '';
    syncModeUi();
    renderItems();
    recalc();
    renderList();
  }

  function renderItems() {
    const tbody = $('#est-items-body');
    const kinds = ['商品', '加工', 'レンタル', '初期費用', '諸費用'];
    tbody.innerHTML = state.items.map((it, idx) => {
      const kindOpts = kinds.map((k) => `<option value="${k}"${it.kind === k ? ' selected' : ''}>${k}</option>`).join('');
      return `
        <tr data-idx="${idx}">
          <td class="col-no">${idx + 1}</td>
          <td class="col-kind"><select data-f="kind">${kindOpts}</select></td>
          <td class="col-maker"><input type="text" data-f="maker" value="${esc(it.maker)}" placeholder="メーカー"></td>
          <td class="col-sku"><input type="text" data-f="sku" value="${esc(it.sku)}" placeholder="品番"></td>
          <td class="col-name"><input type="text" data-f="name" value="${esc(it.name)}" placeholder="品名・加工内容"></td>
          <td class="col-size"><input type="text" data-f="size" value="${esc(it.size)}" placeholder="サイズ"></td>
          <td class="col-qty"><input type="number" class="num" data-f="qty" step="any" value="${it.qty ?? ''}"></td>
          <td class="col-unit"><input type="text" data-f="unit" value="${esc(it.unit)}"></td>
          <td class="col-num"><input type="number" class="num" data-f="listPrice" step="1" value="${it.listPrice || ''}"></td>
          <td class="col-rate"><input type="number" class="num" data-f="rate" step="0.1" value="${it.rate || ''}"></td>
          <td class="col-num"><input type="number" class="num" data-f="unitPrice" step="1" value="${it.unitPrice ?? ''}"></td>
          <td class="col-amt" data-out="amount">¥0</td>
          <td class="col-cost cost-col"><input type="number" class="num" data-f="costPrice" step="1" value="${it.costPrice || ''}"></td>
          <td class="col-margin cost-col" data-out="margin">-</td>
          <td class="col-note"><input type="text" data-f="note" value="${esc(it.note)}"></td>
          <td class="col-act">
            <button type="button" class="est-row-btn" data-act="up" title="上へ">↑</button>
            <button type="button" class="est-row-btn" data-act="down" title="下へ">↓</button>
            <button type="button" class="est-row-btn del" data-act="del" title="削除">×</button>
          </td>
        </tr>
      `;
    }).join('');
  }

  function recalc() {
    let subtotal = 0;
    let costTotal = 0;
    const rows = document.querySelectorAll('#est-items-body tr');
    state.items.forEach((it, idx) => {
      const qty = Number(it.qty) || 0;
      const up = Number(it.unitPrice) || 0;
      const cp = Number(it.costPrice) || 0;
      const amt = Math.round(qty * up);
      const costAmt = Math.round(qty * cp);
      subtotal += amt;
      costTotal += costAmt;
      const tr = rows[idx];
      if (tr) {
        const amtEl = tr.querySelector('[data-out="amount"]');
        if (amtEl) amtEl.textContent = yen(amt);
        const mEl = tr.querySelector('[data-out="margin"]');
        if (mEl) {
          if (amt > 0 && cp > 0) {
            const pct = ((amt - costAmt) / amt) * 100;
            mEl.textContent = `${pct.toFixed(1)}%`;
          } else {
            mEl.textContent = '-';
          }
        }
      }
    });

    const discount = Math.max(0, Math.round(Number(state.discount) || 0));
    const taxRate = Math.max(0, Math.min(30, Math.round(Number(state.taxRate) || 0)));
    const taxable = Math.max(0, subtotal - discount);
    const rawTax = taxable * (taxRate / 100);
    const tax = state.taxRounding === 'round' ? Math.round(rawTax) : Math.floor(rawTax);
    const total = taxable + tax;
    const profit = taxable - costTotal;
    const margin = taxable > 0 ? (profit / taxable) * 100 : 0;

    $('#sum-subtotal').textContent = yen(subtotal);
    $('#sum-tax').textContent = yen(tax);
    $('#sum-total').textContent = yen(total);
    $('#sum-cost').textContent = yen(costTotal);
    $('#sum-profit').textContent = yen(profit);
    $('#sum-margin').textContent = `${margin.toFixed(1)}%`;

    return { subtotal, discount, taxable, taxRate, tax, total, costTotal, profit, margin };
  }

  async function refreshList() {
    try {
      const r = await api('/api/estimates');
      estList = r.estimates || [];
      renderList();
    } catch (e) {
      toast(e.message);
    }
  }

  async function loadEstimate(id) {
    if (dirty && !confirm('保存していない変更があります。別の見積を開きますか？')) return;
    try {
      const data = await api(`/api/estimates/${Number(id)}`);
      state = {
        ...data,
        items: Array.isArray(data.items) && data.items.length ? data.items : [emptyItem('商品')],
      };
      setDirty(false);
      fillForm();
    } catch (e) {
      toast(e.message);
    }
  }

  async function saveEstimate() {
    try {
      const saved = await api('/api/estimates/save', state);
      state = {
        ...saved,
        items: Array.isArray(saved.items) && saved.items.length ? saved.items : [emptyItem('商品')],
      };
      setDirty(false);
      await refreshList();
      fillForm();
      toast('見積書を保存しました。');
    } catch (e) {
      toast(e.message);
    }
  }

  async function deleteEstimate() {
    if (!state.id) return;
    if (!confirm(`見積書「${state.estimateNo || state.title}」を削除しますか？`)) return;
    try {
      await api('/api/estimates/delete', { id: state.id });
      state = newState();
      setDirty(false);
      await refreshList();
      fillForm();
      toast('見積書を削除しました。');
    } catch (e) {
      toast(e.message);
    }
  }

  function duplicateEstimate() {
    state = {
      ...structuredClone(state),
      id: null,
      estimateNo: '',
      status: '作成中',
      issueDate: todayStr(0),
      validUntil: todayStr(30),
    };
    setDirty(true);
    fillForm();
    toast('見積書を複製しました（保存すると新しい見積番号が採番されます）。');
  }

  function printEstimate() {
    const calc = recalc();
    const validItems = state.items.filter((it) =>
      [it.maker, it.sku, it.name, it.size, it.note].some((v) => String(v || '').trim()) || Number(it.unitPrice)
    );
    const modeLabel = state.mode === 'rental' ? '御 見 積 書（レンタル）' : '御 見 積 書';
    const customerLine = state.customer ? `${state.customer} 御中` : '御中';
    const deptContact = [state.department, state.contact ? `${state.contact} 様` : ''].filter(Boolean).join('　');

    const rowsHtml = validItems.map((it, i) => {
      const qty = Number(it.qty) || 0;
      const up = Number(it.unitPrice) || 0;
      const amt = Math.round(qty * up);
      const spec = [it.maker, it.sku, it.name].filter(Boolean).join(' ');
      return `
        <tr>
          <td class="ctr">${i + 1}</td>
          <td class="ctr">${esc(it.kind)}</td>
          <td>${esc(spec)}</td>
          <td class="ctr">${esc(it.size)}</td>
          <td class="num">${qty ? qty.toLocaleString('ja-JP') : ''}</td>
          <td class="ctr">${esc(it.unit)}</td>
          <td class="num">${yen(up)}</td>
          <td class="num">${yen(amt)}</td>
          <td>${esc(it.note)}</td>
        </tr>
      `;
    }).join('') || '<tr><td colspan="9" class="ctr">明細がありません</td></tr>';

    const rentalCond = state.mode === 'rental' && state.rentalTerm
      ? `<tr><th>契約・集配条件</th><td colspan="3">${esc(state.rentalTerm)}</td></tr>`
      : '';
    const discountRow = calc.discount > 0
      ? `<tr><th>出精値引き</th><td>-${yen(calc.discount)}</td></tr>`
      : '';

    $('#est-print-area').innerHTML = `
      <h1 class="ep-title">${modeLabel}</h1>
      <div class="ep-head">
        <div class="ep-to">
          <div class="ep-customer">${esc(customerLine)}</div>
          ${deptContact ? `<div class="ep-subto">${esc(deptContact)}</div>` : ''}
          <div class="ep-greet">下記の通りお見積り申し上げます。ご検討のほどよろしくお願い申し上げます。</div>
        </div>
        <div class="ep-meta">
          <div>見積番号：<strong>${esc(state.estimateNo || '（未採番）')}</strong></div>
          <div>見積日：${esc(state.issueDate || '')}</div>
          <div>有効期限：${esc(state.validUntil || '')}</div>
          <div>担当：${esc(state.issuerStaff || '')}</div>
          <div class="ep-stamp-row">
            <div class="ep-stamp"><span>承認</span></div>
            <div class="ep-stamp"><span>確認</span></div>
            <div class="ep-stamp"><span>担当</span></div>
          </div>
        </div>
      </div>

      <div class="ep-grand-box">
        <span class="ep-grand-label">御見積合計金額（税込）</span>
        <span class="ep-grand-val">${yen(calc.total)} -</span>
      </div>

      <table class="ep-conds">
        <tr>
          <th>件名</th><td colspan="3"><strong>${esc(state.title || '')}</strong></td>
        </tr>
        <tr>
          <th>納期・引渡場所</th><td>${esc(state.deliveryNote || '')}</td>
          <th>お支払条件</th><td>${esc(state.paymentNote || '')}</td>
        </tr>
        ${rentalCond}
      </table>

      <table class="ep-table">
        <thead>
          <tr>
            <th style="width:28px">No</th>
            <th style="width:54px">区分</th>
            <th>品名・メーカー・品番</th>
            <th style="width:48px">サイズ</th>
            <th style="width:44px">数量</th>
            <th style="width:42px">単位</th>
            <th style="width:74px">単価</th>
            <th style="width:82px">金額</th>
            <th style="width:90px">備考</th>
          </tr>
        </thead>
        <tbody>${rowsHtml}</tbody>
      </table>

      <div class="ep-totals-wrap">
        <table class="ep-totals">
          <tr><th>小計（税抜）</th><td>${yen(calc.subtotal)}</td></tr>
          ${discountRow}
          <tr><th>消費税（${calc.taxRate}%）</th><td>${yen(calc.tax)}</td></tr>
          <tr class="grand"><th>合計金額（税込）</th><td>${yen(calc.total)}</td></tr>
        </table>
      </div>

      <div class="ep-note-box">
        <div class="ep-note-title">備考・特記事項</div>${esc(state.note || '特になし')}
      </div>
    `;
    window.print();
  }

  function bindEvents() {
    $('#est-new').onclick = () => {
      if (dirty && !confirm('保存していない変更を破棄して新規作成しますか？')) return;
      state = newState();
      setDirty(false);
      fillForm();
      $('#f-customer').focus();
    };
    $('#est-save').onclick = saveEstimate;
    $('#est-delete').onclick = deleteEstimate;
    $('#est-duplicate').onclick = duplicateEstimate;
    $('#est-print').onclick = printEstimate;

    $('#est-show-cost').onchange = (e) => {
      document.body.classList.toggle('hide-cost', !e.target.checked);
    };

    $('#est-search').oninput = renderList;
    $('#est-filter-status').onchange = renderList;
    $('#est-list').onclick = (e) => {
      const btn = e.target.closest('.est-list-item[data-id]');
      if (btn) loadEstimate(Number(btn.dataset.id));
    };

    document.querySelectorAll('input[name="est-mode"]').forEach((r) => {
      r.onchange = () => {
        if (!r.checked) return;
        state.mode = r.value;
        syncModeUi();
        setDirty(true);
      };
    });

    const fieldMap = [
      ['#f-estimate-no', 'estimateNo'],
      ['#f-status', 'status'],
      ['#f-issue-date', 'issueDate'],
      ['#f-valid-until', 'validUntil'],
      ['#f-customer', 'customer'],
      ['#f-department', 'department'],
      ['#f-contact', 'contact'],
      ['#f-title', 'title'],
      ['#f-delivery', 'deliveryNote'],
      ['#f-payment', 'paymentNote'],
      ['#f-rental-term', 'rentalTerm'],
      ['#f-issuer-staff', 'issuerStaff'],
      ['#f-note', 'note'],
    ];
    for (const [sel, key] of fieldMap) {
      const el = $(sel);
      el.addEventListener('input', () => {
        state[key] = el.value;
        setDirty(true);
      });
    }
    $('#f-tax-rate').addEventListener('input', (e) => {
      state.taxRate = Number(e.target.value) || 0;
      setDirty(true);
      recalc();
    });
    $('#f-tax-rounding').addEventListener('change', (e) => {
      state.taxRounding = e.target.value;
      setDirty(true);
      recalc();
    });
    $('#f-discount').addEventListener('input', (e) => {
      state.discount = Math.max(0, Number(e.target.value) || 0);
      setDirty(true);
      recalc();
    });

    $('#est-add-item').onclick = () => { state.items.push(emptyItem('商品')); setDirty(true); renderItems(); recalc(); };
    $('#est-add-proc').onclick = () => { state.items.push(emptyItem('加工')); setDirty(true); renderItems(); recalc(); };
    $('#est-add-rental').onclick = () => { state.items.push(emptyItem('レンタル')); setDirty(true); renderItems(); recalc(); };

    const tbody = $('#est-items-body');
    tbody.addEventListener('input', (e) => {
      const tr = e.target.closest('tr[data-idx]');
      if (!tr) return;
      const idx = Number(tr.dataset.idx);
      const it = state.items[idx];
      const f = e.target.dataset.f;
      if (!it || !f) return;
      if (['qty', 'listPrice', 'rate', 'unitPrice', 'costPrice'].includes(f)) {
        it[f] = e.target.value === '' ? 0 : Number(e.target.value);
        if ((f === 'listPrice' || f === 'rate') && it.listPrice > 0 && it.rate > 0) {
          it.unitPrice = Math.round(it.listPrice * (it.rate / 100));
          const upInput = tr.querySelector('input[data-f="unitPrice"]');
          if (upInput) upInput.value = it.unitPrice;
        }
      } else {
        it[f] = e.target.value;
      }
      setDirty(true);
      recalc();
    });

    tbody.addEventListener('click', (e) => {
      const btn = e.target.closest('button[data-act]');
      if (!btn) return;
      const tr = btn.closest('tr[data-idx]');
      if (!tr) return;
      const idx = Number(tr.dataset.idx);
      const act = btn.dataset.act;
      if (act === 'del') {
        if (state.items.length <= 1) {
          state.items[0] = emptyItem('商品');
        } else {
          state.items.splice(idx, 1);
        }
      } else if (act === 'up' && idx > 0) {
        [state.items[idx - 1], state.items[idx]] = [state.items[idx], state.items[idx - 1]];
      } else if (act === 'down' && idx < state.items.length - 1) {
        [state.items[idx + 1], state.items[idx]] = [state.items[idx], state.items[idx + 1]];
      }
      setDirty(true);
      renderItems();
      recalc();
    });
  }

  async function init() {
    try {
      const me = await api('/api/me');
      currentUser = me.user || null;
    } catch (_) {
      currentUser = null;
    }
    state = newState();
    bindEvents();
    fillForm();
    await refreshList();
  }

  init();
})();
