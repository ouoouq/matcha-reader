#pragma once

#include <functional>
#include <string>

class Activity;
class OptionPopup;
class GfxRenderer;
class MappedInputManager;

void showReadingEditor(OptionPopup& popup, Activity& host, GfxRenderer& renderer, MappedInputManager& input,
                       const std::string& path, const std::string& title, const std::string& author,
                       std::function<void()> beforeKeyboard, std::function<void(bool)> afterKeyboard);
