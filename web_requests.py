"""WEB依頼の部署・採用品設定。在庫DBは読み取り専用。"""
import web_request_inheritance as inheritance
import web_request_organizations as organizations
import web_request_department_registry as department_registry
import web_request_company_contracts as company_contracts
import web_request_product_display as product_display
import product_display as customer_product_display
import auth
import unicodedata
import json
import copy
import base64
import io
from datetime import datetime
from contextlib import closing
import sqlite3

def schema(c):
    c.executescript('''
    CREATE TABLE IF NOT EXISTS web_request_departments (
      id INTEGER PRIMARY KEY, customer_id INTEGER NOT NULL, name TEXT NOT NULL,
      UNIQUE(customer_id,name));
    CREATE TABLE IF NOT EXISTS web_request_uniforms (
      id INTEGER PRIMARY KEY, department_id INTEGER NOT NULL, product_id INTEGER NOT NULL,
      display_name TEXT NOT NULL DEFAULT '', sizes TEXT NOT NULL DEFAULT '[]',
      published INTEGER NOT NULL DEFAULT 0, UNIQUE(department_id,product_id));
    ''')
    c.execute("CREATE TABLE IF NOT EXISTS web_request_customer_settings (customer_id INTEGER PRIMARY KEY, version INTEGER NOT NULL DEFAULT 0, draft TEXT NOT NULL, publication TEXT, status TEXT NOT NULL DEFAULT 'draft')")

    department_registry.schema(c)
    organizations.schema(c)
    product_display.schema(c)
    customer_product_display.schema(c)
    inheritance.schema(c)
    import web_request_cleaning_fees as cleaning_fees
    cleaning_fees.schema(c)

def catalog(path):
    if not path.exists(): return {'customers':[], 'products':[]}
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as s:
        s.row_factory=sqlite3.Row
        cols={r[1] for r in s.execute('PRAGMA table_info(customers)')}
        def colsql(name):
            return name if name in cols else "'' AS "+name
        customers=[]
        trade_order=('レンタル','リース','CL')
        def trade_types(raw):
            parts={x.strip() for x in str(raw or '').replace('、',',').replace('・',',').split(',') if x.strip()}
            return [t for t in trade_order if t in parts]
        try:
            import barcode_label_layout as _bll
        except ImportError:
            import sys
            from pathlib import Path as _P
            _root=str(_P(__file__).resolve().parent)
            if _root not in sys.path:sys.path.insert(0,_root)
            import barcode_label_layout as _bll
        for r in s.execute('SELECT id,name,kana,'+colsql('customer_code')+','+colsql('postal_code')+','+colsql('address')+','+colsql('phone')+','+colsql('contact')+','+colsql('fax')+','+colsql('email')+','+colsql('memo')+','+colsql('trade_types')+','+colsql('counterparty_code')+','+colsql('delivery_slip_format')+','+colsql('delivery_slip_note')+','+colsql('barcode_label_layout')+','+colsql('updated_at')+' FROM customers WHERE active=1 ORDER BY name'):
            layout_raw=(r['barcode_label_layout'] if 'barcode_label_layout' in r.keys() else '') or ''
            customers.append(dict(id=r['id'],name=r['name'],kana=r['kana'] or '',address=r['address'] or '',phone=r['phone'] or '',contact=r['contact'] or '',customerCode=r['customer_code'] or '',postalCode=r['postal_code'] or '',fax=r['fax'] or '',email=r['email'] or '',memo=r['memo'] or '',tradeTypes=trade_types(r['trade_types'] if 'trade_types' in r.keys() else ''),counterpartyCode=(r['counterparty_code'] if 'counterparty_code' in r.keys() else '') or '',deliverySlipFormat=(r['delivery_slip_format'] if 'delivery_slip_format' in r.keys() else '') or '',deliverySlipNote=(r['delivery_slip_note'] if 'delivery_slip_note' in r.keys() else '') or '',barcodeLabelLayout=_bll.parse_stored(layout_raw),updatedAt=r['updated_at'] or ''))

        manufacturer="manufacturer" if "manufacturer" in {r[1] for r in s.execute("PRAGMA table_info(products)")} else "'' AS manufacturer"
        products=[dict(r) for r in s.execute("SELECT id,code,name,color,"+manufacturer+" FROM products WHERE active=1 AND merged_into_id IS NULL AND category IN ('','制服') ORDER BY name,id")]
        sizes={}
        for r in s.execute('SELECT product_id,label FROM product_sizes ORDER BY sort_order,id'):
            sizes.setdefault(r['product_id'],[]).append(r['label'])
        links={}
        for r in s.execute('SELECT DISTINCT customer_id,product_id FROM customer_products WHERE active=1'):
            links.setdefault(r['product_id'],[]).append(r['customer_id'])
        for p in products:
            p['sizes']=sizes.get(p['id'],[])
            p['customers']=links.get(p['id'],[])
        return {'customers':customers,'products':products}

REQUEST_TYPES = ['新規', 'サイズ交換', '破損交換', '追加・補充', 'その他']

def can_open(u):
    return bool(u and not u['must_change'] and (u['role'] in ('owner','sales') or u['manage']))

def default_config():
    return dict(primary_user_id=None, backup_user_id=None, delivery_to='', receive_place='', customer_note='', request_types=REQUEST_TYPES[:], departments=[])

def read_config(c,cid):
    row=c.execute('SELECT * FROM web_request_customer_settings WHERE customer_id=?',(cid,)).fetchone()
    if row:
        draft=json.loads(row['draft']);company_contracts.expand_company_contracts(draft)
        publication=json.loads(row['publication']) if row['publication'] else None
        if isinstance(publication, dict) and isinstance(publication.get('config'), dict):
            company_contracts.expand_company_contracts(publication['config'])
        return dict(customer_id=cid,version=row['version'],draft=draft,publication=publication,status=row['status'])
    cfg=default_config()
    # Preserve previous department/uniform settings as drafts requiring handling selection.
    for dep in c.execute('SELECT * FROM web_request_departments WHERE customer_id=?',(cid,)):
        uniforms=[dict(r) for r in c.execute('SELECT * FROM web_request_uniforms WHERE department_id=?',(dep['id'],))]
        cfg['departments'].append(dict(id='legacy-'+str(dep['id']),name=dep['name'],contracts=[dict(id='legacy-contract-'+str(dep['id']),name='標準契約',kind='要設定',default_qty=1,active=True,uniforms=[dict(id='legacy-uniform-'+str(x['id']),customer_product_id=None,product_id=x['product_id'],display_name=x['display_name'],description='',default_qty=1,sort_order=0,photo='',active=bool(x['published'])) for x in uniforms])]))
    return dict(customer_id=cid,version=0,draft=cfg,publication=None,status='draft')

def permitted(profile,u):
    if u is None or u['role']=='owner' or u['manage']: return True
    cfg=profile['draft']; assigned=[cfg.get('primary_user_id'),cfg.get('backup_user_id')]
    return not any(assigned) or u['id'] in assigned

def state(c,path,user=None,preview_account_id=None,preview_page_id=None,preview_customer_id=None,customer_account=None):
    data=catalog(path)
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as s:
        s.row_factory=sqlite3.Row
        data['handles']=[dict(r) for r in s.execute('SELECT id,customer_id,product_id,embroidery FROM customer_products WHERE active=1')]
    profiles=[read_config(c,x['id']) for x in data['customers']]
    org=organizations.read(c)
    assigned=organizations.staff_ids(org,user['id']) if user else set()
    data['profiles']=[x for x in profiles if permitted(x,user) or x['customer_id'] in assigned]
    preview_count=sum(x is not None for x in (preview_account_id,preview_page_id,preview_customer_id))
    preview=preview_count>0 or customer_account is not None
    if customer_account is not None:
        import customer_accounts as customer_login
        cid=int(customer_account['customer_id'])
        customer=next((x for x in data['customers'] if x['id']==cid),None)
        if customer is None:raise PermissionError('この会社は確認できません。')
        scope={cid};visible=customer_login.allowed_node_ids(c,customer_account,org);can_request=True
        data['customerSession']=True
        data['previewAccountId']=customer_account['id']
        data['previewAccountName']=customer_account['name']
        data['profiles']=[x for x in profiles if x['customer_id'] in scope]
        data['previewCanRequest']=can_request
        user=dict(role='sales',manage=0,id=-1)
    elif preview:
        if not organizations.admin(user):raise PermissionError('顧客向け表示の確認は管理者が行ってください。')
        if preview_count>1:raise ValueError('確認する利用者かページ、または会社を1つ選んでください。')
        if preview_customer_id is not None:
            cid=int(preview_customer_id)
            permitted_ids={p['customer_id'] for p in data['profiles']}
            customer=next((x for x in data['customers'] if x['id']==cid),None)
            if customer is None or cid not in permitted_ids:raise ValueError('この会社は確認できません。')
            scope={cid};visible={n['id'] for n in org['nodes'] if n['customer_id']==cid};can_request=False
            data['previewCustomerId']=cid;data['previewCustomerName']=customer.get('name') or '会社'
        elif preview_page_id is not None:
            page=organizations.request_page(org,preview_page_id);scope=organizations.customer_ids(org,page['node_ids']);can_request=page['can_request'];visible=organizations.descendant_ids(org,page['node_ids'])
            data['previewPageId']=page['id'];data['previewPageName']=page['name']
        else:
            scope,can_request=organizations.account_scope(c,org,preview_account_id);visible=organizations.account_node_ids(c,org,preview_account_id);data['previewAccountId']=preview_account_id
        data['profiles']=[x for x in data['profiles'] if x['customer_id'] in scope]
        data['previewCanRequest']=can_request
    allowed={x['customer_id'] for x in data['profiles']}
    data['customers']=[x for x in data['customers'] if x['id'] in allowed]
    data['handles']=[x for x in data['handles'] if x['customer_id'] in allowed]
    pids={x['product_id'] for x in data['handles']}
    data['products']=[x for x in data['products'] if x['id'] in pids]
    data['staff']=[dict(r) for r in c.execute("SELECT id,name FROM users WHERE active=1 AND (role IN ('owner','sales') OR manage=1) ORDER BY name")]
    data['requestTypes']=REQUEST_TYPES
    data['userId']=user['id'] if user else None
    data['isAdmin']=organizations.admin(user)
    user_columns={r[1] for r in c.execute('PRAGMA table_info(users)')}
    login_column='login' if 'login' in user_columns else "'' AS login"
    data['organizationStaff']=[dict(r) for r in c.execute('SELECT id,name,'+login_column+" FROM users WHERE active=1"+(" AND password<>''" if 'password' in user_columns else '')+' ORDER BY name')] if data['isAdmin'] and not preview else data['staff']
    data['organizationStaff']=[u for u in data['organizationStaff'] if not auth.is_name_only(u.get('login'))]
    data['organizations']=organizations.view(c,allowed,user) if not preview else organizations.view(c,allowed,dict(role='sales',manage=0,id=-1))
    if preview:
        keep=set(visible)
        for _ in range(len(org['nodes'])+1):
            keep|={n['parent_id'] for n in org['nodes'] if n['id'] in keep and n['parent_id']}
        data['organizations']['nodes']=[n for n in data['organizations']['nodes'] if n['id'] in keep]
        data['allowedNodeIds']=sorted(visible)
    elif user and not organizations.admin(user):
        visible={n['id'] for n in org['nodes'] if n['customer_id'] in allowed and (permitted(read_config(c,n['customer_id']),user) or organizations.staff_can_manage(org,user['id'],n['customer_id'],n['id']))}
        keep=set(visible)
        for _ in range(len(org['nodes'])+1):keep|={n['parent_id'] for n in org['nodes'] if n['id'] in keep and n['parent_id']}
        data['organizations']['nodes']=[n for n in data['organizations']['nodes'] if n['id'] in keep]
        data['allowedNodeIds']=sorted(visible)
    else:data['allowedNodeIds']=[n['id'] for n in data['organizations']['nodes']]
    data['manageCommonCustomerIds']=[p['customer_id'] for p in data['profiles'] if permitted(p,user) or (user and organizations.staff_can_manage(org,user['id'],p['customer_id']))]

    data['scopeProfiles']=[inheritance.profile(c,p,org,n) for p in data['profiles'] for n in data['organizations']['nodes'] if n['customer_id']==p['customer_id'] and n['kind']!='company' and n['id'] in data['allowedNodeIds']]
    data['personnelTargets']=[dict(node_id=n['id'],customer_id=n['customer_id'],kind=n['kind'],name=n['name']) for n in data['organizations']['nodes'] if organizations.personnel_enabled(data['organizations'],n)]
    data['departmentLibraries']=[department_registry.library(c,p) for p in data['profiles']] if not preview else []
    data['departmentAssignments']=[dict(department_registry.selection(c,next(p for p in data['profiles'] if p['customer_id']==n['customer_id']),org,n),customer_id=n['customer_id']) for n in data['organizations']['nodes'] if n['id'] in data['allowedNodeIds'] and organizations.personnel_enabled(org,n)] if not preview else []
    products={p['id']:p for p in data['products']};handles={};bases={x['customer_id']:x for x in data['profiles']};nodes={n['id']:n for n in org['nodes']}
    for h in data['handles']:handles.setdefault(h['customer_id'],{})[h['id']]=h['product_id']
    libraries={cid for cid in bases if has_library(c,cid)}
    for p in data['profiles']+data['scopeProfiles']:
        if p['customer_id'] in libraries:p['live']=live_config(c,bases[p['customer_id']],org,nodes.get(p.get('node_id')),handles.get(p['customer_id'],{}),products)
    data['productDisplay']=product_display.read_map(c,[p['id'] for p in data['products']])
    data['productOrder']=product_display.read_order(c,[x['id'] for x in data['customers']])
    data['customerProductDisplay']=customer_product_display.read_nested(c,[x['id'] for x in data['customers']])
    data['assignedCustomerIds']=sorted({x['customer_id'] for x in profiles if user and user['id'] in (x['draft'].get('primary_user_id'),x['draft'].get('backup_user_id'))}|assigned)
    _fill_shared_display_names(c, data)
    return data


def _profile_display_configs(profile):
    configs=[]
    if isinstance(profile.get('draft'), dict):
        configs.append(profile['draft'])
    publication=profile.get('publication')
    if isinstance(publication, dict) and isinstance(publication.get('config'), dict):
        configs.append(publication['config'])
    live=profile.get('live')
    if isinstance(live, dict) and isinstance(live.get('config'), dict):
        configs.append(live['config'])
    parent=profile.get('parent_config')
    if isinstance(parent, dict):
        configs.append(parent)
    return configs


def _fill_shared_display_names(c, data):
    """顧客別共通表示名がある制服は、契約の display_name があってもレスポンス上で上書きする。DBは書き換えない。"""
    customer_product_display.schema(c)
    cache={}
    def names_of(cid):
        if cid not in cache:
            cache[cid]=customer_product_display.read_map(c, cid)
        return cache[cid]
    for profile in data.get('profiles') or []:
        names=names_of(profile.get('customer_id'))
        for cfg in _profile_display_configs(profile):
            customer_product_display.apply_shared_uniform_names(cfg, names)
    for profile in data.get('scopeProfiles') or []:
        names=names_of(profile.get('customer_id'))
        for cfg in _profile_display_configs(profile):
            customer_product_display.apply_shared_uniform_names(cfg, names)
    for library in data.get('departmentLibraries') or []:
        names=names_of(library.get('customer_id'))
        if isinstance(library.get('draft'), dict):
            customer_product_display.apply_shared_uniform_names(library['draft'], names)
        publication=library.get('publication')
        if isinstance(publication, dict) and isinstance(publication.get('config'), dict):
            customer_product_display.apply_shared_uniform_names(publication['config'], names)


def _uniform_store_index(cfg):
    by_id, by_hid = {}, {}
    if not isinstance(cfg, dict):
        return by_id, by_hid
    def remember(dep_id, contract):
        if not isinstance(contract, dict):
            return
        for uniform in contract.get('uniforms') or []:
            if not isinstance(uniform, dict):
                continue
            by_id[(dep_id, contract.get('id'), uniform.get('id'))] = uniform
            hid = uniform.get('customer_product_id')
            if hid not in (None, '', 0):
                by_hid.setdefault((dep_id, contract.get('id'), hid), uniform)
    for contract in cfg.get('company_contracts') or []:
        remember('', contract)
    for dep in cfg.get('departments') or []:
        if not isinstance(dep, dict):
            continue
        for contract in dep.get('contracts') or []:
            remember(dep.get('id'), contract)
    return by_id, by_hid


def _restore_shared_display_writeback(c, cid, cfg, stored_cfg):
    """受信した display_name が顧客別共通表示名と同じなら、保存済みの契約表示名を残す。"""
    if not isinstance(cfg, dict):
        return cfg
    names = customer_product_display.read_map(c, cid)
    if not names:
        return cfg
    by_id, by_hid = _uniform_store_index(stored_cfg)
    def restore_contract(dep_id, contract):
        if not isinstance(contract, dict):
            return
        for uniform in contract.get('uniforms') or []:
            if not isinstance(uniform, dict):
                continue
            hid = uniform.get('customer_product_id')
            shared = customer_product_display._shared_name_of(names, hid)
            incoming = str(uniform.get('display_name') or '').strip()
            if not shared or incoming != shared:
                continue
            stored = by_id.get((dep_id, contract.get('id'), uniform.get('id')))
            if stored is None:
                stored = by_id.get(('', contract.get('id'), uniform.get('id')))
            if stored is None and hid not in (None, '', 0):
                stored = by_hid.get((dep_id, contract.get('id'), hid)) or by_hid.get(('', contract.get('id'), hid))
            uniform['display_name'] = (stored.get('display_name') or '') if stored is not None else ''
    for contract in cfg.get('company_contracts') or []:
        restore_contract('', contract)
    for dep in cfg.get('departments') or []:
        if not isinstance(dep, dict):
            continue
        for contract in dep.get('contracts') or []:
            restore_contract(dep.get('id'), contract)
    return cfg

def has_library(c,cid):
    return c.execute('SELECT 1 FROM web_request_department_library WHERE customer_id=?',(cid,)).fetchone() is not None

def publish_link_targets(cfg):
    """公開時に在庫紐づけとサイズを見る制服。在庫未紐づけのCL品目は対象外。"""
    rows=[]
    for dep in (cfg or {}).get('departments') or []:
        for contract in dep.get('contracts') or []:
            if not contract.get('active'):continue
            service=contract.get('service_type')
            for uniform in contract.get('uniforms') or []:
                if not uniform.get('active'):continue
                if service in ('CL','クリーニングのみ') and uniform.get('customer_product_id') is None:continue
                rows.append(uniform)
    return rows

def offerable(cfg,handles,products,today=None):
    """Keep only what the order screen may offer: active, in-date contracts and linked uniforms with sizes."""
    today=today or datetime.now().strftime('%Y-%m-%d');out=copy.deepcopy(cfg)
    for dep in out.get('departments',[]):
        contracts=[]
        for k in dep.get('contracts',[]):
            if not k.get('active') or (k.get('start_date') and k['start_date']>today) or (k.get('end_date') and k['end_date']<today):continue
            k['uniforms']=[u for u in k.get('uniforms',[]) if u.get('active') and u.get('customer_product_id') in handles and products.get(handles[u['customer_product_id']],{}).get('sizes')]
            contracts.append(k)
        dep['contracts']=contracts
    return out

def live_config(c,base,org,node,handles,products):
    """Latest saved department library, filtered by the node's explicit assignments; no publish step."""
    cid=base['customer_id'];nodes=[n for n in org['nodes'] if n['customer_id']==cid]
    lib=department_registry.library(c,base)['draft']
    if node is None:node=next((n for n in nodes if n['kind']=='company'),None)
    cfg,_=inheritance.resolve(c,base,org,node['id']) if node and node['kind']!='company' else (copy.deepcopy(base['draft']),None)
    _,public_status=inheritance.resolve(c,base,org,node['id'],True) if node and node['kind']!='company' else (None,base['status'])
    if not node:departments=lib['departments']
    elif organizations.personnel_enabled(org,node):
        chosen=set(department_registry.selection(c,base,org,node)['department_ids']);departments=[d for d in lib['departments'] if d['id'] in chosen]
    else:departments=[]
    cfg['departments']=inheritance.annotate(dict(departments=departments),'部署登録')['departments']
    status='paused' if base['status']=='paused' or public_status=='paused' else 'published'
    return dict(config=offerable(cfg,handles,products),status=status)

def text(value,label,limit=100,required=False):
    if not isinstance(value,str): raise ValueError(label+'を確認してください。')
    value=value.strip()
    if len(value)>limit or (required and not value): raise ValueError(label+'を確認してください。')
    return value

def number(value,label,low=1,high=99):
    if type(value) is not int or not low<=value<=high: raise ValueError(label+'を確認してください。')
    return value

def normalize_photo(value):
    if not value:return ''
    if not isinstance(value,str) or len(value)>2400000:raise ValueError('写真の容量が大きすぎます。')
    try:
        from PIL import Image, ImageOps
        head,encoded=value.split(',',1)
        if head not in ('data:image/jpeg;base64','data:image/png;base64','data:image/webp;base64'):raise ValueError()
        with Image.open(io.BytesIO(base64.b64decode(encoded,validate=True))) as img:
            if img.width*img.height>16000000 or getattr(img,'n_frames',1)!=1:raise ValueError()
            img=ImageOps.exif_transpose(img);img.thumbnail((1000,1000))
            canvas=Image.new('RGB',img.size,'white')
            if 'A' in img.getbands():canvas.paste(img,mask=img.getchannel('A'))
            else:canvas.paste(img.convert('RGB'))
            out=io.BytesIO();canvas.save(out,format='JPEG',quality=82)
        return 'data:image/jpeg;base64,'+base64.b64encode(out.getvalue()).decode('ascii')
    except Exception as e:raise ValueError('写真はJPEG・PNG・WebPの静止画像を選んでください。') from e

def validate_config(cfg,data,cid):
    if not isinstance(cfg,dict):raise ValueError('設定を確認してください。')
    cfg=copy.deepcopy(cfg)
    company_contracts.promote_legacy_department_contracts(cfg)
    out=default_config()
    staff_ids={x['id'] for x in data['staff']}
    for k in ('primary_user_id','backup_user_id'):
        v=cfg.get(k)
        if v is not None and (type(v) is not int or v not in staff_ids):raise ValueError('担当者を確認してください。')
        out[k]=v
    if out['primary_user_id'] and out['primary_user_id']==out['backup_user_id']:raise ValueError('主担当と副担当は別の人を選んでください。')
    for k in ('delivery_to','receive_place','customer_note'):out[k]=text(cfg.get(k,''),'納品先・案内文',1000)
    types=cfg.get('request_types')
    if not isinstance(types,list) or not types or any(x not in REQUEST_TYPES for x in types):raise ValueError('受付する依頼を選んでください。')
    out['request_types']=list(dict.fromkeys(types))
    handles={x['id']:x for x in data['handles'] if x['customer_id']==cid}
    products={x['id']:x for x in data['products']}
    ids=set()
    def ident(x):
        v=text(x.get('id',''),'識別情報',80,True)
        if v in ids:raise ValueError('識別情報が重複しています。')
        ids.add(v);return v
    def validate_contract(k):
        if not isinstance(k,dict):raise ValueError('契約の内容を確認してください。')
        contract=dict(id=ident(k),name=text(k.get('name',''),'契約名',100,True),kind=text(k.get('kind',''),'契約形態',100,True),default_qty=None if k.get('service_type') in ('CL','クリーニングのみ') else number(k.get('default_qty'),'標準枚数',1,999),active=bool(k.get('active')),uniforms=[])
        from datetime import date
        service=k.get('service_type','レンタル');ownership=k.get('default_ownership','顧客所有' if service=='クリーニングのみ' else '自社所有')
        if service not in ('レンタル','リース','CL','クリーニングのみ') or ownership not in ('自社所有','顧客所有','着用者所有','その他','未確認'):raise ValueError('取引区分・所有区分を確認してください。')
        if service in ('レンタル','リース','CL'):ownership='顧客所有' if service=='CL' else '自社所有'
        start=text(k.get('start_date',''),'契約開始日',10);end=text(k.get('end_date',''),'契約終了日',10)
        for value in (start,end):
            if value:
                try:
                    if date.fromisoformat(value).isoformat()!=value:raise ValueError()
                except ValueError:raise ValueError('契約期間を正しい日付で入力してください。')
        if start and end and end<start:raise ValueError('契約終了日は開始日以降にしてください。')
        contract.update(service_type=service,default_ownership=ownership,start_date=start,end_date=end,notes=text(k.get('notes',''),'契約備考',2000),barcode_color=text(k.get('barcode_color',''),'バーコードの色',40),name_color=text(k.get('name_color',''),'ネームの色',40))
        uniforms=k.get('uniforms',[])
        if not isinstance(uniforms,list) or len(uniforms)>200:raise ValueError('制服数を確認してください。')
        seen=set();unlinked_names=set()
        for u in uniforms:
            if not isinstance(u,dict):raise ValueError('制服の内容を確認してください。')
            hid=u.get('customer_product_id')
            if hid is not None:number(hid,'在庫の制服',1,2147483647)
            h=handles.get(hid);p=products.get(h['product_id']) if h else None
            # CLは在庫商品に紐づかない品目（品目名＋料金）を持てる。レンタル・リースは在庫が必須。
            cl_unlinked=hid is None and service in ('CL','クリーニングのみ')
            if cl_unlinked:
                display=text(u.get('display_name',''),'品目名',120,True)
                name_key=display.casefold()
                if name_key in unlinked_names:raise ValueError('同じ品目名が重複しています。')
                unlinked_names.add(name_key)
                product_id=None;qty=None
            else:
                # Legacy unresolved links can remain drafts, but cannot be published.
                legacy=hid is None and str(u.get('id','')).startswith('legacy-')
                if not legacy and (not h or not p):raise ValueError('この顧客の在庫に登録された制服を選んでください。')
                if hid in seen and hid is not None:raise ValueError('同じ契約に同じ制服が重複しています。')
                display=text(u.get('display_name',''),'表示名',120)
                product_id=h['product_id'] if h else u.get('product_id')
                qty=None if service in ('CL','クリーニングのみ') else number(u.get('default_qty'),'契約枚数',1,999)
            seen.add(hid)
            hem=bool(u.get('hem_processing'));days=number(u.get('processing_days',0),'加工日数',0,365);days=days if hem else 0
            if hem and days<1:raise ValueError('裾上げ（他）の加工日数を1日以上で入力してください。')
            uniform_row=dict(id=ident(u),customer_product_id=hid,product_id=product_id,display_name=display,description=text(u.get('description',''),'説明',1000),default_qty=qty,sort_order=number(u.get('sort_order',0),'表示順',0,9999),photo=normalize_photo(u.get('photo','')),active=bool(u.get('active')),hem_processing=hem,processing_days=days)
            import web_request_cleaning_fees as cleaning_fees
            cleaning_fees.apply_uniform_fee(uniform_row,u,service)
            contract['uniforms'].append(uniform_row)
        return contract
    company_mode=isinstance(cfg.get('company_contracts'),list)
    company_ids=set()
    if company_mode:
        company_rows=cfg.get('company_contracts')
        if len(company_rows)>100:raise ValueError('契約数を確認してください。')
        out['company_contracts']=[]
        for k in company_rows:
            contract=validate_contract(k)
            out['company_contracts'].append(contract)
            company_ids.add(contract['id'])
    deps=cfg.get('departments',[])
    if not isinstance(deps,list) or len(deps)>100:raise ValueError('部署数を確認してください。')
    department_names=set()
    for d in deps:
        if not isinstance(d,dict):raise ValueError('部署の内容を確認してください。')
        dep=dict(id=ident(d),name=text(d.get('name',''),'部署名',80,True),contracts=[])
        if d.get('no_department') is True:dep['no_department']=True
        name_key=' '.join(unicodedata.normalize('NFKC',dep['name']).lower().split())
        if name_key in department_names:raise ValueError('同じ名前の部署が重複しています。部署名を確認してください。')
        department_names.add(name_key)
        if company_mode:
            raw_ids=d.get('contract_ids')
            if raw_ids is None:
                raw_ids=[k.get('id') for k in (d.get('contracts') or []) if isinstance(k,dict)]
            if not isinstance(raw_ids,list):raise ValueError('契約数を確認してください。')
            kept_ids=[]
            seen_ids=set()
            for kid in raw_ids:
                if not isinstance(kid,str):
                    continue
                kid=kid.strip()
                if not kid or kid not in company_ids or kid in seen_ids:continue
                seen_ids.add(kid);kept_ids.append(kid)
            dep['contract_ids']=kept_ids
            dep['contracts']=[]
        else:
            contracts=d.get('contracts',[])
            if not isinstance(contracts,list) or len(contracts)>100:raise ValueError('契約数を確認してください。')
            for k in contracts:
                dep['contracts'].append(validate_contract(k))
        out['departments'].append(dep)
    return out

def save(c,path,d,user=None):
    if d.get('action')=='organization_site_import_preview':
        import department_excel
        if not user or not organizations.admin(user):raise PermissionError('拠点の一括取り込みは主管理者・管理者が行ってください。')
        cid=number(d.get('customer_id'),'顧客',1,2147483647)
        customer=next((x for x in state(c,path,user)['customers'] if x['id']==cid),None)
        if not customer:raise ValueError('登録先の会社を選択してください。')
        o=organizations.read(c);root=next((n for n in o['nodes'] if n['kind']=='company' and n['customer_id']==cid),None)
        sites=[n for n in o['nodes'] if n['kind']=='site' and n['customer_id']==cid] if root else []
        import web_request_site_import_terms as site_terms
        terms=site_terms.parse(d['extra_terms']) if 'extra_terms' in d else site_terms.get(c,cid)
        result=department_excel.preview_sites(d.get('file'),root['name'] if root else customer['name'],sites,terms)
        if 'extra_terms' in d:site_terms.put(c,cid,terms,user)  # 内容を確認できたときだけ覚える
        result['extra_terms']=terms
        return result
    if d.get('action')=='organization_site_import_terms':
        import web_request_site_import_terms as site_terms
        if not user or not organizations.admin(user):raise PermissionError('拠点の一括取り込みは主管理者・管理者が行ってください。')
        cid=number(d.get('customer_id'),'顧客',1,2147483647)
        return dict(extra_terms=site_terms.get(c,cid))
    if d.get('action') in ('load_site_details','save_site_details','bulk_site_profile','bulk_site_trade_slip'):
        import web_request_site_details as site_details
        # bulk_site_trade_slip は互換のため bulk_site_profile へ寄せる
        if d.get('action')=='bulk_site_trade_slip':
            d=dict(d);d['action']='bulk_site_profile'
        return site_details.handle(c,path,d,user)
    if d.get('action') in ('cleaning_fees_desk','cleaning_fees_customer','cleaning_fees_history','cleaning_fees_import_preview'):
        import web_request_cleaning_fees as cleaning_fees
        return cleaning_fees.handle(c,path,d,user)
    if d.get('action') in ('department_assignment_import_preview','department_assignment_import'):
        import department_excel_assignment as importer
        cid=number(d.get('customer_id'),'顧客',1,2147483647);data=state(c,path,user)
        if cid not in data['manageCommonCustomerIds']:raise PermissionError('この会社への取り込み権限がありません。')
        base=read_config(c,cid)
        if d.get('assign_only'):
            # 顧客Excelから、登録済みの部署だけを各店に割り当てる（部署は作らない）。
            if d['action']=='department_assignment_import_preview':
                org=organizations.read(c)
                nodes=[n for n in org['nodes'] if n['customer_id']==cid and n['id'] in data['allowedNodeIds'] and organizations.personnel_enabled(org,n)]
                root=next((n for n in org['nodes'] if n['kind']=='company' and n['customer_id']==cid),None)
                company=root['name'] if root else next((x['name'] for x in data['customers'] if x['id']==cid),'')
                ids={n['id'] for n in nodes}
                import web_request_site_import_terms as site_terms
                return importer.preview_assign(d,department_registry.library(c,base),org,nodes,[a for a in data['departmentAssignments'] if a['node_id'] in ids],company,site_terms.get(c,cid),importer.read_aliases(c,cid))
            result=importer.apply_assign(c,d,data,base)
            return dict(state(c,path,user),departmentImportResult=result)
        if d.get('departments_only'):
            # 顧客Excelから部署だけを取り込む（割り当ては画面で手動）。
            if d['action']=='department_assignment_import_preview':
                return importer.preview_library(d,department_registry.library(c,base))
            result=importer.apply_library(c,d,data,base,validate_config,text)
            return dict(state(c,path,user),departmentImportResult=result)
        if d['action']=='department_assignment_import_preview':
            org=organizations.read(c)
            nodes=[n for n in org['nodes'] if n['customer_id']==cid and n['id'] in data['allowedNodeIds'] and organizations.personnel_enabled(org,n)]
            return importer.preview(dict(d,_assignments=data['departmentAssignments']),department_registry.library(c,base),org,nodes)
        result=importer.apply(c,d,data,base,user,validate_config,text)
        return dict(state(c,path,user),departmentImportResult=result)
    if d.get('action') in ('collection_days_import_preview','collection_days_import'):
        import web_request_collection_import as collection_import
        if not user or not organizations.admin(user):raise PermissionError('集配曜日の取り込みは主管理者・管理者が行ってください。')
        result=collection_import.handle(c,d,state(c,path,user),user)
        return dict(state(c,path,user),collectionImport=result) if d['action']=='collection_days_import' else dict(collectionImport=result)
    if d.get('action')=='organization':
        data=state(c,path,user)
        organizations.save(c,d.get('organization'),d.get('version'),{x['id'] for x in data['customers']},{x['id'] for x in data.get('organizationStaff',data['staff'])},user,backup=d.get('backup') is True)
        return state(c,path,user)
    if d.get('action') in ('department_import_preview','department_import'):
        import department_excel
        import uuid
        cid=number(d.get('customer_id'),'顧客',1,2147483647);data=state(c,path,user)
        if cid not in {x['id'] for x in data['customers']} or cid not in data['manageCommonCustomerIds']:raise PermissionError('この会社の部署を取り込む権限がありません。')
        current=department_registry.library(c,read_config(c,cid))
        if d['action']=='department_import_preview':
            return dict(department_excel.preview(d.get('file'),current['draft']['departments'],d.get('source','customer')),customer_id=cid,version=current['version'])
        if type(d.get('version')) is not int or d['version']!=current['version']:raise ValueError('部署一覧が更新されています。Excelを選び直してください。')
        names=d.get('names')
        if not isinstance(names,list) or not names or len(names)>500:raise ValueError('取り込む部署を1件以上選んでください。')
        cfg=current['draft'];known={department_excel.normalized(x['name']).casefold() for x in cfg['departments']};added=skipped=0
        for value in names:
            name=text(value,'部署名',80,True);name=department_excel.normalized(name);key=name.casefold()
            if key in known:skipped+=1;continue
            row=dict(id=str(uuid.uuid4()),name=name,contracts=[])
            if isinstance(cfg.get('company_contracts'),list):row['contract_ids']=[]
            cfg['departments'].append(row);known.add(key);added+=1
        if not added:return dict(data,departmentImportResult=dict(added=0,skipped=skipped))
        result=save(c,path,dict(action='department_library',customer_id=cid,version=current['version'],config=cfg),user)
        result['departmentImportResult']=dict(added=added,skipped=skipped)
        return result
    if d.get('action') in ('department_library','assign_department'):
        cid=number(d.get('customer_id'),'顧客',1,2147483647);data=state(c,path,user)
        if cid not in {x['id'] for x in data['customers']}:raise PermissionError('この会社の設定を変更できません。')
        base=read_config(c,cid);org=organizations.read(c)
        if d['action']=='department_library':
            if not permitted(base,user) and cid not in data['manageCommonCustomerIds']:raise PermissionError('会社の部署を編集する権限がありません。')
            import web_request_cleaning_fees as cleaning_fees
            cfg=validate_config(d.get('config'),data,cid)
            _restore_shared_display_writeback(c,cid,cfg,department_registry.library(c,base)['draft'])
            c.execute('BEGIN IMMEDIATE')
            try:
                current=department_registry.library(c,base)
                if type(d.get('version')) is not int or current['version']!=d['version']:raise ValueError('部署一覧が更新されています。再読込してください。')
                if not organizations.admin(user):
                    cfg=cleaning_fees.restore_fees(cfg,current['draft'])
                else:
                    changes=cleaning_fees.fee_diffs(current['draft'],cfg)
                    if changes:
                        if not d.get('confirmed'):
                            raise ValueError('内容を確認してから実行してください。')
                        cleaning_fees.write_history(c,user,cid,changes,data)
                c.execute('INSERT INTO web_request_department_library VALUES(?,?,?) ON CONFLICT(customer_id) DO UPDATE SET version=excluded.version,config=excluded.config',(cid,current['version']+1,json.dumps(cfg,ensure_ascii=False)))
                c.commit()
            except Exception:c.rollback();raise
        else:
            operation=d.get('operation');targets=d.get('targets');dep_ids=d.get('department_ids',[d.get('department_id')])
            if operation not in ('add','remove') or not isinstance(targets,list) or not targets or len(targets)>2000:raise ValueError('対象と操作を確認してください。')
            lib=department_registry.library(c,base)
            if not isinstance(dep_ids,list) or not dep_ids or any(not isinstance(x,str) for x in dep_ids) or len(set(dep_ids))!=len(dep_ids) or not set(dep_ids)<={x['id'] for x in lib['draft']['departments']}:raise ValueError('登録済みの部署を選んでください。')
            c.execute('BEGIN IMMEDIATE')
            try:
                if lib['version']!=d.get('library_version'):raise ValueError('部署一覧が更新されています。再読込してください。')
                seen=set()
                for target in targets:
                    nid=target.get('node_id');node=next((n for n in org['nodes'] if n['id']==nid and n['customer_id']==cid),None)
                    if nid in seen or not node or nid not in data['allowedNodeIds'] or not organizations.personnel_enabled(org,node):raise PermissionError('この登録先には割り当てできません。')
                    seen.add(nid);current=department_registry.selection(c,base,org,node)
                    if current['version']!=target.get('version'):raise ValueError('割り当てが更新されています。再読込してください。')
                    ids=current['department_ids'];ids=[x for x in ids if x not in dep_ids]
                    if operation=='add':ids.extend(dep_ids)
                    c.execute('INSERT INTO web_request_department_targets VALUES(?,?,?,?) ON CONFLICT(node_id) DO UPDATE SET version=excluded.version,department_ids=excluded.department_ids',(nid,cid,current['version']+1,json.dumps(ids)))
                c.commit()
            except Exception:c.rollback();raise
        return state(c,path,user)
    if d.get('action')=='company_personnel':
        if not organizations.admin(user):raise PermissionError('管理者が設定してください。')
        cid=number(d.get('customer_id'),'顧客',1,2147483647)
        if type(d.get('enabled')) is not bool:raise ValueError('会社の人員登録設定を確認してください。')
        data=state(c,path,user);payload=data['organizations'];root=next((n for n in payload['nodes'] if n['kind']=='company' and n['customer_id']==cid),None)
        if not root:raise ValueError('会社を組織構成で登録してください。')
        root['personnel_registration']=d['enabled']
        organizations.save(c,payload,d.get('version'),{x['id'] for x in data['customers']},{x['id'] for x in data['organizationStaff']},user)
        return state(c,path,user)
    if d.get('action')=='reception':return save_reception(c,path,d,user)
    if d.get('action')=='save_many':return save_many(c,path,d,user)
    if d.get('node_id'):return save_scope(c,path,d,user)
    cid=number(d.get('customer_id'),'顧客',1,2147483647)
    data=state(c,path,user)
    if cid not in {x['id'] for x in data['customers']}:raise PermissionError('この顧客の設定を変更する権限がありません。')
    c.execute('BEGIN IMMEDIATE')
    try:
        current=read_config(c,cid)
        if not permitted(current,user) and (not user or not organizations.staff_can_manage(organizations.read(c),user['id'],cid)):raise PermissionError('担当者の設定を確認してください。')
        if type(d.get('version')) is not int or d['version']!=current['version']:raise ValueError('別の画面で更新されています。一覧を更新してからやり直してください。')
        action=d.get('action')
        if action not in ('save','publish','pause'):raise ValueError('操作を確認してください。')
        cfg=validate_config(d.get('config'),data,cid)
        _restore_shared_display_writeback(c,cid,cfg,current['draft'])
        if not data['isAdmin']:
            if not cfg['primary_user_id'] and not cfg['backup_user_id']:cfg['primary_user_id']=user['id']
            if user['id'] not in (cfg['primary_user_id'],cfg['backup_user_id']) and cid not in organizations.staff_ids(organizations.read(c),user['id']):raise ValueError('自分を主担当か副担当に設定してください。')
        publication=current['publication'];status=current['status']
        if action=='publish':
            active=[u for dep in cfg['departments'] for k in dep['contracts'] if k['active'] for u in k['uniforms'] if u['active']]
            pmap={x['id']:x for x in data['products']}
            if not active:raise ValueError('表示する契約と制服を１つ以上登録してください。')
            if any(not u['customer_product_id'] or not pmap.get(u['product_id'],{}).get('sizes') for u in publish_link_targets(cfg)):raise ValueError('未紐づけの制服やサイズ未登録の制服を確認してください。')
            publication=dict(config=cfg,published_at=datetime.now().isoformat(timespec='seconds'),version=current['version']+1);status='published'
        elif action=='pause':status='paused'
        c.execute("INSERT INTO web_request_customer_settings(customer_id,version,draft,publication,status) VALUES(?,?,?,?,?) ON CONFLICT(customer_id) DO UPDATE SET version=excluded.version,draft=excluded.draft,publication=excluded.publication,status=excluded.status",(cid,current['version']+1,json.dumps(cfg,ensure_ascii=False),json.dumps(publication,ensure_ascii=False) if publication else None,status))
        c.commit()
    except Exception:
        c.rollback();raise
    return state(c,path,user)


def save_scope(c,path,d,user):
    cid=number(d.get('customer_id'),'顧客',1,2147483647)
    data=state(c,path,user);node_id=text(d.get('node_id'),'地区・拠点',80,True)
    if cid not in {x['id'] for x in data['customers']} or node_id not in data['allowedNodeIds']:raise PermissionError('この地区・拠点の設定を変更できません。')
    org=organizations.read(c);inheritance.chain(org,cid,node_id)
    c.execute('BEGIN IMMEDIATE')
    try:
        base=read_config(c,cid);old=inheritance.record(c,node_id)
        if type(d.get('version')) is not int or d['version']!=old['version']:raise ValueError('設定が更新されています。再読込してください。')
        parent,_=inheritance.resolve(c,base,org,node_id,skip_last=True)
        clean_parent=validate_config(parent,data,cid)
        incoming_parent=validate_config(d.get('parent_config'),data,cid)
        _restore_shared_display_writeback(c,cid,incoming_parent,parent)
        if incoming_parent!=clean_parent:raise ValueError('共通設定または地区設定が更新されています。再読込して確認してください。')
        mode=d.get('inheritance_mode')
        if mode not in ('inherit','custom'):raise ValueError('共通設定を使うか独自設定かを選んでください。')
        stored_scope,_=inheritance.resolve(c,base,org,node_id)
        config=validate_config(d.get('config'),data,cid)
        _restore_shared_display_writeback(c,cid,config,stored_scope)
        payload=dict(mode=mode,patch=inheritance.difference(clean_parent,config) if mode=='custom' else {})
        action=d.get('action');publication=old['publication'];status=old['status']
        if action not in ('save','publish','pause'):raise ValueError('操作を確認してください。')
        if action=='publish':
            if base['status']!='published':raise ValueError('先に会社全体の共通設定を「公開・更新」してください。')
            parent_public,parent_status=inheritance.resolve(c,base,org,node_id,True,True)
            effective=inheritance.apply(parent_public,payload['patch'],'独自設定') if mode=='custom' else parent_public
            checked=validate_config(effective,data,cid)
            active=[u for dep in checked['departments'] for k in dep['contracts'] if k['active'] for u in k['uniforms'] if u['active']]
            if parent_status!='published' or not active:raise ValueError('親の設定が公開中で、選択できる制服があることを確認してください。')
            products={p['id']:p for p in data['products']}
            if any(not u['customer_product_id'] or not products.get(u['product_id'],{}).get('sizes') for u in publish_link_targets(checked)):raise ValueError('制服の紐づけとサイズを確認してください。')
            publication=dict(payload,version=old['version']+1);status='published'
        elif action=='pause':status='paused'
        c.execute('INSERT INTO web_request_scope_settings(node_id,customer_id,version,draft,publication,status) VALUES(?,?,?,?,?,?) ON CONFLICT(node_id) DO UPDATE SET version=excluded.version,draft=excluded.draft,publication=excluded.publication,status=excluded.status',(node_id,cid,old['version']+1,json.dumps(payload,ensure_ascii=False),json.dumps(publication,ensure_ascii=False) if publication else None,status))
        c.commit()
    except Exception:c.rollback();raise
    return state(c,path,user)


def save_reception(c,path,d,user):
    """①組織構成の図から、会社全体・拠点（複数可）の受付中/受付停止を切り替える。

    部署登録（部署ライブラリ）のある会社だけが対象。内容（部署・契約・制服）は変えず、状態だけを変える。
    再開は停止前の状態に戻す（公開済みの内容があれば公開、なければ未反映＝停止ではない）。
    """
    cid=number(d.get('customer_id'),'顧客',1,2147483647)
    data=state(c,path,user)
    if cid not in {x['id'] for x in data['customers']}:raise PermissionError('この顧客の設定を変更する権限がありません。')
    if not has_library(c,cid):raise ValueError('この会社は部署登録がないため、受付の切り替えはWEB依頼の設定で行ってください。')
    paused=d.get('paused')
    if type(paused) is not bool:raise ValueError('受付中か停止かを確認してください。')
    ids=d.get('node_ids')
    if not isinstance(ids,list) or not ids or len(ids)>500 or any(not isinstance(x,str) for x in ids) or len(set(ids))!=len(ids):raise ValueError('切り替える拠点を選んでください。')
    org=organizations.read(c);byid={n['id']:n for n in org['nodes']};allowed=set(data['allowedNodeIds'])
    for nid in ids:
        n=byid.get(nid)
        if not n or n['customer_id']!=cid or nid not in allowed:raise PermissionError('この拠点の受付を切り替えられません。')
    c.execute('BEGIN IMMEDIATE')
    try:
        base=read_config(c,cid)
        for nid in ids:
            if byid[nid]['kind']=='company':
                if not permitted(base,user) and (not user or not organizations.staff_can_manage(org,user['id'],cid)):raise PermissionError('担当者の設定を確認してください。')
                status='paused' if paused else ('published' if base['publication'] else 'draft')
                c.execute("INSERT INTO web_request_customer_settings(customer_id,version,draft,publication,status) VALUES(?,?,?,?,?) ON CONFLICT(customer_id) DO UPDATE SET version=excluded.version,status=excluded.status",(cid,base['version']+1,json.dumps(base['draft'],ensure_ascii=False),json.dumps(base['publication'],ensure_ascii=False) if base['publication'] else None,status))
            else:
                old=inheritance.record(c,nid)
                status='paused' if paused else ('published' if old['publication'] else 'draft')
                c.execute('INSERT INTO web_request_scope_settings(node_id,customer_id,version,draft,publication,status) VALUES(?,?,?,?,?,?) ON CONFLICT(node_id) DO UPDATE SET version=excluded.version,status=excluded.status',(nid,cid,old['version']+1,json.dumps(old['draft'],ensure_ascii=False),json.dumps(old['publication'],ensure_ascii=False) if old['publication'] else None,status))
        c.commit()
    except Exception:c.rollback();raise
    return state(c,path,user)


def save_many(c,path,d,user):
    """Copy one node's effective departments/contracts/uniforms to many sites in one transaction.

    Each target keeps its own non-department settings. The result is stored as a patch against the
    target's own parent, so a target whose result equals its parent becomes 'inherit'.
    """
    cid=number(d.get('customer_id'),'顧客',1,2147483647)
    data=state(c,path,user)
    if cid not in {x['id'] for x in data['customers']}:raise PermissionError('この顧客の設定を変更する権限がありません。')
    targets=d.get('targets')
    if not isinstance(targets,list) or not targets or len(targets)>500:raise ValueError('設定する拠点を選んでください。')
    allowed=set(data['allowedNodeIds']);source_id=d.get('source_node_id') or None
    if source_id is not None and source_id not in allowed:raise PermissionError('呼び出す設定を確認できません。')
    org=organizations.read(c);byid={n['id']:n for n in org['nodes']}
    if source_id is not None:inheritance.chain(org,cid,source_id)
    c.execute('BEGIN IMMEDIATE')
    try:
        base=read_config(c,cid)
        source=inheritance.resolve(c,base,org,source_id)[0] if source_id else base['draft']
        departments=validate_config(source,data,cid)['departments']
        expected_cfg=validate_config(dict(default_config(),departments=d.get('expected_departments')),data,cid)
        _restore_shared_display_writeback(c,cid,expected_cfg,source)
        expected=expected_cfg['departments']
        if expected!=departments:raise ValueError('呼び出した設定が別の画面で更新されています。再読込してからやり直してください。')
        selected=d.get('department_ids')
        if selected is not None:
            if not isinstance(selected,list) or any(not isinstance(x,str) for x in selected) or len(selected)!=len(set(selected)) or not set(selected)<={x['id'] for x in departments}:raise ValueError('割り当てる部署を選び直してください。')
            departments=[x for x in departments if x['id'] in selected]
        seen=set();conflicts=[];rows=[]
        for t in targets:
            if not isinstance(t,dict):raise ValueError('設定する拠点を確認してください。')
            node_id=text(t.get('node_id'),'拠点',80,True);node=byid.get(node_id)
            if node_id in seen:raise ValueError('同じ拠点が重複しています。')
            seen.add(node_id)
            if node_id not in allowed or not node or node['customer_id']!=cid:raise PermissionError('この拠点の設定を変更できません。')
            if node['kind']!='site':raise ValueError('まとめて設定できるのは店舗・拠点だけです。')
            inheritance.chain(org,cid,node_id)
            old=inheritance.record(c,node_id)
            if type(t.get('version')) is not int or t['version']!=old['version']:conflicts.append(node['name']);continue
            current,_=inheritance.resolve(c,base,org,node_id)
            parent,_=inheritance.resolve(c,base,org,node_id,skip_last=True)
            clean_parent=validate_config(parent,data,cid)
            config=validate_config(dict(current,departments=departments),data,cid)
            patch=inheritance.difference(clean_parent,config)
            rows.append((node_id,old,dict(mode='custom' if patch else 'inherit',patch=patch)))
        if conflicts:raise ValueError('次の拠点は別の画面で更新されています。再読込してからやり直してください：'+'、'.join(conflicts))
        for node_id,old,payload in rows:
            c.execute('INSERT INTO web_request_scope_settings(node_id,customer_id,version,draft,publication,status) VALUES(?,?,?,?,?,?) ON CONFLICT(node_id) DO UPDATE SET version=excluded.version,draft=excluded.draft',(node_id,cid,old['version']+1,json.dumps(payload,ensure_ascii=False),json.dumps(old['publication'],ensure_ascii=False) if old['publication'] else None,old['status']))
        c.commit()
    except Exception:c.rollback();raise
    return state(c,path,user)
