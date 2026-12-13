"""RenderRescue diagnostic engine.

Pure Python, no external APIs, no keys. This is the core logic that both the
static demo page (index.html, a JS port) and the future ASI:One / Agentverse
agent will share.

IMPORTANT: every number this module produces is a rough ESTIMATE from a
transparent, tunable heuristic model (see ESTIMATE_CONFIG). It is meant for
relative before/after comparison ("this change should roughly halve your
peak VRAM"), never as a promise of exact frame times on real hardware.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, asdict

# ---------------------------------------------------------------------------
# Tunable estimation model. Change these coefficients to calibrate against
# real machines; the diagnosis logic does not depend on their exact values.
# ---------------------------------------------------------------------------
ESTIMATE_CONFIG = {
    # Base scene memory (geometry, textures, Nanite pools) by complexity, GB.
    "scene_vram_gb": {"low": 2.5, "medium": 4.5, "high": 7.0},
    # Render-target / accumulation memory per megapixel, GB.
    "render_target_gb_per_mp": 0.35,
    # Extra memory multiplier per renderer.
    "renderer_vram_multiplier": {"deferred": 1.0, "lumen": 1.25, "path_tracer": 1.6},
    # Seconds per megapixel per total sample, by renderer.
    "sec_per_mp_per_sample": {"deferred": 0.08, "lumen": 0.18, "path_tracer": 0.55},
    # Scene complexity multiplier on frame time.
    "complexity_time_factor": {"low": 0.7, "medium": 1.0, "high": 1.6},
    # Each extra tile adds a little total time (overlap / stitching overhead)
    # but divides peak render-target memory.
    "tile_time_overhead": 0.03,
}

RENDERERS = ("deferred", "lumen", "path_tracer")
COMPLEXITIES = ("low", "medium", "high")


@dataclass
class RenderSettings:
    width: int = 1920
    height: int = 1080
    spatial_samples: int = 1
    temporal_samples: int = 1
    tile_count: int = 1
    renderer: str = "lumen"          # deferred | lumen | path_tracer
    scene_complexity: str = "medium"  # low | medium | high
    vram_available_gb: float = 12.0
    symptoms: list = field(default_factory=list)  # e.g. ["oom", "noise", "washed_out", "slow"]

    def normalized(self) -> "RenderSettings":
        s = RenderSettings(**asdict(self))
        s.width = max(320, min(int(s.width), 16384))
        s.height = max(240, min(int(s.height), 16384))
        s.spatial_samples = max(1, min(int(s.spatial_samples), 256))
        s.temporal_samples = max(1, min(int(s.temporal_samples), 256))
        s.tile_count = max(1, min(int(s.tile_count), 64))
        if s.renderer not in RENDERERS:
            s.renderer = "lumen"
        if s.scene_complexity not in COMPLEXITIES:
            s.scene_complexity = "medium"
        s.vram_available_gb = max(2.0, float(s.vram_available_gb))
        return s

    @property
    def megapixels(self) -> float:
        return self.width * self.height / 1_000_000.0

    @property
    def total_samples(self) -> int:
        return self.spatial_samples * self.temporal_samples


def estimate(settings: RenderSettings, config: dict | None = None) -> dict:
    """Rough peak-VRAM and seconds-per-frame estimate. See module docstring."""
    cfg = config or ESTIMATE_CONFIG
    s = settings.normalized()
    mp = s.megapixels

    scene_gb = cfg["scene_vram_gb"][s.scene_complexity]
    # Tiling splits the frame, so peak render-target memory drops with tiles.
    rt_gb = cfg["render_target_gb_per_mp"] * mp / (s.tile_count ** 0.5)
    # Accumulation buffers grow slowly with spatial samples.
    accum_gb = 0.06 * mp * (s.spatial_samples ** 0.5) / (s.tile_count ** 0.5)
    vram_gb = (scene_gb + rt_gb + accum_gb) * cfg["renderer_vram_multiplier"][s.renderer]

    sec = (
        mp
        * s.total_samples
        * cfg["sec_per_mp_per_sample"][s.renderer]
        * cfg["complexity_time_factor"][s.scene_complexity]
        * (1.0 + cfg["tile_time_overhead"] * (s.tile_count - 1))
    )
    return {
        "vram_gb": round(vram_gb, 1),
        "sec_per_frame": round(sec, 1),
        "megapixels": round(mp, 2),
        "total_samples": s.total_samples,
        "fits_in_vram": vram_gb <= s.vram_available_gb,
    }


# ---------------------------------------------------------------------------
# Hard parsing of pasted UE5 logs / MRQ config text
# ---------------------------------------------------------------------------
_RESOLUTION_KEYWORDS = {
    "8k": (7680, 4320), "4k": (3840, 2160), "uhd": (3840, 2160),
    "1440p": (2560, 1440), "2k": (2560, 1440),
    "1080p": (1920, 1080), "720p": (1280, 720),
}

_SYMPTOM_PATTERNS = {
    "oom": r"out of memory|\boom\b|dxgi_error_device_removed|gpu crash|显存爆|爆显存|内存不足",
    "noise": r"\bnoise\b|noisy|fireflies|grainy|噪点|噪波",
    "washed_out": r"washed[ -]?out|too bright|grey|gray|flat looking|发灰|发白|灰蒙蒙",
    "slow": r"too slow|very slow|takes forever|hours per frame|太慢|渲染慢",
    "flicker": r"flicker|shimmer|闪烁|抖动",
}


def _first_int(patterns, text):
    for pat in patterns:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            return int(m.group(1))
    return None


def parse_text(text: str) -> dict:
    """Extract render settings + symptom signals from pasted log/config text.

    Returns {"settings": RenderSettings, "found": {...}, "signals": [...]}.
    Anything not found keeps the RenderSettings default; `found` records what
    was actually parsed so callers can show evidence instead of guessing.
    """
    text = text or ""
    s = RenderSettings()
    found: dict = {}

    # Resolution: explicit WxH wins over keywords like 4K.
    m = re.search(r"\b(\d{3,5})\s*[x×]\s*(\d{3,5})\b", text)
    if m and 320 <= int(m.group(1)) <= 16384:
        s.width, s.height = int(m.group(1)), int(m.group(2))
        found["resolution"] = f"{s.width}x{s.height}"
    else:
        rx = _first_int([r"ResolutionX\s*[=:]\s*(\d+)", r"OutputWidth\s*[=:]\s*(\d+)"], text)
        ry = _first_int([r"ResolutionY\s*[=:]\s*(\d+)", r"OutputHeight\s*[=:]\s*(\d+)"], text)
        if rx and ry:
            s.width, s.height = rx, ry
            found["resolution"] = f"{rx}x{ry}"
        else:
            for kw, (w, h) in _RESOLUTION_KEYWORDS.items():
                if re.search(rf"\b{kw}\b", text, re.IGNORECASE):
                    s.width, s.height = w, h
                    found["resolution"] = f"{kw.upper()} ({w}x{h})"
                    break

    spatial = _first_int([
        r"SpatialSampleCount\s*[=:]\s*(\d+)",
        r"spatial\s*samples?\s*[=:]\s*(\d+)",
        r"空间采样\s*[=:：]?\s*(\d+)",
    ], text)
    if spatial:
        s.spatial_samples = spatial
        found["spatial_samples"] = spatial

    temporal = _first_int([
        r"TemporalSampleCount\s*[=:]\s*(\d+)",
        r"temporal\s*samples?\s*[=:]\s*(\d+)",
        r"时间采样\s*[=:：]?\s*(\d+)",
    ], text)
    if temporal:
        s.temporal_samples = temporal
        found["temporal_samples"] = temporal

    if not spatial and not temporal:
        spp = _first_int([r"SamplesPerPixel\s*[=:]\s*(\d+)", r"\bspp\s*[=:]\s*(\d+)"], text)
        if spp:
            s.spatial_samples = spp
            found["spatial_samples"] = spp

    tile_xy = re.search(r"tiles?\s*[=:]\s*(\d+)\s*[x×]\s*(\d+)", text, re.IGNORECASE)
    tile_x = _first_int([r"TileCountX\s*[=:]\s*(\d+)"], text)
    tile_y = _first_int([r"TileCountY\s*[=:]\s*(\d+)"], text)
    tile_n = _first_int([r"TileCount\s*[=:]\s*(\d+)", r"tiles?\s*[=:]\s*(\d+)\b"], text)
    if tile_xy:
        s.tile_count = int(tile_xy.group(1)) * int(tile_xy.group(2))
        found["tile_count"] = s.tile_count
    elif tile_x and tile_y:
        s.tile_count = tile_x * tile_y
        found["tile_count"] = s.tile_count
    elif tile_n:
        s.tile_count = tile_n
        found["tile_count"] = tile_n

    low = text.lower()
    if re.search(r"path\s*tracer|pathtracing|path tracing|路径追踪", low):
        s.renderer = "path_tracer"
        found["renderer"] = "path_tracer"
    elif "lumen" in low:
        s.renderer = "lumen"
        found["renderer"] = "lumen"

    vram = re.search(r"(\d+(?:\.\d+)?)\s*(?:gb|gib)\s*(?:vram|显存)", low)
    if vram:
        s.vram_available_gb = float(vram.group(1))
        found["vram_available_gb"] = s.vram_available_gb

    signals = [name for name, pat in _SYMPTOM_PATTERNS.items()
               if re.search(pat, text, re.IGNORECASE)]
    s.symptoms = list(signals)
    return {"settings": s.normalized(), "found": found, "signals": signals}


# ---------------------------------------------------------------------------
# Diagnosis
# ---------------------------------------------------------------------------
def _issue(severity, title, evidence, fix, impact):
    return {"severity": severity, "title": title, "evidence": evidence,
            "fix": fix, "impact": impact}


def diagnose(settings: RenderSettings | None = None, text: str = "") -> dict:
    """Full diagnosis: ranked issues, before/after estimate, CVar block.

    Pass explicit settings, pasted text, or both (explicit settings win for
    fields the caller set; text fills in symptoms/signals).
    """
    parsed = parse_text(text) if text else {"settings": RenderSettings(), "found": {}, "signals": []}
    s = settings.normalized() if settings else parsed["settings"]
    if text and settings:
        for sig in parsed["signals"]:
            if sig not in s.symptoms:
                s.symptoms.append(sig)

    before = estimate(s)
    issues: list = []
    cvars: list = []
    checklist: list = []

    # --- Build the "after" settings by applying the fixes we recommend. ---
    after_s = RenderSettings(**asdict(s))

    oom_risk = ("oom" in s.symptoms) or not before["fits_in_vram"]
    if oom_risk:
        issues.append(_issue(
            "critical", "Peak VRAM over budget (OOM risk)",
            f"Estimated peak {before['vram_gb']} GB vs {s.vram_available_gb:g} GB available"
            + ("; log contains an out-of-memory / device-removed signal." if "oom" in s.symptoms else "."),
            "Raise MRQ tile count, cut spatial samples first, and render at 75% screen "
            "percentage for test frames before committing to full res.",
            "Biggest single lever on peak memory."))
        after_s.tile_count = max(s.tile_count, 4)
        after_s.spatial_samples = max(1, s.spatial_samples // 2)
        checklist.append("MRQ > Anti-Aliasing: raise Tile Count (try 2x2 = 4 tiles).")
        cvars.append("r.ScreenPercentage 75")

    if s.total_samples >= 32:
        issues.append(_issue(
            "high", "Sample count is doing most of the damage",
            f"{s.spatial_samples} spatial x {s.temporal_samples} temporal = {s.total_samples} total samples. "
            "Frame time scales almost linearly with this number.",
            "Halve temporal samples first (motion blur hides a lot), then spatial. "
            "Compare a single test frame before/after instead of guessing.",
            "Near-linear frame-time saving."))
        after_s.temporal_samples = max(1, s.temporal_samples // 2)
        after_s.spatial_samples = max(1, after_s.spatial_samples // 2) if s.spatial_samples >= 8 else after_s.spatial_samples
        checklist.append("MRQ > Anti-Aliasing: halve Temporal Sample Count, re-render one frame, compare.")

    if s.renderer == "path_tracer" and s.megapixels >= 8:
        issues.append(_issue(
            "high", "Path Tracer at 4K+ is the most expensive combination there is",
            f"Path Tracer at {s.width}x{s.height} with {s.total_samples} samples.",
            "For look-dev, drop to 1440p and upscale; keep 4K Path Tracer only for final hero frames. "
            "Check whether Lumen gets you 90% of the look at a fraction of the cost.",
            "Often 3-5x faster for a small quality trade."))
        checklist.append("A/B one frame: Path Tracer 1440p vs Lumen 4K, judge at delivery size.")

    if "noise" in s.symptoms:
        fix = ("In Lumen interiors, noise usually means too few gather samples for the light "
               "levels: raise exposure/light intensity before raising samples, and prefer "
               "temporal samples over spatial for stills with motion blur off."
               if s.renderer == "lumen" else
               "Raise temporal samples and enable the denoiser for test renders; "
               "check for tiny bright emitters causing fireflies.")
        issues.append(_issue("medium", "Visible noise / fireflies",
                             "Symptom reported in input.", fix,
                             "Cleaner image without blindly doubling samples."))
        if after_s.temporal_samples < 4:
            after_s.temporal_samples = 4
        checklist.append("Check for small, very bright emissive surfaces (classic firefly source).")

    if "washed_out" in s.symptoms:
        issues.append(_issue(
            "medium", "Washed-out / grey output is usually a color pipeline issue, not samples",
            "Symptom reported in input.",
            "Check MRQ output color space / OCIO config matches your comp pipeline, "
            "verify tonemapper settings, and confirm auto-exposure is not lifting blacks. "
            "Render one frame to EXR and inspect values before changing lights.",
            "Fixes the look without touching render time."))
        cvars.append("r.Tonemapper.Sharpen 0")
        checklist.append("MRQ > Color Output: verify OCIO / color space matches your delivery spec.")
        checklist.append("Disable auto-exposure for final renders (fixed EV) so frames match.")

    if "slow" in s.symptoms and s.total_samples < 32:
        issues.append(_issue(
            "medium", "Slow renders at modest sample counts point at scene cost",
            f"Only {s.total_samples} total samples, yet renders feel slow.",
            "Profile one frame: Nanite overdraw, translucent materials, and shadow-casting "
            "lights are the usual suspects. Test with translucency hidden to isolate.",
            "Finds the real bottleneck instead of cutting quality blindly."))
        checklist.append("Render one frame with translucency hidden; compare time.")

    if not issues:
        issues.append(_issue(
            "low", "No red flags in these settings",
            f"{s.width}x{s.height}, {s.total_samples} total samples, {s.renderer}.",
            "Settings look sane. If output still disappoints, paste a log or describe the symptom.",
            "Baseline is healthy."))

    severity_rank = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    issues.sort(key=lambda i: severity_rank[i["severity"]])

    after = estimate(after_s)

    def pct_drop(a, b):
        return round((1 - b / a) * 100) if a else 0

    cvar_block = "\n".join(
        ["; RenderRescue suggested console variables (paste into UE console, verify each with autocomplete)"]
        + cvars
    ) if cvars else "; No console-variable changes suggested for these settings."

    return {
        "settings": asdict(s),
        "parsed_from_text": parsed["found"],
        "signals": s.symptoms,
        "before": before,
        "after": after,
        "after_settings": asdict(after_s),
        "savings": {
            "vram_pct": pct_drop(before["vram_gb"], after["vram_gb"]),
            "time_pct": pct_drop(before["sec_per_frame"], after["sec_per_frame"]),
        },
        "issues": issues,
        "cvar_block": cvar_block,
        "checklist": checklist,
        "disclaimer": ("Estimates from a tunable heuristic model, for relative "
                       "before/after comparison only — not a promise of exact "
                       "frame times or memory on your hardware."),
    }


# One-click failure cases shared with the demo page.
PRESETS = {
    "mrq_4k_oom": {
        "label": "4K MRQ blows VRAM",
        "settings": RenderSettings(3840, 2160, spatial_samples=8, temporal_samples=8,
                                   tile_count=1, renderer="lumen",
                                   scene_complexity="high", vram_available_gb=12,
                                   symptoms=["oom", "slow"]),
    },
    "lumen_interior_noise": {
        "label": "Lumen interior noise",
        "settings": RenderSettings(2560, 1440, spatial_samples=2, temporal_samples=2,
                                   tile_count=1, renderer="lumen",
                                   scene_complexity="medium", vram_available_gb=16,
                                   symptoms=["noise"]),
    },
    "washed_out": {
        "label": "Output looks washed out / grey",
        "settings": RenderSettings(1920, 1080, spatial_samples=4, temporal_samples=4,
                                   tile_count=1, renderer="lumen",
                                   scene_complexity="medium", vram_available_gb=16,
                                   symptoms=["washed_out"]),
    },
    "path_tracer_slow": {
        "label": "Path Tracer render takes forever",
        "settings": RenderSettings(3840, 2160, spatial_samples=16, temporal_samples=4,
                                   tile_count=1, renderer="path_tracer",
                                   scene_complexity="high", vram_available_gb=24,
                                   symptoms=["slow"]),
    },
}


if __name__ == "__main__":
    import json
    import sys
    text = sys.stdin.read() if not sys.stdin.isatty() else ""
    result = diagnose(text=text) if text.strip() else diagnose(PRESETS["mrq_4k_oom"]["settings"])
    print(json.dumps(result, indent=2, ensure_ascii=False))
