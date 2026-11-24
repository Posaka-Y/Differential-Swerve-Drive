import csv
import json
import math

import pytest

from motion_primitives import Sample
from trajectory_evaluate import main
from trajectory_reference_evaluate import load_reference


def test_reference_cli_handles_reset_and_guard(tmp_path):
    drive = tmp_path/'drive.jsonl'
    csv_path = tmp_path/'reference.csv'
    poses = [(10, 1, 170), (10.04, 1, -175), (10.08, 2, -160)]
    drive.write_text('\n'.join(json.dumps(dict(odom_rec=dict(
        id='0x304', received_monotonic_s=t, frame_epoch=epoch, config_revision=1, boot=1,
        value=dict(x_mm=200, y_mm=-300, yaw_deg=yaw, validity=7))))
        for t, epoch, yaw in poses))
    with csv_path.open('w') as stream:
        writer = csv.writer(stream)
        writer.writerow(Sample._fields)
        for i in range(4):
            writer.writerow((i*.04, 0, 0, math.radians(i*15), 0, 0, 1 if i in (1, 2) else 0))
    output = tmp_path/'report.json'
    assert main(['reference', str(drive), str(csv_path), '--start-host-s', '10',
                 '--stop-host-s', '10.08', '--output', str(output)]) == 0
    report = json.loads(output.read_text())
    rows = report['f405']['samples']
    assert len(rows) == 3
    assert rows[1]['error'] == pytest.approx(dict(x_mm=0, y_mm=0, heading_deg=0))
    assert rows[2]['error'] is None
    assert report['f405']['endpoint'] is None
    assert report['amcl_comparison']['valid_count'] == 0


def test_csv_rejects_duplicate_time(tmp_path):
    path = tmp_path/'bad.csv'
    path.write_text(','.join(Sample._fields)+'\n'+'0,0,0,0,0,0,0\n'*2)
    with pytest.raises(ValueError, match='strictly'):
        load_reference(path)
