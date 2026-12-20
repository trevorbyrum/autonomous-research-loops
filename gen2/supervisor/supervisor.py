"""Trace: BOUNDARIES.md Station supervisor; INVARIANTS L-1..L-9, C-8..C-10, RG-2, RG-3.
See README.md for the lifecycle, budgets, locking, recovery and structural limits.
"""
from __future__ import annotations

import contextlib
import hashlib
import re
import sys
import time
from contextvars import ContextVar
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Mapping

from gen2.core import canonical, instants
from gen2.core.control import ControlUnavailable
from gen2.core.evidence_media import EVIDENCE, EVIDENCE_MEDIA
from gen2.supervisor import jobs
from gen2.supervisor import docker_cli
from gen2.supervisor.authority import authenticated_end, matching_completion
from gen2.supervisor.isolation import LiveProfileRefused, refuse_live_profile
from gen2.supervisor.spool import Spool, SpoolConflict, SpoolFull, read_scratch

OUTPUT = "outcome.json"          # the executor's one result file; its name is the supervisor's (C-9)
SELF_REPORT = "status.json"      # an agent's own claim about itself: recorded, never used (L-5)
DECLARED_DIGEST = "declared-digest"
LAUNCHER = (sys.executable, str(Path(__file__).with_name("jobshim.py")))
TERMINAL = ("committed", "failed", "cancelled")
# Refusals of a lifecycle write that no retry can change: another fact is already recorded under the write-once key,
# or the router does not know this capability for this invocation. They stop at once rather than spend the budget.
# "kind/purpose" keys (the order's GEN2_PURPOSE itself) whose result may not reach the router before the station's
# recorder has written its evidence (2e2 design, T12-B). A key here without an installed recorder refuses at prepare.
RECORDED = frozenset({"discovery/search", "verification/verify", "checkpoint/dossier"})
FINAL_REFUSALS = frozenset({"transition_conflict", "reconciliation_conflict", "cancel_conflict",
                            "unknown_invocation", "capability_invalid", "capability_invocation_mismatch"})
DIGEST = re.compile(r"\Asha256:[0-9a-f]{64}\Z")
MAX_EVIDENCE = 64          # files a job may set aside in its scratch (core.evidence_media names the form), and the bytes they may total
MAX_EVIDENCE_BYTES = 32 << 20


# What a defect in a job's persisted state raises where a step consumes it (a wrong type, a missing key or element, a value outside its
# range, a value that will not serialize: CanonicalizationError is a ValueError). A per-job step contains exactly these and nothing else.
CONSUMED = (TypeError, KeyError, IndexError, ValueError)


def _refusal(reason: str, detail: str, **facts) -> dict:
    return {"status": "refused", "reason": reason, "detail": detail[:500], **facts}


def _request_shape(request: Mapping, keys: frozenset[str]) -> bool:
    return isinstance(request, Mapping) and set(request) in (keys,) and all(
        isinstance(request[k], str) and len(request[k]) in range(1, 501) for k in keys)


@dataclass(frozen=True)
class Policy:
    """Execution policy (G-10): the shipped defaults, which a config bundle's
    supervisor section overrides value by value (supervisor_policy). Every
    retry path draws on one of these (L-6)."""
    router_attempts: int = 5       # sends while the router is unreachable, per outage (until a write it answers)
    router_window_s: float = 600.0 # how long an outage may last before the job stalls, whatever attempts remain
    recovery_attempts: int = 3     # recover() resumptions of a job stalled on an incident
    write_attempts: int = 3        # advances a failing durable write (a record, a result, the spool) is retried on
    incident_window_s: float = 3600.0  # an incident's deadline: how long its owner has to act on it
    launch_attempts: int = 3       # launch-admission refusals (a paused topic) before the admitted work is cancelled
    spawn_attempts: int = 2        # launcher starts that fail before the job fails as spawn_failed
    commit_attempts: int = 3       # sends of a result whose expected state revision went stale
    refusal_attempts: int = 3      # sends of a lifecycle write the router refused (an end, a reconciliation, entering outcome_unknown, a cancellation)
    unknown_attempts: int = 5      # looks at an outcome_unknown episode that cannot be reconciled yet
    unknown_window_s: float = 600.0  # how long such an episode may stay unresolved, from its first unresolved look
    lock_wait_s: float = 30.0      # how long an advance waits for another caller holding its job's lock before answering "busy"
    identity_grace_s: float = 5.0  # how long a launcher this process started may take to record its identity
    start_grace_s: float = 5.0     # how long a start found after a restart may take to show itself before it is abandoned
    term_grace_s: float = 2.0      # SIGTERM -> SIGKILL
    kill_grace_s: float = 2.0      # SIGKILL -> the group confirmed empty, or not
    poll_s: float = 0.02
    probe_timeout_s: float = 30.0  # unused since the probe's retirement; kept so bundles that name it still load


def supervisor_policy(bundle: Mapping) -> Policy:
    """A config-bundle/1 document's supervisor policy: the values it names over
    the shipped defaults (G-10). The router validated the bundle when it was
    activated (gen2/schema/config-bundle.schema.json)."""
    return replace(Policy(), **bundle["policy"].get("supervisor", {}))


@dataclass(frozen=True)
class WorkOrder:
    """One invocation for this supervisor to run. The invocation id is the
    stable job identity: the claim, every lifecycle fact and every reconnect
    use it (L-8)."""
    invocation_id: str
    kind: str
    topic_id: str
    config_bundle_hash: str
    deadline_at: str
    command: tuple[str, ...]
    lease_expires_at: str | None = None
    parent_invocation_id: str | None = None      # a delegate: its parent, another job of this supervisor
    requested_by_invocation_id: str | None = None
    env: Mapping[str, str] = field(default_factory=dict)
    # The claim's scheduling context (task 1d): the lane's ended work this order re-runs as its re-queued retry (L-6), and the
    # reservation it draws on ({reservation_id, facet_id?}; G-5). Stored with the order and sent with every claim, so a restart
    # or a lost reply re-sends the same request. The router refuses either for a delegate (it holds no lane of its own).
    retry_of: str | None = None
    reservation: Mapping[str, str] | None = None


class Waiting(Exception):
    """This advance cannot proceed now; the job keeps everything it holds."""


class Busy(Waiting):
    """The job's lock, or its parent's (taken first), stayed another's for the
    whole wait (lock_wait_s): nothing read, sent or written, no budget spent.
    (A delegate's lock inside its parent's step is held by no one else then:
    every holder takes the parent's first.) The next advance tries again."""

    def __init__(self, handle: str) -> None:
        super().__init__("busy")
        self.handle = handle


class RecorderMissing(Exception):
    """A purpose whose evidence a recorder must write has none installed on this station."""


class ReplacementAmbiguous(ValueError):
    """The station cannot establish that this is the only replacement order."""


class Held(Waiting):
    """The chokepoint made no router call (Supervisor._call): the job the
    request is for is stalled on an open incident ("stalled"), or settled
    (`settled`: its end). Nothing was written."""

    def __init__(self, handle: str, settled: str | None) -> None:
        super().__init__("stalled" if settled is None else settled)
        self.handle, self.settled = handle, settled


class ControlFailure(Exception):
    """Out of band (RG-3: failed incident persistence is a control failure):
    a durable write failed and the job's own record of it — its journal,
    where its incident lives — could not be written either. Raised to the
    caller of advance()/recover(); nothing changed beyond what was already
    durable. `outcomes`: recover()'s outcome for every job it tried."""

    def __init__(self, message: str, outcomes: dict | None = None) -> None:
        super().__init__(message)
        self.outcomes = outcomes or {}


class StaleJournal(ControlFailure):
    """A journal write rested on a copy older than the durable journal: some
    writer changed it after that copy was read. Refused, nothing written
    (the backstop behind the job's lock, Supervisor._save)."""


class Supervisor:
    def __init__(self, control, spool: Spool, jobs_root: str | Path, *, station_id: str, host_id: str, container_id: str | None = None,
                 policy: Policy = Policy(), policies: Callable[[str], Policy] | None = None, clock: Callable[[], str],
                 launcher: tuple[str, ...] = LAUNCHER, fault: Callable[[str], None] | None = None,
                 recorders: Mapping[str, Callable] | None = None, dispatch=None) -> None:
        self.control = control
        self.dispatch = dispatch   # a gen2.supervisor.authority.QualifiedAuthority, or None: every live order then refuses, as before
        self._valid_until: ContextVar[str | None] = ContextVar("valid_until", default=None)
        self.recorders = dict(recorders or {})  # "kind/purpose" -> idempotent (control, order, grant, scratch) -> None
        self.spool = spool
        self.jobs_root = Path(jobs_root)
        self.jobs_root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.station_id, self.host_id, self.container_id = station_id, host_id, container_id
        self.policy = policy  # the station's own (lock wait, polling), and every job's without `policies`
        self._policies = policies  # a config bundle's hash -> its Policy (the composition root's); None: every job has `policy`
        self._pinned: dict[str, Policy] = {}
        self._clock = clock
        self.launcher = tuple(launcher)
        self._fault = fault or (lambda point: None)
        self._children: dict[str, object] = {}  # launchers this process started: reaped here, and trusted to be this session's own start

    # -- public ----------------------------------------------------------------
    def job(self, invocation_id: str) -> jobs.Job:
        return jobs.Job(self.jobs_root, "job-" + invocation_id)

    def current_live_order(self, order: Mapping) -> bool:
        """The protected plan still belongs to the same qualified deployment."""
        return bool(order.get("live") and self.dispatch is not None and self.dispatch.qualified
                    and self.dispatch.plan(order) == order.get("plan"))

    def retryable_end(self, order: Mapping, admission: Mapping) -> bool:
        """One current, confirmed failure with no unknown episode or rejection."""
        job = self.job(order["invocation_id"])
        journal = self._journal(job)
        if journal.get("settled") != "failed" or any(journal.get(k) for k in
                ("unlaunched", "incident", "exhausted", "unresolved", "recovering", "recoveries")):
            return False
        dispatch, grant = journal.get("dispatch", {}), journal.get("grant", {})
        if not (dispatch.get("recorded") is True and dispatch.get("current_end") is True
                and grant.get("admission") == admission and self.current_live_order(order)):
            return False
        complete = authenticated_end(job, order["plan"], journal.get("collected"))
        if (not complete or complete["disposition"].get("disposition") not in ("transport_failed", "unknown")
                or job.read("identity.json") is None):
            return False
        status = self.control.invocation_status({"capability_id": grant["capability_id"], "invocation_id": order["invocation_id"]})
        return status.get("state") == "failed" and status.get("unknown_episode") == 0 and not status.get("topic_paused")

    @staticmethod
    def pending_requeue(topic, base, attempt=2):
        return not (topic.get("paused_at") or topic.get("holds")) and any(
            (lane["last_invocation_id"], lane["state"], lane["requeue_hold"], lane["requeue"]) ==
            (base, "failed", None, {"attempt": attempt, "requested_by": "operator", "claimed_by": None}) for lane in topic.get("lanes", ()))

    def _live_permission(self, valid_until):
        return instants.is_utc_instant(valid_until) and not instants.walk_permission(instants.utc_instant_ns(valid_until), instants.utc_instant_ns(self._now()))

    def _replacement_claimable(self, status, base, *, replay=None):
        topic = status["topics"][0] if status.get("status") == "ok" else {}
        return self.pending_requeue(topic, base) or (replay is not None and any(
            lane["last_invocation_id"] == replay for lane in topic.get("lanes", ())))  # the Router checks exact claim replay

    def replacement_order(self, base, successor):
        found = None
        for entry in jobs.entries(self.jobs_root):
            order = entry.order or {}
            if entry.name == "job-" + successor and entry.kind == jobs.VALID and order.get("retry_of") == base:
                found = order
            elif (entry.kind == jobs.CORRUPT and (not order or order["invocation_id"] == base)
                    or order.get("retry_of") == base or entry.name == "job-" + successor and entry.kind != jobs.PRE_PREPARE):
                raise ReplacementAmbiguous("ambiguous replacement order")
        return found

    def prepare(self, order: WorkOrder, *, live: bool = False, valid_until: str | None = None) -> str | None:
        """Make the order durable under its job handle (the claim is sent from
        the stored order, so a restart re-sends the same claim, L-8). An order
        pins a recorded config bundle: one the resolver does not know raises
        before anything is written. Live preparation is refusal-only (2e1 F1)
        unless an authority is wired."""
        if live:
            if self.dispatch is None:
                refuse_live_profile()   # no authority wired: the refusal-only gate, as before
            plan = self.dispatch.plan(asdict(order))     # raises LiveProfileRefused unless a verified qualification record stands
        key = self._recorder_key(asdict(order))
        if key is not None and key not in self.recorders:
            raise RecorderMissing(f"{key} needs a recorder and this station has none; nothing was written")
        if self._policies is not None:
            self._policies(order.config_bundle_hash)
        job = self.job(order.invocation_id)
        base = order.retry_of if live else None
        # Competing preparations for one base share its lock, including the last permission check before publication.
        with self._exclusive({"invocation_id": base}) if base else contextlib.nullcontext():
            if base and self.replacement_order(base, order.invocation_id) is None:
                if not self._replacement_claimable(self.control.status({"topic_id": order.topic_id}), base):
                    return "step_failed"
                if not self._live_permission(valid_until):
                    return "live_not_authorized"
            job.prepare({**asdict(order), "command": list(order.command), "env": dict(order.env),
                         "reservation": None if order.reservation is None else dict(order.reservation),
                         **({"live": True, "plan": plan} if live else {})})   # one atomic write: live intent and its plan are inseparable from the order
            if live and job.read("docker-plan.json") is None:
                job.write("docker-plan.json", plan)   # the backend's copy; the start gate re-materializes it from the order if a crash lost it

    def submit(self, order: WorkOrder, *, live: bool = False, valid_until: str | None = None) -> str:
        try:
            return self.prepare(order, live=live, valid_until=valid_until) or self.advance(order.invocation_id, valid_until=valid_until if live else None)
        except Busy as busy:
            return str(busy)

    def recover(self) -> dict[str, str]:
        """Resume each job under its lock without refilling spent budgets (L-6; Astra 1c A5)."""
        outcomes, failures = {}, []
        for entry in jobs.entries(self.jobs_root):
            if entry.kind == jobs.CORRUPT:  # ambiguous station state: never skipped as absent, and the failure is raised below
                outcomes[entry.name] = "corrupt_job_state"
                failures.append(f"{entry.name}: {entry.reason}")
            if entry.kind != jobs.VALID:
                continue
            order = entry.order
            job = self.job(order["invocation_id"])
            try:
                with self._exclusive(order):
                    journal = self._journal(job)  # read under the lock, as advance() reads it
                    incident = (journal.get("incident") or {}).get("kind")
                    if (incident and incident != "backend_end_unconfirmed" and not journal.get("recovering") and not journal.get("settled")
                            and not (incident == "outcome_unknown_unresolved" and journal.get("dispatch")) and self._spend(job, journal, "recovery")):
                        journal["incident"] = None
                        self._save(job, journal)
                    outcomes[order["invocation_id"]] = self.advance(order["invocation_id"])
            except Busy as busy:
                outcomes[order["invocation_id"]] = str(busy)
            except (ControlFailure, OSError) as failure:
                outcomes[order["invocation_id"]] = "control_failure"
                failures.append(f"{job.handle}: {failure}")
            except CONSUMED as failure:  # see _contain: the job stays as its last save left it, and the other jobs go on
                outcomes[order["invocation_id"]] = "corrupt_job_state"
                failures.append(f"{job.handle}: {self._contain(job, failure, 'recover')}")
        if failures:
            raise ControlFailure("; ".join(failures), outcomes)
        return outcomes

    RECOVERY_REQUEST = frozenset({"invocation_id", "incident_since", "requested_by", "reason"})

    def recover_incident(self, request: Mapping) -> dict:
        """Record operator recovery unfinished before drawing its allowance, then carry it to completion (Astra 1e-repair re-review 1)."""
        if not _request_shape(request, self.RECOVERY_REQUEST) or not jobs.INVOCATION_ID.fullmatch(request["invocation_id"]):
            return _refusal("request_invalid", "a recovery names invocation_id, incident_since, requested_by and reason, each a string")
        inv, since = request["invocation_id"], request["incident_since"]
        job = self.job(inv)
        order = job.read("order.json")
        if order is None:
            return _refusal("unknown_invocation", f"no job of this station runs {inv}")
        try:
            with self._exclusive(order):
                journal = self._journal(job)
                unfinished = journal.get("recovering")
                if unfinished is not None:  # finished first, whichever incident this request names
                    answer = self._recovering(job, order, journal)
                    if unfinished["incident"]["since"] == since:
                        return answer
                    journal = self._journal(job)
                incident = journal.get("incident")
                if incident is None or incident["since"] != since:
                    finished = next((r for r in reversed(journal.get("recoveries", [])) if r["incident"]["since"] == since
                                     and r["outcome"] != "termination_unconfirmed"), None)
                    if finished is not None:
                        return {"status": "replayed", "invocation_id": inv, **finished}
                    return _refusal("incident_not_open", f"{inv}'s open incident is {'none' if incident is None else 'raised at ' + incident['since']}")
                if journal.get("settled"):
                    return _refusal("settled", f"{inv} ended {journal['settled']}")
                # recorded unfinished in the write that draws its allowance: a crash leaves both or neither
                journal["recovering"] = {"incident": incident, "requested_by": request["requested_by"], "reason": request["reason"], "at": self._now(),
                                         "termination": None}
                if not self._spend(job, journal, "recovery"):
                    return _refusal("recovery_exhausted", f"{inv}'s recovery budget ({self._policy(job).recovery_attempts}) is spent; the incident stays open")
                return self._recovering(job, order, journal)
        except Busy:
            return _refusal("busy", f"{inv}'s job is held by another caller; nothing was done")

    def _recovering(self, job: jobs.Job, order: dict, journal: dict) -> dict:
        """Finish the recorded operator recovery under the job lock without drawing another allowance (Astra 1e-repair re-review 1)."""
        with self._permission(None):
            entry, inv = journal["recovering"], order["invocation_id"]
            self._fault("recovery_recorded")
            collected, identity = journal.get("collected"), job.read("identity.json")
            plan = docker_cli._read(job, "docker-plan.json")
            if (collected and collected["observation"]["descendants"]["handling"] == "unconfirmed" and identity
                    and (not collected.get("rehandled") or (plan and not collected["rehandled"].get("evidence_ref")))):
                ended = (self._end_job(job, identity, journal) if collected.get("terminated") or (journal.get("dispatch") and plan is None)
                         else self._end_group(job, identity))
                entry["termination"] = {"at": self._now(), "descendants": self._handled(ended)}
                if not ended["confirmed"]:
                    self._recovered(job, journal, "termination_unconfirmed")
                    return _refusal("termination_unconfirmed", f"{inv}'s termination is still unconfirmed; the incident stays open",
                                    termination=entry["termination"])
                collected["rehandled"] = {**entry["termination"], "requested_by": entry["requested_by"],
                                          "origin": (plan or {}).get("origin"), "evidence_ref": collected["record"]["content_hash"]}
            if (journal.get("incident") or {}).get("since") == entry["incident"]["since"]:
                journal["incident"] = None
            self._save(job, journal)  # the fresh handling and the incident's closure, together
            self._fault("recovery_closed")
            outcome = self._advance(job, order, journal)
            self._fault("recovery_advanced")
            journal = self._journal(job)  # the durable journal, under the lock: the advance may have saved a copy of its own (_write_failed)
            return {"status": "resumed", "invocation_id": inv, **self._recovered(job, journal, outcome)}

    def _recovered(self, job: jobs.Job, journal: dict, outcome: str) -> dict:
        """The unfinished recovery recorded finished, with its outcome."""
        finished = {**journal.pop("recovering"), "outcome": outcome}
        journal["recoveries"] = [*journal.get("recoveries", []), finished]
        self._save(job, journal)
        return finished

    def _contain(self, job: jobs.Job, failure: Exception, step: str) -> str:
        """Save a consumed-state failure of a per-job step as that job's BLOCKING fact (jobs.CONTAINED: the reader classes the job corrupt,
        recovery and settlement wait on it, across restarts; the operator clears it by deleting the file, never a step), and return its
        fixed reason class. It adds no rollback: effects the step already had (a router call accepted before a later local failure) stay,
        and recovery relies on the existing replay (saved pending requests, stable operation identities). If the fact cannot be saved the
        failure is not contained durably: the class returned is 'containment_unsaved' and the caller's ControlFailure still stands."""
        try:
            return job.contain(failure, step)
        except OSError:
            return "containment_unsaved"

    def census(self) -> dict:
        """The classified facts of the jobs root (jobs.census), contained failures included: read-only, for status."""
        return jobs.census(self.jobs_root)

    def incidents(self) -> list[dict]:
        """List owned, deadlined incidents with unfinished recoveries and their invocation topics (RG-3; Astra 1e finding 5)."""
        found = []
        for entry in jobs.entries(self.jobs_root):  # valid jobs only: the corrupt ones are status's blocking census (jobs.census)
            order, journal = entry.order, entry.journal
            if entry.kind != jobs.VALID:
                continue
            named, unfinished = {"invocation_id": order["invocation_id"], "topic_id": order["topic_id"]}, journal.get("recovering")
            if unfinished is not None:
                found.append({**named, "blocking": True, **unfinished["incident"],
                              "recovery": {"status": "unfinished", **{k: v for k, v in unfinished.items() if k != "incident"}}})
            if journal.get("incident") and (unfinished is None or journal["incident"]["since"] != unfinished["incident"]["since"]):
                found.append({**named, "blocking": True, **journal["incident"]})
            if journal.get("exhausted"):
                found.append({**named, "blocking": False, **journal["exhausted"]})
        return found


    def advance(self, invocation_id: str, *, valid_until: str | None = None) -> str:
        """Advance under the parent-before-delegate lock, finishing any unfinished recovery first (L-6, L-8; Astra 1e-repair re-review 1).
        `valid_until` bounds this call's permission to authorize and start a live child."""
        job = self.job(invocation_id)
        order = job.read("order.json")
        if order is None:
            raise KeyError(f"no job for {invocation_id}")
        try:
            with self._exclusive(order):
                journal = self._journal(job)  # read under the lock: every write of this advance rests on it (_save)
                if journal.get("recovering"):
                    return self._recovering(job, order, journal).get("outcome", "stalled")
                with self._permission(valid_until if instants.is_utc_instant(valid_until) else None):
                    return self._advance(job, order, journal)
        except Busy as busy:
            return str(busy)

    @contextlib.contextmanager
    def _permission(self, valid_until: str | None):
        token = self._valid_until.set(valid_until)
        try:
            yield
        finally:
            self._valid_until.reset(token)

    def _advance(self, job: jobs.Job, order: dict, journal: dict) -> str:
        if journal.get("settled"):
            return journal["settled"]
        try:
            self._observe(job, order, journal)  # local: a stalled job's deadline is still enforced (C-10)
            return self._drive(job, order, journal)  # a stalled job's first router call is refused at the chokepoint: "stalled"
        except Waiting as waiting:
            return str(waiting)
        except (SpoolFull, OSError) as failure:  # a durable write failed: an infrastructure failure, never a completion (C-10)
            return self._write_failed(job, failure)

    # -- the job's lock -------------------------------------------------------
    def _lineage(self, order: dict) -> list[jobs.Job]:
        """Lock the single parent before its delegate; L-8 forbids deeper chains."""
        job = self.job(order["invocation_id"])
        parent = order.get("parent_invocation_id")
        if parent is not None:
            ancestor = self.job(parent)
            if ancestor.read("order.json") is not None:
                return [ancestor, job]
        return [job]

    @contextlib.contextmanager
    def _exclusive(self, order: dict):
        """Hold parent then delegate under one bounded wait, spending no budget (L-8; Astra 1c re-review 3, BLOCK 1)."""
        deadline = time.monotonic() + self.policy.lock_wait_s
        with contextlib.ExitStack() as held:
            for job in self._lineage(order):
                try:
                    held.enter_context(job.hold(deadline, self.policy.poll_s))
                except jobs.Taken:
                    raise Busy(job.handle) from None
                except OSError as failure:
                    raise ControlFailure(f"{job.handle}: its lock cannot be taken ({type(failure).__name__}: {failure})") from failure
            yield

    # -- journal and budgets ---------------------------------------------------
    def _policy(self, job: jobs.Job) -> Policy:
        """The job's policy: that of the config bundle its order is pinned to,
        the one it was admitted under, whatever bundle is active now — resolved
        once, and again the same way after a restart (G-10, RG-9)."""
        if self._policies is None:
            return self.policy
        if job.handle not in self._pinned:
            self._pinned[job.handle] = self._policies(job.read("order.json")["config_bundle_hash"])
        return self._pinned[job.handle]

    def _journal(self, job: jobs.Job) -> dict:
        journal = job.read("journal.json") or {}
        journal.setdefault("budgets", {})
        return journal

    def _save(self, job: jobs.Job, journal: dict) -> None:
        """Write the job's journal one revision on from the copy it rests on.
        Under the job's lock that copy is the durable journal; a copy that is
        not — read before another writer changed it — is refused
        (StaleJournal) and nothing is written, so no write puts older state
        over newer. The check and the write are two steps: a backstop behind
        the lock, not a lock."""
        revision, durable = journal.get("revision", 0), (job.read("journal.json") or {}).get("revision", 0)
        if durable != revision:
            raise StaleJournal(f"{job.handle}: this write rests on journal revision {revision}; the journal is at {durable}")
        job.write("journal.json", {**journal, "revision": revision + 1})
        journal["revision"] = revision + 1

    def _spend(self, job: jobs.Job, journal: dict, path: str) -> bool:
        """Draw one attempt from this job's budget for `path`; False once it is
        spent. Recorded before the attempt, so a crash does not refund it."""
        used = journal["budgets"].get(path, 0)
        if used >= getattr(self._policy(job), f"{path}_attempts"):
            return False
        journal["budgets"][path] = used + 1
        self._save(job, journal)
        return True

    def _settle(self, job: jobs.Job, journal: dict, state: str) -> str:
        journal["settled"] = state
        self._save(job, journal)
        self._children.pop(job.handle, None)
        self._pinned.pop(job.handle, None)
        return state

    def _incident(self, job: jobs.Job, journal: dict, kind: str, key: str = "incident", **facts) -> None:
        """Keep an open incident unchanged under the job lock (L-6, RG-3; O-1)."""
        if journal.get(key):
            return
        journal[key] = {"kind": kind, "since": self._now(), "owner": f"supervisor:{self.station_id}",
                        "deadline_at": self._after(self._policy(job).incident_window_s), **facts}
        self._save(job, journal)

    def _exhausted(self, job: jobs.Job, journal: dict, budget: str, last_refusal: dict | None, result_ref: dict | None) -> None:
        """A retry budget ran out (RG-3; Astra 1c review A11): which budget,
        the last refusal and the result it concerns, owned and deadlined —
        recorded before the job's end, once (the first stays: _incident)."""
        self._incident(job, journal, "retry_exhausted", key="exhausted", budget=budget, last_refusal=last_refusal, result_ref=result_ref)

    def _write_failed(self, job: jobs.Job, failure: Exception) -> str:
        """Retry durable writes on budget, keeping any open incident; an unwritable journal raises ControlFailure (C-10, RG-3; Astra 1c A4)."""
        error = f"{type(failure).__name__}: {failure}"[:500]
        try:
            journal = self._journal(job)  # what is durable: the failed operation's unsaved changes are dropped
            if self._spend(job, journal, "write"):
                journal["write_failure"] = {"at": self._now(), "error": error}
                self._save(job, journal)
                return "write_failed"
            self._incident(job, journal, "durable_write_failed", phase="delivery" if journal.get("collected") or journal.get("pending") else "collection",
                           error=error)
            return "stalled"
        except OSError as unwritable:
            raise ControlFailure(f"{job.handle}: a durable write failed ({error}) and its incident cannot be written "
                                 f"({type(unwritable).__name__}: {unwritable})") from failure

    @staticmethod
    def _wrote(journal: dict) -> None:
        """The failing write made progress: its budget is spent no longer (saved by the caller)."""
        journal["budgets"].pop("write", None)
        journal.pop("write_failure", None)

    def _refused(self, job: jobs.Job, journal: dict, write: str, response: dict):
        """Only acceptance refunds a refused write; a final refusal or spent budget stalls the job (L-6, RG-3)."""
        refusal = {"reason": response.get("reason"), "detail": response.get("detail")}
        final = refusal["reason"] in FINAL_REFUSALS
        journal["refusal"] = {"write": write, **refusal}
        if final or not self._spend(job, journal, "refusal"):
            self._incident(job, journal, "lifecycle_write_refused", budget="refusal", write=write, last_refusal=refusal, final=final)
            raise Waiting("stalled")
        raise Waiting(f"{write}_refused:{refusal['reason']}")

    def _write(self, job: jobs.Job, journal: dict, response: dict, write: str, accepted=("recorded", "replayed")) -> dict:
        """Judge a lifecycle write after any pending-request cleanup or cancellation race (L-6)."""
        if response["status"] not in accepted:
            self._refused(job, journal, write, response)
        self._accepted(job, journal, write)
        return response

    def _accepted(self, job: jobs.Job, journal: dict, write: str) -> None:
        """The router accepted a lifecycle write: if it is the one last
        refused, the refusal budget it spent is spent no longer."""
        if (journal.get("refusal") or {}).get("write") == write:
            del journal["refusal"]
            journal["budgets"].pop("refusal", None)
            self._save(job, journal)

    def _unresolved(self, job: jobs.Job, journal: dict, status: dict, finding: str):
        """The current outcome_unknown episode cannot be reconciled yet: it is
        looked at again on a later advance within the unknown budget —
        attempts, and time from its first unresolved look — kept per episode.
        Past either, the job stalls with an owned, deadlined incident naming
        the episode and what was last found, which only recover() resumes,
        refilling nothing; nothing is reconciled, so the episode's hold stays
        with the router (L-4, L-6, RG-3)."""
        episode = status["unknown_episode"]
        tried = journal.get("unresolved")
        if tried is None or tried["episode"] != episode:
            tried = journal["unresolved"] = {"episode": episode, "since": self._now()}
            journal["budgets"].pop("unknown", None)
            self._save(job, journal)
        tried["finding"] = finding
        if not self._spend(job, journal, "unknown") or self._past(self._after(self._policy(job).unknown_window_s, tried["since"])):
            self._incident(job, journal, "outcome_unknown_unresolved", budget="unknown", unknown_episode=episode,
                           unresolved_since=tried["since"], last_finding=finding)
            raise Waiting("stalled")
        raise Waiting("unknown_unresolved")

    READS = frozenset({"invocation_status", "status"})

    def _call(self, job: jobs.Job, journal: dict, method: str, request: dict) -> dict:
        """Refuse calls for stalled or settled jobs; only an answered write refunds the outage budget (L-6, RG-3; Astra 1c A5)."""
        if journal.get("incident") or journal.get("settled"):
            raise Held(job.handle, journal.get("settled"))
        ending = method == "commit_outcome" or (method == "record_transition" and request["to_state"] in (*TERMINAL, "result_ready")) or (method == "reconcile" and request["resolution"] != "found_running")
        if ending and not journal.get("unlaunched") and (plan := docker_cli._read(job, "docker-plan.json")) is not None and not matching_completion(job, plan):
            self._backend_wait(job, journal)
        try:
            response = getattr(self.control, method)(request)
        except ControlUnavailable:
            outage = journal.setdefault("outage", {"since": self._now()})
            if not self._spend(job, journal, "router") or self._past(self._after(self._policy(job).router_window_s, outage["since"])):
                self._incident(job, journal, "router_unreachable", method=method, outage_since=outage["since"])
                raise Waiting("stalled") from None
            raise Waiting("router_unavailable") from None
        if method not in self.READS and (journal["budgets"].get("router") or journal.get("outage")):  # the router answered a write: progress
            journal["budgets"]["router"] = 0
            journal.pop("outage", None)
            self._save(job, journal)
        return response

    def _backend_wait(self, job: jobs.Job, journal: dict, *, terminal: bool = False) -> None:
        if not terminal and self._spend(job, journal, "unknown"):
            raise Waiting("backend_end_unconfirmed")
        self._incident(job, journal, "backend_end_unconfirmed")
        raise Waiting("stalled")

    # -- time ------------------------------------------------------------------
    def _now(self) -> str:
        return self._clock()

    def _past(self, instant: str) -> bool:
        return instants.utc_instant_ns(self._now()) >= instants.utc_instant_ns(instant)

    def _after(self, seconds: float, start: str | None = None) -> str:
        ns = instants.utc_instant_ns(start or self._now()) + int(seconds * 10**9)
        return datetime.fromtimestamp(ns // 10**9, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S") + f".{ns % 10**9 // 1000:06d}Z"

    def _reap(self) -> None:
        for popen in list(self._children.values()):  # a copy: another thread's advance of another job may start one meanwhile
            popen.poll()

    # -- local observation (needs no router) -----------------------------------
    def _observe(self, job: jobs.Job, order: dict, journal: dict) -> None:
        if journal.get("collected"):
            return
        # a write whose budget ran out while the job is stalled (on it, or on another incident): recover() retries it, nothing else does
        stalled_on_a_write = bool(journal.get("incident")) and journal["budgets"].get("write", 0) >= self._policy(job).write_attempts
        seen = journal.get("observing", {})
        if "observation" in seen:  # an end already observed, its record not yet staged: never observed again
            return None if stalled_on_a_write else self._retain(job, order, journal)
        if stalled_on_a_write and seen:
            return  # the observation that failed to write waits for recover()
        self._reap()
        view = job.lookup()
        reason = (seen.get("termination") or {}).get("reason")
        if reason in ("cancellation", "timeout", "reconciliation"):
            self._terminate(job, order, journal, view, reason)
        elif view["verdict"] == "exited":
            self._collect(job, order, journal, view)
        elif self._past(order["deadline_at"]) and (view["verdict"] == "running" or (view["verdict"] == "vanished" and (
                view["members"] or journal.get("dispatch") or docker_cli._read(job, "docker-plan.json") is not None))):
            # Local deadline (C-10), even when only the backend might still be running.
            self._terminate(job, order, journal, view, "timeout")

    def _process(self, identity: dict | None) -> dict | None:
        if identity is None:
            return None
        return {"host_id": self.host_id, "container_id": self.container_id, "boot_id": identity["boot_id"], "start_fingerprint": jobs.fingerprint(identity)}

    @staticmethod
    def _agent_text(job: jobs.Job, name: str) -> str | None:
        """A small file the agent may have written, read as data (bounded, no
        symlink, never staged): recorded, never trusted (L-5)."""
        found = read_scratch(job.scratch, name, 4096)
        return found["data"][:500].decode("utf-8", "replace").strip() or None if found["status"] == "present" else None

    def _end_group(self, job: jobs.Job, identity: dict) -> dict:
        policy = self._policy(job)
        return job.terminate(identity, term_grace=policy.term_grace_s, kill_grace=policy.kill_grace_s, reap=self._reap)

    def _descendants(self, job: jobs.Job, identity: dict) -> tuple[dict, dict | None]:
        """After the primary ended: wait for the launcher to leave (it has
        recorded the exit), then end whatever else is left of the group and
        confirm it gone (L-7). The launcher is not counted as a descendant."""
        deadline = time.monotonic() + self._policy(job).kill_grace_s
        while identity["pid"] in jobs.members(identity) and time.monotonic() < deadline:
            self._reap()
            time.sleep(0.005)
        left = [pid for pid in jobs.members(identity) if pid != identity["pid"]]
        if not left and identity["pid"] not in jobs.members(identity):
            return {"handling": "none_found", "count": 0}, None
        ended = self._end_group(job, identity)
        if not left and ended["confirmed"]:  # only a lingering launcher was ended: no descendant
            return {"handling": "none_found", "count": 0}, None
        return self._handled({**ended, "found": len(left)}), {"reason": "descendants_after_exit"}

    @staticmethod
    def _handled(ended: dict) -> dict:
        """The descendants field of an execution record, from a termination."""
        if not ended["confirmed"]:
            return {"handling": "unconfirmed", "count": ended["found"]}
        return {"handling": "terminated", "count": ended["found"]} if ended["found"] else {"handling": "none_found", "count": 0}

    def _collect(self, job: jobs.Job, order: dict, journal: dict, view: dict) -> None:
        """Keep descendant handling and the observation before staging so a retry never observes twice (C-10; Astra 1c A4)."""
        seen = journal.get("observing") or {}
        if "descendants" not in seen:
            descendants, termination = self._descendants(job, view["identity"])
            seen = journal["observing"] = {"descendants": descendants, "termination": termination}
            self._save(job, journal)
        exit_record, findings = view["exit"], []
        if exit_record["signal"] is not None:
            findings.append("killed")
        elif exit_record["code"] != 0:
            findings.append("exit_nonzero")
        found = self._stage_output(order, job, journal)  # a full spool fails the write (advance): the output stays in scratch
        declared = self._agent_text(job, DECLARED_DIGEST)
        output = {"status": found["status"], "content_hash": None, "size_bytes": None,
                  "declared_digest": declared if declared and DIGEST.match(declared) else None, "detail": found["detail"]}
        result = None
        if found["status"] in ("absent", "empty"):
            findings.append("empty_output")
        elif found["status"] == "refused":
            findings.append("output_refused")
        else:   # the station's hash decides; a declaration that disagrees is recorded beside the authoritative reference, never a finding (operator ruling 2026-11-19)
            station = found.get("original", found["ref"]["content_hash"])
            if declared is not None and declared != station:
                output["detail"] = f"the executor declared {declared[:80]}; the station hashed the bytes to {station}"
            output.update(content_hash=found["ref"]["content_hash"], size_bytes=found["ref"]["size_bytes"])
            result = found["ref"] if not findings else None
        observation = {"process": self._process(view["identity"]), "exit": exit_record, "termination": seen["termination"], "descendants": seen["descendants"],
                       "output": output, "self_report": self._agent_text(job, SELF_REPORT), "findings": findings}
        journal["observing"] = {**seen, "observation": observation, "result": result, "method": "exit_observed"}
        self._save(job, journal)
        self._retain(job, order, journal)

    def _stage_output(self, order: dict, job: jobs.Job, journal: dict) -> dict:
        """Stage the job's outcome.json. A verification job's receipts name the verifier's own capability, which is minted at the claim,
        after the order was fixed, and must never reach the job: the supervisor, which holds the grant, fills that one field on
        `verification_receipts` before staging and hashing. A receipt that already names another capability refuses the output; every
        other kind, and an outcome with nothing to fill, is staged byte for byte as the job wrote it. `original` is the job's own digest,
        which is what a declared digest is checked against."""
        if order["kind"] != "verification":
            return self.spool.collect(order["topic_id"], job.scratch, OUTPUT, "application/json")
        raw = read_scratch(job.scratch, OUTPUT, self.spool.max_artifact_bytes)
        if raw["status"] != "present":
            return {"status": raw["status"], "ref": None, "detail": raw["detail"]}
        data, capability = raw["data"], (journal.get("grant") or {}).get("capability_id")
        try:
            document = canonical.parse_json_strict(data)
        except ValueError:
            document = None
        collection = document.get("verification_receipts") if isinstance(document, dict) else None
        receipts = [r for r in collection if isinstance(r, dict)] if isinstance(collection, list) else []   # any other shape goes to the router as written
        if any(r.get("verifier_capability_id") not in (None, capability) for r in receipts) or (receipts and capability is None):
            return {"status": "refused", "ref": None, "detail": "a verification receipt names a capability that is not the verifier's own"}
        if any("verifier_capability_id" not in r or r["verifier_capability_id"] is None for r in receipts):
            for r in receipts:
                r["verifier_capability_id"] = capability
            data = canonical.canonical_bytes(document)
        return {"status": "present", "ref": self.spool.stage(order["topic_id"], data, "application/json"), "detail": None,
                "original": canonical.bytes_digest(raw["data"])}

    def _evidence(self, order: dict, job: jobs.Job) -> list[dict]:
        """Stage the files a job set aside, at every observed end, as `evidence-<sha256><ext>` (core.evidence_media): at most MAX_EVIDENCE and
        MAX_EVIDENCE_BYTES, each listed only if its bytes hash to the digest in its name. The job names no path and the extension fixes the
        media type; these are the only refs its outcome may add. A mismatched file is staged (collect stages before the comparison) but
        never listed, and so is one whose bytes the topic's spool already holds under another media type (a conflict, not an error)."""
        try:
            names = sorted(entry.name for entry in Path(job.scratch).iterdir() if EVIDENCE.match(entry.name))[:MAX_EVIDENCE]
        except OSError:
            return []
        refs, total = [], 0
        for name in names:
            digest, extension = EVIDENCE.match(name).groups()
            try:
                # Runner streams may be empty. Reserve that digest for their shared media type.
                found = self.spool.collect(order["topic_id"], job.scratch, name, EVIDENCE_MEDIA[extension], allow_empty=extension == ".bin")
            except SpoolConflict:
                continue
            if found["ref"] is not None and found["ref"]["content_hash"] == "sha256:" + digest:
                total += found["ref"]["size_bytes"]
                if total > MAX_EVIDENCE_BYTES:
                    break
                refs.append(found["ref"])
        return refs

    def _named(self, order: dict, collected: dict) -> list[dict]:
        """The job's staged evidence its outcome names (a dict equal to a staged ref, anywhere in the document); nothing else is added."""
        staged = {ref["content_hash"]: ref for ref in collected.get("evidence", [])}
        data = self.spool.read(collected["result"]["content_hash"], topic_id=order["topic_id"]) if staged else None
        if data is None:
            return []
        try:
            document = canonical.parse_json_strict(data)
        except ValueError:
            return []
        found, pending = {}, [document]
        while pending:
            node = pending.pop()
            if isinstance(node, dict) and isinstance(node.get("content_hash"), str) and node["content_hash"] in staged and node == staged[node["content_hash"]]:
                found[node["content_hash"]] = node
            pending.extend(node.values() if isinstance(node, dict) else node if isinstance(node, list) else ())
        return [found[h] for h in sorted(found)]

    def _end_job(self, job: jobs.Job, identity: dict, journal: dict) -> dict:
        ended = self._end_group(job, identity)
        if docker_cli._read(job, "docker-plan.json") is not None:
            try:
                docker_cli.contain_job(job)
            except LiveProfileRefused:
                ended["confirmed"] = False
        elif journal.get("dispatch"):
            ended["confirmed"] = False
        return ended

    def _terminate(self, job: jobs.Job, order: dict, journal: dict, view: dict, reason: str) -> None:
        # Keep the obligation before signalling, then retain the outcome before staging its record.
        termination = {"reason": reason}
        if (journal.get("observing") or {}).get("termination") != termination:
            journal["observing"] = {"termination": termination, "descendants": {"handling": "unconfirmed", "count": 0}}
            self._save(job, journal)
        ended = self._end_job(job, view["identity"], journal)
        finding = {"timeout": "timeout", "reconciliation": "no_exit_record"}.get(reason)
        observation = {**self._unrun(finding, None), "process": self._process(view["identity"]), "exit": job.read("exit.json"),
                       "termination": termination, "descendants": self._handled(ended)}
        journal["observing"] = {"observation": observation, "result": None, "method": "execution_group_termination", "terminated": reason}
        self._save(job, journal)
        self._retain(job, order, journal)

    def _retain(self, job: jobs.Job, order: dict, journal: dict) -> None:
        """Stage the kept observation's execution record, then keep the end as
        collected: retained until it is delivered (C-10)."""
        seen = journal["observing"]
        record = self._record(order, seen["method"], seen["observation"])
        journal["collected"] = {"observation": seen["observation"], "result": seen["result"], "record": record, "evidence": self._evidence(order, job),
                                **({"terminated": seen["terminated"]} if seen.get("terminated") else {})}
        del journal["observing"]
        self._wrote(journal)
        self._save(job, journal)
        self._fault("terminated" if seen.get("terminated") else "collected")

    def _record(self, order: dict, method: str, observation: dict) -> dict:
        """Stage an execution record (execution-record/1) for this job."""
        doc = {"record_version": "execution-record/1", "invocation_id": order["invocation_id"], "topic_id": order["topic_id"],
               "job_handle": "job-" + order["invocation_id"], "method": method, "observed_at": self._now(), **observation}
        return self.spool.stage(order["topic_id"], canonical.canonical_bytes(doc), "application/json")

    # -- driving the router ------------------------------------------------------
    def _grant(self, job: jobs.Job, order: dict, journal: dict) -> dict:
        if journal.get("grant"):
            return journal["grant"]
        request = {"invocation_id": order["invocation_id"], "kind": order["kind"], "topic_id": order["topic_id"],
                   "config_bundle_hash": order["config_bundle_hash"], "deadline_at": order["deadline_at"]}
        if order["kind"] == "delegate":
            parent = self.job(order["parent_invocation_id"])
            try:  # the parent's grant: kept, or its claim — which its own chokepoint refuses while it is stalled or settled
                request["parent_capability_id"] = self._grant(parent, parent.read("order.json"), self._journal(parent))["capability_id"]
            except Held as held:
                if held.settled is None:  # stalled: it waits for recover(), and the delegate sends nothing meanwhile
                    raise Waiting("parent_stalled") from None
                journal["refused"] = {"reason": "parent_not_admitted",
                                      "detail": f"its parent {order['parent_invocation_id']} ended {held.settled} without a capability"}
                self._settle(job, journal, "not_admitted")
                raise Waiting("not_admitted") from None
        else:
            request.update(station_id=self.station_id, lease_expires_at=order["lease_expires_at"] or order["deadline_at"])
        if order["requested_by_invocation_id"]:
            request["requested_by_invocation_id"] = order["requested_by_invocation_id"]
        for context in ("retry_of", "reservation"):  # the stored order's scheduling context, whatever the kind: the router judges it
            if order.get(context) is not None:
                request[context] = order[context]
        if order.get("live") and (base := order.get("retry_of")):
            if not self._live_permission(self._valid_until.get()):
                raise Waiting("live_not_authorized")
            status = self._call(job, journal, "status", {"topic_id": order["topic_id"]})
            if not self._replacement_claimable(status, base, replay=order["invocation_id"]):
                raise Waiting("step_failed")
            if not self._live_permission(self._valid_until.get()):
                raise Waiting("live_not_authorized")
        grant = self._call(job, journal, "claim", request)
        self._fault("claimed")
        if grant["status"] not in ("granted", "replayed"):
            journal["refused"] = {"reason": grant.get("reason"), "detail": grant.get("detail")}
            self._settle(job, journal, "not_admitted")
            raise Waiting("not_admitted")
        journal["grant"] = grant
        self._save(job, journal)
        return grant

    def _status(self, job: jobs.Job, journal: dict, grant: dict) -> dict:
        return self._call(job, journal, "invocation_status", {"capability_id": grant["capability_id"], "invocation_id": grant["invocation_id"]})

    def _transition(self, job: jobs.Job, journal: dict, grant: dict, to_state: str, **facts) -> dict:
        return self._call(job, journal, "record_transition", {"capability_id": grant["capability_id"], "invocation_id": grant["invocation_id"],
                                                              "to_state": to_state, **facts})

    def _drive(self, job: jobs.Job, order: dict, journal: dict) -> str:
        grant = self._grant(job, order, journal)
        status = self._status(job, journal, grant)
        state = status["state"]
        if state in (*TERMINAL, "result_ready"):
            self._record_dispatch(job, journal, grant, journal.get("collected"), terminal=state in TERMINAL)
        if state in TERMINAL:
            return self._settle(job, journal, state)
        step = {"admitted": self._admitted, "launching": self._launching, "running": self._running,
                "result_ready": self._result_ready, "outcome_unknown": self._unknown}[state]
        return step(job, order, journal, grant, status)

    def _settle_delegates(self, order: dict) -> None:
        """End every delegate before releasing parent capacity, preserving stalled delegates and their local deadlines (L-7, L-8, C-10; Astra 1c A3)."""
        if order["kind"] == "delegate":
            return
        pending, unsaved = [], []
        for entry in jobs.entries(self.jobs_root):
            if entry.kind == jobs.CORRUPT:  # it may be this parent's delegate: capacity is not released over it
                pending.append(entry.name)
            dorder = entry.order
            if entry.kind != jobs.VALID or dorder.get("parent_invocation_id") != order["invocation_id"]:
                continue
            delegate = self.job(dorder["invocation_id"])
            try:
                with self._exclusive(dorder):  # its journal, under its own lock: this parent's is held already (parent before delegate)
                    djournal = self._journal(delegate)
                    if djournal.get("settled"):
                        continue
                    try:  # its capability: the grant kept, or replayed (a claim lost in a crash), or a fresh claim, cancelled below at once
                        grant = self._grant(delegate, dorder, djournal)
                        status = self._status(delegate, djournal, grant)
                        if status["state"] not in (*TERMINAL, "result_ready") and status["cancel_requested"] is None:
                            response = self._call(delegate, djournal, "request_cancel", {"invocation_id": grant["invocation_id"], "requested_by": "supervisor",
                                                                                         "reason": f"its parent {order['invocation_id']} has ended",
                                                                                         "capability_id": grant["capability_id"]})
                            self._write(delegate, djournal, response, "cancel", accepted=("cancelled", "recorded", "replayed"))
                    except Waiting:  # a stalled delegate's calls are refused at the chokepoint (Held): nothing is sent
                        pass
                    if self.advance(dorder["invocation_id"]) not in (*TERMINAL, "not_admitted"):
                        pending.append(dorder["invocation_id"])
            except CONSUMED as failure:  # a delegate whose state fails its step is not ended: the parent keeps its capacity and waits
                if self._contain(delegate, failure, 'settle') == "containment_unsaved":
                    unsaved.append(delegate.handle)
                pending.append(dorder["invocation_id"])
        if unsaved:  # no marker holds the failure: it is raised, not left as ordinary waiting (the parent keeps its capacity either way)
            raise ControlFailure(f"{order['invocation_id']}: containment_unsaved for {', '.join(unsaved)}")
        if pending:
            raise Waiting("delegates_pending")

    def _cancel_self(self, job: jobs.Job, journal: dict, grant: dict, reason: str) -> str:
        """Admitted work this supervisor may not launch is cancelled, by the
        supervisor, under its capability (nothing was spawned, L-2)."""
        response = self._call(job, journal, "request_cancel", {"invocation_id": grant["invocation_id"], "requested_by": "supervisor",
                                                                "reason": reason[:500], "capability_id": grant["capability_id"]})
        self._write(job, journal, response, "cancel", accepted=("cancelled", "recorded", "replayed"))
        return self._drive(job, job.read("order.json"), journal)

    def _refused_launch(self, job, journal, grant, reason: str) -> str:
        """The launch-admission check refused: a paused topic is waited for
        within the launch budget, then (or for a lapsed lease) the work is
        cancelled by the supervisor — nothing was started (L-2, L-7)."""
        if reason == "topic_paused":
            if self._spend(job, journal, "launch"):
                raise Waiting("waiting_launch")
            self._exhausted(job, journal, "launch", {"reason": reason}, None)
        return self._cancel_self(job, journal, grant, f"launch refused: {reason}")

    def _admitted(self, job, order, journal, grant, status) -> str:
        response = self._transition(job, journal, grant, "launching", job_handle=job.handle)
        if response["status"] == "refused":
            return self._refused_launch(job, journal, grant, response["reason"])
        self._fault("launch_recorded")
        return self._launching(job, order, journal, grant, self._status(job, journal, grant))

    def _unlaunchable(self, order, status) -> bool:
        refused = status["launch_admission"]
        return bool(status["cancel_requested"] or self._past(order["deadline_at"]) or (refused and refused["reason"] == "deadline_passed"))

    def _launching(self, job, order, journal, grant, status) -> str:
        view = job.lookup()
        if view["verdict"] == "not_started":  # launch intent is recorded and no start has happened: start it now
            live = bool(order.get("live")) or job.read("docker-plan.json") is not None   # the order itself says it is live; the plan file alone also does
            if live and self.dispatch is None:
                refuse_live_profile()   # no authority wired: closed, before anything else is read
            if self._unlaunchable(order, status):  # the router's current launch-admission check, read before every actual start (L-7)
                return self._end_unlaunched(job, order, journal, grant, status)
            gate, guard = None, None
            if live:   # the authority's gate, after a cancellation (which it may itself request) is honoured
                gate = self._live_gate(job, order, journal, grant)
                if gate not in (None, "live_not_authorized"):
                    return gate
                status = self._status(job, journal, grant)   # the gate may just have made the intent durable: the Router's own start check now covers it
                if self._unlaunchable(order, status):
                    return self._end_unlaunched(job, order, journal, grant, status)
            refused = status["launch_admission"]
            if refused is not None:  # recorded launch intent is not renewed authority: a recovery or a retried start is checked again
                return self._refused_launch(job, journal, grant, refused["reason"])
            if live:
                expiry = instants.utc_instant_ns(self._valid_until.get())
                guard = lambda: self._start_refusal(order, expiry)
                reason = guard()
                if reason == "deadline_passed":
                    return self._end_unlaunched(job, order, journal, grant, status)
                if gate or reason:
                    return "live_not_authorized"
            spawn_used = journal["budgets"].get("spawn")
            if not self._spend(job, journal, "spawn"):
                self._exhausted(job, journal, "spawn", journal.get("spawn_refused"), None)
                return self._end(job, order, journal, grant, "failed", self._unrun("spawn_failed", "the launcher could not be started within the spawn budget"),
                                 "job_handle_lookup")
            try:
                self._children[job.handle] = job.spawn(list(self.launcher), before_start=lambda: self._fault("spawning"), guard=guard)
            except jobs.StartVeto as veto:
                if spawn_used is None:
                    journal["budgets"].pop("spawn")
                else:
                    journal["budgets"]["spawn"] = spawn_used
                self._save(job, journal)
                if str(veto) == "deadline_passed":
                    return self._end_unlaunched(job, order, journal, grant, status)
                return "live_not_authorized"
            except jobs.StartRefused as failure:  # the next advance retries the durably refused start, on budget
                refused = failure.__cause__
                journal["spawn_refused"] = {"reason": "spawn_refused", "detail": f"{type(refused).__name__}: {refused}"[:500]}
                self._save(job, journal)
                raise Waiting("launching") from None
            self._fault("spawned")
            view = self._await_identity(job, self._policy(job).identity_grace_s)
        if view["identity"] is not None and job.handle in self._children:  # this process started it and saw its identity
            response = self._transition(job, journal, grant, "running", **{k: v for k, v in self._process(view["identity"]).items()})
            if response["status"] in ("recorded", "replayed"):
                self._fault("running_recorded")
                return "running"
        # a start this process did not see through (a crash between spawn and identity record, or a launcher that
        # never recorded one): the outcome is unknown until the job is looked up or its group terminated (L-3, L-4)
        return self._enter_unknown(job, order, journal, grant, status, "spawn_uncertain")

    def _start_refusal(self, order, expiry: int) -> str | None:
        now = instants.utc_instant_ns(self._now())
        if now >= instants.utc_instant_ns(order["deadline_at"]):
            return "deadline_passed"
        return instants.walk_permission(expiry, now)

    def _live_gate(self, job, order, journal, grant) -> str | None:
        """A live child starts only with an authority wired, this call's permission, and the Router's authorization of THIS dispatch (the
        slot, the route-wide rejection block, the trial stop, the ceiling and the attempts). Expiry leaves the job pending. Other Router
        refusals cancel the job. A replayed authorization grants no second send. Returns None to go on."""
        if self.dispatch is None:
            refuse_live_profile()
        valid_until = self._valid_until.get()
        if valid_until is None:
            raise Waiting("live_not_authorized")
        if job.read("docker-plan.json") is None:   # a crash lost the backend's copy; the order carries the plan. An order with no plan is incomplete preparation
            if not isinstance(order.get("plan"), dict):
                journal["unlaunched"] = True
                return self._cancel_self(job, journal, grant, "dispatch refused: incomplete_live_preparation")
            job.write("docker-plan.json", order["plan"])
        if "admission_ref" not in journal.get("dispatch", {}):
            if not self.dispatch.admits(grant["invocation_id"]):
                journal["unlaunched"] = True      # nothing was started and nothing will be: its cancellation has no backend end to confirm
                return self._cancel_self(job, journal, grant, "dispatch refused: profile_qualification_unavailable")
            request = {"capability_id": grant["capability_id"], "invocation_id": grant["invocation_id"], "run_id": self.dispatch.run_id, "attempt": 1,
                       "valid_until": valid_until}
            reply = self._call(job, journal, "authorize_dispatch", request)
            if reply.get("reason") == "live_not_authorized":
                return "live_not_authorized"
            if reply.get("status") not in ("authorized", "replayed"):
                journal["unlaunched"] = True
                return self._cancel_self(job, journal, grant, f"dispatch refused: {reply.get('reason')}")
            journal["dispatch"] = {"admission_ref": reply["admission_ref"], "run_id": request["run_id"], "attempt": 1, "epoch": self.dispatch.epoch}
            self._save(job, journal)
            self._fault("dispatch_authorized")   # the Router holds the intent; the start has not happened
        return None

    def _record_dispatch(self, job, journal, grant, collected, *, terminal: bool = False) -> None:
        """After the backend's end is collected and before any terminal transition, record the result under the same authorization. The cost
        is whatever the authority supplies (unknown today: the Router then charges the configured worst case and stops the trial)."""
        dispatch = journal.get("dispatch")
        if not dispatch or dispatch.get("recorded") or journal.get("unlaunched"):
            return
        if not collected or not authenticated_end(job, docker_cli._read(job, "docker-plan.json"), collected):
            self._backend_wait(job, journal, terminal=terminal)
        reply = self._call(job, journal, "record_dispatch_result", {
            "capability_id": grant["capability_id"], "invocation_id": grant["invocation_id"], "run_id": dispatch["run_id"], "attempt": dispatch["attempt"],
            "admission_ref": dispatch["admission_ref"], "evidence_ref": collected["record"]["content_hash"]})
        if reply.get("status") not in ("recorded", "replayed"):
            self._incident(job, journal, "dispatch_result_unrecorded", reason=reply.get("reason"))
            raise Waiting("stalled")
        dispatch.update(recorded=True, current_end=reply.get("trial_stopped") is False)
        self._save(job, journal)

    def _await_identity(self, job: jobs.Job, grace: float) -> dict:
        """Wait, within `grace`, for a launcher to record its identity. Before
        it takes the lock a launcher looks unstarted, so that is final only
        for a launcher this process started and has seen end; a start found
        after a restart is given the grace (jobs.Job.lookup)."""
        deadline = time.monotonic() + grace
        child = self._children.get(job.handle)
        while True:
            self._reap()
            view = job.lookup()
            ended = view["verdict"] == "unstarted" and child is not None and child.returncode is not None
            if view["verdict"] not in ("starting", "unstarted") or ended or time.monotonic() >= deadline:
                return view
            time.sleep(0.005)

    @staticmethod
    def _unrun(finding: str | None, detail: str | None) -> dict:
        return {"process": None, "exit": None, "termination": None, "descendants": {"handling": "none_found", "count": 0},
                "output": {"status": "not_collected", "content_hash": None, "size_bytes": None, "declared_digest": None, "detail": detail},
                "self_report": None, "findings": [finding] if finding else []}

    def _end_unlaunched(self, job, order, journal, grant, status) -> str:
        """Launch intent recorded, nothing ever started: cancelled if that was
        asked for, otherwise the deadline passed first."""
        journal["unlaunched"] = True   # reached only after job.lookup() proved no start: a live order's cancellation or deadline has no backend end to wait for
        if status["cancel_requested"]:
            return self._end(job, order, journal, grant, "cancelled", self._unrun(None, "cancelled before the launcher started"), "job_handle_lookup")
        return self._end(job, order, journal, grant, "failed", self._unrun("never_started", "the deadline passed before the launcher started"), "job_handle_lookup")

    def _pending(self, job: jobs.Job, order: dict, journal: dict, purpose: str, **facts) -> dict:
        """The request an end or a reconciliation sends, fixed once: its facts
        and observation are kept in the journal before its execution record is
        staged, and the staged record with them, so a retry — after a failed
        write or a lost reply — sends the identical request (a changed one
        would be a conflict, not a replay: C-5, L-4; Astra 1c review A4)."""
        pending = journal.get("pending")
        if pending is None or pending["purpose"] != purpose:
            pending = journal["pending"] = {"purpose": purpose, "record": None, **facts}
            self._save(job, journal)
        if pending["record"] is None:
            pending["record"] = self._record(order, pending["method"], pending["observation"])
            self._wrote(journal)
            self._save(job, journal)
        return pending

    def _sent(self, job: jobs.Job, journal: dict, response: dict, write: str) -> None:
        """The pending request answered: kept no longer. A refusal lets the
        next attempt decide afresh, within the refusal budget (_refused)."""
        journal.pop("pending", None)
        self._save(job, journal)
        self._write(job, journal, response, write)

    def _end(self, job, order, journal, grant, to_state: str, observation: dict, method: str) -> str:
        self._settle_delegates(order)
        pending = self._pending(job, order, journal, f"end:{to_state}", method=method, observation=observation)
        facts = {"end_evidence_ref": pending["record"]["content_hash"]}
        if to_state == "failed":
            facts["failure_class"] = pending["observation"]["findings"][0]
        self._sent(job, journal, self._transition(job, journal, grant, to_state, **facts), "end")
        return self._settle(job, journal, to_state)

    def _running(self, job, order, journal, grant, status) -> str:
        collected = journal.get("collected")
        if collected is None:
            view = job.lookup()
            if status["cancel_requested"] and view["verdict"] in ("running", "vanished"):
                self._terminate(job, order, journal, view, "cancellation")
                return self._running(job, order, journal, grant, status)
            if view["verdict"] == "vanished":
                return self._enter_unknown(job, order, journal, grant, status, "contact_lost")
            return "running"
        observation = collected["observation"]
        if observation["descendants"]["handling"] == "unconfirmed":  # capacity is not released on an unconfirmed group (L-7)
            return self._enter_unknown(job, order, journal, grant, status, "termination_unconfirmed")
        self._record_dispatch(job, journal, grant, collected)
        facts = {"end_evidence_ref": collected["record"]["content_hash"]}
        if status["cancel_requested"] or observation["findings"]:
            self._settle_delegates(order)
        if status["cancel_requested"]:
            response = self._transition(job, journal, grant, "cancelled", **facts)
        elif observation["findings"]:
            response = self._transition(job, journal, grant, "failed", failure_class=observation["findings"][0], **facts)
        else:
            ended = self._recording(job, order, journal, grant, collected)
            if ended is not None:
                return ended
            response = self._transition(job, journal, grant, "result_ready", result_payload_digest=collected["result"]["content_hash"])
            if response.get("reason") in ("cancel_requested",):  # the cancellation won the race: the result stays retained (C-10)
                return self._drive(job, order, journal)
            self._write(job, journal, response, "result_ready")
            self._fault("result_ready_recorded")
            return self._result_ready(job, order, journal, grant, self._status(job, journal, grant))
        self._write(job, journal, response, "end")
        return self._settle(job, journal, response["state"])

    def _recorder_key(self, order: Mapping) -> str | None:
        """The recorder an order's evidence needs (a required purpose, or any with one installed); None if it has none."""
        key = (order.get("env") or {}).get("GEN2_PURPOSE")   # the one purpose identity, "kind/purpose", as orders.build_order writes it
        if key is not None and not key.startswith(order["kind"] + "/"):
            raise RecorderMissing(f"the order is a {order['kind']} but names the purpose {key[:80]!r}; nothing was written")
        return key if key and (key in RECORDED or key in self.recorders) else None

    def _recording(self, job, order, journal, grant, collected) -> str | None:
        """Run the order's recorder before its result goes to the router: replayable, not exactly once (Astra T12 F2). Every durable
        effect has a stable identity of its own, so a repeat after a crash adds nothing. Each run draws a write attempt first, so a
        crash does not refund it; past them the result is not committed (_unrecorded). Returns the job's end, or None once recorded."""
        key = self._recorder_key(order)
        if key is None or journal.get("recorded"):
            return None
        if not self._spend(job, journal, "write"):
            self._exhausted(job, journal, "write", journal.get("record_failure"), collected["result"])
            return self._end(job, order, journal, grant, "failed", self._unrecorded(collected["observation"]), "exit_observed")
        try:
            self.recorders[key](self.control, order, grant, job.scratch)
        except Exception as failure:
            journal["record_failure"] = {"reason": "recorder_failed", "detail": f"{type(failure).__name__}: {failure}"[:500]}
            self._save(job, journal)
            raise Waiting("record_failed") from failure
        self._fault("recorded_effects")  # the effects are durable; the marker is not yet
        journal["recorded"] = True
        journal.pop("record_failure", None)
        self._wrote(journal)
        self._save(job, journal)
        return None

    @staticmethod
    def _unrecorded(observation: dict) -> dict:
        """The fail-closed end of a result whose recording is missing: the result stays retained and uncommitted, the operator
        requeues. One place, for both routes (the ordinary exhaustion and the reconciled result). The finding is the existing
        `result_rejected` class with the reason in the output detail: a class of its own is a schema change outside this lane."""
        return {**observation, "findings": ["result_rejected"], "output": {**observation["output"], "detail": "result_not_recorded"}}

    def _result_ready(self, job, order, journal, grant, status) -> str:
        collected = journal["collected"]
        envelope = journal.get("envelope")
        if envelope is None:
            envelope = self._envelope(order, grant, collected, status["state_revision"])
            journal["envelope"] = envelope
            self._save(job, journal)
        self._settle_delegates(order)
        response = self._call(job, journal, "commit_outcome", envelope)
        self._fault("commit_replied")
        if response["status"] in ("committed", "replayed"):
            return self._settle(job, journal, "committed")
        if response["reason"] in ("state_revision_stale", "topic_paused"):
            if self._spend(job, journal, "commit"):
                if response["current_state_revision"] is not None:
                    journal["envelope"] = self._envelope(order, grant, collected, response["current_state_revision"])
                    self._save(job, journal)
                raise Waiting("result_ready")
            self._exhausted(job, journal, "commit", {"reason": response["reason"], "detail": response.get("detail")}, collected["result"])
        observation = {**collected["observation"], "findings": ["result_rejected"]}  # the result stays in the spool, uncommitted (C-10)
        return self._end(job, order, journal, grant, "failed", observation, "exit_observed")

    def _envelope(self, order: dict, grant: dict, collected: dict, state_revision: int) -> dict:
        result, record = collected["result"], collected["record"]
        return {"envelope_version": "commit-outcome/1", "operation_id": "op_f" + hashlib.sha256(order["invocation_id"].encode()).hexdigest()[:40],
                "operation_kind": "final_outcome", "invocation_id": grant["invocation_id"], "capability_id": grant["capability_id"],
                "topic_id": grant["topic_id"], "admission": grant["admission"], "config_bundle_hash": grant["config_bundle_hash"],
                "lease": {"lease_id": grant["lease"]["lease_id"], "generation": grant["lease"]["generation"]}, "expected_state_revision": state_revision,
                "payload_digest": result["content_hash"], "payload_size_bytes": result["size_bytes"],
                "result_refs": [record, *self._named(order, collected)], "submitted_at": self._now()}

    # -- outcome_unknown -----------------------------------------------------------
    def _enter_unknown(self, job, order, journal, grant, status, cause: str) -> str:
        response = self._transition(job, journal, grant, "outcome_unknown", unknown_episode=status["unknown_episode"] + 1, unknown_cause=cause)
        self._write(job, journal, response, "unknown")
        self._fault("unknown_recorded")
        return self._unknown(job, order, journal, grant, self._status(job, journal, grant))

    def _unknown(self, job, order, journal, grant, status) -> str:
        """Reconcile the current episode from what the job's handle finds (and
        what this supervisor already collected from it); what cannot be
        established stays unknown under the episode's hold (L-4)."""
        cancel = status["cancel_requested"] is not None
        view = job.lookup()
        if view["verdict"] == "exited" and not journal.get("collected"):
            self._collect(job, order, journal, view)
        collected = journal.get("collected")
        if collected is not None:
            observation = collected["observation"]
            if collected.get("rehandled") and observation["descendants"]["handling"] == "unconfirmed":
                observation = {**observation, "descendants": collected["rehandled"]["descendants"]}
            if observation["descendants"]["handling"] == "unconfirmed":
                self._unresolved(job, journal, status, "the collected end's descendants are not confirmed ended")
            if cancel and observation["termination"] is None:
                # a cancellation of work that already ended: the owned group is confirmed empty by the same idempotent
                # operation that ends a live one — an empty group is signalled nothing (descendants none_found) — and the
                # observed exit is kept as it was: nothing says the cancellation caused it (Q5 ruling; Astra 1c review A2)
                ended = self._end_group(job, view["identity"])
                if not ended["confirmed"]:
                    self._unresolved(job, journal, status, "the group of work that already exited is not confirmed empty")
                observation = {**observation, "termination": {"reason": "cancellation"}, "descendants": self._handled(ended)}
            if cancel or collected.get("terminated"):  # the group was ended by the supervisor: its end is a cancellation if one was asked for
                return self._reconcile(job, order, journal, grant, status, "terminated_group", "execution_group_termination", observation)
            if observation["findings"]:
                return self._reconcile(job, order, journal, grant, status, "confirmed_failed", "job_handle_lookup", observation)
            if self._recorder_key(order) is not None and not journal.get("recorded"):
                # recording needs a running invocation, which this path never had: the result is not committed (T12-B; Astra F2)
                return self._reconcile(job, order, journal, grant, status, "confirmed_failed", "job_handle_lookup", self._unrecorded(observation))
            return self._reconcile(job, order, journal, grant, status, "found_result", "job_handle_lookup", observation, digest=collected["result"]["content_hash"])
        if view["verdict"] in ("starting", "unstarted"):
            view = self._await_identity(job, self._policy(job).start_grace_s)
        if view["verdict"] in ("not_started", "unstarted"):
            if view["verdict"] == "unstarted" and not job.abandon():  # a launcher got the lock first: its identity is next
                self._unresolved(job, journal, status, "a launcher took the lock before the start could be abandoned")
            journal["unlaunched"] = True
            if cancel:  # the group is confirmed empty: no launcher ever ran, and the abandoned mark keeps a late one from starting
                return self._reconcile(job, order, journal, grant, status, "terminated_group", "execution_group_termination",
                                       {**self._unrun(None, "cancelled; the launcher never started and the job is abandoned: nothing was signalled"),
                                        "termination": {"reason": "cancellation"}})
            return self._reconcile(job, order, journal, grant, status, "confirmed_failed", "job_handle_lookup", self._unrun("never_started", "the launcher never started"))
        if view["verdict"] in ("starting", "exited"):  # still no identity after the grace; or an exit a moment ago (collected on the next advance)
            self._unresolved(job, journal, status, f"the launcher is {view['verdict']} after the start grace")
        if view["verdict"] == "running" and not cancel and not self._past(order["deadline_at"]):
            observation = {**self._unrun(None, "running"), "process": self._process(view["identity"])}
            return self._reconcile(job, order, journal, grant, status, "found_running", "job_handle_lookup", observation, identity=observation["process"])
        if (view["verdict"] == "vanished" and not view["members"] and not cancel
                and not journal.get("dispatch") and docker_cli._read(job, "docker-plan.json") is None):
            observation = {**self._unrun("no_exit_record", "the launcher is gone without an exit record"), "process": self._process(view["identity"])}
            return self._reconcile(job, order, journal, grant, status, "confirmed_failed", "job_handle_lookup", observation)
        reason = "cancellation" if cancel else ("timeout" if self._past(order["deadline_at"]) else "reconciliation")
        self._terminate(job, order, journal, view, reason)
        return self._unknown(job, order, journal, grant, status)

    def _reconcile(self, job, order, journal, grant, status, resolution: str, method: str, observation: dict, *, identity: dict | None = None,
                   digest: str | None = None) -> str:
        purpose = f"reconcile:{status['unknown_episode']}"
        kept = journal.get("pending") if (journal.get("pending") or {}).get("purpose") == purpose else None  # a request already fixed is sent as it was
        resolution = kept["resolution"] if kept is not None else resolution
        if resolution != "found_running" and not journal.get("unlaunched"):
            plan = docker_cli._read(job, "docker-plan.json")
            collected = journal.get("collected")
            if (journal.get("dispatch") or (plan is not None and collected is not None)) and not authenticated_end(job, plan, collected):
                self._unresolved(job, journal, status, "backend end not authenticated")
            self._record_dispatch(job, journal, grant, collected)
        if resolution in ("confirmed_failed", "terminated_group"):
            self._settle_delegates(order)
        pending = self._pending(job, order, journal, purpose, resolution=resolution, method=method, observation=observation, identity=identity, digest=digest)
        request = {"capability_id": grant["capability_id"], "invocation_id": grant["invocation_id"], "unknown_episode": status["unknown_episode"],
                   "resolution": pending["resolution"], "method": pending["method"], "evidence_ref": pending["record"]["content_hash"]}
        if pending["identity"] is not None:
            request.update(pending["identity"])
        if pending["digest"] is not None:
            request["result_payload_digest"] = pending["digest"]
        if pending["resolution"] in ("confirmed_failed", "terminated_group") and not (pending["resolution"] == "terminated_group" and status["cancel_requested"]):
            request["failure_class"] = pending["observation"]["findings"][0]
        response = self._call(job, journal, "reconcile", request)
        self._fault("reconcile_replied")
        self._sent(job, journal, response, "reconcile")
        if journal.pop("unresolved", None) is not None:  # the episode is reconciled: its unknown budget is spent no longer
            journal["budgets"].pop("unknown", None)
            self._save(job, journal)
        return self._drive(job, order, journal)
