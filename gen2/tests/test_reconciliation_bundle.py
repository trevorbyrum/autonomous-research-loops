"""Validate the literal export-bundle/2 fixture and its schema guards."""

import copy
import json
import unittest

from gen2.router.schemas import SCHEMA_DIR, SchemaSet

SCHEMA_NAME = "export-bundle-v2.schema.json"
SCHEMA_PATH = SCHEMA_DIR / SCHEMA_NAME
FIXTURE_PATH = SCHEMA_DIR / "examples/export-bundle-v2/valid-unresolved-contradiction.json"


class BundleTest(unittest.TestCase):
    def setUp(self):
        self.bundle = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))["instance"]
        self.schemas = SchemaSet(extra={SCHEMA_NAME: json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))})

    def test_literal_fixture_is_valid(self):
        self.assertEqual(self.schemas.errors(self.bundle, SCHEMA_NAME), [])

    def assert_rejected_at(self, path, value):
        candidate = value
        if path:
            candidate = copy.deepcopy(self.bundle)
            parent = candidate
            for key in path[:-1]:
                parent = parent[key]
            parent[path[-1]] = value
        self.assertTrue(self.schemas.errors(candidate, SCHEMA_NAME), (path, value))

    def test_schema_guards(self):
        assessment = self.bundle["obligations"][0]
        for path, value in (
            ((), {**self.bundle, "invented": 1}),
            (("obligations", 0, "disposition"), "not_supported"),
            (("obligations", 4, "confidence"), assessment["confidence"]),
            (("obligations", 0, "confidence", "probability"), 0.9),
            (("reconciliation_history", "registry_dispositions", 0, "disposition"), "park"),
            (("obligations", 0, "state"), "open"),
            (("obligations", 0, "disposition"), "open"),
        ):
            self.assert_rejected_at(path, value)

        for field in ("invocation_id", "evidence_refs", "supersedes_id", "reason", "contract_content_hash"):
            self.assert_rejected_at(("obligations", 0), {k: v for k, v in assessment.items() if k != field})

        history = "reconciliation_history"
        paths = (
            (), ("completion",), ("obligations", 0), (history,),
            *((history, key, 0) for key in (
                "semantic_assessments", "source_lineage", "source_lifecycle", "registry_dispositions", "amendment_impacts",
            )),
            (history, "amendment_impacts", 0, "standing", 0),
        )
        for path in paths:
            original = self.bundle
            for key in path:
                original = original[key]
            self.assert_rejected_at(path, "not an object")
            self.assert_rejected_at(path, {**original, "invented": 1})
            for field in (key for key in original if key not in {"disposition", "state"}):
                self.assert_rejected_at(path, {k: v for k, v in original.items() if k != field})
