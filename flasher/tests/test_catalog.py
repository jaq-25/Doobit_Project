import json
import tempfile
import unittest
from pathlib import Path

import catalog
from tests.fixtures import make_merged_image


def publish(directory: Path, fw_id="afl", version="1.0.0", seed=1, **overrides):
    """Write one image + a one-entry catalogue the way the tool would."""
    data = make_merged_image(seed=seed)
    name = f"doobit-{fw_id}-{version}.bin"
    (directory / name).write_bytes(data)
    entry = catalog.Firmware(fw_id, fw_id.upper(), "A league", version, name, catalog.sha256_of(data),
                             len(data), "2026-10-26")
    entry = catalog.Firmware(**{**entry.__dict__, **overrides})
    catalog.save_catalog(directory, [entry])
    return entry, data


class ValidateImageTests(unittest.TestCase):
    def test_good_image_has_no_problems(self):
        self.assertEqual(catalog.validate_merged_image(make_merged_image()), [])

    def test_wrong_chip_is_rejected(self):
        problems = catalog.validate_merged_image(make_merged_image(chip_id=0x0005))
        self.assertTrue(any("ESP32-S3" in p for p in problems))

    def test_app_only_file_is_rejected_with_advice(self):
        problems = catalog.validate_merged_image(make_merged_image(partition_table=False))
        self.assertTrue(any("esptool merge-bin" in p for p in problems))

    def test_missing_app_is_rejected(self):
        problems = catalog.validate_merged_image(make_merged_image(app_present=False))
        self.assertTrue(any("app is missing" in p for p in problems))

    def test_tiny_and_empty_files_are_rejected(self):
        self.assertTrue(catalog.validate_merged_image(b""))
        self.assertTrue(catalog.validate_merged_image(b"\xe9" * 64))

    def test_text_file_is_rejected(self):
        self.assertTrue(catalog.validate_merged_image(b"<html>" * 20000))


class LoadCatalogTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def test_missing_catalogue_is_reported(self):
        usable, problems = catalog.load_catalog(self.dir)
        self.assertEqual(usable, [])
        self.assertTrue(problems)

    def test_good_entry_loads(self):
        entry, _ = publish(self.dir)
        usable, problems = catalog.load_catalog(self.dir)
        self.assertEqual(problems, [])
        self.assertEqual(usable, [entry])

    def test_tampered_file_is_left_out(self):
        entry, data = publish(self.dir)
        (self.dir / entry.file).write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
        usable, problems = catalog.load_catalog(self.dir)
        self.assertEqual(usable, [])
        self.assertTrue(any("SHA-256" in p for p in problems))

    def test_truncated_file_is_left_out(self):
        entry, data = publish(self.dir)
        (self.dir / entry.file).write_bytes(data[:5000])
        usable, problems = catalog.load_catalog(self.dir)
        self.assertEqual(usable, [])
        self.assertTrue(problems)

    def test_missing_file_is_left_out(self):
        entry, _ = publish(self.dir)
        (self.dir / entry.file).unlink()
        usable, problems = catalog.load_catalog(self.dir)
        self.assertEqual((usable, len(problems)), ([], 1))

    def test_one_bad_entry_does_not_hide_the_good_one(self):
        good, _ = publish(self.dir, "afl", seed=1)
        bad_data = make_merged_image(seed=2, chip_id=0x0005)
        (self.dir / "doobit-nba-1.0.0.bin").write_bytes(bad_data)
        bad = catalog.Firmware("nba", "NBA", "x", "1.0.0", "doobit-nba-1.0.0.bin",
                               catalog.sha256_of(bad_data), len(bad_data), "2026-10-26")
        catalog.save_catalog(self.dir, [good, bad])
        usable, problems = catalog.load_catalog(self.dir)
        self.assertEqual([f.id for f in usable], ["afl"])
        self.assertTrue(any("nba" in p for p in problems))

    def test_path_traversal_in_file_name_is_refused(self):
        entry, _ = publish(self.dir)
        doc = json.loads((self.dir / "catalog.json").read_text())
        doc["firmware"][0]["file"] = "../../etc/passwd"
        (self.dir / "catalog.json").write_text(json.dumps(doc))
        usable, problems = catalog.load_catalog(self.dir)
        self.assertEqual(usable, [])
        self.assertTrue(any("'file'" in p for p in problems))

    def test_bad_ids_are_refused(self):
        for bad in ("../x", "A", "a b", "", "x" * 40):
            with self.subTest(bad=bad):
                publish(self.dir, id=bad)
                usable, _ = catalog.load_catalog(self.dir)
                self.assertEqual(usable, [])

    def test_wrong_chip_catalogue_is_refused(self):
        publish(self.dir)
        doc = json.loads((self.dir / "catalog.json").read_text())
        doc["chip"] = "ESP32"
        (self.dir / "catalog.json").write_text(json.dumps(doc))
        self.assertEqual(catalog.load_catalog(self.dir)[0], [])

    def test_duplicate_ids_keep_the_first(self):
        entry, _ = publish(self.dir)
        catalog.save_catalog(self.dir, [entry, entry])
        usable, problems = catalog.load_catalog(self.dir)
        self.assertEqual(len(usable), 1)
        self.assertTrue(any("duplicate" in p for p in problems))

    def test_garbage_catalogue_does_not_crash(self):
        (self.dir / "catalog.json").write_text("{not json")
        self.assertEqual(catalog.load_catalog(self.dir)[0], [])


class ManifestTests(unittest.TestCase):
    def test_manifest_shape(self):
        fw = catalog.Firmware("afl", "AFL", "d", "1.2.3", "doobit-afl-1.2.3.bin", "0" * 64, 10, "2026-10-26")
        m = catalog.manifest_for(fw)
        self.assertEqual(m["name"], "Doobit AFL")
        self.assertEqual(m["version"], "1.2.3")
        self.assertEqual(m["new_install_improv_wait_time"], 0)
        self.assertEqual(m["builds"], [{"chipFamily": "ESP32-S3",
                                        "parts": [{"path": "/firmware/doobit-afl-1.2.3.bin", "offset": 0}]}])


if __name__ == "__main__":
    unittest.main()
