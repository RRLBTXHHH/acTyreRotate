"""Exercise the HUD entry points without a game installation."""

import runpy
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch


ROOT = Path(__file__).resolve().parents[1]
APP = Path("apps/python/acTyreRotate")


class HudTest(unittest.TestCase):
    def test_hud(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / APP
            base.mkdir(parents=True)
            for name in ("acTyreRotate.py", "settings_defaults.ini"):
                shutil.copyfile(ROOT / APP / name, base / name)

            ac = MagicMock()
            ac.getCarName.return_value = "test_car"
            ac.getCarTyreCompound.return_value = "test_tyre"
            fields = dict(SpeedKMH=120, Load=[3000] * 4, NdSlip=[0.1, 0.5, 1.1, 1.6],
                          SlipAngle=[0.04] * 4, SlipRatio=[0.03] * 4, CamberRad=[-0.03] * 4,
                          DynamicPressure=[26.5] * 4, CurrentTyresCoreTemp=[85] * 4)
            ac.getCarState.side_effect = lambda car, name: fields[name]
            acsys = SimpleNamespace(CS=SimpleNamespace(**{k: k for k in fields}),
                                    GL=SimpleNamespace(Triangles=4, Quads=7))
            ac.newTexture.side_effect = iter(range(1, 23))
            with patch.dict(sys.modules, {"ac": ac, "acsys": acsys}):
                hud = runpy.run_path(str(base / "acTyreRotate.py"))
                self.assertEqual(hud["acMain"]("test"), "acTyreRotate")
                ac.addRenderCallback.assert_called_once()
                hud["on_app_activated"]()
                for _ in range(4):
                    hud["acUpdate"](1 / 60)
                    hud["on_render"](1 / 60)
                self.assertGreater(ac.glQuadTextured.call_count, 0)
                self.assertGreater(ac.getCarState.call_count, 0)
                initial = hud["SettingsStore"](str(base)).load()["scale"]
                delta = 0.1 if initial < 2.4 else -0.1
                hud["on_click_scale_up" if delta > 0 else "on_click_scale_down"]()
                hud["acShutdown"]()
                self.assertTrue((base / "settings.ini").is_file())
                saved = hud["SettingsStore"](str(base)).load()
                self.assertAlmostEqual(saved["scale"], initial + delta)
                for call in ac.log.call_args_list:
                    self.assertNotIn("Error in", call.args[0], call.args[0])

            textures = {ROOT / call.args[0] for call in ac.newTexture.call_args_list}
            self.assertEqual(len(textures), 22)
            for state in ("ON", "OFF"):
                textures.add(ROOT / "content/gui/icons" / ("acTyreRotate_" + state + ".png"))
            for path in textures:
                self.assertEqual(path.read_bytes()[:8], b"\x89PNG\r\n\x1a\n", str(path))


if __name__ == "__main__":
    unittest.main()
