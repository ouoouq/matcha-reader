"""Compile the real XTC thumbnail generator and parser with an in-memory SD card."""
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
STORAGE = r"""
#pragma once
#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <map>
#include <string>
#include <vector>
class HalFile {
 public:
  static inline size_t failReadAt = SIZE_MAX;
  std::vector<uint8_t>* data = nullptr;
  size_t pos = 0;
  uint64_t fileSize64() const { return data ? data->size() : 0; }
  bool seek64(uint64_t p) { if (!data || p > data->size()) return false; pos = p; return true; }
  bool seek(uint64_t p) { return seek64(p); }
  int read(void* dst, size_t len) {
    if (!data) return 0;
    if (pos >= failReadAt) return -1;
    len = std::min(len, data->size() - pos);
    std::memcpy(dst, data->data() + pos, len);
    pos += len;
    return static_cast<int>(len);
  }
  size_t write(const uint8_t* src, size_t len) {
    if (!data) return 0;
    data->insert(data->end(), src, src + len);
    return len;
  }
  bool isOpen() const { return data != nullptr; }
  bool close() { data = nullptr; pos = 0; return true; }
};
struct Card {
  std::map<std::string, std::vector<uint8_t>> files;
  bool exists(const char* path) const { return files.count(path) != 0; }
  bool mkdir(const char*) { return true; }
  bool removeDir(const char*) { return true; }
  bool remove(const char* path) { return files.erase(path) != 0; }
  bool openFileForRead(const char*, const std::string& path, HalFile& file) {
    auto it = files.find(path); if (it == files.end()) return false;
    file.data = &it->second; file.pos = 0; return true;
  }
  bool openFileForWrite(const char*, const std::string& path, HalFile& file) {
    file.data = &files[path]; file.data->clear(); file.pos = 0; return true;
  }
};
inline Card Storage;
"""
FS = r"""
#pragma once
#include <HalStorage.h>
namespace FsHelpers {
inline bool hasContent(const char*, const std::string& path) {
  auto it = Storage.files.find(path);
  return it != Storage.files.end() && !it->second.empty();
}
inline bool hasCurrentThumbBmp(const char*, const std::string& path, uint16_t format) {
  auto it = Storage.files.find(path);
  if (it == Storage.files.end() || it->second.size() < 62) return false;
  const auto& b = it->second;
  uint32_t size = b[2] | b[3] << 8 | b[4] << 16 | uint32_t(b[5]) << 24;
  return b[0] == 'B' && b[1] == 'M' && (b[6] | b[7]<<8) == format && b.size() >= size;
}
}
"""
MAIN = r"""
#include <Xtc.h>
#include <Bitmap.h>
#include <cassert>
#include <cmath>
#include <iostream>

using namespace xtc;
template<class Pixel> void makeBook(const std::string& path, uint16_t w, uint16_t h, bool two, Pixel pixel) {
  XtcHeader header{};
  header.magic = two ? XTCH_MAGIC : XTC_MAGIC;
  header.versionMajor = 1;
  header.pageCount = 1;
  header.pageTableOffset = sizeof(header);
  header.dataOffset = sizeof(header) + sizeof(PageTableEntry);
  XtgPageHeader page{};
  page.magic = two ? XTH_MAGIC : XTG_MAGIC; page.width = w; page.height = h;
  const size_t stride = two ? (h + 7) / 8 : (w + 7) / 8;
  const size_t plane = stride * (two ? w : h);
  page.dataSize = plane * (two ? 2 : 1);
  PageTableEntry entry{header.dataOffset, uint32_t(sizeof(page) + page.dataSize), w, h};
  std::vector<uint8_t> b(header.dataOffset + sizeof(page) + page.dataSize, 0);
  std::memcpy(b.data(), &header, sizeof(header));
  std::memcpy(b.data()+header.pageTableOffset, &entry, sizeof(entry));
  std::memcpy(b.data()+header.dataOffset, &page, sizeof(page));
  uint8_t* data = b.data()+header.dataOffset+sizeof(page);
  for (unsigned y=0; y<h; ++y) for(unsigned x=0; x<w; ++x) {
    unsigned level=pixel(x,y);
    if (two) {
      size_t i=(w-1-x)*stride+y/8;
      if (level&2) data[i] |= 1u<<(7-y%8);
      if (level&1) data[plane+i] |= 1u<<(7-y%8);
    } else if(level) data[y*stride+x/8] |= 1u<<(7-x%8);
  }
  Storage.files[path]=std::move(b);
}
struct Thumb {
  const std::vector<uint8_t>& bytes;
  BmpHeader h{};
  explicit Thumb(const std::vector<uint8_t>& b):bytes(b) {
    assert(b.size() >= sizeof(h));
    std::memcpy(&h,b.data(),sizeof(h));
    assert(h.fileHeader.bfType == 0x4d42);
    assert(h.fileHeader.bfReserved1 == Xtc::THUMB_FORMAT);
    assert(h.infoHeader.biBitCount == 1);
    assert(h.fileHeader.bfSize == b.size());
    assert(h.infoHeader.biHeight < 0);
  }
  double white(int x0,int y0,int x1,int y1) const {
    unsigned n=0;
    size_t stride=(h.infoHeader.biWidth+31)/32*4;
    for(int y=y0;y<y1;++y) for(int x=x0;x<x1;++x)
      n += (bytes[h.fileHeader.bfOffBits+y*stride+x/8]>>(7-x%8))&1;
    return double(n)/((x1-x0)*(y1-y0));
  }
};
int main(){
  // Width crosses many streaming blocks; odd height exercises per-column padding.
  makeBook("/gray.xtch",528,793,true,[](unsigned x,unsigned y){
    constexpr unsigned levels[]{3,1,2,0};
    return y<396 ? levels[x/132] : levels[3-x/132];
  });
  Xtc gray("/gray.xtch","/cache"); assert(gray.load());
  const int h=216, w=h*2/3;
  auto path=gray.getThumbBmpPath(h);
  // An older cached thumbnail must be replaced even though it is a complete BMP.
  auto& old=Storage.files[path];
  BmpHeader oldHeader; createBmpHeader(&oldHeader,w,h,BmpRowOrder::TopDown);
  old.resize(oldHeader.fileHeader.bfSize,255);
  std::memcpy(old.data(),&oldHeader,sizeof(oldHeader));
  assert(gray.generateThumbBmp(h));
  Thumb result(Storage.files.at(path));
  assert(result.h.infoHeader.biWidth == w && -result.h.infoHeader.biHeight == h);
  for(int strip=0;strip<4;++strip){
    double top=result.white(strip*36+4,8,strip*36+32,100);
    double bottom=result.white(strip*36+4,116,strip*36+32,208);
    double expected=strip/3.0;
    assert(std::abs(top-expected)<0.06 && std::abs(bottom-(1-expected))<0.06);
    std::cout << "tone " << strip << ": " << top << " / " << bottom << "\n";
  }
  auto original=Storage.files.at(path);
  assert(gray.generateThumbBmp(h)); assert(Storage.files.at(path)==original);
  int calls=0;
  assert(!gray.generateThumbBmp(180,[](void* ctx){return ++*static_cast<int*>(ctx)>10;},&calls));
  assert(!Storage.exists(gray.getThumbBmpPath(180).c_str()));

  makeBook("/mono.xtc",528,792,false,[](unsigned x,unsigned y){
    return x<264 ? (x+y)%2 : 1;
  });
  Xtc mono("/mono.xtc","/cache"); assert(mono.load()); assert(mono.generateThumbBmp(h));
  Thumb m(Storage.files.at(mono.getThumbBmpPath(h)));
  assert(std::abs(m.white(5,8,65,208)-0.5)<0.06);
  assert(m.white(80,8,139,208)>0.98);
  // A small page is enlarged to the exact requested cover box, not copied unscaled.
  makeBook("/small.xtch",8,12,true,[](unsigned,unsigned){return 1;});
  Xtc small("/small.xtch","/cache"); assert(small.load()); assert(small.generateThumbBmp(90));
  Thumb sm(Storage.files.at(small.getThumbBmpPath(90)));
  assert(sm.h.infoHeader.biWidth==60 && sm.h.infoHeader.biHeight==-90);
  assert(std::abs(sm.white(0,0,60,90)-1.0/3)<0.06);
  // A negative SD read from the second (nonzero-offset) plane must abort
  // without invoking the callback with an impossible byte count.
  constexpr size_t payloadOffset = sizeof(XtcHeader) + sizeof(PageTableEntry) + sizeof(XtgPageHeader);
  constexpr size_t planeSize = 528 * ((793 + 7) / 8);
  HalFile::failReadAt = payloadOffset + planeSize;
  bool called = false;
  assert(gray.loadPageStreaming(0,[&](const uint8_t*,size_t,size_t){called=true;},
        4096,nullptr,nullptr,planeSize,64) == XtcError::READ_ERROR);
  assert(!called);
  assert(!gray.generateThumbBmp(182));
  assert(!Storage.exists(gray.getThumbBmpPath(182).c_str()));
  HalFile::failReadAt = SIZE_MAX;
  Storage.files["/gray.xtch"].resize(Storage.files["/gray.xtch"].size()-100);
  Xtc damaged("/gray.xtch","/other"); assert(damaged.load());
  assert(!damaged.generateThumbBmp(h));
  assert(!Storage.exists(damaged.getThumbBmpPath(h).c_str()));
}
"""

with tempfile.TemporaryDirectory() as td:
    tmp = Path(td)
    (tmp / "freertos").mkdir()
    (tmp / "HalStorage.h").write_text(STORAGE)
    (tmp / "FsHelpers.h").write_text(FS)
    (tmp / "Logging.h").write_text("#pragma once\n#define LOG_ERR(...) ((void)0)\n#define LOG_DBG(...) ((void)0)\n#define LOG_INF(...) ((void)0)\n")
    (tmp / "freertos/FreeRTOS.h").write_text("#pragma once\n")
    (tmp / "freertos/task.h").write_text("#pragma once\ninline void vTaskDelay(int) {}\n")
    (tmp / "main.cpp").write_text(MAIN)
    exe = tmp / "test"
    subprocess.run(
        ["g++", "-std=c++23", "-O2", "-I", str(tmp),
         "-I", str(ROOT / "lib/Xtc"), "-I", str(ROOT / "lib/GfxRenderer"),
         "-I", str(ROOT / "lib/Memory"),
         str(tmp / "main.cpp"), str(ROOT / "lib/Xtc/Xtc.cpp"),
         str(ROOT / "lib/Xtc/Xtc/XtcParser.cpp"), str(ROOT / "lib/GfxRenderer/BitmapHelpers.cpp"),
         "-o", str(exe)], check=True
    )
    subprocess.run([str(exe)], check=True)
print("XTC cover thumbnail checks passed")
