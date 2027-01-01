# SPDX-License-Identifier: GPL-2.0-only
"""Read the nine pinned PJD110 images. Extract selected data to a private temporary directory."""

import hashlib
import json
from pathlib import Path
import re
import stat
import struct
import subprocess
import zlib

import pjd110_dt
from verify_gunyah import require
from workspace import HERE

DOCS = HERE.parents[1] / "docs/sm8650"
BUILD = "PJD110_16.0.10.501(CN01)"
RELEASE = "6.1.141-android14-11-o-g659d588fa0da"


def images(root):
    paths = {n: root / "BOOTLOADER" / (n + ".img") for n in ("boot", "init_boot", "vendor_boot", "dtbo")}
    for n in ("my_manifest", "vendor_dlkm", "system_dlkm", "vendor", "odm"):
        paths[n] = root / "SYSTEM" / (n + ".img")
    hashes = []
    for name, path in paths.items():
        digest = hashlib.sha256()
        with path.open("rb") as f:
            while data := f.read(1024 * 1024):
                digest.update(data)
            f.seek(-64, 2)
            footer = f.read(64)
        hashes.append(f"{digest.hexdigest()}  {path.relative_to(root)}")
        if name not in ("my_manifest", "vendor", "odm"):
            require(footer.startswith(b"AVBf"), f"missing AVB footer: {name}")
            print(name, "bytes", path.stat().st_size, "original", struct.unpack_from(">Q", footer, 12)[0])
    require(hashes == (DOCS / "pjd110-inputs.sha256").read_text().splitlines(), "wrong CN01 inputs")
    return paths


def ramdisk(data, dest):
    """Allow only flat regular files in the two expected locations, never links."""
    dest.mkdir()
    pos = 0
    while data[pos:pos + 6] == b"070701":
        fields = [int(data[pos + i:pos + i + 8], 16) for i in range(6, 110, 8)]
        mode, size, n = fields[1], fields[6], fields[11]
        pos += 110
        end = pos + n
        require(n > 1 and end <= len(data) and data[end - 1] == 0, "bad newc name")
        path = Path(data[pos:end - 1].decode())
        pos = (end + 3) & ~3
        require(not path.is_absolute() and ".." not in path.parts and pos + size <= len(data),
                "bad newc entry")
        if path == Path("TRAILER!!!"):
            require(size == 0 and not any(data[pos:]), "unexpected newc trailer")
            return
        if path == Path("first_stage_ramdisk/fstab.qcom") or path.parent == Path("lib/modules"):
            require(stat.S_ISREG(mode) and fields[4] == 1 and
                    re.fullmatch(r"[\w.-]+", path.name), "unexpected ramdisk type or name")
            with (dest / path.name).open("xb") as out:
                out.write(data[pos:pos + size])
        pos = (pos + size + 3) & ~3
    raise ValueError("missing newc trailer")


def mount_rules(path):
    rows = [line.split() for line in path.read_text().splitlines() if line.strip()
            and not line.lstrip().startswith("#")]
    for name in ("system_dlkm", "vendor_dlkm"):
        row, = [r for r in rows if r[:3] == [name, "/" + name, "erofs"]]
        require({"slotselect", "avb=vbmeta", "logical", "first_stage_mount"} <= set(row[4].split(",")),
                f"review {name} mount")
    row, = [r for r in rows if r[1:3] == ["/data", "f2fs"]]
    require("inlinecrypt" in row[3].split(",") and {
        "fileencryption=aes-256-xts:aes-256-cts:v2+inlinecrypt_optimized+wrappedkey_v0",
        "metadata_encryption=aes-256-xts:wrappedkey_v0",
        "sysfs_path=/sys/devices/platform/soc/1d84000.ufshc",
    } <= set(row[4].split(",")), "review F2FS, UFS path or wrapped key requirements")


def extract(args, tmp, report):
    info = json.loads((args.firmware / "firmware_info.json").read_text())
    require(info["version_name"] == BUILD and info["product_name"] == "PJD110"
            and info["android_version"] == "16" and info["security_patch"] == "2026-08-01",
            "unexpected firmware metadata")
    paths = images(args.firmware)
    tools = args.root / "prebuilts/kernel-build-tools/linux_musl-x86/bin"

    def erofs(image, target, path=None):
        cmd = [tools / "fsck.erofs", "--no-preserve", "--extract=" + str(tmp / target)]
        if path:
            cmd.append("--path=" + path)
        subprocess.run([*cmd, paths[image]], check=True)
        if path:
            return (tmp / target).read_text()

    manifest = erofs("my_manifest", "manifest", "/build.prop")
    vendor = erofs("vendor", "vprop", "/build.prop")
    odm = erofs("odm", "oprop", "/build.prop")
    require({"ro.build.display.id.show=" + BUILD, "ro.build.fingerprint=" + info["post_build"],
             "ro.oplus.image.my_region.type=CN_all", "ro.oplus.image.my_product.type=22825",
             "ro.build.version.ota=PJD110_11.F.57_2570_202608111410"} <= set(manifest.splitlines())
            and "ro.board.platform=pineapple" in vendor.splitlines(), "wrong manifest or board")
    print(BUILD, "Android 16, CN_all, product 22825, pineapple")
    prop = "ro.vendor.qti.load_dlkm.service"
    init = erofs("vendor", "kernel.rc", "/etc/init/hw/init.qti.kernel.rc")
    target = erofs("vendor", "target.rc", "/etc/init/hw/init.target.rc")
    nic = erofs("vendor", "nic.rc", "/etc/init/nicmd.rc")
    require(prop + "=native\n    start load_dlkm" in init and
            prop + '=""\n    exec_start gki.modprobe\n    start vendor.modprobe' in init
            and all("wait_for_prop vendor.all.modules.ready 1" in s for s in (init, target))
            and not any(prop + "=" in s for s in (vendor, odm, manifest)), "review DLKM property paths")
    for mod in ("rmnet_shs", "rmnet_perf", "rmnet_offload"):
        for op in ("-r", "-a"):
            require(f"modprobe {op} -d /vendor/lib/modules {mod}" in nic, f"review reload of {mod}")
    if getattr(args, "baseline", None):
        erofs("vendor", "vendor.sh", "/bin/vendor_modprobe.sh")
        erofs("vendor", "system.sh", "/bin/system_dlkm_modprobe.sh")
    for name in ("boot", "init_boot", "vendor_boot"):
        header = subprocess.check_output([tools / "unpack_bootimg", "--boot_img", paths[name],
                                          "--out", tmp / name])
        require(b"boot image header version: 4" in header and
                pjd110_dt.PARAM not in header.replace(b"-", b"_"), f"review {name} header")
        if name == "vendor_boot":
            require(header.count(b"type: 0x1") == 1 and b"vendor ramdisk table size: 108" in header,
                    "review ramdisk fragments")
    kernel = (tmp / "boot/kernel").read_bytes()
    cfg = zlib.decompress(kernel.split(b"IKCFG_ST", 1)[1], 31).splitlines()
    cmd, = [s for s in cfg if s.startswith(b"CONFIG_CMDLINE=")]
    vb = tmp / "vendor_boot"
    bootconfig = (vb / "bootconfig").read_bytes()
    require(kernel[56:60] == b"ARMd" and b"Linux version " + RELEASE.encode() + b" " in kernel
            and b"CONFIG_ARM64_4K_PAGES=y" in cfg and b"CONFIG_MODVERSIONS=y" in cfg
            and b"androidboot.load_modules_parallel=true" in bootconfig.splitlines()
            and pjd110_dt.PARAM not in (cmd + bootconfig).replace(b"-", b"_"), "review stock kernel")
    print(RELEASE, "4K, parallel module loading requested")
    pjd110_dt.review((vb / "dtb").read_bytes(), paths["dtbo"].read_bytes(), tmp, tools, report)
    ramdisk(subprocess.check_output([args.lz4, "-dc", vb / "vendor_ramdisk00"]), tmp / "ramdisk0")
    mount_rules(tmp / "ramdisk0/fstab.qcom")
    for name in ("vendor_dlkm", "system_dlkm"):
        erofs(name, name)
    print("F2FS inlinecrypt, wrappedkey_v0, DLKM mounts and init branches checked. Runtime selection unknown.")
