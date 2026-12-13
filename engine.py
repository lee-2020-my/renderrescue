"""Pure-Python RenderRescue diagnosis engine shared by the browser port and tests."""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

ESTIMATE_CONFIG = {
    "scene_vram_gb": {"low": 2.5, "medium": 4.5, "high": 7.0},
    "render_target_gb_per_mp": 0.35,
    "renderer_vram_multiplier": {"deferred": 1.0, "lumen": 1.25, "path_tracer": 1.6},
    "sec_per_mp_per_sample": {"deferred": 0.08, "lumen": 0.18, "path_tracer": 0.55},
    "complexity_time_factor": {"low": 0.7, "medium": 1.0, "high": 1.6},
    "gpu_tier_factor": {"entry": 1.35, "balanced": 1.0, "high_end": 0.72},
    "tile_time_overhead": 0.03,
}
RENDERERS = ("deferred", "lumen", "path_tracer")
COMPLEXITIES = ("low", "medium", "high")
GPU_TIERS = ("entry", "balanced", "high_end")


@dataclass
class RenderSettings:
    width: int = 1920
    height: int = 1080
    spatial_samples: int = 1
    temporal_samples: int = 1
    tile_count: int = 1
    renderer: str = "lumen"
    scene_complexity: str = "medium"
    vram_available_gb: float = 12.0
    gpu_tier: str = "balanced"
    symptoms: list = field(default_factory=list)

    def normalized(self) -> "RenderSettings":
        s = RenderSettings(**asdict(self))
        s.width = max(320, min(int(s.width), 16384))
        s.height = max(240, min(int(s.height), 16384))
        s.spatial_samples = max(1, min(int(s.spatial_samples), 256))
        s.temporal_samples = max(1, min(int(s.temporal_samples), 256))
        s.tile_count = max(1, min(int(s.tile_count), 64))
        s.renderer = s.renderer if s.renderer in RENDERERS else "lumen"
        s.scene_complexity = s.scene_complexity if s.scene_complexity in COMPLEXITIES else "medium"
        s.gpu_tier = s.gpu_tier if s.gpu_tier in GPU_TIERS else "balanced"
        s.vram_available_gb = max(2.0, float(s.vram_available_gb))
        return s

    @property
    def megapixels(self):
        return self.width * self.height / 1_000_000.0

    @property
    def total_samples(self):
        return self.spatial_samples * self.temporal_samples


def estimate(settings: RenderSettings, config: dict | None = None) -> dict:
    cfg = config or ESTIMATE_CONFIG
    s = settings.normalized()
    mp = s.megapixels
    scene = cfg["scene_vram_gb"][s.scene_complexity]
    target = cfg["render_target_gb_per_mp"] * mp / (s.tile_count ** 0.5)
    accum = 0.06 * mp * (s.spatial_samples ** 0.5) / (s.tile_count ** 0.5)
    vram = (scene + target + accum) * cfg["renderer_vram_multiplier"][s.renderer]
    seconds = (mp * s.total_samples * cfg["sec_per_mp_per_sample"][s.renderer]
               * cfg["complexity_time_factor"][s.scene_complexity]
               * (1 + cfg["tile_time_overhead"] * (s.tile_count - 1))
               * cfg["gpu_tier_factor"][s.gpu_tier])
    return {"vram_gb": round(vram, 1), "sec_per_frame": round(seconds, 1),
            "megapixels": round(mp, 2), "total_samples": s.total_samples,
            "gpu_tier": s.gpu_tier, "fits_in_vram": vram <= s.vram_available_gb}


_RESOLUTION_KEYWORDS = {
    "8k": (7680, 4320), "4k": (3840, 2160), "uhd": (3840, 2160),
    "1440p": (2560, 1440), "2k": (2560, 1440), "1080p": (1920, 1080), "720p": (1280, 720),
}
_SYMPTOM_PATTERNS = {
    "oom": r"out of (?:video )?memory|crashing out of vram|out of vram|\boom\b|dxgi_error_device_removed|dxgi_error_device_hung|gpu\s+crashed?|gpu\s+crash|d3d\s+device\s+removed|显存爆|爆显存|内存不足|设备移除|设备挂起",
    "noise": r"\bnoise\b|noisy|fireflies|grainy|噪点|噪波|噪声",
    "washed_out": r"washed[ -]?out|too bright|grey|gray|flat looking|发灰|发白|灰蒙蒙",
    "slow": r"too slow|very slow|takes forever|hours per frame|太慢|渲染慢",
    "flicker": r"flicker|shimmer|闪烁|抖动|闪屏",
    "texture_pool": r"texture\s+pool.*(?:over|budget)|纹理池.*(?:超|预算)|纹理池超预算",
}


def _first_int(patterns, text):
    for pattern in patterns:
        match = re.search(pattern, text, re.I)
        if match:
            return int(match.group(1))
    return None


def parse_text(text: str) -> dict:
    text = text or ""
    s = RenderSettings()
    found = {}
    match = re.search(r"\b(\d{3,5})\s*[x×]\s*(\d{3,5})\b", text)
    if match and 320 <= int(match.group(1)) <= 16384:
        s.width, s.height = int(match.group(1)), int(match.group(2)); found["resolution"] = f"{s.width}x{s.height}"
    else:
        rx = _first_int([r"ResolutionX\s*[=:]\s*(\d+)", r"OutputWidth\s*[=:]\s*(\d+)"], text)
        ry = _first_int([r"ResolutionY\s*[=:]\s*(\d+)", r"OutputHeight\s*[=:]\s*(\d+)"], text)
        if rx and ry:
            s.width, s.height = rx, ry; found["resolution"] = f"{rx}x{ry}"
        else:
            for key, size in _RESOLUTION_KEYWORDS.items():
                if re.search(rf"(?<![\w]){re.escape(key)}(?![\w])", text, re.I):
                    s.width, s.height = size; found["resolution"] = f"{key.upper()} ({size[0]}x{size[1]})"; break
    spatial = _first_int([r"SpatialSampleCount\s*[=:]\s*(\d+)", r"spatial\s*samples?\s*[=:]\s*(\d+)", r"空间采样\s*[=:：]?\s*(\d+)"], text)
    temporal = _first_int([r"TemporalSampleCount\s*[=:]\s*(\d+)", r"temporal\s*samples?\s*[=:]\s*(\d+)", r"时间采样\s*[=:：]?\s*(\d+)"], text)
    spp = _first_int([r"SamplesPerPixel\s*[=:]\s*(\d+)", r"\bspp\s*[=:]\s*(\d+)"], text)
    if spatial: s.spatial_samples = spatial; found["spatial_samples"] = spatial
    if temporal: s.temporal_samples = temporal; found["temporal_samples"] = temporal
    if spp and not spatial: s.spatial_samples = spp; found["spatial_samples"] = spp
    tx = _first_int([r"TileCountX\s*[=:]\s*(\d+)"], text)
    ty = _first_int([r"TileCountY\s*[=:]\s*(\d+)"], text)
    tile_xy = re.search(r"tiles?\s*[=:]\s*(\d+)\s*[x×]\s*(\d+)", text, re.I)
    tile_n = _first_int([r"TileCount\s*[=:]\s*(\d+)", r"tiles?\s*[=:]\s*(\d+)\b"], text)
    if tile_xy: s.tile_count = int(tile_xy.group(1)) * int(tile_xy.group(2)); found["tile_count"] = s.tile_count
    elif tx and ty: s.tile_count = tx * ty; found["tile_count"] = s.tile_count
    elif tile_n: s.tile_count = tile_n; found["tile_count"] = tile_n
    sp = _first_int([r"spatial(?:\s+samples?)?\s*[=:]?\s*(\d+)"], text)
    if sp and "spatial_samples" not in found: s.spatial_samples = sp; found["spatial_samples"] = sp
    tp = _first_int([r"temporal(?:\s+samples?)?\s*[=:]?\s*(\d+)"], text)
    if tp and "temporal_samples" not in found: s.temporal_samples = tp; found["temporal_samples"] = tp
    low = text.lower()
    if re.search(r"path\s*tracer|pathtracing|path tracing|路径追踪", text, re.I): s.renderer = "path_tracer"; found["renderer"] = s.renderer
    elif "lumen" in low or "勒门" in text: s.renderer = "lumen"; found["renderer"] = s.renderer
    vram = re.search(r"(\d+(?:\.\d+)?)\s*(?:gb|gib)\s*(?:vram|显存|card|gpu)|(?:vram|显存)\s*[=:]?\s*(\d+(?:\.\d+)?)\s*(?:gb|gib)?", text, re.I)
    if vram:
        value = vram.group(1) or vram.group(2); s.vram_available_gb = float(value); found["vram_available_gb"] = s.vram_available_gb
    cleaned = re.sub(r"\b(?:no|not|without|never)\s+(?:more\s+)?(?:noise|noisy|oom|crash(?:ing|es)?|flicker)\b", "", text, flags=re.I)
    cleaned = re.sub(r"(?:没有|无|不)(?:噪点|噪声|爆显存|闪烁)", "", cleaned)
    signals = [name for name, pattern in _SYMPTOM_PATTERNS.items() if re.search(pattern, cleaned, re.I)]
    s.symptoms = signals
    return {"settings": s.normalized(), "found": found, "signals": signals}


def _issue(severity, title, evidence, fix, impact):
    return {"severity": severity, "title": title, "evidence": evidence, "fix": fix, "impact": impact}


def diagnose(settings: RenderSettings | None = None, text: str = "") -> dict:
    parsed = parse_text(text) if text else {"settings": RenderSettings(), "found": {}, "signals": []}
    s = settings.normalized() if settings else parsed["settings"]
    if text and settings:
        s.symptoms = list(dict.fromkeys([*s.symptoms, *parsed["signals"]]))
    before = estimate(s); after_s = RenderSettings(**asdict(s)); issues = []; cvars = []; checklist = []
    if not before["fits_in_vram"]:
        issues.append(_issue("critical", "Peak VRAM over budget (OOM risk)", f"Estimated peak {before['vram_gb']} GB vs {s.vram_available_gb:g} GB available.", "Raise MRQ High Resolution tile count, cut spatial samples, and test at delivery resolution.", "Biggest lever on peak memory."))
        after_s.tile_count = max(s.tile_count, 4); after_s.spatial_samples = max(1, s.spatial_samples // 2)
        checklist.append("MRQ > High Resolution: Tile Count 2 means a 2x2 grid (4 tiles).")
    elif "oom" in s.symptoms:
        margin = round(s.vram_available_gb - before["vram_gb"], 1)
        issues.append(_issue("medium", "Estimate fits VRAM, but a crash was reported", f"Estimated peak {before['vram_gb']} GB fits in {s.vram_available_gb:g} GB with ~{margin} GB headroom, yet the input reports an out-of-memory crash. The gap usually comes from scene/texture memory this estimate does not model.", "Check texture pool and Nanite/streaming memory on one frame; keep a safety margin instead of trusting the estimate alone.", "Explains why the verdict flips when VRAM is raised."))
        checklist.append("Compare the estimate against the real peak in the UE log (stat RHI / texture pool) before changing samples.")
    if s.total_samples >= 32:
        issues.append(_issue("high", "Sample count is doing most of the damage", f"{s.spatial_samples} spatial x {s.temporal_samples} temporal = {s.total_samples} total samples.", "Halve temporal samples first, then compare one test frame.", "Near-linear frame-time saving."))
        after_s.temporal_samples = max(1, s.temporal_samples // 2)
        if s.spatial_samples >= 8: after_s.spatial_samples = max(1, after_s.spatial_samples // 2)
        checklist.append("MRQ > Anti-Aliasing: reduce Temporal/Spatial Sample Count after a test frame.")
    if s.renderer == "path_tracer" and s.megapixels >= 8:
        issues.append(_issue("high", "Path Tracer at 4K+ is expensive", f"Path Tracer at {s.width}x{s.height} with {s.total_samples} samples.", "Use 1440p or Lumen for look-dev; reserve 4K Path Tracer for finals.", "Often several times faster for previews."))
        checklist.append("Compare one Path Tracer 1440p frame with one Lumen delivery-size frame.")
    if "noise" in s.symptoms:
        issues.append(_issue("medium", "Visible noise / fireflies", "Noise or fireflies were reported in the input.", "For Lumen, tune history/denoising and lighting before blindly doubling samples.", "Cleaner images with less wasted render time."))
        after_s.temporal_samples = max(after_s.temporal_samples, 4)
        if s.renderer == "lumen": cvars.append("r.Lumen.ScreenProbeGather.Temporal.MaxFramesAccumulated 16")
        checklist.append("Tune Lumen history and denoising; validate bright emissives separately.")
    if "washed_out" in s.symptoms:
        issues.append(_issue("medium", "Washed-out / grey output is a color pipeline issue", "The log describes washed-out, grey, or flat output.", "Check OCIO/output color space, tonemapper settings, and fixed exposure; inspect an EXR before changing lights.", "Corrects the look without a sample-time change."))
        checklist.append("MRQ > Color Output: verify OCIO, tonemapper, and exposure against delivery spec.")
        # Deliberately no Tonemapper.Sharpen recommendation: sharpening is not color management.
    if "texture_pool" in s.symptoms:
        issues.append(_issue("high", "Texture pool is over budget", "The input reports a texture pool budget overrun.", "Increase pool budget only if VRAM permits; otherwise reduce texture resolution/streaming pressure and use High Resolution tiles.", "Avoids cascading GPU resource failures."))
    if "flicker" in s.symptoms:
        issues.append(_issue("medium", "Temporal flicker / shimmer detected", "Flicker was reported in the input.", "Check temporal history, exposure lock, motion vectors, and denoising across a short frame range.", "More stable animation."))
    if "slow" in s.symptoms and s.total_samples < 32:
        issues.append(_issue("medium", "Slow renders at modest sample counts", f"Only {s.total_samples} total samples were parsed.", "Profile Nanite overdraw, translucency, shadow lights, and texture streaming on one frame.", "Finds scene cost instead of cutting quality blindly."))
    if s.renderer == "path_tracer": cvars.append(f"r.PathTracing.SamplesPerPixel {max(1, min(s.spatial_samples, 4))}\nr.PathTracing.MaxBounces 8")
    if not issues: issues.append(_issue("low", "No red flags in these settings", f"{s.width}x{s.height}, {s.total_samples} total samples, {s.renderer}.", "Validate a short test render before committing to a sequence.", "Baseline is healthy."))
    issues.sort(key=lambda issue: {"critical": 0, "high": 1, "medium": 2, "low": 3}[issue["severity"]])
    after = estimate(after_s)
    def pct(a, b): return round((1 - b / a) * 100) if a else 0
    cvar_block = "\n".join(["; RenderRescue suggestions — estimates; verify each CVar in your UE version"] + cvars) if cvars else "; No console-variable changes suggested; estimates only."
    frames = 10 * 24
    return {"settings": asdict(s), "parsed_from_text": parsed["found"], "defaulted_fields": [k for k in ("resolution", "spatial_samples", "temporal_samples", "tile_count", "renderer", "vram_available_gb") if k not in parsed["found"]], "signals": s.symptoms, "before": before, "after": after, "after_settings": asdict(after_s), "savings": {"vram_pct": pct(before["vram_gb"], after["vram_gb"]), "time_pct": pct(before["sec_per_frame"], after["sec_per_frame"])}, "issues": issues, "cvar_block": cvar_block, "checklist": checklist, "shot_conversion": {"seconds": 10, "fps": 24, "frames": frames, "before_hours": round(before["sec_per_frame"] * frames / 3600, 1), "after_hours": round(after["sec_per_frame"] * frames / 3600, 1)}, "disclaimer": "Estimates from a tunable heuristic model for relative before/after comparison only — not a promise of exact frame times or memory."}


PRESETS = {
    "mrq_4k_oom": {"label": "4K MRQ blows VRAM", "settings": RenderSettings(3840, 2160, 8, 8, 1, "lumen", "high", 12, "balanced", ["oom", "slow"])},
    "lumen_interior_noise": {"label": "Lumen interior noise", "settings": RenderSettings(2560, 1440, 2, 2, 1, "lumen", "medium", 16, "balanced", ["noise"])},
    "washed_out": {"label": "Output looks washed out / grey", "settings": RenderSettings(1920, 1080, 4, 4, 1, "lumen", "medium", 16, "balanced", ["washed_out"])},
    "path_tracer_slow": {"label": "Path Tracer render takes forever", "settings": RenderSettings(3840, 2160, 16, 4, 1, "path_tracer", "high", 24, "balanced", ["slow"])},
}

if __name__ == "__main__":
    import json, sys
    print(json.dumps(diagnose(text=sys.stdin.read()), indent=2, ensure_ascii=False))
