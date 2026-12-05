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

  assert.strictEqual(api.TEXT_FIELDS.employee_code, '個人コード')
  assert.strictEqual(api.TEXT_FIELDS.asset_code, '個体番号')
  assert.strictEqual(api.BARCODE_FIELDS.employee_code, '個人コード')
  assert.strictEqual(api.BARCODE_FIELDS.asset_code, '個体番号')

  const layout = api.resolveLayout(null)
  assert.strictEqual(layout.template, 'emp')
  assert.strictEqual(layout.size, '50x24')

  // 余白込みの枠幅・2枠が重ならないこと
  const metrics = api.barcodeRowMetrics(50, 2)
  assert.strictEqual(metrics.gapMm, api.BARCODE_GAP_MM)
  assert.ok(metrics.gapMm >= 4)
  assert.ok(Math.abs(metrics.slotWidthMm * 2 + metrics.gapMm - 50) < 1e-9)
  const geo = api.barcodeGeometry(enc.pattern.length, metrics.slotWidthMm)
  assert.ok(geo.quietMm + 1e-9 >= api.MIN_QUIET_MM)
  assert.ok(geo.quietMm + 1e-9 >= geo.moduleMm * api.QUIET_MODULES - 1e-9 || geo.quietMm === api.MIN_QUIET_MM)
  assert.ok(geo.barsWidthMm + 2 * geo.quietMm <= metrics.slotWidthMm + 1e-6)

  const fields = {
    customer_name: 'ダミー顧客',
    employee_code: 'EMP001',
    product_name: '白衣',
    product_code: 'P001',
    size: 'M',
    unit_barcode: 'U001',
    asset_code: 'RU-00000001',
  }
  const page = api.buildLabelPageHtml(layout, fields)
  assert.ok(page.includes('ダミー顧客'))
  assert.ok(page.includes('白衣'))
  assert.ok(page.includes('font-weight:700') || page.includes('font-weight:bold'))
  assert.ok((page.match(/<svg/g) || []).length >= 2)
  // バーコード下の文字は HTML（SVG text ではない）
  assert.ok(page.includes('class="bc-text"'))
  assert.ok(page.includes('EMP001'))
  assert.ok(!/<svg[^>]*>[\s\S]*<text[\s\S]*<\/svg>/.test(page))

  const noneLayout = {
    ...layout,
    rows: [
      { type: 'text', cells: [{ field: 'customer_name', bold: false, size_pt: 7, align: 'left' }] },
      {
        type: 'barcode',
        cells: [{ field: 'none' }, { field: 'product_code' }],
        height_mm: 7,
        show_text: true,
      },
    ],
  }
  const nonePage = api.buildLabelPageHtml(noneLayout, fields)
  assert.strictEqual((nonePage.match(/<svg/g) || []).length, 1)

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
  const longFields = { ...fields, employee_code: longCode, product_code: longCode }
  const longSvg = api.code128Svg(longCode, { heightMm: 7, slotWidthMm: metrics.slotWidthMm, showText: true })
  assert.strictEqual(longSvg.warnNarrow, true)
  const longStats = api.analyzePrintJobs(layout, [longFields])
  assert.ok(longStats.tooLong >= 1)

  const emptyBarcodeFields = { ...fields, employee_code: '', product_code: '' }
  const stats = api.analyzePrintJobs(layout, [fields, emptyBarcodeFields, { ...fields, employee_code: 'あ' }])
  assert.strictEqual(stats.total, 3)
  assert.ok(stats.emptyBarcode >= 1)
  assert.ok(stats.invalidChars >= 1)

  // 印刷では不可文字を空欄、プレビューでは赤字
  const invalidPrint = api.buildLabelPageHtml(layout, { ...fields, employee_code: 'あ', product_code: 'P001' }, { forPrint: true })
  assert.ok(!invalidPrint.includes('バーコード不可'))
  const invalidPreview = api.buildLabelPageHtml(layout, { ...fields, employee_code: 'あ', product_code: 'P001' }, { forPrint: false })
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

  const html = api.barcodeLabelPrintHtml(layout, [fields])
  assert.ok(html.includes('@page'))
  assert.ok(html.includes('50mm') && html.includes('24mm'))
  assert.ok(html.includes('class="bc-text"'))

  console.log('ok')
})()
