"""Live dispatch settles the backend evidence matrix through the Router."""

import os
import unittest
from itertools import count, product
from pathlib import Path
from unittest.mock import patch

from gen2.app.live import ScratchBatch
from gen2.core.canonical import bytes_digest
from gen2.core.control import ControlUnavailable
from gen2.core.evidence_media import evidence_name
from gen2.supervisor import docker_cli
from gen2.supervisor.isolation import LiveProfileRefused
from gen2.supervisor.supervisor import MAX_EVIDENCE, MAX_EVIDENCE_BYTES
from gen2.tests.supervisor_fixtures import succeed
from gen2.tests import router_fixtures as rf
from gen2.tests import test_supervisor_live as live

BINARY, JSON, NDJSON = "application/octet-stream", "application/json", "application/x-ndjson"
MEDIA = {
    "stdout": BINARY,  # DockerCLI calls this ref "events".
    "diagnostics": BINARY,
    "outcome": JSON,
    "judgment": JSON,
    "fixture": JSON,
    "access": NDJSON,
    "usage": JSON,
}
CASES = (
    "empty", "absent", "duplicate-same-media", "duplicate-cross-media",
    "size-exact", "size-first-over", "size-after-break",
    "name-exact", "name-over", "directory-error",
)
DATA = b'{"probe": 1}\n'
REQUIRED = ("outcome", "judgment", "fixture", "access")


def name(ref):
    return evidence_name(ref["content_hash"], ref["media_type"])


class NamedHandoff(unittest.TestCase):
    def test_named_refs_at_job_end(self):
        for passed, kind, case in product((False, True), MEDIA, CASES):
            with self.subTest(end="passed" if passed else "failed", ref=kind, case=case):
                self.check_end(passed, kind, case)
        for passed, kind, case in product((False, True), REQUIRED, ("source-empty", "source-absent")):
            if not passed and kind == "judgment":
                continue  # The backend never opens a failed runner's judgment.
            with self.subTest(end="passed" if passed else "failed", ref=kind, case=case):
                self.check_end(passed, kind, case)

    def check_end(self, passed, kind, case):
        world = live.ContainedEnd()
        world.setUp()
        try:
            source_refusal = case.startswith("source-")
            supervisor = world.live_supervisor()
            steps = succeed() if passed and not source_refusal else [{"op": "exit", "code": 2}]
            job = world.prepare(supervisor, steps=steps)
            if source_refusal:
                self.refuse_source(world, job, kind, case.removeprefix("source-"))
                refs = []
            else:
                refs = self.publish_refs(world, job, kind, case)

            iterdir = Path.iterdir

            def list_directory(path):
                if case == "directory-error" and path == job.scratch:
                    raise PermissionError("cannot enumerate scratch")
                return iterdir(path)

            with patch.object(Path, "iterdir", list_directory), patch.object(
                docker_cli, "contain_job", side_effect=AssertionError("unexpected containment")
            ):
                end = live.LiveStart.drive(world, supervisor)

            self.assertEqual(len(world.audit("dispatch_authorized")), 1)
            incidents = supervisor.incidents()
            self.assertEqual(incidents, [])
            (result,) = world.audit("dispatch_result")
            self.assertEqual((result["charge_minor_units"], result["trial_stopped"]), (400, False))
            self.assertEqual(world.journal().get("settled"), end)
            expected = {"absent": "payload_missing", "duplicate-cross-media": "payload_invalid"}.get(case)
            if expected:
                self.assertEqual(end, "failed")
                refusal = result["evidence"]["refusal"]
                self.assertEqual((refusal["status"], refusal["reason"]), ("refused", expected))
                self.assertEqual(result["response"]["refusal"], refusal)
                self.assertEqual(result["evidence"]["artifacts"], [world.journal()["collected"]["record"]])
                self.assertEqual(world.value("SELECT failure_class FROM invocations WHERE invocation_id = ?", live.MAIN), "result_rejected")
            else:
                self.assertEqual(result["evidence"]["artifacts"], [*refs, world.journal()["collected"]["record"]])
                self.assertEqual(end, "committed" if passed and not source_refusal else "failed")
        finally:
            world.doCleanups()
            world.tearDown()

    def test_invalid_named_evidence_stays_refused_after_a_lost_reply(self):
        for case in ("unreadable", "wrong-digest", "wrong-size", "missing-with-spooled-copy", "other-topic-media"):
            with self.subTest(case=case):
                world = live.LiveWorld()
                world.setUp()
                try:
                    self.check_invalid_and_replay(world, case)
                finally:
                    world.doCleanups()
                    world.tearDown()

    def check_invalid_and_replay(self, world, case):
        supervisor = world.live_supervisor()
        job = world.prepare(supervisor)
        ref = ScratchBatch(job.scratch).stage(DATA, JSON)
        leaf = job.scratch / name(ref)
        if case == "unreadable":
            leaf.unlink()
            leaf.symlink_to("elsewhere")
        elif case == "wrong-digest":
            leaf.write_bytes(b"!" * len(DATA))
        elif case == "wrong-size":
            ref["size_bytes"] += 1
        elif case == "missing-with-spooled-copy":
            world.spool.stage(rf.TOPIC, DATA, JSON)
            leaf.unlink()
        else:
            other = world.spool.stage(rf.OTHER, DATA, BINARY)
            world.x("INSERT INTO artifacts (content_hash, size_bytes, media_type, topic_id, staged_at) VALUES (?, ?, ?, ?, ?)",
                    other["content_hash"], other["size_bytes"], BINARY, rf.OTHER, world.clock())
        world.finish_backend(job, refs=[ref])
        replies = []

        def record(request):
            replies.append(world.router.record_dispatch_result(request))
            if len(replies) == 1:
                raise ControlUnavailable("lost dispatch result reply")
            return replies[-1]

        with patch.object(world.control, "record_dispatch_result", record):
            self.assertEqual(live.LiveStart.drive(world, supervisor), "failed")
        self.assertEqual([r["status"] for r in replies], ["recorded", "replayed"])
        expected = "payload_missing" if case == "missing-with-spooled-copy" else "payload_invalid"
        self.assertEqual(replies[0]["refusal"], replies[1]["refusal"])
        self.assertEqual(replies[0]["refusal"]["reason"], expected)
        (result,) = world.audit("dispatch_result")
        self.assertFalse(result["trial_stopped"])
        self.assertEqual(supervisor.incidents(), [])

    def publish_refs(self, world, job, kind, case):
        batch = ScratchBatch(job.scratch)
        ref = batch.stage(b"" if case == "empty" else DATA, MEDIA[kind], kind)
        refs = [ref]
        if case == "duplicate-same-media":
            refs.append(batch.stage(DATA, MEDIA[kind]))
        elif case == "duplicate-cross-media":
            refs.append(batch.stage(DATA, JSON if MEDIA[kind] == BINARY else BINARY))

        # Put the unnamed files before the named ref in scratch order.
        if case.startswith("size-"):
            first = world.spool.max_artifact_bytes
            second = MAX_EVIDENCE_BYTES - first - (len(DATA) if case == "size-exact" else 0)
            padding = [b"\0" * first, b" " * second]
            if case == "size-after-break":
                padding.append(b"\n")
            for data in padding:
                self.add_earlier_file(job.scratch, ref, data)
        elif case.startswith("name-"):
            remaining = MAX_EVIDENCE - (case == "name-exact")
            for serial in count():
                data = f"scratch padding {serial}".encode()
                if bytes_digest(data) < ref["content_hash"]:
                    self.add_earlier_file(job.scratch, ref, data)
                    remaining -= 1
                    if remaining == 0:
                        break

        world.finish_backend(job, refs=refs)
        if case == "absent":
            (job.scratch / name(ref)).unlink()  # Loss after the backend named it.
        return refs

    def add_earlier_file(self, scratch, ref, data):
        earlier = evidence_name(bytes_digest(data), "text/plain")
        self.assertLess(earlier, name(ref))
        (scratch / earlier).write_bytes(data)

    def refuse_source(self, world, job, kind, state):
        """Use the real fixed-file collector and containment with the harness's fake CLI."""
        plan = job.read("docker-plan.json")
        generation = plan["generation"]
        source = world.root / "source" / generation
        source.mkdir(parents=True)
        if state == "empty":
            (source / ("access.jsonl" if kind == "access" else f"{kind}.json")).touch()
        info = source.stat()
        fd = os.open(source.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            with self.assertRaisesRegex(LiveProfileRefused, f"^collection_{state}$"):
                ScratchBatch(job.scratch).collect(
                    fd, generation, (info.st_dev, info.st_ino), writers_ended=True, kind=kind
                )
        finally:
            os.close(fd)

        job.write("docker-plan.json", {**plan, "fixture": {"Id": world.FIXTURE}})
        job.write("docker.json", {})
        job.write("docker-attempt.json", {"origin": plan["origin"]})
        calls = world.contain(job, seconds_after_deadline=-1)
        try:
            docker_cli.contain_job(job)
        finally:
            world.doCleanups()
        self.assertEqual(calls, [("kill", world.FIXTURE), ("rm", "-f", world.FIXTURE)])
        complete = job.read("docker-complete.json")
        self.assertEqual(complete["refs"], [])
        self.assertEqual(complete["disposition"], {
            "disposition": "unknown", "reason": "contained_without_collection",
        })
