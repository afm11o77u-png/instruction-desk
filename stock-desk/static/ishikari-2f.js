// 石狩倉庫2F 棚番号：配置図と棚番号一覧を1つのデータから描く。編集モードで図と一覧を直して保存する。
'use strict';
const SIDES=[['t','top'],['r','right'],['b','bottom'],['l','left']];
function cellStyle(b){
  let s=`grid-area:${b.r}/${b.c}/span ${b.rs}/span ${b.cs};font-size:${Number(b.size).toFixed(1)}px;background:${b.bg};color:${b.fg};font-weight:700`;
  for(const [k,n] of SIDES)if((b.border||'').includes(k))s+=`;border-${n}:1px solid #6D8479`;
  return s;
}
const nameKey=v=>String(v??'').normalize('NFKC').replace(/\s+/g,'').toLowerCase();
const searchKey=v=>String(v??'').trim().normalize('NFKC').toLowerCase();
const TEXT_DIRS={h:1,v:1,l:1,r:1};
function textDir(b){const d=b&&b.dir;return TEXT_DIRS[d]?d:(b&&b.vertical?'l':'h')}
const CUSTOMER_LIST_EMPTY='登録された顧客はありません';
function blockPlace(text){return String(text??'').replace(/\r\n|[\r\n]/g,' ')}
// 倉庫の顧客一覧。比較は NFKC のあと localeCompare('ja')。同一は nameKey。在庫場所はブロック表示名を出現順に「、」でつなぐ。
function warehouseCustomerRows(blocks){
  const byKey=new Map();
  for(const b of Array.isArray(blocks)?blocks:[]){
    const place=blockPlace(b&&b.text);
    const seen=new Set();
    for(const c of (b&&Array.isArray(b.customers)?b.customers:[])){
      const name=c&&c.name!=null?String(c.name):'';
      const key=nameKey(name);
      if(!key||seen.has(key))continue;
      seen.add(key);
      const row=byKey.get(key);
      if(row)row.places.push(place);
      else byKey.set(key,{name,places:[place]});
    }
  }
  const rows=[...byKey.values()].map(row=>({name:row.name,place:row.places.join('、')}));
  rows.sort((a,b)=>a.name.normalize('NFKC').localeCompare(b.name.normalize('NFKC'),'ja'));
  return {empty:!rows.length,rows,emptyText:CUSTOMER_LIST_EMPTY};
}
if(typeof module!=='undefined')module.exports={cellStyle,nameKey,textDir,warehouseCustomerRows,CUSTOMER_LIST_EMPTY};
if(typeof document!=='undefined')(function(){
const $=s=>document.querySelector(s);
const map=$('#map'),tbody=$('#items'),search=$('#search'),count=$('#count'),editBtn=$('#edit-toggle'),editor=$('#block-editor'),bar=$('#editbar'),status=$('#edit-status'),loadNote=$('#load-note');
const mapScroll=map.closest('.map-scroll')||map.parentElement;
const mapStage=$('#map-stage'),mapWrap=$('#map-wrap');
let mapFitMode=true,mapScale=1;
const MAP_SCALE_MIN=0.2,MAP_SCALE_MAX=2.0;
const DEFAULT_TEXT_SIZE=18;
function applyMapScale(){
  if(!data||!mapStage||!mapWrap)return;
  const rawW=data.columns.reduce((a,b)=>a+b,0)+24;
  const rawH=data.rows.reduce((a,b)=>a+b,0)+24;
  if(mapFitMode){
    const availW=Math.max(100,(mapScroll.clientWidth||window.innerWidth)-2);
    mapScale=Math.max(MAP_SCALE_MIN,Math.min(1,availW/rawW));
  }else{
    mapScale=Math.max(MAP_SCALE_MIN,Math.min(MAP_SCALE_MAX,mapScale));
  }
  mapWrap.style.transform=mapScale===1?'':`scale(${mapScale})`;
  mapStage.style.width=Math.ceil(rawW*mapScale)+'px';
  mapStage.style.height=Math.ceil(rawH*mapScale)+'px';
  const val=$('#map-zoom-val'),fitBtn=$('#map-fit'),btn100=$('#map-zoom-100');
  if(val)val.textContent=Math.round(mapScale*100)+'%';
  if(fitBtn)fitBtn.classList.toggle('primary',mapFitMode);
  if(btn100)btn100.classList.toggle('primary',!mapFitMode&&Math.abs(mapScale-1)<0.005);
}
if($('#map-fit'))$('#map-fit').onclick=()=>{mapFitMode=true;applyMapScale()};
if($('#map-zoom-100'))$('#map-zoom-100').onclick=()=>{mapFitMode=false;mapScale=1;applyMapScale()};
if($('#map-zoom-out'))$('#map-zoom-out').onclick=()=>{mapFitMode=false;mapScale=Math.max(MAP_SCALE_MIN,Math.round((mapScale-0.1)*10)/10);applyMapScale()};
if($('#map-zoom-in'))$('#map-zoom-in').onclick=()=>{mapFitMode=false;mapScale=Math.min(MAP_SCALE_MAX,Math.round((mapScale+0.1)*10)/10);applyMapScale()};
let saved=null,data=null,version=0,canEdit=false,editing=false,dirty=false,selected=null,selectedCustomer=null,busy=false;
const clone=v=>JSON.parse(JSON.stringify(v));
const newId=p=>p+(crypto.randomUUID?crypto.randomUUID().slice(0,8):Date.now().toString(36)+Math.random().toString(36).slice(2,6));
function el(tag,attrs={},...kids){const e=document.createElement(tag);for(const [k,v] of Object.entries(attrs)){if(k==='text')e.textContent=v;else if(k==='class')e.className=v;else if(k.startsWith('on'))e[k]=v;else e.setAttribute(k,v)}e.append(...kids);return e}
function markDirty(){dirty=true;paintBar()}
function paintBar(){bar.hidden=!editing;status.textContent=dirty?'未保存の変更があります。「保存」で確定します。':'変更はありません。';$('#edit-save').disabled=busy||!dirty;$('#edit-cancel').disabled=busy}
// ---- 配置図 ----
function hasCustomers(b){return !!(b&&Array.isArray(b.customers)&&b.customers.length)}
function custPct(v){return (Math.round(Number(v)*1000)/10)+'%'}
function custTransform(c){
  const dir=TEXT_DIRS[c.dir]?c.dir:'h';
  let t='translate(-50%,-50%)';
  if(dir==='l')t+=' rotate(-90deg)';
  else if(dir==='r')t+=' rotate(90deg)';
  const rot=Number(c.rot)||0;
  if(rot)t+=' rotate('+rot+'deg)';
  return t;
}
function paintCust(span,b,c){
  const dir=TEXT_DIRS[c.dir]?c.dir:'h';
  span.style.position='absolute';
  span.style.left=custPct(c.x);
  span.style.top=custPct(c.y);
  span.style.transform=custTransform(c);
  span.style.fontSize=Number(c.size).toFixed(1)+'px';
  span.style.color=b.fg;
  span.style.fontWeight='700';
  span.style.whiteSpace='pre';
  span.style.writingMode=dir==='v'?'vertical-rl':'horizontal-tb';
  span.style.textOrientation=dir==='v'?'upright':'mixed';
  span.style.maxWidth='none';
  span.style.maxHeight='none';
  span.style.width='max-content';
  span.style.zIndex='1';
  span.style.outline=(editing&&selected===b.id&&c.id===selectedCustomer)?'1px solid #185b3b':'';
}
function renderMap(){
  map.style.gridTemplateColumns=data.columns.map(w=>w+'px').join(' ');
  map.style.gridTemplateRows=data.rows.map(h=>h+'px').join(' ');
  map.replaceChildren(...data.blocks.map(b=>{
    const d=el('div',{class:'cell dir-'+textDir(b)+(editing&&selected===b.id?' selected':''),'data-id':b.id},el('span',{text:b.text}));
    d.style.cssText=cellStyle(b);
    if(hasCustomers(b)){
      d.style.position='relative';
      for(const c of b.customers){
        const span=el('span',{class:'cust','data-cid':c.id,text:c.name});
        paintCust(span,b,c);
        d.append(span);
      }
    }
    if(editing&&selected===b.id)d.append(el('i',{class:'resize','aria-hidden':'true'}));
    d.title=b.text;
    return d;
  }));
  fitAll();
  drawRoute();
  applyMapScale();
}
// 文字が枠に入りきらないときは折り返し、それでも入らなければ文字を小さくして全体を見せる（表示だけ。保存する大きさは変えない）。
const MIN_FIT=6;
function fitCell(d){
  const span=d.querySelector('span'),b=block(d.dataset.id);if(!span||!b)return;
  const max=Number(b.size)||12,w=d.clientWidth-4,h=d.clientHeight-4;if(w<=0||h<=0)return;
  span.style.fontSize='';span.style.width='';span.style.height='';span.style.minHeight='';span.style.whiteSpace='';
  const dir=textDir(b),rotated=dir==='l'||dir==='r',upright=dir==='v';
  // h は幅・高さ。l/r は回転前の幅＝枠の高さ、回転前の高さ＝枠の幅。v は行の長さ＝枠の高さ、列の並び＝枠の幅。
  const line=rotated||upright?h:w,stack=rotated||upright?w:h;
  const along=()=>rotated?span.offsetWidth:upright?Math.max(span.offsetHeight,span.scrollHeight):span.scrollWidth;
  const across=()=>rotated?span.offsetHeight:upright?span.scrollWidth:span.offsetHeight;
  if((rotated||upright)&&along()>line){
    if(rotated)span.style.width=line+'px';
    else{span.style.height=line+'px';span.style.minHeight='0'}
    span.style.whiteSpace='pre-line';
  }
  const fits=()=>along()<=line+0.5&&across()<=stack+0.5;
  if(fits())return;
  let lo=MIN_FIT,hi=max;
  for(let i=0;i<8;i++){const mid=(lo+hi)/2;span.style.fontSize=mid+'px';if(fits())lo=mid;else hi=mid}
  span.style.fontSize=Math.floor(lo*10)/10+'px';
}
function fitAll(){for(const d of map.children)fitCell(d)}
if(document.fonts&&document.fonts.ready)document.fonts.ready.then(()=>{if(data)fitAll()});
// 非表示で読み込まれたときや画面の大きさが変わったときも合わせ直す
let fitQueued=false;if(window.ResizeObserver)new ResizeObserver(()=>{if(fitQueued||!data)return;fitQueued=true;requestAnimationFrame(()=>{fitQueued=false;fitAll();applyMapScale()})}).observe(mapScroll);
function block(id){return data.blocks.find(b=>b.id===id)}
function starts(sizes){const out=[12];for(const s of sizes)out.push(out[out.length-1]+s);return out}
function trackAt(st,x){for(let i=0;i<st.length-1;i++)if(x<st[i+1])return i+1;return st.length-1}
let drag=null,custDrag=null;
function customerSpan(b,c){return map.querySelector(`.cell[data-id="${CSS.escape(b.id)}"] span.cust[data-cid="${CSS.escape(c.id)}"]`)}
function highlightCustomer(b,c){
  const cell=map.querySelector(`.cell[data-id="${CSS.escape(b.id)}"]`);
  if(cell)for(const s of cell.querySelectorAll('span.cust'))s.style.outline=s.dataset.cid===c.id?'1px solid #185b3b':'';
  const box=$('#block-fields [data-customer-settings]');
  if(!box)return;
  const pick=box.querySelector('[aria-label="設定する顧客"]');
  if(pick)pick.value=c.id;
  const dir=box.querySelector('[aria-label="顧客の文字の向き"]');
  if(dir)dir.value=TEXT_DIRS[c.dir]?c.dir:'h';
  const size=box.querySelector('[aria-label="文字の大きさ(px)"]');
  if(size&&document.activeElement!==size)size.value=c.size;
  const rot=box.querySelector('[aria-label="回転(度)"]');
  if(rot&&document.activeElement!==rot)rot.value=c.rot;
}
function beginCustomerDrag(e,cust){
  const cell=cust.closest('.cell');
  const bid=cell&&cell.dataset.id,cid=cust.dataset.cid;
  const active=document.activeElement;
  const editingField=!!(active&&active.closest&&active.closest('#block-editor'));
  if(editingField)active.blur();
  const b=bid&&block(bid);
  const c=b&&(b.customers||[]).find(x=>x.id===cid);
  if(!b||!c)return;
  const switching=selected!==b.id||selectedCustomer!==c.id;
  selected=b.id;selectedCustomer=c.id;
  if(switching||editingField){renderMap();renderEditor()}
  else highlightCustomer(b,c);
  const span=customerSpan(b,c),host=span&&span.closest('.cell');
  if(!span||!host)return;
  custDrag={b,c,span,host,x:e.clientX,y:e.clientY,ox:Number(c.x),oy:Number(c.y),moved:false};
  span.setPointerCapture?.(e.pointerId);
  mapScroll.focus({preventScroll:true});
}
function moveCustomer(e){
  const d=custDrag;if(!d)return;
  if(!d.span.isConnected){
    const span=customerSpan(d.b,d.c);
    if(!span)return;
    d.span=span;d.host=span.closest('.cell');
  }
  const dx=(e.clientX-d.x)/mapScale,dy=(e.clientY-d.y)/mapScale;
  const rect=d.host.getBoundingClientRect();
  const w=rect.width/mapScale,h=rect.height/mapScale;
  if(!(w>0)||!(h>0))return;
  let x=Math.round((d.ox+dx/w)*1000)/1000,y=Math.round((d.oy+dy/h)*1000)/1000;
  if(!Number.isFinite(x)||!Number.isFinite(y))return;
  x=Math.min(1,Math.max(0,x));y=Math.min(1,Math.max(0,y));
  d.c.x=x;d.c.y=y;
  if(x!==d.ox||y!==d.oy)d.moved=true;
  d.span.style.left=custPct(x);d.span.style.top=custPct(y);
}
function finishCustomerDrag(){
  const d=custDrag;if(!d)return;custDrag=null;
  if(!d.moved||!(d.b.customers||[]).includes(d.c))return;
  markDirty();
  const live=customerSpan(d.b,d.c);
  if(live){live.style.left=custPct(d.c.x);live.style.top=custPct(d.c.y)}
  else renderMap();
}
map.addEventListener('pointerdown',e=>{
  if(!editing||e.button!==0)return;
  const cust=e.target.closest&&e.target.closest('span.cust');
  if(cust&&!routeMode){e.preventDefault();e.stopPropagation();beginCustomerDrag(e,cust);return}
  const cell=e.target.closest('.cell');
  if(routeMode){if(cell){e.preventDefault();routeClick(cell)}return}
  if(!cell){selected=null;selectedCustomer=null;renderMap();renderEditor();return}
  const b=block(cell.dataset.id);if(!b)return;
  e.preventDefault();
  mapScroll.focus({preventScroll:true}); // 矢印キー・Deleteを図で受ける
  if(selected!==b.id){selected=b.id;selectedCustomer=hasCustomers(b)?b.customers[0].id:null;renderMap();renderEditor()}
  const target=map.querySelector(`[data-id="${CSS.escape(b.id)}"]`);
  drag={b,mode:e.target.classList.contains('resize')?'resize':'move',x:e.clientX,y:e.clientY,orig:{r:b.r,c:b.c,rs:b.rs,cs:b.cs},moved:false,target};
  target.setPointerCapture?.(e.pointerId);
});
map.addEventListener('pointermove',e=>{
  if(custDrag){moveCustomer(e);return}
  if(!drag)return;
  const dx=(e.clientX-drag.x)/mapScale,dy=(e.clientY-drag.y)/mapScale;
  if(!drag.moved&&Math.abs(e.clientX-drag.x)+Math.abs(e.clientY-drag.y)<4)return;
  drag.moved=true;
  const cs=starts(data.columns),rs=starts(data.rows),o=drag.orig,b=drag.b,nc=data.columns.length,nr=data.rows.length;
  if(drag.mode==='move'){
    b.c=Math.min(Math.max(1,trackAt(cs,cs[o.c-1]+dx+2)),nc-o.cs+1);
    b.r=Math.min(Math.max(1,trackAt(rs,rs[o.r-1]+dy+2)),nr-o.rs+1);
  }else{
    b.cs=Math.max(1,Math.min(trackAt(cs,cs[o.c-1+o.cs]+dx-2)-o.c+1,nc-o.c+1));
    b.rs=Math.max(1,Math.min(trackAt(rs,rs[o.r-1+o.rs]+dy-2)-o.r+1,nr-o.r+1));
  }
  drag.target.style.gridArea=`${b.r}/${b.c}/span ${b.rs}/span ${b.cs}`;
});
function endDrag(){if(custDrag){finishCustomerDrag();return}if(!drag)return;const d=drag;drag=null;if(d.moved)fitCell(d.target);if(d.moved&&(d.b.r!==d.orig.r||d.b.c!==d.orig.c||d.b.rs!==d.orig.rs||d.b.cs!==d.orig.cs)){afterPlace(d.b);markDirty();renderEditor()}}
map.addEventListener('pointerup',endDrag);map.addEventListener('pointercancel',endDrag);
document.addEventListener('keydown',e=>{
  if(!editing||!selected||e.target.closest('input,textarea,select,button'))return;
  const b=block(selected);if(!b)return;
  const nc=data.columns.length,nr=data.rows.length,mv={ArrowLeft:[0,-1],ArrowRight:[0,1],ArrowUp:[-1,0],ArrowDown:[1,0]}[e.key];
  if(mv){e.preventDefault();b.r=Math.min(Math.max(1,b.r+mv[0]),nr-b.rs+1);b.c=Math.min(Math.max(1,b.c+mv[1]),nc-b.cs+1);afterPlace(b);markDirty();renderMap();renderEditor()}
  else if(e.key==='Delete'){e.preventDefault();removeBlock()}
});
// ---- ブロックの編集欄（配置図の下） ----
function linkedItems(b){const k=nameKey(b.text);return k?data.items.filter(it=>nameKey(it.name)===k):[]}
function field(label,input){return el('label',{},label,input)}
function freshCustomerId(used){let id;do{id=newId('c')}while(used.has(id));used.add(id);return id}
function applyCustomerText(b,area){
  const prev=Array.isArray(b.customers)?b.customers:[];
  const lines=area.value.split('\n').map(s=>s.trim()).filter(s=>s!=='');
  if(lines.length>30){alert('顧客は1つのブロックに30件までです。');area.value=prev.map(c=>c.name).join('\n');return}
  if(lines.some(s=>s.length>60)){alert('顧客名は60文字以内で入力してください。');area.value=prev.map(c=>c.name).join('\n');return}
  const used=new Set(),ids=new Set(prev.map(c=>c.id)),n=lines.length,next=[];
  for(let k=0;k<n;k++){
    const name=lines[k],i=prev.findIndex((c,idx)=>!used.has(idx)&&c.name===name);
    if(i>=0){used.add(i);next.push(prev[i]);continue}
    next.push({id:freshCustomerId(ids),name,dir:textDir(b),size:DEFAULT_TEXT_SIZE,rot:0,x:0.5,y:Math.round((k+1)/(n+1)*1000)/1000});
  }
  if(next.length)b.customers=next;else delete b.customers;
  if(!(b.customers||[]).some(c=>c.id===selectedCustomer))selectedCustomer=(b.customers&&b.customers[0]&&b.customers[0].id)||null;
  markDirty();renderMap();
  const note=ensureCustomerItems(b);if(note)linkNote=note;
  renderEditor();
}
function customerFields(b){
  if(isLabel(b.text))return [];
  const prev=Array.isArray(b.customers)?b.customers:[];
  const area=el('textarea',{rows:'3','aria-label':'顧客'});
  area.value=prev.map(c=>c.name).join('\n');
  area.onchange=()=>applyCustomerText(b,area);
  const nodes=[el('div',{class:'fieldrow'},field('顧客',area))];
  if(!prev.length)return nodes;
  const cur=prev.find(c=>c.id===selectedCustomer)||prev[0];
  selectedCustomer=cur.id;
  const pick=el('select',{'aria-label':'設定する顧客'});
  for(const c of prev)pick.append(el('option',{value:c.id,text:c.name}));
  pick.value=cur.id;
  pick.onchange=()=>{selectedCustomer=pick.value;renderMap();renderEditor()};
  const dir=el('select',{'aria-label':'顧客の文字の向き'});
  for(const [value,label] of [['h','横書き'],['v','縦書き'],['l','左に90°回転'],['r','右に90°回転']])dir.append(el('option',{value,text:label}));
  dir.value=TEXT_DIRS[cur.dir]?cur.dir:'h';
  dir.onchange=()=>{cur.dir=dir.value;markDirty();renderMap()};
  const size=el('input',{type:'number',min:'6',max:'40',step:'0.1','aria-label':'文字の大きさ(px)'});
  size.value=cur.size;
  size.onchange=()=>{const v=Number(size.value);if(!(v>=6&&v<=40)){size.value=cur.size;return}cur.size=Math.round(v*10)/10;markDirty();renderMap()};
  const rot=el('input',{type:'number',min:'-180',max:'180',step:'1','aria-label':'回転(度)'});
  rot.value=cur.rot;
  rot.onchange=()=>{const v=Number(rot.value);if(!(v>=-180&&v<=180)){rot.value=cur.rot;return}cur.rot=Math.round(v*10)/10;markDirty();renderMap()};
  const center=el('button',{type:'button',text:'位置を中央に戻す'});
  center.onclick=()=>{cur.x=0.5;cur.y=0.5;markDirty();renderMap()};
  nodes.push(el('div',{class:'fieldrow','data-customer-settings':'1'},field('設定する顧客',pick),field('文字の向き',dir),field('文字の大きさ(px)',size),field('回転(度)',rot),center));
  return nodes;
}
function renderEditor(){
  editor.hidden=!editing;
  if(!editing)return;
  const b=selected&&block(selected),box=$('#block-fields');
  $('#block-delete').disabled=$('#block-copy').disabled=!b;
  if(!b){box.replaceChildren(...(linkNote?[el('p',{class:'hint link-note',text:linkNote})]:[]),el('p',{class:'hint',text:'図のブロックをクリックすると、ここで名称・棚番号・枝番号などを直せます。ドラッグで移動、右下の角をドラッグで大きさを変えられます（矢印キーで1マス移動、Deleteで削除）。'}));return}
  const nc=data.columns.length,nr=data.rows.length;
  const text=el('textarea',{rows:'2',maxlength:'200'});text.value=b.text;
  text.onchange=()=>{const old=b.text;b.text=text.value;if($('#link-names').checked&&nameKey(old))for(const it of data.items)if(nameKey(it.name)===nameKey(old))it.name=b.text.replace(/\s*\n\s*/g,'');markDirty();renderMap();renderItems();renderEditor()};
  const num=(key,label,max)=>{const i=el('input',{type:'number',min:'1',max:String(max),step:'1'});i.value=b[key];i.onchange=()=>{const v=Math.round(Number(i.value));const lim={r:nr-b.rs+1,c:nc-b.cs+1,rs:nr-b.r+1,cs:nc-b.c+1}[key];if(!(v>=1&&v<=lim)){i.value=b[key];return}b[key]=v;afterPlace(b);markDirty();renderMap();renderEditor()};return field(label,i)};
  const size=el('input',{type:'number',min:'6',max:'40',step:'0.1'});size.value=b.size;size.onchange=()=>{const v=Number(size.value);if(!(v>=6&&v<=40)){size.value=b.size;return}b.size=Math.round(v*10)/10;markDirty();renderMap()};
  const color=(key,label)=>{const i=el('input',{type:'color'});i.value=b[key];i.onchange=()=>{b[key]=i.value.toUpperCase();markDirty();renderMap()};return field(label,i)};
  const check=(label,get,set)=>{const i=el('input',{type:'checkbox'});i.checked=get();i.onchange=()=>{set(i.checked);markDirty();renderMap()};return el('label',{class:'check'},i,label)};
  const dirPick=el('select',{'aria-label':'文字の向き'});
  for(const [value,label] of [['h','横書き'],['v','縦書き'],['l','左に90°回転'],['r','右に90°回転']])dirPick.append(el('option',{value,text:label}));
  dirPick.value=textDir(b);
  dirPick.onchange=()=>{b.dir=dirPick.value;b.vertical=b.dir!=='h';markDirty();renderMap()};
  const rows=linkedItems(b);
  const linked=rows.length?el('table',{class:'linked'},el('thead',{},el('tr',{},...['名称','棚番号','名称別の枝番号','棚全体の枝番号'].map(t=>el('th',{text:t})))),el('tbody',{},...rows.map(it=>el('tr',{},el('td',{text:it.name}),...['shelf','branch','all_branch'].map(f=>{const i=el('input',{type:'text',maxlength:'200','aria-label':f});i.value=it[f];i.onchange=()=>{it[f]=i.value.trim();markDirty();renderItems()};return el('td',{},i)})))))
    :el('p',{class:'hint',text:'棚番号一覧に同じ名称の行はありません。一覧の「＋ 行を追加」で追加できます。'});
  const rotateBtn=el('button',{type:'button',text:'90°回転',onclick:()=>rotateBlock(b)});
  box.replaceChildren(
    el('div',{class:'fieldrow'},field('文字',text),num('r','行',nr),num('c','列',nc),num('rs','高さ（マス）',nr),num('cs','幅（マス）',nc),field('文字の大きさ(px)',size),color('bg','背景色'),color('fg','文字色'),
      check('枠線',()=>!!b.border,v=>b.border=v?'trbl':''),field('文字の向き',dirPick)),
    rotateBtn,
    ...(overlapWith(b)?[el('p',{class:'hint warn',text:`「${overlapWith(b).text}」と重なっています。重なったままでは保存できません。`})]:[]),
    ...customerFields(b),
    el('h3',{text:'棚番号一覧の同じ名称の行'}),linked,...(linkNote?[el('p',{class:'hint link-note',text:linkNote})]:[]));
}
function overlapWith(b){return data.blocks.find(o=>o!==b&&o.r<b.r+b.rs&&b.r<o.r+o.rs&&o.c<b.c+b.cs&&b.c<o.c+o.cs)}
// 左上（r, c）は固定。はみ出しは高さ・幅と同じ上限で拒み、重なりも入れ替えない。状態欄に1行だけ出す。
function rotateBlock(b){
  if(!b||b.rs===b.cs)return;
  const rs=b.cs,cs=b.rs,nr=data.rows.length,nc=data.columns.length;
  if(!(rs>=1&&rs<=nr-b.r+1&&cs>=1&&cs<=nc-b.c+1)){status.textContent='回転すると範囲外にはみ出します。';return}
  const prevRs=b.rs,prevCs=b.cs;
  b.rs=rs;b.cs=cs;
  if(overlapWith(b)){b.rs=prevRs;b.cs=prevCs;status.textContent='回転するとほかのブロックと重なります。';return}
  afterPlace(b);markDirty();renderMap();renderEditor();
}
// 希望の位置から近い順に、ほかのブロックと重ならない場所を探す。
function freeSpot(b){const nc=data.columns.length,nr=data.rows.length,cand=[];for(let r=1;r<=nr-b.rs+1;r++)for(let c=1;c<=nc-b.cs+1;c++)cand.push([r,c,Math.abs(r-b.r)*3+Math.abs(c-b.c)]);cand.sort((x,y)=>x[2]-y[2]);for(const [r,c] of cand)if(!data.blocks.some(o=>o.r<r+b.rs&&r<o.r+o.rs&&o.c<c+b.cs&&c<o.c+o.cs))return [r,c];return null}
function addBlock(){
  const src=selected&&block(selected),nc=data.columns.length,nr=data.rows.length;
  const b=src?{...clone(src),id:newId('b')}:{id:newId('b'),r:1,c:1,rs:2,cs:4,text:'新しいブロック',size:DEFAULT_TEXT_SIZE,bg:'#DCECDF',fg:'#173A30',border:'trbl',vertical:false,dir:'h'};
  if(src){b.dir=textDir(src);b.vertical=b.dir!=='h';b.c=Math.min(src.c+src.cs,nc-b.cs+1);b.r=Math.min(src.r,nr-b.rs+1)}
  else{const sc=mapScroll,cs=starts(data.columns),rs=starts(data.rows);b.c=Math.min(trackAt(cs,(sc.scrollLeft+sc.clientWidth/2)/mapScale),nc-b.cs+1);b.r=Math.min(trackAt(rs,(sc.scrollTop+Math.min(sc.clientHeight,rs[rs.length-1]*mapScale)/2)/mapScale),nr-b.rs+1)}
  if(Array.isArray(b.customers)){
    if(!b.customers.length)delete b.customers;
    else{const ids=new Set();for(const c of b.customers)c.id=freshCustomerId(ids)}
  }
  const free=freeSpot(b);if(free){b.r=free[0];b.c=free[1]}
  data.blocks.push(b);selected=b.id;selectedCustomer=hasCustomers(b)?b.customers[0].id:null;linkNote='';
  addItemForBlock(b);
  const note=ensureCustomerItems(b);if(note)linkNote=linkNote?linkNote+' '+note:note;
  markDirty();renderMap();renderEditor();
  map.querySelector(`[data-id="${CSS.escape(b.id)}"]`)?.scrollIntoView({block:'nearest',inline:'nearest'});
}
function customerDeleteRows(b){
  if(!linkOn()||!hasCustomers(b))return [];
  const keys=new Set(b.customers.map(c=>nameKey(c.name)).filter(Boolean));
  if(!keys.size)return [];
  return data.items.filter(it=>{
    const k=nameKey(it.name);
    if(!keys.has(k))return false;
    if(blocksForName(it.name).some(x=>x!==b))return false;
    return !data.blocks.some(x=>x!==b&&hasCustomers(x)&&x.customers.some(c=>nameKey(c.name)===k));
  });
}
function removeBlock(){
  const b=selected&&block(selected);if(!b)return;
  if(!confirm(`「${b.text||'（文字なし）'}」のブロックを削除しますか？（保存するまで確定しません）`))return;
  const base=linkOn()&&!isLabel(b.text)&&data.blocks.filter(x=>x!==b&&nameKey(x.text)===nameKey(b.text)&&nameKey(b.text)).length===0?linkedItems(b):[];
  const rows=base.slice();
  for(const it of customerDeleteRows(b))if(!rows.includes(it))rows.push(it);
  data.blocks=data.blocks.filter(x=>x!==b);linkNote='';
  const label=rows.length===base.length?blockName(b):[...new Set(rows.map(it=>String(it.name||'').replace(/\s*\n\s*/g,'')))].join('・');
  if(rows.length&&confirm(`棚番号一覧の「${label}」の行（${rows.length}行）も削除しますか？\n（キャンセルすると一覧の行は残します）`)){data.items=data.items.filter(it=>!rows.includes(it));linkNote=`一覧の「${label}」の行（${rows.length}行）も削除しました。`;renderItems()}
  if(Array.isArray(data.route))data.route=data.route.filter(id=>id!==b.id);
  selected=null;selectedCustomer=null;markDirty();renderMap();renderEditor();renderRoute();
}
$('#block-add').onclick=()=>{selected=null;addBlock()};
$('#block-copy').onclick=addBlock;
$('#block-delete').onclick=removeBlock;
// 重なったブロックは保存しない（Excelの結合セルにできないため）。
function overlap(){const taken=new Map();for(const b of data.blocks)for(let r=b.r;r<b.r+b.rs;r++)for(let c=b.c;c<b.c+b.cs;c++){const k=r*1000+c,o=taken.get(k);if(o&&o!==b)return [o,b];taken.set(k,b)}return null}
// ---- ルート（通る順。ピッキングリストの石狩倉庫の明細をこの順に並べる） ----
let routeMode=false,routeNote='',routeUndo=[];
const routeShow=$('#route-show');
// 初期値は非表示（11/26 に全員いったん非表示へ戻すため保存キーを v2 に変更）
const ROUTE_SHOW_KEY='ishikari-route-show-v2';
routeShow.checked=false;try{routeShow.checked=localStorage.getItem(ROUTE_SHOW_KEY)==='1';localStorage.removeItem('ishikari-route-show')}catch{}
routeShow.onchange=()=>{try{localStorage.setItem(ROUTE_SHOW_KEY,routeShow.checked?'1':'0')}catch{}drawRoute()};
const SVGNS='http://www.w3.org/2000/svg';
function svg(tag,attrs){const e=document.createElementNS(SVGNS,tag);for(const [k,v] of Object.entries(attrs))e.setAttribute(k,v);return e}
function routeIds(){return (data&&Array.isArray(data.route)?data.route:[]).filter(id=>block(id))}
function blockText(b){return String(b&&b.text||'').replace(/\s*\n\s*/g,'')||'（文字なし）'}
function drawRoute(){
  const layer=$('#route-layer');if(!data||!layer)return;
  if($('#route-box')&&$('#route-box').hidden){layer.replaceChildren();return}
  const cs=starts(data.columns),rs=starts(data.rows),W=cs[cs.length-1]+12,H=rs[rs.length-1]+12;
  layer.setAttribute('width',W);layer.setAttribute('height',H);layer.setAttribute('viewBox',`0 0 ${W} ${H}`);
  const ids=routeIds();
  if(!ids.length||!(routeShow.checked||routeMode)){layer.replaceChildren();return}
  const pts=ids.map(id=>{const b=block(id);return [(cs[b.c-1]+cs[b.c-1+b.cs])/2,(rs[b.r-1]+rs[b.r-1+b.rs])/2]});
  const defs=svg('defs',{}),mk=svg('marker',{id:'route-arrow',viewBox:'0 0 10 10',refX:'9',refY:'5',markerWidth:'6',markerHeight:'6',orient:'auto'});
  mk.append(svg('path',{d:'M0,0L10,5L0,10z',fill:'#d0342c'}));defs.append(mk);
  const kids=[defs],R=11;
  for(let i=0;i<pts.length-1;i++){const [x1,y1]=pts[i],[x2,y2]=pts[i+1],dx=x2-x1,dy=y2-y1,len=Math.hypot(dx,dy);if(len<R*2+4)continue;const ux=dx/len,uy=dy/len;
    kids.push(svg('line',{x1:x1+ux*R,y1:y1+uy*R,x2:x2-ux*(R+2),y2:y2-uy*(R+2),stroke:'#d0342c','stroke-width':'2.5','stroke-opacity':'.85','marker-end':'url(#route-arrow)'}))}
  pts.forEach(([x,y],i)=>{const g=svg('g',{class:'route-step'});g.append(svg('circle',{cx:x,cy:y,r:R,fill:'#d0342c',stroke:'#fff','stroke-width':'2'}));
    const t=svg('text',{x,y:y+0.5,'text-anchor':'middle','dominant-baseline':'central','font-size':i>=99?'9':'11','font-weight':'700',fill:'#fff'});t.textContent=String(i+1);g.append(t);kids.push(g)});
  layer.replaceChildren(...kids);
}
function setRoute(ids,note){routeUndo.push(routeIds());if(routeUndo.length>200)routeUndo.shift();data.route=ids;routeNote=note||'';markDirty();renderRoute()}
function renderRoute(){
  if(!data)return;
  const ids=routeIds();
  $('#route-summary').textContent=ids.length?`ルート ${ids.length}か所（ピッキングリストの石狩倉庫の明細をこの順に並べます）`:(canEdit?'ルートは未入力です。編集モードの「ルート入力」で入力できます。':'ルートは未入力です。');
  $('#route-editor').hidden=!editing;
  document.body.classList.toggle('route-input',editing&&routeMode);
  const btn=$('#route-mode');btn.textContent=routeMode?'ルート入力を終える':'ルート入力を始める';btn.classList.toggle('primary',routeMode);
  $('#route-clear').disabled=!ids.length;
  $('#route-undo').disabled=!routeUndo.length;
  $('#route-msg').textContent=routeNote||(routeMode?'図のブロックを通る順にクリックしてください。クリックした順に①②③…と矢印でつながります。':'「ルート入力を始める」を押してから、図のブロックを通る順にクリックします。順番は下の一覧の↑↓で入れ替え、×で外せます。「1つ戻す」（Ctrl+Z）で直前の操作を取り消せます。');
  const list=$('#route-list');
  list.replaceChildren(...(editing?ids:[]).map((id,i)=>{
    const mv=(d)=>{const r=ids.slice();[r[i],r[i+d]]=[r[i+d],r[i]];setRoute(r)};
    return el('li',{},el('b',{text:`${i+1}.`}),el('span',{text:blockText(block(id))}),
      el('button',{type:'button',text:'↑',title:'前へ','aria-label':`${i+1}番目を前へ`,onclick:()=>mv(-1),...(i===0?{disabled:''}:{})}),
      el('button',{type:'button',text:'↓',title:'後ろへ','aria-label':`${i+1}番目を後ろへ`,onclick:()=>mv(1),...(i===ids.length-1?{disabled:''}:{})}),
      el('button',{type:'button',text:'×',title:'ルートから外す','aria-label':`${i+1}番目をルートから外す`,onclick:()=>setRoute(ids.filter(x=>x!==id),`「${blockText(block(id))}」をルートから外しました。`)}));
  }));
  drawRoute();
}
function routeClick(cell){
  const id=cell.dataset.id,ids=routeIds(),at=ids.indexOf(id);
  if(at>=0){routeNote=`「${blockText(block(id))}」はすでにルートの${at+1}番目です。外すときは下の一覧の×を押してください。`;renderRoute();return}
  setRoute([...ids,id],`${ids.length+1}番目：「${blockText(block(id))}」`);
  const list=$('#route-list');list.scrollTop=list.scrollHeight;
}
$('#route-mode').onclick=()=>{routeMode=!routeMode;routeNote='';if(routeMode&&selected){selected=null;selectedCustomer=null;renderMap();renderEditor()}renderRoute()};
function undoRoute(){if(!routeUndo.length)return;data.route=routeUndo.pop();routeNote='1つ前に戻しました。';markDirty();renderRoute()}
$('#route-undo').onclick=undoRoute;
document.addEventListener('keydown',e=>{if(!editing||!routeMode||!(e.ctrlKey||e.metaKey)||e.shiftKey||e.key.toLowerCase()!=='z'||e.target.closest('input,textarea,select,[contenteditable]'))return;e.preventDefault();undoRoute()});
$('#route-clear').onclick=()=>{if(!confirm('ルートを全部消しますか？（保存するまで確定しません）'))return;setRoute([],'ルートを全部消しました。')};
// ---- 図と一覧の連動（「図と一覧を連動する」がオンのとき）：棚番号は図の段ラベル【N】から読む ----
const LABEL_RE=/^[【\[]\s*(\d+)\s*[】\]]$/;
let linkNote='';
function linkOn(){return $('#link-names').checked}
$('#link-names').addEventListener('change',()=>{linkNote='';renderItems();renderEditor()});
function isLabel(text){return LABEL_RE.test(String(text||'').trim())}
function shelfLabels(){return data.blocks.filter(b=>isLabel(b.text)).map(b=>({n:String(b.text).trim().match(LABEL_RE)[1],b}))}
// ブロックと同じ段（行が重なる）で、左側にあるいちばん近い【N】。なければ null（判定できない）
function inferShelf(b,labels=shelfLabels()){let best=null;for(const {n,b:l} of labels)if(l!==b&&l.r<b.r+b.rs&&b.r<l.r+l.rs&&l.c<b.c&&(!best||l.c>best.c))best={c:l.c,n};return best?best.n:null}
// 名称の棚番号：同じ名称のブロックすべてが同じ段なら その番号、1つもない・判定できない・段が分かれるなら理由つきで null
// 同じ名称のブロック。なければ名称を含むブロック（「キタジマDHC」のような相乗りの棚）
const looseKey=v=>nameKey(String(v??'').replace(/[（(][^（()）]*[）)]/g,''));
function blocksForName(name){const k=nameKey(name);if(!k)return [];const lk=looseKey(name);let exact=data.blocks.filter(b=>nameKey(b.text)===k);if(!exact.length&&lk)exact=data.blocks.filter(b=>!isLabel(b.text)&&looseKey(b.text)===lk);if(exact.length||k.length<2)return exact;return data.blocks.filter(b=>!isLabel(b.text)&&nameKey(b.text).includes(k))}
function shelfForName(name){const k=nameKey(name);if(!k)return {shelf:null,why:'名称なし'};const bs=blocksForName(name);if(!bs.length)return {shelf:null,why:'none'};const labels=shelfLabels(),vals=bs.map(b=>inferShelf(b,labels));if(vals.some(v=>v==null))return {shelf:null,why:'unknown'};const set=[...new Set(vals)];return set.length===1?{shelf:set[0],why:''}:{shelf:null,why:'split',vals:set}}
function blockName(b){return String(b.text||'').replace(/\s*\n\s*/g,'')}
// 移動・大きさ変更のあと：同じ名称の一覧の行の棚番号を図に合わせる
function syncShelfFromBlock(b){
  if(!linkOn()||isLabel(b.text))return;
  const rows=data.items.filter(it=>blocksForName(it.name).includes(b));if(!rows.length)return;
  const name=blockName(b),notes=[];let touched=false;
  for(const key of [...new Set(rows.map(it=>nameKey(it.name)))]){
    const group=rows.filter(it=>nameKey(it.name)===key),label=group[0].name,s=shelfForName(label);
    if(s.shelf==null){notes.push(s.why==='split'?`「${label}」は図で段が分かれている（${s.vals.map(v=>'【'+v+'】').join('・')}）ため、一覧の棚番号はそのままです。`:`「${label}」の段（【番号】）を図から判定できないため、一覧の棚番号はそのままです。`);continue}
    const changed=group.filter(it=>String(it.shelf).trim()!==s.shelf);if(!changed.length)continue;
    const before=[...new Set(changed.map(it=>it.shelf||'空欄'))].join('・');for(const it of changed)it.shelf=s.shelf;touched=true;
    notes.push(`「${label}」の棚番号を ${before} → ${s.shelf} に変えました（一覧${changed.length}行）。`);
  }
  linkNote=notes.join(' ');if(touched)renderItems();
}
function blockShelf(b){
  const inferred=inferShelf(b);
  if(inferred!=null)return inferred;
  if(!nameKey(b.text))return '';
  const vals=[...new Set(linkedItems(b).map(it=>String(it.shelf??'').trim()).filter(Boolean))];
  return vals.length===1?vals[0]:'';
}
function ensureCustomerItems(b){
  if(!linkOn()||!hasCustomers(b))return '';
  const shelf=blockShelf(b),added=[];
  for(const c of b.customers){
    if(!nameKey(c.name)||data.items.some(it=>nameKey(it.name)===nameKey(c.name)))continue;
    data.items.push({id:newId('s'),name:c.name,shelf:shelf||'',branch:'',all_branch:'',rack:'',note:''});
    added.push(c.name);
  }
  if(!added.length)return '';
  renderItems();
  const where=shelf?`（棚番号 ${shelf}）`:'（棚番号は図から判定できないため空欄）';
  return added.map(name=>`一覧に「${name}」の行を追加しました${where}。`).join(' ');
}
function syncCustomerShelf(b){
  if(!linkOn()||!hasCustomers(b))return '';
  const shelf=blockShelf(b);
  if(!shelf)return '';
  const keys=new Set(b.customers.map(c=>nameKey(c.name)).filter(Boolean)),groups=new Map();
  for(const it of data.items){
    const k=nameKey(it.name);
    if(!keys.has(k)||String(it.shelf).trim()===shelf)continue;
    if(!groups.has(k))groups.set(k,[]);
    groups.get(k).push(it);
  }
  if(!groups.size)return '';
  const notes=[];
  for(const group of groups.values()){
    const label=group[0].name,before=[...new Set(group.map(it=>it.shelf||'空欄'))].join('・');
    for(const it of group)it.shelf=shelf;
    notes.push(`「${label}」の棚番号を ${before} → ${shelf} に変えました（一覧${group.length}行）。`);
  }
  return notes.join(' ');
}
function afterPlace(b){
  const before=linkNote;
  syncShelfFromBlock(b);
  const extra=syncCustomerShelf(b);
  if(!extra)return;
  if(linkNote===before)linkNote=extra;
  else linkNote=linkNote?linkNote+' '+extra:extra;
  renderItems();
}
// ブロックを追加したら：同じ名称の行がなければ一覧に行を足す
function addItemForBlock(b){
  if(!linkOn()||isLabel(b.text)||!nameKey(b.text)||linkedItems(b).length)return;
  const s=shelfForName(b.text);
  data.items.push({id:newId('s'),name:blockName(b),shelf:s.shelf||'',branch:'',all_branch:'',rack:'',note:''});
  linkNote=`一覧に「${blockName(b)}」の行を追加しました${s.shelf?`（棚番号 ${s.shelf}）`:'（棚番号は図から判定できないため空欄）'}。`;
  renderItems();
}
// 一覧の行と図のずれ（編集モードの操作列に表示）
function itemMismatch(it){
  const k=nameKey(it.name);
  const hosts=k?data.blocks.filter(b=>hasCustomers(b)&&b.customers.some(c=>nameKey(c.name)===k)):[];
  if(hosts.length&&!blocksForName(it.name).length){
    const row=String(it.shelf).trim();
    for(const b of hosts){const shelf=blockShelf(b);if(shelf&&shelf!==row)return {text:`図では【${shelf}】`}}
    return null;
  }
  const s=shelfForName(it.name);
  if(s.why==='none')return {text:'図にありません',add:true};
  if(s.shelf!=null&&String(it.shelf).trim()!==s.shelf)return {text:`図では【${s.shelf}】`};
  if(s.why==='split'&&!s.vals.includes(String(it.shelf).trim()))return {text:`図では${s.vals.map(v=>'【'+v+'】').join('・')}`};
  return null;
}
// 一覧の行から図にブロックを作る（棚番号の【N】の右の空きへ）
function addBlockForItem(it){
  const lab=shelfLabels().find(x=>x.n===String(it.shelf).trim());
  const b={id:newId('b'),r:1,c:1,rs:2,cs:3,text:it.name,size:DEFAULT_TEXT_SIZE,bg:'#DCECDF',fg:'#173A30',border:'trbl',vertical:false,dir:'h'};
  if(lab){b.r=lab.b.r;b.rs=lab.b.rs;b.c=Math.min(lab.b.c+1,data.columns.length-b.cs+1)}
  const free=freeSpot(b);if(free){b.r=free[0];b.c=free[1]}
  data.blocks.push(b);selected=b.id;
  const s=shelfForName(b.text);
  linkNote=`図に「${it.name}」のブロックを追加しました${s.shelf?`（図では【${s.shelf}】）`:''}。位置はドラッグで直せます。`;
  markDirty();renderMap();renderEditor();renderItems();
  map.querySelector(`[data-id="${CSS.escape(b.id)}"]`)?.scrollIntoView({block:'nearest',inline:'nearest'});
}
// ---- 棚番号一覧 ----
const FIELDS=['name','shelf','branch','all_branch','rack','note'];
function renderItems(){
  $('#items-head-op').hidden=!editing;$('#item-add').hidden=!editing;
  const focus=document.activeElement&&tbody.contains(document.activeElement)?[document.activeElement.closest('tr')?.dataset.id,document.activeElement.dataset.field]:null;
  // 編集欄の幅は、その列でいちばん長い文字に合わせる（全角1文字=1em、半角は約0.6em）
  const ems=v=>[...String(v??'')].reduce((n,ch)=>n+(/[\x20-\x7e\uff61-\uff9f]/.test(ch)?0.6:1),0);
  const colEm=Object.fromEntries(FIELDS.map(f=>[f,Math.min(16,Math.max(3,...data.items.map(it=>ems(it[f])))+0.5)]));
  tbody.replaceChildren(...data.items.map(it=>{
    const tr=el('tr',{'data-id':it.id});
    for(const f of FIELDS){
      if(!editing){tr.append(el('td',{text:it[f]}));continue}
      const i=el('input',{type:'text',maxlength:'200','data-field':f,'aria-label':f});i.value=it[f];i.style.width=colEm[f]+'em';i.title=it[f];
      i.onchange=()=>{const old=it[f];it[f]=i.value.trim();if(f==='name'){if(!it.name){alert('名称は空にできません。行ごと消すときは「削除」を押してください。');it.name=old;i.value=old;return}if($('#link-names').checked&&nameKey(old))for(const b of data.blocks)if(nameKey(b.text)===nameKey(old))b.text=it.name;renderMap();renderEditor()}markDirty();if(f==='name'||f==='shelf')renderItems();else filter()};
      tr.append(el('td',{},i));
    }
    if(editing){const mm=linkOn()?itemMismatch(it):null;tr.append(el('td',{class:'op'},el('button',{type:'button',text:'削除',onclick:()=>{if(!confirm(`「${it.name}」の行を削除しますか？（保存するまで確定しません）`))return;data.items=data.items.filter(x=>x!==it);markDirty();renderItems();renderEditor()}}),...(mm?[el('span',{class:'mismatch',text:mm.text,title:'図のブロックと一覧が合っていません'}),...(mm.add?[el('button',{type:'button',text:'図に追加',onclick:()=>addBlockForItem(it)})]:[])]:[])))}
    return tr;
  }));
  if(focus)tbody.querySelector(`tr[data-id="${CSS.escape(focus[0]||'')}"] [data-field="${focus[1]}"]`)?.focus();
  filter();
}
function filter(){
  const term=searchKey(search.value);let shown=0;
  for(const tr of tbody.rows){
    const it=data.items.find(x=>x.id===tr.dataset.id);if(!it)continue;
    const rack=searchKey(it.shelf);
    tr.hidden=term!==''&&!(searchKey(it.name).includes(term)||rack===term||'【'+rack+'】'===term);
    if(!tr.hidden)shown++;
  }
  count.textContent=shown+'件';
}
search.addEventListener('input',filter);
$('#item-add').onclick=()=>{const it={id:newId('s'),name:'新しい名称',shelf:'',branch:'',all_branch:'',rack:'',note:''};data.items.push(it);search.value='';markDirty();renderItems();tbody.querySelector(`tr[data-id="${CSS.escape(it.id)}"] input`)?.select()};
// ---- 編集モード・保存・取消 ----
function setEditing(on){editing=on;document.body.classList.toggle('editing',on);editBtn.textContent=on?'編集モードを終える':'編集モード';if(!on){selected=null;selectedCustomer=null;routeMode=false;routeNote='';routeUndo=[]}renderMap();renderItems();renderEditor();renderRoute();paintBar();syncChrome()}
editBtn.onclick=()=>{if(editing&&dirty&&!confirm('保存していない変更があります。変更を捨てて編集モードを終えますか？'))return;if(editing&&dirty){data=clone(saved);dirty=false}setEditing(!editing)};
$('#edit-cancel').onclick=()=>{if(dirty&&!confirm('保存していない変更をすべて取り消して、保存済みの内容に戻しますか？'))return;data=clone(saved);dirty=false;selected=null;selectedCustomer=null;routeNote='';routeUndo=[];renderMap();renderItems();renderEditor();renderRoute();paintBar();syncChrome()};
$('#edit-save').onclick=async()=>{
  if(busy||!dirty)return;
  const hit=overlap();if(hit){selected=hit[1].id;renderMap();renderEditor();const m=`配置図の「${hit[0].text}」と「${hit[1].text}」が重なっています。位置か大きさを直してから保存してください。`;status.textContent=m;alert(m);return}
  busy=true;paintBar();status.textContent='保存しています…';
  const keyAtSave=warehouseKey;
  for(const b of data.blocks){const d=textDir(b);b.dir=d;b.vertical=d!=='h'}
  try{
    const res=await fetch(apiPath(),{method:'POST',headers:{'Content-Type':'application/json','X-Stock-Request':'1'},body:JSON.stringify({version,data})});
    const body=await res.json().catch(()=>({}));
    if(keyAtSave!==warehouseKey){busy=false;return}
    if(!res.ok)throw Error(body.error||'保存できませんでした。');
    apply(body);dirty=false;busy=false;routeNote='';routeUndo=[];renderMap();renderItems();renderEditor();renderRoute();paintBar();status.textContent=`保存しました（版${version}）。`;
  }catch(err){busy=false;paintBar();status.textContent=err.message;alert(err.message)}
};
window.addEventListener('beforeunload',e=>{if(dirty){e.preventDefault();e.returnValue=''}});
function apply(body){saved=body.data;if(!Array.isArray(saved.route))saved.route=[];data=clone(saved);version=body.version;canEdit=!!body.can_edit;editBtn.hidden=!canEdit;loadNote.textContent=body.version?`最終保存：${String(body.updated_at||'').replace('T',' ')}${body.updated_by?' '+body.updated_by:''}（版${body.version}）`:'';syncChrome(body)}
const ISHIKARI_KEY='ishikari-2f',WAREHOUSE2_KEY='warehouse2';
const CUSTOM_KEY=/^wh-[a-z0-9]{8}$/;
function initialWarehouse(){
  const url=new URL(location.href),q=url.searchParams.get('warehouse');
  if(q===WAREHOUSE2_KEY)return WAREHOUSE2_KEY;
  if(!q||q===ISHIKARI_KEY)return ISHIKARI_KEY;
  if(CUSTOM_KEY.test(q))return q;
  url.searchParams.delete('warehouse');history.replaceState(null,'',url);return ISHIKARI_KEY;
}
let warehouseKey=initialWarehouse();
let warehouses=[{key:ISHIKARI_KEY,name:'石狩倉庫2F'},{key:WAREHOUSE2_KEY,name:'倉庫2'}];
function apiPathFor(key){return key===ISHIKARI_KEY?'api/ishikari-2f':'api/ishikari-2f?warehouse='+encodeURIComponent(key)}
function apiPath(){return apiPathFor(warehouseKey)}
function warehouseLabel(){const row=warehouses.find(w=>w.key===warehouseKey);return row?row.name:(warehouseKey===ISHIKARI_KEY?'石狩倉庫2F':'')}
function renderWarehouseSelect(){
  const sel=$('#warehouse');if(!sel)return;
  sel.replaceChildren(...warehouses.map(w=>{const o=document.createElement('option');o.value=w.key;o.textContent=w.name;return o}));
  if(warehouses.some(w=>w.key===warehouseKey))sel.value=warehouseKey;
}
function rememberWarehouse(key,name){
  const row=warehouses.find(w=>w.key===key);
  if(row){if(name)row.name=name}
  else warehouses.push({key,name:name||key});
}
function syncChrome(body){
  if(body&&typeof body.name==='string'&&body.name&&warehouseKey!==ISHIKARI_KEY)rememberWarehouse(warehouseKey,body.name);
  const name=warehouseLabel();
  document.title=name+' 棚番号';
  const heading=$('#page-title');if(heading)heading.textContent=document.title;
  renderWarehouseSelect();
  const link=$('#xlsx-link');
  if(link){
    if(warehouseKey===ISHIKARI_KEY){link.setAttribute('href','ishikari-2f.xlsx');link.setAttribute('download','石狩倉庫2F_棚番号.xlsx')}
    else{link.setAttribute('href','ishikari-2f.xlsx?warehouse='+encodeURIComponent(warehouseKey));link.setAttribute('download',name+'_棚番号.xlsx')}
  }
  const routeBox=$('#route-box');if(routeBox)routeBox.hidden=warehouseKey!==ISHIKARI_KEY;
  const rename=$('#rename-box');
  if(rename){rename.hidden=!(editing&&warehouseKey!==ISHIKARI_KEY);const input=$('#warehouse-name');if(input&&document.activeElement!==input)input.value=name}
  const del=$('#warehouse-delete');
  if(del)del.hidden=!(editing&&warehouseKey!==ISHIKARI_KEY&&warehouseKey!==WAREHOUSE2_KEY);
  const add=$('#warehouse-add');if(add)add.hidden=!canEdit;
}
let loadSeq=0;
function loadWarehouse(){
  const seq=++loadSeq,key=warehouseKey;
  syncChrome();
  fetch(apiPath(),{headers:{'X-Stock-Request':'1'}}).then(async res=>{const body=await res.json().catch(()=>({}));if(seq!==loadSeq||key!==warehouseKey)return;if(!res.ok)throw Error(body.error||'棚番号を読み込めませんでした。');apply(body);renderMap();renderItems();renderRoute();paintBar()}).catch(err=>{if(seq===loadSeq)loadNote.textContent=err.message});
}
let listSeq=0;
function refreshWarehouseList(){
  const seq=++listSeq;
  return fetch('api/ishikari-2f/warehouses',{headers:{'X-Stock-Request':'1'}}).then(async res=>{
    const body=await res.json().catch(()=>null);
    if(seq!==listSeq||!res.ok||!Array.isArray(body))return;
    const next=[],seen=new Set();
    for(const w of body){
      if(!w||typeof w.key!=='string'||typeof w.name!=='string'||!w.key||seen.has(w.key))continue;
      seen.add(w.key);next.push({key:w.key,name:w.name});
    }
    if(!next.length)return;
    if(!seen.has(ISHIKARI_KEY))next.unshift({key:ISHIKARI_KEY,name:'石狩倉庫2F'});
    if(!seen.has(WAREHOUSE2_KEY)){
      const at=next.findIndex(w=>w.key!==ISHIKARI_KEY);
      next.splice(at<0?next.length:at,0,{key:WAREHOUSE2_KEY,name:'倉庫2'});
    }
    const added=warehouses.filter(w=>w.key!==ISHIKARI_KEY&&w.key!==WAREHOUSE2_KEY&&!next.some(n=>n.key===w.key));
    warehouses=next.concat(added);syncChrome();
  }).catch(()=>{});
}
function leaveEditing(){
  editing=false;document.body.classList.remove('editing');editBtn.textContent='編集モード';
  selected=null;selectedCustomer=null;routeMode=false;routeNote='';routeUndo=[];dirty=false;paintBar();
}
function switchWarehouse(next){
  if(next===warehouseKey||busy||!warehouses.some(w=>w.key===next))return;
  warehouseKey=next;
  const url=new URL(location.href);
  url.searchParams.set('warehouse',warehouseKey);
  history.replaceState(null,'',url);
  leaveEditing();loadWarehouse();
}
const warehouseSelect=$('#warehouse');
if(warehouseSelect)warehouseSelect.addEventListener('change',()=>{
  const next=warehouseSelect.value;
  if(next===warehouseKey)return;
  if(busy||!warehouses.some(w=>w.key===next)){warehouseSelect.value=warehouseKey;return}
  if(dirty&&!confirm('保存していない変更があります。倉庫を切り替えますか？')){warehouseSelect.value=warehouseKey;return}
  switchWarehouse(next);
});
function fillCopySelect(){
  const sel=$('#warehouse-copy-from');if(!sel)return;
  const empty=document.createElement('option');empty.value='';empty.textContent='空（コピーしない）';
  sel.replaceChildren(empty,...warehouses.map(w=>{const o=document.createElement('option');o.value=w.key;o.textContent=w.name;return o}));
  sel.value='';
}
const addBtn=$('#warehouse-add'),createForm=$('#warehouse-create');
if(addBtn&&createForm){
  addBtn.addEventListener('click',()=>{
    if(!canEdit)return;
    fillCopySelect();
    const input=$('#warehouse-new-name');if(input)input.value='';
    createForm.hidden=false;if(input)input.focus();
  });
  const cancel=$('#warehouse-create-cancel');
  if(cancel)cancel.addEventListener('click',()=>{createForm.hidden=true});
  createForm.addEventListener('submit',async e=>{
    e.preventDefault();
    if(busy||!canEdit)return;
    const input=$('#warehouse-new-name');
    const name=(input&&input.value||'').trim();
    if(!name||name.length>40){alert(name?'倉庫の名前は40文字以内で入力してください。':'倉庫の名前を入力してください。');return}
    if(dirty&&!confirm('保存していない変更があります。倉庫を切り替えますか？'))return;
    const copyFrom=($('#warehouse-copy-from')&&$('#warehouse-copy-from').value)||'';
    busy=true;addBtn.disabled=true;
    try{
      const res=await fetch('api/ishikari-2f/warehouses',{method:'POST',headers:{'Content-Type':'application/json','X-Stock-Request':'1'},body:JSON.stringify({name,copy_from:copyFrom})});
      const body=await res.json().catch(()=>({}));
      if(!res.ok)throw Error(body.error||'倉庫を作成できませんでした。');
      const key=body.warehouse;
      if(!key)throw Error('倉庫を作成できませんでした。');
      rememberWarehouse(key,body.name||name);
      warehouseKey=key;
      const url=new URL(location.href);
      url.searchParams.set('warehouse',warehouseKey);
      history.replaceState(null,'',url);
      createForm.hidden=true;
      leaveEditing();
      apply(body);dirty=false;renderMap();renderItems();renderRoute();paintBar();
      setEditing(true);
      status.textContent='「'+warehouseLabel()+'」を作成しました。';
    }catch(err){alert(err.message)}
    finally{
      busy=false;addBtn.disabled=false;
      const note=status.textContent;
      paintBar();
      if(createForm.hidden)status.textContent=note;
    }
  });
}
const renameBtn=$('#warehouse-rename');
if(renameBtn)renameBtn.addEventListener('click',async()=>{
  if(warehouseKey===ISHIKARI_KEY||!editing)return;
  const input=$('#warehouse-name');
  const name=(input&&input.value||'').trim();
  if(!name||name.length>40){alert(name?'倉庫の名前は40文字以内で入力してください。':'倉庫の名前を入力してください。');return}
  renameBtn.disabled=true;
  try{
    const res=await fetch(apiPath(),{method:'POST',headers:{'Content-Type':'application/json','X-Stock-Request':'1'},body:JSON.stringify({action:'rename',name})});
    const body=await res.json().catch(()=>({}));
    if(!res.ok)throw Error(body.error||'名前を変更できませんでした。');
    rememberWarehouse(warehouseKey,body.name||name);syncChrome();
    status.textContent='倉庫の名前を「'+warehouseLabel()+'」に変更しました。';
  }catch(err){alert(err.message)}
  finally{renameBtn.disabled=false}
});
const deleteBtn=$('#warehouse-delete');
if(deleteBtn)deleteBtn.addEventListener('click',async()=>{
  if(busy||!editing||warehouseKey===ISHIKARI_KEY||warehouseKey===WAREHOUSE2_KEY)return;
  const name=warehouseLabel();
  if(!confirm('「'+name+'」を削除しますか？'))return;
  deleteBtn.disabled=true;listSeq++;
  try{
    const res=await fetch(apiPath(),{method:'POST',headers:{'Content-Type':'application/json','X-Stock-Request':'1'},body:JSON.stringify({action:'delete'})});
    const body=await res.json().catch(()=>({}));
    if(!res.ok)throw Error(body.error||'倉庫を削除できませんでした。');
    warehouses=warehouses.filter(w=>w.key!==warehouseKey);
    if(createForm)createForm.hidden=true;
    switchWarehouse(ISHIKARI_KEY);
  }catch(err){alert(err.message)}
  finally{deleteBtn.disabled=false}
});
function escHtml(s){return String(s??'').replace(/[&<>"']/g,ch=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]))}
function listDate(d){const p=n=>String(n).padStart(2,'0');return d.getFullYear()+'/'+p(d.getMonth()+1)+'/'+p(d.getDate())}
// A4縦・余白7mmの印刷可能領域は 196mm × 283mm。ヘッダー約9mmを除いた表エリアに、見出し行＋データ行を収める。
const LIST_FONT_PT=11,LIST_FONT_MIN_PT=6,LIST_ROW_MIN=3.5,LIST_ROW_MAX=14,LIST_ROW_STEP=0.5,LIST_LINE=1.15;
const LIST_SHEET_MM=283,LIST_HEAD_MM=9,LIST_TABLE_MM=LIST_SHEET_MM-LIST_HEAD_MM;
function normalizeRowMm(mm){
  const n=Number(mm);
  if(!Number.isFinite(n))return LIST_ROW_MAX;
  return Math.min(LIST_ROW_MAX,Math.max(LIST_ROW_MIN,Math.round(n*10)/10));
}
function listUsesTwoCols(rows){
  return Array.isArray(rows)&&rows.length>=2&&!rows.some(row=>row&&row.span);
}
function listPerCol(rows){
  const list=Array.isArray(rows)?rows:[];
  if(!listUsesTwoCols(list))return Math.max(list.length,1);
  return Math.ceil(list.length/2);
}
function fitListRowMm(rows){
  const perCol=Math.max(1,listPerCol(rows));
  return normalizeRowMm(LIST_TABLE_MM/(perCol+1));
}
function listCellPt(rowMm){
  const mm=normalizeRowMm(rowMm);
  const t=(mm-LIST_ROW_MIN)/(LIST_ROW_MAX-LIST_ROW_MIN);
  const raw=LIST_FONT_MIN_PT+(LIST_FONT_PT-LIST_FONT_MIN_PT)*t;
  return Math.round(Math.min(LIST_FONT_PT,Math.max(LIST_FONT_MIN_PT,raw))*10)/10;
}
function listPadY(rowMm){
  const mm=normalizeRowMm(rowMm);
  const lineMm=listCellPt(mm)*LIST_LINE*25.4/72;
  const borderMm=0.6*25.4/72*2;
  return Math.round(Math.max(0.15,(mm-lineMm-borderMm)/2)*100)/100;
}
function listPrintCss(rowMm){
  const mm=normalizeRowMm(rowMm),pt=listCellPt(mm),pad=listPadY(mm);
  return '@page{size:A4 portrait;margin:7mm}*{box-sizing:border-box}html,body{margin:0;padding:0;width:100%}html{-webkit-print-color-adjust:exact;print-color-adjust:exact}body{width:196mm;max-width:100%;color:#173028;font-family:"Meiryo",sans-serif}.sheet{height:283mm;overflow:hidden;display:flex;flex-direction:column}.list-head{display:flex;align-items:baseline;justify-content:space-between;gap:4mm;margin:0 0 2.5mm;flex:none}.list-head .title{font-size:13pt;font-weight:700;line-height:1.2}.list-head .date{font-size:9.5pt;line-height:1.2;white-space:nowrap}.cols{display:grid;grid-template-columns:1fr 1fr;gap:3.5mm;align-items:start;min-height:0;flex:1}table{width:100%;border-collapse:collapse;table-layout:fixed}col.name{width:64%}col.place{width:36%}col.only{width:100%}thead{display:table-header-group}tr,th,td{break-inside:avoid;page-break-inside:avoid;overflow-wrap:anywhere;word-break:break-all}th.col,td{border:0.6pt solid #3e5649;padding:'+pad+'mm 1.8mm;text-align:left;vertical-align:top;font-size:'+pt+'pt;line-height:1.15;height:'+mm+'mm}th.col{font-weight:700;background:#d7ebdf}td{font-weight:400}tbody tr:nth-child(even) td{background:#e5f3ea}';
}
function escMultiline(s){return escHtml(s).replace(/\n/g,'<br>')}
function plainEdit(node){
  if(!node)return '';
  let out='';
  const walk=n=>{
    for(const c of n.childNodes){
      if(c.nodeType===3)out+=c.nodeValue;
      else if(c.nodeName==='BR')out+='\n';
      else if(c.nodeType===1){
        if(out&&!out.endsWith('\n')&&/^(DIV|P)$/.test(c.nodeName))out+='\n';
        walk(c);
      }
    }
  };
  walk(node);
  return out.replace(/\u00a0/g,' ');
}
function previewModel(page,date){
  const built=warehouseCustomerRows(page.blocks);
  const columns=[{id:'name',text:'顧客名'},{id:'place',text:'在庫場所'}];
  const rows=built.empty
    ?[{span:true,cells:[built.emptyText]}]
    :built.rows.map(row=>({span:false,cells:[row.name,row.place]}));
  return {title:page.name+' 顧客一覧',date,columns,rows,rowMm:fitListRowMm(rows)};
}
function listStandardCols(columns){
  return columns.length===2&&columns[0].id==='name'&&columns[1].id==='place';
}
function listColgroupHtml(columns){
  return listStandardCols(columns)
    ?'<colgroup><col class="name"><col class="place"></colgroup>'
    :'<colgroup>'+columns.map(()=>'<col class="only">').join('')+'</colgroup>';
}
function listTableHtml(columns,rows){
  const n=columns.length;
  const heads=columns.map(c=>'<th class="col">'+escMultiline(c.text)+'</th>').join('');
  const body=rows.map(row=>{
    if(row.span)return '<tr><td colspan="'+n+'">'+escMultiline(row.cells[0]||'')+'</td></tr>';
    return '<tr>'+columns.map((c,i)=>'<td>'+escMultiline(row.cells[i]||'')+'</td>').join('')+'</tr>';
  }).join('');
  return '<table>'+listColgroupHtml(columns)+'<thead><tr>'+heads+'</tr></thead><tbody>'+body+'</tbody></table>';
}
function listSplitRows(rows){
  if(!listUsesTwoCols(rows))return [rows];
  const split=Math.ceil(rows.length/2);
  return [rows.slice(0,split),rows.slice(split)];
}
function customerListHtmlFromModel(model){
  const columns=model.columns.length?model.columns:[{id:'name',text:''}];
  const parts=listSplitRows(model.rows);
  const tables=parts.map(part=>listTableHtml(columns,part)).join('');
  const body=parts.length>1?'<div class="cols">'+tables+'</div>':tables;
  const rowMm=model.rowMm!=null?model.rowMm:fitListRowMm(model.rows);
  const sheet='<section class="sheet"><header class="list-head"><div class="title">'+escMultiline(model.title)+'</div><div class="date">'+escMultiline(model.date)+'</div></header>'+body+'</section>';
  return '<!doctype html><html lang="ja"><head><meta charset="utf-8"><title>顧客一覧</title><style>'+listPrintCss(rowMm)+'</style></head><body>'+sheet+'</body></html>';
}
function applyListRowHeight(mm){
  const v=normalizeRowMm(mm);
  const slider=$('#list-row-height');
  if(slider)slider.value=String(v);
  const label=$('#list-row-height-val');
  if(label)label.textContent=v.toFixed(1)+'mm';
  const page=$('#list-preview-page');
  if(!page)return v;
  const pt=listCellPt(v);
  page.dataset.rowMm=String(v);
  page.dataset.cellPt=String(pt);
  page.style.setProperty('--list-cell-pt',pt+'pt');
  page.style.setProperty('--list-row-h',v+'mm');
  page.style.setProperty('--list-pad-y',listPadY(v)+'mm');
  return v;
}
function stepListRow(delta){
  const slider=$('#list-row-height');
  applyListRowHeight((slider?Number(slider.value):LIST_ROW_MAX)+delta);
}
let listBase=null;
function previewColNodes(columns){
  return listStandardCols(columns)?[el('col',{class:'name'}),el('col',{class:'place'})]:columns.map(()=>el('col',{class:'only'}));
}
function previewTable(columns,rows,start){
  const n=columns.length;
  const headRow=el('tr',{class:'cols'});
  columns.forEach((col,i)=>{
    const th=el('th',{class:'col','data-col':col.id},el('div',{class:'edit',contenteditable:'true',spellcheck:'false',text:col.text}));
    if(n>1)th.append(el('button',{type:'button',class:'list-col-x','data-idx':String(i),'aria-label':'列を削除',text:'×'}));
    headRow.append(th);
  });
  const tbody=el('tbody');
  rows.forEach((row,i)=>{
    const tr=el('tr',{'data-row':String(start+i)});
    if(row.span)tr.dataset.span='1';
    const cells=row.span?[row.cells[0]]:(columns.map((col,ci)=>row.cells[ci]));
    cells.forEach(text=>{
      const td=el('td',row.span?{colspan:String(n)}:{});
      td.append(el('div',{class:'edit',contenteditable:'true',spellcheck:'false',text:text||''}));
      tr.append(td);
    });
    const last=tr.lastElementChild;
    if(last)last.append(el('button',{type:'button',class:'list-row-x','aria-label':'行を削除',text:'×'}));
    tbody.append(tr);
  });
  return el('table',{},el('colgroup',{},...previewColNodes(columns)),el('thead',{},headRow),tbody);
}
function renderPreview(model){
  const page=$('#list-preview-page');
  if(!page)return;
  const columns=model.columns;
  const parts=listSplitRows(model.rows);
  const tables=parts.map((part,i)=>previewTable(columns,part,i?parts[0].length:0));
  const body=parts.length>1?el('div',{class:'cols'},...tables):tables[0];
  page.replaceChildren(el('section',{class:'sheet'},
    el('header',{class:'list-head'},
      el('div',{class:'title edit',contenteditable:'true',spellcheck:'false',text:model.title}),
      el('div',{class:'date edit',contenteditable:'true',spellcheck:'false',text:model.date})),
    body));
  applyListRowHeight(model.rowMm!=null?model.rowMm:fitListRowMm(model.rows));
}
function previewTables(page){return [...page.querySelectorAll('table')]}
function readPreview(){
  const page=$('#list-preview-page');
  const tables=previewTables(page);
  const head=tables[0]||page;
  const columns=[...head.querySelectorAll('tr.cols th.col')].map(th=>({id:th.dataset.col,text:plainEdit(th.querySelector('.edit'))}));
  const rows=tables.flatMap(table=>[...table.querySelectorAll('tbody tr')].map(tr=>({span:tr.dataset.span==='1',cells:[...tr.querySelectorAll('td .edit')].map(plainEdit)})));
  const slider=$('#list-row-height');
  return {title:plainEdit(page.querySelector('.title')),date:plainEdit(page.querySelector('.date')),columns,rows,rowMm:slider?Number(slider.value):LIST_ROW_MAX};
}
function shrinkListPreviewToFit(){
  const page=$('#list-preview-page');
  if(!page)return;
  const sheet=page.querySelector('.sheet')||page;
  let mm=normalizeRowMm(page.dataset.rowMm);
  for(let i=0;i<80;i++){
    const measured=sheet.scrollHeight;
    const limit=sheet.clientHeight||page.clientHeight;
    if(!(measured>0&&limit>0))return;
    if(measured<=limit+1)return;
    if(mm<=LIST_ROW_MIN)return;
    mm=applyListRowHeight(mm-0.1);
  }
}
function showListPreview(page,date){
  listBase=previewModel(page,date);
  const box=$('#customer-list-preview');
  if(!box)return;
  box.hidden=false;
  renderPreview(clone(listBase));
  shrinkListPreviewToFit();
}
function closeListPreview(){
  const box=$('#customer-list-preview');
  if(box)box.hidden=true;
  const page=$('#list-preview-page');
  if(page)page.replaceChildren();
  listBase=null;
}
function resetListPreview(){if(listBase){renderPreview(clone(listBase));shrinkListPreviewToFit()}}
function deletePreviewColumn(index){
  const model=readPreview();
  if(model.columns.length<=1)return;
  const i=Number(index);
  if(!(i>=0&&i<model.columns.length))return;
  model.columns.splice(i,1);
  for(const row of model.rows)if(!row.span)row.cells.splice(i,1);
  renderPreview(model);
}
function deletePreviewRow(tr){
  if(!tr)return;
  const model=readPreview();
  const i=Number(tr.dataset.row);
  if(!(i>=0&&i<model.rows.length))return;
  model.rows.splice(i,1);
  renderPreview(model);
}
function printPreviewList(){
  const box=$('#customer-list-preview');
  if(!box||box.hidden||!listBase)return;
  try{openCustomerListPrint(customerListHtmlFromModel(readPreview()))}
  catch(err){alert('顧客一覧を印刷できませんでした。')}
}
async function fetchLayout(key){
  const res=await fetch(apiPathFor(key),{headers:{'X-Stock-Request':'1'}});
  const body=await res.json().catch(()=>({}));
  if(!res.ok)throw Error(body.error||'棚番号を読み込めませんでした。');
  const listed=warehouses.find(w=>w.key===key);
  const name=typeof body.name==='string'&&body.name?body.name:(listed&&listed.name?listed.name:(key===WAREHOUSE2_KEY?'倉庫2':'石狩倉庫2F'));
  return {name,blocks:body.data&&Array.isArray(body.data.blocks)?body.data.blocks:[]};
}
function openCustomerListPrint(html){
  let frame=$('#customer-list-frame');
  if(!frame){
    frame=el('iframe',{id:'customer-list-frame','aria-hidden':'true'});
    frame.style.cssText='position:fixed;left:0;top:0;width:196mm;height:283mm;border:0;transform:translate(-120%,-120%);pointer-events:none';
    document.body.append(frame);
  }
  const doc=frame.contentDocument,win=frame.contentWindow;
  doc.open();doc.write(html);doc.close();
  win.focus();
  setTimeout(()=>{try{win.print()}catch(err){alert('顧客一覧を印刷できませんでした。')}},50);
}
let printingList=false;
function currentListName(){
  const sel=$('#warehouse');
  const opt=sel&&sel.selectedIndex>=0?sel.options[sel.selectedIndex]:null;
  if(opt&&opt.value===warehouseKey){
    const label=String(opt.textContent||'').trim();
    if(label)return label;
  }
  return warehouseLabel()||(warehouseKey===WAREHOUSE2_KEY?'倉庫2':'石狩倉庫2F');
}
async function printCustomerLists(){
  if(printingList)return;
  printingList=true;
  const btn=$('#customer-list-print');
  if(btn)btn.disabled=true;
  try{
    const here=warehouseKey;
    const hereBlocks=data?(Array.isArray(data.blocks)?clone(data.blocks):[]):null;
    const page=hereBlocks?{name:currentListName(),blocks:hereBlocks}:await fetchLayout(here);
    showListPreview(page,listDate(new Date()));
  }catch(err){alert(err&&err.message||'顧客一覧を印刷できませんでした。')}
  finally{printingList=false;if(btn)btn.disabled=false}
}
const customerListBtn=$('#customer-list-print');
if(customerListBtn)customerListBtn.addEventListener('click',()=>{printCustomerLists()});
const listPreview=$('#customer-list-preview');
if(listPreview){
  listPreview.addEventListener('click',e=>{
    const btn=e.target.closest('button');
    if(btn&&listPreview.contains(btn)){
      if(btn.id==='list-preview-close'){closeListPreview();return}
      if(btn.id==='list-preview-reset'){resetListPreview();return}
      if(btn.id==='list-preview-print'){printPreviewList();return}
      if(btn.id==='list-row-dec'){stepListRow(-LIST_ROW_STEP);return}
      if(btn.id==='list-row-inc'){stepListRow(LIST_ROW_STEP);return}
      if(btn.classList.contains('list-col-x')){deletePreviewColumn(btn.dataset.idx);return}
      if(btn.classList.contains('list-row-x')){deletePreviewRow(btn.closest('tr'));return}
    }
    const cell=e.target.closest&&e.target.closest('td,th');
    if(!cell||!listPreview.contains(cell)||(e.target.closest&&e.target.closest('button')))return;
    const edit=cell.querySelector('.edit');
    if(edit&&e.target!==edit&&!edit.contains(e.target))edit.focus();
  });
  listPreview.addEventListener('keydown',e=>{if(e.key==='Escape'){e.preventDefault();closeListPreview()}});
}
const listRowSlider=$('#list-row-height');
if(listRowSlider)listRowSlider.addEventListener('input',()=>applyListRowHeight(listRowSlider.value));
function boot(){
  if(CUSTOM_KEY.test(warehouseKey)){
    refreshWarehouseList().then(()=>{
      if(!warehouses.some(w=>w.key===warehouseKey)){
        const url=new URL(location.href);
        url.searchParams.delete('warehouse');history.replaceState(null,'',url);
        warehouseKey=ISHIKARI_KEY;
      }
      loadWarehouse();
    });
    return;
  }
  loadWarehouse();
  refreshWarehouseList();
}
boot();
})();
