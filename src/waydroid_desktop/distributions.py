"""Explicit distribution adapters. ID_LIKE does not imply package compatibility."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Debian:
    id: str = "debian"
    packages: tuple = (
        "lxc", "python3-gbinder", "python3-gi", "gir1.2-gtk-3.0", "python3-dbus",
        "dbus", "polkitd", "iptables", "dnsmasq-base", "iproute2", "kmod",
        "ca-certificates", "zstd", "curl", "weston", "libegl1", "libgl1-mesa-dri",
        "pipewire-pulse", "sway", "wayvnc",
    )

    def dependency_commands(self, runtime_package):
        return (["apt-get", "update"],
                ["apt-get", "install", "-y", "--no-install-recommends", *self.packages, str(runtime_package)])


ADAPTERS = {"debian": Debian()}


def for_system(os_release):
    return ADAPTERS.get(os_release.get("ID"))
