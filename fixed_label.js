/* 定型書式の印刷HTML。組み込み書式と、登録した書式（固定文字・部署チェック）のプレビューを作る。
 * このファイルは指示書を更新しない。書式の保存は fixed_label_formats.py が行う。 */
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else Object.assign(root, api);
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  /* Customer-specific words come from the server (local_terms, /local-terms.js), not from the code. */
  const LT = (key) => {
    const terms = (typeof globalThis !== 'undefined' && globalThis.LOCAL_TERMS) || {};
    return Object.prototype.hasOwnProperty.call(terms, key) ? String(terms[key] || '') : '';
  };
  /* A4横 297×210mm・余白0。
   * cells: 2×2の4分割（1枠 148.5×105mm）。枚数はA4用紙枚数（全ページ4枠印字）。
   * page-image: 元PDFの1ページ（既に4面）をそのまま1枚の書式として全面配置。分割・複製しない。 */
  const FIXED_LABEL_CSS =
    '@page{size:A4 landscape;margin:0}' +
    '*{box-sizing:border-box}' +
    'html,body{margin:0;padding:0;background:white;color:black;' +
    'font-family:"Yu Gothic","YuGothic",Meiryo,"MS Gothic","Hiragino Kaku Gothic ProN","Noto Sans CJK JP","Noto Sans JP","IPAexGothic","IPAGothic",sans-serif}' +
    '.page{width:297mm;height:210mm;position:relative;display:grid;' +
    'grid-template-columns:148.5mm 148.5mm;grid-template-rows:105mm 105mm;' +
    'break-after:page;page-break-after:always;overflow:hidden}' +
    '.page:last-child{break-after:auto;page-break-after:auto}' +
    /* 中央の破線切り取り線（縦・横）— cells 書式のみ */
    '.page::before,.page::after{content:"";position:absolute;z-index:2;pointer-events:none;' +
    'border:0 solid #888}' +
    '.page::before{left:148.5mm;top:0;bottom:0;width:0;' +
    'border-left:1px dashed #888;transform:translateX(-0.5px)}' +
    '.page::after{top:105mm;left:0;right:0;height:0;' +
    'border-top:1px dashed #888;transform:translateY(-0.5px)}' +
    '.cell{width:148.5mm;height:105mm;padding:7mm 8mm 6mm;display:flex;flex-direction:column;' +
    'align-items:stretch;justify-content:flex-start;overflow:hidden;position:relative}' +
    '.title{text-align:center;font-weight:700;font-size:26pt;line-height:1.2;' +
    'letter-spacing:.04em;margin:0 0 5mm}' +
    '.checks{display:flex;flex-direction:column;gap:3.2mm;margin:0 0 5mm;flex:0 0 auto}' +
    '.checkrow{display:grid;align-items:center;column-gap:2mm;row-gap:0;width:100%}' +
    '.checkrow.four{grid-template-columns:repeat(4,minmax(0,1fr))}' +
    /* 上段4列に揃えたうえで「工場長」だけ右へ足す */
    '.checkrow.five{grid-template-columns:repeat(4,minmax(0,1fr)) auto;column-gap:1.5mm}' +
    '.check{display:flex;align-items:center;gap:.35mm;font-size:13.5pt;line-height:1.25;' +
    'font-weight:500;white-space:nowrap;min-width:0}' +
    '.check .box{flex:0 0 auto;font-size:14pt;line-height:1;font-weight:400}' +
    /* NO.＿＿＿ と「様」は縦に分離。様は右下、左に手書き氏名スペース */
    '.idblock{display:flex;flex-direction:column;flex:1 1 auto;min-height:0;' +
    'margin:2mm 0 0}' +
    '.no{display:flex;align-items:flex-end;gap:2mm;flex:0 0 auto;min-width:0;' +
    'width:42%;max-width:48%;margin-top:1mm}' +
    '.no .label{font-size:16pt;font-weight:700;letter-spacing:.06em;line-height:1;flex:0 0 auto}' +
    '.no .line{flex:1 1 auto;border-bottom:1.6px solid #000;height:0;min-width:28mm;margin-bottom:1px}' +
    '.name-row{display:flex;justify-content:flex-end;align-items:flex-end;' +
    'flex:1 1 auto;min-height:18mm;margin-top:2mm}' +
    '.sama{font-size:42pt;font-weight:700;line-height:1;flex:0 0 auto;padding:0 1mm 0 0}' +
    '.footer{margin-top:auto;text-align:center;font-size:18pt;font-weight:700;' +
    'letter-spacing:.08em;line-height:1.2;padding-top:2mm;white-space:pre}' +
    /* page-image: 元スキャン1ページをA4横全面に。追加枠・内側余白・CSS回転なし */
    '.page.page-image{display:block;padding:0;margin:0;' +
    'grid-template-columns:none;grid-template-rows:none}' +
    '.page.page-image::before,.page.page-image::after{content:none;display:none}' +
    '.page.page-image .sheetimg{display:block;width:297mm;height:210mm;margin:0;padding:0;' +
    'border:0;object-fit:contain;object-position:center;background:white}' +
    /* 〇〇：枠付きカード。店舗チェック2列→横線→氏名欄（様）→横線→【備考】枠→エンパイアー */
    '.cell.hm{padding:5mm 5.5mm}' +
    '.hm .frame{flex:1 1 auto;display:flex;flex-direction:column;border:1.2px solid #000;padding:5mm 6mm 2mm;min-height:0}' +
    '.hm .stores{display:grid;grid-template-columns:1fr 1fr;column-gap:4mm;flex:0 0 auto}' +
    '.hm .col{display:flex;flex-direction:column;gap:1.6mm}' +
    '.hm .store{display:flex;align-items:center;gap:2.5mm;font-size:11pt;line-height:1.25;font-weight:400;white-space:nowrap}' +
    '.hm .box{flex:0 0 auto;display:inline-block;width:3.2mm;height:3.2mm;border:1px solid #000;position:relative}' +
    '.hm .rule{border-top:1px solid #000;margin:3mm 0 0;flex:0 0 auto}' +
    '.hm .namearea{flex:1 1 auto;display:flex;justify-content:flex-end;align-items:flex-end;min-height:12mm;padding:0 1mm 1.5mm 0}' +
    '.hm .sama{font-size:26pt;font-weight:700;line-height:1}' +
    '.hm .memo{display:flex;align-items:flex-start;gap:1.5mm;margin-top:2.5mm;flex:0 0 auto}' +
    '.hm .memo .label{font-size:8.5pt;font-weight:700;padding-top:2mm;white-space:nowrap}' +
    '.hm .memo .memobox{flex:1 1 auto;height:12mm;border:1px solid #000}' +
    '.hm .maker{text-align:right;font-size:6pt;line-height:1;margin-top:.8mm;flex:0 0 auto}' +
    /* 登録した固定文字書式。各段の空白（納品日　月　日）は潰さない */
    '.cell.tiers{justify-content:center;align-items:center;gap:4mm;padding:10mm 8mm}' +
    '.cell.tiers .tierline{text-align:center;font-weight:700;line-height:1.35;letter-spacing:.06em;' +
    'white-space:pre-wrap;overflow-wrap:anywhere;width:100%}' +
    '.checkrow.cols2{grid-template-columns:repeat(2,minmax(0,1fr))}' +
    '.checkrow.cols3{grid-template-columns:repeat(3,minmax(0,1fr))}' +
    '.cell.depts .check{white-space:normal;overflow-wrap:anywhere}' +
    '.cell.depts .checks.tight{gap:1.6mm;margin-bottom:2mm}' +
    /* 店舗名は顧客名と同じ行の右。空のときはこの行を作らず、余白も足さない */
    '.cell.depts .title-row{display:flex;flex-direction:row;flex-wrap:nowrap;justify-content:center;' +
    'align-items:baseline;gap:1em;width:100%;max-width:100%;min-width:0}' +
    '.cell.depts .title-row .title-customer,.cell.depts .title-row .title-store{flex:0 1 auto;min-width:0;' +
    'max-width:100%;font-weight:700;line-height:1.2;letter-spacing:.04em;overflow-wrap:anywhere;' +
    'word-break:break-word}' +
    /* パンツ股下・交換品（文字列直接描画） */
    '.cell.pr-card{padding:8mm 12mm 6mm 10mm;display:flex;flex-direction:column;box-sizing:border-box;position:relative;overflow:hidden}' +
    '.pr-card .pr-header{margin-left:auto;display:flex;flex-direction:column;gap:1.2mm;font-size:13pt;font-weight:700;line-height:1.2}' +
    '.pr-card .pr-row{display:flex;align-items:center;justify-content:flex-end}' +
    '.pr-card .pr-lbl{margin-right:4.5mm;letter-spacing:.05em}' +
    '.pr-card .pr-opt{width:12mm;text-align:center;letter-spacing:.1em}' +
    '.pr-card .pr-box{display:inline-block;font-size:13pt;font-weight:400;margin-right:2mm}' +
    '.pr-card .pr-lbl-exchange{width:24mm;letter-spacing:.05em;text-align:left}' +
    '.pr-card .pr-name-line{border-bottom:1.8px solid #000;width:66%;margin-top:1.5mm;height:0}' +
    '.pr-card .pr-sama-wrap{display:flex;justify-content:flex-end;align-items:flex-end;margin-top:1.5mm;height:16mm;padding-right:5mm}' +
    '.pr-card .pr-sama{font-size:34pt;font-weight:700;line-height:1}' +
    '.pr-card .pr-middle{display:flex;align-items:baseline;margin-top:1mm;font-size:24pt;font-weight:700;letter-spacing:.02em}' +
    '.pr-card .pr-pants{font-size:24pt;font-weight:900}' +
    '.pr-card .pr-cross{font-size:22pt;margin-left:20mm;font-weight:700}' +
    '.pr-card .pr-inseam{font-size:24pt;font-weight:900;margin-left:auto}' +
    '.pr-card .pr-cm{font-size:22pt;font-weight:900;margin-left:14mm}' +
    '.pr-card .pr-bottom{display:flex;align-items:baseline;margin-top:auto;margin-bottom:2mm;font-size:26pt;font-weight:900}' +
    '.pr-card .pr-hope{font-size:26pt;font-weight:900;letter-spacing:.04em}' +
    '.pr-card .pr-slash{font-size:24pt;margin-left:20mm;font-weight:700}' +
    '.pr-card .pr-paren-l{font-size:24pt;margin-left:18mm;font-weight:700}' +
    '.pr-card .pr-paren-r{font-size:24pt;margin-left:18mm;font-weight:700}';

  function escText(value) {
    return String(value == null ? '' : value).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  }

  /* パンツ股下・交換品：文字列と罫線を直接ベクター描画。A4横4分割用。 */
  function pantsRepairCellHtml() {
    return (
      '<section class="cell pr-card">' +
      '<div class="pr-header">' +
      '<div class="pr-row"><span class="pr-lbl">その他</span><span class="pr-opt">あり</span><span class="pr-opt">なし</span></div>' +
      '<div class="pr-row"><span class="pr-box">□</span><span class="pr-lbl-exchange">交換品</span></div>' +
      '<div class="pr-row"><span class="pr-lbl">バーコード貼り</span><span class="pr-opt">済</span><span class="pr-opt">無</span></div>' +
      '</div>' +
      '<div class="pr-name-line"></div>' +
      '<div class="pr-sama-wrap"><span class="pr-sama">様</span></div>' +
      '<div class="pr-middle">' +
      '<span class="pr-pants">パンツ</span><span class="pr-cross">×</span>' +
      '<span class="pr-inseam">股下</span><span class="pr-cm">cm</span>' +
      '</div>' +
      '<div class="pr-bottom">' +
      '<span class="pr-hope">希望日</span><span class="pr-slash">/</span>' +
      '<span class="pr-paren-l">（</span><span class="pr-paren-r">）</span>' +
      '</div>' +
      '</section>'
    );
  }

  /* 〇〇書式：stores を左列 leftCount 件・残りを右列。チェック欄は空の□（手書きでチェック）。 */
  function himawariCellHtml(format) {
    const item = (name) => `<div class="store"><span class="box"></span>${escText(name)}</div>`;
    const left = format.stores.slice(0, format.leftCount);
    const right = format.stores.slice(format.leftCount);
    return (
      '<section class="cell hm"><div class="frame">' +
      `<div class="stores"><div class="col">${left.map(item).join('')}</div><div class="col">${right.map(item).join('')}</div></div>` +
      '<div class="rule"></div>' +
      '<div class="namearea"><div class="sama">様</div></div>' +
      '<div class="rule" style="margin-top:0"></div>' +
      '<div class="memo"><span class="label">【備考】</span><div class="memobox"></div></div>' +
      '<div class="maker">エンパイアー</div>' +
      '</div></section>'
    );
  }

  function himawari(id, no, leftCount, stores) {
    const prefix = LT('fl.hm.prefix');
    const filled = stores.filter(Boolean);
    return {
      id, name: prefix && filled.length ? prefix + no : '', kind: 'cells', leftCount,
      stores: filled.map((s) => prefix + s),
      buildCellHtml() { return himawariCellHtml(this); },
    };
  }

  const FIXED_LABEL_FORMATS = [
    {
      id: 'daruma-zenibako',
      name: LT('fl.b1.name'),
      kind: 'cells',
      buildCellHtml: function buildDarumaZenibakoCell() {
        const row = (cls, items) =>
          `<div class="checkrow ${cls}">${items
            .map((t) => `<div class="check"><span class="box">□</span>${t}</div>`)
            .join('')}</div>`;
        return (
          '<section class="cell">' +
          '<div class="title">' + escText(LT('fl.b1.name')) + '</div>' +
          '<div class="checks">' +
          row('four', ['製造１課', '製造２課', '製造３課', '製造４課']) +
          row('four', ['製造部', '設備保全課', '商品部', '新規事業部']) +
          row('five', ['衛生', '清掃', '営業部', '貸出用', '工場長']) +
          '</div>' +
          fixedLabelNameBlockHtml() +
          '</section>'
        );
      },
    },
    {
      id: 'nittetuft-2239',
      name: LT('fl.b2.name'),
      kind: 'page-image',
      imageUrl: '/fixed-label/2239-nittetuft.jpg',
      imageFile: 'fixed-label/2239-nittetuft.jpg',
    },
    {
      id: 'rose-delica-2-2240',
      name: LT('fl.b3.name'),
      kind: 'page-image',
      imageUrl: '/fixed-label/2240-rose-delica-2.jpg',
      imageFile: 'fixed-label/2240-rose-delica-2.jpg',
    },
    {
      id: 'rose-delica-1-2241',
      name: LT('fl.b4.name'),
      kind: 'page-image',
      imageUrl: '/fixed-label/2241-rose-delica-1.jpg',
      imageFile: 'fixed-label/2241-rose-delica-1.jpg',
    },
    {
      /* 元PDFは /Rotate 180。同梱 JPEG は抽出時に回転を反映済み（CSS では再回転しない）。 */
      id: 'ishiya-2242',
      name: LT('fl.b5.name'),
      kind: 'page-image',
      imageUrl: '/fixed-label/2242-ishiya.jpg',
      imageFile: 'fixed-label/2242-ishiya.jpg',
      sourcePageRotate: 180,
    },
    {
      id: 'pants-repair',
      name: 'パンツ股下・交換品',
      kind: 'cells',
      buildCellHtml: function buildPantsRepairCell() {
        return pantsRepairCellHtml();
      },
    },
    himawari('himawari-1', '1', 5, [LT('fl.hm1.s1'), LT('fl.hm1.s2'), LT('fl.hm1.s3'), LT('fl.hm1.s4'), LT('fl.hm1.s5'), LT('fl.hm1.s6'), LT('fl.hm1.s7'), LT('fl.hm1.s8'), LT('fl.hm1.s9')]),
    himawari('himawari-2', '2', 4, [LT('fl.hm2.s1'), LT('fl.hm2.s2'), LT('fl.hm2.s3'), LT('fl.hm2.s4'), LT('fl.hm2.s5'), LT('fl.hm2.s6'), LT('fl.hm2.s7')]),
    himawari('himawari-3', '3', 5, [LT('fl.hm3.s1'), LT('fl.hm3.s2'), LT('fl.hm3.s3'), LT('fl.hm3.s4'), LT('fl.hm3.s5'), LT('fl.hm3.s6'), LT('fl.hm3.s7'), LT('fl.hm3.s8'), LT('fl.hm3.s9'), LT('fl.hm3.s10')]),
    himawari('himawari-4', '4', 4, [LT('fl.hm4.s1'), LT('fl.hm4.s2'), LT('fl.hm4.s3'), LT('fl.hm4.s4'), LT('fl.hm4.s5'), LT('fl.hm4.s6'), LT('fl.hm4.s7'), LT('fl.hm4.s8')]),
  ];

  function listFixedLabelFormats() {
    return FIXED_LABEL_FORMATS.filter((f) => f.name).map((f) => {
      return { id: f.id, name: f.name, kind: f.kind || 'cells' };
    });
  }

  function getFixedLabelFormat(id) {
    return FIXED_LABEL_FORMATS.find((f) => f.id === id && f.name) || null;
  }

  function normalizeFixedLabelSheetCount(value) {
    const n = Number(value);
    if (!Number.isInteger(n) || n < 1) return null;
    if (n > 100) return null;
    return n;
  }

  function validateFixedLabelPrintInput(input) {
    const formatId = String((input && input.formatId) || '').trim();
    const format = getFixedLabelFormat(formatId);
    if (!format) return { ok: false, error: '書式を選んでください。' };
    const sheets = normalizeFixedLabelSheetCount(input && input.sheetCount);
    if (sheets == null) {
      return { ok: false, error: '印刷する用紙枚数は1以上の整数で入力してください。' };
    }
    return { ok: true, formatId: format.id, sheetCount: sheets, format };
  }

  function escapeHtmlAttr(value) {
    return String(value || '')
      .replace(/&/g, '&amp;')
      .replace(/"/g, '&quot;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;');
  }

  function resolveFixedLabelImageSrc(format, assetBase) {
    if (!format || format.kind !== 'page-image') return '';
    if (assetBase) {
      const base = String(assetBase).replace(/\/?$/, '/');
      const file = format.imageFile || String(format.imageUrl || '').replace(/^\//, '');
      return base + file.replace(/^\.\//, '');
    }
    return format.imageUrl || '';
  }

  function fixedLabelPageHtml(format, assetBase) {
    if (format.kind === 'page-image') {
      const src = resolveFixedLabelImageSrc(format, assetBase);
      const alt = escapeHtmlAttr(format.name);
      return (
        `<div class="page page-image">` +
        `<img class="sheetimg" src="${escapeHtmlAttr(src)}" alt="${alt}">` +
        `</div>`
      );
    }
    const cell = format.buildCellHtml(assetBase);
    return `<div class="page">${cell}${cell}${cell}${cell}</div>`;
  }

  function fixedLabelPagesHtml(formatId, sheetCount, assetBase) {
    const checked = validateFixedLabelPrintInput({ formatId, sheetCount });
    if (!checked.ok) throw new Error(checked.error);
    const page = fixedLabelPageHtml(checked.format, assetBase);
    return Array.from({ length: checked.sheetCount }, () => page).join('');
  }

  function fixedLabelPreviewHtml(formatId, sheetCount, css, assetBase) {
    const style = css || FIXED_LABEL_CSS;
    const pages = fixedLabelPagesHtml(formatId, sheetCount, assetBase);
    return (
      '<!doctype html><html lang="ja"><head><meta charset="utf-8"><title>定型書式印刷</title><style>' +
      style +
      '@media screen{body{background:#eee;padding:12px}.page{background:white;margin:0 auto 12px;' +
      'box-shadow:0 1px 4px rgba(0,0,0,.12)}}' +
      '</style></head><body>' +
      pages +
      '</body></html>'
    );
  }

  function fixedLabelIsPrintOnly() {
    return true;
  }

  function fixedLabelMutatesOrders() {
    return false;
  }

  const FIXED_LABEL_NAME_LIMIT = 80;
  const FIXED_LABEL_TIER_LIMIT = 40;
  const FIXED_LABEL_CUSTOMER_LIMIT = 40;
  const FIXED_LABEL_DEPT_LIMIT = 16;
  const FIXED_LABEL_DEPT_MAX = 24;
  const FIXED_LABEL_STORE_LIMIT = 40;

  function fixedLabelBuiltinNames() {
    return FIXED_LABEL_FORMATS.map((f) => f.name).filter(Boolean);
  }

  /* NO.＿＿＿・様・新規　交換　その他。組み込みの部署チェック書式と同じ並び。
   * printNo が false のときだけ NO. 行を出さない。様とフッターの位置は idblock のまま。 */
  function fixedLabelNameBlockHtml(options) {
    const printNo = !options || options.printNo !== false;
    return (
      '<div class="idblock">' +
      (printNo ? '<div class="no"><span class="label">NO.</span><span class="line"></span></div>' : '') +
      '<div class="name-row"><div class="sama">様</div></div>' +
      '</div>' +
      '<div class="footer">新規　交換　その他</div>'
    );
  }

  function cleanFixedLabelText(value) {
    if (typeof value !== 'string') return null;
    return value
      .replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F\u200B-\u200F\u202A-\u202E\uFEFF]/g, '')
      .replace(/[\r\n]/g, '')
      .replace(/^[ \t]+|[ \t]+$/g, '');
  }

  function isBlankFixedLabelText(value) {
    return !String(value || '').replace(/[\s\u3000]+/g, '');
  }

  function normalizeFixedLabelPayload(kind, payload) {
    const body = payload && typeof payload === 'object' ? payload : null;
    if (kind === 'tiers') {
      const raw = body && body.lines;
      if (!Array.isArray(raw) || raw.length < 1 || raw.length > 4) {
        return { ok: false, error: '段数は1〜4段から選んでください。' };
      }
      const lines = [];
      for (const item of raw) {
        const text = cleanFixedLabelText(item);
        if (text == null) return { ok: false, error: '各段を文字で入力してください。' };
        if (isBlankFixedLabelText(text)) return { ok: false, error: '選んだ段数の入力欄をすべて入力してください。' };
        if (Array.from(text).length > FIXED_LABEL_TIER_LIMIT) {
          return { ok: false, error: `各段は${FIXED_LABEL_TIER_LIMIT}文字以内で入力してください。` };
        }
        lines.push(text);
      }
      return { ok: true, kind, payload: { lines } };
    }
    if (kind === 'departments') {
      const customer = cleanFixedLabelText(body && body.customer);
      if (customer == null) return { ok: false, error: '顧客名を文字で入力してください。' };
      if (isBlankFixedLabelText(customer)) return { ok: false, error: '顧客名を入力してください。' };
      if (Array.from(customer).length > FIXED_LABEL_CUSTOMER_LIMIT) {
        return { ok: false, error: `顧客名は${FIXED_LABEL_CUSTOMER_LIMIT}文字以内で入力してください。` };
      }
      const raw = body && body.departments;
      if (!Array.isArray(raw) || !raw.length) return { ok: false, error: '部署名を1件以上入力してください。' };
      if (raw.length > FIXED_LABEL_DEPT_MAX) {
        return { ok: false, error: `部署は${FIXED_LABEL_DEPT_MAX}件までです。` };
      }
      const departments = [];
      for (const item of raw) {
        const text = cleanFixedLabelText(item);
        if (text == null) return { ok: false, error: '部署名を文字で入力してください。' };
        if (isBlankFixedLabelText(text)) {
          return { ok: false, error: '空の部署名があります。行を外すか、部署名を入力してください。' };
        }
        if (Array.from(text).length > FIXED_LABEL_DEPT_LIMIT) {
          return { ok: false, error: `部署名は${FIXED_LABEL_DEPT_LIMIT}文字以内で入力してください。` };
        }
        departments.push(text);
      }
      const storeSlot = body.storeSlot === undefined ? false : body.storeSlot;
      if (storeSlot !== true && storeSlot !== false) {
        return { ok: false, error: '店舗名の設定を確認してください。' };
      }
      const payloadOut = { customer, departments };
      if (storeSlot) payloadOut.storeSlot = true;
      const printNo = body.printNo === undefined ? true : body.printNo;
      if (printNo !== true && printNo !== false) {
        return { ok: false, error: 'No.欄の設定を確認してください。' };
      }
      if (!printNo) payloadOut.printNo = false;
      return { ok: true, kind, payload: payloadOut };
    }
    return { ok: false, error: '書式の種類を選んでください。' };
  }

  function validateFixedLabelDraft(input) {
    const name = cleanFixedLabelText(input && input.name);
    if (name == null || isBlankFixedLabelText(name) || Array.from(name).length > FIXED_LABEL_NAME_LIMIT) {
      return { ok: false, error: '保存名を1～80文字で入力してください。' };
    }
    if (fixedLabelBuiltinNames().includes(name)) {
      return { ok: false, error: 'この名前は組み込みの書式で使われています。別の名前にしてください。' };
    }
    const body = normalizeFixedLabelPayload(input && input.kind, input && input.payload);
    if (!body.ok) return body;
    return { ok: true, name, kind: body.kind, payload: body.payload };
  }

  /* 登録前の確認。保存名は不要。店舗名は「印刷時に入れる」書式のときだけ必須で、書式には含めない。 */
  function validateFixedLabelPreviewInput(input) {
    const body = normalizeFixedLabelPayload(input && input.kind, input && input.payload);
    if (!body.ok) return body;
    const sheets = normalizeFixedLabelSheetCount(input && input.sheetCount);
    if (sheets == null) return { ok: false, error: '印刷する用紙枚数は1以上の整数で入力してください。' };
    let storeName = '';
    if (body.kind === 'departments' && body.payload.storeSlot) {
      const store = cleanStoreName(input && input.storeName);
      if (!store.ok) return store;
      storeName = store.storeName;
    }
    const name = cleanFixedLabelText(input && typeof input.name === 'string' ? input.name : '');
    const displayName = name && !isBlankFixedLabelText(name) ? name : '入力中の書式';
    return {
      ok: true,
      name: displayName,
      kind: body.kind,
      payload: body.payload,
      storeName,
      sheetCount: sheets,
    };
  }

  function cleanStoreName(value) {
    const store = cleanFixedLabelText(value == null ? '' : value);
    if (store == null) return { ok: false, error: '店舗名を文字で入力してください。' };
    if (isBlankFixedLabelText(store)) return { ok: false, error: '店舗名を入力してください。' };
    if (Array.from(store).length > FIXED_LABEL_STORE_LIMIT) {
      return { ok: false, error: `店舗名は${FIXED_LABEL_STORE_LIMIT}文字以内で入力してください。` };
    }
    return { ok: true, storeName: store };
  }

  function tierFontSize(lines) {
    const n = lines.reduce((max, line) => Math.max(max, Array.from(line).length), 0);
    if (n <= 6) return 28;
    if (n <= 10) return 24;
    if (n <= 16) return 18;
    if (n <= 24) return 15;
    return 13;
  }

  function customerTitleSize(name) {
    const n = Array.from(name).length;
    if (n <= 10) return 26;
    if (n <= 16) return 20;
    if (n <= 24) return 16;
    return 13;
  }

  function departmentLayout(departments) {
    const list = departments.map((item) => String(item));
    const maxLen = list.reduce((max, item) => Math.max(max, Array.from(item).length), 0);
    let cols = 4;
    if (maxLen >= 12) cols = 2;
    else if (maxLen >= 8) cols = 3;
    const rows = [];
    for (let i = 0; i < list.length; i += cols) rows.push(list.slice(i, i + cols));
    let font = 13.5;
    if (rows.length >= 6 || maxLen >= 12) font = 10.5;
    else if (rows.length >= 4 || maxLen >= 8) font = 12;
    return { cols, rows, font, maxLen };
  }

  function departmentRowChange(count, action) {
    const n = Number(count);
    const current = Number.isInteger(n) && n > 0 ? n : 0;
    if (action === 'add') {
      if (current >= FIXED_LABEL_DEPT_MAX) {
        return { ok: false, count: current, error: `部署は${FIXED_LABEL_DEPT_MAX}件までです。` };
      }
      return { ok: true, count: current + 1 };
    }
    if (action === 'remove') {
      if (current <= 1) return { ok: true, count: 1, cleared: true };
      return { ok: true, count: current - 1 };
    }
    return { ok: false, count: current, error: '操作を確認してください。' };
  }

  function tierCellHtml(lines) {
    const body = normalizeFixedLabelPayload('tiers', { lines });
    if (!body.ok) throw new Error(body.error);
    const size = tierFontSize(body.payload.lines);
    const html = body.payload.lines
      .map((line) => `<div class="tierline" style="font-size:${size}pt">${escText(line)}</div>`)
      .join('');
    return `<section class="cell tiers">${html}</section>`;
  }

  function departmentCheckRowHtml(items, cols, font) {
    const cls = cols === 4 ? 'four' : `cols${cols}`;
    const cells = items
      .map((text) => `<div class="check" style="font-size:${font}pt"><span class="box">□</span>${escText(text)}</div>`)
      .join('');
    return `<div class="checkrow ${cls}">${cells}</div>`;
  }

  function sideBySideTitleSize(customer, store) {
    const n = Array.from(customer).length + Array.from(store).length;
    if (n <= 10) return 26;
    if (n <= 16) return 22;
    if (n <= 22) return 18;
    if (n <= 30) return 15;
    if (n <= 40) return 13;
    return 11;
  }

  function departmentTitleHtml(customer, storeName) {
    const store = cleanFixedLabelText(storeName == null ? '' : storeName);
    if (!store || isBlankFixedLabelText(store)) {
      const customerSize = customerTitleSize(customer);
      return `<div class="title" style="font-size:${customerSize}pt">${escText(customer)}</div>`;
    }
    const size = sideBySideTitleSize(customer, store);
    return (
      `<div class="title title-row" style="font-size:${size}pt">` +
      `<div class="title-customer">${escText(customer)}</div>` +
      `<div class="title-store">${escText(store)}</div>` +
      '</div>'
    );
  }

  function departmentCellHtml(customer, departments, storeName, printNo) {
    const body = normalizeFixedLabelPayload('departments', { customer, departments });
    if (!body.ok) throw new Error(body.error);
    const layout = departmentLayout(body.payload.departments);
    const rows = layout.rows.map((row) => departmentCheckRowHtml(row, layout.cols, layout.font)).join('');
    const tight = layout.rows.length >= 5 ? ' tight' : '';
    return (
      '<section class="cell depts">' +
      departmentTitleHtml(body.payload.customer, storeName) +
      `<div class="checks${tight}">${rows}</div>` +
      fixedLabelNameBlockHtml({ printNo: printNo !== false }) +
      '</section>'
    );
  }

  function validateSavedFixedLabelPrintInput(record, sheetCount, storeName) {
    const sheets = normalizeFixedLabelSheetCount(sheetCount);
    if (sheets == null) return { ok: false, error: '印刷する用紙枚数は1以上の整数で入力してください。' };
    if (!record || typeof record !== 'object') return { ok: false, error: '書式を選んでください。' };
    const body = normalizeFixedLabelPayload(record.kind, record.payload);
    if (!body.ok) return body;
    let printedStore = '';
    if (body.kind === 'departments' && body.payload.storeSlot) {
      const store = cleanStoreName(storeName);
      if (!store.ok) return store;
      printedStore = store.storeName;
    }
    const name = cleanFixedLabelText(record.name);
    return {
      ok: true,
      sheetCount: sheets,
      storeName: printedStore,
      record: {
        name: name && !isBlankFixedLabelText(name) ? name : '定型書式',
        kind: body.kind,
        payload: body.payload,
      },
    };
  }

  function savedFixedLabelPageHtml(record, storeName) {
    const useStore = record.kind === 'departments' && record.payload && record.payload.storeSlot ? storeName : '';
    const printNo = !(record.payload && record.payload.printNo === false);
    const cell = record.kind === 'tiers'
      ? tierCellHtml(record.payload.lines)
      : departmentCellHtml(record.payload.customer, record.payload.departments, useStore, printNo);
    return `<div class="page">${cell}${cell}${cell}${cell}</div>`;
  }

  function savedFixedLabelPagesHtml(record, sheetCount, storeName) {
    const checked = validateSavedFixedLabelPrintInput(record, sheetCount, storeName);
    if (!checked.ok) throw new Error(checked.error);
    const page = savedFixedLabelPageHtml(checked.record, checked.storeName);
    return Array.from({ length: checked.sheetCount }, () => page).join('');
  }

  function savedFixedLabelPreviewHtml(record, sheetCount, css, storeName) {
    const style = css || FIXED_LABEL_CSS;
    const pages = savedFixedLabelPagesHtml(record, sheetCount, storeName);
    return (
      '<!doctype html><html lang="ja"><head><meta charset="utf-8"><title>定型書式印刷</title><style>' +
      style +
      '@media screen{body{background:#eee;padding:12px}.page{background:white;margin:0 auto 12px;' +
      'box-shadow:0 1px 4px rgba(0,0,0,.12)}}' +
      '</style></head><body>' +
      pages +
      '</body></html>'
    );
  }

  function savedFixedLabelSelectValue(id) {
    const n = Number(id);
    if (!Number.isInteger(n) || n < 1) return '';
    return `saved:${n}`;
  }

  function parseSavedFixedLabelSelectValue(value) {
    const matched = /^saved:(\d+)$/.exec(String(value == null ? '' : value).trim());
    if (!matched) return null;
    const id = Number(matched[1]);
    if (!Number.isInteger(id) || id < 1) return null;
    return id;
  }

  return {
    FIXED_LABEL_CSS,
    FIXED_LABEL_FORMATS,
    listFixedLabelFormats,
    getFixedLabelFormat,
    normalizeFixedLabelSheetCount,
    validateFixedLabelPrintInput,
    resolveFixedLabelImageSrc,
    fixedLabelPagesHtml,
    fixedLabelPreviewHtml,
    fixedLabelIsPrintOnly,
    fixedLabelMutatesOrders,
    FIXED_LABEL_NAME_LIMIT,
    FIXED_LABEL_TIER_LIMIT,
    FIXED_LABEL_CUSTOMER_LIMIT,
    FIXED_LABEL_DEPT_LIMIT,
    FIXED_LABEL_DEPT_MAX,
    FIXED_LABEL_STORE_LIMIT,
    fixedLabelBuiltinNames,
    validateFixedLabelDraft,
    validateFixedLabelPreviewInput,
    validateSavedFixedLabelPrintInput,
    tierCellHtml,
    departmentCellHtml,
    departmentLayout,
    departmentRowChange,
    savedFixedLabelPreviewHtml,
    savedFixedLabelSelectValue,
    parseSavedFixedLabelSelectValue,
  };
});
