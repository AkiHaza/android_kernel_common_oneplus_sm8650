# SPDX-License-Identifier: GPL-2.0-only
"""CN01 stock cooling routes. These are assertions on input DT, never policy overrides."""

from collections import Counter

from pjd110_dt import cells
from verify_gunyah import require


BUS = "/soc/qcom,spmi@c42d000/"
PAUSE = "/soc/qcom,cpu-pause"
HOT = "/soc/qcom,cpu-hotplug"
ZONES = "/soc/thermal-zones/"
TSENS = tuple(f"/soc/tsens{i}@{0xc228000 + i * 0x1000:x}" for i in range(3))


def controls(nodes):
    cpus = {cells(nodes[f"/cpus/cpu@{i << 8:x}"]["phandle"])[0]: i for i in range(8)}
    require(len(cpus) == 8, "non-unique CPU references")
    expected = {}
    for cpu in range(8):
        expected[f"thermal-pause-{1 << cpu:X}"] = (PAUSE, (cpu,), True)
        expected[f"pause-cpu{cpu}"] = (PAUSE, (cpu,), False)
        expected[f"cpu-hotplug{cpu}"] = (HOT, (cpu,), True)
    expected["thermal-pause-1C"] = (PAUSE, (2, 3, 4), True)
    expected["thermal-pause-E0"] = (PAUSE, (5, 6, 7), True)

    found, handles = {}, {}
    for path, n in nodes.items():
        parent = path.rpartition("/")[0]
        if parent not in (PAUSE, HOT):
            continue
        alias = n["qcom,cdev-alias"].removesuffix(b"\0").decode()
        require(alias not in found and n["qcom,cdev-alias"].endswith(b"\0"), f"duplicate or bad {alias}")
        links = cells(n["qcom,cpus" if parent == PAUSE else "qcom,cpu"])
        require(all(key in cpus for key in links), f"unknown CPU in {alias}")
        bound = "#cooling-cells" in n
        found[alias] = (parent, tuple(cpus[key] for key in links), bound)
        if bound:
            ref, = cells(n["phandle"])
            require(ref and ref not in handles and cells(n["#cooling-cells"]) == (2,), f"bad {alias} reference")
            handles[ref] = alias
        else:
            require("phandle" not in n, f"check userspace alias {alias}")
    require(found == expected, "review PJD110 CPU cooling aliases or masks")
    return handles


def sensors(nodes):
    expected = {}
    for i, count in enumerate((15, 16, 13)):
        n = nodes[TSENS[i]]
        base = 0xc228000 + 0x1000 * i
        require(n["compatible"] == b"qcom,tsens-v2\0" and cells(n["#qcom,sensors"]) == (count,) and
                cells(n["reg"]) == (base, 0x1ff, base - 0x6000, 0x1ff) and
                cells(n["interrupts"]) == (0, 506 + i, 4, 0, 640 + i, 4) and
                n["interrupt-names"] == b"uplow\0critical\0", f"review TSENS {i}")
        expected[TSENS[i]] = tuple(range(count))
    for sid, name, ids in ((1, "pm8550", (5, 6, 7)), (7, "pm8550b", (0, 1, 5, 6, 7))):
        path = f"{BUS}qcom,{name}@{sid}/bcl@4700"
        n = nodes[path]
        require(n["compatible"] == b"qcom,bcl-v5\0" and cells(n["reg"]) == (0x4700, 256) and
                "qcom,pmic7-threshold" in n and n["interrupt-names"] == b"bcl-lvl0\0bcl-lvl1\0bcl-lvl2\0"
                and cells(n["interrupts"]) == tuple(v for i in range(3) for v in (sid, 71, i, 0)),
                f"review {name} BCL")
        expected[path] = ids
    for path, ids in expected.items():
        n = nodes[path]
        args = [cells(v["thermal-sensors"][4:]) for k, v in nodes.items() if k.startswith(ZONES)
                and v.get("thermal-sensors", b"")[:4] == n["phandle"]]
        require(cells(n["#thermal-sensor-cells"]) == (1,) and sorted(args) == [(i,) for i in ids],
                f"review sensor channels for {path}")


def routes():
    # zone, provider, sensor id (-1 for zero cells), alias, raw setpoint, raw hysteresis
    rows = []
    for cpu, (cluster, core, tsens, start, count) in enumerate((
        (0, 0, 1, 4, 1), (0, 1, 1, 5, 1), (2, 0, 0, 5, 2), (2, 1, 0, 7, 2),
        (2, 2, 0, 9, 2), (1, 0, 0, 11, 2), (1, 1, 0, 13, 2), (1, 2, 1, 1, 3),
    )):
        trip = 110000 if cpu < 2 else 108000
        for idx in range(count):
            src = (f"cpu-{cluster}-{core}-{idx}", TSENS[tsens], start + idx)
            rows.append((*src, f"thermal-pause-{1 << cpu:X}", trip, trip - 100000))
            rows.append((*src, f"cpu-hotplug{cpu}", trip + 2000, trip + 2000 - 100000))
    rows.append(("socd", BUS + "qcom,pm8550b@7/bcl-soc", -1, "thermal-pause-10", 100, 0))
    for group in ("E0", "1C"):
        rows.append(("pm8550vs_e_tz", BUS + "qcom,pm8550vs@4/pm8550vs-e-temp-alarm@a00",
                     -1, "thermal-pause-" + group, 95000, 0))
    xo = ("xo-therm", BUS + "qcom,pmk8550@0/vadc@9000", 68)
    rows.append((*xo, "thermal-pause-E0", 78000, 8000))
    rows.extend((*xo, f"cpu-hotplug{i}", 80000, 10000) for i in range(3, 8))
    return rows


def cooling(tree):
    def enabled(path):
        while path:
            if tree.get(path, {}).get("status", b"okay\0") not in (b"ok\0", b"okay\0"):
                return False
            path = path.rpartition("/")[0]
        return True

    nodes = {k: v for k, v in tree.items() if enabled(k)}
    for compat, expected in ((b"qcom,thermal-pause", 1), (b"qcom,cpu-hotplug", 1),
                             (b"qcom,tsens-v2", 3), (b"qcom,bcl-v5", 2)):
        require(sum(compat in n.get("compatible", b"").split(b"\0") for n in nodes.values()) == expected,
                f"review {compat} count")
    require(nodes[PAUSE]["compatible"] == b"qcom,thermal-pause\0" and
            nodes[HOT]["compatible"] == b"qcom,cpu-hotplug\0", "changed cooling controllers")
    refs = {v["phandle"]: k for k, v in nodes.items() if "phandle" in v}
    require(len(refs) == sum("phandle" in v for v in nodes.values()), "duplicate FDT handle")
    handles = controls(nodes)
    sensors(nodes)
    actual = []
    for path, n in nodes.items():
        if "cooling-device" not in n:
            continue
        ref, low, high = cells(n["cooling-device"])
        if ref not in handles:
            continue
        zone, sep, _ = path.partition("/cooling-maps/")
        trip = refs[n["trip"]]
        require(sep and zone.startswith(ZONES) and trip.startswith(zone + "/trips/") and
                nodes[trip]["type"] == b"passive\0" and (low, high) == (1, 1), f"review trip for {path}")
        provider = nodes[zone]["thermal-sensors"]
        args = cells(provider[4:])
        require(len(args) <= 1, f"bad sensor arguments in {zone}")
        temp, = cells(nodes[trip]["temperature"])
        hyst, = cells(nodes[trip]["hysteresis"])
        actual.append((zone[len(ZONES):], refs[provider[:4]], args[0] if args else -1, handles[ref], temp, hyst))
    require(Counter(actual) == Counter(routes()), "review CN01 CPU cooling maps")
    return sorted(actual)


def write_report(report, rows):
    header = "zone\tprovider\tsensor_id_or_minus_one\tcooling_device\ttrip_raw\thysteresis_raw\n"
    text = "".join("\t".join(map(str, row)) + "\n" for row in rows)
    (report / "pjd110-cooling.tsv").write_text(header + text)
    print("CN01 CPU cooling: 18 pause aliases, 8 hotplug devices, 39 maps, 44 TSENS and 8 BCL channels.")
