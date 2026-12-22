"""Short deterministic Stage 1 regression, no devices or external logs."""
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.link.dsd_link import trajectory_chunk


def main():
    packet = trajectory_chunk(1, 1, 0, [(20000, *([0.] * 11))] * 3)
    run = subprocess.run([sys.argv[1]], input=packet, capture_output=True, check=True)
    rows = run.stdout.decode().splitlines()[1:]
    assert len(rows) == 72
    for line in rows:
        values = list(map(float, line.split()))
        assert values[2:9] == [0.] * 7 and values[9] == -1
    assert subprocess.run([sys.argv[1]], input=packet[:-1]).returncode == 2
    params = ["0.18", "0.05", "0.12", "0", "0.03", "0.02", "0.05", "0.03"]*3
    fitted = subprocess.run([sys.argv[1], *params], input=packet, capture_output=True, check=True)
    fitted_rows = fitted.stdout.decode().splitlines()[1:]
    contact = ["12.114279", ".473544", ".45", "6", "6", ".3", "1"]
    tire = subprocess.run([sys.argv[1], *params, *contact], input=packet, capture_output=True, check=True)
    tire_rows = tire.stdout.decode().splitlines()[1:]
    assert len(tire_rows)==18
    for line in tire_rows:
        assert list(map(float, line.split()))[14:] == [0.] * 3
    assert subprocess.run([sys.argv[1], *params, *contact[:-1], "0"], input=packet).returncode == 2
    assert len(fitted_rows) == 18
    for line in fitted_rows:
        assert list(map(float, line.split()))[2:9] == [0.] * 7


if __name__ == "__main__":
    main()
