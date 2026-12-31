'use strict'
/**
 * 既存着用者の編集では拠点・部署・利用契約を表示のみにする（jsdom・ダミー応答のみ）。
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
const contracts = [{ id: 1, customer_id: 1, name: '夏契約', service_type: 'レンタル', active: 1 }]
const wearer = {
  id: 7, customer_id: 1, employee_code: 'E1', staff_code: 'S001', name: 'ダミー太郎', kana: 'ダミータロウ',
  site_id: 'site-a', department: '営業部', status: '在籍', notes: '', size_notes: '',
  contracts: [{ id: 1, name: '夏契約', service_type: 'レンタル' }], contract_ids: [1], version: 3,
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

async function boot() {
  const saves = []
  const dom = new JSDOM(HTML, { url: 'http://local/rental/uniforms?customer_id=1', runScripts: 'outside-only' })
  const { window } = dom
  window.HTMLDialogElement.prototype.showModal = function showModal() { this.open = true }
  window.HTMLDialogElement.prototype.close = function close() {
    this.open = false
    this.dispatchEvent(new window.Event('close'))
  }
  window.confirm = () => true
  window.fetch = async (url, init) => {
    const u = typeof url === 'string' ? url : String(url)
    if (u.startsWith('/api/rental/catalog')) {
      return {
        ok: true,
        json: async () => ({
          customers, products: [], handles: [], sites, presets: [],
          common_contracts: [], sharedContracts: true, canWrite: true, canImport: false,
          user: { name: 'テスト' },
        }),
      }
    }
    if (u.includes('/api/rental/records?')) {
      const q = new URL(u, 'http://local').searchParams
      const entity = q.get('entity')
      const id = q.get('id')
      if (entity === 'wearers' && id) {
        return { ok: true, json: async () => ({ rows: [wearer], total: 1, page: 1, pageSize: 50 }) }
      }
      if (entity === 'wearers') {
        return {
          ok: true,
          json: async () => ({
            rows: [wearer], total: 1, page: 1, pageSize: 50,
            site_counts: { sites: [{ site_id: 'site-a', active: 1 }], unassigned: 0 },
          }),
        }
      }
      if (entity === 'contracts') {
        return { ok: true, json: async () => ({ rows: contracts, total: 1, page: 1, pageSize: 50 }) }
      }
      return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
    }
    if (u === '/api/rental/save') {
      saves.push(JSON.parse(init.body))
      return { ok: true, json: async () => ({ ok: true, id: 7 }) }
    }
    return { ok: false, json: async () => ({ error: 'unexpected ' + u }) }
  }
  window.history.replaceState = () => {}
  window.history.pushState = () => {}
  new window.Function(APP).call(window)
  await settle()
  return { window, document: window.document, saves, $: (s) => window.document.querySelector(s) }
}

;(async () => {
  const created = await boot()
  created.$('#create').click()
  await settle()
  assert.strictEqual(created.$('[name=site_id]').tagName, 'SELECT')
  assert.strictEqual(created.$('[name=department]').tagName, 'INPUT')
  assert.ok(created.$('#wearer-contract-btn'), '新規登録では契約を選べる')
  created.$('#editor-close').click()
  await settle()

  const edited = await boot()
  edited.document.querySelector('[data-select-wearer="7"]').click()
  await settle()
  edited.document.querySelector('#uniforms-wearer-actions [data-edit-wearer="7"]').click()
  await settle()
  assert.strictEqual(edited.$('#editor-title').textContent, '着用者を編集')
  assert.ok(edited.$('#editor').textContent.includes('変更は異動から'))
  assert.strictEqual(edited.$('[name=site_id]').type, 'hidden')
  assert.strictEqual(edited.$('[name=department]').type, 'hidden')
  assert.ok(!edited.$('#wearer-contract-btn'))
  assert.ok(edited.$('#editor').textContent.includes('本店'))
  assert.ok(edited.$('#editor').textContent.includes('営業部'))
  assert.ok(edited.$('#editor').textContent.includes('夏契約'))
  edited.$('#edit-form').dispatchEvent(new edited.window.Event('submit', { bubbles: true, cancelable: true }))
  await settle()
  assert.strictEqual(edited.saves.length, 1)
  assert.strictEqual(edited.saves[0].site_id, 'site-a')
  assert.strictEqual(edited.saves[0].department, '営業部')
  assert.deepStrictEqual(edited.saves[0].contract_ids, [1])

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
