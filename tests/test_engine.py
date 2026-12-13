import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from engine import PRESETS, RenderSettings, diagnose, estimate, parse_text


class TestParsing(unittest.TestCase):
    def test_explicit_resolution_and_samples(self):
        r = parse_text("Output 3840x2160 SpatialSampleCount=8 TemporalSampleCount=4 TileCount=2")
        s = r["settings"]
        self.assertEqual((s.width, s.height), (3840, 2160))
        self.assertEqual(s.spatial_samples, 8)
        self.assertEqual(s.temporal_samples, 4)
        self.assertEqual(s.tile_count, 2)

    def test_resolution_keyword_and_tile_xy(self):
        r = parse_text("Rendering 4K with tiles=2x2, Lumen enabled")
        s = r["settings"]
        self.assertEqual((s.width, s.height), (3840, 2160))
        self.assertEqual(s.tile_count, 4)
        self.assertEqual(s.renderer, "lumen")

    def test_oom_log_signal(self):
        r = parse_text("LogD3D12RHI: Error: Out of memory. DXGI_ERROR_DEVICE_REMOVED")
        self.assertIn("oom", r["signals"])

    def test_path_tracer_and_vram(self):
        r = parse_text("Path Tracer, 12 GB VRAM card, very slow, lots of noise")
        self.assertEqual(r["settings"].renderer, "path_tracer")
        self.assertEqual(r["settings"].vram_available_gb, 12)
        self.assertIn("noise", r["signals"])
        self.assertIn("slow", r["signals"])

    def test_empty_text_defaults_no_crash(self):
        r = parse_text("")
        self.assertEqual(r["settings"].width, 1920)
        self.assertEqual(r["signals"], [])


class TestEstimate(unittest.TestCase):
    def test_higher_resolution_costs_more(self):
        hd = estimate(RenderSettings(1920, 1080))
        uhd = estimate(RenderSettings(3840, 2160))
        self.assertGreater(uhd["sec_per_frame"], hd["sec_per_frame"])
        self.assertGreater(uhd["vram_gb"], hd["vram_gb"])

    def test_more_tiles_lower_peak_vram(self):
        one = estimate(RenderSettings(3840, 2160, tile_count=1))
        four = estimate(RenderSettings(3840, 2160, tile_count=4))
        self.assertLess(four["vram_gb"], one["vram_gb"])

    def test_more_samples_cost_more_time(self):
        few = estimate(RenderSettings(spatial_samples=1, temporal_samples=1))
        many = estimate(RenderSettings(spatial_samples=8, temporal_samples=8))
        self.assertGreater(many["sec_per_frame"], few["sec_per_frame"])


class TestDiagnose(unittest.TestCase):
    def test_oom_preset_improves_after(self):
        d = diagnose(PRESETS["mrq_4k_oom"]["settings"])
        self.assertEqual(d["issues"][0]["severity"], "critical")
        self.assertLess(d["after"]["vram_gb"], d["before"]["vram_gb"])
        self.assertLess(d["after"]["sec_per_frame"], d["before"]["sec_per_frame"])
        self.assertIn("r.ScreenPercentage", d["cvar_block"])

    def test_washed_out_points_at_color_pipeline(self):
        d = diagnose(PRESETS["washed_out"]["settings"])
        titles = " ".join(i["title"] for i in d["issues"])
        self.assertIn("color pipeline", titles)

    def test_all_presets_produce_structure(self):
        for name, preset in PRESETS.items():
            with self.subTest(preset=name):
                d = diagnose(preset["settings"])
                for key in ("before", "after", "issues", "cvar_block", "checklist", "disclaimer"):
                    self.assertIn(key, d)
                self.assertTrue(d["issues"])

    def test_diagnose_from_pasted_log(self):
        log = ("MovieRenderQueue: 3840x2160 SpatialSampleCount=8 TemporalSampleCount=8 "
               "Lumen. Error: Out of memory")
        d = diagnose(text=log)
        self.assertEqual(d["parsed_from_text"]["resolution"], "3840x2160")
        self.assertIn("oom", d["signals"])
        self.assertLess(d["after"]["vram_gb"], d["before"]["vram_gb"])

    def test_healthy_settings_no_crash(self):
        d = diagnose(RenderSettings(1920, 1080, spatial_samples=2, temporal_samples=2))
        self.assertTrue(d["issues"])


if __name__ == "__main__":
    unittest.main()
