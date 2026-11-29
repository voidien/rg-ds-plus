#!/usr/bin/env python3
"""Compare two RG DS Plus device trees (e.g. stock's and BananaOS's), area by area.

    dtcompare.py A B [--names stock,banana] [-o OUTDIR]

A and B can each be a .dtb, a FIT image holding one (the stock boot partition's FIT, or extract_firmware.py's
boot_fdt.bin), a BananaOS update package (.update.tar, its device tree inside), or a folder (the .dtb files and
*_fdt.bin in it; the one for the RG DS Plus is picked). Writes OUTDIR/compare.md (the areas that matter for speed,
heat, battery, sleep and the screens, side by side) and OUTDIR/full-diff.txt (every node and property, phandles
turned into node paths so the two trees' numbering doesn't show up as differences). Standard library only.

The areas: CPU, GPU and memory clock steps (OPP tables) and their voltages; thermal trip points and cooling; the
regulators by name; both DSI panels' timings, refresh rate and init command sequences (Rockchip's
panel-init-sequence and ROCKNIX's panel_description decoded to the same command list); the battery and charger; the
lid, keys and joypad; reserved memory; and the peripherals enabled in one tree and not the other, matched by bus
address (paths differ between a vendor tree and a mainline one, addresses don't).

Treat stock files as untrusted: OUTDIR must be new or empty.
"""
import argparse
import difflib
import os
import re
import struct
import sys
import tarfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fdt  # noqa: E402

PLUS_HINTS = ("rg-ds-plus", "rgds-plus", "rg_ds_plus", "deep-lp3")


# -- loading -----------------------------------------------------------------

def _fit_dtbs(tree, blob):
    """The device trees inside a FIT image (embedded 'data', or external 'data-position'/'data-offset')."""
    out = []
    images = tree.root.child("images")
    if images is None:
        return out
    for img in images.children:
        if (img.string("type") or "") != "flat_dt" and not img.name.startswith("fdt"):
            continue
        data = img.props.get("data")
        if data is None:
            size = img.u32("data-size")
            if size is None:
                continue
            if "data-position" in img.props:
                pos = img.u32("data-position")
            elif "data-offset" in img.props:
                pos = ((tree.header["totalsize"] + 3) & ~3) + img.u32("data-offset")
            else:
                continue
            data = blob[pos:pos + size]
        try:
            out.append(("fit:" + img.name, fdt.parse(data)))
        except fdt.FdtError:
            pass
    return out


def candidates(path):
    """[(label, Tree)] of every kernel device tree found at path."""
    found = []

    def from_bytes(label, blob):
        for off, t in fdt.find_all(blob):
            if t.is_fit():
                found.extend((label + "@%#x:" % off + n, x) for n, x in _fit_dtbs(t, blob[off:]))
            elif t.is_kernel_dtb():
                found.append((label + ("@%#x" % off if off else ""), t))

    if os.path.isdir(path):
        for dirpath, _, files in os.walk(path):
            for f in sorted(files):
                if f.endswith(".dtb") or f.endswith("_fdt.bin") or f.endswith(".fit") or f in ("boot.img", "resource.img"):
                    p = os.path.join(dirpath, f)
                    if not os.path.islink(p):
                        with open(p, "rb") as fh:
                            from_bytes(os.path.relpath(p, path), fh.read())
    elif tarfile.is_tarfile(path):
        with tarfile.open(path) as tf:
            for m in tf.getmembers():
                if m.isfile() and m.name.endswith(".dtb"):
                    from_bytes(m.name, tf.extractfile(m).read())
    else:
        with open(path, "rb") as fh:
            from_bytes(os.path.basename(path), fh.read())
    return found


def load(path):
    c = candidates(path)
    if not c:
        sys.exit("%s: no device tree found" % path)
    if len(c) == 1:
        return c[0]
    plus = [x for x in c if any(h in " ".join(x[1].compatible + [x[1].model or ""]).lower() for h in PLUS_HINTS)]
    pick = plus or c
    # several identical copies (boot and recovery FITs) count as one
    uniq = {x[1].raw: x for x in pick}
    if len(uniq) == 1:
        return pick[0]
    sys.exit("%s: several device trees, name one of them:\n  %s" % (path, "\n  ".join(
        "%s  (%s)" % (lab, t.model) for lab, t in pick)))


# -- areas ---------------------------------------------------------------------

def mhz(hz):
    return "%g" % (hz / 1e6) if hz else "?"


def opp_tables(t):
    """{user: [(hz, [uV...], extras)]}: each OPP table by what uses it (cpu, gpu, dmc...)."""
    users = {}
    for n in t.root.walk():
        ph = n.u32("operating-points-v2")
        if ph is None:
            continue
        table = t.by_phandle.get(ph)
        if table is None:
            continue
        if n.parent is not None and n.parent.name == "cpus":
            who = "cpu"
        else:
            comp = n.compatible[0] if n.compatible else n.name
            who = re.sub(r"^[^,]*,", "", comp)
        users.setdefault(who, table)
    out = {}
    for who, table in users.items():
        rows = []
        for o in table.children:
            hz = o.u64_or_u32("opp-hz")
            if hz is None:
                continue
            uv = o.u32s("opp-microvolt")
            extras = sorted(k for k in o.props if k.startswith("opp-microvolt-") or k in ("turbo-mode", "opp-suspend"))
            if not o.enabled:
                extras.append("disabled")
            rows.append((hz, uv, extras))
        out[who] = sorted(rows)
    return out


def thermal(t):
    tz = t.root.child("thermal-zones")
    out = {}
    if tz is None:
        return out
    for z in tz.children:
        trips = []
        tr = z.child("trips")
        for tp in (tr.children if tr else []):
            temp = tp.u32("temperature")
            trips.append("%s %s°C %s" % (tp.name, "%g" % (temp / 1000) if temp is not None else "?",
                                         tp.string("type") or ""))
        maps = []
        cm = z.child("cooling-maps")
        for m in (cm.children if cm else []):
            maps.append("%s: %s" % (m.name, fdt.render_value(t, "cooling-device", m.props.get("cooling-device", b""))))
        out[z.name] = {"polling": "%s/%s ms" % (z.u32("polling-delay-passive"), z.u32("polling-delay")),
                       "trips": trips, "maps": maps}
    return out


def regulators(t):
    out = {}
    for n in t.root.walk():
        name = n.string("regulator-name")
        if not name:
            continue
        flags = [k.replace("regulator-", "") for k in ("regulator-always-on", "regulator-boot-on") if k in n.props]
        sus = n.child("regulator-state-mem")
        if sus is not None:
            flags.append("suspend:" + ("off" if "regulator-off-in-suspend" in sus.props else
                                       "%s uV" % sus.u32("regulator-suspend-microvolt")
                                       if sus.u32("regulator-suspend-microvolt") is not None else "on"))
        out[name] = "%s-%s uV %s" % (n.u32("regulator-min-microvolt"), n.u32("regulator-max-microvolt"),
                                     " ".join(flags))
    return out


def _rk_init_seq(v):
    """Rockchip's panel-init-sequence bytes -> [(payload hex, wait ms)]."""
    cmds, i = [], 0
    while i + 3 <= len(v):
        wait, ln = v[i + 1], v[i + 2]
        cmds.append((v[i + 3:i + 3 + ln].hex(), wait))
        i += 3 + ln
    return cmds


def _rocknix_desc(lines):
    """ROCKNIX generic-dsi panel_description -> (mode dict, [(payload hex, wait ms)])."""
    mode, cmds = {}, []
    for ln in lines:
        kind, _, rest = ln.partition(" ")
        kv = dict(p.split("=", 1) for p in rest.split() if "=" in p)
        if kind == "M" and "clock" in kv:
            h = [int(x) for x in kv.get("horizontal", "0").split(",")]
            v = [int(x) for x in kv.get("vertical", "0").split(",")]
            if len(h) >= 4 and len(v) >= 4:
                mode = dict(clock=int(kv["clock"]) * 1000, hactive=h[0], hfp=h[1], hsync=h[2], hbp=h[3],
                            vactive=v[0], vfp=v[1], vsync=v[2], vbp=v[3])
        elif kind == "I":
            payload = next((kv[k] for k in kv if k != "wait"), "")
            cmds.append((payload.lower(), int(kv.get("wait", "0"), 16)))
    return mode, cmds


def panels(t):
    """{dsi unit address: {compatible, mode, refresh, cmds}} for each DSI controller's panel."""
    out = {}
    for n in t.root.walk():
        if not any("dsi" in c for c in n.compatible) or n.unit_address is None or not n.enabled:
            continue
        for p in n.children:
            if "reg" not in p.props or not p.enabled or p.name.startswith("ports"):
                continue
            info = {"compatible": ", ".join(p.compatible)}
            mode, cmds = {}, []
            if "panel_description" in p.props:
                mode, cmds = _rocknix_desc(p.strings("panel_description"))
            if "panel-init-sequence" in p.props:
                cmds = _rk_init_seq(p.props["panel-init-sequence"])
            timing = None
            dt = p.child("display-timings")
            if dt is not None:
                nat = dt.u32("native-mode")
                timing = (t.by_phandle.get(nat) if nat is not None else None) or (dt.children[0] if dt.children else None)
            timing = timing or p.child("panel-timing")
            if timing is not None:
                g = timing.u32
                mode = dict(clock=g("clock-frequency"), hactive=g("hactive"), hfp=g("hfront-porch"),
                            hsync=g("hsync-len"), hbp=g("hback-porch"), vactive=g("vactive"),
                            vfp=g("vfront-porch"), vsync=g("vsync-len"), vbp=g("vback-porch"))
            if mode and all(v is not None for v in mode.values()):
                ht = mode["hactive"] + mode["hfp"] + mode["hsync"] + mode["hbp"]
                vt = mode["vactive"] + mode["vfp"] + mode["vsync"] + mode["vbp"]
                info["refresh"] = "%.3f Hz" % (mode["clock"] / (ht * vt)) if ht and vt else "?"
            info["mode"] = mode
            info["cmds"] = cmds
            for k in ("enable-gpios", "reset-gpios", "backlight", "width-mm", "height-mm", "reset-delay-ms",
                      "init-delay-ms", "prepare-delay-ms", "enable-delay-ms"):
                if k in p.props:
                    info[k] = fdt.render_value(t, k, p.props[k])
            out[n.unit_address] = info
    return out


BATTERY_KEYS = re.compile(r"(ocv|capacity|charge|current|voltage|resistance|design|qmax|sleep|power-off|"
                          r"monitor|virtual|term|input|shutdown|low)", re.I)


def battery(t):
    out = {}
    for n in t.root.walk():
        comp = " ".join(n.compatible)
        if not ("battery" in n.name or "charger" in n.name or "simple-battery" in comp or "cw201" in comp
                or "fuel" in n.name or "rk817-battery" in comp or "rk817-charger" in comp):
            continue
        props = {k: fdt.render_value(t, k, v) for k, v in n.props.items() if BATTERY_KEYS.search(k)}
        if props:
            out["%s%s" % (n.path, "" if n.enabled else " (disabled)")] = props
    return out


def keys(t):
    out = []
    for n in t.root.walk():
        comp = " ".join(n.compatible)
        if not any(x in comp for x in ("gpio-keys", "adc-keys", "joypad", "hall", "gpio-hall")):
            continue
        for k in n.children:
            code = k.u32("linux,code")
            if code is None:
                continue
            out.append("%s %s: code %d%s%s%s" % (
                n.name, k.string("label") or k.name, code,
                " type %d" % k.u32("linux,input-type") if k.u32("linux,input-type") is not None else "",
                " gpio " + fdt.render_value(t, "gpios", k.props["gpios"]) if "gpios" in k.props else "",
                " wakeup" if "wakeup-source" in k.props or "gpio-key,wakeup" in k.props else ""))
        if "joypad" in comp:
            out.append("%s: %s" % (n.name, comp))
    return sorted(out)


def reserved(t):
    rm = t.root.child("reserved-memory")
    out = []
    for n in (rm.children if rm else []):
        size = n.props.get("size") or n.props.get("reg")
        out.append("%s: %s%s" % (n.name, fdt.render_value(t, "reg", size) if size else "",
                                 " reusable" if "reusable" in n.props else ""))
    chosen = t.root.child("chosen")
    if chosen is not None and chosen.string("bootargs"):
        out.append("bootargs: " + chosen.string("bootargs"))
    return out


def peripherals(t):
    """{unit address: compatible} of enabled device nodes on the buses (depth <= 2, with an address)."""
    out = {}
    for n in t.root.walk():
        depth = n.path.count("/")
        if n.unit_address is None or depth > 2 or not n.compatible:
            continue
        if depth == 2 and n.parent is not None and n.parent.unit_address is None and n.parent.name not in ("soc",):
            continue
        anc, ok = n, True
        while anc is not None:
            ok = ok and anc.enabled
            anc = anc.parent
        if ok:
            out[n.unit_address.lstrip("0").lower() or "0"] = n.compatible[0]
    return out


# -- report --------------------------------------------------------------------

def _order(k):
    try:
        return (0, float(k), "")
    except (TypeError, ValueError):
        return (1, 0.0, str(k))


def side_by_side(title, a, b, na, nb, out):
    keys_ = sorted(set(a) | set(b), key=_order)
    if not keys_:
        return
    out.append("### " + title + "\n")
    out.append("| | %s | %s |" % (na, nb))
    out.append("|---|---|---|")
    for k in keys_:
        va, vb = a.get(k, "—"), b.get(k, "—")
        mark = "" if va == vb else " **≠**"
        out.append("| %s%s | %s | %s |" % (k, mark, va, vb))
    out.append("")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    ap.add_argument("a")
    ap.add_argument("b")
    ap.add_argument("--names", default="A,B", help="what to call the two in the report (default A,B)")
    ap.add_argument("-o", "--outdir", default="dtcompare-out")
    o = ap.parse_args()
    na, nb = (o.names.split(",") + ["B"])[:2]
    if os.path.exists(o.outdir) and os.listdir(o.outdir):
        sys.exit("OUTDIR must be new or empty: " + o.outdir)
    os.makedirs(o.outdir, exist_ok=True)
    la, ta = load(o.a)
    lb, tb = load(o.b)

    md = ["# Device tree comparison: %s vs %s\n" % (na, nb),
          "- %s: `%s` from `%s`, model %r, compatible %s" % (na, la, o.a, ta.model, ta.compatible),
          "- %s: `%s` from `%s`, model %r, compatible %s" % (nb, lb, o.b, tb.model, tb.compatible),
          "", "Rows marked **≠** differ. Every node and property: `full-diff.txt`.", ""]

    md.append("## Clock steps (OPP tables)\n")
    oa, ob = opp_tables(ta), opp_tables(tb)
    for who in sorted(set(oa) | set(ob)):
        ra = {mhz(h): "%s %s" % ("/".join(str(x) for x in uv), " ".join(ex)) for h, uv, ex in oa.get(who, [])}
        rb = {mhz(h): "%s %s" % ("/".join(str(x) for x in uv), " ".join(ex)) for h, uv, ex in ob.get(who, [])}
        side_by_side("%s (MHz: microvolts)" % who, ra, rb, na, nb, md)

    md.append("## Thermal\n")
    tha, thb = thermal(ta), thermal(tb)
    side_by_side("zones", {z: "%s; %s; %s" % (v["polling"], ", ".join(v["trips"]), "; ".join(v["maps"]))
                           for z, v in tha.items()},
                 {z: "%s; %s; %s" % (v["polling"], ", ".join(v["trips"]), "; ".join(v["maps"]))
                  for z, v in thb.items()}, na, nb, md)

    md.append("## Regulators (by regulator-name)\n")
    side_by_side("regulators", regulators(ta), regulators(tb), na, nb, md)

    md.append("## Panels (by DSI controller address)\n")
    pa, pb = panels(ta), panels(tb)
    for addr in sorted(set(pa) | set(pb)):
        a, b = pa.get(addr, {}), pb.get(addr, {})
        flat = lambda d: {**{k: str(v) for k, v in d.items() if k not in ("mode", "cmds")},
                          **{"mode." + k: str(v) for k, v in d.get("mode", {}).items()},
                          "init commands": str(len(d.get("cmds", [])))}
        side_by_side("dsi@" + addr, flat(a), flat(b), na, nb, md)
        ca = ["%s%s" % (p, " wait %d" % w if w else "") for p, w in a.get("cmds", [])]
        cb = ["%s%s" % (p, " wait %d" % w if w else "") for p, w in b.get("cmds", [])]
        if ca and cb:
            if ca == cb:
                md.append("Init command sequences: identical (%d commands).\n" % len(ca))
            elif [x.split()[0] for x in ca] == [x.split()[0] for x in cb]:
                md.append("Init command sequences: the same payloads, different waits:\n")
                md.append("```\n" + "\n".join(difflib.unified_diff(ca, cb, na, nb, lineterm="", n=0)) + "\n```\n")
            else:
                md.append("Init command sequences differ:\n")
                md.append("```\n" + "\n".join(difflib.unified_diff(ca, cb, na, nb, lineterm="", n=1)) + "\n```\n")

    md.append("## Battery and charger\n")
    ba, bb = battery(ta), battery(tb)
    for node in sorted(set(ba) | set(bb)):
        side_by_side(node, ba.get(node, {}), bb.get(node, {}), na, nb, md)

    md.append("## Lid, keys, joypad\n")
    ka, kb = set(keys(ta)), set(keys(tb))
    md.append("Only in %s:\n\n%s\n" % (na, "\n".join("- " + x for x in sorted(ka - kb)) or "- nothing"))
    md.append("Only in %s:\n\n%s\n" % (nb, "\n".join("- " + x for x in sorted(kb - ka)) or "- nothing"))

    md.append("## Reserved memory and boot arguments\n")
    md.append("%s:\n\n%s\n" % (na, "\n".join("- " + x for x in reserved(ta)) or "- none"))
    md.append("%s:\n\n%s\n" % (nb, "\n".join("- " + x for x in reserved(tb)) or "- none"))

    md.append("## Peripherals enabled in one tree only (matched by bus address)\n")
    ea, eb = peripherals(ta), peripherals(tb)
    only_a = {k: ea[k] for k in ea if k not in eb}
    only_b = {k: eb[k] for k in eb if k not in ea}
    md.append("Only in %s:\n\n%s\n" % (na, "\n".join("- `%s` %s" % (k, v) for k, v in sorted(only_a.items()))
                                        or "- nothing"))
    md.append("Only in %s:\n\n%s\n" % (nb, "\n".join("- `%s` %s" % (k, v) for k, v in sorted(only_b.items()))
                                        or "- nothing"))
    both = {k for k in ea if k in eb and ea[k] != eb[k]}
    if both:
        md.append("Enabled in both, under different compatibles:\n\n" +
                  "\n".join("- `%s`: %s / %s" % (k, ea[k], eb[k]) for k in sorted(both)) + "\n")

    with open(os.path.join(o.outdir, "compare.md"), "w") as f:
        f.write("\n".join(md) + "\n")
    diff = difflib.unified_diff(fdt.canonical_lines(ta), fdt.canonical_lines(tb), na, nb, lineterm="")
    with open(os.path.join(o.outdir, "full-diff.txt"), "w") as f:
        f.write("\n".join(diff) + "\n")
    for name, t in ((na, ta), (nb, tb)):
        with open(os.path.join(o.outdir, "%s.dts" % re.sub(r"[^\w.-]", "_", name)), "w") as f:
            f.write(fdt.to_dts(t))
    print("wrote %s/compare.md, full-diff.txt and the two trees as .dts" % o.outdir)


if __name__ == "__main__":
    main()
