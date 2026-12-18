'use strict'
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const {JSDOM} = require('jsdom')

const htmlPath = path.join(__dirname, '..', 'index.html')
const page = fs.readFileSync(htmlPath, 'utf8')
assert.ok(page.includes('picking-sort.js?v=20261218_sort_fallback'))
assert.ok(!page.includes('20261217_sort_missing'))
assert.ok(!page.includes('管理者用'))

const html = `<!doctype html><body>
<dialog id="picking-sort-modal">
  <p id="picking-sort-count"></p>
  <ul id="picking-sort-files"></ul>
  <input id="picking-sort-ishikari-name">
  <input id="picking-sort-report-name">
  <input id="picking-sort-processed-date">
  <button id="picking-sort-exec"></button>
  <button id="picking-sort-label-only"></button>
  <button id="picking-sort-cancel"></button>
  <span id="picking-sort-label-count"></span>
  <div id="picking-sort-result"></div>
</dialog>
<button id="nav-picking-sort"></button>
</body>`

const dom = new JSDOM(html, {runScripts: 'outside-only', url: 'http://127.0.0.1/'})
const {window} = dom
window.setInterval = () => 0
if (!window.HTMLDialogElement.prototype.showModal) {
  window.HTMLDialogElement.prototype.showModal = function () { this.setAttribute('open', '') }
  window.HTMLDialogElement.prototype.close = function () { this.removeAttribute('open') }
}
const calls = []
window.currentUser = {role: 'floor3', manage: 1}
window.api = async (url, body) => {
  calls.push({url, body})
  if (url === '/api/picking-sort/execute') {
    return {
      success: true,
      message: '指示書の仕分けと保存が完了しました。',
      skipped_count: 1,
      remaining_count: 1,
      updated_left_count: 0,
      moved_count: 1,
      processed_date: '2026-12-18',
      ishikari_counts: {},
      report_counts: {},
      addresses: [],
      ref_repairs: [],
    }
  }
  if (url === '/api/picking-sort/self-test') {
    return {
      ok: true,
      processed_files: 1,
      rows_total: 2,
      ref_repairs_count: 4,
      sheet_fallback_count: 1,
      skipped_count: 0,
      unmoved_ok: true,
    }
  }
  if (url === '/api/picking-sort/audit-log') {
    return {
      entries: [{
        at: '2026-12-18T12:00:00+09:00',
        status: 'partial',
        pending_files: 2,
        processed_files: 1,
        skipped_files: 1,
        rows_total: 3,
        ref_repairs_count: 2,
        sheet_fallback_count: 1,
        error_kinds: {unreadable: 1},
        customer: 'ダミー顧客A',
        file: 'secret.xlsx',
      }],
    }
  }
  return {exists: true, count: 0, files: [], addresses: [], barcode_pending: {rows: 0, lists: 0}}
}
let copied = ''
window.navigator.clipboard = {writeText(text) { copied = text; return Promise.resolve() }}
window.eval(fs.readFileSync(path.join(__dirname, '..', 'picking-sort.js'), 'utf8'))

function flush() {
  return new Promise(resolve => setImmediate(resolve))
}

;(async () => {
  await window.openPickingSortModal()
  assert.strictEqual(window.document.body.textContent.includes('管理者用'), false)
  assert.strictEqual(window.document.getElementById('picking-sort-owner-tools'), null)
  const exec = window.document.getElementById('picking-sort-exec')
  exec.disabled = false
  exec.click()
  await flush()
  const resultText = window.document.getElementById('picking-sort-result').textContent
  assert.ok(resultText.includes('エラーのため 1件は処理せず残しました。'), resultText)
  assert.strictEqual(window.document.getElementById('picking-sort-count').textContent, '仕分け完了')
  assert.strictEqual(window.document.body.textContent.includes('管理者用'), false)

  window.currentUser = {role: 'owner'}
  await window.openPickingSortModal()
  const tools = window.document.getElementById('picking-sort-owner-tools')
  assert.ok(tools)
  assert.strictEqual(tools.open, false)
  assert.strictEqual(tools.querySelector('summary').textContent, '管理者用：テスト実行・裏ログ')
  assert.deepStrictEqual(
    [...tools.querySelectorAll('option')].map(option => option.textContent),
    [
      '正常な指示書',
      '#REF! エラー（先頭シートから補完）',
      '読めないファイル混入（スキップ・未移動確認）',
      '全部まとめて',
    ],
  )
  tools.querySelector('#picking-sort-self-test-pattern').value = 'skip'
  tools.querySelector('#picking-sort-self-test').click()
  await flush()
  const shown = tools.querySelector('#picking-sort-self-test-result').textContent
  assert.ok(shown.includes('合格'), shown)
  assert.ok(shown.includes('処理ファイル 1'), shown)
  assert.ok(shown.includes('抽出行 2'), shown)
  assert.ok(shown.includes('補完 4'), shown)
  assert.ok(shown.includes('先頭シート切替 1'), shown)
  assert.ok(shown.includes('スキップ 0'), shown)
  assert.ok(shown.includes('未移動 OK'), shown)
  assert.ok(!shown.includes('ダミー'), shown)
  assert.ok(calls.some(call => call.url === '/api/picking-sort/self-test' && call.body.pattern === 'skip'))

  tools.open = true
  tools.dispatchEvent(new window.Event('toggle'))
  await flush()
  const log = tools.querySelector('#picking-sort-audit-log').textContent
  assert.ok(log.includes('partial'), log)
  assert.ok(log.includes('unreadable:1'), log)
  assert.ok(!log.includes('ダミー'), log)
  assert.ok(!log.includes('secret'), log)
  tools.querySelector('#picking-sort-audit-copy').click()
  await flush()
  assert.strictEqual(copied, log)
  console.log('ok')
  process.exit(0)
})().catch(err => {
  console.error(err)
  process.exit(1)
})
