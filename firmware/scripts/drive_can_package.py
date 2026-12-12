"""Fixed layout for the G474RE drive maintenance candidate (dual-bank, normal mapping)."""
import hashlib
import json
import struct
from pathlib import Path

BASE = 0x08000000
APP = 0x08040000
META = 0x0807E000
FLASH_BYTES = 512 * 1024
MAX_APP = 64 * 1024
PAGE = 2048
MARKER = b'DSD-G474RE-RC-V1'
LOADER = 'drive_boot_g474.bin'
IMAGE = 'drive_rc_g474.bin'
PROFILE = 'drive-custom-g474re-dual-bank-can-maintenance-v1'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def check_vectors(data, base):
    stack, reset = struct.unpack_from('<II', data)
    if stack != 0x20018000 or not reset & 1 or not base <= (reset & ~1) < base + len(data):
        raise ValueError('image stack or reset vector does not match its slot')


def check_app(data):
    if not 0x212 <= len(data) <= MAX_APP or data[0x200:0x210] != MARKER:
        raise ValueError('not a relocated G474RE drive application')
    check_vectors(data, APP)
    if struct.unpack_from("<I", data, 4)[0] < APP + 0x211:
        raise ValueError("reset vector overlaps the maintenance header")


def load(folder):
    folder = Path(folder)
    manifest = json.loads((folder / 'manifest.json').read_text())
    if manifest.get('hardware_profile') != PROFILE:
        raise ValueError('incompatible release hardware profile')
    loader, app = ((folder / 'artifacts' / name).read_bytes() for name in (LOADER, IMAGE))
    for name, data in ((LOADER, loader), (IMAGE, app)):
        info = manifest['artifacts']['artifacts/' + name]
        if len(data) != info['bytes'] or digest(data) != info['sha256']:
            raise ValueError(f'{name} failed release length or SHA-256 check')
    if not 8 <= len(loader) <= 32 * 1024:
        raise ValueError('invalid loader size')
    check_vectors(loader, BASE)
    check_app(app)
    tag = manifest['embedded_build_tag']
    if len(tag) != 8 or any(x not in '0123456789abcdef' for x in tag):
        raise ValueError('invalid application tag')
    return loader, app, int(tag, 16)
