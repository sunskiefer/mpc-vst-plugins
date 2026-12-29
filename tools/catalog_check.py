#!/usr/bin/env python3
"""Validate a release zip made by tools/release.py (or, for an addin, tools/release_addin.py or tools/release_devices.py) against the catalog spec
(docs/CATALOG_SPEC.md). Zips of the old layout (payload/, no "layout" field) are still accepted so the catalog can list earlier releases.

  tools/catalog_check.py dist/Name-1.2.0-mpc-armv7.zip [--catalog] [--json] [--expect-id ID] [--expect-repo O/N] [--require-portable]

Errors make the zip unfit for the catalog (exit 1); warnings need a human look. --catalog additionally requires
source_repo and license in the manifest. --json prints the version record the catalog builder stores.
Standard library only.
"""
import argparse
import hashlib
import html
import json
import os
import posixpath
import re
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import skin_compat  # noqa: E402
from user_files import user_files_problems  # noqa: E402
import deps  # noqa: E402
import package_controller  # noqa: E402

MAX_GLIBC_GEN2 = (2, 39)   # aarch64 (Gen2) runs MPC OS 3.x only, which has glibc 2.39, so there is no 2.x ceiling to respect
MAX_GLIBC = (2, 36)   # the newest glibc a catalog plugin may need: MPC OS 3.x and the Force have 2.39, the catalog toolchain (arm32v7/gcc:12) is 2.36.
# Above skin_compat.MAX_GLIBC_2X (2.32, MPC OS 2.x) it is listed as MPC OS 3.x only; it is not rejected.
SEMVER = re.compile(r"\d+\.\d+\.\d+")
ID = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
ADDIN_KEYS = ("ADDIN_ID", "ADDIN_NAME", "ADDIN_SO", "ADDIN_CONF", "ADDIN_FILES", "ADDIN_DONE", "ADDIN_NETWORK", "ADDIN_VERSION",
              "ADDIN_LOGIN", "ADDIN_WEB_PORT", "ADDIN_WEB_PORT_SETTING", "ADDIN_WEB_PATH", "ADDIN_REMOVE")
# ADDIN_WEB_PATH: /seg/ or /seg/seg/ (letters, digits . _ ~ -), no empty, . or .. segments (docs/ADDINS.md, "Declaring a web page")
ADDIN_WEB_PATH = re.compile(r"/(?:(?!\.\.?/)[A-Za-z0-9._~-]+/)+")
ADDIN_SCRIPTS = ("install.sh", "uninstall.sh", "addin-lib.sh")
ADDIN_FILE = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9._-]*")
# An addin of layout "devices": controller scripts and the programs they start, one folder in MPC's Devices folder (docs/ADDINS.md)
DEVICES_SCRIPTS = ("install.sh", "uninstall.sh", "devices-lib.sh")
DEVICES_MIN_OS = ("3.11",)   # the first MPC OS that reads controller scripts
DEVICES_FILE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]*")   # what install.sh and uninstall.sh read from SHA256SUMS
DEVICES_OWN = ("mpc-plugin.json", "SHA256SUMS", "INSTALL.md") + DEVICES_SCRIPTS   # the installer puts some of these in the folder
# the values install.sh reads from mpc-plugin.json with sed, which must read what a JSON parser reads
DEVICES_READ = ("id", "name", "version", "layout", "folder", "arch", "min_os")


ARCHES = ("armv7", "aarch64")   # armv7 = Gen1 MPC and Force (32-bit); aarch64 = Gen2 MPC (RK3588, 64-bit; docs/GEN2.md)


BOM = b"\xef\xbb\xbf"   # a UTF-8 BOM, which Windows editors and PowerShell add


# The newest skin format MPC reads, as version.xml's <uiversion> (the Akai SDK's tools/validate.py, UIVERSION_MAX). MPC refuses a
# plugin with a higher one: "Please update MPC 3 Software" (mpc-vst-jupe6 1.0.1 shipped 0.1.0.1).
UIVERSION_MAX = (0, 1, 0, 0)


def uiversion_problem(data):
    """A skin's version.xml -> why MPC would refuse it, or None. No <uiversion> (tools/release.py's skins) is fine."""
    m = re.search(rb"<uiversion>\s*(\d+(?:\.\d+)*)\s*</uiversion>", data)
    if not m:
        return None
    v = m.group(1).decode()
    if tuple(int(x) for x in (v.split(".") + ["0"] * 3)[:4]) <= UIVERSION_MAX:
        return None
    return ('version.xml uiversion %s is above %s: MPC will not load the plugin ("Please update MPC 3 Software")'
            % (v, ".".join(map(str, UIVERSION_MAX))))


def device_text(data):
    """The bytes a device-side sh/awk file needs: no BOM, LF line endings (see device_text_problems)."""
    if data.startswith(BOM):
        data = data[len(BOM):]
    return data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")


def device_text_problems(name, data):
    """Why a device cannot read these bytes (None when it can): its sh and awk stop at the first CR ("Unexpected
    token"), and a BOM is read as part of the first line. A released plugin_list.awk shipped with CRLF once."""
    if data.startswith(BOM):
        return "%s starts with a UTF-8 BOM; the device reads it as part of the first line" % name
    cr = data.count(b"\r")
    if cr:
        return "%s has %d CR (Windows) line endings; it runs on the device, which needs LF" % (name, cr)
    return None


def arm64(d):
    """Whether the bytes start an ELF file for a Gen2 device: 64-bit (EI_CLASS 2), little-endian, AArch64 (e_machine 183)."""
    return d[:4] == b"\x7fELF" and d[4:6] == b"\x02\x01" and int.from_bytes(d[18:20], "little") == 183


def arch_ok(d, arch):
    return arm64(d) if arch == "aarch64" else arm32(d)


def arm32(d):
    """Whether the bytes start an ELF file for MPC OS: 32-bit (EI_CLASS 1), little-endian (EI_DATA 1), ARM (e_machine 40)."""
    return d[:4] == b"\x7fELF" and d[4:6] == b"\x01\x01" and int.from_bytes(d[18:20], "little") == 40


def max_glibc(path):
    """The newest GLIBC_x.y[.z] symbol version the ELF file needs, as "x.y[.z]", from its version-needs section
    (never from a string search: a library may carry a version name as data without needing it). None if it needs
    none, or the file is not ELF."""
    with open(path, "rb") as f:
        return max_glibc_of(f.read())


def max_glibc_of(d):
    """max_glibc() for an ELF file's bytes."""
    if d[:4] != b"\x7fELF":
        return None
    bits64, little = d[4] == 2, d[5] == 1
    u16, u32 = (lambda o: int.from_bytes(d[o:o + 2], "little" if little else "big")), \
        (lambda o: int.from_bytes(d[o:o + 4], "little" if little else "big"))
    if bits64:
        shoff = int.from_bytes(d[40:48], "little" if little else "big")
        shentsize, shnum = u16(58), u16(60)
    else:
        shoff, shentsize, shnum = u32(32), u16(46), u16(48)
    sections = []
    for k in range(shnum):
        o = shoff + k * shentsize
        if bits64:
            sections.append((u32(o + 4), int.from_bytes(d[o + 24:o + 32], "little" if little else "big"),
                             int.from_bytes(d[o + 32:o + 40], "little" if little else "big"), u32(o + 40)))
        else:
            sections.append((u32(o + 4), u32(o + 16), u32(o + 20), u32(o + 24)))
    found = []
    for sh_type, off, size, link in sections:
        if sh_type != 0x6FFFFFFE or link >= len(sections):   # SHT_GNU_verneed, strings in its linked section
            continue
        str_off = sections[link][1]
        o = off
        while o < off + size:
            cnt, aux, nxt = u16(o + 2), u32(o + 8), u32(o + 12)
            a = o + aux
            for _ in range(cnt):
                name_off = str_off + u32(a + 8)
                name = d[name_off:d.index(b"\0", name_off)]
                m = re.fullmatch(rb"GLIBC_(\d+(?:\.\d+){1,2})", name)
                if m:
                    found.append(m[1].decode())
                nxa = u32(a + 12)
                if not nxa:
                    break
                a += nxa
            if not nxt:
                break
            o += nxt
    return max(found, key=lambda v: tuple(map(int, v.split(".")))) if found else None


# Calls a synth or effect has no reason to make. Flagged for a person to look at, never rejected (docs/CATALOG.md, "Validation").
RISKY_CALLS = {
    "network": ("socket", "connect", "bind", "listen", "accept", "getaddrinfo", "gethostbyname", "send", "sendto", "recv", "recvfrom"),
    "runs programs": ("system", "popen", "execl", "execlp", "execle", "execv", "execve", "execvp", "execvpe", "fork", "vfork",
                      "posix_spawn", "posix_spawnp", "clone"),
    "loads code at runtime": ("dlopen", "dlmopen"),
    "changes the system": ("mount", "umount", "umount2", "reboot", "setuid", "setgid", "chroot", "ptrace", "init_module"),
}


def dynamic_symbols(d):
    """[(name, defined, bind, type)] from an ELF file's dynamic symbol table. Empty if not ELF."""
    if d[:4] != b"\x7fELF":
        return []
    bits64, bo = d[4] == 2, ("little" if d[5] == 1 else "big")
    n = lambda o, k: int.from_bytes(d[o:o + k], bo)
    shoff, shentsize, shnum = (n(40, 8), n(58, 2), n(60, 2)) if bits64 else (n(32, 4), n(46, 2), n(48, 2))
    secs = []
    for k in range(shnum):
        o = shoff + k * shentsize
        secs.append((n(o + 4, 4), n(o + 24, 8), n(o + 32, 8), n(o + 40, 4)) if bits64 else
                    (n(o + 4, 4), n(o + 16, 4), n(o + 20, 4), n(o + 24, 4)))
    out = []
    for sh_type, off, size, link in secs:
        if sh_type != 11 or link >= len(secs):   # SHT_DYNSYM, names in its linked string table
            continue
        stroff, ent = secs[link][1], (24 if bits64 else 16)
        for o in range(off + ent, off + size, ent):   # entry 0 is the null symbol
            info = d[o + (4 if bits64 else 12)]
            name_off = stroff + n(o, 4)
            out.append((d[name_off:d.index(b"\0", name_off)].decode(errors="replace"),
                        n(o + (6 if bits64 else 14), 2) != 0, info >> 4, info & 0xf))
    return out


def imported_symbols(d):
    """The undefined (imported) names in an ELF file's dynamic symbol table: what it asks the system for. Empty if not ELF."""
    return {name for name, defined, _, _ in dynamic_symbols(d) if not defined}


# What a statically linked C/C++ runtime exports from a library built without -fvisibility=hidden: never something MPC's own code is
# being replaced with, and shared by every such addin, so not a hook.
RUNTIME_PREFIXES = ("_ZNSt", "_ZNKSt", "_ZSt", "_ZNSs", "_ZNKSs", "_ZNSi", "_ZNSo", "_ZN9__gnu_cxx", "_ZNK9__gnu_cxx", "_ZN10__cxxabiv1",
                    "_ZNK10__cxxabiv1", "_ZdlPv", "_ZdaPv", "_Znwj", "_Znwm", "_Znaj", "_Znam",
                    "__cxa_", "__gxx_", "__gnu_", "_Unwind_", "__aeabi_", "__gcc_", "__cxx")


def exported_functions(d):
    """The functions an ELF file defines for others (global or weak; not the linker's _init/_fini, data, or a bundled C++ runtime's
    RUNTIME_PREFIXES). For a library MPC preloads these are what it replaces in MPC: a name another preloaded library also defines
    resolves to whichever comes first in LD_PRELOAD."""
    return {name for name, defined, bind, typ in dynamic_symbols(d)
            if defined and bind in (1, 2) and typ in (2, 10) and name not in ("_init", "_fini")   # GLOBAL/WEAK; FUNC/IFUNC
            and not name.startswith(RUNTIME_PREFIXES)}


def passes_calls_on(d):
    """Does a preloaded library look like it hands a hooked call on to the next definition? It must look the next one up (dlsym or
    dlvsym, as dlsym(RTLD_NEXT, ...) does), and not open libasound itself (dlopen plus the library's name: it would call the real
    library and skip any addin between). A heuristic from the imports: it says nothing about how each hook is written."""
    imp = imported_symbols(d)
    return bool(imp & {"dlsym", "dlvsym"}) and not ("dlopen" in imp and b"libasound.so" in d)


def risky_calls(d, loading_alone=False):
    """{category: [names]} for the RISKY_CALLS an ELF file imports. Empty when runtime code loading is the only one, unless loading_alone."""
    imp = imported_symbols(d)
    r = {c: sorted(imp.intersection(names)) for c, names in RISKY_CALLS.items() if imp.intersection(names)}
    # dlopen alone is too common (toolchains and runtimes import it) to mean anything; it is kept next to other calls
    return {} if set(r) == {"loads code at runtime"} and not loading_alone else r


def parse_addin_manifest(text):
    """addin.manifest -> {key: value}. install.sh sources it as root, so only plain assignments of the known keys are allowed:
    KEY=bare, KEY="text" or KEY='text' (no $, backquote or backslash), comments and blank lines. Raises ValueError."""
    out = {}
    for n, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        m = re.fullmatch(r"""([A-Z_]+)=("[^"$`\\]*"|'[^']*'|[A-Za-z0-9._/:,+-]*)(\s+#.*)?\s*""", line)
        if not m or m.group(1) not in ADDIN_KEYS:
            raise ValueError("addin.manifest line %d is not a plain assignment of a known key: %r" % (n, line))
        v = m.group(2)
        out[m.group(1)] = v[1:-1] if v[:1] in ("'", '"') else v
    return out


def addin_manifest_problems(am):
    """The values the installer and the gateway read from addin.manifest that parse_addin_manifest doesn't check: a list of
    problems (empty when fine)."""
    out = []
    if am.get("ADDIN_NETWORK", "") not in ("", "0", "1"):
        out.append("ADDIN_NETWORK must be 1 or empty")
    if am.get("ADDIN_LOGIN", "") not in ("", "0", "1"):
        out.append("ADDIN_LOGIN must be 1 or empty")
    port, setting, path = (am.get(k, "") for k in ("ADDIN_WEB_PORT", "ADDIN_WEB_PORT_SETTING", "ADDIN_WEB_PATH"))
    if port and not (port.isdigit() and 1 <= int(port) <= 65535):
        out.append("ADDIN_WEB_PORT must be a port number (1-65535)")
    if (setting or path) and not port:
        out.append("ADDIN_WEB_PORT_SETTING and ADDIN_WEB_PATH need ADDIN_WEB_PORT")
    if setting and not re.fullmatch(r"[A-Za-z0-9_.-]+", setting):
        out.append("ADDIN_WEB_PORT_SETTING must be a settings key (letters, digits, _ . -)")
    if setting and not am.get("ADDIN_CONF"):
        out.append("ADDIN_WEB_PORT_SETTING needs ADDIN_CONF (the settings file it is read from)")
    if path and not ADDIN_WEB_PATH.fullmatch(path):
        out.append("ADDIN_WEB_PATH must start and end with / (like /files/), with letters, digits and . _ ~ - between")
    rm = am.get("ADDIN_REMOVE", "")
    if rm and rm not in am.get("ADDIN_FILES", "").split():
        out.append("ADDIN_REMOVE must be one of ADDIN_FILES (the script uninstall.sh runs)")
    return out


def newest_glibc(elfs):
    """The newest glibc any of these ELF files (their bytes) needs, or None."""
    return max(filter(None, map(max_glibc_of, elfs)), key=lambda v: tuple(map(int, v.split("."))), default=None)


def devices_problems(m, files):
    """Problems of a zip of layout "devices", beyond what every zip is checked for. m: its manifest, files: {path in the zip: bytes}."""
    folder, out = m.get("folder"), []
    if not isinstance(folder, str) or not package_controller.PLAIN.fullmatch(folder):
        return ["folder %r must use letters, digits, - _ + only" % folder]
    base = folder + "/"
    lists = {k: m.get(k) for k in ("scripts", "native", "files")}
    for k, v in lists.items():
        if not isinstance(v, list) or not v or not all(isinstance(x, str) for x in v) or len(set(v)) != len(v):
            return ["%s must be a list of different names, with at least one" % k]
    here = {f[len(base):]: d for f, d in files.items() if f.startswith(base)}
    for f in sorted(set(files) - {base + f for f in here} - set(DEVICES_OWN)):
        out.append("unexpected file %s (a devices package is the installer, mpc-plugin.json, INSTALL.md and the folder %s)" % (f, folder))
    if set(lists["files"]) != set(here):
        out.append("files does not list what is in %s: %s" % (folder, ", ".join(sorted(set(lists["files"]) ^ set(here)))))
    own = {f.lower() for f in DEVICES_OWN}
    for f in sorted(here):
        if not DEVICES_FILE.fullmatch(f) or f.lower() in own or f.lower().endswith((".new", ".")) or ".edited-" in f:
            out.append("bad file name %r: letters, digits, . _ + - only, no sub-folders, and none of the installer's own names" % f)
    if len({f.lower() for f in here}) != len(here):   # a FAT or exFAT card holds only one of them
        out.append("two files in %s have names that differ only in upper and lower case" % folder)
    out += ["%s: write the extension in lower case" % f for f in sorted(here) if f.lower().endswith((".ini", ".lua")) and not f.endswith((".ini", ".lua"))]
    # the scripts: each .lua is named by one .ini, and is source
    inis, named = sorted(f for f in here if f.endswith(".ini")), []
    for f in inis:
        errs, _, script = package_controller.ini_problems(f, here[f], here, strict=True)
        out += errs
        if script:
            named.append(script)
    luas = sorted(f for f in here if f.lower().endswith(".lua"))
    if sorted(named) != luas:
        out.append("each .lua needs one .ini that names it: the .ini files name %s, the folder has %s" % (", ".join(sorted(named)) or "none", ", ".join(luas) or "none"))
    if sorted(x + ".lua" for x in lists["scripts"]) != luas:
        out.append("scripts must be the names of the .lua files without .lua: %s" % ", ".join(f[:-4] for f in luas))
    for f in luas:
        if not package_controller.PLAIN.fullmatch(f[:-4]):
            out.append("the script name %r must use letters, digits, - _ + only" % f[:-4])
        if package_controller.not_lua_source(here[f]):
            out.append("%s does not look like Lua source (binary or over 2 MB)" % f)
    out += ["%s is compiled Lua: ship the source" % f for f, d in sorted(here.items()) if d[:4] == b"\x1bLua"]
    # the programs: every ELF file, for this CPU, and dynamically linked, so that the calls it makes can be read (risky_calls)
    elfs = {f: d for f, d in here.items() if d[:4] == b"\x7fELF"}
    if set(lists["native"]) != set(elfs):
        out.append("native must list every ELF file: %s" % (", ".join(sorted(set(lists["native"]) ^ set(elfs)))))
    for f, d in sorted(elfs.items()):
        if not arch_ok(d, m.get("arch")):
            out.append("%s is not a %s file (manifest arch %s)" % (f, "64-bit ARM" if m.get("arch") == "aarch64" else "32-bit ARM", m.get("arch")))
        elif max_glibc_of(d) is None or not imported_symbols(d):
            out.append("%s is statically linked, or its symbol table is gone: link it dynamically against glibc, so the calls it makes can be checked" % f)
    if m.get("max_glibc") != newest_glibc(elfs.values()):
        out.append("max_glibc is %r, the programs need %r" % (m.get("max_glibc"), newest_glibc(elfs.values())))
    if m.get("min_os") not in DEVICES_MIN_OS:
        out.append("min_os must be %s" % " or ".join(DEVICES_MIN_OS))
    out += ["%s does not apply to a devices addin" % k for k in ("so", "conf", "user_data", "user_files", "depends", "conflicts") if k in m]
    # install.sh reads these with sed, one "key": "value" per line
    text = files["mpc-plugin.json"].decode(errors="replace")
    for k in DEVICES_READ:
        got = re.findall(r'(?m)^  "%s": "([^"\\\n]*)",?$' % k, text)
        if got != [m.get(k)]:
            out.append("the installer cannot read %s from mpc-plugin.json: write it with tools/release_devices.py" % k)
    problem = device_text_problems("mpc-plugin.json", files["mpc-plugin.json"])
    return out + ([problem] if problem else [])


PREVIOUS_TEMPLATES = os.path.join(HERE, "release", "previous")   # retired installer templates a maintainer still accepts (docs/RELEASING.md)


def render_installer(text, sub):
    """Fill an installer template's @PLACEHOLDERS@. On the line that assigns them (NAME='...'; SKIN='...'; ...) the plugin and folder
    names sit inside single quotes, so an apostrophe in one ("L'Cronx - VST - MAKINA") is written '\\'' there; elsewhere (comments,
    messages) values go in as they are. release.py and the check below both use this, so a name with an apostrophe renders the same."""
    out = []
    for line in text.split("\n"):
        assign = line.startswith("NAME='")
        for k, v in sub.items():
            line = line.replace(k, v.replace("'", "'\\''") if assign and k in ("@NAME@", "@SKIN@") else v)
        out.append(line)
    return "\n".join(out)


def template_variants(script, sub=""):
    """Paths of the templates a release's installer script may match: this repo's current one first, then the same script in each
    tools/release/previous/<date>/ (sub: "addin" or "devices" for those layouts' scripts). Missing files are skipped; an empty list means no template to compare."""
    out = [os.path.join(HERE, "release", sub, script)]
    if os.path.isdir(PREVIOUS_TEMPLATES):
        out += [os.path.join(PREVIOUS_TEMPLATES, d, sub, script) for d in sorted(os.listdir(PREVIOUS_TEMPLATES))]
    return [p for p in out if os.path.exists(p)]


ESCAPED_META = "written XML-escaped"   # in the error check() gives for a plugin-meta.xml file= that is only wrong in that way (#1816)


def repair_escaped_meta(zpath, dest):
    """Copy zpath to dest with plugin-meta.xml's file= unescaped (L&#x27;Cronx -> L'Cronx) and its SHA256SUMS line updated, nothing
    else touched (members, order, modes and timestamps stay). The zips release.py wrote before #1816 have it escaped, and their
    install.sh rolls back on it. -> True when it changed something, False (dest not written) when there was nothing to repair or the
    unescaped name could not be written as it is (& < ")."""
    with zipfile.ZipFile(zpath) as zin:
        infos = list(zin.infolist())
        data = {i.filename: zin.read(i.filename) for i in infos}
    metas = [n for n in data if n.count("/") == 3 and n.split("/")[1] == "portable" and n.endswith("/plugin-meta.xml")]
    sums = [n for n in data if n.count("/") == 1 and n.endswith("/SHA256SUMS")]
    if len(metas) != 1 or len(sums) != 1:
        return False
    top = sums[0].split("/")[0]
    text = data[metas[0]].decode()
    m = re.search(r'(\sfile=")([^"]*)(")', text)
    fixed = html.unescape(m.group(2)) if m else None
    if not m or fixed == m.group(2) or any(c in fixed for c in '&<"'):
        return False
    data[metas[0]] = (text[:m.start(2)] + fixed + text[m.end(2):]).encode()
    lines = []
    for line in data[sums[0]].decode().splitlines():
        h, _, f = line.partition("  ")
        lines.append("%s  %s" % (hashlib.sha256(data[metas[0]]).hexdigest(), f) if top + "/" + f == metas[0] else line)
    data[sums[0]] = ("\n".join(lines) + "\n").encode()
    with zipfile.ZipFile(dest, "w") as zout:
        for i in infos:
            zout.writestr(i, data[i.filename])
    return True


def check(zpath, catalog=False, expect_id=None, expect_repo=None, require_portable=False):
    errors, warnings = [], []
    err, warn = errors.append, warnings.append
    with zipfile.ZipFile(zpath) as z:
        names = [i.filename for i in z.infolist()]
        for n in names:
            if n.startswith("/") or ".." in n.split("/") or "\\" in n:
                err("unsafe path in zip: %r" % n)
        if errors:
            return errors, warnings, None
        tops = {n.split("/")[0] for n in names}
        if len(tops) != 1:
            err("zip must contain exactly one top folder, found %s" % sorted(tops))
            return errors, warnings, None
        top = tops.pop()
        files = {n[len(top) + 1:]: z.read(n) for n in names if not n.endswith("/") and not
                 (z.getinfo(n).external_attr >> 16) & 0o170000 == 0o120000}
        links = [n for n in names if (z.getinfo(n).external_attr >> 16) & 0o170000 == 0o120000]
        for n in links:
            t = z.read(n).decode(errors="replace")
            if t.startswith("/") or not posixpath.normpath(posixpath.join(posixpath.dirname(n), t)).startswith(top + "/"):
                err("symlink %s points outside the package: %s" % (n, t))

    # The device's sh, awk and sha256sum stop at a CR and read a BOM as part of the first line: a released
    # plugin_list.awk shipped with CRLF once and the device's awk stopped at its first line of code (docs/RELEASING.md).
    for f in ("install.sh", "uninstall.sh", "devices-lib.sh", "plugin_list.awk", "SHA256SUMS", "MODES"):
        if f in files:
            problem = device_text_problems(f, files[f])
            if problem:
                err("device-side text: " + problem)
    for f, data in sorted(files.items()):   # a payload's own scripts: the plugin may run them on the device
        if "/" in f and f.rsplit("/", 1)[-1].lower().endswith((".sh", ".awk")):
            problem = device_text_problems(f, data)
            if problem:
                warn("device-side text: " + problem)

    for f, data in sorted(files.items()):   # the skin's version.xml, in both layouts
        parts = f.split("/")
        if parts[-1] == "version.xml" and (parts[0], len(parts)) in (("portable", 3), ("payload", 4)):
            problem = uiversion_problem(data)
            if problem:
                err("%s: %s" % (f, problem))

    if "mpc-plugin.json" not in files:
        err("missing mpc-plugin.json")
        return errors, warnings, None
    try:
        m = json.loads(files["mpc-plugin.json"])
    except ValueError as e:
        err("mpc-plugin.json is not valid JSON: %s" % e)
        return errors, warnings, None
    # Releases made before the portable layout (no "layout" field) keep validating so the catalog can list their history.
    legacy = m.get("layout") is None
    if legacy:
        # require_portable (--require-portable): a newly listed release must be the plugin folder; history keeps validating
        (err if require_portable else warn)("old layout (payload/, installs the .so to /sdcard/vst, no \"layout\" field): "
                                            "re-release with the current tools/release.py (docs/RELEASING.md)")
    addin = m.get("layout") == "addin"   # a library MPC preloads (tools/release_addin.py), not a plugin
    devices = m.get("layout") == "devices"   # controller scripts with the programs they start (tools/release_devices.py)
    needs = (("addin.manifest",) + ADDIN_SCRIPTS if addin else DEVICES_SCRIPTS if devices else
             ("install.sh", "uninstall.sh", "plugin_list.awk")) + ("INSTALL.md", "SHA256SUMS")
    for need in needs + (("plugin.xml",) if legacy else ()):
        if need not in files:
            err("missing " + need)
    if legacy and "plugin.xml" not in files:
        return errors, warnings, None
    if not legacy and m.get("layout") not in ("portable", "addin", "devices"):
        err("unknown layout %r" % m.get("layout"))
        return errors, warnings, None

    if m.get("schema") != 1:
        err("unsupported manifest schema %r" % m.get("schema"))
    keys = ("id", "name", "version", "kind", "arch", "param_compat") + (() if devices else ("so",))
    for k in keys + (() if addin or devices else ("uid", "skin")) + (("so_dir",) if legacy else () if addin else ("folder",)):
        if m.get(k) in (None, ""):
            err("manifest missing " + k)
    if errors:
        return errors, warnings, None
    if not ID.fullmatch(m["id"]):
        err("bad id %r" % m["id"])
    if not SEMVER.fullmatch(m["version"]):
        err("version %r is not X.Y.Z" % m["version"])
    elif m["param_compat"] != int(m["version"].split(".")[0]):
        err("param_compat must equal the major version")
    if (addin or devices) and m["kind"] != "addin":
        err("an addin's kind must be addin")
    elif not (addin or devices) and m["kind"] not in ("instrument", "effect"):
        err("kind must be instrument or effect")
    if m["arch"] not in ARCHES:
        err("arch is %s, catalog takes %s" % (m["arch"], " or ".join(ARCHES)))
    if m.get("max_glibc"):
        need = tuple(int(x) for x in m["max_glibc"].split(".")[:2])
        limit = MAX_GLIBC_GEN2 if m["arch"] == "aarch64" else MAX_GLIBC
        if need > limit:
            err("needs GLIBC %s, limit is %d.%d (MPC OS 3.x has 2.39)" % (m["max_glibc"], *limit))
        elif need > skin_compat.MAX_GLIBC_2X and m["arch"] == "armv7" and not devices:   # which needs MPC OS 3.11 anyway
            warn("needs GLIBC %s: listed as MPC OS 3.x only (MPC OS 2.x has about 2.32; build with arm32v7/gcc:11-bullseye to reach it)" % m["max_glibc"])
    else:
        warn("max_glibc not recorded")
    if expect_id and m["id"] != expect_id:
        err("manifest id %r != registry id %r" % (m["id"], expect_id))
    if expect_repo and (m.get("source_repo") or "").lower() != expect_repo.lower():
        err("manifest source_repo %r != registry repo %r" % (m.get("source_repo"), expect_repo))
    for k in ("source_repo", "license"):
        if not m.get(k):
            (err if catalog else warn)("manifest has no " + k)
    if m.get("source_repo") and not re.fullmatch(r"[\w.-]+/[\w.-]+", m["source_repo"]):
        err("source_repo must be owner/name")
    for problem in deps.check_lists(m.get("depends"), m.get("conflicts"), m["id"]):   # absent = the registry entry decides (catalog_build.py)
        err("manifest " + problem)

    # payload
    entry = None
    if legacy:
        so_rel = "payload/vst/" + m["so"]
        if so_rel not in files:
            err("missing " + so_rel)
        elif files[so_rel][:4] != b"\x7fELF":
            err(m["so"] + " is not an ELF file")
        elif not arm32(files[so_rel]):
            err(m["so"] + " is not a 32-bit ARM library")
        skin = "payload/Synths/%s/" % m["skin"]
        for need in ("version.xml", "Plugin Skins/TUI.json"):
            if skin + need not in files:
                err("skin is missing " + need)
        for e in m.get("extras", []):
            if not any(f == "payload/vst/" + e or f.startswith("payload/vst/" + e + "/") for f in files):
                err("extra %s listed but not in payload" % e)
        entry = files["plugin.xml"].decode(errors="replace")
        attr = {k: html.unescape(v) for k, v in re.findall(r'(\w+)="([^"]*)"', entry)}
        if attr.get("file") != posixpath.join(m["so_dir"], m["so"]):
            err("plugin.xml file=%r doesn't match so_dir/so" % attr.get("file"))
        if attr.get("uid", "").lower() != str(m["uid"]).lower():
            err("plugin.xml uid %r != manifest uid %r" % (attr.get("uid"), m["uid"]))
        if attr.get("name") != m["name"]:
            err("plugin.xml name doesn't match the manifest")

        # portable layout (optional): one folder with the skin, the same .so, extras and a plugin-meta.xml using %payload-path%
        portable = m.get("portable")
        if portable:
            expect = "portable/" + m["skin"]
            if portable != expect:
                err("portable must be %r, not %r" % (expect, portable))
            else:
                base = portable + "/"
                for need in ("version.xml", "Plugin Skins/TUI.json", "plugin-meta.xml", m["so"]):
                    if base + need not in files:
                        err("portable folder is missing " + need)
                if base + m["so"] in files and so_rel in files and files[base + m["so"]] != files[so_rel]:
                    err("portable %s differs from payload/vst/%s" % (m["so"], m["so"]))
                for e in m.get("extras", []):
                    if not any(f == base + e or f.startswith(base + e + "/") for f in files):
                        err("portable folder is missing extra " + e)
                meta = files.get(base + "plugin-meta.xml", b"").decode(errors="replace").strip()
                want_file = "%%payload-path%%/%s/%s" % (m["skin"], m["so"])
                mattr = dict(re.findall(r'(\w+)="([^"]*)"', meta))
                if meta and mattr.get("file") != want_file:
                    err("plugin-meta.xml file=%r, expected %r" % (mattr.get("file"), want_file))
                norm = lambda x: re.sub(r'(\s)file="[^"]*"', r'\1file=""', x.strip())
                if meta and norm(meta) != norm(entry):
                    err("plugin-meta.xml differs from plugin.xml apart from file=")

    elif addin:
        # every file at the top: the installer, addin.manifest, the .so, its settings and data files; nothing else
        try:
            am = parse_addin_manifest(files["addin.manifest"].decode(errors="replace"))
        except ValueError as e:
            err(str(e))
            am = None
        for problem in addin_manifest_problems(am or {}):
            err("addin.manifest: " + problem)
        conf, extra = m.get("conf") or "", m.get("files") or []
        own = [m["so"]] + ([conf] if conf else []) + list(extra)
        for f in own:
            if not isinstance(f, str) or not ADDIN_FILE.fullmatch(f) or f in needs:
                err("bad addin file name %r" % f)
            elif f not in files:
                err("missing " + f)
        if files.get(m["so"], b"\x7fELF")[:4] != b"\x7fELF":
            err(m["so"] + " is not an ELF file")
        elif m["so"] in files and not arch_ok(files[m["so"]], m["arch"]):
            err(m["so"] + " is not a %s library (manifest arch %s)" % ("64-bit ARM" if m["arch"] == "aarch64" else "32-bit ARM", m["arch"]))
        if not m["so"].endswith(".so"):
            err("so must be a .so")
        for f in sorted(set(files) - set(needs) - set(own) - {"mpc-plugin.json"}):
            err("unexpected file %s (an addin package is the installer, addin.manifest, mpc-plugin.json and the files it names)" % f)
        if am is not None:
            want = {"ADDIN_ID": m["id"], "ADDIN_NAME": m["name"], "ADDIN_SO": m["so"], "ADDIN_CONF": conf,
                    "ADDIN_FILES": " ".join(extra), "ADDIN_VERSION": m["version"]}
            for k, v in want.items():
                got = am.get(k, "")
                if k == "ADDIN_NAME" and not got:
                    got = am.get("ADDIN_ID", "")
                if " ".join(got.split()) != v:
                    err("addin.manifest %s=%r but mpc-plugin.json says %r" % (k, got, v))
        if m.get("user_data") not in ([conf] if conf else [], None):
            err("an addin's user_data is its settings file only")

    elif devices:
        for n in links:
            err("a devices package has no links: %s" % n)
        for n in names:   # install.sh takes a folder in there for damage
            if n.endswith("/") and n not in (top + "/", "%s/%s/" % (top, m.get("folder"))):
                err("a devices package has no sub-folders: %s" % n)
        for problem in devices_problems(m, files):
            err(problem)

    else:
        # the plugin folder: skin, the .so, extras and a plugin-meta.xml using %payload-path%
        expect = "portable/" + m["skin"]
        if m["folder"] != expect:
            err("folder must be %r, not %r" % (expect, m["folder"]))
        else:
            base = m["folder"] + "/"
            for need in ("version.xml", "Plugin Skins/TUI.json", "plugin-meta.xml", m["so"]):
                if base + need not in files:
                    err("plugin folder is missing " + need)
            if files.get(base + m["so"], b"\x7fELF")[:4] != b"\x7fELF":
                err(m["so"] + " is not an ELF file")
            elif base + m["so"] in files and not arch_ok(files[base + m["so"]], m["arch"]):
                err(m["so"] + " is not a %s library (manifest arch %s)" % ("64-bit ARM" if m["arch"] == "aarch64" else "32-bit ARM", m["arch"]))
            for e in m.get("extras", []):
                if not any(f == base + e or f.startswith(base + e + "/") for f in files):
                    err("extra %s listed but not in the plugin folder" % e)
            entry = files.get(base + "plugin-meta.xml", b"").decode(errors="replace").strip()
            attr = {k: html.unescape(v) for k, v in re.findall(r'(\w+)="([^"]*)"', entry)}
            want_file = "%%payload-path%%/%s/%s" % (m["skin"], m["so"])
            # file= as written, not unescaped: install.sh greps MPC.settings for the plain path or the path with & < > " escaped
            # (FILE_X), so any other escape (L&#x27;Cronx) installs, finds no entry by file and rolls back (#1816); an older install.sh
            # has no FILE_X, so a name that needs those escapes (Found & Lost) is refused for it
            raw_file = dict(re.findall(r'(\w+)="([^"]*)"', entry)).get("file")
            minimal = html.escape(want_file, quote=False).replace('"', "&quot;")   # & < > " escaped, what release.py writes
            if entry and raw_file not in (want_file, minimal):
                err("plugin-meta.xml file=%r, expected %r%s" % (raw_file, want_file, " (" + ESCAPED_META + ": install.sh can't find "
                    "the entry it adds and rolls back; rebuild with a current tools/release.py)" if attr.get("file") == want_file else ""))
            elif entry and raw_file != want_file and b"FILE_X=" not in files.get("install.sh", b""):
                err("plugin-meta.xml file= has XML-escaped characters (%s) that this zip's install.sh can't match, so the install rolls "
                    "back (#1816); rebuild with a current tools/release.py" % raw_file)
            if entry and attr.get("uid", "").lower() != str(m["uid"]).lower():
                err("plugin-meta.xml uid %r != manifest uid %r" % (attr.get("uid"), m["uid"]))
            if entry and attr.get("name") != m["name"]:
                err("plugin-meta.xml name doesn't match the manifest")
            # MPC OS 3.10.1+: "VST2 Plugins/<Manufacturer> - VST - <Name>/plugin.json" (Akai's folder format) lists the plugin
            pjb = files.get(base + "plugin.json")
            if pjb is None:
                (err if m.get("vst2") else warn)("no plugin.json in the plugin folder: MPC OS 3.10.1 and later will not list it from a VST2 Plugins folder")
            else:
                try:
                    pj = json.loads(pjb)
                except ValueError:
                    pj = None
                    err("plugin.json is not valid JSON")
                if isinstance(pj, dict):
                    key = "file64" if m["arch"] == "aarch64" else "file32"
                    if pj.get("format") != "vst2":
                        warn("plugin.json has no \"format\": \"vst2\" (Akai's plugin.json schema requires it; MPC OS 3.10.1 lists it without, for now)")
                    if "%s - VST - %s" % (pj.get("manufacturer"), pj.get("name")) != m["skin"]:
                        err("plugin.json manufacturer/name do not make the folder name %r" % m["skin"])
                    uid = str(pj.get("uid", ""))
                    try:
                        uidn = int(uid, 16) if uid.lower().startswith("0x") else int(uid) if uid.isdigit() else int.from_bytes(uid.encode("latin-1"), "big") if len(uid) == 4 else -1
                    except ValueError:
                        uidn = -1
                    if uidn != int(str(m["uid"]), 16):
                        err("plugin.json uid %r is not the manifest uid %s" % (uid, m["uid"]))
                    if pj.get(key) != m["so"]:
                        err("plugin.json %s must be %r (the .so at the folder root), not %r" % (key, m["so"], pj.get(key)))
                    if not isinstance(pj.get("numOutputs", 2), int) or pj.get("numOutputs", 2) <= 0:
                        err("plugin.json numOutputs must be more than 0 (MPC does not list a plugin with none)")
                    if pj.get("kind", "instrument") not in ("instrument", "effect"):
                        err("plugin.json kind must be instrument or effect")
            for e in m.get("extras", []):
                if not re.fullmatch(r"[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+)*", e) or ".." in e.split("/"):
                    err("bad extra path %r" % e)
            for f, data in files.items():   # MPC draws an image taller than 16384 px wrongly (another user's report, not yet reproduced here)
                if f.startswith(base + "Plugin Skins/") and f.endswith(".png") and data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
                    h = int.from_bytes(data[20:24], "big")
                    if h > 16384:
                        warn("%s is %d px tall; keep skin images under 16384 px (fewer or smaller filmstrip frames)" % (f[len(base):], h))

    for d in m.get("user_data", []):
        if not re.fullmatch(r"[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+)*", d) or ".." in d.split("/"):
            err("bad user_data path %r" % d)
    for p in user_files_problems(m.get("user_files", []), m.get("user_data", [])):
        err("user_files: " + p)
    # checksums: every file listed and matching, nothing unlisted
    listed = {}
    for line in files.get("SHA256SUMS", b"").decode().splitlines():
        h, _, f = line.partition("  ")
        listed[f] = h
    for f, data in files.items():
        if f == "SHA256SUMS":
            continue
        if f not in listed:
            err("not in SHA256SUMS: " + f)
        elif hashlib.sha256(data).hexdigest() != listed[f]:
            err("checksum mismatch: " + f)
    for f in listed:
        if f not in files:
            err("SHA256SUMS lists a missing file: " + f)

    # installer: regenerate from the current template and compare (releases of the old layout were made by older templates)
    so = m.get("so") or ""   # a devices addin has none
    sub = {"@NAME@": m["name"], "@SO_NAME@": so, "@SKIN@": m.get("skin", ""),
           "@EXTRAS@": " ".join("'%s'" % e for e in m.get("extras", [])), "@VERSION@": m["version"],
           "@UID@": str(m.get("uid", "")), "@LEGACY_SO@": "/sdcard/vst/" + posixpath.basename(so), "@USER_DATA@": " ".join(m.get("user_data", [])),
           "@RETIRE@": ":".join(m.get("retire", [])), "@ID@": str(m.get("id", "")), "@MIN_OS@": str(m.get("min_os", ""))}
    for script in ([] if legacy else ADDIN_SCRIPTS if addin else DEVICES_SCRIPTS if devices else ("install.sh", "uninstall.sh")):
        tpls = template_variants(script, "addin" if addin else "devices" if devices else "")
        if tpls and script in files:
            def rendered(tpl):
                with open(tpl, encoding="utf-8") as f:
                    return render_installer(f.read(), sub).encode()
            if not any(rendered(t) == files[script] for t in tpls):
                warn("%s differs from this repo's current template (older release tool, or modified): review it" % script)
    canon = os.path.join(HERE, "release", "plugin_list.awk")
    if os.path.exists(canon) and "plugin_list.awk" in files and open(canon, "rb").read() != files["plugin_list.awk"]:
        warn("plugin_list.awk differs from this repo's current copy: review it")

    # Which MPC OS generations it works on, from its library and its skin (docs/OS2_SKINS.md). Computed here, never taken on trust: a
    # manifest's os_compat may only narrow it (a developer holding a plugin back), and a claim of 2.x that the check cannot confirm is an error.
    os_gens, os_why = None, []
    if not addin and not devices:
        sbase = ("payload/Synths/%s/" % m["skin"]) if legacy else (m["folder"] + "/")
        try:
            tui = json.loads(files["%sPlugin Skins/TUI.json" % sbase]) if "%sPlugin Skins/TUI.json" % sbase in files else None
            qraw = files.get("%sPlugin Skins/Q-Links.json" % sbase)
            qlinks = json.loads(qraw) if qraw else None
        except ValueError:
            tui = qlinks = None
        os_gens, os_why = skin_compat.os_compat(m.get("max_glibc"), tui, qlinks)
        claim = m.get("os_compat")
        if claim is not None:
            if claim not in (["2.x", "3.x"], ["3.x"]):
                err('os_compat must be ["2.x", "3.x"] or ["3.x"], not %r' % (claim,))
            elif "2.x" in claim and "2.x" not in os_gens:
                err("os_compat claims 2.x but the check does not confirm it: " + "; ".join(os_why[:3]))
            else:
                os_gens = [g for g in os_gens if g in claim]

    # does the installer understand -n (the caller stops and starts MPC)? An installer that does not restarts MPC by itself, so a batch
    # installer must run it separately (docs/RELEASING.md). Releases of the old layout have no -n.
    defer = (not legacy) and b"DEFER=" in files.get("install.sh", b"")
    flags = {}
    for name, data in sorted(files.items()):
        r = risky_calls(data, loading_alone=devices)   # what it loads runs as root, and could make any call
        if devices and data[:2] == b"#!" and name not in DEVICES_SCRIPTS:   # its calls can't be read from a symbol table: a person reads it
            r = {"runs programs": ["#! script"]}
        if r:
            flags[name] = r
            warn("%s calls %s: flagged for manual review (the author can explain why)" % (
                name, "; ".join("%s (%s)" % (c, ", ".join(v)) for c, v in r.items())))
    record = {
        "version": m["version"], "size": os.path.getsize(zpath), "defer": defer,
        "sha256": hashlib.sha256(open(zpath, "rb").read()).hexdigest(),
        "param_compat": m["param_compat"], "max_glibc": m.get("max_glibc"), "cpu": m.get("cpu"),
        "requires": (m.get("requires") or "").strip(),   # the author's one line of extra requirements (release.py --requires)
        "manifest": m,
    }
    if flags:
        record["flags"] = flags
    if addin:   # what its preloaded library replaces in MPC (its helper programs don't count); catalog_build.py compares these (hook_overlaps_of)
        lib = files.get(m.get("so") or "", b"")
        record["hooks"] = sorted(exported_functions(lib))
        record["chains"] = passes_calls_on(lib)
    if os_gens is not None:
        record["os_compat"] = os_gens
        if "2.x" not in os_gens:
            record["os_compat_why"] = os_why[:5]
    return errors, warnings, record


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("zip")
    ap.add_argument("--catalog", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--expect-id")
    ap.add_argument("--expect-repo")
    ap.add_argument("--require-portable", action="store_true", help="error, not a warning, for a zip of the old layout")
    a = ap.parse_args()
    try:
        errors, warnings, record = check(a.zip, a.catalog, a.expect_id, a.expect_repo, a.require_portable)
    except zipfile.BadZipFile:
        errors, warnings, record = ["not a valid zip file"], [], None
    for w in warnings:
        print("warning: " + w, file=sys.stderr)
    for e in errors:
        print("error: " + e, file=sys.stderr)
    if a.json and record and not errors:
        print(json.dumps(record, indent=2))
    elif not errors:
        print("OK: %s %s (%d warnings)" % (record["manifest"]["id"], record["version"], len(warnings)))
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
