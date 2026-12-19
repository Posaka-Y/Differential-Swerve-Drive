import random
import struct
import subprocess
import sys

from tools.fullrate.decode import Stream

rng=random.Random(42)
for part in range(5):
    rows=[struct.pack('<6h2H',*(rng.randrange(-32768,32768) for _ in range(6)),
                      rng.randrange(8192),rng.randrange(8192)) if i%10<5 else bytes(16)
          for i in range(2000+part)]
    output=subprocess.check_output([sys.argv[1]],input=b''.join(rows))
    s=Stream()
    while output:
        tail,n=output[:2]
        s.accept(tail,output[2:n+2],0)
        output=output[n+2:]
    assert s.result()['continuous'] and s.splits>=200
    for i,r in enumerate(s.rows):
        assert r[0]==(0xfffffff0+i)&0xffffffff and r[1]==i-i%5
        assert r[4:7]==(i%2,i&1,(i>>1)&1)
        assert struct.pack('<6h2H',*r[7:])==rows[i]
print('roundtrip OK')
