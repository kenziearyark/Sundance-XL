<img style="max-width: 40%; height: auto; display: block; margin: 0 auto;" src="docs/img/logo.png" alt="Sundance XL">

<h1 align="center">WARNING: DONT USE YET!</h1>
<h1 align="center">Sundance XL</h1>

<p align="center"><b>iOS 6.1.4 running natively on your iPad Mini 2</b></p>

[Status in detail](docs/STATUS.md) · [How the port works](docs/PORT.md) · [Manual steps](docs/MANUAL.md)

 <!--[Lock screen, home screen, and Safari screenshots](docs/img/screens.webp)!-->

Sundance XL is a port of [Sundance](https://github.com/RosemGuy/Sundance) by RosemGuy, and [Skeuse](https://github.com/KiwiOnGit/Skeuse) by KiwiOnGit, which runs the 32-bit iOS 6.1.4 on a patched 64-bit iOS 10.2.1 kernel. Skeuse did the hard part; here are the iPad port and an installer.

> [!WARNING]
> - **Installing erases the whole iPad.** Going back means a full restore to the latest iOS 12.
> - **Tethered:** after every power-off the iPad needs this computer to start.
> - **Tested only for iPad4,5**. Other models such as **iPad4,4** not tested.
> - **Weak security:** code signing checks are off and the keychain is only obfuscated. No real accounts or private data.
> - Tested on one iPad. No warranty.

## Install

You need Linux on a 64-bit Intel or AMD computer, 30 GB of free space on a Linux file system, and a USB cable.

```sh
git clone https://github.com/RosemGuy/Sundance
cd Sundance
./ios6
```

A window opens (its toolkit, Qt, is downloaded once if you do not have it):

![The installer: main page, building, DFU mode countdown, question before erasing](docs/img/installer.webp)

1. **Check this computer** tells you which packages are missing.
2. **Prepare** downloads 5.7 GB from Apple and builds everything. No iPad needed.
3. **Install on the iiPad** erases the iPad and guides you through DFU mode.

Everything also works in a terminal: `./ios6 check`, `./ios6 setup`, `./ios6 install`, or `./ios6 menu`.

`setup` can be stopped and started again; finished steps are kept. `install` first reads the storage without writing, stops at anything unknown, and asks before it erases.

After every power-off: **Start iOS 6**, or `./ios6 boot`.

Apps: drop an IPA on the window, or `./ios6 app APP.ipa`, with the iPad running and connected. They must be 32-bit, for iOS 6 or older and not encrypted by the App Store.

<!-- ## What works

| | |
| --- | --- |
| ✅ Works | display, touch, GPU, sound and microiPad, Wi-Fi, app installs, hardware video decoding, front camera, motion, light and proximity sensors |
| 🟡 With limits | Touch ID (enrolling is moody), rear camera (video up to 720p, no flash), Safari (no YouTube or other sites with very new JavaScript), Bluetooth (no sound), location and compass (over Wi-Fi, no GPS; fresh, little tested), cellular (outgoing calls ring at the other side, no sound in calls yet) |
| ❌ Not yet | incoming calls, SMS, starting without a computer |
| ❔ Not tested | mobile internet, games | -->

Numbers and details: [docs/STATUS.md](docs/STATUS.md). Touch ID and cellular need extra steps after the installation, with files Apple signs for your iPad: [docs/PORT.md](docs/PORT.md).

## If something goes wrong

- **The window does not open:** on Debian/Ubuntu `sudo apt install python3-venv libxcb-cursor0`; `./ios6 menu` works without it.
- **No DFU mode:** the screen must stay black. Try a USB-A port without a hub, and another cable.
- **"iBEC did not come up" or no SSH:** replug the cable, enter DFU mode again and repeat the command.
- **The iPad drops off USB again and again:** the kernel module `apple_mfi_fastcharge` can do that. `sudo modprobe -r apple_mfi_fastcharge` unloads it until the next restart.
- **`gaster` hangs or USB resets in a virtual machine:** QEMU's USB emulation is not good enough for this. Use a computer directly.
- **A setup step failed:** the reason is in `work/logs/`. Fix it and run `./ios6 setup` again.
- **Back to iOS 12:** restore with Finder, iTunes or [Legacy iOS Kit](https://github.com/LukeZGD/Legacy-iOS-Kit).

For an [issue](https://github.com/RosemGuy/Sundance/issues), add the log, but remove your ECID, serial number and iPad number first.

## Credits

- [RosemGuy/Sundance](https://github.com/RosemGuy/Sundance): the port for A7 iPhone devices.
- [KiwiOnGit/Skeuse](https://github.com/KiwiOnGit/Skeuse): the original port, kernel patches, overlay and tools
- [Legacy iOS Kit](https://github.com/LukeZGD/Legacy-iOS-Kit) and the authors of the tools it bundles
- [Theos SDKs](https://github.com/theos/sdks) and [L1ghtmann's iOS toolchain](https://github.com/L1ghtmann/llvm-project)
- 5s port by RosemaryDude, written with Claude Code; touch, Wi-Fi and installer fixes by [lvyufeng](https://github.com/lvyufeng)

No Apple files are included; the scripts download them from Apple. GPL-2.0, like Skeuse. Not affiliated with Apple. The name is Apple's own codename for iOS 6.0.
