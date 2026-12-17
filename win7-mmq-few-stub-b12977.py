#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
方案 C：把 b12977（v1.1.1）的 mmq-few.cu 外层守卫改成 `#if 0`，
强制走文件末尾 stub（should_use_mmq_few 恒返回 false）。

原因：CUDA 11.4.3 的 nvcc + MSVC v142 编译 mmq-few.cu 里新增的
NVFP4 / cp.async / MMA constexpr 链（static constexpr __host__ __device__ +
static_assert）会报 "expression must have a constant value"（11.8 才修）。
改 #if 0 后：
  - 文件仍参与编译 -> 两个带 ids 的导出函数仍有定义 -> 链接不断；
  - constexpr 段被预处理跳过 -> 11.4.3 编译通过；
  - 调用点经 should_use_mmq_few 恒 false 自动回落 MMVQ/MMQ 常规路径；
  - few-row 仅优化 batch 2-24，本地单请求 (-np 1) 用不到，性能零损失。

锚点（已在 b12977 真实源码核对）：
  - 外层守卫仅 1 处、第 11 行 "#if !defined(GGML_USE_MUSA)"
  - stub 文案 "few-row MMQ is not supported on MUSA"

用法：python win7-mmq-few-stub-b12977.py <llama.cpp-src-dir>
幂等、带 stub 完整性自检。
"""
import sys
from pathlib import Path

OLD = "#if !defined(GGML_USE_MUSA)"
MARKER = "#if 0  /* scheme-C-stub: nvcc11.4 constexpr workaround (Win7 2026-12) */"
STUB_SIGN = "few-row MMQ is not supported on MUSA"
STUB_RET_FALSE = "return false;"


def fail(msg, code=1):
    print("[mmq-few-stub-b12977] FAIL: " + msg)
    sys.exit(code)


def self_check(txt):
    if STUB_SIGN not in txt:
        fail("stub branch marker not found: '%s' (wrong source layout?)" % STUB_SIGN, 5)
    # b12977 有两个 ggml_cuda_should_use_mmq_few 定义：
    #   主分支 (#if !defined MUSA 内) 是完整判定；#else 分支是 stub（return false）。
    # 从 stub marker（"not supported on MUSA"）之后定位，确保检查的是 #else 分支那个。
    m = txt.find(STUB_SIGN)
    idx = txt.find("bool ggml_cuda_should_use_mmq_few", m)
    if idx < 0:
        fail("stub ggml_cuda_should_use_mmq_few definition not found after marker", 6)
    if STUB_RET_FALSE not in txt[idx:idx + 500]:
        fail("stub should_use_mmq_few does not return false", 7)
    print("[mmq-few-stub-b12977] SELF-CHECK OK: stub branch present, should_use_mmq_few -> false.")


def main():
    if len(sys.argv) < 2:
        fail("usage: win7-mmq-few-stub-b12977.py <llama.cpp-src-dir>", 2)
    root = Path(sys.argv[1])
    target = root / "ggml" / "src" / "ggml-cuda" / "mmq-few.cu"
    if not target.is_file():
        fail("mmq-few.cu not found: %s" % target, 3)

    raw = target.read_text(encoding="utf-8")
    lines = raw.splitlines(keepends=True)

    if any(MARKER in ln for ln in lines):
        print("[mmq-few-stub-b12977] ALREADY PATCHED (idempotent).")
        self_check(raw)
        return

    hits = [i for i, ln in enumerate(lines) if ln.strip() == OLD]
    if len(hits) != 1:
        fail("expected exactly 1 outer guard line '%s', found %d at %s"
             % (OLD, len(hits), [h + 1 for h in hits]), 4)

    i = hits[0]
    eol = "\r\n" if lines[i].endswith("\r\n") else "\n"
    indent = lines[i][:len(lines[i]) - len(lines[i].lstrip())]
    lines[i] = "%s%s%s" % (indent, MARKER, eol)
    target.write_text("".join(lines), encoding="utf-8", newline="")
    print("[mmq-few-stub-b12977] PATCHED line %d: outer guard -> #if 0." % (i + 1))
    self_check(target.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
