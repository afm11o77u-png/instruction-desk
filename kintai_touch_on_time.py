"""Touch On Time CSV export from the displayed shift sheet. No database writes."""
import csv
import re
import sqlite3
from datetime import date
from io import StringIO
from pathlib import Path

import kintai_shift_xlsx

# 対象者は DB の kintai_tot_staff で管理。
DB = Path(__file__).resolve().parent / 'data' / 'instructions.sqlite3'
HEADER = ['#従業員コード※', '勤務日※', '出勤所属コード', '出勤予定',
          '休憩予定時間', '退勤予定', '勤務日種別コード']


def schema(c):
    c.execute('''CREATE TABLE IF NOT EXISTS kintai_tot_staff (
        name TEXT PRIMARY KEY,
        employee_code TEXT NOT NULL,
        end_time TEXT NOT NULL,
        break_minutes INTEGER NOT NULL,
        sort_order INTEGER NOT NULL DEFAULT 0
    )''')


def _read_staff_from_conn(c):
    try:
        rows = c.execute(
            'SELECT name, employee_code, end_time, break_minutes '
            'FROM kintai_tot_staff ORDER BY sort_order, name'
        ).fetchall()
    except sqlite3.OperationalError:
        return {}
    staff = {}
    for row in rows:
        key = re.sub(r'\s+', '', str(row[0] or ''))
        if not key:
            continue
        staff[key] = (str(row[1]), str(row[2]), int(row[3]))
    return staff


def load_staff(c=None):
    if c is not None:
        return _read_staff_from_conn(c)
    if not DB.is_file():
        return {}
    conn = sqlite3.connect(f'file:{DB}?mode=ro', uri=True)
    try:
        return _read_staff_from_conn(conn)
    finally:
        conn.close()


def build(payload, c=None):
    view = kintai_shift_xlsx.build_view(payload)
    staff = load_staff(c)
    rows, members, excluded, seen = [], [], [], set()
    for person in view['people']:
        name = person['displayName']
        config = staff.get(re.sub(r'\s+', '', name))
        if config is None:
            excluded.append(name)
            continue
        code, end, rest = config
        if code in seen:
            raise ValueError(f'{name}さんが重複しています。シフト表の氏名を確認してください。')
        seen.add(code)
        counts = {'work': 0, 'holiday': 0, 'unknown': 0, 'off': 0}
        by_day = view['cells'].get(person['key'], {})
        for day in range(1, len(view['days']) + 1):
            cell = by_day.get(str(day), {})
            kind = cell.get('kind')
            current = date(view['year'], view['month'], day)
            if kind == 'unknown':
                counts['unknown'] += 1
                continue
            if kind == 'off':
                if current.weekday() == 6:
                    rows.append([code, current.strftime('%Y%m%d'), '', '', '', '', '2'])
                    counts['holiday'] += 1
                else:
                    counts['off'] += 1
                continue
            finish = end
            if kind == 'time':
                text = str(cell.get('text', '')).strip()
                match = re.fullmatch(r'(\d{1,2}):(\d{2})(?:\s*まで)?', text)
                if not match or int(match[1]) > 23 or int(match[2]) > 59:
                    raise ValueError(f'{name}さんの{day}日の退勤予定を「15:00」の形式にしてください。')
                finish = f'{int(match[1]):02d}:{match[2]}'
            minutes = int(finish[:2]) * 60 + int(finish[3:]) - 540
            if minutes <= rest:
                raise ValueError(f'{name}さんの{day}日は退勤時刻と休憩時間を確認してください。')
            rows.append([code, current.strftime('%Y%m%d'), '', '09:00', str(rest), finish, '1'])
            counts['work'] += 1
        members.append({'name': name, 'code': code, 'start': '09:00', 'end': end,
                        'breakMinutes': rest, **counts})
    return view, rows, {'members': members, 'excluded': excluded, 'records': len(rows),
                        'year': view['year'], 'month': view['month'],
                        'pending': bool(payload.get('pending'))}


def preview(payload, c=None):
    return 200, build(payload, c)[2]


def export_view(payload, c=None):
    view, rows, _ = build(payload, c)
    stream = StringIO(newline='')
    writer = csv.writer(stream, lineterminator='\r\n')
    writer.writerow(HEADER)
    writer.writerows(rows)
    name = f"TouchOnTime_schedule_{view['year']:04d}-{view['month']:02d}.csv"
    return 200, stream.getvalue().encode('cp932'), 'text/csv; charset=Shift_JIS', {
        'Content-Disposition': f'attachment; filename="{name}"'}
