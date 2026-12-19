"""Check the default overnight lane without importing the simulator or starting jobs."""
import ast
import itertools
import subprocess
import sys
from pathlib import Path

sim = Path(__file__).resolve().parents[2] / "simulation" / "isaac_sim"
plan = ast.parse((sim / "v3_overnight.py").read_text())
adapter = ast.parse((sim / "v3_field_lab.py").read_text())
# Only evaluate the parameter grid and the FF argument from the local sources.
default, = [ast.literal_eval(n.value) for n in plan.body if isinstance(n, ast.Assign)
            and isinstance(n.targets[0], ast.Name) and n.targets[0].id == "DEFAULT"]
grid, = [n for n in plan.body if isinstance(n, ast.FunctionDef) and n.name == "grid"]
namespace = {"itertools": itertools, "DEFAULT": default}
exec(compile(ast.Module(body=[grid], type_ignores=[]), "v3_overnight.py", "exec"), namespace)
call, = [n for n in ast.walk(adapter) if isinstance(n, ast.Call)
         and isinstance(n.func, ast.Attribute) and n.func.attr == "v3_sim_create"]
argument = compile(ast.Expression(call.args[5]), "v3_field_lab.py", "eval")
failed = False
for mode, tune in [("smoke", default), ("grid", namespace["grid"]()["v3_default"])]:
    ff = eval(argument, {"g": tune})
    print(mode, "drive_accel_ff_gain", tune["drive_accel_ff_gain"], flush=True)
    if subprocess.run([sys.argv[1], str(ff)]).returncode:
        failed = True
sys.exit(int(failed))
