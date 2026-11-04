"""Export one completed or interrupted capture without opening hardware."""
import argparse,json
from drive_dataset import export_episode
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--log',required=True);p.add_argument('--output',required=True);p.add_argument('--release')
p.add_argument('--condition',default='lifted unit; periodic catching repaired')
a=p.parse_args();m=export_episode(a.log,a.output,a.release,a.condition)
print(json.dumps({k:m[k] for k in ('source_mode','capture_status','rows','active_rows','quality')},indent=2))
