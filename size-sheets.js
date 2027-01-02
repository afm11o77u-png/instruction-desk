// サイズ表作成（主管理者・現場２・現場３専用）：Excel風のセル入力・一括コピペ・DB保存・Excel出力・現場セット用印刷
(function(){
const DEFAULT_ROWS=100;
const MAX_ROWS=500;
const MAX_PRODUCTS=30;
const MAX_HISTORY=50;
const PRINT_PAD_KEY='ss_print_row_pad';
const PRINT_PAD_DEFAULT=4;
const PRINT_PAD_MIN=0;
const PRINT_PAD_MAX=16;

function ssLoadPrintPad(){
  try{
    const v=Number(localStorage.getItem(PRINT_PAD_KEY));
    if(Number.isInteger(v)&&v>=PRINT_PAD_MIN&&v<=PRINT_PAD_MAX)return v;
  }catch(_){}
  return PRINT_PAD_DEFAULT;
}
let ssPrintPad=ssLoadPrintPad();
function ssSetPrintPad(val){
  const next=Math.max(PRINT_PAD_MIN,Math.min(PRINT_PAD_MAX,Math.round(Number(val))));
  ssPrintPad=Number.isFinite(next)?next:PRINT_PAD_DEFAULT;
  try{localStorage.setItem(PRINT_PAD_KEY,String(ssPrintPad))}catch(_){}
  const lbl=document.getElementById('sspadval');
  if(lbl)lbl.textContent=`${ssPrintPad}px`;
  const down=document.getElementById('sspaddown');
  const up=document.getElementById('sspadup');
  if(down)down.disabled=ssPrintPad<=PRINT_PAD_MIN;
  if(up)up.disabled=ssPrintPad>=PRINT_PAD_MAX;
}

let ssState={
  id:null,
  title:'',
  customer:'',
  site:'',
  products:['商品1','商品2','商品3'],
  rows:[],
  savedList:[],
  dirty:false,
  updatedAt:'',
  updatedBy:''
};

let ssUndoStack=[];
let ssRedoStack=[];
let ssActiveEditKey=null;
let ssKeyBound=false;
let ssSel=null; // { r1, r2, c1, c2 }
let ssAnchor=null; // { r, c }
let ssDrag=null; // { startR, startC, active }
let ssLastRow=null; // 最後に触った行。行挿入の対象に使う
let ssSort=null; // {key, dir:'asc'|'desc'} 表示だけ。保存しない
let ssActiveTab='size'; // 'size' | 'label'
let ssRowMenuRow=null;
let ssPrintSorted=false;
let ssPrintPreviewOpen=false;
let ssLblState={
  customer:'',
  format:'',
  sizeMode:'小',
  group:'',
  numberSource:'employeeCode', // 'employeeCode' | 'managementNo' | 'none'
  nameSource:'name',           // 'name' | 'combined'
  copiesMode:'selectedProds',  // 'selectedProds' | 'fixed'
  fixedCopies:1,
  selectedProds:null,          // Set of prod indices
  selectedRows:new Set(),      // 選択中の行インデックス
  copiedRows:new Set(),        // コピー済みの行インデックス
  lastCheckedRow:null,
  rows:[]
};
const SS_LABEL_HEADERS=['顧客','形式','大/小','部署','区分','役職','ふりがな','氏名','番号','部数'];

function ssCloneSnap(){
  return {
    title:ssState.title||'',
    customer:ssState.customer||'',
    site:ssState.site||'',
    products:ssState.products.slice(),
    rows:ssState.rows.map(r=>({
      rowId:r.rowId||'',
      customer:r.customer||'',
      department:r.department||'',
      managementNo:r.managementNo||'',
      name:r.name||'',
      items:Array.isArray(r.items)?r.items.slice():[],
      qtys:Array.isArray(r.qtys)?r.qtys.slice():[],
      employeeCode:r.employeeCode||'',
      note:r.note||'',
      strike:!!r.strike
    })),
    sort:ssSort?{key:ssSort.key,dir:ssSort.dir}:null
  };
}

function ssSyncHistoryButtons(){
  const u=document.getElementById('ssundo');
  const r=document.getElementById('ssredo');
  if(u)u.disabled=!ssUndoStack.length;
  if(r)r.disabled=!ssRedoStack.length;
}

function ssClearHistory(){
  ssUndoStack=[];
  ssRedoStack=[];
  ssActiveEditKey=null;
  ssSel=null;
  ssAnchor=null;
  ssLastRow=null;
  ssSort=null;
  ssLblState.selectedProds=null;
  if(ssActiveTab==='label'){
    ssRenderLabelProdChecks();
    ssBuildLabelRows();
    ssRenderLabelTable();
  }
  ssSyncHistoryButtons();
}

function ssPushUndo(){
  ssUndoStack.push(ssCloneSnap());
  if(ssUndoStack.length>MAX_HISTORY)ssUndoStack.shift();
  ssRedoStack=[];
  ssSyncHistoryButtons();
}

function ssRestoreFocus(prev){
  if(!prev)return;
  if(prev.kind==='title'){
    const el=document.getElementById('sstitle');
    if(el)el.focus();
  }else if(prev.kind==='prod'){
    const el=document.querySelector(`#sstable input.ss-pname[data-prod-idx="${prev.idx}"]`);
    if(el)el.focus();
  }else if(prev.kind==='cell'){
    const el=document.querySelector(`#sstable input.ss-in[data-r="${prev.r}"][data-c="${prev.c}"]`);
    if(el)el.focus();
  }
}

function ssGetFocusInfo(){
  const a=document.activeElement;
  if(!a)return null;
  if(a.id==='sstitle')return {kind:'title'};
  if(a.id==='sscustomer')return {kind:'customer'};
  if(a.id==='sssite')return {kind:'site'};
  if(a.classList&&a.classList.contains('ss-pname'))return {kind:'prod',idx:Number(a.dataset.prodIdx)};
  if(a.classList&&a.classList.contains('ss-in'))return {kind:'cell',r:Number(a.dataset.r),c:Number(a.dataset.c)};
  return null;
}

function ssApplySnap(snap){
  const prevFocus=ssGetFocusInfo();
  ssState.title=snap.title||'';
  ssState.customer=snap.customer||'';
  ssState.site=snap.site||'';
  ssState.products=snap.products.slice();
  ssState.rows=snap.rows.map(r=>({
    rowId:r.rowId||'',
    customer:r.customer||'',
    department:r.department||'',
    managementNo:r.managementNo||'',
    name:r.name||'',
    items:Array.isArray(r.items)?r.items.slice():[],
    qtys:Array.isArray(r.qtys)?r.qtys.slice():[],
    employeeCode:r.employeeCode||'',
    note:r.note||'',
    strike:!!r.strike
  }));
  ssState.dirty=true;
  ssActiveEditKey=null;
  ssSort=snap.sort?{key:snap.sort.key,dir:snap.sort.dir}:null;
  ssSyncControls();
  ssRenderTable();
  ssUpdateStatus();
  ssRestoreFocus(prevFocus);
}

function ssUndo(){
  if(!ssUndoStack.length)return;
  ssRedoStack.push(ssCloneSnap());
  if(ssRedoStack.length>MAX_HISTORY)ssRedoStack.shift();
  const snap=ssUndoStack.pop();
  ssApplySnap(snap);
  ssSyncHistoryButtons();
}

function ssRedo(){
  if(!ssRedoStack.length)return;
  ssUndoStack.push(ssCloneSnap());
  if(ssUndoStack.length>MAX_HISTORY)ssUndoStack.shift();
  const snap=ssRedoStack.pop();
  ssApplySnap(snap);
  ssSyncHistoryButtons();
}

const ssEsc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const ssNormSpace=s=>String(s??'').replace(/[\u3000\u00a0]/g,' ');
const ssCombine=(m,n)=>{m=ssNormSpace(m||'').trim();n=ssNormSpace(n||'').trim();return m&&n?`${m} ${n}`:(m||n)};
function ssNormalizeEl(el){
  if(!el||typeof el.value!=='string')return;
  const norm=ssNormSpace(el.value);
  if(norm===el.value)return;
  const s=el.selectionStart,e=el.selectionEnd;
  el.value=norm;
  if(s!=null&&e!=null){try{el.setSelectionRange(s,e)}catch(_){}}
}
const ssEmptyRow=pCount=>({rowId:'',customer:'',department:'',managementNo:'',name:'',items:Array(pCount).fill(''),qtys:Array(pCount).fill(''),employeeCode:'',note:'',strike:false});
const ssIsFilled=r=>!!(r.customer||r.department||r.managementNo||r.name||r.employeeCode||r.note||(r.items||[]).some(Boolean)||(r.qtys||[]).some(Boolean));
function ssRowHasStrike(row){
  return !!(row&&row.strike);
}
function ssLeaveClass(row){
  return ssRowHasStrike(row)?'ss-leave':'';
}
function ssRowsThroughLastFilled(){
  let last=-1;
  for(let i=0;i<ssState.rows.length;i++){
    if(ssIsFilled(ssState.rows[i]))last=i;
  }
  return last>=0?ssState.rows.slice(0,last+1):[];
}

function ssEnsureRows(minCount){
  const target=Math.min(MAX_ROWS,Math.max(minCount,ssState.rows.length));
  const pCount=ssState.products.length;
  for(const r of ssState.rows){
    if(!Array.isArray(r.items))r.items=[];
    while(r.items.length<pCount)r.items.push('');
    if(r.items.length>pCount)r.items.length=pCount;
    if(!Array.isArray(r.qtys))r.qtys=[];
    while(r.qtys.length<pCount)r.qtys.push('');
    if(r.qtys.length>pCount)r.qtys.length=pCount;
    r.strike=!!r.strike;
  }
  while(ssState.rows.length<target)ssState.rows.push(ssEmptyRow(pCount));
}

function ssMount(){
  if(document.getElementById('sizesheetdesk'))return;
  const base=document.getElementById('nameinfodesk');
  if(!base)return;
  const sec=document.createElement('section');
  sec.id='sizesheetdesk';
  sec.hidden=true;
  sec.innerHTML=`
    <div id="ssbar">
      <label class="ssfield">保存済み
        <select id="sslist" aria-label="保存済みサイズ表"></select>
      </label>
      <label class="ssfield">シート名
        <input id="sstitle" type="text" maxlength="120" placeholder="例：〇〇様 初回サイズ表">
      </label>
      <label class="ssfield">顧客
        <input id="sscustomer" type="text" maxlength="100" placeholder="顧客名">
      </label>
      <label class="ssfield">拠点
        <input id="sssite" type="text" maxlength="100" placeholder="拠点名">
      </label>
      <button type="button" class="primary" id="sssave">保存</button>
      <button type="button" id="ssbarcode" hidden>まとめて発行</button>
      <button type="button" id="ssnew">新規</button>
      <button type="button" id="ssdel" hidden>削除</button>
      <span class="sssep"></span>
      <button type="button" id="ssundo" disabled title="元に戻す (Ctrl+Z)">↶ 戻す</button>
      <button type="button" id="ssredo" disabled title="やり直す (Ctrl+Y / Ctrl+Shift+Z)">↷ 進む</button>
      <span class="sssep"></span>
      <button type="button" id="ssprefix" title="範囲選択したセルの先頭に同じ文字を一括追加します">先頭に文字追加</button>
      <button type="button" id="ssreplace" title="範囲選択したセル内の文字を一括置換します (Ctrl+H)">文字を置換</button>
      <button type="button" id="sscopy">表をコピー</button>
      <span class="sssep"></span>
      <button type="button" id="ssxlsx">Excel出力</button>
      <button type="button" id="ssimport" class="ss-quiet" title="Excelファイルから新しいサイズ表を作ります">Excelから取り込む</button>
      <input id="ssimportfile" type="file" accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" hidden>
      <span class="ss-pad-ctrl" title="現場セット用印刷の行の上下余白を1px単位で調整します（数値クリックで標準4pxに戻る）">
        印刷行高
        <button type="button" id="sspaddown" aria-label="印刷行高を狭くする">－</button>
        <span id="sspadval">${ssPrintPad}px</span>
        <button type="button" id="sspadup" aria-label="印刷行高を広くする">＋</button>
      </span>
      <button type="button" class="primary" id="ssprint">現場セット用印刷</button>
      <button type="button" class="primary" id="ssaddress">宛名書き印刷（入替分）</button>
    </div>
    <div id="sstabs" role="tablist">
      <button type="button" class="ss-tab active" data-sstab="size" role="tab" aria-selected="true">サイズ表</button>
      <button type="button" class="ss-tab" data-sstab="label" role="tab" aria-selected="false">統合ネームラベル発行表</button>
    </div>
    <p id="ssstatus">セルに直接入力、または Excel から複数セルをコピーして貼り付け（Ctrl+V）できます。</p>
    <div id="sslastsavedbar">
      <span id="sslastsaved"></span>
      <button type="button" id="sslogs">変更ログ</button>
    </div>
    <div class="sswrap" id="sssizewrap"><table id="sstable"></table></div>
    <div id="sssortedview" hidden>
      <div class="sswrap"><table id="sssortedtable"></table></div>
    </div>
    <div id="sslabelview" hidden>
      <div class="ss-lbl-bar">
        <label title="統合ネームラベル側の『顧客』欄として出力されます">形式名（ラベル顧客） <input type="text" id="ssl-bulk-fmt" placeholder="統合ネームラベルの顧客名" style="width:165px"></label>
        <label>大/小
          <select id="ssl-bulk-size"><option value="小">小</option><option value="大">大</option></select>
        </label>
        <label>区分 <input type="text" id="ssl-bulk-group" placeholder="例：日中 / 白" style="width:86px"></label>
        <label>氏名欄
          <select id="ssl-name-src"><option value="name">氏名のみ</option><option value="combined">管理番号＋氏名</option></select>
        </label>
        <label>番号欄
          <select id="ssl-num-src"><option value="employeeCode">社員番号</option><option value="managementNo">管理番号</option><option value="none">空欄</option></select>
        </label>
        <label>部数
          <select id="ssl-cp-mode"><option value="selectedProds">対象商品の枚数合計</option><option value="fixed">固定部数</option></select>
        </label>
        <input type="number" id="ssl-cp-fixed" min="1" max="30" value="1" style="width:52px" hidden aria-label="固定部数">
        <span class="ss-lbl-prods" id="ssl-prod-checks"></span>
        <span class="ss-lbl-range" title="開始行〜終了行を指定してまとめて選択できます（行チェックはShift+クリックでも範囲選択可）">
          範囲選択
          <input type="number" id="ssl-range-from" min="1" value="1" aria-label="開始行">〜<input type="number" id="ssl-range-to" min="1" value="20" aria-label="終了行">
          <button type="button" id="ssl-range-apply">選択</button>
          <button type="button" id="ssl-range-next" title="次の区間へ進めて選択します">次の区間</button>
          <button type="button" id="ssl-sel-all">全選択</button>
          <button type="button" id="ssl-sel-clear">解除</button>
        </span>
        <div class="ss-lbl-actions">
          <button type="button" id="ssl-rebuild" title="サイズ表の最新内容から発行表を作り直します">サイズ表から反映</button>
          <button type="button" id="ssl-csv">CSV出力</button>
          <button type="button" class="primary" id="ssl-copy">統合ネームラベル用にコピー</button>
        </div>
      </div>
      <div class="sswrap"><table id="sslabeltable"></table></div>
    </div>
  `;
  base.after(sec);

  if(!document.getElementById('ssprintarea')){
    const pr=document.createElement('div');
    pr.id='ssprintarea';
    document.body.append(pr);
  }

  if(!document.getElementById('ssprintpreviewbar')){
    const bar=document.createElement('div');
    bar.id='ssprintpreviewbar';
    bar.hidden=true;
    bar.innerHTML=`
      <p>現場セット用印刷</p>
      <button type="button" id="ssprintmodeasis" data-ss-print-mode="asis" aria-pressed="true">そのまま</button>
      <button type="button" id="ssprintmodesorted" data-ss-print-mode="sorted" aria-pressed="false">サイズ順</button>
      <button type="button" id="ss-sort-copy" hidden>サイズ順で表をコピー</button>
      <button type="button" id="ss-sort-xlsx" hidden>サイズ順でExcel出力</button>
      <button type="button" class="primary" id="ssprintpreviewdo">印刷</button>
      <button type="button" id="ssprintpreviewclose">閉じる</button>
    `;
    document.body.append(bar);
  }

  if(!document.getElementById('ssrowmenu')){
    const menu=document.createElement('div');
    menu.id='ssrowmenu';
    menu.hidden=true;
    menu.setAttribute('role','menu');
    menu.innerHTML=`
      <button type="button" role="menuitem" data-ss-row-act="insert-above">上に行を挿入</button>
      <button type="button" role="menuitem" data-ss-row-act="insert-below">下に行を挿入</button>
      <button type="button" role="menuitem" data-ss-row-act="strike">横線を引く</button>
    `;
    document.body.append(menu);
  }

  if(!document.getElementById('sslogdialog')){
    const dlg=document.createElement('dialog');
    dlg.id='sslogdialog';
    dlg.innerHTML=`
      <div class="dialoghead">
        <h2>変更ログ</h2>
        <button type="button" class="quiet" id="sslogclose">閉じる ×</button>
      </div>
      <div class="ss-log-toolbar">
        <label><input type="radio" name="sslogscope" value="sheet" checked> このサイズ表</label>
        <label><input type="radio" name="sslogscope" value="all"> 全サイズ表</label>
      </div>
      <div id="ssloglist"></div>
    `;
    document.body.append(dlg);
  }

  $('#sslist').onchange=ssSelectSaved;
  $('#sstitle').oninput=e=>{
    if(!e.isComposing)ssNormalizeEl(e.target);
    if(ssActiveEditKey!=='title'){ssPushUndo();ssActiveEditKey='title';}
    ssState.title=ssNormSpace($('#sstitle').value);ssState.dirty=true;
  };
  $('#sstitle').addEventListener('compositionend',e=>{
    ssNormalizeEl(e.target);
    ssState.title=ssNormSpace(e.target.value);ssState.dirty=true;
  });
  $('#sstitle').addEventListener('focusout',()=>{if(ssActiveEditKey==='title')ssActiveEditKey=null;});
  const bindHead=(id,key,limit)=>{
    const el=$(id);
    if(!el)return;
    el.oninput=e=>{
      if(!e.isComposing)ssNormalizeEl(e.target);
      if(ssActiveEditKey!==key){ssPushUndo();ssActiveEditKey=key;}
      ssState[key]=ssNormSpace(el.value).slice(0,limit);ssState.dirty=true;
    };
    el.addEventListener('compositionend',e=>{
      ssNormalizeEl(e.target);
      ssState[key]=ssNormSpace(e.target.value).slice(0,limit);ssState.dirty=true;
    });
    el.addEventListener('focusout',()=>{if(ssActiveEditKey===key)ssActiveEditKey=null;});
  };
  bindHead('#sscustomer','customer',100);
  bindHead('#sssite','site',100);
  $('#sssave').onclick=ssSave;
  const barcodeBtn=$('#ssbarcode');
  if(barcodeBtn)barcodeBtn.onclick=ssOpenBarcodeIssue;
  $('#ssnew').onclick=ssNewSheet;
  $('#ssdel').onclick=ssDelete;
  $('#sslogs').onclick=ssOpenLogs;
  $('#sslogclose').onclick=()=>{const dlg=document.getElementById('sslogdialog');if(dlg&&dlg.open)dlg.close()};
  document.querySelectorAll('input[name="sslogscope"]').forEach(el=>{
    el.onchange=()=>ssLoadLogs();
  });
  $('#ssundo').onclick=ssUndo;
  $('#ssredo').onclick=ssRedo;
  $('#ssprefix').onclick=ssPrependTextToSelection;
  $('#ssreplace').onclick=ssReplaceTextInSelection;
  $('#sscopy').onclick=ssCopyAll;
  $('#ssxlsx').onclick=ssExportXlsx;
  $('#ssimport').onclick=()=>{const inp=$('#ssimportfile');if(inp){inp.value='';inp.click()}};
  $('#ssimportfile').onchange=ssOnImportFile;
  $('#sspaddown').onclick=()=>ssSetPrintPad(ssPrintPad-1);
  $('#sspadup').onclick=()=>ssSetPrintPad(ssPrintPad+1);
  $('#sspadval').onclick=()=>ssSetPrintPad(PRINT_PAD_DEFAULT);
  ssSetPrintPad(ssPrintPad);
  $('#ssprint').onclick=ssOpenPrintPreview;
  $('#ssaddress').onclick=ssPrintAddressLabels;
  $('#ssprintpreviewdo').onclick=ssPrintFromPreview;
  $('#ssprintpreviewclose').onclick=ssClosePrintPreview;
  $('#ssprintmodeasis').onclick=()=>ssSetPrintPreviewMode(false);
  $('#ssprintmodesorted').onclick=()=>ssSetPrintPreviewMode(true);
  $('#ss-sort-xlsx').onclick=()=>ssExportXlsx({sorted:true});
  $('#ss-sort-copy').onclick=()=>ssCopyAll({sorted:true});
  document.getElementById('ssrowmenu').addEventListener('click',ssOnRowMenuClick);

  sec.querySelectorAll('.ss-tab').forEach(btn=>{
    btn.onclick=()=>ssSwitchTab(btn.dataset.sstab);
  });
  $('#ssl-rebuild').onclick=()=>{ssBuildLabelRows();ssRenderLabelTable();toast('サイズ表から統合ネームラベル発行表を更新しました。')};
  $('#ssl-copy').onclick=ssCopyLabelTable;
  $('#ssl-csv').onclick=ssExportLabelCsv;
  $('#ssl-range-apply').onclick=()=>ssSelectLabelRange(false);
  $('#ssl-range-next').onclick=()=>ssSelectLabelRange(true);
  $('#ssl-sel-all').onclick=()=>{
    ssLblState.selectedRows=new Set(ssLblState.rows.map((_,i)=>i));
    ssSyncLabelSelectionUi();
  };
  $('#ssl-sel-clear').onclick=()=>{
    ssLblState.selectedRows.clear();
    ssLblState.lastCheckedRow=null;
    ssSyncLabelSelectionUi();
  };
  $('#ssl-cp-mode').onchange=e=>{
    ssLblState.copiesMode=e.target.value;
    $('#ssl-cp-fixed').hidden=ssLblState.copiesMode!=='fixed';
    $('#ssl-prod-checks').hidden=ssLblState.copiesMode==='fixed';
    ssBuildLabelRows();ssRenderLabelTable();
  };
  $('#ssl-cp-fixed').oninput=e=>{
    ssLblState.fixedCopies=Math.max(1,Math.min(30,Math.round(Number(e.target.value)||1)));
    ssBuildLabelRows();ssRenderLabelTable();
  };
  $('#ssl-name-src').onchange=e=>{ssLblState.nameSource=e.target.value;ssBuildLabelRows();ssRenderLabelTable()};
  $('#ssl-num-src').onchange=e=>{ssLblState.numberSource=e.target.value;ssBuildLabelRows();ssRenderLabelTable()};
  $('#ssl-bulk-fmt').oninput=e=>{ssLblState.format=ssNormSpace(e.target.value).trim();ssApplyBulkToLabelRows('format',ssLblState.format,false)};
  $('#ssl-bulk-size').onchange=e=>{ssLblState.sizeMode=e.target.value;ssApplyBulkToLabelRows('sizeMode',ssLblState.sizeMode,false)};
  $('#ssl-bulk-group').oninput=e=>{ssLblState.group=ssNormSpace(e.target.value).trim();ssApplyBulkToLabelRows('group',ssLblState.group,false)};
  $('#sslabeltable').addEventListener('input',ssOnLabelInput);
  $('#sslabeltable').addEventListener('change',ssOnLabelInput);
  $('#sslabeltable').addEventListener('click',ssOnLabelClick);

  const tbl=$('#sstable');
  tbl.addEventListener('input',ssOnInput);
  tbl.addEventListener('compositionend',ssOnInput);
  tbl.addEventListener('focusin',e=>{
    const t=e.target;
    if(t&&t.classList&&t.classList.contains('ss-in'))ssRememberRow(t.dataset.r);
  });
  tbl.addEventListener('focusout',()=>{ssActiveEditKey=null;});
  tbl.addEventListener('click',ssOnClick);
  tbl.addEventListener('mousedown',ssOnMouseDown);
  tbl.addEventListener('contextmenu',ssOnContextMenu);
  tbl.addEventListener('keydown',ssOnKeyDown);
  tbl.addEventListener('paste',ssOnPaste);
  const wrap=sec.querySelector('.sswrap');
  if(wrap){
    wrap.addEventListener('scroll',()=>{
      if(ssDrag&&ssDrag.clientX!=null)ssUpdateDragAt(ssDrag.clientX,ssDrag.clientY);
    });
  }

  if(!ssKeyBound){
    ssKeyBound=true;
    document.addEventListener('mousemove',ssOnMouseMove);
    document.addEventListener('mouseup',ssOnMouseUp);
    document.addEventListener('keydown',e=>{
      const desk=document.getElementById('sizesheetdesk');
      if(!desk||desk.hidden||e.isComposing)return;
      const ae=document.activeElement;
      const inTitleOrProd=ae&&(ae.id==='sstitle'||ae.id==='sscustomer'||ae.id==='sssite'||(ae.classList&&ae.classList.contains('ss-pname')));
      if(e.key==='Escape'){
        if(ssPrintPreviewOpen){
          e.preventDefault();
          ssClosePrintPreview();
          return;
        }
        if(ssRowMenuOpen()){
          e.preventDefault();
          ssHideRowMenu();
          return;
        }
        if(ssSel){
          e.preventDefault();
          ssClearSelection();
          return;
        }
      }
      if(ssSel&&!inTitleOrProd){
        if((e.ctrlKey||e.metaKey)&&!e.altKey&&String(e.key||'').toLowerCase()==='c'){
          e.preventDefault();
          ssCopySelection();
          return;
        }
        if(!e.ctrlKey&&!e.metaKey&&!e.altKey&&(e.key==='Delete'||e.key==='Backspace')){
          e.preventDefault();
          ssDeleteSelection();
          return;
        }
      }
      if(!(e.ctrlKey||e.metaKey)||e.altKey)return;
      const k=String(e.key||'').toLowerCase();
      if(k==='h'&&!e.shiftKey&&ssActiveTab==='size'&&!inTitleOrProd){
        e.preventDefault();
        ssReplaceTextInSelection();
      }else if(k==='z'){
        e.preventDefault();
        if(e.shiftKey)ssRedo();
        else ssUndo();
      }else if(k==='y'&&!e.shiftKey){
        e.preventDefault();
        ssRedo();
      }
    });
    document.addEventListener('paste',e=>{
      const desk=document.getElementById('sizesheetdesk');
      if(!desk||desk.hidden||!ssSel)return;
      const ae=document.activeElement;
      if(ae&&(ae.id==='sstitle'||ae.id==='sscustomer'||ae.id==='sssite'||(ae.classList&&ae.classList.contains('ss-pname'))))return;
      ssPasteToSelection(e);
    });
    document.addEventListener('mousedown',e=>{
      const menu=document.getElementById('ssrowmenu');
      if(!menu||menu.hidden)return;
      if(e.target&&e.target.closest&&e.target.closest('#ssrowmenu'))return;
      ssHideRowMenu();
    });
  }
}

function ssAllowed(){
  return currentUser && (currentUser.role==='owner' || currentUser.role==='floor2' || currentUser.role==='floor3');
}

function ssCanBarcodeIssue(){
  return currentUser && (currentUser.role==='owner' || currentUser.role==='sales' || !!currentUser.manage);
}

function ssOpenBarcodeIssue(){
  if(!ssCanBarcodeIssue())return;
  if(!ssState.id){toast('先にサイズ表を保存してください。');return}
  if(ssState.dirty){toast('保存してからまとめて発行してください。');return}
  if(typeof window.openSizeSheetBatchIssue==='function')window.openSizeSheetBatchIssue(ssState.id);
}

async function loadSizeSheets(){
  if(!ssAllowed()){
    const desk=document.getElementById('sizesheetdesk');
    if(desk)desk.hidden=true;
    return;
  }
  ssMount();
  $('#sizesheetdesk').hidden=false;
  if(!ssState.rows.length){
    ssState.rows=[];
    ssEnsureRows(DEFAULT_ROWS);
  }
  ssSyncControls();
  ssRenderTable();
  ssUpdateStatus();
  await ssRefreshList();
  ssSyncControls();
}
window.loadSizeSheets=loadSizeSheets;

async function ssRefreshList(){
  try{
    const r=await api('/api/size-sheets');
    ssState.savedList=r.sheets||[];
  }catch(e){
    toast(e.message);
    ssState.savedList=[];
  }
  const sel=$('#sslist');
  if(!sel)return;
  sel.innerHTML='<option value="">（新規シート）</option>'+ssState.savedList.map(s=>{
    const dt=(s.updatedAt||'').replace('T',' ').slice(0,16);
    const who=s.updatedBy?` / ${ssEsc(s.updatedBy)}`:'';
    return `<option value="${s.id}">${ssEsc(s.title)}（${s.rowCount}名 / ${ssEsc(dt)}${who}）</option>`;
  }).join('');
  sel.value=ssState.id?String(ssState.id):'';
  const current=ssState.savedList.find(s=>s.id===ssState.id);
  if(current){
    ssState.updatedAt=current.updatedAt||ssState.updatedAt||'';
    ssState.updatedBy=current.updatedBy||ssState.updatedBy||'';
  }
  ssRenderLastSaved();
}

function ssSyncControls(){
  $('#sstitle').value=ssState.title||'';
  if($('#sscustomer'))$('#sscustomer').value=ssState.customer||'';
  if($('#sssite'))$('#sssite').value=ssState.site||'';
  $('#sslist').value=ssState.id?String(ssState.id):'';
  $('#ssdel').hidden=!ssState.id;
  const barcodeBtn=$('#ssbarcode');
  if(barcodeBtn)barcodeBtn.hidden=!(ssCanBarcodeIssue()&&ssState.id);
  ssSyncHistoryButtons();
}

function ssUpdateStatus(){
  const filled=ssState.rows.filter(ssIsFilled).length;
  const st=$('#ssstatus');
  if(ssSel){
    const cols=ssCols();
    if(ssSel.c1>=0&&ssSel.c2<cols.length){
      const rCnt=ssSel.r2-ssSel.r1+1;
      const cCnt=ssSel.c2-ssSel.c1+1;
      const colText=cCnt===1?`「${cols[ssSel.c1].label}」列`:`${cCnt}列`;
      const allReadonly=cols.slice(ssSel.c1,ssSel.c2+1).every(c=>c.readonly);
      const act=allReadonly?'Ctrl+C コピー ／ Esc 解除':'Ctrl+C コピー ／ Ctrl+V 貼付・一括入力 ／ Delete 消去 ／ Esc 解除';
      st.textContent=`選択中：${colText}・${ssSel.r1+1}〜${ssSel.r2+1}行（${rCnt}行×${cCnt}列）　—　${act}`;
    }else{
      ssSel=null;
    }
  }
  if(!ssSel){
    st.textContent=`入力済み ${filled}名 ／ 表示 ${ssState.rows.length}行 ／ 商品列 ${ssState.products.length}列　（ドラッグ・Shift+クリック・見出しクリックで並べ替え・▼で列選択 ／ Ctrl+Z 戻す）`;
  }
  ssRenderLastSaved();
}

function ssFormatWhen(at){
  return String(at||'').replace('T',' ').slice(0,16);
}

function ssRenderLastSaved(){
  const el=document.getElementById('sslastsaved');
  if(!el)return;
  if(ssState.id&&(ssState.updatedBy||ssState.updatedAt)){
    const who=ssState.updatedBy||'';
    const when=ssFormatWhen(ssState.updatedAt);
    el.textContent=who&&when?`最後に保存：${who}（${when}）`:who?`最後に保存：${who}`:`最後に保存：${when}`;
  }else{
    el.textContent='';
  }
}

function ssLogVal(v){
  return v?ssEsc(v):'（空欄）';
}

function ssActorLabel(log){
  const name=log.actorName||'';
  const login=log.actorLogin||'';
  if(name&&login)return `${name}（${login}）`;
  return name||login||'';
}

async function ssOpenLogs(){
  const dlg=document.getElementById('sslogdialog');
  if(!dlg)return;
  const sheetRadio=dlg.querySelector('input[name="sslogscope"][value="sheet"]');
  const allRadio=dlg.querySelector('input[name="sslogscope"][value="all"]');
  if(sheetRadio)sheetRadio.disabled=!ssState.id;
  if(!ssState.id&&allRadio)allRadio.checked=true;
  else if(ssState.id&&sheetRadio)sheetRadio.checked=true;
  if(typeof dlg.showModal==='function')dlg.showModal();
  else dlg.setAttribute('open','');
  await ssLoadLogs();
}

async function ssLoadLogs(){
  const list=document.getElementById('ssloglist');
  if(!list)return;
  const scope=(document.querySelector('input[name="sslogscope"]:checked')||{}).value||'sheet';
  const useSheet=scope!=='all'&&ssState.id;
  const url=useSheet?`/api/size-sheets/logs?sheet_id=${Number(ssState.id)}`:'/api/size-sheets/logs';
  list.textContent='読み込んでいます。';
  try{
    const r=await api(url);
    const logs=Array.isArray(r.logs)?r.logs:[];
    if(!logs.length){
      list.textContent='変更ログはありません。';
      return;
    }
    list.innerHTML=logs.map(log=>{
      const when=ssEsc(ssFormatWhen(log.at));
      const action=ssEsc(log.actionLabel||log.action||'');
      const who=ssEsc(ssActorLabel(log));
      const title=ssEsc(log.sheetTitle||'');
      const count=Number(log.changeCount||0);
      const rows=(log.changes||[]).map(ch=>`<tr><td>${ssEsc(ch.place||'')}</td><td>${ssLogVal(ch.before)}</td><td>${ssLogVal(ch.after)}</td></tr>`).join('');
      return `<details class="ss-log-item"><summary>${when}　${action}　${who}　${title}　変更${count}件</summary>
        <table class="ss-log-table"><thead><tr><th>場所</th><th>変更前</th><th>変更後</th></tr></thead><tbody>${rows||'<tr><td colspan="3">（空欄）</td></tr>'}</tbody></table>
      </details>`;
    }).join('');
  }catch(e){
    list.textContent=e.message||'変更ログを読み込めませんでした。';
  }
}

async function ssRefreshLogsIfOpen(){
  const dlg=document.getElementById('sslogdialog');
  if(dlg&&(dlg.open||dlg.hasAttribute('open')))await ssLoadLogs();
}

function ssCols(){
  // key: 編集列キーまたは '__combined'（自動計算）
  const cols=[
    {key:'customer',label:'顧客名',cls:'ss-c'},
    {key:'department',label:'部署名',cls:'ss-d'},
    {key:'managementNo',label:'管理番号のみ',cls:'ss-m'},
    {key:'__combined',label:'管理番号＋氏名',cls:'ss-comb',readonly:true},
    {key:'name',label:'氏名のみ',cls:'ss-n'}
  ];
  ssState.products.forEach((p,i)=>{
    cols.push({key:'item:'+i,label:p,prodIdx:i,cls:'ss-p'});
    cols.push({key:'qty:'+i,label:'枚数',qtyIdx:i,cls:'ss-q'});
  });
  cols.push({key:'employeeCode',label:'社員番号',cls:'ss-e'});
  cols.push({key:'note',label:'備考',cls:'ss-note'});
  return cols;
}

function ssGetVal(row,key){
  if(key==='__combined')return ssCombine(row.managementNo,row.name);
  if(key.startsWith('item:'))return (row.items||[])[Number(key.slice(5))]||'';
  if(key.startsWith('qty:'))return (row.qtys||[])[Number(key.slice(4))]||'';
  return row[key]||'';
}

function ssSetVal(row,key,val){
  const v=ssNormSpace(val);
  if(key==='__combined')return;
  if(key.startsWith('item:')){
    if(!Array.isArray(row.items))row.items=[];
    row.items[Number(key.slice(5))]=v;
  }else if(key.startsWith('qty:')){
    if(!Array.isArray(row.qtys))row.qtys=[];
    row.qtys[Number(key.slice(4))]=v;
  }else{
    row[key]=v;
  }
}

function ssCompareNatural(a,b){
  return String(a).localeCompare(String(b),'ja',{numeric:true,sensitivity:'base'});
}

function ssCompareColumnValues(a,b,col){
  if(col.prodIdx==null)return ssCompareNatural(a,b);
  const ka=ssParseSizeKey(a);
  const kb=ssParseSizeKey(b);
  if(ka.group!==kb.group)return ka.group-kb.group;
  if(ka.group===1||ka.group===2)return ka.rank-kb.rank;
  return ssCompareNatural(a,b);
}

function ssRowsSortedBy(rows,col,dir){
  const indexed=rows.map((row,i)=>({row,i}));
  indexed.sort((a,b)=>{
    const fa=ssIsFilled(a.row),fb=ssIsFilled(b.row);
    if(fa!==fb)return fa?-1:1;
    if(!fa)return a.i-b.i;
    const va=ssNormSpace(ssGetVal(a.row,col.key)).trim();
    const vb=ssNormSpace(ssGetVal(b.row,col.key)).trim();
    const aEmpty=!va,bEmpty=!vb;
    if(aEmpty!==bEmpty)return aEmpty?1:-1;
    if(aEmpty)return a.i-b.i;
    const cmp=ssCompareColumnValues(va,vb,col);
    if(cmp===0)return a.i-b.i;
    return dir==='desc'?-cmp:cmp;
  });
  return indexed.map(x=>x.row);
}

function ssSortMark(key){
  if(!ssSort||ssSort.key!==key)return '';
  return ssSort.dir==='asc'?'↑':'↓';
}

function ssHeaderCell(c,ci){
  const sel=`<button type="button" class="ss-colbtn" data-sel-col="${ci}" title="この列をまとめて選択">▼</button>`;
  if(c.prodIdx!=null){
    const mark=ssSortMark(c.key)||'⇅';
    const delBtn=ssState.products.length>1?`<button type="button" class="ss-pdel" data-del-prod="${c.prodIdx}" title="この商品列を削除" aria-label="この商品列を削除">×</button>`:'';
    const addBtn=c.prodIdx===ssState.products.length-1?`<button type="button" class="ss-padd" data-add-prod title="商品列を追加" aria-label="商品列を追加"${ssState.products.length>=MAX_PRODUCTS?' disabled':''}>＋</button>`:'';
    return `<th class="${c.cls}" data-col-idx="${ci}"><div class="ss-phead">${sel}<input type="text" class="ss-pname" data-prod-idx="${c.prodIdx}" value="${ssEsc(c.label)}" maxlength="60" aria-label="商品名"><button type="button" class="ss-sortbtn" data-sort-col="${ci}" title="この列で並べ替え" aria-label="この列で並べ替え">${mark}</button>${delBtn}${addBtn}</div></th>`;
  }
  const mark=ssSortMark(c.key);
  const markHtml=mark?`<span class="ss-sortmark">${mark}</span>`:'';
  return `<th class="${c.cls}" data-col-idx="${ci}"><div class="ss-phead">${sel}<button type="button" class="ss-sortbtn" data-sort-col="${ci}" title="この列で並べ替え">${ssEsc(c.label)}${markHtml}</button></div></th>`;
}

function ssSortByColumn(ci){
  const col=ssCols()[ci];
  if(!col||!ssState.rows.length)return;
  const dir=ssSort&&ssSort.key===col.key&&ssSort.dir==='asc'?'desc':'asc';
  ssActiveEditKey=null;
  ssPushUndo();
  ssState.rows=ssRowsSortedBy(ssState.rows,col,dir);
  ssSort={key:col.key,dir};
  ssState.dirty=true;
  ssSel=null;
  ssAnchor=null;
  ssRenderTable();
  ssUpdateStatus();
}

function ssRenderTable(){
  const cols=ssCols();
  const thead='<thead><tr><th class="ss-no">#</th>'+cols.map((c,ci)=>ssHeaderCell(c,ci)).join('')+'</tr></thead>';

  const tbody='<tbody>'+ssState.rows.map((row,ri)=>{
    const cells=cols.map((c,ci)=>{
      if(c.readonly){
        return `<td class="ss-comb-cell" data-r="${ri}" data-c="${ci}">${ssEsc(ssCombine(row.managementNo,row.name))}</td>`;
      }
      return `<td class="${c.cls}" data-r="${ri}" data-c="${ci}"><input type="text" class="ss-in" data-r="${ri}" data-c="${ci}" data-k="${c.key}" value="${ssEsc(ssGetVal(row,c.key))}"></td>`;
    }).join('');
    const leave=ssLeaveClass(row);
    return `<tr data-r="${ri}"${leave?` class="${leave}"`:''}><td class="ss-no">${ri+1}</td>${cells}</tr>`;
  }).join('')+'</tbody>';

  const addDisabled=ssState.rows.length>=MAX_ROWS?' disabled':'';
  const tfoot=`<tfoot><tr class="ss-addrow-row"><td class="ss-no"></td><td class="ss-addrow-cell" colspan="${cols.length}"><button type="button" class="ss-addrow" id="ssaddrow" title="行を追加" aria-label="行を追加"${addDisabled}>＋</button><button type="button" class="ss-addrows" id="ssadd50rows" title="50行追加" aria-label="50行追加"${addDisabled}>＋50行</button></td></tr></tfoot>`;

  $('#sstable').innerHTML=thead+tbody+tfoot;
  ssHideRowMenu();
  ssApplySelectionUi();
}

function ssClearSelection(){
  if(!ssSel)return;
  ssSel=null;
  ssApplySelectionUi();
  ssUpdateStatus();
}

function ssSetSelection(r1,r2,c1,c2){
  const cols=ssCols();
  if(!cols.length||!ssState.rows.length){ssClearSelection();return}
  const ra=Math.max(0,Math.min(ssState.rows.length-1,Math.min(r1,r2)));
  const rb=Math.max(0,Math.min(ssState.rows.length-1,Math.max(r1,r2)));
  const ca=Math.max(0,Math.min(cols.length-1,Math.min(c1,c2)));
  const cb=Math.max(0,Math.min(cols.length-1,Math.max(c1,c2)));
  ssSel={r1:ra,r2:rb,c1:ca,c2:cb};
  ssRememberRow(ra);
  ssApplySelectionUi();
  ssUpdateStatus();
}

function ssApplySelectionUi(){
  const tbl=document.getElementById('sstable');
  if(!tbl)return;
  tbl.querySelectorAll('.ss-col-selected,.ss-cell-selected,.ss-sel-t,.ss-sel-b,.ss-sel-l,.ss-sel-r').forEach(el=>{
    el.classList.remove('ss-col-selected','ss-cell-selected','ss-sel-t','ss-sel-b','ss-sel-l','ss-sel-r');
  });
  if(!ssSel)return;
  for(let c=ssSel.c1;c<=ssSel.c2;c++){
    const th=tbl.querySelector(`thead th[data-col-idx="${c}"]`);
    if(th)th.classList.add('ss-col-selected');
  }
  for(let r=ssSel.r1;r<=ssSel.r2;r++){
    for(let c=ssSel.c1;c<=ssSel.c2;c++){
      const td=tbl.querySelector(`tbody td[data-r="${r}"][data-c="${c}"]`);
      if(!td)continue;
      td.classList.add('ss-cell-selected');
      if(r===ssSel.r1)td.classList.add('ss-sel-t');
      if(r===ssSel.r2)td.classList.add('ss-sel-b');
      if(c===ssSel.c1)td.classList.add('ss-sel-l');
      if(c===ssSel.c2)td.classList.add('ss-sel-r');
    }
  }
}

function ssSelectWholeColumn(ci,extendShift){
  let lastFilled=-1;
  for(let i=0;i<ssState.rows.length;i++){
    if(ssIsFilled(ssState.rows[i]))lastFilled=i;
  }
  const endRow=lastFilled>=0?lastFilled:(ssState.rows.length-1);
  if(extendShift&&ssAnchor){
    if(document.activeElement&&document.activeElement.blur)document.activeElement.blur();
    ssSetSelection(0,endRow,ssAnchor.c,ci);
    return;
  }
  if(ssSel&&ssSel.c1===ci&&ssSel.c2===ci&&ssSel.r1===0&&ssSel.r2===endRow){
    ssClearSelection();
    return;
  }
  if(document.activeElement&&document.activeElement.blur)document.activeElement.blur();
  ssAnchor={r:0,c:ci};
  ssSetSelection(0,endRow,ci,ci);
}

async function ssCopySelection(){
  if(!ssSel)return;
  const cols=ssCols();
  const lines=[];
  for(let r=ssSel.r1;r<=ssSel.r2;r++){
    const row=ssState.rows[r];
    if(!row)continue;
    const vals=[];
    for(let c=ssSel.c1;c<=ssSel.c2;c++){
      const col=cols[c];
      vals.push(col?ssGetVal(row,col.key).replace(/[\t\r\n]+/g,' '):'');
    }
    lines.push(vals.join('\t'));
  }
  try{
    await navigator.clipboard.writeText(lines.join('\r\n'));
    const cCnt=ssSel.c2-ssSel.c1+1;
    toast(`${lines.length}行×${cCnt}列をコピーしました。`);
  }catch(_){
    toast('クリップボードにコピーできませんでした。');
  }
}

function ssDeleteSelection(){
  if(!ssSel)return;
  const cols=ssCols();
  const editableCols=[];
  for(let c=ssSel.c1;c<=ssSel.c2;c++){
    if(cols[c]&&!cols[c].readonly)editableCols.push(cols[c]);
  }
  if(!editableCols.length){toast('選択した列は自動計算のため消去できません。');return}
  ssActiveEditKey=null;
  ssPushUndo();
  let count=0;
  for(let r=ssSel.r1;r<=ssSel.r2;r++){
    const row=ssState.rows[r];
    if(!row)continue;
    for(const col of editableCols){
      ssSetVal(row,col.key,'');
      count++;
    }
  }
  ssState.dirty=true;
  ssRenderTable();
  ssUpdateStatus();
  toast(`${count}セルを消去しました（Ctrl+Zで戻せます）。`);
}

function ssPrependTextToSelection(){
  if(!ssSel){
    toast('先に範囲選択（ドラッグまたは列見出しクリック）をしてください。');
    return;
  }
  const cols=ssCols();
  const editableCols=[];
  for(let c=ssSel.c1;c<=ssSel.c2;c++){
    if(cols[c]&&!cols[c].readonly)editableCols.push(cols[c]);
  }
  if(!editableCols.length){
    toast('選択した列は自動計算のため変更できません。');
    return;
  }
  const prefix=prompt('選択範囲の各セルの先頭に追加する文字を入力してください\n（空欄セルはスキップします／1文字でも複数文字でも可）','');
  if(prefix===null)return;
  const cleanPrefix=ssNormSpace(prefix);
  if(!cleanPrefix){
    toast('追加する文字を入力してください。');
    return;
  }
  ssActiveEditKey=null;
  ssPushUndo();
  let count=0;
  for(let r=ssSel.r1;r<=ssSel.r2;r++){
    const row=ssState.rows[r];
    if(!row)continue;
    for(const col of editableCols){
      const cur=ssGetVal(row,col.key);
      if(!cur)continue;
      ssSetVal(row,col.key,cleanPrefix+cur);
      count++;
    }
  }
  if(!count){
    ssUndoStack.pop();
    ssSyncHistoryButtons();
    toast('選択範囲内に文字が入っているセルがありませんでした。');
    return;
  }
  ssState.dirty=true;
  ssRenderTable();
  ssUpdateStatus();
  toast(`${count}セルの先頭に「${cleanPrefix}」を追加しました（Ctrl+Zで戻せます）。`);
}

function ssReplaceTextInSelection(){
  if(!ssSel){
    toast('先に置換したい列（列見出しクリック）またはセル範囲を選択してください。');
    return;
  }
  const cols=ssCols();
  const editableCols=[];
  for(let c=ssSel.c1;c<=ssSel.c2;c++){
    if(cols[c]&&!cols[c].readonly)editableCols.push(cols[c]);
  }
  if(!editableCols.length){
    toast('選択した列は自動計算のため置換できません。');
    return;
  }
  const findRaw=prompt('置換前の文字（探す文字）を入力してください','');
  if(findRaw===null)return;
  const findStr=ssNormSpace(findRaw);
  if(!findStr){
    toast('探す文字を入力してください。');
    return;
  }
  const repRaw=prompt(`「${findStr}」を置き換える文字を入力してください\n（空欄のままOKすると該当文字を削除します）`,'');
  if(repRaw===null)return;
  const repStr=ssNormSpace(repRaw);
  ssActiveEditKey=null;
  ssPushUndo();
  let count=0;
  for(let r=ssSel.r1;r<=ssSel.r2;r++){
    const row=ssState.rows[r];
    if(!row)continue;
    for(const col of editableCols){
      const cur=ssGetVal(row,col.key);
      if(!cur||!cur.includes(findStr))continue;
      ssSetVal(row,col.key,cur.split(findStr).join(repStr));
      count++;
    }
  }
  if(!count){
    ssUndoStack.pop();
    ssSyncHistoryButtons();
    toast(`選択範囲内に「${findStr}」は見つかりませんでした。`);
    return;
  }
  ssState.dirty=true;
  ssRenderTable();
  ssUpdateStatus();
  toast(`${count}セルの「${findStr}」を「${repStr}」に置換しました（Ctrl+Zで戻せます）。`);
}

function ssPasteToSelection(e){
  if(!ssSel)return;
  const cols=ssCols();
  const clip=(e.clipboardData||window.clipboardData)?.getData('text');
  if(clip==null)return;
  e.preventDefault();
  e.stopImmediatePropagation();
  const grid=ssParseTsv(clip);
  if(!grid.length)return;
  ssActiveEditKey=null;
  ssPushUndo();
  const isSingleVal=grid.length===1&&grid[0].length===1;
  if(isSingleVal){
    const val=ssNormSpace(grid[0][0]).trim();
    let count=0;
    for(let r=ssSel.r1;r<=ssSel.r2;r++){
      const row=ssState.rows[r];
      if(!row)continue;
      for(let c=ssSel.c1;c<=ssSel.c2;c++){
        const col=cols[c];
        if(!col||col.readonly)continue;
        ssSetVal(row,col.key,val);
        count++;
      }
    }
    ssState.dirty=true;
    ssRenderTable();
    ssUpdateStatus();
    toast(`${count}セルに一括入力しました。`);
  }else{
    const startR=ssSel.r1;
    const startC=ssSel.c1;
    const needRows=Math.min(MAX_ROWS,startR+grid.length);
    if(needRows>ssState.rows.length)ssEnsureRows(needRows);
    let maxDc=0;
    let pastedRows=0;
    for(let dr=0;dr<grid.length;dr++){
      const rr=startR+dr;
      if(rr>=MAX_ROWS)break;
      const line=grid[dr];
      for(let dc=0;dc<line.length;dc++){
        const cc=startC+dc;
        if(cc>=cols.length)break;
        const col=cols[cc];
        if(col.readonly)continue;
        ssSetVal(ssState.rows[rr],col.key,ssNormSpace(line[dc]||'').trim());
        if(dc>maxDc)maxDc=dc;
      }
      pastedRows++;
    }
    ssSel={
      r1:startR,
      r2:Math.min(ssState.rows.length-1,startR+pastedRows-1),
      c1:startC,
      c2:Math.min(cols.length-1,startC+maxDc)
    };
    ssState.dirty=true;
    ssRenderTable();
    ssUpdateStatus();
    toast(`${pastedRows}行を貼り付けました。`);
  }
}

function ssUpdateDragAt(clientX,clientY){
  if(!ssDrag)return;
  const wrap=document.querySelector('#sizesheetdesk .sswrap');
  let x=clientX,y=clientY;
  if(wrap){
    const rect=wrap.getBoundingClientRect();
    const thead=document.querySelector('#sstable thead');
    const headH=thead?thead.getBoundingClientRect().height:28;
    x=Math.max(rect.left+42,Math.min(rect.right-6,x));
    y=Math.max(rect.top+headH+4,Math.min(rect.bottom-6,y));
  }
  const el=document.elementFromPoint(x,y);
  const td=el&&el.closest?el.closest('#sstable tbody td[data-r][data-c]'):null;
  if(!td)return;
  const r=Number(td.dataset.r);
  const c=Number(td.dataset.c);
  if(!ssDrag.active&&r===ssDrag.startR&&c===ssDrag.startC)return;
  ssDrag.active=true;
  ssSetSelection(ssDrag.startR,r,ssDrag.startC,c);
}

function ssAutoScrollTick(){
  if(!ssDrag)return;
  const wrap=document.querySelector('#sizesheetdesk .sswrap');
  if(wrap&&ssDrag.clientX!=null){
    const rect=wrap.getBoundingClientRect();
    const thead=document.querySelector('#sstable thead');
    const headH=thead?thead.getBoundingClientRect().height:28;
    const edge=36;
    const topEdge=rect.top+headH+edge;
    const botEdge=rect.bottom-edge;
    const leftEdge=rect.left+44+edge;
    const rightEdge=rect.right-edge;
    let dy=0,dx=0;
    if(ssDrag.clientY>botEdge){
      dy=Math.min(28,Math.ceil((ssDrag.clientY-botEdge)/4)+3);
    }else if(ssDrag.clientY<topEdge){
      dy=-Math.min(28,Math.ceil((topEdge-ssDrag.clientY)/4)+3);
    }
    if(ssDrag.clientX>rightEdge){
      dx=Math.min(28,Math.ceil((ssDrag.clientX-rightEdge)/4)+3);
    }else if(ssDrag.clientX<leftEdge){
      dx=-Math.min(28,Math.ceil((leftEdge-ssDrag.clientX)/4)+3);
    }
    if(dy||dx){
      const prevTop=wrap.scrollTop,prevLeft=wrap.scrollLeft;
      wrap.scrollTop+=dy;
      wrap.scrollLeft+=dx;
      if(wrap.scrollTop!==prevTop||wrap.scrollLeft!==prevLeft){
        ssUpdateDragAt(ssDrag.clientX,ssDrag.clientY);
      }
    }
  }
  ssDrag.rafId=requestAnimationFrame(ssAutoScrollTick);
}

function ssOnMouseDown(e){
  if(e.button!==0)return;
  const td=e.target.closest('tbody td[data-r][data-c]');
  if(!td)return;
  const r=Number(td.dataset.r);
  const c=Number(td.dataset.c);
  ssRememberRow(r);
  const input=td.querySelector('input.ss-in');
  // すでに編集フォーカス中のセル内クリックはテキストカーソル・文字選択をそのまま許可
  if(!e.shiftKey&&input&&document.activeElement===input){
    ssAnchor={r,c};
    if(ssSel)ssClearSelection();
    return;
  }
  e.preventDefault();
  if(e.shiftKey&&ssAnchor){
    if(document.activeElement&&document.activeElement.blur)document.activeElement.blur();
    ssSetSelection(ssAnchor.r,r,ssAnchor.c,c);
    return;
  }
  if(document.activeElement&&document.activeElement.blur)document.activeElement.blur();
  ssAnchor={r,c};
  ssDrag={startR:r,startC:c,active:false,input,clientX:e.clientX,clientY:e.clientY,rafId:0};
  document.body.classList.add('ss-dragging');
  ssSetSelection(r,r,c,c);
  ssDrag.rafId=requestAnimationFrame(ssAutoScrollTick);
}

function ssOnMouseMove(e){
  if(!ssDrag)return;
  ssDrag.clientX=e.clientX;
  ssDrag.clientY=e.clientY;
  ssUpdateDragAt(e.clientX,e.clientY);
}

function ssOnMouseUp(){
  if(!ssDrag)return;
  const d=ssDrag;
  if(d.rafId)cancelAnimationFrame(d.rafId);
  ssDrag=null;
  document.body.classList.remove('ss-dragging');
  if(!d.active){
    if(d.input){
      ssClearSelection();
      d.input.focus();
    }
  }
}

function ssOnInput(e){
  const t=e.target;
  if(t.classList.contains('ss-pname')){
    if(!e.isComposing)ssNormalizeEl(t);
    const idx=Number(t.dataset.prodIdx);
    const ek='prod:'+idx;
    if(ssActiveEditKey!==ek){ssPushUndo();ssActiveEditKey=ek;}
    ssState.products[idx]=ssNormSpace(t.value);
    ssState.dirty=true;
    return;
  }
  if(!t.classList.contains('ss-in'))return;
  if(!e.isComposing)ssNormalizeEl(t);
  const r=Number(t.dataset.r);
  ssRememberRow(r);
  const k=t.dataset.k;
  const row=ssState.rows[r];
  if(!row)return;
  const ek='cell:'+r+':'+k;
  if(ssActiveEditKey!==ek){ssPushUndo();ssActiveEditKey=ek;}
  ssSetVal(row,k,t.value);
  ssState.dirty=true;
  if(k==='managementNo'||k==='name'){
    const comb=t.closest('tr')?.querySelector('.ss-comb-cell');
    if(comb)comb.textContent=ssCombine(row.managementNo,row.name);
  }
  ssUpdateStatus();
}

function ssRemoveProductAt(idx){
  if(ssState.products.length<=1){
    toast('商品列は最低1列必要です。');
    return;
  }
  if(idx<0||idx>=ssState.products.length)return;
  const label=ssState.products[idx]||`商品${idx+1}`;
  const hasData=ssState.rows.some(r=>(r.items&&r.items[idx])||(r.qtys&&r.qtys[idx]));
  if(hasData&&!confirm(`商品列「${label}」を削除しますか？`))return;
  ssActiveEditKey=null;
  ssPushUndo();
  ssState.products.splice(idx,1);
  for(const row of ssState.rows){
    if(Array.isArray(row.items))row.items.splice(idx,1);
    if(Array.isArray(row.qtys))row.qtys.splice(idx,1);
  }
  ssState.dirty=true;
  ssRenderTable();
  ssUpdateStatus();
}

function ssOnClick(e){
  const addFifty=e.target.closest('#ssadd50rows,button.ss-addrows');
  if(addFifty){
    ssAddFiftyRows();
    return;
  }
  const addRow=e.target.closest('#ssaddrow,button.ss-addrow');
  if(addRow){
    ssAddOneRow();
    return;
  }
  const addProd=e.target.closest('button[data-add-prod]');
  if(addProd){
    ssAddProduct();
    return;
  }
  const btn=e.target.closest('button[data-del-prod]');
  if(btn){
    ssSel=null;
    ssRemoveProductAt(Number(btn.dataset.delProd));
    return;
  }
  const sortBtn=e.target.closest('[data-sort-col]');
  if(sortBtn&&!e.target.closest('input.ss-pname')&&!e.target.closest('[data-sel-col]')){
    ssSortByColumn(Number(sortBtn.dataset.sortCol));
    return;
  }
  const selBtn=e.target.closest('[data-sel-col]');
  if(selBtn&&!e.target.closest('input.ss-pname')){
    ssSelectWholeColumn(Number(selBtn.dataset.selCol),e.shiftKey);
  }
}

function ssRememberRow(r){
  const n=Number(r);
  if(Number.isInteger(n)&&n>=0)ssLastRow=n;
}

function ssSelectedInsertRow(){
  if(ssSel)return ssSel.r1;
  const a=document.activeElement;
  if(a&&a.classList&&a.classList.contains('ss-in')&&a.closest('#sstable')){
    const r=Number(a.dataset.r);
    if(Number.isInteger(r)&&r>=0&&r<ssState.rows.length)return r;
  }
  if(ssLastRow!=null&&ssLastRow>=0&&ssLastRow<ssState.rows.length)return ssLastRow;
  return -1;
}

function ssSelectedRowRange(){
  if(ssSel){
    const r1=Math.max(0,Math.min(ssState.rows.length-1,ssSel.r1));
    const r2=Math.max(0,Math.min(ssState.rows.length-1,ssSel.r2));
    return {r1:Math.min(r1,r2),r2:Math.max(r1,r2)};
  }
  const a=document.activeElement;
  if(a&&a.classList&&a.classList.contains('ss-in')&&a.closest('#sstable')){
    const r=Number(a.dataset.r);
    if(Number.isInteger(r)&&r>=0&&r<ssState.rows.length)return {r1:r,r2:r};
  }
  if(ssLastRow!=null&&ssLastRow>=0&&ssLastRow<ssState.rows.length)return {r1:ssLastRow,r2:ssLastRow};
  return null;
}

function ssToggleStrike(){
  const range=ssSelectedRowRange();
  if(!range){
    toast('行を選んでから操作してください。');
    return;
  }
  const rows=[];
  for(let r=range.r1;r<=range.r2;r++){
    if(ssState.rows[r])rows.push(ssState.rows[r]);
  }
  if(!rows.length){
    toast('行を選んでから操作してください。');
    return;
  }
  const allStruck=rows.every(ssRowHasStrike);
  ssActiveEditKey=null;
  ssPushUndo();
  for(const row of rows)row.strike=!allStruck;
  ssState.dirty=true;
  ssRenderTable();
  ssUpdateStatus();
}

function ssCanInsertRow(){
  if(ssState.rows.length<MAX_ROWS)return true;
  const last=ssState.rows[ssState.rows.length-1];
  if(!last||ssIsFilled(last)){
    toast(`行数は最大${MAX_ROWS}行までです。`);
    return false;
  }
  return true;
}

function ssInsertBlankRowAt(at){
  if(at<0||at>ssState.rows.length){
    toast('行を選んでから操作してください。');
    return;
  }
  if(!ssCanInsertRow())return;
  ssActiveEditKey=null;
  ssPushUndo();
  ssState.rows.splice(at,0,ssEmptyRow(ssState.products.length));
  if(ssState.rows.length>MAX_ROWS)ssState.rows.pop();
  ssState.dirty=true;
  ssSel=null;
  ssAnchor=null;
  ssLastRow=Math.min(at,ssState.rows.length-1);
  ssRenderTable();
  ssUpdateStatus();
  toast('空白行を挿入しました（Ctrl+Zで戻せます）。');
}

function ssInsertBlankRow(){
  const at=ssSelectedInsertRow();
  if(at<0||at>=ssState.rows.length){
    toast('行を選んでから操作してください。');
    return;
  }
  ssInsertBlankRowAt(at);
}

function ssInsertBlankRowBelow(){
  const range=ssSelectedRowRange();
  if(!range){
    toast('行を選んでから操作してください。');
    return;
  }
  ssInsertBlankRowAt(range.r2+1);
}

function ssAddOneRow(){
  if(ssState.rows.length>=MAX_ROWS){
    toast(`行数は最大${MAX_ROWS}行までです。`);
    return;
  }
  ssActiveEditKey=null;
  ssPushUndo();
  ssEnsureRows(ssState.rows.length+1);
  ssState.dirty=true;
  ssRenderTable();
  ssUpdateStatus();
}

function ssAddFiftyRows(){
  if(ssState.rows.length>=MAX_ROWS){
    toast(`行数は最大${MAX_ROWS}行までです。`);
    return;
  }
  ssActiveEditKey=null;
  ssPushUndo();
  ssEnsureRows(ssState.rows.length+50);
  ssState.dirty=true;
  ssRenderTable();
  ssUpdateStatus();
}

function ssRowMenuOpen(){
  const menu=document.getElementById('ssrowmenu');
  return !!(menu&&!menu.hidden);
}

function ssHideRowMenu(){
  const menu=document.getElementById('ssrowmenu');
  if(menu)menu.hidden=true;
  ssRowMenuRow=null;
}

function ssShowRowMenu(x,y,row){
  const menu=document.getElementById('ssrowmenu');
  if(!menu)return;
  ssRowMenuRow=row;
  const range=ssSelectedRowRange();
  const rows=[];
  if(range){
    for(let r=range.r1;r<=range.r2;r++){
      if(ssState.rows[r])rows.push(ssState.rows[r]);
    }
  }else if(ssState.rows[row]){
    rows.push(ssState.rows[row]);
  }
  const strikeBtn=menu.querySelector('[data-ss-row-act="strike"]');
  if(strikeBtn){
    const allStruck=rows.length&&rows.every(ssRowHasStrike);
    strikeBtn.textContent=allStruck?'横線を消す':'横線を引く';
  }
  menu.hidden=false;
  const left=Math.max(8,Math.min(x,window.innerWidth-180));
  const top=Math.max(8,Math.min(y,window.innerHeight-120));
  menu.style.left=`${left}px`;
  menu.style.top=`${top}px`;
}

function ssOnContextMenu(e){
  const tr=e.target.closest('#sstable tbody tr[data-r]');
  if(!tr)return;
  e.preventDefault();
  const r=Number(tr.dataset.r);
  if(!Number.isInteger(r)||r<0||r>=ssState.rows.length)return;
  ssRememberRow(r);
  const range=ssSel?ssSelectedRowRange():null;
  if(range&&(r<range.r1||r>range.r2)){
    ssClearSelection();
  }
  ssShowRowMenu(e.clientX||0,e.clientY||0,r);
}

function ssOnRowMenuClick(e){
  const btn=e.target.closest('[data-ss-row-act]');
  if(!btn)return;
  const act=btn.dataset.ssRowAct;
  ssHideRowMenu();
  if(act==='insert-above')ssInsertBlankRow();
  else if(act==='insert-below')ssInsertBlankRowBelow();
  else if(act==='strike')ssToggleStrike();
}

function ssAddProduct(){
  if(ssState.products.length>=MAX_PRODUCTS){
    toast(`商品列は最大${MAX_PRODUCTS}列までです。`);
    return;
  }
  ssActiveEditKey=null;
  ssPushUndo();
  ssState.products.push(`商品${ssState.products.length+1}`);
  for(const row of ssState.rows){
    if(!Array.isArray(row.items))row.items=[];
    row.items.push('');
    if(!Array.isArray(row.qtys))row.qtys=[];
    row.qtys.push('');
  }
  ssState.dirty=true;
  ssRenderTable();
  ssUpdateStatus();
}

function ssFocusCell(r,c){
  const el=document.querySelector(`#sstable input.ss-in[data-r="${r}"][data-c="${c}"]`);
  if(el){el.focus();el.select();return true}
  return false;
}

function ssOnKeyDown(e){
  const t=e.target;
  if(!t.classList.contains('ss-in'))return;
  const r=Number(t.dataset.r);
  const c=Number(t.dataset.c);
  if(e.key==='Enter'){
    e.preventDefault();
    const nr=e.shiftKey?r-1:r+1;
    if(nr>=0){
      if(nr>=ssState.rows.length&&ssState.rows.length<MAX_ROWS){
        ssEnsureRows(nr+10);ssRenderTable();ssUpdateStatus();
      }
      ssFocusCell(nr,c);
    }
  }else if(e.key==='ArrowDown'){
    if(r+1<ssState.rows.length){e.preventDefault();ssFocusCell(r+1,c)}
  }else if(e.key==='ArrowUp'){
    if(r-1>=0){e.preventDefault();ssFocusCell(r-1,c)}
  }
}

function ssParseTsv(text){
  const cleaned=String(text||'').replace(/\r\n/g,'\n').replace(/\r/g,'\n');
  const lines=cleaned.split('\n');
  if(lines.length>1&&lines[lines.length-1]==='')lines.pop();
  return lines.map(line=>line.split('\t'));
}

function ssOnPaste(e){
  const t=e.target;
  if(!t.classList.contains('ss-in'))return;
  const clip=(e.clipboardData||window.clipboardData)?.getData('text');
  if(!clip||(!clip.includes('\t')&&!clip.includes('\n')))return;
  e.preventDefault();
  const grid=ssParseTsv(clip);
  if(!grid.length)return;
  ssActiveEditKey=null;
  ssPushUndo();
  const startR=Number(t.dataset.r);
  const startC=Number(t.dataset.c);
  const cols=ssCols();
  const needRows=Math.min(MAX_ROWS,startR+grid.length);
  if(needRows>ssState.rows.length)ssEnsureRows(needRows);

  for(let dr=0;dr<grid.length;dr++){
    const rr=startR+dr;
    if(rr>=MAX_ROWS)break;
    const row=ssState.rows[rr];
    const line=grid[dr];
    for(let dc=0;dc<line.length;dc++){
      const cc=startC+dc;
      if(cc>=cols.length)break;
      const col=cols[cc];
      if(col.readonly)continue;
      ssSetVal(row,col.key,ssNormSpace(line[dc]).trim());
    }
  }
  ssState.dirty=true;
  ssRenderTable();
  ssUpdateStatus();
  ssFocusCell(startR,startC);
  toast(`${Math.min(grid.length,MAX_ROWS-startR)}行を貼り付けました。`);
}

const SS_SIZE_ORDER={
  '4S':10,'SSSS':10,'3XS':10,'XXXS':10,
  '3S':20,'SSS':20,'2XS':20,'XXS':20,
  'XS':29,'SS':30,'2S':30,
  'S':40,
  'M':50,
  'L':60,
  'LL':70,'2L':70,'XL':70,
  'BL':75,
  '3L':80,'LLL':80,'2XL':80,'XXL':80,'EL':80,
  'BLL':85,'B2L':85,
  '4L':90,'LLLL':90,'3XL':90,'XXXL':90,'EEL':90,
  'B3L':95,
  '5L':100,'4XL':100,
  'B4L':105,
  '6L':110,'5XL':110,
  'B5L':115,
  '7L':120,'6XL':120,
  'B6L':125,
  '8L':130,'7XL':130,
  '9L':140,'8XL':140,
  '10L':150,'9XL':150,
  'F':200,'FREE':200,'フリー':200
};

function ssParseSizeKey(raw){
  const s=String(raw??'').normalize('NFKC').trim().toUpperCase();
  if(!s||s==='-'||s==='ー'||s==='―'||s==='なし'||s==='無'){
    return {group:9,rank:0,text:''};
  }
  if(Object.prototype.hasOwnProperty.call(SS_SIZE_ORDER,s)){
    return {group:1,rank:SS_SIZE_ORDER[s],text:s};
  }
  let m=s.match(/^(\d+)L$/);
  if(m)return {group:1,rank:50+Number(m[1])*10,text:s};
  m=s.match(/^(\d+)XL$/);
  if(m)return {group:1,rank:60+Number(m[1])*10,text:s};
  m=s.match(/^(\d+)S$/);
  if(m)return {group:1,rank:50-Number(m[1])*10,text:s};
  m=s.match(/^(\d+(?:\.\d+)?)\s*(号|CM|センチ)?$/);
  if(m)return {group:2,rank:Number(m[1]),text:s};
  return {group:3,rank:0,text:s};
}

function ssCompareSizeValues(a,b){
  const ka=ssParseSizeKey(a);
  const kb=ssParseSizeKey(b);
  if(ka.group!==kb.group)return ka.group-kb.group;
  if(ka.rank!==kb.rank)return ka.rank-kb.rank;
  return ka.text.localeCompare(kb.text,'ja',{numeric:true});
}

function ssGetSortedRows(){
  const pCount=ssState.products.length;
  const filled=ssState.rows.filter(ssIsFilled);
  let blockId=0;
  let prevDept=null;
  const wrapped=filled.map((row,idx)=>{
    const dept=ssNormSpace(row.department||'').trim();
    if(prevDept!==null&&dept!==prevDept)blockId++;
    prevDept=dept;
    return {row,idx,blockId};
  });
  return wrapped
    .sort((a,b)=>{
      if(a.blockId!==b.blockId)return a.blockId-b.blockId;
      for(let pi=0;pi<pCount;pi++){
        const diff=ssCompareSizeValues((a.row.items||[])[pi],(b.row.items||[])[pi]);
        if(diff!==0)return diff;
      }
      return a.idx-b.idx;
    })
    .map(x=>x.row);
}

function ssRenderSortedTable(){
  const tbl=document.getElementById('sssortedtable');
  const info=document.getElementById('ss-sort-info');
  if(!tbl)return;
  const prods=ssState.products;
  const sorted=ssGetSortedRows();
  if(info){
    const orderTxt=prods.map((p,i)=>p||`商品${i+1}`).join(' → ');
    info.textContent=`対象：${sorted.length}名 ／ 並び順：部署（元の順）→ ${orderTxt}（若い順）`;
  }
  const prodHeadHtml=prods.map(p=>`<th class="ss-p">${ssEsc(p)}</th><th class="ss-q">枚数</th>`).join('');
  const thead='<thead><tr><th class="ss-no">#</th><th>顧客名</th><th>部署名</th><th>管理番号＋氏名</th>'
    +prodHeadHtml+'<th>社員番号</th><th>備考</th></tr></thead>';
  if(!sorted.length){
    const colSpan=6+prods.length*2;
    tbl.innerHTML=thead+`<tbody><tr><td colspan="${colSpan}" style="padding:14px;text-align:center;color:#5b6e61">サイズ表に入力データがありません。サイズ表タブで入力してから切り替えてください。</td></tr></tbody>`;
    return;
  }
  let prevDept='';
  let prevFirst='';
  const tbody='<tbody>'+sorted.map((r,i)=>{
    const dept=ssNormSpace(r.department||'').trim();
    const firstKey=ssParseSizeKey((r.items||[])[0]).text;
    const isBreak=i>0&&(dept!==prevDept||firstKey!==prevFirst);
    prevDept=dept;
    prevFirst=firstKey;
    const comb=ssCombine(r.managementNo,r.name);
    const pCells=prods.map((_,pi)=>`<td class="ss-p ss-sort-size">${ssEsc((r.items||[])[pi]||'')}</td><td class="ss-q ss-sort-qty">${ssEsc((r.qtys||[])[pi]||'')}</td>`).join('');
    const cls=[isBreak?'ss-sort-break':'',ssLeaveClass(r)].filter(Boolean).join(' ');
    return `<tr${cls?` class="${cls}"`:''}>
      <td class="ss-no">${i+1}</td>
      <td>${ssEsc(r.customer)}</td>
      <td>${ssEsc(r.department)}</td>
      <td class="ss-comb-cell">${ssEsc(comb)}</td>
      ${pCells}
      <td class="ss-e">${ssEsc(r.employeeCode)}</td>
      <td class="ss-note">${ssEsc(r.note)}</td>
    </tr>`;
  }).join('')+'</tbody>';
  tbl.innerHTML=thead+tbody;
}

async function ssCopyAll(opts){
  const isSorted=!!(opts&&opts.sorted);
  const cols=ssCols();
  const rows=isSorted?ssGetSortedRows():ssRowsThroughLastFilled();
  const people=rows.filter(ssIsFilled).length;
  if(!people){toast('コピーするデータがありません。');return}
  const lines=[cols.map(c=>c.label).join('\t')];
  for(const row of rows){
    lines.push(cols.map(c=>ssGetVal(row,c.key).replace(/[\t\r\n]+/g,' ')).join('\t'));
  }
  try{
    await navigator.clipboard.writeText(lines.join('\r\n'));
    toast(`${people}名分${isSorted?'（サイズ順）':''}をコピーしました（Excel へ貼り付けできます）。`);
  }catch(_){
    toast('クリップボードにコピーできませんでした。');
  }
}

async function ssSelectSaved(){
  const val=$('#sslist').value;
  if(ssState.dirty&&!confirm('保存していない変更があります。切り替えますか？')){
    $('#sslist').value=ssState.id?String(ssState.id):'';
    return;
  }
  if(!val){
    ssState={id:null,title:'',customer:'',site:'',products:['商品1','商品2','商品3'],rows:[],savedList:ssState.savedList,dirty:false,updatedAt:'',updatedBy:''};
    ssEnsureRows(DEFAULT_ROWS);
    ssClearHistory();
    ssSyncControls();ssRenderTable();ssUpdateStatus();
    return;
  }
  try{
    const r=await api(`/api/size-sheets/${Number(val)}`);
    ssState.id=r.id;
    ssState.title=r.title||'';
    ssState.customer=r.customer||'';
    ssState.site=r.site||'';
    ssState.products=r.products&&r.products.length?r.products:['商品1','商品2','商品3'];
    ssState.rows=Array.isArray(r.rows)?r.rows:[];
    ssState.updatedAt=r.updatedAt||'';
    ssState.updatedBy=r.updatedBy||'';
    ssEnsureRows(Math.max(DEFAULT_ROWS,ssState.rows.length+20));
    ssState.dirty=false;
    ssClearHistory();
    ssSyncControls();ssRenderTable();ssUpdateStatus();
  }catch(e){toast(e.message)}
}

function ssNewSheet(){
  if(ssState.dirty&&!confirm('保存していない変更を破棄して新規シートを開きますか？'))return;
  ssState.id=null;ssState.title='';ssState.customer='';ssState.site='';
  ssState.products=['商品1','商品2','商品3'];
  ssState.rows=[];
  ssState.updatedAt='';
  ssState.updatedBy='';
  ssEnsureRows(DEFAULT_ROWS);
  ssState.dirty=false;
  ssClearHistory();
  ssSyncControls();ssRenderTable();ssUpdateStatus();
  $('#sstitle').focus();
}

async function ssSave(){
  const title=($('#sstitle').value||'').trim();
  if(!title){toast('シート名を入力してください。');$('#sstitle').focus();return}
  try{
    const saved=await api('/api/size-sheets/save',{
      id:ssState.id,
      title,
      customer:ssState.customer,
      site:ssState.site,
      products:ssState.products,
      rows:ssState.rows
    });
    ssState.id=saved.id;
    ssState.title=saved.title;
    ssState.customer=saved.customer;
    ssState.site=saved.site||'';
    if(Array.isArray(saved.rows)){
      saved.rows.forEach((row,i)=>{
        if(ssState.rows[i]&&row&&row.rowId)ssState.rows[i].rowId=row.rowId;
      });
    }
    ssState.updatedAt=saved.updatedAt||'';
    ssState.updatedBy=saved.updatedBy||'';
    ssState.dirty=false;
    await ssRefreshList();
    ssSyncControls();
    ssRenderLastSaved();
    await ssRefreshLogsIfOpen();
    toast('サイズ表を保存しました。');
  }catch(e){toast(e.message)}
}

async function ssDelete(){
  if(!ssState.id)return;
  if(!confirm(`「${ssState.title}」を削除しますか？`))return;
  try{
    await api('/api/size-sheets/delete',{id:ssState.id});
    ssState.id=null;ssState.title='';ssState.customer='';ssState.site='';
    ssState.products=['商品1','商品2','商品3'];
    ssState.rows=[];ssEnsureRows(DEFAULT_ROWS);ssState.dirty=false;
    ssState.updatedAt='';
    ssState.updatedBy='';
    ssClearHistory();
    await ssRefreshList();
    ssSyncControls();ssRenderTable();ssUpdateStatus();
    await ssRefreshLogsIfOpen();
    toast('削除しました。');
  }catch(e){toast(e.message)}
}

async function ssExportXlsx(opts){
  const isSorted=!!(opts&&opts.sorted);
  const rows=isSorted?ssGetSortedRows():ssRowsThroughLastFilled();
  if(!rows.some(ssIsFilled)){toast('出力するデータがありません。');return}
  try{
    const baseTitle=($('#sstitle').value||'').trim()||'サイズ表';
    const res=await fetch('/api/size-sheets/xlsx',{
      method:'POST',
      credentials:'same-origin',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({
        title:isSorted?`${baseTitle}（サイズ順）`:baseTitle,
        customer:ssState.customer,
        site:ssState.site,
        products:ssState.products,
        rows
      })
    });
    if(!res.ok){
      const err=await res.json().catch(()=>({}));
      throw new Error(err.error||'Excel出力に失敗しました。');
    }
    const blob=await res.blob();
    const url=URL.createObjectURL(blob);
    const a=document.createElement('a');
    a.href=url;
    const safe=baseTitle.replace(/[\\/:*?"<>|]/g,'');
    a.download=isSorted?`${safe}_サイズ順.xlsx`:`${safe}.xlsx`;
    document.body.append(a);a.click();a.remove();
    setTimeout(()=>URL.revokeObjectURL(url),5000);
  }catch(e){toast(e.message)}
}

function ssFillPrintArea(isSorted){
  const rows=isSorted?ssGetSortedRows():ssRowsThroughLastFilled();
  const people=rows.filter(ssIsFilled).length;
  if(!people)return false;
  const title=($('#sstitle').value||'').trim()||'サイズ表';
  const now=new Date();
  const stamp=`${now.getFullYear()}/${String(now.getMonth()+1).padStart(2,'0')}/${String(now.getDate()).padStart(2,'0')}`;
  const prods=ssState.products;
  const prodHeadHtml=prods.map(p=>`<th class="ssp-size-h">${ssEsc(p)}</th><th class="ssp-qty-h">枚数</th>`).join('');
  const headCols=['No.','顧客名','部署名','管理番号＋氏名'].map(h=>`<th>${ssEsc(h)}</th>`).join('')
    +prodHeadHtml
    +['社員番号','備考'].map(h=>`<th>${ssEsc(h)}</th>`).join('')
    +'<th class="ssp-chk-h">セット<br>完了</th><th class="ssp-chk-h">貼り付け<br>完了</th>';
  let prevDept='';
  let prevFirst='';
  let personNo=0;
  const bodyRows=rows.map((r,i)=>{
    const filled=ssIsFilled(r);
    if(filled)personNo++;
    const dept=isSorted?ssNormSpace(r.department||'').trim():'';
    const firstKey=isSorted?ssParseSizeKey((r.items||[])[0]).text:'';
    const isBreak=isSorted&&i>0&&(dept!==prevDept||firstKey!==prevFirst);
    prevDept=dept;
    prevFirst=firstKey;
    const comb=ssCombine(r.managementNo,r.name);
    const pCells=prods.map((_,pi)=>`<td class="ssp-size">${ssEsc((r.items||[])[pi]||'')}</td><td class="ssp-qty">${ssEsc((r.qtys||[])[pi]||'')}</td>`).join('');
    const cls=[isBreak?'ssp-size-break':'',ssLeaveClass(r)].filter(Boolean).join(' ');
    return `<tr${cls?` class="${cls}"`:''}>
      <td class="ssp-no">${filled?personNo:''}</td>
      <td>${ssEsc(r.customer)}</td>
      <td>${ssEsc(r.department)}</td>
      <td class="ssp-name">${ssEsc(comb)}</td>
      ${pCells}
      <td class="ssp-code">${ssEsc(r.employeeCode)}</td>
      <td class="ssp-note">${ssEsc(r.note)}</td>
      <td class="ssp-chk">☐</td>
      <td class="ssp-chk">☐</td>
    </tr>`;
  }).join('');

  const area=$('#ssprintarea');
  area.style.setProperty('--ss-print-py',`${ssPrintPad}px`);
  area.style.setProperty('--ss-print-lh',ssPrintPad<=1?'1.1':ssPrintPad<=2?'1.16':'1.25');
  area.innerHTML=`
    <div class="ss-print-doc">
      <div class="ss-print-head">
        <h2>${ssEsc(title)}（${isSorted?'現場セット用・サイズ順':'現場セット用'}）</h2>
        <span>対象：${people}名 ／ 出力日：${stamp}</span>
      </div>
      <table class="ss-print-table">
        <thead><tr>${headCols}</tr></thead>
        <tbody>${bodyRows}</tbody>
      </table>
    </div>
  `;
  return true;
}

function ssSyncPrintPreviewBar(){
  const asis=$('#ssprintmodeasis');
  const sorted=$('#ssprintmodesorted');
  if(asis)asis.setAttribute('aria-pressed',String(!ssPrintSorted));
  if(sorted)sorted.setAttribute('aria-pressed',String(ssPrintSorted));
  const copyBtn=$('#ss-sort-copy');
  const xlsxBtn=$('#ss-sort-xlsx');
  if(copyBtn)copyBtn.hidden=!ssPrintSorted;
  if(xlsxBtn)xlsxBtn.hidden=!ssPrintSorted;
}

function ssSetPrintPreviewMode(sorted){
  ssPrintSorted=!!sorted;
  if(!ssFillPrintArea(ssPrintSorted)){
    toast('印刷するデータがありません。');
    return;
  }
  if(ssPrintSorted)ssRenderSortedTable();
  ssSyncPrintPreviewBar();
}

function ssOpenPrintPreview(){
  if(!ssFillPrintArea(false)){
    toast('印刷するデータがありません。');
    return;
  }
  ssPrintSorted=false;
  ssPrintPreviewOpen=true;
  ssHideRowMenu();
  ssSyncPrintPreviewBar();
  const bar=$('#ssprintpreviewbar');
  if(bar)bar.hidden=false;
  document.body.classList.add('ss-previewing');
}

function ssClosePrintPreview(){
  ssPrintPreviewOpen=false;
  const bar=$('#ssprintpreviewbar');
  if(bar)bar.hidden=true;
  document.body.classList.remove('ss-previewing');
  document.body.classList.remove('printing-size-sheet');
}

function ssPrintFromPreview(){
  if(!ssFillPrintArea(ssPrintSorted)){
    toast('印刷するデータがありません。');
    return;
  }
  let styleEl=document.getElementById('ss-print-page-css');
  if(!styleEl){
    styleEl=document.createElement('style');
    styleEl.id='ss-print-page-css';
    document.head.append(styleEl);
  }
  styleEl.textContent='@page{size:A4 landscape;margin:10mm}';
  document.body.classList.add('printing-size-sheet');
  const cleanup=()=>{
    document.body.classList.remove('printing-size-sheet');
    window.removeEventListener('afterprint',cleanup);
  };
  window.addEventListener('afterprint',cleanup);
  window.print();
}

function ssPrint(opts){
  const isSorted=!!(opts&&opts.sorted);
  if(!ssFillPrintArea(isSorted)){
    toast('印刷するデータがありません。');
    return;
  }
  ssPrintFromPreview();
}

// 4面重ね裁断（カット＆スタック）順で宛名リストを組み立てる
// 1枚目〜最終枚目の左上→右上→左下→右下の各束が上から順になる配置
function ssBuildCutStackAddresses(rows,fallbackCustomer,requestLabel='入替分'){
  const fallback=ssNormSpace(fallbackCustomer||'').trim();
  const items=[];
  for(const r of (rows||[])){
    const customer=ssNormSpace(r.customer||'').trim();
    const department=ssNormSpace(r.department||'').trim();
    const management=ssNormSpace(r.managementNo||'').trim();
    const employee=ssNormSpace(r.name||'').trim();
    if(!customer&&!department&&!management&&!employee)continue;
    items.push({
      customer:customer||fallback,
      department,
      management,
      employee,
      request:requestLabel
    });
  }
  if(!items.length)return {count:0,pageCount:0,stacked:[]};
  const pageCount=Math.ceil(items.length/4);
  const stacked=[];
  for(let p=0;p<pageCount;p++){
    for(let slot=0;slot<4;slot++){
      const idx=slot*pageCount+p;
      stacked.push(idx<items.length?items[idx]:null);
    }
  }
  return {count:items.length,pageCount,stacked};
}

function ssPrintAddressLabels(){
  const filled=ssState.rows.filter(ssIsFilled);
  const {count,pageCount,stacked}=ssBuildCutStackAddresses(filled,ssState.customer,'入替分');
  if(!count){toast('宛名書きを作成するデータがありません。');return}
  if(typeof queuePrint!=='function'){
    toast('宛名書きの印刷機能を読み込めませんでした。画面を再読み込みしてください。');
    return;
  }
  queuePrint(stacked,true,true,true,false,'4',false);
  toast(`宛名書き（入替分）を${count}名分・${pageCount}枚（重ね裁断順）で開きました。`);
}

// --- 統合ネームラベル発行表（10列：顧客/形式/大/小/部署/区分/役職/ふりがな/氏名/番号/部数） ---
function ssSwitchTab(tab){
  ssActiveTab=tab==='label'?'label':'size';
  document.querySelectorAll('#sstabs .ss-tab').forEach(b=>{
    const on=b.dataset.sstab===ssActiveTab;
    b.classList.toggle('active',on);
    b.setAttribute('aria-selected',String(on));
  });
  const isSize=ssActiveTab==='size';
  const isLabel=ssActiveTab==='label';
  const sizeWrap=document.getElementById('sssizewrap');
  const statusEl=document.getElementById('ssstatus');
  const sortedView=document.getElementById('sssortedview');
  const lblView=document.getElementById('sslabelview');
  if(sizeWrap)sizeWrap.hidden=!isSize;
  if(statusEl)statusEl.hidden=!isSize;
  if(sortedView)sortedView.hidden=true;
  if(lblView)lblView.hidden=!isLabel;
  if(isLabel){
    ssClearSelection();
    ssRenderLabelProdChecks();
    ssBuildLabelRows();
    ssRenderLabelTable();
  }
}

function ssRenderLabelProdChecks(){
  const box=document.getElementById('ssl-prod-checks');
  if(!box)return;
  if(!ssLblState.selectedProds){
    ssLblState.selectedProds=new Set(ssState.products.map((_,i)=>i));
  }
  box.innerHTML='対象商品：'+ssState.products.map((p,i)=>{
    const chk=ssLblState.selectedProds.has(i)?'checked':'';
    return `<label><input type="checkbox" data-ssl-prod="${i}" ${chk}>${ssEsc(p||`商品${i+1}`)}</label>`;
  }).join('');
  box.querySelectorAll('input[data-ssl-prod]').forEach(el=>{
    el.onchange=()=>{
      const idx=Number(el.dataset.sslProd);
      if(el.checked)ssLblState.selectedProds.add(idx);
      else ssLblState.selectedProds.delete(idx);
      ssBuildLabelRows();
      ssRenderLabelTable();
    };
  });
  box.hidden=ssLblState.copiesMode==='fixed';
}

function ssCalcLabelCopies(row){
  if(ssLblState.copiesMode==='fixed'){
    return Math.max(1,Math.min(30,Math.round(Number(ssLblState.fixedCopies)||1)));
  }
  const sel=ssLblState.selectedProds||new Set(ssState.products.map((_,i)=>i));
  let sum=0;
  sel.forEach(pi=>{
    const v=Number(String((row.qtys||[])[pi]||'').replace(/[^\d.]/g,''));
    if(Number.isFinite(v)&&v>0)sum+=Math.round(v);
  });
  if(sum<=0)return 1;
  return Math.min(30,sum);
}

function ssBuildLabelRows(){
  const filled=ssState.rows.filter(ssIsFilled);
  const fallbackCust=ssNormSpace(ssState.customer||'').trim();
  ssLblState.selectedRows.clear();
  ssLblState.copiedRows.clear();
  ssLblState.lastCheckedRow=null;
  ssLblState.rows=filled.map(r=>{
    const baseCust=ssNormSpace(r.customer||'').trim()||fallbackCust;
    const customer=ssLblState.customer||baseCust;
    const dept=ssNormSpace(r.department||'').trim();
    const person=ssLblState.nameSource==='combined'
      ? ssCombine(r.managementNo,r.name)
      : ssNormSpace(r.name||'').trim();
    const number=ssLblState.numberSource==='employeeCode'
      ? ssNormSpace(r.employeeCode||'').trim()
      : ssLblState.numberSource==='managementNo'
        ? ssNormSpace(r.managementNo||'').trim()
        : '';
    return {
      customer,
      format:ssLblState.format,
      sizeMode:ssLblState.sizeMode||'小',
      department:dept,
      group:ssLblState.group,
      role:'',
      furigana:'',
      person,
      number,
      copies:ssCalcLabelCopies(r),
      _baseCust:baseCust
    };
  });
}

function ssApplyBulkToLabelRows(field,val,fallbackBase){
  for(const row of ssLblState.rows){
    row[field]=fallbackBase?(val||row._baseCust||''):val;
  }
  ssRenderLabelTable();
}

// 表示列定義（顧客列を除外し、氏名を見やすく左寄り・区分/役職/ふりがなを右端へ配置）
const SS_LABEL_VIEW_COLS=[
  {key:'format',label:'形式名',cls:'ssl-fmt',minPx:76,maxPx:480,pad:22},
  {key:'sizeMode',label:'大/小',cls:'ssl-sm',minPx:54,maxPx:72,pad:28},
  {key:'department',label:'部署',cls:'',minPx:54,maxPx:420,pad:22},
  {key:'person',label:'氏名',cls:'ssl-name',minPx:72,maxPx:420,pad:24,bold:true},
  {key:'number',label:'番号',cls:'',minPx:54,maxPx:320,pad:22},
  {key:'copies',label:'部数',cls:'ssl-cp',minPx:56,maxPx:76,pad:28,bold:true},
  {key:'group',label:'区分',cls:'',minPx:52,maxPx:320,pad:22},
  {key:'role',label:'役職',cls:'',minPx:52,maxPx:320,pad:22},
  {key:'furigana',label:'ふりがな',cls:'',minPx:68,maxPx:360,pad:22}
];

let ssMeasureCtx=null;
function ssTextWidthPx(str,bold,pad){
  const text=String(str||'');
  const extra=pad||22;
  if(!ssMeasureCtx){
    try{ssMeasureCtx=document.createElement('canvas').getContext('2d');}catch(_){}
  }
  if(ssMeasureCtx){
    ssMeasureCtx.font=`${bold?'700 ':'400 '}12.5px "BIZ UDPGothic","Yu Gothic UI","Meiryo",sans-serif`;
    return Math.ceil(ssMeasureCtx.measureText(text).width)+extra;
  }
  let units=0;
  for(const ch of text){
    units+=ch.charCodeAt(0)>0x7f?2:1;
  }
  return Math.ceil(units*(bold?7.4:7.0))+extra;
}

function ssCalcLabelColWidths(){
  return SS_LABEL_VIEW_COLS.map(col=>{
    let w=ssTextWidthPx(col.label,true,20);
    for(const r of ssLblState.rows){
      const val=r[col.key];
      if(val!=null&&val!==''){
        const vw=ssTextWidthPx(val,!!col.bold,col.pad);
        if(vw>w)w=vw;
      }
    }
    return Math.max(col.minPx,Math.min(col.maxPx,w));
  });
}

function ssFitLabelColWidths(){
  const cols=document.querySelectorAll('#sslabeltable col[data-lcol]');
  if(!cols.length)return;
  const widths=ssCalcLabelColWidths();
  cols.forEach((el,i)=>{
    if(widths[i]!=null)el.style.width=`${widths[i]}px`;
  });
}

function ssRenderLabelTable(){
  const tbl=document.getElementById('sslabeltable');
  if(!tbl)return;
  const widths=ssCalcLabelColWidths();
  const colgroup='<colgroup><col style="width:32px"><col style="width:38px">'
    +widths.map((w,i)=>`<col data-lcol="${i}" style="width:${w}px">`).join('')+'</colgroup>';
  const thead='<thead><tr><th class="ssl-chk-h"><input type="checkbox" id="ssl-chk-master" title="すべて選択 / 解除" aria-label="すべて選択"></th><th class="ssl-no">#</th>'
    +SS_LABEL_VIEW_COLS.map(c=>`<th>${ssEsc(c.label)}</th>`).join('')+'</tr></thead>';
  if(!ssLblState.rows.length){
    tbl.innerHTML=colgroup+thead+'<tbody><tr><td colspan="11" style="padding:14px;text-align:center;color:#5b6e61">サイズ表に入力データがありません。サイズ表タブで入力してから切り替えてください。</td></tr></tbody>';
    ssSyncLabelSelectionUi();
    return;
  }
  const tbody='<tbody>'+ssLblState.rows.map((r,i)=>{
    const sel=ssLblState.selectedRows.has(i);
    const copied=ssLblState.copiedRows.has(i);
    const cls=(sel?' ssl-selected':'')+(copied?' ssl-copied':'');
    return `
    <tr data-lr="${i}" class="${cls.trim()}">
      <td class="ssl-chk"><input type="checkbox" class="ssl-row-chk" data-lchk="${i}" ${sel?'checked':''} aria-label="${i+1}行目を選択"></td>
      <td class="ssl-no" title="${copied?'コピー済み':''}">${i+1}${copied?'✓':''}</td>
      <td class="ssl-fmt"><input type="text" data-lf="format" value="${ssEsc(r.format)}" placeholder="形式名"></td>
      <td class="ssl-sm"><select data-lf="sizeMode"><option value="小"${r.sizeMode==='小'?' selected':''}>小</option><option value="大"${r.sizeMode==='大'?' selected':''}>大</option></select></td>
      <td><input type="text" data-lf="department" value="${ssEsc(r.department)}"></td>
      <td class="ssl-name"><input type="text" data-lf="person" value="${ssEsc(r.person)}"></td>
      <td><input type="text" data-lf="number" value="${ssEsc(r.number)}"></td>
      <td class="ssl-cp"><input type="number" min="1" max="30" step="1" data-lf="copies" value="${ssEsc(r.copies)}"></td>
      <td><input type="text" data-lf="group" value="${ssEsc(r.group)}"></td>
      <td><input type="text" data-lf="role" value="${ssEsc(r.role)}"></td>
      <td><input type="text" data-lf="furigana" value="${ssEsc(r.furigana)}"></td>
    </tr>
  `}).join('')+'</tbody>';
  tbl.innerHTML=colgroup+thead+tbody;
  ssSyncLabelSelectionUi();
}

function ssSyncLabelSelectionUi(){
  const total=ssLblState.rows.length;
  const selCnt=ssLblState.selectedRows.size;
  const copyBtn=document.getElementById('ssl-copy');
  if(copyBtn){
    copyBtn.textContent=selCnt>0?`選択行をコピー（${selCnt}件）`:`全件コピー（${total}件）`;
  }
  const master=document.getElementById('ssl-chk-master');
  if(master){
    master.checked=total>0&&selCnt===total;
    master.indeterminate=selCnt>0&&selCnt<total;
  }
  document.querySelectorAll('#sslabeltable tbody tr[data-lr]').forEach(tr=>{
    const idx=Number(tr.dataset.lr);
    const sel=ssLblState.selectedRows.has(idx);
    const copied=ssLblState.copiedRows.has(idx);
    tr.classList.toggle('ssl-selected',sel);
    tr.classList.toggle('ssl-copied',copied);
    const chk=tr.querySelector('input.ssl-row-chk');
    if(chk)chk.checked=sel;
    const noTd=tr.querySelector('td.ssl-no');
    if(noTd){
      noTd.textContent=`${idx+1}${copied?'✓':''}`;
      noTd.title=copied?'コピー済み':'';
    }
  });
}

function ssOnLabelClick(e){
  const master=e.target.closest('#ssl-chk-master');
  if(master){
    if(master.checked)ssLblState.selectedRows=new Set(ssLblState.rows.map((_,i)=>i));
    else ssLblState.selectedRows.clear();
    ssSyncLabelSelectionUi();
    return;
  }
  const chk=e.target.closest('input.ssl-row-chk');
  if(!chk)return;
  const idx=Number(chk.dataset.lchk);
  if(e.shiftKey&&ssLblState.lastCheckedRow!=null){
    const a=Math.min(ssLblState.lastCheckedRow,idx);
    const b=Math.max(ssLblState.lastCheckedRow,idx);
    for(let i=a;i<=b;i++){
      if(chk.checked)ssLblState.selectedRows.add(i);
      else ssLblState.selectedRows.delete(i);
    }
  }else{
    if(chk.checked)ssLblState.selectedRows.add(idx);
    else ssLblState.selectedRows.delete(idx);
  }
  ssLblState.lastCheckedRow=idx;
  ssSyncLabelSelectionUi();
}

function ssSelectLabelRange(advance){
  const total=ssLblState.rows.length;
  if(!total){toast('選択できる行がありません。');return}
  const fromEl=document.getElementById('ssl-range-from');
  const toEl=document.getElementById('ssl-range-to');
  let from=Math.max(1,Math.round(Number(fromEl.value)||1));
  let to=Math.max(from,Math.round(Number(toEl.value)||from));
  const step=to-from+1;
  if(advance){
    from=to+1;
    if(from>total){toast('最終行まで到達しています。');return}
    to=Math.min(total,from+step-1);
    fromEl.value=String(from);
    toEl.value=String(to);
  }else{
    from=Math.min(total,from);
    to=Math.min(total,Math.max(from,to));
    fromEl.value=String(from);
    toEl.value=String(to);
  }
  ssLblState.selectedRows.clear();
  for(let i=from-1;i<=to-1;i++)ssLblState.selectedRows.add(i);
  ssLblState.lastCheckedRow=to-1;
  ssSyncLabelSelectionUi();
  const tr=document.querySelector(`#sslabeltable tbody tr[data-lr="${from-1}"]`);
  if(tr)tr.scrollIntoView({block:'nearest'});
}

function ssTargetLabelIndices(){
  if(ssLblState.selectedRows.size>0){
    return [...ssLblState.selectedRows].filter(i=>i>=0&&i<ssLblState.rows.length).sort((a,b)=>a-b);
  }
  return ssLblState.rows.map((_,i)=>i);
}

function ssOnLabelInput(e){
  const t=e.target;
  const tr=t.closest('tr[data-lr]');
  if(!tr||!t.dataset.lf)return;
  const idx=Number(tr.dataset.lr);
  const row=ssLblState.rows[idx];
  if(!row)return;
  const f=t.dataset.lf;
  row[f]=f==='copies'?Math.max(1,Math.min(30,Math.round(Number(t.value)||1))):ssNormSpace(t.value);
  ssFitLabelColWidths();
}

function ssLabelRowValues(r){
  // 統合ネームラベル仕様：形式名を統合ネームラベルの「顧客」列へ出力し、「形式」列は空欄（大/小で自動判定）
  return [
    r.format||'',
    '',
    r.sizeMode||'小',
    r.department||'',
    r.group||'',
    r.role||'',
    r.furigana||'',
    r.person||'',
    r.number||'',
    String(Math.max(1,Math.min(30,Math.round(Number(r.copies)||1))))
  ].map(v=>String(v).replace(/[\t\r\n]+/g,' ').trim());
}

async function ssCopyLabelTable(){
  const indices=ssTargetLabelIndices();
  if(!indices.length){toast('コピーするデータがありません。');return}
  const lines=[SS_LABEL_HEADERS.join('\t')];
  for(const i of indices){
    lines.push(ssLabelRowValues(ssLblState.rows[i]).join('\t'));
  }
  try{
    await navigator.clipboard.writeText(lines.join('\r\n'));
    indices.forEach(i=>ssLblState.copiedRows.add(i));
    ssSyncLabelSelectionUi();
    const rangeTxt=ssLblState.selectedRows.size>0?`${indices[0]+1}〜${indices[indices.length-1]+1}行付近・`:'全';
    toast(`統合ネームラベル用に ${rangeTxt}${indices.length}件 をコピーしました（「表を貼付登録」で貼り付けできます）。`);
  }catch(_){
    toast('クリップボードにコピーできませんでした。');
  }
}

function ssExportLabelCsv(){
  const indices=ssTargetLabelIndices();
  if(!indices.length){toast('出力するデータがありません。');return}
  const csvCell=v=>{
    const s=String(v??'');
    return /[",\r\n]/.test(s)?`"${s.replace(/"/g,'""')}"`:s;
  };
  const lines=[SS_LABEL_HEADERS.map(csvCell).join(',')];
  for(const i of indices){
    lines.push(ssLabelRowValues(ssLblState.rows[i]).map(csvCell).join(','));
  }
  const bom='\uFEFF';
  const blob=new Blob([bom+lines.join('\r\n')],{type:'text/csv;charset=utf-8'});
  const url=URL.createObjectURL(blob);
  const a=document.createElement('a');
  const safe=(($('#sstitle').value||'').trim()||'統合ネームラベル発行表').replace(/[\\/:*?"<>|]/g,'');
  a.href=url;
  a.download=`${safe}_統合ネームラベル.csv`;
  document.body.append(a);a.click();a.remove();
  setTimeout(()=>URL.revokeObjectURL(url),5000);
}

const SS_IMPORT_MAX_BYTES=8000000;
let ssImportState=null;

function ssShowDialog(dlg){
  if(!dlg)return;
  if(typeof dlg.showModal==='function')dlg.showModal();
  else dlg.setAttribute('open','');
}

function ssHideDialog(dlg){
  if(!dlg)return;
  if(typeof dlg.close==='function')dlg.close();
  else dlg.removeAttribute('open');
}

function ssEnsureImportDialog(){
  if(document.getElementById('ssimportdialog'))return;
  const dlg=document.createElement('dialog');
  dlg.id='ssimportdialog';
  dlg.innerHTML=`
    <div class="dialoghead">
      <h2>Excelから取り込む</h2>
      <button type="button" class="quiet" id="ssimportclose">閉じる ×</button>
    </div>
    <div class="ss-import-body">
      <div class="ss-import-fields">
        <label>シート名 <input type="text" id="ssimporttitle" maxlength="120"></label>
        <label>顧客名 <input type="text" id="ssimportcustomer" maxlength="100"></label>
        <label>拠点 <input type="text" id="ssimportsite" maxlength="100"></label>
        <label>シート <select id="ssimportsheet" aria-label="取り込むシート"></select></label>
        <label>見出し行 <input type="number" id="ssimportheader" min="1" max="200"></label>
      </div>
      <div id="ssimportmapwrap" hidden>
        <table id="ssimportmap"><thead><tr><th>列</th><th>見出し</th><th>割当</th></tr></thead><tbody></tbody></table>
      </div>
      <p id="ssimportsummary"></p>
      <p id="ssimporterror" role="alert"></p>
      <div class="ss-import-preview" id="ssimportpreview"></div>
      <div class="ss-import-actions">
        <button type="button" class="primary" id="ssimportsave">新しいサイズ表として保存</button>
      </div>
    </div>
  `;
  document.body.append(dlg);
  $('#ssimportclose').onclick=()=>{if(dlg.open||dlg.hasAttribute('open'))ssHideDialog(dlg)};
  $('#ssimportsave').onclick=ssSaveImportedSheet;
  $('#ssimportheader').onchange=()=>ssReloadImportPreview({headerRow:Number($('#ssimportheader').value)||1,resetMap:true});
  $('#ssimportsheet').onchange=()=>ssReloadImportPreview({sheet:Number($('#ssimportsheet').value)||0,resetMap:true,headerRow:0});
  $('#ssimporttitle').oninput=()=>{if(ssImportState)ssImportState.title=$('#ssimporttitle').value};
  $('#ssimportcustomer').oninput=()=>{if(ssImportState)ssImportState.customer=$('#ssimportcustomer').value};
  $('#ssimportsite').oninput=()=>{if(ssImportState)ssImportState.site=$('#ssimportsite').value};
}

function ssBytesToB64(bytes){
  let binary='';
  const chunk=0x8000;
  for(let i=0;i<bytes.length;i+=chunk){
    binary+=String.fromCharCode.apply(null,bytes.subarray(i,i+chunk));
  }
  return btoa(binary);
}

function ssReadFileBytes(file){
  return new Promise((resolve,reject)=>{
    const reader=new FileReader();
    reader.onerror=()=>reject(Error('ファイルを読めませんでした。'));
    reader.onload=()=>resolve(new Uint8Array(reader.result));
    reader.readAsArrayBuffer(file);
  });
}

function ssImportColLetter(idx){
  let n=idx+1,s='';
  while(n){const r=(n-1)%26;s=String.fromCharCode(65+r)+s;n=Math.floor((n-1)/26)}
  return s;
}

function ssCurrentImportMapping(){
  if(!ssImportState)return [];
  const rows=[...document.querySelectorAll('#ssimportmap tbody tr')];
  if(!rows.length)return ssImportState.mapping||[];
  return rows.map(tr=>{
    const idx=Number(tr.dataset.idx);
    const role=(tr.querySelector('select')||{}).value||'skip';
    const item={index:idx,role,header:(ssImportState.headers||[])[idx]||''};
    if(role==='product')item.productName=item.header||`商品${idx+1}`;
    return item;
  });
}

function ssRenderImportDialog(preview){
  ssEnsureImportDialog();
  const dlg=$('#ssimportdialog');
  $('#ssimporttitle').value=preview.title||ssImportState.title||'';
  $('#ssimportcustomer').value=preview.customer||ssImportState.customer||'';
  if($('#ssimportsite'))$('#ssimportsite').value=preview.site||'';
  $('#ssimportheader').value=String(preview.headerRow||1);
  $('#ssimportheader').max=String(Math.max(preview.maxRow||1,1));
  const sheetSel=$('#ssimportsheet');
  const sheets=preview.sheets||[];
  sheetSel.innerHTML=sheets.map((name,i)=>`<option value="${i}">${ssEsc(name||('シート'+(i+1)))}</option>`).join('');
  sheetSel.value=String(preview.sheetIndex||0);
  sheetSel.parentElement.hidden=sheets.length<2;
  const mapWrap=$('#ssimportmapwrap');
  const native=!!preview.native;
  mapWrap.hidden=native;
  const tbody=$('#ssimportmap tbody');
  const roles=preview.roles||[];
  tbody.innerHTML=(preview.mapping||[]).map(item=>{
    const opts=roles.map(r=>`<option value="${ssEsc(r.id)}"${r.id===item.role?' selected':''}>${ssEsc(r.label)}</option>`).join('');
    return `<tr data-idx="${item.index}"><td>${ssImportColLetter(item.index)}</td><td>${ssEsc(item.header||'')}</td><td><select aria-label="${ssImportColLetter(item.index)}列の割当">${opts}</select></td></tr>`;
  }).join('');
  tbody.querySelectorAll('select').forEach(sel=>{
    sel.onchange=()=>ssReloadImportPreview({mapping:ssCurrentImportMapping()});
  });
  const empty=(preview.emptyRows||[]);
  const unread=(preview.unreadCells||[]);
  const emptyTxt=empty.length?`空行 ${preview.emptyRowCount}（${empty.slice(0,20).join('・')}${empty.length>20?'…':''}行）`:'空行 0';
  const unreadTxt=unread.length?`読めなかったセル ${preview.unreadCount}（${unread.slice(0,12).map(u=>`${u.row}行${ssImportColLetter((u.col||1)-1)}`).join('・')}${unread.length>12?'…':''}）`:'読めなかったセル 0';
  $('#ssimportsummary').textContent=`${preview.rowCount||0}行 ／ 商品 ${preview.productCount||0}列 ／ ${emptyTxt} ／ ${unreadTxt}`;
  const err=preview.limitError||'';
  $('#ssimporterror').textContent=err;
  $('#ssimportsave').disabled=!!err||!(preview.rowCount>0)||!!(ssImportState&&ssImportState.saving);
  const heads=['行','部署','管理番号','氏名'].concat(preview.products||[]).concat(['社員番号']);
  const body=(preview.previewRows||[]).map(r=>{
    const sizes=(preview.products||[]).map((_,i)=>ssEsc(((r.items||[])[i]||'')+(((r.qtys||[])[i])?` / ${(r.qtys||[])[i]}`:'')));
    return `<tr><td>${r.row}</td><td>${ssEsc(r.department)}</td><td>${ssEsc(r.managementNo)}</td><td>${ssEsc(r.name)}</td>${sizes.map(s=>`<td>${s}</td>`).join('')}<td>${ssEsc(r.employeeCode)}</td></tr>`;
  }).join('');
  $('#ssimportpreview').innerHTML=`<table><thead><tr>${heads.map(h=>`<th>${ssEsc(h)}</th>`).join('')}</tr></thead><tbody>${body||'<tr><td colspan="8">取り込める行がありません。</td></tr>'}</tbody></table>`;
  if(!dlg.open)ssShowDialog(dlg);
}

async function ssReloadImportPreview(extra){
  if(!ssImportState||!ssImportState.fileB64)return;
  const seq=(ssImportState.previewSeq||0)+1;
  ssImportState.previewSeq=seq;
  const headerEl=$('#ssimportheader');
  const titleEl=$('#ssimporttitle');
  const customerEl=$('#ssimportcustomer');
  const siteEl=$('#ssimportsite');
  const sheetEl=$('#ssimportsheet');
  const payload={
    file:ssImportState.fileB64,
    filename:ssImportState.filename,
    headerRow:(extra&&Object.prototype.hasOwnProperty.call(extra,'headerRow'))?extra.headerRow:((headerEl?Number(headerEl.value):0)||ssImportState.headerRow)
  };
  if(extra&&Object.prototype.hasOwnProperty.call(extra,'sheet'))payload.sheet=extra.sheet;
  else if(!(extra&&extra.resetMap)&&sheetEl&&sheetEl.value!=='')payload.sheet=Number(sheetEl.value);
  if(!(extra&&extra.resetMap)){
    if(titleEl)payload.title=titleEl.value;
    if(customerEl)payload.customer=customerEl.value;
    if(siteEl)payload.site=siteEl.value;
  }
  if(!(extra&&extra.resetMap)){
    payload.mapping=(extra&&extra.mapping)||ssCurrentImportMapping();
  }
  try{
    const preview=await api('/api/size-sheets/import-preview',payload);
    if(!ssImportState||ssImportState.previewSeq!==seq)return;
    ssImportState.headerRow=preview.headerRow;
    ssImportState.mapping=preview.mapping;
    ssImportState.native=!!preview.native;
    ssImportState.sheetIndex=preview.sheetIndex;
    ssImportState.title=preview.title;
    ssImportState.customer=preview.customer;
    ssRenderImportDialog(preview);
  }catch(e){
    if(!ssImportState||ssImportState.previewSeq!==seq)return;
    ssEnsureImportDialog();
    $('#ssimporterror').textContent=e.message;
    const dlg=$('#ssimportdialog');
    if(dlg&&!dlg.open)ssShowDialog(dlg);
  }
}

async function ssOnImportFile(e){
  const file=e.target&&e.target.files&&e.target.files[0];
  if(!file)return;
  const name=String(file.name||'');
  if(!name.toLowerCase().endsWith('.xlsx')){toast('Excelファイル（.xlsx）を選んでください。');return}
  if(file.size>SS_IMPORT_MAX_BYTES){toast('ファイルが大きすぎます。');return}
  try{
    const bytes=await ssReadFileBytes(file);
    ssImportState={fileB64:ssBytesToB64(bytes),filename:name,title:'',customer:'',site:'',headerRow:0,mapping:null,sheetIndex:null,previewSeq:0,saving:false};
    const sheetEl=$('#ssimportsheet');
    if(sheetEl){sheetEl.innerHTML='';sheetEl.value=''}
    if($('#ssimportsite'))$('#ssimportsite').value='';
    if($('#ssimporttitle'))$('#ssimporttitle').value='';
    if($('#ssimportcustomer'))$('#ssimportcustomer').value='';
    await ssReloadImportPreview({resetMap:true,headerRow:0});
  }catch(err){toast(err.message)}
}

async function ssSaveImportedSheet(){
  if(!ssImportState||!ssImportState.fileB64||ssImportState.saving)return;
  if(ssState.dirty&&!confirm('保存していない変更があります。取り込んだ内容を新しいサイズ表として保存しますか？'))return;
  const title=($('#ssimporttitle').value||'').trim();
  if(!title){toast('シート名を入力してください。');$('#ssimporttitle').focus();return}
  const saveBtn=$('#ssimportsave');
  ssImportState.saving=true;
  if(saveBtn)saveBtn.disabled=true;
  try{
    const saved=await api('/api/size-sheets/import-save',{
      file:ssImportState.fileB64,
      filename:ssImportState.filename,
      sheet:$('#ssimportsheet')&&$('#ssimportsheet').value!==''?Number($('#ssimportsheet').value):ssImportState.sheetIndex,
      headerRow:Number($('#ssimportheader').value)||ssImportState.headerRow,
      mapping:ssImportState.native?undefined:ssCurrentImportMapping(),
      title,
      customer:($('#ssimportcustomer').value||'').trim(),
      site:($('#ssimportsite')&&$('#ssimportsite').value||'').trim()
    });
    const dlg=$('#ssimportdialog');
    if(dlg&&(dlg.open||dlg.hasAttribute('open')))ssHideDialog(dlg);
    ssImportState=null;
    ssState.id=saved.id;
    ssState.title=saved.title||'';
    ssState.customer=saved.customer||'';
    ssState.site=saved.site||'';
    ssState.products=saved.products&&saved.products.length?saved.products:['商品1','商品2','商品3'];
    ssState.rows=Array.isArray(saved.rows)?saved.rows:[];
    ssState.updatedAt=saved.updatedAt||'';
    ssState.updatedBy=saved.updatedBy||'';
    ssEnsureRows(Math.max(DEFAULT_ROWS,ssState.rows.length+20));
    ssState.dirty=false;
    ssClearHistory();
    await ssRefreshList();
    ssSyncControls();ssRenderTable();ssUpdateStatus();
    toast('新しいサイズ表として保存しました。');
  }catch(e){
    $('#ssimporterror').textContent=e.message;
    toast(e.message);
  }finally{
    if(ssImportState)ssImportState.saving=false;
    if(saveBtn&&ssImportState)saveBtn.disabled=false;
  }
}

ssMount();
})();
