import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from engine import PRESETS, RenderSettings, diagnose, estimate, parse_text


class TestParsing(unittest.TestCase):
    def test_resolution_samples_tiles_and_parsed_fields(self):
        r = parse_text("ResolutionX=7680 ResolutionY=4320 SamplesPerPixel=8 TileCountX=2 TileCountY=2")
        s = r["settings"]
        self.assertEqual((s.width, s.height, s.spatial_samples, s.tile_count), (7680, 4320, 8, 2))
        self.assertEqual(r["found"]["resolution"], "7680x4320")
        self.assertNotIn("vram_available_gb", r["found"])

    def test_resolution_keywords_and_gib(self):
        for label, size in (("8K", (7680, 4320)), ("2K", (2560, 1440)), ("UHD", (3840, 2160)), ("720p", (1280, 720))):
            s = parse_text(f"{label} 10 GiB VRAM")["settings"]
            self.assertEqual((s.width, s.height), size)
            self.assertEqual(s.vram_available_gb, 10)

    def test_signal_vocabulary_including_chinese(self):
        text = "flicker 闪烁 DXGI_ERROR_DEVICE_HUNG GPU Crashed D3D Device Removed Texture pool over budget 纹理池超预算"
        signals = parse_text(text)["signals"]
        for signal in ("flicker", "oom", "texture_pool"):
            self.assertIn(signal, signals)

    def test_renderer_and_spp_aliases(self):
        self.assertEqual(parse_text("Path Tracer spp=4")["settings"].renderer, "path_tracer")
        self.assertEqual(parse_text("Path Tracer spp=4")["settings"].spatial_samples, 4)

    def test_empty_text_defaults(self):
        result = parse_text("")
        self.assertEqual(result["settings"].width, 1920)
        self.assertEqual(result["signals"], [])


class TestEstimate(unittest.TestCase):
    def test_resolution_tiles_samples_and_gpu_tier(self):
        hd = estimate(RenderSettings(1920, 1080))
        uhd = estimate(RenderSettings(3840, 2160))
        entry = estimate(RenderSettings(gpu_tier="entry"))
        high_end = estimate(RenderSettings(gpu_tier="high_end"))
        self.assertGreater(uhd["sec_per_frame"], hd["sec_per_frame"])
        self.assertGreater(entry["sec_per_frame"], high_end["sec_per_frame"])
        self.assertLess(estimate(RenderSettings(3840, 2160, tile_count=4))["vram_gb"], estimate(RenderSettings(3840, 2160))["vram_gb"])


class TestDiagnose(unittest.TestCase):
    def test_oom_has_high_resolution_tile_guidance(self):
        d = diagnose(PRESETS["mrq_4k_oom"]["settings"])
        self.assertIn("High Resolution", " ".join(d["checklist"]))
        self.assertLess(d["after"]["vram_gb"], d["before"]["vram_gb"])

    def test_washed_out_is_color_pipeline_not_sharpen(self):
        d = diagnose(PRESETS["washed_out"]["settings"])
        self.assertIn("color pipeline", d["issues"][0]["title"])
        self.assertNotIn("r.Tonemapper.Sharpen", d["cvar_block"])

    def test_real_lumen_and_path_tracer_cvars(self):
        lumen = diagnose(RenderSettings(symptoms=["noise"], renderer="lumen"))
        path = diagnose(RenderSettings(renderer="path_tracer", symptoms=["slow"]))
        self.assertIn("r.Lumen.ScreenProbeGather", lumen["cvar_block"])
        self.assertIn("r.PathTracing.SamplesPerPixel", path["cvar_block"])

    def test_shot_conversion_and_defaulted_fields(self):
        d = diagnose(text="10s at 24fps 1080p")
        self.assertEqual(d["shot_conversion"]["frames"], 240)
        self.assertIn("tile_count", d["defaulted_fields"])
        self.assertEqual(d["parsed_from_text"]["resolution"], "1080P (1920x1080)")

    def test_all_presets_have_structure(self):
        for preset in PRESETS.values():
            d = diagnose(preset["settings"])
            for key in ("before", "after", "parsed_from_text", "defaulted_fields", "cvar_block", "shot_conversion", "disclaimer"):
                self.assertIn(key, d)
            self.assertTrue(d["issues"])


if __name__ == "__main__":
    unittest.main()


class FeedbackRegressionTests(unittest.TestCase):
    def test_vram_raised_flips_critical_verdict(self):
        # Peer feedback 2026-12-13: raising VRAM to 16 GB left a CRITICAL
        # "over budget" verdict even though the estimate fit.
        s = RenderSettings(3840, 2160, 8, 8, 1, "lumen", "high", 16, "balanced", ["oom", "slow"])
        result = diagnose(settings=s)
        titles = [i["title"] for i in result["issues"]]
        self.assertNotIn("Peak VRAM over budget (OOM risk)", titles)
        self.assertIn("Estimate fits VRAM, but a crash was reported", titles)


class AuditParserTests(unittest.TestCase):
    def test_natural_language_sentence(self):
        d = diagnose(text="My 4K UE5 render keeps crashing out of VRAM, spatial 8 temporal 8, 12GB card, Lumen")
        self.assertEqual((d["settings"]["spatial_samples"], d["settings"]["temporal_samples"]), (8, 8))
        self.assertEqual(d["settings"]["vram_available_gb"], 12)
        self.assertIn("oom", d["signals"])

    def test_out_of_video_memory_and_negation(self):
        self.assertIn("oom", diagnose(text="Out of video memory trying to allocate a rendering resource")["signals"])
        d = diagnose(text="no noise, no OOM, Bloom looks fine")
        self.assertNotIn("noise", d["signals"]); self.assertNotIn("oom", d["signals"])
