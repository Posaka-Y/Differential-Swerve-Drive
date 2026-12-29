// Independent 5-ms records. Host harness supplies little-endian words.
#include <stdint.h>
enum { RAW, FIRST, SECOND, RPM, RICE, FIXED };
typedef uint16_t U;
typedef uint8_t B;
static inline unsigned base(const U *x, int j, int i) {
    const U *p = x + 8 * (i - 1) + j;
    if (j >= 6) {
        if (MODE == SECOND && i >= 2)
            return 2u * p[0] - p[-8];
        if (MODE == RPM || MODE == RICE || MODE == FIXED)
            return *p + ((int16_t)p[-2] * 8192) / 60000;
    }
    return *p;
}
static inline unsigned residual(const U *x, int j, int i) {
    unsigned mask = j >= 6 ? 8191 : 65535;
    unsigned d = (x[8 * i + j] - base(x, j, i)) & mask;
    return ((d << 1) & mask) ^ ((d > mask / 2) ? mask : 0);
}
typedef struct {
    B *p;
    unsigned acc, bits;
} Writer;
static inline void put(Writer *w, unsigned v, unsigned n) {
    w->acc |= v << w->bits;
    w->bits += n;
    while (w->bits >= 8) {
        *w->p++ = w->acc;
        w->bits -= 8;
        w->acc >>= 8;
    }
}
unsigned encode(const U *record, B *out) {
    const U *x = record + 4;
    const B *src = (const B *)record;
    if (MODE == RAW)
        goto raw;
    for (int i = 6; i < 40; i += 8)
        if (x[i] > 8191 || x[i + 1] > 8191)
            goto raw;
    for (int i = 0; i < 24; i++)
        out[i] = src[i];
    out[24] = MODE;
    Writer w = {out + (MODE == FIXED ? 25 : 29), 0, 0};
    for (int j = 0; j < 8; j++) {
        unsigned z[4], max = 0;
        for (int i = 0; i < 4; i++) {
            z[i] = residual(x, j, i + 1);
            max |= z[i];
        }
        unsigned k = max ? 32 - __builtin_clz(max) : 0;
        if (MODE == RICE) {
            unsigned best = 1000000;
            for (unsigned a = 0; a < 16; a++) {
                unsigned cost = 4 * (1 + a);
                for (int i = 0; i < 4; i++)
                    cost += z[i] >> a;
                if (cost < best) {
                    best = cost;
                    k = a;
                }
            }
        } else if (MODE == FIXED) {
            unsigned width = j < 4 ? 10 : 6;
            if (k > width)
                goto raw;
            k = width;
        } else if (k > 15)
            goto raw;
        if (MODE != FIXED) {
            if (j % 2)
                out[25 + j / 2] |= k << 4;
            else
                out[25 + j / 2] = k;
        }
        for (int i = 0; i < 4; i++) {
            if (MODE == RICE) {
                for (unsigned a = z[i] >> k; a; a--)
                    put(&w, 0, 1);
                put(&w, 1, 1);
            }
            put(&w, z[i] & ((1u << k) - 1), k);
        }
    }
    if (w.bits)
        *w.p++ = w.acc;
    if (w.p - out < 88)
        return w.p - out;
raw:
    for (int i = 0; i < 88; i++)
        out[i] = src[i];
    return 88;
}
#ifndef MCU
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
typedef struct {
    const B *data;
    unsigned bits, limit;
} Reader;
static unsigned get(Reader *r, unsigned n) {
    unsigned v = 0;
    assert(r->bits + n <= r->limit);
    for (unsigned i = 0; i < n; i++, r->bits++)
        v |= ((r->data[r->bits / 8] >> (r->bits % 8)) & 1u) << i;
    return v;
}
static void decode(const B *in, unsigned len, U *record) {
    if (len == 88) {
        memcpy(record, in, 88);
        return;
    }
    memcpy(record, in, 24);
    assert(in[24] == MODE);
    Reader r = {in, MODE == FIXED ? 200 : 232, len * 8};
    U *x = record + 4;
    for (int j = 0; j < 8; j++) {
        unsigned k = MODE == FIXED ? (j < 4 ? 10 : 6) : ((in[25 + j / 2] >> (4 * (j % 2))) & 15);
        for (int i = 1; i <= 4; i++) {
            unsigned q = 0;
            if (MODE == RICE)
                while (!get(&r, 1))
                    q++;
            unsigned z = (q << k) | get(&r, k);
            x[i * 8 + j] = (base(x, j, i) + ((z >> 1) ^ -(z & 1u))) & (j >= 6 ? 8191 : 65535);
        }
    }
    assert((r.bits + 7) / 8 == len);
}
int main(void) {
    U x[44], y[44];
    B out[104];
    while (fread(x, 1, 88, stdin) == 88) {
        unsigned n = encode(x, out);
        decode(out, n, y);
        assert(!memcmp(x, y, 88));
        putchar(n);
        fwrite(out, 1, n, stdout);
    }
}
#endif
