#!/usr/bin/env python3
"""Offline ask/tell and independent A/B validation for supervised straight trials."""

import argparse
import fcntl
import hashlib
import json
import math
import statistics
import re
from pathlib import Path

import optuna
from optuna.trial import TrialState

from auto_loop_report import trial_rows
from auto_straight import Limits, load_plan

OBJECTIVE = 'straight-lidar-yaw-and-lateral-v1'
TUNABLE = {'kp': (0., 4.), 'ki': (0., 2.)}
NORMAL_END = 'automatic plan completed'
NON_REGRESSION = {'lidar_lateral_mm', 'hold_err95_deg', 'steer_rate_std_max', 'wheel_ripple_std_max'}


def read(path):
    return json.loads(Path(path).read_text())


def write(path, data):
    with Path(path).open('x') as stream:
        json.dump(data, stream, indent=2, allow_nan=False)
        stream.write('\n')


def config(path):
    data = read(path)
    if data['control_sha256'] == '0' * 64 or not re.fullmatch('[0-9a-f]{64}', data['control_sha256']) or not re.fullmatch('[0-9a-f]{8}', data['drive_tag']):
        raise ValueError('record the actual control SHA-256 and drive build tag')
    if not 3 <= data.get('leg_timeout_margin_s', 3.) <= 6:
        raise ValueError('fix the leg timeout margin for this study')
    if not .2 <= data['front_stop_m'] <= 2:
        raise ValueError('fix the front clearance guard for this study')
    if not data['condition_id'] or not data['controller_revision']:
        raise ValueError('record a condition_id and controller_revision')
    if (not isinstance(data['review_every'], int) or not 3 <= data['review_every'] <= 20
            or not isinstance(data['seed'], int) or data['seed'] < 0):
        raise ValueError('review_every must be 3–20 and seed must be a nonnegative integer')
    margins = data['non_regression']
    if set(margins) != NON_REGRESSION or any(not math.isfinite(v) or v < 0 for v in margins.values()):
        raise ValueError('predeclare non-regression margins for lateral, heading, steering and wheel ripple')
    baseline, bounds = data['baseline'], data['bounds']
    if not bounds or bounds.keys() - TUNABLE.keys():
        raise ValueError('only kp and ki are tunable')
    for key, (low, high) in bounds.items():
        lo, hi = TUNABLE[key]
        if not lo <= low <= baseline['hold'][key] <= high <= hi or low == high:
            raise ValueError(f'invalid search bounds or baseline for {key}')
    for key, lo, hi in [('baseline_repeats', 5, 8), ('baseline_interval', 3, 6), ('holdout_pairs', 3, 5)]:
        if not isinstance(data[key], int) or not lo <= data[key] <= hi:
            raise ValueError(f'{key} must be in [{lo}, {hi}]')
    if not math.isfinite(data['min_validation_improvement']) or data['min_validation_improvement'] <= 0:
        raise ValueError('set a positive validation improvement threshold before collecting data')
    if (not 5 <= baseline['wheel_rpm'] <= 40 or not .3 <= baseline['leg_m'] <= 1.5
            or not 0 < baseline['hold']['max_ratio'] <= .2 or not .02 <= baseline['hold']['tau_s'] <= 1):
        raise ValueError('baseline outside the straight-trial parameter limits')
    if set(baseline['hold']) != {'kp', 'ki', 'max_ratio', 'tau_s'}:
        raise ValueError('baseline must specify exactly the four PI settings')
    for key, (lo, hi) in TUNABLE.items():
        if not lo <= baseline['hold'][key] <= hi:
            raise ValueError(f'invalid baseline for {key}')
    return data


def fingerprint(data):
    return hashlib.sha256(json.dumps([OBJECTIVE, data], sort_keys=True, allow_nan=False).encode()).hexdigest()


def plan_trial(base, name, params):
    return dict(base, name=name, hold=dict(base['hold'], **params))


def same_trial(row, planned):
    return (row['name'] == planned['name'] and row['wheel_rpm'] == planned['wheel_rpm']
            and math.isclose(row['leg_m'], planned['leg_m'], abs_tol=1e-4)
            and row['hold'] == planned['hold']
            and row['lateral_kp_deg_per_m'] == planned.get('lateral_kp_deg_per_m', 0.))


def score(row):
    if row['flags'] or len(row['legs']) != 2 or row['score'] is None:
        return None
    for leg in row['legs']:
        required = NON_REGRESSION | {'lidar_dyaw_deg', 'lidar_d_range_mm'}
        if not leg['drive_metrics_complete'] or any(leg[k] is None or not math.isfinite(leg[k]) for k in required):
            return None
        if (abs(leg['lidar_lateral_mm']) >= 90 or leg['lidar_d_range_mm'] >= 90
                or leg['odom_cross_track_peak_mm'] is None or not math.isfinite(leg['odom_cross_track_peak_mm'])
                or leg['odom_cross_track_peak_mm'] >= 80):
            return None
    return row['score'] if math.isfinite(row['score']) else None


def dataset_digest(path):
    return read(Path(path) / 'manifest.json')['source']['sha256']


def plan_for(cfg, items, condition):
    return dict(dwell_s=3., trials=items, condition_id=condition, study=fingerprint(cfg))


def normal_finish(stops):
    return bool(stops and stops[-1].get('reason') == NORMAL_END)


def rows_for(rundir, cfg, expected_plan):
    rows, stops = trial_rows(rundir)
    events = [json.loads(line) for line in (Path(rundir) / 'events.jsonl').read_text().splitlines()]
    start = [e for e in events if e.get('event') == 'auto_plan']
    if (len(start) != 1 or start[0].get('plan') != expected_plan
            or start[0].get('control_sha256') != cfg['control_sha256']
            or start[0].get('drive_tag') != cfg['drive_tag']
            or start[0].get('front_stop_m') != cfg['front_stop_m']
            or start[0].get('leg_timeout_margin_s', 3.) != cfg.get('leg_timeout_margin_s', 3.)
            or start[0].get('wheel_cap_rpm') != cfg['baseline']['wheel_rpm']):
        raise ValueError('run provenance differs from the fixed plan, controller, build tag, or guard')
    legs = [e.get('leg') for e in events if e.get('event') == 'auto_leg_end']
    good = (normal_finish(stops) and legs == ['out', 'back'] * len(rows)
            and not any(e.get('event') == 'auto_leg_interrupted' for e in events))
    return rows, good


def checkpoint(trials, every):
    finished = [t for t in trials if t.state.is_finished()]
    incident = max((t.number + 1 for t in finished if t.state == TrialState.FAIL), default=0)
    return max(incident, len(finished) // every * every)


def baseline_stats(study, cfg):
    baselines = [t for t in study.trials if t.state == TrialState.COMPLETE and t.user_attrs.get('baseline')]
    initial = [t.value for t in baselines[:cfg['baseline_repeats']]]
    center = statistics.median(initial) if initial else None
    mad = statistics.median(abs(v - center) for v in initial) if initial else None
    return baselines, center, mad


def order_pairs(cfg):
    first = cfg['seed'] % 2
    for i in range(cfg['holdout_pairs']):
        yield ('baseline', 'candidate') if (i + first) % 2 == 0 else ('candidate', 'baseline')


def require_review(study, cfg):
    cut = checkpoint(study.trials, cfg['review_every'])
    cut = max(cut, study.user_attrs.get('baseline_drift_cut', 0))
    review = study.user_attrs.get('review', {})
    if cut and review.get('cut') != cut:
        raise ValueError(f'checkpoint {cut}: generate and complete an independent review first')
    return review.get('decision', 'continue')


def propose(study, cfg, out):
    if out.exists():
        raise FileExistsError(out)
    if any(t.state == TrialState.RUNNING for t in study.trials):
        raise ValueError('record or void the pending trial first')
    if require_review(study, cfg) != 'continue':
        raise ValueError('review decision requires validation or redesign')
    baselines, _, _ = baseline_stats(study, cfg)
    last = baselines[-1].number if baselines else -1
    check_baseline = (len(baselines) < cfg['baseline_repeats']
                      or sum(t.number > last and t.state == TrialState.COMPLETE
                             for t in study.trials) >= cfg['baseline_interval'])
    if check_baseline:
        study.enqueue_trial({k: cfg['baseline']['hold'][k] for k in cfg['bounds']})
    trial = study.ask()
    try:
        trial.set_user_attr('baseline', check_baseline)
        params = {k: trial.suggest_float(k, *limits) for k, limits in cfg['bounds'].items()}
        item = plan_trial(cfg['baseline'], f'tpe-{trial.number:04d}', params)
        trial.set_user_attr('plan', item)
        write(out, plan_for(cfg, [item], cfg['condition_id']))
        load_plan(out, Limits(.6, cfg['baseline']['wheel_rpm']))
    except Exception:
        study.tell(trial, state=TrialState.FAIL)
        raise
    return trial.number


def record(study, cfg, number, path):
    trial = next((t for t in study.trials if t.number == number and t.state == TrialState.RUNNING), None)
    if trial is None:
        raise ValueError('trial is not pending')
    rows, completed = rows_for(path, cfg, plan_for(cfg, [trial.user_attrs['plan']], cfg['condition_id']))
    if len(rows) > 1 or (rows and not same_trial(rows[0], trial.user_attrs['plan'])):
        raise ValueError('run does not match the generated single-trial plan')
    evidence = dataset_digest(path)
    if any(value.get('sha256') == evidence for key, value in study.user_attrs.items()
           if key.startswith('evidence_')):
        raise ValueError('run already recorded')
    # ask/tell does not expose a Trial for a reopened study. Persist the
    # evidence in study attributes before atomically changing trial state.
    study.set_user_attr(f'evidence_{number}', dict(sha256=evidence, row=rows[0] if rows else None, normal_end=completed))
    quality = score(rows[0]) if completed and rows else None
    if quality is None:
        study.tell(number, state=TrialState.FAIL)
    else:
        study.tell(number, quality)
        baselines, center, mad = baseline_stats(study, cfg)
        if (trial.user_attrs.get('baseline') and len(baselines) > cfg['baseline_repeats']
                and abs(quality - center) > max(cfg['min_validation_improvement'], 3 * 1.4826 * mad)):
            study.set_user_attr('baseline_drift_cut', number + 1)
    return quality


def review_packet(study, cfg):
    return dict(condition=cfg['condition_id'], controller=cfg['controller_revision'],
                objective=OBJECTIVE, study=fingerprint(cfg),
                cut=max(checkpoint(study.trials, cfg['review_every']), study.user_attrs.get('baseline_drift_cut', 0)),
                baseline_drift_cut=study.user_attrs.get('baseline_drift_cut'),
                trials=[dict(number=t.number, state=t.state.name, score=t.value, params=t.params,
                             baseline=t.user_attrs.get('baseline'),
                             evidence=study.user_attrs.get(f'evidence_{t.number}'))
                        for t in study.trials],
                ask=['Are error sources repeatable across both directions?',
                     'Do saturation, onset delay, drift, or wheel/steering oscillation suggest a structural defect?',
                     'Compare feasible trials and baseline repeat spread. Propose continue, validate, or redesign.'])


def validation_plan(study, cfg, condition, out):
    if condition == cfg['condition_id'] or not condition:
        raise ValueError('holdout must name an independent run condition')
    if require_review(study, cfg) != 'validate':
        raise ValueError('checkpoint review must select validate')
    if study.user_attrs.get('holdout'):
        raise ValueError('a holdout has already been frozen for this study')
    candidates = [t for t in study.trials if t.state == TrialState.COMPLETE and not t.user_attrs.get('baseline')]
    if not candidates:
        raise ValueError('no completed exploration candidate to validate')
    best = min(candidates, key=lambda t: t.value)
    trials = [plan_trial(cfg['baseline'], f'holdout-{kind}-{i}', best.params if kind == 'candidate' else {})
              for i, order in enumerate(order_pairs(cfg)) for kind in order]
    plan = dict(plan_for(cfg, trials, condition), candidate_trial=best.number)
    write(out, plan)
    study.set_user_attr('holdout', plan)


def compare(study, cfg, plan_path, rundir):
    plan = read(plan_path)
    if (require_review(study, cfg) != 'validate' or plan != study.user_attrs.get('holdout')
            or study.user_attrs.get('holdout_result')):
        raise ValueError('expected the unconsumed holdout frozen by this study')
    evidence = dataset_digest(rundir)
    if any(value.get('sha256') == evidence for key, value in study.user_attrs.items()
           if key.startswith('evidence_')):
        raise ValueError('holdout source was used for exploration')
    candidate = next((t for t in study.trials if t.number == plan['candidate_trial']
                      and t.state == TrialState.COMPLETE), None)
    if candidate is None:
        raise ValueError('validation candidate is missing')
    expected = [plan_trial(cfg['baseline'], f'holdout-{kind}-{i}', candidate.params if kind == 'candidate' else {})
                for i, order in enumerate(order_pairs(cfg)) for kind in order]
    if plan['trials'] != expected:
        raise ValueError('validation plan differs from the frozen A/B schedule')
    rows, complete = rows_for(rundir, cfg, plan)
    measured = [score(row) for row in rows]
    if (not complete or len(rows) != len(expected) or any(v is None for v in measured)
            or not all(same_trial(row, trial) for row, trial in zip(rows, expected))):
        raise ValueError('need all planned comparable holdout runs with LiDAR evidence and normal completion')
    improvements = []
    regressions = []
    for index in range(0, len(rows), 2):
        baseline, challenger = (index, index + 1) if 'baseline' in rows[index]['name'] else (index + 1, index)
        improvements.append(measured[baseline] - measured[challenger])
        for metric, margin in cfg['non_regression'].items():
            a, b = (max(abs(leg[metric]) for leg in rows[i]['legs']) for i in (baseline, challenger))
            if b - a > margin:
                regressions.append(dict(pair=index // 2, metric=metric, increase=b-a, margin=margin))
    _, _, mad = baseline_stats(study, cfg)
    threshold = max(cfg['min_validation_improvement'], 2 * 1.4826 * mad)
    result = dict(candidate_trial=candidate.number, pairs=improvements, source_sha256=evidence,
                median_improvement=statistics.median(improvements), regressions=regressions, threshold=threshold,
                passes=not regressions and statistics.median(improvements) >= threshold
                and all(d > 0 for d in improvements))
    study.set_user_attr('holdout_result', result)
    return result


def digest_packet(packet):
    return hashlib.sha256(json.dumps(packet, sort_keys=True, allow_nan=False).encode()).hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('config', type=Path)
    p.add_argument('db', type=Path)
    cmd = p.add_subparsers(dest='command', required=True)
    cmd.add_parser('propose').add_argument('output', type=Path)
    tell = cmd.add_parser('record')
    tell.add_argument('trial', type=int)
    tell.add_argument('run', type=Path)
    void = cmd.add_parser('void')
    void.add_argument('trial', type=int)
    void.add_argument('reason')
    cmd.add_parser('review').add_argument('output', type=Path)
    cmd.add_parser('ack').add_argument('review_file', type=Path)
    validation = cmd.add_parser('validation-plan')
    validation.add_argument('condition_id')
    validation.add_argument('output', type=Path)
    comparison = cmd.add_parser('compare')
    comparison.add_argument('plan', type=Path)
    comparison.add_argument('run', type=Path)
    args = p.parse_args()
    try:
        cfg = config(args.config)
        with args.db.with_suffix(args.db.suffix + '.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            study = optuna.create_study(storage=f'sqlite:///{args.db.resolve()}', direction='minimize',
                                        study_name='straight-trial', load_if_exists=True)
            key = fingerprint(cfg)
            if study.user_attrs.get('config_hash', key) != key:
                raise ValueError('configuration changed; use a new database')
            study.set_user_attr('config_hash', key)
            study.sampler = optuna.samplers.TPESampler(seed=cfg['seed'] + len(study.trials), n_startup_trials=4)
            match args.command:
                case 'propose':
                    print(f'trial {propose(study, cfg, args.output)}')
                case 'record':
                    print(record(study, cfg, args.trial, args.run))
                case 'void':
                    trial = next((t for t in study.trials if t.number == args.trial and t.state == TrialState.RUNNING), None)
                    if trial is None or not args.reason.strip():
                        raise ValueError('a pending trial and a nonempty void reason are required')
                    study.set_user_attr(f'evidence_{args.trial}', dict(void=args.reason))
                    study.tell(args.trial, state=TrialState.FAIL)
                case 'review':
                    packet = review_packet(study, cfg)
                    write(args.output, dict(packet, packet_sha256=digest_packet(packet)))
                case 'ack':
                    result = read(args.review_file)
                    packet = review_packet(study, cfg)
                    cut = packet['cut']
                    if (not cut or study.user_attrs.get('review', {}).get('cut') == cut or result['study'] != key or result['cut'] != cut
                            or result['packet_sha256'] != digest_packet(packet)
                            or result['decision'] not in ('continue', 'validate', 'redesign')
                            or not result['reviewer'].strip() or not result['findings']
                            or (result.get('controller_defect') and result['decision'] != 'redesign')):
                        raise ValueError('review must match the current checkpoint and contain findings')
                    study.set_user_attr('review', result)
                case 'validation-plan':
                    validation_plan(study, cfg, args.condition_id, args.output)
                case 'compare':
                    print(json.dumps(compare(study, cfg, args.plan, args.run), indent=2))
    except (OSError, ValueError, KeyError) as exc:
        p.exit(1, f'{exc}\n')


if __name__ == '__main__':
    main()
