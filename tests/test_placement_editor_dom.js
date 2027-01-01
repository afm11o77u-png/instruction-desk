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
    return {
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

testSampleButtonAndEditorTools()
testCloseConfirmWhenDirty()
testSelectedShapeWidth()
console.log('ok')
