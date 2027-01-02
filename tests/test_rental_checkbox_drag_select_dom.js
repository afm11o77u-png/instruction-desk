'use strict'
/**
 * 着用者一覧・バーコードポップアップ・バーコード発行のチェック欄ドラッグ選択（jsdom・ダミーデータのみ）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const APP = fs.readFileSync(path.join(ROOT, 'rental_management/app.js'), 'utf8')
const HTML_RAW = fs.readFileSync(path.join(ROOT, 'rental_management/index.html'), 'utf8')
const HTML = HTML_RAW.replace(/<script[\s\S]*?<\/script>/g, '')
const CSS = fs.readFileSync(path.join(ROOT, 'rental_management/style.css'), 'utf8')

const customers = [{ id: 1, name: 'ダミー顧客甲', kana: 'ダミーコウ' }]
const sites = [{ id: 'site-a', customer_id: 1, name: '本店' }]
const products = [{ id: 1, code: 'P1', name: '作業ズボン', color: '紺', sizes: ['M'] }]
const handles = [{ id: 10, customer_id: 1, product_id: 1, embroidery: '' }]

function wearer(overrides) {
  return Object.assign({
    id: 7,
    customer_id: 1,
    name: 'ダミー太郎',
    employee_code: 'E1',
    staff_code: 'S001',
    kana: 'ダミータロウ',
    department: '営業部',
    status: '在籍',
    site_id: 'site-a',
    notes: '',
    leave_scheduled_date: '',
    transfer_scheduled_date: '',
    contracts: [{ id: 1, name: '夏契約', service_type: 'レンタル' }],
    contract_ids: [1],
    loan_count: 3,
    version: 3,
    unreturned_count: 0,
    retired_in_use: false,
    items: [],
  }, overrides)
}

const wearerB = wearer({
  id: 8,
  name: 'ダミー花子',
  employee_code: 'E2',
  staff_code: 'S002',
  kana: 'ダミーハナコ',
  version: 4,
})

const wearerC = wearer({
  id: 9,
  name: 'ダミー次郎',
  employee_code: 'E3',
  staff_code: 'S003',
  kana: 'ダミージロウ',
  version: 5,
})

function loan(partial) {
  return Object.assign({
    customer_id: 1,
    customer_product_id: 10,
    product_id: 1,
    size: 'M',
    inseam_cm: 70,
    wash_count: 0,
    branch_no: '',
    relabel_needed: false,
    issued_snapshot: { unit: { ownership: '自社所有' }, contract: { service_type: 'レンタル' } },
    contract_id: 1,
    contract_name: '夏契約',
    contract_service_type: 'レンタル',
    contract_display_name: '作業ズボン',
    custom_item_key: '',
    custom_item_name: '',
    relation_type: '貸与',
    employee_code: 'E1',
    issued_date: '2026-01-15',
    return_notes: '',
    unit_status: '貸与中',
    wearer_name: 'ダミー太郎',
    version: 1,
    returned_date: null,
    unreturned: 0,
  }, partial)
}

function cloneLoans() {
  return [
    loan({ id: 70, unit_id: 700, barcode: 'BC-IN', asset_code: 'RU-00000700' }),
    loan({ id: 71, unit_id: 701, barcode: 'BC-IN2', asset_code: 'RU-00000701' }),
    loan({ id: 72, unit_id: 702, barcode: 'BC-IN3', asset_code: 'RU-00000702' }),
  ]
}

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms))
}

async function settle() {
  for (let i = 0; i < 25; i++) {
    await sleep(10)
    await new Promise((r) => setImmediate(r))
  }
}

function makeFetch(state) {
  return async (url) => {
    const u = typeof url === 'string' ? url : String(url)
    state.calls.push(u)
    if (u.startsWith('/api/rental/catalog')) {
      return {
        ok: true,
        json: async () => ({
          customers,
          products,
          handles,
          sites,
          presets: [],
          common_contracts: [],
          sharedContracts: true,
          canWrite: state.canWrite !== false,
          canImport: false,
          user: { name: 'テスト' },
        }),
      }
    }
    if (u.startsWith('/api/rental/wearer_roster')) {
      return { ok: true, json: async () => state.rosterPayload }
    }
    if (u.includes('/api/rental/records?')) {
      const q = new URL(u, 'http://local').searchParams
      const entity = q.get('entity')
      const id = q.get('id')
      const wearerId = q.get('wearer_id')
      if (entity === 'wearers' && id) {
        const row = [wearer(), wearerB, wearerC].find((item) => String(item.id) === String(id))
        return { ok: true, json: async () => ({ rows: row ? [row] : [], total: row ? 1 : 0, page: 1, pageSize: 50 }) }
      }
      if (entity === 'wearers') {
        const rows = [wearer(), wearerB, wearerC]
        return {
          ok: true,
          json: async () => ({
            rows,
            total: rows.length,
            page: 1,
            pageSize: 50,
            site_counts: { sites: [{ site_id: 'site-a', active: 3 }], unassigned: 0 },
            departments: ['営業部'],
            department_unassigned_count: 0,
          }),
        }
      }
      if (entity === 'loans' && id) {
        const row = (state.loans || []).find((item) => String(item.id) === String(id))
        return { ok: true, json: async () => ({ rows: row ? [row] : [], total: row ? 1 : 0, page: 1, pageSize: 50 }) }
      }
      if (entity === 'loans') {
        const rows = String(wearerId) === '7' ? state.loans : []
        return { ok: true, json: async () => ({ rows, total: rows.length, page: 1, pageSize: 500 }) }
      }
      return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
    }
    return { ok: false, json: async () => ({ error: 'unexpected ' + u }) }
  }
}

async function boot(search, { canWrite = true } = {}) {
  const state = {
    calls: [],
    canWrite,
    rosterPayload: {
      rows: [wearer(), wearerB, wearerC],
      total: 3,
      products: [],
      departments: ['営業部'],
      department_unassigned_count: 0,
      site_counts: { sites: [{ site_id: 'site-a', active: 3 }], unassigned: 0 },
    },
    loans: cloneLoans(),
  }
  const alerts = []
  const dom = new JSDOM(HTML, { url: 'http://local' + search, runScripts: 'outside-only' })
  const { window } = dom
  window.HTMLDialogElement.prototype.showModal = function showModal() { this.open = true }
  window.HTMLDialogElement.prototype.close = function close() {
    this.open = false
    this.dispatchEvent(new window.Event('close'))
  }
  window.confirm = () => true
  window.alert = (message) => { alerts.push(String(message || '')) }
  window.fetch = makeFetch(state)
  window.history.replaceState = () => {}
  window.history.pushState = () => {}
  new window.Function(APP).call(window)
  await settle()
  return { window, document: window.document, state, alerts, $: (s) => window.document.querySelector(s) }
}

function fireMouse(ctx, el, type, extra) {
  const opts = extra || {}
  el.dispatchEvent(new ctx.window.MouseEvent(type, {
    bubbles: true,
    cancelable: true,
    button: 0,
    buttons: Object.prototype.hasOwnProperty.call(opts, 'buttons')
      ? opts.buttons
      : (type === 'mouseup' ? 0 : 1),
    view: ctx.window,
  }))
}

function dragAcross(ctx, boxes) {
  assert.ok(boxes.length >= 2, 'need at least two checkboxes to drag')
  fireMouse(ctx, boxes[0], 'mousedown')
  for (let i = 1; i < boxes.length; i++) {
    fireMouse(ctx, boxes[i], 'mouseover')
    fireMouse(ctx, boxes[i], 'mousemove')
  }
  fireMouse(ctx, boxes[boxes.length - 1], 'mouseup')
  fireMouse(ctx, boxes[0], 'click')
}

function wearerBoxes(ctx) {
  return [7, 8, 9].map((id) => {
    const box = ctx.document.querySelector('#wearers-roster-rows input[data-roster-wearer-check][value="' + id + '"]')
    assert.ok(box, 'wearer checkbox missing for ' + id)
    return box
  })
}

function loanBoxes(ctx, root) {
  return [700, 701, 702].map((id) => {
    const box = ctx.document.querySelector(root + ' input[data-roster-loan-check][value="' + id + '"], ' + root + ' input[data-unit-check][value="' + id + '"]')
    assert.ok(box, 'loan checkbox missing for ' + id + ' in ' + root)
    return box
  })
}

function checkedValues(boxes) {
  return boxes.map((box) => box.checked)
}

;(async () => {
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20270102_barcode_issue_merge2'))
  assert.ok(HTML_RAW.includes('/rental/style.css?v=20270102_barcode_issue_merge2'))
  assert.ok(HTML_RAW.includes('/workspace-switcher.css?v=20270101_ui_fonts'))
  assert.ok(HTML_RAW.includes('/workspace-switcher.js?v=20270101_sidebar_pip2'))
  assert.ok(CSS.includes('body.check-drag-selecting'))
  assert.ok(APP.includes('data-roster-wearer-check'))
  assert.ok(APP.includes('check-drag-selecting'))
  assert.ok(APP.includes('label, td.check-cell'))

  const roster = await boot('/rental/wearers?customer_id=1')
  const rosterBoxes = wearerBoxes(roster)
  assert.deepStrictEqual(checkedValues(rosterBoxes), [false, false, false])
  assert.ok(roster.$('#wearers-roster-batch-hint').textContent.includes('0件選択中'))

  dragAcross(roster, rosterBoxes)
  await settle()
  assert.deepStrictEqual(checkedValues(rosterBoxes), [true, true, true])
  assert.ok(roster.$('#wearers-roster-batch-hint').textContent.includes('3件選択中'))
  assert.strictEqual(roster.$('#wearer-roster-dialog').open, false)

  dragAcross(roster, rosterBoxes)
  await settle()
  assert.deepStrictEqual(checkedValues(rosterBoxes), [false, false, false])
  assert.ok(roster.$('#wearers-roster-batch-hint').textContent.includes('0件選択中'))
  assert.strictEqual(roster.$('#wearer-roster-dialog').open, false)

  const cell = rosterBoxes[0].closest('td.check-cell')
  fireMouse(roster, cell, 'mousedown')
  fireMouse(roster, rosterBoxes[1].closest('td.check-cell'), 'mouseover')
  fireMouse(roster, rosterBoxes[2].closest('td.check-cell'), 'mouseover')
  fireMouse(roster, rosterBoxes[2].closest('td.check-cell'), 'mouseup')
  fireMouse(roster, cell, 'click')
  await settle()
  assert.deepStrictEqual(checkedValues(rosterBoxes), [true, true, true])
  assert.strictEqual(roster.$('#wearer-roster-dialog').open, false)
  assert.ok(roster.$('#wearers-roster-batch-hint').textContent.includes('3件選択中'))

  const released = await boot('/rental/wearers?customer_id=1')
  const releasedBoxes = wearerBoxes(released)
  fireMouse(released, releasedBoxes[0], 'mousedown')
  fireMouse(released, releasedBoxes[1], 'mouseover')
  fireMouse(released, releasedBoxes[1], 'mousemove')
  assert.deepStrictEqual(checkedValues(releasedBoxes), [true, true, false])
  fireMouse(released, releasedBoxes[2], 'mouseover', { buttons: 0 })
  fireMouse(released, releasedBoxes[2], 'mousemove', { buttons: 0 })
  await settle()
  assert.deepStrictEqual(checkedValues(releasedBoxes), [true, true, false])
  assert.ok(released.$('#wearers-roster-batch-hint').textContent.includes('2件選択中'))
  assert.strictEqual(released.$('#wearer-roster-dialog').open, false)
  fireMouse(released, releasedBoxes[2], 'mouseover', { buttons: 0 })
  fireMouse(released, releasedBoxes[2], 'mousemove', { buttons: 0 })
  assert.deepStrictEqual(checkedValues(releasedBoxes), [true, true, false])

  rosterBoxes.forEach((box) => { box.checked = false })
  rosterBoxes[0].dispatchEvent(new roster.window.Event('change', { bubbles: true }))
  rosterBoxes[0].click()
  await settle()
  assert.strictEqual(rosterBoxes[0].checked, true)
  assert.strictEqual(rosterBoxes[1].checked, false)
  assert.ok(roster.$('#wearers-roster-batch-hint').textContent.includes('1件選択中'))
  rosterBoxes[0].click()
  await settle()
  assert.strictEqual(rosterBoxes[0].checked, false)
  assert.ok(roster.$('#wearers-roster-batch-hint').textContent.includes('0件選択中'))
  assert.strictEqual(roster.$('#wearer-roster-dialog').open, false)

  const paddingCell = rosterBoxes[0].closest('td.check-cell')
  fireMouse(roster, paddingCell, 'mousedown')
  fireMouse(roster, paddingCell, 'mouseup')
  paddingCell.click()
  await settle()
  assert.strictEqual(rosterBoxes[0].checked, false)
  assert.strictEqual(roster.$('#wearer-roster-dialog').open, false)

  roster.document.querySelector('[data-roster-wearer="7"] td.roster-name').click()
  await settle()
  assert.strictEqual(roster.$('#wearer-roster-dialog').open, true)
  const popupBoxes = loanBoxes(roster, '#wearer-roster-dialog-loans')
  assert.ok(roster.$('#wearer-roster-dialog-batch-hint').textContent.includes('0件選択中'))
  dragAcross(roster, popupBoxes)
  await settle()
  assert.deepStrictEqual(checkedValues(popupBoxes), [true, true, true])
  assert.ok(roster.$('#wearer-roster-dialog-batch-hint').textContent.includes('3件選択中'))
  dragAcross(roster, popupBoxes)
  await settle()
  assert.deepStrictEqual(checkedValues(popupBoxes), [false, false, false])
  assert.ok(roster.$('#wearer-roster-dialog-batch-hint').textContent.includes('0件選択中'))
  popupBoxes[1].click()
  await settle()
  assert.deepStrictEqual(checkedValues(popupBoxes), [false, true, false])
  assert.ok(roster.$('#wearer-roster-dialog-batch-hint').textContent.includes('1件選択中'))

  const uniforms = await boot('/rental/uniforms?customer_id=1')
  uniforms.document.querySelector('[data-select-wearer="7"]').click()
  await settle()
  const unitBoxes = loanBoxes(uniforms, '#uniforms-active')
  assert.strictEqual(uniforms.$('#print-labels').hidden, true)
  assert.strictEqual(uniforms.$('#print-labels-hint').hidden, true)
  dragAcross(uniforms, unitBoxes)
  await settle()
  assert.deepStrictEqual(checkedValues(unitBoxes), [true, true, true])
  assert.strictEqual(uniforms.$('#print-labels').hidden, false)
  assert.ok(uniforms.$('#print-labels-hint').textContent.includes('3 件選択中'))
  dragAcross(uniforms, unitBoxes)
  await settle()
  assert.deepStrictEqual(checkedValues(unitBoxes), [false, false, false])
  assert.strictEqual(uniforms.$('#print-labels').hidden, true)
  assert.strictEqual(uniforms.$('#print-labels-hint').hidden, true)
  unitBoxes[0].click()
  await settle()
  assert.deepStrictEqual(checkedValues(unitBoxes), [true, false, false])
  assert.strictEqual(uniforms.$('#print-labels').hidden, true)
  assert.strictEqual(uniforms.$('#print-labels-hint').hidden, true)

  const readonly = await boot('/rental/wearers?customer_id=1', { canWrite: false })
  assert.ok(!readonly.document.querySelector('[data-roster-wearer-check]'))
  const readonlyRow = readonly.document.querySelector('[data-roster-wearer="7"]')
  fireMouse(readonly, readonlyRow, 'mousedown')
  fireMouse(readonly, readonlyRow, 'mouseover')
  fireMouse(readonly, readonlyRow, 'mouseup')
  readonlyRow.click()
  await settle()
  assert.strictEqual(readonly.$('#wearer-roster-dialog').open, true)
  assert.ok(!readonly.document.querySelector('[data-roster-loan-check]'))

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
