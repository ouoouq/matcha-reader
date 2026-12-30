#pragma once
#include <cstdio>
#include <filesystem>
#include <string>

class HalFile {
  FILE* file = nullptr;
  friend class HalStorage;
 public:
  ~HalFile() { close(); }
  bool close() {
    if (!file) return true;
    const bool ok = std::fclose(file) == 0;
    file = nullptr;
    return ok;
  }
  size_t size() {
    const long pos = std::ftell(file);
    std::fseek(file, 0, SEEK_END);
    const long len = std::ftell(file);
    std::fseek(file, pos, SEEK_SET);
    return len;
  }
  bool seekSet(size_t offset) { return std::fseek(file, offset, SEEK_SET) == 0; }
  int read(void* buffer, size_t count) { return std::fread(buffer, 1, count, file); }
  size_t write(const void* buffer, size_t count) { return std::fwrite(buffer, 1, count, file); }
};
class HalStorage {
 public:
  static std::string local(const std::string& path) { return "." + path; }
  bool exists(const char* path) { return std::filesystem::exists(local(path)); }
  bool openFileForRead(const char*, const std::string& path, HalFile& file) {
    file.close();
    file.file = std::fopen(local(path).c_str(), "rb");
    return file.file;
  }
  bool openFileForWrite(const char*, const std::string& path, HalFile& file) {
    file.close();
    file.file = std::fopen(local(path).c_str(), "wb");
    return file.file;
  }
  bool ensureDirectoryExists(const char* path) {
    std::error_code ec;
    std::filesystem::create_directories(local(path), ec);
    return !ec;
  }
  bool remove(const char* path) { return std::filesystem::remove(local(path)); }
  bool replaceFile(const char* temp, const char* path) {
    std::error_code ec;
    std::filesystem::rename(local(temp), local(path), ec);
    return !ec;
  }
  bool recoverWrittenFile(const char* path) {
    if (exists(path)) return true;
    return replaceFile((std::string(path) + ".bak").c_str(), path);
  }
};
inline HalStorage Storage;
