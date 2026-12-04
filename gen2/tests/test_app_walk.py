"""The hosted walk (T19 step 1). Oracles: the HTTP replies of a real engine (real station, real owner thread, real authentication) and
the stub driver's scripted ticks; for the slow-operation witness, wall-clock times of concurrent requests. Limits: the real-driver case
stops at the first operator wait (no live agent, no jobs); the walk's later steps are the driver suites'.
"""
import json
import threading
import time
import unittest
from unittest.mock import patch

from gen2.app import compose, walk, workflow
from gen2.app.engine import Engine
from gen2.app.station import open_station
from gen2.exec.common import Refused
from gen2.supervisor.isolation import LiveProfileRefused
from gen2.tests import operator_fixtures as of
from gen2.tests.router_fixtures import TOPIC

SECRET = "SENTINEL\nLINE"


class Stub:
    """A driver whose tick is scripted: an action, an exception, or a delay."""
    def __init__(self, result, delay=0.0):
        self.result, self.delay = result, delay

    def tick(self):
        time.sleep(self.delay)
        if isinstance(self.result, BaseException):
            raise self.result
        return self.result


class WalkerTest(unittest.TestCase):
    def walker(self, result, delay=0.0):
        return walk.Walker(lambda topic, live=False, valid_until=None: Stub(result, delay))

    def test_a_closed_body_is_required_and_anything_else_is_refused_without_reflecting_it(self):
        for body in ({}, {"topic_id": TOPIC, "live": 1}, {"topic_id": TOPIC, "live": "yes"}, {"topic_id": TOPIC, "live": None}, {"topic_id": TOPIC, "extra": True}, {"topic_id": 7}, {"topic_id": "no colon"}, {"topic_id": TOPIC + "\n"}, {"topic": TOPIC}, ["x"], None):
            with self.subTest(body=body):
                self.assertEqual(self.walker(workflow.Done()).walk(body), {"status": "refused", "reason": "request_invalid"})

    def test_live_is_the_exact_boolean_off_by_default_and_reaches_the_driver_only_when_true_on_that_call(self):
        seen = []
        walker = walk.Walker(lambda topic, live=False, valid_until=None: seen.append((live, valid_until)) or Stub(workflow.Done()))
        cap, elapsed = "2026-12-04T10:02:00Z", "2026-12-04T09:59:59.999999999Z"
        with patch.object(walk.instants, "utc_now", return_value="2026-12-04T10:00:00Z"):
            for fields in ({}, {"live": False}, {"live": True, "valid_until": cap}, {"live": True, "valid_until": elapsed}, {}):
                self.assertEqual(walker.walk({"topic_id": TOPIC, **fields})["status"], "ok")
            for expiry in (None, True, 123, "2026-02-29T10:00:00Z", "2026-12-04T10:02:00.000000001Z"):
                reply = walker.walk({"topic_id": TOPIC, "live": True, "valid_until": expiry})
                self.assertEqual(reply, {"status": "refused", "reason": "request_invalid"})
            for fields in ({"live": True}, {"valid_until": cap}, {"live": False, "valid_until": cap},
                           {"live": 1, "valid_until": cap}, {"live": 0}):
                self.assertEqual(walker.walk({"topic_id": TOPIC, **fields}), {"status": "refused", "reason": "request_invalid"})
        self.assertEqual(seen, [(False, None), (False, None), (True, cap), (True, elapsed), (False, None)])

    def test_each_action_has_one_fixed_reply(self):
        step = workflow.Step("research_pass", "scope", 1, "p2")
        for action, expected in ((workflow.Issue(step), {"status": "ok", "action": "issue"}), (workflow.Advance(step), {"status": "ok", "action": "advance"}),
                                 (workflow.Done(), {"status": "ok", "action": "done"}),
                                 (workflow.Wait("a long reason " + SECRET, "open_review"), {"status": "ok", "action": "wait", "command": "open_review"}),
                                 (workflow.Stop("open hold hold_x: " + SECRET, "hold_open"), {"status": "ok", "action": "stop", "code": "hold_open"})):
            with self.subTest(type(action).__name__):
                self.assertEqual(self.walker(action).walk({"topic_id": TOPIC}), expected)

    def test_a_failing_tick_is_a_fixed_code_and_never_the_exception_text(self):
        for error, code in ((Refused(SECRET), "refused"), (OSError(SECRET), "io"), (LiveProfileRefused("profile_absent"), "live_refused"), (ValueError(SECRET), "malformed"), (KeyError(SECRET), "malformed")):
            with self.subTest(type(error).__name__):
                self.assertEqual(self.walker(error).walk({"topic_id": TOPIC}), {"status": "stopped", "code": code})


class HostedWalk(of.OperatorTestCase):
    """Over real HTTP to the engine."""

    def engine_with(self, make_driver):
        self.engine.close()
        self.engine = None
        self.engine = Engine(lambda: open_station(self.root, station_id="station-1", host_id="host-1", clock=self.clock, router_options={"new_id": self.ids}),
                             of.credentials(), log=self.logs.append, walker=lambda station: walk.Walker(make_driver))

    def test_without_a_walker_the_command_is_refused(self):
        self.assertEqual(self.command("walk", {"topic_id": TOPIC}), (200, {"status": "refused", "reason": "walk_unavailable", "detail": "operation refused"}))

    def test_only_an_authenticated_operator_may_walk_and_the_body_names_no_authority(self):
        self.engine_with(lambda topic, live=False, valid_until=None: Stub(workflow.Done()))
        self.assertEqual(self.command("walk", {"topic_id": TOPIC}), (200, {"status": "ok", "action": "done"}))
        self.assertEqual(self.command("walk", {"topic_id": TOPIC}, token=of.EXPORTER_TOKEN)[0], 403)
        self.assertEqual(self.command("walk", {"topic_id": TOPIC}, token=None)[0], 401)
        code, reply = self.command("walk", {"topic_id": TOPIC, "capability_id": "cap_" + "a" * 32})
        self.assertEqual((code, reply["reason"]), (400, "authority_in_request"))

    def test_the_mcp_transport_applies_the_same_rule(self):
        seen = []
        self.engine_with(lambda topic, live=False, valid_until=None: seen.append((live, valid_until)) or Stub(workflow.Done()))
        body = {"topic_id": TOPIC, "live": True, "valid_until": "2026-12-04T10:00:01.987654321Z"}
        message = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "walk", "arguments": body}}
        with patch.object(walk.instants, "utc_now", return_value="2026-12-04T10:00:00Z"):
            self.assertEqual(self.command("walk", body), (200, {"status": "ok", "action": "done"}))
            self.assertEqual(self.command("walk", {"topic_id": TOPIC, "live": True})[1]["reason"], "request_invalid")
            code, reply, _ = self.http("POST", "/mcp", message)
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(reply["result"]["content"][0]["text"]), {"status": "ok", "action": "done"})
        code, reply, _ = self.http("POST", "/mcp", message, token=of.EXPORTER_TOKEN)
        self.assertNotIn("done", json.dumps(reply))          # the exporter role cannot walk by either transport
        self.assertEqual(seen, [(True, body["valid_until"])] * 2)

    def test_the_real_driver_walks_one_tick_on_the_owner_thread_and_stops_at_the_operators_move(self):
        composition = compose.Composition()
        self.engine.close()
        self.engine = None
        self.engine = Engine(lambda: composition.bind(open_station(
            self.root, station_id="station-1", host_id="host-1", clock=self.clock,
            router_options={"new_id": self.ids, "gateway_captures": composition.captures}, supervisor_options={"recorders": composition.recorders()})).station,
            of.credentials(), log=self.logs.append, walker=lambda station: walk.Walker(walk.driver_factory(station, composition, {})))
        self.assertEqual(self.command("walk", {"topic_id": TOPIC}),
                         (200, {"status": "ok", "action": "wait", "command": "apply_operator_decision kind=brief_confirmation"}))
        self.assertEqual(self.command("walk", {"topic_id": "fleet-a:nothing"})[1]["status"], "stopped")        # an unknown topic: a fixed code, no traceback

    def test_a_slow_tick_holds_the_owner_thread_so_health_and_the_next_walk_queue_behind_it_and_are_never_run_together(self):
        """The measured bound: a tick of T seconds delays a health read by up to T and serializes walks. Nothing is shortened to hide it."""
        order, tick = [], 0.6
        expiry = "2026-12-04T10:00:00.500000001Z"
        now = ["2026-12-04T10:00:00Z"]
        seen = []

        class Slow(Stub):
            def tick(inner):
                order.append(("start", time.monotonic()))
                time.sleep(tick)
                now[0] = "2026-12-04T10:00:01Z"
                order.append(("end", time.monotonic()))
                return workflow.Done()
        self.engine_with(lambda topic, live=False, valid_until=None: seen.append(valid_until) or Slow(None))
        replies, health = [], []
        first = threading.Thread(target=lambda: replies.append(self.command("walk", {"topic_id": TOPIC})))
        second = threading.Thread(target=lambda: replies.append(self.command("walk", {"topic_id": TOPIC, "live": True, "valid_until": expiry})))
        with patch.object(walk.instants, "utc_now", side_effect=lambda: now[0]):
            first.start()
            time.sleep(0.1)
            second.start()
            began = time.monotonic()
            code, _, _ = self.http("GET", "/v1/health", token=None)
            health.append(time.monotonic() - began)
            first.join()
            second.join()
        self.assertEqual(seen, [None, expiry])
        self.assertEqual((code, [r[1]["action"] for r in replies]), (200, ["done", "done"]))
        self.assertGreater(health[0], tick * 0.5)                         # health waited behind the running tick (the owner thread is one)
        self.assertLess(health[0], 2 * tick + 2.0)                        # and not behind unbounded work
        kinds = [k for k, _ in order]
        self.assertEqual(kinds, ["start", "end", "start", "end"])         # the two walks never overlapped
