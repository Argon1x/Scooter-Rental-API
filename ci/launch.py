import platform
import runpy
import sys
import tempfile
import zipfile
from pathlib import Path


def main():
    if (sys.implementation.name != "cpython" or sys.version_info[:2] != (3, 12)
            or sys.platform != "linux" or platform.machine() != "x86_64"):
        raise SystemExit("Required: CPython 3.12 on Linux x86_64")
    archive = Path(sys.argv[0]).resolve()
    with tempfile.TemporaryDirectory(prefix="scooter-rental-") as work:
        dest = Path(work)
        with zipfile.ZipFile(archive) as source:
            source.extractall(dest)
        sys.path[:0] = [str(dest / "service"), str(dest / "vendor")]
        sys.dont_write_bytecode = True
        module = "main"
        if sys.argv[1:2] == ["accounts"]:
            del sys.argv[1]
            module = "app.accounts"
        elif sys.argv[1:]:
            raise SystemExit("Usage: scooter-rental.pyz [accounts {admin,claim} ...]")
        runpy.run_module(module, run_name="__main__", alter_sys=True)


if __name__ == "__main__":
    main()
