/* Test engine for HAS_DISPLAY_REV (checked by tools/host_test.c under REV_PROBE). "display_rev" changes at every block, as
 * a playing sequencer's does. "level" and "drive" are kept as whole numbers, as an engine with an integer range rounds them.
 * CC 1 sets "drive" by itself (0-127 -> 0-100), so the wrapper's display_rev scan must report it. "pos" (0-255, "nudge_pct")
 * is moved one step per Q-Link tick by the wrapper, not to the value the host sent, so the scan must report where it is. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "../../wrapper/engine.h"

typedef struct { int level, drive, pos; unsigned rev; } rv_t;

static void *create(const char *d) { (void)d; return calloc(1, sizeof(rv_t)); }
static void destroy(void *i) { free(i); }
static void midi(void *i, const uint8_t *m, int n) {
    rv_t *s = i;
    if (n >= 3 && (m[0] & 0xF0) == 0xB0 && m[1] == 1) s->drive = m[2] * 100 / 127;
}
static void set_param(void *i, const char *k, const char *v) {
    rv_t *s = i;
    int x = (int)(atof(v) + 0.5);
    if (!strcmp(k, "level")) s->level = x;
    else if (!strcmp(k, "drive")) s->drive = x;
    else if (!strcmp(k, "pos")) s->pos = x;
}
static int get_param(void *i, const char *k, char *b, int n) {
    rv_t *s = i;
    if (!strcmp(k, "level")) return snprintf(b, n, "%d", s->level);
    if (!strcmp(k, "drive")) return snprintf(b, n, "%d", s->drive);
    if (!strcmp(k, "pos")) return snprintf(b, n, "%d", s->pos);
    if (!strcmp(k, "display_rev")) return snprintf(b, n, "%u", s->rev);
    return 0;
}
static void render(void *i, int16_t *o, int f) { ((rv_t *)i)->rev++; memset(o, 0, (size_t)f * 4); }

static const mpc_engine_t ENGINE = { create, destroy, midi, set_param, get_param, render, NULL };
const mpc_engine_t *mpc_engine(void) { return &ENGINE; }
