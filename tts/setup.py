"""Install the optional neural voices: python -B tts/setup.py

Creates private/tts/venv and private/tts/models. Nothing is installed into the
system Python. Every download is checked against the digest in catalog.json.
Synthesis itself never uses the network.
"""

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import venv
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOME = HERE.parent / "private" / "tts"
CATALOG = json.loads((HERE / "catalog.json").read_text(encoding="utf-8"))


def environment_python():
    return HOME / "venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")


def file_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def install_runtime():
    python = environment_python()
    if not python.is_file():
        print("Creating isolated environment")
        venv.create(HOME / "venv", with_pip=True)
    subprocess.run([str(python), "-m", "pip", "install", "--disable-pip-version-check",
                    "--only-binary=:all:", *CATALOG["packages"]], check=True)


def install_model(name, spec, keep):
    target = HOME / "models" / name
    if (target / "installed.json").is_file():
        print(f"{name}: already installed")
        return
    downloads = HOME / "downloads"
    downloads.mkdir(parents=True, exist_ok=True)
    archive = downloads / f"{name}.tar.bz2"
    if not archive.is_file() or file_hash(archive) != spec["sha256"]:
        print(f"{name}: downloading {spec['size'] // 1_000_000} MB")
        request = urllib.request.Request(spec["url"], headers={"User-Agent": "voice-setup"})
        with urllib.request.urlopen(request, timeout=120) as reply, archive.open("wb") as handle:
            shutil.copyfileobj(reply, handle, 1 << 20)
    if file_hash(archive) != spec["sha256"]:
        archive.unlink()
        raise SystemExit(f"{name}: download does not match its published digest")
    scratch = HOME / "models" / f".{name}.partial"
    shutil.rmtree(scratch, ignore_errors=True)
    scratch.mkdir(parents=True)
    with tarfile.open(archive) as bundle:
        bundle.extractall(scratch, filter="data")
    extracted = scratch / name
    record = {item: file_hash(extracted / item) for item in spec["files"]}
    (extracted / "installed.json").write_text(
        json.dumps({"archive_sha256": spec["sha256"], "files": record}, indent=2), encoding="utf-8")
    shutil.rmtree(target, ignore_errors=True)
    extracted.rename(target)
    shutil.rmtree(scratch)
    if not keep:
        archive.unlink()
    print(f"{name}: installed")


def main():
    parser = argparse.ArgumentParser(description="Install optional offline neural voices")
    parser.add_argument("--keep-downloads", action="store_true", help="Keep the verified archives")
    args = parser.parse_args()
    if sys.version_info < (3, 12):
        raise SystemExit("Use Python 3.12 or newer")
    HOME.mkdir(parents=True, exist_ok=True)
    install_runtime()
    for name, spec in CATALOG["models"].items():
        install_model(name, spec, args.keep_downloads)
    print("Neural voices are ready.")


if __name__ == "__main__":
    main()
