(() => {
  'use strict';

  const $ = (s, root = document) => root.querySelector(s);
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  }[c]));

  const state = {
    sheets: [],
    sheetId: null,
    preview: null,
    productMaps: {},
    personChoices: {},
    customerId: null,
    siteId: null,
    busy: false,
  };

  function deskOrigin() {
    try {
      if (location.origin && location.origin !== 'null') return location.origin;
    } catch (_) { /* 無効な origin は親画面を見る */ }
    try {
      if (window.parent && window.parent !== window && parent.location.origin && parent.location.origin !== 'null') {
        return parent.location.origin;
      }
    } catch (_) { /* 親が読めないときは相対パスのまま */ }
    return '';
  }

  function apiUrl(path) {
    const origin = deskOrigin();
    if (!origin) return path;
    try {
      return new URL(path, origin).href;
    } catch (_) {
      return path;
    }
  }

  function fetchErrorMessage(err) {
    const msg = String((err && err.message) || err || '');
    if (!msg || /failed to fetch|networkerror|load failed|network request failed/i.test(msg)) {
      return 'サーバーに接続できませんでした。画面を再読み込みして、もう一度お試しください。';
    }
    return msg;
  }

  async function api(url, body) {
    let response;
    try {
      response = await fetch(apiUrl(url), body
        ? { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Desk-Request': '1' }, body: JSON.stringify(body), credentials: 'same-origin' }
        : { cache: 'no-store', credentials: 'same-origin' });
    } catch (err) {
      throw Error(fetchErrorMessage(err));
    }
    let result;
    try {
      result = await response.json();
    } catch (_) {
      throw Error('サーバーの応答を読み取れませんでした。');
    }
    if (!response.ok) {
      const err = Error(result.error || '処理できませんでした。');
      err.status = response.status;
      throw err;
    }
    return result;
  }

  function canBatchIssue() {
    const user = (typeof currentUser !== 'undefined' && currentUser) ? currentUser : window.currentUser;
    if (!user || user.must_change) return false;
    return user.role === 'owner' || user.role === 'sales' || !!user.manage;
  }

  function mount() {
    if ($('#ssb-batch-dialog')) return;
    const dlg = document.createElement('dialog');
    dlg.id = 'ssb-batch-dialog';
    dlg.innerHTML = `
      <div class="dialog-header">
        <h2>まとめて発行</h2>
        <button type="button" id="ssb-batch-close">閉じる</button>
      </div>
      <div class="ssb-body">
        <div class="ssb-bar" id="ssb-resolve-bar">
          <button type="button" id="ssb-pick-customer" hidden>顧客を選ぶ</button>
          <span id="ssb-customer-label">顧客未選択</span>
          <button type="button" id="ssb-pick-site" hidden>拠点を選ぶ</button>
          <span id="ssb-site-label">拠点未選択</span>
        </div>
        <div class="ssb-bar" id="ssb-product-maps"></div>
        <div class="ssb-bar">
          <label>何人ずつ
            <select id="ssb-count-preset">
              <option value="10">10人</option>
              <option value="20">20人</option>
              <option value="50">50人</option>
              <option value="custom">自由入力</option>
            </select>
          </label>
          <input id="ssb-count-custom" type="number" min="1" max="200" value="10" hidden>
          <button type="button" class="primary" id="ssb-issue">次のN人を発行</button>
        </div>
        <p class="ssb-status" id="ssb-status"></p>
        <div id="ssb-pending" class="ssb-pending" hidden></div>
        <div class="table-wrap"><table>
          <thead><tr>
            <th>部署</th><th>管理番号</th><th>着用者</th><th>社員番号</th><th>制服</th><th>状態</th>
          </tr></thead>
          <tbody id="ssb-rows"></tbody>
        </table></div>
      </div>
    `;
    document.body.append(dlg);

    const pick = document.createElement('dialog');
    pick.id = 'ssb-pick-dialog';
    pick.innerHTML = `<div class="dialog-header"><h2 id="ssb-pick-title">選択</h2><button type="button" id="ssb-pick-close">閉じる</button></div>
      <div class="ssb-pick-body"><input id="ssb-pick-search" type="search" placeholder="検索"><div id="ssb-pick-list"></div></div>`;
    document.body.append(pick);

    const person = document.createElement('dialog');
    person.id = 'ssb-person-dialog';
    person.innerHTML = `<div class="dialog-header"><h2>着用者を選ぶ</h2><button type="button" id="ssb-person-close">閉じる</button></div>
      <div class="ssb-pick-body"><div id="ssb-person-list"></div></div>`;
    document.body.append(person);

    const confirmDlg = document.createElement('dialog');
    confirmDlg.id = 'ssb-confirm-dialog';
    confirmDlg.innerHTML = `<div class="dialog-header"><h2>発行の確認</h2><button type="button" id="ssb-confirm-close">閉じる</button></div>
      <div class="ssb-pick-body"><div id="ssb-confirm-list"></div>
      <p id="ssb-confirm-summary"></p>
      <button type="button" class="primary" id="ssb-confirm-run">発行する</button></div>`;
    document.body.append(confirmDlg);

    $('#ssb-batch-close').onclick = () => closeDialog(dlg);
    $('#ssb-pick-customer').onclick = () => openPicker('customer');
    $('#ssb-pick-site').onclick = () => openPicker('site');
    $('#ssb-pick-close').onclick = () => closeDialog(pick);
    $('#ssb-person-close').onclick = () => closeDialog(person);
    $('#ssb-confirm-close').onclick = () => closeDialog(confirmDlg);
    $('#ssb-count-preset').onchange = () => {
      $('#ssb-count-custom').hidden = $('#ssb-count-preset').value !== 'custom';
      syncIssueButton();
    };
    $('#ssb-count-custom').oninput = syncIssueButton;
    $('#ssb-issue').onclick = issueNext;
  }

  function openDialog(dlg) {
    if (!dlg) return;
    if (typeof dlg.showModal === 'function') dlg.showModal();
    else dlg.setAttribute('open', '');
  }

  function closeDialog(dlg) {
    if (!dlg) return;
    if (dlg.open && typeof dlg.close === 'function') dlg.close();
    else dlg.removeAttribute('open');
  }

  function issueCount() {
    const preset = $('#ssb-count-preset')?.value || '10';
    if (preset === 'custom') return Number($('#ssb-count-custom').value || 0);
    return Number(preset);
  }

  function isPendingDecision(row) {
    return Boolean(row && (row.needsPersonChoice || row.duplicateWarning || row.contentChanged) && !row.canIssue);
  }

  function nextTargets(n) {
    const rows = (state.preview?.rows || []).filter((r) => !r.issued || r.contentChanged);
    const issuable = [];
    const pending = [];
    for (const row of rows) {
      if (isPendingDecision(row)) {
        pending.push(row);
        continue;
      }
      if (row.canIssue) {
        issuable.push(row);
        if (issuable.length >= n) break;
      }
    }
    return { issuable, pending };
  }

  function syncIssueButton() {
    const btn = $('#ssb-issue');
    if (!btn) return;
    const n = issueCount();
    btn.textContent = n > 0 ? `次の${n}人を発行` : '次のN人を発行';
    const targets = nextTargets(n);
    btn.disabled = state.busy || !state.preview?.ready || n < 1 || (!targets.issuable.length && !targets.pending.length);
  }

  function openPicker(kind) {
    const dlg = $('#ssb-pick-dialog');
    const title = $('#ssb-pick-title');
    const search = $('#ssb-pick-search');
    const list = $('#ssb-pick-list');
    let items = [];
    if (kind === 'customer') {
      title.textContent = '顧客を選ぶ';
      items = (state.preview?.customers || []).map((c) => ({ id: c.id, label: c.name }));
    } else if (kind === 'product') {
      title.textContent = '商品を選ぶ';
      items = (state.preview?.productChoices || []).map((p) => ({
        id: p.id,
        label: `${p.code ? p.code + ' / ' : ''}${p.name}${p.embroidery ? ' / ' + p.embroidery : ''}`,
      }));
    } else {
      title.textContent = '拠点を選ぶ';
      items = (state.preview?.sites || []).map((s) => ({ id: s.id, label: s.name }));
    }
    const render = () => {
      const term = String(search.value || '').normalize('NFKC').toLowerCase();
      const visible = items.filter((item) => !term || String(item.label).normalize('NFKC').toLowerCase().includes(term));
      list.innerHTML = visible.map((item) => `<button type="button" data-id="${esc(item.id)}">${esc(item.label)}</button>`).join('')
        || '<p>該当がありません。</p>';
    };
    search.value = '';
    search.oninput = render;
    list.onclick = async (e) => {
      const btn = e.target.closest('button[data-id]');
      if (!btn) return;
      closeDialog(dlg);
      if (kind === 'customer') {
        state.customerId = Number(btn.dataset.id);
        state.siteId = null;
        await loadPreview();
      } else if (kind === 'site') {
        state.siteId = btn.dataset.id;
        await loadPreview();
      } else if (kind === 'product') {
        state.productMaps[state.pickProduct] = Number(btn.dataset.id);
        await loadPreview();
      }
    };
    render();
    openDialog(dlg);
    search.focus();
  }

  function wearerLabel(row) {
    if (row.issued) return '発行済み';
    if (row.wearerKind === 'existing') return '既存';
    if (row.wearerKind === 'choice') return '要選択';
    return '新規';
  }

  function render() {
    const preview = state.preview;
    const customer = (preview?.customers || []).find((c) => c.id === preview?.customerId);
    const site = (preview?.sites || []).find((s) => String(s.id) === String(preview?.siteId));
    const customerResolved = Boolean(preview?.customerId);
    const siteResolved = Boolean(preview?.siteId);
    const pickCustomer = $('#ssb-pick-customer');
    const pickSite = $('#ssb-pick-site');
    if (pickCustomer) pickCustomer.hidden = customerResolved;
    if (pickSite) pickSite.hidden = siteResolved || !customerResolved;
    $('#ssb-customer-label').textContent = customer ? customer.name : '顧客未選択';
    $('#ssb-site-label').textContent = site ? site.name : '拠点未選択';

    const maps = $('#ssb-product-maps');
    maps.innerHTML = (preview?.products || []).map((p) => {
      const mark = p.resolved ? '' : ' <span class="ssb-unresolved">未解決</span>';
      return `<button type="button" data-product="${esc(p.product)}">${esc(p.product)}${mark}</button>`;
    }).join('');
    maps.querySelectorAll('button[data-product]').forEach((btn) => {
      btn.onclick = () => {
        state.pickProduct = btn.dataset.product;
        openPicker('product');
      };
    });

    const body = $('#ssb-rows');
    body.innerHTML = (preview?.rows || []).map((row) => {
      const uniforms = (row.uniforms || []).map((u) => {
        const bad = u.resolved ? '' : ' ssb-unresolved';
        return `<div class="${bad}">${esc(u.product)} ${esc(u.size)}×${esc(u.qty)}</div>`;
      }).join('') || '—';
      const pick = row.needsPersonChoice
        ? ` <button type="button" data-person="${esc(row.rowId)}">選ぶ</button>`
        : '';
      const warn = [row.skipReason, row.duplicateWarning, row.contentChanged ? '発行済みの後で内容が変わった' : '']
        .filter(Boolean).join(' / ');
      const cls = row.issued ? 'ssb-issued' : (row.canIssue ? '' : 'ssb-blocked');
      return `<tr class="${cls}">
        <td>${esc(row.department)}</td>
        <td>${esc(row.managementNo)}</td>
        <td>${esc(row.name)}（${esc(wearerLabel(row))}）${pick}</td>
        <td>${esc(row.employeeCode)}</td>
        <td>${uniforms}</td>
        <td>${esc(row.status)}${warn ? '<div class="ssb-unresolved">' + esc(warn) + '</div>' : ''}</td>
      </tr>`;
    }).join('') || '<tr><td colspan="6">対象の行がありません。</td></tr>';
    body.querySelectorAll('button[data-person]').forEach((btn) => {
      btn.onclick = () => openPersonChoice(btn.dataset.person);
    });
    const pendingBox = $('#ssb-pending');
    if (pendingBox) {
      const pending = (state.preview?.rows || []).filter(isPendingDecision);
      pendingBox.hidden = !pending.length;
      pendingBox.innerHTML = pending.length
        ? `<strong>判断待ち</strong><ul>${pending.map((row) => `<li>${esc(row.name)} ${esc(row.managementNo)}：${esc(row.skipReason || row.duplicateWarning || '発行後に内容が変わった')}</li>`).join('')}</ul>`
        : '';
    }
    syncIssueButton();
  }

  function openPersonChoice(rowId) {
    const row = (state.preview?.rows || []).find((r) => r.rowId === rowId);
    if (!row) return;
    const dlg = $('#ssb-person-dialog');
    const list = $('#ssb-person-list');
    list.innerHTML = (row.candidates || []).map((c) =>
      `<button type="button" data-id="${c.id}">${esc(c.name)} / ${esc(c.employeeCode)} / ${esc(c.staffCode)} / ${esc(c.department)} / ${esc(c.siteName || '')}</button>`
    ).join('') + '<button type="button" data-id="new">新規にする</button>';
    list.onclick = async (e) => {
      const btn = e.target.closest('button[data-id]');
      if (!btn) return;
      state.personChoices[rowId] = btn.dataset.id === 'new' ? 'new' : Number(btn.dataset.id);
      closeDialog(dlg);
      await loadPreview();
    };
    openDialog(dlg);
  }

  async function loadPreview() {
    if (!state.sheetId) {
      state.preview = null;
      render();
      return;
    }
    state.preview = await api('/api/size-sheet-barcode/preview', {
      sheet_id: state.sheetId,
      customer_id: state.customerId,
      site_id: state.siteId,
      product_maps: state.productMaps,
      person_choices: state.personChoices,
    });
    state.customerId = state.preview.customerId;
    state.siteId = state.preview.siteId;
    render();
  }

  async function printIssued(units) {
    if (!units.length || !window.prepareUnitFields || !window.openBarcodeLabelPrint || !window.resolveLayout) return;
    try {
      const catalog = await api('/api/rental/catalog');
      const customer = (catalog.customers || []).find((c) => Number(c.id) === Number(state.customerId)) || null;
      const fields = [];
      for (const item of units) {
        const found = await api('/api/rental/records?entity=units&id=' + encodeURIComponent(item.unitId));
        const unit = (found.rows || [])[0];
        if (!unit) continue;
        const prepared = window.prepareUnitFields(unit, customer, catalog);
        if (!prepared) continue;
        prepared.employee_code = unit.wearer_employee_code || unit.employee_code || prepared.employee_code || '';
        prepared.wearer_name = unit.name_label || unit.wearer_name_label || unit.wearer_name || prepared.wearer_name || '';
        const siteId = unit.wearer_site_id || null;
        const site = siteId ? (catalog.sites || []).find((s) => s.id === siteId && Number(s.customer_id) === Number(customer?.id)) : null;
        const raw = (site && Object.prototype.hasOwnProperty.call(site, 'barcode_label_layout') && site.barcode_label_layout != null)
          ? site.barcode_label_layout
          : (customer?.barcodeLabelLayout ?? null);
        fields.push({ fields: prepared, layout: raw });
      }
      if (!fields.length) return;
      const groups = new Map();
      fields.forEach((item) => {
        const key = JSON.stringify(item.layout ?? null);
        if (!groups.has(key)) groups.set(key, { layout: window.resolveLayout(item.layout), fields: [] });
        groups.get(key).fields.push(item.fields);
      });
      [...groups.values()].forEach((g) => window.openBarcodeLabelPrint(g.layout, g.fields));
    } catch (_) { /* 印刷は既存発行と同様、失敗しても登録は残す */ }
  }

  async function issueNext() {
    if (state.busy) return;
    const n = issueCount();
    const targets = nextTargets(n);
    if (!targets.issuable.length && !targets.pending.length) return;
    openConfirm(targets);
  }

  function candidateChoiceHtml(row) {
    if (!row.needsPersonChoice && !(row.candidates || []).length) return '';
    const options = (row.candidates || []).map((c) =>
      `<label><input type="radio" name="ssb-person-${esc(row.rowId)}" value="${esc(c.id)}"> 既存にする（${esc(c.name)} / ${esc(c.employeeCode)} / ${esc(c.staffCode)} / ${esc(c.department)} / ${esc(c.siteName || '')}）</label>`
    ).join('');
    return `<div class="ssb-candidates">${options}<label><input type="radio" name="ssb-person-${esc(row.rowId)}" value="new"> 新規にする</label></div>`;
  }

  function openConfirm(targets) {
    const dlg = $('#ssb-confirm-dialog');
    const list = $('#ssb-confirm-list');
    const rows = [...(targets.issuable || []), ...(targets.pending || [])];
    const issuable = targets.issuable || [];
    const issueQty = (row) => row.contentChanged ? (row.reissueBarcodeCount ?? row.barcodeCount ?? 0) : (row.barcodeCount || 0);
    const sheets = issuable.reduce((sum, r) => sum + issueQty(r), 0);
    list.innerHTML = rows.map((row) => {
      const checks = [];
      if (row.duplicateWarning) {
        checks.push(`<label><input type="checkbox" data-dup="${esc(row.rowId)}"> 発行済みの可能性を確認して発行する</label>`);
      }
      if (row.contentChanged) {
        checks.push(`<label><input type="checkbox" data-reissue="${esc(row.rowId)}"> 再発行する</label>`);
      }
      const reason = row.skipReason || row.duplicateWarning || (row.contentChanged ? '発行済みの後で内容が変わった' : '');
      return `<div class="ssb-confirm-row" data-row="${esc(row.rowId)}">
        <strong>${esc(row.name)}</strong> ${esc(row.managementNo)} ${esc(issueQty(row))}枚
        ${reason ? '<div class="ssb-unresolved">' + esc(reason) + '</div>' : ''}
        ${candidateChoiceHtml(row)}
        ${checks.join('')}
      </div>`;
    }).join('');
    $('#ssb-confirm-summary').textContent = `${issuable.length}人・合計${sheets}枚を発行します`;
    $('#ssb-confirm-run').onclick = () => runConfirmed(targets);
    openDialog(dlg);
  }

  async function runConfirmed(targets) {
    const dlg = $('#ssb-confirm-dialog');
    const rows = [...(targets.issuable || []), ...(targets.pending || [])];
    document.querySelectorAll('#ssb-confirm-list input[type=radio]:checked').forEach((el) => {
      const rowId = el.name.replace('ssb-person-', '');
      state.personChoices[rowId] = el.value === 'new' ? 'new' : Number(el.value);
    });
    const duplicateOk = [...document.querySelectorAll('#ssb-confirm-list [data-dup]:checked')].map((el) => el.dataset.dup);
    const reissue = [...document.querySelectorAll('#ssb-confirm-list [data-reissue]:checked')].map((el) => el.dataset.reissue);
    const rowIds = rows.filter((r) => {
      if ((targets.issuable || []).some((item) => item.rowId === r.rowId)) return true;
      if (r.needsPersonChoice && state.personChoices[r.rowId] != null) return true;
      if (r.duplicateWarning && duplicateOk.includes(r.rowId)) return true;
      if (r.contentChanged && reissue.includes(r.rowId)) return true;
      return false;
    }).map((r) => r.rowId);
    const fingerprints = {};
    rows.forEach((r) => { fingerprints[r.rowId] = r.fingerprint; });
    if (!rowIds.length) {
      $('#ssb-status').textContent = '発行する行がありません。判断待ちの行は選んでから発行できます。';
      return;
    }
    state.busy = true;
    syncIssueButton();
    try {
      const result = await api('/api/size-sheet-barcode/issue', {
        sheet_id: state.sheetId,
        customer_id: state.customerId,
        site_id: state.siteId,
        row_ids: rowIds,
        fingerprints,
        person_choices: state.personChoices,
        product_maps: state.productMaps,
        duplicate_ok_row_ids: duplicateOk,
        reissue_row_ids: reissue,
      });
      let msg = `${result.issuedPeople}人・${result.issuedBarcodes}枚を発行しました。`;
      if ((result.skipped || []).length) {
        msg += ' 飛ばした行：' + result.skipped.map((s) => `${s.name || s.rowId}（${s.reason}）`).join('、');
      }
      $('#ssb-status').textContent = msg;
      closeDialog(dlg);
      await printIssued(result.units || []);
      await loadPreview();
    } catch (e) {
      $('#ssb-status').textContent = fetchErrorMessage(e);
      if (e.status === 409) {
        closeDialog(dlg);
        await loadPreview();
      }
    } finally {
      state.busy = false;
      syncIssueButton();
    }
  }

  async function openSizeSheetBatchIssue(sheetId) {
    if (!canBatchIssue()) return;
    const id = Number(sheetId);
    if (!Number.isInteger(id) || id < 1) return;
    mount();
    state.sheetId = id;
    state.preview = null;
    state.productMaps = {};
    state.personChoices = {};
    state.customerId = null;
    state.siteId = null;
    state.busy = false;
    const status = $('#ssb-status');
    if (status) status.textContent = '';
    const preset = $('#ssb-count-preset');
    if (preset) preset.value = '10';
    const custom = $('#ssb-count-custom');
    if (custom) {
      custom.hidden = true;
      custom.value = '10';
    }
    openDialog($('#ssb-batch-dialog'));
    try {
      const catalog = await api('/api/rental/catalog');
      if (!catalog.canWrite) {
        if (status) status.textContent = '登録・貸与を行う権限がありません。';
        return;
      }
      await loadPreview();
    } catch (e) {
      if (status) status.textContent = fetchErrorMessage(e);
    }
  }

  window.openSizeSheetBatchIssue = openSizeSheetBatchIssue;
  window.canSizeSheetBatchIssue = canBatchIssue;
})();
