import datetime
import json
import os
from pathlib import Path
import select
import time

port, = Path('/dev/serial/by-id').glob('*Central_V2*')
fd = os.open(port, os.O_RDONLY | os.O_NONBLOCK | os.O_NOCTTY)
buf = b''
end = time.monotonic() + 5
while time.monotonic() < end:
    if not select.select([fd], [], [], 0.5)[0]:
        continue
    buf += os.read(fd, 8192)
    while b'\n' in buf:
        line, buf = buf.split(b'\n', 1)
        try:
            row = json.loads(line)
        except (ValueError, UnicodeError):
            continue
        if row.get('monitor') == 2:
            timestamp = datetime.datetime.now().astimezone().isoformat()
            with Path('.local/firmware/passive-monitor-status.jsonl').open('a') as f:
                print(json.dumps(dict(timestamp=timestamp, status=row)), file=f)
            print(timestamp, row['port'], row['motor_en'])
            raise SystemExit(0)
raise SystemExit('no fresh periodic status')
