let currentUser=null;
let showTopMenu=true;
const roleNames={owner:'主管理者',sales:'営業',floor:'現場',floor2:'現場２',floor3:'現場３',warehouse:'倉庫担当'};
const accountRoot=document.createElement('section');accountRoot.id='authscreen';document.body.append(accountRoot);
const accountGaInline=location.pathname==='/general-admin';
const manageDialog=document.createElement(accountGaInline?'section':'dialog');manageDialog.id='accounts';document.body.append(manageDialog);
const secretDialog=document.createElement('dialog');secretDialog.id='secret';document.body.append(secretDialog);
let accountMode='login';
function clearDesk(){window.resetLabelBilling?.();window.resetPersonalFormatsPage?.();window.resetWebRequestsDesk?.();if(typeof resetRepair==='function')resetRepair();if(typeof DisplayMode!=='undefined'&&DisplayMode.resetCache)DisplayMode.resetCache();orders=[];view='all';$('#rows').innerHTML='';$('#stats').innerHTML='';$('#printarea').innerHTML='';const ship=$('#shipresult');if(ship){ship.textContent='';ship.className=''}const code=$('#shipcode');if(code)code.value='';for(const pickingFrame of document.querySelectorAll('#pickingdesk iframe,#barcodeissuedesk iframe,#rentaldesk iframe'))pickingFrame.src='about:blank';if(typeof resetLabelCards==='function')resetLabelCards();for(const id of ['search','status','from','to','author']){const el=$('#'+id);if(el)el.value=''}document.querySelectorAll('.nav[data-view]').forEach(n=>{n.hidden=false;n.classList.toggle('active',n.dataset.view==='all')});if(typeof resetMemos==='function')resetMemos();document.querySelectorAll('#markguide-open,#sizesheet-open,#markmanage,#requestweb-open,#rental-open,#common-contracts-open,#nav-web-requests,#nav-barcode-issue,#nav-rental-home,#nav-rental-wearers,#nav-rental-transfers,#nav-rental-fees,#nav-rental-data').forEach(n=>{n.hidden=true;n.classList.remove('active')});document.querySelectorAll('#desknav .navgroup,#markopsnav .navgroup').forEach(g=>{g.hidden=false});if(typeof listChrome==='function')listChrome()}
function applyRoleChrome(){const role=currentUser.role;const labelBarcodeAllowed=['owner','floor','floor2','floor3'].includes(role)||!!currentUser.manage;const labelWebBarcodeForm=$('#labelwebbarcodeform');if(labelWebBarcodeForm)labelWebBarcodeForm.hidden=!labelBarcodeAllowed;const labelBarcodeForm=$('#labelbarcodeform');if(labelBarcodeForm)labelBarcodeForm.hidden=!labelBarcodeAllowed;const labelTicketLegacyBarcodeForm=$('#labelticketlegacybarcodeform');if(labelTicketLegacyBarcodeForm)labelTicketLegacyBarcodeForm.hidden=!['owner','floor','floor2','floor3'].includes(role)&&!currentUser.manage;const rentalLink=document.querySelector('#rental-open');if(rentalLink)rentalLink.hidden=!(role==='owner'||role==='sales'||role==='warehouse'||!!currentUser.manage);const barcodeIssueNav=$('#nav-barcode-issue');if(barcodeIssueNav)barcodeIssueNav.hidden=!(role==='owner'||role==='sales'||role==='warehouse'||!!currentUser.manage);const rentalDeskAllowed=role==='owner'||role==='sales'||role==='warehouse'||!!currentUser.manage;document.querySelectorAll('#nav-rental-home,#nav-rental-wearers,#nav-rental-transfers,#nav-rental-fees,#nav-rental-data').forEach(n=>{n.hidden=!rentalDeskAllowed});const commonSettings=document.querySelector('#common-contracts-open');if(commonSettings)commonSettings.hidden=!(role==='owner'||role==='sales'||!!currentUser.manage);const requestWeb=document.querySelector('#requestweb-open');if(requestWeb)requestWeb.hidden=!(role==='owner'||role==='sales'||!!currentUser.manage);const webReqNav=$('#nav-web-requests');if(webReqNav)webReqNav.hidden=!(role==='owner'||role==='sales'||!!currentUser.manage);const stockMode=document.querySelector('[data-catalog="stock"]');if(stockMode){const stockAllowed=role==='owner'||role==='warehouse'||role==='floor3'||!!currentUser.manage||!!currentUser.overview;stockMode.hidden=!stockAllowed;if(!stockAllowed&&document.body.classList.contains('catalog-stock')&&typeof showCatalog==='function')showCatalog('desk')}$('#new').hidden=(role==='floor'||['floor2','floor3','warehouse'].includes(role))&&!currentUser.manage;document.querySelector('[data-view="all"]').hidden=(role==='floor'||['floor2','floor3','warehouse'].includes(role))&&!currentUser.manage;document.querySelector('[data-view="floor"]').hidden=(role==='sales'||['floor2','floor3','warehouse'].includes(role))&&!currentUser.manage;const warehouse=role==='owner'||role==='floor'||!!currentUser.manage;document.querySelector('[data-view="ship"]').hidden=!warehouse;document.querySelector('[data-view="picking"]').hidden=!warehouse;document.querySelector('[data-view="legacy-picking"]').hidden=!warehouse&&role!=='floor3';document.querySelector('[data-view="carry-in"]').hidden=role!=='floor'&&role!=='owner'&&!currentUser.manage;document.querySelector('[data-view="carry-out"]').hidden=role!=='sales'&&role!=='owner'&&!currentUser.manage;document.querySelector('[data-view="labels"]').hidden=role!=='floor'&&role!=='owner'&&!currentUser.manage&&!['floor2','floor3','warehouse'].includes(role);const markAllowed=role==='owner'||!!currentUser.manage||!!currentUser.overview||!!currentUser.mark_kintai;const contactNote=$('#contactnote');if(contactNote)contactNote.hidden=!markAllowed;const markGuide=$('#markguide-open');if(markGuide)markGuide.hidden=!markAllowed;const ssNav=document.querySelector('#sizesheet-open');if(ssNav)ssNav.hidden=!['owner','floor2','floor3'].includes(role);const nsNav=document.querySelector('[data-view="namesource"]');if(nsNav)nsNav.hidden=!hasOwnerPower(currentUser);const pickingSortNav=$('#nav-picking-sort');if(pickingSortNav)pickingSortNav.hidden=!(role==='owner'||role==='floor3'||!!currentUser.manage||!!currentUser.overview);const markNav=document.querySelector('#markmanage');if(markNav){const kintaiAllowed=role==='floor3'||markAllowed;markNav.hidden=!kintaiAllowed;if(!kintaiAllowed&&document.body.classList.contains('catalog-kintai')&&typeof showCatalog==='function')showCatalog('desk')}document.querySelectorAll('#desknav .navgroup,#markopsnav .navgroup').forEach(g=>{const items=[...g.querySelectorAll('.nav')];g.hidden=items.length>0&&items.every(n=>n.hidden)});if(typeof deskNavHideEmptySubgroups==='function')deskNavHideEmptySubgroups();if(typeof deskNavSync==='function')deskNavSync();if(typeof updateWorkBatchButtons==='function')updateWorkBatchButtons();let requested=new URLSearchParams(location.search).get('view');if(requested==='cleaning-fees'){requested='all';try{const url=new URL(location.href);url.searchParams.set('view','all');history.replaceState(null,'',url.pathname+url.search+url.hash)}catch(e){}}if(view==='cleaning-fees')view='all';const requestedNav=requested?document.querySelector(`.nav[data-view="${requested==='draft'?'all':requested}"]`):null;const currentNav=document.querySelector(`.nav[data-view="${view==='draft'?'all':view}"]`);if(requestedNav&&!requestedNav.hidden)view=requested==='draft'&&!canUseDrafts()?'all':requested;else if(!currentNav||currentNav.hidden)view=role==='floor'?'floor':['floor2','floor3'].includes(role)?'labels':(role==='warehouse'&&!currentUser.manage?'rental-home':'all');document.querySelectorAll('.nav[data-view]').forEach(n=>n.classList.toggle('active',n.dataset.view===(view==='draft'?'all':view)));listChrome();if(role==='warehouse'&&typeof showCatalog==='function'&&!document.body.classList.contains('catalog-stock')){const q=new URLSearchParams(location.search);const requestedView=q.get('view')||'';if(q.get('module')!=='desk'&&!requestedView.startsWith('rental-'))showCatalog('stock')}}
function authScreen(mode){
 accountMode=mode;document.body.classList.remove('authenticated');accountRoot.hidden=false;clearDesk();document.querySelectorAll('dialog[open]').forEach(d=>d.close());
 const setup=mode==='setup',change=mode==='change',recover=mode==='recover',gate=mode==='gate',gatesetup=mode==='gatesetup',second=gate||gatesetup;
 const short=(label,name,required)=>`<label>${label}<input name="${name}" type="password" autocomplete="one-time-code" inputmode="text" minlength="4" maxlength="16" spellcheck="false" autocapitalize="off" data-lpignore="true" data-1p-ignore="true" readonly onfocus="this.removeAttribute('readonly')" onpointerdown="this.removeAttribute('readonly')" ${required?'required':''}></label>`;
 accountRoot.innerHTML=`<div class="authcard"><img class="authlogo" src="/logo.jpg" alt="エンパイアー"><h1>${setup?'主管理者の初回設定':change?'パスワードの変更':recover?'主管理者の復旧':gatesetup?'確認用パスワードの設定':gate?'確認用のパスワード':'業務システムにログイン'}</h1><p>${setup?'ご自身のアカウントを作成します。既存の指示書はそのまま引き継ぎます。確認用は4～16文字で、ログインパスワードとは別にします。':change?'新しいパスワードを設定してください。ほかのログイン状態は解除されます。':recover?'保管した復旧コードで主管理者のパスワードを再設定します。確認用の短いパスワードも新しく設定します。':gatesetup?'主管理者用の短いパスワードを設定します。次回から、ログインのあとにこのパスワードを入力します。ブラウザには保存されません。':gate?'主管理者は、もう一度短いパスワードを入力します。この入力はブラウザに保存されません。':'メールアドレスをログインIDにしてください。以前のIDを使っている場合は、そのIDでもログインできます。'}</p><form id="authform" ${second?'autocomplete="off"':''}>${!change&&!recover&&!second?`<label>ログインID<input name="login" autocomplete="username" required maxlength="80" ${setup?'type="email" placeholder="name@example.co.jp"':'type="text"'}></label>`:''}${setup?'<label>氏名<input name="name" autocomplete="name" required maxlength="80"></label>':''}${recover?'<label>復旧コード<input name="code" type="password" autocomplete="off" required></label>':''}${change?'<label>現在のパスワード / 仮パスワード<input name="current" type="password" autocomplete="current-password" required></label>':''}${second?'':`<label>${setup||change||recover?'新しいパスワード（12～128文字）':'パスワード'}<input name="password" type="password" autocomplete="${setup||change||recover?'new-password':'current-password'}" ${setup||change||recover?'minlength="12"':''} maxlength="128" required></label>`}${setup||change||recover?'<label>新しいパスワード（確認）<input name="confirm" type="password" autocomplete="new-password" required></label>':''}${setup||recover||gatesetup?short('確認用の短いパスワード（4～16文字）','gate',true)+short('確認用の短いパスワード（確認）',gatesetup?'confirm':'gateConfirm',true):''}${gate?short('確認用の短いパスワード','gate',true):''}${change&&currentUser?.role==='owner'?short('現在の確認用パスワード','currentGate',false)+short('新しい確認用パスワード（変えるときだけ）','gate',false)+short('新しい確認用パスワード（確認）','gateConfirm',false):''}<p id="autherror" role="alert"></p><button class="primary" type="submit">${setup?'主管理者を作成':change?'パスワードを変更':recover?'再設定する':gatesetup?'設定して入る':gate?'入る':'ログイン'}</button></form>${mode==='login'?'<button class="quiet" id="recoverylink">主管理者がパスワードを忘れた場合</button><p class="authnote">一般利用者は管理者に再設定を依頼してください。</p>':''}${recover||second?'<button class="quiet" id="loginback">ログインに戻る</button>':''}${change?'<button class="quiet" id="cancelpassword">ログイン画面に戻る</button>':''}<p class="authnote">このパソコン内で動く試作版です。</p></div>`;
 accountRoot.querySelectorAll('input[readonly]').forEach(el=>el.addEventListener('focus',()=>el.removeAttribute('readonly')));
 $('#authform').onsubmit=async e=>{e.preventDefault();const f=e.currentTarget,d=Object.fromEntries(new FormData(f));if(d.confirm!==undefined&&d.password!==undefined&&d.password!==d.confirm){$('#autherror').textContent='確認用パスワードが一致しません。';return}if(change&&currentUser?.role==='owner'&&(d.currentGate||d.gate||d.gateConfirm)&&(d.gate!==d.gateConfirm||!d.currentGate||!d.gate)){$('#autherror').textContent='確認用パスワードを変えるときは、現在の値と新しい値を一致させて入力してください。';return}const b=f.querySelector('button');b.disabled=true;try{const r=await api('/api/'+(second?'login-gate':{setup:'setup',login:'login',change:'password',recover:'recover'}[mode]),d);f.reset();if(r.gate){authScreen(r.needSetup?'gatesetup':'gate');return}if(r.recovery){showSecret('主管理者の復旧コード',r.recovery,'このコードは今だけ表示されます。パスワードとは別の安全な場所に保管してください。再発行した場合は以前のコードは無効です。',async()=>{if(recover)authScreen('login');else await startAuth()})}else await startAuth()}catch(err){$('#autherror').textContent=err.message}finally{b.disabled=false}};
 if($('#recoverylink'))$('#recoverylink').onclick=()=>authScreen('recover');if($('#loginback'))$('#loginback').onclick=async()=>{if(second){try{await api('/api/login-cancel',{})}catch{}}authScreen('login')};if($('#cancelpassword'))$('#cancelpassword').onclick=()=>logout();
}
function showSecret(title,value,note,done=()=>{}){secretDialog.innerHTML=`<div class="accountpad"><h2>${esc(title)}</h2><p>${esc(note)}</p><label>発行された値<input readonly value="${esc(value)}" autocomplete="off"></label><button class="primary" id="secretclose">控えました</button></div>`;secretDialog.oncancel=e=>e.preventDefault();$('#secretclose').onclick=()=>{secretDialog.close();secretDialog.innerHTML='';done()};secretDialog.showModal()}
async function logout(){if(dirty&&!confirm('未保存の変更を破棄してログアウトしますか？'))return;try{await api('/api/logout',{});dirty=false;currentUser=null;realUser=null;viewAsKey=null;document.body.classList.remove('view-as-preview');const ban=$('#viewas-banner');if(ban)ban.remove();authScreen('login')}catch(e){toast(e.message)}}
async function openPersonalNote(shared = false) {
  const endpoint = shared ? '/api/contact-note' : '/api/personal-note';
  const heading = shared ? '連絡メモ' : '個人メモ';
  const session = currentUser;
  const path = (category, id) => endpoint + '?' + new URLSearchParams({ category, note: id });
  const initial = await api(path(1, 0));
  if (currentUser !== session) return;

  const dialog = document.createElement('dialog');
  dialog.id = 'personalnote-dialog';
  document.body.append(dialog);
  dialog.addEventListener('close', () => dialog.remove(), { once: true });

  function render(result, creating = false, newCategory = false) {
    const { notes, note, category_id: category = 1 } = result;
    const editable = !shared || result.can_edit;
    const active = note || creating;
    const title = note?.title ?? '';
    const body = note?.body ?? '';
    dialog.innerHTML = `<form>
      <div class="dialoghead"><h2>${heading}</h2><button type="button" class="quiet" data-close>閉じる</button></div>
      <div class="accountpad">
        ${shared ? `<label>カテゴリ<select name="category">
          ${result.categories.map(item => `<option value="${item.id}" ${!newCategory && item.id === category ? 'selected' : ''}>${esc(item.name)}</option>`).join('')}
          ${editable ? `<option value="new" ${newCategory ? 'selected' : ''}>カテゴリを追加</option>` : ''}
        </select></label>` : ''}
        ${newCategory ? '<label>新しいカテゴリ名<input name="new_category" maxlength="40" required></label>' : `
          <div class="note-picker"><label>メモの題名<select name="selected_note">
            <option value="0">${notes.length ? '題名を選択' : 'メモはありません'}</option>
            ${notes.map(item => `<option value="${item.id}" ${item.id === note?.id ? 'selected' : ''}>${esc(item.title)}</option>`).join('')}
          </select></label>
          ${editable ? '<button type="button" class="quiet" data-new>新しいメモ</button>' : ''}</div>`}
        ${active ? `<label>題名<input name="title" maxlength="120" ${editable ? 'required' : 'readonly'} value="${esc(title)}"></label>
          <label>本文<textarea name="body" rows="14" maxlength="20000" ${editable ? 'required' : 'readonly'}>${esc(body)}</textarea></label>` : ''}
        <p id="personalnote-error" role="alert"></p>
      </div>
      ${active ? `<div class="dialogactions"><span>${note ? '最終更新 ' + esc(note.updated_at.replace('T', ' ')) : '新規メモ'}</span><div class="spacer"></div>
        ${editable ? '<button type="submit" class="primary">保存</button>' : ''}</div>` : ''}
    </form>`;
    const form = dialog.querySelector('form');
    const fields = form.elements;
    const allowDiscard = () => {
      const changed = active && (fields.title.value !== title || fields.body.value !== body || fields.new_category?.value);
      return !changed || confirm('未保存の変更を破棄しますか？');
    };
    form.querySelector('[data-close]').onclick = () => { if (allowDiscard()) dialog.close(); };
    dialog.oncancel = event => { if (form.inert || !allowDiscard()) event.preventDefault(); };
    const run = async action => {
      form.inert = true;
      try {
        await action();
      } catch (error) {
        form.querySelector('#personalnote-error').textContent = error.message;
      } finally {
        form.inert = false;
      }
    };
    const switchTo = (select, previous, action) => {
      const next = select.value;
      select.value = previous;
      if (allowDiscard()) return run(() => action(next));
    };
    if (fields.category) {
      fields.category.onchange = () => switchTo(fields.category, newCategory ? 'new' : String(category), async next => {
        if (next === 'new') render({ ...result, note: null }, true, true);
        else render(await api(path(next, 0)));
      });
    }
    if (fields.selected_note) {
      fields.selected_note.onchange = () => switchTo(fields.selected_note, String(note?.id ?? 0), async next => {
        render(await api(path(category, next)));
        dialog.querySelector('[name=selected_note]')?.focus();
      });
    }
    const add = form.querySelector('[data-new]');
    if (add) add.onclick = () => {
      if (!allowDiscard()) return;
      render({ ...result, note: null }, true);
      dialog.querySelector('[name=title]').focus();
    };
    form.onsubmit = event => {
      event.preventDefault();
      if (!editable || !active) return;
      const data = { title: fields.title.value, body: fields.body.value, version: note?.version ?? 0 };
      if (newCategory) data.new_category = fields.new_category.value;
      return run(async () => {
        render(await api(path(category, note?.id ?? 0), data));
        toast(heading + 'を保存しました。');
      });
    };
  }

  render(initial);
  dialog.showModal();
}
function redirectPhoneToQr(user){
 const phone=navigator.userAgentData?.mobile===true||/iPhone|iPod|Android.*Mobile/i.test(navigator.userAgent||'');
 const allowed=user&&(user.role==='owner'||user.role==='warehouse'||!!user.manage||!!user.overview);
 if(!phone||!allowed||user.must_change)return false;
 location.replace('/inventory/qr-mobile.html');
 return true;
}

function paintViewAsBanner(){
 if(typeof DeskViewAs!=='undefined'&&DeskViewAs.paint){DeskViewAs.paint(viewAsKey?viewAsLabel():null);return}
 let ban=$('#viewas-banner');
 if(!viewAsKey){if(ban)ban.remove();document.body.classList.remove('view-as-preview');return}
 document.body.classList.add('view-as-preview');
 if(!ban){ban=document.createElement('div');ban.id='viewas-banner';document.body.prepend(ban)}
 ban.innerHTML=`いま『${esc(viewAsLabel())}』の見え方を表示中　<button type="button" id="viewas-reset" data-view-as-allow>元に戻す</button>`;
 $('#viewas-reset').onclick=()=>setViewAs(null);
}
function paintViewAsControls(){
 const box=$('#viewas-controls');if(!box)return;
 const allow=isPrimaryOwner(realUser)&&!viewAsKey;
 box.hidden=!allow;
 if(!allow){box.innerHTML='';return}
 const opts=(viewAsOptions||[]).map(o=>`<option value="${esc(o.key)}">${esc(o.label)}</option>`).join('');
 box.innerHTML=`<label class="viewas-label">表示を確認<select id="viewas-select" data-view-as-allow><option value="">選ぶ</option>${opts}</select></label>`;
 $('#viewas-select').onchange=e=>{const v=e.target.value;if(v)setViewAs(v);else e.target.value=''};
}
async function setViewAs(key){
 if(!isPrimaryOwner(realUser)&&key){return}
 try{
  const r=await api('/api/view-as',{viewAs:key||null});
  viewAsKey=r.viewAs||null;
  if(r.realUser)realUser=r.realUser;
  currentUser=r.user||(viewAsKey?maskUserForView(realUser,viewAsKey):realUser);
 }catch(e){toast(e.message);return}
 paintViewAsBanner();paintViewAsControls();
 applyRoleChrome();
 try{await refresh()}catch(e){toast(e.message)}
 if(typeof initializeWorkspaceEntry==='function')await initializeWorkspaceEntry().catch(()=>{});
 const frame=$('#pickingframe');if(frame&&frame.getAttribute('src')&&frame.getAttribute('src')!=='about:blank'){try{frame.contentWindow.location.reload()}catch{}}
 const stock=$('#stockframe');if(stock&&stock.getAttribute('src')&&stock.getAttribute('src')!=='about:blank'){try{stock.contentWindow.location.reload()}catch{}}
}
function paintViewAsChrome(){paintViewAsBanner();paintViewAsControls()}

const ACCOUNTBAR_OPEN_KEY='deskAccountbarOpen';
function isMainDeskAccountCollapse(){return !!document.getElementById('desknav')}
function readAccountBarOpen(){try{return localStorage.getItem(ACCOUNTBAR_OPEN_KEY)==='1'}catch(e){return false}}
function writeAccountBarOpen(open){try{localStorage.setItem(ACCOUNTBAR_OPEN_KEY,open?'1':'0')}catch(e){}}
function applyAccountBarOpen(block,open){const toggle=block.querySelector('.accountbar-toggle');const panel=block.querySelector('#accountbar-panel');if(!toggle||!panel)return;toggle.setAttribute('aria-expanded',open?'true':'false');panel.hidden=!open;const icon=toggle.querySelector('.accountbar-toggle-icon');if(icon)icon.textContent=open?'▾':'▸'}
function bindAccountBarToggle(block){const toggle=block.querySelector('.accountbar-toggle');if(!toggle||toggle.dataset.bound)return;toggle.dataset.bound='1';toggle.addEventListener('click',()=>{const open=toggle.getAttribute('aria-expanded')!=='true';applyAccountBarOpen(block,open);writeAccountBarOpen(open)})}
function wrapMainDeskAccountBar(block,showUser){if(!isMainDeskAccountCollapse()){block.classList.remove('accountbar-collapsible');return}const open=readAccountBarOpen();const panel=document.createElement('div');panel.id='accountbar-panel';panel.className='accountbar-panel';while(block.firstChild)panel.appendChild(block.firstChild);const toggle=document.createElement('button');toggle.type='button';toggle.className='accountbar-toggle';toggle.setAttribute('aria-controls','accountbar-panel');toggle.innerHTML=`<span class="accountbar-toggle-name">${esc(showUser.name)}</span><span class="accountbar-toggle-icon" aria-hidden="true"></span>`;block.classList.add('accountbar-collapsible');block.append(toggle,panel);applyAccountBarOpen(block,open);bindAccountBarToggle(block)}

async function startAuth(){try{const m=await api('/api/me');showTopMenu=m.show_top_menu!==false;window.showTopMenu=showTopMenu;realUser=m.realUser||m.user;viewAsOptions=m.viewAsOptions||[];viewAsKey=m.viewAs||null;currentUser=m.user;if(m.setup)return authScreen('setup');if(!m.user&&!m.realUser)return authScreen('login');if((m.realUser||m.user).must_change)return authScreen('change');if(!m.user)return authScreen('login');if(redirectPhoneToQr(m.user))return;let block=$('#accountbar');if(!block){block=document.createElement('div');block.id='accountbar'}const bottom=document.querySelector('#sidebarfooter');if(bottom)bottom.append(block);else if(!block.parentNode)document.querySelector('aside').append(block);const showUser=realUser||currentUser;block.innerHTML=`<b>${esc(showUser.name)}</b><small>${roleNames[showUser.role]}${(showUser.manage||showUser.overview)&&showUser.role!=='owner'?' / 管理者':''}</small><div class="account-note-actions"><button id="personalnote" class="quiet">個人メモ</button><button id="contactnote" class="quiet" hidden>連絡メモ</button></div><button id="mypassword" class="quiet">自分のパスワードを変更</button><button id="logout" class="quiet">ログアウト</button><div id="viewas-controls" hidden></div>`;wrapMainDeskAccountBar(block,showUser);const markNavBtn=$('#markmanage');if(markNavBtn)markNavBtn.onclick=()=>{if(typeof showCatalog==='function')showCatalog('kintai').catch(e=>toast(e.message))};$('#logout').onclick=logout;$('#personalnote').onclick=()=>openPersonalNote().catch(e=>toast(e.message));$('#contactnote').onclick=()=>openPersonalNote(true).catch(e=>toast(e.message));$('#mypassword').onclick=()=>{if(!dirty||confirm('未保存の変更を破棄しますか？')){dirty=false;authScreen('change')}};applyRoleChrome();paintViewAsChrome();if(typeof openKintaiFromLocation==='function')await openKintaiFromLocation();accountRoot.hidden=true;if(typeof ensureDisplayModes==='function')await ensureDisplayModes().catch(()=>{});await refresh();await initializeWorkspaceEntry();window.deskHistoryBooting=false;if(window.DeskHistory){window.DeskHistory.install({restore:window.restoreDeskHistoryFromLocation,leaveGuard:window.deskHistoryLeaveGuard,dialogDirty:(dlg)=>dlg&&dlg.id==='editor'&&typeof dirty!=='undefined'&&dirty});if(typeof recordDeskHistory==='function')recordDeskHistory(true)}document.body.classList.add('authenticated');await window.openPersonalFormatsFromLocation?.();if(view==='work-batches'&&typeof openWorkBatchFromLocation==='function')await openWorkBatchFromLocation();if(view==='labels'&&typeof loadLabelSets==='function')await loadLabelSets();if(view==='web-requests')await window.loadWebRequestsDesk?.();else window.refreshWebRequestBadge?.();await openDeskAdminFromLocation()}catch(e){authScreen('login');$('#autherror').textContent=e.message}}
async function openAccounts(tab){
 if(!(currentUser?.manage||currentUser?.role==='owner'))return;
 if(typeof window.openUserManagement==='function')return window.openUserManagement(tab||window.userManagementTabFromLocation?.());
}
async function accountAction(path,data){manageDialog.querySelectorAll('button').forEach(b=>b.disabled=true);try{const r=await api(path,data);if(r.name&&data.id===currentUser.id){currentUser.name=r.name;if(r.login)currentUser.login=r.login;const label=document.querySelector('#accountbar b');if(label)label.textContent=r.name;const toggleName=document.querySelector('#accountbar .accountbar-toggle-name');if(toggleName)toggleName.textContent=r.name}await openAccounts();const shipSel=$('#shipworker');if(shipSel)delete shipSel.dataset.ready;const crimpSel=$('#crimpworker');if(crimpSel)delete crimpSel.dataset.ready;if(typeof loadShipWorkers==='function'&&typeof view!=='undefined'&&view==='ship')loadShipWorkers().catch(()=>{});if(r.temporary)showSecret(`${r.login} の${path==='/api/subcontractors'?'パスワード':'仮パスワード'}`,r.temporary,'本人に伝えてください。この値は閉じると再表示できません。');else if(r.nameOnly)toast(`${r.name}さんを氏名だけ登録しました。出荷仕分けの作業者に出ます。`);else toast('利用者の設定を保存しました。')}catch(e){$('#accounterror').textContent=e.message}finally{manageDialog.querySelectorAll('button').forEach(b=>b.disabled=false)}}
const fieldNames={customer:'顧客名',employee:'従業員名',owner:'営業担当',received:'受付日',ship:'発送予定日',delivery:'納品予定日',due:'作業期限',request:'受付内容',department:'部署',code:'顧客コード',management:'管理番号',contract:'契約区分',method:'納品方法',methodNote:'納品方法（その他）',shipWorker:'作業者',shipMethod:'出荷方法',barcodeScanBy:'バーコード発行の作業者',barcodeScanAt:'バーコード発行の日時',stockScanBy:'在庫合わせの作業者',stockScanAt:'在庫合わせの日時',setScanBy:'セット作業の作業者',setScanAt:'セット作業の日時',car:'号車',packing:'納品形態',nameColor:'ネーム色',barcodeColor:'バーコード色',notes:'備考',status:'作業状況',printedAt:'印刷済み',items:'商品明細',sample:'サンプル'};
Object.assign(fieldNames,{template:'指示書の書式',employmentDate:'入社日',sex:'性別',phonetic:'ふりがな',setType:'セット / 部署区分',employeeNumber:'社員番号',repair:'修理内容',finishDate:'仕上り予定日',markShipDate:'マーク出荷日',floorProgress:'現場の状況',repairRequestedDate:'修理依頼日',repairReadyDate:'仕上がり予定日',shipEstimateDate:'代わりのマーク出荷日',shipEstimateUnknown:'代わりのマーク出荷日は未定',floorNote:'理由・連絡事項',salesConfirmPending:'納期確認',salesConfirmedAt:'納期の確認日時',salesConfirmedBy:'納期の確認者',salesConfirmNote:'確認メモ',salesConfirmedEstimate:'確認した出荷見込日',salesConfirmedUnknown:'確認した未定',salesConfirmedMark:'確認したマーク出荷日',shortages:'不足商品',destination:'期限時の置き場所',enclosures:'同梱物',advance:'先出の有無',advanceCondition:'先出の条件',chestBarcode:'胸バーコード',nameRequired:'ネームの有無'});
function historyMarkup(x){let changes={};try{changes=JSON.parse(x.changes||'{}')}catch{}const readable=v=>v===null||v===''?'未設定':typeof v==='object'?JSON.stringify(v):String(v);return `<div class="historyentry"><b>${esc(x.at.replace('T',' '))}　${esc(x.actor||'ログイン導入前（操作者未記録）')}</b><p>${esc(x.action)}</p>${Object.entries(changes).map(([k,v])=>`<div><strong>${esc(fieldNames[k]||k)}</strong><br><del>${esc(readable(v.before))}</del><br>${esc(readable(v.after))}</div>`).join('')}</div>`}
function firstWorkspacePath(allowed){
 const order=[['desk','/?module=desk'],['info','/?module=info'],['stock','/?module=stock'],['contracts','/customer-contracts'],['web','/request-web'],['rental','/?module=desk&view=rental-home'],['cleaning','/cleaning-sort'],['estimates','/estimates'],['mark','/?module=mark']];
 return (order.find(([key])=>allowed[key])||[])[1];
}
function markOpsRequested(){
 const requested=new URLSearchParams(location.search).get('view');
 const key=requested==='draft'?'all':requested;
 const markOps=typeof isMarkOpsView==='function'?isMarkOpsView:()=>false;
 if(key&&markOps(key)){
  const nav=document.querySelector(`.nav[data-view="${key}"]`);
  if(nav&&!nav.hidden)return true;
 }
 if(typeof view!=='undefined'&&markOps(view))return true;
 return false;
}
function showWorkspaceHome(){
 document.documentElement.dataset.workspaceEntry='home';
 document.getElementById('workspace-home').hidden=false;
 document.title='業務を選ぶ | エンパイアー';
 if(typeof recordDeskHistory==='function')recordDeskHistory(!!window.deskHistoryBooting);
}
window.showWorkspaceHome=showWorkspaceHome;
async function initializeWorkspaceEntry(){
 const query=new URLSearchParams(location.search),requested=query.get('module');
 const home=!location.search||requested==='home';
 const owner=currentUser.role==='owner',manage=!!currentUser.manage;
 const rentalAllowed=owner||['sales','warehouse'].includes(currentUser.role)||manage;const allowed={desk:true||rentalAllowed,info:true,cleaning:true,contracts:owner||currentUser.role==='sales'||manage,web:owner||currentUser.role==='sales'||manage,estimates:owner||manage||!!currentUser.sales_manager,rental:rentalAllowed,stock:owner||currentUser.role==='warehouse'||currentUser.role==='floor3'||manage||!!currentUser.overview,mark:owner||currentUser.role==='floor3'||manage||!!currentUser.overview||!!currentUser.mark_kintai};
 const fallback=firstWorkspacePath(allowed);
 document.querySelectorAll('[data-workspace]').forEach(card=>card.hidden=!allowed[card.dataset.workspace]);
 document.getElementById('workspace-user-name').textContent=currentUser.name;
 document.getElementById('workspace-logout').onclick=logout;
 document.getElementById('workspace-password').onclick=()=>document.getElementById('mypassword').click();
 if(home&&showTopMenu){showWorkspaceHome();return}
 if(home&&!showTopMenu){
  if(allowed.desk){document.documentElement.removeAttribute('data-workspace-entry');document.getElementById('workspace-home').hidden=true;await showCatalog(markOpsRequested()&&allowed.info?'info':'desk');return}
  if(fallback&&fallback!=='/'&&fallback!==location.pathname+location.search){location.replace(fallback);return}
  showWorkspaceHome();return
 }
 document.documentElement.removeAttribute('data-workspace-entry');document.getElementById('workspace-home').hidden=true;
 if(requested==='stock'&&allowed.stock)await showCatalog('stock');
 else if(requested==='mark'&&allowed.mark)await showCatalog('kintai');
 else if(requested==='info'&&allowed.info)await showCatalog('info');
 else if((requested==='desk'||!requested)&&allowed.desk)await showCatalog(markOpsRequested()&&allowed.info?'info':'desk');
 else if(['desk','info','stock','mark'].includes(requested)){location.replace(showTopMenu?'/':(fallback&&fallback!='/'?fallback:'/'));}
}

function canOpenDeskAdmin(key){
 if(!currentUser)return false;
 const role=currentUser.role,manage=!!currentUser.manage;
 if(key==='manageusers')return manage||role==='owner';
 return role==='owner'&&['repair','stockmemo','memo','procedure','olddata'].includes(key);
}
async function openDeskAdmin(key){
 if(!canOpenDeskAdmin(key))return;
 if(key==='manageusers')return openAccounts();
 if(key==='repair'&&typeof openRepair==='function')return openRepair();
 if(key==='stockmemo'&&typeof openStockMemo==='function')return openStockMemo();
 if(key==='memo'&&typeof openMemos==='function')return openMemos();
 if(key==='procedure'&&typeof openProcedureMemo==='function')return openProcedureMemo();
 if(key==='olddata'&&typeof openOldDataMemo==='function')return openOldDataMemo();
}
async function openDeskAdminFromLocation(){
 const key=new URLSearchParams(location.search).get('open');
 if(!key)return;
 try{await openDeskAdmin(key)}catch(e){toast(e.message)}
}
window.openDeskAdmin=openDeskAdmin;
if(!accountGaInline)startAuth();
