"""左メニューは開閉ボタンの右にロゴとキャラクターを横一列・幅いっぱいで置く。"""
import http.server
import re
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def playwright_available():
    try:
        from playwright.sync_api import sync_playwright  # noqa: F401
        return True
    except ImportError:
        return False


class BrandTitleSourceTest(unittest.TestCase):
    def test_logo_sits_beside_sidebar_toggle(self):
        style = (ROOT / 'style.css').read_text(encoding='utf-8')
        picking = (ROOT / 'picking.css').read_text(encoding='utf-8')
        index = (ROOT / 'index.html').read_text(encoding='utf-8')
        picking_html = (ROOT / 'picking.html').read_text(encoding='utf-8')
        brand = re.search(r'\.brand\{([^}]+)\}', style).group(1)
        self.assertIn('flex-direction:column', brand)
        self.assertNotIn('#brandtitle{', style)
        row = re.search(r'\.brandrow\{([^}]+)\}', style).group(1)
        self.assertIn('display:grid', row)
        self.assertIn('grid-template-columns', row)
        logo = re.search(r'\.brand \.brandlogo\{([^}]+)\}', style).group(1)
        mascot = re.search(r'\.brand \.mascots\{([^}]+)\}', style).group(1)
        self.assertIn('height:auto', logo)
        self.assertIn('object-fit:contain', logo)
        self.assertIn('aspect-ratio:250/36', logo)
        self.assertNotIn('max-width:112px', logo)
        self.assertNotIn('max-height:28px', logo)
        self.assertIn('object-fit:contain', mascot)
        self.assertIn('aspect-ratio:162/146', mascot)
        self.assertNotIn('max-width:40px', mascot)
        self.assertNotIn('max-height:36px', mascot)
        pbrand = re.search(r'aside\.deskmenu \.brand\{([^}]+)\}', picking).group(1)
        self.assertIn('flex-direction:column', pbrand)
        prow = re.search(r'aside\.deskmenu \.brandrow\{([^}]+)\}', picking).group(1)
        self.assertIn('display:grid', prow)
        self.assertIn('grid-template-columns', prow)
        aside = index[index.index('<aside>'):index.index('</aside>')]
        self.assertNotIn('id="brandtitle"', aside)
        self.assertIn('id="sidebar-collapse"', aside)
        self.assertLess(aside.index('id="sidebar-collapse"'), aside.index('id="brandimages"'))
        self.assertLess(aside.index('id="brandimages"'), aside.index('業務を切り替える'))
        menu = picking_html[picking_html.index('aside class="deskmenu"'):picking_html.index('</aside>')]
        self.assertLess(menu.index('src="/logo.jpg"'), menu.index('指示書デスク'))
        js = (ROOT / 'workspace-switcher.js').read_text(encoding='utf-8')
        self.assertIn('function placeSidebarSwitch()', js)
        self.assertIn('title.before(link)', js)
        self.assertIn("(head||row).after(link)", js)
        self.assertIn('.brand:has(.workspace-back){gap:0}', style)
        self.assertIn('margin:12px 0 24px', style)
        self.assertIn('aside.deskmenu .brand:has(.workspace-back){gap:0}', picking)


@unittest.skipUnless(playwright_available(), 'playwright が必要です')
class BrandTitleBrowserTest(unittest.TestCase):
    def test_logo_and_mascots_fill_row_beside_toggle(self):
        from playwright.sync_api import sync_playwright

        class Handler(http.server.SimpleHTTPRequestHandler):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, directory=str(ROOT), **kwargs)

            def log_message(self, *args):
                pass

        html = (
            '<!doctype html><meta charset="utf-8">'
            '<link rel="stylesheet" href="/style.css">'
            '<aside><div class="brand"><div class="brandhead">'
            '<button type="button" class="sidebar-collapse" id="sidebar-collapse" aria-label="メニューを閉じる">'
            '<span class="sidebar-collapse-icon" aria-hidden="true"></span></button>'
            '<div class="brandrow"><img class="brandlogo" src="/logo.jpg" alt="">'
            '<img class="mascots" src="/mascots.png" alt=""></div></div></div>'
            '<a class="workspace-back" href="/" data-workspace-switch>業務を切り替える</a>'
            '<div id="desknav"><button type="button" class="nav">指示書一覧</button></div>'
            '</aside>'
            '<script src="/workspace-switcher.js"></script>'
        )
        fixture = ROOT / 'tests/_brandtitle_fixture.html'
        fixture.write_text(html, encoding='utf-8')
        httpd = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as p:
                page = p.chromium.launch(headless=True).new_page(viewport={'width': 1280, 'height': 800})
                page.goto(
                    f'http://127.0.0.1:{httpd.server_address[1]}/tests/_brandtitle_fixture.html',
                    wait_until='networkidle',
                )
                page.evaluate('document.fonts && document.fonts.ready')
                info = page.evaluate(
                    '''() => {
                      const aside = document.querySelector('aside').getBoundingClientRect();
                      const logo = document.querySelector('.brandlogo').getBoundingClientRect();
                      const mascots = document.querySelector('.mascots').getBoundingClientRect();
                      const toggle = document.querySelector('#sidebar-collapse').getBoundingClientRect();
                      const switcher = document.querySelector('.workspace-back').getBoundingClientRect();
                      const nav = document.querySelector('#desknav').getBoundingClientRect();
                      const row = document.querySelector('.brandrow').getBoundingClientRect();
                      const cs = getComputedStyle(document.querySelector('.brandlogo'));
                      const padX = parseFloat(cs.paddingLeft) + parseFloat(cs.paddingRight);
                      const padY = parseFloat(cs.paddingTop) + parseFloat(cs.paddingBottom);
                      const right = Math.max(logo.right, mascots.right);
                      return {
                        overflow: Math.max(0, right - aside.right),
                        logoW: logo.width, logoH: logo.height,
                        mascotW: mascots.width, mascotH: mascots.height,
                        rowW: row.width,
                        spanW: mascots.right - logo.left,
                        logoLeft: logo.left - row.left,
                        mascotRightGap: row.right - mascots.right,
                        sideBySide: logo.right <= mascots.left + 0.5,
                        sameRow: Math.abs(logo.top - mascots.top) < 2 && Math.abs(logo.bottom - mascots.bottom) < 2,
                        contentW: logo.width - padX,
                        contentH: logo.height - padY,
                        toggleLeftOfLogo: toggle.right <= logo.left + 0.5,
                        stacked: row.bottom <= switcher.top + 0.5 && switcher.bottom <= nav.top + 0.5,
                      };
                    }'''
                )
                self.assertLess(info['overflow'], 1)
                self.assertTrue(info['stacked'])
                self.assertTrue(info['sideBySide'])
                self.assertTrue(info['sameRow'])
                self.assertTrue(info['toggleLeftOfLogo'])
                self.assertLess(info['logoLeft'], 1)
                self.assertLess(info['mascotRightGap'], 1)
                self.assertGreaterEqual(info['spanW'], info['rowW'] - 1)
                self.assertLessEqual(info['spanW'], info['rowW'] + 1)
                self.assertAlmostEqual(info['logoH'], info['mascotH'], delta=2)
                self.assertGreater(info['logoH'], 18)
                self.assertAlmostEqual(info['logoW'] / info['logoH'], 250 / 36, delta=0.35)
                self.assertAlmostEqual(info['mascotW'] / info['mascotH'], 162 / 146, delta=0.35)
        finally:
            httpd.shutdown()
            thread.join(timeout=5)
            fixture.unlink(missing_ok=True)


if __name__ == '__main__':
    unittest.main()
