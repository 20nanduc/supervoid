"""Display-only objective contracts; no live catalog or execution."""
import unittest
from dataclasses import replace
from supervoid_engine_backend.projects import Invalid
from supervoid_engine_backend.objective_catalog_candidate import (
    Maturity,ObjectiveCard,ObjectiveCatalog,Property,TechniqueReference)


def card(identifier="OBJ-1", revision="v1", prop=Property.INTEGRITY):
    return ObjectiveCard(identifier,revision,prop,"Can a restricted actor modify the record?",
        "Only the stated synthetic resource and boundary.",
        ("Declared actor identity","Independent observation"),
        (TechniqueReference("TECH-1","source-v1","Recorded research association"),),
        "a"*64,Maturity.SYNTHETIC)


class ObjectiveCatalogTests(unittest.TestCase):
    def test_exact_lookup_and_distinct_objectives_with_shared_technique(self):
        catalog = ObjectiveCatalog((card(),card("OBJ-2",prop=Property.CONFIDENTIALITY)))
        self.assertEqual(len(catalog.list()),2)
        self.assertEqual(len(catalog.list(Property.INTEGRITY)),1)
        self.assertEqual(catalog.get("OBJ-1","v1")["objective_id"],"OBJ-1")
        self.assertIsNone(catalog.get("OBJ-1","v2"))

    def test_never_authorizes_creation_or_execution(self):
        for maturity in Maturity:
            data=ObjectiveCatalog((replace(card(),maturity=maturity),)).get("OBJ-1","v1")
            self.assertFalse(data["assessment_creation_authorized"])
            self.assertFalse(data["execution_authorized"])
            self.assertEqual(data["applicability"],"undetermined")

    def test_public_payload_does_not_mutate_internal_card(self):
        c=card()
        data=c.public()
        data["prerequisites"].append("forged")
        data["techniques"][0]["technique_id"]="forged"
        self.assertEqual(c.public()["prerequisites"],["Declared actor identity","Independent observation"])
        self.assertEqual(c.public()["techniques"][0]["technique_id"],"TECH-1")

    def test_duplicates_and_mutable_collections_refused(self):
        with self.assertRaises(Invalid): ObjectiveCatalog((card(),card()))
        with self.assertRaises(Invalid): ObjectiveCatalog([card()])
        with self.assertRaises(Invalid): replace(card(),prerequisites=("same","same"))
        with self.assertRaises(Invalid): replace(card(),techniques=card().techniques*2)
        with self.assertRaises(Invalid): replace(card(),prerequisites=["mutable"])

    def test_bad_metadata_and_untrusted_filters_refused(self):
        for change in ({"source_digest":"x"*64},{"question":" "},{"scope":"line\nsecret"},
                       {"property":"integrity"},{"maturity":"ready"},{"revision":"../v1"},
                       {"techniques":("not-a-technique",)}):
            with self.subTest(change=change),self.assertRaises(Invalid):
                replace(card(),**change)
        with self.assertRaises(Invalid): ObjectiveCatalog((card(),)).list("integrity")
        with self.assertRaises(Invalid): ObjectiveCatalog((card(),)).get("OBJ-1",None)


if __name__=="__main__": unittest.main()
