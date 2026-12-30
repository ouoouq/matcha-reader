#include "JapaneseReading.h"

#include <Utf8.h>

#include <algorithm>
#include <cstdio>
#include <cstring>

#include "LibraryFormat.h"
#include "LibraryText.h"

namespace library {
namespace {
constexpr char READING_PATH[] = "/dictionaries/jp/ime-reading.bin";
constexpr char KANA_PATH[] = "/dictionaries/jp/ime-kana.bin";
constexpr char CACHE_DIR[] = "/.crosspoint/japanese-readings";
constexpr char MANUAL_DIR[] = "/.crosspoint/japanese-overrides";
constexpr size_t WORD_BYTES = 48;
constexpr size_t MAX_VALUES = 8;
constexpr uint64_t INFERENCE_VERSION = 3;
constexpr unsigned MAX_PROBES = 96;
#pragma pack(push, 1)
struct Header {
  char magic[4];
  uint32_t count;
  uint64_t generation;
};
struct Entry {
  char key[WORD_BYTES];
  uint32_t offset;
  uint16_t length;
};
#pragma pack(pop)
static_assert(sizeof(Header) == 16 && sizeof(Entry) == 54);

bool isHan(uint32_t cp) {
  return cp == 0x3005 || (cp >= 0x3400 && cp <= 0x9FFF) ||
         (cp >= 0xF900 && cp <= 0xFAFF) || (cp >= 0x20000 && cp <= 0x323AF);
}

// Cover fallback titles omit the extension; indexed fallback titles retain it.
// Canonicalize these for cache and correction identity without changing visible titles.
std::string_view readingText(ReadingField field, std::string_view text) {
  if (field != ReadingField::Title) return text;
  const auto dot = text.find_last_of('.');
  if (dot == std::string_view::npos || dot == 0) return text;
  auto extension = text.substr(dot);
  static constexpr std::string_view extensions[] = {".epub", ".txt", ".md", ".xtc", ".xtch", ".matcha"};
  for (const auto known : extensions) {
    if (extension.size() != known.size()) continue;
    if (std::equal(extension.begin(), extension.end(), known.begin(), [](char a, char b) {
          return (a >= 'A' && a <= 'Z' ? a + ('a' - 'A') : a) == b;
        })) return text.substr(0, dot);
  }
  return text;
}

std::string filePath(const char* dir, uint64_t hash, ReadingField field, std::string_view text) {
  char name[56];
  snprintf(name, sizeof(name), "/%02x/%016llx-%c-%016llx", static_cast<unsigned>(hash & 0xFF), static_cast<unsigned long long>(hash),
           field == ReadingField::Author ? 'a' : 't',
           static_cast<unsigned long long>(clixPathHash(text.data(), text.size())));
  return std::string(dir) + name;
}

bool readCached(const std::string& path, uint64_t version, std::string& result) {
  HalFile f;
  if (!Storage.exists(path.c_str()) || !Storage.openFileForRead("JPY", path, f)) return false;
  uint64_t stored = 0;
  const size_t size = f.size();
  if (size <= sizeof(stored) || size >= sizeof(stored) + READING_KEY_BYTES ||
      f.read(&stored, sizeof(stored)) != sizeof(stored) || stored != version) return false;
  result.resize(size - sizeof(stored));
  if (f.read(result.data(), result.size()) != static_cast<int>(result.size()) ||
      result.find('\0') != std::string::npos) return false;
  return true;
}

bool writeCached(const std::string& path, uint64_t version, std::string_view value) {
  if (!Storage.ensureDirectoryExists(path.substr(0, path.find_last_of('/')).c_str())) return false;
  const std::string temp = path + ".tmp";
  HalFile f;
  if (!Storage.openFileForWrite("JPY", temp, f)) return false;
  bool ok = f.write(&version, sizeof(version)) == sizeof(version) &&
            f.write(value.data(), value.size()) == value.size();
  ok = f.close() && ok;
  if (ok) ok = Storage.replaceFile(temp.c_str(), path.c_str());
  if (!ok) Storage.remove(temp.c_str());
  return ok;
}
}  // namespace

JapaneseLexicon::JapaneseLexicon(const char* path) {
  if (!Storage.exists(path) || !Storage.openFileForRead("JPY", path, file)) return;
  Header h{};
  const size_t bytes = file.size();
  if (bytes > UINT32_MAX || file.read(&h, sizeof(h)) != sizeof(h) ||
      memcmp(h.magic, "JPD1", 4) != 0 || h.count == 0 || h.generation == 0 ||
      bytes < sizeof(h) || h.count > (bytes - sizeof(h)) / sizeof(Entry)) {
    file.close();
    return;
  }
  count = h.count;
  generation = h.generation;
  dataStart = sizeof(h) + count * sizeof(Entry);
  fileBytes = bytes;
}

std::vector<std::string> JapaneseLexicon::lookup(std::string_view key, size_t limit) {
  std::vector<std::string> values;
  if (!count || key.empty() || key.size() >= WORD_BYTES || limit == 0) return values;
  uint32_t lo = 0, hi = count;
  Entry e{};
  while (lo < hi) {
    const uint32_t mid = lo + (hi - lo) / 2;
    if (!file.seekSet(sizeof(Header) + mid * sizeof(Entry)) || file.read(&e, sizeof(e)) != sizeof(e))
      return values;
    const auto* end = static_cast<const char*>(memchr(e.key, 0, sizeof(e.key)));
    if (!end) return values;
    const int cmp = std::string_view(e.key, end - e.key).compare(key);
    if (cmp < 0) lo = mid + 1;
    else if (cmp > 0) hi = mid;
    else {
      if (e.length == 0 || e.length > MAX_VALUES * WORD_BYTES || e.offset > fileBytes - dataStart ||
          e.length > fileBytes - dataStart - e.offset || !file.seekSet(dataStart + e.offset)) return values;
      values.reserve(std::min(limit, MAX_VALUES));
      std::string value;
      value.reserve(WORD_BYTES);
      char buffer[WORD_BYTES];
      for (size_t pos = 0; pos < e.length;) {
        const size_t length = std::min(sizeof(buffer), static_cast<size_t>(e.length) - pos);
        if (file.read(buffer, length) != static_cast<int>(length)) {
          values.clear();
          return values;
        }
        pos += length;
        for (size_t i = 0; i < length; ++i) {
          const char byte = buffer[i];
          if (byte == '\n') {
            if (!value.empty()) values.push_back(value);
            if (values.size() >= std::min(limit, MAX_VALUES)) return values;
            value.clear();
          } else if (byte == 0 || value.size() >= WORD_BYTES - 1) {
            values.clear();
            return values;
          } else {
            value.push_back(byte);
          }
        }
      }
      if (!value.empty()) values.clear();
      return values;
    }
  }
  return values;
}

bool hasKanji(std::string_view text) {
  for (size_t i = 0; i < text.size();) {
    if (isHan(utf8DecodeAt(text, i))) return true;
  }
  return false;
}

void copyReadingKey(char* dest, std::string_view reading) {
  const size_t length = std::min(reading.size(), READING_KEY_BYTES - 1);
  memcpy(dest, reading.data(), length);
  const size_t complete = utf8SafeTruncateBuffer(dest, length);
  dest[complete] = 0;
}

JapaneseReading::JapaneseReading()
    : lexicon(READING_PATH), hasManual(Storage.exists(MANUAL_DIR)), hasCache(Storage.exists(CACHE_DIR)) {}

std::string JapaneseReading::infer(std::string_view text) {
  std::string out;
  out.reserve(text.size());
  // Longest dictionary word first; keep unrecognised characters, never invent
  // pronunciations. Kana between known words is preserved.
  unsigned probes = 0;
  for (size_t i = 0; i < text.size();) {
    if (probes >= MAX_PROBES) { out.append(text.substr(i)); break; }
    size_t end = i;
    size_t firstEnd = i;
    bool han = false;
    while (end < text.size()) {
      size_t next = end;
      const uint32_t cp = utf8DecodeAt(text, next);
      if (firstEnd == i) firstEnd = next;
      if (next - i >= WORD_BYTES || (!isHan(cp) && !(cp >= 0x3041 && cp <= 0x30FF))) break;
      han = han || isHan(cp);
      end = next;
    }
    bool matched = false;
    if (han) {
      while (end > i && probes < MAX_PROBES) {
        const auto part = text.substr(i, end - i);
        if (hasKanji(part)) {
          ++probes;
          const auto candidates = lexicon.lookup(part, 1);
          if (!candidates.empty()) {
            out += candidates.front();
            i = end;
            matched = true;
            break;
          }
        }
        do { --end; } while (end > i && (static_cast<unsigned char>(text[end]) & 0xC0) == 0x80);
      }
    }
    if (!matched) {
      out.append(text.substr(i, firstEnd - i));
      i = firstEnd;
    }
  }
  return fold(out);
}

std::string JapaneseReading::reading(uint64_t hash, ReadingField field, std::string_view text, bool prepare) {
  text = readingText(field, text);
  std::string result;
  if (hasManual) {
    const std::string path = filePath(MANUAL_DIR, hash, field, text);
    if (Storage.exists((path + ".bak").c_str())) Storage.recoverWrittenFile(path.c_str());
    if (readCached(path, 1, result)) return result;
  }
  if (text.empty() || !lexicon.available() || !hasKanji(text)) return fold(text);
  const std::string path = filePath(CACHE_DIR, hash, field, text);
  const uint64_t version = lexicon.version() ^ INFERENCE_VERSION;
  if (hasCache && readCached(path, version, result)) return result;
  if (!prepare) return fold(text);
  result = infer(text);
  if (result.empty()) return fold(text);
  if (!hasCache) hasCache = Storage.ensureDirectoryExists(CACHE_DIR);
  if (hasCache && result.size() < READING_KEY_BYTES) writeCached(path, version, result);
  return result;
}

bool JapaneseReading::setManual(uint64_t hash, ReadingField field, std::string_view text, std::string_view value) {
  const std::string path = filePath(MANUAL_DIR, hash, field, readingText(field, text));
  if (value.empty()) {
    const std::string backup = path + ".bak";
    if (Storage.exists(backup.c_str()) && !Storage.remove(backup.c_str())) return false;
    return !Storage.exists(path.c_str()) || Storage.remove(path.c_str());
  }
  const std::string normalized = fold(romajiToKana(value));
  return !normalized.empty() && !hasKanji(normalized) && normalized.size() < READING_KEY_BYTES &&
         Storage.ensureDirectoryExists(MANUAL_DIR) && writeCached(path, 1, normalized);
}

std::vector<std::string> kanjiCandidates(std::string_view input) {
  const std::string kana = fold(romajiToKana(input));
  JapaneseLexicon dict(KANA_PATH);
  auto candidates = dict.lookup(kana, MAX_VALUES);
  if (!kana.empty() && std::find(candidates.begin(), candidates.end(), kana) == candidates.end())
    candidates.push_back(kana);
  return candidates;
}
}  // namespace library
