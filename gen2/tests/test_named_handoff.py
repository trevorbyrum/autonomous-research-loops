"""Live dispatch settles the backend evidence matrix through the Router."""

import errno
import os
import unittest
from itertools import count, product
from pathlib import Path
from unittest.mock import patch

from gen2.app.live import ScratchBatch
from gen2.core.canonical import bytes_digest, canonical_bytes
from gen2.core.control import ControlUnavailable
from gen2.core.evidence_media import evidence_name
from gen2.supervisor import docker_cli
from gen2.supervisor.isolation import LiveProfileRefused
from gen2.store.api import open_store
from gen2.supervisor.spool import Spool
from gen2.supervisor.supervisor import MAX_EVIDENCE, MAX_EVIDENCE_BYTES
from gen2.tests.supervisor_fixtures import succeed
from gen2.tests.test_registry_dispositions import example_disposition
from gen2.tests import router_fixtures as rf
from gen2.tests import test_supervisor_live as live
from gen2.tests import test_supervisor_recorder as recording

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

    def test_restart_cuts_and_post_save_spool_loss(self):
        cuts = ("first_ref", "handoff_saved", "router_committed", "recorded_saved")
        for cut, missing in [*product(cuts, (False, True)), ("handoff_saved", "spool"), ("handoff_saved", "scratch"), ("router_committed", "scratch")]:
            with self.subTest(cut=cut, missing=missing):
                world = live.LiveWorld()
                world.setUp()
                try:
                    self.check_restart(world, cut, missing)
                finally:
                    world.doCleanups()
                    world.tearDown()

    def check_restart(self, world, cut, missing):
        class Interrupted(BaseException):
            pass

        supervisor = world.live_supervisor()
        job = world.prepare(supervisor)
        batch = ScratchBatch(job.scratch)
        first = batch.stage(DATA, JSON)
        second = batch.stage(b"second named ref", BINARY)
        world.finish_backend(job, refs=(first, second))
        if missing is True:
            (job.scratch / name(second)).unlink()
        stage, save, record = world.spool.stage, supervisor._save, world.router.record_dispatch_result

        def staged(topic, data, media):
            ref = stage(topic, data, media)
            if cut == "first_ref" and ref == first:
                raise Interrupted
            return ref

        def saved(target, journal):
            save(target, journal)
            dispatch = journal.get("dispatch") or {}
            if cut == "recorded_saved" and dispatch.get("recorded"):
                raise Interrupted
            if cut == "handoff_saved" and (journal.get("refused") or (journal.get("collected") or {}).get("evidence")):
                raise Interrupted

        def committed(request):
            result = record(request)
            if cut == "router_committed":
                self.assertEqual(result["status"], "recorded")
                raise Interrupted
            return result

        with patch.object(world.spool, "stage", staged), patch.object(supervisor, "_save", saved), patch.object(
            world.control, "record_dispatch_result", committed
        ), self.assertRaises(Interrupted):
            live.LiveStart.drive(world, supervisor)

        if missing in ("spool", "scratch"):
            (world.spool.root / rf.TOPIC / second["content_hash"].removeprefix("sha256:")).unlink()
        if missing == "scratch":
            (job.scratch / name(second)).unlink()

        prior = world.audit("dispatch_result")
        world.store.close()
        world.store = open_store(world.root / "store.sqlite3")
        world.spool = Spool(world.spool.root)
        world.control.router = world.router = world.make_router()
        reopened = world.live_supervisor()
        reopened.recover()
        refused = missing is True or (cut == "handoff_saved" and missing == "scratch")
        result = self.check_settled(world, reopened, "failed" if refused else "committed")
        if prior:
            self.assertEqual([result], prior)
        if refused:
            self.assertEqual(result["response"]["refusal"]["reason"], "payload_missing")
            self.assertEqual(result["evidence"]["artifacts"], [world.journal()["collected"]["record"]])
        else:
            self.assertEqual(result["evidence"]["artifacts"], [first, second, world.journal()["collected"]["record"]])

    def check_settled(self, world, supervisor, state):
        self.assertEqual(live.LiveStart.drive(world, supervisor), state)
        self.assertEqual(world.journal()["settled"], state)
        self.assertEqual(world.value("SELECT state FROM invocations WHERE invocation_id = ?", live.MAIN), state)
        self.assertEqual(supervisor.incidents(), [])
        (intent,) = world.audit("dispatch_authorized")
        (result,) = world.audit("dispatch_result")
        self.assertEqual((result["charge_minor_units"], result["response"]["charge_state"]), (intent["upper_minor_units"], "worst_case"))
        return result

    def test_full_spool_after_the_charge_is_an_incident_until_space_is_freed(self):
        world = live.LiveWorld()
        world.setUp()
        try:
            supervisor = world.live_supervisor()
            job = world.prepare(supervisor)
            ref = ScratchBatch(job.scratch).stage(DATA, JSON)
            world.finish_backend(job, refs=[ref])
            (job.scratch / name(ref)).unlink()  # A refused end stages one more record after the charge.
            quota, record = world.spool.quota_bytes, world.router.record_dispatch_result

            def fill(request):
                reply = record(request)
                world.spool.quota_bytes = world.spool.usage()
                return reply

            with patch.object(world.control, "record_dispatch_result", fill):
                self.assertEqual(live.LiveStart.drive(world, supervisor), "stalled")
            self.assertEqual([i["kind"] for i in supervisor.incidents()], ["durable_write_failed"])
            self.assertEqual(len(world.audit("dispatch_result")), 1)
            self.assertIsNone(world.journal().get("settled"))
            world.spool.quota_bytes = quota
            supervisor.recover()
            self.check_settled(world, supervisor, "failed")
        finally:
            world.doCleanups()
            world.tearDown()

    def test_full_spool_before_the_charge_is_not_charged_to_the_file(self):
        for fault in ("quota", "enospc"):
            with self.subTest(fault=fault):
                world = live.LiveWorld()
                world.setUp()
                try:
                    supervisor = world.live_supervisor()
                    job = world.prepare(supervisor)
                    ref = ScratchBatch(job.scratch).stage(DATA, JSON)
                    world.finish_backend(job, refs=[ref])
                    quota, stage = world.spool.quota_bytes, world.spool.stage

                    def full(topic, data, media):
                        if data == DATA:
                            if fault == "enospc":
                                raise OSError(errno.ENOSPC, "no space left on device")
                            world.spool.quota_bytes = world.spool.usage()
                        return stage(topic, data, media)

                    with patch.object(world.spool, "stage", full):
                        self.assertEqual(live.LiveStart.drive(world, supervisor), "stalled")
                    self.assertEqual([i["kind"] for i in supervisor.incidents()], ["durable_write_failed"])
                    self.assertEqual(world.audit("dispatch_result"), [])
                    world.spool.quota_bytes = quota
                    supervisor.recover()
                    result = self.check_settled(world, supervisor, "committed")
                    self.assertEqual(result["evidence"]["artifacts"], [ref, world.journal()["collected"]["record"]])
                finally:
                    world.doCleanups()
                    world.tearDown()

    def test_full_spool_before_the_charge_leaves_the_recorder_its_attempts(self):
        for fails in (False, True):
            with self.subTest(recorder_fails=fails):
                world, calls = live.LiveWorld(), []
                world.setUp()
                self.addCleanup(world.tearDown)
                self.addCleanup(world.doCleanups)  # runs before tearDown

                def recorder(control, order, grant, scratch):
                    calls.append(order["invocation_id"])
                    if fails:
                        raise RuntimeError("recorder lost its reply")
                supervisor = world.live_supervisor(recorders={recording.KEY: recorder})
                supervisor.prepare(recording.Recording.order_for(world), live=True)
                job = supervisor.job(live.MAIN)
                world.finish_backend(job, refs=[ScratchBatch(job.scratch).stage(DATA, JSON)])
                quota, stage = world.spool.quota_bytes, world.spool.stage

                def full(topic, data, media):
                    if data == DATA:
                        world.spool.quota_bytes = world.spool.usage()
                    return stage(topic, data, media)
                with patch.object(world.spool, "stage", full):
                    self.assertEqual(live.LiveStart.drive(world, supervisor), "stalled")
                self.assertEqual(([i["kind"] for i in supervisor.incidents()], calls), (["durable_write_failed"], []))
                world.spool.quota_bytes = quota
                supervisor.recover()
                self.assertEqual(live.LiveStart.drive(world, supervisor), "failed" if fails else "committed")
                self.assertEqual(calls, [live.MAIN] * (supervisor.policy.write_attempts if fails else 1))
                if fails:
                    self.assertEqual(world.journal()["exhausted"]["kind"], "retry_exhausted")
                else:
                    self.check_settled(world, supervisor, "committed")  # one charge, no open incident

    def test_optional_quota_cannot_block_dispatch_or_an_outcome_citation(self):
        world = live.LiveWorld()
        world.setUp()
        try:
            world.spool.quota_bytes = 100_000
            supervisor = world.live_supervisor()
            job = world.prepare(supervisor, steps=[{"op": "exit", "code": 0}])
            batch = ScratchBatch(job.scratch)
            named = batch.stage(b"named ref", BINARY)
            cited = batch.stage(b'{"judgment_version": "judgment-challenge/1"}', JSON)
            outcome = {**rf.empty_outcome(live.MAIN), "registry_dispositions": [example_disposition(cited, 0)]}
            (job.scratch / "outcome.json").write_bytes(canonical_bytes(outcome))
            large = next(data for serial in count()
                         if bytes_digest(data := str(serial).encode().ljust(300_000, b"x")) < cited["content_hash"])
            self.add_earlier_file(job.scratch, cited, large)
            lower = bytes_digest(large)
            earlier = (data for serial in count()
                       if lower < bytes_digest(data := f"padding {serial}".encode()) < cited["content_hash"])
            for _ in range(MAX_EVIDENCE):
                self.add_earlier_file(job.scratch, cited, next(earlier))
            world.finish_backend(job, refs=[named])
            result = self.check_settled(world, supervisor, "committed")
            self.assertIn(named, result["evidence"]["artifacts"])
            self.assertEqual(world.value("SELECT count(*) FROM registry_dispositions"), 1)
        finally:
            world.doCleanups()
            world.tearDown()

    def test_router_spool_read_error_settles_as_a_typed_refusal(self):
        world = live.LiveWorld()
        world.setUp()
        try:
            supervisor = world.live_supervisor()
            job = world.prepare(supervisor)
            ref = ScratchBatch(job.scratch).stage(DATA, JSON)
            world.finish_backend(job, refs=[ref])
            read = world.spool.read

            def unreadable(content_hash, *, topic_id):
                if content_hash == ref["content_hash"]:
                    raise PermissionError("named object cannot be read")
                return read(content_hash, topic_id=topic_id)

            with patch.object(world.spool, "read", unreadable):
                result = self.check_settled(world, supervisor, "failed")
            self.assertEqual(result["response"]["refusal"]["reason"], "payload_invalid")
            self.assertEqual(result["evidence"]["artifacts"], [world.journal()["collected"]["record"]])
        finally:
            world.doCleanups()
            world.tearDown()

    def test_empty_stdout_and_empty_json_are_refused(self):
        world = live.LiveWorld()
        world.setUp()
        try:
            supervisor = world.live_supervisor()
            job = world.prepare(supervisor)
            batch = ScratchBatch(job.scratch)
            refs = [batch.stage(b"", media) for media in (BINARY, JSON)]
            world.finish_backend(job, refs=refs)
            result = self.check_settled(world, supervisor, "failed")  # One media type per digest.
            self.assertEqual(result["response"]["refusal"]["reason"], "payload_invalid")
            self.assertEqual(result["evidence"]["artifacts"], [world.journal()["collected"]["record"]])
        finally:
            world.doCleanups()
            world.tearDown()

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
