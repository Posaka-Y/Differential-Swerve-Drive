// Offline codec experiment. Each input record has a fixed size for its stream.
#include <algorithm>
#include <array>
#include <cassert>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <vector>
using B = uint8_t;
using namespace std;
extern "C" {
int LZ4_sizeofState();
int LZ4_compress_fast_extState(void *, const char *, char *, int, int, int);
int LZ4_decompress_safe(const char *, char *, int, int);
}
enum Method { raw, delta, bitpack, xorvar, mask, rle, rice, lz4, hybrid, mixed };
constexpr Method method = Method(METHOD);
constexpr bool history = method != raw && method != lz4;
constexpr int sizes[] = {200, 128, 75, 75, 75, 19, 19, 19, 19, 59, 59, 59};
struct State {
    B prev[history ? 806 : 1]{};
    int count[history ? 12 : 1]{};
    B *base(int id) {
        int off = 0;
        for (int i = 0; i < id; i++)
            off += sizes[i];
        return prev + off;
    }
};
static_assert(200 + 128 + 225 + 76 + 177 == 806);
struct Record {
    int id;
    B data[200];
};
struct Frame {
    int n;
    B data[216];
};
alignas(8) static B workspace[method == lz4 ? 16416 : 1];
// Low bits first. Buffer the next byte and never shift signed operands.
struct Bits {
    B *data;
    unsigned pos = 0, acc = 0, left = 0;
    void put(unsigned v, unsigned n) {
        acc |= v << left;
        left += n;
        while (left >= 8) {
            data[pos++] = B(acc);
            acc >>= 8;
            left -= 8;
        }
    }
    unsigned get(unsigned n) {
        while (left < n) {
            acc |= unsigned(data[pos++]) << left;
            left += 8;
        }
        unsigned v = acc & ((1u << n) - 1);
        acc >>= n;
        left -= n;
        return v;
    }
    unsigned finish() {
        if (left)
            data[pos++] = B(acc);
        return pos;
    }
};
unsigned word(const B *p, int n) { return p[0] + (n > 1 ? 256u * p[1] : 0); }
unsigned zig(unsigned d) { return ((d << 1) & 65535) ^ ((d & 32768) ? 65535 : 0); }
unsigned unzig(unsigned z) { return (z >> 1) ^ (0u - (z & 1)); }
int index_of(int i, int n) {
    // Four motor channels: put successive values of one channel together.
    if (n != 59 || i < 19)
        return i;
    int j = (i - 19) / 2;
    return 19 + 2 * (j / 5 + 4 * (j % 5));
}
int offset(int j, int n) { return n % 2 && j >= 11 ? index_of(j, n) : j; }
int step(int j, int n) { return n % 2 && j == 10 ? 1 : 2; }
unsigned predictor(const B *p, const B *x, int n, int i) {
    if (n == 59 && i >= 19)
        return i >= 27 ? word(x + i - 8, 2) : 0;
    return word(p + i, n - i);
}
int encode(const Record &r, State &s, B *out) {
    int n = sizes[r.id];
    auto x = r.data;
    B *p = nullptr;
    bool key = method == raw;
    if constexpr (history) {
        p = s.base(r.id);
        key = s.count[r.id]++ % 20 == 0;
    }
    int len = n;
    if (!key) {
        if constexpr (method == lz4) {
            len = LZ4_compress_fast_extState(workspace, (const char *)x, (char *)out, n, n, 1);
            if (!len)
                len = n;
        } else if constexpr (method == rle) {
            len = 0;
            for (int i = 0; i < n && len < n;) {
                int j = i + 1;
                while (j < n && (x[j] == p[j]) == (x[i] == p[i]) && j - i < 127)
                    j++;
                bool same = x[i] == p[i];
                out[len++] = (same ? 128 : 0) | (j - i);
                if (!same) {
                    if (len + j - i >= n) {
                        len = n;
                        break;
                    }
                    memcpy(out + len, x + i, j - i);
                    len += j - i;
                }
                i = j;
            }
        } else if constexpr (method == mask || method == hybrid || method == mixed) {
            len = (n + 7) / 8;
            memset(out, 0, len);
            for (int i = 0; i < n && len < n; i++) {
                B v = x[i] ^ p[i];
                if (method == hybrid || (method == mixed && n == 59)) {
                    int k = i < 11 && n % 2 ? 0 : (n % 2 ? 11 : 0);
                    int a = k + ((i - k) & ~1);
                    unsigned d = (n % 2 && a == 10)
                                     ? B(x[a] - p[a])
                                     : zig(word(x + a, n - a) - predictor(p, x, n, a));
                    v = B(d >> (8 * (i - a)));
                }
                if (v) {
                    out[i / 8] |= 1 << (i % 8);
                    out[len++] = v;
                }
            }
        } else {
            Bits b{out};
            for (int j = 0; j < n;) {
                if (b.pos >= unsigned(n)) {
                    len = n;
                    break;
                }
                unsigned z[4], width = 0;
                int m = 0;
                while (j < n && m < 4) {
                    int i = offset(j, n), w = step(j, n);
                    unsigned a = word(x + i, w), base = w == 1 ? p[i] : predictor(p, x, n, i);
                    z[m] = method == xorvar ? a ^ base : zig(a - base);
                    width = max(width, z[m]);
                    m++;
                    j += w;
                }
                if constexpr (method == bitpack) {
                    unsigned k = width ? 32 - __builtin_clz(width) : 0;
                    b.put(k, 5);
                    for (int i = 0; i < m; i++)
                        b.put(z[i], k);
                } else if constexpr (method == rice) {
                    unsigned best = 1000000, k = 0;
                    for (unsigned a = 0; a < 16; a++) {
                        unsigned cost = m * (1 + a);
                        for (int i = 0; i < m; i++)
                            cost += z[i] >> a;
                        if (cost < best) {
                            best = cost;
                            k = a;
                        }
                    }
                    b.put(k, 4);
                    for (int i = 0; i < m; i++) {
                        for (unsigned q = z[i] >> k; q; q--)
                            b.put(0, 1);
                        b.put(1, 1);
                        b.put(z[i] & ((1u << k) - 1), k);
                    }
                } else {
                    for (int i = 0; i < m; i++) {
                        unsigned v = z[i];
                        while (v >= 128) {
                            b.put((v & 127) | 128, 8);
                            v >>= 7;
                        }
                        b.put(v, 8);
                    }
                }
                if (j == n)
                    len = b.finish();
            }
        }
    }
    if (len >= n) {
        memcpy(out, x, n);
        len = n;
    }
    if constexpr (history)
        memcpy(p, x, n);
    return len;
}
// Trusted in-process frames only, never a device parser.
void decode(int id, Frame &f, State &s, B *x) {
    int n = sizes[id];
    B *in = f.data;
    B *p = nullptr;
    if constexpr (history)
        p = s.base(id);
    if (f.n == n)
        memcpy(x, in, n);
    else if constexpr (method == lz4) {
        int got = LZ4_decompress_safe((char *)in, (char *)x, f.n, n);
        assert(got == n);
    } else if constexpr (method == rle) {
        int k = 0;
        for (int i = 0; i < n;) {
            int v = in[k++], a = v & 127;
            memcpy(x + i, v & 128 ? p + i : in + k, a);
            if (!(v & 128))
                k += a;
            i += a;
        }
    } else if constexpr (method == mask || method == hybrid || method == mixed) {
        int k = (n + 7) / 8;
        for (int i = 0; i < n; i++) {
            B v = in[i / 8] & (1 << (i % 8)) ? in[k++] : 0;
            if (method == mask || (method == mixed && n != 59))
                x[i] = p[i] ^ v;
            else
                x[i] = v;
        }
        if (method == hybrid || (method == mixed && n == 59)) {
            for (int i = 0; i < n; i += step(i, n)) {
                int w = step(i, n);
                unsigned a = w == 1 ? p[i] + x[i] : unzig(word(x + i, w)) + predictor(p, x, n, i);
                x[i] = B(a);
                if (w == 2)
                    x[i + 1] = B(a >> 8);
            }
        }
    } else {
        Bits b{in};
        for (int j = 0; j < n;) {
            unsigned k = method == bitpack ? b.get(5) : method == rice ? b.get(4) : 0;
            for (int m = 0; m < 4 && j < n; m++) {
                unsigned z = 0;
                if constexpr (method == bitpack)
                    z = b.get(k);
                else if constexpr (method == rice) {
                    while (!b.get(1))
                        z++;
                    z = (z << k) | b.get(k);
                } else {
                    unsigned v, t = 0;
                    do {
                        v = b.get(8);
                        z |= (v & 127) << t;
                        t += 7;
                    } while (v & 128);
                }
                int i = offset(j, n), w = step(j, n);
                unsigned base = w == 1 ? p[i] : predictor(p, x, n, i);
                unsigned a = method == xorvar ? base ^ z : base + unzig(z);
                x[i] = B(a);
                if (w == 2)
                    x[i + 1] = B(a >> 8);
                j += w;
            }
        }
    }
    if constexpr (history)
        memcpy(p, x, n);
}
template <class F> double timing(F run, int n) {
    vector<double> t;
    for (int j = 0; j < 11; j++) {
        auto a = chrono::steady_clock::now();
        run();
        t.push_back(chrono::duration<double, nano>(chrono::steady_clock::now() - a).count() / n);
    }
    sort(t.begin(), t.end());
    return t[5];
}
int main() {
    if constexpr (method == lz4)
        assert(LZ4_sizeofState() <= int(sizeof workspace));
    vector<Record> rows;
    int id;
    while ((id = getchar()) != EOF) {
        assert(id < 12);
        Record r{};
        r.id = id;
        assert(fread(r.data, 1, sizes[id], stdin) == size_t(sizes[id]));
        rows.push_back(r);
    }
    assert(!rows.empty());
    vector<Frame> frames(rows.size());
    vector<Record> output(rows.size());
    auto enc = timing(
        [&] {
            State s;
            for (size_t i = 0; i < rows.size(); i++)
                frames[i].n = encode(rows[i], s, frames[i].data);
        },
        rows.size());
    auto dec = timing(
        [&] {
            State s;
            for (size_t i = 0; i < rows.size(); i++)
                decode(rows[i].id, frames[i], s, output[i].data);
        },
        rows.size());
    State recovery;
    int seq[12]{};
    printf("%.2f %.2f %zu\n", enc, dec,
           (history ? sizeof(State) : 0) + (method == lz4 ? LZ4_sizeofState() : 0));
    for (size_t i = 0; i < rows.size(); i++) {
        assert(!memcmp(rows[i].data, output[i].data, sizes[rows[i].id]));
        int stream = rows[i].id;
        if constexpr (history) {
            if (seq[stream]++ % 20 == 0) {
                assert(frames[i].n == sizes[stream]);
                memset(recovery.base(stream), 0x55, sizes[stream]);
            }
            B scratch[200];
            decode(stream, frames[i], recovery, scratch);
            assert(!memcmp(rows[i].data, scratch, sizes[stream]));
        }
        putchar(frames[i].n);
    }
}
