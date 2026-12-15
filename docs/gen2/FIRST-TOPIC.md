# First topic: research findings to design decisions

These are **proposed operator inputs**, generated from T18's `offline_world`/`router_fixtures` helpers and [the topic draft](PHASE2-TOPIC-DRAFT.md). They are not an approved scientific contract or research findings. Review the brief, all three facets, importance ratings, eligibility, method design and stopping profile after the actual scope report. Adapt both drafts consistently before submitting them. The deliverable is a survey/dossier, with no playbook or automatic applicability claim to gen-2.

The draft's broad lane list is historical: this first walk uses Semantic Scholar alone. Its old qualification assumption does not authorize live dispatch. The decision layer stays disabled; model-route qualification, retained configuration, credentials, approved gateway configuration/egress, DEBT-053 remediation where required, and an operator present remain prerequisites. Follow [OPERATIONS](../../deploy/gen2/live/OPERATIONS.md); these instructions perform no host setup.

`examples/gen2/first-topic/sentinel.json` is **NOT FOR STAGING**: the stopping-rule ruling and named works are pending. The known-item profile is a conditional template, not the ruling. Stop before contract drafting until the operator chooses the rule and an authorized procedure stages its operand. There is currently no `stage_operand` CLI command; do not invent one or write the store. If another rule is selected, revise both contracts and revalidate instead of using these known-item instructions.

**Operator protocol choices pending** (not ruled; the files only propose them):
- The stopping-rule ruling and the named sentinel works (above).
- The `confidence_scheme` labels both contracts inherit from the fixture (low = one source or disagreement; high = two or more independent agreeing sources): Astra's concern is that agreement or count alone does not measure study quality, relevance or strength of validation, so agreement among unvalidated methodological assertions could be labelled high confidence. Revise or accept it explicitly before contract approval; the rubric is unchanged here.

Preparation timestamps describe file preparation, not model outputs or operator approvals. Decisions have no `operator_id`: identity comes from the listener token. Null decision subjects/times, the brief owner/deadline and sentinel must be filled locally. Read expanded JSON with `python -m json.tool FILE` before approving content. Regenerate proposed files, without activation, with `python -m gen2.tests.first_topic_files DESTINATION` if prompt bytes change.

## Subscription accounting proposal and effective send window (S9)

The 2026-11-13 ruling replaces the dedicated prepaid API organization with the subscription. `examples/gen2/first-topic/subscription-proposal.json` is NOT FOR STAGING: its record is `unqualified`, has no manifest, credential, deployment, witnesses or plan, and its accounting deadline is unset. It is not loaded by the commands below. The bundle contains execution limits, not an enabled live-spend policy. Neither a valid schema fragment nor these example orders grants dispatch authority.

Topic 1 proposes 12 serial model attempts and a 72 REQ ceiling, with a fixed charge of 6 per confirmed-ended attempt. Before each walk require weekly usage below 80%. For topic 1 only, the owner may accept disabled automatic credit purchase as the provider-side cap on additional charges under Charter 2f. Verify the setting before sending. The ledger records the fixed charge independently of the observed requests. `QualifiedAuthority.result` supplies `actual_minor_units=None`; `Dispatch.result` charges the full original U after a confirmed end. Gateway search traffic is a separate route and is not a model request counted by U. The proposal's scope vocabulary does not grant gateway egress or an account-wide quota.

**Unknown end has no finite physical U.** The existing ruled response is: the run stops, admission closes and the present operator intervenes. Until the operator ends the relay, the honest worst case is its 1 r/m rate multiplied by that elapsed time (including the initially admitted request); the retained ledger reservation of six is not a cap on continued upstream use. This failed-containment residual is **DEBT-060, host lane**, requires an enforcement design, and is explicitly pending in the operator's ceiling decision. Nothing here treats unknown end as ordinary unknown cost or authorizes continuation.

All five model purposes in the protected proposed bundle have `deadline_s=300`: scope, research, verify, challenge and review. That includes every scope round and both challenge passes, not just one example invocation. Discovery/search and checkpoint/dossier are code-only and retain their original limits. SIGTERM/SIGKILL graces are pinned at two seconds each. The proposal includes illustrative orders built by the actual `orders.build_order` from that bundle; their timestamps are file-preparation time, their ordinal is illustrative, and their scratch/input fields are placeholders. Never submit them: the hosted driver builds each real order from the current bundle, actual step/phase/ordinal, scratch, input digest and issue time.

The trace through the current implementation is:

| Boundary | Current enforcement and limits |
|---|---|
| Protected bundle -> order | `gen2/exec/orders.py` selects the kind/purpose executor and derives `deadline_at` from `deadline_s`. `gen2/app/driver.py` retains that deadline when it builds the child order. Five minutes is an order deadline, not a relay read timeout. Longer leases do not extend it. |
| Supervisor -> actual runner | `Supervisor._observe` / `_terminate` enforce the order deadline on advance/recovery, end the child group, then call `docker_cli.contain_job` for the separate Docker containers. `poll_s` is a lock-wait interval, not an independent deadline watchdog; a stopped client/tick loop is not a bounded poll. `gen2/app/live.py` runs the actual `DockerCLI`, not an alternate executor. |
| Independent backend cutoff | `DockerCLI.__init__` reads the pinned order's absolute `deadline_at`, converts its remaining wall-clock time to a monotonic allowance and ends the runner's wait 90 seconds before it; it refuses an order with 90 seconds or less left (`backend_deadline_passed`). Only the runner's wait runs to that cutoff (no 120-second cap); every other wait is capped at ten seconds, and once the runner's wait returns, its final inspect and the whole tail run under the order's deadline itself. The 90 seconds is a normal-path reserve for that tail, not a guarantee. About 200 seconds of useful model time remain after the observed setup. A later overrun is the supervisor's: its termination at `deadline_at` owns the end. |
| Normal ingress and relay closure | `_run` starts one original relay and runner, writes the durable no-later-start seal, waits for and inspects the original runner end, disconnects its job-network endpoint and checks actual membership. It drains eight seconds (ten-second limit), stops the original relay and verifies its end before collection. The seal prevents another start; it does not itself close the nginx listener. Disconnect/drain alone does not prove quiescence. |
| Confirmed containment | `contain_job` is the one owner of containment for both callers (the failed child and the supervisor's deadline/cancel path). It ends the **relay first** (the only sender), then the runner, the initializer and, on a fixture route, the protected plan's fixture, each kill and force-removal independently. A role with no cidfile counts as never created only when the mutation journal shows no create for it; a journaled create without its cidfile is an unknown end. When every original is ended or was never created and the relay's removal came within 50 seconds of the order's deadline (monotonic), it publishes the end fact `docker-complete.json` create-only (it cannot replace a normal one) with disposition `unknown`, no references and usage refused: the attempt is FAILED (or stays cancelled) and charged the full U. Otherwise nothing is published and the end stays unknown. Each command has a ten-second capture budget, plus capture's up-to-five-second CLI group kill. A CLI left by a killed child is ended first by its recorded identity; an intent-only or malformed record stays unconfirmed. This is not the daemon end proof by itself: retain confirmed original-container end/removal and the qualified installed runtime/PID-namespace binding. |
| Buffered or pipelined requests | The final bound extends through **relay end**, not runner exit or ingress disconnect. Any request already in nginx's rate phase, body buffer, socket or TLS connect is covered until then. `proxy_request_buffering on`, two-second inactivity timeouts and drain do not create a total-duration bound. Final relay end removes every remaining request handler; no retry, relay restart/zone reset or second sender is allowed inside an attempt. |

For the **confirmed normal/containment paths** the send window is bounded by the order, not by a backend constant: the first admission is no earlier than issuance, the supervisor ends the child at `deadline_at` (issuance + 300 s) and `contain_job` removes the relay first, within its pinned four-second group grace plus two ten-second commands (about 44 seconds, plus tick latency), and no end fact is published more than 50 seconds after the deadline. The window from first admission to relay removal is therefore at most **300 + 50 = 350 seconds**. Setup precedes the first possible send, so it cannot increase this window. These are source-derived operation budgets, not a hard real-time guarantee under scheduling/filesystem/daemon failure, and the supervisor-side bound holds only while the operator's tick loop advances. The separately authorized native window must retain actual monotonic elapsed time from first possible admission through confirmed relay end, including a deadline-interrupted attempt and ingress/drain; refuse qualification if closure is not before the seventh possible admission. Delayed confirmation must not be called a six-request witness merely because end eventually became known: a relay removed after the allowance is recorded as late and no end fact is published.

With one rate key, 1 r/m, B=0 and no retries, a seventh admission needs about 360 seconds from the first (nginx's integer rate arithmetic makes the true interval about 62.5 seconds; retain the observed spacing). The 350-second bound leaves about 10 seconds before that point; **U=6 conservatively covers those paths**. Twelve attempts that meet this bound can deliver at most 72 upstream model requests. A buffered request cannot create a seventh admission before the same rate gate, and cannot be sent after the relay's confirmed end. The native window must exercise pending bodies/connections and delayed termination, and retain exact upstream-delivery rows (local 429 access rows are not upstream requests). This source trace does not replace that qualification. On failed containment, or a relay removed late, there is no finite send window to derive a larger finite U from: DEBT-060 and the operator-intervention rule above apply.

Qualify the supervisor deadline with a pending connection and delayed termination on the final fixture route.

For topic 1 only, the owner may accept the calculated six-request bound without that witness. Each attempt still retains its relay start and end times and delivery rows, an end outside the window is treated as unconfirmed and stops the topic, and the attended outside watch requests a relay stop once it observes 420 seconds of relay runtime.

For each topic 1 model attempt, retain its order deadline, monotonic elapsed time from first possible admission through original relay end, ingress and drain evidence or the containment record, and exact relay rows with upstream delivery distinguished from local refusals. Require confirmed end within the 350-second qualified window. Without it, stop admission and use the attended outside watch and stop, as required by DEBT-060.

Before publication, retain the owner’s terms approval for this productive subscription use. Obtain the approved ceiling, failed-containment decision, session/export rule and policy deadline, and the verifier’s new-render qualification before publication. For the topic 1 fresh-store exception in OPERATIONS 47, seal the experiment store and publish the approved new qualification record and manifest in a fresh store under DEBT-053, with the new login label and accepted DEBT-004 receipt. Retain the dated provider resolution before the first tick and use the pinned image’s TLS name and CA checks per OPERATIONS 23. After login and before the first send, retain value-free readbacks of the intended account, model availability, automatic credit purchase off and weekly usage, and obtain exact send authority. For topic 1 only, one export serves the topic while at least two hours of declared life remain before each walk and walk call. A retained rejection, including natural expiry, ends the topic in its store, preserving its hold and result. Any restart requires new approval and another fresh store with a new session under DEBT-053.

## Prepare local copies and the brief

Use the existing authenticated `GEN2_OPERATOR_URL`/`GEN2_OPERATOR_TOKEN` environment. Choose the brief owner and an actual review deadline (UTC timestamp). All files written below stay in an operator-chosen temporary directory, outside the repository.

```sh
set -e
export GEN2_FIRST_TOPIC_DIR="$(mktemp -d)"
cp examples/gen2/first-topic/*.json "$GEN2_FIRST_TOPIC_DIR/"
: "${GEN2_OPERATOR_NAME:?Set the brief owner principal name}"
: "${GEN2_BRIEF_REVIEW_DEADLINE:?Set the actual brief review deadline}"
python -m gen2.app.cli status > "$GEN2_FIRST_TOPIC_DIR/station-status.json"
python - <<'PY'
import json, os
from pathlib import Path
from gen2.core import canonical
from gen2.core.instants import utc_now
p = Path(os.environ['GEN2_FIRST_TOPIC_DIR'])
def read(n): return json.loads((p / (n + '.json')).read_text())
def write(n, d): (p / (n + '.json')).write_text(json.dumps(d, indent=2) + '\n')
bundle = read('bundle')
bundle['version'] = read('station-status')['config_bundles']['active']['version'] + 1
write('bundle', bundle)
brief = read('brief')
brief.update(owner_operator_id=os.environ['GEN2_OPERATOR_NAME'], review_deadline=os.environ['GEN2_BRIEF_REVIEW_DEADLINE'])
brief['document']['created_at'] = utc_now()
brief['document']['content_hash'] = canonical.content_hash(brief['document'])
write('brief', brief)
PY
python -m gen2.app.cli call activate_config_bundle "$GEN2_FIRST_TOPIC_DIR/bundle.json"
python -m gen2.app.cli call create_topic "$GEN2_FIRST_TOPIC_DIR/topic.json"
python -m gen2.app.cli call open_brief "$GEN2_FIRST_TOPIC_DIR/brief.json"
```

Stop on any refusal. Keep the exact request bytes for replay if a reply is lost; inspect status before retrying, and replay the saved decision file rather than regenerating its timestamp. Bundle activation is station-wide; existing jobs retain their original pins.

## Build each decision only after reviewing its subject

Save this helper outside the repository. It prepares one explicit decision, sends nothing and never reads a store. Scope/completion subjects come from the exact saved status the operator reviewed. A later change causes refusal; reread and review rather than silently substituting a new subject.

```sh
cat > "$GEN2_FIRST_TOPIC_DIR/decision.py" <<'PY'
import json, os, sys
from pathlib import Path
from gen2.core.instants import utc_now
p = Path(os.environ['GEN2_FIRST_TOPIC_DIR'])
def read(n): return json.loads((p / (n + '.json')).read_text())
kind = sys.argv[1]
d = read('decisions')[kind]
topic = read('topic')['topic_id']
ref, revision, payload = topic, 'revision', None
if kind == 'brief_confirmation':
    doc = read('brief')['document']; ref = doc['brief_id']; revision = 'version'
elif kind in ('scope_approval', 'completion_approval'):
    shown = json.loads(Path(sys.argv[2]).read_text())['topics'][0]
    assert shown['topic_id'] == topic
    if kind == 'scope_approval':
        doc = shown['scoping_report']; ref = doc['report_id']; revision = 'version'
    else:
        assert shown['review']['approvable']; doc = shown['review']['dossier']
else:
    doc = read('contract-r1' if kind == 'rating_approval' else 'contract-r2')['document']
    if kind == 'rating_approval': payload = read('ratings')
d.update(subject={'kind': d['subject']['kind'], 'ref': ref, 'revision': doc[revision], 'hash': doc['content_hash']}, decided_at=utc_now(), payload=payload)
print(json.dumps(d, indent=2))
PY
python "$GEN2_FIRST_TOPIC_DIR/decision.py" brief_confirmation > "$GEN2_FIRST_TOPIC_DIR/brief-confirmation.json"
python -m gen2.app.cli call apply_operator_decision "$GEN2_FIRST_TOPIC_DIR/brief-confirmation.json"
```

## Walk to scope and review the report

**Walk permission.** The CLI's `--live` sends `live: true` and fixes a UTC `valid_until` 60 seconds ahead for each newly released tick. The Router and supervisor check that permission before authorizing and starting model work, respectively. A live tick also selects the network-capable discovery entry for any discovery job it issues. That selection persists with the job and can be used by a deferred start. To cancel existing work, read its invocation id from status, send `invocation_id` and `reason` via `python -m gen2.app.cli call request_cancel FILE`, and observe the confirmed end.

```sh
export GEN2_FIRST_TOPIC_ID="$(python -c 'import json,os; print(json.load(open(os.environ["GEN2_FIRST_TOPIC_DIR"]+"/topic.json"))["topic_id"])')"
python -m gen2.app.run_topic "$GEN2_FIRST_TOPIC_ID" --live
python -m gen2.app.cli status --topic "$GEN2_FIRST_TOPIC_ID" > "$GEN2_FIRST_TOPIC_DIR/scope-status.json"
python -m json.tool "$GEN2_FIRST_TOPIC_DIR/scope-status.json"
# Only after reading scoping_report.document and approving that exact subject:
python "$GEN2_FIRST_TOPIC_DIR/decision.py" scope_approval "$GEN2_FIRST_TOPIC_DIR/scope-status.json" > "$GEN2_FIRST_TOPIC_DIR/scope-approval.json"
python -m gen2.app.cli call apply_operator_decision "$GEN2_FIRST_TOPIC_DIR/scope-approval.json"
```

Each `run_topic` invokes repeated single listener `walk` ticks and stops at the next operator wait or failure. A failed fixture judgment is a failed step, not scope approval. Do not automatically apply canned follow-up approvals to actual model output. Holds, unknown ends and rejection blockers require their existing operator procedures.

## Stop for the ruling, then draft, rate, redraft and approve

After the stopping-rule ruling, replace the placeholder with the operator-selected nonempty JSON array of canonical work ids. Use the existing `gen2.router.boundary.work_id(identity_scheme, identity_value)` with the same normalized identity used at registration (for example scheme `doi`); a bare DOI is not a canonical work id. Do not seed the sentinel identities into prompts. Obtain a topic-bound artifact reference through the authorized staging procedure for those **exact bytes**, then set `GEN2_SENTINEL_REFERENCE` to that reference's JSON file. No staging procedure is supplied by this runbook while change 9 is unassigned.

Review/edit both contracts against the real scope and confirm `ratings.json`; the following binds the staged reference, selected ratings and actual brief confirmation, and recomputes both content hashes. No missing gate or unimplemented stopping rule is replaced by an assumed success. Known-item retrieval tests only whether named works were retrieved, not recall over undiscovered literature or substantive sufficiency.

```sh
: "${GEN2_SENTINEL_REFERENCE:?An authorized staged reference is required}"
python - <<'PY'
import json, os, re
from pathlib import Path
from gen2.core import canonical
from gen2.core.instants import utc_now
p = Path(os.environ['GEN2_FIRST_TOPIC_DIR'])
raw = (p / 'sentinel.json').read_bytes(); ids = canonical.parse_json_strict(raw)
assert isinstance(ids, list) and ids and all(isinstance(i, str) and re.fullmatch(r'wrk_[0-9a-f]{64}', i) for i in ids) and len(set(ids)) == len(ids)
ref = json.loads(Path(os.environ['GEN2_SENTINEL_REFERENCE']).read_text())
assert ref == dict(content_hash=canonical.bytes_digest(raw), size_bytes=len(raw), media_type='application/json')
ratings = json.loads((p / 'ratings.json').read_text())
brief = json.loads((p / 'brief.json').read_text())['document']
decisions = json.loads((p / 'decisions.json').read_text()); now = utc_now()
for name in ('contract-r1', 'contract-r2'):
    wrapper = json.loads((p / (name + '.json')).read_text()); doc = wrapper['document']
    doc['created_at'] = now
    doc['decision_record']['objective']['confirmed_brief'] = dict(brief_id=brief['brief_id'], version=brief['version'], confirmed_by=decisions['brief_confirmation']['decision_id'])
    doc['stopping_profiles'][0]['rules'][0]['params']['sentinel_set'] = ref
    for group, entries in (('facets', doc['facet_map']['facets']), ('obligations', doc['obligations'])):
        for entry in entries:
            selected = ratings[group][entry['facet_id' if group == 'facets' else 'obligation_id']]
            entry['importance']['operator_rating'] = None if name == 'contract-r1' else {**{k: v for k, v in selected.items() if v is not None}, 'operator_decision_id': decisions['rating_approval']['decision_id']}
    doc['content_hash'] = canonical.content_hash(doc)
    (p / (name + '.json')).write_text(json.dumps(wrapper, indent=2) + '\n')
PY
python -m gen2.app.cli call draft_contract "$GEN2_FIRST_TOPIC_DIR/contract-r1.json"
python "$GEN2_FIRST_TOPIC_DIR/decision.py" rating_approval > "$GEN2_FIRST_TOPIC_DIR/rating-approval.json"
python -m gen2.app.cli call apply_operator_decision "$GEN2_FIRST_TOPIC_DIR/rating-approval.json"
python -m gen2.app.cli call draft_contract "$GEN2_FIRST_TOPIC_DIR/contract-r2.json"
python "$GEN2_FIRST_TOPIC_DIR/decision.py" contract_approval > "$GEN2_FIRST_TOPIC_DIR/contract-approval.json"
python -m gen2.app.cli call apply_operator_decision "$GEN2_FIRST_TOPIC_DIR/contract-approval.json"
```

## Research, fresh review, exact-dossier completion

```sh
python -m gen2.app.run_topic "$GEN2_FIRST_TOPIC_ID" --live
# At open_review, inspect status, then explicitly open the fresh review episode:
python -m gen2.app.cli call open_review <<EOF
{"topic_id":"$GEN2_FIRST_TOPIC_ID","episode_id":"rev_ft_review01","kind":"fixed_cadence"}
EOF
python -m gen2.app.run_topic "$GEN2_FIRST_TOPIC_ID" --live
python -m gen2.app.cli status --topic "$GEN2_FIRST_TOPIC_ID" > "$GEN2_FIRST_TOPIC_DIR/completion-status.json"
python -m json.tool "$GEN2_FIRST_TOPIC_DIR/completion-status.json"
# Only after reviewing the exact dossier, gates, fresh sufficiency review and its retained evidence:
python "$GEN2_FIRST_TOPIC_DIR/decision.py" completion_approval "$GEN2_FIRST_TOPIC_DIR/completion-status.json" > "$GEN2_FIRST_TOPIC_DIR/completion-approval.json"
python -m gen2.app.cli call apply_operator_decision "$GEN2_FIRST_TOPIC_DIR/completion-approval.json"
python -m gen2.app.cli status --topic "$GEN2_FIRST_TOPIC_ID"
```

Completion still requires challenge completion, coverage integrity, load-bearing verification tiers, a fresh scientific review and operator approval of that exact dossier revision/hash. Unknown evidence is not empty success; missing required access is not upgraded. Expect qualified conclusions only under the stated framing/coverage; `export_delivery` remains `not_attempted`, and `currency` remains `unknown`. Reuse of an already opened episode id is replay, not a new review; if another episode is needed, choose a fresh id and inspect its state.
