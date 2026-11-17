#!/usr/bin/env python3
"""Build the desktop package and bundle a pinned LoongArch Waydroid runtime.

Debian: the runtime .deb is built here from the pinned fork.
AOSC OS: the runtime is the ABBS build of the same fork (AOSC dependency names,
nftables), passed with --runtime-deb; AOSC's dpkg architecture is loongarch64.
"""

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import zipfile


ROOT = Path(__file__).resolve().parents[1]
COMMIT = "1dd74506aa85ac0a8dab72c985b3e35b83b5efb5"
RUNTIME_VERSION = "1.6.3+la64.20261018.1"
VERSION = "0.4.1"
DISTROS = {
    "debian": dict(
        runtime="waydroid-runtime.deb",
        arch="loong64",
        depends="python3 (>= 3.11), python3-gi, gir1.2-gtk-4.0, gir1.2-adw-1, pkexec, polkitd, kmod, "
                "fonts-noto-cjk, at-spi2-core",
        electron_depends="sway, wayvnc (>= 0.9), libc6 (>= 2.38), libnss3, libnspr4, libatk1.0-0t64, "
                         "libatk-bridge2.0-0t64, libcups2t64, libdrm2, libxkbcommon0, libxcomposite1, "
                         "libxdamage1, libxfixes3, libxrandr2, libgbm1, libasound2t64, libgtk-3-0t64"),
    # AOSC package names; its dpkg architecture is loongarch64, not loong64.
    "aosc": dict(
        runtime="waydroid-runtime-aosc.deb",
        arch="loongarch64",
        depends="python-3 (>= 3.11), pygobject-3, gtk-4, libadwaita, polkit, kmod, noto-cjk-fonts, "
                "at-spi2-core",
        electron_depends="sway, wayvnc (>= 0.9), glibc (>= 2.38), nss, nspr, cups, libdrm, libxkbcommon, "
                         "x11-lib, mesa, alsa-lib, gtk-3"),
}


def run(args, **kwargs):
    return subprocess.run(list(map(str, args)), check=True, **kwargs)


def copy(source, destination, executable=False):
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)
    destination.chmod(0o755 if executable else 0o644)


def normalize_modes(stage):
    """Root-owned package files must not be group- or world-writable, whatever
    the builder's umask or checkout modes were (copytree keeps source modes)."""
    stage.chmod(0o755)
    for path in stage.rglob("*"):
        if path.is_symlink():
            continue
        mode = path.stat().st_mode
        path.chmod(0o755 if path.is_dir() or mode & 0o111 else 0o644)


def metadata(stage, package, version, depends, description, arch="all"):
    control = stage / "DEBIAN/control"
    control.parent.mkdir(parents=True, exist_ok=True)
    control.write_text(f"Package: {package}\nVersion: {version}\nArchitecture: {arch}\n"
                       f"Installed-Size: {sum(p.stat().st_size for p in stage.rglob('*') if p.is_file()) // 1024}\n"
                       "Maintainer: Waydroid Desktop contributors <noreply@localhost>\n"
                       "Section: utils\nPriority: optional\n"
                       f"Depends: {depends}\nDescription: {description}\n"
                       " Development preview for LoongArch64 Linux.\n")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--waydroid-source", type=Path, required=True)
    parser.add_argument("--electron-zip", type=Path, help="Bundle the pinned LoongArch Electron runtime")
    parser.add_argument("--distro", choices=sorted(DISTROS), default="debian")
    parser.add_argument("--runtime-deb", type=Path,
                        help="AOSC: the ABBS-built waydroid .deb from the same pinned fork")
    args = parser.parse_args()
    distro = DISTROS[args.distro]
    if args.distro == "aosc" and not args.runtime_deb:
        parser.error("--distro aosc needs --runtime-deb (the AOSC waydroid build)")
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
        if args.distro == "debian":
            normalize_modes(runtime)
            run(["dpkg-deb", "--root-owner-group", "--build", runtime, runtime_deb])
        else:
            runtime_deb = args.runtime_deb.resolve()
            control = subprocess.run(["dpkg-deb", "--field", runtime_deb, "Package"],
                                     check=True, text=True, stdout=subprocess.PIPE).stdout
            if control.strip() != "waydroid":
                raise RuntimeError("--runtime-deb is not a waydroid package")
        app = temp / "app"
        lib = app / "usr/lib/waydroid-desktop/waydroid_desktop"
        shutil.copytree(ROOT / "src/waydroid_desktop", lib, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        copy(ROOT / "packaging/waydroid-desktop", app / "usr/bin/waydroid-desktop", True)
        copy(ROOT / "packaging/waydroid-desktop-helper", app / "usr/libexec/waydroid-desktop-helper", True)
        copy(ROOT / "packaging/waydroid-desktop-bridge", app / "usr/libexec/waydroid-desktop-bridge", True)
        copy(ROOT / "packaging/waydroid-desktop-berberis", app / "usr/libexec/waydroid-desktop-berberis", True)
        share = app / "usr/share"
        app_data = share / "waydroid-desktop"
        copy(ROOT / "data/release.json", app_data / "release.json")
        runtime_name = distro["runtime"]
        copy(runtime_deb, app_data / runtime_name)
        with runtime_deb.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        (app_data / (Path(runtime_name).stem + ".sha256")).write_text(digest + "\n")
        name = "io.github.factfinding.WaydroidDesktop"
        copy(ROOT / ("data/" + name + ".desktop"), share / ("applications/" + name + ".desktop"))
        copy(ROOT / ("data/" + name + ".policy"), share / ("polkit-1/actions/" + name + ".policy"))
        copy(ROOT / ("data/" + name + ".svg"), share / ("icons/hicolor/scalable/apps/" + name + ".svg"))
        copy(ROOT / "LICENSE", share / "doc/waydroid-desktop/copyright")
        copy(ROOT / "README.md", share / "doc/waydroid-desktop/README.md")
        copy(ROOT / "docs/VALIDATION.md", share / "doc/waydroid-desktop/docs/VALIDATION.md")
        dependencies = distro["depends"]
        arch = "all"
        if args.electron_zip:
            manifest = json.loads((ROOT / "data/electron.json").read_text())
            with args.electron_zip.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            if digest != manifest["sha256"]:
                raise RuntimeError("Electron archive does not match the pinned checksum")
            electron = app / "usr/lib/waydroid-desktop/electron"
            electron.mkdir(parents=True)
            with zipfile.ZipFile(args.electron_zip) as archive:
                for entry in archive.infolist():
                    target = electron / entry.filename
                    if not target.resolve().is_relative_to(electron.resolve()):
                        raise RuntimeError("Invalid Electron archive path")
                    archive.extract(entry, electron)
                    if not entry.is_dir():
                        mode = (entry.external_attr >> 16) & 0o777
                        target.chmod(mode or 0o644)
            (electron / "electron").chmod(0o755)
            # Use Chromium's user namespace sandbox; do not install a new setuid helper.
            (electron / "chrome-sandbox").chmod(0o755)
            run(["npm", "run", "build"], cwd=ROOT)
            shell = app / "usr/lib/waydroid-desktop/shell"
            shutil.copytree(ROOT / "electron", shell / "electron")
            shutil.copytree(ROOT / "build/ui", shell / "build/ui")
            copy(ROOT / "package.json", shell / "package.json")
            copy(ROOT / "data/electron.json", share / "doc/waydroid-desktop/electron.json")
            for package in ("react", "react-dom", "scheduler", "lucide-react"):
                source_license = ROOT / "node_modules" / package / "LICENSE"
                copy(source_license, share / "doc/waydroid-desktop/licenses" / (package + ".txt"))
            # Include the unmodified MPL-covered source and all bundled dependency
            # notices alongside the built noVNC client, also usable offline.
            novnc = ROOT / "node_modules/@novnc/novnc"
            source_archive = share / "doc/waydroid-desktop/novnc-1.7.0-source.tar.gz"
            with tarfile.open(source_archive, "w:gz") as stream:
                stream.add(novnc, arcname="novnc-1.7.0")
            dependencies += ", " + distro["electron_depends"]
            arch = distro["arch"]
        metadata(app, "waydroid-desktop", VERSION, dependencies,
                 "Installer and desktop frontend for LoongArch64 Waydroid", arch)
        normalize_modes(app)
        suffix = "" if args.distro == "debian" else "_" + args.distro
        run(["dpkg-deb", "--root-owner-group", "-Zzstd", "--build", app,
             dist / f"waydroid-desktop_{VERSION}{suffix}_{arch}.deb"])


if __name__ == "__main__":
    main()
