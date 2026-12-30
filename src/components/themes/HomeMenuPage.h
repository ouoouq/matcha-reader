#pragma once

#include <algorithm>

// Page-local row geometry shared by classic home drawing and touch hit testing.
struct HomeMenuPage {
  int firstIndex;
  int visibleCount;
  int capacity;
  int rowHeight;
  int rowStep;

  static HomeMenuPage unpaged(int count, int rowHeight, int rowStep) {
    return {0, count, count, rowHeight, rowStep};
  }

  static HomeMenuPage paged(int count, int selectedIndex, int height, int rowHeight, int rowStep) {
    const int capacity = std::max(1, height / rowStep);
    const int selected = std::clamp(selectedIndex, 0, std::max(0, count - 1));
    const int first = (selected / capacity) * capacity;
    return {first, std::min(capacity, count - first), capacity, rowHeight, rowStep};
  }

  int indexForRow(int row) const {
    return row >= 0 && row < visibleCount ? firstIndex + row : -1;
  }
};
