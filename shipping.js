let shipShowAll=false;
let shipOffset=0, shipTotal=0, shipBusy=false, shipQueued=false, shipEditing=null, shipDirty=false, shipNames=[];
let shipItems=[];
const SHIPINFO_SCREEN='shipinfo';
/* 出荷情報一覧（shiplist）は顧客・契約管理①の組織を表示する。旧データ画面（shipinfo）だけ元の出荷情報を使う。 */
let shipEditBase=null;
function shipCanLegacy(){return typeof hasOwnerPower==='function'?hasOwnerPower():!!(currentUser&&(currentUser.role==='owner'||currentUser.manage))}
function shipIsOrgList(){return typeof view!=='undefined'&&view==='shiplist'}
function shipKind(){if(shipIsOrgList())return 'org';return shipCanLegacy()?'legacy':'legacy'}
function shipIsList(){return shipIsOrgList()}
function shipIsContract(){return false}
function shipBase(){return shipIsOrgList()?'/api/shipment-org':'/api/shipments'}
function shipLabel(){return shipIsOrgList()?'出荷情報一覧':'出荷情報（旧データ）'}
function paintShipSwitch(){const bar=$('#shipkindbar');if(bar)bar.remove()}
const SHIP_COLS=[['customer','顧客名',''],['contractType','契約形態','ct'],['method','出荷方法','x n'],['pack','出荷形態','x n'],['markPack','出荷形態(マーク)','x n'],['weekday','集配曜日',''],['timeBand','集配時間','x n'],['car','集配号車',''],['manager','管理担当',''],['sales','営業担当',''],['contractStart','契約開始','x n'],['contractEnd','契約終了','x n']];
const SHIP_ORG_COLS=[['customer','顧客名'],['weekday','集配曜日'],['timeBand','集配時間'],['car','集配号車'],['manager','管理担当'],['sales','営業担当']];
const SHIP_CONTRACT_HIDDEN=['method','pack','markPack','weekday','timeBand','car','contractStart','contractEnd'];
function shipColClass(flags){return flags.split(' ').filter(Boolean).map(f=>f==='x'?'ship-extra':f==='n'?'ship-nc':'ship-ct').join(' ')}
const SHIP_LIST_HIDDEN=['method','pack','markPack','contractStart','contractEnd','contractType'];
function syncShipFields(){paintShipSwitch();const org=shipIsOrgList();const tr=$('#shipinfodesk thead tr');if(tr)tr.innerHTML=(org?SHIP_ORG_COLS.map(([key,name])=>`<th>${name}</th>`):SHIP_COLS.map(([key,name,flags])=>`<th class="${shipColClass(flags)}">${name}</th>`)).join('')+(org?'':'<th></th>');const form=$('#shipinfoform');if(form&&!form.elements.contractType){const label=document.createElement('label');label.innerHTML='契約形態<input name="contractType" maxlength="50" autocomplete="off">';form.elements.customer.closest('label').after(label)}document.querySelectorAll('#shipinfoform [name]').forEach(el=>{const label=el.closest('label');if(!label)return;label.classList.toggle('ship-extra',org&&SHIP_LIST_HIDDEN.includes(el.name));label.classList.toggle('ship-nc',false);label.classList.toggle('ship-ct',el.name==='contractType'&&!org)});for(const el of [$('#shipinfodesk'),$('#shipinfoview')]){el?.classList.toggle('ship-list-mode',org);el?.classList.toggle('ship-contract-mode',false);el?.classList.toggle('ship-org-mode',org)}const note=$('#shipinfodesk .list-note');if(note)note.hidden=org;const bar=$('#shipbarcodesearch');if(bar)bar.hidden=!org}
function shipOnPage(){return typeof view!=='undefined'&&(view==='shipinfo'||view==='shiplist')}
const shipLists={method:['自社便','福山・佐川','地方便(オリコン)','佐川指定','ヤマト指定'],pack:['たたみ包装','ハンガー'],weekday:['月・木','火・金','水・土','月・水・金','火・木・土','月曜日','火曜日','水曜日','木曜日','金曜日','土曜日','毎日','月1回','月2回','TEL'],timeBand:[...'56789'.split(''),10,11,12,13,14,15,16].map(h=>`${h}:00～${Number(h)+1}:00`),car:['1号車','2号車','3号車','4・8号車','5号車','6号車','7号車','9号車(アドバンス)','10号車','11号車(アドバンス)','12号車'],manager:['森末支店長','横内課長','横内次長','山田課長','河口係長','藤浪係長','藤澤代理','田中(本社)','藤本','安藤','田中(発寒支店)','小野寺','大島','大本','菅沼']};
shipLists.sales=shipLists.manager;shipLists.markPack=shipLists.pack;
function shipCell(value){return esc(value)||'—'}
function paintShipClear(){const input=$('#shipinfocustomer');const btn=input.parentElement.querySelector('.placementclear');btn.hidden=!input.value}
function hideShipChoices(){const box=$('#shipinfosearch .placementpicks');if(box)box.hidden=true}
function showShipChoices(){const input=$('#shipinfocustomer');const box=input.parentElement.querySelector('.placementpicks');const q=input.value.trim();const rows=q?shipNames.filter(name=>name.includes(q)):shipNames.slice();box.innerHTML=rows.length?rows.map(name=>`<button type="button" class="placementpick">${esc(name)}</button>`).join(''):'<p class="placementpickempty">該当する名前はありません。</p>';box.hidden=false}
function fillShipSelect(select, names, current){const values=['',...names];if(current&&!values.includes(current))values.push(current);select.innerHTML=values.map(name=>`<option value="${esc(name)}">${name?esc(name):'選択してください'}</option>`).join('');select.value=current||''}
function paintShipRow(row, item){row.dataset.id=String(item.id);if(shipIsOrgList()){row.innerHTML=SHIP_ORG_COLS.map(([key])=>`<td>${key==='customer'?`<span class="dm-primary">${shipCell(item.customer)}</span>`:shipCell(item[key])}</td>`).join('');return}row.innerHTML=SHIP_COLS.map(([key,_name,flags])=>`<td class="${shipColClass(flags)}">${key==='customer'?`<span class="dm-primary">${shipCell(item.customer)}</span>`:shipCell(item[key])}</td>`).join('')+`<td><button type="button" class="quiet shipopen" data-id="${item.id}">開く</button></td>`;row.querySelector('button').onclick=()=>openShipment(item)}
function shipGridCard(item){
  if(shipIsOrgList())return `<article class="dm-card" data-id="${item.id}"><div class="dm-primary">${shipCell(item.customer)}</div><div class="dm-meta"><span>${shipCell(item.weekday)}</span><span>${shipCell(item.car)}</span><span>${shipCell(item.manager)}</span><span>${shipCell(item.sales)}</span></div></article>`;
  return `<article class="dm-card" data-id="${item.id}"><div class="dm-primary">${shipCell(item.customer)}</div><div class="dm-meta"><span>${shipCell(item.method)}</span><span>${shipCell(item.pack)}</span><span>${shipCell(item.weekday)}</span><span>${shipCell(item.timeBand)}</span></div><div class="dm-secondary">${shipCell(item.car)}　${shipCell(item.manager)}　${shipCell(item.sales)}</div><div class="dm-secondary">契約 ${shipCell(item.contractStart)} ～ ${shipCell(item.contractEnd)}</div><div class="dm-actions"><button type="button" class="quiet shipopen" data-id="${item.id}">開く</button></div></article>`;
}
function ensureShipDisplayBar(){
  const stage=$('#shipinfoliststage');
  if(!stage||typeof DisplayMode==='undefined')return;
  const toolbar=$('#shipinfosearch');
  DisplayMode.mount(stage,SHIPINFO_SCREEN,async(mode)=>{
    await DisplayMode.set(SHIPINFO_SCREEN,mode,(id,m)=>api('/api/display-modes',{screenId:id,mode:m}));
    paintShipList();
  },toolbar);
}
function paintShipList(){
  ensureShipDisplayBar();syncShipFields();
  const mode=typeof DisplayMode!=='undefined'?DisplayMode.get(SHIPINFO_SCREEN):'standard';
  const stage=$('#shipinfoliststage');
  const body=$('#shipinfobody');
  const grid=$('#shipinfolistgrid');
  if(!body)return;
  body.innerHTML='';
  if(!shipItems.length){
    if(grid){grid.innerHTML='<div class="dm-empty">該当する出荷情報はありません。</div>';grid.hidden=mode!=='grid'}
    if(stage&&typeof DisplayMode!=='undefined')DisplayMode.apply(stage,SHIPINFO_SCREEN);
    return;
  }
  for(const item of shipItems){
    const row=document.createElement('tr');
    paintShipRow(row,item);
    body.append(row);
  }
  if(grid){
    grid.innerHTML=shipItems.map(shipGridCard).join('');
    grid.querySelectorAll('.shipopen').forEach(b=>b.onclick=()=>{
      const item=shipItems.find(x=>String(x.id)===String(b.dataset.id));
      if(item)openShipment(item);
    });
    grid.hidden=mode!=='grid';
  }
  if(stage&&typeof DisplayMode!=='undefined')DisplayMode.apply(stage,SHIPINFO_SCREEN);
}
async function loadShipments(reset){if(shipBusy){if(reset)shipQueued=true;return}shipBusy=true;const base=shipBase();if(reset){shipOffset=0;shipItems=[];$('#shipinfobody').innerHTML='';const g=$('#shipinfolistgrid');if(g)g.innerHTML=''}$('#shipinfostatus').textContent='読み込んでいます。';try{if(typeof ensureDisplayModes==='function')await ensureDisplayModes().catch(()=>{});if(reset){const data=await api(base+'/options');shipNames=data.customers||[];if(data.methods)shipLists.method=data.methods;if(data.packs){shipLists.pack=data.packs;shipLists.markPack=data.packs}if(data.weekdays)shipLists.weekday=data.weekdays;if(data.times)shipLists.timeBand=data.times;if(data.cars)shipLists.car=data.cars;if(data.people){shipLists.manager=data.people;shipLists.sales=data.people}paintShipClear()}let data=await api(base+'?'+new URLSearchParams({customer:$('#shipinfocustomer').value.trim(),offset:String(shipOffset)}));if(shipShowAll){const query=new URLSearchParams({customer:$('#shipinfocustomer').value.trim()});const items=[...data.items];while(items.length<data.total){if(shipQueued)return;query.set('offset',String(items.length));const next=await api(base+'?'+query);if(!next.items.length)break;items.push(...next.items);data.total=next.total;$('#shipinfostatus').textContent=`読み込み中 ${items.length} / ${data.total} 件`;}data.items=items;}if(shipQueued||base!==shipBase())return;shipTotal=data.total;if(!data.items.length&&shipOffset===0){shipItems=[];paintShipList();$('#shipinfostatus').textContent='該当する出荷情報はありません。';$('#shipinfomore').hidden=true;shipBusy=false;return}if(reset)shipItems=data.items.slice();else shipItems=shipItems.concat(data.items);shipOffset=shipItems.length;paintShipList();$('#shipinfostatus').textContent=`${Math.min(shipOffset,shipTotal)} / ${shipTotal} 件`;$('#shipinfomore').hidden=shipOffset>=shipTotal}catch(e){$('#shipinfostatus').textContent=e.message||'読み込めませんでした。'}finally{shipBusy=false;$('#shipinfoexport').hidden=!shipOnPage();$('#shipinfoimport').hidden=shipIsOrgList()||!shipOnPage()||!(typeof hasOwnerPower==='function'?hasOwnerPower():currentUser?.role==='owner');$('#shipinfonew').hidden=shipIsOrgList()||!shipOnPage()||!(typeof hasOwnerPower==='function'?hasOwnerPower():currentUser?.role==='owner');if(shipQueued){shipQueued=false;loadShipments(true)}}}
function shipPayload(form){const v=name=>form.elements[name].value;return {customer:v('customer'),method:v('method'),pack:v('pack'),markPack:v('markPack'),weekday:v('weekday'),timeBand:v('timeBand'),car:v('car'),manager:v('manager'),sales:v('sales'),contractStart:v('contractStart'),contractEnd:v('contractEnd'),...(shipEditBase==='/api/shipment-contract'?{contractType:v('contractType')}:{})}}
function openShipment(item){if(shipIsOrgList())return;shipEditing=item||null;shipEditBase=shipBase();syncShipFields();shipDirty=false;$('#shipinfoerror').textContent='';const form=$('#shipinfoform');const owner=typeof hasOwnerPower==='function'?hasOwnerPower():currentUser?.role==='owner';$('#shipinfonumber').textContent=item?'登録番号 '+(item.number??''):'新規';$('#shipinfotitle').textContent=owner?(item?shipLabel():shipLabel()+'を登録'):(item?.customer||shipLabel());form.elements.customer.value=item?.customer||'';form.elements.contractType.value=item?.contractType||'';for(const name of ['method','pack','markPack','weekday','timeBand','car','manager','sales']){const key=name==='markPack'?'markPack':name==='timeBand'?'timeBand':name;fillShipSelect(form.elements[name], shipLists[name]||[], item?.[key]||'')}form.elements.contractStart.value=item?.contractStart||'';form.elements.contractEnd.value=item?.contractEnd||'';[...form.elements].forEach(el=>{if(el.name)el.disabled=!owner});$('#shipinfosave').hidden=!owner;$('#shipinfosave').disabled=false;if(!$('#shipinfoview').open)$('#shipinfoview').showModal()}
function closeShipment(){if(shipDirty&&!confirm('保存していない内容を破棄して閉じますか？'))return;shipDirty=false;$('#shipinfoview').close()}
$('#shipinfosearch').onsubmit=e=>{e.preventDefault();hideShipChoices();loadShipments(true)};
$('#shipinfocustomer').addEventListener('focus',showShipChoices);
$('#shipinfocustomer').addEventListener('input',()=>{paintShipClear();showShipChoices();if(!$('#shipinfocustomer').value.trim())loadShipments(true)});
$('#shipinfosearch .placementclear').onclick=()=>{$('#shipinfocustomer').value='';paintShipClear();showShipChoices();$('#shipinfocustomer').focus();loadShipments(true)};
$('#shipinfosearch .placementpicks').addEventListener('mousedown',e=>{const pick=e.target.closest('.placementpick');if(!pick)return;e.preventDefault();$('#shipinfocustomer').value=pick.textContent;paintShipClear();hideShipChoices();loadShipments(true)});
document.addEventListener('mousedown',e=>{if(!e.target.closest('.shipinfofind'))hideShipChoices()});
$('#shipinfomore').onclick=()=>loadShipments(false);
$('#shipinfonew').onclick=()=>{if(shipIsOrgList())return;openShipment(null)};
$('#shipinfoexport').onclick=async()=>{try{const r=await fetch(shipBase()+'/xlsx');if(!r.ok){const d=await r.json();throw Error(d.error||'書き出せませんでした。')}const url=URL.createObjectURL(await r.blob());const a=document.createElement('a');a.href=url;a.download=shipLabel()+'.xlsx';a.click();setTimeout(()=>URL.revokeObjectURL(url),10000)}catch(e){$('#shipinfostatus').textContent=e.message||'書き出せませんでした。'}};
$('#shipinfoimport').onclick=()=>{$('#shipinfofile').value='';$('#shipinfofile').click()};
$('#shipinfofile').onchange=async()=>{const file=$('#shipinfofile').files&&$('#shipinfofile').files[0];$('#shipinfofile').value='';if(!file)return;if(!/\.xlsx$/i.test(file.name)||file.name.startsWith('~$')){$('#shipinfostatus').textContent='Excelファイル（.xlsx）を選んでください。';return}if(file.size>8000000){$('#shipinfostatus').textContent='ファイルが大きすぎます。';return}const base=shipBase(),label=shipLabel();if(!confirm(label+'にExcelの内容を取り込みます。'+(base==='/api/shipment-contract'?'読むのは 取引先・契約形態・管理担当・営業担当 だけです。登録番号がある行は上書き、空欄の行は 顧客名＋契約形態 が同じ行を上書き、なければ追加です。':'登録番号がある行は上書き、空欄の行は追加です。')+'ファイルにない行は残り、削除はしません。'))return;$('#shipinfoimport').disabled=true;$('#shipinfostatus').textContent='取り込んでいます。';try{const bytes=new Uint8Array(await file.arrayBuffer());let binary='';for(let i=0;i<bytes.length;i+=0x8000)binary+=String.fromCharCode(...bytes.subarray(i,i+0x8000));let result=await api(base+'/import',{filename:file.name,data:btoa(binary)});if(result.needsConfirm){if(!confirm(`シート「${result.sheet}」に次の列が見つかりません：${result.missing.join('、')}\nこの列は空欄のまま取り込みます。続けますか？`)){$('#shipinfostatus').textContent='取り込みをやめました。';return}result=await api(base+'/import',{filename:file.name,data:btoa(binary),allowMissing:true})}toast(`${label}に取り込みました${result.master?'（顧客マスタ）':''}${result.sheet?`（シート「${result.sheet}」）`:''}。追加 ${result.created}件、修正 ${result.updated}件、変更なし ${result.unchanged}件${result.duplicates?`、ファイル内の同じ行 ${result.duplicates}件`:''}${result.skipped?`、顧客名なしで飛ばした行 ${result.skipped}件`:''}${result.unknownFlags?`、集配曜日フラグが読めず空欄 ${result.unknownFlags}件`:''}`);await loadShipments(true)}catch(e){$('#shipinfostatus').textContent=e.message||'取り込めませんでした。'}finally{$('#shipinfoimport').disabled=false}};
$('#shipinfoclose').onclick=closeShipment;
$('#shipinfoview').addEventListener('cancel',e=>{e.preventDefault();closeShipment()});
$('#shipinfoform').addEventListener('input',()=>{shipDirty=true});
$('#shipinfoform').onsubmit=async e=>{e.preventDefault();if(shipIsOrgList()||!(typeof hasOwnerPower==='function'?hasOwnerPower():currentUser?.role==='owner')||$('#shipinfosave').disabled)return;const form=$('#shipinfoform');const body=shipPayload(form);const base=shipEditBase||shipBase();if(!body.customer.trim()){$('#shipinfoerror').textContent='顧客を入力してください。';return}$('#shipinfosave').disabled=true;$('#shipinfoerror').textContent='';try{let saved;if(shipEditing){body.id=shipEditing.id;body.version=shipEditing.version;saved=await api(base+'/save',body)}else saved=await api(base,body);shipDirty=false;if(shipEditing){const idx=shipItems.findIndex(x=>x.id===saved.id);if(idx>=0)shipItems[idx]=saved;paintShipList();openShipment(saved);toast('出荷情報を修正しました。')}else{$('#shipinfoview').close();toast('出荷情報を登録しました。');await loadShipments(true)}}catch(err){$('#shipinfoerror').textContent=err.message}finally{$('#shipinfosave').disabled=false}};

const shipAllButton=document.createElement('button');
shipAllButton.type='button';
shipAllButton.id='shipshowall';
shipAllButton.className='quiet';
shipAllButton.textContent='全件表示';
shipAllButton.setAttribute('aria-pressed','false');
$('#shipinfosearch').append(shipAllButton);
shipAllButton.onclick=()=>{shipShowAll=!shipShowAll;shipAllButton.textContent=shipShowAll?'通常表示に戻す':'全件表示';shipAllButton.setAttribute('aria-pressed',String(shipShowAll));loadShipments(true);};

function shipBarcodeDaysHtml(days, today, todayOn){
  if(!days||!days.length)return '<span class="shipbarcodeday">未登録</span>';
  return days.map(d=>`<span class="shipbarcodeday${d===today&&todayOn?' is-today':''}">${esc(d)}</span>`).join('');
}
function shipBarcodeSitesHtml(sites, today){
  return (sites||[]).map(s=>`<div class="shipbarcodesite"><b>${esc(s.name||'')}</b><div class="shipbarcodedays">${shipBarcodeDaysHtml(s.collectionDays, today, s.todayIsCollectionDay)}</div></div>`).join('');
}
function closeShipBarcode(){const dlg=$('#shipbarcodeview');if(dlg?.open)dlg.close()}
function openShipBarcode(data){
  const dlg=$('#shipbarcodeview');
  if(!dlg)return;
  $('#shipbarcodeserror').textContent='';
  if(!data||!data.found){
    $('#shipbarcodetitle').textContent='バーコード集配確認';
    $('#shipbarcodebody').innerHTML='<p id="shipbarcodemiss">見つかりません</p>';
  }else{
    $('#shipbarcodetitle').textContent=data.customer||'バーコード集配確認';
    const time=data.timeBand?`<div><dt>集配時間</dt><dd>${esc(data.timeBand)}</dd></div>`:'';
    const car=data.car?`<div><dt>集配号車</dt><dd>${esc(data.car)}</dd></div>`:'';
    const days=data.sites&&data.sites.length?shipBarcodeSitesHtml(data.sites, data.today):shipBarcodeDaysHtml(data.collectionDays,data.today,data.todayIsCollectionDay);
    $('#shipbarcodebody').innerHTML=`<dl class="shipbarcodefacts"><div><dt>顧客・拠点</dt><dd>${esc(data.customer||'')}</dd></div><div><dt>集配曜日</dt><dd class="shipbarcodedays">${days}</dd></div>${time}${car}<div><dt>管理担当</dt><dd>${esc(data.manager)||'—'}</dd></div></dl>`;
  }
  if(!dlg.open)dlg.showModal();
}
async function runShipBarcode(){
  const input=$('#shipbarcode');
  if(!input)return;
  const code=input.value.trim();
  if(!code)return;
  try{
    const data=await api('/api/shipment-org/barcode?'+new URLSearchParams({code}));
    openShipBarcode(data);
  }catch(e){
    openShipBarcode({found:false});
    if($('#shipbarcodemiss'))$('#shipbarcodemiss').textContent=e.message==='見つかりません'?'見つかりません':(e.message||'見つかりません');
  }
  input.select();
}
if($('#shipbarcodesearch')){
  $('#shipbarcodesearch').onsubmit=e=>{e.preventDefault();runShipBarcode()};
  $('#shipbarcodeclose')?.addEventListener('click',closeShipBarcode);
  $('#shipbarcodeview')?.addEventListener('cancel',e=>{e.preventDefault();closeShipBarcode()});
}
