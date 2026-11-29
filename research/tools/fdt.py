"""A small flattened device tree (DTB) reader, standard library only.

Used by extract.py (to recognise DTBs and FIT images inside a card image) and by
dtcompare.py (to compare two device trees with their phandles turned into node paths,
so a stock tree and a Banana tree can be diffed even though their phandle numbers differ).
"""

from __future__ import annotations

import re
import struct
from dataclasses import dataclass, field

FDT_MAGIC = 0xD00DFEED
FDT_MAGIC_BYTES = b"\xd0\x0d\xfe\xed"
FDT_BEGIN_NODE, FDT_END_NODE, FDT_PROP, FDT_NOP, FDT_END = 1, 2, 3, 4, 9
MAX_FDT_SIZE = 64 * 1024 * 1024


class FdtError(ValueError):
    pass


@dataclass
class Node:
    name: str
    parent: "Node | None" = None
    props: dict[str, bytes] = field(default_factory=dict)
    children: list["Node"] = field(default_factory=list)

    @property
    def path(self) -> str:
        if self.parent is None:
            return "/"
        p = self.parent.path
        return (p if p != "/" else "") + "/" + self.name

    @property
    def unit_address(self) -> str | None:
        return self.name.split("@", 1)[1] if "@" in self.name else None

    def child(self, name: str) -> "Node | None":
        for c in self.children:
            if c.name == name or c.name.split("@", 1)[0] == name:
                return c
        return None

    def walk(self):
        yield self
        for c in self.children:
            yield from c.walk()

    # -- property helpers -------------------------------------------------
    def strings(self, prop: str) -> list[str]:
        v = self.props.get(prop)
        return decode_strings(v) or [] if v is not None else []

    def string(self, prop: str) -> str | None:
        s = self.strings(prop)
        return s[0] if s else None

    def u32s(self, prop: str) -> list[int]:
        v = self.props.get(prop)
        if v is None or len(v) % 4:
            return []
        return list(struct.unpack(">%dI" % (len(v) // 4), v))

    def u32(self, prop: str) -> int | None:
        v = self.u32s(prop)
        return v[0] if v else None

    def u64_or_u32(self, prop: str) -> int | None:
        v = self.props.get(prop)
        if v is None:
            return None
        if len(v) == 8:
            return struct.unpack(">Q", v)[0]
        if len(v) == 4:
            return struct.unpack(">I", v)[0]
        return None

    @property
    def compatible(self) -> list[str]:
        return self.strings("compatible")

    @property
    def enabled(self) -> bool:
        st = self.string("status")
        return st is None or st in ("okay", "ok")


@dataclass
class Tree:
    root: Node
    header: dict
    raw: bytes

    def __post_init__(self):
        self.by_phandle: dict[int, Node] = {}
        self.by_path: dict[str, Node] = {}
        for n in self.root.walk():
            self.by_path[n.path] = n
            for key in ("phandle", "linux,phandle"):
                ph = n.u32(key)
                if ph is not None:
                    self.by_phandle[ph] = n
        self.labels: dict[str, str] = {}
        sym = self.root.child("__symbols__")
        if sym is not None:
            for label, val in sym.props.items():
                s = decode_strings(val)
                if s:
                    self.labels[s[0]] = label

    def find(self, path: str) -> Node | None:
        return self.by_path.get(path)

    @property
    def model(self) -> str | None:
        return self.root.string("model")

    @property
    def compatible(self) -> list[str]:
        return self.root.compatible

    def is_fit(self) -> bool:
        images = self.root.child("images")
        return images is not None and any("data" in c.props or "data-offset" in c.props or "data-position" in c.props
                                          for c in images.children)

    def is_kernel_dtb(self) -> bool:
        return self.root.child("cpus") is not None and bool(self.root.compatible)


def header_at(buf: bytes, off: int = 0) -> dict | None:
    """Reads an FDT header at off, or None when it is not a plausible one."""
    if off + 40 > len(buf) or buf[off:off + 4] != FDT_MAGIC_BYTES:
        return None
    (magic, totalsize, off_struct, off_strings, off_rsv, version, last_comp,
     boot_cpu, size_strings, size_struct) = struct.unpack_from(">10I", buf, off)
    if not (40 <= totalsize <= MAX_FDT_SIZE):
        return None
    if version < 16 or version > 17 or last_comp > 17:
        return None
    if off_struct >= totalsize or off_strings > totalsize or off_rsv >= totalsize:
        return None
    if version >= 17 and (off_struct + size_struct > totalsize or off_strings + size_strings > totalsize):
        return None
    return dict(totalsize=totalsize, off_struct=off_struct, off_strings=off_strings, off_rsv=off_rsv,
                version=version, size_strings=size_strings if version >= 17 else totalsize - off_strings,
                size_struct=size_struct if version >= 17 else off_strings - off_struct)


def parse(buf: bytes, off: int = 0) -> Tree:
    h = header_at(buf, off)
    if h is None:
        raise FdtError("not a device tree")
    blob = bytes(buf[off:off + h["totalsize"]])
    if len(blob) < h["totalsize"]:
        raise FdtError("truncated device tree")
    strings = blob[h["off_strings"]:h["off_strings"] + h["size_strings"]]
    p = h["off_struct"]
    end = h["off_struct"] + h["size_struct"]
    root: Node | None = None
    cur: Node | None = None
    depth = 0
    while p + 4 <= end:
        tok = struct.unpack_from(">I", blob, p)[0]
        p += 4
        if tok == FDT_BEGIN_NODE:
            z = blob.find(b"\0", p, end)
            if z < 0:
                raise FdtError("unterminated node name")
            name = blob[p:z].decode("utf-8", "replace")
            p = (z + 1 + 3) & ~3
            n = Node(name=name, parent=cur)
            if cur is None:
                if root is not None:
                    raise FdtError("two roots")
                root = n
            else:
                cur.children.append(n)
            cur = n
            depth += 1
            if depth > 64:
                raise FdtError("too deep")
        elif tok == FDT_END_NODE:
            if cur is None:
                raise FdtError("unbalanced end")
            cur = cur.parent
            depth -= 1
        elif tok == FDT_PROP:
            if cur is None or p + 8 > end:
                raise FdtError("property outside a node")
            ln, nameoff = struct.unpack_from(">II", blob, p)
            p += 8
            if p + ln > end or nameoff >= len(strings):
                raise FdtError("property out of bounds")
            z = strings.find(b"\0", nameoff)
            pname = strings[nameoff:z if z >= 0 else len(strings)].decode("utf-8", "replace")
            cur.props[pname] = blob[p:p + ln]
            p = (p + ln + 3) & ~3
        elif tok == FDT_NOP:
            continue
        elif tok == FDT_END:
            break
        else:
            raise FdtError("bad token %#x" % tok)
    if root is None or depth != 0:
        raise FdtError("incomplete tree")
    return Tree(root=root, header=h, raw=blob)


def find_all(buf: bytes, base: int = 0):
    """Yields (offset, Tree) for every valid DTB in buf (offsets relative to base)."""
    i = 0
    while True:
        i = buf.find(FDT_MAGIC_BYTES, i)
        if i < 0:
            return
        h = header_at(buf, i)
        if h is not None and i + h["totalsize"] <= len(buf):
            try:
                t = parse(buf, i)
                yield base + i, t
                i += h["totalsize"]
                continue
            except FdtError:
                pass
        i += 4


# -- value rendering --------------------------------------------------------

_PRINTABLE = re.compile(rb"^[\x20-\x7e\t\n]*$")


def decode_strings(v: bytes) -> list[str] | None:
    """A property as a list of strings when it is one (nul-terminated, printable), else None."""
    if not v or v[-1:] != b"\0":
        return None
    parts = v[:-1].split(b"\0")
    if any(not s or not _PRINTABLE.match(s) for s in parts):
        return None
    return [s.decode("ascii") for s in parts]


# properties whose cells are <phandle args...> lists; the value is the provider's #cells property
PHANDLE_ARG_PROPS = {
    "clocks": "#clock-cells", "assigned-clocks": "#clock-cells", "assigned-clock-parents": "#clock-cells",
    "resets": "#reset-cells", "power-domains": "#power-domain-cells", "io-channels": "#io-channel-cells",
    "dmas": "#dma-cells", "phys": "#phy-cells", "sound-dai": "#sound-dai-cells", "iommus": "#iommu-cells",
    "interrupts-extended": "#interrupt-cells", "pwms": "#pwm-cells", "mboxes": "#mbox-cells",
    "thermal-sensors": "#thermal-sensor-cells", "cooling-device": "#cooling-cells", "gpios": "#gpio-cells",
    "nvmem-cells": None, "operating-points-v2": None, "remote-endpoint": None, "interrupt-parent": None,
    "monitored-battery": None, "backlight": None, "power-supply": None, "phy-handle": None,
    "memory-region": None, "trip": None, "rockchip,grf": None, "rockchip,pmu": None,
    "rockchip,pmugrf": None, "rockchip,cru": None, "ddc-i2c-bus": None, "cpu-idle-states": None,
    "next-level-cache": None, "rockchip,video-phy": None, "panel": None,
}


def _arg_spec(name: str):
    """'#xxx-cells' name, None for a plain phandle list, or False when the property has no phandles."""
    if name in PHANDLE_ARG_PROPS:
        return PHANDLE_ARG_PROPS[name]
    if name.endswith("-gpios") or name.endswith("-gpio"):
        return "#gpio-cells"
    if name.endswith("-supply") or re.fullmatch(r"pinctrl-\d+", name):
        return None
    return False


def render_value(tree: Tree, name: str, v: bytes, resolve=True) -> str:
    if not v:
        return ""
    if name in ("phandle", "linux,phandle"):
        return "<phandle>"
    strs = decode_strings(v)
    if strs is not None and name not in ("reg", "ranges") and not name.startswith("#"):
        return ", ".join('"%s"' % s for s in strs)
    if len(v) % 4:
        return "[" + v.hex(" ") + "]"
    cells = list(struct.unpack(">%dI" % (len(v) // 4), v))
    spec = _arg_spec(name) if resolve else False
    if spec is not False:
        out, i, ok = [], 0, True
        while i < len(cells):
            target = tree.by_phandle.get(cells[i])
            if target is None:
                ok = False
                break
            nargs = 0 if spec is None else (target.u32(spec) or 0)
            args = cells[i + 1:i + 1 + nargs]
            if len(args) != nargs:
                ok = False
                break
            out.append("&{%s}%s" % (target.path, "".join(" %#x" % a for a in args)))
            i += 1 + nargs
        if ok:
            return "<" + ", ".join(out) + ">"
    return "<" + " ".join("%#x" % c for c in cells) + ">"


def canonical_lines(tree: Tree, skip=("__symbols__", "__fixups__", "__local_fixups__")) -> list[str]:
    """The tree as sorted 'path: prop = value' lines with phandles resolved to paths."""
    lines = []
    for n in tree.root.walk():
        if any(seg in skip for seg in n.path.split("/")):
            continue
        lines.append("%s/" % n.path.rstrip("/") if n.path != "/" else "/")
        for k in sorted(n.props):
            if k in ("phandle", "linux,phandle"):
                continue
            lines.append("%s: %s = %s" % (n.path, k, render_value(tree, k, n.props[k])))
    return lines


def to_dts(tree: Tree) -> str:
    """A readable DTS-like rendering, for when dtc isn't installed."""
    out = ["/dts-v1/;", ""]

    def emit(n: Node, ind: int):
        pad = "\t" * ind
        out.append("%s%s {" % (pad, n.name or "/"))
        for k, v in n.props.items():
            val = render_value(tree, k, v, resolve=True)
            out.append("%s\t%s%s;" % (pad, k, (" = " + val) if val else ""))
        for c in n.children:
            emit(c, ind + 1)
        out.append("%s};" % pad)

    emit(tree.root, 0)
    return "\n".join(out) + "\n"
