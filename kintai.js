/* マーク管理画面。権限は mark_kintai、または管理者チェック（manage/overview）。主管理者は常に可。 */
(function () {
  const EMP = { regular: '社員', contract: '契約', part: 'パート' };
  let pack = null;
  let chosenYear = 0;
  let pinnedPersonId = null;
  let dailyYm = '';
  let lastDaily = null;
  let lastImportSummary = null;
  let peopleFilter = 'all'; // all | active | retired
  // 出勤簿（個人）の列。累計・残数・起算日・給与などは集計ルール未定のため空欄。
  const PERSON_COLUMNS = [
    '月', '出勤日数', '休日数', '累計休日数', '年間休日残数', '有給取得日数', '有給累計取得日数', '有給残数',
    '有給休暇起算日', '普通勤務時間', '残業時間', '勤務時間計', '通常勤務給与', '残業給', '有給付与日数', '有給失効日数', 'その他休暇等', '備考',
  ];
  // 月別集計（全員合計）。給与列は未集計。
  const SUMMARY_COLUMNS = [
    '月', '普通勤務時間（時間:分）', '残業時間（時間:分）', '勤務時間計（時間:分）', '通常勤務給与（円）', '残業給与（円）', '給与計（円）',
  ];
  try {
    const raw = sessionStorage.getItem('kintaiLastImportSummary');
    if (raw) lastImportSummary = JSON.parse(raw);
  } catch (e) { lastImportSummary = null; }

  function $(sel, root) { return (root || document).querySelector(sel); }

  function bindLabelBilling() {
    const form = $('#kintailabelbillingform');
    if (!form) return;
    const month = $('#kintailabelbillingmonth');
    const branches = $('#kintailabelbillingbranch');
    const table = $('#kintailabelbillingtable');
    const body = table.querySelector('tbody');
    const foot = table.tFoot || table.createTFoot();
    const status = $('#kintailabelbillingstatus');
    const total = $('#kintailabelbillingtotal');
    const downloads = form.querySelectorAll('button[type=submit]');
    const save = $('#kintailabelbillingsave');
    const drafts = new Map();
    const unsaved = new Set();
    const number = new Intl.NumberFormat('ja-JP');
    let grid = null;
    let request = 0;
    let downloading = false;
    let saving = false;

    const amount = raw => {
      const digits = raw.trim().replace(/[０-９]/g, digit => digit.normalize('NFKC'));
      return digits === '' ? null : /^\d{1,9}$/.test(digits) ? Number(digits) : NaN;
    };
    const valueOf = (entry, price) => (amount(entry?.quantity || '') ?? 0) * price + (amount(entry?.shipping || '') ?? 0);

    function syncButtons() {
      downloads.forEach(button => { button.disabled = !grid || downloading; });
      save.disabled = !grid || saving || !unsaved.has(grid.ym);
    }

    function entriesFor(target, branch = null) {
      const entries = [...target.entries.values()].filter(entry => !branch || entry.branch === branch).map(entry => ({
        ...entry, quantity: amount(entry.quantity), shipping: amount(entry.shipping),
      }));
      const invalid = entries.find(entry => Number.isNaN(entry.quantity) || Number.isNaN(entry.shipping));
      if (invalid) {
        throw Error(`${invalid.branch}支店の${invalid.day}日：枚数と送料は0以上、9桁以内の整数を入力してください。`);
      }
      return entries;
    }

    function refreshAmounts() {
      let sum = 0;
      const qty = {};
      let shipping = 0;
      for (const row of body.rows) {
        const entry = grid.entries.get(row.dataset.key);
        const value = valueOf(entry, Number(row.dataset.price));
        row.lastElementChild.textContent = Number.isNaN(value) ? '—' : number.format(value);
        sum += value;
        const kind = row.dataset.kind;
        qty[kind] = (qty[kind] ?? 0) + (amount(entry?.quantity || '') ?? 0);
        shipping += amount(entry?.shipping || '') ?? 0;
      }
      total.textContent = Number.isNaN(sum) ? '入力を確認' : `${number.format(sum)} 円`;
      const fmt = n => Number.isNaN(n) ? '—' : number.format(n);
      for (const cell of foot.querySelectorAll('[data-total^="qty-"]')) {
        cell.textContent = fmt(qty[cell.dataset.total.slice(4)] ?? 0);
      }
      const shipCell = foot.querySelector('[data-total="shipping"]');
      const amountCell = foot.querySelector('[data-total="amount"]');
      if (shipCell) shipCell.textContent = fmt(shipping);
      if (amountCell) amountCell.textContent = fmt(sum);
    }

    function render() {
      const branch = grid?.data.branches.find(item => item.name === branches.value);
      if (!branch) return;
      body.innerHTML = grid.data.days.map((weekday, index) => branch.sizes.map(([size, price], kind) => {
        const day = index + 1;
        const key = `${branch.name}:${day}:${kind}`;
        const entry = grid.entries.get(key);
        const input = (field, label, attrs) =>
          `<input type="text" data-field="${field}" aria-label="${day}日 ${label}" value="${esc(entry?.[field] || '')}" ${attrs}>`;
        return `<tr data-key="${key}" data-day="${day}" data-kind="${kind}" data-price="${price}">
          ${kind === 0 ? `<td>${day}</td><td>${weekday}</td><td rowspan="2" style="vertical-align:middle">${input('details', '内訳', 'maxlength="403"')}</td>` : '<td></td><td></td>'}
          <td>${esc(size)}</td>
          <td>${input('quantity', esc(size) + ' 枚数', 'inputmode="numeric" maxlength="9"')}</td><td>${price}</td>
          <td>${input('shipping', esc(size) + ' 送料', 'inputmode="numeric" maxlength="9"')}</td><td></td></tr>`;
      }).join('')).join('');
      foot.innerHTML = branch.sizes.map(([size], kind) => kind === 0
        ? `<tr><td colspan="3" rowspan="${branch.sizes.length}">合計</td><td>${esc(size)}</td><td data-total="qty-0"></td><td></td><td data-total="shipping" rowspan="${branch.sizes.length}"></td><td data-total="amount" rowspan="${branch.sizes.length}"></td></tr>`
        : `<tr><td>${esc(size)}</td><td data-total="qty-${kind}"></td><td></td></tr>`).join('');
      refreshAmounts();
    }

    async function load() {
      const ym = month.value;
      const current = ++request;
      grid = null;
      syncButtons();
      body.replaceChildren();
      foot.replaceChildren();
      total.textContent = '';
      status.textContent = ym ? '読み込み中…' : '対象年月を選んでください。';
      if (!ym) return;
      try {
        if (!unsaved.has(ym)) {
          const data = await api('/api/kintai/label-billing?ym=' + encodeURIComponent(ym));
          if (current !== request) return;
          const entries = new Map(data.entries.map(entry => [`${entry.branch}:${entry.day}:${entry.kind}`, {
            ...entry, quantity: String(entry.quantity ?? ''), shipping: String(entry.shipping ?? ''),
          }]));
          // Older drafts saved separate descriptions for the two sizes.
          for (const entry of entries.values()) {
            if (entry.kind !== 1 || !entry.details) continue;
            const key = `${entry.branch}:${entry.day}:0`;
            const daily = entries.get(key) || {
              branch: entry.branch, day: entry.day, kind: 0, details: '', quantity: '', shipping: '',
            };
            if (daily.details !== entry.details) {
              daily.details = [daily.details, entry.details].filter(Boolean).join(' / ');
            }
            entries.set(key, daily);
            entry.details = '';
          }
          drafts.set(ym, {ym, data, entries, revision: 0, savedRevision: data.revision});
        }
        grid = drafts.get(ym);
        const selected = branches.value;
        branches.replaceChildren(...grid.data.branches.map(branch => new Option(branch.name + '支店', branch.name)));
        if (grid.data.branches.some(branch => branch.name === selected)) branches.value = selected;
        render();
        syncButtons();
        status.textContent = unsaved.has(ym) ? '未保存の変更があります。' : grid.savedRevision ? '保存済み' : '';
      } catch (err) {
        if (current === request) status.textContent = err.message;
      }
    }

    month.addEventListener('change', load);
    branches.addEventListener('change', render);
    body.addEventListener('input', event => {
      const input = event.target;
      const field = input.dataset.field;
      if (!grid || !field) return;
      const row = input.closest('tr');
      const entry = grid.entries.get(row.dataset.key) || {
        branch: branches.value, day: Number(row.dataset.day), kind: Number(row.dataset.kind),
        details: '', quantity: '', shipping: '',
      };
      entry[field] = input.value;
      if (entry.details || entry.quantity || entry.shipping) grid.entries.set(row.dataset.key, entry);
      else grid.entries.delete(row.dataset.key);
      grid.revision++;
      unsaved.add(grid.ym);
      refreshAmounts();
      syncButtons();
      status.textContent = '未保存の変更があります。';
    });

    save.addEventListener('click', async () => {
      if (!grid || saving) return;
      const target = grid;
      const revision = target.revision;
      saving = true;
      syncButtons();
      try {
        const entries = entriesFor(target);
        status.textContent = '保存しています…';
        const result = await api('/api/kintai/label-billing', {
          ym: target.ym, revision: target.savedRevision, entries,
        });
        if (drafts.get(target.ym) !== target) return;
        target.savedRevision = result.revision;
        if (target.revision === revision) unsaved.delete(target.ym);
        if (grid === target) status.textContent = unsaved.has(target.ym) ? '未保存の変更があります。' : 'Webに保存しました。';
      } catch (err) {
        if (grid === target) status.textContent = err.message;
      } finally {
        saving = false;
        syncButtons();
      }
    });

    form.addEventListener('submit', async event => {
      event.preventDefault();
      if (!grid || downloading) return;
      const scope = event.submitter?.value === 'ishikari' ? 'ishikari' : 'all';
      const target = grid;
      downloading = true;
      syncButtons();
      try {
        const entries = entriesFor(target, scope === 'ishikari' ? '石狩' : null);
        status.textContent = 'Excelを作成しています…';
        const reply = await fetch('/api/kintai/label-billing/xlsx', {
          method: 'POST',
          headers: {'Content-Type': 'application/json', 'X-Desk-Request': '1'},
          body: JSON.stringify({ym: target.ym, entries, scope}),
        });
        if (!reply.ok) throw Error((await reply.json()).error || 'Excelを作成できませんでした。');
        const workbook = await reply.blob();
        if (drafts.get(target.ym) !== target) return;
        const url = URL.createObjectURL(workbook);
        const link = document.createElement('a');
        link.href = url;
        const title = scope === 'ishikari' ? '石狩支店ラベル集計' : '各支店ラベル集計';
        link.download = `${title}_${target.ym.replace('-', '.')}.xlsx`;
        link.click();
        setTimeout(() => URL.revokeObjectURL(url), 10000);
        if (grid === target) status.textContent = unsaved.has(target.ym)
          ? 'Excelをダウンロードしました。Webに未保存の変更があります。'
          : '入力済みExcelをダウンロードしました。';
      } catch (err) {
        if (grid === target) status.textContent = err.message;
      } finally {
        downloading = false;
        syncButtons();
      }
    });
    window.addEventListener('beforeunload', event => {
      if (!unsaved.size) return;
      event.preventDefault();
      event.returnValue = '';
    });
    window.loadLabelBilling = load;
    window.resetLabelBilling = () => {
      ++request;
      drafts.clear();
      unsaved.clear();
      grid = null;
      month.value = '';
      branches.replaceChildren();
      body.replaceChildren();
      foot.replaceChildren();
      status.textContent = total.textContent = '';
      syncButtons();
    };
  }

  function fiscalStartYear() {
    if (chosenYear) return chosenYear;
    const el = $('#kintaiyear');
    const n = el ? Number(el.value) : 0;
    return n || (pack && pack.preferredFiscalStartYear) || 2026;
  }

  function rememberYear(year) {
    const n = Number(year);
    if (n) chosenYear = n;
    return chosenYear || fiscalStartYear();
  }

  function yearOptionsFrom(source) {
    if (source && source.fiscalYearOptions && source.fiscalYearOptions.length) return source.fiscalYearOptions;
    if (pack && pack.fiscalYearOptions && pack.fiscalYearOptions.length) return pack.fiscalYearOptions;
    const y = (source && source.fiscalStartYear) || chosenYear || 2026;
    const label = (source && source.fiscalLabel) || `${y}年2月〜${y + 1}年1月`;
    return [{ startYear: y, label }];
  }

  function fillYearSelect(el, source) {
    if (!el) return;
    const opts = yearOptionsFrom(source);
    const want = (source && source.fiscalStartYear) || chosenYear || (pack && pack.fiscalStartYear) || 2026;
    el.innerHTML = opts.map(o => `<option value="${o.startYear}">${esc(o.label)}</option>`).join('');
    if (![...el.options].some(o => Number(o.value) === Number(want))) {
      el.insertAdjacentHTML('afterbegin', `<option value="${want}">${want}年2月〜${want + 1}年1月</option>`);
    }
    el.value = String(want);
  }

  function fillAllYearSelects(source) {
    ['kintaiyear', 'kintaiimportyear', 'kintaisummaryyear', 'kintaidailyyear'].forEach(id => fillYearSelect(document.getElementById(id), source));
  }

  function syncYearValue(year) {
    ['kintaiyear', 'kintaiimportyear', 'kintaisummaryyear', 'kintaidailyyear'].forEach(id => {
      const el = document.getElementById(id);
      if (el && [...el.options].some(o => Number(o.value) === Number(year))) el.value = String(year);
    });
  }

  function selectedPersonId() {
    const el = $('#kintaiperson');
    const v = el && el.value;
    return v ? Number(v) : null;
  }

  function canKintai() {
    return !!currentUser && (currentUser.role === 'owner' || !!currentUser.manage || !!currentUser.overview || !!currentUser.mark_kintai);
  }

  function canManagePaths() {
    return !!currentUser && (currentUser.role === 'owner' || !!currentUser.manage);
  }

  function personFilterMode() {
    const el = $('#kintaifilter');
    if (el && el.value) peopleFilter = el.value;
    return peopleFilter || 'all';
  }

  function passesPeopleFilter(retired) {
    const f = personFilterMode();
    if (f === 'active') return !retired;
    if (f === 'retired') return !!retired;
    return true;
  }

  function personOptionHtml(p) {
    const tag = p.retired ? '退職' : (EMP[p.employment] || p.employment);
    return `<option value="${p.id}">${esc(p.displayName)}（${esc(p.employeeCode)}・${esc(tag)}）</option>`;
  }

  function applyPersonCode(personId, employeeCode) {
    if (!pack || personId == null || employeeCode == null || employeeCode === '') return;
    const id = String(personId);
    (pack.people || []).forEach(p => { if (String(p.id) === id) p.employeeCode = employeeCode; });
    (pack.rows || []).forEach(r => { if (String(r.personId) === id) r.employeeCode = employeeCode; });
  }

  function peopleSelectHtml(people, emptyLabel) {
    const list = people || [];
    const active = list.filter(p => !p.retired);
    const retired = list.filter(p => p.retired);
    let html = emptyLabel != null ? `<option value="">${emptyLabel}</option>` : '';
    if (active.length) {
      html += `<optgroup label="在職">${active.map(personOptionHtml).join('')}</optgroup>`;
    }
    if (retired.length) {
      html += `<optgroup label="退職者">${retired.map(personOptionHtml).join('')}</optgroup>`;
    }
    if (!active.length && !retired.length && emptyLabel == null) {
      html = '<option value="">（対象者なし）</option>';
    }
    return html;
  }

  function errorBlockHtml(err, compact) {
    const text = (err || '').trim();
    if (!text) return '';
    if (!compact && text.length < 80 && !text.includes('\n')) {
      return `<div class="kintai-errdetail">${esc(text)}</div>`;
    }
    const preview = text.split('\n')[0].slice(0, 72);
    return `<details class="kintai-err-expand"${compact ? '' : ' open'}>
      <summary>${esc(preview)}${text.length > preview.length ? '…' : ''}（全文）</summary>
      <pre class="kintai-err-full">${esc(text)}</pre>
    </details>`;
  }

  function dayText(v) {
    if (v == null || v === '') return '';
    const n = Number(v);
    if (Number.isNaN(n)) return '';
    return n.toFixed(1);
  }

  function sheetCell(text) {
    if (text == null || text === '') return '<td class="kintai-blank"></td>';
    return `<td>${esc(String(text))}</td>`;
  }

  function blankCells(n) {
    return '<td class="kintai-blank"></td>'.repeat(n);
  }

  function fileInputUnsaved() {
    const input = $('#kintaifileinput');
    if (!input || !input.dataset.touched) return false;
    const filePerson = $('#kintaifileperson');
    const p = pack && (pack.people || []).find(x => String(x.id) === String(filePerson && filePerson.value));
    const saved = (p && p.sourceFile) || '';
    return input.value.trim() !== saved;
  }

  function paintShareStatus() {
    const share = $('#kintaishare');
    if (share) share.textContent = '';
  }

  function visiblePeople() {
    return ((pack && pack.people) || []).filter(p => passesPeopleFilter(p.retired));
  }

  async function loadKintai() {
    if (!canKintai()) return;
    const year = rememberYear(fiscalStartYear());
    const qs = new URLSearchParams({ year: String(year) });
    let pid = pinnedPersonId || selectedPersonId();
    if (!pid) {
      pack = await api('/api/kintai?' + qs.toString());
      const first = visiblePeople()[0];
      pid = first ? first.id : null;
    }
    if (pid) {
      pinnedPersonId = pid;
      qs.set('personId', String(pid));
    }
    pack = await api('/api/kintai?' + qs.toString());
    paintKintai();
  }

  function paintFilters() {
    if (!pack) return;
    if (!chosenYear && pack.fiscalStartYear) chosenYear = Number(pack.fiscalStartYear);
    fillAllYearSelects(pack);
    const filterSel = $('#kintaifilter');
    if (filterSel && !filterSel.dataset.bound) {
      filterSel.value = peopleFilter;
    }
    const personSel = $('#kintaiperson');
    if (personSel) {
      const keep = pinnedPersonId || personSel.value;
      const people = visiblePeople();
      personSel.innerHTML = peopleSelectHtml(people, null);
      if (keep && [...personSel.options].some(o => o.value === String(keep))) personSel.value = String(keep);
      else if (personSel.options[0]) personSel.value = personSel.options[0].value;
      if (personSel.value) pinnedPersonId = Number(personSel.value);
    }
    const dailyPerson = $('#kintaidailyperson');
    if (dailyPerson) {
      const keep = pinnedPersonId || dailyPerson.value;
      const people = visiblePeople();
      dailyPerson.innerHTML = peopleSelectHtml(people, null);
      if (keep && [...dailyPerson.options].some(o => o.value === String(keep))) dailyPerson.value = String(keep);
    }
    const monthSel = $('#kintaidailymonth');
    if (monthSel) {
      const keep = dailyYm || monthSel.value;
      monthSel.innerHTML = (pack.months || []).map(m =>
        `<option value="${esc(m.key)}">${m.year}年${m.month}月</option>`
      ).join('');
      if (keep && [...monthSel.options].some(o => o.value === keep)) monthSel.value = keep;
      else if (monthSel.options[0]) monthSel.value = monthSel.options[0].value;
      dailyYm = monthSel.value || dailyYm;
    }
    const filePerson = $('#kintaifileperson');
    if (filePerson) {
      const keep = filePerson.value;
      filePerson.innerHTML = peopleSelectHtml(pack.people || [], null);
      if (keep && [...filePerson.options].some(o => o.value === keep)) filePerson.value = keep;
      syncFileInputFromPerson();
    }
    const pathsStatus = $('#kintaipathsstatus');
    if (pathsStatus && !pathsStatus.dataset.locked) {
      pathsStatus.textContent = pack.pathsListSaved
        ? '出勤簿パス一覧: このPCに保存済み（再読込可）'
        : '出勤簿パス一覧: 未取込';
    }
    paintShareStatus();
    const note = $('#kintainote');
    if (note) note.textContent = pack.opsNote || '';
    const layout = $('#kintailayout');
    if (layout) layout.textContent = `レイアウト: ${pack.layoutId || '—'}${pack.layoutNote ? ' — ' + pack.layoutNote : ''}`;
    const last = $('#kintailast');
    if (last) {
      last.textContent = pack.lastImport
        ? `最終取込: ${pack.lastImport.at}（${pack.lastImport.actor}）／${pack.lastImport.fiscal_label}`
        : '最終取込: まだありません';
    }
    const settings = document.querySelector('.kintaisettings');
    if (settings) settings.hidden = !canManagePaths();
    if (lastImportSummary) paintImportResult(lastImportSummary);
  }

  function syncFileInputFromPerson() {
    const filePerson = $('#kintaifileperson');
    const fileInput = $('#kintaifileinput');
    if (!filePerson || !fileInput || !pack) return;
    const p = (pack.people || []).find(x => String(x.id) === String(filePerson.value));
    if (!fileInput.dataset.touched) fileInput.value = (p && p.sourceFile) || '';
  }

  function paintImportResult(summary) {
    const box = $('#kintaiimportresult');
    if (!box) return;
    if (!summary || !summary.people) {
      box.hidden = true;
      box.innerHTML = '';
      return;
    }
    try { sessionStorage.setItem('kintaiLastImportSummary', JSON.stringify(summary)); } catch (e) { /* ignore */ }
    const counts = summary.counts || {
      ok: summary.people.filter(p => p.status === '成功').length,
      error: summary.people.filter(p => p.status === 'エラー').length,
      missing: summary.people.filter(p => p.status === '未取得').length,
    };
    const rows = summary.people.map(p => {
      const kind = p.errorKind ? `（${esc(p.errorKind)}）` : '';
      const path = p.sourcePath || p.configuredPath || '';
      const layout = p.layoutId ? `<div class="kintai-errdetail">レイアウト: ${esc(p.layoutId)}</div>` : '';
      const emp = p.employment ? `<div class="kintai-errdetail">雇用区分: ${esc(EMP[p.employment] || p.employment)}</div>` : '';
      const note = p.resolvedNote ? `<div class="kintai-errdetail">照合: ${esc(p.resolvedNote)}</div>` : '';
      const cands = (p.candidates && p.candidates.length)
        ? `<div class="kintai-errdetail">近い候補: ${p.candidates.map(esc).join(' ／ ')}</div>`
        : '';
      const err = errorBlockHtml(p.error, false);
      const pathLine = path
        ? `<div class="kintai-errdetail">パス: ${esc(path)}</div>`
        : '';
      return `<tr class="${p.status === '成功' ? 'kintai-ok' : (p.status === 'エラー' ? 'kintai-ng' : 'kintai-miss')}">
        <td>${esc(p.displayName)}<br><small>${esc(p.employeeCode)}</small></td>
        <td><strong>${esc(p.status)}</strong>${kind}${err}${layout}${emp}${pathLine}${note}${cands}</td>
      </tr>`;
    }).join('');
    box.hidden = false;
    box.innerHTML = `<h3>取込結果の詳細</h3>
      <p>成功${counts.ok}／エラー${counts.error}／未取得${counts.missing}
      ${summary.shareRoot ? ` ／ 補助ルート: <code>${esc(summary.shareRoot)}</code>` : ''}
      ／ 理由は下の「全文」を開いて確認（長いパスより先に原因を表示）</p>
      <div class="kintai-result-scroll">
      <table class="kintai-result-table"><thead><tr><th>対象者</th><th>結果・理由</th></tr></thead><tbody>${rows}</tbody></table>
      </div>`;
  }

  function personSheetHtml(p) {
    const head = PERSON_COLUMNS.map(name => `<th>${esc(name)}</th>`).join('');
    const rows = ((p && p.months) || []).map(m => {
      const label = `${m.year}/${String(m.month).padStart(2, '0')}`;
      return `<tr>
        <td class="kintai-month"><button type="button" class="kintai-daylink" data-year="${m.year}" data-month="${m.month}">${esc(label)}</button></td>
        ${sheetCell(dayText(m.workDays))}
        ${sheetCell(m.holidayDays == null ? (m.workDays != null ? '未確定' : '') : dayText(m.holidayDays))}
        ${sheetCell(dayText(m.holidayCumulative))}
        ${m.holidayRemaining == null
          ? `<td class="kintai-blank" title="${esc(m.holidayAllowanceNote || '')}">${esc(m.holidayAllowanceNote || '')}</td>`
          : sheetCell(dayText(m.holidayRemaining))}
        ${sheetCell(dayText(m.paidLeaveDays))}
        ${sheetCell(dayText(m.paidLeaveCumulative))}
        ${m.paidLeaveShowsRead
          ? `<td title="${esc(m.paidLeaveRemainingNote || 'この取得日に読み取った現保有数です。')}">${esc(dayText(m.paidLeaveRemaining))}</td>`/*
          : '<td class="kintai-blank"></td>'}
        ${m.paidLeaveShowsRead

            ? `<td class="kintai-blank" title="${esc(m.paidLeaveComputedNote || '')}"></td>`
          : `<td title="${esc(m.paidLeaveComputedNote || '')}">${esc(dayText(m.paidLeaveComputedRemaining))}</td>`) : ''}
          : '<td class="kintai-blank"></td>'*/
          : '<td class="kintai-blank"></td>'}
        ${sheetCell(m.paidLeaveBaseDate || '')}
        ${sheetCell(m.ordinaryHm)}
        ${sheetCell(m.overtimeHm)}
        ${sheetCell(m.totalHm)}
        ${blankCells(6)}
      </tr>`;
    }).join('');
    return `<table class="kintai-sheet kintai-person-sheet"><thead><tr>${head}</tr></thead><tbody>${rows}</tbody></table>`;
  }

  function paintKintai() {
    if (!$('#kintaidesk')) return;
    paintFilters();
    const body = $('#kintaitable');
    const status = $('#kintaistatus');
    if (!pack) {
      if (body) body.innerHTML = '';
      return;
    }
    const p = (pack.rows || []).find(r => r.months) || null;
    if (!p) {
      if (status) status.textContent = '表示する対象者がいません。';
      if (body) body.innerHTML = '';
      return;
    }
    const empLabel = p.retired ? '退職' : (EMP[p.employment] || p.employment);
    if (status) {
      const hold = (p.months || [])[0] || {};
      const readText = hold.paidLeaveReadBalance == null
        ? ''
        : `／取得した現保有数 ${dayText(hold.paidLeaveReadBalance)}（取得日 ${hold.paidLeaveAcquiredOn || ''}）`;
      const computedText = hold.paidLeaveReadBalance == null
        ? ''
        : (hold.paidLeaveComputedRemaining == null
          ? `／計算残数は空欄${hold.paidLeaveComputedNote ? '：' + hold.paidLeaveComputedNote : ''}`
          : `／計算残数 ${dayText(hold.paidLeaveComputedRemaining)}（終わった締め期間だけ。日ごとには未対応）`);
      status.textContent = `${p.displayName}（${p.employeeCode}・${empLabel}）／${pack.fiscalLabel || ''}／取込: ${p.lastStatus || '未取得'}${readText}`;
      if (p.lastError) status.innerHTML = `${esc(status.textContent)}${errorBlockHtml(p.lastError, false)}`;
    }
    if (body) body.innerHTML = personSheetHtml(p);
    const roster = $('#kintairoster');
    if (roster && !roster.hidden) loadKintaiRoster().catch(e => toast(e.message));
  }

  function rosterCell(value) {
    return sheetCell(value == null || value === '' ? '' : dayText(value));
  }

  function paintRoster(data) {
    const body = $('#kintairoster');
    if (!body) return;
    const rows = ((data && data.rows) || []).filter(r => passesPeopleFilter(r.retired));
    const editable = !!(data && data.canEditEmploymentDates);
    const head = ['氏名', '在籍状況', '年間休日枠', '開始有給残', '出勤累計', '休日累計', '休日残数', '有給取得累計', '有給残数', '取得日', '入社日', '退社日', '雇用区分', '有給休暇起算日'];
    const dateLabel = { hired: '入社日', retired: '退社日', base: '有給休暇起算日' };
    const dateCell = (personId, field, value) => editable
      ? `<td><input type="date" class="kintai-roster-date" data-person="${personId}" data-field="${field}" value="${esc(value || '')}" aria-label="${dateLabel[field]}"></td>`
      : `<td>${esc(value || '')}</td>`;
    const allowanceCell = (r) => r.holidayAllowance == null
      ? `<td class="kintai-blank" title="${esc(r.holidayAllowanceNote || '')}">${esc(r.holidayAllowanceNote || '')}</td>`
      : rosterCell(r.holidayAllowance);
    const bodyRows = rows.map(r => `<tr>
      <td>${esc(r.displayName || '')}<br><small>${esc(r.employeeCode || '')}</small></td>
      <td>${r.retired ? '退職' : '在職'}</td>
      ${allowanceCell(r)}
      <td class="kintai-blank"></td>
      ${rosterCell(r.workCumulative)}
      ${rosterCell(r.holidayCumulative)}
      ${r.holidayRemaining == null ? '<td class="kintai-blank"></td>' : rosterCell(r.holidayRemaining)}
      ${rosterCell(r.paidLeaveCumulative)}
      ${r.paidLeaveRemaining == null
        ? '<td class="kintai-blank" title="管理簿から読み取った現保有数はまだありません。"></td>'
        : `<td title="管理簿から読み取った現保有数です。取得日より前の月の残数ではありません。">${esc(dayText(r.paidLeaveRemaining))}</td>`}
      <td>${esc(r.paidLeaveAcquiredOn || '')}</td>
      ${''/*
        ? `<td class="kintai-blank" title="${esc(r.paidLeaveComputedNote || '')}"></td>`
        : `<td title="${esc(r.paidLeaveComputedNote || '')}">${esc(dayText(r.paidLeaveComputedRemaining))}</td>`*/}
      ${dateCell(r.personId, 'hired', r.hiredOn)}
      ${dateCell(r.personId, 'retired', r.retiredOn)}
      <td>${esc(EMP[r.employment] || r.employment || '')}</td>
      ${dateCell(r.personId, 'base', r.paidLeaveBaseDate)}
    </tr>`).join('');
    body.innerHTML = `<p class="kintaimeta">入社日・退社日・有給休暇起算日は、人ごとに1組です。年度ごとには分かれません。退社日の保存先は退職日と同じです。有給休暇起算日は表示するだけで、付与や失効、残数の計算には使いません。年間休日枠は、正社員と契約社員の2月1日〜翌年1月31日の在籍日数で、110日×在籍日数÷365を1日単位で切り上げます。休日残数は、その枠から2月度以降の休日累計（各月は16日〜15日）を引いた数です。有給残数は、管理簿から読み取った現保有数です。取得日より前の月の残数としては出しません。計算残数は、その値から、取得日より後に終わり切った締め期間の有給取得だけを引いた数です。取得日を含む期間は日に分けられないので、そこに有給取得があると計算残数は空欄です。まだ終わっていない月は、取込済みでも先に引きません。日ごとの減算には未対応です。</p>
      ${editable ? '<p class="kintai-workdays-bar"><button type="button" id="kintairosterdatesave">入社日・退社日・有給休暇起算日を保存</button></p>' : ''}
      <table class="kintai-sheet kintai-person-sheet"><thead><tr>${head.map(name => `<th>${esc(name)}</th>`).join('')}</tr></thead><tbody>${bodyRows}</tbody></table>`;
  }

  async function saveRosterDates() {
    if (!canKintai()) throw Error('マーク管理の権限がありません。');
    const people = [];
    const valueOf = (personId, field) => {
      const el = document.querySelector(`#kintairoster .kintai-roster-date[data-field="${field}"][data-person="${personId}"]`);
      return el && el.value ? el.value : null;
    };
    document.querySelectorAll('#kintairoster .kintai-roster-date[data-field="hired"]').forEach(el => {
      const personId = Number(el.dataset.person);
      people.push({
        personId,
        hiredOn: el.value || null,
        retiredOn: valueOf(personId, 'retired'),
        paidLeaveBaseOn: valueOf(personId, 'base'),
      });
    });
    const data = await api('/api/kintai/roster/employment', { year: rememberYear(fiscalStartYear()), people });
    paintRoster(data);
    toast('入社日・退社日・有給休暇起算日を保存しました。');
  }

  let rosterLoad = 0;

  async function loadKintaiRoster() {
    if (!canKintai()) return;
    const token = ++rosterLoad;
    const year = rememberYear(fiscalStartYear());
    const roster = $('#kintairoster');
    try {
      const data = await api('/api/kintai/roster?year=' + encodeURIComponent(year));
      if (token !== rosterLoad || !roster || roster.hidden) return;
      paintRoster(data);
    } catch (err) {
      if (token === rosterLoad && roster && !roster.hidden) {
        roster.innerHTML = '<p class="kintaimeta" role="status">読み込めませんでした。</p>';
      }
      throw err;
    }
  }

  function summaryRow(label, item, total) {
    return `<tr class="${total ? 'kintai-total' : ''}">
      <td class="kintai-month">${esc(label)}</td>
      ${sheetCell(item && item.ordinaryHm)}
      ${sheetCell(item && item.overtimeHm)}
      ${sheetCell(item && item.totalHm)}
      ${blankCells(3)}
    </tr>`;
  }

  function paintSummary(data) {
    fillAllYearSelects(data || pack);
    const status = $('#kintaisummarystatus');
    const body = $('#kintaisummarytable');
    if (status) {
      status.textContent = data && data.fiscalLabel ? `${data.fiscalLabel}　全員の合計` : '';
    }
    if (!body) return;
    const head = SUMMARY_COLUMNS.map(name => `<th>${esc(name)}</th>`).join('');
    const months = (data && data.months) || [];
    const rows = months.map(m => summaryRow(m.key || `${m.year}/${String(m.month).padStart(2, '0')}`, m, false)).join('');
    const period = (data && data.period) || {};
    body.innerHTML = `<table class="kintai-sheet kintai-summary-sheet"><thead><tr>${head}</tr></thead><tbody>${rows}</tbody><tfoot>${summaryRow('期間合計', period, true)}</tfoot></table>`;
  }

  async function loadKintaiSummary() {
    if (!canKintai()) return;
    const year = rememberYear(fiscalStartYear());
    const data = await api('/api/kintai/month-summary?year=' + encodeURIComponent(year));
    if (data && data.fiscalStartYear) rememberYear(data.fiscalStartYear);
    paintSummary(data);
  }

  let execReportData = null;
  let execLoadVersion = 0;
  let execContractsDirty = false;

  function defaultExecYm() {
    const now = new Date();
    const d = new Date(now.getFullYear(), now.getMonth() - 1, 1);
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`;
  }

  function currentExecYm() {
    const el = $('#kintaiexecmonth');
    if (el && /^\d{4}-\d{2}$/.test(el.value)) return el.value;
    const ym = defaultExecYm();
    if (el) el.value = ym;
    return ym;
  }

  function renderExecContractRows(tbodyId, items, kind) {
    const tbody = document.getElementById(tbodyId);
    if (!tbody) return;
    const list = (items && items.length) ? items : Array.from({ length: 6 }, () => ({ customer: '', period: '', note: '' }));
    tbody.innerHTML = list.map((it, idx) => `<tr>
      <td class="kintai-month">${idx + 1}</td>
      <td><input type="text" class="kintai-exec-input" data-kind="${kind}" data-idx="${idx}" data-field="customer" maxlength="120" value="${esc((it && it.customer) || '')}" placeholder="顧客名"></td>
      <td><input type="text" class="kintai-exec-input" data-kind="${kind}" data-idx="${idx}" data-field="period" maxlength="120" value="${esc((it && it.period) || '')}" placeholder="例: 11/1〜11/15"></td>
      <td><input type="text" class="kintai-exec-input" data-kind="${kind}" data-idx="${idx}" data-field="note" maxlength="200" value="${esc((it && it.note) || '')}" placeholder="備考"></td>
    </tr>`).join('');
  }

  function collectExecSide(tbodyId) {
    const tbody = document.getElementById(tbodyId);
    if (!tbody) return [];
    return [...tbody.querySelectorAll('tr')].map(tr => {
      const get = (f) => {
        const el = tr.querySelector(`input[data-field="${f}"]`);
        return el ? el.value.trim() : '';
      };
      return { customer: get('customer'), period: get('period'), note: get('note') };
    });
  }

  function buildOrderStatsSvg(targetMonth, width = 740, height = 180) {
    if (!targetMonth || !targetMonth.days || !targetMonth.days.length) {
      return '<div style="color:#888;font-size:12px;padding:12px;text-align:center;">指示書処理枚数の日別データがありません</div>';
    }
    const days = targetMonth.days;
    const total = targetMonth.total || 1;
    const maxVal = Math.max(...days.map(d => d.count || 0), 1);
    const yMax = Math.ceil(maxVal * 1.15);

    const isWide = width >= 900;
    const padL = isWide ? 48 : 42, padR = isWide ? 28 : 24, padT = isWide ? 26 : 24, padB = isWide ? 30 : 28;
    const plotW = width - padL - padR;
    const plotH = height - padT - padB;

    const n = days.length;
    const getX = (i) => padL + (n === 1 ? plotW / 2 : (i / (n - 1)) * plotW);
    const getY = (val) => padT + plotH - ((val || 0) / yMax) * plotH;

    let gridLines = '';
    for (let step = 0; step <= 4; step++) {
      const v = Math.round((yMax / 4) * step);
      const yPos = getY(v);
      gridLines += `
        <line x1="${padL}" y1="${yPos.toFixed(1)}" x2="${width - padR}" y2="${yPos.toFixed(1)}" stroke="#e0e0e0" stroke-width="1" stroke-dasharray="${step === 0 ? 'none' : '3,3'}" />
        <text x="${padL - 6}" y="${(yPos + 3.5).toFixed(1)}" font-size="${isWide ? '10' : '9'}" fill="#757575" text-anchor="end">${v}</text>
      `;
    }

    let weekendBands = '';
    days.forEach((d, i) => {
      if (d.weekday === '土' || d.weekday === '日') {
        const xCenter = getX(i);
        const colW = n === 1 ? plotW : (plotW / (n - 1));
        const xStart = Math.max(padL, xCenter - colW / 2);
        const bandW = Math.min(width - padR - xStart, colW);
        const fill = d.weekday === '日' ? 'rgba(239, 83, 80, 0.08)' : 'rgba(33, 150, 243, 0.08)';
        weekendBands += `<rect x="${xStart.toFixed(1)}" y="${padT}" width="${bandW.toFixed(1)}" height="${plotH}" fill="${fill}" />`;
      }
    });

    const pts = days.map((d, i) => `${getX(i).toFixed(1)},${getY(d.count).toFixed(1)}`);
    const linePoints = pts.join(' ');
    const areaPoints = `${getX(0).toFixed(1)},${getY(0).toFixed(1)} ` + linePoints + ` ${getX(n - 1).toFixed(1)},${getY(0).toFixed(1)}`;

    let dotsAndLabels = '';
    days.forEach((d, i) => {
      const cx = getX(i).toFixed(1);
      const cy = getY(d.count).toFixed(1);
      const pct = ((d.count / total) * 100).toFixed(1);
      const isPeak = d.count === maxVal && maxVal > 0;
      const dotColor = isPeak ? '#d32f2f' : '#2e7d32';
      const dotR = isWide ? (isPeak ? '4.5' : '3.5') : (isPeak ? '4' : '3');
      const valFontSize = isWide ? '10' : '8.5';
      const dayFontSize = isWide ? '10' : '8.5';

      dotsAndLabels += `
        <g class="stat-dot">
          <circle cx="${cx}" cy="${cy}" r="${dotR}" fill="${dotColor}" stroke="#fff" stroke-width="1.5">
            <title>${d.label} (${d.weekday}): ${d.count}枚 (${pct}%)</title>
          </circle>
          <text x="${cx}" y="${(cy - (isWide ? 7 : 6)).toFixed(1)}" font-size="${valFontSize}" font-weight="${isPeak ? 'bold' : 'normal'}" fill="${dotColor}" text-anchor="middle">${d.count}</text>
          <text x="${cx}" y="${height - (isWide ? 10 : 9)}" font-size="${dayFontSize}" fill="${d.weekday === '日' ? '#c62828' : (d.weekday === '土' ? '#1565c0' : '#424242')}" text-anchor="middle">${d.label.split('/')[1] || d.label}</text>
        </g>
      `;
    });

    return `
      <svg viewBox="0 0 ${width} ${height}" style="width:100%;max-width:${width}px;height:auto;display:block;margin:0 auto;background:#fafafa;border:1px solid #e0e0e0;border-radius:4px;font-family:var(--font-ui);">
        <defs>
          <linearGradient id="orderGrad" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="#4caf50" stop-opacity="0.35"/>
            <stop offset="100%" stop-color="#4caf50" stop-opacity="0.03"/>
          </linearGradient>
        </defs>
        ${weekendBands}
        ${gridLines}
        <polygon points="${areaPoints}" fill="url(#orderGrad)" />
        <polyline points="${linePoints}" fill="none" stroke="#2e7d32" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" />
        ${dotsAndLabels}
        <text x="${padL}" y="${isWide ? 16 : 14}" font-size="${isWide ? '11' : '9.5'}" font-weight="bold" fill="#2e7d32">■ 指示書枚数推移（折れ線・枚数ラベル）</text>
        <text x="${width - padR}" y="${isWide ? 16 : 14}" font-size="${isWide ? '10' : '9'}" fill="#757575" text-anchor="end">※下段は日付(日) / ピーク赤</text>
      </svg>
    `;
  }

  function buildOrderStatsTableHtml(targetMonth) {
    if (!targetMonth || !targetMonth.days || !targetMonth.days.length) {
      return '<div class="exec-center" style="padding:10px;color:#888;">指示書処理枚数データがありません</div>';
    }
    const days = targetMonth.days;
    const total = targetMonth.total || 0;
    const half = Math.ceil(days.length / 2);

    const rowCells = (d) => {
      if (!d) return '<td></td><td class="exec-center"></td><td class="exec-num"></td><td class="exec-center"></td>';
      const pct = total > 0 ? ((d.count / total) * 100).toFixed(1) + '%' : '0.0%';
      const wColor = d.weekday === '日' ? 'color:#c62828;' : (d.weekday === '土' ? 'color:#1565c0;' : '');
      return `<td class="exec-center">${esc(d.label || '')}</td>
        <td class="exec-center" style="${wColor}">${esc(d.weekday || '')}</td>
        <td class="exec-num">${Number(d.count || 0).toLocaleString('ja-JP')}枚</td>
        <td class="exec-center" style="color:#555;">${pct}</td>`;
    };

    let rowsHtml = '';
    for (let i = 0; i < half; i++) {
      const d1 = days[i];
      const d2 = days[i + half];
      rowsHtml += `<tr>${rowCells(d1)}${rowCells(d2)}</tr>`;
    }

    const avg = days.length > 0 ? (total / days.length).toFixed(1) : '0';

    return `
      <table class="exec-orders-table" style="width:100%;margin-top:6px;border-collapse:collapse;">
        <thead>
          <tr style="background:#f1f8e9;">
            <th style="width:13%">日付</th><th style="width:7%">曜日</th><th style="width:18%">指示書枚数</th><th style="width:12%">割合</th>
            <th style="width:13%">日付</th><th style="width:7%">曜日</th><th style="width:18%">指示書枚数</th><th style="width:12%">割合</th>
          </tr>
        </thead>
        <tbody>
          ${rowsHtml}
          <tr class="exec-total" style="background:#f5f5f5;font-weight:bold;">
            <td colspan="2" class="exec-center">月間合計</td>
            <td class="exec-num" style="color:#2e7d32;">${total.toLocaleString('ja-JP')}枚</td>
            <td class="exec-center">100%</td>
            <td colspan="2" class="exec-center">稼働日数 / 1日平均</td>
            <td colspan="2" class="exec-center" style="color:#555;">${days.length}日 （平均 ${avg}枚/日）</td>
          </tr>
        </tbody>
      </table>
    `;
  }

  function buildWeekdayMediansHtml(medians) {
    if (!medians) return '';
    const weekdays = ['月', '火', '水', '木', '金', '土', '日'].filter(w => medians[w] != null);
    if (!weekdays.length) return '';
    const ths = weekdays.map(w => {
      const color = w === '日' ? '#c62828' : (w === '土' ? '#1565c0' : '#424242');
      return `<th style="border:0.3pt solid #888;padding:1px 3px!important;color:${color};font-weight:bold;background:#f3f3f3;white-space:nowrap;width:1%!important;min-width:14px;max-width:22px;text-align:center;">${w}</th>`;
    }).join('');
    const tds = weekdays.map(w => {
      return `<td style="border:0.3pt solid #888;padding:1px 3px!important;font-weight:bold;text-align:center;white-space:nowrap;width:1%!important;min-width:14px;max-width:22px;background:#fff;">${medians[w]}</td>`;
    }).join('');
    return `
      <table class="exec-medians-table" style="width:auto!important;max-width:max-content!important;margin:0 0 0 auto!important;border-collapse:collapse;font-size:6.8pt;line-height:1.15;display:inline-table!important;">
        <thead><tr>${ths}</tr></thead>
        <tbody><tr>${tds}</tr></tbody>
      </table>
    `;
  }

  function syncExecSizeSheetMonths(ym) {
    const from = $('#kintaiexecssfrom');
    const to = $('#kintaiexecssto');
    if (from && !from.value) from.value = ym || '';
    if (to && !to.value) to.value = ym || '';
  }

  function paintExecReport(data) {
    execReportData = data || null;
    execContractsDirty = false;
    const el = $('#kintaiexecmonth');
    if (el && data && data.year && data.month) {
      el.value = `${data.year}-${String(data.month).padStart(2, '0')}`;
    }
    syncExecSizeSheetMonths(currentExecYm());
    const slotCount = Math.max(
      6,
      (data && data.newContracts && data.newContracts.length) || 0,
      (data && data.renewalContracts && data.renewalContracts.length) || 0
    );
    const padSlots = (arr) => {
      const out = (arr || []).slice();
      while (out.length < slotCount) out.push({ customer: '', period: '', note: '' });
      return out;
    };
    renderExecContractRows('kintaiexecnewbody', padSlots(data && data.newContracts), 'new');
    renderExecContractRows('kintaiexecrenbody', padSlots(data && data.renewalContracts), 'renewal');
    const crimp = $('#kintaiexeccrimp');
    if (crimp) crimp.textContent = data?.crimp
      ? `圧着数（${data.crimp.start}〜${data.crimp.end}） ${execCrimpTotal(data.crimp)}` : '';
    const st = $('#kintaiexecstatus');
    if (st) {
      st.textContent = (data && data.updatedAt)
        ? `契約枠 最終保存: ${data.updatedAt}${data.updatedBy ? '（' + data.updatedBy + '）' : ''}`
        : '契約枠: 未保存（空枠のままでも出力できます）';
    }
    const ordersEl = $('#kintaiexecorders');
    if (ordersEl) {
      const po = data && data.processedOrders;
      if (po && po.target) {
        const t = po.target;
        const avg = t.days && t.days.length ? (t.total / t.days.length).toFixed(1) : 0;
        const mediansHtml = buildWeekdayMediansHtml(po.weekdayMedians);
        ordersEl.innerHTML = `
          <div style="background:#fff;border:1px solid #dcdcdc;border-radius:6px;padding:14px;margin-top:12px;">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;border-bottom:2px solid #4caf50;padding-bottom:6px;">
              <h3 style="margin:0;font-size:15px;color:#2e7d32;display:flex;align-items:center;gap:6px;">
                <span>📋</span> 5. 指示書処理枚数（${t.label || (data.year + '年' + data.month + '月度')}）
              </h3>
              <div style="display:flex;align-items:center;gap:12px;">
                ${mediansHtml}
                <div style="font-size:13px;font-weight:bold;color:#333;">
                  月間合計: <span style="font-size:16px;color:#2e7d32;">${t.total.toLocaleString('ja-JP')}</span> 枚
                  <span style="font-size:11px;color:#666;font-weight:normal;margin-left:8px;">（稼働 ${t.days ? t.days.length : 0}日 / 1日平均 ${avg}枚）</span>
                </div>
              </div>
            </div>
            ${buildOrderStatsSvg(t, 740, 170)}
            <div style="margin-top:10px;">
              ${buildOrderStatsTableHtml(t)}
            </div>
          </div>
        `;
      } else {
        ordersEl.innerHTML = '';
      }
    }
  }

  function execCrimpTotal(crimp) {
    return crimp.total == null ? '集計できる記録なし' : `${Number(crimp.total).toLocaleString('ja-JP')}点`;
  }

  async function loadExecReport(ymOverride) {
    if (!canKintai()) return;
    const el = $('#kintaiexecmonth');
    if (ymOverride && el) el.value = ymOverride;
    const ym = currentExecYm();
    if (execContractsDirty && execReportData && ym === `${execReportData.year}-${String(execReportData.month).padStart(2, '0')}`) return execReportData;
    if (execContractsDirty && execReportData && !confirm('未保存の契約枠を破棄して対象月を変更しますか？')) {
      el.value = `${execReportData.year}-${String(execReportData.month).padStart(2, '0')}`;
      return execReportData;
    }
    const version = ++execLoadVersion;
    paintExecReport(null);
    $('#kintaiexecstatus').textContent = '読み込んでいます。';
    $('#kintaiexeccrimp').textContent = '';
    const data = await api(`/api/kintai/exec-report?ym=${encodeURIComponent(ym)}`);
    if (version === execLoadVersion && ym === currentExecYm()) paintExecReport(data);
    return data;
  }

  function addExecContractSlot() {
    const newList = collectExecSide('kintaiexecnewbody');
    const renList = collectExecSide('kintaiexecrenbody');
    if (!execReportData) return;
    if (newList.length >= 30) {
      toast('契約枠は最大30枠までです。');
      return;
    }
    newList.push({ customer: '', period: '', note: '' });
    renList.push({ customer: '', period: '', note: '' });
    renderExecContractRows('kintaiexecnewbody', newList, 'new');
    renderExecContractRows('kintaiexecrenbody', renList, 'renewal');
    execContractsDirty = true;
  }

  async function importExecFromSizeSheets() {
    if (!canKintai()) throw Error('マーク管理の権限がありません。');
    if (!execReportData) throw Error('対象月の報告を読み込んでからやり直してください。');
    const from = ($('#kintaiexecssfrom')?.value || '').trim();
    const to = ($('#kintaiexecssto')?.value || '').trim();
    const target = $('#kintaiexecsstarget')?.value === 'new' ? 'new' : 'renewal';
    const data = await api(`/api/kintai/exec-report/size-sheet-customers?from=${encodeURIComponent(from)}&to=${encodeURIComponent(to)}`);
    const customers = Array.isArray(data?.customers) ? data.customers : [];
    if (!customers.length) {
      toast('該当するサイズ表はありません');
      return;
    }
    let newList = collectExecSide('kintaiexecnewbody');
    let renList = collectExecSide('kintaiexecrenbody');
    const targetList = target === 'new' ? newList : renList;
    const otherList = target === 'new' ? renList : newList;
    const existing = new Set(targetList.map(r => (r.customer || '').trim()).filter(Boolean));
    let skippedFull = 0;
    for (const item of customers) {
      const name = String(item?.customer || '').trim();
      const people = Number(item?.people || 0);
      if (name && existing.has(name)) continue;
      let idx = targetList.findIndex(r => !(r.customer || '').trim());
      if (idx < 0) {
        if (targetList.length >= 30) {
          skippedFull += 1;
          continue;
        }
        targetList.push({ customer: '', period: '', note: '' });
        otherList.push({ customer: '', period: '', note: '' });
        idx = targetList.length - 1;
      }
      const row = targetList[idx] || { customer: '', period: '', note: '' };
      row.customer = name;
      if (!(row.note || '').trim()) row.note = `${people}名`;
      targetList[idx] = row;
      if (name) existing.add(name);
    }
    renderExecContractRows('kintaiexecnewbody', newList, 'new');
    renderExecContractRows('kintaiexecrenbody', renList, 'renewal');
    execContractsDirty = true;
    if (skippedFull) toast(`${skippedFull}件は入りませんでした`);
  }

  async function saveExecContracts(silent) {
    if (!canKintai()) throw Error('マーク管理の権限がありません。');
    const ym = currentExecYm();
    const parts = ym.split('-');
    if (execReportData?.year !== Number(parts[0]) || execReportData?.month !== Number(parts[1])) {
      throw Error('対象月の報告を読み込んでからやり直してください。');
    }
    const payload = {
      year: Number(parts[0]),
      month: Number(parts[1]),
      newContracts: collectExecSide('kintaiexecnewbody'),
      renewalContracts: collectExecSide('kintaiexecrenbody'),
    };
    const data = await api('/api/kintai/exec-report', payload);
    if (ym === currentExecYm()) paintExecReport(data);
    if (!silent) toast(`${payload.year}年${payload.month}月のユニフォーム契約枠を保存しました。`);
    return data;
  }

  async function exportExecReportXlsx() {
    const data = await saveExecContracts(true);
    const ym = `${data.year}-${String(data.month).padStart(2, '0')}`;
    const res = await fetch(`/api/kintai/exec-report/xlsx?ym=${encodeURIComponent(ym)}`, { credentials: 'same-origin' });
    if (!res.ok) {
      let msg = 'エクセル出力に失敗しました。';
      try { const j = await res.json(); if (j && j.error) msg = j.error; } catch (_) {}
      throw Error(msg);
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `幹部会議報告_${ym}.xlsx`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
    toast(`幹部会議報告（${ym}）をExcel出力しました。`);
  }

  function buildExecPrintHtml(data, isA3 = true) {
    const y = data.year;
    const m = data.month;
    const summary = data.summary || {};
    const bihin = data.bihin || {};
    const newC = data.newContracts || [];
    const renC = data.renewalContracts || [];
    const fmtYen = (v) => (v === null || v === undefined || v === '') ? '' : Number(v).toLocaleString('ja-JP');
    const fmtNum = (v) => (v === null || v === undefined || v === '') ? '' : String(v);

    const sumRows = (summary.months || []).map(sm => {
      const label = sm.key || `${sm.year}/${String(sm.month).padStart(2, '0')}`;
      return `<tr>
        <td class="exec-center">${esc(label)}</td>
        <td class="exec-center">${esc(sm.ordinaryHm || '')}</td>
        <td class="exec-center">${esc(sm.overtimeHm || '')}</td>
        <td class="exec-center">${esc(sm.totalHm || '')}</td>
        <td></td><td></td><td></td>
      </tr>`;
    }).join('');
    const p = summary.period || {};
    const sumTotal = `<tr class="exec-total">
      <td class="exec-center">期間合計</td>
      <td class="exec-center">${esc(p.ordinaryHm || '')}</td>
      <td class="exec-center">${esc(p.overtimeHm || '')}</td>
      <td class="exec-center">${esc(p.totalHm || '')}</td>
      <td></td><td></td><td></td>
    </tr>`;

    const contractTable = (title, list) => {
      const filled = list.filter(it => ['customer', 'period', 'note'].some(key => String(it[key] || '').trim()));
      const rows = filled.map((it, i) => `<tr>
        <td class="exec-center">${i + 1}</td>
        <td>${esc(it.customer || '')}</td>
        <td>${esc(it.period || '')}</td>
        <td>${esc(it.note || '')}</td>
      </tr>`).join('');
      return `<div>
        <table>
          <thead>
            <tr><th colspan="4">${esc(title)}</th></tr>
            <tr><th style="width:2.4em">No.</th><th>顧客名</th><th style="width:28%">作業期間</th><th style="width:24%">備考</th></tr>
          </thead>
          <tbody>${rows || '<tr><td colspan="4" class="exec-center">記載なし</td></tr>'}</tbody>
        </table>
      </div>`;
    };

    const bRows = (bihin.rows || []).map(r => {
      const uQty = r.usageIncomplete ? '—' : fmtNum(r.usageQty);
      const uAmt = r.usageIncomplete ? '—' : fmtYen(r.usageAmount);
      return `<tr>
        <td>${esc(r.category || '')}</td>
        <td>${esc(r.name || '')}</td>
        <td class="exec-center">${esc(r.unit || '')}</td>
        <td class="exec-num">${esc(fmtNum(r.unitPrice))}</td>
        <td class="exec-num">${esc(fmtNum(r.openingQty))}</td>
        <td class="exec-num">${esc(fmtYen(r.openingAmount))}</td>
        <td class="exec-num">${esc(fmtNum(r.purchaseQty))}</td>
        <td class="exec-num">${esc(fmtYen(r.purchaseAmount))}</td>
        <td class="exec-num">${esc(fmtNum(r.closingQty))}</td>
        <td class="exec-num">${esc(fmtYen(r.closingAmount))}</td>
        <td class="exec-num">${esc(uQty)}</td>
        <td class="exec-num">${esc(uAmt)}</td>
      </tr>`;
    }).join('');
    const bt = bihin.totals || {};
    const bTotal = `<tr class="exec-total">
      <td colspan="4" class="exec-center">合計</td>
      <td></td><td class="exec-num">${esc(fmtYen(bt.openingAmount))}</td>
      <td></td><td class="exec-num">${esc(fmtYen(bt.purchaseAmount))}</td>
      <td></td><td class="exec-num">${esc(fmtYen(bt.closingAmount))}</td>
      <td></td><td class="exec-num">${esc(fmtYen(bt.usageAmount))}</td>
    </tr>`;

    const bm = data.bihinMonthlyUsage || {};
    const bmMonths = bm.months || [];
    const bmRowsData = bm.rows || [];
    let bihinMonthlyHtml = '';
    if (bmMonths.length && bmRowsData.length) {
      const bmHeadCols = bmMonths.map(mon => `<th class="${mon.isTarget ? 'is-target-month' : ''}">${esc(mon.label || '')}</th>`).join('');
      const bmBody = bmRowsData.map(r => {
        const unit = r.unit ? `（${r.unit}）` : '';
        const vals = r.values || [];
        const incs = r.incomplete || [];
        const cells = bmMonths.map((mon, idx) => {
          const cls = `exec-num${mon.isTarget ? ' is-target-month' : ''}`;
          if (incs[idx]) return `<td class="exec-center${mon.isTarget ? ' is-target-month' : ''}">—</td>`;
          const v = vals[idx];
          return `<td class="${cls}">${v == null || v === '' ? '' : esc(fmtNum(v))}</td>`;
        }).join('');
        const totText = r.total == null || r.total === '' ? '' : esc(fmtNum(r.total));
        return `<tr><td>${esc((r.name || '') + unit)}</td>${cells}<td class="exec-num exec-bihin-monthly-total">${totText}</td></tr>`;
      }).join('');
      bihinMonthlyHtml = `<div class="exec-bihin-monthly">
        <h4>備品 使用数 月別推移（${esc(bm.fiscalLabel || '')}）</h4>
        <table class="exec-bihin-monthly-table">
          <thead><tr><th class="exec-bihin-monthly-name">品名（単位）</th>${bmHeadCols}<th>累計</th></tr></thead>
          <tbody>${bmBody}</tbody>
        </table>
      </div>`;
    }

    const crimp = data.crimp;
    let crimpTable = '';
    if (crimp) {
      const readings = new Map((crimp.rows || []).map(row => [row.day, row]));
      const days = Number(crimp.end.slice(-2));
      const half = Math.ceil(days / 2);
      const dayCells = day => {
        if (day > days) return '<td></td><td></td><td></td>';
        const key = `${crimp.start.slice(0, 8)}${String(day).padStart(2, '0')}`;
        const record = readings.get(key);
        const count = record ? (record.diff == null ? '—' : fmtYen(record.diff)) : '';
        return `<td class="exec-center">${m}/${String(day).padStart(2, '0')}</td><td class="exec-num">${esc(record ? fmtYen(record.reading) : '')}</td><td class="exec-num">${esc(count)}</td>`;
      };
      const rows = Array.from({length: half}, (_, index) => `<tr>${dayCells(index + 1)}${dayCells(index + half + 1)}</tr>`).join('');
      crimpTable = `<section class="exec-crimp-print">
        <h3>4. 圧着数（${esc(crimp.start)}〜${esc(crimp.end)}）</h3>
        <table class="exec-crimp-table"><thead><tr><th>日付</th><th>カウンター</th><th>圧着数</th><th>日付</th><th>カウンター</th><th>圧着数</th></tr></thead>
        <tbody>${rows}<tr class="exec-total"><th colspan="5" scope="row">圧着数 合計</th><td class="exec-num">${esc(execCrimpTotal(crimp))}</td></tr></tbody></table>
      </section>`;
    }

    let ordersPrintSection = '';
    const po = data.processedOrders;
    if (po && po.target) {
      const t = po.target;
      ordersPrintSection = `
        <section class="exec-orders-print" style="margin-top:10px;page-break-inside:avoid;">
          <h3>5. 指示書処理枚数（${y}年${m}月度　合計: ${t.total.toLocaleString('ja-JP')}枚）</h3>
          <div style="margin-bottom:6px;">
            ${buildOrderStatsSvg(t, isA3 ? 740 : 700, isA3 ? 135 : 130)}
          </div>
          ${buildOrderStatsTableHtml(t)}
        </section>
      `;
    }

    const mediansHtml = buildWeekdayMediansHtml(data.processedOrders?.weekdayMedians);

    if (isA3) {
      return `<div class="exec-report-print is-a3-landscape">
        <div style="display:flex;justify-content:space-between;align-items:flex-end;margin-bottom:2mm;border-bottom:1.5pt solid #1f4f37;padding-bottom:1mm;gap:12px;">
          <h2 style="margin:0;border:none;padding:0;white-space:nowrap;flex:none;">幹部会議報告書　${y}年${m}月度</h2>
          <div style="flex:none;margin-left:auto;text-align:right;">${mediansHtml}</div>
        </div>
        <div class="exec-columns-grid">
          <div class="exec-col-left">
            <h3>1. 月別集計（${esc(summary.fiscalLabel || '')}　全員の合計）</h3>
            <table>
              <thead><tr><th>月</th><th>普通勤務時間</th><th>残業時間</th><th>勤務時間計</th><th>通常勤務給与</th><th>残業給与</th><th>給与計</th></tr></thead>
              <tbody>${sumRows}${sumTotal}</tbody>
            </table>
            <h3>2. ユニフォーム契約報告（${y}年${m}月度）</h3>
            <div class="exec-contracts-grid">
              ${contractTable('【新規分】', newC)}
              ${contractTable('【入替分】', renC)}
            </div>
            <h3>3. 備品棚卸（${y}年${m}月度）</h3>
            <table class="exec-inventory-table">
              <colgroup><col style="width:9%"><col style="width:20%"><col style="width:4%"><col style="width:7%">${'<col style="width:7.5%">'.repeat(8)}</colgroup>
              <thead>
                <tr>
                  <th rowspan="2">科目</th><th rowspan="2">品名</th><th rowspan="2">単位</th><th rowspan="2">単価</th>
                  <th colspan="2">月初在庫</th><th colspan="2">当月購入</th><th colspan="2">月末在庫</th><th colspan="2">当月使用</th>
                </tr>
                <tr>
                  <th>数量</th><th>金額</th><th>数量</th><th>金額</th><th>数量</th><th>金額</th><th>数量</th><th>金額</th>
                </tr>
              </thead>
              <tbody>${bRows}${bTotal}</tbody>
            </table>
            ${bihinMonthlyHtml}
          </div>
          <div class="exec-col-right">
            ${crimpTable}
            ${ordersPrintSection}
          </div>
        </div>
      </div>`;
    }

    return `<div class="exec-report-print">
      <div style="display:flex;justify-content:space-between;align-items:flex-end;margin-bottom:2mm;border-bottom:1.5pt solid #1f4f37;padding-bottom:1mm;gap:12px;">
        <h2 style="margin:0;border:none;padding:0;white-space:nowrap;flex:none;">幹部会議報告書　${y}年${m}月度</h2>
        <div style="flex:none;margin-left:auto;text-align:right;">${mediansHtml}</div>
      </div>
      <h3>1. 月別集計（${esc(summary.fiscalLabel || '')}　全員の合計）</h3>
      <table>
        <thead><tr><th>月</th><th>普通勤務時間</th><th>残業時間</th><th>勤務時間計</th><th>通常勤務給与</th><th>残業給与</th><th>給与計</th></tr></thead>
        <tbody>${sumRows}${sumTotal}</tbody>
      </table>
      <h3>2. ユニフォーム契約報告（${y}年${m}月度）</h3>
      <div class="exec-contracts-grid">
        ${contractTable('【新規分】', newC)}
        ${contractTable('【入替分】', renC)}
      </div>
      <h3>3. 備品棚卸（${y}年${m}月度）</h3>
      <table class="exec-inventory-table">
        <colgroup><col style="width:9%"><col style="width:20%"><col style="width:4%"><col style="width:7%">${'<col style="width:7.5%">'.repeat(8)}</colgroup>
        <thead>
          <tr>
            <th rowspan="2">科目</th><th rowspan="2">品名</th><th rowspan="2">単位</th><th rowspan="2">単価</th>
            <th colspan="2">月初在庫</th><th colspan="2">当月購入</th><th colspan="2">月末在庫</th><th colspan="2">当月使用</th>
          </tr>
          <tr>
            <th>数量</th><th>金額</th><th>数量</th><th>金額</th><th>数量</th><th>金額</th><th>数量</th><th>金額</th>
          </tr>
        </thead>
        <tbody>${bRows}${bTotal}</tbody>
      </table>
      ${bihinMonthlyHtml}
      ${crimpTable}
      ${ordersPrintSection}
    </div>`;
  }

  async function fitExecReportToPage(report, isA3 = true) {
    await document.fonts.ready;
    const widthMm = isA3 ? 400 : 190;
    const heightMm = isA3 ? 260 : 250;

    const measure = report.cloneNode(true);
    measure.style.cssText = `position:fixed;left:-10000px;top:0;visibility:hidden;width:${widthMm}mm;zoom:1`;
    document.body.append(measure);
    try {
      const pixelsPerMm = measure.getBoundingClientRect().width / widthMm;
      const contentHeight = measure.getBoundingClientRect().height;
      const targetHeightPx = heightMm * pixelsPerMm;
      const scale = contentHeight > targetHeightPx
        ? Math.min(1, targetHeightPx / contentHeight)
        : 1;
      report.style.width = `${widthMm}mm`;
      report.style.zoom = String(scale);
      return {
        paper: isA3 ? 'A3' : 'A4',
        orientation: isA3 ? 'landscape' : 'portrait',
        label: isA3 ? 'A3横（左右2分割）' : 'A4縦',
      };
    } finally {
      measure.remove();
    }
  }

  async function printExecReportPdf() {
    const data = await saveExecContracts(true);
    const sheet = $('#bihincountsheet');
    if (!sheet) return;
    const requested = $('#kintaiexecpaper')?.value || 'A3';
    const isA3 = requested === 'A3';
    sheet.innerHTML = buildExecPrintHtml(data, isA3);
    const pageInfo = await fitExecReportToPage(sheet.querySelector('.exec-report-print'), isA3);
    $('#kintaiexecstatus').textContent = `${pageInfo.label}・1枚で印刷します。`;
    document.body.classList.add('printing-bihin-count', 'printing-exec-report');
    let styleEl = document.getElementById('bihin-count-print-page-css');
    if (!styleEl) {
      styleEl = document.createElement('style');
      styleEl.id = 'bihin-count-print-page-css';
      document.head.appendChild(styleEl);
    }
    const marginMm = isA3 ? '10mm' : '8mm';
    // Chromium は無名 @page の size を印刷プレビューの用紙サイズ初期値に優先採用するため、先頭に無名 @page を指定。
    styleEl.textContent = `@page{size:${pageInfo.paper} ${pageInfo.orientation};margin:${marginMm}} @page exec-report-page{size:${pageInfo.paper} ${pageInfo.orientation};margin:${marginMm}}`;
    let cleaned = false;
    const done = () => {
      if (cleaned) return;
      cleaned = true;
      const el = document.getElementById('bihin-count-print-page-css');
      if (el) el.remove();
      document.body.classList.remove('printing-bihin-count', 'printing-exec-report');
      window.removeEventListener('afterprint', done);
    };
    window.addEventListener('afterprint', done);
    setTimeout(() => window.print(), 100);
  }

  window.loadExecReport = loadExecReport;
  window.openExecReport = async function (ym) {
    if (typeof showKintaiSection === 'function') await showKintaiSection('report', ym);
    const panel = $('#kintaiexecpanel');
    if (panel) panel.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };

  function paintPathsImportResult(summary) {
    const box = $('#kintaiimportresult');
    const status = $('#kintaipathsstatus');
    if (status) {
      status.dataset.locked = '1';
      const c = summary.counts || {};
      status.textContent = `パス一覧取込: 更新${c.updated || 0}／追加${c.created || 0}／未照合${c.unmatched || 0}／一覧外保持${c.keptUnlisted || 0}`
        + (summary.reloaded ? '（再読込）' : '');
    }
    if (!box) return;
    const rows = (summary.people || []).map(p => `<tr class="${p.status === '未照合' || p.status === 'エラー' ? 'kintai-ng' : 'kintai-ok'}">
      <td>${esc(p.displayName)}<br><small>${esc(p.employeeCode || '')}${p.retired ? '・退職' : ''}</small></td>
      <td><strong>${esc(p.status)}</strong><div class="kintai-errdetail">${esc(p.detail || '')}</div>
      ${p.path ? `<div class="kintai-errdetail">パス: ${esc(p.path)}</div>` : ''}</td>
    </tr>`).join('');
    const kept = (summary.keptUnlisted || []).map(p =>
      `${esc(p.displayName)}（${esc(p.employeeCode)}）`
    ).join(' ／ ');
    box.hidden = false;
    box.innerHTML = `<h3>出勤簿パス一覧の取込結果</h3>
      <p>一覧に無い対象者は変更していません${kept ? `: ${kept}` : ''}。</p>
      <table class="kintai-result-table"><thead><tr><th>氏名</th><th>結果</th></tr></thead><tbody>${rows}</tbody></table>`;
  }

  async function importPathsFile(file) {
    if (!canManagePaths()) throw Error('出勤簿パス一覧の取込は利用者管理の権限が必要です。');
    if (!file) return;
    if (!/\.xlsx$/i.test(file.name) || file.name.startsWith('~$')) {
      throw Error('Excelファイル（.xlsx）を選んでください。');
    }
    if (file.size > 2000000) throw Error('ファイルが大きすぎます。');
    if (!confirm('出勤簿パス一覧を取り込みます。氏名に対応するフルパスを保存し、退職者を分けます。一覧に無い人は消しません。よろしいですか？')) return;
    const bytes = new Uint8Array(await file.arrayBuffer());
    let binary = '';
    for (let i = 0; i < bytes.length; i += 0x8000) binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
    const summary = await api('/api/kintai/paths-import', { filename: file.name, data: btoa(binary) });
    paintPathsImportResult(summary);
    toast(`パス一覧を取り込みました（更新${summary.counts.updated}／追加${summary.counts.created}）`);
    await loadKintai();
  }

  async function reloadPathsFile() {
    if (!canManagePaths()) throw Error('出勤簿パス一覧の再読込は利用者管理の権限が必要です。');
    if (!confirm('保存済みの出勤簿パス一覧を再読込します。よろしいですか？')) return;
    const summary = await api('/api/kintai/paths-import', { reload: true });
    paintPathsImportResult(summary);
    toast(`パス一覧を再読込しました（更新${summary.counts.updated}／追加${summary.counts.created}）`);
    await loadKintai();
  }

  async function importKintai() {
    if (!canKintai()) throw Error('マーク管理の権限がありません。');
    if (fileInputUnsaved()) {
      const go = confirm('読取元ファイルの入力が未保存です。未保存のパスは取込に使われません。このまま続けますか？');
      if (!go) return;
    }
    if (!confirm('出勤簿から集計を更新します。元ファイルは変更しません。よろしいですか？')) return;
    const summary = await api('/api/kintai/import', { year: fiscalStartYear() });
    lastImportSummary = summary;
    (summary.people || []).forEach(p => applyPersonCode(p.personId, p.employeeCode));
    const counts = summary.counts || {};
    const ok = counts.ok != null ? counts.ok : (summary.people || []).filter(p => p.status === '成功').length;
    const err = counts.error != null ? counts.error : (summary.people || []).filter(p => p.status === 'エラー').length;
    const miss = counts.missing != null ? counts.missing : (summary.people || []).filter(p => p.status === '未取得').length;
    toast(`取込完了: 成功${ok}／エラー${err}／未取得${miss}（詳細は画面の「取込結果の詳細」）`);
    paintImportResult(summary);
    paintKintai();
    await loadKintai();
  }

  async function savePersonFile() {
    if (!canManagePaths()) throw Error('読取元設定は利用者管理の権限が必要です。');
    const personEl = $('#kintaifileperson');
    const fileEl = $('#kintaifileinput');
    const personId = personEl ? Number(personEl.value) : 0;
    const sourceFile = fileEl ? fileEl.value.trim() : '';
    if (!personId) throw Error('対象者を選んでください。');
    // レイアウトは雇用区分で自動選択（layoutId は送らない＝既存の個別指定は保持）
    const body = { personId, sourceFile };
    const saved = await api('/api/kintai/person-file', body);
    if (fileEl) delete fileEl.dataset.touched;
    const person = pack && (pack.people || []).find(x => String(x.id) === String(personId));
    const previousCode = person && person.employeeCode;
    if (person) person.sourceFile = sourceFile;
    if (saved && saved.employeeCode) applyPersonCode(personId, saved.employeeCode);
    paintKintai();
    if (saved && saved.employeeCode && previousCode && previousCode !== saved.employeeCode) {
      toast(`読取元を保存しました。社員番号を ${saved.employeeCode} に更新しました。`);
    } else {
      toast('読取元を保存しました。');
    }
    await loadKintai();
  }

  function paintDaily(data) {
    const status = $('#kintaidailystatus');
    const body = $('#kintaidailytable');
    const cols = (data && data.columns) || [];
    if (status) {
      const who = data && data.displayName ? `${data.displayName}（${data.employeeCode || ''}）` : '';
      const sheet = data && data.sheetName ? `／シート ${data.sheetName}` : '';
      const file = data && data.fileName ? `／${data.fileName}` : '';
      const n = data && data.rows ? data.rows.length : 0;
      const period = data && data.periodStart && data.periodEnd ? `／${data.periodStart}～${data.periodEnd}` : '';
      status.textContent = `${who}${sheet}${file}${period}／${n}日`;
    }
    if (!body) return;
    if (!cols.length) {
      body.innerHTML = '';
      return;
    }
    const tip = (c) => {
      if (c.missing) return `${c.label} ${c.missing}`;
      if (c.sourceLabel && c.sourceLabel !== c.label) return `${c.label}（${c.sourceLabel}）`;
      return c.label;
    };
    const dayCols = cols.filter(c => c.key !== 'total');
    const editable = !!(data && data.canEditWorkDays);
    lastDaily = data || null;
    const workCell = (r) => {
      const value = r.workDays == null ? '' : String(r.workDays);
      const initial = r.workDaysDefault == null ? '' : String(r.workDaysDefault);
      const date = r.date || '';
      if (!editable) return `<td class="kintai-workdays-cell">${esc(value)}</td>`;
      return `<td class="kintai-workdays-cell"><input class="kintai-workdays" type="number" inputmode="decimal" min="0" max="2" step="0.01" aria-label="${esc(date)}の出勤日数" data-date="${esc(date)}" data-default="${esc(initial)}" data-saved="${r.workDaysSaved ? '1' : '0'}" value="${esc(value)}"></td>`;
    };
    const head = dayCols.map((c, i) => `<th scope="col" title="${esc(tip(c))}"${i === 0 ? ' class="kintai-daily-sticky"' : ''}>${esc(c.label)}</th>`).join('') + '<th scope="col">出勤日数</th>';
    const rows = ((data && data.rows) || []).map(r => `<tr>${dayCols.map((c, i) => {
      const text = r[c.key] == null ? '' : String(r[c.key]);
      if (i === 0) return `<th scope="row" class="kintai-daily-sticky kintai-month" title="${esc(tip(c))}">${esc(text)}</th>`;
      return `<td title="${esc(tip(c))}">${esc(text)}</td>`;
    }).join('')}${workCell(r)}</tr>`).join('');
    const totals = (data && data.totals) || [];
    const totalsNote = data && data.totalsNote ? data.totalsNote : '';
    const totalsHtml = totals.length
      ? `<h3 class="kintai-section">合計</h3><p class="kintaimeta">この月シートの集計名と数値です。日付の行とは別で、元の順のままです。${totals.length}件</p><table class="kintai-sheet kintai-daily-sheet kintai-daily-totals"><thead><tr><th scope="col">項目</th><th scope="col">数値</th></tr></thead><tbody>${totals.map(t => `<tr><td class="kintai-daily-total-label">${esc(t.label || '')}</td><td class="kintai-daily-total-value">${esc(t.value || '')}</td></tr>`).join('')}</tbody></table>`
      : (totalsNote ? `<h3 class="kintai-section">合計</h3><p class="kintaimeta">${esc(totalsNote)}</p>` : '');
    const daysHtml = rows
      ? `<table class="kintai-sheet kintai-daily-sheet"><thead><tr>${head}</tr></thead><tbody>${rows}</tbody></table>`
      : `<p class="kintaimeta">${data && data.periodStart ? `${esc(data.periodStart)}～${esc(data.periodEnd)}の` : ''}この月シートに対象の日付がありません。</p>`;
    const totalText = data && data.workDaysTotal != null
      ? (function () {
        let h = data.holidayDaysTotal;
        if (h == null && Array.isArray(data.rows)) {
          let zeroCount = 0, nonzeroCount = 0;
          data.rows.forEach(r => {
            if (r.workDays == null || r.workDays === '') return;
            const n = Number(r.workDays);
            if (!Number.isNaN(n)) { if (n === 0) zeroCount += 1; else nonzeroCount += 1; }
          });
          h = zeroCount + (nonzeroCount - Number(data.workDaysTotal));
        }
        const p = data.paidLeaveDaysTotal;
        const hm = data.totalHm ? ` ／ 普通勤務時間 ${data.ordinaryHm} ／ 残業時間 ${data.overtimeHm} ／ 勤務時間計 ${data.totalHm}` : '';
        return `出勤日数の合計 ${dayText(data.workDaysTotal)}${h != null ? ` ／ 休日数の合計 ${dayText(h)}` : ''}${p != null ? ` ／ 有休の合計 ${dayText(p)}` : ''}${hm}（この月の16日〜15日）`;
      })()
      : '';
    const saveBar = rows
      ? `<p class="kintai-workdays-bar">${editable ? '<button type="button" id="kintaiworkdayssave">出勤日数を保存</button> <button type="button" class="primary" id="kintaipaidleavesave">有休の合計を出勤簿に反映</button>' : ''}<span class="kintaimeta">${esc(totalText)}</span></p>`
      : '';
    const actuals = (data && data.actuals) || [];
    const actualsHtml = actuals.length
      ? `<section><h3 class="kintai-section">実績</h3><p class="kintaimeta">元のExcelに保存されている実績値です。</p><table class="kintai-sheet kintai-daily-sheet kintai-daily-totals"><thead><tr><th scope="col">項目</th><th scope="col">時間</th></tr></thead><tbody>${actuals.map(t => `<tr><td class="kintai-daily-total-label">${esc(t.label || '')}</td><td class="kintai-daily-total-value">${esc(t.value ?? '')}</td></tr>`).join('')}</tbody></table></section>`
      : '';
    body.innerHTML = daysHtml + saveBar + `<div class="kintai-daily-summaries"><section>${totalsHtml}</section>${actualsHtml}</div>`;
  }

  async function saveDailyWorkDays() {
    if (!canKintai()) throw Error('マーク管理の権限がありません。');
    if (!lastDaily) throw Error('日別を表示してから保存してください。');
    const inputs = [...document.querySelectorAll('#kintaidailytable .kintai-workdays')];
    const days = [];
    inputs.forEach(el => {
      const typed = el.value.trim();
      const initial = el.dataset.default || '';
      const wasSaved = el.dataset.saved === '1';
      if (typed !== '' && !Number.isFinite(Number(typed))) throw Error('出勤日数は数値で入れてください。');
      const same = (typed === '' && initial === '') || (typed !== '' && initial !== '' && Number(typed) === Number(initial));
      if (same) {
        if (wasSaved) days.push({ date: el.dataset.date, days: null });
        return;
      }
      days.push({ date: el.dataset.date, days: typed === '' ? null : Number(typed) });
    });
    const saved = await api('/api/kintai/daily/work-days', {
      personId: lastDaily.personId,
      year: lastDaily.year,
      month: lastDaily.month,
      days,
    });
    paintDaily(saved);
    loadKintai().catch(() => {});
    toast('出勤日数・休日数・勤務時間を保存しました。');
  }

  async function saveDailyPaidLeave() {
    if (!canKintai()) throw Error('マーク管理の権限がありません。');
    if (!lastDaily) throw Error('日別を表示してから反映してください。');
    const saved = await api('/api/kintai/daily/paid-leave', {
      personId: lastDaily.personId,
      year: lastDaily.year,
      month: lastDaily.month,
    });
    paintDaily(saved);
    loadKintai().catch(() => {});
    const v = saved.savedPaidLeaveDays != null ? saved.savedPaidLeaveDays : saved.paidLeaveDaysTotal;
    toast(`有給取得日数（${dayText(v)}日）を出勤簿に反映しました。`);
  }

  async function ensurePeoplePack() {
    const year = rememberYear(fiscalStartYear());
    if (pack && Number(pack.fiscalStartYear) === Number(year) && pack.people && pack.months) return;
    const pid = pinnedPersonId || selectedPersonId();
    const qs = new URLSearchParams({ year: String(year) });
    if (pid) qs.set('personId', String(pid));
    pack = await api('/api/kintai?' + qs.toString());
  }

  async function loadKintaiDaily() {
    if (!canKintai()) return;
    await ensurePeoplePack();
    paintFilters();
    const monthSel = $('#kintaidailymonth');
    const personSel = $('#kintaidailyperson');
    const ym = (monthSel && monthSel.value) || dailyYm;
    dailyYm = ym || '';
    const pid = (personSel && personSel.value) ? Number(personSel.value) : (pinnedPersonId || selectedPersonId());
    const status = $('#kintaidailystatus');
    const body = $('#kintaidailytable');
    if (!pid || !ym) {
      if (status) status.textContent = '人と月を選んでください。';
      if (body) body.innerHTML = '';
      return;
    }
    const parts = ym.split('-');
    const data = await api('/api/kintai/daily?personId=' + encodeURIComponent(pid) + '&year=' + encodeURIComponent(parts[0]) + '&month=' + encodeURIComponent(parts[1]));
    paintDaily(data);
  }

  function openDailyMonth(year, month) {
    if (!year || !month) return;
    dailyYm = year + '-' + String(month).padStart(2, '0');
    const pid = selectedPersonId();
    if (pid) pinnedPersonId = pid;
    if (typeof showKintaiSection === 'function') showKintaiSection('daily');
  }

  window.loadKintai = loadKintai;
  window.paintKintai = paintKintai;
  window.importKintai = importKintai;
  window.loadKintaiSummary = loadKintaiSummary;
  window.loadKintaiDaily = loadKintaiDaily;


  let leaveLoading = false;
  let leaveAutoClearTimer = null;
  function canViewLeaveBalances() {
    return canKintai() || (!!currentUser && currentUser.role === 'floor3');
  }
  function clearLeaveCodeResult(msg = '') {
    if (leaveAutoClearTimer) { clearTimeout(leaveAutoClearTimer); leaveAutoClearTimer = null; }
    const input = $('#kintaileavecodeinput');
    const status = $('#kintaileavecodestatus');
    const resBox = $('#kintaileavecoderesult');
    if (input) input.value = '';
    if (status) status.textContent = msg;
    if (resBox) resBox.innerHTML = '';
  }
  function readOnlyAttendanceTableHtml(p) {
    if (!p || !Array.isArray(p.months) || !p.months.length) return '';
    const cols = [
      '月', '出勤日数', '休日数', '累計休日数', '年間休日残数',
      '有給取得日数', '有給累計取得日数', '有給残数', '有給休暇起算日',
      '普通勤務時間', '残業時間', '勤務時間計',
    ];
    const head = cols.map(name => `<th>${esc(name)}</th>`).join('');
    const rows = p.months.map(m => {
      const label = `${m.year}/${String(m.month).padStart(2, '0')}`;
      return `<tr>
        <td class="kintai-month">${esc(label)}</td>
        ${sheetCell(dayText(m.workDays))}
        ${sheetCell(m.holidayDays == null ? (m.workDays != null ? '未確定' : '') : dayText(m.holidayDays))}
        ${sheetCell(dayText(m.holidayCumulative))}
        ${m.holidayRemaining == null
          ? `<td class="kintai-blank" title="${esc(m.holidayAllowanceNote || '')}">${esc(m.holidayAllowanceNote || '')}</td>`
          : sheetCell(dayText(m.holidayRemaining))}
        ${sheetCell(dayText(m.paidLeaveDays))}
        ${sheetCell(dayText(m.paidLeaveCumulative))}
        ${m.paidLeaveShowsRead
          ? `<td title="${esc(m.paidLeaveRemainingNote || 'この取得日に読み取った現保有数です。')}">${esc(dayText(m.paidLeaveRemaining))}</td>`
          : '<td class="kintai-blank"></td>'}
        ${sheetCell(m.paidLeaveBaseDate || '')}
        ${sheetCell(m.ordinaryHm)}
        ${sheetCell(m.overtimeHm)}
        ${sheetCell(m.totalHm)}
      </tr>`;
    }).join('');
    const fy = p.fiscalStartYear ? `${p.fiscalStartYear}年2月〜${p.fiscalStartYear + 1}年1月` : '';
    return `
      <div style="margin-top:14px;">
        <div style="font-weight:bold;color:#1b5e20;margin-bottom:6px;font-size:0.95rem;">
          出勤簿・休日数${fy ? `（${esc(fy)}）` : ''}
        </div>
        <div class="kintai-tablewrap">
          <table class="kintai-sheet kintai-person-sheet"><thead><tr>${head}</tr></thead><tbody>${rows}</tbody></table>
        </div>
      </div>
    `;
  }
  function paintLeaveLookupResult(data) {
    const status = $('#kintaileavecodestatus');
    const resBox = $('#kintaileavecoderesult');
    if (!resBox) return;
    if (leaveAutoClearTimer) { clearTimeout(leaveAutoClearTimer); leaveAutoClearTimer = null; }
    const list = data.people || [];
    if (!list.length) {
      if (status) status.textContent = data.notFound ? `番号「${data.queriedCode || ''}」に該当する従業員が見つかりませんでした。` : '';
      resBox.innerHTML = '';
      return;
    }
    if (status) status.textContent = '確認が終わったら「表示を消す」を押してください（60秒後に自動で消えます）。';
    resBox.innerHTML = list.map(p => `
      <div style="margin-top:12px;">
        <div style="max-width:560px;padding:18px 20px;background:#f1f8f2;border:2px solid #2e7d32;border-radius:10px;">
          <div style="font-size:0.9rem;color:#555;margin-bottom:4px;">社員番号：${esc(p.employeeCode || '')}${p.employment ? `（${esc(EMP[p.employment] || p.employment)}）` : ''}</div>
          <div style="font-size:1.35rem;font-weight:bold;color:#1b5e20;margin-bottom:10px;">${esc(p.name)}</div>
          <div style="display:flex;align-items:baseline;gap:10px;margin-bottom:6px;">
            <span style="font-size:0.95rem;color:#444;">現在の有休残数：</span>
            <strong style="font-size:2rem;color:#1b5e20;">${p.balance == null ? '未登録' : esc(p.balance) + '日'}</strong>
          </div>
          <div style="font-size:0.85rem;color:#666;">更新日：${esc(p.updatedAt ? new Date(p.updatedAt).toLocaleDateString('ja-JP') : '未更新')}</div>
        </div>
        ${readOnlyAttendanceTableHtml(p)}
      </div>
    `).join('');
    leaveAutoClearTimer = setTimeout(() => clearLeaveCodeResult('一定時間が経過したため表示を消去しました。'), 60000);
  }
  async function lookupLeaveBalanceByCode() {
    if (!canViewLeaveBalances()) return;
    const input = $('#kintaileavecodeinput');
    const groupEl = $('#kintaileavegroup');
    const status = $('#kintaileavecodestatus');
    const raw = (input ? input.value : '').normalize('NFKC').trim();
    const group = groupEl ? groupEl.value : 'staff';
    if (!raw) {
      clearLeaveCodeResult('社員番号（3桁）を入力してください。');
      if (input) input.focus();
      return;
    }
    if (status) status.textContent = '確認中…';
    try {
      const qs = new URLSearchParams({ code: raw, group });
      const data = await api('/api/kintai/leave-balance?' + qs.toString());
      if (input) input.value = '';
      // 二重防御: 入力番号・区分に一致する人のみ表示
      const normDigits = /^\d+$/.test(raw) ? raw.replace(/^0+/, '') : '';
      const filtered = (data.people || []).filter(p => {
        const ec = String(p.employeeCode || '').normalize('NFKC').trim();
        if (!ec) return false;
        const ecDigits = /^\d+$/.test(ec) ? ec.replace(/^0+/, '') : '';
        const codeMatch = ec.toLowerCase() === raw.toLowerCase() || (normDigits && ecDigits === normDigits);
        if (!codeMatch) return false;
        if (group === 'staff' && p.employment && !['regular', 'contract'].includes(p.employment)) return false;
        if (group === 'part' && p.employment && p.employment !== 'part') return false;
        return true;
      });
      paintLeaveLookupResult({ ...data, queriedCode: raw, notFound: filtered.length === 0, people: filtered });
    } catch (e) {
      if (status) status.textContent = e.message || '照会に失敗しました。';
    }
  }
  function paintLeaveBalances(data) {
    const readOnly = !!data.readOnly || !canKintai();
    const isOwner = !!currentUser && currentUser.role === 'owner';
    document.querySelectorAll('.kintai-leave-admin-only').forEach(el => { el.hidden = readOnly; });
    const lookupBox = $('#kintaileavelookup');
    const ownerHead = $('#kintaileavelookupownerhead');
    if (lookupBox) lookupBox.hidden = !(readOnly || isOwner);
    if (ownerHead) ownerHead.hidden = !(!readOnly && isOwner);
    if (readOnly) {
      clearLeaveCodeResult('');
      const input = $('#kintaileavecodeinput');
      if (input) setTimeout(() => input.focus(), 50);
      return;
    }
    const summary = $('#kintaileavesummary');
    if (summary) summary.textContent = '有給の現保有数（管理簿の集計セルから読取）';
    const head = $('#kintaileavehead');
    const body = $('#kintaileaverows');
    if (head) head.innerHTML = '<tr><th>従業員</th><th>集計セル</th><th>現保有数</th><th>確認事項</th><th>最終読取</th></tr>';
    body.innerHTML = (data.people || []).map(p => `<tr>
      <td>${esc(p.name)}<br><small>${esc(p.employeeCode)}${p.retired ? '／退職' : ''}</small></td>
      <td><input class="kintai-leave-cell" data-person="${p.personId}" value="${esc(p.cell)}" placeholder="K3" maxlength="12" aria-label="${esc(p.name)}の集計セル"></td>
      <td>${p.balance == null ? '' : esc(p.balance) + '日'}</td>
      <td>${esc(p.note || '')}</td>
      <td>${esc(p.updatedAt ? new Date(p.updatedAt).toLocaleString('ja-JP') : '')}<br><small>${esc(p.filename || '')}</small></td>
    </tr>`).join('');
  }
  async function loadLeaveBalances() {
    if (!canViewLeaveBalances()) return;
    paintLeaveBalances(await api('/api/kintai/leave-balance'));
  }
  window.loadKintaiLeaveBalances = loadLeaveBalances;
  async function saveLeaveBalances(action) {
    if (leaveLoading) return;
    leaveLoading = true;
    const status = $('#kintaileavestatus');
    const password = $('#kintaileavepassword');
    const applyBtn = $('#kintaileaveapply');
    $('#kintaileavesave').disabled = $('#kintaileaveupdate').disabled = true;
    if (applyBtn) applyBtn.disabled = true;
    try {
      const people = Array.from(document.querySelectorAll('.kintai-leave-cell')).map(el => ({
        personId: Number(el.dataset.person), cell: el.value.trim(),
      }));
      const payload = { action, people };
      if (action === 'update') {
        const file = $('#kintaileavefile').files[0];
        if (!file || !file.name.toLowerCase().endsWith('.xlsx') || file.size > 10 * 1024 * 1024) throw Error('10MB以下の.xlsxを選択してください。');
        payload.filename = file.name;
        payload.data = await new Promise((resolve, reject) => {
          const reader = new FileReader();
          reader.onload = () => resolve(String(reader.result).split(',')[1]);
          reader.onerror = () => reject(Error('Excelを読み込めません。'));
          reader.readAsDataURL(file);
        });
        payload.password = password.value;
      }
      status.textContent = action === 'apply' ? '現保有数を出勤簿に反映しています…' : (action === 'update' ? '集計シートを読み取っています…' : 'セル位置を保存しています…');
      const data = await api('/api/kintai/leave-balance', payload);
      paintLeaveBalances(data);
      status.textContent = action === 'apply'
        ? `読み込んだ現保有数を出勤簿の有給残数に反映しました（${data.appliedCount || 0}名）。`
        : (action === 'update' ? '現保有数を更新しました。空欄や確認事項がある行は内容を確認してください。' : 'セル位置を保存しました。変更した行の前回値は消去しました。');
      if (action === 'apply') toast('有給残数を出勤簿に反映しました。');
      await loadKintai();
      const roster = $('#kintairoster');
      if (roster && !roster.hidden) await loadKintaiRoster();
    } catch (e) {
      status.textContent = e.message || '読み取りに失敗しました。';
    } finally {
      password.value = '';
      leaveLoading = false;
      $('#kintaileavesave').disabled = $('#kintaileaveupdate').disabled = false;
      if (applyBtn) applyBtn.disabled = false;
    }
  }

  function bindKintaiControls() {
    bindLabelBilling();
    const reportExport = $('#kintaireportexport');
    if (reportExport) reportExport.onclick = async () => {
      reportExport.disabled = true;
      try {
        const pid = selectedPersonId();
        if (!pid) throw Error('対象者を選択してください。');
        const qs = new URLSearchParams({ year: String(fiscalStartYear()), personId: String(pid) });
        const response = await fetch('/api/kintai/report/xlsx?' + qs, { credentials: 'same-origin' });
        if (!response.ok) {
          const error = await response.json();
          throw Error(error.error || 'Excel出力に失敗しました。');
        }
        const blob = await response.blob();
        const disposition = response.headers.get('Content-Disposition') || '';
        const match = disposition.match(/filename\*=UTF-8''([^;]+)/i);
        const a = document.createElement('a');
        const url = URL.createObjectURL(blob);
        a.href = url;
        a.download = match ? decodeURIComponent(match[1]) : `勤怠通知_${fiscalStartYear()}年度.xlsx`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
      } catch (e) { toast(e.message); }
      finally { reportExport.disabled = false; }
    };
    const year = $('#kintaiyear');
    const importYear = $('#kintaiimportyear');
    const summaryYear = $('#kintaisummaryyear');
    const dailyYear = $('#kintaidailyyear');
    const person = $('#kintaiperson');
    const dailyPerson = $('#kintaidailyperson');
    const dailyMonth = $('#kintaidailymonth');
    const refresh = $('#kintairefresh');
    const summaryRefresh = $('#kintaisummaryrefresh');
    const dailyRefresh = $('#kintaidailyrefresh');
    const imp = $('#kintaiimport');
    const saveFile = $('#kintaifilesave');
    const fileInput = $('#kintaifileinput');
    const filePerson = $('#kintaifileperson');
    const onYear = (el, load) => {
      if (!el) return;
      el.onchange = () => {
        rememberYear(el.value);
        syncYearValue(chosenYear);
        load().catch(e => toast(e.message));
      };
    };
    onYear(year, loadKintai);
    onYear(importYear, loadKintai);
    onYear(summaryYear, loadKintaiSummary);
    onYear(dailyYear, loadKintaiDaily);
    if (person) person.onchange = () => {
      pinnedPersonId = person.value ? Number(person.value) : null;
      loadKintai().catch(e => toast(e.message));
    };
    const filter = $('#kintaifilter');
    if (filter) filter.onchange = () => {
      peopleFilter = filter.value || 'all';
      const people = visiblePeople();
      const cur = person && person.value;
      if (!people.some(p => String(p.id) === String(cur))) {
        pinnedPersonId = people[0] ? people[0].id : null;
        loadKintai().catch(e => toast(e.message));
      } else paintKintai();
    };
    if (refresh) refresh.onclick = () => loadKintai().catch(e => toast(e.message));
    const leavePanel = $('#kintaileavepanel');
    if (leavePanel && !leavePanel.dataset.bound) {
      leavePanel.dataset.bound = '1';
      $('#kintaileaverows').addEventListener('input', e => {
        if (!e.target.matches('.kintai-leave-cell')) return;
        const cells = e.target.closest('tr').cells;
        cells[2].textContent = '';
        cells[3].textContent = 'セル位置が未保存です';
      });
      $('#kintaileavesave').onclick = () => saveLeaveBalances('save');
      $('#kintaileaveupdate').onclick = () => saveLeaveBalances('update');
      if ($('#kintaileaveapply')) $('#kintaileaveapply').onclick = () => saveLeaveBalances('apply');
    }
    const leaveCodeForm = $('#kintaileavecodeform');
    if (leaveCodeForm && !leaveCodeForm.dataset.bound) {
      leaveCodeForm.dataset.bound = '1';
      leaveCodeForm.addEventListener('submit', e => { e.preventDefault(); lookupLeaveBalanceByCode(); });
      const leaveCodeSubmit = $('#kintaileavecodesubmit');
      if (leaveCodeSubmit) leaveCodeSubmit.addEventListener('click', e => { e.preventDefault(); lookupLeaveBalanceByCode(); });
      const leaveCodeClear = $('#kintaileavecodeclear');
      if (leaveCodeClear) leaveCodeClear.addEventListener('click', () => {
        clearLeaveCodeResult('');
        const inp = $('#kintaileavecodeinput');
        if (inp) inp.focus();
      });
    }
    const rosterBtn = $('#kintairosteropen');
    if (rosterBtn) rosterBtn.onclick = () => {
      const roster = $('#kintairoster');
      if (!roster) return;
      roster.hidden = !roster.hidden;
      rosterBtn.textContent = roster.hidden ? '全員の累計' : '全員の累計を閉じる';
      if (!roster.hidden) {
        roster.innerHTML = '<p class="kintaimeta" role="status">読み込み中です。</p>';
        roster.scrollIntoView({ block: 'nearest' });
        loadKintaiRoster().catch(e => toast(e.message));
      }
    };
    const rosterBox = $('#kintairoster');
    if (rosterBox && !rosterBox.dataset.datebound) {
      rosterBox.dataset.datebound = '1';
      rosterBox.addEventListener('click', (e) => {
        if (!e.target.closest('#kintairosterdatesave')) return;
        saveRosterDates().catch(err => toast(err.message));
      });
    }
    if (summaryRefresh) summaryRefresh.onclick = () => loadKintaiSummary().catch(e => toast(e.message));
    const execMonth = $('#kintaiexecmonth');
    if (execMonth) execMonth.onchange = () => loadExecReport().catch(e => toast(e.message));
    $('#kintaiexecpanel')?.addEventListener('input', e => {
      if (e.target.closest('.kintai-exec-grids')) execContractsDirty = true;
    });
    const execAdd = $('#kintaiexecaddslot');
    if (execAdd) execAdd.onclick = () => addExecContractSlot();
    const execSsImport = $('#kintaiexecssimport');
    if (execSsImport) execSsImport.onclick = () => importExecFromSizeSheets().catch(e => toast(e.message));
    const execSave = $('#kintaiexecsave');
    if (execSave) execSave.onclick = () => saveExecContracts(false).catch(e => toast(e.message));
    const execXlsx = $('#kintaiexecxlsx');
    if (execXlsx) execXlsx.onclick = () => exportExecReportXlsx().catch(e => toast(e.message));
    const execPdf = $('#kintaiexecpdf');
    if (execPdf) execPdf.onclick = () => printExecReportPdf().catch(e => toast(e.message));
    paintExecReport(null);
    if (dailyPerson) dailyPerson.onchange = () => {
      pinnedPersonId = dailyPerson.value ? Number(dailyPerson.value) : null;
      loadKintaiDaily().catch(e => toast(e.message));
    };
    if (dailyMonth) dailyMonth.onchange = () => {
      dailyYm = dailyMonth.value || '';
      loadKintaiDaily().catch(e => toast(e.message));
    };
    if (dailyRefresh) dailyRefresh.onclick = () => loadKintaiDaily().catch(e => toast(e.message));
    const dailyPaidBtn = $('#kintaidailypaidleavesave');
    if (dailyPaidBtn) dailyPaidBtn.onclick = () => saveDailyPaidLeave().catch(e => toast(e.message));
    const dailyTable = $('#kintaidailytable');
    if (dailyTable && !dailyTable.dataset.workdaybound) {
      dailyTable.dataset.workdaybound = '1';
      dailyTable.addEventListener('click', (e) => {
        if (e.target.closest('#kintaipaidleavesave')) {
          saveDailyPaidLeave().catch(err => toast(err.message));
          return;
        }
        if (!e.target.closest('#kintaiworkdayssave')) return;
        saveDailyWorkDays().catch(err => toast(err.message));
      });
    }
    const dayTable = $('#kintaitable');
    if (dayTable && !dayTable.dataset.daybound) {
      dayTable.dataset.daybound = '1';
      dayTable.addEventListener('click', (e) => {
        const button = e.target.closest('.kintai-daylink');
        if (!button) return;
        openDailyMonth(Number(button.dataset.year), Number(button.dataset.month));
      });
    }
    if (imp) imp.onclick = () => {
      if (importYear && importYear.value) rememberYear(importYear.value);
      importKintai().catch(e => toast(e.message));
    };
    if (saveFile) saveFile.onclick = () => savePersonFile().catch(e => toast(e.message));
    const pathsImportBtn = $('#kintaipathsimport');
    const pathsReloadBtn = $('#kintaipathsreload');
    const pathsFile = $('#kintaipathsfile');
    if (pathsImportBtn && pathsFile) {
      pathsImportBtn.onclick = () => { pathsFile.value = ''; pathsFile.click(); };
      pathsFile.onchange = () => {
        const file = pathsFile.files && pathsFile.files[0];
        pathsFile.value = '';
        importPathsFile(file).catch(e => toast(e.message));
      };
    }
    if (pathsReloadBtn) pathsReloadBtn.onclick = () => reloadPathsFile().catch(e => toast(e.message));
    if (fileInput) fileInput.addEventListener('input', () => { fileInput.dataset.touched = '1'; });
    if (filePerson) filePerson.onchange = () => { if (fileInput) delete fileInput.dataset.touched; syncFileInputFromPerson(); };
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', bindKintaiControls);
  else bindKintaiControls();
})();
