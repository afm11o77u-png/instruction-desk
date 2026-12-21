'use strict';
const fs = require('fs');
const path = require('path');
const assert = require('assert');
const {JSDOM} = require('jsdom');

const root = path.resolve(__dirname, '..');
const source = fs.readFileSync(path.join(root, 'repair.js'), 'utf8');

function boot() {
  const dom = new JSDOM('<!doctype html><html><body></body></html>', {url: 'http://127.0.0.1/', runScripts: 'dangerously'});
  const window = dom.window;
  window.currentUser = {id: 1, role: 'owner', name: '主'};
  window.esc = (value) => String(value ?? '');
  window.calls = [];
  window.confirmText = '';
  window.confirmResult = true;
  window.confirm = (message) => {
    window.confirmText = message;
    return window.confirmResult;
  };
  window.fileToBase64 = async () => 'QUJD';
  window.api = async (url, data) => {
    window.calls.push({url, data});
    if (url === '/api/migration/rental-customers') {
      return {customers: [{id: 1, name: '会社A', wearers: 2, units: 3, displayNames: 1}]};
    }
    if (url === '/api/migration/rental-inspect') {
      return {
        customerName: '会社A',
        sourceCustomerName: '自宅の会社A',
        incoming: {wearers: 2, units: 3, loans: 1, events: 4, displayNames: 2},
        current: {wearers: 1, units: 0, loans: 0, events: 1, displayNames: 1},
        unmatchedContracts: 1,
        skippedLoans: 0,
      };
    }
    if (url === '/api/migration/rental-restore') {
      return {customerName: '会社A', safetyBackup: ['pre-rental-customer-1-test.sqlite3']};
    }
    throw new Error('unexpected api ' + url);
  };
  window.fetch = async (url) => {
    window.calls.push({url});
    return {
      ok: true,
      blob: async () => new window.Blob(['zip']),
      headers: {get: () => 'attachment; filename="rental-customer-1-20261222-071800.zip"'},
      json: async () => ({}),
    };
  };
  window.URL.createObjectURL = () => 'blob:rental';
  window.URL.revokeObjectURL = () => {};
  window.HTMLAnchorElement.prototype.click = function click() {
    window.downloaded = this.download;
  };
  const script = window.document.createElement('script');
  script.textContent = source;
  window.document.body.appendChild(script);
  return window;
}

async function settle() {
  await new Promise((resolve) => setTimeout(resolve, 30));
}

(async () => {
  const window = boot();
  const document = window.document;
  window.openSplitBackup();
  const table = document.querySelector('table.splittable');
  const block = document.querySelector('#rental-customer-backup');
  assert.ok(table, 'split table missing');
  assert.ok(block, 'rental block missing');
  assert.ok(table.compareDocumentPosition(block) & window.Node.DOCUMENT_POSITION_FOLLOWING, 'rental block is not under the table');
  assert.equal(document.querySelector('#rental-export').textContent, '選択した顧客を抽出（ZIP）');
  assert.equal(document.querySelector('#rental-import').textContent, 'ZIPから取り込み');
  await settle();
  const option = document.querySelector('#rental-customer option');
  assert.equal(option.value, '1');
  assert.match(option.textContent, /会社A/);
  assert.match(option.textContent, /着用者2/);
  assert.match(option.textContent, /個体3/);

  document.querySelector('#rental-export').click();
  await settle();
  assert.ok(window.calls.some((call) => call.url === '/api/migration/rental-export?customer_id=1'));
  assert.match(document.querySelector('#repair-message').textContent, /rental-customer-1-20261222-071800\.zip/);

  window.calls.length = 0;
  await window.restoreRentalCustomer({name: 'rental-customer-1.zip'});
  assert.match(window.confirmText, /会社A/);
  assert.match(window.confirmText, /自宅の会社A/);
  assert.match(window.confirmText, /着用者：2件（現在 1件）/);
  assert.match(window.confirmText, /個体：3件（現在 0件）/);
  assert.match(window.confirmText, /会社専用表示名：2件（現在 1件）/);
  assert.match(window.confirmText, /未一致の契約：1件/);
  const restoreCall = window.calls.find((call) => call.url === '/api/migration/rental-restore');
  assert.ok(restoreCall, 'restore was not called');
  assert.equal(restoreCall.data.confirm, true);
  assert.match(document.querySelector('#repair-message').textContent, /pre-rental-customer-1-test\.sqlite3/);

  window.confirmResult = false;
  window.calls.length = 0;
  await window.restoreRentalCustomer({name: 'rental-customer-1.zip'});
  assert.equal(window.calls.some((call) => call.url === '/api/migration/rental-restore'), false);
  console.log('rental backup ui ok');
  process.exit(0);
})().catch((error) => {
  console.error(error);
  process.exit(1);
});
