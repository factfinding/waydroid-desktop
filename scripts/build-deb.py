#!/usr/bin/env python3
"""Build architecture-independent frontend and a pinned LoongArch Waydroid fork."""

import argparse
import hashlib
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile


ROOT = Path(__file__).resolve().parents[1]
COMMIT = "1dd74506aa85ac0a8dab72c985b3e35b83b5efb5"
RUNTIME_VERSION = "1.6.3+la64.20261018.1"


def run(args, **kwargs):
    return subprocess.run(list(map(str, args)), check=True, **kwargs)


def copy(source, destination, executable=False):
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)
    destination.chmod(0o755 if executable else 0o644)


def metadata(stage, package, version, depends, description):
    control = stage / "DEBIAN/control"
    control.parent.mkdir(parents=True, exist_ok=True)
    control.write_text(f"Package: {package}\nVersion: {version}\nArchitecture: all\n"
                       "Maintainer: Waydroid Desktop contributors <noreply@localhost>\n"
                       "Section: utils\nPriority: optional\n"
                       f"Depends: {depends}\nDescription: {description}\n"
                       " Development preview for LoongArch64 Linux.\n")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--waydroid-source", type=Path, required=True)
    args = parser.parse_args()
    source = args.waydroid_source.resolve()
    # Archive the pinned object, never copy unrelated working-tree modifications.
    run(["git", "-C", source, "cat-file", "-e", COMMIT + "^{commit}"])
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    archive = dist / ("waydroid-source-" + COMMIT[:12] + ".tar.gz")
    run(["git", "-C", source, "archive", "--format=tar.gz", "--output", archive, COMMIT])
    with tempfile.TemporaryDirectory(prefix="waydroid-desktop-build-") as temp:
        temp = Path(temp)
        checkout = temp / "source"
        checkout.mkdir()
        with tarfile.open(archive) as stream:
            stream.extractall(checkout, filter="data")
        runtime = temp / "runtime"
        runtime.mkdir()
        run(["make", "install", "install_apparmor", "DESTDIR=" + str(runtime)], cwd=checkout,
            stdout=subprocess.DEVNULL)
        metadata(runtime, "waydroid", RUNTIME_VERSION,
                 "python3, lxc, python3-gbinder, python3-gi, gir1.2-gtk-3.0, python3-dbus, dbus, polkitd, iptables, dnsmasq-base, iproute2",
                 "Waydroid with the LoongArch64 host adaptations")
        copy(checkout / "LICENSE", runtime / "usr/share/doc/waydroid/copyright")
        (runtime / "usr/share/doc/waydroid/source.txt").write_text(
            "https://github.com/factfinding/waydroid\nCommit: " + COMMIT + "\n")
        postinst = runtime / "DEBIAN/postinst"
        postinst.write_text("#!/bin/sh\nset -e\nif [ -d /run/systemd/system ]; then systemctl daemon-reload; fi\n"
                            "if command -v aa-enabled >/dev/null && aa-enabled --quiet; then\n"
                            "    apparmor_parser -r /etc/apparmor.d/adbd\n"
                            "    apparmor_parser -r /etc/apparmor.d/android_app\n"
                            "    apparmor_parser -r /etc/apparmor.d/lxc/lxc-waydroid\nfi\n")
        postinst.chmod(0o755)
        runtime_deb = dist / ("waydroid_" + RUNTIME_VERSION + "_all.deb")
        run(["dpkg-deb", "--root-owner-group", "--build", runtime, runtime_deb])
        app = temp / "app"
        lib = app / "usr/lib/waydroid-desktop/waydroid_desktop"
        shutil.copytree(ROOT / "src/waydroid_desktop", lib, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        copy(ROOT / "packaging/waydroid-desktop", app / "usr/bin/waydroid-desktop", True)
        copy(ROOT / "packaging/waydroid-desktop-helper", app / "usr/libexec/waydroid-desktop-helper", True)
        share = app / "usr/share"
        app_data = share / "waydroid-desktop"
        copy(ROOT / "data/release.json", app_data / "release.json")
        copy(runtime_deb, app_data / "waydroid-runtime.deb")
        with runtime_deb.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        (app_data / "waydroid-runtime.sha256").write_text(digest + "\n")
        name = "io.github.factfinding.WaydroidDesktop"
        copy(ROOT / ("data/" + name + ".desktop"), share / ("applications/" + name + ".desktop"))
        copy(ROOT / ("data/" + name + ".policy"), share / ("polkit-1/actions/" + name + ".policy"))
        copy(ROOT / ("data/" + name + ".svg"), share / ("icons/hicolor/scalable/apps/" + name + ".svg"))
        copy(ROOT / "LICENSE", share / "doc/waydroid-desktop/copyright")
        copy(ROOT / "README.md", share / "doc/waydroid-desktop/README.md")
        copy(ROOT / "docs/VALIDATION.md", share / "doc/waydroid-desktop/docs/VALIDATION.md")
        metadata(app, "waydroid-desktop", "0.1.0", "python3 (>= 3.11), python3-gi, gir1.2-gtk-4.0, gir1.2-adw-1, pkexec, polkitd, kmod, fonts-noto-cjk, at-spi2-core",
                 "Installer and desktop frontend for LoongArch64 Waydroid")
        run(["dpkg-deb", "--root-owner-group", "--build", app, dist / "waydroid-desktop_0.1.0_all.deb"])


if __name__ == "__main__":
    main()
