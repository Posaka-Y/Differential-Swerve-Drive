"""Run identical wrap, one failure, boundary and recovery vectors on C, C++ and Python."""
import subprocess
import tempfile
import unittest
from pathlib import Path

from tools.comm_loss import LIMITS, Watch, OK, BRAKE, STOP


class LossTable(unittest.TestCase):
    def test_vectors(self):
        root = Path(__file__).resolve().parents[1]
        code = """
#include <stdio.h>
#include "control/comm_loss.h"
int main(void) {
    unsigned r, t, ok;
    loss_watch_t w = {0,0};
    while (scanf("%u%u%u",&r,&t,&ok)==3) {
        if(ok==2) w.failures=0;
        int level=loss_sample(&w,(loss_route_t)r,t,ok);
        printf("%d %u\\n",level,w.failures);
    }
}
"""
        vectors, expected = [], []
        for r, (route, (brake, stop)) in enumerate(LIMITS.items()):
            for start in (0, 1, 10000, 0xfffffffc):
                w = Watch(route)
                for n, (age, ok, level) in enumerate(((0, 2, OK), (1, 0, OK), (2, 1, OK),
                        (brake+1, 0, OK), (brake+2, 0, BRAKE), (stop+1, 0, BRAKE),
                        (stop+2, 0, STOP), (stop+3, 1, OK))):
                    t = (start + age) & 0xffffffff
                    self.assertEqual(w.sample(t, ok), level, route)
                    if n == 2:
                        self.assertEqual(w.failures, 1)
                    vectors.append(f"{r} {t} {ok}")
                    expected.append(f"{level} {w.failures}")
        with tempfile.TemporaryDirectory() as d:
            exe = Path(d) / "table"
            for cc, lang in (("cc", "c"), ("c++", "c++")):
                subprocess.run([cc, "-x", lang, "-", "-I", root / "firmware/include", "-o", exe],
                               input=code, text=True, check=True)
                out = subprocess.check_output([exe], input="\n".join(vectors), text=True)
                self.assertEqual(out.splitlines(), expected)
