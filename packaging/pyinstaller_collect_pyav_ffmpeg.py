# -*- coding: utf-8 -*-
"""PyInstaller：收集 PyAV 依赖的 FFmpeg DLL（Windows）。

pip 版 PyAV 多在 site-packages 旁有 av.libs；Conda 常见只有 av 包本体，
FFmpeg 在 %CONDA_PREFIX%\\Library\\bin。仅 collect_all(\"av\") 不会带上这些 DLL，
会导致打包后 import av 报 DLL load failed (_core)。
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Iterable


def _existing_names(existing_binaries: list) -> set[str]:
    names: set[str] = set()
    for item in existing_binaries:
        try:
            names.add(Path(item[0]).name.lower())
        except Exception:
            continue
    return names


def _ffmpeg_libs_dirs_from_pyav_pkg(pkg: Path) -> list[Path]:
    found: list[Path] = []
    for candidate in (
        pkg.parent / "av.libs",
        pkg / ".libs",
        pkg.parent / "pyav.libs",
    ):
        if candidate.is_dir() and any(candidate.glob("*.dll")):
            found.append(candidate)
    if not found:
        site = pkg.parent
        try:
            for p in sorted(site.glob("*.libs")):
                if not p.is_dir():
                    continue
                if any(p.glob("avcodec*.dll")) or any(p.glob("avutil*.dll")):
                    found.append(p)
        except OSError:
            pass
    return found


def _conda_library_bin_dlls(prefix: Path) -> Iterable[Path]:
    lb = prefix / "Library" / "bin"
    if not lb.is_dir():
        return ()
    patterns = (
        "avcodec-*.dll",
        "avutil-*.dll",
        "avformat-*.dll",
        "avfilter-*.dll",
        "avdevice-*.dll",
        "swresample-*.dll",
        "swscale-*.dll",
        "postproc-*.dll",
    )
    out: list[Path] = []
    seen: set[str] = set()
    for pat in patterns:
        for p in sorted(lb.glob(pat)):
            if not p.is_file():
                continue
            low = p.name.lower()
            if low in seen:
                continue
            seen.add(low)
            out.append(p)
    return out


def collect_pyav_ffmpeg_binaries(existing_binaries: list) -> list[tuple[str, str]]:
    """
    返回 Analysis(binaries=...) 用的 (源路径, 打包内相对目录) 列表。
    统一放进 av.libs，与 pip 轮子布局一致，且 win_runtime 会注册 * .libs 目录。
    """
    if sys.platform != "win32":
        return []

    names = _existing_names(existing_binaries)
    out: list[tuple[str, str]] = []
    dest_dir = "av.libs"

    def add_one(src: Path) -> None:
        if not src.is_file():
            return
        low = src.name.lower()
        if low in names:
            return
        names.add(low)
        out.append((str(src.resolve()), dest_dir))

    libs_dirs: list[Path] = []
    try:
        import av

        pkg = Path(av.__file__).resolve().parent
        libs_dirs = _ffmpeg_libs_dirs_from_pyav_pkg(pkg)
    except Exception:
        pass

    for libs in libs_dirs:
        for p in sorted(libs.rglob("*.dll")):
            add_one(p)

    if not out:
        for p in _conda_library_bin_dlls(Path(sys.prefix).resolve()):
            add_one(p)

    if not out:
        try:
            import av  # noqa: F401
        except Exception:
            pass
        else:
            print(
                "[PyInstaller] 警告: 未收集到 PyAV/FFmpeg DLL（av.libs 与 Conda Library\\bin 均未命中）。"
                " 打包后 ASR 可能无法 import av；请确认 pip 安装 av（含 av.libs）或在 Conda 环境中安装 ffmpeg。"
            )

    return out
