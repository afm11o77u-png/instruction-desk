'use strict'
/**
 * 着用者編集の契約候補（jsdom・ダミー応答のみ）。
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
const contracts = [
  { id: 11, customer_id: 1, name: '営業レンタル', service_type: 'レンタル', source_ref: '1:company:k-sales', active: 1 },
  { id: 12, customer_id: 1, name: '総務レンタル', service_type: 'レンタル', source_ref: '1:company:k-office', active: 1 },
  { id: 13, customer_id: 1, name: '拠点コピー', service_type: 'レンタル', source_ref: 'scope:site-a:1:dep-sales:k-sales', active: 1 },
]
const wearers = [
  {
    id: 7, customer_id: 1, name: 'ダミー太郎', employee_code: 'E1', staff_code: 'S1', kana: '',
    department: '営業部', status: '在籍', site_id: 'site-a', notes: '',
    contracts: [{ id: 11, name: '営業レンタル', service_type: 'レンタル' }],
    contract_ids: [11], version: 1,
  },
  {
    id: 8, customer_id: 1, name: 'ダミー次郎', employee_code: 'E2', staff_code: '', kana: '',
    department: '', status: '在籍', site_id: 'site-a', notes: '',
    contracts: [{ id: 12, name: '総務レンタル', service_type: 'レンタル' }],
    contract_ids: [12], version: 1,
  },
]
const libraries = [{
  customer_id: 1,
  draft: {
    company_contracts: [
      { id: 'k-sales', name: '営業レンタル' },
      { id: 'k-office', name: '総務レンタル' },
    ],
    departments: [
      { id: 'dep-sales', name: '営業部', contract_ids: ['k-sales'], contracts: [] },
      { id: 'dep-office', name: '総務部', contract_ids: ['k-office'], contracts: [] },
    ],
  },
}]

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms))
}

async function settle() {
  for (let i = 0; i < 20; i++) {
    await sleep(10)
    await new Promise((r) => setImmediate(r))
  }
}

function makeFetch() {
  return async (url) => {
    const u = typeof url === 'string' ? url : String(url)
    if (u.startsWith('/api/rental/catalog')) {
      return {
        ok: true,
        json: async () => ({
          customers, products: [], handles: [], sites, presets: [],
          common_contracts: contracts.map((k) => ({
            ref: k.source_ref, customer_id: 1, contract_key: k.source_ref.split(':').slice(2).join(':'),
            contract: { id: k.source_ref, name: k.name, active: true },
          })),
          departmentLibraries: libraries,
          sharedContracts: true, canWrite: true, canImport: false, user: { name: 'テスト' },
        }),
      }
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
            rows: wearers, total: wearers.length, page: 1, pageSize: 50,
            site_counts: { sites: [{ site_id: 'site-a', active: 2 }], unassigned: 0 },
          }),
        }
      }
      if (entity === 'contracts') {
        const rows = id ? contracts.filter((k) => String(k.id) === String(id)) : contracts
        return { ok: true, json: async () => ({ rows, total: rows.length, page: 1, pageSize: 50 }) }
      }
      if (entity === 'loans' || entity === 'units') {
        return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
      }
      return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
    }
    return { ok: false, json: async () => ({ error: 'unexpected ' + u }) }
  }
}

async function boot() {
  const dom = new JSDOM(HTML, { url: 'http://local/rental/uniforms?customer_id=1', runScripts: 'outside-only' })
  const { window } = dom
  window.HTMLDialogElement.prototype.showModal = function showModal() { this.open = true }
  window.HTMLDialogElement.prototype.close = function close() {
    this.open = false
    this.dispatchEvent(new window.Event('close'))
  }
  window.confirm = () => true
  window.fetch = makeFetch()
  window.history.replaceState = () => {}
  window.history.pushState = () => {}
  new window.Function(APP).call(window)
  await settle()
  return { window, document: window.document, $: (s) => window.document.querySelector(s) }
}

function optionNames(document) {
  return [...document.querySelectorAll('#wearer-contract-options .contract-check')].map((el) => el.textContent.trim())
}

;(async () => {
  const ctx = await boot()
  const { $, document } = ctx

  document.querySelector('[data-select-wearer="7"]').click()
  await settle()
  document.querySelector('#uniforms-wearer-actions [data-edit-wearer="7"]').click()
  await settle()
  assert.ok($('#wearer-contract-btn'), '契約選択ボタンがある')
  assert.strictEqual($('#wearer-contract-pop').hidden, true)
  $('#wearer-contract-btn').click()
  await settle()
  assert.strictEqual($('#wearer-contract-pop').hidden, false)
  const salesNames = optionNames(document)
  assert.ok(salesNames.some((name) => name.includes('営業レンタル')), salesNames.join(','))
  assert.ok(!salesNames.some((name) => name.includes('総務レンタル')), salesNames.join(','))
  assert.ok(!salesNames.some((name) => name.includes('拠点コピー')), salesNames.join(','))
  $('#editor-close').click()
  await settle()

  document.querySelector('[data-select-wearer="8"]').click()
  await settle()
  document.querySelector('#uniforms-wearer-actions [data-edit-wearer="8"]').click()
  await settle()
  $('#wearer-contract-btn').click()
  await settle()
  const unsetNames = optionNames(document)
  assert.ok(unsetNames.some((name) => name.includes('営業レンタル')), unsetNames.join(','))
  assert.ok(unsetNames.some((name) => name.includes('総務レンタル')), unsetNames.join(','))
  assert.ok(!unsetNames.some((name) => name.includes('拠点コピー')), unsetNames.join(','))
  const selected = [...document.querySelectorAll('#wearer-contracts input[name=contract_ids]:checked')].map((el) => el.value)
  assert.ok(selected.includes('12'), selected.join(','))

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
