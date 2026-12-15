"""L1 + L2 together on the fixture route (no provider, no container): the production driver walks one topic through the real station, Router and
supervisor with a verified qualification record mounted and `live` set. Oracle: the Router's own audit rows (dispatch_authorized, dispatch_result),
its records, and the job files. What is real: the authority and record verification, the plan writer, the live gate, the Router's authorization and
result recording, the driver's flag, the production child and builders. What is canned: the model (OfflineAgent) and the backend's confirmed end,
which `live_fixture_child` leaves as the same `docker-complete.json` `DockerCLI.run` writes. The real-route backend is PR-L2's own suite; a native run
is lane C's.
"""
import json
import sqlite3
import time
import unittest
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from threading import Barrier
from unittest.mock import patch
from pathlib import Path

from gen2 import accounting
from gen2.app.workflow import shown_text
from gen2.core import canonical
from gen2.core.control import ControlUnavailable
from gen2.core.instants import utc_instant_ns, utc_now
from gen2.router import material
from gen2.router.accounting import convert_inventory
from gen2.supervisor import jobs
from gen2.supervisor.supervisor import ControlFailure
from gen2.tests import offline_run
from gen2.tests.offline_run import Offline
from gen2.tests.test_supervisor_live import MANIFEST, record_doc

CHILD = "gen2.tests.live_fixture_child"
PAUSE_LAUNCHER = """
import runpy, sys, time
shim, directory = sys.argv[1:]
launcher = runpy.run_path(shim)['main']
write = launcher.__globals__['atomic_write']
def before_identity(path, value):
    if path.name == 'identity.json':
        path.with_name('identity-paused').touch()
        time.sleep(30)
    write(path, value)
launcher.__globals__['atomic_write'] = before_identity
sys.exit(launcher([shim, directory]))
"""
POLICY = {"run_id": "trial-1", "accounting_owner": "operator", "deadline_at": "2026-12-30T00:00:00Z", "max_attempts": 60, "ceiling_minor_units": 10000,
          "currency": "USD", "ceiling_scope": ["model", "delegates", "retries", "verification", "gateway", "maintenance"], "policy_version": "v1"}


def record(root):
    return record_doc(root, policy=POLICY), MANIFEST


def audit(run, kind):
    with sqlite3.connect(Path(run.tmp.name) / "station" / "store.sqlite3") as db:
        return [json.loads(row[0]) for row in db.execute("SELECT detail FROM audit_events WHERE kind = ? ORDER BY at, audit_event_id", (kind,))]


def stop_launcher(child):
    if child.poll() is None:
        child.terminate()
        child.wait(timeout=5)


class LiveFixtureRoute(unittest.TestCase):
    def world(self, **options):
        run = Offline(child_module=CHILD, **options)
        self.addCleanup(run.close)
        return run

    def test_every_model_step_is_authorized_before_its_start_charged_worst_case_and_the_topic_still_completes(self):
        run = self.world(record=record, live=True)
        self.assertEqual(run.walk(), "done")
        intents, results = audit(run, "dispatch_authorized"), audit(run, "dispatch_result")
        self.assertGreaterEqual(len(intents), 5)                                           # scope, research, verify, challenge x2, review: all model purposes
        self.assertEqual(len(intents), len(results))                                       # each authorized attempt has its one recorded result
        self.assertEqual({i["origin"]["route"] for i in intents}, {"fixture"})             # a fixture run can never present a real route
        self.assertEqual({(r["charge_minor_units"], r["response"]["charge_state"]) for r in results}, {(400, "worst_case")})   # unknown cost: U, and the walk continued (DEBT-052)
        self.assertEqual(run.topic()["status"], "completed_with_qualified_conclusions")
        stored, = run.records("dossiers")
        self.assertEqual(stored["document"]["excused_research_attempts"], [])
        self.assertEqual(run.topic()["review"]["dossier"]["excused_research_attempts"], [])

    def test_refused_fixture_judgment_has_a_confirmed_failed_end_and_worst_case_charge(self):
        """Local oracle for the native fixture seam; this does not run the dedicated endpoint."""
        run = self.world(record=record, live=True, invalid_judgment=True)
        self.assertTrue(run.walk().startswith("stopped"))
        self.assertEqual([(r["state"], r["failure_class"]) for r in run.records("invocations")], [("failed", "exit_nonzero")])
        self.assertEqual(len(audit(run, "dispatch_authorized")), 1)
        (result,) = audit(run, "dispatch_result")
        self.assertEqual((result["charge_minor_units"], result["response"]["charge_state"]), (400, "worst_case"))
        self.assertEqual(len(result["evidence"]["artifacts"]), 3)                          # two set-aside backend refs plus the execution record: non-vacuous
        with sqlite3.connect(Path(run.tmp.name) / "station" / "store.sqlite3") as db:
            self.assertEqual(db.execute("SELECT count(*) FROM artifacts WHERE content_hash IN (?, ?)", (canonical.bytes_digest(b"2e1 complete"), canonical.bytes_digest(b'{"usage": "recorded"}'))).fetchone()[0], 2)
        self.assertEqual(audit(run, "dispatch_result_unrecorded"), [])
        (end,) = (Path(run.tmp.name) / "station" / "jobs").glob("*/exit.json")
        self.assertEqual(json.loads(end.read_text())["code"], 2)
        self.assertTrue(end.with_name("docker-complete.json").exists())
        journal = json.loads(end.with_name("journal.json").read_text())
        self.assertEqual(journal["settled"], "failed")
        self.assertNotEqual(journal["collected"]["observation"]["descendants"]["handling"], "unconfirmed")
        self.assertEqual(run.records("operator_decisions")[-1]["kind"], "brief_confirmation")

    def test_without_the_flag_the_same_record_is_never_used_and_no_intent_is_written(self):
        run = self.world(record=record, live=False)
        self.assertEqual(run.walk(), "done")
        self.assertEqual((audit(run, "dispatch_authorized"), audit(run, "dispatch_result")), ([], []))

    def test_with_no_record_a_live_walk_refuses_at_the_first_model_step_and_starts_nothing(self):
        run = self.world(live=True)
        self.assertEqual(run.walk(), "stopped: live_refused")  # the walker maps LiveProfileRefused to its own fixed code
        self.assertEqual(audit(run, "dispatch_authorized"), [])
        self.assertFalse(list((Path(run.tmp.name) / "station" / "jobs").glob("*/spawn.json")))

    def test_an_end_that_cannot_be_confirmed_stops_the_walk_keeps_the_intent_and_records_no_result(self):
        run = self.world(record=record, live=True)
        (Path(run.tmp.name) / "station" / "no-end").write_text("")                         # the backend leaves no confirmed end
        text = run.walk()
        self.assertTrue(text.startswith("stopped") and "needs_person" in text, text)
        self.assertEqual((len(audit(run, "dispatch_authorized")), audit(run, "dispatch_result")), (1, []))


def req_record(root, *, ceiling=42, attempts=7):
    return record_doc(root, upper_minor_units=6,
                      policy={**POLICY, "currency": "REQ", "ceiling_minor_units": ceiling, "max_attempts": attempts}), MANIFEST


class OperatorReplacement(unittest.TestCase):
    def setUp(self):
        self.launches = Counter()
        self.pause_identity = False
        popen = jobs.subprocess.Popen

        def launch(argv, *args, **kwargs):
            if len(argv) != 3 or not str(argv[1]).endswith("/jobshim.py"):
                return popen(argv, *args, **kwargs)
            directory = Path(argv[-1])
            pause = self.pause_identity and json.loads((directory / "order.json").read_bytes())["retry_of"]
            if pause:
                # Use the real launcher and hold it after taking its lock but before publishing identity.
                argv = [argv[0], "-c", PAUSE_LAUNCHER, *argv[1:]]
            child = popen(argv, *args, **kwargs)
            self.launches[directory] += 1
            if pause:
                self.addCleanup(stop_launcher, child)
                for _ in range(200):
                    if (directory / "identity-paused").exists():
                        break
                    time.sleep(.01)
                self.assertTrue((directory / "identity-paused").exists())
            return child

        instrumentation = patch.object(jobs.subprocess, "Popen", side_effect=launch)
        instrumentation.start()
        self.addCleanup(instrumentation.stop)

    def fixture(self, failed_step="research_pass/scope#1", record=req_record):
        with patch.object(offline_run, "Engine", wraps=offline_run.Engine) as opened:
            run = Offline(record=record, live=True, child_module="gen2.tests.test_live_integration")
        self.addCleanup(run.close)
        self.engine_args = opened.call_args
        (Path(run.tmp.name) / "station" / "fail-step").write_text(failed_step)
        self.assertEqual(run.walk(), "stopped: step_failed")
        failed, = (row for row in run.records("invocations") if row["state"] == "failed")
        invocation = failed["invocation_id"]
        self.assert_accounting(run, invocation, 1, 1, 1, 6)
        return run, invocation

    def restart(self, run, authority=None):
        run.engine.close()
        open_station = offline_run.open_station
        def reopen(root, **kw):
            if authority is not None:
                kw["router_options"] |= {"dispatch_authority": authority}
                kw["supervisor_options"] |= {"dispatch": authority}
            return open_station(root, **(kw | {"create": False}))
        with patch.object(offline_run, "open_station", side_effect=reopen):
            run.engine = offline_run.Engine(*self.engine_args.args, **self.engine_args.kwargs)
        host, port = run.engine.address
        run.environ["GEN2_OPERATOR_URL"] = f"http://{host}:{port}"

    def assert_accounting(self, run, invocation, intents, starts, results, charge):
        job = run.composition.station.supervisor.job(invocation)
        authorized = [r for r in audit(run, "dispatch_authorized") if r["origin"]["invocation_id"] == invocation]
        settled = [r for r in audit(run, "dispatch_result") if r["evidence"]["origin"]["invocation_id"] == invocation]
        self.assertEqual((len(authorized), self.launches[job.dir], len(settled),
                          sum(r["charge_minor_units"] for r in settled)), (intents, starts, results, charge))
        marker = job.read("spawn.json") or {"attempts": 0, "failed": 0}
        self.assertEqual((marker["attempts"], marker["failed"]), (starts, 0))

    def requeue(self, run, original):
        result = run.command("requeue", {"invocation_id": original, "reason": "operator reviewed the original end"})
        self.assertEqual(result["attempt"], 2)
        return result

    def replacements(self, run, original):
        return [order for order in jobs.orders(Path(run.tmp.name) / "station" / "jobs") if order.get("retry_of") == original]

    def test_each_retry_preserves_logical_step_and_proposal_lineage(self):
        for step in ("research_pass/scope#1", "research_pass/research#1", "checkpoint/challenge#1", "checkpoint/challenge#2"):
            with self.subTest(step=step):
                run, original = self.fixture(step, record=lambda root: req_record(root, ceiling=72, attempts=12))
                self.assertEqual(run.tick()["code"], "step_failed")
                self.assertEqual(self.requeue(run, original)["status"], "requeued")
                self.assertEqual(self.requeue(run, original)["status"], "replayed")
                self.restart(run)
                if step.endswith("challenge#1"):
                    self.assertIn("completion_approval", run.walk(until="completion_approval"))
                    (Path(run.tmp.name) / "station" / "fail-step").unlink()
                    reply = run.command("open_review", {"topic_id": run.topic()["topic_id"], "kind": "fixed_cadence",
                                                        "episode_id": "rev_reworkfit1", "rework": True})
                    self.assertEqual(reply["status"], "opened")
                    self.assertIn("completion_approval", run.walk(until="completion_approval"))
                    rework = [order for order in jobs.orders(Path(run.tmp.name) / "station" / "jobs")
                              if order["env"]["GEN2_CONTEXT"].endswith(".rev_reworkfit1")]
                    self.assertEqual(len(rework), 5)
                    for order in rework:
                        self.assertIsNone(order["retry_of"])
                        job = run.composition.station.supervisor.job(order["invocation_id"])
                        self.assertEqual(job.read("journal.json")["settled"], "committed")
                else:
                    self.assertEqual(run.walk(), "done")
                    self.assertEqual(run.topic()["status"], "completed_with_qualified_conclusions")
                child, = self.replacements(run, original)
                successor = child["invocation_id"]
                self.assertEqual(child["env"]["GEN2_STEP"], step)
                self.assert_accounting(run, original, 1, 1, 1, 6)
                self.assert_accounting(run, successor, 1, 1, 1, 6)
                if step.startswith("research_pass/"):
                    stored, = run.records("dossiers")
                    excused = [{"invocation_id": original, "state": "ineligible", "reason": "invocation failed or cancelled"}]
                    self.assertEqual(stored["document"]["excused_research_attempts"], excused)
                    self.assertEqual(canonical.content_hash(stored["document"]), stored["content_hash"])
                    shown = run.topic()["review"]
                    self.assertEqual(shown["dossier"]["excused_research_attempts"], excused)
                    self.assertIn(f"research attempt {original}: ineligible (invocation failed or cancelled)", shown_text(shown))
                if step == "research_pass/scope#1":
                    # Repeat the reviewer's detached mutation without touching the retained audit.
                    topic = run.topic()["topic_id"]
                    raw = run.engine.call(lambda station: station.router._accounting.capture(topic, "native"))
                    audits = next(t for t in raw.tables if t.name == "audit_events")
                    columns = [audits.columns.index(k) for k in ("kind", "invocation_id")]
                    rows = tuple(row for row in audits.rows if tuple(row[i] for i in columns) != ("dispatch_result", original))
                    self.assertEqual(len(rows), len(audits.rows) - 1)
                    changed = replace(raw, tables=tuple(replace(t, rows=rows) if t is audits else t for t in raw.tables))
                    bundle = child["config_bundle_hash"]
                    def units(snapshot):
                        return accounting.candidate_units(convert_inventory(topic, snapshot, "native", modes={bundle: True}))
                    self.assertEqual((units(raw).retrieved_records.value, units(raw).deduplicated_works.value), (4, 2))
                    self.assertEqual(units(raw), units(changed))
                    self.assertEqual(material.digest(raw, "native"), material.digest(changed, "native"))
                    self.assertFalse(any(t.name == "retries" for t in raw.tables))
                self.assertFalse(any(r["kind"] == "search_plan/1" and r["invocation_id"] == original for r in run.records("audit_events")))

                parents = [r["requested_by_invocation_id"] for r in run.records("invocations") if r["kind"] == "discovery"]
                self.assertNotIn(original, parents)
                if not step.endswith("challenge#2"):
                    self.assertIn(successor, parents)
                    self.assertTrue(any(r["request"]["proposal_ref"].startswith(successor + ":") for r in run.records("search_observations")))
                else:
                    self.assertNotIn(successor, parents)
                    self.assertEqual(len(parents), 3)

    def test_no_permission_or_ceiling_room_means_no_new_send(self):
        run, original = self.fixture(record=lambda root: req_record(root, ceiling=6))
        self.requeue(run, original)
        for request in ({}, {"live": True, "valid_until": utc_now()}):
            result = run.command("walk", {"topic_id": run.topic()["topic_id"], **request})
            self.assertEqual(result["code"], "live_not_authorized" if request else "step_failed")
            self.assertEqual(self.replacements(run, original), [])
        self.assertEqual(run.walk(), "stopped: step_failed")
        child, = self.replacements(run, original)
        self.assert_accounting(run, child["invocation_id"], 0, 0, 0, 0)
        self.assert_accounting(run, original, 1, 1, 1, 6)

    def test_expiry_between_driver_and_submit_leaves_requeue_unused(self):
        run, original = self.fixture()
        self.requeue(run, original)
        supervisor = run.composition.station.supervisor
        submit = supervisor.submit
        def delayed(order, *, live, valid_until):
            delay = (utc_instant_ns(valid_until) - time.time_ns()) / 1e9
            self.assertGreater(delay, 0)
            time.sleep(delay + .015)
            self.assertEqual(order.retry_of, original)
            return submit(order, live=live, valid_until=valid_until)

        job = supervisor.job(original)
        recorded = (job.scratch / "inputs" / "input.json").read_bytes()
        request = {"topic_id": run.topic()["topic_id"], "live": True,
                   "valid_until": (datetime.now(timezone.utc) + timedelta(seconds=2)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")}
        with patch.object(supervisor, "submit", side_effect=delayed) as called:
            self.assertEqual(run.command("walk", request)["code"], "live_not_authorized")
        self.assertEqual(called.call_count, 1)
        self.assertEqual((job.scratch / "inputs" / "input.json").read_bytes(), recorded)
        self.assertEqual(self.replacements(run, original), [])
        retry, = run.records("retries")
        self.assertIsNone(retry["retry_invocation_id"])
        self.assertEqual(len(run.records("invocations")), 1)
        self.assert_accounting(run, original, 1, 1, 1, 6)
        self.assertEqual(sum(self.launches.values()), 1)

    def test_stale_driver_requeue_does_not_prepare_an_order(self):
        run, original = self.fixture()
        read = offline_run.Driver.topic
        def stale(driver):
            topic = read(driver)
            lane, = (lane for lane in topic["lanes"] if lane["last_invocation_id"] == original)
            lane["requeue"] = {"attempt": 2, "requested_by": "operator", "claimed_by": None}
            return topic
        with patch.object(offline_run.Driver, "topic", stale):
            reply = run.tick()
        self.assertEqual(self.replacements(run, original), [])
        self.assertEqual(reply.get("code"), "step_failed")
        self.assertEqual(run.records("retries"), [])
        self.assertEqual(len(run.records("invocations")), 1)
        self.assert_accounting(run, original, 1, 1, 1, 6)
        self.assertEqual(sum(self.launches.values()), 1)

    def prepared_replacement(self):
        run, original = self.fixture()
        self.requeue(run, original)
        supervisor = run.composition.station.supervisor
        with patch.object(supervisor, "advance", return_value="running"):
            self.assertEqual(run.tick()["action"], "issue")
        successor, = self.replacements(run, original)
        self.assertIsNone(run.records("retries")[0]["retry_invocation_id"])
        return run, original, supervisor.job(successor["invocation_id"])

    def test_recovery_reports_a_bad_entry_without_containing_the_healthy_replacement(self):
        run, original, job = self.prepared_replacement()
        stray = job.dir.parent / "unrelated"
        stray.write_text("unreadable as an order")
        order = job.read("order.json")
        with self.assertRaises(ControlFailure) as raised:
            run.engine.call(lambda station: station.supervisor.recover())
        self.assertEqual(raised.exception.outcomes["unrelated"], "corrupt_job_state")
        self.assertEqual(raised.exception.outcomes[order["invocation_id"]], "live_not_authorized")
        def retained_files():
            return {path: path.read_bytes() for path in job.dir.rglob("*") if path.is_file()}
        before = retained_files()
        self.assertEqual(run.tick()["code"], "replacement_ambiguous")
        self.assertEqual(retained_files(), before)
        self.assertEqual(job.read("order.json"), order)
        self.assertIsNone(job.read("journal.json"))
        self.assertIsNone(job.read(jobs.CONTAINED))
        self.assertIsNone(run.records("retries")[0]["retry_invocation_id"])
        self.assert_accounting(run, order["invocation_id"], 0, 0, 0, 0)
        stray.unlink()
        for _ in range(80):
            self.assertEqual(run.tick()["action"], "advance")
            if (job.read("journal.json") or {}).get("settled"):
                break
            time.sleep(.05)
        self.assertEqual(job.read("journal.json")["settled"], "committed")
        self.assert_accounting(run, original, 1, 1, 1, 6)
        self.assert_accounting(run, order["invocation_id"], 1, 1, 1, 6)

    def test_claim_status_read_uses_the_outage_budget_without_refunding_it(self):
        run, _, job = self.prepared_replacement()
        iid = job.read("order.json")["invocation_id"]

        def check(station):
            supervisor = station.supervisor
            def advance():
                return supervisor.advance(iid, valid_until=offline_run.walk_expiry())
            budget = supervisor._policy(job).router_attempts
            status = supervisor.control.status
            def held(request):
                reply = status(request)
                reply["topics"][0]["holds"] = [{"hold_id": "fixture-hold"}]
                return reply
            with (patch.object(supervisor.control, "status", side_effect=held),
                  patch.object(supervisor.control, "claim") as claim):
                self.assertEqual(advance(), "step_failed")
                claim.assert_not_called()
            with patch.object(supervisor.control, "status", side_effect=ControlUnavailable("status outage")):
                self.assertEqual(advance(), "router_unavailable")
                self.assertEqual(job.read("journal.json")["budgets"]["router"], 1)
            with patch.object(supervisor.control, "claim", side_effect=ControlUnavailable("claim outage")):
                self.assertEqual(advance(), "router_unavailable")
                self.assertEqual(job.read("journal.json")["budgets"]["router"], 2)
            with patch.object(supervisor.control, "status", side_effect=ControlUnavailable("status outage")) as read:
                self.assertEqual([advance() for _ in range(2, budget)], ["router_unavailable"] * (budget - 2))
                self.assertEqual(advance(), "stalled")
                self.assertEqual(job.read("journal.json")["incident"]["kind"], "router_unreachable")
                self.assertEqual(advance(), "stalled")
                self.assertEqual(read.call_count, budget - 1)
        run.engine.call(check)
        self.assertIsNone(run.records("retries")[0]["retry_invocation_id"])
        self.assert_accounting(run, iid, 0, 0, 0, 0)

    def test_two_walkers_share_one_replacement_start_and_charge(self):
        run, original = self.fixture()
        self.requeue(run, original)
        gate = Barrier(2, timeout=5)
        def walk_once(_):
            gate.wait()
            return run.tick()["action"]
        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(list(pool.map(walk_once, range(2))), ["issue", "advance"])
        for _ in range(80):
            child, = self.replacements(run, original)
            job = run.composition.station.supervisor.job(child["invocation_id"])
            if (job.read("journal.json") or {}).get("settled"):
                break
            run.tick()
            time.sleep(.05)
        self.assertEqual(job.read("journal.json")["settled"], "committed")
        self.assert_accounting(run, original, 1, 1, 1, 6)
        self.assert_accounting(run, child["invocation_id"], 1, 1, 1, 6)

    def test_negative_retry_evidence_and_requeue_authority_never_start(self):
        run, original = self.fixture()
        supervisor = run.composition.station.supervisor
        job = supervisor.job(original)
        router = run.composition.station.router
        live_order = job.read("order.json")
        journal = job.read("journal.json")
        complete = job.read("docker-complete.json")
        status = router.status

        self.requeue(run, original)
        request = {"topic_id": run.topic()["topic_id"], "live": True, "valid_until": offline_run.walk_expiry()}
        for field, data in (
            ("journal.json", journal | {"unlaunched": True}),
            ("journal.json", journal | {"settled": "cancelled"}),
            ("journal.json", journal | {"incident": {"kind": "test"}}),
            ("journal.json", journal | {"exhausted": {"kind": "test"}}),
            ("journal.json", journal | {"dispatch": journal["dispatch"] | {"current_end": False}}),
            ("journal.json", journal | {"grant": journal["grant"] | {"admission": {}}}),
            ("order.json", live_order | {"config_bundle_hash": "stale"}),
            ("order.json", live_order | {"plan": live_order["plan"] | {"generation": "stale"}}),
            ("docker-complete.json", complete | {"disposition": {"disposition": "credentials_rejected"}}),
            ("docker-complete.json", complete | {"origin": {}}),
        ):
            with self.subTest(field=field, values=list(data)):
                saved = job.read(field)
                try:
                    job.write(field, data)
                    _, reply = run.cli(["call", "walk"], request)
                    self.assertTrue(reply.get("action") == "stop" or reply.get("status") == "stopped", reply)
                    self.assertEqual(self.replacements(run, original), [])
                finally:
                    job.write(field, saved)
        with patch.object(supervisor.control, "invocation_status", return_value={"state": "failed", "unknown_episode": 1}):
            self.assertEqual(run.tick()["code"], "step_failed")
        competitor = supervisor.job("inv_competing0001")
        competitor.prepare(live_order | {"invocation_id": "inv_competing0001", "retry_of": original})
        _, reply = run.cli(["call", "walk"], request)
        self.assertEqual(reply["code"], "replacement_ambiguous")
        competitor.write("journal.json", {"revision": "unreadable"})
        _, reply = run.cli(["call", "walk"], request)
        self.assertEqual(reply["code"], "replacement_ambiguous")
        self.assertEqual(self.replacements(run, original), [])
        self.assertIsNone(run.records("retries")[0]["retry_invocation_id"])
        self.assertEqual(len(run.records("invocations")), 1)
        (competitor.dir / "journal.json").unlink()
        (competitor.dir / "order.json").unlink()
        for change in ("policy", "claimed", "hold", "stale"):
            def changed(request):
                answer = status(request)
                for topic in answer.get("topics", ()):
                    if change == "hold":
                        topic["holds"] = [{"hold_id": "fixture-hold"}]
                    for lane in topic["lanes"]:
                        if lane["last_invocation_id"] == original:
                            if change == "policy":
                                lane["requeue"]["requested_by"] = "policy"
                            elif change == "claimed":
                                lane["requeue"]["claimed_by"] = "inv_already_claimed"
                            elif change == "stale":
                                lane["last_invocation_id"] = "inv_new_lane_head"
                return answer

            with self.subTest(change=change), patch.object(router, "status", side_effect=changed):
                self.assertEqual(run.tick()["action"], "stop")
        self.assertEqual(self.replacements(run, original), [])
        self.assertEqual(len(audit(run, "dispatch_authorized")), 1)
        self.assert_accounting(run, original, 1, 1, 1, 6)

    def test_lost_requeue_reply_replays_and_a_failed_replacement_cannot_chain(self):
        run, original = self.fixture()
        router = run.composition.station.router
        requeue = router.requeue
        def lose_reply(body):
            self.assertEqual(requeue(body)["status"], "requeued")
            raise ControlUnavailable("lost operator reply")

        with patch.object(router, "requeue", side_effect=lose_reply):
            code, _ = run.cli(["call", "requeue"], {"invocation_id": original, "reason": "operator reviewed the original end"})
            self.assertNotEqual(code, 0)
        self.assertEqual(self.requeue(run, original)["status"], "replayed")
        (Path(run.tmp.name) / "station" / "fail-retry").touch()
        self.assertEqual(run.walk(), "stopped: step_failed")
        child, = self.replacements(run, original)
        successor = child["invocation_id"]
        third = run.command("requeue", {"invocation_id": successor, "reason": "another attempt"})
        self.assertEqual(third["attempt"], 3)
        self.assertEqual(run.tick()["code"], "step_replacement_spent")
        lanes = run.topic()["lanes"]
        self.assertTrue(any(lane["last_invocation_id"] == successor and lane["state"] == "failed"
                            and lane["requeue"]["attempt"] == 3 for lane in lanes))
        self.assertEqual({row["invocation_id"]: row["state"] for row in run.records("invocations")}, {original: "failed", successor: "failed"})
        self.assertEqual(self.replacements(run, successor), [])
        self.assert_accounting(run, original, 1, 1, 1, 6)
        self.assert_accounting(run, successor, 1, 1, 1, 6)

    def test_restart_keeps_one_replacement_at_each_durable_boundary(self):
        for seam in ("before_prepare", "after_prepare", "claim_reply", "dispatch_authorized", "spawned", "commit_replied", "fresh_epoch"):
            with self.subTest(seam=seam):
                run, original = self.fixture(record=lambda root: req_record(root, ceiling=48, attempts=8))
                self.requeue(run, original)
                supervisor = run.composition.station.supervisor
                prepare, claim = supervisor.prepare, supervisor.control.claim
                fired = []
                self.pause_identity = seam == "spawned"
                cut = "dispatch_authorized" if seam == "fresh_epoch" else seam

                def crash(point):
                    if point == cut and not fired:
                        fired.append(point)
                        raise ControlUnavailable(point)

                def preparation(*args, **kwargs):
                    crash("before_prepare")
                    result = prepare(*args, **kwargs)
                    crash("after_prepare")
                    return result

                def claim_reply(body):
                    result = claim(body)
                    crash("claim_reply")
                    return result

                with (patch.object(supervisor, "prepare", side_effect=preparation),
                      patch.object(supervisor.control, "claim", side_effect=claim_reply),
                      patch.object(supervisor, "_fault", side_effect=crash)):
                    for _ in range(100):
                        run.cli(["call", "walk"], {"topic_id": run.topic()["topic_id"], "live": True,
                                                  "valid_until": offline_run.walk_expiry()})
                        if fired:
                            break
                self.assertEqual(fired, [cut])
                children = self.replacements(run, original)
                self.assertEqual(len(children), int(seam != "before_prepare"))
                authority = None
                if seam == "fresh_epoch":
                    root = Path(run.tmp.name)
                    qualification = root / "GEN2_QUALIFICATION_RECORD"
                    authority = run.composition.authority(supervisor.jobs_root, {
                        "GEN2_QUALIFICATION_RECORD": str(qualification), "GEN2_MANIFEST": str(root / "GEN2_MANIFEST"),
                        "GEN2_QUALIFICATION_PIN": canonical.bytes_digest(qualification.read_bytes())})
                    self.assertNotEqual(authority.epoch, supervisor.dispatch.epoch)
                self.restart(run, authority)
                topic_id = run.topic()["topic_id"]
                observed = run.command("walk", {"topic_id": topic_id})
                if seam == "after_prepare":
                    self.assertEqual(observed["code"], "live_not_authorized")
                    self.assertIsNone(run.records("retries")[0]["retry_invocation_id"])
                    active = run.composition.station.supervisor
                    status = active.control.status
                    def no_requeue(request):
                        reply = status(request)
                        for topic in reply["topics"]:
                            for lane in topic["lanes"]:
                                if lane["last_invocation_id"] == original:
                                    lane["requeue"] = None
                        return reply
                    with (patch.object(active.control, "status", side_effect=no_requeue),
                          patch.object(active.control, "claim", wraps=active.control.claim) as claim):
                        self.assertEqual(run.tick()["code"], "step_failed")
                    claim.assert_not_called()
                    self.assertIsNone(run.records("retries")[0]["retry_invocation_id"])
                self.assertEqual(len(audit(run, "dispatch_authorized")), 1 + int(cut in ("dispatch_authorized", "spawned", "commit_replied")))
                result = run.walk()
                child, = self.replacements(run, original)
                if children:
                    self.assertEqual(child, children[0])
                self.assert_accounting(run, original, 1, 1, 1, 6)
                successor = child["invocation_id"]
                if seam == "spawned":
                    self.assertEqual(observed["code"], "needs_person")
                    self.assertEqual(result, "stopped: hold_open")
                    invocation, = (row for row in run.records("invocations") if row["invocation_id"] == successor)
                    self.assertEqual(invocation["state"], "outcome_unknown")
                    self.assertIn("outcome_unknown (spawn_uncertain)", {row["cause"] for row in run.topic()["holds"]})
                    self.assert_accounting(run, successor, 1, 1, 0, 0)
                elif seam == "fresh_epoch":
                    self.assertEqual(result, "stopped: step_failed")
                    self.assert_accounting(run, successor, 1, 0, 0, 0)
                else:
                    self.assertEqual(result, "done")
                    self.assert_accounting(run, successor, 1, 1, 1, 6)


def fixture_child(directory):
    """Script a judgment refusal at one logical step, with fixture end evidence."""
    from gen2.app import child
    from gen2.tests.offline_agent import OfflineAgent, RESPONDERS, proposal

    job = jobs.Job(directory.parent.parent, directory.parent.name)
    order = job.read("order.json")
    step = order["env"]["GEN2_STEP"]
    fail_at = directory.parent.parent.parent / "fail-step"
    responders = dict(RESPONDERS)
    if fail_at.exists() and fail_at.read_text() == step and (not order.get("retry_of") or fail_at.with_name("fail-retry").exists()):
        key = tuple(order["env"]["GEN2_PURPOSE"].split("/"))
        responders[key] = lambda _work: {}
    else:
        def research(work):
            judgment = RESPONDERS[("research_pass", "research")](work)
            judgment["search_proposals"] = [proposal(1, "semanticscholar", "counterevidence follow-up discovery")]
            return judgment
        responders[("research_pass", "research")] = research

        def challenge(work):
            judgment = RESPONDERS[("checkpoint", "challenge")](work)
            provisional = {claim["claim_ref"] for claim in work["view"]["claims"] if claim["status"] == "provisional"}
            judgment["promotions"] = [ref for ref in judgment["promotions"] if ref in provisional]
            return judgment

        responders[("checkpoint", "challenge")] = challenge
    code = child.main([str(directory)], agent=OfflineAgent(responders))
    if order.get("live"):
        job.create("docker-complete.json", {"origin": order["plan"]["origin"], "refs": [],
                   "disposition": {"disposition": "unknown", "reason": "confirmed-fixture-end"}})
    return code


if __name__ == "__main__":
    import sys
    if len(sys.argv) == 2 and Path(sys.argv[1]).is_dir():
        sys.exit(fixture_child(Path(sys.argv[1])))
    unittest.main()
