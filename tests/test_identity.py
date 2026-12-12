import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from waydroid_desktop import berberis, identity

# A made-up identity in the formats a phone reports.
PHONE = {
    "brand": "Example",
    "manufacturer": "Example Inc",
    "model": "EX-2000 Pro",
    "name": "sample_cn",
    "device": "sample",
    "board": "sampleboard",
    "soc_manufacturer": "QTI",
    "soc_model": "SM8650",
    "fingerprint": "Example/sample_cn/sample:16/BP2A.250605.031/1234567:user/release-keys",
    "description": "sample_cn-user 16 BP2A.250605.031 1234567 release-keys",
    "display_id": "BP2A.250605.031",
    "flavor": "sample_cn-user",
    "type": "user",
    "tags": "release-keys",
    "user": "builder",
    "host": "build-host-01",
}
CFG = "[waydroid]\narch = loongarch64\n\n[properties]\nro.debuggable = 0\nberberis.native_fz = 1\n"
BASE = "ro.adb.secure=1\nro.debuggable=0\nro.hardware.egl=mesa\n"


class IdentityFieldTests(unittest.TestCase):
    def test_fields_cover_build_and_partition_copies(self):
        self.assertEqual(identity.FIELDS["brand"][0], "ro.product.brand")
        self.assertIn("ro.product.vendor.brand", identity.FIELDS["brand"])
        self.assertIn("ro.product.system_ext.model", identity.FIELDS["model"])
        self.assertIn("ro.build.product", identity.FIELDS["device"])
        self.assertEqual(identity.FIELDS["fingerprint"][0], "ro.build.fingerprint")
        for partition in ("system", "system_ext", "vendor", "odm", "product", "bootimage"):
            self.assertIn(f"ro.{partition}.build.fingerprint", identity.FIELDS["fingerprint"])
            self.assertIn(f"ro.{partition}.build.tags", identity.FIELDS["tags"])
        # Not managed: what HAL lookup or the true Android version depend on.
        managed = {prop for props in identity.FIELDS.values() for prop in props}
        for prop in ("ro.hardware", "ro.board.platform", "ro.build.version.release", "ro.build.id",
                     "ro.build.version.incremental", "ro.build.version.security_patch", "ro.serialno"):
            self.assertNotIn(prop, managed)
        self.assertEqual(len(managed), sum(len(props) for props in identity.FIELDS.values()))

    def test_words_round_trip(self):
        argv = identity.words(PHONE)
        self.assertEqual(argv[:4], ["identity", "set", "brand", "Example"])
        self.assertEqual(identity.parse_words(argv[1:]), (PHONE, {}))
        # Empty fields are left out: the image's value returns.
        partial = identity.words({"model": "EX-2000 Pro", "brand": "Example", "host": ""})
        self.assertEqual(partial, ["identity", "set", "brand", "Example", "model", "EX-2000 Pro"])
        self.assertEqual(identity.words({}), ["identity", "set"])
        self.assertEqual(identity.parse_words(["set"]), ({}, {}))
        # Partition values follow the fields, by property name.
        partitions = {"ro.vendor.build.fingerprint": "Example/vendor/vendor:14/UKQ1.240624.001/1:user/release-keys",
                      "ro.product.system.model": "Generic System"}
        argv = identity.words({"brand": "Example"}, partitions)
        self.assertEqual(argv, ["identity", "set", "brand", "Example",
                                "ro.product.system.model", "Generic System",
                                "ro.vendor.build.fingerprint", partitions["ro.vendor.build.fingerprint"]])
        self.assertEqual(identity.parse_words(argv[1:]), ({"brand": "Example"}, partitions))

    def test_helper_argv_is_strict(self):
        for argv in ([], ["reset"], ["set", "brand"], ["set", "model", "A", "brand", "B"],
                     ["set", "brand", "A", "brand", "B"], ["set", "serial", "123"],
                     ["set", "brand", ""], ["set", "brand", "A", "extra"],
                     ["set", "ro.product.system.model", "A", "brand", "B"],
                     ["set", "ro.vendor.build.tags", "a", "ro.product.system.model", "A"],
                     ["set", "ro.product.brand", "A"], ["set", "ro.serialno", "A"],
                     ["set", "ro.vendor.build.fingerprint", "not a fingerprint"]):
            with self.assertRaises(ValueError, msg=argv):
                identity.parse_words(argv)

    def test_values_are_checked(self):
        for field, value in (("brand", "50%"), ("brand", " Example"), ("brand", "小米"), ("brand", "a\nb"),
                             ("model", "x" * 201), ("device", "two words"), ("name", "-x"),
                             ("board", "default"), ("board", "Waydroid"), ("board", "radeon"),
                             ("type", "debug"), ("tags", "Release Keys"),
                             ("fingerprint", "Example/sample:16/BP2A/1:user/release-keys"),
                             ("fingerprint", "Example/sample_cn/sample:16/BP2A.250605.031/1234567:user/release keys")):
            with self.assertRaises(ValueError, msg=(field, value)):
                identity.validate({field: value})
        with self.assertRaises(ValueError):
            identity.validate({"serial": "123"})
        with self.assertRaises(ValueError):
            identity.validate(["brand"])
        self.assertEqual(identity.validate(PHONE), PHONE)
        self.assertEqual(identity.validate({"type": "userdebug", "tags": "dev-keys,test"}),
                         {"type": "userdebug", "tags": "dev-keys,test"})

    def test_assignments_set_listed_fields_and_remove_the_rest(self):
        pairs = dict(identity.assignments({"brand": "Example", "tags": "release-keys"}))
        self.assertEqual(pairs["ro.product.brand"], "Example")
        self.assertEqual(pairs["ro.product.odm.brand"], "Example")
        self.assertEqual(pairs["ro.vendor.build.tags"], "release-keys")
        self.assertIsNone(pairs["ro.build.fingerprint"])
        self.assertIsNone(pairs["ro.product.model"])

    def test_partition_values_replace_their_copy(self):
        pairs = dict(identity.assignments({"brand": "Example", "model": "EX-2000 Pro"},
                                          {"ro.product.system.model": "Generic System",
                                           "ro.product.vendor.brand": ""}))
        self.assertEqual(pairs["ro.product.model"], "EX-2000 Pro")
        self.assertEqual(pairs["ro.product.vendor.model"], "EX-2000 Pro")
        self.assertEqual(pairs["ro.product.system.model"], "Generic System")
        self.assertEqual(pairs["ro.product.vendor.brand"], "Example")
        self.assertEqual(identity.PARTITION_PROPS["ro.build.product"], "device")
        for props in ({"ro.product.brand": "A"}, {"ro.serialno": "A"}, ["ro.product.system.model"],
                      {"ro.product.system.device": "two words"}):
            with self.assertRaises(ValueError, msg=props):
                identity.validate_props(props)

    def test_status_compares_saved_and_loaded_overrides(self):
        getprop = ("[ro.product.brand]: [XIAOMI]\n[ro.build.type]: [userdebug]\n"
                   "[ro.build.version.release]: [16]\n[ro.product.board]: []\n")
        unset = identity.status(CFG, BASE, getprop)
        self.assertFalse(unset["pending"])
        self.assertEqual(unset["current"]["brand"], "XIAOMI")
        self.assertIsNone(unset["current"]["board"])
        self.assertIsNone(unset["configured"]["brand"])
        self.assertEqual(unset["release"], "16")
        saved = CFG + "ro.product.brand = Example\nro.product.vendor.brand = Example\n"
        pending = identity.status(saved, BASE, getprop)
        self.assertTrue(pending["pending"])
        self.assertEqual(pending["configured"]["brand"], "Example")
        self.assertEqual(pending["partitions"], {})
        loaded = identity.status(saved, BASE + "ro.product.brand=Example\nro.product.vendor.brand=Example\n", getprop)
        self.assertFalse(loaded["pending"])
        self.assertTrue(identity.status(saved, BASE + "ro.product.brand=Example\n", getprop)["pending"])
        generic = saved + "ro.product.system.brand = generic\n"
        self.assertEqual(identity.status(generic, "", "")["partitions"], {"ro.product.system.brand": "generic"})
        # Removed but still loaded by the running start.
        self.assertTrue(identity.status(CFG, BASE + "ro.product.brand=Example\n", getprop)["pending"])


class IdentityHelperTests(unittest.TestCase):
    def files(self, directory):
        cfg, base, session = (Path(directory) / name for name in ("waydroid.cfg", "base.prop", "waydroid.prop"))
        cfg.write_text(CFG)
        base.write_text(BASE)
        session.write_text(BASE)
        return cfg, base, session

    def test_persist_writes_both_files_and_reset_restores_them(self):
        with tempfile.TemporaryDirectory() as directory:
            cfg, base, session = self.files(directory)
            with patch.object(berberis, "CFG", str(cfg)), patch.object(berberis, "BASE_PROP", str(base)):
                berberis.persist(identity.assignments(PHONE))
                cfg_text, base_text = cfg.read_text(), base.read_text()
                self.assertIn("ro.product.brand = Example\n", cfg_text)
                self.assertIn("ro.product.model = EX-2000 Pro\n", cfg_text)
                self.assertIn("ro.bootimage.build.fingerprint = " + PHONE["fingerprint"] + "\n", cfg_text)
                self.assertIn("ro.build.product=sample\n", base_text)
                self.assertIn("ro.vendor.build.type=user\n", base_text)
                self.assertTrue(cfg_text.startswith(CFG))
                self.assertTrue(base_text.startswith(BASE))
                self.assertEqual(identity.status(cfg_text, "", "")["configured"], PHONE)
                berberis.persist(identity.assignments(PHONE, {"ro.product.system.model": "Generic System"}))
                self.assertIn("ro.product.system.model=Generic System\n", base.read_text())
                self.assertIn("ro.product.vendor.model=EX-2000 Pro\n", base.read_text())
                saved = identity.status(cfg.read_text(), "", "")
                self.assertEqual(saved["partitions"], {"ro.product.system.model": "Generic System"})
                self.assertEqual(saved["configured"], PHONE)
                berberis.persist(identity.assignments({"brand": "Example"}))
                self.assertEqual(identity.status(cfg.read_text(), "", "")["configured"]["model"], None)
                self.assertNotIn("ro.product.vendor.model", base.read_text())
                berberis.persist(identity.assignments({}))
                self.assertEqual(cfg.read_text(), CFG)
                self.assertEqual(base.read_text(), BASE)

    def test_helper_saves_and_reports(self):
        with tempfile.TemporaryDirectory() as directory:
            cfg, base, session = self.files(directory)
            with patch.object(berberis, "CFG", str(cfg)), patch.object(berberis, "BASE_PROP", str(base)), \
                    patch.object(berberis, "SESSION_PROP", str(session)), \
                    patch.object(berberis.os, "geteuid", return_value=0), \
                    patch.object(berberis, "container_state", return_value="RUNNING"), \
                    patch.object(berberis.os.environ, "clear"), patch.object(berberis.os.environ, "update"), \
                    patch("builtins.print") as output:
                self.assertEqual(berberis.privileged_main(["identity", "set", "brand", "Example",
                                                           "ro.product.system.brand", "generic"]), 0)
                result = json.loads(output.call_args[0][0])
                self.assertEqual(result["identity"]["configured"]["brand"], "Example")
                self.assertEqual(result["identity"]["partitions"], {"ro.product.system.brand": "generic"})
                self.assertTrue(result["identity"]["pending"])
                self.assertTrue(result["running"])
                self.assertEqual(berberis.privileged_main(["identity", "set", "brand", "50%"]), 1)
                self.assertIn("ASCII", json.loads(output.call_args[0][0])["error"])
                self.assertIn("ro.product.brand=Example\n", base.read_text())

    def test_helper_refuses_without_root(self):
        with patch.object(berberis.os, "geteuid", return_value=1000), \
                patch.object(berberis, "persist") as persist, patch("builtins.print") as output:
            self.assertEqual(berberis.privileged_main(["identity", "set", "brand", "Example"]), 1)
            persist.assert_not_called()
        self.assertIn("授权", json.loads(output.call_args[0][0])["error"])

    def test_set_identity_calls_the_helper(self):
        with patch.object(berberis, "call", return_value={"identity": {}}) as call:
            berberis.set_identity({"brand": "Example", "model": ""})
        call.assert_called_once_with(["identity", "set", "brand", "Example"], timeout=60)
        with patch.object(berberis, "call", return_value={"identity": {}}) as call:
            berberis.set_identity({"brand": "Example"}, {"ro.product.system.brand": "generic"})
        call.assert_called_once_with(["identity", "set", "brand", "Example", "ro.product.system.brand", "generic"],
                                     timeout=60)
        with self.assertRaises(ValueError):
            berberis.set_identity({"brand": "a%b"})


if __name__ == "__main__":
    unittest.main()
