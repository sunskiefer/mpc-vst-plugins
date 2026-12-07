/* Offline x86 host test for a port built on wrapper/vst2_wrap.c: link it with the wrapper, the engine
 * (and its adapter) and the port's generated params.h -- tools/test_port.sh does all that -- and run
 * under ASan. Checks two independent instances, names/display and effCanBeAutomated for every param, a set/get round
 * trip, option selection, popup open/close, note -> audio, chunk save/restore, step_of on an option list and, with
 * HAS_TRANSPORT, play/stop/jump-back (poc/steptest); the state chunk size limit (STATE_MAX, poc/chunktest); the opt-in
 * wrapper options and the engine table's retry (poc/wrapopts). Exit 1 on failure. */
#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <pthread.h>
#include <unistd.h>
#include "params.h"
typedef struct AEffect AEffect;
typedef intptr_t (*cb)(AEffect*,int32_t,int32_t,intptr_t,void*,float);
struct AEffect { int32_t magic; intptr_t (*d)(AEffect*,int32_t,int32_t,intptr_t,void*,float);
 void*p; void (*setP)(AEffect*,int32_t,float); float (*getP)(AEffect*,int32_t);
 int32_t np,npar,ni,no,flags; intptr_t r1,r2; int32_t a,b,c; float io; void*obj,*user; int32_t uid,ver;
 void (*pr)(AEffect*,float**,float**,int32_t); void*pdr; char f[56]; };
typedef struct { int32_t type,byteSize,deltaFrames,flags,noteLength,noteOffset; unsigned char m[4]; char x[4]; } ME;
typedef struct { int32_t n; intptr_t r; void* ev[2]; } EV;
extern AEffect* VSTPluginMain(cb);

static int automated[NPARAMS > 0 ? NPARAMS : 1], fails, updates;   /* updates: audioMasterUpdateDisplay calls */
static double ti[16];                    /* VstTimeInfo: [3] ppqPos, [4] tempo, flags = ((int32_t *)&ti[8])[5] */
static int32_t ti_flags = 1 << 10;       /* tempo valid; transport_tests() adds playing (1 << 1) and ppq valid (1 << 9) */
static intptr_t host(AEffect*e,int32_t op,int32_t i,intptr_t v,void*p,float o){
    if (op == 0 && i >= 0 && i < NPARAMS) automated[i]++;
    if (op == 42) updates++;
    if (op == 7) { ti[4] = 120.0; ((int32_t*)&ti[8])[5] = ti_flags; return (intptr_t)ti; }
    return 0;
}
#define CHECK(c, ...) do { printf("%s ", (c) ? "ok  " : "FAIL"); printf(__VA_ARGS__); printf("\n"); if (!(c)) fails++; } while (0)
/* Effects (numInputs == 2) read in[0]/in[1], so they need real input buffers; instruments take NULL in. */
static void run(AEffect *a, int blocks) {
    float L[128], R[128], I0[128] = {0}, I1[128] = {0}, *o[2] = {L, R}, *in[2] = {I0, I1};
    float **ip = a->ni >= 2 ? in : 0;
    for (int k = 0; k < blocks; k++) a->pr(a, ip, o, 128);
}

/* How MPC nudges a stepped param (an option list, a "display": "int" range), measured on a Force (docs/NOTES.md "Input probe")
 * and an MPC One: the data wheel and a Q-Link send the read-back value plus a small delta (0.01 / 1/128 of the range); a drag or
 * sweep keeps sending positions from where it started. Each wheel click or Q-Link event must move one step, a sweep must not
 * flicker, and a reversal must go the other way. span = steps from the minimum to the maximum. */
static void step_tests(AEffect *a, int i, const char *kind, int span) {
    const char *key = PARAMS[i].key;
    float mn = span;
    a->setP(a, i, 0);
    int ok = 1;
    for (int k = 1; k <= 6; k++) {   /* data wheel: +0.01 from the read-back value */
        a->setP(a, i, a->getP(a, i) + 0.01f);
        if (fabsf(a->getP(a, i) * span - (k < span ? k : span)) > 0.05f) ok = 0;
    }
    CHECK(ok, "%s %s: six data wheel clicks step six (%.2f)", kind, key, a->getP(a, i) * span);
    if (span <= 64) {   /* a Q-Link event is 1/128 of the range: still one step each (opt-in counting is qlink_ticks) */
        a->setP(a, i, 0); ok = 1;
        for (int k = 1; k <= 6; k++) {
            a->setP(a, i, a->getP(a, i) + 1.0f / 128);
            if (fabsf(a->getP(a, i) * span - (k < span ? k : span)) > 0.05f) ok = 0;
        }
        CHECK(ok, "%s %s: six Q-Link events step six (%.2f)", kind, key, a->getP(a, i) * span);
    }
    a->setP(a, i, 0); ok = 1;
    float prev = 0, last = 0;
    for (int k = 1; 0.3f * k <= span; k++) {   /* a sweep up from where it started: 0.3 step per event */
        a->setP(a, i, 0.3f * k / span);
        float v = a->getP(a, i) * span;
        if (v < prev - 0.05f) ok = 0;
        prev = v; last = 0.3f * k;
    }
    CHECK(ok && fabsf(prev - ceilf(last - 0.001f)) < 0.05f, "%s %s: a sweep up goes steadily, no flicker (ends at %.2f)", kind, key, prev);
    ok = 1;
    for (int k = 1; last - 0.3f * k >= 0; k++) {   /* and back down */
        a->setP(a, i, (last - 0.3f * k) / span);
        float v = a->getP(a, i) * span;
        if (v > prev + 0.05f) ok = 0;
        prev = v;
    }
    CHECK(ok && prev < mn, "%s %s: a sweep back down goes steadily, no flicker (ends at %.2f)", kind, key, prev);
    a->setP(a, i, 0);
}

#ifdef SAMPLE_PROBE   /* poc/sampleprobe: a note-on switches a constant level on from the next frame it renders */
extern int sampleprobe_bad;
static int first_nonzero(const float *L, int n) { for (int i = 0; i < n; i++) if (L[i] != 0) return i; return -1; }
static int last_nonzero(const float *L, int n) { for (int i = n - 1; i >= 0; i--) if (L[i] != 0) return i; return -1; }
static void send(AEffect *c, int d1, int s1, int d2, int s2, int two) {   /* up to two events, in the order given */
    ME m1 = {1, sizeof(ME), d1, 0, 0, 0, {(unsigned char)s1, 60, 100, 0}}, m2 = {1, sizeof(ME), d2, 0, 0, 0, {(unsigned char)s2, 60, 100, 0}};
    EV ev = {two ? 2 : 1, 0, {&m1, &m2}};
    c->d(c, 25, 0, 0, &ev, 0);
}
static void send3(AEffect *c, const int *d, const int *st, int n) {   /* n (<= 3) events, in the order given */
    ME m[3]; struct { int32_t n; intptr_t r; void *ev[3]; } ev = {n, 0, {0}};
    for (int i = 0; i < n; i++) { ME t = {1, sizeof(ME), d[i], 0, 0, 0, {(unsigned char)st[i], 60, 100, 0}}; m[i] = t; ev.ev[i] = &m[i]; }
    c->d(c, 25, 0, 0, &ev, 0);
}
static void sample_accurate_tests(void) {
    AEffect *c = VSTPluginMain(host);
    float L[256], R[256], *o[2] = {L, R};
    static const int ds[] = {0, 1, 17, 64, 100, 127};
    for (unsigned k = 0; k < sizeof ds / sizeof ds[0]; k++) {
        send(c, ds[k], 0x90, 0, 0, 0); c->pr(c, 0, o, 128);
        CHECK(first_nonzero(L, 128) == ds[k], "SAMPLE_ACCURATE: note-on at deltaFrames %d starts at frame %d", ds[k], first_nonzero(L, 128));
        send(c, 0, 0x80, 0, 0, 0); c->pr(c, 0, o, 128);
    }
    send(c, 50, 0x80, 10, 0x90, 1); c->pr(c, 0, o, 128);   /* out of order: sorted by frame */
    CHECK(first_nonzero(L, 128) == 10 && last_nonzero(L, 128) == 49, "events out of order: on at 10, off at 50 -> frames %d..%d", first_nonzero(L, 128), last_nonzero(L, 128));
    {   /* events on one frame keep their order, whatever else is queued: an off then an on at 7 (a retrigger) must not end silent */
        const int d[3] = {2, 7, 7}, st[3] = {0x90, 0x80, 0x90};
        send(c, 0, 0x90, 0, 0, 0); c->pr(c, 0, o, 128);   /* sounding */
        send3(c, d, st, 3); c->pr(c, 0, o, 128);
        CHECK(first_nonzero(L, 128) == 0 && L[7] != 0 && last_nonzero(L, 128) == 127, "same-frame off then on at 7 stays in order (retrigger sounds: frames 0..%d)", last_nonzero(L, 128));
        send(c, 0, 0x80, 0, 0, 0); c->pr(c, 0, o, 128);
    }
    send(c, 40, 0x90, 0, 0, 0); c->pr(c, 0, o, 100);   /* a host block that is not 128 frames */
    CHECK(first_nonzero(L, 100) == 40, "100-frame block: note-on at 40 starts at frame %d", first_nonzero(L, 100));
    send(c, 0, 0x80, 0, 0, 0); c->pr(c, 0, o, 128);
    send(c, 200, 0x90, 0, 0, 0); c->pr(c, 0, o, 128);   /* past the end: at the start of the next block */
    int silent = first_nonzero(L, 128) < 0; c->pr(c, 0, o, 128);
    CHECK(silent && first_nonzero(L, 128) == 0, "deltaFrames 200 in a 128-frame block: silent, then frame 0 of the next");
    send(c, 0, 0x80, 0, 0, 0); c->pr(c, 0, o, 128);
    send(c, -5, 0x90, 0, 0, 0); c->pr(c, 0, o, 128);   /* negative: treated as 0 */
    CHECK(first_nonzero(L, 128) == 0, "negative deltaFrames starts at frame 0");
    CHECK(sampleprobe_bad == 0, "render() always got 1..128 frames (%d bad calls)", sampleprobe_bad);
    c->d(c, 1, 0, 0, 0, 0);
}
#endif

static int find_param(const char *key) {
    for (int i = 0; i < NPARAMS; i++) if (!strcmp(PARAMS[i].key, key)) return i;
    return -1;
}

/* params.json "legacy": true -- a retired control kept for saved projects; the checks that pick "the first" knob, option list
 * or whole number must not land on one. */
static int is_legacy(int i) {
#ifdef PLUG_LEGACY_COUNT
    for (int k = 0; k < PLUG_LEGACY_COUNT; k++) if (PLUG_LEGACY[k] == i) return 1;
#endif
    (void)i;
    return 0;
}

#if defined(HAS_SONG_POS) && HAS_SONG_POS
/* poc/songpos: the engine reports its last song_pos() call as "ppq|bpm|playing|frames|calls". One call per block, with the
 * host's ppqPos and tempo and the play flag; ppq -1 and bpm 0 when the host gives no position. */
static void song_pos_tests(void) {
    int lg = find_param("pos_log");
    if (lg < 0) { printf("warn HAS_SONG_POS without a pos_log readout: not tested\n"); return; }
    AEffect *c = VSTPluginMain(host);
    char d[64];
    ti_flags = 1 << 10 | 1 << 9 | 1 << 1; ti[3] = 9.25; run(c, 1);          /* playing, tempo and position valid */
    d[0] = 0; c->d(c, 7, lg, 0, d, 0);
    CHECK(!strcmp(d, "9.250|120.0|1|128|1"), "song_pos: playing -> \"%s\" (want 9.250|120.0|1|128|1)", d);
    ti_flags = 1 << 10 | 1 << 9; ti[3] = 3.5; run(c, 2);                     /* stopped: still reported, playing 0 */
    d[0] = 0; c->d(c, 7, lg, 0, d, 0);
    CHECK(!strcmp(d, "3.500|120.0|0|128|3"), "song_pos: stopped, two blocks -> \"%s\" (want 3.500|120.0|0|128|3)", d);
    ti_flags = 1 << 10; run(c, 1);                                           /* no position from the host */
    d[0] = 0; c->d(c, 7, lg, 0, d, 0);
    CHECK(!strcmp(d, "-1.000|0.0|0|128|4"), "song_pos: no ppq -> \"%s\" (want -1.000|0.0|0|128|4)", d);
    ti_flags = 1 << 10; ti[3] = 0;
    c->d(c, 1, 0, 0, 0, 0);
}
#endif

#if defined(HAS_TRANSPORT) && HAS_TRANSPORT
/* poc/steptest: the engine logs every "transport" value it gets in its "transport_log" readout. Play sends "1", stop "0",
 * a jump back in song position while playing (a loop, a locate) "1" again; moving forward sends nothing. */
static void transport_tests(void) {
    int lg = find_param("transport_log");
    if (lg < 0) { printf("warn HAS_TRANSPORT without a transport_log readout: not tested\n"); return; }
    AEffect *c = VSTPluginMain(host);
    char d[64];
    run(c, 2);                                           /* stopped: nothing */
    ti_flags = 1 << 10 | 1 << 9 | 1 << 1; ti[3] = 0; run(c, 1);   /* play */
    ti[3] = 1.0; run(c, 1); ti[3] = 2.0; run(c, 1);      /* forward */
    ti[3] = 0.5; run(c, 1);                              /* jump back */
    ti[3] = 0.6; run(c, 1);
    ti_flags = 1 << 10 | 1 << 9; run(c, 2);              /* stop */
    ti_flags = 1 << 10; ti[3] = 0;
    d[0] = 0; c->d(c, 7, lg, 0, d, 0);
    CHECK(!strcmp(d, "110"), "transport: play, jump back, stop -> \"%s\" (want \"110\")", d);
    c->d(c, 1, 0, 0, 0, 0);
}
#endif

#if defined(HAS_TRANSPORT) && HAS_TRANSPORT
/* poc/steptest: a momentary param ignores a second press within debounce_ms (default 250), because MPC delivers one tap on a drawn button
 * twice, 30-140 ms apart (Live III, 2026-10-30). "push" counts the presses that reach the engine; "push_raw" has "debounce_ms": 0. */
static void debounce_tests(void) {
    int push = find_param("push"), raw = find_param("push_raw"), cnt = find_param("push_count");
    if (push < 0 || raw < 0 || cnt < 0) { printf("warn no push/push_raw/push_count params: debounce not tested\n"); return; }
    AEffect *c = VSTPluginMain(host);
    char d[64];
    c->setP(c, push, 1.0f); c->setP(c, push, 1.0f);       /* one tap, delivered twice */
    c->setP(c, raw, 1.0f); c->setP(c, raw, 1.0f);         /* debounce_ms 0: both count */
    d[0] = 0; c->d(c, 7, cnt, 0, d, 0);
    CHECK(!strcmp(d, "1 2"), "debounce: a tap delivered twice counts once, with debounce_ms 0 twice -> \"%s\" (want \"1 2\")", d);
    usleep(300 * 1000);                                    /* a finger later: a second tap */
    c->setP(c, push, 1.0f); c->setP(c, push, 1.0f);
    d[0] = 0; c->d(c, 7, cnt, 0, d, 0);
    CHECK(!strcmp(d, "2 2"), "debounce: the next tap 300 ms later counts -> \"%s\" (want \"2 2\")", d);
    c->setP(c, push, 0.0f); c->setP(c, push, 0.0f);       /* releases (the spring-back, the host's echo) are never held back */
    usleep(300 * 1000);
    c->setP(c, push, 1.0f);
    d[0] = 0; c->d(c, 7, cnt, 0, d, 0);
    CHECK(!strcmp(d, "3 2"), "debounce: releases do not count, the next press does -> \"%s\" (want \"3 2\")", d);
    c->d(c, 1, 0, 0, 0, 0);
}
#endif

/* A step_of button pair on an option list (e.g. a synth model picked with prev/next): steps by index, wraps both ways, and
 * tells the host the new value (audioMasterAutomate) on the next block. */
static void step_of_option_tests(AEffect *a) {
    int prev = -1, next = -1;
    for (int i = 0; i < NPARAMS; i++)
        if (PARAMS[i].step_target >= 0 && PARAMS[PARAMS[i].step_target].nopts > 1) {
            if (PARAMS[i].step_delta < 0 && prev < 0) prev = i;
            if (PARAMS[i].step_delta > 0 && next < 0) next = i;
        }
    if (prev < 0 || next < 0 || PARAMS[prev].step_target != PARAMS[next].step_target) return;
    int t = PARAMS[next].step_target, n = PARAMS[t].nopts;
    a->setP(a, t, 1.0f); run(a, 1);
    automated[t] = 0;
    a->setP(a, next, 1.0f); run(a, 1); a->setP(a, next, 0.0f);
    CHECK(a->getP(a, t) < 1e-3f && automated[t] == 1, "step_of %s on %s: last -> first (%.3f), reported %d time(s)",
          PARAMS[next].key, PARAMS[t].key, a->getP(a, t), automated[t]);
    a->setP(a, prev, 1.0f); run(a, 1); a->setP(a, prev, 0.0f);
    CHECK(fabsf(a->getP(a, t) - 1.0f) < 1e-3f && automated[t] == 2, "step_of %s on %s: first -> last (%.3f)",
          PARAMS[prev].key, PARAMS[t].key, a->getP(a, t));
    a->setP(a, prev, 1.0f); run(a, 1); a->setP(a, prev, 0.0f);
    CHECK(fabsf(a->getP(a, t) - (float)(n - 2) / (n - 1)) < 1e-3f, "step_of %s on %s: steps one option (%.3f)",
          PARAMS[prev].key, PARAMS[t].key, a->getP(a, t));
    /* a stepper pressed every block asks for an UpdateDisplay each time; the wrapper sends at most one per 50 ms */
    run(a, 40); updates = 0;
    for (int k = 0; k < 32; k++) { a->setP(a, next, 1.0f); run(a, 1); a->setP(a, next, 0.0f); }
    CHECK(updates >= 1 && updates <= 2, "step_of %s pressed every block for 4096 frames: %d UpdateDisplay(s) (want 1-2, one per 50 ms)",
          PARAMS[next].key, updates);
}

/* MIDI control (gen_vst.py cc_lines()): CC 20 moves the first Q-Link's parameter, NRPN n sets parameter n, and the
 * host hears about it (throttled to every 1024 frames). */
static void cc(AEffect *a, int num, int val) {
    ME m = {1, sizeof(ME), 0, 0, 0, 0, {0xB0, (unsigned char)num, (unsigned char)val, 0}}; EV ev = {1, 0, {&m, 0}};
    a->d(a, 25, 0, 0, &ev, 0);
}
/* whether a direct set of parameter i to v sticks (engine-driven displays, e.g. a meter level, don't keep a value) */
static int keeps(AEffect *a, int i, float v) {
    a->setP(a, i, v);
    return fabsf(a->getP(a, i) - v) < 0.01f;
}
static void cc_tests(AEffect *a) {
#ifdef HAS_CC_MAP
    int q = PLUG_CC[0];
    if (q >= 0 && keeps(a, q, 1.0f) && keeps(a, q, 0.0f)) {
        memset(automated, 0, sizeof automated);
        cc(a, 20, 0); cc(a, 20, 127);
        run(a, 9);
        CHECK(a->getP(a, q) > 0.99f, "CC 20 = 127 moves %s to the top (%g)", PARAMS[q].key, a->getP(a, q));
        CHECK(automated[q] > 0, "CC 20's change of %s reported to the host", PARAMS[q].key);
    }
#endif
#ifdef HAS_NRPN
    for (int i = 0; i < NPARAMS; i++) {
        if (is_legacy(i) || PARAMS[i].nopts || PARAMS[i].momentary || PARAMS[i].string_display || PARAMS[i].step_target >= 0 ||
            PARAMS[i].popup_of >= 0 || PARAMS[i].int_display || PARAMS[i].max <= PARAMS[i].min) continue;
        if (!keeps(a, i, 0.5f) || !keeps(a, i, 0.0f)) continue;
        cc(a, 99, i >> 7); cc(a, 98, i & 127); cc(a, 6, 64); cc(a, 38, 0);
        CHECK(fabsf(a->getP(a, i) - 8192.0f / 16383.0f) < 0.01f, "NRPN %d sets %s to the middle (%g)", i, PARAMS[i].key, a->getP(a, i));
        break;
    }
#endif
}

#ifndef STATE_MAX
#define STATE_MAX 8192   /* wrapper/vst2_wrap.c's default state chunk size */
#endif
/* The wrapper takes a chunk of up to STATE_MAX bytes (NUL included) and refuses a bigger one whole, whatever the engine is. */
static void chunk_bound_tests(AEffect *a) {
    static char big[STATE_MAX + 2];
    memset(big, 'x', sizeof big - 1);
    CHECK(a->d(a, 24, 0, STATE_MAX + 1, big, 0) == 0, "effSetChunk of %d bytes (over STATE_MAX %d) is refused", STATE_MAX + 1, STATE_MAX);
    CHECK(a->d(a, 24, 0, 0, big, 0) == 0 && a->d(a, 24, 0, -1, big, 0) == 0, "effSetChunk of 0 and negative sizes is refused");
}
#ifdef CHUNK_PROBE   /* poc/chunktest: an engine whose "state" is any text, with a STATE_MAX above 8192 */
static void chunk_tests(AEffect *a, AEffect *b) {
    static char big[STATE_MAX];
    for (int i = 0; i < STATE_MAX - 1; i++) big[i] = (char)('a' + i % 26);
    big[STATE_MAX - 1] = 0;
    CHECK(STATE_MAX > 8192, "STATE_MAX is raised above the 8192 default (%d)", STATE_MAX);
    CHECK(a->d(a, 24, 0, STATE_MAX, big, 0) == 1, "effSetChunk of exactly STATE_MAX (%d) bytes is accepted", STATE_MAX);
    void *ch = 0; intptr_t n = a->d(a, 23, 0, 0, &ch, 0);
    CHECK(n == STATE_MAX && ch && !memcmp(ch, big, STATE_MAX), "effGetChunk returns all %d bytes (got %ld)", STATE_MAX, (long)n);
    CHECK(b->d(b, 24, 0, n, ch, 0) == 1, "the full chunk loads on instance b");
    void *ch2 = 0; intptr_t n2 = b->d(b, 23, 0, 0, &ch2, 0);
    CHECK(n2 == n && ch2 && !memcmp(ch2, big, STATE_MAX), "instance b saves the same %ld bytes back", (long)n2);
    static char mid[20000];   /* a chunk past the old 8192 limit but below STATE_MAX */
    memset(mid, 'm', sizeof mid - 1);
    CHECK(a->d(a, 24, 0, sizeof mid, mid, 0) == 1, "effSetChunk of %d bytes (over the old 8192 limit) is accepted", (int)sizeof mid);
    ch = 0; n = a->d(a, 23, 0, 0, &ch, 0);
    CHECK(n == (intptr_t)sizeof mid && ch && !memcmp(ch, mid, sizeof mid - 1), "and reads back whole (%ld bytes)", (long)n);
}
#endif

#ifdef SELFSET_PROBE
/* poc/selfset (wrapper/engine.h mpc_engine_changed): the engine sets "level" from CC 1 and "shape" from CC 2 by itself and
 * names each. The host hears about each as it would a MIDI CC's change (once, then at most every 1024 frames), an
 * option's change with an UpdateDisplay, and about nothing the engine didn't name. */
static void selfset_tests(void) {
    int lv = find_param("level"), sh = find_param("shape"), pl = find_param("plain");
    if (lv < 0 || sh < 0 || pl < 0) { printf("warn SELFSET_PROBE without level, shape and plain: not tested\n"); return; }
    AEffect *c = VSTPluginMain(host);
    run(c, 9);
    memset(automated, 0, sizeof automated); updates = 0;
    run(c, 9);
    CHECK(!automated[lv] && !automated[sh] && !automated[pl] && !updates, "engine changes: none named, none reported");
    cc(c, 1, 127); run(c, 9);
    CHECK(fabsf(c->getP(c, lv) - 1.0f) < 1e-3f && automated[lv] == 1 && !automated[sh] && !updates,
          "engine changes: CC 1 moves level to the top (%g), reported %d time(s), %d UpdateDisplay(s)", c->getP(c, lv), automated[lv], updates);
    memset(automated, 0, sizeof automated); updates = 0;
    cc(c, 2, 127); run(c, 9);
    CHECK(fabsf(c->getP(c, sh) - 1.0f) < 1e-3f && automated[sh] == 1 && updates > 0 && !automated[lv],
          "engine changes: CC 2 moves shape to its last option (%g), reported %d time(s), with an UpdateDisplay", c->getP(c, sh), automated[sh]);
    memset(automated, 0, sizeof automated);
    for (int k = 0; k < 64; k++) { cc(c, 1, k); run(c, 1); }   /* a change every block for 8192 frames */
    CHECK(automated[lv] >= 7 && automated[lv] <= 9 && fabsf(c->getP(c, lv) - 63 / 127.0f) < 1e-3f,
          "engine changes: a CC every block for 8192 frames reported %d times (every 1024 frames), ending where it stopped", automated[lv]);
    CHECK(!automated[pl], "engine changes: plain, never named, never reported");
    c->d(c, 1, 0, 0, 0, 0);
}
#endif

#ifdef REV_PROBE
/* poc/revtest (HAS_DISPLAY_REV, DISPLAY_REV_MS 50): display_rev changes every block. A value the host sets is not reported
 * back by the scan, even one the engine rounds (a Q-Link would snap back, #1256); a value the engine sets by itself is, within
 * one DISPLAY_REV_MS (2205 frames at 50 ms; 20 blocks are 2560). */
static void rev_tests(void) {
    int lv = find_param("level"), dr = find_param("drive"), ps = find_param("pos");
    if (lv < 0 || dr < 0 || ps < 0) { printf("warn REV_PROBE without level, drive and pos: not tested\n"); return; }
    AEffect *c = VSTPluginMain(host);
    run(c, 40);
    memset(automated, 0, sizeof automated);
    for (int k = 0; k < 8; k++) { c->setP(c, lv, 0.30f + k * 0.0137f); run(c, 6); }   /* a slow Q-Link turn, between scans */
    run(c, 40);
    CHECK(!automated[lv], "display_rev: a slow turn of a rounded value is not reported back by the scan (%d report(s))", automated[lv]);
    cc(c, 1, 127); run(c, 20);
    CHECK(automated[dr] >= 1 && fabsf(c->getP(c, dr) - 1.0f) < 1e-3f,
          "display_rev: the engine's own change of drive is reported within one DISPLAY_REV_MS (%d, %.3f)", automated[dr], c->getP(c, dr));
    /* pos (0-255, int, nudge_pct 2): a direct set to 10.7 settles on 11 (within half a step: rounding), not reported; a
     * Q-Link tick of 1.85 from there moves one step (to 12), not to 12.85, so the scan reports 12 and MPC's running value
     * follows the plugin's (#1287) */
    memset(automated, 0, sizeof automated);
    c->setP(c, ps, 10.7f / 255); run(c, 40);
    CHECK(!automated[ps] && lroundf(c->getP(c, ps) * 255) == 11,
          "display_rev: a direct set of an int param, rounded by the wrapper, is not reported back (%d, %ld)", automated[ps], lroundf(c->getP(c, ps) * 255));
    c->setP(c, ps, 12.85f / 255); run(c, 40);
    CHECK(automated[ps] == 1 && lroundf(c->getP(c, ps) * 255) == 12,
          "display_rev: a nudge_pct tick moves one step and the scan reports it once (%d, %ld)", automated[ps], lroundf(c->getP(c, ps) * 255));
    /* A slow sweep (#1287): MPC's own value moves 1.99 counts an event (1/128 of the range) and the plugin one, so MPC runs ahead.
     * Each event is judged by how far MPC moved since its previous one, not by its distance from the plugin, or after a few
     * events the gap passes the tick size and the event lands outright as a jump. Thirty events up: thirty steps, none bigger than one. */
    run(c, 40);
    {
        float mpc = (float)lroundf(c->getP(c, ps) * 255);
        long start = lroundf(c->getP(c, ps) * 255), prev = start, big = 0;
        for (int k = 0; k < 30; k++) { mpc += 1.99f; c->setP(c, ps, mpc / 255); run(c, 2); long v = lroundf(c->getP(c, ps) * 255); if (labs(v - prev) > 2) big++; prev = v; }
        CHECK(big == 0 && prev == start + 58, "nudge_pct sweep: 30 events of +1.99 move 1 + 1 + 28 x 2 = 58 steps, none bigger than two (%ld bigger events, moved %ld)", big, prev - start);
        for (int k = 0; k < 10; k++) { mpc -= 1.99f; c->setP(c, ps, mpc / 255); run(c, 2); long v = lroundf(c->getP(c, ps) * 255); if (labs(v - prev) > 2) big++; prev = v; }
        CHECK(big == 0 && prev == start + 38, "nudge_pct sweep: turned back, 10 events of -1.99 step down 2 each, the same way (%ld, at %ld)", big, prev - start);
        run(c, 40);   /* idle: the scan reports where the plugin is, and MPC reads it back */
        mpc = (float)prev;
        mpc += 1.99f; c->setP(c, ps, mpc / 255); run(c, 2);
        CHECK(lroundf(c->getP(c, ps) * 255) == prev + 1, "nudge_pct sweep: a new turn after idle starts from the plugin's value (%ld, was %ld)", lroundf(c->getP(c, ps) * 255), prev);
        mpc = 255.0f; c->setP(c, ps, 1.0f); run(c, 2);
        CHECK(lroundf(c->getP(c, ps) * 255) >= prev + 1, "nudge_pct sweep: a value clamped at the top of the range does not move the plugin down (%ld)", lroundf(c->getP(c, ps) * 255));
        /* data wheel (#1360): a click is about 1% of the range (2.55 counts, or a repeat of the same value) from the read-back value,
         * never Q-Link-sized steps of 1/128: six clicks move six counts, one each */
        c->setP(c, ps, 100.0f / 255); run(c, 40);
        { int ok = 1; for (int k = 1; k <= 6; k++) { c->setP(c, ps, (c->getP(c, ps) * 255 + 2.55f) / 255); run(c, 2); if (lroundf(c->getP(c, ps) * 255) != 100 + k) ok = 0; }
          CHECK(ok, "nudge_pct wheel: six clicks of 2.55 counts from the read-back value move one count each (%ld)", lroundf(c->getP(c, ps) * 255)); }
    }
    c->d(c, 1, 0, 0, 0, 0);
}
#endif

#ifdef WRAPOPTS_PROBE
/* poc/wrapopts: the wrapper's opt-in options, all on (vst.json "defines"), and the engine table asked again after a NULL.
 * The engine's counters and lit flags are read and set here directly. */
extern volatile int wrapopts_taps, wrapopts_lit, wrapopts_changed_calls, wrapopts_engine_calls;
#ifndef TILE_DEBOUNCE_MS
#define TILE_DEBOUNCE_MS 0   /* the wrapper's x86 default (Gen1's); poc/wrapopts sets Gen2's 150 */
#endif
static void wrapopts_first_call(void) {   /* before any instance: the engine answers NULL to its first mpc_engine() */
    AEffect *none = VSTPluginMain(host);   /* once: CHECK evaluates its condition twice */
    CHECK(!none && wrapopts_engine_calls == 1, "engine table: a NULL from mpc_engine() makes no instance");
}
static void wrapopts_tests(void) {
    int ch = find_param("chan"), bt = find_param("btn"), ph = find_param("ph_1"), l1 = find_param("lt_1"), l2 = find_param("lt_2");
    if (ch < 0 || bt < 0 || ph < 0 || l1 < 0 || l2 < 0) { printf("warn WRAPOPTS_PROBE without chan, btn, ph_1, lt_1 and lt_2: not tested\n"); return; }
    CHECK(wrapopts_engine_calls == 2, "engine table: asked again after the NULL, then kept (%d calls of mpc_engine())", wrapopts_engine_calls);
    AEffect *c = VSTPluginMain(host);
    char d[64];
    run(c, 40);                                  /* the first polls and their held UpdateDisplay */
    /* OPTION_ANSWER_INDEX: the engine answers "8" for the label "9"; read as the index, not as the label "8" */
    c->setP(c, ch, 0); run(c, 2);                /* from below: a set between options settles toward the move */
    c->setP(c, ch, 8.0f / 15); run(c, 2); d[0] = 0; c->d(c, 7, ch, 0, d, 0);
    CHECK(!strcmp(d, "9") && fabsf(c->getP(c, ch) - 8.0f / 15) < 1e-3f,
          "OPTION_ANSWER_INDEX: an option answered by its index reads back as that index (\"%s\", %.3f)", d, c->getP(c, ch));
    /* ECHO_GUARD_POLLED_ONLY (the default): an unpolled tile that never lights is read back as 0, so MPC sends 1 at every touch;
     * each touch acts, even 200 ms apart (a quick deliberate tapping, 5 a second), and with a TILE_DEBOUNCE_MS (vst.json sets
     * Gen2's 150 here) one tap that reaches the plugin as two presses 50 ms apart (a Gen2 MPC, NOTES 2026-10-30) acts once */
    wrapopts_taps = 0;
    for (int k = 0; k < 3; k++) { usleep(200 * 1000); c->setP(c, bt, 1.0f); run(c, 2); }
    CHECK(wrapopts_taps == 3, "ECHO_GUARD_POLLED_ONLY: three touches of an unpolled tile, 200 ms apart, reach the engine three times (%d)",
          wrapopts_taps);
    usleep(300 * 1000); wrapopts_taps = 0;
    c->setP(c, bt, 1.0f); run(c, 2); usleep(50 * 1000); c->setP(c, bt, 1.0f); run(c, 2);
    CHECK(wrapopts_taps == 1, "TILE_DEBOUNCE_MS: one tap as two presses 50 ms apart reaches it once (%d; window %d ms)",
          wrapopts_taps, TILE_DEBOUNCE_MS);
    /* ON_NO_UPDATE_PREFIX: a tile whose key has the prefix reports its lit state by automate alone */
    run(c, 40); memset(automated, 0, sizeof automated); updates = 0;
    wrapopts_lit = 1; run(c, 40);               /* 5120 frames: past the 100 ms an UpdateDisplay would be held */
    CHECK(automated[ph] >= 1 && !updates, "ON_NO_UPDATE_PREFIX: ph_1 lit, reported by automate (%d) with no UpdateDisplay (%d)",
          automated[ph], updates);
    /* LIT_UPDATE_ON_TEXT_POLL: two tiles lit together are reported at once and cost one UpdateDisplay, 100 ms after the first */
    memset(automated, 0, sizeof automated); updates = 0;
    wrapopts_lit = 1 | 2 | 4; run(c, 8);        /* 1024 frames: every tile polled (each every 10 ms), the 100 ms not over */
    CHECK(automated[l1] >= 1 && automated[l2] >= 1 && !updates,
          "LIT_UPDATE_ON_TEXT_POLL: lt_1 and lt_2 lit, both reported at once (%d, %d), their UpdateDisplay held (%d)",
          automated[l1], automated[l2], updates);
    run(c, 40);
    CHECK(updates == 1, "LIT_UPDATE_ON_TEXT_POLL: then one UpdateDisplay for both (%d)", updates);
    /* NO_ENGINE_CHANGED: the hook is left out, though the engine defines it */
    CHECK(!wrapopts_changed_calls, "NO_ENGINE_CHANGED: the engine's mpc_engine_changed never called (%d)", wrapopts_changed_calls);
    c->d(c, 1, 0, 0, 0, 0);
}
#endif

/* Two threads, as a JUCE host drives a plugin: parameter sets/reads and display text on one, audio on the other. The
 * wrapper runs one engine call at a time (vst2_wrap.c eng_set()); an engine that is unsafe without that crashes here. */
static AEffect *g_two;
static volatile int g_two_done;
static void *screen_thread(void *arg) {
    char txt[256];
    unsigned r = 1;
    (void)arg;
    for (int k = 0; k < 3000 && !g_two_done; k++) {
        int i = (int)((r = r * 1103515245u + 12345u) >> 8) % (NPARAMS > 0 ? NPARAMS : 1);
        if (PARAMS[i].momentary || PARAMS[i].step_target >= 0) continue;
        g_two->setP(g_two, i, (float)((r >> 4) % 1000) / 999.0f);
        g_two->getP(g_two, i);
        g_two->d(g_two, 7, i, 0, txt, 0);   /* effGetParamDisplay */
    }
    return 0;
}
static void two_thread_tests(AEffect *a) {
    pthread_t t;
    g_two = a; g_two_done = 0;
    pthread_create(&t, 0, screen_thread, 0);
    run(a, 300);
    g_two_done = 1;
    pthread_join(t, 0);
    CHECK(1, "two threads: 3000 screen-side sets/reads while rendering");
}

/* VST programs (vst.json "presets" / "programs"): every program has a name, picking one moves the engine there, the
 * plugin reports the new current program, and the parameters it set are reported back to the host (housekeeping). */
static void program_tests(AEffect *a) {
#if defined(NPRESETS) || defined(PROG_PARAM)
    char name[64];
    CHECK(a->np >= 1, "%d programs", a->np);
    for (int k = 0; k < a->np; k++) {
        name[0] = 0;
        CHECK(a->d(a, 29, k, 0, name, 0) == 1 && name[0], "program %d is named \"%s\"", k, name);
    }
    int pick = a->np - 1;
    if (pick == a->d(a, 3, 0, 0, 0, 0)) { printf("warn one program, already current: picking it changes nothing\n"); return; }
    memset(automated, 0, sizeof automated);
    a->d(a, 2, 0, pick, 0, 0);
    run(a, 1);
    CHECK(a->d(a, 3, 0, 0, 0, 0) == pick, "program %d is current after picking it", pick);
#if defined(NPRESETS)
    for (int i = 0; i < PRESETS[pick].n; i++) {
        const param_t *p = &PARAMS[PRESETS[pick].values[i].param];
        float want = p->nopts > 1 ? atof(PRESETS[pick].values[i].value) / (p->nopts - 1)
                                  : (atof(PRESETS[pick].values[i].value) - p->min) / (p->max - p->min);
        float got = a->getP(a, PRESETS[pick].values[i].param);
        CHECK(fabsf(got - want) < 1e-3f, "preset \"%s\" sets %s (%g, want %g)", PRESETS[pick].name, p->key, got, want);
        CHECK(automated[PRESETS[pick].values[i].param] > 0, "preset change of %s reported to the host", p->key);
    }
#endif
#else
    CHECK(a->np == 0, "no programs without vst.json presets/programs");
#endif
}

/* MPC's plugin host (JUCE) sets parameter 0 to the far end of its range and straight back whenever it gets ready to play
 * (on insert and on every STOP, for plugins without an editor; Live II trace 2026-10-10). That must leave the plugin as
 * it was: with a preset as parameter 0 it loaded the preset twice and every knob moved since went back to it. The
 * wrapper holds a host set of parameter 0 until the next block and drops a pair that ends where it started. */
static int toggle_skip(int i) {
    const param_t *p = &PARAMS[i];
    if (p->momentary || p->step_target >= 0 || p->popup_of >= 0 || p->string_display) return 1;
#ifdef PLUG_LIVE_COUNT
    for (int k = 0; k < PLUG_LIVE_COUNT; k++) if (PLUG_LIVE[k] == i) return 1;
#endif
    return 0;
}
#if defined(PARAM_TEXT_MAX) && PARAM_TEXT_MAX > 64   /* a port that shows longer text (vst.json "defines") */
#define TOGGLE_TEXT PARAM_TEXT_MAX
#else
#define TOGGLE_TEXT 64
#endif
/* A plugin that loads something in the background at start-up (the plugin manager's catalog) changes its readouts when that finishes, which
 * would look like the toggle's doing. Wait, up to about 8 s, until two snapshots of every readout 0.4 s apart are the same. */
static void settle_readouts(AEffect *c) {
    static char a[NPARAMS][TOGGLE_TEXT], b[NPARAMS][TOGGLE_TEXT];
    for (int round = 0; round < 20; round++) {
        for (int i = 0; i < NPARAMS; i++) { a[i][0] = 0; c->d(c, 7, i, 0, a[i], 0); }
        usleep(400 * 1000);
        run(c, 2);
        int same = 1;
        for (int i = 0; i < NPARAMS; i++) { b[i][0] = 0; c->d(c, 7, i, 0, b[i], 0); if (strcmp(a[i], b[i])) same = 0; }
        if (same) return;
    }
}

static void param0_toggle_check(void) {
    if (NPARAMS < 2) return;
    AEffect *c = VSTPluginMain(host);
    static char before[NPARAMS][TOGGLE_TEXT];
    char d[TOGGLE_TEXT];
    int moved = 0;
    for (int i = 1; i < NPARAMS; i++) {   /* every knob moved, so a preset loaded under them shows */
        const param_t *p = &PARAMS[i];
        if (toggle_skip(i) || p->nopts || p->max <= p->min) continue;
        c->setP(c, i, c->getP(c, i) < 0.5f ? 0.73f : 0.21f);
        moved++;
    }
    run(c, 2);
    settle_readouts(c);
    for (int i = 0; i < NPARAMS; i++) { before[i][0] = 0; c->d(c, 7, i, 0, before[i], 0); }
    float old = c->getP(c, 0);
    c->setP(c, 0, old < 0.5f ? 1.0f : 0.0f);   /* what JUCE's prepareToPlay does */
    c->setP(c, 0, old);
    run(c, 2);
    int changed = 0;
    for (int i = 0; i < NPARAMS; i++) {
        if (toggle_skip(i)) continue;
        d[0] = 0; c->d(c, 7, i, 0, d, 0);
        if (strcmp(d, before[i]) && changed++ < 5) printf("     %s: \"%s\" -> \"%s\"\n", PARAMS[i].key, before[i], d);
    }
    CHECK(!changed, "MPC's STOP toggle of parameter 0 (%s to the far end and back) changes nothing, %d knobs moved (%d changed)",
          PARAMS[0].key, moved, changed);
    c->d(c, 1, 0, 0, 0, 0);
}

#ifdef POLL_PROBE   /* poc/polltest: the wrapper's polling of text readouts (housekeeping) */
extern volatile long polltest_hits[41], polltest_on_gets;
extern volatile int polltest_gen[41], polltest_on;
static void poll_tests(AEffect *a) {
    run(a, 80);
    long before[41], tot = 0, worst = 0;
    memcpy(before, (const void *)polltest_hits, sizeof before);
    for (int k = 0; k < 340; k++) {   /* about a second: 340 blocks of 128 frames = 9.9 polling periods */
        long g0 = 0, g1 = 0;
        for (int t = 1; t <= 40; t++) g0 += polltest_hits[t];
        run(a, 1);
        for (int t = 1; t <= 40; t++) g1 += polltest_hits[t];
        if (g1 - g0 > worst) worst = g1 - g0;
    }
    long shown = 0, hidden = 0;
    for (int t = 1; t <= 40; t++) { long d = polltest_hits[t] - before[t]; tot += d; if (t <= 30) shown += d; else hidden += d; }
    CHECK(hidden == 0, "text readouts the layout never shows are not polled (%ld reads of t31-t40)", hidden);
    CHECK(shown >= 270 && shown <= 330, "30 shown readouts are read about once per 100 ms each (%ld reads in a second, want ~297)", shown);
    CHECK(worst <= 4, "the polls are spread over the blocks: at most %ld reads in one block (a pass over 30 would be 30)", worst);
    int shown_changed = 0;
    updates = 0;
    polltest_gen[17]++;
    for (int k = 0; k < 40 && !updates; k++) { run(a, 1); shown_changed = 1; }
    CHECK(updates > 0 && shown_changed, "a changed readout asks for an UpdateDisplay within 40 blocks (about 116 ms)");
    int a1 = automated[1];
    polltest_on = 1;
    int k = 0;
    for (; k < 12 && automated[1] == a1; k++) run(a, 1);
    CHECK(automated[1] > a1, "a list tile's _on change is reported within 12 blocks (reported after %d)", k);
    polltest_on = 0;
    long g = polltest_on_gets;
    run(a, 340);
    CHECK(polltest_on_gets - g >= 80 && polltest_on_gets - g <= 120, "the one tile is asked every 10 ms (%ld asks in a second, want ~99)", polltest_on_gets - g);
}
#endif

int main(void) {
#ifdef WRAPOPTS_PROBE
    wrapopts_first_call();
#endif
    AEffect *a = VSTPluginMain(host), *b = VSTPluginMain(host);
    CHECK(a && b && a != b, "two instances");
    if (!a || !b) return 1;
    CHECK(a->magic == 0x56737450 && a->npar == NPARAMS, "magic 'VstP', %d params, uid %08x", a->npar, a->uid);
    CHECK(a->p && a->pr, "process and processReplacing both set");
    char s[256], d[256];
    int named = 0;
    for (int i = 0; i < a->npar; i++) {
        s[0] = d[0] = 0; a->d(a, 8, i, 0, s, 0); a->d(a, 7, i, 0, d, 0);
        named += s[0] != 0;
    }
    CHECK(named == a->npar, "every param has a name (%d/%d)", named, a->npar);
    {   /* effCanBeAutomated (26) follows params.json "automatable" (default true), and says no past the end */
        int match = 0, off = 0;
        for (int i = 0; i < NPARAMS; i++) {
            match += (a->d(a, 26, i, 0, 0, 0) != 0) == (PARAMS[i].automatable != 0);
            off += !PARAMS[i].automatable;
        }
        CHECK(match == NPARAMS && !a->d(a, 26, NPARAMS, 0, 0, 0) && !a->d(a, 26, -1, 0, 0, 0),
              "effCanBeAutomated follows \"automatable\" (%d/%d; %d not automatable)", match, NPARAMS, off);
    }

    int cont = -1, en = -1, pop = -1;
    for (int i = 0; i < NPARAMS; i++) {
        const param_t *p = &PARAMS[i];
        if (is_legacy(i)) continue;
        if (cont < 0 && !p->nopts && !p->momentary && !p->string_display && p->step_target < 0 && p->max > p->min) cont = i;
        /* not parameter 0: the wrapper holds it for MPC's STOP toggle (param0_toggle_check); and one that keeps what it is
         * set to: an option the engine derives (TR-MPC's per-slot kit, read only) can't be stepped, as the NRPN test skips it */
        if (en < 0 && i > 0 && p->nopts > 2 && !p->momentary && p->popup_of < 0 && keeps(a, i, 1.0f) && keeps(a, i, 0.0f)) en = i;
        if (pop < 0 && p->popup_of >= 0) pop = i;
    }
    if (cont >= 0) {
        float tol = 1.0f / (PARAMS[cont].max - PARAMS[cont].min) + 0.01f;
        a->setP(a, cont, 0.25f); a->d(a, 7, cont, 0, d, 0);
        CHECK(fabsf(a->getP(a, cont) - 0.25f) <= tol, "set %s 0.25 -> get %.3f (\"%s\")", PARAMS[cont].key, a->getP(a, cont), d);
        CHECK(fabsf(b->getP(b, cont) - 0.25f) > 1e-4f || PARAMS[cont].def == 0.25f, "instance b unaffected");
        /* a host write (automation, a Q-Link) asks for no UpdateDisplay of its own: MPC rebuilds its parameter screen on
         * each one (docs/NOTES.md, 2026-10-21). Polled readouts that show the value may still ask, at most every 100 ms. */
        if (!PARAMS[cont].refresh_display) {
            run(a, 40); updates = 0;
            for (int k = 0; k < 32; k++) { a->setP(a, cont, (k & 1) ? 0.3f : 0.7f); run(a, 1); }
            CHECK(updates <= 2, "32 host writes of %s over 4096 frames: %d UpdateDisplay(s) (want at most the 100 ms poll's)",
                  PARAMS[cont].key, updates);
        }
    }
    if (en >= 0) {
        int n = PARAMS[en].nopts;
        a->setP(a, en, 1.0f); a->d(a, 7, en, 0, d, 0);
        CHECK(!strcmp(d, PARAMS[en].opts[n - 1]), "option %s -> \"%s\" (want \"%s\")", PARAMS[en].key, d, PARAMS[en].opts[n - 1]);
        a->setP(a, en, (n - 1.5f) / (n - 1));   /* half an option down from the last: one option down (settle() rounds toward the move) */
        CHECK(fabsf(a->getP(a, en) - (float)(n - 2) / (n - 1)) < 1e-3f, "nudge steps one option (%.3f)", a->getP(a, en));
        if (PARAMS[en].qlink_ticks <= 1) step_tests(a, en, "option", n - 1);   /* counted params: below */
        /* Q-Link ticks, as MPC sends them (a small delta from the current option): without qlink_ticks each one
         * steps an option; with it, one option per qlink_ticks events the same way, and a turn back starts over */
        int ticks = PARAMS[en].qlink_ticks > 1 ? PARAMS[en].qlink_ticks : 1;
        float tick = 0.1f / (n - 1);
        a->setP(a, en, 0);
        for (int k = 0; k < ticks - 1; k++) a->setP(a, en, a->getP(a, en) + tick);
        CHECK(a->getP(a, en) < 1e-3f, "%d ticks stay put (%.3f)", ticks - 1, a->getP(a, en));
        a->setP(a, en, a->getP(a, en) + tick);
        CHECK(fabsf(a->getP(a, en) - 1.0f / (n - 1)) < 1e-3f, "tick %d steps one option (%.3f)", ticks, a->getP(a, en));
        a->setP(a, en, 0);                      /* picked outright: clears what was counted */
        if (ticks > 1) {
            for (int k = 0; k < ticks - 1; k++) a->setP(a, en, a->getP(a, en) + tick);
            a->setP(a, en, a->getP(a, en) - tick);
            for (int k = 0; k < ticks - 1; k++) a->setP(a, en, a->getP(a, en) + tick);
            CHECK(a->getP(a, en) < 1e-3f, "a turn back starts the count over (%.3f)", a->getP(a, en));
        }
        if (n >= 3) {   /* a jump of half an option or more (automation, a drag) settles toward the move (settle()) */
            a->setP(a, en, 0);
            a->setP(a, en, (n - 1 - 0.3f) / (n - 1));
            CHECK(fabsf(a->getP(a, en) - 1.0f) < 1e-3f, "a large jump up lands on the option above (%.3f)", a->getP(a, en));
            a->setP(a, en, 0.6f / (n - 1));
            CHECK(a->getP(a, en) < 1e-3f, "a large jump down lands on the option below (%.3f)", a->getP(a, en));
            a->setP(a, en, 0);
        }
    }
    for (int i = 0; i < NPARAMS; i++) {   /* an integer with its own Q-Link rate: qlink_ticks events per step */
        const param_t *p = &PARAMS[i];
        if (is_legacy(i) || p->nopts || !p->int_display || p->qlink_ticks <= 1 || p->max - p->min < 2) continue;
        float range = p->max - p->min, tick = 0.1f / range;
        char d0[256]; a->setP(a, i, 0); a->d(a, 7, i, 0, d0, 0);
        for (int k = 0; k < p->qlink_ticks - 1; k++) a->setP(a, i, a->getP(a, i) + tick);
        a->d(a, 7, i, 0, d, 0);
        CHECK(!strcmp(d, d0), "%s: %d ticks stay on \"%s\" (\"%s\")", p->key, p->qlink_ticks - 1, d0, d);
        a->setP(a, i, a->getP(a, i) + tick);
        CHECK(fabsf(a->getP(a, i) * range - 1) < 0.05f, "%s: tick %d reaches the next step (%.3f)", p->key, p->qlink_ticks, a->getP(a, i) * range);
        a->setP(a, i, 0.5f);
        CHECK(fabsf(a->getP(a, i) - 0.5f) <= 0.5f / range + 1e-3f, "%s: a direct set lands (%.3f)", p->key, a->getP(a, i));
        a->setP(a, i, PARAMS[i].def);
        break;
    }
    for (int i = 0; i < NPARAMS; i++) {   /* a long whole-number list (a bank list): nudge_pct makes each Q-Link event and wheel click one step */
        const param_t *p = &PARAMS[i];
        if (is_legacy(i) || p->nopts || !p->int_display || p->nudge_pct <= 0 || p->max - p->min < 2) continue;
        float range = p->max - p->min, rate[2] = {1.0f / 128, 0.01f}, per[2] = {range <= 256.0f ? fmaxf(1.0f, roundf(range / 128.0f)) : 1.0f, 1.0f};   /* a Q-Link event and a data wheel click, of the whole range */
        const char *who[2] = {"Q-Link events", "data wheel clicks"};
        for (int r = 0; r < 2; r++) {
            a->setP(a, i, 0); int ok = 1; float mpos = 0;   /* on a range up to 256 MPC keeps its own running value: a Q-Link steps it 1/128 an event whatever the plugin reads back; a longer list is modelled as reading the plugin's value back (the one-step-per-event contract) */
            for (int k = 1; k <= 6; k++) {
                mpos = (r || range > 256.0f) ? a->getP(a, i) + rate[r] : mpos + rate[r]; a->setP(a, i, mpos);
                if (fabsf(a->getP(a, i) * range - (r ? k : (k ? 1 + (k - 1) * per[r] : 0))) > 0.05f) ok = 0;
            }
            CHECK(ok, "%s: six %s step: one count each on a long list, the 2-count rule on 0-255 (%.2f)", p->key, who[r], a->getP(a, i) * range);
            ok = 1;
            for (int k = 5; k >= 0; k--) {   /* and back down to the minimum, MPC clamping what it sends at 0 */
                float v = (r || range > 256.0f) ? a->getP(a, i) - rate[r] : mpos - rate[r]; mpos = v;
                a->setP(a, i, v < 0 ? 0 : v);
                if (fabsf(a->getP(a, i) * range - (r ? k : (k ? 1 + (k - 1) * per[r] : 0))) > 0.05f && !(v < 0 && a->getP(a, i) < 1e-3f)) ok = 0;   /* clamped at 0 by MPC: lands on the minimum */
            }
            CHECK(ok, "%s: six %s step back down to the minimum (%.2f)", p->key, who[r], a->getP(a, i) * range);
        }
        a->setP(a, i, 0.5f);
        CHECK(fabsf(a->getP(a, i) - 0.5f) <= 0.5f / range + 1e-3f, "%s: a jump past the nudge range lands outright (%.3f)", p->key, a->getP(a, i));
        a->setP(a, i, 1.0f - 1.0f / 128);
        float below = roundf(a->getP(a, i) * range);
        a->setP(a, i, 1.0f);   /* clamped at the maximum from within the nudge range: one step up, not a jump to the end */
        CHECK(fabsf(a->getP(a, i) * range - (below + 1)) < 0.05f, "%s: at the top a clamped move is one step (%.2f from %.0f)", p->key, a->getP(a, i) * range, below);
        a->setP(a, i, p->def);
        break;
    }
    for (int i = 0; i < NPARAMS; i++)   /* the first whole-number param (a nudge_pct one has its own checks above: a sweep of small moves steps it by design) */
        if (!is_legacy(i) && !PARAMS[i].nopts && PARAMS[i].int_display && PARAMS[i].qlink_ticks <= 1 && PARAMS[i].nudge_pct <= 0 && PARAMS[i].max - PARAMS[i].min >= 2) { step_tests(a, i, "int", (int)(PARAMS[i].max - PARAMS[i].min)); break; }
    if (pop >= 0) {
        int t = PARAMS[pop].popup_of, n = PARAMS[t].nopts;
        a->setP(a, pop, 1); CHECK(a->getP(a, pop) > 0.5f, "popup %s opens", PARAMS[pop].key);
        a->setP(a, t, 0.5f / (n - 1)); run(a, 1);
        CHECK(a->getP(a, pop) > 0.5f && !automated[pop], "Q-Link nudge leaves it open");
        a->setP(a, t, 1.0f); run(a, 1);
        CHECK(a->getP(a, pop) < 0.5f && automated[pop] == 1, "a pick closes it and tells the host once");
        int pop2 = -1;
        for (int i = pop + 1; i < NPARAMS && pop2 < 0; i++) if (PARAMS[i].popup_of >= 0) pop2 = i;
        if (pop2 >= 0) {
            a->setP(a, pop, 1); a->setP(a, pop2, 1); run(a, 1);
            CHECK(a->getP(a, pop2) > 0.5f && a->getP(a, pop) < 0.5f, "opening a second popup closes the first (%s, %s)", PARAMS[pop].key, PARAMS[pop2].key);
            a->setP(a, pop2, 0); run(a, 1);
        }
    }

    ME m = {1, sizeof(ME), 0, 0, 0, 0, {0x90, 60, 100, 0}}; EV ev = {1, 0, {&m, 0}};
    a->d(a, 25, 0, 0, &ev, 0);
    int fx = a->ni >= 2;   /* effect: feed a 440 Hz sine and check it passes through; instrument: play note 60 */
    float L[128], R[128], I0[128], I1[128], *o[2] = {L, R}, *in[2] = {I0, I1}; double e = 0;
    for (int k = 0; k < 40; k++) {
        if (fx) for (int i = 0; i < 128; i++) I0[i] = I1[i] = 0.25f * sinf(2.0f * 3.14159265f * 440.0f * (k * 128 + i) / 44100.0f);
        a->pr(a, fx ? in : 0, o, 128);
        for (int i = 0; i < 128; i++) e += L[i] * L[i] + R[i] * R[i];
    }
    double rms = sqrt(e / (40 * 256));
    printf("%s %s -> rms %.4f\n", rms > 1e-5 ? "ok  " : "warn", fx ? "audio in" : "note 60", rms);   /* a silent patch may be legitimately 0 */

    if (a->ni >= 2) {   /* an effect called with no input buffers (a plugin scanner's probe) must not crash: the input is silence */
        float L0[128], R0[128], *o0[2] = {L0, R0};
        a->pr(a, 0, o0, 128); a->pr(a, 0, o0, 100);
        CHECK(1, "effect survives processReplacing with a NULL input");
    }
    if (a->ni >= 2) {   /* MPC passes the same buffers as input and output: at any block size the result must match separate buffers */
        static const int bs[] = {32, 64, 96, 128, 192, 256};
        for (unsigned k = 0; k < sizeof bs / sizeof bs[0]; k++) {
            AEffect *s1 = VSTPluginMain(host), *s2 = VSTPluginMain(host);
            static float SI0[256], SI1[256], SO0[256], SO1[256], P0[256], P1[256];
            float *sin_[2] = {SI0, SI1}, *sout[2] = {SO0, SO1}, *pio[2] = {P0, P1};
            int n = bs[k], same = 1; long t = 0;
            for (int blk = 0; blk < 4096 / n; blk++) {
                for (int i = 0; i < n; i++, t++) P0[i] = P1[i] = SI0[i] = SI1[i] = 0.25f * sinf(2.0f * 3.14159265f * 440.0f * t / 44100.0f);
                s1->pr(s1, sin_, sout, n); s2->pr(s2, pio, pio, n);
                for (int i = 0; i < n; i++) same &= fabsf(SO0[i] - P0[i]) < 1e-6f && fabsf(SO1[i] - P1[i]) < 1e-6f;
            }
            CHECK(same, "in-place processing (in == out) matches separate buffers at %d frames", n);
            s1->d(s1, 1, 0, 0, 0, 0); s2->d(s2, 1, 0, 0, 0, 0);
        }
    }
    {   /* instance b never got a note (nor audio): process() must add silence, leaving 1.0 */
        float L1[128], R1[128], Z0[128] = {0}, Z1[128] = {0}, *o1[2] = {L1, R1}, *zin[2] = {Z0, Z1}; int kept = 1;
        for (int i = 0; i < 128; i++) L1[i] = R1[i] = 1.0f;
        ((void (*)(AEffect *, float **, float **, int32_t))b->p)(b, b->ni >= 2 ? zin : 0, o1, 128);
        for (int i = 0; i < 128; i++) kept &= fabsf(L1[i] - 1.0f) < 0.01f && fabsf(R1[i] - 1.0f) < 0.01f;
        CHECK(kept, "process() accumulates into the output instead of overwriting it");
    }
#ifdef SAMPLE_PROBE
    sample_accurate_tests();
#endif
#if defined(HAS_TRANSPORT) && HAS_TRANSPORT
    transport_tests();
    debounce_tests();
#endif
#if defined(HAS_SONG_POS) && HAS_SONG_POS
    song_pos_tests();
#endif
    param0_toggle_check();
    step_of_option_tests(a);
#ifdef POLL_PROBE
    poll_tests(a);
#endif
    void *ch = 0; intptr_t n = a->d(a, 23, 0, 0, &ch, 0);
    if (n > 0) {
        b->d(b, 24, 0, n, ch, 0);
        // int params: a keeps the unrounded knob position, b restores the rounded value, so allow half a step
        float ctol = cont >= 0 && PARAMS[cont].int_display ? 0.5f / (PARAMS[cont].max - PARAMS[cont].min) + 1e-3f : 1e-3f;
        if (cont >= 0) CHECK(fabsf(b->getP(b, cont) - a->getP(a, cont)) <= ctol, "chunk (%ld bytes) restores %s on instance b", (long)n, PARAMS[cont].key);
        if (pop >= 0) CHECK(!strstr((char *)ch, PARAMS[pop].key), "popup flag not saved in the chunk");
    } else printf("warn no chunk (engine has no \"state\" param)\n");
    chunk_bound_tests(a);
#ifdef CHUNK_PROBE
    chunk_tests(a, b);
#endif

    program_tests(a);
    cc_tests(a);
#ifdef SELFSET_PROBE
    selfset_tests();
#endif
#ifdef REV_PROBE
    rev_tests();
#endif
#ifdef WRAPOPTS_PROBE
    wrapopts_tests();
#endif
    two_thread_tests(a);
    a->d(a, 1, 0, 0, 0, 0); b->d(b, 1, 0, 0, 0, 0);
    printf("%s\n", fails ? "FAILED" : "PASSED");
    return fails ? 1 : 0;
}
