'use strict'
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')

const dom = new JSDOM('<body></body>', { url: 'http://localhost/', runScripts: 'dangerously' })
const w = dom.window
const exported = []
const restored = []
const confirms = []
let answer = true
let category = ''
let extra = {}
Object.assign(w, {
  currentUser: { id: 1, role: 'owner' },
  esc: (s) => String(s),
  fileToBase64: async () => 'dummy',
  confirm: (m) => { confirms.push(m); return answer },
  fetch: async (url) => {
    exported.push(new URL(url, 'http://localhost').searchParams.get('category'))
    return { ok: true, blob: async () => ({}), headers: { get: () => '' } }
  },
  api: async (url, body) => {
    if (url.endsWith('split-inspect')) return { category, ...extra }
    restored.push(body.category)
    return { label: body.category, safetyBackup: [] }
  },
})
w.URL.createObjectURL = () => 'blob:x'
w.URL.revokeObjectURL = () => {}
w.HTMLAnchorElement.prototype.click = () => {}
w.HTMLDialogElement.prototype.showModal = function () { this.open = true }
const script = w.document.createElement('script')
script.textContent = fs.readFileSync(path.join(__dirname, '..', 'repair.js'), 'utf8')
w.document.body.appendChild(script)

const ALL = ['desk', 'customer', 'stock', 'mark', 'users', 'uniform', 'cleaning', 'customer_site']
const NOTE = 'ユニフォーム管理とクリーニング仕分けは同じPCのものをセットで復元してください。'

async function main() {
  w.openSplitBackup()
  const box = w.document.getElementById('repairdesk')
  box.open = true
  assert.deepStrictEqual([...box.querySelectorAll('[data-split-export]')].map((b) => b.dataset.splitExport), ALL)
  assert.deepStrictEqual([...box.querySelectorAll('[data-split-restore]')].map((b) => b.dataset.splitRestore), ALL)
  const all = box.querySelector('#split-all')
  assert.strictEqual(all.textContent, 'すべてダウンロード')
  await all.onclick()
  assert.deepStrictEqual(exported, ALL)

  for (const key of ['uniform', 'cleaning']) {
    category = key
    confirms.length = 0
    answer = false
    await w.restoreSplitBackup(key, { name: 'a.zip' })
    assert.ok(confirms[0].startsWith(NOTE))
    assert.ok(confirms[0].includes('在庫管理') && confirms[0].includes('指示書デスク'))
    assert.ok(!restored.includes(key))
    answer = true
    await w.restoreSplitBackup(key, { name: 'a.zip' })
    assert.strictEqual(restored.at(-1), key)
  }
  category = 'desk'
  confirms.length = 0
  await w.restoreSplitBackup('desk', { name: 'a.zip' })
  assert.ok(!confirms.some((m) => m.includes(NOTE)))
  category = 'cleaning'
  await assert.rejects(w.restoreSplitBackup('uniform', { name: 'a.zip' }))
  const row = box.querySelector('[data-split-export="customer_site"]').closest('tr')
  assert.strictEqual(row.querySelector('th').textContent, '顧客・拠点（ユニフォーム・仕分け用）')
  assert.strictEqual(row.querySelector('.split-steps').textContent, '推奨手順：顧客・拠点 → ユニフォーム管理 → クリーニング仕分け')
  category = 'customer_site'
  extra = { handoff: { customer: { add: 2, match: 1 }, product: { add: 3, match: 0 }, site: { add: 4, match: 5 }, department: { add: 6, match: 7 } } }
  confirms.length = 0
  answer = false
  await w.restoreSplitBackup('customer_site', { name: 'a.zip' })
  assert.ok(confirms[0].includes('顧客：追加 2件 ／ 既存と一致 1件') && confirms[0].includes('部署：追加 6件 ／ 既存と一致 7件'))
  assert.ok(!restored.includes('customer_site'))
  answer = true
  await w.restoreSplitBackup('customer_site', { name: 'a.zip' })
  assert.strictEqual(restored.at(-1), 'customer_site')
  category = 'uniform'
  answer = true
  extra = { remap: { hasMap: false, missing: { customer: 2, product: 1, site: 3 } } }
  confirms.length = 0
  await w.restoreSplitBackup('uniform', { name: 'a.zip' })
  assert.ok(confirms[1].includes('ID対応表がありません') && confirms[1].includes('顧客 2件 ／ 商品 1件 ／ 拠点 3件'))
  extra = { remap: { hasMap: true, missing: { customer: 1, product: 0, site: 0 } } }
  confirms.length = 0
  await w.restoreSplitBackup('uniform', { name: 'a.zip' })
  assert.ok(confirms[1].includes('付け替え先が見つからないID：顧客 1件'))
  console.log('ok')
  w.close()
}
main().catch((e) => { console.error(e); process.exit(1) })
