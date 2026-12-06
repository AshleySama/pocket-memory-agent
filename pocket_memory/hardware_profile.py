# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0
"""Hardware topology detection and adaptive runtime sizing.

Balances two target environments automatically:
1. CPU-only office laptops (including hybrid P-core + E-core notebooks such as
   ThinkPad T14s i5-1245U): avoids oversubscribing slow E-cores, disables idle
   ORT thread spinning, and keeps desktop apps responsive.
2. High-performance desktops / workstations / GPU-equipped machines (GitHub
   open-source users): scales batch prefill threads across homogeneous big cores
   and automatically offloads GGUF layers when a GPU-enabled llama.cpp backend
   (CUDA / Metal / Vulkan) is installed, with safe fallback to CPU.
"""
from __future__ import annotations

import ctypes
from dataclasses import asdict, dataclass
import functools
import os
import sys

VALID_PERFORMANCE_MODES = ("auto", "eco", "balanced", "turbo")


@dataclass(frozen=True)
class CpuTopology:
    logical_cores: int
    physical_cores: int
    performance_cores: int
    efficiency_cores: int
    is_hybrid: bool


@dataclass(frozen=True)
class HardwareProfile:
    mode: str
    tier: str
    logical_cores: int
    physical_cores: int
    performance_cores: int
    efficiency_cores: int
    is_hybrid: bool
    gpu_offload_supported: bool
    llm_threads: int
    llm_threads_batch: int
    llm_n_batch: int
    llm_n_gpu_layers: int
    rerank_threads: int
    bge_threads: int
    ort_providers: tuple[str, ...]

    def as_dict(self) -> dict:
        data = asdict(self)
        data["ort_providers"] = list(self.ort_providers)
        return data


def _detect_windows_cpu_topology(logical: int) -> CpuTopology | None:
    if sys.platform != "win32":
        return None
    try:
        from ctypes import wintypes
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        relation_processor_core = 0
        length = wintypes.DWORD(0)
        kernel32.GetLogicalProcessorInformationEx(relation_processor_core, None, ctypes.byref(length))
        if length.value <= 0:
            return None
        buf = (ctypes.c_ubyte * length.value)()
        if not kernel32.GetLogicalProcessorInformationEx(relation_processor_core, buf, ctypes.byref(length)):
            return None
        offset = 0
        eff_list: list[int] = []
        while offset + 10 <= length.value:
            size = int.from_bytes(buf[offset + 4:offset + 8], "little")
            if size <= 0:
                break
            eff_class = int(buf[offset + 9])
            eff_list.append(eff_class)
            offset += size
        if not eff_list:
            return None
        max_eff = max(eff_list)
        min_eff = min(eff_list)
        is_hybrid = max_eff > min_eff
        p_cores = sum(1 for e in eff_list if e == max_eff)
        e_cores = len(eff_list) - p_cores
        return CpuTopology(
            logical_cores=logical,
            physical_cores=len(eff_list),
            performance_cores=p_cores,
            efficiency_cores=e_cores,
            is_hybrid=is_hybrid,
        )
    except Exception:
        return None


@functools.lru_cache(maxsize=1)
def detect_cpu_topology() -> CpuTopology:
    logical = max(1, os.cpu_count() or 4)
    win_topo = _detect_windows_cpu_topology(logical)
    if win_topo is not None:
        return win_topo
    # Fallback heuristic for Linux / macOS without external psutil dependency
    physical = max(1, logical // 2) if logical >= 4 else logical
    return CpuTopology(
        logical_cores=logical,
        physical_cores=physical,
        performance_cores=physical,
        efficiency_cores=0,
        is_hybrid=False,
    )


@functools.lru_cache(maxsize=1)
def detect_llama_gpu_support() -> bool:
    try:
        import llama_cpp
        fn = getattr(llama_cpp, "llama_supports_gpu_offload", None)
        return bool(fn()) if callable(fn) else False
    except Exception:
        return False


@functools.lru_cache(maxsize=1)
def detect_ort_providers() -> tuple[str, ...]:
    try:
        import onnxruntime as ort
        avail = list(ort.get_available_providers())
    except Exception:
        return ("CPUExecutionProvider",)
    preferred = []
    # Only prefer mature local GPU/NPU providers when explicitly installed by user
    for candidate in ("CUDAExecutionProvider", "CoreMLExecutionProvider"):
        if candidate in avail:
            preferred.append(candidate)
    preferred.append("CPUExecutionProvider")
    return tuple(dict.fromkeys(preferred))


def normalize_performance_mode(mode: str | None) -> str:
    raw = str(mode or os.environ.get("POCKET_MEMORY_PERFORMANCE_MODE", "auto")).strip().lower()
    return raw if raw in VALID_PERFORMANCE_MODES else "auto"


def _clamp(val: int, lo: int, hi: int) -> int:
    return max(lo, min(hi, val))


def resolve_hardware_profile(mode: str | None = None) -> HardwareProfile:
    clean_mode = normalize_performance_mode(mode)
    topo = detect_cpu_topology()
    gpu_ok = detect_llama_gpu_support()
    ort_prov = detect_ort_providers()

    env_llm_threads = int(os.environ.get("POCKET_MEMORY_LLM_THREADS", "0") or "0")
    env_ort_threads = int(os.environ.get("POCKET_MEMORY_ORT_THREADS", "0") or "0")
    env_gpu_layers = os.environ.get("POCKET_MEMORY_GPU_LAYERS")

    if clean_mode == "eco":
        tier = "office_eco"
        llm_th = _clamp(topo.performance_cores, 2, 4)
        llm_batch_th = llm_th
        n_batch = 512
        gpu_layers = 0
        rnk_th = _clamp(topo.performance_cores, 2, 4)
        providers = ("CPUExecutionProvider",)
    elif gpu_ok and clean_mode in ("auto", "turbo"):
        tier = "gpu_accelerated"
        llm_th = _clamp(topo.performance_cores, 4, 8)
        llm_batch_th = _clamp(topo.physical_cores, 4, 12)
        n_batch = 1024
        gpu_layers = -1
        rnk_th = _clamp(topo.performance_cores, 4, 8)
        providers = ort_prov
    elif topo.is_hybrid:
        # Intel 12th+ Gen hybrid office laptops & desktops (e.g. T14s 2P+8E, dev 6P+8E):
        # Oversubscribing onto E-cores stalls OpenMP barriers by 15-30%.
        tier = "hybrid_office_laptop" if topo.performance_cores <= 4 else "hybrid_desktop"
        if clean_mode == "turbo":
            llm_th = _clamp(topo.performance_cores, 4, 8)
            llm_batch_th = _clamp(topo.performance_cores + min(2, topo.efficiency_cores), 4, 10)
            n_batch = 1024
            rnk_th = _clamp(topo.performance_cores, 4, 6)
        else:
            # Keep generation strictly inside P-core cache/bandwidth sweet spot (4 on <=6P),
            # while allowing dense GEMM prompt prefill (batch) to use all physical P-cores.
            llm_th = 4 if topo.performance_cores <= 6 else _clamp(topo.performance_cores, 4, 8)
            llm_batch_th = _clamp(topo.performance_cores, 4, 8)
            n_batch = 512 if topo.performance_cores <= 4 else 1024
            rnk_th = 4 if topo.performance_cores <= 6 else _clamp(topo.performance_cores, 4, 6)
        gpu_layers = 0
        providers = ort_prov if clean_mode == "turbo" else ("CPUExecutionProvider",)
    elif topo.physical_cores >= 8 and clean_mode in ("auto", "turbo"):
        # Homogeneous high-core workstation / Ryzen / Apple CPU without E-core barrier drag
        tier = "high_core_workstation"
        llm_th = _clamp(topo.physical_cores // 2 + 2, 6, 8) if clean_mode == "auto" else _clamp(topo.physical_cores, 6, 12)
        llm_batch_th = _clamp(topo.physical_cores, 8, 12)
        n_batch = 1024
        gpu_layers = 0
        rnk_th = _clamp(topo.physical_cores // 2, 4, 8)
        providers = ort_prov
    else:
        # Compact 2-6 core homogeneous CPU office laptop
        tier = "standard_office_cpu"
        llm_th = _clamp(topo.physical_cores, 2, 4)
        llm_batch_th = _clamp(topo.physical_cores, 2, 6)
        n_batch = 512
        gpu_layers = 0
        rnk_th = _clamp(topo.physical_cores, 2, 4)
        providers = ("CPUExecutionProvider",)

    if env_llm_threads > 0:
        llm_th = env_llm_threads
        llm_batch_th = max(llm_batch_th, env_llm_threads)
    if env_ort_threads > 0:
        rnk_th = env_ort_threads
    if env_gpu_layers is not None and env_gpu_layers.strip() != "":
        gpu_layers = int(env_gpu_layers)

    return HardwareProfile(
        mode=clean_mode,
        tier=tier,
        logical_cores=topo.logical_cores,
        physical_cores=topo.physical_cores,
        performance_cores=topo.performance_cores,
        efficiency_cores=topo.efficiency_cores,
        is_hybrid=topo.is_hybrid,
        gpu_offload_supported=gpu_ok,
        llm_threads=llm_th,
        llm_threads_batch=llm_batch_th,
        llm_n_batch=n_batch,
        llm_n_gpu_layers=gpu_layers,
        rerank_threads=rnk_th,
        bge_threads=1,
        ort_providers=providers,
    )
