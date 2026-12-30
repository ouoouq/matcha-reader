"""Test production home-menu page geometry and rowTouch against host touch events."""
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
source = (ROOT / "src/MappedInputManager.cpp").read_text()
row_touch = "MappedInputManager::RowTouch MappedInputManager::rowTouch(" + source.split(
    "MappedInputManager::RowTouch MappedInputManager::rowTouch(", 1
)[1].split("MappedInputManager::RowTouch MappedInputManager::colTouch(", 1)[0]

home = (ROOT / "src/activities/home/HomeActivity.cpp").read_text()
input_block = "  const int displayedSelection = renderedMenuSelected.load();" + home.split(
    "  const int displayedSelection = renderedMenuSelected.load();", 1
)[1].split("\n  if (mappedInput.wasReleased(MappedInputManager::Button::Confirm))", 1)[0]
assert home.count("renderedMenuSelected.store(menuSelected);") == 2

harness = r'''
#include <atomic>
#include <cassert>
#include <cstdint>
#include <vector>
#include "src/components/themes/HomeMenuPage.h"
struct Rect { int x, y, width, height; };
struct GfxRenderer { int getScreenHeight() const { return 300; } };
struct MappedInputManager {
  enum class RowTouch { None, Down, Tap };
  int x = 50, y = 0;
  bool down = false;
  bool wasScreenTouchDown(int& xOut, int& yOut) const {
    xOut = x; yOut = y; return down;
  }
  bool wasScreenTapped(int& xOut, int& yOut) const {
    xOut = x; yOut = y; return !down;
  }
  RowTouch rowTouch(int&, int, int, int, int, int, int) const;
};
struct Theme {
  bool paged = true;
  HomeMenuPage getHomeMenuPage(const GfxRenderer&, Rect rect, int count, int selected) {
    return paged ? HomeMenuPage::paged(count, selected, rect.height, 40, 50)
                 : HomeMenuPage::unpaged(count, 40, 50);
  }
} GUI;
namespace haptic_feedback { void touchAction() {} }
''' + row_touch + r'''
struct Home {
  GfxRenderer renderer;
  MappedInputManager mappedInput;
  std::vector<int> recentBooks{1};
  struct { bool homeContinueReadingInMenu = true; int buttonHintsHeight = 0; } metrics;
  Rect content{0, 0, 200, 300};
  int menuTop = 150;
  int renderedMenuCount = 7;
  int selectorIndex = 0;
  int activated = -1;
  static constexpr int MENU_NOT_RENDERED = -2;
  std::atomic<int> renderedMenuSelected{MENU_NOT_RENDERED};
  void activateSelection() { activated = selectorIndex; }
  void touch(int y, bool down = false) {
    activated = -1;
    mappedInput.y = y;
    mappedInput.down = down;
''' + input_block + r'''
  }
};
int main() {
  // Seven items, three per page. Third page has only one row.
  Home h;
  h.touch(151);
  assert(h.activated == -1);
  h.renderedMenuSelected = 0;
  h.touch(151); assert(h.activated == 0);
  h.touch(251); assert(h.activated == 2);
  h.renderedMenuSelected = 3;
  h.touch(151, true); assert(h.activated == -1);
  h.touch(151); assert(h.activated == 3);
  h.touch(201); assert(h.activated == 4);
  h.touch(251); assert(h.activated == 5);
  // Pending selection from input must not override the displayed page.
  h.selectorIndex = 0;
  h.touch(151); assert(h.activated == 3);
  h.renderedMenuSelected = 6;
  h.touch(151); assert(h.activated == 6);
  h.touch(201); assert(h.activated == -1); // blank row
  h.touch(195); assert(h.activated == -1); // gap
  h.touch(301); assert(h.activated == -1); // below menu
  h.metrics.homeContinueReadingInMenu = false;
  h.renderedMenuCount = 6;
  h.renderedMenuSelected = 3;
  h.touch(151); assert(h.activated == 4); // cover selection offset
  h.recentBooks.clear();
  h.touch(151); assert(h.activated == 3);
  GUI.paged = false;
  h.touch(201); assert(h.activated == 1); // non-paged behavior unchanged
  auto empty = HomeMenuPage::paged(0, 0, 150, 40, 50);
  assert(empty.visibleCount == 0 && empty.indexForRow(0) == -1);
  auto first = HomeMenuPage::paged(7, -1, 150, 40, 50);
  assert(first.firstIndex == 0 && first.indexForRow(-1) == -1);
  auto last = HomeMenuPage::paged(7, 99, 150, 40, 50);
  assert(last.firstIndex == 6 && last.indexForRow(1) == -1);
}
'''
with tempfile.TemporaryDirectory() as tmp:
    source_path = Path(tmp) / "home_menu.cpp"
    executable = Path(tmp) / "home_menu"
    source_path.write_text(harness)
    subprocess.run(["g++", "-std=c++17", "-Wall", "-Wextra", "-Werror", "-I", str(ROOT),
                    str(source_path), "-o", str(executable)], check=True)
    subprocess.run([str(executable)], check=True)
print("Home menu pagination and touch regression passed")
