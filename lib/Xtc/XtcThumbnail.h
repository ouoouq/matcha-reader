#pragma once

#include <algorithm>
#include <cstdint>

namespace xtc {

struct ThumbnailSpan {
  uint32_t begin;
  uint32_t end;
};

// Center-crop to the cover box, then partition the source into nonempty pixel spans.
struct ThumbnailGeometry {
  uint32_t sourceX;
  uint32_t sourceY;
  uint32_t sourceWidth;
  uint32_t sourceHeight;
  uint32_t width;
  uint32_t height;

  ThumbnailGeometry(uint32_t sw, uint32_t sh, uint32_t w, uint32_t h)
      : sourceX(0), sourceY(0), sourceWidth(sw), sourceHeight(sh), width(w), height(h) {
    if (sw * h > sh * w) {
      sourceWidth = std::max<uint32_t>(1u, sh * w / h);
      sourceX = (sw - sourceWidth) / 2;
    } else {
      sourceHeight = std::max<uint32_t>(1u, sw * h / w);
      sourceY = (sh - sourceHeight) / 2;
    }
  }

  static ThumbnailSpan span(uint32_t start, uint32_t length, uint32_t dest, uint32_t destLength) {
    const auto begin = start + dest * length / destLength;
    return {begin, std::max(begin + 1, start + (dest + 1) * length / destLength)};
  }

  ThumbnailSpan x(uint32_t dest) const { return span(sourceX, sourceWidth, dest, width); }
  ThumbnailSpan y(uint32_t dest) const { return span(sourceY, sourceHeight, dest, height); }
};

// XTH planes store blackness weights of 85 and 170, respectively.
constexpr uint8_t xthGray(uint8_t plane1, uint8_t plane2, uint32_t y) {
  const uint8_t mask = 1u << (7 - y % 8);
  return 255 - ((plane1 & mask) ? 85 : 0) - ((plane2 & mask) ? 170 : 0);
}

}  // namespace xtc
