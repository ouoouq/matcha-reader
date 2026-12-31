#pragma once

#include <BoardConfig.h>
#include <HalDisplay.h>

namespace readerScreenRefresh {
// PICCO can retain a dark image when a reader page is replaced by a full-screen list.
// Use the complete waveform once on entry, then keep scrolling/selection fast.
// Other boards keep the existing image-page HALF scrub, if the caller requested it.
inline HalDisplay::RefreshMode takeMode(bool& firstPaint, const bool scrubOnEnter) {
  if (!firstPaint) return HalDisplay::FAST_REFRESH;
  firstPaint = false;
  if (BoardConfig::isPicco()) return HalDisplay::FULL_REFRESH;
  return scrubOnEnter ? HalDisplay::HALF_REFRESH : HalDisplay::FAST_REFRESH;
}
}  // namespace readerScreenRefresh
