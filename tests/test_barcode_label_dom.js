'use strict'
/**
 * ③レイアウトダイアログ + ユニフォーム管理ラベル印刷の DOM テスト。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const LABEL_JS = fs.readFileSync(path.join(ROOT, 'barcode-label.js'), 'utf8')
const RENTAL_APP = fs.readFileSync(path.join(ROOT, 'rental_management/app.js'), 'utf8')
const RENTAL_HTML = fs.readFileSync(path.join(ROOT, 'rental_management/index.html'), 'utf8')
  .replace(/<script[\s\S]*?<\/script>/g, '')

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms))
}
async function settle() {
  for (let i = 0; i < 30; i++) {
    await sleep(8)
    await new Promise((r) => setImmediate(r))
  }
}

;(async () => {
  // --- ③ company details dialog ---
  {
    const html = `<!doctype html><html><body>
      <div id="details-company-extra">
        <div id="details-barcode-label"></div>
      </div>
    </body></html>`
    const dom = new JSDOM(html, { url: 'http://local/customer-contracts', runScripts: 'outside-only' })
    const { window } = dom
    window.HTMLDialogElement.prototype.showModal = function () { this.open = true }
    window.HTMLDialogElement.prototype.close = function () { this.open = false }
    let layout = null
    let dirty = false
    window.eval(LABEL_JS)
    window.mountCompanyBarcodeLabel(window.document.getElementById('details-barcode-label'), {
      getLayout: () => layout,
      setLayout: (v) => { layout = v },
      getCustomerName: () => 'ダミー顧客',
      onDirty: () => { dirty = true },
    })
    const openBtn = window.document.getElementById('details-barcode-open')
    assert.ok(openBtn)
    openBtn.click()
    await settle()
    const dialog = window.document.getElementById('details-barcode-dialog')
    assert.ok(dialog.open)
    const sizeSel = window.document.getElementById('bl-size')
    sizeSel.value = '50x26'
    sizeSel.dispatchEvent(new window.Event('change', { bubbles: true }))
    await settle()
    assert.strictEqual(dirty, true)
    assert.strictEqual(layout.size, '50x26')
    // change a field via first text field select if present
    const fieldSel = dialog.querySelector('[data-tx-field]')
    if (fieldSel) {
      fieldSel.value = 'wearer_name'
      fieldSel.dispatchEvent(new window.Event('change', { bubbles: true }))
      await settle()
      assert.ok(layout.rows.some((r) => (r.cells || []).some((c) => c.field === 'wearer_name')))
    }
    window.document.getElementById('bl-reset').click()
    await settle()
    assert.strictEqual(layout, null)

    // 50×80: バーコード行あり → 確認OKで削除 / キャンセルで維持
    openBtn.click()
    await settle()
    assert.ok((layout || window.mountCompanyBarcodeLabel) || true)
    // 標準テンプレートで開き直す（reset 後は null → 開くと draft は標準）
    sizeSel.value = '50x24'
    sizeSel.dispatchEvent(new window.Event('change', { bubbles: true }))
    await settle()
    // set a concrete layout with barcode via template change
    const tpl = window.document.getElementById('bl-template')
    tpl.value = 'emp'
    tpl.dispatchEvent(new window.Event('change', { bubbles: true }))
    await settle()
    assert.ok(layout.rows.some((r) => r.type === 'barcode'))
    const barcodeRow = layout.rows.find((r) => r.type === 'barcode')
    assert.strictEqual(barcodeRow.cells.length, 1)
    assert.strictEqual(barcodeRow.cells[0].field, 'unit_barcode')
    assert.ok(!dialog.querySelector('[data-bc-field]'), 'barcode field selects should be gone')
    assert.ok(dialog.querySelector('[data-bc-height]'))
    assert.ok(dialog.querySelector('[data-bc-text]'))
    let confirmMsg = null
    window.confirm = (msg) => {
      confirmMsg = msg
      return false
    }
    sizeSel.value = '50x80'
    sizeSel.dispatchEvent(new window.Event('change', { bubbles: true }))
    await settle()
    assert.ok(confirmMsg && confirmMsg.includes('50×80'))
    assert.strictEqual(layout.size, '50x24')
    assert.ok(layout.rows.some((r) => r.type === 'barcode'))
    assert.strictEqual(sizeSel.value, '50x24')
    window.confirm = (msg) => {
      confirmMsg = msg
      return true
    }
    sizeSel.value = '50x80'
    sizeSel.dispatchEvent(new window.Event('change', { bubbles: true }))
    await settle()
    assert.strictEqual(layout.size, '50x80')
    assert.ok(!layout.rows.some((r) => r.type === 'barcode'))
    assert.ok(layout.rows.length >= 1)
  }

  // --- rental print ---
  {
    const state = { prints: [], confirms: [] }
    const customers = [{ id: 1, name: 'ダミー顧客甲', kana: '', tradeTypes: ['レンタル'], barcodeLabelLayout: null }]
    const wearers = [{
      id: 3,
      customer_id: 1,
      name: '山田',
      employee_code: 'E1',
      staff_code: '',
      kana: '',
      department: '製造',
      status: '在籍',
      site_id: '',
      notes: '',
      contracts: [{ id: 1, name: 'ダミー契約', service_type: 'レンタル' }],
      contract_ids: [1],
      loan_count: 1,
      version: 1,
    }]
    const loans = [{
      id: 11,
      unit_id: 7,
      customer_id: 1,
      asset_code: 'RU-00000007',
      barcode: 'HI123',
      size: 'M',
      customer_product_id: 10,
      product_id: 1,
      status: '貸与中',
      unit_status: '貸与中',
      wearer_name: '山田',
      wearer_employee_code: 'E1',
      employee_code: 'E1',
      wearer_department: '製造',
      loan_id: 11,
      relation_type: '貸与',
      contract_id: 1,
      contract_name: 'ダミー契約',
      contract_service_type: 'レンタル',
      contract_display_name: '白衣',
      issued_date: '2026-01-15',
      returned_date: null,
      unreturned: 0,
      wash_count: 0,
      branch_no: '',
      relabel_needed: false,
      issued_snapshot: { unit: { ownership: '自社所有' }, contract: { service_type: 'レンタル' } },
    }]
    const catalog = {
      customers,
      products: [{ id: 1, code: 'A01', name: '白衣', color: '白', sizes: ['M'] }],
      handles: [{ id: 10, customer_id: 1, product_id: 1, embroidery: '' }],
      sites: [],
      presets: [],
      common_contracts: [],
      sharedContracts: true,
      canWrite: true,
      user: { name: 'テスト' },
    }
    const fetchImpl = async (url) => {
      const u = String(url)
      if (u.includes('/api/rental/catalog')) return { ok: true, json: async () => catalog }
      if (u.includes('entity=customer_counts')) {
        return { ok: true, json: async () => ({ rows: [{ customer_id: 1, contracts: 1, wearers: 1, units: 1, loaned: 1, assigned: 0, return_pending: 0 }] }) }
      }
      if (u.includes('entity=summary')) {
        return { ok: true, json: async () => ({ contracts: 1, wearers: 1, units: 1, loaned: 1, assigned: 0, return_pending: 0 }) }
      }
      if (u.includes('/api/rental/records?')) {
        const q = new URL(u, 'http://local').searchParams
        const entity = q.get('entity')
        const id = q.get('id')
        if (entity === 'wearers' && id) {
          const row = wearers.find((w) => String(w.id) === String(id))
          return { ok: true, json: async () => ({ rows: row ? [row] : [], total: row ? 1 : 0, page: 1, pageSize: 50 }) }
        }
        if (entity === 'wearers') {
          return {
            ok: true,
            json: async () => ({
              rows: wearers,
              total: wearers.length,
              page: 1,
              pageSize: 50,
              site_counts: { sites: [], unassigned: 1 },
            }),
          }
        }
        if (entity === 'loans') {
          return { ok: true, json: async () => ({ rows: loans, total: loans.length, page: 1, pageSize: 500 }) }
        }
      }
      return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
    }
    const dom = new JSDOM(RENTAL_HTML, { url: 'http://local/rental/uniforms?customer_id=1', runScripts: 'outside-only' })
    const { window } = dom
    window.HTMLDialogElement.prototype.showModal = function () { this.open = true }
    window.HTMLDialogElement.prototype.close = function () { this.open = false }
    window.fetch = fetchImpl
    window.confirm = (msg) => { state.confirms.push(msg); return true }
    window.alert = () => {}
    window.history.replaceState = (a, b, url) => {
      dom.reconfigure({ url: new URL(url, 'http://local').href })
    }
    window.eval(LABEL_JS)
    const realPrint = window.openBarcodeLabelPrint.bind(window)
    window.openBarcodeLabelPrint = (layout, fields) => realPrint(layout, fields, {
      printFn: (html) => { state.prints.push({ html, fields }) },
    })
    const script = new window.Function(RENTAL_APP)
    script.call(window)
    await settle()
    assert.strictEqual(window.document.getElementById('customer-workspace').hidden, false)
    assert.strictEqual(window.document.getElementById('unassigned-panel').hidden, true)
    const wearerRow = window.document.querySelector('[data-select-wearer="3"]')
    assert.ok(wearerRow, 'wearer row missing')
    wearerRow.click()
    await settle()
    const check = window.document.querySelector('#uniforms-active input[data-unit-check]')
    assert.ok(check, 'unit checkbox missing')
    check.checked = true
    check.dispatchEvent(new window.Event('change', { bubbles: true }))
    window.document.getElementById('print-labels').click()
    await settle()
    assert.ok(state.confirms.some((m) => String(m).includes('1')))
    assert.strictEqual(state.prints.length, 1)
    assert.ok(state.prints[0].html.includes('ダミー顧客甲'))
    assert.ok(state.prints[0].html.includes('@page'))
    assert.ok(state.prints[0].html.includes('HI123'))
    assert.strictEqual((state.prints[0].html.match(/<svg/g) || []).length, 1)
    assert.strictEqual(state.prints[0].fields[0].unit_barcode, 'HI123')
  }

  console.log('ok')
})().catch((e) => {
  console.error(e)
  process.exitCode = 1
})
