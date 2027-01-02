'use strict'
/**
 * 異動一覧の異動処理ブロック（jsdom・ダミー応答のみ）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const APP = fs.readFileSync(path.join(ROOT, 'rental_management/app.js'), 'utf8')
const HTML_RAW = fs.readFileSync(path.join(ROOT, 'rental_management/index.html'), 'utf8')
const HTML = HTML_RAW.replace(/<script[\s\S]*?<\/script>/g, '')

const customers = [
  { id: 1, name: 'ダミー顧客甲', kana: 'ダミーコウ' },
]
const sites = [
  { id: 'site-a', customer_id: 1, name: '本店' },
  { id: 'site-b', customer_id: 1, name: '札幌店' },
]

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms))
}

async function settle() {
  for (let i = 0; i < 20; i++) {
    await sleep(10)
    await new Promise((r) => setImmediate(r))
  }
}

function dummyWearers() {
  return [
    {
      id: 7, name: 'ダミー太郎', employee_code: 'E1', site_id: 'site-a', site_name: '本店',
      department: '営業部', status: '在籍', version: 3,
      contracts: [{ id: 1, name: '夏契約' }], contract_ids: [1],
    },
    {
      id: 8, name: 'ダミー次郎', employee_code: 'E2', site_id: 'site-a', site_name: '本店',
      department: '営業部', status: '在籍', version: 2,
      contracts: [{ id: 1, name: '夏契約' }], contract_ids: [1],
    },
    {
      id: 9, name: 'ダミー三郎', employee_code: 'E3', site_id: 'site-b', site_name: '札幌店',
      department: '総務部', status: '在籍', version: 1,
      contracts: [{ id: 1, name: '夏契約' }], contract_ids: [1],
    },
    {
      id: 10, name: 'ダミー未設定', employee_code: 'E4', site_id: '', site_name: '',
      department: '', status: '在籍', version: 1,
      contracts: [], contract_ids: [],
    },
  ]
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
          products: [],
          handles: [],
          sites,
          presets: [],
          common_contracts: [],
          sharedContracts: true,
          canWrite: true,
          canImport: false,
          user: { name: 'テスト' },
        }),
      }
    }
    if (u.startsWith('/api/rental/wearer_transfers')) {
      return { ok: true, json: async () => ({ rows: [], total: 0, kind: 'applied' }) }
    }
    if (u.startsWith('/api/rental/wearer_transfer_process') && !(options && options.body)) {
      return {
        ok: true,
        json: async () => ({
          customer_id: 1,
          wearers: dummyWearers(),
          sites: [
            { id: 'site-a', name: '本店', provisional: false },
            { id: 'site-b', name: '札幌店', provisional: false },
          ],
          departments: [
            { id: '営業部', name: '営業部', provisional: false },
            { id: '総務部', name: '総務部', provisional: false },
          ],
          contracts: [
            { id: 1, name: '夏契約', active: 1 },
            { id: 2, name: '冬契約', active: 1 },
          ],
          plan: state.plan,
          can_write: true,
        }),
      }
    }
    if (u.startsWith('/api/rental/wearer_transfer_plan')) {
      const body = options && options.body ? JSON.parse(options.body) : {}
      state.planCalls.push(body)
      if (body.action === 'cancel') {
        state.plan = null
        return { ok: true, json: async () => ({ ok: true, plan: null }) }
      }
      if (options && options.body) {
        state.plan = { customer_id: 1, rows: body.rows || [] }
        return { ok: true, json: async () => ({ ok: true, plan: state.plan }) }
      }
      return { ok: true, json: async () => ({ ok: true, plan: state.plan }) }
    }
    if (u.startsWith('/api/rental/wearer_transfer_process') && options && options.body) {
      const body = JSON.parse(options.body)
      state.processCalls.push(body)
      return { ok: true, json: async () => ({ ok: true, count: body.items.length, results: [] }) }
    }
    if (u.startsWith('/api/rental/records?')) {
      return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
    }
    return { ok: false, json: async () => ({ error: 'unexpected ' + u }) }
  }
}

async function boot(search, extras) {
  const state = { calls: [], planCalls: [], processCalls: [], plan: extras && extras.plan ? extras.plan : null }
  const dom = new JSDOM(HTML, { url: 'http://local' + search, runScripts: 'outside-only' })
  const { window } = dom
  window.HTMLDialogElement.prototype.showModal = function showModal() { this.open = true }
  window.HTMLDialogElement.prototype.close = function close() {
    this.open = false
    this.dispatchEvent(new window.Event('close'))
  }
  window.confirm = () => true
  window.alert = () => {}
  window.fetch = makeFetch(state)
  new window.Function(APP).call(window)
  await settle()
  return { window, document: window.document, state, $: (s) => window.document.querySelector(s) }
}

function pickButton(document, kind, index) {
  return document.querySelector('[data-transfer-process-pick="' + kind + '"][data-index="' + index + '"]')
}

function pop(document, kind, index) {
  return document.querySelector('[data-transfer-process-pop="' + kind + '"][data-index="' + index + '"]')
}

function optionIds(document, kind, index) {
  return [...document.querySelectorAll(
    '[data-transfer-process-pop="' + kind + '"][data-index="' + index + '"] [data-transfer-process-option]'
  )].map((el) => el.getAttribute('data-transfer-process-option'))
}

function optionNames(document, kind, index) {
  return [...document.querySelectorAll(
    '[data-transfer-process-pop="' + kind + '"][data-index="' + index + '"] [data-transfer-process-option]'
  )].map((el) => el.textContent)
}

function openPick(document, kind, index) {
  pickButton(document, kind, index).click()
}

function pick(document, kind, index, optionId) {
  openPick(document, kind, index)
  const option = document.querySelector(
    '[data-transfer-process-pop="' + kind + '"][data-index="' + index + '"] [data-transfer-process-option="' + optionId + '"]'
  )
  option.click()
}

function pressEscape(page) {
  page.document.dispatchEvent(new page.window.KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
}

;(async () => {
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20270102_barcode_issue_merge2'))
  assert.ok(HTML_RAW.includes('/rental/style.css?v=20270102_barcode_issue_merge2'))
  assert.ok(HTML_RAW.includes('id="transfer-process"'))
  assert.ok(HTML_RAW.includes('異動処理'))
  const processAt = HTML_RAW.indexOf('id="transfer-process"')
  const barcodeAt = HTML_RAW.indexOf('id="barcode-transfer-panel"')
  const tabsAt = HTML_RAW.indexOf('id="transfer-kind-tabs"')
  const listAt = HTML_RAW.indexOf('id="transfer-list-rows"')
  assert.ok(processAt >= 0 && barcodeAt > processAt && tabsAt > barcodeAt && listAt > tabsAt)

  const noCustomer = await boot('/rental/transfers')
  assert.strictEqual(noCustomer.$('#transfer-process').hidden, false)
  assert.strictEqual(noCustomer.$('#transfer-process-need-customer').hidden, false)
  assert.ok(noCustomer.$('#transfer-process-need-customer').textContent.includes('顧客を選ぶと異動できます。'))

  const page = await boot('/rental/transfers?customer_id=1')
  assert.strictEqual(page.$('#transfer-process').hidden, false)
  assert.ok(page.$('#transfer-process-rows [data-transfer-process-row="0"]'))
  const firstPicks = [...page.$('[data-transfer-process-row="0"]').querySelectorAll('[data-transfer-process-pick]')]
    .map((el) => el.getAttribute('data-transfer-process-pick'))
  assert.deepStrictEqual(firstPicks, ['from_site', 'from_department', 'wearer', 'site', 'department'])
  assert.ok(pickButton(page.document, 'from_site', 0).textContent.includes('すべて'))
  assert.ok(pickButton(page.document, 'from_department', 0).textContent.includes('すべて'))

  openPick(page.document, 'wearer', 0)
  assert.strictEqual(pop(page.document, 'wearer', 0).hidden, false)
  const wearerSearch = pop(page.document, 'wearer', 0).querySelector('[data-transfer-process-search]')
  wearerSearch.click()
  wearerSearch.value = '太郎'
  wearerSearch.dispatchEvent(new page.window.Event('input', { bubbles: true }))
  assert.strictEqual(pop(page.document, 'wearer', 0).hidden, false)
  pop(page.document, 'wearer', 0).querySelector('[data-transfer-process-options]').click()
  assert.strictEqual(pop(page.document, 'wearer', 0).hidden, false)
  page.$('#transfer-list-title').click()
  assert.strictEqual(pop(page.document, 'wearer', 0).hidden, true)

  openPick(page.document, 'site', 0)
  assert.strictEqual(pop(page.document, 'site', 0).hidden, false)
  pressEscape(page)
  assert.strictEqual(pop(page.document, 'site', 0).hidden, true)

  page.$('#transfer-process-add').click()
  await settle()
  assert.ok(page.$('#transfer-process-rows [data-transfer-process-row="1"]'))
  openPick(page.document, 'wearer', 0)
  assert.strictEqual(pop(page.document, 'wearer', 0).hidden, false)
  openPick(page.document, 'from_site', 1)
  assert.strictEqual(pop(page.document, 'wearer', 0).hidden, true)
  assert.strictEqual(pop(page.document, 'from_site', 1).hidden, false)
  openPick(page.document, 'department', 1)
  assert.strictEqual(pop(page.document, 'from_site', 1).hidden, true)
  assert.strictEqual(pop(page.document, 'department', 1).hidden, false)
  pickButton(page.document, 'department', 1).click()
  assert.strictEqual(pop(page.document, 'department', 1).hidden, true)

  openPick(page.document, 'from_site', 0)
  assert.deepStrictEqual(optionIds(page.document, 'from_site', 0), ['__all__', 'site-a', 'site-b', '__no_site__'])
  assert.ok(!optionNames(page.document, 'from_site', 0).some((name) => name.includes('仮登録')))
  pick(page.document, 'from_site', 0, 'site-b')
  assert.ok(pickButton(page.document, 'from_site', 0).textContent.includes('札幌店'))
  openPick(page.document, 'from_department', 0)
  assert.deepStrictEqual(optionIds(page.document, 'from_department', 0), ['__all__', '総務部'])
  pick(page.document, 'from_department', 0, '総務部')
  openPick(page.document, 'wearer', 0)
  assert.deepStrictEqual(optionIds(page.document, 'wearer', 0), ['9'])
  pickButton(page.document, 'wearer', 0).click()

  pick(page.document, 'from_site', 0, '__no_site__')
  openPick(page.document, 'from_department', 0)
  assert.deepStrictEqual(optionIds(page.document, 'from_department', 0), ['__all__', '__no_department__'])
  pick(page.document, 'from_department', 0, '__no_department__')
  openPick(page.document, 'wearer', 0)
  assert.deepStrictEqual(optionIds(page.document, 'wearer', 0), ['10'])
  pickButton(page.document, 'wearer', 0).click()

  pick(page.document, 'from_site', 0, '__all__')
  pick(page.document, 'from_department', 0, '__all__')
  pick(page.document, 'wearer', 0, '7')
  assert.ok(pickButton(page.document, 'from_site', 0).textContent.includes('本店'))
  assert.ok(pickButton(page.document, 'from_department', 0).textContent.includes('営業部'))
  assert.ok(pickButton(page.document, 'wearer', 0).textContent.includes('ダミー太郎'))
  pick(page.document, 'from_site', 0, 'site-b')
  assert.ok(pickButton(page.document, 'wearer', 0).textContent.includes('着用者'))
  assert.ok(!pickButton(page.document, 'wearer', 0).textContent.includes('ダミー太郎'))

  pick(page.document, 'from_site', 0, '__all__')
  pick(page.document, 'from_department', 0, '__all__')
  pick(page.document, 'wearer', 0, '7')
  pick(page.document, 'site', 0, 'site-b')
  pick(page.document, 'department', 0, '総務部')
  pick(page.document, 'wearer', 1, '8')
  pick(page.document, 'site', 1, 'site-b')
  pick(page.document, 'department', 1, '総務部')
  page.$('#transfer-process-decide').click()
  await settle()
  assert.strictEqual(page.$('#transfer-process-contract-dialog').open, true)
  page.$('#transfer-process-contract-yes').click()
  await settle()
  page.$('#transfer-process-contract-yes').click()
  await settle()
  assert.strictEqual(page.$('#transfer-process-confirm-dialog').open, true)
  const confirmText = page.$('#transfer-process-confirm-rows').textContent
  assert.ok(confirmText.includes('ダミー太郎'))
  assert.ok(confirmText.includes('ダミー次郎'))
  assert.ok(confirmText.includes('札幌店'))
  page.$('#transfer-process-confirm-run').click()
  await settle()
  assert.strictEqual(page.state.processCalls.length, 1)
  assert.strictEqual(page.state.processCalls[0].items.length, 2)
  assert.strictEqual(page.state.processCalls[0].items[0].contract_mode, 'carry')
  assert.ok(!Object.prototype.hasOwnProperty.call(page.state.processCalls[0].items[0], 'from_site_id'))

  const again = await boot('/rental/transfers?customer_id=1')
  pick(again.document, 'wearer', 0, '7')
  pick(again.document, 'site', 0, 'site-b')
  pick(again.document, 'department', 0, '総務部')
  again.$('#transfer-process-decide').click()
  await settle()
  again.$('#transfer-process-contract-no').click()
  await settle()
  again.$('#transfer-process-contract-new').click()
  await settle()
  assert.ok(again.state.planCalls.length >= 1)
  assert.strictEqual(again.state.planCalls[0].rows[0].wearer_id, 7)
  assert.ok(!Object.prototype.hasOwnProperty.call(again.state.planCalls[0].rows[0], 'from_site_id'))
  assert.ok(!Object.prototype.hasOwnProperty.call(again.state.planCalls[0].rows[0], 'from_department'))

  const loaded = await boot('/rental/transfers?customer_id=1', {
    plan: {
      customer_id: 1,
      rows: [{
        wearer_id: 9, wearer_name: 'ダミー三郎', to_site_id: 'site-a',
        to_site_name: '本店', to_department: '営業部',
      }],
    },
  })
  assert.ok(pickButton(loaded.document, 'wearer', 0).textContent.includes('ダミー三郎'))
  assert.ok(pickButton(loaded.document, 'from_site', 0).textContent.includes('札幌店'))
  assert.ok(pickButton(loaded.document, 'from_department', 0).textContent.includes('総務部'))

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
