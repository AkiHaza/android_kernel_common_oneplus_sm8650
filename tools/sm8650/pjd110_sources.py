# SPDX-License-Identifier: GPL-2.0-only
"""Recheck CN01 evidence for names unresolved by the original EX01 source scan."""

from collections import Counter

from pjd110_dt import cells
from verify_gunyah import require, run


# Limited to exact compatible strings found in the preinstalled modules.
MATCH = {
    "oplus_network_kernel_state_monitor": ("oplus,kernel_state_monitor",),
    "oplus_network_702_satellite": ("oplus,702_satellite",),
    "oplus_network_satellite": ("oplus,701_satellite",),
    "oplus_network_satellite_rpc": ("oplus,24002_R801_satellite", "oplus,24018_R801_satellite"),
    "qbt_handler": ("qcom,qbt-handler",),
    "nt36xxx-i2c": ("novatek,NVT-ts",),
    "ubwcp": ("qcom,ubwcp", "qcom,ubwcp-context-bank-desc", "qcom,ubwcp-context-bank-buf"),
}
ENABLED = {"oplus,kernel_state_monitor": "/soc/oplus_kernel_state_monitor",
           "qcom,qbt-handler": "/soc/qcom,qbt_handler",
           "qcom,ubwcp": "/soc/ubwcp@17980000",
           "qcom,ubwcp-context-bank-desc": "/soc/ubwcp@17980000/ubwcp_cb_desc",
           "qcom,ubwcp-context-bank-buf": "/soc/ubwcp@17980000/ubwcp_cb_buf"}
REFERENCES = {"ubwcp": "houji-sm8650", "qbt_handler": "oneplus-sm8550", "nt36xxx-i2c": "oneplus-sm8475"}


def enabled(tree, path):
    while path:
        if tree.get(path, {}).get("status", b"okay\0") not in (b"ok\0", b"okay\0"):
            return False
        path = path.rpartition("/")[0]
    return True


def source_nodes(tree):
    targets = {v for group in MATCH.values() for v in group} | {"qcom,tlmm-vm-irq"}
    hits = Counter()
    for path, node in tree.items():
        for compat in node.get("compatible", b"").split(b"\0"):
            name = compat.decode("ascii")
            if name in targets and enabled(tree, path):
                hits[name, path] += 1
    require(hits == Counter(ENABLED.items()), "review late module device tree coverage")


def bcl_routes(tree):
    """Check level assignments and every trip value, including userspace slots."""
    for sid, pmic in ((1, "pm8550"), (7, "pm8550b")):
        path = f"/soc/qcom,spmi@c42d000/qcom,{pmic}@{sid}/bcl@4700"
        parent = tree[path]
        require(not {"bcl,support_track", "nvmem-cells", "qcom,ibat-use-qg-adc-5a",
                     "qcom,ibat-ccm-hw-support", "qcom,ibat-ccm-lando-hw-support",
                     "qcom,vph-dynamic-threshold", "qcom,bcl-mon-vbat-only",
                     "qcom,bcl-mon-ibat-only"} & parent.keys(), "review BCL options")
        for idx in range(3):
            zone = "/soc/thermal-zones/" + pmic + f"-bcl-lvl{idx}"
            check_zone(tree, zone, parent["phandle"], 5 + idx, [1] if sid == 1 else [1, 100, 100])
        if sid == 7:
            for idx, value in enumerate((10000, 11500)):
                check_zone(tree, f"/soc/thermal-zones/pm8550b-ibat-lvl{idx}", parent["phandle"], idx, [value])


def check_zone(tree, zone, ref, index, trips):
    sensor = tree[zone]["thermal-sensors"]
    values = sorted(cells(n["temperature"])[0] for k, n in tree.items()
                    if k.startswith(zone + "/trips/") and "temperature" in n and enabled(tree, k))
    require(sensor[:4] == ref and cells(sensor[4:]) == (index,) and enabled(tree, zone)
            and values == trips, f"review BCL channel or threshold {zone}")


def report_sources(report, layout, modules, hard, records):
    names = sorted(n for n, row in layout.items() if row["evidence"] == "unresolved")
    require(len(names) == 18 and not set(names) & hard and
            {n + ".ko" for n in MATCH} <= set(names), "review source gap list")
    rows = ["module\tvendor_indices\trecovery_indices\tdirect_providers\texports\tother_importers"
            "\tchecked_compatible\tenabled_merges\treference_scope"]
    for key in names:
        path, item = modules[key], layout[key]
        name = path.stem
        require(name in REFERENCES or name.startswith("oplus_"), "review source family")
        tags = MATCH.get(name, ())
        require(all(tag.encode() + b"\0" in path.read_bytes() for tag in tags), f"review {key} compatible")
        exports = records[key][1].keys()
        consumers = sorted(k for k, (imports, _, _) in records.items() if k != key and imports.keys() & exports)
        require(not consumers, f"review other ELF users of {name}")
        deps = run("modinfo", "-F", "depends", path) or "-"
        if name == "oplus_network_kernel_state_monitor":
            require(set(deps.split(",")) == {"qcom_ipc_logging", "qmi_helpers"}, "review QMI providers")
        count = "24" if set(tags) & ENABLED.keys() else "0" if tags else "-"
        rows.append("\t".join((key, item["vendor_indices"], item["recovery_indices"], deps, str(len(exports)),
                              str(len(consumers)), ",".join(tags) or "-", count,
                              REFERENCES.get(name, "community-sm8845"))))
    (report / "pjd110-source-review.tsv").write_text("\n".join(rows) + "\n")
    print("18 names outside early closure. No other stock ELF symbol importers. See source review for limits.")
