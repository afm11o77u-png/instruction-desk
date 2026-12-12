"""Identify and stop this folder's server.py listeners on Windows.

netstat can report more than one LISTENING pid for the same port (IPv4 and
IPv6, or two processes). Those pids are stopped only when every command line
is this folder's server.py. Reading index.html / app.js is a fallback for a
single pid whose command line cannot be read, because a git pull updates those
files while the running process is still this folder's server.py.
"""
import json
import re
import subprocess
import time
import urllib.request
from pathlib import Path

# Win32 extended path prefix. Compared after separators are normalized.
_EXTENDED_PREFIX = '\\\\?\\'
_BOUNDARY = set(' \t"\'')


def listening_pids(netstat_output: str, port: int) -> list[str]:
    """Unique LISTENING pids for this app's port, in first-seen order."""
    addresses = {
        f'127.0.0.1:{port}',
        f'0.0.0.0:{port}',
        f'[::]:{port}',
        f'[::1]:{port}',
    }
    found = []
    seen = set()
    for line in netstat_output.splitlines():
        parts = line.split()
        if len(parts) != 5 or parts[0] != 'TCP' or parts[3] != 'LISTENING':
            continue
        if parts[1] not in addresses or not re.fullmatch(r'\d+', parts[4]):
            continue
        pid = parts[4]
        if pid not in seen:
            seen.add(pid)
            found.append(pid)
    return found


def command_runs_server(command_line: str, server_py) -> bool:
    """True when command_line launches this folder's server.py.

    Windows case and slash differences are ignored. The path must be its own
    argument, so a longer name such as server.py.bak does not match.
    """
    if not command_line or not command_line.strip():
        return False
    target = _normalize_command_text(str(server_py))
    if not target:
        return False
    haystack = _normalize_command_text(command_line)
    start = 0
    while True:
        index = haystack.find(target, start)
        if index < 0:
            return False
        end = index + len(target)
        before_ok = index == 0 or haystack[index - 1] in _BOUNDARY
        after_ok = end == len(haystack) or haystack[end] in _BOUNDARY
        if before_ok and after_ok:
            return True
        start = index + 1


def decode_captured(raw: bytes) -> str:
    """Decode a captured Windows console buffer (PowerShell is often UTF-16)."""
    if not raw:
        return ''
    if raw.startswith((b'\xff\xfe', b'\xfe\xff')):
        return raw.decode('utf-16')
    if raw.startswith(b'\xef\xbb\xbf'):
        return raw.decode('utf-8-sig')
    try:
        return raw.decode('utf-8')
    except UnicodeDecodeError:
        return raw.decode('cp932', errors='replace')


def parse_process_listing(text: str) -> dict[str, str | None]:
    """Parse ConvertTo-Json output of ProcessId and CommandLine.

    A missing or blank command line is None. Raises json.JSONDecodeError when
    the text is not JSON.
    """
    body = text.strip()
    if not body:
        return {}
    start = next((i for i, ch in enumerate(body) if ch in '[{'), None)
    if start is None:
        raise json.JSONDecodeError('no json', body, 0)
    data = json.loads(body[start:])
    rows = data if isinstance(data, list) else [data]
    found: dict[str, str | None] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        pid = row.get('ProcessId', row.get('ProcessID'))
        if pid is None:
            continue
        command = row.get('CommandLine')
        if isinstance(command, str) and command.strip():
            found[str(pid)] = command
        else:
            found[str(pid)] = None
    return found


def stop_our_listeners(root: Path, port: int, url: str, context, *, action: str) -> int:
    """Stop verified listeners. action is 'stop' or 'restart'. Returns 0 on success."""
    if action not in ('stop', 'restart'):
        raise ValueError(action)
    server_py = root / 'server.py'
    pids = _netstat_pids(port)
    if not pids:
        if action == 'stop':
            print('起動していません。')
        return 0
    commands = _fetch_command_lines(pids)
    identified = commands is not None and all(commands.get(pid) for pid in pids)
    if identified:
        if not all(command_runs_server(commands[pid], server_py) for pid in pids):
            _print_foreign(pids, commands, server_py)
            return 1
    else:
        # Multiple pids cannot be told apart without command lines. A single
        # pid may still be checked against the files the process is serving.
        if len(pids) != 1 or not _files_match(root, url, context):
            if len(pids) == 1:
                print('別フォルダのアプリが起動している可能性があるため、停止しませんでした。')
                print(f'対象PID: {pids[0]}')
            else:
                verb = '停止' if action == 'stop' else '再起動'
                print(f'起動中のアプリを特定できません。{verb}を中止しました。')
                print('対象PID: ' + ', '.join(pids))
            return 1
    if not _kill(pids, action):
        return 1
    if not _wait_until_stopped(port, url, context):
        print('アプリの停止を確認できません。少し待ってから実行してください。')
        return 1
    if action == 'stop':
        print('指示書デスクを停止しました。')
    return 0


def _normalize_command_text(text: str) -> str:
    normalized = text.replace('/', '\\').casefold()
    return normalized.replace(_EXTENDED_PREFIX, '')


def _netstat_pids(port: int) -> list[str]:
    result = subprocess.run(['netstat', '-ano'], capture_output=True, check=True)
    output = result.stdout.decode('cp932', errors='replace')
    return listening_pids(output, port)


def _fetch_command_lines(pids: list[str]) -> dict[str, str | None] | None:
    if not pids or any(not pid.isdigit() for pid in pids):
        return None
    clauses = ' OR '.join(f'ProcessId={pid}' for pid in pids)
    script = (
        "$ProgressPreference='SilentlyContinue'; "
        "Get-CimInstance -ClassName Win32_Process -Filter "
        f"'{clauses}' | Select-Object ProcessId, CommandLine | ConvertTo-Json -Compress"
    )
    try:
        result = subprocess.run(
            ['powershell', '-NoProfile', '-NonInteractive', '-Command', script],
            capture_output=True,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode:
        return None
    try:
        found = parse_process_listing(decode_captured(result.stdout))
    except json.JSONDecodeError:
        return None
    return {pid: found.get(pid) for pid in pids}


def _files_match(root: Path, url: str, context) -> bool:
    for route, name in [('/', 'index.html'), ('/app.js', 'app.js')]:
        try:
            with urllib.request.urlopen(url + route, timeout=5, context=context) as response:
                same = response.read() == (root / name).read_bytes()
        except Exception:
            same = False
        if not same:
            return False
    return True


def _kill(pids: list[str], action: str) -> bool:
    failed = False
    for pid in pids:
        result = subprocess.run(['taskkill', '/PID', pid, '/F'], capture_output=True)
        if result.returncode:
            failed = True
    if not failed:
        return True
    if action == 'stop':
        print('Windowsに停止を拒否されました。')
    else:
        print('Windowsに停止を拒否されました。パソコンを再起動後、このフォルダの「起動.cmd」を実行してください。')
    return False


def _api_up(url: str, context) -> bool:
    try:
        urllib.request.urlopen(url + '/api/me', timeout=.3, context=context).close()
    except Exception:
        return False
    return True


def _port_listening(port: int) -> bool | None:
    try:
        result = subprocess.run(['netstat', '-ano'], capture_output=True, check=True)
    except (OSError, subprocess.SubprocessError):
        return None
    output = result.stdout.decode('cp932', errors='replace')
    return bool(listening_pids(output, port))


def _wait_until_stopped(port: int, url: str, context) -> bool:
    for _ in range(30):
        if not _api_up(url, context):
            return True
        if _port_listening(port) is False:
            return True
        time.sleep(.1)
    return False


def _one_line(command: str) -> str:
    text = ' '.join(command.split())
    if len(text) <= 300:
        return text
    return text[:300] + '…'


def _print_foreign(pids: list[str], commands: dict[str, str | None], server_py) -> None:
    print('別フォルダのアプリが起動している可能性があるため、停止しませんでした。')
    print('対象PID:')
    for pid in pids:
        command = commands.get(pid) or ''
        if command and command_runs_server(command, server_py):
            kind = 'このフォルダの server.py'
        else:
            kind = 'このフォルダの server.py ではありません'
        shown = _one_line(command) if command else '(コマンドライン不明)'
        print(f'  {pid}: {kind}: {shown}')
