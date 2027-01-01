'use strict'
/**
 * 業務切り替えパネルの並び・登録・管理枠・キーボード操作（ダミーユーザーのみ）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const SRC = fs.readFileSync(path.join(ROOT, 'workspace-switcher.js'), 'utf8')
const CLEANING_HTML = fs.readFileSync(path.join(ROOT, 'cleaning-sort.html'), 'utf8')

function user(extra) {
  return Object.assign({
    role: 'floor',
    manage: 0,
    overview: 0,
    sales_manager: 0,
    mark_kintai: 0,
    must_change: 0,
  }, extra)
}

async function openPanel(person, options = {}) {
  const pathname = options.pathname || '/'
  const dom = new JSDOM('<!doctype html><html><body><button type="button" data-workspace-switch>業務を切り替える</button></body></html>', {
    url: 'http://127.0.0.1' + pathname,
    runScripts: 'dangerously',
    pretendToBeVisual: true,
  })
  const { window } = dom
  if (options.bodyClass) window.document.body.className = options.bodyClass
  window.fetch = async (url) => {
    assert.strictEqual(url, '/api/me')
    return {
      ok: true,
      json: async () => ({ user: person, show_top_menu: options.showTop !== false }),
    }
  }
  window.eval(SRC)
  const trigger = window.document.querySelector('[data-workspace-switch]')
  if (pathname === '/' && !options.bodyClass) {
    assert.strictEqual(trigger.textContent, '営業デスク')
  } else if (pathname.indexOf('/cleaning-sort') === 0 || pathname === '/factory-flags') {
    assert.strictEqual(trigger.textContent, 'クリーニング仕分け')
  }
  assert.strictEqual(trigger.getAttribute('title'), '業務を切り替える')
  assert.strictEqual(trigger.getAttribute('aria-label'), '業務を切り替える')
  trigger.click()
  await new Promise((resolve) => setImmediate(resolve))
  await new Promise((resolve) => setImmediate(resolve))
  const panel = window.document.getElementById('workspace-switcher')
  assert.ok(panel, 'panel')
  assert.strictEqual(panel.querySelector('.ws-status').textContent, '')
  return { window, panel, trigger }
}

function keys(panel) {
  return [...panel.querySelectorAll('[data-workspace-option]')].map((link) => link.dataset.workspaceOption)
}

function label(panel, key) {
  const node = panel.querySelector(`[data-workspace-option="${key}"] strong`)
  assert.ok(node, key)
  return node.textContent
}

function press(window, key) {
  const target = window.document.activeElement
  const event = new window.KeyboardEvent('keydown', { key, bubbles: true, cancelable: true })
  target.dispatchEvent(event)
  return window.document.activeElement
}

function adminBox(panel) {
  return [...panel.querySelectorAll('.ws-registry')].find((box) => box.querySelector('.ws-registry-title')?.textContent === '管理') || null
}

function assertRegistry(panel, present, adminPresent) {
  const boxes = [...panel.querySelectorAll('.ws-registry')]
  const box = boxes.find((node) => node.querySelector('.ws-registry-title')?.textContent === '登録・管理') || null
  if (!present) {
    assert.strictEqual(box, null)
    assert.strictEqual(panel.textContent.includes('登録・管理'), false)
    assert.strictEqual(panel.querySelector('[data-workspace-option="contracts"]'), null)
    assert.strictEqual(panel.querySelector('[data-workspace-option="web"]'), null)
  } else {
    assert.ok(box)
    assert.strictEqual(box.parentElement.className, 'ws-options')
    assert.strictEqual(box.querySelector('.ws-registry-title').textContent, '登録・管理')
    assert.deepStrictEqual(
      [...box.querySelectorAll('[data-workspace-option]')].map((link) => link.dataset.workspaceOption),
      ['contracts', 'web'],
    )
    assert.strictEqual(box.querySelector('.ws-separate'), null)
  }
  const admin = adminBox(panel)
  if (!adminPresent) {
    assert.strictEqual(admin, null)
    assert.strictEqual(panel.querySelector('#ws-admin-title'), null)
    if (present) assert.strictEqual(panel.querySelector('.ws-options').lastElementChild, box)
    else assert.strictEqual(boxes.length, 0)
    return
  }
  assert.ok(admin)
  assert.strictEqual(admin.parentElement.className, 'ws-options')
  assert.strictEqual(panel.querySelector('.ws-options').lastElementChild, admin)
  if (present) assert.ok(box.compareDocumentPosition(admin) & 4)
}

;(async () => {
  const owner = await openPanel(user({ role: 'owner', manage: 1, overview: 1 }))
  assert.deepStrictEqual(keys(owner.panel), ['desk', 'info', 'stock', 'cleaning', 'estimates', 'mark', 'contracts', 'web', 'general-admin'])
  assert.strictEqual(label(owner.panel, 'desk'), '01\u3000営業デスク')
  assert.strictEqual(label(owner.panel, 'info'), '02\u3000マーク業務全般')
  assert.strictEqual(label(owner.panel, 'stock'), '03\u3000在庫管理')
  assert.strictEqual(label(owner.panel, 'cleaning'), '05\u3000クリーニング仕分け')
  assert.strictEqual(owner.panel.querySelector('[data-workspace-option="rental"]'), null)
  assert.ok(!keys(owner.panel).includes('factory'))
  assert.ok(!owner.panel.textContent.includes('工場フラグ'))
  assert.ok(!keys(owner.panel).includes('inbound'))
  assert.ok(!owner.panel.textContent.includes('入出荷'))
  assert.deepStrictEqual(
    [...owner.panel.querySelectorAll('.ws-options > a.ws-separate')].map((link) => link.dataset.workspaceOption),
    ['estimates'],
  )
  assert.strictEqual(owner.panel.querySelector('[data-workspace-option="mark"]').classList.contains('ws-separate'), false)
  assert.strictEqual(owner.panel.querySelector('[data-workspace-option="desk"]').getAttribute('aria-current'), 'page')
  assertRegistry(owner.panel, true, true)

  let focused = owner.window.document.activeElement
  assert.strictEqual(focused.dataset.workspaceOption, 'desk')
  for (const key of ['info', 'stock', 'cleaning', 'estimates', 'mark', 'contracts', 'web', 'general-admin']) {
    focused = press(owner.window, 'ArrowDown')
    assert.strictEqual(focused.dataset.workspaceOption, key)
  }
  focused = press(owner.window, 'ArrowDown')
  assert.strictEqual(focused.classList.contains('ws-top'), true)
  focused = press(owner.window, 'End')
  assert.strictEqual(focused.classList.contains('ws-top'), true)
  focused = press(owner.window, 'Home')
  assert.strictEqual(focused.dataset.workspaceOption, 'desk')
  focused = press(owner.window, 'ArrowUp')
  assert.strictEqual(focused.classList.contains('ws-top'), true)
  press(owner.window, 'Escape')
  assert.strictEqual(owner.trigger.getAttribute('aria-expanded'), 'false')
  assert.strictEqual(owner.panel.classList.contains('is-open'), false)

  const admin = await openPanel(user({ role: 'floor', manage: 1 }))
  assert.deepStrictEqual(keys(admin.panel), ['desk', 'info', 'stock', 'cleaning', 'estimates', 'mark', 'contracts', 'web', 'general-admin'])
  assert.strictEqual(label(admin.panel, 'desk'), '01\u3000営業デスク')
  assert.strictEqual(label(admin.panel, 'cleaning'), '05\u3000クリーニング仕分け')
  assert.ok(!keys(admin.panel).includes('factory'))
  assertRegistry(admin.panel, true, true)

  const sales = await openPanel(user({ role: 'sales' }))
  assert.deepStrictEqual(keys(sales.panel), ['desk', 'info', 'cleaning', 'contracts', 'web'])
  assert.strictEqual(label(sales.panel, 'desk'), '01\u3000営業デスク')
  assert.strictEqual(label(sales.panel, 'cleaning'), '05\u3000クリーニング仕分け')
  assert.ok(!keys(sales.panel).includes('factory'))
  assert.strictEqual(sales.panel.querySelector('.ws-separate'), null)
  assert.strictEqual(sales.panel.querySelector('[data-workspace-option="stock"]'), null)
  assert.strictEqual(sales.panel.querySelector('[data-workspace-option="estimates"]'), null)
  assert.strictEqual(sales.panel.querySelector('[data-workspace-option="mark"]'), null)
  assertRegistry(sales.panel, true, false)

  const warehouse = await openPanel(user({ role: 'warehouse' }))
  assert.deepStrictEqual(keys(warehouse.panel), ['desk', 'info', 'stock', 'cleaning'])
  assert.strictEqual(label(warehouse.panel, 'stock'), '03\u3000在庫管理')
  assert.strictEqual(label(warehouse.panel, 'desk'), '01\u3000営業デスク')
  assert.strictEqual(label(warehouse.panel, 'cleaning'), '05\u3000クリーニング仕分け')
  assert.ok(!keys(warehouse.panel).includes('factory'))
  assertRegistry(warehouse.panel, false, false)

  const general = await openPanel(user({ role: 'floor' }))
  assert.deepStrictEqual(keys(general.panel), ['desk', 'info', 'cleaning'])
  assert.strictEqual(label(general.panel, 'desk'), '01\u3000営業デスク')
  assert.strictEqual(label(general.panel, 'info'), '02\u3000マーク業務全般')
  assert.strictEqual(label(general.panel, 'cleaning'), '05\u3000クリーニング仕分け')
  assert.ok(!keys(general.panel).includes('factory'))
  assertRegistry(general.panel, false, false)

  const floor2 = await openPanel(user({ role: 'floor2' }))
  assert.deepStrictEqual(keys(floor2.panel), ['desk', 'info', 'cleaning'])
  assertRegistry(floor2.panel, false, false)

  const floor3 = await openPanel(user({ role: 'floor3' }), { pathname: '/?module=mark', bodyClass: 'catalog-kintai' })
  assert.deepStrictEqual(keys(floor3.panel), ['desk', 'info', 'stock', 'cleaning', 'mark'])
  assert.deepStrictEqual(
    [...floor3.panel.querySelectorAll('.ws-separate')].map((link) => link.dataset.workspaceOption),
    ['mark'],
  )
  assert.strictEqual(floor3.panel.querySelector('[data-workspace-option="mark"]').getAttribute('aria-current'), 'page')
  assertRegistry(floor3.panel, false, false)

  const estimatesOnly = await openPanel(user({ role: 'floor', sales_manager: 1 }), { pathname: '/estimates' })
  assert.deepStrictEqual(keys(estimatesOnly.panel), ['desk', 'info', 'cleaning', 'estimates'])
  assert.strictEqual(estimatesOnly.panel.querySelector('[data-workspace-option="estimates"]').classList.contains('ws-separate'), true)
  assert.strictEqual(estimatesOnly.panel.querySelector('[aria-current="page"]').dataset.workspaceOption, 'estimates')
  assertRegistry(estimatesOnly.panel, false, false)

  const rentalPage = await openPanel(user({ role: 'sales' }), { pathname: '/rental' })
  assert.strictEqual(rentalPage.panel.querySelector('[aria-current="page"]').dataset.workspaceOption, 'desk')
  assert.strictEqual(label(rentalPage.panel, 'desk'), '01\u3000営業デスク')
  assertRegistry(rentalPage.panel, true, false)

  function assertCleaningCurrent(page) {
    assert.strictEqual(page.panel.querySelector('[aria-current="page"]').dataset.workspaceOption, 'cleaning')
    assert.strictEqual(label(page.panel, 'cleaning'), '05\u3000クリーニング仕分け')
    assert.strictEqual(page.panel.querySelector('[data-workspace-option="cleaning"]').getAttribute('href'), '/cleaning-sort')
    assert.strictEqual(page.panel.querySelector('[data-workspace-option="cleaning"]').querySelector('span:last-child').textContent, '現在')
    assert.strictEqual(page.panel.querySelector('[data-workspace-option="desk"]').getAttribute('aria-current'), null)
    assert.strictEqual(page.panel.querySelector('[data-workspace-option="desk"]').querySelector('span:last-child').textContent, '→')
    assert.strictEqual(page.panel.querySelector('[data-workspace-option="desk"]').getAttribute('href'), '/?module=desk')
    assertRegistry(page.panel, false, false)
  }

  function clickPrevented(window, link) {
    let prevented = false
    link.addEventListener('click', (event) => {
      prevented = event.defaultPrevented
      event.preventDefault()
    })
    link.dispatchEvent(new window.MouseEvent('click', { bubbles: true, cancelable: true }))
    return prevented
  }

  const cleaningPage = await openPanel(user({ role: 'floor' }), { pathname: '/cleaning-sort' })
  assertCleaningCurrent(cleaningPage)

  const outboundPage = await openPanel(user({ role: 'floor' }), { pathname: '/cleaning-sort/outbound' })
  assertCleaningCurrent(outboundPage)
  assert.ok(!keys(outboundPage.panel).includes('inbound'))

  const factoryPage = await openPanel(user({ role: 'floor' }), { pathname: '/factory-flags' })
  assertCleaningCurrent(factoryPage)
  assert.ok(!keys(factoryPage.panel).includes('factory'))
  assert.ok(!keys(factoryPage.panel).includes('inbound'))

  const returnsPage = await openPanel(user({ role: 'floor' }), { pathname: '/cleaning-sort/returns' })
  assertCleaningCurrent(returnsPage)
  assert.ok(!keys(returnsPage.panel).includes('returns'))

  const deletePage = await openPanel(user({ role: 'floor' }), { pathname: '/cleaning-sort/barcode-delete' })
  assertCleaningCurrent(deletePage)
  assert.ok(!keys(deletePage.panel).includes('barcode-delete'))

  const deletedPage = await openPanel(user({ role: 'floor' }), { pathname: '/cleaning-sort/deleted-data' })
  assertCleaningCurrent(deletedPage)

  const slipsPage = await openPanel(user({ role: 'floor' }), { pathname: '/cleaning-sort/delivery-slips' })
  assertCleaningCurrent(slipsPage)
  const deskLink = slipsPage.panel.querySelector('[data-workspace-option="desk"]')
  assert.strictEqual(clickPrevented(slipsPage.window, deskLink), false)

  const cleaningDom = new JSDOM(CLEANING_HTML, {
    url: 'http://127.0.0.1/cleaning-sort',
    runScripts: 'dangerously',
    pretendToBeVisual: true,
  })
  const cleaningWindow = cleaningDom.window
  cleaningWindow.fetch = async (url) => {
    assert.strictEqual(url, '/api/me')
    return {
      ok: true,
      json: async () => ({ user: user({ role: 'floor' }), show_top_menu: true }),
    }
  }
  cleaningWindow.eval(SRC)
  const cleaningTopbar = cleaningWindow.document.querySelector('.cs-topbar')
  const cleaningTrigger = cleaningTopbar.querySelector('[data-workspace-switch]')
  assert.strictEqual(cleaningWindow.document.getElementById('brandtitle'), null)
  assert.strictEqual(cleaningTopbar.firstElementChild, cleaningTrigger)
  assert.strictEqual(cleaningTrigger.textContent, 'クリーニング仕分け')
  assert.strictEqual(cleaningTrigger.getAttribute('title'), '業務を切り替える')
  assert.strictEqual(cleaningTrigger.getAttribute('aria-label'), '業務を切り替える')
  cleaningTrigger.click()
  await new Promise((resolve) => setImmediate(resolve))
  await new Promise((resolve) => setImmediate(resolve))
  const cleaningPanel = cleaningWindow.document.getElementById('workspace-switcher')
  assert.ok(cleaningPanel, 'cleaning panel')
  assert.strictEqual(cleaningPanel.hidden, false)
  assert.strictEqual(cleaningTrigger.getAttribute('aria-expanded'), 'true')
  assert.strictEqual(cleaningPanel.querySelector('[aria-current="page"]').dataset.workspaceOption, 'cleaning')
  const triggerBox = cleaningTrigger.getBoundingClientRect()
  assert.ok(Number.parseFloat(cleaningPanel.style.left) >= 0)
  assert.ok(cleaningPanel.style.top !== '' || cleaningPanel.style.bottom !== '')
  assert.ok(triggerBox.left <= Number.parseFloat(cleaningPanel.style.left) + 1)

  const hiddenTop = await openPanel(user({ role: 'owner', manage: 1 }), { showTop: false })
  assert.strictEqual(hiddenTop.panel.querySelector('.ws-top').hidden, true)
  let cursor = hiddenTop.window.document.activeElement
  assert.strictEqual(cursor.dataset.workspaceOption, 'desk')
  cursor = press(hiddenTop.window, 'End')
  assert.strictEqual(cursor.dataset.workspaceOption, 'general-admin')
  assert.strictEqual(cursor.closest('.ws-registry') !== null, true)

  console.log('ok')
})().catch((error) => {
  console.error(error)
  process.exit(1)
})
