#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the CPU cooling worker and both real apply functions with host providers."""

from pathlib import Path
import re
import subprocess
import tempfile

from check_sched_cases import extract
from workspace import HERE


def cases(tmp):
    common = (HERE / "waffle-cooling.h").read_text()
    pause = (HERE / "waffle-pause.c").read_text()
    hot = (HERE / "waffle-hotplug.c").read_text()
    code = [re.search(r"^struct cooling_vote \{.*?^\};", common, re.M | re.S)[0],
            extract(pause, "apply_vote").replace("apply_vote(", "pause_apply("),
            extract(hot, "apply_vote").replace("apply_vote(", "hot_apply("),
            extract(hot, "online_vote"),
            "static int apply_vote(struct cooling_vote *v, bool on);"]
    code.extend(extract(common, fn) for fn in ("cooling_update", "cooling_get", "cooling_max",
                                              "cooling_set", "cooling_register", "cooling_online",
                                              "cooling_shutdown"))
    (tmp / "cooling.inc").write_text("\n".join(code))
    exe = tmp / "cooling"
    subprocess.run(["cc", "-std=gnu11", "-O2", "-Wall", "-Werror", "-fsanitize=undefined",
                    "-fno-sanitize-recover=all", "-I", tmp, HERE / "cooling_cases.c", "-o", exe], check=True)
    subprocess.run([exe], check=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as path:
        cases(Path(path))
