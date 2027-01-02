'use strict'
/**
 * バーコード返却を使用中→未返却→返却済の順にする（jsdom・ダミーデータのみ）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const APP = fs.readFileSync(path.join(ROOT, 'rental_management/app.js'), 'utf8')
const HTML_RAW = fs.readFileSync(path.join(ROOT, 'rental_management/index.html'), 'utf8')
const HTML = HTML_RAW.replace(/<script[\s\S]*?<\/script>/g, '')

const customers = [{ id: 1, name: 'ダミー顧客甲', kana: 'ダミーコウ' }]
const sites = [{ id: 'site-a', customer_id: 1, name: '本店' }]
const products = [{ id: 1, code: 'P1', name: '作業ズボン', color: '紺', sizes: ['M'] }]
const handles = [{ id: 10, customer_id: 1, product_id: 1, embroidery: '' }]
const wearers = [
  {
    id: 7,
    customer_id: 1,
    name: 'ダミー太郎',
    employee_code: 'E1',
    staff_code: '',
    kana: '',
    department: '営業部',
    status: '在籍',
    site_id: 'site-a',
    notes: '',
    contracts: [{ id: 1, name: '夏契約', service_type: 'レンタル' }],
    contract_ids: [1],
    loan_count: 2,
    version: 1,
  },
]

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
  }, partial)
}

function cloneLoans() {
  return {
    7: [
      loan({ id: 70, unit_id: 700, barcode: 'BC-IN', asset_code: 'RU-00000700', returned_date: null, unreturned: 0 }),
      loan({
        id: 71, unit_id: 701, barcode: 'BC-CL', asset_code: 'RU-00000701',
        returned_date: null, unreturned: 0, relation_type: '着用登録',
        contract_service_type: 'CL',
        issued_snapshot: { unit: { ownership: '顧客所有' }, contract: { service_type: 'CL' } },
      }),
      loan({ id: 72, unit_id: 702, barcode: 'BC-UNRET', asset_code: 'RU-00000702', returned_date: null, unreturned: 1 }),
      loan({
        id: 73, unit_id: 703, barcode: 'BC-CL-UNRET', asset_code: 'RU-00000703',
        returned_date: null, unreturned: 1, relation_type: '着用登録',
        contract_service_type: 'CL',
        issued_snapshot: { unit: { ownership: '顧客所有' }, contract: { service_type: 'CL' } },
      }),
      loan({
        id: 74, unit_id: 704, barcode: 'BC-RET', asset_code: 'RU-00000704',
        returned_date: '2026-03-01', unreturned: 0, unit_status: '待機',
      }),
    ],
  }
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

function todayIso() {
  const d = new Date()
  return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0')
}

function findLoan(state, id) {
  return (state.loans[7] || []).find((row) => Number(row.id) === Number(id)) || null
}

function makeFetch(state) {
  return async (url, options = {}) => {
    const u = typeof url === 'string' ? url : String(url)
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
    if (u.startsWith('/api/rental/save')) {
      const body = JSON.parse(options.body || '{}')
      state.saveCalls.push(body)
      const row = findLoan(state, body.id)
      if (row && body.entity === 'loan' && body.action === 'mark_unreturned') {
        row.unreturned = 1
        row.returned_date = null
        row.version = Number(row.version || 1) + 1
      }
      if (row && body.entity === 'loan' && (body.action === 'return' || body.action === 'unassign')) {
        row.returned_date = body.returned_date || todayIso()
        row.return_notes = body.return_notes || ''
        row.unreturned = 0
        row.unit_status = '待機'
        row.version = Number(row.version || 1) + 1
      }
      return { ok: true, json: async () => ({ ok: true, id: body.id || 1 }) }
    }
    if (u.startsWith('/api/rental/wearer_roster')) {
      return {
        ok: true,
        json: async () => ({
          rows: wearers.map((w) => ({
            id: w.id,
            staff_code: w.staff_code,
            employee_code: w.employee_code,
            name: w.name,
            kana: w.kana,
            status: w.status,
            site_id: w.site_id,
            department: w.department,
            notes: w.notes,
            contracts: w.contracts,
            unreturned_count: (state.loans[w.id] || []).filter((l) => !l.returned_date && l.unreturned).length,
            items: [],
          })),
          total: wearers.length,
          products: [],
          departments: ['営業部'],
          department_unassigned_count: 0,
          site_counts: { sites: [{ site_id: 'site-a', active: wearers.length }], unassigned: 0 },
        }),
      }
    }
    if (u.includes('/api/rental/records?')) {
      const q = new URL(u, 'http://local').searchParams
      const entity = q.get('entity')
      const id = q.get('id')
      const wearerId = q.get('wearer_id')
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
            site_counts: { sites: [{ site_id: 'site-a', active: 1 }], unassigned: 0 },
          }),
        }
      }
      if (entity === 'loans' && id) {
        const row = findLoan(state, id)
        return { ok: true, json: async () => ({ rows: row ? [row] : [], total: row ? 1 : 0, page: 1, pageSize: 50 }) }
      }
      if (entity === 'loans') {
        const rows = state.loans[wearerId] || []
        return { ok: true, json: async () => ({ rows, total: rows.length, page: 1, pageSize: 500 }) }
      }
      if (entity === 'units' || entity === 'events') {
        return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
      }
      return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
    }
    if (u.includes('/api/rental/idcode')) {
      return { ok: true, json: async () => ({ total: 0, rows: [] }) }
    }
    return { ok: false, json: async () => ({ error: 'unexpected ' + u }) }
  }
}

async function boot(search, { canWrite = true } = {}) {
  const state = { saveCalls: [], canWrite, loans: cloneLoans(), confirmCalls: 0 }
  const dom = new JSDOM(HTML, { url: 'http://local' + search, runScripts: 'outside-only' })
  const { window } = dom
  window.HTMLDialogElement.prototype.showModal = function showModal() { this.open = true }
  window.HTMLDialogElement.prototype.close = function close() {
    this.open = false
    this.dispatchEvent(new window.Event('close'))
  }
  window.confirm = () => {
    state.confirmCalls += 1
    return true
  }
  window.fetch = makeFetch(state)
  window.history.replaceState = () => {}
  window.history.pushState = () => {}
  new window.Function(APP).call(window)
  await settle()
  return { window, document: window.document, state, $: (s) => window.document.querySelector(s) }
}

async function confirmYes(ctx) {
  assert.strictEqual(ctx.$('#loan-return-confirm').open, true)
  assert.ok(ctx.$('#loan-return-confirm-yes').textContent.includes('はい'))
  assert.ok(ctx.$('#loan-return-confirm-no').textContent.includes('いいえ'))
  ctx.$('#loan-return-confirm-yes').click()
  await settle()
}

async function confirmNo(ctx) {
  assert.strictEqual(ctx.$('#loan-return-confirm').open, true)
  ctx.$('#loan-return-confirm-no').click()
  await settle()
}

;(async () => {
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20270102_barcode_issue_merge2'))
  assert.ok(HTML_RAW.includes('/rental/style.css?v=20270102_barcode_issue_merge2'))
  assert.ok(HTML_RAW.includes('id="loan-return-confirm"'))
  assert.ok(!APP.includes("openEditor('loan', loan, loan.relation_type === '着用登録' ? 'unassign' : 'return')"))

  const uniforms = await boot('/rental/uniforms?customer_id=1')
  uniforms.document.querySelector('[data-select-wearer="7"]').click()
  await settle()
  assert.ok(!uniforms.$('#uniforms-active [data-return-loan]'))
  assert.ok(!uniforms.$('#uniforms-active [data-transfer-unit]'))
  uniforms.document.querySelector('#uniforms-active tr[data-loan-row="70"]').click()
  await settle()
  assert.strictEqual(uniforms.$('#uniform-return-flags').hidden, false)
  uniforms.$('#uniform-flag-unreturned').click()
  await settle()
  assert.strictEqual(uniforms.$('#editor').open, false)
  assert.ok(!uniforms.$('#fields [name="returned_date"]'))
  assert.ok(!uniforms.$('#fields [name="return_notes"]'))
  await confirmNo(uniforms)
  assert.strictEqual(uniforms.state.saveCalls.length, 0)
  assert.strictEqual(findLoan(uniforms.state, 70).unreturned, 0)
  assert.strictEqual(findLoan(uniforms.state, 70).returned_date, null)
  assert.ok(uniforms.$('#uniforms-status-tabs [data-uniform-status="in_use"]').classList.contains('active'))
  assert.ok(uniforms.$('#uniforms-active').textContent.includes('BC-IN'))

  uniforms.document.querySelector('#uniforms-active tr[data-loan-row="70"]').click()
  await settle()
  uniforms.$('#uniform-flag-unreturned').click()
  await settle()
  await confirmYes(uniforms)
  assert.strictEqual(uniforms.state.confirmCalls, 0)
  assert.strictEqual(uniforms.state.saveCalls.length, 1)
  assert.strictEqual(uniforms.state.saveCalls[0].action, 'mark_unreturned')
  assert.strictEqual(findLoan(uniforms.state, 70).unreturned, 1)
  assert.strictEqual(findLoan(uniforms.state, 70).returned_date, null)
  assert.ok(uniforms.$('#uniforms-status-tabs [data-uniform-status="unreturned"]').classList.contains('active'))
  const afterUnreturned = uniforms.$('#uniforms-active').textContent
  assert.ok(afterUnreturned.includes('BC-IN'), afterUnreturned)
  assert.ok(afterUnreturned.includes('未返却'), afterUnreturned)
  assert.ok(!afterUnreturned.includes('BC-RET'), afterUnreturned)
  assert.ok(!uniforms.$('#uniforms-active [data-return-loan]'))
  assert.ok(!uniforms.$('#uniforms-active [data-transfer-unit]'))

  uniforms.document.querySelector('#uniforms-active tr[data-loan-row="70"]').click()
  await settle()
  uniforms.$('#uniform-flag-returned').click()
  await settle()
  await confirmNo(uniforms)
  assert.strictEqual(uniforms.state.saveCalls.length, 1)
  assert.strictEqual(findLoan(uniforms.state, 70).unreturned, 1)
  assert.strictEqual(findLoan(uniforms.state, 70).returned_date, null)

  uniforms.document.querySelector('#uniforms-active tr[data-loan-row="70"]').click()
  await settle()
  uniforms.$('#uniform-flag-returned').click()
  await settle()
  await confirmYes(uniforms)
  assert.strictEqual(uniforms.state.saveCalls[1].action, 'return')
  assert.strictEqual(uniforms.state.saveCalls[1].returned_date, todayIso())
  assert.strictEqual(uniforms.state.saveCalls[1].return_notes, '')
  assert.ok(findLoan(uniforms.state, 70).returned_date)
  assert.strictEqual(findLoan(uniforms.state, 70).unreturned, 0)
  const afterReturned = uniforms.$('#uniforms-active').textContent
  assert.ok(!afterReturned.includes('BC-IN'), afterReturned)
  uniforms.$('#uniforms-status-tabs [data-uniform-status="returned"]').click()
  await settle()
  assert.ok(uniforms.$('#uniforms-active').textContent.includes('BC-IN'))
  assert.ok(!uniforms.$('#uniforms-active [data-return-loan="70"]'))
  assert.ok(!uniforms.$('#uniforms-active [data-transfer-unit="700"]'))

  uniforms.$('#uniforms-status-tabs [data-uniform-status="in_use"]').click()
  await settle()
  uniforms.document.querySelector('#uniforms-active tr[data-loan-row="71"]').click()
  await settle()
  uniforms.$('#uniform-flag-unreturned').click()
  await settle()
  await confirmYes(uniforms)
  assert.strictEqual(uniforms.state.saveCalls[2].action, 'mark_unreturned')
  assert.strictEqual(findLoan(uniforms.state, 71).unreturned, 1)
  assert.strictEqual(findLoan(uniforms.state, 71).returned_date, null)
  assert.ok(uniforms.$('#uniforms-status-tabs [data-uniform-status="unreturned"]').classList.contains('active'))

  uniforms.document.querySelector('#uniforms-active tr[data-loan-row="71"]').click()
  await settle()
  uniforms.$('#uniform-flag-returned').click()
  await settle()
  await confirmYes(uniforms)
  assert.strictEqual(uniforms.state.saveCalls[3].action, 'unassign')
  assert.ok(findLoan(uniforms.state, 71).returned_date)
  assert.strictEqual(findLoan(uniforms.state, 71).unreturned, 0)

  const detailCtx = await boot('/rental/uniforms?customer_id=1')
  detailCtx.document.querySelector('[data-select-wearer="7"]').click()
  await settle()
  assert.ok(!detailCtx.$('#uniforms-active [data-detail-loan]'))
  detailCtx.document.querySelector('#uniforms-active tr[data-loan-row="70"]').click()
  await settle()
  assert.strictEqual(detailCtx.$('#uniform-return-flags').hidden, false)
  assert.ok(!detailCtx.$('#detail-return'))
  detailCtx.$('#uniform-flag-unreturned').click()
  await settle()
  await confirmYes(detailCtx)
  assert.strictEqual(detailCtx.state.saveCalls[0].action, 'mark_unreturned')
  assert.strictEqual(findLoan(detailCtx.state, 70).returned_date, null)
  assert.strictEqual(findLoan(detailCtx.state, 70).unreturned, 1)
  assert.ok(detailCtx.$('#uniforms-status-tabs [data-uniform-status="unreturned"]').classList.contains('active'))

  detailCtx.document.querySelector('#uniforms-active tr[data-loan-row="70"]').click()
  await settle()
  detailCtx.$('#uniform-flag-returned').click()
  await settle()
  await confirmYes(detailCtx)
  assert.strictEqual(detailCtx.state.saveCalls[1].action, 'return')
  assert.ok(findLoan(detailCtx.state, 70).returned_date)

  const roster = await boot('/rental/wearers?customer_id=1')
  roster.document.querySelector('[data-roster-wearer="7"]').click()
  await settle()
  assert.strictEqual(roster.$('#wearer-roster-dialog').open, true)
  assert.ok(roster.$('#wearer-roster-dialog-loans [data-return-loan="70"]'))
  assert.strictEqual(roster.$('#wearer-roster-dialog-loans [data-return-loan="70"]').textContent, '返却')
  assert.ok(roster.$('#wearer-roster-dialog-loans [data-return-loan="71"]'))
  assert.strictEqual(roster.$('#wearer-roster-dialog-loans [data-return-loan="71"]').textContent, '着用解除')
  assert.ok(roster.$('#wearer-roster-dialog-loans [data-transfer-unit="700"]'))

  roster.$('#wearer-roster-dialog-loans [data-return-loan="70"]').click()
  await settle()
  await confirmNo(roster)
  assert.strictEqual(roster.state.saveCalls.length, 0)
  assert.strictEqual(findLoan(roster.state, 70).unreturned, 0)

  roster.$('#wearer-roster-dialog-loans [data-return-loan="70"]').click()
  await settle()
  await confirmYes(roster)
  assert.strictEqual(roster.state.saveCalls[0].action, 'mark_unreturned')
  assert.strictEqual(findLoan(roster.state, 70).returned_date, null)
  assert.strictEqual(findLoan(roster.state, 70).unreturned, 1)
  assert.strictEqual(roster.$('#wearer-roster-dialog').open, true)
  assert.ok(roster.$('#wearer-roster-status-tabs [data-roster-status="unreturned"]').classList.contains('active'))
  const rosterUnret = roster.$('#wearer-roster-dialog-loans').textContent
  assert.ok(rosterUnret.includes('BC-IN'), rosterUnret)
  assert.ok(rosterUnret.includes('未返却'), rosterUnret)
  assert.ok(roster.$('#wearer-roster-dialog-loans [data-return-loan="70"]'))
  assert.ok(!roster.$('#wearer-roster-dialog-loans [data-transfer-unit="700"]'))

  roster.$('#wearer-roster-dialog-loans [data-return-loan="70"]').click()
  await settle()
  await confirmYes(roster)
  assert.strictEqual(roster.state.saveCalls[1].action, 'return')
  assert.ok(findLoan(roster.state, 70).returned_date)
  assert.ok(!roster.$('#wearer-roster-dialog-loans').textContent.includes('BC-IN'))
  roster.$('#wearer-roster-status-tabs [data-roster-status="returned"]').click()
  await settle()
  assert.ok(roster.$('#wearer-roster-dialog-loans').textContent.includes('BC-IN'))
  assert.ok(!roster.$('#wearer-roster-dialog-loans [data-return-loan="70"]'))
  assert.ok(!roster.$('#wearer-roster-dialog-loans [data-return-loan="74"]'))
  assert.ok(!roster.$('#wearer-roster-dialog-loans [data-transfer-unit]'))

  const readonly = await boot('/rental/wearers?customer_id=1', { canWrite: false })
  readonly.document.querySelector('[data-roster-wearer="7"]').click()
  await settle()
  assert.ok(!readonly.$('#wearer-roster-dialog-loans [data-return-loan]'))
  const readonlyUniforms = await boot('/rental/uniforms?customer_id=1', { canWrite: false })
  readonlyUniforms.document.querySelector('[data-select-wearer="7"]').click()
  await settle()
  assert.ok(!readonlyUniforms.$('#uniforms-active [data-return-loan]'))

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
