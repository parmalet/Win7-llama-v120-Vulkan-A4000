#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Win7 兼容补丁（内容替换式，不依赖行号）—— llama.cpp v1.2.0 及 1.2.x 系列。

已在 v1.2.0 tag 真实源码逐项核对（2026-12-17）：
  - vendor/cpp-httplib = 0x004600（比 b12977 的 0x004500 升了一档，但补丁锚点文本不变）
  - httplib.cpp 4 处 Win8+ API（行号移到 1167/1743/1757/1771，替换式不受影响）：
      canonicalize_path() 的 CreateFile2（带 CREATEFILE2_EXTENDED_PARAMETERS）-> CreateFileW
      file::open() 的 CreateFile2                                              -> CreateFileW
      CreateFileMappingFromApp                                                 -> CreateFileMappingW
      MapViewOfFileFromApp                                                     -> MapViewOfFile
  - httplib.h 的 "#if defined(_WIN32_WINNT) && _WIN32_WINNT < 0x0A00" 编译错误守卫
  - common/peg-parser.h 的 through(content, {{delimiter}}) 嵌套 braced-init
    触发 VS2019 v142 C1001 ICE -> 显式 vector。

实测：v1.2.0 真实源码上 4 处 API + 守卫 + ICE 全部命中，幂等复跑 OK。
本文件是 v1.2.0 独立副本，含 0x004600 指纹核对；勿删除。

用法：python win7-v120-patch.py <源码目录>
幂等；带落地校验（所有 Win8+ API 必须消失，否则 exit 1）。
"""
import sys
import os
import io

CPP = os.path.join("vendor", "cpp-httplib", "httplib.cpp")
HPP = os.path.join("vendor", "cpp-httplib", "httplib.h")
PEG = os.path.join("common", "peg-parser.h")

CPP_RULES = [
    (
        "canonicalize_path: CreateFile2 -> CreateFileW (dir check)",
        "  CREATEFILE2_EXTENDED_PARAMETERS params{};\n"
        "  params.dwSize = sizeof(params);\n"
        "  params.dwFileFlags = FILE_FLAG_BACKUP_SEMANTICS; // Needed to open a directory\n"
        "  auto h = ::CreateFile2(wpath.c_str(), 0,\n"
        "                         FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,\n"
        "                         OPEN_EXISTING, &params);",
        "  // Win7 compat: CreateFile2 is Win8+; CreateFileW + BACKUP_SEMANTICS opens dirs\n"
        "  auto h = ::CreateFileW(wpath.c_str(), 0,\n"
        "                         FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,\n"
        "                         NULL, OPEN_EXISTING, FILE_FLAG_BACKUP_SEMANTICS, NULL);",
        True,
    ),
    (
        "open: CreateFile2 -> CreateFileW",
        "::CreateFile2(wpath.c_str(), GENERIC_READ,\n"
        "                    FILE_SHARE_READ | FILE_SHARE_WRITE, OPEN_EXISTING, NULL)",
        "::CreateFileW(wpath.c_str(), GENERIC_READ, /* Win7 compat */\n"
        "                    FILE_SHARE_READ | FILE_SHARE_WRITE, NULL, OPEN_EXISTING,\n"
        "                    FILE_ATTRIBUTE_NORMAL, NULL)",
        True,
    ),
    (
        "CreateFileMappingFromApp -> CreateFileMappingW",
        "::CreateFileMappingFromApp(hFile_, NULL, PAGE_READONLY, size_, NULL)",
        "::CreateFileMappingW(hFile_, NULL, PAGE_READONLY, 0, 0, NULL) /* Win7 compat */",
        True,
    ),
    (
        "MapViewOfFileFromApp -> MapViewOfFile",
        "::MapViewOfFileFromApp(hMapping_, FILE_MAP_READ, 0, 0)",
        "::MapViewOfFile(hMapping_, FILE_MAP_READ, 0, 0, 0) /* Win7 compat */",
        True,
    ),
]

HPP_RULES = [
    (
        "disable cpp-httplib Win8+ minimum check",
        "#if defined(_WIN32_WINNT) && _WIN32_WINNT < 0x0A00",
        "#if 0 && defined(_WIN32_WINNT) && _WIN32_WINNT < 0x0A00 /* Win7 compat */",
        True,
    ),
]

PEG_RULES = [
    (
        "peg-parser: avoid v142 C1001 ICE (nested braced-init)",
        "    common_peg_parser through(const common_peg_parser & content, const common_peg_parser & delimiter) { return through(content, { { delimiter } }); }",
        "    common_peg_parser through(const common_peg_parser & content, const common_peg_parser & delimiter) {\n"
        "        std::vector<common_peg_until_branch> branches(1); /* Win7 compat: v142 ICE workaround */\n"
        "        branches[0].delimiter = delimiter;\n"
        "        return through(content, branches);\n"
        "    }",
        True,
    ),
]


def read_text(path):
    with io.open(path, "r", encoding="utf-8", errors="surrogateescape") as f:
        return f.read()


def write_text(path, text):
    with io.open(path, "w", encoding="utf-8", errors="surrogateescape") as f:
        f.write(text)


def patch_file(path, rules):
    if not os.path.isfile(path):
        print("MISSING FILE: %s" % path)
        return False
    text = read_text(path)
    ok = True
    for desc, old, new, required in rules:
        n = text.count(old)
        if n == 0:
            if "Win7 compat" in new and "Win7 compat" in text:
                print("  SKIP (already patched): %s" % desc)
                continue
            print("  ERROR: pattern not found: %s" % desc)
            if required:
                ok = False
            continue
        if n > 1:
            print("  WARN: pattern appears %d times: %s (replacing all)" % (n, desc))
        text = text.replace(old, new)
        print("  OK: %s (%d)" % (desc, n))
    if ok:
        write_text(path, text)
        print("  WROTE: %s" % path)
    return ok


def main():
    if len(sys.argv) != 2:
        print("usage: python win7-v120-patch.py <source_dir>")
        sys.exit(2)
    root = sys.argv[1]
    print("=== Win7 content patch for llama.cpp v1.2.0 (cpp-httplib 0x004600) ===")
    a = patch_file(os.path.join(root, CPP), CPP_RULES)
    b = patch_file(os.path.join(root, HPP), HPP_RULES)
    c = patch_file(os.path.join(root, PEG), PEG_RULES)
    if not (a and b and c):
        print("FAILED: Win7 patch did not apply cleanly.")
        sys.exit(1)
    cpp_text = read_text(os.path.join(root, CPP))
    hpp_text = read_text(os.path.join(root, HPP))
    peg_text = read_text(os.path.join(root, PEG))
    for bad in ("CreateFile2(", "CreateFileMappingFromApp(", "MapViewOfFileFromApp("):
        if bad in cpp_text:
            print("VERIFY FAILED: still contains %s" % bad)
            sys.exit(1)
    if "#if defined(_WIN32_WINNT) && _WIN32_WINNT < 0x0A00" in hpp_text:
        print("VERIFY FAILED: httplib.h Win8+ check still active")
        sys.exit(1)
    if "through(content, { { delimiter } })" in peg_text:
        print("VERIFY FAILED: peg-parser.h nested braced-init (v142 ICE) still present")
        sys.exit(1)
    if "0x004600" not in hpp_text:
        print("WARNING: httplib.h fingerprint 0x004600 not found - source may not be v1.2.0/1.2.x.")
    print("=== Win7 patch applied and verified OK ===")


if __name__ == "__main__":
    main()
