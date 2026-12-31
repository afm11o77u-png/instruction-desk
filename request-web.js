/* Department settings and requests persist on the server. */
(()=>{'use strict';
const $=s=>document.querySelector(s), key='empire-request-preview-v1';
let data={customers:[],products:[],handles:[],profiles:[],staff:[]},products=[],mode='order',draft=null,changed=false,editing=null,photo='',busy=false,pendingEditors=new Set(),shownDepartment='',shownContract='',editingInheritanceMode=null;
let cart=[],requests=[];try{localStorage.removeItem(key)}catch{}
async function loadRequests(){try{requests=(await api(null,'/api/web-request/requests')).requests||[]}catch(e){notify('依頼を読み込めませんでした。'+e.message)}renderRecords()}
const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function art(p){return `<svg viewBox="0 0 180 150" aria-label="${esc(p.name)}のイメージ" role="img"><path fill="${p.fill}" stroke="#8c9c90" stroke-width="1.5" d="${p.pants?'M48 15H132L140 138H104L90 62L77 138H40Z':p.apron?'M64 28L72 10H108L116 28L132 136H48Z':'M60 17L78 12L90 25L102 12L120 17L156 55L133 75L122 61V138H58V61L47 75L24 55Z'}"/>${!p.pants?'<path d="M90 30V130M66 66H80V83H66" fill="none" stroke="#ffffff80"/>':''}</svg>`}
const orderQuantity=k=>['CL','クリーニングのみ'].includes(k?.service_type);const feeEligible=k=>['リース','CL','クリーニングのみ'].includes(k?.service_type);const formatCleaningFee=v=>v==null||v===''?'未設定':Number(v).toLocaleString('ja-JP')+'円';
/* ②で決めた表示順（顧客ごと・商品単位）。順番のない制服は後ろに今の並びのまま。 */
function productOrderSort(list){const o=(data.productOrder||{})[String(cid())]||[];if(!o.length)return list;const pos=new Map(o.map((id,i)=>[id,i]));return list.map((p,i)=>[p,i]).sort((x,y)=>(pos.get(x[0].product_id)??1e9)-(pos.get(y[0].product_id)??1e9)||x[1]-y[1]).map(x=>x[0])}
const isSizeExchange=()=>$('#request-type')?.value==='サイズ交換';
function renderProducts(){const term=$('#search').value.trim().toLowerCase();const ex=isSizeExchange();const found=products.filter(p=>(p.name+p.code+(p.stock_name||'')).toLowerCase().includes(term));$('#products').innerHTML=found.map(p=>`<article class="product"> <div class="art">${p.photo?`<img src="${esc(p.photo)}" alt="${esc(p.name)}">`:art(p)}</div><small>${esc(p.code)} · ${esc(p.color)}</small><h3>${esc(p.name)}</h3><p>${esc(p.description||'')}</p><div class="stock">${esc(p.embroidery||'加工なし')} / ${p.contract_qty?'契約 '+p.contract_qty+'枚':'依頼枚数を入力してください'}（数量は変更できます）</div><div class="inputs">${ex?`<label class="old-size-field">旧サイズ<select data-old-size="${p.id}"><option value="">未選択</option>${p.sizes.map(s=>`<option>${esc(s)}</option>`).join('')}</select></label>`:''}<label>${ex?'希望サイズ':'サイズ'}<select data-size="${p.id}">${p.sizes.map(s=>`<option>${esc(s)}</option>`).join('')}</select></label><label>数量<input data-qty="${p.id}" type="number" value="${p.default_qty??''}" min="1" max="99"></label></div><button data-add="${p.id}">＋ 依頼に追加</button></article>`).join('')||'<p>該当する制服がありません。</p>'}
function renderCart(){$('#cart-count').textContent=cart.reduce((a,x)=>a+x.qty,0)+'点';$('#cart-items').innerHTML=cart.length?cart.map((x,i)=>window.WebRequestExtras?window.WebRequestExtras.cartLineHtml(x,i):`<div class="cart-line"><button data-remove="${i}" aria-label="${esc(x.name)}を削除">削除</button><strong>${esc(x.name)}</strong><br>${esc(x.color||'')} / ${esc(x.size||'')} / ${x.qty}点</div>`).join(''):'<p class="small">制服を追加すると、こちらに表示されます。</p>';if(typeof syncDesiredDelivery==='function')syncDesiredDelivery()}
function itemLine(x,staff){return window.WebRequestExtras?window.WebRequestExtras.itemLineHtml(x,{staff}):`${esc(x.name)} · ${esc(x.color||'')} / ${esc(x.size||'')} / ${x.qty}点${x.default_qty?`（契約 ${x.default_qty}枚）`:''} ${esc(x.embroidery||'')}`}
function notify(s){$('#notice').textContent=s;$('#notice').style.display='block';setTimeout(()=>$('#notice').style.display='none',3500)}
// 差し戻し理由は状態が「差し戻し」の間だけ表示（受付済みに戻しても記録は残る）
function returnReasonHtml(r){return r.status==='差し戻し'&&r.returnReason?`<p class="return-reason">差し戻し理由：${esc(r.returnReason)}</p>`:''}
function renderRecords(){renderHistory()}
// 依頼履歴：店舗切替・状態絞り込み・1件1行の表（行を押すと明細）。社内受付の確認（records(true)）は従来どおり。
let historyStore=null,historyStatus='',historyOpen=new Set();
const HISTORY_STATUSES=['受付待ち','受付済み','差し戻し','取消済み'];
function historyProgress(r){
  const sheets=(r.sheets||[]).filter(s=>s.orderStatus&&s.orderStatus!=='削除済み');
  if(!sheets.length)return null;
  const statuses=sheets.map(s=>s.orderStatus);
  const shipDates=sheets.map(s=>String(s.shippedAt||'').slice(0,10)).filter(Boolean).sort();
  const estDates=sheets.map(s=>String(s.markShipDate||'').slice(0,10)).filter(Boolean).sort();
  if(statuses.every(s=>s==='完了'))return {label:'完了',cls:'done',detail:shipDates.length?`発送日 ${shipDates[shipDates.length-1]}`:''};
  if(statuses.some(s=>s==='発送済'||s==='完了'))return {label:'発送済',cls:'shipped',detail:shipDates.length?`発送日 ${shipDates[shipDates.length-1]}`:''};
  if(statuses.some(s=>s==='作業中'||s==='未着手'))return {label:'手配中',cls:'work',detail:estDates.length?`出荷予定目安 ${estDates[0]}`:''};
  return {label:'確認中',cls:'work',detail:''};
}
async function cancelHistoryRequest(id){
  if(busy)return;
  if(!confirm('この依頼を取り消しますか？（取り消すと元に戻せません）'))return;
  busy=true;
  try{
    await api({action:'cancel',id},'/api/web-request/requests');
    await loadRequests();
    notify('依頼を取り消しました。');
  }catch(e){notify(e.message||'取り消せませんでした。')}
  finally{busy=false}
}
function reapplyHistoryRequest(id){
  const r=requests.find(x=>x.id===id);
  if(!r)return;
  if(data.previewCanRequest===false)return notify('この利用者は閲覧のみです。');
  tab('order');
  if(r.customerId&&historyCid()!==r.customerId&&typeof chooseCustomer==='function')chooseCustomer(r.customerId);
  const scope=$('#scope-select');
  if(scope&&r.nodeId&&[...scope.options].some(o=>o.value===r.nodeId)){scope.value=r.nodeId;scope.dispatchEvent(new Event('change'))}
  const depSel=$('#department');
  if(depSel){
    const hit=[...depSel.options].find(o=>(r.departmentId&&o.value===r.departmentId)||(r.department&&o.textContent.trim()===r.department.trim()));
    if(hit){depSel.value=hit.value;depSel.dispatchEvent(new Event('change'))}
  }
  const conSel=$('#contract');
  if(conSel&&r.contract){
    const hit=[...conSel.options].find(o=>o.textContent.trim()===r.contract.trim());
    if(hit){conSel.value=hit.value;conSel.dispatchEvent(new Event('change'))}
  }
  const typeSel=$('#request-type');
  if(typeSel&&r.requestType&&[...typeSel.options].some(o=>o.value===r.requestType)){typeSel.value=r.requestType;syncExchangeFields()}
  if($('#return-old')&&r.returnOld)$('#return-old').value=r.returnOld;
  if($('#wearer'))$('#wearer').value=r.wearer||'';
  if($('#notes'))$('#notes').value=r.notes||'';
  cart=(r.items||[]).map(x=>({...x}));
  renderCart();
  if($('#delivery')&&r.delivery){
    const st=desiredDeliveryState();
    if(isAllowedDesiredDate(r.delivery,st.earliest,st.method,st.days))$('#delivery').value=r.delivery;
  }
  notify('依頼内容をコピーしました。内容を確認・修正して送信してください。');
  window.scrollTo({top:0,behavior:'smooth'});
}
function historyCid(){try{return cid()}catch{return 0}}
function historyPreview(){return isCustomerFacingPreview()}
function historyRows(){const allowed=new Set(data.customers.map(x=>x.id)),preview=historyPreview(),nodes=data.organizations?.nodes||[],ok=new Set(data.allowedNodeIds||[]),c=historyCid();return requests.filter(r=>allowed.has(r.customerId)&&(!c||r.customerId===c)&&(!preview||(r.nodeId?ok.has(r.nodeId):!nodes.length||nodes.some(n=>n.kind==='company'&&n.customer_id===r.customerId&&ok.has(n.id)))))}
function historyStores(rows){const nodes=data.organizations?.nodes||[],c=historyCid(),preview=historyPreview(),ok=new Set(data.allowedNodeIds||[]),m=new Map();nodes.filter(n=>n.kind==='site'&&(!c||n.customer_id===c)&&(!preview||ok.has(n.id))).forEach(n=>m.set(n.id,n.name));rows.forEach(r=>{if(r.nodeId&&!m.has(r.nodeId))m.set(r.nodeId,historyStoreName(r))});return [...m].map(([id,name])=>({id,name}))}
function historyStoreName(r){const n=(data.organizations?.nodes||[]).find(x=>x.id===r.nodeId);if(n)return n.name;const parts=String(r.organizationPath||'').split(' / ').filter(Boolean);return parts.length>1?parts[parts.length-1]:''}
function historyCategory(r){const nodes=data.organizations?.nodes||[],n=nodes.find(x=>x.id===r.nodeId),p=n&&nodes.find(x=>x.id===n.parent_id);return p&&p.kind==='region'?p.name:''}
function historyDate(r){const t=r.createdAt?Date.parse(r.createdAt):Number((String(r.id).match(/(\d{12,})/)||[])[1]);if(!t)return '';const d=new Date(t);return (d.getMonth()+1)+'/'+d.getDate()+' '+String(d.getHours()).padStart(2,'0')+':'+String(d.getMinutes()).padStart(2,'0')}
function ensureHistoryToolbar(){const list=$('#history-list');if(!list||$('#history-toolbar'))return;const bar=document.createElement('div');bar.id='history-toolbar';bar.className='history-toolbar';bar.innerHTML='<label id="history-store-field">店舗<select id="history-store"></select></label><label>状態<select id="history-status"><option value="">すべて</option>'+HISTORY_STATUSES.map(x=>`<option value="${x}">${x}</option>`).join('')+'</select></label><span id="history-count" class="small"></span>';list.before(bar);$('#history-store').onchange=e=>{historyStore=e.target.value;renderHistory()};$('#history-status').onchange=e=>{historyStatus=e.target.value;renderHistory()};$('#scope-select')?.addEventListener('change',()=>{if(!historyPreview()){historyStore=$('#scope-select').value||'';renderHistory()}});$('#customer')?.addEventListener('change',()=>{historyStore=null;renderHistory()});list.addEventListener('click',e=>{const cancelBtn=e.target.closest('[data-history-cancel]');if(cancelBtn){e.stopPropagation();cancelHistoryRequest(cancelBtn.dataset.historyCancel);return}const reapplyBtn=e.target.closest('[data-history-reapply]');if(reapplyBtn){e.stopPropagation();reapplyHistoryRequest(reapplyBtn.dataset.historyReapply);return}const row=e.target.closest('[data-history-row]');if(!row)return;const id=row.dataset.historyRow;historyOpen.has(id)?historyOpen.delete(id):historyOpen.add(id);renderHistory()});list.addEventListener('keydown',e=>{if((e.key==='Enter'||e.key===' ')&&e.target.closest('[data-history-row]')){e.preventDefault();e.target.closest('[data-history-row]').click()}})}
function renderHistory(){const list=$('#history-list');if(!list)return;ensureHistoryToolbar();const all=historyRows(),stores=historyStores(all),preview=historyPreview();
 if(historyStore===null&&(preview||$('#scope-select')?.options.length))historyStore=preview?'':($('#scope-select').value||'');if(historyStore&&!stores.some(x=>x.id===historyStore))historyStore='';const store=historyStore||'';
 const sel=$('#history-store'),single=preview&&stores.length<=1;sel.innerHTML=(single?'':'<option value="">すべての店舗</option>')+stores.map(x=>`<option value="${esc(x.id)}">${esc(x.name)}</option>`).join('');sel.value=store;$('#history-store-field').hidden=single;$('#history-status').value=historyStatus;
 const rows=all.filter(r=>(!store||r.nodeId===store)&&(!historyStatus||r.status===historyStatus)).reverse();
 $('#history-count').textContent=rows.length+'件'+(rows.length!==all.length?'（全'+all.length+'件中）':'');
 if(!rows.length){list.innerHTML='<div class="request-record">表示範囲に該当する依頼はありません。</div>';return}
 const cls=s=>s==='受付済み'?'ok':s==='差し戻し'?'ng':s==='取消済み'?'cancel':'wait';
 const canAct=data.previewCanRequest!==false;
 list.innerHTML='<div class="history-table-wrap"><table class="history-table"><thead><tr><th>依頼番号</th><th>状態</th><th>依頼日</th><th>店舗</th><th>部署</th><th>着用者</th><th>依頼内容</th><th>契約</th><th class="num">点数</th><th>希望日</th></tr></thead><tbody>'+rows.map(r=>{const open=historyOpen.has(r.id),cat=historyCategory(r),qty=(r.items||[]).reduce((a,x)=>a+(Number(x.qty)||0),0),prog=historyProgress(r),canCancel=canAct&&r.status==='受付待ち'&&!(r.sheets&&r.sheets.length);const progBadge=prog?` <span class="history-badge prog-${prog.cls}">${esc(prog.label)}</span>`:'';const progLine=prog?`<p class="small history-prog-note">進捗：<strong>${esc(prog.label)}</strong>${prog.detail?`（${esc(prog.detail)}）`:''}</p>`:'';const actBtns=canAct?`<div class="history-detail-actions"><button type="button" class="${r.status==='差し戻し'?'primary':'quiet'}" data-history-reapply="${esc(r.id)}">内容をコピーして再依頼</button>${canCancel?`<button type="button" class="danger-quiet" data-history-cancel="${esc(r.id)}">この依頼を取り消す</button>`:''}</div>`:'';return `<tr class="history-row${open?' open':''}" data-history-row="${esc(r.id)}" tabindex="0" aria-expanded="${open}"><td class="mono">${esc(r.id)}</td><td><span class="history-badge ${cls(r.status)}">${esc(r.status||'')}</span>${progBadge}${returnReasonHtml(r)}</td><td>${esc(historyDate(r))}</td><td>${esc(historyStoreName(r))}${cat?`<small>${esc(cat)}</small>`:''}</td><td>${esc(r.department||'')}</td><td>${esc(r.wearer||'')}${r.wearerGender?`<small class="wearer-gender">${esc(r.wearerGender)}</small>`:''}</td><td>${esc(r.requestType||'')}</td><td>${esc(r.contract||'')}</td><td class="num">${qty}</td><td>${esc(r.delivery||'')}</td></tr>`+(open?`<tr class="history-detail"><td colspan="10"><ul>${(r.items||[]).map(x=>`<li>${itemLine(x,false)}</li>`).join('')}</ul>${r.returnOld?`<p class="small">旧品回収：${esc(r.returnOld)}</p>`:''}${r.notes?`<p>ご連絡：${esc(r.notes)}</p>`:''}${progLine}<p class="small">着用者：${esc(r.wearer||'')} 様${r.wearerGender?`（性別：${esc(r.wearerGender)}）`:''}</p>${r.requesterName?`<p class="small">依頼者：${esc(r.requesterName)}</p>`:''}${actBtns}</td></tr>`:'')}).join('')+'</tbody></table></div>'}
const sharedPage=location.pathname==='/customer-contracts';
function isCustomerFacingPreview(){return !!(data.previewAccountId||data.previewPageId||data.previewCustomerId)}

function sharedSettingsUrl(){const u=new URL('/customer-contracts',location.origin);u.searchParams.set('page','settings');const customer=mode==='web-settings'?Number($('#org-root-customer').value)||cid():cid();if(customer)u.searchParams.set('customer_id',customer);if(customer===cid()&&$('#scope-select').value)u.searchParams.set('node_id',$('#scope-select').value);if(customer===cid()&&$('#department').value)u.searchParams.set('department_id',$('#department').value);if(customer===cid()&&$('#contract').value)u.searchParams.set('contract_key',$('#contract').value);u.searchParams.set('return_to',location.pathname+location.search);return u.pathname+u.search}
function commonCustomerId(){return (mode==='organization'||mode==='web-settings')?(Number($('#org-root-customer').value)||cid()):cid()}
function syncSharedCustomerQuery(){if(!sharedPage||isCustomerFacingPreview())return;const url=new URL(location.href),customer=commonCustomerId()||cid(),next=customer?String(customer):'',current=url.searchParams.get('customer_id')||'';if(current===next)return;if(next)url.searchParams.set('customer_id',next);else url.searchParams.delete('customer_id');history.replaceState(history.state,'',url)}
function mergeDirectoryCustomers(rows){if(!sharedPage||!Array.isArray(rows))return;let added=false;for(const row of rows){const id=Number(row?.id);if(!id||data.customers.some(c=>c.id===id))continue;data.customers.push({id,name:row.name||'',kana:row.kana||'',active:row.active!==false});added=true}if(!added)return;const old=$('#customer').value;$('#customer').innerHTML=customerOptions(sortedCustomers())||'<option value="">設定できる顧客がありません</option>';if([...$('#customer').options].some(x=>x.value===old))$('#customer').value=old}
async function loadDirectoryCustomers(){if(!sharedPage)return;try{const r=await fetch('/api/customer-directory?action=list'),d=await r.json();if(r.ok)mergeDirectoryCustomers(d.customers||[])}catch{}}
function ensureSelectableCustomer(id,hint){id=Number(id);if(!id)return false;if(!data.customers.some(c=>c.id===id))data.customers.push({id,name:hint?.name||'',kana:hint?.kana||'',active:hint?.active!==false});if(![...$('#customer').options].some(o=>o.value===String(id))){const old=$('#customer').value;$('#customer').innerHTML=customerOptions(sortedCustomers())||'<option value="">設定できる顧客がありません</option>';if([...$('#customer').options].some(x=>x.value===old))$('#customer').value=old}return [...$('#customer').options].some(o=>o.value===String(id))}
function openDirectoryCustomer(id,hint){id=Number(id);if(!sharedPage||!id)return false;if(!ensureSelectableCustomer(id,hint))return false;if(cid()!==id){if(window.CustomerData&&!window.CustomerData.canLeave())return false;if(window.SiteDetails&&!window.SiteDetails.canLeave())return false;if(window.WebRequestOrganization&&!window.WebRequestOrganization.canLeave())return false;if(!leave())return false;chooseCustomer(id);if(cid()!==id)return false;if(mode==='organization'||mode==='web-settings'){$('#org-root-customer').value=String(id);if($('#org-root-customer').onchange()===false)return false}syncSharedLink()}if(!tab('organization'))return false;syncSharedCustomerQuery();return true}
function syncWebSettingsBody(){const root=$('#web-settings');if(!root)return;let empty=$('#web-settings-empty');if(!empty){empty=document.createElement('p');empty.id='web-settings-empty';empty.className='web-settings-empty';empty.textContent='会社を選んでください';const title=root.querySelector('.section-title');(title||root).after(empty)}const on=mode==='web-settings';const company=!!Number($('#org-root-customer')?.value);empty.hidden=!on||company;const bar=$('#web-page-save')?.closest('.publish-bar');const editors=$('#web-page-editors');const perm=$('#web-page-permission');const hide=!on||!company;if(bar)bar.hidden=hide;if(editors)editors.hidden=hide||!(data.isAdmin&&!isCustomerFacingPreview());if(perm)perm.hidden=hide||!!(data.isAdmin&&!isCustomerFacingPreview());if(hide){const prod=$('#web-product-display');if(prod)prod.hidden=true;const pub=$('#web-publication-panel');if(pub)pub.hidden=true}const ret=$('#common-settings-return');if(ret&&sharedPage)ret.hidden=on||ret.getAttribute('href')==='/'||!ret.getAttribute('href')}
function syncSharedLink(){const preview=isCustomerFacingPreview();$('#common-settings-toolbar')&&($('#common-settings-toolbar').hidden=preview);const settingsLink=$('#common-settings-link');if(settingsLink){settingsLink.hidden=sharedPage;settingsLink.href=sharedSettingsUrl()}$('#desk-customer-context').hidden=!sharedPage||preview||['customers','customer-data'].includes(mode);const customer=data.customers.find(c=>c.id===commonCustomerId());const registering=!$('#directory-editor').hidden;$('#desk-customer-name').textContent=registering?'会社情報を入力中':customer?.name||'';$('#desk-customer-pick').disabled=registering;document.querySelectorAll('[data-common-destination]').forEach(b=>{if(b.dataset.commonDestination==='web-preview'){b.hidden=!data.isAdmin;b.disabled=!customer||!data.isAdmin}else{b.disabled=!customer}});renderWebPublication();syncWebSettingsBody()}
function publicationProfile(){const id=Number($('#org-root-customer').value),node=$('#web-publication-scope').value;return node?data.scopeProfiles?.find(p=>p.customer_id===id&&p.node_id===node):data.profiles.find(p=>p.customer_id===id)}
function renderWebPublication(){const id=Number($('#org-root-customer').value),panel=$('#web-publication-panel');if(!panel)return;panel.hidden=mode!=='web-settings'||!id;const select=$('#web-publication-scope'),old=select.value;select.innerHTML=(!data.manageCommonCustomerIds||data.manageCommonCustomerIds.includes(id)?'<option value="">会社全体の共通設定</option>':'')+(data.organizations?.nodes||[]).filter(n=>n.customer_id===id&&n.kind!=='company'&&(!data.allowedNodeIds||data.allowedNodeIds.includes(n.id))).map(n=>`<option value="${esc(n.id)}">${esc(n.name)}</option>`).join('');if([...select.options].some(o=>o.value===old))select.value=old;const base=data.profiles.find(x=>x.customer_id===id),live=!!base?.live,actions=$('#web-publish-common')?.closest('.actions');select.closest('label').hidden=live;if(actions)actions.hidden=live;if(live)select.value='';const head=panel.querySelector('h2'),lead=head?.nextElementSibling;if(head&&!head.dataset.original){head.dataset.original=head.textContent;if(lead)lead.dataset.original=lead.textContent}if(head)head.textContent=live?'依頼画面の受付状態':head.dataset.original;if(lead&&lead.tagName==='P')lead.textContent=live?'受付中・受付停止の切り替えは「① 組織構成・担当者」の図で行います（会社全体・店舗ごと・まとめて）。':lead.dataset.original;const p=publicationProfile();$('#web-publication-status').textContent=live?receptionSummary(id,base):publicationText(p);const publish=$('#web-publish-common'),pause=$('#web-pause-common');if(publish){publish.textContent='公開・更新';publish.disabled=!p||busy}if(pause){pause.textContent='受付停止';pause.disabled=!p||busy}window.WebRequestExtras?.renderProductSection();window.WebRequestExtras?.syncManualEntry()}
async function publishCommon(action){const p=publicationProfile(),customer=Number($('#org-root-customer').value);if(!p||busy)return;if(window.WebRequestOrganization?.hasChanges())return notify('先に「利用者の設定を保存」を押してください。');if(action==='pause'&&!confirm('受付を停止しますか？'))return;busy=true;renderWebPublication();try{await api({action,customer_id:customer,node_id:p.node_id||null,version:p.version,config:cleanConfig(p.draft),inheritance_mode:p.draft_mode||'inherit',parent_config:p.node_id?cleanConfig(p.parent_config):null});await loadSettings();notify(action==='pause'?'受付を停止しました。':'公開・更新しました。')}catch(e){notify(e.message)}finally{busy=false;renderWebPublication()}}
$('#web-publication-scope').onchange=()=>{const p=publicationProfile();$('#web-publication-status').textContent=publicationText(p)};$('#web-publish-common').onclick=()=>publishCommon('publish');$('#web-pause-common').onclick=()=>publishCommon('pause');
function goToCustomerService(destination){const customer=commonCustomerId();if(!customer)return notify('先に顧客を選択してください。');if(destination==='web-preview'){if(!data.isAdmin)return notify('顧客向け表示の確認は管理者が行ってください。');const u=new URL('/request-web',location.origin);u.searchParams.set('page','order');u.searchParams.set('preview_customer',String(customer));u.searchParams.set('customer_id',String(customer));const back=new URL('/customer-contracts',location.origin);back.searchParams.set('page','web-settings');back.searchParams.set('customer_id',String(customer));u.searchParams.set('return_to',back.pathname+back.search);window.open(u.pathname+u.search,'_blank','noopener');return}if(window.WebRequestOrganization&&!window.WebRequestOrganization.canLeave())return;if(!leave())return;if(destination==='web'){tab('web-settings');return}const url=new URL('/rental',location.origin);url.searchParams.set('customer_id',customer);url.searchParams.set('tab','home');location.href=url.pathname+url.search}
$('#desk-customer-pick').onclick=()=>openCustomerList({selectedId:commonCustomerId,select:id=>{if(window.WebRequestOrganization&&!window.WebRequestOrganization.canLeave())return;chooseCustomer(id);if(cid()!==Number(id))return;if(mode==='organization'||mode==='web-settings'){$('#org-root-customer').value=String(id);$('#org-root-customer').onchange()}syncSharedLink();syncSharedCustomerQuery()}});
document.addEventListener('click',e=>{const button=e.target.closest('[data-common-destination]');if(button)goToCustomerService(button.dataset.commonDestination)});

const pageNames={'customer-data':'顧客・契約のデータ管理',customers:'顧客一覧',order:'制服を依頼する',history:'依頼履歴',setup:'顧客・契約管理',organization:'顧客の組織構成・社内担当',settings:'部署・契約・制服',details:'拠点の詳細','web-settings':'WEB依頼',fees:'料金・CL'};
function tab(id,updateHistory=true){if(id==='staff'){if(!leave())return false;location.href='/?module=desk&view=web-requests';return false;}const requestedSetup=id==='setup';if(requestedSetup)id='organization';if(id!==mode&&window.CustomerData&&!window.CustomerData.canLeave())return false;if(id!==mode&&window.SiteDetails&&!window.SiteDetails.canLeave())return false;if(['customer-data','customers','setup','settings','organization','details','web-settings','fees'].includes(id)&&!sharedPage&&!isCustomerFacingPreview()){if(!leave())return false;const u=new URL(sharedSettingsUrl(),location.origin);u.searchParams.set('page',id);if(id==='web-settings')u.searchParams.delete('return_to');location.href=u.pathname+u.search;return false;}if(sharedPage&&!isCustomerFacingPreview()&&['order','history'].includes(id)){if(window.WebRequestOrganization&&!window.WebRequestOrganization.canLeave())return false;if(!leave())return false;const u=new URL('/request-web',location.origin);u.searchParams.set('page',id);const customer=mode==='organization'?Number($('#org-root-customer').value)||cid():cid();if(customer)u.searchParams.set('customer_id',customer);location.href=u.pathname+u.search;return false;}if(!Object.hasOwn(pageNames,id))id='order';if(isCustomerFacingPreview()&&['customer-data','customers','setup','settings','organization','details','web-settings','fees'].includes(id))return false;if(id!==mode){if(window.WebRequestOrganization&&!window.WebRequestOrganization.canLeave())return false;if(!leave())return false;if(sharedPage&&mode==='organization'&&Number($('#org-root-customer').value))chooseCustomer(Number($('#org-root-customer').value));if(sharedPage&&id==='organization')$('#org-root-customer').value=String(cid()||'');if(sharedPage&&id==='web-settings'&&cid()&&!Number($('#org-root-customer').value))$('#org-root-customer').value=String(cid());mode=id;scopeOptions();draft=profile()?clone(profile().draft):null;document.querySelector('.hero').hidden=id!=='order';document.querySelector('.context p').textContent=id==='settings'?'設定する顧客・部署・契約を選んでください。':'選択した部署・契約の反映済み制服を表示します。';renderDepartments()}['order','history','customer-data','customers','setup','settings','organization','details','web-settings','fees'].forEach(x=>$('#'+x)&&($('#'+x).hidden=x!==id));document.querySelectorAll('[data-tab]').forEach(b=>b.classList.toggle('active',b.dataset.tab===id));$('.context').hidden=sharedPage||!['order','settings'].includes(id);syncOrderLayout();document.body.dataset.requestPage=id;document.title=pageNames[id]+(sharedPage?' | 指示書デスク':' | WEB依頼');window.WebRequestOrganization?.configurePanel(id);if(['organization','web-settings'].includes(id))window.WebRequestOrganization?.render();renderRecords();syncSharedLink();if(id==='customers')window.CustomerDirectory?.render();if(id==='customer-data')window.CustomerData?.render();if(id==='details')window.SiteDetails?.render();if(updateHistory||requestedSetup){const url=new URL(location.href);let moved=false;if(url.searchParams.get('page')!==id){url.searchParams.set('page',id);moved=true}if(sharedPage){const customer=cid();if(customer&&url.searchParams.get('customer_id')!==String(customer)){url.searchParams.set('customer_id',String(customer));moved=true}}if(moved){(requestedSetup||!updateHistory?history.replaceState:history.pushState).call(history,{page:id},'',url)}}syncCleaningFeeCheatsheetVisibility();syncCleaningFeeHistoryDialog();return true}
window.addEventListener('popstate',()=>{const id=new URLSearchParams(location.search).get('page')||'order';if(!tab(id,false)){const url=new URL(location.href);url.searchParams.set('page',mode);history.pushState({page:mode},'',url)}});

document.addEventListener('click',e=>{const b=e.target.closest('button');if(!b)return;if(b.dataset.tab)tab(b.dataset.tab);if(b.dataset.add){if(data.previewCanRequest===false)return notify('この利用者は閲覧のみです。');const p=products.find(x=>x.id===b.dataset.add),size=document.querySelector(`[data-size="${p.id}"]`).value,oldSize=isSizeExchange()?(document.querySelector(`[data-old-size="${p.id}"]`)?.value||''):'',qty=Number(document.querySelector(`[data-qty="${p.id}"]`).value);if(!Number.isInteger(qty)||qty<1||qty>99)return notify('数量は1〜99で入力してください。');const old=cart.find(x=>x.id===p.id&&x.size===size&&(x.old_size||'')===oldSize);if(old&&old.qty+qty>99)return notify('同じ商品の数量は99点までです。');if(old)old.qty+=qty;else cart.push({id:p.id,name:p.name,stock_name:p.stock_name||p.name,code:p.code||'',color:p.color,size,old_size:oldSize,qty,customer_product_id:p.customer_product_id,product_id:p.product_id,embroidery:p.embroidery,default_qty:p.contract_qty,hem_processing:!!p.hem_processing,processing_days:p.hem_processing?Number(p.processing_days)||0:0});renderCart();notify('ご依頼内容に追加しました。')}if(b.dataset.remove!==undefined){cart.splice(Number(b.dataset.remove),1);renderCart()}});

$('#search').oninput=renderProducts;
const WEEKDAYS_JP='月火水木金土日',COLLECTION_DAYS=['月','火','水','木','金','土','日'],DESIRED_LEAD_DAYS=2;
function localISODate(d){return [d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-')}
function requestToday(){return window.WebRequestDelivery?.today||localISODate(new Date())}
function addISODate(iso,days){const [y,m,d]=iso.split('-').map(Number),dt=new Date(y,m-1,d);dt.setDate(dt.getDate()+days);return localISODate(dt)}
function weekdayJp(iso){const [y,m,d]=iso.split('-').map(Number),wd=new Date(y,m-1,d).getDay();return WEEKDAYS_JP[wd===0?6:wd-1]}
function formatJpDate(iso){const [y,m,d]=iso.split('-').map(Number);return `${Number(m)}月${Number(d)}日（${weekdayJp(iso)}）`}
function cartProcessingDays(){let max=0;for(const item of cart){const p=products.find(x=>x.id===item.id)||item;if(p.hem_processing)max=Math.max(max,Number(p.processing_days)||0)}return max}
function selectedOrgNode(){const nodes=data.organizations?.nodes||[],id=$('#scope-select')?.value;if(id)return nodes.find(n=>n.id===id)||null;return nodes.find(n=>n.kind==='company'&&n.customer_id===cid())||null}
function resolveDelivery(node){const method=(node?.delivery_method||'').trim();if(!method)return {method:'',days:[]};return {method,days:method==='自社集配'?COLLECTION_DAYS.filter(d=>(node.collection_days||[]).includes(d)):[]}}
function earliestDesiredDate(today,processing){return addISODate(today,DESIRED_LEAD_DAYS+(Number(processing)||0))}
function isAllowedDesiredDate(iso,earliest,method,days){if(!iso||iso<earliest)return false;if(method==='自社集配'&&days.length)return days.includes(weekdayJp(iso));return true}
function nextAllowedDesiredDate(earliest,method,days){let iso=earliest;for(let i=0;i<400;i++){if(isAllowedDesiredDate(iso,earliest,method,days))return iso;iso=addISODate(iso,1)}return earliest}
function desiredDeliveryHint(earliest,nxt,processing,method,days){const reason='依頼日から2日後'+(processing?'＋裾上げ'+processing+'日':'');let text='最短は'+formatJpDate(earliest)+'です（'+reason+'）。';if(method==='自社集配'&&days.length)text+='次回の集配日は'+formatJpDate(nxt)+'です。この拠点の集配曜日（'+days.join('・')+'）だけ選べます。';else text+='この日以降を選んでください。';return text}
function desiredDeliveryState(){const today=requestToday(),processing=cartProcessingDays(),earliest=earliestDesiredDate(today,processing),resolved=resolveDelivery(selectedOrgNode()),nxt=nextAllowedDesiredDate(earliest,resolved.method,resolved.days);return {today,processing,earliest,next:nxt,...resolved}}
function ensureDeliveryHint(){if(!$('#delivery')||$('#delivery-hint'))return;const p=document.createElement('p');p.id='delivery-hint';p.className='small delivery-hint';const label=$('#delivery').closest('label');if(label&&label.parentNode)label.after(p);else $('#delivery').after(p);$('#delivery').addEventListener('change',()=>syncDesiredDelivery({fromInput:true}));$('#delivery').addEventListener('input',()=>syncDesiredDelivery({fromInput:true}))}
function syncDesiredDelivery(opts={}){if(!$('#delivery'))return;ensureDeliveryHint();const st=desiredDeliveryState();$('#delivery').min=st.earliest;const hint=$('#delivery-hint');if(hint)hint.textContent=desiredDeliveryHint(st.earliest,st.next,st.processing,st.method,st.days);const current=$('#delivery').value;if(!current||!isAllowedDesiredDate(current,st.earliest,st.method,st.days)){const prev=current;$('#delivery').value=st.next;if(opts.fromInput||(prev&&prev!==st.next))notify('納品希望日を'+formatJpDate(st.next)+'に変更しました。'+desiredDeliveryHint(st.earliest,st.next,st.processing,st.method,st.days))}return st}
function assertDesiredDelivery(){const st=desiredDeliveryState(),current=$('#delivery')?.value;if(!isAllowedDesiredDate(current,st.earliest,st.method,st.days)){syncDesiredDelivery({fromInput:true});return false}return true}
window.WebRequestDelivery={leadDays:DESIRED_LEAD_DAYS,localISODate,addISODate,weekdayJp,formatJpDate,earliestDesiredDate,isAllowedDesiredDate,nextAllowedDesiredDate,desiredDeliveryHint,resolveDelivery,syncDesiredDelivery,requestToday,processingDays:cartProcessingDays};

function syncExchangeFields(){
  const ex=isSizeExchange();
  const box=$('#return-old-field');
  if(box)box.hidden=!ex;
  if(!ex&&$('#return-old'))$('#return-old').value='';
  if(mode==='order')renderProducts();
}
function ensureOrderExtraFields(){
  const form=$('#request-form');
  if(!form)return;
  if(!$('#return-old-field')){
    const wrap=document.createElement('label');
    wrap.id='return-old-field';
    wrap.hidden=true;
    wrap.innerHTML='旧品の回収（サイズ交換）<select id="return-old"><option value="">選択してください</option><option value="回収あり">回収あり</option><option value="回収なし">回収なし</option><option value="未定">未定</option></select>';
    const notesLabel=$('#notes')?.closest('label');
    if(notesLabel&&notesLabel.parentNode)notesLabel.before(wrap);
    else form.append(wrap);
  }
  if(!$('#continue-next-person')){
    const chk=document.createElement('label');
    chk.className='continue-next-check';
    chk.innerHTML='<input type="checkbox" id="continue-next-person"> 送信後、同じ店舗・部署・希望日で続けて次の人を入力する';
    const submitBtn=form.querySelector('button[type="submit"]');
    if(submitBtn&&submitBtn.parentNode)submitBtn.before(chk);
    else form.append(chk);
  }
  const rt=$('#request-type');
  if(rt&&!rt.dataset.exBound){
    rt.dataset.exBound='1';
    rt.addEventListener('change',syncExchangeFields);
  }
  syncExchangeFields();
}
ensureDeliveryHint();syncDesiredDelivery();ensureOrderExtraFields();
$('#request-form').onsubmit=e=>{e.preventDefault();if(data.previewCanRequest===false)return notify('この利用者は閲覧のみです。');if(!cart.length)return notify('依頼する制服を追加してください。');if(!assertDesiredDelivery())return;const retOld=isSizeExchange()?($('#return-old')?.value||''):'';$('#confirmation').innerHTML=`<p>${esc($('#customer').selectedOptions[0]?.textContent||'')} / ${esc($('#department').selectedOptions[0]?.textContent||'')} / ${esc(orderContractName())} / ${esc($('#request-type').value)} /   ${esc($('#wearer').value)} 様<br>納品希望日 ${esc($('#delivery').value)}${retOld?` ／ 旧品回収：${esc(retOld)}`:''}</p><ul>${cart.map(x=>`<li>${itemLine(x,false)}</li>`).join('')}</ul><p>${esc($('#notes').value)}</p>`;$('#confirm').showModal()};
function initializeSharedShell(){if(sharedPage){document.body.classList.add('desk-common-page');$('footer p').textContent='顧客・契約の共通登録';$('header nav').innerHTML='<a href="/" data-workspace-switch>業務を切り替える</a><button type="button" data-tab="customers" class="contracts-nav-directory">顧客一覧</button><span class="contracts-nav-flow" aria-label="データの作成順"><button type="button" data-tab="organization"><span class="contracts-nav-step">①</span>組織構成・担当者</button><span class="contracts-nav-arrow" aria-hidden="true">→</span><button type="button" data-tab="settings"><span class="contracts-nav-step">②</span>部署・契約・制服</button><span class="contracts-nav-arrow" aria-hidden="true">→</span><button type="button" data-tab="web-settings"><span class="contracts-nav-step">③</span>WEB依頼</button><span class="contracts-nav-arrow" aria-hidden="true">→</span><button type="button" data-tab="details"><span class="contracts-nav-step">④</span>拠点の詳細</button></span><button type="button" data-tab="fees" class="contracts-nav-fees">料金・CL</button>';document.querySelectorAll('header [data-tab]').forEach(b=>b.classList.toggle('active',b.dataset.tab===mode));$('.brand span').textContent='顧客・契約管理';$('.brand').href='/';$('.preview').firstChild.textContent='社内営業向け · 契約・対象制服・枚数はWEB依頼とユニフォーム管理で共通利用します。 ';const q0=new URLSearchParams(location.search);const back=q0.get('return_to')||'/';let dest='/';try{const url=new URL(back,location.origin);if(url.origin===location.origin&&['/','/rental','/request-web','/customer-contracts'].includes(url.pathname))dest=url.pathname+url.search}catch{}$('#common-settings-return').href=dest;$('#common-settings-return').hidden=dest==='/'||q0.get('page')==='web-settings';}if(sharedPage){$('#contract-diagram-panel').hidden=false;$('#contract-editor-selectors').append($('#department').closest('label'),$('#contract-field'));$('#save-settings').textContent='契約・制服の設定を保存';$('#reload-settings').textContent='未保存の変更を取り消す';document.querySelector('.hero').hidden=true;$('.context').hidden=true;$('#order').hidden=true;$('#setup').hidden=true;$('#desk-customer-context').hidden=false;$('#desk-customer-name').textContent='読み込み中…';if(!$('#contracts-service-links')){const actions=$('#desk-customer-context .actions');if(actions){const wrap=document.createElement('span');wrap.id='contracts-service-links';wrap.innerHTML='<button type="button" data-common-destination="web-preview">お客さんの画面を見る</button>';actions.append(wrap)}}document.querySelectorAll('[data-common-destination]').forEach(b=>b.disabled=true);}else{document.querySelectorAll('header [data-tab="web-settings"]').forEach(b=>{b.hidden=true});}}

function syncHemFields(){const on=$('#hem-processing')?.checked;if($('#processing-days-field'))$('#processing-days-field').hidden=!on;if($('#processing-days'))$('#processing-days').required=!!on}
function ensureHemFields(){if(!$('#uniform-form')||$('#hem-processing'))return;const qty=$('#uniform-qty')?.closest('label'),box=document.createElement('div');box.className='hem-processing-fields';box.innerHTML='<label class="check"><input type="checkbox" id="hem-processing">裾上げ（他）</label><label id="processing-days-field" hidden>加工日数（日）<input type="number" id="processing-days" min="1" max="365" step="1" inputmode="numeric"></label><p class="small">裾上げなど、日数がかかる加工があるときに付けます。WEB依頼の納品希望日の制限に後で使います。</p>';if(qty&&qty.parentNode)qty.parentNode.insertBefore(box,qty.nextSibling);else $('#uniform-form').append(box);$('#hem-processing').addEventListener('change',syncHemFields);syncHemFields()}
function ensureDetailsPage(){if($('#details'))return;const settings=$('#settings');if(!settings)return;const section=document.createElement('section');section.id='details';section.hidden=true;section.innerHTML='<div class="section-title"><div><h2>拠点の詳細</h2><p>会社と拠点の連絡先・顧客コードを、1件ずつ穴埋めします。納品書・バーコードラベル・配送方法は会社と拠点ごとに設定できます。</p></div></div><div id="details-factory-import" class="request-record details-factory-import" hidden><h3>担当工場の取り込み</h3><div class="actions"><input id="details-factory-import-file" type="file" accept=".csv,.txt,.xlsx" aria-label="担当工場のファイル"><button type="button" id="details-factory-import-run">取り込む</button></div></div><div class="site-details-layout"><aside class="site-details-list request-record"><h3>この会社の会社・拠点</h3><ul id="details-list"></ul></aside><form id="details-form" class="request-record" hidden><h3 id="details-form-title">詳細を入力</h3><p id="details-code-note" class="small"></p><label>顧客コード<input id="details-customer-code" maxlength="12" autocomplete="off" placeholder="C0001"></label><label>正式名称<input id="details-official-name" maxlength="100" required></label><label>フリガナ<input id="details-kana" maxlength="80"></label><label>郵便番号<input id="details-postal-code" maxlength="20"></label><label>住所<input id="details-address" maxlength="200"></label><label>電話<input id="details-phone" maxlength="40"></label><label>FAX<input id="details-fax" maxlength="40"></label><label>先方担当者<input id="details-contact" maxlength="80"></label><label>メール<input id="details-email" maxlength="120"></label><label>メモ<textarea id="details-memo" maxlength="2000" rows="4"></textarea></label><div id="details-delivery-flag" hidden><label>担当下請け先<select id="details-factory"></select></label><label>納品書複写フラグ<select id="details-copy-flag"><option value="1">1</option><option value="0">0</option></select></label></div><div id="details-site-profile" hidden><p class="small" id="details-site-profile-hint"></p><label>納品書の形式<select id="details-slip-source"><option value="company">会社と同じ</option><option value="custom">この拠点だけ</option></select><select id="details-site-slip-format"><option value="">未設定</option><option value="3枚複写伝票">3枚複写伝票</option></select></label><label>バーコードラベル<select id="details-barcode-source"><option value="company">会社と同じ</option><option value="custom">この拠点だけ</option></select><div id="details-site-barcode-label"></div></label><label>配送方法<select id="details-site-delivery-method"><option value="">未設定</option><option value="自社集配">自社集配</option><option value="福山便">福山便</option><option value="佐川便">佐川便</option><option value="ヤマト便">ヤマト便</option></select></label><label id="details-site-days-wrap">集配曜日<button type="button" class="details-ms-btn" id="details-site-days-btn" aria-haspopup="listbox" aria-expanded="false">未選択</button><div class="details-ms-pop" id="details-site-days-pop" hidden role="listbox"><label class="check"><input type="checkbox" value="月"> 月</label><label class="check"><input type="checkbox" value="火"> 火</label><label class="check"><input type="checkbox" value="水"> 水</label><label class="check"><input type="checkbox" value="木"> 木</label><label class="check"><input type="checkbox" value="金"> 金</label><label class="check"><input type="checkbox" value="土"> 土</label><label class="check"><input type="checkbox" value="日"> 日</label></div></label></div><div id="details-company-extra" hidden><label>相手先コード<input id="details-counterparty-code" maxlength="40" autocomplete="off" placeholder="英数字とハイフン"></label><label>納品書の形式<select id="details-slip-format"><option value="">未設定</option><option value="3枚複写伝票">3枚複写伝票</option></select></label><label>納品書の補足<input id="details-slip-note" maxlength="200"></label><div id="details-company-delivery-wrap"><label>配送方法<select id="details-delivery-method"><option value="">未設定</option><option value="自社集配">自社集配</option><option value="福山便">福山便</option><option value="佐川便">佐川便</option><option value="ヤマト便">ヤマト便</option></select></label><label id="details-days-wrap">集配曜日<button type="button" class="details-ms-btn" id="details-days-btn" aria-haspopup="listbox" aria-expanded="false">未選択</button><div class="details-ms-pop" id="details-days-pop" hidden role="listbox"><label class="check"><input type="checkbox" value="月"> 月</label><label class="check"><input type="checkbox" value="火"> 火</label><label class="check"><input type="checkbox" value="水"> 水</label><label class="check"><input type="checkbox" value="木"> 木</label><label class="check"><input type="checkbox" value="金"> 金</label><label class="check"><input type="checkbox" value="土"> 土</label><label class="check"><input type="checkbox" value="日"> 日</label></div></label><p class="small" id="details-delivery-note">この会社自体が届け先のときだけ、配送方法と集配曜日を設定します。</p></div><div id="details-barcode-label"></div><div id="details-bulk-profile" class="details-bulk-profile"><h4>選んだ拠点へ反映</h4><p class="small">納品書・バーコードラベル・配送を、選んだ拠点へまとめて入れます。会社の値の保存とは別です。</p><label>対象拠点<button type="button" class="details-ms-btn" id="details-bulk-sites-btn" aria-haspopup="listbox" aria-expanded="false">全拠点</button><div class="details-ms-pop" id="details-bulk-sites-pop" hidden role="listbox"></div></label><label>納品書の形式<select id="details-bulk-slip-action"><option value="keep">変えない</option><option value="overwrite">この値で上書き</option><option value="inherit">会社と同じに戻す</option></select></label><label>バーコードラベル<select id="details-bulk-barcode-action"><option value="keep">変えない</option><option value="overwrite">この値で上書き</option><option value="inherit">会社と同じに戻す</option></select></label><label>配送方法・集配曜日<select id="details-bulk-delivery-action"><option value="keep">変えない</option><option value="overwrite">この値で上書き</option></select></label><div id="details-bulk-delivery-fields" class="details-bulk-delivery-fields"><label>上書きする配送方法<select id="details-bulk-delivery-method"><option value="">未設定</option><option value="自社集配">自社集配</option><option value="福山便">福山便</option><option value="佐川便">佐川便</option><option value="ヤマト便">ヤマト便</option></select></label><label>上書きする集配曜日<button type="button" class="details-ms-btn" id="details-bulk-days-btn" aria-haspopup="listbox" aria-expanded="false">未選択</button><div class="details-ms-pop" id="details-bulk-days-pop" hidden role="listbox"><label class="check"><input type="checkbox" value="月"> 月</label><label class="check"><input type="checkbox" value="火"> 火</label><label class="check"><input type="checkbox" value="水"> 水</label><label class="check"><input type="checkbox" value="木"> 木</label><label class="check"><input type="checkbox" value="金"> 金</label><label class="check"><input type="checkbox" value="土"> 土</label><label class="check"><input type="checkbox" value="日"> 日</label></div></label></div><div class="actions"><button type="button" id="details-bulk-run">拠点へ反映</button></div></div></div><p id="details-error" class="error" role="alert"></p><div class="actions"><button class="primary" id="details-save" type="submit">この内容を保存</button></div></form></div>';settings.after(section);loadCollectionDaysImportJs().catch(()=>{})}
function deliverySummary(node){if(!node)return '未設定';const method=node.delivery_method||'';const days=(node.collection_days||[]).join('');if(!method)return '未設定';return method==='自社集配'?(days?'自社集配・'+days:'自社集配（曜日未設定）'):method}
function detailsIncomplete(kind,customer,node){if(kind==='company')return![customer?.customerCode,customer?.name,customer?.postalCode,customer?.address].every(v=>String(v||'').trim());return![node?.official_name||node?.name,node?.postal_code,node?.address].every(v=>String(v||'').trim())}
let detailsDirty=false,detailsNodeId=null,detailsBarcodeLayout=null;
function detailsCustomer(){return (data.customers||[]).find(c=>c.id===cid())||null}
function detailsNodes(){return (data.organizations?.nodes||[]).filter(n=>n.customer_id===cid()&&(n.kind==='company'||n.kind==='site'))}
function bindDetailsPage(){const form=$('#details-form');if(!form||form.dataset.bound)return;form.dataset.bound='1';if(typeof bindDetailsDeliveryFlag==='function')bindDetailsDeliveryFlag();form.addEventListener('input',()=>{detailsDirty=true});form.addEventListener('change',()=>{detailsDirty=true});form.addEventListener('submit',e=>{e.preventDefault();saveSiteDetails()});const toggle=(btn,pop)=>{if(!btn||!pop)return;btn.addEventListener('click',e=>{e.preventDefault();const open=pop.hidden;document.querySelectorAll('.details-ms-pop').forEach(p=>{p.hidden=true});document.querySelectorAll('.details-ms-btn').forEach(b=>b.setAttribute('aria-expanded','false'));if(open){pop.hidden=false;btn.setAttribute('aria-expanded','true')}})};toggle($('#details-days-btn'),$('#details-days-pop'));toggle($('#details-site-days-btn'),$('#details-site-days-pop'));toggle($('#details-bulk-sites-btn'),$('#details-bulk-sites-pop'));toggle($('#details-bulk-days-btn'),$('#details-bulk-days-pop'));$('#details-bulk-days-pop')?.addEventListener('change',()=>{syncBulkDaysBtn()});$('#details-bulk-delivery-method')?.addEventListener('change',()=>{syncBulkDeliveryFields()});$('#details-bulk-delivery-action')?.addEventListener('change',()=>{syncBulkDeliveryFields()});$('#details-days-pop')?.addEventListener('change',()=>{syncDetailsDaysBtn();detailsDirty=true});$('#details-site-days-pop')?.addEventListener('change',()=>{syncSiteDaysBtn();detailsDirty=true});$('#details-delivery-method')?.addEventListener('change',()=>{syncDetailsDaysEnabled();detailsDirty=true});$('#details-site-delivery-method')?.addEventListener('change',()=>{syncSiteDaysEnabled();detailsDirty=true});$('#details-slip-source')?.addEventListener('change',()=>{syncSiteProfileEnabled();detailsDirty=true});$('#details-barcode-source')?.addEventListener('change',()=>{syncSiteProfileEnabled();detailsDirty=true;loadBarcodeLabelJs().then(()=>mountSiteBarcodeLabel()).catch(()=>{})});$('#details-bulk-run')?.addEventListener('click',e=>{e.preventDefault();runBulkSiteProfile()});document.addEventListener('click',e=>{if(!e.target.closest('.details-ms-btn')&&!e.target.closest('.details-ms-pop')){document.querySelectorAll('.details-ms-pop').forEach(p=>{p.hidden=true});document.querySelectorAll('.details-ms-btn').forEach(b=>b.setAttribute('aria-expanded','false'))}const b=e.target.closest('#details-list [data-details-node]');if(!b||mode!=='details')return;if(!leaveDetails())return;openDetailsNode(b.dataset.detailsNode);renderDetailsList()})}
function leaveDetails(){if(mode==='details'&&detailsDirty&&!confirm('入力中の拠点の詳細を破棄しますか？'))return false;return true}
function renderDetailsList(){const list=$('#details-list');if(!list)return;const customer=detailsCustomer(),nodes=detailsNodes(),company=nodes.find(n=>n.kind==='company');if(!customer){list.innerHTML='<li>先に上で顧客を選んでください。</li>';if($('#details-form'))$('#details-form').hidden=true;return}const sites=nodes.filter(n=>n.kind==='site');const items=[];if(company||customer){const id=company?.id||'company';const missing=detailsIncomplete('company',customer,company);items.push(`<li><button type="button" data-details-node="${esc(id)}" class="${detailsNodeId===id?'active':''}">会社：${esc(customer.name||company?.name||'')}${customer.customerCode?`（${esc(customer.customerCode)}）`:''}${missing?'<span class="missing">未入力あり</span>':''}</button></li>`)}
sites.forEach(n=>{const missing=detailsIncomplete('site',customer,n);items.push(`<li><button type="button" data-details-node="${esc(n.id)}" class="${detailsNodeId===n.id?'active':''}">拠点：${esc(n.official_name||n.name)}${missing?'<span class="missing">未入力あり</span>':''}</button></li>`)});
list.innerHTML=items.join('')||'<li>組織構成に会社・拠点がありません。先に組織構成で登録してください。</li>'}
function detailsMsLabel(values,empty='未選択'){return values.length?values.join('・'):empty}
function syncDetailsDaysBtn(){const vals=[...document.querySelectorAll('#details-days-pop input:checked')].map(x=>x.value);$('#details-days-btn').textContent=detailsMsLabel(vals)}
function syncSiteDaysBtn(){const vals=[...document.querySelectorAll('#details-site-days-pop input:checked')].map(x=>x.value);$('#details-site-days-btn').textContent=detailsMsLabel(vals)}
function syncDetailsDaysEnabled(){const own=$('#details-delivery-method')?.value==='自社集配';const btn=$('#details-days-btn');if(btn)btn.disabled=!own;if(!own){document.querySelectorAll('#details-days-pop input').forEach(x=>{x.checked=false});$('#details-days-pop').hidden=true;btn?.setAttribute('aria-expanded','false');syncDetailsDaysBtn()}}
function syncSiteDaysEnabled(){const own=$('#details-site-delivery-method')?.value==='自社集配';const btn=$('#details-site-days-btn');if(btn)btn.disabled=!own;if(!own){document.querySelectorAll('#details-site-days-pop input').forEach(x=>{x.checked=false});$('#details-site-days-pop').hidden=true;btn?.setAttribute('aria-expanded','false');syncSiteDaysBtn()}}
const BARCODE_LABEL_JS_URL='/barcode-label.js?v=20261207_idcode2';
function loadBarcodeLabelJs(){return new Promise((resolve,reject)=>{const existing=document.getElementById('barcode-label-js');if(existing&&!existing.src.includes('20261207_idcode2')){existing.remove();delete window.mountCompanyBarcodeLabel}if(window.mountCompanyBarcodeLabel&&existing?.src.includes('20261207_idcode2'))return resolve();if(existing){existing.addEventListener('load',()=>resolve());existing.addEventListener('error',()=>reject(new Error('barcode-label.js')));return}const sc=document.createElement('script');sc.id='barcode-label-js';sc.src=BARCODE_LABEL_JS_URL;sc.onload=()=>resolve();sc.onerror=()=>reject(new Error('barcode-label.js'));document.head.appendChild(sc)})}
function loadCollectionDaysImportJs(){return new Promise((resolve,reject)=>{if(window.CollectionDaysImport){window.CollectionDaysImport.render?.();return resolve()}const existing=document.getElementById('collection-days-import-js');if(existing){existing.addEventListener('load',()=>{window.CollectionDaysImport?.render?.();resolve()});existing.addEventListener('error',()=>reject(new Error('collection-days-import.js')));return}const sc=document.createElement('script');sc.id='collection-days-import-js';sc.src='/collection-days-import.js?v=20261231_sidebar_ui';sc.onload=()=>{window.CollectionDaysImport?.render?.();resolve()};sc.onerror=()=>reject(new Error('collection-days-import.js'));document.head.appendChild(sc)})}
function clearBarcodeMountHost(host){if(!host)return;host.innerHTML='';delete host.dataset.barcodeMounted}
function mountDetailsBarcodeLabel(){clearBarcodeMountHost($('#details-site-barcode-label'));const host=$('#details-barcode-label');if(!host||!window.mountCompanyBarcodeLabel)return;mountCompanyBarcodeLabel(host,{getLayout:()=>detailsBarcodeLayout,setLayout:v=>{detailsBarcodeLayout=v},getCustomerName:()=>$('#details-official-name')?.value||detailsCustomer()?.name||'',onDirty:()=>{detailsDirty=true}})}
function mountSiteBarcodeLabel(){clearBarcodeMountHost($('#details-barcode-label'));const host=$('#details-site-barcode-label');if(!host||!window.mountCompanyBarcodeLabel)return;const custom=$('#details-barcode-source')?.value==='custom';mountCompanyBarcodeLabel(host,{getLayout:()=>detailsBarcodeLayout,setLayout:v=>{detailsBarcodeLayout=v;if(!custom&&$('#details-barcode-source'))$('#details-barcode-source').value='custom';syncSiteProfileEnabled();detailsDirty=true},getCustomerName:()=>$('#details-official-name')?.value||detailsCustomer()?.name||'',onDirty:()=>{detailsDirty=true}});syncSiteProfileEnabled()}
function formatSlipFormat(value){return value||'未設定'}
function formatBarcodeLayout(layout){if(layout==null)return '標準レイアウト';const size=layout?.size;return size?'カスタム（'+size+'）':'カスタム'}
function siteProfileResolved(node,customer){const companySlip=customer?.deliverySlipFormat||'',companyBarcode=customer?.barcodeLabelLayout??null;const slipExplicit=node&&Object.prototype.hasOwnProperty.call(node,'delivery_slip_format')&&node.delivery_slip_format!=null;const barcodeExplicit=node&&Object.prototype.hasOwnProperty.call(node,'barcode_label_layout')&&node.barcode_label_layout!=null;const slip=slipExplicit?(node.delivery_slip_format||''):companySlip;const barcode=barcodeExplicit?node.barcode_label_layout:companyBarcode;return {slip,barcode,slipInherited:!slipExplicit,barcodeInherited:!barcodeExplicit,companySlip,companyBarcode}}
function syncSiteProfileEnabled(){const slipCustom=$('#details-slip-source')?.value==='custom';const barcodeCustom=$('#details-barcode-source')?.value==='custom';const slipSel=$('#details-site-slip-format');if(slipSel)slipSel.disabled=!slipCustom;$('#details-site-barcode-label')?.querySelector('#details-barcode-open')?.toggleAttribute('disabled',!barcodeCustom)}
function fillSiteProfileForm(node,customer){const resolved=siteProfileResolved(node,customer);$('#details-slip-source').value=resolved.slipInherited?'company':'custom';$('#details-barcode-source').value=resolved.barcodeInherited?'company':'custom';$('#details-site-slip-format').value=resolved.slip;detailsBarcodeLayout=resolved.barcodeInherited?customer?.barcodeLabelLayout??null:node?.barcode_label_layout??null;syncSiteProfileEnabled();const hint=[];hint.push(resolved.slipInherited?'納品書：会社と同じ（'+formatSlipFormat(resolved.companySlip)+'）':'納品書：この拠点だけ');hint.push(resolved.barcodeInherited?'バーコード：会社と同じ（'+formatBarcodeLayout(resolved.companyBarcode)+'）':'バーコード：この拠点だけ');$('#details-site-profile-hint').textContent=hint.join(' ／ ');$('#details-site-delivery-method').value=node?.delivery_method||'';const days=node?.collection_days||[];document.querySelectorAll('#details-site-days-pop input').forEach(x=>{x.checked=days.includes(x.value)});syncSiteDaysBtn();syncSiteDaysEnabled();loadBarcodeLabelJs().then(()=>mountSiteBarcodeLabel()).catch(()=>{})}

function syncBulkDaysBtn(){const vals=[...document.querySelectorAll('#details-bulk-days-pop input:checked')].map(x=>x.value);const btn=$('#details-bulk-days-btn');if(btn)btn.textContent=detailsMsLabel(vals)}
function syncBulkDeliveryFields(){const on=$('#details-bulk-delivery-action')?.value==='overwrite';const wrap=$('#details-bulk-delivery-fields');if(wrap)wrap.hidden=!on;const own=$('#details-bulk-delivery-method')?.value==='自社集配';const btn=$('#details-bulk-days-btn');if(btn)btn.disabled=!on||!own;if(!own){document.querySelectorAll('#details-bulk-days-pop input').forEach(x=>{x.checked=false});$('#details-bulk-days-pop').hidden=true;btn?.setAttribute('aria-expanded','false')}syncBulkDaysBtn()}
function fillBulkSiteChecks(){const pop=$('#details-bulk-sites-pop'),btn=$('#details-bulk-sites-btn');if(!pop||!btn)return;const sites=(detailsNodes()||[]).filter(n=>n.kind==='site');pop.innerHTML=sites.map(n=>'<label class="check"><input type="checkbox" value="'+String(n.id).replace(/"/g,'&quot;')+'" checked> '+String(n.name||n.id).replace(/</g,'&lt;')+'</label>').join('')||'<p class="small">拠点がありません</p>';syncBulkSitesBtn();pop.onchange=()=>syncBulkSitesBtn()}
function syncBulkSitesBtn(){const all=[...document.querySelectorAll('#details-bulk-sites-pop input[type=checkbox]')];const checked=all.filter(x=>x.checked);const btn=$('#details-bulk-sites-btn');if(!btn)return;if(!all.length)btn.textContent='拠点なし';else if(checked.length===all.length)btn.textContent='全拠点（'+all.length+'）';else btn.textContent=checked.length+'／'+all.length+'拠点'}
function currentSiteStoredLabel(node,customer,kind){const resolved=siteProfileResolved(node,customer);if(kind==='slip')return resolved.slipInherited?'会社と同じ（'+formatSlipFormat(resolved.companySlip)+'）':formatSlipFormat(resolved.slip);if(kind==='barcode')return resolved.barcodeInherited?'会社と同じ（'+formatBarcodeLayout(resolved.companyBarcode)+'）':formatBarcodeLayout(resolved.barcode);return deliverySummary(node)}
function bulkDeliveryDays(method,days){return method==='自社集配'&&days?.length?COLLECTION_DAYS.filter(d=>days.includes(d)):[]}
async function runBulkSiteProfile(){const customer=detailsCustomer();if(!customer)return notify('先に顧客を選択してください。');const slipAction=$('#details-bulk-slip-action').value||'keep';const barcodeAction=$('#details-bulk-barcode-action').value||'keep';const deliveryAction=$('#details-bulk-delivery-action').value||'keep';if(slipAction==='keep'&&barcodeAction==='keep'&&deliveryAction==='keep')return notify('変える項目を選んでください。');const siteIds=[...document.querySelectorAll('#details-bulk-sites-pop input:checked')].map(x=>x.value);if(!siteIds.length)return notify('反映する拠点を選んでください。');const sites=(detailsNodes()||[]).filter(n=>n.kind==='site'&&siteIds.includes(n.id));const formSlip=$('#details-slip-format').value||'';const formBarcode=detailsBarcodeLayout;const formMethod=$('#details-bulk-delivery-method')?.value||'';const formDays=formMethod==='自社集配'?[...document.querySelectorAll('#details-bulk-days-pop input:checked')].map(x=>x.value):[];const diffs=[];sites.forEach(site=>{const parts=[];if(slipAction!=='keep'){const before=currentSiteStoredLabel(site,customer,'slip');const after=slipAction==='inherit'?'会社と同じ（'+formatSlipFormat(customer.deliverySlipFormat||'')+'）':formatSlipFormat(formSlip);const beforeExplicit=Object.prototype.hasOwnProperty.call(site,'delivery_slip_format')&&site.delivery_slip_format!=null;const beforeVal=beforeExplicit?String(site.delivery_slip_format||''):null;const afterVal=slipAction==='inherit'?null:(slipAction==='overwrite'?String(formSlip||''):beforeVal);if(beforeVal!==afterVal)parts.push('納品書 '+before+' → '+after)}if(barcodeAction!=='keep'){const before=currentSiteStoredLabel(site,customer,'barcode');const after=barcodeAction==='inherit'?'会社と同じ（'+formatBarcodeLayout(customer.barcodeLabelLayout??null)+'）':formatBarcodeLayout(formBarcode);const beforeExplicit=Object.prototype.hasOwnProperty.call(site,'barcode_label_layout')&&site.barcode_label_layout!=null;const beforeVal=beforeExplicit?JSON.stringify(site.barcode_label_layout):null;const afterVal=barcodeAction==='inherit'?null:(barcodeAction==='overwrite'?JSON.stringify(formBarcode??null):beforeVal);if(beforeVal!==afterVal)parts.push('バーコード '+before+' → '+after)}if(deliveryAction==='overwrite'){const before=currentSiteStoredLabel(site,customer,'delivery');const afterM=formMethod;const afterDays=bulkDeliveryDays(afterM,formDays);const after=deliverySummary({delivery_method:afterM,collection_days:afterDays});const beforeM=site.delivery_method||'';const beforeDays=bulkDeliveryDays(beforeM,site.collection_days||[]);if(beforeM!==afterM||beforeDays.join('')!==afterDays.join(''))parts.push('配送 '+before+' → '+after)}if(parts.length)diffs.push('・'+(site.name||site.id)+'：'+parts.join('、'))});if(!diffs.length)return notify('今の値と違いがないため、保存しません。');const msg='対象 '+sites.length+' 拠点のうち、値が変わるのは '+diffs.length+' 件です。\n\n'+diffs.slice(0,30).join('\n')+(diffs.length>30?'\n…他'+(diffs.length-30)+'件':'')+'\n\nこの内容で反映しますか？';if(!confirm(msg))return;const payload={action:'bulk_site_profile',customer_id:cid(),orgVersion:data.organizations?.version,siteIds,slipAction,barcodeAction,deliveryAction,confirmed:true};if(slipAction==='overwrite')payload.deliverySlipFormat=formSlip;if(barcodeAction==='overwrite')payload.barcodeLabelLayout=formBarcode;if(deliveryAction==='overwrite'){payload.deliveryMethod=formMethod;payload.collectionDays=formDays}try{$('#details-bulk-run').disabled=true;await api(payload);await loadSettings();renderSiteDetails();notify('拠点へ反映しました。')}catch(err){$('#details-error').textContent=err.message;notify(err.message)}finally{$('#details-bulk-run').disabled=false}}
function fillDetailsForm(node,customer){const isCompany=!node||node.kind==='company';$('#details-form').hidden=false;$('#details-form-title').textContent=isCompany?'会社の詳細':'拠点の詳細';$('#details-customer-code').value=customer?.customerCode||'';$('#details-customer-code').readOnly=!isCompany;$('#details-code-note').textContent=isCompany?'顧客コードは会社に1つです。一度付けたら自動では変えません。C0001 のような連番で、ほかの会社と重複できません。':'顧客コードは会社単位です。拠点では参照のみです。';$('#details-official-name').value=isCompany?(customer?.name||node?.name||''):(node?.official_name||node?.name||'');$('#details-kana').value=isCompany?(customer?.kana||node?.kana||''):(node?.kana||'');$('#details-postal-code').value=isCompany?(customer?.postalCode||node?.postal_code||''):(node?.postal_code||'');$('#details-address').value=isCompany?(customer?.address||node?.address||''):(node?.address||'');$('#details-phone').value=isCompany?(customer?.phone||node?.phone||''):(node?.phone||'');$('#details-fax').value=isCompany?(customer?.fax||node?.fax||''):(node?.fax||'');$('#details-contact').value=isCompany?(customer?.contact||node?.contact||''):(node?.contact||'');$('#details-email').value=isCompany?(customer?.email||node?.email||''):(node?.email||'');$('#details-memo').value=isCompany?(customer?.memo||node?.memo||''):(node?.memo||'');const extra=$('#details-company-extra');if(extra)extra.hidden=!isCompany;const siteProf=$('#details-site-profile');if(siteProf)siteProf.hidden=isCompany;if(isCompany){$('#details-counterparty-code').value=customer?.counterpartyCode||'';$('#details-slip-format').value=customer?.deliverySlipFormat||'';$('#details-slip-note').value=customer?.deliverySlipNote||'';const dest=companyPersonnel();const deliveryWrap=$('#details-company-delivery-wrap');if(deliveryWrap)deliveryWrap.hidden=!dest;if(!dest){$('#details-delivery-method').value='';document.querySelectorAll('#details-days-pop input').forEach(x=>{x.checked=false});syncDetailsDaysBtn()}if(dest){$('#details-delivery-method').value=node?.delivery_method||'';const days=node?.collection_days||[];document.querySelectorAll('#details-days-pop input').forEach(x=>{x.checked=days.includes(x.value)});syncDetailsDaysBtn();syncDetailsDaysEnabled()}detailsBarcodeLayout=customer?.barcodeLabelLayout??null;loadBarcodeLabelJs().then(()=>mountDetailsBarcodeLabel()).catch(()=>{});fillBulkSiteChecks();$('#details-bulk-slip-action').value='keep';$('#details-bulk-barcode-action').value='keep';$('#details-bulk-delivery-action').value='keep';syncBulkDeliveryFields()}else{fillSiteProfileForm(node,customer)}if(typeof fillDetailsDeliveryFlag==='function')fillDetailsDeliveryFlag(node);$('#details-error').textContent='';detailsDirty=false}
function openDetailsNode(id){const customer=detailsCustomer(),nodes=detailsNodes(),node=nodes.find(n=>n.id===id)||(id==='company'?nodes.find(n=>n.kind==='company'):null);if(!customer&&!node)return;detailsNodeId=node?.id||id;fillDetailsForm(node,customer);renderDetailsList()}
const DETAILS_FLAG_INHERIT='__inherit__';
let detailsFlagInitial=null,detailsFlagInherited=null;
function detailsFlags(){return data.deliveryFlags||null}
function canEditDetailsFlags(){const f=detailsFlags();return !!(f&&f.canEdit&&data.isAdmin&&!isCustomerFacingPreview())}
function detailsFactoryName(code){if(!code)return '我支店';const row=(detailsFlags()?.factories||[]).find(x=>x.auth_code===code);return row?.name||code}
function detailsFlagState(){const factory=$('#details-factory').value;return factory===DETAILS_FLAG_INHERIT?null:{factory_auth_code:factory,copy_flag:Number($('#details-copy-flag').value)===1?1:0}}
function syncDetailsCopyFlag(){const inherit=$('#details-factory').value===DETAILS_FLAG_INHERIT,flag=$('#details-copy-flag');if(inherit)flag.value=String(detailsFlagInherited?.copy_flag?1:0);flag.disabled=inherit||!canEditDetailsFlags()}
function fillDetailsDeliveryFlag(node){const box=$('#details-delivery-flag');if(!box)return;const f=detailsFlags();box.hidden=!f||!node;detailsFlagInitial=null;if(box.hidden)return;const key=String(cid()),isCompany=node.kind==='company',company=f.companies?.[key]||null,legacy=f.customers?.[key]||null,own=isCompany?company:(f.sites?.[key]?.[node.id]||null);detailsFlagInherited=isCompany?legacy:(company||legacy);const inheritedName=detailsFactoryName(detailsFlagInherited?.factory_auth_code||'');const inheritLabel=isCompany?(legacy?'未設定（'+inheritedName+'）':'未設定'):'会社と同じ（'+inheritedName+'）';const codes=(f.factories||[]).map(x=>x.auth_code);if(own?.factory_auth_code&&!codes.includes(own.factory_auth_code))codes.push(own.factory_auth_code);const select=$('#details-factory');select.innerHTML=`<option value="${DETAILS_FLAG_INHERIT}">${esc(inheritLabel)}</option><option value="">我支店</option>`+codes.map(code=>`<option value="${esc(code)}">${esc(detailsFactoryName(code))}</option>`).join('');select.value=own?(own.factory_auth_code||''):DETAILS_FLAG_INHERIT;select.disabled=!canEditDetailsFlags();$('#details-copy-flag').value=String(own?.copy_flag?1:0);syncDetailsCopyFlag();detailsFlagInitial=JSON.stringify(detailsFlagState())}
function readDetailsFactoryFile(file){return new Promise((resolve,reject)=>{const reader=new FileReader();reader.onerror=()=>reject(Error('取り込むファイルを確認してください。'));if(String(file.name||'').toLowerCase().endsWith('.xlsx')){reader.onload=()=>{const bytes=new Uint8Array(reader.result);let binary='';bytes.forEach(v=>{binary+=String.fromCharCode(v)});resolve({xlsx_base64:btoa(binary),filename:file.name})};reader.readAsArrayBuffer(file);return}reader.onload=()=>resolve({csv:String(reader.result||''),filename:file.name});reader.readAsText(file)})}
async function importDetailsFactory(){if(!canEditDetailsFlags())return;const input=$('#details-factory-import-file'),button=$('#details-factory-import-run'),file=input.files?.[0];if(!file)return notify('取り込むファイルを確認してください。');if(!leaveDetails())return;button.disabled=true;try{await api(await readDetailsFactoryFile(file),'/api/cleaning-sort/customer-delivery-flags');input.value='';detailsDirty=false;await loadSettings();renderSiteDetails();notify('取り込みました。')}catch(err){notify(err.message)}finally{button.disabled=false}}
function bindDetailsDeliveryFlag(){$('#details-factory')?.addEventListener('change',syncDetailsCopyFlag);$('#details-factory-import-run')?.addEventListener('click',importDetailsFactory)}
function clearDetailsForm(){const form=$('#details-form');if(!form)return;form.reset();form.hidden=true;$('#details-factory').innerHTML='';$('#details-delivery-flag').hidden=true;detailsFlagInitial=null;detailsBarcodeLayout=null;clearBarcodeMountHost($('#details-barcode-label'));clearBarcodeMountHost($('#details-site-barcode-label'));syncDetailsDaysBtn();syncSiteDaysBtn();$('#details-error').textContent='';detailsDirty=false}
function renderSiteDetails(){ensureDetailsPage();bindDetailsPage();loadCollectionDaysImportJs().catch(()=>{});$('#details-factory-import').hidden=!canEditDetailsFlags();renderDetailsList();fillBulkSiteChecks();const nodes=detailsNodes();if(!detailsNodeId||!nodes.some(n=>n.id===detailsNodeId))detailsNodeId=nodes.find(n=>n.kind==='company')?.id||nodes[0]?.id||null;if(detailsNodeId)openDetailsNode(detailsNodeId);else clearDetailsForm()}
function switchSiteDetailsCustomer(){detailsNodeId=null;detailsDirty=false;renderSiteDetails()}
async function saveSiteDetails(){const customer=detailsCustomer(),nodes=detailsNodes(),node=nodes.find(n=>n.id===detailsNodeId);if(!customer||!node)return notify('先に組織構成で会社を登録してください。');$('#details-error').textContent='';const payload={action:'save_site_details',customer_id:cid(),node_id:node.id,orgVersion:data.organizations?.version,customerUpdatedAt:customer.updatedAt,customerCode:$('#details-customer-code').value,officialName:$('#details-official-name').value,kana:$('#details-kana').value,postalCode:$('#details-postal-code').value,address:$('#details-address').value,phone:$('#details-phone').value,fax:$('#details-fax').value,contact:$('#details-contact').value,email:$('#details-email').value,memo:$('#details-memo').value};if(node.kind==='company'){payload.counterpartyCode=$('#details-counterparty-code').value;payload.deliverySlipFormat=$('#details-slip-format').value;payload.deliverySlipNote=$('#details-slip-note').value;payload.barcodeLabelLayout=detailsBarcodeLayout;if(companyPersonnel()){payload.deliveryMethod=$('#details-delivery-method').value;payload.collectionDays=$('#details-delivery-method').value==='自社集配'?[...document.querySelectorAll('#details-days-pop input:checked')].map(x=>x.value):[]}}else{delete payload.customerCode;payload.deliverySlipFormatSource=$('#details-slip-source').value||'company';payload.barcodeLabelLayoutSource=$('#details-barcode-source').value||'company';if(payload.deliverySlipFormatSource==='custom')payload.deliverySlipFormat=$('#details-site-slip-format').value;if(payload.barcodeLabelLayoutSource==='custom')payload.barcodeLabelLayout=detailsBarcodeLayout;payload.deliveryMethod=$('#details-site-delivery-method').value;payload.collectionDays=$('#details-site-delivery-method').value==='自社集配'?[...document.querySelectorAll('#details-site-days-pop input:checked')].map(x=>x.value):[]}if(typeof detailsFlagInitial!=='undefined'&&detailsFlagInitial!==null&&canEditDetailsFlags()){const flag=detailsFlagState();if(JSON.stringify(flag)!==detailsFlagInitial)payload.deliveryFlag=flag}try{$('#details-save').disabled=true;const result=await api(payload);if(result.customer){const cur=(data.customers||[]).find(c=>c.id===result.customer.id);if(cur)Object.assign(cur,result.customer)}if(result.nodes&&data.organizations){for(const n of result.nodes){const cur=data.organizations.nodes.find(x=>x.id===n.id);if(cur)Object.assign(cur,n);else if(n.kind==='site'||n.kind==='company'){/* refreshed below */}}if(result.orgVersion!=null)data.organizations.version=result.orgVersion}detailsDirty=false;await loadSettings();renderSiteDetails();notify('拠点の詳細を保存しました。')}catch(err){$('#details-error').textContent=err.message;notify(err.message)}finally{$('#details-save').disabled=false}}
window.SiteDetails={render:renderSiteDetails,canLeave:leaveDetails};

function placeWebPageSaveBar(){const save=$('#web-page-save'),editors=$('#web-page-editors');if(!save||!editors)return;const bar=save.closest('.publish-bar');if(!bar)return;editors.after(bar);save.textContent='利用者の設定を保存';const hint=bar.querySelector('p');if(hint)hint.textContent='適用した利用者の範囲・依頼可否をまとめて保存します。「保存済みを再読込」で未保存の変更を取り消します。表示名・写真は各行の保存ボタンですぐ保存されます。'}
ensureHemFields();ensureDetailsPage();ensureFeesPage();
initializeSharedShell();placeWebPageSaveBar();loadWebRequestExtras();
function loadWebRequestExtras(){if(document.getElementById('web-request-extras-js'))return;const sc=document.createElement('script');sc.id='web-request-extras-js';sc.src='/web-request-extras.js?v=20261231_sidebar_ui';sc.onload=()=>{renderCart();renderRecords();renderWebPublication()};document.head.appendChild(sc)}
$('#back').onclick=()=>$('#confirm').close();$('#send').onclick=()=>{if(data.previewCanRequest===false)return notify('この利用者は閲覧のみです。');if(!dep()||cart.some(x=>!x.manual&&!products.some(p=>p.id===x.id)))return notify('部署・制服の設定が変わりました。画面を再読み込みして選び直してください。');if(!assertDesiredDelivery())return;const keepNext=!!$('#continue-next-person')?.checked;const keepDelivery=$('#delivery')?.value||'';const keepReqType=$('#request-type')?.value||'';const keepReturnOld=isSizeExchange()?($('#return-old')?.value||''):'';const sentWearer=$('#wearer')?.value||'';const r={department:$('#department').selectedOptions[0]?.textContent||'',customerId:Number($('#customer').value),requesterAccountId:data.previewAccountId||null,requestPageId:data.previewPageId||null,previewCustomerId:data.previewCustomerId||null,requesterName:data.previewAccountName||data.previewCustomerName||'',nodeId:$('#scope-select').value||null,organizationPath:window.WebRequestOrganization?.customerPath(cid())||'',contract:orderContractName(),requestType:keepReqType,departmentId:$('#department').value,wearer:sentWearer,wearerGender:'',delivery:keepDelivery,returnOld:keepReturnOld,notes:$('#notes').value,items:cart.map(x=>({...x}))};const send=$('#send');send.disabled=true;api({action:'create',request:r},'/api/web-request/requests').then(async saved=>{cart=[];renderCart();$('#confirm').close();if(keepNext){if($('#wearer'))$('#wearer').value='';if($('#notes'))$('#notes').value='';if($('#delivery')&&keepDelivery)$('#delivery').value=keepDelivery;if($('#request-type')&&keepReqType)$('#request-type').value=keepReqType;if($('#return-old')&&keepReturnOld)$('#return-old').value=keepReturnOld;syncExchangeFields();await loadRequests();$('#wearer')?.focus();notify(`${sentWearer?sentWearer+'様の':''}依頼を送信しました（${saved.id}）。続けて次の人を入力できます。`)}else{$('#request-form').reset();syncExchangeFields();await loadRequests();tab('history');notify(`依頼を送信しました（${saved.id}）。`)}}).catch(e=>notify(e.message)).finally(()=>send.disabled=false)};renderCart();renderRecords();loadRequests();document.querySelector('#order .uniform-examples')?.remove();
// Request screen layout: internal check panel (company/category/customer/store) above the hero; customer area below it.
var orderLayoutReady=false;
// Request screen: カテゴリ narrows the 拠点 list of the chosen company/customer (only when the category belongs to it).
function orderCategory(){const id=!sharedPage&&mode==='order'?$('#org-region-filter')?.value:'',node=(data.organizations?.nodes||[]).find(n=>n.id===id&&n.kind==='region');return node&&node.customer_id===cid()?node:null}
function inOrderCategory(n){const region=orderCategory();if(!region)return true;const byId=new Map((data.organizations?.nodes||[]).map(x=>[x.id,x]));for(let x=n;x;x=byId.get(x.parent_id))if(x.id===region.id)return true;return false}
function setupOrderLayout(){if(sharedPage||orderLayoutReady)return;orderLayoutReady=true;const ctx=document.querySelector('section.context'),hero=document.querySelector('.hero');if(!ctx||!hero)return;
 const internal=document.createElement('section');internal.id='internal-scope';internal.className='request-record internal-scope';internal.setAttribute('aria-label','社内確認用');internal.innerHTML='<div class="internal-scope-head"><strong>社内確認用：表示する顧客・店舗</strong><small>お客さまには表示されません</small></div><div class="internal-scope-fields"></div>';
 const fields=internal.querySelector('.internal-scope-fields');[ctx.querySelector('.customer-picker'),$('#org-company-filter').closest('label'),$('#org-region-filter').closest('label'),$('#scope-select-field')].forEach(x=>x&&fields.append(x));
 hero.before(internal);const pickerLabel=internal.querySelector('.customer-picker>label');if(pickerLabel)pickerLabel.textContent='会社・顧客';$('#customer-search').placeholder='会社名・顧客名で検索';$('#org-company-filter').closest('label').classList.add('internal-company-filter');
 $('#org-region-filter').addEventListener('change',()=>{if(mode!=='order'||sharedPage)return;scopeOptions();renderDepartments()});const banner=$('#scope-preview-banner');if(banner)internal.before(banner);
 ctx.classList.add('customer-request');const head=document.createElement('div');head.className='customer-request-head';head.innerHTML='<strong id="customer-scope-name"></strong>';ctx.prepend(head);const label=document.createElement('div');label.className='customer-request-label';label.innerHTML='<span class="eyebrow">ご依頼内容の選択</span>';($('#request-type-field')||head).before(label)}

function ensureCustomerFeeButton(){if(!isCustomerFacingPreview()){const b=$('#customer-cleaning-fees-open');if(b)b.hidden=true;return}let btn=$('#customer-cleaning-fees-open');if(!btn){btn=document.createElement('button');btn.type='button';btn.id='customer-cleaning-fees-open';btn.textContent='料金表';btn.className='quiet';const host=$('#request-header')||$('#order-panel')||$('#order')||document.querySelector('main')||document.body;const bar=document.createElement('div');bar.className='customer-fee-actions';bar.append(btn);if($('#request-header'))$('#request-header').append(bar);else host.prepend(bar);btn.onclick=()=>openCustomerFeeDialog()}btn.hidden=false}
async function openCustomerFeeDialog(){let box=$('#customer-cleaning-fees-dialog');if(!box){box=document.createElement('dialog');box.id='customer-cleaning-fees-dialog';box.innerHTML='<h2>クリーニング料金表</h2><div id="customer-cleaning-fees-body"></div><div class="dialog-actions"><button type="button" id="customer-cleaning-fees-close">閉じる</button></div>';document.body.append(box);$('#customer-cleaning-fees-close').onclick=()=>box.close()}const body=$('#customer-cleaning-fees-body');body.textContent='読み込み中…';box.showModal();try{const payload={action:'cleaning_fees_customer'};if(data.previewCustomerId)payload.preview_customer=data.previewCustomerId;if(data.previewAccountId)payload.account_id=data.previewAccountId;if(data.previewPageId)payload.page_id=data.previewPageId;const scope=$('#scope-select')?.value;if(scope)payload.node_id=scope;const r=await api(payload);if(r.paused){body.innerHTML='<p>ただいま受付を停止しています。参考として料金を表示します。</p>'}else body.innerHTML='';const rows=r.rows||[];body.innerHTML=(body.innerHTML||'')+(rows.length?'<table class="cleaning-fee-table"><thead><tr><th>部署</th><th>契約</th><th>取引区分</th><th>商品</th><th>料金</th></tr></thead><tbody>'+rows.map(x=>`<tr><td>${esc(x.department_name||'')}</td><td>${esc(x.contract_name||'')}</td><td>${esc(x.service_type||'')}</td><td>${esc(x.product_label||'')}</td><td>${esc(x.cleaning_fee_label||formatCleaningFee(x.cleaning_fee))}</td></tr>`).join('')+'</tbody></table>':'<p class="small">表示できる料金はありません。</p>')}catch(e){body.textContent=e.message}}

function syncOrderLayout(){if(sharedPage||!orderLayoutReady)return;{const sel=$('#org-region-filter'),nodes=data.organizations?.nodes||[];[...sel.options].forEach(o=>{const n=nodes.find(x=>x.id===o.value);o.hidden=!!o.value&&!!n&&n.customer_id!==cid()});if(sel.value&&sel.selectedOptions[0]?.hidden)sel.value=''}const internal=$('#internal-scope'),ctx=document.querySelector('section.context'),preview=isCustomerFacingPreview();
 internal.hidden=ctx.hidden||preview;
 // In customer preview the internal panel is hidden; keep only the choices this customer actually has to make.
 const picker=document.querySelector('.customer-picker'),store=$('#scope-select-field'),fields=internal.querySelector('.internal-scope-fields'),head=ctx.querySelector('.customer-request-head');
 const needCustomer=preview&&(data.customers||[]).length>1,needStore=preview&&$('#scope-select').options.length>1;
 if(needCustomer)head.after(picker);else fields.prepend(picker);
 if(needStore)(needCustomer?picker:head).after(store);else fields.append(store);
 const customer=(data.customers||[]).find(c=>c.id===cid())?.name||'',site=$('#scope-select').selectedOptions[0]?.textContent||'';
 $('#customer-scope-name').textContent=customer?'ご依頼先：'+customer+(site&&$('#scope-select').value?' ／ '+site:''):'ご依頼先が選ばれていません';syncScopeCollectionDays()}
// ご依頼先の下に集配曜日（自社集配で曜日が登録されている店舗だけ）。納品希望日の集配日案内と同じ resolveDelivery を使う。
function scopeCollectionDaysText(){if(!$('#scope-select')?.value)return '';const d=resolveDelivery(selectedOrgNode());return d.days.length?'集配曜日：'+d.days.join('・'):''}
function syncScopeCollectionDays(){const name=$('#customer-scope-name');if(!name)return;let el=$('#customer-scope-days');const text=scopeCollectionDaysText();if(!el){el=document.createElement('div');el.id='customer-scope-days';el.className='customer-scope-days';name.after(el)}el.textContent=text;el.hidden=!text}
setupOrderLayout();
(()=>{const q=new URLSearchParams(location.search),previewAccount=Number(q.get('preview_account'))||null,previewPage=q.get('preview_page')||null,previewCustomer=Number(q.get('preview_customer'))||null;loadSettings(previewAccount,previewPage,previewCustomer).then(async()=>{if(sharedPage)await loadDirectoryCustomers();const customer=Number(q.get('customer_id'));if(data.customers.some(c=>c.id===customer))chooseCustomer(customer);else if(!sharedPage&&!previewAccount&&!previewPage&&!previewCustomer){const preferred=defaultOrderCustomer();if(preferred)chooseCustomer(preferred)}if(!(previewAccount||previewPage||previewCustomer))tab(q.get('page')||(sharedPage?'customers':'order'),false);const node=q.get('node_id');if(node&&[...$('#scope-select').options].some(o=>o.value===node)){$('#scope-select').value=node;$('#scope-select').onchange()}const department=q.get('department_id');if(department&&[...$('#department').options].some(o=>o.value===department)){$('#department').value=department;renderContracts()}const key=q.get('contract_key');if(key&&[...$('#contract').options].some(o=>o.value===key)){$('#contract').value=key;changeContract()}syncSharedLink();document.documentElement.removeAttribute('data-customer-contracts')}).catch(e=>{notify(e.message);$('#products').textContent=e.message;document.documentElement.removeAttribute('data-customer-contracts')});})();

async function api(body,url='/api/web-request/settings'){const r=await fetch(url,body?{method:'POST',headers:{'Content-Type':'application/json','X-Desk-Request':'1'},body:JSON.stringify(body)}:{});const result=await r.json();if(!r.ok)throw Error(result.error||'読み込みに失敗しました。');return result}
const clone=x=>JSON.parse(JSON.stringify(x)),cid=()=>Number($('#customer').value),baseProfile=()=>data.profiles.find(x=>x.customer_id===cid()),profile=()=>sharedPage&&(mode==='settings'||mode==='fees')?(data.departmentLibraries?.find(x=>x.customer_id===cid())||baseProfile()):data.scopeProfiles?.find(x=>x.customer_id===cid()&&x.node_id===$('#scope-select').value)||baseProfile(),uid=()=>crypto.randomUUID?.()||('item-'+Date.now().toString(36)+'-'+Array.from(crypto.getRandomValues(new Uint32Array(3)),x=>x.toString(36)).join('-'));
let deptPanel=null,deptRenaming=null,deptAdding=false,contractClipboard=null,pasteTarget=null,dragContract=null,selectedContractCard=null,companyContractEdit=false;
function usesCompanyContracts(cfg){return Array.isArray(cfg?.company_contracts)}
function uniformIdentity(u){if(!u||typeof u!=='object')return null;const hid=u.customer_product_id;if(hid!=null&&hid!==''&&hid!==0)return 'hid:'+hid;return 'name:'+String(u.display_name||'').trim().toLowerCase()}
function qtyKey(v){if(v==null||v==='')return '';const n=Number(v);return Number.isFinite(n)?String(n):String(v)}
function uniformContentKey(u){const ident=uniformIdentity(u);return ident?ident+':'+qtyKey(u.default_qty):null}
function contractContentKey(k){const uniforms=(k?.uniforms||[]).map(uniformContentKey).filter(Boolean).sort();return [String(k?.name||'').trim(),String(k?.service_type||'レンタル'),String(k?.kind||''),qtyKey(k?.default_qty),uniforms.join('\0')].join('\n')}
function mergeContractFees(target,source){const kept=new Map();(target.uniforms||[]).forEach(u=>{const key=uniformIdentity(u);if(key)kept.set(key,u)});(source.uniforms||[]).forEach(u=>{if(!u||!('cleaning_fee' in u))return;const row=kept.get(uniformIdentity(u));if(row&&!('cleaning_fee' in row))row.cleaning_fee=u.cleaning_fee})}
function needsLegacyPromote(cfg){const companyIds=new Set((cfg.company_contracts||[]).filter(k=>k&&k.id).map(k=>String(k.id)));return (cfg.departments||[]).some(d=>{const contracts=(d.contracts||[]).filter(k=>k&&typeof k==='object');if(!contracts.length)return false;if(!Array.isArray(d.contract_ids)||!d.contract_ids.length)return true;return contracts.some(k=>!companyIds.has(String(k.id||'')))})}
function promoteLegacyContracts(cfg,idMap){if(!usesCompanyContracts(cfg))return cfg;if(!needsLegacyPromote(cfg)){(cfg.departments||[]).forEach(d=>{if(!Array.isArray(d.contract_ids))d.contract_ids=[]});return cfg}const usedIds=new Set(),usedUniformIds=new Set(),byContent=new Map(),byId=new Map(),company=[];const takeIds=k=>{let kid=String(k.id||'').trim();if(!kid||usedIds.has(kid)){kid=uid();k.id=kid}usedIds.add(kid);(k.uniforms||[]).forEach(u=>{if(!u||typeof u!=='object')return;let id=String(u.id||'').trim();if(!id||usedUniformIds.has(id)){id=uid();u.id=id}usedUniformIds.add(id)});return kid};const remember=k=>{byId.set(String(k.id),k);const key=contractContentKey(k);if(!byContent.has(key))byContent.set(key,k)};(cfg.company_contracts||[]).forEach(k=>{if(!k||typeof k!=='object')return;const row=clone(k);takeIds(row);remember(row);company.push(row)});(cfg.departments||[]).forEach(d=>{const refs=[],seen=new Set();(Array.isArray(d.contract_ids)?d.contract_ids:[]).forEach(id=>{const kid=String(id||'').trim();if(byId.has(kid)&&!seen.has(kid)){refs.push(kid);seen.add(kid)}});(d.contracts||[]).forEach(k=>{if(!k||typeof k!=='object')return;const existing=byContent.get(contractContentKey(k));let kid;if(existing){mergeContractFees(existing,k);kid=String(existing.id);if(idMap&&k.id&&String(k.id)!==kid)idMap[k.id]=kid}else{const row=clone(k);const oldId=row.id;kid=takeIds(row);remember(row);company.push(row);if(idMap&&oldId&&String(oldId)!==kid)idMap[oldId]=kid}if(!seen.has(kid)){refs.push(kid);seen.add(kid)}});d.contract_ids=refs;d.contracts=[]});cfg.company_contracts=company;return cfg}
function ensureCompanyContracts(){if(!draft)return;if(!Array.isArray(draft.company_contracts))draft.company_contracts=[];const idMap={};promoteLegacyContracts(draft,idMap);(draft.departments||[]).forEach(d=>{if(!Array.isArray(d.contracts))d.contracts=[]});expandCompanyContracts(draft);const current=$('#contract')?.value;if(current&&idMap[current])$('#contract').value=idMap[current]}
function expandCompanyContracts(cfg){if(!usesCompanyContracts(cfg))return cfg;const byId=new Map((cfg.company_contracts||[]).map(k=>[k.id,k]));(cfg.departments||[]).forEach(d=>{if(!Array.isArray(d.contract_ids)&&Array.isArray(d.contracts)&&d.contracts.length)return;const ids=Array.isArray(d.contract_ids)?d.contract_ids.filter((id,i,a)=>id&&a.indexOf(id)===i&&byId.has(id)):[];d.contract_ids=ids;d.contracts=ids.map(id=>clone(byId.get(id)))});return cfg}
function companyContractMode(){return !!(sharedPage&&usesCompanyContracts(draft))}
function collapseCompanyContracts(cfg){if(!usesCompanyContracts(cfg))return cfg;promoteLegacyContracts(cfg);const known=new Set((cfg.company_contracts||[]).map(k=>k.id));(cfg.departments||[]).forEach(d=>{const ids=(Array.isArray(d.contract_ids)?d.contract_ids:(d.contracts||[]).map(k=>k.id)).filter((id,i,a)=>id&&known.has(id)&&a.indexOf(id)===i);d.contract_ids=ids;d.contracts=[]});return cfg}
function hasLegacyDepartmentContracts(cfg){return (cfg?.departments||[]).some(d=>(d.contracts||[]).length)}
function needsLegacyCompanyMergeConfirm(){if(!sharedPage||!draft)return false;const stored=profile()?.draft;if(usesCompanyContracts(stored))return false;if(!hasLegacyDepartmentContracts(stored)&&!hasLegacyDepartmentContracts(draft))return false;return usesCompanyContracts(draft)||(typeof companyContractEdit!=='undefined'&&companyContractEdit)||pendingEditors.has('contract-form')}
function companyContractById(id){return (draft?.company_contracts||[]).find(k=>k.id===id)}
function assignContractToDepartment(did,kid){if(!draft||!kid)return false;ensureCompanyContracts();const target=draft.departments.find(d=>d.id===did);if(!target||!companyContractById(kid))return false;if(!target.contract_ids.includes(kid))target.contract_ids.push(kid);expandCompanyContracts(draft);return true}
function renderRegisteredContracts(){
 if(!sharedPage)return;if(draft)expandCompanyContracts(draft);const rows=draft?.departments||[],locked=inherited()||!draft||busy,dragLocked=inherited()||!draft;// 保存中(busy)に描いてもドラッグ可を残す（ドラッグ開始時に busy を確認する）
 const head=d=>deptRenaming===d.id?`<div class="dept-head dept-rename"><input class="dept-rename-input" value="${esc(d.name)}" maxlength="80" aria-label="部署名"><button type="button" data-dept-rename-ok="${esc(d.id)}" class="primary">保存</button><button type="button" data-dept-rename-cancel>取消</button></div>`:`<div class="dept-head"><button type="button" class="department-drag-handle" draggable="${!dragLocked}" data-dept-reorder="${esc(d.id)}" title="ドラッグして部署の順番を変更" aria-label="${esc(d.name)}を並べ替え" ${locked?'disabled':''}>⠿</button><strong>${esc(d.name)}</strong><button type="button" class="dept-mut dept-icon" data-dept-rename="${esc(d.id)}" title="部署名を変更" aria-label="${esc(d.name)}の部署名を変更" ${locked?'disabled':''}>✎</button></div>`;
 const line=(d,k)=>`<li><button type="button" class="dept-contract ${d.id===$('#department').value&&k.id===$('#contract').value&&deptPanel==='edit'?'selected':''} ${k.active?'':'inactive'}" data-dept-open="${esc(d.id)}" data-dept-contract="${esc(k.id)}" draggable="${!dragLocked}"><b>${esc(k.name)}</b><small>${esc(['CL','クリーニングのみ'].includes(k.service_type)?'CL（販売）':k.service_type||'レンタル')} ／ 制服${(k.uniforms||[]).length}種類${k.active?'':' ／ 停止中'}</small></button></li>`;
 const companyRows=draft?.company_contracts||[];
 const companyLine=k=>`<li><button type="button" class="dept-contract ${companyContractEdit&&k.id===$('#contract').value&&deptPanel==='edit'?'selected':''} ${k.active?'':'inactive'}" data-company-contract="${esc(k.id)}" draggable="${!dragLocked}"><b>${esc(k.name)}</b><small>${esc(['CL','クリーニングのみ'].includes(k.service_type)?'CL（販売）':k.service_type||'レンタル')} ／ 制服${(k.uniforms||[]).length}種類${k.active?'':' ／ 停止中'}</small></button></li>`;
 $('#registered-contracts').innerHTML='<div class="section-title"><h4>部署・契約の作成・編集</h4></div><p class="small fees-tab-link"><button type="button" id="goto-fees">料金・CLへ</button></p><label class="check"><input type="checkbox" id="site-no-department"> 部署なしの契約も作成する（割り当て先へ直接登録）</label><div class="dept-grid">'+rows.map(d=>`<section class="dept-card ${d.id===$('#department').value&&deptPanel&&!companyContractEdit?'selected':''}" data-dept="${esc(d.id)}" tabindex="0" aria-label="${esc(d.name)}">${d.no_department?'<div class="dept-head"><strong>部署なしの契約</strong></div>':head(d)}<ul class="dept-contracts">${(d.contracts||[]).length?(d.contracts||[]).map(k=>line(d,k)).join(''):'<li class="dept-empty">契約なし</li>'}</ul></section>`).join('')+(deptAdding?`<section class="dept-card dept-new"><div class="dept-head dept-rename"><input class="dept-new-input" maxlength="80" placeholder="部署名" aria-label="追加する部署名"><button type="button" class="primary" data-dept-add-ok>追加</button><button type="button" data-dept-add-cancel>取消</button></div></section>`:`<button type="button" class="dept-card dept-new dept-mut" data-dept-add ${locked?'disabled':''}>＋部署</button>`)+'</div><section class="company-contracts" id="company-contracts"><div class="section-title"><h4>会社の契約</h4><button type="button" class="dept-mut" data-company-new-contract '+(locked?'disabled':'')+'>＋契約</button></div><ul class="dept-contracts company-contract-list">'+(companyRows.length?companyRows.map(companyLine).join(''):'<li class="dept-empty">契約なし</li>')+'</ul></section>'+(rows.length?'':'<p class="small">部署はまだありません。「＋部署」から登録してください。</p>');
 if(deptPanel==='edit'&&!contract()||deptPanel==='new'&&sharedPage&&!companyContractEdit&&!usesCompanyContracts(draft)&&!dep())deptPanel=null;
 if($('#new-contract-products'))$('#new-contract-products').hidden=deptPanel!=='new';const noDept=rows.some(d=>d.no_department);$('#site-no-department').checked=noDept;$('#site-no-department').disabled=locked;const settings=$('#settings');settings.classList.toggle('dept-panel-open',!!deptPanel);settings.classList.toggle('dept-panel-new',deptPanel==='new');settings.classList.toggle('dept-panel-edit',deptPanel==='edit');
 $('#dept-panel-title').textContent=deptPanel==='new'?(companyContractEdit||sharedPage?'会社の契約を追加':'契約を追加：'+(dep()?.name||'')):deptPanel==='edit'?'契約と制服を編集：'+(companyContractEdit?'会社の契約 ／ ':'')+(dep()?.name&&!companyContractEdit?dep().name+' ／ ':'')+(contract()?.name||''):'';
 $('#contract-editing-label').textContent=companyContractEdit||sharedPage?(contract()?'編集対象：会社の契約 ／ '+contract().name:'会社の契約'):(dep()?'編集対象：'+dep().name+(contract()?' ／ '+contract().name:' ／ 契約未登録'):'');
 const input=$('#registered-contracts .dept-rename-input,#registered-contracts .dept-new-input');if(input&&document.activeElement!==input){input.focus();input.select?.()}
}
$('#registered-contracts').addEventListener('change',e=>{if(e.target.id!=='site-no-department')return;e.stopPropagation();if(deptLockedNotice())return;const rows=draft.departments;if(e.target.checked){rows.push({id:uid(),name:'部署なし',no_department:true,contracts:[],contract_ids:[]})}else{const direct=rows.find(d=>d.no_department);if((direct?.contract_ids||direct?.contracts||[]).length){notify('直接登録した契約があります。契約を削除してから切り替えてください。');renderRegisteredContracts();return}draft.departments=rows.filter(d=>!d.no_department)}touch();renderDepartments();renderRegisteredContracts()});
const encodeExcel=async file=>{if(!file)throw Error('必要なExcelファイルを選択してください。');if(file.size>8000000)throw Error('Excelは1ファイル8MB以下で選択してください。');const bytes=new Uint8Array(await file.arrayBuffer());let raw='';for(let i=0;i<bytes.length;i+=32768)raw+=String.fromCharCode(...bytes.subarray(i,i+32768));return btoa(raw)};
// 顧客Excelからは部署名だけを取り込む（同じ名前は1行）。拠点への割り当ては右の「部署を割り当て」で行う。
// 顧客Excelから、登録済みの部署だけを各店舗に割り当てる（部署は作らない・今の割り当ては残す）。
async function importDepartmentAssignments(encoded,source='customer'){
 if(busy||!draft)return;if(changed||pendingEditors.size)return notify('編集中の部署・契約を先に保存してから取り込んでください。');
 const companyId=cid(),company=data.customers.find(c=>c.id===companyId),nodes=registrationNodes();
 let dlg=$('#department-import-dialog');if(!dlg){dlg=document.createElement('dialog');dlg.id='department-import-dialog';document.body.append(dlg)}
 const preview=async raw=>{busy=true;try{
  const plan=await api(Object.assign({action:'department_assignment_import_preview',customer_id:companyId,assign_only:true},typeof raw==='string'?{file:raw}:raw));const contract=plan.source==='contract',unit=contract?'人':'行';
  const options=selected=>'<option value="">登録先を選択</option>'+nodes.map(n=>`<option value="${esc(n.id)}" ${n.id===selected?'selected':''}>${esc(n.name)}${n.office_code?'（'+esc(n.office_code)+'）':''}</option>`).join('');
  const unmatched=plan.rows.filter(r=>!r.matched).length,loose=plan.rows.filter(r=>r.loose).length,done=plan.rows.filter(r=>r.assigned).length;
  dlg.innerHTML='<h2>部署を店舗へ割り当て（確認）</h2><p>登録先：<strong>'+esc(company?.name||'')+'</strong> ／ '+(contract?'契約 ':'')+plan.source_rows+'行・削除対象を除外 '+plan.deleted+'行'+(contract?'・退社/異動を除外 '+plan.retired+'行':'')+(plan.unregistered?(contract?'・部署が決まらない行 '+plan.unregistered+'行（対象外：'+(plan.reasons||[]).slice(0,6).map(x=>esc(x[0])+' '+x[1]+'行').join('、')+'）':'・未登録の部署の行 '+plan.unregistered+'行（対象外）'):'')+(plan.blank?'・部署名がない行 '+plan.blank+'行':'')+'</p><p class="small">登録済みの部署だけを割り当てます（部署は新しく作りません。今の割り当ては残します）。'+(unmatched?'<strong>未一致 '+unmatched+'件</strong>は一番上にあります。登録先を選ぶとチェックが入り、同じ店の空の行にも同じ登録先が入ります。選んだ店は次回から自動で当てます。':'')+(loose?'「名前の一部が一致」'+loose+'件は登録先を確認してください。':'')+(done?'割当済み '+done+'件は取り込みません。':'')+'</p><div class="department-import-scroll"><table><thead><tr><th>取込</th><th>顧客コード・顧客名</th><th>登録先の拠点</th><th>部署</th><th>状態</th></tr></thead><tbody>'+(plan.rows.length?plan.rows.map((r,i)=>`<tr data-assign-row data-department="${esc(r.department_id)}" data-site="${esc(r.site_name)}" data-code="${esc(r.code)}" data-store="${esc(r.code.split('-').length>2?r.code.split('-').slice(0,-1).join('-'):'')}" data-auto="${esc(r.matched&&!r.loose?r.node_id:'')}"><td><input type="checkbox" data-import-checked ${r.assigned?'disabled':(r.selected?'checked':'')} aria-label="${i+1}件目を割り当てる"></td><td>${esc(r.code)}<small>${esc(r.customer||'（顧客マスタにありません）')} ／ ${r.count}${unit}</small></td><td><select data-import-target ${r.assigned?'disabled':''} aria-label="${i+1}件目の登録先">${options(r.node_id)}</select></td><td>${esc(r.name)}</td><td>${r.assigned?'割当済み':!r.matched?'<strong>未一致</strong><small>'+esc(r.note)+'</small>':esc(r.note)}</td></tr>`).join(''):'<tr><td colspan="5">割り当てる行がありません。先に部署を登録してください。</td></tr>')+'</tbody></table></div><div class="actions"><button type="button" id="department-import-all">登録先のある行をすべて選択</button><button type="button" id="department-import-none">選択を解除</button></div><p id="department-import-error" role="alert"></p><div class="dialog-actions"><button type="button" id="department-import-cancel">閉じる</button><button type="button" id="department-import-apply" class="primary">選択した行を割り当てる</button></div>';
  if(!dlg.open)dlg.showModal();
  $('#department-import-cancel').onclick=()=>dlg.close();
  const tick=tr=>{const box=tr.querySelector('[data-import-checked]');if(!box.disabled)box.checked=!!tr.querySelector('[data-import-target]').value};
  // 未一致の行で店を選ぶと、同じ店名（または同じ店コード）のまだ空の行にも同じ店を入れる。
  dlg.querySelectorAll('[data-assign-row] [data-import-target]').forEach(sel=>sel.onchange=()=>{const tr=sel.closest('tr');tick(tr);if(!sel.value)return;dlg.querySelectorAll('[data-assign-row]').forEach(o=>{const t=o.querySelector('[data-import-target]');if(o!==tr&&!t.disabled&&!t.value&&(tr.dataset.site&&o.dataset.site===tr.dataset.site||o.dataset.code===tr.dataset.code||tr.dataset.store&&o.dataset.store===tr.dataset.store)){t.value=sel.value;tick(o)}})});
  $('#department-import-all').onclick=()=>dlg.querySelectorAll('[data-assign-row]').forEach(r=>{const b=r.querySelector('[data-import-checked]');if(!b.disabled&&r.querySelector('[data-import-target]').value)b.checked=true});
  $('#department-import-none').onclick=()=>dlg.querySelectorAll('[data-import-checked]').forEach(b=>b.checked=false);
  $('#department-import-apply').onclick=async()=>{const rows=[...dlg.querySelectorAll('[data-assign-row]')].filter(r=>{const b=r.querySelector('[data-import-checked]');return b.checked&&!b.disabled}).map(r=>{const node_id=r.querySelector('[data-import-target]').value;return {node_id,department_id:r.dataset.department,site_name:r.dataset.site,code:r.dataset.code,remember:!!node_id&&node_id!==r.dataset.auto}});if(!rows.length||rows.some(r=>!r.node_id)){$('#department-import-error').textContent='割り当てる行を選び、登録先を選んでください。';return}
   const apply=$('#department-import-apply'),cancel=$('#department-import-cancel');apply.disabled=cancel.disabled=true;busy=true;
   try{data=await api({action:'department_assignment_import',customer_id:companyId,assign_only:true,version:plan.version,organization_version:plan.organization_version,target_versions:plan.target_versions,rows});draft=clone(profile().draft);changed=false;pendingEditors.clear();renderDepartments();window.dispatchEvent(new Event('web-request-data'));dlg.close();const r=data.departmentImportResult;notify(r.targets+'拠点に部署を'+r.assigned+'件割り当てました。'+(r.remembered?'選んだ店'+r.remembered+'件は次回から自動で当てます。':''))}
   catch(err){$('#department-import-error').textContent=err.message}finally{busy=false;apply.disabled=cancel.disabled=false;renderRegisteredContracts();applyInheritanceMode();renderContractDiagram()}};
 }catch(err){const e=$('#department-import-error');if(e)e.textContent=err.message;else notify(err.message)}finally{busy=false}};
 if(encoded)return preview(encoded);
 if(source==='contract'){
  dlg.innerHTML='<h2>部署を店舗へ割り当て（契約から）</h2><p>登録先：<strong>'+esc(company?.name||'')+'</strong></p><label>Excel(契約)<input type="file" id="import-contract-file" accept=".xlsx"></label><label>Excel(顧客マスタ)<input type="file" id="import-customer-file" accept=".xlsx"></label><p class="small">契約の「顧客コード」から顧客マスタで店を探し、契約の「部署名」が登録済みの部署ならその部署、違えば顧客名の部署（登録済みのときだけ）を、その店に割り当てます。削除・退社・異動の行は使いません。部署は新しく作りません。顧客マスタにないコードは一覧の上に出るので店を選んでください（次回から自動で当てます）。</p><p id="department-import-error" role="alert"></p><div class="dialog-actions"><button type="button" id="department-import-cancel">キャンセル</button><button type="button" id="department-import-preview" class="primary">内容を確認</button></div>';
  dlg.showModal();$('#department-import-cancel').onclick=()=>dlg.close();
  $('#department-import-preview').onclick=async()=>{const b=$('#department-import-preview');b.disabled=true;try{await preview({source:'contract',file:await encodeExcel($('#import-contract-file').files[0]),customer_file:await encodeExcel($('#import-customer-file').files[0])})}catch(err){$('#department-import-error').textContent=err.message}finally{b.disabled=false}};
  return;
 }
 dlg.innerHTML='<h2>部署を店舗へ割り当て</h2><p>登録先：<strong>'+esc(company?.name||'')+'</strong></p><label>Excel(顧客)<input type="file" id="import-customer-file" accept=".xlsx"></label><p class="small">「顧客名」の店名（最初の空白より前）から店舗を探し、空白より後ろの部署名が登録済みの部署なら、その店舗に割り当てます。登録されていない部署は割り当てません（先に「Excel(顧客)から取り込み」で使う部署を登録してください）。</p><p id="department-import-error" role="alert"></p><div class="dialog-actions"><button type="button" id="department-import-cancel">キャンセル</button><button type="button" id="department-import-preview" class="primary">内容を確認</button></div>';
 dlg.showModal();$('#department-import-cancel').onclick=()=>dlg.close();
 $('#department-import-preview').onclick=async()=>{const b=$('#department-import-preview');b.disabled=true;try{await preview(await encodeExcel($('#import-customer-file').files[0]))}catch(err){$('#department-import-error').textContent=err.message}finally{b.disabled=false}};
}
async function importDepartmentNames(){
 if(busy||!draft)return;if(changed||pendingEditors.size)return notify('編集中の部署・契約を先に保存してから取り込んでください。');
 const companyId=cid(),company=data.customers.find(c=>c.id===companyId);
 let dlg=$('#department-import-dialog');if(!dlg){dlg=document.createElement('dialog');dlg.id='department-import-dialog';document.body.append(dlg)}
 dlg.innerHTML='<h2>部署をExcelから取り込み</h2><p>登録先：<strong>'+esc(company?.name||'')+'</strong></p><label>Excel(顧客)<input type="file" id="import-customer-file" accept=".xlsx"></label><p class="small">「顧客名」の最初の空白より後ろ（例：「〇〇」の「管理」）を部署名として取り込みます。同じ部署名は1つにまとめます。拠点には割り当てません。取り込んだ部署は、右の「部署を割り当て」で拠点に割り当ててください。</p><p id="department-import-error" role="alert"></p><div class="dialog-actions"><button type="button" id="department-import-cancel">キャンセル</button><button type="button" id="department-import-preview" class="primary">内容を確認</button></div>';
 dlg.showModal();$('#department-import-cancel').onclick=()=>dlg.close();
 $('#department-import-preview').onclick=async()=>{const button=$('#department-import-preview');button.disabled=true;busy=true;try{
 const file=await encodeExcel($('#import-customer-file').files[0]);
 const plan=await api({action:'department_assignment_import_preview',customer_id:companyId,departments_only:true,file});
 dlg.innerHTML='<h2>部署の取り込みを確認</h2><p>登録先：<strong>'+esc(company?.name||'')+'</strong> ／ '+plan.source_rows+'行・削除対象を除外 '+plan.deleted+'行'+(plan.unresolved?'・部署名がない行 '+plan.unresolved+'行':'')+'</p><p class="small">取り込む部署にチェックし、部署名を確認してください。拠点には割り当てません。登録済みの部署は取り込みません。</p><div class="department-import-scroll"><table><thead><tr><th>取込</th><th>部署名</th><th>Excelの行数</th></tr></thead><tbody>'+(plan.rows.length?plan.rows.map((r,i)=>`<tr data-import-row><td><input type="checkbox" data-import-checked ${r.existing?'disabled':(r.selected?'checked':'')} aria-label="${i+1}件目を取り込む"></td><td><input data-import-name maxlength="80" value="${esc(r.name)}" ${r.existing?'disabled':''} aria-label="${i+1}件目の部署名">${r.existing?'<small>登録済み</small>':''}</td><td>${r.count}行<small>${esc((r.examples||[]).join('、'))}</small></td></tr>`).join(''):'<tr><td colspan="3">部署名が見つかりませんでした。</td></tr>')+'</tbody></table></div><div class="actions"><button type="button" id="department-import-all">未登録の部署をすべて選択</button><button type="button" id="department-import-none">選択を解除</button></div><p id="department-import-error" role="alert"></p><div class="dialog-actions"><button type="button" id="department-import-cancel">キャンセル</button><button type="button" id="department-import-apply" class="primary">選択した部署を取り込む</button></div>';
 $('#department-import-cancel').onclick=()=>dlg.close();
 $('#department-import-all').onclick=()=>dlg.querySelectorAll('[data-import-checked]:not(:disabled)').forEach(b=>b.checked=true);
 $('#department-import-none').onclick=()=>dlg.querySelectorAll('[data-import-checked]').forEach(b=>b.checked=false);
 $('#department-import-apply').onclick=async()=>{const rows=[...dlg.querySelectorAll('[data-import-row]')].filter(r=>{const b=r.querySelector('[data-import-checked]');return b.checked&&!b.disabled}).map(r=>({name:r.querySelector('[data-import-name]').value.trim()}));if(!rows.length||rows.some(r=>!r.name)){$('#department-import-error').textContent='取り込む部署を選び、部署名を入力してください。';return}
 const apply=$('#department-import-apply'),cancel=$('#department-import-cancel');apply.disabled=cancel.disabled=true;busy=true;
 try{data=await api({action:'department_assignment_import',customer_id:companyId,departments_only:true,version:plan.version,rows});draft=clone(profile().draft);changed=false;pendingEditors.clear();renderDepartments();window.dispatchEvent(new Event('web-request-data'));const r=data.departmentImportResult,msg='部署'+r.added+'件を登録しました'+(r.skipped?'（登録済み '+r.skipped+'件は除外）':'')+'。';notify(msg);dlg.innerHTML='<h2>部署を登録しました</h2><p>'+esc(msg)+'</p><p class="small">続けて同じExcelから、登録済みの部署を各店舗に割り当てられます。あとで右の「部署を割り当て」から手で割り当てることもできます。</p><div class="dialog-actions"><button type="button" id="department-import-cancel">閉じる</button><button type="button" id="department-import-next" class="primary">続けて店舗へ割り当てる</button></div>';$('#department-import-cancel').onclick=()=>dlg.close();$('#department-import-next').onclick=()=>importDepartmentAssignments(file)}
 catch(err){$('#department-import-error').textContent=err.message}finally{busy=false;apply.disabled=cancel.disabled=false;renderRegisteredContracts();applyInheritanceMode();renderContractDiagram()}};
 }catch(err){$('#department-import-error').textContent=err.message}finally{busy=false;button.disabled=false}};
}
async function importDepartments(source='customer'){
 if(source==='customer')return importDepartmentNames();
 if(busy||!draft)return;if(changed||pendingEditors.size)return notify('編集中の部署・契約を先に保存してから取り込んでください。');
 const companyId=cid(),company=data.customers.find(c=>c.id===companyId),nodes=registrationNodes();
 let dlg=$('#department-import-dialog');if(!dlg){dlg=document.createElement('dialog');dlg.id='department-import-dialog';document.body.append(dlg)}
 dlg.innerHTML='<h2>拠点・部署をExcelから取り込み</h2><p>登録先：<strong>'+esc(company?.name||'')+'</strong></p><label>Excel(顧客)<input type="file" id="import-customer-file" accept=".xlsx"></label>'+(source==='contract'?'<label>Excel(契約)<input type="file" id="import-contract-file" accept=".xlsx"></label>':'')+'<p class="small">顧客コードで照合し、登録先と部署を確認してまとめて保存します。既存の割り当て・契約・制服は保持します。</p><p id="department-import-error" role="alert"></p><div class="dialog-actions"><button type="button" id="department-import-cancel">キャンセル</button><button type="button" id="department-import-preview" class="primary">内容を確認</button></div>';
 dlg.showModal();$('#department-import-cancel').onclick=()=>dlg.close();
 const encode=encodeExcel;
 $('#department-import-preview').onclick=async()=>{const button=$('#department-import-preview');button.disabled=true;busy=true;try{
 const customerFile=await encode($('#import-customer-file').files[0]),contractFile=source==='contract'?await encode($('#import-contract-file').files[0]):null;
 const plan=await api({action:'department_assignment_import_preview',customer_id:companyId,source,file:contractFile||customerFile,customer_file:customerFile});
 const options=selected=>'<option value="">登録先を選択</option>'+nodes.map(n=>`<option value="${esc(n.id)}" ${n.id===selected?'selected':''}>${esc(n.name)}${n.office_code?'（'+esc(n.office_code)+'）':''}</option>`).join('');
 dlg.innerHTML='<h2>拠点・部署の取り込みを確認</h2><p>登録先：<strong>'+esc(company?.name||'')+'</strong> ／ '+plan.source_rows+'行・削除対象を除外 '+plan.deleted+'行</p><p class="small">取り込む行にチェックし、登録先と部署名を確認してください。登録済みの拠点だけに割り当てます。一致しない行は登録先を選んでください。同じ部署・割り当ては重複登録しません。</p><div class="department-import-scroll"><table><thead><tr><th>取込</th><th>顧客コード・顧客名</th><th>登録先の拠点・会社</th><th>部署名</th></tr></thead><tbody>'+plan.rows.map((r,i)=>`<tr data-import-row><td><input type="checkbox" data-import-checked ${r.selected?'checked':''} aria-label="${i+1}件目を取り込む"></td><td>${esc(r.code)}<small>${esc(r.customer||'顧客Excelで名前を特定できません')} ／ ${r.count}行</small><small>${esc(r.note)}</small></td><td><select data-import-target aria-label="${i+1}件目の登録先">${options(r.node_id)}</select></td><td><input data-import-name maxlength="80" value="${esc(r.name)}" aria-label="${i+1}件目の部署名"></td></tr>`).join('')+'</tbody></table></div><p id="department-import-error" role="alert"></p><div class="dialog-actions"><button type="button" id="department-import-cancel">キャンセル</button><button type="button" id="department-import-apply" class="primary">選択した拠点・部署を取り込む</button></div>';
 $('#department-import-cancel').onclick=()=>dlg.close();
 $('#department-import-apply').onclick=async()=>{const rows=[...dlg.querySelectorAll('[data-import-row]')].filter(r=>r.querySelector('[data-import-checked]').checked).map(r=>({node_id:r.querySelector('[data-import-target]').value,name:r.querySelector('[data-import-name]').value.trim()}));if(!rows.length||rows.some(r=>!r.node_id||!r.name)){$('#department-import-error').textContent='取り込む行を選び、登録先と部署名を入力してください。';return}
 const apply=$('#department-import-apply'),cancel=$('#department-import-cancel');apply.disabled=cancel.disabled=true;busy=true;
 try{data=await api({action:'department_assignment_import',customer_id:companyId,version:plan.version,organization_version:plan.organization_version,target_versions:plan.target_versions,rows});draft=clone(profile().draft);changed=false;pendingEditors.clear();renderDepartments();window.dispatchEvent(new Event('web-request-data'));dlg.close();notify('部署'+data.departmentImportResult.added+'件を追加し、'+data.departmentImportResult.assigned+'件の割り当てを保存しました。')}
 catch(err){$('#department-import-error').textContent=err.message}finally{busy=false;apply.disabled=cancel.disabled=false;renderRegisteredContracts();applyInheritanceMode();renderContractDiagram()}};
 }catch(err){$('#department-import-error').textContent=err.message}finally{busy=false;button.disabled=false}};
}

let draggedDepartment=null;
function clearDepartmentDrag(){draggedDepartment=null;document.querySelectorAll('.department-reorder-target').forEach(e=>e.classList.remove('department-reorder-target'))}
function departmentDropItem(e){return e.target.closest('#registered-contracts [data-dept]')}
document.addEventListener('dragstart',e=>{const handle=e.target.closest('[data-dept-reorder]');if(!handle)return;e.stopPropagation();if(busy||!draft||inherited()){e.preventDefault();return}draggedDepartment={id:handle.dataset.deptReorder,customer:cid()};e.dataTransfer.effectAllowed='move';e.dataTransfer.setData('text/plain','部署の並べ替え');},true);
document.addEventListener('dragover',e=>{if(!draggedDepartment)return;const item=departmentDropItem(e);if(!item)return;e.preventDefault();e.stopPropagation();e.dataTransfer.dropEffect='move';document.querySelectorAll('.department-reorder-target').forEach(x=>x.classList.remove('department-reorder-target'));item.classList.add('department-reorder-target')},true);
document.addEventListener('drop',e=>{if(!draggedDepartment)return;const item=departmentDropItem(e);e.stopPropagation();e.preventDefault();if(!item||busy||draggedDepartment.customer!==cid()||!draft){clearDepartmentDrag();return}const id=item.dataset.reorderItem||item.dataset.dept,source=draggedDepartment.id;if(source===id){clearDepartmentDrag();return}const rows=draft.departments,from=rows.findIndex(d=>d.id===source),target=rows.findIndex(d=>d.id===id);if(from<0||target<0){clearDepartmentDrag();return}const box=item.getBoundingClientRect(),after=item.dataset.reorderItem?e.clientY>box.top+box.height/2:e.clientX>box.left+box.width/2;const [moving]=rows.splice(from,1),index=rows.findIndex(d=>d.id===id);rows.splice(index+(after?1:0),0,moving);clearDepartmentDrag();touch();renderRegisteredContracts();renderDepartmentAssignment();notify('部署の順番を変更しました。最後に設定を保存してください。')},true);
document.addEventListener('dragend',()=>{if(draggedDepartment)clearDepartmentDrag()},true);
const pickedNew=new Set();
function stockLabel(h){const p=data.products.find(p=>p.id===h.product_id);return p?{p,text:`${p.code} ／ ${p.name}`,sub:`メーカー：${p.manufacturer||'未登録'} ／ ${p.color} ／ ${h.embroidery||'加工なし'} ／ サイズ：${p.sizes.join('・')||'未登録'}`}:null}
function renderNewContractProducts(){if(!$('#new-contract-product-options'))return;document.querySelectorAll('#new-contract-product-options input').forEach(x=>x.checked?pickedNew.add(x.value):pickedNew.delete(x.value));const term=$('#new-contract-search').value.normalize('NFKC').toLowerCase();const rows=data.handles.filter(h=>h.customer_id===cid()).flatMap(h=>{const l=stockLabel(h);if(!l||!`${l.p.code} ${l.p.name} ${l.p.manufacturer||''} ${l.p.color} ${h.embroidery}`.normalize('NFKC').toLowerCase().includes(term)&&!pickedNew.has(String(h.id)))return [];return [`<label class="contract-product-option"><input type="checkbox" value="${h.id}" ${pickedNew.has(String(h.id))?'checked':''}><span><strong>${esc(l.text)}</strong><small>${esc(l.sub)}</small></span></label>`]});$('#new-contract-product-options').innerHTML=rows.join('')||'<p>該当する商品がありません。在庫管理でこの顧客の取扱商品を登録してください。</p>';renderNewContractPicked()}
function renderNewContractPicked(){document.querySelectorAll('#new-contract-product-options input').forEach(x=>x.checked?pickedNew.add(x.value):pickedNew.delete(x.value));const items=[...pickedNew].map(id=>data.handles.find(h=>String(h.id)===id)).filter(Boolean);$('#new-contract-picked').innerHTML=items.length?'選択中（'+items.length+'件）：'+items.map(h=>`<span class="picked-chip">${esc((stockLabel(h)?.text||'')+' ／ '+(h.embroidery||'加工なし'))}<button type="button" data-unpick="${h.id}" aria-label="選択を外す">×</button></span>`).join(''):'まだ選んでいません。契約を追加した後でも選べます。'}
function deptLockedNotice(){if(!inherited()&&draft)return false;notify('登録先を選択してください。');return true}
function deptShowPanel(){requestAnimationFrame(()=>$('#dept-panel-head').scrollIntoView({block:'start',behavior:'smooth'}))}
function deptRename(id){const name=$('#registered-contracts .dept-rename-input')?.value.trim();if(!name)return notify('部署名を入力してください。');if(deptLockedNotice())return;if(deptPanel&&$('#department').value!==id){if(!discardEditor())return;deptPanel=null}deptRenaming=null;$('#department').value=id;$('#dept-name').value=name;$('#rename-dept').click();renderRegisteredContracts()}
function deptAdd(){const name=$('#registered-contracts .dept-new-input')?.value.trim();if(!name)return notify('部署名を入力してください。');if(deptLockedNotice())return;deptAdding=false;$('#dept-name').value=name;$('#dept-form').requestSubmit();renderRegisteredContracts()}
function copyDeptContract(did,kid){const k=sharedPage?(companyContractById(kid)||draft?.departments.find(d=>d.id===did)?.contracts.find(k=>k.id===kid)):draft?.departments.find(d=>d.id===did)?.contracts.find(k=>k.id===kid);if(!k)return;contractClipboard={customer:cid(),contract:clone(k),contract_id:k.id};contractMenu.hidden=true;notify('「'+k.name+'」をコピーしました。貼り付け先の部署を選んでください。')}
function pasteDeptContract(did){if(busy||deptLockedNotice()||!contractClipboard)return;if(contractClipboard.customer!==cid())return notify('同じ会社の部署に貼り付けてください。');const target=draft.departments.find(d=>d.id===did);if(!target)return;if(companyContractMode()){const kid=contractClipboard.contract_id||contractClipboard.contract?.id;if(!assignContractToDepartment(did,kid))return notify('会社の契約を選んでください。');pasteTarget=did;touch();renderRegisteredContracts();markPasteTarget(did);notify('「'+target.name+'」に契約を登録しました。最後に設定を保存してください。');return}const k=clone(contractClipboard.contract);if(target.contracts.some(x=>x.name===k.name))return notify('この部署には同じ名前の契約があります。契約名を確認してください。');k.id=uid();delete k._source;k.uniforms.forEach(u=>{u.id=uid();delete u._source});target.contracts.push(k);pasteTarget=did;touch();renderRegisteredContracts();markPasteTarget(did);notify('「'+target.name+'」に契約と制服を貼り付けました。最後に設定を保存してください。')}
function markContractSelection(){document.querySelectorAll('#registered-contracts [data-dept-contract],#registered-contracts [data-company-contract]').forEach(e=>e.classList.toggle('contract-picked',(e.dataset.deptContract||e.dataset.companyContract)===selectedContractCard))}
function deleteDeptContract(did,kid){if(busy||deptLockedNotice())return;const d=draft?.departments.find(d=>d.id===did),k=d?.contracts.find(k=>k.id===kid);if(!k)return;if(companyContractMode()){if(!confirm('「'+d.name+'」から「'+k.name+'」を外しますか？'))return;if(!discardEditor())return;d.contract_ids=(d.contract_ids||[]).filter(id=>id!==kid);expandCompanyContracts(draft);if($('#department').value===did&&$('#contract').value===kid){deptPanel=null;renderContracts();changeContract();}selectedContractCard=null;touch();renderRegisteredContracts();notify('部署から契約を外しました。最後に設定を保存してください。');return}if(!confirm('「'+d.name+' ／ '+k.name+'」と、この契約の制服設定を削除しますか？\n在庫の商品や他部署の契約は削除されません。'))return;if(!discardEditor())return;d.contracts=d.contracts.filter(x=>x.id!==kid);if($('#department').value===did&&$('#contract').value===kid){deptPanel=null;renderContracts();changeContract();}selectedContractCard=null;touch();renderRegisteredContracts();notify('契約を削除しました。最後に設定を保存してください。')}
function deleteCompanyContract(kid){if(busy||deptLockedNotice())return;const k=companyContractById(kid);if(!k)return;if(!confirm('会社の契約「'+k.name+'」を削除しますか？\n各部署の登録からも外れます。'))return;if(!discardEditor())return;draft.company_contracts=draft.company_contracts.filter(x=>x.id!==kid);(draft.departments||[]).forEach(d=>{d.contract_ids=(d.contract_ids||[]).filter(id=>id!==kid)});expandCompanyContracts(draft);if($('#contract').value===kid){deptPanel=null;companyContractEdit=false;renderContracts();changeContract()}selectedContractCard=null;touch();renderRegisteredContracts();notify('会社の契約を削除しました。最後に設定を保存してください。')}
function openCompanyContract(kid,isNew){if(deptLockedNotice()||!discardEditor())return;if(usesCompanyContracts(draft))ensureCompanyContracts();companyContractEdit=true;if(isNew){deptPanel='new';$('#contract-form').reset();$('#contract-active-control').hidden=true;$('#new-contract-search').value='';pickedNew.clear();$('#new-contract-product-options').innerHTML='';renderNewContractProducts();renderRegisteredContracts();$('#contract-name').focus();deptShowPanel();return}$('#contract').value=kid;deptPanel='edit';$('#contract-product-bulk').open=false;changeContract();renderRegisteredContracts();deptShowPanel()}
const contractMenu=document.createElement('div');contractMenu.id='contract-context-menu';contractMenu.hidden=true;contractMenu.setAttribute('role','menu');document.body.append(contractMenu);
function markPasteTarget(id){pasteTarget=id;document.querySelectorAll('#registered-contracts [data-dept]').forEach(c=>{c.classList.toggle('paste-target',c.dataset.dept===id);c.querySelector('.paste-target-label')?.remove();})}
const grid=$('#registered-contracts');grid.addEventListener('click',e=>{const c=e.target.closest('[data-dept]');if(c)markPasteTarget(c.dataset.dept)});grid.addEventListener('focusin',e=>{const c=e.target.closest('[data-dept]');if(c)markPasteTarget(c.dataset.dept)});
grid.addEventListener('dblclick',e=>{const company=e.target.closest('[data-company-contract]');if(company&&!busy){openCompanyContract(company.dataset.companyContract,false);return}const card=e.target.closest('[data-dept-contract]');if(!card||busy)return;const ds=card.dataset;if(!discardEditor())return;companyContractEdit=!!sharedPage;$('#department').value=ds.deptOpen;renderContracts();$('#contract').value=ds.deptContract;changeContract();deptPanel='edit';$('#contract-product-bulk').open=false;renderRegisteredContracts();deptShowPanel()});
grid.addEventListener('contextmenu',e=>{if(e.target.closest('input,textarea,select'))return;const company=e.target.closest('[data-company-contract]');if(company){e.preventDefault();selectedContractCard=company.dataset.companyContract;markContractSelection();contractMenu.innerHTML='<button role="menuitem" data-menu-copy>契約をコピー</button><button role="menuitem" data-menu-delete '+(inherited()||busy?'disabled':'')+'>契約を削除</button>';contractMenu.hidden=false;contractMenu.style.left=Math.min(e.clientX,innerWidth-220)+'px';contractMenu.style.top=Math.min(e.clientY,innerHeight-160)+'px';contractMenu.onclick=ev=>{if(ev.target.closest('[data-menu-delete]:not(:disabled)'))deleteCompanyContract(company.dataset.companyContract);if(ev.target.closest('[data-menu-copy]'))copyDeptContract('',company.dataset.companyContract);contractMenu.hidden=true};return}const c=e.target.closest('[data-dept]');if(!c)return;e.preventDefault();markPasteTarget(c.dataset.dept);const k=e.target.closest('[data-dept-contract]');if(k){selectedContractCard=k.dataset.deptContract;markContractSelection()}contractMenu.innerHTML=(k?'<button role="menuitem" data-menu-copy>契約をコピー</button>':'')+'<button role="menuitem" data-menu-paste '+(!contractClipboard||contractClipboard.customer!==cid()||inherited()||busy?'disabled':'')+'>この部署に貼り付け</button>'+(k?'<button role="menuitem" data-menu-delete '+(inherited()||busy?'disabled':'')+'>'+(companyContractMode()?'部署から外す':'契約を削除')+'</button>':'');contractMenu.hidden=false;contractMenu.style.left=Math.min(e.clientX,innerWidth-220)+'px';contractMenu.style.top=Math.min(e.clientY,innerHeight-160)+'px';contractMenu.onclick=ev=>{if(ev.target.closest('[data-menu-delete]:not(:disabled)'))deleteDeptContract(c.dataset.dept,k.dataset.deptContract);if(ev.target.closest('[data-menu-copy]'))copyDeptContract(c.dataset.dept,k.dataset.deptContract);if(ev.target.closest('[data-menu-paste]:not(:disabled)'))pasteDeptContract(c.dataset.dept);contractMenu.hidden=true};});
document.addEventListener('pointerdown',e=>{if(!contractMenu.contains(e.target))contractMenu.hidden=true});document.addEventListener('keydown',e=>{if(e.key==='Escape')contractMenu.hidden=true});window.addEventListener('wheel',()=>contractMenu.hidden=true,{passive:true});
grid.addEventListener('dragstart',e=>{const company=e.target.closest('[data-company-contract]');if(company){if(inherited()||busy)return e.preventDefault();const original=companyContractById(company.dataset.companyContract);if(!original)return;dragContract={customer:cid(),contract:clone(original),contract_id:original.id};e.dataTransfer.effectAllowed='copy';e.dataTransfer.setData('text/plain',original.name);return}const k=e.target.closest('[data-dept-contract]'),c=k?.closest('[data-dept]');if(!k||inherited()||busy)return e.preventDefault();const original=draft.departments.find(d=>d.id===c.dataset.dept)?.contracts.find(x=>x.id===k.dataset.deptContract);if(!original)return;dragContract={customer:cid(),contract:clone(original),contract_id:original.id};e.dataTransfer.effectAllowed='copy';e.dataTransfer.setData('text/plain',original.name)});
grid.addEventListener('dragover',e=>{const c=e.target.closest('[data-dept]');if(!dragContract||!c||inherited()||busy)return;e.preventDefault();e.dataTransfer.dropEffect='copy';markPasteTarget(c.dataset.dept);document.querySelectorAll('.dept-drop-target').forEach(x=>x.classList.remove('dept-drop-target'));c.classList.add('dept-drop-target')});
function clearContractDrag(){dragContract=null;document.querySelectorAll('.dept-drop-target').forEach(x=>x.classList.remove('dept-drop-target'))}
grid.addEventListener('drop',e=>{const c=e.target.closest('[data-dept]');if(!dragContract||!c)return;e.preventDefault();contractClipboard=dragContract;pasteDeptContract(c.dataset.dept);clearContractDrag()});grid.addEventListener('dragend',clearContractDrag);
$('#registered-contracts').addEventListener('keydown',e=>{if(!(e.ctrlKey||e.metaKey)||e.altKey||e.target.closest('input,textarea,select,[contenteditable=true]'))return;const company=e.target.closest('[data-company-contract]');if(company&&e.key.toLowerCase()==='c'){e.preventDefault();copyDeptContract('',company.dataset.companyContract);return}const card=e.target.closest('[data-dept]');if(!card)return;if(e.key.toLowerCase()==='c'){const k=e.target.closest('[data-dept-contract]');if(k){e.preventDefault();copyDeptContract(card.dataset.dept,k.dataset.deptContract)}}else if(e.key.toLowerCase()==='v'&&contractClipboard){e.preventDefault();pasteDeptContract(card.dataset.dept)}});
$('#registered-contracts').onclick=e=>{const b=e.target.closest('button');if(!b||b.disabled||busy)return;if(b.id==='goto-fees'){tab('fees');return}const ds=b.dataset;


 if(ds.deptRename){if(deptLockedNotice())return;deptRenaming=ds.deptRename;deptAdding=false;renderRegisteredContracts();return}
 if(ds.deptRenameOk)return deptRename(ds.deptRenameOk);
 if(ds.deptRenameCancel!==undefined){deptRenaming=null;renderRegisteredContracts();return}
 if(ds.deptAdd!==undefined){if(deptLockedNotice())return;deptAdding=true;deptRenaming=null;renderRegisteredContracts();return}
 if(ds.deptAddOk!==undefined)return deptAdd();
 if(ds.deptAddCancel!==undefined){deptAdding=false;renderRegisteredContracts();return}
 if(ds.companyNewContract!==undefined){openCompanyContract('',true);return}
 if(ds.deptNewContract){if(deptLockedNotice()||!discardEditor())return;$('#department').value=ds.deptNewContract;renderContracts();deptPanel='new';$('#contract-form').reset();$('#contract-active-control').hidden=true;$('#new-contract-search').value='';pickedNew.clear();$('#new-contract-product-options').innerHTML='';renderNewContractProducts();renderRegisteredContracts();$('#contract-name').focus();deptShowPanel();return}
 if(ds.deptOpen){selectedContractCard=ds.deptContract;markContractSelection();return}};
$('#registered-contracts').addEventListener('input',e=>{if(e.target.closest('.dept-grid'))e.stopPropagation()});
$('#registered-contracts').addEventListener('keydown',e=>{const input=e.target.closest('.dept-rename-input,.dept-new-input');if(!input)return;if(e.key==='Enter'){e.preventDefault();if(input.classList.contains('dept-new-input'))deptAdd();else deptRename(input.closest('.dept-card').dataset.dept)}else if(e.key==='Escape'){deptRenaming=null;deptAdding=false;renderRegisteredContracts()}});
if(sharedPage){
 const headEl=document.createElement('div');headEl.id='dept-panel-head';headEl.innerHTML='<strong id="dept-panel-title"></strong><button type="button" id="dept-panel-close">閉じる</button>';$('#contract-editing-label').before(headEl);
 $('#dept-panel-close').onclick=()=>{if(!discardEditor())return;deptPanel=null;renderRegisteredContracts();$('#registered-contracts').scrollIntoView({block:'start',behavior:'smooth'})};
 const uniformSection=$('#uniform-form').closest('section');uniformSection.classList.add('dept-uniform-section');headEl.after(uniformSection);
 const picker=document.createElement('div');picker.id='new-contract-products';picker.innerHTML='<h4>この契約で使う制服（在庫に登録済みの商品から選択）</h4><input id="new-contract-search" placeholder="品番・商品名・メーカー・色・加工で絞り込み" aria-label="制服を絞り込み"><p id="new-contract-picked" class="small"></p><div id="new-contract-product-options"></div>';headEl.after(picker);
 picker.addEventListener('input',e=>{e.stopPropagation();if(e.target.id==='new-contract-search')renderNewContractProducts();else renderNewContractPicked()});
 picker.addEventListener('click',e=>{const b=e.target.closest('[data-unpick]');if(!b)return;const x=[...picker.querySelectorAll('#new-contract-product-options input')].find(i=>i.value===b.dataset.unpick);if(x)x.checked=false;pickedNew.delete(b.dataset.unpick);renderNewContractProducts()});
 $('#contract-registration').querySelectorAll('p').forEach(p=>{if(p.textContent.includes('一覧の「編集」'))p.textContent='部署・契約は上のカードから追加・編集します。契約を押すと、ここに契約と制服の編集欄が開きます。'});
 // While editing an existing contract, Enter in the contract form applies the change instead of adding a new contract.
 $('#contract-form').addEventListener('submit',e=>{if(deptPanel!=='edit')return;e.preventDefault();e.stopImmediatePropagation();saveContract(true)},true);
 // Keep the card counts (制服N種類 etc.) current after uniform edits.
 ['#uniform-form','#setting-list','#contract-products-add','#clear-photo'].forEach(q=>$(q).addEventListener(q==='#uniform-form'?'submit':'click',()=>setTimeout(renderRegisteredContracts)));
 // After adding a contract from a card, continue straight to its uniforms.

}
const bulkSelected=new Set();let bulkMode=false,bulkSource=null,bulkDrag=null,bulkDepartments=null;
function renderContractDiagram(){
 if(!sharedPage||!$('#contract-diagram'))return;
 const customer=data.customers.find(c=>c.id===cid()),container=$('#contract-diagram');
 if(!customer){container.innerHTML='<p>上の「顧客を選ぶ」から設定する顧客を選択してください。</p>';$('#contract-target').textContent='';bulkRefresh();return}
 const nodes=(data.organizations?.nodes||[]).filter(n=>n.customer_id===cid()),root=nodes.find(n=>n.kind==='company'),selected=$('#scope-select').value;
 const allowed=new Set([...$('#scope-select').options].map(o=>o.value));
 function card(node){const id=node?.kind==='company'?'':node?.id||'',p=id?data.scopeProfiles?.find(x=>x.customer_id===cid()&&x.node_id===id):baseProfile();const current=id===selected;const targetNode=node||root,assigned=data.departmentAssignments?.find(a=>a.node_id===targetNode?.id),lib=data.departmentLibraries?.find(l=>l.customer_id===cid());const cfg=sharedPage?{departments:(lib?.draft.departments||[]).filter(d=>assigned?.department_ids.includes(d.id))}:current?draft:p?.draft;const mode=current?(editingInheritanceMode??p?.draft_mode):p?.draft_mode;const contracts=(cfg?.departments||[]).flatMap(d=>d.contracts.filter(k=>k.active).map(k=>({name:d.name+' ／ '+k.name,count:k.uniforms.length})));const own=!id||mode==='custom';const source=node?.kind==='region'?'拠点をまとめる枠':!id?(companyPersonnel()?'人員登録：対象':'人員登録：対象外'):'人員登録：対象';const site=node?.kind==='site';return `<button type="button" class="contract-node ${node?.kind==='region'?'contract-category-heading':''} ${current?'selected':''} ${bulkSelected.has(node?.id)?'bulk-selected':''}" data-contract-node="${esc(id)}" data-kind="${esc(node?.kind||'company')}" aria-pressed="${current}" ${allowed.has(id)?'':'disabled'}>${site?'<span class="bulk-check" aria-hidden="true"></span>':''}<small>${node?.kind==='region'?'カテゴリ':node?.kind==='site'?'拠点':'会社'}</small><strong>${esc(node?.name||customer.name)}</strong><span class="contract-source">${source}${current&&changed?'・未保存':''}</span><span>${(node?.kind==='region'||node?.kind==='company'&&!companyPersonnel()?[]:cfg?.departments||[]).map(d=>`<span class="contract-name-line">${esc(d.no_department?'部署なし':d.name)}</span>`).join('')||(node?.kind==='region'||node?.kind==='company'&&!companyPersonnel()?'':'部署未設定')}</span></button>`}
 const regions=nodes.filter(n=>n.kind==='region'),loose=nodes.filter(n=>n.kind==='site'&&!regions.some(r=>r.id===n.parent_id));
 for(const id of [...bulkSelected])if(!registrationNodes().some(n=>n.id===id))bulkSelected.delete(id);
 container.innerHTML=`<div class="contract-root">${card(root)}<label class="check"><input id="company-personnel" type="checkbox" ${companyPersonnel()?'checked':''} ${data.isAdmin?'':'disabled'}> この会社自体で人員を管理する</label><p class="small">OFFでも保存済みの部署・契約は保持されます。</p></div><div class="contract-branches">${regions.map(r=>`<section class="contract-group"><div class="contract-category-tools">${card(r)}<div class="actions"><button type="button" data-category-select="${esc(r.id)}">このカテゴリを全選択</button><button type="button" data-category-clear="${esc(r.id)}">選択解除</button></div></div><div class="contract-sites">${nodes.filter(n=>n.kind==='site'&&n.parent_id===r.id).map(card).join('')||'<p>店舗・事業所は未登録です。</p>'}</div></section>`).join('')}${loose.length?`<section class="contract-group contract-group-loose"><h3>カテゴリなし（会社の直下）</h3><div class="contract-sites">${loose.map(card).join('')}</div></section>`:''}${!nodes.some(n=>n.kind!=='company')?'<p>傘下のカテゴリ・店舗はまだ登録されていません。会社全体の契約を設定できます。</p>':''}</div>`;
 const selectedNode=nodes.find(n=>n.id===selected);$('#contract-target').textContent=sharedPage?'下の部署一覧は作成・編集用です。上の図で登録先へ割り当ててください。':('設定する対象：'+(selectedNode?.name||customer.name)+' ／ '+(!$('#scope-select').options.length?'人員登録先がありません。会社自身をONにするか、拠点を作成してください。':!selected?'会社自身の部署・契約':inherited()?'この拠点の部署・契約を編集できます。':'個別設定'));
 bulkRefresh();
}
$('#contract-diagram').addEventListener('input',e=>{if(e.target.id==='company-personnel')e.stopPropagation()});
$('#contract-diagram').addEventListener('change',async e=>{if(e.target.id!=='company-personnel')return;e.stopPropagation();if(changed||pendingEditors.size){notify('先に編集中の部署・契約を保存してください。');e.target.checked=companyPersonnel();return}try{data=await api({action:'company_personnel',customer_id:cid(),enabled:e.target.checked,version:data.organizations.version});scopeOptions();draft=profile()?clone(profile().draft):null;deptPanel=null;renderDepartments();renderContractDiagram();window.dispatchEvent(new Event('web-request-data'));notify('会社の人員登録設定を保存しました。')}catch(err){e.target.checked=companyPersonnel();notify(err.message)}});
$('#contract-diagram').onclick=e=>{const group=e.target.closest('[data-category-select],[data-category-clear]');if(group){const id=group.dataset.categorySelect||group.dataset.categoryClear,select=group.hasAttribute('data-category-select');registrationNodes().filter(n=>n.kind==='site'&&n.parent_id===id).forEach(n=>select?bulkSelected.add(n.id):bulkSelected.delete(n.id));renderContractDiagram();return}const b=e.target.closest('[data-contract-node]');if(!b||b.disabled)return;if(!sharedPage&&b.dataset.kind==='site'&&(bulkMode||e.ctrlKey||e.metaKey)){const id=b.dataset.contractNode;if(bulkSelected.has(id))bulkSelected.delete(id);else bulkSelected.add(id);if(!bulkMode)bulkSetMode(true);bulkRefresh();return}if(sharedPage){const node=data.organizations?.nodes.find(n=>n.customer_id===cid()&&(b.dataset.kind==='company'?n.kind==='company':n.id===b.dataset.contractNode));if(node){if(bulkSelected.has(node.id))bulkSelected.delete(node.id);else bulkSelected.add(node.id);renderContractDiagram()}return}const old=$('#scope-select').value;$('#scope-select').value=b.dataset.contractNode;$('#scope-select').onchange();if($('#scope-select').value!==b.dataset.contractNode)$('#scope-select').value=old;renderContractDiagram()};
function cleanConfig(value){return JSON.parse(JSON.stringify(value,(key,v)=>key.startsWith('_')?undefined:v))}
function inherited(){return !sharedPage&&mode==='settings'&&!!profile()?.node_id&&$('#inheritance-mode').value==='inherit'}
function companyPersonnel(){const nodes=(data.organizations?.nodes||[]).filter(n=>n.customer_id===cid()),root=nodes.find(n=>n.kind==='company');return root?.personnel_registration??!nodes.some(n=>n.kind==='site')}
function scopeOptions(){const old=$('#scope-select').value,nodes=(data.organizations?.nodes||[]).filter(n=>n.customer_id===cid()&&n.kind==='site'&&(!data.allowedNodeIds||data.allowedNodeIds.includes(n.id))&&inOrderCategory(n));$('#scope-select-label').textContent=mode==='settings'?'登録先':'拠点';$('#scope-select').innerHTML=(companyPersonnel()&&(!data.manageCommonCustomerIds||data.manageCommonCustomerIds.includes(cid()))?'<option value="">会社自身</option>':'')+nodes.map(n=>`<option value="${esc(n.id)}">${esc(n.name)}</option>`).join('');if([...$('#scope-select').options].some(o=>o.value===old))$('#scope-select').value=old;$('#scope-select-field').hidden=!['order','settings'].includes(mode);}

// Customers with a department library are shown live (latest save, filtered by store assignments); others use the published snapshot.
function config(){if(mode==='settings'||mode==='fees')return draft;const p=profile();if(p?.live)return p.live.status==='paused'?null:p.live.config;return p?.status==='published'?p?.publication?.config:null}
function receptionSummary(id,base){if(base.live.status==='paused')return '会社全体で受付停止中';const scopes=(data.scopeProfiles||[]).filter(x=>x.customer_id===id&&x.live),stopped=scopes.filter(x=>x.live.status==='paused').length;return publicationText(base)+(stopped?'（停止中の店舗・カテゴリ '+stopped+'件）':'')}
function publicationText(p){if(!p)return '';if(p.live)return p.live.status==='paused'?'受付停止中':'保存した部署・契約・制服をそのまま依頼画面に表示中';return p.status==='published'?'依頼画面に反映済み':p.status==='paused'?'受付停止中':'依頼画面へ未反映'}
function dep(){return config()?.departments.find(x=>x.id===$('#department').value)}
function contract(){const id=$('#contract').value;if(sharedPage&&usesCompanyContracts(draft)){const found=companyContractById(id);if(found)return found}return dep()?.contracts.find(x=>x.id===id)}
function options(rows){return rows.map(x=>`<option value="${esc(x.id)}">${esc(x.name)}</option>`).join('')}
function leave(){if(busy)return false;if(window.SiteDetails&&!window.SiteDetails.canLeave())return false;if(changed&&!confirm('保存していない設定を破棄しますか？'))return false;const saved=data.profiles.find(x=>x.customer_id===draftCustomer);draft=saved?clone(saved.draft):null;changed=false;editingInheritanceMode=null;pendingEditors.clear();return true}
async function loadSettings(accountId=null,pageId=null,previewCustomerId=null){const previewName=data.organizations?.accounts?.find(x=>x.id===accountId)?.name;const q=accountId?'?account_id='+accountId:pageId?'?page_id='+encodeURIComponent(pageId):previewCustomerId?'?preview_customer='+previewCustomerId:'';data=await api(null,'/api/web-request/settings'+q);if(accountId)data.previewAccountName=previewName||'顧客利用者';const old=$('#customer').value;$('#customer').innerHTML=customerOptions(sortedCustomers())||'<option value="">設定できる顧客がありません</option>';if(data.customers.some(x=>String(x.id)===old))$('#customer').value=old;scopeOptions();draft=profile()?clone(profile().draft):null;draftCustomer=cid();syncCustomerSearch();renderDepartments();renderRecords();syncSharedLink();window.dispatchEvent(new Event('web-request-data'));syncOrderLayout();ensureCustomerFeeButton()}
// Default customer for the request screen: the customer named in local_terms (id 262 first); a URL customer_id wins.
function defaultOrderCustomer(){const DT=data.localTerms||{},rows=data.customers||[],key=x=>String(x||'').normalize('NFKC');return (rows.find(c=>c.id===262&&key(c.name).includes((DT['wr.default.part']||'\u0000')))||rows.find(c=>key(c.name).includes((DT['wr.default.name']||'\u0000')))||rows.find(c=>key(c.name).includes((DT['wr.default.part']||'\u0000'))))?.id||null}
// 新規 and サイズ交換 (all exchanged parts are replaced) start from the contract quantity; other request types start from 1.
function usesContractQty(){return needsContract()||$('#request-type').value==='サイズ交換'}
function needsContract(){return mode==='settings'||$('#request-type').value==='新規'}
function orderContractName(){return needsContract()?($('#contract').selectedOptions[0]?.textContent||''):''}
function renderDepartments(){const requestTypes=config()?.request_types||[],oldType=$('#request-type').value;$('#request-type-field').hidden=mode!=='order';$('#request-type').innerHTML=requestTypes.map(x=>`<option>${esc(x)}</option>`).join('');if(requestTypes.includes(oldType))$('#request-type').value=oldType;if(!draft&&profile())draft=clone(profile().draft);const old=$('#department').value,rows=config()?.departments||[];$('#department').innerHTML=options(rows)||'<option value="">部署がありません</option>';if(rows.some(x=>x.id===old))$('#department').value=old;renderContracts()}
function syncBarcodePickBar(){const bar=$('#barcode-pick-bar');if(!bar)return;const t=$('#request-type')?.value||'';bar.hidden=mode!=='order'||!['サイズ交換','破損交換'].includes(t);if(bar.hidden){if($('#barcode-pick-input'))$('#barcode-pick-input').value='';if($('#barcode-pick-status'))$('#barcode-pick-status').textContent=''}}
function handleBarcodePick(){const inp=$('#barcode-pick-input'),st=$('#barcode-pick-status'),code=(inp?.value||'').trim();if(!code){if(st)st.textContent='バーコード番号を入力してください。';inp?.focus();return}if(st)st.textContent=`バーコード「${code}」での自動選択は準備中です。下の制服一覧から選んでください。`}
$('#barcode-pick-btn')?.addEventListener('click',handleBarcodePick);
$('#barcode-pick-input')?.addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();handleBarcodePick()}});
function renderContracts(){$('#contract-field').hidden=!needsContract();syncBarcodePickBar();shownDepartment=$('#department').value;const old=$('#contract').value,rows=((sharedPage&&(companyContractEdit||usesCompanyContracts(draft)||mode==='settings'||mode==='fees')?(draft?.company_contracts||dep()?.contracts):dep()?.contracts)||[]).filter(x=>mode==='settings'||mode==='fees'||x.active);$('#contract').innerHTML=options(rows)||'<option value="">契約がありません</option>';if(rows.some(x=>x.id===old))$('#contract').value=old;if(!needsContract()&&mode!=='settings'&&mode!=='fees')$('#contract').value='';changeContract()}
function changeContract(){if(mode==='order')syncOrderLayout();if(mode==='order')document.querySelector('.context p').textContent=needsContract()?'依頼内容・部署・契約を選んで制服と枚数を確認してください。':'部署の制服から、依頼する制服と枚数を選んでください。';shownContract=$('#contract').value;syncSharedLink();cart=[];renderCart();const cfg=config();const uniforms=needsContract()?(contract()?.uniforms||[]):(dep()?.contracts||[]).filter(k=>k.active).flatMap(k=>k.uniforms.map(u=>({...u,_service_type:k.service_type}))),seenHandles=new Set();products=uniforms.filter(x=>x.active).flatMap(u=>{if(!needsContract()&&seenHandles.has(u.customer_product_id))return [];seenHandles.add(u.customer_product_id);const h=data.handles.find(x=>x.id===u.customer_product_id&&x.customer_id===cid()),p=data.products.find(x=>x.id===h?.product_id);return p?.sizes.length?[{...p,...u,default_qty:orderQuantity({service_type:u._service_type||contract()?.service_type})?null:usesContractQty()?(u.default_qty??1):1,contract_qty:orderQuantity({service_type:u._service_type||contract()?.service_type})?null:usesContractQty()?u.default_qty:null,id:String(u.id),...customerFacing(u,p),stock_name:p.name,product_id:p.id,embroidery:h.embroidery,fill:'#dbe5df'}]:[]}).sort((a,b)=>a.sort_order-b.sort_order);products=productOrderSort(products);renderProducts();if(mode==='settings')renderSettings();else if(mode==='fees')renderFees();else{const c=cfg||{};$('#customer-note').textContent=c.customer_note||'';if(!cfg)$('#products').innerHTML=profile()?.live?'<p>現在、WEB依頼の受付を停止しています。</p>':'<p>この顧客はまだ依頼画面に反映されていないか、受付停止中です。「顧客別の依頼設定」で設定してください。</p>'}}
function customerFacing(u,p){if(mode!=='order')return {name:u.display_name||p.name};const pd=(data.productDisplay||{})[p.id]||{};return {name:u.display_name||pd.display_name||p.name,photo:(pd.photo_version?'/api/web-request/product-photo/'+p.id+'?v='+pd.photo_version:'')}}
function capture(){if(!draft||inherited()||sharedPage)return;draft.primary_user_id=Number($('#primary-staff').value)||null;draft.backup_user_id=Number($('#backup-staff').value)||null;draft.delivery_to=$('#default-delivery').value;draft.receive_place=$('#default-receive').value;draft.customer_note=$('#default-note').value;draft.request_types=[...document.querySelectorAll('#request-types input:checked')].map(x=>x.value)}
function renderInheritanceActions(){if(sharedPage){$('#inheritance-panel').hidden=true;return}const p=profile(),individual=$('#inheritance-mode').value==='custom',node=data.organizations?.nodes.find(n=>n.id===p?.node_id),label=node?.kind==='region'?'このカテゴリ':'この店舗・拠点',hasCommon=!!p?.parent_config?.departments?.length;$('#inheritance-panel').hidden=!p?.node_id;$('#inheritance-help').textContent=individual?label+'だけの変更を設定中です。変更していない内容は上位の共通設定を引き継ぎます。':hasCommon?'上位の会社・カテゴリの共通設定を使用中です。内容を確認し、この場所だけ違う場合に変更してください。':'上位の共通の部署・契約はまだ登録されていません。共通で使う内容は会社・カテゴリに登録してください。';$('#inheritance-custom').textContent=label+'だけ変更';$('#inheritance-custom').hidden=individual;$('#inheritance-reset').hidden=!individual;$('#inheritance-parent').hidden=individual||hasCommon;}
function renderSettings(){pendingEditors.clear();const p=profile();if(sharedPage&&p?.node_id)editingInheritanceMode='custom';$('#inheritance-panel').hidden=!p?.node_id;$('#inheritance-mode').value=editingInheritanceMode??p?.draft_mode??'inherit';$('#inheritance-help').textContent='変更していない制服・枚数は上位の更新を引き継ぎます。独自変更を保存した後も、共通設定に戻すことができます。';$('#setting-status').textContent=sharedPage?(!p?'顧客を選んでください':changed?'未保存の変更があります':'契約・制服の設定は保存済みです'):!p?'顧客を選んでください':(changed?'未保存の変更あり':p.status==='published'?(p.version===p.publication?.version?'反映済み':'保存済みの下書き・未反映の変更あり'):p.status==='paused'?'受付停止中':'下書き・未反映');document.querySelectorAll('#settings input,#settings select,#settings textarea,#settings button').forEach(x=>x.disabled=!draft);renderContractDiagram();renderRegisteredContracts();renderInheritanceActions();syncSaveButton();ensureFeesPage();if(!draft)return;for(const id of ['primary-staff','backup-staff'])$('#'+id).innerHTML='<option value="">未設定</option>'+options(data.staff);$('#primary-staff').value=draft.primary_user_id||'';$('#backup-staff').value=draft.backup_user_id||'';$('#default-delivery').value=draft.delivery_to;$('#default-receive').value=draft.receive_place;$('#default-note').value=draft.customer_note;$('#request-types').innerHTML=data.requestTypes.map(t=>`<label class="check"><input type="checkbox" value="${esc(t)}" ${draft.request_types.includes(t)?'checked':''}>${esc(t)}</label>`).join('');$('#dept-name').value=dep()?.name||'';$('#contract-name').value=contract()?.name||'';const kind=contract()?.kind||'';$('#contract-kind').innerHTML='<option value="">選択してください</option>'+['個人レンタル','リース','販売','その他'].map(x=>`<option>${esc(x)}</option>`).join('')+(kind&&!['個人レンタル','リース','販売','その他'].includes(kind)?`<option value="${esc(kind)}">${esc(kind)}（登録済み）</option>`:'');$('#contract-kind').value=kind;$('#contract-service').value=contract()?.service_type==='クリーニングのみ'?'CL':contract()?.service_type||'レンタル';$('#contract-ownership').value=contract()?.default_ownership||'自社所有';$('#contract-start').value=contract()?.start_date||'';$('#contract-end').value=contract()?.end_date||'';$('#contract-notes').value=contract()?.notes||'';$('#contract-qty').value=contract()?.default_qty||3;$('#contract-active').checked=contract()?.active??true;$('#contract-active').closest('label').hidden=!savedContract();renderPicker();newUniform();renderAssignments();applyInheritanceMode();renderContractDiagram()}
function departmentNameKey(name){return String(name).normalize('NFKC').toLowerCase().replace(/\s+/g,' ').trim()}
function syncSaveButton(){if(sharedPage)$('#save-settings').disabled=$('#reload-settings').disabled=busy||!draft||!changed}
function touch(){changed=true;$('#setting-status').textContent='未保存の変更あり';const feesStatus=$('#fees-status');if(feesStatus&&mode==='fees')feesStatus.textContent='未保存の変更があります。';syncSaveButton();const save=$('#fees-save');if(save&&mode==='fees')save.disabled=busy||!draft||!changed}
function renderPicker(){const old=$('#setting-product').value,term=$('#setting-search').value.trim().normalize('NFKC').toLowerCase();const rows=data.handles.filter(h=>h.customer_id===cid()).flatMap(h=>{const p=data.products.find(x=>x.id===h.product_id);return p&&(`${p.code} ${p.name} ${p.manufacturer||''} ${p.color} ${h.embroidery}`).normalize('NFKC').toLowerCase().includes(term)?[{id:h.id,name:`${p.code} / ${p.name} / ${p.color} / ${h.embroidery||'加工なし'}`}]:[]});$('#setting-product').innerHTML=options(rows)||'<option value="">この顧客の制服がありません</option>';if(rows.some(x=>String(x.id)===old))$('#setting-product').value=old;sizes();renderContractProductOptions()}
function renderContractProductOptions(){const k=contract(),term=$('#setting-search').value.normalize('NFKC').toLowerCase(),assigned=new Set(k?.uniforms.map(u=>u.customer_product_id)||[]);$('#contract-product-options').innerHTML=data.handles.filter(h=>h.customer_id===cid()).flatMap(h=>{const p=data.products.find(p=>p.id===h.product_id);if(!p||!`${p.code} ${p.name} ${p.manufacturer||''} ${p.color} ${h.embroidery}`.normalize('NFKC').toLowerCase().includes(term))return [];return [`<label class="contract-product-option"><input type="checkbox" value="${h.id}" ${!k||inherited()||assigned.has(h.id)?'disabled':''}><span><strong>${esc(p.code)} ／ ${esc(p.name)}</strong><small>メーカー：${esc(p.manufacturer||'未登録')} ／ ${esc(p.color)} ／ ${esc(h.embroidery||'加工なし')} ／ サイズ：${esc(p.sizes.join('・')||'未登録')}${assigned.has(h.id)?' ／ 追加済み':''}</small></span></label>`]}).join('')||'<p>該当する商品がありません。在庫管理でこの顧客の取扱商品を登録してください。</p>';$('#contract-products-add').disabled=!k||inherited()||busy}
$('#contract-products-add').onclick=()=>{const k=contract();if(!k||inherited())return;const ids=[...document.querySelectorAll('#contract-product-options input:checked')].map(x=>Number(x.value));let added=0;for(const id of ids){if(k.uniforms.some(u=>u.customer_product_id===id))continue;const h=data.handles.find(h=>h.id===id&&h.customer_id===cid());if(!h||!data.products.some(p=>p.id===h.product_id))continue;k.uniforms.push({id:uid(),customer_product_id:h.id,product_id:h.product_id,display_name:'',description:'',default_qty:orderQuantity(k)?null:k.default_qty||3,sort_order:k.uniforms.length+1,photo:'',active:true});added++}if(!added)return notify('追加する商品を選んでください。');touch();renderAssignments();newUniform();$('#contract-product-bulk').open=false;renderContractProductOptions();notify(added+'件の商品を契約に追加しました。最後に設定を保存してください。')};
function sizes(){const h=data.handles.find(x=>x.id===Number($('#setting-product').value)),p=data.products.find(x=>x.id===h?.product_id);$('#setting-sizes').textContent='表示するサイズ：'+(p?.sizes.join('・')||'サイズ未登録（反映前に在庫管理で登録してください）')}
function syncContractQuantity(){const cl=orderQuantity({service_type:$('#contract-service').value}),qty=$('#contract-qty');qty.closest('label').hidden=cl;qty.required=!cl;qty.disabled=cl||!draft||busy;if(!cl&&!qty.value)qty.value=3;const uniform=$('#uniform-qty'),uniformCL=orderQuantity(contract());uniform.closest('label').hidden=uniformCL;uniform.required=!uniformCL;uniform.disabled=uniformCL||!draft||busy;if(!uniformCL&&!uniform.value)uniform.value=contract()?.default_qty||3}
$('#contract-form').addEventListener('reset',()=>setTimeout(syncContractQuantity));
function showPhoto(){$('#photo-preview').hidden=!photo;$('#photo-preview').src=photo||''}
function newUniform(){$('#uniform-form').hidden=true;pendingEditors.delete('uniform-form');editing=null;photo='';$('#uniform-photo').value='';$('#display-name').value='';$('#uniform-description').value='';$('#uniform-qty').value=contract()?.default_qty||3;$('#uniform-sort').value=(contract()?.uniforms.length||0)+1;$('#uniform-active').checked=true;if($('#hem-processing')){$('#hem-processing').checked=false;$('#processing-days').value='';syncHemFields()}$('#save-uniform').textContent='契約に制服を追加';showPhoto()}
function renderAssignments(){$('#contract-product-bulk>p').textContent=orderQuantity(contract())?'在庫が0枚の商品も選べます。数量はWEB依頼・受注時に指定します。':'在庫が0枚の商品も選べます。商品・色・加工で選び、枚数は契約の初期枚数を使用します。';renderContractProductOptions();$('#setting-list').innerHTML='<h4>この契約の登録済み制服</h4>'+((contract()?.uniforms||[]).map(u=>{const h=data.handles.find(x=>x.id===u.customer_product_id),p=data.products.find(x=>x.id===h?.product_id);return `<article class="uniform-row"><div><strong>${esc(u.display_name||p?.name||'在庫の紐づけを選び直してください')}</strong><p>${esc(p?.code||'')} / メーカー：${esc(p?.manufacturer||'未登録')} / ${esc(p?.color||'')} / ${esc(h?.embroidery||'')} / ${orderQuantity(contract())?'数量は依頼時に入力':`契約 ${u.default_qty}枚`} / ${u.active?'表示':'非表示'}${u.hem_processing?` / 裾上げ（他） ${Number(u.processing_days)||0}日`:''} / 設定元：${esc(u._source||'顧客共通')}</p></div><button type="button" data-edit-uniform="${esc(u.id)}">編集</button><button type="button" data-unlink="${esc(u.id)}">外す</button></article>`}).join('')||'<p>まだ制服が登録されていません。</p>');}
$('#customer').onchange=()=>{const next=$('#customer').value;if(!leave()){$('#customer').value=String(draftCustomer);syncCustomerSearch();return}const previousCustomer=draftCustomer;draftCustomer=Number(next);scopeOptions();draft=profile()?clone(profile().draft):null;syncCustomerSearch();renderDepartments();syncSharedLink();syncSharedCustomerQuery();syncCleaningFeeHistoryDialog();if(mode==='details'&&previousCustomer!==draftCustomer)switchSiteDetailsCustomer()};let draftCustomer=null;
$('#request-type').onchange=renderContracts;
function discardEditor(){if(pendingEditors.size&&!confirm('入力中の部署・契約・制服をまだ追加／変更していません。入力欄の変更を破棄しますか？'))return false;pendingEditors.clear();return true}$('#department').onchange=()=>{if(mode==='settings'){if(!discardEditor()){$('#department').value=shownDepartment;return}capture()}renderContracts()};$('#contract').onchange=()=>{if(mode==='settings'){if(!discardEditor()){$('#contract').value=shownContract;return}capture()}changeContract()};
$('#settings').addEventListener('input',e=>{if(!cleaningFeeCheatsheetAffectsFeeDraft(e.target))return;if(!['setting-search','uniform-photo'].includes(e.target.id)){touch();const form=e.target.closest('form');if(form)pendingEditors.add(form.id)}});
$('#settings').addEventListener('change',e=>{if(!cleaningFeeCheatsheetAffectsFeeDraft(e.target))return;if(['primary-staff','backup-staff','default-delivery','default-receive','default-note'].includes(e.target.id)||e.target.closest('#request-types'))capture()});
$('#dept-form').onsubmit=e=>{e.preventDefault();capture();if(!draft)return;const name=$('#dept-name').value.trim();if(!name)return;const existing=draft.departments.find(x=>departmentNameKey(x.name)===departmentNameKey(name));if(existing){pendingEditors.delete('dept-form');$('#department').value=existing.id;renderContracts();notify('この部署はすでに追加されています。追加済みの部署を選択しました。');return}const d={id:uid(),name,contracts:[],contract_ids:[]};draft.departments.push(d);touch();renderDepartments();$('#department').value=d.id;renderContracts();$('#dept-form').reset();$('#dept-name').focus()};
$('#rename-dept').onclick=()=>{if(!dep())return notify('部署を選んでください。');capture();const name=$('#dept-name').value.trim();if(!name)return notify('部署名を入力してください。');if(draft.departments.some(x=>x.id!==dep().id&&departmentNameKey(x.name)===departmentNameKey(name)))return notify('同じ名前の部署がすでにあります。別の部署名を入力してください。');dep().name=name;touch();renderDepartments()};
function savedContract(){if(sharedPage&&usesCompanyContracts(profile()?.draft))return !!contract()&&!!(profile()?.draft?.company_contracts||[]).some(k=>k.id===contract().id);return !!contract()&&!!profile()?.draft?.departments.some(d=>d.contracts.some(k=>k.id===contract().id))}
function parseFeeInput(raw){const s=String(raw??'').trim();if(!s)return null;if(!/^\d+$/.test(s))throw Error('クリーニング料金は整数で入力してください。');const n=Number(s);if(n<0||n>1000000)throw Error('クリーニング料金は0〜1,000,000円で入力してください。');return n}
function feeSnapshot(cfg){const out={};if(usesCompanyContracts(cfg)){(cfg.company_contracts||[]).forEach(k=>{if(!feeEligible(k))return;(k.uniforms||[]).forEach(u=>{out['|'+k.id+'|'+u.id]='cleaning_fee' in u?u.cleaning_fee:null})});return out}(cfg?.departments||[]).forEach(d=>(d.contracts||[]).forEach(k=>{if(!feeEligible(k))return;(k.uniforms||[]).forEach(u=>{out[d.id+'|'+k.id+'|'+u.id]='cleaning_fee' in u?u.cleaning_fee:null})}));return out}
function feeDiffLines(before,after){const keys=new Set([...Object.keys(before||{}),...Object.keys(after||{})]);const lines=[];const meta={};if(usesCompanyContracts(draft)){(draft.company_contracts||[]).forEach(k=>{if(!feeEligible(k))return;(k.uniforms||[]).forEach(u=>{const key='|'+k.id+'|'+u.id;const h=data.handles.find(x=>x.id===u.customer_product_id),p=data.products.find(x=>x.id===h?.product_id);meta[key]={dept:'会社',contract:k.name,product:u.display_name||p?.name||'商品',service:k.service_type}})})}else{(draft?.departments||[]).forEach(d=>(d.contracts||[]).forEach(k=>{if(!feeEligible(k))return;(k.uniforms||[]).forEach(u=>{const key=d.id+'|'+k.id+'|'+u.id;const h=data.handles.find(x=>x.id===u.customer_product_id),p=data.products.find(x=>x.id===h?.product_id);meta[key]={dept:d.name,contract:k.name,product:u.display_name||p?.name||'商品',service:k.service_type}})}))}for(const key of keys){if(!(key in (after||{})))continue;const a=after[key],b=key in (before||{})?before[key]:null;if(a===b)continue;const m=meta[key]||{dept:'',contract:'',product:key};lines.push(`${m.dept} / ${m.contract} / ${m.product}：${formatCleaningFee(b)} → ${formatCleaningFee(a)}`)}return lines}
function ensureFeesPage(){if($('#fees'))return $('#fees');const settings=$('#settings');if(!settings)return null;const section=document.createElement('section');section.id='fees';section.hidden=true;section.innerHTML='<div class="section-title"><div><h2>料金・CL</h2><p>リース・CL契約のクリーニング料金と、部署に属さないCL品目を登録します。</p></div></div>';($('#details')||settings).after(section);return section}
function unlinkedFeeNameKey(name){return String(name??'').trim().toLowerCase()}
function directClDepartment(create){const deps=draft?.departments||[];let dep=deps.find(d=>d.no_department&&unlinkedFeeNameKey(d.name)==='部署なし')||deps.find(d=>d.no_department)||deps.find(d=>unlinkedFeeNameKey(d.name)==='部署なし');if(!dep){if(!create)return null;dep={id:uid(),name:'部署なし',no_department:true,contracts:[],contract_ids:[]};draft.departments.push(dep)}else if(create){dep.no_department=true;if(!Array.isArray(dep.contracts))dep.contracts=[];if(!Array.isArray(dep.contract_ids))dep.contract_ids=[]}return dep}
function directClContract(dep,create){if(!dep)return null;if(companyContractMode()||(sharedPage&&usesCompanyContracts(draft))){ensureCompanyContracts();let contract=(draft.company_contracts||[]).find(k=>['CL','クリーニングのみ'].includes(k.service_type)&&unlinkedFeeNameKey(k.name)==='cl');if(!contract&&create){contract={id:uid(),name:'CL',kind:'その他',service_type:'CL',default_ownership:'顧客所有',default_qty:null,active:true,start_date:'',end_date:'',notes:'',barcode_color:'',name_color:'',uniforms:[]};draft.company_contracts.push(contract)}if(contract&&create)assignContractToDepartment(dep.id,contract.id);return contract||null}let contract=(dep.contracts||[]).find(k=>['CL','クリーニングのみ'].includes(k.service_type)&&unlinkedFeeNameKey(k.name)==='cl');if(!contract&&create){contract={id:uid(),name:'CL',kind:'その他',service_type:'CL',default_ownership:'顧客所有',default_qty:null,active:true,start_date:'',end_date:'',notes:'',barcode_color:'',name_color:'',uniforms:[]};dep.contracts.push(contract)}return contract||null}
function directClItems(){const dep=directClDepartment(false),contract=directClContract(dep,false);if(!contract)return [];return (contract.uniforms||[]).filter(u=>u.customer_product_id==null).map(u=>({dep,contract,u}))}
function addDirectClItem(name,feeRaw){const display=String(name||'').trim();if(!display||display.length>120)throw Error('品目名は1〜120文字で入力してください。');const fee=parseFeeInput(feeRaw);const dep=directClDepartment(true),contract=directClContract(dep,true);const key=unlinkedFeeNameKey(display);if((contract.uniforms||[]).some(u=>u.customer_product_id==null&&unlinkedFeeNameKey(u.display_name)===key))throw Error('同じ品目名がすでにあります。');const row={id:uid(),customer_product_id:null,product_id:null,display_name:display,description:'',default_qty:null,sort_order:(contract.uniforms||[]).length+1,photo:'',active:true,hem_processing:false,processing_days:0};if(fee!=null)row.cleaning_fee=fee;contract.uniforms.push(row);touch()}
function removeDirectClItem(id){const dep=directClDepartment(false),contract=directClContract(dep,false);if(!contract)return;const next=(contract.uniforms||[]).filter(u=>u.id!==id);if(next.length===(contract.uniforms||[]).length)return;contract.uniforms=next;if(!next.length){if(companyContractMode()){draft.company_contracts=draft.company_contracts.filter(k=>k.id!==contract.id);(draft.departments||[]).forEach(d=>{d.contract_ids=(d.contract_ids||[]).filter(x=>x!==contract.id)});expandCompanyContracts(draft)}else{dep.contracts=dep.contracts.filter(k=>k!==contract);if(!dep.contracts.length)draft.departments=draft.departments.filter(d=>d!==dep)}}touch()}
function feeScopeIds(){const scope=$('#fees-scope')?.value||'';if(!scope)return null;return new Set(data.departmentAssignments?.find(a=>a.node_id===scope)?.department_ids||[])}
function renderDirectClList(){const list=$('#cl-direct-list');if(!list)return;const rows=directClItems();list.innerHTML=rows.length?rows.map(r=>`<li><span>${esc(r.u.display_name)} <small>${esc(formatCleaningFee('cleaning_fee' in r.u?r.u.cleaning_fee:null))}</small></span><button type="button" data-remove-direct-cl="${esc(r.u.id)}">削除</button></li>`).join(''):'<li class="small">まだ部署なしのCL品目はありません。</li>'}
function renderFees(){renderCompanyFeeTable()}
function ensureCompanyFeeTable(){let host=$('#company-cleaning-fees');if(host)return host;const page=ensureFeesPage();if(!page)return null;host=document.createElement('section');host.id='company-cleaning-fees';host.className='company-cleaning-fees request-record';host.hidden=true;host.innerHTML='<div class="company-cleaning-fee-head"><h3>クリーニング料金表</h3><div class="company-cleaning-fee-actions"><button type="button" id="cleaning-fee-history-open" hidden>料金変更履歴</button><button type="button" id="cleaning-fee-cheatsheet-open" hidden>顧客台帳カンペ</button></div></div><label class="fees-scope-field">表示範囲<select id="fees-scope"><option value="">会社全体</option></select></label><p class="small" id="fees-status"></p><p class="small">会社全体では全部署の料金を、拠点ではその拠点に割り当てた契約の料金を表示します。部署なしのCL品目は会社共通です。金額の確定は「料金を保存」です。</p><div id="company-cleaning-fee-table"></div><div class="actions"><button type="button" class="primary" id="fees-save" hidden>料金を保存</button></div><section id="cl-direct-items" class="cl-direct-items" hidden><h4>部署なしCL品目</h4><p class="small">在庫商品に紐づけず、品目名（部位）と料金を直接登録します。</p><form id="cl-direct-form" class="cl-direct-form"><label>品目名（部位）<input id="cl-direct-name" maxlength="120" placeholder="例：白衣、ズボン、エプロン" autocomplete="off"></label><label>料金（円）<input id="cl-direct-fee" inputmode="numeric" placeholder="未設定" autocomplete="off"></label><button type="submit">追加</button></form><ul id="cl-direct-list"></ul></section>';page.append(host);$('#fees-scope').addEventListener('change',()=>renderCompanyFeeTable());$('#fees-save').onclick=()=>persist('save');$('#cl-direct-form').addEventListener('submit',e=>{e.preventDefault();e.stopPropagation();try{addDirectClItem($('#cl-direct-name').value,$('#cl-direct-fee').value);$('#cl-direct-name').value='';$('#cl-direct-fee').value='';renderCompanyFeeTable();$('#cl-direct-name').focus()}catch(err){notify(err.message)}});$('#cl-direct-list').addEventListener('click',e=>{const b=e.target.closest('[data-remove-direct-cl]');if(!b)return;e.preventDefault();e.stopPropagation();removeDirectClItem(b.dataset.removeDirectCl);renderCompanyFeeTable()});return host}
function canViewCleaningFeeHistory(source){
  const d=source||data;
  return !!(d&&(d.isAdmin||d.user?.role==='sales'||d.user?.role==='owner'||d.user?.manage));
}
function cleaningFeeHistoryMarkup(rows){
  const list=Array.isArray(rows)?rows:[];
  if(!list.length)return '<p class="small">まだ変更履歴はありません。</p>';
  return '<table class="cleaning-fee-history"><thead><tr><th>日時</th><th>担当</th><th>契約</th><th>商品</th><th>変更</th></tr></thead><tbody>'+list.map(h=>`<tr><td>${esc(h.at||'')}</td><td>${esc(h.actor||'')}</td><td>${esc(h.department_name||'')} / ${esc(h.contract_name||'')}</td><td>${esc(h.product_label||'')}</td><td>${esc(h.old_fee_label||formatCleaningFee(h.old_fee))} → ${esc(h.new_fee_label||formatCleaningFee(h.new_fee))}</td></tr>`).join('')+'</tbody></table>';
}
function closeCleaningFeeHistory(){
  const box=$('#cleaning-fee-history-dialog');
  if(box&&box.open)box.close();
}
function syncCleaningFeeHistoryDialog(){
  const box=$('#cleaning-fee-history-dialog');
  if(!box||!box.open)return;
  if(mode!=='fees'||!cid()||String(cid())!==String(box.dataset.customerId||''))box.close();
}
function ensureCleaningFeeHistoryDialog(){
  let box=$('#cleaning-fee-history-dialog');
  if(box)return box;
  box=document.createElement('dialog');
  box.id='cleaning-fee-history-dialog';
  box.className='cleaning-fee-history-dialog';
  box.innerHTML='<div class="cleaning-fee-history-head"><h2 id="cleaning-fee-history-title">料金の変更履歴</h2><button type="button" id="cleaning-fee-history-close">閉じる</button></div><div id="cleaning-fee-history-body"></div>';
  document.body.append(box);
  $('#cleaning-fee-history-close').addEventListener('click',e=>{e.stopPropagation();closeCleaningFeeHistory()});
  box.addEventListener('click',e=>{if(e.target===box){e.stopPropagation();closeCleaningFeeHistory()}});
  box.addEventListener('keydown',e=>{if(e.key==='Escape'){e.stopPropagation();closeCleaningFeeHistory()}});
  box.addEventListener('cancel',e=>{e.preventDefault();e.stopPropagation();closeCleaningFeeHistory()});
  box.addEventListener('input',e=>{e.stopPropagation()});
  box.addEventListener('change',e=>{e.stopPropagation()});
  return box;
}
async function openCleaningFeeHistory(){
  if(!canViewCleaningFeeHistory()||mode!=='fees'||!cid())return;
  const box=ensureCleaningFeeHistoryDialog();
  const body=$('#cleaning-fee-history-body');
  const customerId=cid();
  body.textContent='読み込み中…';
  box.dataset.customerId=String(customerId);
  if(!box.open)box.showModal();
  try{
    const r=await api({action:'cleaning_fees_history',customer_id:customerId});
    if(!box.open||String(box.dataset.customerId)!==String(cid()))return;
    body.innerHTML=cleaningFeeHistoryMarkup(r.history||[]);
  }catch(e){
    if(!box.open||String(box.dataset.customerId)!==String(cid()))return;
    body.innerHTML='<p class="small">'+esc(e.message)+'</p>';
  }
}
function renderCompanyFeeTable(){syncCleaningFeeCheatsheetVisibility();syncCleaningFeeHistoryDialog();const host=ensureCompanyFeeTable();if(!host)return;const onFees=sharedPage&&mode==='fees';host.hidden=!onFees;const historyBtn=$('#cleaning-fee-history-open');if(historyBtn){historyBtn.hidden=!canViewCleaningFeeHistory();if(!historyBtn.dataset.bound){historyBtn.dataset.bound='1';historyBtn.onclick=e=>{e.stopPropagation();openCleaningFeeHistory()}}}if(!onFees)return;const admin=!!data.isAdmin;const cheatBtn=$('#cleaning-fee-cheatsheet-open');if(cheatBtn){cheatBtn.hidden=!admin;if(!cheatBtn.dataset.bound){cheatBtn.dataset.bound='1';cheatBtn.onclick=()=>toggleCleaningFeeCheatsheet()}}const save=$('#fees-save');if(save){save.hidden=!admin;save.disabled=busy||!draft||!changed}const direct=$('#cl-direct-items');if(direct)direct.hidden=!admin||!cid()||!draft;const scope=$('#fees-scope');if(scope){const old=scope.value,nodes=(data.organizations?.nodes||[]).filter(n=>n.customer_id===cid()&&n.kind==='site'&&(!data.allowedNodeIds||data.allowedNodeIds.includes(n.id)));scope.innerHTML='<option value="">会社全体</option>'+nodes.map(n=>`<option value="${esc(n.id)}">${esc(n.name)}</option>`).join('');if([...scope.options].some(o=>o.value===old))scope.value=old}const status=$('#fees-status');const box=$('#company-cleaning-fee-table');if(!cid()||!draft){if(status)status.textContent='顧客を選んでください。';if(box)box.innerHTML='<p class="small">顧客を選んでください。</p>';const list=$('#cl-direct-list');if(list)list.innerHTML='';return}if(status)status.textContent=changed?'未保存の変更があります。':'料金は保存済みです。';const allowed=feeScopeIds();const rows=[];if(usesCompanyContracts(draft)){(draft.company_contracts||[]).forEach(k=>{if(!feeEligible(k))return;(k.uniforms||[]).forEach(u=>{const unlinked=u.customer_product_id==null;const h=data.handles.find(x=>x.id===u.customer_product_id),p=data.products.find(x=>x.id===h?.product_id);rows.push({d:{id:'',name:'会社'},k,u,label:u.display_name||p?.name||(unlinked?'品目':'商品'),code:unlinked?'':(p?.code||'')})})})}else{(draft.departments||[]).forEach(d=>(d.contracts||[]).forEach(k=>{if(!feeEligible(k))return;(k.uniforms||[]).forEach(u=>{const unlinked=u.customer_product_id==null;if(allowed&&!allowed.has(d.id)&&!(d.no_department&&unlinked))return;const h=data.handles.find(x=>x.id===u.customer_product_id),p=data.products.find(x=>x.id===h?.product_id);rows.push({d,k,u,label:u.display_name||p?.name||(unlinked?'品目':'商品'),code:unlinked?'':(p?.code||'')})})}))}if(!rows.length){box.innerHTML='<p class="small">対象の契約商品がありません。</p>'}else{box.innerHTML='<table class="cleaning-fee-table"><thead><tr><th>部署</th><th>契約</th><th>取引区分</th><th>商品</th><th>料金（円）</th></tr></thead><tbody>'+rows.map(r=>{const fee='cleaning_fee' in r.u?r.u.cleaning_fee:null;const cell=admin?`<input type="number" min="0" max="1000000" step="1" inputmode="numeric" data-fee-key="${esc(r.d.id)}|${esc(r.k.id)}|${esc(r.u.id)}" value="${fee!=null?esc(String(fee)):''}" placeholder="未設定">`:`${esc(formatCleaningFee(fee))}`;return `<tr><td>${esc(r.d.name)}</td><td>${esc(r.k.name)}</td><td>${esc(r.k.service_type)}</td><td>${esc(r.label)}${r.code?' / '+esc(r.code):''}</td><td>${cell}</td></tr>`}).join('')+'</tbody></table>'}
 if(admin){box.querySelectorAll('input[data-fee-key]').forEach(input=>{input.onchange=()=>{const [depId,conId,uid]=input.dataset.feeKey.split('|');const k=usesCompanyContracts(draft)?companyContractById(conId):draft.departments.find(d=>d.id===depId)?.contracts.find(x=>x.id===conId);const u=k?.uniforms.find(x=>x.id===uid);if(!u)return;try{const fee=parseFeeInput(input.value);if(fee==null)delete u.cleaning_fee;else u.cleaning_fee=fee;if(usesCompanyContracts(draft))expandCompanyContracts(draft);touch();renderDirectClList()}catch(e){notify(e.message);input.value='cleaning_fee' in u&&u.cleaning_fee!=null?String(u.cleaning_fee):''}}})}
 renderDirectClList()}

let cleaningFeeCheatsheet={encoded:'',filename:'',items:[],loaded:false,openKey:''};
let cleaningFeeCheatsheetWindow=null;
let cleaningFeeCheatsheetOpening=false;
let cleaningFeeCheatsheetRestoreHidden=false;
function cleaningFeeCheatsheetVisible(items, term){
  const q=String(term??'').normalize('NFKC').trim().toLowerCase();
  if(!q)return items||[];
  return (items||[]).filter(item=>{
    const code=String(item.old_product_code||'').normalize('NFKC').toLowerCase();
    const name=String(item.old_product_name||'').normalize('NFKC').toLowerCase();
    if(code.includes(q)||name.includes(q))return true;
    return cleaningFeeCheatsheetLocations(item).some(loc=>{
      return loc.code.normalize('NFKC').toLowerCase().includes(q)||loc.name.normalize('NFKC').toLowerCase().includes(q);
    });
  });
}
function cleaningFeeCheatsheetLocations(item){
  const rows=[];
  const seen=new Set();
  const add=(code,name)=>{
    const c=String(code??'').normalize('NFKC').trim();
    if(!c)return;
    const key=c.toLowerCase();
    if(seen.has(key))return;
    seen.add(key);
    rows.push({code:c, name:String(name??'').normalize('NFKC').trim()});
  };
  const listed=item&&Array.isArray(item.locations)?item.locations:[];
  if(listed.length){
    for(const loc of listed){
      if(loc&&typeof loc==='object')add(loc.code, loc.name);
      else add(loc, '');
    }
  }else if(item){
    add(item.old_customer_code, '');
  }
  return rows;
}
function cleaningFeeCheatsheetLocationButton(item){
  return '確認 ('+cleaningFeeCheatsheetLocations(item).length+')';
}
function cleaningFeeCheatsheetRowKey(item){
  return String(item&&item.old_product_code||'')+'\n'+String(item&&item.price1);
}
function cleaningFeeCheatsheetLocationPanel(item){
  const rows=cleaningFeeCheatsheetLocations(item);
  const list=rows.length?rows.map(loc=>'<li><span>'+esc(loc.code)+'</span>'+(loc.name?'<span>'+esc(loc.name)+'</span>':'')+'</li>').join(''):'<li>登録先はありません。</li>';
  return '<div class="cleaning-fee-cheatsheet-location-panel"><div class="cleaning-fee-cheatsheet-location-head"><span>登録先</span><button type="button" data-cheatsheet-locations-close>閉じる</button></div><ul>'+list+'</ul></div>';
}
function cleaningFeeCheatsheetPrice2Text(value){
  if(value==null||value==='')return '';
  if(Array.isArray(value))return value.filter(v=>v!=null&&v!=='').map(v=>Number(v).toLocaleString('ja-JP')+'円').join(' / ');
  if(typeof value==='number')return Number(value).toLocaleString('ja-JP')+'円';
  return String(value);
}
function cleaningFeeCheatsheetCountLabel(shown, total, term){
  const n=Number(shown)||0, all=Number(total)||0;
  const q=String(term??'').trim();
  if(!q||n===all)return all+'件';
  return n+' / '+all+'件';
}
function cleaningFeeCheatsheetAffectsFeeDraft(target){
  if(!target)return true;
  if(typeof target.closest==='function'&&(target.closest('#cleaning-fee-cheatsheet')||target.closest('#cleaning-fee-history-dialog')))return false;
  const id=target.id||'';
  return id!=='cleaning-fee-ledger-file'&&id!=='cleaning-fee-product-file'&&id!=='cleaning-fee-cheatsheet-filter';
}
function cleaningFeeCheatsheetAllowed(pageMode, isAdmin){
  return pageMode==='fees'&&!!isAdmin;
}
function cleaningFeeCheatsheetMarkup(){
  return '<div class="cleaning-fee-cheatsheet-bar"><span>顧客台帳カンペ</span><span class="cleaning-fee-cheatsheet-bar-actions"><button type="button" id="cleaning-fee-cheatsheet-popout">別ウィンドウ</button><button type="button" id="cleaning-fee-cheatsheet-close">閉じる</button></span></div>'
    +'<div class="cleaning-fee-cheatsheet-tools"><div class="cleaning-fee-cheatsheet-files"><label>dbo_M_顧客台帳<input id="cleaning-fee-ledger-file" type="file" accept=".xlsx,.csv,.tsv,text/csv,text/tab-separated-values"></label><label>dbo_M_商品マスタ（任意）<input id="cleaning-fee-product-file" type="file" accept=".xlsx,.csv,.tsv,text/csv,text/tab-separated-values"></label><button type="button" id="cleaning-fee-cheatsheet-show">一覧を表示</button></div>'
    +'<label class="cleaning-fee-cheatsheet-filter">検索<input id="cleaning-fee-cheatsheet-filter" type="search" placeholder="顧客コード・商品コード・商品名" autocomplete="off"></label>'
    +'<p id="cleaning-fee-cheatsheet-count" class="cleaning-fee-cheatsheet-count"></p>'
    +'<p id="cleaning-fee-cheatsheet-error" class="small"></p></div>'
    +'<div id="cleaning-fee-cheatsheet-body" class="cleaning-fee-cheatsheet-scroll"></div>';
}
function cleaningFeeCheatsheetHeadHtml(){
  return '<tr><th>商品コード</th><th>商品名</th><th>単価1</th><th>単価2</th><th>登録先</th></tr>';
}
function onCleaningFeeCheatsheetLocations(e){
  const close=e.target.closest('[data-cheatsheet-locations-close]');
  const openBtn=close?null:e.target.closest('[data-cheatsheet-locations]');
  if(!close&&!openBtn)return;
  e.preventDefault();
  e.stopPropagation();
  const panel=e.currentTarget.closest('#cleaning-fee-cheatsheet')||cleaningFeeCheatsheetPanel();
  if(close){
    cleaningFeeCheatsheet.openKey='';
    renderCleaningFeeCheatsheetRows();
    return;
  }
  const term=panel?.querySelector('#cleaning-fee-cheatsheet-filter')?.value||'';
  const shown=cleaningFeeCheatsheetVisible(cleaningFeeCheatsheet.items, term);
  const item=shown[Number(openBtn.dataset.cheatsheetLocations)];
  if(!item)return;
  const key=cleaningFeeCheatsheetRowKey(item);
  cleaningFeeCheatsheet.openKey=cleaningFeeCheatsheet.openKey===key?'':key;
  renderCleaningFeeCheatsheetRows();
}
function cleaningFeeUploadLimitError(file, label){
  if(file&&file.size>15000000)return label+'は15MB以下のファイルを選んでください。';
  return '';
}
async function encodeCleaningFeeFile(file){
  const bytes=new Uint8Array(await file.arrayBuffer());
  let raw='';
  for(let i=0;i<bytes.length;i+=32768)raw+=String.fromCharCode(...bytes.subarray(i,i+32768));
  return btoa(raw);
}
function toggleCleaningFeeCheatsheet(){
  if(!data.isAdmin)return notify('顧客台帳カンペは管理者が利用できます。');
  if(mode!=='fees')return;
  if(!draft||!cid())return notify('先に顧客を選択してください。');
  if(cleaningFeeCheatsheetExternalAlive()){
    try{cleaningFeeCheatsheetWindow.focus()}catch(e){}
    return;
  }
  const panel=ensureCleaningFeeCheatsheet();
  panel.hidden=!panel.hidden;
  if(!panel.hidden)renderCleaningFeeCheatsheetRows();
}
function cleaningFeeCheatsheetExternalAlive(){
  const win=cleaningFeeCheatsheetWindow;
  return !!(win&&win.closed!==true);
}
function cleaningFeeCheatsheetPanel(){
  if(cleaningFeeCheatsheetExternalAlive()){
    try{
      const moved=cleaningFeeCheatsheetWindow.document.getElementById('cleaning-fee-cheatsheet');
      if(moved)return moved;
    }catch(e){}
  }
  return document.getElementById('cleaning-fee-cheatsheet');
}
function cleaningFeeCheatsheetHostCss(){
  return 'html.cleaning-fee-cheatsheet-host,html.cleaning-fee-cheatsheet-host body{margin:0;height:100%;background:#fff}'
    +'html.cleaning-fee-cheatsheet-host .cleaning-fee-cheatsheet{position:static;inset:auto;width:100%;height:100%;min-width:0;min-height:0;max-width:none;max-height:none;margin:0;border:0;border-radius:0;box-shadow:none;resize:none}'
    +'html.cleaning-fee-cheatsheet-host .cleaning-fee-cheatsheet-bar{cursor:default}';
}
function applyCleaningFeeCheatsheetStyles(doc){
  const root=doc&&doc.documentElement;
  if(!root||root.dataset.cheatsheetStyled==='1')return;
  const head=doc.head;
  if(!head)return;
  document.querySelectorAll('link[rel="stylesheet"]').forEach(node=>{
    const link=doc.createElement('link');
    link.rel='stylesheet';
    link.href=node.href||node.getAttribute('href')||'';
    if(link.href)head.appendChild(link);
  });
  const chunks=[];
  document.querySelectorAll('style').forEach(node=>{if(node.textContent)chunks.push(node.textContent)});
  try{
    for(const sheet of document.styleSheets){
      let text='';
      try{text=[...sheet.cssRules].map(rule=>rule.cssText).join('\n')}catch(e){text=''}
      if(text)chunks.push(text);
      else if(sheet.href){
        const link=doc.createElement('link');
        link.rel='stylesheet';
        link.href=sheet.href;
        head.appendChild(link);
      }
    }
  }catch(e){}
  const style=doc.createElement('style');
  style.setAttribute('data-cheatsheet-styles','1');
  style.textContent=chunks.join('\n')+'\n'+cleaningFeeCheatsheetHostCss();
  head.appendChild(style);
  root.classList.add('cleaning-fee-cheatsheet-host');
  root.dataset.cheatsheetStyled='1';
}
function prepareCleaningFeeCheatsheetDocument(win){
  const doc=win&&win.document;
  if(!doc)return null;
  if(!doc.body){
    doc.open();
    doc.write('<!DOCTYPE html><html lang="ja"><head><meta charset="utf-8"><title>顧客台帳カンペ</title></head><body></body></html>');
    doc.close();
  }
  try{doc.title='顧客台帳カンペ'}catch(e){}
  applyCleaningFeeCheatsheetStyles(doc);
  return doc;
}
function restoreCleaningFeeCheatsheetPanel(){
  const win=cleaningFeeCheatsheetWindow;
  const hideOnRestore=cleaningFeeCheatsheetRestoreHidden;
  cleaningFeeCheatsheetWindow=null;
  cleaningFeeCheatsheetRestoreHidden=false;
  let panel=null;
  if(win){
    try{panel=win.document&&win.document.getElementById('cleaning-fee-cheatsheet')}catch(e){panel=null}
  }
  if(!panel){
    try{panel=document.getElementById('cleaning-fee-cheatsheet')}catch(e){panel=null}
  }
  if(panel&&panel.ownerDocument!==document){
    try{document.body.append(panel)}catch(e){}
  }
  if(!panel)return null;
  if(!cleaningFeeCheatsheetAllowed(mode, data&&data.isAdmin)||hideOnRestore)panel.hidden=true;
  else panel.hidden=false;
  return panel;
}
function closeCleaningFeeCheatsheetWindow(){
  const win=cleaningFeeCheatsheetWindow;
  if(!win)return;
  if(win.closed!==true){
    try{win.close()}catch(e){}
  }
  if(cleaningFeeCheatsheetWindow===win)restoreCleaningFeeCheatsheetPanel();
}
function mountCleaningFeeCheatsheetWindow(win, panel){
  cleaningFeeCheatsheetWindow=win;
  prepareCleaningFeeCheatsheetDocument(win);
  panel.hidden=false;
  const err=panel.querySelector('#cleaning-fee-cheatsheet-error');
  if(err)err.textContent='';
  win.document.body.append(panel);
  const onGone=()=>{
    if(cleaningFeeCheatsheetWindow!==win)return;
    restoreCleaningFeeCheatsheetPanel();
  };
  win.addEventListener('pagehide', onGone);
  win.addEventListener('unload', onGone);
  try{win.focus()}catch(e){}
}
function cleaningFeeCheatsheetPopoutError(panel){
  const err=panel&&panel.querySelector('#cleaning-fee-cheatsheet-error');
  if(err)err.textContent='別ウィンドウを開けませんでした。ブラウザのポップアップブロックを解除してから、もう一度「別ウィンドウ」を押してください。';
  if(panel)panel.hidden=false;
}
async function openCleaningFeeCheatsheetWindow(){
  if(cleaningFeeCheatsheetExternalAlive()){
    try{cleaningFeeCheatsheetWindow.focus()}catch(e){}
    return cleaningFeeCheatsheetWindow;
  }
  if(cleaningFeeCheatsheetOpening)return null;
  const panel=ensureCleaningFeeCheatsheet();
  if(!panel)return null;
  panel.hidden=false;
  cleaningFeeCheatsheetOpening=true;
  try{
    let win=null;
    if(window.documentPictureInPicture && typeof window.documentPictureInPicture.requestWindow === 'function'){
      try{win=await window.documentPictureInPicture.requestWindow({width:760,height:560})}catch(e){win=null}
    }
    if(!win||win.closed===true){
      try{win=window.open('', 'cleaning-fee-cheatsheet', 'popup=yes,width=760,height=560,resizable=yes,scrollbars=yes')}catch(e){win=null}
    }
    if(!win||win.closed===true){
      cleaningFeeCheatsheetPopoutError(panel);
      return null;
    }
    mountCleaningFeeCheatsheetWindow(win, panel);
    return win;
  }finally{
    cleaningFeeCheatsheetOpening=false;
  }
}
function syncCleaningFeeCheatsheetVisibility(){
  if(!cleaningFeeCheatsheetAllowed(mode, data&&data.isAdmin))closeCleaningFeeCheatsheetWindow();
  const panel=cleaningFeeCheatsheetPanel();
  if(!panel)return;
  if(!cleaningFeeCheatsheetAllowed(mode, data&&data.isAdmin))panel.hidden=true;
}
function ensureCleaningFeeCheatsheet(){
  bindCleaningFeeCheatsheetPageLifecycle();
  let panel=cleaningFeeCheatsheetPanel();
  if(panel)return panel;
  panel=document.createElement('section');
  panel.id='cleaning-fee-cheatsheet';
  panel.className='cleaning-fee-cheatsheet';
  panel.hidden=true;
  panel.setAttribute('aria-label','顧客台帳カンペ');
  panel.innerHTML=cleaningFeeCheatsheetMarkup();
  document.body.append(panel);
  bindCleaningFeeCheatsheet(panel);
  return panel;
}
function bindCleaningFeeCheatsheetPageLifecycle(){
  if(bindCleaningFeeCheatsheetPageLifecycle.done)return;
  bindCleaningFeeCheatsheetPageLifecycle.done=true;
  window.addEventListener('pagehide',()=>{closeCleaningFeeCheatsheetWindow()});
}
function bindCleaningFeeCheatsheetDrag(panel){
  const bar=panel.querySelector('.cleaning-fee-cheatsheet-bar');
  if(!bar||bar.dataset.dragBound)return;
  bar.dataset.dragBound='1';
  let drag=null;
  bar.addEventListener('pointerdown',e=>{
    if(e.button!==0||e.target.closest('button,a,input,select,textarea'))return;
    const rect=panel.getBoundingClientRect();
    drag={id:e.pointerId,dx:e.clientX-rect.left,dy:e.clientY-rect.top};
    bar.setPointerCapture(e.pointerId);
    e.preventDefault();
  });
  bar.addEventListener('pointermove',e=>{
    if(!drag||e.pointerId!==drag.id)return;
    const view=panel.ownerDocument.defaultView||window;
    const maxL=Math.max(0,view.innerWidth-panel.offsetWidth);
    const maxT=Math.max(0,view.innerHeight-Math.min(panel.offsetHeight,48));
    const left=Math.min(Math.max(0,e.clientX-drag.dx),maxL);
    const top=Math.min(Math.max(0,e.clientY-drag.dy),maxT);
    panel.style.left=left+'px';
    panel.style.top=top+'px';
    panel.style.right='auto';
    panel.style.bottom='auto';
  });
  const end=e=>{if(drag&&(!e||e.pointerId===drag.id))drag=null};
  bar.addEventListener('pointerup',end);
  bar.addEventListener('pointercancel',end);
}
function bindCleaningFeeCheatsheet(panel){
  if(!panel||panel.dataset.bound)return;
  panel.dataset.bound='1';
  panel.addEventListener('input',e=>e.stopPropagation());
  panel.addEventListener('change',e=>e.stopPropagation());
  panel.addEventListener('click',e=>e.stopPropagation());
  const list=panel.querySelector('#cleaning-fee-cheatsheet-body');
  if(list)list.addEventListener('click', onCleaningFeeCheatsheetLocations);
  const show=panel.querySelector('#cleaning-fee-cheatsheet-show');
  if(show)show.onclick=()=>loadCleaningFeeCheatsheet().catch(e=>{const err=panel.querySelector('#cleaning-fee-cheatsheet-error');if(err)err.textContent=e.message});
  const close=panel.querySelector('#cleaning-fee-cheatsheet-close');
  if(close)close.onclick=()=>{
    if(cleaningFeeCheatsheetExternalAlive()){
      cleaningFeeCheatsheetRestoreHidden=true;
      closeCleaningFeeCheatsheetWindow();
    }
    const back=cleaningFeeCheatsheetPanel()||panel;
    if(back)back.hidden=true;
  };
  const filter=panel.querySelector('#cleaning-fee-cheatsheet-filter');
  if(filter)filter.oninput=e=>{e.stopPropagation();renderCleaningFeeCheatsheetRows()};
  const popout=panel.querySelector('#cleaning-fee-cheatsheet-popout');
  if(popout)popout.onclick=()=>openCleaningFeeCheatsheetWindow();
  bindCleaningFeeCheatsheetDrag(panel);
}
async function loadCleaningFeeCheatsheet(){
  const panel=cleaningFeeCheatsheetPanel();
  const err=panel?panel.querySelector('#cleaning-fee-cheatsheet-error'):null;
  if(err)err.textContent='';
  if(!data.isAdmin)throw Error('顧客台帳カンペは管理者が利用できます。');
  if(!cid())throw Error('先に顧客を選択してください。');
  const ledgerFile=panel?.querySelector('#cleaning-fee-ledger-file')?.files?.[0];
  const productFile=panel?.querySelector('#cleaning-fee-product-file')?.files?.[0];
  const tooBig=[cleaningFeeUploadLimitError(ledgerFile,'dbo_M_顧客台帳'),cleaningFeeUploadLimitError(productFile,'dbo_M_商品マスタ')].filter(Boolean);
  if(tooBig.length)throw Error(tooBig.join(' '));
  if(ledgerFile){
    cleaningFeeCheatsheet.encoded=await encodeCleaningFeeFile(ledgerFile);
    cleaningFeeCheatsheet.filename=ledgerFile.name||'dbo_M_顧客台帳.csv';
  }
  if(!cleaningFeeCheatsheet.encoded)throw Error('dbo_M_顧客台帳のファイルを選択してください。');
  const payload={action:'cleaning_fees_import_preview',customer_id:cid(),file:cleaningFeeCheatsheet.encoded,filename:cleaningFeeCheatsheet.filename,all_codes:true};
  if(productFile){
    payload.product_file=await encodeCleaningFeeFile(productFile);
    payload.product_filename=productFile.name||'dbo_M_商品マスタ.csv';
  }
  let result;
  try{result=await api(payload)}
  catch(e){
    const msg=String(e&&e.message||'');
    if(msg==='Failed to fetch'||msg==='NetworkError when attempting to fetch resource.')throw Error('送信できませんでした。顧客台帳と商品マスタは、それぞれ15MB以下にしてください。');
    throw e;
  }
  renderCleaningFeeCheatsheet(result);
}
function renderCleaningFeeCheatsheet(result){
  const panel=cleaningFeeCheatsheetPanel();
  const err=panel?panel.querySelector('#cleaning-fee-cheatsheet-error'):null;
  if(err)err.textContent='';
  cleaningFeeCheatsheet.items=result.ledger_items||[];
  cleaningFeeCheatsheet.loaded=true;
  cleaningFeeCheatsheet.openKey='';
  if(panel&&cleaningFeeCheatsheetAllowed(mode, data&&data.isAdmin))panel.hidden=false;
  renderCleaningFeeCheatsheetRows();
}
function renderCleaningFeeCheatsheetRows(){
  const panel=cleaningFeeCheatsheetPanel();
  if(!panel)return;
  const body=panel.querySelector('#cleaning-fee-cheatsheet-body');
  const count=panel.querySelector('#cleaning-fee-cheatsheet-count');
  if(!body)return;
  const term=panel.querySelector('#cleaning-fee-cheatsheet-filter')?.value||'';
  const all=cleaningFeeCheatsheet.items||[];
  const items=cleaningFeeCheatsheetVisible(all, term);
  if(count)count.textContent=cleaningFeeCheatsheet.loaded?cleaningFeeCheatsheetCountLabel(items.length, all.length, term):'';
  if(!all.length){body.innerHTML='';return}
  const openKey=cleaningFeeCheatsheet.openKey||'';
  body.innerHTML='<table class="cleaning-fee-cheatsheet-table"><thead>'+cleaningFeeCheatsheetHeadHtml()+'</thead><tbody>'+items.map((item,index)=>{
    const open=openKey&&openKey===cleaningFeeCheatsheetRowKey(item);
    const button='<button type="button" data-cheatsheet-locations="'+index+'">'+esc(cleaningFeeCheatsheetLocationButton(item))+'</button>';
    const detail=open?'<tr class="cleaning-fee-cheatsheet-location-row"><td colspan="5">'+cleaningFeeCheatsheetLocationPanel(item)+'</td></tr>':'';
    return '<tr><td>'+esc(item.old_product_code||'')+'</td><td>'+esc(item.old_product_name||'')+'</td><td>'+esc(formatCleaningFee(item.price1))+'</td><td>'+esc(cleaningFeeCheatsheetPrice2Text(item.price2))+'</td><td>'+button+'</td></tr>'+detail;
  }).join('')+'</tbody></table>';
}

function saveContract(update){capture();const companyEdit=typeof companyContractEdit!=='undefined'&&companyContractEdit;const companyMode=typeof companyContractMode==='function'&&companyContractMode();if(sharedPage&&(companyEdit||(typeof usesCompanyContracts==='function'&&usesCompanyContracts(typeof draft!=='undefined'?draft:null)))){if(typeof ensureCompanyContracts==='function')ensureCompanyContracts();if(typeof companyContractEdit!=='undefined')companyContractEdit=true}else if(!dep())return notify('先に部署を追加してください。');if(!$('#contract-form').reportValidity())return;const v={service_type:$('#contract-service').value,default_ownership:$('#contract-service').value==='CL'?'顧客所有':'自社所有',start_date:$('#contract-start').value,end_date:$('#contract-end').value,notes:$('#contract-notes').value,barcode_color:update?(contract()?.barcode_color||''):'',name_color:update?(contract()?.name_color||''):'',name:$('#contract-name').value.trim(),kind:$('#contract-service').value==='レンタル'?'個人レンタル':$('#contract-service').value==='リース'?'リース':'その他',default_qty:orderQuantity({service_type:$('#contract-service').value})?null:Number($('#contract-qty').value),active:update&&savedContract()?$('#contract-active').checked:true};if(update){if(!contract())return;Object.assign(contract(),v);if(orderQuantity(contract()))contract().uniforms.forEach(u=>u.default_qty=null);else contract().uniforms.forEach(u=>{if(u.default_qty==null)u.default_qty=v.default_qty});if((typeof companyContractMode==='function'&&companyContractMode())||(typeof companyContractEdit!=='undefined'&&companyContractEdit)){if(typeof expandCompanyContracts==='function'&&typeof draft!=='undefined')expandCompanyContracts(draft)}}else{const uniforms=sharedPage?[...pickedNew].flatMap(id=>{const h=data.handles.find(h=>String(h.id)===id&&h.customer_id===cid());return h?[{id:uid(),customer_product_id:h.id,product_id:h.product_id,display_name:'',description:'',default_qty:v.default_qty,sort_order:0,photo:'',active:true}]:[]}):[];uniforms.forEach((u,i)=>u.sort_order=i+1);const k={...v,id:uid(),uniforms};if((typeof companyContractEdit!=='undefined'&&companyContractEdit)||(typeof companyContractMode==='function'&&companyContractMode())){draft.company_contracts.push(k);if(typeof expandCompanyContracts==='function')expandCompanyContracts(draft)}else dep().contracts.push(k);if(sharedPage){deptPanel='edit';pickedNew.clear();$('#new-contract-product-options').innerHTML='';$('#contract-product-bulk').open=false;}touch();renderContracts();$('#contract').value=k.id;changeContract();$('#contract-form').reset();$('#contract-active-control').hidden=true;$('#dept-form').reset();$('#contract-name').focus();return}touch();renderContracts()}
$('#contract-service').onchange=()=>{$('#contract-ownership').value=orderQuantity({service_type:$('#contract-service').value})?'顧客所有':'自社所有';syncContractQuantity()};
$('#contract-form').onsubmit=e=>{e.preventDefault();saveContract(false)};$('#update-contract').onclick=()=>saveContract(true);
$('#setting-search').oninput=renderPicker;$('#setting-product').onchange=sizes;$('#new-uniform').onclick=()=>{if(discardEditor())newUniform()};$('#clear-photo').onclick=()=>{photo='';$('#uniform-photo').value='';showPhoto();touch();pendingEditors.add('uniform-form')};
$('#uniform-photo').onchange=async()=>{const f=$('#uniform-photo').files[0];if(!f)return;try{if(f.size>15000000)throw Error('写真は15MB以下を選んでください。');const img=await createImageBitmap(f);const cv=document.createElement('canvas'),ratio=Math.min(1,1000/Math.max(img.width,img.height));cv.width=Math.round(img.width*ratio);cv.height=Math.round(img.height*ratio);const ctx=cv.getContext('2d');ctx.fillStyle='white';ctx.fillRect(0,0,cv.width,cv.height);ctx.drawImage(img,0,0,cv.width,cv.height);img.close();photo=cv.toDataURL('image/jpeg',0.82);showPhoto();touch();pendingEditors.add('uniform-form')}catch(e){notify(e.message||'写真を読み取れませんでした。')}};
$('#uniform-form').onsubmit=e=>{e.preventDefault();if(!contract())return notify('先に部署と契約を追加してください。');capture();const hid=Number($('#setting-product').value),h=data.handles.find(x=>x.id===hid&&x.customer_id===cid());if(!h)return notify('この顧客の制服を選んでください。');const rows=contract().uniforms;if(rows.some(x=>x.customer_product_id===hid&&x.id!==editing))return notify('この制服はすでに契約にあります。編集を押してください。');const hem=$('#hem-processing')?.checked||false,days=Number($('#processing-days')?.value||0);if(hem&&!(days>=1&&days<=365))return notify('裾上げ（他）の加工日数を1〜365日で入力してください。');const v={id:editing||uid(),customer_product_id:hid,product_id:h.product_id,display_name:$('#display-name').value,description:$('#uniform-description').value,default_qty:orderQuantity(contract())?null:Number($('#uniform-qty').value),sort_order:Number($('#uniform-sort').value),photo,active:$('#uniform-active').checked,hem_processing:hem,processing_days:hem?days:0};const old=rows.find(x=>x.id===editing);if(old)Object.assign(old,v);else rows.push(v);touch();renderAssignments();newUniform();notify('編集中の設定に追加しました。最後に「契約・制服の設定を保存」を押してください。')};
document.addEventListener('click',e=>{const b=e.target.closest('button');if(!b)return;if(b.dataset.unlink){if(!confirm('この契約から制服を外しますか？'))return;capture();contract().uniforms=contract().uniforms.filter(x=>x.id!==b.dataset.unlink);touch();renderAssignments();newUniform()}if(b.dataset.editUniform){const u=contract()?.uniforms.find(x=>x.id===b.dataset.editUniform);if(!u)return;editing=u.id;$('#uniform-form').hidden=false;$('#setting-search').value='';renderPicker();$('#setting-product').value=u.customer_product_id||'';sizes();$('#display-name').value=u.display_name;$('#uniform-description').value=u.description;$('#uniform-qty').value=u.default_qty;$('#uniform-sort').value=u.sort_order;$('#uniform-active').checked=u.active;if($('#hem-processing')){$('#hem-processing').checked=!!u.hem_processing;$('#processing-days').value=u.processing_days||'';syncHemFields()}photo=u.photo;showPhoto();$('#save-uniform').textContent='この制服の変更を適用';syncContractQuantity();$('#uniform-form').scrollIntoView({block:'center',behavior:'smooth'})}});
let selectedScope='';$('#scope-select').onchange=()=>{const next=$('#scope-select').value;if(!leave()){$('#scope-select').value=selectedScope;return}selectedScope=next;draft=profile()?clone(profile().draft):null;renderDepartments()};function applyInheritanceMode(){const disabled=inherited();document.querySelectorAll('#settings .settings-grid input,#settings .settings-grid select,#settings .settings-grid textarea,#settings .settings-grid button,#uniform-form input,#uniform-form textarea,#uniform-form select,#uniform-form button,#setting-list button,#contract-products-add,#contract-registration form input,#contract-registration form select,#contract-registration form textarea,#contract-registration form button').forEach(e=>{if(!e.closest('#inheritance-panel')&&!e.closest('#contract-product-options'))e.disabled=disabled});if(disabled)document.querySelectorAll('#contract-product-options input').forEach(e=>e.disabled=true);$('#inheritance-panel').querySelectorAll('button').forEach(e=>e.disabled=!draft||busy);$('#registered-contracts').querySelectorAll('button').forEach(e=>e.disabled=!draft||busy||(disabled&&e.classList.contains('dept-mut')));syncSaveButton();syncContractQuantity()}$('#inheritance-mode').onchange=()=>{if(!profile()?.node_id)return;if($('#inheritance-mode').value==='inherit'){if(changed&&!confirm('独自の編集内容をやめ、上位の設定を使いますか？')){$('#inheritance-mode').value='custom';return}draft=clone(profile().parent_config);editingInheritanceMode='inherit';renderDepartments()}else{editingInheritanceMode='custom';applyInheritanceMode()}touch();renderInheritanceActions();renderContractProductOptions();renderContractDiagram()};
$('#inheritance-custom').onclick=()=>{$('#inheritance-mode').value='custom';$('#inheritance-mode').onchange()};$('#inheritance-reset').onclick=()=>{$('#inheritance-mode').value='inherit';$('#inheritance-mode').onchange()};$('#inheritance-parent').onclick=()=>{const node=data.organizations?.nodes.find(n=>n.id===profile()?.node_id),parent=data.organizations?.nodes.find(n=>n.id===node?.parent_id);$('#scope-select').value=parent?.kind==='company'?'':parent?.id||'';$('#scope-select').onchange()};
async function persist(action){if(busy||!draft)return;if(needsLegacyCompanyMergeConfirm()&&!confirm('部署ごとの契約を会社の契約にまとめます'))return;if(sharedPage&&pendingEditors.size){const pending=new Set(pendingEditors);if([...pending].some(id=>!['contract-form','uniform-form'].includes(id)))return notify('入力中の部署を追加・変更してから保存してください。');if(pending.has('contract-form')&&!$('#contract-form').reportValidity())return;if(pending.has('uniform-form')){if(!$('#uniform-form').reportValidity())return;$('#uniform-form').requestSubmit();if(pendingEditors.has('uniform-form'))return}if(pending.has('contract-form')){const name=$('#contract-name').value.trim();if(!name)return;if(deptPanel==='edit'&&!contract())return;saveContract(deptPanel==='edit');if(pendingEditors.has('contract-form'))return}}if(pendingEditors.size)return notify('入力中の部署・契約・制服は、各欄の追加／変更を押してから保存してください。');capture();busy=true;document.querySelectorAll('#settings input,#settings select,#settings textarea,#settings button,#fees input,#fees select,#fees textarea,#fees button,.context select,#customer-search,#customer-list-open,[data-tab]').forEach(b=>b.disabled=true);try{const storedDraft=profile()?.draft;let storedForFees=storedDraft;if(usesCompanyContracts(draft)&&!usesCompanyContracts(storedDraft)){storedForFees=clone(storedDraft||{});storedForFees.company_contracts=Array.isArray(storedForFees.company_contracts)?storedForFees.company_contracts:[];promoteLegacyContracts(storedForFees)}const storedFees=feeSnapshot(storedForFees);const nextFees=feeSnapshot(draft);const feeLines=feeDiffLines(storedFees,nextFees);let confirmed=false;if(sharedPage&&feeLines.length){if(!data.isAdmin){/* 非管理者はサーバーが料金を維持 */}else{if(!confirm('クリーニング料金が変わります。保存しますか？\n\n'+feeLines.slice(0,30).join('\n')+(feeLines.length>30?'\n…他'+(feeLines.length-30)+'件':''))){busy=false;document.querySelectorAll('#settings input,#settings select,#settings textarea,#settings button,#fees input,#fees select,#fees textarea,#fees button,.context select,#customer-search,#customer-list-open,[data-tab]').forEach(b=>b.disabled=false);applyInheritanceMode();return}confirmed=true}}data=await api({action:sharedPage?'department_library':action,customer_id:cid(),version:profile().version,config:sharedPage?collapseCompanyContracts(cleanConfig(draft)):draft,node_id:profile().node_id||null,inheritance_mode:$('#inheritance-mode').value,parent_config:profile().node_id?cleanConfig(profile().parent_config):null,confirmed});changed=false;editingInheritanceMode=null;draft=clone(profile().draft);renderSettings();if(mode==='fees')renderFees();window.dispatchEvent(new Event('web-request-data'));notify(mode==='fees'&&action==='save'?'クリーニング料金を保存しました。':action==='publish'?'依頼画面に反映しました。':action==='pause'?'受付を停止しました。':'契約・制服の設定を保存しました。')}catch(e){notify(e.message)}finally{busy=false;document.querySelectorAll('#settings input,#settings select,#settings textarea,#settings button,#fees input,#fees select,#fees textarea,#fees button,.context select,#customer-search,#customer-list-open,[data-tab]').forEach(b=>b.disabled=false);applyInheritanceMode();if(mode==='fees')renderFees()}}
$('#save-settings').onclick=()=>persist('save');$('#publish-settings').onclick=()=>persist('publish');$('#pause-settings').onclick=()=>{if(confirm('この顧客の依頼画面の表示を停止しますか？'))persist('pause')};$('#reload-settings').onclick=()=>{if(leave())loadSettings().catch(e=>notify(e.message))};
window.addEventListener('beforeunload',e=>{if(changed){e.preventDefault();e.returnValue=''}});
// Search changes only the candidates; selecting a candidate changes the customer.
let customerMatches=[],customerCursor=-1,customerListTarget=null;
const normalizeCustomer=s=>String(s).normalize('NFKC').toLocaleLowerCase().replace(/\s+/g,' ').trim();
// Japanese name collation: numbers, Latin letters, kana, then kanji.
// Corporate designators affect neither placement nor the displayed customer name.
function customerDisplayName(customer){return window.WebRequestOrganization?.customerLabel(customer.id)||customer.name}
function customerOptions(rows){return (sharedPage?'<option value="">顧客を選択してください</option>':'')+rows.map(x=>`<option value="${x.id}">${esc(customerDisplayName(x))}</option>`).join('')}
function customerSortName(name){return String(name).normalize('NFKC').replace(/株式会社|有限会社|\(\s*[株有]\s*\)/g,'').trim()}
function customerReadingName(c){const name=customerSortName(customerDisplayName(c));if(!/^\p{Script=Han}/u.test(name))return name;const reading=customerSortName(c.kana||'');return /^[ぁ-ゖァ-ヺ]/u.test(reading)?reading:name}
function sortedCustomers(all=false){const collator=new Intl.Collator('ja',{numeric:true,sensitivity:'base'});return [...data.customers].filter(x=>all||(window.WebRequestOrganization?.matchesCustomer(x.id)??true)).sort((a,b)=>collator.compare(customerReadingName(a),customerReadingName(b))||collator.compare(a.name,b.name)||a.id-b.id)}
function syncCustomerSearch(){const selected=data.customers.find(x=>x.id===cid());$('#customer-search').value=selected?customerDisplayName(selected):'';closeCustomerSearch()}
function closeCustomerSearch(){$('#customer-options').hidden=true;$('#customer-search').setAttribute('aria-expanded','false');$('#customer-search').removeAttribute('aria-activedescendant');customerCursor=-1}
function customerCandidates(all=false){const term=all?'':normalizeCustomer($('#customer-search').value);customerMatches=sortedCustomers().filter(x=>normalizeCustomer(customerDisplayName(x)+' '+x.name+' '+(x.kana||'')).includes(term));customerCursor=-1;$('#customer-options').innerHTML=customerMatches.length?customerMatches.map((x,i)=>`<div id="customer-option-${i}" role="option" aria-selected="${x.id===cid()}" data-customer-id="${x.id}">${esc(customerDisplayName(x))}</div>`).join(''):'<div class="customer-no-match" role="status">一致する顧客がありません</div>';$('#customer-options').hidden=false;$('#customer-search').setAttribute('aria-expanded','true');$('#customer-search').removeAttribute('aria-activedescendant')}
function chooseCustomer(id){$('#customer').value=String(id);$('#customer').onchange();closeCustomerSearch()}
$('#customer-search').addEventListener('focus',()=>{customerCandidates(true);$('#customer-search').select()});
$('#customer-search').addEventListener('input',e=>{if(!e.isComposing)customerCandidates()});
$('#customer-search').addEventListener('compositionend',()=>customerCandidates());
$('#customer-search').addEventListener('keydown',e=>{if(e.isComposing)return;if(e.key==='Escape'){e.preventDefault();syncCustomerSearch();return}if(e.key==='ArrowDown'||e.key==='ArrowUp'){e.preventDefault();if($('#customer-options').hidden)customerCandidates(true);if(!customerMatches.length)return;customerCursor=Math.max(0,Math.min(customerMatches.length-1,customerCursor+(e.key==='ArrowDown'?1:-1)));document.querySelectorAll('#customer-options [role=option]').forEach((x,i)=>x.classList.toggle('highlighted',i===customerCursor));const option=$('#customer-option-'+customerCursor);$('#customer-search').setAttribute('aria-activedescendant',option.id);option.scrollIntoView({block:'nearest'})}if(e.key==='Enter'&&!$('#customer-options').hidden){e.preventDefault();if(customerCursor>=0)chooseCustomer(customerMatches[customerCursor].id);else if(customerMatches.length===1)chooseCustomer(customerMatches[0].id)}});
$('#customer-options').addEventListener('pointerdown',e=>{const option=e.target.closest('[data-customer-id]');if(!option)return;e.preventDefault();chooseCustomer(Number(option.dataset.customerId))});
$('#customer-search').addEventListener('blur',syncCustomerSearch);
function customerGroup(name){let ch=customerSortName(name).normalize('NFD')[0]||'';if(/[0-9]/.test(ch))return '数字';if(/[a-z]/i.test(ch))return ch.toUpperCase();if(ch>='ァ'&&ch<='ヶ')ch=String.fromCharCode(ch.charCodeAt(0)-0x60);const kanaRows=[['あ行','ぁあぃいぅうぇえぉお'],['か行','かきくけこゕゖ'],['さ行','さしすせそ'],['た行','たちっつてと'],['な行','なにぬねの'],['は行','はひふへほ'],['ま行','まみむめも'],['や行','ゃやゅゆょよ'],['ら行','らりるれろ'],['わ行','ゎわゐゑをん']];return kanaRows.find(x=>x[1].includes(ch))?.[0]||(/\p{Script=Han}/u.test(ch)?'読み未登録':'その他')}
function renderCustomerList(){const term=normalizeCustomer($('#customer-list-search').value),rows=sortedCustomers(!!customerListTarget).filter(x=>normalizeCustomer(customerDisplayName(x)+' '+x.name+' '+(x.kana||'')).includes(term)),groups=new Map(),order=['数字',...'ABCDEFGHIJKLMNOPQRSTUVWXYZ','あ行','か行','さ行','た行','な行','は行','ま行','や行','ら行','わ行','読み未登録','その他'];for(const row of rows){const group=customerGroup(customerReadingName(row));if(!groups.has(group))groups.set(group,[]);groups.get(group).push(row)}const shown=order.filter(x=>groups.has(x));$('#customer-list-count').textContent=rows.length+'件 / 全'+data.customers.length+'件';$('#customer-list-index').innerHTML=shown.map((g,i)=>`<button type="button" data-customer-group="customer-group-${i}">${esc(g)} <small>${groups.get(g).length}</small></button>`).join('');$('#customer-list-grid').innerHTML=rows.length?shown.map((g,i)=>`<section class="customer-group" id="customer-group-${i}" aria-labelledby="customer-group-title-${i}"><h3 id="customer-group-title-${i}">${esc(g)}<span>${groups.get(g).length}件</span></h3><div class="customer-group-items">${groups.get(g).map(x=>`<button type="button" data-list-customer="${x.id}" aria-pressed="${x.id===(customerListTarget?customerListTarget.selectedId():cid())}">${esc(customerDisplayName(x))}${x.id===(customerListTarget?customerListTarget.selectedId():cid())?'<small>選択中</small>':''}</button>`).join('')}</div></section>`).join(''):'<p class="customer-no-match">一致する顧客がありません。</p>';$('#customer-list-grid').scrollTop=0}
$('#customer-list-index').addEventListener('click',e=>{const b=e.target.closest('[data-customer-group]');if(!b)return;const group=document.getElementById(b.dataset.customerGroup),container=$('#customer-list-grid');container.scrollTo({top:group.getBoundingClientRect().top-container.getBoundingClientRect().top+container.scrollTop-4,behavior:'smooth'})});
function openCustomerList(target=null){if(busy)return;customerListTarget=target;closeCustomerSearch();$('#customer-list-search').value='';renderCustomerList();if(!$('#customer-list').open)$('#customer-list').showModal();$('#customer-list-search').focus()}
$('.customer-picker').addEventListener('contextmenu',e=>{e.preventDefault();openCustomerList()});
$('#customer-list-open').onclick=()=>openCustomerList();
$('#customer-list-close').onclick=()=>$('#customer-list').close();
$('#customer-list').addEventListener('click',e=>{if(e.target===$('#customer-list')){const r=e.target.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)e.target.close()}});
$('#customer-list').addEventListener('close',()=>{closeCustomerSearch();customerListTarget?.close?.()});
$('#customer-list-search').addEventListener('input',e=>{if(!e.isComposing)renderCustomerList()});
$('#customer-list-search').addEventListener('compositionend',renderCustomerList);
$('#customer-list-grid').addEventListener('click',e=>{const b=e.target.closest('[data-list-customer]');if(!b)return;const id=Number(b.dataset.listCustomer);if(customerListTarget){customerListTarget.select(id);if(customerListTarget.selectedId()===id)$('#customer-list').close()}else{chooseCustomer(id);if(cid()===id)$('#customer-list').close()}});
window.WebRequestDesk={addCartItem:item=>{cart.push(item);renderCart()},syncCommonCustomer:syncSharedLink,syncWebSettingsBody,openCustomerList,getCustomers:()=>sortedCustomers(true),getData:()=>data,getMode:()=>mode,notify,tab,dirty:()=>changed,loadSettings,previewOrganizationSites:async(customer_id,file)=>api({action:'organization_site_import_preview',customer_id,file:await encodeExcel(file)}),saveOrganization:async(org,version,opts={})=>{await api({action:'organization',organization:org,version,...(opts.backup?{backup:true}:{})});await loadSettings()},refreshCustomers:()=>{if(!leave())return false;const old=$('#customer').value;$('#customer').innerHTML=customerOptions(sortedCustomers())||'<option value="">該当する拠点がありません</option>';if([...$('#customer').options].some(x=>x.value===old))$('#customer').value=old;$('#customer').onchange();return true},selectCustomer:chooseCustomer,selectedCustomerId:()=>cid(),mergeDirectoryCustomers,openDirectoryCustomer};

// Bulk store settings: select many sites on the diagram (drag / click in bulk mode) and copy one node's
// saved departments, contracts and uniforms to them in one server transaction.
function bulkNode(id){return (data.organizations?.nodes||[]).find(n=>n.id===id)}
function bulkProfile(id){return id?data.scopeProfiles?.find(x=>x.customer_id===cid()&&x.node_id===id):baseProfile()}
function bulkCards(){return [...document.querySelectorAll('#contract-diagram .contract-node[data-kind="site"]:not(:disabled)')]}
function bulkSummary(cfg){const rows=(cfg?.departments||[]).flatMap(d=>d.contracts.filter(k=>k.active).map(k=>`${d.name} ／ ${k.name}（制服${k.uniforms.length}種類・計${k.uniforms.reduce((n,u)=>n+(Number(u.default_qty)||0),0)}枚）`));return rows.length?rows.join('、'):'契約未設定'}
function bulkSetMode(on){bulkMode=on;const box=$('#bulk-mode');if(box)box.checked=on;document.body.classList.toggle('bulk-mode',on)}
function bulkInit(){
 if(!sharedPage||$('#bulk-bar')||!$('#contract-diagram'))return;
 const bar=document.createElement('div');bar.id='bulk-bar';bar.className='bulk-bar';
 bar.innerHTML='<label class="bulk-toggle"><input type="checkbox" id="bulk-mode"> まとめて設定</label><button type="button" id="bulk-all">全選択</button><button type="button" id="bulk-none">全解除</button><strong id="bulk-count" role="status" aria-live="polite"></strong><label class="bulk-source-field">呼び出す設定<select id="bulk-source"></select></label><div id="bulk-departments"></div><button type="button" class="primary" id="bulk-apply">選択した拠点に設定</button><p class="small" id="bulk-source-summary"></p><p class="small">図の空いている所からドラッグで囲むと、拠点をまとめて選べます。「まとめて設定」がオンの間は、拠点カードを押すと選択／解除します（Ctrl＋クリックでも可）。カードを開いて編集するときはオフにしてください。</p>';
 $('#contract-diagram').before(bar);
 // Selecting stores is not an edit: keep these controls out of the settings change tracking.
 bar.addEventListener('input',e=>e.stopPropagation());
 $('#bulk-mode').onchange=e=>{bulkSetMode(e.target.checked);bulkRefresh()};
 $('#bulk-all').onclick=()=>{bulkCards().forEach(b=>bulkSelected.add(b.dataset.contractNode));bulkSetMode(true);bulkRefresh()};
 $('#bulk-none').onclick=()=>{bulkSelected.clear();bulkRefresh()};
 $('#bulk-source').onchange=e=>{bulkSource=e.target.value;bulkDepartments=null;bulkRefresh()};
 $('#bulk-departments').onchange=()=>{bulkDepartments=new Set([...$('#bulk-departments').querySelectorAll('input:checked')].map(e=>e.value))};$('#bulk-apply').onclick=bulkConfirm;
 const box=$('#contract-diagram');
 box.addEventListener('pointerdown',e=>{
  if(e.button!==0||e.pointerType==='touch'||busy||e.target.closest('.contract-node,button,input,select,a,label'))return;
  const r=box.getBoundingClientRect();if(e.clientX-r.left>=box.clientWidth||e.clientY-r.top>=box.clientHeight)return;
  bulkDrag={x:e.clientX-r.left+box.scrollLeft,y:e.clientY-r.top+box.scrollTop,cx:e.clientX,cy:e.clientY,moved:false,base:new Set(bulkSelected),hits:new Set(),invert:e.ctrlKey||e.metaKey};
  box.setPointerCapture(e.pointerId);e.preventDefault()});
 box.addEventListener('pointermove',e=>{
  if(!bulkDrag)return;bulkDrag.cx=e.clientX;bulkDrag.cy=e.clientY;
  const r=box.getBoundingClientRect();
  if(e.clientY>r.bottom-28)box.scrollTop+=18;else if(e.clientY<r.top+28)box.scrollTop-=18;
  if(e.clientX>r.right-28)box.scrollLeft+=18;else if(e.clientX<r.left+28)box.scrollLeft-=18;
  bulkDragUpdate()});
 const end=e=>{if(!bulkDrag)return;const drag=bulkDrag;bulkDrag=null;box.classList.remove('bulk-dragging');box.querySelector('.bulk-rect')?.remove();
  if(drag.moved&&drag.hits.size){bulkSelected.clear();bulkDragResult(drag).forEach(id=>bulkSelected.add(id));bulkSetMode(true)}bulkRefresh()};
 box.addEventListener('pointerup',end);box.addEventListener('pointercancel',end);
}
function bulkDragResult(drag){const out=new Set(drag.base);for(const id of drag.hits){if(drag.invert&&drag.base.has(id))out.delete(id);else out.add(id)}return out}
function bulkDragUpdate(){
 const box=$('#contract-diagram'),d=bulkDrag,r=box.getBoundingClientRect();
 const x=d.cx-r.left+box.scrollLeft,y=d.cy-r.top+box.scrollTop;
 if(!d.moved&&Math.abs(x-d.x)+Math.abs(y-d.y)<6)return;d.moved=true;box.classList.add('bulk-dragging');
 let rect=box.querySelector('.bulk-rect');if(!rect){rect=document.createElement('div');rect.className='bulk-rect';box.append(rect)}
 const left=Math.min(x,d.x),top=Math.min(y,d.y),right=Math.max(x,d.x),bottom=Math.max(y,d.y);
 Object.assign(rect.style,{left:left+'px',top:top+'px',width:(right-left)+'px',height:(bottom-top)+'px'});
 d.hits.clear();
 for(const b of bulkCards()){const c=b.getBoundingClientRect(),cl=c.left-r.left+box.scrollLeft,ct=c.top-r.top+box.scrollTop;if(cl<right&&cl+c.width>left&&ct<bottom&&ct+c.height>top)d.hits.add(b.dataset.contractNode)}
 const preview=bulkDragResult(d);bulkCards().forEach(b=>b.classList.toggle('bulk-selected',preview.has(b.dataset.contractNode)));bulkCount(preview.size)}
function bulkCount(n){const el=$('#bulk-count');if(el)el.textContent=n?`選択中：${n}拠点`:'拠点を選択していません'}
let assignmentDepartments=new Set(),assignmentCustomer=null;
function registrationNodes(){return (data.organizations?.nodes||[]).filter(n=>n.customer_id===cid()&&(n.kind==='site'||n.kind==='company'&&companyPersonnel())&&data.allowedNodeIds?.includes(n.id))}
function sizeDepartmentAssignment(){const panel=$('#department-assignment-panel'),list=$('#assign-departments'),diagram=$('#contract-diagram');if(!panel||!list||!diagram)return;if(innerWidth<=1000){list.style.height='160px';return}const other=panel.getBoundingClientRect().height-list.getBoundingClientRect().height,available=Math.max(0,diagram.getBoundingClientRect().height-other);list.style.height=Math.min(list.scrollHeight+2,available)+'px'}
let assignmentSizeObserver=null;window.addEventListener('resize',()=>requestAnimationFrame(sizeDepartmentAssignment));
function renderDepartmentAssignment(){
 if(!sharedPage||!$('#contract-diagram'))return;if($('#bulk-bar'))$('#bulk-bar').hidden=true;
 let panel=$('#department-assignment-panel');if(!panel){panel=document.createElement('aside');panel.id='department-assignment-panel';panel.className='request-record';const diagram=$('#contract-diagram'),wrap=document.createElement('div');wrap.className='department-assignment-layout';diagram.before(wrap);wrap.append(diagram,panel);panel.addEventListener('input',e=>e.stopPropagation());panel.addEventListener('change',e=>e.stopPropagation())}
 let imports=$('#diagram-excel-imports');if(!imports){imports=document.createElement('div');imports.id='diagram-excel-imports';imports.className='actions';$('#contract-diagram-panel h2').after(imports);imports.innerHTML='<button type="button" id="import-departments">Excel(顧客)から取り込み</button><button type="button" id="import-contract-departments">Excel(契約)から取り込み</button><button type="button" id="import-department-assign">Excel(顧客)から店舗へ割り当て</button><button type="button" id="import-contract-assign">Excel(契約)から店舗へ割り当て</button>';imports.addEventListener('click',e=>{if(e.target.id==='import-department-assign')importDepartmentAssignments();if(e.target.id==='import-contract-assign')importDepartmentAssignments(null,'contract');if(e.target.id==='import-departments')importDepartments('customer');if(e.target.id==='import-contract-departments')importDepartments('contract')})}imports.querySelectorAll('button').forEach(b=>b.disabled=busy||!data.manageCommonCustomerIds?.includes(cid()));
 if(!assignmentSizeObserver){assignmentSizeObserver=new ResizeObserver(()=>requestAnimationFrame(sizeDepartmentAssignment));assignmentSizeObserver.observe($('#contract-diagram'))}requestAnimationFrame(sizeDepartmentAssignment);
 const lib=data.departmentLibraries?.find(l=>l.customer_id===cid()),deps=(mode==='settings'?draft?.departments:null)||lib?.draft.departments||[],nodes=registrationNodes();if(assignmentCustomer!==cid()){assignmentCustomer=cid();assignmentDepartments=new Set()}assignmentDepartments=new Set([...assignmentDepartments].filter(id=>deps.some(d=>d.id===id)));const departmentScroll=$('#assign-departments')?.scrollTop||0;
 for(const id of [...bulkSelected])if(!nodes.some(n=>n.id===id))bulkSelected.delete(id);
 panel.innerHTML='<h3>部署を割り当て</h3><div class="assignment-dept-heading">部署（複数選択可） <span id="assignment-dept-count">'+assignmentDepartments.size+'件</span></div><div id="assign-departments" role="group" aria-label="割り当てる部署">'+(deps.length?deps.map(d=>`<div class="assignment-department-row"><label class="check"><input type="checkbox" value="${esc(d.id)}" ${assignmentDepartments.has(d.id)?'checked':''}>${esc(d.no_department?'部署なし（直接契約）':d.name)}</label></div>`).join(''):'<p class="small">下で部署を作成してください</p>')+'</div><p class="small">部署にチェックし、図で登録先を選択します。契約・制服も一緒に割り当てられます。</p><strong>'+bulkSelected.size+'件選択中</strong><div class="actions"><button type="button" id="assign-select-all">全て選択</button><button type="button" id="assign-select-none">選択解除</button></div><div class="actions"><button type="button" id="assign-add">選択先に入れる</button><button type="button" id="assign-remove">選択先から外す</button></div><p class="small">この操作は確認後に保存されます。部署の作成だけでは割り当てられません。</p>';
 $('#assign-departments').scrollTop=departmentScroll;$('#assign-departments').onchange=()=>{assignmentDepartments=new Set([...document.querySelectorAll('#assign-departments input:checked')].map(e=>e.value));renderContractDiagram()};$('#assign-select-all').onclick=()=>{nodes.forEach(n=>bulkSelected.add(n.id));renderContractDiagram()};$('#assign-select-none').onclick=()=>{bulkSelected.clear();renderContractDiagram()};
 for(const [id,op,all] of [['assign-add','add',false],['assign-remove','remove',false]]){$('#'+id).disabled=busy||!assignmentDepartments.size||(!all&&!bulkSelected.size);$('#'+id).onclick=()=>assignDepartment(op,all)}
 document.querySelectorAll('#contract-diagram [data-contract-node]').forEach(b=>{const n=nodes.find(n=>b.dataset.kind==='company'?n.kind==='company':n.id===b.dataset.contractNode);b.classList.toggle('bulk-selected',!!n&&bulkSelected.has(n.id));b.classList.toggle('department-assigned',!!n&&assignmentDepartments.size>0&&[...assignmentDepartments].every(id=>data.departmentAssignments?.find(a=>a.node_id===n.id)?.department_ids.includes(id)))});
}
async function assignDepartment(operation,all){if(busy)return;if(changed||pendingEditors.size)return notify('下の部署・契約の変更を先に保存してください。');const nodes=registrationNodes().filter(n=>all||bulkSelected.has(n.id)),lib=data.departmentLibraries?.find(l=>l.customer_id===cid());if(!nodes.length||!lib)return;if(!confirm('「'+lib.draft.departments.filter(d=>assignmentDepartments.has(d.id)).map(d=>d.name).join('、')+'」を'+nodes.map(n=>n.name).join('、')+' に'+(operation==='add'?'割り当てて保存':'割り当て解除して保存')+'しますか？'))return;busy=true;try{data=await api({action:'assign_department',customer_id:cid(),department_ids:[...assignmentDepartments],operation,library_version:lib.version,targets:nodes.map(n=>({node_id:n.id,version:data.departmentAssignments?.find(a=>a.node_id===n.id)?.version||0}))});draft=clone(profile().draft);renderDepartments();window.dispatchEvent(new Event('web-request-data'));notify('部署の割り当てを保存しました。')}catch(e){notify(e.message)}finally{busy=false;renderContractDiagram()}}
function bulkRefresh(){
 if(sharedPage){bulkInit();renderDepartmentAssignment();return}
 if(!sharedPage)return;bulkInit();if(!$('#bulk-bar'))return;
 const customer=data.customers.find(c=>c.id===cid());$('#bulk-bar').hidden=!customer||mode!=='settings';
 const nodes=(data.organizations?.nodes||[]).filter(n=>n.customer_id===cid()&&n.kind!=='company'&&bulkProfile(n.id));
 const options=[...(baseProfile()?[['','会社の保存済み部署（'+(customer?.name||'')+'）']]:[]),...nodes.filter(n=>n.kind==='site').map(n=>[n.id,'拠点：'+n.name+(bulkProfile(n.id)?.draft_mode==='custom'?'（個別設定）':'（共通設定を使用）')])];
 const select=$('#bulk-source');select.innerHTML=options.map(([v,l])=>`<option value="${esc(v)}">${esc(l)}</option>`).join('');
 if(bulkSource===null||!options.some(([v])=>v===bulkSource))bulkSource=options.some(([v])=>v===$('#scope-select').value)?$('#scope-select').value:(options[0]?.[0]??'');
 select.value=bulkSource;
 const available=bulkProfile(bulkSource)?.draft?.departments||[];if(bulkDepartments===null)bulkDepartments=new Set(available.map(d=>d.id));$('#bulk-departments').innerHTML='<strong>割り当てる部署</strong>'+available.map(d=>`<label class="check"><input type="checkbox" value="${esc(d.id)}" ${bulkDepartments.has(d.id)?'checked':''}>${esc(d.no_department?'部署なし（拠点の契約）':d.name)}</label>`).join('');$('#bulk-source-summary').textContent='部署に登録済みの契約・制服・枚数も一緒に設定します。チェックをすべて外すと、対象拠点の部署割り当てを解除します。';
 bulkCards().forEach(b=>b.classList.toggle('bulk-selected',bulkSelected.has(b.dataset.contractNode)));
 bulkCount(bulkSelected.size);$('#bulk-mode').checked=bulkMode;
 for(const id of ['bulk-mode','bulk-all','bulk-none','bulk-source'])$('#'+id).disabled=busy;
 $('#bulk-apply').disabled=busy||!bulkSelected.size||!options.length;
}
function bulkConfirm(){
 if(busy)return;const targets=[...bulkSelected].filter(id=>bulkProfile(id));
 if(!targets.length)return notify('設定する拠点を選んでください。');
 if(changed||pendingEditors.size)return notify('編集中の変更があります。先に保存するか「未保存の変更を取り消す」を押してから、まとめて設定してください。');
 const sid=bulkSource||'',src=bulkProfile(sid);if(!src)return notify('呼び出す設定を選んでください。');
 const assigned={...src.draft,departments:src.draft.departments.filter(d=>bulkDepartments?.has(d.id))};const key=c=>JSON.stringify(cleanConfig(c?.departments||[]));
 const rows=targets.map(id=>{const p=bulkProfile(id);return {id,p,name:bulkNode(id)?.name||id,same:key(p.draft)===key(assigned),custom:p.draft_mode==='custom'}});
 const changes=rows.filter(r=>!r.same),overwrite=changes.filter(r=>r.custom);
 if(!changes.length)return notify('選択した拠点は、すでに呼び出した設定と同じ内容です。');
 let dlg=$('#bulk-confirm');if(!dlg){dlg=document.createElement('dialog');dlg.id='bulk-confirm';document.body.append(dlg)}
 const srcName=sid?bulkNode(sid)?.name:'会社共通';
 dlg.innerHTML=`<h2>選択した拠点に設定</h2><p>呼び出す設定：<b>${esc(srcName)}</b><br><small>${esc(bulkSummary(assigned))}</small></p><p class="small">部署・契約・制服の内容を、選んだ拠点にそのまま設定します。納品先など他の設定は各拠点のままです。結果が上位の共通設定と同じになる拠点は「共通設定を使用」に戻ります。</p>${overwrite.length?`<p class="bulk-warn">${overwrite.length}拠点は、その拠点だけの設定（個別設定）があり、上書きされます。</p>`:''}<div class="bulk-table-wrap"><table class="bulk-table"><thead><tr><th>拠点</th><th>今の状態</th><th>今の内容</th><th>変更</th></tr></thead><tbody>${rows.map(r=>`<tr class="${r.same?'bulk-same':r.custom?'bulk-over':''}"><td>${esc(r.name)}</td><td>${r.custom?'個別設定':'共通設定を使用'}</td><td>${esc(bulkSummary(r.p.draft))}</td><td>${r.same?'変更なし':r.custom?'<b>個別設定を上書き</b>':'設定する'}</td></tr>`).join('')}</tbody></table></div>${overwrite.length?'<label class="bulk-ack"><input type="checkbox" id="bulk-ack"> 上書きされる内容を確認しました</label>':''}<p id="bulk-error" role="alert"></p><div class="dialog-actions"><button type="button" id="bulk-cancel">キャンセル</button><button type="button" class="primary" id="bulk-ok">${changes.length}拠点に設定する</button></div>`;
 const ok=$('#bulk-ok'),ack=$('#bulk-ack');ok.disabled=!!ack;if(ack)ack.onchange=()=>ok.disabled=!ack.checked;
 $('#bulk-cancel').onclick=()=>dlg.close();
 ok.onclick=async()=>{if(busy)return;busy=true;ok.disabled=true;$('#bulk-cancel').disabled=true;bulkRefresh();
  try{data=await api({action:'save_many',customer_id:cid(),source_node_id:sid||null,expected_departments:cleanConfig(src.draft.departments||[]),department_ids:assigned.departments.map(d=>d.id),targets:changes.map(r=>({node_id:r.id,version:r.p.version}))});
   changed=false;editingInheritanceMode=null;draft=profile()?clone(profile().draft):null;bulkSelected.clear();dlg.close();renderSettings();window.dispatchEvent(new Event('web-request-data'));notify(changes.length+'拠点に設定しました。')}
  catch(e){$('#bulk-error').textContent=e.message;notify(e.message);ok.disabled=!!ack&&!ack.checked}
  finally{busy=false;$('#bulk-cancel').disabled=false;applyInheritanceMode();syncSaveButton();renderContractDiagram()}};
 dlg.showModal()}
})();
