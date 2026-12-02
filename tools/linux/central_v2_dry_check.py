#!/usr/bin/env python3
"""Check that three drive units accept zero trajectories with excitation OFF.

    PYTHONPATH=tools/linux python3 tools/linux/central_v2_dry_check.py <dir> [--odom-counts]
"""
import argparse
import json
from pathlib import Path
import sys
import time

from odom_feedback import POSE_ID, STALE_S, pose_from_record

UNITS = (1, 2, 3)
STATE_TIMEOUT = .10  # Match the drive bench Link.healthy() cutoff.
STATUS_TIMEOUT = .8  # Match the Central V2 monitor status cutoff.
COUNTS_ID = 0x344
CYCLES = 100


class DryCheckError(RuntimeError):
    pass


def central_port(by_id=Path('/dev/serial/by-id')):
    entries = sorted(by_id.glob('*'))
    candidates = [entry for entry in entries if 'Central_V2' in entry.name]
    if len(candidates) == 1 and candidates[0].exists():
        return candidates[0]
    inventory = ', '.join(entry.name for entry in entries) or 'なし'
    raise DryCheckError(
        f'Central V2 USB候補 {len(candidates)} 件（USB CDC一覧 {inventory}）。'
        '中央の給電・データ用USBケーブル・DFU残留（lsusb）を確認し、'
        'Central V2が1台だけ通常起動していることを確認してください。'
    )


def central_issues(row, age):
    if not row:
        return ['中央USBの状態応答なし。中央の起動とUSB CDCを確認してください。']
    issues = []
    if not 0 <= age < STATUS_TIMEOUT:
        issues.append(f'中央USBの状態応答が古い（{age*1000:.0f} ms）。USB接続を確認してください。')
    if row.get('monitor') != 2 or row.get('port') != 'both':
        issues.append(f'中央の監視モード monitor={row.get("monitor")} port={row.get("port")}。'
                      '実行中の中央V2ファームと他プロセスのUSB占有を確認してください。')
    if row.get('can_ready') != 1:
        issues.append(f'中央CAN未準備（can_ready={row.get("can_ready")}）。中央のCAN初期化と接続を確認してください。')
    if row.get('motor_en') != 0:
        issues.append(f'励磁OFF未確認（motor_en={row.get("motor_en")}）。現地で動力遮断を確認してください。')
    if row.get('estop_n') != 0:
        issues.append(f'非常停止ループ未成立（estop_n={row.get("estop_n")}）。'
                      'ボタンの状態・ループ戻り・給電を確認してください。')
    if row.get('usb_fault_n') != 1:
        issues.append(f'USB系異常入力（usb_fault_n={row.get("usb_fault_n")}）。中央のUSB系給電を確認してください。')
    return issues


def unit_issues(link, unit, now, expected_tag):
    issues = []
    hello = link.hello.get(unit)
    state = link.states.get(unit)
    if hello is None:
        issues.append('HELLOなし')
    else:
        boot, tag, version, caps = hello
        if not boot or (state is not None and boot != state[1][2]):
            issues.append(f'HELLO boot={boot} と STATE boot={state[1][2] if state else None} が不整合')
        if (version, caps) != (2, 1):
            issues.append(f'HELLO protocol={version}, caps={caps}（要求 2, 1）')
        if expected_tag is not None and tag != expected_tag:
            issues.append(f'HELLO build={tag:08x}（要求 {expected_tag:08x}）')
    if state is None:
        issues.append('STATEなし')
    else:
        at, values = state
        age = now - at
        flags, validity, errors = values[11:]
        if not 0 <= age < STATE_TIMEOUT:
            issues.append(f'STATEが古い（{age*1000:.0f} ms）')
        if flags & 1:
            issues.append('OUTPUT_PERMITTED=1（現地で動力遮断を確認してください）')
        if not flags & 4 or not validity & 1 or values[6] == -2147483648:
            issues.append('AMT22の舵角無効（センサー給電・コネクタを確認）')
        if not flags & 32:
            issues.append('CALIBRATED=0（個体の保存原点とファームを確認）')
        if errors:
            issues.append(f'STATE error_flags=0x{errors:08x}')
    if not issues:
        return None
    return f'ID{unit} ' + '、'.join(issues)


def run_check(link, log, expected_tag, odom_counts, allocate_boot):
    stage = '初期確認'
    required_odom = (POSE_ID, COUNTS_ID) if odom_counts else (POSE_ID,)
    odom_at = {}
    odom_generation = {}
    invalid_pose = None

    def observe_status(row, at):
        log.write(json.dumps(dict(t=at, dry_central_status=row)) + '\n')
        # Check every status processed by the USB transport, including multiple
        # reports in one read. Startup waits for a valid subscription status.
        if row.get('motor_en') != 0 or stage != '初期確認':
            issues = central_issues(row, 0)
            if issues:
                raise DryCheckError(' '.join(issues))

    def observe_state(unit, at, values):
        if values[11] & 1:
            raise DryCheckError(f'ID{unit} OUTPUT_PERMITTED=1 (t={at:.3f})。'
                                '現地で動力遮断を確認してください。')

    def observe_odom(record):
        nonlocal invalid_pose
        if odom_counts:
            log.write(json.dumps(dict(odom_rec=record)) + '\n')
        ident = int(record['id'], 16)
        if ident not in required_odom:
            return
        generation = (record['boot'], record['frame_epoch'], record['config_revision'])
        old = odom_generation.setdefault(ident, generation)
        if old != generation:
            raise DryCheckError(f'F405 {ident:#x} の世代が変化（{old} → {generation}）。'
                                'F405の再起動履歴と給電・コネクタを確認してください。')
        at = record['received_monotonic_s']
        if ident == POSE_ID:
            pose = pose_from_record(record, at)
            if pose is None:
                invalid_pose = (record['value']['flags'], record['value']['validity'])
                return
            invalid_pose = None
        odom_at[ident] = at

    def odom_issues(now):
        issues = []
        for ident in required_odom:
            at = odom_at.get(ident)
            if ident == POSE_ID and invalid_pose is not None:
                flags, validity = invalid_pose
                issues.append(f'F405 0x304 姿勢無効（flags=0x{flags:x}, validity=0x{validity:x}）。'
                              'IMUとF405推定器の状態を確認してください。')
            elif at is None or not 0 <= now - at < STALE_S:
                observed = '受信なし' if at is None else f'{(now - at)*1000:.0f} ms経過'
                hint = 'J401側のF405給電・センサーCAN' if ident == POSE_ID else '中央のboth-raw対応とF405の生カウント配信'
                issues.append(f'F405 {ident:#x} 有効受信なし（{observed}）。{hint}を確認してください。')
        if odom_counts and len(set(odom_generation.values())) > 1:
            issues.append(f'F405 0x304 と 0x344 の世代が不一致（{odom_generation}）。'
                          'F405の再起動・設定履歴を確認してください。')
        return issues

    def health_issues():
        now = time.monotonic()
        central = central_issues(link.bus.status, now - link.bus.status_at)
        drive = [issue for u in UNITS if (issue := unit_issues(link, u, now, expected_tag))]
        if drive:
            drive.append('対象IDの給電・DIP・J301側の駆動CAN配線と導入版を確認してください。')
        return central + drive + odom_issues(now)

    def require_health():
        issues = health_issues()
        if issues:
            raise DryCheckError(' '.join(issues))

    link.bus.on_status = observe_status
    link.bus.on_record = observe_odom
    link.on_state = observe_state
    try:
        deadline = time.monotonic() + 3
        while True:
            link.poll(.008)
            issues = health_issues()
            if not issues:
                break
            if time.monotonic() >= deadline:
                raise DryCheckError(' '.join(issues))
        stage = 'PREPARE'
        host, epoch = allocate_boot(), 1
        try:
            link.prepare(host, epoch)
        except RuntimeError as exc:
            if getattr(exc, 'code', None) != 'drive_prepare_timeout':
                raise
            devices = []
            for unit in UNITS:
                ack = link.ack(unit, host, epoch)
                if ack is not None and ack[4] & 1:
                    continue
                raw = link.ready.get(unit)
                if raw is None:
                    devices.append(f'ID{unit} READYなし')
                else:
                    at, values = raw
                    devices.append(f'ID{unit} READY age={(time.monotonic()-at)*1000:.0f} ms '
                                   f'boot/epoch/node/request={values[:4]} flags=0x{values[4]:x} '
                                   f'reason={(values[4] >> 8) & 0xff}')
            raise DryCheckError('、'.join(devices) +
                                '。対象IDの駆動CAN・再起動履歴・HELLOの導入版を確認してください。') from exc
        require_health()

        goals = [[link.states[u][1][6] / 1000, 0, 0, 0] for u in UNITS]
        stage = 'ゼロ軌道'
        for seq in range(1, CYCLES + 1):
            start = time.monotonic()
            link.cycle(host, epoch, seq, goals)
            while time.monotonic() - start < .01:
                link.poll(.001)
                require_health()
            require_health()

        stage = '適用確認'
        deadline = time.monotonic() + .12
        while True:
            link.poll(.001)
            require_health()
            pending = [u for u in UNITS if link.states[u][1][:2] != (host, epoch)
                       or link.states[u][1][4] != CYCLES]
            if not pending:
                break
            if time.monotonic() >= deadline:
                observations = '、'.join(
                    f'ID{u} applied={link.states[u][1][4]}/{CYCLES}、'
                    f'host/epoch={link.states[u][1][:2]}' for u in pending
                )
                raise DryCheckError(observations + '。対象IDのTRAJECTORY/COMMITと駆動CANを確認してください。')
        decoder = link.bus.decoder
        if any(decoder.samples[ident] < 2 for ident in required_odom):
            raise DryCheckError('F405に各系列2件以上のサンプルが必要です。F405配信と中央USB中継を確認してください。')
    except (OSError, RuntimeError, ValueError) as exc:
        observation = {
            'stage': stage,
            'error': str(exc),
            'central': link.bus.status,
            'odom': link.bus.decoder.summary(),
            'units': {
                str(unit): {
                    'hello': link.hello.get(unit),
                    'state': link.states.get(unit),
                    'ready': link.ready.get(unit),
                    'can_health': link.can_health.get(unit),
                }
                for unit in UNITS
            },
            't': time.monotonic(),
        }
        try:
            log.write(json.dumps(dict(dry_failure=observation), ensure_ascii=False) + '\n')
        except OSError as log_error:
            print(f'診断ログを保存できません。{log_error}', file=sys.stderr)
        hint = '' if isinstance(exc, DryCheckError) else (
            ' 中央USB・駆動CANと各IDの再起動履歴を確認してください。'
        )
        raise DryCheckError(f'{stage}で中断。{exc}{hint}') from exc


def guarded_check(link, log, expected_tag, odom_counts, allocate_boot):
    succeeded = False
    try:
        run_check(link, log, expected_tag, odom_counts, allocate_boot)
        succeeded = True
    finally:
        try:
            try:
                link.bus.on_status = None
                link.on_state = None
                link.stop()
            finally:
                # The idle confirmation is a separate observation after STOP.
                status = link.bus.shutdown(confirm=True)
        except (OSError, RuntimeError, ValueError) as exc:
            warning = f'停止後の中央idle・励磁OFFを確認できません。現地で動力遮断を確認してください。({exc})'
            try:
                log.write(json.dumps(dict(t=time.monotonic(), dry_stop_error=dict(reason=str(exc)))) + '\n')
            except OSError as log_error:
                print(f'停止後の観測ログを保存できません。{log_error}', file=sys.stderr)
            if succeeded:
                raise DryCheckError(warning) from exc
            print(warning, file=sys.stderr)
        else:
            try:
                log.write(json.dumps(dict(t=time.monotonic(), dry_stop_status=status)) + '\n')
            except OSError as exc:
                if succeeded:
                    raise
                print(f'停止後の観測ログを保存できません。{exc}', file=sys.stderr)
    summary = link.bus.decoder.summary()
    if odom_counts:
        print('ODOM diagnostics', {key: summary[key] for key in ('samples', 'sequence_gaps', 'errors')},
              'relay', {key: link.bus.status.get(key) for key in ('dropped', 'overrun_events')})
    print('Applied', {u: link.states[u][1][4] for u in UNITS}, 'pose', summary['samples'],
          'decode_errors', summary['errors'], 'power', status['motor_en'])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('--odom-counts', action='store_true', help='Verify J4/J5/J6 counts are also relayed')
    parser.add_argument('--drive-tag', help='Verify the expected drive build tag on each of the three units')
    args = parser.parse_args(argv)
    if args.drive_tag is not None and (len(args.drive_tag) != 8 or any(
            digit not in '0123456789abcdefABCDEF' for digit in args.drive_tag)):
        parser.error('--drive-tag must be eight hexadecimal digits')
    expected_tag = int(args.drive_tag, 16) if args.drive_tag is not None else None
    log_path = args.root / 'dry.jsonl'
    log_opened = False
    try:
        port = central_port()
        from canable_rc import Link, next_boot

        with log_path.open('w', buffering=1) as log:
            log_opened = True
            try:
                link = Link(str(port), list(UNITS), args.drive_tag or '4b498a81', log,
                            central_v2=True, odom_counts=args.odom_counts)
            except (OSError, RuntimeError, ValueError) as exc:
                raise DryCheckError(f'中央USBを開始できません ({port.name})。{exc}。'
                                    'USB CDCの接続・権限・他プロセスの占有と中央のidleを確認してください。') from exc
            guarded_check(link, log, expected_tag, args.odom_counts, next_boot)
    except (OSError, RuntimeError, ValueError, ImportError) as exc:
        print(f'ドライチェック失敗。{exc}', file=sys.stderr)
        if log_opened:
            print(f'観測ログ {log_path}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
