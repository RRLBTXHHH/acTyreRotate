"""Run from the repository root with Python and Lupa's LuaJIT 2.1 runtime."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from zipfile import ZipFile
import sys

from lupa.luajit21 import LuaRuntime

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.build import APP, build


class ReleaseTests(TestCase):
    def test_install_package(self):
        with TemporaryDirectory() as tmp:
            output = Path(tmp)
            path = build(output)
            self.assertEqual(path.name, "acTyreRotate_v1.1.zip")
            digest = sha256(path.read_bytes()).hexdigest()
            self.assertEqual((output / "SHA256SUMS.txt").read_text().split(), [digest, path.name])
            self.assertEqual(sha256(build(output).read_bytes()).hexdigest(), digest)
            with ZipFile(path) as archive:
                self.assertIsNone(archive.testzip())
                expected = ["manifest.ini", "acTyreRotate.lua", "icon.png",
                            "LICENSE.txt", "USAGE.md", "USAGE_EN.md"]
                self.assertCountEqual(archive.namelist(), [(APP / n).as_posix() for n in expected])
                self.assertEqual(archive.read(f"{APP.as_posix()}/LICENSE.txt"),
                                 (ROOT / "LICENSE").read_bytes())
                for name in expected[:3]:
                    self.assertEqual(archive.read((APP / name).as_posix()),
                                     (ROOT / APP / name).read_bytes())

    def run_lua(self, scenario):
        lua = LuaRuntime()
        for path in (ROOT / "tests/mock_csp.lua", ROOT / APP / "acTyreRotate.lua",
                     ROOT / "tests" / scenario):
            lua.execute(path.read_text(encoding="utf-8"), name="@" + path.name)

    def test_hud(self):
        self.run_lua("hud.lua")

    def test_wear_curve(self):
        self.run_lua("wear_curve.lua")


if __name__ == "__main__":
    main(verbosity=2)
