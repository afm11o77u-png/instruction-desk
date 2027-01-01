(() => {
  'use strict';
  if (!/^\/rental\/uniforms\/?$/.test(location.pathname)) return;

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

  async function api(url, body) {
    const response = await fetch(url, body
      ? { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Desk-Request': '1' }, body: JSON.stringify(body) }
      : { cache: 'no-store' });
    const result = await response.json();
    if (!response.ok) throw Error(result.error || '処理できませんでした。');
    return result;
  }

  function requestedSheetId() {
    const q = new URLSearchParams(location.search);
    const raw = q.get('size_sheet_id') || '';
    return /^\d+$/.test(raw) ? Number(raw) : null;
  }

  function mount() {
    if ($('#size-sheet-batch')) return;
    const host = document.querySelector('main');
    if (!host) return;
    const section = document.createElement('section');
    section.id = 'size-sheet-batch';
    section.innerHTML = `
      <h2>サイズ表から一括発行</h2>
      <div class="ssb-bar">
        <button type="button" id="ssb-pick-sheet">サイズ表を選ぶ</button>
        <span id="ssb-sheet-label">未選択</span>
        <button type="button" id="ssb-pick-customer">顧客を選ぶ</button>
        <span id="ssb-customer-label">顧客未選択</span>
        <button type="button" id="ssb-pick-site">拠点を選ぶ</button>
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
      <div class="table-wrap"><table>
        <thead><tr>
          <th>部署</th><th>管理番号</th><th>着用者</th><th>社員番号</th><th>制服</th><th>状態</th>
        </tr></thead>
        <tbody id="ssb-rows"></tbody>
      </table></div>
    `;
    const footer = host.querySelector('footer');
    if (footer) footer.before(section);
    else host.append(section);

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

    $('#ssb-pick-sheet').onclick = () => openPicker('sheet');
    $('#ssb-pick-customer').onclick = () => openPicker('customer');
    $('#ssb-pick-site').onclick = () => openPicker('site');
    $('#ssb-pick-close').onclick = () => pick.close();
    $('#ssb-person-close').onclick = () => person.close();
    $('#ssb-count-preset').onchange = () => {
      $('#ssb-count-custom').hidden = $('#ssb-count-preset').value !== 'custom';
      syncIssueButton();
    };
    $('#ssb-count-custom').oninput = syncIssueButton;
    $('#ssb-issue').onclick = issueNext;
  }

  function issueCount() {
    const preset = $('#ssb-count-preset')?.value || '10';
    if (preset === 'custom') return Number($('#ssb-count-custom').value || 0);
    return Number(preset);
  }

  function nextTargets(n) {
    const rows = (state.preview?.rows || []).filter((r) => !r.issued);
    return rows.slice(0, n);
  }

  function syncIssueButton() {
    const btn = $('#ssb-issue');
    if (!btn) return;
    const n = issueCount();
    btn.textContent = n > 0 ? `次の${n}人を発行` : '次のN人を発行';
    const targets = nextTargets(n);
    btn.disabled = state.busy || !state.preview?.ready || n < 1 || !targets.length || targets.some((r) => !r.canIssue);
  }

  function openPicker(kind) {
    const dlg = $('#ssb-pick-dialog');
    const title = $('#ssb-pick-title');
    const search = $('#ssb-pick-search');
    const list = $('#ssb-pick-list');
    let items = [];
    if (kind === 'sheet') {
      title.textContent = 'サイズ表を選ぶ';
      items = state.sheets.map((s) => ({
        id: s.id,
        label: `${s.title}（${s.customer || '顧客なし'} / ${s.site || '拠点なし'} / ${s.rowCount}名）`,
      }));
    } else if (kind === 'customer') {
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
      dlg.close();
      if (kind === 'sheet') {
        state.sheetId = Number(btn.dataset.id);
        state.productMaps = {};
        state.personChoices = {};
        state.customerId = null;
        state.siteId = null;
        await loadPreview();
      } else if (kind === 'customer') {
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
    dlg.showModal();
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
    const sheet = state.sheets.find((s) => s.id === state.sheetId);
    $('#ssb-sheet-label').textContent = sheet ? sheet.title : (preview?.sheet?.title || '未選択');
    const customer = (preview?.customers || []).find((c) => c.id === preview?.customerId);
    const site = (preview?.sites || []).find((s) => String(s.id) === String(preview?.siteId));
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
      const cls = row.issued ? 'ssb-issued' : (row.canIssue ? '' : 'ssb-blocked');
      return `<tr class="${cls}">
        <td>${esc(row.department)}</td>
        <td>${esc(row.managementNo)}</td>
        <td>${esc(row.name)}（${esc(wearerLabel(row))}）${pick}</td>
        <td>${esc(row.employeeCode)}</td>
        <td>${uniforms}</td>
        <td>${esc(row.status)}</td>
      </tr>`;
    }).join('') || '<tr><td colspan="6">サイズ表を選ぶと一覧が出ます。</td></tr>';
    body.querySelectorAll('button[data-person]').forEach((btn) => {
      btn.onclick = () => openPersonChoice(btn.dataset.person);
    });
    syncIssueButton();
  }

  function openPersonChoice(rowId) {
    const row = (state.preview?.rows || []).find((r) => r.rowId === rowId);
    if (!row) return;
    const dlg = $('#ssb-person-dialog');
    const list = $('#ssb-person-list');
    list.innerHTML = (row.candidates || []).map((c) =>
      `<button type="button" data-id="${c.id}">${esc(c.name)} / ${esc(c.employeeCode)} / ${esc(c.staffCode)} / ${esc(c.department)}</button>`
    ).join('') + '<button type="button" data-id="new">新規の着用者として登録</button>';
    list.onclick = async (e) => {
      const btn = e.target.closest('button[data-id]');
      if (!btn) return;
      state.personChoices[rowId] = btn.dataset.id === 'new' ? 'new' : Number(btn.dataset.id);
      dlg.close();
      await loadPreview();
    };
    dlg.showModal();
  }

  async function loadSheets() {
    const data = await api('/api/size-sheet-barcode/sheets');
    state.sheets = data.sheets || [];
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
        if (prepared) fields.push(prepared);
      }
      if (!fields.length) return;
      const layout = window.resolveLayout(customer?.barcodeLabelLayout ?? null);
      window.openBarcodeLabelPrint(layout, fields);
    } catch (_) { /* 印刷は既存発行と同様、失敗しても登録は残す */ }
  }

  async function issueNext() {
    if (state.busy) return;
    const n = issueCount();
    const targets = nextTargets(n);
    if (!targets.length) return;
    if (targets.some((r) => !r.canIssue)) {
      $('#ssb-status').textContent = '発行できない行があります。顧客・拠点・商品・着用者を確認してください。';
      return;
    }
    const sheets = targets.reduce((sum, r) => sum + (r.barcodeCount || 0), 0);
    if (!confirm(`${targets.length}人・合計${sheets}枚を発行します`)) return;
    state.busy = true;
    syncIssueButton();
    try {
      const result = await api('/api/size-sheet-barcode/issue', {
        sheet_id: state.sheetId,
        customer_id: state.customerId,
        site_id: state.siteId,
        count: n,
        product_maps: state.productMaps,
        person_choices: state.personChoices,
      });
      let msg = `${result.issuedPeople}人・${result.issuedBarcodes}枚を発行しました。`;
      if (result.failed) {
        msg += ` ${result.failed.name || ''}で停止：${result.failed.error}`;
      }
      $('#ssb-status').textContent = msg;
      await printIssued(result.units || []);
      await loadPreview();
    } catch (e) {
      $('#ssb-status').textContent = e.message;
    } finally {
      state.busy = false;
      syncIssueButton();
    }
  }

  async function boot() {
    mount();
    try {
      await loadSheets();
      const want = requestedSheetId();
      if (want) {
        state.sheetId = want;
        await loadPreview();
      } else {
        render();
      }
    } catch (e) {
      const status = $('#ssb-status');
      if (status) status.textContent = e.message;
    }
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
