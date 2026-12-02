#!/usr/bin/env python3
"""Summarize saved Central V2 session logs without opening hardware."""

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[2]
SESSION_NAME = re.compile(r'^\d{8}-\d{6}[-_].+')
LOGS = (('ドライチェック', 'dry/dry.jsonl'), ('手動・ベンチ運転', 'manual.jsonl'),
        ('自動直進運転', 'roundtrip.jsonl'))
PATH_HINTS = {
    'central_usb_or_relay': '中央の給電・USBデータケーブル・CDC占有と中継状態を確認してください。',
    'shared_drive_path': '駆動側の共通給電・中央駆動CAN・終端を確認してください。',
    'unit_feedback_path': '対象IDの給電・DIP・駆動CANコネクタを確認してください。',
    'drive_feedback': '対象IDの給電・センサー・CAN接続と導入ファーム版を確認してください。',
    'odom_path': '中央のセンサーCAN、F405の給電・配線とIMUの状態を確認してください。',
}

CODE_HINTS = {
    'central_estop': '非常停止ボタンの状態・ループ戻り・ループ側給電を確認してください。',
    'central_usb_fault': '中央のUSB系異常入力（usb_fault_n）とUSB側の給電を確認してください。',
    'log_storage_failed': 'ログ保存先の空き容量・書き込み権限・ストレージ接続を確認してください。',
    'controller_input_lost': 'DualSenseの電源・接続・入力更新を確認してください。',
}


@dataclass
class LogReport:
    records: int = 0
    unreadable_rows: int = 0
    incomplete_tail: bool = False
    read_error: str = ''
    first_fault: dict | None = None
    last_stop: tuple[str, dict] | None = None


def display(value):
    if value is None:
        return '不明'
    return ''.join(char if char.isprintable() else ' ' for char in str(value))


def mask(value):
    return f'{value:#x}' if type(value) is int else display(value)


def latest_session(root):
    sessions = []
    for name in ('manual-rc', 'auto-loop'):
        sessions.extend(path for path in (root / '.local' / name).glob('*')
                        if path.is_dir() and SESSION_NAME.match(path.name))
    return max(sessions, key=lambda path: (path.name[:15], str(path)), default=None)


def scan_log(path, *, dry):
    report = LogReport()
    try:
        with path.open('rb') as stream:
            for line in stream:
                if not line.strip():
                    continue
                if not line.endswith(b'\n'):
                    report.incomplete_tail = True
                    # A partially persisted event cannot prove a stop readback.
                    continue
                try:
                    row = json.loads(line)
                except (ValueError, RecursionError):
                    report.unreadable_rows += 1
                    continue
                if not isinstance(row, dict):
                    report.unreadable_rows += 1
                    continue
                report.records += 1
                if dry:
                    fault = row.get('dry_failure')
                    observed = row.get('dry_stop_status')
                    if isinstance(observed, dict):
                        report.last_stop = ('readback', observed)
                    elif isinstance(row.get('dry_stop_error'), dict):
                        report.last_stop = ('unconfirmed', row['dry_stop_error'])
                else:
                    event = row.get('event')
                    fault = row if event == 'rc_fault' else None
                    if event == 'rc_stop_confirmed':
                        report.last_stop = ('readback', row)
                    elif event == 'rc_stop_unconfirmed':
                        report.last_stop = ('unconfirmed', row)
                if report.first_fault is None and isinstance(fault, dict):
                    report.first_fault = fault
    except OSError as error:
        report.read_error = str(error)
    return report


def print_units(fault, *, dry):
    units = fault.get('units')
    if not isinstance(units, dict):
        return
    for unit in ('1', '2', '3'):
        info = units.get(unit)
        if not isinstance(info, dict):
            continue
        if dry:
            state = info.get('state')
            if (isinstance(state, list) and len(state) == 2 and isinstance(state[1], list)
                    and len(state[1]) >= 14):
                at, values = state
                now = fault.get('t')
                age = (round((now - at) * 1000, 1)
                       if type(at) in (int, float) and type(now) in (int, float) else None)
                flags, validity, errors = values[11:14]
                applied = values[4]
            else:
                age = flags = validity = errors = applied = None
            issues = [key.upper() + 'なし' for key in ('hello', 'state') if info.get(key) is None]
            health = info.get('can_health')
            health = health[1] if isinstance(health, list) and len(health) == 2 else None
        else:
            age = info.get('state_age_ms')
            flags, validity, errors = (info.get(key) for key in ('status_flags', 'validity', 'error_flags'))
            applied = info.get('applied_sequence')
            issues = info.get('issues')
            health = info.get('can_health')
        line = (f'  ID{unit} STATE age={display(age)} ms / flags={mask(flags)} / '
                f'validity={mask(validity)} / errors={mask(errors)} / applied={display(applied)}')
        if isinstance(issues, list) and issues:
            line += ' / ' + ', '.join(display(issue) for issue in issues)
        if isinstance(health, dict) and health.get('central_busoff') is not None:
            line += f' / 中央CAN bus-off累計={display(health["central_busoff"])}'
        print(line)


def print_fault(fault, *, dry):
    stage = fault.get('stage' if dry else 'phase')
    reason = fault.get('error' if dry else 'reason')
    print(f'  最初の異常 [{display(stage)}] {display(reason)}')
    if not dry:
        print(f'  異常コード {display(fault.get("code"))}')
    print_units(fault, dry=dry)
    central = fault.get('central' if dry else 'central_status')
    if isinstance(central, dict):
        fields = ('port', 'can_ready', 'motor_en', 'estop_n', 'usb_fault_n')
        values = ' / '.join(f'{key}={display(central.get(key))}' for key in fields)
        print(f'  異常時の中央 {values}')
    controller = fault.get('controller')
    if isinstance(controller, dict) and fault.get('code') == 'controller_input_lost':
        print(f'  DualSense connected={display(controller.get("connected"))} / '
              f'age={display(controller.get("age_ms"))} ms')
    suspects = fault.get('suspect_units')
    if isinstance(suspects, list):
        unit_ids = [f'ID{item}' for item in suspects if type(item) in (int, str) and str(item) in ('1', '2', '3')]
        if unit_ids:
            print('  対象ユニット ' + '、'.join(unit_ids))
    scope = fault.get('scope')
    code = fault.get('code')
    hint = CODE_HINTS.get(code) if isinstance(code, str) else None
    if hint is None and isinstance(scope, str):
        hint = PATH_HINTS.get(scope)
    if hint is None and isinstance(code, str):
        if code.startswith(('central_', 'odom_', 'drive_')):
            hint = PATH_HINTS['central_usb_or_relay' if code.startswith('central_') else
                              'odom_path' if code.startswith('odom_') else 'drive_feedback']
    if hint:
        print(f'  確認箇所 {hint}')


def print_stop(stop):
    if stop is None:
        print('  停止読戻し 不明（この段階の停止記録なし）')
        return
    kind, data = stop
    if kind == 'unconfirmed':
        print(f'  停止読戻し 未確認（{display(data.get("reason"))}）。現地で動力遮断を確認してください。')
        return
    port, motor_en = data.get('port'), data.get('motor_en')
    if port == 'idle' and type(motor_en) is int and motor_en == 0:
        print('  停止読戻し 確認（port=idle / motor_en=0）')
    else:
        print(f'  停止読戻し 未確認（port={display(port)} / motor_en={display(motor_en)}）。'
              '現地で動力遮断を確認してください。')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('session_directory', type=Path, nargs='?',
                        help='省略時は .local/manual-rc と .local/auto-loop の最新日時のセッション')
    args = parser.parse_args(argv)
    session = args.session_directory or latest_session(ROOT)
    if session is None:
        print('セッションが見つかりません。起動時に表示されたログフォルダーを指定してください。')
        return 1
    print(f'対象セッション {session.resolve()}' + ('（自動選択）' if args.session_directory is None else ''))
    if not session.is_dir():
        print('ログフォルダーが見つかりません。')
        return 1

    found = False
    for phase, relative in LOGS:
        path = session / relative
        if relative != 'dry/dry.jsonl' and not path.exists():
            continue
        print(f'{phase} [{relative}]')
        if not path.exists():
            print('  ログなし')
            print_stop(None)
            continue
        report = scan_log(path, dry=relative == 'dry/dry.jsonl')
        found |= report.records > 0
        if report.first_fault is not None:
            print_fault(report.first_fault, dry=relative == 'dry/dry.jsonl')
        else:
            print('  異常イベントの記録なし')
        print_stop(report.last_stop)
        if report.read_error or report.unreadable_rows or report.incomplete_tail or not report.records:
            print(f'  ログ欠損の可能性（読取不能行 {report.unreadable_rows}件、'
                  f'末尾未完了 {"あり" if report.incomplete_tail else "なし"}）'
                  + (f' {display(report.read_error)}' if report.read_error else ''))
    if not any((session / path).exists() for _, path in LOGS[1:]):
        print('運転ログなし。運転開始と運転後の停止読戻しは不明です。')
    if not found:
        print('読取可能な試験ログがありません。起動時の画面表示と restart-leave.log を確認してください。')
    return 0 if found else 1


if __name__ == '__main__':
    raise SystemExit(main())
