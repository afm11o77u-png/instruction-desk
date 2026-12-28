let currentUser=null;
let showTopMenu=true;
const roleNames={owner:'主管理者',sales:'営業',floor:'現場',floor2:'現場２',floor3:'現場３',warehouse:'倉庫担当'};
const accountRoot=document.createElement('section');accountRoot.id='authscreen';document.body.append(accountRoot);
const manageDialog=document.createElement('dialog');manageDialog.id='accounts';document.body.append(manageDialog);
const secretDialog=document.createElement('dialog');secretDialog.id='secret';document.body.append(secretDialog);
let accountMode='login';
function syncDeskSettings() {
 const menu = $('#desksettings');
 if (!menu) return;
 menu.hidden = !menu.querySelector('.desksettings-items .nav:not([hidden])');
 if (menu.hidden) menu.open = false;
}
function clearDesk(){window.resetLabelBilling?.();window.resetPersonalFormatsPage?.();window.resetWebRequestsDesk?.();window.resetCleaningFeesDesk?.();if(typeof resetRepair==='function')resetRepair();if(typeof DisplayMode!=='undefined'&&DisplayMode.resetCache)DisplayMode.resetCache();orders=[];view='all';$('#rows').innerHTML='';$('#stats').innerHTML='';$('#printarea').innerHTML='';const ship=$('#shipresult');if(ship){ship.textContent='';ship.className=''}const code=$('#shipcode');if(code)code.value='';for(const pickingFrame of document.querySelectorAll('#pickingdesk iframe'))pickingFrame.src='about:blank';if(typeof resetLabelCards==='function')resetLabelCards();for(const id of ['search','status','from','to','author']){const el=$('#'+id);if(el)el.value=''}document.querySelectorAll('.nav[data-view]').forEach(n=>{n.hidden=false;n.classList.toggle('active',n.dataset.view==='all')});if(typeof resetMemos==='function')resetMemos();document.querySelectorAll('#customer-data-open,#customerids-open,#manageusers,#repair-open,#stockmemo-open,#memo-open,#procedure-open,#markguide-open,#olddata-open,#sizesheet-open,#markmanage,#requestweb-open,#rental-open,#common-contracts-open,#nav-web-requests,#nav-cleaning-fees').forEach(n=>{n.hidden=true;n.classList.remove('active')});syncDeskSettings();document.querySelectorAll('#desknav .navgroup').forEach(g=>{g.hidden=false});if(typeof listChrome==='function')listChrome()}
function applyRoleChrome(){const role=currentUser.role;const customerData=$('#customer-data-open');if(customerData)customerData.hidden=role!=='owner';const labelBarcodeForm=$('#labelbarcodeform');if(labelBarcodeForm)labelBarcodeForm.hidden=!['owner','floor','floor2','floor3'].includes(role)&&!currentUser.manage;const labelTicketLegacyBarcodeForm=$('#labelticketlegacybarcodeform');if(labelTicketLegacyBarcodeForm)labelTicketLegacyBarcodeForm.hidden=!['owner','floor','floor2','floor3'].includes(role)&&!currentUser.manage;const customerIds=$('#customerids-open');if(customerIds)customerIds.hidden=!(role==='owner'||!!currentUser.manage);const rentalLink=document.querySelector('#rental-open');if(rentalLink)rentalLink.hidden=!(role==='owner'||role==='sales'||role==='warehouse'||!!currentUser.manage);const commonSettings=document.querySelector('#common-contracts-open');if(commonSettings)commonSettings.hidden=!(role==='owner'||role==='sales'||!!currentUser.manage);const requestWeb=document.querySelector('#requestweb-open');if(requestWeb)requestWeb.hidden=!(role==='owner'||role==='sales'||!!currentUser.manage);const webReqNav=$('#nav-web-requests');if(webReqNav)webReqNav.hidden=!(role==='owner'||role==='sales'||!!currentUser.manage);const feeNav=$('#nav-cleaning-fees');if(feeNav)feeNav.hidden=!(role==='owner'||role==='sales'||!!currentUser.manage);const stockMode=document.querySelector('[data-catalog="stock"]');if(stockMode){const stockAllowed=role==='owner'||role==='warehouse'||role==='floor3'||!!currentUser.manage||!!currentUser.overview;stockMode.hidden=!stockAllowed;if(!stockAllowed&&document.body.classList.contains('catalog-stock')&&typeof showCatalog==='function')showCatalog('desk')}$('#new').hidden=(role==='floor'||['floor2','floor3','warehouse'].includes(role))&&!currentUser.manage;document.querySelector('[data-view="all"]').hidden=(role==='floor'||['floor2','floor3','warehouse'].includes(role))&&!currentUser.manage;document.querySelector('[data-view="floor"]').hidden=(role==='sales'||['floor2','floor3','warehouse'].includes(role))&&!currentUser.manage;const warehouse=role==='owner'||role==='floor'||!!currentUser.manage;document.querySelector('[data-view="ship"]').hidden=!warehouse;document.querySelector('[data-view="picking"]').hidden=!warehouse;document.querySelector('[data-view="legacy-picking"]').hidden=!warehouse&&role!=='floor3';document.querySelector('[data-view="carry-in"]').hidden=role!=='floor'&&role!=='owner'&&!currentUser.manage;document.querySelector('[data-view="carry-out"]').hidden=role!=='sales'&&role!=='owner'&&!currentUser.manage;document.querySelector('[data-view="labels"]').hidden=role!=='floor'&&role!=='owner'&&!currentUser.manage&&!['floor2','floor3','warehouse'].includes(role);const manageNav=document.querySelector('#manageusers');if(manageNav)manageNav.hidden=!(currentUser.manage||role==='owner');const repairNav=document.querySelector('#repair-open');if(repairNav)repairNav.hidden=role!=='owner';const stockMemoNav=document.querySelector('#stockmemo-open');if(stockMemoNav)stockMemoNav.hidden=role!=='owner';const memoNav=document.querySelector('#memo-open');if(memoNav)memoNav.hidden=role!=='owner';const procedureNav=$('#procedure-open');if(procedureNav)procedureNav.hidden=role!=='owner';const markAllowed=role==='owner'||!!currentUser.manage||!!currentUser.overview||!!currentUser.mark_kintai;const contactNote=$('#contactnote');if(contactNote)contactNote.hidden=!markAllowed;const markGuide=$('#markguide-open');if(markGuide)markGuide.hidden=!markAllowed;const oldDataNav=document.querySelector('#olddata-open');if(oldDataNav)oldDataNav.hidden=role!=='owner';const ssNav=document.querySelector('#sizesheet-open');if(ssNav)ssNav.hidden=!['owner','floor2','floor3'].includes(role);const nsNav=document.querySelector('[data-view="namesource"]');if(nsNav)nsNav.hidden=!hasOwnerPower(currentUser);const pickingSortNav=$('#nav-picking-sort');if(pickingSortNav)pickingSortNav.hidden=!(role==='owner'||role==='floor3'||!!currentUser.manage||!!currentUser.overview);syncDeskSettings();const markNav=document.querySelector('#markmanage');if(markNav){const kintaiAllowed=role==='floor3'||markAllowed;markNav.hidden=!kintaiAllowed;if(!kintaiAllowed&&document.body.classList.contains('catalog-kintai')&&typeof showCatalog==='function')showCatalog('desk')}document.querySelectorAll('#desknav .navgroup').forEach(g=>{const items=[...g.querySelectorAll('.nav')];g.hidden=items.length>0&&items.every(n=>n.hidden)});if(typeof updateWorkBatchButtons==='function')updateWorkBatchButtons();const requested=new URLSearchParams(location.search).get('view');const requestedNav=requested?document.querySelector(`.nav[data-view="${requested==='draft'?'all':requested}"]`):null;const currentNav=document.querySelector(`.nav[data-view="${view==='draft'?'all':view}"]`);if(requestedNav&&!requestedNav.hidden)view=requested==='draft'&&!canUseDrafts()?'all':requested;else if(!currentNav||currentNav.hidden)view=role==='floor'?'floor':['floor2','floor3'].includes(role)?'labels':'all';document.querySelectorAll('.nav[data-view]').forEach(n=>n.classList.toggle('active',n.dataset.view===(view==='draft'?'all':view)));document.querySelectorAll('#manageusers,#repair-open').forEach(n=>n.classList.remove('active'));listChrome();if(role==='warehouse'&&typeof showCatalog==='function'&&!document.body.classList.contains('catalog-stock'))showCatalog('stock')}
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

async function startAuth(){try{const m=await api('/api/me');showTopMenu=m.show_top_menu!==false;realUser=m.realUser||m.user;viewAsOptions=m.viewAsOptions||[];viewAsKey=m.viewAs||null;currentUser=m.user;if(m.setup)return authScreen('setup');if(!m.user&&!m.realUser)return authScreen('login');if((m.realUser||m.user).must_change)return authScreen('change');if(!m.user)return authScreen('login');if(redirectPhoneToQr(m.user))return;let block=$('#accountbar');if(!block){block=document.createElement('div');block.id='accountbar'}const bottom=document.querySelector('#sidebarfooter');if(bottom)bottom.append(block);else if(!block.parentNode)document.querySelector('aside').append(block);const showUser=realUser||currentUser;block.innerHTML=`<b>${esc(showUser.name)}</b><small>${roleNames[showUser.role]}${(showUser.manage||showUser.overview)&&showUser.role!=='owner'?' / 管理者':''}</small><div class="account-note-actions"><button id="personalnote" class="quiet">個人メモ</button><button id="contactnote" class="quiet" hidden>連絡メモ</button></div><button id="mypassword" class="quiet">自分のパスワードを変更</button><button id="logout" class="quiet">ログアウト</button><div id="viewas-controls" hidden></div>`;const repairNav=$('#repair-open');if(repairNav)repairNav.onclick=()=>openRepair().catch(e=>toast(e.message));const stockMemoNav=$('#stockmemo-open');if(stockMemoNav)stockMemoNav.onclick=()=>openStockMemo().catch(e=>toast(e.message));const memoNav=$('#memo-open');if(memoNav)memoNav.onclick=()=>openMemos().catch(e=>toast(e.message));const procedureNav=$('#procedure-open');if(procedureNav)procedureNav.onclick=()=>openProcedureMemo().catch(e=>toast(e.message));const oldDataNav=$('#olddata-open');if(oldDataNav)oldDataNav.onclick=()=>openOldDataMemo().catch(e=>toast(e.message));const manageNav=$('#manageusers');if(manageNav)manageNav.onclick=()=>openAccounts().catch(e=>toast(e.message));const markNavBtn=$('#markmanage');if(markNavBtn)markNavBtn.onclick=()=>{if(typeof showCatalog==='function')showCatalog('kintai').catch(e=>toast(e.message))};$('#logout').onclick=logout;$('#personalnote').onclick=()=>openPersonalNote().catch(e=>toast(e.message));$('#contactnote').onclick=()=>openPersonalNote(true).catch(e=>toast(e.message));$('#mypassword').onclick=()=>{if(!dirty||confirm('未保存の変更を破棄しますか？')){dirty=false;authScreen('change')}};applyRoleChrome();paintViewAsChrome();if(typeof openKintaiFromLocation==='function')await openKintaiFromLocation();accountRoot.hidden=true;if(typeof ensureDisplayModes==='function')await ensureDisplayModes().catch(()=>{});await refresh();await initializeWorkspaceEntry();document.body.classList.add('authenticated');await window.openPersonalFormatsFromLocation?.();if(view==='work-batches'&&typeof openWorkBatchFromLocation==='function')await openWorkBatchFromLocation();if(view==='labels'&&typeof loadLabelSets==='function')await loadLabelSets();if(view==='web-requests')await window.loadWebRequestsDesk?.();else window.refreshWebRequestBadge?.()}catch(e){authScreen('login');$('#autherror').textContent=e.message}}
async function openAccounts(){
 const users=await api('/api/users');const logs=await api('/api/audit');
 manageDialog.innerHTML=`<div class="dialoghead"><div><h2>利用者管理</h2></div><a class="quiet" id="accountlist" href="/users" target="_blank" rel="noopener">一覧を見る</a><button id="accountclose" class="quiet">閉じる ×</button></div><div class="accountpad"><p>一般利用者は初回ログイン時に仮パスワードを変更します。設定変更・利用停止・再設定時には、その人のログイン状態を解除します。現場の作業者はメールアドレスを空欄にできます。空欄の人はログインできず、出荷仕分けの作業者一覧にだけ出ます。現場２はメールアドレスが必要で、顧客・商品情報と宛名書きだけ使えます。</p><h3>利用者を追加</h3><form id="createuser" class="grid"><label>ログインID（メールアドレス）<input name="login" type="email" maxlength="80" placeholder="現場の作業者は空欄で氏名だけ"></label><label>氏名<input name="name" required maxlength="80"></label><label>業務権限<select name="role"><option value="sales">営業</option><option value="floor" selected>現場</option><option value="floor2">現場２</option><option value="floor3">現場３</option><option value="warehouse">倉庫担当</option></select></label><label>所属工場<input name="factory_auth_code" maxlength="80" placeholder="空欄は我支店"></label>${currentUser.role==='owner'?'<label class="checklabel"><input type="checkbox" name="admin">管理者</label><label class="checklabel"><input type="checkbox" name="sales_manager">営業管理者</label>':''}<button class="primary" type="submit">追加</button></form><h3>工場ログインを追加</h3><form id="createfactory" class="grid"><label>ログインID<input name="login" maxlength="80" required autocomplete="off"></label><label>認証コード<input name="factory_auth_code" maxlength="80" required></label><label>パスワード<input name="password" type="password" minlength="12" maxlength="128" required autocomplete="new-password"></label><button class="primary" type="submit">工場ログインを追加</button></form><p id="accounterror" role="alert"></p><h3>登録済みの利用者</h3><div class="tablewrap"><table><thead><tr><th>ID / 氏名</th><th>業務権限</th><th>所属工場</th><th>管理者</th><th>営業管理者</th><th>マーク管理</th><th>利用状態</th><th>操作</th></tr></thead><tbody>${users.map(u=>{const locked=u.role==='owner'||u.id===currentUser.id||(currentUser.role!=='owner'&&u.manage);const nameEditable=!(locked&&!(u.id===currentUser.id&&currentUser.role==='owner'));const loginEditable=currentUser.role==='owner';return `<tr data-user="${u.id}"><td>${loginEditable?`<input data-field="login" type="${u.factory_auth_code?'text':'email'}" value="${esc(u.nameOnly?'':u.login)}" maxlength="80" ${u.role==='owner'?'required':''} placeholder="${u.role==='owner'?'':'空欄はログインなし'}" autocomplete="off" aria-label="${esc(u.name)}のログインID">`:esc(u.nameOnly?'ログインなし':u.login)}${nameEditable?`<input data-field="name" value="${esc(u.name)}" maxlength="80" required aria-label="${esc(u.login)}の氏名">`:`<strong>${esc(u.name)}</strong>`}${u.must_change?'<small>仮パスワード変更待ち</small>':''}</td><td>${u.role==='owner'?'主管理者':`<select aria-label="${esc(u.login)}の業務権限" data-field="role" ${locked?'disabled':''}><option value="sales" ${u.role==='sales'?'selected':''}>営業</option><option value="floor" ${u.role==='floor'?'selected':''}>現場</option><option value="floor2" ${u.role==='floor2'?'selected':''}>現場２</option><option value="floor3" ${u.role==='floor3'?'selected':''}>現場３</option><option value="warehouse" ${u.role==='warehouse'?'selected':''}>倉庫担当</option></select>`}</td><td>${u.role==='owner'?'我支店':`<input data-field="factory_auth_code" value="${esc(u.factory_auth_code||'')}" maxlength="80" placeholder="空欄は我支店" ${locked?'disabled':''} aria-label="${esc(u.login||u.name)}の所属工場">`}</td><td>${u.role==='owner'?'主管理者':`<input type="checkbox" data-field="admin" aria-label="${esc(u.login)}の管理者" ${(u.manage||u.overview)&&!['floor2','floor3','warehouse'].includes(u.role)?'checked':''} ${locked||currentUser.role!=='owner'||['floor2','floor3','warehouse'].includes(u.role)?'disabled':''}>`}</td><td>${u.role==='owner'?'—':`<input type="checkbox" data-field="sales_manager" aria-label="${esc(u.login||u.name)}の営業管理者" ${u.sales_manager?'checked':''} ${locked||currentUser.role!=='owner'?'disabled':''}>`}</td><td>${u.role==='owner'?'—':`<input type="checkbox" data-field="mark_kintai" aria-label="${esc(u.login||u.name)}のマーク管理" ${u.mark_kintai?'checked':''} ${locked?'disabled':''}>`}</td><td><select data-field="active" aria-label="${esc(u.login)}の利用状態" ${locked?'disabled':''}><option value="1" ${u.active?'selected':''}>有効</option><option value="0" ${!u.active?'selected':''}>停止</option></select></td><td>${locked?(u.id===currentUser.id&&currentUser.role==='owner'?'<button class="saveuser quiet">ログインID・氏名を保存</button>':'—'):`<button class="saveuser quiet">設定を保存</button>${u.nameOnly?'':`<button class="resetuser quiet">パスワード再設定</button>`}`}</td></tr>`}).join('')}</tbody></table></div><details><summary>利用者管理・ログインの履歴（最新200件）</summary>${logs.map(x=>`<p>${esc(x.at)}　${esc(x.actor)}<br>${esc(x.action)} ／ ${esc(x.target)}</p>`).join('')||'<p>履歴はありません。</p>'}</details></div>`;
 $('#accountclose').onclick=()=>manageDialog.close();if(!manageDialog.open)manageDialog.showModal();
 const createLogin=$('#createuser [name=login]'),createRole=$('#createuser [name=role]');const syncCreateLogin=()=>{const floor=createRole.value==='floor';const limited=['floor2','floor3','warehouse'].includes(createRole.value);createLogin.required=!floor;createLogin.placeholder=floor?'現場の作業者は空欄で氏名だけ':'name@example.co.jp';const admin=$('#createuser [name=admin]');if(admin){admin.disabled=limited;if(limited)admin.checked=false}};createRole.onchange=syncCreateLogin;syncCreateLogin();$('#createuser').onsubmit=async e=>{e.preventDefault();const d=Object.fromEntries(new FormData(e.currentTarget));d.admin=!!d.admin;d.sales_manager=!!d.sales_manager;await accountAction('/api/users/create',d)};
 $('#createfactory').onsubmit=async e=>{e.preventDefault();const d=Object.fromEntries(new FormData(e.currentTarget));await accountAction('/api/users/create-factory',d)};
 manageDialog.querySelectorAll('[data-user]').forEach(row=>{const u=users.find(x=>x.id===+row.dataset.user);const save=row.querySelector('.saveuser'),reset=row.querySelector('.resetuser');const roleEl=row.querySelector('[data-field="role"]');const adminEl=row.querySelector('[data-field="admin"]');if(roleEl&&adminEl&&currentUser.role==='owner'&&!roleEl.disabled)roleEl.onchange=()=>{const limited=['floor2','floor3','warehouse'].includes(roleEl.value);adminEl.disabled=limited;if(limited)adminEl.checked=false};if(save)save.onclick=async()=>{const name=row.querySelector('[data-field="name"]').value;const loginEl=row.querySelector('[data-field="login"]');const body={id:u.id,version:u.version,name};if(loginEl)body.login=loginEl.value;if(roleEl){body.role=roleEl.value;body.active=row.querySelector('[data-field="active"]').value==='1';if(adminEl)body.admin=adminEl.checked;const salesMgrEl=row.querySelector('[data-field="sales_manager"]');if(salesMgrEl&&!salesMgrEl.disabled)body.sales_manager=salesMgrEl.checked;const markEl=row.querySelector('[data-field="mark_kintai"]');if(markEl)body.mark_kintai=markEl.checked}const factoryEl=row.querySelector('[data-field="factory_auth_code"]');if(factoryEl&&!factoryEl.disabled)body.factory_auth_code=factoryEl.value;if(!confirm(roleEl?`${u.name}さんの${loginEl?'ログインID・':''}氏名・権限・利用状態を変更しますか？`:`${loginEl?'ログインID・':''}氏名を変更しますか？`))return;await accountAction('/api/users/update',body)};if(reset)reset.onclick=async()=>{if(!confirm(`${u.name}さんの仮パスワードを再発行しますか？以前のパスワードは無効になります。`))return;await accountAction('/api/users/reset',{id:u.id,version:u.version})}});
}
async function accountAction(path,data){manageDialog.querySelectorAll('button').forEach(b=>b.disabled=true);try{const r=await api(path,data);if(r.name&&data.id===currentUser.id){currentUser.name=r.name;if(r.login)currentUser.login=r.login;const label=document.querySelector('#accountbar b');if(label)label.textContent=r.name}await openAccounts();const shipSel=$('#shipworker');if(shipSel)delete shipSel.dataset.ready;const crimpSel=$('#crimpworker');if(crimpSel)delete crimpSel.dataset.ready;if(typeof loadShipWorkers==='function'&&typeof view!=='undefined'&&view==='ship')loadShipWorkers().catch(()=>{});if(r.temporary)showSecret(`${r.login} の仮パスワード`,r.temporary,'本人に伝えてください。初回ログイン時に変更が必要です。この値は閉じると再表示できません。');else if(r.nameOnly)toast(`${r.name}さんを氏名だけ登録しました。出荷仕分けの作業者に出ます。`);else if(path==='/api/users/create-factory')toast('工場ログインを追加しました。');else toast('利用者の設定を保存しました。')}catch(e){$('#accounterror').textContent=e.message}finally{manageDialog.querySelectorAll('button').forEach(b=>b.disabled=false)}}
const fieldNames={customer:'顧客名',employee:'従業員名',owner:'営業担当',received:'受付日',ship:'発送予定日',delivery:'納品予定日',due:'作業期限',request:'受付内容',department:'部署',code:'顧客コード',management:'管理番号',contract:'契約区分',method:'納品方法',methodNote:'納品方法（その他）',shipWorker:'作業者',shipMethod:'出荷方法',barcodeScanBy:'バーコード発行の作業者',barcodeScanAt:'バーコード発行の日時',stockScanBy:'在庫合わせの作業者',stockScanAt:'在庫合わせの日時',setScanBy:'セット作業の作業者',setScanAt:'セット作業の日時',car:'号車',packing:'納品形態',nameColor:'ネーム色',barcodeColor:'バーコード色',notes:'備考',status:'作業状況',printedAt:'印刷済み',items:'商品明細',sample:'サンプル'};
Object.assign(fieldNames,{template:'指示書の書式',employmentDate:'入社日',sex:'性別',phonetic:'ふりがな',setType:'セット / 部署区分',employeeNumber:'社員番号',repair:'修理内容',finishDate:'仕上り予定日',markShipDate:'マーク出荷日',floorProgress:'現場の状況',repairRequestedDate:'修理依頼日',repairReadyDate:'仕上がり予定日',shipEstimateDate:'代わりのマーク出荷日',shipEstimateUnknown:'代わりのマーク出荷日は未定',floorNote:'理由・連絡事項',salesConfirmPending:'納期確認',salesConfirmedAt:'納期の確認日時',salesConfirmedBy:'納期の確認者',salesConfirmNote:'確認メモ',salesConfirmedEstimate:'確認した出荷見込日',salesConfirmedUnknown:'確認した未定',salesConfirmedMark:'確認したマーク出荷日',shortages:'不足商品',destination:'期限時の置き場所',enclosures:'同梱物',advance:'先出の有無',advanceCondition:'先出の条件',chestBarcode:'胸バーコード',nameRequired:'ネームの有無'});
function historyMarkup(x){let changes={};try{changes=JSON.parse(x.changes||'{}')}catch{}const readable=v=>v===null||v===''?'未設定':typeof v==='object'?JSON.stringify(v):String(v);return `<div class="historyentry"><b>${esc(x.at.replace('T',' '))}　${esc(x.actor||'ログイン導入前（操作者未記録）')}</b><p>${esc(x.action)}</p>${Object.entries(changes).map(([k,v])=>`<div><strong>${esc(fieldNames[k]||k)}</strong><br><del>${esc(readable(v.before))}</del><br>${esc(readable(v.after))}</div>`).join('')}</div>`}
function firstWorkspacePath(allowed){
 const order=[['desk','/?module=desk'],['info','/?module=info'],['stock','/?module=stock'],['contracts','/customer-contracts'],['web','/request-web'],['rental','/rental'],['cleaning','/cleaning-sort'],['estimates','/estimates'],['mark','/?module=mark']];
 return (order.find(([key])=>allowed[key])||[])[1];
}
function showWorkspaceHome(){
 document.documentElement.dataset.workspaceEntry='home';
 document.getElementById('workspace-home').hidden=false;
 document.title='業務を選ぶ | エンパイアー';
}
async function initializeWorkspaceEntry(){
 const query=new URLSearchParams(location.search),requested=query.get('module');
 const home=!location.search||requested==='home';
 const owner=currentUser.role==='owner',manage=!!currentUser.manage;
 const allowed={desk:true,info:true,cleaning:true,contracts:owner||currentUser.role==='sales'||manage,web:owner||currentUser.role==='sales'||manage,estimates:owner||manage||!!currentUser.sales_manager,rental:owner||['sales','warehouse'].includes(currentUser.role)||manage,stock:owner||currentUser.role==='warehouse'||currentUser.role==='floor3'||manage||!!currentUser.overview,mark:owner||currentUser.role==='floor3'||manage||!!currentUser.overview||!!currentUser.mark_kintai};
 const fallback=firstWorkspacePath(allowed);
 document.querySelectorAll('[data-workspace]').forEach(card=>card.hidden=!allowed[card.dataset.workspace]);
 document.getElementById('workspace-user-name').textContent=currentUser.name;
 document.getElementById('workspace-logout').onclick=logout;
 document.getElementById('workspace-password').onclick=()=>document.getElementById('mypassword').click();
 if(home&&showTopMenu){showWorkspaceHome();return}
 if(home&&!showTopMenu){
  if(allowed.desk){document.documentElement.removeAttribute('data-workspace-entry');document.getElementById('workspace-home').hidden=true;document.title='指示書デスク';await showCatalog('desk');return}
  if(fallback&&fallback!=='/'&&fallback!==location.pathname+location.search){location.replace(fallback);return}
  showWorkspaceHome();return
 }
 document.documentElement.removeAttribute('data-workspace-entry');document.getElementById('workspace-home').hidden=true;
 if(requested==='stock'&&allowed.stock)await showCatalog('stock');
 else if(requested==='mark'&&allowed.mark)await showCatalog('kintai');
 else if(requested==='desk'&&allowed.desk)await showCatalog('desk');
 else if(requested==='info'&&allowed.info)await showCatalog('info');
 else if(['desk','info','stock','mark'].includes(requested)){location.replace(showTopMenu?'/':(fallback&&fallback!='/'?fallback:'/'));}
}
startAuth();
