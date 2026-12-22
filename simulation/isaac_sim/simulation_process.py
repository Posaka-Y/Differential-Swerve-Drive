"""Run an Isaac process and clean up its process group when it fails."""

import os
import signal
import subprocess


def run_simulation(command, *, timeout, managed_group=False, **kwargs):
    if managed_group:
        # The enclosing experiment owns this group, including this worker's descendants.
        subprocess.run(command, timeout=timeout, check=True, **kwargs)
        return

    with subprocess.Popen(command, start_new_session=True, **kwargs) as process:
        try:
            status = process.wait(timeout=timeout)
            if status:
                raise subprocess.CalledProcessError(status, command)
        except BaseException:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()
            raise
