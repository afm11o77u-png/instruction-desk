'use strict'
/**
 * 在庫一覧→発注の途中キャンセルで、一覧の表示状態を戻す（jsdom・ダミーのみ）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const APP = fs.readFileSync(path.join(ROOT, 'static', 'app.js'), 'utf8')
const PO = fs.readFileSync(path.join(ROOT, 'static', 'purchase_orders.js'), 'utf8')
const INDEX = fs.readFileSync(path.join(ROOT, 'static', 'index.html'), 'utf8')

function extractHelpers() {
  const start = APP.indexOf('// stock-list-return:start')
  const end = APP.indexOf('// stock-list-return:end')
  assert.ok(start >= 0 && end > start, 'stock-list-return helpers missing')
  return APP.slice(start, end)
}

function makeDom() {
  const dom = new JSDOM(`<!doctype html><html><body>
    <main id="main">
      <input id="fCustomer" value="試験病院">
      <input id="fProduct" value="スクラブA">
      <details class="list-note"><summary>在庫金額の見方</summary><p>note</p></details>
      <div class="list-stage" id="stockliststage">
        <div id="stockbody">
          <div class="tablewrap">
            <table><tbody>
              <tr class="is-op-target">
                <td>行A</td>
                <td>
                  <details class="price-breakdown"><summary>単価の内訳</summary><ul><li>100円</li></ul></details>
                  <button data-stock-op="1" data-row-key="row-a" aria-expanded="true">操作</button>
                </td>
              </tr>
            </tbody></table>
          </div>
        </div>
      </div>
    </main>
  </body></html>`, { url: 'https://example.test/inventory/?embed=1' })
  const { window } = dom
  window.state = {
    section: 'list',
    tab: 'list',
    stockLotLimit: 400,
    stockGroupLimit: 20,
    stockGroupKey: 'group=customer',
    stockPinCode: 'PIN-1',
    filters: {
      group: 'customer',
      customerId: '11',
      productId: '22',
      size: 'M',
      spec: 'none',
      locationId: '33',
      condition: 'used',
      stockFilter: 'shortage',
    },
  }
  window.$ = (s, r = window.document) => r.querySelector(s)
  window.sessionStorage.clear()
  window.document.querySelector('.tablewrap').scrollTop = 180
  window.document.querySelector('.tablewrap').scrollLeft = 12
  window.document.querySelector('details.list-note').open = true
  window.document.querySelector('details.price-breakdown').open = true
  window.scrollTo = (x, y) => { window.__scroll = { x, y } }
  Object.defineProperty(window, 'scrollY', { configurable: true, get: () => 240 })
  Object.defineProperty(window, 'scrollX', { configurable: true, get: () => 0 })
  return window
}

function loadHelpers(window) {
  const fn = new window.Function(
    'window',
    'document',
    'sessionStorage',
    'state',
    '$',
    'CSS',
    'setStockSection',
    `${extractHelpers()}
     return {
       captureStockListReturnState,
       saveStockListReturnState,
       readStockListReturnState,
       applyStockListReturnState,
       restoreStockListReturnView,
       finishStockListReturnIfNeeded,
       stockOrderCameFromList,
       markStockOrderCompleted,
       clearStockListReturnState,
       beginStockListReturnLeave,
       finishStockListReturnLeave,
       cancelStockListReturnLeave,
       returnToStockListIfOrderAbandoned,
     };`,
  )
  return fn(
    window,
    window.document,
    window.sessionStorage,
    window.state,
    window.$,
    window.CSS,
    (...args) => window.setStockSection(...args),
  )
}

function testCaptureAndRestore() {
  const window = makeDom()
  const api = loadHelpers(window)
  const snap = api.saveStockListReturnState()
  assert.strictEqual(snap.fromList, true)
  assert.strictEqual(snap.filters.customerId, '11')
  assert.strictEqual(snap.filters.group, 'customer')
  assert.strictEqual(snap.filters.size, 'M')
  assert.strictEqual(snap.stockLotLimit, 400)
  assert.strictEqual(snap.stockGroupLimit, 20)
  assert.strictEqual(snap.stockPinCode, 'PIN-1')
  assert.strictEqual(snap.customerQuery, '試験病院')
  assert.strictEqual(snap.openRowKey, 'row-a')
  assert.ok(snap.details.some((d) => d.cls === 'price-breakdown'))
  assert.ok(snap.details.some((d) => d.cls === 'list-note'))
  assert.strictEqual(snap.scroll.y, 240)
  assert.ok(snap.scroll.wraps.some((w) => w.top === 180))
  assert.ok(api.stockOrderCameFromList())

  window.state.filters = { group: 'lot', customerId: '', productId: '', size: '', spec: '', locationId: '', condition: '', stockFilter: '' }
  window.state.stockLotLimit = 200
  window.state.stockGroupLimit = 0
  window.state.stockPinCode = ''
  window.document.querySelector('#fCustomer').value = ''
  window.document.querySelector('#fProduct').value = ''
  window.document.querySelectorAll('details').forEach((el) => { el.open = false })
  window.document.querySelector('.is-op-target').classList.remove('is-op-target')
  window.document.querySelector('.tablewrap').scrollTop = 0
  window.document.querySelector('[data-stock-op]').setAttribute('aria-expanded', 'false')

  api.applyStockListReturnState(api.readStockListReturnState())
  assert.strictEqual(window.state.filters.customerId, '11')
  assert.strictEqual(window.state.filters.group, 'customer')
  assert.strictEqual(window.state.stockLotLimit, 400)
  assert.strictEqual(window.state.stockGroupLimit, 20)
  assert.strictEqual(window.state.stockPinCode, 'PIN-1')
  api.restoreStockListReturnView()
  assert.strictEqual(window.document.querySelector('#fCustomer').value, '試験病院')
  assert.strictEqual(window.document.querySelector('#fProduct').value, 'スクラブA')
  assert.strictEqual(window.document.querySelector('details.price-breakdown').open, true)
  assert.strictEqual(window.document.querySelector('details.list-note').open, true)
  assert.ok(window.document.querySelector('tr').classList.contains('is-op-target'))
  assert.strictEqual(window.document.querySelector('.tablewrap').scrollTop, 180)
  assert.deepStrictEqual(window.__scroll, { x: 0, y: 240 })
  api.finishStockListReturnIfNeeded()
  assert.strictEqual(api.readStockListReturnState(), null)
}

function testDirectOrdersDoesNotRestore() {
  const window = makeDom()
  const api = loadHelpers(window)
  assert.strictEqual(api.stockOrderCameFromList(), false)
  api.markStockOrderCompleted()
  assert.strictEqual(api.readStockListReturnState(), null)
}

async function testLeaveOtherSectionIgnoresDelayedClose() {
  const window = makeDom()
  const api = loadHelpers(window)
  api.saveStockListReturnState()
  window.state.section = 'orders'
  let returned = 0
  let notified = 0
  window.setStockSection = async () => { returned += 1; return true }
  window.notifyParentSection = () => { notified += 1 }

  const leaving = api.beginStockListReturnLeave('period')
  assert.strictEqual(leaving, true)
  window.state.section = 'period'
  api.finishStockListReturnLeave(leaving)
  assert.strictEqual(api.readStockListReturnState(), null)
  assert.strictEqual(api.stockOrderCameFromList(), false)

  const abandoned = await api.returnToStockListIfOrderAbandoned()
  assert.strictEqual(abandoned, false)
  assert.strictEqual(returned, 0)
  assert.strictEqual(notified, 0)
}

async function testLeaveClearsStateBeforeDirectOrderClose() {
  const window = makeDom()
  const api = loadHelpers(window)
  api.saveStockListReturnState()
  const leaving = api.beginStockListReturnLeave('setup')
  window.state.section = 'setup'
  api.finishStockListReturnLeave(leaving)
  assert.strictEqual(api.readStockListReturnState(), null)

  window.state.section = 'orders'
  let returned = 0
  window.setStockSection = async () => { returned += 1; return true }
  const abandoned = await api.returnToStockListIfOrderAbandoned()
  assert.strictEqual(abandoned, false)
  assert.strictEqual(returned, 0)
  assert.strictEqual(api.stockOrderCameFromList(), false)
}

async function testCancelFromOrdersStillReturns() {
  const window = makeDom()
  const api = loadHelpers(window)
  api.saveStockListReturnState()
  window.state.section = 'orders'
  let next = ''
  window.setStockSection = async (section) => { next = section; return true }
  const abandoned = await api.returnToStockListIfOrderAbandoned()
  assert.strictEqual(abandoned, true)
  assert.strictEqual(next, 'list')
}

function testSourceContracts() {
  assert.ok(APP.includes('saveStockListReturnState()'))
  assert.ok(APP.includes('maybeApplyStockListReturnOnList()'))
  assert.ok(APP.includes("notifyParentSection()"))
  assert.ok(APP.includes('finishStockListReturnLeave(leavingReturn)'))
  assert.ok(PO.includes("if(draft.dirty&&!window.confirm('入力中の内容を破棄しますか？'))return"))
  assert.ok(PO.includes('bindPoAbandonOnClose(dlg)'))
  assert.ok(PO.includes('poAfterCompleted()'))
  assert.ok(PO.includes("PurchaseOrders.openEditor(null)"))
  assert.ok(PO.includes("state.section!=='orders')return"))
  assert.ok(INDEX.includes('app.js?v=20261231_browser_history3'))
  assert.ok(INDEX.includes('purchase_orders.js?v=20261231_browser_history3'))
  assert.ok(APP.includes('window.parent.DeskHistory'))
  assert.ok(APP.includes('waitDialogHistoryIdle'))
}

async function main() {
  testCaptureAndRestore()
  testDirectOrdersDoesNotRestore()
  await testLeaveOtherSectionIgnoresDelayedClose()
  await testLeaveClearsStateBeforeDirectOrderClose()
  await testCancelFromOrdersStillReturns()
  testSourceContracts()
  console.log('ok')
}

main().catch((err) => {
  console.error(err)
  process.exit(1)
})
