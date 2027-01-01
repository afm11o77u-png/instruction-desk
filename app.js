let postingBusy=false;
const postingPick=new Set();
const $=s=>document.querySelector(s), esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const states=['下書き','未着手','作業中','発送済','完了'];
const today=()=>{const d=new Date();return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`};
let orders=[],view='all',editing=null,dirty=false,busy=false,assignees=[],listSort={key:'markShipDate',dir:1},shipReview=false,shipPick=new Set();
let realUser=null,viewAsKey=null,viewAsOptions=[];
let detailOrderId=null;
let salesListFilter=null;
let ordersListSeenAt='';
let ordersListSeenLoaded=false;
function hasOwnerPower(u=currentUser){return !!u&&(u.role==='owner'||!!u.manage)}
function isPrimaryOwner(u=realUser||currentUser){return !!u&&u.role==='owner'}
function maskUserForView(user,key){return (typeof DeskViewAs!=='undefined'&&DeskViewAs.maskUser)?DeskViewAs.maskUser(user,key):(function(){if(!user||!key)return user;const u={...user};if(key==='admin'){u.role='sales';u.manage=1;u.overview=1;u.mark_kintai=0;u.sales_manager=0}else{u.role=key;u.manage=0;u.overview=0;u.mark_kintai=0;u.sales_manager=0}return u})()}
function viewAsLabel(){return(viewAsOptions.find(o=>o.key===viewAsKey)||{}).label||(typeof DeskViewAs!=='undefined'&&DeskViewAs.labels&&DeskViewAs.labels[viewAsKey])||viewAsKey||''}
async function api(path,data){const headers={'X-Desk-Request':'1'};if(data)headers['Content-Type']='application/json';const r=await fetch(path,data?{method:'POST',headers,body:JSON.stringify(data)}:{headers:{...headers}});const result=await r.json();if(!r.ok){if(r.status===401&&!['/api/login','/api/recover'].includes(path)&&typeof authScreen==='function'){currentUser=null;realUser=null;dirty=false;authScreen('login')}const err=Error(result.error||'処理できませんでした。');err.errors=result.errors;err.status=r.status;throw err;}return result}
function toast(s){$('#toast').textContent=s;$('#toast').style.display='block';setTimeout(()=>$('#toast').style.display='none',4500)}
async function refresh(){orders=await api('/api/orders');if(!assignees.length)assignees=await api('/api/assignees').catch(()=>[]);await ensureDisplayModes();await ensureOrdersListSeen();render()}
window.addEventListener('message',e=>{if(e.origin!==location.origin||!e.data)return;if(e.data.type==='picking-auth'){currentUser=null;realUser=null;dirty=false;if(typeof authScreen==='function')authScreen('login');return}if(e.data.type==='desk-refresh')refresh().catch(()=>{})});
function chargeOf(o){return o.assigneeId?[String(o.assigneeId),o.assigneeName||o.owner||'担当未設定']:[String(o.authorId??''),o.authorName||'担当未設定']}
function seesAll(){return !!currentUser&&(currentUser.role==='owner'||currentUser.role==='floor'||!!currentUser.overview||!!currentUser.manage)}
function resetListFilters(){for(const id of ['search','status','from','to','author']){const el=$('#'+id);if(el)el.value=''}const due=$('#dueneed');if(due)due.checked=false;salesListFilter=null}
function dueAttention(o){if(o.shipEstimateUnknown)return true;const est=o.shipEstimateDate||'',mark=o.markShipDate||'';return !!(est&&mark&&est>mark)}
function dueConfirmed(o){if(!o.salesConfirmedAt)return false;return (o.salesConfirmedEstimate||'')===(o.shipEstimateDate||'')&&!!o.salesConfirmedUnknown===!!o.shipEstimateUnknown&&(o.salesConfirmedMark||'')===(o.markShipDate||'')}
function dueNeedsConfirm(o){if(dueConfirmed(o))return false;return dueAttention(o)||!!o.salesConfirmPending}
function dueItems(o){
 const shortages=Array.isArray(o.shortages)?o.shortages:[];
 const waitingRows=shortages.filter(s=>s.supply!=='入荷済み');
 const waiting=waitingRows.length>0;
 const stock=waiting?('在庫不足 '+waitingRows.length+'件'):(shortages.length?'入荷済み':'');
 if(!o.floorUpdatedAt&&!o.salesConfirmPending&&!stock)return [];
 const repair=o.floorProgress&&o.floorProgress!=='通常作業'?o.floorProgress:(o.floorUpdatedAt&&!stock?'通常作業':'');
 const when=o.shipEstimateUnknown?'代替未定':(o.shipEstimateDate?('代替 '+o.shipEstimateDate.slice(5).replace('-','/')):(o.floorUpdatedAt?'代替なし':''));
 const late=!o.shipEstimateUnknown&&o.shipEstimateDate&&o.markShipDate&&o.shipEstimateDate>o.markShipDate?'指定超過':'';
 const flag=dueNeedsConfirm(o)?'要確認':(dueConfirmed(o)?'確認済み':'');
 const heavyLabels=new Set(['修理待ち','修理中','指定超過','要確認','代替未定']);
 return [repair,stock,when,late,flag].filter(Boolean).map(label=>({
  label,
  heavy:heavyLabels.has(label)||String(label).startsWith('在庫不足')
 }));
}
function dueHasAlert(o){return dueItems(o).some(x=>x.heavy)}
function dueChip(o){
 const items=dueItems(o);
 if(!items.length)return '';
 return '<small class="duechip">'+items.map(x=>`<span class="due-badge ${x.heavy?'due-badge-heavy':'due-badge-light'}">${esc(x.label)}</span>`).join('')+'</small>';
}

function isSalesViewer(u=currentUser){return !!u&&u.role==='sales'&&!hasOwnerPower(u)}
function weekEndDate(base=today()){const d=new Date(base+'T00:00:00');const day=d.getDay();const add=day===0?0:7-day;d.setDate(d.getDate()+add);return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`}
function salesChargeMine(list=orders){const charge=$('#author')?.value||'';return list.filter(o=>!charge||chargeOf(o)[0]===charge)}
function salesLateRisk(o){return dueAttention(o)&&!['発送済','完了'].includes(o.status)}
function salesWeekShip(o){const mark=o.markShipDate||'';if(!mark||['発送済','完了'].includes(o.status))return false;const end=weekEndDate();return mark>=today()&&mark<=end}
function salesShippedNew(o,seenAt=ordersListSeenAt){if(o.status!=='発送済')return false;const at=o.shippedAt||'';if(!at)return false;return !seenAt||at>seenAt}
function salesAlertOrder(o,seenAt=ordersListSeenAt){return dueNeedsConfirm(o)||salesShippedNew(o,seenAt)}
function matchesSalesListFilter(o,key){if(!key)return true;if(key==='late')return salesLateRisk(o);if(key==='dueConfirm')return dueNeedsConfirm(o);if(key==='weekShip')return salesWeekShip(o);if(key==='shipped')return o.status==='発送済';if(key==='alerts')return salesAlertOrder(o);return true}
function salesStatsCards(mine){const late=mine.filter(salesLateRisk).length;const due=mine.filter(dueNeedsConfirm).length;const week=mine.filter(salesWeekShip).length;const shipped=mine.filter(o=>o.status==='発送済').length;return [['遅れそう',late,'warning','late'],['納期の確認待ち',due,due?'duewait':'','dueConfirm'],['今週の出荷予定',week,'','weekShip'],['発送済',shipped,'','shipped']]}
async function ensureOrdersListSeen(){if(ordersListSeenLoaded||!isSalesViewer())return;try{const r=await api('/api/orders-list-seen');ordersListSeenAt=r.seenAt||'';ordersListSeenLoaded=true}catch(e){ordersListSeenAt='';ordersListSeenLoaded=true}}
function paintOrdersListBadge(){const badge=$('#orders-list-badge');if(!badge)return;if(!isSalesViewer()){badge.hidden=true;badge.textContent='';return}const mine=salesChargeMine(orders);const n=mine.filter(o=>salesAlertOrder(o)).length;badge.textContent=String(n);badge.hidden=!n}
async function markOrdersListSeen(){if(!isSalesViewer()||viewAsKey)return;try{const r=await api('/api/orders-list-seen',{});ordersListSeenAt=r.seenAt||ordersListSeenAt;ordersListSeenLoaded=true}catch(e){/* view-as 403 など */}}
function applySalesListFilter(key){salesListFilter=key;if(view!=='all'){switchDeskView('all');return}resetListFilters();salesListFilter=key;render()}
function bindSalesStatsClicks(root){root.querySelectorAll('#stats .stat[data-sales-filter]').forEach(el=>{el.style.cursor='pointer';el.onclick=()=>{const key=el.dataset.salesFilter;applySalesListFilter(salesListFilter===key?null:key)}})}
function ensureOrdersListBadgeClick(){const badge=$('#orders-list-badge');if(!badge||badge.dataset.bound)return;badge.dataset.bound='1';badge.addEventListener('click',async e=>{e.preventDefault();e.stopPropagation();if(!isSalesViewer())return;const nav=badge.closest('.nav');salesListFilter='alerts';if(view!=='all'){if(nav)nav.click();else switchDeskView('all')}else{resetListFilters();salesListFilter='alerts';render()}await markOrdersListSeen();paintOrdersListBadge()})}
function runDuplicateDraft(sourceOrder){if(editorReadOnly())return;if(sourceOrder)openEditor(sourceOrder);const d=gather('下書き');delete d.id;delete d.version;delete d.sample;d.markShipDate='';d.delivery='';d.received=today();delete d.postingReady;delete d.number;delete d.webRequestId;openEditor();for(const[k,v]of Object.entries(d)){const el=$('#form').elements.namedItem(k);if(el&&typeof v!=='object')el.value=v}$('#items').innerHTML='';(d.items?.length?d.items:[{},{},{}]).forEach(addItem);if(typeof applySheetTemplate==='function')applySheetTemplate(d);if(typeof syncMethodNote==='function')syncMethodNote();dirty=true;toast('複製しました。期日を入力して保存してください。')}
function canShowRowDuplicate(o){return view!=='floor'&&!editorReadOnly()&&o&&o.status!=='下書き'}
function deskAdmin(){return false}
function paintAuthors(){const sel=$('#author');if(!sel)return;const show=seesAll()&&!deskAdmin();$('#authorfilter').hidden=!show;if(!show){sel.value='';return}const prev=sel.value;const people=[...new Map(orders.map(o=>chargeOf(o))).entries()];people.sort((a,b)=>a[1].localeCompare(b[1],'ja'));sel.innerHTML='<option value="">すべての担当</option>'+people.map(([id,name])=>`<option value="${esc(id)}">${esc(name)}</option>`).join('');if([...sel.options].some(o=>o.value===prev))sel.value=prev}
function doneQuery(){return !!($('#search').value.trim()||$('#from').value||$('#to').value)}
function selected(){const q=$('#search').value.trim().toLowerCase(),status=$('#status').value,sort=$('#sort').value,from=$('#from').value,to=$('#to').value,author=$('#author')?.value||'';return orders.filter(o=>{if(view==='done'){if(o.status!=='完了'||!doneQuery())return false}else if(view==='shipped'){if(o.status!=='発送済'||!doneQuery())return false}else if((view==='all'||view==='floor')&&o.status==='完了')return false;if(view==='floor'&&o.status==='発送済')return false;if(view==='all'&&shipReview&&o.status!=='発送済')return false;if((view==='all'||view==='floor')&&o.status==='下書き')return false;if(view==='draft'&&o.status!=='下書き')return false;if(view!=='draft'&&status&&o.status!==status)return false;if(view==='all'&&$('#dueneed')?.checked&&!dueNeedsConfirm(o))return false;if(isSalesViewer()&&salesListFilter&&view==='all'&&!matchesSalesListFilter(o,salesListFilter))return false;if(author&&chargeOf(o)[0]!==author)return false;if(q&&![o.customer,o.employee,o.owner,o.number,o.authorName,o.assigneeName].some(x=>String(x||'').toLowerCase().includes(q)))return false;if(from&&!(o[sort]&&o[sort]>=from))return false;if(to&&!(o[sort]&&o[sort]<=to))return false;return true}).sort(compareOrders)}
function compareFloorOrders(a,b){
 const ad=String(a.markShipDate||''),bd=String(b.markShipDate||'');
 if(!ad&&bd)return 1;if(ad&&!bd)return -1;
 const dateOrder=ad.localeCompare(bd);if(dateOrder)return dateOrder;
 return String(a.number||'').localeCompare(String(b.number||''),'ja',{numeric:true})||a.id-b.id;
}
function compareOrders(a,b){if(view==='floor')return compareFloorOrders(a,b);const key=listSort.key,dir=listSort.dir;if(key==='status'){const cmp=states.indexOf(a.status)-states.indexOf(b.status);return cmp?cmp*dir:b.id-a.id}const av=String(a[key]??''),bv=String(b[key]??'');if(!av&&bv)return 1;if(av&&!bv)return -1;const cmp=av.localeCompare(bv,'ja',{numeric:true});return cmp?cmp*dir:b.id-a.id}
function sortHead(label,key){if(view==='floor')return `<th>${label}${key==='markShipDate'?' ▲':''}</th>`;const on=listSort.key===key,mark=on?(listSort.dir>0?' ▲':' ▼'):'';return `<th><button type="button" class="sorthead${on?' on':''}" data-sort="${key}">${label}${mark}</button></th>`}
const floorOrderNote='マーク出荷日の早い順に表示しています。同じ日は投函順（指示番号の古い順）です。日付未設定は最後に表示します。指示番号の横の札は、印刷とピッキングリストです。作業状況とは別です。番号や日時は、札にカーソルを合わせると見えます。';
function orderListScreenId(){return view==='floor'?'floor':view==='draft'?'drafts':'orders'}
function saveDisplayMode(screenId,mode){return api('/api/display-modes',{screenId,mode})}
async function ensureDisplayModes(){if(typeof DisplayMode==='undefined')return;await DisplayMode.loadAll(()=>api('/api/display-modes'))}
function canManagePosting(){
 return !!currentUser&&!editorReadOnly()&&currentUser.role!=='warehouse';
}
function canUseDrafts(){return canManagePosting()}
function updatePostingSelection(){
 const all=$('#postingall'), button=$('#postingselected');
 if(!all||!button)return;
 const list=selected();
 const picked=list.filter(o=>postingPick.has(o.id)).length;
 all.disabled=postingBusy||!list.length;
 all.checked=!!picked&&picked===list.length;
 all.indeterminate=!!picked&&!all.checked;
 button.disabled=postingBusy||!picked;
 button.textContent=picked?'選択した '+picked+' 件を投函':'選択した指示書を投函';
}
function paintPostingDesk(mine){
 const desk=$('#postingdesk');
 if(!desk)return;
 desk.hidden=!canUseDrafts()||!['all','draft'].includes(view);
 $('#postingbatch').hidden=desk.hidden||view!=='draft';
 if(desk.hidden)return;
 const counts={draft:0,posted:0};
 for(const o of mine){
  if(o.status==='下書き')counts.draft++;
  else if(o.status!=='完了')counts.posted++;
 }
 const stage=view==='draft'?'draft':'posted';
 desk.querySelectorAll('[data-post-stage]').forEach(b=>{
  const key=b.dataset.postStage;
  b.setAttribute('aria-pressed',String(key===stage));
  b.querySelector('strong').textContent=counts[key]??0;
  b.onclick=()=>{
   if(key===stage)return;
   postingPick.clear();
   const target=key==='posted'?'all':'draft';
   if(target===view)render();
   else switchDeskView(target);
  };
 });
 if(view==='draft')$('#listheading').textContent='下書きの指示書';
 updatePostingSelection();
 $('#postingall').onchange=e=>{
  for(const o of selected()){
   if(e.target.checked)postingPick.add(o.id);
   else postingPick.delete(o.id);
  }
  render();
 };
 $('#postingselected').onclick=()=>postReadyOrders(selected().filter(o=>postingPick.has(o.id)));
}
async function postReadyOrders(list){
 if(postingBusy||!canUseDrafts()||view!=='draft'||!list.length)return;
 if(!confirm(list.length+' 件の指示書を投函し、現場の作業一覧に表示しますか？'))return;
 postingBusy=true;
 render();
 try{
  const result=await api('/api/orders/post-ready',{orders:list.map(({id,version})=>({id,version}))});
  const posted=new Map(result.orders.map(o=>[o.id,o]));
  orders=orders.map(o=>posted.get(o.id)||o);
  for(const id of posted.keys())postingPick.delete(id);
  toast(result.orders.length+' 件を投函しました。');
 }catch(e){toast(e.message)}
 finally{postingBusy=false;render()}
}
function bindOrderListActions(scope){
 const root=scope||document;
 root.querySelectorAll('.posting-pick').forEach(el=>el.onchange=()=>{
  const id=Number(el.dataset.id);
  if(el.checked)postingPick.add(id);
  else postingPick.delete(id);
  updatePostingSelection();
 });
 root.querySelectorAll('.posting-one').forEach(b=>b.onclick=()=>postReadyOrders(selected().filter(o=>o.id===Number(b.dataset.id))));

 root.querySelectorAll('.sorthead').forEach(b=>b.onclick=()=>{const key=b.dataset.sort;if(listSort.key===key)listSort.dir*=-1;else listSort={key,dir:1};render()});
 root.querySelectorAll('.open').forEach(b=>b.onclick=()=>{const order=orders.find(o=>o.id===+b.dataset.id);if((view==='floor'||view==='shipped')&&typeof openFloorSheetPreview==='function'){openFloorSheetPreview(order);return}openEditor(order)});
 root.querySelectorAll('[data-flag]').forEach(el=>{if(!hasOwnerPower()||el.dataset.flag!=='status')return;el.onchange=async()=>{const order=orders.find(o=>o.id===+el.dataset.id);if(!order){el.value='';return}const want=el.value;const prev=order.status;if(want===prev)return;el.disabled=true;try{await api('/api/orders/status-flag',{id:order.id,version:order.version,status:want});await refresh();toast('作業状況を変更しました。')}catch(e){el.value=prev;el.disabled=false;toast(e.message)}}});
 const shipAll=root.querySelector('#shipall')||$('#shipall');
 if(shipAll)shipAll.onclick=()=>{const ids=selected().map(o=>o.id);if(shipAll.checked)ids.forEach(id=>shipPick.add(id));else ids.forEach(id=>shipPick.delete(id));render()};
 root.querySelectorAll('.shippick').forEach(el=>el.onclick=()=>{const id=+el.dataset.id;if(el.checked)shipPick.add(id);else shipPick.delete(id);const picked=selected().filter(o=>shipPick.has(o.id)).length;const btn=$('#shipcomplete');if(btn){btn.disabled=!picked;btn.textContent=picked?`選択した${picked}件を完了にする`:'選択したものを完了にする'}});
 const listNow=selected();
 const pickedCount=listNow.filter(o=>shipPick.has(o.id)).length;
 if($('#shipcomplete')){$('#shipcomplete').disabled=!pickedCount;$('#shipcomplete').textContent=pickedCount?`選択した${pickedCount}件を完了にする`:'選択したものを完了にする'}
 root.querySelectorAll('.rowprint').forEach(b=>b.onclick=()=>{const order=orders.find(o=>o.id===Number(b.dataset.id));if(order)queuePrint([order],false,order.status==='下書き',false)});
 root.querySelectorAll('.dueopen').forEach(b=>b.onclick=()=>{const order=orders.find(o=>o.id===Number(b.dataset.id));if(order)openDue(order,{confirmOnly:b.dataset.mode==='confirm'})});
 root.querySelectorAll('.delayopen').forEach(b=>b.onclick=()=>{const order=orders.find(o=>o.id===Number(b.dataset.id));if(order)openDelay(order)});
 root.querySelectorAll('.rowdup').forEach(b=>b.onclick=()=>runDuplicateDraft(orders.find(o=>o.id===Number(b.dataset.id))));
 ensureOrderDetailControls();
 const rowsRoot=root.querySelector('#rows')||$('#rows');
 if(rowsRoot&&!rowsRoot.dataset.detailClick){rowsRoot.dataset.detailClick='1';rowsRoot.addEventListener('click',e=>{const interactive=e.target.closest('button,a,input,label,select,textarea,[data-flag]');if(interactive)return;const tr=e.target.closest('tr.order-row[data-id]');if(!tr||!rowsRoot.contains(tr))return;openOrderDetail(tr.dataset.id)})}
}
function orderActionsHtml(o){
 const floorDue=view==='floor'&&o.status!=='下書き';
 const ready=view==='draft'&&canUseDrafts();
 const posting=ready?` <label class="posting-choice"><input type="checkbox" class="posting-pick" data-id="${o.id}" ${postingPick.has(o.id)?'checked':''} ${postingBusy?'disabled':''}>選ぶ</label> <button type="button" class="primary posting-one" data-id="${o.id}" ${postingBusy?'disabled':''}>投函</button>`:'';

 const dup=canShowRowDuplicate(o)?` <button type="button" class="quiet rowdup" data-id="${o.id}" aria-label="複製">複製</button>`:'';
 return `<button class="quiet open" data-id="${o.id}">開く</button>${posting}${(view==='all'||view==='draft'||view==='done'||view==='shipped'||floorDue)?` <button type="button" class="quiet rowprint" data-id="${o.id}" aria-label="${esc(o.number)}を${o.status==='下書き'?'プレビュー':'印刷'}">${o.status==='下書き'?'プレビュー':'印刷'}</button>`:''}${floorDue?` <button type="button" class="quiet delayopen" data-id="${o.id}" aria-label="遅延を登録">遅延</button>`:''}${(view==='all'&&o.status!=='下書き')?` <button type="button" class="quiet dueopen" data-id="${o.id}" data-mode="confirm" aria-label="納期を確認">納期</button>`:''}${dup}`;
}
function ownerStatusSelect(o){return `<select class="flagstatus" data-flag="status" data-id="${o.id}" aria-label="作業状況　クリックで変更できます。印刷とピッキングとメールの記録は変わりません。">`+states.filter(s=>s!=='下書き').map(s=>`<option${s===o.status?' selected':''}>${esc(s)}</option>`).join('')+'</select>'}
function deskLayoutScreen(){return view==='all'&&!shipReview?'orders':view==='floor'?'floor':''}
function deskLayoutStorage(){try{return window.localStorage}catch(e){return null}}
function paintDeskLayout(list){
 const stage=$('#orderliststage');if(!stage)return;
 const screen=deskLayoutScreen(),store=deskLayoutStorage();
 if(screen&&typeof DeskViews!=='undefined')DeskViews.loadLayout(store,screen);
}
function orderStatusBand(o,flagChecks){
 const ownerFlags=hasOwnerPower();
 const badge=o.status==='下書き'?'<span class="badge s'+states.indexOf(o.status)+'">下書き</span>':ownerFlags?ownerStatusSelect(o):'<span class="badge s'+states.indexOf(o.status)+'">'+esc(o.status)+'</span>';
 return `<div class="dm-status-band"><span class="dm-status-main">${badge}</span></div>${o.postedAt&&['all','done'].includes(view)?`<small class="posting-meta">投函 ${esc(scanWhen(o.postedAt))} ${esc(o.postedBy)}</small>`:''}`;
}
function orderStatusBlock(o,flagChecks){
 return `${orderStatusBand(o,flagChecks)}${dueChip(o)}`;
}
function orderGridCard(o,flagChecks){
 if(shipReview){
  return `<article class="dm-card" data-id="${o.id}"><label class="dm-check"><input type="checkbox" class="shippick" data-id="${o.id}"${shipPick.has(o.id)?' checked':''}>選ぶ</label><div class="dm-primary">${esc(o.customer)||'顧客未設定'}</div><div class="dm-secondary"><span class="number">${esc(o.number)||'—'}</span>　${esc(o.employee)||'—'}</div><div class="dm-meta"><span>${esc(shipHow(o.shipMethod,o.shipMethodNote))}</span><span>${esc(o.shipWorker)||'—'}</span><span>${esc(scanWhen(o.shippedAt))||'—'}</span><span>${o.barcodeScanAt?'発行済':'未発行'}</span></div><div class="dm-actions"><button class="quiet open" data-id="${o.id}">開く</button></div></article>`;
 }
 const made=o.authorId&&o.assigneeId&&o.authorId!==o.assigneeId?`<div class="dm-secondary">作成 ${esc(o.authorName)}</div>`:'';
 const mark=esc(o.markShipDate)||'未定';
 const late=o.markShipDate&&o.markShipDate<today()&&!['下書き','発送済','完了'].includes(o.status)?' late':'';
 const owner='';
 const workSum=requestWorkSummary(o);
 const reqLabel=(esc(o.request)||'—')+(workSum?`<span class="request-summary">　${esc(workSum)}</span>`:'');
 const alert=dueHasAlert(o)?' due-alert':'';
 return `<article class="dm-card${late}${alert}" data-id="${o.id}"><div class="dm-number"><span class="number">${o.number}${o.sample?' ・サンプル':''}</span>${flagChecks(o)}</div><div class="dm-primary">${esc(o.customer)||'顧客未設定'}</div><div class="dm-meta"><span class="dm-request" title="${esc([o.request||'—',workSum].filter(Boolean).join('　'))}">${reqLabel}</span><span class="dm-employee">${esc(o.employee)||'—'}${owner}</span></div>${made}<div class="dm-status">${orderStatusBand(o,flagChecks)}</div>${dueChip(o)}<div class="dm-mark">マーク出荷日 ${mark}</div><div class="dm-actions">${orderActionsHtml(o)}</div></article>`;
}

function canSeeDetailFlags(){const role=currentUser?.role;return hasOwnerPower()||role==='floor'||role==='floor2'||role==='floor3'}
function detailDash(v){const s=String(v??'').trim();return s||'—'}
function dueStatusText(o){const items=dueItems(o);return items.length?items.map(x=>x.label).join(' · '):'—'}
function requestWorkSummary(o){const parts=[];if(String(o.repair||'').trim())parts.push('加工あり');const items=Array.isArray(o.items)?o.items:[];let qty=0;for(const it of items){const n=Number(it&&it.quantity);if(Number.isFinite(n)&&n>0)qty+=n}if(qty>=1)parts.push(qty+'枚');return parts.join('・')}
function requestCellHtml(o){const req=String(o.request||'').trim();const sum=requestWorkSummary(o);const shown=req||'—';const title=sum?`${shown}　${sum}`:shown;if(!sum)return `<span class="cell-ellip" title="${esc(title)}">${esc(shown)}</span>`;return `<span class="cell-ellip request-with-summary" title="${esc(title)}"><span class="request-main">${esc(shown)}</span><span class="request-summary">　${esc(sum)}</span></span>`}
function cellEllip(text,fallback='—'){const raw=String(text??'').trim();const shown=raw||fallback;return `<span class="cell-ellip" title="${esc(shown)}">${esc(shown)}</span>`}
function orderDetailItemsHtml(o){const items=Array.isArray(o.items)?o.items:[];const rows=items.filter(it=>it&&(String(it.name||'').trim()||String(it.size||'').trim()||Number(it.quantity)));if(!rows.length)return '<p>—</p>';return `<ul class="order-detail-items">${rows.map(it=>{const name=detailDash(it.name);const size=detailDash(it.size);const qty=it.quantity==null||it.quantity===''?'—':String(it.quantity);return `<li><span class="od-name" title="${esc(name)}">${esc(name)}</span><span class="od-size" title="${esc(size)}">${esc(size)}</span><span class="od-qty" title="${esc(qty)}">${esc(qty)}</span></li>`}).join('')}</ul>`}
function orderDetailHtml(o){const status=o.status==='下書き'?'下書き':detailDash(o.status);const flags=[];if(canSeeDetailFlags()){flags.push(`<p>${o.printedAt?'印刷済':'未印刷'}</p>`);flags.push(`<p>${o.pickingListed?'ピッキング済':'未ピッキング'}</p>`)}flags.push(`<p>${esc(dueStatusText(o))}</p>`);return `<dl class="order-detail-block"><dt>顧客名</dt><dd>${esc(detailDash(o.customer))}</dd><dt>指示番号</dt><dd>${esc(detailDash(o.number))}</dd><dt>マーク出荷日</dt><dd>${esc(detailDash(o.markShipDate))}</dd><dt>状況</dt><dd>${esc(status)}</dd><dt>営業担当</dt><dd>${esc(detailDash(o.owner))}</dd></dl><div class="order-detail-block">${orderDetailItemsHtml(o)}</div><dl class="order-detail-block"><dt>加工内容</dt><dd>${esc(detailDash(o.repair))}</dd></dl><dl class="order-detail-block"><dt>メモ</dt><dd>${esc(detailDash(o.notes))}</dd></dl><div class="order-detail-block order-detail-flags">${flags.join('')}</div>`}
function detailListIds(){return [...document.querySelectorAll('#rows tr.order-row[data-id]')].map(tr=>Number(tr.dataset.id)).filter(Boolean)}
function syncOrderDetailSelection(){document.querySelectorAll('#rows tr.order-row').forEach(tr=>tr.classList.toggle('is-selected',detailOrderId!=null&&Number(tr.dataset.id)===detailOrderId))}
function closeOrderDetail(){detailOrderId=null;const panel=$('#orderdetail');const stage=$('#orderliststage');if(panel)panel.hidden=true;if(stage)stage.classList.remove('detail-open');syncOrderDetailSelection()}
function paintOrderDetail(){const panel=$('#orderdetail');const body=$('#orderdetailbody');const stage=$('#orderliststage');if(!panel||!body||!stage)return;const mode=(typeof DisplayMode!=='undefined'?DisplayMode.get(orderListScreenId()):'standard');if(mode==='grid'||!detailOrderId){if(detailOrderId&&mode==='grid')detailOrderId=null;panel.hidden=true;stage.classList.remove('detail-open');syncOrderDetailSelection();return}const order=orders.find(o=>o.id===detailOrderId);if(!order){closeOrderDetail();return}body.innerHTML=orderDetailHtml(order);panel.hidden=false;stage.classList.add('detail-open');syncOrderDetailSelection()}
function openOrderDetail(id){const n=Number(id);if(!n)return;detailOrderId=n;paintOrderDetail()}
function moveOrderDetail(delta){const ids=detailListIds();if(!ids.length||detailOrderId==null)return;const i=ids.indexOf(detailOrderId);const next=i<0?ids[0]:ids[Math.max(0,Math.min(ids.length-1,i+delta))];if(next!==detailOrderId)openOrderDetail(next)}
function ensureOrderDetailControls(){const close=$('#orderdetailclose');if(close&&!close.dataset.bound){close.dataset.bound='1';close.onclick=()=>closeOrderDetail()}if(!document.documentElement.dataset.orderDetailKeys){document.documentElement.dataset.orderDetailKeys='1';document.addEventListener('keydown',e=>{const panel=$('#orderdetail');if(!panel||panel.hidden)return;const tag=(e.target&&e.target.tagName||'').toLowerCase();if(tag==='input'||tag==='textarea'||tag==='select'||e.target?.isContentEditable)return;if(e.key==='Escape'){e.preventDefault();closeOrderDetail();return}if(e.key==='ArrowDown'){e.preventDefault();moveOrderDetail(1);return}if(e.key==='ArrowUp'){e.preventDefault();moveOrderDetail(-1)}})}
}
function render(){
 const stale=$('#floorordernote');if(stale)stale.remove();
 const stage=$('#orderliststage');
 const screenId=orderListScreenId();
 const filters=document.querySelector('.filters');
 if(stage&&typeof DisplayMode!=='undefined'){
  DisplayMode.mount(stage,screenId,async(mode)=>{await DisplayMode.set(screenId,mode,saveDisplayMode);render()},filters);
  const bar=(filters&&filters.querySelector('.display-mode-bar'))||stage.querySelector('.display-mode-bar');
  if(bar&&shipReview){
   let all=bar.querySelector('#shipallgrid');
   if(!all){all=document.createElement('label');all.className='dm-check';all.innerHTML='<input type="checkbox" id="shipallgrid" aria-label="表示中をすべて選ぶ">表示中をすべて選ぶ';bar.insertBefore(all,bar.firstChild)}
   const box=all.querySelector('input');
   const visible=selected();
   box.checked=!!visible.length&&visible.every(o=>shipPick.has(o.id));
   box.onchange=()=>{const ids=selected().map(o=>o.id);if(box.checked)ids.forEach(id=>shipPick.add(id));else ids.forEach(id=>shipPick.delete(id));render()};
  }else if(bar){const all=bar.querySelector('#shipallgrid');if(all)all.remove()}
 }
 const mode=(typeof DisplayMode!=='undefined'?DisplayMode.get(screenId):'standard');
 paintAuthors();const charge=$('#author')?.value||'';const mine=orders.filter(o=>!charge||chargeOf(o)[0]===charge);const active=mine.filter(o=>!['下書き','発送済','完了'].includes(o.status));let cards;if(isSalesViewer()&&view!=='floor'&&view!=='ship'){ cards=salesStatsCards(mine);}else{ cards=[['現場の未完了',active.length,''],['本日までのマーク出荷',active.filter(o=>o.markShipDate&&o.markShipDate<=today()).length,'warning']]; if(view==='floor'||view==='ship')cards.push(['未着手',mine.filter(o=>o.status==='未着手').length,''],['作業中',mine.filter(o=>o.status==='作業中').length,''],['発送済',mine.filter(o=>o.status==='発送済').length,'']); else cards.push(['作業中',mine.filter(o=>o.status==='作業中').length,''],['発送済',mine.filter(o=>o.status==='発送済').length,''],['下書き',mine.filter(o=>o.status==='下書き').length,'']); if((canManagePosting()||deskAdmin())&&['all','draft'].includes(view))cards.splice(4);}const statsNote=$('#statsnote');const statsBody=statsNote&&(statsNote.querySelector('.list-note-body')||statsNote);if(statsBody)statsBody.textContent=deskAdmin()?'この件数は、全担当の投函済みで完了していない指示書の内訳です。一覧を絞り込んでも、この件数は変わりません。':currentUser?.role==='sales'?'この件数は、自分の完了していない指示書の内訳です。一覧を絞り込んでも、この件数は変わりません。':'この件数は、担当欄で選んでいる人の完了していない指示書の内訳です。すべての担当を選んでいるときは、全員の件数です。一覧を絞り込んでも、この件数は変わりません。';$('#stats').innerHTML=cards.map(c=>{const [name,n,cl,key]=c;const on=key&&salesListFilter===key?' on':'';return `<div class="stat ${cl||''}${on}"${key?` data-sales-filter="${key}"`:''}><span>${name}</span><strong>${n}<small>件</small></strong></div>`}).join('');bindSalesStatsClicks(document);paintOrdersListBadge();ensureOrdersListBadgeClick();let list=selected();paintPostingDesk(mine);const doneTotal=list.length;if((view==='done'||view==='shipped')&&list.length>100)list=list.slice(0,100);$('#count').textContent=(view==='done'||view==='shipped')&&!doneQuery()?'検索待ち':(view==='done'||view==='shipped')&&doneTotal>list.length?`${list.length}件まで表示（該当 ${doneTotal} 件）`:`${list.length} 件`;const waiting=list.filter(o=>o.status!=='下書き'&&!o.printedAt);const printButton=$('#printunprinted');if(printButton){printButton.textContent=waiting.length?'未印刷をまとめて印刷（'+waiting.length+'件）':'未印刷をまとめて印刷';printButton.disabled=!waiting.length}const labelButton=$('#printlabels');if(labelButton)labelButton.disabled=!list.some(o=>o.status!=='下書き');const printWhen=o=>{const parts=(o.printedAt||'').split('T');return (parts[0]||'').slice(5).replace('-','/')+' '+(parts[1]||'').slice(0,5)};const canSeeFlagChecks=()=>{const role=currentUser?.role;return hasOwnerPower()||role==='floor'||role==='floor2'||role==='floor3'};const flagChecks=o=>{if(view!=='all'&&view!=='floor'&&view!=='shipped')return '';if(!canSeeFlagChecks())return '';const bits=[];if(o.printedAt){const printTitle=`印刷済 ${printWhen(o)}${o.printedBy?'　'+o.printedBy:''}`;bits.push(`<span class="flag-done" title="${esc(printTitle)}">印刷済</span>`)}if(o.pickingListed){const pickTitle=o.pickingManual?'ピッキングリスト済　主管理者による手動設定':`ピッキングリスト済${o.pickingListNumber?' '+o.pickingListNumber:''}`;bits.push(`<span class="flag-done" title="${esc(pickTitle)}">ピッキング済</span>`)}return bits.length?`<span class="flag-dones">${bits.join('')}</span>`:''};const grouped=view!=='floor'&&seesAll()&&!$('#author').value;const hideOwner=isSalesViewer()||grouped||view==='floor';const orderStage=$('#orderliststage');if(orderStage)orderStage.classList.toggle('floor-list',view==='floor'&&!shipReview);const cols=shipReview?10:(hideOwner?6:7);const headRow=$('#rows').closest('table').tHead.rows[0];headRow.innerHTML=(hideOwner?[sortHead('指示番号 / 顧客名','number'),sortHead('従業員名','employee'),sortHead('受付内容','request'),sortHead('マーク出荷日','markShipDate'),sortHead('状況','status')]:[sortHead('指示番号 / 顧客名','number'),sortHead('従業員名','employee'),sortHead('営業担当','owner'),sortHead('受付内容','request'),sortHead('マーク出荷日','markShipDate'),sortHead('状況','status')]).join('')+'<th></th>';if(shipReview)headRow.innerHTML='<th><input type="checkbox" id="shipall" aria-label="表示中をすべて選ぶ"'+(list.length&&list.every(o=>shipPick.has(o.id))?' checked':'')+'></th>'+sortHead('指示番号 / 顧客名','number')+sortHead('従業員名','employee')+'<th>出荷方法</th><th>作業者</th><th>発送日時</th><th>バーコード</th><th>発行者</th><th>発行日時</th><th></th>';
 const row=o=>{
  if(shipReview){const selected=detailOrderId===o.id?' is-selected':'';return `<tr class="order-row${selected}" data-id="${o.id}"><td><input type="checkbox" class="shippick" data-id="${o.id}"${shipPick.has(o.id)?' checked':''}></td><td title="${esc((o.number||'')+' '+(o.customer||''))}"><span class="dm-primary"><span class="number">${esc(o.number)}</span></span><strong class="dm-secondary">${esc(o.customer)}</strong></td><td>${cellEllip(o.employee)}</td><td>${cellEllip(shipHow(o.shipMethod,o.shipMethodNote))}</td><td>${cellEllip(o.shipWorker)}</td><td>${cellEllip(scanWhen(o.shippedAt)||'—')}</td><td>${cellEllip(o.barcodeScanAt?'発行済':'未発行')}</td><td>${cellEllip(o.barcodeScanAt?(o.barcodeScanBy||'—'):'—')}</td><td>${cellEllip(o.barcodeScanAt?(scanWhen(o.barcodeScanAt)||'—'):'—')}</td><td><button class="quiet open" data-id="${o.id}">開く</button></td></tr>`}
  const made=o.authorId&&o.assigneeId&&o.authorId!==o.assigneeId?`<span class="dm-secondary">作成 ${esc(o.authorName)}</span>`:'';
  const statusCell=orderStatusBlock(o,flagChecks);
  const selected=detailOrderId===o.id?' is-selected':'';
  const alert=dueHasAlert(o)?' due-alert':'';
  return `<tr class="order-row${selected}${alert}" data-id="${o.id}"><td title="${esc((o.number||'')+(o.sample?' ・サンプル':'')+' '+(o.customer||''))}"><span class="metaline"><span class="number dm-secondary">${o.number}${o.sample?' ・サンプル':''}</span>${flagChecks(o)}</span><strong class="dm-primary">${esc(o.customer)}</strong>${made}</td><td>${cellEllip(o.employee)}</td>${hideOwner?'':'<td>'+cellEllip(o.owner)+'</td>'}<td>${requestCellHtml(o)}</td>${['markShipDate'].map(k=>`<td class="${o[k]&&o[k]<today()&&!['下書き','発送済','完了'].includes(o.status)?'late':''}" title="${esc(o[k]||'未定')}">${esc(o[k])||'未定'}</td>`).join('')}<td>${statusCell}</td><td>${orderActionsHtml(o)}</td></tr>`;
 };
 const empty=(view==='done'||view==='shipped')&&!doneQuery()?'顧客名・従業員名・指示番号、または期間を指定すると表示します。':view==='done'?'該当する完了した指示書はありません。<br>キーワードか期間を変えてください。':view==='shipped'?'該当する発送済の指示書はありません。<br>キーワードか期間を変えてください。':shipReview?'発送済の指示書はありません。':'該当する指示書はありません。<br>条件を変更するか、新しい指示書を作成してください。';
 let body='';
 let grid='';
 const pushGroup=(label,rows,extra='')=>{
  const overdue=extra.includes('期限超過');
  body+=`<tr class="authorhead${overdue?' authorhead-overdue':''}"><td colspan="${cols}">${label}${extra}<span>${rows.length} 件</span></td></tr>`+rows.map(row).join('');
  grid+=`<div class="dm-group${overdue?' dm-group-overdue':''}">${label}${extra}<span>${rows.length} 件</span></div>`+rows.map(o=>orderGridCard(o,flagChecks)).join('');
 };
 if(!list.length){
  body=`<tr><td colspan="${cols}" class="empty">${empty}</td></tr>`;
  grid=`<div class="dm-empty">${empty}</div>`;
 }else if(view==='floor'){
  const dates=new Map();for(const o of list){const day=o.markShipDate||'';if(!dates.has(day))dates.set(day,[]);dates.get(day).push(o)}
  for(const [day,rows] of dates){pushGroup(`マーク出荷日：${esc(day)||'未設定'}`,rows,day&&day<today()?' ／ 期限超過':'')}
 }else if(seesAll()&&!$('#author').value){
  const groups=new Map();for(const o of list){const [key,name]=chargeOf(o);if(!groups.has(key))groups.set(key,{name,rows:[]});groups.get(key).rows.push(o)}
  for(const g of [...groups.values()].sort((a,b)=>a.name.localeCompare(b.name,'ja'))){pushGroup(esc(g.name),g.rows)}
 }else{
  body=list.map(row).join('');
  grid=list.map(o=>orderGridCard(o,flagChecks)).join('');
 }
 $('#rows').innerHTML=body;
 const gridEl=$('#orderlistgrid');
 if(gridEl){gridEl.innerHTML=grid;gridEl.hidden=mode!=='grid'}
 if(stage&&typeof DisplayMode!=='undefined')DisplayMode.apply(stage,screenId);
 paintDeskLayout(list);
 const foot=$('#tablefoot');const footBody=foot&&(foot.querySelector('.list-note-body')||foot);const footSummary=foot&&foot.querySelector('summary');const footText=view==='floor'?floorOrderNote:(view==='done'||view==='shipped')&&!doneQuery()?'顧客名・従業員名・指示番号、または期間を指定すると表示します。':(view==='done'||view==='shipped')&&doneTotal>100?'100件まで表示しています。条件を狭めてください。':shipReview?'出荷方法、作業者、バーコード発行を確認して、選んだ指示書を完了にできます。':seesAll()?'本担当ごとにまとめています。代理が作成した場合は、指示書の下に作成者と出ます。':'自分の担当か、自分が作成した指示書を表示しています。期日の早い順です。';if(footBody)footBody.textContent=footText;if(footSummary)footSummary.textContent=view==='floor'?'並び順の説明':'一覧の説明';
 bindOrderListActions(document);
 ensureOrderDetailControls();
 if(detailOrderId&&!list.some(o=>o.id===detailOrderId))detailOrderId=null;
 paintOrderDetail();
}

function addItem(x={}){const el=document.createElement('div');el.className='item';el.innerHTML=[['name','商品名','text'],['maker','メーカー','text'],['sku','品番','text'],['size','サイズ','text']].map(([k,label,t])=>`<label>${label}<input data-key="${k}" type="${t}" value="${esc(x[k])}" ${k==='name'?'required':''}></label>`).join('')+`<label>新古<select data-key="condition"><option>新品</option><option>中古</option><option>未指定</option></select></label><label>枚数<input data-key="quantity" type="number" min="1" max="99999" step="1" value="${x.quantity??1}" required></label><button type="button" class="remove" aria-label="この商品を削除">×</button><label class="itemnote">商品ごとの備考<input data-key="note" value="${esc(x.note)}"></label><input data-key="lineId" type="hidden" value="${esc(x.lineId||'')}">`;el.querySelector('select').value=x.condition||'新品';el.querySelector('.remove').onclick=()=>{el.remove();dirty=true};$('#items').append(el)}
function fillAssignee(order){const sel=$('#form').elements.assigneeId;if(!sel)return;const people=assignees.slice().sort((a,b)=>a.name.localeCompare(b.name,'ja'));sel.innerHTML=people.map(p=>`<option value="${p.id}">${esc(p.name)}</option>`).join('')||'<option value="">利用者がいません</option>';const id=order?.assigneeId||(!order&&currentUser?.id);if(id&&[...sel.options].some(o=>o.value===String(id))){sel.value=String(id);return}const named=order?.owner&&[...sel.options].find(o=>o.textContent===order.owner);if(named){sel.value=named.value;return}if(order?.owner)sel.insertAdjacentHTML('afterbegin',`<option value="" selected>${esc(order.owner)}</option>`)}
function editorReadOnly(){return !hasOwnerPower()&&(view==='floor'||currentUser?.role==='floor'||['floor2','floor3'].includes(currentUser?.role))}
function lockReceived(o){const el=$('#form').elements.namedItem('received');if(!el)return;el.readOnly=true;el.value=!o||o.status==='下書き'?today():(o.received||today())}

function syncEditorFormatsSaveLabel(){
 const item=$('#editorformatsmenu')?.querySelector('[data-format-action="save"]');
 const save=$('#personalformatsave');
 if(item&&save)item.textContent=save.textContent||'保存';
}
function closeEditorFormatsMenu(){
 const menu=$('#editorformatsmenu');
 if(menu)menu.hidden=true;
 const btn=$('#editorformats');
 if(btn)btn.setAttribute('aria-expanded','false');
}
function toggleEditorFormatsMenu(){
 const menu=$('#editorformatsmenu');
 if(!menu||$('#editorformatswrap')?.hidden)return;
 const open=menu.hidden;
 if(open)syncEditorFormatsSaveLabel();
 menu.hidden=!open;
 $('#editorformats')?.setAttribute('aria-expanded',String(open));
}
function openEditor(o=null, preset=null){delete $('#editor').dataset.formatId;editing=o?structuredClone(o):null;$('#form').reset();$('#items').innerHTML='';$('#formerror').textContent='';const d=o||{...preset,received:today(),assigneeId:currentUser?.id||'',owner:currentUser?.name||''};for(const [k,v] of Object.entries(d)){const el=$('#form').elements.namedItem(k);if(el&&typeof v!=='object'&&el.name!=='assigneeId')el.value=v}fillAssignee(d);lockReceived(o);for(const item of (d.items?.length?d.items:[{},{},{}]))addItem(item);const posted=o&&o.status!=='下書き';$('#edittitle').textContent=o?'指示書を確認・編集':'指示書を作成';$('#editnumber').textContent=o?(o.number||'下書き'):'新規';$('#progressarea').hidden=!posted||view==='floor';$('#draft').hidden=!!posted;$('#post').textContent=posted?'変更を保存':'投函する';$('#copy').hidden=!o;$('#print').hidden=!o||o.status==='下書き';$('#printlabelsheet').hidden=true;$('#historyarea').hidden=!o;$('#history').textContent='';if(o)api('/api/history/'+o.id).then(h=>{if(editing?.id===o.id)$('#history').innerHTML=h.length?h.map(historyMarkup).join(''):'履歴はありません。'}).catch(()=>{});if(typeof applySheetTemplate==='function')applySheetTemplate(o||preset);const floor=editorReadOnly();$('#edittitle').textContent=floor?'指示書を確認（閲覧専用）':o?'指示書を確認・編集':'指示書を作成';$('#form').querySelectorAll('input,textarea,select').forEach(e=>{e.disabled=floor;if(e.tagName!=='SELECT')e.readOnly=floor});$('#post').hidden=floor;$('#personalformatspick').hidden=true;$('#personalformatsave').hidden=true;const formatsWrap=$('#editorformatswrap');if(formatsWrap)formatsWrap.hidden=!canManagePosting();closeEditorFormatsMenu();$('#personalformatsave').textContent='自分の書式に保存';syncEditorFormatsSaveLabel();$('#draft').hidden=!canUseDrafts()||!!posted;$('#additem').hidden=floor;$('#items').querySelectorAll('.remove').forEach(e=>e.hidden=floor);if(floor)$('#copy').hidden=true;const contWrap=$('#continueNextOrderWrap');if(contWrap){contWrap.hidden=floor||!!posted;if(contWrap.hidden&&$('#continueNextOrder'))$('#continueNextOrder').checked=false;}dirty=false;if(!o){const zoom=$('#sheetzoom');if(zoom){zoom.value='0.85';const paper=document.querySelector('.papersheet');if(paper)paper.style.zoom='0.85'}}window.ContractProducts?.syncButton();if(!$('#editor').open)$('#editor').showModal()}
function gather(status){if(currentUser?.role==='floor')return {...structuredClone(editing),status};const d=Object.fromEntries(new FormData($('#form')));d.status=status;const sel=$('#form').elements.assigneeId;if(sel?.value){d.assigneeId=Number(sel.value);d.owner=sel.selectedOptions[0].textContent}else if(editing){d.assigneeId=editing.assigneeId;d.owner=editing.owner}d.items=[...document.querySelectorAll('.item')].map(el=>{const x={};el.querySelectorAll('[data-key]').forEach(e=>x[e.dataset.key]=e.dataset.key==='quantity'?Number(e.value):e.value.trim());return x}).filter(x=>['name','maker','sku','size','note','note2','stock'].some(k=>String(x[k]||'').trim())||x.quantity>=1);if(d.method!=='その他')d.methodNote='';else d.methodNote=String(d.methodNote||'').trim();if(editing){d.id=editing.id;d.version=editing.version;d.sample=editing.sample||false}return d}
function closeEditor(){if(busy)return;if(dirty&&!confirm('保存していない変更を破棄して閉じますか？'))return;$('#editor').close();dirty=false}
$('#form').addEventListener('input',e=>{if(!editorReadOnly()&&!e.target.closest('.presetbox,.sheettools'))dirty=true});$('#close').onclick=closeEditor;$('#editor').addEventListener('cancel',e=>{e.preventDefault();closeEditor()});$('#new').onclick=()=>openEditor();$('#additem').onclick=()=>{addItem();dirty=true};$('#refresh').onclick=()=>refresh().then(()=>toast('一覧を更新しました。')).catch(e=>toast(e.message));
function printUnprinted(){const list=selected().filter(o=>o.status!=='下書き'&&!o.printedAt);if(!list.length){toast('未印刷の指示書はありません。');return}if(list.length>40){toast('一度に印刷・プレビューできるのは40件までです。条件を絞って分けてください。');return}if(typeof queuePrint==='function')queuePrint(list,false,true)}
$('#printunprinted').onclick=()=>printUnprinted();
$('#printlabels').onclick=()=>{const list=selected().filter(o=>o.status!=='下書き');if(!list.length){toast('宛名にできる指示書はありません。');return}if(list.length>40){toast('一度に印刷できるのは40件までです。条件を絞って分けてください。');return}if(typeof queuePrint==='function')queuePrint(list,true,true)};
$('#form').onsubmit=async e=>{e.preventDefault();if(busy||editorReadOnly())return;const status=editing&&editing.status!=='下書き'?$('#editstatus').value:(canUseDrafts()&&e.submitter?.value==='draft')?'下書き':'未着手';const keepNext=!!($('#continueNextOrder')?.checked&&(!editing||editing.status==='下書き'));const payload={...gather(status),postingReady:false};busy=true;$('#formerror').textContent='';document.querySelectorAll('.dialogactions button').forEach(b=>b.disabled=true);try{await api('/api/orders',payload);dirty=false;await refresh();if(keepNext){const next={...structuredClone(payload),employee:'',phonetic:'',sex:'',management:'',employeeNumber:'',employmentDate:'',notes:'',repair:'',finishDate:''};delete next.id;delete next.version;delete next.sample;delete next.status;delete next.postingReady;delete next.number;delete next.webRequestId;openEditor(null,next);if(typeof syncMethodNote==='function')syncMethodNote();if($('#continueNextOrder'))$('#continueNextOrder').checked=true;$('#form').elements.namedItem('employee')?.focus();toast('保存しました。続けて次の人を入力できます。')}else{$('#editor').close();toast(status==='下書き'?'下書きに保存しました。':status==='未着手'?'保存しました。現場の作業一覧に出ます。':'変更を保存しました。')}}catch(e){$('#formerror').textContent=e.message;$('#formerror').scrollIntoView({block:'nearest'})}finally{busy=false;document.querySelectorAll('.dialogactions button').forEach(b=>b.disabled=false)}};
$('#copy').onclick=()=>{if(editorReadOnly())return;if(dirty&&!confirm('保存前の変更も含めて、新しい下書きとして複製しますか？'))return;runDuplicateDraft()};
$('#editorformats')?.addEventListener('click',e=>{e.preventDefault();e.stopPropagation();toggleEditorFormatsMenu()});
$('#editorformatsmenu')?.addEventListener('click',e=>{
 const btn=e.target.closest('[data-format-action]');
 if(!btn)return;
 e.preventDefault();
 closeEditorFormatsMenu();
 if(btn.dataset.formatAction==='pick')$('#personalformatspick')?.click();
 else if(btn.dataset.formatAction==='save')$('#personalformatsave')?.click();
});
document.addEventListener('click',e=>{
 const wrap=$('#editorformatswrap');
 if(!wrap||wrap.hidden||wrap.contains(e.target))return;
 closeEditorFormatsMenu();
});

function shipHow(method,note){if(!method)return '記録なし';return method==='その他'&&note?'その他（'+note+'）':method}
function syncShipMethod(){const note=$('#shipmethodnote');if(note)note.hidden=$('#shipstep')?.value!=='ship'||$('#shipmethod').value!=='その他'}
function syncShipStep(){const ship=$('#shipstep')?.value==='ship';const methodLabel=$('#shipmethodlabel');if(methodLabel)methodLabel.hidden=!ship;syncShipMethod();const btn=$('#shipsubmit');if(btn)btn.textContent=ship?'発送済にする':'記録する'}
function scanWhen(v){if(!v)return '';const p=String(v).split('T');return (p[0]||'').slice(5).replace('-','/')+' '+(p[1]||'').slice(0,5)}
async function loadShipWorkers(){const sel=$('#shipworker');if(!sel)return;const rows=await api('/api/ship-workers');const keep=sel.value;sel.innerHTML=rows.map(r=>`<option value="${r.id}">${esc(r.name)}</option>`).join('')||'<option value="">作業者がいません</option>';sel.value=rows.some(r=>String(r.id)===keep)?keep:(currentUser&&rows.some(r=>r.id===currentUser.id)?String(currentUser.id):(rows[0]?String(rows[0].id):''))}
function pickingFrameUrl(){
  const query=new URLSearchParams({embed:'1'});
  const route=new URLSearchParams(location.search);
  if(route.get('view')==='picking'&&route.get('board')==='1'){
    for(const key of ['board','list','history','bucket','q','from','to','page']){
      if(route.has(key))query.set(key,route.get(key));
    }
  }
  return '/picking?'+query.toString();
}
const RENTAL_DESK_VIEWS={'rental-home':'/rental','rental-wearers':'/rental/wearers','rental-transfers':'/rental/transfer-schedules','rental-fees':'/rental/rental-fees','rental-data':'/rental/rental-fees'};
const RENTAL_DESK_TITLES={'rental-home':'概要','rental-wearers':'着用者一覧','rental-transfers':'異動一覧','rental-fees':'料金・請求','rental-data':'料金・請求'};
function isRentalDeskView(name){return Object.prototype.hasOwnProperty.call(RENTAL_DESK_VIEWS,name)}
function canOpenRentalDesk(){return currentUser?.role==='owner'||currentUser?.role==='sales'||currentUser?.role==='warehouse'||!!currentUser?.manage}
function rentalDeskPathToView(path){if(/^\/rental\/wearers\/?$/.test(path))return 'rental-wearers';if(/^\/rental\/(transfer-schedules|transfers)\/?$/.test(path))return 'rental-transfers';if(/^\/rental\/rental-fees\/?$/.test(path))return 'rental-fees';if(/^\/rental\/data-view\/?$/.test(path))return 'rental-fees';if(/^\/rental\/?$/.test(path))return 'rental-home';return ''}
function rentalDeskFrameUrl(viewName){const path=RENTAL_DESK_VIEWS[viewName]||'/rental';const parent=new URLSearchParams(location.search);const q=new URLSearchParams({embed:'1'});for(const key of ['customer_id','tab','month','kind','service_type']){const value=parent.get(key);if(value)q.set(key,value)}return path+'?'+q.toString()}
function rentalDeskParentUrl(viewName,search){const url=new URL('/?module=desk',location.origin);url.searchParams.set('view',viewName);const src=new URLSearchParams(search||location.search);for(const key of ['customer_id','tab','month','kind','service_type']){const value=src.get(key);if(value)url.searchParams.set(key,value);else url.searchParams.delete(key)}return url.pathname+url.search}
function injectRentalDeskEmbedStyle(frame){try{const doc=frame.contentDocument;if(doc&&!doc.getElementById('desk-embed-style')){const style=doc.createElement('style');style.id='desk-embed-style';style.textContent='.rental-brand .brandrow,.rental-brand .workspace-back,.rental-brand .menu-title,.rental-brand .menu-user,.rental-side-nav #customer-nav,.page-title,.foundation-note,#workspace-switcher{display:none!important}.rental-brand{display:flex;align-items:center;gap:8px}.rental-layout{display:block}body{margin:0}main{margin:0;padding:12px 16px;max-width:none}';doc.head.appendChild(style)}}catch(e){}}
function followRentalEmbedNav(data){if(!data||typeof isRentalDeskView!=='function')return;const next=rentalDeskPathToView(String(data.path||''));if(!next||!canOpenRentalDesk())return;const nav=document.querySelector('#desknav .nav[data-view="'+next+'"]');if(!nav||nav.hidden)return;const search=String(data.search||'');try{const parentUrl=rentalDeskParentUrl(next,search);const hist=deskHistoryApi();if(hist){if(hist.isRestoring()||window.deskHistoryBooting)hist.replace(parentUrl);else hist.push(parentUrl)}else history.replaceState(null,'',parentUrl)}catch(e){}if(view!==next){view=next;document.querySelectorAll('.nav[data-view]').forEach(n=>n.classList.toggle('active',n.dataset.view===next));listChrome()}else{document.querySelectorAll('.nav[data-view]').forEach(n=>n.classList.toggle('active',n.dataset.view===next))}if(typeof deskNavSync==='function')deskNavSync()}
window.isRentalDeskView=isRentalDeskView;
window.followRentalEmbedNav=followRentalEmbedNav;
window.deskHistoryBooting=true;
function deskHistoryApi(){return window.DeskHistory||null}
function setDeskFrameUrl(frame,want,onload){if(!frame||!want)return;const hist=deskHistoryApi();if(hist&&hist.setFrameUrl){hist.setFrameUrl(frame,want,onload);return}if(typeof onload==='function')frame.onload=onload;if(frame.getAttribute('src')!==want)frame.src=want}
function deskFrameUrl(frame){return frame?(frame.dataset.frameUrl||frame.getAttribute('src')||''):''}
function currentDeskModule(){if(document.documentElement.dataset.workspaceEntry==='home'||(document.getElementById('workspace-home')&&!document.getElementById('workspace-home').hidden))return 'home';if(document.body.classList.contains('catalog-stock'))return 'stock';if(document.body.classList.contains('catalog-kintai'))return 'mark';if(document.body.classList.contains('catalog-info'))return 'info';return 'desk'}
function buildDeskHistoryUrl(){const module=currentDeskModule();if(module==='home')return '/';const url=new URL('/',location.origin);const cur=new URLSearchParams(location.search);url.searchParams.set('module',module);if(module==='stock'){const section=typeof stockSection!=='undefined'?stockSection:(cur.get('section')||'list');url.searchParams.set('section',section);if(cur.get('customerId'))url.searchParams.set('customerId',cur.get('customerId'));if(cur.get('code'))url.searchParams.set('code',cur.get('code'));return url.pathname+url.search}if(module==='mark'){if(typeof kintaiSection!=='undefined'&&kintaiSection){if(['register','summary','daily'].includes(kintaiSection))return '/kintai/'+kintaiSection;if(['tot','leave','report','label-billing'].includes(kintaiSection)){url.searchParams.set('kintai',kintaiSection);return url.pathname+url.search}if(kintaiSection==='attendance')return '/?module=mark'}return '/?module=mark'}const nextView=view==='draft'?'all':view;if(nextView)url.searchParams.set('view',nextView);if(typeof isRentalDeskView==='function'&&isRentalDeskView(nextView)){for(const key of ['customer_id','tab','month','kind','service_type']){const value=cur.get(key);if(value)url.searchParams.set(key,value)}}if(nextView==='work-batches'&&cur.get('workBatch'))url.searchParams.set('workBatch',cur.get('workBatch'));if(nextView==='picking'&&cur.get('board')==='1'){for(const key of ['board','list','history','bucket','q','from','to','page']){if(cur.has(key))url.searchParams.set(key,cur.get(key))}}return url.pathname+url.search}
function captureDeskListFilters(){const snap={};for(const id of ['search','status','from','to','author']){const el=$('#'+id);snap[id]=el?el.value:''}const due=$('#dueneed');snap.dueneed=!!(due&&due.checked);snap.salesListFilter=salesListFilter;return snap}
function applyDeskListFilters(snap){if(!snap)return;for(const id of ['search','status','from','to','author']){const el=$('#'+id);if(el&&snap[id]!=null)el.value=snap[id]}const due=$('#dueneed');if(due)due.checked=!!snap.dueneed;if(snap.salesListFilter!==undefined)salesListFilter=snap.salesListFilter}
function recordDeskHistory(replace){const url=buildDeskHistoryUrl();const hist=deskHistoryApi();const restoringNow=!!(hist&&hist.isRestoring&&hist.isRestoring());const useReplace=!!replace||!!window.deskHistoryBooting||restoringNow;const kept=restoringNow&&hist&&hist.mark&&hist.mark()&&hist.mark().filters;const extra={filters:kept||captureDeskListFilters()};const marked=hist&&hist.mark&&hist.mark();if(marked&&marked.dialog)extra.dialog=marked.dialog;try{if(hist){if(useReplace)hist.replace(url,extra);else hist.push(url,extra)}else history[useReplace?'replaceState':'pushState']({deskHistory:extra},'',url)}catch(e){}}
function rememberDeskListFilters(){if(window.deskHistoryBooting)return;if(window.DeskHistory&&DeskHistory.isRestoring&&DeskHistory.isRestoring())return;recordDeskHistory(true)}
window.buildDeskHistoryUrl=buildDeskHistoryUrl;
window.recordDeskHistory=recordDeskHistory;
async function restoreDeskHistoryFromLocation(){const home=document.getElementById('workspace-home');const query=new URLSearchParams(location.search);const module=query.get('module');const atHome=(!module||module==='home')&&(!location.search||module==='home');if(atHome&&home&&typeof showWorkspaceHome==='function'&&window.showTopMenu!==false){if(home.hidden)showWorkspaceHome();document.querySelectorAll('dialog[open]').forEach(d=>{try{d.close()}catch(e){}});return}if(home)home.hidden=true;document.documentElement.removeAttribute('data-workspace-entry');if(module==='stock'&&typeof showCatalog==='function'){await showCatalog('stock');return}if(module==='mark'&&typeof showCatalog==='function'){if(typeof kintaiSectionFromLocation==='function'){const section=kintaiSectionFromLocation();if(section)kintaiSection=section}await showCatalog('kintai');return}if(module==='info'&&typeof showCatalog==='function'){await showCatalog('info');return}if(typeof showCatalog==='function')await showCatalog('desk');const mark=window.DeskHistory&&DeskHistory.mark&&DeskHistory.mark();if(mark&&mark.filters){applyDeskListFilters(mark.filters);if(typeof render==='function')render()}}
window.restoreDeskHistoryFromLocation=restoreDeskHistoryFromLocation;
async function deskHistoryLeaveGuard(){if(document.body.classList.contains('catalog-kintai')){if(typeof confirmKintaiShiftLeave==='function'&&!(await confirmKintaiShiftLeave()))return false;if(typeof confirmKintaiBihinLeave==='function'&&!(await confirmKintaiBihinLeave()))return false}const frames=['rentalframe','barcodeissueframe','stockframe','pickingframe','legacypickingframe'];for(const id of frames){const frame=document.getElementById(id);if(!frame||frame.hidden)continue;try{const win=frame.contentWindow;if(win&&typeof win.deskEmbedCanLeave==='function'&&!(await win.deskEmbedCanLeave()))return false}catch(e){}}if(typeof dirty!=='undefined'&&dirty&&document.getElementById('editor')&&document.getElementById('editor').open){if(!confirm('保存していない変更を破棄して閉じますか？'))return false;dirty=false}return true}
window.deskHistoryLeaveGuard=deskHistoryLeaveGuard;
function listChrome(){const formats=$('#personalformatsopen');if(formats)formats.hidden=!canManagePosting();const postingDesk=$('#postingdesk');if(postingDesk)postingDesk.hidden=!canUseDrafts()||!['all','draft'].includes(view);const postingBatch=$('#postingbatch');if(postingBatch)postingBatch.hidden=!canUseDrafts()||view!=='draft';if(typeof updateWorkBatchButtons==="function")updateWorkBatchButtons();if(view==='cleaning-fees')view='all';const workBatches=view==='work-batches',webRequests=view==='web-requests',shipping=view==='ship',carryIn=view==='carry-in',carryOut=view==='carry-out',legacyPicking=view==='legacy-picking',picking=view==='picking'||legacyPicking||carryIn||carryOut,labels=view==='labels',placement=view==='placement',shipinfo=view==='shipinfo'||view==='shiplist',nameinfo=view==='nameinfo'||view==='namesource',sizesheet=view==='sizesheet',kintai=view==='kintai',barcodeDelivery=view==='barcode-delivery',barcodeIssue=view==='barcode-issue',rentalDesk=typeof isRentalDeskView==='function'&&isRentalDeskView(view),quiet=workBatches||webRequests||picking||shipping||labels||placement||shipinfo||nameinfo||sizesheet||kintai||barcodeDelivery||barcodeIssue||rentalDesk;document.body.classList.toggle('picking',picking);document.body.classList.toggle('barcode-issue',barcodeIssue);document.body.classList.toggle('rental-desk',rentalDesk);$('#pickingdesk').hidden=!picking;const barcodeIssueDesk=$('#barcodeissuedesk');if(barcodeIssueDesk)barcodeIssueDesk.hidden=!barcodeIssue;if(barcodeIssue){const frame=$('#barcodeissueframe');const ssid=new URLSearchParams(location.search).get('size_sheet_id')||'';const want='/rental/uniforms?embed=1'+(ssid?('&size_sheet_id='+encodeURIComponent(ssid)):'');if(frame&&deskFrameUrl(frame)!==want){setDeskFrameUrl(frame,want,function(){try{const doc=frame.contentDocument;if(doc&&!doc.getElementById('desk-embed-style')){const style=doc.createElement('style');style.id='desk-embed-style';style.textContent='.rental-menu,.rental-brand,.page-title,.foundation-note,#workspace-switcher{display:none!important}.rental-layout{display:block}body{margin:0}main{margin:0;padding:12px 16px;max-width:none}';doc.head.appendChild(style)}}catch(e){}})}}const rentalDeskBox=$('#rentaldesk');if(rentalDeskBox)rentalDeskBox.hidden=!rentalDesk;if(rentalDesk){const frame=$('#rentalframe');const want=rentalDeskFrameUrl(view);if(frame){let drifted=false;try{const loc=frame.contentWindow&&frame.contentWindow.location;if(loc&&loc.pathname&&loc.pathname!=='blank'&&loc.pathname!=='about:blank'){drifted=rentalDeskPathToView(loc.pathname)!==view||!(loc.search||'').includes('embed=1')}}catch(e){drifted=true}if(deskFrameUrl(frame)!==want||drifted){setDeskFrameUrl(frame,want,function(){injectRentalDeskEmbedStyle(frame);try{const loc=frame.contentWindow&&frame.contentWindow.location;if(loc)followRentalEmbedNav({path:loc.pathname,search:loc.search})}catch(e){}})}}}const legacyFrame=$('#legacypickingframe');const pickingFrame=$('#pickingframe');legacyFrame.hidden=!legacyPicking;pickingFrame.hidden=legacyPicking;if(legacyPicking){
 const url='/picking?embed=1&legacy-scan=1';
 if(deskFrameUrl(legacyFrame)!==url)setDeskFrameUrl(legacyFrame,url);
 const menu=$('.legacy-nav');if(menu)menu.open=true;
}if(picking&&!legacyPicking){const frame=$('#pickingframe');const want=carryIn?'/picking?embed=1&carry=in':carryOut?'/picking?embed=1&carry=out':pickingFrameUrl();if(frame){let drifted=false;try{const path=frame.contentWindow&&frame.contentWindow.location&&frame.contentWindow.location.pathname;drifted=!!path&&path!=='/picking'}catch{drifted=true}if(arguments[0]||deskFrameUrl(frame)!==want||drifted){frame.style.visibility='hidden';setDeskFrameUrl(frame,want,()=>{frame.style.visibility=''})}}}$('main>header').hidden=picking||workBatches||barcodeIssue||rentalDesk;$('#workbatches').hidden=!workBatches;const wrDesk=$('#webrequestsdesk');if(wrDesk)wrDesk.hidden=!webRequests;$('.workspace').hidden=workBatches||webRequests||picking||placement||shipinfo||nameinfo||sizesheet||kintai||barcodeDelivery||barcodeIssue||rentalDesk;$('#shipdesk').hidden=!shipping;const bdelivDesk=$('#barcodedeliverydesk');if(bdelivDesk)bdelivDesk.hidden=!barcodeDelivery;$('#labeldesk').hidden=!labels;$('#placementdesk').hidden=!placement;$('#shipinfodesk').hidden=!shipinfo;$('#nameinfodesk').hidden=view!=='nameinfo';const nsDesk=$('#namesourcedesk');if(nsDesk)nsDesk.hidden=view!=='namesource'||!hasOwnerPower();const ssDesk=$('#sizesheetdesk');if(ssDesk)ssDesk.hidden=!sizesheet||!['owner','floor2','floor3'].includes(currentUser?.role);const kintaiDesk=$('#kintaidesk');if(kintaiDesk)kintaiDesk.hidden=!kintai;$('.sectionheading').hidden=labels||placement||shipinfo||nameinfo||sizesheet||kintai||barcodeDelivery||barcodeIssue||webRequests||rentalDesk;document.querySelector('.filters').hidden=quiet;const orderWrap=document.querySelector('#orderliststage .tablewrap')||document.querySelector('.workspace .tablewrap');if(orderWrap)orderWrap.hidden=quiet;const orderStage=$('#orderliststage');if(orderStage){orderStage.hidden=quiet;if(quiet)closeOrderDetail()}$('#tablefoot').hidden=quiet;$('#count').hidden=quiet;$('#refresh').hidden=quiet;$('#printunprinted').hidden=quiet||view==='all'||view==='draft'||view==='done'||view==='shipped';$('#printlabels').hidden=quiet||view==='all'||view==='draft'||view==='done'||view==='shipped';$('#stats').hidden=picking||labels||placement||shipinfo||nameinfo||sizesheet||kintai||barcodeDelivery||barcodeIssue||webRequests||rentalDesk||view==='done'||view==='shipped';$('#statsnote').hidden=$('#stats').hidden;const foot=document.querySelector('main>footer');if(foot)foot.hidden=quiet;$('#new').hidden=picking||labels||placement||shipinfo||nameinfo||sizesheet||kintai||barcodeDelivery||barcodeIssue||webRequests||rentalDesk||view==='floor'||view==='done'||view==='shipped'||!canManagePosting();$('#placementnew').hidden=!placement||(!hasOwnerPower()&&!['floor2','floor3'].includes(currentUser?.role));$('#shipinfoexport').hidden=!shipinfo;$('#shipinfoimport').hidden=!shipinfo||!hasOwnerPower();$('#shipinfonew').hidden=!shipinfo||!hasOwnerPower();$('#namenew').hidden=view!=='nameinfo'||!hasOwnerPower();$('#openshipped').hidden=view!=='floor';const waitingButton=document.getElementById('boxwaitingopen');if(waitingButton)waitingButton.hidden=view!=='floor';$('#opendone').hidden=view!=='all'&&view!=='floor';$('#closedone').hidden=view!=='done'&&view!=='shipped';if(view!=='all'&&shipReview){shipReview=false;shipPick.clear()}const review=$('#shipreview');if(review){review.hidden=view!=='all';review.textContent=shipReview?'通常の一覧に戻る':'発送済を確認'}const complete=$('#shipcomplete');if(complete)complete.hidden=view!=='all'||!shipReview;$('#thismonth').hidden=view!=='done'&&view!=='shipped';const dueFilter=$('#duefilter');if(dueFilter)dueFilter.hidden=view!=='all';$('#status').closest('label').hidden=view==='draft'||view==='done'||view==='shipped';if(shipping)loadShipWorkers().catch(()=>{});const draftStatus=[...$('#status').options].find(o=>o.value==='下書き');if(draftStatus){draftStatus.hidden=view==='all'||view==='floor';if((view==='all'||view==='floor')&&$('#status').value==='下書き')$('#status').value=''}const shipStatus=[...$('#status').options].find(o=>o.value==='発送済');if(shipStatus){shipStatus.hidden=view==='floor';if(view==='floor'&&$('#status').value==='発送済')$('#status').value=''}const doneStatus=[...$('#status').options].find(o=>o.value==='完了');if(doneStatus){doneStatus.hidden=true;if($('#status').value==='完了')$('#status').value=''}$('#title').textContent=kintai?'マーク管理':sizesheet?'サイズ表作成':webRequests?'WEB依頼受付':nameinfo?(view==='namesource'?'ネーム情報（ソース）':'ネーム情報'):shipinfo?'出荷情報一覧':placement?'貼付け位置':labels?'宛名書き・管理票印刷':carryIn?'管理担当持込(入力)':carryOut?'管理担当持込(出力)':picking?'ピッキングリスト':shipping?'出荷仕分け':barcodeDelivery?'バーコード集配確認':barcodeIssue?'バーコード発行':rentalDesk?(RENTAL_DESK_TITLES[view]||'ユニフォーム管理'):view==='floor'?'現場の作業一覧':view==='draft'?'指示書一覧':view==='done'?'完了した指示書':view==='shipped'?'発送済の指示書':'指示書一覧';$('#listheading').textContent=shipping?'バーコードで作業を記録':barcodeDelivery?'バーコード集配確認':view==='floor'?'投函された指示書':view==='draft'?'下書きの指示書':view==='done'?'条件に合う完了した指示書':view==='shipped'?'条件に合う発送済の指示書':view==='all'&&shipReview?'発送済の確認':'登録された指示書';if(typeof deskNavSync==='function')deskNavSync()}
document.querySelectorAll('[data-view]').forEach(b=>b.onclick=()=>switchDeskView(b.dataset.view));
function syncCatalogChromeForView(next){const mark=typeof isMarkOpsView==='function'?isMarkOpsView(next):(next==='done'||next==='shipped')&&document.body.classList.contains('catalog-info');if(next==='done'||next==='shipped')return;if(mark){document.body.classList.add('catalog-info');document.body.classList.remove('catalog-stock','catalog-kintai');const desk=$('#desknav');if(desk)desk.hidden=true;const ops=$('#markopsnav');if(ops)ops.hidden=false;const stockNav=$('#stocknav');if(stockNav)stockNav.hidden=true;const kintaiNav=$('#kintainav');if(kintaiNav)kintaiNav.hidden=true;const title=$('#brandtitle');if(title){title.textContent='マーク業務全般';document.title='マーク業務全般'}return}if(['all','draft','web-requests','carry-out'].includes(next)||(typeof isRentalDeskView==='function'&&isRentalDeskView(next))){document.body.classList.remove('catalog-info','catalog-stock','catalog-kintai');const desk=$('#desknav');if(desk)desk.hidden=false;const ops=$('#markopsnav');if(ops)ops.hidden=true;const title=$('#brandtitle');if(title){title.textContent='営業デスク';document.title='営業デスク'}else document.title='営業デスク'}}
function switchDeskView(next){if(next==='namesource'&&!hasOwnerPower())return;if(next==='sizesheet'&&!['owner','floor2','floor3'].includes(currentUser?.role))return;if(next==='web-requests'&&!['owner','sales'].includes(currentUser?.role)&&!currentUser?.manage)return;if(next==='barcode-issue'&&!(currentUser?.role==='owner'||currentUser?.role==='sales'||currentUser?.role==='warehouse'||currentUser?.manage))return;if(typeof isRentalDeskView==='function'&&isRentalDeskView(next)&&!(typeof canOpenRentalDesk==='function'?canOpenRentalDesk():false))return;if(next==='cleaning-fees')next='all';if(next==='sizesheet'){document.body.classList.remove('catalog-stock','catalog-kintai');document.body.classList.add('catalog-info');const sd=$('#stockdesk');if(sd)sd.hidden=true;}syncCatalogChromeForView(next);if(next===view||(next==='draft'&&!canUseDrafts()))return;if(view==='draft')postingPick.clear();const leaving=view==='picking'||view==='legacy-picking'||view==='carry-in'||view==='carry-out';const enteringPicking=(next==='picking'||next==='carry-in'||next==='carry-out')&&!leaving;if(!(window.DeskHistory&&DeskHistory.isRestoring&&DeskHistory.isRestoring())){rememberDeskListFilters();resetListFilters()}view=next;document.querySelectorAll('.nav[data-view]').forEach(n=>n.classList.toggle('active',n.dataset.view===(next==='draft'?'all':next)));document.querySelectorAll('#manageusers,#repair-open').forEach(n=>n.classList.remove('active'));listChrome(enteringPicking);if(view==='work-batches'){openWorkBatches();recordDeskHistory();return}if(leaving&&view!=='picking'&&view!=='legacy-picking'&&view!=='carry-in'&&view!=='carry-out')refresh().catch(()=>{});else render();if(view==='ship'){$('#shipcode').value='';$('#shipresult').textContent='';$('#shipresult').className='';$('#shipcode').focus()}else if(view==='barcode-delivery'){if(typeof initBarcodeDelivery==='function')initBarcodeDelivery();$('#bdelivcode')?.focus()}else if(view==='labels'){if(typeof loadLabelSets==='function')loadLabelSets();$('#labelcards [data-key="customer"]')?.focus()}else if(view==='placement'&&typeof loadPlacements==='function')loadPlacements(true);else if((view==='shipinfo'||view==='shiplist')&&typeof loadShipments==='function')loadShipments(true);else if(view==='nameinfo'&&typeof loadNames==='function')loadNames(true);else if(view==='namesource'&&typeof loadNameSource==='function')loadNameSource();else if(view==='sizesheet'&&typeof loadSizeSheets==='function')loadSizeSheets();else if(view==='web-requests'&&typeof loadWebRequestsDesk==='function')loadWebRequestsDesk();else if(view==='kintai'&&typeof loadKintai==='function')loadKintai().catch(e=>toast(e.message));recordDeskHistory();}
let doneFrom='all';
function openDoneList(){doneFrom=view==='floor'?'floor':'all';resetListFilters();view='done';document.querySelectorAll('.nav').forEach(n=>n.classList.toggle('active',n.dataset.view===doneFrom));listChrome();render();$('#search').focus();recordDeskHistory()}
function closeDoneList(){resetListFilters();view=view==='shipped'?'floor':doneFrom==='floor'?'floor':'all';document.querySelectorAll('.nav').forEach(n=>n.classList.toggle('active',n.dataset.view===view));listChrome();render();recordDeskHistory()}
function openShippedList(){resetListFilters();view='shipped';document.querySelectorAll('.nav').forEach(n=>n.classList.toggle('active',n.dataset.view==='floor'));listChrome();render();$('#search').focus();recordDeskHistory()}
$('#opendone').onclick=openDoneList;
$('#openshipped').onclick=openShippedList;
$('#closedone').onclick=closeDoneList;
$('#shipreview').onclick=()=>{shipReview=!shipReview;if(!shipReview)shipPick.clear();listChrome();render()};
$('#shipcomplete').onclick=async()=>{if(busy)return;const chosen=selected().filter(o=>shipPick.has(o.id));if(!chosen.length){toast('完了にする指示書を選んでください。');return}if(chosen.length>100){toast('一度に完了にできるのは100件までです。');return}if(!confirm(chosen.length+'件を完了にします。出荷方法と作業者の記録はそのまま残ります。'))return;busy=true;try{const r=await api('/api/orders/complete',{ids:chosen.map(o=>({id:o.id,version:o.version}))});for(const o of r.orders){const i=orders.findIndex(x=>x.id===o.id);if(i>=0)orders[i]=o;shipPick.delete(o.id)}render();toast(r.orders.length+'件を完了にしました。')}catch(e){toast(e.message)}finally{busy=false}};
$('#shipmethod').addEventListener('change',syncShipMethod);
$('#shipstep').addEventListener('change',()=>{syncShipStep();$('#shipcode').focus()});
$('#shipform').onsubmit=async e=>{e.preventDefault();const code=String($('#shipcode').value||'').normalize('NFKC').replace(/[\u2010-\u2015\u2212\u30fc\uff0d\uff70]/g,'-').trim();const box=$('#shipresult');const step=$('#shipstep').value;const method=$('#shipmethod').value;const methodNote=$('#shipmethodtext').value.trim();const workerId=Number($('#shipworker').value);box.className='';if(!workerId){box.textContent='作業者を選んでください。';box.classList.add('bad');$('#shipworker').focus();return}if(step==='ship'&&!method){box.textContent='出荷方法を選んでください。';box.classList.add('bad');$('#shipmethod').focus();return}if(step==='ship'&&method==='その他'&&!methodNote){box.textContent='その他の内容を入力してください。';box.classList.add('bad');$('#shipmethodtext').focus();return}if(!code){box.textContent='バーコードを読み取ってください。';box.classList.add('bad');$('#shipcode').focus();return}try{const r=await api('/api/ship',{number:code,workerId,method,methodNote,step});const how=r.step==='ship'?` ／ 出荷方法：${esc(shipHow(r.shipMethod,r.shipMethodNote))}`:'';const when=r.scannedAt?` ／ ${esc(scanWhen(r.scannedAt))}`:'';box.className=r.already?'warn':(r.warning?'caution':'ok');box.innerHTML=`<strong>${esc(r.message)}</strong><span>${esc(r.customer)||'顧客名なし'} / ${esc(r.employee)||'従業員名なし'}</span><span>${esc(r.stepLabel)||'作業'}：${esc(r.worker||r.shipWorker||'記録なし')}${when}${how}</span>${r.warning?`<span class="shipcaution">${esc(r.warning)}</span>`:''}`;await refresh()}catch(err){box.className='bad';box.textContent=err.message}$('#shipcode').value='';$('#shipcode').focus()};
for(const id of ['search','status','sort','from','to','author'])$('#'+id).addEventListener('input',()=>{render();rememberDeskListFilters()});$('#clear').onclick=()=>{for(const id of ['search','status','from','to','author'])$('#'+id).value='';render();rememberDeskListFilters()};$('#dueneed')?.addEventListener('change',()=>rememberDeskListFilters());
$('#thismonth').onclick=()=>{const now=new Date(),start=new Date(now.getFullYear(),now.getMonth(),1),end=new Date(now.getFullYear(),now.getMonth()+1,0),iso=d=>`${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;$('#from').value=iso(start);$('#to').value=iso(end);render()};
$('#dueneed')?.addEventListener('change',()=>render());
let dueOrder=null;
function dueCanEdit(){return hasOwnerPower()||currentUser?.role==='floor'}
function dueCanConfirm(){return hasOwnerPower()||currentUser?.role==='sales'}
function syncDueUnknown(){const locked=$('#duefloor').disabled;const on=$('#dueunknown').checked;$('#dueestimate').disabled=locked||on;if(on&&!locked)$('#dueestimate').value=''}
function dueLineIds(items){const used=new Set();let n=1;return items.map(it=>{let lid=it.lineId;if(!/^L\d+$/.test(lid||'')||used.has(lid)){while(used.has('L'+n))n++;lid='L'+n;n++}used.add(lid);return lid})}
function supplyLabel(it){return [it.name,it.sku,it.size].filter(Boolean).join(' / ')||'商品名なし'}
function supplyDateChanged(before,after){const prev=new Map((before||[]).filter(s=>s.id).map(s=>[s.id,s]));return after.some(s=>{if(!s.id||!prev.has(s.id))return false;const p=prev.get(s.id);return (p.makerShipDate||'')!==(s.makerShipDate||'')||!!p.makerShipUnknown!==!!s.makerShipUnknown||(p.arrivalDate||'')!==(s.arrivalDate||'')||!!p.arrivalUnknown!==!!s.arrivalUnknown})}
function bindSupplyRow(row){row.querySelectorAll('[data-k="makerShipUnknown"],[data-k="arrivalUnknown"]').forEach(el=>{el.onchange=()=>{const date=el.closest('label').previousElementSibling?.querySelector('input');if(!date)return;date.disabled=el.checked||$('#duefloor').disabled;if(el.checked)date.value=''};el.onchange()});const drop=row.querySelector('.supplydrop');if(drop)drop.onclick=()=>row.remove();const pick=row.querySelector('[data-k="line"]');if(pick)pick.onchange=()=>{row.dataset.line=pick.value}}
function supplyFields(s){const supply=['未発注','発注済み','一部入荷','入荷済み'];return `<label>不足数量<input data-k="qty" type="number" min="1" max="99999" step="1" value="${Number(s.qty)||1}"></label><label>手配状況<select data-k="supply">${supply.map(v=>`<option${v===(s.supply||'未発注')?' selected':''}>${v}</option>`).join('')}</select></label><label>発注日<input data-k="orderedDate" type="date" value="${esc(s.orderedDate||'')}"></label><label>メーカー出荷予定日<input data-k="makerShipDate" type="date" value="${s.makerShipUnknown?'':esc(s.makerShipDate||'')}"></label><label class="checklabel"><input data-k="makerShipUnknown" type="checkbox"${s.makerShipUnknown?' checked':''}>メーカー出荷予定は未定</label><label>自社への入荷予定日<input data-k="arrivalDate" type="date" value="${s.arrivalUnknown?'':esc(s.arrivalDate||'')}"></label><label class="checklabel"><input data-k="arrivalUnknown" type="checkbox"${s.arrivalUnknown?' checked':''}>入荷予定は未定</label><label>連絡事項<input data-k="note" maxlength="300" value="${esc(s.note||'')}"></label><button type="button" class="quiet supplydrop">この不足を取り消す</button>`}
function paintShortages(o){const box=$('#duesupplyrows');const rows=Array.isArray(o.shortages)?o.shortages:[];const items=Array.isArray(o.items)?o.items:[];const ids=dueLineIds(items);box.innerHTML=rows.map(s=>{const linked=items.find((it,i)=>ids[i]===s.lineId);const broken=s.link==='missing'||s.link==='changed'||!linked;const title=broken?supplyLabel(s)+'（明細から外れています）':supplyLabel(linked);return `<div class="supplyrow" data-id="${esc(s.id||'')}" data-line="${esc(s.lineId||'')}"><p>${esc(title)}</p>${supplyFields(s)}</div>`}).join('')||'<p class="duehint" id="supplyempty">不足商品はまだありません。</p>';box.querySelectorAll('.supplyrow').forEach(bindSupplyRow);$('#dueaddsupply').hidden=!dueCanEdit()}
function readShortages(){return [...$('#duesupplyrows').querySelectorAll('.supplyrow')].map(row=>{const val=k=>row.querySelector(`[data-k="${k}"]`);const makerUnknown=!!val('makerShipUnknown')?.checked;const arrivalUnknown=!!val('arrivalUnknown')?.checked;const qty=Number(val('qty')?.value);const item={lineId:row.dataset.line,qty,supply:val('supply')?.value||'',orderedDate:val('orderedDate')?.value||'',makerShipDate:makerUnknown?'':(val('makerShipDate')?.value||''),makerShipUnknown:makerUnknown,arrivalDate:arrivalUnknown?'':(val('arrivalDate')?.value||''),arrivalUnknown,note:val('note')?.value||''};if(row.dataset.id)item.id=row.dataset.id;return item})}
function substituteMarkText(o){if(o.shipEstimateUnknown)return '未定';if(o.shipEstimateDate)return o.shipEstimateDate;return '未設定'}
function dueConfirmCompareText(o){const mark=o.markShipDate||'未設定';const sub=substituteMarkText(o);const late=!o.shipEstimateUnknown&&o.shipEstimateDate&&o.markShipDate&&o.shipEstimateDate>o.markShipDate;if(o.shipEstimateUnknown)return '営業指定のマーク出荷日 '+mark+' → 代わり 未定。';if(o.shipEstimateDate)return '営業指定のマーク出荷日 '+mark+' → 代わり '+sub+(late?'（指定超過）':'')+'。';return '営業指定のマーク出荷日 '+mark+'。代わりのマーク出荷日は未設定です。'}
function dueConfirmStateText(o){if(dueConfirmed(o))return '確認済み　'+(o.salesConfirmedBy||'')+'　'+(o.salesConfirmedAt||'').replace('T',' ')+(o.salesConfirmNote?'　'+o.salesConfirmNote:'');const compare=dueConfirmCompareText(o);if(dueNeedsConfirm(o))return compare+'顧客と調整したあと、確認済みにしてください。';return compare+'確認は不要です。在庫不足だけでは、マーク出荷日に間に合う場合は確認不要です。'}
function openDue(o,opts={}){dueOrder=o;$('#dueerror').textContent='';$('#duemessage').textContent='';$('#duenumber').textContent=o.number||'下書き';$('#duecustomer').textContent=o.customer||'';$('#dueemployee').textContent=o.employee||'—';$('#duestatus').textContent=o.status||'';$('#duemark').textContent=o.markShipDate||'未設定';const sub=$('#duesubstitute');if(sub)sub.textContent=substituteMarkText(o);$('#dueprogress').value=o.floorProgress||'通常作業';$('#duerequested').value=o.repairRequestedDate||'';$('#dueready').value=o.repairReadyDate||'';$('#dueunknown').checked=!!o.shipEstimateUnknown;$('#dueestimate').value=o.shipEstimateUnknown?'':(o.shipEstimateDate||'');$('#duenote').value=o.floorNote||'';$('#dueconfirmnote').value='';$('#dueupdated').textContent=o.floorUpdatedAt?('最終更新 '+(o.floorUpdatedAt||'').replace('T',' ')+'　'+(o.floorUpdatedBy||'')):'現場の進捗はまだ登録されていません。代わりのマーク出荷日が空でも、未定にはなりません。';const confirmOnly=!!opts.confirmOnly||!dueCanEdit();const edit=dueCanEdit()&&!confirmOnly;const title=$('#duetitle');if(title)title.textContent=confirmOnly?'納期を確認':'進捗・納期';$('#duefloor').hidden=confirmOnly;$('#duefloor').disabled=!edit;$('#duesave').hidden=!edit;paintShortages(o);paintShortageCompare(o,confirmOnly);const confirm=dueCanConfirm();$('#dueconfirmbox').hidden=!confirm;const need=dueNeedsConfirm(o);$('#dueconfirmbtn').hidden=!confirm||!need;$('#dueconfirmstate').textContent=dueConfirmStateText(o);syncDueUnknown();if(!$('#duedesk').open)$('#duedesk').showModal()}
function repairDelayDefaultProgress(o){const cur=o.floorProgress||'';if(cur==='修理待ち'||cur==='修理中'||cur==='修理完了')return cur;return '修理中'}
function delayKindOf(o){const repair=o.floorProgress&&o.floorProgress!=='通常作業';const shortage=Array.isArray(o.shortages)&&o.shortages.length;if(repair&&shortage)return 'both';if(shortage)return 'shortage';return 'repair'}
function selectedDelayKind(){return document.querySelector('input[name="delaykind"]:checked')?.value||'repair'}
function syncDelayKind(){const kind=selectedDelayKind();const repair=kind==='repair'||kind==='both';const shortage=kind==='shortage'||kind==='both';const r=$('#delayrepair');const s=$('#delayshortage');if(r)r.hidden=!repair;if(s)s.hidden=!shortage}
function syncDelayUnknown(){const on=$('#delayunknown')?.checked;const est=$('#delayestimate');if(!est)return;est.disabled=!!on;if(on)est.value=''}
function shortageQtyMap(o){const map=new Map();for(const s of (Array.isArray(o.shortages)?o.shortages:[])){if(s&&s.lineId)map.set(s.lineId,s)}return map}
function paintDelayShortages(o){const box=$('#delayshortagerows');if(!box)return;const items=Array.isArray(o.items)?o.items:[];const ids=dueLineIds(items);const by=shortageQtyMap(o);const named=items.map((it,i)=>({it,line:ids[i]})).filter(x=>String(x.it.name||'').trim());if(!named.length){box.innerHTML='<p class="duehint">商品名のある明細がありません。</p>';return}box.innerHTML=named.map(({it,line})=>{const prev=by.get(line);const ship=Math.max(0,Number(it.quantity)||0);let qty=prev?Number(prev.qty)||0:0;if(qty>ship)qty=ship;const on=qty>0?' shortageon':'';return `<div class="shortageqtyrow${on}" data-line="${esc(line)}" data-ship="${ship}"${prev?.id?` data-id="${esc(prev.id)}"`:''}><p>${esc(supplyLabel(it))}</p><label>出荷枚数<span class="shipqty">${ship||'—'}</span></label><label>不足枚数<input data-k="qty" type="number" min="0" max="${ship}" step="1" value="${qty}"></label></div>`}).join('');box.querySelectorAll('input[data-k="qty"]').forEach(el=>el.oninput=()=>{const row=el.closest('.shortageqtyrow');if(!row)return;const cap=Number(row.dataset.ship);if(Number.isFinite(cap)&&el.value!==''&&Number(el.value)>cap)el.value=String(cap);row.classList.toggle('shortageon',Number(el.value)>0)})}
function readDelayShortages(){return [...$('#delayshortagerows').querySelectorAll('.shortageqtyrow')].map(row=>{const qty=Number(row.querySelector('[data-k="qty"]')?.value);if(!Number.isInteger(qty)||qty<1)return null;const item={lineId:row.dataset.line,qty};if(row.dataset.id)item.id=row.dataset.id;return item}).filter(Boolean)}
function paintShortageCompare(o,force){const box=$('#dueshortagecompare');const rows=$('#dueshortagecomparerows');if(!box||!rows)return;const items=Array.isArray(o.items)?o.items:[];const ids=dueLineIds(items);const by=shortageQtyMap(o);const named=items.map((it,i)=>({it,line:ids[i]})).filter(x=>String(x.it.name||'').trim());const has=by.size>0;box.hidden=!(force||has);if(!named.length){rows.innerHTML='<p class="duehint">商品明細がありません。</p>';return}rows.innerHTML=named.map(({it,line})=>{const prev=by.get(line);const ship=Number(it.quantity)||0;const qty=prev?Number(prev.qty)||0:0;const on=qty>0?' shortageon':'';return `<div class="shortageqtyrow${on}"><p>${esc(supplyLabel(it))}</p><label>出荷枚数<span class="shipqty">${ship||'—'}</span></label><label>不足枚数<span class="shipqty">${qty||'なし'}</span></label></div>`}).join('')}
function openDelay(o){if(!dueCanEdit()){openDue(o);return}dueOrder=o;$('#delayerror').textContent='';$('#delaymessage').textContent='';$('#delaynumber').textContent=o.number||'下書き';$('#delaycustomer').textContent=o.customer||'';$('#delayemployee').textContent=o.employee||'—';$('#delaystatus').textContent=o.status||'';$('#delaymark').textContent=o.markShipDate||'未設定';const kind=delayKindOf(o);document.querySelectorAll('input[name="delaykind"]').forEach(el=>{el.checked=el.value===kind});$('#delayprogress').value=repairDelayDefaultProgress(o);$('#delayunknown').checked=!!o.shipEstimateUnknown;$('#delayestimate').value=o.shipEstimateUnknown?'':(o.shipEstimateDate||'');$('#delaynote').value=o.floorNote||'';$('#delayupdated').textContent=o.floorUpdatedAt?('最終更新 '+(o.floorUpdatedAt||'').replace('T',' ')+'　'+(o.floorUpdatedBy||'')):(o.markShipDate&&o.markShipDate<today()?'マーク出荷日を過ぎています。代わりの日や不足枚数を登録してください。':'代わりのマーク出荷日が空でも、未定にはなりません。');paintDelayShortages(o);syncDelayKind();syncDelayUnknown();$('#delaysave').hidden=false;if($('#duedesk').open)$('#duedesk').close();if(!$('#delaydesk').open)$('#delaydesk').showModal()}
function replaceDue(saved){const i=orders.findIndex(x=>x.id===saved.id);if(i>=0)orders[i]=saved;else orders.unshift(saved);dueOrder=saved;render()}
$('#dueunknown').onchange=syncDueUnknown;
$('#dueclose').onclick=()=>$('#duedesk').close();
$('#duedesk').addEventListener('cancel',e=>{e.preventDefault();$('#duedesk').close()});
document.querySelectorAll('input[name="delaykind"]').forEach(el=>el.onchange=syncDelayKind);
$('#delayunknown').onchange=syncDelayUnknown;
$('#delayclose').onclick=()=>$('#delaydesk').close();
$('#delaydesk').addEventListener('cancel',e=>{e.preventDefault();$('#delaydesk').close()});
$('#dueaddsupply').onclick=()=>{if(!dueCanEdit()||!dueOrder)return;$('#dueerror').textContent='';const items=Array.isArray(dueOrder.items)?dueOrder.items:[];const ids=dueLineIds(items);const used=new Set([...$('#duesupplyrows').querySelectorAll('.supplyrow')].map(r=>r.dataset.line));const choices=items.map((it,i)=>({line:ids[i],label:supplyLabel(it)})).filter((c,i)=>String(items[i].name||'').trim()&&!used.has(c.line));if(!choices.length){$('#dueerror').textContent=items.some(it=>String(it.name||'').trim())?'同じ商品の不足は1件にまとめてください。':'商品名のある明細がありません。';return}const empty=$('#supplyempty');if(empty)empty.remove();const row=document.createElement('div');row.className='supplyrow';row.dataset.line=choices[0].line;row.innerHTML=`<label>対象商品<select data-k="line">${choices.map(c=>`<option value="${esc(c.line)}">${esc(c.label)}</option>`).join('')}</select></label>${supplyFields({})}`;$('#duesupplyrows').append(row);bindSupplyRow(row)};
$('#dueform').onsubmit=async e=>{e.preventDefault();if(busy||!dueOrder||!dueCanEdit())return;busy=true;$('#dueerror').textContent='';$('#duemessage').textContent='';$('#duesave').disabled=true;const shortages=readShortages();const review=supplyDateChanged(dueOrder.shortages,shortages);try{const saved=await api('/api/orders/floor-progress',{id:dueOrder.id,version:dueOrder.version,floorProgress:$('#dueprogress').value,repairRequestedDate:$('#duerequested').value,repairReadyDate:$('#dueready').value,shipEstimateDate:$('#dueunknown').checked?'':$('#dueestimate').value,shipEstimateUnknown:$('#dueunknown').checked,floorNote:$('#duenote').value,shortages});replaceDue(saved);if(review){openDue(saved);$('#duemessage').textContent='メーカー出荷予定日または入荷予定日が変わりました。代わりのマーク出荷日を見直してください。自動では変わりません。';toast('現場の進捗を保存しました。代わりのマーク出荷日を確認してください。')}else{$('#duedesk').close();toast('現場の進捗を保存しました。')}}catch(err){$('#dueerror').textContent=err.message}finally{busy=false;$('#duesave').disabled=false}};
$('#delayform').onsubmit=async e=>{e.preventDefault();if(busy||!dueOrder||!dueCanEdit())return;const kind=selectedDelayKind();const wantRepair=kind==='repair'||kind==='both';const wantShortage=kind==='shortage'||kind==='both';if(wantShortage){const over=[...$('#delayshortagerows').querySelectorAll('.shortageqtyrow')].find(row=>{const el=row.querySelector('[data-k="qty"]');const v=el?.value;if(v===''||v==null)return false;const n=Number(v);const cap=Number(row.dataset.ship);return Number.isInteger(n)&&n>=0&&Number.isFinite(cap)&&n>cap});if(over){$('#delayerror').textContent='不足枚数は出荷枚数を超えられません。';return}const bad=[...$('#delayshortagerows').querySelectorAll('[data-k="qty"]')].find(el=>{const v=el.value;if(v===''||v==null)return true;const n=Number(v);return !Number.isInteger(n)||n<0});if(bad){$('#delayerror').textContent='不足枚数は0以上の整数で入力してください。';return}}busy=true;$('#delayerror').textContent='';$('#delaymessage').textContent='';$('#delaysave').disabled=true;try{const body={id:dueOrder.id,version:dueOrder.version};if(wantRepair){body.floorProgress=$('#delayprogress').value;body.repairRequestedDate=dueOrder.repairRequestedDate||'';body.repairReadyDate=dueOrder.repairReadyDate||'';body.shipEstimateDate=$('#delayunknown').checked?'':$('#delayestimate').value;body.shipEstimateUnknown=$('#delayunknown').checked;body.floorNote=$('#delaynote').value}else{body.floorProgress=dueOrder.floorProgress||'通常作業';body.repairRequestedDate=dueOrder.repairRequestedDate||'';body.repairReadyDate=dueOrder.repairReadyDate||'';body.shipEstimateDate=dueOrder.shipEstimateUnknown?'':(dueOrder.shipEstimateDate||'');body.shipEstimateUnknown=!!dueOrder.shipEstimateUnknown;body.floorNote=dueOrder.floorNote||''}if(wantShortage)body.shortages=readDelayShortages();const saved=await api('/api/orders/floor-progress',body);replaceDue(saved);$('#delaydesk').close();toast(kind==='shortage'?'在庫不足を保存しました。':kind==='both'?'修理と在庫不足の遅延を保存しました。':'修理遅延を保存しました。')}catch(err){$('#delayerror').textContent=err.message}finally{busy=false;$('#delaysave').disabled=false}};
$('#dueconfirmbtn').onclick=async()=>{if(busy||!dueOrder||!dueCanConfirm())return;busy=true;$('#dueerror').textContent='';$('#duemessage').textContent='';$('#dueconfirmbtn').disabled=true;try{const saved=await api('/api/orders/due-confirm',{id:dueOrder.id,version:dueOrder.version,salesConfirmNote:$('#dueconfirmnote').value});replaceDue(saved);$('#duedesk').close();toast('納期を確認済みにしました。')}catch(err){$('#dueerror').textContent=err.message}finally{busy=false;$('#dueconfirmbtn').disabled=false}};
window.addEventListener('beforeunload',e=>{if(dirty){e.preventDefault();e.returnValue=''}});
const debugMethods=['車両便','送り','オリコン','担当者へ','その他'];
function debugStamp(v){return v?String(v).slice(0,16):''}
function debugPersonOptions(list,selected){return '<option value="">記録なし</option>'+list.map(w=>`<option value="${w.id}"${String(selected||'')===String(w.id)?' selected':''}>${esc(w.name)}</option>`).join('')}
function debugNote(tr){const note=tr.querySelector('[data-k="shipMethodNote"]');if(note)note.hidden=tr.querySelector('[data-k="shipMethod"]').value!=='その他'}
function debugRead(tr){const val=k=>tr.querySelector(`[data-k="${k}"]`).value;const num=k=>{const v=val(k);return v?Number(v):null};const at=k=>{const v=val(k);return v?v+':00':''};return {id:Number(tr.dataset.id),version:Number(tr.dataset.version),status:val('status'),printed:tr.querySelector('[data-k="printed"]').checked,shipMethod:val('shipMethod'),shipMethodNote:val('shipMethod')==='その他'?val('shipMethodNote').trim():'',shipWorkerId:num('shipWorkerId'),shippedAt:at('shippedAt'),barcodeScanById:num('barcodeScanById'),barcodeScanAt:at('barcodeScanAt')}}
function paintDebugDesk(workers){let box=$('#debugdeskdialog');if(!box){box=document.createElement('dialog');box.id='debugdeskdialog';document.body.append(box)}const list=[...orders].sort((a,b)=>b.id-a.id);const statusKeep=states.map(s=>'<option>'+s+'</option>').join('');const methodKeep=debugMethods.map(m=>'<option>'+m+'</option>').join('');const workerKeep=workers.map(w=>'<option value="'+w.id+'">'+esc(w.name)+'</option>').join('');const rows=list.map(o=>'<tr data-id="'+o.id+'" data-version="'+o.version+'"><td><input type="checkbox" class="debugpick" aria-label="選ぶ"></td><td>'+(esc(o.number)||'—')+'</td><td>'+esc(o.customer)+'<small>'+(esc(o.employee)||'')+'</small></td><td><select data-k="status">'+states.map(s=>'<option'+(s===o.status?' selected':'')+'>'+s+'</option>').join('')+'</select></td><td><input data-k="printed" type="checkbox" '+(o.printedAt?'checked':'')+' aria-label="印刷済"></td><td><select data-k="barcodeScanById">'+debugPersonOptions(workers,o.barcodeScanById)+'</select></td><td><input data-k="barcodeScanAt" type="datetime-local" value="'+esc(debugStamp(o.barcodeScanAt))+'"></td><td><select data-k="shipWorkerId">'+debugPersonOptions(workers,o.shipWorkerId)+'</select></td><td><select data-k="shipMethod"><option value="">記録なし</option>'+debugMethods.map(m=>'<option'+(m===(o.shipMethod||'')?' selected':'')+'>'+m+'</option>').join('')+'</select></td><td><input data-k="shipMethodNote" value="'+esc(o.shipMethodNote||'')+'" maxlength="40"'+(o.shipMethod==='その他'?'':' hidden')+'></td><td><input data-k="shippedAt" type="datetime-local" value="'+esc(debugStamp(o.shippedAt))+'"></td></tr>').join('')||'<tr><td colspan="11">指示書はありません。</td></tr>';box.innerHTML='<div class="dialoghead"><div><h2>指示書の状態・記録を修正</h2><p>主管理者専用。状況、印刷、出荷仕分けの記録をまとめて変更します。</p></div><button type="button" class="quiet" id="debugclose">閉じる ×</button></div><div class="dialogbody"><div class="debugtools"><label>絞り込み<input id="debugq" placeholder="指示番号・顧客・従業員"></label><label>状況<select id="debugbulkstatus"><option value="">変更しない</option>'+statusKeep+'</select></label><label>印刷<select id="debugbulkprint"><option value="">変更しない</option><option value="1">印刷済</option><option value="0">未印刷</option></select></label><label>出荷方法<select id="debugbulkmethod"><option value="">変更しない</option><option value="-">記録なし</option>'+methodKeep+'</select></label><label>作業者<select id="debugbulkworker"><option value="">変更しない</option><option value="-">記録なし</option>'+workerKeep+'</select></label><button type="button" id="debugapply">選択行に反映</button><button type="button" class="primary" id="debugsave">変更を保存</button></div><p id="debugerror" role="alert"></p><div class="tablewrap"><table><thead><tr><th><input type="checkbox" id="debugall" aria-label="すべて選ぶ"></th><th>指示番号</th><th>顧客 / 従業員</th><th>状況</th><th>印刷</th><th>バーコード</th><th>発行日時</th><th>発送者</th><th>出荷方法</th><th>その他</th><th>発送日時</th></tr></thead><tbody id="debugrows">'+rows+'</tbody></table></div></div>';list.forEach(o=>{const tr=box.querySelector('tr[data-id="'+o.id+'"]');if(tr)tr.dataset.origin=JSON.stringify(debugRead(tr))});box.querySelectorAll('#debugrows tr[data-id]').forEach(debugNote);box.querySelectorAll('[data-k="shipMethod"]').forEach(el=>el.addEventListener('change',()=>debugNote(el.closest('tr'))));const filter=()=>{const q=$('#debugq').value.trim().toLowerCase();box.querySelectorAll('#debugrows tr[data-id]').forEach(tr=>{tr.hidden=q&&!tr.innerText.toLowerCase().includes(q)})};$('#debugq').oninput=filter;$('#debugall').onchange=e=>{box.querySelectorAll('#debugrows tr[data-id]:not([hidden]) .debugpick').forEach(el=>{el.checked=e.target.checked})};$('#debugapply').onclick=()=>{const status=$('#debugbulkstatus').value,printed=$('#debugbulkprint').value,method=$('#debugbulkmethod').value,worker=$('#debugbulkworker').value;box.querySelectorAll('#debugrows tr[data-id]').forEach(tr=>{if(tr.hidden||!tr.querySelector('.debugpick').checked)return;if(status)tr.querySelector('[data-k="status"]').value=status;if(printed)tr.querySelector('[data-k="printed"]').checked=printed==='1';if(method)tr.querySelector('[data-k="shipMethod"]').value=method==='-'?'':method;if(worker)tr.querySelector('[data-k="shipWorkerId"]').value=worker==='-'?'':worker;debugNote(tr)})};$('#debugsave').onclick=async()=>{const changed=[];for(const tr of box.querySelectorAll('#debugrows tr[data-id]')){const now=debugRead(tr);if(JSON.stringify(now)!==tr.dataset.origin)changed.push(now)}$('#debugerror').textContent='';if(!changed.length){$('#debugerror').textContent='変更はありません。';return}if(changed.length>40){$('#debugerror').textContent='一度に保存できるのは40件までです。絞って分けてください。';return}if(!confirm(changed.length+'件の状態・記録の変更を保存しますか？'))return;$('#debugsave').disabled=true;try{const r=await api('/api/orders/debug',{items:changed});for(const o of r.orders){const i=orders.findIndex(x=>x.id===o.id);if(i>=0)orders[i]=o}paintDebugDesk(workers);render();toast(r.orders.length+'件を保存しました。')}catch(e){$('#debugerror').textContent=e.message;$('#debugsave').disabled=false}};$('#debugclose').onclick=()=>box.close();if(!box.open)box.showModal()}
async function openDebugDesk(){if(!isPrimaryOwner())return;try{paintDebugDesk(await api('/api/ship-workers'))}catch(e){toast(e.message)}}


if(document.modelContext?.registerTool){try{Promise.resolve(document.modelContext.registerTool({name:'list_visible_instructions',title:'表示中の指示書を確認',description:'現在の一覧の検索条件に一致する指示書を読み取ります。変更はしません。',inputSchema:{type:'object',properties:{},additionalProperties:false},annotations:{readOnlyHint:true,untrustedContentHint:true},execute:async(input)=>{if(!input||Object.keys(input).length)throw Error('入力項目はありません。');return selected().map(({number,customer,status,markShipDate,delivery})=>({number,customer,status,markShipDate,delivery}))}})).catch(()=>{})}catch{}}


// Box tickets use shared layout (box_ticket.js). Progress forms and manual reprint share the same print path; neither writes order data here.
function boxTicketOrder(kind){
 const o={...dueOrder};
 if(kind==='delay'){
  const selected=selectedDelayKind();
  if(selected==='shortage'||selected==='both'){
   const ids=dueLineIds(o.items||[]);
   o.shortages=readDelayShortages().map(s=>({...((o.items||[])[ids.indexOf(s.lineId)]||{}),...s}));
  }
 }else{
  const ids=dueLineIds(o.items||[]);
  o.shortages=readShortages().map(s=>({...((o.items||[])[ids.indexOf(s.lineId)]||{}),...s}));
 }
 return o;
}
function deskBoxTicketPages(o){
 return boxTicketPages(o,esc,supplyLabel);
}
const boxTicketCss=typeof BOX_TICKET_CSS==='string'?BOX_TICKET_CSS:'';
function openBoxTicket(kind){
 if(!dueOrder)return;
 openBoxTicketPreview(deskBoxTicketPages(boxTicketOrder(kind)),'入力中の内容を表示しています。');
}
function openBoxTicketPreview(tickets,notice){
 let dialog=document.querySelector('#boxticketpreview');
 if(!dialog){dialog=document.createElement('dialog');dialog.id='boxticketpreview';dialog.style.cssText='width:min(1100px,95vw);padding:18px;border:0;border-radius:12px';document.body.append(dialog)}
 const n=Array.isArray(tickets)?tickets.length:0;
 const perPage=typeof BOX_TICKET_PER_PAGE==='number'?BOX_TICKET_PER_PAGE:6;
 const pages=typeof boxTicketPageCount==='function'?boxTicketPageCount(n):Math.ceil(n/perPage)||0;
 dialog.innerHTML='<h2>ボックス貼付用 管理票</h2><p><span id="boxticketnotice"></span></p><p id="boxticketcounts"></p><p>A4横・余白なし（上下左右0mm）・倍率100％で印刷し、枠に沿って切り取ってください。Chrome／Edgeでは印刷画面の「その他の設定」→「ヘッダーとフッター」をオフにしてください（アプリから強制解除はできません）。プリンターの印刷不可領域がある場合は実機で余白を調整してください。</p><div style="display:flex;gap:12px;margin-bottom:12px"><button type="button" class="primary" id="boxticketprint">印刷</button><button type="button" id="boxticketclose">閉じる</button></div><iframe title="管理票の印刷プレビュー" style="width:100%;height:55vh;border:1px solid #ccc"></iframe>';
 dialog.querySelector('#boxticketnotice').textContent=notice||'';
 dialog.querySelector('#boxticketcounts').textContent=`管理票 ${n}枚 ／ 用紙 ${pages}ページ（1ページ${perPage}枠）。`;
 const frame=dialog.querySelector('iframe');
 frame.srcdoc=boxTicketPreviewHtml(tickets,boxTicketCss);
 dialog.querySelector('#boxticketprint').disabled=true;frame.onload=()=>{dialog.querySelector('#boxticketprint').disabled=false};
 dialog.querySelector('#boxticketprint').onclick=()=>{frame.contentWindow.focus();frame.contentWindow.print()};
 dialog.querySelector('#boxticketclose').onclick=()=>dialog.close();dialog.showModal();
}
window.openBoxTicketPreview=openBoxTicketPreview;
window.deskBoxTicketPages=deskBoxTicketPages;
for(const [kind,id] of [['delay','delaysave'],['due','duesave']]){
 const anchor=document.getElementById(id);if(!anchor)continue;
 const button=document.createElement('button');button.type='button';button.textContent='ボックス管理票を印刷';button.onclick=()=>openBoxTicket(kind);anchor.insertAdjacentElement('afterend',button);
}


function boxWaitingKind(o){
 if(!o||['下書き','発送済','完了'].includes(o.status))return '';
 const repair=['修理待ち','修理中'].includes(o.floorProgress);
 const shortage=(o.shortages||[]).some(s=>Number(s.qty)>0&&s.supply!=='入荷済み');
 return [repair?o.floorProgress:'',shortage?'在庫待ち':''].filter(Boolean).join('・');
}
function boxWaitingOrders(){
 return orders.filter(o=>boxWaitingKind(o)).sort((a,b)=>(a.markShipDate||'9999').localeCompare(b.markShipDate||'9999')||(a.createdAt||'').localeCompare(b.createdAt||'')||a.id-b.id);
}
async function openBoxWaitingList(){
 const trigger=document.getElementById('boxwaitingopen');if(trigger)trigger.disabled=true;
 try{await refresh()}catch(e){toast(e.message);return}finally{if(trigger)trigger.disabled=false}
 let dialog=document.getElementById('boxwaitinglist');
 if(!dialog){dialog=document.createElement('dialog');dialog.id='boxwaitinglist';dialog.style.cssText='width:min(1200px,96vw);max-height:90vh;padding:18px;border:0;border-radius:12px';document.body.append(dialog)}
 const list=boxWaitingOrders();
 dialog.innerHTML=`<div style="display:flex;align-items:center;justify-content:space-between;gap:12px"><h2>修理・在庫待ち一覧</h2><button type="button" id="boxwaitingclose">閉じる</button></div><p>保存済みの指示書から、修理待ち・修理中・在庫待ちを表示しています。印刷したいものを選んでください。</p><div style="display:flex;gap:12px;align-items:center;flex-wrap:wrap;margin-bottom:12px"><button type="button" id="boxwaitingall">全選択</button><button type="button" id="boxwaitingnone">選択解除</button><span id="boxwaitingcount" aria-live="polite"></span><button type="button" class="primary" id="boxwaitingprint" disabled>選択した管理票を印刷</button></div><div style="overflow:auto;max-height:60vh"><table style="width:100%"><thead><tr><th>選択</th><th>顧客名 / 従業員名</th><th>指示書番号</th><th>待ち状況</th><th>不足商品・数量</th><th>マーク出荷日</th><th>出荷見込日</th></tr></thead><tbody>${list.map(o=>`<tr><td><input type="checkbox" class="boxwaitingpick" data-id="${o.id}" aria-label="${esc(o.number+'を選択')}" style="width:18px;height:18px;margin:0;padding:0"></td><td><b>${esc(o.customer)}</b><br>${esc(o.employee||'—')}</td><td>${esc(o.number)}</td><td>${esc(boxWaitingKind(o))}</td><td>${(o.shortages||[]).filter(s=>Number(s.qty)>0&&s.supply!=='入荷済み').map(s=>`${esc(supplyLabel(s))}：不足 ${esc(s.qty)}枚`).join('<br>')||'不足なし'}</td><td>${esc(o.markShipDate||'未設定')}</td><td>${esc(o.shipEstimateUnknown?'未定':o.shipEstimateDate||'未設定')}</td></tr>`).join('')||'<tr><td colspan="7">修理・在庫待ちの指示書はありません。</td></tr>'}</tbody></table></div>`;
 const checks=[...dialog.querySelectorAll('.boxwaitingpick')];
 const chosen=()=>list.filter(o=>checks.some(c=>c.checked&&Number(c.dataset.id)===o.id));
 const update=()=>{const selected=chosen(),n=selected.flatMap(deskBoxTicketPages).length,perPage=typeof BOX_TICKET_PER_PAGE==='number'?BOX_TICKET_PER_PAGE:6,pages=typeof boxTicketPageCount==='function'?boxTicketPageCount(n):Math.ceil(n/perPage)||0;dialog.querySelector('#boxwaitingcount').textContent=`${list.length}件中 ${selected.length}件選択 ／ 管理票 ${n}枚（A4 ${pages}ページ・1ページ${perPage}枠）`;dialog.querySelector('#boxwaitingprint').disabled=!selected.length};
 checks.forEach(c=>c.onchange=update);
 dialog.querySelector('#boxwaitingall').onclick=()=>{checks.forEach(c=>c.checked=true);update()};
 dialog.querySelector('#boxwaitingnone').onclick=()=>{checks.forEach(c=>c.checked=false);update()};
 dialog.querySelector('#boxwaitingclose').onclick=()=>dialog.close();
 dialog.querySelector('#boxwaitingprint').onclick=()=>{const selected=chosen();if(selected.length)openBoxTicketPreview(selected.flatMap(deskBoxTicketPages),`${selected.length}件の保存済み内容を表示しています。`)};
 update();dialog.showModal();
}
const boxWaitingOpen=document.createElement('button');boxWaitingOpen.type='button';boxWaitingOpen.id='boxwaitingopen';boxWaitingOpen.textContent='修理・在庫待ち一覧';boxWaitingOpen.hidden=true;boxWaitingOpen.onclick=openBoxWaitingList;
document.getElementById('openshipped')?.insertAdjacentElement('beforebegin',boxWaitingOpen);

// Customer suggestions come from local_terms (/local-terms.js), not from the page.
(()=>{if(typeof document==='undefined')return;const dl=document.getElementById('customers'),t=window.LOCAL_TERMS||{};if(!dl||dl.options.length)return;Object.keys(t).filter(k=>/^desk\.customers\.\d+$/.test(k)).sort().forEach(k=>{const o=document.createElement('option');o.value=t[k];dl.appendChild(o)})})();
