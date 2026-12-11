#!/usr/bin/env python3
"""Compressed run logs (docs/software/RUN_LOG_FORMAT.md, "Compressed logs").

Writers: open_writer("manual.jsonl.zst") gives a text file whose bytes are a
zstd stream. Blocks are flushed at most once per second, so a killed runner
loses at most the last second; a truncated tail is ignored on read.

Readers: open_text("run/manual.jsonl") opens manual.jsonl, or else
manual.jsonl.zst / manual.jsonl.gz, so existing analysis keeps its file names.

  python3 logio.py cat <file>                    decompress to stdout
  python3 logio.py compress <file|dir>... [--remove] [--level N]
      .jsonl/.log -> .zst, verified by decompressing before --remove deletes.
"""
import argparse
import gzip
import hashlib
import io
import sys
import time
from pathlib import Path

COMPRESSED = ('.zst', '.gz')
DEFAULT_LEVEL = 3
FLUSH_INTERVAL_S = 1.0


def _zstd():
    try:
        import zstandard
    except ImportError as exc:  # The runner checks this before any hardware opens.
        raise RuntimeError('zstd logs need the "zstandard" package: .venv/bin/pip install zstandard') from exc
    return zstandard


def available():
    try:
        _zstd()
    except RuntimeError:
        return False
    return True


def resolve(path):
    """The existing file for path, preferring the plain name, then .zst, then .gz."""
    path = Path(path)
    if path.exists() or path.suffix in COMPRESSED:
        return path
    for suffix in COMPRESSED:
        candidate = path.with_name(path.name + suffix)
        if candidate.exists():
            return candidate
    return path


def exists(path):
    return resolve(path).exists()


def logical_name(path):
    """manual.jsonl.zst -> manual.jsonl."""
    path = Path(path)
    return path.stem if path.suffix in COMPRESSED else path.name


class _TolerantReader(io.RawIOBase):
    """zstd stream reader that ends cleanly at a truncated final block."""

    def __init__(self, raw):
        self.raw = raw
        self.reader = _zstd().ZstdDecompressor().stream_reader(raw, read_across_frames=True)
        self.truncated = False

    def readable(self):
        return True

    def readinto(self, buffer):
        if self.truncated:
            return 0
        try:
            data = self.reader.read(len(buffer))
        except _zstd().ZstdError:
            self.truncated = True
            return 0
        buffer[:len(data)] = data
        return len(data)

    def close(self):
        try:
            self.reader.close()
        finally:
            self.raw.close()
            super().close()


def open_binary(path):
    path = resolve(path)
    if path.suffix == '.zst':
        return io.BufferedReader(_TolerantReader(path.open('rb')))
    if path.suffix == '.gz':
        return gzip.open(path, 'rb')
    return path.open('rb')


def open_text(path, encoding='utf-8', newline=None):
    path = resolve(path)
    if path.suffix in COMPRESSED:
        return io.TextIOWrapper(open_binary(path), encoding=encoding, newline=newline)
    return path.open(encoding=encoding, newline=newline)


def read_text(path, encoding='utf-8'):
    with open_text(path, encoding=encoding) as stream:
        return stream.read()


class _ZstdTextWriter:
    """Text writer over a zstd stream; flush() emits a block at most every second."""

    periodic_flush = True  # rc_timing.AsyncWriter flushes after every batch

    def __init__(self, path, mode, level):
        zstd = _zstd()
        self._file = Path(path).open(mode + 'b')
        self._writer = zstd.ZstdCompressor(level=level).stream_writer(self._file, closefd=False)
        self._flush_block = zstd.FLUSH_BLOCK
        self._flush_frame = zstd.FLUSH_FRAME
        self._flushed_at = time.monotonic()
        self.closed = False

    def write(self, text):
        self._writer.write(text.encode('utf-8'))
        return len(text)

    def flush(self, force=False):
        now = time.monotonic()
        if force or now - self._flushed_at >= FLUSH_INTERVAL_S:
            self._writer.flush(self._flush_block)
            self._file.flush()
            self._flushed_at = now

    def fileno(self):
        return self._file.fileno()

    def close(self):
        if self.closed:
            return
        try:
            self._writer.flush(self._flush_frame)
            self._writer.close()
            self._file.flush()
        finally:
            self._file.close()
            self.closed = True

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.close()


def open_writer(path, mode='x', level=DEFAULT_LEVEL):
    """Text writer; .zst compresses, .gz gzips, anything else is plain text."""
    path = Path(path)
    if mode not in ('x', 'w', 'a'):
        raise ValueError('mode must be x, w or a')
    if path.suffix == '.zst':
        return _ZstdTextWriter(path, mode, level)
    if path.suffix == '.gz':
        return gzip.open(path, mode + 't', encoding='utf-8')
    return path.open(mode, encoding='utf-8')


def sha256(path):
    """SHA-256 of the decompressed content, so a compressed copy keeps its identity."""
    digest = hashlib.sha256()
    with open_binary(path) as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b''):
            digest.update(chunk)
    return digest.hexdigest()


def compress_file(src, level=DEFAULT_LEVEL, remove=False):
    src = Path(src)
    dst = src.with_name(src.name + '.zst')
    if dst.exists():
        raise FileExistsError(dst)
    zstd = _zstd()
    with src.open('rb') as fin, dst.open('xb') as fout:
        zstd.ZstdCompressor(level=level, threads=-1).copy_stream(fin, fout)
    if sha256(src) != sha256(dst):
        dst.unlink()
        raise RuntimeError(f'{dst}: decompressed content differs; original kept')
    if remove:
        src.unlink()
    return dst


def _targets(paths):
    for path in map(Path, paths):
        if path.is_dir():
            yield from sorted(p for p in path.rglob('*') if p.is_file() and p.suffix in ('.jsonl', '.log'))
        else:
            yield path


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    cat = sub.add_parser('cat')
    cat.add_argument('path')
    comp = sub.add_parser('compress')
    comp.add_argument('paths', nargs='+')
    comp.add_argument('--remove', action='store_true', help='delete each original after a verified copy')
    comp.add_argument('--level', type=int, default=19)
    args = parser.parse_args(argv)
    if args.command == 'cat':
        with open_binary(args.path) as stream:
            for chunk in iter(lambda: stream.read(1 << 16), b''):
                sys.stdout.buffer.write(chunk)
        return 0
    before = after = 0
    for src in _targets(args.paths):
        size = src.stat().st_size
        try:
            dst = compress_file(src, args.level, args.remove)
        except FileExistsError as exc:
            print(f'skip {src}: {exc} exists', file=sys.stderr)
            continue
        before += size
        after += dst.stat().st_size
        print(f'{src} {size} -> {dst.stat().st_size} B')
    if before:
        print(f'total {before} -> {after} B ({after / before:.1%})')
    return 0


if __name__ == '__main__':
    sys.exit(main())
