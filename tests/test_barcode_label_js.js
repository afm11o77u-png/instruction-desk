'use strict'
/** barcode-label.js 単体（CODE128・余白・HTML・警告）。 */
const assert = require('assert')
const path = require('path')
const api = require(path.join(__dirname, '..', 'barcode-label.js'))

function checksumHI123() {
  const vals = [104, 40, 41, 17, 18, 19]
  let sum = vals[0]
  for (let i = 1; i < vals.length; i++) sum += i * vals[i]
  return sum % 103
}

;(function () {
  const enc = api.encodeCode128B('HI123')
  assert.strictEqual(enc.ok, true)
  assert.deepStrictEqual(enc.codes, [104, 40, 41, 17, 18, 19, checksumHI123(), 106])
  assert.strictEqual(checksumHI123(), 32)

  const bad = api.encodeCode128B('全角')
  assert.strictEqual(bad.ok, false)

  const empty = api.encodeCode128B('')
  assert.strictEqual(empty.ok, false)

  assert.strictEqual(api.TEXT_FIELDS.employee_code, '管理番号')
  assert.strictEqual(api.TEXT_FIELDS.asset_code, '個体番号')
  assert.strictEqual(api.TEXT_FIELDS.unit_barcode, 'バーコード番号')
  assert.strictEqual(api.BARCODE_FIELDS.unit_barcode, 'バーコード番号')

  const layout = api.resolveLayout(null)
  assert.strictEqual(layout.template, 'emp')
  assert.strictEqual(layout.size, '50x24')
  const defaultBc = layout.rows.find((r) => r.type === 'barcode')
  assert.deepStrictEqual(defaultBc.cells, [{ field: 'unit_barcode' }])

  // 1枠時の余白（モジュール×10・最低 1.9mm）を維持
  const metrics1 = api.barcodeRowMetrics(50, 1)
  assert.strictEqual(metrics1.gapMm, 0)
  assert.strictEqual(metrics1.slotWidthMm, 50)
  const geo = api.barcodeGeometry(enc.pattern.length, metrics1.slotWidthMm)
  assert.ok(geo.quietMm + 1e-9 >= api.MIN_QUIET_MM)
  assert.ok(geo.quietMm + 1e-9 >= geo.moduleMm * api.QUIET_MODULES - 1e-9 || geo.quietMm === api.MIN_QUIET_MM)
  assert.ok(geo.barsWidthMm + 2 * geo.quietMm <= metrics1.slotWidthMm + 1e-6)

  // 旧形式（個人コード＋商品コード）は resolveLayout で1本に読み替える
  const legacy = {
    version: 1,
    template: 'emp',
    size: '50x26',
    rows: [
      { type: 'text', cells: [{ field: 'customer_name', bold: false, size_pt: 7, align: 'left' }] },
      {
        type: 'barcode',
        cells: [{ field: 'employee_code' }, { field: 'product_code' }],
        height_mm: 8,
        show_text: false,
      },
    ],
  }
  const coerced = api.resolveLayout(legacy)
  assert.strictEqual(coerced.size, '50x26')
  assert.strictEqual(coerced.rows[0].cells[0].field, 'customer_name')
  const coercedBc = coerced.rows.find((r) => r.type === 'barcode')
  assert.deepStrictEqual(coercedBc.cells, [{ field: 'unit_barcode' }])
  assert.strictEqual(coercedBc.height_mm, 8)
  assert.strictEqual(coercedBc.show_text, false)

  const fields = {
    customer_name: 'ダミー顧客',
    employee_code: 'EMP001',
    product_name: '白衣',
    product_code: 'P001',
    size: 'M',
    unit_barcode: '51234567',
    asset_code: 'RU-00000001',
  }
  const page = api.buildLabelPageHtml(layout, fields)
  assert.ok(page.includes('ダミー顧客'))
  assert.ok(page.includes('白衣'))
  assert.ok(page.includes('font-weight:700') || page.includes('font-weight:bold'))
  assert.strictEqual((page.match(/<svg/g) || []).length, 1)
  assert.ok(page.includes('51234567'))
  // バーコード下の文字は HTML（SVG text ではない）
  assert.ok(page.includes('class="bc-text"'))
  assert.ok(!/<svg[^>]*>[\s\S]*<text[\s\S]*<\/svg>/.test(page))

  const overflowLayout = {
    version: 1,
    template: 'emp',
    size: '50x24',
    rows: Array.from({ length: 6 }, () => ({
      type: 'text',
      cells: [{ field: 'customer_name', bold: false, size_pt: 20, align: 'left' }],
    })),
  }
  assert.strictEqual(api.estimateOverflow(overflowLayout), true)

  const longCode = 'A'.repeat(40)
  const longFields = { ...fields, unit_barcode: longCode }
  const longSvg = api.code128Svg(longCode, { heightMm: 7, slotWidthMm: metrics1.slotWidthMm, showText: true })
  assert.strictEqual(longSvg.warnNarrow, true)
  const longStats = api.analyzePrintJobs(layout, [longFields])
  assert.ok(longStats.tooLong >= 1)

  const emptyBarcodeFields = { ...fields, unit_barcode: '' }
  const stats = api.analyzePrintJobs(layout, [fields, emptyBarcodeFields, { ...fields, unit_barcode: 'あ' }])
  assert.strictEqual(stats.total, 3)
  assert.ok(stats.emptyBarcode >= 1)
  assert.ok(stats.invalidChars >= 1)

  // 印刷では不可文字を空欄、プレビューでは赤字
  const invalidPrint = api.buildLabelPageHtml(layout, { ...fields, unit_barcode: 'あ' }, { forPrint: true })
  assert.ok(!invalidPrint.includes('バーコード不可'))
  const invalidPreview = api.buildLabelPageHtml(layout, { ...fields, unit_barcode: 'あ' }, { forPrint: false })
  assert.ok(invalidPreview.includes('バーコード不可'))

  const unit = {
    id: 1,
    customer_id: 1,
    asset_code: 'RU-1',
    barcode: 'BC1',
    size: 'M',
    customer_product_id: 10,
    product_id: 1,
    wearer_name: '山田',
    wearer_employee_code: 'E1',
    wearer_department: '製造',
  }
  const mapped = api.prepareUnitFields(unit, { id: 1, name: '顧客X' }, {
    products: [{ id: 1, code: 'A01', name: '白衣', color: '白' }],
    handles: [{ id: 10, customer_id: 1, product_id: 1, embroidery: '刺' }],
  })
  assert.strictEqual(mapped.customer_name, '顧客X')
  assert.strictEqual(mapped.employee_code, 'E1')
  assert.strictEqual(mapped.product_code, 'A01')
  assert.strictEqual(mapped.embroidery, '刺')
  assert.strictEqual(mapped.unit_barcode, 'BC1')
  assert.strictEqual(api.resolveCustomerProductName('契約名', 'WEB名', '在庫名', '共通名'), '共通名')
  const sharedMapped = api.prepareUnitFields(unit, { id: 1, name: '顧客X' }, {
    products: [{ id: 1, code: 'A01', name: '白衣', color: '白' }],
    handles: [{ id: 10, customer_id: 1, product_id: 1, embroidery: '刺' }],
    productDisplay: { 1: { display_name: 'WEB白衣' } },
    customerProductDisplay: { 1: { 10: '共通白衣' } },
  })
  assert.strictEqual(sharedMapped.product_name, '共通白衣')

  const html = api.barcodeLabelPrintHtml(layout, [fields])
  assert.ok(html.includes('@page'))
  assert.ok(html.includes('50mm') && html.includes('24mm'))
  assert.ok(html.includes('class="bc-text"'))
  assert.ok(html.includes('51234567'))

  console.log('ok')
})()
