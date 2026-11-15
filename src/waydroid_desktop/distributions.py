"""Explicit distribution adapters. ID_LIKE does not imply package compatibility."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Debian:
    id: str = "debian"
    title: str = "Debian"
    # The adapted Waydroid runtime bundled for this distribution, under
    # /usr/share/waydroid-desktop, with "<name>.sha256" next to it.
    runtime: str = "waydroid-runtime.deb"
    packages: tuple = (
        "lxc", "python3-gbinder", "python3-gi", "gir1.2-gtk-3.0", "python3-dbus",
        "dbus", "polkitd", "iptables", "dnsmasq-base", "iproute2", "kmod",
        "ca-certificates", "zstd", "curl", "weston", "libegl1", "libgl1-mesa-dri",
        "pipewire-pulse", "sway", "wayvnc",
    )

    def dependency_commands(self, runtime_package):
        return (["apt-get", "update"],
                ["apt-get", "install", "-y", "--no-install-recommends", *self.packages, str(runtime_package)])

    def post_install_commands(self):
        return ()


@dataclass(frozen=True)
class Aosc:
    """AOSC OS (loongarch64, New World). apt-get is available alongside oma and
    installs local .deb files; package names follow AOSC's own scheme.

    The repository's `waydroid` lacks the LoongArch host patches, so the bundled
    runtime is the AOSC (ABBS) build of the same pinned fork, which already uses
    nftables and AOSC dependency names. Stable `lxc` is built with seccomp."""
    id: str = "aosc"
    title: str = "AOSC OS"
    runtime: str = "waydroid-runtime-aosc.deb"
    packages: tuple = (
        "lxc", "gbinder-python", "pygobject-3", "gtk-3", "dbus-python", "dbus",
        "polkit", "nftables", "iptables", "dnsmasq", "iproute2", "kmod", "ca-certs",
        "zstd", "curl", "weston", "libglvnd", "mesa", "pipewire", "sway", "wayvnc",
        "pyclip",
    )

    def dependency_commands(self, runtime_package):
        return (["apt-get", "update"],
                ["apt-get", "install", "-y", "--no-install-recommends", *self.packages, str(runtime_package)])

    def post_install_commands(self):
        # A newer repository `waydroid` (without the LoongArch patches) must not
        # replace the adapted runtime on the next system upgrade.
        return (["apt-mark", "hold", "waydroid"],)


ADAPTERS = {"debian": Debian(), "aosc": Aosc()}


def for_system(os_release):
    return ADAPTERS.get(os_release.get("ID"))
