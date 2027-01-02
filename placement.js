let placementShowAll=false;
let placementOffset=0, placementTotal=0, placementBusy=false, placementQueued=false, placementEditing=null, placementDirty=false;
const placementChoices={customer:[],part:[]};
function placementUrl(id, kind){return '/api/placements/'+id+'/'+kind}
function paintPlacementClear(input){const btn=input.parentElement.querySelector('.placementclear');if(btn)btn.hidden=!input.value}
function hidePlacementChoices(){document.querySelectorAll('.placementpicks').forEach(el=>{el.hidden=true})}
function showPlacementChoices(input, names){const box=input.parentElement.querySelector('.placementpicks');const q=input.value.trim();if(!q&&!names.length){box.hidden=true;box.innerHTML='';return}const rows=q?names.filter(name=>name.includes(q)):names.slice();box.innerHTML=rows.length?rows.map(name=>`<button type="button" class="placementpick">${esc(name)}</button>`).join(''):'<p class="placementpickempty">該当する名前はありません。</p>';box.hidden=false}
function bindPlacementFind(inputId, key){const input=$('#'+inputId);const box=input.parentElement.querySelector('.placementpicks');input.addEventListener('focus',()=>showPlacementChoices(input,placementChoices[key]));input.addEventListener('input',()=>{paintPlacementClear(input);showPlacementChoices(input,placementChoices[key]);if(!input.value.trim())loadPlacements(true)});input.parentElement.querySelector('.placementclear').onclick=()=>{input.value='';paintPlacementClear(input);showPlacementChoices(input,placementChoices[key]);input.focus();loadPlacements(true)};box.addEventListener('mousedown',e=>{const pick=e.target.closest('.placementpick');if(!pick)return;e.preventDefault();input.value=pick.textContent;paintPlacementClear(input);hidePlacementChoices();loadPlacements(true)});input.addEventListener('keydown',e=>{if(e.key==='Escape'){hidePlacementChoices();return}if(box.hidden)return;const buttons=[...box.querySelectorAll('.placementpick')];if(!buttons.length)return;const current=buttons.findIndex(b=>b.classList.contains('active'));if(e.key==='ArrowDown'||e.key==='ArrowUp'){e.preventDefault();const pick=buttons[(current+(e.key==='ArrowDown'?1:-1)+buttons.length)%buttons.length];buttons.forEach(b=>b.classList.remove('active'));pick.classList.add('active');pick.scrollIntoView({block:'nearest'})}else if(e.key==='Enter'&&current>=0){e.preventDefault();input.value=buttons[current].textContent;paintPlacementClear(input);hidePlacementChoices();loadPlacements(true)}})}
async function placementOptions(){const data=await api('/api/placements/options');const fillList=(id,rows)=>{const list=$('#'+id);if(!list)return;list.innerHTML=rows.map(name=>`<option value="${esc(name)}"></option>`).join('')};placementChoices.customer=data.customers||[];placementChoices.part=data.parts||[];fillList('placementcustomers',placementChoices.customer);fillList('placementparts',placementChoices.part);paintPlacementClear($('#placementcustomer'));const customerInput=$('#placementcustomer');const customerBox=customerInput.parentElement.querySelector('.placementpicks');if(customerBox&&!customerBox.hidden)showPlacementChoices(customerInput,placementChoices.customer)}
function placementQuery(){return new URLSearchParams({customer:$('#placementcustomer').value.trim(),offset:String(placementOffset)})}
async function loadPlacements(reset){if(placementBusy){if(reset)placementQueued=true;return}placementBusy=true;if(reset){placementOffset=0;$('#placementgrid').innerHTML=''}$('#placementstatus').textContent='読み込んでいます。';try{if(reset)await placementOptions();let data=await api('/api/placements?'+placementQuery());if(placementShowAll){const query=new URLSearchParams(placementQuery());const items=[...data.items];while(items.length<data.total){if(placementQueued)return;query.set('offset',String(items.length));const next=await api('/api/placements?'+query);if(!next.items.length)break;items.push(...next.items);data.total=next.total;$('#placementstatus').textContent=`読み込み中 ${items.length} / ${data.total} 件`;}data.items=items;}if(placementQueued)return;placementTotal=data.total;const grid=$('#placementgrid');if(!data.items.length&&placementOffset===0){$('#placementstatus').textContent='該当する貼付け位置はありません。';$('#placementmore').hidden=true;placementBusy=false;return}for(const item of data.items){const card=document.createElement('article');paintPlacementCard(card,item);grid.append(card)}placementOffset+=data.items.length;$('#placementstatus').textContent=`${Math.min(placementOffset,placementTotal)} / ${placementTotal} 件`;$('#placementmore').hidden=placementOffset>=placementTotal;$('#placementnew').hidden=view!=='placement'||(!(typeof hasOwnerPower==='function'?hasOwnerPower():currentUser?.role==='owner')&&!['floor2','floor3'].includes(currentUser?.role))}catch(e){$('#placementstatus').textContent=e.message||'読み込めませんでした。'}finally{placementBusy=false;if(placementQueued){placementQueued=false;loadPlacements(true)}}}
let placementPreviewUrl='';
function clearPlacementPreview(){if(placementPreviewUrl){URL.revokeObjectURL(placementPreviewUrl);placementPreviewUrl=''}}
function paintPlacementCard(card,item){
  card.className='placementcard';
  card.dataset.id=String(item.id);
  const thumb=item.hasImage
    ?`<img loading="lazy" decoding="async" src="${placementUrl(item.id,'thumb')}?v=${item.version||1}" alt="">`
    :`<span class="placementmiss">画像が見つかりません</span>`;
  const printBtn=item.hasImage
    ?`<button type="button" class="quiet placementcardprint">印刷</button>`
    :`<button type="button" class="quiet placementcardprint" disabled title="画像がないため印刷できません">印刷</button>`;
  const editBtn=canEditPlacement()
    ?(item.hasImage
      ?`<button type="button" class="quiet placementcardedit">編集</button>`
      :`<button type="button" class="quiet placementcardedit" disabled title="画像がないため編集できません">編集</button>`)
    :'';
  card.innerHTML=`<button type="button" class="placementcardopen">${thumb}<b>${esc(item.customer)||'—'}</b><span>${esc(item.part)||'—'}</span></button><div class="placementcardactions">${printBtn}${editBtn}</div>`;
  card.querySelector('.placementcardopen').onclick=()=>openPlacement(item);
  card.querySelector('.placementcardprint').onclick=e=>{e.stopPropagation();if(item.hasImage)openPlacementPrint(item)};
  card.querySelector('.placementcardedit')?.addEventListener('click',e=>{e.stopPropagation();if(item.hasImage)openPlacementEditor(item)});
}
let placementTurns = 0;

function sizePlacementPhoto(stage, img, zoom) {
  if (!img.naturalWidth || !stage.offsetWidth || !stage.offsetHeight) return;
  const fit = Math.min(stage.offsetWidth / img.naturalWidth, stage.offsetHeight / img.naturalHeight);
  const width = Math.max(1, Math.round(img.naturalWidth * fit * zoom / 100));
  const height = width * img.naturalHeight / img.naturalWidth;
  const sideways = placementTurns % 2 !== 0;
  // Keep the zoom scale and give the rotated image its own scrollable footprint.
  img.parentElement.style.width = `${sideways ? height : width}px`;
  img.parentElement.style.height = `${sideways ? width : height}px`;
  img.style.width = `${width}px`;
  img.style.transform = `translate(-50%, -50%) rotate(${placementTurns * 90}deg)`;
}

function applyPlacementZoom() {
  sizePlacementPhoto(document.querySelector('.placementstage'), $('#placementfull'), Number($('#placementzoom').value));
}

function rotatePlacementPhoto(event) {
  const button = event.target.closest('[data-placement-turn]');
  if (!button) return;
  placementTurns = (placementTurns + Number(button.dataset.placementTurn) + 4) % 4;
  applyPlacementZoom();
  if (placementImageView.open) zoomPlacementImage();
}

// A separate image viewer keeps unsaved placement fields intact.
const placementImageView=document.createElement('dialog');
placementImageView.id='placementimageview';
placementImageView.innerHTML='<div class="placementimagebar"><span>貼付け位置の画像</span><div class="placementimageactions"><span class="placementrotate" role="group" aria-label="画像の回転"><button type="button" data-placement-turn="-1">左回転</button><button type="button" data-placement-turn="1">右回転</button></span><button type="button" id="placementimageclose" autofocus>閉じる ×</button></div></div><div class="placementimagestage"><div class="placementframe"><div class="placementphoto"><img alt="貼付け位置"></div></div></div><label>拡大 <input type="range" min="100" max="240" value="100" aria-label="全画面画像の拡大率"></label>';
document.body.append(placementImageView);
const placementImageZoom=placementImageView.querySelector('input');
function zoomPlacementImage() {
  const stage = placementImageView.querySelector('.placementimagestage');
  sizePlacementPhoto(stage, stage.querySelector('img'), Number(placementImageZoom.value));
  if (placementImageZoom.value === '100') {
    stage.scrollTop = 0;
    stage.scrollLeft = 0;
  }
}
async function closePlacementImage(){if(document.fullscreenElement===placementImageView)await document.exitFullscreen().catch(()=>{});placementImageView.close()}
placementImageView.querySelector('#placementimageclose').onclick=closePlacementImage;
placementImageView.querySelector('.placementrotate').addEventListener('click', rotatePlacementPhoto);
$('#placementviewrotate').addEventListener('click', rotatePlacementPhoto);
placementImageView.addEventListener('cancel',e=>{e.preventDefault();closePlacementImage()});
placementImageZoom.oninput=zoomPlacementImage;
placementImageView.querySelector('img').onload=zoomPlacementImage;
document.addEventListener('fullscreenchange',()=>{if(placementImageView.open)requestAnimationFrame(zoomPlacementImage)});
window.addEventListener('resize',()=>{if(placementImageView.open)zoomPlacementImage();if($('#placementview').open){fitPlacementStage();applyPlacementZoom()}});
$('#placementfull').tabIndex=0;
$('#placementfull').setAttribute('role','button');
$('#placementfull').setAttribute('aria-label','画像を全画面で表示');
$('#placementfull').title='クリックで全画面表示';
function openPlacementImage(){const source=$('#placementfull');if(source.hidden||!source.src)return;placementImageZoom.value='100';placementImageView.querySelector('img').src=source.src;if(!placementImageView.open)placementImageView.showModal();placementImageView.requestFullscreen?.().catch(()=>{});requestAnimationFrame(zoomPlacementImage)}
$('#placementfull').onclick=openPlacementImage;
$('#placementfull').onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();openPlacementImage()}};
function fitPlacementStage(){const dialog=$('#placementview');const stage=document.querySelector('.placementstage');const zoomLabel=document.querySelector('#placementzoom')?.closest('label');const fileLabel=document.querySelector('#placementviewfile');if(!dialog?.open||!stage||!zoomLabel)return;const before=stage.getBoundingClientRect().top-dialog.getBoundingClientRect().top+dialog.scrollTop;const fileH=fileLabel&&!fileLabel.hidden?fileLabel.getBoundingClientRect().height+10:0;const room=dialog.clientHeight-before-zoomLabel.getBoundingClientRect().height-fileH-12;stage.style.height=Math.max(180,Math.floor(room))+'px'}
function resetPlacementView(tries){tries=tries||0;const img=$('#placementfull');const stage=document.querySelector('.placementstage');if(img.hidden)return;if((!img.naturalWidth||!stage?.clientHeight)&&tries<8){requestAnimationFrame(()=>resetPlacementView(tries+1));return}const dialog=$('#placementview');if(dialog)dialog.scrollTop=0;$('#placementzoom').value='100';fitPlacementStage();if(stage){stage.scrollTop=0;stage.scrollLeft=0}applyPlacementZoom()}
function showPlacementImage(item){clearPlacementPreview();const img=$('#placementfull');const file=$('#placementviewimage').files[0];$('#placementviewrotate').hidden=!file&&!item?.hasImage;img.parentElement.hidden=!file&&!item?.hasImage;if(file){placementPreviewUrl=URL.createObjectURL(file);$('#placementmissing').hidden=true;img.hidden=false;img.src=placementPreviewUrl;if(img.complete)resetPlacementView();return}$('#placementmissing').hidden=!!item?.hasImage;img.hidden=!item?.hasImage;if(item?.hasImage){img.src=placementUrl(item.id,'image')+'?v='+(item.version||1);if(img.complete)resetPlacementView()}else img.removeAttribute('src')}
function openPlacement(item){placementTurns=0;placementEditing=item;placementDirty=false;$('#placementviewerror').textContent='';$('#placementviewimage').value='';const owner=(typeof hasOwnerPower==='function'?hasOwnerPower():currentUser?.role==='owner')||['floor2','floor3'].includes(currentUser?.role);$('#placementviewfields').hidden=!owner;$('#placementviewsave').hidden=!owner;$('#placementviewfile').hidden=!owner;$('#placementviewhint').hidden=!owner;const printBtn=$('#placementviewprint');if(printBtn){printBtn.hidden=false;printBtn.disabled=!item.hasImage;printBtn.title=item.hasImage?'':'画像がないため印刷できません'}$('#placementnumber').textContent='登録番号 '+(item.number??'');$('#placementtitle').textContent=owner?'貼付け位置':((item.customer||'')+' / '+(item.part||''));$('#placementviewcustomer').value=item.customer||'';$('#placementviewpart').value=item.part||'';$('#placementmeta').textContent='登録 '+String(item.createdAt||'').replace('T',' ')+'　更新 '+String(item.updatedAt||'').replace('T',' ');$('#placementzoom').value='100';if(!$('#placementview').open)$('#placementview').showModal();showPlacementImage(item);requestAnimationFrame(()=>fitPlacementStage())}
function closePlacementView(){if(placementDirty&&!confirm('保存していない内容を破棄して閉じますか？'))return;clearPlacementPreview();placementDirty=false;$('#placementview').close()}
let placementSampleFile=null;
function clearPlacementSample(){placementSampleFile=null}
function openPlacementForm(item){placementEditing=item||null;placementDirty=false;clearPlacementSample();$('#placementerror').textContent='';$('#placementedittitle').textContent=item?'貼付け位置を修正':'貼付け位置を登録';const form=$('#placementform');form.reset();if(item){form.elements.customer.value=item.customer||'';form.elements.part.value=item.part||''}$('#placementpreview').hidden=true;$('#placementpreview').removeAttribute('src');$('#placementkeep').hidden=!item;const sampleBtn=$('#placementsampleopen');if(sampleBtn)sampleBtn.hidden=!!item;if(!$('#placementedit').open)$('#placementedit').showModal()}
function closePlacementForm(){if(placementDirty&&!confirm('保存していない内容を破棄して閉じますか？'))return;$('#placementedit').close();placementDirty=false}
function fileToBase64(file){return new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>{const text=String(reader.result||'');resolve(text.slice(text.indexOf(',')+1))};reader.onerror=()=>reject(Error('画像を読み込めません。'));reader.readAsDataURL(file)})}
$('#placementsearch').onsubmit=e=>{e.preventDefault();hidePlacementChoices();loadPlacements(true)};
bindPlacementFind('placementcustomer','customer');
document.addEventListener('mousedown',e=>{if(!e.target.closest('.placementfind'))hidePlacementChoices()});
$('#placementmore').onclick=()=>loadPlacements(false);
$('#placementviewclose').onclick=closePlacementView;
$('#placementviewprint').onclick=()=>{if(placementEditing?.hasImage)openPlacementPrint(placementEditing)};
$('#placementview').addEventListener('cancel',e=>{e.preventDefault();closePlacementView()});
$('#placementfull').addEventListener('load',()=>resetPlacementView());
$('#placementzoom').oninput=()=>{applyPlacementZoom();if(Number($('#placementzoom').value)<=100){const stage=document.querySelector('.placementstage');if(stage){stage.scrollTop=0;stage.scrollLeft=0}}};
$('#placementviewform').addEventListener('input',e=>{if(e.target.id==='placementzoom')return;placementDirty=true});
$('#placementviewimage').onchange=()=>{placementTurns=0;const file=$('#placementviewimage').files[0];if(file&&placementEditing?.hasEdit&&!confirm('編集した図形と元の画像は残りません。別の画像に差し替えますか？')){$('#placementviewimage').value='';showPlacementImage(placementEditing);return}placementDirty=true;if(file&&file.size>10*1024*1024){$('#placementviewerror').textContent='画像は10MBまでです。';$('#placementviewimage').value='';showPlacementImage(placementEditing);return}$('#placementviewerror').textContent='';showPlacementImage(placementEditing)};
$('#placementviewform').onsubmit=async e=>{e.preventDefault();if(!placementEditing||(!(typeof hasOwnerPower==='function'?hasOwnerPower():currentUser?.role==='owner')&&!['floor2','floor3'].includes(currentUser?.role)))return;const customer=$('#placementviewcustomer').value.trim();const part=$('#placementviewpart').value.trim();const file=$('#placementviewimage').files[0];if(!customer||!part){$('#placementviewerror').textContent='顧客と貼付け箇所を入力してください。';return}if(file&&file.size>10*1024*1024){$('#placementviewerror').textContent='画像は10MBまでです。';return}if($('#placementviewsave').disabled)return;$('#placementviewsave').disabled=true;$('#placementviewerror').textContent='';try{const body={id:placementEditing.id,version:placementEditing.version,customer,part};if(file){body.filename=file.name;body.data=await fileToBase64(file)}const saved=await api('/api/placements/save',body);placementDirty=false;openPlacement(saved);const card=document.querySelector('.placementcard[data-id="'+saved.id+'"]');if(card)paintPlacementCard(card,saved);toast('貼付け位置を修正しました。')}catch(err){$('#placementviewerror').textContent=err.message}finally{$('#placementviewsave').disabled=false}};
$('#placementnew').onclick=()=>openPlacementForm(null);
$('#placementeditclose').onclick=closePlacementForm;
$('#placementedit').addEventListener('cancel',e=>{e.preventDefault();closePlacementForm()});
$('#placementform').addEventListener('input',()=>{placementDirty=true});
$('#placementform').elements.image.onchange=()=>{const file=$('#placementform').elements.image.files[0];placementDirty=true;clearPlacementSample();if(!file){$('#placementpreview').hidden=true;return}const url=URL.createObjectURL(file);$('#placementpreview').src=url;$('#placementpreview').hidden=false};
$('#placementform').onsubmit=async e=>{e.preventDefault();if(placementBusy)return;const form=$('#placementform');const file=form.elements.image.files[0]||placementSampleFile;if(!placementEditing&&!file){$('#placementerror').textContent='画像を選んでください。';return}if(file&&file.size>10*1024*1024){$('#placementerror').textContent='画像は10MBまでです。';return}placementBusy=true;$('#placementerror').textContent='';try{const body={customer:form.elements.customer.value,part:form.elements.part.value};if(file){body.filename=file.name;body.data=await fileToBase64(file)}let saved;if(placementEditing){body.id=placementEditing.id;body.version=placementEditing.version;saved=await api('/api/placements/save',body)}else saved=await api('/api/placements',body);placementDirty=false;$('#placementedit').close();toast(placementEditing?'貼付け位置を修正しました。':'貼付け位置を登録しました。');await loadPlacements(true);if(!placementEditing&&saved)openPlacement(saved)}catch(err){$('#placementerror').textContent=err.message}finally{placementBusy=false}};
const placementPrintCss=`*{box-sizing:border-box}html,body{margin:0;padding:0;background:#fff;color:#000;font-family:"BIZ UDPGothic","Yu Gothic UI","Yu Gothic",Meiryo,sans-serif}
.placementprintpage{box-sizing:border-box;display:flex;flex-direction:column;overflow:hidden;background:#fff}
.placementprintpage.is-portrait{width:190mm;height:277mm}
.placementprintpage.is-landscape{width:277mm;height:190mm}
.placementprinthead{flex:0 0 auto;margin:0 0 3mm;padding:0}
.placementprintcustomer,.placementprintpart{margin:0;overflow-wrap:anywhere;word-break:break-word;line-height:1.35;font-weight:700}
.placementprintcustomer{font-size:16pt}
.placementprintpart{font-size:13pt;margin-top:1.5mm}
.placementprintimgbox{flex:1 1 auto;min-height:0;display:flex;align-items:center;justify-content:center;overflow:hidden}
.placementprintimgbox img{display:block;max-width:100%;max-height:100%;width:auto;height:auto;object-fit:contain}
.placementprinterror{margin:24px 16px;color:#a23928;font-size:14px;line-height:1.5;font-weight:700}
@media screen{body{background:#d7e2da;padding:24px 16px 40px}.placementprintpage{margin:0 auto;box-shadow:0 3px 18px #16382830;padding:10mm}}
@media print{html,body{background:#fff!important;padding:0!important;width:auto;height:auto}.placementprintpage{margin:0;padding:0;box-shadow:none;break-after:avoid;page-break-after:avoid;break-inside:avoid}.placementprinterror{display:none!important}}`;
let placementPrintScrollY=0,placementPrintClosed=true;
function placementPrintOrientation(w,h){return w>h?'landscape':'portrait'}
function placementPrintPageHtml(item,src,orientation,failed){
  if(failed){
    return `<div class="placementprintpage is-${orientation}"><p class="placementprinterror">画像を読み込めませんでした。印刷は中止してください。</p></div>`;
  }
  const customer=esc(item.customer||'—');
  const part=esc(item.part||'—');
  return `<div class="placementprintpage is-${orientation}"><header class="placementprinthead"><p class="placementprintcustomer">${customer}</p><p class="placementprintpart">${part}</p></header><div class="placementprintimgbox"><img src="${src}" alt=""></div></div>`;
}
function closePlacementPrint(){
  placementPrintClosed=true;
  const panel=$('#placementprintpreview');
  if(panel)panel.hidden=true;
  document.body.classList.remove('placementprinting');
  requestAnimationFrame(()=>{try{window.scrollTo(0,placementPrintScrollY)}catch(_){}});
}
function openPlacementPrint(item){
  if(!item?.hasImage){toast('画像がないため印刷できません。');return}
  if(!canViewPlacement()){toast('貼付け位置は閲覧できません。');return}
  placementPrintScrollY=window.scrollY||0;
  placementPrintClosed=false;
  let panel=$('#placementprintpreview');
  if(!panel){
    panel=document.createElement('div');
    panel.id='placementprintpreview';
    panel.className='placementprintpreview';
    panel.setAttribute('role','dialog');
    panel.setAttribute('aria-modal','true');
    panel.setAttribute('aria-label','貼付け位置の印刷');
    document.body.append(panel);
  }
  panel.hidden=false;
  document.body.classList.add('placementprinting');
  panel.innerHTML=`<div class="placementprintbar"><div><h2>貼付け位置の印刷</h2><p class="duehint">A4用紙1枚に、お客様名と貼付け部位の下へ写真を配置します。Chrome／Edgeでは「その他の設定」→「ヘッダーとフッター」をオフにしてください。</p><p id="placementprintstatus" class="duehint" aria-live="polite">画像を読み込んでいます…</p></div><div class="placementprintbaractions"><button type="button" class="primary" id="placementprintdo" disabled>印刷</button><button type="button" id="placementprintclose">閉じる</button></div></div><iframe id="placementprintframe" title="貼付け位置の印刷プレビュー"></iframe>`;
  const frame=panel.querySelector('#placementprintframe');
  const status=$('#placementprintstatus');
  const printBtn=$('#placementprintdo');
  const imageUrl=location.origin+placementUrl(item.id,'image')+'?v='+(item.version||1);
  let ready=false;
  const writeDoc=(bodyHtml,pageOrientation)=>{
    const pageCss=pageOrientation==='landscape'
      ?'@page{size:A4 landscape;margin:10mm}'
      :'@page{size:A4 portrait;margin:10mm}';
    const doc=frame.contentDocument;
    doc.open();
    doc.write(`<!doctype html><html><head><meta charset="utf-8"><title></title><style>${pageCss}${placementPrintCss}</style></head><body>${bodyHtml}</body></html>`);
    doc.close();
  };
  writeDoc('<p class="placementprinterror">画像を読み込んでいます…</p>','portrait');
  const fail=()=>{
    if(placementPrintClosed)return;
    ready=false;
    printBtn.disabled=true;
    status.textContent='画像の読み込みに失敗しました。空白のまま印刷はできません。';
    writeDoc(placementPrintPageHtml(item,'','portrait',true),'portrait');
  };
  const showReady=(orientation)=>{
    if(placementPrintClosed)return;
    writeDoc(placementPrintPageHtml(item,imageUrl,orientation,false),orientation);
    const next=frame.contentDocument.querySelector('img');
    const finish=()=>{
      if(placementPrintClosed)return;
      ready=true;
      printBtn.disabled=false;
      status.textContent=orientation==='landscape'
        ?'横長の画像のためA4横で表示しています。内容を確認してから印刷してください。'
        :'A4縦で表示しています。内容を確認してから印刷してください。';
    };
    if(!next){fail();return}
    if(next.complete&&next.naturalWidth)finish();
    else if(next.complete)fail();
    else{next.onload=finish;next.onerror=fail}
  };
  const probe=new Image();
  probe.onload=()=>showReady(placementPrintOrientation(probe.naturalWidth,probe.naturalHeight));
  probe.onerror=fail;
  probe.src=imageUrl;
  printBtn.onclick=()=>{
    if(!ready||printBtn.disabled){toast('画像の読み込みが完了してから印刷してください。');return}
    try{frame.contentWindow.focus();frame.contentWindow.print()}
    catch(e){toast('印刷画面を開けませんでした。もう一度お試しください。')}
  };
  const onKey=e=>{
    if(e.key!=='Escape'||placementPrintClosed)return;
    e.preventDefault();
    e.stopPropagation();
    finishClose();
  };
  const finishClose=()=>{
    document.removeEventListener('keydown',onKey,true);
    closePlacementPrint();
  };
  panel.querySelector('#placementprintclose').onclick=finishClose;
  panel.querySelector('#placementprintclose').focus();
  document.addEventListener('keydown',onKey,true);
}

const PLACEMENT_SAMPLE_COLORS=[
  {name:'白', value:'#ffffff'},
  {name:'ピンク', value:'#f4b6c8'},
  {name:'青', value:'#7fb3e6'},
  {name:'緑', value:'#8fcf9f'},
  {name:'黄', value:'#f5df7a'},
  {name:'紺', value:'#2c3e66'},
];
let placementSampleManifest=null;
function applyPlacementFabric(svg, color){
  return String(svg||'').replace(/var\(--fabric,\s*#[0-9a-fA-F]{3,8}\)/g, color||'#ffffff');
}
function loadPlacementSvgImage(svgText){
  return new Promise((resolve,reject)=>{
    const blob=new Blob([svgText],{type:'image/svg+xml'});
    const url=URL.createObjectURL(blob);
    const img=new Image();
    img.onload=()=>{URL.revokeObjectURL(url);resolve(img)};
    img.onerror=()=>{URL.revokeObjectURL(url);reject(Error('見本画像を読み込めませんでした。'))};
    img.src=url;
  });
}
const PLACEMENT_SAMPLE_SCALE=3;
async function fetchPlacementTemplate(name){
  const r=await fetch('/uniform-templates/'+name,{credentials:'same-origin',headers:{'X-Desk-Request':'1'}});
  if(!r.ok) throw Error('見本画像を読み込めませんでした。');
  return r.text();
}
async function renderPlacementSamplePng(item, side, color){
  const fabric=item.colorable?(color||item.defaultColor||'#ffffff'):(item.defaultColor||'#ffffff');
  const canvas=document.createElement('canvas');
  const ctx=canvas.getContext('2d');
  if(side==='both'){
    const front=await loadPlacementSvgImage(applyPlacementFabric(await fetchPlacementTemplate(item.front), fabric));
    const back=await loadPlacementSvgImage(applyPlacementFabric(await fetchPlacementTemplate(item.back), fabric));
    const scale=PLACEMENT_SAMPLE_SCALE;
    canvas.width=Math.round((front.naturalWidth+back.naturalWidth)*scale);
    canvas.height=Math.round(Math.max(front.naturalHeight, back.naturalHeight)*scale);
    ctx.fillStyle='#ffffff';
    ctx.fillRect(0,0,canvas.width,canvas.height);
    ctx.drawImage(front,0,0,Math.round(front.naturalWidth*scale),Math.round(front.naturalHeight*scale));
    ctx.drawImage(back,Math.round(front.naturalWidth*scale),0,Math.round(back.naturalWidth*scale),Math.round(back.naturalHeight*scale));
  }else{
    const file=side==='back'?item.back:item.front;
    const img=await loadPlacementSvgImage(applyPlacementFabric(await fetchPlacementTemplate(file), fabric));
    canvas.width=Math.round((img.naturalWidth||400)*PLACEMENT_SAMPLE_SCALE);
    canvas.height=Math.round((img.naturalHeight||480)*PLACEMENT_SAMPLE_SCALE);
    ctx.fillStyle='#ffffff';
    ctx.fillRect(0,0,canvas.width,canvas.height);
    ctx.drawImage(img,0,0,canvas.width,canvas.height);
  }
  const blob=await new Promise((resolve,reject)=>canvas.toBlob(b=>b?resolve(b):reject(Error('画像を作れませんでした。')),'image/png'));
  const suffix=side==='both'?'両面':side==='back'?'背面':'正面';
  return new File([blob], `${item.nameJa}-${suffix}.png`, {type:'image/png'});
}
async function loadPlacementSampleManifest(){
  if(placementSampleManifest) return placementSampleManifest;
  const r=await fetch('/uniform-templates/manifest.json',{credentials:'same-origin',headers:{'X-Desk-Request':'1'}});
  if(!r.ok) throw Error('見本の一覧を読み込めませんでした。');
  placementSampleManifest=await r.json();
  return placementSampleManifest;
}
function closePlacementSamplePicker(){
  const dlg=$('#placement-sample-dialog');
  if(dlg?.open) dlg.close();
}
async function openPlacementSamplePicker(){
  if(!canEditPlacement()){toast('貼付け位置の登録と修正は主管理者と現場２・現場３が行えます。');return}
  let man;
  try{man=await loadPlacementSampleManifest()}catch(e){toast(e.message);return}
  let dlg=$('#placement-sample-dialog');
  if(!dlg){
    dlg=document.createElement('dialog');
    dlg.id='placement-sample-dialog';
    dlg.className='placement-sample-dialog';
    document.body.append(dlg);
  }
  let selected=man[0]||null;
  let side='front';
  let color=selected?.defaultColor||'#ffffff';
  const draw=()=>{
    const term=(dlg.querySelector('#placement-sample-search')||{}).value||'';
    const q=term.trim();
    const items=man.filter(x=>!q||String(x.nameJa||'').includes(q));
    dlg.querySelector('#placement-sample-list').innerHTML=items.map(x=>`<button type="button" class="placement-sample-item${selected&&selected.key===x.key?' is-on':''}" data-sample-key="${esc(x.key)}">${esc(x.nameJa)}</button>`).join('')||'<p class="duehint">該当する見本はありません。</p>';
    const colorBox=dlg.querySelector('#placement-sample-colors');
    if(selected?.colorable){
      colorBox.hidden=false;
      colorBox.innerHTML=PLACEMENT_SAMPLE_COLORS.map(c=>`<button type="button" class="placement-sample-color${c.value===color?' is-on':''}" data-sample-color="${c.value}" title="${esc(c.name)}" style="background:${c.value}"></button>`).join('');
    }else{
      colorBox.hidden=true;
      colorBox.innerHTML='';
    }
    dlg.querySelectorAll('[data-sample-side]').forEach(btn=>btn.classList.toggle('primary', btn.dataset.sampleSide===side));
    const preview=dlg.querySelector('#placement-sample-preview');
    if(!selected){preview.innerHTML='';return}
    const fabric=selected.colorable?color:(selected.defaultColor||'#ffffff');
    const src=side==='back'?selected.back:selected.front;
    if(side==='both'){
      preview.innerHTML=`<img alt="" src="/uniform-templates/${esc(selected.front)}" style="--fabric:${fabric}"><img alt="" src="/uniform-templates/${esc(selected.back)}" style="--fabric:${fabric}">`;
    }else{
      preview.innerHTML=`<img alt="" src="/uniform-templates/${esc(src)}" style="--fabric:${fabric}">`;
    }
    preview.querySelectorAll('img').forEach(img=>{
      img.addEventListener('load',()=>{
        fetch(img.src,{credentials:'same-origin'}).then(r=>r.text()).then(svg=>{
          const blob=new Blob([applyPlacementFabric(svg, fabric)],{type:'image/svg+xml'});
          img.src=URL.createObjectURL(blob);
        }).catch(()=>{});
      },{once:true});
    });
  };
  dlg.innerHTML='<div class="dialoghead"><h2>見本から選ぶ</h2><button type="button" class="quiet" id="placement-sample-close">閉じる ×</button></div><div class="dialogbody"><input id="placement-sample-search" type="search" placeholder="名前で絞り込み" aria-label="見本を絞り込み"><div id="placement-sample-list" class="placement-sample-list"></div><div class="placement-sample-sides"><button type="button" data-sample-side="front">正面</button><button type="button" data-sample-side="back">背面</button><button type="button" data-sample-side="both">両方</button></div><div id="placement-sample-colors" class="placement-sample-colors" hidden></div><div id="placement-sample-preview" class="placement-sample-preview"></div><p id="placement-sample-error" role="alert"></p></div><div class="dialogactions"><button type="button" class="primary" id="placement-sample-use">この見本を使う</button></div>';
  dlg.querySelector('#placement-sample-search').oninput=draw;
  dlg.querySelector('#placement-sample-close').onclick=closePlacementSamplePicker;
  dlg.onclick=e=>{
    const keyBtn=e.target.closest('[data-sample-key]');
    if(keyBtn){
      selected=man.find(x=>x.key===keyBtn.dataset.sampleKey)||selected;
      color=selected?.colorable?(color||selected.defaultColor||'#ffffff'):(selected?.defaultColor||'#ffffff');
      if(selected?.colorable && !PLACEMENT_SAMPLE_COLORS.some(c=>c.value===color)) color=selected.defaultColor||'#ffffff';
      draw();
      return;
    }
    const sideBtn=e.target.closest('[data-sample-side]');
    if(sideBtn){side=sideBtn.dataset.sampleSide;draw();return}
    const colorBtn=e.target.closest('[data-sample-color]');
    if(colorBtn){color=colorBtn.dataset.sampleColor;draw()}
  };
  dlg.querySelector('#placement-sample-use').onclick=async()=>{
    if(!selected){$('#placement-sample-error').textContent='種類を選んでください。';return}
    const useBtn=dlg.querySelector('#placement-sample-use');
    useBtn.disabled=true;
    dlg.querySelector('#placement-sample-error').textContent='';
    try{
      const file=await renderPlacementSamplePng(selected, side, color);
      if(file.size>10*1024*1024) throw Error('画像は10MBまでです。');
      placementSampleFile=file;
      placementDirty=true;
      const form=$('#placementform');
      if(form?.elements.image) form.elements.image.value='';
      const preview=$('#placementpreview');
      preview.src=URL.createObjectURL(file);
      preview.hidden=false;
      closePlacementSamplePicker();
    }catch(err){
      dlg.querySelector('#placement-sample-error').textContent=err.message||'見本画像を使えませんでした。';
    }finally{useBtn.disabled=false}
  };
  draw();
  if(!dlg.open) dlg.showModal();
}
$('#placementsampleopen')?.addEventListener('click',()=>openPlacementSamplePicker());

const PLACEMENT_EDITOR_FONTS=['Yu Gothic','Meiryo','MS Gothic','MS Mincho','BIZ UDGothic'];
const PLACEMENT_EDITOR_FONT_LABELS={'Yu Gothic':'游ゴシック','Meiryo':'メイリオ','MS Gothic':'MS ゴシック','MS Mincho':'MS 明朝','BIZ UDGothic':'BIZ UDゴシック'};
let placementEditor=null;
function placementEditorState(){return placementEditor}
function clonePlacementShapes(shapes){return JSON.parse(JSON.stringify(shapes||[]))}
function pushPlacementEditorHistory(){
  if(!placementEditor)return;
  placementEditor.undo.push(clonePlacementShapes(placementEditor.shapes));
  if(placementEditor.undo.length>80) placementEditor.undo.shift();
  placementEditor.redo=[];
}
function setPlacementEditorTool(tool){
  if(!placementEditor)return;
  placementEditor.tool=tool;
  paintPlacementEditorTools();
}
function setPlacementEditorDash(dash){
  if(!placementEditor)return;
  placementEditor.dash=!!dash;
  if(placementEditor.selectedId){
    const shape=placementEditor.shapes.find(s=>s.id===placementEditor.selectedId);
    if(shape){pushPlacementEditorHistory();shape.dash=!!dash}
  }
  paintPlacementEditorTools();
  drawPlacementEditor();
}
const PLACEMENT_EDITOR_STROKES=['line','arrow','rect','ellipse'];
function placementEditorSelectedStroke(){
  if(!placementEditor)return null;
  const shape=placementEditor.shapes.find(s=>s.id===placementEditor.selectedId);
  return shape && PLACEMENT_EDITOR_STROKES.includes(shape.type) ? shape : null;
}
function placementEditorShownWidth(){
  const selected=placementEditorSelectedStroke();
  return placementEditorWidth(selected?selected.width:placementEditor?.width);
}
let placementEditorWidthHistoryOpen=false;
function setPlacementEditorWidth(value, record){
  if(!placementEditor)return;
  const width=placementEditorWidth(value);
  const selected=placementEditorSelectedStroke();
  const current=selected?placementEditorWidth(selected.width):placementEditorWidth(placementEditor.width);
  placementEditor.width=width;
  if(selected){
    if(width!==current){
      if(!placementEditorWidthHistoryOpen){
        pushPlacementEditorHistory();
        placementEditorWidthHistoryOpen=true;
      }
      selected.width=width;
    }
  }else{
    placementEditorWidthHistoryOpen=false;
  }
  if(record!==false) placementEditorWidthHistoryOpen=false;
  paintPlacementEditorTools();
  drawPlacementEditor();
}
function paintPlacementEditorTools(){
  const root=$('#placementeditor');
  if(!root||!placementEditor)return;
  root.querySelectorAll('[data-editor-tool]').forEach(btn=>btn.classList.toggle('primary', btn.dataset.editorTool===placementEditor.tool));
  root.querySelectorAll('[data-editor-dash]').forEach(btn=>btn.classList.toggle('primary', (btn.dataset.editorDash==='1')===placementEditor.dash));
  root.querySelectorAll('[data-editor-color]').forEach(btn=>btn.classList.toggle('is-on', btn.dataset.editorColor===placementEditor.color));
  const shownWidth=placementEditorShownWidth();
  root.querySelectorAll('[data-editor-width]').forEach(btn=>btn.classList.toggle('primary', Number(btn.dataset.editorWidth)===shownWidth));
  const widthInput=root.querySelector('#placementeditorwidth');
  const widthRange=root.querySelector('#placementeditorwidthrange');
  if(widthInput && widthInput.value!==String(shownWidth)) widthInput.value=String(shownWidth);
  if(widthRange && widthRange.value!==String(shownWidth)) widthRange.value=String(shownWidth);
  const textTools=root.querySelector('#placementeditortext');
  if(textTools) textTools.hidden=placementEditor.tool!=='text' && !(placementEditor.shapes.find(s=>s.id===placementEditor.selectedId)||{}).type==='text';
  const selected=placementEditor.shapes.find(s=>s.id===placementEditor.selectedId);
  if(textTools) textTools.hidden=!(placementEditor.tool==='text' || selected?.type==='text');
  const boldBtn=root.querySelector('#placementeditorbold');
  if(boldBtn){
    const shownBold=selected?.type==='text'?placementEditorTextBold(selected):!!placementEditor.bold;
    boldBtn.setAttribute('aria-pressed', shownBold?'true':'false');
    boldBtn.classList.toggle('primary', shownBold);
  }
  const restore=root.querySelector('#placementeditorrestore');
  if(restore) restore.hidden=!placementEditor.item?.hasEdit;
}
function placementEditorShownBold(){
  if(!placementEditor)return false;
  const selected=placementEditor.shapes.find(s=>s.id===placementEditor.selectedId);
  if(selected?.type==='text') return placementEditorTextBold(selected);
  return !!placementEditor.bold;
}
function setPlacementEditorBold(bold){
  if(!placementEditor)return;
  const next=!!bold;
  const selected=placementEditor.shapes.find(s=>s.id===placementEditor.selectedId);
  placementEditor.bold=next;
  if(selected?.type==='text' && placementEditorTextBold(selected)!==next){
    pushPlacementEditorHistory();
    if(next) selected.bold=true;
    else delete selected.bold;
    drawPlacementEditor();
  }
  paintPlacementEditorTools();
}
function editorPoint(canvas, event){
  const rect=canvas.getBoundingClientRect();
  const x=(event.clientX-rect.left)*(canvas.width/Math.max(1,rect.width));
  const y=(event.clientY-rect.top)*(canvas.height/Math.max(1,rect.height));
  return {x,y};
}
function placementEditorTextBold(shape){return !!(shape&&shape.bold)}
function placementEditorTextWidthFactor(shape){return placementEditorTextBold(shape)?0.72:0.6}
function hitPlacementShape(shape, x, y){
  const pad=Math.max(8, placementEditorPixelWidth(shape.width)*2);
  if(shape.type==='text'){
    const fontPx=placementEditorPixelFont(shape.fontSize);
    const w=Math.max(24, (shape.text||'').length*fontPx*placementEditorTextWidthFactor(shape));
    const h=fontPx+8;
    return x>=shape.x1-4 && x<=shape.x1+w && y>=shape.y1-h && y<=shape.y1+8;
  }
  if(shape.type==='rect' || shape.type==='ellipse'){
    const left=Math.min(shape.x1,shape.x2)-pad, right=Math.max(shape.x1,shape.x2)+pad;
    const top=Math.min(shape.y1,shape.y2)-pad, bottom=Math.max(shape.y1,shape.y2)+pad;
    return x>=left && x<=right && y>=top && y<=bottom;
  }
  const dx=shape.x2-shape.x1, dy=shape.y2-shape.y1;
  const len=Math.hypot(dx,dy)||1;
  const t=Math.max(0, Math.min(1, ((x-shape.x1)*dx+(y-shape.y1)*dy)/(len*len)));
  const px=shape.x1+dx*t, py=shape.y1+dy*t;
  return Math.hypot(x-px,y-py)<=pad;
}
function drawPlacementShape(ctx, shape, selected){
  ctx.save();
  ctx.strokeStyle=shape.color;
  ctx.fillStyle=shape.color;
  const linePx=placementEditorPixelWidth(shape.width);
  ctx.lineWidth=linePx;
  ctx.lineCap='round';
  ctx.lineJoin='round';
  if(shape.dash) ctx.setLineDash([Math.max(6, linePx*3), Math.max(4, linePx*2)]);
  else ctx.setLineDash([]);
  if(shape.type==='line' || shape.type==='arrow'){
    ctx.beginPath();
    ctx.moveTo(shape.x1, shape.y1);
    ctx.lineTo(shape.x2, shape.y2);
    ctx.stroke();
    if(shape.type==='arrow'){
      const angle=Math.atan2(shape.y2-shape.y1, shape.x2-shape.x1);
      const size=10+linePx*2;
      ctx.beginPath();
      ctx.moveTo(shape.x2, shape.y2);
      ctx.lineTo(shape.x2-size*Math.cos(angle-Math.PI/7), shape.y2-size*Math.sin(angle-Math.PI/7));
      ctx.lineTo(shape.x2-size*Math.cos(angle+Math.PI/7), shape.y2-size*Math.sin(angle+Math.PI/7));
      ctx.closePath();
      ctx.fill();
    }
  }else if(shape.type==='rect'){
    ctx.strokeRect(Math.min(shape.x1,shape.x2), Math.min(shape.y1,shape.y2), Math.abs(shape.x2-shape.x1), Math.abs(shape.y2-shape.y1));
  }else if(shape.type==='ellipse'){
    const cx=(shape.x1+shape.x2)/2, cy=(shape.y1+shape.y2)/2;
    ctx.beginPath();
    ctx.ellipse(cx, cy, Math.abs(shape.x2-shape.x1)/2, Math.abs(shape.y2-shape.y1)/2, 0, 0, Math.PI*2);
    ctx.stroke();
  }else if(shape.type==='text'){
    ctx.setLineDash([]);
    ctx.font=`${placementEditorTextBold(shape)?'bold ':''}${placementEditorPixelFont(shape.fontSize)}px "${shape.font||'Yu Gothic'}", sans-serif`;
    ctx.fillText(shape.text||'', shape.x1, shape.y1);
  }
  if(selected){
    ctx.setLineDash([4,3]);
    ctx.strokeStyle='#186438';
    ctx.lineWidth=1;
    const left=Math.min(shape.x1,shape.x2)-6, top=Math.min(shape.y1,shape.y2)-6;
    ctx.strokeRect(left, top, Math.abs(shape.x2-shape.x1)+12, Math.abs(shape.y2-shape.y1)+12);
  }
  ctx.restore();
}
const PLACEMENT_EDITOR_REF=400;
function placementEditorScale(){
  const img=placementEditor?.image;
  const canvas=typeof $==='function'?$('#placementeditorcanvas'):null;
  const w=img?.naturalWidth||canvas?.width||PLACEMENT_EDITOR_REF;
  const h=img?.naturalHeight||canvas?.height||480;
  return Math.max(1, Math.min(w,h)/PLACEMENT_EDITOR_REF);
}
function placementEditorFontSize(value){
  return Math.max(10, Math.min(96, Math.round(Number(value)||24)));
}
function placementEditorPixelFont(logical){
  return Math.max(1, Math.round(placementEditorFontSize(logical)*placementEditorScale()));
}
function placementEditorLogicalFont(px){
  return placementEditorFontSize(Math.round((Number(px)||24)/placementEditorScale()));
}
function placementEditorWidth(value){
  const n=Math.round(Number(value));
  if(!Number.isFinite(n)) return 4;
  return Math.max(1, Math.min(20, n));
}
function placementEditorPixelWidth(logical){
  return Math.max(1, Math.round(placementEditorWidth(logical)*placementEditorScale()));
}
function placementEditorLogicalWidth(px){
  const n=Math.round(Number(px)||4);
  const scale=placementEditorScale();
  const fromPixel=placementEditorWidth(Math.round(n/scale));
  if(n===Math.max(1, Math.round(fromPixel*scale))) return fromPixel;
  for(let logical=1;logical<=20;logical++){
    if(n===Math.max(1, Math.round(logical*scale))) return logical;
  }
  if(n>=1 && n<=20) return n;
  return fromPixel;
}
function placementEditorCopyTextBold(shape, next){
  if(shape.type!=='text')return next;
  if(shape.bold) next.bold=true;
  else delete next.bold;
  return next;
}
function placementEditorShapesToLogical(shapes){
  return (shapes||[]).map(shape=>{
    const next={...shape, width:placementEditorLogicalWidth(shape.width)};
    if(shape.type==='text') next.fontSize=placementEditorLogicalFont(shape.fontSize);
    return placementEditorCopyTextBold(shape, next);
  });
}
function placementEditorShapesForSave(shapes){
  return (shapes||[]).map(shape=>{
    const next={...shape, width:placementEditorPixelWidth(shape.width)};
    if(shape.type==='text') next.fontSize=placementEditorPixelFont(shape.fontSize);
    return placementEditorCopyTextBold(shape, next);
  });
}
function paintPlacementEditorCanvas(canvas, withSelection){
  if(!placementEditor||!canvas)return null;
  let ctx=null;
  try{ctx=canvas.getContext('2d')}catch(_){return null}
  if(!ctx)return null;
  ctx.clearRect(0,0,canvas.width,canvas.height);
  ctx.fillStyle='#ffffff';
  ctx.fillRect(0,0,canvas.width,canvas.height);
  if(placementEditor.image) ctx.drawImage(placementEditor.image,0,0,canvas.width,canvas.height);
  for(const shape of placementEditor.shapes) drawPlacementShape(ctx, shape, withSelection && shape.id===placementEditor.selectedId);
  if(withSelection && placementEditor.draft) drawPlacementShape(ctx, placementEditor.draft, false);
  return ctx;
}
function drawPlacementEditor(){
  paintPlacementEditorCanvas($('#placementeditorcanvas'), true);
}
function canvasToBlob(canvas, type, quality){
  return new Promise((resolve,reject)=>canvas.toBlob(b=>b?resolve(b):reject(Error('画像を作れませんでした。')), type, quality));
}
async function encodePlacementEditorBlob(){
  const src=$('#placementeditorcanvas');
  const canvas=document.createElement('canvas');
  canvas.width=src.width;
  canvas.height=src.height;
  paintPlacementEditorCanvas(canvas, false);
  const max=10*1024*1024;
  const preferJpeg=!!placementEditor?.originalJpeg;
  if(!preferJpeg){
    const png=await canvasToBlob(canvas, 'image/png');
    if(png.size<=max) return {blob:png, filename:'placement-edit.png'};
  }
  for(const quality of [0.92, 0.84, 0.74, 0.64]){
    const jpeg=await canvasToBlob(canvas, 'image/jpeg', quality);
    if(jpeg.size<=max) return {blob:jpeg, filename:'placement-edit.jpg'};
  }
  let scale=0.85;
  while(scale>=0.25){
    const small=document.createElement('canvas');
    small.width=Math.max(1, Math.round(canvas.width*scale));
    small.height=Math.max(1, Math.round(canvas.height*scale));
    const ctx=small.getContext('2d');
    ctx.fillStyle='#ffffff';
    ctx.fillRect(0,0,small.width,small.height);
    ctx.drawImage(canvas,0,0,small.width,small.height);
    const jpeg=await canvasToBlob(small, 'image/jpeg', 0.8);
    if(jpeg.size<=max) return {blob:jpeg, filename:'placement-edit.jpg'};
    scale-=0.15;
  }
  throw Error('画像は10MBまでです。');
}
function placementEditorDirty(){
  if(!placementEditor) return false;
  return JSON.stringify(placementEditor.shapes)!==JSON.stringify(placementEditor.initialShapes||[]);
}
function undoPlacementEditor(){
  if(!placementEditor||!placementEditor.undo.length)return;
  placementEditor.redo.push(clonePlacementShapes(placementEditor.shapes));
  placementEditor.shapes=placementEditor.undo.pop();
  placementEditor.selectedId=null;
  placementEditorWidthHistoryOpen=false;
  paintPlacementEditorTools();
  drawPlacementEditor();
}
function redoPlacementEditor(){
  if(!placementEditor||!placementEditor.redo.length)return;
  placementEditor.undo.push(clonePlacementShapes(placementEditor.shapes));
  placementEditor.shapes=placementEditor.redo.pop();
  placementEditor.selectedId=null;
  placementEditorWidthHistoryOpen=false;
  paintPlacementEditorTools();
  drawPlacementEditor();
}
function deletePlacementEditorShape(){
  if(!placementEditor||!placementEditor.selectedId)return;
  pushPlacementEditorHistory();
  placementEditor.shapes=placementEditor.shapes.filter(s=>s.id!==placementEditor.selectedId);
  placementEditor.selectedId=null;
  paintPlacementEditorTools();
  drawPlacementEditor();
}
function ensurePlacementEditorDialog(){
  let dlg=$('#placementeditor');
  if(dlg) return dlg;
  dlg=document.createElement('dialog');
  dlg.id='placementeditor';
  dlg.innerHTML=`<div class="dialoghead"><h2>画像を編集</h2><button type="button" class="quiet" id="placementeditorclose">閉じる ×</button></div>
    <div class="placementeditortools">
      <button type="button" data-editor-tool="select">選択</button>
      <button type="button" data-editor-tool="line">直線</button>
      <button type="button" data-editor-tool="arrow">矢印</button>
      <button type="button" data-editor-tool="rect">四角</button>
      <button type="button" data-editor-tool="ellipse">丸</button>
      <button type="button" data-editor-tool="text">文字</button>
      <button type="button" data-editor-dash="0">実線</button>
      <button type="button" data-editor-dash="1">点線</button>
      <button type="button" class="placementeditorcolor" data-editor-color="#cc0000" title="赤" style="background:#cc0000"></button>
      <button type="button" class="placementeditorcolor" data-editor-color="#1a4db3" title="青" style="background:#1a4db3"></button>
      <button type="button" class="placementeditorcolor" data-editor-color="#000000" title="黒" style="background:#000000"></button>
      <label class="placementeditorwidth">太さ<input id="placementeditorwidth" type="number" min="1" max="20" step="1" value="4" inputmode="numeric"><input id="placementeditorwidthrange" type="range" min="1" max="20" step="1" value="4" aria-label="太さ"></label>
      <button type="button" data-editor-width="2">細</button>
      <button type="button" data-editor-width="4">中</button>
      <button type="button" data-editor-width="8">太</button>
      <button type="button" id="placementeditorundo">元に戻す</button>
      <button type="button" id="placementeditorredo">やり直し</button>
      <button type="button" id="placementeditordelete">削除</button>
    </div>
    <div id="placementeditortext" class="placementeditortext" hidden>
      <label>フォント<select id="placementeditorfont">${PLACEMENT_EDITOR_FONTS.map(f=>`<option value="${f}">${PLACEMENT_EDITOR_FONT_LABELS[f]}</option>`).join('')}</select></label>
      <label>大きさ<input id="placementeditorsize" type="number" min="10" max="96" value="24"></label>
      <button type="button" id="placementeditorbold" aria-pressed="false">B</button>
    </div>
    <div class="placementeditorstage"><canvas id="placementeditorcanvas"></canvas></div>
    <p id="placementeditorerror" role="alert"></p>
    <div class="dialogactions">
      <button type="button" class="primary" id="placementeditorsave">保存</button>
      <button type="button" id="placementeditorrestore" hidden>元の画像に戻す</button>
    </div>`;
  document.body.append(dlg);
  dlg.querySelector('#placementeditorclose').onclick=()=>closePlacementEditor();
  dlg.addEventListener('cancel',e=>{e.preventDefault();closePlacementEditor()});
  dlg.querySelector('.placementeditortools').addEventListener('click',e=>{
    const tool=e.target.closest('[data-editor-tool]');
    if(tool){setPlacementEditorTool(tool.dataset.editorTool);return}
    const dash=e.target.closest('[data-editor-dash]');
    if(dash){setPlacementEditorDash(dash.dataset.editorDash==='1');return}
    const color=e.target.closest('[data-editor-color]');
    if(color&&placementEditor){
      placementEditor.color=color.dataset.editorColor;
      const selected=placementEditor.shapes.find(s=>s.id===placementEditor.selectedId);
      if(selected){pushPlacementEditorHistory();selected.color=placementEditor.color;drawPlacementEditor()}
      paintPlacementEditorTools();
      return;
    }
    const width=e.target.closest('[data-editor-width]');
    if(width&&placementEditor){
      setPlacementEditorWidth(width.dataset.editorWidth);
    }
  });
  const widthInput=dlg.querySelector('#placementeditorwidth');
  const widthRange=dlg.querySelector('#placementeditorwidthrange');
  widthInput.onchange=()=>setPlacementEditorWidth(widthInput.value);
  widthRange.oninput=()=>setPlacementEditorWidth(widthRange.value, false);
  widthRange.onchange=()=>setPlacementEditorWidth(widthRange.value);
  dlg.querySelector('#placementeditorundo').onclick=undoPlacementEditor;
  dlg.querySelector('#placementeditorredo').onclick=redoPlacementEditor;
  dlg.querySelector('#placementeditordelete').onclick=deletePlacementEditorShape;
  dlg.querySelector('#placementeditorfont').onchange=()=>{
    if(!placementEditor)return;
    placementEditor.font=dlg.querySelector('#placementeditorfont').value;
    const selected=placementEditor.shapes.find(s=>s.id===placementEditor.selectedId);
    if(selected?.type==='text'){pushPlacementEditorHistory();selected.font=placementEditor.font;drawPlacementEditor()}
  };
  dlg.querySelector('#placementeditorsize').onchange=()=>{
    if(!placementEditor)return;
    const size=placementEditorFontSize(dlg.querySelector('#placementeditorsize').value);
    dlg.querySelector('#placementeditorsize').value=String(size);
    placementEditor.fontSize=size;
    const selected=placementEditor.shapes.find(s=>s.id===placementEditor.selectedId);
    if(selected?.type==='text'){pushPlacementEditorHistory();selected.fontSize=size;drawPlacementEditor()}
  };
  dlg.querySelector('#placementeditorbold').onclick=()=>setPlacementEditorBold(!placementEditorShownBold());
  const canvas=dlg.querySelector('#placementeditorcanvas');
  canvas.addEventListener('pointerdown',e=>{
    if(!placementEditor)return;
    canvas.setPointerCapture?.(e.pointerId);
    const p=editorPoint(canvas,e);
    placementEditor.dragStart=p;
    if(placementEditor.tool==='select'){
      const hit=[...placementEditor.shapes].reverse().find(s=>hitPlacementShape(s,p.x,p.y));
      placementEditor.selectedId=hit?hit.id:null;
      placementEditor.moving=!!hit;
      if(hit){
        placementEditor.moveOrigin={x:p.x,y:p.y, shapes:clonePlacementShapes(placementEditor.shapes)};
        if(PLACEMENT_EDITOR_STROKES.includes(hit.type)) placementEditor.width=placementEditorWidth(hit.width);
        if(hit.type==='text') placementEditor.bold=placementEditorTextBold(hit);
      }
      paintPlacementEditorTools();
      drawPlacementEditor();
      return;
    }
    if(placementEditor.tool==='text'){
      const text=prompt('文字');
      if(!text||!text.trim())return;
      pushPlacementEditorHistory();
      const id='s'+Date.now();
      const placed={id,type:'text',dash:placementEditor.dash,color:placementEditor.color,width:placementEditor.width,x1:p.x,y1:p.y,x2:p.x,y2:p.y,text:text.trim().slice(0,200),font:placementEditor.font,fontSize:placementEditorFontSize(placementEditor.fontSize)};
      if(placementEditorShownBold()) placed.bold=true;
      placementEditor.shapes.push(placed);
      placementEditor.selectedId=id;
      paintPlacementEditorTools();
      drawPlacementEditor();
      return;
    }
    placementEditor.draft={id:'draft',type:placementEditor.tool,dash:placementEditor.dash,color:placementEditor.color,width:placementEditor.width,x1:p.x,y1:p.y,x2:p.x,y2:p.y};
    drawPlacementEditor();
  });
  canvas.addEventListener('pointermove',e=>{
    if(!placementEditor)return;
    const p=editorPoint(canvas,e);
    if(placementEditor.moving&&placementEditor.moveOrigin){
      const dx=p.x-placementEditor.moveOrigin.x, dy=p.y-placementEditor.moveOrigin.y;
      placementEditor.shapes=placementEditor.moveOrigin.shapes.map(s=>{
        if(s.id!==placementEditor.selectedId) return s;
        return {...s,x1:s.x1+dx,y1:s.y1+dy,x2:s.x2+dx,y2:s.y2+dy};
      });
      drawPlacementEditor();
      return;
    }
    if(placementEditor.draft){
      placementEditor.draft.x2=p.x;
      placementEditor.draft.y2=p.y;
      drawPlacementEditor();
    }
  });
  canvas.addEventListener('pointerup',e=>{
    if(!placementEditor)return;
    if(placementEditor.moving&&placementEditor.moveOrigin){
      const before=JSON.stringify(placementEditor.moveOrigin.shapes);
      const after=JSON.stringify(placementEditor.shapes);
      if(before!==after){
        placementEditor.undo.push(placementEditor.moveOrigin.shapes);
        placementEditor.redo=[];
      }
      placementEditor.moving=false;
      placementEditor.moveOrigin=null;
      return;
    }
    if(placementEditor.draft){
      const draft=placementEditor.draft;
      placementEditor.draft=null;
      if(Math.hypot(draft.x2-draft.x1, draft.y2-draft.y1)>=3){
        pushPlacementEditorHistory();
        draft.id='s'+Date.now();
        placementEditor.shapes.push(draft);
        placementEditor.selectedId=draft.id;
      }
      paintPlacementEditorTools();
      drawPlacementEditor();
    }
  });
  canvas.addEventListener('dblclick',e=>{
    if(!placementEditor)return;
    const p=editorPoint(canvas,e);
    const hit=[...placementEditor.shapes].reverse().find(s=>s.type==='text'&&hitPlacementShape(s,p.x,p.y));
    if(!hit)return;
    placementEditor.selectedId=hit.id;
    paintPlacementEditorTools();
    drawPlacementEditor();
    openPlacementTextEditor(hit);
  });
  dlg.querySelector('#placementeditorsave').onclick=()=>savePlacementEditor();
  dlg.querySelector('#placementeditorrestore').onclick=()=>restorePlacementEditor();
  return dlg;
}
function openPlacementTextEditor(shape){
  if(!placementEditor||!shape||shape.type!=='text')return;
  let box=$('#placementtextedit');
  if(!box){
    box=document.createElement('dialog');
    box.id='placementtextedit';
    box.innerHTML=`<div class="dialoghead"><h2>文字を直す</h2><button type="button" class="quiet" id="placementtexteditclose">閉じる ×</button></div><div class="dialogbody"><label>文字<input id="placementtexteditvalue" maxlength="200"></label><label>フォント<select id="placementtexteditfont">${PLACEMENT_EDITOR_FONTS.map(f=>`<option value="${f}">${PLACEMENT_EDITOR_FONT_LABELS[f]}</option>`).join('')}</select></label><label>大きさ<input id="placementtexteditsize" type="number" min="10" max="96" value="24"></label><label>太字<input id="placementtexteditbold" type="checkbox"></label></div><div class="dialogactions"><button type="button" class="primary" id="placementtexteditsave">反映</button></div>`;
    document.body.append(box);
    box.querySelector('#placementtexteditclose').onclick=()=>box.close();
  }
  box.querySelector('#placementtexteditvalue').value=shape.text||'';
  box.querySelector('#placementtexteditfont').value=shape.font||'Yu Gothic';
  box.querySelector('#placementtexteditsize').value=String(placementEditorFontSize(shape.fontSize));
  box.querySelector('#placementtexteditbold').checked=placementEditorTextBold(shape);
  box.querySelector('#placementtexteditsave').onclick=()=>{
    const text=box.querySelector('#placementtexteditvalue').value.trim();
    if(!text){return}
    pushPlacementEditorHistory();
    shape.text=text.slice(0,200);
    shape.font=box.querySelector('#placementtexteditfont').value;
    shape.fontSize=placementEditorFontSize(box.querySelector('#placementtexteditsize').value);
    if(box.querySelector('#placementtexteditbold').checked) shape.bold=true;
    else delete shape.bold;
    placementEditor.font=shape.font;
    placementEditor.fontSize=shape.fontSize;
    placementEditor.bold=placementEditorTextBold(shape);
    const fontSel=$('#placementeditorfont');
    const sizeSel=$('#placementeditorsize');
    if(fontSel) fontSel.value=shape.font;
    if(sizeSel) sizeSel.value=String(shape.fontSize);
    paintPlacementEditorTools();
    drawPlacementEditor();
    box.close();
  };
  if(!box.open) box.showModal();
}
function closePlacementEditor(force){
  const dlg=$('#placementeditor');
  if(!force && placementEditorDirty() && !confirm('保存していない内容を破棄して閉じますか？')) return;
  if(dlg?.open) dlg.close();
  placementEditor=null;
}
async function openPlacementEditor(item){
  if(!canEditPlacement()){toast('貼付け位置の登録と修正は主管理者と現場２・現場３が行えます。');return}
  if(!item?.hasImage){toast('画像がないため編集できません。');return}
  const dlg=ensurePlacementEditorDialog();
  dlg.querySelector('#placementeditorerror').textContent='';
  try{
    const fresh=await api('/api/placements/'+item.id);
    const src=placementUrl(fresh.id,'original')+'?v='+(fresh.version||1);
    const raw=await fetch(src,{credentials:'same-origin',headers:{'X-Desk-Request':'1'}});
    if(!raw.ok) throw Error('画像を読み込めませんでした。');
    const blob=await raw.blob();
    const originalJpeg=(blob.type||'').includes('jpeg') || /\.jpe?g$/i.test(fresh.originalName||'');
    const img=new Image();
    const objectUrl=URL.createObjectURL(blob);
    await new Promise((resolve,reject)=>{img.onload=resolve;img.onerror=()=>reject(Error('画像を読み込めませんでした。'));img.src=objectUrl});
    const canvas=dlg.querySelector('#placementeditorcanvas');
    canvas.width=img.naturalWidth||img.width;
    canvas.height=img.naturalHeight||img.height;
    placementEditor={
      item:fresh,
      image:img,
      shapes:placementEditorShapesToLogical(clonePlacementShapes(fresh.overlay?.shapes||[])),
      undo:[],
      redo:[],
      tool:'select',
      dash:false,
      color:'#cc0000',
      width:4,
      font:'Yu Gothic',
      fontSize:24,
      bold:false,
      selectedId:null,
      draft:null,
      moving:false,
      originalJpeg,
      initialShapes:placementEditorShapesToLogical(clonePlacementShapes(fresh.overlay?.shapes||[])),
    };
    paintPlacementEditorTools();
    drawPlacementEditor();
    if(!dlg.open) dlg.showModal();
  }catch(err){
    toast(err.message||'編集画面を開けませんでした。');
  }
}
async function savePlacementEditor(){
  if(!placementEditor||!canEditPlacement())return;
  const dlg=$('#placementeditor');
  const canvas=$('#placementeditorcanvas');
  const saveBtn=dlg.querySelector('#placementeditorsave');
  if(saveBtn.disabled)return;
  saveBtn.disabled=true;
  dlg.querySelector('#placementeditorerror').textContent='';
  try{
    drawPlacementEditor();
    const encoded=await encodePlacementEditorBlob();
    const file=new File([encoded.blob], encoded.filename, {type:encoded.blob.type||'image/png'});
    const saved=await api('/api/placements/edit',{
      id:placementEditor.item.id,
      version:placementEditor.item.version,
      filename:file.name,
      data:await fileToBase64(file),
      overlay:{shapes:placementEditorShapesForSave(placementEditor.shapes)},
    });
    closePlacementEditor(true);
    toast('画像を編集しました。');
    const card=document.querySelector('.placementcard[data-id="'+saved.id+'"]');
    if(card) paintPlacementCard(card, saved);
    if(placementEditing?.id===saved.id) openPlacement(saved);
    else await loadPlacements(true);
  }catch(err){
    dlg.querySelector('#placementeditorerror').textContent=err.message||'保存できませんでした。';
  }finally{saveBtn.disabled=false}
}
async function restorePlacementEditor(){
  if(!placementEditor||!canEditPlacement())return;
  if(!confirm('元の画像に戻しますか？'))return;
  const dlg=$('#placementeditor');
  try{
    const saved=await api('/api/placements/restore-image',{id:placementEditor.item.id,version:placementEditor.item.version});
    closePlacementEditor(true);
    toast('元の画像に戻しました。');
    const card=document.querySelector('.placementcard[data-id="'+saved.id+'"]');
    if(card) paintPlacementCard(card, saved);
    if(placementEditing?.id===saved.id) openPlacement(saved);
  }catch(err){
    dlg.querySelector('#placementeditorerror').textContent=err.message||'元に戻せませんでした。';
  }
}
document.addEventListener('keydown',e=>{
  const dlg=$('#placementeditor');
  if(!dlg?.open||!placementEditor)return;
  if((e.ctrlKey||e.metaKey) && e.key.toLowerCase()==='z'){e.preventDefault();undoPlacementEditor()}
  else if((e.ctrlKey||e.metaKey) && (e.key.toLowerCase()==='y' || (e.shiftKey && e.key.toLowerCase()==='z'))){e.preventDefault();redoPlacementEditor()}
  else if(e.key==='Delete' || e.key==='Backspace'){
    if(e.target && ['INPUT','TEXTAREA','SELECT'].includes(e.target.tagName)) return;
    e.preventDefault();
    deletePlacementEditorShape();
  }
});
window.setPlacementEditorTool=setPlacementEditorTool;
window.setPlacementEditorDash=setPlacementEditorDash;
window.placementEditorState=placementEditorState;
window.openPlacementEditor=openPlacementEditor;
window.openPlacementSamplePicker=openPlacementSamplePicker;
window.applyPlacementFabric=applyPlacementFabric;
window.ensurePlacementEditorDialog=ensurePlacementEditorDialog;
window.bindPlacementEditorForTest=state=>{placementEditor=state;paintPlacementEditorTools()};
window.closePlacementEditor=closePlacementEditor;
window.placementEditorDirty=placementEditorDirty;
window.placementEditorFontSize=placementEditorFontSize;
window.placementEditorShapesForSave=placementEditorShapesForSave;
window.placementEditorScale=placementEditorScale;
window.placementEditorPixelWidth=placementEditorPixelWidth;
window.placementEditorPixelFont=placementEditorPixelFont;
window.placementEditorShapesToLogical=placementEditorShapesToLogical;
window.placementEditorWidth=placementEditorWidth;
window.placementEditorLogicalWidth=placementEditorLogicalWidth;
window.setPlacementEditorWidth=setPlacementEditorWidth;
window.undoPlacementEditor=undoPlacementEditor;
window.redoPlacementEditor=redoPlacementEditor;
window.encodePlacementEditorBlob=encodePlacementEditorBlob;
window.openPlacementTextEditor=openPlacementTextEditor;
window.paintPlacementEditorCanvas=paintPlacementEditorCanvas;
window.setPlacementEditorBold=setPlacementEditorBold;
window.hitPlacementShape=hitPlacementShape;
window.drawPlacementShape=drawPlacementShape;

let stockSection='list'
// 現場３（管理者・閲覧フラグなし）は在庫管理のうち「在庫場所」だけ（サーバー側もほかは断る）
function stockShelvesOnly(){return currentUser?.role==='floor3'&&!currentUser.manage&&!currentUser.overview}
function normalizeStockSection(section){
  if(stockShelvesOnly())return 'ishikari-shelves'
  // Legacy 入庫・出庫 section → 在庫一覧
  if(section==='move')return 'list'
  return section==='ishikari-shelves'||section==='setup'||section==='history'||section==='period'||section==='orders'||section==='stocktake'||section==='close'||section==='qrread'?section:'list'
}
function syncStockNav(section){
  stockSection=normalizeStockSection(section)
  document.querySelectorAll('#stocknav .nav').forEach(b=>b.classList.toggle('active',b.dataset.stockSection===stockSection))
}
function tellStockFrame(section){
  const frame=$('#stockframe')
  const shelves=$('#stock-shelf-frame')
  if(!frame||!shelves)return
  const showShelves=section==='ishikari-shelves'
  shelves.hidden=!showShelves
  frame.hidden=showShelves
  if(showShelves){
    if(!shelves.getAttribute('src'))shelves.src='/inventory/ishikari-2f.html'
    return
  }
  if(!frame.contentWindow)return
  try{frame.contentWindow.postMessage({type:'stock-section',section:normalizeStockSection(section)},location.origin)}catch(_){}
}
let kintaiSection='attendance';
function kintaiShiftOnly(){return currentUser?.role==='floor3'&&!(currentUser.manage||currentUser.overview||currentUser.mark_kintai)}
function normalizeKintaiSection(section){
  if(section==='crimp')return 'crimp';
  if(section==='processed-stats')return 'processed-stats';
  if(section==='leave')return 'leave';
  if(section==='shift'||kintaiShiftOnly())return 'shift';
  if(section==='bihin')return 'bihin';
  if(section==='register')return 'register';
  if(section==='summary')return 'summary';
  if(section==='daily')return 'daily';
  if(['tot','report','label-billing'].includes(section))return section;
  return 'attendance';
}
function kintaiSectionFromLocation(){
  const path=(location.pathname.replace(/\/$/,'')||'/');
  if(path==='/kintai/register')return 'register';
  if(path==='/kintai/summary')return 'summary';
  if(path==='/kintai/daily')return 'daily';
  if(path==='/kintai'||path==='/kintai/attendance')return 'attendance';
  try{
    const q=new URLSearchParams(location.search).get('kintai');
    if(['register','summary','daily','attendance','tot','leave','report','processed-stats','label-billing'].includes(q))return q;
  }catch(_){}
  return '';
}
function writeKintaiLocation(section){
  if(!document.body.classList.contains('catalog-kintai'))return;
  try{
    const url=new URL(location.href);
    const cur=url.pathname.replace(/\/$/,'')||'/';
    let path=cur;
    if(section==='register')path='/kintai/register';
    else if(section==='summary')path='/kintai/summary';
    else if(section==='daily')path='/kintai/daily';
    else if(cur==='/kintai/register'||cur==='/kintai/summary'||cur==='/kintai/daily')path='/';
    url.pathname=path;
    if(['tot','leave','report','label-billing'].includes(section)) {
      url.pathname='/';
      url.searchParams.set('kintai',section);
    }else url.searchParams.delete('kintai');
    const next=url.pathname+url.search+url.hash;
    if(next!==location.pathname+location.search+location.hash){
      const hist=window.DeskHistory;
      const replace=!!window.deskHistoryBooting||!!(hist&&hist.isRestoring&&hist.isRestoring());
      if(hist){if(replace)hist.replace(next);else hist.push(next)}
      else history[replace?'replaceState':'pushState'](null,'',next);
    }
  }catch(_){}
}
function clearKintaiLocation(){
  try{
    const url=new URL(location.href);
    const cur=url.pathname.replace(/\/$/,'')||'/';
    const tracked=cur==='/kintai'||cur==='/kintai/attendance'||cur==='/kintai/register'||cur==='/kintai/summary'||cur==='/kintai/daily'||url.searchParams.has('kintai');
    if(!tracked)return;
    url.pathname='/';
    url.searchParams.delete('kintai');
    history.replaceState(null,'',url.pathname+url.search+url.hash);
  }catch(_){}
}
async function openKintaiFromLocation(){
  const section=kintaiSectionFromLocation();
  if(!section)return;
  const allowed=currentUser?.role==='floor3'||currentUser?.role==='owner'||!!currentUser?.manage||!!currentUser?.overview||!!currentUser?.mark_kintai;
  if(!allowed){clearKintaiLocation();return}
  kintaiSection=normalizeKintaiSection(section);
  await showCatalog('kintai');
}
function syncKintaiNav(section){
  kintaiSection=normalizeKintaiSection(section);
  const shiftOnly=kintaiShiftOnly();
  document.querySelectorAll('#kintainav [data-kintai-section]').forEach(b=>{
    b.classList.toggle('active',b.dataset.kintaiSection===kintaiSection);
    b.hidden=shiftOnly&&!['shift','crimp','processed-stats','leave'].includes(b.dataset.kintaiSection);
    if(b.dataset.kintaiSection==='leave')b.textContent=shiftOnly?'有休残数の確認':'有休残数の取込';
  });
  document.querySelectorAll('#kintainav .kintai-nav-group').forEach(group=>{group.hidden=!group.querySelector('.nav:not([hidden])')});
  const att=$('#kintaiattendance');
  const daily=$('#kintaidaily');
  const reg=$('#kintairegister');
  const summary=$('#kintaisummary');
  const shift=$('#kintaishift');
  const bihin=$('#kintaibihin');
  if(att)att.hidden=kintaiSection!=='attendance';
  if(daily)daily.hidden=kintaiSection!=='daily';
  if(reg)reg.hidden=kintaiSection!=='register';
  if(summary)summary.hidden=kintaiSection!=='summary';
  if(shift)shift.hidden=kintaiSection!=='shift';
  if(bihin)bihin.hidden=kintaiSection!=='bihin';
  $('#kintailabelbilling').hidden=kintaiSection!=='label-billing';
  const crimp=$('#kintaicrimp');
  if(crimp)crimp.hidden=kintaiSection!=='crimp';
  $('#kintaitot').hidden=kintaiSection!=='tot';
  $('#kintaileave').hidden=kintaiSection!=='leave';
  $('#kintaiexecpanel').hidden=kintaiSection!=='report';
  const pstats=$('#kintaiprocessedstats');
  if(pstats)pstats.hidden=kintaiSection!=='processed-stats';
}
async function showKintaiSection(section, reportMonth){
  const next=normalizeKintaiSection(section);
  // シフト表／備品棚卸から他セクションへ移るとき、未保存確認
  if(kintaiSection==='shift'&&next!=='shift'&&typeof confirmKintaiShiftLeave==='function'){
    if(!(await confirmKintaiShiftLeave()))return;
  }
  if(kintaiSection==='bihin'&&next!=='bihin'&&typeof confirmKintaiBihinLeave==='function'){
    if(!(await confirmKintaiBihinLeave()))return;
  }
  syncKintaiNav(next);
  if(typeof listChrome==='function')listChrome();
  const heading=$('#title');
  if(heading&&document.body.classList.contains('catalog-kintai')){
    const labels={attendance:'出勤簿・休日数',register:'共有出勤簿の取込',summary:'月別集計',daily:'日別・出勤日数',shift:'シフト表',bihin:'備品棚卸',crimp:'圧着カウンター',tot:'Touch On Time実績・コピー',leave:kintaiShiftOnly()?'有休残数の確認':'有休残数の取込',report:'幹部会議報告','processed-stats':'処理済み指示書枚数'};
    if(labels[kintaiSection])heading.textContent=labels[kintaiSection];
  }
  writeKintaiLocation(kintaiSection);
  if(kintaiSection==='shift'){
    if(typeof loadKintaiShift==='function')loadKintaiShift().catch(e=>toast(e.message));
  }else if(kintaiSection==='crimp'){
    if(typeof loadKintaiCrimp==='function')loadKintaiCrimp().catch(e=>toast(e.message));
  }else if(kintaiSection==='bihin'){
    if(typeof loadKintaiBihin==='function')loadKintaiBihin().catch(e=>toast(e.message));
  }else if(kintaiSection==='label-billing'){
    const month=$('#kintailabelbillingmonth');
    const today=new Date();
    if(!month.value)month.value=`${today.getFullYear()}-${String(today.getMonth()+1).padStart(2,'0')}`;
    if(heading)heading.textContent='各支店ラベル集計';
    window.loadLabelBilling?.();
  }else if(kintaiSection==='summary'){
    if(typeof loadKintaiSummary==='function')loadKintaiSummary().catch(e=>toast(e.message));
  }else if(kintaiSection==='daily'){
    if(typeof loadKintaiDaily==='function')loadKintaiDaily().catch(e=>toast(e.message));
  }else if(kintaiSection==='report'){
    if(typeof loadExecReport==='function')await loadExecReport(reportMonth).catch(e=>toast(e.message));
  }else if(kintaiSection==='leave'){
    if(typeof loadKintaiLeaveBalances==='function')await loadKintaiLeaveBalances().catch(e=>toast(e.message));
  }else if(kintaiSection==='processed-stats'){
    if(typeof loadProcessedStats==='function')loadProcessedStats();
  }else if(kintaiSection!=='tot'&&typeof loadKintai==='function'){
    loadKintai().catch(e=>toast(e.message));
  }
}
function stockFrameUrl(){
  const parent=new URLSearchParams(location.search);
  const q=new URLSearchParams({embed:'1'});
  const customerId=String(parent.get('customerId')||'').trim();
  const code=String(parent.get('code')||'').trim();
  if(customerId)q.set('customerId',customerId);
  if(code)q.set('code',code);
  return '/inventory/?'+q.toString();
}
const MARK_OPS_VIEWS=['floor','work-batches','picking','ship','barcode-issue','sizesheet','placement','shiplist','shipinfo','nameinfo','namesource','carry-in','labels','barcode-delivery','legacy-picking'];
function isMarkOpsView(name){return MARK_OPS_VIEWS.includes(name)}
window.isMarkOpsView=isMarkOpsView;
window.MARK_OPS_VIEWS=MARK_OPS_VIEWS;
function markOpsNavBox(){return '#markopsnav'}
async function showCatalog(which){
  const stockAllowed=currentUser?.role==='owner'||currentUser?.role==='warehouse'||currentUser?.role==='floor3'||!!currentUser?.manage||!!currentUser?.overview;
  const kintaiAllowed=currentUser?.role==='floor3'||currentUser?.role==='owner'||!!currentUser?.manage||!!currentUser?.overview||!!currentUser?.mark_kintai;
  if(which==='stock'&&!stockAllowed)which='desk';
  if(which==='kintai'&&!kintaiAllowed)which='desk';
  // シフト表／備品棚卸表示中に他システムへ移るとき
  if(document.body.classList.contains('catalog-kintai')&&which!=='kintai'){
    if(typeof confirmKintaiShiftLeave==='function'){
      if(!(await confirmKintaiShiftLeave()))return;
    }
    if(typeof confirmKintaiBihinLeave==='function'){
      if(!(await confirmKintaiBihinLeave()))return;
    }
    clearKintaiLocation();
  }
  const titles={desk:'営業デスク',info:'マーク業務全般',stock:'在庫管理',kintai:'マーク管理'};
  document.body.classList.toggle('catalog-info',which==='info');
  document.body.classList.toggle('catalog-stock',which==='stock');
  document.body.classList.toggle('catalog-kintai',which==='kintai');
  document.title=titles[which]||titles.desk;
  document.querySelectorAll('#modes .mode').forEach(b=>b.classList.toggle('on',b.dataset.catalog===which));
  const markBtn=$('#markmanage');if(markBtn)markBtn.classList.toggle('on',which==='kintai');
  $('#desknav').hidden=which!=='desk';
  const markOpsNav=$('#markopsnav');if(markOpsNav)markOpsNav.hidden=which!=='info';
  const infoNav=$('#infonav');if(infoNav)infoNav.hidden=true;
  const stockNav=$('#stocknav');if(stockNav)stockNav.hidden=which!=='stock';
  const kintaiNav=$('#kintainav');if(kintaiNav)kintaiNav.hidden=which!=='kintai';
  const stock=$('#stockdesk');if(stock)stock.hidden=which!=='stock';
  if(which==='stock'&&stockShelvesOnly()){
    const nav=$('#stocknav');
    if(nav){nav.querySelectorAll('.nav').forEach(b=>b.hidden=b.dataset.stockSection!=='ishikari-shelves');nav.querySelectorAll('.navgroup,.navrow').forEach(g=>g.hidden=!g.querySelector('.nav:not([hidden])'))}
    syncStockNav('ishikari-shelves');tellStockFrame('ishikari-shelves');
    return;
  }
  if(which==='stock'){
    const routeSection=new URLSearchParams(location.search).get('section');
    const nextSection=routeSection?normalizeStockSection(routeSection):(stockSection||'list');
    syncStockNav(nextSection);
    const frame=$('#stockframe');
    const want=stockFrameUrl();
    const frameUrl=frame?(frame.dataset.frameUrl||frame.getAttribute('src')||''):'';
    if(frame&&frameUrl!==want){
      const onload=()=>{tellStockFrame(stockSection);frame.onload=null};
      if(window.DeskHistory&&DeskHistory.setFrameUrl)DeskHistory.setFrameUrl(frame,want,onload);
      else{frame.src=want;frame.onload=onload}
    }
    else tellStockFrame(stockSection);
    if(typeof recordDeskHistory==='function')recordDeskHistory();
    return;
  }
  if(which==='kintai'){
    view='kintai';
    document.querySelectorAll('.nav[data-view]').forEach(n=>n.classList.remove('active'));
    document.querySelectorAll('#manageusers,#repair-open').forEach(n=>n.classList.remove('active'));
    await showKintaiSection(kintaiSection||'attendance');
    if(typeof recordDeskHistory==='function')recordDeskHistory();
    return;
  }
  if(view==='kintai'){
    // マーク管理から他システムへ戻るときは指示書側の既定ナビへ
    view=which==='info'?'placement':'all';
  }
  const box=which==='info'?markOpsNavBox():'#desknav';
  const route=new URLSearchParams(location.search);
  const requested=route.get('view');
  const requestedKey=requested==='draft'?'all':requested;
  let current=null;
  if(requestedKey)current=document.querySelector(`${box} .nav[data-view="${requestedKey}"]:not([hidden])`);
  if(!current&&which==='info'&&route.get('module')!=='info'&&typeof view!=='undefined'&&isMarkOpsView(view))current=document.querySelector(`${box} .nav[data-view="${view}"]:not([hidden])`);
  if(!current&&which==='info'){
    const infoViews=['placement','shiplist','nameinfo','namesource','sizesheet'];
    current=infoViews.map(v=>document.querySelector(`${box} .nav[data-view="${v}"]:not([hidden])`)).find(Boolean);
  }
  if(!current)current=document.querySelector(`${box} .nav.active:not([hidden])`)||document.querySelector(`${box} button.nav:not([hidden])`);
  if(current)current.click();
  if(typeof deskNavSync==='function')deskNavSync();
  if(typeof recordDeskHistory==='function')recordDeskHistory();
}
function showDeskCatalog(){showCatalog('desk')}
function showInfoCatalog(){showCatalog('info')}
document.querySelectorAll('#modes .mode').forEach(b=>b.onclick=()=>{showCatalog(b.dataset.catalog)});
document.querySelectorAll('#stocknav .nav').forEach(b=>b.onclick=()=>{if(b.dataset.stockSection===stockSection&&document.body.classList.contains('catalog-stock')){tellStockFrame(stockSection);return}syncStockNav(b.dataset.stockSection);if(!document.body.classList.contains('catalog-stock'))showCatalog('stock');else{tellStockFrame(stockSection);if(typeof recordDeskHistory==='function')recordDeskHistory()}});
document.querySelectorAll('#kintainav [data-kintai-section]').forEach(b=>b.onclick=async()=>{
  if(b.dataset.kintaiSection===kintaiSection&&document.body.classList.contains('catalog-kintai')){
    await showKintaiSection(kintaiSection);
    return;
  }
  if(!document.body.classList.contains('catalog-kintai')){
    kintaiSection=normalizeKintaiSection(b.dataset.kintaiSection);
    await showCatalog('kintai');
  }else await showKintaiSection(b.dataset.kintaiSection);
});
window.addEventListener('message',e=>{if(e.origin!==location.origin||!e.data)return;if(e.data.type==='desk-catalog'){if(e.data.mode==='desk'||e.data.mode==='info')showCatalog(e.data.mode);return}if(e.data.type==='rental-embed-nav'&&typeof followRentalEmbedNav==='function'){followRentalEmbedNav(e.data);return}if(stockSection!=='ishikari-shelves'&&e.data.type==='stock-section-changed'&&(e.data.section==='list'||e.data.section==='setup'||e.data.section==='move'||e.data.section==='history'||e.data.section==='period'||e.data.section==='orders'||e.data.section==='stocktake'||e.data.section==='close'||e.data.section==='qrread')){const next=normalizeStockSection(e.data.section);const changed=next!==stockSection;syncStockNav(next);if(changed&&typeof recordDeskHistory==='function')recordDeskHistory(!!e.data.replace)}});

const placementAllButton=document.createElement('button');
placementAllButton.type='button';
placementAllButton.id='placementshowall';
placementAllButton.className='quiet';
placementAllButton.textContent='全件表示';
placementAllButton.setAttribute('aria-pressed','false');
$('#placementsearch').append(placementAllButton);
placementAllButton.onclick=()=>{placementShowAll=!placementShowAll;placementAllButton.textContent=placementShowAll?'通常表示に戻す':'全件表示';placementAllButton.setAttribute('aria-pressed',String(placementShowAll));loadPlacements(true);};

let placementBoardOffset=0, placementBoardTotal=0, placementBoardBusy=false, placementBoardQueued=false;
let placementRequestTarget=null, placementResponding=null;
function canEditPlacement(){return (typeof hasOwnerPower==='function'?hasOwnerPower():currentUser?.role==='owner')||['floor2','floor3'].includes(currentUser?.role)}
function canViewPlacement(){return ['owner','sales','floor','floor2','floor3'].includes(currentUser?.role)}
function formatPlacementAt(value){return String(value||'').replace('T',' ')}
function placementTargetLabel(item){
  if(!item?.hasPlacement) return '貼付け位置一覧への依頼（画像なし）';
  if(item.placementMissing) return '紐づく貼付け位置が見つかりません';
  return `${item.customer||'—'} ／ ${item.part||'—'}`;
}
async function loadPlacementBoard(reset){
  if(!canViewPlacement()) return;
  if(placementBoardBusy){if(reset)placementBoardQueued=true;return}
  placementBoardBusy=true;
  if(reset){placementBoardOffset=0;$('#placementboardlist').innerHTML=''}
  $('#placementboarderror').textContent='';
  try{
    const status=$('#placementboardstatus').value;
    const query=new URLSearchParams({offset:String(placementBoardOffset)});
    if(status) query.set('status',status);
    const data=await api('/api/placement-corrections?'+query);
    if(placementBoardQueued) return;
    placementBoardTotal=data.total;
    const counts=data.counts||{};
    $('#placementboardcounts').textContent=`未対応 ${counts['未対応']||0}　対応中 ${counts['対応中']||0}　対応済み ${counts['対応済み']||0}`;
    const list=$('#placementboardlist');
    if(!data.items.length&&placementBoardOffset===0){
      list.innerHTML='<p class="duehint">該当する修正依頼はありません。</p>';
      $('#placementboardmore').hidden=true;
      return;
    }
    for(const item of data.items){
      const card=document.createElement('article');
      card.className='placementboardcard'+(item.status==='未対応'?' is-open':'');
      card.dataset.id=String(item.id);
      paintPlacementBoardCard(card,item);
      list.append(card);
    }
    placementBoardOffset+=data.items.length;
    $('#placementboardmore').hidden=placementBoardOffset>=placementBoardTotal;
  }catch(e){
    $('#placementboarderror').textContent=e.message||'読み込めませんでした。';
  }finally{
    placementBoardBusy=false;
    if(placementBoardQueued){placementBoardQueued=false;loadPlacementBoard(true)}
  }
}
function paintPlacementBoardCard(card,item){
  const canEdit=canEditPlacement();
  const link=item.hasPlacement&&!item.placementMissing
    ?`<button type="button" class="quiet placementboardopenimg" data-placement="${item.placementId}">画像を開く</button>`
    :'';
  const respond=canEdit?`<button type="button" class="quiet placementboardrespond" data-id="${item.id}">対応を更新</button>`:'';
  const statusMeta=item.statusAt?`${esc(item.statusByName||'—')}　${esc(formatPlacementAt(item.statusAt))}`:'—';
  const statusClass=item.status==='未対応'?'is-open-status':item.status==='対応中'?'is-doing':'is-done';
  card.innerHTML=`<div class="placementboardtop"><span class="placementboardbadge ${statusClass}">${esc(item.status)}</span><strong>${esc(placementTargetLabel(item))}</strong></div>
    <p class="placementboardbody">${esc(item.body)}</p>
    <p class="placementboardmeta">投稿　${esc(item.authorName||'—')}　${esc(formatPlacementAt(item.createdAt))}</p>
    <p class="placementboardmeta">対応更新　${statusMeta}</p>
    ${item.response?`<p class="placementboardresponse"><span>対応コメント</span>${esc(item.response)}</p>`:''}
    <div class="placementboardactions">${link}${respond}</div>`;
  card.querySelector('.placementboardopenimg')?.addEventListener('click',async ()=>{
    try{
      const placement=await api('/api/placements/'+item.placementId);
      openPlacement(placement);
    }catch(err){toast(err.message||'画像を開けませんでした。')}
  });
  card.querySelector('.placementboardrespond')?.addEventListener('click',()=>openPlacementRespond(item));
}
function openPlacementBoard(){
  if(!canViewPlacement()){toast('貼付け位置は閲覧できません。');return}
  if(!$('#placementboard').open)$('#placementboard').showModal();
  loadPlacementBoard(true);
}
function closePlacementBoard(){$('#placementboard').close()}
function openPlacementRequest(placement){
  if(!canViewPlacement()){toast('貼付け位置は閲覧できません。');return}
  placementRequestTarget=placement||null;
  $('#placementrequesterror').textContent='';
  $('#placementrequestbody').value='';
  $('#placementrequesttitle').textContent=placement?'画像の修正を依頼':'修正を依頼';
  $('#placementrequestlink').textContent=placement
    ?`対象：${placement.customer||'—'} ／ ${placement.part||'—'}`
    :'対象：貼付け位置一覧（画像に紐づけない依頼）';
  if(!$('#placementrequest').open)$('#placementrequest').showModal();
  $('#placementrequestbody').focus();
}
function closePlacementRequest(){$('#placementrequest').close();placementRequestTarget=null}
function openPlacementRespond(item){
  if(!canEditPlacement()){toast('対応状況の変更は主管理者と現場２が行えます。');return}
  placementResponding=item;
  $('#placementresponderror').textContent='';
  $('#placementrespondstatus').value=item.status||'未対応';
  $('#placementrespondcomment').value=item.response||'';
  $('#placementrespondmeta').textContent=`${placementTargetLabel(item)}　／　投稿 ${item.authorName||'—'}　${formatPlacementAt(item.createdAt)}`;
  if(!$('#placementrespond').open)$('#placementrespond').showModal();
}
function closePlacementRespond(){$('#placementrespond').close();placementResponding=null}
$('#placementboardopen').onclick=()=>openPlacementBoard();
$('#placementboardclose').onclick=closePlacementBoard;
$('#placementboard').addEventListener('cancel',e=>{e.preventDefault();closePlacementBoard()});
$('#placementboardstatus').onchange=()=>loadPlacementBoard(true);
$('#placementboardmore').onclick=()=>loadPlacementBoard(false);
$('#placementboardnew').onclick=()=>openPlacementRequest(null);
$('#placementrequestfromview').onclick=()=>{if(placementEditing)openPlacementRequest(placementEditing)};
$('#placementrequestclose').onclick=closePlacementRequest;
$('#placementrequest').addEventListener('cancel',e=>{e.preventDefault();closePlacementRequest()});
$('#placementrequestform').onsubmit=async e=>{
  e.preventDefault();
  const body=$('#placementrequestbody').value.trim();
  if(!body){$('#placementrequesterror').textContent='依頼内容を入力してください。';return}
  const submit=$('#placementrequestform').querySelector('[type=submit]');
  if(submit.disabled)return;
  submit.disabled=true;$('#placementrequesterror').textContent='';
  try{
    const payload={body};
    if(placementRequestTarget?.id) payload.placementId=placementRequestTarget.id;
    await api('/api/placement-corrections',payload);
    closePlacementRequest();
    toast('修正依頼を投稿しました。');
    if($('#placementboard').open) loadPlacementBoard(true);
    else openPlacementBoard();
  }catch(err){$('#placementrequesterror').textContent=err.message}
  finally{submit.disabled=false}
};
$('#placementrespondclose').onclick=closePlacementRespond;
$('#placementrespond').addEventListener('cancel',e=>{e.preventDefault();closePlacementRespond()});
$('#placementrespondform').onsubmit=async e=>{
  e.preventDefault();
  if(!placementResponding||!canEditPlacement())return;
  const submit=$('#placementrespondform').querySelector('[type=submit]');
  if(submit.disabled)return;
  submit.disabled=true;$('#placementresponderror').textContent='';
  try{
    await api('/api/placement-corrections/status',{
      id:placementResponding.id,
      version:placementResponding.version,
      status:$('#placementrespondstatus').value,
      response:$('#placementrespondcomment').value,
    });
    closePlacementRespond();
    toast('対応状況を更新しました。');
    if($('#placementboard').open) loadPlacementBoard(true);
  }catch(err){$('#placementresponderror').textContent=err.message}
  finally{submit.disabled=false}
};
