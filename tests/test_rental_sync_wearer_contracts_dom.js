'use strict'
/**
 * 着用者一覧の利用契約再同期ボタンと確認ダイアログ（jsdom・ダミー応答のみ）。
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
const rosterPayload = {
  rows: [{
    id: 7,
    staff_code: 'S001',
    employee_code: 'E1',
    name: 'ダミー太郎',
    kana: 'ダミータロウ',
    status: '在籍',
    site_id: 'site-a',
    department: '営業部',
    notes: '',
    contracts: [{ id: 9, name: '総務レンタル', service_type: 'レンタル' }],
    unreturned_count: 0,
    items: [],
  }],
  total: 1,
  products: [],
  departments: ['営業部'],
  department_unassigned_count: 0,
  site_counts: { sites: [{ site_id: 'site-a', active: 1 }], unassigned: 0 },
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
    const method = (options && options.method) || 'GET'
    state.calls.push({ url: u, method, body: options && options.body ? JSON.parse(options.body) : null })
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
          canWrite: state.canWrite !== false,
          canImport: false,
          user: { name: 'テスト' },
        }),
      }
    }
    if (u.startsWith('/api/rental/wearer_roster')) {
      state.rosterCalls.push(u)
      return { ok: true, json: async () => rosterPayload }
    }
    if (u.startsWith('/api/rental/customers/1/sync-wearer-contracts') && method === 'POST') {
      const body = JSON.parse(options.body)
      state.syncCalls.push(body)
      if (body.dry_run) {
        return {
          ok: true,
          json: async () => (state.preview || {
            ok: true,
            dry_run: true,
            total_wearers: 3,
            changed_count: 1,
            unchanged_count: 2,
            added_links: 1,
            removed_links: 2,
            changes: [{
              wearer_id: 7,
              name: 'ダミー太郎',
              department: '営業部',
              before_contracts: ['総務レンタル', '返却済CL'],
              after_contracts: ['営業レンタル', '使用中CL'],
            }],
          }),
        }
      }
      rosterPayload.rows[0].contracts = [
        { id: 1, name: '営業レンタル', service_type: 'レンタル' },
        { id: 2, name: '使用中CL', service_type: 'CL' },
      ]
      return {
        ok: true,
        json: async () => ({
          ok: true,
          dry_run: false,
          total_wearers: 3,
          changed_count: 1,
          unchanged_count: 2,
          added_links: 1,
          removed_links: 2,
          changes: [],
        }),
      }
    }
    if (u.startsWith('/api/rental/records?')) {
      return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
    }
    return { ok: false, json: async () => ({ error: 'unexpected ' + u }) }
  }
}

async function boot(search, { canWrite = true, preview = null } = {}) {
  const state = { calls: [], rosterCalls: [], syncCalls: [], canWrite, preview }
  const dom = new JSDOM(HTML, { url: 'http://local' + search, runScripts: 'outside-only' })
  const { window } = dom
  window.HTMLDialogElement.prototype.showModal = function showModal() { this.open = true }
  window.HTMLDialogElement.prototype.close = function close() {
    this.open = false
    this.dispatchEvent(new window.Event('close'))
  }
  window.confirm = () => true
  window.fetch = makeFetch(state)
  window.history.replaceState = () => {}
  window.history.pushState = () => {}
  new window.Function(APP).call(window)
  await settle()
  return { window, document: window.document, state, $: (s) => window.document.querySelector(s) }
}

;(async () => {
  assert.ok(HTML_RAW.includes('id="wearer-contract-sync"'))
  assert.ok(HTML_RAW.includes('利用契約を再同期'))
  assert.ok(HTML_RAW.includes('id="wearer-contract-sync-dialog"'))
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20261225_issue_new_contract_products'))
  assert.ok(HTML_RAW.includes('/rental/style.css?v=20261225_issue_new_contract_products'))
  assert.ok(HTML_RAW.includes('/org-diagram-height.js?v=20261212_idcode_pick_target'))

  const uniforms = await boot('/rental/uniforms?customer_id=1')
  assert.strictEqual(uniforms.$('#wearer-contract-sync').hidden, true)

  const readonly = await boot('/rental/wearers?customer_id=1', { canWrite: false })
  assert.strictEqual(readonly.$('#wearer-contract-sync').hidden, true)

  const roster = await boot('/rental/wearers?customer_id=1')
  const { $, state } = roster
  assert.strictEqual($('#wearer-contract-sync').hidden, false)
  assert.strictEqual($('#wearer-roster-excel').hidden, false)
  const beforeRoster = state.rosterCalls.length
  $('#wearer-contract-sync').click()
  await settle()
  assert.strictEqual(state.syncCalls.length, 1)
  assert.deepStrictEqual(state.syncCalls[0], { dry_run: true })
  assert.strictEqual($('#wearer-contract-sync-dialog').open, true)
  const summary = $('#wearer-contract-sync-summary').textContent
  assert.ok(summary.includes('対象3名中、1名の利用契約を更新します（追加1件／削除2件）'), summary)
  const changeText = $('#wearer-contract-sync-changes').textContent
  assert.ok(changeText.includes('ダミー太郎'), changeText)
  assert.ok(changeText.includes('営業部'), changeText)
  assert.ok(changeText.includes('総務レンタル'), changeText)
  assert.ok(changeText.includes('返却済CL'), changeText)
  assert.ok(changeText.includes('営業レンタル'), changeText)
  assert.ok(changeText.includes('使用中CL'), changeText)
  assert.strictEqual($('#wearer-contract-sync-run').hidden, false)
  assert.strictEqual($('#wearer-contract-sync-run').disabled, false)
  $('#wearer-contract-sync-run').click()
  await settle()
  assert.strictEqual(state.syncCalls.length, 2)
  assert.deepStrictEqual(state.syncCalls[1], { dry_run: false })
  assert.strictEqual($('#wearer-contract-sync-dialog').open, false)
  assert.ok(state.rosterCalls.length > beforeRoster)
  assert.ok($('#notice').textContent.includes('利用契約を再同期しました'), $('#notice').textContent)
  const lines = [...roster.document.querySelectorAll('[data-roster-wearer="7"] .roster-contract-line')].map((el) => el.textContent)
  assert.deepStrictEqual(lines, ['営業レンタル（レンタル）', '使用中CL（CL）'])

  const empty = await boot('/rental/wearers?customer_id=1', {
    preview: {
      ok: true,
      dry_run: true,
      total_wearers: 2,
      changed_count: 0,
      unchanged_count: 2,
      added_links: 0,
      removed_links: 0,
      changes: [],
    },
  })
  empty.$('#wearer-contract-sync').click()
  await settle()
  assert.strictEqual(empty.$('#wearer-contract-sync-dialog').open, true)
  assert.strictEqual(empty.$('#wearer-contract-sync-summary').textContent, '変更が必要な着用者はいません。')
  assert.ok(empty.$('#wearer-contract-sync-run').hidden || empty.$('#wearer-contract-sync-run').disabled)

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
