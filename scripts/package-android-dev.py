#!/usr/bin/env python3
"""Package an NSH development APK that permits plain HTTP.

The development APK sets `android.usesCleartextTraffic` in a temporary copy of
the client, so it can reach an API without TLS. The release package built from
`frontend/nsh.json` keeps the NSH default and permits HTTPS only.
"""

import argparse
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLIENT = ROOT / "frontend"


def run(*args: str | Path) -> None:
    subprocess.run([str(arg) for arg in args], check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=CLIENT / ".nsh/android")
    parser.add_argument("--keystore", type=Path)
    options = parser.parse_args()
    out = options.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    key = options.keystore.resolve() if options.keystore else out / "debug.keystore"
    if not key.exists():
        if options.keystore:
            parser.error(f"Keystore does not exist: {key}")
        run(
            "keytool",
            "-genkeypair",
            "-keystore",
            key,
            "-storepass",
            "android",
            "-keypass",
            "android",
            "-alias",
            "androiddebugkey",
            "-keyalg",
            "RSA",
            "-keysize",
            "2048",
            "-validity",
            "10000",
            "-dname",
            "CN=Android Debug,O=Android,C=US",
        )
    with tempfile.TemporaryDirectory(prefix="grocy-android-") as scratch:
        app = Path(scratch) / "app"
        shutil.copytree(CLIENT, app, ignore=shutil.ignore_patterns(".nsh", "dist", "target"))
        config = app / "nsh.json"
        meta = json.loads(config.read_text())
        meta.setdefault("android", {})["usesCleartextTraffic"] = True
        config.write_text(json.dumps(meta, indent=2) + "\n")
        run(
            os.environ.get("NSH_BIN", "nsh"),
            "package",
            app,
            "--target",
            "android",
            "--abi",
            "arm64-v8a",
            "-o",
            out,
            "--keystore",
            key,
            "--key-alias",
            "androiddebugkey",
            "--keystore-password",
            "android",
        )
    print(f"Development APK: {out / (meta['name'] + '.apk')}")


if __name__ == "__main__":
    main()
