#pragma once

#include <algorithm>

// Page-local row geometry shared by home drawing and touch hit testing.
struct HomeMenuPage {
  int firstIndex;
  int visibleCount;
  int capacity;
  int rowHeight;
  int rowStep;
  int topOffset;

  static HomeMenuPage paged(int count, int selectedIndex, int height, int rowHeight, int rowStep, int topOffset = 0) {
    const int available = height - topOffset;
    if (count <= 0 || rowHeight <= 0 || rowStep <= 0 || available < rowHeight) {
      return {0, 0, 0, rowHeight, rowStep, topOffset};
    }
    const int capacity = std::max(1, available / rowStep);
    const int selected = std::clamp(selectedIndex, 0, count - 1);
    const int first = (selected / capacity) * capacity;
    return {first, std::min(capacity, count - first), capacity, rowHeight, rowStep, topOffset};
  }

  int rowTop(int menuTop, int row = 0) const { return menuTop + topOffset + row * rowStep; }

  int indexForRow(int row) const { return row >= 0 && row < visibleCount ? firstIndex + row : -1; }
};
