#!/usr/bin/env python3
"""Hardware video for the 5s: iOS 10.2.1's own 32-bit H.264 and MPEG-4 decoder plug-ins and its H.264 encoder, taken out of its dyld cache with the same steps as
the GPU driver (build_gpu.py), a small library for the calls iOS 6 lacks, and front doors at the names iOS 6 loads.
usage: build_video.py IOS10_ROOT STAGE OUT_TREE   (STAGE: where Skeuse's software H264H2.videodecoder is)"""
import os, shutil, struct, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__)); STAGE, FINAL = map(os.path.abspath, sys.argv[2:4]); sys.argv = [sys.argv[0], sys.argv[1], FINAL]
__file__ = HERE + "/build_gpu.py"; exec(open(__file__).read().split("\nX.main()")[0])   # its helpers and paths, not its build
VD = "/System/Library/VideoDecoders/"; ENC = "/System/Library/VideoEncoders/H264H4.videoencoder";   # iOS 6 looks for the encoder under the same name
LIB = b"/usr/lib/libA5sVideo.dylib"; N = ("H264H6", "MP4VH6")
L.COMPAT_PATH = R.COMPAT_PATH = LIB
L.COMPAT_SYMS.clear(); L.COMPAT_SYMS.update((b"_IOConnectCallStructMethod", b"_FigSignalErrorAt2", b"_os_release", b"_voucher_adopt", b"_voucher_copy", b"_kVTDecompressionPropertyKey_EnableIOFenceDecode",
    b"_kCMSampleAttachmentKey_BytesOfClearDataCount", b"_kCMSampleAttachmentKey_CryptorInitializationVector", b"_FigH264Bridge_CreateHLSfMP4ParsingInfoFromAVCCData",
    b"_FigH264Bridge_HLSfMP4ParsingInfoDestroy", b"_FigH264Bridge_LocateSliceHeaderForHLSfMP4EncryptableNAL",
    b"_kCMFormatDescriptionColorPrimaries_P3_D65", b"_kVTCompressionPropertyKey_AverageNonDroppableFrameRate", b"_kVTCompressionPropertyKey_MultiPassStorage",
    b"_kVTCompressionProperty_SoftMinH264QuantizationParameter", *(b"_kVTMultiPassStorageStep_Get%sTimeStamp" % x for x in (b"First", b"Last", b"Next")),
    b"_VTEncoderSessionSetTimeRangesForNextPass", *(b"_VTMultiPassStorage" + x for x in (b"GetTypeID", b"GetTimeStamp", b"CopyDataAtTimeStamp", b"SetDataAtTimeStamp", b"SetIdentifier"))))
X.GLES10_TARGETS = R.TARGETS = [(VD + n + ".videodecoder", tmp + VD + n + ".videodecoder") for n in N] + [(ENC, tmp + ENC)]; sys.argv = sys.argv[:1]
os.makedirs(tmp + VD); os.makedirs(os.path.dirname(tmp + ENC)); os.makedirs(tmp + "/usr/lib"); X.main()
for _, p in X.GLES10_TARGETS: L.patch_binary(p)
R.main()
# The encoder's queue of pictures is shared with the kernel, whose entries are 0xe60 bytes; the 32-bit ones end in a shorter pointer and have 0xe58.
b = bytearray(open(tmp + ENC, "rb").read()); h = lambda i: struct.unpack_from("<2H", b, i); T = range(0x1000, 0x30000, 2)   # thumb code
mov = [i for i in T if h(i)[0] == 0xf640 and h(i)[1] & 0xf0ff == 0x6058]; add = [i for i in T if h(i)[0] & 0xfff0 == 0xf600 and h(i)[1] & 0xf0ff == 0x6058]
last = b.count(struct.pack("<2H", 0xf8c0, 0x1e4c)); assert (len(mov), len(add), last) == (39, 1, 1), (len(mov), len(add), last)
for i in mov[:-1] + add: struct.pack_into("<H", b, i + 2, h(i)[1] + 8)   # the last movw is a line number of an error text
open(tmp + ENC, "wb").write(b.replace(struct.pack("<2H", 0xf8c0, 0x1e4c), struct.pack("<2H", 0xf8c0, 0x1e50))); print("  H264H4.videoencoder: queue entries are the kernel's size")
for _, p in X.GLES10_TARGETS:
    a = text_refs(p); K.compact_dylib(p); b = text_refs(p); assert a and a == b, f"{p}: {len(set(a.items()) ^ set(b.items()))} data references not moved"; strings_last(p)
    subprocess.run([BIN + "/ldid", "-S", p], check=True); print(f"  {os.path.basename(p)}: all {len(a)} data references follow the move")
def lib(src, out, name, *a, libs=()):
    c = [BIN + "/clang", "-target", "armv7s-apple-ios6.0", "-isysroot", SDK, "-O2", "-fno-stack-protector", "-fvisibility=hidden", "-Wall", "-Wno-incompatible-sysroot", *a]
    subprocess.run([*c, "-c", f"{HERE}/{src}", "-o", "o.o"], check=True)
    subprocess.run([BIN + "/ld", "-arch", "armv7s", "-dylib", "-ios_version_min", "6.0", "-compatibility_version", "1.0", "-current_version", "1.0", "-install_name", name, "-o", out, "o.o", "-syslibroot", SDK, "-lSystem", *libs], check=True)
    subprocess.run([BIN + "/ldid", "-S", out], check=True)
lib("a5s_video.c", tmp + LIB.decode(), LIB.decode(), libs=("-framework", "CoreFoundation"))
for new, old, sw in (("H264H6", "H264H2", "H264SW"), ("MP4VH6", "MP4VH2", "MP4VSW")):
    q = VD + old + ".videodecoder"; lib("a5s_vdec.c", tmp + q, q, f"-DNEW={new}", f"-DNEWREG={new}Register", f"-DOLD={sw}", f"-DREG={old}Register", libs=("-framework", "IOKit", "-framework", "CoreFoundation"))
    assert b"libA5sVideo" not in open(STAGE + q, "rb").read() and b"H264H6Register" not in open(STAGE + q, "rb").read() and b"MP4VH6Register" not in open(STAGE + q, "rb").read(), "STAGE already has the front doors: build from a fresh one"
    shutil.copy(STAGE + q, tmp + VD + sw + ".videodecoder")
if os.environ.get("VIDEO_ALSO_H4") == "1":   # iPad 6.1.3 (A6X) may load H264H4/MP4VH4 instead of H264H2/MP4VH2
    for new, old, sw in (("H264H6", "H264H4", "H264SW4"), ("MP4VH6", "MP4VH4", "MP4VSW4")):
        q = VD + old + ".videodecoder"
        if not os.path.exists(STAGE + q): continue
        lib("a5s_vdec.c", tmp + q, q, f"-DNEW={new}", f"-DNEWREG={new}Register", f"-DOLD={sw}", f"-DREG={old}Register", libs=("-framework", "IOKit", "-framework", "CoreFoundation"))
        shutil.copy(STAGE + q, tmp + VD + sw + ".videodecoder")
for t in ("System", "usr"): shutil.copytree(tmp + "/" + t, FINAL + "/" + t, dirs_exist_ok=True)
print("built into", FINAL)
