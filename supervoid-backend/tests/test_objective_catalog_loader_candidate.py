"""The catalog loader accepts explicit metadata; it never executes wheel code."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from supervoid_engine_backend.objective_catalog_candidate import Maturity, Property
from supervoid_engine_backend.objective_catalog_loader_candidate import (
    MAX_SOURCES, WheelObjectiveSource, load_catalog)
from supervoid_engine_backend.objective_wheel_reader_candidate import ReviewedPresentation
from supervoid_engine_backend.projects import Invalid


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":")).encode("ascii")


class CatalogLoaderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.marker = Path(self.tmp.name) / "must-not-execute"

    def source(self, ident, prop=Property.INTEGRITY):
        objective = {"id": ident, "technique": "TECH-1", "source_version": "2026.01"}
        digest = sha256(canonical(objective)).hexdigest()
        payload = canonical({"objective": objective, "objective_digest": digest, "knowledge_digest": "a" * 64})
        out = BytesIO()
        with ZipFile(out, "w") as archive:
            archive.writestr("demo/objective.json", payload)
            archive.writestr("demo-1.dist-info/METADATA", "Name: demo\nVersion: 1\n")
            archive.writestr("demo/__init__.py", f"open({str(self.marker)!r}, 'w').write('executed')")
        path = Path(self.tmp.name) / (ident + ".whl")
        path.write_bytes(out.getvalue())
        presentation = ReviewedPresentation(ident, digest, "v1", prop,
            "Can the restricted actor change the resource?", "Synthetic scope only.",
            ("Isolated target state", "Independent observation"), Maturity.SYNTHETIC)
        return WheelObjectiveSource(path, sha256(out.getvalue()).hexdigest(),
                                    "demo", "1", "demo/objective.json", presentation)

    def test_multiple_sources_are_filtered_without_executing_code(self):
        first = self.source("OBJ-1")
        second = self.source("OBJ-2", Property.CONFIDENTIALITY)
        catalog = load_catalog((first, second))
        self.assertEqual([item["objective_id"] for item in catalog.list()], ["OBJ-1", "OBJ-2"])
        self.assertEqual(len(catalog.list(Property.CONFIDENTIALITY)), 1)
        for item in catalog.list():
            self.assertFalse(item["assessment_creation_authorized"])
            self.assertFalse(item["execution_authorized"])
            self.assertEqual(item["applicability"], "undetermined")
        self.assertFalse(self.marker.exists())

    def test_invalid_second_source_refuses_entire_snapshot(self):
        first, second = self.source("OBJ-1"), self.source("OBJ-2")
        for changed in (replace(second, expected_wheel_sha256="0" * 64),
                        replace(second, expected_name="different"),
                        replace(second, presentation=replace(second.presentation, objective_id="OBJ-3"))):
            with self.subTest(changed=changed), self.assertRaises(Invalid):
                load_catalog((first, changed))
        self.assertFalse(self.marker.exists())

    def test_duplicate_identity_and_revision_refused(self):
        source = self.source("OBJ-1")
        with self.assertRaises(Invalid):
            load_catalog((source, source))

    def test_sources_must_be_explicit_bounded_and_immutable(self):
        source = self.source("OBJ-1")
        for value in ((), [source], (source,) * (MAX_SOURCES + 1), (source, object())):
            with self.subTest(value=type(value)), self.assertRaises(Invalid):
                load_catalog(value)

    def test_missing_and_changed_wheel_refused(self):
        source = self.source("OBJ-1")
        source.wheel_path.write_bytes(b"changed")
        with self.assertRaises(Invalid):
            load_catalog((source,))
        source.wheel_path.unlink()
        with self.assertRaises(Invalid):
            load_catalog((source,))


if __name__ == "__main__":
    unittest.main()
