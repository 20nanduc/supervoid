"""Bounded metadata reading using synthetic wheels only; no wheel execution."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest
import warnings
from zipfile import ZipFile, ZIP_DEFLATED
from supervoid_engine_backend.projects import Invalid
from supervoid_engine_backend.objective_catalog_candidate import Property, Maturity
from supervoid_engine_backend.objective_wheel_reader_candidate import (
    ReviewedPresentation, read_objective_card)


def canonical(value):
    return json.dumps(value,sort_keys=True,ensure_ascii=True,separators=(",",":")).encode("ascii")


class WheelReaderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)/"metadata.whl"
        self.marker = Path(self.tmp.name)/"must-not-execute"
        self.objective = {"id":"OBJ-1","technique":"TECH-1","source_version":"2026.01"}
        self.digest = sha256(canonical(self.objective)).hexdigest()
        self.presentation = ReviewedPresentation("OBJ-1",self.digest,"v1",Property.INTEGRITY,
            "Can a restricted actor modify the resource?","Synthetic resources only.",
            ("Declared expectation","Independent evidence"),Maturity.SYNTHETIC)
        self.kwargs = dict(expected_name="demo-engine",expected_version="0.1.1",
                           descriptor_path="demo/objective.json",presentation=self.presentation)

    def wheel(self, *, descriptor=None, metadata=None, extras=()):
        payload = descriptor if descriptor is not None else canonical(
            {"objective":self.objective,"objective_digest":self.digest,"knowledge_digest":"a"*64})
        out=BytesIO()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore",UserWarning)
            with ZipFile(out,"w",ZIP_DEFLATED) as z:
                z.writestr("demo/objective.json",payload)
                z.writestr("demo-0.1.1.dist-info/METADATA",metadata or b"Name: demo-engine\nVersion: 0.1.1\n")
                z.writestr("demo/__init__.py",f"open({str(self.marker)!r},'w').write('executed')")
                for name,value in extras: z.writestr(name,value)
        self.path.write_bytes(out.getvalue())
        return sha256(out.getvalue()).hexdigest()

    def read(self,pin,**overrides):
        return read_objective_card(self.path,expected_wheel_sha256=pin,**(self.kwargs|overrides))

    def test_numeric_versions_and_no_wheel_code_execution(self):
        result=self.read(self.wheel()).public()
        self.assertEqual(result["objective_id"],"OBJ-1")
        self.assertEqual(result["techniques"][0]["source_version"],"2026.01")
        self.assertFalse(result["execution_authorized"])
        self.assertFalse(result["assessment_creation_authorized"])
        self.assertFalse(self.marker.exists())

    def test_wrong_pin_and_metadata_refused(self):
        pin=self.wheel()
        with self.assertRaises(Invalid): self.read("0"*64)
        with self.assertRaises(Invalid): self.read(pin,expected_name="other-engine")
        with self.assertRaises(Invalid): self.read(pin,expected_version="0.2.0")
        with self.assertRaises(Invalid): self.read("NOT-A-PIN")

    def test_duplicate_archive_members_and_case_collision_refused(self):
        for extras in ((("demo/objective.json",b"{}"),),
                       (("DEMO/OBJECTIVE.JSON",b"{}"),),
                       (("other.dist-info/METADATA",b"Name: x"),)):
            with self.subTest(extras=extras),self.assertRaises(Invalid):
                self.read(self.wheel(extras=extras))

    def test_duplicate_json_and_invalid_descriptor_refused(self):
        for payload in (b'{"objective":{},"objective":{}}',b'{"objective":NaN}',
                        b"\xff",b"{}"):
            with self.subTest(payload=payload),self.assertRaises(Invalid):
                self.read(self.wheel(descriptor=payload))

    def test_presentation_must_match_exact_objective_digest_and_identity(self):
        pin=self.wheel()
        for change in ({"objective_id":"OBJ-2"},{"objective_digest":"b"*64}):
            with self.subTest(change=change),self.assertRaises(Invalid):
                self.read(pin,presentation=replace(self.presentation,**change))

    def test_changed_objective_refused_even_when_wheel_pin_matches(self):
        altered={"objective":self.objective|{"technique":"TECH-2"},
                 "objective_digest":self.digest,"knowledge_digest":"a"*64}
        with self.assertRaises(Invalid): self.read(self.wheel(descriptor=canonical(altered)))

    def test_unsafe_paths_and_oversized_metadata_refused(self):
        pin=self.wheel()
        for value in ("../demo/objective.json","/demo/objective.json","demo\\objective.json"):
            with self.subTest(path=value),self.assertRaises(Invalid):
                self.read(pin,descriptor_path=value)
        with self.assertRaises(Invalid):
            self.read(self.wheel(descriptor=b" "*65537))

    def test_duplicate_name_or_version_metadata_refused(self):
        for metadata in (b"Name: demo-engine\nName: demo-engine\nVersion: 0.1.1\n",
                         b"Name: demo-engine\nVersion: 0.1.1\nVersion: 0.1.1\n"):
            with self.subTest(metadata=metadata),self.assertRaises(Invalid):
                self.read(self.wheel(metadata=metadata))


if __name__ == "__main__": unittest.main()
