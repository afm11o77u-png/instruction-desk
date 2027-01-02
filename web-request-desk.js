/* 指示書デスク内の WEB依頼受付（社内受付の確認） */
(() => {
  'use strict';
  const el = (s) => document.querySelector(s);
  let requests = [];
  let assignedIds = new Set();
  let loaded = false;
  let busy = false;

  function canOpen() {
    const r = currentUser?.role;
    return r === 'owner' || r === 'sales' || !!currentUser?.manage;
  }

  function itemLine(x) {
    if (x.manual) {
      const parts = [x.code, x.color, x.size, x.qty + '点', x.processing, x.note].filter(Boolean);
      return `<span class="web-req-manual">手入力</span> ${esc(x.name || '')} · ${esc(parts.join(' / '))}`;
    }
    const baseName = x.stock_name && x.stock_name !== x.name ? `${x.stock_name}（WEB表示名：${x.name}）` : x.name;
    const sizePart = x.old_size ? `旧 ${esc(x.old_size)} → ${esc(x.size || '')}` : esc(x.size || '');
    return `${esc(baseName || '')} · ${esc(x.color || '')} / ${sizePart} / ${x.qty}点${x.default_qty ? `（契約 ${x.default_qty}枚）` : ''} ${esc(x.embroidery || '')}`;
  }

  function sheetLinks(r) {
    const s = r.sheets || [];
    if (!s.length) return '';
    return `<p class="web-req-sheets">指示書作成済み（${s.map((x) => `<a href="/?open_order=${encodeURIComponent(x.orderId)}" target="_blank" rel="noopener">${esc(x.number || '編集中・番号未発行')}</a>`).join('、')}）</p>`;
  }

  function statusClass(status) {
    if (status === '受付済み') return 'ok';
    if (status === '差し戻し') return 'ng';
    if (status === '取消済み') return 'cancel';
    return 'wait';
  }

  function updateBadge() {
    const badge = el('#webrequests-badge');
    if (!badge) return;
    const pending = requests.filter((r) => r.status === '受付待ち').length;
    badge.textContent = String(pending);
    badge.hidden = !pending;
  }

  function render() {
    const list = el('#web-req-list');
    if (!list) return;
    const scope = el('#web-req-scope')?.value || 'assigned';
    const statusFilter = el('#web-req-status')?.value || '';
    const q = (el('#web-req-q')?.value || '').trim().toLowerCase();
    const unsheetedOnly = !!el('#web-req-unsheeted')?.checked;
    const rows = requests.filter((r) => {
      if (scope !== 'all' && !assignedIds.has(r.customerId)) return false;
      if (statusFilter && r.status !== statusFilter) return false;
      if (unsheetedOnly && (r.sheets || []).length > 0) return false;
      if (q) {
        const hay = [
          r.id, r.customerName, r.nodeName, r.organizationPath, r.requesterName,
          r.department, r.contract, r.requestType, r.wearer, r.notes,
          ...(r.items || []).map((x) => `${x.name || ''} ${x.stock_name || ''} ${x.code || ''}`),
        ].join(' ').toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
    const countEl = el('#web-req-count');
    if (countEl) countEl.textContent = `${rows.length}件` + (rows.length !== requests.length ? `（全${requests.length}件中）` : '');

    if (!rows.length) {
      list.innerHTML = '<div class="web-req-card">表示範囲に該当する依頼はありません。</div>';
      return;
    }

    list.innerHTML = [...rows].reverse().map((r) => {
      const returnReason = r.status === '差し戻し' && r.returnReason
        ? `<p class="web-req-return-reason">差し戻し理由：${esc(r.returnReason)}</p>`
        : '';
      const isCancelled = r.status === '取消済み';
      const actionsHtml = isCancelled
        ? '<p class="small">この依頼は取り消されています。</p>'
        : `<div class="web-req-actions">
          <button type="button" data-web-accept="${esc(r.id)}" ${busy ? 'disabled' : ''}>受付する</button>
          <button type="button" data-web-return="${esc(r.id)}" ${busy ? 'disabled' : ''}>差し戻す</button>
          <button type="button" class="primary" data-web-sheet="${esc(r.id)}">指示書を作成</button>
        </div>`;
      return `<article class="web-req-card${isCancelled ? ' is-cancelled' : ''}" data-request-id="${esc(r.id)}">
        <div class="web-req-head">
          <strong>${esc(r.id)}</strong>
          <span class="web-req-badge ${statusClass(r.status)}">${esc(r.status || '')}</span>
        </div>
        <p class="web-req-meta">${esc(r.organizationPath || [r.customerName, r.nodeName].filter(Boolean).join(' / '))} ${esc(r.requesterName || '')}<br>
          ${esc(r.contract || '')} / ${esc(r.requestType || '')}<br>
          ${esc(r.department || '')} · ${esc(r.wearer || '')} 様${r.wearerGender ? `（性別：${esc(r.wearerGender)}）` : ''} / 希望日 ${esc(r.delivery || '')}
        </p>
        <ul class="web-req-items">${(r.items || []).map((x) => `<li>${itemLine(x)}</li>`).join('')}</ul>
        ${r.returnOld ? `<p class="web-req-notes">旧品回収：${esc(r.returnOld)}</p>` : ''}
        ${r.notes ? `<p class="web-req-notes">ご連絡：${esc(r.notes)}</p>` : ''}
        ${(r.exchangeHoldWarnings || []).map((w) => `<p class="web-req-notes">${esc(w)}</p>`).join('')}
        ${returnReason}
        ${sheetLinks(r)}
        ${actionsHtml}
      </article>`;
    }).join('');
  }

  let lastPendingCount = null;
  async function fetchRequests(opts = {}) {
    if (!canOpen()) return;
    const res = await api('/api/web-request/requests');
    requests = res.requests || [];
    assignedIds = new Set(res.assignedCustomerIds || []);
    const pendingNow = requests.filter((r) => r.status === '受付待ち').length;
    if (opts.poll && lastPendingCount !== null && pendingNow > lastPendingCount) {
      const diff = pendingNow - lastPendingCount;
      if (typeof toast === 'function') toast(`新しいWEB依頼が${diff}件届きました。`);
    }
    lastPendingCount = pendingNow;
    const scopeEl = el('#web-req-scope');
    if (scopeEl && !loaded && (currentUser?.role === 'owner' || currentUser?.manage || assignedIds.size === 0)) {
      scopeEl.value = 'all';
    }
    loaded = true;
    updateBadge();
    if (view === 'web-requests') render();
  }

  async function loadWebRequestsDesk() {
    const list = el('#web-req-list');
    if (list && !loaded) list.innerHTML = '<div class="web-req-card">読み込み中…</div>';
    try {
      await fetchRequests();
    } catch (e) {
      if (list) list.innerHTML = `<div class="web-req-card">依頼を読み込めませんでした。${esc(e.message)}</div>`;
      toast(e.message || 'WEB依頼を読み込めませんでした。');
    }
  }

  function resetWebRequestsDesk() {
    requests = [];
    assignedIds = new Set();
    loaded = false;
    const badge = el('#webrequests-badge');
    if (badge) badge.hidden = true;
    const list = el('#web-req-list');
    if (list) list.innerHTML = '';
  }

  async function setStatus(id, status, reason = '') {
    if (busy) return;
    busy = true;
    render();
    try {
      await api('/api/web-request/requests', { action: 'status', id, status, reason });
      await fetchRequests();
      toast(status === '受付済み' ? '受付済みにしました。' : '差し戻しました。');
    } catch (e) {
      toast(e.message || '更新できませんでした。');
    } finally {
      busy = false;
      render();
    }
  }

  document.addEventListener('change', (e) => {
    if (e.target.id === 'web-req-scope' || e.target.id === 'web-req-status' || e.target.id === 'web-req-unsheeted') render();
  });
  document.addEventListener('input', (e) => {
    if (e.target.id === 'web-req-q') render();
  });

  // 画面を開きっぱなしでも60秒ごとに新着WEB依頼を自動確認（非表示タブ時はスキップ）
  setInterval(() => {
    if (document.hidden || busy || !canOpen()) return;
    fetchRequests({ poll: true }).catch(() => {});
  }, 60000);

  document.addEventListener('click', (e) => {
    const b = e.target.closest('button');
    if (!b) return;
    if (b.id === 'web-req-reload') {
      loadWebRequestsDesk();
      return;
    }
    if (b.dataset.webAccept) {
      setStatus(b.dataset.webAccept, '受付済み');
      return;
    }
    if (b.dataset.webReturn) {
      const card = b.closest('.web-req-card');
      let f = card && card.querySelector('.web-req-return-form');
      if (!f && card) {
        f = document.createElement('div');
        f.className = 'web-req-return-form';
        f.innerHTML = `<input type="text" maxlength="300" placeholder="差し戻し理由（必須）" aria-label="差し戻し理由"><button type="button" data-web-return-send="${esc(b.dataset.webReturn)}">差し戻す</button><button type="button" data-web-return-cancel>やめる</button>`;
        card.append(f);
      }
      f?.querySelector('input')?.focus();
      return;
    }
    if (b.dataset.webReturnCancel !== undefined) {
      b.closest('.web-req-return-form')?.remove();
      return;
    }
    if (b.dataset.webReturnSend) {
      const form = b.closest('.web-req-return-form');
      const inp = form?.querySelector('input');
      const reason = inp?.value.trim() || '';
      if (!reason) {
        inp?.focus();
        toast('差し戻しの理由を入力してください。');
        return;
      }
      setStatus(b.dataset.webReturnSend, '差し戻し', reason);
      return;
    }
    if (b.dataset.webSheet) {
      const r = requests.find((x) => x.id === b.dataset.webSheet);
      if (!r) return;
      const s = r.sheets || [];
      if (s.length && !confirm(`この依頼には指示書（${s.map((x) => x.number || '編集中').join('、')}）が作成済みです。\nもう1枚作成しますか？`)) return;
      window.open('/?web_request=' + encodeURIComponent(r.id), '_blank', 'noopener');
    }
  });

  window.loadWebRequestsDesk = loadWebRequestsDesk;
  window.refreshWebRequestBadge = () => fetchRequests().catch(() => {});
  window.resetWebRequestsDesk = resetWebRequestsDesk;
})();
