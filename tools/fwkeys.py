#!/usr/bin/env python3
"""fwkeys.py [--device MODEL|BOARD] BUILD IMAGE...: prints "IMAGE IVKEY" from the public key list Legacy iOS Kit uses.
Defaults to iPhone6,1 (n51) for backward compatibility. No keys are kept in this repository."""
import json
import os
import sys
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "device"))
import profiles  # noqa: E402

U = "https://raw.githubusercontent.com/LukeZGD/Legacy-iOS-Kit-Keys/033cbc09511de587e1ea4255e26662be543cbb51/%s/%s/index.html"

args = sys.argv[1:]
dev = os.environ.get("DEVICE", "iPhone6,1")
if args and args[0] in ("--device", "-d"):
    dev = args[1]
    args = args[2:]
if len(args) < 2:
    sys.exit("usage: fwkeys.py [--device MODEL|BOARD] BUILD IMAGE...")
build, *images = args
prof = profiles.resolve(dev)
key_model = prof.sshrd_key_model if build == "16A366" else prof.model
keys = json.load(urllib.request.urlopen(U % (key_model, build), timeout=30))["keys"]
for img in images:
    cands = [k for k in keys if k["image"] == img]
    if prof.model == "iPhone6,1" and build == "14D27":
        cands = [k for k in cands if "n53" not in k["filename"]]
    elif build == "14D27":
        exact = [k for k in cands if f".{prof.board}." in k["filename"].lower()]
        cands = exact or cands
    elif build == "16A366":
        exact = [k for k in cands if f".{prof.sshrd_class}." in k["filename"].lower()]
        cands = exact or cands
    if not cands or not cands[0].get("iv") or not cands[0].get("key"):
        sys.exit(f"no key for {img} in {key_model}/{build}")
    ivkey = cands[0]["iv"] + cands[0]["key"]
    if len(ivkey) != 96:
        sys.exit(f"unexpected iv+key length ({len(ivkey)}) for {img} in {key_model}/{build}")
    print(img, ivkey)
