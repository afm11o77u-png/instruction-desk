'use strict'
/**
 * 着用者一覧の異動ボタンと、全顧客の異動予定・異動一覧（jsdom・ダミー応答のみ）。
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

const customers = [
  { id: 1, name: 'ダミー顧客甲', kana: 'ダミーコウ' },
  { id: 2, name: 'ダミー顧客乙', kana: 'ダミーオツ' },
]
const sites = [
  { id: 'site-a', customer_id: 1, name: '本店' },
  { id: 'site-b', customer_id: 1, name: '札幌店' },
  { id: 'site-d', customer_id: 2, name: '函館店' },
]
const products = [{ id: 1, code: 'P1', name: '作業ズボン', color: '紺', sizes: ['M'] }]
const handles = [{ id: 10, customer_id: 1, product_id: 1, embroidery: '' }]

function futureIso(days) {
  const now = new Date()
  now.setDate(now.getDate() + days)
  const month = String(now.getMonth() + 1).padStart(2, '0')
  const day = String(now.getDate()).padStart(2, '0')
  return now.getFullYear() + '-' + month + '-' + day
}

function monthDayLabel(iso) {
  const matched = String(iso || '').match(/^(\d{4})-(\d{2})-(\d{2})$/)
  return Number(matched[2]) + '/' + Number(matched[3])
}

const FUTURE_TRANSFER_DATE = futureIso(30)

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
    joined_date: '2024-04-01',
    service_start_date: '2024-04-15',
    left_date: '',
    leave_scheduled_date: '',
    transfer_scheduled_date: '',
    size_notes: '',
    name_label: 'ダミー太郎',
    barcode_color: '青',
    name_color: '黒',
    contracts: [{ id: 1, name: '夏契約', service_type: 'レンタル' }],
    contract_ids: [1],
    loan_count: 1,
    version: 3,
    unreturned_count: 0,
    retired_in_use: false,
    items: [],
  }, overrides)
}

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms))
}

async function settle() {
  for (let i = 0; i < 20; i++) {
    await sleep(10)
    await new Promise((r) => setImmediate(r))
  }
}

function makeFetch(state) {
  return async (url, options) => {
    const u = typeof url === 'string' ? url : String(url)
    state.calls.push({ url: u, options: options || null })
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
    if (u.startsWith('/api/rental/wearer_transfers')) {
      const q = new URL(u, 'http://local').searchParams
      const kind = q.get('kind')
      return { ok: true, json: async () => state.transferLists[kind] || { rows: [], total: 0, kind } }
    }
    if (u.startsWith('/api/rental/wearer_transfer')) {
      const body = options && options.body ? JSON.parse(options.body) : {}
      state.transferCalls.push(body)
      if (state.transferError) {
        return { ok: false, json: async () => ({ error: state.transferError }) }
      }
      return { ok: true, json: async () => ({ ok: true, id: body.transfer_id || 11 }) }
    }
    if (u.startsWith('/api/rental/records?')) {
      return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
    }
    return { ok: false, json: async () => ({ error: 'unexpected ' + u }) }
  }
}

async function boot(search, { canWrite = true, rosterPayload, transferLists } = {}) {
  const state = {
    calls: [],
    transferCalls: [],
    canWrite,
    rosterPayload: rosterPayload || {
      rows: [wearer()],
      total: 1,
      products: [],
      departments: ['営業部'],
      department_unassigned_count: 0,
      site_counts: { sites: [{ site_id: 'site-a', active: 1 }], unassigned: 0 },
    },
    transferLists: transferLists || {
      scheduled: {
        kind: 'scheduled',
        total: 2,
        rows: [
          {
            id: 21, customer_id: 1, customer_name: 'ダミー顧客甲', wearer_id: 7,
            wearer_name: 'ダミー太郎', transfer_date: FUTURE_TRANSFER_DATE,
            from_site_name: '本店', to_site_name: '札幌店',
          },
          {
            id: 22, customer_id: 2, customer_name: 'ダミー顧客乙', wearer_id: 8,
            wearer_name: 'ダミー花子', transfer_date: FUTURE_TRANSFER_DATE,
            from_site_name: '函館店', to_site_name: '函館店',
          },
        ],
      },
      applied: {
        kind: 'applied',
        total: 1,
        rows: [
          {
            id: 31, customer_id: 2, customer_name: 'ダミー顧客乙', wearer_id: 8,
            wearer_name: 'ダミー花子', transfer_date: '2026-12-20',
            from_site_name: '函館店', to_site_name: '函館店',
          },
        ],
      },
    },
  }
  const confirmations = []
  const alerts = []
  const dom = new JSDOM(HTML, { url: 'http://local' + search, runScripts: 'outside-only' })
  const { window } = dom
  window.HTMLDialogElement.prototype.showModal = function showModal() { this.open = true }
  window.HTMLDialogElement.prototype.close = function close() {
    this.open = false
    this.dispatchEvent(new window.Event('close'))
  }
  window.confirm = (message) => {
    confirmations.push(String(message || ''))
    return state.confirmResult !== false
  }
  window.alert = (message) => { alerts.push(String(message || '')) }
  window.fetch = makeFetch(state)
  new window.Function(APP).call(window)
  await settle()
  return { window, document: window.document, state, confirmations, alerts, $: (s) => window.document.querySelector(s) }
}

;(async () => {
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20270102_barcode_issue_merge2'))
  assert.ok(HTML_RAW.includes('/rental/style.css?v=20270102_barcode_issue_merge2'))
  assert.ok(!HTML_RAW.includes('>異動予定</a>'))
  assert.ok(HTML_RAW.includes('>異動処理</a>'))
  assert.ok(HTML_RAW.includes('id="wearer-transfer-dialog"'))
  assert.ok(HTML_RAW.includes('id="transfer-workspace"'))
  assert.ok(HTML_RAW.includes('id="transfer-kind-tabs"'))
  assert.ok(HTML_RAW.includes('data-transfer-list-kind="scheduled"'))
  assert.ok(HTML_RAW.includes('data-transfer-list-kind="applied"'))
  const menu = HTML_RAW.split('id="customer-nav"')[1].split('</div>')[0]
  assert.ok(!menu.includes('異動予定'))
  assert.strictEqual((menu.match(/異動処理/g) || []).length, 1)
  assert.ok(menu.includes('href="/rental/transfer-schedules">異動処理</a>'))
  assert.ok(menu.indexOf('バーコード発行') < menu.indexOf('異動処理'))
  assert.ok(menu.indexOf('異動処理') < menu.indexOf('>料金・請求</a>'))
  assert.ok(CSS.includes('#wearer-transfer-dialog'))
  assert.ok(CSS.includes('.uniforms-status-tabs'))

  const roster = await boot('/rental/wearers?customer_id=1')
  const row = roster.document.querySelector('[data-roster-wearer="7"]')
  assert.ok(row.querySelector('[data-roster-ops="7"]'))
  assert.ok(!row.querySelector('[data-leave-wearer]'))
  assert.ok(!row.querySelector('[data-transfer-wearer]'))
  row.querySelector('[data-roster-ops="7"]').click()
  await settle()
  const leaveBtn = roster.document.querySelector('#roster-ops-menu [data-leave-wearer="7"]')
  const transferBtn = roster.document.querySelector('#roster-ops-menu [data-transfer-wearer="7"]')
  assert.ok(leaveBtn)
  assert.ok(transferBtn)
  assert.strictEqual(transferBtn.textContent, '異動')
  assert.ok(leaveBtn.compareDocumentPosition(transferBtn) & roster.window.Node.DOCUMENT_POSITION_FOLLOWING)

  transferBtn.click()
  await settle()
  assert.strictEqual(roster.$('#wearer-transfer-dialog').open, true)
  const options = [...roster.$('#wearer-transfer-site').options].map((opt) => opt.value).filter(Boolean)
  assert.deepStrictEqual(options, ['site-b'])
  assert.ok(!options.includes('site-a'))
  assert.ok(!options.includes('site-d'))

  roster.$('#wearer-transfer-date').value = '2026-12-20'
  roster.$('#wearer-transfer-site').value = 'site-b'
  roster.$('#wearer-transfer-form').dispatchEvent(new roster.window.Event('submit', { bubbles: true, cancelable: true }))
  await settle()
  assert.ok(roster.confirmations.length >= 1)
  assert.strictEqual(roster.state.transferCalls.length, 1)
  assert.strictEqual(roster.state.transferCalls[0].action, 'transfer')
  assert.strictEqual(roster.state.transferCalls[0].transfer_date, '2026-12-20')
  assert.strictEqual(roster.state.transferCalls[0].to_site_id, 'site-b')
  assert.strictEqual(roster.state.transferCalls[0].wearer_id, 7)

  const scheduled = await boot('/rental/wearers?customer_id=1', {
    rosterPayload: {
      rows: [wearer({ transfer_scheduled_date: FUTURE_TRANSFER_DATE })],
      total: 1,
      products: [],
      departments: ['営業部'],
      department_unassigned_count: 0,
      site_counts: { sites: [{ site_id: 'site-a', active: 1 }], unassigned: 0 },
    },
  })
  const scheduledRow = scheduled.document.querySelector('[data-roster-wearer="7"]')
  assert.ok(scheduledRow.textContent.includes(monthDayLabel(FUTURE_TRANSFER_DATE) + ' 異動予定'), scheduledRow.textContent)
  scheduledRow.querySelector('[data-roster-ops="7"]').click()
  await settle()
  scheduled.document.querySelector('#roster-ops-menu [data-transfer-wearer="7"]').click()
  await settle()
  assert.ok(scheduled.alerts.some((text) => text.includes('先に取り消してください')))
  assert.strictEqual(scheduled.$('#wearer-transfer-dialog').open, false)

  const retired = await boot('/rental/wearers?customer_id=1', {
    rosterPayload: {
      rows: [wearer({ status: '退職', left_date: '2026-12-01' })],
      total: 1,
      products: [],
      departments: ['営業部'],
      department_unassigned_count: 0,
      site_counts: { sites: [{ site_id: 'site-a', active: 1 }], unassigned: 0 },
    },
  })
  const retiredRow = retired.document.querySelector('[data-roster-wearer="7"]')
  retiredRow.querySelector('[data-roster-ops="7"]').click()
  await settle()
  assert.ok(!retired.document.querySelector('[data-transfer-wearer]'))

  const readonly = await boot('/rental/wearers?customer_id=1', { canWrite: false })
  assert.ok(!readonly.document.querySelector('[data-roster-ops]'))
  assert.ok(!readonly.document.querySelector('[data-transfer-wearer]'))

  const schedules = await boot('/rental/transfer-schedules')
  assert.strictEqual(schedules.$('#transfer-workspace').hidden, false)
  assert.strictEqual(schedules.$('#customer-empty').hidden, true)
  assert.strictEqual(schedules.document.title, '異動処理 | 指示書デスク')
  assert.strictEqual(schedules.document.querySelector('.page-title h1').textContent, '異動処理')
  assert.strictEqual(schedules.$('#transfer-list-title').textContent, '異動予定')
  assert.ok(schedules.$('#transfer-list-lead').textContent.includes('まだ反映していない異動予定'))
  assert.ok(schedules.$('#transfer-kind-tabs [data-transfer-list-kind="scheduled"]').classList.contains('active'))
  assert.ok(!schedules.$('#transfer-kind-tabs [data-transfer-list-kind="applied"]').classList.contains('active'))
  assert.ok(schedules.document.querySelector('.rental-menu [data-tab="transfers"]').classList.contains('active'))
  const headers = [...schedules.document.querySelectorAll('#transfer-list-rows')[0].closest('table').querySelectorAll('thead th')].map((th) => th.textContent)
  assert.deepStrictEqual(headers, ['顧客', 'バーコード', '着用者', '異動前の着用者', '異動先の着用者', '異動日', '異動前の拠点', '異動先の拠点', '取消'])
  const scheduleText = schedules.$('#transfer-list-rows').textContent
  assert.ok(scheduleText.includes('ダミー顧客甲'), scheduleText)
  assert.ok(scheduleText.includes('ダミー顧客乙'), scheduleText)
  assert.ok(scheduleText.includes('ダミー太郎'), scheduleText)
  assert.ok(schedules.document.querySelector('[data-cancel-transfer="21"]'))
  schedules.document.querySelector('[data-cancel-transfer="21"]').click()
  await settle()
  assert.ok(schedules.confirmations.some((text) => text.includes('ダミー太郎の異動予定を取り消します。よろしいですか？')))
  assert.strictEqual(schedules.state.transferCalls[0].action, 'cancel')
  assert.strictEqual(schedules.state.transferCalls[0].transfer_id, 21)
  assert.ok(schedules.$('#notice').textContent.includes('異動予定を取り消しました。'))

  const applied = await boot('/rental/transfers')
  assert.strictEqual(applied.document.title, '異動処理 | 指示書デスク')
  assert.strictEqual(applied.document.querySelector('.page-title h1').textContent, '異動処理')
  assert.strictEqual(applied.$('#transfer-list-title').textContent, '異動一覧')
  assert.ok(applied.$('#transfer-list-lead').textContent.includes('反映済みで取り消していない異動'))
  assert.ok(applied.$('#transfer-kind-tabs [data-transfer-list-kind="applied"]').classList.contains('active'))
  assert.ok(applied.document.querySelector('.rental-menu [data-tab="transfers"]').classList.contains('active'))
  assert.ok(applied.$('#transfer-list-rows').textContent.includes('ダミー花子'))
  applied.document.querySelector('[data-cancel-transfer="31"]').click()
  await settle()
  assert.ok(applied.confirmations.some((text) => text.includes('ダミー花子の異動を取り消します。よろしいですか？')))
  assert.strictEqual(applied.state.transferCalls[0].action, 'cancel')
  assert.strictEqual(applied.state.transferCalls[0].transfer_id, 31)
  assert.ok(applied.$('#notice').textContent.includes('異動を取り消しました。'))

  const fromMenu = await boot('/rental/wearers?customer_id=1')
  fromMenu.document.querySelector('.rental-menu [data-tab="transfers"]').click()
  await settle()
  assert.strictEqual(fromMenu.window.location.pathname, '/rental/transfer-schedules')
  assert.strictEqual(fromMenu.document.title, '異動処理 | 指示書デスク')
  assert.ok(fromMenu.$('#transfer-list-rows').textContent.includes('ダミー太郎'))
  assert.ok(fromMenu.$('#transfer-kind-tabs [data-transfer-list-kind="scheduled"]').classList.contains('active'))

  const switched = await boot('/rental/transfer-schedules')
  switched.$('#transfer-kind-tabs [data-transfer-list-kind="applied"]').click()
  await settle()
  assert.strictEqual(switched.window.location.pathname, '/rental/transfers')
  assert.strictEqual(switched.document.title, '異動処理 | 指示書デスク')
  assert.strictEqual(switched.$('#transfer-list-title').textContent, '異動一覧')
  assert.ok(switched.$('#transfer-list-rows').textContent.includes('ダミー花子'))
  assert.ok(!switched.$('#transfer-list-rows').textContent.includes('ダミー太郎'))
  switched.$('#transfer-kind-tabs [data-transfer-list-kind="scheduled"]').click()
  await settle()
  assert.strictEqual(switched.window.location.pathname, '/rental/transfer-schedules')
  assert.strictEqual(switched.document.title, '異動処理 | 指示書デスク')
  assert.ok(switched.$('#transfer-list-rows').textContent.includes('ダミー太郎'))

  const reloadedApplied = await boot('/rental/transfers')
  assert.strictEqual(reloadedApplied.document.title, '異動処理 | 指示書デスク')
  assert.ok(reloadedApplied.$('#transfer-kind-tabs [data-transfer-list-kind="applied"]').classList.contains('active'))

  const readonlyList = await boot('/rental/transfer-schedules', { canWrite: false })
  assert.ok(!readonlyList.document.querySelector('[data-cancel-transfer]'))
  const readonlyApplied = await boot('/rental/transfers', { canWrite: false })
  assert.ok(!readonlyApplied.document.querySelector('[data-cancel-transfer]'))

  const leaveStill = await boot('/rental/wearers?customer_id=1')
  leaveStill.document.querySelector('[data-roster-ops="7"]').click()
  await settle()
  assert.ok(leaveStill.document.querySelector('#roster-ops-menu [data-leave-wearer="7"]'))
  assert.ok(leaveStill.$('#wearer-leave-dialog'))

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
