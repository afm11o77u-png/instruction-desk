'use strict'
/**
 * 着用者の新規登録で、部署の有効契約を最初からチェックする（jsdom・ダミー応答のみ）。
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
const sites = [
  { id: 'site-a', customer_id: 1, name: '本店' },
  { id: 'site-b', customer_id: 1, name: '札幌店' },
]
const contracts = [
  { id: 11, customer_id: 1, name: '営業レンタル', service_type: 'レンタル', source_ref: '1:company:k-sales', active: 1 },
  { id: 12, customer_id: 1, name: '営業リース', service_type: 'リース', source_ref: '1:company:k-lease', active: 1 },
  { id: 13, customer_id: 1, name: '総務レンタル', service_type: 'レンタル', source_ref: '1:company:k-office', active: 1 },
]
const wearers = [{
  id: 7, customer_id: 1, name: 'ダミー太郎', employee_code: 'E1', staff_code: '', kana: '',
  department: '営業部', status: '在籍', site_id: 'site-a', notes: '',
  contracts: [{ id: 13, name: '総務レンタル', service_type: 'レンタル' }],
  contract_ids: [13], version: 1,
}]
const libraries = [{
  customer_id: 1,
  draft: {
    company_contracts: [
      { id: 'k-sales', name: '営業レンタル' },
      { id: 'k-lease', name: '営業リース' },
      { id: 'k-office', name: '総務レンタル' },
    ],
    departments: [
      { id: 'dep-sales', name: '営業部', contract_ids: ['k-sales', 'k-lease'], contracts: [] },
      { id: 'dep-office', name: '総務部', contract_ids: ['k-office'], contracts: [] },
    ],
  },
}]

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms))
}

async function settle() {
  for (let i = 0; i < 24; i++) {
    await sleep(10)
    await new Promise((r) => setImmediate(r))
  }
}

function selectedIds(document) {
  return [...document.querySelectorAll('#wearer-contracts input[name=contract_ids]:checked')].map((el) => el.value).sort()
}

async function boot() {
  const saves = []
  const dom = new JSDOM(HTML, { url: 'http://local/rental/uniforms?customer_id=1', runScripts: 'outside-only' })
  const { window } = dom
  window.HTMLDialogElement.prototype.showModal = function showModal() { this.open = true }
  window.HTMLDialogElement.prototype.close = function close() { this.open = false }
  window.confirm = () => true
  window.history.replaceState = () => {}
  window.history.pushState = () => {}
  window.fetch = async (url, init) => {
    const u = String(url)
    if (u.startsWith('/api/rental/catalog')) {
      return {
        ok: true,
        json: async () => ({
          customers, products: [], handles: [], sites, presets: [],
          common_contracts: contracts.map((k) => ({
            ref: k.source_ref, customer_id: 1, contract_key: k.source_ref.split(':').slice(2).join(':'),
            contract: { id: k.source_ref, name: k.name, active: true, service_type: k.service_type },
          })),
          departmentLibraries: libraries,
          sharedContracts: true, canWrite: true, canImport: false, user: { name: 'テスト' },
        }),
      }
    }
    if (u.startsWith('/api/rental/exchanges')) return { ok: true, json: async () => ({ rows: [] }) }
    if (u.includes('/api/rental/records?')) {
      const q = new URL(u, 'http://local').searchParams
      const entity = q.get('entity')
      const id = q.get('id')
      if (entity === 'department_contracts') {
        const department = q.get('department') || ''
        const ids = department === '営業部' ? [11, 12] : department === '総務部' ? [13] : []
        return { ok: true, json: async () => ({ contract_ids: ids }) }
      }
      if (entity === 'wearers' && id) {
        const row = wearers.find((w) => String(w.id) === String(id))
        return { ok: true, json: async () => ({ rows: row ? [row] : [], total: row ? 1 : 0, page: 1, pageSize: 50 }) }
      }
      if (entity === 'wearers') {
        return { ok: true, json: async () => ({ rows: wearers, total: 1, page: 1, pageSize: 50, site_counts: { sites: [{ site_id: 'site-a', active: 1 }], unassigned: 0 } }) }
      }
      if (entity === 'contracts') {
        return { ok: true, json: async () => ({ rows: contracts, total: contracts.length, page: 1, pageSize: 50 }) }
      }
      return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
    }
    if (u === '/api/rental/save') {
      saves.push(JSON.parse(init.body))
      return { ok: true, json: async () => ({ ok: true, id: 99 }) }
    }
    return { ok: true, json: async () => ({ rows: [], total: 0 }) }
  }
  new window.Function(APP).call(window)
  await settle()
  return { window, document: window.document, saves, $: (s) => window.document.querySelector(s) }
}

;(async () => {
  const created = await boot()
  created.$('#create').click()
  await settle()
  created.$('#wearer-contract-btn').click()
  await settle()
  created.document.querySelector('#wearer-contract-options input[name=contract_ids][value="13"]').click()
  await settle()
  created.$('[name=department]').value = '営業部'
  created.$('[name=department]').dispatchEvent(new created.window.Event('input', { bubbles: true }))
  await settle()
  assert.deepStrictEqual(selectedIds(created.document), ['11', '12', '13'])

  created.$('#wearer-contract-btn').click()
  await settle()
  created.document.querySelector('#wearer-contract-options input[name=contract_ids][value="12"]').click()
  await settle()
  assert.deepStrictEqual(selectedIds(created.document), ['11', '13'])

  created.$('[name=department]').dispatchEvent(new created.window.Event('input', { bubbles: true }))
  await settle()
  assert.deepStrictEqual(selectedIds(created.document), ['11', '13'], '同じ部署の選び直しでは手で外した契約を戻さない')
  created.$('[name=site_id]').value = 'site-b'
  created.$('[name=site_id]').dispatchEvent(new created.window.Event('change', { bubbles: true }))
  await settle()
  assert.deepStrictEqual(selectedIds(created.document), ['11', '13'], '同じ部署のまま拠点を変えても手で外した契約を戻さない')

  created.$('[name=department]').value = '総務部'
  created.$('[name=department]').dispatchEvent(new created.window.Event('input', { bubbles: true }))
  await settle()
  assert.deepStrictEqual(selectedIds(created.document), ['13'])

  created.$('[name=name]').value = 'ダミー花子'
  created.$('#edit-form').dispatchEvent(new created.window.Event('submit', { bubbles: true, cancelable: true }))
  await settle()
  assert.strictEqual(created.saves.length, 1)
  assert.deepStrictEqual(created.saves[0].contract_ids.map(String).sort(), ['13'])

  const edited = await boot()
  edited.document.querySelector('[data-select-wearer="7"]').click()
  await settle()
  edited.document.querySelector('#uniforms-wearer-actions [data-edit-wearer="7"]').click()
  await settle()
  edited.$('#edit-form').dispatchEvent(new edited.window.Event('submit', { bubbles: true, cancelable: true }))
  await settle()
  assert.deepStrictEqual(edited.saves[0].contract_ids, [13])

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
