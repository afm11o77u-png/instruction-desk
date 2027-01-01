const C39={"0":"nnnwwnwnn","1":"wnnwnnnnw","2":"nnwwnnnnw","3":"wnwwnnnnn","4":"nnnwwnnnw","5":"wnnwwnnnn","6":"nnwwwnnnn","7":"nnnwnnwnw","8":"wnnwnnwnn","9":"nnwwnnwnn","A":"wnnnnwnnw","B":"nnwnnwnnw","C":"wnwnnwnnn","D":"nnnnwwnnw","E":"wnnnwwnnn","F":"nnwnwwnnn","G":"nnnnnwwnw","H":"wnnnnwwnn","I":"nnwnnwwnn","J":"nnnnwwwnn","K":"wnnnnnnww","L":"nnwnnnnww","M":"wnwnnnnwn","N":"nnnnwnnww","O":"wnnnwnnwn","P":"nnwnwnnwn","Q":"nnnnnnwww","R":"wnnnnnwwn","S":"nnwnnnwwn","T":"nnnnwnwwn","U":"wwnnnnnnw","V":"nwwnnnnnw","W":"wwwnnnnnn","X":"nwnnwnnnw","Y":"wwnnwnnnn","Z":"nwwnwnnnn","-":"nwnnnnwnw",".":"wwnnnnwnn"," ":"nwwnnnwnn","*":"nwnnwnwnn","$":"nwnwnwnnn","/":"nwnwnnnwn","+":"nwnnnwnwn","%":"nnnwnwnwn"};
function barcodeSvg(text){const data='*'+text+'*';if(![...data].every(ch=>C39[ch]))return '';const narrow=1,wide=2.5,quiet=10,height=40;let x=quiet,rects='';for(const ch of data){const pattern=C39[ch];for(let i=0;i<pattern.length;i++){const width=pattern[i]==='w'?wide:narrow;if(i%2===0)rects+=`<rect x="${x}" y="0" width="${width}" height="${height}"/>`;x+=width}x+=narrow}return `<svg class="sheetbarcode" viewBox="0 0 ${x-narrow+quiet} ${height}" role="img" aria-label="指示番号 ${text}"><g fill="currentColor">${rects}</g></svg>`}
function assignedNumber(order){const number=String(order?.number||'');if(!order||order.status==='下書き')return '';return /^SI-\d{8}-\d{3,4}$/.test(number)||/^SI-\d{6}$/.test(number)?number:''}
function applySheetTemplate(o){$('#sheettemplate').value='common';$('#sheetcaption').textContent='共通書式';const number=assignedNumber(o);$('#sheetnumber').textContent=number||'保存時に自動採番';$('#sheetnumber').parentElement.querySelector('.sheetbarcode')?.remove();if(number)$('#sheetnumber').insertAdjacentHTML('afterend',barcodeSvg(number))}
function stockLabel(v){const s=String(v||'').trim();const alias={'倉庫':'石狩倉庫','0':'石狩倉庫','a：工場にある':'発寒支店','a':'発寒支店','工場':'発寒支店','工場内':'発寒支店','b：揃っている':'管理担当持込','b':'管理担当持込','揃っている':'管理担当持込','持ち込み':'管理担当持込'};return ['石狩倉庫','発寒支店','管理担当持込'].includes(s)?s:(alias[s]||s)}
addItem=function(x={}){const el=document.createElement('div');el.className='item';const cols=[['name','アイテム名'],['maker','メーカー'],['sku','品番'],['size','サイズ'],['condition','新古'],['quantity','数量'],['note','備考']];const line=document.createElement('div');line.className='itemline';line.innerHTML=cols.map(([key,label])=>{let control;if(key==='condition')control=`<select data-key="${key}"><option>新品</option><option>中古</option><option>未指定</option></select>`;else if(key==='note')control=`<textarea data-key="note" rows="1">${esc(x.note)}</textarea>`;else control=`<input data-key="${key}" ${key==='quantity'?'type="number" min="1" max="99999" step="1" required':'type="text"'} ${key==='name'?'required':''} value="${esc(key==='quantity'?(x[key]??''):x[key])}">`;return `<label><span>${label}</span>${control}</label>`}).join('')+'<button type="button" class="remove" aria-label="この商品を削除">×</button>';el.append(line);const foot=document.createElement('div');foot.className='itemfoot';foot.innerHTML=`<label class="stockline"><span>在庫場所<small>印刷対象外</small><em>必須</em></span><select data-key="stock"><option value="">選択してください</option><option>石狩倉庫</option><option>発寒支店</option><option>管理担当持込</option></select></label><label class="note2line"><span>備考②<small>印刷対象外</small></span><textarea data-key="note2" rows="1">${esc(x.note2)}</textarea></label>`;el.append(foot);el.querySelector('[data-key="condition"]').value=x.condition||'新品';const stock=stockLabel(x.stock),stockEl=el.querySelector('[data-key="stock"]');if(stock&&![...stockEl.options].some(o=>o.value===stock))stockEl.add(new Option(stock,stock));stockEl.value=stock;el.querySelector('.remove').onclick=()=>{el.remove();dirty=true};$('#items').append(el);el.querySelectorAll('textarea').forEach(note=>{const resizeNote=()=>{note.style.height='auto';note.style.height=Math.max(40,note.scrollHeight)+'px'};note.addEventListener('input',resizeNote);requestAnimationFrame(resizeNote)})};
function printedSheet(order){const clone=document.querySelector('.papersheet').cloneNode(true);clone.querySelectorAll('[id]').forEach(el=>el.removeAttribute('id'));clone.querySelectorAll('.sheetsection small,em').forEach(el=>el.remove());clone.querySelectorAll('input,select,textarea').forEach(el=>{const name=el.getAttribute('name');if(!name||name==='methodNote'){el.remove();return}let text;if(name==='assigneeId')text=order.assigneeName||order.owner||'—';else if(el.tagName==='SELECT'){el.value=order[name]??'';text=el.value===String(order[name]??'')?el.selectedOptions[0]?.textContent||'—':order[name]||'—';if(name==='method'&&order.method==='その他'&&String(order.methodNote||'').trim())text='その他（'+String(order.methodNote).trim()+'）'}else text=order[name]||'—';const v=document.createElement('div');v.className='fieldvalue';v.textContent=text||'—';el.replaceWith(v)});clone.style.zoom='1';clone.querySelectorAll('button').forEach(el=>el.remove());const strong=clone.querySelector('.papernumber strong');const number=assignedNumber(order);strong.textContent=number||'保存時に自動採番';clone.querySelector('.sheetbarcode')?.remove();if(number)strong.insertAdjacentHTML('afterend',barcodeSvg(number));const container=clone.querySelector('.sheetitemswrap');const items=order.items||[];container.innerHTML=`<table class="printeditems"><colgroup>${itemWidths.map(w=>`<col style="width:${w/itemWidths.reduce((a,b)=>a+b,0)*100}%">`).join('')}</colgroup><thead><tr>${['アイテム名','メーカー','品番','サイズ','新古','数量','備考'].map(x=>`<th>${x}</th>`).join('')}</tr></thead><tbody>${Array.from({length:Math.max(12,items.length)},(_,i)=>items[i]||{}).map(x=>`<tr>${['name','maker','sku','size','condition','quantity','note'].map(k=>`<td>${esc(x[k])}</td>`).join('')}</tr>`).join('')}</tbody></table>`;container.style.overflow='visible';return clone}
function labelPx(mm){return mm*96/25.4}
function fitLabelText(text,widthMm,heightMm,maxPt){const value=String(text||'').trim();if(!value)return 0;const probe=document.createElement('span');probe.style.cssText='position:fixed;left:-9999px;top:0;visibility:hidden;font-weight:700;line-height:1.05;white-space:nowrap;display:inline-block;font-family:"BIZ UDPGothic","Yu Gothic UI","Yu Gothic",Meiryo,sans-serif;';probe.textContent=value;document.body.append(probe);const maxW=Math.max(8,labelPx(widthMm)-2),maxH=labelPx(heightMm);const cap=Math.max(4,maxPt||32);let lo=4,hi=Math.min(cap,Math.max(4,heightMm/0.3528/1.05));for(let i=0;i<18;i++){const mid=(lo+hi)/2;probe.style.fontSize=mid+'pt';if(probe.offsetWidth<=maxW&&probe.offsetHeight<=maxH)lo=mid;else hi=mid}probe.remove();return Math.round(lo*10)/10}
function fitWhoSize(name,widthMm,heightMm,maxPt){const row=document.createElement('div');row.style.cssText='position:fixed;left:-9999px;top:0;visibility:hidden;display:flex;justify-content:center;align-items:center;gap:.5em;width:'+labelPx(widthMm)+'px;font-weight:700;line-height:1.05;white-space:nowrap;font-family:"BIZ UDPGothic","Yu Gothic UI","Yu Gothic",Meiryo,sans-serif;';const a=document.createElement('span');a.textContent=name;const b=document.createElement('span');b.textContent='様';a.style.whiteSpace=b.style.whiteSpace='nowrap';row.append(a,b);document.body.append(row);const maxW=labelPx(widthMm),maxH=labelPx(heightMm);const cap=Math.max(4,maxPt||54);let lo=4,hi=Math.min(cap,Math.max(4,heightMm/0.3528/1.05));for(let i=0;i<18;i++){const mid=(lo+hi)/2;row.style.fontSize=mid+'pt';if(a.offsetWidth+b.offsetWidth+(parseFloat(getComputedStyle(row).columnGap)||0)<=maxW&&Math.max(a.offsetHeight,b.offsetHeight)<=maxH)lo=mid;else hi=mid}row.remove();return Math.round(lo*10)/10}
function clampLabel(el){if(!el||!String(el.textContent||'').trim())return;let size=parseFloat(el.style.fontSize);if(!size)return;for(let i=0;i<80;i++){if(el.scrollWidth<=el.clientWidth+0.5&&el.scrollHeight<=el.clientHeight+0.5)return;size=Math.max(4,Math.round((size-.4)*10)/10);el.style.fontSize=size+'pt';if(size<=4)return}}
function currentLabelPattern(){const picked=document.querySelector('input[name="labelpattern"]:checked');return picked&&picked.value==='3'?'3':'4'}
function applyLabelPatternUi(pattern){const three=String(pattern)==='3';const panel=$('#labeladdresspanel');if(panel)panel.classList.toggle('labelpattern3',three);if(three){$('#labelcards')?.querySelectorAll('[data-key="management"],[data-key="department"]').forEach(el=>{el.value=''})}}
function setLabelPattern(pattern){const want=String(pattern)==='3'?'3':'4';document.querySelectorAll('input[name="labelpattern"]').forEach(el=>{el.checked=el.value===want});applyLabelPatternUi(want)}
function addressTags(list,pattern='4'){const lines=String(pattern)==='3'?'3':'4';const pages=[];for(let i=0;i<list.length;i+=4){const page=document.createElement('section');page.className='labelpage'+(lines==='3'?' labelpage3':'');for(let n=0;n<4;n++){const order=list[i+n];const tag=document.createElement('div');tag.className=order?'tag':'tag tagempty';if(lines==='3')tag.classList.add('taglines3');const withJob=!order||(typeof labelPrintShowsRequest==='function'?labelPrintShowsRequest(order.request):String(order.request||'').trim()!=='表示なし');if(order&&!withJob)tag.classList.add('taghidejob');if(order){const body=document.createElement('div');body.className='tagbody';const customer=document.createElement('p');customer.className='tagcustomer';customer.textContent=order.customer||'';const who=document.createElement('p');who.className='tagwho';const raw=String(order.employee||'').trim().replace(/様$/,'');if(raw){const name=document.createElement('span');name.className='tagname';name.textContent=raw;const sama=document.createElement('span');sama.className='tagsama';sama.textContent='様';who.append(name,sama)}const job=document.createElement('p');job.className='tagjob';job.textContent=order.request||'';if(lines==='3'){for(const [node,extra] of [[customer,''],[who,'nameband']]){const band=document.createElement('div');band.className='tagband'+(extra?' '+extra:'');band.append(node);body.append(band)}if(withJob)tag.append(body,job);else tag.append(body)}else{const mid=document.createElement('div');mid.className='tagmid';const management=String(order.management||'').trim();const dept=document.createElement('p');dept.className='tagdept';dept.textContent=order.department||'';if(management){mid.classList.add('hassplit');const code=document.createElement('p');code.className='tagcode';code.textContent=management;mid.append(code,dept)}else mid.append(dept);for(const [node,extra] of [[customer,''],[mid,''],[who,'nameband']]){const band=document.createElement('div');band.className='tagband'+(extra?' '+extra:'');band.append(node);body.append(band)}if(withJob)tag.append(body,job);else tag.append(body)}}page.append(tag)}pages.push(page)}fitAddressTags(pages);return pages}
function fitAddressTags(pages){
 if(!pages?.length)return;
 let host=$('#labelfit');
 if(!host){host=document.createElement('iframe');host.id='labelfit';host.setAttribute('aria-hidden','true');host.style.cssText='position:fixed;left:-12000px;top:0;width:297mm;height:210mm;border:0;visibility:hidden';document.body.append(host)}
 const doc=host.contentDocument;
 doc.open();
 doc.write(`<!doctype html><html><head><meta charset="utf-8"><style>${labelPrintCss}</style></head><body></body></html>`);
 doc.close();
 const body=doc.body;
 body.replaceChildren(...pages);
 void body.offsetHeight;
 const mm=px=>px*25.4/96;
 for(const tag of body.querySelectorAll('.tag:not(.tagempty)')){
  const bands=[...tag.querySelectorAll('.tagband')];
  const lines3=tag.classList.contains('taglines3');
  if(lines3?bands.length<2:bands.length<3)continue;
  const customer=tag.querySelector('.tagcustomer'),dept=tag.querySelector('.tagdept'),code=tag.querySelector('.tagcode'),who=tag.querySelector('.tagwho'),job=tag.querySelector('.tagjob');
  const boxW=el=>{const s=doc.defaultView.getComputedStyle(el);return Math.max(8,mm(el.clientWidth-parseFloat(s.paddingLeft)-parseFloat(s.paddingRight))-2.5)};
  const boxH=el=>{const s=doc.defaultView.getComputedStyle(el);return Math.max(3,mm(el.clientHeight-parseFloat(s.paddingTop)-parseFloat(s.paddingBottom))-1)};
  const raw=who.querySelector('.tagname')?.textContent||'';
  const customerText=customer.textContent||'';
  const customerLen=[...customerText.replace(/\s/g,'')].length;
  const customerCap=lines3?(customerLen<=4?56:customerLen<=6?48:customerLen<=8?42:36):(customerLen<=4?48:customerLen<=6?42:customerLen<=8?36:32);
  const customerSize=fitLabelText(customerText,boxW(bands[0]),boxH(bands[0])*.92,customerCap);
  const nameBand=bands[lines3?1:2];
  const nameLen=[...raw.replace(/\s/g,'')].length;
  const nameCap=lines3?(nameLen<=2?78:nameLen<=4?70:58):(nameLen<=2?68:nameLen<=4?60:50);
  const whoSize=raw?fitWhoSize(raw,boxW(nameBand),boxH(nameBand)*.92,nameCap):0;
  const jobSize=job?fitLabelText(job.textContent,boxW(job),boxH(job)*.95,lines3?36:28):0;
  if(customerSize)customer.style.fontSize=customerSize+'pt';
  if(whoSize)who.style.fontSize=whoSize+'pt';
  if(jobSize)job.style.fontSize=jobSize+'pt';
  clampLabel(customer);clampLabel(who);if(job)clampLabel(job);
  if(!lines3){
   const deptSize=fitLabelText(dept.textContent,boxW(code?dept:bands[1]),boxH(bands[1])*.92,30);
   const codeSize=code?fitLabelText(code.textContent,boxW(code),boxH(bands[1])*.92,30):0;
   if(deptSize)dept.style.fontSize=deptSize+'pt';
   if(codeSize)code.style.fontSize=codeSize+'pt';
   clampLabel(dept);if(code)clampLabel(code);
  }
 }
 body.replaceChildren();
}
let pendingPrintIds=[],printing=false,reopenEditor=false,printWatch=null;
const previewSteps=[.5,.65,.8,1,1.15,1.3,1.45];
let previewZoom=1.15,previewFit=true;
function clearPrintWatch(){if(printWatch){clearTimeout(printWatch);printWatch=null}}
function unlockPrinting(){clearPrintWatch();pendingPrintIds=[];printing=false}
function armPrintWatch(){clearPrintWatch();printWatch=setTimeout(()=>{printWatch=null;if(!printing||document.body.classList.contains('previewing'))return;pendingPrintIds=[];printing=false;toast('印刷の応答がありませんでした。もう一度お試しください。')},90000)}
function guardPrinting(){if(!printing)return false;if(document.body.classList.contains('previewing')){toast('印刷プレビューを表示中です。閉じてから操作してください。');return true}unlockPrinting();toast('印刷処理が途中で止まっていました。解除したので、もう一度操作してください。');return true}
function wrapPreviewPages(){
 const area=$('#printarea');
 [...area.children].forEach((sheet,i)=>{
  const landscape=sheet.classList.contains('labelpage');
  const page=document.createElement('div');page.className='previewpage'+(landscape?' previewlandscape':'');
  page.dataset.caption=`${i+1}ページ ／ A4 ${landscape?'横（297 × 210 mm）':'縦（210 × 297 mm）'}`;
  sheet.before(page);page.append(sheet);
 });
}
function applyPreviewZoom(){
 if(!document.body.classList.contains('previewing'))return;
 const bar=$('#previewbar'),area=$('#printarea');
 document.body.style.setProperty('--preview-top',bar.offsetHeight+'px');
 const pages=[...area.querySelectorAll('.previewpage')];
 const widest=Math.max(1,...pages.map(p=>p.offsetWidth));
 if(previewFit)previewZoom=Math.max(.2,Math.min(1.15,(area.clientWidth-64)/widest));
 document.body.style.setProperty('--preview-zoom',String(previewZoom));
 $('#previewscale').textContent=Math.round(previewZoom*100)+'%';
 $('#previewsmaller').disabled=previewZoom<=previewSteps[0];
 $('#previewlarger').disabled=previewZoom>=previewSteps.at(-1);
 $('#previewfit').setAttribute('aria-pressed',String(previewFit));
 pages.forEach(page=>{
  const sheet=page.firstElementChild;
  const available=(page.classList.contains('previewlandscape')?200:273)*96/25.4;
  const overflow=sheet.offsetHeight>available+1;
  page.classList.toggle('previewoverflow',overflow);
  page.dataset.warning=overflow?'内容がA4の印刷範囲を超えています。印刷時は複数ページになります。':'';
 });
}
function openPrintPreview(){reopenEditor=!!$('#editor')?.open;if(reopenEditor)$('#editor').close();wrapPreviewPages();document.body.classList.add('previewing');$('#previewbar').hidden=false;$('#previewprint').hidden=draftPreview||previewChoice;$('#previewchoiceprint').hidden=draftPreview||!previewChoice;showPreviewKind(previewShow);const tip=$('#previewbar small');if(tip){const labelsOnly=!!$('#printarea').querySelector('.labelpage')&&!$('#printarea').querySelector('.papersheet');tip.textContent=labelsOnly?'白い部分が用紙です。Chrome／Edgeでは「その他の設定」→「ヘッダーとフッター」をオフにしてください。画面の拡大率は印刷に影響しません。':'白い部分が用紙です。画面の拡大率は印刷倍率に影響しません。'}previewFit=true;applyPreviewZoom();$('#printarea').scrollTop=0;$('#printarea').scrollLeft=0}
new ResizeObserver(()=>applyPreviewZoom()).observe($('#previewbar'));
window.addEventListener('resize',applyPreviewZoom);
function closePrintPreview(){resetImportedAddressPreview();draftPreview=false;document.body.classList.remove('draftpreview');document.body.classList.remove('previewing');$('#previewbar').hidden=true;previewChoice=false;previewOrder=null;previewShow='sheet';$('#previewprint').hidden=false;$('#previewchoiceprint').hidden=true;$('#previewchoiceprint').textContent='印刷';$('#previewseesheet').hidden=true;$('#previewseelabel').hidden=true;const reopen=reopenEditor;reopenEditor=false;if(reopen)$('#editor').showModal()}
let draftPreview=false;
let previewChoice=false,previewOrder=null,previewShow='sheet';
function showPreviewKind(kind){
 previewShow=kind==='label'?'label':'sheet';
 const choice=previewChoice;
 $('#previewseesheet').hidden=!choice;
 $('#previewseelabel').hidden=!choice;
 $('#previewseesheet').setAttribute('aria-pressed',String(choice&&previewShow==='sheet'));
 $('#previewseelabel').setAttribute('aria-pressed',String(choice&&previewShow==='label'));
 if(choice)$('#previewchoiceprint').textContent='印刷';
 $('#printarea').querySelectorAll('.previewpage').forEach(page=>{
  const label=page.classList.contains('previewlandscape');
  page.hidden=choice&&(previewShow==='sheet'?label:!label);
 });
}
function openFloorSheetPreview(order){if(!order)return;previewChoice=true;previewOrder=order;previewShow='sheet';queuePrint([order],false,true,true)}
const importedAddressFields=[['customer','顧客名'],['management','管理番号'],['department','部署名'],['employee','氏名'],['request','受付内容']];
let importedAddressRows=null;

/* 宛名一括編集の文字欄。14px から始め、scrollWidth が clientWidth を超えるときだけ 1px ずつ下げ、10px で止める。
   measure(el, size) を渡すと幅の計測だけ差し替えられ、値は変えない。 */
function fitAddressInputFont(el, measure){
  const max=14, min=10;
  if(!el) return max;
  const read=typeof measure==='function'?measure:(node,size)=>{
    node.style.fontSize=size+'px';
    return {scrollWidth:node.scrollWidth, clientWidth:node.clientWidth};
  };
  let size=max;
  for(let step=0; step<=max-min; step++){
    const box=read(el, size)||{};
    const scrollWidth=Number(box.scrollWidth)||0;
    const clientWidth=Number(box.clientWidth)||0;
    if(scrollWidth<=clientWidth){
      el.style.fontSize=size+'px';
      return size;
    }
    if(size<=min) break;
    size-=1;
  }
  el.style.fontSize=min+'px';
  return min;
}

function resetImportedAddressPreview(){
 importedAddressRows=null;
 const dialog=$('#addressprevieweditor');
 if(dialog?.open)dialog.close();
 const button=$('#previeweditaddresses');
 if(button)button.hidden=true;
}

function openImportedAddressPreview(addresses){
 queuePrint(addresses,true,true,true,false,'4',true);
}

function importedAddressAddedNumber(label){
 const match=String(label||'').match(/^追加(\d+)$/);
 return match?Number(match[1]):0;
}
function nextImportedAddressAddedNumber(){
 let max=0;
 for(const row of importedAddressRows||[]){
  if(row.added)max=Math.max(max,importedAddressAddedNumber(row.source_file));
 }
 $('#addresspreviewrows')?.querySelectorAll('tr[data-added="1"] th').forEach(th=>{
  max=Math.max(max,importedAddressAddedNumber(th.textContent));
 });
 return max+1;
}
function importedAddressPreviewRowHtml(row,i){
 const number=i+1;
 const added=!!row.added;
 const heading=added?(row.source_file||('追加'+number)):(row.source_file||number+'件目');
 return `<tr${added?' data-added="1"':''}><td><input type="checkbox" name="include" aria-label="${number}行目を印刷" ${row.include?'checked':''}></td>
    <th scope="row">${esc(heading)}</th>
    ${importedAddressFields.map(([key,label])=>`<td><input type="text" name="${key}" aria-label="${number}行目の${label}" value="${esc(row[key])}"></td>`).join('')}
    <td>${added?'<button type="button" class="addresspreviewdelete">削除</button>':''}</td></tr>`;
}
function readImportedAddressPreviewRows(){
 const originals=(importedAddressRows||[]).filter(row=>!row.added);
 let originalIndex=0;
 return [...$('#addresspreviewrows').rows].map(tr=>{
  const added=tr.dataset.added==='1';
  const base=added?{added:true,source_file:tr.querySelector('th')?.textContent||''}:(originals[originalIndex++]||{});
  return {
   ...base,
   include:tr.querySelector('[name="include"]').checked,
   ...Object.fromEntries(importedAddressFields.map(([key])=>[key,tr.querySelector('[name="'+key+'"]').value.trim()])),
  };
 });
}

$('#previeweditaddresses').onclick=()=>{
 if(!importedAddressRows || !document.body.classList.contains('previewing'))return;
 $('#addresspreviewrows').innerHTML=importedAddressRows.map((row,i)=>importedAddressPreviewRowHtml(row,i)).join('');
 $('#addresspreviewerror').textContent='';
 $('#addressprevieweditor').showModal();
 const fit=()=>$('#addresspreviewrows').querySelectorAll('input[type="text"]').forEach(el=>fitAddressInputFont(el));
 fit();
 requestAnimationFrame(fit);
};

$('#addresspreviewrows').addEventListener('input',event=>{
 const el=event.target;
 if(el&&el.matches&&el.matches('input[type="text"]'))fitAddressInputFont(el);
});
$('#addresspreviewrows').addEventListener('click',event=>{
 const button=event.target.closest?.('button.addresspreviewdelete');
 if(!button)return;
 const tr=button.closest('tr');
 if(tr?.dataset.added==='1')tr.remove();
});
$('#addresspreviewaddrow').onclick=()=>{
 if(!importedAddressRows||!$('#addressprevieweditor')?.open)return;
 const addedNumber=nextImportedAddressAddedNumber();
 const row={added:true,include:true,source_file:'追加'+addedNumber};
 importedAddressFields.forEach(([key])=>{row[key]=''});
 const index=$('#addresspreviewrows').rows.length;
 $('#addresspreviewrows').insertAdjacentHTML('beforeend',importedAddressPreviewRowHtml(row,index));
 $('#addresspreviewrows').rows[index].querySelectorAll('input[type="text"]').forEach(el=>fitAddressInputFont(el));
};

$('#addresspreviewcancel').onclick=()=>$('#addressprevieweditor').close();
$('#addresspreviewform').onsubmit=event=>{
 event.preventDefault();
 if(!importedAddressRows)return;
 const updated=readImportedAddressPreviewRows();
 if(updated.some(row=>row.added&&row.include&&importedAddressFields.every(([key])=>!row[key]))){
  $('#addresspreviewerror').textContent='空の宛名枠があります。入力するかチェックを外してください。';
  return;
 }
 const included=updated.filter(row=>row.include);
 if(!included.length){
  $('#addresspreviewerror').textContent='印刷する宛名を1件以上選んでください。';
  return;
 }
 const pages=addressTags(included,'4');
 importedAddressRows=updated;
 const area=$('#printarea');
 area.replaceChildren(...pages);
 wrapPreviewPages();
 $('#addressprevieweditor').close();
 applyPreviewZoom();
 area.scrollTop=area.scrollLeft=0;
 $('#previeweditaddresses').focus();
};

function queuePrint(list,labelsOnly,previewOnly=false,includeLabels=true,confirmationOnly=false,labelPattern='4',editableAddresses=false){
 if(!list.length)return;
 if(guardPrinting())return;
 // labelOrders() keeps null slots for blank print positions; skip those here.
 draftPreview=confirmationOnly||list.some(o=>o&&o.status==='下書き');
 if(draftPreview){previewOnly=true;labelsOnly=false;includeLabels=false;previewChoice=false;previewOrder=null}
 document.body.classList.toggle('draftpreview',draftPreview);
 printing=true;pendingPrintIds=labelsOnly||draftPreview?[]:list.filter(Boolean).map(o=>o.id);
 try{
  $('#printarea').replaceChildren(...(labelsOnly?addressTags(list,labelPattern):[...list.map(printedSheet),...(includeLabels?addressTags(list,'4'):[])]));
  if(previewOnly){
   if(editableAddresses&&labelsOnly){
    importedAddressRows=list.map(row=>({...row,include:true}));
    $('#previeweditaddresses').hidden=false;
   }
   openPrintPreview();return;
  }
  // Close the modal before printing so its backdrop cannot cover the paper.
  reopenEditor=!!$('#editor')?.open;
  if(reopenEditor)$('#editor').close();
  if(labelsOnly){printLabelFrame();return}
  armPrintWatch();
  window.print();
 }catch(e){
  unlockPrinting();closePrintPreview();$('#printarea').replaceChildren();
  toast('印刷画面を開けませんでした。もう一度お試しください。');
 }
}
window.addEventListener('afterprint',()=>{const ids=pendingPrintIds;clearPrintWatch();pendingPrintIds=[];printing=false;closePrintPreview();$('#printarea').replaceChildren();if(!ids.length)return;api('/api/orders/printed',{ids}).then(r=>{for(const o of r.orders){const i=orders.findIndex(x=>x.id===o.id);if(i>=0)orders[i]=o;if(editing?.id===o.id)editing=structuredClone(o)}render();toast(ids.length===1?'印刷したことを記録しました。':`${ids.length}件を印刷済みにしました。作業状況は変えていません。`)}).catch(e=>toast(e.message))});
$('#previewprint').onclick=()=>{if(draftPreview||!document.body.classList.contains('previewing'))return;if($('#printarea').querySelector('.labelpage')&&!$('#printarea').querySelector('.papersheet'))printLabelFrame();else{armPrintWatch();window.print()}};
$('#previewseesheet').onclick=()=>{showPreviewKind('sheet');previewFit=true;applyPreviewZoom();$('#printarea').scrollTop=0;$('#printarea').scrollLeft=0};
$('#previewseelabel').onclick=()=>{if(!$('#printarea .labelpage')){toast('宛名に入れる内容がありません。');return}showPreviewKind('label');previewFit=true;applyPreviewZoom();$('#printarea').scrollTop=0;$('#printarea').scrollLeft=0};
$('#previewchoiceprint').onclick=()=>{if(draftPreview||!document.body.classList.contains('previewing'))return;if(previewShow==='label'){if(!previewOrder)return;const pages=addressTags([previewOrder]);if(!pages.length){toast('宛名に入れる内容がありません。');return}printLabelFrame(pages,true);return}armPrintWatch();window.print()};
const labelPrintCss=`@page{size:A4 landscape;margin:0}html,body{margin:0;padding:0;background:#fff;width:297mm;min-height:210mm}*{box-sizing:border-box}.labelpage{width:297mm;height:210mm;margin:0 auto;padding:5mm 8mm;box-sizing:border-box;display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);grid-template-rows:minmax(0,1fr) minmax(0,1fr);position:relative;overflow:hidden;break-after:page;page-break-after:always;background:#fff}.labelpage:last-child{break-after:auto;page-break-after:auto}.labelpage::before,.labelpage::after{content:"";position:absolute;z-index:3;pointer-events:none}.labelpage::before{left:8mm;right:8mm;top:50%;border-top:1px dashed #000}.labelpage::after{top:5mm;bottom:5mm;left:50%;border-left:1px dashed #000}.tag{min-width:0;min-height:0;height:100%;display:flex;flex-direction:column;overflow:hidden;text-align:center;color:#000;padding:2.5mm 4mm;box-sizing:border-box}.tagbody{flex:1 1 auto;min-height:0;width:100%;display:grid;grid-template-rows:31fr 18fr 47fr}.tagband{min-width:0;min-height:0;height:auto;max-height:none;display:flex;align-items:center;justify-content:center;overflow:hidden;padding:1.5mm 2mm;box-sizing:border-box}.tagband:nth-child(1){justify-content:flex-start;padding-left:8mm}.tagband:nth-child(2){align-items:flex-start;padding-top:1.5mm}.nameband{align-items:center;padding:1.5mm 2mm 2mm}.tagmid{width:100%;height:100%;min-width:0;display:flex;align-items:center;justify-content:center}.tagmid.hassplit{display:grid;grid-template-columns:24% minmax(0,1fr);align-items:center;column-gap:2mm;padding-left:14mm}.tagcustomer,.tagdept,.tagcode,.tagjob,.tagwho{margin:0;width:100%;max-width:100%;max-height:100%;font-weight:700;line-height:1.05;overflow:hidden;text-align:center}.tagcustomer{text-align:left}.tagwho{display:flex;justify-content:center;align-items:center;gap:.5em}.tagname,.tagsama{min-width:0;white-space:nowrap}.tagcustomer,.tagdept,.tagcode,.tagjob{white-space:nowrap}.tagjob{flex:0 0 18%;height:auto;max-height:none;display:flex;align-items:center;justify-content:center;padding:1mm 2mm 1.6mm;letter-spacing:.04em;box-sizing:border-box}.tag.taglines3 .tagbody{grid-template-rows:40fr 42fr}.tag.taglines3 .tagjob{flex:0 0 28%}.tag.taghidejob .tagbody{flex:1 1 auto;min-height:0}.tag.taglines3 .tagband:nth-child(1){justify-content:flex-start;padding-left:8mm}.tag.taglines3 .nameband{align-items:center}.noticepage{display:flex!important;grid-template-columns:none!important;grid-template-rows:none!important;flex-direction:column;align-items:center;justify-content:center;gap:10mm;padding:12mm 16mm;box-sizing:border-box;text-align:center;overflow:hidden}.noticepage::before,.noticepage::after{display:none!important;content:none!important}.noticebody{width:100%;height:100%;min-height:0;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:12mm;overflow:hidden}.noticeto,.noticeline,.noticeask{margin:0;width:100%;max-width:100%;font-weight:700;line-height:1.15;overflow:hidden;white-space:nowrap;text-align:center}.noticeto{letter-spacing:.04em}.noticeline{letter-spacing:.02em}.noticeask{letter-spacing:.08em}body{font-family:"BIZ UDPGothic","Yu Gothic UI","Yu Gothic",Meiryo,sans-serif}`;
function printLabelFrame(pages,keep){const list=pages||[...$('#printarea').querySelectorAll('.labelpage')];if(!list.length){toast('宛名に入れる内容がありません。');return}let frame=$('#labelframe');if(!frame){frame=document.createElement('iframe');frame.id='labelframe';frame.setAttribute('aria-hidden','true');frame.style.cssText='position:fixed;left:-12000px;top:0;width:297mm;height:210mm;border:0';document.body.append(frame)}const doc=frame.contentDocument;doc.open();doc.write(`<!doctype html><html><head><meta charset="utf-8"><title></title><style>${labelPrintCss}</style></head><body>${list.map(page=>page.outerHTML).join('')}</body></html>`);doc.close();const win=frame.contentWindow;const finish=()=>{win.removeEventListener('afterprint',finish);if(!keep)window.dispatchEvent(new Event('afterprint'))};win.addEventListener('afterprint',finish);if(!keep)armPrintWatch();win.focus();try{win.print()}catch(e){win.removeEventListener('afterprint',finish);if(!keep){unlockPrinting();closePrintPreview();$('#printarea').replaceChildren()}toast('印刷画面を開けませんでした。もう一度お試しください。')}}
$('#previewclose').onclick=()=>{unlockPrinting();closePrintPreview();$('#printarea').replaceChildren()};
$('#previewlarger').onclick=()=>{previewFit=false;previewZoom=previewSteps.find(z=>z>previewZoom+.001)??previewSteps.at(-1);applyPreviewZoom()};
$('#previewsmaller').onclick=()=>{previewFit=false;previewZoom=[...previewSteps].reverse().find(z=>z<previewZoom-.001)??previewSteps[0];applyPreviewZoom()};
$('#previewfit').onclick=()=>{previewFit=true;applyPreviewZoom();$('#printarea').scrollLeft=0};
$('#print').onclick=()=>{if(dirty){$('#formerror').textContent='印刷する前に変更を保存してください。';$('#formerror').scrollIntoView();return}if(!editing?.id)return;queuePrint([editing],false,false,false)};
function currentPreviewOrder(){
 if(editorReadOnly())return structuredClone(editing);
 const values=gather(editing?.status||'下書き');
 const order={...structuredClone(editing||{}),...values,assigneeName:values.owner||''};
 order.items=[...$('#items').querySelectorAll('.item')].map(row=>{
  const item={};row.querySelectorAll('[data-key]').forEach(el=>{item[el.dataset.key]=el.dataset.key==='quantity'?(el.value===''?'':Number(el.value)):el.value.trim()});return item;
 });
 return order;
}
$('#largepreview').onclick=()=>{
 const order=currentPreviewOrder();if(!order)return;
 $('#formerror').textContent='';
 queuePrint([order],false,true,false,dirty||!editing?.id);
};
function syncPreviewButton(){$('#largepreview').hidden=false}
new MutationObserver(syncPreviewButton).observe($('#print'),{attributes:true,attributeFilter:['hidden']});syncPreviewButton();
$('#printlabelsheet').onclick=()=>{if(dirty){$('#formerror').textContent='印刷する前に変更を保存してください。';$('#formerror').scrollIntoView();return}if(!editing?.id)return;queuePrint([editing],true)};
const labelPlaces=['左上','右上','左下','右下'];
function labelCard(){const el=document.createElement('tr');el.className='labelcard';el.innerHTML='<td class="labelposition"></td><td><input aria-label="顧客名" data-key="customer" maxlength="40" list="customers" autocomplete="off"></td><td class="labelcol-mid"><input aria-label="管理番号" data-key="management" maxlength="20" autocomplete="off"></td><td class="labelcol-mid"><input aria-label="部署名" data-key="department" maxlength="40" autocomplete="off"></td><td><input aria-label="氏名" data-key="employee" maxlength="20" placeholder="様は自動で付きます" autocomplete="off"></td><td><select aria-label="受付内容" data-key="request"><option>新規</option><option>サイズ交換</option><option selected>消耗・破損交換</option><option>追加・補充</option><option>復職</option><option>異動・移動</option><option>その他</option><option>不明</option><option>表示なし</option></select></td><td><button type="button" class="quiet labelclear">クリア</button></td>';el.querySelector('.labelclear').onclick=()=>{el.querySelectorAll('input').forEach(input=>input.value='');el.querySelector('[data-key="request"]').value='消耗・破損交換'};return el}

function renumberLabelCards(){[...$('#labelcards').children].forEach((card,i)=>{const page=Math.floor(i/4)+1;card.querySelector('.labelposition').textContent=`${page}枚目・${labelPlaces[i%4]}`})}
let appliedLabelCustomer='';
function resetLabelCustomerBatch(){
 appliedLabelCustomer='';
}
let labelBarcodeRevision=0;
function resetLabelCards(){
 resetLabelCustomerBatch();
 labelBarcodeRevision++;
 const webBarcode=$('#labelwebbarcode');if(webBarcode)webBarcode.value='';
 const webStatus=$('#labelwebbarcodestatus');if(webStatus)webStatus.textContent='';
 $('#labelbarcode').value='';
 $('#labelbarcodestatus').textContent='';
 const box=$('#labelcards');
 box.replaceChildren();
 for(let i=0;i<4;i++)box.append(labelCard());
 renumberLabelCards();
}
function labelOrders(){const list=[...$('#labelcards').querySelectorAll('.labelcard')].map(card=>{const order={};card.querySelectorAll('[data-key]').forEach(el=>order[el.dataset.key]=el.value.trim());const address=['customer','management','department','employee'].some(key=>order[key]);return address?order:null});while(list.length>4&&list.slice(0,4).every(order=>!order))list.splice(0,4);while(list.length>4&&list.slice(-4).every(order=>!order))list.splice(-4,4);return list.some(Boolean)?list:[]}
resetLabelCards();
$('#labeladd').onclick=()=>{
 const box=$('#labelcards');
 if(box.children.length>=40){toast('一度に印刷できるのは40件までです。');return}
 for(let i=0;i<4;i++){
  const card=labelCard();
  card.querySelector('[data-key="customer"]').value=appliedLabelCustomer;
  box.append(card);
 }
 renumberLabelCards();
 box.lastElementChild.querySelector('input').focus();
};
function applyLabelCustomerFromFirstRow(){
 const cards=[...$('#labelcards').querySelectorAll('.labelcard')];
 const first=cards[0]&&cards[0].querySelector('[data-key="customer"]');
 const customer=String(first&&first.value||'').trim();
 if(!customer){toast('一行目の顧客名を入力してください。');if(first)first.focus();return}
 const fields=cards.map(card=>card.querySelector('[data-key="customer"]')).filter(Boolean);
 if(fields.some(field=>field.value.trim()&&field.value.trim()!==customer)&&
    !confirm('入力済みの顧客名も置き換えますか？'))return;
 fields.forEach(field=>{field.value=customer});
 appliedLabelCustomer=customer;
 toast('全行に顧客名を適用しました。次の用紙にも入力されます。');
}
$('#labelcustomerapply').onclick=applyLabelCustomerFromFirstRow;
$('#labelreset').onclick=()=>{if(labelOrders().length&&!confirm('入力した宛名をすべて消しますか？'))return;resetLabelCards()};
$('#labelprint').onclick=()=>{const list=labelOrders();if(!list.length){toast('宛名に入れる内容がありません。');return}if(list.length>40){toast('一度に印刷できるのは40件までです。');return}queuePrint(list,true,true,true,false,currentLabelPattern())};
const labelKeys=typeof LABEL_PASTE_KEYS!=='undefined'?LABEL_PASTE_KEYS:['customer','management','department','employee','request'];
const labelRequestDefault=typeof LABEL_REQUEST_DEFAULT!=='undefined'?LABEL_REQUEST_DEFAULT:'消耗・破損交換';
function ensureLabelCardCount(need){
 const box=$('#labelcards');
 const want=Math.min(typeof LABEL_PASTE_MAX_ROWS!=='undefined'?LABEL_PASTE_MAX_ROWS:40,Math.max(4,need|0));
 let target=want;while(target%4)target+=1;target=Math.min(typeof LABEL_PASTE_MAX_ROWS!=='undefined'?LABEL_PASTE_MAX_ROWS:40,target);
 while(box.children.length<target)box.append(labelCard());
 renumberLabelCards();
}
function firstEmptyAddressCard(box){
 return [...box.children].find(card=>[...card.querySelectorAll('input')].every(input=>!input.value.trim())&&
  card.querySelector('[data-key="request"]').value===labelRequestDefault);
}
let labelBarcodeQueue=Promise.resolve();
function fillAddressCardFromLookup(address,status,revision){
 if(revision!==labelBarcodeRevision)return false;
 if(currentLabelPattern()==='3'&&(address.management||(address.original_customer&&address.customer!==address.original_customer))){
  setLabelPattern('4');
 }
 const threeLines=currentLabelPattern()==='3';
 const keys=threeLines?['customer','employee']:['customer','management','department','employee'];
 if(threeLines)address.customer=address.original_customer||address.customer;
 if(!keys.some(key=>String(address[key]||'').trim())){
  status.textContent='このバーコードの宛名情報が見つかりません。';
  return false;
 }
 const box=$('#labelcards');
 const limit=typeof LABEL_PASTE_MAX_ROWS!=='undefined'?LABEL_PASTE_MAX_ROWS:40;
 let card=firstEmptyAddressCard(box);
 if(!card&&box.children.length<limit){
  const first=box.children.length;
  ensureLabelCardCount(first+1);
  card=box.children[first];
 }
 if(!card){status.textContent='一度に印刷できるのは40件までです。';return false}
 for(const key of keys)card.querySelector(`[data-key="${key}"]`).value=address[key]||'';
 status.textContent=`${card.querySelector('.labelposition').textContent}に宛名を入力しました。`;
 return true;
}
function addressFromWebOrder(order){
 return {
  customer:String(order&&order.customer||''),
  original_customer:String(order&&order.customer||''),
  department:String(order&&order.department||''),
  management:String(order&&order.management||''),
  employee:String(order&&order.employee||''),
 };
}
async function lookupLabelAddressWebOrder(code){
 if(typeof lookupLabelTicketOrderByBarcode==='function'){
  const hit=await lookupLabelTicketOrderByBarcode(code);
  if(hit)return hit;
 }
 try{
  const data=await api('/api/address-labels/web-barcode?code='+encodeURIComponent(code));
  if(data&&(data.customer||data.department||data.management||data.employee||data.found))return data;
 }catch(err){
  if(err&&err.status===404)return null;
  throw err;
 }
 return null;
}
function bindLabelAddressBarcodeForm(formSel,inputSel,statusSel,lookup){
 const form=$(formSel);if(!form)return;
 form.onsubmit=event=>{
  event.preventDefault();
  const input=$(inputSel);
  const status=$(statusSel);
  if(!input||!status)return;
  const raw=String(input.value||'');
  const code=lookup.normalize(raw);
  if(!code)return;
  const revision=labelBarcodeRevision;
  input.value='';
  input.focus();
  labelBarcodeQueue=labelBarcodeQueue.then(async()=>{
   if(revision!==labelBarcodeRevision)return;
   const box=$('#labelcards');
   const limit=typeof LABEL_PASTE_MAX_ROWS!=='undefined'?LABEL_PASTE_MAX_ROWS:40;
   if(!firstEmptyAddressCard(box)&&box.children.length>=limit){
    status.textContent='一度に印刷できるのは40件までです。';
    return;
   }
   status.textContent=lookup.pending;
   try{
    const address=await lookup.fetch(code);
    if(revision!==labelBarcodeRevision)return;
    if(!address){
     status.textContent=lookup.missing;
     return;
    }
    fillAddressCardFromLookup(address,status,revision);
   }catch(err){
    if(revision===labelBarcodeRevision)status.textContent=err.message;
   }
  });
 };
}
bindLabelAddressBarcodeForm('#labelwebbarcodeform','#labelwebbarcode','#labelwebbarcodestatus',{
 pending:'指示書を照会しています…',
 missing:'このバーコードの指示書が見つかりません。',
 normalize:raw=>{let code=String(raw||'').normalize('NFKC').replace(/[\u2010-\u2015\u2212\u30fc\uff0d\uff70]/g,'-').trim();return code.replace(/^\*+/,'').replace(/\*+$/,'').trim()},
 fetch:async code=>{
  const order=await lookupLabelAddressWebOrder(code);
  return order?addressFromWebOrder(order):null;
 },
});
bindLabelAddressBarcodeForm('#labelbarcodeform','#labelbarcode','#labelbarcodestatus',{
 pending:'宛名を照会しています…',
 missing:'このバーコードの宛名情報が見つかりません。',
 normalize:raw=>String(raw||'').normalize('NFKC').replace(/[\u2010-\u2015\u2212\u30fc\uff0d\uff70]/g,'-').trim(),
 fetch:code=>api('/api/address-labels/barcode?code='+encodeURIComponent(code)),
});
function applyLabelPasteUpdates(updates){
 const box=$('#labelcards');
 for(const item of updates){
  const card=box.children[item.row];if(!card)continue;
  const el=card.querySelector(`[data-key="${item.key}"]`);if(!el)continue;
  if(item.key==='request')el.value=item.value===''?labelRequestDefault:item.value;
  else el.value=item.value;
 }
}
$('#labelcards').addEventListener('paste',e=>{
 const field=e.target&&e.target.closest&&e.target.closest('[data-key]');
 if(!field||!field.closest('.labelcard'))return;
 if(typeof parseLabelClipboard!=='function'||typeof planLabelPaste!=='function')return;
 const text=e.clipboardData?e.clipboardData.getData('text/plain'):'';
 const grid=parseLabelClipboard(text);
 if(!grid)return;
 e.preventDefault();
 const card=field.closest('.labelcard');
 const cards=[...$('#labelcards').querySelectorAll('.labelcard')];
 const originRow=Math.max(0,cards.indexOf(card));
 const originCol=Math.max(0,labelKeys.indexOf(field.dataset.key));
 const planned=planLabelPaste({rows:grid,originRow,originCol,cardCount:cards.length});
 if(!planned.ok){toast(planned.message);return}
 const readCurrent=(row,key)=>{
  const el=cards[row]&&cards[row].querySelector(`[data-key="${key}"]`);
  return el?el.value:'';
 };
 if(typeof labelPasteNeedsConfirm==='function'&&labelPasteNeedsConfirm(planned.updates,readCurrent)){
  if(!confirm('貼り付け先に既存の入力があります。置き換えますか？'))return;
 }
 ensureLabelCardCount(planned.needCards);
 applyLabelPasteUpdates(planned.updates);
 toast(`${planned.rowCount}行を宛名に反映しました。`);
});
function applyLabelRequestFromFirstRow(){
 if(typeof planLabelRequestBatch!=='function')return;
 const cards=[...$('#labelcards').querySelectorAll('.labelcard')];
 const first=cards[0]&&cards[0].querySelector('[data-key="request"]');
 const slots=cards.map(card=>{const slot={};card.querySelectorAll('[data-key]').forEach(el=>slot[el.dataset.key]=el.value);return slot});
 const planned=planLabelRequestBatch({request:first?first.value:'',slots});
 if(!planned.ok){toast(planned.message);return}
 const overwrite=planned.targets.some(row=>{
  const current=String(slots[row]&&slots[row].request||'').trim();
  return current&&current!==planned.value;
 });
 if(overwrite&&!confirm(planned.confirmMessage))return;
 for(const row of planned.targets){
  const el=cards[row]&&cards[row].querySelector('[data-key="request"]');
  if(el)el.value=planned.value;
 }
 toast(`${planned.targets.length}件の受付内容を「${planned.value}」に変更しました。`);
}
$('#labelrequestapply').onclick=applyLabelRequestFromFirstRow;
let labelSets=[];
function labelSlots(){return [...$('#labelcards').querySelectorAll('.labelcard')].map(card=>{const slot={};card.querySelectorAll('[data-key]').forEach(el=>slot[el.dataset.key]=el.value.trim());return slot})}
function normalizeLabelPayload(payload){if(Array.isArray(payload))return{pattern:'4',slots:payload};if(payload&&typeof payload==='object')return{pattern:payload.pattern==='3'?'3':'4',slots:Array.isArray(payload.slots)?payload.slots:[]};return{pattern:'4',slots:[]}}function fillLabelCards(slots){resetLabelCustomerBatch();const box=$('#labelcards');const list=Array.isArray(slots)&&slots.length?slots.slice(0,40):[null,null,null,null];while(list.length%4)list.push(null);box.replaceChildren();for(const slot of list){const card=labelCard();if(slot)for(const key of labelKeys){const el=card.querySelector(`[data-key="${key}"]`);if(el)el.value=slot[key]||(key==='request'?'消耗・破損交換':'')}box.append(card)}renumberLabelCards()}
function renderLabelSets(selectId){const list=$('#labellist');if(!list)return;const current=selectId??list.value;list.replaceChildren(new Option('選んでください',''));for(const set of labelSets)list.append(new Option(set.name,set.id));if([...list.options].some(option=>option.value===String(current)))list.value=String(current);const chosen=labelSets.find(set=>set.id===+list.value);if(chosen)$('#labelname').value=chosen.name}
async function loadLabelSets(selectId){if(!currentUser||(currentUser.role!=='owner'&&!currentUser.manage&&currentUser.role!=='floor'&&!['floor2','floor3'].includes(currentUser.role)))return;try{labelSets=await api('/api/label-sets');renderLabelSets(selectId);$('#labelmemoryerror').textContent=''}catch(e){$('#labelmemoryerror').textContent=e.message}}
function chosenLabelSet(){const set=labelSets.find(set=>set.id===+$('#labellist').value);if(!set)throw Error('呼び出す宛名を選んでください。');return set}
$('#labellist').onchange=()=>{const set=labelSets.find(item=>item.id===+$('#labellist').value);if(set)$('#labelname').value=set.name};
$('#labelload').onclick=async()=>{try{const selectedId=+$('#labellist').value;if(!selectedId)throw Error('呼び出す宛名を選んでください。');await loadLabelSets(selectedId);const set=chosenLabelSet();if(labelOrders().length&&!confirm(`「${set.name}」の内容に置き換えますか？`))return;const remembered=normalizeLabelPayload(set.payload);fillLabelCards(remembered.slots);setLabelPattern(remembered.pattern);$('#labelmemoryerror').textContent='';toast('記憶した宛名を呼び出しました。')}catch(e){$('#labelmemoryerror').textContent=e.message}};
async function saveLabelSet(update){try{$('#labelmemoryerror').textContent='';const chosen=update?chosenLabelSet():null;if(update&&!confirm(`「${chosen.name}」を今の入力で上書きしますか？`))return;const saved=await api('/api/label-sets/save',Object.assign({name:$('#labelname').value,slots:labelSlots(),pattern:currentLabelPattern()},update?{id:chosen.id,version:chosen.version}:{}));await loadLabelSets(saved.id);toast('宛名を記憶しました。')}catch(e){$('#labelmemoryerror').textContent=e.message}}
$('#labelsave').onclick=()=>saveLabelSet(false);
$('#labelupdate').onclick=()=>saveLabelSet(true);
$('#labeldelete').onclick=async()=>{try{const set=chosenLabelSet();if(!confirm(`「${set.name}」を削除しますか？今の入力欄はそのまま残ります。`))return;await api('/api/label-sets/delete',{id:set.id,version:set.version});$('#labelname').value='';await loadLabelSets();toast('記憶した宛名を削除しました。')}catch(e){$('#labelmemoryerror').textContent=e.message}};
const NOTICE_DEFAULT_TO=((globalThis.LOCAL_TERMS||{})['label.notice_to']||''),NOTICE_DEFAULT_PLACE='宮の森事務所';
function ensureNoticeDefaults(){const to=$('#noticeto'),place=$('#noticeplace');if(to&&!String(to.value||'').trim())to.value=NOTICE_DEFAULT_TO;if(place&&!String(place.value||'').trim())place.value=NOTICE_DEFAULT_PLACE}
document.querySelectorAll('input[name="labelpattern"]').forEach(el=>{el.addEventListener('change',()=>setLabelPattern(el.value))});
applyLabelPatternUi(currentLabelPattern());
ensureNoticeDefaults();
function setLabelDeskMode(mode){
 const address=mode==='address',notice=mode==='notice',ticket=mode==='ticket',fixed=mode==='fixed',handwrite=mode==='handwrite';
 $('#labelmodeaddress').classList.toggle('on',address);
 $('#labelmodenotice').classList.toggle('on',notice);
 $('#labelmodeticket')?.classList.toggle('on',ticket);
 $('#labelmodefixed')?.classList.toggle('on',fixed);
 $('#labelmodehandwrite')?.classList.toggle('on',handwrite);
 $('#labelmodeaddress').setAttribute('aria-pressed',String(address));
 $('#labelmodenotice').setAttribute('aria-pressed',String(notice));
 $('#labelmodeticket')?.setAttribute('aria-pressed',String(ticket));
 $('#labelmodefixed')?.setAttribute('aria-pressed',String(fixed));
 $('#labelmodehandwrite')?.setAttribute('aria-pressed',String(handwrite));
 $('#labeladdresspanel').hidden=!address;
 $('#labelnoticepanel').hidden=!notice;
 const ticketPanel=$('#labelticketpanel');if(ticketPanel)ticketPanel.hidden=!ticket;
 const fixedPanel=$('#labelfixedpanel');if(fixedPanel)fixedPanel.hidden=!fixed;
 const handwritePanel=$('#labelhandwritepanel');if(handwritePanel)handwritePanel.hidden=!handwrite;
 if(notice){ensureNoticeDefaults();if(!$('#noticedate').value)$('#noticedate').value=today()}
 if(ticket){syncLabelTicketKind();ensureLabelTicketShortageRows()}
 if(fixed){fillFixedLabelFormatSelect();syncFixedLabelRegisterUi();loadFixedLabelFormats()}
}
$('#labelmodeaddress').onclick=()=>setLabelDeskMode('address');
$('#labelmodenotice').onclick=()=>setLabelDeskMode('notice');
$('#labelmodeticket')?.addEventListener('click',()=>setLabelDeskMode('ticket'));
$('#labelmodefixed')?.addEventListener('click',()=>setLabelDeskMode('fixed'));
$('#labelmodehandwrite')?.addEventListener('click',()=>setLabelDeskMode('handwrite'));

function selectedLabelTicketKind(){return document.querySelector('input[name="labelticketkind"]:checked')?.value||'repair'}
function labelTicketPeopleBox(){return $('#labelticketpeople')}
function labelTicketPersonCards(){return [...labelTicketPeopleBox()?.querySelectorAll('.labelticketperson')||[]]}
function labelTicketMaxPeople(){return typeof BOX_TICKET_MANUAL_MAX_PEOPLE==='number'?BOX_TICKET_MANUAL_MAX_PEOPLE:6}
function syncLabelTicketKind(){
 const shortage=selectedLabelTicketKind()==='shortage';
 labelTicketPersonCards().forEach(card=>{
  const box=card.querySelector('.labelticketshortage');
  if(box)box.hidden=!shortage;
  if(shortage)ensureLabelTicketShortageRows(card);
 });
}
function syncLabelTicketPeopleUi(){
 const cards=labelTicketPersonCards();
 const max=labelTicketMaxPeople();
 cards.forEach((card,i)=>{
  const title=card.querySelector('.labelticketperson-title');
  if(title)title.textContent=`${i+1}人目`;
  const remove=card.querySelector('.labelticketperson-remove');
  if(remove)remove.hidden=cards.length<=1;
 });
 const add=$('#ticketaddperson');
 if(add){
  add.disabled=cards.length>=max;
  add.title=cards.length>=max?`最大${max}人までです。`:'';
 }
 const hint=$('#ticketpeoplehint');
 if(hint)hint.textContent=cards.length>=max?`最大${max}人です。これ以上は追加できません。`:`${cards.length} / ${max} 人`;
}
function ensureLabelTicketShortageRows(card){
 const box=card?.querySelector('.tickshortagerows');if(!box)return;
 if(!box.children.length)addLabelTicketShortageRow(card);
}
function addLabelTicketShortageRow(card,data){
 const box=card?.querySelector('.tickshortagerows');if(!box)return;
 const row=document.createElement('div');
 row.className='tickshortagerow';
 row.innerHTML=`<label>商品名<input data-k="name" maxlength="80" value="${esc((data&&data.name)||'')}"></label><label>品番<input data-k="sku" maxlength="40" value="${esc((data&&data.sku)||'')}"></label><label>サイズ<input data-k="size" maxlength="20" value="${esc((data&&data.size)||'')}"></label><label>不足枚数<input data-k="qty" type="number" min="1" step="1" value="${esc((data&&data.qty)!=null?String(data.qty):'')}"></label><button type="button" class="quiet tickshortageremove" aria-label="この行を削除">×</button>`;
 row.querySelector('.tickshortageremove').onclick=()=>{if(box.children.length<=1){row.querySelectorAll('input').forEach(el=>el.value='');return}row.remove()};
 box.append(row);
}
function readLabelTicketShortages(card){
 return [...card?.querySelectorAll('.tickshortagerow')||[]].map(row=>({
  name:row.querySelector('[data-k="name"]')?.value||'',
  sku:row.querySelector('[data-k="sku"]')?.value||'',
  size:row.querySelector('[data-k="size"]')?.value||'',
  qty:row.querySelector('[data-k="qty"]')?.value||'',
 }));
}
function labelTicketPersonHasInput(card){
 const v=(sel)=>String(card.querySelector(sel)?.value||'').trim();
 if(v('[data-k="customer"]')||v('[data-k="employee"]')||v('[data-k="instructionNumber"]')||v('[data-k="request"]')||v('[data-k="markShipDate"]'))return true;
 return readLabelTicketShortages(card).some(s=>s.name||s.sku||s.size||s.qty);
}
function readLabelTicketPeople(){
 return labelTicketPersonCards().map(card=>({
  customer:card.querySelector('[data-k="customer"]')?.value||'',
  employee:card.querySelector('[data-k="employee"]')?.value||'',
  instructionNumber:card.querySelector('[data-k="instructionNumber"]')?.value||'',
  request:card.querySelector('[data-k="request"]')?.value||'',
  markShipDate:card.querySelector('[data-k="markShipDate"]')?.value||'',
  shortages:readLabelTicketShortages(card),
 }));
}
function addLabelTicketPerson(data){
 const box=labelTicketPeopleBox();if(!box)return null;
 if(labelTicketPersonCards().length>=labelTicketMaxPeople())return null;
 const opts=(typeof BOX_TICKET_REQUEST_OPTIONS!=='undefined'?BOX_TICKET_REQUEST_OPTIONS:['新規','サイズ交換','消耗・破損交換','追加・補充','復職','異動・移動','その他'])
  .map(o=>`<option${(data&&data.request)===o?' selected':''}>${esc(o)}</option>`).join('');
 const card=document.createElement('article');
 card.className='labelticketperson';
 card.innerHTML=`<div class="labelticketperson-head"><strong class="labelticketperson-title">1人目</strong><button type="button" class="quiet labelticketperson-remove">この人を削除</button></div><div class="labelticketfields"><label>顧客名<input data-k="customer" maxlength="80" autocomplete="off" value="${esc((data&&data.customer)||'')}"></label><label>個人名<input data-k="employee" maxlength="80" autocomplete="off" value="${esc((data&&data.employee)||'')}"></label><label>指示書番号（任意）<input data-k="instructionNumber" maxlength="40" autocomplete="off" value="${esc((data&&data.instructionNumber)||'')}" placeholder="空欄可"></label><label>依頼内容<select data-k="request"><option value="">選択してください</option>${opts}</select></label><label>マーク出荷日<input data-k="markShipDate" type="date" value="${esc((data&&data.markShipDate)||'')}"></label></div><div class="labelticketshortage" hidden><p class="duehint">不足商品は3件を超えると複数枚になります。</p><div class="tickshortagerows"></div><button type="button" class="quiet tickaddshortage">＋ 不足商品を追加</button></div>`;
 if(data&&data.request)card.querySelector('[data-k="request"]').value=data.request;
 card.querySelector('.tickaddshortage').onclick=()=>addLabelTicketShortageRow(card);
 card.querySelector('.labelticketperson-remove').onclick=()=>{
  if(labelTicketPersonCards().length<=1)return;
  if(labelTicketPersonHasInput(card)&&!confirm('入力済みの人を削除しますか？'))return;
  card.remove();
  syncLabelTicketPeopleUi();
  syncLabelTicketKind();
 };
 box.append(card);
 if(Array.isArray(data&&data.shortages)&&data.shortages.length)data.shortages.forEach(s=>addLabelTicketShortageRow(card,s));
 else ensureLabelTicketShortageRows(card);
 syncLabelTicketPeopleUi();
 syncLabelTicketKind();
 return card;
}
let labelTicketBarcodeRevision=0;
let labelTicketBarcodeQueue=Promise.resolve();
function normalizeLabelTicketBarcode(raw){
 let code=String(raw||'').normalize('NFKC').replace(/[\u2010-\u2015\u2212\u30fc\uff0d\uff70]/g,'-').trim();
 code=code.replace(/^\*+/,'').replace(/\*+$/,'').trim();
 return code;
}
function findLabelTicketOrderByNumber(code,list){
 const want=normalizeLabelTicketBarcode(code);
 if(!want)return null;
 return (Array.isArray(list)?list:[]).find(o=>normalizeLabelTicketBarcode(o&&o.number)===want)||null;
}
async function lookupLabelTicketOrderByBarcode(code){
 const want=normalizeLabelTicketBarcode(code);
 if(!want)return null;
 let hit=findLabelTicketOrderByNumber(want,typeof orders!=='undefined'?orders:[]);
 if(hit)return hit;
 const list=await api('/api/orders');
 return findLabelTicketOrderByNumber(want,list);
}
function labelTicketInstructionTaken(code,exceptCard){
 const want=normalizeLabelTicketBarcode(code);
 if(!want)return false;
 return labelTicketPersonCards().some(card=>{
  if(exceptCard&&card===exceptCard)return false;
  return normalizeLabelTicketBarcode(card.querySelector('[data-k="instructionNumber"]')?.value)===want;
 });
}
function firstEmptyLabelTicketPerson(){
 return labelTicketPersonCards().find(card=>!labelTicketPersonHasInput(card))||null;
}
function setLabelTicketRequestValue(card,request){
 const select=card?.querySelector('[data-k="request"]');if(!select)return;
 const value=String(request||'').trim();
 if(!value){select.value='';return}
 if(![...select.options].some(opt=>opt.value===value||opt.textContent===value)){
  const opt=document.createElement('option');
  opt.value=value;
  opt.textContent=value;
  select.append(opt);
 }
 select.value=value;
}
function fillLabelTicketPersonFromOrder(card,order){
 if(!card||!order)return;
 const set=(key,val)=>{const el=card.querySelector(`[data-k="${key}"]`);if(el)el.value=val||''};
 set('customer',order.customer);
 set('employee',order.employee);
 set('instructionNumber',order.number);
 set('markShipDate',order.markShipDate);
 setLabelTicketRequestValue(card,order.request);
 if(selectedLabelTicketKind()!=='shortage')return;
 const waiting=typeof activeBoxTicketShortages==='function'?activeBoxTicketShortages(order):[];
 const box=card.querySelector('.tickshortagerows');if(!box)return;
 if(!waiting.length){
  ensureLabelTicketShortageRows(card);
  return;
 }
 box.replaceChildren();
 waiting.forEach(s=>addLabelTicketShortageRow(card,{name:s.name||'',sku:s.sku||'',size:s.size||''}));
}
function resetLabelTicketForm(){
 labelTicketBarcodeRevision++;
 labelTicketBarcodeQueue=Promise.resolve();
 const barcode=$('#labelticketbarcode');if(barcode)barcode.value='';
 const status=$('#labelticketbarcodestatus');if(status)status.textContent='';
 const legacyBarcode=$('#labelticketlegacybarcode');if(legacyBarcode)legacyBarcode.value='';
 const legacyStatus=$('#labelticketlegacybarcodestatus');if(legacyStatus)legacyStatus.textContent='';
 const repair=document.querySelector('input[name="labelticketkind"][value="repair"]');
 if(repair)repair.checked=true;
 const box=labelTicketPeopleBox();if(box)box.replaceChildren();
 $('#labelticketerror').textContent='';
 addLabelTicketPerson();
 syncLabelTicketKind();
}
function normalizeLabelTicketIdentity(value){
 return String(value||'').normalize('NFKC').trim();
}
function findLabelTicketPersonByIdentity(customer,person){
 const wantCustomer=normalizeLabelTicketIdentity(customer);
 const wantPerson=normalizeLabelTicketIdentity(person);
 return labelTicketPersonCards().find(card=>
  normalizeLabelTicketIdentity(card.querySelector('[data-k="customer"]')?.value)===wantCustomer&&
  normalizeLabelTicketIdentity(card.querySelector('[data-k="employee"]')?.value)===wantPerson
 )||null;
}
function ensureLabelTicketShortageMode(){
 if(selectedLabelTicketKind()==='shortage')return;
 const radio=document.querySelector('input[name="labelticketkind"][value="shortage"]');
 if(radio)radio.checked=true;
 syncLabelTicketKind();
}
function labelTicketShortageProductKey(name,sku,size){
 return [name,sku,size].map(normalizeLabelTicketIdentity).join('\0');
}
function findLabelTicketMatchingShortageRow(card,item){
 const want=labelTicketShortageProductKey(item.name,item.sku,item.size);
 return [...card.querySelectorAll('.tickshortagerow')].find(row=>
  labelTicketShortageProductKey(
   row.querySelector('[data-k="name"]')?.value,
   row.querySelector('[data-k="sku"]')?.value,
   row.querySelector('[data-k="size"]')?.value
  )===want
 )||null;
}
function findEmptyLabelTicketShortageRow(card){
 return [...card.querySelectorAll('.tickshortagerow')].find(row=>{
  const name=String(row.querySelector('[data-k="name"]')?.value||'').trim();
  const sku=String(row.querySelector('[data-k="sku"]')?.value||'').trim();
  const size=String(row.querySelector('[data-k="size"]')?.value||'').trim();
  return !name&&!sku&&!size;
 })||null;
}
function writeLabelTicketShortageRow(row,data){
 if(!row)return;
 const item=data||{};
 const set=(key,val)=>{const el=row.querySelector('[data-k="'+key+'"]');if(el)el.value=val==null?'':val};
 set('name',item.name||'');
 set('sku',item.sku||'');
 set('size',item.size||'');
 if(item.qty!=null)set('qty',String(item.qty));
}
function bumpLabelTicketShortageQty(row){
 const el=row?.querySelector('[data-k="qty"]');if(!el)return;
 const n=Number.parseInt(String(el.value||'').trim(),10);
 el.value=String((Number.isFinite(n)&&n>0?n:0)+1);
}
function applyLabelTicketLegacyProduct(result){
 const customer=String(result?.customer||'');
 const person=String(result?.person||'');
 const item={
  name:String(result?.itemName||''),
  sku:String(result?.sku||''),
  size:String(result?.size||''),
 };
 let card=findLabelTicketPersonByIdentity(customer,person);
 let reused=!!card;
 if(!card){
  card=firstEmptyLabelTicketPerson();
  if(!card){
   if(labelTicketPersonCards().length>=labelTicketMaxPeople()){
    return {ok:false,message:`人数がいっぱいです（最大${labelTicketMaxPeople()}人）`};
   }
   card=addLabelTicketPerson();
  }
  if(!card)return {ok:false,message:`人数がいっぱいです（最大${labelTicketMaxPeople()}人）`};
 }
 // 書き込む枠が決まってから種類を切り替える（入れられないときは変えない）
 ensureLabelTicketShortageMode();
 if(!reused){
  const set=(key,val)=>{const el=card.querySelector(`[data-k="${key}"]`);if(el)el.value=val||''};
  set('customer',customer);
  set('employee',person);
 }
 ensureLabelTicketShortageRows(card);
 let row=findLabelTicketMatchingShortageRow(card,item);
 if(row){
  bumpLabelTicketShortageQty(row);
 }else{
  row=findEmptyLabelTicketShortageRow(card);
  if(!row){
   addLabelTicketShortageRow(card);
   row=card.querySelector('.tickshortagerow:last-child');
  }
  writeLabelTicketShortageRow(row,{name:item.name,sku:item.sku,size:item.size,qty:1});
 }
 syncLabelTicketPeopleUi();
 const index=labelTicketPersonCards().indexOf(card)+1;
 return {ok:true,message:`${index}人目に追加しました。`,card,reused};
}
$('#labelticketbarcodeform')?.addEventListener('submit',event=>{
 event.preventDefault();
 const input=$('#labelticketbarcode');
 const status=$('#labelticketbarcodestatus');
 if(!input||!status)return;
 const code=normalizeLabelTicketBarcode(input.value);
 if(!code)return;
 const revision=labelTicketBarcodeRevision;
 input.value='';
 input.focus();
 labelTicketBarcodeQueue=labelTicketBarcodeQueue.then(async()=>{
  if(revision!==labelTicketBarcodeRevision)return;
  if(labelTicketInstructionTaken(code)){
   status.textContent='同じ指示書番号がすでに入力されています。';
   return;
  }
  if(!firstEmptyLabelTicketPerson()&&labelTicketPersonCards().length>=labelTicketMaxPeople()){
   status.textContent=`人数がいっぱいです（最大${labelTicketMaxPeople()}人）。`;
   return;
  }
  status.textContent='指示書を照会しています…';
  try{
   const order=await lookupLabelTicketOrderByBarcode(code);
   if(revision!==labelTicketBarcodeRevision)return;
   if(!order){
    status.textContent='このバーコードの指示書が見つかりません。';
    return;
   }
   if(labelTicketInstructionTaken(order.number)){
    status.textContent='同じ指示書番号がすでに入力されています。';
    return;
   }
   let card=firstEmptyLabelTicketPerson();
   if(!card){
    if(labelTicketPersonCards().length>=labelTicketMaxPeople()){
     status.textContent=`人数がいっぱいです（最大${labelTicketMaxPeople()}人）。`;
     return;
    }
    card=addLabelTicketPerson();
   }
   if(!card){
    status.textContent=`人数がいっぱいです（最大${labelTicketMaxPeople()}人）。`;
    return;
   }
   fillLabelTicketPersonFromOrder(card,order);
   const title=card.querySelector('.labelticketperson-title')?.textContent||'';
   status.textContent=title?`${title}に入力しました。`:'入力しました。';
  }catch(err){
   if(revision===labelTicketBarcodeRevision)status.textContent=err.message||'照会できませんでした。';
  }
 });
});
$('#labelticketlegacybarcodeform')?.addEventListener('submit',event=>{
 event.preventDefault();
 const input=$('#labelticketlegacybarcode');
 const status=$('#labelticketlegacybarcodestatus');
 if(!input||!status)return;
 const code=normalizeLabelTicketBarcode(input.value);
 if(!code)return;
 const revision=labelTicketBarcodeRevision;
 input.value='';
 input.focus();
 labelTicketBarcodeQueue=labelTicketBarcodeQueue.then(async()=>{
  if(revision!==labelTicketBarcodeRevision)return;
  status.textContent='旧システムを照会しています…';
  try{
   const result=await api('/api/barcode-delivery?product=1&code='+encodeURIComponent(code));
   if(revision!==labelTicketBarcodeRevision)return;
   if(!result||!result.ok||!result.found){
    status.textContent=(result&&result.message)||'バーコードが見つかりません。';
    return;
   }
   const applied=applyLabelTicketLegacyProduct(result);
   status.textContent=applied.message;
  }catch(err){
   if(revision===labelTicketBarcodeRevision)status.textContent=err.message||'照会できませんでした。';
  }
 });
});
function printManualBoxTicket(){
 $('#labelticketerror').textContent='';
 if(typeof buildManualBoxTicketOrders!=='function'||typeof boxTicketPages!=='function'){
  $('#labelticketerror').textContent='管理票の印刷部品を読み込めませんでした。再起動してからやり直してください。';
  return;
 }
 if(typeof openBoxTicketPreview!=='function'){
  $('#labelticketerror').textContent='印刷プレビューを開けません。ページを読み直してください。';
  return;
 }
 // 印刷専用：api()/orders への保存・登録は呼ばない
 const built=buildManualBoxTicketOrders(readLabelTicketPeople(),{kind:selectedLabelTicketKind()});
 if(!built.ok){$('#labelticketerror').textContent=built.error;return}
 const labelFn=typeof supplyLabel==='function'?supplyLabel:boxTicketSupplyLabel;
 const tickets=built.orders.flatMap(o=>boxTicketPages(o,esc,labelFn));
 const kindLabel=selectedLabelTicketKind()==='shortage'?'在庫待ち':'修理';
 const pages=typeof boxTicketPageCount==='function'?boxTicketPageCount(tickets.length):Math.ceil(tickets.length/6);
 openBoxTicketPreview(tickets,`手入力の${kindLabel}管理票です。案件は登録していません。${built.orders.length}人分 ／ 管理票 ${tickets.length}枚 ／ 用紙 ${pages}ページ。`);
}
document.querySelectorAll('input[name="labelticketkind"]').forEach(el=>el.addEventListener('change',()=>syncLabelTicketKind()));
$('#ticketaddperson')?.addEventListener('click',()=>{
 if(labelTicketPersonCards().length>=labelTicketMaxPeople())return;
 addLabelTicketPerson();
});
$('#ticketreset')?.addEventListener('click',()=>{
 if(labelTicketPersonCards().some(labelTicketPersonHasInput)&&!confirm('管理票の入力をすべて消しますか？'))return;
 resetLabelTicketForm();
});
$('#ticketprint')?.addEventListener('click',printManualBoxTicket);
if($('#labelticketpeople'))resetLabelTicketForm();

let savedFixedLabelFormats=[];
let fixedLabelEditing=null;
let fixedLabelLoadEpoch=0;
function canWriteFixedLabelFormats(){return typeof currentUser!=='undefined'&&(['owner','floor','floor2','floor3'].includes(currentUser?.role)||!!currentUser?.manage)}
function canViewFixedLabelFormats(){return canWriteFixedLabelFormats()||(typeof currentUser!=='undefined'&&currentUser?.role==='warehouse')}
function fillFixedLabelFormatSelect(){
 const sel=$('#fixedformat');if(!sel)return;
 const formats=typeof listFixedLabelFormats==='function'?listFixedLabelFormats():[];
 const saved=(Array.isArray(savedFixedLabelFormats)?savedFixedLabelFormats:[]).filter(f=>f&&f.id!=null);
 const previous=sel.value;
 sel.replaceChildren();
 const addOption=(parent,value,label)=>{const opt=document.createElement('option');opt.value=value;opt.textContent=label;parent.append(opt)};
 if(!formats.length&&!saved.length){addOption(sel,'','書式がありません');return}
 if(formats.length){
  const group=document.createElement('optgroup');group.label='組み込み';
  formats.forEach(f=>addOption(group,f.id,f.name));
  sel.append(group);
 }
 if(saved.length){
  const group=document.createElement('optgroup');group.label='登録した書式';
  saved.forEach(f=>addOption(group,typeof savedFixedLabelSelectValue==='function'?savedFixedLabelSelectValue(f.id):('saved:'+f.id),f.name||''));
  sel.append(group);
 }
 if(previous&&[...sel.options].some(o=>o.value===previous))sel.value=previous;
 syncFixedStoreField();
}
function openFixedLabelPreview(formatId,sheetCount,extra){
 let dialog=document.querySelector('#fixedlabelpreview');
 if(!dialog){dialog=document.createElement('dialog');dialog.id='fixedlabelpreview';dialog.style.cssText='width:min(1100px,95vw);padding:18px;border:0;border-radius:12px';document.body.append(dialog)}
 const formatName=(extra&&extra.name)||(typeof getFixedLabelFormat==='function'&&getFixedLabelFormat(formatId)?.name)||'定型書式';
 dialog.innerHTML=`<h2>定型書式印刷</h2><p><span id="fixedlabelnotice"></span>${esc(formatName)}　A4横・余白なし（上下左右0mm）・倍率100％・${sheetCount}枚。Chrome／Edgeでは印刷画面の「その他の設定」→「ヘッダーとフッター」をオフにしてください（アプリから強制解除はできません）。印刷画面の部数は1部にしてください。破線に沿って切り取ってください。</p><div style="display:flex;gap:12px;margin-bottom:12px"><button type="button" class="primary" id="fixedlabelprintbtn">印刷</button><button type="button" id="fixedlabelclose">閉じる</button></div><iframe title="定型書式の印刷プレビュー" style="width:100%;height:55vh;border:1px solid #ccc"></iframe>`;
 dialog.querySelector('#fixedlabelnotice').textContent=(extra&&extra.notice)||'印刷専用です。案件は登録していません。';
 const frame=dialog.querySelector('iframe');
 frame.srcdoc=(extra&&extra.html)||fixedLabelPreviewHtml(formatId,sheetCount);
 dialog.querySelector('#fixedlabelprintbtn').disabled=true;frame.onload=()=>{dialog.querySelector('#fixedlabelprintbtn').disabled=false};
 dialog.querySelector('#fixedlabelprintbtn').onclick=()=>{frame.contentWindow.focus();frame.contentWindow.print()};
 dialog.querySelector('#fixedlabelclose').onclick=()=>dialog.close();dialog.showModal();
}
function printFixedLabel(){
 $('#labelfixederror').textContent='';
 if(typeof validateFixedLabelPrintInput!=='function'||typeof fixedLabelPreviewHtml!=='function'){
  $('#labelfixederror').textContent='定型書式の印刷部品を読み込めませんでした。再起動してからやり直してください。';
  return;
 }
 const formatId=$('#fixedformat')?.value||'';
 const sheetRaw=$('#fixedsheets')?.value;
 const savedId=typeof parseSavedFixedLabelSelectValue==='function'?parseSavedFixedLabelSelectValue(formatId):null;
 if(savedId){
  if(typeof validateSavedFixedLabelPrintInput!=='function'||typeof savedFixedLabelPreviewHtml!=='function'){
   $('#labelfixederror').textContent='定型書式の印刷部品を読み込めませんでした。再起動してからやり直してください。';
   return;
  }
  const rec=(savedFixedLabelFormats||[]).find(f=>f.id===savedId);
  if(!rec){$('#labelfixederror').textContent='書式を選び直してください。';return}
  const checked=validateSavedFixedLabelPrintInput(rec,sheetRaw,$('#fixedstore')?.value||'');
  if(!checked.ok){$('#labelfixederror').textContent=checked.error;return}
  // 印刷専用：api()/orders への保存・登録は呼ばない。店舗名も書式へは書き戻さない
  openFixedLabelPreview(formatId,checked.sheetCount,{name:checked.record.name||rec.name,html:savedFixedLabelPreviewHtml(rec,checked.sheetCount,null,checked.storeName)});
  return;
 }
 const checked=validateFixedLabelPrintInput({formatId,sheetCount:sheetRaw});
 if(!checked.ok){$('#labelfixederror').textContent=checked.error;return}
 // 印刷専用：api()/orders への保存・登録は呼ばない
 openFixedLabelPreview(checked.formatId,checked.sheetCount);
}
fillFixedLabelFormatSelect();
$('#fixedprint')?.addEventListener('click',printFixedLabel);

function syncFixedLabelRegisterUi(){
 const box=$('#fixedlabelregister');
 if(!box)return;
 box.hidden=!canWriteFixedLabelFormats();
 if(!box.hidden)ensureFixedDeptRows();
}
function selectedSavedFixedLabel(){
 const savedId=typeof parseSavedFixedLabelSelectValue==='function'?parseSavedFixedLabelSelectValue($('#fixedformat')?.value||''):null;
 if(!savedId)return null;
 return (savedFixedLabelFormats||[]).find(f=>f.id===savedId)||null;
}
function syncFixedStoreField(){
 const rec=selectedSavedFixedLabel();
 const on=!!(rec&&rec.kind==='departments'&&rec.payload&&rec.payload.storeSlot);
 const label=$('#fixedstorelabel');
 const hint=$('#fixedstorehint');
 if(label)label.hidden=!on;
 if(hint)hint.hidden=!on;
 syncFixedDeleteButton();
}
function syncFixedDeleteButton(){
 const btn=$('#fixeddelete');
 if(!btn)return;
 btn.hidden=!(canWriteFixedLabelFormats()&&selectedSavedFixedLabel());
}
function syncFixedRegKind(){
 const kind=document.querySelector('input[name="fixedregkind"]:checked')?.value||'tiers';
 const tiers=$('#fixedregtiers');
 if(tiers){
  const count=Number($('#fixedregtiercount').value);
  tiers.querySelectorAll('input').forEach((input,index)=>{input.closest('label').hidden=index>=count});
 }
 const depts=$('#fixedregdepts');
 if(tiers)tiers.hidden=kind!=='tiers';
 if(depts)depts.hidden=kind!=='departments';
 if(kind==='departments')ensureFixedDeptRows();
 syncFixedRegStore();
}
function syncFixedRegStore(){
 const departments=document.querySelector('input[name="fixedregkind"]:checked')?.value==='departments';
 const on=departments&&!!$('#fixedregstoreslot')?.checked;
 const wrap=$('#fixedregstorewrap');
 if(wrap)wrap.hidden=!on;
}
function syncFixedDeptAddButton(){
 const btn=$('#fixedregdeptadd');if(!btn)return;
 const n=$('#fixedregdeptrows')?.children.length||0;
 const max=typeof FIXED_LABEL_DEPT_MAX==='number'?FIXED_LABEL_DEPT_MAX:24;
 btn.disabled=n>=max;
}
function ensureFixedDeptRows(){
 const box=$('#fixedregdeptrows');
 if(box&&!box.children.length)addFixedDeptRow('');
}
function addFixedDeptRow(value){
 const box=$('#fixedregdeptrows');if(!box)return false;
 const planned=typeof departmentRowChange==='function'?departmentRowChange(box.children.length,'add'):{ok:box.children.length<24,count:box.children.length+1};
 if(!planned.ok){$('#fixedregerror').textContent=planned.error||'部署を追加できません。';return false}
 const row=document.createElement('div');
 row.className='fixedregdeptrow';
 const label=document.createElement('label');
 label.append(document.createTextNode('部署名(店名)'));
 const input=document.createElement('input');
 input.maxLength=typeof FIXED_LABEL_DEPT_LIMIT==='number'?FIXED_LABEL_DEPT_LIMIT:16;
 input.autocomplete='off';
 input.setAttribute('aria-label','部署名(店名)');
 input.value=value||'';
 label.append(input);
 const remove=document.createElement('button');
 remove.type='button';
 remove.className='quiet fixedregdeptremove';
 remove.textContent='この行を外す';
 remove.addEventListener('click',()=>{
  const change=typeof departmentRowChange==='function'?departmentRowChange(box.children.length,'remove'):{ok:true,cleared:box.children.length<=1};
  if(change.cleared){input.value='';return}
  row.remove();
  syncFixedDeptAddButton();
 });
 row.append(label,remove);
 box.append(row);
 syncFixedDeptAddButton();
 return true;
}
function resetFixedDeptRows(values){
 const box=$('#fixedregdeptrows');if(!box)return;
 box.replaceChildren();
 const list=Array.isArray(values)&&values.length?values:[''];
 list.forEach(value=>addFixedDeptRow(value));
}
function readFixedLabelDraft(){
 const kind=document.querySelector('input[name="fixedregkind"]:checked')?.value||'tiers';
 const name=$('#fixedregname')?.value||'';
 if(kind==='departments'){
  const departments=[...($('#fixedregdeptrows')?.querySelectorAll('input')||[])].map(el=>el.value);
  const payload={customer:$('#fixedregcustomer')?.value||'',departments};
  if($('#fixedregstoreslot')?.checked)payload.storeSlot=true;
  const noBox=$('#fixedregprintno');
  if(noBox&&!noBox.checked)payload.printNo=false;
  return {name,kind,payload,storeName:$('#fixedregstore')?.value||''};
 }
 const lines=[...$('#fixedregtiers').querySelectorAll('input')].slice(0,Number($('#fixedregtiercount').value)).map(input=>input.value);
 return {name,kind,payload:{lines}};
}
async function loadFixedLabelFormats(selectId){
 if(!canViewFixedLabelFormats())return;
 const epoch=++fixedLabelLoadEpoch;
 try{
  const rows=await api('/api/fixed-label-formats');
  if(epoch!==fixedLabelLoadEpoch)return;
  savedFixedLabelFormats=Array.isArray(rows)?rows:[];
  fillFixedLabelFormatSelect();
  const sel=$('#fixedformat');
  if(sel&&selectId&&[...sel.options].some(o=>o.value===String(selectId)))sel.value=String(selectId);
  syncFixedStoreField();
 }catch(e){
  if(epoch!==fixedLabelLoadEpoch)return;
  const err=$('#labelfixederror');
  if(err)err.textContent=e.message||'定型書式の一覧を読み込めませんでした。';
 }
}
function loadFixedLabelIntoEditor(){
 try{
  $('#fixedregerror').textContent='';
  if(!canWriteFixedLabelFormats())throw Error('定型書式の登録と修正は、現場・現場２・現場３と主管理者が行えます。');
  const formatId=$('#fixedformat')?.value||'';
  const savedId=typeof parseSavedFixedLabelSelectValue==='function'?parseSavedFixedLabelSelectValue(formatId):null;
  if(!savedId)throw Error('組み込みの書式は修正できません。新しい名前で登録してください。');
  const rec=(savedFixedLabelFormats||[]).find(f=>f.id===savedId);
  if(!rec)throw Error('書式を選び直してください。');
  if(($('#fixedregname')?.value||'').trim()&&(!fixedLabelEditing||fixedLabelEditing.id!==rec.id)&&!confirm('編集欄の入力を、選んだ書式の内容に置き換えますか？'))return;
  fixedLabelEditing={id:rec.id,version:rec.version,name:rec.name};
  $('#fixedregname').value=rec.name||'';
  const kind=rec.kind==='departments'?'departments':'tiers';
  const radio=document.querySelector(`input[name="fixedregkind"][value="${kind}"]`);
  if(radio)radio.checked=true;
  const lines=rec.payload&&Array.isArray(rec.payload.lines)?rec.payload.lines:[];
  $('#fixedregtiercount').value=String(kind==='tiers'?lines.length:3);
  $('#fixedregtiers').querySelectorAll('input').forEach((input,index)=>{input.value=lines[index]||''});
  if($('#fixedregcustomer'))$('#fixedregcustomer').value=kind==='departments'?(rec.payload&&rec.payload.customer||''):'';
  if($('#fixedregstoreslot'))$('#fixedregstoreslot').checked=kind==='departments'&&!!(rec.payload&&rec.payload.storeSlot);
  if($('#fixedregprintno'))$('#fixedregprintno').checked=kind!=='departments'||!(rec.payload&&rec.payload.printNo===false);
  if($('#fixedregstore'))$('#fixedregstore').value='';
  resetFixedDeptRows(kind==='departments'&&rec.payload&&Array.isArray(rec.payload.departments)?rec.payload.departments:['']);
  syncFixedRegKind();
  const status=$('#fixedregstatus');
  if(status)status.textContent=`修正対象：「${rec.name}」`;
 }catch(e){
  $('#fixedregerror').textContent=e.message;
 }
}
async function saveFixedLabelFormat(update){
 try{
  $('#fixedregerror').textContent='';
  if(!canWriteFixedLabelFormats())throw Error('定型書式の登録と修正は、現場・現場２・現場３と主管理者が行えます。');
  if(update&&!fixedLabelEditing)throw Error('修正する書式を「編集欄に読み込む」で選んでください。');
  if(typeof validateFixedLabelDraft!=='function')throw Error('定型書式の印刷部品を読み込めませんでした。再起動してからやり直してください。');
  const checked=validateFixedLabelDraft(readFixedLabelDraft());
  if(!checked.ok)throw Error(checked.error);
  if(update&&!confirm(`「${fixedLabelEditing.name}」を今の入力で修正しますか？`))return;
  const body={name:checked.name,kind:checked.kind,payload:checked.payload};
  if(update){body.id=fixedLabelEditing.id;body.version=fixedLabelEditing.version}
  const saved=await api('/api/fixed-label-formats/save',body);
  fixedLabelEditing={id:saved.id,version:saved.version,name:saved.name};
  if($('#fixedregname'))$('#fixedregname').value=saved.name||'';
  const status=$('#fixedregstatus');
  if(status)status.textContent=`${update?'修正しました：「':'登録しました：「'}${saved.name}」`;
  const selectId=typeof savedFixedLabelSelectValue==='function'?savedFixedLabelSelectValue(saved.id):('saved:'+saved.id);
  await loadFixedLabelFormats(selectId);
  toast(update?'定型書式を修正しました。':'定型書式を登録しました。');
 }catch(e){
  $('#fixedregerror').textContent=e.message;
 }
}
function previewFixedLabelDraft(){
 try{
  $('#fixedregerror').textContent='';
  if(typeof validateFixedLabelPreviewInput!=='function'||typeof savedFixedLabelPreviewHtml!=='function')throw Error('定型書式の印刷部品を読み込めませんでした。再起動してからやり直してください。');
  const draft=readFixedLabelDraft();
  draft.sheetCount=$('#fixedsheets')?.value;
  const checked=validateFixedLabelPreviewInput(draft);
  if(!checked.ok)throw Error(checked.error);
  const record={name:checked.name,kind:checked.kind,payload:checked.payload};
  openFixedLabelPreview('',checked.sheetCount,{
   name:checked.name,
   notice:'プレビューです。書式は保存していません。印刷するときは、この画面の「印刷」を押してください。',
   html:savedFixedLabelPreviewHtml(record,checked.sheetCount,null,checked.storeName),
  });
 }catch(e){
  $('#fixedregerror').textContent=e.message;
 }
}
document.querySelectorAll('input[name="fixedregkind"]').forEach(el=>el.addEventListener('change',syncFixedRegKind));
$('#fixedregtiercount')?.addEventListener('change',syncFixedRegKind);
$('#fixedregstoreslot')?.addEventListener('change',syncFixedRegStore);
$('#fixedregdeptadd')?.addEventListener('click',()=>{ $('#fixedregerror').textContent=''; addFixedDeptRow(''); });
$('#fixedregload')?.addEventListener('click',loadFixedLabelIntoEditor);
$('#fixedregpreview')?.addEventListener('click',previewFixedLabelDraft);
$('#fixedregsave')?.addEventListener('click',()=>saveFixedLabelFormat(false));
$('#fixedregupdate')?.addEventListener('click',()=>saveFixedLabelFormat(true));
$('#fixedformat')?.addEventListener('change',syncFixedStoreField);
$('#fixeddelete')?.addEventListener('click',deleteFixedLabelFormat);
syncFixedRegKind();
syncFixedStoreField();
async function deleteFixedLabelFormat(){
 $('#labelfixederror').textContent='';
 if(!canWriteFixedLabelFormats()){
  $('#labelfixederror').textContent='定型書式の登録・修正・削除は、現場・現場２・現場３と主管理者が行えます。';
  return;
 }
 const rec=selectedSavedFixedLabel();
 if(!rec){
  $('#labelfixederror').textContent='削除できるのは登録した書式だけです。組み込みの書式は削除できません。';
  return;
 }
 if(!confirm(`「${rec.name}」を削除します。この書式は共有なので、他の利用者の一覧からも消えます。削除してよろしいですか？`))return;
 try{
  await api('/api/fixed-label-formats/delete',{id:rec.id,version:rec.version});
  if(fixedLabelEditing&&fixedLabelEditing.id===rec.id){
   fixedLabelEditing=null;
   const status=$('#fixedregstatus');
   if(status)status.textContent='削除した書式の修正はできません。内容を残すなら、新しい保存名で登録してください。';
  }
  const store=$('#fixedstore');
  if(store)store.value='';
  const dialog=document.querySelector('#fixedlabelpreview');
  if(dialog&&dialog.open)dialog.close();
  await loadFixedLabelFormats();
  toast('定型書式を削除しました。');
 }catch(e){
  $('#labelfixederror').textContent=e.message;
 }
}

function openHandwriteLabelPreview(customerName,sheetCount){
 let dialog=document.querySelector('#handwritelabelpreview');
 if(!dialog){dialog=document.createElement('dialog');dialog.id='handwritelabelpreview';dialog.style.cssText='width:min(1100px,95vw);padding:18px;border:0;border-radius:12px';document.body.append(dialog)}
 dialog.innerHTML=`<h2>顧客名＋手書き</h2><p><span id="handwritelabelnotice"></span>上段に顧客名、下段は個人名空欄で「様」のみ　A4横・余白なし（上下左右0mm）・倍率100％・${sheetCount}枚。Chrome／Edgeでは印刷画面の「その他の設定」→「ヘッダーとフッター」をオフにしてください（アプリから強制解除はできません）。印刷画面の部数は1部にしてください。実線に沿って切り取ってください。</p><div style="display:flex;gap:12px;margin-bottom:12px"><button type="button" class="primary" id="handwritelabelprintbtn">印刷</button><button type="button" id="handwritelabelclose">閉じる</button></div><iframe title="顧客名＋手書きの印刷プレビュー" style="width:100%;height:55vh;border:1px solid #ccc"></iframe>`;
 dialog.querySelector('#handwritelabelnotice').textContent='印刷専用です。案件は登録していません。';
 const frame=dialog.querySelector('iframe');
 frame.srcdoc=handwriteLabelPreviewHtml(customerName,sheetCount);
 dialog.querySelector('#handwritelabelprintbtn').disabled=true;frame.onload=()=>{dialog.querySelector('#handwritelabelprintbtn').disabled=false};
 dialog.querySelector('#handwritelabelprintbtn').onclick=()=>{frame.contentWindow.focus();frame.contentWindow.print()};
 dialog.querySelector('#handwritelabelclose').onclick=()=>dialog.close();dialog.showModal();
}
function printHandwriteLabel(){
 $('#labelhandwriteerror').textContent='';
 if(typeof validateHandwriteLabelPrintInput!=='function'||typeof handwriteLabelPreviewHtml!=='function'){
  $('#labelhandwriteerror').textContent='手書き宛名の印刷部品を読み込めませんでした。再起動してからやり直してください。';
  return;
 }
 const checked=validateHandwriteLabelPrintInput({customerName:$('#handwritecustomer')?.value||'',sheetCount:$('#handwritesheets')?.value});
 if(!checked.ok){$('#labelhandwriteerror').textContent=checked.error;return}
 // 印刷専用：api()/orders への保存・登録は呼ばない。入力内容は印刷後も保持する。
 openHandwriteLabelPreview(checked.customerName,checked.sheetCount);
}
$('#handwriteprint')?.addEventListener('click',printHandwriteLabel);

const noticeWeekdays=['日','月','火','水','木','金','土'];
function formatNoticeDate(iso){
 const m=String(iso||'').match(/^(\d{4})-(\d{2})-(\d{2})$/);
 if(!m)return '';
 const d=new Date(+m[1],+m[2]-1,+m[3],12,0,0);
 if(Number.isNaN(d.getTime()))return '';
 return `${d.getMonth()+1}月${d.getDate()}日（${noticeWeekdays[d.getDay()]}）`;
}
function fitNoticePage(page){
 let host=$('#labelfit');
 if(!host){host=document.createElement('iframe');host.id='labelfit';host.setAttribute('aria-hidden','true');host.style.cssText='position:fixed;left:-12000px;top:0;width:297mm;height:210mm;border:0;visibility:hidden';document.body.append(host)}
 const doc=host.contentDocument;
 doc.open();
 doc.write(`<!doctype html><html><head><meta charset="utf-8"><style>${labelPrintCss}</style></head><body></body></html>`);
 doc.close();
 const body=doc.body;
 body.replaceChildren(page);
 void body.offsetHeight;
 const mm=px=>px*25.4/96;
 const box=page.querySelector('.noticebody')||page;
 const boxW=()=>{const s=doc.defaultView.getComputedStyle(box);return Math.max(20,mm(box.clientWidth-parseFloat(s.paddingLeft)-parseFloat(s.paddingRight))-4)};
 const rowH=()=>Math.max(12,mm(box.clientHeight)/3.6);
 const to=page.querySelector('.noticeto'),line=page.querySelector('.noticeline'),ask=page.querySelector('.noticeask');
 const w=boxW(),h=rowH();
 const toSize=fitLabelText(to.textContent,w,h*.95,72);
 const lineSize=fitLabelText(line.textContent,w,h*.95,60);
 const askSize=fitLabelText(ask.textContent,w,h*.7,48);
 if(toSize)to.style.fontSize=toSize+'pt';
 if(lineSize)line.style.fontSize=lineSize+'pt';
 if(askSize)ask.style.fontSize=askSize+'pt';
 clampLabel(to);clampLabel(line);clampLabel(ask);
 body.replaceChildren();
}
function deliveryNoticePage({to,date,place}){
 const page=document.createElement('section');
 page.className='labelpage noticepage';
 const body=document.createElement('div');
 body.className='noticebody';
 const dest=document.createElement('p');
 dest.className='noticeto';
 dest.textContent=`${to} 様`;
 const line=document.createElement('p');
 line.className='noticeline';
 line.textContent=`${formatNoticeDate(date)}${place}へ`;
 const ask=document.createElement('p');
 ask.className='noticeask';
 ask.textContent='納品をお願いします。';
 body.append(dest,line,ask);
 page.append(body);
 fitNoticePage(page);
 return page;
}
function queueNoticePrint(){
 $('#labelnoticeerror').textContent='';
 const to=String($('#noticeto').value||'').trim();
 const date=$('#noticedate').value;
 const place=String($('#noticeplace').value||'').trim();
 if(!to){$('#labelnoticeerror').textContent='宛先を入力してください。';return}
 if(!date||!formatNoticeDate(date)){$('#labelnoticeerror').textContent='納品日を選んでください。';return}
 if(!place){$('#labelnoticeerror').textContent='納品先を入力してください。';return}
 if(guardPrinting())return;
 printing=true;pendingPrintIds=[];
 try{
  $('#printarea').replaceChildren(deliveryNoticePage({to,date,place}));
  openPrintPreview();
 }catch(e){
  unlockPrinting();closePrintPreview();$('#printarea').replaceChildren();
  toast('印刷画面を開けませんでした。もう一度お試しください。');
 }
}
$('#noticeprint').onclick=queueNoticePrint;


const sheetOpenEditor=openEditor;
function syncMethodNote(){const sel=$('#form').elements.method,note=$('#form').elements.methodNote;if(!sel||!note)return;const other=sel.value==='その他';note.hidden=!other;note.required=other} $('#form').elements.method.addEventListener('change',syncMethodNote);
openEditor=function(o=null,preset=null){sheetOpenEditor(o,preset);syncMethodNote();};

const zoomLabel=document.createElement('label');zoomLabel.className='zoomlabel';zoomLabel.innerHTML='表示倍率<select id="sheetzoom"><option value="fit">画面の幅に合わせる</option><option value="1">100%</option><option value="0.85" selected>85%</option><option value="0.7">70%</option></select>';const zoomBar=document.createElement('div');zoomBar.className='editorzoombar';zoomBar.append(zoomLabel);document.querySelector('#editor .dialoghead').after(zoomBar);
const paperElement=document.querySelector('.papersheet');
function fitPaper(){const v=$('#sheetzoom').value;paperElement.style.zoom=v==='fit'?Math.min(1,Math.max(.4,(document.querySelector('#editor .dialogbody').clientWidth-72)/1240)):Number(v)}
$('#sheetzoom').onchange=fitPaper;new ResizeObserver(fitPaper).observe(document.querySelector('#editor .dialogbody'));
const itemWidths=[22.5,19.25,21.75,9.625,9,8.5,27];
const blanks=document.createElement('div');blanks.className='blankitems';blanks.setAttribute('aria-hidden','true');$('#items').after(blanks);
function fillBlankRows(){blanks.innerHTML=''}
new MutationObserver(fillBlankRows).observe($('#items'),{childList:true});fillBlankRows();

