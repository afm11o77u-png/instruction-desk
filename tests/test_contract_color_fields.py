"""契約フォームにバーコード色・ネーム色の入力欄を出さず、更新時は既存値を残す。"""
import json
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _contract_form_html():
    html = (ROOT / 'request-web.html').read_text(encoding='utf-8')
    start = html.find('<form id="contract-form">')
    end = html.find('</form>', start)
    if start < 0 or end < 0:
        raise AssertionError('contract form missing')
    return html[start:end]


class ContractColorFieldsTest(unittest.TestCase):
    def test_contract_form_does_not_show_color_inputs(self):
        js = (ROOT / 'request-web.js').read_text(encoding='utf-8')
        css = (ROOT / 'request-web.css').read_text(encoding='utf-8')
        form = _contract_form_html()
        for needle in (
            'contract-barcode-color',
            'contract-name-color',
            'ensureContractColorFields',
            'contract-color-fields',
            'バーコードの色（初期値）',
            'ネームの色（初期値）',
        ):
            self.assertNotIn(needle, form)
            self.assertNotIn(needle, js)
            self.assertNotIn(needle, css)
        # 色の入力を読む経路が残っていないこと
        save = js[js.index('function saveContract(update)'):js.index('\n', js.index('function saveContract(update)'))]
        self.assertNotIn('contract-barcode-color', save)
        self.assertNotIn('contract-name-color', save)
        self.assertIn("barcode_color:update?(contract()?.barcode_color||''):''", save)
        self.assertIn("name_color:update?(contract()?.name_color||''):''", save)
        subprocess.run(['node', '--check', str(ROOT / 'request-web.js')], check=True)

    def test_save_contract_keeps_existing_colors_with_dummy_data(self):
        js = (ROOT / 'request-web.js').read_text(encoding='utf-8')
        start = js.index('function saveContract(update)')
        fn = js[start:js.index('\n', start)]
        script = fn + r'''
const notices=[];
let reportOk=true;
let currentDep=null;
function notify(s){notices.push(s)}
function capture(){}
function dep(){return currentDep}
function contract(){return currentDep&&currentDep.contracts.find(x=>x.id===nodes.contract.value)}
function savedContract(){return true}
function orderQuantity(k){return ['CL','クリーニングのみ'].includes(k&&k.service_type)}
function touch(){}
function renderContracts(){}
function changeContract(){}
let seq=0;
function uid(){seq+=1;return 'dummy-'+seq}
let sharedPage=false;
const pickedNew=new Set();
const data={handles:[]};
function cid(){return 1}
let deptPanel='edit';
const nodes={};
function el(value){return {value:value==null?'':String(value),checked:true,hidden:false,innerHTML:'',open:false,reportValidity(){return reportOk},reset(){},focus(){},closest(){return {hidden:false}}}}
for (const id of ['contract-form','contract-service','contract-start','contract-end','contract-notes','contract-name','contract-qty','contract-active','contract','new-contract-product-options','contract-product-bulk','contract-active-control','dept-form','contract-ownership']) nodes[id]=el('');
// 入力欄が残っていても、その値では上書きしない
nodes['contract-barcode-color']=el('入力欄の白');
nodes['contract-name-color']=el('入力欄の青');
const $=s=>nodes[s.slice(1)]||null;
function fill(service,name,notes){
  nodes['contract-service'].value=service;
  nodes['contract-name'].value=name;
  nodes['contract-notes'].value=notes;
  nodes['contract-start'].value='2024-04-01';
  nodes['contract-end'].value='2025-03-31';
  nodes['contract-qty'].value='4';
  nodes['contract-active'].checked=true;
}
const kept={id:'k-keep',name:'食品製造',service_type:'レンタル',barcode_color:'契約白',name_color:'契約青',notes:'旧備考',uniforms:[{id:'u1',default_qty:3}],active:true};
const bare={id:'k-bare',name:'色なし',service_type:'リース',notes:'',uniforms:[{id:'u2',default_qty:2}],active:true};
const spaced={id:'k-space',name:'空白色',service_type:'レンタル',barcode_color:' 白 ',name_color:' 青 ',notes:'',uniforms:[],active:true};
currentDep={id:'dep-dummy',name:'製造部',contracts:[kept,bare,spaced]};
fill('CL','食品製造・更新','備考を更新');
nodes.contract.value='k-keep';
saveContract(true);
fill('レンタル','色なし・更新','新規メモ');
nodes.contract.value='k-bare';
saveContract(true);
fill('リース','空白色・更新','');
nodes.contract.value='k-space';
saveContract(true);
const beforeWipe=JSON.stringify(currentDep.contracts.map(k=>({id:k.id,barcode_color:k.barcode_color,name_color:k.name_color})));
reportOk=false;
fill('レンタル','無効な更新','これは入らない');
nodes.contract.value='k-keep';
saveContract(true);
reportOk=true;
const missingDep=currentDep;
currentDep=null;
saveContract(true);
currentDep=missingDep;
nodes.contract.value='missing';
saveContract(true);
fill('レンタル','新規の契約','新規備考');
nodes.contract.value='k-keep';
saveContract(false);
const created=currentDep.contracts[currentDep.contracts.length-1];
const out={
  notices,
  kept:{name:kept.name,notes:kept.notes,service_type:kept.service_type,barcode_color:kept.barcode_color,name_color:kept.name_color,default_qty:kept.default_qty,uniform_qty:kept.uniforms[0].default_qty},
  bare:{name:bare.name,barcode_color:bare.barcode_color,name_color:bare.name_color,default_qty:bare.default_qty},
  spaced:{barcode_color:spaced.barcode_color,name_color:spaced.name_color},
  afterInvalid:beforeWipe,
  still:JSON.stringify(currentDep.contracts.filter(k=>k.id!==created.id).map(k=>({id:k.id,barcode_color:k.barcode_color,name_color:k.name_color}))),
  created:{name:created.name,barcode_color:created.barcode_color,name_color:created.name_color,notes:created.notes,service_type:created.service_type},
  selectedStill:{barcode_color:kept.barcode_color,name_color:kept.name_color}
};
process.stdout.write(JSON.stringify(out));
'''
        result = subprocess.run(['node', '-e', script], check=True, capture_output=True, text=True, encoding='utf-8')
        got = json.loads(result.stdout)
        self.assertEqual(got['notices'], ['先に部署を追加してください。'])
        self.assertEqual(got['kept'], {
            'name': '食品製造・更新',
            'notes': '備考を更新',
            'service_type': 'CL',
            'barcode_color': '契約白',
            'name_color': '契約青',
            'default_qty': None,
            'uniform_qty': None,
        })
        self.assertEqual(got['bare']['name'], '色なし・更新')
        self.assertEqual(got['bare']['barcode_color'], '')
        self.assertEqual(got['bare']['name_color'], '')
        self.assertEqual(got['bare']['default_qty'], 4)
        self.assertEqual(got['spaced'], {'barcode_color': ' 白 ', 'name_color': ' 青 '})
        self.assertEqual(got['afterInvalid'], got['still'])
        self.assertEqual(got['created'], {
            'name': '新規の契約',
            'barcode_color': '',
            'name_color': '',
            'notes': '新規備考',
            'service_type': 'レンタル',
        })
        self.assertEqual(got['selectedStill'], {'barcode_color': '契約白', 'name_color': '契約青'})


if __name__ == '__main__':
    unittest.main()
