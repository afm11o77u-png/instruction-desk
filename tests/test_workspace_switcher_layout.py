"""業務切り替えパネルの並びと「登録・管理」枠。"""
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / 'tests' / 'test_workspace_switcher_layout.js'


def _ensure_jsdom() -> None:
    check = subprocess.run(
        ['node', '-e', "require('jsdom')"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    if check.returncode == 0:
        return
    install = subprocess.run(
        ['npm', 'install', '--no-save', 'jsdom@24'],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    if install.returncode != 0:
        raise RuntimeError(install.stdout + install.stderr)


class WorkspaceSwitcherLayoutSourceTest(unittest.TestCase):
    def test_numbered_order_and_registry_markup(self):
        src = (ROOT / 'workspace-switcher.js').read_text(encoding='utf-8')
        numbered = src[src.index('const numbered='):src.index('const separated=')]
        self.assertLess(numbered.index("['desk','指示書デスク'"), numbered.index("['info','顧客・商品情報'"))
        self.assertLess(numbered.index("['info','顧客・商品情報'"), numbered.index("['stock','在庫管理'"))
        self.assertLess(numbered.index("['stock','在庫管理'"), numbered.index("['rental','ユニフォーム管理'"))
        self.assertLess(numbered.index("['rental','ユニフォーム管理'"), numbered.index("['cleaning','クリーニング仕分け'"))
        self.assertNotIn("['factory','工場フラグ'", numbered)
        self.assertIn("['rental','ユニフォーム管理','顧客・契約の登録内容を使用','/rental','04']", src)
        self.assertIn("['cleaning','クリーニング仕分け','バーコードの入荷と出荷を記録し、同じ顧客の未確定分を突き合わせて確定','/cleaning-sort','05']", src)
        self.assertNotIn("['factory','工場フラグ','バーコードごとの工場の作業状態を確認し、止まっている場所を見る','/factory-flags','06']", src)
        self.assertIn("location.pathname==='/cleaning-sort'||location.pathname.startsWith('/cleaning-sort/')||location.pathname==='/factory-flags'", src)
        self.assertNotIn("location.pathname==='/cleaning-sort/returns'", src)
        self.assertNotIn("location.pathname==='/cleaning-sort/barcode-delete'", src)
        self.assertNotIn("location.pathname==='/cleaning-sort/deleted-data'", src)
        self.assertNotIn("location.pathname==='/cleaning-sort/delivery-slips'", src)
        self.assertNotIn("['returns','返却済にする'", src)
        self.assertNotIn("['barcode-delete','バーコード削除'", src)
        self.assertNotIn("['inbound','入出荷'", src)
        self.assertNotIn('/inbound-outbound', src)
        separated = src[src.index('const separated='):src.index('const managed=')]
        self.assertLess(separated.index("['estimates','見積管理'"), separated.index("['mark','マーク管理'"))
        managed = src[src.index('const managed='):src.index('const deskAdmin=')]
        self.assertLess(managed.index("['contracts','顧客・契約管理'"), managed.index("['web','WEB依頼'"))
        desk_admin = src[src.index('const deskAdmin='):src.index('let panel=')]
        self.assertLess(desk_admin.index("['manageusers','利用者管理'"), desk_admin.index("['customer-data','顧客・契約のデータ管理'"))
        self.assertLess(desk_admin.index("['customer-data','顧客・契約のデータ管理'"), desk_admin.index("['customerids','顧客ID管理'"))
        self.assertLess(desk_admin.index("['customerids','顧客ID管理'"), desk_admin.index("['repair','管理・修正'"))
        self.assertLess(desk_admin.index("['repair','管理・修正'"), desk_admin.index("['stockmemo','在庫メモ'"))
        self.assertLess(desk_admin.index("['stockmemo','在庫メモ'"), desk_admin.index("['memo','構想メモ'"))
        self.assertLess(desk_admin.index("['memo','構想メモ'"), desk_admin.index("['procedure','手順メモ'"))
        self.assertLess(desk_admin.index("['procedure','手順メモ'"), desk_admin.index("['olddata','旧データの取り出し方'"))
        self.assertIn('class="ws-registry"', src)
        self.assertIn('>登録・管理</p>', src)
        self.assertIn('>管理</p>', src)
        self.assertIn('adminVisible.length?', src)
        self.assertIn("index===0", src)
        self.assertIn("['ArrowDown','ArrowUp','Home','End']", src)
        self.assertIn("e.key==='Escape'", src)
        self.assertIn('aria-current="page"', src)
        allowed = src[src.index('function allowed'):src.index('function position')]
        self.assertIn("contracts:owner||u.role==='sales'||manage", allowed)
        self.assertIn("web:owner||u.role==='sales'||manage", allowed)

    def test_registry_styles_are_a_compact_frame(self):
        css = (ROOT / 'workspace-switcher.css').read_text(encoding='utf-8')
        frame = re.search(r'#workspace-switcher \.ws-registry\{([^}]+)\}', css)
        self.assertIsNotNone(frame)
        self.assertIn('border:1px solid', frame.group(1))
        self.assertIn('background:#f4f8f5', frame.group(1))
        title = re.search(r'#workspace-switcher \.ws-registry-title\{([^}]+)\}', css)
        self.assertIsNotNone(title)
        self.assertIn('font-size:10px', title.group(1))
        separate = re.search(r'#workspace-switcher \.ws-options>a\.ws-separate\{([^}]+)\}', css)
        self.assertIsNotNone(separate)
        self.assertIn('border-top:1px solid #d5e3d9', separate.group(1))

    def test_cache_query_on_pages_that_load_the_switcher(self):
        for name in (
            'index.html',
            'estimates.html',
            'rental_management/index.html',
            'request-web.html',
            'cleaning-sort.html',
            'cleaning-sort-outbound.html',
            'factory-flags.html',
            'cleaning-sort-returns.html',
            'cleaning-sort-barcode-delete.html',
            'cleaning-sort-deleted-data.html',
            'cleaning-sort-delivery-slips.html',
        ):
            html = (ROOT / name).read_text(encoding='utf-8')
            self.assertIn('workspace-switcher.css?v=20261228_factory_flags', html)
            self.assertIn('workspace-switcher.js?v=20261230_desk_admin', html)


class WorkspaceSwitcherLayoutDomTest(unittest.TestCase):
    def test_layout_roles_keyboard_and_current_page(self):
        _ensure_jsdom()
        result = subprocess.run(
            ['node', str(JS)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('ok', result.stdout)


if __name__ == '__main__':
    unittest.main()
