'use strict';
/**
 * 料金変更履歴ポップアップ。ダミーの履歴行だけを使い、実データは読まない。
 */
const fs = require('fs');
const path = require('path');

const js = fs.readFileSync(path.join(__dirname, '..', 'request-web.js'), 'utf8');
const start = js.indexOf('function canViewCleaningFeeHistory');
const end = js.indexOf('function renderCompanyFeeTable');
const gateStart = js.indexOf('function cleaningFeeCheatsheetAffectsFeeDraft');
const gateEnd = js.indexOf('function cleaningFeeCheatsheetAllowed');
const escStart = js.indexOf('const esc=');
const feeStart = js.indexOf('const formatCleaningFee=');
function throughLine(from){
  const nl = js.indexOf('\n', from);
  return js.slice(from, nl < 0 ? js.length : nl);
}
if ([start, end, gateStart, gateEnd, escStart, feeStart].some(i => i < 0) || end <= start || gateEnd <= gateStart) {
  console.error('history popup slice not found');
  process.exit(1);
}

const prelude = `
const byId = {};
function makeEl(){
  let id = '';
  const el = {
    className: '',
    hidden: false,
    textContent: '',
    dataset: {},
    open: false,
    listeners: {},
    _html: '',
    close(){
      if(!this.open) throw new Error('close on closed dialog');
      this.open = false;
    },
    showModal(){
      if(this.open) throw new Error('showModal on open dialog');
      this.open = true;
    },
    addEventListener(type, fn){
      (this.listeners[type] || (this.listeners[type] = [])).push(fn);
    },
    dispatch(type, ev){
      (this.listeners[type] || []).forEach(fn => fn(ev));
    }
  };
  Object.defineProperty(el, 'id', {
    get(){ return id; },
    set(v){
      if(id && byId[id] === el) delete byId[id];
      id = v || '';
      if(id) byId[id] = el;
    }
  });
  Object.defineProperty(el, 'innerHTML', {
    get(){ return el._html; },
    set(v){
      el._html = String(v);
      el.textContent = '';
      const re = /id="([^"]+)"/g;
      let m;
      while((m = re.exec(el._html))){
        if(!byId[m[1]]){
          const child = makeEl();
          child.id = m[1];
        }
      }
    }
  });
  return el;
}
function $(sel){
  const key = String(sel || '');
  const id = key.startsWith('#') ? key.slice(1) : '';
  return byId[id] || null;
}
const document = {createElement(){ return makeEl(); }, body:{append(){}}};
let customerId = 7;
let mode = 'settings';
let data = {isAdmin:false, user:{role:'viewer', manage:0}};
let touches = 0;
const pendingEditors = new Set();
function touch(){ touches++; pendingEditors.add('fee'); }
function cid(){ return customerId; }
let apiResult = {history:[]};
const apiCalls = [];
async function api(body){
  apiCalls.push(JSON.parse(JSON.stringify(body)));
  if(apiResult instanceof Error) throw apiResult;
  return apiResult;
}
`;

const footer = `
return {
  canViewCleaningFeeHistory,
  cleaningFeeHistoryMarkup,
  closeCleaningFeeHistory,
  syncCleaningFeeHistoryDialog,
  openCleaningFeeHistory,
  cleaningFeeCheatsheetAffectsFeeDraft,
  apiCalls,
  pendingEditors,
  get touches(){ return touches; },
  setCustomer(id){ customerId = id; },
  setMode(next){ mode = next; },
  setData(next){ data = next; },
  setApiResult(next){ apiResult = next; },
  el(id){ return byId[id] || null; }
};
`;

const app = new Function(
  "'use strict';\n"
  + throughLine(escStart) + '\n'
  + throughLine(feeStart) + '\n'
  + prelude + '\n'
  + js.slice(start, end) + '\n'
  + js.slice(gateStart, gateEnd) + '\n'
  + footer
)();

function fail(msg){
  console.error(msg);
  process.exit(1);
}
function assert(cond, msg){
  if(!cond) fail(msg);
}

let handlerTouches = 0;
const handlerPending = new Set();
function onSettingsInput(target){
  if(!app.cleaningFeeCheatsheetAffectsFeeDraft(target)) return;
  handlerTouches++;
  handlerPending.add('fee-form');
}

async function main(){
  assert(!app.canViewCleaningFeeHistory({isAdmin:false, user:{role:'viewer'}}), 'viewer');
  assert(!app.canViewCleaningFeeHistory({isAdmin:false, user:{role:'staff', manage:0}}), 'manage 0');
  assert(!app.canViewCleaningFeeHistory({}), 'empty');
  assert(!app.canViewCleaningFeeHistory({user:null}), 'null user');
  assert(app.canViewCleaningFeeHistory({isAdmin:true}), 'admin');
  assert(app.canViewCleaningFeeHistory({isAdmin:false, user:{role:'sales'}}), 'sales');
  assert(app.canViewCleaningFeeHistory({isAdmin:false, user:{role:'owner'}}), 'owner');
  assert(app.canViewCleaningFeeHistory({isAdmin:false, user:{role:'staff', manage:1}}), 'manage');
  assert(!app.canViewCleaningFeeHistory(null), 'current viewer data');

  app.closeCleaningFeeHistory();
  app.syncCleaningFeeHistoryDialog();
  const before = app.apiCalls.length;
  app.setMode('order');
  app.setData({isAdmin:true});
  await app.openCleaningFeeHistory();
  app.setMode('settings');
  app.setCustomer(0);
  await app.openCleaningFeeHistory();
  app.setCustomer(42);
  app.setData({isAdmin:false, user:{role:'staff', manage:0}});
  await app.openCleaningFeeHistory();
  assert(app.apiCalls.length === before, 'hidden roles must not fetch history');
  assert(!app.el('cleaning-fee-history-dialog'), 'dialog stays unopened without permission');

  app.setData({isAdmin:false, user:{role:'sales'}});
  app.setApiResult({history:[]});
  await app.openCleaningFeeHistory();
  assert(app.apiCalls.at(-1).action === 'cleaning_fees_history', 'action');
  assert(app.apiCalls.at(-1).customer_id === 42, 'customer');
  assert(app.el('cleaning-fee-history-body').innerHTML.includes('まだ変更履歴はありません。'), 'empty copy');
  assert(!app.el('cleaning-fee-history-body').innerHTML.includes('<table'), 'empty has no table');
  assert(app.el('cleaning-fee-history-dialog').innerHTML.includes('料金の変更履歴'), 'title');
  assert(app.el('cleaning-fee-history-dialog').innerHTML.includes('>閉じる</button>'), 'close button');
  assert(app.el('cleaning-fee-history-dialog').open, 'dialog open');
  await app.openCleaningFeeHistory();

  app.setApiResult({});
  await app.openCleaningFeeHistory();
  assert(app.el('cleaning-fee-history-body').innerHTML.includes('まだ変更履歴はありません。'), 'missing history');

  app.setApiResult({history:[
    {at:'2026-12-13 09:00', actor:'山田 <A> & "係"', department_name:'本社', contract_name:'リース契約', product_label:'ワイシャツ', old_fee:null, new_fee:800},
    {at:'', actor:'', department_name:'', contract_name:'', product_label:''}
  ]});
  await app.openCleaningFeeHistory();
  const html = app.el('cleaning-fee-history-body').innerHTML;
  assert(html.includes('<th>日時</th><th>担当</th><th>契約</th><th>商品</th><th>変更</th>'), 'columns');
  assert(html.includes('2026-12-13 09:00'), 'at');
  assert(html.includes('山田 &lt;A&gt; &amp; &quot;係&quot;'), 'actor escaped');
  assert(html.includes('本社 / リース契約'), 'contract');
  assert(html.includes('ワイシャツ'), 'product');
  assert(html.includes('未設定 → 800円'), 'change');
  assert((html.match(/<tr><td>/g) || []).length === 2, 'two dummy rows');
  assert(!html.includes('<h4>'), 'no inline heading');
  assert(app.touches === 0 && app.pendingEditors.size === 0, 'fetch must not dirty the draft');

  const box = app.el('cleaning-fee-history-dialog');
  const closeBtn = app.el('cleaning-fee-history-close');
  box.dispatch('click', {target:closeBtn, stopPropagation(){}});
  assert(box.open, 'inside click stays open');
  closeBtn.dispatch('click', {stopPropagation(){}});
  assert(!box.open, 'close button');
  await app.openCleaningFeeHistory();
  box.dispatch('click', {target:box, stopPropagation(){}});
  assert(!box.open, 'backdrop');
  await app.openCleaningFeeHistory();
  box.dispatch('keydown', {key:'Enter', stopPropagation(){}});
  assert(box.open, 'other key');
  box.dispatch('keydown', {key:'Escape', stopPropagation(){}});
  assert(!box.open, 'escape');
  let prevented = false;
  box.dispatch('cancel', {preventDefault(){ prevented = true; }, stopPropagation(){}});
  assert(prevented && !box.open, 'cancel after escape does not close twice');
  await app.openCleaningFeeHistory();
  prevented = false;
  box.dispatch('cancel', {preventDefault(){ prevented = true; }, stopPropagation(){}});
  assert(prevented && !box.open, 'cancel closes');

  await app.openCleaningFeeHistory();
  box.dispatch('input', {stopPropagation(){}});
  box.dispatch('change', {stopPropagation(){}});
  assert(app.touches === 0 && app.pendingEditors.size === 0, 'popup events skip touch');
  onSettingsInput({id:'cleaning-fee-history-close', closest(sel){ return sel === '#cleaning-fee-history-dialog' ? {} : null; }});
  assert(handlerTouches === 0 && handlerPending.size === 0, 'dialog target skips the settings handler');
  onSettingsInput({id:'fee', closest(){ return null; }});
  assert(handlerTouches === 1 && handlerPending.has('fee-form'), 'fee input still marks unsaved');
  assert(app.touches === 0 && app.pendingEditors.size === 0, 'popup still has not called touch');

  app.syncCleaningFeeHistoryDialog();
  assert(box.open, 'same customer on settings stays open');
  app.setCustomer(99);
  app.syncCleaningFeeHistoryDialog();
  assert(!box.open, 'customer switch closes');
  app.setCustomer(42);
  await app.openCleaningFeeHistory();
  app.setMode('organization');
  app.syncCleaningFeeHistoryDialog();
  assert(!box.open, 'leaving settings closes');

  app.setMode('settings');
  app.setData({isAdmin:true, user:{role:'owner'}});
  let release;
  app.setApiResult(new Promise(resolve => { release = resolve; }));
  const pendingOpen = app.openCleaningFeeHistory();
  assert(app.el('cleaning-fee-history-body').textContent === '読み込み中…', 'loading');
  assert(box.open, 'opens before the response');
  app.setCustomer(7);
  app.syncCleaningFeeHistoryDialog();
  assert(!box.open, 'switch while loading closes');
  release({history:[{at:'later', actor:'遅延', department_name:'本社', contract_name:'契約', product_label:'商品', old_fee_label:'未設定', new_fee_label:'1円'}]});
  await pendingOpen;
  assert(!box.open, 'late response stays closed');
  assert(!app.el('cleaning-fee-history-body').innerHTML.includes('遅延'), 'late response is not shown');
  assert(app.apiCalls.at(-1).customer_id === 42, 'request used the customer that was open');

  app.setCustomer(42);
  app.setApiResult(new Error('見られません <x>'));
  await app.openCleaningFeeHistory();
  assert(app.el('cleaning-fee-history-body').innerHTML.includes('見られません &lt;x&gt;'), 'error escaped');
  assert(app.touches === 0 && app.pendingEditors.size === 0, 'error must not call touch');
  process.stdout.write('ok');
}

main().catch(err => {
  console.error(err);
  process.exit(1);
});
