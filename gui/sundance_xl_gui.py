#!/usr/bin/env python3
# Sundance-XL - Legacy iOS on A7 iPads & iPhone 5s.
# Copyright (C) 2026  KiwiOnGit, Sundance-XL contributors
# GPL-2.0-or-later, see LICENSE.
"""Native GTK 4 + libadwaita desktop UI for Sundance-XL.

Does no low-level flashing itself: runs ./ios6 COMMAND in a PTY with DEVICE/NO_JB set,
parses @@ progress events, guides DFU entry, and forwards sudo/ERASE prompts straight to
the child process (passwords are never stored or logged).
"""
import codecs
import fcntl
import glob
import os
import pty
import re
import shutil
import signal
import subprocess
import sys
import termios

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, Gtk, Pango  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "device"))
import profiles  # noqa: E402

LOGO_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logo.png")
IOS6_SCRIPT = os.path.join(ROOT, "ios6")

SETUP_STEPS = [
    ("skeuse", "Skeuse upstream"),
    ("kit", "Legacy iOS Kit"),
    ("theos", "Compiler & iOS SDK"),
    ("venv", "Python packages"),
    ("dl", "Apple firmware (IPSW)"),
    ("keys", "Public firmware keys"),
    ("prepare", "Kernels & release files"),
    ("iboot", "Boot chain (iBSS / iBEC)"),
    ("kernel", "Patched A7 kernel"),
    ("sshrd", "Installer SSH ramdisk"),
    ("rootfs", "Legacy iOS rootfs & Cydia"),
]

INSTALL_PHASES = [
    ("check", "1. Check device storage (read-only)"),
    ("table", "2. Write partition table"),
    ("write", "3. Write legacy iOS & Cydia"),
    ("first", "4. First tethered boot"),
]

CSS = b"""
.hero-card {
  padding: 18px 20px;
  border-radius: 16px;
  background: alpha(@accent_bg_color, 0.10);
  border: 1px solid alpha(@accent_bg_color, 0.28);
}
.hero-title {
  font-size: 19px;
  font-weight: 800;
}
.usb-bar {
  padding: 9px 14px;
  border-radius: 10px;
  font-weight: 600;
}
.usb-dfu {
  background: alpha(#26a269, 0.16);
  color: #1a7f50;
  border: 1px solid alpha(#26a269, 0.35);
}
.usb-rec {
  background: alpha(#e5a50a, 0.18);
  color: #9c6b00;
  border: 1px solid alpha(#e5a50a, 0.40);
}
.usb-on {
  background: alpha(@accent_bg_color, 0.14);
  color: @accent_color;
  border: 1px solid alpha(@accent_bg_color, 0.32);
}
.usb-none {
  background: alpha(@window_fg_color, 0.06);
  color: alpha(@window_fg_color, 0.72);
  border: 1px solid alpha(@window_fg_color, 0.12);
}
.dfu-count {
  font-size: 64px;
  font-weight: 800;
  font-variant-numeric: tabular-nums;
}
.badge-ok {
  color: #1a7f50;
  font-weight: 700;
}
.badge-warn {
  color: #9c6b00;
  font-weight: 700;
}
.badge-dim {
  color: alpha(@window_fg_color, 0.55);
}
.action-card {
  padding: 14px 16px;
  border-radius: 12px;
}
.action-replug {
  background: alpha(#e5a50a, 0.18);
  color: #7d5400;
  border: 2px solid alpha(#e5a50a, 0.55);
}
.action-info {
  background: alpha(@accent_bg_color, 0.14);
  color: @accent_color;
  border: 1px solid alpha(@accent_bg_color, 0.35);
}
.action-ok {
  background: alpha(#26a269, 0.16);
  color: #1a7f50;
  border: 1px solid alpha(#26a269, 0.40);
}
.action-title {
  font-size: 16px;
  font-weight: 800;
}
.log-view {
  font-family: monospace;
  font-size: 12px;
}
"""


def artifact_paths(prof):
    if prof.board == "n51":
        return {
            "boot": os.path.join(ROOT, "boot"),
            "ssh": os.path.join(ROOT, "boot/ssh"),
            "img": os.path.join(ROOT, "work/rootfs/image"),
        }
    return {
        "boot": os.path.join(ROOT, "boot", prof.board),
        "ssh": os.path.join(ROOT, "boot/ssh", prof.board),
        "img": os.path.join(ROOT, "work/rootfs", f"image_{prof.board}"),
    }


def is_boot_ready(prof):
    b = artifact_paths(prof)["boot"]
    return all(
        os.path.isfile(os.path.join(b, f)) and os.path.getsize(os.path.join(b, f)) > 0
        for f in ("iBSS.img4", "iBEC.full.img4", "DeviceTree.img4", "kernel.stage3.img4")
    )


def is_install_ready(prof):
    p = artifact_paths(prof)
    return (
        is_boot_ready(prof)
        and os.path.isfile(os.path.join(p["img"], "manifest.txt"))
        and os.path.isfile(os.path.join(p["ssh"], "iBEC.install.img4"))
    )


def detect_usb():
    """Inspect sysfs for connected Apple USB devices (no sudo needed)."""
    for vid_path in sorted(glob.glob("/sys/bus/usb/devices/*/idVendor")):
        try:
            if open(vid_path).read().strip().lower() != "05ac":
                continue
            d = os.path.dirname(vid_path)
            pid = open(os.path.join(d, "idProduct")).read().strip().lower()
            prod = ""
            bcd = ""
            try:
                prod = open(os.path.join(d, "product")).read().strip()
            except OSError:
                pass
            try:
                bcd = open(os.path.join(d, "bcdDevice")).read().strip()
            except OSError:
                pass
        except OSError:
            continue
        guess = None
        if prod == "iPad" and len(bcd) == 4 and bcd[:2].isdigit() and bcd[2:].isdigit():
            cand = f"iPad{int(bcd[:2])},{int(bcd[2:])}"
            if cand in profiles.PROFILES:
                guess = cand
        elif prod == "iPhone" and bcd == "0601":
            guess = "iPhone6,1"
        if pid == "1227":
            return "dfu", "DFU mode detected — ready to boot", guess
        if pid in ("1280", "1281", "1282", "1283"):
            return "rec", "Recovery mode detected (enter DFU to boot)", guess
        if pid.startswith("12"):
            extra = f" • {profiles.PROFILES[guess].name} ({guess})" if guess else (f" • {prod}" if prod else "")
            return "on", f"Connected in normal mode{extra}", guess
    return "none", "No Apple device detected — plug in via USB", None


class PtyJob:
    """Runs ./ios6 COMMAND in a PTY and dispatches events back onto the GLib main loop."""

    def __init__(self, args, env_extra, on_line, on_event, on_ask, on_end):
        self.on_line = on_line
        self.on_event = on_event
        self.on_ask = on_ask
        self.on_end = on_end
        self.buf = ""
        self.dec = codecs.getincrementaldecoder("utf-8")("replace")
        self.over = False
        self.watch_id = None

        self.pid, self.fd = pty.fork()
        if self.pid == 0:
            try:
                os.chdir(ROOT)
                os.environ.update(IOS6_GUI="1", SUDO_PROMPT="@@sudo@@", TERM="dumb")
                os.environ.update(env_extra)
                os.execv("/bin/bash", ["bash", IOS6_SCRIPT, *args])
            finally:
                os._exit(127)

        os.set_blocking(self.fd, False)
        fcntl.ioctl(self.fd, termios.TIOCSWINSZ, b"\x32\0\xa0\0\0\0\0\0")
        self.watch_id = GLib.io_add_watch(
            self.fd, GLib.PRIORITY_DEFAULT, GLib.IOCondition.IN | GLib.IOCondition.HUP | GLib.IOCondition.ERR, self._on_io
        )

    def _on_io(self, _fd, _cond):
        try:
            data = os.read(self.fd, 65536)
        except BlockingIOError:
            return True
        except OSError:
            data = b""
        if not data:
            self._finish()
            return False
        self.buf += self.dec.decode(data)
        *lines, self.buf = re.split(r"\r*\n|\r", self.buf)
        for line in lines:
            self._handle_line(line)
        for marker, name in (("@@sudo@@", "sudo"), ("Type ERASE to continue: ", "erase")):
            if self.buf.endswith(marker):
                self.buf = ""
                self.on_ask(name)
        return True

    def _handle_line(self, line):
        line = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", line)
        idx = line.find("@@")
        if idx >= 0:
            words = line[idx + 2:].split()
            if words[:1] == ["ask"] and len(words) >= 2:
                self.on_ask(words[1])
            elif words:
                self.on_event(words)
            line = line[:idx]
        if line.strip():
            self.on_line(line.rstrip())

    def send(self, text):
        if not self.over:
            try:
                os.write(self.fd, (text + "\n").encode())
            except OSError:
                pass

    def stop(self):
        if self.over:
            return
        try:
            pgid = os.tcgetpgrp(self.fd)
        except OSError:
            pgid = self.pid
        for g in {self.pid, pgid}:
            try:
                os.killpg(g, signal.SIGTERM)
            except (ProcessLookupError, PermissionError):
                pass

    def _finish(self):
        if self.over:
            return
        self.over = True
        if self.watch_id is not None:
            GLib.source_remove(self.watch_id)
            self.watch_id = None
        if self.buf:
            self._handle_line(self.buf)
            self.buf = ""
        try:
            os.close(self.fd)
        except OSError:
            pass
        GLib.timeout_add(50, self._poll_wait)

    def _poll_wait(self):
        try:
            pid, status = os.waitpid(self.pid, os.WNOHANG)
        except ChildProcessError:
            self.on_end(1)
            return False
        if pid:
            self.on_end(os.waitstatus_to_exitcode(status))
            return False
        return True


class SundanceXLWindow(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app)
        self.set_title("Sundance-XL")
        self.set_default_size(640, 760)
        self.set_size_request(480, 600)

        self.profiles = list(profiles.PROFILES.values())
        self.user_picked_device = False
        self.job = None
        self.kind = ""
        self.writing = False
        self.cancelled = False
        self.rows = {}
        self.row_states = {}
        self.dl = {}
        self.last_lines = []
        self.phase = None
        self.usb_state = "none"
        self.prompt_mode = None      # None | "replug_gaster" | "replug_ssh" | "fingerprint" | "dfu_stall" | "done_pwn"
        self.replug_cycles = 0
        self.replug_saw_unplug = False
        self.last_line_monotonic = 0.0
        self.waiting_dfu_stage = None
        self.fast_timer_id = None

        self.connect("close-request", self._on_close_request)

        # Top toolbar + stack
        self.toolbar_view = Adw.ToolbarView()
        self.header = Adw.HeaderBar()
        self.back_btn = Gtk.Button(label="Back")
        self.back_btn.set_visible(False)
        self.back_btn.connect("clicked", lambda *_: self._on_back())
        self.header.pack_start(self.back_btn)

        self.details_btn = Gtk.ToggleButton(label="Details")
        self.details_btn.set_visible(False)
        self.details_btn.connect("toggled", self._on_toggle_details)
        self.header.pack_end(self.details_btn)
        self.toolbar_view.add_top_bar(self.header)

        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.SLIDE_LEFT_RIGHT)
        self.toolbar_view.set_content(self.stack)
        self.set_content(self.toolbar_view)

        self._build_home_page()
        self._build_task_page()
        self._build_dfu_page()

        # Default to first boot-ready device (e.g. iPad4,5), else iPad4,1
        default_idx = next((i for i, p in enumerate(self.profiles) if p.model == "iPad4,5" and is_boot_ready(p)), None)
        if default_idx is None:
            default_idx = next((i for i, p in enumerate(self.profiles) if is_boot_ready(p)), 1)
        self.device_row.set_selected(default_idx)
        self._refresh_status()

        GLib.timeout_add(1000, self._tick)

    def current_profile(self):
        return self.profiles[self.device_row.get_selected()]

    # ---------------- Home Page ----------------
    def _build_home_page(self):
        scroll = Gtk.ScrolledWindow(vexpand=True)
        clamp = Adw.Clamp(maximum_size=600, margin_top=14, margin_bottom=22, margin_start=16, margin_end=16)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        clamp.set_child(box)
        scroll.set_child(clamp)

        # Header intro with logo
        intro = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14, halign=Gtk.Align.START)
        if os.path.isfile(LOGO_PATH):
            pic = Gtk.Picture.new_for_filename(LOGO_PATH)
            pic.set_size_request(58, 58)
            pic.set_can_shrink(True)
            intro.append(pic)
        titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, valign=Gtk.Align.CENTER)
        t1 = Gtk.Label(label="Sundance-XL", xalign=0)
        t1.add_css_class("title-2")
        t2 = Gtk.Label(label="Legacy iOS 6 + Cydia for A7 iPads & iPhone 5s", xalign=0)
        t2.add_css_class("dim-label")
        titles.append(t1)
        titles.append(t2)
        intro.append(titles)
        box.append(intro)

        # Live USB status bar
        self.usb_label = Gtk.Label(label="Checking USB...", xalign=0)
        self.usb_label.set_wrap(True)
        self.usb_label.add_css_class("usb-bar")
        self.usb_label.add_css_class("usb-none")
        box.append(self.usb_label)

        # Hero one-click Tethered Boot card
        hero = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        hero.add_css_class("hero-card")
        ht = Gtk.Label(label="Already have iOS 6 installed?", xalign=0)
        ht.add_css_class("hero-title")
        hs = Gtk.Label(
            label="Put your device into DFU mode and click below to tethered-boot it. Nothing is erased.",
            xalign=0,
            wrap=True,
        )
        hs.add_css_class("dim-label")
        self.boot_btn = Gtk.Button(label="Boot iOS 6 (Tethered)")
        self.boot_btn.add_css_class("suggested-action")
        self.boot_btn.add_css_class("pill")
        self.boot_btn.set_size_request(-1, 46)
        self.boot_btn.connect("clicked", lambda *_: self._start_boot())
        hero.append(ht)
        hero.append(hs)
        hero.append(self.boot_btn)
        box.append(hero)

        # Target device group
        dev_group = Adw.PreferencesGroup(title="Target Device")
        labels = Gtk.StringList.new([f"{p.name} ({p.model} / {p.board_ap})" for p in self.profiles])
        self.device_row = Adw.ComboRow(title="Device model", model=labels)
        self.device_row.connect("notify::selected", self._on_device_changed)
        dev_group.add(self.device_row)

        self.boot_files_row = Adw.ActionRow(title="Boot files")
        self.boot_files_badge = Gtk.Label()
        self.boot_files_row.add_suffix(self.boot_files_badge)
        dev_group.add(self.boot_files_row)

        self.img_files_row = Adw.ActionRow(title="Installer image")
        self.img_files_badge = Gtk.Label()
        self.img_files_row.add_suffix(self.img_files_badge)
        dev_group.add(self.img_files_row)

        self.fastcharge_row = Adw.ActionRow(title="USB DFU driver check")
        self.fastcharge_badge = Gtk.Label()
        self.fastcharge_row.add_suffix(self.fastcharge_badge)
        dev_group.add(self.fastcharge_row)
        box.append(dev_group)

        # First-time install group
        inst_group = Adw.PreferencesGroup(title="First-Time Setup &amp; Install")

        self.check_row = Adw.ActionRow(
            title="1. Check this computer",
            subtitle="Verify dependencies, disk space, and USB tools",
            activatable=True,
        )
        self.check_row.add_suffix(Gtk.Image.new_from_icon_name("go-next-symbolic"))
        self.check_row.connect("activated", lambda *_: self._start_check())
        inst_group.add(self.check_row)

        self.jb_switch = Adw.SwitchRow(
            title="Jailbreak with Cydia automatically",
            subtitle="Bundles Cydia 1.1.30, apt7, dpkg, and base tools during build",
            active=True,
        )
        inst_group.add(self.jb_switch)

        self.setup_row = Adw.ActionRow(
            title="2. Download &amp; build files",
            subtitle="Downloads IPSWs from Apple and builds boot chain, kernel, and rootfs",
            activatable=True,
        )
        self.setup_btn = Gtk.Button(label="Build", valign=Gtk.Align.CENTER)
        self.setup_btn.connect("clicked", lambda *_: self._start_setup())
        self.setup_row.add_suffix(self.setup_btn)
        inst_group.add(self.setup_row)

        self.install_row = Adw.ActionRow(
            title="3. Install iOS 6 on device",
            subtitle="Erases ALL data on the target device and installs legacy iOS",
        )
        self.install_btn = Gtk.Button(label="Install…", valign=Gtk.Align.CENTER)
        self.install_btn.add_css_class("destructive-action")
        self.install_btn.connect("clicked", lambda *_: self._confirm_install_start())
        self.install_row.add_suffix(self.install_btn)
        inst_group.add(self.install_row)
        box.append(inst_group)

        # Running device tools
        tools_group = Adw.PreferencesGroup(title="Connected iOS 6 Tools")
        self.ipa_row = Adw.ActionRow(
            title="Install an app (.ipa)",
            subtitle="Side-load a decrypted 32-bit IPA over USB",
            activatable=True,
        )
        self.ipa_row.add_suffix(Gtk.Image.new_from_icon_name("go-next-symbolic"))
        self.ipa_row.connect("activated", lambda *_: self._choose_ipa())
        tools_group.add(self.ipa_row)

        self.ssh_row = Adw.ActionRow(
            title="Open SSH terminal",
            subtitle="Root shell over USB on the running legacy iOS device",
            activatable=True,
        )
        self.ssh_row.add_suffix(Gtk.Image.new_from_icon_name("utilities-terminal-symbolic"))
        self.ssh_row.connect("activated", lambda *_: self._open_ssh_terminal())
        tools_group.add(self.ssh_row)
        box.append(tools_group)

        self.stack.add_named(scroll, "home")

    # ---------------- Task Page ----------------
    def _build_task_page(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_top=16, margin_bottom=18, margin_start=18, margin_end=18)
        self.task_heading = Gtk.Label(label="", xalign=0, wrap=True)
        self.task_heading.add_css_class("title-2")
        box.append(self.task_heading)

        # Prominent contextual action banner (replug cable, fingerprint prompt, USB stall hints)
        self.action_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.action_box.add_css_class("action-card")
        self.action_box.add_css_class("action-info")
        self.action_box.set_visible(False)
        self.action_title = Gtk.Label(label="", xalign=0, wrap=True)
        self.action_title.add_css_class("action-title")
        self.action_body = Gtk.Label(label="", xalign=0, wrap=True)
        self.action_usb = Gtk.Label(label="", xalign=0, wrap=True)
        self.action_usb.add_css_class("caption")
        self.action_box.append(self.action_title)
        self.action_box.append(self.action_body)
        self.action_box.append(self.action_usb)
        box.append(self.action_box)

        self.progress = Gtk.ProgressBar()
        self.progress.set_show_text(False)
        box.append(self.progress)

        self.task_stack = Gtk.Stack()
        self.rows_scroll = Gtk.ScrolledWindow(vexpand=True)
        self.rows_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.rows_group = Adw.PreferencesGroup()
        self.rows_box.append(self.rows_group)
        self.rows_scroll.set_child(self.rows_box)
        self.task_stack.add_named(self.rows_scroll, "rows")

        log_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        log_scroll = Gtk.ScrolledWindow(vexpand=True)
        self.log_view = Gtk.TextView(editable=False, cursor_visible=False, wrap_mode=Gtk.WrapMode.WORD_CHAR)
        self.log_view.add_css_class("log-view")
        self.log_buf = self.log_view.get_buffer()
        log_scroll.set_child(self.log_view)
        log_box.append(log_scroll)
        copy_btn = Gtk.Button(label="Copy log", halign=Gtk.Align.END)
        copy_btn.connect("clicked", self._copy_log)
        log_box.append(copy_btn)
        self.task_stack.add_named(log_box, "log")
        box.append(self.task_stack)

        self.task_foot = Gtk.Label(label="", xalign=0, wrap=True)
        self.task_foot.add_css_class("dim-label")
        box.append(self.task_foot)

        self.task_btn = Gtk.Button(label="Stop")
        self.task_btn.set_size_request(-1, 42)
        self.task_btn.connect("clicked", lambda *_: self._on_task_button())
        box.append(self.task_btn)

        self.stack.add_named(box, "task")

    # ---------------- DFU Guide Page ----------------
    def _build_dfu_page(self):
        clamp = Adw.Clamp(maximum_size=500, margin_top=24, margin_bottom=24, margin_start=20, margin_end=20)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14, valign=Gtk.Align.CENTER)
        clamp.set_child(box)

        self.dfu_title = Gtk.Label(label="Put device into DFU mode", xalign=0.5, wrap=True, justify=Gtk.Justification.CENTER)
        self.dfu_title.add_css_class("title-2")
        box.append(self.dfu_title)

        self.dfu_count = Gtk.Label(label="DFU", xalign=0.5)
        self.dfu_count.add_css_class("dfu-count")
        box.append(self.dfu_count)

        self.dfu_hint = Gtk.Label(label="", xalign=0.5, wrap=True, justify=Gtk.Justification.CENTER)
        self.dfu_hint.add_css_class("dim-label")
        box.append(self.dfu_hint)

        self.dfu_go_btn = Gtk.Button(label="I am holding Power + Home — Start countdown")
        self.dfu_go_btn.add_css_class("suggested-action")
        self.dfu_go_btn.add_css_class("pill")
        self.dfu_go_btn.set_size_request(-1, 44)
        self.dfu_go_btn.connect("clicked", self._on_dfu_go)
        box.append(self.dfu_go_btn)

        self.stack.add_named(clamp, "dfu")

    # ---------------- Status & Periodic Tick ----------------
    def _on_device_changed(self, _row, _pspec):
        if self.get_visible():
            self.user_picked_device = True
        self._refresh_status()

    def _refresh_status(self):
        prof = self.current_profile()
        br = is_boot_ready(prof)
        ir = is_install_ready(prof)

        self.boot_btn.set_sensitive(br and self.job is None)
        self.boot_btn.set_label(f"Boot iOS 6 on {prof.name} (Tethered)")
        self.boot_btn.set_tooltip_text("" if br else f"Run 'Download & build files' first for {prof.model}")

        self.boot_files_badge.set_text("Ready" if br else "Not built")
        self.boot_files_badge.set_css_classes(["badge-ok" if br else "badge-dim"])
        self.img_files_badge.set_text("Ready" if ir else "Not built")
        self.img_files_badge.set_css_classes(["badge-ok" if ir else "badge-dim"])
        self.install_btn.set_sensitive(ir and self.job is None)
        self.setup_btn.set_label("Rebuild" if ir else "Build")
        self.setup_btn.set_sensitive(self.job is None)

        if os.path.isdir("/sys/module/apple_mfi_fastcharge"):
            self.fastcharge_badge.set_text("Will auto-unload")
            self.fastcharge_badge.set_css_classes(["badge-warn"])
        else:
            self.fastcharge_badge.set_text("OK")
            self.fastcharge_badge.set_css_classes(["badge-ok"])

    def _tick(self):
        state, text, guess = detect_usb()
        if state != self.usb_state or self.usb_label.get_text() != text:
            self.usb_state = state
            self.usb_label.set_text(text)
            self.usb_label.set_css_classes(["usb-bar", f"usb-{state}"])
        if guess and not self.user_picked_device and not self.job:
            for i, p in enumerate(self.profiles):
                if p.model == guess and self.device_row.get_selected() != i:
                    self.device_row.set_selected(i)
                    self.user_picked_device = False
                    break
        if os.path.isdir("/sys/module/apple_mfi_fastcharge"):
            self.fastcharge_badge.set_text("Will auto-unload")
            self.fastcharge_badge.set_css_classes(["badge-warn"])
        else:
            self.fastcharge_badge.set_text("OK")
            self.fastcharge_badge.set_css_classes(["badge-ok"])
        # Live download progress update
        if self.job and "dl" in self.rows:
            for fname, size in list(self.dl.items()):
                if size > 0:
                    part = os.path.join(ROOT, "ipsw", fname + ".part")
                    try:
                        cur = os.path.getsize(part)
                    except OSError:
                        continue
                    self.rows["dl"].set_subtitle(f"{fname.split('_')[0]}: {cur / 1e6:.0f} / {size / 1e6:.0f} MB")
        # Detect stalled gaster Stage: SETUP / waiting for USB handle
        if self.job and self.prompt_mode is None and self.waiting_dfu_stage:
            import time
            if time.monotonic() - self.last_line_monotonic >= 10.0:
                self._set_action(
                    "dfu_stall",
                    "action-replug",
                    f"Waiting for DFU USB response ({self.waiting_dfu_stage})…",
                    "Keep the device screen black (DFU mode). If it exited DFU or stalled, stop and retry (use a plain USB 2.0 hub on AMD PCs).",
                    show_usb=True,
                )
        if self.prompt_mode in ("replug_gaster", "replug_ssh", "dfu_stall"):
            self._update_replug_usb_state(state)
        return True

    def _set_action(self, mode, css_variant, title, body, show_usb=False):
        self.prompt_mode = mode
        self.action_box.set_css_classes(["action-card", css_variant])
        self.action_title.set_text(title)
        self.action_body.set_text(body)
        self.action_usb.set_visible(show_usb)
        self.action_box.set_visible(True)
        if show_usb:
            self._update_replug_usb_state(self.usb_state)
        if mode in ("replug_gaster", "replug_ssh") and self.fast_timer_id is None:
            self.fast_timer_id = GLib.timeout_add(200, self._fast_usb_poll)

    def _clear_action(self):
        self.prompt_mode = None
        self.replug_cycles = 0
        self.replug_saw_unplug = False
        self.action_box.set_visible(False)
        if self.fast_timer_id is not None:
            GLib.source_remove(self.fast_timer_id)
            self.fast_timer_id = None

    def _fast_usb_poll(self):
        if not self.job or self.prompt_mode not in ("replug_gaster", "replug_ssh"):
            self.fast_timer_id = None
            return False
        state, text, _ = detect_usb()
        prev = self.usb_state
        if state != prev or self.usb_label.get_text() != text:
            self.usb_state = state
            self.usb_label.set_text(text)
            self.usb_label.set_css_classes(["usb-bar", f"usb-{state}"])
        if self.prompt_mode == "replug_gaster":
            if state == "none" and not self.replug_saw_unplug:
                self.replug_saw_unplug = True
                self.action_box.set_css_classes(["action-card", "action-info"])
                self.action_title.set_text(f"Disconnected — plug the cable back in now! ({self.replug_cycles + 1}/2)")
                self.action_body.set_text("Wait about 1 second, then plug the Lightning cable firmly back into your computer.")
            elif state != "none" and self.replug_saw_unplug:
                self.replug_saw_unplug = False
                self.replug_cycles += 1
                if self.replug_cycles < 2:
                    self.action_box.set_css_classes(["action-card", "action-replug"])
                    self.action_title.set_text(f"Reconnected ({self.replug_cycles}/2) — unplug once more!")
                    self.action_body.set_text("Unplug the cable again and plug it right back in so gaster can finish patching DFU.")
                else:
                    self.action_box.set_css_classes(["action-card", "action-ok"])
                    self.action_title.set_text("Replugged twice — finishing DFU exploit…")
                    self.action_body.set_text("Leave the cable plugged in. If it still waits, unplug and replug once more.")
        self._update_replug_usb_state(state)
        return True

    def _update_replug_usb_state(self, state):
        labels = {
            "none": "USB status: Disconnected (not detected by laptop)",
            "dfu": "USB status: Connected in DFU mode",
            "rec": "USB status: Connected in Recovery mode",
            "on": "USB status: Connected in normal mode",
        }
        self.action_usb.set_text(labels.get(state, f"USB status: {state}"))

    # ---------------- Navigation Helpers ----------------
    def _show_page(self, name, title, back=False, details=False):
        self.stack.set_visible_child_name(name)
        self.set_title(title)
        self.back_btn.set_visible(back)
        self.details_btn.set_visible(details)

    def _go_home(self):
        self._refresh_status()
        self._show_page("home", "Sundance-XL", back=False, details=False)

    def _on_toggle_details(self, btn):
        self.task_stack.set_visible_child_name("log" if btn.get_active() else "rows")

    def _copy_log(self, _btn):
        start, end = self.log_buf.get_bounds()
        txt = self.log_buf.get_text(start, end, False)
        self.get_clipboard().set(txt)

    def _reset_rows(self, items):
        parent = self.rows_group.get_parent()
        if parent:
            parent.remove(self.rows_group)
        self.rows_group = Adw.PreferencesGroup()
        self.rows_box.append(self.rows_group)
        self.rows = {}
        self.row_states = {}
        for key, label in items:
            self._add_status_row(key, label)

    def _add_status_row(self, key, title):
        row = Adw.ActionRow(title=title, use_markup=False)
        icon = Gtk.Image()
        row.add_suffix(icon)
        self.rows_group.add(row)
        self.rows[key] = row
        self.row_states[key] = ("idle", icon)
        return row

    def _set_row_state(self, key, state, subtitle=None):
        if key not in self.rows:
            return
        row = self.rows[key]
        if subtitle is not None:
            row.set_subtitle(subtitle)
        _, widget = self.row_states[key]
        row.remove(widget)
        if state == "run":
            w = Gtk.Spinner(spinning=True, valign=Gtk.Align.CENTER)
        elif state == "ok":
            w = Gtk.Image.new_from_icon_name("emblem-ok-symbolic")
            w.add_css_class("badge-ok")
        elif state == "fail":
            w = Gtk.Image.new_from_icon_name("dialog-error-symbolic")
            w.add_css_class("error")
        elif state == "note":
            w = Gtk.Image.new_from_icon_name("dialog-warning-symbolic")
            w.add_css_class("badge-warn")
        else:
            w = Gtk.Image()
        row.add_suffix(w)
        self.row_states[key] = (state, w)
        done = sum(1 for st, _ in self.row_states.values() if st == "ok")
        if self.row_states:
            self.progress.set_fraction(done / len(self.row_states))

    # ---------------- Actions ----------------
    def _run_job(self, kind, title, heading, args, rows):
        if self.job:
            return
        prof = self.current_profile()
        self.kind = kind
        self.task_title = title
        self.writing = False
        self.cancelled = False
        self.dl = {}
        self.last_lines = []
        self.phase = None
        self.waiting_dfu_stage = None
        self._clear_action()
        self.log_buf.set_text("")
        self.details_btn.set_active(False)
        self.task_stack.set_visible_child_name("rows")
        self.progress.set_fraction(0.0)
        self.progress.set_visible(kind != "check")
        self.task_heading.set_text(heading)
        self.task_foot.set_text("")
        self.task_btn.set_label("Stop")
        self.task_btn.set_sensitive(True)
        self._reset_rows(rows)
        self._show_page("task", title, back=False, details=True)
        env = {
            "DEVICE": prof.model,
            "NO_JB": "0" if self.jb_switch.get_active() else "1",
        }
        self.job = PtyJob(args, env, self._on_line, self._on_event, self._on_ask, self._on_end)

    def _start_check(self):
        self._run_job("check", "Computer check", "Checking dependencies…", ["check"], [])

    def _start_setup(self):
        prof = self.current_profile()
        self._run_job("setup", f"Build • {prof.model}", f"Preparing {prof.name}…", ["setup"], SETUP_STEPS)

    def _start_boot(self):
        prof = self.current_profile()
        self.phase = "boot"
        self._run_job(
            "boot",
            f"Boot • {prof.model}",
            f"Starting iOS 6 on {prof.name}…",
            ["boot"],
            [("boot", f"Send boot chain & kernel ({prof.model} / {prof.board_ap})")],
        )
        self._set_row_state("boot", "run")

    def _confirm_install_start(self):
        prof = self.current_profile()
        jb_note = "Cydia jailbreak will be included automatically." if self.jb_switch.get_active() else "Jailbreak disabled (NO_JB=1)."
        dlg = Adw.AlertDialog(
            heading=f"Erase {prof.name} ({prof.model})?",
            body=(
                f"This erases ALL data and iOS on {prof.name} ({prof.model} / {prof.board_ap}).\n\n"
                "• Legacy iOS starts tethered with this computer after every power-off.\n"
                "• Recovery is a full restore via Finder, iTunes, or Legacy iOS Kit.\n"
                "• Turn off Find My and charge above 50% first.\n"
                f"• {jb_note}"
            ),
        )
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("proceed", "Continue to Install")
        dlg.set_response_appearance("proceed", Adw.ResponseAppearance.DESTRUCTIVE)
        dlg.set_default_response("cancel")
        dlg.set_close_response("cancel")
        dlg.connect("response", lambda _d, r: self._on_install_start_resp(r))
        dlg.present(self)

    def _on_install_start_resp(self, resp):
        if resp == "proceed":
            prof = self.current_profile()
            self._run_job("install", f"Install • {prof.model}", f"Installing iOS 6 on {prof.name}…", ["install"], INSTALL_PHASES)

    def _choose_ipa(self):
        dlg = Gtk.FileDialog(title="Choose a decrypted 32-bit IPA")
        flt = Gtk.FileFilter()
        flt.set_name("iOS App Archives (*.ipa)")
        flt.add_pattern("*.ipa")
        flt.add_pattern("*.IPA")
        from gi.repository import Gio
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(flt)
        dlg.set_filters(filters)
        dlg.open_multiple(self, None, self._on_ipa_chosen)

    def _on_ipa_chosen(self, dlg, res):
        try:
            files = dlg.open_multiple_finish(res)
        except GLib.Error:
            return
        paths = [files.get_item(i).get_path() for i in range(files.get_n_items())]
        if paths:
            names = ", ".join(os.path.basename(p) for p in paths)
            self._run_job("app", "Install App", f"Installing {names}…", ["app", *paths], [("app", names)])
            self._set_row_state("app", "run")

    def _open_ssh_terminal(self):
        term = next((t for t in ("kitty", "alacritty", "xterm", "gnome-terminal", "konsole") if shutil.which(t)), None)
        if not term:
            self._simple_alert("No terminal found", "Install kitty, alacritty, or run: KIT=$PWD/third_party/Legacy-iOS-Kit bash -c '. tools/ssh6.sh; S'")
            return
        cmd = f"cd '{ROOT}' && export KIT='{ROOT}/third_party/Legacy-iOS-Kit' && . tools/ssh6.sh && echo 'Connected to iOS 6 USB SSH' && ssh -o StrictHostKeyChecking=no -p 2242 root@127.0.0.1"
        if term == "kitty":
            subprocess.Popen([term, "bash", "-lc", f"{cmd}; read -r -p 'Press Enter to close...'"])
        elif term == "alacritty":
            subprocess.Popen([term, "-e", "bash", "-lc", f"{cmd}; read -r -p 'Press Enter to close...'"])
        else:
            subprocess.Popen([term, "-e", f"bash -lc \"{cmd}; read -r\""])

    # ---------------- PTY Callbacks ----------------
    def _on_line(self, line):
        import time
        self.last_line_monotonic = time.monotonic()
        end = self.log_buf.get_end_iter()
        self.log_buf.insert(end, line + "\n")
        mark = self.log_buf.create_mark(None, self.log_buf.get_end_iter(), False)
        self.log_view.scroll_mark_onscreen(mark)
        self.log_buf.delete_mark(mark)
        self.last_lines = (self.last_lines + [line.strip()])[-5:]

        low = line.lower()
        target = self.phase or ("boot" if "boot" in self.rows else None)

        # Surface interactive/wait messages prominently instead of burying them in Details
        if "place your" in low and "fingerprint" in low:
            self._set_action(
                "fingerprint", "action-info",
                "Touch your fingerprint reader",
                "Needed for sudo to access USB DFU mode (a password prompt appears automatically if it doesn't match).",
            )
        elif "failed to match fingerprint" in low:
            self._set_action(
                "fingerprint", "action-replug",
                "Fingerprint didn't match — try again",
                "After a few tries, a password dialog will appear instead.",
            )
        elif "unplug and replug" in low:
            self.waiting_dfu_stage = None
            self.replug_cycles = 0
            self.replug_saw_unplug = (self.usb_state == "none")
            if self.replug_saw_unplug:
                self._set_action(
                    "replug_gaster", "action-info",
                    "Disconnected — plug the cable back in now! (1/2)",
                    "Wait about 1 second, then plug the Lightning cable firmly back into your computer.",
                    show_usb=True,
                )
            else:
                self._set_action(
                    "replug_gaster", "action-replug",
                    "Unplug the cable now (1/2)",
                    "Unplug the Lightning cable from your computer until the status below says Disconnected, then plug it back in.",
                    show_usb=True,
                )
            if target in self.rows:
                self.rows[target].set_subtitle("Waiting for you to unplug and replug the cable (2 times)…")
        elif "now you can boot untrusted images" in low:
            self.waiting_dfu_stage = None
            self._set_action(
                "done_pwn", "action-ok",
                "DFU exploit succeeded!",
                "Keep the cable plugged in — sending boot files now…",
            )
            if target in self.rows:
                self.rows[target].set_subtitle("Exploit succeeded — sending boot files…")
        elif "waiting for ssh" in low:
            self.waiting_dfu_stage = None
            self._set_action(
                "replug_ssh", "action-info",
                "Waiting for SSH over USB…",
                "This normally takes a few seconds. If nothing happens for ~30 s, unplug and replug the cable once.",
                show_usb=True,
            )
            if target in self.rows:
                self.rows[target].set_subtitle("Waiting for SSH over USB…")
        elif "ssh is up" in low:
            self._clear_action()
            if target in self.rows:
                self.rows[target].set_subtitle("SSH connected!")
        elif "already pwned" in low:
            if self.prompt_mode == "fingerprint":
                self._clear_action()
            if target in self.rows:
                self.rows[target].set_subtitle("Already pwned — resetting DFU state…")
        elif line.startswith("Stage: "):
            stg = line.split(":", 1)[1].strip()
            self.waiting_dfu_stage = f"Stage: {stg}" if stg in ("SETUP", "RESET", "SPRAY") else None
            if self.prompt_mode in ("fingerprint", "dfu_stall"):
                self._clear_action()
            if target in self.rows:
                labels = {
                    "RESET": "Running DFU exploit (1/4: RESET)…",
                    "SETUP": "Running DFU exploit (2/4: SETUP)…",
                    "SPRAY": "Running DFU exploit (3/4: SPRAY)…",
                    "PATCH": "Running DFU exploit (4/4: PATCH)…",
                }
                self.rows[target].set_subtitle(labels.get(stg, f"DFU exploit ({stg})…"))
        elif "waiting for the usb handle" in low:
            if self.prompt_mode == "fingerprint":
                self._clear_action()
            if self.prompt_mode is None:
                self.waiting_dfu_stage = "waiting for USB handle"
        elif "sent to " in low and line.startswith(">>"):
            self.waiting_dfu_stage = None
            self._clear_action()
            if target in self.rows:
                self.rows[target].set_subtitle("Boot files sent — watch the device screen!")
        elif "sep nonce saved" in low and target in self.rows:
            self.rows[target].set_subtitle("iBEC ready — sending DeviceTree and kernel…")

        if self.kind == "check":
            m = re.match(r"\s+(ok|missing|note)\s+(.+)", line)
            if m:
                key = f"chk_{len(self.rows)}"
                self._add_status_row(key, m.group(2))
                self._set_row_state(key, {"ok": "ok", "missing": "fail", "note": "note"}[m.group(1)])
        m = re.match(r"\[(\d+)/(\d+)\]\s*(.*)", line)
        if m:
            cur, total, desc = int(m.group(1)), int(m.group(2)), m.group(3)
            self.waiting_dfu_stage = None
            if self.prompt_mode in ("fingerprint", "dfu_stall", "replug_gaster", "done_pwn"):
                self._clear_action()
            if self.kind == "boot":
                self.progress.set_fraction(cur / max(1, total))
            if target in self.rows:
                self.rows[target].set_subtitle(desc)
        if self.writing and line.startswith(("clean GPT written", "Flashed")):
            self.writing = False
            self.task_btn.set_sensitive(True)
            self.task_foot.set_text("")

    def _on_event(self, words):
        if words[0] == "step" and len(words) >= 3 and words[1] in self.rows:
            self._set_row_state(words[1], words[2])
        elif words[0] == "dl" and len(words) >= 3 and "dl" in self.rows:
            fname, status = words[1], words[2]
            if status == "ok":
                self.dl[fname] = 0
                self._set_row_state("dl", "run", f"{fname.split('_')[0]} verified")
            elif status == "verify":
                self.dl[fname] = 0
                self._set_row_state("dl", "run", f"{fname.split('_')[0]}: verifying SHA-1…")
            else:
                self.dl[fname] = int(status)
                self._set_row_state("dl", "run", f"Downloading {fname.split('_')[0]}…")
        elif words[0] == "phase" and len(words) >= 2:
            for k, (st, _) in list(self.row_states.items()):
                if st == "run":
                    self._set_row_state(k, "ok", "")
            self.phase = words[1]
            self._set_row_state(self.phase, "run")
            self._show_page("task", self.task_title, back=False, details=True)
        elif words[0] == "dfu":
            self._on_dfu_event(words)

    def _on_dfu_event(self, words):
        state = words[1]
        if state == "ok":
            self.dfu_count.set_text("✓")
            self.dfu_title.set_text("DFU mode detected — let go!")
            self.dfu_hint.set_text("Sending boot files…")
            GLib.timeout_add(900, lambda: (self.job and self.stack.get_visible_child_name() == "dfu" and self._show_page("task", self.task_title, back=False, details=True)) or False)
        elif state == "retry":
            self.dfu_count.set_text("!")
            self.dfu_go_btn.set_sensitive(True)
            self.dfu_hint.set_text("Not in DFU mode yet (screen must stay black). Try again — on AMD PCs, use a USB 2.0 hub.")
        elif state in ("both", "home") and len(words) >= 3:
            self.dfu_count.set_text(words[2])
            if state == "both":
                self.dfu_title.set_text("Keep holding Power + Home")
            else:
                self.dfu_title.set_text("Let go of Power — keep holding Home")
            self.dfu_hint.set_text("Screen must stay black.")

    def _on_dfu_go(self, _btn):
        self.dfu_go_btn.set_sensitive(False)
        if self.job:
            self.job.send("")

    def _on_ask(self, kind):
        if kind == "dfu":
            prof = self.current_profile()
            where = "top-right edge" if prof.idiom == "pad" else "top edge"
            self.dfu_title.set_text("Hold Power and Home together")
            self.dfu_count.set_text("DFU")
            self.dfu_hint.set_text(f"On {prof.name}, Power is on the {where} and Home is the circular button.\nStart holding both, then click the button below.")
            self.dfu_go_btn.set_sensitive(True)
            self._show_page("dfu", "DFU Mode", back=True, details=False)
        elif kind == "yes":
            if self.job:
                self.job.send("yes")
        elif kind == "sudo":
            if self.prompt_mode == "fingerprint":
                self._clear_action()
            self._ask_sudo()
        elif kind == "erase":
            self._ask_erase()

    def _ask_sudo(self):
        dlg = Adw.AlertDialog(
            heading="Administrator password",
            body="Needed to access USB DFU mode or unload apple_mfi_fastcharge. Sent directly to sudo — never saved or logged.",
        )
        entry = Gtk.PasswordEntry(show_peek_icon=True, activates_default=True)
        dlg.set_extra_child(entry)
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("ok", "OK")
        dlg.set_default_response("ok")
        dlg.set_response_appearance("ok", Adw.ResponseAppearance.SUGGESTED)

        def on_resp(_d, r):
            pw = entry.get_text()
            entry.set_text("")
            if not self.job:
                return
            if r == "ok":
                self.job.send(pw)
            else:
                self.cancelled = True
                self.job.stop()

        dlg.connect("response", on_resp)
        dlg.present(self)
        entry.grab_focus()

    def _ask_erase(self):
        prof = self.current_profile()
        dlg = Adw.AlertDialog(
            heading=f"Erase {prof.name} NOW?",
            body=f"The next step writes to {prof.name} ({prof.model} / {prof.board_ap}) storage.\nAll data will be erased. Do NOT unplug the cable while writing.",
        )
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("erase", "ERASE & Write")
        dlg.set_response_appearance("erase", Adw.ResponseAppearance.DESTRUCTIVE)
        dlg.set_default_response("cancel")

        def on_resp(_d, r):
            if not self.job:
                return
            if r == "erase":
                self.writing = True
                self.task_btn.set_sensitive(False)
                self.task_foot.set_text("Writing to device storage — do NOT unplug the cable!")
                self._show_page("task", self.task_title, back=False, details=True)
                self.job.send("ERASE")
            else:
                self.cancelled = True
                self.job.send("no")

        dlg.connect("response", on_resp)
        dlg.present(self)

    def _on_end(self, code):
        self.job = None
        self.writing = False
        self.waiting_dfu_stage = None
        self._clear_action()
        self.task_btn.set_sensitive(True)
        if self.cancelled and code:
            code = -1
        ok = code == 0
        if self.kind == "check":
            bad = any(st == "fail" for st, _ in self.row_states.values())
            self.task_heading.set_text("Some requirements are missing" if bad else "Everything needed is installed")
            self.task_foot.set_text("Install missing items, then check again." if bad else "")
        else:
            for k, (st, _) in list(self.row_states.items()):
                if st == "run":
                    self._set_row_state(k, "ok" if ok else ("fail" if code > 0 else "note"))
            if ok:
                self.progress.set_fraction(1.0)
            titles = {
                "setup": "Ready to install!",
                "boot": "iOS 6 is starting on your device!",
                "install": "iOS 6 + Cydia installed and starting!",
                "app": "App installed!",
            }
            self.task_heading.set_text(titles.get(self.kind, "Done") if ok else ("Stopped" if code < 0 else "Something went wrong"))
            self.task_foot.set_text("" if ok or code < 0 else "\n".join(self.last_lines))
        self.task_btn.set_label("Done")
        self._show_page("task", self.task_title, back=False, details=True)

    def _on_task_button(self):
        if self.job:
            self._on_back()
        else:
            self._go_home()

    def _on_back(self):
        if not self.job:
            self._go_home()
            return
        if self.writing:
            self._simple_alert("Writing to device", "Do not stop or close while writing to device storage.")
            return
        dlg = Adw.AlertDialog(heading="Stop current task?", body="Completed setup steps are kept.")
        dlg.add_response("keep", "Keep going")
        dlg.add_response("stop", "Stop")
        dlg.set_response_appearance("stop", Adw.ResponseAppearance.DESTRUCTIVE)
        dlg.connect("response", lambda _d, r: (r == "stop" and self.job and not self.writing and (setattr(self, "cancelled", True) or self.job.stop())))
        dlg.present(self)

    def _simple_alert(self, heading, body):
        dlg = Adw.AlertDialog(heading=heading, body=body)
        dlg.add_response("ok", "OK")
        dlg.present(self)

    def _on_close_request(self, _win):
        if self.writing:
            self._simple_alert("Writing to device", "Closing now would leave the device half installed.")
            return True
        if self.job:
            self.job.stop()
        return False


class SundanceXLApp(Adw.Application):
    def __init__(self):
        super().__init__(application_id="dev.sundance_xl.installer")
        self.win = None

    def do_activate(self):
        if not self.win:
            provider = Gtk.CssProvider()
            provider.load_from_data(CSS)
            Gtk.StyleContext.add_provider_for_display(
                Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )
            self.win = SundanceXLWindow(self)
        self.win.present()


def main():
    app = SundanceXLApp()
    return app.run(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
