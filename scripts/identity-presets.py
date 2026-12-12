#!/usr/bin/env python3
"""Generates ui/src/identity-presets.mjs: device identities taken from public
firmware dumps of real phones (their build.prop files).

For each preset, the dump's build.prop files are read in init's order (later
files override earlier ones), ro.product.<field> is derived from
ro.product.property_source_order like init does, and the fingerprint is
derived when no file sets it. The result is what the phone reports:
- fields: the identity.py fields (Build.BRAND, Build.FINGERPRINT, ...);
- props: the per-partition copies the phone reports with another value than
  its field (a generic system partition, a vendor partition left at an older
  Android version), so that a preset does not make them all equal.

Usage: identity-presets.py DUMPS_DIR > ui/src/identity-presets.mjs, where
DUMPS_DIR/<preset id>/ holds the dump's files named by their path with "/"
replaced by "_" (system_system_build.prop, vendor_build.prop, ...). The
sources below name the dump repositories and branches.
"""

import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
from waydroid_desktop import identity  # noqa: E402

ORDER = ("system_system_build.prop", "system_ext_etc_build.prop", "system_dlkm_etc_build.prop",
         "vendor_build.prop", "vendor_dlkm_etc_build.prop", "vendor_odm_dlkm_etc_build.prop",
         "odm_etc_build.prop", "vendor_odm_etc_build.prop", "product_etc_build.prop")

# id, label, note, dump repository and branch, SoC model when the dump has
# none (Qualcomm phones set ro.soc.model at boot from the SoC; these are the
# chips' part numbers), and the GPU identity (GL renderer and Vulkan device).
PRESETS = (
    ("xiaomi-17-pro", "Xiaomi 17 Pro", "国行 · HyperOS 3 · 骁龙 8 至尊版 Gen 5",
     "github.com/Jiovanni-dump/xiaomi_pandora_dump",
     "missi-user-16-BP2A.250605.031.A3-OS3.0.7.0.WBLCNXM-release-keys",
     "SM8850", "custom:Qualcomm|Adreno (TM) 840"),
    ("redmi-turbo-4-pro", "REDMI Turbo 4 Pro", "国行 · HyperOS 3 · 骁龙 8s Gen 4",
     "github.com/Jiovanni-dump/redmi_onyx_dump",
     "missi-user-16-BP2A.250605.031.A3-OS3.0.9.0.WOLCNXM-release-keys",
     "SM8735", "custom:Qualcomm|Adreno (TM) 825"),
    ("poco-f6", "POCO F6", "国际版 · HyperOS 3 · 骁龙 8s Gen 3",
     "github.com/gm-stuffs/poco_peridot_dump",
     "missi-user-16-BP2A.250605.031.A3-16OS3.1.260714.191143693.QCPEGL.S-release-keys",
     "SM8635", "custom:Qualcomm|Adreno (TM) 735"),
    ("pixel-9-pro", "Pixel 9 Pro", "Google · Android 16 · Tensor G4",
     "github.com/gm-stuffs/google_caiman_dump",
     "generic_system_google-user-16-BP4A.260205.002-14624737-release-keys",
     None, "custom:ARM|Mali-G715"),
    ("pixel-tablet", "Pixel Tablet", "Google · Android 16 · Tensor G2（与原神的 Mali-G710 同款 GPU）",
     "github.com/gm-stuffs/google_tangorpro_dump",
     "generic_system_google-user-16-BP4A.251205.006-14401865-release-keys",
     None, "mali-g710"),
)


def load(directory):
    props = {}
    for name in ORDER:
        path = directory / name
        if not path.exists():
            continue
        for line in path.read_text(errors="replace").splitlines():
            line = line.strip()
            if line and not line.startswith(("#", "import ")) and "=" in line:
                key, value = line.split("=", 1)
                props[key.strip()] = value.strip()
    order = props.get("ro.product.property_source_order", "product,odm,vendor,system_ext,system").split(",")
    for field in ("brand", "device", "manufacturer", "model", "name"):
        if not props.get("ro.product." + field):
            props["ro.product." + field] = next(
                (props[f"ro.product.{source}.{field}"] for source in order
                 if props.get(f"ro.product.{source}.{field}")), "")
    if not props.get("ro.build.fingerprint"):
        p = props
        props["ro.build.fingerprint"] = (
            f"{p['ro.product.brand']}/{p['ro.product.name']}/{p['ro.product.device']}:"
            f"{p['ro.build.version.release']}/{p['ro.build.id']}/{p['ro.build.version.incremental']}:"
            f"{p['ro.build.type']}/{p['ro.build.tags']}")
    return props


def preset(dumps, entry):
    key, label, note, repository, branch, soc_model, gpu = entry
    props = load(dumps / key)
    if props.get("ro.build.version.release") != "16":
        raise SystemExit(f"{key}: not an Android 16 build")
    fields = {field: props.get(names[0], "") for field, names in identity.FIELDS.items()}
    if not fields["soc_model"] and soc_model:
        fields["soc_model"] = soc_model
    fields = {field: value for field, value in fields.items() if value}
    identity.validate(fields)
    partitions = {}
    for field, names in identity.FIELDS.items():
        for name in names[1:]:
            value = props.get(name)
            if value and value != fields.get(field):
                identity.check(field, value)
                partitions[name] = value
    return {"id": key, "label": label, "note": note, "source": f"{repository} ({branch})",
            "fields": fields, "props": dict(sorted(partitions.items())), "gpu": gpu}


def main():
    dumps = pathlib.Path(sys.argv[1])
    presets = json.dumps([preset(dumps, entry) for entry in PRESETS], ensure_ascii=False, indent=2)
    print("// Generated by scripts/identity-presets.py from public firmware dumps of real")
    print("// phones (see each preset's source); do not edit by hand.")
    print(f"export const IDENTITY_PRESETS = {presets};")


if __name__ == "__main__":
    main()
