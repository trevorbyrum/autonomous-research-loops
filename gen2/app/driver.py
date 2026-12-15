"""The driver: walk one topic through the fixed program of workflow.plan, one durable order at a time.

Trace: 2e2-min design O17.1, O17.3, O17.4; Astra T11 decision 7 and plan §2.3 (the driver only calls prepare/submit/advance/
recover; durable order identity; no scientific stopping; unknown-spend and rejection blockers kept); L-4, L-8 (a restart finds the
same job by its id), RG-9. Oracle: the supervisor's own journal (settled / incident), read per step by its deterministic order id,
and the router's status; the driver keeps no state of its own. Limits: the per-purpose views, and the agent and builder behind each
order's command, are `Kit`s the composition supplies (T13-T16 own them); the driver chooses no content, only which step is next.
The completion wait prints the router's own status `review` block (core.review_presentation.present). Any open hold of the topic (the unknown-spend and rejection blockers are holds) stops it; it clears nothing and requeues nothing.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Mapping, Protocol, Sequence

from gen2.app import workflow
from gen2.app.workflow import Advance, Done, Issue, Job, Step, Stop, Wait
from gen2.core import canonical, instants
from gen2.core.evidence_media import evidence_name
from gen2.exec import orders
from gen2.exec.common import Refused
from gen2.supervisor import jobs as supervisor_jobs
from gen2.supervisor.supervisor import MAX_EVIDENCE, MAX_EVIDENCE_BYTES, WorkOrder

HALTS = ("unknown_unresolved", "stalled", "not_admitted", "backend_end_unconfirmed", "router_unavailable")  # advance results that need a person
COMPLETION = "apply_operator_decision kind=completion_approval"
# Where each purpose's view names the retained responses its builder cites (Gate S #7 §7.1: the builder reads nothing the view does not carry).
NAMED = {("research_pass", "research"): ("works",), ("verification", "verify"): ("claims", "sources"), ("checkpoint", "challenge"): ("searches", "observations")}
REF = re.compile(r"\Asha256:[0-9a-f]{64}\Z")


@dataclass(frozen=True)
class Context:
    """What a kit's view may use besides the records: nothing it could choose the step's content from."""
    step: Step
    invocation_id: str
    topic_id: str
    admission: Mapping
    episodes: Sequence[str]   # the review episode this checkpoint step belongs to (from its context), else empty
    dossier_revision: int | None   # the status review's latest dossier for the active contract
    outcome: Callable[[Step], dict | None]   # a committed step's outcome document, or None
    as_of: str
    proposer: Step | None = None   # discovery only: the step whose committed proposals it executes
    state_revision: int = 0
    invocation_of: Callable[[Step], str] = lambda step: ""   # the durable order id of a step (the proposer's, for a discovery kit)


class Kit(Protocol):
    families: Sequence[str]

    def view(self, context: Context, records: Mapping[str, Sequence[Mapping]], truncation: list[dict]) -> dict: ...


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Driver:
    def __init__(self, station, *, topic_id: str, bundle_hash: str, kits: Mapping[tuple[str, str], Kit], prompt_dir: Path,
                 child_module: str = "gen2.app.child", discovery_module: str = "gen2.discovery.child", discovery_env: Mapping[str, str] | None = None, live_env: Mapping[str, str] | None = None,
                 live: bool = False, valid_until: str | None = None, max_passes: int = 1, max_rounds: int = 3, clock: Callable[[], datetime] = _now, sleep: Callable[[float], None] = time.sleep,
                 say: Callable[[str], None] = print) -> None:
        self.station, self.topic_id, self.bundle_hash, self.kits = station, topic_id, bundle_hash, dict(kits)
        self.prompt_dir, self.max_passes, self.max_rounds = Path(prompt_dir), max_passes, max_rounds
        self.clock, self.sleep, self.say = clock, sleep, say
        self.child_module, self.discovery_module, self.last_topic, self.live = child_module, discovery_module, {}, live
        self.valid_until = valid_until if live else None
        self.discovery_env, self.live_env = dict(discovery_env or {}), dict(live_env or {})   # live_env: the protected paths a live child needs (manifest, retained configuration)
        if any("TOKEN" in key and not key.endswith("_FILE") for key in self.discovery_env):
            raise Refused("a token never rides in the order: give the path of a file (a *_FILE variable)")

    # -- facts ------------------------------------------------------------------
    def topic(self) -> dict:
        answer = self.station.router.status({"topic_id": self.topic_id})
        if answer.get("status") != "ok":
            raise Refused(f"status refused: {answer.get('reason')}")
        return answer["topics"][0]

    def _bundle(self) -> Mapping:
        bundle = self.station.router.config_bundle(self.bundle_hash)
        if bundle is None:
            raise Refused(f"config bundle {self.bundle_hash} is not recorded")
        return bundle

    def _order(self, step: Step, digest: str, directory: str = "", *, retry_of: str | None = None):
        """The one identity of a step: its kind, purpose and ordinal within its phase context (build_order hashes the ordinal as text, so
        the context rides in it). Job lookup, outcome lookup, input assembly and submission all come through here."""
        ordinal = f"{step.context}#{step.ordinal}" if step.context else step.ordinal
        if retry_of:
            ordinal = f"{ordinal}:retry:{retry_of}"
        return orders.build_order(bundle=self._bundle(), bundle_hash=self.bundle_hash, kind=step.kind, purpose=step.purpose, topic_id=self.topic_id,
                                  ordinal=ordinal, now=self.clock(), directory=directory, input_digest=digest)

    def _retry_requested(self, base: str) -> bool:
        if (not self.live or not self.valid_until or self.last_topic.get("paused_at") or self.last_topic.get("holds")
                or instants.walk_permission(instants.utc_instant_ns(self.valid_until), int(self.clock().timestamp() * 10**9))):
            return False
        return any(lane["last_invocation_id"] == base and lane["state"] == "failed" and lane["requeue_hold"] is None
                   and lane["requeue"] == {"attempt": 2, "requested_by": "operator", "claimed_by": None}
                   for lane in self.last_topic.get("lanes", ()))

    def _effective(self, step: Step, *, issue: bool = False) -> tuple[str, str | None]:
        base = self._order(step, "").invocation_id
        if (step.kind, step.purpose) not in workflow.MODEL:
            return base, None
        supervisor = self.station.supervisor
        original = supervisor.job(base).read("order.json")
        successor = self._order(step, "", retry_of=base).invocation_id
        prepared = supervisor.job(successor).read("order.json")
        if original is None and prepared is not None:
            raise Refused("replacement has no original order")
        if original is None or (prepared is None and not (issue and self._retry_requested(base))):
            return base, None
        if any(order.get("retry_of") == base and order["invocation_id"] != successor
               for order in supervisor_jobs.orders(Path(supervisor.jobs_root))):
            raise Refused("competing replacement order")
        purpose = f"{step.kind}/{step.purpose}"
        pins = {"kind": step.kind, "topic_id": self.topic_id, "config_bundle_hash": self.bundle_hash}
        context = {"GEN2_STEP": f"{purpose}#{step.ordinal}", "GEN2_CONTEXT": step.context, "GEN2_PURPOSE": purpose}
        if original.get("invocation_id") != base or any(original.get(k) != v for k, v in pins.items()) or any(
                original.get("env", {}).get(k) != v for k, v in context.items()):
            raise Refused("original order does not match the current step")
        if prepared is not None:
            if (prepared.get("retry_of") != base or prepared.get("invocation_id") != successor
                    or any(prepared.get(k) != v for k, v in pins.items())
                    or any(prepared.get("env", {}).get(k) != v for k, v in context.items())
                    or not supervisor.current_live_order(original) or not supervisor.current_live_order(prepared)):
                raise Refused("replacement order does not match the current step")
            return successor, base
        if supervisor.retryable_end(original, self.admission(self.last_topic)):
            return successor, base
        return base, None

    def invocation_id(self, step: Step) -> str:
        return self._effective(step)[0]

    def outcome(self, step: Step) -> dict | None:
        journal = self.station.supervisor.job(self.invocation_id(step)).read("journal.json") or {}
        result = (journal.get("collected") or {}).get("result")
        data = self.station.spool.read(result["content_hash"], topic_id=self.topic_id) if result else None
        return None if data is None else canonical.parse_json_strict(data)

    def get(self, step: Step, default=None):
        """The step's job from the supervisor's journal: never started, live, held (an open incident), failed or committed."""
        job = self.station.supervisor.job(self._effective(step, issue=True)[0])
        if job.read("order.json") is None:
            return default
        journal = job.read("journal.json") or {}
        if journal.get("settled") == "committed":
            return Job("committed", proposals=bool((self.outcome(step) or {}).get("search_proposals")))
        if journal.get("settled"):
            return Job("failed")
        return Job("held" if journal.get("exhausted") or journal.get("incident") else "live")

    def __getitem__(self, step: Step) -> Job:
        job = self.get(step)
        if job is None:
            raise KeyError(step)
        return job

    def __contains__(self, step: Step) -> bool:
        return self.get(step) is not None

    def _orders(self):
        """The orders of this topic that the supervisor holds (its own durable journal); each carries the context it was issued under."""
        for order in supervisor_jobs.orders(Path(self.station.supervisor.jobs_root)):
            if order.get("topic_id") == self.topic_id and "GEN2_CONTEXT" in (order.get("env") or {}):
                yield order

    def follow(self, topic: Mapping) -> tuple[str | None, bool]:
        """The checkpoint context to follow: the router's own review episode with the approved contract revision (`c<rev>.<episode_id>`).
        An epoch already begun is followed until its review settles, whether or not its episode is still open (read from the order
        issued, not the open list). Otherwise the oldest open episode (by opened_at, then id) that has no epoch yet begins one. Returns
        (context or None, whether an epoch has finished)."""
        prefix = f"c{topic['active_contract_revision']}."
        begun = sorted({o["env"]["GEN2_CONTEXT"] for o in self._orders() if o["env"].get("GEN2_STEP") == "checkpoint/challenge#1"
                        and o["env"]["GEN2_CONTEXT"].startswith(prefix)})
        done = [c for c in begun if (self.get(Step("checkpoint", "review", 1, c)) or Job("none")).state == "committed"]
        for context in begun:
            if context not in done:
                return context, bool(done)
        taken = {c[len(prefix):] for c in begun}
        fresh = [e["episode_id"] for e in sorted(topic["reviews"], key=lambda e: (e["opened_at"], e["episode_id"])) if e["episode_id"] not in taken]
        return (prefix + fresh[0] if fresh else None), bool(done)

    def unsettled_elsewhere(self, topic: Mapping) -> str | None:
        """Work issued under another contract revision that has not settled: the driver stops rather than orphan it or start beside it."""
        current = f"c{topic['active_contract_revision']}"
        for order in self._orders():
            context = order["env"]["GEN2_CONTEXT"]
            if context.startswith("c") and context.split(".")[0] != current:
                journal = self.station.supervisor.job(order["invocation_id"]).read("journal.json") or {}
                if not journal.get("settled"):
                    return f"{order['env'].get('GEN2_STEP')} was issued under {context.split('.')[0]} and has not settled; the contract is now {current}"
        return None

    def facts(self, topic: Mapping) -> dict:
        """The authoritative context of the program: the confirmed brief's version (scoping), the approved contract revision and the
        checkpoint epoch. Read from the router and the supervisor's journal; the driver keeps none of it."""
        records = self.station.router.topic_records({"topic_id": self.topic_id, "families": ["intake_briefs"]})["records"]
        confirmed = [b["version"] for b in records["intake_briefs"] if b["status"] == "confirmed"]
        epoch, finished = self.follow(topic) if topic["active_contract_revision"] is not None else ("", False)
        return {"brief": max(confirmed, default=None), "contract": topic["active_contract_revision"], "epoch": epoch, "finished": finished}

    def admission(self, topic: Mapping) -> dict:
        records = self.station.router.topic_records({"topic_id": self.topic_id, "families": ["intake_briefs", "contract_revisions"]})["records"]
        if topic["status"] == "scoping":
            brief = max((b for b in records["intake_briefs"] if b["status"] == "confirmed"), key=lambda b: b["version"], default=None)
            if brief is None:
                raise Refused("a scoping topic has no confirmed brief")
            return {"context": "pre-contract/1", "brief": {k: brief[k] for k in ("brief_id", "version", "content_hash")},
                    "brief_confirmation_decision_id": brief["confirmed_by_decision_id"]}
        contract = next((c for c in records["contract_revisions"] if c["revision"] == topic["active_contract_revision"]), None)
        if contract is None:
            raise Refused("the topic has no active contract revision")
        return {"context": "contract/1", "contract": {"revision": contract["revision"], "content_hash": contract["content_hash"]}}

    # -- acting -----------------------------------------------------------------
    def set_aside(self, step: Step, view: Mapping, directory: Path) -> None:
        """Write the retained responses the view's named fields cite into the job's scratch as evidence files (core.evidence_media), so
        the supervisor stages them with the commit (#131) and the pure builder can read them by hash. Only the named fields are read; a
        missing or malformed one refuses the view, bytes missing or not matching their ref refuse, and the count and bytes are bounded
        by the supervisor's own caps. A field of None means nothing is retained for it and is skipped."""
        path = NAMED.get((step.kind, step.purpose))
        if path is None:
            return
        items = [view]
        for key in path:
            lists = [item.get(key) if isinstance(item, Mapping) else None for item in items]
            if not all(isinstance(found, list) for found in lists):
                raise Refused(f"{step.kind}/{step.purpose}: the view has no list `{key}` where its builder reads one")
            items = [entry for found in lists for entry in found]
        refs = {}
        for item in items:
            if not isinstance(item, Mapping) or "artifact_ref" not in item:
                raise Refused(f"{step.kind}/{step.purpose}: a view entry has no artifact_ref")
            ref = item["artifact_ref"]
            if ref is None:
                continue
            if not (isinstance(ref, Mapping) and set(ref) == {"content_hash", "size_bytes", "media_type"} and isinstance(ref["content_hash"], str)
                    and REF.match(ref["content_hash"]) and isinstance(ref["size_bytes"], int) and isinstance(ref["media_type"], str)):
                raise Refused(f"{step.kind}/{step.purpose}: an artifact_ref is malformed")
            refs[ref["content_hash"]] = ref
        if len(refs) > MAX_EVIDENCE or sum(r["size_bytes"] for r in refs.values()) > MAX_EVIDENCE_BYTES:
            raise Refused(f"resource: {len(refs)} retained responses ({sum(r['size_bytes'] for r in refs.values())} bytes) exceed the evidence caps")
        directory.mkdir(parents=True, exist_ok=True)
        for ref in refs.values():
            data = self.station.spool.read(ref["content_hash"], topic_id=self.topic_id)
            if data is None or canonical.bytes_digest(data) != ref["content_hash"] or len(data) != ref["size_bytes"]:
                raise Refused(f"the retained response {ref['content_hash']} is missing or does not match its reference")
            try:
                (directory / evidence_name(ref["content_hash"], ref["media_type"])).write_bytes(data)
            except ValueError as error:
                raise Refused(str(error)) from None

    def issue(self, step: Step, topic: Mapping, proposer: Step | None = None) -> str:
        """Assemble the step's input, write it, build its order from the bundle's pins and submit it. Nothing is durable until the
        supervisor's prepare, so a crash before it leaves no job and the step is issued again from the same facts."""
        kit = self.kits.get((step.kind, step.purpose))
        if kit is None:
            raise Refused(f"no kit is installed for {step.kind}/{step.purpose}")
        entry = orders.executor_entry(self._bundle(), step.kind, step.purpose)
        prompt = orders.mounted_prompt(self.prompt_dir, entry)
        invocation, retry_of = self._effective(step, issue=True)
        if (step.kind, step.purpose) in workflow.MODEL and self.station.supervisor.job(invocation).read("order.json") is not None:
            return "live_not_authorized"  # the permission may have expired since planning; never rewrite the original
        revision = ((topic.get("review") or {}).get("dossier") or {}).get("revision")
        request = {"topic_id": self.topic_id, "families": list(kit.families), **({"dossier_revision": revision} if "dossiers" in kit.families and revision else {})}
        records = self.station.router.topic_records(request)["records"] if kit.families else {}
        admission, truncation = self.admission(topic), []
        episode = step.context.partition(".")[2] if step.kind == "checkpoint" else ""
        if step.kind == "discovery" and proposer is None:
            raise Refused("a discovery run needs the step whose proposals it executes")
        context = Context(step, invocation, self.topic_id, admission, [episode] if episode else [], revision, self.outcome,
                          self.clock().strftime("%Y-%m-%dT%H:%M:%SZ"), proposer, topic.get("state_revision", 0), self.invocation_id)
        view = kit.view(context, records, truncation)
        directory = self.station.supervisor.job(invocation).scratch   # the executor's cwd and where the supervisor collects outcome.json: one location
        self.set_aside(step, view, directory)   # before the inputs, and before prepare: a crash here leaves no job
        document = orders.work_input(kind=step.kind, purpose=step.purpose, invocation_id=invocation, topic_id=self.topic_id, admission=admission,
                                     entry=entry, view=view, truncation=truncation)
        digest = orders.write_inputs(directory, entry=entry, prompt=prompt, document=document)
        spec = self._order(step, digest, str(directory), retry_of=retry_of)   # prepare() accepts a job directory that already holds the inputs
        live_order = self.live and (step.kind, step.purpose) in workflow.MODEL   # only a model purpose is a live order
        order = WorkOrder(invocation_id=spec.invocation_id, kind=spec.kind, topic_id=spec.topic_id, retry_of=retry_of,
                          requested_by_invocation_id=self.invocation_id(proposer) if proposer is not None else None,
                          config_bundle_hash=spec.config_bundle_hash, deadline_at=spec.deadline_at, lease_expires_at=spec.lease_expires_at,
                          env={**spec.env, "GEN2_CONTEXT": step.context, "GEN2_STEP": f"{step.kind}/{step.purpose}#{step.ordinal}",
                               **(self.discovery_env if step.kind == "discovery" else {}),
                               **(self.live_env if live_order else {})},
                          command=(spec.command[0], "-m", self.discovery_module if step.kind == "discovery" else self.child_module, str(directory)))
        if retry_of and not self._retry_requested(retry_of):
            return "live_not_authorized"
        return self.station.supervisor.submit(order, live=live_order, valid_until=self.valid_until if live_order else None)

    def tick(self) -> workflow.Action:
        """One decision, and its one act. The completion wait prints the router's own status `review` block (core.review_presentation.present). Any open hold of the topic stops the walk before anything is issued or advanced."""
        topic = self.last_topic = self.topic()
        if topic["holds"]:
            hold = topic["holds"][0]
            return Stop(f"open hold {hold['hold_id']}: {hold.get('clears_when')}", "hold_open")
        if (stray := self.unsettled_elsewhere(topic)) is not None and topic["active_contract_revision"] is not None:
            return Stop(stray, "contract_changed")
        action = workflow.plan(topic["status"], self,
                               max_passes=self.max_passes, max_rounds=self.max_rounds, **self.facts(topic))
        result = None
        if isinstance(action, Issue):
            result = self.issue(action.step, topic, action.proposer)
        elif isinstance(action, Advance):
            result = self.station.supervisor.advance(self.invocation_id(action.step), valid_until=self.valid_until)
        if result == "live_not_authorized":
            return Stop(f"{action.step.kind}/{action.step.purpose} #{action.step.ordinal}: {result}", result)
        if isinstance(action, Advance) and result in HALTS:
            return Stop(f"{action.step.kind}/{action.step.purpose} #{action.step.ordinal}: {result}", "needs_person")
        return action

    def run(self, max_ticks: int = 200) -> str:
        """Recover, then walk until the next move is the operator's, the topic is done, or a step stops it. Returns what was said."""
        self.station.supervisor.recover()
        for _ in range(max_ticks):
            action = self.tick()
            if isinstance(action, (Wait, Stop, Done)):
                return self._say(action)
            self.sleep(0.2)
        return self._say(Stop(f"still working after {max_ticks} ticks; run the driver again"))

    def _say(self, action: workflow.Action) -> str:
        if isinstance(action, Wait):
            shown = self.last_topic.get("review") if action.command == COMPLETION else None
            if action.command == COMPLETION and not (shown and shown.get("approvable")):   # never a bare approval wait: the operator must see the review first
                return self._say(Stop("cannot show the review for approval: the status carries no sufficiency review for the latest dossier"))
            text = workflow.waiting_line(action, shown)
        else:
            text = "done" if isinstance(action, Done) else f"stopped: {action.reason}"
        self.say(text)
        return text
