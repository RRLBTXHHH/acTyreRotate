"""Build a deterministic, allowlisted Content Manager ZIP from the working tree."""
from configparser import ConfigParser
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile, ZipInfo
import re

ROOT = Path(__file__).resolve().parents[1]
APP = Path("apps/lua/acTyreRotate")


def build(output):
    manifest = ConfigParser(interpolation=None)
    manifest.read(ROOT / APP / "manifest.ini", encoding="utf-8")
    version = manifest["ABOUT"]["VERSION"]
    if not re.fullmatch(r"\d+\.\d+(?:\.\d+)?", version):
        raise ValueError("Expected a numeric release version")
    files = {name: APP / name for name in ("manifest.ini", "acTyreRotate.lua", "icon.png")}
    files.update({
        "LICENSE.txt": Path("LICENSE"),
        "USAGE.md": Path("docs/USAGE.md"),
        "USAGE_EN.md": Path("docs/USAGE_EN.md"),
    })
    data = {name: (ROOT / src).read_bytes() for name, src in files.items()}
    if f"acTyreRotate v{version} Settings".encode() not in data["acTyreRotate.lua"]:
        raise ValueError("Manifest and settings versions differ")
    output.mkdir(parents=True, exist_ok=True)
    dest = output / f"acTyreRotate_v{version}.zip"
    with ZipFile(dest, "w") as archive:
        for name, content in data.items():
            info = ZipInfo((APP / name).as_posix(), (1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, content)
    checksum = sha256(dest.read_bytes()).hexdigest()
    (output / "SHA256SUMS.txt").write_bytes(f"{checksum}  {dest.name}\n".encode())
    return dest


if __name__ == "__main__":
    print(build(ROOT / "dist"))
