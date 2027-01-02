/*
 * Sundance-XL — Dynamic QuartzCore glFlush-on-swap + vsync grace for iOS 6 + iOS 10 GLEngin1.
 * Adapted from Skeuse tools/skeuse_ca_flush.c
 * Copyright (C) 2026  KiwiOnGit, Sundance-XL contributors
 * GPL-2.0-or-later, see LICENSE.
 *
 * Unlike Skeuse's hardcoded iOS 6.1.4 (10B350) QuartzCore offsets, this resolves
 * QuartzCore's __DATA pointers to IOMobileFramebufferSwapBegin and the VSync
 * enable/disable functions dynamically via dlsym() + Mach-O segment scanning.
 */
#include <dlfcn.h>
#include <fcntl.h>
#include <mach-o/loader.h>
#include <pthread.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <syslog.h>
#include <unistd.h>

extern uint32_t _dyld_image_count(void);
extern const struct mach_header *_dyld_get_image_header(uint32_t i);
extern const char *_dyld_get_image_name(uint32_t i);
extern void _dyld_register_func_for_add_image(void (*f)(const struct mach_header *, intptr_t));
extern const char *getprogname(void);
extern int vm_protect(unsigned target_task, uint32_t address, uint32_t size, int set_maximum, int new_protection);
extern unsigned mach_task_self_;

#define OFF_PATH      "/private/var/tmp/a5s_no_caflush"
#define NOGRACE_PATH  "/private/var/tmp/a5s_no_vsyncgrace"
#define SWAPLOG_FLAG  "/private/var/tmp/a5s_swaplog"
#define QC_NAME       "/System/Library/Frameworks/QuartzCore.framework/QuartzCore"
#define GFX_NAME      "/System/Library/Frameworks/OpenGLE1.framework/libGFXShar10.dylib"
#define VSYNC_GRACE_TICKS 30

static void caf_log(const char *msg) {
    static int n;
    if (n >= 24) return;
    n++;
    char buf[220];
    int k = snprintf(buf, sizeof buf, "pid=%d %s\n", (int)getpid(), msg);
    int fd = open("/private/var/tmp/a5s_caflush.log", O_WRONLY | O_CREAT | O_APPEND, 0666);
    if (fd >= 0 && k > 0) {
        (void)write(fd, buf, (size_t)k);
        close(fd);
    }
}

typedef uint32_t (*gld1_fn)(void *);
typedef uint32_t (*gld2_fn)(void *, uint32_t);
typedef uint32_t (*gldseti_fn)(void *, uint32_t, const int32_t *);
typedef int (*begin_fn)(void *, int *);
typedef int (*end_fn)(void *);
typedef int (*vsen_fn)(void *, void *, void *);
typedef int (*vsdis_fn)(void *);
typedef void (*vscb_fn)(uint32_t, uint32_t, uint32_t, uint32_t, uint32_t, uint32_t, uint32_t, uint32_t);

static void *(*g_real_dlsym)(void *, const char *);
static gld2_fn g_update_next;
static gld1_fn g_flush_next;
static gld1_fn g_destroy_next;
static gldseti_fn g_seti_next;
static begin_fn g_begin;
static end_fn g_end;
static uint32_t g_last_swap[54];
static int g_swap_logged;
static volatile int g_token_seen;
static volatile int g_begin_flush_logged;
static int g_flush_on;

static int w_end(void *fb) {
    if (fb && g_swap_logged < 60 && access(SWAPLOG_FLAG, F_OK) == 0) {
        const uint32_t *s = (const uint32_t *)((const uint8_t *)fb + 0x10);
        if (g_swap_logged == 0 || memcmp(s + 5, g_last_swap + 5, 49 * 4) != 0) {
            memcpy(g_last_swap, s, sizeof g_last_swap);
            g_swap_logged++;
            char buf[700];
            int k = snprintf(buf, sizeof buf, "swap#%d id=%u surf=%#x,%#x,%#x,%#x",
                g_swap_logged, s[0], s[1], s[2], s[3], s[4]);
            for (int i = 5; i < 54 && k < (int)sizeof buf - 24; i++) {
                if (s[i]) k += snprintf(buf + k, sizeof buf - (size_t)k, " [%#x]=%#x", i * 4, s[i]);
            }
            if (k < (int)sizeof buf - 2) buf[k++] = '\n';
            int fd = open("/private/var/tmp/a5s_swap.log", O_WRONLY | O_CREAT | O_APPEND, 0666);
            if (fd >= 0 && k > 0) {
                (void)write(fd, buf, (size_t)k);
                close(fd);
            }
        }
    }
    return g_end(fb);
}

#define NTHR 8
static struct { void *volatile thr; void *volatile ctx; } g_thr[NTHR];

static uint32_t w_update(void *ctx, uint32_t flags) {
    void *me = pthread_self();
    for (int i = 0; i < NTHR; i++) {
        void *t = g_thr[i].thr;
        if (t == me || (!t && __sync_bool_compare_and_swap(&g_thr[i].thr, NULL, me))) {
            g_thr[i].ctx = ctx;
            break;
        }
    }
    return g_update_next(ctx, flags);
}

static uint32_t w_flush(void *ctx) {
    return g_flush_next(ctx);
}

static uint32_t w_destroy(void *ctx) {
    for (int i = 0; i < NTHR; i++)
        __sync_bool_compare_and_swap(&g_thr[i].ctx, ctx, NULL);
    return g_destroy_next(ctx);
}

static uint32_t w_seti(void *ctx, uint32_t pname, const int32_t *params) {
    uint32_t r = g_seti_next(ctx, pname, params);
    if (pname == 0x2c1 && ctx && g_flush_next) {
        if (!g_token_seen) {
            g_token_seen = 1;
            caf_log("0x2c1 swap-token flush active");
        }
        g_flush_next(ctx);
    }
    return r;
}

static int w_begin(void *fb, int *id) {
    if (g_flush_on && !g_token_seen && g_flush_next) {
        void *me = pthread_self();
        for (int i = 0; i < NTHR; i++) {
            if (g_thr[i].thr == me) {
                void *ctx = g_thr[i].ctx;
                if (ctx) {
                    if (!g_begin_flush_logged) {
                        g_begin_flush_logged = 1;
                        caf_log("SwapBegin fallback flush active");
                    }
                    g_flush_next(ctx);
                }
                break;
            }
        }
    }
    return g_begin(fb, id);
}

static void *w_dlsym(void *h, const char *name) {
    void *r = g_real_dlsym(h, name);
    if (!r || !name || name[0] != 'g') return r;
    if (!strcmp(name, "gldUpdateDrawFramebuffer")) {
        if (!g_update_next || g_update_next == (gld2_fn)r) { g_update_next = (gld2_fn)r; return (void *)w_update; }
    } else if (!strcmp(name, "gldFlushContext")) {
        if (!g_flush_next || g_flush_next == (gld1_fn)r) { g_flush_next = (gld1_fn)r; return (void *)w_flush; }
    } else if (!strcmp(name, "gldDestroyContext")) {
        if (!g_destroy_next || g_destroy_next == (gld1_fn)r) { g_destroy_next = (gld1_fn)r; return (void *)w_destroy; }
    } else if (!strcmp(name, "gldSetInteger")) {
        if (!g_seti_next || g_seti_next == (gldseti_fn)r) { g_seti_next = (gldseti_fn)r; return (void *)w_seti; }
    }
    return r;
}

static pthread_mutex_t g_vmtx = PTHREAD_MUTEX_INITIALIZER;
static int g_grace_on, g_pend, g_real_on;
static void *g_prim_fb;
static uint32_t g_en_refcon;
static vsen_fn g_vsen;
static vsdis_fn g_vsdis;
static vscb_fn g_vscb;

static void w_vscb(uint32_t a0, uint32_t c_lo, uint32_t c_hi, uint32_t t_lo, uint32_t t_hi,
                   uint32_t d_lo, uint32_t d_hi, uint32_t refcon) {
    if (g_grace_on) {
        pthread_mutex_lock(&g_vmtx);
        if (g_pend && refcon == g_en_refcon) {
            if (--g_pend == 0) {
                g_vsdis(g_prim_fb);
                g_real_on = 0;
            }
            pthread_mutex_unlock(&g_vmtx);
            return;
        }
        pthread_mutex_unlock(&g_vmtx);
    }
    g_vscb(a0, c_lo, c_hi, t_lo, t_hi, d_lo, d_hi, refcon);
}

static int w_vsen(void *fb, void *cb, void *refcon) {
    pthread_mutex_lock(&g_vmtx);
    if (!g_prim_fb && fb) g_prim_fb = fb;
    if (fb != g_prim_fb) {
        int r = g_vsen(fb, cb, refcon);
        pthread_mutex_unlock(&g_vmtx);
        return r;
    }
    if (cb && (!g_vscb || g_vscb == (vscb_fn)cb)) {
        g_vscb = (vscb_fn)cb;
        cb = (void *)w_vscb;
    }
    if (g_pend && cb == (void *)w_vscb && (uint32_t)(uintptr_t)refcon == g_en_refcon) {
        g_pend = 0;
        pthread_mutex_unlock(&g_vmtx);
        return 0;
    }
    if (g_pend) {
        g_vsdis(g_prim_fb);
        g_pend = 0;
        g_real_on = 0;
    }
    int r = g_vsen(fb, cb, refcon);
    if (!r) {
        g_real_on = 1;
        g_en_refcon = (uint32_t)(uintptr_t)refcon;
    }
    pthread_mutex_unlock(&g_vmtx);
    return r;
}

static int w_vsdis(void *fb) {
    pthread_mutex_lock(&g_vmtx);
    if (fb != g_prim_fb) {
        int r = g_vsdis(fb);
        pthread_mutex_unlock(&g_vmtx);
        return r;
    }
    if (g_grace_on && g_real_on) {
        if (!g_pend) g_pend = VSYNC_GRACE_TICKS;
        pthread_mutex_unlock(&g_vmtx);
        return 0;
    }
    int r = g_vsdis(fb);
    if (!r) g_real_on = 0;
    pthread_mutex_unlock(&g_vmtx);
    return r;
}

static volatile uint32_t *find_import_slot(const struct mach_header *mh, intptr_t slide, const char *sym) {
    if (!mh || mh->magic != MH_MAGIC) return NULL;
    const uint8_t *c = (const uint8_t *)(mh + 1);
    const uint32_t *symtab = NULL, *dysym = NULL;
    uint32_t le_vm = 0, le_fo = 0;
    int have_le = 0;
    for (uint32_t i = 0; i < mh->ncmds; i++, c += ((const uint32_t *)c)[1]) {
        const uint32_t *w = (const uint32_t *)c;
        if (w[0] == LC_SYMTAB) symtab = w;
        else if (w[0] == LC_DYSYMTAB) dysym = w;
        else if (w[0] == LC_SEGMENT && !memcmp(c + 8, "__LINKEDIT", 11)) {
            le_vm = w[6];
            le_fo = w[8];
            have_le = 1;
        }
    }
    if (!symtab || !dysym || !have_le) return NULL;
    uintptr_t le = (uintptr_t)le_vm + (uintptr_t)slide - le_fo;
    const uint32_t *ind = (const uint32_t *)(le + dysym[14]);
    uint32_t nind = dysym[15], nsyms = symtab[3];
    const uint8_t *nl = (const uint8_t *)(le + symtab[2]);
    const char *str = (const char *)(le + symtab[4]);
    c = (const uint8_t *)(mh + 1);
    for (uint32_t i = 0; i < mh->ncmds; i++, c += ((const uint32_t *)c)[1]) {
        const uint32_t *w = (const uint32_t *)c;
        if (w[0] != LC_SEGMENT) continue;
        const uint32_t *sec = w + 14;
        for (uint32_t k = 0; k < w[12]; k++, sec += 17) {
            uint32_t type = sec[14] & 0xff;
            if (type != 6 && type != 7) continue;
            for (uint32_t j = 0; j < sec[9] / 4; j++) {
                uint32_t si = sec[15] + j;
                if (si >= nind) break;
                uint32_t idx = ind[si];
                if ((idx & 0xc0000000u) || idx >= nsyms) continue;
                if (!strcmp(str + *(const uint32_t *)(nl + 12 * idx), sym))
                    return (volatile uint32_t *)(sec[8] + (uintptr_t)slide + 4 * j);
            }
        }
    }
    return NULL;
}

static uint32_t text_size(const struct mach_header *mh) {
    const uint8_t *c = (const uint8_t *)(mh + 1);
    for (uint32_t i = 0; i < mh->ncmds; i++, c += ((const uint32_t *)c)[1]) {
        const uint32_t *w = (const uint32_t *)c;
        if (w[0] == LC_SEGMENT && !memcmp(c + 8, "__TEXT", 7)) return w[7];
    }
    return 0;
}

static int image_named(const struct mach_header *mh, const char *want) {
    for (uint32_t i = 0, n = _dyld_image_count(); i < n; i++) {
        if (_dyld_get_image_header(i) == mh) {
            const char *nm = _dyld_get_image_name(i);
            return nm && !strcmp(nm, want);
        }
    }
    return 0;
}

static void on_add_image(const struct mach_header *mh, intptr_t slide) {
    static volatile uint32_t done;
    if (done || !image_named(mh, GFX_NAME)) return;
    volatile uint32_t *slot = find_import_slot(mh, slide, "_dlsym");
    if (!slot) {
        caf_log("libGFXShar10: missing _dlsym slot");
        return;
    }
    uint32_t cur = *slot, lo = (uint32_t)(uintptr_t)mh;
    if (cur != (uint32_t)(uintptr_t)g_real_dlsym && !(cur >= lo && cur < lo + text_size(mh))) {
        char msg[80];
        snprintf(msg, sizeof msg, "libGFXShar10: unexpected _dlsym slot %#x", cur);
        caf_log(msg);
        return;
    }
    done = 1;
    *slot = (uint32_t)(uintptr_t)w_dlsym;
    caf_log("libGFXShar10: _dlsym hooked");
}

static void **find_data_ptr(const struct mach_header *mh, intptr_t slide, void *target) {
    if (!mh || mh->magic != MH_MAGIC || !target) return NULL;
    const uint8_t *c = (const uint8_t *)(mh + 1);
    for (uint32_t i = 0; i < mh->ncmds; i++, c += ((const uint32_t *)c)[1]) {
        const struct segment_command *seg = (const struct segment_command *)c;
        if (seg->cmd != LC_SEGMENT || strncmp(seg->segname, "__DATA", 16) != 0) continue;
        uint32_t start = seg->vmaddr + (uint32_t)slide;
        uint32_t count = seg->filesize / 4;
        void **ptrs = (void **)(uintptr_t)start;
        for (uint32_t j = 0; j < count; j++) {
            if (ptrs[j] == target) return &ptrs[j];
        }
    }
    return NULL;
}

__attribute__((constructor))
static void a5s_ca_flush_init(void) {
    const char *me = getprogname();
    if (!me || strcmp(me, "backboardd")) return;
    g_real_dlsym = dlsym(RTLD_DEFAULT, "dlsym");
    void *fn_begin = dlsym(RTLD_DEFAULT, "IOMobileFramebufferSwapBegin");
    void *fn_end = dlsym(RTLD_DEFAULT, "IOMobileFramebufferSwapEnd");
    void *fn_vsen = dlsym(RTLD_DEFAULT, "IOMobileFramebufferEnableVSyncNotifications");
    void *fn_vsdis = dlsym(RTLD_DEFAULT, "IOMobileFramebufferDisableVSyncNotifications");
    if (!g_real_dlsym || !fn_begin) {
        caf_log("missing dlsym or IOMobileFramebufferSwapBegin");
        return;
    }

    const struct mach_header *qc = NULL;
    intptr_t qc_slide = 0;
    for (uint32_t i = 0, n = _dyld_image_count(); i < n; i++) {
        const char *nm = _dyld_get_image_name(i);
        if (nm && !strcmp(nm, QC_NAME)) {
            qc = _dyld_get_image_header(i);
            /* Compute slide via __TEXT vmaddr in load commands (no _dyld_get_image_vmaddr_slide dependency needed). */
            const uint8_t *c = (const uint8_t *)(qc + 1);
            for (uint32_t k = 0; k < qc->ncmds; k++, c += ((const uint32_t *)c)[1]) {
                const struct segment_command *seg = (const struct segment_command *)c;
                if (seg->cmd == LC_SEGMENT && !strncmp(seg->segname, "__TEXT", 16)) {
                    qc_slide = (intptr_t)((uintptr_t)qc - (uintptr_t)seg->vmaddr);
                    break;
                }
            }
            break;
        }
    }
    if (!qc) {
        caf_log("QuartzCore not loaded");
        return;
    }

    void **p_begin = find_data_ptr(qc, qc_slide, fn_begin);
    if (!p_begin) {
        caf_log("QuartzCore SwapBegin pointer not found");
        return;
    }
    if (vm_protect(mach_task_self_, (uint32_t)(uintptr_t)p_begin & ~0xfffu, 0x1000, 0, 3)) {
        caf_log("vm_protect failed on SwapBegin page");
        return;
    }

    g_flush_on = (access(OFF_PATH, F_OK) != 0);
    g_begin = (begin_fn)*p_begin;
    *p_begin = (void *)w_begin;

    if (fn_end && access(SWAPLOG_FLAG, F_OK) == 0) {
        void **p_end = find_data_ptr(qc, qc_slide, fn_end);
        if (p_end && !vm_protect(mach_task_self_, (uint32_t)(uintptr_t)p_end & ~0xfffu, 0x1000, 0, 3)) {
            g_end = (end_fn)*p_end;
            *p_end = (void *)w_end;
        }
    }

    if (fn_vsen && fn_vsdis && access(NOGRACE_PATH, F_OK) != 0) {
        void **p_en = find_data_ptr(qc, qc_slide, fn_vsen);
        void **p_dis = find_data_ptr(qc, qc_slide, fn_vsdis);
        if (p_en && p_dis &&
            !vm_protect(mach_task_self_, (uint32_t)(uintptr_t)p_en & ~0xfffu, 0x1000, 0, 3) &&
            !vm_protect(mach_task_self_, (uint32_t)(uintptr_t)p_dis & ~0xfffu, 0x1000, 0, 3)) {
            g_vsen = (vsen_fn)*p_en;
            g_vsdis = (vsdis_fn)*p_dis;
            *p_en = (void *)w_vsen;
            *p_dis = (void *)w_vsdis;
            g_grace_on = 1;
        }
    }

    _dyld_register_func_for_add_image(on_add_image);
    char msg[128];
    snprintf(msg, sizeof msg, "INSTALLED SwapBegin=%p flush=%d grace=%d", (void *)p_begin, g_flush_on, g_grace_on);
    caf_log(msg);
    syslog(LOG_NOTICE, "a5s_ca_flush: %s", msg);
}
