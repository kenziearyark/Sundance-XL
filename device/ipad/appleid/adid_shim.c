/*
 * Sundance-XL — arm64 container + launchd CheckIn shim for iOS 10.2.1 adid.
 * Derived from Skeuse's imsg_adid_shim.c (Copyright (C) 2026 KiwiOnGit).
 * SPDX-License-Identifier: GPL-2.0-or-later
 *
 * Key iPad / iOS 10.2.1 fix:
 *   Apple's adid binary obfuscates GOT bind slots with random SLEB addends via
 *   LC_DYLD_INFO BIND_OPCODE_SET_ADDEND_SLEB (0x60). This shim parses LC_DYLD_INFO
 *   directly and preserves each slot's addend when rebinding, preventing SIGBUS.
 */
#include <errno.h>
#include <mach-o/dyld.h>
#include <mach-o/loader.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#define ADID_CONTAINER_PATH  "/private/var/mobile/Library/Caches/com.apple.adid"
#define CONTAINER_ERROR_NONE 1ULL

extern char *container_system_path_for_identifier(const char *identifier, uint64_t *error_out);
extern uint32_t bootstrap_port;
extern int bootstrap_check_in(uint32_t bp, const char *service_name, uint32_t *sp);

typedef void *launch_data_t;
#define LAUNCH_DATA_DICTIONARY 1
#define LAUNCH_DATA_MACHPORT   10
extern launch_data_t launch_msg(const launch_data_t request);
extern launch_data_t launch_data_dict_lookup(const launch_data_t dict, const char *key);
extern int launch_data_get_type(const launch_data_t d);
extern uint32_t launch_data_get_machport(const launch_data_t d);
extern void launch_data_free(launch_data_t d);

static int ensure_dir(const char *path) {
    struct stat st;
    if (stat(path, &st) == 0) return S_ISDIR(st.st_mode) ? 0 : -1;
    return (mkdir(path, 0755) == 0 || errno == EEXIST) ? 0 : -1;
}

static char *shim_container_system_path_for_identifier(const char *identifier, uint64_t *error_out) {
    char path[256];
    if (identifier && identifier[0] && !strchr(identifier, '/') && !strstr(identifier, ".."))
        snprintf(path, sizeof(path), "/private/var/mobile/Library/Caches/%s", identifier);
    else
        snprintf(path, sizeof(path), "%s", ADID_CONTAINER_PATH);

    if (ensure_dir(path) != 0) {
        if (error_out) *error_out = 0;
        return NULL;
    }
    char sub[300];
    snprintf(sub, sizeof(sub), "%s/Library", path);
    (void)ensure_dir(sub);
    snprintf(sub, sizeof(sub), "%s/Library/Caches", path);
    (void)ensure_dir(sub);

    char *res = strdup(path);
    if (error_out) *error_out = res ? CONTAINER_ERROR_NONE : 0;
    return res;
}

static int g_fake_checkin_dict = 0;
static int g_fake_mach_dict = 0;
static uint32_t g_adid_mach_port = 0;

static launch_data_t shim_launch_msg(const launch_data_t request) {
    launch_data_t real = launch_msg(request);
    if (real && launch_data_get_type(real) == LAUNCH_DATA_DICTIONARY) {
        launch_data_t ms = launch_data_dict_lookup(real, "MachServices");
        launch_data_t mp = ms ? launch_data_dict_lookup(ms, "com.apple.adid") : NULL;
        if (mp && launch_data_get_machport(mp) != 0) return real;
    }
    if (real) launch_data_free(real);
    if (g_adid_mach_port == 0) {
        int kr = bootstrap_check_in(bootstrap_port, "com.apple.adid", &g_adid_mach_port);
        if (kr != 0 || g_adid_mach_port == 0) {
            fprintf(stderr, "[SundanceAdidShim] bootstrap_check_in(com.apple.adid) failed: kr=%d\n", kr);
            return NULL;
        }
    }
    return (launch_data_t)&g_fake_checkin_dict;
}

static launch_data_t shim_launch_data_dict_lookup(const launch_data_t dict, const char *key) {
    if (dict == (launch_data_t)&g_fake_checkin_dict && key && !strcmp(key, "MachServices"))
        return (launch_data_t)&g_fake_mach_dict;
    if (dict == (launch_data_t)&g_fake_mach_dict && key && !strcmp(key, "com.apple.adid"))
        return (launch_data_t)&g_adid_mach_port;
    return launch_data_dict_lookup(dict, key);
}

static int shim_launch_data_get_type(const launch_data_t d) {
    if (d == (launch_data_t)&g_fake_checkin_dict || d == (launch_data_t)&g_fake_mach_dict)
        return LAUNCH_DATA_DICTIONARY;
    if (d == (launch_data_t)&g_adid_mach_port)
        return LAUNCH_DATA_MACHPORT;
    return launch_data_get_type(d);
}

static uint32_t shim_launch_data_get_machport(const launch_data_t d) {
    return (d == (launch_data_t)&g_adid_mach_port) ? g_adid_mach_port : launch_data_get_machport(d);
}

static void shim_launch_data_free(launch_data_t d) {
    if (d == (launch_data_t)&g_fake_checkin_dict || d == (launch_data_t)&g_fake_mach_dict ||
        d == (launch_data_t)&g_adid_mach_port)
        return;
    launch_data_free(d);
}

static uint64_t read_uleb(const uint8_t **pp, const uint8_t *end) {
    uint64_t r = 0;
    int s = 0;
    while (*pp < end) {
        uint8_t c = *(*pp)++;
        r |= (uint64_t)(c & 0x7f) << s;
        if (!(c & 0x80)) break;
        s += 7;
    }
    return r;
}

static int64_t read_sleb(const uint8_t **pp, const uint8_t *end) {
    int64_t r = 0;
    int s = 0;
    uint8_t c = 0;
    while (*pp < end) {
        c = *(*pp)++;
        r |= (int64_t)(c & 0x7f) << s;
        s += 7;
        if (!(c & 0x80)) break;
    }
    if (s < 64 && (c & 0x40)) r |= ~((1LL << s) - 1);
    return r;
}

static void rebind_dyld_info(void) {
    static const struct { const char *name; void *fn; } hooks[] = {
        { "_container_system_path_for_identifier", (void *)shim_container_system_path_for_identifier },
        { "_launch_msg",                           (void *)shim_launch_msg },
        { "_launch_data_dict_lookup",              (void *)shim_launch_data_dict_lookup },
        { "_launch_data_get_type",                 (void *)shim_launch_data_get_type },
        { "_launch_data_get_machport",             (void *)shim_launch_data_get_machport },
        { "_launch_data_free",                     (void *)shim_launch_data_free },
    };
    const struct mach_header_64 *mh = NULL;
    intptr_t slide = 0;
    for (uint32_t i = 0; i < _dyld_image_count(); i++) {
        const struct mach_header_64 *h = (const struct mach_header_64 *)_dyld_get_image_header(i);
        if (h && h->magic == MH_MAGIC_64 && h->filetype == MH_EXECUTE) {
            mh = h;
            slide = _dyld_get_image_vmaddr_slide(i);
            break;
        }
    }
    if (!mh) return;

    const struct segment_command_64 *segs[16], *linkedit = NULL;
    const struct dyld_info_command *di = NULL;
    int nsegs = 0;
    const uint8_t *p = (const uint8_t *)(mh + 1);
    for (uint32_t i = 0; i < mh->ncmds; i++) {
        const struct load_command *lc = (const struct load_command *)p;
        if (lc->cmd == LC_SEGMENT_64 && nsegs < 16) {
            segs[nsegs] = (const struct segment_command_64 *)p;
            if (!strcmp(segs[nsegs]->segname, SEG_LINKEDIT)) linkedit = segs[nsegs];
            nsegs++;
        } else if (lc->cmd == LC_DYLD_INFO || lc->cmd == LC_DYLD_INFO_ONLY) {
            di = (const struct dyld_info_command *)p;
        }
        p += lc->cmdsize;
    }
    if (!linkedit || !di || !di->bind_size) return;

    uintptr_t lb = (uintptr_t)slide + (uintptr_t)linkedit->vmaddr - (uintptr_t)linkedit->fileoff;
    const uint8_t *cur = (const uint8_t *)(lb + di->bind_off);
    const uint8_t *end = cur + di->bind_size;
    int seg_i = 0, hooked = 0;
    uint64_t seg_off = 0;
    int64_t addend = 0;
    const char *sym = "";
    while (cur < end) {
        uint8_t b = *cur++, op = b & 0xf0, imm = b & 0xf;
        if (op == 0x00 || op == 0x10 || op == 0x50) continue;
        else if (op == 0x20 || op == 0x30) (void)read_uleb(&cur, end);
        else if (op == 0x40) { sym = (const char *)cur; while (cur < end && *cur) cur++; if (cur < end) cur++; }
        else if (op == 0x60) addend = read_sleb(&cur, end);
        else if (op == 0x70) { seg_i = imm; seg_off = read_uleb(&cur, end); }
        else if (op == 0x80) seg_off += read_uleb(&cur, end);
        else if (op == 0x90 || op == 0xa0 || op == 0xb0 || op == 0xc0) {
            uint64_t cnt = 1, skip = 0;
            if (op == 0xa0) skip = read_uleb(&cur, end);
            else if (op == 0xb0) skip = (uint64_t)imm * 8;
            else if (op == 0xc0) { cnt = read_uleb(&cur, end); skip = read_uleb(&cur, end); }
            for (uint64_t k = 0; k < cnt; k++) {
                if (seg_i < nsegs && seg_off + 8 <= segs[seg_i]->vmsize) {
                    for (size_t h = 0; h < sizeof(hooks) / sizeof(hooks[0]); h++) {
                        if (!strcmp(sym, hooks[h].name)) {
                            uint64_t *slot = (uint64_t *)((uintptr_t)slide + segs[seg_i]->vmaddr + seg_off);
                            *slot = (uint64_t)(uintptr_t)hooks[h].fn + (uint64_t)addend;
                            hooked++;
                            break;
                        }
                    }
                }
                seg_off += 8 + skip;
            }
        } else break;
    }
    fprintf(stderr, "[SundanceAdidShim] LC_DYLD_INFO rebound %d symbols\n", hooked);
}

__attribute__((constructor))
static void adid_shim_init(void) {
    (void)ensure_dir(ADID_CONTAINER_PATH);
    (void)ensure_dir(ADID_CONTAINER_PATH "/Library");
    (void)ensure_dir(ADID_CONTAINER_PATH "/Library/Caches");
    rebind_dyld_info();
}
