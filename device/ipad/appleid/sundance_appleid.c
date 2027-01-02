/*
 * Sundance-XL — Native iOS 6.1.3 Apple ID (2FA + App Store) hook for A7 iPads.
 * Derived from Skeuse's libSkeuSE2FA.c and skeuse_appstore.c (Copyright (C) 2026 KiwiOnGit).
 * SPDX-License-Identifier: GPL-2.0-or-later
 *
 * Targets: Preferences, Setup, AppStore, MobileStore, itunesstored, imagent.
 * Off switch: /private/var/tmp/sundance_no_appleid
 *
 * Features:
 *   1. Native 2FA prompt via sundance_gsad (/private/var/mobile/Library/Caches/skeuse_gsad.sock):
 *        - AAAccount (iCloud / Setup.app): signInWithHandler:, authenticateWithHandler:
 *        - AuthenticateAttemptOperation (itunesstored / App Store): _handleResponseFromOperation:error:
 *        - IMDAppleIDRegistrationCenter (imagent / iMessage & FaceTime): transient 60s cred TTL
 *      Strictly shows the 6-digit alert ONLY when sundance_gsad confirms
 *      au == trustedDeviceSecondaryAuth AND /auth/verify/trusteddevice returned HTTP 200.
 *      Restores original password after ephemeral PET retry so PET is never stored in Keychain.
 *   2. Minimal App Store fallback hooks (only if libSkeuSECompat.dylib isn't already loaded):
 *        - Ensures trailing '/' on authenticateAccount (404 without '/', 204 with '/')
 *        - Replaces EV check with normal SecTrustEvaluate check
 *        - Redirects dead ax.init.itunes.apple.com / phobos.apple.com bag hosts to init.itunes.apple.com
 */
#include <Block.h>
#include <CoreFoundation/CoreFoundation.h>
#include <dispatch/dispatch.h>
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <mach-o/dyld.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <sys/un.h>
#include <syslog.h>
#include <time.h>
#include <unistd.h>

#define OFF_PATH         "/private/var/tmp/sundance_no_appleid"
#define GSAD_SOCK_PATH   "/private/var/mobile/Library/Caches/skeuse_gsad.sock"

#define GSA_MAGIC_REQ    0x51415347u
#define GSA_MAGIC_RSP    0x52415347u
#define GSA_PROTO_VER    1u
#define GSA_SID_LEN      16u
#define GSA_MAX_FIELD    512u
#define GSA_IO_TIMEOUT_S 20

enum { GSA_CMD_BEGIN = 1, GSA_CMD_SUBMIT = 2, GSA_CMD_CANCEL = 3 };
enum { GSA_STATUS_PASSTHROUGH = 0, GSA_STATUS_CODE_SENT = 1, GSA_STATUS_OK = 2, GSA_STATUS_BAD_CODE = 3 };
enum { CLIENT_ICLOUD = 1, CLIENT_ITUNES = 2, CLIENT_ESS = 3 };
enum { S2FA_PASSTHROUGH = 0, S2FA_OK = 1, S2FA_CANCELLED = 2 };

typedef void *id;
typedef void *SEL;
typedef void *Class;
typedef void *Method;
typedef void *Ivar;
typedef void (*IMP)(void);
typedef signed char BOOL_;

static struct {
    Class (*getClass)(const char *);
    SEL (*sel)(const char *);
    Method (*inst)(Class, SEL);
    IMP (*getImp)(Method);
    IMP (*setImp)(Method, IMP);
    Class (*allocPair)(Class, const char *, size_t);
    void (*regPair)(Class);
    BOOL_ (*addMethod)(Class, SEL, IMP, const char *);
    Ivar (*getIvar)(Class, const char *);
    ptrdiff_t (*ivarOffset)(Ivar);
    void *msg;
    void *main_q;
    void *(*cfun_create)(CFAllocatorRef, CFTimeInterval, CFOptionFlags, SInt32 *, CFDictionaryRef);
    SInt32 (*cfun_recv)(void *, CFTimeInterval, CFOptionFlags *);
    CFStringRef (*cfun_get_val)(void *, CFStringRef, CFIndex);
    int (*trustEval)(void *, uint32_t *);
} R;

static struct {
    CFStringRef kHeader, kMessage, kDefaultBtn, kAltBtn, kTextFieldTitles, kTextFieldValues;
} CK;

enum {
    S_TITLE, S_MSG, S_MSG_RETRY, S_CANCEL, S_OK, S_PLACEHOLDER,
    S_KB_TYPES, S_AUTOCORR, S_AUTOCAP, S_ALLOW_SETUP,
    S_AUTH, S_SLASHFMT, S_AX, S_PHOBOS, S_INIT, S_BAGXML, S_MZINIT,
    S_COUNT
};
static const char *const kStr[S_COUNT] = {
    "Apple ID Verification Code",
    "Enter the verification code sent to your trusted Apple devices.",
    "Incorrect verification code. Enter the 6-digit code sent to your trusted Apple devices.",
    "Cancel",
    "OK",
    "6-digit code",
    "KeyboardTypes",
    "SBUserNotificationTextAutocorrectionType",
    "SBUserNotificationTextAutocapitalizationType",
    "SBUserNotificationAllowInSetup",
    "authenticateAccount",
    "%@/",
    "://ax.init.itunes.apple.com/",
    "://phobos.apple.com/",
    "://init.itunes.apple.com/",
    "/bag.xml",
    "/WebObjects/MZInit.woa/",
};
static CFStringRef S[S_COUNT];

#define SELN(s) R.sel(s)
#define MSG0(r, o, s) ((r (*)(id, SEL))R.msg)((o), SELN(s))
#define MSG1(r, o, s, t1, a1) ((r (*)(id, SEL, t1))R.msg)((o), SELN(s), (a1))
#define MSG2(r, o, s, t1, a1, t2, a2) ((r (*)(id, SEL, t1, t2))R.msg)((o), SELN(s), (a1), (a2))

static void secure_zero(void *p, size_t n) {
    volatile uint8_t *vp = (volatile uint8_t *)p;
    while (n--) *vp++ = 0;
}

static int nsstr_to_cstr(id obj, char *out, size_t out_sz) {
    if (!obj || !out || out_sz < 2) return 0;
    if (CFGetTypeID((CFTypeRef)obj) != CFStringGetTypeID()) return 0;
    return CFStringGetCString((CFStringRef)obj, out, (CFIndex)out_sz, kCFStringEncodingUTF8) ? 1 : 0;
}

static int is_str(CFTypeRef s) { return s && CFGetTypeID(s) == CFStringGetTypeID(); }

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

static int gsad_rpc(uint32_t cmd, uint32_t client_id,
                    const void *f1, uint32_t l1, const void *f2, uint32_t l2,
                    uint32_t *out_status, void *out_buf, uint32_t out_cap, uint32_t *out_len) {
    if (out_status) *out_status = GSA_STATUS_PASSTHROUGH;
    if (out_len) *out_len = 0;
    if (l1 > GSA_MAX_FIELD || l2 > GSA_MAX_FIELD) return -1;

    int fd = socket(AF_UNIX, SOCK_STREAM, 0);
    if (fd < 0) return -1;
    struct timeval tv = { .tv_sec = GSA_IO_TIMEOUT_S, .tv_usec = 0 };
    setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));
    setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof(tv));
    struct sockaddr_un sa;
    memset(&sa, 0, sizeof(sa));
    sa.sun_family = AF_UNIX;
    strlcpy(sa.sun_path, GSAD_SOCK_PATH, sizeof(sa.sun_path));
    if (connect(fd, (struct sockaddr *)&sa, sizeof(sa)) < 0) { close(fd); return -1; }

    uint32_t req[6] = { GSA_MAGIC_REQ, GSA_PROTO_VER, cmd, client_id, l1, l2 };
    int ok = !write_full(fd, req, sizeof(req))
          && (!l1 || !write_full(fd, f1, l1))
          && (!l2 || !write_full(fd, f2, l2));
    uint32_t rsp[3] = { 0, 0, 0 };
    if (ok && !read_full(fd, rsp, sizeof(rsp)) && rsp[0] == GSA_MAGIC_RSP && rsp[2] <= out_cap) {
        if (!rsp[2] || !read_full(fd, out_buf, rsp[2])) {
            if (out_status) *out_status = rsp[1];
            if (out_len) *out_len = rsp[2];
            close(fd);
            return 0;
        }
    }
    close(fd);
    return -1;
}

static int extract_6_digits(const char *raw, char out_code[7]) {
    int n = 0;
    if (!raw) return 0;
    for (const char *p = raw; *p; p++) {
        if (*p == ' ' || *p == '-' || *p == '\t' || *p == '\n' || *p == '\r') continue;
        if (*p >= '0' && *p <= '9') {
            if (n < 6) out_code[n++] = *p;
            else return 0;
        } else {
            return 0;
        }
    }
    if (n != 6) { secure_zero(out_code, 7); return 0; }
    out_code[6] = '\0';
    return 1;
}

/* ---------- Native iOS 6 6-digit verification prompt ---------- */
static pthread_mutex_t g_prompt_lock = PTHREAD_MUTEX_INITIALIZER;
static Class g_delegate_cls;
static volatile int g_alert_done, g_alert_ok;
static char g_alert_buf[64];
static dispatch_semaphore_t g_alert_sem;

static void alert_clicked(id self, SEL _cmd, id alertView, long buttonIndex) {
    (void)_cmd;
    g_alert_ok = (buttonIndex == 1) ? 1 : 0;
    if (g_alert_ok && alertView) {
        id tf = MSG1(id, alertView, "textFieldAtIndex:", long, 0);
        id txt = tf ? MSG0(id, tf, "text") : NULL;
        nsstr_to_cstr(txt, g_alert_buf, sizeof(g_alert_buf));
    }
    if (self) MSG0(void, self, "release");
    g_alert_done = 1;
    if (g_alert_sem) dispatch_semaphore_signal(g_alert_sem);
}

static void ensure_delegate_class(void) {
    if (g_delegate_cls) return;
    Class base = R.getClass("NSObject");
    if (!base) return;
    Class c = R.allocPair(base, "Sundance2FAAlertDelegate", 0);
    if (!c) { g_delegate_cls = R.getClass("Sundance2FAAlertDelegate"); return; }
    R.addMethod(c, SELN("alertView:clickedButtonAtIndex:"), (IMP)alert_clicked, "v@:@i");
    R.regPair(c);
    g_delegate_cls = c;
}

static int prompt_uikit(int is_retry, char out_code[7]) {
    Class uiAppCls = R.getClass("UIApplication");
    Class alertCls = R.getClass("UIAlertView");
    if (!uiAppCls || !alertCls || !MSG0(id, (id)uiAppCls, "sharedApplication")) return -1;
    ensure_delegate_class();
    if (!g_delegate_cls) return -1;

    g_alert_done = 0;
    g_alert_ok = 0;
    secure_zero(g_alert_buf, sizeof(g_alert_buf));

    Class threadCls = R.getClass("NSThread");
    int on_main = threadCls ? (MSG0(BOOL_, (id)threadCls, "isMainThread") ? 1 : 0) : 0;
    g_alert_sem = !on_main ? dispatch_semaphore_create(0) : NULL;

    __block int restored_interaction = 0;
    void (^show_block)(void) = ^{
        id app = MSG0(id, (id)uiAppCls, "sharedApplication");
        while (app && MSG0(BOOL_, app, "isIgnoringInteractionEvents")) {
            MSG0(void, app, "endIgnoringInteractionEvents");
            restored_interaction++;
        }
        /* Retained until alert_clicked fires; UIAlertView.delegate is assign-only. */
        id del = MSG0(id, MSG0(id, (id)g_delegate_cls, "alloc"), "init");
        id alert = MSG0(id, (id)alertCls, "alloc");
        alert = ((id (*)(id, SEL, id, id, id, id, id, ...))R.msg)(
            alert,
            SELN("initWithTitle:message:delegate:cancelButtonTitle:otherButtonTitles:"),
            (id)S[S_TITLE], (id)S[is_retry ? S_MSG_RETRY : S_MSG],
            del, (id)S[S_CANCEL], (id)S[S_OK], (id)NULL);
        if (alert) {
            MSG1(void, alert, "setAlertViewStyle:", long, 2); /* PlainTextInput */
            id tf = MSG1(id, alert, "textFieldAtIndex:", long, 0);
            if (tf) {
                MSG1(void, tf, "setKeyboardType:", long, 4);           /* NumberPad */
                MSG1(void, tf, "setAutocorrectionType:", long, 1);     /* No */
                MSG1(void, tf, "setAutocapitalizationType:", long, 0); /* None */
                MSG1(void, tf, "setPlaceholder:", id, (id)S[S_PLACEHOLDER]);
            }
            MSG0(void, alert, "show");
            MSG0(void, alert, "release");
        } else if (del) {
            MSG0(void, del, "release");
            g_alert_done = 1;
            if (g_alert_sem) dispatch_semaphore_signal(g_alert_sem);
        }
    };

    if (on_main) {
        show_block();
        while (!g_alert_done) CFRunLoopRunInMode(kCFRunLoopDefaultMode, 0.05, true);
    } else if (R.main_q) {
        dispatch_async((dispatch_queue_t)R.main_q, show_block);
        if (g_alert_sem) dispatch_semaphore_wait(g_alert_sem, DISPATCH_TIME_FOREVER);
        else while (!g_alert_done) usleep(50000);
    } else {
        if (g_alert_sem) { dispatch_release(g_alert_sem); g_alert_sem = NULL; }
        return -1;
    }

    if (restored_interaction > 0 && R.main_q) {
        int n = restored_interaction;
        dispatch_async((dispatch_queue_t)R.main_q, ^{
            id app = MSG0(id, (id)uiAppCls, "sharedApplication");
            for (int i = 0; i < n && app; i++) MSG0(void, app, "beginIgnoringInteractionEvents");
        });
    }

    if (g_alert_sem) { dispatch_release(g_alert_sem); g_alert_sem = NULL; }
    int ok = g_alert_ok && extract_6_digits(g_alert_buf, out_code);
    secure_zero(g_alert_buf, sizeof(g_alert_buf));
    return ok ? 1 : 0;
}

static int prompt_cfusernotification(int is_retry, char out_code[7]) {
    if (!R.cfun_create || !R.cfun_recv || !R.cfun_get_val ||
        !CK.kHeader || !CK.kMessage || !CK.kTextFieldValues) return -1;
    int32_t kb = 4, ac = 1, cp = 0;
    CFNumberRef n_kb = CFNumberCreate(NULL, kCFNumberSInt32Type, &kb);
    CFNumberRef n_ac = CFNumberCreate(NULL, kCFNumberSInt32Type, &ac);
    CFNumberRef n_cp = CFNumberCreate(NULL, kCFNumberSInt32Type, &cp);
    const void *tf_vals[1] = { S[S_PLACEHOLDER] };
    const void *kb_vals[1] = { n_kb };
    CFArrayRef tf_arr = CFArrayCreate(NULL, tf_vals, 1, &kCFTypeArrayCallBacks);
    CFArrayRef kb_arr = CFArrayCreate(NULL, kb_vals, 1, &kCFTypeArrayCallBacks);
    const void *keys[9] = {
        CK.kHeader, CK.kMessage, CK.kDefaultBtn, CK.kAltBtn, CK.kTextFieldTitles,
        S[S_KB_TYPES], S[S_AUTOCORR], S[S_AUTOCAP], S[S_ALLOW_SETUP],
    };
    const void *vals[9] = {
        S[S_TITLE], S[is_retry ? S_MSG_RETRY : S_MSG], S[S_OK], S[S_CANCEL], tf_arr,
        kb_arr, n_ac, n_cp, kCFBooleanTrue,
    };
    CFDictionaryRef dict = CFDictionaryCreate(NULL, keys, vals, 9,
                                              &kCFTypeDictionaryKeyCallBacks, &kCFTypeDictionaryValueCallBacks);
    if (n_kb) CFRelease(n_kb);
    if (n_ac) CFRelease(n_ac);
    if (n_cp) CFRelease(n_cp);
    if (tf_arr) CFRelease(tf_arr);
    if (kb_arr) CFRelease(kb_arr);
    if (!dict) return -1;

    SInt32 err = 0;
    void *notif = R.cfun_create(NULL, 120.0, 0, &err, dict);
    CFRelease(dict);
    if (!notif || err != 0) return -1;

    CFOptionFlags flags = 0;
    int rc = 0;
    if (R.cfun_recv(notif, 120.0, &flags) == 0 && (flags & 0x3u) == 0) {
        CFStringRef val = R.cfun_get_val(notif, CK.kTextFieldValues, 0);
        char raw[64] = {0};
        if (is_str(val) && CFStringGetCString(val, raw, sizeof(raw), kCFStringEncodingUTF8))
            rc = extract_6_digits(raw, out_code);
        else
            fprintf(stderr, "SundanceAppleID: cfun val non-string/nil tid=%lu\n",
                    val ? (unsigned long)CFGetTypeID(val) : 0ul);
        secure_zero(raw, sizeof(raw));
    }
    CFRelease((CFTypeRef)notif);
    return rc;
}

static int prompt_2fa_code(int is_retry, char out_code[7]) {
    pthread_mutex_lock(&g_prompt_lock);
    /* Prefer SpringBoard's CFUserNotification: Preferences calls beginIgnoringInteractionEvents
     * while signing in, which freezes an in-process UIAlertView's keyboard and buttons. */
    int r = prompt_cfusernotification(is_retry, out_code);
    if (r < 0) r = prompt_uikit(is_retry, out_code);
    pthread_mutex_unlock(&g_prompt_lock);
    return r == 1 ? 1 : 0;
}

static int handle_2fa(const char *user, const char *pass, uint32_t client_id, char *out_pet, size_t out_cap) {
    if (!user || !*user || !pass || !*pass || !out_pet || out_cap < 32) return S2FA_PASSTHROUGH;

    uint32_t status = GSA_STATUS_PASSTHROUGH, rsp_len = 0;
    uint8_t rsp_buf[GSA_MAX_FIELD] = {0};
    if (gsad_rpc(GSA_CMD_BEGIN, client_id, user, (uint32_t)strlen(user), pass, (uint32_t)strlen(pass),
                 &status, rsp_buf, sizeof(rsp_buf) - 1, &rsp_len) != 0)
        return S2FA_PASSTHROUGH;
    if (status == GSA_STATUS_OK && rsp_len > 0 && rsp_len < out_cap) {
        memcpy(out_pet, rsp_buf, rsp_len);
        out_pet[rsp_len] = '\0';
        secure_zero(rsp_buf, sizeof(rsp_buf));
        return S2FA_OK;
    }
    if (status != GSA_STATUS_CODE_SENT || rsp_len != GSA_SID_LEN) {
        secure_zero(rsp_buf, sizeof(rsp_buf));
        return S2FA_PASSTHROUGH;
    }
    uint8_t sid[GSA_SID_LEN];
    memcpy(sid, rsp_buf, GSA_SID_LEN);
    secure_zero(rsp_buf, sizeof(rsp_buf));

    int res = S2FA_PASSTHROUGH;
    for (int attempt = 0; attempt < 2; attempt++) {
        char code[7] = {0};
        if (!prompt_2fa_code(attempt > 0, code)) {
            uint32_t dummy = 0;
            gsad_rpc(GSA_CMD_CANCEL, client_id, sid, GSA_SID_LEN, NULL, 0, &dummy, NULL, 0, NULL);
            res = S2FA_CANCELLED;
            break;
        }
        uint32_t sub = GSA_STATUS_PASSTHROUGH, pet_len = 0;
        memset(out_pet, 0, out_cap);
        int rc = gsad_rpc(GSA_CMD_SUBMIT, client_id, sid, GSA_SID_LEN, code, 6u,
                          &sub, out_pet, (uint32_t)(out_cap - 1), &pet_len);
        secure_zero(code, sizeof(code));
        if (rc == 0 && sub == GSA_STATUS_OK && pet_len > 0) {
            out_pet[pet_len] = '\0';
            res = S2FA_OK;
            break;
        }
        secure_zero(out_pet, out_cap);
        if (rc == 0 && sub == GSA_STATUS_BAD_CODE && attempt == 0) continue;
        break;
    }
    secure_zero(sid, sizeof(sid));
    return res;
}

/* ---------- Hook 1: AAAccount (iCloud / Setup.app) ---------- */
typedef void (^aa_handler_t)(BOOL_ success, id error);
static void (*o_aa_signin)(id, SEL, aa_handler_t);
static void (*o_aa_auth)(id, SEL, aa_handler_t);
static pthread_mutex_t g_aa_lock = PTHREAD_MUTEX_INITIALIZER;
static id g_aa_retrying;

static void aa_common(id self, SEL _cmd, aa_handler_t handler, void (*orig)(id, SEL, aa_handler_t)) {
    pthread_mutex_lock(&g_aa_lock);
    int is_retry = (self && self == g_aa_retrying);
    pthread_mutex_unlock(&g_aa_lock);
    if (is_retry || !handler) { orig(self, _cmd, handler); return; }

    aa_handler_t orig_h = (aa_handler_t)_Block_copy(handler);
    id acct = MSG0(id, self, "retain");
    aa_handler_t wrapped = ^(BOOL_ success, id error) {
        long code = (!success && error) ? MSG0(long, error, "code") : 0;
        if (!success && code == 401) {
            id err_saved = error ? MSG0(id, error, "retain") : NULL;
            dispatch_async(dispatch_get_global_queue(0, 0), ^{
                char user[256] = {0}, pass[256] = {0}, pet[GSA_MAX_FIELD] = {0};
                int ok_u = nsstr_to_cstr(MSG0(id, acct, "username"), user, sizeof(user));
                int ok_p = nsstr_to_cstr(MSG0(id, acct, "password"), pass, sizeof(pass));
                int r = (ok_u && ok_p) ? handle_2fa(user, pass, CLIENT_ICLOUD, pet, sizeof(pet)) : S2FA_PASSTHROUGH;
                secure_zero(user, sizeof(user));
                if (r == S2FA_OK) {
                    CFStringRef old_pw = CFStringCreateWithCString(NULL, pass, kCFStringEncodingUTF8);
                    CFStringRef pet_pw = CFStringCreateWithCString(NULL, pet, kCFStringEncodingUTF8);
                    secure_zero(pass, sizeof(pass));
                    secure_zero(pet, sizeof(pet));
                    void (^do_retry)(void) = ^{
                        pthread_mutex_lock(&g_aa_lock);
                        g_aa_retrying = acct;
                        pthread_mutex_unlock(&g_aa_lock);
                        if (pet_pw) { MSG1(void, acct, "setPassword:", id, (id)pet_pw); CFRelease(pet_pw); }
                        orig(acct, _cmd, ^(BOOL_ ok2, id err2) {
                            if (old_pw) { MSG1(void, acct, "setPassword:", id, (id)old_pw); CFRelease(old_pw); }
                            pthread_mutex_lock(&g_aa_lock);
                            if (g_aa_retrying == acct) g_aa_retrying = NULL;
                            pthread_mutex_unlock(&g_aa_lock);
                            long c2 = (!ok2 && err2) ? MSG0(long, err2, "code") : 0;
                            syslog(LOG_NOTICE, "SundanceAppleID: aa retry ok=%d code=%ld", (int)ok2, c2);
                            orig_h(ok2, err2);
                            _Block_release(orig_h);
                            if (err_saved) MSG0(void, err_saved, "release");
                            MSG0(void, acct, "release");
                        });
                    };
                    if (R.main_q) dispatch_async((dispatch_queue_t)R.main_q, do_retry);
                    else do_retry();
                    return;
                }
                secure_zero(pass, sizeof(pass));
                secure_zero(pet, sizeof(pet));
                syslog(LOG_NOTICE, "SundanceAppleID: aa 2fa result=%d (passthrough)", r);
                void (^finish)(void) = ^{
                    orig_h(success, err_saved);
                    _Block_release(orig_h);
                    if (err_saved) MSG0(void, err_saved, "release");
                    MSG0(void, acct, "release");
                };
                if (R.main_q) dispatch_async((dispatch_queue_t)R.main_q, finish);
                else finish();
            });
            return;
        }
        orig_h(success, error);
        _Block_release(orig_h);
        MSG0(void, acct, "release");
    };
    aa_handler_t wcopy = (aa_handler_t)_Block_copy(wrapped);
    orig(self, _cmd, wcopy);
    _Block_release(wcopy);
}

static void w_aa_signin(id self, SEL _cmd, aa_handler_t h) { aa_common(self, _cmd, h, o_aa_signin); }
static void w_aa_auth(id self, SEL _cmd, aa_handler_t h) { aa_common(self, _cmd, h, o_aa_auth); }

/* ---------- Hook 2: AuthenticateAttemptOperation (itunesstored / App Store) ---------- */
static CFStringRef strip_fast_slash(CFStringRef s) {
    if (!is_str(s)) return NULL;
    CFStringRef needle = CFSTR("auth.itunes.apple.com/auth/v1/native/fast/");
    CFRange r = CFStringFind(s, needle, kCFCompareCaseInsensitive);
    if (r.location == kCFNotFound) return NULL;
    CFMutableStringRef m = CFStringCreateMutableCopy(NULL, 0, s);
    if (!m) return NULL;
    CFStringDelete(m, CFRangeMake(r.location + CFStringGetLength(needle) - 1, 1));
    return m;
}

static id (*o_urlop_newreq)(id, SEL, id);
static id w_urlop_newreq(id self, SEL _cmd, id url) {
    CFStringRef s = url ? (CFStringRef)MSG0(id, url, "absoluteString") : NULL;
    CFStringRef fixed = strip_fast_slash(s);
    if (fixed) {
        CFURLRef nu = CFURLCreateWithString(NULL, fixed, NULL);
        CFRelease(fixed);
        if (nu) {
            id req = o_urlop_newreq(self, _cmd, (id)nu);
            CFRelease(nu);
            return req;
        }
    }
    return o_urlop_newreq(self, _cmd, url);
}

static BOOL_ (*o_itunes_handle)(id, SEL, id, id *);
static pthread_mutex_t g_itunes_lock = PTHREAD_MUTEX_INITIALIZER;
static id g_itunes_retrying;

static BOOL_ w_itunes_handle(id self, SEL _cmd, id op, id *outError) {
    BOOL_ ok = o_itunes_handle(self, _cmd, op, outError);
    pthread_mutex_lock(&g_itunes_lock);
    int is_retry = (self && self == g_itunes_retrying);
    pthread_mutex_unlock(&g_itunes_lock);
    if (is_retry) return ok;

    id resp = MSG0(id, self, "authenticationResponse");
    if (!resp || MSG0(long, resp, "responseType") != 2) return ok;

    id ctx = MSG0(id, self, "authenticationContext");
    id sir = MSG0(id, self, "signInResponse");
    char user[256] = {0}, pass[256] = {0}, pet[GSA_MAX_FIELD] = {0};
    /* iOS 6.1.3 SignInResponse uses userName/password; fall back to SSAuthenticationContext. */
    id u_obj = (sir && MSG1(BOOL_, sir, "respondsToSelector:", SEL, SELN("userName")))
             ? MSG0(id, sir, "userName") : NULL;
    if (!u_obj && sir && MSG1(BOOL_, sir, "respondsToSelector:", SEL, SELN("accountName")))
        u_obj = MSG0(id, sir, "accountName");
    if (!u_obj && ctx && MSG1(BOOL_, ctx, "respondsToSelector:", SEL, SELN("accountName")))
        u_obj = MSG0(id, ctx, "accountName");
    id p_obj = (sir && MSG1(BOOL_, sir, "respondsToSelector:", SEL, SELN("password")))
             ? MSG0(id, sir, "password") : NULL;
    if (!p_obj && ctx && MSG1(BOOL_, ctx, "respondsToSelector:", SEL, SELN("initialPassword")))
        p_obj = MSG0(id, ctx, "initialPassword");

    if (!nsstr_to_cstr(u_obj, user, sizeof(user)) || !nsstr_to_cstr(p_obj, pass, sizeof(pass))) {
        secure_zero(user, sizeof(user));
        secure_zero(pass, sizeof(pass));
        return ok;
    }
    int r = handle_2fa(user, pass, CLIENT_ITUNES, pet, sizeof(pet));
    secure_zero(user, sizeof(user));
    secure_zero(pass, sizeof(pass));
    if (r != S2FA_OK) {
        syslog(LOG_NOTICE, "SundanceAppleID: itunes 2fa result=%d (passthrough)", r);
        secure_zero(pet, sizeof(pet));
        return ok;
    }

    id mctx = ctx ? MSG0(id, ctx, "mutableCopy") : NULL;
    CFStringRef pet_pw = CFStringCreateWithCString(NULL, pet, kCFStringEncodingUTF8);
    secure_zero(pet, sizeof(pet));
    if (mctx && pet_pw && MSG1(BOOL_, mctx, "respondsToSelector:", SEL, SELN("setInitialPassword:"))) {
        MSG1(void, mctx, "setInitialPassword:", id, (id)pet_pw);
        if (MSG1(BOOL_, mctx, "respondsToSelector:", SEL, SELN("setPromptStyle:")))
            MSG1(void, mctx, "setPromptStyle:", long, 0);
        Class cls = R.getClass("AuthenticateAttemptOperation");
        Ivar iv = cls ? R.getIvar(cls, "_authenticationContext") : NULL;
        if (iv) {
            id *slot = (id *)((char *)self + R.ivarOffset(iv));
            id old_ctx = *slot;
            id old_sir_pw = NULL;
            int swapped_sir = 0;
            if (sir && MSG1(BOOL_, sir, "respondsToSelector:", SEL, SELN("setPassword:")) &&
                MSG1(BOOL_, sir, "respondsToSelector:", SEL, SELN("password"))) {
                old_sir_pw = MSG0(id, sir, "password");
                if (old_sir_pw) MSG0(id, old_sir_pw, "retain");
                MSG1(void, sir, "setPassword:", id, (id)pet_pw);
                swapped_sir = 1;
            }
            *slot = mctx;
            pthread_mutex_lock(&g_itunes_lock);
            g_itunes_retrying = self;
            pthread_mutex_unlock(&g_itunes_lock);
            id retryErr = NULL;
            BOOL_ retryOk = MSG1(BOOL_, self, "_sendAuthenticateRequest:", id *, &retryErr);
            pthread_mutex_lock(&g_itunes_lock);
            if (g_itunes_retrying == self) g_itunes_retrying = NULL;
            pthread_mutex_unlock(&g_itunes_lock);
            *slot = old_ctx;
            if (swapped_sir) {
                MSG1(void, sir, "setPassword:", id, old_sir_pw);
                if (old_sir_pw) MSG0(void, old_sir_pw, "release");
            }
            MSG0(void, mctx, "release");
            CFRelease(pet_pw);
            syslog(LOG_NOTICE, "SundanceAppleID: itunes retry ok=%d", (int)retryOk);
            if (outError) *outError = retryErr;
            return retryOk;
        }
    }
    if (mctx) MSG0(void, mctx, "release");
    if (pet_pw) CFRelease(pet_pw);
    return ok;
}

/* ---------- Hook 3: IMDAppleIDRegistrationCenter (imagent, 60s transient TTL) ---------- */
static void (*o_imd_send)(id, SEL, id, id);
static void (*o_imd_proc)(id, SEL, id, id, long, id);
#define IMD_SLOTS 4
struct imd_cred { id reg_ptr; time_t ts; int in_retry; char user[256]; char pass[256]; };
static pthread_mutex_t g_imd_lock = PTHREAD_MUTEX_INITIALIZER;
static struct imd_cred g_imd[IMD_SLOTS];

static void imd_gc_locked(time_t now) {
    for (int i = 0; i < IMD_SLOTS; i++)
        if (g_imd[i].reg_ptr && (now - g_imd[i].ts) > 60)
            secure_zero(&g_imd[i], sizeof(g_imd[i]));
}

static void imd_put(id reg, const char *user, const char *pass, int in_retry) {
    time_t now = time(NULL);
    pthread_mutex_lock(&g_imd_lock);
    imd_gc_locked(now);
    int slot = 0;
    for (int i = 0; i < IMD_SLOTS; i++) {
        if (g_imd[i].reg_ptr == reg) { slot = i; break; }
        if (!g_imd[i].reg_ptr) { slot = i; break; }
    }
    secure_zero(&g_imd[slot], sizeof(g_imd[slot]));
    g_imd[slot].reg_ptr = reg;
    g_imd[slot].ts = now;
    g_imd[slot].in_retry = in_retry;
    strlcpy(g_imd[slot].user, user, sizeof(g_imd[slot].user));
    strlcpy(g_imd[slot].pass, pass, sizeof(g_imd[slot].pass));
    pthread_mutex_unlock(&g_imd_lock);
}

static int imd_take(id reg, char *user, size_t usz, char *pass, size_t psz, int *out_retry) {
    int found = 0;
    pthread_mutex_lock(&g_imd_lock);
    imd_gc_locked(time(NULL));
    for (int i = 0; i < IMD_SLOTS; i++) {
        if (g_imd[i].reg_ptr == reg) {
            if (user) strlcpy(user, g_imd[i].user, usz);
            if (pass) strlcpy(pass, g_imd[i].pass, psz);
            if (out_retry) *out_retry = g_imd[i].in_retry;
            secure_zero(&g_imd[i], sizeof(g_imd[i]));
            found = 1;
            break;
        }
    }
    pthread_mutex_unlock(&g_imd_lock);
    return found;
}

static void w_imd_send(id self, SEL _cmd, id reg, id password) {
    if (reg && password) {
        char u[256] = {0}, p[256] = {0};
        if (nsstr_to_cstr(MSG0(id, reg, "login"), u, sizeof(u)) && nsstr_to_cstr(password, p, sizeof(p)))
            imd_put(reg, u, p, 0);
        secure_zero(u, sizeof(u));
        secure_zero(p, sizeof(p));
    }
    o_imd_send(self, _cmd, reg, password);
}

static void w_imd_proc(id self, SEL _cmd, id msg, id err, long resultCode, id dict) {
    id reg = msg ? MSG0(id, msg, "userInfo") : NULL;
    char user[256] = {0}, pass[256] = {0};
    int in_retry = 0;
    int have = reg && imd_take(reg, user, sizeof(user), pass, sizeof(pass), &in_retry);
    if (!have || in_retry || (resultCode != 5000 && resultCode != 6002 && resultCode != 5076)) {
        secure_zero(user, sizeof(user));
        secure_zero(pass, sizeof(pass));
        o_imd_proc(self, _cmd, msg, err, resultCode, dict);
        return;
    }
    char pet[GSA_MAX_FIELD] = {0};
    int r = handle_2fa(user, pass, CLIENT_ESS, pet, sizeof(pet));
    secure_zero(user, sizeof(user));
    secure_zero(pass, sizeof(pass));
    if (r == S2FA_OK) {
        CFStringRef pet_pw = CFStringCreateWithCString(NULL, pet, kCFStringEncodingUTF8);
        secure_zero(pet, sizeof(pet));
        if (pet_pw) {
            imd_put(reg, "", "", 1);
            o_imd_send(self, SELN("__reallySendAuthentication:password:"), reg, (id)pet_pw);
            CFRelease(pet_pw);
            return;
        }
    }
    secure_zero(pet, sizeof(pet));
    o_imd_proc(self, _cmd, msg, err, resultCode, dict);
}

/* ---------- Fallback App Store fixes (when libSkeuSECompat isn't loaded) ---------- */
static CFStringRef fix_auth_slash(CFStringRef key, CFStringRef v) {
    if (!is_str(key) || !is_str(v) || !CFEqual(key, S[S_AUTH])) return NULL;
    CFStringRef stripped = strip_fast_slash(v);
    if (stripped) return stripped;
    if (CFStringFind(v, CFSTR("/auth/v1/native/fast"), kCFCompareCaseInsensitive).location != kCFNotFound)
        return NULL;
    CFIndex n = CFStringGetLength(v);
    if (n && CFStringGetCharacterAtIndex(v, n - 1) != '/')
        return CFStringCreateWithFormat(NULL, NULL, S[S_SLASHFMT], v);
    return NULL;
}
static id (*o_bag_val)(id, SEL, CFStringRef);
static id w_bag_val(id self, SEL _cmd, CFStringRef key) {
    id v = o_bag_val(self, _cmd, key);
    CFStringRef f = fix_auth_slash(key, (CFStringRef)v);
    return f ? MSG0(id, (id)f, "autorelease") : v;
}
static id (*o_bag_url)(id, SEL, CFStringRef);
static id w_bag_url(id self, SEL _cmd, CFStringRef key) {
    id u = o_bag_url(self, _cmd, key);
    CFStringRef s = u ? (CFStringRef)MSG0(id, u, "absoluteString") : NULL;
    CFStringRef f = fix_auth_slash(key, s);
    if (!f) return u;
    CFURLRef nu = CFURLCreateWithString(NULL, f, NULL);
    CFRelease(f);
    return nu ? MSG0(id, (id)nu, "autorelease") : u;
}
static int g_want_aa, g_want_itunes, g_want_imd, g_want_store_fallback;
static int g_done_aa, g_done_itunes, g_done_imd, g_done_store;

static BOOL_ w_ev(id self, SEL _cmd, void *trust) {
    (void)self; (void)_cmd;
    uint32_t res = 0;
    return (trust && R.trustEval && R.trustEval(trust, &res) == 0 && (res == 1 || res == 4)) ? 1 : 0;
}

/* ---------- Install hooks ---------- */

static int hook_method(const char *cls, const char *sel, IMP w, void *orig) {
    Class c = R.getClass(cls);
    Method m = c ? R.inst(c, SELN(sel)) : NULL;
    if (!m) return 0;
    if (orig) *(IMP *)orig = R.getImp(m);
    R.setImp(m, w);
    return 1;
}

static void try_install(void) {
    if (g_want_aa && !g_done_aa && R.getClass("AAAccount")) {
        int n = hook_method("AAAccount", "signInWithHandler:", (IMP)w_aa_signin, &o_aa_signin)
              + hook_method("AAAccount", "authenticateWithHandler:", (IMP)w_aa_auth, &o_aa_auth);
        g_done_aa = 1;
        syslog(LOG_NOTICE, "SundanceAppleID: %d/2 AAAccount hooks installed", n);
    }
    if (g_want_itunes && !g_done_itunes && R.getClass("AuthenticateAttemptOperation")) {
        int n = hook_method("AuthenticateAttemptOperation", "_handleResponseFromOperation:error:",
                            (IMP)w_itunes_handle, &o_itunes_handle);
        if (R.getClass("ISURLOperation"))
            n += hook_method("ISURLOperation", "newRequestWithURL:", (IMP)w_urlop_newreq, &o_urlop_newreq);
        if (R.getClass("ISURLBag") && !g_want_store_fallback) {
            n += hook_method("ISURLBag", "valueForKey:", (IMP)w_bag_val, &o_bag_val);
            n += hook_method("ISURLBag", "urlForKey:", (IMP)w_bag_url, &o_bag_url);
        }
        g_done_itunes = 1;
        syslog(LOG_NOTICE, "SundanceAppleID: %d/4 itunesstored hooks installed", n);
    }
    if (g_want_imd && !g_done_imd && R.getClass("IMDAppleIDRegistrationCenter")) {
        int n = hook_method("IMDAppleIDRegistrationCenter", "__reallySendAuthentication:password:",
                            (IMP)w_imd_send, &o_imd_send)
              + hook_method("IMDAppleIDRegistrationCenter",
                            "_processAuthenticationMessage:deliveredWithError:resultCode:resultDictionary:",
                            (IMP)w_imd_proc, &o_imd_proc);
        g_done_imd = 1;
        syslog(LOG_NOTICE, "SundanceAppleID: %d/2 IMDAppleIDRegistrationCenter hooks installed", n);
    }
    if (g_want_store_fallback && !g_done_store && R.getClass("ISURLBag") && R.trustEval) {
        int n = hook_method("ISURLBag", "valueForKey:", (IMP)w_bag_val, &o_bag_val)
              + hook_method("ISURLBag", "urlForKey:", (IMP)w_bag_url, &o_bag_url)
              + hook_method("ISURLOperation", "_isTrustExtendedValidation:", (IMP)w_ev, NULL);
        g_done_store = 1;
        syslog(LOG_NOTICE, "SundanceAppleID: %d/3 AppStore fallback hooks installed", n);
    }
}

static void on_add_image(const struct mach_header *mh, intptr_t slide) {
    (void)mh; (void)slide;
    if ((g_want_aa && !g_done_aa) || (g_want_itunes && !g_done_itunes) ||
        (g_want_imd && !g_done_imd) || (g_want_store_fallback && !g_done_store))
        try_install();
}

__attribute__((constructor))
static void sundance_appleid_init(void) {
    if (access(OFF_PATH, F_OK) == 0) return;
    const char *me = getprogname();
    if (!me) return;

    g_want_aa = (!strcmp(me, "Preferences") || !strcmp(me, "Setup"));
    g_want_itunes = !strcmp(me, "itunesstored");
    g_want_imd = !strcmp(me, "imagent");
    int is_store_ui = (!strcmp(me, "AppStore") || !strcmp(me, "MobileStore"));
    if (!g_want_aa && !g_want_itunes && !g_want_imd && !is_store_ui) return;

    /* Only install fallback store hooks if libSkeuSECompat (skeuse_appstore) isn't already loaded. */
    g_want_store_fallback = (g_want_itunes || is_store_ui) && (dlsym(RTLD_DEFAULT, "_os_log_default") == NULL);

    static const struct { void **p; const char *n; } sym[] = {
        { (void **)&R.getClass,   "objc_getClass" },
        { (void **)&R.sel,        "sel_registerName" },
        { (void **)&R.inst,       "class_getInstanceMethod" },
        { (void **)&R.getImp,     "method_getImplementation" },
        { (void **)&R.setImp,     "method_setImplementation" },
        { (void **)&R.allocPair,  "objc_allocateClassPair" },
        { (void **)&R.regPair,    "objc_registerClassPair" },
        { (void **)&R.addMethod,  "class_addMethod" },
        { (void **)&R.getIvar,    "class_getInstanceVariable" },
        { (void **)&R.ivarOffset, "ivar_getOffset" },
        { (void **)&R.msg,        "objc_msgSend" },
    };
    for (unsigned i = 0; i < sizeof(sym) / sizeof(sym[0]); i++)
        if (!(*sym[i].p = dlsym(RTLD_DEFAULT, sym[i].n))) return;

    R.main_q = dlsym(RTLD_DEFAULT, "_dispatch_main_q");
    *(void **)&R.cfun_create  = dlsym(RTLD_DEFAULT, "CFUserNotificationCreate");
    *(void **)&R.cfun_recv    = dlsym(RTLD_DEFAULT, "CFUserNotificationReceiveResponse");
    *(void **)&R.cfun_get_val = dlsym(RTLD_DEFAULT, "CFUserNotificationGetResponseValue");
    *(void **)&R.trustEval    = dlsym(RTLD_DEFAULT, "SecTrustEvaluate");
    CFStringRef *kh = dlsym(RTLD_DEFAULT, "kCFUserNotificationAlertHeaderKey");
    CFStringRef *km = dlsym(RTLD_DEFAULT, "kCFUserNotificationAlertMessageKey");
    CFStringRef *kd = dlsym(RTLD_DEFAULT, "kCFUserNotificationDefaultButtonTitleKey");
    CFStringRef *ka = dlsym(RTLD_DEFAULT, "kCFUserNotificationAlternateButtonTitleKey");
    CFStringRef *kt = dlsym(RTLD_DEFAULT, "kCFUserNotificationTextFieldTitlesKey");
    CFStringRef *kv = dlsym(RTLD_DEFAULT, "kCFUserNotificationTextFieldValuesKey");
    if (kh && km && kd && ka && kt && kv) {
        CK.kHeader = *kh; CK.kMessage = *km; CK.kDefaultBtn = *kd;
        CK.kAltBtn = *ka; CK.kTextFieldTitles = *kt; CK.kTextFieldValues = *kv;
    }

    for (int i = 0; i < S_COUNT; i++)
        if (!(S[i] = CFStringCreateWithCString(NULL, kStr[i], kCFStringEncodingUTF8))) return;

    try_install();
    _dyld_register_func_for_add_image(on_add_image);
}
