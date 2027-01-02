/*
 * Sundance-XL — arm64 Anisette UNIX socket bridge for iOS 10.2.1 akd.
 * Derived from Skeuse's imsg_akd_shim.c (Copyright (C) 2026 KiwiOnGit).
 * SPDX-License-Identifier: GPL-2.0-or-later
 *
 * Security hardening vs upstream draft:
 *   - Atomic umask(0177) 0600 socket owned by mobile + getpeereid() uid 0/501 check.
 *   - Cryptographic Apple Root CA chain verification via apple_tls_pin.h.
 *   - Never logs OTP/MID/routingInfo values.
 */
#include "apple_tls_pin.h"
#include <errno.h>
#include <pthread.h>
#include <signal.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>

#define AKD_SOCK_PATH "/private/var/mobile/Library/Caches/skeuse_akd10.sock"
#define OFF_SWITCH    "/private/var/tmp/sundance_no_appleid"

static void hook_ak_challenge(void *self, void *cmd, void *session, void *challenge, void *completionHandler) {
    (void)self; (void)cmd; (void)session;
    apple_tls_handle_challenge(challenge, completionHandler);
}

static void hook_ak_task_challenge(void *self, void *cmd, void *session, void *task, void *challenge, void *completionHandler) {
    (void)self; (void)cmd; (void)session; (void)task;
    apple_tls_handle_challenge(challenge, completionHandler);
}

struct akd_blk_desc { unsigned long reserved; unsigned long size; };
struct akd_blk {
    void *isa;
    int flags;
    int reserved;
    void (*invoke)(void *, void *, void *);
    struct akd_blk_desc *desc;
    pthread_mutex_t mu;
    pthread_cond_t cv;
    int done;
    void *data;
    void *err;
};
static struct akd_blk_desc g_akd_desc = { 0, sizeof(struct akd_blk) };

static void akd_blk_invoke(void *bptr, void *data, void *err) {
    struct akd_blk *b = (struct akd_blk *)bptr;
    pthread_mutex_lock(&b->mu);
    b->data = data ? (void *)CFRetain(data) : NULL;
    b->err  = err  ? (void *)CFRetain(err)  : NULL;
    b->done = 1;
    pthread_cond_signal(&b->cv);
    pthread_mutex_unlock(&b->mu);
}

static void handle_akd_client(int fd) {
    char cmd[64];
    ssize_t n = read(fd, cmd, sizeof(cmd) - 1);
    if (n <= 0) return;

    void *(*getCls)(const char *) = (void *(*)(const char *))dlsym(RTLD_DEFAULT, "objc_getClass");
    void *(*selReg)(const char *) = (void *(*)(const char *))dlsym(RTLD_DEFAULT, "sel_registerName");
    void *msg = dlsym(RTLD_DEFAULT, "objc_msgSend");
    void *isa = dlsym(RTLD_DEFAULT, "_NSConcreteGlobalBlock");
    if (!getCls || !selReg || !msg || !isa) {
        (void)write(fd, "ERR missing_objc\n", 17);
        return;
    }

    void *(*m0)(void *, void *) = (void *(*)(void *, void *))msg;
    uint64_t (*m0_u64)(void *, void *) = (uint64_t (*)(void *, void *))msg;
    const char *(*m0_cstr)(void *, void *) = (const char *(*)(void *, void *))msg;
    void (*m_fetch)(void *, void *, signed char, void *) = (void (*)(void *, void *, signed char, void *))msg;

    static pthread_mutex_t g_svc_mu = PTHREAD_MUTEX_INITIALIZER;
    static void *g_svc = NULL;
    pthread_mutex_lock(&g_svc_mu);
    if (!g_svc) {
        void *cls = getCls("AKNativeAnisetteService");
        void *a = cls ? m0(cls, selReg("alloc")) : NULL;
        g_svc = a ? m0(a, selReg("init")) : NULL;
    }
    void *svc = g_svc;
    pthread_mutex_unlock(&g_svc_mu);
    if (!svc) {
        (void)write(fd, "ERR svc_init_failed\n", 20);
        return;
    }

    struct akd_blk blk;
    memset(&blk, 0, sizeof(blk));
    blk.isa = isa;
    blk.flags = (1 << 28);
    blk.invoke = akd_blk_invoke;
    blk.desc = &g_akd_desc;
    pthread_mutex_init(&blk.mu, NULL);
    pthread_cond_init(&blk.cv, NULL);

    m_fetch(svc, selReg("fetchAnisetteDataAndProvisionIfNecessary:withCompletion:"), 1, &blk);

    pthread_mutex_lock(&blk.mu);
    while (!blk.done) pthread_cond_wait(&blk.cv, &blk.mu);
    pthread_mutex_unlock(&blk.mu);

    char out[1024];
    if (blk.data) {
        void *otp = m0(blk.data, selReg("oneTimePassword"));
        void *mid = m0(blk.data, selReg("machineID"));
        uint64_t rinfo = m0_u64(blk.data, selReg("routingInfo"));
        const char *otps = otp ? m0_cstr(otp, selReg("UTF8String")) : "";
        const char *mids = mid ? m0_cstr(mid, selReg("UTF8String")) : "";
        int r = snprintf(out, sizeof(out), "OK\n%s\n%s\n%llu\n",
                         otps ? otps : "", mids ? mids : "", (unsigned long long)rinfo);
        if (r > 0) (void)write(fd, out, (size_t)r < sizeof(out) ? (size_t)r : sizeof(out) - 1);
    } else if (blk.err) {
        void *desc = m0(blk.err, selReg("description"));
        const char *ds = desc ? m0_cstr(desc, selReg("UTF8String")) : "unknown";
        int r = snprintf(out, sizeof(out), "ERR %s\n", ds ? ds : "unknown");
        if (r > 0) (void)write(fd, out, (size_t)r < sizeof(out) ? (size_t)r : sizeof(out) - 1);
    } else {
        (void)write(fd, "ERR nil_data\n", 13);
    }

    if (blk.data) CFRelease(blk.data);
    if (blk.err) CFRelease(blk.err);
    pthread_cond_destroy(&blk.cv);
    pthread_mutex_destroy(&blk.mu);
}

static void *akd_sock_thread(void *arg) {
    (void)arg;
    signal(SIGPIPE, SIG_IGN);
    umask(0177);
    unlink(AKD_SOCK_PATH);
    int s = socket(AF_UNIX, SOCK_STREAM, 0);
    if (s < 0) return NULL;
    struct sockaddr_un sa;
    memset(&sa, 0, sizeof(sa));
    sa.sun_family = AF_UNIX;
    strlcpy(sa.sun_path, AKD_SOCK_PATH, sizeof(sa.sun_path));
    if (bind(s, (struct sockaddr *)&sa, sizeof(sa)) != 0 || listen(s, 8) != 0) {
        close(s);
        return NULL;
    }
    fprintf(stderr, "[SundanceAkd10Shim] listening on %s\n", AKD_SOCK_PATH);
    for (;;) {
        int c = accept(s, NULL, NULL);
        if (c < 0) {
            if (errno == EINTR) continue;
            sleep(1);
            continue;
        }
        uid_t pu = (uid_t)-1;
        gid_t pg = (gid_t)-1;
        if (getpeereid(c, &pu, &pg) != 0 || (pu != 0 && pu != 501)) {
            close(c);
            continue;
        }
        handle_akd_client(c);
        close(c);
    }
    return NULL;
}

__attribute__((constructor))
static void akd_shim_init(void) {
    if (access(OFF_SWITCH, F_OK) == 0) return;
    /* Prevent iOS 10 akd from exiting idle via xpc_transaction_exit_clean() (kills itself with SIGKILL
     * under launchd v1 proxy after ~10s, which would otherwise drop skeuse_akd10.sock). */
    void (*fn_tx_begin)(void) = (void (*)(void))dlsym(RTLD_DEFAULT, "xpc_transaction_begin");
    if (fn_tx_begin) fn_tx_begin();
    void *(*getCls)(const char *) = (void *(*)(const char *))dlsym(RTLD_DEFAULT, "objc_getClass");
    void *(*selReg)(const char *) = (void *(*)(const char *))dlsym(RTLD_DEFAULT, "sel_registerName");
    void *(*getMeth)(void *, void *) = (void *(*)(void *, void *))dlsym(RTLD_DEFAULT, "class_getInstanceMethod");
    void *(*setImp)(void *, void *) = (void *(*)(void *, void *))dlsym(RTLD_DEFAULT, "method_setImplementation");
    if (getCls && selReg && getMeth && setImp) {
        void *cls = getCls("AKURLSession");
        void *m1 = cls ? getMeth(cls, selReg("URLSession:didReceiveChallenge:completionHandler:")) : NULL;
        void *m2 = cls ? getMeth(cls, selReg("URLSession:task:didReceiveChallenge:completionHandler:")) : NULL;
        if (m1) (void)setImp(m1, (void *)hook_ak_challenge);
        if (m2) (void)setImp(m2, (void *)hook_ak_task_challenge);
    }
    pthread_t th;
    if (pthread_create(&th, NULL, akd_sock_thread, NULL) == 0) pthread_detach(th);
}
