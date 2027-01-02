'use strict'
/**
 * 貼付け位置の編集道具と点線切替（jsdom・ダミー画面のみ）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const INDEX = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8').replace(/<script[\s\S]*?<\/script>/g, '')
const SRC = fs.readFileSync(path.join(ROOT, 'placement.js'), 'utf8')

function setup() {
  const dom = new JSDOM(INDEX, { url: 'http://127.0.0.1/', pretendToBeVisual: true, runScripts: 'dangerously' })
  const { window } = dom
  window.currentUser = { id: 1, name: '現場', login: 'floor2@example.test', role: 'floor2', must_change: 0 }
  window.view = 'placement'
  window.hasOwnerPower = () => false
  window.api = async () => ({ customers: [], parts: [], items: [], total: 0 })
  window.toast = () => {}
  window.$ = (s) => window.document.querySelector(s)
  window.esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]))
  window.HTMLCanvasElement.prototype.getContext = function () {
    const ctx = {
      font: '',
      clearRect() {},
      drawImage() {},
      save() {},
      restore() {},
      beginPath() {},
      moveTo() {},
      lineTo() {},
      stroke() {},
      fill() {},
      closePath() {},
      strokeRect() {},
      ellipse() {},
      fillText() {},
      setLineDash() {},
      fillRect() {},
    }
    this._ctx = ctx
    return ctx
  }
  if (!window.HTMLDialogElement.prototype.showModal) {
    window.HTMLDialogElement.prototype.showModal = function () { this.open = true }
  }
  if (!window.HTMLDialogElement.prototype.close) {
    window.HTMLDialogElement.prototype.close = function () { this.open = false }
  }
  window.eval(SRC)
  return window
}

function testSampleButtonAndEditorTools() {
  const window = setup()
  const doc = window.document
  assert.ok(doc.getElementById('placementsampleopen'))
  assert.strictEqual(doc.getElementById('placementsampleopen').textContent, '見本から選ぶ')
  window.ensurePlacementEditorDialog()
  window.bindPlacementEditorForTest({
    item: { id: 1, hasEdit: false },
    shapes: [],
    undo: [],
    redo: [],
    tool: 'select',
    dash: false,
    color: '#cc0000',
    width: 4,
    font: 'Yu Gothic',
    fontSize: 24,
    selectedId: null,
  })
  const tool = (name) => doc.querySelector(`[data-editor-tool="${name}"]`)
  window.setPlacementEditorTool('rect')
  assert.ok(tool('rect').classList.contains('primary'))
  assert.ok(!tool('line').classList.contains('primary'))
  window.setPlacementEditorTool('arrow')
  assert.ok(tool('arrow').classList.contains('primary'))
  window.setPlacementEditorTool('line')
  assert.ok(tool('line').classList.contains('primary'))
  window.setPlacementEditorDash(true)
  assert.strictEqual(window.placementEditorState().dash, true)
  assert.ok(doc.querySelector('[data-editor-dash="1"]').classList.contains('primary'))
  assert.ok(!doc.querySelector('[data-editor-dash="0"]').classList.contains('primary'))
  window.setPlacementEditorDash(false)
  assert.strictEqual(window.placementEditorState().dash, false)
  assert.ok(doc.querySelector('[data-editor-dash="0"]').classList.contains('primary'))
  window.setPlacementEditorTool('ellipse')
  assert.ok(tool('ellipse').classList.contains('primary'))
  window.setPlacementEditorTool('text')
  assert.ok(tool('text').classList.contains('primary'))
  assert.strictEqual(window.placementEditorFontSize(24.6), 25)
  const rounded = window.placementEditorShapesForSave([{ type: 'text', fontSize: 18.2, text: 'あ' }])
  assert.strictEqual(rounded[0].fontSize, 18)
  window.bindPlacementEditorForTest({
    item: { id: 1, hasEdit: false },
    image: { naturalWidth: 1200, naturalHeight: 1440 },
    shapes: [],
    undo: [],
    redo: [],
    tool: 'select',
    dash: false,
    color: '#cc0000',
    width: 4,
    font: 'Yu Gothic',
    fontSize: 24,
    selectedId: null,
  })
  assert.strictEqual(window.placementEditorScale(), 3)
  assert.strictEqual(window.placementEditorPixelWidth(4), 12)
  assert.strictEqual(window.placementEditorPixelFont(24), 72)
  const saved = window.placementEditorShapesForSave([{ type: 'text', width: 4, fontSize: 24, text: 'あ' }])
  assert.strictEqual(saved[0].width, 12)
  assert.strictEqual(saved[0].fontSize, 72)
  const logical = window.placementEditorShapesToLogical([{ type: 'text', width: 12, fontSize: 72, text: 'あ' }])
  assert.strictEqual(logical[0].width, 4)
  assert.strictEqual(logical[0].fontSize, 24)
  assert.strictEqual(window.placementEditorPixelWidth(7), 21)
  assert.strictEqual(window.placementEditorLogicalWidth(21), 7)
  assert.strictEqual(window.placementEditorLogicalWidth(4), 4)
  assert.strictEqual(window.placementEditorWidth(0), 1)
  assert.strictEqual(window.placementEditorWidth(21), 20)
}

function testSelectedShapeWidth() {
  const window = setup()
  const doc = window.document
  window.ensurePlacementEditorDialog()
  window.bindPlacementEditorForTest({
    item: { id: 1, hasEdit: false },
    image: { naturalWidth: 400, naturalHeight: 480 },
    shapes: [{ id: 's1', type: 'rect', dash: false, color: '#cc0000', width: 4, x1: 10, y1: 10, x2: 40, y2: 40 }],
    initialShapes: [{ id: 's1', type: 'rect', dash: false, color: '#cc0000', width: 4, x1: 10, y1: 10, x2: 40, y2: 40 }],
    undo: [],
    redo: [],
    tool: 'select',
    dash: false,
    color: '#cc0000',
    width: 4,
    font: 'Yu Gothic',
    fontSize: 24,
    selectedId: 's1',
  })
  assert.strictEqual(doc.getElementById('placementeditorwidth').value, '4')
  assert.strictEqual(doc.getElementById('placementeditorwidthrange').value, '4')
  window.setPlacementEditorWidth(11)
  assert.strictEqual(window.placementEditorState().shapes[0].width, 11)
  assert.strictEqual(doc.getElementById('placementeditorwidth').value, '11')
  window.undoPlacementEditor()
  assert.strictEqual(window.placementEditorState().shapes[0].width, 4)
  window.bindPlacementEditorForTest({
    item: { id: 1, hasEdit: false },
    image: { naturalWidth: 400, naturalHeight: 480 },
    shapes: [{ id: 's1', type: 'arrow', dash: true, color: '#cc0000', width: 6, x1: 10, y1: 10, x2: 40, y2: 40 }],
    undo: [],
    redo: [],
    tool: 'select',
    dash: false,
    color: '#cc0000',
    width: 4,
    font: 'Yu Gothic',
    fontSize: 24,
    selectedId: 's1',
  })
  assert.strictEqual(doc.getElementById('placementeditorwidth').value, '6')
  doc.querySelector('[data-editor-width="8"]').click()
  assert.strictEqual(window.placementEditorState().shapes[0].width, 8)
  window.placementEditorState().selectedId = null
  window.setPlacementEditorWidth(13)
  assert.strictEqual(window.placementEditorState().width, 13)
  assert.strictEqual(window.placementEditorState().shapes[0].width, 8)
  assert.strictEqual(doc.getElementById('placementeditorwidthrange').value, '13')
}

function testCloseConfirmWhenDirty() {
  const window = setup()
  window.ensurePlacementEditorDialog()
  window.bindPlacementEditorForTest({
    item: { id: 1, hasEdit: false },
    shapes: [{ id: 's1', type: 'rect' }],
    initialShapes: [],
    undo: [],
    redo: [],
    tool: 'select',
    dash: false,
    color: '#cc0000',
    width: 4,
    font: 'Yu Gothic',
    fontSize: 24,
    selectedId: 's1',
  })
  let asked = ''
  window.confirm = (msg) => { asked = msg; return false }
  window.closePlacementEditor()
  assert.ok(asked.includes('保存していない内容'))
  assert.ok(window.placementEditorState())
  window.confirm = () => true
  window.closePlacementEditor()
  assert.strictEqual(window.placementEditorState(), null)
}

function dummyText(extra) {
  return Object.assign({
    id: 't1',
    type: 'text',
    dash: false,
    color: '#000000',
    width: 4,
    x1: 20,
    y1: 40,
    x2: 20,
    y2: 40,
    text: '見本',
    font: 'Yu Gothic',
    fontSize: 24,
  }, extra || {})
}

function bindEditor(window, shapes, selectedId) {
  window.ensurePlacementEditorDialog()
  const canvas = window.document.getElementById('placementeditorcanvas')
  canvas.width = 400
  canvas.height = 480
  window.bindPlacementEditorForTest({
    item: { id: 1, hasEdit: false },
    image: { naturalWidth: 400, naturalHeight: 480 },
    shapes: shapes.map((s) => JSON.parse(JSON.stringify(s))),
    initialShapes: shapes.map((s) => JSON.parse(JSON.stringify(s))),
    undo: [],
    redo: [],
    tool: 'select',
    dash: false,
    color: '#cc0000',
    width: 4,
    font: 'Yu Gothic',
    fontSize: 24,
    bold: false,
    selectedId: selectedId || null,
  })
}

function testBoldToggleSaveReloadUndo() {
  const window = setup()
  const doc = window.document
  bindEditor(window, [dummyText()], 't1')
  const boldBtn = doc.getElementById('placementeditorbold')
  assert.ok(boldBtn)
  assert.strictEqual(boldBtn.textContent, 'B')
  assert.strictEqual(boldBtn.getAttribute('aria-pressed'), 'false')
  boldBtn.click()
  assert.strictEqual(window.placementEditorState().shapes[0].bold, true)
  assert.strictEqual(boldBtn.getAttribute('aria-pressed'), 'true')
  const saved = window.placementEditorShapesForSave(window.placementEditorState().shapes)
  assert.strictEqual(saved[0].bold, true)
  const reloaded = window.placementEditorShapesToLogical(saved)
  assert.strictEqual(reloaded[0].bold, true)
  window.undoPlacementEditor()
  assert.ok(!window.placementEditorState().shapes[0].bold)
  const legacy = window.placementEditorShapesToLogical([{ type: 'text', width: 4, fontSize: 24, text: 'あ' }])
  assert.ok(!legacy[0].bold)
  const legacySave = window.placementEditorShapesForSave([{ type: 'text', width: 4, fontSize: 24, text: 'あ' }])
  assert.ok(!legacySave[0].bold)
}

function testBoldSelectDrawHitAndDialog() {
  const window = setup()
  const doc = window.document
  bindEditor(window, [dummyText({ bold: true })], 't1')
  const boldBtn = doc.getElementById('placementeditorbold')
  assert.strictEqual(boldBtn.getAttribute('aria-pressed'), 'true')
  window.placementEditorState().selectedId = null
  window.placementEditorState().bold = false
  window.bindPlacementEditorForTest(window.placementEditorState())
  window.placementEditorState().selectedId = 't1'
  window.bindPlacementEditorForTest(window.placementEditorState())
  assert.strictEqual(boldBtn.getAttribute('aria-pressed'), 'true')

  const canvas = doc.getElementById('placementeditorcanvas')
  window.paintPlacementEditorCanvas(canvas, false)
  assert.ok(String(canvas._ctx.font).startsWith('bold '))

  const plain = dummyText({ text: 'AAAA', x1: 0, y1: 40 })
  const heavy = dummyText({ text: 'AAAA', x1: 0, y1: 40, bold: true })
  assert.strictEqual(window.hitPlacementShape(plain, 60, 40), false)
  assert.strictEqual(window.hitPlacementShape(heavy, 60, 40), true)

  window.openPlacementTextEditor(window.placementEditorState().shapes[0])
  const box = doc.getElementById('placementtexteditbold')
  assert.ok(box)
  assert.strictEqual(box.checked, true)
  box.checked = false
  doc.getElementById('placementtexteditsave').click()
  assert.ok(!window.placementEditorState().shapes[0].bold)
  window.undoPlacementEditor()
  assert.strictEqual(window.placementEditorState().shapes[0].bold, true)
}

function testBoldAppliesToNewText() {
  const window = setup()
  const doc = window.document
  bindEditor(window, [], null)
  window.setPlacementEditorTool('text')
  doc.getElementById('placementeditorbold').click()
  assert.strictEqual(window.placementEditorState().bold, true)
  window.prompt = () => '新規'
  const canvas = doc.getElementById('placementeditorcanvas')
  canvas.dispatchEvent(new window.MouseEvent('pointerdown', { clientX: 12, clientY: 36, bubbles: true }))
  const placed = window.placementEditorState().shapes[0]
  assert.ok(placed)
  assert.strictEqual(placed.text, '新規')
  assert.strictEqual(placed.bold, true)
}

function testBoldFollowsShownButtonAfterTextDialog() {
  const window = setup()
  const doc = window.document
  bindEditor(window, [dummyText({ bold: true })], null)
  const canvas = doc.getElementById('placementeditorcanvas')
  canvas.getBoundingClientRect = () => ({ left: 0, top: 0, width: 400, height: 480, right: 400, bottom: 480 })
  canvas.dispatchEvent(new window.MouseEvent('dblclick', { clientX: 22, clientY: 40, bubbles: true }))
  const boldBtn = doc.getElementById('placementeditorbold')
  assert.strictEqual(boldBtn.getAttribute('aria-pressed'), 'true')
  doc.getElementById('placementtexteditclose').click()
  window.setPlacementEditorTool('text')
  window.placementEditorState().bold = false
  window.prompt = () => '追加'
  canvas.dispatchEvent(new window.MouseEvent('pointerdown', { clientX: 80, clientY: 80, bubbles: true }))
  const placed = window.placementEditorState().shapes.find((s) => s.text === '追加')
  assert.ok(placed)
  assert.strictEqual(placed.bold, true)
  assert.strictEqual(boldBtn.getAttribute('aria-pressed'), 'true')
}

testSampleButtonAndEditorTools()
testCloseConfirmWhenDirty()
testSelectedShapeWidth()
testBoldToggleSaveReloadUndo()
testBoldSelectDrawHitAndDialog()
testBoldAppliesToNewText()
testBoldFollowsShownButtonAfterTextDialog()
console.log('ok')
