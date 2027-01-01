#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the actual candidate conversion, history and interrupt helpers on the host."""

from pathlib import Path
import re
import subprocess
import sys
import tempfile

from check_sched_cases import extract
from waffle_sensors import HERE, prepare


def check(root, msm, tmp):
    prepare(tmp, root / "soc-repo", msm)
    ts = (tmp / "tsens.c").read_text()
    bcl = (tmp / "qti_bcl_pmic5.c").read_text()
    md = (tmp / "thermal_minidump.c").read_text()
    hdr = (tmp / "include/linux/thermal_minidump.h").read_text()
    features = (tmp / "tsens-v2.c").read_text()
    code = [re.search(r"^#define MD_NUM.*?^};\n.*?^};\n", hdr, re.M | re.S)[0],
            *re.findall(r"^static_assert.*", md, re.M),
            extract(md, "thermal_publish"), extract(md, "thermal_minidump_update_data"),
            md[md.index("struct minidump_data *thermal_minidump_register("):
               md.index("EXPORT_SYMBOL(thermal_minidump_register)")],
            extract(md, "thermal_minidump_unregister"), extract(ts, "tsens_hw_to_mC")]
    for key in ("valid_bit", "last_temp_resolution"):
        value = re.search(r"\." + key + r"\s*=\s*(.+?),", features)[1]
        code.append(f"#define TS_{key} {value}")
    for key in ("BCL_GEN4_MAJOR_REV", "BCL_GEN4_ANA_MAJOR", "BCL_IBAT_COTTID_SCALING", "BCL_VBAT_INC_MV",
                "BCL_VBAT_SCALING_UV", "BCL_IBAT_SCALING_REV5_NA", "BCL_IBAT_THRESH_SCALING_REV5_UA",
                "BCL_IBAT_SCALING_REV4_UA"):
        code.append(re.search(r"^#define " + key + r"\s+\w+", bcl, re.M)[0])
    code.extend(extract(bcl, fn) for fn in ("bcl_single_byte", "bcl_rev5_scale", "bcl_ibat_scale",
                                             "convert_adc_nu_to_mu_val", "convert_ibat_to_adc_val",
                                             "bcl_vbat_mv", "bcl_sync_irq", "bcl_disarm"))
    (tmp / "sensors.inc").write_text("\n".join(code))
    exe = tmp / "cases"
    subprocess.run(["cc", "-std=gnu11", "-O2", "-Wall", "-Werror", "-fsanitize=undefined",
                    "-fno-sanitize-recover=all", "-I", tmp, HERE / "sensor_cases.c", "-o", exe], check=True)
    subprocess.run([exe], check=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as path:
        check(Path(sys.argv[1]), Path(sys.argv[2]), Path(path))
