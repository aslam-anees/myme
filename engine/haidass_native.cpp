#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <memory>
#include <vector>
#ifdef _WIN32
#define HD_EXPORT __declspec(dllexport)
#else
#define HD_EXPORT
#endif
#ifdef __aarch64__
#include <arm_neon.h>
#endif
static float bf(uint16_t x) {
  uint32_t u = uint32_t(x) << 16;
  float f;
  memcpy(&f, &u, 4);
  return f;
}
static float rnd(float x) {
  uint32_t u;
  memcpy(&u, &x, 4);
  u += 0x7fff + ((u >> 16) & 1);
  u &= 0xffff0000;
  memcpy(&x, &u, 4);
  return x;
}
static float dot(const uint16_t *w, const float *x, int n) {
#ifdef __aarch64__
  float32x4_t a = vdupq_n_f32(0), b = a, c = a, d = a;
  for (int i = 0; i < n; i += 16) {
#define LOAD(k)                                                                \
  vreinterpretq_f32_u32(vshlq_n_u32(vmovl_u16(vld1_u16(w + i + k)), 16))
    a = vfmaq_f32(a, LOAD(0), vld1q_f32(x + i));
    b = vfmaq_f32(b, LOAD(4), vld1q_f32(x + i + 4));
    c = vfmaq_f32(c, LOAD(8), vld1q_f32(x + i + 8));
    d = vfmaq_f32(d, LOAD(12), vld1q_f32(x + i + 12));
  }
  return vaddvq_f32(vaddq_f32(vaddq_f32(a, b), vaddq_f32(c, d)));
#else
  float s = 0;
  for (int i = 0; i < n; i++)
    s += bf(w[i]) * x[i];
  return s;
#endif
}
static void lin(const uint16_t *w, const float *x, float *y, int m, int n) {
  for (int i = 0; i < m; i++)
    y[i] = rnd(dot(w + i * n, x, n));
}
static void norm(const float *x, const uint16_t *w, float *y, int n) {
  float s = 0;
  for (int i = 0; i < n; i++)
    s += x[i] * x[i];
  s = 1 / std::sqrt(s / n + 1e-5f);
  for (int i = 0; i < n; i++)
    y[i] = x[i] * s * bf(w[i]);
}
struct Layer {
  const uint16_t *in, *post, *canon, *kn, *on, *qn, *qkv, *mix, *gate, *gu,
      *down;
};
struct State {
  const Layer *l;
  const uint16_t *emb, *ng, *proj, *finalnorm;
  const int64_t *bk, *br, *tk, *tr;
  int pos = 0, cap;
  std::unique_ptr<uint16_t[]> keys, vals;
  std::vector<float> prev, prev2;
  State(const Layer *l, const uint16_t *e, const uint16_t *n, const uint16_t *p,
        const uint16_t *f, const int64_t *b, const int64_t *r, const int64_t *t,
        const int64_t *tr_, int cap_)
      : l(l), emb(e), ng(n), proj(p), finalnorm(f), bk(b), br(r), tk(t),
        tr(tr_), cap(cap_), keys(new uint16_t[size_t(31) * cap * 512]),
        vals(new uint16_t[size_t(31) * cap * 512]), prev(31 * 1536),
        prev2(31 * 1536) {}
};
extern "C" HD_EXPORT void *hd_new(const Layer *l, const uint16_t *e,
                                  const uint16_t *n, const uint16_t *p,
                                  const uint16_t *f, const int64_t *b,
                                  const int64_t *r, const int64_t *t,
                                  const int64_t *tr, int cap) {
  try {
    return new State(l, e, n, p, f, b, r, t, tr, cap);
  } catch (const std::bad_alloc &) {
    return nullptr;
  }
}
// Only called while generation is paused, between complete token steps.
// KV and convolution state are independent of the read-only weight mapping.
extern "C" HD_EXPORT void hd_bind(State *s, const Layer *l, const uint16_t *e,
    const uint16_t *n, const uint16_t *p, const uint16_t *f,
    const int64_t *b, const int64_t *r, const int64_t *t, const int64_t *tr) {
  s->l = l;
  s->emb = e;
  s->ng = n;
  s->proj = p;
  s->finalnorm = f;
  s->bk = b;
  s->br = r;
  s->tk = t;
  s->tr = tr;
}
extern "C" HD_EXPORT void hd_free(void *s) { delete (State *)s; }
extern "C" HD_EXPORT void hd_reset(void *s) { ((State *)s)->pos = 0; }
static int64_t lookup(const int64_t *k, const int64_t *r, int n, int64_t q) {
  auto p = std::lower_bound(k, k + n, q);
  return p != k + n && *p == q ? r[p - k] : 0;
}
// last two token IDs refer to the current document.
extern "C" HD_EXPORT int hd_step(void *ptr, int tok, int last, int before,
                                 int logits) {
  State &s = *(State *)ptr;
  if (!s.l || s.pos >= s.cap || tok < 0 || tok >= 36864)
    return -1;
  float h[512], x[512], qkv[1536], raw[1536], vf[512], o[512], out[512],
      gu[3328], act[1664], gate[8];
  for (int i = 0; i < 512; i++)
    h[i] = bf(s.emb[tok * 512 + i]);
  // All attention heads share one rotary position for this token.
  float cosine[16], sine[16];
  for (int j = 0; j < 16; j++) {
    float angle = s.pos * (1.f / std::pow(10000.f, float(j) / 16));
    cosine[j] = std::cos(angle);
    sine[j] = std::sin(angle);
  }
  std::vector<float> scores(s.pos + 1);
  for (int layer = 0; layer < 31; layer++) {
    if (layer == 2) {
      int64_t row =
          last < 0 ? 0
                   : lookup(s.bk, s.br, 210938, int64_t(last) * 36864 + tok);
      if (before >= 0 && last >= 0) {
        int64_t t = lookup(s.tk, s.tr, 23437,
                           (int64_t(before) * 36864 + last) * 36864 + tok);
        if (t)
          row = t;
      }
      if (row < 0 || row >= 234376)
        return -1;
      float v[64];
      for (int j = 0; j < 64; j++)
        v[j] = bf(s.ng[row * 64 + j]);
      // Ngram projection uses BF16 input and output.
      lin(s.proj, v, out, 512, 64);
      for (int j = 0; j < 512; j++)
        h[j] += out[j];
    }
    const Layer &l = s.l[layer];
    norm(h, l.in, x, 512);
    for (int j = 0; j < 512; j++)
      x[j] = rnd(x[j]);
    lin(l.qkv, x, raw, 1536, 512);
    lin(l.gate, x, gate, 8, 512);
    float *p = s.prev.data() + layer * 1536,
          *p2 = s.prev2.data() + layer * 1536;
    for (int j = 0; j < 1536; j++) {
      float z = raw[j] + raw[j] * bf(l.canon[3 * j]);
      if (s.pos > 0)
        z += p[j] * bf(l.canon[3 * j + 1]);
      if (s.pos > 1)
        z += p2[j] * bf(l.canon[3 * j + 2]);
      qkv[j] = z;
    }
    memcpy(p2, p, 1536 * 4);
    memcpy(p, raw, 1536 * 4);
    for (int head = 0; head < 8; head++) {
      for (int typ = 0; typ < 2; typ++) {
        float *z = qkv + typ * 512 + head * 64;
        norm(z, typ ? l.kn : l.qn, out, 64);
        for (int j = 0; j < 64; j++)
          z[j] = rnd(out[j]);
        for (int j = 0; j < 16; j++) {
          float a = z[j], b = z[j + 16];
          z[j] = rnd(a * cosine[j] - b * sine[j]);
          z[j + 16] = rnd(b * cosine[j] + a * sine[j]);
        }
      }
    }
    for (int j = 0; j < 512; j++) {
      float v = rnd(qkv[1024 + j]);
      if (layer == 0)
        vf[j] = v;
      else
        v = rnd(bf(l.mix[0]) * v + bf(l.mix[1]) * vf[j]);
      qkv[1024 + j] = v;
    }
    uint16_t *key = s.keys.get() + size_t(layer) * s.cap * 512,
             *val = s.vals.get() + size_t(layer) * s.cap * 512;
    for (int j = 0; j < 512; j++) {
      uint32_t a, b;
      memcpy(&a, qkv + 512 + j, 4);
      memcpy(&b, qkv + 1024 + j, 4);
      key[s.pos * 512 + j] = a >> 16;
      val[s.pos * 512 + j] = b >> 16;
    }

    for (int head = 0; head < 8; head++) {
      float mx = -1e30f;
      for (int t = 0; t <= s.pos; t++) {
        float z = 0;
        for (int j = 0; j < 64; j++)
          z += qkv[head * 64 + j] * bf(key[t * 512 + head * 64 + j]);
        scores[t] = z * 0.125f;
        mx = std::max(mx, scores[t]);
      }
      float sum = 0;
      for (float &z : scores) {
        z = std::exp(z - mx);
        sum += z;
      }
      float g = rnd(1 / (1 + std::exp(-gate[head])));
      for (int j = 0; j < 64; j++) {
        float z = 0;
        for (int t = 0; t <= s.pos; t++)
          z += scores[t] / sum * bf(val[t * 512 + head * 64 + j]);
        o[head * 64 + j] = rnd(rnd(z) * g);
      }
    }
    lin(l.on, o, out, 512, 512);
    for (int j = 0; j < 512; j++)
      h[j] += out[j];
    norm(h, l.post, x, 512);
    for (float &z : x)
      z = rnd(z);
    lin(l.gu, x, gu, 3328, 512);
    for (int j = 0; j < 1664; j++)
      act[j] = rnd((gu[j] / (1 + std::exp(-gu[j]))) * gu[1664 + j]);
    lin(l.down, act, out, 512, 1664);
    for (int j = 0; j < 512; j++)
      h[j] += out[j];
  }
  s.pos++;
  if (!logits)
    return 0;
  norm(h, s.finalnorm, x, 512);
  float best = -1e30f;
  int id = 0;
  // 1 requests full decoding. For evidence selection score only valid digits.
  if (logits < 1 || logits > 5)
    return -1;
  const int first = logits == 1 ? 0 : 17;
  const int end = logits == 1 ? 36864 : first + logits;
  for (int i = first; i < end; i++) {
    float z = dot(s.emb + size_t(i) * 512, x, 512);
    if (z > best) {
      best = z;
      id = i;
    }
  }
  return id;
}
