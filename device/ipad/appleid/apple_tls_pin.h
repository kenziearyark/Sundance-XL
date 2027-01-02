/*
 * Sundance-XL — Apple Root CA X.509 chain verification helper (iOS 10 arm64 on iOS 6).
 * Copyright (C) 2026  Sundance-XL contributors
 * SPDX-License-Identifier: GPL-2.0-or-later
 *
 * Under iOS 6 without trustd/securityd10, iOS 10 Security.framework's SecTrustEvaluate()
 * returns kSecTrustResultInvalid (0). This verifies server trust cryptographically against
 * the pinned Apple Root CA (/etc/ssl/apple_root_ca.der) instead of blindly trusting strings:
 *   1. Hostname must be gsa.apple.com or strictly end with ".apple.com".
 *   2. If SecTrustEvaluate() succeeds with Apple Root CA anchored, accept immediately.
 *   3. Otherwise parse each X.509 cert's DER TBSCertificate + signatureValue, check exact
 *      pinned SHA-256 of Apple Root CA (b0b1730e...1f024), and verify every RSA-SHA256 /
 *      RSA-SHA1 signature down the chain from the pinned root to the leaf using
 *      SecCertificateCopyPublicKey + SecKeyRawVerify (CommonCrypto CC_SHA256/CC_SHA1).
 */
#ifndef SUNDANCE_APPLE_TLS_PIN_H
#define SUNDANCE_APPLE_TLS_PIN_H

#include <CommonCrypto/CommonDigest.h>
#include <CoreFoundation/CoreFoundation.h>
#include <dlfcn.h>
#include <fcntl.h>
#include <arpa/inet.h>
#include <netdb.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <unistd.h>

#define APPLE_ROOT_CA_PATH "/etc/ssl/apple_root_ca.der"

/* SHA-256 of Apple Root CA (CN=Apple Root CA, valid 2006-04-25..2035-02-09). */
static const uint8_t kAppleRootCASHA256[32] = {
    0xb0, 0xb1, 0x73, 0x0e, 0xcb, 0xc7, 0xff, 0x45,
    0x05, 0x14, 0x2c, 0x49, 0xf1, 0x29, 0x5e, 0x6e,
    0xda, 0x6b, 0xca, 0xed, 0x7e, 0x2c, 0x68, 0xc5,
    0xbe, 0x91, 0xb5, 0xa1, 0x10, 0x01, 0xf0, 0x24,
};

/* Minimal DER TLV reader */
struct der_tlv {
    uint8_t tag;
    const uint8_t *hdr;
    size_t hdr_len;
    const uint8_t *val;
    size_t val_len;
    const uint8_t *next;
};

static int der_read_tlv(const uint8_t *p, const uint8_t *end, struct der_tlv *out) {
    if (!p || p + 2 > end) return -1;
    out->hdr = p;
    out->tag = *p++;
    size_t len = *p++;
    if (len & 0x80) {
        size_t n = len & 0x7f;
        if (n == 0 || n > 4 || p + n > end) return -1;
        len = 0;
        for (size_t i = 0; i < n; i++) len = (len << 8) | *p++;
    }
    if (p + len > end) return -1;
    out->hdr_len = (size_t)(p - out->hdr);
    out->val = p;
    out->val_len = len;
    out->next = p + len;
    return 0;
}

/* OID bytes for sha256WithRSAEncryption (1.2.840.113549.1.1.11) and sha1WithRSAEncryption (..1.5) */
static const uint8_t kOidSha256RSA[] = { 0x2a, 0x86, 0x48, 0x86, 0xf7, 0x0d, 0x01, 0x01, 0x0b };
static const uint8_t kOidSha1RSA[]   = { 0x2a, 0x86, 0x48, 0x86, 0xf7, 0x0d, 0x01, 0x01, 0x05 };

/* Extract TBSCertificate (full TLV bytes), signature hash alg (1=SHA1, 256=SHA256), and raw signature bytes. */
static int der_split_cert(const uint8_t *der, size_t len,
                          const uint8_t **tbs_ptr, size_t *tbs_len,
                          int *hash_alg,
                          const uint8_t **sig_ptr, size_t *sig_len) {
    const uint8_t *end = der + len;
    struct der_tlv cert, tbs, sigalg, oid, sigbits;
    if (der_read_tlv(der, end, &cert) != 0 || cert.tag != 0x30) return -1;
    if (der_read_tlv(cert.val, cert.next, &tbs) != 0 || tbs.tag != 0x30) return -1;
    if (der_read_tlv(tbs.next, cert.next, &sigalg) != 0 || sigalg.tag != 0x30) return -1;
    if (der_read_tlv(sigalg.val, sigalg.next, &oid) != 0 || oid.tag != 0x06) return -1;
    if (der_read_tlv(sigalg.next, cert.next, &sigbits) != 0 || sigbits.tag != 0x03 || sigbits.val_len < 2) return -1;
    if (sigbits.val[0] != 0) return -1; /* unused bits must be 0 */

    if (oid.val_len == sizeof(kOidSha256RSA) && !memcmp(oid.val, kOidSha256RSA, sizeof(kOidSha256RSA)))
        *hash_alg = 256;
    else if (oid.val_len == sizeof(kOidSha1RSA) && !memcmp(oid.val, kOidSha1RSA, sizeof(kOidSha1RSA)))
        *hash_alg = 1;
    else
        return -1;

    *tbs_ptr = tbs.hdr;
    *tbs_len = tbs.hdr_len + tbs.val_len;
    *sig_ptr = sigbits.val + 1;
    *sig_len = sigbits.val_len - 1;
    return 0;
}

static int apple_host_allowed(const char *host) {
    if (!host || !*host) return 0;
    size_t n = strlen(host);
    if (n == 13 && !strcasecmp(host, "gsa.apple.com")) return 1;
    if (n > 10 && !strcasecmp(host + n - 10, ".apple.com")) return 1;
    return 0;
}

/* Verify that child_der was signed by issuer_cert using RSA PKCS#1 v1.5 (SHA-256 or SHA-1). */
static int verify_cert_sig(const uint8_t *child_der, size_t child_len, CFTypeRef issuer_cert) {
    int (*pCopyPubKey)(CFTypeRef) = NULL;
    CFTypeRef (*fnCopyPub)(CFTypeRef) =
        (CFTypeRef (*)(CFTypeRef))dlsym(RTLD_DEFAULT, "SecCertificateCopyPublicKey");
    int (*fnRawVerify)(CFTypeRef, uint32_t, const uint8_t *, size_t, const uint8_t *, size_t) =
        (int (*)(CFTypeRef, uint32_t, const uint8_t *, size_t, const uint8_t *, size_t))dlsym(RTLD_DEFAULT, "SecKeyRawVerify");
    (void)pCopyPubKey;
    if (!fnCopyPub || !fnRawVerify || !issuer_cert) return 0;

    const uint8_t *tbs = NULL, *sig = NULL;
    size_t tbs_len = 0, sig_len = 0;
    int alg = 0;
    if (der_split_cert(child_der, child_len, &tbs, &tbs_len, &alg, &sig, &sig_len) != 0) return 0;

    CFTypeRef pub = fnCopyPub(issuer_cert);
    if (!pub) return 0;

    int ok = 0;
    if (alg == 256) {
        uint8_t digest[32];
        CC_SHA256(tbs, (CC_LONG)tbs_len, digest);
        /* kSecPaddingPKCS1SHA256 = 0x8004 */
        ok = (fnRawVerify(pub, 0x8004u, digest, sizeof(digest), sig, sig_len) == 0);
    } else if (alg == 1) {
        uint8_t digest[20];
        CC_SHA1(tbs, (CC_LONG)tbs_len, digest);
        /* kSecPaddingPKCS1SHA1 = 0x8002 */
        ok = (fnRawVerify(pub, 0x8002u, digest, sizeof(digest), sig, sig_len) == 0);
    }
    CFRelease(pub);
    return ok;
}

static CFTypeRef load_pinned_apple_root(void) {
    static CFTypeRef g_root = NULL;
    static int g_tried = 0;
    if (g_tried) return g_root;
    g_tried = 1;

    int fd = open(APPLE_ROOT_CA_PATH, O_RDONLY);
    if (fd < 0) return NULL;
    uint8_t der[4096];
    ssize_t n = read(fd, der, sizeof(der));
    close(fd);
    if (n <= 0 || n >= (ssize_t)sizeof(der)) return NULL;

    uint8_t sha[32];
    CC_SHA256(der, (CC_LONG)n, sha);
    if (memcmp(sha, kAppleRootCASHA256, 32) != 0) {
        fprintf(stderr, "[AppleTLSPin] root CA SHA-256 mismatch; refusing to trust\n");
        return NULL;
    }
    CFTypeRef (*fnCertCreate)(CFAllocatorRef, CFDataRef) =
        (CFTypeRef (*)(CFAllocatorRef, CFDataRef))dlsym(RTLD_DEFAULT, "SecCertificateCreateWithData");
    if (!fnCertCreate) return NULL;
    CFDataRef d = CFDataCreate(kCFAllocatorDefault, der, (CFIndex)n);
    if (!d) return NULL;
    g_root = fnCertCreate(kCFAllocatorDefault, d);
    CFRelease(d);
    return g_root;
}

/* Extract a safe http://certs.apple.com/*.der AIA caIssuers path from a leaf cert's DER.
 * Uses the enclosing ASN.1 IA5String (context tag 0x86, single-byte length) so trailing DER
 * tags like SEQUENCE (0x30 == '0') are never mistaken for part of the URL. */
static int find_apple_aia_path(const uint8_t *der, size_t len, char out_path[128]) {
    static const char kPfx[] = "http://certs.apple.com/";
    const size_t pfx_len = sizeof(kPfx) - 1;
    for (size_t i = 2; i + pfx_len + 5 <= len; i++) {
        if (der[i - 2] != 0x86) continue;
        size_t url_len = der[i - 1];
        if (url_len <= pfx_len + 4 || url_len >= pfx_len + 125 || i + url_len > len) continue;
        if (memcmp(der + i, kPfx, pfx_len) != 0) continue;
        size_t path_len = url_len - pfx_len;
        const uint8_t *q = der + i + pfx_len;
        int valid = 1;
        for (size_t j = 0; j < path_len; j++) {
            unsigned char c = q[j];
            if (!((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
                  (c >= '0' && c <= '9') || c == '.' || c == '-' || c == '_')) {
                valid = 0;
                break;
            }
            out_path[j + 1] = (char)c;
        }
        if (!valid) continue;
        out_path[0] = '/';
        out_path[path_len + 1] = '\0';
        if (!strstr(out_path, "..") && !strcmp(out_path + path_len + 1 - 4, ".der"))
            return 0;
    }
    return -1;
}

/* Fetch an intermediate CA DER from certs.apple.com:80 and accept ONLY if signed by pinned root.
 * Cached in RAM per URL path so zero network calls occur after the first verified fetch. */
static CFTypeRef fetch_verified_apple_intermediate(const uint8_t *leaf_der, size_t leaf_len, CFTypeRef root) {
    char path[128];
    if (find_apple_aia_path(leaf_der, leaf_len, path) != 0) return NULL;

    static pthread_mutex_t mu = PTHREAD_MUTEX_INITIALIZER;
    static char cached_path[128];
    static CFTypeRef cached_cert = NULL;

    pthread_mutex_lock(&mu);
    if (cached_cert && strcmp(cached_path, path) == 0) {
        CFTypeRef r = CFRetain(cached_cert);
        pthread_mutex_unlock(&mu);
        return r;
    }
    pthread_mutex_unlock(&mu);

    struct addrinfo hints, *res = NULL;
    memset(&hints, 0, sizeof(hints));
    hints.ai_family = AF_UNSPEC;
    hints.ai_socktype = SOCK_STREAM;
    if (getaddrinfo("certs.apple.com", "80", &hints, &res) != 0 || !res) return NULL;

    int fd = -1;
    for (struct addrinfo *ai = res; ai; ai = ai->ai_next) {
        fd = socket(ai->ai_family, ai->ai_socktype, ai->ai_protocol);
        if (fd < 0) continue;
        struct timeval tv = { .tv_sec = 5, .tv_usec = 0 };
        setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));
        setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof(tv));
        if (connect(fd, ai->ai_addr, ai->ai_addrlen) == 0) break;
        close(fd);
        fd = -1;
    }
    freeaddrinfo(res);
    if (fd < 0) return NULL;

    char req[256];
    int rlen = snprintf(req, sizeof(req),
                        "GET %s HTTP/1.0\r\nHost: certs.apple.com\r\nConnection: close\r\n\r\n", path);
    if (rlen <= 0 || send(fd, req, (size_t)rlen, 0) != rlen) { close(fd); return NULL; }

    uint8_t buf[8192];
    size_t total = 0;
    while (total < sizeof(buf)) {
        ssize_t n = recv(fd, buf + total, sizeof(buf) - total, 0);
        if (n <= 0) break;
        total += (size_t)n;
    }
    close(fd);
    if (total < 32 || memcmp(buf, "HTTP/1.", 7) != 0) return NULL;
    const char *sp = memchr(buf, ' ', 16);
    if (!sp || memcmp(sp + 1, "200", 3) != 0) return NULL;

    size_t hdr_end = 0;
    for (size_t i = 0; i + 4 <= total; i++) {
        if (buf[i] == '\r' && buf[i + 1] == '\n' && buf[i + 2] == '\r' && buf[i + 3] == '\n') {
            hdr_end = i + 4;
            break;
        }
    }
    if (!hdr_end || hdr_end >= total || total - hdr_end > 4096) return NULL;
    const uint8_t *ider = buf + hdr_end;
    size_t ilen = total - hdr_end;

    /* Cryptographically verify the fetched intermediate chains directly to pinned Apple Root CA. */
    if (!verify_cert_sig(ider, ilen, root)) {
        fprintf(stderr, "[AppleTLSPin] fetched intermediate %s failed root signature check\n", path);
        return NULL;
    }
    CFTypeRef (*fnCertCreate)(CFAllocatorRef, CFDataRef) =
        (CFTypeRef (*)(CFAllocatorRef, CFDataRef))dlsym(RTLD_DEFAULT, "SecCertificateCreateWithData");
    if (!fnCertCreate) return NULL;
    CFDataRef d = CFDataCreate(kCFAllocatorDefault, ider, (CFIndex)ilen);
    if (!d) return NULL;
    CFTypeRef icert = fnCertCreate(kCFAllocatorDefault, d);
    CFRelease(d);
    if (!icert) return NULL;

    pthread_mutex_lock(&mu);
    if (cached_cert) CFRelease(cached_cert);
    strlcpy(cached_path, path, sizeof(cached_path));
    cached_cert = CFRetain(icert);
    pthread_mutex_unlock(&mu);
    return icert;
}

/* Returns 1 if `trust` for `host` chains cryptographically to the pinned Apple Root CA. */
static int apple_tls_verify_trust(const char *host, void *trust) {
    if (!trust || !apple_host_allowed(host)) return 0;

    CFTypeRef root = load_pinned_apple_root();
    if (!root) return 0;

    CFIndex (*fnCnt)(void *) = (CFIndex (*)(void *))dlsym(RTLD_DEFAULT, "SecTrustGetCertificateCount");
    CFTypeRef (*fnAt)(void *, CFIndex) = (CFTypeRef (*)(void *, CFIndex))dlsym(RTLD_DEFAULT, "SecTrustGetCertificateAtIndex");
    CFDataRef (*fnCopyData)(CFTypeRef) = (CFDataRef (*)(CFTypeRef))dlsym(RTLD_DEFAULT, "SecCertificateCopyData");
    if (!fnCnt || !fnAt || !fnCopyData) return 0;

    /* Snapshot peer certificates before SecTrustEvaluate() (without trustd it may truncate to [leaf]). */
    CFTypeRef certs[6] = {0};
    CFIndex cnt = fnCnt(trust);
    if (cnt > 6) cnt = 6;
    for (CFIndex i = 0; i < cnt; i++) {
        certs[i] = fnAt(trust, i);
        if (certs[i]) CFRetain(certs[i]);
    }

    int (*fnSetAnchors)(void *, CFArrayRef) =
        (int (*)(void *, CFArrayRef))dlsym(RTLD_DEFAULT, "SecTrustSetAnchorCertificates");
    int (*fnSetOnly)(void *, Boolean) =
        (int (*)(void *, Boolean))dlsym(RTLD_DEFAULT, "SecTrustSetAnchorCertificatesOnly");
    int (*fnEval)(void *, uint32_t *) =
        (int (*)(void *, uint32_t *))dlsym(RTLD_DEFAULT, "SecTrustEvaluate");
    if (fnSetAnchors && fnEval) {
        const void *vals[1] = { root };
        CFArrayRef anchors = CFArrayCreate(kCFAllocatorDefault, vals, 1, &kCFTypeArrayCallBacks);
        if (anchors) {
            fnSetAnchors(trust, anchors);
            if (fnSetOnly) fnSetOnly(trust, true);
            CFRelease(anchors);
            uint32_t res = 0;
            if (fnEval(trust, &res) == 0 && (res == 1 || res == 4)) {
                for (CFIndex i = 0; i < cnt; i++) if (certs[i]) CFRelease(certs[i]);
                return 1;
            }
        }
    }

    if (cnt < 1) return 0;

    /* Check leaf CN contains exact allowed host or *.apple.com via SubjectSummary. */
    CFStringRef (*fnSubjSum)(CFTypeRef) =
        (CFStringRef (*)(CFTypeRef))dlsym(RTLD_DEFAULT, "SecCertificateCopySubjectSummary");
    if (!fnSubjSum) {
        for (CFIndex i = 0; i < cnt; i++) if (certs[i]) CFRelease(certs[i]);
        return 0;
    }
    CFStringRef leaf_sum = fnSubjSum(certs[0]);
    char leaf_cn[256] = {0};
    if (leaf_sum) {
        CFStringGetCString(leaf_sum, leaf_cn, sizeof(leaf_cn), kCFStringEncodingUTF8);
        CFRelease(leaf_sum);
    }
    int cn_match = (strcasecmp(leaf_cn, host) == 0);
    if (!cn_match && leaf_cn[0] == '*' && leaf_cn[1] == '.') {
        const char *dom = leaf_cn + 1; /* ".apple.com" */
        size_t dl = strlen(dom), hl = strlen(host);
        if (hl > dl && strcasecmp(host + hl - dl, dom) == 0 && !strchr(host, '/'))
            cn_match = 1;
    }
    if (!cn_match) {
        fprintf(stderr, "[AppleTLSPin] leaf CN '%s' does not match host '%s'\n", leaf_cn, host);
        for (CFIndex i = 0; i < cnt; i++) if (certs[i]) CFRelease(certs[i]);
        return 0;
    }

    /* Verify every link i -> i+1; if iOS 10 Security.framework only exposed [leaf], chase
     * the leaf's http://certs.apple.com/*.der AIA issuer and verify intermediate -> pinned root. */
    int chained_to_root = 0;
    for (CFIndex i = 0; i < cnt; i++) {
        CFDataRef cd = fnCopyData(certs[i]);
        if (!cd) { chained_to_root = 0; break; }
        const uint8_t *cb = CFDataGetBytePtr(cd);
        size_t cl = (size_t)CFDataGetLength(cd);

        uint8_t csha[32];
        CC_SHA256(cb, (CC_LONG)cl, csha);
        if (memcmp(csha, kAppleRootCASHA256, 32) == 0) {
            CFRelease(cd);
            chained_to_root = 1;
            break;
        }
        int link_ok = 0;
        if (i + 1 < cnt) {
            link_ok = verify_cert_sig(cb, cl, certs[i + 1]);
        } else {
            link_ok = verify_cert_sig(cb, cl, root);
            if (!link_ok) {
                CFTypeRef icert = fetch_verified_apple_intermediate(cb, cl, root);
                if (icert) {
                    link_ok = verify_cert_sig(cb, cl, icert);
                    CFRelease(icert);
                }
            }
            if (link_ok) chained_to_root = 1;
        }
        CFRelease(cd);
        if (!link_ok) {
            fprintf(stderr, "[AppleTLSPin] signature check failed at chain[%ld/%ld] for %s\n", (long)i, (long)cnt, host);
            chained_to_root = 0;
            break;
        }
    }
    for (CFIndex i = 0; i < cnt; i++) if (certs[i]) CFRelease(certs[i]);
    return chained_to_root;
}

static void apple_tls_handle_challenge(void *challenge, void *completionHandler) {
    struct { void *isa; int flags; int res; void (*invoke)(void *, long, void *); } *blk = completionHandler;
    if (!blk || !blk->invoke) return;

    void *(*selReg)(const char *) = (void *(*)(const char *))dlsym(RTLD_DEFAULT, "sel_registerName");
    void *(*getCls)(const char *) = (void *(*)(const char *))dlsym(RTLD_DEFAULT, "objc_getClass");
    void *msg = dlsym(RTLD_DEFAULT, "objc_msgSend");
    if (challenge && selReg && getCls && msg) {
        void *(*m0)(void *, void *) = (void *(*)(void *, void *))msg;
        void *(*m1)(void *, void *, void *) = (void *(*)(void *, void *, void *))msg;
        void *ps = m0(challenge, selReg("protectionSpace"));
        void *trust = ps ? m0(ps, selReg("serverTrust")) : NULL;
        void *host_obj = ps ? m0(ps, selReg("host")) : NULL;
        const char *host = host_obj ? (const char *)m0(host_obj, selReg("UTF8String")) : NULL;
        if (host && trust && apple_tls_verify_trust(host, trust)) {
            void *credCls = getCls("NSURLCredential");
            void *cred = credCls ? m1(credCls, selReg("credentialForTrust:"), trust) : NULL;
            if (cred) {
                blk->invoke(completionHandler, 0 /* UseCredential */, cred);
                return;
            }
        }
    }
    blk->invoke(completionHandler, 1 /* PerformDefaultHandling */, NULL);
}

#endif /* SUNDANCE_APPLE_TLS_PIN_H */
