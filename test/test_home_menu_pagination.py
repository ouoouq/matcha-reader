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

themes = ROOT / "src/components/themes"


def layout_source(path, theme):
    source = (themes / path).read_text()
    drawing = source.split(f"void {theme}::drawButtonMenu(", 1)[1].split("\n}", 1)[0]
    assert "getHomeMenuPage(renderer, rect, buttonCount, selectedIndex)" in drawing
    assert "page.rowTop(rect.y, row)" in drawing and "page.indexForRow(row)" in drawing
    return f"HomeMenuPage {theme}::getHomeMenuPage(" + source.split(
        f"HomeMenuPage {theme}::getHomeMenuPage(", 1
    )[1].split("\n}", 1)[0] + "\n}\n"


layouts = (
    layout_source("BaseTheme.cpp", "BaseTheme")
    + layout_source("lyra/LyraTheme.cpp", "LyraTheme")
    + layout_source("roundedraff/RoundedRaffTheme.cpp", "RoundedRaffTheme")
)

harness = r'''
#include <atomic>
#include <cassert>
#include <cstdint>
#include <vector>
#include "src/components/themes/HomeMenuPage.h"
struct Rect { int x, y, width, height; };
constexpr int UI_12_FONT_ID = 12;
constexpr int mainMenuIconSize = 32;
constexpr int kSelectableRowGap = 6;
struct GfxRenderer {
  int height = 300;
  int getScreenHeight() const { return height; }
  int getLineHeight(int) const { return 20; }
};
struct Metrics { int menuRowHeight, menuSpacing, verticalSpacing; };
struct BaseMetrics { static constexpr Metrics values{45, 8, 10}; };
struct LyraMetrics { static constexpr Metrics values{64, 8, 10}; };
struct BaseTheme {
  HomeMenuPage getHomeMenuPage(const GfxRenderer&, Rect, int, int) const;
};
struct LyraTheme {
  HomeMenuPage getHomeMenuPage(const GfxRenderer&, Rect, int, int) const;
};
struct RoundedRaffTheme {
  int getMenuRowHeight(const GfxRenderer& r) const { return r.getLineHeight(UI_12_FONT_ID) + 20; }
  HomeMenuPage getHomeMenuPage(const GfxRenderer&, Rect, int, int) const;
};
''' + layouts + r'''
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
  enum Kind { Rounded, Classic, Lyra } kind = Rounded;
  HomeMenuPage getHomeMenuPage(const GfxRenderer& r, Rect rect, int count, int selected) {
    switch (kind) {
      case Classic: return BaseTheme{}.getHomeMenuPage(r, rect, count, selected);
      case Lyra: return LyraTheme{}.getHomeMenuPage(r, rect, count, selected);
      default: return RoundedRaffTheme{}.getHomeMenuPage(r, rect, count, selected);
    }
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
  h.touch(243); assert(h.activated == 2);
  h.renderedMenuSelected = 3;
  h.touch(151, true); assert(h.activated == -1);
  h.touch(151); assert(h.activated == 3);
  h.touch(197); assert(h.activated == 4);
  h.touch(243); assert(h.activated == 5);
  // Pending selection from input must not override the displayed page.
  h.selectorIndex = 0;
  h.touch(151); assert(h.activated == 3);
  h.renderedMenuSelected = 6;
  h.touch(151); assert(h.activated == 6);
  h.touch(197); assert(h.activated == -1); // blank row
  h.touch(192); assert(h.activated == -1); // gap
  h.touch(301); assert(h.activated == -1); // below menu
  h.metrics.homeContinueReadingInMenu = false;
  h.renderedMenuCount = 6;
  h.renderedMenuSelected = 3;
  h.touch(151); assert(h.activated == 4); // cover selection offset
  h.recentBooks.clear();
  h.touch(151); assert(h.activated == 3);
  // Classic rows start 10px below the menu, with a 45px row and 8px gap.
  GUI.kind = Theme::Classic;
  h.renderedMenuSelected = 0;
  h.touch(159); assert(h.activated == -1);
  h.touch(160); assert(h.activated == 0);
  h.touch(204); assert(h.activated == 0);
  h.touch(205); assert(h.activated == -1);
  h.touch(213); assert(h.activated == 1);
  h.renderedMenuSelected = 2;
  h.touch(160); assert(h.activated == 2);
  h.touch(213); assert(h.activated == 3);
  h.recentBooks = {1, 2, 3};
  h.renderedMenuSelected = 5;
  h.touch(213); assert(h.activated == 8);
  // Lyra (including Lyra 3 Covers) uses compressed rows. With only 150px
  // we can fit four 37px pitches, each with a 33px row.
  GUI.kind = Theme::Lyra;
  h.renderedMenuSelected = 0;
  h.touch(150); assert(h.activated == 3);
  h.touch(182); assert(h.activated == 3);
  h.touch(183); assert(h.activated == -1);
  h.touch(187); assert(h.activated == 4);
  h.touch(261); assert(h.activated == 6);
  h.renderedMenuSelected = 4;
  h.touch(150); assert(h.activated == 7);
  h.touch(187); assert(h.activated == 8);
  h.touch(224); assert(h.activated == -1);
  // A roomier Lyra layout keeps all 6 rows with the original compressed pitch.
  h.renderer.height = 450;
  h.touch(200); assert(h.activated == 4);
  h.touch(400); assert(h.activated == 8);
  h.renderer.height = 650;
  h.touch(222); assert(h.activated == 4);
  h.touch(214); assert(h.activated == -1);
  h.renderer.height = 180;
  h.touch(150); assert(h.activated == -1);
  // Validate row boundaries for all layouts and screen heights, including
  // empty/short menus, no room, and selected indices on the last page.
  for (auto kind : {Theme::Rounded, Theme::Classic, Theme::Lyra}) {
    GUI.kind = kind;
    for (int count = 0; count <= 8; ++count) {
      for (int height = 0; height <= 500; height += 5) {
        for (int selected = 0; selected < std::max(1, count); ++selected) {
          const auto page = GUI.getHomeMenuPage(h.renderer, Rect{0, 150, 200, height}, count, selected);
          if (page.visibleCount == 0) continue;
          assert(page.capacity > 0 && page.rowHeight > 0 && page.rowStep >= page.rowHeight);
          assert(page.firstIndex <= selected && selected < page.firstIndex + page.visibleCount);
          assert(page.firstIndex + page.visibleCount <= count);
          assert(page.rowTop(150, page.visibleCount - 1) + page.rowHeight <= 150 + height);
          h.renderer.height = 150 + height;
          h.renderedMenuCount = count;
          h.renderedMenuSelected = selected;
          for (int row = 0; row < page.visibleCount; ++row) {
            const int expected = page.indexForRow(row) + 3;
            h.touch(page.rowTop(150, row)); assert(h.activated == expected);
            h.touch(page.rowTop(150, row) + page.rowHeight - 1); assert(h.activated == expected);
          }
        }
      }
    }
  }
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
