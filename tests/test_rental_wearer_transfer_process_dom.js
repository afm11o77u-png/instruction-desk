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
          wearers: [
            {
              id: 7, name: 'ダミー太郎', employee_code: 'E1', site_id: 'site-a',
              department: '営業部', status: '在籍', version: 3,
              contracts: [{ id: 1, name: '夏契約' }], contract_ids: [1],
            },
            {
              id: 8, name: 'ダミー次郎', employee_code: 'E2', site_id: 'site-a',
              department: '営業部', status: '在籍', version: 2,
              contracts: [{ id: 1, name: '夏契約' }], contract_ids: [1],
            },
          ],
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

async function boot(search) {
  const state = { calls: [], planCalls: [], processCalls: [], plan: null }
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

function pick(document, kind, index, optionId) {
  document.querySelector('[data-transfer-process-pick="' + kind + '"][data-index="' + index + '"]').click()
  const option = document.querySelector(
    '[data-transfer-process-pop="' + kind + '"][data-index="' + index + '"] [data-transfer-process-option="' + optionId + '"]'
  )
  option.click()
}

;(async () => {
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20261231_import_contract_changes'))
  assert.ok(HTML_RAW.includes('/rental/style.css?v=20261231_import_contract_changes'))
  assert.ok(HTML_RAW.includes('id="transfer-process"'))
  assert.ok(HTML_RAW.includes('異動処理'))
  const processAt = HTML_RAW.indexOf('id="transfer-process"')
  const listAt = HTML_RAW.indexOf('id="transfer-list-rows"')
  assert.ok(listAt >= 0 && processAt > listAt)

  const page = await boot('/rental/transfers?customer_id=1')
  assert.strictEqual(page.$('#transfer-process').hidden, false)
  assert.ok(page.$('#transfer-process-rows [data-transfer-process-row="0"]'))
  page.$('#transfer-process-add').click()
  await settle()
  assert.ok(page.$('#transfer-process-rows [data-transfer-process-row="1"]'))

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

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
