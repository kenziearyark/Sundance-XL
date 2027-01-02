/*
 * Sundance-XL — arm64 GrandSlam (GSA) SRP-6a + 2FA helper daemon for A7 iPads.
 * Derived from Skeuse's skeuse_gsad.c (Copyright (C) 2026 KiwiOnGit).
 * SPDX-License-Identifier: GPL-2.0-or-later
 *
 * Key improvements over upstream draft:
 *   - Fetches Anisette directly over /private/var/mobile/Library/Caches/skeuse_akd10.sock.
 *   - Uses dynamic hw.machine (e.g. iPad4,5) in X-MMe-Client-Info instead of iPhone8,4.
 *   - Installs cryptographic Apple Root CA pinning on BOTH AIASSession and NSURLSessionDelegate
 *     for /auth/verify/trusteddevice and /auth/verify/trusteddevice/securitycode.
 *   - Strict umask(0177) 0600 socket + getpeereid() uid 0/501 enforcement.
 *   - Zeroes all password, code, SID, token, and session buffers immediately after use.
 *   - Never logs credentials, tokens, UDID, serial, or Anisette values.
 */
#include "apple_tls_pin.h"
#include <dispatch/dispatch.h>
#include <errno.h>
#include <pthread.h>
#include <signal.h>
#include <stdlib.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/sysctl.h>
#include <sys/time.h>
#include <sys/un.h>
#include <time.h>

#define SOCK_PATH        "/private/var/mobile/Library/Caches/skeuse_gsad.sock"
#define AKD_SOCK_PATH    "/private/var/mobile/Library/Caches/skeuse_akd10.sock"
#define AIAS_LIB         "/System/Library/PrivateFrameworks/AppleIDAuthSupport.framework/AppleIDAuthSupport"
#define FOUNDATION_LIB   "/System/Library/Frameworks/Foundation.framework/Foundation"
#define MG_LIB           "/usr/lib/libMobileGestalt.dylib"

#define GSA_SERVICE_URL  "https://gsa.apple.com/grandslam/GsService2"
#define GSA_PET_APP_ID   "com.apple.gs.idms.pet"

#define GSA_MAGIC_REQ    0x51415347u  /* 'GSAQ' */
#define GSA_MAGIC_RSP    0x52415347u  /* 'GSAR' */
#define GSA_PROTO_VER    1u

enum {
    GSA_CMD_BEGIN  = 1,
    GSA_CMD_SUBMIT = 2,
    GSA_CMD_CANCEL = 3,
};

enum {
    GSA_STATUS_PASSTHROUGH = 0,
    GSA_STATUS_CODE_SENT   = 1,
    GSA_STATUS_OK          = 2,
    GSA_STATUS_BAD_CODE    = 3,
};

#define GSA_SID_LEN       16u
#define GSA_MAX_FIELD     512u
#define GSA_MAX_SESSIONS  8
#define GSA_SESSION_TTL_S 120

static void secure_zero(void *p, size_t n) {
    volatile uint8_t *vp = (volatile uint8_t *)p;
    while (n--) *vp++ = 0;
}

typedef void *AIASRef;
typedef void *AIASTokenRef;
typedef void *id;
typedef void *SEL;
typedef void *Class;
typedef void *Method;
typedef void (*IMP)(void);
typedef signed char BOOL_;

static struct {
    AIASRef (*Create)(Boolean server, CFDictionaryRef options, CFErrorRef *err);
    Boolean (*Authenticate)(AIASRef ctx, CFURLRef url, CFErrorRef *err);
    CFDictionaryRef (*GetStatus)(AIASRef ctx);
    CFDictionaryRef (*CopyProvidedData)(AIASRef ctx, Boolean serverData);
    AIASTokenRef (*CopyToken)(AIASRef ctx);
    CFDictionaryRef (*CopyAppTokensOptions)(AIASTokenRef token, CFURLRef url, CFArrayRef apps,
                                            CFDictionaryRef options, CFErrorRef *err);
    CFStringRef kUsername;
    CFStringRef kPassword;
    CFStringRef kClientProvidedData;
    CFStringRef kClientInfo;
    CFStringRef kAlternateDSID;
    CFStringRef kGsIdmsToken;
    CFStringRef kToken;
} AIAS;

static struct {
    Class (*getClass)(const char *);
    SEL (*sel)(const char *);
    Method (*getInst)(Class, SEL);
    IMP (*setImp)(Method, IMP);
    Class (*allocPair)(Class, const char *, size_t);
    void (*regPair)(Class);
    BOOL_ (*addMethod)(Class, SEL, IMP, const char *);
    void *msg;
    void *(*poolPush)(void);
    void (*poolPop)(void *);
    CFTypeRef (*MGCopyAnswer)(CFStringRef);
} O;

#define SELN(s) O.sel(s)
#define MSG0(r, o, s) ((r (*)(id, SEL))O.msg)((o), SELN(s))
#define MSG1(r, o, s, t1, a1) ((r (*)(id, SEL, t1))O.msg)((o), SELN(s), (a1))
#define MSG2(r, o, s, t1, a1, t2, a2) ((r (*)(id, SEL, t1, t2))O.msg)((o), SELN(s), (a1), (a2))
#define MSG3(r, o, s, t1, a1, t2, a2, t3, a3) ((r (*)(id, SEL, t1, t2, t3))O.msg)((o), SELN(s), (a1), (a2), (a3))

static id nsstr(const char *s) {
    Class cls = O.getClass("NSString");
    return (cls && s) ? MSG1(id, (id)cls, "stringWithUTF8String:", const char *, s) : NULL;
}

static size_t base64_encode(const uint8_t *in, size_t len, char *out, size_t out_cap) {
    static const char tbl[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    size_t need = 4 * ((len + 2) / 3) + 1;
    if (out_cap < need) return 0;
    size_t i = 0, j = 0;
    while (i < len) {
        uint32_t a = in[i++];
        uint32_t b = (i < len) ? in[i++] : 0;
        uint32_t c = (i < len) ? in[i++] : 0;
        uint32_t t = (a << 16) | (b << 8) | c;
        out[j++] = tbl[(t >> 18) & 0x3f];
        out[j++] = tbl[(t >> 12) & 0x3f];
        out[j++] = (i > len + 1) ? '=' : tbl[(t >> 6) & 0x3f];
        out[j++] = (i > len) ? '=' : tbl[t & 0x3f];
    }
    if (len % 3 == 1) { out[j - 2] = '='; out[j - 1] = '='; }
    else if (len % 3 == 2) { out[j - 1] = '='; }
    out[j] = '\0';
    return j;
}

/* ---------- Ephemeral RAM-only session table ---------- */
struct gsa_session {
    int in_use;
    uint8_t sid[GSA_SID_LEN];
    time_t created_at;
    char username[256];
    char password[256];
    char adsid[128];
    char gs_idms_token[512];
    AIASTokenRef aias_token;
};

static pthread_mutex_t g_sess_lock = PTHREAD_MUTEX_INITIALIZER;
static struct gsa_session g_sessions[GSA_MAX_SESSIONS];

static void session_clear(struct gsa_session *s) {
    if (s->aias_token) { CFRelease((CFTypeRef)s->aias_token); s->aias_token = NULL; }
    secure_zero(s, sizeof(*s));
}

static void sessions_gc_locked(time_t now) {
    for (int i = 0; i < GSA_MAX_SESSIONS; i++)
        if (g_sessions[i].in_use && (now - g_sessions[i].created_at) > GSA_SESSION_TTL_S)
            session_clear(&g_sessions[i]);
}

static struct gsa_session *session_alloc_locked(const uint8_t sid[GSA_SID_LEN]) {
    time_t now = time(NULL);
    sessions_gc_locked(now);
    int slot = -1, oldest_idx = 0;
    time_t oldest = now + 1;
    for (int i = 0; i < GSA_MAX_SESSIONS; i++) {
        if (!g_sessions[i].in_use) { slot = i; break; }
        if (g_sessions[i].created_at < oldest) { oldest = g_sessions[i].created_at; oldest_idx = i; }
    }
    if (slot < 0) { slot = oldest_idx; session_clear(&g_sessions[slot]); }
    g_sessions[slot].in_use = 1;
    memcpy(g_sessions[slot].sid, sid, GSA_SID_LEN);
    g_sessions[slot].created_at = now;
    return &g_sessions[slot];
}

static struct gsa_session *session_find_locked(const uint8_t sid[GSA_SID_LEN]) {
    sessions_gc_locked(time(NULL));
    for (int i = 0; i < GSA_MAX_SESSIONS; i++)
        if (g_sessions[i].in_use && memcmp(g_sessions[i].sid, sid, GSA_SID_LEN) == 0)
            return &g_sessions[i];
    return NULL;
}

/* ---------- TLS challenge hooks (AIASSession + our NSURLSession delegate) ---------- */
static void h_task_challenge(id self, SEL cmd, id sess, id task, id ch, id handler) {
    (void)self; (void)cmd; (void)sess; (void)task;
    apple_tls_handle_challenge(ch, handler);
}

static id g_tls_session = NULL;
static pthread_mutex_t g_tls_mu = PTHREAD_MUTEX_INITIALIZER;

static id get_pinned_urlsession(void) {
    pthread_mutex_lock(&g_tls_mu);
    if (!g_tls_session) {
        Class base = O.getClass("NSObject");
        Class delCls = O.getClass("SundanceGSASessionDelegate");
        if (!delCls && base) {
            delCls = O.allocPair(base, "SundanceGSASessionDelegate", 0);
            if (delCls) {
                O.addMethod(delCls, SELN("URLSession:task:didReceiveChallenge:completionHandler:"),
                            (IMP)h_task_challenge, "v@:@@@@");
                O.regPair(delCls);
            }
        }
        Class cfgCls = O.getClass("NSURLSessionConfiguration");
        Class sessCls = O.getClass("NSURLSession");
        if (delCls && cfgCls && sessCls) {
            id cfg = MSG0(id, (id)cfgCls, "ephemeralSessionConfiguration");
            id del = MSG0(id, MSG0(id, (id)delCls, "alloc"), "init");
            if (cfg && del) {
                g_tls_session = MSG3(id, (id)sessCls, "sessionWithConfiguration:delegate:delegateQueue:",
                                     id, cfg, id, del, id, NULL);
                if (g_tls_session) MSG0(id, g_tls_session, "retain");
                MSG0(void, del, "release");
            }
        }
    }
    id res = g_tls_session;
    pthread_mutex_unlock(&g_tls_mu);
    return res;
}

/* ---------- Anisette fetch via skeuse_akd10.sock ---------- */
struct anisette_headers {
    char md[256];
    char md_m[256];
    char md_rinfo[32];
    char device_id[128];
    char serial[64];
    char client_time[32];
    char client_info[160];
};

static int fetch_anisette_headers(struct anisette_headers *out) {
    memset(out, 0, sizeof(*out));
    time_t now = time(NULL);
    struct tm gmt;
    gmtime_r(&now, &gmt);
    strftime(out->client_time, sizeof(out->client_time), "%Y-%m-%dT%H:%M:%SZ", &gmt);

    char machine[64] = "iPad4,1";
    size_t msz = sizeof(machine);
    (void)sysctlbyname("hw.machine", machine, &msz, NULL, 0);
    snprintf(out->client_info, sizeof(out->client_info),
             "<%s> <iPhone OS;10.2.1;14D27> <com.apple.AuthKit/1 (com.apple.akd/1.0)>", machine);

    if (O.MGCopyAnswer) {
        CFStringRef udid = (CFStringRef)O.MGCopyAnswer(CFSTR("UniqueDeviceID"));
        if (udid) {
            CFStringGetCString(udid, out->device_id, sizeof(out->device_id), kCFStringEncodingUTF8);
            CFRelease(udid);
        }
        CFStringRef ser = (CFStringRef)O.MGCopyAnswer(CFSTR("SerialNumber"));
        if (ser) {
            CFStringGetCString(ser, out->serial, sizeof(out->serial), kCFStringEncodingUTF8);
            CFRelease(ser);
        }
    }

    int s = socket(AF_UNIX, SOCK_STREAM, 0);
    if (s < 0) return -1;
    struct timeval tv = { .tv_sec = 15, .tv_usec = 0 };
    setsockopt(s, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));
    setsockopt(s, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof(tv));
    struct sockaddr_un sa;
    memset(&sa, 0, sizeof(sa));
    sa.sun_family = AF_UNIX;
    strlcpy(sa.sun_path, AKD_SOCK_PATH, sizeof(sa.sun_path));
    if (connect(s, (struct sockaddr *)&sa, sizeof(sa)) != 0) {
        close(s);
        return -1;
    }
    (void)write(s, "FETCH\n", 6);
    char buf[1024];
    ssize_t n = read(s, buf, sizeof(buf) - 1);
    close(s);
    if (n <= 0) { secure_zero(buf, sizeof(buf)); return -1; }
    buf[n] = '\0';
    if (strncmp(buf, "OK\n", 3) != 0) {
        fprintf(stderr, "sundance_gsad: anisette fetch failed\n");
        secure_zero(buf, sizeof(buf));
        return -1;
    }
    char *l1 = buf + 3;
    char *l2 = strchr(l1, '\n');
    char *l3 = l2 ? strchr(l2 + 1, '\n') : NULL;
    if (!l2 || !l3) { secure_zero(buf, sizeof(buf)); return -1; }
    *l2++ = '\0';
    *l3++ = '\0';
    char *l4 = strchr(l3, '\n');
    if (l4) *l4 = '\0';
    strlcpy(out->md, l1, sizeof(out->md));
    strlcpy(out->md_m, l2, sizeof(out->md_m));
    strlcpy(out->md_rinfo, l3, sizeof(out->md_rinfo));
    secure_zero(buf, sizeof(buf));
    return (out->md[0] && out->md_m[0]) ? 0 : -1;
}

static void dict_set_cstr(CFMutableDictionaryRef d, CFStringRef key, const char *val) {
    if (!d || !key || !val || !*val) return;
    CFStringRef s = CFStringCreateWithCString(kCFAllocatorDefault, val, kCFStringEncodingUTF8);
    if (s) { CFDictionarySetValue(d, key, s); CFRelease(s); }
}

static CFMutableDictionaryRef build_cpd(const struct anisette_headers *ani) {
    CFMutableDictionaryRef cpd = CFDictionaryCreateMutable(
        kCFAllocatorDefault, 0, &kCFTypeDictionaryKeyCallBacks, &kCFTypeDictionaryValueCallBacks);
    if (!cpd) return NULL;
    dict_set_cstr(cpd, CFSTR("X-Apple-I-MD"),          ani->md);
    dict_set_cstr(cpd, CFSTR("X-Apple-I-MD-M"),        ani->md_m);
    dict_set_cstr(cpd, CFSTR("X-Apple-I-MD-RINFO"),    ani->md_rinfo);
    dict_set_cstr(cpd, CFSTR("X-Mme-Device-Id"),       ani->device_id);
    dict_set_cstr(cpd, CFSTR("X-Apple-I-SRL-NO"),      ani->serial);
    dict_set_cstr(cpd, CFSTR("X-Apple-I-Client-Time"), ani->client_time);
    dict_set_cstr(cpd, CFSTR("X-Apple-I-TimeZone"),    "UTC");
    dict_set_cstr(cpd, CFSTR("X-Apple-Locale"),        "en_US");
    CFDictionarySetValue(cpd, CFSTR("bootstrap"), kCFBooleanTrue);
    CFDictionarySetValue(cpd, CFSTR("ckgen"),     kCFBooleanTrue);
    CFDictionarySetValue(cpd, CFSTR("capp"),      CFSTR("akd"));
    CFDictionarySetValue(cpd, CFSTR("loc"),       CFSTR("en_US"));
    CFDictionarySetValue(cpd, CFSTR("svct"),      CFSTR("iCloud"));
    return cpd;
}

static int cfdict_get_cstr(CFDictionaryRef d, CFStringRef key, char *out, size_t cap) {
    if (!d || !key || !out || cap == 0) return -1;
    CFTypeRef v = CFDictionaryGetValue(d, key);
    if (!v || CFGetTypeID(v) != CFStringGetTypeID()) return -1;
    return CFStringGetCString((CFStringRef)v, out, (CFIndex)cap, kCFStringEncodingUTF8) ? 0 : -1;
}

static int cfdict_get_i64(CFDictionaryRef d, CFStringRef key, int64_t *out) {
    if (!d || !key || !out) return -1;
    CFTypeRef v = CFDictionaryGetValue(d, key);
    if (!v || CFGetTypeID(v) != CFNumberGetTypeID()) return -1;
    return CFNumberGetValue((CFNumberRef)v, kCFNumberSInt64Type, out) ? 0 : -1;
}

static void req_set_hdr(id req, const char *hdr, const char *val) {
    if (!req || !hdr || !val || !*val) return;
    id kh = nsstr(hdr), kv = nsstr(val);
    if (kh && kv) MSG2(void, req, "setValue:forHTTPHeaderField:", id, kv, id, kh);
}

static int gsa_http_get(const char *url_str,
                        const struct anisette_headers *ani,
                        const char *id_tok_b64,
                        const char *sec_code_or_null) {
    id session = get_pinned_urlsession();
    Class nsurlCls = O.getClass("NSURL");
    Class reqCls   = O.getClass("NSMutableURLRequest");
    Class httpCls  = O.getClass("NSHTTPURLResponse");
    if (!session || !nsurlCls || !reqCls || !httpCls) return -1;

    id url = MSG1(id, (id)nsurlCls, "URLWithString:", id, nsstr(url_str));
    id req = url ? MSG1(id, (id)reqCls, "requestWithURL:", id, url) : NULL;
    if (!req) return -1;

    MSG1(void, req, "setHTTPMethod:", id, nsstr("GET"));
    req_set_hdr(req, "X-Apple-Identity-Token", id_tok_b64);
    req_set_hdr(req, "X-Apple-I-MD",           ani->md);
    req_set_hdr(req, "X-Apple-I-MD-M",         ani->md_m);
    req_set_hdr(req, "X-Apple-I-MD-RINFO",     ani->md_rinfo);
    req_set_hdr(req, "X-Mme-Device-Id",        ani->device_id);
    req_set_hdr(req, "X-MMe-Client-Info",      ani->client_info);
    req_set_hdr(req, "X-Apple-I-SRL-NO",       ani->serial);
    req_set_hdr(req, "X-Apple-I-Client-Time",  ani->client_time);
    req_set_hdr(req, "X-Apple-I-TimeZone",     "UTC");
    req_set_hdr(req, "X-Apple-Locale",         "en_US");
    req_set_hdr(req, "Accept",                 "text/x-xml-plist");
    if (sec_code_or_null && *sec_code_or_null)
        req_set_hdr(req, "security-code", sec_code_or_null);

    __block int status_code = -1;
    __block int bad_code = 0;
    __block int64_t plist_ec = 0;
    __block int have_ec = 0;
    __block size_t body_len = 0;
    dispatch_semaphore_t sem = dispatch_semaphore_create(0);
    if (!sem) return -1;

    void (^handler)(id, id, id) = ^(id data, id resp, id err) {
        if (!err && resp && MSG1(BOOL_, resp, "isKindOfClass:", Class, httpCls)) {
            status_code = (int)MSG0(long, resp, "statusCode");
            if (data) {
                const void *bytes = MSG0(const void *, data, "bytes");
                size_t len = (size_t)MSG0(unsigned long, data, "length");
                body_len = len;
                if (bytes && len > 0 && len < 8192) {
                    CFDataRef cfdata = CFDataCreate(kCFAllocatorDefault, (const UInt8 *)bytes, (CFIndex)len);
                    if (cfdata) {
                        CFPropertyListRef pl = CFPropertyListCreateWithData(
                            kCFAllocatorDefault, cfdata, kCFPropertyListImmutable, NULL, NULL);
                        if (pl && CFGetTypeID(pl) == CFDictionaryGetTypeID()) {
                            CFTypeRef st = CFDictionaryGetValue((CFDictionaryRef)pl, CFSTR("Status"));
                            CFDictionaryRef d = (st && CFGetTypeID(st) == CFDictionaryGetTypeID())
                                ? (CFDictionaryRef)st : (CFDictionaryRef)pl;
                            if (cfdict_get_i64(d, CFSTR("ec"), &plist_ec) == 0) {
                                have_ec = 1;
                                if (plist_ec == -21669) bad_code = 1;
                            }
                        }
                        if (pl) CFRelease(pl);
                        CFRelease(cfdata);
                    }
                    if (!have_ec && status_code >= 400 && status_code < 500) {
                        char tmp[8192];
                        memcpy(tmp, bytes, len);
                        tmp[len] = '\0';
                        if (strstr(tmp, "-21669")) bad_code = 1;
                        secure_zero(tmp, len);
                    }
                }
            }
        }
        dispatch_semaphore_signal(sem);
    };
    id task = MSG2(id, session, "dataTaskWithRequest:completionHandler:", id, req, void (^)(id, id, id), handler);
    if (!task) { dispatch_release(sem); return -1; }
    MSG0(void, task, "resume");

    dispatch_time_t dl = dispatch_time(DISPATCH_TIME_NOW, 15LL * NSEC_PER_SEC);
    if (dispatch_semaphore_wait(sem, dl) != 0) {
        MSG0(void, task, "cancel");
        status_code = -1;
    }
    dispatch_release(sem);
    fprintf(stderr, "sundance_gsad: http_get status=%d body_len=%zu have_ec=%d ec=%lld\n",
            status_code, body_len, have_ec, (long long)plist_ec);
    if (bad_code) return 400;
    if (status_code == 200 && have_ec && plist_ec != 0) return -1;
    return status_code;
}

static int build_identity_token_b64(const char *adsid, const char *gs_tok, char *out_b64, size_t out_cap) {
    char raw[768];
    int n = snprintf(raw, sizeof(raw), "%s:%s", adsid, gs_tok);
    if (n <= 0 || (size_t)n >= sizeof(raw)) { secure_zero(raw, sizeof(raw)); return -1; }
    size_t blen = base64_encode((const uint8_t *)raw, (size_t)n, out_b64, out_cap);
    secure_zero(raw, sizeof(raw));
    return blen > 0 ? 0 : -1;
}

static AIASRef run_srp_auth(const char *user, const char *pass, const struct anisette_headers *ani,
                            int64_t *out_ec, char *out_au, size_t out_au_cap) {
    if (out_ec) *out_ec = -1;
    if (out_au && out_au_cap) out_au[0] = '\0';
    if (!AIAS.Create || !AIAS.Authenticate || !AIAS.GetStatus) return NULL;

    CFMutableDictionaryRef cpd = build_cpd(ani);
    CFMutableDictionaryRef opts = CFDictionaryCreateMutable(
        kCFAllocatorDefault, 0, &kCFTypeDictionaryKeyCallBacks, &kCFTypeDictionaryValueCallBacks);
    CFURLRef url = CFURLCreateWithString(kCFAllocatorDefault, CFSTR(GSA_SERVICE_URL), NULL);
    if (!cpd || !opts || !url) {
        if (cpd) CFRelease(cpd);
        if (opts) CFRelease(opts);
        if (url) CFRelease(url);
        return NULL;
    }
    dict_set_cstr(opts, AIAS.kUsername, user);
    dict_set_cstr(opts, AIAS.kPassword, pass);
    dict_set_cstr(opts, AIAS.kClientInfo, ani->client_info);
    CFDictionarySetValue(opts, AIAS.kClientProvidedData, cpd);
    CFRelease(cpd);

    CFErrorRef err = NULL;
    AIASRef ctx = AIAS.Create(false, opts, &err);
    CFRelease(opts);
    if (!ctx) {
        if (err) CFRelease(err);
        CFRelease(url);
        return NULL;
    }
    Boolean ok = AIAS.Authenticate(ctx, url, &err);
    CFRelease(url);
    if (err) CFRelease(err);

    CFDictionaryRef st = AIAS.GetStatus(ctx);
    if (st && CFGetTypeID(st) == CFDictionaryGetTypeID()) {
        int64_t ec = -1;
        if (cfdict_get_i64(st, CFSTR("ec"), &ec) == 0 && out_ec) *out_ec = ec;
        if (out_au && out_au_cap) cfdict_get_cstr(st, CFSTR("au"), out_au, out_au_cap);
    }
    if (!ok) { CFRelease((CFTypeRef)ctx); return NULL; }
    return ctx;
}

static void log_dict_keys(const char *tag, CFDictionaryRef d);
static void log_aias_err(const char *tag, CFErrorRef err);

static uint32_t fetch_pet_from_ctx(AIASRef ctx, AIASTokenRef saved_tok,
                                   struct anisette_headers *ani,
                                   const char *label, char *out_pet, size_t out_cap) {
    uint32_t ret = GSA_STATUS_PASSTHROUGH;
    AIASTokenRef tok = NULL;
    const char *tok_src = "none";
    if (ctx) {
        if (AIAS.CopyProvidedData) {
            CFDictionaryRef spd = AIAS.CopyProvidedData(ctx, true);
            log_dict_keys(label, spd);
            if (spd && CFGetTypeID(spd) == CFDictionaryGetTypeID()) {
                CFTypeRef tmap = AIAS.kToken ? CFDictionaryGetValue(spd, AIAS.kToken) : NULL;
                if (tmap && CFGetTypeID(tmap) == CFDictionaryGetTypeID()) {
                    log_dict_keys("tmap", (CFDictionaryRef)tmap);
                    CFTypeRef pd = CFDictionaryGetValue((CFDictionaryRef)tmap, CFSTR(GSA_PET_APP_ID));
                    if (pd && CFGetTypeID(pd) == CFDictionaryGetTypeID()) {
                        if (cfdict_get_cstr((CFDictionaryRef)pd, CFSTR("token"), out_pet, out_cap) == 0 && out_pet[0]) {
                            ret = GSA_STATUS_OK;
                            tok_src = "spd";
                        }
                    }
                }
            }
            if (spd) CFRelease(spd);
        }
        if (ret != GSA_STATUS_OK && AIAS.CopyToken) {
            tok = AIAS.CopyToken(ctx);
            tok_src = "fresh";
        }
    }
    if (ret != GSA_STATUS_OK && !tok && saved_tok) {
        tok = (AIASTokenRef)CFRetain((CFTypeRef)saved_tok);
        tok_src = "saved";
    }
    long err_code = 0;
    int has_tokens = 0;
    if (ret != GSA_STATUS_OK && tok && AIAS.CopyAppTokensOptions) {
        CFStringRef pet_app = CFSTR(GSA_PET_APP_ID);
        CFArrayRef apps = CFArrayCreate(kCFAllocatorDefault, (const void **)&pet_app, 1, &kCFTypeArrayCallBacks);
        CFURLRef url = CFURLCreateWithString(kCFAllocatorDefault, CFSTR(GSA_SERVICE_URL), NULL);
        CFMutableDictionaryRef cpd = build_cpd(ani);
        CFMutableDictionaryRef opts = CFDictionaryCreateMutable(
            kCFAllocatorDefault, 0, &kCFTypeDictionaryKeyCallBacks, &kCFTypeDictionaryValueCallBacks);
        if (apps && url && cpd && opts) {
            CFDictionarySetValue(opts, AIAS.kClientProvidedData, cpd);
            dict_set_cstr(opts, AIAS.kClientInfo, ani->client_info);
            CFErrorRef err = NULL;
            CFDictionaryRef tokens = AIAS.CopyAppTokensOptions(tok, url, apps, opts, &err);
            if (err) { err_code = (long)CFErrorGetCode(err); log_aias_err("pet_err", err); CFRelease(err); }
            if (tokens && CFGetTypeID(tokens) == CFDictionaryGetTypeID()) {
                has_tokens = 1;
                log_dict_keys("pet_tokens", tokens);
                CFTypeRef pet_dict = CFDictionaryGetValue(tokens, pet_app);
                if (pet_dict && CFGetTypeID(pet_dict) == CFDictionaryGetTypeID())
                    if (cfdict_get_cstr((CFDictionaryRef)pet_dict, CFSTR("token"), out_pet, out_cap) == 0 && out_pet[0])
                        ret = GSA_STATUS_OK;
            }
            if (tokens) CFRelease(tokens);
        }
        if (apps) CFRelease(apps);
        if (url) CFRelease(url);
        if (cpd) CFRelease(cpd);
        if (opts) CFRelease(opts);
    }
    if (tok) CFRelease((CFTypeRef)tok);
    fprintf(stderr, "sundance_gsad: pet(%s) tok=%s tokens=%d err=%ld status=%u\n",
            label, tok_src, has_tokens, err_code, ret);
    return ret;
}

static uint32_t handle_begin(const char *user, const char *pass,
                             uint8_t out_sid[GSA_SID_LEN],
                             char *out_pet, size_t out_pet_cap) {
    struct anisette_headers ani;
    if (fetch_anisette_headers(&ani) != 0) {
        fprintf(stderr, "sundance_gsad: begin ani_fail\n");
        return GSA_STATUS_PASSTHROUGH;
    }
    if (!AIAS.CopyProvidedData || !AIAS.CopyToken) return GSA_STATUS_PASSTHROUGH;

    int64_t ec = -1;
    char au[64] = {0};
    AIASRef ctx = run_srp_auth(user, pass, &ani, &ec, au, sizeof(au));
    fprintf(stderr, "sundance_gsad: begin_srp ctx=%d ec=%lld au=%s\n", ctx ? 1 : 0, (long long)ec, au);
    if (!ctx) {
        secure_zero(&ani, sizeof(ani));
        return GSA_STATUS_PASSTHROUGH;
    }
    if (ec == 0 && au[0] == '\0') {
        /* Already trusted device (e.g. after a previous GsService2/validate): fetch PET directly. */
        uint32_t st = fetch_pet_from_ctx(ctx, NULL, &ani, "begin_spd", out_pet, out_pet_cap);
        CFRelease((CFTypeRef)ctx);
        secure_zero(&ani, sizeof(ani));
        return st;
    }
    if (ec != 0 || strcmp(au, "trustedDeviceSecondaryAuth") != 0) {
        CFRelease((CFTypeRef)ctx);
        secure_zero(&ani, sizeof(ani));
        return GSA_STATUS_PASSTHROUGH;
    }

    char adsid[128] = {0}, gs_tok[512] = {0}, id_tok_b64[1024] = {0};
    CFDictionaryRef spd = AIAS.CopyProvidedData(ctx, true);
    if (spd && CFGetTypeID(spd) == CFDictionaryGetTypeID()) {
        if (AIAS.kAlternateDSID) cfdict_get_cstr(spd, AIAS.kAlternateDSID, adsid, sizeof(adsid));
        if (!adsid[0]) cfdict_get_cstr(spd, CFSTR("adsid"), adsid, sizeof(adsid));
        if (AIAS.kGsIdmsToken) cfdict_get_cstr(spd, AIAS.kGsIdmsToken, gs_tok, sizeof(gs_tok));
        if (!gs_tok[0]) {
            CFTypeRef tmap = AIAS.kToken ? CFDictionaryGetValue(spd, AIAS.kToken) : NULL;
            if (tmap && CFGetTypeID(tmap) == CFDictionaryGetTypeID()) {
                CFTypeRef idms = CFDictionaryGetValue((CFDictionaryRef)tmap, CFSTR("com.apple.gs.idms.gs"));
                if (idms && CFGetTypeID(idms) == CFDictionaryGetTypeID())
                    cfdict_get_cstr((CFDictionaryRef)idms, CFSTR("token"), gs_tok, sizeof(gs_tok));
            }
        }
    }
    if (spd) CFRelease(spd);

    AIASTokenRef aias_tok = AIAS.CopyToken(ctx);
    CFRelease((CFTypeRef)ctx);

    if (!adsid[0] || !gs_tok[0] || build_identity_token_b64(adsid, gs_tok, id_tok_b64, sizeof(id_tok_b64)) != 0) {
        if (aias_tok) CFRelease((CFTypeRef)aias_tok);
        secure_zero(adsid, sizeof(adsid));
        secure_zero(gs_tok, sizeof(gs_tok));
        secure_zero(id_tok_b64, sizeof(id_tok_b64));
        secure_zero(&ani, sizeof(ani));
        return GSA_STATUS_PASSTHROUGH;
    }

    int http_code = gsa_http_get("https://gsa.apple.com/auth/verify/trusteddevice", &ani, id_tok_b64, NULL);
    secure_zero(id_tok_b64, sizeof(id_tok_b64));
    secure_zero(&ani, sizeof(ani));
    fprintf(stderr, "sundance_gsad: begin ec=%lld au=%s http=%d\n", (long long)ec, au, http_code);

    if (http_code != 200) {
        if (aias_tok) CFRelease((CFTypeRef)aias_tok);
        secure_zero(adsid, sizeof(adsid));
        secure_zero(gs_tok, sizeof(gs_tok));
        return GSA_STATUS_PASSTHROUGH;
    }

    arc4random_buf(out_sid, GSA_SID_LEN);
    pthread_mutex_lock(&g_sess_lock);
    struct gsa_session *s = session_alloc_locked(out_sid);
    strlcpy(s->username, user, sizeof(s->username));
    strlcpy(s->password, pass, sizeof(s->password));
    strlcpy(s->adsid, adsid, sizeof(s->adsid));
    strlcpy(s->gs_idms_token, gs_tok, sizeof(s->gs_idms_token));
    s->aias_token = aias_tok;
    pthread_mutex_unlock(&g_sess_lock);

    secure_zero(adsid, sizeof(adsid));
    secure_zero(gs_tok, sizeof(gs_tok));
    return GSA_STATUS_CODE_SENT;
}

static void log_dict_keys(const char *tag, CFDictionaryRef d) {
    if (!d || CFGetTypeID(d) != CFDictionaryGetTypeID()) {
        fprintf(stderr, "sundance_gsad: %s=<nil>\n", tag);
        return;
    }
    CFIndex n = CFDictionaryGetCount(d);
    if (n <= 0 || n > 64) {
        fprintf(stderr, "sundance_gsad: %s count=%ld\n", tag, (long)n);
        return;
    }
    const void *ks[64];
    CFDictionaryGetKeysAndValues(d, ks, NULL);
    fprintf(stderr, "sundance_gsad: %s keys=[", tag);
    for (CFIndex i = 0; i < n; i++) {
        char kb[96] = "?";
        if (ks[i] && CFGetTypeID(ks[i]) == CFStringGetTypeID())
            CFStringGetCString((CFStringRef)ks[i], kb, sizeof(kb), kCFStringEncodingUTF8);
        fprintf(stderr, "%s%s", i ? "," : "", kb);
    }
    fprintf(stderr, "]\n");
}

static void log_aias_err(const char *tag, CFErrorRef err) {
    if (!err) return;
    char dom[96] = "?";
    CFStringRef d = CFErrorGetDomain(err);
    if (d) CFStringGetCString(d, dom, sizeof(dom), kCFStringEncodingUTF8);
    long code = (long)CFErrorGetCode(err);
    int64_t srv_ec = 0;
    int have_srv_ec = 0;
    CFDictionaryRef ui = CFErrorCopyUserInfo(err);
    if (ui) {
        log_dict_keys("err_ui", ui);
        if (cfdict_get_i64(ui, CFSTR("ec"), &srv_ec) == 0) have_srv_ec = 1;
        else {
            CFTypeRef st = CFDictionaryGetValue(ui, CFSTR("Status"));
            if (st && CFGetTypeID(st) == CFDictionaryGetTypeID() &&
                cfdict_get_i64((CFDictionaryRef)st, CFSTR("ec"), &srv_ec) == 0)
                have_srv_ec = 1;
        }
        CFRelease(ui);
    }
    /* Match only fixed non-secret AppleIDAuthSupport diagnostic strings. */
    const char *reason = "other";
    CFStringRef desc = CFErrorCopyDescription(err);
    if (desc) {
        char db[512] = {0};
        CFStringGetCString(desc, db, sizeof(db), kCFStringEncodingUTF8);
        static const char *const kKnown[] = {
            "NULL token", "non array", "encrypted token key", "EncryptedToken",
            "token data", "response from server", "parse the response", "Response key",
            "Not a dictionary", "encrypted token too short", "wrong version", "tag version",
            "decode decrypted data", "data missing", "decode data", "no data",
            "timed out", "pinning", "channel bindings", "2SV", "not authorized",
            "incorrect", "locked", "disabled", "expired", "security",
        };
        for (size_t i = 0; i < sizeof(kKnown) / sizeof(kKnown[0]); i++) {
            if (strstr(db, kKnown[i])) { reason = kKnown[i]; break; }
        }
        secure_zero(db, sizeof(db));
        CFRelease(desc);
    }
    fprintf(stderr, "sundance_gsad: %s dom=%s code=%ld srv_ec=%lld(%d) reason=\"%s\"\n",
            tag, dom, code, (long long)srv_ec, have_srv_ec, reason);
}

static uint32_t handle_submit(const uint8_t sid[GSA_SID_LEN], const char *code6,
                              char *out_pet, size_t out_cap) {
    struct anisette_headers ani;
    if (fetch_anisette_headers(&ani) != 0) return GSA_STATUS_PASSTHROUGH;

    char user[256] = {0}, pass[256] = {0};
    char adsid[128] = {0}, gs_tok[512] = {0}, id_tok_b64[1024] = {0};
    AIASTokenRef saved_tok = NULL;

    pthread_mutex_lock(&g_sess_lock);
    struct gsa_session *s = session_find_locked(sid);
    if (!s) { pthread_mutex_unlock(&g_sess_lock); secure_zero(&ani, sizeof(ani)); return GSA_STATUS_PASSTHROUGH; }
    strlcpy(user, s->username, sizeof(user));
    strlcpy(pass, s->password, sizeof(pass));
    strlcpy(adsid, s->adsid, sizeof(adsid));
    strlcpy(gs_tok, s->gs_idms_token, sizeof(gs_tok));
    if (s->aias_token) saved_tok = (AIASTokenRef)CFRetain((CFTypeRef)s->aias_token);
    pthread_mutex_unlock(&g_sess_lock);

    int b64_ok = (build_identity_token_b64(adsid, gs_tok, id_tok_b64, sizeof(id_tok_b64)) == 0);
    secure_zero(adsid, sizeof(adsid));
    secure_zero(gs_tok, sizeof(gs_tok));
    if (!b64_ok) {
        if (saved_tok) CFRelease((CFTypeRef)saved_tok);
        secure_zero(user, sizeof(user)); secure_zero(pass, sizeof(pass));
        secure_zero(&ani, sizeof(ani));
        return GSA_STATUS_PASSTHROUGH;
    }

    int http_code = gsa_http_get("https://gsa.apple.com/grandslam/GsService2/validate",
                                 &ani, id_tok_b64, code6);
    secure_zero(id_tok_b64, sizeof(id_tok_b64));
    fprintf(stderr, "sundance_gsad: submit validate http=%d\n", http_code);

    if (http_code == 400) {
        if (saved_tok) CFRelease((CFTypeRef)saved_tok);
        secure_zero(user, sizeof(user)); secure_zero(pass, sizeof(pass));
        secure_zero(&ani, sizeof(ani));
        return GSA_STATUS_BAD_CODE;
    }

    uint32_t ret = GSA_STATUS_PASSTHROUGH;
    if (http_code == 200 && AIAS.CopyAppTokensOptions && AIAS.CopyToken) {
        struct anisette_headers ani2;
        if (fetch_anisette_headers(&ani2) == 0) ani = ani2;
        int64_t ec2 = -1;
        char au2[64] = {0};
        AIASRef ctx2 = run_srp_auth(user, pass, &ani, &ec2, au2, sizeof(au2));
        fprintf(stderr, "sundance_gsad: submit_srp ctx2=%d ec2=%lld au2=%s\n", ctx2 ? 1 : 0, (long long)ec2, au2);
        ret = fetch_pet_from_ctx(ctx2, saved_tok, &ani, "spd2", out_pet, out_cap);
        if (ctx2) CFRelease((CFTypeRef)ctx2);
    }

    if (saved_tok) CFRelease((CFTypeRef)saved_tok);
    secure_zero(user, sizeof(user));
    secure_zero(pass, sizeof(pass));
    secure_zero(&ani, sizeof(ani));

    pthread_mutex_lock(&g_sess_lock);
    struct gsa_session *s2 = session_find_locked(sid);
    if (s2) session_clear(s2);
    pthread_mutex_unlock(&g_sess_lock);
    return ret;
}

static void handle_cancel(const uint8_t sid[GSA_SID_LEN]) {
    pthread_mutex_lock(&g_sess_lock);
    struct gsa_session *s = session_find_locked(sid);
    if (s) session_clear(s);
    pthread_mutex_unlock(&g_sess_lock);
}

static int read_full(int fd, void *buf, size_t n) {
    uint8_t *p = (uint8_t *)buf;
    while (n) {
        ssize_t r = read(fd, p, n);
        if (r <= 0) { if (r < 0 && errno == EINTR) continue; return -1; }
        p += r; n -= (size_t)r;
    }
    return 0;
}

static int write_full(int fd, const void *buf, size_t n) {
    const uint8_t *p = (const uint8_t *)buf;
    while (n) {
        ssize_t r = write(fd, p, n);
        if (r <= 0) { if (r < 0 && errno == EINTR) continue; return -1; }
        p += r; n -= (size_t)r;
    }
    return 0;
}

static int send_rsp(int fd, uint32_t status, const void *payload, uint32_t plen) {
    uint32_t hdr[3] = { GSA_MAGIC_RSP, status, plen };
    if (write_full(fd, hdr, sizeof(hdr))) return -1;
    if (plen && write_full(fd, payload, plen)) return -1;
    return 0;
}

static void *conn_main(void *arg) {
    int fd = (int)(intptr_t)arg;
    void *pool = O.poolPush ? O.poolPush() : NULL;
    uint32_t h[6];
    if (read_full(fd, h, sizeof(h)) != 0 || h[0] != GSA_MAGIC_REQ || h[1] != GSA_PROTO_VER ||
        h[4] > GSA_MAX_FIELD || h[5] > GSA_MAX_FIELD)
        goto out;

    char f1[GSA_MAX_FIELD + 1], f2[GSA_MAX_FIELD + 1];
    memset(f1, 0, sizeof(f1));
    memset(f2, 0, sizeof(f2));
    if ((h[4] && read_full(fd, f1, h[4]) != 0) || (h[5] && read_full(fd, f2, h[5]) != 0)) {
        secure_zero(f1, sizeof(f1));
        secure_zero(f2, sizeof(f2));
        goto out;
    }

    uint32_t cmd = h[2];
    if (cmd == GSA_CMD_BEGIN) {
        uint8_t sid[GSA_SID_LEN];
        char pet[GSA_MAX_FIELD];
        memset(sid, 0, sizeof(sid));
        memset(pet, 0, sizeof(pet));
        uint32_t st = handle_begin(f1, f2, sid, pet, sizeof(pet));
        if (st == GSA_STATUS_CODE_SENT)
            send_rsp(fd, st, sid, GSA_SID_LEN);
        else if (st == GSA_STATUS_OK && pet[0])
            send_rsp(fd, st, pet, (uint32_t)strlen(pet));
        else
            send_rsp(fd, GSA_STATUS_PASSTHROUGH, NULL, 0);
        secure_zero(sid, sizeof(sid));
        secure_zero(pet, sizeof(pet));
    } else if (cmd == GSA_CMD_SUBMIT && h[4] == GSA_SID_LEN && h[5] == 6u) {
        char pet[GSA_MAX_FIELD];
        memset(pet, 0, sizeof(pet));
        uint32_t st = handle_submit((const uint8_t *)f1, f2, pet, sizeof(pet));
        uint32_t plen = (st == GSA_STATUS_OK) ? (uint32_t)strlen(pet) : 0;
        send_rsp(fd, st, plen ? pet : NULL, plen);
        secure_zero(pet, sizeof(pet));
    } else if (cmd == GSA_CMD_CANCEL && h[4] == GSA_SID_LEN) {
        handle_cancel((const uint8_t *)f1);
        send_rsp(fd, GSA_STATUS_PASSTHROUGH, NULL, 0);
    } else {
        send_rsp(fd, GSA_STATUS_PASSTHROUGH, NULL, 0);
    }
    secure_zero(f1, sizeof(f1));
    secure_zero(f2, sizeof(f2));
out:
    if (pool && O.poolPop) O.poolPop(pool);
    close(fd);
    return NULL;
}

static void load_frameworks(void) {
    dlopen(FOUNDATION_LIB, RTLD_LAZY);
    void *aias = dlopen(AIAS_LIB, RTLD_LAZY);
    if (aias) {
        *(void **)&AIAS.Create               = dlsym(aias, "AppleIDAuthSupportCreate");
        *(void **)&AIAS.Authenticate         = dlsym(aias, "AppleIDAuthSupportAuthenticate");
        *(void **)&AIAS.GetStatus            = dlsym(aias, "AppleIDAuthSupportGetStatus");
        *(void **)&AIAS.CopyProvidedData     = dlsym(aias, "AppleIDAuthSupportCopyProvidedData");
        *(void **)&AIAS.CopyToken            = dlsym(aias, "AppleIDAuthSupportCopyToken");
        *(void **)&AIAS.CopyAppTokensOptions = dlsym(aias, "AppleIDAuthSupportCopyAppTokensOptions");
        CFStringRef *p;
        if ((p = dlsym(aias, "kAppleIDAuthSupportUsername")))           AIAS.kUsername = *p;
        if ((p = dlsym(aias, "kAppleIDAuthSupportPassword")))           AIAS.kPassword = *p;
        if ((p = dlsym(aias, "kAppleIDAuthSupportClientProvidedData"))) AIAS.kClientProvidedData = *p;
        if ((p = dlsym(aias, "kAppleIDAuthSupportClientInfo")))         AIAS.kClientInfo = *p;
        if ((p = dlsym(aias, "kAppleIDAuthSupportAlternateDSID")))      AIAS.kAlternateDSID = *p;
        if ((p = dlsym(aias, "kAppleIDAuthSupportGsIdmsToken")))        AIAS.kGsIdmsToken = *p;
        if ((p = dlsym(aias, "kAppleIDAuthSupportToken")))              AIAS.kToken = *p;
    }
    void *mg = dlopen(MG_LIB, RTLD_LAZY);
    if (mg) *(void **)&O.MGCopyAnswer = dlsym(mg, "MGCopyAnswer");

    *(void **)&O.getClass  = dlsym(RTLD_DEFAULT, "objc_getClass");
    *(void **)&O.sel       = dlsym(RTLD_DEFAULT, "sel_registerName");
    *(void **)&O.getInst   = dlsym(RTLD_DEFAULT, "class_getInstanceMethod");
    *(void **)&O.setImp    = dlsym(RTLD_DEFAULT, "method_setImplementation");
    *(void **)&O.allocPair = dlsym(RTLD_DEFAULT, "objc_allocateClassPair");
    *(void **)&O.regPair   = dlsym(RTLD_DEFAULT, "objc_registerClassPair");
    *(void **)&O.addMethod = dlsym(RTLD_DEFAULT, "class_addMethod");
    O.msg                  = dlsym(RTLD_DEFAULT, "objc_msgSend");
    *(void **)&O.poolPush  = dlsym(RTLD_DEFAULT, "objc_autoreleasePoolPush");
    *(void **)&O.poolPop   = dlsym(RTLD_DEFAULT, "objc_autoreleasePoolPop");

    /* Install Apple Root CA pinning on AIASSession for GrandSlam SRP-6a. */
    if (O.getClass && O.sel && O.getInst && O.setImp) {
        Class sc = O.getClass("AIASSession");
        Method m = sc ? O.getInst(sc, SELN("URLSession:task:didReceiveChallenge:completionHandler:")) : NULL;
        if (m) (void)O.setImp(m, (IMP)h_task_challenge);
    }
}

int main(void) {
    signal(SIGPIPE, SIG_IGN);
    setvbuf(stderr, NULL, _IOLBF, 0);
    load_frameworks();

    umask(0177);
    unlink(SOCK_PATH);
    int s = socket(AF_UNIX, SOCK_STREAM, 0);
    struct sockaddr_un sa;
    memset(&sa, 0, sizeof(sa));
    sa.sun_family = AF_UNIX;
    strlcpy(sa.sun_path, SOCK_PATH, sizeof(sa.sun_path));
    if (s < 0 || bind(s, (struct sockaddr *)&sa, sizeof(sa)) < 0 || listen(s, 16) < 0) {
        fprintf(stderr, "sundance_gsad: socket %s: %s\n", SOCK_PATH, strerror(errno));
        return 1;
    }
    fprintf(stderr, "sundance_gsad: ready on %s (uid=%u)\n", SOCK_PATH, (unsigned)getuid());

    for (;;) {
        int c = accept(s, NULL, NULL);
        if (c < 0) { if (errno == EINTR) continue; sleep(1); continue; }
        uid_t pu = (uid_t)-1;
        gid_t pg = (gid_t)-1;
        if (getpeereid(c, &pu, &pg) != 0 || (pu != 0 && pu != 501)) {
            close(c);
            continue;
        }
        pthread_t t;
        if (pthread_create(&t, NULL, conn_main, (void *)(intptr_t)c) != 0) {
            close(c);
            continue;
        }
        pthread_detach(t);
    }
}
