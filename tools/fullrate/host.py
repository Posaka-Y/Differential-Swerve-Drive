"""Change only the telemetry opt-in on a private copy of the verified roundtrip node."""
from pathlib import Path
import hashlib
import sys

p=Path(sys.argv[1])/'dsd_ros2/roundtrip_node.py'
if hashlib.sha256(p.read_bytes()).hexdigest() not in {
    'fb5dbe8279ff3f9c72ca4953b0951317b1475447ef672dd2a7148181da84d56b',
    'c1e6ef1eeb76e23fb4e972c4f2499f3043299dde272226737c7d3a234ebb0e1b',
}:
    raise ValueError('unexpected roundtrip source')
s=p.read_text()
assert s.count('self.send(STARTS,')==1
p.write_text(s.replace('self.send(STARTS,','self.send(0x19,'))
bridge=p.with_name('central_bridge_node.py')
if hashlib.sha256(bridge.read_bytes()).hexdigest()!='6ea42ca949b87a9ca68ea40ba4078a07167d44081032999200ff2f2fc5b3a7d4':
    raise ValueError('unexpected bridge')
old='            elif kind not in (link.HELLO, link.TIME_SYNC, link.POLARITY_SET, link.TELEOP_INPUT, ENABLE, STARTS):'
b=bridge.read_text()
assert b.count(old)==1
bridge.write_text(b.replace(old,'''            elif kind == 0x19:
                if not self.valid or data != __import__("struct").pack("<QQ",self.boot,self.epoch+1):
                    raise ValueError("bad full-rate trace request")
'''+old))
