/* 利用者管理: 従業員・顧客・下請け先 */
(() => {
  'use strict';

  const PERMISSIONS = [
    ['assigned', '割り当てた顧客の閲覧・編集あり'],
    ['slips', '入荷・出荷・納品書のみ'],
  ];
  let currentTab = 'employees';
  let customerState = { customers: [], accounts: [], sites: [] };
  let customerEditing = null;
  let customerMode = 'create';
  let customerPickedSites = [];
  let importPreview = [];

  const gaInline = location.pathname === '/general-admin';

  function dialog() {
    if (typeof manageDialog !== 'undefined' && manageDialog) return manageDialog;
    let node = document.getElementById('accounts');
    if (!node) {
      node = document.createElement(gaInline ? 'section' : 'dialog');
      node.id = 'accounts';
      document.body.append(node);
    }
    return node;
  }

  function $(sel) {
    return dialog().querySelector(sel);
  }

  function tabFromLocation() {
    const tab = new URLSearchParams(location.search).get('tab');
    if (tab === 'customers' || tab === 'customer') return 'customers';
    if (tab === 'subcontractors' || tab === 'factories') return 'subcontractors';
    return 'employees';
  }

  function permissionOptions(selected) {
    return PERMISSIONS.map(([value, label]) => (
      `<option value="${value}" ${selected === value ? 'selected' : ''}>${label}</option>`
    )).join('');
  }

  function accountsTable(kind) {
    return gaInline ? `<table class="ga-accounts-table ga-accounts-${kind}">` : '<table>';
  }

  function fillAccountsCellTitles() {
    if (!gaInline) return;
    dialog().querySelectorAll('.tablewrap th, .tablewrap td').forEach((cell) => {
      if (cell.querySelector('input,select,textarea,button')) {
        cell.removeAttribute('title');
        return;
      }
      const text = String(cell.textContent || '').replace(/\s+/g, ' ').trim();
      if (text) cell.title = text;
      else cell.removeAttribute('title');
    });
  }

  function employeeRows(users) {
    return users.map((u) => {
      const locked = u.role === 'owner' || u.id === currentUser.id || (currentUser.role !== 'owner' && u.manage);
      const nameEditable = !(locked && !(u.id === currentUser.id && currentUser.role === 'owner'));
      const loginEditable = currentUser.role === 'owner';
      return `<tr data-user="${u.id}"><td>${loginEditable ? `<input data-field="login" type="email" value="${esc(u.nameOnly ? '' : u.login)}" maxlength="80" ${u.role === 'owner' ? 'required' : ''} placeholder="${u.role === 'owner' ? '' : '空欄はログインなし'}" autocomplete="off" aria-label="${esc(u.name)}のログインID">` : esc(u.nameOnly ? 'ログインなし' : u.login)}${nameEditable ? `<input data-field="name" value="${esc(u.name)}" maxlength="80" required aria-label="${esc(u.login)}の氏名">` : `<strong>${esc(u.name)}</strong>`}${u.must_change ? '<small>仮パスワード変更待ち</small>' : ''}</td><td>${u.role === 'owner' ? '主管理者' : `<select aria-label="${esc(u.login)}の業務権限" data-field="role" ${locked ? 'disabled' : ''}><option value="sales" ${u.role === 'sales' ? 'selected' : ''}>営業</option><option value="floor" ${u.role === 'floor' ? 'selected' : ''}>現場</option><option value="floor2" ${u.role === 'floor2' ? 'selected' : ''}>現場２</option><option value="floor3" ${u.role === 'floor3' ? 'selected' : ''}>現場３</option><option value="warehouse" ${u.role === 'warehouse' ? 'selected' : ''}>倉庫担当</option></select>`}</td><td>${u.role === 'owner' ? '主管理者' : `<input type="checkbox" data-field="admin" aria-label="${esc(u.login)}の管理者" ${(u.manage || u.overview) && !['floor2', 'floor3', 'warehouse'].includes(u.role) ? 'checked' : ''} ${locked || currentUser.role !== 'owner' || ['floor2', 'floor3', 'warehouse'].includes(u.role) ? 'disabled' : ''}>`}</td><td>${u.role === 'owner' ? '—' : `<input type="checkbox" data-field="sales_manager" aria-label="${esc(u.login || u.name)}の営業管理者" ${u.sales_manager ? 'checked' : ''} ${locked || currentUser.role !== 'owner' ? 'disabled' : ''}>`}</td><td>${u.role === 'owner' ? '—' : `<input type="checkbox" data-field="mark_kintai" aria-label="${esc(u.login || u.name)}のマーク管理" ${u.mark_kintai ? 'checked' : ''} ${locked ? 'disabled' : ''}>`}</td><td><select data-field="active" aria-label="${esc(u.login)}の利用状態" ${locked ? 'disabled' : ''}><option value="1" ${u.active ? 'selected' : ''}>有効</option><option value="0" ${!u.active ? 'selected' : ''}>停止</option></select></td><td>${locked ? (u.id === currentUser.id && currentUser.role === 'owner' ? '<button class="saveuser quiet">ログインID・氏名を保存</button>' : '—') : `<button class="saveuser quiet">設定を保存</button>${u.nameOnly ? '' : '<button class="resetuser quiet">パスワード再設定</button>'}`}</td></tr>`;
    }).join('');
  }

  function employeesHtml(users, logs) {
    return `<p>一般利用者は初回ログイン時に仮パスワードを変更します。設定変更・利用停止・再設定時には、その人のログイン状態を解除します。現場の作業者はメールアドレスを空欄にできます。空欄の人はログインできず、出荷仕分けの作業者一覧にだけ出ます。現場２はメールアドレスが必要で、顧客・商品情報と宛名書きだけ使えます。</p>
<h3>利用者を追加</h3>
<form id="createuser" class="grid"><label>ログインID（メールアドレス）<input name="login" type="email" maxlength="80" placeholder="現場の作業者は空欄で氏名だけ"></label><label>氏名<input name="name" required maxlength="80"></label><label>業務権限<select name="role"><option value="sales">営業</option><option value="floor" selected>現場</option><option value="floor2">現場２</option><option value="floor3">現場３</option><option value="warehouse">倉庫担当</option></select></label>${currentUser.role === 'owner' ? '<label class="checklabel"><input type="checkbox" name="admin">管理者</label><label class="checklabel"><input type="checkbox" name="sales_manager">営業管理者</label>' : ''}<button class="primary" type="submit">追加</button></form>
<h3>登録済みの利用者</h3>
<div class="tablewrap">${accountsTable('employees')}<thead><tr><th>ID / 氏名</th><th>業務権限</th><th>管理者</th><th>営業管理者</th><th>マーク管理</th><th>利用状態</th><th>操作</th></tr></thead><tbody>${employeeRows(users)}</tbody></table></div>
<details><summary>利用者管理・ログインの履歴（最新200件）</summary>${logs.map((x) => `<p>${esc(x.at)}　${esc(x.actor)}<br>${esc(x.action)} ／ ${esc(x.target)}</p>`).join('') || '<p>履歴はありません。</p>'}</details>`;
  }

  function customersHtml() {
    return `<button type="button" id="customer-new">顧客IDを追加</button>
<label>一覧を検索<input id="customer-search" placeholder="顧客名・担当者名・メールアドレス"></label>
<p id="customer-message" role="status"></p>
<div class="tablewrap">${accountsTable('customers')}<thead><tr><th>顧客</th><th>担当者</th><th>ログインID（メール）</th><th>通知先</th><th>見られる範囲</th><th>状態</th><th>操作</th></tr></thead><tbody id="customer-rows"></tbody></table></div>
<dialog id="customer-editor"><form id="customer-form"><h2 id="customer-title"></h2>
<label>顧客<select name="customer_id" required></select></label>
<section id="customer-scope-box"><p>見られる範囲</p>
<label class="checklabel"><input type="radio" name="scope_mode" value="all" checked> すべての拠点</label>
<label class="checklabel"><input type="radio" name="scope_mode" value="pick"> 拠点を選ぶ</label>
<button type="button" id="customer-scope-open" hidden>拠点を選ぶ</button>
<p id="customer-scope-summary" class="small"></p></section>
<label>担当者名<input name="name" maxlength="80" required></label>
<label>ログインID（メールアドレス）<input name="email" type="email" maxlength="254" required autocomplete="off"></label>
<label>通知先メール（空欄ならログインIDと同じ）<input name="notification_email" type="email" maxlength="254"></label>
<label>利用状態<select name="active"><option value="1">有効</option><option value="0">停止</option></select></label>
<section id="customer-passwords"><p>パスワードは12～128文字。保存後は表示できません。</p>
<label>パスワード<input name="password" type="password" minlength="12" maxlength="128" autocomplete="new-password"></label>
<label>パスワードの確認<input name="confirm" type="password" autocomplete="new-password"></label></section>
<p id="customer-error" role="alert"></p>
<button type="submit">保存</button> <button type="button" id="customer-cancel">キャンセル</button></form></dialog>
<dialog id="customer-scope-dialog"><div class="customer-scope-head"><strong>拠点を選ぶ</strong><button type="button" id="customer-scope-close">閉じる</button></div>
<input id="customer-scope-search" type="search" placeholder="拠点名で検索">
<div id="customer-scope-list" class="customer-scope-list"></div>
<button type="button" id="customer-scope-apply">この拠点にする</button></dialog>`;
  }

  function subcontractorsHtml(rows) {
    return `<h3>下請け先を追加</h3>
<form id="createsub" class="grid">
<label>工場名<input name="name" maxlength="80"></label>
<label>認証コード<input name="auth_code" maxlength="80" required></label>
<label>ログインID<input name="login" maxlength="80" autocomplete="off"></label>
<label>パスワード<input name="password" type="password" minlength="12" maxlength="128" autocomplete="new-password"></label>
<label>権限<select name="permission">${permissionOptions('slips')}</select></label>
<label>利用状態<select name="active"><option value="1">利用中</option><option value="0">停止</option></select></label>
<button class="primary" type="submit">追加</button></form>
<h3>認証コードの取り込み</h3>
<form id="importauth" class="grid">
<label>ファイル<input id="importauthfile" name="file" type="file" accept=".csv,.txt,.xlsx"></label>
<button type="submit">プレビュー</button></form>
<div id="importpreview" hidden>
<div class="tablewrap">${accountsTable('import')}<thead><tr><th>取り込む</th><th>認証コード</th></tr></thead><tbody id="importpreviewrows"></tbody></table></div>
<button type="button" id="importauthgo">取り込む</button></div>
<h3>登録済みの下請け先</h3>
<div class="tablewrap">${accountsTable('subcontractors')}<thead><tr><th>工場名</th><th>認証コード</th><th>ログインID</th><th>権限</th><th>利用状態</th><th>操作</th></tr></thead><tbody>${rows.map((row) => `<tr data-sub="${row.id}">
<td><input data-field="name" value="${esc(row.name)}" maxlength="80" aria-label="${esc(row.auth_code)}の工場名"></td>
<td><input data-field="auth_code" value="${esc(row.auth_code)}" maxlength="80" aria-label="${esc(row.auth_code)}の認証コード"></td>
<td><input data-field="login" value="${esc(row.login)}" maxlength="80" autocomplete="off" aria-label="${esc(row.auth_code)}のログインID"></td>
<td><select data-field="permission" aria-label="${esc(row.auth_code)}の権限">${permissionOptions(row.permission)}</select></td>
<td><select data-field="active" aria-label="${esc(row.auth_code)}の利用状態"><option value="1" ${row.active ? 'selected' : ''}>利用中</option><option value="0" ${!row.active ? 'selected' : ''}>停止</option></select></td>
<td><button type="button" class="savesub quiet">設定を保存</button><button type="button" class="resetsub quiet">パスワード再発行</button></td>
</tr>`).join('')}</tbody></table></div>`;
  }

  function bindEmployees(users) {
    const createLogin = $('#createuser [name=login]');
    const createRole = $('#createuser [name=role]');
    const syncCreateLogin = () => {
      const floor = createRole.value === 'floor';
      const limited = ['floor2', 'floor3', 'warehouse'].includes(createRole.value);
      createLogin.required = !floor;
      createLogin.placeholder = floor ? '現場の作業者は空欄で氏名だけ' : 'name@example.co.jp';
      const admin = $('#createuser [name=admin]');
      if (admin) {
        admin.disabled = limited;
        if (limited) admin.checked = false;
      }
    };
    createRole.onchange = syncCreateLogin;
    syncCreateLogin();
    $('#createuser').onsubmit = async (e) => {
      e.preventDefault();
      const d = Object.fromEntries(new FormData(e.currentTarget));
      d.admin = !!d.admin;
      d.sales_manager = !!d.sales_manager;
      await accountAction('/api/users/create', d);
    };
    dialog().querySelectorAll('[data-user]').forEach((row) => {
      const u = users.find((x) => x.id === +row.dataset.user);
      const save = row.querySelector('.saveuser');
      const reset = row.querySelector('.resetuser');
      const roleEl = row.querySelector('[data-field="role"]');
      const adminEl = row.querySelector('[data-field="admin"]');
      if (roleEl && adminEl && currentUser.role === 'owner' && !roleEl.disabled) {
        roleEl.onchange = () => {
          const limited = ['floor2', 'floor3', 'warehouse'].includes(roleEl.value);
          adminEl.disabled = limited;
          if (limited) adminEl.checked = false;
        };
      }
      if (save) {
        save.onclick = async () => {
          const name = row.querySelector('[data-field="name"]').value;
          const loginEl = row.querySelector('[data-field="login"]');
          const body = { id: u.id, version: u.version, name };
          if (loginEl) body.login = loginEl.value;
          if (roleEl) {
            body.role = roleEl.value;
            body.active = row.querySelector('[data-field="active"]').value === '1';
            if (adminEl) body.admin = adminEl.checked;
            const salesMgrEl = row.querySelector('[data-field="sales_manager"]');
            if (salesMgrEl && !salesMgrEl.disabled) body.sales_manager = salesMgrEl.checked;
            const markEl = row.querySelector('[data-field="mark_kintai"]');
            if (markEl) body.mark_kintai = markEl.checked;
          }
          if (!confirm(roleEl ? `${u.name}さんの${loginEl ? 'ログインID・' : ''}氏名・権限・利用状態を変更しますか？` : `${loginEl ? 'ログインID・' : ''}氏名を変更しますか？`)) return;
          await accountAction('/api/users/update', body);
        };
      }
      if (reset) {
        reset.onclick = async () => {
          if (!confirm(`${u.name}さんの仮パスワードを再発行しますか？以前のパスワードは無効になります。`)) return;
          await accountAction('/api/users/reset', { id: u.id, version: u.version });
        };
      }
    });
  }

  function renderCustomers() {
    const q = ($('#customer-search').value || '').toLowerCase();
    $('#customer-rows').innerHTML = customerState.accounts.map((a) => ({
      ...a,
      customer: customerState.customers.find((c) => c.id === a.customer_id)?.name || `顧客ID ${a.customer_id}（現在は無効）`,
    })).filter((a) => [a.customer, a.email, a.name, a.notification_email, customerScopeText(a)].join(' ').toLowerCase().includes(q)).map((a) => (
      `<tr><td>${esc(a.customer)}</td><td>${esc(a.name)}</td><td>${esc(a.email)}</td><td>${esc(a.notification_email || a.email)}</td><td>${esc(customerScopeText(a))}</td><td>${a.active ? '有効' : '停止'}</td><td><button data-edit="${a.id}">編集・停止</button><button data-reset="${a.id}">パスワード再設定</button></td></tr>`
    )).join('');
    $('#customer-rows').querySelectorAll('button').forEach((b) => {
      b.onclick = () => openCustomer(customerState.accounts.find((a) => a.id === +(b.dataset.edit || b.dataset.reset)), b.dataset.reset ? 'reset' : 'update');
    });
    fillAccountsCellTitles();
  }

  function companySites(cid) {
    return (customerState.sites || []).filter((s) => s.customer_id === Number(cid));
  }

  function customerScopeText(account) {
    if (!account || (account.scope_all !== 0 && account.scope_all !== false)) return 'すべて';
    const names = (account.site_ids || []).map((id) => (customerState.sites || []).find((s) => s.id === id)?.name || id);
    return names.length ? names.join('、') : '拠点なし';
  }

  function syncCustomerScopeUi() {
    const form = $('#customer-form');
    const cid = Number(form.elements.customer_id.value);
    const sites = companySites(cid);
    const box = $('#customer-scope-box');
    if (box) box.hidden = customerMode === 'reset' || !cid;
    const pick = form.elements.scope_mode?.value === 'pick' && sites.length;
    form.querySelectorAll('[name=scope_mode]').forEach((el) => {
      el.disabled = !sites.length;
      el.closest('label').hidden = !sites.length;
    });
    const openBtn = $('#customer-scope-open');
    if (openBtn) openBtn.hidden = !pick;
    const summary = $('#customer-scope-summary');
    if (!summary) return;
    summary.textContent = !cid ? '' : !sites.length ? '拠点のない会社です。会社全体が見られます。' : form.elements.scope_mode.value === 'all' ? '今後増えた拠点も含みます。' : (customerPickedSites.length ? customerPickedSites.map((id) => sites.find((s) => s.id === id)?.name || id).join('、') : '拠点が選ばれていません。');
  }

  function renderCustomerScopeList() {
    const form = $('#customer-form');
    const cid = Number(form.elements.customer_id.value);
    const q = ($('#customer-scope-search').value || '').toLowerCase();
    const sites = companySites(cid).filter((s) => !q || s.name.toLowerCase().includes(q));
    $('#customer-scope-list').innerHTML = sites.map((s) => `<label class="checklabel"><input type="checkbox" value="${esc(s.id)}" ${customerPickedSites.includes(s.id) ? 'checked' : ''}> ${esc(s.name)}</label>`).join('') || '<p class="small">該当する拠点はありません。</p>';
  }

  function openCustomer(account, action) {
    customerEditing = account;
    customerMode = action;
    const form = $('#customer-form');
    form.reset();
    $('#customer-error').textContent = '';
    $('#customer-title').textContent = action === 'create' ? '顧客IDを追加' : action === 'reset' ? `${account.name}：パスワード再設定` : '顧客IDを編集';
    form.elements.customer_id.innerHTML = '<option value="">顧客を選択</option>' + customerState.customers.map((c) => `<option value="${c.id}">${esc(c.name)}</option>`).join('');
    for (const k of ['name', 'email', 'notification_email', 'customer_id']) form.elements[k].value = account?.[k] || '';
    form.elements.active.value = account?.active === 0 ? '0' : '1';
    customerPickedSites = [...(account?.site_ids || [])];
    const all = !account || (account.scope_all !== 0 && account.scope_all !== false);
    if (form.elements.scope_mode) form.elements.scope_mode.value = all || !companySites(account?.customer_id).length ? 'all' : 'pick';
    for (const k of ['name', 'email', 'notification_email', 'customer_id', 'active']) {
      form.elements[k].disabled = action === 'reset';
      form.elements[k].parentElement.hidden = action === 'reset';
    }
    $('#customer-passwords').hidden = action === 'update';
    form.elements.password.required = action !== 'update';
    form.elements.confirm.required = action !== 'update';
    syncCustomerScopeUi();
    $('#customer-editor').showModal();
  }

  async function bindCustomers() {
    customerState = await api('/api/customer-accounts');
    renderCustomers();
    $('#customer-new').onclick = () => openCustomer(null, 'create');
    $('#customer-cancel').onclick = () => $('#customer-editor').close();
    $('#customer-search').oninput = renderCustomers;
    $('#customer-form').elements.customer_id.onchange = () => {
      customerPickedSites = [];
      if ($('#customer-form').elements.scope_mode) $('#customer-form').elements.scope_mode.value = 'all';
      syncCustomerScopeUi();
    };
    $('#customer-form').querySelectorAll('[name=scope_mode]').forEach((el) => { el.onchange = syncCustomerScopeUi; });
    $('#customer-scope-open').onclick = () => {
      $('#customer-scope-search').value = '';
      renderCustomerScopeList();
      $('#customer-scope-dialog').showModal();
    };
    $('#customer-scope-close').onclick = () => $('#customer-scope-dialog').close();
    $('#customer-scope-search').oninput = renderCustomerScopeList;
    $('#customer-scope-apply').onclick = () => {
      customerPickedSites = [...$('#customer-scope-list').querySelectorAll('input:checked')].map((x) => x.value);
      $('#customer-scope-dialog').close();
      syncCustomerScopeUi();
    };
    $('#customer-form').onsubmit = async (e) => {
      e.preventDefault();
      $('#customer-error').textContent = '';
      const d = Object.fromEntries(new FormData(e.currentTarget));
      d.action = customerMode;
      d.active = d.active === '1';
      d.scope_all = d.scope_mode !== 'pick' || !companySites(d.customer_id).length;
      d.site_ids = d.scope_all ? [] : customerPickedSites;
      delete d.scope_mode;
      if (customerEditing) {
        d.id = customerEditing.id;
        d.version = customerEditing.version;
      }
      if (customerMode !== 'update' && d.password !== d.confirm) {
        $('#customer-error').textContent = 'パスワードが一致しません。';
        return;
      }
      delete d.confirm;
      if (customerMode !== 'reset' && !d.scope_all && !d.site_ids.length) {
        $('#customer-error').textContent = '見られる拠点を1つ以上選んでください。';
        return;
      }
      try {
        await api('/api/customer-accounts', d);
        $('#customer-editor').close();
        customerState = await api('/api/customer-accounts');
        renderCustomers();
        $('#customer-message').textContent = '保存しました。';
      } catch (err) {
        $('#customer-error').textContent = err.message;
      }
    };
  }

  function readFilePayload(file) {
    return new Promise((resolve, reject) => {
      const name = String(file.name || '').toLowerCase();
      const reader = new FileReader();
      reader.onerror = () => reject(Error('取り込むファイルを確認してください。'));
      if (name.endsWith('.xlsx')) {
        reader.onload = () => {
          const bytes = new Uint8Array(reader.result);
          let binary = '';
          bytes.forEach((value) => { binary += String.fromCharCode(value); });
          resolve({ xlsx_base64: btoa(binary), filename: file.name });
        };
        reader.readAsArrayBuffer(file);
        return;
      }
      reader.onload = () => resolve({ csv: String(reader.result || ''), filename: file.name });
      reader.readAsText(file);
    });
  }

  function renderImportPreview() {
    const box = $('#importpreview');
    box.hidden = !importPreview.length;
    $('#importpreviewrows').innerHTML = importPreview.map((row, index) => (
      `<tr><td><input type="checkbox" data-import-index="${index}" ${row.excluded ? '' : 'checked'}></td><td>${esc(row.auth_code || '（空欄）')}</td></tr>`
    )).join('');
    fillAccountsCellTitles();
  }

  function bindSubcontractors(rows) {
    $('#createsub').onsubmit = async (e) => {
      e.preventDefault();
      const d = Object.fromEntries(new FormData(e.currentTarget));
      d.action = 'create';
      d.active = d.active === '1';
      await accountAction('/api/subcontractors', d);
    };
    $('#importauth').onsubmit = async (e) => {
      e.preventDefault();
      const file = $('#importauthfile').files && $('#importauthfile').files[0];
      if (!file) {
        $('#accounterror').textContent = '取り込むファイルを確認してください。';
        return;
      }
      try {
        const payload = await readFilePayload(file);
        payload.action = 'preview-import';
        const result = await api('/api/subcontractors', payload);
        importPreview = result.rows || [];
        renderImportPreview();
        $('#accounterror').textContent = '';
      } catch (err) {
        $('#accounterror').textContent = err.message;
      }
    };
    const go = $('#importauthgo');
    if (go) {
      go.onclick = async () => {
        const chosen = [...dialog().querySelectorAll('[data-import-index]:checked')].map((input) => importPreview[+input.dataset.importIndex].auth_code).filter(Boolean);
        await accountAction('/api/subcontractors', { action: 'import', auth_codes: chosen, values: importPreview.map((row) => row.auth_code) });
      };
    }
    dialog().querySelectorAll('[data-sub]').forEach((row) => {
      const item = rows.find((x) => x.id === +row.dataset.sub);
      row.querySelector('.savesub').onclick = async () => {
        await accountAction('/api/subcontractors', {
          action: 'update',
          id: item.id,
          version: item.version,
          name: row.querySelector('[data-field="name"]').value,
          auth_code: row.querySelector('[data-field="auth_code"]').value,
          login: row.querySelector('[data-field="login"]').value,
          permission: row.querySelector('[data-field="permission"]').value,
          active: row.querySelector('[data-field="active"]').value === '1',
        });
      };
      row.querySelector('.resetsub').onclick = async () => {
        if (!confirm('パスワードを再発行しますか？以前のパスワードは無効になります。')) return;
        await accountAction('/api/subcontractors', { action: 'reset', id: item.id, version: item.version });
      };
    });
  }

  async function openUserManagement(tab) {
    if (!(currentUser?.manage || currentUser?.role === 'owner')) return;
    currentTab = tab || currentTab || tabFromLocation();
    const users = await api('/api/users');
    const logs = await api('/api/audit');
    const subs = currentTab === 'subcontractors' ? await api('/api/subcontractors') : { rows: [] };
    const body = currentTab === 'customers' ? customersHtml() : currentTab === 'subcontractors' ? subcontractorsHtml(subs.rows || []) : employeesHtml(users, logs);
    dialog().innerHTML = `<div class="dialoghead"><div><h2>利用者管理</h2></div><a class="quiet" id="accountlist" href="/users" target="_blank" rel="noopener">一覧を見る</a><button id="accountclose" class="quiet">閉じる ×</button></div>
<div class="accountpad">
<div class="usertabs" role="tablist">
<button type="button" role="tab" data-user-tab="employees" aria-selected="${currentTab === 'employees'}">従業員</button>
<button type="button" role="tab" data-user-tab="customers" aria-selected="${currentTab === 'customers'}">顧客</button>
<button type="button" role="tab" data-user-tab="subcontractors" aria-selected="${currentTab === 'subcontractors'}">下請け先</button>
</div>
<p id="accounterror" role="alert"></p>
<div id="usertabbody">${body}</div>
</div>`;
    if (gaInline) {
      const host = document.getElementById('ga-content');
      if (host && dialog().parentNode !== host) host.append(dialog());
    }
    $('#accountclose').onclick = () => { if (typeof dialog().close === 'function') dialog().close(); };
    if (gaInline) $('#accountclose').hidden = true;
    else if (!dialog().open) dialog().showModal();
    dialog().querySelectorAll('[data-user-tab]').forEach((btn) => {
      btn.onclick = () => openUserManagement(btn.dataset.userTab);
    });
    if (currentTab === 'employees') bindEmployees(users);
    if (currentTab === 'customers') await bindCustomers();
    if (currentTab === 'subcontractors') bindSubcontractors(subs.rows || []);
    fillAccountsCellTitles();
  }

  window.openUserManagement = openUserManagement;
  window.userManagementTabFromLocation = tabFromLocation;
})();
