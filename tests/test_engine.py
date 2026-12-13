import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from engine import PRESETS, RenderSettings, diagnose, estimate, parse_text


class TestParsing(unittest.TestCase):
    def test_output_takes_priority_over_preview_dimensions(self):
        result = diagnose(text="preview 1280x720 OutputWidth=3840 OutputHeight=2160 8GB card")
        self.assertEqual(result["parsed_from_text"]["resolution"], "3840x2160")
        self.assertFalse(result["before"]["fits_in_vram"])

    def test_resolution_samples_tiles_and_parsed_fields(self):
        r = parse_text("ResolutionX=7680 ResolutionY=4320 SamplesPerPixel=8 TileCountX=2 TileCountY=2")
        s = r["settings"]
        self.assertEqual((s.width, s.height, s.spatial_samples, s.tile_count), (7680, 4320, 8, 2))
        self.assertEqual(r["found"]["resolution"], "7680x4320")
        self.assertNotIn("vram_available_gb", r["found"])

    def test_resolution_keywords_and_gib(self):
        self.assertEqual(parse_text("8\u00a0GB\u202fcard")["settings"].vram_available_gb, 8)
        for label, size in (("8K", (7680, 4320)), ("2K", (2560, 1440)), ("UHD", (3840, 2160)), ("720p", (1280, 720))):
            s = parse_text(f"{label} 10 GiB VRAM")["settings"]
            self.assertEqual((s.width, s.height), size)
            self.assertEqual(s.vram_available_gb, 10)

    def test_signal_vocabulary_including_chinese(self):
        text = "flicker 闪烁 DXGI_ERROR_DEVICE_HUNG GPU Crashed D3D Device Removed Texture pool over budget 纹理池超预算"
        signals = parse_text(text)["signals"]
        self.assertNotIn("oom", signals)
        for signal in ("flicker", "gpu_fault", "texture_pool"):
            self.assertIn(signal, signals)

    def test_renderer_and_spp_aliases(self):
        self.assertEqual(diagnose(text="Path Tracer spp=512")["before"]["total_samples"], 512)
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
        self.assertNotIn("r.PathTracing.SamplesPerPixel", path["cvar_block"])
        self.assertIn("Spatial × Temporal", " ".join(path["checklist"]))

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
    def test_unexplained_crash_is_not_a_memory_or_device_diagnosis(self):
        for text in ["4K 渲染崩了", "渲染崩溃", "渲染时闪退", "My render keeps crashing"]:
            with self.subTest(text=text):
                result = diagnose(text=text)
                self.assertEqual(result["signals"], ["crash"])
                self.assertIn("cause unknown", result["issues"][0]["title"])
                self.assertEqual(result["settings"], result["after_settings"])

    def test_specific_error_takes_priority_over_crash(self):
        for text, expected in [
            ("渲染崩了，显存不足", ["oom"]),
            ("Render crashed: out of video memory", ["oom"]),
            ("渲染崩溃，GPU 超时", ["gpu_fault"]),
            ("渲染崩了，GPU\u3000超时", ["gpu_fault"]),
            ("Render crashed: TDR", ["gpu_fault"]),
            ("render crashed after a GPU driver timeout", ["gpu_fault"]),
            ("Display driver timed out", ["gpu_fault"]),
            ("render crashed, NVIDIA driver timed out", ["gpu_fault"]),
            ("AMD driver timeout", ["gpu_fault"]),
            ("no NVIDIA driver timeout", []),
            ("NVIDIA audio driver timed out", []),
            ("Render crashed after the audio driver timed out", ["crash"]),
            ("The network driver timed out", []),
            ("渲染崩了，音频驱动超时", ["crash"]),
            ("显卡驱动超时", ["gpu_fault"]),
            ("渲染崩了，日志显示超时", ["crash"]),
            ("显示驱动程序超时", ["gpu_fault"]),
            ("no GPU driver timeout", []),
            ("Render crashed, no signs of a display driver timeout", ["crash"]),
            ("no evidence of a GPU timeout, still noisy", ["noise"]),
            ("no signs of a driver timeout but GPU timed out", ["gpu_fault"]),
            ("GPU timeout, no OOM", ["gpu_fault"]),
            ("no GPU crash", []),
            ("没有GPU崩溃", []),
            ("渲染没有崩溃，也不是显存不足", []),
            ("不崩了，但还有噪点", ["noise"]),
            ("No more crashes, still noisy", ["noise"]),
        ]:
            with self.subTest(text=text):
                self.assertEqual(parse_text(text)["signals"], expected)

    def test_natural_language_sentence(self):
        d = diagnose(text="My 4K UE5 render keeps crashing out of VRAM, spatial 8 temporal 8, 12GB card, Lumen")
        self.assertEqual((d["settings"]["spatial_samples"], d["settings"]["temporal_samples"]), (8, 8))
        self.assertEqual(d["settings"]["vram_available_gb"], 12)
        self.assertIn("oom", d["signals"])

    def test_out_of_video_memory_and_negation(self):
        self.assertIn("oom", diagnose(text="Out of video memory trying to allocate a rendering resource")["signals"])
        d = diagnose(text="no noise, no OOM, Bloom looks fine")
        self.assertNotIn("noise", d["signals"]); self.assertNotIn("oom", d["signals"])

    def test_separate_faults_and_negation(self):
        for text, expected in [
            ("Not crashing now but noisy", ["noise"]),
            ("didn’t crash, just noisy", ["noise"]),
            ("it didn't crash, just noisy", ["noise"]),
            ("it did not crash, just noisy", ["noise"]),
            ("hasn't crashed", []),
            ("not out of video memory", []),
            ("Texture pool within budget", []),
            ("TEXTURE POOL OVER 323 MiB BUDGET", ["texture_pool"]),
            ("Texture streaming pool is over 1.5 GiB budget", ["texture_pool"]),
            ("Bloom washed out", ["washed_out"]),
            ("DXGI_ERROR_DEVICE_HUNG", ["gpu_fault"]),
            ("GPU crashed out of VRAM", ["oom", "gpu_fault"]),
            ("no OOM but noisy; no flicker", ["noise"]),
            ("无噪点，不再爆显存，画面发灰", ["washed_out"]),
        ]:
            with self.subTest(text=text):
                self.assertEqual(parse_text(text)["signals"], expected)
        self.assertIn("TDR", diagnose(text="DXGI_ERROR_DEVICE_HUNG")["issues"][0]["title"])

    def test_small_dimensions_are_not_tile_or_sample_grids(self):
        for label in ["64×64 Lumen spatial 32", "tiles=2x2 64x64", "64x64, 2x2 tiles",
                      "64x64 tiles 2", "64x64 spatial 8", "64x64 tiles=2x2", "2x2 tiles 64x64"]:
            result = diagnose(text=label)["settings"]
            self.assertEqual((result["width"], result["height"]), (64, 64))
        for label in ["tiles=2x2", "2x2 tiles", "spatial 4x4", "8x8 samples",
                      "空间采样 8×8", "时间采样：16x16", "8×8 采样", "分块 2×2",
                      "Spatial Samples\n8x8", "Temporal Samples\r\n16x16", "空间采样\n8×8"]:
            self.assertNotIn("resolution", parse_text(label)["found"])
        for label in ["3840x2160 samples per pixel: 512", "2x2 tiles 3840x2160"]:
            result = diagnose(text=label)["settings"]
            self.assertEqual((result["width"], result["height"]), (3840, 2160))
        self.assertEqual(diagnose(text="2x2 tiles 3840x2160")["settings"]["tile_count"], 2)
        result = diagnose(text="4K Path Tracer, 128x128 samples, 8GB VRAM")
        self.assertEqual(result["settings"]["width"], 3840)
        self.assertFalse(result["before"]["fits_in_vram"])
        self.assertEqual(diagnose(text="spatial 8x4\nTiles 16x16")["settings"]["tile_count"], 16)

    def test_sample_labels_preserve_adjacent_dimensions(self):
        for text in ["4K Path Tracer (512 spp)", "3840 x 2160 spp 512", "3840x2160 SPP\n512",
                     "512 samples per pixel 3840 x 2160", "3840 × 2160 SPP: 512"]:
            with self.subTest(text=text):
                settings = diagnose(text=text)["settings"]
                self.assertEqual((settings["width"], settings["height"], settings["spatial_samples"]),
                                 (3840, 2160, 512))
        self.assertEqual(diagnose(text="8x8 samples\n3840x2160")["settings"]["width"], 3840)
        for label in ["128x128 samples\n8GB VRAM", "128x128 samples 8 GB VRAM",
                      "Spatial Samples:\n128x128", "SPP:128x128", "Samples Per Pixel = 128x128"]:
            with self.subTest(label=label):
                result = diagnose(text="4K Path Tracer " + label)
                self.assertEqual(result["settings"]["width"], 3840)
        for text in ["Resolution 3840x2160 Spatial Samples: 8", "3840x2160 Temporal Samples: 2",
                     "512 spp 3840x2160 Path Tracer"]:
            result = diagnose(text=text)["settings"]
            self.assertEqual((result["width"], result["height"]), (3840, 2160))
        self.assertEqual(diagnose(text="Tiles 2x2 Spatial Samples: 8")["settings"]["tile_count"], 2)
        self.assertEqual(diagnose(text="512 spp 3840x2160 Path Tracer")["settings"]["spatial_samples"], 512)

    def test_square_tile_aliases(self):
        small = diagnose(text="tiles：2x2 Resolution 64x64")["settings"]
        self.assertEqual((small["width"], small["height"], small["tile_count"]), (64, 64, 2))
        for suffix in ["TileCountX=2 TileCountY=2", "tiles=2x2", "Tile Count = 2", "tiles 2×2"]:
            result = diagnose(text="3840x2160 " + suffix)
            self.assertEqual(result["settings"]["tile_count"], 2)
            self.assertEqual(result["before"], estimate(RenderSettings(3840, 2160, tile_count=2)))
            self.assertIn("2x2 = 4 tiles", " ".join(result["checklist"]))
        self.assertTrue(parse_text("tiles=2x3")["warnings"])
        self.assertNotIn("tile_count", parse_text("tiles=2x3")["found"])

    def test_no_change_for_noise_or_color(self):
        for symptom in ["noisy", "flicker", "washed out", "no noise"]:
            for memory in [6, 16]:
                result = diagnose(text=f"4K Lumen spatial 4 temporal 8 {memory}GB card {symptom}")
                if symptom != "no noise" or memory == 16:
                    self.assertEqual(result["settings"], result["after_settings"])
        path = diagnose(text="Path Tracer noisy slow 4K spatial 16 temporal 4 24GB card")
        self.assertNotIn("Lumen", str(path["issues"] + path["checklist"]))
        self.assertFalse(path["cvar_block"])
        self.assertEqual(path["before"]["total_samples"], 64)

    def test_copy_includes_mixed_symptom_investigations(self):
        result = diagnose(text="render crashed and noisy")
        plan = result["copy_text"]
        self.assertLess(plan.index("Saved/Logs"), plan.index("emissive hotspots"))
        for finding in result["issues"]:
            self.assertEqual(plan.count(finding["fix"]), 1)

    def test_warning_and_clean_copy(self):
        result = diagnose(text=PRESETS["mrq_4k_oom"]["text"])
        self.assertEqual(result["before"]["vram_gb"], 11)
        self.assertEqual(result["after"]["vram_gb"], 8.3)
        self.assertFalse(result["after"]["fits_in_vram"])
        self.assertEqual(result["issues"][0]["title"], "After settings still over VRAM budget")
        self.assertEqual(result["issues"][0]["severity"], "critical")
        self.assertFalse(result["cvar_block"])
        color = diagnose(text="Bloom washed out")
        self.assertFalse(color["cvar_block"])
        steps = " ".join(color["checklist"])
        for term in ["Color Output", "OCIO", "Disable Tone Curve", "exposure", "display transform"]:
            self.assertIn(term, steps)
        self.assertNotIn("1x1", steps)

    def test_severity_and_preset_roundtrip(self):
        result = diagnose(text="Lumen noise Texture streaming pool over budget")
        self.assertEqual([i["severity"] for i in result["issues"]], ["high", "medium"])
        for preset in PRESETS.values():
            text = diagnose(text=preset["text"])
            structured = diagnose(preset["settings"])
            for key in ["before", "after", "settings", "signals", "issues", "checklist", "cvar_block"]:
                self.assertEqual(text[key], structured[key])


if __name__ == "__main__":
    unittest.main()
