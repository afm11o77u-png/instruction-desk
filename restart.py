"""Restart only the verified instruction-desk instance on its configured port."""
import json
import ssl
import subprocess
import sys
from pathlib import Path

import win_listeners

root = Path(__file__).resolve().parent
config = json.loads((root / 'network.json').read_text(encoding='utf-8-sig')) if (root / 'network.json').exists() else {}
port = int(config.get('port', 8765))
scheme = 'https' if config.get('tls') else 'http'
url = f'{scheme}://127.0.0.1:{port}'
context = ssl.create_default_context(cafile=str(root / 'tls/trial-root.cer')) if config.get('tls') else None


def main():
    if sys.platform != 'win32':
        print('この再起動プログラムはWindows用です。')
        return 1
    code = win_listeners.stop_our_listeners(root, port, url, context, action='restart')
    if code:
        return code
    return subprocess.call([sys.executable, '-X', 'utf8', str(root / 'launch.py')], cwd=root)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as e:
        print('再起動できませんでした：', str(e))
        sys.exit(1)
