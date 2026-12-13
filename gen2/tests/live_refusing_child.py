"""The live-order executor child for the collection-refusal composition test: the PRODUCTION child (`gen2.app.child.main`) with the PRODUCTION live agent
(`live.agent_for`), whose `DockerCLI.run` talks to a daemon-free transport that writes real cidfiles and returns inspect shapes and then refuses at collection
(nothing was written to the out directory). With the station's `rejected` marker the run is instead the 0.169-shaped rejected failed turn: the runner exits 1, the
CLI's pre-created judgment leaf is EMPTY, and the relay left one independent 401 row; the production collection, classifier, `ScratchBatch`, `agent_for` and
`child.main` then derive the end, the evidence and the exit status. The refusal leaves through `live.agent_for` -> `child.main` as the child's own exit status; the generated end
fact comes from the production `contain_job` that `run` calls. Run by path in the job's scratch directory; not collected as tests; no Docker, no provider."""
import hashlib
import json
import os
import sys
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from gen2.app import child, live   # noqa: E402
from gen2.core import canonical   # noqa: E402
from gen2.core.instants import utc_instant_ns   # noqa: E402
from gen2.supervisor import docker_cli, jobs   # noqa: E402
from gen2.tests.test_rejection import FAILED, ROW, jl   # noqa: E402

NET, EGRESS, IMAGE = "b" * 64, "c" * 64, "sha256:" + "1" * 64
FAKE_SHA = hashlib.sha256(b"fake").hexdigest()
PIN = "sha256:" + hashlib.sha256(b"configuration").hexdigest()


def transport(root):
    """What the pinned `docker` shows: `create` writes its --cidfile, `inspect` returns the created container's shape; every call is logged to the station root."""
    ids, names = {}, {"initializer": "1", "relay": "2", "runner": "3"}

    def run(target, argv, env, deadline, bounds):
        args = argv[3:]
        with open(root / "calls.jsonl", "a") as log:
            log.write(json.dumps(args) + "\n")
        if args[0] == "create":
            path = Path(args[args.index("--cidfile") + 1])
            ids[path.stem] = names[path.stem] * 64
            path.write_text(ids[path.stem])
            return 0, ids[path.stem].encode(), b""
        if args[0] == "inspect":
            role = {v: k for k, v in ids.items()}[args[1]]
            networks = ({target.read("network-job.json")["Name"]: {"NetworkID": "", "IPAMConfig": {"IPv4Address": "172.31.254.2"}},
                         "example-egress": {"NetworkID": EGRESS, "EndpointID": "", "IPAddress": "", "GlobalIPv6Address": ""}} if role == "relay" else {})
            return 0, json.dumps([{"Id": args[1], "Image": IMAGE, "Config": {"Image": IMAGE}, "HostConfig": {},
                                  "State": {"ExitCode": 0}, "NetworkSettings": {"Networks": networks}}]).encode(), b""
        if args[:2] == ("network", "create"):
            return 0, NET.encode() + b"\n", b""
        if args == ("network", "inspect", NET):
            view = {"Id": NET, "Name": "gen2-2e1-live-job-" + target.read("docker-plan.json")["generation"],
                    "Internal": True, "EnableIPv6": False, "Driver": "bridge", "IPAM": {"Config": [{"Subnet": "172.31.254.0/29"}]},
                    "Containers": {"2" * 64: {}} if "relay" in ids else {}}
            return 0, json.dumps([view]).encode(), b""
        if args == ("network", "inspect", EGRESS):
            view = {"Id": EGRESS, "Name": "example-egress", "Internal": False, "Containers": {}, "Driver": "bridge", "Scope": "local",
                     "EnableIPv4": True, "EnableIPv6": False, "IPAM": {"Config": [{"Subnet": "192.0.2.0/29", "Gateway": "192.0.2.1"}]},
                     "Options": {"com.docker.network.bridge.gateway_mode_ipv4": "nat"}}
            return 0, json.dumps([view]).encode(), b""
        return 0, b"", b""   # kill, rm, stop
    return run


def manifest_for(**changes):
    return {"version": 1, "tree": "t", "platform": "linux/amd64", "route": "real", "socket": docker_cli.SOCKET, "cli_sha256": FAKE_SHA, "daemon_version": "29.0.0",
            "credential_ref": "dummy-seed", "credential_version": "v1", "supervision": "supervised", "qualification_state": "qualified", "qualification_ref": PIN,
            "images": {r: {"pin": IMAGE, "kind": "engine-image-id"} for r in docker_cli.ROLES - {"fixture"}},
            "configurations": {r: {"pin": PIN} for r in docker_cli.ROLES - {"fixture"}}, **changes}


ACCEPTED = b"Diagnostic response from the offline double."


def main(argv):
    directory = Path(argv[0]) if argv else Path.cwd()
    root = directory.parent.parent.parent
    job = jobs.Job(directory.parent.parent, directory.parent.name)
    manifest_path = root / "manifest.json"
    if not manifest_path.exists():
        manifest_path.write_bytes(canonical.canonical_bytes(manifest_for()))
    retained = root / "retained"
    retained.mkdir(exist_ok=True)
    (retained / PIN.removeprefix("sha256:")).write_bytes(b"configuration")
    inputs = directory / "inputs"
    inputs.mkdir(exist_ok=True)
    raw = canonical.canonical_bytes({"purpose": "scope", "limits": {"max_output_bytes": 1 << 20}})
    (inputs / "prompt.md").write_bytes(b"prompt")
    (inputs / "input.json").write_bytes(raw)
    env = {"GEN2_PURPOSE": "research_pass/scope", "GEN2_INPUT_DIGEST": canonical.bytes_digest(raw), "GEN2_MANIFEST": str(root / "manifest.json"), "GEN2_RETAINED_DIR": str(retained)}
    for name in ("out", "evidence"):
        (root / name).mkdir(exist_ok=True)
    real = docker_cli.DockerCLI

    def build(*args, **kwargs):   # the fixture orders' deadlines are fixed dates: the backend's clock reads 300 s before this order's
        cli = real(*args, **kwargs, clock=lambda: utc_instant_ns(job.read("order.json")["deadline_at"]) / 1e9 - 300)
        for name in ("out", "evidence"):
            (root / name / cli.plan["generation"]).mkdir(parents=True, exist_ok=True)
        if rejected or accepted:   # the runner output and the relay's own access row
            (root / "out" / cli.plan["generation"] / "judgment.json").write_bytes(b"" if rejected else ACCEPTED)
            status = "401" if rejected else "200"
            (root / "evidence" / cli.plan["generation"] / "access.jsonl").write_bytes(
                jl({**ROW, "upstream": "203.0.113.7:443", "status": status, "upstream_status": status}))
        cli.plan.update(slots={n: str(root / n) for n in ("out", "evidence")}, binds={**cli.plan["binds"], "out": str(root / "out" / cli.plan["generation"])})
        return cli
    table = {"research_pass/scope": lambda stage, bytes_of: (lambda work, judgment: {})}
    create = jobs.Job.create
    rejected = (root / "rejected").exists()
    accepted = (root / "accepted").exists()
    def started(self, cid, role="runner"):   # the one place a container start is observable: counted, not parsed from argv
        job.write(role + "-start.json", {"State": {"StartedAt": "2026-09-27T10:00:10Z"}})
        with (root / "starts").open("a") as log:
            log.write(role + "\n")
    withhold = (root / "no-publish").exists()   # the counterfactual: the fallback end fact is never published
    with mock.patch.object(jobs.Job, "create", lambda self, name, value: True if withhold and name == "docker-complete.json" else create(self, name, value)), \
            mock.patch.object(docker_cli, "CLI_SHA", FAKE_SHA), \
            mock.patch.object(docker_cli.Path, "read_bytes", lambda path, real=Path.read_bytes: b"fake" if str(path) == docker_cli.CLI else real(path)), \
            mock.patch.object(docker_cli, "free_space"), mock.patch.object(docker_cli, "DockerCLI", build), \
            mock.patch.object(real, "runtime"), mock.patch.object(real, "endpoint"), mock.patch.object(real, "drain"), \
            mock.patch.object(real, "start", started), \
            mock.patch.object(real, "logs", lambda self, *a, **k: (FAILED if rejected else b"events", b"diagnostics")), \
            mock.patch.object(live, "agent_for", lambda directory, env, real_agent_for=live.agent_for: real_agent_for(directory, env, execute=transport(root))), \
            mock.patch.object(real, "end", lambda self, cid, role="runner": self.inspect(cid) if role == "relay" else {"State": {"ExitCode": int(rejected and role == "runner")}}):
        return child.main([str(directory)], env=env, table=table)   # the production entrance builds the live agent itself, under main's handlers; collection refuses because the out directory holds no judgment


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
