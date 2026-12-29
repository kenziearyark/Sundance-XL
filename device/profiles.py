#!/usr/bin/env python3
# Sundance-XL — Legacy iOS on Apple A7 iPads (based on Sundance & Skeuse).
# Copyright (C) 2026  KiwiOnGit, RosemaryDude, Sundance-XL contributors
# GPL-2.0-or-later, see LICENSE.
"""Single source of truth for all supported Apple A7 (S5L8960X, CPID 0x8960) targets.

Every board identifier, BDID, IPSW URL/hash, kernel group, ISP sensor-type,
multitouch config, WLAN firmware module, and Bluetooth product-id below was
verified against Apple's 14D27 BuildManifest.plist, decrypted DeviceTrees,
and api.ipsw.me/v4/device/<model>.
"""
from __future__ import annotations

import json
import sys
from dataclasses import asdict, dataclass
from typing import Dict, Tuple

IPSW_10_2_1_IPAD = {
    "filename": "iPad_64bit_10.2.1_14D27_Restore.ipsw",
    "size": 2383190162,
    "sha1": "b0fd88bff3878b2ffc35ffed439a6f2961c7c074",
    "url": "http://appldnld.apple.com/ios10.2.1/031-96727-20170112-6154B46C-D81D-11E6-B7E1-F101D55B5B9D/iPad_64bit_10.2.1_14D27_Restore.ipsw",
}
IPSW_10_2_1_IPAD_TOUCHID = {
    "filename": "iPad_64bit_TouchID_10.2.1_14D27_Restore.ipsw",
    "size": 2490845162,
    "sha1": "382cdac23ed5bb617ef99b2cc583e89d7cee585d",
    "url": "http://appldnld.apple.com/ios10.2.1/031-96827-20170112-6158A946-D81D-11E6-AE88-FD01D55B5B9D/iPad_64bit_TouchID_10.2.1_14D27_Restore.ipsw",
}
IPSW_10_2_1_IPHONE_5S = {
    "filename": "iPhone6,1_10.2.1_14D27.ipsw",
    "size": 2343173563,
    "sha1": "7d93ed2ea56ca0816075f5a88061778059624004",
    "url": "http://appldnld.apple.com/ios10.2.1/031-96807-20170112-6155686C-D81D-11E6-BDB8-FB01D55B5B9D/iPhone_4.0_64bit_10.2.1_14D27_Restore.ipsw",
}
IPSW_12_0_IPAD = {
    "filename": "iPad_64bit_12.0_16A366_Restore.ipsw",
    "size": 2884804412,
    "sha1": "1192b66a57aceeeeb40197eec1762e5457eecb47",
    "url": "https://updates.cdn-apple.com/2018FallFCS/fullrestores/091-63023/11A39400-AC8E-11E8-A499-81BC17F6848C/iPad_64bit_12.0_16A366_Restore.ipsw",
}
IPSW_12_0_IPAD_TOUCHID = {
    "filename": "iPad_64bit_TouchID_12.0_16A366_Restore.ipsw",
    "size": 2982067310,
    "sha1": "157f67a10333c3434d15fa56675cd12777f32cc3",
    "url": "https://updates.cdn-apple.com/2018FallFCS/fullrestores/091-63139/11A3DDE8-AC8E-11E8-BBBB-EAD81D048BD9/iPad_64bit_TouchID_12.0_16A366_Restore.ipsw",
}
IPSW_6_1_3_IPAD4_WIFI = {
    "filename": "iPad3,4_6.1.3_10B329_Restore.ipsw",
    "size": 1174878398,
    "sha1": "e4de25259eff8deb00859c0482e57c02630b3103",
    "url": "https://secure-appldnld.apple.com/iOS6.1/091-2407.20130319.vs6yt/iPad3,4_6.1.3_10B329_Restore.ipsw",
}
IPSW_6_1_3_IPAD4_GSM = {
    "filename": "iPad3,5_6.1.3_10B329_Restore.ipsw",
    "size": 1214068430,
    "sha1": "e2765c0d546a0edb21241aeb56c53dbfe6c1f684",
    "url": "https://secure-appldnld.apple.com/iOS6.1/091-2560.20130319.ySu43/iPad3,5_6.1.3_10B329_Restore.ipsw",
}
IPSW_6_1_4_IPHONE5 = {
    "filename": "iPhone5,1_6.1.4_10B350.ipsw",
    "size": 1037550400,
    "sha1": "53b6aa61ee9c258ea66d8c28bb5bfe3fd4ba7939",
    "url": "https://secure-appldnld.apple.com/iOS6.1/091-3403.20130502.Xerz1/iPhone5,1_6.1.4_10B350_Restore.ipsw",
}


@dataclass(frozen=True)
class DeviceProfile:
    model: str                # e.g. "iPad4,1"
    name: str                 # Human-readable marketing name
    family: str               # "iphone5s" | "ipad_air" | "ipad_mini2" | "ipad_mini3"
    idiom: str                # "phone" | "pad"
    board: str                # Lowercase DT target name, e.g. "j71" or "j85m"
    board_ap: str             # Lowercase AP name, e.g. "j71ap" or "j85map"
    board_cap: str            # Canonical DT compatible prefix, e.g. "J71AP" or "J85mAP"
    target_type: str          # DT target-type, e.g. "J71" or "J85m"
    cpid: str                 # "0x8960"
    bdid: str                 # Hex string, e.g. "0x10"
    kernel_group: str         # Canonical kernelcache group: "n51" | "j71" | "j85" | "j85m"
    kernel_sha256: str        # Compressed IM4P SHA-256 (verified from Apple 14D27)
    sshrd_class: str          # 16A366 iBSS/iBEC suffix: "iphone6" | "ipad4" | "ipad4b" | "ipad4bm"
    sshrd_key_model: str      # Legacy-iOS-Kit-Keys model for 16A366
    has_cellular: bool
    has_touchid: bool
    has_torch: bool
    has_vibrator: bool
    width_px: int
    height_px: int
    scale: int
    display_type: str         # "mipi-dsim" | "edp"
    mt_compat: str            # "n51" | "j72" | "j85"
    mt_props: str             # File basename under usr/share/firmware/multitouch/
    wlan_chipset: str         # "43342" | "4324"
    wlan_bus: str             # "ehci0" | "ehci1"
    wlan_module: str          # DT module-instance (e.g. "syrah")
    bt_product_id: str        # 40-hex /product/product-id from 10.2.1 DT
    bt_hcd_prefix: str        # BlueTool HCD prefix (e.g. "Syrah", "Dureza", "Vidal", "Seyval")
    audio_codec: str          # "cs42l67" | "cs42l81"
    audio_tuning: str         # Directory under Library/Audio/Tunings/
    isp_sensor_type: int      # DT /arm-io/isp sensor-type
    priority: int             # 0=upstream, 1=Wi-Fi iPad first, 2=Cellular iPad
    ipsw_10_2_1: dict
    ipsw_12_0: dict
    ipsw_legacy: dict
    legacy_build: str         # "10B350" or "10B329"
    board_4char_slot: str     # Unused 6.1.x locationd/VirtualAudio slot to repurpose
    cap_aliases: Tuple[str, ...]


PROFILES: Dict[str, DeviceProfile] = {
    "iPhone6,1": DeviceProfile(
        model="iPhone6,1", name="iPhone 5s (GSM)", family="iphone5s", idiom="phone",
        board="n51", board_ap="n51ap", board_cap="N51AP", target_type="N51",
        cpid="0x8960", bdid="0x00", kernel_group="n51",
        kernel_sha256="",  # fetched dynamically by upstream tools/fetch.py
        sshrd_class="iphone6", sshrd_key_model="iPhone6,1",
        has_cellular=True, has_touchid=True, has_torch=True, has_vibrator=True,
        width_px=640, height_px=1136, scale=2, display_type="mipi-dsim",
        mt_compat="n51", mt_props="N51.mtprops",
        wlan_chipset="43342", wlan_bus="ehci1", wlan_module="chardonnay",
        bt_product_id="dcd1fcb1ee141995ffe4c593b7fdce9a30b5ab01", bt_hcd_prefix="Chardonnay",
        audio_codec="cs42l67", audio_tuning="N69", isp_sensor_type=0x11, priority=0,
        ipsw_10_2_1=IPSW_10_2_1_IPHONE_5S, ipsw_12_0={}, ipsw_legacy=IPSW_6_1_4_IPHONE5,
        legacy_build="10B350", board_4char_slot="N43",
        cap_aliases=("N51AP", "N51DEV", "N53AP", "N53DEV", "iPhone6,1", "iPhone6,2"),
    ),
    # ---------------- iPad Air (1st gen) ----------------
    "iPad4,1": DeviceProfile(
        model="iPad4,1", name="iPad Air (Wi-Fi)", family="ipad_air", idiom="pad",
        board="j71", board_ap="j71ap", board_cap="J71AP", target_type="J71",
        cpid="0x8960", bdid="0x10", kernel_group="j71",
        kernel_sha256="306051535b0f0b5edf2fc88aa802a88e10528d8d3b1bef77ba70e2db6935aa1c",
        sshrd_class="ipad4", sshrd_key_model="iPad4,1",
        has_cellular=False, has_touchid=False, has_torch=False, has_vibrator=False,
        width_px=1536, height_px=2048, scale=2, display_type="edp",
        mt_compat="j72", mt_props="J71.mtprops",
        wlan_chipset="4324", wlan_bus="ehci0", wlan_module="syrah",
        bt_product_id="ce08cc8e83885a02c3650de2a7796daeb1cb7c5f", bt_hcd_prefix="Syrah",
        audio_codec="cs42l81", audio_tuning="J71", isp_sensor_type=0x20, priority=1,
        ipsw_10_2_1=IPSW_10_2_1_IPAD, ipsw_12_0=IPSW_12_0_IPAD, ipsw_legacy=IPSW_6_1_3_IPAD4_GSM,
        legacy_build="10B329", board_4char_slot="P103",
        cap_aliases=("J71AP", "J71DEV", "iPad4,1"),
    ),
    "iPad4,2": DeviceProfile(
        model="iPad4,2", name="iPad Air (Cellular)", family="ipad_air", idiom="pad",
        board="j72", board_ap="j72ap", board_cap="J72AP", target_type="J72",
        cpid="0x8960", bdid="0x12", kernel_group="j71",
        kernel_sha256="306051535b0f0b5edf2fc88aa802a88e10528d8d3b1bef77ba70e2db6935aa1c",
        sshrd_class="ipad4", sshrd_key_model="iPad4,1",
        has_cellular=True, has_touchid=False, has_torch=False, has_vibrator=False,
        width_px=1536, height_px=2048, scale=2, display_type="edp",
        mt_compat="j72", mt_props="J72.mtprops",
        wlan_chipset="4324", wlan_bus="ehci0", wlan_module="dureza",
        bt_product_id="c2558dbe6773c46dc78f8f7e424baf1a6699b6cf", bt_hcd_prefix="Dureza",
        audio_codec="cs42l81", audio_tuning="J72", isp_sensor_type=0x21, priority=2,
        ipsw_10_2_1=IPSW_10_2_1_IPAD, ipsw_12_0=IPSW_12_0_IPAD, ipsw_legacy=IPSW_6_1_3_IPAD4_GSM,
        legacy_build="10B329", board_4char_slot="P103",
        cap_aliases=("J72AP", "J72DEV", "iPad4,2"),
    ),
    "iPad4,3": DeviceProfile(
        model="iPad4,3", name="iPad Air (China Cellular)", family="ipad_air", idiom="pad",
        board="j73", board_ap="j73ap", board_cap="J73AP", target_type="J73",
        cpid="0x8960", bdid="0x14", kernel_group="j71",
        kernel_sha256="306051535b0f0b5edf2fc88aa802a88e10528d8d3b1bef77ba70e2db6935aa1c",
        sshrd_class="ipad4", sshrd_key_model="iPad4,1",
        has_cellular=True, has_touchid=False, has_torch=False, has_vibrator=False,
        width_px=1536, height_px=2048, scale=2, display_type="edp",
        mt_compat="j72", mt_props="J73.mtprops",
        wlan_chipset="4324", wlan_bus="ehci0", wlan_module="syrahc",
        bt_product_id="018310bb0c8f12a8abc34d877f67df382961c0b8", bt_hcd_prefix="Dureza",
        audio_codec="cs42l81", audio_tuning="J73", isp_sensor_type=0x22, priority=2,
        ipsw_10_2_1=IPSW_10_2_1_IPAD, ipsw_12_0=IPSW_12_0_IPAD, ipsw_legacy=IPSW_6_1_3_IPAD4_GSM,
        legacy_build="10B329", board_4char_slot="P103",
        cap_aliases=("J73AP", "J73DEV", "iPad4,3"),
    ),
    # ---------------- iPad mini 2 ----------------
    "iPad4,4": DeviceProfile(
        model="iPad4,4", name="iPad mini 2 (Wi-Fi)", family="ipad_mini2", idiom="pad",
        board="j85", board_ap="j85ap", board_cap="J85AP", target_type="J85",
        cpid="0x8960", bdid="0x0a", kernel_group="j85",
        kernel_sha256="5841e486c1c5b206b2559ce90b462400d0771a2e8b89e3c251f100ae00e7acc5",
        sshrd_class="ipad4b", sshrd_key_model="iPad4,4",
        has_cellular=False, has_touchid=False, has_torch=False, has_vibrator=False,
        width_px=1536, height_px=2048, scale=2, display_type="edp",
        mt_compat="j85", mt_props="J85.mtprops",
        wlan_chipset="4324", wlan_bus="ehci1", wlan_module="vidal",
        bt_product_id="62a30f71d86d4474e411e47a955c17527cc1ae6a", bt_hcd_prefix="Vidal",
        audio_codec="cs42l81", audio_tuning="J85", isp_sensor_type=0x30, priority=1,
        ipsw_10_2_1=IPSW_10_2_1_IPAD, ipsw_12_0=IPSW_12_0_IPAD, ipsw_legacy=IPSW_6_1_3_IPAD4_GSM,
        legacy_build="10B329", board_4char_slot="P103",
        cap_aliases=("J85AP", "J85DEV", "iPad4,4"),
    ),
    "iPad4,5": DeviceProfile(
        model="iPad4,5", name="iPad mini 2 (Cellular)", family="ipad_mini2", idiom="pad",
        board="j86", board_ap="j86ap", board_cap="J86AP", target_type="J86",
        cpid="0x8960", bdid="0x0c", kernel_group="j85",
        kernel_sha256="5841e486c1c5b206b2559ce90b462400d0771a2e8b89e3c251f100ae00e7acc5",
        sshrd_class="ipad4b", sshrd_key_model="iPad4,4",
        has_cellular=True, has_touchid=False, has_torch=False, has_vibrator=False,
        width_px=1536, height_px=2048, scale=2, display_type="edp",
        mt_compat="j85", mt_props="J86.mtprops",
        wlan_chipset="4324", wlan_bus="ehci1", wlan_module="seyval",
        bt_product_id="30717ddfd76a17fee4e40221052cda86425f1cb6", bt_hcd_prefix="Seyval",
        audio_codec="cs42l81", audio_tuning="J86", isp_sensor_type=0x31, priority=2,
        ipsw_10_2_1=IPSW_10_2_1_IPAD, ipsw_12_0=IPSW_12_0_IPAD, ipsw_legacy=IPSW_6_1_3_IPAD4_GSM,
        legacy_build="10B329", board_4char_slot="P103",
        cap_aliases=("J86AP", "J86DEV", "iPad4,5"),
    ),
    "iPad4,6": DeviceProfile(
        model="iPad4,6", name="iPad mini 2 (China Cellular)", family="ipad_mini2", idiom="pad",
        board="j87", board_ap="j87ap", board_cap="J87AP", target_type="J87",
        cpid="0x8960", bdid="0x0e", kernel_group="j85",
        kernel_sha256="5841e486c1c5b206b2559ce90b462400d0771a2e8b89e3c251f100ae00e7acc5",
        sshrd_class="ipad4b", sshrd_key_model="iPad4,4",
        has_cellular=True, has_touchid=False, has_torch=False, has_vibrator=False,
        width_px=1536, height_px=2048, scale=2, display_type="edp",
        mt_compat="j85", mt_props="J87.mtprops",
        wlan_chipset="4324", wlan_bus="ehci1", wlan_module="vidalc",
        bt_product_id="acc4b913d6abd8e46ccf289b47585db3eaf4e0a1", bt_hcd_prefix="Seyval",
        audio_codec="cs42l81", audio_tuning="J87", isp_sensor_type=0x32, priority=2,
        ipsw_10_2_1=IPSW_10_2_1_IPAD, ipsw_12_0=IPSW_12_0_IPAD, ipsw_legacy=IPSW_6_1_3_IPAD4_GSM,
        legacy_build="10B329", board_4char_slot="P103",
        cap_aliases=("J87AP", "J87DEV", "iPad4,6"),
    ),
    # ---------------- iPad mini 3 ----------------
    "iPad4,7": DeviceProfile(
        model="iPad4,7", name="iPad mini 3 (Wi-Fi)", family="ipad_mini3", idiom="pad",
        board="j85m", board_ap="j85map", board_cap="J85mAP", target_type="J85m",
        cpid="0x8960", bdid="0x32", kernel_group="j85m",
        kernel_sha256="b7705c8335ae843bf165e52c97ebf91f397ecb739c1dc1525247dc5a088d749a",
        sshrd_class="ipad4bm", sshrd_key_model="iPad4,7",
        has_cellular=False, has_touchid=True, has_torch=False, has_vibrator=False,
        width_px=1536, height_px=2048, scale=2, display_type="edp",
        mt_compat="j85", mt_props="J85m.mtprops",
        wlan_chipset="4324", wlan_bus="ehci1", wlan_module="villarda",
        bt_product_id="176f358e12d4b68b22b4a5bb880eadc710d9e102", bt_hcd_prefix="Vidal",
        audio_codec="cs42l81", audio_tuning="J85m", isp_sensor_type=0x30, priority=1,
        ipsw_10_2_1=IPSW_10_2_1_IPAD_TOUCHID, ipsw_12_0=IPSW_12_0_IPAD_TOUCHID, ipsw_legacy=IPSW_6_1_3_IPAD4_GSM,
        legacy_build="10B329", board_4char_slot="P103",
        cap_aliases=("J85mAP", "J85mDEV", "iPad4,7"),
    ),
    "iPad4,8": DeviceProfile(
        model="iPad4,8", name="iPad mini 3 (Cellular)", family="ipad_mini3", idiom="pad",
        board="j86m", board_ap="j86map", board_cap="J86mAP", target_type="J86m",
        cpid="0x8960", bdid="0x34", kernel_group="j85m",
        kernel_sha256="b7705c8335ae843bf165e52c97ebf91f397ecb739c1dc1525247dc5a088d749a",
        sshrd_class="ipad4bm", sshrd_key_model="iPad4,7",
        has_cellular=True, has_touchid=True, has_torch=False, has_vibrator=False,
        width_px=1536, height_px=2048, scale=2, display_type="edp",
        mt_compat="j85", mt_props="J86m.mtprops",
        wlan_chipset="4324", wlan_bus="ehci1", wlan_module="villardb",
        bt_product_id="001c57b5e342d8e9ec9bc0a7e341598bbfbc7cd7", bt_hcd_prefix="Seyval",
        audio_codec="cs42l81", audio_tuning="J86m", isp_sensor_type=0x31, priority=2,
        ipsw_10_2_1=IPSW_10_2_1_IPAD_TOUCHID, ipsw_12_0=IPSW_12_0_IPAD_TOUCHID, ipsw_legacy=IPSW_6_1_3_IPAD4_GSM,
        legacy_build="10B329", board_4char_slot="P103",
        cap_aliases=("J86mAP", "J86mDEV", "iPad4,8"),
    ),
    "iPad4,9": DeviceProfile(
        model="iPad4,9", name="iPad mini 3 (China Cellular)", family="ipad_mini3", idiom="pad",
        board="j87m", board_ap="j87map", board_cap="J87mAP", target_type="J87m",
        cpid="0x8960", bdid="0x36", kernel_group="j85m",
        kernel_sha256="b7705c8335ae843bf165e52c97ebf91f397ecb739c1dc1525247dc5a088d749a",
        sshrd_class="ipad4bm", sshrd_key_model="iPad4,7",
        has_cellular=True, has_touchid=True, has_torch=False, has_vibrator=False,
        width_px=1536, height_px=2048, scale=2, display_type="edp",
        mt_compat="j85", mt_props="J87m.mtprops",
        wlan_chipset="4324", wlan_bus="ehci1", wlan_module="villardc",
        bt_product_id="5f57c866f1f2152db08efa92e7518c0a6cdd4155", bt_hcd_prefix="Seyval",
        audio_codec="cs42l81", audio_tuning="J87m", isp_sensor_type=0x32, priority=2,
        ipsw_10_2_1=IPSW_10_2_1_IPAD_TOUCHID, ipsw_12_0=IPSW_12_0_IPAD_TOUCHID, ipsw_legacy=IPSW_6_1_3_IPAD4_GSM,
        legacy_build="10B329", board_4char_slot="P103",
        cap_aliases=("J87mAP", "J87mDEV", "iPad4,9"),
    ),
}

BY_BOARD = {p.board.lower(): p for p in PROFILES.values()}
BY_BOARD_AP = {p.board_ap.lower(): p for p in PROFILES.values()}
BY_BDID = {int(p.bdid, 16): p for p in PROFILES.values()}


def resolve(key: str) -> DeviceProfile:
    k = key.strip()
    if k in PROFILES:
        return PROFILES[k]
    kl = k.lower()
    if kl in BY_BOARD:
        return BY_BOARD[kl]
    if kl in BY_BOARD_AP:
        return BY_BOARD_AP[kl]
    if kl.startswith("0x"):
        try:
            v = int(kl, 16)
            if v in BY_BDID:
                return BY_BDID[v]
        except ValueError:
            pass
    for p in PROFILES.values():
        if p.model.lower() == kl:
            return p
    raise SystemExit(f"Unsupported or unknown device identifier: {key!r} (supported: {', '.join(PROFILES)})")


def main() -> None:
    args = sys.argv[1:]
    if not args or args[0] == "list":
        for p in PROFILES.values():
            print(f"{p.model:9s} {p.board_ap:7s} cpid={p.cpid} bdid={p.bdid} kgrp={p.kernel_group:4s} "
                  f"cell={int(p.has_cellular)} tid={int(p.has_touchid)} wlan={p.wlan_module:10s} {p.name}")
        return
    if args[0] == "json" and len(args) >= 2:
        p = resolve(args[1])
        print(json.dumps(asdict(p), indent=2))
        return
    if args[0] == "get" and len(args) >= 3:
        p = resolve(args[1])
        field = args[2]
        val = getattr(p, field)
        if isinstance(val, bool):
            print("1" if val else "0")
        elif isinstance(val, (tuple, list)):
            print(" ".join(str(x) for x in val))
        elif isinstance(val, dict):
            print(json.dumps(val))
        else:
            print(val)
        return
    if args[0] == "match-irecovery":
        # Parse irecovery -q output from stdin and match CPID + BDID + MODEL strictly.
        kv = {}
        for line in sys.stdin:
            if ":" in line:
                k, v = line.split(":", 1)
                kv[k.strip().upper()] = v.strip()
        cpid = kv.get("CPID", "").lower()
        bdid = kv.get("BDID", "").lower()
        model = kv.get("MODEL", "").lower()
        product = kv.get("PRODUCT", "").lower()
        if cpid != "0x8960":
            raise SystemExit(f"Refusing unsupported CPID {cpid!r} (expected 0x8960 A7)")
        prof = None
        if model in BY_BOARD_AP:
            prof = BY_BOARD_AP[model]
        elif product in {k.lower() for k in PROFILES}:
            prof = resolve(product)
        elif bdid.startswith("0x"):
            prof = resolve(bdid)
        if prof is None:
            raise SystemExit(f"Refusing unrecognized A7 device (PRODUCT={product!r} MODEL={model!r} BDID={bdid!r})")
        if bdid and int(bdid, 16) != int(prof.bdid, 16):
            raise SystemExit(f"Device BDID mismatch: got {bdid}, expected {prof.bdid} for {prof.model}/{prof.board_ap}")
        if model and model != prof.board_ap.lower():
            raise SystemExit(f"Device MODEL mismatch: got {model}, expected {prof.board_ap} for {prof.model}")
        if len(args) > 1:
            want = resolve(args[1])
            if want.model != prof.model:
                raise SystemExit(f"Connected device is {prof.model} ({prof.board_ap}), refusing to flash/boot {want.model} ({want.board_ap}) image!")
        print(prof.model)
        return
    raise SystemExit("usage: profiles.py [list | json MODEL | get MODEL FIELD | match-irecovery [EXPECTED_MODEL]]")


if __name__ == "__main__":
    main()
