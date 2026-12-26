#!/usr/bin/env python3
"""Regenerate the JP home-broadband pool and fix group structure.

build_clash.py mixes public-vpn (university relay) nodes into the main
url-test group. Per the vpngate-home discipline, public-vpn is spare-only:
clean nodes go in 优选 (url-test), public-vpn in 备胎 (url-test), and
自动切换 is a fallback over [优选, 备胎] so DNS (#自动切换) still resolves
through the pool. Prints one JSON summary line on stdout.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
SKILL_DIR = ROOT
OUT = ROOT / "vpngate-jp.yaml"


def main() -> int:
    # Build into a temp file first: OUT (the last good subscription) is
    # only replaced after the new pool passes the clean-node check below.
    tmp_build = OUT.with_suffix(".build.tmp.yaml")
    proc = subprocess.run(
        [sys.executable, str(SKILL_DIR / "scripts/build_clash.py"),
         "--country", "JP", "--out", str(tmp_build)],
        capture_output=True, text=True,
    )
    if proc.returncode != 0:
        print(json.dumps({"ok": False, "stage": "build",
                          "stderr": proc.stderr[-2000:]}))
        return proc.returncode
    build_summary = json.loads(proc.stdout.strip().splitlines()[-1])

    cfg = yaml.safe_load(tmp_build.read_text())
    names = [p["name"] for p in cfg["proxies"]]
    clean = [n for n in names if "public-vpn" not in n]
    spare = [n for n in names if "public-vpn" in n]
    if not clean:
        tmp_build.unlink(missing_ok=True)
        print(json.dumps({"ok": False, "stage": "group",
                          "error": "no clean nodes in pool", "names": names}))
        return 1

    old = next((g for g in cfg.get("proxy-groups", [])
                if g["name"] == "自动切换"), {})
    test_params = {k: old[k] for k in ("url", "interval", "tolerance", "lazy")
                   if k in old}
    test_params.setdefault("url", "http://www.gstatic.com/generate_204")
    test_params.setdefault("interval", 300)

    groups = [{"name": "优选", "type": "url-test",
               "proxies": clean, **test_params}]
    fallback = ["优选"]
    if spare:
        groups.append({"name": "备胎", "type": "url-test",
                       "proxies": spare, **test_params})
        fallback.append("备胎")
    groups.append({"name": "自动切换", "type": "fallback",
                   "proxies": fallback, **test_params})
    select = ["自动切换", "优选"] + (["备胎"] if spare else []) + names
    groups.append({"name": "节点选择", "type": "select", "proxies": select})
    cfg["proxy-groups"] = groups

    # Validate the regrouped config in a temp file, then atomically
    # replace OUT so a failure never clobbers the last good subscription.
    tmp_out = OUT.with_suffix(".tmp.yaml")
    tmp_out.write_text(yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False))
    check = yaml.safe_load(tmp_out.read_text())
    assert [p["name"] for p in check["proxies"]] == names
    os.replace(tmp_out, OUT)
    tmp_build.unlink(missing_ok=True)
    print(json.dumps({"ok": True, "build": build_summary,
                      "clean": clean, "spare": spare,
                      "out": str(OUT)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
