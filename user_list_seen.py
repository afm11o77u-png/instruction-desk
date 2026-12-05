"""Per-user last-seen timestamp for 指示書一覧 alert badge (sales)."""
from datetime import datetime


KEY = 'orders-list'


def initialize(c):
    c.execute(
        'CREATE TABLE IF NOT EXISTS user_list_seen ('
        'user_id INTEGER NOT NULL, '
        'seen_key TEXT NOT NULL, '
        'seen_at TEXT NOT NULL, '
        'PRIMARY KEY (user_id, seen_key)'
        ')'
    )


def get_seen_at(c, user_id, key=KEY):
    row = c.execute(
        'SELECT seen_at FROM user_list_seen WHERE user_id=? AND seen_key=?',
        (user_id, key),
    ).fetchone()
    return (row['seen_at'] if row else '') or ''


def set_seen_at(c, user_id, seen_at=None, key=KEY):
    at = seen_at or datetime.now().isoformat(timespec='seconds')
    c.execute(
        'INSERT INTO user_list_seen(user_id, seen_key, seen_at) VALUES(?,?,?) '
        'ON CONFLICT(user_id, seen_key) DO UPDATE SET seen_at=excluded.seen_at',
        (user_id, key, at),
    )
    return at


def handle_get(handler, c):
    u = handler.session_user(c)
    if not u:
        return 401, {'error': 'ログインしてください。'}
    if u['must_change']:
        return 403, {'error': '最初に仮パスワードを変更してください。'}
    return 200, {'seenAt': get_seen_at(c, u['id'])}


def handle_post(handler, c, data=None):
    u = handler.session_user(c)
    if not u:
        return 401, {'error': 'ログインしてください。'}
    if u['must_change']:
        return 403, {'error': '最初に仮パスワードを変更してください。'}
    # view-as mutations are rejected by reject_view_as_mutation before this runs
    at = set_seen_at(c, u['id'])
    return 200, {'seenAt': at}
