"""Test profiles: one JSON file per test instead of editing code before a run.

A profile (schema dsd-test-profile/1) holds
  args     runner command-line options      {"central_v2_wheel_rpm": 600, "units": [1, 2, 3], "run": true}
  runner   Python runner constants           {"manual_ramp.accel_rpm_s": 400}
  bridge   C++ bridge limits (rc_set_tuning)  {"steer_rate_dps": 480}
  drive    drive G474 RAM overrides (PARAM)   {"steer_accel_ff": 1.0}
  heading_hold / heading_hold_ext            yaw hold gains (all fields together)
Every name has an accepted range; an unknown name or out-of-range value is an
error before any hardware is opened. Safety caps (wheel caps, guards, leases)
are deliberately not tunable here. See docs/software/TEST_PROFILES.md.
"""
import copy
import hashlib
import json
import math
import struct
import time
from pathlib import Path

SCHEMA = 'dsd-test-profile/1'
SECTIONS = {'schema', 'name', 'note', 'drive_tag', 'launcher', 'args', 'runner', 'bridge', 'drive',
            'heading_hold', 'heading_hold_ext', 'pin'}

# name -> (module, class or None, attribute, min, max). Applied with setattr before the run.
RUNNER = {
    'manual_ramp.accel_rpm_s': ('canable_rc', 'ManualWheelRamp', 'ACCEL_RPM_S', 20.0, 2000.0),
    'manual_ramp.decel_rpm_s': ('canable_rc', 'ManualWheelRamp', 'DECEL_RPM_S', 20.0, 4000.0),
    'straight_ramp.accel_rpm_s': ('canable_rc', 'StraightTravelRamp', 'ACCEL_RPM_S', 20.0, 2000.0),
    'start_alignment.tolerance_deg': ('canable_rc', 'StartSteeringAlignment', 'TOLERANCE_DEG', 1.0, 15.0),
    'start_alignment.settle_s': ('canable_rc', 'StartSteeringAlignment', 'SETTLE_S', 0.0, 1.0),
    'drive_mode.slow_rpm': ('canable_rc', 'DriveMode', 'SLOW_RPM', 2.0, 60.0),
    'drive_mode.engage': ('canable_rc', 'DriveMode', 'ENGAGE', 0.1, 0.9),
    'drive_mode.leave_dominance': ('canable_rc', 'DriveMode', 'LEAVE_DOMINANCE', 1.0, 5.0),
    'drive_mode.dwell_s': ('canable_rc', 'DriveMode', 'DWELL_S', 0.0, 1.0),
    'float_profile.brake_stop_lead_m': ('float_profile', None, 'BRAKE_STOP_LEAD_M', 0.0, 0.05),
    'float_profile.brake_lag_comp_s': ('float_profile', None, 'BRAKE_LAG_COMP_S', 0.0, 0.2),
    'float_profile.brake_creep_rpm': ('float_profile', None, 'BRAKE_CREEP_RPM', 0.0, 40.0),
}

# name -> rc_set_tuning id (central_firmware/src/control/canable_rc_bridge.cpp RcTuningId).
BRIDGE = {
    'sync_lead_rpm': 1, 'steer_rate_dps': 2, 'steer_accel_dps2': 3, 'steer_jerk_dps3': 4,
    'wheel_accel_rpm_s': 5, 'steer_tracking_omega': 6, 'steer_substep_s': 7, 'yaw_ratio': 8,
}

# name -> (PARAM id, min, max). Must match firmware/src/control/drive_rc.c (test_tuning checks).
DRIVE = {
    'angle_kp': (1, 0, 10), 'moving_angle_kp': (2, 0, 10),
    'steer_rate_kp': (3, 0, 500), 'steer_rate_ki': (4, 0, 500),
    'steer_accel_ff': (5, 0, 10), 'steer_brake_ff': (6, 0, 10),
    'steer_brake_kp_mult': (7, 1, 4), 'steer_fast_rate_kp_mult': (8, .25, 4),
    'steer_backcalc_gain': (9, 0, 20), 'steer_friction_ff': (10, 0, 1000),
    'steer_max_rpm': (11, 5, 90), 'steer_accel_rpm_s': (12, 10, 480),
    'wheel_accel_rpm_s': (13, 50, 2000), 'drive_integral_limit': (14, 0, 2400),
    'drive_coulomb_ff': (15, 0, 1000), 'drive_coulomb_softsign_rpm': (16, .5, 50),
    'drive_viscous_ff': (17, 0, 20), 'drive_accel_ff': (18, 0, 10),
    'drive_onset_clamp': (19, 0, 2400), 'drive_stuck_ki_mult': (20, 1, 20),
    'drive_kp_low': (21, 0, 500), 'drive_kp_high': (22, 0, 500),
    'drive_ki_low': (23, 0, 500), 'drive_ki_high': (24, 0, 500),
    'drive_gain_blend_rpm': (25, 1, 300), 'drive_backcalc_gain': (26, 0, 20),
}

# Heading hold goes through the shared yaw core, which checks its own envelope.
HOLD = {
    'heading_hold': ('kp', 'ki', 'max_ratio', 'output_tau_s'),
    'heading_hold_ext': ('rate_kr', 'ff_learn_per_s', 'ff_init'),
}

PARAM_MAGIC = 0x314D5250
PARAM_ACK_MAGIC = 0x31415250
PARAM_ACK_ID = 0x440
PARAM_CLEAR = 0xFFFF
PARAM_STATUS = {0: 'ok', 1: 'unknown', 2: 'range', 3: 'busy', 4: 'bad_frame'}

# Pre-PARAM RC bench releases documented in firmware/PROGRESS.md and firmware/releases.
LEGACY_DRIVE_TAGS = frozenset({0x4b498a81, 0xdffe3202, 0xe24689a1, 0x73b11c18, 0xa9ee42c4})


class ProfileError(ValueError):
    pass


def _number(section, name, value, lo=None, hi=None):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ProfileError(f'{section}.{name} must be a finite number')
    if lo is not None and not lo <= value <= hi:
        raise ProfileError(f'{section}.{name}={value} outside [{lo:g}, {hi:g}]')
    return float(value)


def validate(profile, bridge_ranges=None):
    """Raise ProfileError unless profile is a well-formed dsd-test-profile/1."""
    if not isinstance(profile, dict) or profile.get('schema') != SCHEMA:
        raise ProfileError(f'schema must be {SCHEMA}')
    extra = set(profile) - SECTIONS
    if extra:
        raise ProfileError(f'unknown profile sections: {sorted(extra)}')
    if not isinstance(profile.get('name'), str) or not profile['name'].strip():
        raise ProfileError('name is required')
    tag = profile.get('drive_tag')
    if tag is not None and (not isinstance(tag, str) or len(tag) != 8 or
                            any(c not in '0123456789abcdef' for c in tag)):
        raise ProfileError('drive_tag must be 8 lowercase hexadecimal digits')
    for section in ('args', 'runner', 'bridge', 'drive', 'heading_hold', 'heading_hold_ext', 'launcher', 'pin'):
        if not isinstance(profile.get(section, {}), dict):
            raise ProfileError(f'{section} must be an object')
    for name, value in profile.get('runner', {}).items():
        if name not in RUNNER:
            raise ProfileError(f'unknown runner setting {name!r}; known: {", ".join(sorted(RUNNER))}')
        _number('runner', name, value, *RUNNER[name][3:])
    for name, value in profile.get('bridge', {}).items():
        if name not in BRIDGE:
            raise ProfileError(f'unknown bridge setting {name!r}; known: {", ".join(sorted(BRIDGE))}')
        lo, hi = (bridge_ranges or {}).get(name, (None, None))
        _number('bridge', name, value, lo, hi)
    for name, value in profile.get('drive', {}).items():
        if name not in DRIVE:
            raise ProfileError(f'unknown drive setting {name!r}; known: {", ".join(sorted(DRIVE))}')
        _number('drive', name, value, *DRIVE[name][1:])
    for section, fields in HOLD.items():
        values = profile.get(section)
        if values:
            if set(values) != set(fields):
                raise ProfileError(f'{section} needs exactly {", ".join(fields)}')
            for name in fields:
                _number(section, name, values[name])
    args = profile.get('args', {})
    for name, value in args.items():
        if not name.replace('_', '').isalnum() or name.startswith('_'):
            raise ProfileError(f'args.{name} is not an option name')
        if name in ('output', 'profile'):
            raise ProfileError(f'args.{name} is set by the launcher')
        if not (value is None or type(value) in (bool, int, float, str) or
                (isinstance(value, list) and all(type(v) in (int, float, str) for v in value))):
            raise ProfileError(f'args.{name} must be a flag, number, string or list')
    if tag is not None and 'tag' in args and args['tag'] != tag:
        raise ProfileError('args.tag disagrees with drive_tag')
    return profile


def load(path):
    try:
        profile = json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise ProfileError(f'{path}: {exc}') from exc
    return validate(profile)


def _parse_value(text):
    try:
        return json.loads(text)
    except ValueError:
        return text


def with_overrides(profile, assignments):
    """Apply 'section.name=value' (args.units=[1,2,3], drive.steer_accel_ff=1.2) to a copy."""
    result = copy.deepcopy(profile)
    for item in assignments:
        key, sep, text = item.partition('=')
        section, dot, name = key.partition('.')
        if not sep or not dot or not name:
            raise ProfileError(f'--set needs section.name=value, got {item!r}')
        if section in ('name', 'note', 'drive_tag', 'schema'):
            raise ProfileError(f'--set cannot change {section}')
        value = _parse_value(text)
        if section in HOLD:
            result.setdefault(section, {})[name] = value
        elif section in ('args', 'runner', 'bridge', 'drive', 'launcher', 'pin'):
            if value is None:
                result.get(section, {}).pop(name, None)
            else:
                result.setdefault(section, {})[name] = value
        else:
            raise ProfileError(f'unknown section {section!r} in --set')
    return validate(result)


def canonical(profile):
    return json.dumps(profile, sort_keys=True, ensure_ascii=False, separators=(',', ':'))


def sha256(profile):
    return hashlib.sha256(canonical(profile).encode()).hexdigest()


def argv(args):
    """{"central_v2_wheel_rpm": 600, "units": [1,2,3], "run": true} -> ['--central-v2-wheel-rpm', '600', ...]."""
    out = []
    for name, value in args.items():
        option = '--' + name.replace('_', '-')
        if value is None or value is False:
            continue
        if value is True:
            out.append(option)
        elif isinstance(value, list):
            out += [option, *map(str, value)]
        else:
            out += [option, str(value)]
    return out


# ---- runner -----------------------------------------------------------------

def apply_runner(profile, modules):
    """setattr the runner constants; modules maps module name -> module object.

    Returns {name: [old, new]} for the log.
    """
    changed = {}
    for name, value in profile.get('runner', {}).items():
        module, owner, attr, _lo, _hi = RUNNER[name]
        target = modules[module] if owner is None else getattr(modules[module], owner)
        old = getattr(target, attr)
        setattr(target, attr, float(value))
        changed[name] = [old, float(value)]
    return changed


def apply_heading_hold(profile, yaw_feedback):
    applied = {}
    hold = profile.get('heading_hold')
    if hold:
        yaw_feedback.set_hold(hold['kp'], hold['ki'], hold['max_ratio'], hold['output_tau_s'])
        applied['heading_hold'] = hold
    ext = profile.get('heading_hold_ext')
    if ext:
        yaw_feedback.set_hold_ext(ext['rate_kr'], ext['ff_learn_per_s'], ext['ff_init'])
        applied['heading_hold_ext'] = ext
    return applied


# ---- C++ bridge -------------------------------------------------------------

def apply_bridge(profile, bridge):
    """Set bridge limits; returns every tunable's effective value (defaults included)."""
    for name, value in profile.get('bridge', {}).items():
        if not bridge.set_tuning(BRIDGE[name], value):
            raise ProfileError(f'bridge refused {name}={value}')
    return bridge.tuning_snapshot(BRIDGE)


# ---- drive PARAM frames -----------------------------------------------------

def f32(value):
    return struct.unpack('<f', struct.pack('<f', value))[0]


def drive_overrides(profile):
    """{param id: float32 value} as the node will store them."""
    return {DRIVE[name][0]: f32(value) for name, value in profile.get('drive', {}).items()}


def drive_digest(overrides):
    """FNV-1a 32 over (id u16, value f32) ascending; equals drive_rc_param_digest()."""
    h = 2166136261
    for ident in sorted(overrides):
        for byte in struct.pack('<Hf', ident, overrides[ident]):
            h = ((h ^ byte) * 16777619) & 0xFFFFFFFF
    return h


def param_frame(node_boot, sequence, ident, value=0.0):
    return struct.pack('<QIHHfIII', node_boot, sequence, ident, 0, value, 0, 0, PARAM_MAGIC)


def parse_param_ack(data):
    if len(data) != 32:
        return None
    boot, seq, ident, status, count, value, digest, tag, magic = struct.unpack('<QIHBBfIII', data)
    if magic != PARAM_ACK_MAGIC:
        return None
    return dict(node_boot=boot, sequence=seq, id=ident, status=status, count=count, value=value,
                digest=digest, build_tag=f'{tag:08x}')


class DriveParamError(RuntimeError):
    pass


def apply_drive(link, units, profile, *, sequence_start=None, wait_s=0.08, retries=4, busy_wait_s=3.0,
                clock=time.monotonic):
    """Clear then write the profile's drive overrides on every unit and verify the digest.

    Only known pre-PARAM builds may proceed without acknowledgements, and only
    without overrides and with HELLO matching the expected boot and build.
    Returns {unit: ack summary} or {unit: None} for a verified legacy image.
    """
    overrides = drive_overrides(profile)
    expected = drive_digest(overrides)
    sequence = sequence_start if sequence_start is not None else (int(clock() * 1000) & 0x7FFFFFFF) or 1
    tag = getattr(link, 'tag', None)
    result = {}

    def known_legacy(unit):
        return (tag in LEGACY_DRIVE_TAGS and
                getattr(link, 'hello', {}).get(unit) == (link.boots[unit], tag, 2, 1))

    def exchange(unit, ident, value=0.0):
        nonlocal sequence
        boot = link.boots[unit]
        check_legacy = ident == PARAM_CLEAR and tag in LEGACY_DRIVE_TAGS
        if check_legacy and known_legacy(unit):
            return None
        def matching_ack():
            return _matching(link, unit, boot, tag, sequence, ident)

        def ready():
            return matching_ack() or (check_legacy and known_legacy(unit))

        busy_until = clock() + busy_wait_s
        while True:
            sequence += 1
            ack = None
            for _attempt in range(retries):
                link.send(0x410 + unit, param_frame(boot, sequence, ident, value))
                end = clock() + wait_s
                while ack is None and clock() < end:
                    link.poll(.002, ready)
                    ack = matching_ack()
                    if ack is None and check_legacy and known_legacy(unit):
                        return None
                if ack is not None:
                    break
            if ack is None:
                return None
            if ack['status'] == 3 and clock() < busy_until:  # previous session still prepared
                link.poll(.1)
                continue
            if ack['status'] != 0:
                raise DriveParamError(f'ID{unit} refused PARAM {ident}={value}: {PARAM_STATUS.get(ack["status"])}')
            return ack

    for unit in units:
        if unit not in link.boots:
            raise DriveParamError(f'ID{unit} STATE not received; cannot address PARAM')
        ack = exchange(unit, PARAM_CLEAR)
        if ack is None:
            if known_legacy(unit):
                if overrides:
                    raise DriveParamError(f'ID{unit} drive image lacks runtime tuning')
                result[unit] = None
                continue
            raise DriveParamError(f'ID{unit} PARAM clear not acknowledged; legacy build not verified')
        for ident, value in sorted(overrides.items()):
            if exchange(unit, ident, value) is None:
                raise DriveParamError(f'ID{unit} PARAM {ident} not acknowledged')
        ack = exchange(unit, 0)
        if ack is None or ack['digest'] != expected or ack['count'] != len(overrides):
            node = 'no answer' if ack is None else f'{ack["digest"]:08x}/{ack["count"]}'
            raise DriveParamError(f'ID{unit} override digest mismatch: node {node}, '
                                  f'expected {expected:08x}/{len(overrides)}')
        result[unit] = dict(digest=f'{ack["digest"]:08x}', count=ack['count'], build_tag=ack['build_tag'])
    return result


def _matching(link, unit, boot, tag, seq, ident):
    ack = link.param_acks.get(unit)
    if (ack and (ack['node_boot'], ack['sequence'], ack['id']) == (boot, seq, ident)
            and (tag is None or ack['build_tag'] == f'{tag:08x}')):
        return ack
    return None
