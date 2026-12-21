/* 顧客ごとのバーコードラベル（CODE128-B）。テンプレート定義・プレビュー・印刷HTML。 */
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else Object.assign(root, api);
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  const MIN_MODULE_MM = 0.19;
  const QUIET_MODULES = 10;
  const MIN_QUIET_MM = MIN_MODULE_MM * QUIET_MODULES; // 1.9mm
  const BARCODE_GAP_MM = 4;

  const SIZES = {
    '50x24': { id: '50x24', label: '50×24 mm', w: 50, h: 24 },
    '50x26': { id: '50x26', label: '50×26 mm', w: 50, h: 26 },
    '50x80': { id: '50x80', label: '50×80 mm', w: 50, h: 80 }
  };

  const TEXT_FIELDS = {
    customer_name: '顧客名',
    employee_code: '管理番号',
    wearer_name: '着用者名',
    department: '部署',
    product_name: '商品名',
    product_code: '商品コード',
    color: '色',
    embroidery: '加工',
    size: 'サイズ',
    inseam: '股下',
    asset_code: '個体番号',
    unit_barcode: 'バーコード番号',
    none: '（なし）'
  };

  const BARCODE_FIELDS = {
    unit_barcode: 'バーコード番号'
  };

  const DEFAULT_EMP = {
    version: 1,
    template: 'emp',
    size: '50x24',
    rows: [
      { type: 'text', cells: [{ field: 'customer_name', bold: false, size_pt: 7, align: 'left' }] },
      {
        type: 'text',
        cells: [
          { field: 'employee_code', bold: false, size_pt: 8, align: 'left' },
          { field: 'wearer_name', bold: false, size_pt: 8, align: 'left' }
        ]
      },
      {
        type: 'text',
        cells: [
          { field: 'product_name', bold: true, size_pt: 9, align: 'left' }
        ]
      },
      { type: 'text', cells: [{ field: 'size', bold: false, size_pt: 8, align: 'left' }] },
      {
        type: 'barcode',
        cells: [{ field: 'unit_barcode' }],
        height_mm: 7,
        show_text: true
      }
    ]
  };

  const TEMPLATES = {
    emp: { id: 'emp', label: '標準（EMP）', layout: DEFAULT_EMP }
  };

  /* Code 128 patterns: codes 0–106. Stop (106) uses 13 modules. */
  const CODE128_PATTERNS = [
    '11011001100', '11001101100', '11001100110', '10010011000', '10010001100',
    '10001001100', '10011001000', '10011000100', '10001100100', '11001001000',
    '11001000100', '11000100100', '10110011100', '10011011100', '10011001110',
    '10111001100', '10011101100', '10011100110', '11001110010', '11001011100',
    '11001001110', '11011100100', '11001110100', '11101101110', '11101001100',
    '11100101100', '11100100110', '11101100100', '11100110100', '11100110010',
    '11011011000', '11011000110', '11000110110', '10100011000', '10001011000',
    '10001000110', '10110001000', '10001101000', '10001100010', '11010001000',
    '11000101000', '11000100010', '10110111000', '10110001110', '10001101110',
    '10111011000', '10111000110', '10001110110', '11101110110', '11010001110',
    '11000101110', '11011101000', '11011100010', '11011101110', '11101011000',
    '11101000110', '11100010110', '11101101000', '11101100010', '11100011010',
    '11101111010', '11001000010', '11110001010', '10100110000', '10100001100',
    '10010110000', '10010000110', '10000101100', '10000100110', '10110010000',
    '10110000100', '10011010000', '10011000010', '10000110100', '10000110010',
    '11000010010', '11001010000', '11110111010', '11000010100', '10001111010',
    '10100111100', '10010111100', '10010011110', '10111100100', '10011110100',
    '10011110010', '11110100100', '11110010100', '11110010010', '11011011110',
    '11011110110', '11110110110', '10101111000', '10100011110', '10001011110',
    '10111101000', '10111100010', '11110101000', '11110100010', '10111011110',
    '10111101110', '11101011110', '11110101110', '11010000100', '11010010000',
    '11010011100', '1100011101011'
  ];

  const START_B = 104;
  const STOP = 106;

  const SYMBOLOGIES = {
    code128: {
      id: 'code128',
      label: 'CODE128-B',
      encode: encodeCode128B
    }
  };

  function cloneLayout(layout) {
    return JSON.parse(JSON.stringify(layout));
  }

  /** 旧形式のバーコード行（2セル／unit_barcode 以外）を1本に読み替える。 */
  function coerceBarcodeRows(layout) {
    const out = cloneLayout(layout);
    (out.rows || []).forEach((row) => {
      if (!row || row.type !== 'barcode') return;
      const cells = row.cells || [];
      const only =
        cells.length === 1 && cells[0] && cells[0].field === 'unit_barcode';
      if (!only) row.cells = [{ field: 'unit_barcode' }];
    });
    return out;
  }

  function resolveLayout(saved) {
    if (saved && typeof saved === 'object' && saved.version === 1 && Array.isArray(saved.rows)) {
      return coerceBarcodeRows(saved);
    }
    return cloneLayout(DEFAULT_EMP);
  }

  function escapeHtml(value) {
    return String(value == null ? '' : value)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function fieldValue(fields, key) {
    if (!key || key === 'none') return '';
    const v = fields && fields[key];
    return v == null ? '' : String(v);
  }

  function encodeCode128B(text) {
    const raw = text == null ? '' : String(text);
    if (!raw) return { ok: false, error: 'empty' };
    for (let i = 0; i < raw.length; i++) {
      const c = raw.charCodeAt(i);
      if (c < 32 || c > 126) return { ok: false, error: 'invalid_chars' };
    }
    const codes = [START_B];
    for (let i = 0; i < raw.length; i++) codes.push(raw.charCodeAt(i) - 32);
    let sum = START_B;
    for (let i = 1; i < codes.length; i++) sum += i * codes[i];
    codes.push(sum % 103);
    codes.push(STOP);
    const patterns = codes.map((code) => CODE128_PATTERNS[code]);
    return { ok: true, codes: codes, patterns: patterns, pattern: patterns.join('') };
  }

  /** 行内の各バーコード枠幅（余白込み）。2枠のときは枠間に BARCODE_GAP_MM を確保。 */
  function barcodeRowMetrics(labelWidthMm, cellCount) {
    const n = Math.max(1, Number(cellCount) || 1);
    const gapMm = n > 1 ? BARCODE_GAP_MM : 0;
    const width = Math.max(0, Number(labelWidthMm) || 0);
    const slotWidthMm = (width - gapMm * (n - 1)) / n;
    return { cellCount: n, gapMm: gapMm, slotWidthMm: slotWidthMm, labelWidthMm: width };
  }

  /**
   * 1バーコード枠（slot）内のモジュール幅・クワイエットゾーン。
   * 余白はモジュール幅×10（最低 MIN_QUIET_MM）。判定は余白を取ったあとの1モジュール幅。
   */
  function barcodeGeometry(moduleCount, slotWidthMm) {
    const n = Math.max(1, Number(moduleCount) || 1);
    const slot = Math.max(0, Number(slotWidthMm) || 0);
    let moduleMm = slot / (n + QUIET_MODULES * 2);
    let quietMm = moduleMm * QUIET_MODULES;
    if (quietMm < MIN_QUIET_MM) {
      quietMm = MIN_QUIET_MM;
      moduleMm = Math.max(0, (slot - 2 * quietMm) / n);
    }
    const barsWidthMm = moduleMm * n;
    const warnNarrow = moduleMm > 0 && moduleMm < MIN_MODULE_MM;
    return {
      moduleCount: n,
      slotWidthMm: slot,
      moduleMm: moduleMm,
      quietMm: quietMm,
      barsWidthMm: barsWidthMm,
      warnNarrow: warnNarrow
    };
  }

  function code128Svg(text, opts) {
    opts = opts || {};
    const heightMm = opts.heightMm != null ? Number(opts.heightMm) : 7;
    const slotWidthMm =
      opts.slotWidthMm != null
        ? Number(opts.slotWidthMm)
        : opts.maxWidthMm != null
          ? Number(opts.maxWidthMm)
          : 24;
    const showText = opts.showText !== false;
    const forPrint = !!opts.forPrint;
    const encoded = encodeCode128B(text);
    if (!encoded.ok) {
      return {
        ok: false,
        error: encoded.error,
        html: forPrint
          ? '<div class="bc-empty" style="height:' + heightMm + 'mm"></div>'
          : '<div class="bc-err">バーコード不可</div>',
        moduleMm: 0,
        quietMm: MIN_QUIET_MM,
        warnNarrow: false,
        geometry: null
      };
    }
    const bits = encoded.pattern;
    const geo = barcodeGeometry(bits.length, slotWidthMm);
    const parts = [
      '<svg xmlns="http://www.w3.org/2000/svg" width="' +
        geo.barsWidthMm +
        'mm" height="' +
        heightMm +
        'mm" viewBox="0 0 ' +
        bits.length +
        ' 100" preserveAspectRatio="none" class="bc-svg">'
    ];
    let x = 0;
    let run = 0;
    let on = bits.charAt(0) === '1';
    for (let i = 0; i <= bits.length; i++) {
      const bitOn = i < bits.length && bits.charAt(i) === '1';
      if (i < bits.length && bitOn === on) {
        run++;
        continue;
      }
      if (on && run) {
        parts.push('<rect x="' + x + '" y="0" width="' + run + '" height="100" fill="#000"/>');
      }
      x += run;
      run = 1;
      on = bitOn;
    }
    parts.push('</svg>');
    const textHtml = showText
      ? '<div class="bc-text">' + escapeHtml(text) + '</div>'
      : '';
    const html =
      '<div class="bc-symbol" style="width:' +
      geo.slotWidthMm +
      'mm">' +
      '<div class="bc-bars" style="padding:0 ' +
      geo.quietMm +
      'mm">' +
      parts.join('') +
      '</div>' +
      textHtml +
      '</div>';
    return {
      ok: true,
      html: html,
      moduleMm: geo.moduleMm,
      quietMm: geo.quietMm,
      warnNarrow: geo.warnNarrow,
      geometry: geo,
      encoded: encoded
    };
  }

  function sizeOf(layout) {
    return SIZES[layout && layout.size] || SIZES['50x24'];
  }

  function estimateRowHeightMm(row) {
    if (!row) return 0;
    if (row.type === 'barcode') {
      const h = Number(row.height_mm) || 7;
      return h + (row.show_text === false ? 0.4 : 0.8);
    }
    let maxPt = 8;
    let lines = 1;
    (row.cells || []).forEach((cell) => {
      const pt = Number(cell && cell.size_pt) || 8;
      if (pt > maxPt) maxPt = pt;
      if (cell && cell.wrap) lines = 2;
    });
    return maxPt * 0.3528 * 1.25 * lines + 0.6;
  }

  function estimateOverflow(layout) {
    const resolved = resolveLayout(layout);
    const size = sizeOf(resolved);
    const pad = 2.4;
    let used = pad;
    (resolved.rows || []).forEach((row) => {
      used += estimateRowHeightMm(row);
    });
    return used > size.h - 0.5;
  }

  function textCellHtml(cell, fields) {
    const value = fieldValue(fields, cell && cell.field);
    if ((cell && cell.field) === 'inseam' && !value) return '<div class="cell-text"></div>';
    const bold = cell && cell.bold ? 'font-weight:700;' : 'font-weight:400;';
    const size = Number(cell && cell.size_pt) || 8;
    const align = (cell && cell.align) || 'left';
    const wrap = !!(cell && cell.wrap);
    const wrapCss = wrap
      ? 'white-space:normal;overflow:hidden;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;line-clamp:2;word-break:break-word;'
      : 'white-space:nowrap;overflow:hidden;text-overflow:ellipsis;';
    return (
      '<div class="cell-text" style="font-size:' +
      size +
      'pt;' +
      bold +
      'text-align:' +
      align +
      ';' +
      wrapCss +
      '">' +
      escapeHtml(value) +
      '</div>'
    );
  }

  function barcodeCellHtml(field, fields, heightMm, showText, slotWidthMm, opts) {
    opts = opts || {};
    const value = fieldValue(fields, field);
    if (!value || field === 'none') {
      return (
        '<div class="bc-wrap" style="width:' +
        slotWidthMm +
        'mm"><div class="bc-empty" style="height:' +
        heightMm +
        'mm"></div></div>'
      );
    }
    const svg = code128Svg(value, {
      heightMm: heightMm,
      slotWidthMm: slotWidthMm,
      showText: showText,
      forPrint: !!opts.forPrint
    });
    return '<div class="bc-wrap">' + svg.html + '</div>';
  }

  function buildLabelPageHtml(layout, fields, opts) {
    opts = opts || {};
    const resolved = resolveLayout(layout);
    const size = sizeOf(resolved);
    const forPrint = !!opts.forPrint;
    const rowsHtml = (resolved.rows || [])
      .map((row) => {
        if (row.type === 'barcode') {
          const heightMm = Number(row.height_mm) || 7;
          const showText = row.show_text !== false;
          const cells = row.cells || [{ field: 'none' }];
          const metrics = barcodeRowMetrics(size.w, cells.length);
          const parts = cells.map((cell) =>
            barcodeCellHtml(cell.field, fields, heightMm, showText, metrics.slotWidthMm, { forPrint: forPrint })
          );
          return (
            '<div class="row barcode-row" style="gap:' +
            metrics.gapMm +
            'mm">' +
            parts.join('') +
            '</div>'
          );
        }
        const cells = row.cells || [];
        return (
          '<div class="row text-row">' +
          cells.map((cell) => textCellHtml(cell, fields)).join('') +
          '</div>'
        );
      })
      .join('');
    return (
      '<section class="label-page" style="width:' +
      size.w +
      'mm;height:' +
      size.h +
      'mm">' +
      rowsHtml +
      '</section>'
    );
  }

  function labelCss(layout) {
    const size = sizeOf(layout);
    return (
      '@page{size:' +
      size.w +
      'mm ' +
      size.h +
      'mm;margin:0}' +
      '*{box-sizing:border-box}' +
      'html,body{margin:0;padding:0;background:#fff;color:#000;' +
      'font-family:"Yu Gothic","YuGothic",Meiryo,"Hiragino Kaku Gothic ProN",sans-serif}' +
      '.label-page{width:' +
      size.w +
      'mm;height:' +
      size.h +
      'mm;padding:0.8mm 0;overflow:hidden;display:flex;flex-direction:column;gap:0.3mm;' +
      'break-after:page;page-break-after:always}' +
      '.label-page:last-child{break-after:auto;page-break-after:auto}' +
      '.row{display:flex;gap:0.6mm;align-items:center;min-height:0;width:100%}' +
      '.text-row{padding:0 1mm}' +
      '.text-row .cell-text{flex:1;min-width:0;overflow:hidden;white-space:nowrap;text-overflow:ellipsis;line-height:1.15}' +
      '.barcode-row{align-items:flex-end;justify-content:flex-start}' +
      '.bc-wrap{flex:0 0 auto;min-width:0;text-align:center}' +
      '.bc-symbol{display:flex;flex-direction:column;align-items:stretch}' +
      '.bc-bars{display:flex;justify-content:center;align-items:flex-end}' +
      '.bc-bars svg{display:block;flex:0 0 auto}' +
      '.bc-text{margin-top:0.3mm;font-size:6pt;line-height:1.1;text-align:center;' +
      'font-family:monospace,"Yu Gothic","YuGothic",Meiryo,sans-serif;white-space:nowrap;overflow:hidden}' +
      '.bc-empty{border-bottom:0.2mm dashed #999}' +
      '.bc-err{font-size:7pt;color:#900;text-align:center;padding:1mm}'
    );
  }

  function barcodeLabelPreviewHtml(layout, fields) {
    const resolved = resolveLayout(layout);
    return (
      '<!doctype html><html lang="ja"><head><meta charset="utf-8"><title>ラベルプレビュー</title>' +
      '<style>' +
      labelCss(resolved) +
      'body{padding:4mm;background:#f3f3f3}' +
      '.label-page{background:#fff;box-shadow:0 0 0 0.2mm #ccc;margin:0 auto}' +
      '</style></head><body>' +
      buildLabelPageHtml(resolved, fields || {}, { forPrint: false }) +
      '</body></html>'
    );
  }

  function barcodeLabelPrintHtml(layout, fieldList) {
    const resolved = resolveLayout(layout);
    const pages = (fieldList || [])
      .map((fields) => buildLabelPageHtml(resolved, fields || {}, { forPrint: true }))
      .join('');
    return (
      '<!doctype html><html lang="ja"><head><meta charset="utf-8"><title>バーコードラベル印刷</title>' +
      '<style>' +
      labelCss(resolved) +
      '</style></head><body>' +
      pages +
      '</body></html>'
    );
  }

  function resolveCustomerProductName(contractDisplayName, productDisplayName, stockName, sharedDisplayName) {
    for (const value of [sharedDisplayName, contractDisplayName, productDisplayName, stockName]) {
      if (typeof value === 'string' && value.trim()) return value.trim();
    }
    return '';
  }

  function lookupCustomerProductDisplay(catalog, customerId, customerProductId) {
    const maps = (catalog && catalog.customerProductDisplay) || {};
    if (!customerProductId) return '';
    const hid = String(customerProductId);
    if (customerId != null && customerId !== '') {
      const bucket = maps[String(customerId)] || maps[customerId];
      if (bucket && typeof bucket === 'object') {
        const nested = bucket[hid] || bucket[customerProductId] || '';
        if (typeof nested === 'string' && nested.trim()) return nested.trim();
      }
    }
    const flat = maps[hid] || maps[customerProductId] || '';
    return typeof flat === 'string' ? flat.trim() : '';
  }

  function prepareUnitFields(unit, catalogCustomer, catalog) {
    unit = unit || {};
    catalog = catalog || {};
    const handles = catalog.handles || [];
    const products = catalog.products || [];
    const handle = handles.find((h) => h.id === unit.customer_product_id) || null;
    const product =
      products.find((p) => p.id === (unit.product_id || (handle && handle.product_id))) || null;
    const webName =
      (catalog.productDisplay && product && catalog.productDisplay[String(product.id)]
        ? catalog.productDisplay[String(product.id)].display_name
        : '') || '';
    const sharedName = lookupCustomerProductDisplay(
      catalog,
      unit.customer_id || (handle && handle.customer_id) || (catalogCustomer && catalogCustomer.id),
      unit.customer_product_id,
    );
    const fallbackMaps = (catalog && catalog.customerProductDisplayFallback) || {};
    const fallbackName = lookupCustomerProductDisplay(
      { customerProductDisplay: fallbackMaps },
      unit.customer_id || (handle && handle.customer_id) || (catalogCustomer && catalogCustomer.id),
      unit.customer_product_id,
    );
    const contractName = unit.contract_display_name || unit.product_display_name || fallbackName || '';
    const inseamRaw = unit.inseam_cm;
    const inseam =
      inseamRaw === null || inseamRaw === undefined || inseamRaw === ''
        ? ''
        : '股下 ' + String(inseamRaw).replace(/\.0$/, '') + 'cm';
    return {
      customer_name: (catalogCustomer && catalogCustomer.name) || '',
      employee_code: unit.wearer_employee_code || '',
      wearer_name: unit.wearer_name || '',
      department: unit.wearer_department || '',
      product_name: resolveCustomerProductName(contractName, webName, (product && product.name) || '', sharedName),
      product_code: (product && product.code) || '',
      color: (product && product.color) || '',
      embroidery: (handle && handle.embroidery) || '',
      size: unit.size || '',
      inseam: inseam,
      asset_code: unit.asset_code || '',
      unit_barcode: unit.barcode || ''
    };
  }

  function barcodeValuesForLayout(layout, fields) {
    const resolved = resolveLayout(layout);
    const values = [];
    (resolved.rows || []).forEach((row) => {
      if (row.type !== 'barcode') return;
      (row.cells || []).forEach((cell) => {
        if (!cell || !cell.field || cell.field === 'none') return;
        values.push(fieldValue(fields, cell.field));
      });
    });
    return values;
  }

  function barcodeSlotWidthForLayout(layout) {
    const resolved = resolveLayout(layout);
    const size = sizeOf(resolved);
    const barcodeRow = (resolved.rows || []).find((r) => r.type === 'barcode');
    const n = barcodeRow && barcodeRow.cells ? Math.max(1, barcodeRow.cells.length) : 1;
    return barcodeRowMetrics(size.w, n).slotWidthMm;
  }

  function analyzePrintJobs(layout, fieldList) {
    const list = fieldList || [];
    let emptyBarcode = 0;
    let invalidChars = 0;
    let tooLong = 0;
    const slotW = barcodeSlotWidthForLayout(layout);
    list.forEach((fields) => {
      const values = barcodeValuesForLayout(layout, fields);
      if (!values.length) return;
      let anyEmpty = false;
      let anyInvalid = false;
      let anyTooLong = false;
      values.forEach((v) => {
        if (!v) {
          anyEmpty = true;
          return;
        }
        const enc = encodeCode128B(v);
        if (!enc.ok) {
          anyInvalid = true;
          return;
        }
        const geo = barcodeGeometry(enc.pattern.length, slotW);
        if (geo.warnNarrow) anyTooLong = true;
      });
      if (anyEmpty) emptyBarcode++;
      if (anyInvalid) invalidChars++;
      if (anyTooLong) tooLong++;
    });
    return { total: list.length, emptyBarcode: emptyBarcode, invalidChars: invalidChars, tooLong: tooLong };
  }

  function openBarcodeLabelPrint(layout, fieldList, opts) {
    opts = opts || {};
    const list = fieldList || [];
    if (!list.length) {
      alert('印刷する個体がありません。');
      return false;
    }
    const stats = analyzePrintJobs(layout, list);
    const notes = [];
    if (stats.emptyBarcode) notes.push('バーコード値が空のラベルが ' + stats.emptyBarcode + ' 件あります。');
    if (stats.invalidChars) notes.push('印字できない文字を含むバーコードが ' + stats.invalidChars + ' 件あります。');
    if (stats.tooLong) notes.push('バーコードが長く細い（' + MIN_MODULE_MM + 'mm未満）ものが ' + stats.tooLong + ' 件あります。');
    const msg =
      list.length +
      ' 枚のラベルを印刷します。' +
      (notes.length ? '\n\n' + notes.join('\n') + '\n\nこのまま印刷しますか？' : '');
    if (!confirm(msg)) return false;
    const html = barcodeLabelPrintHtml(layout, list);
    if (typeof opts.printFn === 'function') {
      opts.printFn(html);
      return true;
    }
    const w = window.open('', '_blank');
    if (!w) {
      alert('印刷ウィンドウを開けませんでした。ポップアップを許可してください。');
      return false;
    }
    w.document.open();
    w.document.write(html);
    w.document.close();
    w.focus();
    setTimeout(() => {
      try {
        w.print();
      } catch (e) {}
    }, 250);
    return true;
  }

  const DUMMY_FIELDS = {
    customer_name: 'サンプル株式会社',
    employee_code: 'EMP001',
    wearer_name: '山田太郎',
    department: '製造部',
    product_name: '白衣',
    product_code: 'P001',
    color: '白',
    embroidery: '',
    size: 'M',
    asset_code: 'RU-00000001',
    unit_barcode: '51234567'
  };

  function optionHtml(map, selected) {
    return Object.keys(map)
      .map((key) => {
        const label = typeof map[key] === 'string' ? map[key] : map[key].label || key;
        return (
          '<option value="' +
          escapeHtml(key) +
          '"' +
          (key === selected ? ' selected' : '') +
          '>' +
          escapeHtml(label) +
          '</option>'
        );
      })
      .join('');
  }

  function mountCompanyBarcodeLabel(hostEl, api) {
    if (!hostEl) return;
    if (hostEl.dataset.barcodeMounted) {
      hostEl.innerHTML = '';
      delete hostEl.dataset.barcodeMounted;
      const oldDialog = document.getElementById('details-barcode-dialog');
      if (oldDialog) oldDialog.remove();
    }
    hostEl.dataset.barcodeMounted = '1';
    api = api || {};
    const getLayout = api.getLayout || (() => null);
    const setLayout = api.setLayout || (() => {});
    const getCustomerName = api.getCustomerName || (() => '');
    const onDirty = api.onDirty || (() => {});

    const wrap = document.createElement('div');
    wrap.className = 'details-barcode-block';
    wrap.innerHTML =
      '<h4 class="details-barcode-heading">バーコードラベル</h4>' +
      '<p class="small">個体台帳から印刷するラベルのレイアウトです。</p>' +
      '<button type="button" id="details-barcode-open">レイアウトを設定</button>';
    hostEl.appendChild(wrap);

    const dialog = document.createElement('dialog');
    dialog.id = 'details-barcode-dialog';
    dialog.className = 'barcode-label-dialog';
    dialog.innerHTML =
      '<form method="dialog" class="barcode-label-form">' +
      '<h3>バーコードラベルのレイアウト</h3>' +
      '<div class="bl-toolbar">' +
      '<label>テンプレート<select id="bl-template"></select></label>' +
      '<label>サイズ<select id="bl-size"></select></label>' +
      '</div>' +
      '<div id="bl-rows" class="bl-rows"></div>' +
      '<div class="bl-row-actions"><button type="button" id="bl-add-text">文字行を追加</button>' +
      '<button type="button" id="bl-add-barcode">バーコード行を追加</button></div>' +
      '<p id="bl-warn" class="small bl-warn" hidden></p>' +
      '<iframe id="bl-preview" title="プレビュー" class="bl-preview"></iframe>' +
      '<div class="bl-footer">' +
      '<button type="button" id="bl-reset">標準に戻す</button>' +
      '<button type="submit" id="bl-close" value="close">閉じる</button>' +
      '</div></form>';
    document.body.appendChild(dialog);

    if (!document.getElementById('barcode-label-dialog-css')) {
      const style = document.createElement('style');
      style.id = 'barcode-label-dialog-css';
      style.textContent =
        '.details-barcode-block{margin:12px 0 4px;padding-top:8px;border-top:1px solid #dce6df}' +
        '.details-barcode-heading{margin:0 0 4px;font-size:14px}' +
        '.barcode-label-dialog{border:1px solid #c9d9cf;border-radius:10px;padding:0;max-width:640px;width:calc(100% - 24px)}' +
        '.barcode-label-form{padding:16px 18px;display:flex;flex-direction:column;gap:10px}' +
        '.barcode-label-form h3{margin:0;font-size:16px}' +
        '.bl-toolbar{display:flex;gap:12px;flex-wrap:wrap}' +
        '.bl-toolbar label,.bl-rows label{font-size:12px;display:flex;flex-direction:column;gap:4px}' +
        '.bl-rows{display:flex;flex-direction:column;gap:8px;max-height:240px;overflow:auto}' +
        '.bl-row{border:1px solid #dce6df;border-radius:8px;padding:8px;background:#f7faf8}' +
        '.bl-row-head{display:flex;justify-content:space-between;gap:8px;align-items:center;margin-bottom:6px;font-size:12px}' +
        '.bl-row-head .bl-moves{display:flex;gap:4px}' +
        '.bl-cells{display:grid;grid-template-columns:1fr 1fr;gap:8px}' +
        '.bl-cell{display:flex;flex-direction:column;gap:4px}' +
        '.bl-cell-opts{display:flex;gap:6px;flex-wrap:wrap;align-items:center}' +
        '.bl-cell-opts label{flex-direction:row;align-items:center;gap:4px;font-size:11px}' +
        '.bl-row-actions{display:flex;gap:8px;flex-wrap:wrap}' +
        '.bl-preview{width:100%;height:140px;border:1px solid #dce6df;border-radius:6px;background:#eee}' +
        '.bl-warn{color:#943e32}' +
        '.bl-footer{display:flex;justify-content:space-between;gap:8px}';
      document.head.appendChild(style);
    }

    const templateSel = dialog.querySelector('#bl-template');
    const sizeSel = dialog.querySelector('#bl-size');
    const rowsEl = dialog.querySelector('#bl-rows');
    const warnEl = dialog.querySelector('#bl-warn');
    const preview = dialog.querySelector('#bl-preview');
    let draft = resolveLayout(getLayout());

    templateSel.innerHTML = optionHtml(TEMPLATES, 'emp');
    sizeSel.innerHTML = optionHtml(SIZES, draft.size);

    function commit(next) {
      draft = resolveLayout(next);
      setLayout(cloneLayout(draft));
      onDirty();
      renderRows();
      refreshPreview();
    }

    function emitDraft() {
      setLayout(cloneLayout(draft));
      onDirty();
      refreshPreview();
    }

    function refreshPreview() {
      const fields = Object.assign({}, DUMMY_FIELDS, {
        customer_name: getCustomerName() || DUMMY_FIELDS.customer_name,
        unit_barcode: '51234567',
        employee_code: 'EMP001',
        product_code: 'P001',
        product_name: '白衣',
        size: 'M'
      });
      const html = barcodeLabelPreviewHtml(draft, fields);
      preview.srcdoc = html;
      const warns = [];
      if (estimateOverflow(draft)) warns.push('行の高さ合計がラベル高さを超える可能性があります。');
      const slotW = barcodeSlotWidthForLayout(draft);
      const barcodeRow = (draft.rows || []).find((r) => r.type === 'barcode');
      if (barcodeRow) {
        (barcodeRow.cells || []).forEach((cell) => {
          const v = fieldValue(fields, cell.field);
          if (!v) return;
          const svg = code128Svg(v, {
            heightMm: Number(barcodeRow.height_mm) || 7,
            slotWidthMm: slotW,
            showText: barcodeRow.show_text !== false,
            forPrint: false
          });
          if (svg.warnNarrow) warns.push('バーコードのモジュール幅が ' + MIN_MODULE_MM + ' mm 未満になる可能性があります。');
        });
      }
      const uniq = warns.filter((x, i, a) => a.indexOf(x) === i);
      warnEl.hidden = !uniq.length;
      warnEl.textContent = uniq.join(' ');
    }

    function moveRow(index, delta) {
      const next = index + delta;
      if (next < 0 || next >= draft.rows.length) return;
      const rows = draft.rows.slice();
      const tmp = rows[index];
      rows[index] = rows[next];
      rows[next] = tmp;
      draft.rows = rows;
      emitDraft();
      renderRows();
    }

    function removeRow(index) {
      if (draft.rows.length <= 1) return;
      draft.rows = draft.rows.filter((_, i) => i !== index);
      emitDraft();
      renderRows();
    }

    function renderRows() {
      rowsEl.innerHTML = '';
      draft.rows.forEach((row, index) => {
        const box = document.createElement('div');
        box.className = 'bl-row';
        const typeLabel = row.type === 'barcode' ? 'バーコード' : '文字';
        box.innerHTML =
          '<div class="bl-row-head"><span>' +
          (index + 1) +
          '. ' +
          typeLabel +
          '</span><span class="bl-moves">' +
          '<button type="button" data-up>↑</button>' +
          '<button type="button" data-down>↓</button>' +
          '<button type="button" data-del>削除</button></span></div>';
        const cellsWrap = document.createElement('div');
        cellsWrap.className = 'bl-cells';
        if (row.type === 'barcode') {
          row.cells = [{ field: 'unit_barcode' }];
          const opts = document.createElement('div');
          opts.className = 'bl-cell-opts';
          opts.innerHTML =
            '<label>高さ(mm)<input data-bc-height type="number" min="3" max="12" step="1" value="' +
            escapeHtml(row.height_mm != null ? row.height_mm : 7) +
            '"></label>' +
            '<label><input data-bc-text type="checkbox"' +
            (row.show_text !== false ? ' checked' : '') +
            '> 文字を表示</label>';
          box.appendChild(opts);
        } else {
          (row.cells || []).forEach((cell, ci) => {
            const cellEl = document.createElement('div');
            cellEl.className = 'bl-cell';
            cellEl.innerHTML =
              '<label>項目<select data-tx-field="' +
              ci +
              '">' +
              optionHtml(TEXT_FIELDS, cell.field || 'none') +
              '</select></label>' +
              '<div class="bl-cell-opts">' +
              '<label><input data-tx-bold="' +
              ci +
              '" type="checkbox"' +
              (cell.bold ? ' checked' : '') +
              '> 太字</label>' +
              '<label>pt<input data-tx-pt="' +
              ci +
              '" type="number" min="5" max="20" value="' +
              escapeHtml(cell.size_pt != null ? cell.size_pt : 8) +
              '"></label>' +
              '<label>位置<select data-tx-align="' +
              ci +
              '">' +
              optionHtml({ left: '左', center: '中央', right: '右' }, cell.align || 'left') +
              '</select></label>' +
              '<label><input data-tx-wrap="' +
              ci +
              '" type="checkbox"' +
              (cell.wrap ? ' checked' : '') +
              '> 2行まで折り返す</label></div>';
            cellsWrap.appendChild(cellEl);
          });
          box.appendChild(cellsWrap);
        }
        box.querySelector('[data-up]').onclick = () => moveRow(index, -1);
        box.querySelector('[data-down]').onclick = () => moveRow(index, 1);
        box.querySelector('[data-del]').onclick = () => removeRow(index);
        box.querySelectorAll('[data-tx-field]').forEach((el) => {
          el.onchange = () => {
            draft.rows[index].cells[Number(el.getAttribute('data-tx-field'))].field = el.value;
            emitDraft();
          };
        });
        box.querySelectorAll('[data-tx-bold]').forEach((el) => {
          el.onchange = () => {
            draft.rows[index].cells[Number(el.getAttribute('data-tx-bold'))].bold = el.checked;
            emitDraft();
          };
        });
        box.querySelectorAll('[data-tx-pt]').forEach((el) => {
          el.onchange = () => {
            draft.rows[index].cells[Number(el.getAttribute('data-tx-pt'))].size_pt = Number(el.value) || 8;
            emitDraft();
          };
        });
        box.querySelectorAll('[data-tx-align]').forEach((el) => {
          el.onchange = () => {
            draft.rows[index].cells[Number(el.getAttribute('data-tx-align'))].align = el.value;
            emitDraft();
          };
        });
        box.querySelectorAll('[data-tx-wrap]').forEach((el) => {
          el.onchange = () => {
            draft.rows[index].cells[Number(el.getAttribute('data-tx-wrap'))].wrap = el.checked;
            emitDraft();
          };
        });
        const hEl = box.querySelector('[data-bc-height]');
        if (hEl) {
          hEl.onchange = () => {
            draft.rows[index].height_mm = Number(hEl.value) || 7;
            emitDraft();
          };
        }
        const tEl = box.querySelector('[data-bc-text]');
        if (tEl) {
          tEl.onchange = () => {
            draft.rows[index].show_text = tEl.checked;
            emitDraft();
          };
        }
        rowsEl.appendChild(box);
      });
    }

    wrap.querySelector('#details-barcode-open').onclick = (e) => {
      e.preventDefault();
      draft = resolveLayout(getLayout());
      sizeSel.value = draft.size || '50x24';
      templateSel.value = draft.template || 'emp';
      renderRows();
      refreshPreview();
      if (typeof dialog.showModal === 'function') dialog.showModal();
      else dialog.setAttribute('open', 'open');
    };

    templateSel.onchange = () => {
      const tpl = TEMPLATES[templateSel.value] || TEMPLATES.emp;
      draft = resolveLayout(tpl.layout);
      draft.size = sizeSel.value || draft.size;
      commit(draft);
    };
    sizeSel.onchange = () => {
      const next = sizeSel.value;
      const prev = draft.size;
      if (next === '50x80' && (draft.rows || []).some((r) => r.type === 'barcode')) {
        if (
          !confirm(
            '50×80 ではバーコード行を使えません。バーコード行を削除してサイズを切り替えますか？'
          )
        ) {
          sizeSel.value = prev;
          return;
        }
        draft.rows = draft.rows.filter((r) => r.type !== 'barcode');
        if (!draft.rows.length) {
          draft.rows.push({
            type: 'text',
            cells: [{ field: 'customer_name', bold: false, size_pt: 7, align: 'left' }]
          });
        }
      }
      draft.size = next;
      emitDraft();
      renderRows();
    };
    dialog.querySelector('#bl-add-text').onclick = () => {
      if (draft.rows.length >= 6) return;
      draft.rows.push({
        type: 'text',
        cells: [{ field: 'none', bold: false, size_pt: 8, align: 'left' }]
      });
      emitDraft();
      renderRows();
    };
    dialog.querySelector('#bl-add-barcode').onclick = () => {
      if (draft.rows.length >= 6) return;
      if ((draft.rows || []).some((r) => r.type === 'barcode')) {
        alert('バーコード行は1つまでです。');
        return;
      }
      if (draft.size === '50x80') {
        alert('50×80 ではバーコード行を使えません。');
        return;
      }
      draft.rows.push({
        type: 'barcode',
        cells: [{ field: 'unit_barcode' }],
        height_mm: 7,
        show_text: true
      });
      emitDraft();
      renderRows();
    };
    dialog.querySelector('#bl-reset').onclick = (e) => {
      e.preventDefault();
      setLayout(null);
      onDirty();
      draft = resolveLayout(null);
      sizeSel.value = draft.size;
      templateSel.value = draft.template;
      renderRows();
      refreshPreview();
    };

    return {
      refresh: () => {
        draft = resolveLayout(getLayout());
        renderRows();
        refreshPreview();
      }
    };
  }

  return {
    TEMPLATES: TEMPLATES,
    DEFAULT_EMP: DEFAULT_EMP,
    resolveLayout: resolveLayout,
    encodeCode128B: encodeCode128B,
    code128Svg: code128Svg,
    buildLabelPageHtml: buildLabelPageHtml,
    barcodeLabelPreviewHtml: barcodeLabelPreviewHtml,
    barcodeLabelPrintHtml: barcodeLabelPrintHtml,
    prepareUnitFields: prepareUnitFields,
    resolveCustomerProductName: resolveCustomerProductName,
    lookupCustomerProductDisplay: lookupCustomerProductDisplay,
    analyzePrintJobs: analyzePrintJobs,
    openBarcodeLabelPrint: openBarcodeLabelPrint,
    mountCompanyBarcodeLabel: mountCompanyBarcodeLabel,
    estimateOverflow: estimateOverflow,
    barcodeGeometry: barcodeGeometry,
    barcodeRowMetrics: barcodeRowMetrics,
    TEXT_FIELDS: TEXT_FIELDS,
    BARCODE_FIELDS: BARCODE_FIELDS,
    SIZES: SIZES,
    MIN_MODULE_MM: MIN_MODULE_MM,
    MIN_QUIET_MM: MIN_QUIET_MM,
    QUIET_MODULES: QUIET_MODULES,
    BARCODE_GAP_MM: BARCODE_GAP_MM,
    SYMBOLOGIES: SYMBOLOGIES
  };
});
