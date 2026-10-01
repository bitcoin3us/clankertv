#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 ZapTV.org
#
# This file is part of ClankerTV. ClankerTV is free software: you can
# redistribute it and/or modify it under the terms of the GNU General Public
# License as published by the Free Software Foundation, either version 3 of
# the License, or (at your option) any later version. It is distributed
# WITHOUT ANY WARRANTY; see the GNU General Public License (LICENSE) for
# details.
"""Install ClankerTV on a MicroPythonOS badge over USB serial.

    python3 tools/install_on_badge.py [/dev/cu.usbmodemXXX]
    BADGE_MAC=a0:f2:62:e4:ab:f0 python3 tools/install_on_badge.py   # refuse any other board
    RESUME=1 CHUNK=768 python3 tools/install_on_badge.py ...        # continue an interrupted push
    PACE=64,0.05 python3 tools/install_on_badge.py ...              # slow down for a lossy console

Builds dist/org.zaptv.clankertv_<version>.mpk, pushes it to the badge in
base64 chunks through the OS's aioREPL (the only transport that is
reliable while the UI runs; mpremote's `fs cp` is not), verifies the
SHA-256, unpacks it with MPOS's own `AppManager.install_mpk` and registers
the app. Slow (~300 B/s, a few minutes) but deterministic; when a badge
runs the AppStore it is faster to serve the .mpk over HTTP and install
from there.

Needs the MicroPythonOS checkout's scripts/mpos_controller.py (looked for
next to this repo as ../dev-mpos/MicroPythonOS, or set MPOS_DIR) and
pyserial. Quit Sparrow Wallet first: it polls every serial port.
"""
import base64
import glob
import hashlib
import json
import os
import sys
import time
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, ".."))
APP = "org.zaptv.clankertv"
MPOS_DIR = os.environ.get("MPOS_DIR") or os.path.normpath(
    os.path.join(REPO, "..", "dev-mpos", "MicroPythonOS"))


def build_mpk():
    version = json.load(open(os.path.join(REPO, APP, "MANIFEST.JSON")))["version"]
    os.makedirs(os.path.join(REPO, "dist"), exist_ok=True)
    out = os.path.join(REPO, "dist", "%s_%s.mpk" % (APP, version))
    stamp = (2025, 1, 1, 0, 0, 0)       # fixed, so a build is reproducible

    def add_dir(z, rel):
        # The directory entry, then its entries in name order; a
        # subdirectory (res/) is added in place, the same way.
        z.writestr(zipfile.ZipInfo(rel + "/", stamp), b"")
        for name in sorted(os.listdir(os.path.join(REPO, rel))):
            if name.startswith(".") or name == "__pycache__":
                continue
            path = "%s/%s" % (rel, name)
            if os.path.isdir(os.path.join(REPO, path)):
                add_dir(z, path)
            else:
                z.writestr(zipfile.ZipInfo(path, stamp),
                           open(os.path.join(REPO, path), "rb").read())

    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_STORED) as z:
        add_dir(z, APP)
    return out


def main():
    port = sys.argv[1] if len(sys.argv) > 1 else (glob.glob("/dev/cu.usbmodem*") or [None])[0]
    if not port:
        sys.exit("no /dev/cu.usbmodem* device found; pass the port")
    sys.path.insert(0, os.path.join(MPOS_DIR, "scripts"))
    import mpos_controller
    from mpos_controller import MPOSController

    # PACE=64,0.05 writes the pasted code in 64-byte bursts 50 ms apart.
    # Needed on a board whose USB console drops input that arrives faster
    # than the REPL reads it (seen on the ESP32-P4); default is 256,0.02.
    pace = os.environ.get("PACE")
    if pace:
        size, gap = pace.split(",")
        size, gap = int(size), float(gap)

        def _write_paced(self, payload, chunk_size=None):
            for i in range(0, len(payload), size):
                self.stream.write(payload[i:i + size])
                self._drain(gap)
        mpos_controller.AIOREPLClient._write_pasted = _write_paced

    mpk = build_mpk()
    data = open(mpk, "rb").read()
    print("built %s (%d bytes); pushing to %s" % (os.path.relpath(mpk, REPO), len(data), port))
    m = MPOSController(backend="serial", port=port, reset=False)
    m.start()
    try:
        # Port names change on re-enumeration and several badges may be
        # attached: always say which board this is before touching it.
        ident = m.exec("import network, ubinascii, os; w = network.WLAN(network.STA_IF); "
                       "print('mac', ubinascii.hexlify(w.config('mac'), ':').decode(), "
                       "'|', os.uname().machine[:40])").decode().strip().splitlines()[-1]
        print("  target: %s | display %sx%s" % (ident, m.display_size[0], m.display_size[1]))
        want = os.environ.get("BADGE_MAC")
        if want and want.lower() not in ident.lower():
            sys.exit("  refusing: BADGE_MAC=%s does not match this board" % want)
        start = 0
        if os.environ.get("RESUME"):
            # Keep whatever an interrupted push already wrote, if it matches.
            have = m.exec("import os\ntry:\n    print(os.stat('/clk.mpk')[6])\nexcept OSError:\n    print(0)").decode().strip().splitlines()[-1]
            have = int(have) if have.isdigit() else 0
            have -= have % 4096
            if have:
                remote = m.exec("import uhashlib, ubinascii\nh = uhashlib.sha256()\nwith open('/clk.mpk', 'rb') as g:\n    h.update(g.read(%d))\nprint(ubinascii.hexlify(h.digest()).decode())" % have).decode().strip().splitlines()[-1]
                if remote == hashlib.sha256(data[:have]).hexdigest():
                    start = have
            print("  resuming at %d bytes" % start)
        m.exec("f = open('/clk.mpk', %r); import ubinascii as _b, uhashlib as _h" % ("r+b" if start else "wb"))
        # Smaller chunks survive a lossy console better (CHUNK=512 for a
        # board whose USB serial is dropping bytes); 1536 is fastest.
        chunk = int(os.environ.get("CHUNK", "1536"))
        t0 = time.time()
        retries = 0
        for i in range(start, len(data), chunk):
            piece = data[i:i + chunk]
            b64 = base64.b64encode(piece).decode()
            # The offset is part of the hash, so a digit dropped from the
            # seek position is caught too, not only damage to the data.
            digest = hashlib.sha256(b"%d:" % i + piece).hexdigest()
            # Each chunk is checked on the badge before it is written, and
            # written at its own offset so a resend lands in the same place.
            # A lossy console (the ESP32-P4's USB-Serial-JTAG has no flow
            # control) can drop bytes and still leave valid base64, so a
            # decode error alone does not catch every corrupted chunk.
            cmd = ("_o = %d\n"
                   "_d = _b.a2b_base64('%s')\n"
                   "if _b.hexlify(_h.sha256(b'%%d:' %% _o + _d).digest()).decode() != '%s':\n"
                   "    raise ValueError('chunk hash')\n"
                   "f.seek(_o); f.write(_d)" % (i, b64, digest))
            for attempt in range(6):
                out = m.exec(cmd).decode()
                if "Error" not in out and "Traceback" not in out:
                    break
                retries += 1
            else:
                sys.exit("chunk at %d failed 6 times: %s" % (i, out))
            print("\r  %d / %d bytes (%d resent)" % (min(i + chunk, len(data)), len(data), retries),
                  end="", flush=True)
        print("\n  transferred in %.0f s" % (time.time() - t0))
        local = hashlib.sha256(data).hexdigest()
        for rnd in range(4):
            m.exec("f.flush()")
            remote = m.exec("import uhashlib, ubinascii; print(ubinascii.hexlify(uhashlib.sha256(open('/clk.mpk','rb').read()).digest()).decode())").decode().strip()
            if remote == local:
                break
            # Repair: cut anything past the end (a chunk that landed at a
            # wrong, larger offset), then hash the file block by block on
            # the badge and resend only the blocks that differ.
            m.exec("f.close()\n"
                   "import os\n"
                   "if os.stat('/clk.mpk')[6] > %d:\n"
                   "    _keep = open('/clk.mpk', 'rb').read(%d)\n"
                   "    with open('/clk.mpk', 'wb') as g:\n"
                   "        g.write(_keep)\n"
                   "    del _keep\n"
                   "f = open('/clk.mpk', 'r+b')" % (len(data), len(data)))
            got = m.exec("import uhashlib, ubinascii\n"
                         "with open('/clk.mpk', 'rb') as g:\n"
                         "    while True:\n"
                         "        b = g.read(%d)\n"
                         "        if not b:\n"
                         "            break\n"
                         "        print(ubinascii.hexlify(uhashlib.sha256(b).digest()).decode()[:16])" % chunk
                         ).decode().split()
            got = [x for x in got if len(x) == 16]
            bad = [i for i in range(0, len(data), chunk)
                   if i // chunk >= len(got)
                   or got[i // chunk] != hashlib.sha256(data[i:i + chunk]).hexdigest()[:16]]
            print("\n  repair round %d: %d block(s) differ" % (rnd + 1, len(bad)))
            for i in bad:
                piece = data[i:i + chunk]
                cmd = ("_o = %d\n_d = _b.a2b_base64('%s')\n"
                       "if _b.hexlify(_h.sha256(b'%%d:' %% _o + _d).digest()).decode() != '%s':\n"
                       "    raise ValueError('chunk hash')\n"
                       "f.seek(_o); f.write(_d)"
                       % (i, base64.b64encode(piece).decode(),
                          hashlib.sha256(b"%d:" % i + piece).hexdigest()))
                for attempt in range(6):
                    out = m.exec(cmd).decode()
                    if "Error" not in out and "Traceback" not in out:
                        break
        m.exec("f.close()")
        remote = m.exec("import uhashlib, ubinascii; print(ubinascii.hexlify(uhashlib.sha256(open('/clk.mpk','rb').read()).digest()).decode())").decode().strip()
        if remote != local:
            sys.exit("SHA-256 mismatch after repair (badge %s, local %s)" % (remote, local))
        print("  sha256 verified")
        print(m.exec_multiline("""
def _inst():
    import io, sys, os
    from mpos import AppManager
    try:
        AppManager.install_mpk('/clk.mpk', 'apps/%s')
        AppManager.refresh_apps()
        print('installed:', sorted(os.listdir('/apps/%s')), 'registered:', AppManager.get('%s') is not None)
    except Exception as e:
        buf = io.StringIO(); sys.print_exception(e, buf); print('INSTALL FAILED', repr(e), buf.getvalue())
_inst()
""" % (APP, APP, APP)).decode().strip().splitlines()[-1])
        m.exec("import os\ntry:\n    os.remove('/clk.mpk')\nexcept OSError:\n    pass")
    finally:
        m.stop()
    print("done: open ClankerTV from the launcher")


if __name__ == "__main__":
    main()
