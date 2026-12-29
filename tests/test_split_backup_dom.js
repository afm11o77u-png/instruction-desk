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
    if (url.endsWith('split-inspect')) return { category }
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

const ALL = ['desk', 'customer', 'stock', 'mark', 'users', 'uniform', 'cleaning']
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
  console.log('ok')
  w.close()
}
main().catch((e) => { console.error(e); process.exit(1) })
