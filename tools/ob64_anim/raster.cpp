#include <algorithm>
#include <cmath>
#include <cstdint>
#include <vector>

#if defined(_WIN32)
#define OB64_EXPORT extern "C" __declspec(dllexport)
#else
#define OB64_EXPORT extern "C" __attribute__((visibility("default")))
#endif

// Orthographic z-buffered dual-layer software rasterizer.
// Positions: screen x, screen y, depth increasing toward camera.
// Layer 0 (part == 0) renders into body; non-zero layers render into equip and
// are clipped wherever the body z-buffer is in front of the equipment z-buffer.
OB64_EXPORT void plates(
    int W,
    int H,
    int N,
    const float* p,
    const int* face,
    const float* uv,
    const float* shade,
    const unsigned char* part,
    int T,
    const unsigned char* tex,
    int tw,
    int th,
    unsigned char* body,
    unsigned char* equip) {
  (void)N;
  std::vector<float> db(static_cast<size_t>(W) * H, -1e20f);
  std::vector<float> ds(static_cast<size_t>(W) * H, -1e20f);

  for (int t = 0; t < T; ++t) {
    const int a = face[t * 3];
    const int b = face[t * 3 + 1];
    const int c = face[t * 3 + 2];
    const float* A = p + 3 * a;
    const float* B = p + 3 * b;
    const float* C = p + 3 * c;
    const float u = B[0] - A[0];
    const float v = B[1] - A[1];
    const float x = C[0] - A[0];
    const float y = C[1] - A[1];
    const float det = u * y - v * x;
    if (std::abs(det) < 1e-7f) {
      continue;
    }

    const bool is_equip = part[t] != 0;
    auto& depth = is_equip ? ds : db;
    unsigned char* rgba = is_equip ? equip : body;

    const int l = std::max(0, static_cast<int>(std::ceil(std::min({A[0], B[0], C[0]}) - 0.5f)));
    const int r = std::min(W - 1, static_cast<int>(std::floor(std::max({A[0], B[0], C[0]}) - 0.5f)));
    const int top = std::max(0, static_cast<int>(std::ceil(std::min({A[1], B[1], C[1]}) - 0.5f)));
    const int bot = std::min(H - 1, static_cast<int>(std::floor(std::max({A[1], B[1], C[1]}) - 0.5f)));

    const float* V = uv + 6 * t;
    for (int j = top; j <= bot; ++j) {
      for (int i = l; i <= r; ++i) {
        const float dx = i + 0.5f - A[0];
        const float dy = j + 0.5f - A[1];
        const float h = (dx * y - dy * x) / det;
        const float k = (u * dy - v * dx) / det;
        const float g = 1.0f - h - k;
        if (std::min({h, k, g}) < -0.00001f) {
          continue;
        }
        const int off = j * W + i;
        const float z = g * A[2] + h * B[2] + k * C[2];
        if (z <= depth[off]) {
          continue;
        }
        depth[off] = z;

        const float U = g * V[0] + h * V[2] + k * V[4];
        const float F = g * V[1] + h * V[3] + k * V[5];
        const int tx = std::clamp(static_cast<int>(U * tw), 0, tw - 1);
        const int ty = std::clamp(static_cast<int>((1.0f - F) * th), 0, th - 1);
        const unsigned char* col = tex + (static_cast<size_t>(ty) * tw + tx) * 3;
        const float light = g * shade[a] + h * shade[b] + k * shade[c];
        for (int m = 0; m < 3; ++m) {
          rgba[4 * off + m] = static_cast<unsigned char>(std::clamp(static_cast<int>(col[m] * light + 0.5f), 0, 255));
        }
        rgba[4 * off + 3] = 255;
      }
    }
  }

  for (int i = 0; i < W * H; ++i) {
    if (ds[i] < db[i]) {
      reinterpret_cast<uint32_t*>(equip)[i] = 0;
    }
  }
}
