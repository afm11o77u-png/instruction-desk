'use strict';
/**
 * 顧客台帳カンペの別ウィンドウ。ダミーの台帳行だけを使い、実ファイルは読まない。
 * Document Picture-in-Picture を優先し、使えなければ window.open へ落とす。
 */
const assert = require('assert');
const fs = require('fs');
const path = require('path');
const {JSDOM, VirtualConsole} = require('jsdom');

const js = fs.readFileSync(path.join(__dirname, '..', 'request-web.js'), 'utf8');
const start = js.indexOf('let cleaningFeeCheatsheet=');
const end = js.indexOf('function ensureContractColorFields');
if (start < 0 || end <= start) throw new Error('cheatsheet slice not found');
const slice = js.slice(start, end);

function makePopup() {
  const popup = new JSDOM('<!DOCTYPE html><html><head></head><body></body></html>', {
    url: 'http://127.0.0.1/request-web',
  }).window;
  popup.__focuses = 0;
  popup.focus = () => { popup.__focuses += 1; };
  let isClosed = false;
  Object.defineProperty(popup, 'closed', {configurable: true, get() { return isClosed; }});
  let closing = false;
  popup.close = () => {
    if (closing || isClosed) return;
    closing = true;
    isClosed = true;
    popup.dispatchEvent(new popup.Event('pagehide'));
    popup.dispatchEvent(new popup.Event('unload'));
  };
  return popup;
}

const virtualConsole = new VirtualConsole();
virtualConsole.sendTo(console);
const dom = new JSDOM(`<!DOCTYPE html><html><head>
<link rel="stylesheet" href="/request-web.css">
<style>.cleaning-fee-cheatsheet{position:fixed;background:#fff}</style>
</head><body></body></html>`, {
  url: 'http://127.0.0.1/request-web',
  runScripts: 'dangerously',
  virtualConsole,
});
const {window} = dom;

window.mode = 'settings';
window.data = {isAdmin: true};
window.draft = {departments: []};
window.cid = () => 1;
window.notify = () => {};
window.touchCalls = 0;
window.pendingEditorsCalls = 0;
window.touch = () => { window.touchCalls += 1; throw new Error('touch'); };
window.pendingEditors = {add() { window.pendingEditorsCalls += 1; throw new Error('pending'); }};
window.esc = s => String(s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
window.formatCleaningFee = v => v == null || v === '' ? '未設定' : Number(v).toLocaleString('ja-JP') + '円';
window.__makePopup = makePopup;
window.__assert = assert;

const harness = `
window.__popoutResult = (async () => {
  const assert = window.__assert;
  const dummyItems = [
    {old_product_code:'OLD-A', old_product_name:'ワイシャツ', price1:300, price2:80, locations:[{code:'C2', name:'二番'}]},
    {old_product_code:'OLD-B', old_product_name:'ズボン', price1:100, price2:[40, 55], locations:[{code:'C10', name:'十番'}, {code:'C2', name:'二番'}]}
  ];
  const ledgerFile = {
    name: 'dummy-ledger.csv',
    size: 24,
    async arrayBuffer() {
      return Uint8Array.from([65, 66, 67]).buffer;
    }
  };
  let leaked = 0;
  document.addEventListener('input', () => { leaked += 1; });
  document.addEventListener('change', () => { leaked += 1; });
  document.addEventListener('click', () => { leaked += 1; });

  const pip = window.__makePopup();
  const pipCalls = [];
  let release;
  window.documentPictureInPicture = {
    requestWindow(options) {
      pipCalls.push(options);
      return new Promise(resolve => { release = () => resolve(pip); });
    }
  };
  window.open = () => { throw new Error('Picture-in-Picture があるときは window.open しない'); };
  const first = openCleaningFeeCheatsheetWindow();
  const second = await openCleaningFeeCheatsheetWindow();
  assert.strictEqual(second, null);
  assert.strictEqual(pipCalls.length, 1);
  assert.deepStrictEqual(pipCalls[0], {width:760, height:560});
  release();
  const opened = await first;
  assert.strictEqual(opened, pip);
  assert.strictEqual(document.getElementById('cleaning-fee-cheatsheet'), null);
  assert.strictEqual(document.querySelectorAll('#cleaning-fee-cheatsheet').length, 0);
  const panel = pip.document.getElementById('cleaning-fee-cheatsheet');
  assert.ok(panel);
  assert.strictEqual(panel.hidden, false);
  assert.strictEqual(panel.ownerDocument, pip.document);
  assert.deepStrictEqual(
    [...panel.querySelectorAll('.cleaning-fee-cheatsheet-bar button')].map(b => b.textContent),
    ['別ウィンドウ', '閉じる']
  );
  assert.ok(pip.document.documentElement.classList.contains('cleaning-fee-cheatsheet-host'));
  assert.strictEqual(pip.document.title, '顧客台帳カンペ');
  const styled = pip.document.querySelector('style[data-cheatsheet-styles]').textContent;
  assert.ok(styled.includes('position:fixed') || styled.includes('position: fixed'));
  assert.ok(styled.includes('width:100%') || styled.includes('width: 100%'));
  assert.ok([...pip.document.querySelectorAll('link')].some(node => String(node.href || node.getAttribute('href') || '').includes('request-web.css')));
  assert.strictEqual(panel.querySelector('#cleaning-fee-cheatsheet-error').textContent, '');

  const focuses = pip.__focuses;
  const again = await panel.querySelector('#cleaning-fee-cheatsheet-popout').onclick();
  assert.strictEqual(again, pip);
  assert.ok(pip.__focuses > focuses);
  assert.strictEqual(pipCalls.length, 1);
  const beforeToggle = pip.__focuses;
  toggleCleaningFeeCheatsheet();
  assert.ok(pip.__focuses > beforeToggle);
  assert.strictEqual(document.getElementById('cleaning-fee-cheatsheet'), null);

  const parentQuery = document.querySelector.bind(document);
  const parentGet = document.getElementById.bind(document);
  document.querySelector = sel => {
    if (String(sel).includes('cleaning-fee')) throw new Error('parent querySelector ' + sel);
    return parentQuery(sel);
  };
  document.getElementById = id => {
    if (String(id).includes('cleaning-fee')) throw new Error('parent getElementById ' + id);
    return parentGet(id);
  };
  try {
    const input = panel.querySelector('#cleaning-fee-ledger-file');
    Object.defineProperty(input, 'files', {configurable:true, value:[ledgerFile]});
    assert.strictEqual(panel.querySelector('#cleaning-fee-ledger-file').files[0].name, 'dummy-ledger.csv');
    const apiCalls = [];
    window.api = async payload => {
      apiCalls.push(payload);
      return {ledger_items: dummyItems};
    };
    await panel.querySelector('#cleaning-fee-cheatsheet-show').onclick();
    const shownError = panel.querySelector('#cleaning-fee-cheatsheet-error').textContent;
    assert.strictEqual(shownError, '');
    assert.strictEqual(apiCalls.length, 1);
    assert.strictEqual(apiCalls[0].action, 'cleaning_fees_import_preview');
    assert.strictEqual(apiCalls[0].customer_id, 1);
    assert.strictEqual(apiCalls[0].all_codes, true);
    assert.strictEqual(apiCalls[0].filename, 'dummy-ledger.csv');
    assert.ok(apiCalls[0].file);
    const body = panel.querySelector('#cleaning-fee-cheatsheet-body');
    assert.ok(body.textContent.includes('ワイシャツ'));
    assert.ok(body.textContent.includes('ズボン'));
    assert.ok(body.textContent.includes('300円'));
    assert.ok(body.textContent.includes('40円 / 55円'));
    assert.strictEqual(panel.querySelector('#cleaning-fee-cheatsheet-count').textContent, '2件');
    const filter = panel.querySelector('#cleaning-fee-cheatsheet-filter');
    filter.value = 'ズボン';
    filter.dispatchEvent(new pip.Event('input', {bubbles:true}));
    assert.ok(body.textContent.includes('ズボン'));
    assert.ok(!body.textContent.includes('ワイシャツ'));
    assert.strictEqual(panel.querySelector('#cleaning-fee-cheatsheet-count').textContent, '1 / 2件');
    const locBtn = panel.querySelector('[data-cheatsheet-locations]');
    assert.strictEqual(locBtn.textContent, '確認 (2)');
    locBtn.click();
    assert.ok(panel.querySelector('.cleaning-fee-cheatsheet-location-panel').textContent.includes('十番'));
    assert.ok(panel.querySelector('.cleaning-fee-cheatsheet-location-panel').textContent.includes('二番'));
    panel.querySelector('[data-cheatsheet-locations-close]').click();
    assert.strictEqual(panel.querySelector('.cleaning-fee-cheatsheet-location-panel'), null);
    assert.strictEqual(panel.querySelector('#cleaning-fee-cheatsheet-error').textContent, '');
  } finally {
    document.querySelector = parentQuery;
    document.getElementById = parentGet;
  }
  assert.strictEqual(window.touchCalls, 0);
  assert.strictEqual(window.pendingEditorsCalls, 0);
  assert.strictEqual(leaked, 0);

  pip.close();
  assert.strictEqual(pip.closed, true);
  const back = document.getElementById('cleaning-fee-cheatsheet');
  assert.ok(back);
  assert.strictEqual(back.ownerDocument, document);
  assert.strictEqual(back.hidden, false);
  assert.strictEqual(pip.document.getElementById('cleaning-fee-cheatsheet'), null);
  assert.strictEqual(back.querySelector('#cleaning-fee-ledger-file').files[0].name, 'dummy-ledger.csv');
  back.querySelector('#cleaning-fee-cheatsheet-filter').value = '';
  renderCleaningFeeCheatsheetRows();
  assert.strictEqual(back.querySelector('#cleaning-fee-cheatsheet-count').textContent, '2件');
  assert.ok(back.querySelector('#cleaning-fee-cheatsheet-body').textContent.includes('ワイシャツ'));
  assert.ok(back.querySelector('#cleaning-fee-cheatsheet-body').textContent.includes('ズボン'));

  const openedArgs = [];
  window.documentPictureInPicture = {
    requestWindow() { return Promise.reject(new Error('pip failed')); }
  };
  window.open = (...args) => {
    openedArgs.push(args);
    const popup = window.__makePopup();
    window.__lastPopup = popup;
    return popup;
  };
  const fallback = await openCleaningFeeCheatsheetWindow();
  assert.strictEqual(openedArgs.length, 1);
  assert.deepStrictEqual(openedArgs[0], ['', 'cleaning-fee-cheatsheet', 'popup=yes,width=760,height=560,resizable=yes,scrollbars=yes']);
  assert.strictEqual(document.getElementById('cleaning-fee-cheatsheet'), null);
  assert.strictEqual(fallback.document.getElementById('cleaning-fee-cheatsheet').ownerDocument, fallback.document);
  const focusBefore = fallback.__focuses;
  const same = await openCleaningFeeCheatsheetWindow();
  assert.strictEqual(same, fallback);
  assert.strictEqual(openedArgs.length, 1);
  assert.ok(fallback.__focuses > focusBefore);
  fallback.close();
  assert.ok(document.getElementById('cleaning-fee-cheatsheet'));

  delete window.documentPictureInPicture;
  const plain = await document.getElementById('cleaning-fee-cheatsheet').querySelector('#cleaning-fee-cheatsheet-popout').onclick();
  assert.strictEqual(openedArgs.length, 2);
  assert.strictEqual(openedArgs[1][0], '');
  assert.strictEqual(openedArgs[1][1], 'cleaning-fee-cheatsheet');
  assert.strictEqual(openedArgs[1][2], 'popup=yes,width=760,height=560,resizable=yes,scrollbars=yes');
  plain.close();

  window.open = () => null;
  const blockedPanel = document.getElementById('cleaning-fee-cheatsheet');
  blockedPanel.hidden = false;
  const blocked = await blockedPanel.querySelector('#cleaning-fee-cheatsheet-popout').onclick();
  assert.strictEqual(blocked, null);
  assert.strictEqual(blockedPanel.hidden, false);
  assert.strictEqual(blockedPanel.parentNode, document.body);
  assert.ok(blockedPanel.querySelector('#cleaning-fee-cheatsheet-error').textContent.includes('ポップアップブロック'));

  window.open = () => {
    const popup = window.__makePopup();
    window.__lastPopup = popup;
    return popup;
  };
  const forMode = await openCleaningFeeCheatsheetWindow();
  window.mode = 'order';
  syncCleaningFeeCheatsheetVisibility();
  assert.strictEqual(forMode.closed, true);
  assert.strictEqual(document.getElementById('cleaning-fee-cheatsheet').hidden, true);
  window.mode = 'settings';

  const forAdmin = await openCleaningFeeCheatsheetWindow();
  window.data.isAdmin = false;
  syncCleaningFeeCheatsheetVisibility();
  assert.strictEqual(forAdmin.closed, true);
  assert.strictEqual(document.getElementById('cleaning-fee-cheatsheet').hidden, true);
  window.data.isAdmin = true;

  const forPage = await openCleaningFeeCheatsheetWindow();
  assert.strictEqual(document.getElementById('cleaning-fee-cheatsheet'), null);
  window.dispatchEvent(new window.Event('pagehide'));
  assert.strictEqual(forPage.closed, true);
  assert.ok(document.getElementById('cleaning-fee-cheatsheet'));

  window.mode = 'settings';
  window.data.isAdmin = true;
  const forClose = await openCleaningFeeCheatsheetWindow();
  forClose.document.getElementById('cleaning-fee-cheatsheet').querySelector('#cleaning-fee-cheatsheet-close').click();
  assert.strictEqual(forClose.closed, true);
  const hidden = document.getElementById('cleaning-fee-cheatsheet');
  assert.strictEqual(hidden.hidden, true);
  renderCleaningFeeCheatsheetRows();
  assert.ok(hidden.querySelector('#cleaning-fee-cheatsheet-body').textContent.includes('ワイシャツ'));
  assert.strictEqual(hidden.querySelector('#cleaning-fee-cheatsheet-count').textContent, '2件');
  toggleCleaningFeeCheatsheet();
  assert.strictEqual(hidden.hidden, false);
  assert.strictEqual(window.touchCalls, 0);
  assert.strictEqual(window.pendingEditorsCalls, 0);
  assert.strictEqual(leaked, 0);
  return 'ok';
})();
`;

const scriptEl = window.document.createElement('script');
scriptEl.textContent = slice + '\n' + harness;
window.document.body.appendChild(scriptEl);
if (!window.__popoutResult || typeof window.__popoutResult.then !== 'function') {
  throw new Error('popout harness did not start');
}
window.__popoutResult.then(value => {
  if (value !== 'ok') throw new Error(String(value));
  process.stdout.write('ok\n');
}).catch(error => {
  console.error(error && error.stack || error);
  process.exit(1);
});
