(() => {
  'use strict';

  const $ = (s) => document.querySelector(s);
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  }[c]));
  function pageModeFromLocation() {
    if (/^\/rental\/uniforms\/?$/.test(location.pathname)) return 'uniforms';
    if (/^\/rental\/wearers\/?$/.test(location.pathname)) return 'wearers';
    if (/^\/rental\/transfer-schedules\/?$/.test(location.pathname)) return 'transfer_schedules';
    if (/^\/rental\/transfers\/?$/.test(location.pathname)) return 'transfers';
    if (/^\/rental\/rental-fees\/?$/.test(location.pathname)) return 'rental_fees';
    if (/^\/rental\/data-view\/?$/.test(location.pathname)) return 'rental_fees';
    return 'overview';
  }
  let pageMode = pageModeFromLocation();
  function rentalEmbedded() {
    return new URLSearchParams(location.search).get('embed') === '1';
  }
  function withRentalEmbed(href) {
    if (!rentalEmbedded() || !href) return href;
    const url = new URL(href, location.origin);
    if (url.origin !== location.origin || !url.pathname.startsWith('/rental')) return href;
    url.searchParams.set('embed', '1');
    return url.pathname + url.search + url.hash;
  }
  function notifyDeskEmbedNav() {
    if (!rentalEmbedded() || window.parent === window) return;
    try {
      parent.postMessage({ type: 'rental-embed-nav', path: location.pathname, search: location.search }, location.origin);
    } catch (e) { /* 親へ届かなくても画面はそのまま */ }
  }
  function rentalDeskReturnUrl() {
    if (pageMode === 'uniforms') {
      const issue = new URL('/?module=info&view=barcode-issue', location.origin);
      if (cid()) issue.searchParams.set('customer_id', String(cid()));
      return issue.pathname + issue.search;
    }
    const view = pageMode === 'wearers' ? 'rental-wearers'
      : (pageMode === 'transfer_schedules' || pageMode === 'transfers') ? 'rental-transfers'
      : pageMode === 'rental_fees' ? 'rental-fees'
      : pageMode === 'delivery_view' ? 'rental-fees'
      : 'rental-home';
    const back = new URL('/', location.origin);
    back.searchParams.set('module', 'desk');
    back.searchParams.set('view', view);
    if (cid()) back.searchParams.set('customer_id', String(cid()));
    if (pageMode === 'overview' && tab) back.searchParams.set('tab', tab);
    return back.pathname + back.search;
  }
  function goCustomerContracts(url) {
    if (rentalEmbedded() && window.top && window.top !== window) {
      window.top.location.href = url;
      return;
    }
    location.href = url;
  }
  function contractLinkTarget() {
    return rentalEmbedded() ? ' target="_top"' : '';
  }

  let catalog = { customers: [], products: [], handles: [], sites: [], presets: [], canWrite: false, canImport: false };
  let legacyPreview = null;
  let legacyFile = null;
  let legacyRaw = '';
  let legacyCustomerFile = null;
  let legacyCustomerRaw = '';
  let legacyMapTarget = null;
  let legacyBusy = false;
  let deptPreview = null;
  let deptCustomerFile = null;
  let deptCustomerRaw = '';
  let deptContractFile = null;
  let deptContractRaw = '';
  let deptBusy = false;
  let deptExcluded = new Set();
  let idcodePreview = null;
  let idcodePreviewDirty = false;
  let idcodeDisplayNameEdits = {};
  let idcodeSplitSiteKeys = [];
  let idcodeFile = null;
  let idcodeRaw = '';
  let idcodeB64File = null;
  let idcodeProductFile = null;
  let idcodeProductRaw = '';
  let idcodeProductB64File = null;
  let idcodeContractFile = null;
  let idcodeContractRaw = '';
  let idcodeContractB64File = null;
  let idcodeLedgerFile = null;
  let idcodeLedgerRaw = '';
  let idcodeLedgerB64File = null;
  let idcodeBusy = false;
  let idcodeInseamOverrides = {};
  let idcodePickTarget = null;
  let idcodePickCustomerId = null;
  let wearerResetBusy = false;
  let idcodeSkippedTotal = 0;
  let idcodeSkippedTimer;
  let selectedCustomerId = null;
  let importOpen = false;
  let structureContractRef = null;
  let structureSiteId = null;
  let companySummaryCache = null;
  let summaryAlertScope = { siteId: '', categoryId: '' };
  let siteSummaryCache = { customerId: null, bySite: {} };
  let siteSummaryEpoch = 0;
  let summaryViewSeq = 0;
  let bootHomeSummary = null;
  let bootHomeSummaryCustomerId = null;
  let bootHomeSummaryPending = false;
  let contractMastersComplete = false;
  const contractMasterCustomers = new Set();
  const contractMasterWaiters = new Map();
  const LAST_CUSTOMER_KEY = 'instruction-desk.rental.last-customer-id';
  let tab = defaultTab();
  let page = 1;
  let total = 0;
  let rows = [];
  let selectedWearerId = null;
  let selectedWearer = null;
  let activeLoans = [];
  let uniformStatusTab = 'in_use';
  let unassignedUnits = [];
  let unitPool = [];
  let unassignedTimer;
  let editor = null;
  let detail = null;
  let busy = false;
  let dirty = false;
  let ticket = 0;
  let lookupTicket = 0;
  let lookupTimer;
  let searchTimer;
  let customerListTarget = null;
  let bootError = '';
  let structureCache = null;
  let structureView = 'all';
  let structureCategoryKey = null;
  let structureAllCategoryKey = null;
  const WEARER_UNASSIGNED_SITE = '__unassigned__';
  const WEARER_DEPARTMENT_ALL = 'all';
  const WEARER_DEPARTMENT_EMPTY = '__empty__';
  let wearerSiteId = '';
  let wearerSiteUnassigned = 0;
  let wearerSiteCountsLoaded = false;
  let wearerDepartment = WEARER_DEPARTMENT_ALL;
  let wearerDepartments = [];
  let wearerDepartmentUnassigned = 0;
  let wearerDepartmentTouched = false;
  let wearerListDefaultsPending = false;
  let rosterRows = [];
  let rosterProducts = [];
  let rosterStatusTab = 'in_use';
  let rosterDialogWearer = null;
  let rosterDialogLoans = [];
  let pendingReturnLoan = null;
  let pendingBatchReturnLoans = null;
  let pendingBatchReturnStatus = '';
  let rosterOpsWearerId = null;
  let leaveDialogWearer = null;
  let leaveDialogBatch = false;
  let leaveDialogWearers = [];
  let transferDialogWearer = null;
  let transferDialogBatch = false;
  let transferDialogWearers = [];
  let transferListRows = [];
  let transferProcessState = null;
  let transferProcessRows = [];
  let transferProcessPick = null;
  let transferProcessPending = [];
  let transferProcessContractIndex = 0;
  const TRANSFER_PROCESS_ALL = '__all__';
  const TRANSFER_PROCESS_NO_SITE = '__no_site__';
  const TRANSFER_PROCESS_NO_DEPARTMENT = '__no_department__';
  let unitTransferTarget = null;
  let unitTransferWearers = [];
  let unitTransferBatchMode = false;
  let unitTransferCheckMode = false;
  let unitTransferRosterCheckMode = false;
  let barcodeTransferQueue = [];
  let checkedUnitTransferQueue = [];
  let barcodeTransferWearers = [];
  let barcodeTransferWearerId = null;
  let barcodeTransferWearerLoans = [];
  let barcodeTransferWearerSiteId = '';
  let barcodeTransferWearerDepartment = '';
  let rentalFeesState = null;
  let rentalFeesMonth = '';
  let rentalFeesSiteId = '';
  let rentalFeesDepartment = 'all';
  let rentalFeesDepartments = [];
  let rentalFeesDepartmentUnassigned = 0;
  let rentalFeesKind = 'レンタル';
  let rentalFeesOpenRows = new Set();
  let deliveryViewState = null;
  let deliveryViewMonth = '';
  let deliveryViewSiteId = '';
  let deliveryViewService = 'all';
  let deliveryViewMode = 'product';
  let rentalFeeCustomersOpen = false;
  let rentalFeeCustomersState = null;
  let rentalFeeCustomersMonth = '';
  let rentalFeeCustomersOpenIds = new Set();
  let rentalInvoiceState = null;
  let rentalInvoiceScope = 'site';
  let uniformsWearerSort = { key: '', dir: '' };
  let uniformsLoanSort = { key: '', dir: '' };
  let rosterSort = { key: '', dir: '' };
  let rosterDialogSort = { key: '', dir: '' };
  const wearerViewCache = new Map();
  const tabViewCache = new Map();
  let tabViewStale = false;
  let tabViewCacheGen = 0;

  const titles = {
    contracts: '契約台帳',
    uniforms: 'バーコード発行',
    wearers_roster: '着用者一覧',
    transfer_schedules: '異動予定',
    transfers: '異動処理',
    rental_fees: '料金・請求',
    delivery_view: '料金・請求',
    wearers: '着用者台帳',
    units: '制服個体台帳',
    loans: '貸与・着用登録'
  };
  const single = { contracts: 'contract', wearers: 'wearer', units: 'unit', uniforms: 'wearer', wearers_roster: 'wearer' };
  const descriptions = {
    contracts: '顧客の契約期間と、制服ごとの貸与枚数を管理します。',
    uniforms: '着用者を選び、使っている制服の確認・貸与・バーコード発行・返却を行います。',
    wearers_roster: '着用者ごとの使用中制服をサイズ表形式で確認し、Excel出力できます。',
    transfer_schedules: 'まだ反映していない異動予定を、閲覧できる顧客分表示します。',
    transfers: '反映済みで取り消していない異動を、閲覧できる顧客分表示します。',
    rental_fees: '',
    delivery_view: ''
  };
  function isWearerWorkspace() {
    return pageMode === 'uniforms' || pageMode === 'wearers';
  }
  function isRosterPage() {
    return pageMode === 'wearers';
  }
  function isTransferPage() {
    return pageMode === 'transfer_schedules' || pageMode === 'transfers';
  }
  function isRentalFeesPage() {
    return pageMode === 'rental_fees' || pageMode === 'delivery_view';
  }
  function isDeliveryViewPage() {
    return isRentalFeesPage();
  }
  function isCustomerSidePage() {
    return isRentalFeesPage();
  }
  function monthFromLocation() {
    const raw = new URLSearchParams(location.search).get('month');
    return raw && /^\d{4}-\d{2}$/.test(raw) ? raw : '';
  }
  function feeKindFromLocation() {
    const raw = new URLSearchParams(location.search).get('kind') || new URLSearchParams(location.search).get('service_type');
    if (raw === 'リース' || raw === 'CL' || raw === 'レンタル' || raw === 'all' || raw === 'すべて') return raw === 'すべて' ? 'all' : raw;
    if (raw === 'クリーニングのみ') return 'CL';
    return '';
  }
  function deliveryServiceFromLocation() {
    const raw = new URLSearchParams(location.search).get('service_type') || new URLSearchParams(location.search).get('kind');
    if (raw === 'レンタル' || raw === 'リース' || raw === 'CL' || raw === 'all') return raw;
    return '';
  }
  function applySidePageFiltersFromLocation() {
    if (!isRentalFeesPage()) return;
    const fromUrl = monthFromLocation();
    if (fromUrl) {
      rentalFeesMonth = fromUrl;
      deliveryViewMonth = fromUrl;
    }
    const kind = feeKindFromLocation() || deliveryServiceFromLocation();
    if (kind) {
      rentalFeesKind = kind;
      deliveryViewService = kind;
    } else if (/^\/rental\/data-view\/?$/.test(location.pathname) || location.hash === '#delivery-view') {
      rentalFeesKind = 'all';
      deliveryViewService = 'all';
    } else {
      rentalFeesKind = rentalFeesKind || 'レンタル';
      deliveryViewService = rentalFeesKind;
    }
    const site = new URLSearchParams(location.search).get('site_id');
    if (site) {
      rentalFeesSiteId = site;
      deliveryViewSiteId = site;
    }
    const department = new URLSearchParams(location.search).get('department');
    if (department) rentalFeesDepartment = department;
  }
  function defaultTab() {
    if (pageMode === 'uniforms') return 'uniforms';
    if (pageMode === 'wearers') return 'wearers_roster';
    if (pageMode === 'transfer_schedules' || pageMode === 'transfers') return 'transfers';
    if (pageMode === 'rental_fees' || pageMode === 'delivery_view') return 'rental_fees';
    return 'home';
  }
  function normalizeTab(next) {
    if (pageMode === 'uniforms') return 'uniforms';
    if (pageMode === 'wearers') return 'wearers_roster';
    if (pageMode === 'transfer_schedules' || pageMode === 'transfers') return 'transfers';
    if (pageMode === 'rental_fees' || pageMode === 'delivery_view') return 'rental_fees';
    return next === 'home' ? next : defaultTab();
  }
  function ledgerEntity() {
    return tab === 'uniforms' || tab === 'wearers_roster' ? 'wearers' : tab;
  }

  function isNumericInseam(value) {
    if (typeof value === 'number') return Number.isFinite(value);
    if (typeof value !== 'string') return false;
    const text = value.trim();
    if (!text) return false;
    return Number.isFinite(Number(text));
  }
  function formatInseamCm(value) {
    if (value == null || value === '') return '';
    const text = String(value).trim();
    if (!text) return '';
    return isNumericInseam(value) || isNumericInseam(text) ? text + 'cm' : text;
  }
  function inseamSmallHtml(value) {
    const formatted = formatInseamCm(value);
    return formatted ? '<small>股下 ' + esc(formatted) + '</small>' : '';
  }
  function inseamUnderSizeHtml(value) {
    const formatted = formatInseamCm(value);
    return formatted ? '<small class="roster-inseam">' + esc(formatted) + '</small>' : '';
  }
  function qtyMarkHtml(mark) {
    if (mark === 'over') return '<span class="qty-mark qty-mark-over">多い</span>';
    if (mark === 'under') return '<span class="qty-mark qty-mark-under">少ない</span>';
    return '';
  }
  function wearerQtyMarksHtml(row) {
    return (row && row.qty_over ? qtyMarkHtml('over') : '') + (row && row.qty_under ? qtyMarkHtml('under') : '');
  }
  function rosterQtyMarkFor(row, productKey) {
    const marks = (row && row.qty_marks) || [];
    const found = marks.find((item) => String(item.key) === String(productKey || ''));
    return found ? found.mark : '';
  }
  function rosterQtyExtrasHtml(row, products) {
    const keys = new Set((products || []).map((p) => String(p.key)));
    const extras = ((row && row.qty_marks) || []).filter((item) => item && !keys.has(String(item.key)));
    if (!extras.length) return '';
    return '<span class="roster-qty-extras">' + extras.map((item) =>
      '<span class="roster-qty-extra">' + esc(item.name || '') + qtyMarkHtml(item.mark) + '</span>'
    ).join('') + '</span>';
  }

  const today = () => {
    const d = new Date();
    return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
  };
  const cid = () => selectedCustomerId;
  const selectedCustomer = () => catalog.customers.find((c) => c.id === selectedCustomerId) || null;
  const showImport = () => importOpen && !!catalog.canImport;

  function readLastCustomerId() {
    try {
      const raw = localStorage.getItem(LAST_CUSTOMER_KEY);
      return raw && /^\d+$/.test(raw) ? Number(raw) : null;
    } catch (_) {
      return null;
    }
  }
  function writeLastCustomerId(id) {
    try { localStorage.setItem(LAST_CUSTOMER_KEY, String(id)); } catch (_) { /* 保存できない環境では記憶しない */ }
  }
  function clearLastCustomerId() {
    try { localStorage.removeItem(LAST_CUSTOMER_KEY); } catch (_) { /* 消せなくても一覧は出せる */ }
  }
  const OFF_MASTER_SIZE = '__off_master__';

  function isOffMasterSize(customerProductId, size, customItemKey) {
    if (String(customItemKey || '').trim()) return false;
    const value = String(size || '').trim();
    if (!value) return Number(customerProductId) > 0;
    const h = catalog.handles.find((x) => x.id === Number(customerProductId));
    const p = catalog.products.find((x) => x.id === h?.product_id);
    if (!p) return true;
    return !(p.sizes || []).includes(value);
  }

  function sizeDisplayText(size, customerProductId, customItemKey) {
    const value = String(size || '').trim();
    if (!value && isOffMasterSize(customerProductId, size, customItemKey)) return '（未設定）';
    return size;
  }

  function sizeWithBadge(size, customerProductId, customItemKey) {
    const badge = isOffMasterSize(customerProductId, size, customItemKey)
      ? ' <span class="badge alert-badge">在庫にないサイズ</span>'
      : '';
    return esc(sizeDisplayText(size, customerProductId, customItemKey)) + badge;
  }

  function offMasterSizeFieldsHtml() {
    return `<label class="off-master-size" hidden>手入力サイズ<input name="size_custom" maxlength="40"></label>`
      + `<label class="off-master-size checklabel" hidden><input type="checkbox" name="allow_off_master_size" value="1">在庫にないサイズで登録する</label>`;
  }

  function productUsesInseam(product) {
    if (!product) return false;
    if (product.uses_inseam) return true;
    if (Array.isArray(product.inseams) && product.inseams.length) return true;
    return /ズボン|パンツ|スラックス|スカート/.test(String(product.name || ''));
  }

  function fillIssueInseamOptions(form, product, current = '') {
    const wrap = form && form.querySelector('#issue-inseam-wrap');
    const input = form && form.querySelector('[name=inseam_cm]');
    const list = form && form.querySelector('#issue-inseam-options');
    if (!wrap || !input) return;
    const values = [...(product?.inseams || [])];
    const now = String(current || '').trim();
    if (now && !values.includes(now)) values.unshift(now);
    const show = productUsesInseam(product) || !!now;
    wrap.hidden = !show;
    input.required = false;
    input.disabled = !show;
    if (!show) {
      input.value = '';
      if (list) list.innerHTML = '';
      return;
    }
    if (list) {
      list.innerHTML = values.map((value) => `<option value="${esc(value)}"></option>`).join('');
    }
    input.value = now;
  }

  function fillSizeOptions(select, product, currentSize = '') {
    if (!select) return;
    const sizes = product?.sizes || [];
    const current = String(currentSize || '').trim();
    let html = '<option value="">選択してください</option>'
      + sizes.map((s) => `<option value="${esc(s)}">${esc(s)}</option>`).join('')
      + `<option value="${OFF_MASTER_SIZE}">在庫にないサイズ（手入力）</option>`;
    if (current && !sizes.includes(current)) {
      html += `<option value="${esc(current)}">${esc(current)}</option>`;
    }
    select.innerHTML = html;
    if (current && sizes.includes(current)) select.value = current;
    else if (current) select.value = current;
    else select.value = '';
  }

  function syncOffMasterSizeFields(root) {
    const box = root || document;
    const select = box.querySelector('[name=size]');
    if (!select) return;
    const off = select.value === OFF_MASTER_SIZE;
    box.querySelectorAll('.off-master-size').forEach((el) => { el.hidden = !off; });
    const custom = box.querySelector('[name=size_custom]');
    if (custom) custom.required = off;
    const allow = box.querySelector('[name=allow_off_master_size]');
    if (!off && allow) allow.checked = false;
  }

  function resolveSizePayload(form) {
    const values = form instanceof HTMLFormElement
      ? Object.fromEntries(new FormData(form))
      : form;
    if (values.size === OFF_MASTER_SIZE) {
      return {
        size: String(values.size_custom || '').trim(),
        allow_off_master_size: values.allow_off_master_size ? 1 : 0
      };
    }
    return { size: values.size || '', allow_off_master_size: 0 };
  }

  function unitFieldsForPrint(unit) {
    const api = window;
    if (!api.prepareUnitFields) return null;
    const withName = Object.assign({}, unit, {
      contract_display_name: (unit.contract_display_name || '').trim()
    });
    const fields = api.prepareUnitFields(withName, selectedCustomer(), catalog);
    if (!fields) return null;
    const management = unit.wearer_employee_code || unit.employee_code || selectedWearer?.employee_code || fields.employee_code || '';
    const printName = unit.name_label || unit.wearer_name_label || selectedWearer?.name_label || unit.wearer_name || selectedWearer?.name || fields.wearer_name || '';
    fields.employee_code = management;
    fields.wearer_name = printName;
    return fields;
  }

  function colorLabel(value, source) {
    if (source === '契約によって異なる') return '契約によって異なる';
    if (!value) return '未設定';
    return value + (source && source !== '未設定' ? '（' + source + '）' : '');
  }

  function resolveUnitBarcodeLayout(unit) {
    const customer = selectedCustomer();
    const companyLayout = customer?.barcodeLabelLayout ?? null;
    const siteId = unit?.wearer_site_id || null;
    const site = siteId ? (catalog.sites || []).find((s) => s.id === siteId && s.customer_id === customer?.id) : null;
    if (site && Object.prototype.hasOwnProperty.call(site, 'barcode_label_layout') && site.barcode_label_layout != null) {
      return site.barcode_label_layout;
    }
    return companyLayout;
  }

  function printUnitLabels(units) {
    const api = window;
    if (!api.openBarcodeLabelPrint || !api.resolveLayout || !api.prepareUnitFields) {
      alert('ラベル印刷の準備ができていません。再読み込みしてください。');
      return;
    }
    const groups = new Map();
    (units || []).forEach((u) => {
      const fields = unitFieldsForPrint(u);
      if (!fields) return;
      const raw = resolveUnitBarcodeLayout(u);
      const key = JSON.stringify(raw ?? null);
      if (!groups.has(key)) groups.set(key, { layout: api.resolveLayout(raw), fields: [] });
      groups.get(key).fields.push(fields);
    });
    [...groups.values()].forEach((g) => api.openBarcodeLabelPrint(g.layout, g.fields));
  }

  function selectedUnitsFromChecks() {
    const ids = new Set([...document.querySelectorAll('[data-unit-check]:checked')].map((el) => Number(el.value)));
    const byId = new Map(unitPool.map((r) => [r.id, r]));
    return [...ids].map((id) => byId.get(id)).filter(Boolean);
  }

  function syncUnitsPrintBar() {
    const bar = $('#units-print-bar');
    if (!bar) return;
    const show = tab === 'uniforms' && !!selectedCustomerId;
    const n = document.querySelectorAll('[data-unit-check]:checked').length;
    const printBtn = $('#print-labels');
    const hint = $('#print-labels-hint');
    const showPrint = show && n >= 2;
    if (printBtn) printBtn.hidden = !showPrint;
    if (hint) {
      hint.hidden = !showPrint;
      hint.textContent = showPrint ? (n + ' 件選択中') : '';
    }
    bar.hidden = !showPrint;
  }

  function syncUniformsChrome() {
    const panel = $('#uniforms-panel');
    const unassigned = $('#unassigned-panel');
    const show = tab === 'uniforms' && !!selectedCustomerId;
    if (panel) panel.hidden = !show;
    if (unassigned) unassigned.hidden = true;
    syncBarcodeTransferPanel();
    const reg = $('#register-unassigned');
    if (reg) reg.hidden = !show || !catalog.canWrite;
    syncIssueNewButton();
    syncIdcodeSkippedButton();
  }

  function syncIssueNewButton() {
    const btn = $('#issue-new-toggle');
    if (!btn) return;
    const show = tab === 'uniforms' && !!selectedCustomerId && !!selectedWearer && !!catalog.canWrite;
    btn.hidden = !show;
    if (!show) return;
    btn.disabled = false;
    btn.title = '選択中の着用者へ新しい制服を発行します';
  }

  function syncIdcodeSkippedButton() {
    const btn = $('#idcode-skipped-open');
    if (!btn) return;
    const show = tab === 'uniforms' && idcodeSkippedTotal > 0;
    btn.hidden = !show;
    btn.textContent = '旧データ未取込（' + idcodeSkippedTotal + '件）';
  }

  let idcodeSkippedDialogRows = [];
  let idcodeSkippedDialogCustomers = [];

  function idcodeSkippedCustomerName(customerId) {
    const found = (catalog.customers || []).find((item) => Number(item.id) === Number(customerId));
    return (found && found.name) || ('顧客 #' + customerId);
  }

  function fillIdcodeSkippedCustomerFilter(customers) {
    const select = $('#idcode-skipped-customer');
    if (!select) return;
    const current = select.value;
    const options = ['<option value="">すべて</option>'].concat((customers || []).map((item) => (
      '<option value="' + esc(item.customer_id) + '">' + esc(item.customer_name || idcodeSkippedCustomerName(item.customer_id)) + '（' + Number(item.count || 0) + '件）</option>'
    )));
    select.innerHTML = options.join('');
    if ([...select.options].some((opt) => opt.value === current)) select.value = current;
    else select.value = '';
  }

  function renderIdcodeSkippedRows(rows) {
    const body = $('#idcode-skipped-rows');
    if (!body) return;
    const filterId = Number($('#idcode-skipped-customer')?.value || 0);
    const preferId = Number(selectedCustomerId || 0);
    const grouped = new Map();
    (rows || []).forEach((row) => {
      const cid = Number(row.customer_id || 0);
      if (filterId && cid !== filterId) return;
      if (!grouped.has(cid)) grouped.set(cid, []);
      grouped.get(cid).push(row);
    });
    const order = [...grouped.keys()].sort((a, b) => {
      if (preferId && a === preferId && b !== preferId) return -1;
      if (preferId && b === preferId && a !== preferId) return 1;
      return String(idcodeSkippedCustomerName(a)).localeCompare(String(idcodeSkippedCustomerName(b)), 'ja');
    });
    const html = [];
    order.forEach((cid) => {
      const list = grouped.get(cid) || [];
      html.push('<tr class="idcode-skipped-group"><td colspan="8">' + esc(idcodeSkippedCustomerName(cid)) + '（' + list.length + '件）</td></tr>');
      list.forEach((r) => {
        html.push(`<tr>
          <td>${esc(r.wearer_name || '')}${r.employee_code ? '<small>' + esc(r.employee_code) + '</small>' : ''}</td>
          <td>${esc(r.site_name || '')}</td>
          <td>${esc(r.service_label || '')}</td>
          <td>${esc(r.barcode || '')}</td>
          <td>${esc(r.old_product_code || '')}</td>
          <td>${esc(r.old_product_name || '')}</td>
          <td>${esc(r.old_size || '')}</td>
          <td>${esc(r.imported_at || '')}</td>
        </tr>`);
      });
    });
    body.innerHTML = html.length
      ? html.join('')
      : '<tr><td colspan="8" class="empty">該当する記録はありません。</td></tr>';
  }

  async function loadIdcodeSkipped(query = '', expectedTicket = null) {
    const params = new URLSearchParams({ entity: 'idcode_skipped' });
    if (query) params.set('q', query);
    const result = await api('/api/rental/records?' + params);
    if (expectedTicket != null && expectedTicket !== ticket) return result;
    if (!query) idcodeSkippedTotal = Number(result.total || 0);
    syncIdcodeSkippedButton();
    return result;
  }

  async function loadIdcodeSkippedDialog(query = '') {
    const params = new URLSearchParams({ entity: 'idcode_skipped' });
    if (query) params.set('q', query);
    const result = await api('/api/rental/records?' + params);
    idcodeSkippedDialogRows = result.rows || [];
    idcodeSkippedDialogCustomers = result.customers || [];
    fillIdcodeSkippedCustomerFilter(idcodeSkippedDialogCustomers);
    renderIdcodeSkippedRows(idcodeSkippedDialogRows);
    return result;
  }

  async function openIdcodeSkippedDialog() {
    const dlg = $('#idcode-skipped-dialog');
    if (!dlg) return;
    const search = $('#idcode-skipped-search');
    if (search) search.value = '';
    const filter = $('#idcode-skipped-customer');
    if (filter) filter.value = '';
    await loadIdcodeSkipped('');
    await loadIdcodeSkippedDialog('');
    if (!dlg.open) dlg.showModal();
  }


  function options(items, valueKey = 'id', labelKey = 'name') {
    return items.map((x) => `<option value="${esc(x[valueKey])}">${esc(x[labelKey])}</option>`).join('');
  }
  function customerName(id) {
    return catalog.customers.find((x) => x.id === id)?.name || '顧客 #' + id;
  }
  function tradeLabel() {
    return '';
  }
  function hasStockProduct(hid, pid) {
    return Number(hid) > 0 || Number(pid) > 0;
  }
  function lookupDisplayMap(maps, hid, customerId) {
    if (!maps || !hid) return '';
    const handle = catalog.handles.find((x) => Number(x.id) === Number(hid));
    const cid = customerId || handle?.customer_id;
    if (window.lookupCustomerProductDisplay) {
      return window.lookupCustomerProductDisplay({ customerProductDisplay: maps }, cid, hid);
    }
    if (cid != null && cid !== '') {
      const bucket = maps[String(cid)] || maps[cid];
      if (bucket && typeof bucket === 'object') {
        const nested = bucket[String(hid)] || bucket[hid] || '';
        if (String(nested).trim()) return String(nested).trim();
      }
    }
    const flat = maps[String(hid)] || maps[hid] || '';
    return typeof flat === 'string' ? flat.trim() : '';
  }
  function sharedProductDisplayName(hid, customerId) {
    return lookupDisplayMap(catalog.customerProductDisplay, hid, customerId);
  }
  function fallbackProductDisplayName(hid, customerId) {
    return lookupDisplayMap(catalog.customerProductDisplayFallback, hid, customerId);
  }
  function resolveProductName(hid, pid, contractDisplayName, customItemName) {
    const custom = String(customItemName || '').trim();
    const named = String(contractDisplayName || '').trim();
    if (!hasStockProduct(hid, pid) && (custom || named)) return custom || named;
    const h = catalog.handles.find((x) => x.id === hid);
    const p = catalog.products.find((x) => x.id === (pid || h?.product_id));
    const web = (catalog.productDisplay && p && catalog.productDisplay[String(p.id)]?.display_name) || '';
    const stock = p?.name || '';
    const shared = sharedProductDisplayName(hid, h?.customer_id);
    const fallback = named || fallbackProductDisplayName(hid, h?.customer_id);
    if (window.resolveCustomerProductName) {
      return window.resolveCustomerProductName(fallback, web, stock, shared) || custom;
    }
    return shared || fallback || web.trim() || stock || custom;
  }
  function productLabel(hid, pid, contractDisplayName, customItemName) {
    const h = catalog.handles.find((x) => x.id === hid);
    const p = catalog.products.find((x) => x.id === (pid || h?.product_id));
    const name = resolveProductName(hid, pid, contractDisplayName, customItemName);
    if (p && hasStockProduct(hid, pid)) {
      return `${p.code} / ${name} / ${p.color || '色指定なし'} / ${h?.embroidery || '加工なし'}`;
    }
    if (!hasStockProduct(hid, pid) && name) return name;
    return '商品 #' + (pid || h?.product_id || '未確認');
  }
  function uniformListProductName(hid, pid, contractDisplayName, customItemName) {
    const name = String(resolveProductName(hid, pid, contractDisplayName, customItemName) || '').trim();
    if (name) return name;
    return '商品 #' + (pid || '未確認');
  }
  function notice(message) {
    $('#notice').textContent = message;
    $('#notice').hidden = false;
    setTimeout(() => { $('#notice').hidden = true; }, 4500);
  }
  function error(e) {
    $('#error').hidden = false;
    $('#error').textContent = e.message || String(e);
  }
  function clearError() {
    if (bootError) return;
    $('#error').hidden = true;
    $('#error').textContent = '';
  }
  function showBootError(message) {
    bootError = message || '';
    if (!bootError) {
      clearError();
      return;
    }
    $('#error').hidden = false;
    $('#error').textContent = bootError;
  }

  async function api(url, body) {
    if (body) clearTabViewCache();
    try {
      const response = await fetch(url, body
        ? { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Desk-Request': '1' }, body: JSON.stringify(body) }
        : { cache: 'no-store' });
      const result = await response.json();
      if (!response.ok) throw Error(result.error || '処理できませんでした。');
      if (body) clearTabViewCache();
      return result;
    } catch (error) {
      if (body) clearTabViewCache();
      throw error;
    }
  }
  async function records(entity, extra = {}) {
    const q = new URLSearchParams({ entity, ...(cid() ? { customer_id: cid() } : {}), ...extra });
    return api('/api/rental/records?' + q);
  }
  function wearerCacheKey(wearerId) {
    return String(cid() || '') + ':' + String(wearerId);
  }
  function clearWearerViewCache() {
    wearerViewCache.clear();
  }
  function cloneTabView(value) {
    if (typeof structuredClone === 'function') return structuredClone(value);
    return JSON.parse(JSON.stringify(value));
  }
  function clearTabViewCache() {
    tabViewCache.clear();
    tabViewCacheGen += 1;
    if (isRentalFeesPage() && (tabViewStale || rentalInvoiceState)) {
      tabViewStale = true;
    }
    syncInvoiceActionLock();
  }
  function tabViewCacheKey() {
    const customer = String(selectedCustomerId || '');
    if (!customer && !isTransferPage()) return '';
    if (isTransferPage()) return ['transfer', customer, pageMode].join('\t');
    if (isRentalFeesPage()) {
      return ['fees', customer, rentalFeesMonth || '', rentalFeesSiteId || '', rentalFeesDepartment || 'all', rentalFeesKind || '', rentalInvoiceScope || 'site', deliveryViewMode || 'product'].join('\t');
    }
    if (tab === 'wearers_roster') {
      return ['roster', customer, ($('#search') && $('#search').value) || '', ($('#status') && $('#status').value) || '', wearerListSiteId(), wearerListDepartment()].join('\t');
    }
    if (tab === 'home') {
      return ['home', customer, structureView || 'all', structureCategoryKey || '', structureAllCategoryKey || '', structureSiteId || ''].join('\t');
    }
    return '';
  }
  function syncInvoiceActionLock() {
    const locked = !!tabViewStale;
    const confirmBtn = $('#rental-invoice-confirm');
    const cancelBtn = $('#rental-invoice-cancel');
    if (confirmBtn) confirmBtn.disabled = locked;
    if (cancelBtn) cancelBtn.disabled = locked;
    document.querySelectorAll('[data-rental-invoice-confirm-site], [data-rental-invoice-cancel-site]').forEach((btn) => {
      btn.disabled = locked;
    });
  }
  function rememberTabView(key, gen) {
    if (!key) return;
    if (gen != null && gen !== tabViewCacheGen) return;
    if (isTransferPage()) {
      tabViewCache.set(key, cloneTabView({
        kind: 'transfer',
        transferListRows,
        transferProcessState,
      }));
      return;
    }
    if (isRentalFeesPage()) {
      tabViewCache.set(key, cloneTabView({
        kind: 'fees',
        rentalFeesState,
        rentalFeesMonth,
        rentalFeesSiteId,
        rentalFeesDepartment,
        rentalFeesDepartments,
        rentalFeesDepartmentUnassigned,
        rentalFeesKind,
        deliveryViewState,
        deliveryViewMonth,
        deliveryViewSiteId,
        deliveryViewService,
        rentalInvoiceState,
        rentalInvoiceScope,
      }));
      return;
    }
    if (tab === 'wearers_roster') {
      tabViewCache.set(key, cloneTabView({
        kind: 'roster',
        rosterRows,
        rosterProducts,
        total: Number(($('#result-count') && $('#result-count').textContent || '').replace(/[^\d]/g, '')) || rosterRows.length,
        wearerSiteUnassigned,
        wearerSiteCountsLoaded,
        wearerDepartments,
        wearerDepartmentUnassigned,
      }));
      return;
    }
    if (tab === 'home') {
      tabViewCache.set(key, cloneTabView({
        kind: 'home',
        companySummaryCache,
        structureCache,
        siteSummaryCache,
        structureSiteId,
      }));
    }
  }
  function restoreTabView(cached) {
    if (!cached) return false;
    if (cached.kind === 'transfer' && isTransferPage()) {
      transferListRows = cached.transferListRows || [];
      transferProcessState = cached.transferProcessState || null;
      const kind = pageMode === 'transfers' ? 'applied' : 'scheduled';
      const title = $('#transfer-list-title');
      const lead = $('#transfer-list-lead');
      if (title) title.textContent = kind === 'applied' ? '異動一覧' : '異動予定';
      if (lead) lead.textContent = descriptions[kind === 'applied' ? 'transfers' : 'transfer_schedules'];
      syncTransferKindTabs();
      renderTransferList();
      syncTransferProcessChrome();
      if (selectedCustomerId) renderTransferProcess();
      return true;
    }
    if (cached.kind === 'fees' && isRentalFeesPage()) {
      rentalFeesState = cached.rentalFeesState || null;
      rentalFeesMonth = cached.rentalFeesMonth || rentalFeesMonth;
      rentalFeesSiteId = cached.rentalFeesSiteId || rentalFeesSiteId;
      rentalFeesDepartment = cached.rentalFeesDepartment || rentalFeesDepartment;
      rentalFeesDepartments = cached.rentalFeesDepartments || [];
      rentalFeesDepartmentUnassigned = cached.rentalFeesDepartmentUnassigned || 0;
      rentalFeesKind = cached.rentalFeesKind || rentalFeesKind;
      deliveryViewState = cached.deliveryViewState || null;
      deliveryViewMonth = cached.deliveryViewMonth || deliveryViewMonth;
      deliveryViewSiteId = cached.deliveryViewSiteId || deliveryViewSiteId;
      deliveryViewService = cached.deliveryViewService || deliveryViewService;
      rentalInvoiceState = cached.rentalInvoiceState || null;
      rentalInvoiceScope = cached.rentalInvoiceScope || rentalInvoiceScope;
      syncRentalFeesKindButtons();
      syncRentalFeesSitePicker();
      renderRentalFees();
      renderDeliveryView();
      renderRentalInvoice();
      return true;
    }
    if (cached.kind === 'roster' && tab === 'wearers_roster') {
      rosterRows = cached.rosterRows || [];
      rosterProducts = cached.rosterProducts || [];
      wearerSiteUnassigned = cached.wearerSiteUnassigned || 0;
      wearerSiteCountsLoaded = !!cached.wearerSiteCountsLoaded;
      wearerDepartments = cached.wearerDepartments || [];
      wearerDepartmentUnassigned = cached.wearerDepartmentUnassigned || 0;
      syncWearerSitePicker();
      syncWearerDepartmentPicker();
      renderWearerRoster();
      if ($('#result-count')) $('#result-count').textContent = Number(cached.total || rosterRows.length).toLocaleString() + '件';
      return true;
    }
    if (cached.kind === 'home' && tab === 'home') {
      companySummaryCache = cached.companySummaryCache || companySummaryCache;
      if (cached.structureCache) structureCache = cached.structureCache;
      if (cached.siteSummaryCache) siteSummaryCache = cached.siteSummaryCache;
      if (cached.structureSiteId) structureSiteId = cached.structureSiteId;
      paintCachedStructure();
      if (structureSiteId && cachedSiteSummary(structureSiteId)) {
        const site = cachedSiteSummary(structureSiteId);
        renderSummary($('#summary'), site, { siteName: structureSiteName(structureSiteId) || site.site_name || '', siteId: structureSiteId });
        bindSummaryAlertCards();
      } else if (companySummaryCache) {
        renderSummary($('#summary'), companySummaryCache);
        bindSummaryAlertCards();
      }
      return true;
    }
    return false;
  }
  function cachedWearerView(wearerId) {
    return wearerViewCache.get(wearerCacheKey(wearerId)) || null;
  }
  function listedUniformsWearer(wearerId) {
    return rows.find((r) => Number(r.id) === Number(wearerId)) || null;
  }
  function listedRosterWearer(wearerId) {
    return rosterRows.find((r) => Number(r.id) === Number(wearerId)) || null;
  }
  function wearerHasPanelInfo(wearer) {
    return !!(wearer && wearer.id && wearer.name);
  }
  function wearerHasFullDetail(wearer) {
    return !!(wearer && wearer.id && Object.prototype.hasOwnProperty.call(wearer, 'size_notes')
      && Object.prototype.hasOwnProperty.call(wearer, 'effective_barcode_color'));
  }
  async function fetchWearerLoans(wearerId) {
    const loans = await records('loans', { wearer_id: wearerId, page: 1 });
    return loans.rows || [];
  }
  async function loadWearerView(wearerId) {
    const key = wearerCacheKey(wearerId);
    const cached = wearerViewCache.get(key);
    if (cached) return cached;
    if (isRosterPage()) {
      const listed = listedRosterWearer(wearerId);
      if (wearerHasPanelInfo(listed)) {
        const view = { wearer: listed, loans: await fetchWearerLoans(wearerId), complete: wearerHasFullDetail(listed) };
        wearerViewCache.set(key, view);
        return view;
      }
    } else {
      const listed = listedUniformsWearer(wearerId);
      if (wearerHasPanelInfo(listed)) {
        const view = { wearer: listed, loans: await fetchWearerLoans(wearerId), complete: wearerHasFullDetail(listed) };
        wearerViewCache.set(key, view);
        return view;
      }
    }
    const [detail, loans] = await Promise.all([
      records('wearers', { id: wearerId }),
      records('loans', { wearer_id: wearerId, page: 1 }),
    ]);
    const wearer = detail.rows[0] || null;
    if (!wearer) return { wearer: null, loans: [], complete: false };
    const view = { wearer, loans: loans.rows || [], complete: true };
    wearerViewCache.set(key, view);
    return view;
  }
  function showUniformsLoansLoading() {
    const title = $('#uniforms-wearer-title');
    const meta = $('#uniforms-wearer-meta');
    const actions = $('#uniforms-wearer-actions');
    const active = $('#uniforms-active');
    const tabs = $('#uniforms-status-tabs');
    const issue = $('#uniforms-issue');
    if (title) title.textContent = '読み込み中...';
    if (meta) meta.textContent = '';
    if (actions) actions.innerHTML = '';
    if (tabs) tabs.hidden = true;
    if (active) active.innerHTML = '<p class="empty muted">読み込み中...</p>';
    if (issue) { issue.hidden = true; issue.innerHTML = ''; }
    closeIssueNewDialog();
  }
  function normalize(s) {
    return String(s).normalize('NFKC').toLocaleLowerCase().replace(/\s+/g, ' ').trim();
  }

  function uniformsEmbed() {
    return new URLSearchParams(location.search).get('embed') === '1';
  }

  function syncUrl(mode = 'replace') {
    const url = new URL(
      pageMode === 'uniforms' ? '/rental/uniforms'
        : pageMode === 'wearers' ? '/rental/wearers'
        : pageMode === 'transfer_schedules' ? '/rental/transfer-schedules'
        : pageMode === 'transfers' ? '/rental/transfers'
        : (pageMode === 'rental_fees' || pageMode === 'delivery_view') ? '/rental/rental-fees'
        : '/rental',
      location.origin
    );
    if (rentalEmbedded()) url.searchParams.set('embed', '1');
    if (selectedCustomerId) {
      url.searchParams.set('customer_id', String(selectedCustomerId));
    }
    if (selectedCustomerId && !isTransferPage()) {
      if (!isWearerWorkspace() && !isCustomerSidePage()) url.searchParams.set('tab', tab);
      if (isRentalFeesPage() && rentalFeesMonth) url.searchParams.set('month', rentalFeesMonth);
      if (isRentalFeesPage() && rentalFeesKind && rentalFeesKind !== 'レンタル') url.searchParams.set('kind', rentalFeesKind);
      if (isRentalFeesPage() && rentalFeesKind && rentalFeesKind !== 'all' && rentalFeesKind !== 'レンタル') {
        url.searchParams.set('service_type', rentalFeesKind);
      }
      if (isRentalFeesPage() && rentalFeesSiteId) url.searchParams.set('site_id', rentalFeesSiteId);
      if (isRentalFeesPage() && rentalFeesDepartment && rentalFeesDepartment !== 'all') url.searchParams.set('department', rentalFeesDepartment);
    }
    const hash = showImport() ? '#legacy-import' : (isRentalFeesPage() && location.hash === '#delivery-view' ? '#delivery-view' : '');
    const next = url.pathname + url.search + hash;
    const current = location.pathname + location.search + location.hash;
    if (next === current) return;
    const embedded = rentalEmbedded();
    const hist = window.DeskHistory;
    const restoring = !!(hist && hist.isRestoring && hist.isRestoring());
    if (embedded || restoring || mode !== 'push') history.replaceState({ rental: true }, '', next);
    else history.pushState({ rental: true }, '', next);
    notifyDeskEmbedNav();
  }

  function locationIntent() {
    const q = new URLSearchParams(location.search);
    const raw = q.get('customer_id');
    const customerId = raw && /^\d+$/.test(raw) ? Number(raw) : null;
    const importing = location.hash === '#legacy-import';
    if (pageMode === 'uniforms') return { customerId, tab: 'uniforms', importing };
    if (pageMode === 'wearers') return { customerId, tab: 'wearers_roster', importing };
    if (pageMode === 'transfer_schedules' || pageMode === 'transfers') return { customerId, tab: 'transfers', importing: false };
    if (pageMode === 'rental_fees' || pageMode === 'delivery_view') return { customerId, tab: 'rental_fees', importing };
    return { customerId, tab: normalizeTab(q.get('tab') || defaultTab()), importing };
  }

  function findContractEntry(ref) {
    if (!ref) return null;
    for (const list of [catalog.common_contracts, catalog.contract_masters]) {
      const entry = (list || []).find((x) => x.ref === ref || x.source_ref === ref);
      if (entry) return entry;
    }
    return null;
  }

  function sharedContractUrl(ref = null) {
    const u = new URL('/customer-contracts', location.origin);
    u.searchParams.set('page', 'settings');
    const entry = findContractEntry(ref);
    if (entry) {
      u.searchParams.set('customer_id', entry.customer_id);
      u.searchParams.set('department_id', entry.department_id);
      u.searchParams.set('contract_key', entry.contract_key);
      if (entry.node_id) u.searchParams.set('node_id', entry.node_id);
    } else if (cid()) {
      u.searchParams.set('customer_id', cid());
    }
    u.searchParams.set('return_to', rentalDeskReturnUrl());
    return u.pathname + u.search;
  }

  function organizationUrl() {
    const u = new URL('/customer-contracts', location.origin);
    u.searchParams.set('page', 'organization');
    if (cid()) u.searchParams.set('customer_id', cid());
    u.searchParams.set('return_to', rentalDeskReturnUrl());
    return u.pathname + u.search;
  }

  function structureDirectName(root) {
    return String(root?.direct_group_name || '').trim() || '直下';
  }

  function structureCategories(nodes) {
    const list = Array.isArray(nodes) ? nodes : [];
    const root = list.find((n) => n.kind === 'company');
    const regions = list.filter((n) => n.kind === 'region');
    const directSites = root ? list.filter((n) => n.parent_id === root.id && n.kind === 'site') : [];
    const cats = [];
    if (root && directSites.length) {
      cats.push({ key: '__direct__', name: structureDirectName(root) });
    }
    regions.forEach((region) => {
      cats.push({ key: String(region.id), name: region.name || '' });
    });
    return cats;
  }

  function structureEntriesForCustomer(customerId) {
    return (catalog.common_contracts || []).filter((entry) =>
      Number(entry.customer_id) === Number(customerId) && entry.contract && entry.contract.active !== false
    );
  }

  function emptyPlacedStructure() {
    return { refs: new Set(), companyKeys: new Set(), nodeKeys: new Set() };
  }

  function placedStructureRefs(nodes) {
    const list = Array.isArray(nodes) ? nodes : [];
    const sites = list.filter((n) => n.kind === 'site');
    if (!sites.length) return emptyPlacedStructure();
    const root = list.find((n) => n.kind === 'company');
    const regions = list.filter((n) => n.kind === 'region');
    const childSites = (parentId) => list.filter((n) => n.parent_id === parentId && n.kind === 'site');
    const entries = structureEntriesForCustomer(selectedCustomerId);
    const forNode = (nodeId) => entries.filter((entry) => String(entry.node_id || '') === String(nodeId || ''));
    const placed = emptyPlacedStructure();
    const add = (group) => {
      group.forEach((entry) => {
        if (!entry?.contract?.name) return;
        if (entry.ref) placed.refs.add(entry.ref);
        placed.companyKeys.add(`${entry.department_id}|${entry.contract_key}`);
        placed.nodeKeys.add(`${entry.node_id}|${entry.department_id}|${entry.contract_key}`);
      });
    };
    add(forNode(''));
    (root ? childSites(root.id) : []).forEach((site) => add(forNode(site.id)));
    regions.forEach((region) => {
      add(forNode(region.id));
      childSites(region.id).forEach((site) => add(forNode(site.id)));
    });
    return placed;
  }

  function appliesLine(applies) {
    const list = Array.isArray(applies) ? applies : [];
    if (!list.length) return '未割当';
    const names = list.map((item) => String(item?.name || '').trim()).filter(Boolean);
    if (list.length === 1) return names[0] || '1拠点';
    return list.length + '拠点' + (names.length ? '（' + names.join('、') + '）' : '');
  }

  function contractMasterForRef(ref) {
    if (!ref || !selectedCustomerId) return null;
    const masters = catalog.contract_masters || [];
    const sameCustomer = (row) => Number(row.customer_id) === Number(selectedCustomerId);
    const exact = masters.find((row) => sameCustomer(row) && (row.ref === ref || row.source_ref === ref));
    if (exact) return exact;
    const entry = (catalog.common_contracts || []).find((row) =>
      sameCustomer(row) && (row.ref === ref || row.source_ref === ref)
    );
    if (!entry || entry.department_id == null || entry.department_id === '' || entry.contract_key == null || entry.contract_key === '') {
      return null;
    }
    return masters.find((row) =>
      sameCustomer(row)
      && row.origin === 'company'
      && String(row.department_id) === String(entry.department_id)
      && String(row.contract_key) === String(entry.contract_key)
    ) || null;
  }

  function structureDepsHtml(entries) {
    if (!entries.length) return '';
    const byDep = new Map();
    entries.forEach((entry) => {
      const key = String(entry.department_id || entry.department || '');
      if (!byDep.has(key)) byDep.set(key, { name: entry.department || '', contracts: [] });
      byDep.get(key).contracts.push(entry);
    });
    return `<ul class="rental-structure-deps">${[...byDep.values()].map((dep) => {
      const contracts = dep.contracts.filter((entry) => entry.contract?.name);
      if (!contracts.length) return '';
      const names = contracts.map((entry) => entry.contract.name);
      const title = `${dep.name}：${names.join('・')}`;
      return `<li class="rental-structure-dep" title="${esc(title)}">`
        + `<strong class="rental-structure-dep-name">${esc(dep.name)}</strong>`
        + contracts.map((entry) => {
          const selected = structureContractRef === entry.ref ? ' is-selected' : '';
          return `<span class="rental-structure-dep-contract${selected}" data-structure-ref="${esc(entry.ref)}" role="button" tabindex="0">${esc(entry.contract.name)}</span>`;
        }).join('')
        + `</li>`;
    }).join('')}</ul>`;
  }

  function contractActive(contract, row) {
    const value = contract && Object.prototype.hasOwnProperty.call(contract, 'active')
      ? contract.active
      : row?.active;
    return value !== false && value !== 0 && value !== '0';
  }

  function contractPeriodText(start, end) {
    const begin = !start || start === '0001-01-01' ? '開始日未設定' : start;
    return begin + ' 〜 ' + (end || '終了日未定');
  }

  function uniformIds(uniform) {
    const hid = Number(uniform?.customer_product_id) || 0;
    let pid = Number(uniform?.product_id) || 0;
    const h = hid ? catalog.handles.find((x) => x.id === hid) : null;
    if (!pid && h) pid = Number(h.product_id) || 0;
    const p = pid ? catalog.products.find((x) => x.id === pid) : null;
    return { hid, pid, h, p };
  }

  function productPhotoUrl(productId) {
    if (!productId) return '';
    const map = catalog.productDisplay || {};
    const pd = map[String(productId)] || map[productId] || {};
    if (!pd.photo_version) return '';
    return '/api/web-request/product-photo/' + productId + '?v=' + pd.photo_version;
  }

  function uniformQtyLabel(contract, uniform) {
    const service = contract?.service_type || '';
    if (service === 'CL' || service === 'クリーニングのみ') return '受注時に指定';
    const qty = uniform?.default_qty;
    if (qty == null || qty === '') return '受注時に指定';
    return String(qty) + '枚';
  }

  function uniformPhotoHtml(productId) {
    const url = productPhotoUrl(productId);
    if (!url) return '<span class="uniform-thumb uniform-thumb-empty">写真なし</span>';
    return `<span class="uniform-thumb"><img class="uniform-thumb-img" loading="lazy" alt="" src="${esc(url)}"></span>`;
  }

  function bindUniformPhotoErrors(root) {
    (root || document).querySelectorAll('img.uniform-thumb-img').forEach((img) => {
      img.addEventListener('error', () => {
        const span = document.createElement('span');
        span.className = 'uniform-thumb uniform-thumb-empty';
        span.textContent = '写真なし';
        img.replaceWith(span);
      });
    });
  }

  function cleaningFeeEligible(serviceType) {
    const types = catalog.cleaningFeeServiceTypes;
    return Array.isArray(types) && types.includes(serviceType);
  }

  function cleaningFeeLabel(uniform) {
    if (!uniform || !Object.prototype.hasOwnProperty.call(uniform, 'cleaning_fee')) return '未設定';
    const value = uniform.cleaning_fee;
    if (typeof value !== 'number' || !Number.isInteger(value)) return '未設定';
    const sign = value < 0 ? '-' : '';
    const body = String(Math.abs(value)).replace(/\B(?=(\d{3})+(?!\d))/g, ',');
    return sign + body + '円';
  }

  function cleaningFeeRowHtml(contract, uniform) {
    if (!cleaningFeeEligible(contract?.service_type)) return '';
    return `<div><dt>クリーニング料金</dt><dd>${esc(cleaningFeeLabel(uniform))}</dd></div>`;
  }

  function uniformCardsHtml(contract) {
    const uniforms = (contract?.uniforms || []).filter((u) => u && u.active !== false);
    if (!uniforms.length) return '<p class="muted">対象制服はありません。</p>';
    return `<div class="uniform-cards">${uniforms.map((uniform) => {
      const { hid, pid, h, p } = uniformIds(uniform);
      const name = resolveProductName(hid, pid, uniform.display_name, uniform.custom_item_name || uniform.display_name);
      const code = p?.code || '—';
      const color = p?.color || '—';
      const embroidery = (h && String(h.embroidery || '').trim()) || '加工なし';
      return `<article class="uniform-card">${uniformPhotoHtml(pid)}<dl>`
        + `<div><dt>品番</dt><dd>${esc(code)}</dd></div>`
        + `<div><dt>商品名</dt><dd>${esc(name || '—')}</dd></div>`
        + `<div><dt>色</dt><dd>${esc(color)}</dd></div>`
        + `<div><dt>加工</dt><dd>${esc(embroidery)}</dd></div>`
        + `<div><dt>標準枚数</dt><dd>${esc(uniformQtyLabel(contract, uniform))}</dd></div>`
        + cleaningFeeRowHtml(contract, uniform)
        + `</dl></article>`;
    }).join('')}</div>`;
  }

  function contractSummaryHtml(contract, extras) {
    const k = contract || {};
    const items = [
      ['契約名', k.name || ''],
      ['取引区分', k.service_type || ''],
      ['契約期間', contractPeriodText(k.start_date, k.end_date)],
      ['状態', contractActive(k) ? '有効' : '停止'],
      ...(extras || [])
    ];
    return facts(items);
  }

  function syncStructureContractSelection() {
    document.querySelectorAll('.rental-structure-dep-contract, .structure-unlisted-contract').forEach((el) => {
      el.classList.toggle('is-selected', !!structureContractRef && el.getAttribute('data-structure-ref') === structureContractRef);
    });
  }

  function closeStructureContract() {
    structureContractRef = null;
    const box = $('#structure-contract-detail');
    if (box) {
      box.hidden = true;
      box.innerHTML = '';
    }
    syncStructureContractSelection();
  }

  function renderStructureContractDetail() {
    const box = $('#structure-contract-detail');
    if (!box) return;
    if (!structureVisible() || !structureContractRef) {
      box.hidden = true;
      box.innerHTML = '';
      syncStructureContractSelection();
      return;
    }
    const entry = findContractEntry(structureContractRef);
    if (!entry?.contract || Number(entry.customer_id) !== Number(selectedCustomerId)) {
      box.hidden = true;
      box.innerHTML = '';
      structureContractRef = null;
      syncStructureContractSelection();
      return;
    }
    const master = contractMasterForRef(structureContractRef);
    const extras = [];
    let flags = '';
    if (master) {
      extras.push(['適用先', appliesLine(master.applies)]);
      if (master.origin === 'site_custom') flags += '<span class="badge">拠点カスタム</span>';
      const active = master.contract && Object.prototype.hasOwnProperty.call(master.contract, 'active')
        ? master.contract.active
        : entry.contract.active;
      if (active === false) flags += '<span class="badge alert-badge">停止中</span>';
    }
    const edit = catalog.canWrite
      ? `<p class="structure-contract-actions"><a href="${esc(sharedContractUrl(entry.ref))}"${contractLinkTarget()}>顧客・契約管理で変更</a></p>`
      : '';
    box.hidden = false;
    box.innerHTML = `<article class="structure-contract-card">`
      + (flags ? `<p class="structure-contract-flags">${flags}</p>` : '')
      + contractSummaryHtml(entry.contract, extras)
      + edit
      + `<h3>対象制服</h3>${uniformCardsHtml(entry.contract)}</article>`;
    bindUniformPhotoErrors(box);
    syncStructureContractSelection();
    if (typeof box.scrollIntoView === 'function') box.scrollIntoView({ block: 'nearest' });
  }

  function toggleStructureContract(ref) {
    if (!ref) return;
    if (structureContractRef === ref) {
      closeStructureContract();
      return;
    }
    structureContractRef = ref;
    ensureCustomerContractMasters(selectedCustomerId);
    renderStructureContractDetail();
  }

  function hideUnlistedContracts() {
    const box = $('#structure-unlisted-contracts');
    if (!box) return;
    box.hidden = true;
    box.innerHTML = '';
  }

  function unlistedStatusLabels(row) {
    const contract = row?.contract || {};
    const labels = [];
    if (contract.active === false) labels.push('停止中');
    const applies = Array.isArray(row?.applies) ? row.applies : [];
    if (!applies.length) labels.push('未割当');
    if (!labels.length) labels.push('未配置');
    return labels;
  }

  function unlistedSiteName(row) {
    if (row?.origin !== 'site_custom') return '';
    const scope = String(row.scope_name || '').trim();
    if (scope && scope !== '顧客共通') return scope;
    const applies = Array.isArray(row.applies) ? row.applies : [];
    return applies.map((item) => String(item?.name || '').trim()).find(Boolean) || '';
  }

  function unlistedContractLabel(row) {
    const ref = row?.ref || row?.source_ref || '';
    const name = row?.contract?.name || row?.department || ref;
    const dept = String(row?.department || '').trim();
    const site = unlistedSiteName(row);
    if (dept && site) return `${name}（${dept}／${site}）`;
    if (dept) return `${name}（${dept}）`;
    if (site) return `${name}（${site}）`;
    return name;
  }

  function unlistedRowIsPlaced(row, placed) {
    if (row.ref && placed.refs.has(row.ref)) return true;
    if (row.source_ref && placed.refs.has(row.source_ref)) return true;
    if (row.origin === 'company' && placed.companyKeys.has(`${row.department_id}|${row.contract_key}`)) return true;
    if (row.origin === 'site_custom' && placed.nodeKeys.has(`${row.node_id}|${row.department_id}|${row.contract_key}`)) return true;
    return false;
  }

  function catalogMastersArePartial(url) {
    const q = new URL(url, location.origin).searchParams;
    return q.get('include_summary') === '1' && !!q.get('customer_id');
  }

  function rememberCatalogContractMasters(url) {
    contractMasterCustomers.clear();
    contractMasterWaiters.clear();
    if (catalogMastersArePartial(url)) {
      contractMastersComplete = false;
      const customerId = Number(new URL(url, location.origin).searchParams.get('customer_id'));
      if (customerId) contractMasterCustomers.add(customerId);
      return;
    }
    contractMastersComplete = true;
  }

  function customerContractMastersReady(customerId) {
    if (!customerId) return true;
    if (contractMastersComplete) return true;
    return contractMasterCustomers.has(Number(customerId));
  }

  function mergeCustomerContractMasters(customerId, rows) {
    const cid = Number(customerId);
    const kept = (catalog.contract_masters || []).filter((row) => Number(row.customer_id) !== cid);
    const added = (rows || []).filter((row) => Number(row.customer_id) === cid);
    catalog.contract_masters = kept.concat(added);
    contractMasterCustomers.add(cid);
  }

  async function ensureCustomerContractMasters(customerId) {
    const cid = Number(customerId);
    if (!cid || customerContractMastersReady(cid)) return;
    if (contractMasterWaiters.has(cid)) return contractMasterWaiters.get(cid);
    const job = (async () => {
      try {
        const payload = await api('/api/rental/catalog?customer_id=' + encodeURIComponent(cid) + '&include_summary=1');
        mergeCustomerContractMasters(cid, payload.contract_masters || []);
      } catch (e) {
        if (Number(selectedCustomerId) === cid) error(e);
      } finally {
        contractMasterWaiters.delete(cid);
      }
      if (Number(selectedCustomerId) === cid) {
        renderUnlistedContracts();
        renderStructureContractDetail();
      }
    })();
    contractMasterWaiters.set(cid, job);
    return job;
  }

  function renderUnlistedContracts() {
    const box = $('#structure-unlisted-contracts');
    if (!box) return;
    if (!structureVisible() || !structureCache || structureCache.customerId !== selectedCustomerId) {
      hideUnlistedContracts();
      return;
    }
    if (!customerContractMastersReady(selectedCustomerId)) {
      hideUnlistedContracts();
      return;
    }
    const placed = placedStructureRefs(structureCache.nodes || []);
    const seen = new Set();
    const rows = (catalog.contract_masters || []).filter((row) => {
      if (Number(row.customer_id) !== Number(selectedCustomerId)) return false;
      const ref = row.ref || row.source_ref || '';
      if (!ref || seen.has(ref)) return false;
      if (unlistedRowIsPlaced(row, placed)) return false;
      seen.add(ref);
      return true;
    });
    if (!rows.length) {
      hideUnlistedContracts();
      return;
    }
    box.hidden = false;
    box.innerHTML = '<h3>構成図に未配置・停止中の契約</h3><div class="structure-unlisted-list">'
      + rows.map((row) => {
        const ref = row.ref || row.source_ref || '';
        const name = unlistedContractLabel(row);
        const selected = structureContractRef === ref ? ' is-selected' : '';
        const labels = unlistedStatusLabels(row).map((label) =>
          `<span class="structure-unlisted-status">${esc(label)}</span>`
        ).join('');
        return `<span class="structure-unlisted-contract${selected}" data-structure-ref="${esc(ref)}" role="button" tabindex="0">${esc(name)}${labels}</span>`;
      }).join('')
      + '</div>';
  }

  function structureHtml(nodes) {
    const list = Array.isArray(nodes) ? nodes : [];
    const sites = list.filter((n) => n.kind === 'site');
    if (!sites.length) return '<p class="rental-structure-empty">拠点の登録はありません</p>';
    const root = list.find((n) => n.kind === 'company');
    const regions = list.filter((n) => n.kind === 'region');
    const childSites = (parentId) => list.filter((n) => n.parent_id === parentId && n.kind === 'site');
    const entries = structureEntriesForCustomer(selectedCustomerId);
    const forNode = (nodeId) => entries.filter((entry) => String(entry.node_id || '') === String(nodeId || ''));
    const siteItem = (n) => {
      const selected = structureSiteId && String(structureSiteId) === String(n.id);
      return `<li class="rental-structure-site${selected ? ' is-selected' : ''}" data-structure-site="${esc(n.id)}" role="button" tabindex="0" aria-pressed="${selected ? 'true' : 'false'}"><strong>${esc(n.name || '')}</strong>${structureDepsHtml(forNode(n.id))}</li>`;
    };
    const siteGrid = (items) => items.length
      ? `<ul class="rental-structure-sites">${items.map(siteItem).join('')}</ul>`
      : '';
    const cats = structureCategories(list);
    const categoryInteractive = cats.length > 1 && (structureView === 'category' || structureView === 'all');
    const categoryHead = (name, key) => {
      if (!categoryInteractive) {
        return `<div class="rental-structure-group-head"><span class="kind">カテゴリ</span><strong>${esc(name)}</strong></div>`;
      }
      if (structureView === 'all') {
        const selected = !!structureAllCategoryKey && String(structureAllCategoryKey) === String(key);
        return `<div class="rental-structure-group-head${selected ? ' is-selected' : ''}" data-structure-category="${esc(key)}" role="button" tabindex="0" aria-pressed="${selected ? 'true' : 'false'}" aria-label="${esc(name)}の内訳"><span class="kind">カテゴリ</span><strong>${esc(name)}</strong></div>`;
      }
      return `<div class="rental-structure-group-head" role="button" tabindex="0" aria-label="${esc(name)}の内訳"><span class="kind">カテゴリ</span><strong>${esc(name)}</strong></div>`;
    };
    const categoryBlock = (name, key, siteItems, scopeEntries) =>
      `<section class="rental-structure-group">${categoryHead(name, key)}${siteGrid(siteItems)}${structureDepsHtml(scopeEntries)}</section>`;
    const showAll = structureView === 'all' || cats.length <= 1;
    let selectedKey = structureCategoryKey;
    if (!showAll) {
      if (!selectedKey || !cats.some((c) => c.key === selectedKey)) selectedKey = cats[0]?.key || null;
      structureCategoryKey = selectedKey;
    }
    const groups = [];
    const commonEntries = forNode('');
    if (commonEntries.length) {
      groups.push(
        `<section class="rental-structure-group rental-structure-common">`
        + `<div class="rental-structure-group-head"><strong>顧客共通</strong></div>`
        + `${structureDepsHtml(commonEntries)}</section>`
      );
    }
    const includeDirect = showAll || selectedKey === '__direct__';
    const directSites = root ? childSites(root.id) : [];
    if (includeDirect && root && directSites.length) {
      groups.push(categoryBlock(structureDirectName(root), '__direct__', directSites, []));
    }
    regions.forEach((region) => {
      if (!showAll && selectedKey !== String(region.id)) return;
      groups.push(categoryBlock(region.name || '', String(region.id), childSites(region.id), forNode(region.id)));
    });
    const rootHtml = root
      ? `<div class="rental-structure-root" role="button" tabindex="0" aria-label="会社全体の内訳に戻す"><span class="kind">顧客・会社</span><strong>${esc(root.name || '')}</strong></div>`
      : '';
    return `${rootHtml}<div class="rental-structure-groups">${groups.join('')}</div>`;
  }

  function bumpSummaryViewSeq() {
    summaryViewSeq += 1;
    return summaryViewSeq;
  }

  function summaryViewCurrent(seq, current, customerId) {
    if (seq !== summaryViewSeq) return false;
    if (current != null && current !== ticket) return false;
    if (customerId == null || Number(customerId) !== Number(selectedCustomerId)) return false;
    return true;
  }

  function resetStructureViewState() {
    structureCache = null;
    structureView = 'all';
    structureCategoryKey = null;
    structureAllCategoryKey = null;
    bumpSummaryViewSeq();
    const pop = $('#structure-category-pop');
    if (pop) pop.hidden = true;
  }

  function resetStructureSiteSummary() {
    structureSiteId = null;
    companySummaryCache = null;
    siteSummaryCache = { customerId: null, bySite: {} };
    siteSummaryEpoch += 1;
    bumpSummaryViewSeq();
  }

  function cachedSiteSummary(siteId) {
    if (!selectedCustomerId || Number(siteSummaryCache.customerId) !== Number(selectedCustomerId)) return null;
    return siteSummaryCache.bySite[String(siteId)] || null;
  }

  function rememberSiteSummaries(customerId, payload) {
    const map = payload && payload.site_summaries;
    if (!map || typeof map !== 'object') return;
    siteSummaryCache = { customerId: Number(customerId), bySite: map };
  }

  async function prefetchSiteSummaries(current, customerId) {
    if (!customerId) return;
    const epoch = siteSummaryEpoch;
    try {
      const payload = await records('summary', { include_sites: '1' });
      if (epoch !== siteSummaryEpoch || current !== ticket) return;
      if (Number(customerId) !== Number(selectedCustomerId)) return;
      rememberSiteSummaries(customerId, payload);
    } catch (_) {
      /* 裏の取得失敗は出さず、拠点クリック時に取り直す */
    }
  }

  function takeBootHomeSummary(customerId) {
    const summary = bootHomeSummary;
    const owner = bootHomeSummaryCustomerId;
    const pending = bootHomeSummaryPending;
    bootHomeSummary = null;
    bootHomeSummaryCustomerId = null;
    bootHomeSummaryPending = false;
    if (!pending || !summary || Number(owner) !== Number(customerId)) return null;
    return summary;
  }

  function structureSiteName(siteId) {
    const nodes = structureCache?.nodes || [];
    const node = nodes.find((n) => n.kind === 'site' && String(n.id) === String(siteId));
    if (node?.name) return node.name;
    const site = (catalog.sites || []).find((s) => String(s.id) === String(siteId));
    return site?.name || '';
  }

  function syncStructureSiteSelection() {
    document.querySelectorAll('.rental-structure-site').forEach((el) => {
      const on = !!structureSiteId && el.getAttribute('data-structure-site') === String(structureSiteId);
      el.classList.toggle('is-selected', on);
      el.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
  }

  function syncStructureCategorySelection() {
    document.querySelectorAll('.rental-structure-group:not(.rental-structure-common) .rental-structure-group-head[data-structure-category]').forEach((el) => {
      const on = structureView === 'all' && !!structureAllCategoryKey
        && el.getAttribute('data-structure-category') === String(structureAllCategoryKey);
      el.classList.toggle('is-selected', on);
      if (el.hasAttribute('aria-pressed') || structureView === 'all') {
        el.setAttribute('aria-pressed', on ? 'true' : 'false');
      }
    });
  }

  function detachStructureHeightFromFrame() {
    const size = $('#structure-diagram-size');
    const panel = $('#structure-panel');
    const body = $('#structure-body');
    if (!size || !panel || !body) return;
    if (body.contains(size)) panel.insertBefore(size, body);
  }

  function placeStructureHeightInFrame() {
    const body = $('#structure-body');
    const size = $('#structure-diagram-size');
    if (!body || !size) return;
    let head = body.querySelector(':scope > .rental-structure-head');
    if (!head) {
      head = document.createElement('div');
      head.className = 'rental-structure-head';
      body.insertBefore(head, body.firstChild);
    }
    const root = [...body.children].find((el) => el.classList?.contains('rental-structure-root'));
    if (root && root.parentNode !== head) head.appendChild(root);
    if (size.parentNode !== head) head.appendChild(size);
    const placedRoot = head.querySelector('.rental-structure-root');
    if (placedRoot) {
      placedRoot.setAttribute('role', 'button');
      placedRoot.setAttribute('tabindex', '0');
      placedRoot.setAttribute('aria-label', '会社全体の内訳に戻す');
    }
  }

  function setStructureBodyHtml(html) {
    const body = $('#structure-body');
    if (!body) return;
    detachStructureHeightFromFrame();
    body.innerHTML = html;
    placeStructureHeightInFrame();
    syncStructureSiteSelection();
    syncStructureCategorySelection();
  }

  function syncStructureViewBar() {
    const bar = $('#structure-view-bar');
    const wrap = $('#structure-category-wrap');
    const btn = $('#structure-category-btn');
    if (!bar) return;
    const nodes = structureCache?.customerId === selectedCustomerId ? (structureCache.nodes || []) : [];
    const cats = structureCategories(nodes);
    const showControls = structureVisible() && structureCache?.customerId === selectedCustomerId && cats.length > 1;
    bar.hidden = !showControls;
    if (!showControls) {
      if (wrap) wrap.hidden = true;
      return;
    }
    document.querySelectorAll('[data-structure-view]').forEach((el) => {
      const on = el.dataset.structureView === structureView;
      el.setAttribute('aria-pressed', on ? 'true' : 'false');
      el.classList.toggle('active', on);
    });
    const showPick = structureView === 'category';
    if (wrap) wrap.hidden = !showPick;
    if (showPick && btn) {
      if (!structureCategoryKey || !cats.some((c) => c.key === structureCategoryKey)) {
        structureCategoryKey = cats[0].key;
      }
      const current = cats.find((c) => c.key === structureCategoryKey) || cats[0];
      btn.textContent = current.name;
    }
  }

  function paintStructure() {
    const body = $('#structure-body');
    if (!body || !structureVisible()) return;
    if (!structureCache || structureCache.customerId !== selectedCustomerId) return;
    setStructureBodyHtml(structureHtml(structureCache.nodes || []));
    syncStructureViewBar();
    renderUnlistedContracts();
  }

  function renderStructureCategoryOptions() {
    const box = $('#structure-category-options');
    const input = $('#structure-category-search');
    if (!box || !structureCache) return;
    const term = normalize(input?.value || '');
    const cats = structureCategories(structureCache.nodes || []).filter((c) =>
      !term || normalize(c.name).includes(term)
    );
    box.innerHTML = cats.length
      ? cats.map((c) =>
        `<div role="option" data-structure-category="${esc(c.key)}" aria-selected="${c.key === structureCategoryKey}">${esc(c.name)}</div>`
      ).join('')
      : '<div class="customer-no-match" role="status">一致するカテゴリがありません</div>';
  }

  function structureVisible() {
    return !!(selectedCustomerId && tab === 'home' && !showImport());
  }

  function syncStructurePanel() {
    const panel = $('#structure-panel');
    const link = $('#structure-open');
    if (!panel) return;
    const show = structureVisible();
    panel.hidden = !show;
    if (show && link) {
      link.href = organizationUrl();
      if (rentalEmbedded()) link.setAttribute('target', '_top');
      else link.removeAttribute('target');
    }
    if (!show) {
      const bar = $('#structure-view-bar');
      if (bar) bar.hidden = true;
      const pop = $('#structure-category-pop');
      if (pop) pop.hidden = true;
      closeStructureContract();
      hideUnlistedContracts();
    } else {
      syncStructureViewBar();
    }
  }

  function structureBodyIsLoading() {
    const body = $('#structure-body');
    return !!(body && /読み込み中/.test(body.textContent || ''));
  }

  function structureBodyIsEmpty() {
    const body = $('#structure-body');
    if (!body) return true;
    return ![...body.childNodes].some((node) => {
      if (node.nodeType === 1) {
        if (node.id === 'structure-diagram-size') return false;
        if (node.classList?.contains('rental-structure-head')) {
          return [...node.childNodes].some((child) => child.nodeType !== 1 || child.id !== 'structure-diagram-size');
        }
        return true;
      }
      return node.nodeType === 3 && String(node.textContent || '').trim();
    });
  }

  function recoverStructureIfStuck() {
    const expectedTicket = ticket;
    const expectedCustomer = selectedCustomerId;
    queueMicrotask(() => {
      if (ticket !== expectedTicket) return;
      if (!structureVisible() || selectedCustomerId !== expectedCustomer) return;
      if (!structureBodyIsLoading()) return;
      renderStructure(ticket, selectedCustomerId);
    });
  }

  function ensureStructureVisibleAndLoaded() {
    if (!structureVisible()) return;
    const panel = $('#structure-panel');
    if (!panel) return;
    if (panel.hidden || structureBodyIsEmpty()) {
      syncWorkspaceChrome();
      renderStructure(ticket, selectedCustomerId);
    }
  }

  function shouldApplyStructure(current, requestCustomer) {
    if (current != null && current !== ticket) return false;
    if (!requestCustomer || selectedCustomerId !== requestCustomer || tab !== 'home' || showImport()) return false;
    return true;
  }

  function paintCachedStructure() {
    if (pageMode !== 'overview' || !structureVisible()) return;
    if (!structureCache || Number(structureCache.customerId) !== Number(selectedCustomerId)) return;
    paintStructure();
  }

  async function renderStructure(current, customerId = selectedCustomerId) {
    const body = $('#structure-body');
    if (!body) return;
    const requestCustomer = customerId != null ? Number(customerId) : null;
    if (!requestCustomer || !structureVisible() || selectedCustomerId !== requestCustomer) return;
    const bar = $('#structure-view-bar');
    const cached = structureCache && Number(structureCache.customerId) === requestCustomer;
    if (cached) {
      paintStructure();
    } else {
      hideUnlistedContracts();
      setStructureBodyHtml('<p class="muted">読み込み中…</p>');
      if (bar) bar.hidden = true;
    }
    try {
      const data = await api('/api/rental/organization?customer_id=' + encodeURIComponent(requestCustomer));
      if (!shouldApplyStructure(current, requestCustomer)) {
        recoverStructureIfStuck();
        return;
      }
      structureCache = { customerId: requestCustomer, nodes: data.nodes || [] };
      const cats = structureCategories(structureCache.nodes);
      if (!structureCategoryKey || !cats.some((c) => c.key === structureCategoryKey)) {
        structureCategoryKey = cats[0]?.key || null;
      }
      if (structureAllCategoryKey && !cats.some((c) => c.key === structureAllCategoryKey)) {
        structureAllCategoryKey = null;
      }
      paintStructure();
    } catch (e) {
      if (!shouldApplyStructure(current, requestCustomer)) {
        recoverStructureIfStuck();
        return;
      }
      if (cached && structureCache && Number(structureCache.customerId) === requestCustomer) {
        paintStructure();
        return;
      }
      structureCache = null;
      setStructureBodyHtml(`<div class="rental-structure-empty"><p>${esc(e.message || '構成図を読めませんでした。')}</p>`
        + '<button type="button" data-structure-reload>再読み込み</button></div>');
      if (bar) bar.hidden = true;
    }
  }

  function syncSharedContractLink() {
    const link = $('#shared-contracts-open');
    if (!link) return;
    link.hidden = pageMode === 'uniforms' || isCustomerSidePage() || !catalog.canWrite || !selectedCustomerId;
    link.href = sharedContractUrl();
    if (rentalEmbedded()) link.setAttribute('target', '_top');
    else link.removeAttribute('target');
  }

  function confirmLeaveDirty() {
    if (!dirty) return true;
    return confirm('保存していない入力を破棄しますか？');
  }

  function renderSummary(target, s, opts = {}) {
    const inUse = s.in_use != null ? s.in_use : (Number(s.loaned || 0) + Number(s.assigned || 0));
    const breakdown = Array.isArray(s.in_use_by_service) ? s.in_use_by_service : [];
    const siteName = opts.siteName || '';
    const categoryName = opts.categoryName || '';
    const items = siteName
      ? [
        ['部署', s.departments != null ? s.departments : (s.sites || 0), '部署'],
        ['在籍の着用者', s.active_wearers || 0, '人'],
        ['制服個体', s.units, '枚'],
        ['使用中', inUse, '枚', breakdown],
        ['退職者の返却待ち', s.return_pending, '枚'],
        ['在庫にないサイズ', s.off_master_size || 0, '枚']
      ]
      : [
        ['拠点', s.sites || 0, 'か所'],
        ['在籍の着用者', s.active_wearers || 0, '人'],
        ['制服個体', s.units, '枚'],
        ['使用中', inUse, '枚', breakdown],
        ['退職者の返却待ち', s.return_pending, '枚'],
        ['在庫にないサイズ', s.off_master_size || 0, '枚']
      ];
    const captionName = siteName || categoryName;
    const caption = captionName ? `<p class="summary-site-caption">${esc(captionName)}の内訳</p>` : '';
    summaryAlertScope = {
      siteId: opts.siteId ? String(opts.siteId) : '',
      categoryId: opts.categoryId ? String(opts.categoryId) : '',
    };
    target.innerHTML = caption + items.map(([name, n, unit, lines]) => {
      const count = Number(n || 0);
      const alertKind = name === '退職者の返却待ち' ? 'return_pending' : name === '在庫にないサイズ' ? 'off_master_size' : '';
      const alert = alertKind && count ? ' alert' : '';
      const clickable = alertKind && count ? ' is-clickable' : '';
      const clickAttrs = alertKind && count
        ? ` role="button" tabindex="0" data-summary-alert="${alertKind}"`
        : '';
      const detail = Array.isArray(lines) && lines.length
        ? `<ul class="stat-breakdown">${lines.map((x) =>
            `<li>${esc(x.service_type)} ${Number(x.count || 0).toLocaleString()}</li>`
          ).join('')}</ul>`
        : '';
      return `<div class="stat${alert}${clickable}"${clickAttrs}><span>${name}</span><div class="stat-main"><strong>${count.toLocaleString()} <small>${unit}</small></strong>${detail}</div></div>`;
    }).join('');
  }

  function summaryAlertTitle(kind) {
    return kind === 'off_master_size' ? '在庫にないサイズ' : '退職者の返却待ち';
  }

  function summaryAlertWearerText(row) {
    const code = String(row.staff_code || '').trim();
    const name = String(row.wearer_name || '').trim();
    if (!code && !name) return '—';
    return [code, name].filter(Boolean).join(' ');
  }

  function summaryAlertPlaceText(row) {
    const siteName = catalog.sites.find((s) => String(s.id) === String(row.site_id || ''))?.name || '';
    return [siteName, row.department].filter((x) => String(x || '').trim()).join(' / ') || '—';
  }

  function summaryAlertRowsHtml(kind, rows) {
    const withLeft = kind === 'return_pending';
    const head = '<th>着用者</th><th>拠点・部署</th><th>商品</th><th>サイズ</th><th>バーコード</th>'
      + (withLeft ? '<th>退職日</th>' : '');
    const body = (rows || []).map((row) => {
      const wearerId = Number(row.wearer_id || 0);
      const attrs = wearerId ? ` data-summary-alert-wearer="${wearerId}" tabindex="0"` : '';
      return `<tr${attrs}>`
        + `<td>${esc(summaryAlertWearerText(row))}</td>`
        + `<td>${esc(summaryAlertPlaceText(row))}</td>`
        + `<td class="wrap">${esc(uniformListProductName(row.customer_product_id, row.product_id, '', row.custom_item_name))}</td>`
        + `<td>${esc(sizeDisplayText(row.size, row.customer_product_id, row.custom_item_key) || '—')}</td>`
        + `<td>${esc(row.barcode || '—')}</td>`
        + (withLeft ? `<td>${esc(row.left_date || '—')}</td>` : '')
        + '</tr>';
    }).join('');
    return `<div class="table-wrap"><table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table></div>`;
  }

  function closeSummaryAlertDialog() {
    const dlg = $('#summary-alert-dialog');
    if (dlg?.open) dlg.close();
  }

  async function openSummaryAlertDialog(kind) {
    const dlg = $('#summary-alert-dialog');
    const title = $('#summary-alert-title');
    const body = $('#summary-alert-body');
    if (!dlg || !body || !kind) return;
    if (title) title.textContent = summaryAlertTitle(kind);
    body.innerHTML = '<p class="empty muted">読み込み中...</p>';
    if (!dlg.open) dlg.showModal();
    const extra = { kind };
    if (summaryAlertScope.siteId) extra.site_id = summaryAlertScope.siteId;
    else if (summaryAlertScope.categoryId) extra.category_id = summaryAlertScope.categoryId;
    const result = await records('summary_units', extra);
    const rows = result.rows || [];
    body.innerHTML = rows.length
      ? summaryAlertRowsHtml(kind, rows)
      : '<p class="empty muted">該当する制服はありません。</p>';
  }

  function bindSummaryAlertCards() {
    const summary = $('#summary');
    if (!summary || summary.dataset.alertBound === '1') return;
    summary.dataset.alertBound = '1';
    const openFromCard = (card) => {
      if (!card || !card.dataset.summaryAlert) return;
      openSummaryAlertDialog(card.dataset.summaryAlert).catch(error);
    };
    summary.addEventListener('click', (e) => {
      const card = e.target.closest?.('[data-summary-alert]');
      if (!card || !summary.contains(card)) return;
      openFromCard(card);
    });
    summary.addEventListener('keydown', (e) => {
      if (e.key !== 'Enter' && e.key !== ' ' && e.key !== 'Spacebar') return;
      const card = e.target.closest?.('[data-summary-alert]');
      if (!card || e.target !== card) return;
      e.preventDefault();
      openFromCard(card);
    });
  }

  function displayedStructureCategory() {
    const cats = structureCategories(structureCache?.nodes || []);
    if (!cats.length) return null;
    if (!structureCategoryKey || !cats.some((c) => c.key === structureCategoryKey)) {
      structureCategoryKey = cats[0].key;
    }
    return cats.find((c) => c.key === structureCategoryKey) || cats[0];
  }

  async function showCompanySummary() {
    structureSiteId = null;
    if (structureView === 'all') structureAllCategoryKey = null;
    syncStructureSiteSelection();
    syncStructureCategorySelection();
    const current = ticket;
    const customerId = selectedCustomerId;
    const seq = bumpSummaryViewSeq();
    const s = companySummaryCache || await records('summary');
    if (!summaryViewCurrent(seq, current, customerId)) return;
    companySummaryCache = s;
    renderSummary($('#summary'), s);
    bindSummaryAlertCards();
  }

  async function showCategorySummary(categoryKey) {
    if (!selectedCustomerId) return;
    structureSiteId = null;
    syncStructureSiteSelection();
    const cats = structureCategories(structureCache?.nodes || []);
    let key = categoryKey || '';
    let category = null;
    if (structureView === 'all') {
      key = key || structureAllCategoryKey || '';
      if (!key || !cats.some((c) => c.key === key)) {
        structureAllCategoryKey = null;
        syncStructureCategorySelection();
        await showCompanySummary();
        return;
      }
      structureAllCategoryKey = key;
      category = cats.find((c) => c.key === key) || null;
    } else {
      category = displayedStructureCategory();
      key = key || category?.key || structureCategoryKey;
      if (!key) {
        await showCompanySummary();
        return;
      }
      structureCategoryKey = key;
    }
    syncStructureCategorySelection();
    const name = (cats.find((c) => c.key === key) || category || {}).name || '';
    const current = ticket;
    const customerId = selectedCustomerId;
    const seq = bumpSummaryViewSeq();
    const s = await records('summary', { category_id: key });
    if (!summaryViewCurrent(seq, current, customerId)) return;
    if (structureSiteId) return;
    if (structureView === 'all') {
      if (String(structureAllCategoryKey) !== String(key)) return;
    } else if (String(structureCategoryKey) !== String(key)) {
      return;
    }
    renderSummary($('#summary'), s, { categoryName: name, categoryId: key });
    bindSummaryAlertCards();
  }

  async function activateAllViewCategory(categoryKey) {
    if (!categoryKey || structureView !== 'all' || !selectedCustomerId) return;
    if (structureAllCategoryKey && String(structureAllCategoryKey) === String(categoryKey) && !structureSiteId) {
      await showCompanySummary();
      return;
    }
    await showCategorySummary(categoryKey);
  }

  async function selectStructureSite(siteId) {
    if (!siteId || !selectedCustomerId) return;
    if (structureSiteId && String(structureSiteId) === String(siteId)) {
      if (structureView === 'category') await showCategorySummary();
      else if (structureAllCategoryKey) await showCategorySummary(structureAllCategoryKey);
      else await showCompanySummary();
      return;
    }
    structureSiteId = String(siteId);
    syncStructureSiteSelection();
    const current = ticket;
    const customerId = selectedCustomerId;
    const seq = bumpSummaryViewSeq();
    const cached = cachedSiteSummary(siteId);
    if (cached) {
      if (!summaryViewCurrent(seq, current, customerId) || String(structureSiteId) !== String(siteId)) return;
      renderSummary($('#summary'), cached, { siteName: structureSiteName(siteId) || cached.site_name || '', siteId });
      bindSummaryAlertCards();
      return;
    }
    const s = await records('summary', { site_id: structureSiteId });
    if (!summaryViewCurrent(seq, current, customerId) || String(structureSiteId) !== String(siteId)) return;
    renderSummary($('#summary'), s, { siteName: structureSiteName(siteId) || s.site_name || '', siteId });
    bindSummaryAlertCards();
  }

  function bindStructureHeight() {
    if (!window.InstructionDeskDiagramHeight || typeof InstructionDeskDiagramHeight.bind !== 'function') return;
    InstructionDeskDiagramHeight.bind({
      frame: '#structure-body',
      input: '#structure-diagram-height',
      output: '#structure-diagram-height-value',
      reset: '#structure-diagram-height-reset',
      size: '#structure-diagram-size',
      storageKey: 'instruction-desk.rental-structure-height',
      defaultHeight: 520,
      min: 400,
      max: 1600,
      step: 50
    });
    placeStructureHeightInFrame();
  }

  function syncNavLinks() {
    const id = selectedCustomerId;
    const home = document.querySelector('.rental-menu [data-tab="home"]');
    const uniforms = document.querySelector('.rental-menu [data-tab="uniforms"]');
    const roster = document.querySelector('.rental-menu [data-tab="wearers_roster"]');
    const transfers = document.querySelector('.rental-menu [data-tab="transfers"]');
    const rentalFees = document.querySelector('.rental-menu [data-tab="rental_fees"]');
    if (home) home.setAttribute('href', withRentalEmbed(id ? `/rental?customer_id=${id}&tab=home` : '/rental'));
    if (uniforms) uniforms.setAttribute('href', withRentalEmbed(id ? `/rental/uniforms?customer_id=${id}` : '/rental/uniforms'));
    if (roster) roster.setAttribute('href', withRentalEmbed(id ? `/rental/wearers?customer_id=${id}` : '/rental/wearers'));
    if (transfers) transfers.setAttribute('href', withRentalEmbed('/rental/transfer-schedules'));
    if (rentalFees) rentalFees.setAttribute('href', withRentalEmbed(id ? `/rental/rental-fees?customer_id=${id}` : '/rental/rental-fees'));
    const legacy = $('#menu-legacy-import');
    if (legacy) legacy.setAttribute('href', legacyImportHref());
  }

  function legacyImportHref() {
    return '#legacy-import';
  }

  function scrollLegacyImportIntoView() {
    if (!showImport()) return;
    const box = $('#legacy-import');
    if (!box || box.hidden) return;
    if (typeof box.scrollIntoView === 'function') box.scrollIntoView({ block: 'nearest' });
  }

  function openLegacyImport() {
    if (!catalog.canImport) return;
    closeCustomerList();
    importOpen = true;
    syncUrl('push');
    syncWorkspaceChrome();
    scrollLegacyImportIntoView();
  }

  function syncMenuCustomerButton() {
    const btn = $('#menu-customer-name');
    if (!btn) return;
    const value = $('#menu-customer-value');
    const hint = $('#menu-customer-hint');
    const customer = selectedCustomer();
    if (value) value.textContent = customer ? customer.name : '未選択';
    if (hint) {
      hint.hidden = false;
      hint.textContent = customer ? '変更' : '選択';
    }
    btn.classList.toggle('is-unselected', !customer);
    const dlg = $('#customer-list');
    btn.setAttribute('aria-expanded', dlg && dlg.open ? 'true' : 'false');
    btn.setAttribute('aria-label', customer
      ? '選択中の顧客 ' + customer.name + '。クリックして変更'
      : '選択中の顧客 未選択。クリックして選択');
  }

  function closeCustomerList() {
    const dlg = $('#customer-list');
    if (dlg?.open) dlg.close();
    syncMenuCustomerButton();
  }

  const overviewIdentity = {
    title: document.title,
    heading: document.querySelector('.page-title h1')?.textContent || '',
    lead: document.querySelector('.page-title > div > p:not(.eyebrow)')?.textContent || ''
  };

  function syncPageIdentity() {
    const h1 = document.querySelector('.page-title h1');
    const lead = document.querySelector('.page-title > div > p:not(.eyebrow)');
    if (lead) lead.hidden = false;
    if (pageMode === 'overview') {
      document.title = overviewIdentity.title;
      if (h1) h1.textContent = overviewIdentity.heading;
      if (lead) lead.textContent = overviewIdentity.lead;
      return;
    }
    if (pageMode === 'wearers') {
      document.title = '着用者一覧 | 指示書デスク';
      if (h1) h1.textContent = '着用者一覧';
      if (lead) lead.textContent = descriptions.wearers_roster;
      return;
    }
    if (pageMode === 'transfer_schedules') {
      document.title = '異動処理 | 指示書デスク';
      if (h1) h1.textContent = '異動処理';
      if (lead) lead.textContent = descriptions.transfer_schedules;
      return;
    }
    if (pageMode === 'transfers') {
      document.title = '異動処理 | 指示書デスク';
      if (h1) h1.textContent = '異動処理';
      if (lead) lead.textContent = descriptions.transfers;
      return;
    }
    if (pageMode === 'rental_fees' || pageMode === 'delivery_view') {
      document.title = '料金・請求 | 指示書デスク';
      if (h1) h1.textContent = '料金・請求';
      if (lead) {
        lead.textContent = '';
        lead.hidden = true;
      }
      return;
    }
    document.title = 'バーコード発行 | 指示書デスク';
    if (h1) h1.textContent = 'バーコード発行';
    if (lead) lead.textContent = descriptions.uniforms;
  }

  function customerSites() {
    const id = Number(selectedCustomerId);
    if (!id) return [];
    return (catalog.sites || []).filter((s) => Number(s.customer_id) === id);
  }

  function wearerSiteChoices() {
    const choices = customerSites().map((s) => ({ id: String(s.id), name: s.name || '' }));
    if (wearerSiteUnassigned >= 1) choices.push({ id: WEARER_UNASSIGNED_SITE, name: '拠点未設定' });
    return choices;
  }

  function assignDefaultWearerSite() {
    const sites = customerSites();
    wearerSiteUnassigned = 0;
    wearerSiteCountsLoaded = false;
    wearerSiteId = sites.length ? String(sites[0].id) : WEARER_UNASSIGNED_SITE;
  }

  function wearerSiteButtonName() {
    const choice = wearerSiteChoices().find((c) => c.id === wearerSiteId);
    if (choice) return choice.name || '拠点';
    if (!wearerSiteCountsLoaded && wearerSiteId === WEARER_UNASSIGNED_SITE && !customerSites().length) return '拠点未設定';
    const site = customerSites().find((s) => String(s.id) === wearerSiteId);
    if (site) return site.name || '拠点';
    return '—';
  }

  function syncWearerSitePicker() {
    const wrap = $('#wearer-site-wrap');
    const btn = $('#wearer-site-btn');
    const pop = $('#wearer-site-pop');
    if (!wrap) return;
    const show = (tab === 'uniforms' || tab === 'wearers_roster') && !!selectedCustomerId && !$('#ledger').hidden;
    wrap.hidden = !show;
    if (!show) {
      if (pop) pop.hidden = true;
      if (btn) btn.setAttribute('aria-expanded', 'false');
      return;
    }
    if (btn) {
      btn.textContent = '拠点：' + wearerSiteButtonName() + ' ▾';
      btn.setAttribute('aria-expanded', pop && !pop.hidden ? 'true' : 'false');
    }
  }

  function renderWearerSiteOptions() {
    const box = $('#wearer-site-options');
    const input = $('#wearer-site-search');
    if (!box) return;
    const term = normalize(input?.value || '');
    const choices = wearerSiteChoices().filter((c) => !term || normalize(c.name).includes(term));
    box.innerHTML = choices.length
      ? choices.map((c) =>
        `<div role="option" data-wearer-site="${esc(c.id)}" aria-selected="${c.id === wearerSiteId}">${esc(c.name)}</div>`
      ).join('')
      : '<div class="customer-no-match" role="status">一致する拠点がありません</div>';
  }

  function setWearerSitePop(open) {
    const pop = $('#wearer-site-pop');
    const btn = $('#wearer-site-btn');
    if (!pop) return;
    pop.hidden = !open;
    if (btn) btn.setAttribute('aria-expanded', open ? 'true' : 'false');
    if (open) {
      setWearerDepartmentPop(false);
      const search = $('#wearer-site-search');
      if (search) search.value = '';
      renderWearerSiteOptions();
      search?.focus();
    }
  }

  function rememberWearerSiteCounts(result) {
    const raw = Number(result && result.site_counts && result.site_counts.unassigned);
    wearerSiteUnassigned = Number.isFinite(raw) && raw > 0 ? raw : 0;
    wearerSiteCountsLoaded = true;
    syncWearerSitePicker();
    const pop = $('#wearer-site-pop');
    if (pop && !pop.hidden) renderWearerSiteOptions();
  }

  function wearerListSiteId() {
    if (wearerSiteId) return wearerSiteId;
    const sites = customerSites();
    if (sites.length) return String(sites[0].id);
    return WEARER_UNASSIGNED_SITE;
  }

  function selectWearerSite(nextId) {
    if (!nextId || nextId === wearerSiteId) return;
    wearerSiteId = nextId;
    resetWearerDepartmentFilter();
    page = 1;
    selectedWearerId = null;
    selectedWearer = null;
    activeLoans = [];
    renderUniformsPanel();
    syncWearerSitePicker();
    syncWearerDepartmentPicker();
    refresh();
  }

  function resetWearerDepartmentFilter() {
    wearerDepartment = WEARER_DEPARTMENT_ALL;
    wearerDepartments = [];
    wearerDepartmentUnassigned = 0;
    wearerDepartmentTouched = false;
    const pop = $('#wearer-department-pop');
    if (pop) pop.hidden = true;
    const search = $('#wearer-department-search');
    if (search) search.value = '';
  }

  function wearerDepartmentChoices() {
    const choices = [];
    (wearerDepartments || []).forEach((name) => {
      const label = String(name || '').trim();
      if (label) choices.push({ id: label, name: label });
    });
    if (wearerDepartmentUnassigned >= 1) choices.push({ id: WEARER_DEPARTMENT_EMPTY, name: '未設定' });
    choices.push({ id: WEARER_DEPARTMENT_ALL, name: 'すべて' });
    return choices;
  }

  function wearerDepartmentButtonName() {
    if (!wearerDepartment || wearerDepartment === WEARER_DEPARTMENT_ALL) return 'すべて';
    if (wearerDepartment === WEARER_DEPARTMENT_EMPTY) return '未設定';
    return wearerDepartment;
  }

  function wearerListDepartment() {
    return wearerDepartment || WEARER_DEPARTMENT_ALL;
  }

  function syncWearerDepartmentPicker() {
    const wrap = $('#wearer-department-wrap');
    const btn = $('#wearer-department-btn');
    const pop = $('#wearer-department-pop');
    if (!wrap) return;
    const show = (tab === 'uniforms' || tab === 'wearers_roster') && !!selectedCustomerId && !$('#ledger').hidden;
    wrap.hidden = !show;
    if (!show) {
      if (pop) pop.hidden = true;
      if (btn) btn.setAttribute('aria-expanded', 'false');
      return;
    }
    if (btn) {
      btn.textContent = '部署：' + wearerDepartmentButtonName() + ' ▾';
      btn.setAttribute('aria-expanded', pop && !pop.hidden ? 'true' : 'false');
    }
  }

  function renderWearerDepartmentOptions() {
    const box = $('#wearer-department-options');
    const input = $('#wearer-department-search');
    if (!box) return;
    const term = normalize(input?.value || '');
    const choices = wearerDepartmentChoices().filter((c) => !term || normalize(c.name).includes(term));
    box.innerHTML = choices.length
      ? choices.map((c) =>
        `<div role="option" data-wearer-department="${esc(c.id)}" aria-selected="${c.id === wearerDepartment}">${esc(c.name)}</div>`
      ).join('')
      : '<div class="customer-no-match" role="status">一致する部署がありません</div>';
  }

  function setWearerDepartmentPop(open) {
    const pop = $('#wearer-department-pop');
    const btn = $('#wearer-department-btn');
    if (!pop) return;
    if (open) setWearerSitePop(false);
    pop.hidden = !open;
    if (btn) btn.setAttribute('aria-expanded', open ? 'true' : 'false');
    if (open) {
      const search = $('#wearer-department-search');
      if (search) search.value = '';
      renderWearerDepartmentOptions();
      search?.focus();
    }
  }

  function rememberWearerDepartmentCandidates(result) {
    const names = Array.isArray(result && result.departments) ? result.departments : [];
    wearerDepartments = names.map((name) => String(name || '').trim()).filter(Boolean);
    const raw = Number(result && result.department_unassigned_count);
    wearerDepartmentUnassigned = Number.isFinite(raw) && raw > 0 ? raw : 0;
    syncWearerDepartmentPicker();
    const pop = $('#wearer-department-pop');
    if (pop && !pop.hidden) renderWearerDepartmentOptions();
  }

  function fallbackWearerDepartment() {
    if (wearerDepartments.length) return wearerDepartments[0];
    if (wearerDepartmentUnassigned >= 1) return WEARER_DEPARTMENT_EMPTY;
    return WEARER_DEPARTMENT_ALL;
  }

  function wearerDepartmentAvailable(id) {
    const selected = id || WEARER_DEPARTMENT_ALL;
    if (selected === WEARER_DEPARTMENT_ALL) return true;
    if (selected === WEARER_DEPARTMENT_EMPTY) return wearerDepartmentUnassigned >= 1;
    return wearerDepartments.includes(selected);
  }

  function reconcileWearerDepartmentSelection() {
    const fallback = fallbackWearerDepartment();
    if (!wearerDepartmentTouched) {
      if (wearerDepartment === fallback) return false;
      wearerDepartment = fallback;
      page = 1;
      syncWearerDepartmentPicker();
      return true;
    }
    if (wearerDepartmentAvailable(wearerDepartment)) return false;
    wearerDepartment = fallback;
    page = 1;
    syncWearerDepartmentPicker();
    return true;
  }

  function wearerMatchesDepartmentFilter(wearer) {
    if (!wearer) return false;
    const selected = wearerListDepartment();
    if (selected === WEARER_DEPARTMENT_ALL) return true;
    const dept = String(wearer.department || '').trim();
    if (selected === WEARER_DEPARTMENT_EMPTY) return !dept;
    return dept === selected;
  }

  async function selectWearerDepartment(nextId) {
    const next = nextId || WEARER_DEPARTMENT_ALL;
    wearerDepartmentTouched = true;
    if (next === wearerDepartment) return;
    wearerDepartment = next;
    page = 1;
    syncWearerDepartmentPicker();
    await refresh();
    if (selectedWearerId && (!selectedWearer || !wearerMatchesDepartmentFilter(selectedWearer)
      || !rows.some((r) => Number(r.id) === Number(selectedWearerId)))) {
      selectedWearerId = null;
      selectedWearer = null;
      activeLoans = [];
      renderUniformsPanel();
      const current = ++ticket;
      try {
        await refreshUniformsExtras(current);
      } catch (e) {
        if (current === ticket) error(e);
      }
    }
  }

  function syncWorkspaceChrome() {
    const hasCustomer = !!selectedCustomerId;
    const importing = showImport();
    const uniformsPage = pageMode === 'uniforms';
    const rosterPage = pageMode === 'wearers';
    const transferPage = isTransferPage();
    const rentalFeesPage = isRentalFeesPage();
    const deliveryViewPage = isRentalFeesPage();
    const wearerWorkspace = uniformsPage || rosterPage;
    const transferBox = $('#transfer-workspace');
    if (transferBox) transferBox.hidden = !transferPage || importing;
    const workspace = $('#customer-workspace');
    if (workspace) workspace.hidden = importing || transferPage;
    const empty = $('#customer-empty');
    if (empty) empty.hidden = hasCustomer || transferPage;
    const selectedBox = $('#customer-selected');
    if (selectedBox) selectedBox.hidden = !hasCustomer;
    const legacyBox = $('#legacy-import');
    if (legacyBox) legacyBox.hidden = !importing;
    const legacyMenu = $('#menu-legacy-import');
    if (legacyMenu) {
      legacyMenu.hidden = !catalog.canImport;
      legacyMenu.classList.toggle('active', importing);
      if (importing) legacyMenu.setAttribute('aria-current', 'page');
      else legacyMenu.removeAttribute('aria-current');
    }
    const resetOpen = $('#wearer-reset-open');
    if (resetOpen) resetOpen.hidden = !catalog.canImport;
    const customerNav = $('#customer-nav');
    if (customerNav) customerNav.hidden = false;
    syncMenuCustomerButton();
    const customerBanner = document.querySelector('.customer-banner');
    if (customerBanner) customerBanner.hidden = uniformsPage;
    if (hasCustomer) {
      const customer = selectedCustomer();
      if (customer) {
        $('#customer-name').textContent = customer.name;
        const tradesEl = $('#customer-trades');
        if (tradesEl) { tradesEl.hidden = true; tradesEl.textContent = ''; }
      }
    }
    syncSharedContractLink();
    if (wearerWorkspace) {
      const shared = $('#shared-contracts-open');
      if (shared) shared.hidden = true;
    }
    syncNavLinks();
    syncPageIdentity();
    if (transferPage) syncTransferKindTabs();
    syncTransferProcessChrome();
    syncBarcodeTransferPanel();
    document.querySelectorAll('.rental-menu [data-tab]').forEach((b) => {
      const active = !importing && (wearerWorkspace ? b.dataset.tab === tab : b.dataset.tab === tab);
      b.classList.toggle('active', active);
      if (active) b.setAttribute('aria-current', 'page');
      else b.removeAttribute('aria-current');
    });
    const showHome = hasCustomer && !wearerWorkspace && !transferPage && !rentalFeesPage && !deliveryViewPage && tab === 'home';
    const showLedger = hasCustomer && !transferPage && !rentalFeesPage && !deliveryViewPage && (wearerWorkspace || tab !== 'home');
    syncExchangePendingPanel();
    const rentalFeesBox = $('#rental-fees');
    if (rentalFeesBox) rentalFeesBox.hidden = !hasCustomer || !rentalFeesPage;
    const deliveryViewBox = $('#delivery-view');
    if (deliveryViewBox) deliveryViewBox.hidden = !hasCustomer || !rentalFeesPage;
    const invoiceBox = $('#rental-invoice');
    if (invoiceBox) invoiceBox.hidden = !hasCustomer || !rentalFeesPage || !rentalFeesHasSite();
    syncRentalFeeCustomersChrome();
    $('#home').hidden = !showHome;
    $('#ledger').hidden = !showLedger;
    if (showLedger) {
      $('#ledger-title').textContent = titles[tab];
      $('#ledger-description').textContent = descriptions[tab];
      $('#create').textContent = tab === 'uniforms' ? '着用者を登録' : titles[tab].replace('台帳', '') + 'を登録';
      $('#create').hidden = rosterPage || !catalog.canWrite;
      const states = {
        uniforms: ['在籍', '休止', '退職'],
        wearers_roster: ['在籍', '休止', '退職']
      }[tab] || [];
      const currentStatus = $('#status').value;
      $('#status').innerHTML = '<option value="">すべて</option>' + states.map((x) => `<option>${x}</option>`).join('');
      if (wearerListDefaultsPending && states.includes('在籍')) $('#status').value = '在籍';
      else if (states.includes(currentStatus)) $('#status').value = currentStatus;
      wearerListDefaultsPending = false;
      $('#status').disabled = !states.length;
      $('#search').disabled = false;
    }
    syncStructurePanel();
    syncUniformsChrome();
    syncWearerRosterChrome();
    syncUnitsPrintBar();
    syncWearerSitePicker();
    syncWearerDepartmentPicker();
    syncRentalFeesSitePicker();
    syncDeliveryViewSitePicker();
  }

  async function refresh() {
    clearWearerViewCache();
    const current = ++ticket;
    const cacheGen = tabViewCacheGen;
    const cacheKey = tabViewCacheKey();
    const cached = cacheKey ? tabViewCache.get(cacheKey) : null;
    if (cached && restoreTabView(cached)) {
      tabViewStale = true;
      syncInvoiceActionLock();
    } else {
      if (isRentalFeesPage() && rentalInvoiceState) {
        tabViewStale = true;
      } else {
        tabViewStale = false;
      }
      syncInvoiceActionLock();
      if (tab === 'wearers_roster') {
        rosterRows = [];
        rosterProducts = [];
        renderWearerRoster();
      } else if (isTransferPage()) {
        transferListRows = [];
        renderTransferList();
      } else if (isRentalFeesPage() && rentalFeesHasSite()) {
        rentalFeesState = null;
        deliveryViewState = null;
        rentalInvoiceState = null;
        renderRentalFees();
        renderDeliveryView();
        renderRentalInvoice();
      }
    }
    const structureJob = structureVisible()
      ? renderStructure(current, selectedCustomerId)
      : Promise.resolve();
    if (!bootError) clearError();
    try {
      if (isTransferPage()) {
        takeBootHomeSummary(null);
        await Promise.all([refreshTransferList(current), refreshTransferProcess(current)]);
        await structureJob;
        if (current === ticket) {
          tabViewStale = false;
          syncInvoiceActionLock();
          rememberTabView(tabViewCacheKey(), cacheGen);
        }
        return;
      }
      if (isRentalFeesPage()) {
        takeBootHomeSummary(null);
        if (selectedCustomerId) {
          syncRentalFeesSitePicker();
          await Promise.all([
            refreshRentalFees(current),
            refreshDeliveryView(current),
            refreshRentalInvoice(current),
          ]);
        }
        if (rentalFeeCustomersOpen) await refreshRentalFeeCustomers(current);
        await structureJob;
        if (current === ticket && cacheGen === tabViewCacheGen) {
          tabViewStale = false;
          syncInvoiceActionLock();
          rememberFeesTabIfReady(cacheGen);
        }
        if (location.hash === '#delivery-view') {
          const box = $('#delivery-view');
          if (box && typeof box.scrollIntoView === 'function') box.scrollIntoView({ block: 'start' });
        }
        return;
      }
      if (!selectedCustomerId) {
        takeBootHomeSummary(null);
        await loadExchangePending(current);
        try { await loadIdcodeSkipped('', current); } catch (e) {
          if (current !== ticket) return;
          idcodeSkippedTotal = 0;
          syncIdcodeSkippedButton();
        }
        await structureJob;
        return;
      }
      if (tab === 'home') {
        const keepAllCategoryKey = structureView === 'all' ? structureAllCategoryKey : null;
        const keepCategory = !!selectedCustomerId && (structureView === 'category' || !!keepAllCategoryKey);
        resetStructureSiteSummary();
        if (cached && cached.kind === 'home') {
          if (cached.companySummaryCache) companySummaryCache = cached.companySummaryCache;
          if (cached.siteSummaryCache) siteSummaryCache = cached.siteSummaryCache;
        }
        if (!keepCategory) {
          const s = takeBootHomeSummary(selectedCustomerId) || await records('summary');
          if (current === ticket) {
            companySummaryCache = s;
            renderSummary($('#summary'), s);
            bindSummaryAlertCards();
          }
        } else {
          takeBootHomeSummary(null);
        }
        await structureJob;
        if (keepCategory && current === ticket && Number(selectedCustomerId)) {
          if (keepAllCategoryKey) {
            const cats = structureCategories(structureCache?.nodes || []);
            if (!cats.some((c) => c.key === keepAllCategoryKey)) {
              structureAllCategoryKey = null;
              await showCompanySummary();
            } else {
              await showCategorySummary(keepAllCategoryKey);
            }
          } else {
            await showCategorySummary();
          }
        }
        if (current === ticket) prefetchSiteSummaries(current, selectedCustomerId);
        if (current === ticket) {
          tabViewStale = false;
          rememberTabView(tabViewCacheKey(), cacheGen);
        }
        return;
      }
      takeBootHomeSummary(null);
      if (tab === 'wearers_roster') {
        const query = new URLSearchParams({
          customer_id: String(cid()),
          q: $('#search').value,
          status: $('#status').value,
          site_id: wearerListSiteId(),
          department: wearerListDepartment()
        });
        const result = await api('/api/rental/wearer_roster?' + query);
        if (current !== ticket) return;
        rememberWearerSiteCounts(result);
        rememberWearerDepartmentCandidates(result);
        if (reconcileWearerDepartmentSelection()) {
          if (current === ticket) await refresh();
          return;
        }
        rosterRows = result.rows || [];
        rosterProducts = result.products || [];
        total = result.total || rosterRows.length;
        renderWearerRoster();
        $('#result-count').textContent = total.toLocaleString() + '件';
        await structureJob;
        if (current === ticket) {
          tabViewStale = false;
          rememberTabView(tabViewCacheKey(), cacheGen);
        }
        return;
      }
      const entity = ledgerEntity();
      const query = { page, q: $('#search').value, status: $('#status').value };
      if (tab === 'uniforms') {
        query.site_id = wearerListSiteId();
        query.department = wearerListDepartment();
        if (uniformsWearerSort.key) {
          query.all = 1;
          delete query.page;
        }
      }
      const uniformsSide = tab === 'uniforms'
        ? Promise.all([
          loadExchangePending(current),
          loadIdcodeSkipped('', current).catch(() => {
            if (current !== ticket) return;
            idcodeSkippedTotal = 0;
            syncIdcodeSkippedButton();
          }),
        ])
        : null;
      const result = await records(entity, query);
      if (current !== ticket) return;
      if (entity === 'wearers') {
        rememberWearerSiteCounts(result);
        rememberWearerDepartmentCandidates(result);
        if (reconcileWearerDepartmentSelection()) {
          if (current === ticket) await refresh();
          return;
        }
      }
      total = result.total;
      if (tab === 'uniforms' && uniformsWearerSort.key) {
        const sorted = sortUniformWearerRows(result.rows || []);
        total = sorted.length;
        rows = sorted.slice((page - 1) * 50, page * 50);
      } else {
        rows = result.rows;
      }
      renderRows();
      $('#result-count').textContent = total.toLocaleString() + '件';
      $('#page-label').textContent = page + ' / ' + Math.max(1, Math.ceil(total / 50));
      $('#prev').disabled = page <= 1;
      $('#next').disabled = page * 50 >= total;
      if (tab === 'uniforms') {
        await refreshUniformsExtras(current);
        if (uniformsSide) await uniformsSide;
      }
      await structureJob;
    } catch (e) {
      if (current === ticket) error(e);
      await structureJob;
    } finally {
      if (current === ticket) ensureStructureVisibleAndLoaded();
    }
  }

  function resetWorkspaceQueryState({ keepWearerDepartment = false } = {}) {
    clearWearerViewCache();
    selectedWearerId = null;
    selectedWearer = null;
    activeLoans = [];
    uniformStatusTab = 'in_use';
    unassignedUnits = [];
    unitPool = [];
    idcodeSkippedTotal = 0;
    page = 1;
    if ($('#search')) $('#search').value = '';
    const pop = $('#wearer-site-pop');
    if (pop) pop.hidden = true;
    const siteSearch = $('#wearer-site-search');
    if (siteSearch) siteSearch.value = '';
    if (!keepWearerDepartment) resetWearerDepartmentFilter();
    rosterRows = [];
    rosterProducts = [];
    rosterStatusTab = 'in_use';
    rosterDialogWearer = null;
    rosterDialogLoans = [];
    uniformsWearerSort = { key: '', dir: '' };
    uniformsLoanSort = { key: '', dir: '' };
    rosterSort = { key: '', dir: '' };
    rosterDialogSort = { key: '', dir: '' };
    rentalFeesSiteId = '';
    rentalFeesDepartment = 'all';
    rentalFeesDepartments = [];
    rentalFeesDepartmentUnassigned = 0;
    rentalFeesKind = 'レンタル';
    const feesPop = $('#rental-fees-site-pop');
    if (feesPop) feesPop.hidden = true;
    const feesDeptPop = $('#rental-fees-department-pop');
    if (feesDeptPop) feesDeptPop.hidden = true;
    deliveryViewSiteId = '';
    deliveryViewService = 'all';
    const deliveryPop = $('#delivery-view-site-pop');
    if (deliveryPop) deliveryPop.hidden = true;
    applySidePageFiltersFromLocation();
    if (tab === 'uniforms' || tab === 'wearers_roster') {
      assignDefaultWearerSite();
      wearerListDefaultsPending = true;
    } else if ($('#status')) {
      $('#status').value = '';
      wearerListDefaultsPending = false;
    }
  }

  function selectCustomer(id, nextTab = defaultTab(), { historyMode = 'push', keepImport = false } = {}) {
    const customer = catalog.customers.find((c) => c.id === Number(id));
    if (!customer) return false;
    if (editor?.entity && dirty && !confirmLeaveDirty()) return false;
    if (editor) {
      dirty = false;
      editor = null;
      if ($('#editor').open) $('#editor').close();
    }
    const customerChanged = selectedCustomerId !== customer.id;
    if (customerChanged) clearTabViewCache();
    selectedCustomerId = customer.id;
    if (!keepImport) importOpen = false;
    tab = normalizeTab(nextTab);
    resetWorkspaceQueryState();
    if (customerChanged) {
      clearBarcodeTransferQueue();
      resetStructureViewState();
      closeStructureContract();
      resetStructureSiteSummary();
    }
    writeLastCustomerId(customer.id);
    showBootError('');
    syncUrl(historyMode);
    syncWorkspaceChrome();
    if (!isTransferPage() && !isCustomerSidePage()) ensureCustomerContractMasters(customer.id);
    return refresh().then(() => true);
  }

  function changeTab(next, { historyMode = 'push' } = {}) {
    if (busy || !selectedCustomerId) return;
    next = normalizeTab(next);
    const closingImport = showImport();
    if (next === tab && !closingImport) {
      if (next === 'home') refresh();
      return;
    }
    importOpen = false;
    const tabChanged = next !== tab;
    tab = next;
    if (tabChanged) resetWorkspaceQueryState({ keepWearerDepartment: true });
    syncUrl(historyMode);
    syncWorkspaceChrome();
    if (tab === 'home') ensureCustomerContractMasters(selectedCustomerId);
    refresh();
  }

  function switchPageMode(nextMode) {
    const next = nextMode === 'uniforms' || nextMode === 'wearers' || nextMode === 'transfer_schedules' || nextMode === 'transfers' || nextMode === 'rental_fees' || nextMode === 'delivery_view'
      ? (nextMode === 'delivery_view' ? 'rental_fees' : nextMode)
      : 'overview';
    const modeChanged = pageMode !== next;
    pageMode = next;
    tab = defaultTab();
    importOpen = false;
    if (modeChanged) resetWorkspaceQueryState({ keepWearerDepartment: true });
    paintCachedStructure();
    syncUrl('push');
    syncWorkspaceChrome();
    if (pageMode === 'overview') ensureCustomerContractMasters(selectedCustomerId);
    refresh();
  }

  function applyLocationFromUrl() {
    pageMode = pageModeFromLocation();
    if (!catalog?.customers) return;
    const { customerId, tab: nextTab, importing } = locationIntent();
    const nextImport = importing && !!catalog.canImport;
    if (!customerId) {
      if (editor?.entity && dirty && !confirmLeaveDirty()) return;
      if (editor) {
        dirty = false;
        editor = null;
        if ($('#editor').open) $('#editor').close();
      }
      selectedCustomerId = null;
      clearTabViewCache();
      clearBarcodeTransferQueue();
      importOpen = nextImport;
      tab = defaultTab();
      resetWorkspaceQueryState();
      resetStructureViewState();
      closeStructureContract();
      resetStructureSiteSummary();
      showBootError('');
      syncWorkspaceChrome();
      refresh();
      return;
    }
    if (!catalog.customers.some((c) => c.id === customerId)) {
      selectedCustomerId = null;
      clearTabViewCache();
      clearBarcodeTransferQueue();
      importOpen = nextImport;
      tab = defaultTab();
      resetWorkspaceQueryState();
      resetStructureViewState();
      closeStructureContract();
      resetStructureSiteSummary();
      showBootError('指定された顧客を開けません。一覧から選び直してください。');
      syncWorkspaceChrome();
      refresh();
      return;
    }
    if (editor?.entity && dirty && !confirmLeaveDirty()) return;
    if (editor) {
      dirty = false;
      editor = null;
      if ($('#editor').open) $('#editor').close();
    }
    const customerChanged = selectedCustomerId !== customerId;
    if (customerChanged) clearTabViewCache();
    selectedCustomerId = customerId;
    importOpen = nextImport;
    tab = nextTab;
    resetWorkspaceQueryState();
    if (customerChanged) {
      clearBarcodeTransferQueue();
      resetStructureViewState();
      closeStructureContract();
      resetStructureSiteSummary();
    }
    showBootError('');
    paintCachedStructure();
    syncWorkspaceChrome();
    ensureCustomerContractMasters(customerId);
    refresh();
  }

  function wearerListSub(r) {
    const bits = [];
    if (r.department) bits.push(esc(r.department));
    if (r.employee_code) bits.push('管理番号 ' + esc(r.employee_code));
    if (r.staff_code) bits.push('社員番号 ' + esc(r.staff_code));
    return bits.length ? '<small>' + bits.join(' / ') + '</small>' : '';
  }

  function sortStateFor(list) {
    if (list === 'uniforms-wearer') return uniformsWearerSort;
    if (list === 'uniforms-loan') return uniformsLoanSort;
    if (list === 'roster') return rosterSort;
    if (list === 'roster-dialog') return rosterDialogSort;
    return { key: '', dir: '' };
  }

  function sortHeadHtml(list, key, label, extraClass = '', extraAttrs = '') {
    const state = sortStateFor(list);
    const active = state.key === key;
    const aria = !active ? 'none' : (state.dir === 'desc' ? 'descending' : 'ascending');
    const cls = ['sort-head', extraClass, active ? 'is-sorted' : ''].filter(Boolean).join(' ');
    return `<th class="${cls}" data-sort-list="${esc(list)}" data-sort-key="${esc(key)}" aria-sort="${aria}" tabindex="0"${extraAttrs}>${label}</th>`;
  }

  function isBlankSortValue(value) {
    if (value == null) return true;
    if (typeof value === 'number') return !Number.isFinite(value);
    return String(value).trim() === '';
  }

  function wearerNameSortReading(row) {
    const stored = String(row?.sort_reading || '').trim();
    if (stored) return stored;
    return String(row?.kana || '').trim();
  }

  function naturalSortParts(value) {
    return String(value || '').trim().split(/(\d+(?:\.\d+)?)/).filter(Boolean).map((part) => (
      /^\d/.test(part) ? [0, Number(part)] : [1, part.toLocaleLowerCase('ja')]
    ));
  }

  function compareNaturalText(a, b) {
    const left = naturalSortParts(a);
    const right = naturalSortParts(b);
    const n = Math.max(left.length, right.length);
    for (let i = 0; i < n; i++) {
      if (!left[i]) return -1;
      if (!right[i]) return 1;
      if (left[i][0] !== right[i][0]) return left[i][0] - right[i][0];
      if (left[i][1] < right[i][1]) return -1;
      if (left[i][1] > right[i][1]) return 1;
    }
    return 0;
  }

  function compareSortValues(a, b, kind) {
    if (kind === 'number') return Number(a) - Number(b);
    if (kind === 'date') return String(a).localeCompare(String(b));
    if (kind === 'size') return compareNaturalText(a, b);
    if (kind === 'reading') {
      const reading = String(a.reading || '').localeCompare(String(b.reading || ''), 'ja');
      if (reading) return reading;
      const name = String(a.name || '').localeCompare(String(b.name || ''), 'ja');
      if (name) return name;
      return (Number(a.id) || 0) - (Number(b.id) || 0);
    }
    return String(a).localeCompare(String(b), 'ja');
  }

  function sortedCopy(rows, getter, kind, dir) {
    return (rows || []).map((row, index) => ({ row, index })).sort((left, right) => {
      const a = getter(left.row);
      const b = getter(right.row);
      const aEmpty = kind === 'reading' ? isBlankSortValue(a.reading) : isBlankSortValue(a);
      const bEmpty = kind === 'reading' ? isBlankSortValue(b.reading) : isBlankSortValue(b);
      if (aEmpty && bEmpty) return left.index - right.index;
      if (aEmpty) return 1;
      if (bEmpty) return -1;
      const cmp = compareSortValues(a, b, kind);
      if (cmp) return dir === 'desc' ? -cmp : cmp;
      return left.index - right.index;
    }).map((item) => item.row);
  }

  function loanProductSortName(loan) {
    return uniformListProductName(loan.customer_product_id, loan.product_id, loan.contract_display_name, loan.custom_item_name);
  }

  function loanServiceType(loan) {
    return loan.contract_service_type || loan.issued_snapshot?.contract?.service_type || '';
  }

  function sortUniformWearerRows(list) {
    if (!uniformsWearerSort.key) return list || [];
    if (uniformsWearerSort.key === 'name') {
      return sortedCopy(list, (row) => ({
        reading: wearerNameSortReading(row),
        name: row.name || '',
        id: row.id,
      }), 'reading', uniformsWearerSort.dir);
    }
    if (uniformsWearerSort.key === 'count') {
      return sortedCopy(list, (row) => row.loan_count, 'number', uniformsWearerSort.dir);
    }
    return sortedCopy(list, (row) => row.status || '', 'text', uniformsWearerSort.dir);
  }

  function loanFactoryFlagLabel(loan) {
    return (loan && loan.factory_flag) || '履歴無し';
  }

  function sortLoanRows(list, sortState, productNameOf) {
    if (!sortState.key) return list || [];
    const dir = sortState.dir;
    if (sortState.key === 'barcode') return sortedCopy(list, (row) => row.barcode || '', 'text', dir);
    if (sortState.key === 'product') return sortedCopy(list, (row) => productNameOf(row), 'text', dir);
    if (sortState.key === 'size') return sortedCopy(list, (row) => row.size || '', 'size', dir);
    if (sortState.key === 'kind') return sortedCopy(list, (row) => loanServiceType(row), 'text', dir);
    if (sortState.key === 'wash') return sortedCopy(list, (row) => (row.wash_count == null ? 0 : row.wash_count), 'number', dir);
    if (sortState.key === 'inseam') return sortedCopy(list, (row) => (isBlankSortValue(row.inseam_cm) ? '' : row.inseam_cm), 'number', dir);
    if (sortState.key === 'branch') return sortedCopy(list, (row) => row.branch_no || '', 'text', dir);
    if (sortState.key === 'relabel') return sortedCopy(list, (row) => (row.relabel_needed ? 'あり' : 'なし'), 'text', dir);
    if (sortState.key === 'issued') return sortedCopy(list, (row) => row.issued_date || '', 'date', dir);
    if (sortState.key === 'returned') return sortedCopy(list, (row) => row.returned_date || '', 'date', dir);
    return list || [];
  }

  function rosterItemFor(row, productKey) {
    return (row.items || []).find((item) => item.key === productKey) || null;
  }

  function sortRosterRows(list) {
    if (!rosterSort.key) return list || [];
    const dir = rosterSort.dir;
    if (rosterSort.key === 'name') {
      return sortedCopy(list, (row) => ({
        reading: wearerNameSortReading(row),
        name: row.name || '',
        id: row.id,
      }), 'reading', dir);
    }
    if (rosterSort.key === 'status') return sortedCopy(list, (row) => row.status || '', 'text', dir);
    if (rosterSort.key === 'contracts') {
      return sortedCopy(list, (row) => {
        const label = rosterContractLabel(row);
        return label === '未設定' ? '' : label;
      }, 'text', dir);
    }
    if (rosterSort.key.startsWith('size:')) {
      const productKey = rosterSort.key.slice(5);
      return sortedCopy(list, (row) => rosterItemFor(row, productKey)?.size_label || '', 'size', dir);
    }
    if (rosterSort.key.startsWith('count:')) {
      const productKey = rosterSort.key.slice(6);
      return sortedCopy(list, (row) => {
        const item = rosterItemFor(row, productKey);
        return item ? item.count : '';
      }, 'number', dir);
    }
    return list || [];
  }

  function applyListSort(list, key) {
    const state = sortStateFor(list);
    if (!state || !key) return;
    if (state.key === key) state.dir = state.dir === 'asc' ? 'desc' : 'asc';
    else {
      state.key = key;
      state.dir = 'asc';
    }
    if (list === 'uniforms-wearer') {
      page = 1;
      refresh();
      return;
    }
    if (list === 'uniforms-loan') {
      renderUniformsPanel();
      return;
    }
    if (list === 'roster') {
      renderWearerRoster();
      return;
    }
    if (list === 'roster-dialog') renderWearerRosterDialog();
  }

  function renderRows() {
    const scroller = document.querySelector('.wearers-list .table-wrap');
    const scrollTop = scroller ? scroller.scrollTop : 0;
    $('#head').innerHTML = '<tr>'
      + sortHeadHtml('uniforms-wearer', 'name', '着用者', 'wearer-name')
      + sortHeadHtml('uniforms-wearer', 'count', '枚数', 'wearer-count')
      + sortHeadHtml('uniforms-wearer', 'status', '状態', 'wearer-status')
      + '</tr>';
    $('#rows').innerHTML = rows.length
      ? rows.map((r) => {
        const selected = selectedWearerId === r.id;
        return `<tr data-select-wearer="${r.id}" tabindex="0"${selected ? ' class="selected-wearer"' : ''} aria-selected="${selected ? 'true' : 'false'}">`
          + `<td class="wearer-name"><strong>${esc(r.name)}</strong>${wearerQtyMarksHtml(r)}${wearerListSub(r)}</td>`
          + `<td class="wearer-count">${esc(r.loan_count)}枚</td>`
          + `<td class="wearer-status">${esc(r.status)}</td></tr>`;
      }).join('')
      : `<tr><td colspan="3" class="empty">まだ登録がありません。${catalog.canWrite ? '右上の登録ボタンから始められます。' : ''}</td></tr>`;
    if (scroller) scroller.scrollTop = scrollTop;
    syncUnitsPrintBar();
  }

  function paintWearerSelection() {
    document.querySelectorAll('#rows tr[data-select-wearer]').forEach((tr) => {
      const on = Number(tr.getAttribute('data-select-wearer')) === selectedWearerId;
      tr.classList.toggle('selected-wearer', on);
      tr.setAttribute('aria-selected', on ? 'true' : 'false');
    });
  }

  function selectWearer(id) {
    const next = Number(id);
    if (!next) return;
    const scroller = document.querySelector('.wearers-list .table-wrap');
    const scrollTop = scroller ? scroller.scrollTop : 0;
    selectedWearerId = next;
    uniformStatusTab = 'in_use';
    paintWearerSelection();
    if (scroller) scroller.scrollTop = scrollTop;
    const cached = cachedWearerView(next);
    if (cached) applyUniformsWearerView(cached);
    else {
      const listed = listedUniformsWearer(next);
      if (wearerHasPanelInfo(listed)) showUniformsWearerPreview(listed);
      else showUniformsLoansLoading();
    }
    const current = ++ticket;
    refreshUniformsExtras(current).catch((e) => {
      if (current === ticket) error(e);
    }).finally(() => {
      if (scroller) scroller.scrollTop = scrollTop;
    });
  }

  function loanStatusKind(loan) {
    if (loan && loan.returned_date) return 'returned';
    if (loan && loan.unreturned) return 'unreturned';
    return 'in_use';
  }

  function loanReturnLabel(loan) {
    return loan && loan.relation_type === '着用登録' ? '着用解除' : '返却';
  }

  function findLoanById(id) {
    const ident = Number(id);
    return (activeLoans || []).find((x) => Number(x.id) === ident)
      || (rosterDialogLoans || []).find((x) => Number(x.id) === ident)
      || (detail && detail.entity === 'loans' && Number(detail.row?.id) === ident ? detail.row : null)
      || null;
  }

  function loanReturnConfirmMessage(loan) {
    const unassign = loan && loan.relation_type === '着用登録';
    if (loanStatusKind(loan) === 'unreturned') {
      return unassign
        ? 'このバーコードの着用解除を確定して返却済にしますか？'
        : 'このバーコードを返却済にしますか？';
    }
    return unassign
      ? 'このバーコードの着用を解除して未返却にしますか？'
      : 'このバーコードを未返却にしますか？';
  }

  function selectedUniformLoansFromChecks() {
    const ids = new Set([...document.querySelectorAll('#uniforms-active [data-unit-check]:checked')].map((el) => Number(el.value)));
    return (activeLoans || []).filter((loan) => ids.has(Number(loan.unit_id)));
  }

  function batchReturnConfirmMessage(loans, kind) {
    const rows = Array.isArray(loans) ? loans : [];
    const returns = rows.filter((loan) => loan.relation_type !== '着用登録').length;
    const assigns = rows.filter((loan) => loan.relation_type === '着用登録').length;
    if (kind === 'unreturned') {
      if (returns && assigns) {
        return '返却' + returns + '件を返却済にし、着用登録' + assigns + '件の着用解除を確定して返却済にしますか？';
      }
      if (assigns) return assigns + '件のバーコードの着用解除を確定して返却済にしますか？';
      return returns + '件のバーコードを返却済にしますか？';
    }
    if (returns && assigns) {
      return '返却' + returns + '件を未返却にし、着用登録' + assigns + '件の着用を解除して未返却にしますか？';
    }
    if (assigns) return assigns + '件のバーコードの着用を解除して未返却にしますか？';
    return returns + '件のバーコードを未返却にしますか？';
  }

  function closeLoanReturnConfirm() {
    pendingReturnLoan = null;
    pendingBatchReturnLoans = null;
    pendingBatchReturnStatus = '';
    const dlg = $('#loan-return-confirm');
    if (dlg && dlg.open) dlg.close();
  }

  function openLoanReturnConfirm(loan) {
    if (!catalog.canWrite || !loan) return;
    if (loanStatusKind(loan) === 'returned') return;
    pendingReturnLoan = loan;
    pendingBatchReturnLoans = null;
    pendingBatchReturnStatus = '';
    const title = $('#loan-return-confirm-title');
    const message = $('#loan-return-confirm-message');
    const err = $('#loan-return-confirm-error');
    if (title) title.textContent = loanReturnLabel(loan);
    if (message) message.textContent = loanReturnConfirmMessage(loan);
    if (err) err.textContent = '';
    const dlg = $('#loan-return-confirm');
    if (dlg && !dlg.open) dlg.showModal();
  }

  function openBatchLoanReturnConfirm(loans, statusTab) {
    if (!catalog.canWrite || !loans || !loans.length) return;
    pendingReturnLoan = null;
    pendingBatchReturnLoans = loans.slice();
    const kind = statusTab || uniformStatusTab;
    pendingBatchReturnStatus = kind === 'unreturned' ? 'unreturned' : 'in_use';
    const title = $('#loan-return-confirm-title');
    const message = $('#loan-return-confirm-message');
    const err = $('#loan-return-confirm-error');
    if (title) title.textContent = 'まとめて返却';
    if (message) message.textContent = batchReturnConfirmMessage(pendingBatchReturnLoans, pendingBatchReturnStatus);
    if (err) err.textContent = '';
    const dlg = $('#loan-return-confirm');
    if (dlg && !dlg.open) dlg.showModal();
  }

  async function applyBatchLoanReturnConfirm() {
    const loans = pendingBatchReturnLoans;
    const expected = pendingBatchReturnStatus;
    if (!loans || !loans.length || busy) return;
    busy = true;
    const yes = $('#loan-return-confirm-yes');
    const no = $('#loan-return-confirm-no');
    if (yes) yes.disabled = true;
    if (no) no.disabled = true;
    const err = $('#loan-return-confirm-error');
    if (err) err.textContent = '';
    try {
      await api('/api/rental/unit_return_batch', {
        customer_id: cid(),
        expected_status: expected,
        items: loans.map((loan) => ({
          id: loan.id,
          version: loan.version,
          barcode: loan.barcode,
        })),
      });
      if (expected === 'in_use' && tab === 'uniforms') uniformStatusTab = 'unreturned';
      if (expected === 'in_use' && $('#wearer-roster-dialog')?.open) rosterStatusTab = 'unreturned';
      notice(expected === 'in_use' ? 'まとめて未返却にしました。' : 'まとめて返却済にしました。');
      const rosterOpen = !!$('#wearer-roster-dialog')?.open;
      const rosterWearerId = rosterDialogWearer && rosterDialogWearer.id;
      closeLoanReturnConfirm();
      await refresh();
      if (rosterOpen && rosterWearerId) {
        const view = await loadWearerView(rosterWearerId);
        rosterDialogWearer = view.wearer || rosterDialogWearer;
        rosterDialogLoans = view.loans || [];
        renderWearerRosterDialog();
        const dlg = $('#wearer-roster-dialog');
        if (dlg && !dlg.open) dlg.showModal();
      }
    } catch (e) {
      if (err) err.textContent = e.message || '処理できませんでした。';
      else error(e);
    } finally {
      busy = false;
      if (yes) yes.disabled = false;
      if (no) no.disabled = false;
    }
  }

  async function applyLoanReturnConfirm() {
    if (pendingBatchReturnLoans && pendingBatchReturnLoans.length) {
      await applyBatchLoanReturnConfirm();
      return;
    }
    const loan = pendingReturnLoan;
    if (!loan || busy) return;
    const kind = loanStatusKind(loan);
    if (kind === 'returned') {
      closeLoanReturnConfirm();
      return;
    }
    busy = true;
    const yes = $('#loan-return-confirm-yes');
    const no = $('#loan-return-confirm-no');
    if (yes) yes.disabled = true;
    if (no) no.disabled = true;
    const err = $('#loan-return-confirm-error');
    if (err) err.textContent = '';
    try {
      if (kind === 'in_use') {
        await api('/api/rental/save', {
          entity: 'loan',
          action: 'mark_unreturned',
          id: loan.id,
          version: loan.version,
        });
        if (tab === 'uniforms') uniformStatusTab = 'unreturned';
        if ($('#wearer-roster-dialog')?.open) rosterStatusTab = 'unreturned';
        notice(loan.relation_type === '着用登録' ? '着用を解除し、未返却にしました。' : '未返却にしました。');
      } else {
        await api('/api/rental/save', {
          entity: 'loan',
          action: loan.relation_type === '着用登録' ? 'unassign' : 'return',
          id: loan.id,
          version: loan.version,
          returned_date: today(),
          return_notes: '',
        });
        notice(loan.relation_type === '着用登録' ? '着用登録を解除しました。' : '返却を記録しました。');
      }
      const rosterOpen = !!$('#wearer-roster-dialog')?.open;
      const rosterWearerId = rosterDialogWearer && rosterDialogWearer.id;
      closeLoanReturnConfirm();
      await refresh();
      if (rosterOpen && rosterWearerId) {
        const view = await loadWearerView(rosterWearerId);
        rosterDialogWearer = view.wearer || rosterDialogWearer;
        rosterDialogLoans = view.loans || [];
        renderWearerRosterDialog();
        const dlg = $('#wearer-roster-dialog');
        if (dlg && !dlg.open) dlg.showModal();
      }
    } catch (e) {
      if (err) err.textContent = e.message || '処理できませんでした。';
      else error(e);
    } finally {
      busy = false;
      if (yes) yes.disabled = false;
      if (no) no.disabled = false;
    }
  }

  function formatLoanTransferDate(value) {
    const matched = String(value || '').match(/^(\d{4})-(\d{2})-(\d{2})/);
    if (!matched) return String(value || '');
    return Number(matched[1]) + '/' + Number(matched[2]) + '/' + Number(matched[3]);
  }

  function loanTransferHistoryText(records) {
    const rows = Array.isArray(records) ? records : [];
    if (!rows.length) return 'なし';
    return rows.map((row) => {
      const date = formatLoanTransferDate(row.transfer_date);
      if (row.kind === 'unit') {
        const fromSite = row.from_site_name || '';
        const toSite = row.to_site_name || '';
        const sitesDiffer = !!(fromSite && toSite && fromSite !== toSite);
        const from = (row.from_wearer_name || '') + (sitesDiffer ? '（' + fromSite + '）' : '');
        const to = (row.to_wearer_name || '') + (sitesDiffer ? '（' + toSite + '）' : '');
        return date + ' ' + from + ' → ' + to;
      }
      return date + ' ' + (row.from_site_name || '—') + ' → ' + (row.to_site_name || '—');
    }).join(' → ');
  }

  function loansForStatusTab(kind) {
    return (activeLoans || []).filter((l) => loanStatusKind(l) === kind);
  }

  function applyUniformsWearerView(view) {
    selectedWearer = view && view.wearer ? view.wearer : null;
    if (!selectedWearer) {
      selectedWearerId = null;
      activeLoans = [];
    } else {
      activeLoans = view.loans || [];
    }
    unitPool = [
      ...activeLoans.map((l) => ({
        id: l.unit_id,
        asset_code: l.asset_code,
        barcode: l.barcode,
        customer_id: l.customer_id,
        customer_product_id: l.customer_product_id,
        product_id: l.product_id,
        size: l.size,
        inseam_cm: l.inseam_cm,
        wash_count: l.wash_count,
        branch_no: l.branch_no,
        relabel_needed: l.relabel_needed,
        ownership: l.issued_snapshot?.unit?.ownership,
        wearer_site_id: selectedWearer?.site_id || null,
        loan_id: l.id,
        contract_id: l.contract_id,
        contract_display_name: l.contract_display_name || l.custom_item_name || '',
        custom_item_key: l.custom_item_key || '',
        custom_item_name: l.custom_item_name || '',
        relation_type: l.relation_type,
        wearer_name: l.wearer_name,
        wearer_employee_code: selectedWearer?.employee_code || l.employee_code,
        name_label: selectedWearer?.name_label || l.wearer_name_label || '',
        wearer_department: selectedWearer?.department || ''
      }))
    ];
    renderUniformsPanel();
    renderUnassignedPanel();
    syncUnitsPrintBar();
  }

  async function refreshUniformsExtras(current) {
    unassignedUnits = [];
    if (selectedWearerId) {
      const cached = cachedWearerView(selectedWearerId);
      if (cached) {
        applyUniformsWearerView(cached);
        return;
      }
      const listed = listedUniformsWearer(selectedWearerId);
      if (wearerHasPanelInfo(listed)) showUniformsWearerPreview(listed);
      else showUniformsLoansLoading();
      const view = await loadWearerView(selectedWearerId);
      if (current !== ticket) return;
      applyUniformsWearerView(view);
      return;
    }
    selectedWearer = null;
    activeLoans = [];
    applyUniformsWearerView({ wearer: null, loans: [] });
  }

  function showUniformsWearerPreview(wearer) {
    selectedWearer = wearer;
    activeLoans = [];
    renderUniformsPanel({ loansPending: true });
  }

  function renderUniformsPanel({ loansPending = false } = {}) {
    const title = $('#uniforms-wearer-title');
    const meta = $('#uniforms-wearer-meta');
    const actions = $('#uniforms-wearer-actions');
    const active = $('#uniforms-active');
    const issue = $('#uniforms-issue');
    if (!title || !active) return;
    const tabs = $('#uniforms-status-tabs');
    if (!selectedWearer) {
      title.textContent = '着用者を選ぶと、使っている制服が表示されます';
      meta.textContent = '';
      actions.innerHTML = '';
      if (tabs) tabs.hidden = true;
      active.innerHTML = '<p class="empty muted">左の一覧から着用者をクリックしてください。</p>';
      selectedUniformLoanId = null;
      syncUniformReturnFlags();
      if (issue) { issue.hidden = true; issue.innerHTML = ''; }
      closeIssueNewDialog();
      syncIssueNewButton();
      return;
    }
    const w = selectedWearer;
    title.textContent = w.employee_code ? (w.name + '（' + w.employee_code + '）') : w.name;
    meta.textContent = [catalog.sites.find((s) => s.id === w.site_id)?.name, w.department, w.status]
      .filter(Boolean).join(' / ')
      + (w.employee_code ? ' · 管理番号 ' + w.employee_code : '')
      + (w.staff_code ? ' · 社員番号 ' + w.staff_code : '')
      + ' · 契約：' + ((w.contracts || []).map((k) => k.name).join('、') || '未設定')
      + ' · バーコード色 ' + colorLabel(w.effective_barcode_color, w.effective_barcode_color_source)
      + ' · ネーム色 ' + colorLabel(w.effective_name_color, w.effective_name_color_source);
    actions.innerHTML = (catalog.canWrite
      ? `<button type="button" data-edit-wearer="${w.id}">着用者を編集</button>`
        + `<button type="button" class="primary" id="issue-new-toggle">新規発行</button>`
      : '')
      + (w.status === '退職' ? '<span class="badge alert-badge">退職者の返却待ちを確認</span>' : '');
    syncIssueNewButton();
    if (loansPending) {
      if (tabs) tabs.hidden = true;
      active.innerHTML = '<p class="empty muted">読み込み中...</p>';
      if (issue) { issue.hidden = true; issue.innerHTML = ''; }
      closeIssueNewDialog();
      syncUnitsPrintBar();
      return;
    }
    const inUse = loansForStatusTab('in_use');
    const unreturned = loansForStatusTab('unreturned');
    const returned = loansForStatusTab('returned');
    if (tabs) {
      tabs.hidden = false;
      tabs.querySelectorAll('[data-uniform-status]').forEach((btn) => {
        const kind = btn.dataset.uniformStatus;
        const count = kind === 'unreturned' ? unreturned.length : kind === 'returned' ? returned.length : inUse.length;
        const label = kind === 'unreturned' ? '未返却' : kind === 'returned' ? '返却済' : '使用中';
        btn.textContent = label + '（' + count + '）';
        btn.classList.toggle('active', kind === uniformStatusTab);
      });
    }
    const visibleLoans = sortLoanRows(
      uniformStatusTab === 'unreturned' ? unreturned : uniformStatusTab === 'returned' ? returned : inUse,
      uniformsLoanSort,
      loanProductSortName,
    );
    const emptyText = uniformStatusTab === 'unreturned'
      ? '未返却の制服はありません。'
      : uniformStatusTab === 'returned'
        ? '返却済の制服はありません。'
        : 'いま使っている制服はありません。';
    active.innerHTML = visibleLoans.length
      ? `<table class="barcode-fit-table"><thead><tr><th></th>`
        + `<th>着用者</th>`
        + sortHeadHtml('uniforms-loan', 'barcode', 'バーコード')
        + sortHeadHtml('uniforms-loan', 'product', '商品')
        + sortHeadHtml('uniforms-loan', 'size', 'サイズ')
        + sortHeadHtml('uniforms-loan', 'kind', '区分')
        + `<th>状態</th>`
        + `<th></th></tr></thead><tbody>`
        + visibleLoans.map((l) => {
          const kind = loanStatusKind(l);
          const serviceType = l.contract_service_type || l.issued_snapshot?.contract?.service_type || '';
          const muted = kind === 'unreturned' || kind === 'returned';
          const statusBadge = kind === 'unreturned'
            ? '<span class="badge unreturned-badge">未返却</span>'
            : kind === 'returned'
              ? (l.unit_status === '廃棄' ? '<span class="badge discarded-badge">廃棄</span>' : '<span class="badge returned-badge">返却済</span>')
              : '';
          const selected = Number(selectedUniformLoanId) === Number(l.id);
          return `<tr class="${muted ? 'uniform-row-muted' : ''}${selected ? ' is-selected' : ''}" data-loan-row="${l.id}" tabindex="0">
            <td class="check-cell"><label class="unit-check"><input type="checkbox" data-unit-check value="${l.unit_id}" aria-label="選択"></label></td>
            <td class="barcode-wearer-name"><button type="button" class="wearer-name-link" data-wearer-detail="${esc(w.id)}">${esc(w.name)}</button></td>
            <td>${esc(l.barcode)}${statusBadge}</td>
            <td class="wrap">${esc(uniformListProductName(l.customer_product_id, l.product_id, l.contract_display_name, l.custom_item_name))}${l.relabel_needed ? '<small>ラベル替え</small>' : ''}${l.branch_no ? '<small>枝番 ' + esc(l.branch_no) + '</small>' : ''}</td>
            <td>${sizeWithBadge(l.size, l.customer_product_id, l.custom_item_key)}${inseamUnderSizeHtml(l.inseam_cm)}</td>
            <td><span class="badge">${esc(serviceType || '—')}</span></td>
            <td>${esc(loanFactoryFlagLabel(l))}</td>
            <td><button type="button" data-print-unit="${l.unit_id}">ラベル印刷</button></td>
          </tr>`;
        }).join('') + '</tbody></table>'
      : `<p class="empty muted">${emptyText}</p>`;
    syncUniformReturnFlags();
    if (issue) { issue.hidden = true; issue.innerHTML = ''; }
  }

  let selectedUniformLoanId = null;

  function syncUniformReturnFlags() {
    const box = $('#uniform-return-flags');
    if (!box) return;
    const loan = (activeLoans || []).find((item) => Number(item.id) === Number(selectedUniformLoanId));
    const show = tab === 'uniforms' && !!loan && !!catalog.canWrite;
    box.hidden = !show;
    if (!show) return;
    const kind = loanStatusKind(loan);
    const unreturnedBtn = $('#uniform-flag-unreturned');
    const returnedBtn = $('#uniform-flag-returned');
    if (unreturnedBtn) {
      unreturnedBtn.disabled = kind !== 'in_use';
      unreturnedBtn.setAttribute('aria-pressed', kind === 'unreturned' ? 'true' : 'false');
    }
    if (returnedBtn) {
      returnedBtn.disabled = kind !== 'unreturned';
      returnedBtn.setAttribute('aria-pressed', kind === 'returned' ? 'true' : 'false');
    }
  }

  function rosterContractLines(row) {
    const contracts = row?.contracts || [];
    if (!contracts.length) return ['未設定'];
    return contracts.map((k) => (k.name || '') + (k.service_type ? '（' + k.service_type + '）' : ''));
  }

  function rosterContractHtml(row) {
    return rosterContractLines(row).map((line) => `<span class="roster-contract-line">${esc(line)}</span>`).join('');
  }

  function rosterContractLabel(row) {
    return rosterContractLines(row).join('\n');
  }

  function syncWearerRosterChrome() {
    const rosterPage = tab === 'wearers_roster' && !!selectedCustomerId && !$('#ledger').hidden;
    const split = document.querySelector('.wearers-split');
    const panel = $('#wearers-roster-panel');
    const excel = $('#wearer-roster-excel');
    const feesExcel = $('#wearer-roster-fees-excel');
    const pagination = document.querySelector('.wearers-list .pagination');
    if (split) split.hidden = rosterPage;
    if (panel) panel.hidden = !rosterPage;
    if (excel) excel.hidden = !rosterPage;
    if (feesExcel) feesExcel.hidden = !rosterPage;
    if (pagination) pagination.hidden = rosterPage;
    syncWearerRosterBatchBar();
  }

  function selectedRosterWearersFromChecks() {
    const ids = new Set([...document.querySelectorAll('#wearers-roster-rows [data-roster-wearer-check]:checked')].map((el) => Number(el.value)));
    return (rosterRows || []).filter((row) => ids.has(Number(row.id)));
  }

  function syncWearerRosterBatchBar() {
    const bar = $('#wearers-roster-batch-bar');
    if (!bar) return;
    const rosterPage = tab === 'wearers_roster' && !!selectedCustomerId && !$('#ledger').hidden;
    const show = rosterPage && !!catalog.canWrite;
    bar.hidden = !show;
    if (!show) return;
    const n = document.querySelectorAll('#wearers-roster-rows [data-roster-wearer-check]:checked').length;
    const hint = $('#wearers-roster-batch-hint');
    if (hint) hint.textContent = n + '件選択中';
  }

  function selectedRosterDialogLoansFromChecks() {
    const ids = new Set([...document.querySelectorAll('#wearer-roster-dialog-loans [data-roster-loan-check]:checked')].map((el) => Number(el.value)));
    return (rosterDialogLoans || []).filter((loan) => ids.has(Number(loan.unit_id)));
  }

  function syncWearerRosterDialogBatchBar() {
    const bar = $('#wearer-roster-dialog-batch-bar');
    if (!bar) return;
    const show = !!catalog.canWrite && !!rosterDialogWearer;
    bar.hidden = !show;
    const transferBtn = $('#wearer-roster-batch-transfer');
    const returnBtn = $('#wearer-roster-batch-return');
    if (transferBtn) transferBtn.hidden = !show || rosterStatusTab !== 'in_use';
    if (returnBtn) returnBtn.hidden = !show || (rosterStatusTab !== 'in_use' && rosterStatusTab !== 'unreturned');
    if (!show) return;
    const n = document.querySelectorAll('#wearer-roster-dialog-loans [data-roster-loan-check]:checked').length;
    const hint = $('#wearer-roster-dialog-batch-hint');
    if (hint) hint.textContent = n + '件選択中';
  }

  function rosterProductCode(product) {
    return String(product?.code || '').trim();
  }

  function rosterProductHeadHtml(product, index, groupClass) {
    const name = esc(product?.name || '');
    const code = rosterProductCode(product);
    let codeHtml = '';
    if (code) {
      const href = '/?module=stock&customerId=' + encodeURIComponent(String(selectedCustomerId || ''))
        + '&code=' + encodeURIComponent(code);
      codeHtml = '<a class="roster-product-code" href="' + esc(href) + '" target="_blank" rel="noopener noreferrer">'
        + esc(code) + '</a>';
    }
    return '<th colspan="2" class="roster-product-group' + groupClass(index) + '">'
      + '<span class="roster-product-name">' + name + '</span>'
      + codeHtml
      + '</th>';
  }

  function rosterInseamHtml(row, productKey) {
    const selectedKey = String(row?.inseam_product_key || '');
    if (!selectedKey || selectedKey !== String(productKey || '')) return '';
    const formatted = formatInseamCm(row?.inseam_cm);
    return formatted ? '<small class="roster-inseam">' + esc(formatted) + '</small>' : '';
  }

  function todayIsoDate() {
    const now = new Date();
    const month = String(now.getMonth() + 1).padStart(2, '0');
    const day = String(now.getDate()).padStart(2, '0');
    return now.getFullYear() + '-' + month + '-' + day;
  }

  function formatLeaveSchedule(iso) {
    const matched = String(iso || '').match(/^(\d{4})-(\d{2})-(\d{2})$/);
    if (!matched) return '';
    return Number(matched[2]) + '/' + Number(matched[3]) + ' 退社予定';
  }

  function formatTransferSchedule(iso) {
    const matched = String(iso || '').match(/^(\d{4})-(\d{2})-(\d{2})$/);
    if (!matched) return '';
    return Number(matched[2]) + '/' + Number(matched[3]) + ' 異動予定';
  }

  function rosterStatusHtml(row) {
    const status = esc(row.status || '');
    const notes = [];
    const scheduled = String(row.leave_scheduled_date || '').trim();
    if (scheduled && row.status !== '退職') {
      const label = formatLeaveSchedule(scheduled);
      if (label) notes.push('<small class="roster-status-note">' + esc(label) + '</small>');
    }
    const transferScheduled = String(row.transfer_scheduled_date || '').trim();
    if (transferScheduled && row.status !== '退職') {
      const label = formatTransferSchedule(transferScheduled);
      if (label) notes.push('<small class="roster-status-note">' + esc(label) + '</small>');
    }
    if (row.retired_in_use) {
      notes.push('<small class="roster-status-note">退職・使用中あり</small>');
    }
    return status + notes.join('');
  }

  function closeWearerLeaveDialog() {
    const dlg = $('#wearer-leave-dialog');
    if (dlg && dlg.open) dlg.close();
    leaveDialogWearer = null;
    leaveDialogBatch = false;
    leaveDialogWearers = [];
  }

  function openWearerLeaveDialog(wearerId) {
    const wearer = listedRosterWearer(wearerId);
    const dlg = $('#wearer-leave-dialog');
    if (!wearer || !dlg || !catalog.canWrite || wearer.status === '退職') return;
    leaveDialogWearer = wearer;
    leaveDialogBatch = false;
    leaveDialogWearers = [];
    const scheduled = String(wearer.leave_scheduled_date || '').trim();
    $('#wearer-leave-title').textContent = scheduled ? '退社予定' : '退社';
    $('#wearer-leave-name').textContent = wearer.name || '';
    $('#wearer-leave-date').value = scheduled || todayIsoDate();
    $('#wearer-leave-error').textContent = '';
    const cancelBtn = $('#wearer-leave-cancel-schedule');
    if (cancelBtn) cancelBtn.hidden = !scheduled;
    if (!dlg.open) dlg.showModal();
    $('#wearer-leave-date')?.focus();
  }

  function startWearerBatchLeave() {
    if (!catalog.canWrite) return;
    const wearers = selectedRosterWearersFromChecks();
    if (!wearers.length) {
      alert('対象の着用者を選んでください。');
      return;
    }
    const dlg = $('#wearer-leave-dialog');
    if (!dlg) return;
    leaveDialogBatch = true;
    leaveDialogWearers = wearers.slice();
    leaveDialogWearer = wearers[0];
    $('#wearer-leave-title').textContent = 'まとめて退社';
    $('#wearer-leave-name').textContent = wearers.length + '人の着用者';
    $('#wearer-leave-date').value = todayIsoDate();
    $('#wearer-leave-error').textContent = '';
    const cancelBtn = $('#wearer-leave-cancel-schedule');
    if (cancelBtn) cancelBtn.hidden = true;
    if (!dlg.open) dlg.showModal();
    $('#wearer-leave-date')?.focus();
  }

  async function submitWearerLeave(action) {
    const dateValue = String($('#wearer-leave-date')?.value || '').trim();
    const errorBox = $('#wearer-leave-error');
    if (errorBox) errorBox.textContent = '';
    if (leaveDialogBatch) {
      if (action === 'cancel') return;
      const wearers = leaveDialogWearers;
      if (!wearers.length) return;
      if (!dateValue) {
        if (errorBox) errorBox.textContent = '退社日を指定してください。';
        return;
      }
      const confirmText = wearers.length + '人の着用者を' + dateValue + '付で退社にします。よろしいですか？';
      if (!confirm(confirmText)) return;
      try {
        await api('/api/rental/wearer_leave_batch', {
          customer_id: cid(),
          left_date: dateValue,
          wearers: wearers.map((wearer) => ({ id: wearer.id, version: wearer.version })),
        });
        closeWearerLeaveDialog();
        notice('退社を保存しました。');
        await refresh();
      } catch (e) {
        if (errorBox) errorBox.textContent = e.message || '処理できませんでした。';
        else error(e);
      }
      return;
    }
    const wearer = leaveDialogWearer;
    if (!wearer) return;
    if (action !== 'cancel' && !dateValue) {
      if (errorBox) errorBox.textContent = '退社日を指定してください。';
      return;
    }
    const confirmText = action === 'cancel'
      ? (wearer.name || 'この着用者') + 'の退社予定を取り消します。よろしいですか？'
      : (wearer.name || 'この着用者') + 'を' + dateValue + '付で退社にします。よろしいですか？';
    if (!confirm(confirmText)) return;
    try {
      await api('/api/rental/wearer_leave', {
        action,
        customer_id: cid(),
        wearer_id: wearer.id,
        version: wearer.version,
        left_date: dateValue,
      });
      closeWearerLeaveDialog();
      notice(action === 'cancel' ? '退社予定を取り消しました。' : '退社を保存しました。');
      await refresh();
    } catch (e) {
      if (errorBox) errorBox.textContent = e.message || '処理できませんでした。';
      else error(e);
    }
  }

  function wearerTransferSiteChoices(wearer) {
    const customerId = Number(wearer?.customer_id || selectedCustomerId);
    const current = String(wearer?.site_id || '');
    return (catalog.sites || []).filter((site) => Number(site.customer_id) === customerId && String(site.id) !== current);
  }

  function closeWearerTransferDialog() {
    const dlg = $('#wearer-transfer-dialog');
    if (dlg && dlg.open) dlg.close();
    transferDialogWearer = null;
    transferDialogBatch = false;
    transferDialogWearers = [];
  }

  function openWearerTransferDialog(wearerId) {
    const wearer = listedRosterWearer(wearerId);
    const dlg = $('#wearer-transfer-dialog');
    if (!wearer || !dlg || !catalog.canWrite || wearer.status === '退職') return;
    const scheduled = String(wearer.transfer_scheduled_date || '').trim();
    if (scheduled) {
      alert('すでに異動予定があります。先に取り消してください。');
      return;
    }
    transferDialogWearer = wearer;
    transferDialogBatch = false;
    transferDialogWearers = [];
    $('#wearer-transfer-title').textContent = '異動';
    $('#wearer-transfer-name').textContent = wearer.name || '';
    $('#wearer-transfer-date').value = todayIsoDate();
    const select = $('#wearer-transfer-site');
    const choices = wearerTransferSiteChoices(wearer);
    if (select) {
      select.innerHTML = '<option value="">選択してください</option>'
        + choices.map((site) => '<option value="' + esc(String(site.id)) + '">' + esc(site.name || '') + '</option>').join('');
    }
    $('#wearer-transfer-error').textContent = '';
    if (!dlg.open) dlg.showModal();
    $('#wearer-transfer-date')?.focus();
  }

  function startWearerBatchTransfer() {
    if (!catalog.canWrite) return;
    const wearers = selectedRosterWearersFromChecks();
    if (!wearers.length) {
      alert('対象の着用者を選んでください。');
      return;
    }
    const dlg = $('#wearer-transfer-dialog');
    if (!dlg) return;
    transferDialogBatch = true;
    transferDialogWearers = wearers.slice();
    transferDialogWearer = wearers[0];
    $('#wearer-transfer-title').textContent = 'まとめて異動';
    $('#wearer-transfer-name').textContent = wearers.length + '人の着用者';
    $('#wearer-transfer-date').value = todayIsoDate();
    const select = $('#wearer-transfer-site');
    const choices = (catalog.sites || []).filter((site) => Number(site.customer_id) === Number(selectedCustomerId));
    if (select) {
      select.innerHTML = '<option value="">選択してください</option>'
        + choices.map((site) => '<option value="' + esc(String(site.id)) + '">' + esc(site.name || '') + '</option>').join('');
    }
    $('#wearer-transfer-error').textContent = '';
    if (!dlg.open) dlg.showModal();
    $('#wearer-transfer-date')?.focus();
  }

  async function submitWearerTransfer() {
    const dateValue = String($('#wearer-transfer-date')?.value || '').trim();
    const siteValue = String($('#wearer-transfer-site')?.value || '').trim();
    const errorBox = $('#wearer-transfer-error');
    if (errorBox) errorBox.textContent = '';
    if (!dateValue) {
      if (errorBox) errorBox.textContent = '異動日を指定してください。';
      return;
    }
    if (!siteValue) {
      if (errorBox) errorBox.textContent = '異動先の拠点を選択してください。';
      return;
    }
    const siteName = (catalog.sites || []).find((site) => String(site.id) === siteValue)?.name || siteValue;
    if (transferDialogBatch) {
      const wearers = transferDialogWearers;
      if (!wearers.length) return;
      const confirmText = wearers.length + '人の着用者を' + dateValue + '付で' + siteName + 'へ異動します。よろしいですか？';
      if (!confirm(confirmText)) return;
      try {
        await api('/api/rental/wearer_transfer_batch', {
          customer_id: cid(),
          transfer_date: dateValue,
          to_site_id: siteValue,
          wearers: wearers.map((wearer) => ({ id: wearer.id, version: wearer.version })),
        });
        closeWearerTransferDialog();
        notice('異動を保存しました。');
        await refresh();
      } catch (e) {
        if (errorBox) errorBox.textContent = e.message || '処理できませんでした。';
        else error(e);
      }
      return;
    }
    const wearer = transferDialogWearer;
    if (!wearer) return;
    const confirmText = (wearer.name || 'この着用者') + 'を' + dateValue + '付で' + siteName + 'へ異動します。よろしいですか？';
    if (!confirm(confirmText)) return;
    try {
      await api('/api/rental/wearer_transfer', {
        action: 'transfer',
        customer_id: cid(),
        wearer_id: wearer.id,
        version: wearer.version,
        transfer_date: dateValue,
        to_site_id: siteValue,
      });
      closeWearerTransferDialog();
      notice('異動を保存しました。');
      await refresh();
    } catch (e) {
      if (errorBox) errorBox.textContent = e.message || '処理できませんでした。';
      else error(e);
    }
  }

  function currentMonthValue() {
    const d = new Date();
    return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0');
  }
  function yen(value) {
    if (value == null || value === '') return '—';
    return Number(value).toLocaleString('ja-JP') + '円';
  }
  function rentalFeesRowKey(row) {
    return String(row.department || '') + '|' + String(row.contract_id || '');
  }
  function rentalFeesFeeInput(value, attrs) {
    const shown = value == null || value === '' ? '' : String(value);
    if (!catalog.canWrite) return esc(shown === '' ? '—' : yen(value));
    return '<input type="number" min="0" step="1" inputmode="numeric" value="' + esc(shown) + '" ' + attrs + '>';
  }

  function rentalFeesHasSite() {
    return !!rentalFeesSiteId;
  }

  function rentalFeesSiteChoices() {
    const choices = [];
    customerSites().forEach((s) => choices.push({ id: String(s.id), name: s.name || '' }));
    choices.push({ id: WEARER_UNASSIGNED_SITE, name: '拠点未設定' });
    choices.push({ id: 'all', name: 'すべて' });
    return choices;
  }

  function rentalFeesSiteButtonName() {
    if (!rentalFeesSiteId) return '選んでください';
    const choice = rentalFeesSiteChoices().find((c) => c.id === rentalFeesSiteId);
    if (choice) return choice.name || '拠点';
    if (rentalFeesSiteId === WEARER_UNASSIGNED_SITE) return '拠点未設定';
    const site = customerSites().find((s) => String(s.id) === rentalFeesSiteId);
    if (site) return site.name || '拠点';
    return '選んでください';
  }

  function rentalFeesDepartmentChoices() {
    const choices = [{ id: 'all', name: 'すべて' }];
    (rentalFeesDepartments || []).forEach((name) => {
      const label = String(name || '').trim();
      if (label) choices.push({ id: label, name: label });
    });
    if (rentalFeesDepartmentUnassigned >= 1) choices.push({ id: WEARER_DEPARTMENT_EMPTY, name: '未設定' });
    return choices;
  }

  function rentalFeesDepartmentButtonName() {
    if (!rentalFeesDepartment || rentalFeesDepartment === 'all') return 'すべて';
    if (rentalFeesDepartment === WEARER_DEPARTMENT_EMPTY) return '未設定';
    return rentalFeesDepartment;
  }

  function rememberRentalFeesDepartments(result) {
    const names = Array.isArray(result && result.departments) ? result.departments : [];
    rentalFeesDepartments = names.map((name) => String(name || '').trim()).filter(Boolean);
    const raw = Number(result && result.department_unassigned);
    rentalFeesDepartmentUnassigned = Number.isFinite(raw) && raw > 0 ? raw : 0;
    if (rentalFeesDepartment && rentalFeesDepartment !== 'all') {
      const available = rentalFeesDepartmentChoices().some((c) => c.id === rentalFeesDepartment);
      if (!available) rentalFeesDepartment = 'all';
    }
  }

  function syncRentalFeesSitePicker() {
    const wrap = $('#rental-fees-site-wrap');
    const btn = $('#rental-fees-site-btn');
    const pop = $('#rental-fees-site-pop');
    if (!wrap) return;
    const show = isRentalFeesPage() && !!selectedCustomerId && !$('#rental-fees').hidden;
    wrap.hidden = !show;
    if (!show) {
      if (pop) pop.hidden = true;
      if (btn) btn.setAttribute('aria-expanded', 'false');
      return;
    }
    if (btn) {
      btn.textContent = '拠点：' + rentalFeesSiteButtonName() + ' ▾';
      btn.setAttribute('aria-expanded', pop && !pop.hidden ? 'true' : 'false');
    }
    syncRentalFeesDepartmentPicker();
  }

  function syncRentalFeesDepartmentPicker() {
    const wrap = $('#rental-fees-department-wrap');
    const btn = $('#rental-fees-department-btn');
    const pop = $('#rental-fees-department-pop');
    if (!wrap) return;
    const show = isRentalFeesPage() && !!selectedCustomerId && !$('#rental-fees').hidden;
    wrap.hidden = !show;
    if (!show) {
      if (pop) pop.hidden = true;
      if (btn) btn.setAttribute('aria-expanded', 'false');
      return;
    }
    if (btn) {
      btn.disabled = !rentalFeesHasSite();
      btn.textContent = '部署：' + rentalFeesDepartmentButtonName() + ' ▾';
      btn.setAttribute('aria-expanded', pop && !pop.hidden ? 'true' : 'false');
    }
  }

  function renderRentalFeesDepartmentOptions() {
    const box = $('#rental-fees-department-options');
    const input = $('#rental-fees-department-search');
    if (!box) return;
    const term = normalize(input?.value || '');
    const choices = rentalFeesDepartmentChoices().filter((c) => !term || normalize(c.name).includes(term));
    box.innerHTML = choices.length
      ? choices.map((c) =>
        `<div role="option" data-rental-fees-department="${esc(c.id)}" aria-selected="${c.id === rentalFeesDepartment}">${esc(c.name)}</div>`
      ).join('')
      : '<div class="customer-no-match" role="status">一致する部署がありません</div>';
  }

  function setRentalFeesDepartmentPop(open) {
    const pop = $('#rental-fees-department-pop');
    const btn = $('#rental-fees-department-btn');
    if (!pop) return;
    if (open) setRentalFeesSitePop(false);
    pop.hidden = !open;
    if (btn) btn.setAttribute('aria-expanded', open ? 'true' : 'false');
    if (open) {
      const search = $('#rental-fees-department-search');
      if (search) search.value = '';
      renderRentalFeesDepartmentOptions();
      search?.focus();
    }
  }

  function selectRentalFeesDepartment(nextId) {
    const next = nextId || 'all';
    if (next === rentalFeesDepartment) return;
    rentalFeesDepartment = next;
    rentalFeesOpenRows = new Set();
    syncRentalFeesDepartmentPicker();
    refresh().catch(error);
  }

  function renderRentalFeesSiteOptions() {
    const box = $('#rental-fees-site-options');
    const input = $('#rental-fees-site-search');
    if (!box) return;
    const term = normalize(input?.value || '');
    const choices = rentalFeesSiteChoices().filter((c) => !term || normalize(c.name).includes(term));
    box.innerHTML = choices.length
      ? choices.map((c) =>
        `<div role="option" data-rental-fees-site="${esc(c.id)}" aria-selected="${c.id === rentalFeesSiteId}">${esc(c.name)}</div>`
      ).join('')
      : '<div class="customer-no-match" role="status">一致する拠点がありません</div>';
  }

  function setRentalFeesSitePop(open) {
    const pop = $('#rental-fees-site-pop');
    const btn = $('#rental-fees-site-btn');
    if (!pop) return;
    pop.hidden = !open;
    if (btn) btn.setAttribute('aria-expanded', open ? 'true' : 'false');
    if (open) {
      setRentalFeesDepartmentPop(false);
      const search = $('#rental-fees-site-search');
      if (search) search.value = '';
      renderRentalFeesSiteOptions();
      search?.focus();
    }
  }

  function selectRentalFeesSite(nextId) {
    const next = nextId || '';
    if (!next || next === rentalFeesSiteId) return;
    rentalFeesSiteId = next;
    deliveryViewSiteId = next;
    rentalFeesDepartment = 'all';
    rentalFeesDepartments = [];
    rentalFeesDepartmentUnassigned = 0;
    rentalFeesOpenRows = new Set();
    syncRentalFeesSitePicker();
    refresh().catch(error);
  }

  function renderRentalFeesNeedSite() {
    const prompt = $('#rental-fees-need-site');
    const monthly = $('#rental-fees-monthly');
    const cleaning = $('#rental-fees-cleaning');
    const peopleWrap = $('#rental-fees-people-wrap');
    const totals = $('#rental-fees-totals');
    const deliveryTable = $('#delivery-view-table');
    const invoiceSheet = $('#rental-invoice-sheet');
    const invoiceBox = $('#rental-invoice');
    const needSite = !rentalFeesHasSite();
    if (prompt) prompt.hidden = !needSite;
    if (needSite) {
      if (monthly) monthly.hidden = true;
      if (cleaning) cleaning.hidden = true;
      if (peopleWrap) peopleWrap.hidden = true;
      if (totals) totals.hidden = true;
      if (deliveryTable) deliveryTable.hidden = true;
      if (invoiceSheet) invoiceSheet.innerHTML = '';
      if (invoiceBox) invoiceBox.hidden = true;
      const feesBody = $('#rental-fees-rows');
      if (feesBody) feesBody.innerHTML = '';
      const peopleBody = $('#rental-fees-people-rows');
      if (peopleBody) peopleBody.innerHTML = '';
      const cleaningBody = $('#rental-fees-cleaning-rows');
      if (cleaningBody) cleaningBody.innerHTML = '';
      const deliveryBody = $('#delivery-view-rows');
      if (deliveryBody) deliveryBody.innerHTML = '';
      const deliveryHead = $('#delivery-view-head');
      if (deliveryHead) deliveryHead.innerHTML = '';
    } else {
      if (totals) totals.hidden = false;
      if (deliveryTable) deliveryTable.hidden = false;
      if (invoiceBox) invoiceBox.hidden = false;
    }
    return needSite;
  }

  async function refreshRentalFees(current) {
    if (!rentalFeesMonth) rentalFeesMonth = currentMonthValue();
    const monthInput = $('#rental-fees-month');
    if (monthInput && !monthInput.value) monthInput.value = rentalFeesMonth;
    if (monthInput && monthInput.value) rentalFeesMonth = monthInput.value;
    deliveryViewMonth = rentalFeesMonth;
    deliveryViewSiteId = rentalFeesSiteId;
    deliveryViewService = rentalFeesKind === 'all' ? 'all' : (rentalFeesKind || 'レンタル');
    if (!rentalFeesHasSite()) {
      rentalFeesState = null;
      rentalFeesDepartments = [];
      rentalFeesDepartmentUnassigned = 0;
      renderRentalFees();
      syncUrl('replace');
      return;
    }
    const query = new URLSearchParams({
      customer_id: String(cid()),
      month: rentalFeesMonth
    });
    query.set('site_id', rentalFeesSiteId);
    if (rentalFeesDepartment && rentalFeesDepartment !== 'all') query.set('department', rentalFeesDepartment);
    query.set('kind', rentalFeesKind || 'レンタル');
    const result = await api('/api/rental/rental_fees?' + query);
    if (current !== ticket) return;
    rentalFeesState = result;
    rentalFeesMonth = result.month || rentalFeesMonth;
    if (result.site_id) rentalFeesSiteId = result.site_id;
    if (result.kind) rentalFeesKind = result.kind;
    if (result.department) rentalFeesDepartment = result.department;
    rememberRentalFeesDepartments(result);
    deliveryViewService = rentalFeesKind === 'all' ? 'all' : rentalFeesKind;
    renderRentalFees();
    syncUrl('replace');
  }

  function rentalFeesDataViewHref(kind) {
    return '#delivery-view';
  }

  function syncRentalFeesKindButtons() {
    document.querySelectorAll('[data-rental-fee-kind]').forEach((btn) => {
      btn.setAttribute('aria-pressed', btn.getAttribute('data-rental-fee-kind') === rentalFeesKind ? 'true' : 'false');
    });
    const monthly = $('#rental-fees-monthly');
    const cleaning = $('#rental-fees-cleaning');
    const divisorWrap = $('#rental-fees-divisor-wrap');
    const showMonthly = rentalFeesKind !== 'CL';
    const showCleaning = rentalFeesKind === 'リース' || rentalFeesKind === 'CL' || rentalFeesKind === 'all';
    if (monthly) monthly.hidden = !showMonthly;
    if (cleaning) cleaning.hidden = !showCleaning;
    if (divisorWrap) divisorWrap.hidden = !showMonthly;
    const peopleWrap = $('#rental-fees-people-wrap');
    if (peopleWrap) peopleWrap.hidden = rentalFeesKind === 'CL';
  }

  function renderRentalFeesCleaning() {
    const body = $('#rental-fees-cleaning-rows');
    const unset = $('#rental-fees-cleaning-unset');
    if (!body) return;
    const rows = rentalFeesState?.cleaning_rows || [];
    if (!rows.length) {
      body.innerHTML = '<tr><td colspan="4" class="empty">この月の確定済み出荷はありません。</td></tr>';
    } else {
      body.innerHTML = rows.map((row) => {
        const qty = Number(row.quantity || 0);
        const price = row.fee_unset
          ? '<span class="rental-fees-unset">単価未設定</span>'
          : esc(yen(row.unit_price));
        const amount = row.fee_unset ? '—' : esc(yen(row.amount || 0));
        return '<tr>'
          + '<td>' + esc(row.product_name || '') + '</td>'
          + '<td class="rental-fees-cleaning-qty"><a href="#delivery-view">' + esc(String(qty)) + '</a></td>'
          + '<td>' + price + '</td>'
          + '<td>' + amount + '</td>'
          + '</tr>';
      }).join('');
    }
    if (unset) {
      const count = Number(rentalFeesState?.cleaning_unset_count || 0);
      unset.hidden = count < 1;
      unset.textContent = count ? ('単価未設定 ' + count + '点') : '';
    }
  }

  function renderRentalFees() {
    const monthInput = $('#rental-fees-month');
    const divisorSelect = $('#rental-fees-divisor');
    const body = $('#rental-fees-rows');
    const totals = $('#rental-fees-totals');
    if (!body || !totals) return;
    if (monthInput) monthInput.value = rentalFeesMonth || currentMonthValue();
    if (divisorSelect) {
      divisorSelect.value = rentalFeesState?.divisor || 'month_days';
      divisorSelect.disabled = !catalog.canWrite;
    }
    syncRentalFeesKindButtons();
    syncRentalFeesSitePicker();
    if (renderRentalFeesNeedSite()) return;
    const rows = rentalFeesState?.rows || [];
    if (!rows.length) {
      const emptyLabel = rentalFeesKind === 'リース'
        ? '表示できるリース契約がありません。'
        : '表示できるレンタル契約がありません。';
      body.innerHTML = '<tr><td colspan="7" class="empty">' + emptyLabel + '</td></tr>';
    } else {
      body.innerHTML = rows.map((row) => {
        const key = rentalFeesRowKey(row);
        const open = rentalFeesOpenRows.has(key);
        const feeCell = catalog.canWrite
          ? rentalFeesFeeInput(row.monthly_fee, 'data-rental-contract-fee="' + esc(String(row.contract_id)) + '"')
          : esc(row.monthly_fee == null ? '—' : yen(row.monthly_fee));
        const detail = open ? rentalFeesDetailHtml(row) : '';
        return '<tr data-rental-fee-row="' + esc(key) + '">'
          + '<td><button type="button" data-rental-fee-toggle="' + esc(key) + '">' + (open ? '閉じる' : '開く') + '</button></td>'
          + '<td class="rental-fees-department" data-rental-fee-toggle="' + esc(key) + '">' + esc(row.department || '') + '</td>'
          + '<td class="rental-fees-service">' + esc(row.service_type || '') + '</td>'
          + '<td>' + esc(row.contract_name || '') + '</td>'
          + '<td>' + feeCell + '</td>'
          + '<td>' + esc(String(row.headcount || 0)) + '</td>'
          + '<td>' + esc(yen(row.subtotal || 0)) + '</td>'
          + '</tr>'
          + detail;
      }).join('');
    }
    renderRentalFeesCleaning();
    renderRentalFeesPeople();
    let totalsHtml = '';
    if (rentalFeesKind === 'リース' || rentalFeesKind === 'all') {
      totalsHtml += '<div><dt>月額</dt><dd id="rental-fees-monthly-subtotal">' + esc(yen(rentalFeesState?.monthly_subtotal || 0)) + '</dd></div>'
        + '<div><dt>クリーニング</dt><dd id="rental-fees-cleaning-subtotal">' + esc(yen(rentalFeesState?.cleaning_subtotal || 0)) + '</dd></div>';
    }
    totalsHtml += '<div><dt>小計</dt><dd id="rental-fees-subtotal">' + esc(yen(rentalFeesState?.subtotal || 0)) + '</dd></div>'
      + '<div><dt>消費税</dt><dd id="rental-fees-tax">' + esc(yen(rentalFeesState?.tax || 0)) + '</dd></div>'
      + '<div><dt>合計</dt><dd id="rental-fees-total">' + esc(yen(rentalFeesState?.total || 0)) + '</dd></div>';
    totals.innerHTML = totalsHtml;
  }

  function renderRentalFeesPeople() {
    const body = $('#rental-fees-people-rows');
    if (!body) return;
    const people = rentalFeesState?.people || [];
    if (!people.length) {
      body.innerHTML = '<tr><td colspan="5" class="empty">表示できる着用者はいません。</td></tr>';
      return;
    }
    body.innerHTML = people.map((person) => {
      const amount = person.fee_unset
        ? '<span class="rental-fees-unset">料金未設定</span>'
        : esc(yen(person.amount));
      const label = ((person.employee_code || '') + ' ' + (person.name || '')).trim();
      return '<tr>'
        + '<td>' + esc(person.department || '') + '</td>'
        + '<td>' + esc(person.name || label) + '</td>'
        + '<td>' + esc(person.employee_code || '') + '</td>'
        + '<td>' + esc(String(person.days || 0)) + '</td>'
        + '<td>' + amount + '</td>'
        + '</tr>';
    }).join('');
  }

  function syncRentalFeesDataViewLink() {
  }

  function deliveryViewCountCell(value) {
    const n = Number(value || 0);
    return n ? String(n) : '';
  }

  function deliveryViewDayCells(counts) {
    return (counts || []).map((n) => '<td class="dv-day">' + esc(deliveryViewCountCell(n)) + '</td>').join('');
  }

  function deliveryViewSiteChoices() {
    const choices = [{ id: 'all', name: 'すべて' }];
    customerSites().forEach((s) => choices.push({ id: String(s.id), name: s.name || '' }));
    if (Number(deliveryViewState?.site_unassigned || 0) >= 1) {
      choices.push({ id: WEARER_UNASSIGNED_SITE, name: '拠点未設定' });
    }
    return choices;
  }

  function deliveryViewSiteButtonName() {
    const choice = deliveryViewSiteChoices().find((c) => c.id === deliveryViewSiteId);
    if (choice) return choice.name || 'すべて';
    if (deliveryViewSiteId === WEARER_UNASSIGNED_SITE) return '拠点未設定';
    const site = customerSites().find((s) => String(s.id) === deliveryViewSiteId);
    if (site) return site.name || '拠点';
    return 'すべて';
  }

  function syncDeliveryViewSitePicker() {
    const wrap = $('#delivery-view-site-wrap');
    const btn = $('#delivery-view-site-btn');
    const pop = $('#delivery-view-site-pop');
    if (!wrap) return;
    const show = false;
    wrap.hidden = !show;
    if (!show) {
      if (pop) pop.hidden = true;
      if (btn) btn.setAttribute('aria-expanded', 'false');
      return;
    }
    if (btn) {
      btn.textContent = '拠点：' + deliveryViewSiteButtonName() + ' ▾';
      btn.setAttribute('aria-expanded', pop && !pop.hidden ? 'true' : 'false');
    }
  }

  function renderDeliveryViewSiteOptions() {
    const box = $('#delivery-view-site-options');
    const input = $('#delivery-view-site-search');
    if (!box) return;
    const term = normalize(input?.value || '');
    const choices = deliveryViewSiteChoices().filter((c) => !term || normalize(c.name).includes(term));
    box.innerHTML = choices.length
      ? choices.map((c) =>
        `<div role="option" data-delivery-view-site="${esc(c.id)}" aria-selected="${c.id === deliveryViewSiteId}">${esc(c.name)}</div>`
      ).join('')
      : '<div class="customer-no-match" role="status">一致する拠点がありません</div>';
  }

  function setDeliveryViewSitePop(open) {
    const pop = $('#delivery-view-site-pop');
    const btn = $('#delivery-view-site-btn');
    if (!pop) return;
    pop.hidden = !open;
    if (btn) btn.setAttribute('aria-expanded', open ? 'true' : 'false');
    if (open) {
      const search = $('#delivery-view-site-search');
      if (search) search.value = '';
      renderDeliveryViewSiteOptions();
      search?.focus();
    }
  }

  function selectDeliveryViewSite(nextId) {
    const next = nextId || 'all';
    if (next === deliveryViewSiteId) return;
    deliveryViewSiteId = next;
    syncDeliveryViewSitePicker();
    refresh().catch(error);
  }

  function syncDeliveryViewToggles() {
    document.querySelectorAll('[data-delivery-service]').forEach((btn) => {
      btn.setAttribute('aria-pressed', btn.getAttribute('data-delivery-service') === deliveryViewService ? 'true' : 'false');
    });
    document.querySelectorAll('[data-delivery-view]').forEach((btn) => {
      btn.setAttribute('aria-pressed', btn.getAttribute('data-delivery-view') === deliveryViewMode ? 'true' : 'false');
    });
  }

  async function refreshDeliveryView(current) {
    deliveryViewMonth = rentalFeesMonth || monthFromLocation() || currentMonthValue();
    deliveryViewSiteId = rentalFeesSiteId || '';
    deliveryViewService = rentalFeesKind === 'all' ? 'all' : (rentalFeesKind || deliveryViewService || 'all');
    if (!rentalFeesHasSite()) {
      deliveryViewState = null;
      renderDeliveryView();
      return;
    }
    const query = new URLSearchParams({
      customer_id: String(cid()),
      month: deliveryViewMonth,
      service_type: deliveryViewService
    });
    query.set('site_id', deliveryViewSiteId);
    if (rentalFeesDepartment && rentalFeesDepartment !== 'all') query.set('department', rentalFeesDepartment);
    if (deliveryViewMode === 'person' && (rentalFeesKind === 'リース' || rentalFeesKind === 'CL' || rentalFeesKind === 'all')) {
      query.set('billing', '1');
      query.set('kind', rentalFeesKind);
    }
    const result = await api('/api/rental/delivery_view?' + query);
    if (current !== ticket) return;
    deliveryViewState = result;
    deliveryViewMonth = result.month || deliveryViewMonth;
    if (result.site_id) deliveryViewSiteId = result.site_id;
    if (result.service_type) deliveryViewService = result.service_type;
    renderDeliveryView();
    syncUrl('replace');
  }

  function renderDeliveryView() {
    const monthInput = $('#delivery-view-month');
    const head = $('#delivery-view-head');
    const body = $('#delivery-view-rows');
    const table = $('#delivery-view-table');
    if (!head || !body || !table) return;
    syncDeliveryViewToggles();
    if (!rentalFeesHasSite()) {
      table.hidden = true;
      head.innerHTML = '';
      body.innerHTML = '';
      return;
    }
    table.hidden = false;
    const days = deliveryViewState?.days || [];
    const person = deliveryViewMode === 'person';
    const billing = !!deliveryViewState?.billing;
    table.classList.toggle('is-person', person);
    table.classList.toggle('is-billing', billing);
    const billingHead = billing ? '<th>単価</th><th>金額</th>' : '';
    if (person) {
      head.innerHTML = '<tr><th class="dv-dept">部署</th><th class="dv-wearer">着用者</th><th class="dv-product">商品</th>'
        + days.map((d) => '<th class="dv-day">' + esc(String(d)) + '</th>').join('')
        + '<th>合計</th>' + billingHead + '</tr>';
    } else {
      head.innerHTML = '<tr><th class="dv-name">商品</th>'
        + days.map((d) => '<th class="dv-day">' + esc(String(d)) + '</th>').join('')
        + '<th>合計</th></tr>';
    }
    const rows = [];
    if (person) {
      (deliveryViewState?.person_groups || []).forEach((group) => {
        rows.push('<tr class="dv-dept-row"><td class="dv-dept">' + esc(group.department || '') + '</td><td class="dv-wearer"></td><td class="dv-product"></td>'
          + days.map(() => '<td class="dv-day"></td>').join('') + '<td></td></tr>');
        (group.wearers || []).forEach((wearer) => {
          rows.push('<tr class="dv-wearer-row"><td class="dv-dept"></td><td class="dv-wearer">' + esc(wearer.wearer_label || '') + '</td><td class="dv-product"></td>'
            + days.map(() => '<td class="dv-day"></td>').join('') + '<td></td></tr>');
          (wearer.products || []).forEach((product) => {
            const priceCell = billing
              ? ('<td>' + (product.fee_unset ? '<span class="rental-fees-unset">単価未設定</span>' : esc(product.unit_price == null ? '' : yen(product.unit_price))) + '</td>'
                + '<td>' + (product.fee_unset ? '—' : esc(yen(product.amount || 0))) + '</td>')
              : '';
            rows.push('<tr><td class="dv-dept"></td><td class="dv-wearer"></td><td class="dv-product">' + esc(product.product_name || '') + '</td>'
              + deliveryViewDayCells(product.counts) + '<td>' + esc(String(product.total || 0)) + '</td>' + priceCell + '</tr>');
          });
          const wearerBill = billing
            ? ('<td></td><td>' + (wearer.fee_unset ? '—' : esc(yen(wearer.amount || 0))) + '</td>')
            : '';
          rows.push('<tr class="dv-total-row"><td class="dv-dept"></td><td class="dv-wearer"></td><td class="dv-product">' + (billing ? '個人計' : '個人合計') + '</td>'
            + deliveryViewDayCells(wearer.counts) + '<td>' + esc(String(wearer.total || 0)) + '</td>' + wearerBill + '</tr>');
          if (billing) {
            const tax = Number(wearer.tax || 0);
            const amount = Number(wearer.amount || 0);
            rows.push('<tr class="dv-total-row"><td class="dv-dept"></td><td class="dv-wearer"></td><td class="dv-product">消費税</td>'
              + days.map(() => '<td class="dv-day"></td>').join('') + '<td></td><td></td><td>' + esc(yen(tax)) + '</td></tr>');
            rows.push('<tr class="dv-total-row"><td class="dv-dept"></td><td class="dv-wearer"></td><td class="dv-product">消費税込</td>'
              + days.map(() => '<td class="dv-day"></td>').join('') + '<td></td><td></td><td>' + esc(yen(amount + tax)) + '</td></tr>');
          }
        });
        const deptBill = billing
          ? ('<td></td><td>' + (group.fee_unset ? '—' : esc(yen(group.amount || 0))) + '</td>')
          : '';
        rows.push('<tr class="dv-total-row"><td class="dv-dept"></td><td class="dv-wearer"></td><td class="dv-product">' + (billing ? '部署計' : '部署合計') + '</td>'
          + deliveryViewDayCells(group.counts) + '<td>' + esc(String(group.total || 0)) + '</td>' + deptBill + '</tr>');
      });
      rows.push('<tr class="dv-total-row"><td class="dv-dept"></td><td class="dv-wearer"></td><td class="dv-product">日別合計</td>'
        + deliveryViewDayCells(deliveryViewState?.daily_totals) + '<td>' + esc(String(deliveryViewState?.grand_total || 0)) + '</td>'
        + (billing ? '<td></td><td></td>' : '') + '</tr>');
    } else {
      (deliveryViewState?.product_rows || []).forEach((product) => {
        rows.push('<tr><td class="dv-name">' + esc(product.product_name || '') + '</td>'
          + deliveryViewDayCells(product.counts) + '<td>' + esc(String(product.total || 0)) + '</td></tr>');
      });
      rows.push('<tr class="dv-total-row"><td class="dv-name">日別合計</td>'
        + deliveryViewDayCells(deliveryViewState?.daily_totals) + '<td>' + esc(String(deliveryViewState?.grand_total || 0)) + '</td></tr>');
    }
    if (!(person ? (deliveryViewState?.person_groups || []).length : (deliveryViewState?.product_rows || []).length)) {
      const span = (person ? 3 : 1) + days.length + 1 + (person && billing ? 2 : 0);
      body.innerHTML = '<tr><td class="empty" colspan="' + span + '">この月の確定済み出荷はありません。</td></tr>';
      return;
    }
    body.innerHTML = rows.join('');
  }

  async function downloadDeliveryViewExcel(billing) {
    if (!selectedCustomerId || !rentalFeesHasSite()) return;
    const query = new URLSearchParams({
      customer_id: String(cid()),
      month: deliveryViewMonth || rentalFeesMonth || currentMonthValue(),
      service_type: deliveryViewService,
      view: billing ? 'person' : deliveryViewMode
    });
    if (billing) {
      query.set('billing', '1');
      query.set('kind', rentalFeesKind || deliveryViewService);
    }
    if (deliveryViewSiteId) query.set('site_id', deliveryViewSiteId);
    if (rentalFeesDepartment && rentalFeesDepartment !== 'all') query.set('department', rentalFeesDepartment);
    const response = await fetch('/api/rental/delivery_view.xlsx?' + query, { cache: 'no-store' });
    if (!response.ok) {
      let message = 'Excelを出力できませんでした。';
      try {
        const result = await response.json();
        if (result && result.error) message = result.error;
      } catch (e) {}
      throw Error(message);
    }
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    const customer = selectedCustomer();
    a.href = url;
    a.download = ((customer && customer.name) || '顧客') + '_' + (deliveryViewMonth || '') + '_納品実績.xlsx';
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  function rentalFeesRowMembers(row) {
    if (Array.isArray(row.members)) return row.members;
    const people = rentalFeesState?.people || [];
    return people.filter((person) => {
      if (String(person.department || '') !== String(row.department || '')) return false;
      const ids = person.rental_contract_ids || [];
      return ids.map(Number).includes(Number(row.contract_id));
    });
  }

  function rentalFeesDisplayedFee(person) {
    if (person.wearer_monthly_fee != null && person.wearer_monthly_fee !== '') return person.wearer_monthly_fee;
    if (person.monthly_fee != null && person.monthly_fee !== '') return person.monthly_fee;
    return '';
  }

  function rentalFeesPersonHtml(person) {
    const feeValue = rentalFeesDisplayedFee(person);
    const feeShown = feeValue === '' ? '' : String(feeValue);
    const feeField = catalog.canWrite
      ? '<input type="number" min="0" step="1" inputmode="numeric" data-rental-wearer-fee="' + esc(String(person.id)) + '" data-original-fee="' + esc(feeShown) + '" value="' + esc(feeShown) + '">'
      : esc(feeShown === '' ? '—' : yen(feeValue));
    const startField = catalog.canWrite
      ? '<input type="date" data-rental-period-start="' + esc(String(person.id)) + '" data-original-start="' + esc(person.period_start || '') + '" value="' + esc(person.period_start || '') + '">'
      : esc(person.period_start || '');
    const endField = catalog.canWrite
      ? '<input type="date" data-rental-period-end="' + esc(String(person.id)) + '" data-original-end="' + esc(person.period_end || '') + '" value="' + esc(person.period_end || '') + '">'
      : esc(person.period_end || '');
    const amount = person.fee_unset
      ? '<span class="rental-fees-unset">料金未設定</span>'
      : esc(yen(person.amount));
    return '<tr class="rental-fees-person" data-rental-fee-person="' + esc(String(person.id)) + '">'
      + '<td>' + esc(person.name || '') + '</td>'
      + '<td>' + esc(person.employee_code || '') + '</td>'
      + '<td>' + startField + '</td>'
      + '<td>' + endField + '</td>'
      + '<td>' + feeField + '</td>'
      + '<td>' + amount + '</td>'
      + '</tr>';
  }

  function rentalFeesDetailHtml(row) {
    const key = rentalFeesRowKey(row);
    const people = rentalFeesRowMembers(row);
    const items = people.map((person) => rentalFeesPersonHtml(person)).join('');
    const saveBar = catalog.canWrite
      ? '<div class="rental-fees-save-bar"><button type="button" data-rental-fee-save="' + esc(key) + '">保存</button></div>'
      : '';
    return '<tr class="rental-fees-detail" data-rental-fee-detail="' + esc(key) + '"><td colspan="7">'
      + '<table class="rental-fees-people"><thead><tr>'
      + '<th>名前</th><th>管理番号</th><th>開始日</th><th>終了日</th><th>着用者の月額</th><th>金額</th>'
      + '</tr></thead><tbody>' + items + '</tbody></table>'
      + saveBar
      + '</td></tr>';
  }

  function rentalFeesCollectRowChanges(detail) {
    const people = [];
    detail.querySelectorAll('[data-rental-fee-person]').forEach((row) => {
      const wearerId = Number(row.getAttribute('data-rental-fee-person'));
      const feeInput = row.querySelector('[data-rental-wearer-fee]');
      const startInput = row.querySelector('[data-rental-period-start]');
      const endInput = row.querySelector('[data-rental-period-end]');
      const item = { wearer_id: wearerId };
      let changed = false;
      if (feeInput) {
        const original = feeInput.getAttribute('data-original-fee') || '';
        const current = feeInput.value;
        if (String(current) !== String(original)) {
          item.fee_changed = true;
          item.monthly_fee = current === '' ? null : Number(current);
          changed = true;
        }
      }
      if (startInput && endInput) {
        const originalStart = startInput.getAttribute('data-original-start') || '';
        const originalEnd = endInput.getAttribute('data-original-end') || '';
        if (startInput.value !== originalStart || endInput.value !== originalEnd) {
          item.period_changed = true;
          item.start_date = startInput.value;
          item.end_date = endInput.value;
          changed = true;
        }
      }
      if (changed) people.push(item);
    });
    return people;
  }

  async function saveRentalFees(body) {
    const result = await api('/api/rental/rental_fees', Object.assign({
      customer_id: cid(),
      month: rentalFeesMonth || currentMonthValue(),
      site_id: rentalFeesSiteId || 'all',
      department: rentalFeesDepartment || 'all',
      kind: rentalFeesKind || 'レンタル'
    }, body));
    rememberRentalFeesDepartments(result);
    rentalFeesState = result;
    rentalFeesMonth = result.month || rentalFeesMonth;
    renderRentalFees();
    const cacheGen = tabViewCacheGen;
    await Promise.all([refreshDeliveryView(), refreshRentalInvoice()]);
    rememberFeesTabIfReady(cacheGen);
  }

  function rentalFeeCustomersMonthValue() {
    return rentalFeeCustomersMonth || rentalFeesMonth || currentMonthValue();
  }

  function closingDaySelectHtml(attrs, value, { site = false } = {}) {
    const current = value == null || value === '' ? '' : String(value);
    const emptyLabel = site ? '会社と同じ' : '未設定';
    let html = '<select ' + attrs + (catalog.canWrite ? '' : ' disabled') + '>';
    html += '<option value="">' + emptyLabel + '</option>';
    for (let day = 1; day <= 28; day++) {
      html += '<option value="' + day + '"' + (current === String(day) ? ' selected' : '') + '>' + day + '日</option>';
    }
    html += '<option value="31"' + (current === '31' ? ' selected' : '') + '>末日</option>';
    html += '</select>';
    return html;
  }

  function billedLabel(billed) {
    return billed ? '請求済' : '未請求';
  }

  function billedToggleButton(customerId, siteId, billed) {
    if (!catalog.canWrite) return '';
    const next = billed ? '0' : '1';
    const label = billed ? '未請求に戻す' : '請求済にする';
    const siteAttr = siteId == null ? '' : ' data-rental-fee-billed-site="' + esc(String(siteId)) + '"';
    return '<button type="button" data-rental-fee-billed="' + esc(String(customerId)) + '"' + siteAttr
      + ' data-rental-fee-billed-next="' + next + '">' + label + '</button>';
  }

  function syncRentalFeeCustomersChrome() {
    const bar = $('#rental-fees-customers-bar');
    const box = $('#rental-fees-customers');
    const showPage = isRentalFeesPage();
    if (bar) bar.hidden = !showPage;
    if (!showPage) {
      rentalFeeCustomersOpen = false;
      if (box) box.hidden = true;
      return;
    }
    if (box) box.hidden = !rentalFeeCustomersOpen;
  }

  async function refreshRentalFeeCustomers(current) {
    const monthInput = $('#rental-fees-customers-month');
    if (!rentalFeeCustomersMonth) rentalFeeCustomersMonth = rentalFeesMonth || currentMonthValue();
    if (monthInput && !monthInput.value) monthInput.value = rentalFeeCustomersMonth;
    if (monthInput && monthInput.value) rentalFeeCustomersMonth = monthInput.value;
    const query = new URLSearchParams({ month: rentalFeeCustomersMonthValue() });
    const result = await api('/api/rental/rental_fee_customers?' + query);
    if (current != null && current !== ticket) return;
    rentalFeeCustomersState = result;
    rentalFeeCustomersMonth = result.month || rentalFeeCustomersMonth;
    renderRentalFeeCustomers();
  }

  function rentalFeeCustomerSitesHtml(company) {
    const sites = company.sites || [];
    const rows = sites.map((site) => {
      const stored = site.closing_inherited ? '' : (site.closing_day == null ? '' : String(site.closing_day));
      const billedClass = site.billed ? '' : ' rental-fees-unbilled';
      return '<tr class="' + billedClass.trim() + '" data-rental-fee-site-row="' + esc(String(site.site_id)) + '">'
        + '<td>' + esc(site.name || (site.site_id ? site.site_id : '—')) + '</td>'
        + '<td>' + esc(site.category_name || '') + '</td>'
        + '<td>' + closingDaySelectHtml(
          'data-rental-fee-closing="' + esc(String(company.customer_id)) + '" data-rental-fee-closing-site="' + esc(String(site.site_id)) + '"',
          stored,
          { site: true }
        ) + '</td>'
        + '<td>' + billedLabel(site.billed) + '</td>'
        + '<td>' + billedToggleButton(company.customer_id, site.site_id, site.billed) + '</td>'
        + '</tr>';
    }).join('');
    return '<tr class="rental-fees-customer-sites" data-rental-fee-customer-sites="' + esc(String(company.customer_id)) + '"><td colspan="4">'
      + '<table><thead><tr><th>拠点</th><th>カテゴリ</th><th>締め日</th><th>請求</th><th></th></tr></thead><tbody>'
      + (rows || '<tr><td colspan="5" class="empty">拠点がありません。</td></tr>')
      + '</tbody></table></td></tr>';
  }

  function renderRentalFeeCustomers() {
    const box = $('#rental-fees-customers');
    const body = $('#rental-fees-customers-rows');
    const monthInput = $('#rental-fees-customers-month');
    if (!box || !body) return;
    box.hidden = !rentalFeeCustomersOpen || !isRentalFeesPage();
    if (monthInput) monthInput.value = rentalFeeCustomersMonthValue();
    if (!rentalFeeCustomersOpen) return;
    const companies = rentalFeeCustomersState?.customers || [];
    if (!companies.length) {
      body.innerHTML = '<tr><td colspan="4" class="empty">表示できる顧客がありません。</td></tr>';
      return;
    }
    body.innerHTML = companies.map((company) => {
      const open = rentalFeeCustomersOpenIds.has(Number(company.customer_id));
      const billedClass = company.billed ? '' : ' rental-fees-unbilled';
      const stored = company.closing_day == null ? '' : String(company.closing_day);
      return '<tr class="rental-fees-customer-row' + billedClass + '" data-rental-fee-customer="' + esc(String(company.customer_id)) + '">'
        + '<td>' + esc(company.name || '') + '</td>'
        + '<td>' + closingDaySelectHtml(
          'data-rental-fee-closing="' + esc(String(company.customer_id)) + '" data-rental-fee-closing-site=""',
          stored
        ) + '</td>'
        + '<td>' + billedLabel(company.billed) + '</td>'
        + '<td>' + billedToggleButton(company.customer_id, null, company.billed) + '</td>'
        + '</tr>'
        + (open ? rentalFeeCustomerSitesHtml(company) : '');
    }).join('');
  }

  function invoiceYen(value) {
    if (value == null || value === '') return '—';
    return yen(value);
  }

  function invoiceLinesHtml(block, kind) {
    const showPeople = kind !== 'CL';
    const showCleaning = kind === 'リース' || kind === 'CL' || kind === 'all';
    let html = '';
    if (showPeople) {
      const people = block.people || [];
      html += '<table class="rental-invoice-table"><thead><tr><th>部署</th><th>着用者</th><th>管理番号</th><th>日数</th><th>金額</th></tr></thead><tbody>';
      html += people.length
        ? people.map((person) => '<tr><td>' + esc(person.department || '') + '</td><td>' + esc(person.name || '') + '</td><td>'
          + esc(person.employee_code || '') + '</td><td>' + esc(String(person.days || 0)) + '</td><td>'
          + (person.fee_unset ? '<span class="rental-fees-unset">料金未設定</span>' : esc(invoiceYen(person.amount)))
          + '</td></tr>').join('')
        : '<tr><td colspan="5" class="empty">対象者はいません。</td></tr>';
      html += '</tbody></table>';
    }
    if (showCleaning) {
      const rows = block.cleaning_rows || [];
      html += '<table class="rental-invoice-table"><thead><tr><th>商品</th><th>点数</th><th>単価</th><th>金額</th></tr></thead><tbody>';
      html += rows.length
        ? rows.map((row) => '<tr><td>' + esc(row.product_name || '') + '</td><td>' + esc(String(row.quantity || 0)) + '</td><td>'
          + (row.fee_unset ? '<span class="rental-fees-unset">単価未設定</span>' : esc(invoiceYen(row.unit_price)))
          + '</td><td>' + (row.fee_unset ? '—' : esc(invoiceYen(row.amount))) + '</td></tr>').join('')
        : '<tr><td colspan="4" class="empty">対象の納品はありません。</td></tr>';
      html += '</tbody></table>';
    }
    html += '<dl class="rental-invoice-totals">'
      + '<div><dt>小計</dt><dd>' + esc(invoiceYen(block.subtotal || 0)) + '</dd></div>'
      + '<div><dt>消費税</dt><dd>' + esc(invoiceYen(block.tax || 0)) + '</dd></div>'
      + '<div><dt>合計</dt><dd>' + esc(invoiceYen(block.total || 0)) + '</dd></div>'
      + '</dl>';
    return html;
  }

  function invoiceMonthLabel(month) {
    return String(month || '').replace('-', '年') + '月';
  }

  function invoiceSiteLabel(invoice) {
    if (!invoice) return '';
    if (invoice.scope === 'company') return '会社まとめ';
    return invoice.site_name || '';
  }

  function invoiceConfirmMessage(invoice) {
    return '次の請求書を確定しますか？\n'
      + '顧客　' + (invoice.customer_name || '') + '\n'
      + '拠点　' + invoiceSiteLabel(invoice) + '\n'
      + '対象月　' + invoiceMonthLabel(invoice.month) + '\n'
      + '区分　' + (invoice.kind || '') + '\n'
      + '税込合計　' + invoiceYen(invoice.total || 0);
  }

  function invoicePageHtml(invoice, options) {
    const issuer = $('#rental-invoice-issuer');
    const confirmed = invoice.status === 'confirmed';
    const monthLabel = invoiceMonthLabel(invoice.month);
    const siteId = invoice.legacy_all ? 'all' : (invoice.site_id || '');
    let html = '<article class="rental-invoice-page" data-rental-invoice-site="' + esc(siteId) + '">'
      + '<p class="rental-invoice-status">' + (confirmed ? '確定' : '下書き') + '</p>'
      + '<h3>請求書</h3>'
      + '<p>顧客名　' + esc(invoice.customer_name || '') + '</p>'
      + '<p>拠点名　' + esc(invoice.site_name || '') + '</p>'
      + '<p>対象月　' + esc(monthLabel) + '</p>'
      + '<p>発行元　' + esc((issuer && issuer.value) || invoice.issuer || '') + '</p>';
    if (invoice.scope === 'company') {
      (invoice.sites || []).forEach((site) => {
        html += '<h4>' + esc(site.site_name || '拠点') + '</h4>';
        html += invoiceLinesHtml(site, invoice.kind);
        html += '<p class="rental-invoice-site-sub">拠点小計　' + esc(invoiceYen(site.subtotal || 0)) + '</p>';
      });
      html += '<dl class="rental-invoice-totals rental-invoice-grand">'
        + '<div><dt>小計</dt><dd id="rental-invoice-subtotal">' + esc(invoiceYen(invoice.subtotal || 0)) + '</dd></div>'
        + '<div><dt>消費税</dt><dd id="rental-invoice-tax">' + esc(invoiceYen(invoice.tax || 0)) + '</dd></div>'
        + '<div><dt>合計</dt><dd id="rental-invoice-total">' + esc(invoiceYen(invoice.total || 0)) + '</dd></div>'
        + '</dl>';
    } else {
      html += invoiceLinesHtml(invoice, invoice.kind);
    }
    if (options && options.siteActions && catalog.canWrite) {
      html += '<div class="rental-invoice-actions">';
      const locked = tabViewStale ? ' disabled' : '';
      if (confirmed) {
        html += '<button type="button" data-rental-invoice-cancel-site="' + esc(siteId || 'all') + '"' + locked + '>確定取り消し</button>';
      } else if (!invoice.legacy_all) {
        html += '<button type="button" data-rental-invoice-confirm-site="' + esc(siteId) + '"' + locked + '>確定</button>';
      }
      html += '</div>';
    }
    html += '</article>';
    return html;
  }

  function renderRentalInvoice() {
    const sheet = $('#rental-invoice-sheet');
    const confirmBtn = $('#rental-invoice-confirm');
    const cancelBtn = $('#rental-invoice-cancel');
    if (!sheet) return;
    document.querySelectorAll('[data-rental-invoice-scope]').forEach((btn) => {
      btn.setAttribute('aria-pressed', btn.getAttribute('data-rental-invoice-scope') === rentalInvoiceScope ? 'true' : 'false');
    });
    const state = rentalInvoiceState;
    if (!state) {
      sheet.innerHTML = '';
      return;
    }
    const issuer = $('#rental-invoice-issuer');
    if (issuer && state.issuer && !issuer.value) issuer.value = state.issuer;
    const split = state.scope !== 'company' && !!state.split_by_site;
    const confirmed = state.status === 'confirmed';
    if (confirmBtn) confirmBtn.hidden = !catalog.canWrite || confirmed || split;
    if (cancelBtn) cancelBtn.hidden = !catalog.canWrite || !confirmed || split;
    if (split) {
      let html = '';
      if (state.legacy_invoice) html += invoicePageHtml(state.legacy_invoice, { siteActions: true });
      (state.invoices || []).forEach((invoice) => {
        html += invoicePageHtml(invoice, { siteActions: true });
      });
      sheet.innerHTML = html;
      syncInvoiceActionLock();
      return;
    }
    sheet.innerHTML = invoicePageHtml(state);
    syncInvoiceActionLock();
  }

  async function refreshRentalInvoice(current) {
    if (!selectedCustomerId) return;
    if (!rentalFeesHasSite()) {
      rentalInvoiceState = null;
      const invoiceBox = $('#rental-invoice');
      if (invoiceBox) invoiceBox.hidden = true;
      const sheet = $('#rental-invoice-sheet');
      if (sheet) sheet.innerHTML = '';
      const confirmBtn = $('#rental-invoice-confirm');
      const cancelBtn = $('#rental-invoice-cancel');
      if (confirmBtn) confirmBtn.hidden = true;
      if (cancelBtn) cancelBtn.hidden = true;
      return;
    }
    const invoiceBox = $('#rental-invoice');
    if (invoiceBox) invoiceBox.hidden = false;
    const query = new URLSearchParams({
      customer_id: String(cid()),
      month: rentalFeesMonth || currentMonthValue(),
      kind: rentalFeesKind || 'レンタル',
      scope: rentalInvoiceScope || 'site'
    });
    if (rentalInvoiceScope !== 'company' && rentalFeesSiteId && rentalFeesSiteId !== 'all') {
      query.set('site_id', rentalFeesSiteId);
    }
    const cacheGen = tabViewCacheGen;
    const result = await api('/api/rental/rental_invoice?' + query);
    if (current != null && current !== ticket) return;
    if (cacheGen !== tabViewCacheGen) return;
    rentalInvoiceState = result;
    tabViewStale = false;
    renderRentalInvoice();
  }

  function rememberFeesTabIfReady(cacheGen) {
    if (cacheGen !== tabViewCacheGen) return;
    if (!rentalFeesState || !deliveryViewState || !rentalInvoiceState) return;
    rememberTabView(tabViewCacheKey(), cacheGen);
  }

  async function saveRentalInvoice(action, siteId) {
    if (!catalog.canWrite || !rentalFeesHasSite()) return;
    const issuer = $('#rental-invoice-issuer');
    const body = {
      action,
      customer_id: cid(),
      month: rentalFeesMonth || currentMonthValue(),
      kind: rentalFeesKind || 'レンタル',
      scope: rentalInvoiceScope || 'site',
      issuer: issuer ? issuer.value : ''
    };
    if (rentalInvoiceScope !== 'company') body.site_id = siteId || rentalFeesSiteId || 'all';
    await api('/api/rental/rental_invoice', body);
    await refreshRentalInvoice();
  }

  async function confirmRentalInvoice(invoice, siteId) {
    if (!catalog.canWrite || !invoice || tabViewStale) return;
    if (!confirm(invoiceConfirmMessage(invoice))) return;
    await saveRentalInvoice('confirm', siteId);
  }

  async function cancelRentalInvoice(siteId) {
    if (!catalog.canWrite || tabViewStale) return;
    if (!confirm('確定を取り消して下書きに戻しますか？')) return;
    await saveRentalInvoice('cancel', siteId);
  }

  function rentalInvoiceBySite(siteId) {
    const state = rentalInvoiceState;
    if (!state) return null;
    if (state.legacy_invoice && (!siteId || siteId === 'all')) return state.legacy_invoice;
    if (state.split_by_site) {
      return (state.invoices || []).find((invoice) => String(invoice.site_id || '') === String(siteId || '')) || null;
    }
    return state;
  }

  function printRentalInvoice() {
    document.body.classList.add('rental-invoice-printing');
    window.print();
    document.body.classList.remove('rental-invoice-printing');
  }

  async function toggleRentalFeeCustomers() {
    if (!isRentalFeesPage()) return;
    if (rentalFeeCustomersOpen) {
      rentalFeeCustomersOpen = false;
      renderRentalFeeCustomers();
      syncRentalFeeCustomersChrome();
      return;
    }
    rentalFeeCustomersOpen = true;
    if (!rentalFeeCustomersMonth) rentalFeeCustomersMonth = rentalFeesMonth || currentMonthValue();
    syncRentalFeeCustomersChrome();
    await refreshRentalFeeCustomers();
    const box = $('#rental-fees-customers');
    if (box && typeof box.scrollIntoView === 'function') box.scrollIntoView({ block: 'start' });
  }

  async function saveRentalFeeCustomers(body) {
    try {
      const result = await api('/api/rental/rental_fee_customers', Object.assign({
        month: rentalFeeCustomersMonthValue()
      }, body));
      rentalFeeCustomersState = result;
      rentalFeeCustomersMonth = result.month || rentalFeeCustomersMonth;
      renderRentalFeeCustomers();
    } finally {
      if (isRentalFeesPage() && selectedCustomerId && rentalFeesHasSite()) {
        await refreshRentalInvoice();
      }
    }
  }

  async function refreshTransferList(current) {
    const kind = pageMode === 'transfers' ? 'applied' : 'scheduled';
    const result = await api('/api/rental/wearer_transfers?kind=' + encodeURIComponent(kind));
    if (current !== ticket) return;
    transferListRows = result.rows || [];
    const title = $('#transfer-list-title');
    const lead = $('#transfer-list-lead');
    if (title) title.textContent = kind === 'applied' ? '異動一覧' : '異動予定';
    if (lead) lead.textContent = descriptions[kind === 'applied' ? 'transfers' : 'transfer_schedules'];
    syncTransferKindTabs();
    renderTransferList();
  }

  function syncTransferKindTabs() {
    const tabs = $('#transfer-kind-tabs');
    if (!tabs) return;
    const kind = pageMode === 'transfers' ? 'applied' : 'scheduled';
    tabs.querySelectorAll('[data-transfer-list-kind]').forEach((btn) => {
      btn.classList.toggle('active', btn.dataset.transferListKind === kind);
    });
  }

  function switchTransferListKind(kind) {
    const nextMode = kind === 'applied' ? 'transfers' : 'transfer_schedules';
    if (pageMode === nextMode) return;
    switchPageMode(nextMode);
  }

  function emptyTransferProcessRow() {
    return {
      wearer_id: '',
      wearer_name: '',
      version: 0,
      from_site_id: '',
      from_site_name: 'すべて',
      from_department: '',
      from_department_name: 'すべて',
      to_site_id: '',
      to_site_name: '',
      site_provisional: false,
      to_department: '',
      to_department_id: '',
      department_provisional: false,
      contract_mode: '',
      contract_ids: [],
      contract_names: '',
    };
  }

  function transferProcessWearerSiteId(wearer) {
    return String(wearer?.site_id || '');
  }

  function transferProcessWearerSiteName(wearer) {
    if (!wearer) return '';
    const named = String(wearer.site_name || '').replace('（仮）', '').trim();
    if (named) return named;
    const siteId = transferProcessWearerSiteId(wearer);
    if (!siteId) return '';
    const site = (transferProcessState?.sites || []).find((item) => String(item.id) === siteId);
    return site ? String(site.name || '').replace('（仮）', '') : siteId;
  }

  function transferProcessWearerDepartment(wearer) {
    return String(wearer?.department || '').trim();
  }

  function transferProcessCurrentSiteKey(row) {
    const key = String(row?.from_site_id || '');
    return !key || key === TRANSFER_PROCESS_ALL ? '' : key;
  }

  function transferProcessCurrentDepartmentKey(row) {
    const key = String(row?.from_department || '');
    return !key || key === TRANSFER_PROCESS_ALL ? '' : key;
  }

  function transferProcessWearerMatchesSite(wearer, siteKey) {
    if (!siteKey) return true;
    const siteId = transferProcessWearerSiteId(wearer);
    if (siteKey === TRANSFER_PROCESS_NO_SITE) return !siteId;
    return siteId === siteKey;
  }

  function transferProcessWearerMatchesDepartment(wearer, departmentKey) {
    if (!departmentKey) return true;
    const department = transferProcessWearerDepartment(wearer);
    if (departmentKey === TRANSFER_PROCESS_NO_DEPARTMENT) return !department;
    return department === departmentKey;
  }

  function transferProcessWearerMatches(row, wearer) {
    return transferProcessWearerMatchesSite(wearer, transferProcessCurrentSiteKey(row))
      && transferProcessWearerMatchesDepartment(wearer, transferProcessCurrentDepartmentKey(row));
  }

  function fillTransferProcessCurrentFromWearer(row, wearer) {
    if (!row) return;
    if (!wearer) {
      row.from_site_id = '';
      row.from_site_name = 'すべて';
      row.from_department = '';
      row.from_department_name = 'すべて';
      return;
    }
    const siteId = transferProcessWearerSiteId(wearer);
    if (!siteId) {
      row.from_site_id = TRANSFER_PROCESS_NO_SITE;
      row.from_site_name = '拠点未設定';
    } else {
      row.from_site_id = siteId;
      row.from_site_name = transferProcessWearerSiteName(wearer) || siteId;
    }
    const department = transferProcessWearerDepartment(wearer);
    if (!department) {
      row.from_department = TRANSFER_PROCESS_NO_DEPARTMENT;
      row.from_department_name = '部署なし';
    } else {
      row.from_department = department;
      row.from_department_name = department;
    }
  }

  function clearTransferProcessWearer(row) {
    if (!row) return;
    row.wearer_id = '';
    row.wearer_name = '';
    row.version = 0;
    row.contract_mode = '';
    row.contract_ids = [];
    row.contract_names = '';
  }

  function transferProcessDepartmentKeysForSite(siteKey) {
    const keys = new Set();
    (transferProcessState?.wearers || []).forEach((wearer) => {
      if (!transferProcessWearerMatchesSite(wearer, siteKey)) return;
      const department = transferProcessWearerDepartment(wearer);
      keys.add(department || TRANSFER_PROCESS_NO_DEPARTMENT);
    });
    return keys;
  }

  function syncTransferProcessFilters(row) {
    if (!row) return;
    const siteKey = transferProcessCurrentSiteKey(row);
    const departmentKey = transferProcessCurrentDepartmentKey(row);
    if (departmentKey && !transferProcessDepartmentKeysForSite(siteKey).has(departmentKey)) {
      row.from_department = '';
      row.from_department_name = 'すべて';
    }
    if (row.wearer_id) {
      const wearer = transferProcessWearer(row.wearer_id);
      if (!wearer || !transferProcessWearerMatches(row, wearer)) clearTransferProcessWearer(row);
    }
  }

  function hydrateTransferProcessRow(row) {
    const next = Object.assign(emptyTransferProcessRow(), row || {});
    if (next.wearer_id) fillTransferProcessCurrentFromWearer(next, transferProcessWearer(next.wearer_id));
    return next;
  }

  function transferProcessPlanRow(row) {
    return {
      wearer_id: row.wearer_id || '',
      wearer_name: row.wearer_name || '',
      version: row.version || 0,
      to_site_id: row.to_site_id || '',
      to_site_name: row.to_site_name || '',
      site_provisional: !!row.site_provisional,
      to_department: row.to_department || '',
      to_department_id: row.to_department_id || '',
      department_provisional: !!row.department_provisional,
      contract_mode: row.contract_mode || '',
      contract_ids: Array.isArray(row.contract_ids) ? row.contract_ids.slice() : [],
      contract_names: row.contract_names || '',
    };
  }

  function syncTransferProcessChrome() {
    const box = $('#transfer-process');
    if (!box) return;
    const show = isTransferPage();
    box.hidden = !show;
    const need = $('#transfer-process-need-customer');
    const add = $('#transfer-process-add');
    const decide = $('#transfer-process-decide');
    const canEdit = show && !!selectedCustomerId && !!catalog.canWrite;
    if (need) need.hidden = !show || !!selectedCustomerId;
    if (add) add.hidden = !canEdit;
    if (decide) decide.hidden = !canEdit;
    if (!canEdit) {
      const rows = $('#transfer-process-rows');
      if (rows && !selectedCustomerId) rows.innerHTML = '';
    }
    syncTransferKindFrames();
  }

  async function refreshTransferProcess(current) {
    syncTransferProcessChrome();
    if (!isTransferPage() || !selectedCustomerId) {
      transferProcessState = null;
      return;
    }
    const result = await api('/api/rental/wearer_transfer_process?customer_id=' + encodeURIComponent(String(selectedCustomerId)));
    if (current !== ticket) return;
    transferProcessState = result;
    if (result.plan && Array.isArray(result.plan.rows) && result.plan.rows.length) {
      transferProcessRows = result.plan.rows.map((row) => hydrateTransferProcessRow(row));
    } else if (!transferProcessRows.length) {
      transferProcessRows = [emptyTransferProcessRow()];
    }
    renderTransferProcess();
  }

  function transferProcessWearer(id) {
    return (transferProcessState?.wearers || []).find((row) => Number(row.id) === Number(id)) || null;
  }

  function renderTransferProcess() {
    const box = $('#transfer-process-rows');
    const planBox = $('#transfer-process-plan');
    if (!box) return;
    syncTransferProcessChrome();
    if (planBox) planBox.hidden = !(transferProcessState && transferProcessState.plan);
    if (!selectedCustomerId || !catalog.canWrite) {
      box.innerHTML = '';
      return;
    }
    if (!transferProcessRows.length) transferProcessRows = [emptyTransferProcessRow()];
    box.innerHTML = transferProcessRows.map((row, index) => {
      const fromSiteLabel = row.from_site_name || 'すべて';
      const fromDepLabel = row.from_department_name || 'すべて';
      const wearerLabel = row.wearer_name || '着用者';
      const siteLabel = row.to_site_name || '異動先拠点';
      const depLabel = row.to_department || '部署';
      const contractLabel = row.contract_names || '契約';
      return '<div class="transfer-process-row" data-transfer-process-row="' + index + '">'
        + '<div class="structure-category-wrap"><span class="transfer-process-filter-label">今の拠点</span><button type="button" class="structure-category-btn" data-transfer-process-pick="from_site" data-index="' + index + '">' + esc(fromSiteLabel) + ' ▾</button>'
        + '<div class="structure-category-pop" data-transfer-process-pop="from_site" data-index="' + index + '" hidden><input type="search" data-transfer-process-search="from_site" placeholder="拠点を検索" autocomplete="off"><div role="listbox" data-transfer-process-options="from_site"></div></div></div>'
        + '<div class="structure-category-wrap"><span class="transfer-process-filter-label">今の部署</span><button type="button" class="structure-category-btn" data-transfer-process-pick="from_department" data-index="' + index + '">' + esc(fromDepLabel) + ' ▾</button>'
        + '<div class="structure-category-pop" data-transfer-process-pop="from_department" data-index="' + index + '" hidden><input type="search" data-transfer-process-search="from_department" placeholder="部署を検索" autocomplete="off"><div role="listbox" data-transfer-process-options="from_department"></div></div></div>'
        + '<div class="structure-category-wrap"><button type="button" class="structure-category-btn" data-transfer-process-pick="wearer" data-index="' + index + '">' + esc(wearerLabel) + ' ▾</button>'
        + '<div class="structure-category-pop" data-transfer-process-pop="wearer" data-index="' + index + '" hidden><input type="search" data-transfer-process-search="wearer" placeholder="着用者を検索" autocomplete="off"><div role="listbox" data-transfer-process-options="wearer"></div></div></div>'
        + '<div class="structure-category-wrap"><button type="button" class="structure-category-btn" data-transfer-process-pick="site" data-index="' + index + '">' + esc(siteLabel) + ' ▾</button>'
        + '<div class="structure-category-pop" data-transfer-process-pop="site" data-index="' + index + '" hidden><input type="search" data-transfer-process-search="site" placeholder="拠点を検索" autocomplete="off"><div role="listbox" data-transfer-process-options="site"></div></div></div>'
        + '<div class="structure-category-wrap"><button type="button" class="structure-category-btn" data-transfer-process-pick="department" data-index="' + index + '">' + esc(depLabel) + ' ▾</button>'
        + '<div class="structure-category-pop" data-transfer-process-pop="department" data-index="' + index + '" hidden><input type="search" data-transfer-process-search="department" placeholder="部署を検索" autocomplete="off"><div role="listbox" data-transfer-process-options="department"></div></div></div>'
        + '<div>' + esc(contractLabel) + '</div>'
        + '<button type="button" data-transfer-process-remove="' + index + '">削除</button>'
        + '</div>';
    }).join('');
  }

  function transferProcessFilterChoices(choices, term) {
    const q = normalize(term || '');
    return choices.filter((choice) => !q || normalize(choice.name || '').includes(q));
  }

  function transferProcessChoices(kind, term, index) {
    const q = normalize(term || '');
    const row = transferProcessRows[Number(index)] || emptyTransferProcessRow();
    if (kind === 'from_site') {
      const choices = [{ id: TRANSFER_PROCESS_ALL, name: 'すべて' }];
      const seen = new Set();
      let hasNoSite = false;
      (transferProcessState?.wearers || []).forEach((wearer) => {
        const siteId = transferProcessWearerSiteId(wearer);
        if (!siteId) {
          hasNoSite = true;
          return;
        }
        if (seen.has(siteId)) return;
        seen.add(siteId);
        choices.push({ id: siteId, name: transferProcessWearerSiteName(wearer) || siteId });
      });
      if (hasNoSite) choices.push({ id: TRANSFER_PROCESS_NO_SITE, name: '拠点未設定' });
      return transferProcessFilterChoices(choices, term);
    }
    if (kind === 'from_department') {
      const choices = [{ id: TRANSFER_PROCESS_ALL, name: 'すべて' }];
      const seen = new Set();
      let hasNoDepartment = false;
      const siteKey = transferProcessCurrentSiteKey(row);
      (transferProcessState?.wearers || []).forEach((wearer) => {
        if (!transferProcessWearerMatchesSite(wearer, siteKey)) return;
        const department = transferProcessWearerDepartment(wearer);
        if (!department) {
          hasNoDepartment = true;
          return;
        }
        if (seen.has(department)) return;
        seen.add(department);
        choices.push({ id: department, name: department });
      });
      if (hasNoDepartment) choices.push({ id: TRANSFER_PROCESS_NO_DEPARTMENT, name: '部署なし' });
      return transferProcessFilterChoices(choices, term);
    }
    if (kind === 'wearer') {
      return (transferProcessState?.wearers || [])
        .filter((wearer) => transferProcessWearerMatches(row, wearer))
        .filter((wearer) => !q || normalize((wearer.name || '') + ' ' + (wearer.employee_code || '')).includes(q))
        .map((wearer) => ({ id: String(wearer.id), name: wearer.name || '' }));
    }
    if (kind === 'site') {
      const sites = (transferProcessState?.sites || [])
        .filter((item) => !q || normalize(item.name || '').includes(q))
        .map((item) => ({ id: String(item.id), name: item.name || '' }));
      if (term && !sites.some((item) => normalize(item.name) === normalize(term))) {
        sites.push({ id: '__new__', name: '「' + term + '」を仮登録' });
      }
      return sites;
    }
    const deps = (transferProcessState?.departments || [])
      .filter((item) => !q || normalize(item.name || '').includes(q))
      .map((item) => ({ id: String(item.id || item.name), name: item.name || '' }));
    if (term && !deps.some((item) => normalize(String(item.name).replace('（仮）', '')) === normalize(term))) {
      deps.push({ id: '__new__', name: '「' + term + '」を仮登録' });
    }
    return deps;
  }

  function fillTransferProcessOptions(kind, index, term) {
    const pop = document.querySelector('[data-transfer-process-pop="' + kind + '"][data-index="' + index + '"]');
    const box = pop?.querySelector('[data-transfer-process-options="' + kind + '"]');
    if (!box) return;
    const choices = transferProcessChoices(kind, term, index);
    box.innerHTML = choices.length
      ? choices.map((choice) => '<div role="option" data-transfer-process-option="' + esc(choice.id) + '" data-name="' + esc(choice.name) + '">' + esc(choice.name) + '</div>').join('')
      : '<div class="customer-no-match" role="status">一致する候補がありません</div>';
  }

  function closeTransferProcessPops() {
    document.querySelectorAll('[data-transfer-process-pop]').forEach((pop) => { pop.hidden = true; });
  }

  function applyTransferProcessChoice(kind, index, id, name) {
    const row = transferProcessRows[index];
    if (!row) return;
    if (kind === 'from_site') {
      if (!id || id === TRANSFER_PROCESS_ALL) {
        row.from_site_id = '';
        row.from_site_name = 'すべて';
      } else if (id === TRANSFER_PROCESS_NO_SITE) {
        row.from_site_id = TRANSFER_PROCESS_NO_SITE;
        row.from_site_name = '拠点未設定';
      } else {
        row.from_site_id = String(id);
        row.from_site_name = String(name || '').replace('（仮）', '') || String(id);
      }
      syncTransferProcessFilters(row);
    } else if (kind === 'from_department') {
      if (!id || id === TRANSFER_PROCESS_ALL) {
        row.from_department = '';
        row.from_department_name = 'すべて';
      } else if (id === TRANSFER_PROCESS_NO_DEPARTMENT) {
        row.from_department = TRANSFER_PROCESS_NO_DEPARTMENT;
        row.from_department_name = '部署なし';
      } else {
        row.from_department = String(name || id);
        row.from_department_name = String(name || id);
      }
      syncTransferProcessFilters(row);
    } else if (kind === 'wearer') {
      const wearer = transferProcessWearer(id);
      row.wearer_id = wearer ? wearer.id : '';
      row.wearer_name = wearer ? (wearer.name || '') : '';
      row.version = wearer ? wearer.version : 0;
      row.contract_mode = '';
      row.contract_ids = wearer ? (wearer.contract_ids || []).slice() : [];
      row.contract_names = wearer ? (wearer.contracts || []).map((item) => item.name).join('、') : '';
      if (wearer) fillTransferProcessCurrentFromWearer(row, wearer);
    } else if (kind === 'site') {
      if (id === '__new__') {
        const typed = String(name || '').replace(/^「/, '').replace(/」を仮登録$/, '');
        row.to_site_id = '';
        row.to_site_name = typed;
        row.site_provisional = true;
      } else {
        const site = (transferProcessState?.sites || []).find((item) => String(item.id) === String(id));
        row.to_site_id = site ? String(site.id) : '';
        row.to_site_name = site ? String(site.name || '').replace('（仮）', '') : '';
        row.site_provisional = !!(site && site.provisional);
      }
    } else if (id === '__new__') {
      const typed = String(name || '').replace(/^「/, '').replace(/」を仮登録$/, '');
      row.to_department_id = '';
      row.to_department = typed;
      row.department_provisional = true;
    } else {
      const dep = (transferProcessState?.departments || []).find((item) => String(item.id || item.name) === String(id) || item.name === name);
      row.to_department_id = dep ? String(dep.id || '') : '';
      row.to_department = dep ? String(dep.name || '').replace('（仮）', '') : String(name || '').replace('（仮）', '');
      row.department_provisional = !!(dep && dep.provisional);
    }
    closeTransferProcessPops();
    renderTransferProcess();
  }

  function transferProcessReadyRows() {
    return transferProcessRows.filter((row) => row.wearer_id && (row.to_site_id || row.to_site_name) && row.to_department);
  }

  function transferProcessPlanPayload() {
    return {
      customer_id: selectedCustomerId,
      rows: transferProcessRows
        .filter((row) => row.wearer_id || row.to_site_name || row.to_department)
        .map((row) => transferProcessPlanRow(row)),
    };
  }

  async function saveTransferProcessPlan() {
    if (!selectedCustomerId || !catalog.canWrite) return;
    const payload = transferProcessPlanPayload();
    if (!payload.rows.length) return;
    await api('/api/rental/wearer_transfer_plan', payload);
  }

  function transferProcessContractUrl() {
    const u = new URL('/customer-contracts', location.origin);
    u.searchParams.set('page', 'organization');
    if (selectedCustomerId) u.searchParams.set('customer_id', String(selectedCustomerId));
    u.searchParams.set('return_to', rentalDeskReturnUrl());
    return u.pathname + u.search;
  }

  function openTransferProcessContractStep() {
    const dlg = $('#transfer-process-contract-dialog');
    const row = transferProcessPending[transferProcessContractIndex];
    if (!dlg || !row) return;
    const wearer = transferProcessWearer(row.wearer_id);
    const current = (wearer && wearer.contracts) || [];
    $('#transfer-process-contract-title').textContent = (row.wearer_name || '着用者') + 'の契約';
    $('#transfer-process-contract-lead').textContent = current.length
      ? ('今の契約（' + current.map((item) => item.name).join('、') + '）を異動先でも使いますか？')
      : '使う契約を選んでください。';
    const carry = $('#transfer-process-contract-carry');
    const pick = $('#transfer-process-contract-pick');
    if (carry) carry.hidden = !current.length;
    if (pick) pick.hidden = !!current.length;
    if (!current.length) renderTransferProcessContractOptions();
    if (!dlg.open) dlg.showModal();
  }

  function renderTransferProcessContractOptions() {
    const box = $('#transfer-process-contract-options');
    if (!box) return;
    const contracts = transferProcessState?.contracts || [];
    box.innerHTML = contracts.length
      ? contracts.map((item) => '<label><input type="checkbox" data-transfer-process-contract="' + esc(String(item.id)) + '"> ' + esc(item.name || '') + '</label>').join('')
      : '<p class="muted">登録済みの契約がありません。</p>';
  }

  function finishTransferProcessContract(mode, ids, names) {
    const row = transferProcessPending[transferProcessContractIndex];
    if (!row) return;
    row.contract_mode = mode;
    row.contract_ids = ids || [];
    row.contract_names = names || '';
    transferProcessContractIndex += 1;
    if (transferProcessContractIndex < transferProcessPending.length) {
      openTransferProcessContractStep();
      return;
    }
    const dlg = $('#transfer-process-contract-dialog');
    if (dlg?.open) dlg.close();
    openTransferProcessConfirm();
  }

  function openTransferProcessConfirm() {
    const dlg = $('#transfer-process-confirm-dialog');
    const body = $('#transfer-process-confirm-rows');
    if (!dlg || !body) return;
    body.innerHTML = transferProcessPending.map((row) => (
      '<tr><td>' + esc(row.wearer_name || '') + '</td><td>'
      + esc((row.to_site_name || '') + ' ／ ' + (row.to_department || ''))
      + (row.site_provisional || row.department_provisional ? '（仮）' : '')
      + '</td><td>' + esc(row.contract_names || (row.contract_mode === 'carry' ? '引き継ぐ' : '')) + '</td></tr>'
    )).join('');
    if (!dlg.open) dlg.showModal();
  }

  async function startTransferProcessDecide() {
    const errorBox = $('#transfer-process-error');
    if (errorBox) errorBox.textContent = '';
    const rows = transferProcessReadyRows();
    if (!rows.length) {
      if (errorBox) errorBox.textContent = '着用者と異動先を選んでください。';
      return;
    }
    transferProcessPending = rows.map((row) => {
      const wearer = transferProcessWearer(row.wearer_id);
      return Object.assign({}, row, { version: wearer ? wearer.version : row.version });
    });
    transferProcessContractIndex = 0;
    openTransferProcessContractStep();
  }

  async function runTransferProcess() {
    const errorBox = $('#transfer-process-error');
    try {
      await api('/api/rental/wearer_transfer_process', {
        customer_id: selectedCustomerId,
        items: transferProcessPending.map((row) => ({
          wearer_id: Number(row.wearer_id),
          version: Number(row.version),
          to_site_id: row.to_site_id || '',
          to_site_name: row.to_site_name || '',
          to_department: row.to_department || '',
          contract_mode: row.contract_mode || 'carry',
          contract_ids: row.contract_ids || [],
        })),
      });
      const dlg = $('#transfer-process-confirm-dialog');
      if (dlg?.open) dlg.close();
      transferProcessRows = [emptyTransferProcessRow()];
      transferProcessPending = [];
      notice('異動しました。');
      catalog = await api('/api/rental/catalog');
      await refresh();
    } catch (e) {
      if (errorBox) errorBox.textContent = e.message || '異動できませんでした。';
      error(e);
    }
  }

  function transferListRowHtml(row) {
    const cancelBtn = catalog.canWrite
      ? `<button type="button" data-cancel-transfer="${row.id}">取消</button>`
      : '';
    const unitKind = row.kind === 'unit';
    return '<tr data-transfer-row="' + esc(String(row.id)) + '" data-transfer-kind="' + esc(row.kind || 'wearer') + '">'
      + '<td>' + esc(row.customer_name || '') + '</td>'
      + '<td>' + esc(unitKind ? (row.barcode || '') : '') + '</td>'
      + '<td>' + esc(row.wearer_name || '') + '</td>'
      + '<td>' + esc(unitKind ? (row.from_wearer_name || '') : '') + '</td>'
      + '<td>' + esc(unitKind ? (row.to_wearer_name || '') : '') + '</td>'
      + '<td>' + esc(row.transfer_date || '') + '</td>'
      + '<td>' + esc(row.from_site_name || '') + '</td>'
      + '<td>' + esc(row.to_site_name || '') + '</td>'
      + '<td>' + cancelBtn + '</td>'
      + '</tr>';
  }

  function renderTransferList() {
    const body = $('#transfer-list-rows');
    if (!body) return;
    const rows = transferListRows;
    if (!rows.length) {
      body.innerHTML = '<tr><td colspan="9" class="empty">該当する異動はありません。</td></tr>';
      return;
    }
    const chunk = 120;
    if (rows.length <= chunk) {
      body.innerHTML = rows.map(transferListRowHtml).join('');
      return;
    }
    const ticketAtStart = ticket;
    body.innerHTML = rows.slice(0, chunk).map(transferListRowHtml).join('');
    let offset = chunk;
    const paintMore = () => {
      if (ticketAtStart !== ticket || $('#transfer-list-rows') !== body) return;
      const next = rows.slice(offset, offset + chunk);
      if (!next.length) return;
      body.insertAdjacentHTML('beforeend', next.map(transferListRowHtml).join(''));
      offset += chunk;
      if (offset < rows.length) {
        if (typeof requestAnimationFrame === 'function') requestAnimationFrame(paintMore);
        else setTimeout(paintMore, 0);
      }
    };
    if (typeof requestAnimationFrame === 'function') requestAnimationFrame(paintMore);
    else setTimeout(paintMore, 0);
  }

  async function cancelWearerTransfer(transferId, kind) {
    const row = transferListRows.find((item) => Number(item.id) === Number(transferId) && String(item.kind || 'wearer') === String(kind || item.kind || 'wearer'));
    if (!row || !catalog.canWrite) return;
    const scheduled = pageMode !== 'transfers';
    const unitKind = row.kind === 'unit';
    const label = unitKind
      ? ('バーコード ' + (row.barcode || '') + '（' + (row.from_wearer_name || row.wearer_name || '着用者') + ' → ' + (row.to_wearer_name || '') + '）')
      : (row.wearer_name || 'この着用者');
    const confirmText = scheduled
      ? label + 'の異動予定を取り消します。よろしいですか？'
      : label + 'の異動を取り消します。よろしいですか？';
    if (!confirm(confirmText)) return;
    try {
      await api(unitKind ? '/api/rental/unit_transfer' : '/api/rental/wearer_transfer', {
        action: 'cancel',
        transfer_id: Number(row.id),
      });
      notice(scheduled ? '異動予定を取り消しました。' : '異動を取り消しました。');
      await refresh();
    } catch (e) {
      error(e);
    }
  }

  function syncTransferKindFrames() {
    const personnel = $('#personnel-transfer-frame');
    const product = $('#product-transfer-frame');
    const process = $('#transfer-process');
    const panel = $('#barcode-transfer-panel');
    if (personnel) personnel.hidden = !process || process.hidden;
    if (product) product.hidden = !panel || panel.hidden;
  }

  function syncBarcodeTransferPanel() {
    const panel = $('#barcode-transfer-panel');
    if (!panel) return;
    const show = isTransferPage() && !!selectedCustomerId && !!catalog.canWrite;
    panel.hidden = !show;
    if (!show) {
      closeBarcodeTransferWearerPop();
      closeBarcodeTransferWearerDialog();
    }
    syncTransferKindFrames();
  }

  function resetBarcodeTransferLookup() {
    const errorBox = $('#barcode-transfer-lookup-error');
    const statusBox = $('#barcode-transfer-lookup-status');
    if (errorBox) errorBox.textContent = '';
    if (statusBox) statusBox.textContent = '';
    if (!unitTransferBatchMode) unitTransferTarget = null;
  }

  function unitTransferSummaryText(target) {
    if (!target) return '';
    const product = productLabel(target.customer_product_id, target.product_id, '', target.custom_item_name);
    return 'バーコード ' + (target.barcode || '')
      + ' ／ 商品 ' + product
      + ' ／ 今の着用者 ' + (target.wearer_name || '')
      + ' ／ 今の拠点 ' + (target.site_name || '未設定');
  }

  function barcodeTransferProductText(target) {
    return productLabel(target.customer_product_id, target.product_id, '', target.custom_item_name);
  }

  function renderBarcodeTransferQueue() {
    const found = $('#barcode-transfer-found');
    const countBox = $('#barcode-transfer-found-count');
    const rowsBox = $('#barcode-transfer-rows');
    if (!found || !rowsBox) return;
    const items = barcodeTransferQueue;
    found.hidden = items.length === 0;
    if (countBox) countBox.textContent = items.length ? ('対象 ' + items.length + '件') : '';
    rowsBox.innerHTML = items.map((item) => (
      '<tr data-barcode-transfer-row="' + esc(item.barcode || '') + '">'
      + '<td>' + esc(item.barcode || '') + '</td>'
      + '<td class="wrap">' + esc(barcodeTransferProductText(item)) + '</td>'
      + '<td>' + esc(item.wearer_name || '') + '</td>'
      + '<td>' + esc(item.site_name || '未設定') + '</td>'
      + '<td><button type="button" data-barcode-transfer-remove="' + esc(item.barcode || '') + '">外す</button></td>'
      + '</tr>'
    )).join('');
  }

  function clearBarcodeTransferQueue() {
    barcodeTransferQueue = [];
    const input = $('#barcode-transfer-code');
    if (input) input.value = '';
    resetBarcodeTransferLookup();
    renderBarcodeTransferQueue();
    resetBarcodeTransferWearerPicker();
  }

  function focusBarcodeTransferInput() {
    const input = $('#barcode-transfer-code');
    if (!input) return;
    input.value = '';
    input.focus();
  }

  function removeBarcodeTransferQueueItem(barcode) {
    const code = String(barcode || '');
    barcodeTransferQueue = barcodeTransferQueue.filter((item) => String(item.barcode || '') !== code);
    renderBarcodeTransferQueue();
    focusBarcodeTransferInput();
  }

  async function lookupBarcodeTransfer() {
    const errorBox = $('#barcode-transfer-lookup-error');
    const statusBox = $('#barcode-transfer-lookup-status');
    if (errorBox) errorBox.textContent = '';
    if (statusBox) statusBox.textContent = '';
    const barcode = String($('#barcode-transfer-code')?.value || '').trim();
    if (!barcode) {
      if (errorBox) errorBox.textContent = 'バーコード番号を入力してください。';
      return;
    }
    try {
      const result = await api('/api/rental/unit_transfer_lookup?' + new URLSearchParams({
        customer_id: String(cid()),
        barcode,
      }));
      const code = String(result.barcode || barcode);
      if (barcodeTransferQueue.some((item) => String(item.barcode || '') === code)) {
        if (statusBox) statusBox.textContent = 'このバーコードはすでに一覧にあります。';
        focusBarcodeTransferInput();
        return;
      }
      barcodeTransferQueue.push(result);
      renderBarcodeTransferQueue();
      focusBarcodeTransferInput();
    } catch (e) {
      if (errorBox) errorBox.textContent = e.message || '確認できませんでした。';
    }
  }

  function barcodeTransferLoanStatusLabel(loan) {
    const kind = loanStatusKind(loan);
    if (kind === 'unreturned') return '未返却';
    if (kind === 'returned') return loan && loan.unit_status === '廃棄' ? '廃棄' : '返却済';
    return '使用中';
  }

  function barcodeTransferLoanSelectable(loan) {
    return loanStatusKind(loan) === 'in_use';
  }

  function resetBarcodeTransferWearerFilters() {
    barcodeTransferWearerSiteId = '';
    barcodeTransferWearerDepartment = '';
    const siteSelect = $('#barcode-transfer-wearer-site');
    const departmentSelect = $('#barcode-transfer-wearer-department');
    if (siteSelect) siteSelect.value = '';
    if (departmentSelect) departmentSelect.value = '';
  }

  function resetBarcodeTransferWearerPicker() {
    barcodeTransferWearerId = null;
    barcodeTransferWearerLoans = [];
    const btn = $('#barcode-transfer-wearer-btn');
    if (btn) {
      btn.textContent = '着用者 ▾';
      btn.setAttribute('aria-expanded', 'false');
    }
    const search = $('#barcode-transfer-wearer-search');
    if (search) search.value = '';
    resetBarcodeTransferWearerFilters();
    closeBarcodeTransferWearerPop();
    closeBarcodeTransferWearerDialog();
  }

  function closeBarcodeTransferWearerPop() {
    const pop = $('#barcode-transfer-wearer-pop');
    const btn = $('#barcode-transfer-wearer-btn');
    if (pop) pop.hidden = true;
    if (btn) btn.setAttribute('aria-expanded', 'false');
  }

  function closeBarcodeTransferWearerDialog() {
    const dlg = $('#barcode-transfer-wearer-dialog');
    if (dlg && dlg.open) dlg.close();
    barcodeTransferWearerLoans = [];
  }

  async function loadBarcodeTransferWearers() {
    if (transferProcessState && Array.isArray(transferProcessState.wearers)) {
      barcodeTransferWearers = transferProcessState.wearers.filter((wearer) => wearer.status !== '退職');
      return barcodeTransferWearers;
    }
    const result = await records('wearers', { all: 1 });
    barcodeTransferWearers = (result.rows || []).filter((wearer) => wearer.status !== '退職');
    return barcodeTransferWearers;
  }

  function barcodeTransferWearerSiteKey(wearer) {
    return String(wearer?.site_id || '');
  }

  function barcodeTransferWearerSiteName(wearer) {
    if (!wearer) return '';
    const named = String(wearer.site_name || '').replace('（仮）', '').trim();
    if (named) return named;
    const siteId = barcodeTransferWearerSiteKey(wearer);
    if (!siteId) return '';
    const fromProcess = (transferProcessState?.sites || []).find((item) => String(item.id) === siteId);
    if (fromProcess) return String(fromProcess.name || '').replace('（仮）', '');
    const fromCatalog = (catalog.sites || []).find((item) => String(item.id) === siteId);
    return fromCatalog ? String(fromCatalog.name || '').replace('（仮）', '') : siteId;
  }

  function barcodeTransferWearerDepartmentName(wearer) {
    return String(wearer?.department || '').trim();
  }

  function barcodeTransferWearerMatchesSite(wearer, siteId) {
    if (!siteId) return true;
    return barcodeTransferWearerSiteKey(wearer) === String(siteId);
  }

  function barcodeTransferWearerMatchesDepartment(wearer, department) {
    if (!department) return true;
    return barcodeTransferWearerDepartmentName(wearer) === String(department);
  }

  function fillBarcodeTransferWearerSiteOptions() {
    const select = $('#barcode-transfer-wearer-site');
    if (!select) return;
    const seen = new Set();
    const choices = [];
    barcodeTransferWearers.forEach((wearer) => {
      const siteId = barcodeTransferWearerSiteKey(wearer);
      if (!siteId || seen.has(siteId)) return;
      seen.add(siteId);
      choices.push({ id: siteId, name: barcodeTransferWearerSiteName(wearer) || siteId });
    });
    const current = barcodeTransferWearerSiteId;
    select.innerHTML = '<option value="">すべて</option>'
      + choices.map((choice) => '<option value="' + esc(choice.id) + '">' + esc(choice.name) + '</option>').join('');
    select.value = current && seen.has(current) ? current : '';
    barcodeTransferWearerSiteId = select.value;
  }

  function fillBarcodeTransferWearerDepartmentOptions() {
    const select = $('#barcode-transfer-wearer-department');
    if (!select) return;
    const seen = new Set();
    const choices = [];
    barcodeTransferWearers.forEach((wearer) => {
      if (!barcodeTransferWearerMatchesSite(wearer, barcodeTransferWearerSiteId)) return;
      const department = barcodeTransferWearerDepartmentName(wearer);
      if (!department || seen.has(department)) return;
      seen.add(department);
      choices.push(department);
    });
    const current = barcodeTransferWearerDepartment;
    select.innerHTML = '<option value="">すべて</option>'
      + choices.map((name) => '<option value="' + esc(name) + '">' + esc(name) + '</option>').join('');
    select.value = current && seen.has(current) ? current : '';
    barcodeTransferWearerDepartment = select.value;
  }

  function fillBarcodeTransferWearerOptions(term) {
    const box = $('#barcode-transfer-wearer-options');
    if (!box) return;
    const q = normalize(term || '');
    const choices = barcodeTransferWearers.filter((wearer) => (
      barcodeTransferWearerMatchesSite(wearer, barcodeTransferWearerSiteId)
      && barcodeTransferWearerMatchesDepartment(wearer, barcodeTransferWearerDepartment)
      && (!q || normalize((wearer.name || '') + ' ' + (wearer.employee_code || '')).includes(q))
    ));
    box.innerHTML = choices.length
      ? choices.map((wearer) => {
        const meta = [barcodeTransferWearerSiteName(wearer), barcodeTransferWearerDepartmentName(wearer)]
          .filter(Boolean)
          .join(' ・ ');
        return '<div role="option" data-barcode-transfer-wearer="' + esc(String(wearer.id)) + '"'
          + (Number(wearer.id) === Number(barcodeTransferWearerId) ? ' aria-selected="true"' : '')
          + '><span class="barcode-transfer-wearer-name">' + esc(wearer.name || '') + '</span>'
          + (meta ? '<small>' + esc(meta) + '</small>' : '')
          + '</div>';
      }).join('')
      : '<div class="customer-no-match" role="status">一致する候補がありません</div>';
  }

  function refreshBarcodeTransferWearerChoices() {
    fillBarcodeTransferWearerSiteOptions();
    fillBarcodeTransferWearerDepartmentOptions();
    fillBarcodeTransferWearerOptions($('#barcode-transfer-wearer-search')?.value || '');
  }

  async function openBarcodeTransferWearerPop() {
    const pop = $('#barcode-transfer-wearer-pop');
    const btn = $('#barcode-transfer-wearer-btn');
    const search = $('#barcode-transfer-wearer-search');
    if (!pop || !btn) return;
    const wasOpen = !pop.hidden;
    closeBarcodeTransferWearerPop();
    if (wasOpen) return;
    await loadBarcodeTransferWearers();
    pop.hidden = false;
    btn.setAttribute('aria-expanded', 'true');
    if (search) search.value = '';
    resetBarcodeTransferWearerFilters();
    refreshBarcodeTransferWearerChoices();
    search?.focus();
  }

  async function fetchBarcodeTransferWearerLoans(wearerId) {
    const rows = [];
    let page = 1;
    let total = 0;
    do {
      const result = await records('loans', { wearer_id: wearerId, page });
      const chunk = result.rows || [];
      rows.push(...chunk);
      total = Number(result.total || rows.length);
      if (!chunk.length) break;
      page += 1;
    } while (rows.length < total && page < 20);
    return rows;
  }

  function renderBarcodeTransferWearerPopup() {
    const rowsBox = $('#barcode-transfer-wearer-rows');
    const empty = $('#barcode-transfer-wearer-empty');
    const allBox = $('#barcode-transfer-wearer-all');
    const tableWrap = $('#barcode-transfer-wearer-dialog .table-wrap');
    if (!rowsBox) return;
    const loans = barcodeTransferWearerLoans;
    if (empty) empty.hidden = loans.length > 0;
    if (tableWrap) tableWrap.hidden = loans.length === 0;
    rowsBox.innerHTML = loans.map((loan) => {
      const selectable = barcodeTransferLoanSelectable(loan);
      const product = uniformListProductName(loan.customer_product_id, loan.product_id, loan.contract_display_name, loan.custom_item_name);
      const size = sizeDisplayText(loan.size, loan.customer_product_id, loan.custom_item_key);
      return '<tr data-barcode-transfer-wearer-loan="' + esc(String(loan.barcode || '')) + '">'
        + '<td class="check-cell"><input type="checkbox" data-barcode-transfer-wearer-check value="' + esc(String(loan.barcode || '')) + '"'
        + (selectable ? '' : ' disabled') + ' aria-label="選択"></td>'
        + '<td>' + esc(loan.barcode || '') + '</td>'
        + '<td class="wrap">' + esc(product) + '</td>'
        + '<td>' + esc(size || '') + '</td>'
        + '<td>' + esc(barcodeTransferLoanStatusLabel(loan)) + '</td>'
        + '</tr>';
    }).join('');
    if (allBox) {
      allBox.checked = false;
      allBox.disabled = !loans.some((loan) => barcodeTransferLoanSelectable(loan));
    }
  }

  function syncBarcodeTransferWearerAllBox() {
    const allBox = $('#barcode-transfer-wearer-all');
    if (!allBox) return;
    const boxes = [...document.querySelectorAll('#barcode-transfer-wearer-rows [data-barcode-transfer-wearer-check]:not(:disabled)')];
    allBox.checked = boxes.length > 0 && boxes.every((box) => box.checked);
  }

  async function openBarcodeTransferWearerPopup(wearer) {
    const dlg = $('#barcode-transfer-wearer-dialog');
    if (!dlg || !wearer) return;
    barcodeTransferWearerId = wearer.id;
    const btn = $('#barcode-transfer-wearer-btn');
    if (btn) btn.textContent = (wearer.name || '着用者') + ' ▾';
    const nameBox = $('#barcode-transfer-wearer-name');
    if (nameBox) nameBox.textContent = wearer.name || '';
    const errorBox = $('#barcode-transfer-wearer-error');
    if (errorBox) errorBox.textContent = '';
    barcodeTransferWearerLoans = await fetchBarcodeTransferWearerLoans(wearer.id);
    renderBarcodeTransferWearerPopup();
    if (!dlg.open) dlg.showModal();
  }

  async function confirmBarcodeTransferWearerPopup() {
    const errorBox = $('#barcode-transfer-wearer-error');
    const lookupError = $('#barcode-transfer-lookup-error');
    if (errorBox) errorBox.textContent = '';
    const codes = [...document.querySelectorAll('#barcode-transfer-wearer-rows [data-barcode-transfer-wearer-check]:checked')]
      .map((box) => String(box.value || '').trim())
      .filter(Boolean);
    if (!codes.length) {
      if (errorBox) errorBox.textContent = 'バーコードを選んでください。';
      return;
    }
    const failures = [];
    for (const barcode of codes) {
      try {
        const result = await api('/api/rental/unit_transfer_lookup?' + new URLSearchParams({
          customer_id: String(cid()),
          barcode,
        }));
        const code = String(result.barcode || barcode);
        if (barcodeTransferQueue.some((item) => String(item.barcode || '') === code)) continue;
        barcodeTransferQueue.push(result);
      } catch (e) {
        failures.push(barcode + ': ' + (e.message || '確認できませんでした。'));
      }
    }
    renderBarcodeTransferQueue();
    if (failures.length) {
      if (errorBox) errorBox.textContent = failures.join('\n');
      if (lookupError) lookupError.textContent = failures.join('\n');
      return;
    }
    closeBarcodeTransferWearerDialog();
    focusBarcodeTransferInput();
  }

  function unitTransferSiteChoices(customerId) {
    return (catalog.sites || []).filter((site) => Number(site.customer_id) === Number(customerId));
  }

  function closeUnitTransferDialog() {
    const dlg = $('#unit-transfer-dialog');
    if (dlg && dlg.open) dlg.close();
    unitTransferBatchMode = false;
    unitTransferCheckMode = false;
    unitTransferRosterCheckMode = false;
    checkedUnitTransferQueue = [];
  }

  function activeUnitTransferBatchItems() {
    return unitTransferCheckMode ? checkedUnitTransferQueue : barcodeTransferQueue;
  }

  function unitTransferTargetFromLoan(loan, wearer) {
    const source = wearer || selectedWearer;
    const siteId = source?.site_id || null;
    const site = siteId ? (catalog.sites || []).find((item) => item.id === siteId) : null;
    return {
      unit_id: loan.unit_id,
      loan_id: loan.id,
      barcode: loan.barcode,
      customer_id: loan.customer_id,
      wearer_id: source?.id || selectedWearerId,
      wearer_name: loan.wearer_name || source?.name || '',
      site_id: siteId,
      site_name: (site && site.name) || '',
      customer_product_id: loan.customer_product_id,
      product_id: loan.product_id,
      custom_item_name: loan.custom_item_name || '',
      transfer_scheduled_date: '',
    };
  }

  async function loadUnitTransferWearers(siteId) {
    const select = $('#unit-transfer-wearer');
    if (select) select.innerHTML = '<option value="">選択してください</option>';
    unitTransferWearers = [];
    if (!siteId) return;
    if (!unitTransferBatchMode && !unitTransferTarget) return;
    if (unitTransferBatchMode && !activeUnitTransferBatchItems().length) return;
    const result = await records('wearers', { site_id: siteId, all: 1 });
    const currentId = unitTransferBatchMode ? null : Number(unitTransferTarget.wearer_id);
    unitTransferWearers = (result.rows || []).filter((wearer) => wearer.status !== '退職' && (currentId == null || Number(wearer.id) !== currentId));
    if (select) {
      select.innerHTML = '<option value="">選択してください</option>'
        + unitTransferWearers.map((wearer) => '<option value="' + esc(String(wearer.id)) + '">' + esc(wearer.name || '') + '</option>').join('');
    }
  }

  function unitTransferBatchListHtml(items) {
    return '<ul>' + items.map((item) => '<li>' + esc(unitTransferSummaryText(item)) + '</li>').join('') + '</ul>';
  }

  async function openUnitTransferDialog(target) {
    const dlg = $('#unit-transfer-dialog');
    if (!dlg || !catalog.canWrite || !target) return;
    if (target.transfer_scheduled_date) {
      alert('すでに異動予定があります。先に取り消してください。');
      return;
    }
    unitTransferBatchMode = false;
    unitTransferCheckMode = false;
    unitTransferRosterCheckMode = false;
    checkedUnitTransferQueue = [];
    unitTransferTarget = target;
    $('#unit-transfer-summary').textContent = unitTransferSummaryText(target);
    const batchList = $('#unit-transfer-batch-list');
    if (batchList) {
      batchList.hidden = true;
      batchList.innerHTML = '';
    }
    $('#unit-transfer-date').value = todayIsoDate();
    const siteSelect = $('#unit-transfer-site');
    const choices = unitTransferSiteChoices(target.customer_id || selectedCustomerId);
    if (siteSelect) {
      siteSelect.innerHTML = '<option value="">選択してください</option>'
        + choices.map((site) => '<option value="' + esc(String(site.id)) + '">' + esc(site.name || '') + '</option>').join('');
    }
    $('#unit-transfer-wearer').innerHTML = '<option value="">選択してください</option>';
    $('#unit-transfer-error').textContent = '';
    if (!dlg.open) dlg.showModal();
    $('#unit-transfer-date')?.focus();
  }

  async function openBarcodeTransferBatchDialog() {
    const dlg = $('#unit-transfer-dialog');
    if (!dlg || !catalog.canWrite || !barcodeTransferQueue.length) return;
    unitTransferBatchMode = true;
    unitTransferCheckMode = false;
    unitTransferRosterCheckMode = false;
    checkedUnitTransferQueue = [];
    unitTransferTarget = barcodeTransferQueue[0];
    $('#unit-transfer-summary').textContent = '対象 ' + barcodeTransferQueue.length + '件';
    const batchList = $('#unit-transfer-batch-list');
    if (batchList) {
      batchList.hidden = false;
      batchList.innerHTML = unitTransferBatchListHtml(barcodeTransferQueue);
    }
    $('#unit-transfer-date').value = todayIsoDate();
    const siteSelect = $('#unit-transfer-site');
    const choices = unitTransferSiteChoices(selectedCustomerId);
    if (siteSelect) {
      siteSelect.innerHTML = '<option value="">選択してください</option>'
        + choices.map((site) => '<option value="' + esc(String(site.id)) + '">' + esc(site.name || '') + '</option>').join('');
    }
    $('#unit-transfer-wearer').innerHTML = '<option value="">選択してください</option>';
    $('#unit-transfer-error').textContent = '';
    if (!dlg.open) dlg.showModal();
    $('#unit-transfer-date')?.focus();
  }

  async function openCheckedUnitTransferBatchDialog() {
    const dlg = $('#unit-transfer-dialog');
    if (!dlg || !catalog.canWrite) return;
    const loans = selectedUniformLoansFromChecks().filter((loan) => loanStatusKind(loan) === 'in_use');
    if (!loans.length) {
      alert('対象のバーコードを選んでください。');
      return;
    }
    checkedUnitTransferQueue = loans.map((loan) => unitTransferTargetFromLoan(loan));
    unitTransferBatchMode = true;
    unitTransferCheckMode = true;
    unitTransferRosterCheckMode = false;
    unitTransferTarget = checkedUnitTransferQueue[0];
    $('#unit-transfer-summary').textContent = '対象 ' + checkedUnitTransferQueue.length + '件';
    const batchList = $('#unit-transfer-batch-list');
    if (batchList) {
      batchList.hidden = false;
      batchList.innerHTML = unitTransferBatchListHtml(checkedUnitTransferQueue);
    }
    $('#unit-transfer-date').value = todayIsoDate();
    const siteSelect = $('#unit-transfer-site');
    const choices = unitTransferSiteChoices(selectedCustomerId);
    if (siteSelect) {
      siteSelect.innerHTML = '<option value="">選択してください</option>'
        + choices.map((site) => '<option value="' + esc(String(site.id)) + '">' + esc(site.name || '') + '</option>').join('');
    }
    $('#unit-transfer-wearer').innerHTML = '<option value="">選択してください</option>';
    $('#unit-transfer-error').textContent = '';
    if (!dlg.open) dlg.showModal();
    $('#unit-transfer-date')?.focus();
  }

  async function openRosterCheckedUnitTransferBatchDialog() {
    const dlg = $('#unit-transfer-dialog');
    if (!dlg || !catalog.canWrite) return;
    const loans = selectedRosterDialogLoansFromChecks().filter((loan) => loanStatusKind(loan) === 'in_use');
    if (!loans.length) {
      alert('対象のバーコードを選んでください。');
      return;
    }
    checkedUnitTransferQueue = loans.map((loan) => unitTransferTargetFromLoan(loan, rosterDialogWearer));
    unitTransferBatchMode = true;
    unitTransferCheckMode = true;
    unitTransferRosterCheckMode = true;
    unitTransferTarget = checkedUnitTransferQueue[0];
    $('#unit-transfer-summary').textContent = '対象 ' + checkedUnitTransferQueue.length + '件';
    const batchList = $('#unit-transfer-batch-list');
    if (batchList) {
      batchList.hidden = false;
      batchList.innerHTML = unitTransferBatchListHtml(checkedUnitTransferQueue);
    }
    $('#unit-transfer-date').value = todayIsoDate();
    const siteSelect = $('#unit-transfer-site');
    const choices = unitTransferSiteChoices(selectedCustomerId);
    if (siteSelect) {
      siteSelect.innerHTML = '<option value="">選択してください</option>'
        + choices.map((site) => '<option value="' + esc(String(site.id)) + '">' + esc(site.name || '') + '</option>').join('');
    }
    $('#unit-transfer-wearer').innerHTML = '<option value="">選択してください</option>';
    $('#unit-transfer-error').textContent = '';
    if (!dlg.open) dlg.showModal();
    $('#unit-transfer-date')?.focus();
  }

  function startRosterCheckedUnitReturn() {
    if (!catalog.canWrite) return;
    const loans = selectedRosterDialogLoansFromChecks().filter((loan) => {
      const kind = loanStatusKind(loan);
      return kind === 'in_use' || kind === 'unreturned';
    });
    if (!loans.length) {
      alert('対象のバーコードを選んでください。');
      return;
    }
    openBatchLoanReturnConfirm(loans, rosterStatusTab);
  }

  function startCheckedUnitReturn() {
    if (!catalog.canWrite) return;
    const loans = selectedUniformLoansFromChecks().filter((loan) => {
      const kind = loanStatusKind(loan);
      return kind === 'in_use' || kind === 'unreturned';
    });
    if (!loans.length) {
      alert('対象のバーコードを選んでください。');
      return;
    }
    openBatchLoanReturnConfirm(loans);
  }

  async function openUnitTransferFromBarcode(barcode, unitId) {
    try {
      const result = await api('/api/rental/unit_transfer_lookup?' + new URLSearchParams({
        customer_id: String(cid()),
        barcode: String(barcode || ''),
      }));
      if (unitId && Number(result.unit_id) !== Number(unitId)) {
        throw Error('対象が見つかりません。再読込してください。');
      }
      await openUnitTransferDialog(result);
    } catch (e) {
      error(e);
    }
  }

  async function submitUnitTransfer() {
    const dateValue = String($('#unit-transfer-date')?.value || '').trim();
    const siteValue = String($('#unit-transfer-site')?.value || '').trim();
    const wearerValue = String($('#unit-transfer-wearer')?.value || '').trim();
    const errorBox = $('#unit-transfer-error');
    if (errorBox) errorBox.textContent = '';
    if (!dateValue) {
      if (errorBox) errorBox.textContent = '異動日を指定してください。';
      return;
    }
    if (!siteValue) {
      if (errorBox) errorBox.textContent = '異動先の拠点を選択してください。';
      return;
    }
    if (!wearerValue) {
      if (errorBox) errorBox.textContent = '異動先の着用者を選択してください。';
      return;
    }
    const siteName = (catalog.sites || []).find((site) => String(site.id) === siteValue)?.name || siteValue;
    const wearerName = unitTransferWearers.find((wearer) => String(wearer.id) === wearerValue)?.name || wearerValue;
    if (unitTransferBatchMode) {
      const items = activeUnitTransferBatchItems();
      if (!items.length) return;
      const fromChecks = unitTransferCheckMode;
      const confirmText = items.length + '件のバーコードを' + dateValue + '付で' + siteName + 'の' + wearerName + 'へ異動します。よろしいですか？';
      if (!confirm(confirmText)) return;
      try {
        await api('/api/rental/unit_transfer_batch', {
          customer_id: cid(),
          barcodes: items.map((item) => item.barcode),
          transfer_date: dateValue,
          to_site_id: siteValue,
          to_wearer_id: Number(wearerValue),
        });
        const rosterOpen = unitTransferRosterCheckMode && !!$('#wearer-roster-dialog')?.open;
        const rosterWearerId = rosterDialogWearer && rosterDialogWearer.id;
        closeUnitTransferDialog();
        unitTransferBatchMode = false;
        if (!fromChecks) clearBarcodeTransferQueue();
        notice('異動を保存しました。');
        await refresh();
        if (rosterOpen && rosterWearerId) {
          const view = await loadWearerView(rosterWearerId);
          rosterDialogWearer = view.wearer || rosterDialogWearer;
          rosterDialogLoans = view.loans || [];
          renderWearerRosterDialog();
          const rosterDlg = $('#wearer-roster-dialog');
          if (rosterDlg && !rosterDlg.open) rosterDlg.showModal();
        }
      } catch (e) {
        if (errorBox) errorBox.textContent = e.message || '処理できませんでした。';
        else error(e);
      }
      return;
    }
    const target = unitTransferTarget;
    if (!target) return;
    const confirmText = 'バーコード ' + (target.barcode || '') + 'を' + dateValue + '付で' + siteName + 'の' + wearerName + 'へ異動します。よろしいですか？';
    if (!confirm(confirmText)) return;
    try {
      await api('/api/rental/unit_transfer', {
        action: 'transfer',
        customer_id: cid(),
        unit_id: Number(target.unit_id),
        barcode: target.barcode,
        transfer_date: dateValue,
        to_site_id: siteValue,
        to_wearer_id: Number(wearerValue),
      });
      closeUnitTransferDialog();
      resetBarcodeTransferLookup();
      notice('異動を保存しました。');
      await refresh();
    } catch (e) {
      if (errorBox) errorBox.textContent = e.message || '処理できませんでした。';
      else error(e);
    }
  }

  function closeRosterOpsMenu() {
    rosterOpsWearerId = null;
    const menu = $('#roster-ops-menu');
    if (!menu) return;
    menu.hidden = true;
    menu.innerHTML = '';
  }

  function rosterOpsItems(row) {
    const items = [];
    if (!row || !catalog.canWrite) return items;
    items.push({ attr: 'data-edit-wearer="' + row.id + '"', label: '編集' });
    if (row.status !== '退職') {
      items.push({ attr: 'data-leave-wearer="' + row.id + '"', label: '退社' });
      items.push({ attr: 'data-transfer-wearer="' + row.id + '"', label: '異動' });
    }
    return items;
  }

  function openRosterOpsMenu(button, wearerId) {
    const row = (rosterRows || []).find((item) => Number(item.id) === Number(wearerId));
    const items = rosterOpsItems(row);
    if (!button || !items.length) return;
    if (Number(rosterOpsWearerId) === Number(wearerId) && $('#roster-ops-menu') && !$('#roster-ops-menu').hidden) {
      closeRosterOpsMenu();
      return;
    }
    let menu = $('#roster-ops-menu');
    if (!menu) {
      menu = document.createElement('div');
      menu.id = 'roster-ops-menu';
      menu.className = 'roster-ops-menu';
      menu.setAttribute('role', 'menu');
      document.body.appendChild(menu);
    }
    menu.innerHTML = items.map((item) => `<button type="button" role="menuitem" ${item.attr}>${item.label}</button>`).join('');
    menu.hidden = false;
    rosterOpsWearerId = Number(wearerId);
    const rect = button.getBoundingClientRect();
    menu.style.position = 'fixed';
    menu.style.top = (rect.bottom + 4) + 'px';
    menu.style.left = Math.max(8, rect.right - Math.max(menu.offsetWidth, 120)) + 'px';
    const menuRect = menu.getBoundingClientRect();
    if (menuRect.bottom > window.innerHeight - 8) {
      menu.style.top = Math.max(8, rect.top - menuRect.height - 4) + 'px';
    }
    if (menuRect.right > window.innerWidth - 8) {
      menu.style.left = Math.max(8, window.innerWidth - menuRect.width - 8) + 'px';
    }
  }

  function renderWearerRoster() {
    closeRosterOpsMenu();
    const head = $('#wearers-roster-head');
    const body = $('#wearers-roster-rows');
    if (!head || !body) return;
    const products = rosterProducts || [];
    const groupClass = (index) => (index % 2 === 1 ? ' product-group-alt' : '');
    const checkHead = catalog.canWrite ? '<th rowspan="2" class="roster-check-head"></th>' : '';
    head.innerHTML = '<tr>'
      + checkHead
      + sortHeadHtml('roster', 'name', '名前', '', ' rowspan="2"')
      + sortHeadHtml('roster', 'status', '在籍状態', '', ' rowspan="2"')
      + sortHeadHtml('roster', 'contracts', '利用契約', '', ' rowspan="2"')
      + products.map((p, i) => rosterProductHeadHtml(p, i, groupClass)).join('')
      + '<th rowspan="2" class="roster-actions-head">操作</th></tr>'
      + '<tr>'
      + products.map((p, i) => sortHeadHtml('roster', 'size:' + p.key, 'サイズ', 'roster-subhead roster-size-col' + groupClass(i))
        + sortHeadHtml('roster', 'count:' + p.key, '枚数', 'roster-subhead roster-count-col' + groupClass(i))).join('')
      + '</tr>';
    const colspan = 4 + products.length * 2 + (catalog.canWrite ? 1 : 0);
    const visibleRoster = sortRosterRows(rosterRows);
    body.innerHTML = visibleRoster.length
      ? visibleRoster.map((r) => {
        const byKey = new Map((r.items || []).map((item) => [item.key, item]));
        const unreturned = Number(r.unreturned_count || 0);
        const department = String(r.department || '').trim();
        const productCells = products.map((p, i) => {
          const item = byKey.get(p.key);
          const alt = groupClass(i);
          const mark = rosterQtyMarkFor(r, p.key);
          if (!item) return '<td class="roster-size-col' + alt + '"></td><td class="roster-count roster-count-col' + alt + '">' + qtyMarkHtml(mark) + '</td>';
          return '<td class="roster-size-col' + alt + '">' + esc(item.size_label || '') + rosterInseamHtml(r, p.key) + '</td><td class="roster-count roster-count-col' + alt + '">' + esc(item.count) + qtyMarkHtml(mark) + '</td>';
        }).join('');
        const opsBtn = rosterOpsItems(r).length
          ? `<button type="button" data-roster-ops="${r.id}">操作</button>`
          : '';
        const checkCell = catalog.canWrite
          ? `<td class="check-cell"><label class="unit-check"><input type="checkbox" data-roster-wearer-check value="${r.id}" aria-label="選択"></label></td>`
          : '';
        return `<tr data-roster-wearer="${r.id}" tabindex="0">`
          + checkCell
          + `<td class="roster-name">`
          + (department ? `<span class="roster-dept">${esc(department)}</span>` : '')
          + `<strong>${esc(r.name)}</strong>`
          + (r.kana ? '<small>' + esc(r.kana) + '</small>' : '')
          + (unreturned ? '<span class="badge unreturned-badge">未返却 ' + esc(unreturned) + '</span>' : '')
          + rosterQtyExtrasHtml(r, products)
          + `</td>`
          + `<td>${rosterStatusHtml(r)}</td>`
          + `<td class="roster-contracts">${rosterContractHtml(r)}</td>`
          + productCells
          + `<td class="roster-actions"><button type="button" data-roster-detail="${r.id}">詳細</button>${opsBtn}</td>`
          + '</tr>';
      }).join('')
      : `<tr><td colspan="${colspan}" class="empty">該当する着用者はいません。</td></tr>`;
    syncWearerRosterBatchBar();
  }

  function rosterLoansForStatus(kind) {
    return (rosterDialogLoans || []).filter((l) => loanStatusKind(l) === kind);
  }

  function renderWearerRosterDialog() {
    const tabs = $('#wearer-roster-status-tabs');
    const loansBox = $('#wearer-roster-dialog-loans');
    const title = $('#wearer-roster-dialog-title');
    const w = rosterDialogWearer;
    if (!loansBox || !w) return;
    if (title) title.textContent = w.name || '着用者のバーコード';
    const inUse = rosterLoansForStatus('in_use');
    const unreturned = rosterLoansForStatus('unreturned');
    const returned = rosterLoansForStatus('returned');
    if (tabs) {
      tabs.querySelectorAll('[data-roster-status]').forEach((btn) => {
        const kind = btn.dataset.rosterStatus;
        const count = kind === 'unreturned' ? unreturned.length : kind === 'returned' ? returned.length : inUse.length;
        const label = kind === 'unreturned' ? '未返却' : kind === 'returned' ? '返却済' : '使用中';
        btn.textContent = label + '（' + count + '）';
        btn.classList.toggle('active', kind === rosterStatusTab);
      });
    }
    const visible = sortLoanRows(
      rosterStatusTab === 'unreturned' ? unreturned : rosterStatusTab === 'returned' ? returned : inUse,
      rosterDialogSort,
      loanProductSortName,
    );
    const emptyText = rosterStatusTab === 'unreturned'
      ? '未返却の制服はありません。'
      : rosterStatusTab === 'returned'
        ? '返却済の制服はありません。'
        : 'いま使っている制服はありません。';
    const checkHead = catalog.canWrite ? '<th></th>' : '';
    loansBox.innerHTML = visible.length
      ? `<table><thead><tr>`
        + checkHead
        + sortHeadHtml('roster-dialog', 'barcode', 'バーコード')
        + sortHeadHtml('roster-dialog', 'product', '商品')
        + sortHeadHtml('roster-dialog', 'size', 'サイズ')
        + sortHeadHtml('roster-dialog', 'kind', '区分')
        + `<th>状態</th>`
        + sortHeadHtml('roster-dialog', 'wash', '洗濯回数')
        + sortHeadHtml('roster-dialog', 'inseam', '股下')
        + sortHeadHtml('roster-dialog', 'branch', '枝番')
        + sortHeadHtml('roster-dialog', 'relabel', 'ラベル替え')
        + sortHeadHtml('roster-dialog', 'issued', '開始日')
        + sortHeadHtml('roster-dialog', 'returned', '返却日')
        + (catalog.canWrite && rosterStatusTab !== 'returned' ? '<th>操作</th>' : '')
        + `</tr></thead><tbody>`
        + visible.map((l) => {
          const kind = loanStatusKind(l);
          const serviceType = l.contract_service_type || l.issued_snapshot?.contract?.service_type || '';
          const statusBadge = kind === 'unreturned'
            ? '<span class="badge unreturned-badge">未返却</span>'
            : kind === 'returned'
              ? (l.unit_status === '廃棄' ? '<span class="badge discarded-badge">廃棄</span>' : '<span class="badge returned-badge">返却済</span>')
              : '';
          const retiredInUseNote = (rosterDialogWearer && rosterDialogWearer.status === '退職' && kind === 'in_use')
            ? '<small class="roster-status-note">退職・使用中あり</small>'
            : '';
          const wash = l.wash_count == null ? '0' : String(l.wash_count);
          const retBtn = catalog.canWrite && kind !== 'returned'
            ? `<button type="button" data-return-loan="${l.id}">${loanReturnLabel(l)}</button>`
            : '';
          const transferBtn = catalog.canWrite && kind === 'in_use'
            ? `<button type="button" data-transfer-unit="${l.unit_id}" data-transfer-barcode="${esc(l.barcode)}">異動</button>`
            : '';
          const actionCell = catalog.canWrite && rosterStatusTab !== 'returned'
            ? `<td>${retBtn}${transferBtn}</td>`
            : '';
          const checkCell = catalog.canWrite
            ? `<td class="check-cell"><label class="unit-check"><input type="checkbox" data-roster-loan-check value="${l.unit_id}" aria-label="選択"></label></td>`
            : '';
          return `<tr class="${kind === 'in_use' ? '' : 'uniform-row-muted'}">
            ${checkCell}
            <td>${esc(l.barcode)}${statusBadge}${retiredInUseNote}</td>
            <td class="wrap">${esc(uniformListProductName(l.customer_product_id, l.product_id, l.contract_display_name, l.custom_item_name))}</td>
            <td>${sizeWithBadge(l.size, l.customer_product_id, l.custom_item_key)}</td>
            <td><span class="badge">${esc(serviceType || '—')}</span></td>
            <td>${esc(loanFactoryFlagLabel(l))}</td>
            <td>${esc(wash)}</td>
            <td>${esc(formatInseamCm(l.inseam_cm) || '—')}</td>
            <td>${esc(l.branch_no || '—')}</td>
            <td>${l.relabel_needed ? 'あり' : 'なし'}</td>
            <td>${esc(l.issued_date || '')}</td>
            <td>${esc(l.returned_date || '—')}</td>
            ${actionCell}
          </tr>`;
        }).join('') + '</tbody></table>'
      : `<p class="empty muted">${emptyText}</p>`;
    syncWearerRosterDialogBatchBar();
  }

  function showWearerRosterDialogLoading() {
    const loansBox = $('#wearer-roster-dialog-loans');
    const title = $('#wearer-roster-dialog-title');
    const tabs = $('#wearer-roster-status-tabs');
    if (title) title.textContent = '読み込み中...';
    if (tabs) {
      tabs.querySelectorAll('[data-roster-status]').forEach((btn) => {
        const kind = btn.dataset.rosterStatus;
        const label = kind === 'unreturned' ? '未返却' : kind === 'returned' ? '返却済' : '使用中';
        btn.textContent = label + '（0）';
        btn.classList.toggle('active', kind === 'in_use');
      });
    }
    if (loansBox) loansBox.innerHTML = '<p class="empty muted">読み込み中...</p>';
    syncWearerRosterDialogBatchBar();
  }

  function showWearerRosterDialogPreview(wearer) {
    rosterDialogWearer = wearer;
    rosterDialogLoans = [];
    const loansBox = $('#wearer-roster-dialog-loans');
    const title = $('#wearer-roster-dialog-title');
    const tabs = $('#wearer-roster-status-tabs');
    if (title) title.textContent = wearer.name || '着用者のバーコード';
    if (tabs) {
      tabs.querySelectorAll('[data-roster-status]').forEach((btn) => {
        const kind = btn.dataset.rosterStatus;
        const label = kind === 'unreturned' ? '未返却' : kind === 'returned' ? '返却済' : '使用中';
        btn.textContent = label + '（0）';
        btn.classList.toggle('active', kind === 'in_use');
      });
    }
    if (loansBox) loansBox.innerHTML = '<p class="empty muted">読み込み中...</p>';
    syncWearerRosterDialogBatchBar();
  }

  async function openWearerRosterDialog(id) {
    const wearerId = Number(id);
    if (!wearerId) return;
    const dlg = $('#wearer-roster-dialog');
    if (!dlg) return;
    rosterStatusTab = 'in_use';
    const cached = cachedWearerView(wearerId);
    if (cached) {
      rosterDialogWearer = cached.wearer || rosterRows.find((r) => Number(r.id) === wearerId) || null;
      rosterDialogLoans = cached.loans || [];
      if (!rosterDialogWearer) return;
      renderWearerRosterDialog();
      if (!dlg.open) dlg.showModal();
      return;
    }
    const listed = listedRosterWearer(wearerId);
    if (wearerHasPanelInfo(listed)) showWearerRosterDialogPreview(listed);
    else showWearerRosterDialogLoading();
    if (!dlg.open) dlg.showModal();
    const view = await loadWearerView(wearerId);
    rosterDialogWearer = view.wearer || listedRosterWearer(wearerId) || null;
    if (!rosterDialogWearer) {
      dlg.close();
      return;
    }
    rosterDialogLoans = view.loans || [];
    renderWearerRosterDialog();
  }

  function wearerDetailFactsHtml(w) {
    const siteName = catalog.sites.find((s) => s.id === w.site_id)?.name || '';
    const nameLabel = String(w.name_label || '').trim() ? w.name_label : '未確認';
    return `<div class="facts">
        <div><dt>名前</dt><dd>${esc(w.name || '')}</dd></div>
        <div><dt>フリガナ</dt><dd>${esc(w.kana || '—')}</dd></div>
        <div><dt>社員番号</dt><dd>${esc(String(w.staff_code || '').trim() || '—')}</dd></div>
        <div><dt>管理番号</dt><dd>${esc(String(w.employee_code || '').trim() || '—')}</dd></div>
        <div><dt>拠点</dt><dd>${esc(siteName || '—')}</dd></div>
        <div><dt>部署</dt><dd>${esc(w.department || '—')}</dd></div>
        <div><dt>在籍状態</dt><dd>${esc(w.status || '')}</dd></div>
        <div><dt>利用契約</dt><dd>${rosterContractHtml(w)}</dd></div>
        <div><dt>バーコード色</dt><dd>${esc(colorLabel(w.effective_barcode_color, w.effective_barcode_color_source))}</dd></div>
        <div><dt>ネーム色</dt><dd>${esc(colorLabel(w.effective_name_color, w.effective_name_color_source))}</dd></div>
        <div><dt>ネームラベル出力名</dt><dd>${esc(nameLabel)}</dd></div>
        <div><dt>入社日</dt><dd>${esc(w.joined_date || '—')}</dd></div>
        <div><dt>開始日</dt><dd>${esc(w.service_start_date || w.joined_date || '—')}</dd></div>
        <div><dt>退職日</dt><dd>${esc(w.left_date || '—')}</dd></div>
        <div><dt>サイズ情報</dt><dd>${esc(w.size_notes || '—')}</dd></div>
        <div><dt>特記</dt><dd>${esc(w.notes || '—')}</dd></div>
      </div>`;
  }

  async function loadFullWearer(wearerId) {
    const cached = cachedWearerView(wearerId);
    if (cached && cached.complete && cached.wearer) return cached.wearer;
    const listed = listedUniformsWearer(wearerId);
    if (wearerHasFullDetail(listed)) return listed;
    const detailResult = await records('wearers', { id: wearerId });
    return detailResult.rows[0] || rosterRows.find((r) => Number(r.id) === Number(wearerId)) || null;
  }

  function dateInputValue(value) {
    const text = String(value ?? '').trim();
    if (!text) return '';
    let match = text.match(/^(\d{4})-(\d{2})-(\d{2})/);
    if (!match) match = text.match(/^(\d{4})[/.](\d{1,2})[/.](\d{1,2})/);
    if (!match) return '';
    const year = match[1];
    const month = String(match[2]).padStart(2, '0');
    const day = String(match[3]).padStart(2, '0');
    const iso = year + '-' + month + '-' + day;
    const parsed = new Date(iso + 'T00:00:00Z');
    if (Number.isNaN(parsed.getTime())) return '';
    if (parsed.getUTCFullYear() !== Number(year) || (parsed.getUTCMonth() + 1) !== Number(month) || parsed.getUTCDate() !== Number(day)) return '';
    return iso;
  }

  function wearerStartDateInputValue(wearer) {
    const start = String(wearer?.service_start_date ?? '').trim();
    if (start) return dateInputValue(start);
    return dateInputValue(wearer?.joined_date);
  }

  async function loadWearerForEditor(wearerId) {
    const detailResult = await records('wearers', { id: wearerId });
    return detailResult.rows[0] || null;
  }

  async function openWearerRosterDetail(id) {
    const wearerId = Number(id);
    if (!wearerId) return;
    const dlg = $('#wearer-roster-detail-dialog');
    const body = $('#wearer-roster-detail-body');
    const title = $('#wearer-roster-detail-title');
    if (!dlg || !body) return;
    if (title) title.textContent = '読み込み中...';
    body.innerHTML = '<p class="empty muted">読み込み中...</p>';
    if (!dlg.open) dlg.showModal();
    const wearer = await loadFullWearer(wearerId);
    if (!wearer) {
      dlg.close();
      throw Error('着用者を確認できません。');
    }
    if (title) title.textContent = wearer.name || '着用者の詳細';
    body.innerHTML = wearerDetailFactsHtml(wearer);
  }

  async function openWearerRosterEditor(id) {
    const wearerId = Number(id);
    if (!wearerId || !catalog.canWrite) return;
    await openEditor('wearer', { id: wearerId });
  }

  async function exportWearerRosterExcel(options) {
    if (!selectedCustomerId) return;
    const includeFees = !!(options && options.includeFees);
    const query = new URLSearchParams({
      customer_id: String(cid()),
      q: $('#search').value,
      status: $('#status').value,
      site_id: wearerListSiteId(),
      department: wearerListDepartment()
    });
    if (includeFees) query.set('include_fees', '1');
    const response = await fetch('/api/rental/wearer_roster.xlsx?' + query, { cache: 'no-store' });
    if (!response.ok) {
      let message = 'Excelを出力できませんでした。';
      try {
        const result = await response.json();
        if (result && result.error) message = result.error;
      } catch (e) {}
      throw Error(message);
    }
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    const customer = selectedCustomer();
    a.href = url;
    a.download = ((customer && customer.name) || '顧客') + (includeFees ? '_着用者一覧_料金付き.xlsx' : '_着用者一覧.xlsx');
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  function renderUnassignedPanel() {
    const body = $('#unassigned-rows');
    if (!body) return;
    body.innerHTML = unassignedUnits.length
      ? unassignedUnits.map((u) => `<tr>
          <td class="check-cell"><label class="unit-check"><input type="checkbox" data-unit-check value="${u.id}" aria-label="選択"></label></td>
          <td>${esc(u.barcode)}</td>
          <td class="wrap">${esc(productLabel(u.customer_product_id, u.product_id, u.contract_display_name, u.custom_item_name))}${u.relabel_needed ? '<small>ラベル替え</small>' : ''}${u.branch_no ? '<small>枝番 ' + esc(u.branch_no) + '</small>' : ''}${inseamSmallHtml(u.inseam_cm)}${u.wash_count != null ? '<small>洗濯 ' + esc(u.wash_count) + '</small>' : ''}</td>
          <td>${sizeWithBadge(u.size, u.customer_product_id, u.custom_item_key)}</td>
          <td>
            <button type="button" data-detail-unit="${u.id}">詳細</button>
            <button type="button" data-print-unit="${u.id}">ラベル印刷</button>
            ${catalog.canWrite && selectedWearerId ? `<button type="button" data-assign-unit="${u.id}">この着用者へ渡す</button>` : ''}
            ${u.loan_id ? '' : ''}
          </td>
        </tr>`).join('')
      : '<tr><td colspan="5" class="empty">未割り当ての個体はありません。</td></tr>';
  }

  function issueServiceLabel(serviceType) {
    return ['CL', 'クリーニングのみ'].includes(serviceType) ? 'CL' : String(serviceType || '').trim();
  }

  function issueServiceTypeText(types) {
    const order = ['レンタル', 'リース', 'CL'];
    const unique = [...new Set((types || []).map(issueServiceLabel).filter(Boolean))];
    unique.sort((a, b) => {
      const ai = order.indexOf(a);
      const bi = order.indexOf(b);
      return (ai < 0 ? order.length : ai) - (bi < 0 ? order.length : bi) || a.localeCompare(b, 'ja');
    });
    return unique.join('・');
  }

  function wearerIssueProductChoices(wearer) {
    const byId = new Map();
    (wearer?.contracts || []).forEach((contract) => {
      const ids = Array.isArray(contract.customer_product_ids) ? contract.customer_product_ids : [];
      ids.forEach((hid) => {
        const id = Number(hid);
        if (!id) return;
        if (!byId.has(id)) byId.set(id, []);
        byId.get(id).push(contract.service_type);
      });
    });
    return [...byId.entries()]
      .filter(([hid]) => {
        const h = catalog.handles.find((x) => x.id === hid);
        return h && h.customer_id === cid() && catalog.products.some((p) => p.id === h.product_id);
      })
      .map(([hid, types]) => ({
        id: hid,
        label: productLabel(hid),
        serviceText: issueServiceTypeText(types),
      }));
  }

  function wearerIssueProductOptions(wearer) {
    return '<option value="">制服・加工を選択</option>' + wearerIssueProductChoices(wearer)
      .map((item) => `<option value="${item.id}">${esc(item.label)}${item.serviceText ? '　' + esc(item.serviceText) : ''}</option>`)
      .join('');
  }

  async function wearerForIssueForm() {
    const listed = selectedWearer;
    const hasProductIds = (listed?.contracts || []).every((k) => Array.isArray(k.customer_product_ids));
    if (hasProductIds) return listed;
    try {
      const detail = await records('wearers', { id: selectedWearerId });
      return detail.rows[0] || listed;
    } catch (_) {
      return listed;
    }
  }

  function closeIssueNewDialog() {
    const dlg = $('#issue-new-dialog');
    const body = $('#issue-new-body');
    if (body) body.innerHTML = '';
    if (dlg?.open) dlg.close();
    const box = $('#uniforms-issue');
    if (box) { box.hidden = true; box.innerHTML = ''; }
  }

  let exchangeIssueRow = null;
  let exchangePendingRows = [];

  function syncExchangePendingPanel() {
    const btn = $('#exchange-pending-open');
    const dlg = $('#exchange-pending-dialog');
    const show = pageMode === 'uniforms';
    if (btn) {
      btn.hidden = !show;
      btn.textContent = '交換待ち（' + exchangePendingRows.length + '件）';
    }
    if (!show && dlg?.open) dlg.close();
  }

  function exchangePlaceText(row) {
    return [row.site_name, row.department].filter(Boolean).join('・') || '—';
  }

  function renderExchangePending(rows) {
    const body = $('#exchange-pending-rows');
    const empty = $('#exchange-pending-empty');
    if (!body || !empty) return;
    exchangePendingRows = rows || [];
    body.innerHTML = exchangePendingRows.map((row) => (
      `<tr data-exchange-id="${esc(row.id)}" tabindex="0">`
      + `<td>${esc(row.old_barcode)}</td>`
      + `<td>${esc(row.wearer_name || '着用者なし')}</td>`
      + `<td>${esc(exchangePlaceText(row))}</td>`
      + `<td>${esc(row.product_name || '—')}</td>`
      + `<td>${esc(row.size || '—')}</td>`
      + `<td>${esc(row.inseam_cm || '—')}</td>`
      + `<td>${esc(row.accepted_at || '—')}</td>`
      + '</tr>'
    )).join('');
    empty.hidden = !!exchangePendingRows.length;
    syncExchangePendingPanel();
  }

  async function loadExchangePending(expectedTicket = null) {
    syncExchangePendingPanel();
    if (pageMode !== 'uniforms') return;
    const query = selectedCustomerId ? ('?customer_id=' + encodeURIComponent(selectedCustomerId)) : '';
    try {
      const data = await api('/api/rental/exchanges' + query);
      if (expectedTicket != null && expectedTicket !== ticket) return;
      renderExchangePending(data.rows || []);
    } catch (_) {
      if (expectedTicket != null && expectedTicket !== ticket) return;
      renderExchangePending([]);
    }
  }

  async function openExchangeIssue(row) {
    if (!catalog.canWrite || !row) return;
    if (Number(selectedCustomerId) !== Number(row.customer_id)) {
      const ok = await selectCustomer(row.customer_id, 'uniforms');
      if (!ok) return;
    }
    const detail = await records('wearers', { id: row.wearer_id });
    selectedWearerId = Number(row.wearer_id);
    selectedWearer = (detail.rows || [])[0] || null;
    if (!selectedWearer) return;
    await showIssueForm('new', row);
  }

  async function showIssueForm(mode, exchangeRow) {
    exchangeIssueRow = exchangeRow || null;
    if (!catalog.canWrite || !selectedWearer) return;
    const box = $('#uniforms-issue');
    if (box) { box.hidden = true; box.innerHTML = ''; }
    const contracts = selectedWearer.contracts || [];
    if (!contracts.length) {
      notice('先に着用者へ利用契約を付けてください。');
      return;
    }
    if (mode === 'new') {
      const dlg = $('#issue-new-dialog');
      const body = $('#issue-new-body');
      if (!dlg || !body) return;
      const wearer = await wearerForIssueForm();
      const issueContracts = wearer.contracts || [];
      if (!issueContracts.length) {
        notice('先に着用者へ利用契約を付けてください。');
        return;
      }
      body.innerHTML = `<form id="issue-new-form" class="fields">
          <label class="wide">商品・加工<select name="customer_product_id" required>${wearerIssueProductOptions(wearer)}</select></label>
          <p class="wide muted" id="issue-product-service" hidden></p>
          <label>サイズ<select name="size" required></select></label>
          <label id="issue-inseam-wrap" hidden>総丈<input name="inseam_cm" type="text" inputmode="decimal" list="issue-inseam-options" maxlength="40"><datalist id="issue-inseam-options"></datalist></label>
          ${exchangeIssueRow ? '' : '<label>枚数<input name="quantity" type="number" min="1" max="999" value="1" required></label>'}
          ${offMasterSizeFieldsHtml()}
          <label class="wide">備考<textarea name="notes" rows="2" maxlength="2000"></textarea></label>
          <div class="wide"><button class="primary" type="submit">登録して渡す</button> <button type="button" id="issue-cancel">閉じる</button></div>
          <p id="issue-form-error" class="form-error" role="alert"></p>
        </form>`;
      const form = $('#issue-new-form');
      const productSelect = form.querySelector('[name=customer_product_id]');
      const sizeSelect = form.querySelector('[name=size]');
      const serviceBox = $('#issue-product-service');
      const choices = wearerIssueProductChoices(wearer);
      const syncProduct = () => {
        const hid = Number(productSelect.value);
        const h = catalog.handles.find((x) => x.id === hid);
        const p = catalog.products.find((x) => x.id === h?.product_id);
        fillSizeOptions(sizeSelect, p);
        fillIssueInseamOptions(form, p, exchangeIssueRow && exchangeIssueRow.inseam_cm);
        syncOffMasterSizeFields(form);
        const choice = choices.find((item) => item.id === hid);
        if (choice && choice.serviceText) {
          serviceBox.hidden = false;
          serviceBox.textContent = '区分：' + choice.serviceText;
        } else {
          serviceBox.hidden = true;
          serviceBox.textContent = '';
        }
      };
      productSelect.onchange = syncProduct;
      sizeSelect.onchange = () => syncOffMasterSizeFields(form);
      syncProduct();
      if (exchangeIssueRow) {
        productSelect.value = String(exchangeIssueRow.customer_product_id || '');
        syncProduct();
        if (exchangeIssueRow.size) sizeSelect.value = exchangeIssueRow.size;
      }
      $('#issue-cancel').onclick = () => { closeIssueNewDialog(); };
      form.onsubmit = async (e) => {
        e.preventDefault();
        if (busy) return;
        const values = Object.fromEntries(new FormData(form));
        const sizePayload = resolveSizePayload(form);
        busy = true;
        $('#issue-form-error').textContent = '';
        try {
          const quantity = exchangeIssueRow ? 1 : Math.max(1, Number(values.quantity || 1));
          const payload = {
            entity: 'loan', action: 'issue_new', customer_id: cid(),
            wearer_id: selectedWearerId,
            customer_product_id: Number(values.customer_product_id), size: sizePayload.size,
            allow_off_master_size: sizePayload.allow_off_master_size,
            issued_date: today(),
            quantity,
            notes: values.notes || ''
          };
          if (values.inseam_cm) payload.inseam_cm = values.inseam_cm;
          if (exchangeIssueRow) {
            payload.exchange_id = exchangeIssueRow.id;
            payload.inseam_cm = values.inseam_cm || exchangeIssueRow.inseam_cm || '';
            payload.contract_id = exchangeIssueRow.contract_id;
          }
          const result = await api('/api/rental/save', payload);
          const issued = result.rows && result.rows.length ? result.rows : [result];
          exchangeIssueRow = null;
          closeIssueNewDialog();
          notice('制服を登録し、渡しました。バーコード：' + issued.map((item) => item.barcode).join('、'));
          await refresh();
          try {
            const units = [];
            for (const item of issued) {
              const unit = (await records('units', { id: item.unit_id })).rows[0];
              if (unit) units.push(unit);
            }
            if (units.length) printUnitLabels(units);
          } catch (_) { /* print optional */ }
        } catch (err) {
          $('#issue-form-error').textContent = err.message;
        } finally { busy = false; }
      };
      if (!dlg.open) dlg.showModal();
    } else {
      if (!box) return;
      box.hidden = false;
      box.innerHTML = `<h4>既存個体を渡す</h4>
        <form id="issue-existing-form" class="fields">
          <label>適用する契約<select name="contract_id" required>${contracts.map((k) => `<option value="${k.id}" data-service="${esc(k.service_type)}">${esc(k.name)} / ${esc(k.service_type)}</option>`).join('')}</select></label>
          <label>開始日<input name="issued_date" type="date" value="${today()}" required></label>
          <label class="wide">バーコードまたは管理番号<input name="code" required placeholder="完全一致で引き当て"></label>
          <div class="wide"><button class="primary" type="submit">引き当てて渡す</button> <button type="button" id="issue-cancel">閉じる</button></div>
          <p id="issue-form-error" class="form-error" role="alert"></p>
        </form>`;
      $('#issue-cancel').onclick = () => { box.hidden = true; box.innerHTML = ''; };
      $('#issue-existing-form').onsubmit = async (e) => {
        e.preventDefault();
        if (busy) return;
        const values = Object.fromEntries(new FormData(e.currentTarget));
        busy = true;
        $('#issue-form-error').textContent = '';
        try {
          const found = await records('units', { code: values.code, customer_id: cid() });
          const unit = found.rows[0];
          if (!unit) throw Error('この顧客に一致する個体がありません。');
          const service = e.currentTarget.contract_id.selectedOptions[0]?.dataset.service;
          const action = ['CL', 'クリーニングのみ'].includes(service) ? 'assign' : 'issue';
          await api('/api/rental/save', {
            entity: 'loan', action, unit_id: unit.id, wearer_id: selectedWearerId,
            contract_id: Number(values.contract_id), issued_date: values.issued_date
          });
          notice('個体を渡しました。');
          box.hidden = true; box.innerHTML = '';
          await refresh();
        } catch (err) {
          $('#issue-form-error').textContent = err.message;
        } finally { busy = false; }
      };
    }
  }

  const field = (label, name, value = '', type = 'text', extra = '') =>
    `<label>${label}<input name="${name}" type="${type}" value="${esc(value)}" ${extra}></label>`;

  function customerField(value) {
    const name = customerName(Number(value) || selectedCustomerId);
    return `<div class="editor-customer-locked wide">
      <label>顧客
        <input type="text" value="${esc(name)}" disabled>
        <input type="hidden" name="customer_id" value="${esc(value || selectedCustomerId || '')}">
      </label>
      <small class="muted">選択中の顧客で登録します。顧客を変える場合は台帳を閉じて選び直してください。</small>
    </div>`;
  }

  function productOptions(customer) {
    return '<option value="">制服・加工を選択</option>' + catalog.handles
      .filter((h) => h.customer_id === customer && catalog.products.some((p) => p.id === h.product_id))
      .map((h) => `<option value="${h.id}">${esc(productLabel(h.id))}</option>`).join('');
  }
  function lineHtml(line = {}, customer) {
    return `<div class="contract-line"><label>制服・加工<select data-line-product required>${productOptions(customer)}</select></label><label data-quantity-label>貸与枚数<input data-line-qty type="number" min="1" max="999" value="${line.quantity || 3}" required></label><button type="button" data-remove-line>外す</button></div>`;
  }
  function addLine(line = {}) {
    const wrap = document.createElement('div');
    wrap.innerHTML = lineHtml(line, Number($('#edit-form [name=customer_id]').value));
    const element = wrap.firstElementChild;
    $('#contract-lines').append(element);
    if (line.customer_product_id) element.querySelector('select').value = String(line.customer_product_id);
  }
  function syncContractService() {
    const cleaning = ['CL', 'クリーニングのみ'].includes($('[name=service_type]').value);
    $('#quantity-note').textContent = cleaning
      ? '枚数は洗濯対象の登録目安です。貸与枚数として扱いません。'
      : '制服ごとの1人あたりの貸与枚数を登録します。';
    document.querySelectorAll('[data-quantity-label]').forEach((el) => {
      el.firstChild.textContent = cleaning ? '管理枚数の目安' : '貸与枚数';
    });
  }

  function wearerDepartmentNameKey(name) {
    return String(name || '').normalize('NFKC').trim().replace(/\s+/g, ' ').toLowerCase();
  }
  function wearerCompanyLibrary(customerId) {
    return (catalog.departmentLibraries || []).find((lib) => Number(lib.customer_id) === Number(customerId));
  }
  function wearerCompanyContractKey(row) {
    const ref = String(row?.source_ref || '');
    const parts = ref.split(':');
    if (parts.length >= 3 && parts[1] === 'company') return parts.slice(2).join(':');
    return '';
  }
  function wearerContractCandidates(rows, department) {
    const customer = editorCustomer();
    const lib = wearerCompanyLibrary(customer);
    const draft = lib?.draft;
    const companyMode = Array.isArray(draft?.company_contracts)
      || (catalog.common_contracts || []).some((entry) => Number(entry.customer_id) === Number(customer) && String(entry.ref || '').includes(':company:'));
    let candidates = (rows || []).filter((k) => {
      const ref = String(k.source_ref || '');
      if (ref.startsWith('scope:')) return false;
      if (companyMode) return !!wearerCompanyContractKey(k) || !ref;
      return true;
    });
    const key = wearerDepartmentNameKey(department);
    if (companyMode && key && draft) {
      const dep = (draft.departments || []).find((d) => wearerDepartmentNameKey(d.name) === key);
      const ids = dep && Array.isArray(dep.contract_ids) ? dep.contract_ids.map(String) : [];
      if (dep && ids.length) {
        const wanted = new Set(ids);
        candidates = candidates.filter((k) => wanted.has(wearerCompanyContractKey(k)));
      }
    }
    return candidates;
  }
  function localDepartmentContractIds(department, siteId) {
    const customer = editorCustomer();
    const key = wearerDepartmentNameKey(department);
    if (!customer || !key) return [];
    const lib = wearerCompanyLibrary(customer);
    const draft = lib?.draft;
    const companyMode = Array.isArray(draft?.company_contracts)
      || (catalog.common_contracts || []).some((entry) => Number(entry.customer_id) === Number(customer) && String(entry.ref || '').includes(':company:'));
    const choices = editor.contractChoices || [];
    if (companyMode) {
      const dep = (draft?.departments || []).find((d) => wearerDepartmentNameKey(d.name) === key);
      const wanted = new Set((dep && Array.isArray(dep.contract_ids) ? dep.contract_ids : []).map(String));
      return choices
        .filter((k) => wanted.has(wearerCompanyContractKey(k)))
        .map((k) => Number(k.id))
        .sort((a, b) => a - b);
    }
    const scored = [];
    for (const entry of catalog.common_contracts || []) {
      if (Number(entry.customer_id) !== Number(customer)) continue;
      if (!entry.contract || !entry.contract.active) continue;
      if (wearerDepartmentNameKey(entry.department) !== key) continue;
      const nodeId = entry.node_id;
      let priority = null;
      if (nodeId == null || nodeId === '') priority = 2;
      else if (siteId && String(nodeId) === String(siteId)) priority = 0;
      if (priority == null) continue;
      const row = choices.find((k) => String(k.source_ref || '') === String(entry.ref) && k.active !== 0 && k.active !== false);
      if (!row) continue;
      scored.push({
        service: entry.contract.service_type || 'レンタル',
        priority,
        id: Number(row.id),
      });
    }
    const best = {};
    scored.forEach((item) => {
      if (best[item.service] == null || item.priority < best[item.service]) best[item.service] = item.priority;
    });
    const ids = [];
    scored.forEach((item) => {
      if (item.priority !== best[item.service] || ids.includes(item.id)) return;
      ids.push(item.id);
    });
    return ids.sort((a, b) => a - b);
  }

  async function lookupDepartmentContractIds(department, siteId) {
    const customer = editorCustomer();
    if (!customer || !String(department || '').trim()) return [];
    try {
      const result = await records('department_contracts', {
        customer_id: customer,
        department,
        site_id: siteId || '',
      });
      if (Array.isArray(result.contract_ids)) return result.contract_ids.map(Number);
    } catch (_) { /* 画面側の同じ規則で補う */ }
    return localDepartmentContractIds(department, siteId);
  }

  async function applyDepartmentContractChecks() {
    if (!editor || editor.entity !== 'wearer' || editor.row?.id) return;
    const department = $('[name=department]')?.value || '';
    const siteId = $('[name=site_id]')?.value || '';
    const request = (editor.departmentContractTicket || 0) + 1;
    editor.departmentContractTicket = request;
    const ids = await lookupDepartmentContractIds(department, siteId);
    if (!editor || editor.departmentContractTicket !== request) return;
    const previousAuto = new Set((editor.autoContractIds || []).map(Number));
    const next = new Set((editor.selectedContracts || []).map(Number));
    const sameDepartment = String(editor.autoContractDepartment || '') === String(department || '');
    if (!sameDepartment) {
      previousAuto.forEach((id) => next.delete(id));
      editor.manualUncheckedAuto = [];
    }
    const unchecked = new Set((editor.manualUncheckedAuto || []).map(Number));
    previousAuto.forEach((id) => {
      if (sameDepartment && !ids.map(Number).includes(id)) next.delete(id);
    });
    ids.forEach((id) => {
      if (!unchecked.has(Number(id))) next.add(Number(id));
    });
    editor.autoContractIds = ids.map(Number);
    editor.autoContractDepartment = String(department || '');
    editor.selectedContracts = [...next];
    renderWearerContractPicker(editor.contractChoices || []);
  }

  function renderWearerContractPicker(rows, search = '') {
    const box = $('#wearer-contracts');
    if (!box) return;
    const selected = editor.row?.customer_id === editorCustomer() ? (editor.row.contract_ids || []) : [];
    const checked = new Set(editor.selectedContracts || selected);
    const byId = new Map((rows || []).map((k) => [k.id, k]));
    for (const k of (editor.row?.customer_id === editorCustomer() ? editor.row.contracts || [] : [])) {
      if (!byId.has(k.id)) byId.set(k.id, k);
    }
    const department = $('[name=department]')?.value || editor.row?.department || '';
    const candidates = wearerContractCandidates([...byId.values()], department);
    const candidateIds = new Set(candidates.map((k) => k.id));
    for (const id of checked) {
      if (!candidateIds.has(id) && byId.has(id)) candidates.push(byId.get(id));
    }
    const term = String(search || $('#wearer-contract-search')?.value || '').normalize('NFKC').toLowerCase();
    const visible = candidates.filter((k) => !term || `${k.name} ${k.service_type}`.normalize('NFKC').toLowerCase().includes(term));
    const selectedRows = [...checked].map((id) => byId.get(id)).filter(Boolean);
    const open = $('#wearer-contract-pop') && !$('#wearer-contract-pop').hidden;
    box.innerHTML = '<button type="button" id="wearer-contract-btn" aria-expanded="' + (open ? 'true' : 'false') + '">契約を選ぶ ▾</button>'
      + '<div id="wearer-contract-pop" class="wearer-contract-pop"' + (open ? '' : ' hidden') + '>'
      + '<input id="wearer-contract-search" type="search" placeholder="契約名を検索" value="' + esc(search || '') + '">'
      + '<div id="wearer-contract-options">'
      + (visible.map((k) =>
        `<label class="contract-check"><input type="checkbox" name="contract_ids" value="${k.id}" ${checked.has(k.id) ? 'checked' : ''}>${esc(k.name)} / ${esc(k.service_type)}</label>`
      ).join('') || '<p class="muted">該当する契約がありません。</p>')
      + '</div></div>'
      + '<p id="wearer-contract-selected" class="muted">' + (selectedRows.length ? selectedRows.map((k) => esc(k.name)).join('、') : '未選択') + '</p>'
      + [...checked].filter((id) => !visible.some((k) => k.id === id)).map((id) =>
        `<input type="checkbox" name="contract_ids" value="${id}" checked hidden>`
      ).join('');
  }

  function setWearerContractPop(open) {
    const pop = $('#wearer-contract-pop');
    const btn = $('#wearer-contract-btn');
    if (!pop) return;
    pop.hidden = !open;
    if (btn) btn.setAttribute('aria-expanded', open ? 'true' : 'false');
    if (open) $('#wearer-contract-search')?.focus();
  }

  async function loadWearerContracts(search = '') {
    const expectedEditor = editor;
    const expectedCustomer = editorCustomer();
    const request = ++lookupTicket;
    const selected = editor.row?.customer_id === editorCustomer() ? (editor.row.contract_ids || []) : [];
    const response = await records('contracts', { customer_id: editorCustomer() });
    if (editor !== expectedEditor || editorCustomer() !== expectedCustomer || request !== lookupTicket) return;
    const byId = new Map(response.rows.map((k) => [k.id, k]));
    for (const k of (editor.row?.customer_id === editorCustomer() ? editor.row.contracts || [] : [])) {
      if (!byId.has(k.id)) byId.set(k.id, k);
    }
    if (!editor.selectedContracts) editor.selectedContracts = selected;
    editor.contractChoices = [...byId.values()];
    renderWearerContractPicker(editor.contractChoices, search);
  }

  function editorCustomer() {
    return Number($('#edit-form [name=customer_id]')?.value) || selectedCustomerId || 0;
  }

  async function relatedSelect(selector, entity, search = '', extra = {}, selected = null) {
    const expectedCustomer = editorCustomer();
    const response = await records(entity, { customer_id: expectedCustomer, q: search, ...extra });
    let list = response.rows;
    if (selected && !list.some((x) => x.id === selected)) {
      const old = await records(entity, { customer_id: editorCustomer(), id: selected });
      list.push(...old.rows);
    }
    const target = $(selector);
    if (!target || !editor || editorCustomer() !== expectedCustomer) return;
    target.innerHTML = '<option value="">選択してください</option>' + list.map((x) =>
      `<option value="${x.id}" data-service="${esc(x.service_type || '')}">${esc(
        entity === 'units'
          ? x.asset_code + ' / ' + x.barcode + ' / ' + productLabel(x.customer_product_id, x.product_id, x.contract_display_name, x.custom_item_name) + ' / ' + x.size
          : entity === 'wearers'
            ? (x.employee_code ? x.employee_code + ' / ' + x.name : x.name)
            : x.name + ' / ' + x.kind
      )}</option>`
    ).join('');
    if (selected) target.value = String(selected);
  }

  async function updateEditorCustomer() {
    const customer = editorCustomer();
    if (!customer) {
      for (const select of document.querySelectorAll('#edit-form select:not([name=customer_id]):not([name=kind]):not([name=active]):not([name=status]):not([name=service_type])')) {
        select.innerHTML = '<option value="">先に顧客を選択してください</option>';
      }
      return;
    }
    if (editor.entity === 'contract') {
      const old = $('#preset').value;
      $('#preset').innerHTML = '<option value="">独立した契約として登録</option>'
        + catalog.presets.filter((x) => x.customer_id === customer)
          .map((x) => `<option value="${esc(x.ref)}">${esc(x.department + ' / ' + x.name)}</option>`).join('');
      if (editor.row?.source_ref) $('#preset').value = editor.row.source_ref;
      else if ([...$('#preset').options].some((x) => x.value === old)) $('#preset').value = old;
      $('#preset').disabled = !!editor.row;
      document.querySelectorAll('[data-line-product]').forEach((s) => {
        const previous = s.value;
        s.innerHTML = productOptions(customer);
        s.value = previous;
      });
    }
    if (editor.entity === 'wearer') {
      const siteField = $('[name=site_id]');
      editor.selectedContracts = editor.row?.customer_id === customer ? (editor.row.contract_ids || []) : [];
      if (!editor.row?.id) {
        editor.autoContractIds = [];
        editor.autoContractDepartment = '';
        editor.manualUncheckedAuto = [];
      }
      if (siteField && siteField.tagName === 'SELECT') {
        siteField.innerHTML = '<option value="">拠点未指定</option>' + options(catalog.sites.filter((s) => s.customer_id === customer));
        await loadWearerContracts();
        const keptSite = editor.row
          ? (editor.row.site_id || '')
          : (wearerSiteId && wearerSiteId !== WEARER_UNASSIGNED_SITE ? wearerSiteId : '');
        siteField.value = keptSite;
        if (!editor.row?.id) await applyDepartmentContractChecks();
      }
    }
    if (editor.entity === 'unit') {
      const productSelect = $('[name=customer_product_id]');
      if (productSelect && productSelect.tagName === 'SELECT') {
        productSelect.innerHTML = productOptions(customer);
        if (editor.row) productSelect.value = String(editor.row.customer_product_id);
        updateSizes();
      }
    }
    if (editor.entity === 'loan' && ['issue', 'assign'].includes(editor.action)) {
      await Promise.all([
        relatedSelect('[name=unit_id]', 'units', '', { status: '待機' }, editor.unit?.id),
        relatedSelect('[name=wearer_id]', 'wearers', '', { status: '在籍' }),
        relatedSelect('[name=contract_id]', 'contracts')
      ]);
    }
  }

  function updateSizes() {
    const form = $('#edit-form');
    const size = $('[name=size]');
    if (!size || size.tagName !== 'SELECT') return;
    const h = catalog.handles.find((x) => x.id === Number($('[name=customer_product_id]').value));
    const p = catalog.products.find((x) => x.id === h?.product_id);
    fillSizeOptions(size, p, editor.row?.size || '');
    syncOffMasterSizeFields(form);
  }

  async function openEditor(entity, row = null, action = 'save', unit = null) {
    if (!catalog.canWrite) return;
    if (entity === 'contract' && catalog.sharedContracts) {
      goCustomerContracts(sharedContractUrl(row?.source_ref));
      return;
    }
    if (entity === 'wearer' && row && row.id) {
      try {
        const loaded = await loadWearerForEditor(row.id);
        if (!loaded) throw Error('着用者を確認できません。');
        row = loaded;
      } catch (e) {
        error(e);
        return;
      }
    }
    lookupTicket++;
    clearTimeout(lookupTimer);
    editor = { entity, row, action, unit };
    dirty = false;
    $('#form-error').textContent = '';
    $('#submit').disabled = true;
    $('#editor-title').textContent = entity === 'loan'
      ? (['return', 'unassign'].includes(action)
        ? (action === 'unassign' ? '着用登録を解除' : '返却を記録')
        : '貸与・着用を登録')
      : { contract: '契約', wearer: '着用者', unit: '制服個体' }[entity] + (row ? 'を編集' : 'を登録');
    const r = row || {};
    const customer = r.customer_id || unit?.customer_id || cid() || '';
    const notes = `<label>備考<textarea name="notes" rows="3" maxlength="2000">${esc(r.notes || '')}</textarea></label>`;
    let html = '';
    if (entity === 'contract') {
      html = `<div class="fields">${customerField(customer)}<label>WEB依頼の契約を参照（任意）<select id="preset"></select></label>${field('契約名', 'name', r.name, 'text', 'required maxlength="100"')}<label>取引区分<select name="service_type"><option>レンタル</option><option>リース</option><option>CL</option><option>クリーニングのみ</option></select></label><label>契約形態<select name="kind" required>${['個人レンタル', 'リース', '販売', 'その他'].map((x) => `<option>${x}</option>`).join('')}</select></label>${field('契約開始日', 'start_date', r.start_date || today(), 'date', 'required')}${field('契約終了日（未定なら空欄）', 'end_date', r.end_date, 'date')}<label>有効状態<select name="active"><option value="1">有効</option><option value="0">停止</option></select></label></div><p class="muted">WEB依頼を参照した場合は参照先を記録し、初期内容を読み込みます。以後の変更はこの台帳の履歴として保存します。WEB依頼の設定は変えません。</p><h3>契約の対象制服と枚数</h3><p id="quantity-note" class="muted"></p><div id="contract-lines"></div><button id="add-line" type="button">＋ 制服を追加</button>${notes}`;
    }
    if (entity === 'wearer') {
      const nameLabelEmpty = !!(row && !(r.name_label || '').trim());
      const nameLabelValue = esc(r.name_label || (!row ? (r.name || '') : ''));
      const nameLabelPlaceholder = nameLabelEmpty ? '未確認' : '';
      const nameLabelButton = nameLabelEmpty ? '氏名と同じにする' : '氏名をコピー';
      const nameLabelHint = nameLabelEmpty ? '<small class="muted">未確認（空欄のまま保存できます）</small>' : '';
      const lockAffiliation = !!(row && row.id);
      const siteLabel = (catalog.sites.find((s) => s.id === r.site_id) || {}).name || (r.site_id ? String(r.site_id) : '拠点未指定');
      const contractLabel = (r.contracts || []).map((k) => k.name).filter(Boolean).join('、') || '未選択';
      html = '<div class="fields">' + customerField(customer)
        + field('管理番号（任意）', 'employee_code', r.employee_code, 'text', 'maxlength="80"')
        + field('社員番号', 'staff_code', r.staff_code || '', 'text', 'maxlength="80"')
        + field('着用者名', 'name', r.name, 'text', 'required maxlength="100"')
        + field('フリガナ', 'kana', r.kana, 'text', 'maxlength="100"')
        + (lockAffiliation
          ? '<p>拠点</p><p>' + esc(siteLabel) + '</p><input type="hidden" name="site_id" value="' + esc(r.site_id || '') + '">'
            + '<p>部署</p><p>' + esc(r.department || '未設定') + '</p><input type="hidden" name="department" value="' + esc(r.department || '') + '">'
            + '<div class="wide"><p>利用する契約</p><p>' + esc(contractLabel) + '</p></div>'
          : '<label>拠点<select name="site_id"></select></label>'
            + field('部署', 'department', r.department, 'text', 'maxlength="100"')
            + '<div class="wide"><p>利用する契約（複数選択可）</p><div id="wearer-contracts"></div></div>')
        + '<label>在籍状態<select name="status">' + ['在籍', '休止', '退職'].map((x) => '<option>' + x + '</option>').join('') + '</select></label>'
        + field('開始日', 'service_start_date', wearerStartDateInputValue(r), 'date')
        + field('退職日', 'left_date', dateInputValue(r.left_date), 'date')
        + field('サイズ情報', 'size_notes', r.size_notes, 'text', 'maxlength="500" placeholder="例：白衣M、パンツL"')
        + field('バーコードの色', 'barcode_color', r.barcode_color || '', 'text', 'maxlength="40" placeholder="空欄なら契約の初期値"')
        + field('ネームの色', 'name_color', r.name_color || '', 'text', 'maxlength="40" placeholder="空欄なら契約の初期値"')
        + '<label class="wide">ネームラベル出力名<div class="name-label-row"><input name="name_label" type="text" maxlength="100" value="' + nameLabelValue + '" placeholder="' + nameLabelPlaceholder + '"><button type="button" id="copy-name-label">' + nameLabelButton + '</button></div>' + nameLabelHint + '</label></div>'
        + (lockAffiliation ? '<p class="muted">変更は異動から</p>' : '')
        + '<p class="muted">退職・休止に変更しても、貸与中の制服と履歴は残ります。返却待ちは概要で確認できます。</p>' + notes;
    }
    if (entity === 'unit') {
      const barcodeReadonly = row && !r.relabel_needed ? 'readonly' : '';
      const customKey = String(r.custom_item_key || '').trim();
      const productField = customKey
        ? `<label class="wide">CL品目（在庫に紐づかない）<input name="custom_item_name" value="${esc(r.custom_item_name || r.contract_display_name || '')}" readonly></label><input type="hidden" name="customer_product_id" value="0">`
        : `<label class="wide">在庫の商品・加工<select name="customer_product_id" required ${row ? 'disabled' : ''}></select></label>`;
      const sizeField = customKey
        ? field('サイズ（空欄可）', 'size', r.size || '', 'text', 'maxlength="40" placeholder="空欄のまま保存できます"')
        : `<label>サイズ<select name="size" required></select></label>${offMasterSizeFieldsHtml()}`;
      html = `<div class="fields">${customerField(customer)}${field('制服1枚のバーコード（空欄なら自動発行）', 'barcode', r.barcode || '', 'text', 'maxlength="150" ' + barcodeReadonly + ' placeholder="空欄で自動"')}${productField}${sizeField}<label>個体の状態<select name="status">${['待機', '修理', '廃棄'].map((x) => `<option>${x}</option>`).join('')}</select></label>${field('登録・取得日', 'acquired_date', r.acquired_date || today(), 'date')}${field('股下(cm)', 'inseam_cm', r.inseam_cm == null ? '' : r.inseam_cm, 'text')}${field('洗濯回数', 'wash_count', r.wash_count == null ? 0 : r.wash_count, 'number', 'min="0" step="1"')}${field('商品枝番号', 'branch_no', r.branch_no || '', 'text', 'maxlength="80"')}<label>ラベル替え<select name="relabel_needed"><option value="0">なし</option><option value="1"${r.relabel_needed ? ' selected' : ''}>あり</option></select></label></div><p class="muted">管理番号は保存時に RU-＋8桁で自動採番します。バーコードを空欄にすると 5 始まりの8桁数字を発行します（管理番号とは別）。</p>${notes}`;
    }
    if (entity === 'loan' && ['issue', 'assign'].includes(action)) {
      html = `<div class="fields">${customerField(customer)}<label>開始日<input name="issued_date" type="date" value="${today()}" required></label><label>個体を検索<input data-lookup="units" data-target="unit_id" type="search" placeholder="個体番号・バーコード"></label><label>制服個体<select name="unit_id" required></select></label><label>着用者を検索<input data-lookup="wearers" data-target="wearer_id" type="search" placeholder="社員番号・名前"></label><label>着用者<select name="wearer_id" required></select></label><label>契約を検索<input data-lookup="contracts" data-target="contract_id" type="search" placeholder="契約名"></label><label>適用する契約<select name="contract_id" required></select></label></div><p class="muted">レンタル契約なら貸与、クリーニングのみの契約なら着用登録になります。着用者に紐づけ済みの利用契約を選んでください。1枚の個体を同時に複数人へ登録できません。在庫数量は変わりません。</p>`;
    }
    if (entity === 'loan' && ['return', 'unassign'].includes(action)) {
      html = `<div class="info-card"><strong>${esc(r.asset_code)} / ${esc(r.wearer_name)}</strong><p>開始日：${esc(r.issued_date)}</p></div><div class="fields">${field(action === 'unassign' ? '着用終了日' : '返却日', 'returned_date', today(), 'date', 'required')}<label class="wide">返却メモ<textarea name="return_notes" maxlength="1000" rows="3"></textarea></label></div>`;
    }
    $('#fields').innerHTML = html;
    $('#editor').showModal();
    try {
      if (entity !== 'loan' || ['issue', 'assign'].includes(action)) {
        $('[name=customer_id]').value = String(customer);
        await updateEditorCustomer();
      }
      if (entity === 'contract') {
        $('[name=service_type]').value = r.service_type || 'レンタル';
        $('[name=kind]').value = r.kind || '個人レンタル';
        $('[name=active]').value = row ? String(r.active) : '1';
        for (const line of r.lines || [{}]) addLine(line);
        syncContractService();
        $('#add-line').onclick = () => { addLine(); syncContractService(); dirty = true; };
        $('#preset').onchange = () => {
          const preset = catalog.presets.find((x) => x.ref === $('#preset').value);
          if (!preset) return;
          $('[name=name]').value = preset.name;
          $('[name=kind]').value = ['個人レンタル', 'リース', '販売', 'その他'].includes(preset.kind) ? preset.kind : 'その他';
          $('#contract-lines').innerHTML = '';
          preset.lines.forEach(addLine);
          dirty = true;
        };
      }
      if (entity === 'wearer' || entity === 'unit') $('[name=status]').value = r.status || '在籍';
      if (entity === 'wearer') {
        const copyBtn = $('#copy-name-label');
        if (copyBtn) copyBtn.onclick = () => {
          const name = $('[name=name]')?.value || '';
          const input = $('[name=name_label]');
          if (input) { input.value = name; dirty = true; }
        };
        if (!row && $('[name=name_label]') && !$('[name=name_label]').value && $('[name=name]')?.value) $('[name=name_label]').value = $('[name=name]').value;
        $('[name=name]')?.addEventListener('input', () => {
          if (!row && editor && $('[name=name_label]') && !$('[name=name_label]').dataset.touched) $('[name=name_label]').value = $('[name=name]').value;
        });
        $('[name=name_label]')?.addEventListener('input', () => { if ($('[name=name_label]')) $('[name=name_label]').dataset.touched = '1'; });
      }

      if (entity === 'unit') {
        $('[name=status]').value = r.status || '待機';
      }
      $('#submit').disabled = false;
      dirty = false;
    } catch (e) {
      $('#form-error').textContent = e.message;
      $('#submit').disabled = true;
    }
  }

  function closeEditor() {
    if (busy) return;
    if (dirty && !confirm('保存していない入力を破棄しますか？')) return;
    dirty = false;
    editor = null;
    $('#editor').close();
  }

  $('#editor-close').onclick = closeEditor;
  $('#editor-cancel').onclick = closeEditor;
  $('#editor').addEventListener('cancel', (e) => { e.preventDefault(); closeEditor(); });
  $('#edit-form').addEventListener('input', () => { dirty = true; });
  $('#edit-form').addEventListener('change', async (e) => {
    try {
      if (e.target.name === 'customer_product_id') updateSizes();
      if (e.target.name === 'size') syncOffMasterSizeFields($('#edit-form'));
      if (e.target.name === 'service_type') {
        syncContractService();
      }
      if (e.target.name === 'site_id' && editor.entity === 'wearer' && !editor.row?.id) {
        applyDepartmentContractChecks().catch(error);
      }
      if (e.target.name === 'contract_ids') {
        const contractId = Number(e.target.value);
        editor.selectedContracts = [...new Set([
          ...(editor.selectedContracts || editor.row?.contract_ids || []).filter((k) => k !== contractId),
          ...(e.target.checked ? [contractId] : [])
        ])];
        if (!editor.row?.id) {
          const unchecked = new Set((editor.manualUncheckedAuto || []).map(Number));
          if (!e.target.checked && (editor.autoContractIds || []).map(Number).includes(contractId)) unchecked.add(contractId);
          if (e.target.checked) unchecked.delete(contractId);
          editor.manualUncheckedAuto = [...unchecked];
        }
        const selected = $('#wearer-contract-selected');
        if (selected) {
          const names = (editor.contractChoices || []).filter((k) => editor.selectedContracts.includes(k.id)).map((k) => k.name);
          selected.textContent = names.length ? names.join('、') : '未選択';
        }
        setWearerContractPop(false);
      }
      dirty = true;
    } catch (err) {
      $('#form-error').textContent = err.message;
    }
  });
  $('#edit-form').addEventListener('click', (e) => {
    const b = e.target.closest('[data-remove-line]');
    if (b) {
      b.closest('.contract-line').remove();
      dirty = true;
    }
    if (e.target.closest('#wearer-contract-btn')) {
      const pop = $('#wearer-contract-pop');
      if (!pop) return;
      setWearerContractPop(pop.hidden);
    }
  });
  document.addEventListener('click', (e) => {
    const pop = $('#wearer-contract-pop');
    if (!pop || pop.hidden) return;
    const target = e.target;
    if (!target || typeof target.closest !== 'function') {
      setWearerContractPop(false);
      return;
    }
    if (target.closest('#wearer-contract-btn')) return;
    if (target.closest('#wearer-contract-pop')) return;
    setWearerContractPop(false);
  });
  $('#edit-form').addEventListener('input', (e) => {
    if (e.target.id === 'wearer-contract-search' && !e.isComposing) {
      const term = e.target.value;
      renderWearerContractPicker((editor.contractChoices || []), term);
      const pop = $('#wearer-contract-pop');
      if (pop) pop.hidden = false;
      $('#wearer-contract-search')?.focus();
    }
    if (e.target.name === 'department') {
      loadWearerContracts().then(() => applyDepartmentContractChecks()).catch(error);
    }
  });
  $('#edit-form').addEventListener('input', (e) => {
    const el = e.target;
    if (!el.dataset.lookup || e.isComposing) return;
    clearTimeout(lookupTimer);
    const own = ++lookupTicket;
    lookupTimer = setTimeout(async () => {
      try {
        const response = await records(el.dataset.lookup, {
          customer_id: editorCustomer(),
          q: el.value,
          ...(el.dataset.lookup === 'units' ? { status: '待機' } : el.dataset.lookup === 'wearers' ? { status: '在籍' } : {})
        });
        if (own !== lookupTicket || !editor) return;
        const target = $(`[name=${el.dataset.target}]`);
        target.innerHTML = '<option value="">選択してください</option>' + response.rows.map((x) =>
          `<option value="${x.id}" data-service="${esc(x.service_type || '')}">${esc(
            el.dataset.lookup === 'units'
              ? x.asset_code + ' / ' + x.barcode
              : el.dataset.lookup === 'wearers'
                ? (x.employee_code ? x.employee_code + ' / ' + x.name : x.name)
                : x.name
          )}</option>`
        ).join('');
      } catch (err) {
        $('#form-error').textContent = err.message;
      }
    }, 250);
  });

  $('#edit-form').onsubmit = async (e) => {
    e.preventDefault();
    if (busy || !editor) return;
    const values = Object.fromEntries(new FormData(e.currentTarget));
    const payload = { ...values, entity: editor.entity, action: editor.action };
    if (editor.row) {
      payload.id = editor.row.id;
      payload.version = editor.row.version;
    }
    if (editor.entity !== 'loan') {
      payload.customer_id = editor.row?.customer_id || selectedCustomerId || editorCustomer();
    }
    if (editor.entity === 'contract') {
      payload.active = values.active === '1';
      payload.source_ref = editor.row?.source_ref || $('#preset').value || null;
      payload.lines = [...document.querySelectorAll('.contract-line')].map((line) => ({
        customer_product_id: Number(line.querySelector('select').value),
        quantity: Number(line.querySelector('input').value)
      }));
    }
    if (editor.entity === 'wearer') {
      payload.contract_ids = editor.row?.id
        ? (editor.row.contract_ids || [])
        : (editor.selectedContracts || editor.row?.contract_ids || []);
      if (editor.row?.id) {
        payload.site_id = editor.row.site_id || '';
        payload.department = editor.row.department || '';
      }
    }
    if (editor.entity === 'unit') {
      const customKey = String(editor.row?.custom_item_key || '').trim();
      if (customKey) {
        payload.customer_product_id = 0;
        payload.custom_item_key = customKey;
        payload.size = String(values.size || '').trim();
        payload.allow_off_master_size = 0;
      } else {
        payload.customer_product_id = editor.row?.customer_product_id || Number(values.customer_product_id);
        const sizePayload = resolveSizePayload(e.currentTarget);
        payload.size = sizePayload.size;
        payload.allow_off_master_size = sizePayload.allow_off_master_size;
      }
      payload.wash_count = values.wash_count === '' || values.wash_count == null ? 0 : Number(values.wash_count);
      payload.inseam_cm = values.inseam_cm === '' || values.inseam_cm == null ? '' : values.inseam_cm;
      payload.relabel_needed = values.relabel_needed === '1';
    }
    if (editor.entity === 'loan' && ['issue', 'assign'].includes(editor.action)) {
      for (const k of ['unit_id', 'wearer_id', 'contract_id']) payload[k] = Number(values[k]);
      payload.action = ['CL', 'クリーニングのみ'].includes($('[name=contract_id]').selectedOptions[0]?.dataset.service)
        ? 'assign'
        : 'issue';
    }
    busy = true;
    $('#submit').disabled = true;
    $('#form-error').textContent = '';
    try {
      const saved = await api('/api/rental/save', payload);
      dirty = false;
      editor = null;
      $('#editor').close();
      notice(payload.entity === 'loan'
        ? ({
          issue: '貸与を記録しました。',
          assign: '着用登録を記録しました。',
          unassign: '着用登録を解除しました。',
          return: '返却を記録しました。'
        })[payload.action]
        : (payload.entity === 'unit' && !payload.id && saved.barcode
          ? '個体を登録しました。バーコード：' + saved.barcode
          : '台帳に保存しました。'));
      await refresh();
      if (payload.entity === 'unit' && !payload.id && saved.id) {
        try {
          const unit = (await records('units', { id: saved.id })).rows[0];
          if (unit) printUnitLabels([unit]);
        } catch (_) { /* optional */ }
      }
    } catch (err) {
      $('#form-error').textContent = err.message;
    } finally {
      busy = false;
      $('#submit').disabled = false;
    }
  };

  const facts = (items) => '<dl class="facts">' + items.map(([label, value]) =>
    `<div><dt>${label}</dt><dd>${value == null || value === undefined ? '—' : esc(value)}</dd></div>`
  ).join('') + '</dl>';

  async function openDetail(id, entity = ledgerEntity()) {
    try {
      if (typeof id === 'string' && entity && typeof entity === 'object' && entity.id != null) {
        const row = entity;
        entity = id;
        id = row.id;
      }
      const result = await records(entity, { id });
      const r = result.rows[0];
      if (!r) throw Error('対象を確認できません。');
      detail = { entity, row: r };
      $('#detail-title').textContent = entity === 'loans' ? '貸与・着用登録の記録' : titles[entity] + 'の詳細';
      let html = '';
      if (entity === 'contracts') {
        html = (catalog.sharedContracts ? '<p class="muted">契約・対象制服・枚数は指示書デスクの共通設定を参照しています。</p>' : '')
          + facts([
            ['顧客', customerName(r.customer_id)], ['契約名', r.name], ['取引区分', r.service_type],
            ['契約形態', r.kind],
            ['期間', (r.start_date === '0001-01-01' ? '開始日未設定' : r.start_date) + ' 〜 ' + (r.end_date || '終了日未定')],
            ['状態', r.active ? '有効' : '停止'], ['備考', r.notes]
          ])
          + '<h3>対象制服</h3>'
          + r.lines.map((x) => `<p>${esc(productLabel(x.customer_product_id, x.product_id, x.display_name))} <strong>${x.quantity == null ? '数量は受注時に指定' : x.quantity + '枚'}</strong></p>`).join('');
      }
      if (entity === 'wearers') {
        html = facts([
          ['顧客', customerName(r.customer_id)], ['着用者', r.name], ['管理番号', r.employee_code],
          ['社員番号', r.staff_code || '—'], ['フリガナ', r.kana],
          ['拠点', catalog.sites.find((s) => s.id === r.site_id)?.name],
          ['部署', r.department], ['在籍状態', r.status],
          ['開始日', r.service_start_date || '—'], ['入社日', r.joined_date || '—'], ['退職日', r.left_date || '—'],
          ['利用契約', (r.contracts || []).map((k) => k.name + ' / ' + k.service_type).join('、') || '未設定'],
          ['バーコードの色', colorLabel(r.effective_barcode_color, r.effective_barcode_color_source)],
          ['ネームの色', colorLabel(r.effective_name_color, r.effective_name_color_source)],
          ['ネームラベル出力名', (r.name_label || '').trim() ? r.name_label : '未確認'],
          ['サイズ情報', r.size_notes], ['特記事項', r.notes],
          ['作成日', r.created_at], ['更新日', r.updated_at]
        ]);
      }
      if (entity === 'units') {
        html = facts([
          ['管理番号', r.asset_code], ['個体バーコード', r.barcode], ['顧客', customerName(r.customer_id)],
          ['制服', productLabel(r.customer_product_id, r.product_id, r.contract_display_name, r.custom_item_name)],
          ['サイズ', sizeDisplayText(r.size, r.customer_product_id, r.custom_item_key) + (isOffMasterSize(r.customer_product_id, r.size, r.custom_item_key) ? '（在庫にないサイズ）' : '')],
          ['股下', formatInseamCm(r.inseam_cm)],
          ['洗濯回数', r.wash_count == null ? '' : String(r.wash_count)],
          ['商品枝番号', r.branch_no || ''],
          ['ラベル替え', r.relabel_needed ? 'あり' : ''],
          ['未返却', r.unreturned ? 'あり' : 'なし'],
          ['状態', r.loan_id ? (r.relation_type === '着用登録' ? '着用登録中 / ' : '貸与中 / ') + r.wearer_name : r.status],
          ['登録・取得日', r.acquired_date], ['備考', r.notes]
        ]);
      }
      if (entity === 'loans') {
        html = facts([
          ['バーコード', r.barcode], ['管理番号', r.asset_code], ['顧客', customerName(r.customer_id)],
          ['着用者', r.wearer_name],
          ['商品', productLabel(r.customer_product_id, r.product_id, r.contract_display_name, r.custom_item_name)],
          ['サイズ', sizeDisplayText(r.size, r.customer_product_id, r.custom_item_key) + (isOffMasterSize(r.customer_product_id, r.size, r.custom_item_key) ? '（在庫にないサイズ）' : '')],
          ['股下', formatInseamCm(r.inseam_cm)],
          ['洗濯回数', r.wash_count == null ? '' : String(r.wash_count)],
          ['商品枝番号', r.branch_no || ''],
          ['ラベル替え', r.relabel_needed ? 'あり' : ''],
          ['未返却', r.unreturned ? 'あり' : 'なし'],
          ['区分', r.contract_service_type || r.issued_snapshot?.contract?.service_type || ''],
          ['登録区分', r.relation_type],
          ['適用契約', r.contract_name],
          ['開始日', r.issued_date],
          ['終了日', r.returned_date || (r.relation_type === '着用登録' ? '着用登録中' : '貸与中')],
          ['備考', r.wearer_notes || '']
        ])
          + '<h3>異動の記録</h3>'
          + '<p>' + esc(loanTransferHistoryText(r.transfer_records)) + '</p>';
      }
      if (['units', 'wearers'].includes(entity)) {
        const loans = await records('loans', { [entity === 'units' ? 'unit_id' : 'wearer_id']: r.id });
        html += '<h3>貸与・着用登録の履歴（直近50件）</h3>'
          + (loans.rows.map((l) =>
            `<p><button type="button" data-loan-detail="${l.id}">${esc(l.asset_code)} / ${esc(l.wearer_name)} / ${esc(l.issued_date)} → ${esc(l.returned_date || (l.relation_type === '着用登録' ? '着用登録中' : '貸与中'))}</button></p>`
          ).join('') || '<p class="muted">貸与・着用登録の記録はありません。</p>');
      }
      if (entity !== 'loans') {
        const events = await records('events', { record_type: single[entity], record_id: r.id });
        html += '<h3>操作履歴（直近50件）</h3><ol class="timeline">'
          + events.rows.map((x) =>
            `<li><button type="button" data-history-id="${x.id}">${esc(x.action)}の内容を見る</button><small>${esc(x.at)} / ${esc(x.actor)}</small></li>`
          ).join('') + '</ol>';
      }
      $('#detail-body').innerHTML = html;
      const writeActions = catalog.canWrite
        ? (entity !== 'loans'
          ? '<button type="button" id="detail-edit">' + (entity === 'contracts' && catalog.sharedContracts ? '顧客・契約管理で変更' : '台帳を編集') + '</button>'
          : '')
          + (entity === 'units' && !r.loan_id && r.status === '待機'
            ? '<button type="button" id="detail-issue" class="primary">この個体を貸与・着用登録</button>'
            : '')
          + (entity === 'loans' && !r.returned_date && pageMode !== 'uniforms'
            ? `<button type="button" id="detail-return" class="primary">${r.relation_type === '着用登録' ? '着用登録を解除' : '返却を記録'}</button>`
            : '')
        : '';
      const printAction = entity === 'units'
        ? '<button type="button" id="detail-print-label">ラベル印刷</button>'
        : '';
      $('#detail-actions').innerHTML = writeActions + printAction;
      if (!$('#detail').open) $('#detail').showModal();
    } catch (e) {
      error(e);
    }
  }

  $('#detail-close').onclick = () => $('#detail').close();
  $('#detail').addEventListener('click', (e) => {
    const b = e.target.closest('button');
    if (!b || !detail) return;
    if (b.dataset.historyId) {
      records('events', { id: Number(b.dataset.historyId) }).then((result) => {
        const event = result.rows[0];
        if (!event) return;
        const p = event.payload || {};
        const labels = {
          name: '名称', employee_code: '管理番号', department: '所属部署', service_type: '取引区分',
          kind: '契約形態',
          start_date: '契約開始日', end_date: '契約終了日', size_notes: 'サイズ情報',
          barcode: '個体バーコード', size: 'サイズ', size_before: '変更前のサイズ', size_after: '変更後のサイズ',
          status: '状態', issued_date: '貸与日',
          date: '記録日', notes: '備考', loan_id: '貸与記録番号'
        };
        const items = Object.entries(labels).filter(([key]) => p[key] !== undefined).map(([key, label]) => [label, String(p[key] ?? '')]);
        let section = $('#history-snapshot');
        if (!section) {
          section = document.createElement('section');
          section.id = 'history-snapshot';
          $('#detail-body').append(section);
        }
        section.innerHTML = '<h3>' + esc(event.action) + '時点の記録</h3>' + facts(items)
          + (p.lines ? '<h3>当時の貸与枚数</h3>' + p.lines.map((x) => '<p>' + esc(productLabel(x.customer_product_id, x.product_id)) + ' / ' + x.quantity + '枚</p>').join('') : '');
        section.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
      }).catch(error);
    }
    if (b.dataset.loanDetail) openDetail(Number(b.dataset.loanDetail), 'loans');
    if (b.id === 'detail-edit') {
      $('#detail').close();
      openEditor(single[detail.entity], detail.row);
    }
    if (b.id === 'detail-issue') {
      $('#detail').close();
      openEditor('loan', null, 'issue', detail.row);
    }
    if (b.id === 'detail-return') {
      const row = detail.row;
      $('#detail').close();
      openLoanReturnConfirm(row);
    }
    if (b.id === 'detail-print-label' && detail.entity === 'units') {
      printUnitLabels([detail.row]);
    }
  });

  function customerSortName(name) {
    return String(name).normalize('NFKC').replace(/株式会社|有限会社|\(\s*[株有]\s*\)/g, '').trim();
  }
  function customerReadingName(c) {
    const name = customerSortName(c.name);
    if (!/^\p{Script=Han}/u.test(name)) return name;
    const reading = customerSortName(c.kana || '');
    return /^[ぁ-ゖァ-ヺ]/u.test(reading) ? reading : name;
  }
  function customerGroup(name) {
    let ch = customerSortName(name).normalize('NFD')[0] || '';
    if (/[0-9]/.test(ch)) return '数字';
    if (/[a-z]/i.test(ch)) return ch.toUpperCase();
    if (ch >= 'ァ' && ch <= 'ヶ') ch = String.fromCharCode(ch.charCodeAt(0) - 0x60);
    const kanaRows = [
      ['あ行', 'ぁあぃいぅうぇえぉお'], ['か行', 'かきくけこゕゖ'], ['さ行', 'さしすせそ'],
      ['た行', 'たちっつてと'], ['な行', 'なにぬねの'], ['は行', 'はひふへほ'],
      ['ま行', 'まみむめも'], ['や行', 'ゃやゅゆょよ'], ['ら行', 'らりるれろ'], ['わ行', 'ゎわゐゑをん']
    ];
    return kanaRows.find((x) => x[1].includes(ch))?.[0] || (/\p{Script=Han}/u.test(ch) ? '読み未登録' : 'その他');
  }
  function sortedCustomers() {
    const collator = new Intl.Collator('ja', { numeric: true, sensitivity: 'base' });
    return [...catalog.customers].sort((a, b) =>
      collator.compare(customerReadingName(a), customerReadingName(b))
      || collator.compare(a.name, b.name)
      || a.id - b.id
    );
  }

  function renderCustomerList() {
    const term = normalize($('#customer-list-search').value.trim());
    const list = sortedCustomers().filter((c) => normalize(c.name + ' ' + (c.kana || '')).includes(term));
    const groups = new Map();
    const order = ['数字', ...'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'あ行', 'か行', 'さ行', 'た行', 'な行', 'は行', 'ま行', 'や行', 'ら行', 'わ行', '読み未登録', 'その他'];
    for (const c of list) {
      const group = customerGroup(customerReadingName(c));
      if (!groups.has(group)) groups.set(group, []);
      groups.get(group).push(c);
    }
    const shown = order.filter((g) => groups.has(g));
    $('#customer-list-count').textContent = list.length + '件 / 全' + catalog.customers.length + '件';
    $('#customer-list-index').innerHTML = shown.map((g, i) =>
      `<button type="button" data-customer-group="uc-group-${i}">${esc(g)} <small>${groups.get(g).length}</small></button>`
    ).join('');
    $('#customer-list-grid').innerHTML = shown.length
      ? shown.map((g, i) =>
        `<section class="customer-group" id="uc-group-${i}"><h3>${esc(g)}<span>${groups.get(g).length}件</span></h3><div class="customer-group-items">${
          groups.get(g).map((c) =>
            `<button type="button" data-list-customer="${c.id}" aria-pressed="${c.id === customerListTarget?.selectedId()}"${c.id === selectedCustomerId ? ' aria-current="true"' : ''}>${esc(c.name)}${c.id === selectedCustomerId || c.id === customerListTarget?.selectedId() ? '<small>選択中</small>' : ''}</button>`
          ).join('')
        }</div></section>`
      ).join('')
      : '<p class="customer-no-match">一致する顧客がありません。</p>';
    $('#customer-list-grid').scrollTop = 0;
  }

  function openCustomerSwitchList() {
    if (busy) return false;
    const dlg = $('#customer-list');
    if (!dlg) return false;
    customerListTarget = {
      selectedId: () => selectedCustomerId,
      select: (id) => selectCustomer(id),
      close() {}
    };
    const search = $('#customer-list-search');
    if (search) search.value = '';
    renderCustomerList();
    if (!dlg.open) dlg.showModal();
    search?.focus();
    syncMenuCustomerButton();
    return true;
  }

  $('#customer-list-close').onclick = () => closeCustomerList();
  $('#customer-list-search').addEventListener('input', (e) => {
    if (!e.isComposing) renderCustomerList();
  });
  $('#customer-list-search').addEventListener('compositionend', renderCustomerList);
  $('#customer-list-grid').onclick = (e) => {
    const b = e.target.closest('[data-list-customer]');
    if (!b) return;
    const selected = customerListTarget?.select(Number(b.dataset.listCustomer));
    if (selected === false) return;
    closeCustomerList();
  };
  $('#customer-list-index').onclick = (e) => {
    const b = e.target.closest('[data-customer-group]');
    if (!b) return;
    const group = document.getElementById(b.dataset.customerGroup);
    const container = $('#customer-list-grid');
    container.scrollTo({
      top: group.getBoundingClientRect().top - container.getBoundingClientRect().top + container.scrollTop - 4,
      behavior: 'smooth'
    });
  };
  $('#customer-list').addEventListener('close', () => {
    customerListTarget?.close?.();
    customerListTarget = null;
    syncMenuCustomerButton();
  });
  $('#customer-list').addEventListener('click', (e) => {
    if (e.target !== $('#customer-list')) return;
    const rect = e.target.getBoundingClientRect();
    const outside = e.clientX < rect.left || e.clientX > rect.right
      || e.clientY < rect.top || e.clientY > rect.bottom;
    if (outside) closeCustomerList();
  });
  $('#customer-list').addEventListener('keydown', (e) => {
    if (e.key !== 'Escape') return;
    e.preventDefault();
    closeCustomerList();
  });
  $('#customer-list').addEventListener('cancel', (e) => {
    e.preventDefault();
    closeCustomerList();
  });

  document.addEventListener('click', (e) => {
    const sortHead = e.target.closest && e.target.closest('th[data-sort-key]');
    if (sortHead && !e.target.closest('a')) {
      applyListSort(sortHead.dataset.sortList, sortHead.dataset.sortKey);
      return;
    }
    const b = e.target.closest('button, tr[data-pick-customer], tr[data-select-wearer], tr[data-roster-wearer]');
    if (!b) return;
    if (b.dataset.tab) changeTab(b.dataset.tab);
    if (b.dataset.detail) openDetail(Number(b.dataset.detail), ledgerEntity());
    if (b.matches && b.matches('tr[data-select-wearer]') && !e.target.closest('button, a, input, select, textarea')) {
      selectWearer(b.dataset.selectWearer);
    }
    if (b.matches && b.matches('tr[data-roster-wearer]') && !e.target.closest('button, a, input, select, textarea, label, td.check-cell')) {
      openWearerRosterDialog(b.dataset.rosterWearer).catch(error);
    }
    if (b.dataset.rosterDetail) {
      e.stopPropagation();
      closeRosterOpsMenu();
      openWearerRosterDetail(b.dataset.rosterDetail).catch(error);
      return;
    }
    if (b.dataset.rosterOps) {
      e.stopPropagation();
      openRosterOpsMenu(b, Number(b.dataset.rosterOps));
      return;
    }
    if (b.dataset.leaveWearer) {
      e.stopPropagation();
      closeRosterOpsMenu();
      openWearerLeaveDialog(Number(b.dataset.leaveWearer));
      return;
    }
    if (b.dataset.transferWearer) {
      e.stopPropagation();
      closeRosterOpsMenu();
      openWearerTransferDialog(Number(b.dataset.transferWearer));
      return;
    }
    if (b.dataset.cancelTransfer) {
      e.stopPropagation();
      const rowEl = b.closest('[data-transfer-kind]');
      cancelWearerTransfer(Number(b.dataset.cancelTransfer), rowEl ? rowEl.dataset.transferKind : 'wearer').catch(error);
      return;
    }
    if (b.dataset.transferUnit) {
      e.stopPropagation();
      openUnitTransferFromBarcode(b.dataset.transferBarcode, Number(b.dataset.transferUnit)).catch(error);
      return;
    }
    if (b.dataset.editWearer) {
      e.stopPropagation();
      closeRosterOpsMenu();
      openWearerRosterEditor(Number(b.dataset.editWearer)).catch(error);
      return;
    }
    if (b.dataset.rosterStatus) {
      rosterStatusTab = b.dataset.rosterStatus;
      renderWearerRosterDialog();
    }
    if (b.id === 'wearers-batch-leave') {
      startWearerBatchLeave();
      return;
    }
    if (b.id === 'wearers-batch-transfer') {
      startWearerBatchTransfer();
      return;
    }
    if (b.id === 'wearer-roster-batch-transfer') {
      openRosterCheckedUnitTransferBatchDialog().catch(error);
      return;
    }
    if (b.id === 'wearer-roster-batch-return') {
      startRosterCheckedUnitReturn();
      return;
    }
    if (b.id === 'issue-new-toggle') {
      showIssueForm('new').catch(error);
    }
    if (b.dataset.detailLoan) {
      const loan = activeLoans.find((x) => x.id === Number(b.dataset.detailLoan));
      if (loan) openDetail('loans', loan);
    }
    if (b.dataset.uniformStatus) {
      uniformStatusTab = b.dataset.uniformStatus;
      renderUniformsPanel();
      syncUnitsPrintBar();
    }
    if (b.dataset.transferListKind) {
      switchTransferListKind(b.dataset.transferListKind);
    }
    if (b.dataset.detailUnit) {
      const unit = unassignedUnits.find((x) => x.id === Number(b.dataset.detailUnit))
        || unitPool.find((x) => x.id === Number(b.dataset.detailUnit));
      if (unit) openDetail('units', unit);
    }
    if (b.dataset.returnLoan) {
      const loan = findLoanById(b.dataset.returnLoan);
      if (loan) openLoanReturnConfirm(loan);
    }
    if (b.dataset.printUnit) {
      const unit = unitPool.find((x) => x.id === Number(b.dataset.printUnit));
      if (unit) printUnitLabels([unit]);
    }
  });
  document.addEventListener('keydown', (e) => {
    if (e.key !== 'Enter' && e.key !== ' ' && e.key !== 'Spacebar') return;
    const sortHead = e.target && e.target.closest ? e.target.closest('th[data-sort-key]') : null;
    if (sortHead && e.target === sortHead) {
      e.preventDefault();
      applyListSort(sortHead.dataset.sortList, sortHead.dataset.sortKey);
      return;
    }
    const row = e.target && e.target.closest ? e.target.closest('tr[data-select-wearer]') : null;
    if (row && e.target === row) {
      e.preventDefault();
      selectWearer(row.dataset.selectWearer);
      return;
    }
    const rosterRow = e.target && e.target.closest ? e.target.closest('tr[data-roster-wearer]') : null;
    if (!rosterRow || e.target !== rosterRow) return;
    e.preventDefault();
    openWearerRosterDialog(rosterRow.dataset.rosterWearer).catch(error);
  });

  $('#create').onclick = () => {
    openEditor(single[tab] || 'wearer');
  };
  $('#menu-customer-name')?.addEventListener('click', () => openCustomerSwitchList());
  $('#workspace-pick-customer')?.addEventListener('click', () => openCustomerSwitchList());
  $('#menu-legacy-import')?.addEventListener('click', (e) => {
    if (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    openLegacyImport();
  });
  document.querySelectorAll('.rental-menu a[data-tab="home"], .rental-menu a[data-tab="uniforms"], .rental-menu a[data-tab="wearers_roster"], .rental-menu a[data-tab="transfers"], .rental-menu a[data-tab="rental_fees"]').forEach((link) => {
    link.addEventListener('click', (e) => {
      if (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      e.preventDefault();
      const tabName = link.dataset.tab;
      switchPageMode(
        tabName === 'uniforms' ? 'uniforms'
          : tabName === 'wearers_roster' ? 'wearers'
          : tabName === 'transfers' ? 'transfer_schedules'
          : tabName === 'rental_fees' ? 'rental_fees'
          : 'overview'
      );
    });
  });
  $('#rental-fees-month')?.addEventListener('change', () => {
    rentalFeesMonth = $('#rental-fees-month').value || currentMonthValue();
    deliveryViewMonth = rentalFeesMonth;
    refresh().catch(error);
  });
  document.querySelectorAll('[data-rental-fee-kind]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const next = btn.getAttribute('data-rental-fee-kind') || 'レンタル';
      if (next === rentalFeesKind) return;
      rentalFeesKind = next;
      deliveryViewService = next === 'all' ? 'all' : next;
      rentalFeesOpenRows = new Set();
      syncRentalFeesKindButtons();
      syncUrl('replace');
      refresh().catch(error);
    });
  });
  $('#delivery-view-excel')?.addEventListener('click', () => {
    downloadDeliveryViewExcel(false).catch(error);
  });
  $('#delivery-view-excel-bill')?.addEventListener('click', () => {
    downloadDeliveryViewExcel(true).catch(error);
  });
  document.querySelectorAll('[data-rental-invoice-scope]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const next = btn.getAttribute('data-rental-invoice-scope') || 'site';
      if (next === rentalInvoiceScope) return;
      rentalInvoiceScope = next;
      refreshRentalInvoice().catch(error);
    });
  });
  $('#rental-invoice-print')?.addEventListener('click', () => printRentalInvoice());
  $('#rental-invoice-confirm')?.addEventListener('click', () => {
    if (tabViewStale) return;
    confirmRentalInvoice(rentalInvoiceState).catch(error);
  });
  $('#rental-invoice-cancel')?.addEventListener('click', () => {
    if (tabViewStale) return;
    cancelRentalInvoice().catch(error);
  });
  $('#rental-invoice-sheet')?.addEventListener('click', (event) => {
    const confirmSite = event.target.closest('[data-rental-invoice-confirm-site]');
    if (confirmSite) {
      if (tabViewStale || confirmSite.disabled) return;
      const siteId = confirmSite.getAttribute('data-rental-invoice-confirm-site') || '';
      confirmRentalInvoice(rentalInvoiceBySite(siteId), siteId).catch(error);
      return;
    }
    const cancelSite = event.target.closest('[data-rental-invoice-cancel-site]');
    if (cancelSite) {
      if (tabViewStale || cancelSite.disabled) return;
      cancelRentalInvoice(cancelSite.getAttribute('data-rental-invoice-cancel-site') || '').catch(error);
    }
  });
  $('#rental-invoice-issuer')?.addEventListener('input', () => renderRentalInvoice());
  document.querySelectorAll('[data-delivery-view]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const next = btn.getAttribute('data-delivery-view') || 'product';
      if (next === deliveryViewMode) return;
      deliveryViewMode = next;
      renderDeliveryView();
    });
  });
  $('#rental-fees-customers-btn')?.addEventListener('click', () => {
    toggleRentalFeeCustomers().catch(error);
  });
  $('#rental-fees-customers-month')?.addEventListener('change', () => {
    rentalFeeCustomersMonth = $('#rental-fees-customers-month').value || currentMonthValue();
    refreshRentalFeeCustomers().catch(error);
  });
  $('#rental-fees-divisor')?.addEventListener('change', () => {
    if (!catalog.canWrite) return;
    saveRentalFees({ action: 'save_divisor', divisor: $('#rental-fees-divisor').value }).catch(error);
  });
  document.addEventListener('click', (e) => {
    const billedBtn = e.target?.closest?.('[data-rental-fee-billed]');
    if (billedBtn) {
      e.preventDefault();
      e.stopPropagation();
      if (!catalog.canWrite) return;
      const customerId = Number(billedBtn.getAttribute('data-rental-fee-billed'));
      const siteAttr = billedBtn.getAttribute('data-rental-fee-billed-site');
      const billed = billedBtn.getAttribute('data-rental-fee-billed-next') === '1';
      const payload = { action: 'save_billed', customer_id: customerId, billed };
      if (siteAttr != null) payload.site_id = siteAttr;
      saveRentalFeeCustomers(payload).catch(error);
      return;
    }
    const customerRow = e.target?.closest?.('[data-rental-fee-customer]');
    if (customerRow && !e.target?.closest?.('select,button,input,label')) {
      const customerId = Number(customerRow.getAttribute('data-rental-fee-customer'));
      if (rentalFeeCustomersOpenIds.has(customerId)) rentalFeeCustomersOpenIds.delete(customerId);
      else rentalFeeCustomersOpenIds.add(customerId);
      renderRentalFeeCustomers();
      return;
    }
    const toggle = e.target?.closest?.('[data-rental-fee-toggle]');
    if (toggle) {
      const key = toggle.getAttribute('data-rental-fee-toggle');
      if (rentalFeesOpenRows.has(key)) rentalFeesOpenRows.delete(key);
      else rentalFeesOpenRows.add(key);
      renderRentalFees();
      return;
    }
    const savePeople = e.target?.closest?.('[data-rental-fee-save]');
    if (savePeople) {
      if (!catalog.canWrite) return;
      const key = savePeople.getAttribute('data-rental-fee-save');
      const detail = Array.from(document.querySelectorAll('[data-rental-fee-detail]'))
        .find((node) => node.getAttribute('data-rental-fee-detail') === key);
      if (!detail) return;
      saveRentalFees({
        action: 'save_people',
        people: rentalFeesCollectRowChanges(detail)
      }).catch(error);
    }
  });
  document.addEventListener('change', (e) => {
    const target = e.target;
    if (!target || !isRentalFeesPage() || !catalog.canWrite) return;
    if (target.matches('[data-rental-contract-fee]')) {
      saveRentalFees({
        action: 'save_contract_fee',
        contract_id: Number(target.getAttribute('data-rental-contract-fee')),
        monthly_fee: target.value === '' ? null : Number(target.value)
      }).catch(error);
    }
  });
  document.addEventListener('change', (e) => {
    const target = e.target;
    if (!target || !isRentalFeesPage() || !catalog.canWrite) return;
    if (!target.matches('[data-rental-fee-closing]')) return;
    const customerId = Number(target.getAttribute('data-rental-fee-closing'));
    const siteId = target.getAttribute('data-rental-fee-closing-site');
    saveRentalFeeCustomers({
      action: 'save_closing_day',
      customer_id: customerId,
      site_id: siteId == null ? '' : siteId,
      closing_day: target.value === '' ? null : Number(target.value)
    }).catch(error);
  });
  $('#wearer-roster-excel')?.addEventListener('click', () => {
    exportWearerRosterExcel().catch(error);
  });
  $('#wearer-roster-fees-excel')?.addEventListener('click', () => {
    exportWearerRosterExcel({ includeFees: true }).catch(error);
  });
  $('#wearer-roster-dialog-close')?.addEventListener('click', () => {
    $('#wearer-roster-dialog')?.close();
  });
  $('#loan-return-confirm-no')?.addEventListener('click', () => closeLoanReturnConfirm());
  $('#uniforms-active')?.addEventListener('click', (event) => {
    const wearerBtn = event.target.closest('[data-wearer-detail]');
    if (wearerBtn) {
      event.preventDefault();
      openDetail(Number(wearerBtn.getAttribute('data-wearer-detail')), 'wearers').catch(error);
      return;
    }
    if (event.target.closest('[data-unit-check], [data-print-unit], button, input, label, a')) return;
    const row = event.target.closest('tr[data-loan-row]');
    if (!row) return;
    selectedUniformLoanId = Number(row.getAttribute('data-loan-row'));
    document.querySelectorAll('#uniforms-active tr[data-loan-row]').forEach((tr) => {
      tr.classList.toggle('is-selected', Number(tr.getAttribute('data-loan-row')) === selectedUniformLoanId);
    });
    syncUniformReturnFlags();
  });
  $('#uniform-flag-unreturned')?.addEventListener('click', () => {
    const loan = (activeLoans || []).find((item) => Number(item.id) === Number(selectedUniformLoanId));
    if (loan && loanStatusKind(loan) === 'in_use') openLoanReturnConfirm(loan);
  });
  $('#uniform-flag-returned')?.addEventListener('click', () => {
    const loan = (activeLoans || []).find((item) => Number(item.id) === Number(selectedUniformLoanId));
    if (loan && loanStatusKind(loan) === 'unreturned') openLoanReturnConfirm(loan);
  });
  $('#loan-return-confirm-yes')?.addEventListener('click', () => {
    applyLoanReturnConfirm().catch(error);
  });
  $('#loan-return-confirm')?.addEventListener('cancel', (e) => {
    e.preventDefault();
    closeLoanReturnConfirm();
  });
  document.addEventListener('click', (e) => {
    const menu = $('#roster-ops-menu');
    if (!menu || menu.hidden) return;
    const target = e.target;
    if (target && typeof target.closest === 'function') {
      if (target.closest('#roster-ops-menu') || target.closest('[data-roster-ops]')) return;
    }
    closeRosterOpsMenu();
  });
  $('#summary-alert-close')?.addEventListener('click', () => closeSummaryAlertDialog());
  $('#summary-alert-dialog')?.addEventListener('click', (e) => {
    const row = e.target.closest?.('tr[data-summary-alert-wearer]');
    if (!row) return;
    closeSummaryAlertDialog();
    openWearerRosterDialog(row.dataset.summaryAlertWearer).catch(error);
  });
  $('#summary-alert-dialog')?.addEventListener('keydown', (e) => {
    if (e.key !== 'Enter' && e.key !== ' ' && e.key !== 'Spacebar') return;
    const row = e.target.closest?.('tr[data-summary-alert-wearer]');
    if (!row || e.target !== row) return;
    e.preventDefault();
    closeSummaryAlertDialog();
    openWearerRosterDialog(row.dataset.summaryAlertWearer).catch(error);
  });
  $('#wearer-roster-detail-close')?.addEventListener('click', () => {
    $('#wearer-roster-detail-dialog')?.close();
  });
  $('#issue-new-dialog-close')?.addEventListener('click', () => closeIssueNewDialog());
  $('#issue-new-dialog')?.addEventListener('close', () => {
    const body = $('#issue-new-body');
    if (body) body.innerHTML = '';
    const box = $('#uniforms-issue');
    if (box) { box.hidden = true; box.innerHTML = ''; }
  });
  $('#wearer-leave-close')?.addEventListener('click', () => closeWearerLeaveDialog());
  $('#wearer-leave-dismiss')?.addEventListener('click', () => closeWearerLeaveDialog());
  $('#wearer-leave-dialog')?.addEventListener('cancel', (e) => {
    e.preventDefault();
    closeWearerLeaveDialog();
  });
  $('#wearer-leave-form')?.addEventListener('submit', (e) => {
    e.preventDefault();
    submitWearerLeave('leave').catch(error);
  });
  $('#wearer-leave-cancel-schedule')?.addEventListener('click', () => {
    submitWearerLeave('cancel').catch(error);
  });
  $('#wearer-transfer-close')?.addEventListener('click', () => closeWearerTransferDialog());
  $('#wearer-transfer-dismiss')?.addEventListener('click', () => closeWearerTransferDialog());
  $('#wearer-transfer-dialog')?.addEventListener('cancel', (e) => {
    e.preventDefault();
    closeWearerTransferDialog();
  });
  $('#wearer-transfer-form')?.addEventListener('submit', (e) => {
    e.preventDefault();
    submitWearerTransfer().catch(error);
  });
  $('#transfer-process-add')?.addEventListener('click', () => {
    transferProcessRows.push(emptyTransferProcessRow());
    renderTransferProcess();
  });
  $('#transfer-process-decide')?.addEventListener('click', () => {
    startTransferProcessDecide().catch(error);
  });
  $('#transfer-process-plan-cancel')?.addEventListener('click', () => {
    api('/api/rental/wearer_transfer_plan', { action: 'cancel' }).then(() => {
      transferProcessRows = [emptyTransferProcessRow()];
      if (transferProcessState) transferProcessState.plan = null;
      renderTransferProcess();
    }).catch(error);
  });
  $('#transfer-process')?.addEventListener('click', (e) => {
    const remove = e.target.closest('[data-transfer-process-remove]');
    if (remove) {
      const index = Number(remove.getAttribute('data-transfer-process-remove'));
      transferProcessRows.splice(index, 1);
      if (!transferProcessRows.length) transferProcessRows = [emptyTransferProcessRow()];
      renderTransferProcess();
      return;
    }
    const pick = e.target.closest('[data-transfer-process-pick]');
    if (pick) {
      const kind = pick.getAttribute('data-transfer-process-pick');
      const index = pick.getAttribute('data-index');
      const pop = document.querySelector('[data-transfer-process-pop="' + kind + '"][data-index="' + index + '"]');
      const wasOpen = !!(pop && !pop.hidden);
      closeTransferProcessPops();
      if (pop && !wasOpen) {
        pop.hidden = false;
        const search = pop.querySelector('[data-transfer-process-search]');
        if (search) search.value = '';
        fillTransferProcessOptions(kind, index, '');
        search?.focus();
      }
      return;
    }
    const option = e.target.closest('[data-transfer-process-option]');
    if (option) {
      const pop = option.closest('[data-transfer-process-pop]');
      applyTransferProcessChoice(
        pop.getAttribute('data-transfer-process-pop'),
        Number(pop.getAttribute('data-index')),
        option.getAttribute('data-transfer-process-option'),
        option.getAttribute('data-name') || option.textContent,
      );
    }
  });
  $('#transfer-process')?.addEventListener('input', (e) => {
    const search = e.target.closest('[data-transfer-process-search]');
    if (!search) return;
    const pop = search.closest('[data-transfer-process-pop]');
    fillTransferProcessOptions(
      pop.getAttribute('data-transfer-process-pop'),
      pop.getAttribute('data-index'),
      search.value,
    );
  });
  document.addEventListener('click', (e) => {
    const openPop = document.querySelector('[data-transfer-process-pop]:not([hidden])');
    if (!openPop) return;
    if (e.target.closest('[data-transfer-process-pop]') || e.target.closest('[data-transfer-process-pick]')) return;
    closeTransferProcessPops();
  });
  document.addEventListener('keydown', (e) => {
    if (e.key !== 'Escape') return;
    const openPop = document.querySelector('[data-transfer-process-pop]:not([hidden])');
    if (openPop) closeTransferProcessPops();
  });
  $('#transfer-process-contract-close')?.addEventListener('click', () => {
    $('#transfer-process-contract-dialog')?.close();
  });
  $('#transfer-process-contract-yes')?.addEventListener('click', () => {
    const row = transferProcessPending[transferProcessContractIndex];
    const wearer = row ? transferProcessWearer(row.wearer_id) : null;
    finishTransferProcessContract(
      'carry',
      wearer ? (wearer.contract_ids || []) : [],
      wearer ? (wearer.contracts || []).map((item) => item.name).join('、') : '引き継ぐ',
    );
  });
  $('#transfer-process-contract-no')?.addEventListener('click', () => {
    const carry = $('#transfer-process-contract-carry');
    const pick = $('#transfer-process-contract-pick');
    if (carry) carry.hidden = true;
    if (pick) pick.hidden = false;
    renderTransferProcessContractOptions();
  });
  $('#transfer-process-contract-new')?.addEventListener('click', () => {
    saveTransferProcessPlan().then(() => {
      goCustomerContracts(transferProcessContractUrl());
    }).catch(error);
  });
  $('#transfer-process-contract-pick')?.addEventListener('click', (e) => {
    if (e.target.id !== 'transfer-process-contract-pick' && !e.target.closest('#transfer-process-contract-options')) return;
  });
  $('#transfer-process-contract-use')?.addEventListener('click', () => {
    const ids = [...document.querySelectorAll('[data-transfer-process-contract]:checked')].map((el) => Number(el.getAttribute('data-transfer-process-contract')));
    if (!ids.length) {
      const lead = $('#transfer-process-contract-lead');
      if (lead) lead.textContent = '契約を選んでください。';
      return;
    }
    const names = (transferProcessState?.contracts || []).filter((item) => ids.includes(Number(item.id))).map((item) => item.name).join('、');
    finishTransferProcessContract('select', ids, names);
  });
  $('#transfer-process-confirm-close')?.addEventListener('click', () => {
    $('#transfer-process-confirm-dialog')?.close();
  });
  $('#transfer-process-confirm-back')?.addEventListener('click', () => {
    $('#transfer-process-confirm-dialog')?.close();
  });
  $('#transfer-process-confirm-run')?.addEventListener('click', () => {
    runTransferProcess().catch(error);
  });
  $('#barcode-transfer-lookup-form')?.addEventListener('submit', (e) => {
    e.preventDefault();
    lookupBarcodeTransfer().catch(error);
  });
  $('#barcode-transfer-open')?.addEventListener('click', () => {
    openBarcodeTransferBatchDialog().catch(error);
  });
  $('#barcode-transfer-rows')?.addEventListener('click', (e) => {
    const btn = e.target.closest('[data-barcode-transfer-remove]');
    if (!btn) return;
    removeBarcodeTransferQueueItem(btn.dataset.barcodeTransferRemove);
  });
  $('#barcode-transfer-wearer-btn')?.addEventListener('click', () => {
    openBarcodeTransferWearerPop().catch(error);
  });
  $('#barcode-transfer-wearer-search')?.addEventListener('input', (e) => {
    fillBarcodeTransferWearerOptions(e.target.value);
  });
  $('#barcode-transfer-wearer-site')?.addEventListener('change', (e) => {
    barcodeTransferWearerSiteId = String(e.target.value || '');
    barcodeTransferWearerDepartment = '';
    fillBarcodeTransferWearerDepartmentOptions();
    fillBarcodeTransferWearerOptions($('#barcode-transfer-wearer-search')?.value || '');
  });
  $('#barcode-transfer-wearer-department')?.addEventListener('change', (e) => {
    barcodeTransferWearerDepartment = String(e.target.value || '');
    fillBarcodeTransferWearerOptions($('#barcode-transfer-wearer-search')?.value || '');
  });
  $('#barcode-transfer-wearer-options')?.addEventListener('click', (e) => {
    const opt = e.target.closest('[data-barcode-transfer-wearer]');
    if (!opt) return;
    const wearer = barcodeTransferWearers.find((row) => String(row.id) === String(opt.getAttribute('data-barcode-transfer-wearer')));
    closeBarcodeTransferWearerPop();
    if (wearer) openBarcodeTransferWearerPopup(wearer).catch(error);
  });
  $('#barcode-transfer-wearer-all')?.addEventListener('change', (e) => {
    const checked = !!e.target.checked;
    document.querySelectorAll('#barcode-transfer-wearer-rows [data-barcode-transfer-wearer-check]:not(:disabled)').forEach((box) => {
      box.checked = checked;
    });
  });
  $('#barcode-transfer-wearer-rows')?.addEventListener('change', (e) => {
    if (!e.target.closest('[data-barcode-transfer-wearer-check]')) return;
    syncBarcodeTransferWearerAllBox();
  });
  $('#barcode-transfer-wearer-close')?.addEventListener('click', () => closeBarcodeTransferWearerDialog());
  $('#barcode-transfer-wearer-dismiss')?.addEventListener('click', () => closeBarcodeTransferWearerDialog());
  $('#barcode-transfer-wearer-dialog')?.addEventListener('cancel', (e) => {
    e.preventDefault();
    closeBarcodeTransferWearerDialog();
  });
  $('#barcode-transfer-wearer-confirm')?.addEventListener('click', () => {
    confirmBarcodeTransferWearerPopup().catch(error);
  });
  document.addEventListener('click', (e) => {
    const pop = $('#barcode-transfer-wearer-pop');
    if (!pop || pop.hidden) return;
    if (e.target.closest('#barcode-transfer-wearer-wrap')) return;
    closeBarcodeTransferWearerPop();
  });
  document.addEventListener('keydown', (e) => {
    if (e.key !== 'Escape') return;
    const pop = $('#barcode-transfer-wearer-pop');
    if (pop && !pop.hidden) closeBarcodeTransferWearerPop();
  });
  $('#unit-transfer-close')?.addEventListener('click', () => closeUnitTransferDialog());
  $('#unit-transfer-dismiss')?.addEventListener('click', () => closeUnitTransferDialog());
  $('#unit-transfer-dialog')?.addEventListener('cancel', (e) => {
    e.preventDefault();
    closeUnitTransferDialog();
  });
  $('#unit-transfer-site')?.addEventListener('change', () => {
    loadUnitTransferWearers($('#unit-transfer-site')?.value || '').catch(error);
  });
  $('#unit-transfer-form')?.addEventListener('submit', (e) => {
    e.preventDefault();
    submitUnitTransfer().catch(error);
  });
  $('#search').oninput = (e) => {
    if (e.isComposing) return;
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => { page = 1; refresh(); }, 250);
  };
  $('#search').addEventListener('compositionend', () => { page = 1; refresh(); });
  $('#status').onchange = () => { page = 1; refresh(); };
  $('#prev').onclick = () => { if (page > 1) { page--; refresh(); } };
  $('#next').onclick = () => { if (page * 50 < total) { page++; refresh(); } };
  $('#print-labels')?.addEventListener('click', () => {
    const picked = selectedUnitsFromChecks();
    if (!picked.length) {
      alert('印刷する個体を選んでください。');
      return;
    }
    printUnitLabels(picked);
  });
  $('#units-batch-transfer')?.addEventListener('click', () => {
    openCheckedUnitTransferBatchDialog().catch(error);
  });
  $('#units-batch-return')?.addEventListener('click', () => {
    startCheckedUnitReturn();
  });
  $('#register-unassigned')?.addEventListener('click', () => openEditor('unit'));
  $('#unassigned-search')?.addEventListener('input', (e) => {
    if (e.isComposing) return;
    clearTimeout(unassignedTimer);
    unassignedTimer = setTimeout(() => { if (tab === 'uniforms') refresh(); }, 250);
  });
  $('#unassigned-search')?.addEventListener('compositionend', () => { if (tab === 'uniforms') refresh(); });

  const checkDrag = {
    active: false,
    moved: false,
    suppressClick: false,
    targetChecked: false,
    startRow: null,
    lastRow: null,
    list: null,
    scroller: null,
    clientX: 0,
    clientY: 0,
    raf: 0,
  };

  function checkDragListFor(box) {
    if (!box) return null;
    if (box.matches('[data-roster-wearer-check]') && box.closest('#wearers-roster-rows')) {
      return { root: $('#wearers-roster-rows'), selector: '[data-roster-wearer-check]' };
    }
    if (box.matches('[data-roster-loan-check]') && box.closest('#wearer-roster-dialog-loans')) {
      return { root: $('#wearer-roster-dialog-loans'), selector: '[data-roster-loan-check]' };
    }
    if (box.matches('[data-unit-check]') && box.closest('#uniforms-active')) {
      return { root: $('#uniforms-active'), selector: '[data-unit-check]' };
    }
    return null;
  }

  function checkDragTargetFromEvent(e) {
    const cell = e.target && e.target.closest ? e.target.closest('td.check-cell') : null;
    if (!cell) return null;
    const box = cell.querySelector('input[type="checkbox"]');
    if (!box || box.disabled) return null;
    const list = checkDragListFor(box);
    if (!list || !list.root) return null;
    const row = cell.closest('tr');
    if (!row || !list.root.contains(row)) return null;
    return { cell, box, row, list };
  }

  function checkDragRows(list) {
    if (!list || !list.root) return [];
    return [...list.root.querySelectorAll('tr')].filter((tr) => tr.querySelector(list.selector));
  }

  function setCheckDragBox(box, checked) {
    if (!box || box.disabled || box.checked === checked) return;
    box.checked = checked;
    box.dispatchEvent(new Event('change', { bubbles: true }));
  }

  function applyCheckDragRange(fromRow, toRow) {
    const rows = checkDragRows(checkDrag.list);
    const a = rows.indexOf(fromRow);
    const b = rows.indexOf(toRow);
    if (a < 0 || b < 0) return;
    const start = Math.min(a, b);
    const end = Math.max(a, b);
    for (let i = start; i <= end; i += 1) {
      setCheckDragBox(rows[i].querySelector(checkDrag.list.selector), checkDrag.targetChecked);
    }
  }

  function checkDragVisit(row) {
    if (!checkDrag.active || !row) return;
    if (!checkDrag.moved && row === checkDrag.startRow) return;
    if (!checkDrag.moved) {
      checkDrag.moved = true;
      applyCheckDragRange(checkDrag.startRow, row);
      checkDrag.lastRow = row;
      return;
    }
    applyCheckDragRange(checkDrag.lastRow || checkDrag.startRow, row);
    checkDrag.lastRow = row;
  }

  function checkDragRowFromNode(node) {
    if (!checkDrag.list || !checkDrag.list.root || !node || !node.closest) return null;
    const row = node.closest('tr');
    if (!row || !checkDrag.list.root.contains(row)) return null;
    if (!row.querySelector(checkDrag.list.selector)) return null;
    return row;
  }

  function checkDragRowFromEvent(e) {
    let fromPoint = null;
    if (typeof document.elementFromPoint === 'function' && (e.clientX || e.clientY)) {
      fromPoint = document.elementFromPoint(e.clientX, e.clientY);
    }
    return checkDragRowFromNode(fromPoint) || checkDragRowFromNode(e.target);
  }

  function checkDragScrollParent(node) {
    let current = node;
    while (current && current !== document.body && current !== document.documentElement) {
      const style = window.getComputedStyle(current);
      const overflowY = style && style.overflowY;
      if ((overflowY === 'auto' || overflowY === 'scroll' || overflowY === 'overlay')
        && current.scrollHeight > current.clientHeight + 1) {
        return current;
      }
      current = current.parentElement;
    }
    return document.scrollingElement || document.documentElement;
  }

  function scheduleCheckDragFrame(fn) {
    if (typeof window.requestAnimationFrame === 'function') return window.requestAnimationFrame(fn);
    return window.setTimeout(fn, 16);
  }

  function cancelCheckDragFrame(id) {
    if (!id) return;
    if (typeof window.cancelAnimationFrame === 'function') window.cancelAnimationFrame(id);
    else window.clearTimeout(id);
  }

  function stopCheckDragScroll() {
    if (checkDrag.raf) {
      cancelCheckDragFrame(checkDrag.raf);
      checkDrag.raf = 0;
    }
  }

  function checkDragScrollDelta(scroller) {
    if (!scroller || typeof scroller.getBoundingClientRect !== 'function') return 0;
    const rect = scroller.getBoundingClientRect();
    if (!rect || rect.height <= 0) return 0;
    const edge = 28;
    if (checkDrag.clientY <= rect.top + edge) {
      return -Math.max(8, Math.round((rect.top + edge - checkDrag.clientY) * 0.55));
    }
    if (checkDrag.clientY >= rect.bottom - edge) {
      return Math.max(8, Math.round((checkDrag.clientY - (rect.bottom - edge)) * 0.55));
    }
    return 0;
  }

  function checkDragButtonHeld(e) {
    if (!e || typeof e.buttons !== 'number') return true;
    return (e.buttons & 1) === 1;
  }

  function continueCheckDrag(e) {
    if (!checkDrag.active) return false;
    if (checkDragButtonHeld(e)) return true;
    endCheckDrag();
    return false;
  }

  function tickCheckDragScroll() {
    checkDrag.raf = 0;
    if (!checkDrag.active || !checkDrag.scroller) return;
    const scroller = checkDrag.scroller;
    const dy = checkDragScrollDelta(scroller);
    if (!dy) return;
    scroller.scrollTop += dy;
    const row = checkDragRowFromEvent({
      target: document.elementFromPoint ? document.elementFromPoint(checkDrag.clientX, checkDrag.clientY) : null,
      clientX: checkDrag.clientX,
      clientY: checkDrag.clientY,
    });
    if (row) checkDragVisit(row);
    checkDrag.raf = scheduleCheckDragFrame(tickCheckDragScroll);
  }

  function maybeStartCheckDragScroll() {
    if (!checkDrag.active || !checkDrag.scroller || checkDrag.raf) return;
    if (!checkDragScrollDelta(checkDrag.scroller)) return;
    checkDrag.raf = scheduleCheckDragFrame(tickCheckDragScroll);
  }

  function endCheckDrag() {
    if (!checkDrag.active) return;
    const moved = checkDrag.moved;
    checkDrag.active = false;
    checkDrag.moved = false;
    checkDrag.startRow = null;
    checkDrag.lastRow = null;
    checkDrag.list = null;
    checkDrag.scroller = null;
    stopCheckDragScroll();
    document.body.classList.remove('check-drag-selecting');
    if (moved) {
      checkDrag.suppressClick = true;
      setTimeout(() => { checkDrag.suppressClick = false; }, 0);
    }
  }

  document.addEventListener('mousedown', (e) => {
    if (e.button !== 0) return;
    const hit = checkDragTargetFromEvent(e);
    if (!hit) return;
    checkDrag.active = true;
    checkDrag.moved = false;
    checkDrag.suppressClick = false;
    checkDrag.targetChecked = !hit.box.checked;
    checkDrag.startRow = hit.row;
    checkDrag.lastRow = hit.row;
    checkDrag.list = hit.list;
    checkDrag.scroller = checkDragScrollParent(hit.list.root);
    checkDrag.clientX = e.clientX;
    checkDrag.clientY = e.clientY;
    document.body.classList.add('check-drag-selecting');
  });
  document.addEventListener('mousemove', (e) => {
    if (!continueCheckDrag(e)) return;
    e.preventDefault();
    checkDrag.clientX = e.clientX;
    checkDrag.clientY = e.clientY;
    const row = checkDragRowFromEvent(e);
    if (row) checkDragVisit(row);
    maybeStartCheckDragScroll();
  });
  document.addEventListener('mouseover', (e) => {
    if (!continueCheckDrag(e)) return;
    checkDrag.clientX = e.clientX;
    checkDrag.clientY = e.clientY;
    const row = checkDragRowFromEvent(e);
    if (row) checkDragVisit(row);
  });
  document.addEventListener('mouseup', () => { endCheckDrag(); });
  window.addEventListener('mouseup', () => { endCheckDrag(); });
  window.addEventListener('blur', () => { endCheckDrag(); });
  document.addEventListener('selectstart', (e) => {
    if (checkDrag.active) e.preventDefault();
  });
  document.addEventListener('click', (e) => {
    if (!checkDrag.suppressClick) return;
    checkDrag.suppressClick = false;
    e.preventDefault();
    e.stopPropagation();
  }, true);

  document.addEventListener('change', (e) => {
    if (e.target && e.target.matches && e.target.matches('[data-unit-check]')) syncUnitsPrintBar();
    if (e.target && e.target.matches && e.target.matches('[data-roster-wearer-check]')) syncWearerRosterBatchBar();
    if (e.target && e.target.matches && e.target.matches('[data-roster-loan-check]')) syncWearerRosterDialogBatchBar();
  });
  window.addEventListener('beforeunload', (e) => {
    if (dirty) {
      e.preventDefault();
      e.returnValue = '';
    }
  });

  function notice(msg) {
    const el = $('#notice');
    if (!el) return;
    el.hidden = false;
    el.textContent = msg;
    clearTimeout(notice._t);
    notice._t = setTimeout(() => { el.hidden = true; }, 4000);
  }

  function readLegacyFile(file) {
    return new Promise((ok, ng) => {
      const fr = new FileReader();
      fr.onload = () => ok(String(fr.result).split(',', 2)[1] || '');
      fr.onerror = () => ng(Error('ファイルを読み取れませんでした。'));
      fr.readAsDataURL(file);
    });
  }

  function compactKey(value) {
    return String(value || '').normalize('NFKC').toLocaleLowerCase().replace(/\s+/g, '');
  }

  function legacySourceLabel(source) {
    return ({
      auto_code: '自動（営業所コード）',
      auto_code_fuzzy: '自動（コードほぼ一致）',
      auto_name: '自動（店名）',
      auto_name_fuzzy: '自動（名前ほぼ一致）',
      memory: '前回の対応',
      manual: '手で選択',
      create_site: '新規拠点',
      create_company: '新規会社・拠点',
      ambiguous: '候補複数',
      none: '一致なし',
      no_master: '顧客マスタに無い',
      no_name: '店名なし',
      conflict: '顧客名が食い違い'
    })[source] || '取り込まない';
  }

  function legacyDepartmentLine(row) {
    const names = [];
    const seen = new Set();
    let origin = '';
    (row.departments || []).forEach((item) => {
      const name = String(item?.name || '').trim();
      if (!name || seen.has(name)) return;
      seen.add(name);
      names.push(name);
      if (!origin && item.source) origin = item.source;
    });
    if (!names.length) return '部署なし';
    return '部署：' + names.join('、') + (origin ? '（' + origin + '）' : '');
  }

  function legacyDepartmentNames(root) {
    if (!root) return [];
    return [...root.querySelectorAll('input[data-dept-name]')].map((input) => {
      const choice = input.closest('.legacy-dept-choice');
      const mode = choice?.querySelector('[data-dept-mode]')?.value || 'create';
      const picked = mode === 'existing' ? (choice.querySelector('[data-dept-existing]')?.value || '') : (input.value || '');
      return {
        site_id: input.getAttribute('data-site') || '',
        old_code: input.getAttribute('data-old-code') || '',
        original: input.getAttribute('data-original') || '',
        name: picked,
      };
    });
  }

  function legacyDepartmentInput(siteId, dep) {
    return `<input data-dept-name data-site="${esc(siteId)}" data-old-code="${esc(dep.old_code || '')}" data-original="${esc(dep.original || '')}" value="${esc(dep.name || '')}" maxlength="80" aria-label="部署名">`;
  }

  function legacySiteLabel(customerId, siteId, mapped) {
    if (mapped?.create === 'company') {
      return '新規会社・拠点：' + (mapped.company_name || '') + ' / ' + (mapped.site_name || '');
    }
    if (mapped?.create === 'site') {
      const company = (legacyPreview?.customers || catalog.customers || []).find((x) => x.id === mapped.customer_id);
      return '新規拠点：' + (company?.name || mapped.company_name || '') + ' / ' + (mapped.site_name || '');
    }
    if (customerId == null || !siteId) return '取り込まない';
    const company = (legacyPreview?.customers || catalog.customers || []).find((x) => x.id === customerId);
    const site = (legacyPreview?.sites || []).find((x) => x.id === siteId && x.customer_id === customerId)
      || (catalog.sites || []).find((x) => x.id === siteId && x.customer_id === customerId);
    if (!company || !site) return '取り込まない';
    return company.name + ' / ' + site.name;
  }

  function legacyCreateRow() {
    return (legacyPreview?.old_customers || []).find((item) => item.old_code === legacyMapTarget) || null;
  }

  function syncLegacyCreateKind() {
    const companyMode = $('#legacy-create-kind')?.value === 'company';
    const pick = $('#legacy-create-company-pick');
    const named = $('#legacy-create-company-name');
    if (pick) pick.hidden = companyMode;
    if (named) named.hidden = !companyMode;
  }

  function openLegacyCustomerPick(oldCode) {
    legacyMapTarget = oldCode;
    const box = $('#legacy-customer-pick');
    const search = $('#legacy-customer-pick-search');
    if (search) search.value = '';
    const row = legacyCreateRow();
    const current = legacyPreview?.site_map?.[oldCode];
    const master = row?.master_name || '';
    const store = row?.store_name || master;
    const company = $('#legacy-create-company');
    if (company) {
      const companies = legacyPreview?.customers || catalog.customers || [];
      company.innerHTML = companies.map((item) => `<option value="${item.id}">${esc(item.name || '')}</option>`).join('');
    }
    const creating = current?.create === 'site' || current?.create === 'company';
    const kind = $('#legacy-create-kind');
    if (kind) kind.value = current?.create === 'company' ? 'company' : 'site';
    if (company && current?.create === 'site' && current.customer_id != null) company.value = String(current.customer_id);
    const companyName = $('#legacy-create-company-input');
    if (companyName) companyName.value = current?.create === 'company' ? (current.company_name || master) : master;
    const siteName = $('#legacy-create-site-name');
    if (siteName) {
      if (creating) siteName.value = current.site_name || '';
      else siteName.value = (kind?.value === 'company' ? master : (store || master));
    }
    const office = $('#legacy-create-office-code');
    if (office) office.value = creating ? (current.office_code || oldCode) : oldCode;
    syncLegacyCreateKind();
    renderLegacyCustomerPickList();
    if (box && !box.open) box.showModal();
  }

  function renderLegacyCustomerPickList() {
    const host = $('#legacy-customer-pick-list');
    if (!host) return;
    const q = normalize($('#legacy-customer-pick-search')?.value || '');
    const sites = legacyPreview?.sites || [];
    const companies = new Map((legacyPreview?.customers || catalog.customers || []).map((c) => [c.id, c]));
    const rows = sites.filter((s) => {
      const company = companies.get(s.customer_id);
      if (!q) return true;
      return normalize(s.name).includes(q)
        || normalize(company?.name || '').includes(q)
        || normalize(company?.customerCode || '').includes(q)
        || normalize(s.office_code || '').includes(q);
    });
    const buttons = [
      `<button type="button" data-legacy-map="">取り込まない</button>`,
      ...rows.map((s) => {
        const company = companies.get(s.customer_id);
        return `<button type="button" data-legacy-cid="${s.customer_id}" data-legacy-sid="${esc(s.id)}">${esc(company?.name || '')}<small>${esc(s.name)}</small></button>`;
      })
    ];
    host.innerHTML = buttons.join('') || '<p class="muted">候補の拠点がありません。</p>';
  }

  function legacyErrorCustomer(e) {
    const code = String(e?.old_customer_code || '').trim();
    const customer = String(e?.customer_name || '').trim();
    if (code && customer) return code + '・' + customer;
    return code || customer;
  }

  function legacyKidPlace(row) {
    const company = row?.customer_name || '';
    const site = row?.site_name || '';
    if (company && site) return company + ' / ' + site;
    return company || site;
  }

  function legacyKidPerson(row) {
    const before = row?.existing_name || '';
    const after = row?.new_name || '';
    if (before && after && before !== after) return before + ' → ' + after;
    return after || before;
  }

  function legacyKidChangeText(row) {
    const changes = Array.isArray(row?.changes) ? row.changes : [];
    if (!row?.changed || !changes.length) return esc('変更なし');
    return changes.map((item) => (
      esc(item?.field || '') + ': ' + esc(item?.before ?? '') + ' → ' + esc(item?.after ?? '')
    )).join('、');
  }

  function legacyKidActionCell(row) {
    if (!row?.changed) return esc('変更なし（飛ばす）');
    const action = row.action === 'update' ? 'update' : 'skip';
    return `<select data-legacy-kid-action data-kid="${esc(row.kid || '')}" aria-label="${esc('対応')}">`
      + `<option value="skip"${action === 'skip' ? ' selected' : ''}>${esc('飛ばす')}</option>`
      + `<option value="update"${action === 'update' ? ' selected' : ''}>${esc('更新する')}</option>`
      + '</select>';
  }

  function legacyImportSummaryText(n) {
    return `総行 ${n.rows || 0} ／ 取込 新規 ${n.import_new || 0}・更新 ${n.import_update || 0} ／ 削除フラグ ${n.deleted || 0} ／ 既存KIDスキップ ${n.skip_existing_kid || 0} ／ 未割当 ${n.skip_unmapped_customer || 0} ／ エラー ${n.errors || 0}`;
  }

  function currentLegacyKidActions() {
    const actions = {};
    const selects = document.querySelectorAll('#legacy-import-result select[data-legacy-kid-action]');
    if (selects.length) {
      selects.forEach((sel) => {
        const kid = sel.getAttribute('data-kid') || '';
        if (!kid) return;
        actions[kid] = sel.value === 'update' ? 'update' : 'skip';
      });
      return actions;
    }
    (legacyPreview?.existing_kid_rows || []).forEach((row) => {
      if (!row?.changed || !row.kid) return;
      actions[row.kid] = row.action === 'update' ? 'update' : 'skip';
    });
    return actions;
  }

  function syncLegacyKidCounts() {
    if (!legacyPreview) return;
    const rows = Array.isArray(legacyPreview.existing_kid_rows) ? legacyPreview.existing_kid_rows : [];
    const selected = {};
    document.querySelectorAll('#legacy-import-result select[data-legacy-kid-action]').forEach((sel) => {
      const kid = sel.getAttribute('data-kid') || '';
      if (kid) selected[kid] = sel.value === 'update' ? 'update' : 'skip';
    });
    let updates = 0;
    rows.forEach((row) => {
      if (!row?.changed) return;
      const action = Object.prototype.hasOwnProperty.call(selected, row.kid)
        ? selected[row.kid]
        : (row.action === 'update' ? 'update' : 'skip');
      row.action = action;
      if (action === 'update') updates += 1;
    });
    const summary = legacyPreview.existing_kid_summary || {};
    const total = Number(summary.total);
    const matched = Number.isFinite(total) ? total : rows.length;
    if (!legacyPreview.counts) legacyPreview.counts = {};
    legacyPreview.counts.import_update = updates;
    legacyPreview.counts.skip_existing_kid = Math.max(0, matched - updates);
  }

  function paintLegacyImportCounts() {
    const n = legacyPreview?.counts || {};
    document.querySelectorAll('#legacy-import-result .legacy-import-summary').forEach((line) => {
      if (!line.textContent.includes('既存KIDスキップ')) return;
      line.textContent = legacyImportSummaryText(n);
    });
    const apply = $('#legacy-import-apply');
    if (apply) {
      const total = (n.import_new || 0) + (n.import_update || 0);
      apply.disabled = total <= 0 || !!legacyBusy;
    }
  }

  function setLegacyKidActions(action) {
    document.querySelectorAll('#legacy-import-result select[data-legacy-kid-action]').forEach((sel) => {
      sel.value = action === 'update' ? 'update' : 'skip';
    });
    syncLegacyKidCounts();
    paintLegacyImportCounts();
  }

  function renderLegacyPreview() {
    const out = $('#legacy-import-result');
    if (!out) return;
    if (!legacyPreview) {
      out.innerHTML = '';
      return;
    }
    const p = legacyPreview;
    const n = p.counts || {};
    const mapRows = (p.old_customers || []).map((row) => {
      const mapped = p.site_map?.[row.old_code] || {};
      const similar = (row.similar || []).slice(0, 3).join('、');
      const deptLabel = legacyDepartmentLine(row);
      return `<div class="legacy-import-map-row">
        <div><strong>${esc(row.old_code)}</strong><small>${esc(row.master_name || '')}・${row.count}行・${esc(legacySourceLabel(row.source))}${similar ? '（参考: ' + esc(similar) + '）' : ''}</small></div>
        <div>${esc(legacySiteLabel(mapped.customer_id, mapped.site_id, mapped))}<small class="legacy-dept-label">${esc(deptLabel)}</small></div>
        <button type="button" data-legacy-map-open="${esc(row.old_code)}">選ぶ</button>
      </div>`;
    }).join('');
    const unknown = (p.unknown_service_types || []).map((x) => `${esc(x.value)}（${x.count}）`).join('、') || 'なし';
    const notes = p.notes_split || {};
    const errors = Array.isArray(p.errors) ? p.errors : [];
    const errOverflow = p.error_overflow || Math.max(0, (n.errors || 0) - errors.length);
    const summaryRows = (Array.isArray(p.error_summary) ? p.error_summary.slice() : [])
      .sort((a, b) => (Number(b && b.count) || 0) - (Number(a && a.count) || 0));
    const summaryHtml = summaryRows.length
      ? `<p class="muted">理由ごとの内訳</p><div class="legacy-import-scroll"><table class="legacy-import-table"><thead><tr><th>理由</th><th>件数</th></tr></thead><tbody>${
        summaryRows.map((s) => `<tr><td>${esc(s.reason || '')}</td><td>${esc(s.count)}</td></tr>`).join('')
      }</tbody></table></div>`
      : '';
    const errTable = errors.length
      ? `<div class="legacy-import-scroll"><table class="legacy-import-table"><thead><tr><th>行</th><th>顧客（旧顧客コード・顧客名）</th><th>個人名</th><th>KID</th><th>理由</th><th>原因の値</th></tr></thead><tbody>${
        errors.map((e) => `<tr><td>${esc((e.row ?? '') + '行目')}</td><td>${esc(legacyErrorCustomer(e))}</td><td>${esc(e.name || '')}</td><td>${esc(e.kid || '')}</td><td>${esc(e.reason || '')}</td><td>${esc(e.detail || '')}</td></tr>`).join('')
      }</tbody></table></div>${errOverflow ? `<p class="muted">ほかに${errOverflow}件（総数 ${n.errors || 0}）</p>` : ''}`
      : '<p class="muted">ありません。</p>';
    const codeRows = (p.employee_codes || []).map((e) => [e.row + '行目', e.employee_code || '（なし）']);
    const codeOverflow = p.employee_code_overflow || 0;
    const codeTable = codeRows.length
      ? `<div class="legacy-import-scroll"><table class="legacy-import-table"><thead><tr><th>行</th><th>管理番号</th></tr></thead><tbody>${
        codeRows.map((r) => `<tr><td>${esc(r[0])}</td><td>${esc(r[1])}</td></tr>`).join('')
      }</tbody></table></div>${codeOverflow ? `<p class="muted">ほかに${codeOverflow}件</p>` : ''}`
      : '<p class="muted">ありません。</p>';
    const kidRows = Array.isArray(p.existing_kid_rows) ? p.existing_kid_rows : [];
    const kidSummary = p.existing_kid_summary || {};
    const kidTotal = kidSummary.total || 0;
    const kidChanged = kidSummary.changed || 0;
    const kidSame = kidSummary.same || 0;
    const kidOverflow = p.existing_kid_overflow || 0;
    const kidOpen = kidChanged > 0;
    const kidTools = kidChanged > 0
      ? `<div class="legacy-import-actions"><button type="button" id="legacy-kid-update-all">${esc('変更ありをすべて更新')}</button><button type="button" id="legacy-kid-skip-all">${esc('すべて飛ばす')}</button></div>`
      : '';
    const kidTable = kidRows.length
      ? `${kidTools}<div class="legacy-import-scroll"><table class="legacy-import-table"><thead><tr><th>行</th><th>KID</th><th>会社／拠点</th><th>個人名</th><th>差分</th><th>変更内容</th><th>${esc('対応')}</th></tr></thead><tbody>${
        kidRows.map((row) => `<tr class="${row.changed ? 'legacy-kid-changed-row' : ''}"><td>${esc((row.row ?? '') + '行目')}</td><td>${esc(row.kid || '')}</td><td>${esc(legacyKidPlace(row))}</td><td>${esc(legacyKidPerson(row))}</td><td>${esc(row.changed ? '変更あり' : '変更なし')}</td><td>${legacyKidChangeText(row)}</td><td>${legacyKidActionCell(row)}</td></tr>`).join('')
      }</tbody></table></div>${kidOverflow ? `<p class="muted">ほかに${esc(kidOverflow)}件（総数 ${esc(kidTotal)}）</p>` : ''}`
      : '<p class="muted">ありません。</p>';
    const canApply = (n.import_new + n.import_update) > 0 && !legacyBusy;
    out.innerHTML = `
      <p class="legacy-import-summary">${legacyImportSummaryText(n)}</p>
      ${legacyCreateSummary(p)}
      <p class="muted">振り分け（コード数／着用者）: 自動 ${n.assign_auto_codes || 0}/${n.assign_auto_wearers || 0}・候補複数 ${n.assign_ambiguous_codes || 0}/${n.assign_ambiguous_wearers || 0}・一致なし ${n.assign_none_codes || 0}/${n.assign_none_wearers || 0}・手選択 ${n.assign_manual_codes || 0}/${n.assign_manual_wearers || 0} ／ 顧客マスタ削除行 ${n.customer_master_deleted || 0}</p>
      <h3>旧顧客コードの行き先</h3>
      <div class="legacy-import-map">${mapRows || '<p class="muted">ありません。</p>'}</div>
      ${legacyDepartmentGroups(p)}
      <p class="muted">不明な契約区分: ${unknown}</p>
      <p class="muted">特記の振り分け: 社員番号 ${notes.staff_code || 0}・バーコード色 ${notes.barcode_color || 0}・ネーム色 ${notes.name_color || 0}・特記残 ${notes.notes || 0}</p>
      <p class="muted">管理番号なし ${n.employee_code_empty || 0}</p>
      <details><summary>取り出す管理番号（${(n.import_new || 0) + (n.import_update || 0)}）</summary>${codeTable}</details>
      <details${(errors.length || summaryRows.length) ? ' open' : ''}><summary>エラー行（${n.errors || 0}）</summary>${summaryHtml}${errTable}</details>
      <details class="legacy-kid-match${kidOpen ? ' legacy-kid-changed' : ''}"${kidOpen ? ' open' : ''}><summary>既存のKIDと一致した行（${esc(kidTotal)}件：変更あり ${esc(kidChanged)}件・変更なし ${esc(kidSame)}件）</summary>${kidTable}</details>
      <div class="legacy-import-actions">
        <button type="button" class="primary" id="legacy-import-apply" ${canApply ? '' : 'disabled'}>この内容で取り込む</button>
        <button type="button" id="legacy-import-refresh">プレビューを更新</button>
        <button type="button" id="legacy-import-clear">やめる</button>
      </div>`;
    out.querySelectorAll('[data-legacy-map-open]').forEach((btn) => {
      btn.addEventListener('click', () => openLegacyCustomerPick(btn.getAttribute('data-legacy-map-open')));
    });
    $('#legacy-import-apply')?.addEventListener('click', runLegacyApply);
    $('#legacy-kid-update-all')?.addEventListener('click', () => setLegacyKidActions('update'));
    $('#legacy-kid-skip-all')?.addEventListener('click', () => setLegacyKidActions('skip'));
    out.querySelectorAll('select[data-legacy-kid-action]').forEach((sel) => {
      sel.addEventListener('change', () => {
        syncLegacyKidCounts();
        paintLegacyImportCounts();
      });
    });
    out.querySelectorAll('[data-dept-mode]').forEach((sel) => {
      sel.addEventListener('change', () => {
        const choice = sel.closest('.legacy-dept-choice');
        const createBox = choice?.querySelector('[data-dept-create]');
        const existing = choice?.querySelector('[data-dept-existing]');
        const useExisting = sel.value === 'existing';
        if (createBox) createBox.hidden = useExisting;
        if (existing) existing.hidden = !useExisting;
      });
    });
    $('#legacy-import-refresh')?.addEventListener('click', () => runLegacyPreview(true));
    $('#legacy-import-clear')?.addEventListener('click', () => {
      legacyPreview = null;
      legacyFile = null;
      legacyRaw = '';
      legacyCustomerFile = null;
      legacyCustomerRaw = '';
      const input = $('#legacy-import-file');
      if (input) input.value = '';
      const cust = $('#legacy-customer-file');
      if (cust) cust.value = '';
      renderLegacyPreview();
    });
  }

  function legacyCreateSummary(plan) {
    const created = plan?.creates || {};
    const companies = created.companies || 0;
    const sites = created.sites || 0;
    const departments = created.departments || 0;
    if (!companies && !sites && !departments) return '';
    return `<p class="legacy-import-summary">新規作成予定：会社 ${companies}件・拠点 ${sites}件・部署 ${departments}件</p>`;
  }

  function legacyDepartmentField(group, dep) {
    const input = legacyDepartmentInput(group.site_id, dep);
    if (!dep.editable) return `<span>${esc(dep.name || '')}</span>`;
    const existing = group.existing_departments || [];
    const same = compactKey(dep.original) === compactKey(dep.name);
    if (!existing.length || (dep.status === '割当済み' && same)) return input;
    const folded = existing.some((name) => compactKey(name) === compactKey(dep.name));
    const mode = folded && String(dep.name || '').trim() ? 'existing' : 'create';
    const options = existing.map((name) => `<option value="${esc(name)}"${compactKey(name) === compactKey(dep.name) ? ' selected' : ''}>${esc(name)}</option>`).join('');
    return `<div class="legacy-dept-choice">
      <select data-dept-mode aria-label="部署の扱い">
        <option value="create"${mode === 'create' ? ' selected' : ''}>新たに作成</option>
        <option value="existing"${mode === 'existing' ? ' selected' : ''}>既存の部署に入れる</option>
      </select>
      <span data-dept-create${mode === 'existing' ? ' hidden' : ''}>${input}</span>
      <select data-dept-existing aria-label="既存の部署"${mode === 'create' ? ' hidden' : ''}>${options}</select>
    </div>`;
  }

  function legacyDepartmentGroups(plan) {
    const groups = plan?.department_groups || [];
    if (!groups.length) return '';
    const blocks = groups.map((group) => {
      const company = group.customer_name || '';
      const where = company ? company + ' / ' + (group.site_name || '') : (group.site_name || '');
      const library = (group.library_departments || []).join('\u001f');
      const rows = (group.rows || []).map((dep) => {
        const field = legacyDepartmentField(group, dep);
        const note = !String(dep.original || '').trim() && !String(dep.name || '').trim()
          ? '部署なし'
          : [dep.status, dep.source].filter(Boolean).join('・');
        return `<div class="legacy-import-map-row">
          <div><strong>${esc(where)}</strong>${note ? `<small class="legacy-dept-label">${esc(note)}</small>` : ''}</div>
          <div>${field}</div>
        </div>`;
      }).join('');
      return `<div data-dept-group data-library="${esc(library)}">${rows}</div>`;
    }).join('');
    return `<h3>部署</h3><div class="legacy-import-map">${blocks}</div>`;
  }

  function currentLegacySiteMap() {
    const map = {};
    (legacyPreview?.old_customers || []).forEach((row) => {
      const value = legacyPreview.site_map?.[row.old_code];
      if (value?.create === 'site') {
        map[row.old_code] = {
          create: 'site',
          customer_id: value.customer_id,
          site_name: value.site_name || '',
          office_code: value.office_code || '',
        };
        return;
      }
      if (value?.create === 'company') {
        map[row.old_code] = {
          create: 'company',
          company_name: value.company_name || '',
          site_name: value.site_name || '',
          office_code: value.office_code || '',
        };
        return;
      }
      if (!value || value.customer_id == null || !value.site_id) map[row.old_code] = null;
      else map[row.old_code] = { customer_id: value.customer_id, site_id: value.site_id };
    });
    return map;
  }

  function liveCreateCounts() {
    const companies = new Set();
    const sites = new Set();
    Object.values(legacyPreview?.site_map || {}).forEach((value) => {
      if (!value?.create) return;
      const siteName = compactKey(value.site_name);
      if (value.create === 'company') {
        const company = compactKey(value.company_name);
        companies.add(company);
        sites.add(company + '\n' + siteName);
      } else if (value.create === 'site') {
        sites.add(String(value.customer_id) + '\n' + siteName);
      }
    });
    const departments = new Set();
    document.querySelectorAll('#legacy-import-result input[data-dept-name]').forEach((input) => {
      const choice = input.closest('.legacy-dept-choice');
      const mode = choice?.querySelector('[data-dept-mode]')?.value || 'create';
      if (mode === 'existing') return;
      const name = String(input.value || '').trim();
      if (!name) return;
      const library = (input.closest('[data-dept-group]')?.getAttribute('data-library') || '').split('\u001f');
      if (library.some((item) => item && compactKey(item) === compactKey(name))) return;
      departments.add((input.getAttribute('data-site') || '') + '\n' + compactKey(name));
    });
    return { companies: companies.size, sites: sites.size, departments: departments.size };
  }

  function clearLegacyFiles() {
    legacyPreview = null;
    legacyFile = null;
    legacyRaw = '';
    legacyCustomerFile = null;
    legacyCustomerRaw = '';
    const input = $('#legacy-import-file');
    if (input) input.value = '';
    const cust = $('#legacy-customer-file');
    if (cust) cust.value = '';
  }

  async function runLegacyPreview(reuseMap) {
    if (legacyBusy) return;
    if (!reuseMap) {
      if (!legacyFile) return notice('契約マスタを選んでください。');
      if (!legacyCustomerFile) return notice('顧客マスタを選んでください。');
    }
    const check = (file, label) => {
      if (!file) return;
      if (!/\.(xlsx|csv)$/i.test(file.name)) throw Error(label + 'は Excel（.xlsx）またはCSVを選んでください。');
      if (file.size > 8000000) throw Error(label + 'は8MB以下にしてください。');
    };
    try {
      if (!reuseMap) {
        check(legacyFile, '契約マスタ');
        check(legacyCustomerFile, '顧客マスタ');
      }
    } catch (e) {
      return notice(e.message);
    }
    if (!legacyRaw && legacyFile) legacyRaw = await readLegacyFile(legacyFile);
    if (!legacyCustomerRaw && legacyCustomerFile) legacyCustomerRaw = await readLegacyFile(legacyCustomerFile);
    if (!legacyRaw) return notice('契約マスタを選んでください。');
    if (!legacyCustomerRaw) return notice('顧客マスタを選んでください。');
    legacyBusy = true;
    try {
      const body = {
        file: legacyRaw,
        filename: legacyFile?.name || legacyPreview?._name || 'contract.xlsx',
        customer_file: legacyCustomerRaw,
        customer_filename: legacyCustomerFile?.name || legacyPreview?._customerName || 'customer.xlsx',
        employee_code_mode: $('#legacy-employee-code-mode')?.value || legacyPreview?.employee_code_mode || 'auto',
      };
      if (reuseMap && legacyPreview) {
        body.site_map = currentLegacySiteMap();
        body.department_names = legacyDepartmentNames($('#legacy-import-result'));
        body.existing_kid_actions = currentLegacyKidActions();
      }
      legacyPreview = await api('/api/rental/legacy_import_preview', body);
      legacyPreview._raw = legacyRaw;
      legacyPreview._name = body.filename;
      legacyPreview._customerRaw = legacyCustomerRaw;
      legacyPreview._customerName = body.customer_filename;
      renderLegacyPreview();
    } catch (e) {
      legacyPreview = null;
      renderLegacyPreview();
      notice(e.message);
    } finally {
      legacyBusy = false;
      renderLegacyPreview();
    }
  }

  async function runLegacyApply() {
    if (legacyBusy || !legacyPreview) return;
    const n = legacyPreview.counts || {};
    const total = (n.import_new || 0) + (n.import_update || 0);
    if (!total) return notice('取り込む行がありません。');
    const created = liveCreateCounts();
    const parts = [];
    if (created.companies) parts.push('会社 ' + created.companies + '件');
    if (created.sites) parts.push('拠点 ' + created.sites + '件');
    if (created.departments) parts.push('部署 ' + created.departments + '件');
    const confirmText = '着用者 ' + total + '件を取り込みます'
      + (parts.length ? '（新規作成：' + parts.join('・') + '）' : '')
      + '。よろしいですか？';
    if (!confirm(confirmText)) return;
    const departmentNames = legacyDepartmentNames($('#legacy-import-result'));
    legacyBusy = true;
    renderLegacyPreview();
    try {
      const result = await api('/api/rental/legacy_import', {
        file: legacyPreview._raw,
        filename: legacyPreview._name,
        customer_file: legacyPreview._customerRaw,
        customer_filename: legacyPreview._customerName,
        confirm: true,
        file_hash: legacyPreview.file_hash,
        customer_file_hash: legacyPreview.customer_file_hash,
        site_map: currentLegacySiteMap(),
        department_names: departmentNames,
        versions: legacyPreview.versions || {},
        existing_kid_actions: currentLegacyKidActions(),
        employee_code_mode: $('#legacy-employee-code-mode')?.value || legacyPreview.employee_code_mode || 'auto',
        expected: {
          import_new: n.import_new || 0,
          import_update: n.import_update || 0,
          errors: n.errors || 0
        }
      });
      clearLegacyFiles();
      renderLegacyPreview();
      await refresh();
      const changes = Array.isArray(result.contract_changes) ? result.contract_changes : [];
      let importNotice = '着用者を' + (result.saved || 0) + '件取り込みました。';
      if (changes.length) {
        importNotice += ' 契約を付け替えた着用者：'
          + changes.map((row) => (
            (row.name || '') + '（'
            + ((row.before_contracts || []).join('、') || '未設定')
            + '→'
            + ((row.after_contracts || []).join('、') || '未設定')
            + '）'
          )).join('、');
      }
      notice(importNotice);
    } catch (e) {
      notice(e.message);
    } finally {
      legacyBusy = false;
      renderLegacyPreview();
    }
  }

  function redirectLegacyDataView() {
    if (!/^\/rental\/data-view\/?$/.test(location.pathname)) return;
    const url = new URL('/rental/rental-fees', location.origin);
    new URLSearchParams(location.search).forEach((value, key) => url.searchParams.set(key, value));
    history.replaceState({ rental: true }, '', url.pathname + url.search + '#delivery-view');
    pageMode = 'rental_fees';
  }

  async function loadCatalog() {
    redirectLegacyDataView();
    const intent = locationIntent();
    applySidePageFiltersFromLocation();
    const bootCustomerId = intent.customerId || readLastCustomerId();
    const needsHomeSummary = bootCustomerId && !isTransferPage() && !isCustomerSidePage();
    const catalogUrl = needsHomeSummary
      ? '/api/rental/catalog?customer_id=' + encodeURIComponent(bootCustomerId) + '&include_summary=1'
      : '/api/rental/catalog';
    const catalogRequest = api(catalogUrl);
    window.__rentalCatalogRequest = catalogRequest;
    catalog = await catalogRequest;
    rememberCatalogContractMasters(catalogUrl);
    if (bootCustomerId && catalog.home_summary) {
      bootHomeSummary = catalog.home_summary;
      bootHomeSummaryCustomerId = Number(bootCustomerId);
      bootHomeSummaryPending = true;
    }
    $('#user-name').textContent = catalog.user?.name || '';
    const { customerId, tab: requestedTab, importing } = intent;
    const wantImport = importing && !!catalog.canImport;
    let promptCustomer = false;
    if (customerId) {
      if (catalog.customers.some((x) => x.id === customerId)) {
        importOpen = wantImport;
        selectCustomer(customerId, requestedTab, { historyMode: 'replace', keepImport: wantImport });
      } else {
        selectedCustomerId = null;
        clearBarcodeTransferQueue();
        importOpen = wantImport;
        tab = defaultTab();
        showBootError('指定された顧客を開けません。一覧から選び直してください。');
        syncUrl('replace');
        syncWorkspaceChrome();
        await refresh();
        promptCustomer = true;
      }
    } else if (isTransferPage()) {
      const saved = readLastCustomerId();
      if (saved && catalog.customers.some((x) => x.id === saved)) {
        selectCustomer(saved, defaultTab(), { historyMode: 'replace' });
      } else {
        selectedCustomerId = null;
        clearBarcodeTransferQueue();
        importOpen = false;
        tab = defaultTab();
        showBootError('');
        syncUrl('replace');
        syncWorkspaceChrome();
        await refresh();
      }
    } else {
      const saved = readLastCustomerId();
      if (saved && catalog.customers.some((x) => x.id === saved)) {
        importOpen = wantImport;
        selectCustomer(saved, defaultTab(), { historyMode: 'replace', keepImport: wantImport });
      } else {
        if (saved) clearLastCustomerId();
        selectedCustomerId = null;
        clearBarcodeTransferQueue();
        importOpen = wantImport;
        tab = defaultTab();
        showBootError('');
        syncUrl('replace');
        syncWorkspaceChrome();
        await refresh();
        promptCustomer = true;
      }
    }
    syncSharedContractLink();
    ensureStructureVisibleAndLoaded();
    scrollLegacyImportIntoView();
    if (promptCustomer) openCustomerSwitchList();
  }

  window.deskEmbedCanLeave = () => confirmLeaveDirty();
  window.deskDialogIsDirty = (dlg) => !!(dirty && dlg && dlg.id === 'editor');
  window.addEventListener('rental-data-changed', () => {
    clearTabViewCache();
    clearWearerViewCache();
    refresh().catch(error);
  });
  window.addEventListener('popstate', () => {
    const stayCustomer = selectedCustomerId;
    const stayTab = tab;
    const wasDirty = !!(editor?.entity && dirty);
    applyLocationFromUrl();
    if (wasDirty && editor?.entity && dirty && selectedCustomerId === stayCustomer && tab === stayTab) {
      try { history.go(1); } catch (e) { /* 破棄確認をキャンセルしたので履歴位置を戻す */ }
    }
  });

  // bfcache から戻ったときは JS が最初から動かないので、概要の構成図・件数を読み直す
  window.addEventListener('pageshow', (event) => {
    if (!event.persisted) return;
    if (!structureVisible()) return;
    refresh();
    ensureStructureVisibleAndLoaded();
  });

  function handleStructureActivate(target) {
    const contractEl = target?.closest?.('[data-structure-ref]');
    if (contractEl) {
      toggleStructureContract(contractEl.getAttribute('data-structure-ref'));
      return true;
    }
    const siteEl = target?.closest?.('.rental-structure-site');
    if (siteEl) {
      selectStructureSite(siteEl.getAttribute('data-structure-site')).catch(error);
      return true;
    }
    const headEl = target?.closest?.('.rental-structure-group-head');
    if (headEl && !headEl.closest?.('.rental-structure-common')) {
      if (structureView === 'category') {
        showCategorySummary().catch(error);
        return true;
      }
      if (structureView === 'all') {
        const categoryKey = headEl.getAttribute('data-structure-category');
        if (categoryKey) {
          activateAllViewCategory(categoryKey).catch(error);
          return true;
        }
      }
    }
    const rootEl = target?.closest?.('.rental-structure-root');
    if (rootEl) {
      showCompanySummary().catch(error);
      return true;
    }
    return false;
  }

  $('#structure-body')?.addEventListener('click', (e) => {
    if (e.target?.closest?.('#structure-diagram-size')) return;
    if (handleStructureActivate(e.target)) return;
    if (!e.target?.closest?.('[data-structure-reload]')) return;
    if (!structureVisible()) return;
    renderStructure(ticket, selectedCustomerId);
  });
  $('#structure-body')?.addEventListener('keydown', (e) => {
    if (e.key !== 'Enter' && e.key !== ' ') return;
    if (e.target?.closest?.('#structure-diagram-size')) return;
    if (!handleStructureActivate(e.target)) return;
    e.preventDefault();
  });
  $('#structure-unlisted-contracts')?.addEventListener('click', (e) => {
    const contractEl = e.target?.closest?.('.structure-unlisted-contract');
    if (!contractEl) return;
    toggleStructureContract(contractEl.getAttribute('data-structure-ref'));
  });
  $('#structure-unlisted-contracts')?.addEventListener('keydown', (e) => {
    if (e.key !== 'Enter' && e.key !== ' ') return;
    const contractEl = e.target?.closest?.('.structure-unlisted-contract');
    if (!contractEl) return;
    e.preventDefault();
    toggleStructureContract(contractEl.getAttribute('data-structure-ref'));
  });

  document.querySelectorAll('[data-structure-view]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const next = btn.dataset.structureView === 'all' ? 'all' : 'category';
      if (structureView === next) return;
      structureView = next;
      structureSiteId = null;
      structureAllCategoryKey = null;
      paintStructure();
      if (next === 'category') showCategorySummary().catch(error);
      else showCompanySummary().catch(error);
    });
  });

  $('#structure-category-btn')?.addEventListener('click', (e) => {
    e.stopPropagation();
    const pop = $('#structure-category-pop');
    if (!pop) return;
    const open = pop.hidden;
    pop.hidden = !open;
    if (open) {
      const search = $('#structure-category-search');
      if (search) search.value = '';
      renderStructureCategoryOptions();
      search?.focus();
    }
  });

  $('#structure-category-search')?.addEventListener('input', () => renderStructureCategoryOptions());

  $('#structure-category-options')?.addEventListener('click', (e) => {
    const opt = e.target?.closest?.('[data-structure-category]');
    if (!opt) return;
    structureCategoryKey = opt.getAttribute('data-structure-category');
    const pop = $('#structure-category-pop');
    if (pop) pop.hidden = true;
    structureSiteId = null;
    paintStructure();
    showCategorySummary(structureCategoryKey).catch(error);
  });

  $('#rental-fees-site-btn')?.addEventListener('click', (e) => {
    e.stopPropagation();
    const pop = $('#rental-fees-site-pop');
    if (!pop) return;
    setRentalFeesSitePop(pop.hidden);
  });
  $('#rental-fees-site-search')?.addEventListener('input', () => renderRentalFeesSiteOptions());
  $('#rental-fees-site-options')?.addEventListener('click', (e) => {
    const opt = e.target?.closest?.('[data-rental-fees-site]');
    if (!opt) return;
    const next = opt.getAttribute('data-rental-fees-site') || '';
    setRentalFeesSitePop(false);
    selectRentalFeesSite(next);
  });
  $('#rental-fees-department-btn')?.addEventListener('click', (e) => {
    e.stopPropagation();
    if (!rentalFeesHasSite()) return;
    const pop = $('#rental-fees-department-pop');
    if (!pop) return;
    setRentalFeesDepartmentPop(pop.hidden);
  });
  $('#rental-fees-department-search')?.addEventListener('input', () => renderRentalFeesDepartmentOptions());
  $('#rental-fees-department-options')?.addEventListener('click', (e) => {
    const opt = e.target?.closest?.('[data-rental-fees-department]');
    if (!opt) return;
    const next = opt.getAttribute('data-rental-fees-department') || 'all';
    setRentalFeesDepartmentPop(false);
    selectRentalFeesDepartment(next);
  });
  $('#delivery-view-site-btn')?.addEventListener('click', (e) => {
    e.stopPropagation();
    const pop = $('#delivery-view-site-pop');
    if (!pop) return;
    setDeliveryViewSitePop(pop.hidden);
  });
  $('#delivery-view-site-search')?.addEventListener('input', () => renderDeliveryViewSiteOptions());
  $('#delivery-view-site-options')?.addEventListener('click', (e) => {
    const opt = e.target?.closest?.('[data-delivery-view-site]');
    if (!opt) return;
    const next = opt.getAttribute('data-delivery-view-site') || 'all';
    setDeliveryViewSitePop(false);
    selectDeliveryViewSite(next);
  });
  $('#wearer-site-btn')?.addEventListener('click', (e) => {
    e.stopPropagation();
    const pop = $('#wearer-site-pop');
    if (!pop) return;
    const open = pop.hidden;
    if (open) setWearerDepartmentPop(false);
    setWearerSitePop(open);
  });
  $('#wearer-site-search')?.addEventListener('input', () => renderWearerSiteOptions());
  $('#wearer-site-options')?.addEventListener('click', (e) => {
    const opt = e.target?.closest?.('[data-wearer-site]');
    if (!opt) return;
    const next = opt.getAttribute('data-wearer-site') || '';
    setWearerSitePop(false);
    if (next && next !== wearerSiteId) selectWearerSite(next);
  });
  $('#wearer-department-btn')?.addEventListener('click', (e) => {
    e.stopPropagation();
    const pop = $('#wearer-department-pop');
    if (!pop) return;
    setWearerDepartmentPop(pop.hidden);
  });
  $('#wearer-department-search')?.addEventListener('input', () => renderWearerDepartmentOptions());
  $('#wearer-department-options')?.addEventListener('click', (e) => {
    const opt = e.target?.closest?.('[data-wearer-department]');
    if (!opt) return;
    const next = opt.getAttribute('data-wearer-department') || '';
    setWearerDepartmentPop(false);
    if (next && next !== wearerDepartment) selectWearerDepartment(next);
  });
  document.addEventListener('click', (e) => {
    const wrap = $('#wearer-site-wrap');
    const pop = $('#wearer-site-pop');
    if (wrap && pop && !pop.hidden && !wrap.contains(e.target)) setWearerSitePop(false);
    const feesWrap = $('#rental-fees-site-wrap');
    const feesPop = $('#rental-fees-site-pop');
    if (feesWrap && feesPop && !feesPop.hidden && !feesWrap.contains(e.target)) setRentalFeesSitePop(false);
    const feesDeptWrap = $('#rental-fees-department-wrap');
    const feesDeptPop = $('#rental-fees-department-pop');
    if (feesDeptWrap && feesDeptPop && !feesDeptPop.hidden && !feesDeptWrap.contains(e.target)) setRentalFeesDepartmentPop(false);
    const deliveryWrap = $('#delivery-view-site-wrap');
    const deliveryPop = $('#delivery-view-site-pop');
    if (deliveryWrap && deliveryPop && !deliveryPop.hidden && !deliveryWrap.contains(e.target)) setDeliveryViewSitePop(false);
    const deptWrap = $('#wearer-department-wrap');
    const deptPop = $('#wearer-department-pop');
    if (deptWrap && deptPop && !deptPop.hidden && !deptWrap.contains(e.target)) setWearerDepartmentPop(false);
  });
  document.addEventListener('keydown', (e) => {
    if (e.key !== 'Escape') return;
    const pop = $('#wearer-site-pop');
    if (pop && !pop.hidden) setWearerSitePop(false);
    const feesPop = $('#rental-fees-site-pop');
    if (feesPop && !feesPop.hidden) setRentalFeesSitePop(false);
    const feesDeptPop = $('#rental-fees-department-pop');
    if (feesDeptPop && !feesDeptPop.hidden) setRentalFeesDepartmentPop(false);
    const deliveryPop = $('#delivery-view-site-pop');
    if (deliveryPop && !deliveryPop.hidden) setDeliveryViewSitePop(false);
    const deptPop = $('#wearer-department-pop');
    if (deptPop && !deptPop.hidden) setWearerDepartmentPop(false);
  });

  document.addEventListener('click', (e) => {
    const wrap = $('#structure-category-wrap');
    const pop = $('#structure-category-pop');
    if (!wrap || !pop || pop.hidden) return;
    if (wrap.contains(e.target)) return;
    pop.hidden = true;
  });

  function deptFuzzyNote(match) {
    if (match === 'auto_code_fuzzy') return '（コードほぼ一致）';
    if (match === 'auto_name_fuzzy') return '（名前ほぼ一致）';
    return '';
  }

  function deptCompanyName(customerId) {
    const company = (deptPreview?.customers || catalog.customers || []).find((x) => x.id === customerId);
    return company?.name || '';
  }

  function deptActionable(dep) {
    return !!dep && (dep.status === '新規部署' || dep.status === '既存部署を拠点へ割当');
  }

  function deptKeyFromItem(itemKey) {
    return String(itemKey || '').split('|').slice(2).join('|');
  }

  function missingDepartmentLiveName(row) {
    const inputs = document.querySelectorAll('#legacy-dept-result input[data-dept-name]');
    for (const input of inputs) {
      if ((input.getAttribute('data-original') || '') !== '') continue;
      if ((input.getAttribute('data-site') || '') !== String(row.site_id || '')) continue;
      if ((input.getAttribute('data-old-code') || '') !== String(row.old_code || '')) continue;
      return String(input.value || '').trim();
    }
    return String(row.name || '').trim();
  }

  function deptSelectionCounts() {
    const fresh = new Set();
    let assigned = 0;
    (deptPreview?.site_departments || []).forEach((site) => {
      (site.departments || []).forEach((dep) => {
        if (!deptActionable(dep) || deptExcluded.has(dep.item_key)) return;
        assigned += 1;
        if (dep.status === '新規部署') fresh.add(String(site.customer_id) + '\n' + deptKeyFromItem(dep.item_key));
      });
    });
    (deptPreview?.missing_departments || []).forEach((row) => {
      if (row.status === '割当済み') return;
      const name = missingDepartmentLiveName(row);
      if (!name) return;
      assigned += 1;
      if (row.status !== '既存部署を拠点へ割当') fresh.add(String(row.customer_id) + '\n' + name);
    });
    return { added: fresh.size, assigned };
  }

  function paintDeptSelection() {
    const boxes = [...document.querySelectorAll('#legacy-dept-result [data-dept-item]')];
    deptExcluded = new Set(boxes.filter((box) => !box.checked).map((box) => box.value));
    const counts = deptSelectionCounts();
    const skip = deptPreview?.counts?.skip_no_department || 0;
    const summary = document.querySelector('#legacy-dept-result .legacy-import-summary');
    if (summary) summary.textContent = '部署なし ' + skip + ' ／ 新規部署 ' + counts.added + ' ／ 拠点へ割当 ' + counts.assigned;
    const applyBtn = $('#legacy-dept-apply');
    if (applyBtn) applyBtn.disabled = deptBusy || (counts.added + counts.assigned) === 0;
    const all = $('#legacy-dept-check-all');
    if (all && !all.disabled) {
      const on = boxes.filter((box) => box.checked).length;
      all.checked = boxes.length > 0 && on === boxes.length;
      all.indeterminate = on > 0 && on < boxes.length;
    }
    return counts;
  }

  function renderDeptPreview() {
    const out = $('#legacy-dept-result');
    if (!out) return;
    if (!deptPreview) {
      out.innerHTML = '';
      return;
    }
    const p = deptPreview;
    const n = p.counts || {};
    const picked = deptSelectionCounts();
    const sites = (p.sites || []).map((site) => {
      const company = deptCompanyName(site.customer_id);
      return `<option value="${esc(site.id)}" data-cid="${site.customer_id}">${esc(company ? company + ' / ' + site.name : site.name)}</option>`;
    }).join('');
    const actionable = [];
    const rows = (p.site_departments || []).flatMap((site) => {
      const company = site.customer_name || deptCompanyName(site.customer_id);
      const where = company ? company + ' / ' + (site.site_name || '') : (site.site_name || '');
      return (site.departments || []).map((dep) => {
        const on = deptActionable(dep);
        if (on) actionable.push(dep.item_key);
        const cell = on
          ? `<td class="check-cell"><label class="unit-check"><input type="checkbox" data-dept-item value="${esc(dep.item_key)}" ${deptExcluded.has(dep.item_key) ? '' : 'checked'} aria-label="取り込む"></label></td>`
          : '<td></td>';
        const note = deptFuzzyNote(dep.match);
        const statusText = dep.status
          ? (note ? `${esc(dep.status)}<small class="legacy-dept-label">${esc(note)}</small>` : esc(dep.status))
          : (note ? `<small class="legacy-dept-label">${esc(note)}</small>` : '');
        const editable = Object.prototype.hasOwnProperty.call(dep, 'editable') ? !!dep.editable : on;
        const nameCell = editable
          ? legacyDepartmentInput(site.site_id, dep)
          : esc(dep.name);
        const source = dep.source ? `<small class="legacy-dept-label">${esc(dep.source)}</small>` : '';
        return `<tr>${cell}<td>${esc(where)}</td><td>${nameCell}${source}</td><td>${statusText}</td></tr>`;
      });
    });
    const allOn = actionable.length > 0 && actionable.every((key) => !deptExcluded.has(key));
    const headerBox = actionable.length
      ? `<label class="unit-check"><input type="checkbox" id="legacy-dept-check-all" ${allOn ? 'checked' : ''} aria-label="すべて選択"></label>`
      : `<label class="unit-check"><input type="checkbox" id="legacy-dept-check-all" disabled aria-label="すべて選択"></label>`;
    const table = rows.length
      ? `<div class="legacy-import-scroll"><table class="legacy-import-table"><thead><tr><th class="check-cell">${headerBox}</th><th>拠点</th><th>部署</th><th>状態</th></tr></thead><tbody>${rows.join('')}</tbody></table></div>`
      : '<p class="muted">追加する部署はありません。</p>';
    const unmapped = (p.unmapped || []).map((row) => `<div class="legacy-import-map-row legacy-dept-unmapped">
        <div><strong>${esc(row.old_code)}</strong><small>${esc(row.master_name || '')}${row.department ? '・' + esc(row.department) : ''}</small></div>
        <select data-dept-code="${esc(row.old_code)}" aria-label="${esc(row.old_code)}の拠点">
          <option value="">選択してください</option>${sites}
        </select>
      </div>`).join('');
    const canApply = (picked.added + picked.assigned) > 0 && !deptBusy;
    const missing = (p.missing_departments || []).map((row) => {
      const where = [row.customer_name, row.site_name].filter(Boolean).join(' / ');
      const field = row.editable === false
        ? `${esc(row.name || '')}${row.status ? `<small class="legacy-dept-label">${esc(row.status)}</small>` : ''}`
        : legacyDepartmentInput(row.site_id, row);
      return `<div class="legacy-import-map-row">
        <div><strong>${esc(row.old_code)}</strong><small>${esc(where)}${row.master_name ? '・' + esc(row.master_name) : ''}</small></div>
        <div>${field}</div>
      </div>`;
    }).join('');
    out.innerHTML = `
      <p class="legacy-import-summary">部署なし ${n.skip_no_department || 0} ／ 新規部署 ${picked.added} ／ 拠点へ割当 ${picked.assigned}</p>
      ${table}
      ${missing ? `<h3>部署なし</h3><div class="legacy-import-map">${missing}</div>` : ''}
      ${unmapped ? `<h3>拠点未対応</h3><div class="legacy-import-map">${unmapped}</div>` : ''}
      <div class="legacy-import-actions">
        <button type="button" class="primary" id="legacy-dept-apply" ${canApply ? '' : 'disabled'}>確認して部署を取り込む</button>
        <button type="button" id="legacy-dept-refresh">プレビューを更新</button>
        <button type="button" id="legacy-dept-clear">やめる</button>
      </div>`;
    out.querySelectorAll('[data-dept-code]').forEach((sel) => {
      const code = sel.getAttribute('data-dept-code');
      const mapped = p.site_map?.[code];
      if (mapped?.site_id) sel.value = mapped.site_id;
      sel.addEventListener('change', () => {
        const opt = sel.selectedOptions?.[0];
        const cid = opt?.getAttribute('data-cid');
        deptPreview.site_map = deptPreview.site_map || {};
        deptPreview.site_map[code] = sel.value && cid ? { customer_id: Number(cid), site_id: sel.value } : null;
        runDeptPreview(true);
      });
    });
    $('#legacy-dept-apply')?.addEventListener('click', runDeptApply);
    $('#legacy-dept-refresh')?.addEventListener('click', () => runDeptPreview(true));
    $('#legacy-dept-clear')?.addEventListener('click', () => {
      clearDeptFiles();
      renderDeptPreview();
    });
    $('#legacy-dept-check-all')?.addEventListener('change', () => {
      const on = $('#legacy-dept-check-all').checked;
      document.querySelectorAll('#legacy-dept-result [data-dept-item]').forEach((box) => { box.checked = on; });
      paintDeptSelection();
    });
    document.querySelectorAll('#legacy-dept-result [data-dept-item]').forEach((box) => {
      box.addEventListener('change', paintDeptSelection);
    });
    document.querySelectorAll('#legacy-dept-result input[data-dept-name]').forEach((input) => {
      input.addEventListener('input', paintDeptSelection);
    });
    paintDeptSelection();
  }

  function currentDeptSiteMap() {
    const map = {};
    Object.entries(deptPreview?.site_map || {}).forEach(([code, value]) => {
      if (!value || value.customer_id == null || !value.site_id) map[code] = null;
      else map[code] = { customer_id: value.customer_id, site_id: value.site_id };
    });
    return map;
  }

  function clearDeptFiles() {
    deptPreview = null;
    deptExcluded = new Set();
    deptCustomerFile = null;
    deptCustomerRaw = '';
    deptContractFile = null;
    deptContractRaw = '';
    const customer = $('#legacy-dept-customer-file');
    if (customer) customer.value = '';
    const contract = $('#legacy-dept-contract-file');
    if (contract) contract.value = '';
  }

  async function runDeptPreview(reuseMap) {
    if (deptBusy) return;
    if (!reuseMap && !deptCustomerFile && !deptCustomerRaw) return notice('顧客マスタを選んでください。');
    const check = (file, label) => {
      if (!file) return;
      if (!/\.(xlsx|csv)$/i.test(file.name)) throw Error(label + 'は Excel（.xlsx）またはCSVを選んでください。');
      if (file.size > 8000000) throw Error(label + 'は8MB以下にしてください。');
    };
    try {
      if (!reuseMap) {
        check(deptCustomerFile, '顧客マスタ');
        check(deptContractFile, '契約マスタ');
      }
    } catch (e) {
      return notice(e.message);
    }
    if (!deptCustomerRaw && deptCustomerFile) deptCustomerRaw = await readLegacyFile(deptCustomerFile);
    if (!deptContractRaw && deptContractFile) deptContractRaw = await readLegacyFile(deptContractFile);
    if (!deptCustomerRaw) return notice('顧客マスタを選んでください。');
    deptBusy = true;
    try {
      const body = {
        customer_file: deptCustomerRaw,
        customer_filename: deptCustomerFile?.name || deptPreview?._customerName || 'customer.xlsx'
      };
      if (deptContractRaw) {
        body.file = deptContractRaw;
        body.filename = deptContractFile?.name || deptPreview?._contractName || 'contract.xlsx';
      }
      if (reuseMap && deptPreview) {
        body.site_map = currentDeptSiteMap();
        body.department_names = legacyDepartmentNames($('#legacy-dept-result'));
      }
      const next = await api('/api/rental/legacy_department_import_preview', body);
      next._customerRaw = deptCustomerRaw;
      next._customerName = body.customer_filename;
      next._contractRaw = deptContractRaw;
      next._contractName = body.filename || '';
      deptExcluded = new Set();
      deptPreview = next;
      renderDeptPreview();
    } catch (e) {
      deptPreview = null;
      deptExcluded = new Set();
      renderDeptPreview();
      notice(e.message);
    } finally {
      deptBusy = false;
      renderDeptPreview();
    }
  }

  async function runDeptApply() {
    if (deptBusy || !deptPreview) return;
    const picked = deptSelectionCounts();
    const total = picked.added + picked.assigned;
    if (!total) return notice('取り込む部署がありません。');
    if (!confirm('新規部署' + picked.added + '件、拠点への割り当て' + picked.assigned + '件を取り込みます。よろしいですか？')) return;
    const departmentNames = legacyDepartmentNames($('#legacy-dept-result'));
    deptBusy = true;
    renderDeptPreview();
    try {
      const body = {
        customer_file: deptPreview._customerRaw,
        customer_filename: deptPreview._customerName,
        confirm: true,
        customer_file_hash: deptPreview.customer_file_hash,
        site_map: currentDeptSiteMap(),
        department_names: departmentNames,
        versions: deptPreview.versions || {},
        excluded: [...deptExcluded]
      };
      if (deptPreview.file_hash) {
        body.file = deptPreview._contractRaw;
        body.filename = deptPreview._contractName;
        body.file_hash = deptPreview.file_hash;
      }
      const result = await api('/api/rental/legacy_department_import', body);
      clearDeptFiles();
      renderDeptPreview();
      catalog = await api('/api/rental/catalog');
      rememberCatalogContractMasters('/api/rental/catalog');
      await refresh();
      const mismatch = result.wearer_target_mismatch;
      let deptNotice = '部署を' + (result.added || 0) + '件追加し、拠点へ' + (result.assigned || 0) + '件割り当てました。';
      if (mismatch && mismatch.count) {
        const names = (mismatch.names || []).filter(Boolean);
        deptNotice += ' 対象から外れる着用者が' + mismatch.count + '人います' + (names.length ? '：' + names.join('、') : '');
      }
      notice(deptNotice);
    } catch (e) {
      notice(e.message);
    } finally {
      deptBusy = false;
      renderDeptPreview();
    }
  }

  function onLegacyImportOptionChange() {
    if (!legacyPreview) return;
    const mode = $('#legacy-employee-code-mode');
    if (mode) legacyPreview.employee_code_mode = mode.value;
    runLegacyPreview(true);
  }

  $('#legacy-import-file')?.addEventListener('change', () => {
    legacyFile = $('#legacy-import-file').files?.[0] || null;
    legacyRaw = '';
    legacyPreview = null;
    renderLegacyPreview();
  });
  $('#legacy-customer-file')?.addEventListener('change', () => {
    legacyCustomerFile = $('#legacy-customer-file').files?.[0] || null;
    legacyCustomerRaw = '';
    legacyPreview = null;
    renderLegacyPreview();
  });
  $('#legacy-import-preview')?.addEventListener('click', () => runLegacyPreview(false));
  $('#legacy-employee-code-mode')?.addEventListener('change', onLegacyImportOptionChange);
  $('#legacy-dept-customer-file')?.addEventListener('change', () => {
    deptCustomerFile = $('#legacy-dept-customer-file').files?.[0] || null;
    deptCustomerRaw = '';
    deptPreview = null;
    deptExcluded = new Set();
    renderDeptPreview();
  });
  $('#legacy-dept-contract-file')?.addEventListener('change', () => {
    deptContractFile = $('#legacy-dept-contract-file').files?.[0] || null;
    deptContractRaw = '';
    deptPreview = null;
    deptExcluded = new Set();
    renderDeptPreview();
  });
  $('#legacy-dept-preview')?.addEventListener('click', () => runDeptPreview(false));
  $('#legacy-customer-pick-close')?.addEventListener('click', () => $('#legacy-customer-pick')?.close());
  $('#legacy-customer-pick-search')?.addEventListener('input', renderLegacyCustomerPickList);
  $('#legacy-create-kind')?.addEventListener('change', () => {
    const row = legacyCreateRow();
    const master = row?.master_name || '';
    const store = row?.store_name || master;
    const kind = $('#legacy-create-kind')?.value;
    syncLegacyCreateKind();
    const siteName = $('#legacy-create-site-name');
    if (kind === 'company') {
      const companyName = $('#legacy-create-company-input');
      if (companyName && !companyName.value) companyName.value = master;
      if (siteName && siteName.value === store) siteName.value = master;
    } else if (siteName && siteName.value === master) {
      siteName.value = store || master;
    }
  });
  $('#legacy-create-apply')?.addEventListener('click', () => {
    if (!legacyMapTarget || !legacyPreview) return;
    const kind = $('#legacy-create-kind')?.value || 'site';
    const siteName = ($('#legacy-create-site-name')?.value || '').trim();
    const office = ($('#legacy-create-office-code')?.value || '').trim();
    if (!siteName) return notice('拠点名を入力してください。');
    legacyPreview.site_map = legacyPreview.site_map || {};
    if (kind === 'company') {
      const companyName = ($('#legacy-create-company-input')?.value || '').trim();
      if (!companyName) return notice('会社名を入力してください。');
      legacyPreview.site_map[legacyMapTarget] = {
        create: 'company', company_name: companyName, site_name: siteName, office_code: office,
      };
    } else {
      const customerId = Number($('#legacy-create-company')?.value);
      if (!customerId) return notice('会社を選んでください。');
      legacyPreview.site_map[legacyMapTarget] = {
        create: 'site', customer_id: customerId, site_name: siteName, office_code: office,
      };
    }
    legacyMapTarget = null;
    $('#legacy-customer-pick')?.close();
    runLegacyPreview(true);
  });
  document.addEventListener('click', (e) => {
    const btn = e.target?.closest?.('[data-legacy-cid],button[data-legacy-map]');
    if (!btn || !legacyMapTarget || !legacyPreview) return;
    if (!btn.hasAttribute('data-legacy-cid') && btn.getAttribute('data-legacy-map') !== '') return;
    legacyPreview.site_map = legacyPreview.site_map || {};
    if (btn.getAttribute('data-legacy-map') === '' || btn.getAttribute('data-legacy-cid') === '') {
      legacyPreview.site_map[legacyMapTarget] = null;
    } else {
      legacyPreview.site_map[legacyMapTarget] = {
        customer_id: Number(btn.getAttribute('data-legacy-cid')),
        site_id: btn.getAttribute('data-legacy-sid')
      };
    }
    legacyMapTarget = null;
    $('#legacy-customer-pick')?.close();
    runLegacyPreview(true);
  });

  function idcodeYen(value) {
    const n = Number(value);
    if (!Number.isFinite(n)) return '';
    if (Number.isInteger(n)) return n + '円';
    return String(n) + '円';
  }

  function idcodeLinePrice(line, field) {
    if (!line || !line.ledger_matched) return '未一致';
    const value = line[field];
    if (value == null || value === '') return '空';
    return idcodeYen(value);
  }

  function idcodeWearerText(line) {
    const code = String(line?.employee_code || '').trim();
    const name = String(line?.wearer_name || '').trim();
    if (code && name) return code + '／' + name;
    return code || name;
  }

  function idcodePriceSummaryHtml(g) {
    if (!idcodePreview?.ledger_loaded) return '';
    const primary = String(g?.unit_price1_summary || '');
    const extra = String(g?.unit_price2_summary || '');
    if (!primary && !extra) return '';
    const factory = extra ? `<span class="muted">工場単価 ${esc(extra)}</span>` : '';
    return `<div class="idcode-price">顧客単価 ${esc(primary)}${factory}</div>`;
  }

  function idcodeDetailTargetText(g) {
    const code = String(g.old_product_code ?? '');
    const productName = String(g.old_product_name ?? '').trim();
    const codePart = productName ? code + ' ' + productName : code;
    const kind = String(g.service_label || '').trim();
    const count = Number(g.count);
    return (g.customer_name ?? '') + ' ／ ' + codePart + (kind ? '・' + kind : '') + '・' + (Number.isFinite(count) ? count : 0) + '件';
  }

  function idcodeDetailTable(lines) {
    const ledger = !!idcodePreview?.ledger_loaded;
    const heads = ['部署', '着用者', 'KID', 'バーコード', 'サイズ', '台帳コード'];
    if (ledger) heads.push('顧客単価', '工場単価');
    if (!lines.length) return '<p class="muted">ありません。</p>';
    const body = lines.map((line) => {
      const cells = [
        line.department,
        idcodeWearerText(line),
        line.kid,
        line.master_code,
        line.size,
        line.ledger_code,
      ];
      if (ledger) cells.push(idcodeLinePrice(line, 'unit_price1'), idcodeLinePrice(line, 'unit_price2'));
      return '<tr>' + cells.map((cell) => `<td>${esc(cell)}</td>`).join('') + '</tr>';
    }).join('');
    return `<table class="legacy-import-table"><thead><tr>${
      heads.map((head) => `<th>${esc(head)}</th>`).join('')
    }</tr></thead><tbody>${body}</tbody></table>`;
  }

  function fillIdcodeDetail(g, lines, count, extraTarget) {
    const dlg = $('#idcode-detail');
    if (!dlg || !g) return;
    const target = $('#idcode-detail-target');
    if (target) {
      const base = idcodeDetailTargetText(g);
      target.textContent = extraTarget ? base + ' ／ ' + extraTarget : base;
    }
    const shown = Array.isArray(lines) ? lines : [];
    const total = Number.isFinite(count) ? count : shown.length;
    const note = $('#idcode-detail-note');
    if (note) {
      if (total > shown.length) {
        note.hidden = false;
        note.textContent = `全${total}件中${shown.length}件を表示`;
      } else {
        note.hidden = true;
        note.textContent = '';
      }
    }
    const body = $('#idcode-detail-body');
    if (body) body.innerHTML = idcodeDetailTable(shown);
    if (!dlg.open) dlg.showModal();
  }

  function openIdcodeDetail(mapKey) {
    const g = idcodeProductGroup(mapKey);
    if (!g) return;
    fillIdcodeDetail(g, g.lines, Number(g.count));
  }

  function openIdcodeSizeDetail(mapKey, oldSize) {
    const g = idcodeProductGroup(mapKey);
    if (!g) return;
    const wanted = String(oldSize ?? '');
    const s = (g.sizes || []).find((item) => item && item.needs_pick && String(item.old_size ?? '') === wanted);
    if (!s) return;
    const lines = Array.isArray(s.lines) ? s.lines : [];
    const count = Number(s.count);
    fillIdcodeDetail(
      g,
      lines,
      Number.isFinite(count) ? count : lines.length,
      'サイズ：' + (s.old_size || '(空)'),
    );
  }

  function idcodeErrorKidWearer(item) {
    const kid = String(item?.kid || '').trim();
    const wearer = idcodeWearerText(item);
    if (kid && wearer) return kid + '／' + wearer;
    return kid || wearer;
  }

  function idcodeErrorProductText(item) {
    const code = String(item?.old_product_code || '').trim();
    const name = String(item?.old_product_name || '').trim();
    if (code && name) return code + ' ' + name;
    return code || name;
  }

  function idcodeErrorReasonText(item) {
    const reason = String(item?.reason || '');
    const contracts = Array.isArray(item?.contract_names) ? item.contract_names.filter(Boolean) : [];
    const product = String(item?.product_label || '').trim();
    const extra = [contracts.join('、'), product].filter(Boolean).join(' / ');
    return extra ? reason + '（' + extra + '）' : reason;
  }

  function idcodeErrorReasonCountRows() {
    const buckets = new Map();
    const summary = Array.isArray(idcodePreview?.error_summary) ? idcodePreview.error_summary : [];
    for (const item of summary) {
      const reason = String(item?.reason || '');
      const count = Number(item?.count);
      buckets.set(reason, (buckets.get(reason) || 0) + (Number.isFinite(count) ? count : 0));
    }
    return [...buckets.entries()]
      .map(([reason, count]) => ({ reason, count }))
      .sort((a, b) => b.count - a.count || String(a.reason).localeCompare(String(b.reason), 'ja'));
  }

  function idcodeIgnoredKids() {
    return Array.isArray(idcodePreview?.ignored_kids) ? idcodePreview.ignored_kids : [];
  }

  function idcodeInseamOverrideEntries() {
    return Object.keys(idcodeInseamOverrides).sort().map((barcode) => {
      const item = idcodeInseamOverrides[barcode] || {};
      return {
        barcode,
        target: item.target === 'notes' ? 'notes' : 'inseam',
        value: item.value == null ? '' : String(item.value),
      };
    });
  }

  function idcodeErrorActionHtml(item) {
    const reason = String(item?.reason || '');
    const kid = String(item?.kid || '').trim();
    const barcode = String(item?.barcode || '').trim();
    if (reason === 'KIDに対応する着用者がありません' && kid) {
      return `<button type="button" data-idcode-ignore-kid="${esc(kid)}">確認済み（KID除外）</button>`;
    }
    if (reason === '総丈が数値ではありません' && barcode) {
      const current = idcodeInseamOverrides[barcode];
      const value = current ? (current.value == null ? '' : String(current.value)) : (item.inseam || '');
      const target = current ? (current.target === 'notes' ? 'notes' : 'inseam') : 'notes';
      return `<span class="idcode-error-actions">
        <select data-idcode-inseam-target="${esc(barcode)}">
          <option value="inseam"${target === 'inseam' ? ' selected' : ''}>総丈に登録</option>
          <option value="notes"${target === 'notes' ? ' selected' : ''}>備考に登録</option>
        </select>
        <input type="text" data-idcode-inseam-value="${esc(barcode)}" value="${esc(value)}">
        <button type="button" data-idcode-inseam-apply="${esc(barcode)}">適用</button>
      </span>`;
    }
    return '';
  }

  function idcodeVisibleInseamErrorCount(errors) {
    return (Array.isArray(errors) ? errors : []).filter((item) => (
      String(item?.reason || '') === '総丈が数値ではありません' && String(item?.barcode || '').trim()
    )).length;
  }

  function idcodeVisibleMissingKids(errors) {
    const kids = [];
    const seen = new Set();
    for (const item of (Array.isArray(errors) ? errors : [])) {
      if (String(item?.reason || '') !== 'KIDに対応する着用者がありません') continue;
      const kid = String(item?.kid || '').trim();
      if (!kid || seen.has(kid)) continue;
      seen.add(kid);
      kids.push(kid);
    }
    return kids;
  }

  function idcodeErrorBulkBarHtml(errors) {
    const inseamCount = idcodeVisibleInseamErrorCount(errors);
    const missingKids = idcodeVisibleMissingKids(errors);
    if (!inseamCount && !missingKids.length) return '';
    const parts = [];
    if (inseamCount) {
      parts.push(`<span class="idcode-error-actions">
        <select data-idcode-inseam-bulk-target>
          <option value="notes" selected>備考に登録</option>
          <option value="inseam">総丈に登録</option>
        </select>
        <button type="button" data-idcode-inseam-apply-all>総丈エラーを一括適用（${inseamCount}件）</button>
      </span>`);
    }
    if (missingKids.length) {
      parts.push(`<button type="button" data-idcode-ignore-kid-all>表示中の未登録KIDを一括除外（${missingKids.length}件）</button>`);
    }
    return `<div class="idcode-error-bulk">${parts.join('')}</div>`;
  }

  function openIdcodeIgnoredKidsModal() {
    const dlg = $('#idcode-detail');
    if (!dlg) return;
    const kids = idcodeIgnoredKids();
    const target = $('#idcode-detail-target');
    if (target) target.textContent = `確認済みKID ${kids.length}件`;
    const note = $('#idcode-detail-note');
    if (note) {
      note.hidden = true;
      note.textContent = '';
    }
    const body = $('#idcode-detail-body');
    if (body) {
      if (!kids.length) {
        body.innerHTML = '<p class="muted">ありません。</p>';
      } else {
        const rows = kids.map((kid) => (
          `<tr><td>${esc(kid)}</td><td><button type="button" data-idcode-unignore-kid="${esc(kid)}">解除</button></td></tr>`
        )).join('');
        body.innerHTML = `<table class="legacy-import-table"><thead><tr><th>KID</th><th>操作</th></tr></thead><tbody>${rows}</tbody></table>`;
        body.querySelectorAll('[data-idcode-unignore-kid]').forEach((btn) => {
          btn.addEventListener('click', () => {
            updateIdcodeIgnoredKid('remove', btn.getAttribute('data-idcode-unignore-kid'));
          });
        });
      }
    }
    if (!dlg.open) dlg.showModal();
  }

  function openIdcodeInseamOverridesModal() {
    const dlg = $('#idcode-detail');
    if (!dlg) return;
    const rows = idcodeInseamOverrideEntries();
    const target = $('#idcode-detail-target');
    if (target) target.textContent = `総丈修正済み ${rows.length}件`;
    const note = $('#idcode-detail-note');
    if (note) {
      note.hidden = true;
      note.textContent = '';
    }
    const body = $('#idcode-detail-body');
    if (body) {
      if (!rows.length) {
        body.innerHTML = '<p class="muted">ありません。</p>';
      } else {
        const tableRows = rows.map((row) => {
          const targetLabel = row.target === 'notes' ? '備考' : '総丈';
          return `<tr><td>${esc(row.barcode)}</td><td>${esc(targetLabel)}</td><td>${esc(row.value)}</td><td><button type="button" data-idcode-inseam-cancel="${esc(row.barcode)}">取消</button></td></tr>`;
        }).join('');
        body.innerHTML = `<table class="legacy-import-table"><thead><tr><th>バーコード</th><th>登録先</th><th>値</th><th>操作</th></tr></thead><tbody>${tableRows}</tbody></table>`;
        body.querySelectorAll('[data-idcode-inseam-cancel]').forEach((btn) => {
          btn.addEventListener('click', () => {
            const barcode = btn.getAttribute('data-idcode-inseam-cancel');
            if (barcode) delete idcodeInseamOverrides[barcode];
            runIdcodePreview(true);
          });
        });
      }
    }
    if (!dlg.open) dlg.showModal();
  }

  async function updateIdcodeIgnoredKid(action, kid) {
    const value = String(kid || '').trim();
    if (!value || idcodeBusy) return;
    try {
      idcodeBusy = true;
      await api('/api/rental/idcode-import/ignored-kids', { action, kid: value });
    } catch (err) {
      error(err);
      return;
    } finally {
      idcodeBusy = false;
    }
    await runIdcodePreview(true);
  }

  async function updateIdcodeIgnoredKids(kids) {
    const values = [];
    const seen = new Set();
    for (const kid of (Array.isArray(kids) ? kids : [])) {
      const value = String(kid || '').trim();
      if (!value || seen.has(value)) continue;
      seen.add(value);
      values.push(value);
    }
    if (!values.length || idcodeBusy) return;
    try {
      idcodeBusy = true;
      await api('/api/rental/idcode-import/ignored-kids', { action: 'add', kids: values });
    } catch (err) {
      error(err);
      return;
    } finally {
      idcodeBusy = false;
    }
    await runIdcodePreview(true);
  }

  function openIdcodeErrorReasonSummary() {
    const dlg = $('#idcode-detail');
    if (!dlg) return;
    const rows = idcodeErrorReasonCountRows();
    const total = Number(idcodePreview?.counts?.errors);
    const shownTotal = Number.isFinite(total) ? total : rows.reduce((sum, row) => sum + row.count, 0);
    const target = $('#idcode-detail-target');
    if (target) target.textContent = `総エラー ${shownTotal}件`;
    const note = $('#idcode-detail-note');
    if (note) {
      note.hidden = true;
      note.textContent = '';
    }
    const body = $('#idcode-detail-body');
    if (body) {
      if (!rows.length) {
        body.innerHTML = '<p class="muted">ありません。</p>';
      } else {
        const tableRows = rows.map((row) => `<tr><td>${esc(row.reason)}</td><td>${esc(row.count)}</td></tr>`).join('');
        body.innerHTML = `<table class="legacy-import-table"><thead><tr><th>理由</th><th>件数</th></tr></thead><tbody>${tableRows}</tbody></table>`;
      }
    }
    if (!dlg.open) dlg.showModal();
  }

  function idcodeGroupUnresolvedProduct(g) {
    return !g?.excluded && !g?.is_custom && !g?.customer_product_id;
  }

  function idcodeSizeNeedsPickUnresolved(g, s) {
    return !g?.excluded && !g?.is_custom && !!s?.needs_pick && !String(s.size ?? '');
  }

  function idcodeGroupUnresolvedSize(g) {
    return (g?.sizes || []).some((s) => idcodeSizeNeedsPickUnresolved(g, s));
  }

  function idcodeApplyBlockReason(p) {
    if (!p) return '';
    if (p.can_apply && !idcodePreviewDirty) return '';
    if (idcodePreviewDirty) {
      return '未反映の変更があるため、先に「プレビューを更新」を押してください。';
    }
    const n = p.counts || {};
    const products = Number(n.unresolved_products) || 0;
    const sizes = Number(n.unresolved_sizes) || 0;
    if (products > 0 && sizes > 0) {
      return `未対応の商品が${products}件・サイズが${sizes}件残っているため取り込めません。`;
    }
    if (products > 0) {
      return `未対応の商品が${products}件残っているため取り込めません。`;
    }
    if (sizes > 0) {
      return `未対応のサイズが${sizes}件残っているため取り込めません。`;
    }
    return '取り込み対象が0件のため取り込めません。';
  }

  function renderIdcodePreview() {
    const out = $('#idcode-import-result');
    if (!out) return;
    const detail = $('#idcode-detail');
    if (detail?.open) detail.close();
    if (!idcodePreview) { out.innerHTML = ''; return; }
    const p = idcodePreview;
    const n = p.counts || {};
    const errors = Array.isArray(p.errors) ? p.errors : [];
    const overflow = p.error_overflow || Math.max(0, (n.errors || 0) - errors.length);
    const errTable = errors.length
      ? `${idcodeErrorBulkBarHtml(errors)}<div class="legacy-import-scroll"><table class="legacy-import-table"><thead><tr><th>行</th><th>バーコード</th><th>顧客</th><th>KID／着用者</th><th>旧商品</th><th>サイズ</th><th>総丈</th><th>理由</th><th>操作</th></tr></thead><tbody>${
        errors.map((e) => `<tr><td>${esc((e.row ?? '') + '行目')}</td><td>${esc(e.barcode || '')}</td><td>${esc(e.customer_name || '')}</td><td>${esc(idcodeErrorKidWearer(e))}</td><td>${esc(idcodeErrorProductText(e))}</td><td>${esc(e.old_size || '')}</td><td>${esc(e.inseam || '')}</td><td>${esc(idcodeErrorReasonText(e))}</td><td>${idcodeErrorActionHtml(e)}</td></tr>`).join('')
      }</tbody></table></div>${overflow ? `<p class="muted">ほかに${overflow}件（総数 ${n.errors || 0}）</p>` : ''}`
      : '<p class="muted">ありません。</p>';
    const summaryBtn = errors.length
      ? ' <button type="button" data-idcode-error-summary>理由別件数</button>'
      : '';
    const ignoredKids = idcodeIgnoredKids();
    const ignoredBtn = ignoredKids.length
      ? ` <button type="button" data-idcode-ignored-kids>確認済みKID（${ignoredKids.length}件）</button>`
      : '';
    const inseamOverrideCount = Object.keys(idcodeInseamOverrides).length;
    const inseamBtn = inseamOverrideCount
      ? ` <button type="button" data-idcode-inseam-overrides>総丈修正済み（${inseamOverrideCount}件）</button>`
      : '';
    const groups = (p.product_groups || []).map((g) => {
      const key = idcodeGroupKey(g);
      const sizeKey = idcodeSizePrefix(g);
      const keepOld = p.keep_old_size || '__keep_old__';
      const sizes = (g.sizes || []).map((s) => {
        if (!s.needs_pick) return `<div class="muted">${esc(s.old_size || '(空)')} → ${esc(s.size || '')}</div>`;
        const rows = Array.isArray(s.rows) ? s.rows : [];
        const shown = rows.slice(0, 10);
        const rowNote = rows.length
          ? `<small class="muted">元の行：${esc(shown.join(', '))}${rows.length > 10 ? `ほか${rows.length - 10}件` : ''}</small>`
          : '';
        const sizeCount = Number(s.count);
        const count = Number.isFinite(sizeCount) ? sizeCount : (Array.isArray(s.lines) ? s.lines.length : 0);
        const selected = String(s.size ?? '');
        const sizeUnresolved = idcodeSizeNeedsPickUnresolved(g, s);
        const sizePickClass = sizeUnresolved
          ? 'legacy-import-size-pick idcode-size-pick-unresolved'
          : 'legacy-import-size-pick';
        const sizeSelectClass = sizeUnresolved ? ' class="idcode-size-pick-unresolved"' : '';
        return `<div class="${sizePickClass}"><label>${esc(s.old_size || '(空)')}
          <select data-idcode-size="${esc(sizeKey)}|${esc(s.old_size)}"${sizeSelectClass}>
            <option value="">サイズを選ぶ</option>
            ${(s.options || []).map((o) => {
              const label = o === keepOld ? '旧サイズのまま（在庫にないサイズ）' : o;
              return `<option value="${esc(o)}"${o === selected ? ' selected' : ''}>${esc(label)}</option>`;
            }).join('')}
          </select></label> <button type="button" data-idcode-size-detail="${esc(key)}" data-idcode-size-value="${esc(s.old_size)}">内訳（${count}件）</button>${rowNote}</div>`;
      }).join('');
      const kind = String(g.service_label || '').trim();
      const sizeHtml = g.excluded
        ? '<div class="muted">今回は取り込みません</div>'
        : g.is_custom
        ? '<div class="muted">Excelのサイズをそのまま取り込み（空欄は空のまま）</div>'
        : sizes;
      const siteBadge = g.site_split
        ? `<span class="idcode-site-badge">拠点: ${esc(g.site_name || '拠点未設定')}</span>`
        : '';
      const splitBtn = (!g.site_split && Number(g.site_count) >= 2)
        ? `<button type="button" data-idcode-split-site="${esc(idcodeBaseKey(g))}">拠点別に分ける</button>`
        : '';
      const mergeBtn = g.site_split
        ? `<button type="button" data-idcode-merge-site="${esc(idcodeBaseKey(g))}">まとめる</button>`
        : '';
      const productUnresolved = idcodeGroupUnresolvedProduct(g);
      const rowUnresolved = productUnresolved || idcodeGroupUnresolvedSize(g);
      const rowClass = rowUnresolved
        ? 'legacy-import-map-row idcode-map-row-unresolved'
        : 'legacy-import-map-row';
      const labelClass = productUnresolved ? ' class="idcode-map-label-unresolved"' : '';
      const displayField = idcodeDisplayNameFieldHtml(g);
      return `<div class="${rowClass}">
        <div><strong>${esc(g.customer_name)}</strong>${siteBadge}<small>${esc(g.old_product_code)} ${esc(g.old_product_name || '')}${kind ? '・' + esc(kind) : ''}・${g.count}件</small>${idcodePriceSummaryHtml(g)}</div>
        <div${labelClass}>${esc(idcodeMappingLabel(g))}</div>
        <div class="idcode-map-actions">
          <button type="button" data-idcode-product="${esc(key)}" data-idcode-cid="${g.customer_id}">商品を選ぶ</button>
          <button type="button" data-idcode-detail="${esc(key)}">内訳</button>
          ${splitBtn}${mergeBtn}
        </div>
        <div class="wide">${displayField}${sizeHtml}</div>
      </div>`;
    }).join('');
    const dirtyNotice = idcodePreviewDirty
      ? `<div class="idcode-preview-dirty">
          <p>未反映の変更があります。プレビューを更新してから取り込んでください。</p>
          <button type="button" class="primary idcode-preview-refresh-hot" id="idcode-import-refresh-top">プレビューを更新</button>
        </div>`
      : '';
    const refreshClass = idcodePreviewDirty ? ' class="primary idcode-preview-refresh-hot"' : '';
    const applyReason = idcodeApplyBlockReason(p);
    const applyReasonHtml = applyReason
      ? `<p class="idcode-apply-block-reason">${esc(applyReason)}</p>`
      : '';
    out.innerHTML = `
      <p class="legacy-import-summary">総行 ${n.rows || 0} ／ 取込 ${n.import_new || 0} ／ 更新 ${n.import_update || 0} ／ 削除 ${n.deleted || 0} ／ 衝突 ${n.skip_conflict || 0} ／ 変更なし ${n.skip_unchanged || 0} ／ 取り込まない ${n.skip_excluded || 0} ／ エラー ${n.errors || 0} ／ 未対応商品 ${n.unresolved_products || 0}・サイズ ${n.unresolved_sizes || 0} ／ 在庫にないサイズで取り込む：${n.off_master_size || 0}枚 ／ 工場フラグ変更 ${n.factory_flag_changes || 0} ／ 返却 ${n.return_to_returned || 0} ／ 未返却 ${n.return_to_unreturned || 0} ／ 貸与中 ${n.return_to_loaned || 0} ／ 再ラベル ${n.return_to_relabel || 0} ／ 廃棄 ${n.return_to_discard || 0} ／ 返却済みのため変更しない ${n.keep_closed || 0}</p>
      ${dirtyNotice}
      <h3>旧商品コードの対応</h3>
      <div class="legacy-import-map">${groups || '<p class="muted">ありません。</p>'}</div>
      <details${errors.length ? ' open' : ''}><summary>エラー行（${n.errors || 0}）${summaryBtn}${ignoredBtn}${inseamBtn}</summary>${errTable}</details>
      <div class="legacy-import-actions">
        <button type="button" class="primary" id="idcode-import-apply" ${p.can_apply && !idcodeBusy && !idcodePreviewDirty ? '' : 'disabled'}>この内容で取り込む</button>
        <button type="button" id="idcode-import-refresh"${refreshClass}>プレビューを更新</button>
        <button type="button" id="idcode-import-clear">やめる</button>
      </div>
      ${applyReasonHtml}`;
    out.querySelectorAll('[data-idcode-product]').forEach((btn) => {
      btn.addEventListener('click', () => openIdcodeProductPick(btn.getAttribute('data-idcode-product'), Number(btn.getAttribute('data-idcode-cid'))));
    });
    out.querySelectorAll('[data-idcode-detail]').forEach((btn) => {
      btn.addEventListener('click', () => openIdcodeDetail(btn.getAttribute('data-idcode-detail')));
    });
    out.querySelectorAll('[data-idcode-size-detail]').forEach((btn) => {
      btn.addEventListener('click', () => openIdcodeSizeDetail(
        btn.getAttribute('data-idcode-size-detail'),
        btn.getAttribute('data-idcode-size-value'),
      ));
    });
    out.querySelectorAll('[data-idcode-error-summary]').forEach((btn) => {
      btn.addEventListener('click', (event) => {
        event.preventDefault();
        event.stopPropagation();
        openIdcodeErrorReasonSummary();
      });
    });
    out.querySelectorAll('[data-idcode-ignored-kids]').forEach((btn) => {
      btn.addEventListener('click', (event) => {
        event.preventDefault();
        event.stopPropagation();
        openIdcodeIgnoredKidsModal();
      });
    });
    out.querySelectorAll('[data-idcode-inseam-overrides]').forEach((btn) => {
      btn.addEventListener('click', (event) => {
        event.preventDefault();
        event.stopPropagation();
        openIdcodeInseamOverridesModal();
      });
    });
    out.querySelectorAll('[data-idcode-ignore-kid]').forEach((btn) => {
      btn.addEventListener('click', () => {
        updateIdcodeIgnoredKid('add', btn.getAttribute('data-idcode-ignore-kid'));
      });
    });
    out.querySelectorAll('[data-idcode-inseam-apply]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const barcode = btn.getAttribute('data-idcode-inseam-apply');
        if (!barcode) return;
        const row = btn.closest('tr');
        const target = row?.querySelector('[data-idcode-inseam-target]')?.value === 'notes' ? 'notes' : 'inseam';
        const value = row?.querySelector('[data-idcode-inseam-value]')?.value || '';
        idcodeInseamOverrides[barcode] = { target, value };
        runIdcodePreview(true);
      });
    });
    const bulkTarget = out.querySelector('[data-idcode-inseam-bulk-target]');
    if (bulkTarget) {
      bulkTarget.addEventListener('change', () => {
        const next = bulkTarget.value === 'inseam' ? 'inseam' : 'notes';
        out.querySelectorAll('[data-idcode-inseam-target]').forEach((sel) => {
          sel.value = next;
        });
      });
    }
    out.querySelectorAll('[data-idcode-inseam-apply-all]').forEach((btn) => {
      btn.addEventListener('click', () => {
        out.querySelectorAll('[data-idcode-inseam-target]').forEach((sel) => {
          const barcode = sel.getAttribute('data-idcode-inseam-target');
          if (!barcode) return;
          const row = sel.closest('tr');
          const target = sel.value === 'notes' ? 'notes' : 'inseam';
          const value = row?.querySelector('[data-idcode-inseam-value]')?.value || '';
          idcodeInseamOverrides[barcode] = { target, value };
        });
        runIdcodePreview(true);
      });
    });
    out.querySelectorAll('[data-idcode-ignore-kid-all]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const kids = idcodeVisibleMissingKids(idcodePreview?.errors);
        if (!kids.length) return;
        if (!window.confirm(`表示中の未登録KID ${kids.length}件を除外します。よろしいですか？`)) return;
        updateIdcodeIgnoredKids(kids);
      });
    });
    out.querySelectorAll('[data-idcode-size]').forEach((sel) => {
      sel.addEventListener('change', () => {
        applyIdcodeLocalSize(sel.getAttribute('data-idcode-size'), sel.value);
      });
    });
    out.querySelectorAll('[data-idcode-split-site]').forEach((btn) => {
      btn.addEventListener('click', () => {
        splitIdcodeSiteGroup(btn.getAttribute('data-idcode-split-site'));
      });
    });
    out.querySelectorAll('[data-idcode-merge-site]').forEach((btn) => {
      btn.addEventListener('click', () => {
        mergeIdcodeSiteGroup(btn.getAttribute('data-idcode-merge-site'));
      });
    });
    out.querySelectorAll('[data-idcode-display-name]').forEach((input) => {
      input.addEventListener('input', () => {
        applyIdcodeDisplayNameEdit(
          Number(input.getAttribute('data-idcode-display-cid')),
          Number(input.getAttribute('data-idcode-display-hid')),
          input.value,
        );
      });
    });
    $('#idcode-import-apply')?.addEventListener('click', runIdcodeApply);
    $('#idcode-import-refresh')?.addEventListener('click', () => runIdcodePreview(true));
    $('#idcode-import-refresh-top')?.addEventListener('click', () => runIdcodePreview(true));
    $('#idcode-import-clear')?.addEventListener('click', () => {
      idcodePreview = null; idcodePreviewDirty = false; idcodeSplitSiteKeys = []; idcodeDisplayNameEdits = {};
      idcodeFile = null; idcodeRaw = ''; idcodeB64File = null;
      idcodeProductFile = null; idcodeProductRaw = ''; idcodeProductB64File = null;
      idcodeContractFile = null; idcodeContractRaw = ''; idcodeContractB64File = null;
      idcodeLedgerFile = null; idcodeLedgerRaw = ''; idcodeLedgerB64File = null;
      idcodeInseamOverrides = {};
      const a = $('#idcode-import-file'); if (a) a.value = '';
      const b = $('#idcode-product-file'); if (b) b.value = '';
      const c = $('#idcode-contract-file'); if (c) c.value = '';
      const d = $('#idcode-ledger-file'); if (d) d.value = '';
      renderIdcodePreview();
    });
  }

  function idcodePickContracts() {
    const group = idcodeProductGroup(idcodePickTarget);
    const service = String(group?.service_label || '');
    return (idcodePreview?.contracts || []).filter((ct) => {
      if (Number(ct.customer_id) !== Number(idcodePickCustomerId)) return false;
      if (service && String(ct.service_label || '') !== service) return false;
      return true;
    });
  }

  function idcodeSelectedContractId() {
    const raw = $('#idcode-product-pick-contract')?.value;
    const number = Number(raw);
    return Number.isInteger(number) && number > 0 ? number : 0;
  }

  function idcodeMappedContractId(group) {
    const fromGroup = Number(group?.contract_id);
    if (Number.isInteger(fromGroup) && fromGroup > 0) return fromGroup;
    const mapped = idcodePreview?.product_map?.[idcodePickTarget];
    const text = String(mapped ?? '').trim();
    if (text.includes('|')) {
      const left = text.split('|', 1)[0];
      const number = Number(left);
      if (Number.isInteger(number) && number > 0) return number;
    }
    return 0;
  }

  function fillIdcodeProductPickContracts() {
    const sel = $('#idcode-product-pick-contract');
    if (!sel) return;
    const contracts = idcodePickContracts();
    const group = idcodeProductGroup(idcodePickTarget);
    const preferred = idcodeMappedContractId(group);
    sel.innerHTML = contracts.map((ct) => {
      const kind = String(ct.service_label || ct.kind || '').trim();
      const label = kind ? (ct.name || ('契約 #' + ct.contract_id)) + '（' + kind + '）' : (ct.name || ('契約 #' + ct.contract_id));
      return `<option value="${esc(ct.contract_id)}">${esc(label)}</option>`;
    }).join('');
    if (!contracts.length) {
      sel.disabled = true;
      return;
    }
    sel.disabled = false;
    const ids = contracts.map((ct) => Number(ct.contract_id));
    sel.value = String(ids.includes(preferred) ? preferred : ids[0]);
  }

  function idcodeChoicePriceText(h) {
    const price = h?.unit_price;
    if (typeof price !== 'number' || !Number.isInteger(price)) return '';
    return idcodeYen(price);
  }

  function renderIdcodeProductPickList() {
    const host = $('#idcode-product-pick-list');
    if (!host || idcodePickCustomerId == null) return;
    const contracts = idcodePickContracts();
    if (!contracts.length) {
      host.innerHTML = '<p class="muted">この顧客に該当する有効契約がありません。</p>';
      return;
    }
    const contractId = idcodeSelectedContractId();
    const contract = contracts.find((ct) => Number(ct.contract_id) === contractId) || contracts[0];
    const products = (contract?.products || []).slice().sort(compareIdcodeChoices);
    if (!products.length) {
      host.innerHTML = '<p class="muted">この契約に登録された商品がありません。</p>';
      return;
    }
    host.innerHTML = products.map((h) => {
      const price = idcodeChoicePriceText(h);
      const text = idcodeChoiceText(h) + (price ? ' ／ ' + price : '');
      return `<button type="button" data-idcode-hid="${esc(idcodeChoiceToken(h))}" data-idcode-contract="${esc(contract.contract_id)}">${esc(text)}</button>`;
    }).join('');
  }

  const IDCODE_SITE_SEP = '@@site@@';

  function idcodeBaseKey(g) {
    if (g?.base_key) return String(g.base_key);
    const service = String(g?.service_label || '');
    const code = String(g?.old_product_code ?? '');
    return service
      ? String(g.customer_id) + '|' + service + '|' + code
      : String(g.customer_id) + '|' + code;
  }

  function idcodeGroupKey(g) {
    const base = idcodeBaseKey(g);
    if (g?.site_split) return base + IDCODE_SITE_SEP + String(g.site_id || '');
    return base;
  }

  function idcodeSizePrefix(g) {
    const code = String(g?.old_product_code ?? '');
    if (g?.site_split) {
      return String(g.customer_id) + '|' + code + IDCODE_SITE_SEP + String(g.site_id || '');
    }
    return String(g.customer_id) + '|' + code;
  }

  function compareIdcodeChoices(a, b) {
    const customRank = (h) => (h?.is_custom ? 1 : 0);
    if (customRank(a) !== customRank(b)) return customRank(a) - customRank(b);
    const text = (v) => String(v || '');
    const num = (v) => Number(v) || 0;
    const processing = (h) => text(h.embroidery ?? h.processing);
    const keys = [
      [text(a.code), text(b.code)],
      [text(a.name), text(b.name)],
      [text(a.color), text(b.color)],
      [processing(a), processing(b)],
      [num(a.customer_product_id ?? a.id), num(b.customer_product_id ?? b.id)],
    ];
    for (const [left, right] of keys) {
      if (left < right) return -1;
      if (left > right) return 1;
    }
    return 0;
  }

  function idcodeChoiceParts(h) {
    return [
      String(h?.code || '').trim(),
      String(h?.name || '').trim(),
      String(h?.color || '').trim(),
      String(h?.embroidery ?? h?.processing ?? '').trim(),
    ].filter(Boolean);
  }

  function idcodeChoiceToken(h) {
    const key = String(h?.custom_item_key || '').trim();
    if (h?.is_custom && key.startsWith('cl:')) return key;
    const id = h?.customer_product_id ?? h?.id;
    return id == null ? '' : String(id);
  }

  function idcodePickValue(raw) {
    const text = String(raw || '').trim();
    if (text.startsWith('cl:') && text.length > 3) return text;
    const number = Number(text);
    return Number.isInteger(number) && number > 0 ? number : '';
  }

  function idcodeChoiceText(h) {
    if (h?.is_custom) {
      const name = String(h.display_name || h.name || h.label || '').trim();
      return name ? 'CL品目（在庫に紐づかない） ／ ' + name : 'CL品目（在庫に紐づかない）';
    }
    const parts = idcodeChoiceParts(h);
    if (parts.length) return parts.join(' ／ ');
    return String(h?.label || h?.name || '').trim();
  }

  function idcodeContractName(contractId, customerId) {
    const found = (idcodePreview?.contracts || []).find((ct) =>
      Number(ct.contract_id) === Number(contractId)
      && (customerId == null || Number(ct.customer_id) === Number(customerId))
    );
    return String(found?.name || '').trim();
  }

  function idcodeDisplayNameKey(customerId, hid) {
    return String(customerId) + '|' + String(hid);
  }

  function idcodeStockProductName(hid, customerId) {
    const handle = (catalog.handles || []).find((h) =>
      Number(h.id) === Number(hid) && (customerId == null || Number(h.customer_id) === Number(customerId))
    ) || (idcodePreview?.handles || []).find((h) =>
      Number(h.customer_product_id ?? h.id) === Number(hid)
      && (customerId == null || Number(h.customer_id) === Number(customerId))
    );
    const pid = handle?.product_id;
    const product = (catalog.products || []).find((p) => Number(p.id) === Number(pid));
    return String(product?.name || handle?.name || '').trim();
  }

  function idcodeInitialDisplayName(customerId, hid) {
    const shared = sharedProductDisplayName(hid, customerId);
    if (shared) return shared;
    const previewMaps = idcodePreview?.customerProductDisplay;
    if (previewMaps) {
      const fromPreview = lookupDisplayMap(previewMaps, hid, customerId);
      if (fromPreview) return fromPreview;
    }
    return fallbackProductDisplayName(hid, customerId);
  }

  function idcodeCurrentDisplayName(customerId, hid) {
    const key = idcodeDisplayNameKey(customerId, hid);
    if (Object.prototype.hasOwnProperty.call(idcodeDisplayNameEdits, key)) {
      return idcodeDisplayNameEdits[key];
    }
    return idcodeInitialDisplayName(customerId, hid);
  }

  function idcodeDisplayNameFieldHtml(g) {
    if (!g || g.excluded || g.is_custom) return '';
    const hid = Number(g.customer_product_id);
    if (!hid) return '';
    const value = idcodeCurrentDisplayName(g.customer_id, hid);
    const placeholder = idcodeStockProductName(hid, g.customer_id) || '在庫の商品名';
    return `<label class="idcode-display-name">表示名（ユニフォーム管理・WEB依頼共通）
      <input type="text" maxlength="100" data-idcode-display-name="${esc(idcodeDisplayNameKey(g.customer_id, hid))}" data-idcode-display-cid="${esc(g.customer_id)}" data-idcode-display-hid="${esc(hid)}" value="${esc(value)}" placeholder="${esc(placeholder)}">
    </label>`;
  }

  function applyIdcodeDisplayNameEdit(customerId, hid, value) {
    if (!customerId || !hid) return;
    const key = idcodeDisplayNameKey(customerId, hid);
    idcodeDisplayNameEdits[key] = String(value ?? '');
    document.querySelectorAll(`[data-idcode-display-name="${key}"]`).forEach((input) => {
      if (input.value !== idcodeDisplayNameEdits[key]) input.value = idcodeDisplayNameEdits[key];
    });
    idcodePreviewDirty = true;
    const apply = $('#idcode-import-apply');
    if (apply) apply.disabled = true;
    const refresh = $('#idcode-import-refresh');
    if (refresh) refresh.classList.add('primary', 'idcode-preview-refresh-hot');
    if (!document.querySelector('.idcode-preview-dirty')) {
      const host = $('#idcode-import-result');
      const summary = host?.querySelector('.legacy-import-summary');
      if (summary) {
        summary.insertAdjacentHTML('afterend', `<div class="idcode-preview-dirty">
          <p>未反映の変更があります。プレビューを更新してから取り込んでください。</p>
          <button type="button" class="primary idcode-preview-refresh-hot" id="idcode-import-refresh-top">プレビューを更新</button>
        </div>`);
        $('#idcode-import-refresh-top')?.addEventListener('click', () => runIdcodePreview(true));
      }
    }
  }

  function idcodeDisplayNamesPayload() {
    const nested = {};
    const seen = new Set();
    for (const group of (idcodePreview?.product_groups || [])) {
      if (group?.excluded || group?.is_custom) continue;
      const hid = Number(group.customer_product_id);
      const cid = Number(group.customer_id);
      if (!hid || !cid) continue;
      const key = idcodeDisplayNameKey(cid, hid);
      if (seen.has(key)) continue;
      seen.add(key);
      nested[String(cid)] = nested[String(cid)] || {};
      nested[String(cid)][String(hid)] = idcodeCurrentDisplayName(cid, hid);
    }
    return nested;
  }

  function rememberSavedIdcodeDisplayNames(nested) {
    if (!nested || typeof nested !== 'object') return;
    catalog.customerProductDisplay = catalog.customerProductDisplay || {};
    Object.keys(nested).forEach((cid) => {
      const bucket = nested[cid] || {};
      catalog.customerProductDisplay[String(cid)] = catalog.customerProductDisplay[String(cid)] || {};
      Object.keys(bucket).forEach((hid) => {
        const name = String(bucket[hid] || '').trim();
        if (name) catalog.customerProductDisplay[String(cid)][String(hid)] = name;
        else delete catalog.customerProductDisplay[String(cid)][String(hid)];
      });
    });
  }

  function idcodeMappingLabel(g) {
    if (g?.excluded) return '取り込まない';
    let product = '';
    if (g?.is_custom) {
      const key = String(g.custom_item_key || '');
      const found = (idcodePreview?.handles || []).find((h) =>
        h.is_custom && String(h.custom_item_key || '') === key
        && Number(h.customer_id) === Number(g.customer_id)
      );
      if (found) product = idcodeChoiceText(found);
      else product = g.selected_label || '';
    } else {
      const hid = Number(g?.customer_product_id);
      if (hid) {
        const found = (idcodePreview?.handles || []).find((h) =>
          Number(h.customer_id) === Number(g.customer_id)
          && Number(h.customer_product_id ?? h.id) === hid
        );
        if (found) product = idcodeChoiceText(found);
      }
    }
    if (!product) product = String(g?.selected_label || '').trim();
    if (!product) return '未選択';
    const contractId = Number(g?.contract_id);
    if (Number.isInteger(contractId) && contractId > 0) {
      const name = idcodeContractName(contractId, g.customer_id);
      if (name && !product.startsWith(name + ' ／ ')) return name + ' ／ ' + product;
    }
    return product;
  }

  function idcodeProductGroup(mapKey) {
    const key = String(mapKey ?? '');
    return (idcodePreview?.product_groups || []).find((g) => idcodeGroupKey(g) === key) || null;
  }

  function clearIdcodeGroupSizeMap(mapKey) {
    const group = idcodeProductGroup(mapKey);
    if (!group || !idcodePreview) return;
    const prefix = group.site_split
      ? `${idcodeSizePrefix(group)}|`
      : `${group.customer_id}|${group.old_product_code}|`;
    const sizeMap = idcodePreview.size_map || {};
    Object.keys(sizeMap).forEach((key) => {
      if (String(key).startsWith(prefix)) delete sizeMap[key];
    });
    idcodePreview.size_map = sizeMap;
  }

  function idcodeProductPickTargetText(g) {
    if (!g) return '';
    const code = String(g.old_product_code ?? '');
    const productName = String(g.old_product_name ?? '').trim();
    const codePart = productName ? code + ' ' + productName : code;
    const kind = String(g.service_label || '').trim();
    const count = Number(g.count);
    const sitePart = g.site_split ? ' ／ 拠点: ' + (g.site_name || '拠点未設定') : '';
    const lines = ['対象：' + (g.customer_name ?? '') + ' ／ ' + codePart + (kind ? '・' + kind : '') + sitePart + '・' + (Number.isFinite(count) ? count : 0) + '件'];
    const selected = String(g.selected_label ?? '').trim();
    if (selected) lines.push('現在：' + selected);
    return lines.join('\n');
  }

  function showIdcodeProductPickTarget(mapKey) {
    const el = $('#idcode-product-pick-target');
    if (!el) return;
    el.textContent = idcodeProductPickTargetText(idcodeProductGroup(mapKey));
  }

  function openIdcodeProductPick(mapKey, customerId) {
    idcodePickTarget = mapKey;
    idcodePickCustomerId = customerId;
    const dlg = $('#idcode-product-pick');
    if (!dlg) return;
    showIdcodeProductPickTarget(mapKey);
    fillIdcodeProductPickContracts();
    renderIdcodeProductPickList();
    if (!dlg.open) dlg.showModal();
  }

  async function fileToB64(file) {
    const buf = await file.arrayBuffer();
    let binary = '';
    const bytes = new Uint8Array(buf);
    for (let i = 0; i < bytes.length; i++) binary += String.fromCharCode(bytes[i]);
    return btoa(binary);
  }

  async function cachedIdcodeB64(file, currentFile, currentRaw) {
    if (!file) return { file: currentFile, raw: currentRaw || '' };
    if (currentFile === file && currentRaw) return { file: currentFile, raw: currentRaw };
    return { file, raw: await fileToB64(file) };
  }

  function idcodeFindChoice(contractId, token) {
    const wanted = String(token ?? '');
    const contracts = idcodePreview?.contracts || [];
    const contract = contracts.find((ct) => Number(ct.contract_id) === Number(contractId));
    const fromContract = (contract?.products || []).find((h) => String(idcodeChoiceToken(h)) === wanted);
    if (fromContract) return fromContract;
    return (idcodePreview?.handles || []).find((h) => {
      if (h?.is_custom) return String(h.custom_item_key || '') === wanted;
      return String(h.customer_product_id ?? h.id ?? '') === wanted;
    }) || null;
  }

  function applyIdcodeLocalSkip(mapKey) {
    const group = idcodeProductGroup(mapKey);
    if (!group) return;
    group.excluded = true;
    group.is_custom = false;
    group.custom_item_key = '';
    group.customer_product_id = null;
    delete group.contract_id;
    group.selected_label = '取り込まない';
    group.sizes = [];
  }

  function applyIdcodeLocalProduct(mapKey, contractId, productId) {
    const group = idcodeProductGroup(mapKey);
    if (!group) return;
    const token = String(productId ?? '');
    const choice = idcodeFindChoice(contractId, token);
    const custom = !!(choice?.is_custom || token.startsWith('cl:'));
    group.excluded = false;
    group.is_custom = custom;
    group.custom_item_key = custom ? String(choice?.custom_item_key || token) : '';
    group.customer_product_id = custom ? 0 : (Number(productId) || 0);
    if (Number.isInteger(Number(contractId)) && Number(contractId) > 0) group.contract_id = Number(contractId);
    else delete group.contract_id;
    group.selected_label = choice ? idcodeChoiceText(choice) : String(group.selected_label || '');
  }

  function applyIdcodeLocalSize(sizeKey, value) {
    if (!idcodePreview) return;
    const key = String(sizeKey || '');
    idcodePreview.size_map = idcodePreview.size_map || {};
    idcodePreview.size_map[key] = value;
    const last = key.lastIndexOf('|');
    if (last > 0) {
      const prefix = key.slice(0, last);
      const oldSize = key.slice(last + 1);
      const sep = prefix.indexOf('|');
      const cid = sep >= 0 ? prefix.slice(0, sep) : prefix;
      const codePart = sep >= 0 ? prefix.slice(sep + 1) : '';
      const siteSep = codePart.indexOf(IDCODE_SITE_SEP);
      const code = siteSep >= 0 ? codePart.slice(0, siteSep) : codePart;
      const siteId = siteSep >= 0 ? codePart.slice(siteSep + IDCODE_SITE_SEP.length) : null;
      for (const group of (idcodePreview.product_groups || [])) {
        if (String(group.customer_id) !== String(cid) || String(group.old_product_code) !== String(code)) continue;
        if (siteId != null) {
          if (!group.site_split || String(group.site_id || '') !== String(siteId)) continue;
        } else if (group.site_split) {
          continue;
        }
        const row = (group.sizes || []).find((item) => String(item?.old_size ?? '') === oldSize);
        if (row) row.size = value;
      }
    }
    idcodePreviewDirty = true;
    renderIdcodePreview();
  }

  function markIdcodePreviewDirty() {
    idcodePreviewDirty = true;
    renderIdcodePreview();
  }

  function currentIdcodeSplitSiteKeys() {
    return Array.isArray(idcodeSplitSiteKeys) ? idcodeSplitSiteKeys.slice() : [];
  }

  function stripIdcodeSiteMapKeys(baseKey) {
    if (!idcodePreview) return;
    const marker = String(baseKey || '') + IDCODE_SITE_SEP;
    const productMap = idcodePreview.product_map || {};
    Object.keys(productMap).forEach((key) => {
      if (String(key).startsWith(marker)) delete productMap[key];
    });
    idcodePreview.product_map = productMap;
    const group = (idcodePreview.product_groups || []).find((g) => idcodeBaseKey(g) === String(baseKey || ''));
    if (!group) return;
    const sizePrefix = String(group.customer_id) + '|' + String(group.old_product_code) + IDCODE_SITE_SEP;
    const sizeMap = idcodePreview.size_map || {};
    Object.keys(sizeMap).forEach((key) => {
      if (String(key).startsWith(sizePrefix)) delete sizeMap[key];
    });
    idcodePreview.size_map = sizeMap;
  }

  async function splitIdcodeSiteGroup(baseKey) {
    const key = String(baseKey || '');
    if (!key) return;
    const next = new Set(currentIdcodeSplitSiteKeys());
    next.add(key);
    idcodeSplitSiteKeys = [...next];
    await runIdcodePreview(true);
  }

  async function mergeIdcodeSiteGroup(baseKey) {
    const key = String(baseKey || '');
    if (!key) return;
    idcodeSplitSiteKeys = currentIdcodeSplitSiteKeys().filter((item) => item !== key);
    stripIdcodeSiteMapKeys(key);
    await runIdcodePreview(true);
  }

  function idcodeCacheMiss(result) {
    return !!(result && result.cache_miss);
  }

  function setIdcodeImportControl(selector, disabled, label) {
    const btn = $(selector);
    if (!btn) return;
    btn.disabled = !!disabled;
    if (label != null) btn.textContent = label;
  }

  function markIdcodePreviewBusyButtons() {
    setIdcodeImportControl('#idcode-import-preview', true, 'プレビュー作成中…');
    setIdcodeImportControl('#idcode-import-refresh', true, '更新中…');
    setIdcodeImportControl('#idcode-import-refresh-top', true, '更新中…');
    setIdcodeImportControl('#idcode-import-apply', true);
    setIdcodeImportControl('#idcode-import-clear', true);
  }

  function markIdcodeApplyBusyButtons() {
    setIdcodeImportControl('#idcode-import-apply', true, '取り込み中…');
    setIdcodeImportControl('#idcode-import-preview', true);
    setIdcodeImportControl('#idcode-import-refresh', true);
    setIdcodeImportControl('#idcode-import-refresh-top', true);
    setIdcodeImportControl('#idcode-import-clear', true);
  }

  function restoreIdcodeBusyButtons() {
    setIdcodeImportControl('#idcode-import-preview', false, 'プレビュー');
    setIdcodeImportControl('#idcode-import-refresh', false, 'プレビューを更新');
    setIdcodeImportControl('#idcode-import-refresh-top', false, 'プレビューを更新');
    const apply = $('#idcode-import-apply');
    if (apply) {
      apply.textContent = 'この内容で取り込む';
      apply.disabled = !(idcodePreview && idcodePreview.can_apply && !idcodePreviewDirty && !idcodeBusy);
    }
    setIdcodeImportControl('#idcode-import-clear', false);
  }

  async function runIdcodePreview(reuseMap) {
    if (idcodeBusy) return;
    try {
      if (!idcodeFile && !idcodePreview) throw Error('識別コードマスタを選んでください。');
      if (idcodeFile && idcodeFile.size > 15000000) throw Error('識別コードマスタは15MB以下にしてください。');
      idcodeBusy = true;
      markIdcodePreviewBusyButtons();
      const cachedFile = await cachedIdcodeB64(idcodeFile, idcodeB64File, idcodeRaw);
      idcodeB64File = cachedFile.file;
      idcodeRaw = cachedFile.raw;
      const cachedProduct = await cachedIdcodeB64(idcodeProductFile, idcodeProductB64File, idcodeProductRaw);
      idcodeProductB64File = cachedProduct.file;
      idcodeProductRaw = cachedProduct.raw;
      const cachedContract = await cachedIdcodeB64(idcodeContractFile, idcodeContractB64File, idcodeContractRaw);
      idcodeContractB64File = cachedContract.file;
      idcodeContractRaw = cachedContract.raw;
      const cachedLedger = await cachedIdcodeB64(idcodeLedgerFile, idcodeLedgerB64File, idcodeLedgerRaw);
      idcodeLedgerB64File = cachedLedger.file;
      idcodeLedgerRaw = cachedLedger.raw;
      const keptRaw = idcodeRaw || idcodePreview?._raw || '';
      const keptName = idcodeFile?.name || idcodePreview?._name || 'idcode.xlsx';
      const keptProductRaw = idcodeProductRaw || idcodePreview?._productRaw || '';
      const keptProductName = idcodeProductFile?.name || idcodePreview?._productName || '';
      const keptContractRaw = idcodeContractRaw || idcodePreview?._contractRaw || '';
      const keptContractName = idcodeContractFile?.name || idcodePreview?._contractName || '';
      const keptLedgerRaw = idcodeLedgerRaw || idcodePreview?._ledgerRaw || '';
      const keptLedgerName = idcodeLedgerFile?.name || idcodePreview?._ledgerName || '';
      const body = {
        file: keptRaw,
        filename: keptName,
        product_file: keptProductRaw,
        product_filename: keptProductName,
        contract_file: keptContractRaw,
        contract_filename: keptContractName,
        ledger_file: keptLedgerRaw,
        ledger_filename: keptLedgerName,
        inseam_overrides: idcodeInseamOverrides,
      };
      if (reuseMap) {
        body.save_maps = true;
        body.split_site_keys = currentIdcodeSplitSiteKeys();
        body.display_names = idcodeDisplayNamesPayload();
      }
      if (reuseMap && idcodePreview) {
        body.product_map = idcodePreview.product_map || {};
        body.size_map = idcodePreview.size_map || {};
      }
      let result;
      if (reuseMap && idcodePreview?.file_hash) {
        const hashBody = {
          ...body,
          file: '',
          product_file: '',
          contract_file: '',
          ledger_file: '',
          file_hash: idcodePreview.file_hash,
          product_file_hash: idcodePreview.product_file_hash || '',
          contract_file_hash: idcodePreview.contract_file_hash || '',
          ledger_file_hash: idcodePreview.ledger_file_hash || '',
        };
        result = await api('/api/rental/idcode_import_preview', hashBody);
        if (idcodeCacheMiss(result)) {
          result = await api('/api/rental/idcode_import_preview', body);
        }
      } else {
        result = await api('/api/rental/idcode_import_preview', body);
      }
      if (idcodeCacheMiss(result)) throw Error('プレビュー用のファイルキャッシュが見つかりません。もう一度プレビューしてください。');
      idcodePreview = result;
      if (reuseMap) {
        rememberSavedIdcodeDisplayNames(body.display_names);
        if (result.customerProductDisplay) catalog.customerProductDisplay = result.customerProductDisplay;
        idcodeDisplayNameEdits = {};
      }
      idcodeSplitSiteKeys = Array.isArray(result.split_site_keys) ? result.split_site_keys.slice() : [];
      idcodePreview._raw = keptRaw;
      idcodePreview._name = keptName;
      idcodePreview._productRaw = keptProductRaw;
      idcodePreview._productName = keptProductName;
      idcodePreview._contractRaw = keptContractRaw;
      idcodePreview._contractName = keptContractName;
      idcodePreview._ledgerRaw = keptLedgerRaw;
      idcodePreview._ledgerName = keptLedgerName;
      idcodePreviewDirty = false;
      idcodeBusy = false;
      renderIdcodePreview();
    } catch (err) {
      idcodePreview = null;
      idcodePreviewDirty = false;
      idcodeSplitSiteKeys = [];
      idcodeBusy = false;
      renderIdcodePreview();
      error(err);
    } finally {
      idcodeBusy = false;
      restoreIdcodeBusyButtons();
    }
  }

  async function runIdcodeApply() {
    if (idcodeBusy || !idcodePreview || idcodePreviewDirty) return;
    const n = idcodePreview.counts || {};
    idcodeBusy = true;
    markIdcodeApplyBusyButtons();
    try {
      const result = await api('/api/rental/idcode_import', {
        confirm: true,
        file: idcodePreview._raw,
        filename: idcodePreview._name,
        product_file: idcodePreview._productRaw || '',
        product_filename: idcodePreview._productName || '',
        contract_file: idcodePreview._contractRaw || '',
        contract_filename: idcodePreview._contractName || '',
        file_hash: idcodePreview.file_hash,
        product_file_hash: idcodePreview.product_file_hash || '',
        contract_file_hash: idcodePreview.contract_file_hash || '',
        product_map: idcodePreview.product_map || {},
        size_map: idcodePreview.size_map || {},
        display_names: idcodeDisplayNamesPayload(),
        split_site_keys: currentIdcodeSplitSiteKeys(),
        inseam_overrides: idcodeInseamOverrides,
        expected: { import_new: n.import_new || 0, import_update: n.import_update || 0, errors: n.errors || 0 }
      });
      notice('識別コードを取り込みました（' + (result.saved || 0) + '件）。');
      idcodePreview = null;
      idcodePreviewDirty = false;
      idcodeSplitSiteKeys = [];
      renderIdcodePreview();
      await refresh();
    } catch (err) {
      error(err);
    } finally {
      idcodeBusy = false;
      renderIdcodePreview();
      restoreIdcodeBusyButtons();
    }
  }

  function syncWearerResetRun() {
    const run = $('#wearer-reset-run');
    if (!run) return;
    run.disabled = wearerResetBusy || ($('#wearer-reset-confirm')?.value || '') !== '全消去';
  }

  async function runWearerReset() {
    if (wearerResetBusy) return;
    if (($('#wearer-reset-confirm')?.value || '') !== '全消去') return;
    wearerResetBusy = true;
    syncWearerResetRun();
    try {
      const result = await api('/api/rental/reset_wearers_units', { confirm: '全消去' });
      $('#wearer-reset-dialog')?.close();
      const input = $('#wearer-reset-confirm');
      if (input) input.value = '';
      legacyPreview = null;
      idcodePreview = null;
      idcodePreviewDirty = false;
      idcodeSplitSiteKeys = [];
      renderLegacyPreview();
      renderIdcodePreview();
      const d = result.deleted || {};
      await refresh();
      notice('着用者' + (d.wearers || 0) + '件、個体' + (d.units || 0) + '件、貸与' + (d.loans || 0) + '件を消去しました。');
    } catch (e) {
      notice(e.message || '消去できませんでした。');
    } finally {
      wearerResetBusy = false;
      syncWearerResetRun();
    }
  }

  $('#wearer-reset-open')?.addEventListener('click', () => {
    const input = $('#wearer-reset-confirm');
    if (input) input.value = '';
    wearerResetBusy = false;
    syncWearerResetRun();
    $('#wearer-reset-dialog')?.showModal();
    input?.focus();
  });
  $('#wearer-reset-close')?.addEventListener('click', () => $('#wearer-reset-dialog')?.close());
  $('#wearer-reset-confirm')?.addEventListener('input', syncWearerResetRun);
  $('#wearer-reset-confirm')?.addEventListener('keydown', (e) => {
    if (e.key !== 'Enter' || e.isComposing) return;
    if ($('#wearer-reset-run')?.disabled) return;
    e.preventDefault();
    runWearerReset();
  });
  $('#wearer-reset-run')?.addEventListener('click', runWearerReset);

  $('#idcode-import-file')?.addEventListener('change', () => {
    idcodeFile = $('#idcode-import-file').files?.[0] || null;
    idcodeRaw = ''; idcodeB64File = null; idcodePreview = null; idcodePreviewDirty = false; idcodeSplitSiteKeys = [];
    idcodeInseamOverrides = {}; renderIdcodePreview();
  });
  $('#idcode-product-file')?.addEventListener('change', () => {
    idcodeProductFile = $('#idcode-product-file').files?.[0] || null;
    idcodeProductRaw = ''; idcodeProductB64File = null; idcodePreview = null; idcodePreviewDirty = false; idcodeSplitSiteKeys = [];
    idcodeInseamOverrides = {}; renderIdcodePreview();
  });
  $('#idcode-contract-file')?.addEventListener('change', () => {
    idcodeContractFile = $('#idcode-contract-file').files?.[0] || null;
    idcodeContractRaw = ''; idcodeContractB64File = null; idcodePreview = null; idcodePreviewDirty = false; idcodeSplitSiteKeys = [];
    idcodeInseamOverrides = {}; renderIdcodePreview();
  });
  $('#idcode-ledger-file')?.addEventListener('change', () => {
    idcodeLedgerFile = $('#idcode-ledger-file').files?.[0] || null;
    idcodeLedgerRaw = ''; idcodeLedgerB64File = null; idcodePreview = null; idcodePreviewDirty = false; idcodeSplitSiteKeys = [];
    idcodeInseamOverrides = {}; renderIdcodePreview();
  });
  $('#idcode-detail-close')?.addEventListener('click', () => $('#idcode-detail')?.close());
  $('#idcode-skipped-open')?.addEventListener('click', () => {
    openIdcodeSkippedDialog().catch(error);
  });
  $('#idcode-skipped-close')?.addEventListener('click', () => $('#idcode-skipped-dialog')?.close());
  $('#idcode-skipped-search')?.addEventListener('input', (e) => {
    if (e.isComposing) return;
    clearTimeout(idcodeSkippedTimer);
    idcodeSkippedTimer = setTimeout(() => {
      const q = $('#idcode-skipped-search')?.value || '';
      loadIdcodeSkippedDialog(q).catch(error);
    }, 250);
  });
  $('#idcode-skipped-customer')?.addEventListener('change', () => {
    renderIdcodeSkippedRows(idcodeSkippedDialogRows);
  });
  $('#idcode-import-preview')?.addEventListener('click', () => runIdcodePreview(false));
  $('#idcode-product-pick')?.addEventListener('close', () => {
    const el = $('#idcode-product-pick-target');
    if (el) el.textContent = '';
  });
  $('#idcode-product-pick-close')?.addEventListener('click', () => {
    idcodePickTarget = null;
    idcodePickCustomerId = null;
    $('#idcode-product-pick')?.close();
  });
  $('#idcode-product-pick-contract')?.addEventListener('change', renderIdcodeProductPickList);
  $('#idcode-product-pick-skip')?.addEventListener('click', () => {
    if (!idcodePickTarget || !idcodePreview) return;
    if (!$('#idcode-product-pick')?.open) return;
    idcodePreview.product_map = idcodePreview.product_map || {};
    idcodePreview.product_map[idcodePickTarget] = '__skip__';
    clearIdcodeGroupSizeMap(idcodePickTarget);
    applyIdcodeLocalSkip(idcodePickTarget);
    idcodePickTarget = null;
    idcodePickCustomerId = null;
    $('#idcode-product-pick')?.close();
    markIdcodePreviewDirty();
  });
  document.addEventListener('click', (e) => {
    const btn = e.target?.closest?.('[data-idcode-hid]');
    if (!btn || !idcodePickTarget || !idcodePreview) return;
    if (!$('#idcode-product-pick')?.open) return;
    idcodePreview.product_map = idcodePreview.product_map || {};
    const productId = idcodePickValue(btn.getAttribute('data-idcode-hid'));
    const contractId = Number(btn.getAttribute('data-idcode-contract') || idcodeSelectedContractId());
    if (productId && Number.isInteger(contractId) && contractId > 0) {
      idcodePreview.product_map[idcodePickTarget] = String(contractId) + '|' + String(productId);
    } else if (productId) {
      idcodePreview.product_map[idcodePickTarget] = productId;
    }
    clearIdcodeGroupSizeMap(idcodePickTarget);
    applyIdcodeLocalProduct(idcodePickTarget, contractId, productId);
    idcodePickTarget = null;
    idcodePickCustomerId = null;
    $('#idcode-product-pick')?.close();
    markIdcodePreviewDirty();
  });

  $('#exchange-pending-open')?.addEventListener('click', () => {
    const dlg = $('#exchange-pending-dialog');
    if (!dlg) return;
    if (typeof dlg.showModal === 'function') dlg.showModal();
    else dlg.setAttribute('open', '');
  });
  $('#exchange-pending-close')?.addEventListener('click', () => {
    const dlg = $('#exchange-pending-dialog');
    if (dlg?.open) dlg.close();
  });
  $('#exchange-pending-rows')?.addEventListener('click', (event) => {
    const tr = event.target.closest('[data-exchange-id]');
    if (!tr) return;
    const row = exchangePendingRows.find((item) => String(item.id) === String(tr.getAttribute('data-exchange-id')));
    if (row) openExchangeIssue(row).catch(error);
  });

  bindStructureHeight();
  if (rentalEmbedded()) {
    document.documentElement.dataset.rentalEmbed = '1';
    document.addEventListener('click', (event) => {
      const link = event.target.closest('a[href]');
      if (!link || event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      const href = link.getAttribute('href') || '';
      if (!href.startsWith('/rental')) return;
      const next = withRentalEmbed(href);
      if (next !== href) link.setAttribute('href', next);
    }, true);
    notifyDeskEmbedNav();
  }
  loadCatalog().catch(error);
})();
