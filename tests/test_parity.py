"""Execute the actual offline JS bundle and compare complete JSON results."""
import json
import os
import subprocess
import unittest

import build
from engine import CASES, diagnose, run_case


class BrowserParity(unittest.TestCase):
    def test_history_upgrade_and_sample_limits(self):
        subprocess.run([os.environ.get("NODE", "node"), "tests/history.js"],
                       cwd=build.ROOT, check=True)

    def test_demo_loads_the_shared_engine_before_the_ui(self):
        page = (build.ROOT / "index.html").read_text(encoding="utf-8")
        self.assertLess(page.index('src="engine.js"'), page.index('src="app.js"'))

    def test_current_generated_source(self):
        self.assertEqual(build.browser_source(), (build.ROOT / "engine.js").read_text(encoding="utf-8"))

    def test_full_diagnoses(self):
        texts = [
            "Spatial Samples\n8x8", "Temporal Samples\r\n16x16", "空间采样\n8×8",
            "4K Path Tracer (512 spp)", "3840 x 2160 spp 512", "3840x2160 SPP\n512",
            "8x8 samples\n3840x2160",
            "4K Path Tracer 128x128 samples\n8GB VRAM", "4K Spatial Samples:\n128x128",
            "4K SPP:128x128",
            "Resolution 3840x2160 Spatial Samples: 8", "Tiles 2x2 Spatial Samples: 8",
            "512 spp 3840x2160 Path Tracer",
            "tiles：2x2 Resolution 64x64",
            "512 samples per pixel 24 GB VRAM",
            "4K Path Tracer, 128x128 samples, 8GB VRAM", "spatial 8x4\nTiles 16x16",
            "64x64 tiles 2", "2x2 tiles 64x64", "64x64 tiles 2x2",
            "空间采样 8×8", "8×8 采样", "3840x2160 samples per pixel: 512", "2x2 tiles 3840x2160",
            "64×64 Lumen spatial 32", "tiles=2x2 64x64", "4K 2x2 tiles", "8x8 samples",
            "render crashed, NVIDIA driver timed out", "no NVIDIA driver timeout",
            "渲染崩了，日志显示超时", "显示驱动程序超时",
            "256x128 Lumen spatial 4 temporal 8",
            "Render crashed after the audio driver timed out", "渲染崩了，音频驱动超时", "显卡驱动超时",
            "Render crashed, no signs of a display driver timeout",
            "no evidence of a GPU timeout, still noisy",
            "Path Tracer spp=512", "Path Tracer spatial 1024 temporal 512",
            "render crashed and noisy",
            "渲染崩了，GPU\u3000超时",
            "didn’t crash, just noisy", "it didn't crash, just noisy",
            "render crashed after a GPU driver timeout", "no GPU driver timeout",
            "4K 渲染崩了", "Render crashed", "渲染崩溃，GPU 超时", "Render crashed: TDR",
            "渲染崩了，显存不足", "My render crashed: out of video memory",
            "不崩了，但还有噪点", "No more crashes, still noisy",
            "渲染没有崩溃，也不是显存不足", "GPU timeout, no OOM",
            "no GPU crash", "没有GPU崩溃",
            "4K spatial\u00a08 temporal\u202f8 8\u00a0GB card",
            "TEXTURE POOL OVER 323 MiB BUDGET",
            "preview 1280x720 ResolutionX=3840 ResolutionY=2160 8GB card",
            "", "spatial 8 temporal 8, 12GB card, crashing out of VRAM",
            "Not crashing now but noisy", "no noise, no OOM, Bloom looks fine",
            "not out of video memory", "Texture pool within budget", "Bloom washed out",
            "DXGI_ERROR_DEVICE_HUNG", "Texture pool over budget, noisy",
            "OutputWidth=3840 OutputHeight=2160 TileCountX=2 TileCountY=2",
            "4K 8GB card tiles=2x2", "8K tiles=2x3", "Path Tracer spp=16 noisy",
            "4K 16 GB VRAM spatial 8 temporal 8 out of video memory",
            "超时 闪烁 显存不足 纹理池超预算 空间采样：8 时间采样 8",
            (build.ROOT / "examples/sample_log.txt").read_text(encoding="utf-8"),
        ] + [case[2] for case in CASES.values()]
        inputs = [[text, {}, {}] for text in texts]
        expected = [diagnose(text=text) for text in texts]
        for renderer in ["lumen", "deferred", "path_tracer"]:
            for n in [1, 2, 3, 64]:
                for memory in [6, 8, 12, 16]:
                    args = ["4K spatial 8 temporal 8, 8GB card, out of VRAM",
                            {"tile_count": n, "renderer": renderer, "scene_complexity": "high"},
                            {"vram_available_gb": memory}]
                    inputs.append(args)
                    expected.append(run_case(*args))
        output = subprocess.check_output(
            [os.environ.get("NODE", "node"), "-e",
             "const rr = require('./engine.js');"
             "const inputs = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
             "console.log(JSON.stringify(inputs.map(args => rr.run_case(...args))));"],
            input=json.dumps(inputs), cwd=build.ROOT, text=True,
        )
        actual = json.loads(output)
        self.assertEqual(len(actual), len(expected))
        for i, result in enumerate(actual):
            with self.subTest(inputs=inputs[i]):
                self.assertEqual(result, expected[i])
