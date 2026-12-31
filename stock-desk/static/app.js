const $=(s,r=document)=>r.querySelector(s)
const state={section:'list',setupTab:'customers',mode:'stock',tab:'list',q:'',openingListQ:'',moveQ:'',moveMode:'in',moveTargets:null,moveDraft:{},moveDirty:false,period:{from:'',to:'',customerId:'',productId:'',size:'',spec:'',locationId:'',condition:'',group:'detail'},periodResult:null,history:{from:'',to:'',customerId:'',productId:'',kind:'',condition:'',locationId:'',page:1,pageSize:50},historyResult:null,poQ:'',poStatus:'',poList:null,stopped:false,productSupplierId:'',productCategoryFilter:'',productSort:'',productLimit:200,openingLimit:200,data:null,stock:null,openings:null,stockLotLimit:200,stockPinCode:'',filters:{group:'lot',customerId:'',productId:'',size:'',spec:'',locationId:'',condition:'',stockFilter:''},token:'',opening:{condition:'new'},stockRegisterKind:'opening',openingDirty:false,openingHandleForm:null,editDirty:false,legacyCsv:null}
const CONDITION_OPTS=[['new','新品'],['used','中古']]
function conditionLabel(code){return code==='used'?'中古':code==='new'?'新品':(code?'未設定':'新品')}
function conditionQtyText(r){
  const n=r.qtyNew!=null?r.qtyNew:(r.condition==='new'?r.qty:0)
  const u=r.qtyUsed!=null?r.qtyUsed:(r.condition==='used'?r.qty:0)
  const t=r.qty!=null?r.qty:(Number(n)||0)+(Number(u)||0)
  return `新品${num(n)}枚／中古${num(u)}枚／合計${num(t)}枚`
}
function conditionSelectHtml(id,value,opts){
  const cur=value||'new'
  const allowAll=opts&&opts.allowAll
  const all=allowAll?`<option value="" ${cur===''?'selected':''}>すべて</option>`:''
  return `<select id="${id}" aria-label="状態">${all}${CONDITION_OPTS.map(([v,l])=>`<option value="${v}" ${cur===v?'selected':''}>${l}</option>`).join('')}</select>`
}
const STOCK_SECTIONS=new Set(['list','history','setup','period','orders','stocktake','close','qrread'])
/** Legacy ?section=move / 保存済みURL → 在庫一覧へ案内 */
let moveRedirectNotice=false
function normalizeSection(section){
  if(section==='move'){moveRedirectNotice=true;return 'list'}
  return STOCK_SECTIONS.has(section)?section:'list'
}
function stockCanWrite(){return !(state.data&&state.data.canWrite===false)}
function stockCanHold(){return !!(state.data&&state.data.canHoldStock)}
function stockIsOwner(){return !!(state.data&&state.data.isOwner)}
function monthStartISO(d=new Date()){return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-01`}
function todayISO(d=new Date()){return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`}
function prevMonthBounds(d=new Date()){
  const first=new Date(d.getFullYear(),d.getMonth(),1)
  const prevEnd=new Date(first.getTime()-86400000)
  const prevStart=new Date(prevEnd.getFullYear(),prevEnd.getMonth(),1)
  const iso=x=>`${x.getFullYear()}-${String(x.getMonth()+1).padStart(2,'0')}-${String(x.getDate()).padStart(2,'0')}`
  return {from:iso(prevStart),to:iso(prevEnd)}
}
function ensurePeriodDefaults(){
  if(!state.period.from)state.period.from=monthStartISO()
  if(!state.period.to)state.period.to=todayISO()
}
function ensureHistoryDefaults(){
  if(!state.history.from)state.history.from=monthStartISO()
  if(!state.history.to)state.history.to=todayISO()
  if(!state.history.page)state.history.page=1
  if(!state.history.pageSize)state.history.pageSize=50
}
const SETUP_TABS=[['customers','顧客'],['suppliers','仕入先'],['products','商品'],['locations','保管場所'],['opening','初期在庫']]
const SETUP_TAB_IDS=new Set(SETUP_TABS.map(([id])=>id))
const SETUP_TAB_LABEL=Object.fromEntries(SETUP_TABS)
const SETUP_TAB_KEY='stock-desk:setup-tab'
const SIZE_SCHEMES={
  letter:{id:'letter',label:'アルファベット',sizes:['S','M','L','LL','2L','3L','4L','SS','フリー']},
  gou:{id:'gou',label:'号数',sizes:['5号','7号','9号','11号','13号','15号','17号','19号','21号']},
  waist:{id:'waist',label:'ウエスト',sizes:['70','73','76','79','82','85','88','91','95','100','105','110','115','120','125']}
}
function isGouSize(label){return /^\d+号$/.test(String(label||''))}
function isWaistPresetSize(label){return SIZE_SCHEMES.waist.sizes.includes(String(label||''))}
function isPureDigitSize(label){return /^\d+$/.test(String(label||''))}
/** Exact-label duplicate only. 「70」と「W70」は別サイズのまま（一括変換しない）。 */
function sizeLabelAlreadySelected(sizes,label){
  return (sizes||[]).includes(String(label||'').trim())
}
function compareDigitSizeLabels(a,b){
  const na=isPureDigitSize(a)?Number(a):NaN
  const nb=isPureDigitSize(b)?Number(b):NaN
  const da=!Number.isNaN(na),db=!Number.isNaN(nb)
  if(da&&db)return na-nb
  if(da)return -1
  if(db)return 1
  return String(a).localeCompare(String(b),'ja')
}
function shownSizeChips(schemeId,selected){
  const scheme=SIZE_SCHEMES[schemeId]||SIZE_SCHEMES.letter
  const preset=scheme.sizes
  const kept=(selected||[]).filter(s=>!preset.includes(s))
  if(schemeId==='waist'){
    // プリセット＋カスタムを数値順。W70 など非数字は数字の後ろ。
    return [...new Set([...preset,...kept])].sort(compareDigitSizeLabels)
  }
  return [...preset,...kept]
}
function detectSizeScheme(sizes){
  const list=sizes||[]
  const gou=list.filter(isGouSize).length
  const waist=list.filter(isWaistPresetSize).length
  const letter=list.filter(s=>SIZE_SCHEMES.letter.sizes.includes(s)).length
  if(waist>0&&waist>=gou&&waist>=letter)return 'waist'
  if(gou>letter)return 'gou'
  return 'letter'
}
function sizeSchemeHint(schemeId){
  if(schemeId==='gou')return '号数サイズをまとめて選びます。表記を切り替えても、すでに選んだサイズはそのまま残ります。'
  if(schemeId==='waist')return 'ウエストサイズをまとめて選びます。表記を切り替えても、すでに選んだサイズはそのまま残ります。'
  return 'アルファベットサイズをまとめて選びます。LLと2Lは別のサイズです。表記を切り替えても、すでに選んだサイズはそのまま残ります。'
}
function sizeSchemePlaceholder(schemeId){
  if(schemeId==='gou')return '例：10号'
  if(schemeId==='waist')return '例：72'
  return '例：150'
}
const PRODUCT_SUPPLIER_KEY='stock-desk:product-supplier-filter'
const PRODUCT_SORT_KEY='stock-desk:product-list-sort'
const PRODUCT_SORT_DEFAULT='codeAsc'
const PRODUCT_SORT_OPTIONS=[
  ['codeAsc','品番順（昇順）'],
  ['codeDesc','品番順（降順）'],
  ['nameAsc','商品名順（昇順）'],
  ['nameDesc','商品名順（降順）'],
  ['idAsc','商品ID順（昇順）'],
  ['idDesc','商品ID順（降順）'],
]
function esc(s){return String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
function loadProductSupplierFilter(){
  try{return localStorage.getItem(PRODUCT_SUPPLIER_KEY)||''}catch(_){return ''}
}
function saveProductSupplierFilter(value){
  try{
    if(value)localStorage.setItem(PRODUCT_SUPPLIER_KEY,value)
    else localStorage.removeItem(PRODUCT_SUPPLIER_KEY)
  }catch(_){}
}
function loadProductSort(){
  try{
    const stored=localStorage.getItem(PRODUCT_SORT_KEY)
    if(PRODUCT_SORT_OPTIONS.some(([id])=>id===stored))return stored
  }catch(_){}
  return PRODUCT_SORT_DEFAULT
}
function saveProductSort(value){
  try{localStorage.setItem(PRODUCT_SORT_KEY,value||PRODUCT_SORT_DEFAULT)}catch(_){}
}
function resolveProductSort(){
  const stored=state.productSort||loadProductSort()
  const ok=PRODUCT_SORT_OPTIONS.some(([id])=>id===stored)
  const next=ok?stored:PRODUCT_SORT_DEFAULT
  state.productSort=next
  return next
}
function isBlankProductCode(code){
  return !String(code??'').trim()
}
/** 顧客名順（サーバーの customer_sort_key: 先頭の（株）・㈱・株式会社などを除いた名前。同順は名前・ID）。 */
function customersBySortKey(list){
  const cmp=(x,y)=>x<y?-1:x>y?1:0
  return (list||[]).slice().sort((a,b)=>cmp(a.sortKey??a.name??'',b.sortKey??b.name??'')||cmp(a.name||'',b.name||'')||Number(a.id)-Number(b.id))
}
function compareProductIds(a,b){
  return Number(a.id)-Number(b.id)
}
/** 品番の自然順（数値部分を数として比較。A1→A2→A10）。空品番は呼び出し側で末尾固定。 */
function compareProductCodesNatural(a,b){
  return String(a).localeCompare(String(b),'ja',{numeric:true})
}
function compareProductNamesJa(a,b){
  return String(a||'').localeCompare(String(b||''),'ja')
}
function compareProductRows(a,b,sortKey){
  const key=sortKey||PRODUCT_SORT_DEFAULT
  if(key==='idAsc')return compareProductIds(a,b)
  if(key==='idDesc')return compareProductIds(b,a)
  if(key==='codeAsc'||key==='codeDesc'){
    const dir=key==='codeAsc'?1:-1
    const aBlank=isBlankProductCode(a.code)
    const bBlank=isBlankProductCode(b.code)
    if(aBlank&&bBlank)return compareProductIds(a,b)
    if(aBlank)return 1
    if(bBlank)return -1
    const cmp=compareProductCodesNatural(a.code,b.code)
    if(cmp)return cmp*dir
    return compareProductIds(a,b)
  }
  if(key==='nameAsc'||key==='nameDesc'){
    const dir=key==='nameAsc'?1:-1
    const cmp=compareProductNamesJa(a.name,b.name)
    if(cmp)return cmp*dir
    return compareProductIds(a,b)
  }
  return compareProductIds(a,b)
}
function sortProductRows(rows,sortKey){
  return rows.slice().sort((a,b)=>compareProductRows(a,b,sortKey||resolveProductSort()))
}
function productSuppliersWithItems(){
  const ids=new Set()
  ;(state.data.products||[]).forEach(p=>{
    if(p.mergedIntoId)return
    if(p.supplierId!=null)ids.add(p.supplierId)
    ;(p.subSupplierIds||[]).forEach(id=>ids.add(id))
  })
  return state.data.suppliers.filter(s=>ids.has(s.id)).slice().sort((a,b)=>String(a.name).localeCompare(String(b.name),'ja'))
}
function productMatchesSupplierFilter(p,supplierId){
  if(!supplierId)return true
  if(String(p.supplierId)===String(supplierId))return true
  return (p.subSupplierIds||[]).some(id=>String(id)===String(supplierId))
}
function isLiveProduct(p){
  return p&&!p.mergedIntoId
}
function resolveProductSupplierFilter(){
  const stored=state.productSupplierId||loadProductSupplierFilter()
  if(!stored)return ''
  const ok=productSuppliersWithItems().some(s=>String(s.id)===String(stored))
  const next=ok?String(stored):''
  state.productSupplierId=next
  if(!ok)saveProductSupplierFilter('')
  return next
}
function periodInAmount(r){const p=Number(r.costPendingInboundQty||0);return r.inboundAmount==null?'原価未確定':yen(r.inboundAmount)+(p?`<span class="sub">原価未確定 ${num(p)}枚</span>`:'')}
function yen(n){if(n==null||n==='')return '原価未確定';return Number(n).toLocaleString('ja-JP')+'円'}
function num(n){return Number(n).toLocaleString('ja-JP')}
function stockAmountText(row){
  if(row&&(row.costPending||row.amount==null)&&Number(row.qty)<0)return '原価未確定'
  if(row&&row.costPending&&row.amount==null)return '原価未確定'
  if(row&&row.amount==null)return '原価未確定'
  return yen(row&&row.amount!=null?row.amount:0)
}
function stockQtyClass(row){
  const q=Number(row&&row.qty)
  if(q<0||row&&row.isShortage)return 'qty is-shortage'
  if(q===0)return 'qty is-zero-stock'
  return 'qty'
}
function stockRowClass(row){
  const q=Number(row&&row.qty)
  if(q<0||row&&row.isShortage)return 'is-shortage'
  if(q===0)return 'is-zero-stock'
  return ''
}
/** 在庫一覧行 → 入出庫ダイアログ用ターゲット（検索し直させない） */
function targetFromStockRow(row,conditionOverride){
  if(!row)return null
  const condition=conditionOverride||row.condition||(row.conditionMixed?null:'new')
  return {
    customerProductId:row.customerProductId,
    customerId:row.customerId,
    customerName:row.customerName,
    productId:row.productId,
    code:row.code,
    productName:row.productName,
    color:row.color,
    embroidery:row.embroidery,
    embroideryLabel:row.embroideryLabel,
    size:row.size,
    locationId:row.locationId,
    locationLabel:row.locationLabel||row.shelfLabel,
    condition:condition,
    conditionLabel:condition?conditionLabel(condition):(row.conditionLabel||''),
    conditionMixed:!!row.conditionMixed,
    conditions:row.conditions||[],
    qty:row.qty,
    amount:row.amount,
  }
}
function stockRowMatchKey(row){
  return [
    row.id!=null?'lot:'+row.id:'grp',
    row.customerProductId??'',
    row.size??'',
    row.locationId??'',
    row.conditionMixed?'mix':(row.condition==null?'':String(row.condition)),
    row.embroidery??'',
    row.productId??''
  ].join('\u001f')
}
function stockActionAttrs(row,{lotId}={}){
  const cp=row.customerProductId!=null?row.customerProductId:''
  const size=esc(row.size||'')
  const loc=row.locationId!=null?row.locationId:''
  const cond=row.conditionMixed?'':esc(row.condition||'new')
  const mixed=row.conditionMixed?'1':'0'
  const lot=lotId!=null?` data-lot="${lotId}"`:''
  const key=esc(stockRowMatchKey(row))
  const qrKnown=row.condition==='new'||row.condition==='used'||row.condition===''
  const qr=qrKnown?` data-qr-condition="${esc(row.condition)}"`:' data-qr-missing="1"'
  return {cp,size,loc,cond,mixed,lot,key,qr}
}
function stockOpMenuItemsHtml(row,{lotId}={}){
  const a=stockActionAttrs(row,{lotId})
  return `<button type="button" class="primary stock-row-btn" role="menuitem" data-stock-in="${a.cp}" data-size="${a.size}" data-location="${a.loc}" data-condition="${a.cond}" data-mixed="${a.mixed}" data-row-key="${a.key}"${a.lot}>入庫</button><button type="button" class="stock-row-btn" role="menuitem" data-stock-out="${a.cp}" data-size="${a.size}" data-location="${a.loc}" data-condition="${a.cond}" data-mixed="${a.mixed}" data-row-key="${a.key}"${a.lot}>出庫</button><button type="button" class="stock-row-btn" role="menuitem" data-stock-qr="${a.cp}" data-size="${a.size}" data-location="${a.loc}" data-condition="${a.cond}" data-mixed="${a.mixed}" data-row-key="${a.key}"${a.qr}${a.lot}>QR表示</button>`
}
function stockActionButtonsHtml(row,{lotId}={}){
  if(!stockCanWrite())return '—'
  const a=stockActionAttrs(row,{lotId})
  return `<span class="stock-row-actions"><button type="button" class="stock-row-btn" aria-haspopup="menu" aria-expanded="false" data-stock-op="${a.cp}" data-size="${a.size}" data-location="${a.loc}" data-condition="${a.cond}" data-mixed="${a.mixed}" data-row-key="${a.key}"${a.qr}${a.lot}>操作</button> <button type="button" class="quiet" data-stock-order="${a.cp}" data-size="${a.size}" data-location="${a.loc}" data-condition="${a.cond}" data-mixed="${a.mixed}" data-row-key="${a.key}"${a.lot}>発注</button></span>`
}
async function pickConditionIfNeeded(target,actionLabel){
  if(!target)return null
  if(target.condition&&!target.conditionMixed)return target
  const options=(target.conditions&&target.conditions.length)?target.conditions:['new','used']
  const dlg=$('#dialog')
  return await new Promise(resolve=>{
    dlg.innerHTML=`<div class="dialoghead"><h2>${esc(actionLabel)}する状態</h2><button type="button" id="closeCond" class="quiet">閉じる</button></div>
      <div class="dialogbody"><p>この行は新品と中古が混在しています。操作する状態を選んでください。</p>
      <div class="grid">${options.map(c=>`<button type="button" class="primary" data-pick-cond="${esc(c)}">${esc(conditionLabel(c))}</button>`).join('')}</div></div>
      <div class="dialogactions"><button type="button" id="cancelCond">やめる</button></div>`
    if(!dlg.open)dlg.showModal()
    const done=v=>{dlg.close();dlg.innerHTML='';resolve(v)}
    $('#closeCond').onclick=()=>done(null)
    $('#cancelCond').onclick=()=>done(null)
    dlg.querySelectorAll('[data-pick-cond]').forEach(b=>b.onclick=()=>{
      done({...target,condition:b.dataset.pickCond,conditionLabel:conditionLabel(b.dataset.pickCond),conditionMixed:false})
    })
  })
}
// stock-list-return:start
const STOCK_LIST_RETURN_KEY='stock-desk:stock-list-return'
let stockListReturnBusy=false
let stockListReturnView=null
let stockSectionNavigating=false
let stockOrderAbandonSuppressed=false
function stockListReturnKeepsOnSection(section){
  return section==='list'||section==='orders'
}
function stockListCssEscape(value){
  const s=String(value||'')
  if(typeof CSS!=='undefined'&&CSS.escape)return CSS.escape(s)
  return s.replace(/["\\]/g,'\\$&')
}
function stockListScrollWraps(){
  return [...document.querySelectorAll('#main .tablewrap, #main .list-stage, #stockbody')]
}
function stockListWrapKey(el,i){
  if(el.id)return '#'+el.id
  if(el.classList.contains('tablewrap'))return '.tablewrap:'+i
  if(el.classList.contains('list-stage'))return '.list-stage:'+i
  return 'wrap:'+i
}
function stockListScrollSnapshot(){
  const wraps=stockListScrollWraps()
  return {
    x:window.scrollX||0,
    y:window.scrollY||document.documentElement.scrollTop||document.body.scrollTop||0,
    main:($('#main')&&$('#main').scrollTop)||0,
    wraps:wraps.map((el,i)=>({key:stockListWrapKey(el,i),top:el.scrollTop||0,left:el.scrollLeft||0}))
  }
}
function captureStockListOpenDetails(){
  return [...document.querySelectorAll('#main details')].map((el,i)=>{
    const row=el.closest('tr, article.dm-card, article.product-stock-group, .dm-group')
    const btn=row&&row.querySelector('[data-row-key]')
    const summary=el.querySelector('summary')
    return {i,open:!!el.open,cls:el.className||'',key:btn?btn.dataset.rowKey:'',summary:summary?summary.textContent:''}
  }).filter(item=>item.open)
}
function captureStockListReturnState(){
  const f=state.filters||{}
  const openBtn=document.querySelector('[data-stock-op][aria-expanded="true"]')
  const openRow=document.querySelector('.is-op-target [data-row-key]')
  return {
    fromList:true,
    completed:false,
    filters:{
      group:f.group||'lot',
      customerId:f.customerId||'',
      productId:f.productId||'',
      size:f.size||'',
      spec:f.spec||'',
      locationId:f.locationId||'',
      condition:f.condition||'',
      stockFilter:f.stockFilter||''
    },
    stockLotLimit:state.stockLotLimit,
    stockGroupLimit:state.stockGroupLimit,
    stockGroupKey:state.stockGroupKey||'',
    stockPinCode:state.stockPinCode||'',
    customerQuery:($('#fCustomer')||{}).value||'',
    productQuery:($('#fProduct')||{}).value||'',
    openRowKey:(openBtn&&openBtn.dataset.rowKey)||(openRow&&openRow.dataset.rowKey)||'',
    details:captureStockListOpenDetails(),
    scroll:stockListScrollSnapshot()
  }
}
function readStockListReturnState(){
  try{
    const raw=sessionStorage.getItem(STOCK_LIST_RETURN_KEY)
    if(!raw)return null
    const snap=JSON.parse(raw)
    return snap&&snap.fromList?snap:null
  }catch(_){return null}
}
function writeStockListReturnState(snap){
  try{
    if(!snap)sessionStorage.removeItem(STOCK_LIST_RETURN_KEY)
    else sessionStorage.setItem(STOCK_LIST_RETURN_KEY,JSON.stringify(snap))
  }catch(_){}
}
function saveStockListReturnState(){
  stockOrderAbandonSuppressed=false
  const snap=captureStockListReturnState()
  writeStockListReturnState(snap)
  return snap
}
function clearStockListReturnState(){
  writeStockListReturnState(null)
  stockListReturnView=null
}
function beginStockListReturnLeave(next){
  if(stockListReturnKeepsOnSection(next))return false
  stockOrderAbandonSuppressed=true
  return true
}
function finishStockListReturnLeave(left){
  if(left)clearStockListReturnState()
}
function cancelStockListReturnLeave(left){
  if(left)stockOrderAbandonSuppressed=false
}
function stockOrderCameFromList(){
  const snap=readStockListReturnState()
  return !!(snap&&snap.fromList&&!snap.completed)
}
function markStockOrderCompleted(){
  clearStockListReturnState()
}
function applyStockListReturnState(snap){
  if(!snap||!snap.filters)return
  state.filters=Object.assign({},state.filters,snap.filters)
  if(snap.stockLotLimit!=null)state.stockLotLimit=snap.stockLotLimit
  if(snap.stockGroupLimit!=null)state.stockGroupLimit=snap.stockGroupLimit
  if(snap.stockGroupKey!=null)state.stockGroupKey=snap.stockGroupKey
  if(snap.stockPinCode!=null)state.stockPinCode=snap.stockPinCode
  stockListReturnView=snap
}
function maybeApplyStockListReturnOnList(){
  if(state.section!=='list'&&state.tab!=='list')return
  const snap=readStockListReturnState()
  if(snap&&snap.fromList&&!snap.completed)applyStockListReturnState(snap)
}
function restoreStockListReturnView(){
  const snap=stockListReturnView
  if(!snap)return
  const apply=()=>{
    if($('#fCustomer')&&snap.customerQuery)$('#fCustomer').value=snap.customerQuery
    if($('#fProduct')&&snap.productQuery)$('#fProduct').value=snap.productQuery
    const details=[...document.querySelectorAll('#main details')]
    ;(snap.details||[]).forEach(item=>{
      let el=null
      if(item.key){
        const btn=document.querySelector('[data-row-key="'+stockListCssEscape(item.key)+'"]')
        const row=btn&&btn.closest('tr, article')
        if(row)el=[...row.querySelectorAll('details')].find(d=>(d.className||'')===item.cls)||row.querySelector('details')
      }
      if(!el&&item.summary)el=details.find(d=>{
        const summary=d.querySelector('summary')
        return summary&&summary.textContent===item.summary&&(d.className||'')===item.cls
      })
      if(!el)el=details[item.i]
      if(el)el.open=true
    })
    if(snap.openRowKey){
      const btn=document.querySelector('[data-row-key="'+stockListCssEscape(snap.openRowKey)+'"]')
      const row=btn&&btn.closest('tr, article.dm-card')
      if(row)row.classList.add('is-op-target')
    }
    const sc=snap.scroll||{}
    window.scrollTo(sc.x||0,sc.y||0)
    if($('#main'))$('#main').scrollTop=sc.main||0
    const wraps=stockListScrollWraps()
    ;(sc.wraps||[]).forEach((pos,i)=>{
      if(!pos)return
      const el=wraps.find((node,idx)=>stockListWrapKey(node,idx)===pos.key)||wraps[i]
      if(!el)return
      el.scrollTop=pos.top||0
      el.scrollLeft=pos.left||0
    })
  }
  apply()
  if(typeof requestAnimationFrame==='function')requestAnimationFrame(apply)
}
function finishStockListReturnIfNeeded(){
  if(!stockListReturnView)return
  restoreStockListReturnView()
  clearStockListReturnState()
}
async function returnToStockListIfOrderAbandoned(){
  if(stockListReturnBusy||stockSectionNavigating||stockOrderAbandonSuppressed)return false
  if(state.section!=='orders')return false
  if(!stockOrderCameFromList())return false
  stockListReturnBusy=true
  try{
    const historyHost=(()=>{try{if(window.parent&&window.parent!==window&&window.parent.DeskHistory)return window.parent.DeskHistory}catch(_){}return window.DeskHistory})()
    if(historyHost&&typeof historyHost.waitDialogHistoryIdle==='function')await historyHost.waitDialogHistoryIdle()
    if(state.section!=='orders'||!stockOrderCameFromList())return false
    return await setStockSection('list',{replaceHistory:true})
  }
  finally{stockListReturnBusy=false}
}
// stock-list-return:end
// 在庫一覧の行「発注」: 発注へ移動し、顧客・通常仕入先・商品（行のサイズ）を入れた新規発注書を開く
async function openOrderFromStockRow(row){
  if(!stockCanWrite()||typeof PurchaseOrders==='undefined')return
  const product=((state.data&&state.data.products)||[]).find(p=>String(p.id)===String(row.productId))
  saveStockListReturnState()
  if(!(await setStockSection('orders'))){
    clearStockListReturnState()
    return
  }
  PurchaseOrders.openEditor(null,{customerId:row.customerId,supplierId:product&&product.supplierId||null,customerProductId:row.customerProductId,size:row.size||''})
  if(product&&!product.supplierId)toast('通常仕入先が未設定です')
}
function stockOpTargetEl(btn){
  return btn&&btn.closest?btn.closest('tr, article.dm-card'):null
}
function clearStockOpTarget(){
  document.querySelectorAll('.is-op-target').forEach(el=>el.classList.remove('is-op-target'))
}
function closeStockOpMenu(){
  const menu=document.getElementById('stockOpMenu')
  if(menu)menu.remove()
  document.querySelectorAll('[data-stock-op][aria-expanded="true"]').forEach(b=>b.setAttribute('aria-expanded','false'))
  clearStockOpTarget()
}
function placeStockOpMenu(menu,btn){
  const r=btn.getBoundingClientRect()
  const gap=4
  const mw=menu.offsetWidth
  const mh=menu.offsetHeight
  // 行の操作ボタンの左に出す。下に出すと次の行のボタンに重なり、別の行を押してしまう。
  let left=r.left-mw-gap
  if(left<8)left=Math.min(Math.max(8,r.right+gap),window.innerWidth-mw-8)
  let top=r.top
  if(top+mh>window.innerHeight-8)top=Math.max(8,window.innerHeight-mh-8)
  if(top<8)top=8
  menu.style.left=left+'px'
  menu.style.top=top+'px'
}
function installStockOpMenuDismiss(){
  if(installStockOpMenuDismiss.done)return
  installStockOpMenuDismiss.done=true
  document.addEventListener('keydown',e=>{
    if(e.key==='Escape'&&document.getElementById('stockOpMenu')){
      e.preventDefault()
      closeStockOpMenu()
    }
  })
  document.addEventListener('pointerdown',e=>{
    const menu=document.getElementById('stockOpMenu')
    if(!menu)return
    if(menu.contains(e.target))return
    const op=e.target.closest&&e.target.closest('[data-stock-op]')
    if(op&&op.getAttribute('aria-expanded')==='true')return
    closeStockOpMenu()
  })
  document.addEventListener('scroll',()=>closeStockOpMenu(),true)
  window.addEventListener('resize',()=>closeStockOpMenu())
}
function stockQrAmbiguousReason(row){
  if(!row||row.customerProductId==null)return 'この行では顧客と商品の取扱が一つに定まらないため、QRを発行しません。'
  if(!Number.isInteger(row.lotId)&&!Number.isInteger(row.id))return '在庫明細の1行を選んで旧QRを表示してください。まとめた行では旧QRを特定できません。'
  if(row.size==null||String(row.size)==='')return 'サイズが空のため、QRを発行しません。'
  if(row.conditionMixed)return '新品と中古が同じ行に混ざっているため、QRを発行しません。在庫明細で状態ごとの行から表示してください。'
  if(row.condition!=='new'&&row.condition!=='used'&&row.condition!=='')return '新品か中古かがこの行では定まらないため、QRを発行しません。在庫明細で状態ごとの行から表示してください。'
  if('qtyNew' in row&&'qtyUsed' in row&&(Number(row.qtyNew)||0)+(Number(row.qtyUsed)||0)!==Number(row.qty)){
    return '新品・中古以外の数量が同じ行にあるため、QRを発行しません。在庫明細で状態ごとの行から表示してください。'
  }
  return ''
}
function showStockQrMessage(message){
  const dlg=$('#dialog')
  dlg.classList.remove('stock-qr-dialog')
  dlg.innerHTML=`<div class="dialoghead"><h2>在庫QR</h2><button type="button" id="qrStockClose" class="quiet">閉じる</button></div>
    <div class="dialogbody"><p>${esc(message)}</p><p class="sub">在庫数量は変えていません。</p></div>`
  if(!dlg.open)dlg.showModal()
  $('#qrStockClose').onclick=()=>{dlg.close();dlg.innerHTML=''}
}
function showStockQrDialog(data){
  const dlg=$('#dialog')
  dlg.classList.add('stock-qr-dialog')
  const img=data.pngBase64?`<img class="stock-qr-image" alt="在庫QR" src="data:image/png;base64,${data.pngBase64}">`:''
  const imageError=data.imageError?`<p class="notice">${esc(data.imageError)}</p>`:''
  const again=data.legacy?'<p><strong>旧システムから引き継いだQRです。段ボールに貼ってある旧QRはそのまま使えます。新しいIDは発行していません。</strong></p>':data.created?'':'<p>以前に発行したQRです。</p>'
  dlg.innerHTML=`<div class="dialoghead"><h2>在庫QR</h2><button type="button" id="qrStockClose" class="quiet">閉じる</button></div>
    <div class="dialogbody">
      <p>顧客　${esc(data.customerName||'')}</p>
      <p>商品　${esc(data.code||'')} ${esc(data.productName||'')}</p>
      <p>色　${esc(data.color||'なし')}</p>
      <p>加工　${esc(data.embroideryLabel||'')}</p>
      <p>サイズ　${esc(data.size||'')}</p>
      <p>新品中古　${esc(data.conditionLabel||'')}</p>
      ${again}
      ${img}
      ${imageError}
      <p class="stock-qr-id">${esc(data.publicId||'')}</p>
      <p class="sub">${data.legacy?'旧システムから保存した元の文字列で表示しています。貼り替えは不要です。':'このQRの内容はIDだけです。'}在庫数量は変えていません。</p>
    </div>`
  if(!dlg.open)dlg.showModal()
  $('#qrStockClose').onclick=()=>{dlg.close();dlg.innerHTML='';dlg.classList.remove('stock-qr-dialog')}
}
const stockQrFlight=new Map()
async function openStockQr(row,legacyStockId=null){
  const reason=stockQrAmbiguousReason(row)
  if(reason){showStockQrMessage(reason);return}
  const lotId=row.lotId??row.id
  const key=[lotId,row.customerProductId,row.size,row.condition,row.locationId,legacyStockId].join('\u0001')
  if(!stockQrFlight.has(key)){
    const job=api('/api/stock-qr',{
      preferLegacy:true,legacyStockId,lotId,locationId:row.locationId,
      customerProductId:row.customerProductId,
      size:row.size,
      condition:row.condition
    }).finally(()=>stockQrFlight.delete(key))
    stockQrFlight.set(key,job)
  }
  try{
    const result=await stockQrFlight.get(key)
    if(result.legacyChoices){
      const dlg=$('#dialog');dlg.innerHTML=`<div class="dialoghead"><h2>旧QRを選択</h2><button type="button" data-legacy-close>閉じる</button></div><div class="dialogbody"><p>同じ商品の旧QRが複数あります。表示する段ボールの旧ID・場所・単価・入荷を確認してください。新しいQRは発行しません。</p>${result.legacyChoices.map((item,i)=>`<p><button type="button" data-legacy-choice="${i}">${esc(item.label)}</button></p>`).join('')}</div>`;
      if(!dlg.open)dlg.showModal();dlg.querySelector('[data-legacy-close]').onclick=()=>dlg.close();
      dlg.querySelectorAll('[data-legacy-choice]').forEach(button=>button.onclick=()=>openStockQr(row,result.legacyChoices[Number(button.dataset.legacyChoice)].id));
    }else showStockQrDialog(result)
  }catch(e){
    showStockQrMessage(e.message||'QRを表示できませんでした。')
  }
}
async function openStockMoveFromRow(row,actionLabel){
  const override=row.conditionMixed?null:(row.condition||'new')
  let target=targetFromStockRow(row,override)
  target=await pickConditionIfNeeded(target,actionLabel)
  if(!target)return
  if(actionLabel==='入庫')openInboundDialog(target)
  else openOutboundDialog(target)
}
function openStockOpMenu(btn,row){
  if(!row){toast('この行の対象を特定できません。');return}
  const existing=document.getElementById('stockOpMenu')
  if(existing&&existing.dataset.forKey===btn.dataset.rowKey){
    closeStockOpMenu()
    return
  }
  closeStockOpMenu()
  installStockOpMenuDismiss()
  const menu=document.createElement('div')
  menu.id='stockOpMenu'
  menu.className='stock-op-menu'
  menu.setAttribute('role','menu')
  menu.dataset.forKey=btn.dataset.rowKey||''
  menu.innerHTML=stockOpMenuItemsHtml(row)
  document.body.appendChild(menu)
  placeStockOpMenu(menu,btn)
  const target=stockOpTargetEl(btn)
  if(target)target.classList.add('is-op-target')
  btn.setAttribute('aria-expanded','true')
  menu.querySelector('[data-stock-in]').onclick=()=>{closeStockOpMenu();openStockMoveFromRow(row,'入庫')}
  menu.querySelector('[data-stock-out]').onclick=()=>{closeStockOpMenu();openStockMoveFromRow(row,'出庫')}
  menu.querySelector('[data-stock-qr]').onclick=()=>{closeStockOpMenu();openStockQr(row)}
}
function bindStockRowActions(root,rows){
  closeStockOpMenu()
  const find=btn=>{
    const key=btn.dataset.rowKey
    if(key)return (rows||[]).find(r=>stockRowMatchKey(r)===key)||null
    const cp=btn.dataset.stockIn||btn.dataset.stockOut||btn.dataset.stockOrder||btn.dataset.stockOp
    const size=btn.dataset.size
    const loc=btn.dataset.location
    const cond=btn.dataset.condition||''
    return (rows||[]).find(r=>String(r.customerProductId)===String(cp)&&String(r.size)===String(size)&&String(r.locationId)===String(loc)&&(cond===''||String(r.condition||'new')===String(cond)||r.conditionMixed))
  }
  root.querySelectorAll('[data-stock-op]').forEach(b=>b.onclick=ev=>{
    ev.stopPropagation()
    openStockOpMenu(b,find(b))
  })
  root.querySelectorAll('[data-stock-order]').forEach(b=>b.onclick=async()=>{
    const row=find(b);if(!row)return
    openOrderFromStockRow(row)
  })
}
function toast(t,ms=3200){const el=$('#toast');el.hidden=false;el.textContent=t;clearTimeout(toast._);toast._=setTimeout(()=>{el.hidden=true},ms)}
const BASE=location.pathname.startsWith('/inventory')?'/inventory':''
const embedded=new URLSearchParams(location.search).get('embed')==='1'

const STOCK_SCREENS={customers:'stock-customers',suppliers:'stock-suppliers',products:'stock-products',locations:'stock-locations',opening:'stock-opening',list:'stock-list',move:'stock-move',history:'stock-history',period:'stock-period',orders:'stock-orders',stocktake:'stock-stocktake'}
async function deskDisplayFetch(path,data){
  const opts=data?{method:'POST',headers:{'Content-Type':'application/json','X-Desk-Request':'1'},body:JSON.stringify(data)}:{}
  const r=await fetch(path,opts)
  let result={}
  try{result=await r.json()}catch(_){result={}}
  if(!r.ok)throw Error(result.error||'表示設定を保存できませんでした。')
  return result
}
async function ensureStockDisplayModes(){
  if(typeof DisplayMode==='undefined')return
  await DisplayMode.loadAll(()=>deskDisplayFetch('/api/display-modes'))
}
function saveStockDisplay(screenId,mode){return deskDisplayFetch('/api/display-modes',{screenId,mode})}
function stockScreenId(tab){return STOCK_SCREENS[tab]||('stock-'+tab)}
function syncStockListDisplaySlot(section){
  const slot=$('#stocklistdisplay')
  if(!slot)return
  // Title-row 表示 slot: 在庫一覧系 + 登録・設定（枠外・右上）
  if(section==='list'||section==='history'||section==='period'||section==='orders'||section==='stocktake'||section==='close'||section==='setup'){
    slot.hidden=false
    syncLegacyCsvBulkEntry(section)
    return
  }
  slot.hidden=true
  slot.innerHTML=''
}
async function openProcessBackfillModal(){
  if(!stockIsOwner())return
  const dlg=$('#dialog')
  if(!dlg)return
  dlg.innerHTML=`<form method="dialog"><div class="dialoghead"><h2>取扱加工の一括整理（主管理者）</h2><button type="button" id="pbClose" class="quiet">閉じる</button></div><div class="dialogbody"><p>候補を検索しています…</p></div></form>`
  dlg.querySelector('#pbClose').onclick=()=>{dlg.close();dlg.innerHTML=''}
  dlg.showModal()
  try{
    const res=await api('/api/customer-products/process-backfill/preview')
    const items=res.items||[]
    const body=dlg.querySelector('.dialogbody')
    if(!items.length){
      body.innerHTML='<p>加工未整理で反映できる候補はありませんでした。</p>'
      return
    }
    const rows=items.map(i=>`<tr>
      <td><input type="checkbox" class="pb-chk" value="${i.cpId}" checked></td>
      <td>${esc(i.customerName)}</td>
      <td>${esc(i.code)} ${esc(i.productName)}</td>
      <td><strong>${esc(i.proposedLabel)}</strong></td>
      <td>${esc((i.processNames||[]).join('・')||'—')}</td>
      <td><span class="sub">${esc(i.source)}</span></td>
    </tr>`).join('')
    body.innerHTML=`<p class="excelhint">旧データ名または既存の加工サービス紐づけから見つかった <strong>${items.length}件</strong> です。反映しない行はチェックを外してから「一括反映」を押してください。</p>
      <div class="bar"><button type="button" class="primary" id="pbApply">選択した候補を一括反映</button></div>
      <div class="tablewrap"><table><thead><tr><th></th><th>顧客</th><th>商品</th><th>設定する加工表示</th><th>加工サービス</th><th>判定元</th></tr></thead><tbody>${rows}</tbody></table></div>`
    dlg.querySelector('#pbApply').onclick=async()=>{
      const cpIds=[...dlg.querySelectorAll('.pb-chk:checked')].map(el=>Number(el.value))
      if(!cpIds.length){toast('反映する候補を選んでください。');return}
      const btn=dlg.querySelector('#pbApply');btn.disabled=true
      try{
        const r=await api('/api/customer-products/process-backfill/commit',{cpIds})
        dlg.close();dlg.innerHTML=''
        toast(`${r.updated}件の取扱加工を反映しました。`)
        await boot()
      }catch(e){toast(e.message||'反映に失敗しました。');btn.disabled=false}
    }
  }catch(e){
    const body=dlg.querySelector('.dialogbody')
    if(body)body.innerHTML=`<p class="notice">${esc(e.message||'読み込みに失敗しました。')}</p>`
  }
}
/** 主管理者のみ：取り込み・整理・初期設定をまとめたダイアログを開く */
function openOwnerSetupTools(){
  if(!stockIsOwner())return
  let dlg=document.getElementById('ownerToolsDialog')
  if(!dlg){
    dlg=document.createElement('dialog')
    dlg.id='ownerToolsDialog'
    dlg.className='cp-dialog'
    document.body.appendChild(dlg)
  }
  dlg.innerHTML=`<form method="dialog">
    <div class="dialoghead"><h2>取込・整理・初期設定（主管理者）</h2><button type="button" class="quiet" id="ownerToolsClose">閉じる</button></div>
    <div class="dialogbody">
      <h3>旧データ取り込み・QR対応</h3>
      <p class="excelhint">旧システムの台帳＋初期在庫の一括取込、および既存QRの紐づけを行います。</p>
      <div class="bar merge-entry"><button type="button" id="legacyCsvBulkOpen">旧CSV一括取り込み</button><button type="button" id="qrLinkOpen" class="quiet">旧QR対応</button></div>
      <h3>商品整理・QR貼り替え</h3>
      <p class="excelhint">同じ通常品番の複数商品IDを比較・統合したり、色分割によるQR貼り替え対象を確認します。</p>
      <div class="bar merge-entry"><button type="button" id="productMergeOpen">重複商品の整理</button><button type="button" id="processBackfillOpen" class="quiet">取扱加工の一括整理</button><button type="button" class="quiet" id="qrReplSetupBtn" style="color:#d46b08; border-color:#faad14; background:#fffbe6; font-weight:bold; cursor:pointer; margin-left:8px;">⚠️ QR貼り替え対象（56件）</button></div>
      <h3>現単価の設定・確認</h3>
      <div class="bar price-entry"><button type="button" id="priceInitOpen">現単価の初期設定</button><button type="button" class="quiet" id="priceReviewOpen">要確認一覧</button><button type="button" class="quiet" id="priceRulesOpen">取り込みルール</button></div>
      <div class="verify-zone" aria-label="検証用">
        <h3 class="verify-zone-title">検証用</h3>
        <p class="excelhint">通常の登録操作とは別に、主管理者だけが使う確認用の操作です。在庫・履歴・発注・顧客／仕入先マスタは消しません。</p>
        <div class="bar merge-entry"><button type="button" class="danger product-wipe-scope" data-scope="parts">部品を削除</button><button type="button" class="danger product-wipe-scope" data-scope="process">加工を削除</button><button type="button" class="danger product-wipe-scope" data-scope="uniform">制服を削除</button></div>
        <div class="bar merge-entry"><button type="button" class="danger" id="openingWipeOpen">初期在庫を削除</button><button type="button" id="displayNoRenumber" class="quiet">No.振り直し</button></div>
      </div>
    </div>
  </form>`
  dlg.querySelector('#ownerToolsClose').onclick=()=>dlg.close()
  const btn=dlg.querySelector('#legacyCsvBulkOpen')
  if(btn)btn.onclick=()=>{
    if(typeof ProductLedgerCsv==='undefined'||!ProductLedgerCsv.open){toast('旧CSV一括取り込み画面を読み込めませんでした。');return}
    dlg.close()
    ProductLedgerCsv.open({api,toast,boot,stockCanWrite,actorName:(state.data&&state.data.actorName)||''})
  }
  const qrBtn=dlg.querySelector('#qrLinkOpen')
  if(qrBtn)qrBtn.onclick=()=>{
    if(typeof QrLink==='undefined'||!QrLink.open){toast('旧QR対応の画面を読み込めませんでした。');return}
    dlg.close()
    QrLink.open({api,toast,stockCanWrite,actorName:(state.data&&state.data.actorName)||''})
  }
  if(typeof CurrentPrice!=='undefined'){
    dlg.querySelector('#priceInitOpen').onclick=()=>{dlg.close();CurrentPrice.openInit()}
    dlg.querySelector('#priceReviewOpen').onclick=()=>{dlg.close();CurrentPrice.openReview()}
    dlg.querySelector('#priceRulesOpen').onclick=()=>{dlg.close();CurrentPrice.openRules()}
  }
  const qrSetupBtn=dlg.querySelector('#qrReplSetupBtn')
  if(qrSetupBtn&&window.QrReplacementModal)qrSetupBtn.onclick=()=>{dlg.close();window.QrReplacementModal.open()}
  const pbBtn=dlg.querySelector('#processBackfillOpen')
  if(pbBtn)pbBtn.onclick=()=>{dlg.close();openProcessBackfillModal()}
  const mergeBtn=dlg.querySelector('#productMergeOpen')
  if(mergeBtn)mergeBtn.onclick=()=>{
    if(typeof ProductMerge==='undefined'||!ProductMerge.open){toast('重複商品の整理画面を読み込めませんでした。');return}
    dlg.close()
    ProductMerge.open({api,toast,boot,stockCanWrite,actorName:(state.data&&state.data.actorName)||''})
  }
  const renumberBtn=dlg.querySelector('#displayNoRenumber')
  if(renumberBtn)renumberBtn.onclick=async()=>{
    if(!stockIsOwner())return
    if(!confirm('全商品のNo.を品番順に振り直します（K/B/Sとも1から）。今のNo.は変わります。実行しますか？'))return
    const all=state.data.products||[]
    const live=all.filter(r=>!r.mergedIntoId&&r.active),rest=all.filter(r=>r.mergedIntoId||!r.active)
    const order=[...sortProductRows(live,'codeAsc'),...sortProductRows(rest,'codeAsc')].map(r=>r.id)
    try{await api('/api/products/display-no/renumber',{order});toast('振り直しました');dlg.close();await boot()}
    catch(e){toast(e.message||'失敗しました')}
  }
  const openingWipe=dlg.querySelector('#openingWipeOpen')
  if(openingWipe)openingWipe.onclick=()=>{
    if(typeof OpeningStockWipe==='undefined'||!OpeningStockWipe.open){toast('初期在庫の削除画面を読み込めませんでした。');return}
    dlg.close()
    OpeningStockWipe.open({api,toast,boot,isOwner:stockIsOwner,actorName:(state.data&&state.data.actorName)||''})
  }
  dlg.querySelectorAll('.product-wipe-scope').forEach(b=>{b.onclick=()=>{
    if(typeof ProductRegistryWipe==='undefined'||!ProductRegistryWipe.open){toast('削除画面を読み込めませんでした。');return}
    dlg.close()
    ProductRegistryWipe.open({api,toast,boot,isOwner:stockIsOwner,actorName:(state.data&&state.data.actorName)||'',scope:b.dataset.scope})
  }})
  dlg.showModal()
}
/** 登録・設定の右上・「表示」の直前に主管理者専用の「取込・整理・初期設定」リンクを置く */
function syncLegacyCsvBulkEntry(section){
  const slot=$('#stocklistdisplay')
  if(!slot)return
  let wrap=slot.querySelector('#legacyCsvBulkEntry')
  if(section!=='setup'||!stockIsOwner()){
    if(wrap)wrap.remove()
    return
  }
  if(!wrap){
    wrap=document.createElement('div')
    wrap.id='legacyCsvBulkEntry'
    wrap.className='legacy-csv-bulk-entry'
    wrap.innerHTML='<a href="#" id="ownerSetupToolsOpen" class="quiet" style="font-size:13px; text-decoration:underline; padding:4px 8px;">取込・整理・初期設定</a>'
    const displayBar=slot.querySelector(':scope > .display-mode-bar')
    if(displayBar)slot.insertBefore(wrap,displayBar)
    else slot.appendChild(wrap)
  }
  const link=wrap.querySelector('#ownerSetupToolsOpen')
  if(link)link.onclick=e=>{e.preventDefault();openOwnerSetupTools()}
}
function mountStockDisplay(stage,tab,repaint){
  if(!stage||typeof DisplayMode==='undefined')return 'standard'
  const screenId=stockScreenId(tab)
  // Title-row 表示 slot (syncStockListDisplaySlot): 在庫一覧・期間・発注・登録設定.
  // Must remount here so the visible control matches this page's screenId (not a leftover).
  const useTitleSlot=tab==='list'||tab==='history'||tab==='period'||tab==='orders'||tab==='stocktake'||SETUP_TAB_IDS.has(tab)
  const toolbar=useTitleSlot
    ? document.querySelector('#stocklistdisplay')
    : document.querySelector('#main .bar')
  DisplayMode.mount(stage,screenId,async(mode)=>{
    await DisplayMode.set(screenId,mode,saveStockDisplay)
    if(typeof repaint==='function')repaint()
  },toolbar)
  return DisplayMode.get(screenId)
}
function listNote(summary,body){
  return `<details class="list-note"><summary>${summary}</summary><p class="list-note-body">${body}</p></details>`
}
function stockOpenBtn(id,label='開く'){return `<button type="button" class="quiet stockopen" data-id="${id}">${label}</button>`}
async function api(path,data){
  let r
  try{
    r=await fetch(BASE+path,data?{method:'POST',headers:{'Content-Type':'application/json','X-Stock-Request':'1'},body:JSON.stringify(data)}:{})
  }catch(e){
    const err=Error((e&&e.message)||'通信できませんでした。')
    err.cause=e
    throw err
  }
  let result={}
  try{result=await r.json()}catch(_){result={}}
  if(!r.ok){
    if(r.status===401){
      const err=Error('ログインが切れました。ログインし直してください。')
      err.status=401;err.payload=result
      toast(err.message,8000)
      throw err
    }
    const msg=result.error||(r.status===413?'ファイル容量が上限を超えています':'処理できませんでした。')
    const err=Error(msg)
    err.status=r.status
    err.payload=result
    throw err
  }
  return result
}
function linkProcessIds(l){return Array.isArray(l.processIds)?l.processIds:(l.processes||[]).map(p=>p.id)}
function procNames(l){const n=(l.processes||[]).map(p=>p.name);return n.length?` <span class="sub">［${esc(n.join('・'))}］</span>`:''}
function processServiceOptions(l){
  const sel=new Set(linkProcessIds(l))
  return (state.data.products||[]).filter(p=>p.category==='加工サービス'&&(p.active||sel.has(p.id))&&!p.mergedIntoId)
    .map(p=>`<option value="${p.id}" ${sel.has(p.id)?'selected':''}>${esc(p.name)}</option>`).join('')
}
function specLabel(v){
  const t=String(v||'').trim()
  if(!t||t==='加工なし'||t==='刺繍なし'||t==='加工未整理')return '加工なし'
  return t
}
function loadSetupTab(){
  try{
    const stored=localStorage.getItem(SETUP_TAB_KEY)
    if(stored&&SETUP_TAB_IDS.has(stored))return stored
  }catch(_){}
  return 'customers'
}
function saveSetupTab(tab){
  try{localStorage.setItem(SETUP_TAB_KEY,tab)}catch(_){}
}
function applySectionState(section,setupTab){
  state.section=normalizeSection(section)
  state.stockLotLimit=200
  state.stockGroupLimit=0
  state.productLimit=200
  state.openingLimit=200
  if(state.section==='list'){
    state.tab='list'
    state.mode='stock'
  }else if(state.section==='history'){
    state.tab='history'
    state.mode='stock'
    ensureHistoryDefaults()
  }else if(state.section==='period'){
    state.tab='period'
    state.mode='stock'
    ensurePeriodDefaults()
  }else if(state.section==='orders'){
    state.tab='orders'
    state.mode='stock'
  }else if(state.section==='stocktake'){
    state.tab='stocktake'
    state.mode='stock'
  }else if(state.section==='close'){
    state.tab='close'
    state.mode='stock'
  }else if(state.section==='qrread'){
    state.tab='qrread'
    state.mode='stock'
  }else{
    const next=SETUP_TAB_IDS.has(setupTab)?setupTab:(SETUP_TAB_IDS.has(state.setupTab)?state.setupTab:loadSetupTab())
    state.setupTab=next
    state.tab=next
    state.mode=next==='customers'||next==='suppliers'||next==='products'?'masters':'stock'
    saveSetupTab(next)
  }
}
function notifyParentSection(replace){
  if(!embedded||!window.parent||window.parent===window)return
  try{window.parent.postMessage({type:'stock-section-changed',section:state.section,replace:!!replace},location.origin)}catch(_){}
}
async function setStockSection(section,{setupTab,silent,replaceHistory}={}){
  const next=normalizeSection(section)
  if(state.section==='qrread'&&next!=='qrread'&&window.QrRead)QrRead.stop()
  if(next===state.section&&!(setupTab&&SETUP_TAB_IDS.has(setupTab)&&setupTab!==state.tab)){
    if(!silent)notifyParentSection()
    return true
  }
  const leavingReturn=beginStockListReturnLeave(next)
  stockSectionNavigating=true
  try{
    if(!(await ensureCanNavigate())){
      cancelStockListReturnLeave(leavingReturn)
      return false
    }
    applySectionState(next,setupTab)
    finishStockListReturnLeave(leavingReturn)
    if(state.tab==='list'){
      maybeApplyStockListReturnOnList()
      await loadStock()
    }
    if(state.tab==='opening')await loadOpeningEntries()
    if(state.tab==='history'){ensureHistoryDefaults();await loadStockHistory()}
    if(state.tab==='period')ensurePeriodDefaults()
    if(state.tab==='orders'&&typeof PurchaseOrders!=='undefined')await PurchaseOrders.loadList()
    if(state.tab==='stocktake'&&typeof Stocktake!=='undefined')await Stocktake.loadList()
    if(state.tab==='close'&&typeof StockClose!=='undefined')await StockClose.load()
    paint()
    if(state.tab==='list')finishStockListReturnIfNeeded()
    if(!silent)notifyParentSection(replaceHistory)
    if(!embedded&&window.DeskHistory&&!silent){
      try{
        const url=new URL(location.href)
        url.searchParams.set('section',state.section)
        if(window.DeskHistory.isRestoring())window.DeskHistory.replace(url.pathname+url.search+url.hash)
        else if(replaceHistory)window.DeskHistory.replace(url.pathname+url.search+url.hash)
        else window.DeskHistory.push(url.pathname+url.search+url.hash)
      }catch(_){}
    }
    return true
  }finally{
    stockSectionNavigating=false
  }
}
async function setSetupTab(tab){
  if(!SETUP_TAB_IDS.has(tab))return false
  if(state.section==='setup'&&state.tab===tab)return true
  const leavingReturn=beginStockListReturnLeave('setup')
  stockSectionNavigating=true
  try{
    if(!(await ensureCanNavigate())){
      cancelStockListReturnLeave(leavingReturn)
      return false
    }
    applySectionState('setup',tab)
    finishStockListReturnLeave(leavingReturn)
    if(state.tab==='opening')await loadOpeningEntries()
    paint()
    notifyParentSection()
    return true
  }finally{
    stockSectionNavigating=false
  }
}
const STOCK_LOAD_ERROR='読み込みに失敗しました。再起動.cmdで再起動してください。'
async function boot(){
  // bootstrap・在庫・表示モードを同時に取りに行き、在庫が先に届いたら行だけ先に描く。
  loadProductCategoryFilter()
  if(!state.ready){
    const params=new URLSearchParams(location.search)
    if(params.get('section')==='move'){
      moveRedirectNotice=true
      params.set('section','list')
      const qs=params.toString()
      try{history.replaceState(null,'',location.pathname+(qs?'?'+qs:'')+location.hash)}catch(_){}
    }
    applySectionState(normalizeSection(params.get('section')),loadSetupTab())
    applyStockListUrlParams()
    maybeApplyStockListReturnOnList()
  }
  const bootP=api('/api/bootstrap')
  if(!state.ready)api('/api/version').then(v=>{const el=$('#ver');if(el&&v&&v.commit)el.textContent=`版 ${v.commit}（起動 ${v.startedAt}）`}).catch(()=>{})
  const modesP=ensureStockDisplayModes().catch(()=>{})
  const stockP=state.tab==='list'?loadStock():null
  bootP.catch(()=>{})
  if(stockP)stockP.catch(()=>{})
  if(stockP&&!state.data){
    stockP.then(async()=>{
      await modesP
      if(!state.data&&!state.bootFailed&&state.tab==='list')paint()
    }).catch(()=>{})
  }
  state.data=await bootP
  if(!state.data||typeof state.data!=='object')throw new Error(STOCK_LOAD_ERROR)
  state.ready=true
  const labels={sample:['試用版・架空のサンプル','サンプルのデータは data\\sample に保存されています。'],desk:['在庫管理','指示書デスクと同じ画面から使っています。在庫のデータは指示書とは別のファイルです。'],live:['試用版・このパソコンの台帳','この台帳は data\\live に保存されています。サンプルとは別です。']}
  const label=labels[state.data.mode]||labels.live
  $('#eyebrow').textContent=label[0]
  $('#foot').textContent=label[1]
  if(stockP)await stockP
  else if(state.tab==='list')await loadStock()
  if(state.tab==='list'&&!(state.stock&&(Array.isArray(state.stock.lots)||Array.isArray(state.stock.groups))))throw new Error(STOCK_LOAD_ERROR)
  if(state.tab==='opening')await loadOpeningEntries()
  if(state.tab==='history'){ensureHistoryDefaults();await loadStockHistory()}
  if(state.tab==='period')ensurePeriodDefaults()
  if(state.tab==='orders'&&typeof PurchaseOrders!=='undefined')await PurchaseOrders.loadList()
  if(state.tab==='stocktake'&&typeof Stocktake!=='undefined')await Stocktake.loadList()
  if(state.tab==='close'&&typeof StockClose!=='undefined')await StockClose.load()
  await modesP
  paint()
  if(state.tab==='list')finishStockListReturnIfNeeded()
  notifyParentSection()
}
function paint(){
  if(state.section==='setup'){
    if(!SETUP_TAB_IDS.has(state.tab))state.tab=state.setupTab&&SETUP_TAB_IDS.has(state.setupTab)?state.setupTab:'customers'
    state.setupTab=state.tab
    saveSetupTab(state.tab)
    state.mode=state.tab==='customers'||state.tab==='suppliers'||state.tab==='products'?'masters':'stock'
  }else if(state.section==='history'){
    state.tab='history'
    state.mode='stock'
    ensureHistoryDefaults()
  }else if(state.section==='period'){
    state.tab='period'
    state.mode='stock'
    ensurePeriodDefaults()
  }else if(state.section==='orders'){
    state.tab='orders'
    state.mode='stock'
  }else if(state.section==='stocktake'){
    state.tab='stocktake'
    state.mode='stock'
  }else if(state.section==='close'){
    state.tab='close'
    state.mode='stock'
  }else if(state.section==='qrread'){
    state.tab='qrread'
    state.mode='stock'
  }else{
    state.tab='list'
    state.mode='stock'
  }
  document.querySelectorAll('.switch button[data-mode]').forEach(b=>{
    const want=b.dataset.mode==='masters'?'setup':'list'
    b.classList.toggle('active',want===state.section||(want==='list'&&(state.section==='history'||state.section==='period'||state.section==='orders'||state.section==='stocktake'||state.section==='close'||state.section==='qrread')))
  })
  const title=$('#stocktitle')
  const titles={setup:SETUP_TAB_LABEL[state.tab]||'顧客',history:'在庫履歴',period:'期間入出荷集計',orders:'発注',stocktake:'棚卸',close:'月末締め',qrread:'QR読み取り',list:'在庫一覧'}
  if(title)title.textContent=titles[state.section]||titles.list
  const tabs=$('#tabs')
  if(state.section==='setup'){
    tabs.hidden=false
    tabs.innerHTML=SETUP_TABS.map(([id,label])=>`<button type="button" data-tab="${id}" class="${id===state.tab?'active':''}">${label}</button>`).join('')
    tabs.querySelectorAll('button').forEach(b=>b.onclick=async()=>{
      if(b.dataset.tab===state.tab)return
      await setSetupTab(b.dataset.tab)
    })
  }else{
    tabs.hidden=true
    tabs.innerHTML=''
  }
  syncStockListDisplaySlot(state.section)
  // 旧「旧CSV取込」タブは廃止。残っている localStorage 値は商品タブへ寄せる
  if(state.tab==='legacyCsv'){state.tab='products';state.setupTab='products';saveSetupTab('products')}
  const view={customers:customers,suppliers:suppliers,products:products,locations:locations,opening:opening,list:stockList,move:movePage,history:historyPage,period:periodPage,orders:()=>typeof PurchaseOrders!=='undefined'?PurchaseOrders.page():($('#main').innerHTML='<p>発注画面を読み込めませんでした。</p>'),stocktake:()=>typeof Stocktake!=='undefined'?Stocktake.page():($('#main').innerHTML='<p>棚卸画面を読み込めませんでした。</p>'),close:()=>typeof StockClose!=='undefined'?StockClose.page():($('#main').innerHTML='<p>月末締めの画面を読み込めませんでした。</p>'),qrread:()=>typeof QrRead!=='undefined'?QrRead.page():($('#main').innerHTML='<p>QR読み取り画面を読み込めませんでした。</p>')}[state.tab]
  view()
  // 表示コントロール再マウント後も「旧CSV一括取り込み」を表示の左に維持
  if(state.section==='setup')syncLegacyCsvBulkEntry('setup')
  if(moveRedirectNotice){moveRedirectNotice=false;toast('入庫・出庫は在庫一覧の各行から行います。')}
}
async function loadOpeningEntries(){
  state.openings=await api('/api/opening/entries')
}
function openingDialogEl(){return $('#openingDialog')}
function openingDialogIsOpen(){const dlg=openingDialogEl();return !!(dlg&&dlg.open)}
function touchOpeningDirty(){state.openingDirty=true}
function closeOpeningDialog(){
  state.openingHandleForm=null
  const dlg=openingDialogEl()
  if(!dlg)return
  dlg.close()
  dlg.innerHTML=''
  state.openingDirty=false
}
async function ensureLeaveOpeningForm(){
  if(!openingDialogIsOpen())return true
  if(state.openingDirty&&!window.confirm('入力中の内容を破棄しますか？'))return false
  closeOpeningDialog()
  return true
}
function editDialogEl(){return $('#dialog')}
function editDialogIsOpen(){const dlg=editDialogEl();return !!(dlg&&dlg.open)}
async function ensureLeaveEditDialog(){
  if(!editDialogIsOpen())return true
  if(state.editDirty&&!window.confirm('入力中の内容を破棄しますか？'))return false
  const dlg=editDialogEl()
  dlg.close()
  dlg.innerHTML=''
  state.editDirty=false
  return true
}
async function ensureCanNavigate(){
  if(!(await ensureLeaveOpeningForm()))return false
  if(!(await ensureLeaveEditDialog()))return false
  return true
}
function excelTools(kind){
  return `<span class="exceltools"><button type="button" id="exceldown">記入用Excel</button><button type="button" id="excelexport" data-kind="${esc(kind||'')}">Excel出力</button><button type="button" id="excelin">Excelを読み込む</button><input id="excelfile" type="file" accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" hidden></span>`
}
function excelExportNotice(){
  return `<p class="excelhint export-hint">確認用Excelです。登録用の記入用Excelとは形式が異なります。</p>`
}
function inactiveToggle(){
  return `<label class="check inactive-toggle"><input id="stopped" type="checkbox" ${state.stopped?'checked':''}>停止も表示</label>`
}
function bar(placeholder,extra='',addLabel='新しく登録',exportKind=''){
  return `<div class="bar">${extra}<label>検索<input id="q" value="${esc(state.q)}" placeholder="${placeholder}"></label>
    ${inactiveToggle()}
    <button type="button" class="primary" id="add">${esc(addLabel)}</button>${excelTools(exportKind)}</div>
    ${excelExportNotice()}
    ${listNote('Excel取込の説明','記入用Excelの各シートに、顧客・仕入先・商品・取扱・保管場所・初期在庫を書けます。同じファイルをもう一度読むと台帳は空欄以外を更新し、同じ初期在庫は増やしません。数量を変えた初期在庫は、別の初期在庫として追加されます。')}`
}
function productSupplierControl(current){
  const options=['<option value="">すべて</option>'].concat(
    productSuppliersWithItems().map(s=>`<option value="${s.id}" ${String(current)===String(s.id)?'selected':''}>${esc(s.name)}</option>`)
  ).join('')
  return `<label class="supplier-filter">仕入先<select id="productSupplier" aria-label="仕入先で絞り込み">${options}</select></label>`
}
function productCategoryControl(current){
  const options=[
    ['','すべて'],
    ['制服','制服'],
    ['部品・資材','部品・資材'],
    ['加工サービス','加工サービス'],
    ['__empty__','（カテゴリなし）'],
  ].map(([v,l])=>`<option value="${esc(v)}" ${String(current)===String(v)?'selected':''}>${esc(l)}</option>`).join('')
  return `<label class="category-filter">カテゴリ<select id="productCategory" aria-label="カテゴリで絞り込み">${options}</select></label>`
}
function resolveProductCategoryFilter(){
  const v=state.productCategoryFilter
  if(v==null)return ''
  return String(v)
}
function saveProductCategoryFilter(v){
  state.productCategoryFilter=v==null?'':String(v)
  try{localStorage.setItem('stockProductCategoryFilter',state.productCategoryFilter)}catch(_){}
}
function loadProductCategoryFilter(){
  try{
    const v=localStorage.getItem('stockProductCategoryFilter')
    if(v!=null)state.productCategoryFilter=v
  }catch(_){}
  if(state.productCategoryFilter==null)state.productCategoryFilter=''
}
function productMatchesCategoryFilter(r,filter){
  if(!filter)return true
  const cat=r.category||''
  if(filter==='__empty__')return !cat
  return cat===filter
}
function productSortControl(){
  const current=resolveProductSort()
  const options=PRODUCT_SORT_OPTIONS.map(([id,label])=>`<option value="${id}" ${current===id?'selected':''}>${esc(label)}</option>`).join('')
  return `<label class="product-sort">並び順<select id="productSort" aria-label="並び順">${options}</select></label>`
}
function registryExportQuery(kind){
  const q=new URLSearchParams({kind})
  if(kind==='opening'){
    q.set('q',state.openingListQ||'')
  }else{
    q.set('q',state.q||'')
    q.set('includeStopped',state.stopped?'1':'0')
  }
  if(kind==='products'){
    const supplierId=resolveProductSupplierFilter()
    if(supplierId)q.set('supplierId',String(supplierId))
    q.set('category',resolveProductCategoryFilter())
    q.set('sort',resolveProductSort())
  }
  return q
}
function openRegistryExportDialog(kind){
  const dlg=$('#dialog')
  if(!dlg)return
  const run=async()=>{
    let preview
    try{
      preview=await api('/api/registry-export/preview?'+registryExportQuery(kind).toString())
    }catch(e){toast(e.message);return}
    const filteredLabel=(preview.filtered&&preview.filtered.label)||'0件'
    const allLabel=(preview.all&&preview.all.label)||'0件'
    state.editDirty=false
    dlg.innerHTML=`<form><div class="dialoghead"><h2>Excel出力</h2><button type="button" id="close" class="quiet">閉じる</button></div>
      <div class="dialogbody">
        <p class="notice">${esc(preview.notice||'確認用Excelです。登録用の記入用Excelとは形式が異なります。')}</p>
        <fieldset class="export-scope">
          <legend>出力範囲</legend>
          <label class="check"><input type="radio" name="exportScope" value="filtered" checked>表示条件に一致するデータ（${esc(filteredLabel)}）</label>
          <label class="check"><input type="radio" name="exportScope" value="all">全登録データ（${esc(allLabel)}）</label>
        </fieldset>
        <p class="sub">出力前の対象件数です。ページ分割があっても、条件に一致する全件を書き出します。</p>
        <p id="error"></p>
      </div>
      <div class="dialogactions"><button type="button" id="close2">キャンセル</button><button type="button" class="primary" id="doExport">出力する</button></div></form>`
    dlg.showModal()
    const close=()=>{dlg.close();dlg.innerHTML=''}
    $('#close').onclick=close
    $('#close2').onclick=close
    dlg.oncancel=ev=>{ev.preventDefault();close()}
    $('#doExport').onclick=async()=>{
      const scope=(dlg.querySelector('input[name="exportScope"]:checked')||{}).value||'filtered'
      const countLabel=scope==='all'?(preview.all&&preview.all.label):(preview.filtered&&preview.filtered.label)
      const err=$('#error')
      try{
        const params=registryExportQuery(kind)
        params.set('scope',scope)
        const r=await fetch(BASE+'/api/registry-export.xlsx?'+params.toString())
        if(!r.ok){let message='Excelを出力できませんでした。';try{message=(await r.json()).error||message}catch(e){}throw Error(message)}
        const blob=await r.blob()
        let filename=`${preview.label||'台帳'}_${scope==='all'?'全登録':'表示条件'}.xlsx`
        const disp=r.headers.get('Content-Disposition')||''
        const star=disp.match(/filename\*=UTF-8''([^;]+)/i)
        if(star){try{filename=decodeURIComponent(star[1])}catch(e){}}
        const a=document.createElement('a')
        a.href=URL.createObjectURL(blob)
        a.download=filename
        a.click()
        setTimeout(()=>URL.revokeObjectURL(a.href),1000)
        close()
        toast(`${countLabel||''}をExcel出力しました。`.replace(/^を/,''),5000)
      }catch(e){if(err)err.textContent=e.message;else toast(e.message)}
    }
  }
  run()
}
function bindExcel(kind){
  const down=$('#exceldown'),pick=$('#excelin'),file=$('#excelfile'),exp=$('#excelexport')
  if(down){
    down.onclick=async()=>{
      const r=await fetch(BASE+'/api/import/template')
      if(!r.ok){let message='記入用Excelをダウンロードできませんでした。';try{message=(await r.json()).error||message}catch(e){}toast(message);return}
      const blob=await r.blob()
      const a=document.createElement('a')
      a.href=URL.createObjectURL(blob)
      a.download='在庫登録.xlsx'
      a.click()
      URL.revokeObjectURL(a.href)
    }
  }
  if(exp){
    const exportKind=kind||exp.dataset.kind||''
    exp.onclick=()=>{
      if(!exportKind){toast('出力対象を特定できませんでした。');return}
      openRegistryExportDialog(exportKind)
    }
  }
  if(pick&&file){
    pick.onclick=()=>file.click()
    file.onchange=async()=>{
      const chosen=file.files&&file.files[0]
      file.value=''
      if(!chosen)return
      try{
        const bytes=new Uint8Array(await chosen.arrayBuffer())
        let text=''
        for(let i=0;i<bytes.length;i+=0x8000)text+=String.fromCharCode(...bytes.subarray(i,i+0x8000))
        const result=await api('/api/import',{name:chosen.name,file:btoa(text)})
        toast(result.summary,8000)
        await boot()
      }catch(e){toast(e.message)}
    }
  }
}
function customers(){
  if(location.pathname.startsWith('/inventory'))return sharedCustomers()
  const rows=state.data.customers.filter(r=>(state.stopped||r.active)&&`${r.name}${r.kana}${r.phone}${r.contact}${r.address}${r.officeCode||''}`.includes(state.q))
  const blank='<span class="blank">—</span>'
  const unifyBar=stockIsOwner()?`<div class="bar merge-entry"><button type="button" id="customerUnifyOpen">顧客の表記揺れを統合</button><span class="excelhint">全角／半角や(株)／㈱などの重複顧客を検出し、半角・環境依存文字優先で1つに統合します（主管理者のみ）。</span></div>`:''
  $('#main').innerHTML=`<section class="panel">${bar('顧客名・カナ・電話番号・担当者・営業所コード','','新しく登録','customers')}${unifyBar}<div class="list-stage" id="stockliststage"><div class="directory-scroll"><table class="directory"><thead><tr><th>顧客</th><th>電話番号</th><th>担当者</th><th>住所</th><th></th></tr></thead><tbody>
    ${rows.map(r=>`<tr class="${r.active?'':'is-stopped'}"><td class="who"><span class="sid">${r.id}</span><span class="nameline"><b class="dm-primary">${esc(r.name)}</b>${r.active?'':'<span class="badge stop">停止</span>'}${r.kana?`<span class="sub dm-secondary">${esc(r.kana)}</span>`:''}${r.officeCode?`<span class="sub dm-secondary">営業所 ${esc(r.officeCode)}</span>`:''}</span></td><td class="tel">${r.phone?esc(r.phone):blank}</td><td>${r.contact?`<span class="pill">${esc(r.contact)}</span>`:blank}</td><td class="addr">${r.address?esc(r.address):blank}</td><td class="act">${stockOpenBtn(r.id)}</td></tr>`).join('')||'<tr><td colspan="5">該当する顧客はありません。</td></tr>'}
  </tbody></table></div><div class="list-grid" id="stocklistgrid" hidden></div></div></section>`
  const grid=$('#stocklistgrid')
  if(grid)grid.innerHTML=rows.length?rows.map(r=>`<article class="dm-card ${r.active?'':'is-stopped'}"><div class="dm-primary">${esc(r.name)}${r.active?'':' <span class="badge stop">停止</span>'}</div>${r.kana?`<div class="dm-secondary">${esc(r.kana)}</div>`:''}${r.officeCode?`<div class="dm-secondary">営業所 ${esc(r.officeCode)}</div>`:''}<div class="dm-meta"><span>${r.phone?esc(r.phone):'—'}</span><span>${r.contact?esc(r.contact):'—'}</span></div><div class="dm-secondary">${r.address?esc(r.address):'—'}</div><div class="dm-actions">${stockOpenBtn(r.id)}</div></article>`).join(''):'<div class="dm-empty">該当する顧客はありません。</div>'
  bindList(rows,'顧客',customerForm,body=>api('/api/customers',body),'customers')
  bindCustomerUnify()
}
function sharedCustomers(){
  const rows=state.data.customers.filter(r=>(state.stopped||r.active)&&`${r.name}${r.kana}${r.phone}${r.contact}${r.address}${r.officeCode||''}`.includes(state.q))
  const blank='<span class="blank">—</span>'
  $('#main').innerHTML=`<section class="panel"><div class="bar"><label>検索<input id="q" value="${esc(state.q)}" placeholder="顧客名・カナ・電話番号・担当者・営業所コード"></label>${inactiveToggle()}${stockCanWrite()?'<a href="/customer-contracts?page=customers" target="_top">共通の顧客一覧・登録へ →</a>':''}</div><div class="list-stage shared-customer-directory" id="stockliststage"><div class="directory-scroll"><table class="directory customer-reference-table"><thead><tr><th>顧客</th><th>営業所コード</th><th>電話番号</th><th>担当者</th><th>住所</th></tr></thead><tbody>
    ${rows.map(r=>`<tr class="${r.active?'':'is-stopped'}"><td class="who"><span class="sid">${r.id}</span><span class="nameline"><b class="dm-primary">${esc(r.name)}</b>${r.active?'':'<span class="badge stop">停止</span>'}${r.kana?`<span class="sub dm-secondary">${esc(r.kana)}</span>`:''}</span></td><td class="office-code">${r.officeCode?esc(r.officeCode):blank}</td><td class="tel">${r.phone?esc(r.phone):blank}</td><td>${r.contact?`<span class="pill">${esc(r.contact)}</span>`:blank}</td><td class="addr">${r.address?esc(r.address):blank}</td></tr>`).join('')||'<tr><td colspan="5">該当する顧客はありません。</td></tr>'}
  </tbody></table></div><div class="list-grid" id="stocklistgrid" hidden></div></div></section>`
  const grid=$('#stocklistgrid')
  if(grid)grid.innerHTML=rows.length?rows.map(r=>`<article class="dm-card ${r.active?'':'is-stopped'}"><div class="dm-primary">${esc(r.name)}${r.active?'':' <span class="badge stop">停止</span>'}</div>${r.kana?`<div class="dm-secondary">${esc(r.kana)}</div>`:''}${r.officeCode?`<div class="dm-secondary">営業所 ${esc(r.officeCode)}</div>`:''}<div class="dm-meta"><span>${r.phone?esc(r.phone):'—'}</span><span>${r.contact?esc(r.contact):'—'}</span></div><div class="dm-secondary">${r.address?esc(r.address):'—'}</div></article>`).join(''):'<div class="dm-empty">該当する顧客はありません。</div>'
  bindList(rows,'顧客',customerForm,body=>api('/api/customers',body),'customers')
}
function bindCustomerUnify(){
  const btn=$('#customerUnifyOpen')
  if(!btn)return
  btn.onclick=async()=>{
    const dlg=$('#dialog')
    if(!dlg)return
    try{
      const res=await api('/api/customers/unify-preview',{})
      const duplicates=res.duplicates||[]
      if(!duplicates.length){
        toast('重複している顧客はありません。')
        return
      }
      dlg.innerHTML=`<form><div class="dialoghead"><h2>顧客の表記揺れ統合（主管理者）</h2><button type="button" id="close" class="quiet">閉じる</button></div>
        <div class="dialogbody">
          <p class="notice">以下の重複顧客を、半角英数・環境依存文字（㈱・㈲）優先で1つに統合します。取扱商品などのデータは統合先の顧客に付け替えられます。</p>
          <div class="directory-scroll" style="max-height:360px;margin:12px 0;">
            <table class="directory">
              <thead><tr><th>統合先（残す顧客）</th><th>統合元（削除される重複）</th></tr></thead>
              <tbody>
                ${duplicates.map(g=>`<tr>
                  <td><strong>[ID ${g.target.id}] ${esc(g.target.name)}</strong></td>
                  <td>${g.sources.map(s=>`<div>[ID ${s.id}] ${esc(s.name)} <span class="sub">（取扱商品: ${s.productCount||0}件）</span></div>`).join('')}</td>
                </tr>`).join('')}
              </tbody>
            </table>
          </div>
          <p id="error"></p>
        </div>
        <div class="dialogactions">
          <button type="button" id="close2">キャンセル</button>
          <button type="button" class="primary" id="doUnify">統合を実行する（${duplicates.length}組）</button>
        </div>
      </form>`
      dlg.showModal()
      const close=()=>{dlg.close();dlg.innerHTML=''}
      $('#close').onclick=close
      $('#close2').onclick=close
      dlg.oncancel=ev=>{ev.preventDefault();close()}
      $('#doUnify').onclick=async()=>{
        const doBtn=$('#doUnify')
        doBtn.disabled=true
        try{
          const applyRes=await api('/api/customers/unify-apply',{isOwner:stockIsOwner()})
          toast(`${applyRes.mergedCount||0}件の重複顧客を統合しました。`)
          close()
          await boot()
          customers()
        }catch(e){
          doBtn.disabled=false
          const err=$('#error')
          if(err)err.textContent=e.message||'統合に失敗しました。'
        }
      }
    }catch(e){
      toast(e.message||'重複プレビューの取得に失敗しました。')
    }
  }
}
function suppliers(){
  const rows=state.data.suppliers.filter(r=>(state.stopped||r.active)&&`${r.name}${r.phone}${r.contact}${r.address}`.includes(state.q))
  const blank='<span class="blank">—</span>'
  const unifyBar=stockIsOwner()?`<div class="bar merge-entry"><button type="button" id="supplierUnifyOpen">仕入先の表記揺れを統合</button><span class="excelhint">全角／半角や(株)／㈱などの重複仕入先を検出し、半角・環境依存文字優先で1つに統合します（主管理者のみ）。</span></div>`:''
  $('#main').innerHTML=`<section class="panel supplier-panel">${listNote('仕入先について','仕入先はメーカーとは別です。商品に入れるのは、ふだん頼む仕入先です。')}${bar('仕入先名・電話番号・担当者','','新しく登録','suppliers')}${unifyBar}<div class="list-stage" id="stockliststage"><div class="directory-scroll"><table class="directory"><thead><tr><th>仕入先</th><th>電話番号</th><th>担当者</th><th>住所</th><th></th></tr></thead><tbody>
    ${rows.map(r=>`<tr class="${r.active?'':'is-stopped'}"><td class="who"><span class="sid">${r.id}</span><span class="nameline"><b class="dm-primary">${esc(r.name)}</b>${r.active?'':'<span class="badge stop">停止</span>'}</span></td><td class="tel">${r.phone?esc(r.phone):blank}</td><td>${r.contact?`<span class="pill">${esc(r.contact)}</span>`:blank}</td><td class="addr">${r.address?esc(r.address):blank}</td><td class="act">${stockOpenBtn(r.id)}</td></tr>`).join('')||'<tr><td colspan="5">該当する仕入先はありません。</td></tr>'}
  </tbody></table></div><div class="list-grid" id="stocklistgrid" hidden></div></div></section>`
  const grid=$('#stocklistgrid')
  if(grid)grid.innerHTML=rows.length?rows.map(r=>`<article class="dm-card"><div class="dm-primary">${esc(r.name)}${r.active?'':' <span class="badge stop">停止</span>'}</div><div class="dm-meta"><span>${r.phone?esc(r.phone):'—'}</span><span>${r.contact?esc(r.contact):'—'}</span></div><div class="dm-secondary">${r.address?esc(r.address):'—'}</div><div class="dm-actions">${stockOpenBtn(r.id)}</div></article>`).join(''):'<div class="dm-empty">該当する仕入先はありません。</div>'
  bindList(rows,'仕入先',supplierForm,body=>api('/api/suppliers',body),'suppliers')
  bindSupplierUnify()
}
function bindSupplierUnify(){
  const btn=$('#supplierUnifyOpen')
  if(!btn)return
  btn.onclick=async()=>{
    const dlg=$('#dialog')
    if(!dlg)return
    try{
      const res=await api('/api/suppliers/unify-preview',{})
      const duplicates=res.duplicates||[]
      if(!duplicates.length){
        toast('重複している仕入先はありません。')
        return
      }
      dlg.innerHTML=`<form><div class="dialoghead"><h2>仕入先の表記揺れ統合（主管理者）</h2><button type="button" id="close" class="quiet">閉じる</button></div>
        <div class="dialogbody">
          <p class="notice">以下の重複仕入先を、半角英数・環境依存文字（㈱・㈲）優先で1つに統合します。紐付いている商品は統合先の仕入先に付け替えられます。</p>
          <div class="directory-scroll" style="max-height:360px;margin:12px 0;">
            <table class="directory">
              <thead><tr><th>統合先（残す仕入先）</th><th>統合元（削除される重複）</th></tr></thead>
              <tbody>
                ${duplicates.map(g=>`<tr>
                  <td><strong>[ID ${g.target.id}] ${esc(g.target.name)}</strong></td>
                  <td>${g.sources.map(s=>`<div>[ID ${s.id}] ${esc(s.name)} <span class="sub">（商品: ${s.productCount||0}件）</span></div>`).join('')}</td>
                </tr>`).join('')}
              </tbody>
            </table>
          </div>
          <p id="error"></p>
        </div>
        <div class="dialogactions">
          <button type="button" id="close2">キャンセル</button>
          <button type="button" class="primary" id="doUnify">統合を実行する（${duplicates.length}組）</button>
        </div>
      </form>`
      dlg.showModal()
      const close=()=>{dlg.close();dlg.innerHTML=''}
      $('#close').onclick=close
      $('#close2').onclick=close
      dlg.oncancel=ev=>{ev.preventDefault();close()}
      $('#doUnify').onclick=async()=>{
        const doBtn=$('#doUnify')
        doBtn.disabled=true
        try{
          const applyRes=await api('/api/suppliers/unify-apply',{isOwner:stockIsOwner()})
          toast(`${applyRes.mergedCount||0}件の重複仕入先を統合しました。`)
          close()
          await boot()
          suppliers()
        }catch(e){
          doBtn.disabled=false
          const err=$('#error')
          if(err)err.textContent=e.message||'統合に失敗しました。'
        }
      }
    }catch(e){
      toast(e.message||'重複プレビューの取得に失敗しました。')
    }
  }
}
/** 品番表示。部品・資材／加工サービスは品番なしが普通なので何も出さない。 */
// 旧CSV取込で品番が無かった衣服（品番「要確認」）。編集で正しい品番に直してもらう
function codeNeedsBadge(r){return r&&r.codeNeedsReview?' <span class="badge code-needs" title="旧CSVに品番がありませんでした。商品を編集して正しい品番に直してください（在庫はそのまま引き継がれます）。">品番要確認</span>':''}
function productCodeShow(r){
  if(r.code)return r.codeDisplay||r.code
  if(['部品・資材','加工サービス'].includes(r.category||''))return ''
  return r.codeDisplay||'品番なし'
}
/** 商品一覧の見出し。保存された品番があるときだけ品番と商品名を / で区切る。 */
function productListTitle(r){
  const code=productCodeShow(r)
  const name=[r.name||'', r.color||''].filter(s=>String(s).trim()).join(' ')
  if(r.code&&code)return `${code} / ${name}`
  return code?`${code} ${name}`:name
}
function normalizeProductSearch(value){
  return String(value??'').normalize('NFKC').toLowerCase()
}
function productMatchesSearch(row, terms){
  if(!terms.length)return true
  const fields=[
    row.displayNo,row.code,row.codeDisplay,row.makerCode,row.name,row.color,row.category,row.supplierName,
    ...(row.subSuppliers||[]).map(supplier=>supplier.name),
    ...(row.links||[]).flatMap(link=>[link.customerName,link.embroidery]),
  ].map(normalizeProductSearch)
  return terms.every(term=>fields.some(field=>field.includes(term)))
}
function listPagerHtml(shown,total,step=200){
  if(!total||shown>=total)return total?`<p class="excelhint">${num(total)}件を表示中</p>`:''
  const next=Math.min(step,total-shown)
  return `<div class="bar list-pager"><span class="excelhint">${num(total)}件中 先頭 ${num(shown)}件を表示中</span><button type="button" class="quiet" data-pager-more>さらに${num(next)}件表示</button><button type="button" class="quiet" data-pager-all>すべて表示</button></div>`
}
function bindListPager(root,getLimit,setLimit,step=200){
  const more=root&&root.querySelector('[data-pager-more]')
  const all=root&&root.querySelector('[data-pager-all]')
  if(more)more.onclick=()=>{setLimit(getLimit()+step);paint()}
  if(all)all.onclick=()=>{setLimit(Number.MAX_SAFE_INTEGER);paint()}
}
function products(){
  const supplierId=resolveProductSupplierFilter()
  const categoryFilter=resolveProductCategoryFilter()
  const sortKey=resolveProductSort()
  const terms=normalizeProductSearch(state.q).trim().split(/\s+/).filter(Boolean)
  const rows=sortProductRows(state.data.products.filter(r=>{
    if(r.mergedIntoId){
      if(!state.stopped)return false
    }else if(!state.stopped&&!r.active){
      return false
    }
    if(supplierId&&!productMatchesSupplierFilter(r,supplierId))return false
    if(!productMatchesCategoryFilter(r,categoryFilter))return false
    return productMatchesSearch(r,terms)
  }),sortKey)
  const limit=state.productLimit||200
  const visibleRows=rows.slice(0,limit)
  $('#main').innerHTML=`<section class="panel">${listNote('商品一覧の注意','通常品番は1品番=1商品です（別注・不明・品番なしは例外）。商品名や仕入先が違っても同じ通常品番で新規は作れません。顧客ごとの加工は取扱で区別します。仕入先・カテゴリ（制服／部品・資材／加工サービス）で絞り込めます。加工サービスは衣服在庫数量の対象外です。統合済みは「停止も表示」で統合先を追跡できます。')}${bar('品番・商品名・顧客',productSupplierControl(supplierId)+productCategoryControl(categoryFilter)+productSortControl(),'新しく登録','products')}
    ${listPagerHtml(visibleRows.length,rows.length)}
    <div class="list-stage" id="stockliststage"><div class="tablewrap"><table class="products-list"><thead><tr><th>No.</th><th>カテゴリ</th><th>商品</th><th>取扱</th><th>サイズ</th><th>開く</th></tr></thead><tbody>
    ${visibleRows.map(r=>{
      const makerBit=r.makerCode&&r.makerCode!==r.code?` <span class="sub">メーカー ${esc(r.makerCode)}</span>`:''
      const subs=(r.subSuppliers||[]).map(s=>s.name).filter(Boolean)
      const subLine=subs.length?` / サブ: ${esc(subs.join('、'))}`:''
      const merged=r.mergedIntoId?`<span class="badge merge">統合済 → ${r.mergedIntoId}</span>`:''
      return `<tr class="${r.mergedIntoId?'is-merged':''}"><td class="prod-id" title="内部ID ${r.id}">${esc(r.displayNo||String(r.id))}</td><td class="prod-cat">${esc(r.category||'—')}</td><td class="prod-name"><span class="dm-primary">${esc(productListTitle(r))}</span>${makerBit} ${r.active?'':'<span class="badge stop">停止</span>'}${merged}${codeNeedsBadge(r)}<span class="sub dm-secondary">通常の仕入先: ${esc(r.supplierName)||'未設定'}${subLine}</span></td><td class="prod-handles">${r.links.map(l=>`${esc(l.customerName)} / ${esc(specLabel(l.embroidery))}${procNames(l)}${l.isStandard?'（標準）':''}${l.active?'':' 停止'}`).join('<br>')||'未設定'}</td><td class="prod-sizes">${r.sizes.map(esc).join('、')}</td><td class="prod-act">${r.mergedIntoId?'—':`${stockOpenBtn(r.id)}<button type="button" class="quiet prod-price" data-price-id="${r.id}">単価</button>`}</td></tr>`
    }).join('')||'<tr><td colspan="6">該当する商品はありません。</td></tr>'}
  </tbody></table></div><div class="list-grid" id="stocklistgrid" hidden></div></div>
    ${listPagerHtml(visibleRows.length,rows.length)}</section>`
  const grid=$('#stocklistgrid')
  const mode=typeof DisplayMode!=='undefined'?DisplayMode.get(stockScreenId('products')):'standard'
  if(grid&&mode==='grid')grid.innerHTML=visibleRows.length?visibleRows.map(r=>{
    const maker=r.makerCode&&r.makerCode!==r.code?`　メーカー ${esc(r.makerCode)}`:''
    return `<article class="dm-card"><div class="dm-primary">${esc(productListTitle(r))}${r.active?'':' <span class="badge stop">停止</span>'}${r.mergedIntoId?` <span class="badge merge">統合済 → ${r.mergedIntoId}</span>`:''}${codeNeedsBadge(r)}</div><div class="dm-secondary">商品ID ${r.id}　仕入先 ${esc(r.supplierName)||'未設定'}${(r.subSuppliers||[]).length?`　サブ ${(r.subSuppliers||[]).map(s=>esc(s.name)).join('、')}`:''}${r.category?`　${esc(r.category)}`:''}${maker}</div><div class="dm-secondary">${r.links.map(l=>`${esc(l.customerName)} / ${esc(specLabel(l.embroidery))}${procNames(l)}`).join(' · ')||'取扱未設定'}</div><div class="dm-meta"><span>${r.sizes.map(esc).join('、')||'サイズ未設定'}</span></div><div class="dm-actions">${r.mergedIntoId?'':stockOpenBtn(r.id)}</div></article>`
  }).join(''):'<div class="dm-empty">該当する商品はありません。</div>'
  bindList(rows.filter(r=>!r.mergedIntoId),'商品',productForm,body=>api('/api/products',body),'products')
  document.querySelectorAll('#main .list-pager').forEach(p=>bindListPager(p,()=>state.productLimit||200,v=>{state.productLimit=v}))
  document.querySelectorAll('#main [data-price-id]').forEach(b=>{
    b.onclick=()=>{
      const p=visibleRows.find(r=>r.id===Number(b.dataset.priceId))
      if(p&&typeof CurrentPrice!=='undefined')CurrentPrice.openProductView(p)
    }
  })
  const supplierSelect=$('#productSupplier')
  if(supplierSelect)supplierSelect.onchange=()=>{
    state.productSupplierId=supplierSelect.value
    state.productLimit=200
    saveProductSupplierFilter(state.productSupplierId)
    paint()
  }
  const categorySelect=$('#productCategory')
  if(categorySelect)categorySelect.onchange=()=>{
    state.productLimit=200
    saveProductCategoryFilter(categorySelect.value)
    paint()
  }
  const sortSelect=$('#productSort')
  if(sortSelect)sortSelect.onchange=()=>{
    state.productSort=sortSelect.value
    state.productLimit=200
    saveProductSort(state.productSort)
    paint()
  }
}
const SHELF_PREVIEW_LIMIT=3
function siteLocationRows(){
  const locations=state.data.locations||[]
  const sites=locations.filter(r=>!r.parentId)
  const byParent={}
  locations.forEach(r=>{
    if(!r.parentId)return
    ;(byParent[r.parentId]||(byParent[r.parentId]=[])).push(r)
  })
  const q=(state.q||'').trim()
  return sites.filter(site=>{
    const shelves=(byParent[site.id]||[]).filter(s=>state.stopped||s.active)
    if(!state.stopped&&!site.active)return false
    if(!q)return true
    if((site.name||'').includes(q)||(site.label||'').includes(q))return true
    return shelves.some(s=>(s.name||'').includes(q)||(s.label||'').includes(q))
  }).map(site=>{
    const shelves=(byParent[site.id]||[]).filter(s=>state.stopped||s.active)
    const names=shelves.map(s=>s.active?s.name:`${s.name}（停止）`)
    let shelfSummary='棚なし'
    let shelfExtraCount=0
    if(names.length){
      if(names.length<=SHELF_PREVIEW_LIMIT)shelfSummary=names.join('、')
      else{
        shelfExtraCount=names.length-SHELF_PREVIEW_LIMIT
        shelfSummary=names.slice(0,SHELF_PREVIEW_LIMIT).join('、')+`、ほか${shelfExtraCount}件`
      }
    }
    return {...site,shelves,shelfSummary,shelfExtraCount}
  })
}
function locations(){
  const rows=siteLocationRows()
  $('#main').innerHTML=`<section class="panel">${listNote('保管場所の注意','「拠点を新しく登録」では、空の拠点名から新しい拠点だけを作ります。既存の拠点の棚を増やす・直すときは、一覧の「開く」から行います。空の棚名は保存時に無視します（棚なしでも登録できます）。')}${bar('拠点名・棚・区画名','','拠点を新しく登録','locations')}<div class="list-stage" id="stockliststage"><div class="tablewrap"><table class="site-locations"><thead><tr><th>拠点名</th><th>棚・区画</th><th>操作</th></tr></thead><tbody>
    ${rows.map(r=>`<tr class="${r.active?'':'is-stopped'}"><td><span class="dm-primary">${esc(r.name)}</span> ${r.active?'':'<span class="badge stop">停止</span>'}</td><td class="shelf-summary">${esc(r.shelfSummary)}</td><td>${stockOpenBtn(r.id)}</td></tr>`).join('')||'<tr><td colspan="3">保管場所はまだありません。</td></tr>'}
  </tbody></table></div><div class="list-grid" id="stocklistgrid" hidden></div></div></section>`
  const grid=$('#stocklistgrid')
  if(grid)grid.innerHTML=rows.length?rows.map(r=>`<article class="dm-card ${r.active?'':'is-stopped'}"><div class="dm-primary">${esc(r.name)}${r.active?'':' <span class="badge stop">停止</span>'}</div><div class="dm-secondary">${esc(r.shelfSummary)}</div><div class="dm-actions">${stockOpenBtn(r.id)}</div></article>`).join(''):'<div class="dm-empty">保管場所はまだありません。</div>'
  bindList(rows,'保管場所',locationForm,body=>api('/api/locations',body),'locations')
}
function bindList(rows,title,form,save,exportKind){
  const stage=$('#stockliststage')
  const mode=mountStockDisplay(stage,state.tab,()=>paint())
  const grid=$('#stocklistgrid')
  if(grid)grid.hidden=mode!=='grid'
  if(stage&&typeof DisplayMode!=='undefined')DisplayMode.apply(stage,stockScreenId(state.tab))
  const search=$('#q')
  let composing=false
  const applySearch=()=>{
    if(state.q===search.value)return
    const pos=search.selectionStart
    state.q=search.value
    paint()
    const next=$('#q')
    next.focus()
    next.setSelectionRange(pos,pos)
  }
  search.oncompositionstart=()=>{composing=true}
  search.oncompositionend=()=>{composing=false;applySearch()}
  search.oninput=event=>{if(!composing&&!event.isComposing)applySearch()}
  $('#stopped').onchange=e=>{state.stopped=e.target.checked;paint()}
  if($('#add'))$('#add').onclick=()=>edit(null,title,form,save)
  document.querySelectorAll('#main .stockopen,[data-id]').forEach(b=>{
    if(!b.dataset.id)return
    b.onclick=()=>edit(rows.find(r=>r.id===Number(b.dataset.id)),title,form,save)
  })
  bindExcel(exportKind)
}
function edit(row,title,form,save){
  const dlg=$('#dialog')
  const heading=row?'修正：'+title:(title==='保管場所'?'拠点を新しく登録':'新しく登録：'+title)
  state.editDirty=false
  dlg.innerHTML=`<form><div class="dialoghead"><h2>${heading}</h2><button type="button" id="close" class="quiet">閉じる</button></div><div class="dialogbody">${form(row)}</div><p id="error"></p><div class="dialogactions"><button type="button" id="stop" class="quiet" ${row?'':'hidden'}>${row&&row.active===false?'使用を再開':'使用停止'}</button><button type="button" class="primary" id="save">保存</button></div></form>`
  dlg.showModal()
  const formEl=dlg.querySelector('form')
  formEl.onsubmit=ev=>ev.preventDefault()
  formEl.addEventListener('input',()=>{state.editDirty=true})
  formEl.addEventListener('change',()=>{state.editDirty=true})
  const tryCloseEdit=async()=>{
    if(!(await ensureLeaveEditDialog()))return
  }
  $('#close').onclick=()=>tryCloseEdit()
  dlg.oncancel=ev=>{
    if(state.editDirty&&!window.confirm('入力中の内容を破棄しますか？')){ev.preventDefault();return}
    dlg.innerHTML=''
    state.editDirty=false
  }
  if(row&&title==='商品')bindProductEditor(row)
  if(row&&title==='商品'&&typeof CurrentPrice!=='undefined')CurrentPrice.mountProduct($('#currentPriceBox'),row)
  if(!row&&title==='商品')bindProductEditor({sizes:[],links:[],active:true})
  if(title==='保管場所')bindLocationEditor(row)
  $('#save').onclick=async ev=>{
    ev.preventDefault()
    try{
      await save(readForm(row))
      state.editDirty=false
      dlg.close();dlg.innerHTML='';toast('保存しました。');await boot()
    }catch(e){$('#error').textContent=e.message}
  }
  const stop=$('#stop')
  if(stop)stop.onclick=async()=>{
    if(!confirm(row.active?'使用停止にします。過去の在庫は残ります。':'使用を再開します。'))return
    try{
      let payload
      if(title==='保管場所'){
        payload=row.parentId
          ?{id:row.id,shelfName:row.name,active:!row.active}
          :{id:row.id,siteName:($('#siteName')&&$('#siteName').value)||row.name,active:!row.active}
      }else{
        payload={...readForm(row),active:!row.active}
      }
      await save(payload)
      state.editDirty=false
      dlg.close();dlg.innerHTML='';toast(row.active?'使用停止にしました。':'使用を再開しました。');await boot()
    }catch(e){$('#error').textContent=e.message}
  }
}
function field(id,label,value,required){return `<label>${label}${required?'（必須）':''}<input id="${id}" value="${esc(value||'')}"></label>`}
function customerForm(r){r=r||{};return `<div class="grid">${field('name','顧客名',r.name,true)}${field('kana','フリガナ',r.kana)}${field('phone','電話番号',r.phone)}${field('contact','担当者',r.contact)}${field('officeCode','営業所コード',r.officeCode)}</div><label>住所<textarea id="address">${esc(r.address||'')}</textarea></label><p class="sub">顧客IDは自動です。名前を変えても、同じ顧客のまま在庫がつながります。</p>`}
function supplierForm(r){r=r||{};return `<div class="grid">${field('name','仕入先名',r.name,true)}${field('phone','電話番号',r.phone)}${field('fax','FAX',r.fax)}${field('contact','担当者',r.contact)}</div><label>住所<textarea id="address">${esc(r.address||'')}</textarea></label>`}
function locationSiteContext(r){
  if(!r||!r.id)return {site:null,shelves:[]}
  if(r.parentId){
    const site=state.data.locations.find(x=>x.id===r.parentId)||null
    const shelves=state.data.locations.filter(x=>x.parentId===r.parentId).map(x=>({id:x.id,name:x.name,hasStock:!!x.hasStock,active:x.active!==false}))
    return {site,shelves}
  }
  const shelves=state.data.locations.filter(x=>x.parentId===r.id).map(x=>({id:x.id,name:x.name,hasStock:!!x.hasStock,active:x.active!==false}))
  return {site:r,shelves}
}
function locationForm(r){
  r=r||{}
  const ctx=locationSiteContext(r)
  if(r.id){
    const siteName=ctx.site?ctx.site.name:r.name
    const nameField=r.parentId
      ?`<label>拠点名<input id="siteNameDisplay" value="${esc(siteName)}" readonly></label>`
      :field('siteName','拠点名',siteName,true)
    return `${nameField}
      <h2>棚・区画</h2>
      <div class="links" id="shelfRows"></div>
      <button type="button" id="addShelf">棚を追加</button>
      <p class="sub">名前の変更は、場所の呼び方だけを直します。在庫を別の場所へ移す操作ではありません。在庫がある棚は削除できません。空の行は保存時に無視します。</p>`
  }
  return `${field('siteName','拠点名','',true)}
    <h2>棚・区画</h2>
    <div class="links" id="shelfRows"></div>
    <button type="button" id="addShelf">棚を追加</button>
    <p class="sub">新しい拠点と、必要なら複数の棚を一度の保存で登録できます。棚を追加しなくても拠点だけ登録できます。すでに同じ拠点名がある場合は登録できません（既存の拠点は一覧の「開く」から直してください）。</p>`
}
function touchEditDirty(){state.editDirty=true}
function bindLocationEditor(row){
  const ctx=locationSiteContext(row)
  const editor={shelves:ctx.shelves.map(s=>({...s})),removed:[]}
  const draw=()=>{
    const box=$('#shelfRows')
    if(!box)return
    box.innerHTML=editor.shelves.map((s,i)=>`<div class="linkrow shelfline">
      <label>棚・区画名<input data-i="${i}" data-k="name" value="${esc(s.name)}" placeholder="例：棚1、1F、償却待ち" autocomplete="off"></label>
      ${s.id?`<span class="sub">場所ID ${s.id}</span>`:'<span class="sub">新規</span>'}
      ${s.hasStock
        ?`<span class="sub shelf-lock">在庫があるため削除できません</span>`
        :`<button type="button" data-remove="${i}">外す</button>`}
    </div>`).join('')||'<p class="sub">棚・区画はまだありません。「棚を追加」で行を増やせます。</p>'
    box.querySelectorAll('[data-k=name]').forEach(el=>{
      el.oninput=()=>{editor.shelves[Number(el.dataset.i)].name=el.value;touchEditDirty()}
    })
    box.querySelectorAll('[data-remove]').forEach(b=>{
      b.onclick=()=>{
        const i=Number(b.dataset.remove)
        const item=editor.shelves[i]
        if(item&&item.hasStock){$('#error').textContent='在庫がある棚・区画は削除できません。';return}
        if(item&&item.id)editor.removed.push(item.id)
        editor.shelves.splice(i,1)
        touchEditDirty()
        draw()
      }
    })
  }
  const add=$('#addShelf')
  if(add)add.onclick=()=>{editor.shelves.push({id:null,name:'',hasStock:false,active:true});touchEditDirty();draw()}
  draw()
  $('#dialog')._locationEditor=editor
}
function collectLocationShelves(){
  const editor=$('#dialog')._locationEditor
  if(!editor)return []
  const shelves=editor.shelves.map(s=>{
    const item={name:(s.name||'').trim()}
    if(s.id)item.id=s.id
    return item
  })
  ;(editor.removed||[]).forEach(id=>shelves.push({id,name:'',remove:true}))
  return shelves
}
function productForm(r){
  r=r||{sizes:[],links:[],active:true,category:'',subSupplierIds:[]}
  const subIds=new Set((r.subSupplierIds||[]).map(Number))
  const suppliers=['<option value="">未設定</option>'].concat(state.data.suppliers.filter(s=>s.active||s.id===r.supplierId||subIds.has(s.id)).map(s=>`<option value="${s.id}" ${s.id===r.supplierId?'selected':''}>${esc(s.name)}</option>`)).join('')
  const scheme=detectSizeScheme(r.sizes)
  const cat=r.category||''
  const catOpts=[['','（なし）'],['制服','制服'],['部品・資材','部品・資材'],['加工サービス','加工サービス']].map(([v,l])=>`<option value="${esc(v)}" ${cat===v?'selected':''}>${esc(l)}</option>`).join('')
  const aliases=(r.nameAliases||[]).filter(Boolean)
  const aliasBlock=aliases.length
    ?`<div class="name-aliases"><p class="excelhint"><strong>代表名:</strong> ${esc(r.name||'—')}</p><p class="excelhint"><strong>照合用別名:</strong> ${aliases.map(esc).join('、')}</p><p class="excelhint">代表名を変えても旧名は別名に残ります（後からのCSV照合用）。</p></div>`
    :`<p class="excelhint">旧商品名がある場合は照合用別名として表示されます。代表名を変えても旧名は別名に残ります。</p>`
  return `<div class="grid">${field('code','社内管理品番（空欄可）',r.code,false)}${field('makerCode','メーカー品番（空＝社内と同じ）',r.makerCode||'',false)}${field('name','商品名（代表名）',r.name,true)}${field('color','色',r.color)}${field('material','生地・素材',r.material||'')}<label>カテゴリ<select id="category">${catOpts}</select></label><label>通常の仕入先<select id="supplierId">${suppliers}</select></label></div>
    ${aliasBlock}
    ${r.id?`<label class="add-aliases">別名を追加（、区切り）<input id="addNameAliases" placeholder="例: スナッパ加工"></label>`:''}
    <fieldset class="sub-suppliers"><legend>サブ仕入先（通常以外・複数可）</legend><div id="subSupplierSelected" class="sub-supplier-tags"></div><div class="sub-supplier-picker-row"><input type="search" id="subSupplierSearch" placeholder="仕入先を検索..." style="max-width:200px;"><select id="subSupplierSelect" style="max-width:280px;"></select><button type="button" id="addSubSupplierBtn">追加</button></div><p class="excelhint">通常仕入先は1社まで。他の仕入先はサブとして残します。既存の通常仕入先の動きは変わりません。</p></fieldset>
    <p class="excelhint">通常品番は1品番=1商品です。同じ通常品番の新規登録はできません（別注・不明・空欄は例外）。品番を空にすると品番なし商品です（台帳CSV取込では部品・資材／加工サービス）。画面表示はカテゴリに応じて「品番なし」または「品番なし（要確認）」になります（その文言を品番として保存しません）。加工サービスは衣服在庫数量ではなく加工回数・単価の管理向けです。色分割登録では社内管理品番とメーカー品番を分け、発注書にはメーカー品番＋色を出します。</p>
    <div class="size-scheme" role="group" aria-label="サイズ表記の切替">
      <span class="size-scheme-label">サイズ表記</span>
      <div class="seg" id="sizeScheme">
        <button type="button" data-scheme="letter" class="${scheme==='letter'?'on':''}">アルファベット</button>
        <button type="button" data-scheme="gou" class="${scheme==='gou'?'on':''}">号数</button>
        <button type="button" data-scheme="waist" class="${scheme==='waist'?'on':''}">ウエスト</button>
      </div>
    </div>
    <p id="sizeHint">${esc(sizeSchemeHint(scheme))}</p>
    <p id="sizeUnit" class="size-unit" ${scheme==='waist'?'':'hidden'}>単位：cm</p>
    <div class="chips" id="chips"></div>
    <div class="bar"><label>特殊サイズ<input id="customSize" placeholder="${esc(sizeSchemePlaceholder(scheme))}"></label><button type="button" id="addSize">サイズを追加</button></div>
    <h2>この商品を扱う顧客</h2><div class="links" id="links"></div><button type="button" id="addLink">顧客の取扱を追加</button>
    ${r.id?'<div id="currentPriceBox" class="current-price-box"></div>':''}`
}
function resolveProductLinkCustomer(customers, customerId){
  if(customerId==null||customerId==='')return null
  const id=Number(customerId)
  if(!Number.isFinite(id)||id<=0)return null
  return (customers||[]).find(c=>Number(c.id)===id)||null
}
function bindProductEditor(row){
  const editor={sizes:[...row.sizes],links:row.links.map(l=>({...l})),scheme:detectSizeScheme(row.sizes),subSupplierIds:new Set((row.subSupplierIds||[]).map(Number))}
  const draw=()=>{
    $('#sizeScheme').querySelectorAll('button').forEach(b=>{
      b.classList.toggle('on',b.dataset.scheme===editor.scheme)
      b.onclick=()=>{if(editor.scheme===b.dataset.scheme)return;editor.scheme=b.dataset.scheme;touchEditDirty();draw()}
    })
    const hint=$('#sizeHint')
    if(hint)hint.textContent=sizeSchemeHint(editor.scheme)
    const unit=$('#sizeUnit')
    if(unit)unit.hidden=editor.scheme!=='waist'
    const custom=$('#customSize')
    if(custom)custom.placeholder=sizeSchemePlaceholder(editor.scheme)
    const shown=shownSizeChips(editor.scheme,editor.sizes)
    $('#chips').innerHTML=shown.map(s=>`<button type="button" class="${editor.sizes.includes(s)?'on':''}" data-size="${esc(s)}">${esc(s)}</button>`).join('')
    $('#chips').querySelectorAll('button').forEach(b=>b.onclick=()=>{
      const s=b.dataset.size
      editor.sizes=sizeLabelAlreadySelected(editor.sizes,s)?editor.sizes.filter(x=>x!==s):editor.sizes.concat(s)
      touchEditDirty()
      draw()
    })
    const allCustomers=state.data.customers||[]
    $('#links').innerHTML=editor.links.map((l,i)=>{
      const cust=resolveProductLinkCustomer(allCustomers,l.customerId)
      const display=cust?cust.name:(l.customerQuery||'')
      return `<div class="linkrow" data-link-i="${i}">
      ${searchPickerMarkup({label:'顧客',inputId:`linkCustomerQ${i}`,listId:`linkCustomerList${i}`,clearId:`linkCustomerClear${i}`,hintId:`linkCustomerHint${i}`,placeholder:'顧客名またはカナで検索',value:display})}
      <label>加工サービス<select data-k="processIds" data-i="${i}" multiple size="3">${processServiceOptions(l)}</select></label>
      <label>加工<input data-i="${i}" data-k="embroidery" value="${esc(l.processing??l.embroidery)}" placeholder="空欄は加工なし"></label>
      <label>区分<select data-k="handlingKind" data-i="${i}"><option${l.handlingKind==='販売'?'':' selected'}>レンタル</option><option${l.handlingKind==='販売'?' selected':''}>販売</option></select></label>
      <label class="check"><input data-i="${i}" data-k="isStandard" type="checkbox" ${l.isStandard?'checked':''}>標準加工</label>
      <label class="check"><input data-i="${i}" data-k="active" type="checkbox" ${l.active!==false?'checked':''}>使用中</label>
      <button type="button" data-remove="${i}">外す</button></div>`
    }).join('')||'<p>まだ顧客に結び付いていません。</p>'
    $('#links').querySelectorAll('[data-k]').forEach(el=>el.onchange=()=>{
      const link=editor.links[Number(el.dataset.i)]
      touchEditDirty()
      if(el.dataset.k==='embroidery')link.processing=link.embroidery=el.value.trim()
      if(el.dataset.k==='handlingKind')link.handlingKind=el.value
      if(el.dataset.k==='processIds')link.processIds=[...el.selectedOptions].map(o=>Number(o.value))
      if(el.dataset.k==='isStandard'){link.isStandard=el.checked;if(el.checked)editor.links.forEach(x=>{if(x!==link&&x.customerId===link.customerId)x.isStandard=false});draw()}
      if(el.dataset.k==='active')link.active=el.checked
    })
    $('#links').querySelectorAll('[data-remove]').forEach(b=>b.onclick=()=>{editor.links.splice(Number(b.dataset.remove),1);touchEditDirty();draw()})
    editor.links.forEach((l,i)=>{
      const input=$(`#linkCustomerQ${i}`)
      const list=$(`#linkCustomerList${i}`)
      if(!input||!list)return
      bindOpeningSearchPicker({
        input,
        list,
        clearBtn:$(`#linkCustomerClear${i}`),
        hint:$(`#linkCustomerHint${i}`),
        emptyText:'該当する顧客がありません',
        getItems:()=>filterOpeningCustomers(allCustomers,input.value).map(c=>({
          id:c.id,
          label:c.name,
          html:`<span class="dm-primary">${esc(c.name)}</span>${c.kana?`<span class="sub dm-secondary">${esc(c.kana)}</span>`:''}`,
          raw:c
        })),
        isConfirmed:()=>!!resolveProductLinkCustomer(allCustomers,l.customerId),
        confirmedLabel:()=>{
          const c=resolveProductLinkCustomer(allCustomers,l.customerId)
          return c?c.name:''
        },
        onPick:item=>{
          l.customerId=Number(item.id)
          delete l.customerQuery
          touchEditDirty()
          input.value=item.label
        },
        onClear:()=>{
          l.customerId=null
          l.customerQuery=''
          touchEditDirty()
        },
        onQueryChange:value=>{
          const confirmed=resolveProductLinkCustomer(allCustomers,l.customerId)
          if(confirmed&&value!==confirmed.name){
            l.customerId=null
            l.customerQuery=value
            touchEditDirty()
            return false
          }
          if(!confirmed)l.customerQuery=value
          return false
        }
      })
    })
  }
  $('#addSize').onclick=()=>{
    const s=$('#customSize').value.trim()
    if(!s)return
    // 完全一致のみ重複扱い。「70」があるとき「W70」は別サイズとして追加可（一括変換なし）。
    if(!sizeLabelAlreadySelected(editor.sizes,s))editor.sizes.push(s)
    $('#customSize').value=''
    touchEditDirty()
    draw()
  }
  $('#addLink').onclick=()=>{
    const first=state.data.customers.find(c=>c.active)
    if(!first){$('#error').textContent='先に顧客を登録してください。';return}
    editor.links.push({customerId:first.id,embroidery:'',isStandard:editor.links.filter(l=>l.customerId===first.id).length===0,active:true})
    touchEditDirty()
    draw()
  }
  const renderSubSuppliers=()=>{
    const container=$('#subSupplierSelected')
    if(!container)return
    const primaryId=$('#supplierId')?Number($('#supplierId').value):null
    if(primaryId)editor.subSupplierIds.delete(primaryId)
    const ids=[...editor.subSupplierIds]
    if(!ids.length){
      container.innerHTML='<span class="sub-supplier-empty-hint">未選択（通常仕入先のみ）</span>'
    }else{
      container.innerHTML=ids.map(id=>{
        const sup=state.data.suppliers.find(s=>Number(s.id)===id)
        const name=sup?sup.name:`ID:${id}`
        return `<span class="sub-supplier-tag">${esc(name)}<button type="button" class="del-sub" data-del-sub="${id}" title="削除">×</button></span>`
      }).join('')
      container.querySelectorAll('[data-del-sub]').forEach(btn=>{
        btn.onclick=()=>{
          editor.subSupplierIds.delete(Number(btn.dataset.delSub))
          touchEditDirty()
          renderSubSuppliers()
          updateSubSupplierOptions()
        }
      })
    }
  }
  const updateSubSupplierOptions=()=>{
    const sel=$('#subSupplierSelect')
    const searchInput=$('#subSupplierSearch')
    if(!sel)return
    const q=(searchInput?searchInput.value:'').trim().toLowerCase()
    const primaryId=$('#supplierId')?Number($('#supplierId').value):null
    const candidates=state.data.suppliers.filter(s=>{
      if(!s.active && !editor.subSupplierIds.has(Number(s.id)))return false
      if(primaryId && Number(s.id)===primaryId)return false
      if(editor.subSupplierIds.has(Number(s.id)))return false
      if(!q)return true
      const name=(s.name||'').toLowerCase()
      const kana=(s.kana||'').toLowerCase()
      return name.includes(q) || kana.includes(q)
    })
    sel.innerHTML=['<option value="">仕入先を選択して追加...</option>'].concat(
      candidates.map(s=>`<option value="${s.id}">${esc(s.name)}</option>`)
    ).join('')
  }
  const addSubBtn=$('#addSubSupplierBtn')
  const subSel=$('#subSupplierSelect')
  const subSearch=$('#subSupplierSearch')
  const doAddSub=()=>{
    if(!subSel)return
    const val=Number(subSel.value)
    if(val){
      editor.subSupplierIds.add(val)
      touchEditDirty()
      renderSubSuppliers()
      updateSubSupplierOptions()
    }
  }
  if(addSubBtn)addSubBtn.onclick=doAddSub
  if(subSel)subSel.onchange=doAddSub
  if(subSearch)subSearch.oninput=()=>{updateSubSupplierOptions()}
  const supplierEl=$('#supplierId')
  if(supplierEl)supplierEl.onchange=()=>{
    const primary=Number(supplierEl.value)
    if(primary && editor.subSupplierIds.has(primary)){
      editor.subSupplierIds.delete(primary)
    }
    touchEditDirty()
    renderSubSuppliers()
    updateSubSupplierOptions()
  }
  renderSubSuppliers()
  updateSubSupplierOptions()
  draw()
  $('#dialog')._editor=editor
}
function readForm(row){
  const title=$('#dialog h2').textContent
  const active=row?row.active!==false:true
  if(title.includes('顧客'))return {id:row&&row.id,name:$('#name').value,kana:$('#kana').value,phone:$('#phone').value,contact:$('#contact').value,officeCode:$('#officeCode')?$('#officeCode').value:'',address:$('#address').value,active}
  if(title.includes('仕入先'))return {id:row&&row.id,name:$('#name').value,phone:$('#phone').value,fax:$('#fax')?$('#fax').value:'',contact:$('#contact').value,address:$('#address').value,active}
  if(title.includes('保管場所')||title.includes('拠点を新しく登録')){
    const shelves=collectLocationShelves()
    const active=row?row.active!==false:true
    if(row&&row.id){
      const siteId=row.parentId||row.id
      const siteNameEl=$('#siteName')
      const display=$('#siteNameDisplay')
      const siteName=siteNameEl?siteNameEl.value:(display?display.value:'')
      return {id:siteId,siteName,shelves,active:row.parentId?(state.data.locations.find(x=>x.id===siteId)||{active:true}).active!==false:active}
    }
    // 新規は常に create-only（既存IDを付けない）。同名はサーバーが拒否する。
    return {siteName:($('#siteName')&&$('#siteName').value)||'',shelves,active}
  }
  const editor=$('#dialog')._editor
  const supplier=$('#supplierId').value
  const subSupplierIds=editor&&editor.subSupplierIds?[...editor.subSupplierIds]:[]
  const links=(editor.links||[]).map(l=>{
    const cid=Number(l.customerId)
    if(!Number.isFinite(cid)||cid<=0||!resolveProductLinkCustomer(state.data.customers,cid)){
      throw new Error('取扱の顧客を候補から選んでください。入力した文字だけでは保存できません。')
    }
    return {customerId:cid,embroidery:String(l.processing??l.embroidery??'').trim(),handlingKind:l.handlingKind||'レンタル',isStandard:!!l.isStandard,active:l.active!==false,processIds:linkProcessIds(l)}
  })
  const categoryEl=$('#category')
  const makerEl=$('#makerCode')
  return {id:row&&row.id,code:$('#code').value,makerCode:makerEl?makerEl.value:'',name:$('#name').value,color:$('#color').value,material:($('#material')&&$('#material').value)||'',category:categoryEl?categoryEl.value:'',supplierId:supplier?Number(supplier):null,subSupplierIds,sizes:editor.sizes,links,active,addNameAliases:(($('#addNameAliases')&&$('#addNameAliases').value)||'').split(/[、,，]/).map(x=>x.trim()).filter(Boolean)}
}
function searchPickerMarkup({label,inputId,listId,clearId,hintId,placeholder,value,required=true}){
  const req=required?'（必須）':''
  return `<label class="search-picker">${esc(label)}${req}
      <div class="search-picker-control">
        <input id="${inputId}" type="search" autocomplete="off" spellcheck="false" role="combobox" aria-expanded="false" aria-autocomplete="list" aria-controls="${listId}" placeholder="${esc(placeholder)}" value="${esc(value||'')}">
        <button type="button" class="quiet search-picker-clear" id="${clearId}" ${value?'':'hidden'}>クリア</button>
      </div>
      <ul id="${listId}" class="search-picker-list" role="listbox" hidden></ul>
      <p class="search-picker-hint" id="${hintId}"></p>
    </label>`
}
function bindOpeningSearchPicker({input,list,clearBtn,hint,getItems,emptyText,isConfirmed,confirmedLabel,onPick,onClear,onQueryChange,unconfirmedText='候補から選んで確定してください（入力だけでは保存できません）'}){
  let active=-1
  let open=false
  const setHint=(text,confirmed)=>{
    if(!hint)return
    hint.textContent=text||''
    hint.classList.toggle('is-confirmed',!!confirmed)
  }
  const close=()=>{
    open=false
    active=-1
    list.hidden=true
    list.innerHTML=''
    input.setAttribute('aria-expanded','false')
  }
  const paintList=()=>{
    const items=getItems()
    list.innerHTML=''
    if(!items.length){
      list.innerHTML=`<li class="search-picker-empty">${esc(emptyText)}</li>`
    }else{
      items.forEach((item,i)=>{
        const li=document.createElement('li')
        li.setAttribute('role','presentation')
        const btn=document.createElement('button')
        btn.type='button'
        btn.setAttribute('role','option')
        btn.dataset.index=String(i)
        btn.id=`${list.id}-opt-${i}`
        if(i===active)btn.classList.add('is-active')
        btn.innerHTML=item.html||esc(item.label)
        btn.onmousedown=e=>e.preventDefault()
        btn.onclick=()=>{onPick(item);close();syncChrome()}
        li.appendChild(btn)
        list.appendChild(li)
      })
    }
    list.hidden=false
    open=true
    input.setAttribute('aria-expanded','true')
    const current=active>=0&&items[active]?`${list.id}-opt-${active}`:null
    if(current)input.setAttribute('aria-activedescendant',current)
    else input.removeAttribute('aria-activedescendant')
    const picker=input.closest('.search-picker')
    const body=picker&&picker.closest('.dialogbody')
    if(picker&&body){
      const listH=Math.min(220,(list.scrollHeight||220)+8)
      const prect=picker.getBoundingClientRect()
      const brect=body.getBoundingClientRect()
      if(prect.bottom+listH>brect.bottom)body.scrollTop+=(prect.bottom+listH-brect.bottom)+12
      else if(prect.top<brect.top)body.scrollTop-=(brect.top-prect.top)+8
    }
  }
  const syncChrome=()=>{
    const confirmed=isConfirmed()
    if(clearBtn)clearBtn.hidden=!confirmed&&!String(input.value||'').trim()
    if(confirmed)setHint('選択済み: '+confirmedLabel(),true)
    else if(String(input.value||'').trim())setHint(unconfirmedText,false)
    else setHint('',false)
  }
  const move=(delta)=>{
    const items=getItems()
    if(!items.length){paintList();return}
    if(!open)paintList()
    active=(active+delta+items.length)%items.length
    paintList()
    const el=list.querySelector('.is-active')
    if(el&&el.scrollIntoView)el.scrollIntoView({block:'nearest'})
  }
  input.onfocus=()=>{paintList();syncChrome()}
  input.oninput=()=>{
    if(typeof onQueryChange==='function'&&onQueryChange(input.value))return
    active=-1
    paintList()
    syncChrome()
  }
  input.onkeydown=e=>{
    if(e.key==='ArrowDown'){e.preventDefault();move(1);return}
    if(e.key==='ArrowUp'){e.preventDefault();move(-1);return}
    if(e.key==='Enter'){
      const items=getItems()
      if(open&&active>=0&&items[active]){e.preventDefault();onPick(items[active]);close();syncChrome();return}
      if(open&&items.length===1){e.preventDefault();onPick(items[0]);close();syncChrome();return}
      return
    }
    if(e.key==='Escape'){if(open){e.preventDefault();close()}}
  }
  input.onblur=()=>setTimeout(()=>{if(!list.contains(document.activeElement))close()},120)
  if(clearBtn)clearBtn.onclick=()=>{onClear();input.value='';close();syncChrome();input.focus()}
  syncChrome()
  return {syncChrome,close}
}
function openingLocationSelection(){
  const locations=state.data.locations||[]
  const sites=locations.filter(l=>!l.parentId&&l.active)
  let siteId=state.opening.siteId!=null&&state.opening.siteId!==''?Number(state.opening.siteId):null
  let shelfId=state.opening.shelfId!=null&&state.opening.shelfId!==''?String(state.opening.shelfId):''
  const saved=state.opening.locationId!=null&&state.opening.locationId!==''?Number(state.opening.locationId):null
  if(saved!=null&&(siteId==null||Number.isNaN(siteId))){
    const loc=locations.find(l=>l.id===saved)
    if(loc){
      if(loc.parentId){siteId=loc.parentId;shelfId=String(loc.id)}
      else{siteId=loc.id;shelfId=String(loc.id)}
    }
  }
  if(siteId==null||Number.isNaN(siteId)||!sites.some(s=>s.id===siteId)){
    siteId=sites[0]?sites[0].id:null
    shelfId=''
  }
  const shelves=siteId==null?[]:locations.filter(l=>l.parentId===siteId&&l.active)
  const requireShelf=shelves.length>0
  const options=[]
  if(requireShelf&&saved===siteId){
    options.push({id:siteId,name:'棚指定なし',siteOnly:true})
  }
  shelves.forEach(s=>options.push({id:s.id,name:s.name,siteOnly:false}))
  if(requireShelf){
    const ok=options.some(o=>String(o.id)===String(shelfId))
    if(!ok)shelfId=''
  }else{
    shelfId=siteId==null?'':String(siteId)
  }
  let locationId=null
  if(siteId!=null){
    if(!requireShelf)locationId=siteId
    else if(shelfId!=='')locationId=Number(shelfId)
  }
  return {sites,siteId,shelves:options,requireShelf,shelfId,locationId}
}
function openingLocationFields(sel){
  const siteOpts=sel.sites.map(s=>`<option value="${s.id}" ${s.id===sel.siteId?'selected':''}>${esc(s.name)}</option>`).join('')
  const shelfOpts=sel.requireShelf
    ?`<option value="">選んでください</option>`+sel.shelves.map(s=>`<option value="${s.id}" ${String(s.id)===String(sel.shelfId)?'selected':''}>${esc(s.name)}</option>`).join('')
    :''
  return `<label>拠点（必須）<select id="openingSite">${siteOpts||'<option value="">拠点がありません</option>'}</select></label>
      <label id="openingShelfLabel" ${sel.requireShelf?'':'hidden'}>棚・区画（必須）<select id="openingShelf">${shelfOpts}</select></label>
      <input type="hidden" id="locationId" value="${sel.locationId==null?'':sel.locationId}">`
}
function opening(){
  const all=(state.openings&&state.openings.entries)||[]
  const q=state.openingListQ||''
  const entries=typeof filterOpeningListEntries==='function'?filterOpeningListEntries(all,q):all
  const limit=state.openingLimit||200
  const visibleEntries=entries.slice(0,limit)
  const emptyMsg=all.length&&!entries.length?'該当する初期在庫はありません':'登録された初期在庫はまだありません。'
  const countLabel=q.trim()?`${entries.length} / ${all.length}件`:`${all.length}件`
  $('#main').innerHTML=`<section class="panel">
    <div class="bar">
      <label class="opening-list-search">検索<input id="openingListQ" value="${esc(q)}" placeholder="顧客名・品番・商品名で検索" aria-label="顧客名・品番・商品名で検索"></label>
      <span class="opening-list-count" id="openingListCount">${esc(countLabel)}</span>
      <button type="button" class="primary" id="openOpeningRegister">初期在庫を登録</button>
      ${excelTools('opening')}
    </div>
    ${excelExportNotice()}
    ${listNote('初期在庫一覧','ここは登録した初期在庫の一覧です。現在数量の集計は「在庫一覧」で確認します。数量は登録時（訂正後は訂正後）の数量です。')}
    ${listPagerHtml(visibleEntries.length,entries.length)}
    <div class="list-stage" id="stockliststage"><div class="tablewrap"><table><thead><tr><th>顧客</th><th>商品</th><th>加工</th><th>サイズ</th><th>状態</th><th>数量</th><th>仕入単価</th><th>保管場所</th></tr></thead><tbody>
      ${visibleEntries.map(e=>`<tr>
        <td class="dm-primary">${esc(e.customerName)}</td>
        <td>${esc(e.code)} ${esc(e.productName)} ${esc(e.color)}<span class="sub dm-secondary">商品ID ${e.productId}</span></td>
        <td>${esc(e.embroideryLabel)}</td>
        <td>${esc(e.size)}</td>
        <td>${esc(e.conditionLabel||conditionLabel(e.condition))}</td>
        <td class="qty">${num(e.qty)}</td>
        <td class="money">${yen(e.unitCost)}</td>
        <td>${esc(e.locationLabel)}</td>
      </tr>`).join('')||`<tr><td colspan="8">${emptyMsg}</td></tr>`}
    </tbody></table></div><div class="list-grid" id="stocklistgrid" hidden></div></div>
    ${listPagerHtml(visibleEntries.length,entries.length)}
  </section>`
  const stage=$('#stockliststage')
  const mode=mountStockDisplay(stage,'opening',()=>paint())
  const grid=$('#stocklistgrid')
  if(grid){
    grid.hidden=mode!=='grid'
    if(mode==='grid')grid.innerHTML=visibleEntries.length?visibleEntries.map(e=>`<article class="dm-card"><div class="dm-primary">${esc(e.customerName)}</div><div class="dm-secondary">${esc(e.code)} ${esc(e.productName)} ${esc(e.color)} · 商品ID ${e.productId}</div><div class="dm-meta"><span>${esc(e.embroideryLabel)}</span><span>${esc(e.size)}</span><span>${esc(e.conditionLabel||conditionLabel(e.condition))}</span><span>${num(e.qty)}</span><span class="money">${yen(e.unitCost)}</span></div><div class="dm-secondary">${esc(e.locationLabel)}</div></article>`).join(''):`<div class="dm-empty">${emptyMsg}</div>`
  }
  if(stage&&typeof DisplayMode!=='undefined')DisplayMode.apply(stage,stockScreenId('opening'))
  document.querySelectorAll('#main .list-pager').forEach(p=>bindListPager(p,()=>state.openingLimit||200,v=>{state.openingLimit=v}))
  $('#openOpeningRegister').onclick=()=>openOpeningRegister()
  const search=$('#openingListQ')
  if(search)search.oninput=e=>{const pos=e.target.selectionStart;state.openingListQ=e.target.value;state.openingLimit=200;paint();const qEl=$('#openingListQ');if(qEl){qEl.focus();qEl.setSelectionRange(pos,pos)}}
  bindExcel('opening')
}
function isInboundRegister(){return state.stockRegisterKind==='inbound'}
function bindOpeningDialogCancel(dlg){
  dlg.oncancel=ev=>{
    if(state.openingHandleForm){
      ev.preventDefault()
      cancelOpeningHandleCreate()
      return
    }
    if(state.openingDirty&&!window.confirm('入力中の内容を破棄しますか？')){ev.preventDefault();return}
    dlg.innerHTML=''
    state.openingDirty=false
    state.openingHandleForm=null
  }
}
function openOpeningRegister(){
  const dlg=openingDialogEl()
  if(!dlg)return
  state.stockRegisterKind='opening'
  state.openingDirty=false
  state.openingHandleForm=null
  mountOpeningRegisterForm()
  if(!dlg.open)dlg.showModal()
  bindOpeningDialogCancel(dlg)
}
/** 「一覧にない商品を入庫」→ 初期在庫と同型の通常入庫フォーム（kind=inbound）。 */
function openNormalInboundRegister(){
  if(!stockCanWrite()){toast('閲覧専用のため、入庫できません。');return}
  const dlg=openingDialogEl()
  if(!dlg)return
  state.stockRegisterKind='inbound'
  state.openingDirty=false
  state.openingHandleForm=null
  const keepLoc={
    condition:(state.opening&&state.opening.condition)==='used'?'used':'new',
    siteId:state.opening&&state.opening.siteId!=null?state.opening.siteId:'',
    shelfId:state.opening&&state.opening.shelfId!=null?state.opening.shelfId:'',
    locationId:state.opening&&state.opening.locationId!=null?state.opening.locationId:'',
    receivedOn:(state.opening&&state.opening.receivedOn)||todayISO(),
  }
  state.opening=keepLoc
  mountOpeningRegisterForm()
  if(!dlg.open)dlg.showModal()
  bindOpeningDialogCancel(dlg)
}
function cancelOpeningHandleCreate(){
  state.openingHandleForm=null
  mountOpeningRegisterForm()
}
function openOpeningHandleCreate(){
  state.openingHandleForm={
    customerId:null,
    customerQuery:'',
    productId:null,
    productQuery:'',
    embroidery:'',
    saving:false
  }
  mountOpeningRegisterForm()
}
function mountOpeningHandleCreateForm(dlg){
  const draft=state.openingHandleForm||{}
  const customer=resolveConfirmedOpeningCustomer(state.data.customers,draft.customerId)
  const product=resolveConfirmedOpeningProduct(state.data.products,draft.productId)
  const customerQuery=customer?customer.name:(draft.customerQuery||'')
  const productQuery=product?productPickerLabel(product):(draft.productQuery||'')
  dlg.innerHTML=`<div class="dialoghead"><h2>取扱を新しく登録</h2><button type="button" id="closeHandleCreate" class="quiet">キャンセル</button></div>
    <div class="dialogbody">
      <p class="provisional">顧客と商品は台帳から選びます。未登録の名前では自動作成しません。保存するのは顧客・商品・加工の紐づけだけで、在庫の枚数は増えません。</p>
      <div class="grid">
        ${searchPickerMarkup({label:'顧客',inputId:'handleCustomerQuery',listId:'handleCustomerOptions',clearId:'handleCustomerClear',hintId:'handleCustomerHint',placeholder:'顧客名またはカナで検索',value:customerQuery})}
        ${searchPickerMarkup({label:'商品',inputId:'handleProductQuery',listId:'handleProductOptions',clearId:'handleProductClear',hintId:'handleProductHint',placeholder:'品番・商品名・色・仕入先で検索',value:productQuery})}
        <label>加工<input id="handleEmbroidery" maxlength="80" placeholder="空欄は加工なし" value="${esc(draft.embroidery||'')}"></label>
        <label>区分<select id="handleKind"><option${draft.handlingKind==='販売'?'':' selected'}>レンタル</option><option${draft.handlingKind==='販売'?' selected':''}>販売</option></select></label>
      </div>
      <p class="sub">顧客・商品が一覧に無いときは、先にそれぞれの台帳で登録してください。</p>
      <p id="error"></p>
    </div>
    <div class="dialogactions"><button type="button" id="cancelHandleCreate">キャンセル</button><button type="button" class="primary" id="saveHandleCreate">取扱を保存</button></div>`
  const root=dlg
  const customerInput=$('#handleCustomerQuery',root)
  const productInput=$('#handleProductQuery',root)
  bindOpeningSearchPicker({
    input:customerInput,
    list:$('#handleCustomerOptions',root),
    clearBtn:$('#handleCustomerClear',root),
    hint:$('#handleCustomerHint',root),
    emptyText:'該当する顧客がありません。先に顧客台帳で登録してください',
    getItems:()=>filterOpeningCustomers(state.data.customers,customerInput.value).map(c=>({
      id:c.id,
      label:c.name,
      html:`<span class="dm-primary">${esc(c.name)}</span>${c.kana?`<span class="sub dm-secondary">${esc(c.kana)}</span>`:''}`,
      raw:c
    })),
    isConfirmed:()=>!!resolveConfirmedOpeningCustomer(state.data.customers,draft.customerId),
    confirmedLabel:()=>{
      const c=resolveConfirmedOpeningCustomer(state.data.customers,draft.customerId)
      return c?c.name:''
    },
    onPick:item=>{
      draft.customerId=String(item.id)
      draft.customerQuery=item.label
      mountOpeningRegisterForm()
    },
    onClear:()=>{draft.customerId=null;draft.customerQuery='';mountOpeningRegisterForm()},
    onQueryChange:value=>{
      const confirmed=resolveConfirmedOpeningCustomer(state.data.customers,draft.customerId)
      if(confirmed&&value!==confirmed.name){
        draft.customerId=null
        draft.customerQuery=value
        mountOpeningRegisterForm()
        const el=$('#handleCustomerQuery',openingDialogEl())
        if(el){el.focus();const n=el.value.length;el.setSelectionRange(n,n)}
        return true
      }
      draft.customerQuery=value
      return false
    }
  })
  bindOpeningSearchPicker({
    input:productInput,
    list:$('#handleProductOptions',root),
    clearBtn:$('#handleProductClear',root),
    hint:$('#handleProductHint',root),
    emptyText:'該当する商品がありません。先に商品台帳で登録してください',
    getItems:()=>filterOpeningProducts(state.data.products,productInput.value).map(p=>({
      id:p.id,
      label:productPickerLabel(p),
      html:`<span class="dm-primary">${esc(p.code)} ${esc(p.name)}</span><span class="sub dm-secondary">${esc(p.color||'')} / ${esc(p.supplierName||'仕入先未設定')} · No. ${esc(p.displayNo||String(p.id))}</span>`,
      raw:p
    })),
    isConfirmed:()=>!!resolveConfirmedOpeningProduct(state.data.products,draft.productId),
    confirmedLabel:()=>{
      const p=resolveConfirmedOpeningProduct(state.data.products,draft.productId)
      return p?productPickerLabel(p):''
    },
    onPick:item=>{
      draft.productId=String(item.id)
      draft.productQuery=item.label
      mountOpeningRegisterForm()
    },
    onClear:()=>{draft.productId=null;draft.productQuery='';mountOpeningRegisterForm()},
    onQueryChange:value=>{
      const confirmed=resolveConfirmedOpeningProduct(state.data.products,draft.productId)
      if(confirmed&&value!==productPickerLabel(confirmed)){
        draft.productId=null
        draft.productQuery=value
        mountOpeningRegisterForm()
        const el=$('#handleProductQuery',openingDialogEl())
        if(el){el.focus();const n=el.value.length;el.setSelectionRange(n,n)}
        return true
      }
      draft.productQuery=value
      return false
    }
  })
  $('#handleEmbroidery',root).oninput=e=>{draft.embroidery=e.target.value}
  $('#handleKind',root).onchange=e=>{draft.handlingKind=e.target.value}
  const cancel=()=>cancelOpeningHandleCreate()
  $('#closeHandleCreate',root).onclick=cancel
  $('#cancelHandleCreate',root).onclick=cancel
  $('#saveHandleCreate',root).onclick=async()=>{
    const err=$('#error',root)
    const button=$('#saveHandleCreate',root)
    if(draft.saving)return
    try{
      const c=resolveConfirmedOpeningCustomer(state.data.customers,draft.customerId)
      if(!c)throw Error('顧客を候補から選んで確定してください。未登録の名前では作成できません。')
      const p=resolveConfirmedOpeningProduct(state.data.products,draft.productId)
      if(!p)throw Error('商品を候補から選んで確定してください。未登録の名前では作成できません。')
      draft.saving=true
      button.disabled=true
      const result=await api('/api/customer-products',{
        customerId:Number(c.id),
        productId:Number(p.id),
        embroidery:String(draft.embroidery||'').trim(),
        handlingKind:draft.handlingKind||'レンタル'
      })
      state.data=await api('/api/bootstrap')
      const handles=openingHandlesFromData(state.data)
      const selected=resolveConfirmedOpeningHandle(handles,result.id)
      if(!selected)throw Error('取扱は保存されましたが、候補に反映できませんでした。画面を開き直してください。')
      state.opening=selectOpeningHandle(state.opening,selected)
      state.openingHandleForm=null
      touchOpeningDirty()
      const backLabel=isInboundRegister()?'通常入庫':'初期在庫'
      toast(result.already?`同じ取扱が既にあったため、それを選びました。在庫はまだ増やしていません。`:`取扱を登録し、${backLabel}の入力に戻しました。在庫はまだ増やしていません。`)
      mountOpeningRegisterForm()
    }catch(e){
      draft.saving=false
      button.disabled=false
      if(err)err.textContent=e.message
    }
  }
}
function mountOpeningRegisterForm(){
  const dlg=openingDialogEl()
  if(!dlg)return
  if(state.openingHandleForm){
    mountOpeningHandleCreateForm(dlg)
    return
  }
  const inbound=isInboundRegister()
  const handles=openingHandlesFromData(state.data)
  const selected=resolveConfirmedOpeningHandle(handles,state.opening.handleId)
  const handleQuery=selected?handlePickerLabel(selected):(state.opening.handleQuery||'')
  const peers=selected?handles.filter(h=>Number(h.customerId)===Number(selected.customerId)&&Number(h.product.id)===Number(selected.product.id)):[]
  const locSel=openingLocationSelection()
  state.opening.siteId=locSel.siteId==null?'':String(locSel.siteId)
  state.opening.shelfId=locSel.shelfId
  state.opening.locationId=locSel.locationId==null?'':String(locSel.locationId)
  const unknownChecked=state.opening.unknown===false?false:true
  const sizeNotice=state.opening.sizeNotice||''
  const title=inbound?'通常入庫':'初期在庫'
  const openingHints=inbound?'':`<p class="excelhint">記入用Excelの各シートに、顧客・仕入先・商品・取扱・保管場所・初期在庫を書けます。同じファイルをもう一度読むと台帳は空欄以外を更新し、同じ初期在庫は増やしません。数量を変えた初期在庫は、別の初期在庫として追加されます。</p>
    <p class="provisional">入荷日が分からない初期在庫は、架空の日付で埋めず「入荷日不明」にします。運用開始後の入荷より先に払い出す想定です。初期在庫同士の順番が不明なときは、払出し順の小さい番号から出します。仕入単価の安さでは順番を決めません。</p>`
  const inboundHints=inbound?`<p class="notice">通常入庫として記録します。在庫基準日・入荷日不明・払出し順は使いません。入荷日は必須です。履歴・期間集計では「入庫」として初期在庫と区別されます。</p>`:''
  const dateFields=inbound
    ?`<div class="grid">
      ${openingLocationFields(locSel)}
      <label>入荷日（必須）<input id="receivedOn" type="date" value="${esc(state.opening.receivedOn||todayISO())}"></label>
      <label>状態（必須）${conditionSelectHtml('openingCondition',state.opening.condition||'new')}</label>
    </div>
    <label>備考（任意）<input id="inboundNote" value="${esc(state.opening.note||'')}"></label>`
    :`<div class="grid">
      ${openingLocationFields(locSel)}
      <label>在庫基準日（必須）<input id="basisDate" type="date" value="${esc(state.opening.basis||'')}"></label>
      <label>状態（必須）${conditionSelectHtml('openingCondition',state.opening.condition||'new')}</label>
    </div>
    <label class="check"><input id="unknown" type="checkbox" ${unknownChecked?'checked':''}>入荷日不明</label>
    <div class="grid"><label>入荷日<input id="receivedOn" type="date" value="${esc(state.opening.receivedOn||'')}"></label><label>入荷日不明のときの払出し順<input id="payoutOrder" inputmode="numeric" value="${esc(state.opening.payoutOrder||'1')}"></label></div>`
  dlg.innerHTML=`<div class="dialoghead"><h2>${title}</h2><button type="button" id="closeOpeningForm" class="quiet">閉じる</button></div>
    <div class="dialogbody">
    ${openingHints}${inboundHints}
    <div class="opening-handle-block">
      ${searchPickerMarkup({label:'取扱',inputId:'handleQuery',listId:'handleOptions',clearId:'handleClear',hintId:'handleHint',placeholder:'顧客名・品番・商品名・加工で検索',value:handleQuery})}
      <div class="opening-handle-tools">
        <button type="button" class="quiet" id="openHandleCreate">取扱を新しく登録</button>
        <p class="opening-handle-empty-guide" id="handleEmptyGuide">候補が無いときは「取扱を新しく登録」から、登録済みの顧客と商品を選んで追加できます。顧客・商品そのものは各台帳で先に登録してください。</p>
      </div>
    </div>
    ${dateFields}
    <p class="notice" id="conditionHint">状態は新品を初期選択しています。同じ取扱・サイズ・場所でも、新品と中古は別々に登録できます。</p>
    <p id="standardNote"></p>
    <p id="sizeNotice" class="notice" ${sizeNotice?'':'hidden'}>${esc(sizeNotice)}</p>
    <h2>サイズごとの数量と仕入単価</h2>
    <div id="sizerows"></div>
    <div class="bar"><label>この商品にサイズを追加<input id="extraSize"></label><button type="button" id="addExtra">追加</button></div>
    <p id="error"></p>
  </div>
  <div class="dialogactions"><button type="button" id="cancelOpeningForm">閉じる</button><button type="button" class="primary" id="confirmOpen">保存前に確認</button></div>`
  const root=dlg
  const drawSizes=()=>{
    const product=selected&&selected.product
    if(!product){$('#sizerows',root).innerHTML='<p>取扱を候補から選んでください。未登録なら「取扱を新しく登録」から追加できます。</p>';$('#standardNote',root).textContent=' ';return}
    const rows=state.opening.lines&&state.opening.lines.productId===product.id?state.opening.lines.rows:product.sizes.map(size=>({size,qty:'',unitCost:''}))
    state.opening.lines={productId:product.id,rows}
    $('#sizerows',root).innerHTML=rows.map((line,i)=>`<div class="sizerow"><strong>${esc(line.size)}</strong><label>数量<input data-i="${i}" data-k="qty" inputmode="numeric" value="${esc(line.qty)}"></label><label>仕入単価（円）<input data-i="${i}" data-k="unitCost" inputmode="numeric" value="${esc(line.unitCost)}"></label><button type="button" data-addprice="${i}">別の単価</button></div>`).join('')
    $('#sizerows',root).querySelectorAll('input').forEach(el=>el.oninput=()=>{rows[Number(el.dataset.i)][el.dataset.k]=el.value;touchOpeningDirty()})
    $('#sizerows',root).querySelectorAll('[data-addprice]').forEach(b=>b.onclick=()=>{const i=Number(b.dataset.addprice);rows.splice(i+1,0,{size:rows[i].size,qty:'',unitCost:''});state.opening.lines.rows=rows;touchOpeningDirty();drawSizes()})
    const standard=$('#standardNote',root)
    standard.textContent=selected&&selected.isStandard&&peers.length===1?'この顧客はこの加工だけを使う標準加工です。入出荷では、毎回選び直さなくてよい形で登録されています。':selected?'加工ありとなしを併用する顧客では、加工ごとに在庫を分けています。':' '
  }
  const syncUnknown=()=>{
    if(inbound)return
    const on=$('#unknown',root).checked
    state.opening.unknown=on
    $('#receivedOn',root).disabled=on
    $('#payoutOrder',root).disabled=!on
    if(on){$('#receivedOn',root).value='';state.opening.receivedOn=''}
  }
  const syncLocationState=()=>{
    const next=openingLocationSelection()
    state.opening.siteId=next.siteId==null?'':String(next.siteId)
    state.opening.shelfId=next.shelfId
    state.opening.locationId=next.locationId==null?'':String(next.locationId)
    const hidden=$('#locationId',root)
    if(hidden)hidden.value=state.opening.locationId
  }
  const requestClose=async()=>{
    if(!(await ensureLeaveOpeningForm()))return
  }
  $('#closeOpeningForm',root).onclick=requestClose
  $('#cancelOpeningForm',root).onclick=requestClose
  $('#openHandleCreate',root).onclick=()=>openOpeningHandleCreate()
  const handleInput=$('#handleQuery',root)
  const emptyGuide=$('#handleEmptyGuide',root)
  const refreshEmptyGuide=()=>{
    if(!emptyGuide)return
    const q=String(handleInput.value||'').trim()
    const hits=filterOpeningHandles(handles,handleInput.value)
    const show=!selected&&(q?hits.length===0:handles.length===0)
    emptyGuide.hidden=!show
  }
  bindOpeningSearchPicker({
    input:handleInput,
    list:$('#handleOptions',root),
    clearBtn:$('#handleClear',root),
    hint:$('#handleHint',root),
    emptyText:'該当する取扱がありません。「取扱を新しく登録」から追加できます',
    getItems:()=>filterOpeningHandles(handles,handleInput.value).map(h=>({
      id:h.id,
      label:handlePickerLabel(h),
      html:`<span class="dm-primary">${esc(h.customer.name)}／${esc(h.product.code)}／${esc(h.product.name)}</span><span class="sub dm-secondary">${esc(h.product.color||'')}／${esc(specLabel(h.embroidery))}${h.isStandard?'／標準':''}</span>`,
      raw:h
    })),
    isConfirmed:()=>!!resolveConfirmedOpeningHandle(handles,state.opening.handleId),
    confirmedLabel:()=>{
      const h=resolveConfirmedOpeningHandle(handles,state.opening.handleId)
      return h?handlePickerLabel(h):''
    },
    onPick:item=>{
      state.opening=selectOpeningHandle(state.opening,item.raw||resolveConfirmedOpeningHandle(handles,item.id))
      touchOpeningDirty()
      mountOpeningRegisterForm()
    },
    onClear:()=>{state.opening=clearOpeningHandleSelection(state.opening);touchOpeningDirty();mountOpeningRegisterForm()},
    onQueryChange:value=>{
      touchOpeningDirty()
      const confirmed=resolveConfirmedOpeningHandle(handles,state.opening.handleId)
      if(confirmed&&value!==handlePickerLabel(confirmed)){
        state.opening=clearOpeningHandleSelection(state.opening)
        state.opening.handleQuery=value
        mountOpeningRegisterForm()
        const el=$('#handleQuery',openingDialogEl())
        if(el){el.focus();const n=el.value.length;el.setSelectionRange(n,n)}
        return true
      }
      state.opening.handleQuery=value
      refreshEmptyGuide()
      return false
    }
  })
  const origFocus=handleInput.onfocus
  handleInput.onfocus=e=>{if(typeof origFocus==='function')origFocus(e);refreshEmptyGuide()}
  refreshEmptyGuide()
  const unknownEl=$('#unknown',root)
  if(unknownEl)unknownEl.onchange=()=>{touchOpeningDirty();syncUnknown()}
  const basisEl=$('#basisDate',root)
  if(basisEl)basisEl.onchange=()=>{state.opening.basis=$('#basisDate',root).value;touchOpeningDirty()}
  const condEl=$('#openingCondition',root)
  if(condEl){
    if(!state.opening.condition)state.opening.condition='new'
    condEl.value=state.opening.condition==='used'?'used':'new'
    condEl.onchange=()=>{state.opening.condition=condEl.value;touchOpeningDirty()}
  }
  const receivedEl=$('#receivedOn',root)
  if(receivedEl)receivedEl.oninput=()=>{state.opening.receivedOn=$('#receivedOn',root).value;touchOpeningDirty()}
  const payoutEl=$('#payoutOrder',root)
  if(payoutEl)payoutEl.oninput=()=>{state.opening.payoutOrder=$('#payoutOrder',root).value;touchOpeningDirty()}
  const noteEl=$('#inboundNote',root)
  if(noteEl)noteEl.oninput=()=>{state.opening.note=$('#inboundNote',root).value;touchOpeningDirty()}
  const siteEl=$('#openingSite',root)
  if(siteEl)siteEl.onchange=()=>{
    state.opening.siteId=siteEl.value
    state.opening.shelfId=''
    state.opening.locationId=''
    touchOpeningDirty()
    mountOpeningRegisterForm()
  }
  const shelfEl=$('#openingShelf',root)
  if(shelfEl)shelfEl.onchange=()=>{
    state.opening.shelfId=shelfEl.value
    touchOpeningDirty()
    syncLocationState()
  }
  $('#addExtra',root).onclick=async()=>{
    const size=$('#extraSize',root).value.trim()
    if(!selected||!size)return
    if(selected.product.sizes.includes(size)){$('#error',root).textContent='そのサイズは既にあります。LLと2Lのように違って見える表記は、自動ではまとめません。';return}
    try{
      const p=selected.product
      const keep=(state.opening.lines?.rows||[]).concat([{size,qty:'',unitCost:''}])
      await api('/api/products',{id:p.id,code:p.code,name:p.name,color:p.color,category:p.category||'',supplierId:p.supplierId,active:p.active,sizes:p.sizes.concat(size),links:p.links})
      if(!inbound)state.opening.basis=$('#basisDate',root)?$('#basisDate',root).value:state.opening.basis
      if($('#receivedOn',root))state.opening.receivedOn=$('#receivedOn',root).value
      if($('#inboundNote',root))state.opening.note=$('#inboundNote',root).value
      syncLocationState()
      state.data=await api('/api/bootstrap')
      state.opening.lines={productId:p.id,rows:keep}
      touchOpeningDirty()
      toast('サイズを追加しました。')
      mountOpeningRegisterForm()
    }catch(e){$('#error',root).textContent=e.message}
  }
  $('#confirmOpen',root).onclick=()=>inbound?confirmNormalInbound():confirmOpening()
  syncUnknown();drawSizes()
  if(sizeNotice){
    delete state.opening.sizeNotice
  }
}
function collectRegisterSizeLines(formRoot){
  if(!state.opening.lines||!state.opening.lines.rows)throw Error('数量のある行がありません。')
  const lines=[]
  for(const line of state.opening.lines.rows){
    const qty=String(line.qty||'').trim()
    const cost=String(line.unitCost||'').trim()
    if(!qty&&!cost)continue
    if(!qty||!cost)throw Error(`${line.size}は、数量と仕入単価を両方入力してください。空欄を0円にはしません。`)
    if(!/^\d+$/.test(qty)||Number(qty)<1)throw Error(`${line.size}の数量は1以上の整数です。`)
    if(!/^\d+$/.test(cost))throw Error(`${line.size}の仕入単価を入力してください。空欄を0円にはしません。`)
    lines.push({size:line.size,qty:Number(qty),unitCost:Number(cost)})
  }
  if(!lines.length)throw Error('数量のある行がありません。')
  const seen=new Set()
  for(const line of lines){
    const key=line.size+'\0'+line.unitCost
    if(seen.has(key))throw Error('同じサイズ・同じ単価の行があります。数量を1行にまとめてください。')
    seen.add(key)
  }
  return lines
}
function resolveRegisterLocation(formRoot){
  const siteId=$('#openingSite',formRoot)?$('#openingSite',formRoot).value:''
  if(!siteId)throw Error('拠点を選んでください。')
  const shelfEl=$('#openingShelf',formRoot)
  const shelfLabel=$('#openingShelfLabel',formRoot)
  const needShelf=shelfLabel&&!shelfLabel.hidden
  const shelfId=shelfEl?shelfEl.value:''
  if(needShelf&&!shelfId)throw Error('棚・区画を選んでください。')
  const locationId=Number(needShelf?shelfId:siteId)
  const loc=state.data.locations.find(l=>l.id===locationId)
  if(!loc)throw Error('保管場所を、登録済みの場所から選んでください。')
  const locLabel=loc.parentId?loc.label:(needShelf&&Number(shelfId)===Number(siteId)?'棚指定なし（'+loc.name+'）':loc.label)
  return {locationId,locLabel}
}
function confirmOpening(){
  const formRoot=openingDialogEl()||document
  try{
    const handles=openingHandlesFromData(state.data)
    const selected=resolveConfirmedOpeningHandle(handles,state.opening.handleId)
    if(!selected)throw Error('取扱を候補から選んで確定してください。入力した文字だけでは保存できません。')
    const lines=collectRegisterSizeLines(formRoot)
    const basis=$('#basisDate',formRoot).value
    if(!basis)throw Error('在庫基準日を入力してください。')
    const unknown=$('#unknown',formRoot).checked
    if(!unknown&&!$('#receivedOn',formRoot).value)throw Error('入荷日を入力するか、入荷日不明にしてください。')
    if(unknown&&!/^\d+$/.test($('#payoutOrder',formRoot).value))throw Error('払出し順は1以上の整数です。')
    const {locationId,locLabel}=resolveRegisterLocation(formRoot)
    const condition=($('#openingCondition',formRoot)&&$('#openingCondition',formRoot).value)==='used'?'used':'new'
    state.opening.condition=condition
    state.token=crypto.randomUUID()
    const totalQty=lines.reduce((s,l)=>s+l.qty,0)
    const totalAmount=lines.reduce((s,l)=>s+l.qty*l.unitCost,0)
    const dlg=$('#dialog')
    dlg.innerHTML=`<div class="dialoghead"><h2>初期在庫の確認</h2></div><div class="dialogbody">
      <p>${esc(selected.customer.name)} / ${esc(selected.product.code)} ${esc(selected.product.name)} ${esc(selected.product.color)} / ${esc(specLabel(selected.embroidery))}</p>
      <p>${esc(locLabel)}　状態 <strong>${esc(conditionLabel(condition))}</strong>　基準日 ${esc(basis)}　${unknown?'入荷日不明・払出し順 '+esc($('#payoutOrder',formRoot).value):'入荷日 '+esc($('#receivedOn',formRoot).value)}</p>
      <ul>${lines.map(l=>`<li>${esc(l.size)}　${num(l.qty)}着 × ${yen(l.unitCost)} ＝ ${yen(l.qty*l.unitCost)}</li>`).join('')}</ul>
      <p class="money">合計 ${num(totalQty)}着　${yen(totalAmount)}</p>
      <p>この金額は、仕入原価ベースの在庫金額です。</p><p id="error"></p></div>
      <div class="dialogactions"><button type="button" id="back">戻る</button><button type="button" class="primary" id="commit">この内容で登録</button></div>`
    dlg.showModal()
    $('#back',dlg).onclick=()=>{dlg.close();dlg.innerHTML=''}
    $('#commit',dlg).onclick=async()=>{
      const button=$('#commit',dlg);button.disabled=true
      try{
        const result=await api('/api/opening',{token:state.token,customerProductId:selected.id,locationId,basisDate:basis,receivedUnknown:unknown,receivedOn:unknown?'':$('#receivedOn',formRoot).value,payoutOrder:unknown?Number($('#payoutOrder',formRoot).value):0,condition,lines})
        dlg.close();dlg.innerHTML=''
        toast(result.already?'この登録は保存済みです。二重には加算していません。':'初期在庫を登録しました。')
        state.opening=openingStateAfterSuccessfulSave(state.opening)
        state.openingDirty=false
        state.openingHandleForm=null
        applySectionState('setup','opening')
        state.data=await api('/api/bootstrap')
        await loadOpeningEntries()
        paint()
        openOpeningRegister()
      }catch(e){dlg.querySelector('#error').textContent=e.message;button.disabled=false}
    }
  }catch(e){
    const err=$('#error',formRoot)
    if(err)err.textContent=e.message
  }
}
function confirmNormalInbound(){
  const formRoot=openingDialogEl()||document
  try{
    const handles=openingHandlesFromData(state.data)
    const selected=resolveConfirmedOpeningHandle(handles,state.opening.handleId)
    if(!selected)throw Error('取扱を候補から選んで確定してください。入力した文字だけでは保存できません。')
    const lines=collectRegisterSizeLines(formRoot)
    const receivedOn=$('#receivedOn',formRoot)?$('#receivedOn',formRoot).value:''
    if(!receivedOn)throw Error('入荷日を入力してください。')
    const {locationId,locLabel}=resolveRegisterLocation(formRoot)
    const condition=($('#openingCondition',formRoot)&&$('#openingCondition',formRoot).value)==='used'?'used':'new'
    const note=$('#inboundNote',formRoot)?$('#inboundNote',formRoot).value:''
    state.opening.condition=condition
    state.opening.receivedOn=receivedOn
    state.opening.note=note
    state.token=crypto.randomUUID()
    const totalQty=lines.reduce((s,l)=>s+l.qty,0)
    const totalAmount=lines.reduce((s,l)=>s+l.qty*l.unitCost,0)
    const dlg=$('#dialog')
    dlg.innerHTML=`<div class="dialoghead"><h2>通常入庫の確認</h2></div><div class="dialogbody">
      <p>${esc(selected.customer.name)} / ${esc(selected.product.code)} ${esc(selected.product.name)} ${esc(selected.product.color)} / ${esc(specLabel(selected.embroidery))}</p>
      <p>${esc(locLabel)}　状態 <strong>${esc(conditionLabel(condition))}</strong>　入荷日 ${esc(receivedOn)}</p>
      <ul>${lines.map(l=>`<li>${esc(l.size)}　${num(l.qty)}着 × ${yen(l.unitCost)} ＝ ${yen(l.qty*l.unitCost)}</li>`).join('')}</ul>
      <p class="money">合計 ${num(totalQty)}着　${yen(totalAmount)}</p>
      <p>通常入庫として記録します（初期在庫ではありません）。</p><p id="error"></p></div>
      <div class="dialogactions"><button type="button" id="back">戻る</button><button type="button" class="primary" id="commit">この内容で登録</button></div>`
    dlg.showModal()
    $('#back',dlg).onclick=()=>{dlg.close();dlg.innerHTML=''}
    $('#commit',dlg).onclick=async()=>{
      const button=$('#commit',dlg);if(button.disabled)return;button.disabled=true
      try{
        const result=await api('/api/inbound',{token:state.token,customerProductId:selected.id,locationId,condition,receivedOn,note,lines})
        dlg.close();dlg.innerHTML=''
        toast(result.already?'この登録は保存済みです。二重には加算していません。':'通常入庫を登録しました。')
        state.opening=inboundStateAfterSuccessfulSave(state.opening)
        state.openingDirty=false
        state.openingHandleForm=null
        state.data=await api('/api/bootstrap')
        await loadMoveTargets()
        paint()
        openNormalInboundRegister()
      }catch(e){dlg.querySelector('#error').textContent=e.message;button.disabled=false}
    }
  }catch(e){
    const err=$('#error',formRoot)
    if(err)err.textContent=e.message
  }
}
// 在庫明細で一度に表示する件数（さらに表示で同じ件数ずつ追加）
const STOCK_LOT_PAGE_SIZE=200
// 顧客別・商品別・場所別で一度に表示するグループ数（グループの途中では切らない）
const STOCK_GROUP_PAGE_SIZES={customer:20,product:50,location:5}
function applyStockListUrlParams(){
  const params=new URLSearchParams(location.search)
  const customerId=String(params.get('customerId')||'').trim()
  const code=String(params.get('code')||'').trim()
  if(customerId)state.filters.customerId=customerId
  state.stockPinCode=code
}
function stockQuery(){
  const f=state.filters
  const q=new URLSearchParams({group:f.group})
  if(f.group==='lot')q.set('limit',String(state.stockLotLimit||STOCK_LOT_PAGE_SIZE))
  if(f.customerId)q.set('customerId',f.customerId)
  if(state.stockPinCode)q.set('code',state.stockPinCode)
  if(f.productId)q.set('productId',f.productId)
  if(f.size)q.set('size',f.size)
  if(f.spec)q.set('spec',f.spec)
  if(f.locationId)q.set('locationId',f.locationId)
  if(f.condition)q.set('condition',f.condition)
  if(f.stockFilter)q.set('stockFilter',f.stockFilter)
  if(STOCK_GROUP_PAGE_SIZES[f.group]){
    // 表示の切替・絞り込みを変えたら最初のページから
    const key=q.toString()
    if(state.stockGroupKey!==key){state.stockGroupKey=key;state.stockGroupLimit=0}
    q.set('limit',String(state.stockGroupLimit||STOCK_GROUP_PAGE_SIZES[f.group]))
  }else state.stockGroupKey=''
  return q
}
async function loadStock(){
  state.stock=await api('/api/stock?'+stockQuery().toString())
}
// さらに表示（グループ別）: 次のグループだけ取得して後ろに足す
async function loadStockMoreGroups(){
  const shown=(state.stock.groups||[]).length
  const q=stockQuery()
  q.set('limit',String(STOCK_GROUP_PAGE_SIZES[state.filters.group]))
  q.set('offset',String(shown))
  const next=await api('/api/stock?'+q.toString())
  state.stock={...next,groups:[...(state.stock.groups||[]),...(next.groups||[])],groupOffset:0}
  state.stockGroupLimit=state.stock.groups.length
}
let stockListBarCache={el:null,data:null,writable:null}
// 起動直後、bootstrap より先に在庫が届いたときの仮データ（絞り込み欄は bootstrap 到着後に埋まる）
const STOCK_LIST_EMPTY_DATA={products:[],customers:[],locations:[]}
function bindStockListPicker(id, field, records, filter, label, apply){
  const input=$('#'+id)
  const selected=()=>records.find(item=>String(item.id)===String(state.filters[field]))
  bindOpeningSearchPicker({
    input,list:$('#'+id+'List'),clearBtn:$('#'+id+'Clear'),hint:$('#'+id+'Hint'),
    getItems:()=>filter(input.value===label(selected())?'':input.value).slice(0,40)
      .map(item=>({id:item.id,label:label(item)})),
    emptyText:'一致する候補はありません。',
    isConfirmed:()=>!!selected()&&input.value===label(selected()),
    confirmedLabel:()=>label(selected()),
    unconfirmedText:'候補を選ぶと一覧に反映します。',
    onPick:item=>{state.filters[field]=String(item.id);input.value=item.label;apply()},
    onClear:()=>{state.filters[field]='';apply()},
    onQueryChange:value=>{
      if(!value.trim()&&state.filters[field]){
        state.filters[field]=''
        apply()
      }
      return false
    },
  })
}
function stockList(){
  const f=state.filters
  const data=state.data||STOCK_LIST_EMPTY_DATA
  const sizes=[...new Set(data.products.flatMap(p=>p.sizes))]
  const specs=new Map()
  data.products.forEach(p=>p.links.forEach(l=>specs.set(l.embroidery||'none',specLabel(l.embroidery))))
  const customerLabel=c=>c?.name||''
  const selectedCustomer=data.customers.find(c=>String(c.id)===String(f.customerId))
  const selectedProduct=data.products.find(p=>String(p.id)===String(f.productId))
  const picker=(id,label,placeholder,value)=>searchPickerMarkup({
    label,inputId:id,listId:id+'List',clearId:id+'Clear',hintId:id+'Hint',placeholder,value,required:false,
  })
  const opt=(value,label,current)=>`<option value="${esc(value)}" ${String(current)===String(value)?'selected':''}>${esc(label)}</option>`
  const totalNew=state.stock?state.stock.totalQtyNew:0
  const totalUsed=state.stock?state.stock.totalQtyUsed:0
  const pending=state.stock?state.stock.costPendingQty:0
  const writable=state.data?stockCanWrite():false
  // 絞り込み欄（顧客・商品などの選択肢が数千件）は一度だけ作り、選択肢の元データが変わったときだけ作り直す。
  const barReuse=stockListBarCache.el&&stockListBarCache.el.isConnected&&stockListBarCache.data===data&&stockListBarCache.writable===writable
  const restHtml=`<div class="total"><div>数量<strong>${state.stock?conditionQtyText({qtyNew:totalNew,qtyUsed:totalUsed,qty:state.stock.totalQty}):conditionQtyText({qtyNew:0,qtyUsed:0,qty:0})}</strong></div><div>仕入原価ベースの在庫金額<strong>${state.stock?yen(state.stock.totalAmount):yen(0)}</strong>${pending?`<span class="sub shortage-tag">原価未確定の不足 ${num(pending)}枚</span>`:''}</div></div>
    ${(data.stockHold&&data.stockHold.held)?'<p class="notice">在庫の更新を停止中です。入庫・出庫・納品確認はできません。棚卸の反映は続けられます。</p>':''}
    ${listNote('在庫金額の見方','表示中の金額は、各入荷（在庫明細）の「残数量×仕入単価」を足したものです。原価未確定の不足分は金額に含めません。中古を新品の単価では評価しません。数量と金額は計算結果なので、手入力できません。在庫0・マイナスの行も表示します（未登録の組み合わせは自動では作りません）。訂正は「在庫履歴」から行います。')}
    <div class="list-stage" id="stockliststage"><div id="stockbody"></div><div class="list-grid" id="stocklistgrid" hidden></div></div>`
  if(barReuse){
    $('#stockListRest').innerHTML=restHtml
    const setv=(id,v)=>{const el=$('#'+id);if(el&&el.value!==String(v??''))el.value=String(v??'')}
    setv('fSize',f.size);setv('fSpec',f.spec);setv('fLocation',f.locationId);setv('fCondition',f.condition||'');setv('fStockFilter',f.stockFilter);setv('groups',f.group||'lot')
  }else{
    $('#main').innerHTML=`<section class="panel stock-list-panel"><div id="stockListBar">
    <div class="bar stock-list-filters">
      ${picker('fCustomer','顧客','顧客名・フリガナ',customerLabel(selectedCustomer))}
      ${picker('fProduct','商品','商品名・品番',historyProductLabel(selectedProduct))}
      <label>サイズ<select id="fSize"><option value="">すべて</option>${sizes.map(s=>opt(s,s,f.size)).join('')}</select></label>
      <label>加工<select id="fSpec"><option value="">すべて</option>${[...specs].map(([k,v])=>opt(k,v,f.spec)).join('')}</select></label>
      <label>保管場所<select id="fLocation"><option value="">すべて</option>${data.locations.map(l=>opt(l.id,l.label,f.locationId)).join('')}</select></label>
      <label>状態${conditionSelectHtml('fCondition',f.condition||'',{allowAll:true})}</label>
      <label>在庫<select id="fStockFilter"><option value="" ${!f.stockFilter?'selected':''}>すべて</option><option value="shortage" ${f.stockFilter==='shortage'?'selected':''}>在庫不足（マイナス）のみ</option></select></label>
      <button type="button" class="quiet" id="qrReplStockListBtn" style="color:#d46b08; border-color:#faad14; background:#fffbe6; font-weight:bold; cursor:pointer;" title="色・規格分割により新QR貼り替えが必要な商品一覧">⚠️ QR貼り替え対象</button>
      ${writable?`<button type="button" class="primary" id="listInboundNew">一覧にない商品を入庫</button>`:''}
    </div>
    <select id="groups" class="stock-group-select" aria-label="表示の切替">${[['lot','在庫明細'],['customer','顧客別'],['product','商品別'],['location','場所別']].map(([id,label])=>`<option value="${id}"${(f.group||'lot')===id?' selected':''}>${label}</option>`).join('')}</select></div><div id="stockListRest">${restHtml}</div></section>`
    stockListBarCache={el:$('#stockListBar'),data,writable}
  }
  const apply=async()=>{
    f.size=$('#fSize').value;f.spec=$('#fSpec').value;f.locationId=$('#fLocation').value
    f.condition=$('#fCondition').value;f.stockFilter=$('#fStockFilter').value
    state.stockLotLimit=STOCK_LOT_PAGE_SIZE
    try{await loadStock();paint()}catch(error){toast(error.message)}
  }
  if(!barReuse){
    const customers=customersBySortKey(customersWithProducts(data.customers))
    bindStockListPicker('fCustomer','customerId',customers,
      q=>filterHistoryCustomers(q, customers),customerLabel,apply)
    bindStockListPicker('fProduct','productId',data.products,
      q=>filterHistoryProducts(q, data.products),historyProductLabel,apply)
    const qrReplStockBtn = $('#qrReplStockListBtn')
    if(qrReplStockBtn && window.QrReplacementModal) qrReplStockBtn.onclick = () => window.QrReplacementModal.open()
  }
  ;['fSize','fSpec','fLocation','fCondition','fStockFilter'].forEach(id=>$('#'+id).onchange=apply)
  $('#groups').onchange=async e=>{f.group=e.target.value;state.stockLotLimit=STOCK_LOT_PAGE_SIZE;await loadStock();paint()}
  const openNew=$('#listInboundNew')
  if(openNew)openNew.onclick=()=>openNormalInboundRegister()
  const stage=$('#stockliststage')
  const mode=mountStockDisplay(stage,'list',()=>paint())
  const body=$('#stockbody')
  const grid=$('#stocklistgrid')
  if(!state.stock){body.innerHTML='';if(grid)grid.innerHTML='';return}
  if(f.group==='lot'){
    // 表示中のモード（表／グリッド）だけ描画する。切替時は再描画される。
    const showGrid=mode==='grid'
    body.innerHTML=showGrid?'':`<div class="tablewrap"><table class="stock-fixed-table stock-lot-table">${stockColgroup('lot')}<thead><tr><th class="office-code">営業所</th><th>顧客</th><th>商品</th><th>サイズ</th><th>加工</th><th>状態</th><th>場所</th><th class="num lot-order" title="入荷日不明の払出し順">順</th><th class="num lot-unit">単価</th><th class="num">数量</th><th class="num">金額</th><th></th></tr></thead><tbody>
      ${state.stock.lots.map(l=>`<tr class="${stockRowClass(l)}"><td class="office-code">${esc(l.officeCode||'')}</td><td class="dm-primary lot-oneline" title="${esc(l.customerName)}">${esc(l.customerName)}</td><td class="lot-product"><span class="lot-code">${esc(l.code)}</span><span class="lot-pname" title="${esc(l.productName)} ${esc(l.color)}">${esc(l.productName)} ${esc(l.color)}</span></td><td>${esc(l.size)}</td><td>${esc(l.embroideryLabel)}</td><td>${esc(l.conditionLabel||conditionLabel(l.condition))}</td><td class="lot-oneline" title="${esc(l.locationLabel)}">${esc(l.locationLabel)}</td><td class="qty lot-order">${l.receivedUnknown?esc(l.payoutOrder):''}</td><td class="money lot-unit">${l.costPending?'原価未確定':yen(l.unitCost)}</td><td class="${stockQtyClass(l)}">${num(l.qty)}${Number(l.qty)<0?' <span class="shortage-tag">在庫不足</span>':''}</td><td class="money">${stockAmountText(l)}</td><td>${stockActionButtonsHtml(l,{lotId:l.id})}</td></tr>`).join('')||'<tr><td colspan="12">在庫はありません。</td></tr>'}
    </tbody></table></div>`
    if(grid)grid.innerHTML=!showGrid?'':state.stock.lots.length?state.stock.lots.map(l=>`<article class="dm-card ${stockRowClass(l)}"><div class="dm-primary">${esc(l.customerName)}</div><div class="dm-secondary">${esc(l.code)}<br>${esc(l.productName)} ${esc(l.color)}</div><div class="dm-meta"><span>${esc(l.size)}</span><span>${esc(l.embroideryLabel)}</span><span>${esc(l.conditionLabel||conditionLabel(l.condition))}</span><span>${esc(l.locationLabel)}</span>${l.receivedUnknown?`<span>順 ${esc(l.payoutOrder)}</span>`:''}</div><div class="dm-meta"><span>${l.costPending?'原価未確定':yen(l.unitCost)}</span><span class="${stockQtyClass(l)}">${num(l.qty)}${Number(l.qty)<0?' 在庫不足':''}</span><span>${stockAmountText(l)}</span></div><div class="dm-actions">${stockActionButtonsHtml(l,{lotId:l.id})}</div></article>`).join(''):'<div class="dm-empty">在庫はありません。</div>'
    const lotCount=state.stock.lotCount??state.stock.lots.length
    if(lotCount>state.stock.lots.length){
      stage.insertAdjacentHTML('beforeend',`<div class="stock-lot-more"><span class="count">${num(lotCount)}件中${num(state.stock.lots.length)}件表示</span> <button type="button" id="stockLotMore">さらに表示</button> <button type="button" id="stockLotAll">すべて表示</button></div>`)
      $('#stockLotMore').onclick=async()=>{state.stockLotLimit=state.stock.lots.length+STOCK_LOT_PAGE_SIZE;await loadStock();paint()}
      $('#stockLotAll').onclick=async()=>{state.stockLotLimit=-1;await loadStock();paint()}
    }
    if(state.data)bindStockRowActions(document,state.stock.lots)
    if(grid)grid.hidden=mode!=='grid'
    if(stage&&typeof DisplayMode!=='undefined')DisplayMode.apply(stage,stockScreenId('list'))
    return
  }
  const allRows=(state.stock.groups||[]).flatMap(g=>(g.rows||[]).map(r=>({...r,customerId:r.customerId??g.customerId,productId:r.productId??g.productId,customerName:r.customerName||g.customerName,code:r.code||g.code,productName:r.productName||g.productName,color:r.color||g.color})))
  // 表示中のモード（表／グリッド）だけ描画する。切替時は再描画される。
  const showGrid=mode==='grid'
  const renderers={product:[renderProductStockList,renderProductStockGrid],customer:[renderCustomerStockList,renderCustomerStockGrid],location:[renderLocationStockList,renderLocationStockGrid]}[f.group]
  if(renderers){
    body.innerHTML=showGrid?'':(renderers[0](state.stock.groups)||'<p class="dialogbody">在庫はありません。</p>')
    if(grid)grid.innerHTML=showGrid?renderers[1](state.stock.groups):''
  }else{
    body.innerHTML='<p class="dialogbody">在庫はありません。</p>'
    if(grid)grid.innerHTML='<div class="dm-empty">在庫はありません。</div>'
  }
  const groupCount=state.stock.groupCount??(state.stock.groups||[]).length
  if(groupCount>(state.stock.groups||[]).length){
    stage.insertAdjacentHTML('beforeend',`<div class="stock-lot-more"><span class="count">${num(groupCount)}件中${num(state.stock.groups.length)}件表示</span> <button type="button" id="stockGroupMore">さらに表示</button> <button type="button" id="stockGroupAll">すべて表示</button></div>`)
    $('#stockGroupMore').onclick=async()=>{await loadStockMoreGroups();paint()}
    $('#stockGroupAll').onclick=async()=>{state.stockGroupLimit=-1;await loadStock();paint()}
  }
  if(state.data)bindStockRowActions(document,allRows)
  if(grid)grid.hidden=mode!=='grid'
  if(stage&&typeof DisplayMode!=='undefined')DisplayMode.apply(stage,stockScreenId('list'))
}
function priceBreakdownHtml(prices){
  if(!prices||!prices.length)return ''
  if(prices.length===1&&!(prices[0].receipts&&prices[0].receipts.length>1))return ''
  return `<details class="price-breakdown"><summary>単価の内訳</summary><ul>${prices.map(p=>{
    const line=`${yen(p.unitCost)} × ${num(p.qty)}枚 ＝ ${yen(p.amount)}`
    const receipts=(p.receipts||[])
    const receiptHtml=receipts.length>1?`<ul class="receipt-breakdown">${receipts.map(r=>{
      const day=r.receivedUnknown?`入荷日不明・払出し順 ${r.payoutOrder}`:`入荷日 ${esc(r.receivedOn||'')}`
      const cond=r.conditionLabel||conditionLabel(r.condition)
      return `<li>${esc(cond)}／${day}：${num(r.qty)}枚（ロット ${r.lotId}）</li>`
    }).join('')}</ul>`:''
    return `<li>${line}${receiptHtml}</li>`
  }).join('')}</ul></details>`
}

function stockGroupHeading(g){
  return `<h2 class="dm-primary product-stock-title">${esc(g.title)}</h2>
    <p class="dm-secondary product-stock-total">${conditionQtyText(g)}／在庫金額${yen(g.amount)}</p>`
}

function productNameColor(r){
  return r.color?`${esc(r.productName)}／${esc(r.color)}`:esc(r.productName)
}

// 在庫一覧の表は view ごとに共通の列幅（table-layout:fixed）で、グループ間・見出しと明細の列をそろえる
const STOCK_TABLE_COLS={
  lot:['c-office','l-cust','l-name','l-size','l-spec','l-cond','l-loc','l-ord','l-unit','l-qty','l-amt','c-act'],
  product:['c-name','c-spec','c-size','c-loc','c-qty','c-amt','c-act'],
  customer:['c-office','c-code','c-name','c-spec','c-size','c-loc','c-qty','c-amt','c-act'],
  location:['c-shelf','c-cust','c-code','c-name','c-spec','c-size','c-qty','c-amt','c-act'],
}
function stockColgroup(view){
  return `<colgroup>${STOCK_TABLE_COLS[view].map(c=>`<col class="${c}">`).join('')}</colgroup>`
}
function renderProductStockList(groups){
  if(!groups.length)return ''
  return groups.map(g=>`<article class="product-stock-group">
    ${stockGroupHeading(g)}
    <div class="tablewrap"><table class="product-stock-table stock-fixed-table">${stockColgroup('product')}<thead><tr><th>顧客</th><th>加工</th><th>サイズ</th><th>保管場所</th><th class="num">数量（新品／中古／合計）</th><th class="num">在庫金額</th><th></th></tr></thead><tbody>
      ${(g.rows||[]).map(r=>{
        const row={...r,productId:r.productId??g.productId,code:r.code||g.code,productName:r.productName||g.productName,color:r.color||g.color}
        return `<tr class="${stockRowClass(row)}">
        <td class="dm-primary">${esc(row.customerName)}</td>
        <td>${esc(row.embroideryLabel)}</td>
        <td>${esc(row.size)}</td>
        <td>${esc(row.locationLabel)}</td>
        <td class="${stockQtyClass(row)}">${conditionQtyText(row)}${Number(row.qty)<0?' <span class="shortage-tag">在庫不足</span>':''}${priceBreakdownHtml(row.prices)}</td>
        <td class="money">${stockAmountText(row)}</td>
        <td>${stockActionButtonsHtml(row)}</td>
      </tr>`
      }).join('')||'<tr><td colspan="7">在庫はありません。</td></tr>'}
    </tbody></table></div>
  </article>`).join('')
}

function renderProductStockGrid(groups){
  if(!groups.length)return '<div class="dm-empty">在庫はありません。</div>'
  return groups.map(g=>`<div class="dm-group">${esc(g.title)}<span>${conditionQtyText(g)} / ${yen(g.amount)}</span></div>`+
    (g.rows||[]).map(r=>`<article class="dm-card">
      <div class="dm-primary">${esc(r.customerName)}</div>
      <div class="dm-secondary">${esc(r.embroideryLabel)} / ${esc(r.size)}</div>
      <div class="dm-meta"><span>${esc(r.locationLabel)}</span><span>${conditionQtyText(r)}</span><span>${yen(r.amount)}</span></div>
      ${priceBreakdownHtml(r.prices)}
    </article>`).join('')
  ).join('')
}

function renderCustomerStockList(groups){
  if(!groups.length)return ''
  return groups.map(g=>{
    let prevPid=null
    const rows=(g.rows||[]).map(r=>{
      const breakCls=prevPid!=null&&prevPid!==r.productId?' is-product-break':''
      prevPid=r.productId
      return `<tr class="${(breakCls+' '+stockRowClass(r)).trim()}">
        <td class="office-code">${esc(g.officeCode||'')}</td>
        <td class="dm-primary">${esc(r.code)}</td>
        <td>${productNameColor(r)}</td>
        <td>${esc(r.embroideryLabel)}</td>
        <td>${esc(r.size)}</td>
        <td>${esc(r.locationLabel)}</td>
        <td class="${stockQtyClass(r)}">${conditionQtyText(r)}${Number(r.qty)<0?' <span class="shortage-tag">在庫不足</span>':''}${priceBreakdownHtml(r.prices)}</td>
        <td class="money">${stockAmountText(r)}</td>
        <td>${stockActionButtonsHtml(r)}</td>
      </tr>`
    }).join('')
    return `<article class="product-stock-group">
    ${stockGroupHeading(g)}
    <div class="tablewrap"><table class="product-stock-table stock-fixed-table stock-customer-table">${stockColgroup('customer')}<thead><tr><th class="office-code">営業所</th><th>品番</th><th>商品名／色</th><th>加工</th><th>サイズ</th><th>保管場所</th><th class="num">数量（新品／中古／合計）</th><th class="num">在庫金額</th><th></th></tr></thead><tbody>
      ${rows||'<tr><td colspan="9">在庫はありません。</td></tr>'}
    </tbody></table></div>
  </article>`
  }).join('')
}

function renderCustomerStockGrid(groups){
  if(!groups.length)return '<div class="dm-empty">在庫はありません。</div>'
  return groups.map(g=>{
    let prevPid=null
    return `<div class="dm-group">${esc(g.title)}<span>${conditionQtyText(g)} / ${yen(g.amount)}</span></div>`+
      (g.rows||[]).map(r=>{
        const breakCls=prevPid!=null&&prevPid!==r.productId?' is-product-break':''
        prevPid=r.productId
        return `<article class="dm-card${breakCls}">
      <div class="dm-primary">${esc(r.code)} ${productNameColor(r)}</div>
      <div class="dm-secondary">${esc(r.embroideryLabel)} / ${esc(r.size)}</div>
      <div class="dm-meta"><span>${esc(r.locationLabel)}</span><span>${conditionQtyText(r)}</span><span>${yen(r.amount)}</span></div>
      ${priceBreakdownHtml(r.prices)}
    </article>`
      }).join('')
  }).join('')
}

function renderLocationStockList(groups){
  if(!groups.length)return ''
  return groups.map(g=>{
    let prevLoc=null
    const rows=(g.rows||[]).map(r=>{
      const breakCls=prevLoc!=null&&prevLoc!==r.locationId?' is-shelf-break':''
      prevLoc=r.locationId
      return `<tr class="${(breakCls+' '+stockRowClass(r)).trim()}">
        <td class="dm-primary">${esc(r.shelfLabel)}</td>
        <td>${esc(r.customerName)}</td>
        <td>${esc(r.code)}</td>
        <td>${productNameColor(r)}</td>
        <td>${esc(r.embroideryLabel)}</td>
        <td>${esc(r.size)}</td>
        <td class="${stockQtyClass(r)}">${conditionQtyText(r)}${Number(r.qty)<0?' <span class="shortage-tag">在庫不足</span>':''}${priceBreakdownHtml(r.prices)}</td>
        <td class="money">${stockAmountText(r)}</td>
        <td>${stockActionButtonsHtml(r)}</td>
      </tr>`
    }).join('')
    return `<article class="product-stock-group">
    ${stockGroupHeading(g)}
    <div class="tablewrap"><table class="product-stock-table stock-fixed-table">${stockColgroup('location')}<thead><tr><th>棚・区画</th><th>顧客</th><th>品番</th><th>商品名／色</th><th>加工</th><th>サイズ</th><th class="num">数量（新品／中古／合計）</th><th class="num">在庫金額</th><th></th></tr></thead><tbody>
      ${rows||'<tr><td colspan="9">在庫はありません。</td></tr>'}
    </tbody></table></div>
  </article>`
  }).join('')
}

function renderLocationStockGrid(groups){
  if(!groups.length)return '<div class="dm-empty">在庫はありません。</div>'
  return groups.map(g=>{
    let prevLoc=null
    return `<div class="dm-group">${esc(g.title)}<span>${conditionQtyText(g)} / ${yen(g.amount)}</span></div>`+
      (g.rows||[]).map(r=>{
        const breakCls=prevLoc!=null&&prevLoc!==r.locationId?' is-shelf-break':''
        prevLoc=r.locationId
        return `<article class="dm-card${breakCls}">
      <div class="dm-primary">${esc(r.shelfLabel)} / ${esc(r.customerName)}</div>
      <div class="dm-secondary">${esc(r.code)} ${productNameColor(r)}</div>
      <div class="dm-meta"><span>${esc(r.embroideryLabel)}</span><span>${esc(r.size)}</span><span>${conditionQtyText(r)}</span><span>${yen(r.amount)}</span></div>
      ${priceBreakdownHtml(r.prices)}
    </article>`
      }).join('')
  }).join('')
}

function correctLot(lot){
  const dlg=$('#dialog')
  dlg.innerHTML=`<form><div class="dialoghead"><h2>初期在庫の訂正</h2></div><div class="dialogbody">
    <p>${esc(lot.customerName)} / ${esc(lot.code)} ${esc(lot.productName)} / ${esc(lot.size)} / ${esc(lot.embroideryLabel)} / ${esc(lot.locationLabel)}</p>
    <p>変更前: ${num(lot.qty)} × ${yen(lot.unitCost)} ＝ ${yen(lot.amount)}</p>
    <div class="grid"><label>訂正後の数量（必須）<input id="qty" inputmode="numeric" value="${lot.qty}"></label><label>訂正後の仕入単価（必須）<input id="unitCost" inputmode="numeric" value="${lot.unitCost}"></label></div>
    <p id="preview"></p><label>訂正の理由（必須）<input id="reason"></label><p id="error"></p></div>
    <div class="dialogactions"><button type="button" id="close">戻る</button><button type="button" class="primary" id="save">確認して保存</button></div></form>`
  dlg.showModal()
  dlg.querySelector('form').onsubmit=ev=>ev.preventDefault()
  const preview=()=>{
    const q=$('#qty').value.trim(),c=$('#unitCost').value.trim()
    if(!/^\d+$/.test(q)||!/^\d+$/.test(c)){$('#preview').textContent='数量と仕入単価を入力すると、訂正後の金額を表示します。空欄は0円にしません。';return null}
    const amount=Number(q)*Number(c)
    $('#preview').textContent=`変更後: ${num(q)} × ${yen(c)} ＝ ${yen(amount)}`
    return {qty:Number(q),unitCost:Number(c),amount}
  }
  let armed=false
  const arm=()=>{armed=false;const button=$('#save');if(button)button.textContent='確認して保存'}
  $('#qty').oninput=()=>{arm();preview()};$('#unitCost').oninput=()=>{arm();preview()};preview()
  $('#close').onclick=()=>{dlg.close();dlg.innerHTML=''}
  $('#save').onclick=async()=>{
    const next=preview()
    if(!next){$('#error').textContent='数量と仕入単価を入力してください。空欄を0円にはしません。';return}
    if(!$('#reason').value.trim()){$('#error').textContent='訂正の理由を入力してください。';return}
    if(!armed){armed=true;$('#save').textContent='この内容で訂正';$('#error').textContent=`変更前 ${yen(lot.amount)}、変更後 ${yen(next.amount)}。よければもう一度押してください。`;return}
    const button=$('#save');button.disabled=true
    try{
      await api('/api/opening/correct',{lotId:lot.id,qty:next.qty,unitCost:next.unitCost,reason:$('#reason').value.trim()})
      dlg.close();dlg.innerHTML='';toast('初期在庫を訂正しました。');await loadStock();paint()
    }catch(e){$('#error').textContent=e.message;button.disabled=false;armed=false;button.textContent='確認して保存'}
  }
}
function correctInboundLot(lot){
  if(!stockCanWrite()){toast('閲覧専用のため、訂正できません。');return}
  const dlg=$('#dialog')
  dlg.innerHTML=`<form><div class="dialoghead"><h2>入庫の訂正</h2></div><div class="dialogbody">
    <p>日次入庫の訂正です。初期在庫の訂正とは別です。</p>
    <p>${esc(lot.customerName)} / ${esc(lot.code)} ${esc(lot.productName)} / ${esc(lot.size)} / ${esc(lot.embroideryLabel)} / ${esc(lot.locationLabel)}</p>
    <p>変更前: ${num(lot.qty)} × ${yen(lot.unitCost)} ＝ ${yen(lot.amount)}</p>
    <div class="grid"><label>訂正後の数量（必須）<input id="qty" inputmode="numeric" value="${lot.qty}"></label><label>訂正後の仕入単価（必須）<input id="unitCost" inputmode="numeric" value="${lot.unitCost}"></label></div>
    <p id="preview"></p><label>訂正の理由（必須）<input id="reason"></label><p id="error"></p></div>
    <div class="dialogactions"><button type="button" id="close">戻る</button><button type="button" class="primary" id="save">確認して保存</button></div></form>`
  dlg.showModal()
  dlg.querySelector('form').onsubmit=ev=>ev.preventDefault()
  const preview=()=>{
    const q=$('#qty').value.trim(),c=$('#unitCost').value.trim()
    if(!/^\d+$/.test(q)||!/^\d+$/.test(c)){$('#preview').textContent='数量と仕入単価を入力すると、訂正後の金額を表示します。';return null}
    const amount=Number(q)*Number(c)
    $('#preview').textContent=`変更後: ${num(q)} × ${yen(c)} ＝ ${yen(amount)}`
    return {qty:Number(q),unitCost:Number(c),amount}
  }
  let armed=false
  const arm=()=>{armed=false;$('#save').textContent='確認して保存'}
  $('#qty').oninput=()=>{arm();preview()};$('#unitCost').oninput=()=>{arm();preview()};preview()
  $('#close').onclick=()=>{dlg.close();dlg.innerHTML=''}
  $('#save').onclick=async()=>{
    const next=preview()
    if(!next){$('#error').textContent='数量と仕入単価を入力してください。';return}
    if(!$('#reason').value.trim()){$('#error').textContent='訂正の理由を入力してください。';return}
    if(!armed){armed=true;$('#save').textContent='この内容で訂正';$('#error').textContent=`変更前 ${yen(lot.amount)}、変更後 ${yen(next.amount)}。よければもう一度押してください。`;return}
    const button=$('#save');button.disabled=true
    try{
      await api('/api/inbound/correct',{lotId:lot.id,qty:next.qty,unitCost:next.unitCost,reason:$('#reason').value.trim()})
      dlg.close();dlg.innerHTML='';toast('入庫を訂正しました。');await loadStock();paint()
    }catch(e){$('#error').textContent=e.message;button.disabled=false;armed=false;button.textContent='確認して保存'}
  }
}
async function showHistory(lotId){
  const data=await api('/api/lots/history?lotId='+lotId)
  const names={opening:'初期在庫',opening_correction:'初期在庫の訂正',inbound:'入庫',outbound:'出庫',inbound_correction:'入庫の訂正'}
  const dlg=$('#dialog')
  dlg.innerHTML=`<div class="dialoghead"><h2>在庫の履歴</h2><button type="button" id="close" class="quiet">閉じる</button></div><div class="dialogbody"><ul>${data.events.map(e=>{
    const who=e.actorName?`　${esc(e.actorName)}` : ''
    return `<li>${esc(e.at)}${who}　${esc(names[e.kind]||e.kind)}　数量 ${e.qtyBefore??'-'}→${e.qtyAfter??'-'}　単価 ${e.costPending?'原価未確定':`${e.costBefore??'-'}→${e.costAfter??'-'}`}　金額 ${e.amountBefore??'-'}→${e.amountAfter??'-'}<span class="sub">${esc(e.note)}</span></li>`
  }).join('')}</ul></div>`
  dlg.showModal();$('#close').onclick=()=>{dlg.close();dlg.innerHTML=''}
}
function historyQueryParams(){
  ensureHistoryDefaults()
  const h=state.history
  const q=new URLSearchParams({from:h.from,to:h.to,page:String(h.page||1),pageSize:String(h.pageSize||50)})
  if(h.customerId)q.set('customerId',h.customerId)
  if(h.productId)q.set('productId',h.productId)
  if(h.kind)q.set('kind',h.kind)
  if(h.condition)q.set('condition',h.condition)
  if(h.locationId)q.set('locationId',h.locationId)
  return q
}
async function loadStockHistory(){
  ensureHistoryDefaults()
  const h=state.history
  if(!h.from||!h.to){toast('開始日と終了日を入力してください。');return}
  if(h.from>h.to){toast('開始日が終了日より後になっています。');return}
  state.historyResult=await api('/api/stock-history?'+historyQueryParams().toString())
}
function clearHistoryFilters(){
  state.history={from:monthStartISO(),to:todayISO(),customerId:'',productId:'',kind:'',condition:'',locationId:'',page:1,pageSize:state.history.pageSize||50}
  state.historyResult=null
  paint()
}
function filterHistoryCustomers(query, records=state.data.customers||[]){
  const needle=String(query||'').trim().toLowerCase()
  if(!needle)return records
  return records.filter(c=>{
    const name=String(c.name||'').toLowerCase()
    const kana=String(c.kana||'').toLowerCase()
    return name.includes(needle)||kana.includes(needle)
  })
}
function filterHistoryProducts(query, records=state.data.products||[]){
  const needle=String(query||'').trim().toLowerCase()
  if(!needle)return records
  return records.filter(p=>{
    const hay=`${p.code||''} ${p.name||''} ${p.color||''} ${p.supplierName||''}`.toLowerCase()
    return hay.includes(needle)
  })
}
function historyProductLabel(p){
  if(!p)return ''
  return `${p.code} ${p.name} ${p.color||''}（No. ${p.displayNo||p.id}）`.replace(/\s+/g,' ').trim()
}
function historyShortAt(at){
  const m=String(at||'').match(/^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})/)
  if(!m)return at?String(at):'未記録'
  return `${Number(m[2])}/${Number(m[3])} ${m[4]}:${m[5]}`
}
function historyFullAt(at){
  const m=String(at||'').match(/^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})(?::(\d{2}))?/)
  if(!m)return at?String(at):'未記録'
  const sec=m[6]!=null?`:${m[6]}`:''
  return `${m[1]}/${m[2]}/${m[3]} ${m[4]}:${m[5]}${sec}`
}
function historyDeltaText(e){
  if(e==null||e.qtyDelta==null||e.qtyDelta==='')return '未記録'
  const d=Number(e.qtyDelta)
  if(!Number.isFinite(d))return '未記録'
  if(d===0)return '0枚'
  if(d>0)return '＋'+num(d)
  return '−'+num(Math.abs(d))
}
function historyListSpecText(e){
  const size=String(e.size||'').trim()||'サイズ未記録'
  const cond=e.conditionLabel||conditionLabel(e.condition)||'状態未記録'
  return `${size} / ${cond}`
}
function historySpecText(e){
  const color=String(e.color||'').trim()||'色未記録'
  const size=String(e.size||'').trim()||'サイズ未記録'
  const cond=e.conditionLabel||conditionLabel(e.condition)||'状態未記録'
  return `${color} / ${size} / ${cond}`
}
function historyLotQtyText(e){
  const before=e.qtyBefore==null?'未記録':num(e.qtyBefore)
  const after=e.qtyAfter==null?'未記録':num(e.qtyAfter)
  return `${before}→${after}`
}
function historyMoneyRange(before,after){
  const b=before==null?'未記録':yen(before)
  const a=after==null?'未記録':yen(after)
  return `${b}→${a}`
}
function historyDetailHtml(e){
  const batchMark=e.batchLineCount>1
    ?`同一出庫操作（先入先出） ${e.batchLineIndex||'?'}／${e.batchLineCount}`
    :''
  const batch=e.batchLineCount>1
    ?`<section class="history-batch">
      <h3>同一出庫のロット内訳</h3>
      <p>${esc(batchMark)}（バッチ ${esc(e.moveBatchId)}）</p>
      <ul>${(e.batchPeers||[]).map(p=>`<li${p.isSelf?' class="is-self"':''}>ロット${p.lotId} ${esc(p.size)}／${esc(p.conditionLabel)}　増減 ${esc(historyDeltaText(p))}　対象ロットの数量 ${esc(historyLotQtyText(p))}　単価 ${yen(p.unitCost)}${p.isSelf?'（この行）':''}</li>`).join('')}</ul>
    </section>`
    :''
  const stopCust=e.customerActive===false?'（停止）':''
  const stopProd=e.productActive===false?'（停止）':''
  return `<div class="history-detail">
    <dl class="history-detail-list">
      <div><dt>記録日時</dt><dd>${esc(historyFullAt(e.at))}</dd></div>
      <div><dt>業務日</dt><dd>${esc(e.businessOnLabel||'未記録')}</dd></div>
      <div><dt>操作</dt><dd>${esc(e.kindLabel)}${e.id!=null?`<span class="sub">記録ID ${e.id}</span>`:''}${batchMark?`<span class="sub">${esc(batchMark)}</span>`:''}${e.moveBatchId&&e.batchLineCount<=1?`<span class="sub">バッチ ${esc(e.moveBatchId)}</span>`:''}</dd></div>
      <div><dt>顧客</dt><dd>${esc(e.customerName)}${stopCust}${e.customerId!=null?`<span class="sub">顧客ID ${e.customerId}</span>`:''}</dd></div>
      <div><dt>商品</dt><dd>${esc(e.code)} ${esc(e.productName)}${stopProd}<span class="sub">商品ID ${e.productId}</span></dd></div>
      <div><dt>加工</dt><dd>${esc(historySpecText(e))}</dd></div>
      <div><dt>加工</dt><dd>${esc(e.embroideryLabel||'未記録')}</dd></div>
      <div><dt>保管場所</dt><dd>${esc(e.locationLabel||'未記録')}</dd></div>
      <div><dt>増減数</dt><dd>${esc(historyDeltaText(e))}</dd></div>
      <div><dt>対象ロットの数量（変更前→変更後）</dt><dd>${esc(historyLotQtyText(e))}</dd></div>
      <div><dt>単価（変更前→変更後）</dt><dd>${esc(historyMoneyRange(e.costBefore,e.costAfter))}</dd></div>
      <div><dt>金額（変更前→変更後）</dt><dd>${esc(historyMoneyRange(e.amountBefore,e.amountAfter))}</dd></div>
      <div><dt>対象ロットID</dt><dd>${esc(e.lotId)}${e.lotQtyRemaining!=null?`（現在残 ${num(e.lotQtyRemaining)}）`:''}</dd></div>
      <div><dt>記録者</dt><dd>${esc(e.actorNameLabel||'未記録')}</dd></div>
      <div><dt>備考</dt><dd>${esc(e.note||'—')}</dd></div>
    </dl>
    ${batch}
  </div>`
}
function historyPage(){
  ensureHistoryDefaults()
  const h=state.history
  const result=state.historyResult
  const opt=(value,label,current)=>`<option value="${esc(value)}" ${String(current)===String(value)?'selected':''}>${esc(label)}</option>`
  const kindOpts=[['','すべて'],['opening','初期在庫'],['inbound','入庫'],['outbound','出庫'],['outbound_shortage','不足出庫'],['stocktake','棚卸調整'],['correction','訂正'],['opening_correction','初期在庫の訂正'],['inbound_correction','入庫の訂正']]
  const cust=h.customerId?(state.data.customers||[]).find(c=>String(c.id)===String(h.customerId)):null
  const prod=h.productId?(state.data.products||[]).find(p=>String(p.id)===String(h.productId)):null
  const total=result?result.total:null
  const page=result?result.page:h.page
  const pages=result?result.totalPages:0
  $('#main').innerHTML=`<section class="panel history-panel">
    <p class="notice">期間は<strong>記録日時（日本時間）</strong>を基準にします。終了日の一日分も含みます。変更前・変更後の数量は<strong>対象ロットの残数</strong>です（商品全体の残数ではありません）。顧客名・商品名は現在の台帳名称です。</p>
    <div class="bar history-filters">
      <div class="history-filter-row history-filter-dates">
        <label>開始日（記録日時）<input id="hFrom" type="date" value="${esc(h.from)}"></label>
        <label>終了日（記録日時）<input id="hTo" type="date" value="${esc(h.to)}"></label>
        <button type="button" id="hThisMonth">今月</button>
        <button type="button" id="hPrevMonth">先月</button>
      </div>
      <div class="history-filter-row history-filter-criteria">
        ${searchPickerMarkup({label:'顧客',inputId:'hCustomerQ',listId:'hCustomerList',clearId:'hCustomerClear',hintId:'hCustomerHint',placeholder:'顧客名で絞り込み',value:cust?cust.name:'',required:false})}
        ${searchPickerMarkup({label:'商品',inputId:'hProductQ',listId:'hProductList',clearId:'hProductClear',hintId:'hProductHint',placeholder:'品番・商品名で絞り込み',value:prod?historyProductLabel(prod):'',required:false})}
        <label>操作内容<select id="hKind">${kindOpts.map(([v,l])=>opt(v,l,h.kind||'')).join('')}</select></label>
        <label>状態${conditionSelectHtml('hCondition',h.condition||'',{allowAll:true})}</label>
        <label>保管場所<select id="hLocation"><option value="">すべて</option>${(state.data.locations||[]).map(l=>opt(l.id,l.label,h.locationId)).join('')}</select></label>
        <button type="button" class="primary" id="hRun">表示する</button>
        <button type="button" id="hClear">条件を解除</button>
      </div>
    </div>
    <div class="bar">
      <span class="count">${result?`${num(total)}件中 ${total?num((page-1)*result.pageSize+1):0}–${num(Math.min(page*result.pageSize,total))}件を表示（${esc(result.sortLabel||'記録日時の新しい順')}・1ページ ${result.pageSize}件）`:'条件を選んで「表示する」を押してください。'}</span>
      <button type="button" id="hPrev" ${result&&page>1?'':'disabled'}>前へ</button>
      <button type="button" id="hNext" ${result&&page<pages?'':'disabled'}>次へ</button>
      <span class="count">${result&&pages?`ページ ${page} / ${pages}`:''}</span>
    </div>
    ${listNote('履歴の見方','ロット単位の既存記録を新しい順に表示します。在庫0のロットや使用停止の顧客・商品の履歴も残します。同一出庫が複数ロットに分かれる場合は詳細でロット内訳を確認できます。履歴の閲覧では在庫データを変更しません。')}
    <div class="list-stage" id="stockliststage"><div id="historybody" class="tablewrap period-tablewrap"></div><div class="list-grid" id="stocklistgrid" hidden></div></div>
  </section>`
  const stage=$('#stockliststage')
  mountStockDisplay(stage,'history',()=>paint())
  if(stage&&typeof DisplayMode!=='undefined')DisplayMode.apply(stage,stockScreenId('history'))
  const syncFields=()=>{
    h.from=$('#hFrom').value;h.to=$('#hTo').value
    h.kind=$('#hKind').value;h.condition=$('#hCondition')?$('#hCondition').value:''
    h.locationId=$('#hLocation').value
  }
  const custInput=$('#hCustomerQ')
  const prodInput=$('#hProductQ')
  bindOpeningSearchPicker({
    input:custInput,list:$('#hCustomerList'),clearBtn:$('#hCustomerClear'),hint:$('#hCustomerHint'),
    getItems:()=>filterHistoryCustomers(custInput.value,customersWithProducts(state.data.customers||[])).slice(0,40).map(c=>({
      id:c.id,label:c.name,
      html:`<span class="dm-primary">${esc(c.name)}</span>${c.active?'':'<span class="badge stop">停止</span>'}${c.kana?`<span class="sub dm-secondary">${esc(c.kana)}</span>`:''}`,
    })),
    emptyText:'該当する顧客はありません。',
    isConfirmed:()=>!!h.customerId,
    confirmedLabel:()=>{
      const c=(state.data.customers||[]).find(x=>String(x.id)===String(h.customerId))
      return c?c.name:''
    },
    onPick:item=>{h.customerId=String(item.id);h.page=1;custInput.value=item.label},
    onClear:()=>{h.customerId='';h.page=1},
    onQueryChange:v=>{if(h.customerId){h.customerId='';h.page=1}return false},
  })
  bindOpeningSearchPicker({
    input:prodInput,list:$('#hProductList'),clearBtn:$('#hProductClear'),hint:$('#hProductHint'),
    getItems:()=>filterHistoryProducts(prodInput.value).slice(0,40).map(p=>({
      id:p.id,label:historyProductLabel(p),
      html:`<span class="dm-primary">${esc(historyProductLabel(p))}</span>${p.active?'':'<span class="badge stop">停止</span>'}`,
    })),
    emptyText:'該当する商品はありません。',
    isConfirmed:()=>!!h.productId,
    confirmedLabel:()=>{
      const p=(state.data.products||[]).find(x=>String(x.id)===String(h.productId))
      return p?historyProductLabel(p):''
    },
    onPick:item=>{h.productId=String(item.id);h.page=1;prodInput.value=item.label},
    onClear:()=>{h.productId='';h.page=1},
    onQueryChange:v=>{if(h.productId){h.productId='';h.page=1}return false},
  })
  $('#hThisMonth').onclick=()=>{h.from=monthStartISO();h.to=todayISO();h.page=1;paint()}
  $('#hPrevMonth').onclick=()=>{const b=prevMonthBounds();h.from=b.from;h.to=b.to;h.page=1;paint()}
  $('#hRun').onclick=async()=>{syncFields();h.page=1;try{await loadStockHistory();paint()}catch(e){toast(e.message)}}
  $('#hClear').onclick=()=>clearHistoryFilters()
  $('#hPrev').onclick=async()=>{if(!result||page<=1)return;syncFields();h.page=page-1;try{await loadStockHistory();paint()}catch(e){toast(e.message)}}
  $('#hNext').onclick=async()=>{if(!result||page>=pages)return;syncFields();h.page=page+1;try{await loadStockHistory();paint()}catch(e){toast(e.message)}}
  const body=$('#historybody')
  if(!result){body.innerHTML='<p class="dialogbody">条件を選んで「表示する」を押してください。</p>';return}
  const events=result.events||[]
  body.innerHTML=`<table class="period-table history-table"><thead><tr>
    <th>記録日時</th><th>操作</th><th>顧客</th><th>商品</th><th>加工</th><th>増減数</th><th>記録者</th><th>詳細</th>
  </tr></thead><tbody>
    ${events.map((e,i)=>{
      const batchMark=e.batchLineCount>1?`<span class="sub">同一操作 ${e.batchLineIndex}/${e.batchLineCount}</span>`:''
      const stopCust=e.customerActive===false?'<span class="badge stop">停止</span>':''
      const stopProd=e.productActive===false?'<span class="badge stop">停止</span>':''
      return `<tr>
        <td class="hist-at">${esc(historyShortAt(e.at))}</td>
        <td class="hist-kind">${esc(e.kindLabel)}${batchMark}</td>
        <td class="hist-customer dm-primary">${esc(e.customerName)}${stopCust}</td>
        <td class="hist-product"><span class="dm-primary">${esc(e.code)}</span><span class="sub dm-secondary">${esc(e.productName)}${stopProd}</span></td>
        <td class="hist-spec">${esc(historyListSpecText(e))}</td>
        <td class="hist-delta qty">${esc(historyDeltaText(e))}</td>
        <td class="hist-actor">${esc(e.actorNameLabel||'未記録')}</td>
        <td class="hist-detail"><button type="button" class="quiet" data-hist-detail="${i}">開く</button></td>
      </tr>`
    }).join('')||'<tr><td colspan="8">該当する履歴はありません。</td></tr>'}
  </tbody></table>`
  body.querySelectorAll('[data-hist-detail]').forEach(b=>b.onclick=()=>{
    const e=events[Number(b.dataset.histDetail)]
    if(!e)return
    const dlg=$('#dialog')
    dlg.classList.add('history-detail-dialog')
    const canCorrect=stockCanWrite()&&!['opening_correction','inbound_correction','outbound_correction','move_void'].includes(e.kind)
    dlg.innerHTML=`<div class="dialoghead"><h2>履歴の詳細</h2><button type="button" id="close" class="quiet">閉じる</button></div><div class="dialogbody history-detail-body">
      ${historyDetailHtml(e)}
      <p class="sub">${esc(result.qtyScopeNote||'')}</p>
      <p class="sub">${esc(result.namesNote||'')}</p>
      ${canCorrect?`<div class="dialogactions" style="position:static;margin-top:1rem"><button type="button" id="histCorrect">この記録を訂正</button></div>`:''}
    </div>`
    const cleanup=()=>{dlg.classList.remove('history-detail-dialog');dlg.innerHTML=''}
    dlg.addEventListener('close',cleanup,{once:true})
    dlg.showModal();$('#close').onclick=()=>dlg.close()
    const corr=$('#histCorrect')
    if(corr)corr.onclick=()=>openHistoryCorrectDialog(e)
  })
}
function openHistoryCorrectDialog(e){
  if(!stockCanWrite()){toast('閲覧専用のため、訂正できません。');return}
  const dlg=$('#dialog')
  const isRewrite=e.kind==='inbound'||e.kind==='opening'
  dlg.innerHTML=`<form><div class="dialoghead"><h2>履歴の訂正</h2></div><div class="dialogbody">
    <p>${esc(e.kindLabel)}（記録ID ${e.id}）を訂正します。元の記録は残し、訂正前後・訂正者・訂正日時を追記します。</p>
    ${isRewrite?`<div class="grid"><label>訂正後の数量<input id="hcQty" inputmode="numeric" value="${esc(e.qtyAfter??'')}"></label><label>訂正後の仕入単価<input id="hcCost" inputmode="numeric" value="${esc(e.unitCost??e.costAfter??'')}"></label></div>
      <p class="notice">未消費の入荷・初期在庫のみ数量・単価を直せます。後続がある場合は取消になります。</p>`:
      `<p class="notice">後続の入出庫がある、または出庫・棚卸の記録は、数量直書きせず取消（逆仕訳）で整合を取ります。</p>`}
    <label>訂正の理由（必須）<input id="hcReason"></label><p id="error"></p>
  </div><div class="dialogactions"><button type="button" id="close">戻る</button><button type="button" class="primary" id="save">${isRewrite?'確認して訂正':'取消として訂正'}</button></div></form>`
  if(!dlg.open)dlg.showModal()
  dlg.querySelector('form').onsubmit=ev=>ev.preventDefault()
  $('#close').onclick=()=>{dlg.close();dlg.innerHTML=''}
  $('#save').onclick=async()=>{
    const err=$('#error');err.textContent=''
    if(!$('#hcReason').value.trim()){err.textContent='訂正の理由を入力してください。';return}
    const button=$('#save');button.disabled=true
    const body={moveId:Number(e.id),reason:$('#hcReason').value.trim()}
    if(isRewrite){
      const q=$('#hcQty').value.trim(),c=$('#hcCost').value.trim()
      if(!/^\d+$/.test(q)||!/^\d+$/.test(c)){err.textContent='数量と仕入単価を入力してください。';button.disabled=false;return}
      body.qty=Number(q);body.unitCost=Number(c)
    }
    try{
      const result=await api('/api/history/correct',body)
      dlg.close();dlg.innerHTML=''
      toast(result.message||(result.mode==='void'?'取消（訂正）を記録しました。':'訂正しました。'))
      await loadStockHistory();paint()
    }catch(ex){err.textContent=ex.message;button.disabled=false}
  }
}
async function loadMoveTargets(){
  const q=new URLSearchParams({mode:state.moveMode==='out'?'out':'in'})
  if(state.moveQ)q.set('q',state.moveQ)
  state.moveTargets=await api('/api/move/targets?'+q.toString())
}
function periodQueryParams(){
  ensurePeriodDefaults()
  const p=state.period
  const q=new URLSearchParams({from:p.from,to:p.to,group:p.group||'detail'})
  if(p.customerId)q.set('customerId',p.customerId)
  if(p.productId)q.set('productId',p.productId)
  if(p.size)q.set('size',p.size)
  if(p.spec)q.set('spec',p.spec)
  if(p.locationId)q.set('locationId',p.locationId)
  if(p.condition)q.set('condition',p.condition)
  return q
}
async function runPeriodSummary(){
  const p=state.period
  if(!p.from||!p.to){toast('開始日と終了日を入力してください。');return}
  if(p.from>p.to){toast('開始日が終了日より後になっています。');return}
  state.periodResult=await api('/api/period-summary?'+periodQueryParams().toString())
  paint()
}
function clearPeriodFilters(){
  state.period={from:monthStartISO(),to:todayISO(),customerId:'',productId:'',size:'',spec:'',locationId:'',condition:'',group:state.period.group||'detail'}
  state.periodResult=null
  paint()
}
function periodPage(){
  ensurePeriodDefaults()
  const p=state.period
  const sizes=[...new Set((state.data.products||[]).flatMap(x=>x.sizes||[]))]
  const specs=new Map()
  ;(state.data.products||[]).forEach(prod=>(prod.links||[]).forEach(l=>specs.set(l.embroidery||'none',specLabel(l.embroidery))))
  const opt=(value,label,current)=>`<option value="${esc(value)}" ${String(current)===String(value)?'selected':''}>${esc(label)}</option>`
  const result=state.periodResult
  const totals=result&&result.totals
  $('#main').innerHTML=`<section class="panel period-panel">
    <div class="bar period-filters">
      <label>開始日<input id="pFrom" type="date" value="${esc(p.from)}"></label>
      <label>終了日<input id="pTo" type="date" value="${esc(p.to)}"></label>
      <button type="button" id="pThisMonth">今月</button>
      <button type="button" id="pPrevMonth">先月</button>
      <label>顧客<select id="pCustomer"><option value="">すべて</option>${(state.data.customers||[]).map(c=>opt(c.id,c.name,p.customerId)).join('')}</select></label>
      <label>商品<select id="pProduct"><option value="">すべて</option>${(state.data.products||[]).map(prod=>opt(prod.id,`${prod.code} ${prod.name} ${prod.color}（ID ${prod.id}）`,p.productId)).join('')}</select></label>
      <label>サイズ<select id="pSize"><option value="">すべて</option>${sizes.map(s=>opt(s,s,p.size)).join('')}</select></label>
      <label>加工<select id="pSpec"><option value="">すべて</option>${[...specs].map(([k,v])=>opt(k,v,p.spec)).join('')}</select></label>
      <label>保管場所<select id="pLocation"><option value="">すべて</option>${(state.data.locations||[]).map(l=>opt(l.id,l.label,p.locationId)).join('')}</select></label>
      <label>状態${conditionSelectHtml('pCondition',p.condition||'',{allowAll:true})}</label>
      <button type="button" class="primary" id="pRun">集計する</button>
      <button type="button" id="pClear">条件をクリア</button>
    </div>
    <div class="tabs" id="periodGroups">${[['detail','明細'],['product','商品別'],['customer','顧客別'],['location','場所別']].map(([id,label])=>`<button type="button" data-group="${id}" class="${(p.group||'detail')===id?'active':''}">${label}</button>`).join('')}</div>
    <div class="total period-totals">
      <div>期間内入庫数<strong>${totals?num(totals.inboundQty):'—'}</strong></div>
      <div>期間内出庫数<strong>${totals?num(totals.outboundQty):'—'}</strong></div>
      <div>訂正増減数<strong>${totals?num(totals.correctionQty):'—'}</strong></div>
      <div>入庫金額（仕入原価）<strong>${totals?periodInAmount(totals):'—'}</strong></div>
      <div>出庫金額（仕入原価）<strong>${totals?yen(totals.outboundAmount):'—'}</strong></div>
    </div>
    <div class="bar">
      <button type="button" id="pCsv" ${result?'':'disabled'}>CSV</button>
      <button type="button" id="pXlsx" ${result?'':'disabled'}>Excel</button>
      <span class="count">${result?`${(result.rows||[]).length}行（算出可 ${totals.computableRows} / 算出不可 ${totals.unavailableRows}）`:''}</span>
    </div>
    ${listNote('集計の見方','業務日（入荷日・出庫日・在庫基準日）で集計します。登録日時は使いません。金額は仕入原価です。期首＋入庫−出庫＋訂正増減＝期末。業務日がない履歴がある行は算出不可とし、0で埋めません。初期在庫は期間内入庫に数えません。')}
    <div class="list-stage" id="stockliststage"><div id="periodbody" class="tablewrap period-tablewrap"></div><div class="list-grid" id="stocklistgrid" hidden></div></div>
  </section>`
  const stage=$('#stockliststage')
  mountStockDisplay(stage,'period',()=>paint())
  if(stage&&typeof DisplayMode!=='undefined')DisplayMode.apply(stage,stockScreenId('period'))
  const syncFields=()=>{
    p.from=$('#pFrom').value;p.to=$('#pTo').value
    p.customerId=$('#pCustomer').value;p.productId=$('#pProduct').value
    p.size=$('#pSize').value;p.spec=$('#pSpec').value;p.locationId=$('#pLocation').value
    p.condition=$('#pCondition')?$('#pCondition').value:''
  }
  $('#pThisMonth').onclick=()=>{p.from=monthStartISO();p.to=todayISO();paint()}
  $('#pPrevMonth').onclick=()=>{const b=prevMonthBounds();p.from=b.from;p.to=b.to;paint()}
  $('#pRun').onclick=async()=>{syncFields();try{await runPeriodSummary()}catch(e){toast(e.message)}}
  $('#pClear').onclick=()=>clearPeriodFilters()
  $('#periodGroups').querySelectorAll('button').forEach(b=>b.onclick=async()=>{
    syncFields();p.group=b.dataset.group
    if(state.periodResult){try{await runPeriodSummary()}catch(e){toast(e.message)}}
    else paint()
  })
  const dl=async(path,filename)=>{
    syncFields()
    const r=await fetch(BASE+path+'?'+periodQueryParams().toString())
    if(!r.ok){const j=await r.json().catch(()=>({}));throw Error(j.error||'書き出せませんでした。')}
    const blob=await r.blob()
    const a=document.createElement('a')
    a.href=URL.createObjectURL(blob);a.download=filename;a.click()
    setTimeout(()=>URL.revokeObjectURL(a.href),1000)
  }
  $('#pCsv').onclick=async()=>{try{await dl('/api/period-summary/export.csv','期間入出荷集計.csv')}catch(e){toast(e.message)}}
  $('#pXlsx').onclick=async()=>{try{await dl('/api/period-summary/export.xlsx','期間入出荷集計.xlsx')}catch(e){toast(e.message)}}
  const body=$('#periodbody')
  if(!result){body.innerHTML='<p class="dialogbody">条件を選んで「集計する」を押してください。</p>';return}
  if(p.group==='detail'){
    body.innerHTML=`<table class="period-table"><thead><tr>
      <th>顧客</th><th>品番・商品名・色</th><th>加工</th><th>サイズ</th><th>状態</th><th>保管場所</th>
      <th>期首在庫数</th><th>期間内入庫数</th><th>期間内出庫数</th><th>訂正増減数</th><th>期末在庫数</th>
      <th>期間内入庫金額（仕入原価）</th><th>期間内出庫金額（仕入原価）</th><th></th>
    </tr></thead><tbody>
      ${(result.rows||[]).map((row,i)=>{
        if(!row.computable){
          return `<tr class="period-unavailable"><td>${esc(row.customerName)}</td><td>${esc(row.code)} ${esc(row.productName)} ${esc(row.color)}<span class="sub">商品ID ${row.productId}</span></td><td>${esc(row.embroideryLabel)}</td><td>${esc(row.size)}</td><td>${esc(row.conditionLabel||conditionLabel(row.condition))}</td><td>${esc(row.locationLabel)}</td><td colspan="7">算出不可：${esc(row.unavailableReason||'')}</td><td></td></tr>`
        }
        const prices=(row.priceBreakdown||[]).length>1?`<details class="price-breakdown"><summary>出庫単価内訳</summary><ul>${row.priceBreakdown.map(x=>`<li>${yen(x.unitCost)} × ${num(x.qty)}枚 ＝ ${yen(x.amount)}</li>`).join('')}</ul></details>`:''
        return `<tr>
          <td>${esc(row.customerName)}</td>
          <td>${esc(row.code)} ${esc(row.productName)} ${esc(row.color)}<span class="sub">商品ID ${row.productId}</span></td>
          <td>${esc(row.embroideryLabel)}</td><td>${esc(row.size)}</td><td>${esc(row.conditionLabel||conditionLabel(row.condition))}</td><td>${esc(row.locationLabel)}</td>
          <td class="qty">${num(row.openingQty)}</td><td class="qty">${num(row.inboundQty)}</td><td class="qty">${num(row.outboundQty)}</td>
          <td class="qty">${num(row.correctionQty)}</td><td class="qty">${num(row.closingQty)}</td>
          <td class="money">${periodInAmount(row)}</td><td class="money">${yen(row.outboundAmount)}${prices}</td>
          <td><button type="button" class="quiet" data-period-hist="${i}">内訳</button></td>
        </tr>`
      }).join('')||'<tr><td colspan="14">該当する行がありません。</td></tr>'}
    </tbody></table>`
    body.querySelectorAll('[data-period-hist]').forEach(b=>b.onclick=()=>showPeriodHistory(result.rows[Number(b.dataset.periodHist)]))
  }else{
    body.innerHTML=(result.groups||[]).map(g=>`<article class="product-stock-group">
      <h2 class="dm-primary product-stock-title">${esc(g.title)}</h2>
      <p class="dm-secondary product-stock-total">入庫${num(g.inboundQty)} / 出庫${num(g.outboundQty)} / 訂正${num(g.correctionQty)}　入庫金額${periodInAmount(g)} / 出庫金額${yen(g.outboundAmount)}</p>
      <div class="tablewrap"><table class="period-table"><thead><tr>
        <th>顧客</th><th>品番・商品名・色</th><th>加工</th><th>サイズ</th><th>状態</th><th>保管場所</th>
        <th>期首</th><th>入庫</th><th>出庫</th><th>訂正</th><th>期末</th><th>入庫金額</th><th>出庫金額</th><th></th>
      </tr></thead><tbody>
        ${(g.rows||[]).map((row,i)=>{
          if(!row.computable)return `<tr><td colspan="14">算出不可：${esc(row.customerName)} / ${esc(row.code)} … ${esc(row.unavailableReason||'')}</td></tr>`
          return `<tr>
            <td>${esc(row.customerName)}</td><td>${esc(row.code)} ${esc(row.productName)} ${esc(row.color)}</td>
            <td>${esc(row.embroideryLabel)}</td><td>${esc(row.size)}</td><td>${esc(row.conditionLabel||conditionLabel(row.condition))}</td><td>${esc(row.locationLabel)}</td>
            <td class="qty">${num(row.openingQty)}</td><td class="qty">${num(row.inboundQty)}</td><td class="qty">${num(row.outboundQty)}</td>
            <td class="qty">${num(row.correctionQty)}</td><td class="qty">${num(row.closingQty)}</td>
            <td class="money">${periodInAmount(row)}</td><td class="money">${yen(row.outboundAmount)}</td>
            <td><button type="button" class="quiet" data-cp="${row.customerProductId}" data-size="${esc(row.size)}" data-loc="${row.locationId}" data-condition="${esc(row.condition||'new')}">内訳</button></td>
          </tr>`
        }).join('')}
      </tbody></table></div>
    </article>`).join('')||'<p class="dialogbody">該当する行がありません。</p>'
    body.querySelectorAll('[data-cp]').forEach(b=>b.onclick=()=>{
      const row=(result.rows||[]).find(r=>String(r.customerProductId)===b.dataset.cp&&r.size===b.dataset.size&&String(r.locationId)===b.dataset.loc&&String(r.condition||'new')===String(b.dataset.condition||'new'))
      if(row)showPeriodHistory(row)
    })
  }
}
function showPeriodHistory(row){
  const dlg=$('#dialog')
  if(!row.computable){
    dlg.innerHTML=`<div class="dialoghead"><h2>内訳</h2><button type="button" id="close" class="quiet">閉じる</button></div><div class="dialogbody"><p>算出不可：${esc(row.unavailableReason||'')}</p></div>`
    dlg.showModal();$('#close').onclick=()=>{dlg.close();dlg.innerHTML=''}
    return
  }
  const prices=(row.priceBreakdown||[]).length?`<h3>出庫単価内訳（仕入原価）</h3><ul>${row.priceBreakdown.map(p=>`<li>${yen(p.unitCost)} × ${num(p.qty)}枚 ＝ ${yen(p.amount)}</li>`).join('')}</ul>`:''
  dlg.innerHTML=`<div class="dialoghead"><h2>期間内の内訳</h2><button type="button" id="close" class="quiet">閉じる</button></div>
    <div class="dialogbody">
      <p>${esc(row.customerName)} / ${esc(row.code)} ${esc(row.productName)} / ${esc(row.size)} / ${esc(row.embroideryLabel)} / ${esc(row.conditionLabel||conditionLabel(row.condition))} / ${esc(row.locationLabel)}</p>
      <p>期首 ${num(row.openingQty)} ＋ 入庫 ${num(row.inboundQty)} − 出庫 ${num(row.outboundQty)} ＋ 訂正 ${num(row.correctionQty)} ＝ 期末 ${num(row.closingQty)}</p>
      ${prices}
      <div class="tablewrap"><table><thead><tr><th>業務日</th><th>登録日時</th><th>区分</th><th>数量</th><th>単価</th><th>金額</th><th>記録者</th><th>備考</th></tr></thead><tbody>
        ${(row.history||[]).map(e=>`<tr>
          <td>${esc(e.businessOn||'')}</td><td>${esc(e.at||'')}</td><td>${esc(e.kindLabel||e.kind)}</td>
          <td class="qty">${num(e.qty)}</td><td class="money">${yen(e.unitCost)}</td><td class="money">${yen(e.amount)}</td>
          <td>${esc(e.actorName||'未記録')}</td><td>${esc(e.note||'')}</td>
        </tr>`).join('')||'<tr><td colspan="8">期間内の明細はありません。</td></tr>'}
      </tbody></table></div>
    </div>`
  dlg.showModal();$('#close').onclick=()=>{dlg.close();dlg.innerHTML=''}
}
/** Legacy standalone 入庫・出庫 page — redirect to 在庫一覧 (dialogs remain). */
function movePage(){
  moveRedirectNotice=true
  state.section='list'
  state.tab='list'
  state.mode='stock'
  stockList()
  if(moveRedirectNotice){moveRedirectNotice=false;toast('入庫・出庫は在庫一覧の各行から行います。')}
}
function moveDialogEl(){return $('#dialog')}
function openInboundDialog(target){
  if(!stockCanWrite()){toast('閲覧専用のため、入庫できません。');return}
  const SM=StockMoves
  const dlg=moveDialogEl()
  const allTargets=(state.moveTargets&&state.moveTargets.targets)||[]
  const draft={
    customerProductId:target?target.customerProductId:null,
    customerId:target?target.customerId:null,
    handleId:target?String(target.customerProductId):'',
    size:target?target.size:'',
    locationId:target?target.locationId:null,
    condition:target?(target.condition||'new'):'new',
    siteId:'',shelfId:'',
    qty:1,
    unitCost:'',
    receivedOn:new Date().toISOString().slice(0,10),
    note:'',
    currentQty:target?target.qty:0,
    customerQuery:'',handleQuery:'',
  }
  state.moveDraft=draft
  state.moveDirty=false
  const handles=openingHandlesFromData(state.data)
  const moveLocationFields=(sel)=>openingLocationFields(sel)
    .replace(/id="openingSite"/g,'id="moveSite"')
    .replace(/id="openingShelf"/g,'id="moveShelf"')
    .replace(/id="openingShelfLabel"/g,'id="moveShelfLabel"')
  const render=()=>{
    const offering=draft.handleId
      ?resolveConfirmedOpeningOffering(handles,draft.customerId,draft.handleId)
      :(draft.customerProductId?handles.find(h=>Number(h.id)===Number(draft.customerProductId)):null)
    if(offering){
      draft.customerProductId=offering.id
      draft.customerId=offering.customerId
      draft.handleId=String(offering.id)
    }
    const customer=resolveConfirmedOpeningCustomer(state.data.customers,draft.customerId)
    const sizes=offering?(state.data.products.find(p=>p.id===offering.productId)||{sizes:[]}).sizes:[]
    const keep=state.opening
    state.opening={siteId:draft.siteId,shelfId:draft.shelfId,locationId:draft.locationId}
    const locSel=openingLocationSelection()
    state.opening=keep
    draft.siteId=locSel.siteId==null?'':String(locSel.siteId)
    draft.shelfId=locSel.shelfId
    if(!target)draft.locationId=locSel.locationId
    const syncCurrentFromTargets=()=>{
      const hit=allTargets.find(t=>Number(t.customerProductId)===Number(draft.customerProductId)&&t.size===draft.size&&Number(t.locationId)===Number(draft.locationId)&&String(t.condition||'new')===String(draft.condition||'new'))
      draft.currentQty=hit?hit.qty:0
    }
    if(target||(draft.customerProductId&&draft.size&&draft.locationId))syncCurrentFromTargets()
    const current=draft.currentQty||0
    const qty=Number(draft.qty)||0
    dlg.innerHTML=`<div class="dialoghead"><h2>入庫する</h2><button type="button" id="closeMove" class="quiet">閉じる</button></div>
      <div class="dialogbody">
        ${target?`<p>${esc(target.customerName)} / ${esc(target.code)} ${esc(target.productName)} / ${esc(target.size)} / ${esc(target.embroideryLabel)} / ${esc(target.locationLabel)}</p>`:
          `<div class="grid">
            ${searchPickerMarkup({label:'顧客',inputId:'moveCustomer',listId:'moveCustomerList',clearId:'moveCustomerClear',hintId:'moveCustomerHint',placeholder:'顧客名またはカナで検索',value:customer?customer.name:(draft.customerQuery||'')})}
            ${searchPickerMarkup({label:'商品と加工',inputId:'moveHandle',listId:'moveHandleList',clearId:'moveHandleClear',hintId:'moveHandleHint',placeholder:customer?'品番・商品名・加工で検索':'先に顧客を選択',value:offering?offeringPickerLabel(offering):(draft.handleQuery||'')})}
          </div>
          <div class="grid">
            <label>サイズ（必須）<select id="moveSize"><option value="">選んでください</option>${sizes.map(s=>`<option value="${esc(s)}" ${draft.size===s?'selected':''}>${esc(s)}</option>`).join('')}</select></label>
            ${moveLocationFields(locSel)}
          </div>`}
        <div class="grid">
          <label>状態（必須）${conditionSelectHtml('inCondition',draft.condition||'new')}</label>
          <label>入庫数量（必須）${SM.qtyStepperHtml('in',draft.qty||1)}</label>
          <label>仕入単価（必須）<input id="inUnitCost" inputmode="numeric" value="${esc(draft.unitCost)}"></label>
          <label>入荷日（必須）<input id="inReceivedOn" type="date" value="${esc(draft.receivedOn||'')}"></label>
        </div>
        <p class="notice">状態は新品を初期選択しています。同じ取扱から中古を初めて入庫する場合も、ここで中古を選んでください（中古0枚のレコードは自動作成しません）。</p>
        <label>備考（任意）<input id="inNote" value="${esc(draft.note||'')}"></label>
        <p id="inPreview">${esc(conditionLabel(draft.condition))}の現在庫 ${num(current)}枚 → 入庫後 ${num(current+qty)}枚</p>
        <p id="moveError"></p>
      </div>
      <div class="dialogactions"><button type="button" id="closeMove2">戻る</button><button type="button" class="primary" id="confirmInbound" ${stockCanWrite()?'':'disabled'}>${num(qty)}枚を入庫する</button></div>`
    let stepper
    const syncPreview=()=>{
      const q=stepper.read()
      draft.qty=q==null?draft.qty:q
      $('#inPreview').textContent=`${conditionLabel(draft.condition)}の現在庫 ${num(draft.currentQty||0)}枚 → 入庫後 ${num((draft.currentQty||0)+(Number(draft.qty)||0))}枚`
      $('#confirmInbound').textContent=`${num(draft.qty||0)}枚を入庫する`
    }
    stepper=SM.bindQtyStepper(dlg,'in',{onChange:()=>{state.moveDirty=true;syncPreview()}})
    const inCond=$('#inCondition')
    if(inCond)inCond.onchange=()=>{draft.condition=inCond.value==='used'?'used':'new';syncCurrentFromTargets();state.moveDirty=true;syncPreview()}
    $('#inUnitCost').oninput=()=>{draft.unitCost=$('#inUnitCost').value;state.moveDirty=true}
    $('#inReceivedOn').oninput=()=>{draft.receivedOn=$('#inReceivedOn').value;state.moveDirty=true}
    $('#inNote').oninput=()=>{draft.note=$('#inNote').value;state.moveDirty=true}
    const close=()=>{if(state.moveDirty&&!window.confirm('入力中の内容を破棄しますか？'))return;dlg.close();dlg.innerHTML='';state.moveDirty=false}
    $('#closeMove').onclick=close;$('#closeMove2').onclick=close
    dlg.oncancel=(ev)=>{ev.preventDefault();close()}
    if(!target){
      const sizeEl=$('#moveSize')
      if(sizeEl)sizeEl.onchange=()=>{draft.size=sizeEl.value;state.moveDirty=true}
      const siteEl=$('#moveSite')
      if(siteEl)siteEl.onchange=()=>{draft.siteId=siteEl.value;draft.shelfId='';draft.locationId=null;state.moveDirty=true;render()}
      const shelfEl=$('#moveShelf')
      if(shelfEl)shelfEl.onchange=()=>{draft.shelfId=shelfEl.value;state.moveDirty=true;render()}
      bindOpeningSearchPicker({
        input:$('#moveCustomer'),list:$('#moveCustomerList'),clearBtn:$('#moveCustomerClear'),hint:$('#moveCustomerHint'),
        getItems:()=>filterOpeningCustomers(customersWithProducts(state.data.customers),$('#moveCustomer').value).map(c=>({id:c.id,label:c.name,html:esc(c.name),raw:c})),
        emptyText:'該当する顧客がありません',
        isConfirmed:()=>!!resolveConfirmedOpeningCustomer(state.data.customers,draft.customerId),
        confirmedLabel:()=>(resolveConfirmedOpeningCustomer(state.data.customers,draft.customerId)||{}).name||'',
        onPick:item=>{draft.customerId=item.id;draft.customerQuery=item.label;draft.handleId='';draft.customerProductId=null;draft.size='';draft.handleQuery='';state.moveDirty=true;render()},
        onClear:()=>{Object.assign(draft,clearOpeningCustomerSelection(draft));draft.customerQuery='';state.moveDirty=true;render()},
        onQueryChange:v=>{draft.customerQuery=v;if(draft.customerId){draft.customerId=null;draft.handleId='';draft.customerProductId=null;draft.size='';render();return true}return false},
      })
      bindOpeningSearchPicker({
        input:$('#moveHandle'),list:$('#moveHandleList'),clearBtn:$('#moveHandleClear'),hint:$('#moveHandleHint'),
        getItems:()=>filterOpeningOfferings(handles,draft.customerId,$('#moveHandle').value).map(h=>({id:h.id,label:offeringPickerLabel(h),html:esc(offeringPickerLabel(h)),raw:h})),
        emptyText:'該当する商品・加工がありません',
        isConfirmed:()=>!!resolveConfirmedOpeningOffering(handles,draft.customerId,draft.handleId),
        confirmedLabel:()=>{const h=resolveConfirmedOpeningOffering(handles,draft.customerId,draft.handleId);return h?offeringPickerLabel(h):''},
        onPick:item=>{draft.handleId=String(item.id);draft.customerProductId=item.id;draft.handleQuery=item.label;draft.size='';state.moveDirty=true;render()},
        onClear:()=>{Object.assign(draft,clearOpeningProductFields(draft));draft.handleQuery='';state.moveDirty=true;render()},
        onQueryChange:v=>{draft.handleQuery=v;if(draft.handleId){draft.handleId='';draft.customerProductId=null;draft.size='';render();return true}return false},
      })
    }
    $('#confirmInbound').onclick=async()=>{
      const err=$('#moveError')
      err.textContent=''
      const q=stepper.read()
      if(q==null||q<1){err.textContent='入庫数量を入力してください。';return}
      draft.qty=q
      const costRaw=String($('#inUnitCost').value||'').trim().replace(/,/g,'')
      draft.receivedOn=$('#inReceivedOn').value
      draft.note=$('#inNote').value
      if(!target){
        if(!draft.customerProductId){err.textContent='顧客と商品の取扱を選んでください。';return}
        draft.size=$('#moveSize').value
        if(!draft.size){err.textContent='サイズを選んでください。';return}
        draft.siteId=$('#moveSite')?$('#moveSite').value:draft.siteId
        draft.shelfId=$('#moveShelf')?$('#moveShelf').value:draft.shelfId
        const prev=state.opening
        state.opening={siteId:draft.siteId,shelfId:draft.shelfId,locationId:draft.locationId}
        const sel=openingLocationSelection()
        state.opening=prev
        if(sel.locationId==null){err.textContent='保管場所を選んでください。';return}
        draft.locationId=sel.locationId
      }
      const button=$('#confirmInbound')
      button.disabled=true
      try{
        await api('/api/inbound',{
          token:SM.newMoveToken(),
          customerProductId:Number(draft.customerProductId),
          size:draft.size,
          locationId:Number(draft.locationId),
          condition:draft.condition==='used'?'used':'new',
          qty:Number(draft.qty),
          unitCost:costRaw===''?'':Number(costRaw),
          receivedOn:draft.receivedOn,
          note:draft.note,
        })
        state.moveDirty=false
        dlg.close();dlg.innerHTML=''
        toast('入庫しました。')
        await loadMoveTargets();paint()
      }catch(e){err.textContent=e.message;button.disabled=false}
    }
  }
  if(!dlg.open)dlg.showModal()
  render()
}
function openOutboundDialog(target){
  if(!stockCanWrite()){toast('閲覧専用のため、出庫できません。');return}
  const SM=StockMoves
  const dlg=moveDialogEl()
  let plan=null
  let fingerprint=''
  let confirmChanged=false
  let confirmShortageArmed=false
  state.moveDirty=false
  const outCondition=target.condition||'new'
  const paintDialog=async()=>{
    dlg.innerHTML=`<div class="dialoghead"><h2>出庫する</h2><button type="button" id="closeMove" class="quiet">閉じる</button></div>
      <div class="dialogbody">
        <p>${esc(target.customerName)} / ${esc(target.code)} ${esc(target.productName)} / ${esc(target.size)} / ${esc(target.embroideryLabel)} / ${esc(target.locationLabel)}</p>
        <p><strong>状態：${esc(target.conditionLabel||conditionLabel(outCondition))}</strong>（この状態の在庫だけを減らします。状態をまたぐ自動振替はしません）</p>
        <label>出庫日（必須）<input id="outBusinessOn" type="date" value="${esc(todayISO())}"></label>
        <label>出庫数量（必須）${SM.qtyStepperHtml('out',1)}</label>
        <p id="outPreview">読み込み中…</p>
        <div id="outAlloc"></div>
        <label>備考（任意）<input id="outNote"></label>
        <p id="moveError"></p>
      </div>
      <div class="dialogactions"><button type="button" id="closeMove2">戻る</button><button type="button" class="primary" id="confirmOutbound">出庫する</button></div>`
    const close=()=>{if(state.moveDirty&&!window.confirm('入力中の内容を破棄しますか？'))return;dlg.close();dlg.innerHTML='';state.moveDirty=false}
    $('#closeMove').onclick=close;$('#closeMove2').onclick=close
    dlg.oncancel=(ev)=>{ev.preventDefault();close()}
    const refresh=async()=>{
      const err=$('#moveError');err.textContent=''
      const q=stepper.read()
      if(q==null||q<1){$('#outPreview').textContent='出庫数量を入力してください。';$('#outAlloc').innerHTML='';$('#confirmOutbound').disabled=true;return}
      try{
        plan=await api('/api/outbound/preview',{
          customerProductId:Number(target.customerProductId),
          size:target.size,
          locationId:Number(target.locationId),
          condition:outCondition,
          qty:q,
        })
        fingerprint=plan.fingerprint
        $('#outPreview').textContent=`${conditionLabel(outCondition)}の現在庫 ${num(plan.currentQty)}枚 → 出庫 ${num(plan.outboundQty)}枚 → 出庫後 ${num(plan.afterQty)}枚`
        const allocHtml=SM.allocationTableHtml(plan,esc,yen,num)
        if(plan.needsShortageConfirm||plan.shortfall>0){
          $('#outAlloc').innerHTML=allocHtml+`<p class="notice shortage-confirm">${esc(plan.shortageMessage||(`登録上${num(plan.shortfall)}枚不足。このまま出庫しますか？（出庫後 ${num(plan.afterQty)}枚）`))}</p>`
          $('#confirmOutbound').disabled=!stockCanWrite()
          $('#confirmOutbound').textContent=confirmShortageArmed?'不足のまま出庫する':`${num(plan.outboundQty)}枚を出庫（不足確認）`
        }else{
          $('#outAlloc').innerHTML=allocHtml
          $('#confirmOutbound').disabled=!stockCanWrite()
          $('#confirmOutbound').textContent=confirmChanged?'この内訳で出庫する':`${num(plan.outboundQty)}枚を出庫する`
        }
      }catch(e){$('#outPreview').textContent='';$('#outAlloc').innerHTML='';err.textContent=e.message;$('#confirmOutbound').disabled=true}
    }
    const stepper=SM.bindQtyStepper(dlg,'out',{onChange:()=>{state.moveDirty=true;confirmChanged=false;confirmShortageArmed=false;refresh()}})
    $('#outBusinessOn').oninput=()=>{state.moveDirty=true}
    $('#outNote').oninput=()=>{state.moveDirty=true}
    $('#confirmOutbound').onclick=async()=>{
      const err=$('#moveError');err.textContent=''
      const q=stepper.read()
      if(q==null||q<1){err.textContent='出庫数量を入力してください。';return}
      const businessOn=$('#outBusinessOn').value
      if(!businessOn){err.textContent='出庫日を入力してください。';return}
      if(!plan){err.textContent='出庫内容を確認してください。';return}
      if((plan.needsShortageConfirm||plan.shortfall>0)&&!confirmShortageArmed){
        confirmShortageArmed=true
        err.textContent=plan.shortageMessage||`登録上${num(plan.shortfall)}枚不足。このまま出庫しますか？`
        $('#confirmOutbound').textContent='不足のまま出庫する'
        return
      }
      const button=$('#confirmOutbound');button.disabled=true
      try{
        await api('/api/outbound',{
          token:SM.newMoveToken(),
          customerProductId:Number(target.customerProductId),
          size:target.size,
          locationId:Number(target.locationId),
          condition:outCondition,
          qty:q,
          businessOn,
          note:$('#outNote').value,
          fingerprint,
          confirmChanged,
          confirmShortage:!!(plan.shortfall>0),
        })
        state.moveDirty=false
        dlg.close();dlg.innerHTML=''
        toast(plan.shortfall>0?'不足出庫を登録しました。':'出庫しました。')
        try{await loadMoveTargets()}catch(_){}
        try{if(state.tab==='list')await loadStock()}catch(_){}
        paint()
      }catch(e){
        if(e.status===409&&e.payload&&e.payload.needsReconfirm){
          plan=e.payload.plan
          fingerprint=plan.fingerprint
          confirmChanged=true
          confirmShortageArmed=false
          err.textContent=e.message
          $('#outPreview').textContent=`現在庫 ${num(plan.currentQty)}枚 → 出庫 ${num(plan.outboundQty)}枚 → 出庫後 ${num(plan.afterQty)}枚`
          $('#outAlloc').innerHTML=SM.allocationTableHtml(plan,esc,yen,num)+(plan.shortfall>0?`<p class="notice">${esc(plan.shortageMessage||'')}</p>`:'')
          button.disabled=false
          button.textContent=plan.shortfall>0?'不足のまま出庫する':'この内訳で出庫する'
          return
        }
        err.textContent=e.message;button.disabled=false;confirmShortageArmed=false
      }
    }
    await refresh()
  }
  if(!dlg.open)dlg.showModal()
  paintDialog()
}

function openStocktakeDialog(target){
  if(!stockCanWrite()){toast('閲覧専用のため、棚卸できません。');return}
  const SM=StockMoves
  const dlg=moveDialogEl()
  const current=Number(target.qty)||0
  const cond=target.condition||'new'
  dlg.innerHTML=`<div class="dialoghead"><h2>棚卸調整</h2><button type="button" id="closeMove" class="quiet">閉じる</button></div>
    <div class="dialogbody">
      <p>${esc(target.customerName)} / ${esc(target.code)} ${esc(target.productName)} / ${esc(target.size)} / ${esc(target.embroideryLabel)} / ${esc(target.locationLabel)}</p>
      <p><strong>状態：${esc(target.conditionLabel||conditionLabel(cond))}</strong></p>
      <p>現在庫 <strong>${num(current)}枚</strong></p>
      <label>棚卸日（必須）<input id="stBusinessOn" type="date" value="${esc(todayISO())}"></label>
      <label>実数量（必須）<input id="stActual" inputmode="numeric" value="${esc(current)}"></label>
      <p id="stDelta">差分：0枚</p>
      <label>仕入単価（増分のみ・任意。空欄は原価未確定）<input id="stUnitCost" inputmode="numeric" placeholder="空欄可"></label>
      <label>備考（任意）<input id="stNote"></label>
      <p id="moveError"></p>
    </div>
    <div class="dialogactions"><button type="button" id="closeMove2">戻る</button><button type="button" class="primary" id="confirmStocktake">棚卸を確定</button></div>`
  if(!dlg.open)dlg.showModal()
  const sync=()=>{
    const raw=String($('#stActual').value||'').trim()
    if(!/^\d+$/.test(raw)){$('#stDelta').textContent='実数量を入力してください。';return null}
    const actual=Number(raw)
    const delta=actual-current
    $('#stDelta').textContent=`差分：${delta>0?'+':''}${num(delta)}枚（${num(current)} → ${num(actual)}）`
    return {actual,delta}
  }
  $('#stActual').oninput=sync;sync()
  const close=()=>{dlg.close();dlg.innerHTML=''}
  $('#closeMove').onclick=close;$('#closeMove2').onclick=close
  $('#confirmStocktake').onclick=async()=>{
    const err=$('#moveError');err.textContent=''
    const next=sync()
    if(!next){err.textContent='実数量を入力してください。';return}
    if(next.delta===0){err.textContent='実数量が現在庫と同じです。';return}
    const businessOn=$('#stBusinessOn').value
    if(!businessOn){err.textContent='棚卸日を入力してください。';return}
    const button=$('#confirmStocktake');button.disabled=true
    const costRaw=String($('#stUnitCost').value||'').trim().replace(/,/g,'')
    try{
      await api('/api/stocktake',{
        token:SM.newMoveToken(),
        customerProductId:Number(target.customerProductId),
        size:target.size,
        locationId:Number(target.locationId),
        condition:cond,
        actualQty:next.actual,
        businessOn,
        note:$('#stNote').value,
        unitCost:costRaw===''?undefined:Number(costRaw),
      })
      dlg.close();dlg.innerHTML=''
      toast('棚卸調整を登録しました。')
      try{await loadStock()}catch(_){}
      try{await loadMoveTargets()}catch(_){}
      paint()
    }catch(e){err.textContent=e.message;button.disabled=false}
  }
}
document.querySelectorAll('.switch button[data-mode]').forEach(b=>b.onclick=async()=>{
  $('#desknote').hidden=true
  await setStockSection(b.dataset.mode==='masters'?'setup':'list')
})
$('#desk').onclick=async()=>{
  if(!(await ensureCanNavigate()))return
  if(embedded){window.parent.postMessage({type:'desk-catalog',mode:'desk'},location.origin);return}
  $('#desknote').hidden=false
}
window.addEventListener('message',async e=>{
  if(e.origin!==location.origin||!e.data||e.data.type!=='stock-section')return
  await setStockSection(e.data.section,{setupTab:e.data.setupTab,silent:embedded})
})
window.deskEmbedCanLeave=()=>ensureCanNavigate()
window.deskDialogIsDirty=(dlg)=>!!(state.editDirty||state.openingDirty||state.moveDirty||(dlg&&dlg.dataset&&dlg.dataset.deskDirty==='1'))
if(window.DeskHistory){
  window.DeskHistory.install({
    restore:async()=>{
      const section=new URLSearchParams(location.search).get('section')
      if(section)await setStockSection(section,{silent:true})
    },
    leaveGuard:()=>ensureCanNavigate(),
    dialogDirty:(dlg)=>!!(state.editDirty||state.openingDirty||state.moveDirty||(dlg&&dlg.dataset&&dlg.dataset.deskDirty==='1'))
  })
}
boot().catch(e=>{console.error(e);state.bootFailed=true;const m=$('#main');if(m)m.textContent=STOCK_LOAD_ERROR+((e&&e.message&&e.message!==STOCK_LOAD_ERROR)?'（'+e.message+'）':'')})
