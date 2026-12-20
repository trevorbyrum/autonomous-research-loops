"""Offline Docker CLI network lifecycle and command diagnostic tests."""
import contextlib
import copy
import hashlib
import json
import os
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

from gen2.app.live import ScratchBatch
from gen2.core.canonical import bytes_digest
from gen2.supervisor import docker_cli as d
from gen2.supervisor.isolation import LiveProfileRefused
from gen2.supervisor.spool import Spool
from gen2.tests import router_fixtures as rf
from gen2.tests import test_supervisor_live as live
from gen2.tests.test_docker_cli import CID, GENERATION, NET, DockerBoundaryFixture
from gen2.tests.test_rejection import ROW, jl

EGRESS = {"name": "example-egress", "subnet": "192.0.2.0/29", "gateway": "192.0.2.1", "dns": "198.51.100.53"}


def artifact(data, media, kind=None):
    return {"content_hash": bytes_digest(data), "size_bytes": len(data), "media_type": media}


def collected(kind):
    return artifact(kind.encode(), "application/x-ndjson" if kind == "access" else "application/json")


class DockerNetworkBoundary(DockerBoundaryFixture, unittest.TestCase):
    def test_cli_failure_journals_bounded_diagnostics_and_excludes_container_logs(self):
        diagnostics = b"Error response from daemon: Pool overlaps with other one on this address space"
        sensitive = b"synthetic-secret-value"
        with mock.patch.object(d.Path, "read_bytes", return_value=b"pinned"), \
                mock.patch.object(d, "CLI_SHA", hashlib.sha256(b"pinned").hexdigest()):
            for args, code, stderr, expected in ((("network", "create", "job"), 1, diagnostics + b" " + sensitive, "network_pool_overlap"),
                                                 (("network", "create", "warning"), 0, sensitive, "unrecognized"),
                                                 (("inspect", CID), 1, sensitive, "unrecognized"),
                                                 (("inspect", NET), 0, b"x" * 4096 + diagnostics, "unrecognized"),
                                                 (("logs", CID), 1, sensitive, None)):
                with self.subTest(args=args):
                    # An injected transport can return oversize bytes. Native capture raises before returning.
                    self.execute.return_value = (code, sensitive, stderr)
                    with self.assertRaisesRegex(LiveProfileRefused, "^cli_failed$"):
                        self.cli._command(args)
                    journal = self.job.read("docker.json")
                    self.assertNotIn(sensitive.decode(), json.dumps(journal))
                    entry = next(e for e in journal.values() if e["intent"][3:] == list(args))
                    self.assertEqual(entry["exit_code"], code)
                    if expected is None:
                        self.assertNotIn("stderr", entry)
                        self.assertNotIn("stdout", entry)
                    else:
                        self.assertIn("stderr", entry)
                        self.assertEqual(entry["stderr"], expected)

    def test_native_stderr_overflow_leaves_only_the_mutation_intent(self):
        def execute(job, argv, env, deadline, bounds):
            command = (sys.executable, "-c", "import sys; sys.stderr.write('x' * 4097)")
            return d.capture(job, command, env, deadline, bounds)

        args = ("network", "rm", NET)
        with mock.patch.object(d.Path, "read_bytes", autospec=True, side_effect=lambda p: b"pinned" if str(p) == d.CLI else self.real_read_bytes(p)), \
                mock.patch.object(d, "CLI_SHA", hashlib.sha256(b"pinned").hexdigest()):
            with self.assertRaisesRegex(LiveProfileRefused, "^cli_overflow$"):
                d._journal_command(self.job, execute, time.monotonic, args, time.monotonic() + 5)
        self.assertEqual(list(self.job.read("docker.json").values()),
                         [{"intent": [d.CLI, "--host", "unix://" + d.SOCKET, *args]}])

    def test_network_exact_create_and_topology_refusals(self):
        view = {"Id": NET, "Internal": True, "EnableIPv6": False, "Driver": "bridge",
                "IPAM": {"Config": [{"Subnet": "172.31.254.0/29"}]}, "Containers": {}}
        with mock.patch.object(d.Path, "read_bytes", autospec=True, side_effect=lambda path: b"pinned-cli" if str(path) == d.CLI else self.real_read_bytes(path)), mock.patch.object(d, "CLI_SHA", hashlib.sha256(b"pinned-cli").hexdigest()):
            cases = [{}, {"Id": CID}, {"Internal": False}, {"Containers": {CID: {}}}, {"Driver": "host"}]
            for index, change in enumerate(cases):
                generation = f"{index:032x}"
                self.execute.reset_mock()
                self.execute.side_effect = [(0, NET.encode(), b""), (0, json.dumps([{**view, **change}]).encode(), b"")]
                before = self.job.read("network-job.json")
                if change:
                    with self.assertRaisesRegex(LiveProfileRefused, "network_(inspect|members)"):
                        self.cli.network(generation)
                    self.assertEqual(self.job.read("network-job.json"), before)
                else:
                    self.assertEqual(self.cli.network(generation), NET)
                self.assertEqual(self.execute.call_count, 2)
                self.assertEqual(self.execute.call_args_list[0].args[1], (d.CLI, "--host", "unix://" + d.SOCKET,
                    "network", "create", "--internal", "--driver", "bridge", "--subnet", "172.31.254.0/29",
                    "--opt", "com.docker.network.bridge.gateway_mode_ipv4=isolated", "gen2-2e1-live-job-" + generation))
                self.assertIn("intent", next(iter(self.job.read("docker.json").values())))

    def test_relay_sequence_and_refusal_rows(self):
        """I/L/E: ordered end/closure/collection, no complete marker on uncertainty; actual fixture end and collection; other Docker operations are sequencing doubles."""
        upstream, relay, fixture_id = "d" * 64, "e" * 64, "f" * 64
        record = {"Id": relay, "Image": "sha256:" + CID, "Config": {}, "HostConfig": {}, "NetworkSettings": {"Networks": {}}}
        jobn, fixn = "gen2-2e1-live-job-" + GENERATION, "gen2-2e1-live-fixture-" + GENERATION
        self.job.write("network-job.json", {"Id": NET, "Name": jobn})
        created = lambda **over: {**record, "NetworkSettings": {"Networks": {jobn: {"NetworkID": "", "IPAMConfig": {"IPv4Address": "172.31.254.2"}},
                                                                            fixn: {"NetworkID": "", "IPAMConfig": {"IPv4Address": "172.31.252.2"}}, **over}}}   # the real daemon's created state: every ID empty
        connected = created()
        topology = {"relay_topology": created(**{fixn: {"NetworkID": "", "IPAMConfig": {"IPv4Address": "172.31.252.9"}}}),
                    "relay_topology_id": created(**{fixn: {"NetworkID": "9" * 64, "IPAMConfig": {"IPv4Address": "172.31.252.2"}}}),
                    "relay_topology_extra": created(extra={"NetworkID": "", "IPAMConfig": None}), "relay_topology_job_ip": created(**{jobn: {"NetworkID": "", "IPAMConfig": {"IPv4Address": "172.31.254.9"}}})}
        member = {"NetworkID": upstream, "IPAMConfig": {"IPv4Address": "172.31.252.3"}, "Aliases": None}
        fixture = {**record, "Id": fixture_id, "NetworkSettings": {"Networks": {"fixture-upstream": member}}}   # created ON lane C's per-attempt network (a `none`-mode container joins nothing)
        # the fixture's network and its members as the daemon would show them, and the single-operand ways the hand-off can be wrong
        view = {"Id": upstream, "Name": fixn, "Internal": True, "EnableIPv6": False, "Driver": "bridge", "IPAM": {"Config": [{"Subnet": d.NETWORKS["fixture"]}]}, "Containers": {fixture_id: {}}}
        wrong = {"fixture_network_none": {"NetworkSettings": {"Networks": {"none": {"NetworkID": "9" * 64, "IPAMConfig": None, "Aliases": None}}}},   # the retained T9 native shape: connect was refused by the daemon
                 "fixture_network_ip": {"NetworkSettings": {"Networks": {"fixture-upstream": {**member, "IPAMConfig": {"IPv4Address": "172.31.252.9"}}}}},
                 "fixture_network_two": {"NetworkSettings": {"Networks": {"fixture-upstream": member, "other": {**member, "NetworkID": "8" * 64}}}},
                 "fixture_network_short": {"NetworkSettings": {"Networks": {"fixture-upstream": {**member, "NetworkID": "abc"}}}}}
        views = {"fixture_network_members": {**view, "Containers": {fixture_id: {}, "7" * 64: {}}}, "fixture_network_members_empty": {**view, "Containers": {}},
                 "fixture_network_members_open": {**view, "Internal": False}, "fixture_network_members_v6": {**view, "EnableIPv6": True},
                 "fixture_network_members_subnet": {**view, "IPAM": {"Config": [{"Subnet": "172.31.250.0/29"}]}}}
        slots = {n: str(self.root / n) for n in ("out", "evidence")}
        for path in slots.values():
            (Path(path) / GENERATION).mkdir(parents=True)
        fixture_directory = Path(slots["evidence"]) / ("4" * 32)
        fixture_directory.mkdir()
        fixture.update(Mounts=[{"Type": "bind", "Source": str(fixture_directory), "Destination": "/evidence"}],
                       HostConfig={"PidMode": "", "RestartPolicy": {"Name": "no", "MaximumRetryCount": 0},
                                   "Mounts": [{"Type": "bind", "Source": str(fixture_directory), "Target": "/evidence"}]},
                       State={"StartedAt": "2026-11-13T01:00:00Z"})
        for key, mounts in {"missing": [], "multiple": fixture["Mounts"] * 2,
                            "wrong_destination": [{**fixture["Mounts"][0], "Destination": "/other"}],
                            "wrong_type": [{**fixture["Mounts"][0], "Type": "volume"}],
                            "out_of_slot": [{**fixture["Mounts"][0], "Source": str(self.root / ("4" * 32))}],
                            "bad_generation": [{**fixture["Mounts"][0], "Source": str(fixture_directory.parent / "bad")} ]}.items():
            wrong["fixture_mount_" + key] = {"Mounts": mounts}
        for key, change in {"mount_source": {"Mounts": [{"Type": "bind", "Source": "/other", "Target": "/evidence"}]},
                            "multiple": {"Mounts": fixture["HostConfig"]["Mounts"] * 2}, "pid": {"PidMode": "host"},
                            "restart": {"RestartPolicy": {"Name": "always"}}}.items():
            wrong["fixture_host_" + key] = {"HostConfig": {**fixture["HostConfig"], **change}}
        self.cli.plan.update(generation=GENERATION, slots=slots, binds={"out": str(Path(slots["out"]) / GENERATION)}, fixture=fixture)
        self.job.write("identity.json", {"pid": os.getpid()})
        self.job.write("relay.json", record)
        live_wrong = {"fixture_live_mount_source": {"Mounts": [{"Type": "bind", "Source": "/other", "Destination": "/evidence"}]},   # DCK-03: only the daemon's own top-level mounts contradict the plan
                      "fixture_live_mount_missing": {"Mounts": []},
                      "fixture_live_mount_type": {"Mounts": [{**fixture["Mounts"][0], "Type": "volume"}]},
                      "fixture_live_mount_destination": {"Mounts": [{**fixture["Mounts"][0], "Destination": "/elsewhere"}]}}
        for reason in (None, "backend_unsupervised", "initializer_failed", "ingress_not_closed", "relay_drain", "relay_stop_failed", "fixture_stop_failed", "end_binding", "end_state", "end_unconfirmed", "collection_absent", "collection_identity", "generation_symlink", *wrong, *views, *topology, *live_wrong):
            with self.subTest(reason=reason), contextlib.ExitStack() as stack:
                shown = copy.deepcopy({**fixture, **wrong.get(reason, {})})
                self.cli.plan["fixture"] = shown
                live = copy.deepcopy({**shown, **live_wrong[reason]}) if reason in live_wrong else shown
                network_view = views.get(reason, view)
                connected = topology.get(reason, created())
                batch, watch = mock.Mock(), mock.Mock()
                (fixture_directory / "fixture.json").write_bytes(b'{"v":1,"requests":[{"model":"gpt-6.1-terra"}]}')
                if reason == "generation_symlink":
                    fixture_directory.rename(fixture_directory.with_name("saved"))
                    fixture_directory.symlink_to(fixture_directory.with_name("saved"), target_is_directory=True)
                actual_batch = d.EvidenceBatch(Spool(self.root / "spool", quota_bytes=64 << 20), "fleet:fixture")
                actual_end = self.cli.end
                def collect(*args, **kwargs):
                    if kwargs["kind"] == "fixture":
                        return actual_batch.collect(*args, **kwargs)
                    return collected(kwargs["kind"])
                def end(cid, role="runner"):
                    if role == "fixture":
                        return actual_end(cid, role)
                    return {"State": {"ExitCode": int(reason == "initializer_failed" if role == "initializer" else reason == "relay_stop_failed" if role == "relay" else True)}}
                def contain(cid, *, role):
                    if role == "fixture":
                        if reason == "fixture_stop_failed":
                            raise LiveProfileRefused(reason)
                        if reason == "collection_absent":
                            (fixture_directory / "fixture.json").unlink()
                        if reason == "collection_identity":
                            fixture_directory.rename(fixture_directory.with_name("saved"))
                            fixture_directory.mkdir()
                final = {**fixture, "State": {"StartedAt": fixture["State"]["StartedAt"], "FinishedAt": "2026-11-13T01:01:00Z",
                                             "ExitCode": 143, "Status": "exited", "Pid": 0, "Error": "",
                                             **{k: False for k in ("Running", "Restarting", "Paused", "OOMKilled")}}}
                if reason == "end_binding": final = {**final, "Image": "sha256:" + "9" * 64}
                if reason == "end_state":
                    self.cli.plan["fixture"] = copy.deepcopy(fixture)
                    final["State"]["StartedAt"] = "2026-11-13T01:00:01Z"
                    shown["State"] = dict(final["State"])  # a restart before admission must not replace the protected start snapshot
                def command(args, long=False):
                    if args[0] == "wait": return b"0" if reason == "end_unconfirmed" else b"143"
                    if args[0] == "rm" or args[:2] == ("network", "rm"):
                        return b""
                    return json.dumps([network_view if args[2] == upstream else {"Id": NET, "Containers": {relay: {}, **({CID: {}} if reason == "ingress_not_closed" else {})}}]).encode()
                stack.enter_context(mock.patch.object(d, "free_space"))
                stack.enter_context(mock.patch.object(d, "contain_job"))
                stack.enter_context(mock.patch.object(d.jobs, "members", return_value=[] if reason == "backend_unsupervised" else [os.getpid()]))
                batch.held = {"access": b"", "events": b"", "fixture": b'{"v":1,"requests":[{"model":"gpt-6.1-terra"}]}'}
                batch.collect.side_effect = collect
                batch.stage.side_effect = artifact
                actions = {"create_auxiliary": [CID, relay], "start": None, "end": end, "network": [NET], "endpoint": None, "create_runner": CID,
                           "inspect": [live, connected, {"NetworkSettings": {"Networks": {}}}, final], "contain": contain, "runtime": None, "close_admission": None,
                           "drain": None if reason != "relay_drain" else LiveProfileRefused("relay_drain"), "logs": (b"events", b"diagnostics"), "_command": command}
                for name, result in actions.items():
                    patched = stack.enter_context(mock.patch.object(self.cli, name, **({"side_effect": result} if isinstance(result, (list, BaseException)) or callable(result) else {"return_value": result})))
                    watch.attach_mock(patched, name)
                if reason == "backend_unsupervised":
                    self.refused(lambda: self.cli.run(batch), reason)
                elif reason == "generation_symlink":
                    with self.assertRaisesRegex(LiveProfileRefused, "^collection_generation$"):
                        self.cli.run(batch)
                    self.assertIsNone(self.job.read("docker-complete.json"))
                elif reason:
                    expected = "fixture_evidence_mount" if reason.startswith("fixture_mount_") or reason in live_wrong or reason in ("fixture_host_mount_source", "fixture_host_multiple") else "fixture_runtime" if reason.startswith("fixture_host_") else "fixture_network" if reason in wrong else "fixture_network_members" if reason in views else "relay_topology" if reason in topology else reason
                    with self.assertRaisesRegex(LiveProfileRefused, "^" + expected + "$"):
                        self.cli.run(batch)
                    self.assertNotIn(mock.call.endpoint("connect", mock.ANY, mock.ANY, mock.ANY), watch.mock_calls) if reason in (*wrong, *views) else None
                    self.assertNotIn(mock.call.start(relay, "relay"), watch.mock_calls) if reason in topology else None   # refused before the relay starts   # refused before any connect
                    self.assertIsNotNone(self.job.read("docker-attempt.json"))
                    self.assertIsNone(self.job.read("docker-complete.json"))
                    if reason not in ("collection_absent", "collection_identity"):
                        batch.collect.assert_not_called()
                else:
                    refs = self.cli.run(batch)
                    self.assertEqual(len(refs), 6)
                    self.assertEqual(self.job.read("docker-complete.json")["disposition"]["disposition"], "unknown")
                    watch.assert_has_calls([mock.call.start(CID), mock.call.close_admission(), mock.call.end(CID), mock.call.endpoint("disconnect", NET, CID), mock.call._command(("network", "inspect", NET)), mock.call.inspect(CID), mock.call.drain(), mock.call.contain(relay, role="relay"), mock.call.end(relay, "relay"), mock.call.contain(fixture_id, role="fixture"), mock.call.end(fixture_id, "fixture"), mock.call._command(("wait", fixture_id), long=False), mock.call.inspect(fixture_id), mock.call.logs(CID)])
                    removals = [c.args[0] for c in watch._command.call_args_list if c.args[0][:1] == ("rm",) or c.args[0][:2] == ("network", "rm")]
                    self.assertEqual(removals, [("rm", relay), ("network", "rm", NET)])
                    self.refused(lambda: self.cli.remove(CID, False), "remove_before_ack")
                    self.assertEqual(batch.collect.call_count, 3)
                    self.assertEqual(self.job.read("fixture-start.json"), fixture)
                    self.assertEqual(self.job.read("fixture-end.json"), final)
                    self.assertEqual(actual_batch.held["fixture"], (fixture_directory / "fixture.json").read_bytes())
                    self.assertIsNone(self.job.read("containment.json"))
                if fixture_directory.is_symlink(): fixture_directory.unlink()
                saved = fixture_directory.with_name("saved")
                if saved.exists():
                    if fixture_directory.exists(): fixture_directory.rmdir()
                    saved.rename(fixture_directory)
                for name in ("docker-attempt.json", "docker-generations.json", "docker-complete.json"):
                    (self.job.dir / name).unlink(missing_ok=True)
                self.job.write("relay.json", record)

    def real_world(self):
        """A real-route cli: manifest without the fixture role, the plan's route, approved egress bridge, output = judgment."""
        manifest = {**self.manifest, "route": "real", "images": {r: v for r, v in self.manifest["images"].items() if r != "fixture"},
                    "configurations": {r: v for r, v in self.manifest["configurations"].items() if r != "fixture"}}
        cli = d.DockerCLI(self.job, manifest, lambda pin: b"configuration", "reviewed-tree", execute=self.execute, now=lambda: 10, clock=lambda: 1000.0)
        slots = {n: str(self.root / n) for n in ("out", "evidence")}
        for path in slots.values():
            (Path(path) / GENERATION).mkdir(parents=True, exist_ok=True)
        egress = "9" * 64
        cli.plan.update(generation=GENERATION, slots=slots, binds={"out": str(Path(slots["out"]) / GENERATION)}, route="real", output="judgment",
                        egress={"network_id": egress, **EGRESS})
        self.job.write("identity.json", {"pid": os.getpid()})
        self.job.write("docker-plan.json", cli.plan)
        self.job.write("order.json", {**self.job.read("order.json"), "plan": cli.plan})
        self.job.write("docker.json", {})
        relay = "e" * 64
        record = {"Id": relay, "Image": "sha256:" + CID, "Config": {}, "HostConfig": {}, "NetworkSettings": {"Networks": {}}}
        self.job.write("relay.json", record)
        return cli, egress, relay, record

    def real_run(self, cli, egress, relay, record, *, collect=None, end_error=None, batch=None, logs=(b"events", b"diagnostics"), code=1, egress_case=None):
        job_name = "gen2-2e1-live-job-" + GENERATION
        connected = {**record, "NetworkSettings": {"Networks": {job_name: {"NetworkID": "", "IPAMConfig": {"IPv4Address": "172.31.254.2"}},
                                                               EGRESS["name"]: {"NetworkID": "", "IPAMConfig": None}}}}
        # Project the N10 handoff inspect and the retained Docker start/end probe onto this attempt's IDs.
        bridge = {"Id": egress, "Name": EGRESS["name"], "Internal": False, "Scope": "local", "Driver": "bridge",
                  "EnableIPv4": True, "EnableIPv6": egress_case == "ipv6", "IPAM": {"Config": [{"Subnet": "192.0.2.0/29", "Gateway": "192.0.2.1"}]},
                  "Options": {"com.docker.network.bridge.gateway_mode_ipv4": "nat"}, "Containers": {}}
        states = json.loads((Path(__file__).parent / "fixtures/docker_inspect/log-probe-20261110.json").read_bytes())
        endpoint = {"NetworkID": egress, "IPAMConfig": None, "EndpointID": "7" * 64, "IPAddress": "192.0.2.2", "GlobalIPv6Address": ""}
        started = {**record, "State": states["started"]["State"], "NetworkSettings": {"Networks": {
            job_name: {**connected["NetworkSettings"]["Networks"][job_name], "NetworkID": NET}, EGRESS["name"]: endpoint}}}
        self.job.write("relay-start.json", started)
        (self.job.dir / "relay.cid").write_text(relay)
        member = {"EndpointID": endpoint["EndpointID"], "IPv4Address": "192.0.2.2/29"}
        foreign = "8" * 64
        stopped = disconnected = False
        relay_reads = job_network_reads = 0

        def execute(job, argv, env, deadline, bounds):
            nonlocal stopped, disconnected, relay_reads, job_network_reads
            args = argv[3:]
            shown = {"Id": CID, "NetworkSettings": {"Networks": {}}}
            if args == ("wait", relay):
                stopped = True
                bridge["Containers"] = {foreign: member} if egress_case == "foreign" else {relay: member} if egress_case in ("clean", "stale", "failed", "ipv6") else {}
                return 0, b"0", b""
            if args == ("network", "disconnect", egress, relay):
                self.assertEqual(bridge["Containers"], {relay: member})
                bridge["Containers"].pop(relay)
                disconnected = True
            if args == ("inspect", relay):
                shown = connected
                if stopped:
                    relay_reads += 1
                    if disconnected and egress_case == "failed":
                        return 1, b"", b"inspect failed"
                    networks = dict(started["NetworkSettings"]["Networks"])
                    if disconnected and egress_case != "stale":
                        del networks[EGRESS["name"]]
                    elif egress_case in (None, "already empty", "foreign", "name", "ipam", "rm failed") or (egress_case == "empty then stale" and relay_reads < 3):
                        networks[EGRESS["name"]] = {**endpoint, "EndpointID": "", "IPAddress": ""}
                    shown = {**started, "State": states["ended"]["State"], "NetworkSettings": {"Networks": networks}}
            if args[:2] == ("network", "create"):
                return 0, NET.encode() + b"\n", b""
            if args == ("network", "rm", NET) and egress_case == "rm failed":
                return 1, b"", b"network has active endpoints"
            if args == ("network", "inspect", NET):
                shown = {"Id": NET, "Name": job_name, "Internal": True, "EnableIPv6": False, "Driver": "bridge",
                         "IPAM": {"Config": [{"Subnet": d.NETWORKS["job"]}]}, "Containers": {relay: {}} if job_network_reads else {}}
                job_network_reads += 1
            elif args == ("network", "inspect", egress):
                shown = bridge
            if args[0] == "inspect" or args[:2] == ("network", "inspect"):
                return 0, json.dumps([shown]).encode(), b""
            return 0, b"", b""

        if batch is None:
            batch = mock.Mock()
            batch.held = {"access": b"", "events": b"", "judgment": b'{"judgment_version": "x"}'}
            batch.collect.side_effect = collect or (lambda *a, kind, **k: collected(kind))
            batch.stage.side_effect = artifact
        relay_end = cli.end
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.object(d.jobs, "members", return_value=[os.getpid()]))
            stack.enter_context(mock.patch.object(d.Path, "read_bytes", autospec=True, side_effect=lambda p: b"pinned" if str(p) == d.CLI else self.real_read_bytes(p)))
            stack.enter_context(mock.patch.object(d, "CLI_SHA", hashlib.sha256(b"pinned").hexdigest()))
            self.execute.reset_mock(side_effect=True)
            self.execute.side_effect = execute
            actions = {"create_auxiliary": [CID, relay], "start": None, "end": end_error or (lambda cid, role="runner": relay_end(cid, role)
                       if role == "relay" else {"State": {"ExitCode": code if role == "runner" else 0}}),
                       "create_runner": CID, "contain": None, "logs": logs, "runtime": None, "drain": None}
            watch = mock.Mock()
            for name, result in actions.items():
                patched = stack.enter_context(mock.patch.object(cli, name, **({"side_effect": result} if isinstance(result, (list, BaseException)) or callable(result) else {"return_value": result})))
                watch.attach_mock(patched, name)
            watch.attach_mock(stack.enter_context(mock.patch.object(cli, "endpoint", wraps=cli.endpoint)), "endpoint")
            contained = stack.enter_context(mock.patch.object(d, "contain_job", wraps=d.contain_job if egress_case else None))
            try:
                refs = cli.run(batch)
            except BaseException as error:
                return error, batch, watch, contained
            return refs, batch, watch, contained

    def test_real_route_reuse_requires_the_original_bridge_and_relay_readbacks(self):
        mismatches = {"name": {"name": "approved-egress"}, "ipam": {"subnet": "192.0.2.8/29", "gateway": "192.0.2.9"}}
        for case in ("clean", "already empty", "ipv6", "stale", "empty then stale", "failed", "foreign", *mismatches):
            with self.subTest(case=case):
                self.fresh()
                cli, egress, relay, record = self.real_world()
                cli.plan["egress"].update(mismatches.get(case, {}))
                result, batch, _, contained = self.real_run(cli, egress, relay, record, egress_case=case)
                calls = [call.args[1][3:] for call in self.execute.call_args_list]
                disconnect = ("network", "disconnect", egress, relay)
                pair = [("network", "inspect", egress), ("inspect", relay)]
                mutation = [disconnect] if case in ("clean", "stale", "failed") else []
                expected = pair + mutation + ([] if case in ("foreign", "ipv6", *mismatches) else pair)
                tail = calls[calls.index(("wait", relay)) + 2:]
                self.assertEqual(tail[:len(expected)], expected)
                self.assertEqual(calls.count(disconnect), len(mutation))
                receipt = (self.job.read("containment.json") or {}).get("egress")
                self.assertIsNotNone(receipt)
                self.assertEqual(receipt["confirmed"], case in ("clean", "already empty"))
                if case in ("failed", "stale", "empty then stale"):
                    self.assertEqual(receipt["after"]["bridge"]["Containers"], {})
                    self.assertEqual("relay_networks" in receipt["after"], case != "failed")
                if receipt["confirmed"]:
                    self.assertEqual(receipt["after"]["bridge"]["Containers"], {})
                    self.assertFalse(receipt["after"]["relay_networks"].get(EGRESS["name"], {}).get("EndpointID"))
                    self.assertEqual(self.job.read("docker-complete.json")["refs"], result)
                    contained.assert_not_called()
                else:
                    self.assertIsNone(self.job.read("docker-complete.json"))
                    self.assertIsInstance(result, d.ContainFailed)
                    batch.collect.assert_not_called()
                    if case == "ipv6":
                        self.assertIs(self.job.read("network-upstream.json")["EnableIPv6"], True)
                        self.assertIs(receipt["before"]["bridge"]["EnableIPv6"], True)
                    if case in ("ipv6", *mismatches):
                        self.assertEqual(str(result.__context__), "egress_bridge_properties")
                        self.assertIsNotNone(self.job.read(d.SEAL))
                    if case == "foreign":
                        self.assertEqual(set(receipt["before"]["bridge"]["Containers"]), {"8" * 64})
                        self.assertFalse(any("8" * 64 in args for args in calls))

    def test_invalid_egress_approval_refuses_before_network_actions(self):
        for change in ({"gateway": None}, {"subnet": "192.0.2.1/29"}, {"gateway": "192.0.2.2"}):
            with self.subTest(change=change):
                self.fresh()
                cli, egress, relay, record = self.real_world()
                cli.plan["egress"] = {k: v for k, v in (cli.plan["egress"] | change).items() if v is not None}
                error, _, watch, _ = self.real_run(cli, egress, relay, record)
                self.assertIsInstance(error, LiveProfileRefused)
                self.assertEqual(str(error), "profile_egress_network")
                self.assertEqual(watch.mock_calls, [])
                self.execute.assert_not_called()
                self.assertIsNone(self.job.read("docker-attempt.json"))

    def test_a_real_route_run_has_no_fixture_joins_the_egress_bridge_by_id_and_collects_the_judgment(self):
        cli, egress, relay, record = self.real_world()
        refs, batch, watch, contained = self.real_run(cli, egress, relay, record, code=0)
        self.assertEqual(len(refs), 5)                                              # events, diagnostics, judgment, access, usage: no fixture file
        self.assertEqual([c.kwargs["kind"] for c in batch.collect.call_args_list], ["judgment", "access"])
        self.assertIn(mock.call.endpoint("connect", egress, relay, None), watch.mock_calls)   # joined by the plan's ID, no fixed address
        self.assertNotIn("fixture", " ".join(str(c) for c in watch.mock_calls))
        done = self.job.read("docker-complete.json")
        self.assertEqual(done["disposition"]["disposition"], "unknown")             # this fake leaves no log row; classification used route=real
        contained.assert_not_called()
        commands = [call.args[1][3:] for call in self.execute.call_args_list]
        self.assertEqual([args for args in commands if args[:1] == ("rm",) or args[:2] == ("network", "rm")],
                         [("rm", relay), ("network", "rm", NET)])
        self.refused(lambda: cli.remove(CID, False), "remove_before_ack")
        self.assertEqual(self.removal_record(), {"intent": [d.CLI, "--host", "unix://" + d.SOCKET, "network", "rm", NET], "stdout": ""})

    def removal_record(self):
        receipts = [e for e in self.job.read("docker.json").values() if e["intent"][3:] == ["network", "rm", NET]]
        self.assertEqual(len(receipts), 1, "expected one job-network removal receipt")
        return receipts[0]

    def test_normal_network_removal_failure_keeps_the_end_unconfirmed(self):
        cli, egress, relay, record = self.real_world()
        error, *_ = self.real_run(cli, egress, relay, record, egress_case="rm failed")
        self.assertIsInstance(error, d.ContainFailed)
        self.assertIsNone(self.job.read("docker-complete.json"))
        receipt = self.removal_record()
        self.assertIn("stderr", receipt)
        self.assertEqual(receipt["stderr"], "network_active_endpoints")
        self.assertEqual([c.args[1][3:] for c in self.execute.call_args_list].count(("network", "rm", NET)), 1)

    def test_normal_publication_is_create_only_an_end_fact_that_appears_first_is_retained_and_the_run_fails_closed(self):
        for raw in ("[]", "null", "{", json.dumps({"origin": {"x": 1}, "refs": [], "usage": "refused"})):
            with self.subTest(raw=raw):
                for name in ("docker-attempt.json", "docker-complete.json"):
                    (self.job.dir / name).unlink(missing_ok=True)
                cli, egress, relay, record = self.real_world()
                def appears(*a, **k):   # the end fact is published by someone else between classification and our publication
                    (self.job.dir / "docker-complete.json").write_text(raw)
                    return {}
                with mock.patch.object(d.rejection, "usage_record", appears):
                    error, *_ = self.real_run(cli, egress, relay, record)
                self.assertIsInstance(error, LiveProfileRefused)
                self.assertEqual((self.job.dir / "docker-complete.json").read_text(), raw)

    def test_stdout_echo_of_successful_judgment_survives_final_settlement(self):
        world = live.RealRoute()
        world.setUp()
        self.addCleanup(world.tearDown)
        supervisor = world.live_supervisor()
        job = world.prepare(supervisor)
        self.assertEqual(supervisor.advance(live.MAIN, valid_until=live.WALK_EXPIRY), "running")
        cli, egress, relay, record = self.real_world()
        cli.job = job
        cli.plan["origin"] = job.read("docker-plan.json")["origin"]
        job.write("relay.json", record)
        answer = b'{"judgment_version":"judgment-review/1","outcome":"sufficient","summary":"ok"}'
        (self.root / "out" / GENERATION / "judgment.json").write_bytes(answer)
        (self.root / "evidence" / GENERATION / "access.jsonl").write_bytes(jl(ROW))

        with mock.patch.object(self, "job", job):
            refs, _, _, contained = self.real_run(cli, egress, relay, record,
                batch=ScratchBatch(job.scratch), logs=(answer, b""), code=0)
        if isinstance(refs, BaseException):
            raise refs
        contained.assert_not_called()
        self.assertEqual(job.read("docker-complete.json")["refs"], refs)
        self.assertEqual(live.LiveStart.drive(world, supervisor), "committed")
        self.assertEqual(world.journal()["settled"], "committed")
        self.assertEqual(supervisor.incidents(), [])
        (intent,) = world.audit("dispatch_authorized")
        (result,) = world.audit("dispatch_result")
        self.assertEqual((result["charge_minor_units"], result["response"]["charge_state"]), (intent["upper_minor_units"], "worst_case"))
        digest = bytes_digest(answer)
        self.assertEqual({ref["media_type"] for ref in result["evidence"]["artifacts"] if ref["content_hash"] == digest},
                         {"application/json", "application/octet-stream"})
        self.assertEqual(world.spool.read(digest, topic_id=rf.TOPIC), answer)
        self.assertEqual(world.value("SELECT media_type FROM artifacts WHERE content_hash = ?", digest), "application/json")

    def test_a_failed_exit_never_opens_the_answer_file(self):
        cli, egress, relay, record = self.real_world()
        refs, batch, *_ = self.real_run(cli, egress, relay, record, code=2)
        self.assertEqual(len(refs), 4)                                              # events, diagnostics, access, usage: no judgment ref
        self.assertEqual([c.kwargs["kind"] for c in batch.collect.call_args_list], ["access"])

    def retained(self, *, judgment, code=1, access=None, events=b"", kind="out"):
        """A real route run over real scratch files and the real EvidenceBatch: `judgment` None = no leaf, b"" = the 0.169 convention (its destination is
        bound, created empty, before the turn and a failed turn never writes it: exec/src/lib.rs:1086, event_processor_with_jsonl_output.rs:541). Operands are the retained
        failed-turn events and one 401 relay row, authored independently of the classifier."""
        cli, egress, relay, record = self.real_world()
        out, evidence = self.root / "out" / GENERATION, self.root / "evidence" / GENERATION
        if judgment is not None:
            fd = os.open(out / "judgment.json", os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NOCTTY | os.O_NONBLOCK, 0o600)   # the CLI's own open
            try:
                os.write(fd, judgment) if judgment else None
            finally:
                os.close(fd)
        if access is not False:
            (evidence / "access.jsonl").write_bytes(jl({**ROW, "upstream": "203.0.113.7:443"}) if access is None else access)
        batch = d.EvidenceBatch(Spool(self.root / "spool", quota_bytes=64 << 20), "fleet:real")
        with mock.patch.object(d, "free_space"):
            result, *_ = self.real_run(cli, egress, relay, record, batch=batch, logs=(events, b"diagnostics"), code=code)
        return result, batch, self.job.read("docker-complete.json")

    def fresh(self):
        for name in ("docker-attempt.json", "docker-complete.json", "docker-generations.json", "containment.json", d.SEAL):
            (self.job.dir / name).unlink(missing_ok=True)
        for leaf in (self.root / "out" / GENERATION / "judgment.json", self.root / "evidence" / GENERATION / "access.jsonl"):
            leaf.unlink(missing_ok=True)

    def test_a_failed_exit_is_classified_and_leaves_the_answer_file_uncollected_whatever_it_holds_or_says(self):
        for code in (1, 2, 137):
            for label, judgment in (("absent", None), ("empty", b""), ("whitespace", b" "), ("valid", b'{"judgment_version": "x"}')):
                with self.subTest(code=code, judgment=label):
                    self.fresh()
                    refs, batch, done = self.retained(judgment=judgment, code=code)
                    self.assertEqual(done["disposition"], {"disposition": "credentials_rejected", "reason": "relay_401"})
                    self.assertEqual(len(refs), 4)                                  # events, diagnostics, access, usage
                    self.assertNotIn("judgment", batch.held)
                    self.assertEqual(done["refs"], refs)

    def test_the_rejection_does_not_depend_on_what_the_cli_printed(self):
        canonical = jl({"type": "thread.started"}, {"type": "turn.started"}, {"type": "turn.failed", "error": {"message": "401"}})
        extras = ({"type": "warning"}, {"type": "turn.completed", "usage": {"input_tokens": 3}}, {"type": ["turn.failed"]},
                  {"type": "item.completed", "item": {"type": "agent_message", "text": "ok"}}, {"unrelated": 1}, {"type": "turn.failed"})
        for label, events, code in (("none", b"", 2), ("unfamiliar", jl({"type": "warning"}, {"type": "turn.failed"}, {"type": "turn.failed"}), 2),
                                    ("list type", jl({"type": ["turn.failed"]}, {"type": {"a": 1}}), 2), ("not json", b"{not json", 2),
                                    *((f"canonical + {extra}", canonical + jl(extra), 1) for extra in extras)):   # F-1: a list-valued type once raised TypeError
            with self.subTest(label):
                self.fresh()
                _, batch, done = self.retained(judgment=None, code=code, events=events)
                self.assertEqual(done["disposition"]["disposition"], "credentials_rejected")
                self.assertEqual(done["usage"], "recorded")
                if "usage" not in label:   # no well-formed completed turn: every staged count is unknown, none invented
                    counts = json.loads(batch.spool.read(done["refs"][-1]["content_hash"], topic_id="fleet:real"))["usage"]   # the published usage artifact, not the call's return value
                    self.assertEqual({k: counts[k]["state"] for k in ("input_tokens", "output_tokens", "cached_tokens")}, dict.fromkeys(("input_tokens", "output_tokens", "cached_tokens"), "unknown"))

    def test_a_successful_exit_collects_a_nonempty_answer_and_refuses_an_empty_or_missing_one(self):
        self.fresh()
        refs, batch, done = self.retained(judgment=b'{"judgment_version": "x"}', code=0)
        self.assertIn("judgment", batch.held)
        self.assertEqual(done["disposition"]["disposition"], "unknown")             # exit 0 is never a rejection
        for label, judgment, reason in (("empty", b"", "collection_empty"), ("missing", None, "collection_absent")):
            with self.subTest(label):
                self.fresh()
                error, _, done = self.retained(judgment=judgment, code=0)
                self.assertRegex(str(error), "^" + reason + "$")
                self.assertIsNone(done)                                             # no completion: containment's fallback is the only end fact

    def test_empty_or_missing_access_and_an_unsafe_judgment_are_never_swallowed_on_the_failed_exit(self):
        for label, kwargs, reason in (("empty access", dict(judgment=b"", access=b""), "collection_empty"), ("missing access", dict(judgment=b"", access=False), "collection_absent")):
            with self.subTest(label):
                for name in ("docker-attempt.json", "docker-complete.json", "docker-generations.json"):
                    (self.job.dir / name).unlink(missing_ok=True)
                (self.root / "evidence" / GENERATION / "access.jsonl").unlink(missing_ok=True)
                error, _, done = self.retained(**kwargs)
                self.assertRegex(str(error), "^" + reason + "$")
                self.assertIsNone(done)
        generation = self.root / "out" / GENERATION
        spool = Spool(self.root / "collect-spool", quota_bytes=64 << 20)
        slot_fd = d.slot(str(self.root / "out"))
        self.addCleanup(os.close, slot_fd)
        info = generation.stat()
        batch = d.EvidenceBatch(spool, "fleet:real")
        collect = lambda: batch.collect(slot_fd, GENERATION, (info.st_dev, info.st_ino), writers_ended=True, kind="judgment")
        leaf = generation / "judgment.json"
        for leaf_name in ("judgment.json",):
            (generation / leaf_name).unlink(missing_ok=True)
        leaf.symlink_to("missing")
        self.refused(collect, "collection_refused")
        leaf.unlink()
        leaf.touch()
        os.link(leaf, generation / "extra-link")
        self.refused(collect, "collection_refused")
        (generation / "extra-link").unlink()
        self.refused(collect, "collection_empty")                                   # a safe empty leaf is never an answer
        with mock.patch.object(d.os, "stat", return_value=os.stat_result((0,) * 10)):
            self.refused(collect, "collection_replaced")
        self.refused(lambda: batch.collect(slot_fd, GENERATION, (info.st_dev, info.st_ino + 1), writers_ended=True, kind="judgment"), "collection_identity")

    def test_valid_transport_failure_operands_stay_a_transport_disposition_on_a_failed_exit(self):
        row = {**ROW, "upstream": "203.0.113.7:443", "status": "504", "upstream_status": "504"}
        refs, batch, done = self.retained(judgment=b"", access=jl(row))
        self.assertIsInstance(refs, list)
        self.assertEqual(done["disposition"]["disposition"], "transport_failed")

    def test_real_route_refuses_plan_mismatch_and_withholds_completion_after_partial_start(self):
        cli, egress, relay, record = self.real_world()
        cli.plan["route"] = "fixture"
        error, *_ = self.real_run(cli, egress, relay, record)
        self.assertRegex(str(error), "plan_route")
        (self.job.dir / "docker-attempt.json").unlink(missing_ok=True)
        cli, egress, relay, record = self.real_world()
        error, batch, watch, contained = self.real_run(cli, egress, relay, record, egress_case="pre-receipt",
                                                      end_error=[{"State": {"ExitCode": 0}}, LiveProfileRefused("end_unconfirmed")])
        self.assertIn(mock.call.endpoint("connect", egress, relay, None), watch.mock_calls)
        self.assertIsInstance(error, d.ContainFailed)
        self.assertEqual(str(error.__context__), "end_unconfirmed")
        contained.assert_called_once()
        self.assertEqual(self.job.read("containment.json")["outcomes"][0]["rm"], "ok")
        self.assertNotIn("egress", self.job.read("containment.json"))
        receipt = self.removal_record()
        self.assertIn("stdout", receipt)
        self.assertEqual(receipt["stdout"], "")   # the job network is removed even while the failed egress proof holds the end
        self.assertIsNotNone(self.job.read(d.SEAL))
        self.assertIsNone(self.job.read("docker-complete.json"))
        batch.collect.assert_not_called()

    def test_a_rejection_is_retained_even_when_the_optional_usage_record_cannot_be_built(self):
        cli, egress, relay, record = self.real_world()
        with mock.patch.object(d.rejection, "usage_record", side_effect=LiveProfileRefused("usage_model_mismatch")):
            refs, *_ = self.real_run(cli, egress, relay, record)
        done = self.job.read("docker-complete.json")
        self.assertEqual((done["usage"], len(done["refs"]), len(refs)), ("refused", 3, 3))     # the classified disposition and every raw reference (no answer file on a failed exit) are still there
