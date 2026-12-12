"""stop.py / restart.py identify this folder's server.py before taskkill.

Windows process tools are mocked so the tests run on Linux. File bytes are
dummy data in a temporary directory.
"""
import io
import json
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from contextlib import ExitStack, redirect_stdout
from pathlib import Path, PureWindowsPath
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import restart  # noqa: E402
import stop  # noqa: E402
import win_listeners  # noqa: E402


class Completed:
    def __init__(self, stdout: bytes, returncode: int = 0):
        self.stdout = stdout
        self.stderr = b''
        self.returncode = returncode


class Body:
    def __init__(self, data: bytes):
        self.data = data

    def read(self):
        return self.data

    def close(self):
        return None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class Harness:
    def __init__(self, port, rows, *, commands=None, powershell_rc=0, powershell_raw=None,
                 taskkill_rc=0, file_bodies=None, api_up=False, netstat_after=None):
        self.port = port
        self.rows = rows
        self.commands = commands
        self.powershell_rc = powershell_rc
        self.powershell_raw = powershell_raw
        self.taskkill_rc = taskkill_rc
        self.file_bodies = file_bodies
        self.api_up = api_up
        self.netstat_after = netstat_after
        self.events = []
        self.netstat_n = 0
        self.sleeps = 0

    def _netstat_text(self, rows):
        lines = ['Active Connections', '']
        for local, state, pid in rows:
            lines.append(f'  TCP    {local}:{self.port}    0.0.0.0:0    {state}    {pid}')
        lines.append(f'  TCP    127.0.0.1:{self.port + 1}    0.0.0.0:0    LISTENING    99999')
        lines.append(f'  TCP    127.0.0.1:{self.port}    127.0.0.1:5555    ESTABLISHED    88888')
        return '\n'.join(lines)

    def run(self, args, capture_output=False, check=False, **kwargs):
        self.events.append(tuple(args))
        if args[0] == 'netstat':
            self.netstat_n += 1
            rows = self.rows if self.netstat_n == 1 or self.netstat_after is None else self.netstat_after
            result = Completed(self._netstat_text(rows).encode('cp932'), 0)
        elif args[0] == 'powershell':
            if self.powershell_raw is not None:
                result = Completed(self.powershell_raw, self.powershell_rc)
            elif self.powershell_rc:
                result = Completed(b'', self.powershell_rc)
            else:
                listed = []
                for pid, command in (self.commands or {}).items():
                    listed.append({'ProcessId': int(pid), 'CommandLine': command})
                payload = listed[0] if len(listed) == 1 else listed
                result = Completed(json.dumps(payload).encode('utf-8'), 0)
        elif args[0] == 'taskkill':
            result = Completed(b'', self.taskkill_rc)
        else:
            raise AssertionError(args)
        if check and result.returncode:
            raise subprocess.CalledProcessError(result.returncode, args, output=result.stdout)
        return result

    def urlopen(self, target, timeout=None, context=None):
        self.events.append(('GET', str(target)))
        target = str(target)
        if target.endswith('/api/me'):
            if self.api_up:
                return Body(b'{}')
            raise urllib.error.URLError('down')
        name = 'app.js' if target.endswith('/app.js') else 'index.html'
        return Body((self.file_bodies or {}).get(name, b''))

    def sleep(self, seconds):
        self.sleeps += 1

    def launch(self, args, cwd=None):
        self.events.append(('launch', tuple(args), cwd))
        return 0

    def taskkill_pids(self):
        pids = []
        for event in self.events:
            if event and event[0] == 'taskkill':
                pids.append(event[event.index('/PID') + 1])
        return pids

    def gets(self):
        return [event[1] for event in self.events if event and event[0] == 'GET']

    def powershell_script(self):
        for event in self.events:
            if event and event[0] == 'powershell':
                return event[-1]
        return ''


def run_main(module, root, harness):
    stdout = io.StringIO()
    with redirect_stdout(stdout), ExitStack() as stack:
        stack.enter_context(mock.patch('sys.platform', 'win32'))
        stack.enter_context(mock.patch.object(module, 'root', root))
        stack.enter_context(mock.patch('win_listeners.subprocess.run', side_effect=harness.run))
        stack.enter_context(mock.patch('win_listeners.urllib.request.urlopen', side_effect=harness.urlopen))
        stack.enter_context(mock.patch('win_listeners.time.sleep', side_effect=harness.sleep))
        if module is restart:
            stack.enter_context(mock.patch('restart.subprocess.call', side_effect=harness.launch))
        code = module.main()
    return code, stdout.getvalue()


def server_command(server: Path, *, windows=False, upper=False) -> str:
    text = str(server)
    if upper:
        text = text.swapcase()
    if windows:
        text = text.replace('/', '\\')
    return f'"C:\\Python\\python.exe" -X utf8 "{text}"'


class RestartStopTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / 'index.html').write_bytes(b'index-v1')
        (self.root / 'app.js').write_bytes(b'app-v1')
        (self.root / 'server.py').write_text('# dummy server\n', encoding='utf-8')
        self.server = self.root / 'server.py'
        self.port = stop.port

    def tearDown(self):
        self.tmp.cleanup()

    def test_listening_pids_dedup_ipv4_and_ipv6(self):
        port = 8765
        text = '\n'.join([
            'Active Connections',
            f'  TCP    127.0.0.1:{port}    0.0.0.0:0    LISTENING    111',
            f'  TCP    0.0.0.0:{port}    0.0.0.0:0    LISTENING    222',
            f'  TCP    [::]:{port}    [::]:0    LISTENING    222',
            f'  TCP    [::1]:{port}    [::]:0    LISTENING    111',
            f'  TCP    127.0.0.1:{port}    127.0.0.1:9    ESTABLISHED    333',
            f'  TCP    127.0.0.1:80    0.0.0.0:0    LISTENING    444',
            f'  TCP    192.168.0.5:{port}    0.0.0.0:0    LISTENING    555',
        ])
        self.assertEqual(win_listeners.listening_pids(text, port), ['111', '222'])

    def test_command_line_normalizes_case_separators_and_prefix(self):
        server = PureWindowsPath(r'C:\Work\Instruction-Desk\server.py')
        quoted = r'"C:\Python\python.exe" -X utf8 "c:/work/instruction-desk/server.py"'
        extended = r'"\\?\C:\Work\Instruction-Desk\server.py"'
        spaced = PureWindowsPath(r'C:\Program Files\Desk\server.py')
        spaced_cmd = r'"python.exe" "c:/program files/desk/server.py"'
        self.assertTrue(win_listeners.command_runs_server(quoted, server))
        self.assertTrue(win_listeners.command_runs_server(extended, server))
        self.assertTrue(win_listeners.command_runs_server(spaced_cmd, spaced))
        self.assertFalse(win_listeners.command_runs_server(
            r'python.exe c:/work/instruction-desk/server.py.bak', server))
        self.assertFalse(win_listeners.command_runs_server(
            r'python.exe c:/work/instruction-desk/server.pyw', server))
        self.assertFalse(win_listeners.command_runs_server(
            r'python.exe c:/work/instruction-desk-copy/server.py', server))
        self.assertFalse(win_listeners.command_runs_server(
            r'python.exe D:\other\server.py', server))

    def test_utf16_command_line_round_trip(self):
        server = PureWindowsPath(r'C:\指示書デスク\server.py')
        command = 'python.exe -X utf8 "C:\\指示書デスク\\server.py"'
        raw = json.dumps(
            {'ProcessId': 5, 'CommandLine': command}, ensure_ascii=False,
        ).encode('utf-16')
        found = win_listeners.parse_process_listing(win_listeners.decode_captured(raw))
        self.assertEqual(found['5'], command)
        self.assertTrue(win_listeners.command_runs_server(found['5'], server))

    def test_two_pids_stop_and_restart_even_if_files_changed(self):
        (self.root / 'index.html').write_bytes(b'updated-index')
        (self.root / 'app.js').write_bytes(b'updated-app')
        rows = [
            ('127.0.0.1', 'LISTENING', '111'),
            ('0.0.0.0', 'LISTENING', '222'),
            ('[::]', 'LISTENING', '222'),
            ('[::1]', 'LISTENING', '111'),
        ]
        commands = {
            '111': server_command(self.server, windows=True, upper=True),
            '222': server_command(self.server, windows=False, upper=False),
        }
        # Served bytes differ from disk. A file compare would refuse to stop.
        stale = {'index.html': b'old-index', 'app.js': b'old-app'}
        for module in (stop, restart):
            with self.subTest(module=module.__name__):
                harness = Harness(module.port, rows, commands=commands, file_bodies=stale)
                code, out = run_main(module, self.root, harness)
                self.assertEqual(code, 0, out)
                self.assertCountEqual(harness.taskkill_pids(), ['111', '222'])
                script = harness.powershell_script()
                self.assertIn('Get-CimInstance', script)
                self.assertIn('Win32_Process', script)
                self.assertIn('ProcessId=111', script)
                self.assertIn('ProcessId=222', script)
                self.assertNotIn('wmic', script.lower())
                gets = harness.gets()
                self.assertTrue(gets)
                self.assertTrue(all(url.endswith('/api/me') for url in gets))
                self.assertNotIn('特定できません', out)
                self.assertNotIn('停止しませんでした', out)
                if module is stop:
                    self.assertIn('指示書デスクを停止しました。', out)
                    self.assertNotIn('launch', [event[0] for event in harness.events])
                else:
                    launches = [event for event in harness.events if event[0] == 'launch']
                    self.assertEqual(len(launches), 1)
                    args, cwd = launches[0][1], launches[0][2]
                    self.assertEqual(list(args), [sys.executable, '-X', 'utf8', str(self.root / 'launch.py')])
                    self.assertEqual(cwd, self.root)

    def test_mixed_foreign_pid_does_not_taskkill(self):
        rows = [
            ('127.0.0.1', 'LISTENING', '111'),
            ('[::1]', 'LISTENING', '333'),
        ]
        commands = {
            '111': server_command(self.server, windows=True),
            '333': r'python.exe D:\other-desk\server.py',
        }
        for module in (stop, restart):
            with self.subTest(module=module.__name__):
                harness = Harness(module.port, rows, commands=commands, file_bodies={
                    'index.html': b'index-v1', 'app.js': b'app-v1',
                })
                code, out = run_main(module, self.root, harness)
                self.assertEqual(code, 1, out)
                self.assertEqual(harness.taskkill_pids(), [])
                self.assertEqual(harness.gets(), [])
                self.assertIn('別フォルダのアプリが起動している可能性があるため、停止しませんでした。', out)
                self.assertIn('111', out)
                self.assertIn('333', out)
                self.assertIn('このフォルダの server.py ではありません', out)
                self.assertNotIn('launch', [event[0] for event in harness.events])

    def test_single_foreign_command_does_not_fall_back(self):
        rows = [('0.0.0.0', 'LISTENING', '333')]
        commands = {'333': r'"C:\Apps\other\server.py"'}
        harness = Harness(stop.port, rows, commands=commands, file_bodies={
            'index.html': b'index-v1', 'app.js': b'app-v1',
        })
        code, out = run_main(stop, self.root, harness)
        self.assertEqual(code, 1, out)
        self.assertEqual(harness.taskkill_pids(), [])
        self.assertEqual(harness.gets(), [])
        self.assertIn('停止しませんでした', out)
        self.assertIn('333', out)

    def test_command_line_failure_single_pid_uses_file_fallback(self):
        rows = [('127.0.0.1', 'LISTENING', '111')]
        cases = (
            {'powershell_rc': 1, 'powershell_raw': None},
            {'powershell_rc': 0, 'powershell_raw': b'not-json'},
        )
        for module in (stop, restart):
            for case in cases:
                with self.subTest(module=module.__name__, **case):
                    for index_body, app_body, expect_kill in (
                        (b'index-v1', b'app-v1', True),
                        (b'other-index', b'app-v1', False),
                        (b'index-v1', b'other-app', False),
                    ):
                        with self.subTest(index=index_body, app=app_body):
                            harness = Harness(
                                module.port, rows, powershell_rc=case['powershell_rc'],
                                powershell_raw=case['powershell_raw'],
                                file_bodies={'index.html': index_body, 'app.js': app_body},
                            )
                            code, out = run_main(module, self.root, harness)
                            if expect_kill:
                                self.assertEqual(code, 0, out)
                                self.assertEqual(harness.taskkill_pids(), ['111'])
                                gets = harness.gets()
                                self.assertTrue(any(url.endswith('/') for url in gets))
                                self.assertTrue(any(url.endswith('/app.js') for url in gets))
                                if module is restart:
                                    self.assertIn('launch', [event[0] for event in harness.events])
                            else:
                                self.assertEqual(code, 1, out)
                                self.assertEqual(harness.taskkill_pids(), [])
                                self.assertIn('別フォルダのアプリが起動している可能性があるため、停止しませんでした。', out)
                                self.assertIn('対象PID: 111', out)
                                self.assertNotIn('launch', [event[0] for event in harness.events])

    def test_command_line_failure_multiple_pids_aborts(self):
        rows = [
            ('127.0.0.1', 'LISTENING', '111'),
            ('[::]', 'LISTENING', '222'),
        ]
        for module, phrase in (
            (stop, '起動中のアプリを特定できません。停止を中止しました。'),
            (restart, '起動中のアプリを特定できません。再起動を中止しました。'),
        ):
            with self.subTest(module=module.__name__):
                harness = Harness(
                    module.port, rows, powershell_rc=1,
                    file_bodies={'index.html': b'index-v1', 'app.js': b'app-v1'},
                )
                code, out = run_main(module, self.root, harness)
                self.assertEqual(code, 1, out)
                self.assertEqual(harness.taskkill_pids(), [])
                self.assertEqual(harness.gets(), [])
                self.assertIn(phrase, out)
                self.assertIn('111', out)
                self.assertIn('222', out)
                self.assertNotIn('launch', [event[0] for event in harness.events])

    def test_port_closed_or_api_down_confirms_stop(self):
        rows = [('127.0.0.1', 'LISTENING', '111'), ('[::1]', 'LISTENING', '111')]
        commands = {'111': server_command(self.server, windows=True)}
        closed = Harness(stop.port, rows, commands=commands, api_up=True, netstat_after=[])
        code, out = run_main(stop, self.root, closed)
        self.assertEqual(code, 0, out)
        self.assertEqual(closed.taskkill_pids(), ['111'])
        self.assertEqual(closed.sleeps, 0)
        self.assertGreaterEqual(closed.netstat_n, 2)

        down = Harness(restart.port, rows, commands=commands, api_up=False, netstat_after=rows)
        code, out = run_main(restart, self.root, down)
        self.assertEqual(code, 0, out)
        self.assertEqual(down.taskkill_pids(), ['111'])
        self.assertIn('launch', [event[0] for event in down.events])

    def test_unconfirmed_stop_and_taskkill_refusal(self):
        rows = [('127.0.0.1', 'LISTENING', '111'), ('0.0.0.0', 'LISTENING', '222')]
        commands = {
            '111': server_command(self.server),
            '222': server_command(self.server, windows=True, upper=True),
        }
        stuck = Harness(stop.port, rows, commands=commands, api_up=True)
        code, out = run_main(stop, self.root, stuck)
        self.assertEqual(code, 1, out)
        self.assertCountEqual(stuck.taskkill_pids(), ['111', '222'])
        self.assertEqual(stuck.sleeps, 30)
        self.assertIn('アプリの停止を確認できません。少し待ってから実行してください。', out)

        refused = Harness(restart.port, rows, commands=commands, taskkill_rc=1)
        code, out = run_main(restart, self.root, refused)
        self.assertEqual(code, 1, out)
        self.assertCountEqual(refused.taskkill_pids(), ['111', '222'])
        self.assertEqual(refused.gets(), [])
        self.assertIn('Windowsに停止を拒否されました。パソコンを再起動後、このフォルダの「起動.cmd」を実行してください。', out)
        self.assertNotIn('launch', [event[0] for event in refused.events])

        refused_stop = Harness(stop.port, rows, commands=commands, taskkill_rc=1)
        code, out = run_main(stop, self.root, refused_stop)
        self.assertEqual(code, 1, out)
        self.assertIn('Windowsに停止を拒否されました。', out)
        self.assertNotIn('起動.cmd', out)

    def test_nothing_listening(self):
        code, out = run_main(stop, self.root, Harness(stop.port, []))
        self.assertEqual(code, 0, out)
        self.assertIn('起動していません。', out)

        harness = Harness(restart.port, [])
        code, out = run_main(restart, self.root, harness)
        self.assertEqual(code, 0, out)
        self.assertNotIn('起動していません。', out)
        self.assertIn('launch', [event[0] for event in harness.events])
        self.assertEqual(harness.taskkill_pids(), [])

    def test_non_windows_does_not_inspect_processes(self):
        def fail_run(*args, **kwargs):
            raise AssertionError('process tool should not run')

        stdout = io.StringIO()
        with redirect_stdout(stdout), mock.patch('sys.platform', 'linux'), \
                mock.patch('win_listeners.subprocess.run', side_effect=fail_run):
            self.assertEqual(stop.main(), 1)
            self.assertEqual(restart.main(), 1)
        text = stdout.getvalue()
        self.assertIn('この停止プログラムはWindows用です。', text)
        self.assertIn('この再起動プログラムはWindows用です。', text)

    def test_listener_logic_is_shared(self):
        for name in ('stop.py', 'restart.py'):
            text = (ROOT / name).read_text(encoding='utf-8')
            self.assertIn('win_listeners.stop_our_listeners', text)
            self.assertNotIn('netstat', text)
            self.assertNotIn('taskkill', text)
            self.assertNotIn('wmic', text.lower())
        shared = (ROOT / 'win_listeners.py').read_text(encoding='utf-8')
        self.assertIn('Get-CimInstance', shared)
        self.assertIn('Win32_Process', shared)
        self.assertNotIn('wmic', shared.lower())
        self.assertIn("root / 'server.py'", shared)


if __name__ == '__main__':
    unittest.main()
