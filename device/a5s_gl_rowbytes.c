/*
 * Sundance-XL — GL_APPLE_row_bytes + 1_5_5_5_REV fix for iOS 10 GLEngin1 under iOS 6 QuartzCore.
 * Adapted from Skeuse tools/skeuse_gl_rowbytes.c
 * Copyright (C) 2026  KiwiOnGit, Sundance-XL contributors
 * GPL-2.0-or-later, see LICENSE.
 *
 * Unlike Skeuse's hardcoded compacted __TEXT VA (0x2cf48000), this resolves both __TEXT
 * and the 2nd __DATA segment dynamically from the loaded Mach-O header, gated on LC_UUID
 * and exact function-pointer validation before modifying any slot.
 */
#include <fcntl.h>
#include <mach-o/loader.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <syslog.h>
#include <unistd.h>

extern uint32_t _dyld_image_count(void);
extern const struct mach_header *_dyld_get_image_header(uint32_t i);
extern const char *_dyld_get_image_name(uint32_t i);
extern void _dyld_register_func_for_add_image(void (*f)(const struct mach_header *, intptr_t));

#define GL_UNPACK_ALIGNMENT            0x0CF5
#define GL_PACK_ROW_BYTES_APPLE        0x8A15
#define GL_UNPACK_ROW_BYTES_APPLE      0x8A16
#define GL_UNPACK_CLIENT_STORAGE_APPLE 0x85B2

static void glrb_log(const char *fmt, unsigned a, unsigned b, unsigned c, unsigned d) {
    static int n;
    if (n >= 80 || access("/private/var/tmp/a5s_no_glrblog", F_OK) == 0) return;
    n++;
    char t[200];
    int k = snprintf(t, sizeof t, "pid=%d ", (int)getpid());
    k += snprintf(t + k, sizeof t - k, fmt, a, b, c, d);
    if (k < (int)sizeof t - 1) t[k++] = '\n';
    int fd = open("/private/var/tmp/a5s_glrb.log", O_WRONLY | O_CREAT | O_APPEND, 0666);
    if (fd >= 0) {
        (void)write(fd, t, (size_t)k);
        close(fd);
    }
}

typedef void (*pixel_store_fn)(void *gc, uint32_t pname, int32_t param);
typedef void (*tex_fn)(void *gc, uint32_t target, int32_t level, int32_t a3, int32_t a4,
                       int32_t w, int32_t h, uint32_t format, uint32_t type, const void *pixels);

#define NSTATE 16
static struct { void *gc; int32_t row_bytes; int32_t align; } g_state[NSTATE];
static volatile uint32_t g_lock;
static unsigned g_next;

static void lock(void)   { while (__sync_lock_test_and_set(&g_lock, 1U)) __asm__ volatile("yield"); }
static void unlock(void) { __sync_lock_release(&g_lock); }

static int slot_for(void *gc, int create) {
    for (int i = 0; i < NSTATE; i++) if (g_state[i].gc == gc) return i;
    if (!create) return -1;
    int i = (int)(g_next++ % NSTATE);
    g_state[i].gc = gc;
    g_state[i].row_bytes = 0;
    g_state[i].align = 4;
    return i;
}

static void get_state(void *gc, int32_t *rb, int32_t *align) {
    lock();
    int i = slot_for(gc, 0);
    *rb = i < 0 ? 0 : g_state[i].row_bytes;
    *align = i < 0 ? 4 : g_state[i].align;
    unlock();
}

static int bytes_per_pixel(uint32_t format, uint32_t type) {
    int comps;
    switch (format) {
    case 0x1906: case 0x1909: case 0x1903: comps = 1; break;  /* ALPHA, LUMINANCE, RED_EXT */
    case 0x190A: case 0x8227: comps = 2; break;               /* LUMINANCE_ALPHA, RG_EXT */
    case 0x1907: comps = 3; break;                            /* RGB */
    case 0x1908: case 0x80E1: comps = 4; break;               /* RGBA, BGRA */
    case 0x8A1F: return 2;                                    /* RGB_422_APPLE */
    default: return 0;
    }
    switch (type) {
    case 0x1401: return comps;                                /* UNSIGNED_BYTE */
    case 0x8363: case 0x8033: case 0x8034:                    /* 565, 4444, 5551 */
    case 0x8365: case 0x8366:                                 /* 4444_REV, 1555_REV */
        return 2;
    case 0x8367: return 4;                                    /* 8888_REV (BGRA) */
    case 0x8D61: case 0x140B: return 2 * comps;               /* HALF_FLOAT(_OES) */
    case 0x1406: return 4 * comps;                            /* FLOAT */
    default: return 0;
    }
}

static void *repack(void *gc, int32_t w, int32_t h, uint32_t format, uint32_t type, const void *pixels) {
    int32_t rb, align;
    get_state(gc, &rb, &align);
    if (rb <= 0 || !pixels || w <= 0 || h <= 0) return NULL;
    int bpp = bytes_per_pixel(format, type);
    if (!bpp) return NULL;
    size_t packed = (size_t)w * (size_t)bpp;
    size_t dst_rb = (packed + (size_t)align - 1u) & ~((size_t)align - 1u);
    if ((size_t)rb == dst_rb || (size_t)rb < packed) return NULL;
    if (dst_rb > (64u << 20) / (size_t)h) return NULL;
    uint8_t *dst = malloc(dst_rb * (size_t)h);
    if (!dst) return NULL;
    const uint8_t *src = (const uint8_t *)pixels;
    for (int32_t y = 0; y < h; y++)
        memcpy(dst + (size_t)y * dst_rb, src + (size_t)y * (size_t)rb, packed);
    return dst;
}

static pixel_store_fn g_ps[2];
static tex_fn g_ti[4], g_ts[4];

static void ps_common(pixel_store_fn orig, void *gc, uint32_t pname, int32_t param) {
    if (pname == GL_UNPACK_ROW_BYTES_APPLE || pname == GL_PACK_ROW_BYTES_APPLE) {
        if (pname == GL_UNPACK_ROW_BYTES_APPLE && param >= 0) {
            lock();
            g_state[slot_for(gc, 1)].row_bytes = param;
            unlock();
        }
        return;
    }
    if (pname == GL_UNPACK_CLIENT_STORAGE_APPLE)
        return;
    if (pname == GL_UNPACK_ALIGNMENT && (param == 1 || param == 2 || param == 4 || param == 8)) {
        lock();
        g_state[slot_for(gc, 1)].align = param;
        unlock();
    }
    orig(gc, pname, param);
}

#define PS(n) static void ps##n(void *gc, uint32_t p, int32_t v) { ps_common(g_ps[n], gc, p, v); }
PS(0) PS(1)

static int is_1555(uint32_t f, uint32_t ty) {
    return (ty == 0x8366 && (f == 0x80E1 || f == 0x1908 || f == 0x1907)) || (ty == 0x8034 && f == 0x80E1);
}

static void *expand_1555_rev_to_bgra8(void *gc, int32_t w, int32_t h, int32_t ifmt, const void *pixels) {
    if (!pixels || w <= 0 || h <= 0) return NULL;
    if ((size_t)w > (16u << 20) / (size_t)h) return NULL;
    int32_t rb, align;
    get_state(gc, &rb, &align);
    size_t packed = (size_t)w * 2u;
    size_t src_rb = (rb > 0 && (size_t)rb >= packed)
                        ? (size_t)rb
                        : ((packed + (size_t)align - 1u) & ~((size_t)align - 1u));
    uint8_t *dst = malloc((size_t)w * (size_t)h * 4u);
    if (!dst) return NULL;
    const uint8_t *src = (const uint8_t *)pixels;
    int opaque = (ifmt == 0x1907);
    if (!opaque) {
        int any_a = 0;
        for (int32_t y = 0; y < h && !any_a; y++) {
            const uint16_t *row = (const uint16_t *)(src + (size_t)y * src_rb);
            for (int32_t x = 0; x < w; x++) {
                if (row[x] & 0x8000u) { any_a = 1; break; }
            }
        }
        if (!any_a) opaque = 1;
    }
    for (int32_t y = 0; y < h; y++) {
        const uint16_t *srow = (const uint16_t *)(src + (size_t)y * src_rb);
        uint8_t *drow = dst + (size_t)y * (size_t)w * 4u;
        for (int32_t x = 0; x < w; x++) {
            uint16_t p = srow[x];
            uint32_t r5 = (p >> 10) & 31u;
            uint32_t g5 = (p >>  5) & 31u;
            uint32_t b5 =  p        & 31u;
            drow[x * 4 + 0] = (uint8_t)((b5 << 3) | (b5 >> 2));
            drow[x * 4 + 1] = (uint8_t)((g5 << 3) | (g5 >> 2));
            drow[x * 4 + 2] = (uint8_t)((r5 << 3) | (r5 >> 2));
            drow[x * 4 + 3] = opaque ? 0xFFu : ((p & 0x8000u) ? 0xFFu : 0x00u);
        }
    }
    return dst;
}

#define TI(n) static void ti##n(void *gc, uint32_t t, int32_t l, int32_t ifmt, int32_t w, int32_t h, \
        uint32_t border, uint32_t f, uint32_t ty, const void *px) { \
    void *c = NULL; \
    if (is_1555(f, ty)) { \
        c = expand_1555_rev_to_bgra8(gc, w, h, ifmt, px); \
        if (c || !px) { ifmt = 0x1908; f = 0x80E1; ty = 0x1401; } \
    } else { \
        c = repack(gc, w, h, f, ty, px); \
    } \
    ((void (*)(void *, uint32_t, int32_t, int32_t, int32_t, int32_t, uint32_t, uint32_t, uint32_t, const void *))g_ti[n]) \
        (gc, t, l, ifmt, w, h, border, f, ty, c ? c : px); \
    free(c); }
#define TS(n) static void ts##n(void *gc, uint32_t t, int32_t l, int32_t x, int32_t y, int32_t w, int32_t h, \
        uint32_t f, uint32_t ty, const void *px) { \
    void *c = NULL; \
    if (is_1555(f, ty)) { \
        c = expand_1555_rev_to_bgra8(gc, w, h, 0x1908, px); \
        if (c || !px) { f = 0x80E1; ty = 0x1401; } \
    } else { \
        c = repack(gc, w, h, f, ty, px); \
    } \
    g_ts[n](gc, t, l, x, y, w, h, f, ty, c ? c : px); \
    free(c); }
TI(0) TI(1) TI(2) TI(3)
TS(0) TS(1) TS(2) TS(3)

/* Offsets relative to 2nd __DATA segment (slot_off) and __TEXT (fn_off, Thumb bit set)
 * for iOS 10.2.1 (14D27) armv7s GLEngin1 (LC_UUID below). Independent of compaction base. */
static const struct { uint32_t slot_off, fn_off; void **saved; void *wrapper; } k_sites[] = {
    { 0x9d0, 0x32bf5, (void **)&g_ps[0], (void *)ps0 },
    { 0x9cc, 0x1188d, (void **)&g_ps[1], (void *)ps1 },
    { 0x028, 0x123a7, (void **)&g_ti[0], (void *)ti0 },
    { 0xed0, 0x3cd57, (void **)&g_ti[1], (void *)ti1 },
    { 0xed4, 0x3ce53, (void **)&g_ti[2], (void *)ti2 },
    { 0x02c, 0x3cd8d, (void **)&g_ti[3], (void *)ti3 },
    { 0xed8, 0x3d98f, (void **)&g_ts[0], (void *)ts0 },
    { 0xedc, 0x3db55, (void **)&g_ts[1], (void *)ts1 },
    { 0x030, 0x12e4b, (void **)&g_ts[2], (void *)ts2 },
    { 0x034, 0x3d9c5, (void **)&g_ts[3], (void *)ts3 },
};

static const uint8_t k_glengin1_uuid[16] = {
    0xCC, 0x71, 0x24, 0x95, 0xC7, 0xF5, 0x31, 0x53,
    0xB8, 0x34, 0x60, 0xF6, 0x8E, 0xE6, 0x99, 0xCB,
};

static const uint8_t *image_uuid(const struct mach_header *mh) {
    if (!mh || mh->magic != MH_MAGIC) return NULL;
    const uint8_t *lc = (const uint8_t *)(mh + 1);
    const uint8_t *end = lc + mh->sizeofcmds;
    for (uint32_t i = 0; i < mh->ncmds && lc + 8 <= end; i++) {
        const struct load_command *cmd = (const struct load_command *)lc;
        if (cmd->cmdsize < 8 || lc + cmd->cmdsize > end) return NULL;
        if (cmd->cmd == LC_UUID && cmd->cmdsize >= 24) return lc + 8;
        lc += cmd->cmdsize;
    }
    return NULL;
}

static uintptr_t find_second_data_seg(const struct mach_header *mh, intptr_t slide, uint32_t *out_size) {
    const uint8_t *lc = (const uint8_t *)(mh + 1);
    const uint8_t *end = lc + mh->sizeofcmds;
    int seen = 0;
    for (uint32_t i = 0; i < mh->ncmds && lc + 8 <= end; i++) {
        const struct load_command *cmd = (const struct load_command *)lc;
        if (cmd->cmdsize < 8 || lc + cmd->cmdsize > end) return 0;
        if (cmd->cmd == LC_SEGMENT && cmd->cmdsize >= sizeof(struct segment_command)) {
            const struct segment_command *seg = (const struct segment_command *)lc;
            if (!strncmp(seg->segname, "__DATA", 16)) {
                seen++;
                if (seen == 2) {
                    if (out_size) *out_size = seg->vmsize;
                    return (uintptr_t)seg->vmaddr + (uintptr_t)slide;
                }
            }
        }
        lc += cmd->cmdsize;
    }
    return 0;
}

static void on_add_image(const struct mach_header *mh, intptr_t slide) {
    static volatile uint32_t done;
    if (done) return;
    const uint8_t *uuid = image_uuid(mh);
    if (!uuid || memcmp(uuid, k_glengin1_uuid, 16) != 0) return;

    uint32_t data_sz = 0;
    uintptr_t data_base = find_second_data_seg(mh, slide, &data_sz);
    uintptr_t text_base = (uintptr_t)mh;
    if (!data_base || data_sz < 0xee0u) {
        syslog(LOG_ERR, "a5s_gl_rowbytes: missing 2nd __DATA segment (size=%#x)", data_sz);
        return;
    }
    const size_t n = sizeof(k_sites) / sizeof(k_sites[0]);
    for (size_t i = 0; i < n; i++) {
        uint32_t cur = *(volatile uint32_t *)(data_base + k_sites[i].slot_off);
        uint32_t exp = (uint32_t)(text_base + k_sites[i].fn_off);
        if (cur != exp) {
            syslog(LOG_ERR, "a5s_gl_rowbytes: slot +%#x holds %#x, expected %#x; not patching",
                   k_sites[i].slot_off, cur, exp);
            glrb_log("MISMATCH slot=+%#x cur=%#x exp=%#x", k_sites[i].slot_off, cur, exp, 0);
            return;
        }
    }
    for (size_t i = 0; i < n; i++) {
        volatile uint32_t *slot = (volatile uint32_t *)(data_base + k_sites[i].slot_off);
        *k_sites[i].saved = (void *)(uintptr_t)*slot;
        *slot = (uint32_t)(uintptr_t)k_sites[i].wrapper;
    }
    done = 1;
    syslog(LOG_NOTICE, "a5s_gl_rowbytes: GL_APPLE_row_bytes + 1_5_5_5_REV enabled (%u slots)", (unsigned)n);
    glrb_log("INSTALLED %u slots text=%#x data=%#x", (unsigned)n, (unsigned)text_base, (unsigned)data_base, 0);
}

__attribute__((constructor))
static void a5s_gl_rowbytes_init(void) {
    _dyld_register_func_for_add_image(on_add_image);
}
