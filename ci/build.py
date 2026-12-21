import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def write_archive(stage, path):
    with path.open("wb") as stream:
        stream.write(b"#!/usr/bin/env python3.12\n")
        with zipfile.ZipFile(stream, "w") as archive:
            for file in sorted(stage.rglob("*")):
                if not file.is_file() or file.is_relative_to(stage / "vendor" / "bin"):
                    continue
                relative = file.relative_to(stage).as_posix()
                info = zipfile.ZipInfo(relative)
                info.external_attr = 0o100644 << 16
                data = file.read_bytes()
                if file.name == "RECORD" and file.parent.name.endswith(".dist-info"):
                    data = b"".join(row for row in data.splitlines(keepends=True) if not row.startswith(b"../"))
                archive.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED)
    path.chmod(0o755)


def main():
    out = ROOT / "dist" / "scooter-rental.pyz"
    out.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as work:
        stage = Path(work)
        source = stage / "service"
        source.mkdir()
        ignore = shutil.ignore_patterns("__pycache__", "*.pyc")
        for folder in ("app", "alembic"):
            shutil.copytree(ROOT / folder, source / folder, ignore=ignore)
        for file in ("main.py", "alembic.ini"):
            shutil.copy2(ROOT / file, source / file)
        shutil.copy2(ROOT / "ci" / "launch.py", stage / "__main__.py")
        subprocess.run(
            [sys.executable, "-m", "pip", "install", "--no-compile", "--only-binary=:all:",
             "--require-hashes", "--target", str(stage / "vendor"), "-r", str(ROOT / "ci" / "runtime.lock")],
            check=True,
        )
        write_archive(stage, out)
    print(out)


if __name__ == "__main__":
    main()
