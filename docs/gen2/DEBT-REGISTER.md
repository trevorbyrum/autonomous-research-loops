# Gen-2 debt register

Charter, "Root-cause fixes, not patches" (the operator, 2026-09-30): *a MITIGATION always blocks and escalates to the operator. Only the operator can accept one, and an accepted one is logged here with its owning phase and removal condition; the build fails if that phase closes with the entry still open.*

This register holds two kinds of entry, and nothing else:

- **mitigation**: a correction that makes a reproduction pass without removing its cause, accepted by the operator, with the review that found it, the operator's acceptance and its date, an owner, and the condition that removes it.
- **obligation**: something an operator ruling or a review has already assigned to a later task or phase, written down so it cannot be lost: a rule that task must satisfy, a release step that phase must run. An obligation is not a mitigation and nothing in the code is pretending to be finished; it is a promise with an owner.

**What goes in.** The test is whether the build could lose it, not who assigned it: an obligation assigned by an operator ruling, by a review at any gate (Astra's A, B, C or D, or a re-review's ruling on a coder question), or by an operator request that a later phase carries, has an entry, with its owner and the condition that closes it. A prerequisite is part of the obligation: where a ruling says something must exist BEFORE something else is used (DEBT-014), the entry says so in `what` and `removal`, because the phase-close check can enforce only a deadline (an open entry when its owner closes) and cannot see an early use; whoever reviews the early use reads the entry. An item recorded only in BUILD-STATE or REVIEW-LOG prose is not in the register until it has an entry.

**What is not debt.** An epistemic fact is neither. Under trust model B (operator ruling 2026-10-02, "Operator rulings on Gate D #2", item 1) Python's language limits (identity checks, private-field access, importable helpers, a monkeypatched standard library), finite testing, the frozen supported-format and resource policy (item 2) and the two sanctioned predicates are documented boundaries of the design, stated where they apply (INVARIANTS B-1, H-5, H-6 "What this does not establish"), not obligations to be paid. They have no entries here.

## How this is checked

`make gen2-debt` (run by `make gen2-check`; `tools/check_gen2_debt.py`) reads the entries below and `docs/gen2/phase-status.json`. It fails when:

- an entry is `open` and its owner is a closed task or phase, or a task of a closed phase (the phase-close check);
- an entry is incomplete, malformed or duplicated, or names an owner that `phase-status.json` does not;
- an entry is `closed` without `closed by`: the evidence that its removal condition was met;
- a phase is marked closed while one of its tasks is not.

**Whoever records a task's or a phase's acceptance in BUILD-STATE.md sets it to `closed` in `phase-status.json` in the same commit.** That is what arms the check; the check cannot tell that a task was accepted if nobody says so. Closing an entry is a change to this file: `status: closed` and a `closed by`, reviewed like any other.

## Accepted mitigations

### DEBT-018 - 2q-a source-guard gaps open at the round cap (2q)
- kind: mitigation
- status: closed
- owner: task 2q
- what: Task 2q-a closed at the round cap, by operator acceptance, with these findings from Astra's 2q-a-repair-7 review open:
  - **R7-1** (blocking class): an ordinary alias or re-export of `builtins` (for example `bi = builtins; bi.setattr(A, ...)`) bypasses the SOURCE-CONTRACT v2 mechanism ban. The planned fix is to refuse any reference to the `builtins` module, which production never uses, or to resolve ban references through the shared identity resolver.
  - **R7-2** (blocking class): an exact payload exception statement can write through a different parameter, or from a static method. The planned fix is to pin each exception's whole function (signature and body) the way the loader is pinned.
  - **Non-blocking:** a file-wide builtin-alias set falsely refuses an unrelated `import re as b` in another function.

  Production is unaffected: the metrics are unchanged and nothing in production is refused.
- found by: Astra, private/reviews/gen2-2q-a-repair-7-astra-review-20261006.md (R7-1, R7-2, non-blocking item 1)
- accepted by: the operator, 2026-10-06 ("Close and move on"), at the round cap after the orchestrator recommended closing 2q-a with these fixes owned by task 2q
- removal: a 2q tooling slice, together with DEBT-016 and DEBT-017, makes these fixes, with interpreter-backed regressions and controls; its review confirms them before 2q closes and before Gate D #5.

Before this entry, the operator had accepted no mitigation. The record: the two mitigations Astra found in 2b-repair-3 (F1, the relaxed A9 store rule; F2, read-time reinterpretation of legacy rows) were escalated and the operator ruled "fix both properly; neither is accepted as debt" (2026-09-30), and both were repaired in 2b-repair-4 and -5; after 2b-repair-11 the operator was offered "accept them as debt and close 2b" and chose to fix the bugs ("or why don't we try to address the bugs", 2026-10-02); the language-level residuals of 13a were ruled documented boundaries, not debt (2026-10-02, above). A later mitigation enters here only on the operator's acceptance.
- closed by: task 2q-t1 (`32489d9`), whose removal conditions Astra confirmed in private/reviews/gen2-2q-t1-astra-review-20261006.md ("2q-t1 is ACCEPTED; DEBT-016, DEBT-017 and DEBT-018 are closable"), 2026-10-06

### DEBT-084 - receiver-side phase binding for the live walk (Phase 2)
- kind: mitigation
- status: open
- owner: phase 2
- what: The engine does not bind a walk to the phase that released it. An accepted but stalled before walk can resume inside the send window and authorize the first dispatch with no admitted issue unit, passed before verdict or issue marker; a delayed issue walk can charge after the caller has held. The accepted mitigation, for fixture-only R0, is that the operator stops the bound engine by hand on any unconfirmed before or issue walk; this is best-effort, with no hard bound that the engine exits in time. The root fix is receiver-side: bind before's non-dispatch permission and issue's release validity at the engine's authorization decision, and define how expiry or revocation is ordered against durable authorization. It needs a rebuild. **Required before the attended send** (real provider). The 2026-12-04 Overwatch decision moved the rebuild before the send. File: not recorded. Owner lane: not recorded. Owning task: not recorded in the source (the `phase 2` owner field is only the register's required container, matching this entry's heading).
- found by: Astra, the 2026-11-30 final R0 harm read and the delayed-walk design read.
- accepted by: the operator, 2026-11-30 ("Accept for R0, fix before send"), for fixture-only R0 only.
- removal: the receiver-side binding and its ordering definition are built, reviewed and shown against both delayed cases at the authorization boundary, before the attended send.
- update (2026-12-05): Code complete in #219 and the operator caller in rb2. The Router-boundary checks passed. Native closure is pending an in-time qualified T10 walk and row-35 settlement on the rebuilt engine.

## Owned obligations

### DEBT-001 - gateway-client construction site (2e1)
- kind: obligation
- status: open
- owner: task 2e1
- what: A `GatewayClient`, and any call to its `resolve()`, is constructed only inside a supervised job child, so that the supervisor's job `deadline_at` termination (`gen2/supervisor/supervisor.py` decides on the deadline; `gen2/supervisor/jobs.py` ends the job's process group, SIGTERM then SIGKILL) bounds the name lookup that the client's own deadlines do not reach (`getaddrinfo`). Nothing enforces the placement today: no code in `gen2/` outside the client package and its tests constructs a client, so 2e1's wiring makes the first construction site.
- source: operator ruling 2026-10-02, option (a) for the 2b-repair-15 F2 DNS residual (REVIEW-LOG.md "Operator ruling: the DNS residual"; BUILD-STATE.md 2e1 entry; INVARIANTS H-6 "Authority and withdrawal")
- removal: The 2e1 review verifies that no other construction site exists (the engine process, the router and the operator tools have none): every construction and every `resolve()` call in `gen2/` outside tests is inside a supervised job child.

### DEBT-002 - one client instance per station or job (2e1)
- kind: obligation
- status: open
- owner: task 2e1
- what: A `GatewayClient` instance is serial: an overlapping or re-entrant call on one instance is refused before any I/O (`ClientBusy`), while separate instances, one per station or job, run fully concurrently. The client is built and proven (task 2b-repair-17: `gen2/tests/test_gateway_ownership.py`, mutants `2B17-*`; INVARIANTS H-6 "Ownership"). The owned remainder is the wiring: each station or job gets its own client, and no instance is shared between concurrent callers, which would turn their overlap into refusals. The operator's requirement is the concurrency ("as long as concurrent connections can run"), not an instance count.
- source: operator ruling 2026-10-03 (REVIEW-LOG.md "Operator ruling: the client model"; INVARIANTS H-6)
- removal: The 2e1 review verifies, in the same site inventory as DEBT-001, that each station or job constructs its own instance and none is shared by concurrent callers.

### DEBT-003 - retrieval-audit evidence requirement (2e2)
- kind: obligation
- status: open
- owner: task 2e2
- what: Before real workflow acceptance, 2e2 must give the sampled state-integrity audit an independently checkable evidence requirement for retrieval: what the trusted capture retains of each retrieval so that a sample can be re-derived without trusting the claim, a missing required item being itself an audit failure. Today `gateway_call_ref` acknowledges a durable call row of the gateway (the request, its correlation and telemetry), not a response artifact, and D-1's raw-response retention is for decision receipts, not retrieval. No new router writer and no duplicated provider parser in the router. The relabel case disclosed in 2b-repair-13d awaits it.
  T13 (2e2-min) retains, per captured call, a canonical reconstruction of the client's parsed exchange (`gen2/discovery/exchanges.py`), not the raw transport octets: `GatewayClient` parses the body and keeps no octets. Retaining the original octets is this obligation's, to land right after the first supervised run; that run's report states the limit.
  The 2026-11-07 Gate S #7 note: exchanges remain a canonical reconstruction and the raw octets are still owed here. Roadmap item D (DEBT-058) addresses which bytes are the evidence for quote checks.
- source: Gate D #2 finding F6 (private/reviews/gen2-gate-d-2-astra-review.md), recorded by task 2b-repair-14 (BUILD-STATE.md 2e2 entry)
- removal: 2e2's sampled-state audit has that evidence requirement, implemented and tested, before real workflow acceptance, and the 2e2 review (Gates A and C) confirms it.

### DEBT-004 - the genuine rejected-credential demonstration (2e1)
- kind: obligation
- status: open
- owner: task 2e1
- what: DEPLOYMENT-CONTRACT §4(d) as the operator amended it: the offline scope of the Phase 1 demonstration ((a), (b), (c), (d1), (d2a); AUTH-DEMO.md) was accepted, and the residual (a revoked credential, or one that expired without declaring it; AUTH-DEMO.md F1, d2b) is a binding requirement gating the first productive live provider execution. A real invocation's authentication failure records a dated `failing` fact and a typed hold and the invocation ENDS FAILED with retained evidence, never a zero-result pass, shown with the pinned runner against a genuinely rejected credential before any productive call.
  The 2026-11-22 ruling authorizes one separately scoped invocation under DEPLOYMENT-CONTRACT §4.2. DEBT-004 stays open until the independent verifier accepts the genuine-rejection receipt.
- source: operator decision 2026-09-29, "OPERATOR DECISIONS at the Phase 1→2 gate" (REVIEW-LOG.md; BUILD-STATE.md 2e1 entry)
- removal: 2e1's demonstration passes with the pinned runner before any productive call is admitted, and 2e1 is accepted.

### DEBT-005 - stores written before 2b-repair-13b (Phase 4)
- kind: obligation
- status: open
- owner: phase 4
- what: Stores written before 13b are refused by the current opener (schema mismatch, same `user_version`). Any import or restore must keep the old counts and identities, mark unrecoverable end knowledge `unknown`, and never infer exhaustion from old `complete` rows.
- source: Astra's 2b-repair-13b review (private/reviews/gen2-2b-repair-13b-astra-review-20261002.md), recorded in BUILD-STATE.md "Phase 4 release items"
- removal: Phase 4's import or restore of such a store is run and shows the counts and identities kept and no exhaustion inferred from an old `complete` row.

### DEBT-006 - real-data migration of old gateway records (Phase 4)
- kind: obligation
- status: open
- owner: phase 4
- what: The real-data migration of old gateway records (`gateway/research_gateway/registry/migrate.py`) runs only at a release the operator approves, on disposable databases until then, and is complete only at zero unconverted records.
- source: operator ruling 2026-09-30, "OPERATOR RULINGS on the Phase 4 release items", (a) (REVIEW-LOG.md; BUILD-STATE.md "Phase 4 release items")
- removal: the migration has run at an operator-approved release and its completion check reports zero unconverted records.

### DEBT-007 - stopping and fencing every old gen-1 writer (Phase 4)
- kind: obligation
- status: open
- owner: phase 4
- what: Every old gen-1 writer (gateway, loaders, maintenance jobs) is stopped and fenced before that migration, and none is ever restarted against the converted database: Astra showed that an old writer running after conversion re-loosens restrictions. The procedure is the operator's to decide when Phase 4 arrives.
- source: operator ruling 2026-09-30, "OPERATOR RULINGS on the Phase 4 release items", (b) (REVIEW-LOG.md; BUILD-STATE.md "Phase 4 release items")
- removal: the operator has decided the procedure, every old writer is stopped and fenced before the migration, and none is restarted against the converted database.

### DEBT-008 - gen-1's unrecoverable non-lead restrictions (Phase 4)
- kind: obligation
- status: open
- owner: phase 4
- what: The affected regenerable cache rows (gen-1 recorded no non-lead member restrictions) are purged at cutover and refetched with current writers. They are not carried forward as if preserved.
- source: operator ruling 2026-09-30, "OPERATOR RULINGS on the Phase 4 release items", (c) (REVIEW-LOG.md; BUILD-STATE.md "Phase 4 release items")
- removal: the affected rows are purged at cutover and refetched, and none is carried forward.

### DEBT-009 - database privilege separation for gateway serving (Phase 4)
- kind: obligation
- status: open
- owner: phase 4
- what: The serving principal can read stored records only through `gateway/research_gateway/registry/schema.sql::servable_records`, never the base table; harvest, migration and writers have separate privileges. Until then the source-level check in `gateway/tests/test_record_gate.py` is not runtime access control.
- source: Astra's 2b-repair-5 review (private/reviews/gen2-2b-repair-5-astra-review-20260930.md), recorded in BUILD-STATE.md "Phase 4 release items"
- removal: Phase 4 deployment and cutover qualification include a refused direct-table read and a successful view read by the serving principal.

### DEBT-010 - live provider canary qualification (Phase 4)
- kind: obligation
- status: open
- owner: phase 4
- what: Phase 4 verifies each provider's end and continuation behaviour live and checks for provider drift. This does not replace the provider-grounded end rules that 2b established.
- source: Astra's 2b-repair-6 review (private/reviews/gen2-2b-repair-6-astra-review-20261001.md), recorded in BUILD-STATE.md "Phase 4 release items"
- removal: Phase 4's live canary has qualified every lane's end and continuation behaviour and checked it for drift.

### DEBT-011 - gateway capability revision lifetime (Phase 3)
- kind: obligation
- status: open
- owner: phase 3
- what: The gateway's capability-revision counter lives in process memory. A restart within the same second, or two gateway processes, can reproduce stale current status; within one gateway lifetime the ordering is sound (2b-repair-3 to -5). Ordering must survive a restart and more than one process.
- source: Astra's 2b-repair-3 review (private/reviews/gen2-2b-repair-3-astra-review-20260930.md), assigned to Phase 3's gateway lifecycle work (REVIEW-LOG.md 2026-09-30); carried into BUILD-STATE.md by Gate D #1 finding 6
- removal: Phase 3's gateway lifecycle work makes revision ordering survive a restart and several processes, and its review runs a restart and a second process against it.

### DEBT-012 - gateway adapter compatibility (Phase 3)
- kind: obligation
- status: open
- owner: phase 3
- what: Move the OpenAIRE adapter off the deprecated `/graph/v1/researchProducts` endpoint version, and migrate or qualify Kaggle's listing (its official client now uses `POST /v1/datasets.DatasetApiService/ListDatasets`; the adapter uses the legacy `GET /api/v1/datasets/list`). Done before Phase 4's live canary qualifies those lanes.
- source: operator rulings 2026-10-01 on the 2b review chain (REVIEW-LOG.md; BUILD-STATE.md "Phase 3 items")
- removal: both adapters are off the deprecated and legacy endpoints, or qualified against them, before Phase 3 closes.

### DEBT-013 - catalogue partial-result contract (Phase 3)
- kind: obligation
- status: open
- owner: phase 3
- what: The BLS, FRED, Census and BEA catalogues keep their readable entries and report the dropped ones, with an explicit entry, drop and continuation contract, instead of failing the whole answer closed.
- source: operator ruling 2026-10-01, commissioned for Phase 3 (REVIEW-LOG.md; BUILD-STATE.md "Phase 3 items")
- removal: the four catalogues implement that contract, tested, before Phase 3 closes.

### DEBT-014 - the importer's inventory of unexamined files (Phase 4)
- kind: obligation
- status: open
- owner: phase 4
- what: The dry-run importer's report lists only the files it tried to read (`sources`). An extra state file, a topic log that is not JSONL, or an unknown topic file under the gen-1 root is invisible to it (Astra's 0b-repair re-review put all three in a synthetic root). The report must list every entry under the gen-1 root that it never examined, each with a reason, from a no-follow metadata walk from the root descriptor with its scope stated; the walk parses and imports nothing. This inventory must exist BEFORE any dry-run report is used as completeness or reconciliation evidence for Phase 4 migration planning: until it exists a report is not evidence of whole-tree completeness, and the accepted 40-record inventory fixture covers only its own input families (`gen2/store/README.md`). A deadline at Phase 4's close alone would be too late, because the planning that relies on the report comes first. No importer change is required before that use.
- source: Astra's 0b-repair re-review, ruling on coder question 3 (private/reviews/gen2-0b-repair-astra-review-20260925.md), accepted into `gen2/store/README.md` and carried by Gate D #1; recorded by Astra's 2q-a review F3 (private/reviews/gen2-2q-a-astra-review-20261003.md)
- removal: The importer's report carries that inventory, tested against a synthetic root holding an extra state file, a non-JSONL topic log and an unknown topic file, and it exists before the first use of a dry-run report as migration-planning evidence; Phase 4 does not close without it.

### DEBT-015 - the cadence usage estimator (Phase 3)
- kind: obligation
- status: open
- owner: phase 3
- what: Given a topic profile and a cadence, estimate the API cost and the subscription-plan share (for example, the percent of a weekly window) that the cadence brings. It is calibrated from the Phase 2+ usage records (task 2e1 captures them per invocation and attempt; under operator ruling S2-4, 2026-10-27, the per-provider subscription-window snapshot reader is deferred to Phase 3 with this entry: tokens, model, provider-reported cost when there is one, wall time, correlated gateway calls and credits, kind, topic and cadence), by fitting tokens per percent-of-window from quiet-account windows, and it reports RANGES with the calibration's uncertainty, never a bare point; an unreported value is `unknown`, not zero (2e1 PR 4b-i, `gen2/supervisor/rejection.py`: a token count of 0 in the pinned runner's `code: turn.completed` event is recorded `unknown`, since it cannot be told from the runner's own missing-field projection; cost and gateway credits stay `unknown`; the raw event refs are retained). A provider's subscription window is account-wide, shared by everything that uses the account, so the before and after readings 2e1 stores are context and never per-run attribution: the estimator may use them only through the quiet-account calibration and must not present a per-run (or per-agent) share read from them. One Phase 2 run cannot calibrate it, which is why it waits for Phase 3.
- source: operator request 2026-09-29, "OPERATOR REQUEST: per-run usage metrics sufficient to estimate cadence cost (API and subscription share)" (REVIEW-LOG.md; BUILD-STATE.md "Carried to Phase 3 - usage estimator"); recorded by Astra's 2q-a review F3 (private/reviews/gen2-2q-a-astra-review-20261003.md)
- removal: Phase 3 delivers the estimator with its calibration method, reporting ranges and the uncertainty of the fit, and with account-wide readings never attributed to a run; the Phase 3 review confirms it before Phase 3 closes.

### DEBT-016 - 2q-a non-blocking review findings (2q)
- kind: obligation
- status: closed
- owner: task 2q
- what: Non-blocking findings from Astra's 2q-a-repair-4 review, classified under the charter's "Review throughput" rule (operator 2026-10-05). The operator accepts these entries in advance through that rule. They are:
  - (1) the loader fingerprint omits the definition-time effects of other definitions in the loader module (defaults and class bodies), so qualify the fingerprint claim and guard or document the bound;
  - (2) the transformation composition `property(classmethod(...))` is not recognised;
  - (3) `test_the_probe_files_are_astras` checks names and counts, not source identity;
  - (4) `test_a_masking_member_is_data_for_every_name_and_not_only_hash` claims slots and data but exercises only a property and a method;
  - (5) the loader tests' closure claim overstates their listed edits;
  - (6) the "tracer-only failure" disclosure is wrong, because both supervisor tests skip in plain and traced runs;
  - (7) the completion record detects accidental incomplete execution, not deliberate same-process forgery (trust model B), so state that boundary in the docs.
- source: private/reviews/gen2-2q-a-repair-4-astra-review-20261005.md (Gate C, F2, F3, completion validity, and "Follow-up 2026-10-05")
- removal: a 2q tooling and documentation slice corrects the claims and guards or documents each bounded limitation, and its review confirms it before 2q closes.
- closed by: task 2q-t1 (`32489d9`), whose removal conditions Astra confirmed in private/reviews/gen2-2q-t1-astra-review-20261006.md ("2q-t1 is ACCEPTED; DEBT-016, DEBT-017 and DEBT-018 are closable"), 2026-10-06

### DEBT-017 - 2q-a slice A non-blocking review findings (2q)
- kind: obligation
- status: closed
- owner: task 2q
- what: Non-blocking findings from Astra's 2q-a-repair-6 and 6b reviews, accepted in advance under the charter's "Review throughput" rule:
  - (1) the parenthesised annotated target `(x): int` is falsely refused as `SRC-FORM-UNRECOGNISED`; it fails closed;
  - (2) the scope-pairing validation is a consistency check, not proof against every wrong pairing, so narrow the "proved both ways" wording and keep the control for equal identifiers with different flags;
  - (3) the 6b corpus evidence wording ("about 6,700" against 5,993 logged files; filtered fuzz cases);
  - (4) scope correspondence is validated only for CPython 3.12.3, and must be revalidated at any interpreter upgrade.
- source: private/reviews/gen2-2q-a-repair-6-astra-review-20261005.md and private/reviews/gen2-2q-a-repair-6b-astra-review-20261005.md (non-blocking lists)
- removal: a 2q tooling and documentation slice corrects (1) to (3), and (4) is carried into the interpreter-upgrade task's acceptance criteria; its review confirms this before 2q closes.
- closed by: task 2q-t1 (`32489d9`), whose removal conditions Astra confirmed in private/reviews/gen2-2q-t1-astra-review-20261006.md ("2q-t1 is ACCEPTED; DEBT-016, DEBT-017 and DEBT-018 are closable"), 2026-10-06

### DEBT-019 - 2q-b1 non-blocking review findings (2q)
- kind: obligation
- status: closed
- owner: task 2q
- what: Non-blocking findings from Astra's 2q-b1 review, accepted in advance under the charter's "Review throughput" rule:
  - (NB-1) `gateway/tests/test_core_foundations.py` hard-codes `correlation` in `DECLARED`, so deleting `code: LaneClient.correlation()` leaves the interface tests green; derive the declared methods from the protocol and add a method-omission mutant with a control;
  - (NB-2) the moved exceptions' `__module__` is now `research_gateway.core.payload`, so new pickles of these classes don't load on the old tree; there is no production pickle consumer, but document the compatibility bound;
  - (NB-3) the consumed ledger prose has small inaccuracies (`MeteredClient` should be `LaneClient`; ML-0005's reach path; ML-0014's "unchanged"), and the error-path driver repeats the stale protocol name.
- source: private/reviews/gen2-2q-b1-astra-review-20261006.md (NB-1 to NB-3)
- removal: a 2q slice makes these corrections, and its review confirms them before 2q closes.
- closed by: task 2q-t2 (`642a0ef`), whose removal conditions Astra confirmed in private/reviews/gen2-2q-t2-astra-review-20261007.md ("2q-t2 is ACCEPTED; DEBT-019, DEBT-021 and DEBT-022 are closable"), 2026-10-07

### DEBT-020 - 2q-b2 non-blocking review findings (2q)
- kind: obligation
- status: closed
- owner: task 2q
- what: Non-blocking findings from Astra's 2q-b2 review, accepted in advance under the charter's "Review throughput" rule:
  - (1) the 2q-b2 evidence summaries are stale (the comparison summary's counts; `healthy` missing from the coverage; `StatusCore` has 11 members, not 10), so regenerate them from the archived data with input hashes;
  - (2) the Router differential's masks can erase semantic differences (all long numerals and broad hash and id patterns; `invocation_status` omitted), so use field-aware normalisation that preserves identity relationships, add a negative control showing a semantic change is detected, and describe results as equality under the stated normalisation; this is owned by the next Router slice;
  - (3) don't widen the collaborator pattern's enforcement claims: the name-set checks don't enforce full Protocol conformance or nested `Rows`/`Schemas`, and `_snapshot` is writable. State those limits, keep the consumer-owned minimal interfaces, keep every write going through `_guarded` with `BEGIN IMMEDIATE` and the post-lock clock read, and don't widen `_snapshot` use.
- source: private/reviews/gen2-2q-b2-astra-review-20261006.md (non-blocking findings 1 to 3)
- removal: (2) in the next Router slice; (1) and (3) in the Router follow-on slices, with documentation reconciled; the review confirms them before 2q closes.
- closed by: task 2q-t3 (`a3d1b34`..`8f8e8d2`), confirmed by Astra in private/reviews/gen2-2q-t3-astra-review-20261007.md ("2q-t3 is ACCEPTED", landing confirmation 2026-10-08 on the combined run at `623576e`), 2026-10-08

### DEBT-021 - 2q-t1 non-blocking review finding (2q)
- kind: obligation
- status: closed
- owner: task 2q
- what: SOURCE-CONTRACT's "What the ban does not see" paragraph still gives `__builtins__["eval"]` as an unseen example, but the 2q-t1 name ban now refuses it; replace the example and keep the real string-reflection boundary. Accepted in advance under the charter's "Review throughput" rule.
- source: private/reviews/gen2-2q-t1-astra-review-20261006.md (non-blocking item 1)
- removal: the example agrees with the demonstrated refusal, confirmed by the next 2q review.
- closed by: task 2q-t2 (`642a0ef`), whose removal conditions Astra confirmed in private/reviews/gen2-2q-t2-astra-review-20261007.md ("2q-t2 is ACCEPTED; DEBT-019, DEBT-021 and DEBT-022 are closable"), 2026-10-07

### DEBT-022 - 2q-b4 non-blocking review findings (2q)
- kind: obligation
- status: closed
- owner: task 2q
- what: Non-blocking findings from Astra's 2q-b4 review, accepted in advance under the charter's "Review throughput" rule:
  - (NB-1) the decoder dispatch now checks `_SCALARS` before `_NORMALIZERS`, so a hypothetical `token` normalizer would no longer take precedence; production registers only `year` and `number`. Restore the original precedence with a regression case, or document the supported extension policy;
  - (NB-2) the 2q-b4 handoff says 51 re-anchored mutants where the true count is 50;
  - (NB-3) the name of control `test_control_a_list_of_members_and_a_keyed_container_that_are_readable_hold_what_was_sent` overstates its assertion, which checks cardinality only.
- source: private/reviews/gen2-2q-b4-astra-review-20261006.md (NB-1 to NB-3)
- removal: a 2q slice makes these corrections, and its review confirms them before 2q closes.
- closed by: task 2q-t2 (`642a0ef`), whose removal conditions Astra confirmed in private/reviews/gen2-2q-t2-astra-review-20261007.md ("2q-t2 is ACCEPTED; DEBT-019, DEBT-021 and DEBT-022 are closable"), 2026-10-07

### DEBT-023 - 2q-b3b non-blocking review findings (2q)
- kind: obligation
- status: closed
- owner: task 2q
- what: Non-blocking findings from Astra's 2q-b3b review, accepted in advance under the charter's "Review throughput" rule:
  - (1) 352 replay scenarios per change remain UNRESOLVED (real job-process identity in `start_fingerprint`, plus 3 concurrency or replacement-process races), so they are outside the replay verdict; the remaining Router work, especially Lifecycle and Scheduling, must supply deterministic process and concurrency fixtures at the seams or separately accepted contract-level evidence;
  - (2) the reversed capability-fact order and global-hold order are undetected for lack of stable multi-row fixtures, so add fixtures with at least two distinguishable rows and show that each reversal is detected;
  - (3) replay summaries should count readable row snapshots separately from closed-store markers.
  - Progress 2026-10-08: items (2) and (3) are done by task 2q-t3 and accepted by Astra. Item (1), the 352 unresolved scenarios, stays open.
- source: private/reviews/gen2-2q-b3b-astra-review-20261007.md (non-blocking list)
- removal: the remaining 2q Router and replay slices meet each item, and the review confirms them before 2q closes.
- closed by: item 1 by task 2q-t4b (`5ef2130`, `e9d090e`, `5de8d7f`; Astra private/reviews/gen2-2q-t4b-astra-review-20261009.md: "2q-t4b is ACCEPTED. DEBT-023 item 1 is closable with the explicit dispositions", with 7 named unresolved scenarios bounded by contract evidence); items 2 and 3 by task 2q-t3 (Astra, 2026-10-08), 2026-10-09

### DEBT-024 - 2q-b5 non-blocking documentation finding (2q)
- kind: obligation
- status: closed
- owner: task 2q
- what: Astra's 2q-b5 NB2, still open after 2q-e1: the `_response.py` module introduction says `base.py` imports both `_transport.py` and `_links.py` when it imports only the transport, and `base.py`'s retained step 5 still describes returning parsed JSON although `Response` is sealed and decoding is explicit. These are prose corrections only, accepted in advance under the charter's "Review throughput" rule.
- source: private/reviews/gen2-2q-b5-astra-review-20261006.md (NB2); private/reviews/gen2-2q-e1-astra-review-20261007.md (non-blocking list)
- removal: the descriptions match the imports and the sealed-response API, confirmed by the next 2q review.
- closed by: task 2q-t3 (`a3d1b34`..`8f8e8d2`), confirmed by Astra in private/reviews/gen2-2q-t3-astra-review-20261007.md ("2q-t3 is ACCEPTED", landing confirmation 2026-10-08 on the combined run at `623576e`), 2026-10-08

### DEBT-025 - 2q-b6 non-blocking review findings (2q)
- kind: obligation
- status: closed
- owner: task 2q
- what: Non-blocking findings from Astra's 2q-b6 review, accepted in advance under the charter's "Review throughput" rule:
  - (NB1) serial mutation-harness contamination: `history: tools/gen2_mutations.py --only 2QB6 --jobs 1` (at `7e7d902ffe7eb37714e55655c78a0f99ebc6a45d`) reports 5 of 6 killed, because `history: _run_file_mutation` leaves replaced modules loaded between serial cases, so a later control reads a deleted temporary file. It reproduces on the earlier base, and the parallel runs used for landing are unaffected;
  - (NB2) the `Rows` protocol docstring in `gen2/router/lifecycle.py` says its use is inside the core's transaction, but `invocation_status` selects outside one, as it did before.

  The carried 352-scenario replay coverage and the ordering fixtures are already DEBT-023.
- source: private/reviews/gen2-2q-b6-astra-review-20261007.md (non-blocking list)
- removal: the harness unloads replaced modules between serial cases, with a regression test, and the docstring distinguishes reads from writes; the next 2q review confirms both.
- closed by: task 2q-t3 (`a3d1b34`..`8f8e8d2`), confirmed by Astra in private/reviews/gen2-2q-t3-astra-review-20261007.md ("2q-t3 is ACCEPTED", landing confirmation 2026-10-08 on the combined run at `623576e`), 2026-10-08

### DEBT-026 - 2q-b8/2q-b9 documentation follow-through (2q)
- kind: obligation
- status: closed
- owner: task 2q
- what: Non-blocking follow-through from Astra's 2q-b8 and 2q-b9 re-review, accepted in advance under the charter's "Review throughput" rule:
  - (1) `docs/gen2/BOUNDARIES.md` (around line 14) and the 2q-b9 evidence README (private evidence, outside the repo) still credit the `--inline` checker with checking the declared plumbing; mark those claims superseded and advisory, citing the re-review and the charter's "Refactor evidence standard";
  - (2) close out the remaining documentation: the historical mixin prose; the 2q-b8 README's replacement-rollback overstatement; the 2q-b9 branch and mutant accounting (106/108 branches; the unique-mutant count).

  The 352 unresolved replay scenarios are already DEBT-023 item 1.
- source: private/reviews/gen2-2q-b8-b9-astra-rereview-20261008.md (non-blocking follow-through)
- removal: the corrections land and the next 2q review confirms them before 2q closes.
- closed by: task 2q-t5 (`96d9541`, Sol), confirmed by Astra in private/reviews/gen2-2q-t5-astra-review-20261009.md ("2q-t5 is ACCEPTED; DEBT-026, DEBT-027 and DEBT-028 are closable"), 2026-10-09

### DEBT-027 - 2q-b10/2q-r1 non-blocking review findings (2q)
- kind: obligation
- status: closed
- owner: task 2q
- what: Non-blocking findings from Astra's 2q-b10 and 2q-r1 review, accepted in advance under the charter's "Review throughput" rule:
  - (NB2) an intermittent `history: test_mutation_verdict` (at `7e7d902ffe7eb37714e55655c78a0f99ebc6a45d`) failure with lost diagnostics: `history: SerialRunTest.serial()` discards the child's stderr, and `history: verdicts()` asserts stdout before showing the return code. Keep the command, exit code, stdout and stderr on failure, and fix any cause that reproduces;
  - (NB3) `docs/gen2/ENVIRONMENT.md` still says the venv import check names only rfc8785/jsonschema, and its blanket transitive-dependency claim is too strong. Describe the actual import check and the separately verified dependency closure. The BOUNDARIES replay paragraph should separate the historical 352-scenario limit from the current 6 unresolved scenarios and the seam coverage that hasn't been reviewed;
  - (NB4) `tools/gen2_refactoring_detect.py` exits 1 (the count-mismatch status) on an invalid revision, where it documents exit 2. Align the error categories without changing how expectations are enforced.

  NB1 is DEBT-023 item 1.
- source: private/reviews/gen2-2q-b10-astra-review-20261008.md (non-blocking list)
- removal: a 2q tooling and documentation slice makes the corrections, and its review confirms them before 2q closes.
- closed by: task 2q-t5 (`96d9541`, Sol), confirmed by Astra in private/reviews/gen2-2q-t5-astra-review-20261009.md ("2q-t5 is ACCEPTED; DEBT-026, DEBT-027 and DEBT-028 are closable"), 2026-10-09

### DEBT-028 - readiness test flaky under load (2q)
- kind: obligation
- status: closed
- owner: task 2q
- what: `gen2/tests/test_children.py::ReadinessTest.test_a_child_that_died_before_saying_it_fails_the_test_with_its_exit_status_and_stderr` failed once in the 2q-b11 landing run under machine load. A child that exited with status 3 ("database is locked") was classified as "still running when stopped, waited 0.0s" rather than "it had exited". It passes 10 out of 10 runs alone, and the code hasn't changed since `dd3b920`. Update 2026-10-09: the cause, from reading `gen2/tests/children.py::started`, is a race. After the child's stdout reaches EOF, `code: child.poll()` is called at once, and an exiting child can still be unreaped, so it's classified as "still running when stopped" and killed. Its scripted stderr ("database is locked") isn't a real database. Two of four full runs at 2q-b11's pin failed this way; the two reproduction runs on the 24-vCPU VM and one at 2q-b10 passed. The fix is to wait (bounded) for the child's exit after EOF before classifying. Make the classification deterministic: check exit status before the deadline verdict, or use an injectable clock. Add a regression that forces the race.
- source: the orchestrator 2q-b11 landing run of 2026-10-08, attempt 1 (private/evidence/2q-b11/orchestrator-attempt1/)
- removal: a deterministic classification with a forced-race regression, confirmed by a 2q review before 2q closes.
- closed by: task 2q-t5 (`96d9541`, Sol), confirmed by Astra in private/reviews/gen2-2q-t5-astra-review-20261009.md ("2q-t5 is ACCEPTED; DEBT-026, DEBT-027 and DEBT-028 are closable"), 2026-10-09

### DEBT-029 - 2q-t4b non-blocking review findings (phase 2)
- kind: obligation
- status: open
- owner: phase 2
- what: Non-blocking findings from Astra's 2q-t4b review, accepted in advance under the charter's "Review throughput" rule:
  - (NB1) the 2q-t4b evidence wording: the Router-call total should read 15,349 and 15,344; opt-out zero counts describe inactive accounting; counted first looks are distinct from positive-duration waits; the four supplemental negative-control inputs should point at the reviewer's retained archive;
  - (NB2) two replay-seam test titles promise more than their assertions (the stock-child poll check; ended-job "no second wait"), so narrow them or add the assertions.

  These are owned by phase 2 rather than task 2q so that 2q can close; they're documentation and test titles only.
- source: private/reviews/gen2-2q-t4b-astra-review-20261009.md (non-blocking findings)
- removal: the corrections land in a phase 2 maintenance slice, and its review confirms them before phase 2 closes.

### DEBT-030 - Gate D #5 F1: keep 2c arithmetic out of the Router (2c)
- kind: obligation
- status: closed
- owner: task 2c
- what: Gate D #5 F1 (Medium, non-blocking). `gen2/router/service.py` is 1,381 of 1,500 lines, `_validate_commit` is 45/65 and the Router package is 4,244 lines. 2c must put the new arithmetic in the accounting component (`gen2/accounting`, with typed operands and results and the imports BOUNDARIES allows), and keep commit authorisation and transactions in the Router. If 2c does need more Router validation, review that responsibility and its size in the slice concerned. No speculative extraction before 2c.
- source: private/reviews/gen2-gate-d-5-astra-review.md (F1)
- removal: 2c demonstrates that separation and stays within the ratchet and file limits, confirmed by the 2c reviews.
- closed by: 2026-10-10. The removal condition was met across task 2c: the four accounting modules own all of 2c's arithmetic, and the Router keeps only snapshot reads and governed admission. `service.py` is 1,411 of 1,500 lines, and the ratchet, boundary and size checks are green (private/reviews/gen2-2c-4a3-astra-review-20261010.md, task-2c close-out).

### DEBT-031 - Gate D #5 F2: summaries and b11 follow-ups (phase 2)
- kind: obligation
- status: open
- owner: phase 2
- what: Gate D #5 F2 (Low, non-blocking):
  - reconcile current summaries: BOUNDARIES still calls the 2q-t4b review pending and the DEBT-023 seam disposition open, and the BUILD-STATE debt and metrics summary is stale (15 entries, SOURCE-CONTRACT v1);
  - carry or dispose of 2q-b11's NB1 (the signature and binding review reminder, to go in the next extraction brief) and NB2 (the test-module introduction overstates the interim tests' write-order coverage).
- source: private/reviews/gen2-gate-d-5-astra-review.md (F2)
  - Gate D #6 F3 (2026-10-10, private/reviews/gen2-gate-d-6-astra-review.md): BOUNDARIES still calls the 2q-t4b review pending and DEBT-023 open, and several intermediate 2c paragraphs read as current; the BUILD-STATE debt/SOURCE-CONTRACT summary is stale. The EXPORT-API Phase 2/3 split is updated in task 2d.
- removal: the summaries are reconciled and b11 NB1 and NB2 are disposed of in a phase 2 maintenance slice, alongside DEBT-029.

### DEBT-032 - 2c-4b N1: durable branch/window association before dossier assembly (task 2d)
- kind: obligation
- status: closed
- owner: task 2d
- what: the 2c-4b coverage and depth views take branch links and window pins as explicit snapshot operands. The store has no durable branch/window association, so a pure caller could invent links. This is acceptable for the pure views. Before authoritative dossier assembly uses branch coverage, the Router-owned assembly path must do the following:
  - obtain a durable, attributable branch/window association. It doesn't have to be a new table; any admitted, auditable record will do;
  - validate the topic, the branch identity and the referenced window;
  - read window revisions from the durable invocation and contract records;
  - keep the result unknown when provenance is missing or unverified.

  Task 2e2 produces the workflow records and emits them through the governed admission path.
- source: private/reviews/gen2-2c-4b-astra-review-20261009.md (N1)
- removal: task 2d shows all three of these:
  - a recorded association yields the expected view;
  - forged, cross-topic or mismatched associations and pins are rejected or left unknown;
  - absent association evidence stays unknown.
- closed by: 2026-10-10, task 2d-2 (`de1ced0`). Astra's 2d-2 review (private/reviews/gen2-2d-2-astra-review-20261010.md) found all three removal conditions demonstrated: a recorded association gives the expected view; forged, cross-topic and mismatched associations and pins are refused or stay unknown; absent provenance stays unknown. Task 2e2 still produces the records through this path.

### DEBT-033 - 2c-4a: durable obligation-assessment admission, retention and export assembly (task 2d)
- kind: obligation
- status: open
- owner: task 2d
- what: there is no durable obligation-assessment inventory yet. 2c-4a maps explicit fixture operands. Task 2d must add the following:
  - durable admission that enforces the approved contract's exact `confidence_scheme` binding (scheme id, version and label);
  - retention of attribution, evidence, pins, predecessors and every deferral;
  - snapshots of the approved revision;
  - bundle assembly that consumes those records through the authorized export path.

  Counts, rule status and registry prose must never stand in for these judgments.
  The reconciliation code and tests are retained at 4a052892. The code returns with its consumer, the task 2g export assembler.
- source: private/reviews/gen2-2c-4a1-astra-review-20261009.md (N1); docs/gen2/ACCOUNTING.md §2c-4
- removal: 2d admits real obligation-assessment records against the approved scheme, refuses off-scheme labels, keeps unknown confidence explicit with its reason, and assembles them through the authorized export path.

### DEBT-034 - 2c-4a: attributable obligation-assessment production (task 2e2)
- kind: obligation
- status: open
- owner: task 2e2
- what: the real workflow must produce attributable obligation-assessment judgments (disposition plus a confidence label under the plan's approved scheme, or unknown with a reason) through the governed admission path from DEBT-033.
- source: private/reviews/gen2-2c-4a1-astra-review-20261009.md (N1)
- removal: the 2e2 workflow produces and exercises these records end to end through 2d's admission and export path.

### DEBT-035 - Gate D #6 F1: durable and export representation of the rich stopping result (task 2d)
- kind: obligation
- status: open
- owner: task 2d
- what: `gen2/accounting/stopping.py` keeps a lot of detail for each stopping result: contexts, invocation scope, window pins, G-1 standing, reasons, certain-answer bounds, sentinel identities and gate evidence. `export-bundle/2` reuses `/1`'s `stopping_dossier`, which has only scalar `observed_count`s, numeric thresholds and gate identity/status. It also bans any unknown operand in a satisfied rule. Before the dossier or export is used authoritatively, 2d must define and test a mapping, or an additive representation, that keeps the evaluation context, scope, raw uncertainty, lower/upper bounds and evidence provenance. A satisfied bound must never turn an indeterminate window into completed evidence. The serializer must not erase the record behind a bound or silently weaken `/1`.
- source: private/reviews/gen2-gate-d-6-astra-review.md (F1)
- removal: a persisted dossier → approved bundle path handles three cases: a rule satisfied while some windows are still indeterminate; a conservative unknown; and a stale result. **Amended 2026-10-24 (operator, Gate S #1 plan D7):** the persistence leg stays with task 2d (6b1); the export leg moves to DEBT-040 (task 2g).

### DEBT-036 - Gate D #6 F2: Router headroom and inventory reads under the writer lock (task 2d)
- kind: obligation
- status: open
- owner: task 2d
- what: `service.py` has 89 lines of headroom left and a fan-out of 16. `read_inventory()` reads whole tables inside `_snapshot()`, which is `BEGIN IMMEDIATE`, and `candidate_units()` does its arithmetic inside that transaction. 2d assembly must keep new responsibilities out of the Router core and capture one coherent authoritative input snapshot. It must do the dossier and bundle computation outside the writer transaction, then revalidate the revision and hash at commit. That follows the short-transaction export contract. Assess the snapshot read at the intended workload. Don't add speculative caching, a second store or a query framework.
- source: private/reviews/gen2-gate-d-6-astra-review.md (F2)
- removal: the 2d assembly path demonstrates these boundaries and stays inside the file and metrics limits.

### DEBT-037 - tier-0 checker left disabled by operator choice; must not be forgotten (phase 3)
- kind: obligation
- status: open
- owner: phase 3
- what: Trevor, 2026-10-10: "Keep it off for now, but I don't want to get it up and running and months later come back and say it was left off."
  - The optional tier-0 claim checker (V-7) stays disabled in Phase 2. It screens and alarms only, and never promotes.
  - While it is off, the engine must record it as an explicit capability fact, `tier-0 disabled`, and show that in status. Its absence must never read as a pass.
  - Turning it on needs two things: a selected and qualified checker, and an operator-approved policy for regression and sampling audits.
- source: operator ruling 2026-10-10 (this conversation); docs/gen2/DOSSIER.md "Operator decisions"
- removal: the operator has approved a qualified tier-0 checker and its audit policy, and the checker is enabled through the normal approval path. Alternatively, the operator explicitly records a decision to leave it off permanently.

### DEBT-038 - 2d-3a R3-1: apostrophe-joined lexemes hide negation and unit edits from the near-match gate (task 2d)
- kind: obligation
- status: closed
- owner: task 2d
- what: Astra's round-3 review of 2d-3a found that the quote matcher treats an apostrophe-joined sequence as one lexeme, so negations and units inside it are not recognised.
  - Example: `say'not'now` vs `say'now`. A move of `mg` within `alpha'mg'omega'delta` is missed the same way.
  - These cases get a near-match diagnostic instead of a plain mismatch.
  - The quote is still quarantined, so it never passes. Only the diagnostic label is wrong.
  - Astra's boundary matrix had 30 failures out of 120. All of them involve straight or curly apostrophes.
  - The operator accepted this as tracked debt at the round cap (Trevor, 2026-10-11: "Your rec is fine").
- source: private/reviews/gen2-2d-3a-r3-astra-review-20261010.md (R3-1); operator decision 2026-10-11
- removal: 2d-3b treats apostrophes as letter boundaries when it recognises negations and units, and adds the following before the matcher is wired into the governed path:
  - literals for insertion, deletion, replacement and movement of a negation, and for movement of a unit;
  - a generated boundary law that includes apostrophe wrappers;
  - a paired guard and control.
- closed by: 2026-10-11. Task 2d-3b part 1 is `f722a39`; its endpoint repair is `dba8f35` (`quote-protection/5`). Astra's round-2 review (private/reviews/gen2-2d-3b1-r2-astra-review-20261011.md) passed the apostrophe literals, the boundary laws, the paired guard and control, and the boundary probes (120 of 120) and endpoint probes (480 of 480).

  Astra's boundary probe and boundary property scripts (private/evidence/astra-2d-3a-r3/) must pass.

### DEBT-039 - Load-sensitive gateway-client timing tests can fail a landing baseline (task 2d)
- kind: obligation
- status: closed
- closed by: task debt-039 (`b9ec00d`), accepted by Astra 2026-10-19 (ROOT-CAUSE: controlled/virtual time in the gateway deadline tests; loaded landing gen2-check + gen2-gateway green), in private/reviews/gen2-debt-039-astra-review-20261019.md
- owner: task 2d
- what: `gen2/tests/test_gateway_routes.py` `DirectHttpOnly.test_a_redirect_is_never_followed_whatever_the_status_and_wherever_it_points` gives `GatewayClient` a 0.2-second deadline and asserts the timeout or transport-failure classification.
  - On 2026-10-14 the landing at `0cfb573` ran its full unit suite green (3,947 tests). Then the mutation harness's child-tree baseline failed on exactly this test while other heavy work was running, so `gen2-check` exited 2 before any mutant ran.
  - Five standalone reruns in the same clone passed.
  - The commit didn't touch the gateway client or its tests.
  - A gate that can fail on machine load costs a full landing cycle and hides real signal.
  - Fix at the root: make the deadline-dependent assertions independent of scheduler load, for example by injecting the clock, `time-machine`-style, as the charter's refactor evidence standard allows. Don't just raise the timeout. Audit the other deadline-based gateway-client and route tests for the same pattern.
- source: orchestrator landing 2026-10-14, `private/evidence/2d-4b3e2-part2/orchestrator/gen2-check.log`
- recurrence 2026-10-19: the landing at `04c7af7` (span-cap repair-1) failed the mutation baseline on the same test after a green `gen2-test` (4,256) and trigger-order; rerun queued. This is the second landing cycle lost; schedule the root fix before part 4 (`private/evidence/2d-4c-cap-repair-1/orchestrator/gen2-check.attempt1.log`).
- removal: the timing-dependent client and route tests pass deterministically under load, shown by a loaded rerun of the mutation baseline, and no deadline assertion depends on wall-clock scheduling.

### DEBT-040 - approved-revision /2 bundle assembly (slice 8, moved after 2f)
- kind: obligation
- status: open
- owner: task 2g
- what: Assemble the export-bundle/2 for an approved dossier revision from the persisted rich dossier artifact (6b1) and the required histories, through the one export path (EXPORT-API, F7). It covers:
  - licence binding and exact revision/hash binding;
  - the explicit rich member in export-bundle/2 that D2 (2026-10-23, A) names, with `/1` unchanged;
  - the DEBT-033 assembly leg (obligation assessments consumed through the authorized export path);
  - the DEBT-035 export leg (a satisfied bound with indeterminate windows, a conservative unknown and a stale result all survive the bundle).

  Mutable research state is never re-queried after approval to build a different bundle.
  The reconciliation and coverage/depth view code and tests are retained at 4a052892. The code returns with its consumer, the task 2g export assembler.
- source: operator ruling 2026-10-24 (Gate S #1 Phase 2 reorder; plan D7, D8); plan-audit F7; DOSSIER slice map 8; D2 (2026-10-23); DEBT-033, DEBT-035
- removal: 2g lands the assembler with the three DEBT-035 cases and the DEBT-033 consumption demonstrated against a persisted dossier, and its review confirms. Then DEBT-033 and DEBT-035 can close.

### DEBT-041 - one JSONL/file connector with complete delivery guarantees (slice 9, after 2f)
- kind: obligation
- status: open
- owner: task 2g
- what: One reference file/JSONL connector (EXPORT-API §6.2; INVARIANTS P-2, P-5, P-7) with:
  - ordered delivery by (generation, options revision);
  - equal-pair replay and stale-pair refusal;
  - tombstones and truthful written counts;
  - `outcome_unknown` reconciliation by resend;
  - pair atomicity on the destination.

  No connector framework; other connectors belong to Phase 3.
- source: operator ruling 2026-10-24; plan-audit F7; DOSSIER slice map 9
- removal: the connector's crash, replay, stale, tombstone and unknown-outcome fixtures pass, and the 2g review confirms. EXPORT-API's Phase 2/3 text is updated.

### DEBT-042 - durable feed facts (slice 10, after 2f)
- kind: obligation
- status: open
- owner: task 2g
- what: Durable per-feed facts (INVARIANTS P-6; §13 row "Surveillance feed liveness"):
  - due time and last successful observation;
  - cursor and coverage;
  - successful-empty, failed and never-ran told apart;
  - owner and retirement.

  Poll and reopen scheduling stay with 2e2 and Phase 3. Until this lands, currency is reported as unknown.
- source: operator ruling 2026-10-24; plan-audit F10; INVARIANTS §13
- removal: feed facts are admitted through the Router with the P-6 outcome classes distinguishable, and a dead or early-failed feed makes currency degraded with the named reason. The 2g review confirms before Phase 2 closes.

### DEBT-043 - freshness envelope and independent currency computation (slice 11, after 2f)
- kind: obligation
- status: open
- owner: task 2g
- what: Two things:
  - the local served-revision freshness envelope (P-3), computed from local reads only;
  - independent computation of completion, delivery and currency (P-4) from DEBT-040–042's records. A failed export never changes completion or currency.
- source: operator ruling 2026-10-24; plan-audit F10; INVARIANTS P-3, P-4
- removal: the envelope is produced from local state with newer-unapproved disclosure, the three facts are computed independently, and the 2g review confirms.

### DEBT-044 - method-fit review (Phase 3)
- kind: obligation
- status: open
- owner: phase 3
- what: The S5(b) method-fit review is deferred out of 2e2-minimum. Phase 2 runs without it, and nothing presents a run as method-fit reviewed.
- source: operator ruling S2-5/S2-6, 2026-10-27 (Gate S #2, private/reviews/gen2-gate-s2-fable-20261027.md §6.3/§6.5)
- removal: Phase 3 delivers the method-fit review in the S5 flow, and its review confirms it.

### DEBT-045 - signal-queue detectors beyond the two cheap deterministic ones (Phase 3)
- kind: obligation
- status: open
- owner: phase 3
- what: No signal detector and no automatic review cadence ships in 2e2-minimum (amended 2026-11-05, Gate S #6 row 4; it had been the two cheap deterministic detectors). The operator opens reviews with the landed `open_review` command. The whole S5(b) detector set and the automatic cadence are deferred.
- source: operator ruling S2-5/S2-6, 2026-10-27 (Gate S #2, private/reviews/gen2-gate-s2-fable-20261027.md §6.3/§6.5); amended by operator ruling Gate S #6 row 4, 2026-11-05 (private/reviews/gen2-gate-s6-two-week-plan-fable-20261105.md §6)
- removal: Phase 3 delivers the detectors and the automatic cadence with qualification evidence (roadmap R8, R13).

### DEBT-046 - facet audit (Phase 3)
- kind: obligation
- status: open
- owner: phase 3
- what: The S5(c) facet audit is deferred. It is not a conjunctive completion gate, so Phase 2 completion does not depend on it.
- source: operator ruling S2-5/S2-6, 2026-10-27 (Gate S #2, private/reviews/gen2-gate-s2-fable-20261027.md §6.3/§6.5)
- removal: Phase 3 delivers the facet audit and its review confirms it.

### DEBT-047 - protected exploration budget, bridge and reframing probes (Phase 3)
- kind: obligation
- status: open
- owner: phase 3
- what: The first half of S6 (protected exploration budget, bridge and reframing probes) is deferred as qualified automation.
- source: operator ruling S2-5/S2-6, 2026-10-27 (Gate S #2, private/reviews/gen2-gate-s2-fable-20261027.md §6.3/§6.5)
- removal: Phase 3 delivers them under the decision-layer qualification rules.

### DEBT-048 - operational-measurement set (Phase 3)
- kind: obligation
- status: open
- owner: phase 3
- what: The §4 operational-measurement set is deferred out of 2e2-minimum.
- source: operator ruling S2-5/S2-6, 2026-10-27 (Gate S #2, private/reviews/gen2-gate-s2-fable-20261027.md §6.3/§6.5)
- removal: Phase 3 delivers the measurement set, and its review confirms it.

### DEBT-049 - live S1–S3 intake and scoping conversation (Phase 3)
- kind: obligation
- status: open
- owner: phase 3
- what: INVARIANTS §13 originally placed the real intake conversation and scoping workflow (S1–S3 live) in Phase 2. Under S2-6 option A it moves to Phase 3. Phase 2 (2f) runs under an operator-authored contract, which the operator confirms through G-4's durable machinery.
- source: operator ruling S2-5/S2-6, 2026-10-27 (Gate S #2, private/reviews/gen2-gate-s2-fable-20261027.md §6.3/§6.5)
- removal: Phase 3 delivers live S1–S3 executors, and INVARIANTS §13 records the move (R2).

### DEBT-050 - reservations and auto-promotion draws are frozen until their Phase 3 consumers (Phase 3)
- kind: obligation
- status: open
- owner: phase 3
- what: The reservation and auto-promotion draw code (about 110 production lines, about 400 test lines, and DDL) has no Phase 2 production caller. It is frozen: no Phase 2 slice extends it. Phase 3's qualified-automation and decision-layer work either becomes its consumer or deletes it.
- source: operator ruling O-7, 2026-10-27 (Gate S full pass, private/reviews/gen2-gate-s-full-reconcile-fable-20261027.md §5)
- removal: a Phase 3 slice consumes it with a production caller, or deletes it; the Phase 3 Gate S confirms.

### DEBT-051 - reaccess, acquisitions and the gateway capture reader are frozen until 2e2-minimum (Phase 2)
- kind: obligation
- status: open
- owner: phase 2
- what: `gen2/router/reaccess.py`, `gen2/router/acquisitions.py`, `gen2/core/gateway_capture.py` and `gen2/router/service.py::Router.admit_reaccess` (built ahead; no production constructor passes `gateway_captures`) are frozen: no slice before 2e2-minimum extends them. 2e2-minimum either consumes each with a production caller or deletes it.
- source: operator ruling S3-5, 2026-10-31 (Gate S #3, private/reviews/gen2-gate-s3-fable-20261031.md §6/§9)
- removal: 2e2-minimum consumes or deletes each module, and its review confirms it.

### DEBT-052 - resuming a topic after unknown spending (Phase 2)
- kind: obligation
- status: open
- owner: phase 2
- what: an unknown end or stale result retains the whole original authorized upper bound U and permanently stops the trial. There is no settlement, downward adjustment or resumption route for these stops. A later slice designs any reconciliation that would let such a trial resume.
  T2 / 2e1 3a retains original U on uncertain intent or end, including U=0; append-only stops survive new Router/policy/run IDs. No reconciliation or resumption is implemented.
  T3 / 3b-i also retains original U after expired/released leases, terminal state, changed epoch or stale pins; no late evidence can lower it or resume the trial.
  Trevor's 2026-11-07/08 F5 ruling: with a confirmed end and current lease, pins and origin, unknown cost alone charges full original U and continues. Admission and final start still require S + U_next ≤ the configured ceiling (historically 10,000 cents under the prepaid-org plan). The 2026-11-13 subscription ruling replaces that organization; Gate S #9 proposes REQ U=6 for confirmed-ended attempts, seven attempts and ceiling 42, pending the operator's ceiling decision including DEBT-060. A retained U on unknown end is an accounting reservation, not a finite physical send cap; run stop, admission closure and present-operator intervention remain required. Unknown end and stale/uncertain result stops remain; no downward settlement is added.
- source: 2e1 design v2 B1 (Astra, private/reviews/gen2-2e1-design-review-astra-20261031.md); Gate S rule "cut automatic post-unknown resumption if it cannot be given a small explicit contract"; Trevor ruling 2026-11-07/08, Gate S #7b §2/§7.1 (private/reviews/gen2-gate-s7b-live-path-fable-20261107.md)
- removal: a reviewed slice adds an append-only, narrowly authorized reconciliation for stopped trials, or the operator rules that those trials never resume.

### DEBT-053 - operator remediation after a genuine provider credential rejection (Phase 2)
- kind: obligation
- status: open
- owner: phase 2
- what: after a genuine provider rejection, 2e1-minimum blocks productive dispatch for that deployment and provider route. A local usable probe, a generic hold clearance, a policy reactivation and an old qualification each leave the block in place. Every retained credential rejection, including natural expiry, keeps admission closed until a separately reviewed, rejection-bound remediation audit completes with approved manifest/credential/qualification pins. Productive use after the genuine negative-auth experiment (DEBT-004) needs that procedure too. For the subscription procedure, "replacement credentials" means a new login session, not another access-token export from the rejected session (operator ruling 2026-11-13). A healthy probe, export, new record alone or generic hold clearance never remediates. Without a rejection, routine export occurs only between ended attempts and preserves account/session identity and protected publication rules.
  After an accepted experiment result, the route stays blocked until the rejection-bound audit matches the exact replacement pins, including the qualification pin carried in each real origin.
- source: 2e1 design v2 B2 (Astra rounds 1–2, private/reviews/gen2-2e1-design-review-astra-20261031.md)
  T4a implements the route-wide retained-rejection predicate, including known-zero cost; reviewed remediation remains T4b and the pre-2f operator procedure.
- removal: a reviewed remediation procedure exists and passes before 2f's productive dispatch.

### DEBT-054 - the gateway client output cut and P9 transport, deferred past the 2f start (Phase 2)
- kind: obligation
- status: open
- owner: phase 2
- what: 2e1 PR 4a cuts the unconsumed `gen2/gateway_client/client.py::GatewayClient.search` outputs (delivery and top-level pages), gives records, telemetry losses and Resolution their real tested consumers, and adds the P9 direct-transport change. It is deferred to the cleanup slot after the 2f start. H-6 behaviour and the capture/persistence ACK split are preserved meanwhile.
- source: operator ruling S3c-3, 2026-11-01 (Gate S #3c, private/reviews/gen2-gate-s3c-2e1-fable-20261031.md); full-pass reconcile §4.13
- removal: the PR 4a scope lands with its tests and its review confirms it.

### DEBT-055 - supervised 2e1 isolation needs unattended hardening (Phase 3)
- kind: obligation
- status: open
- owner: phase 3
- what: The operator-approved supervised 2e1 profile uses ordinary filesystem paths, per-file fsize and per-process nofile limits, bounded tmpfs, a free-space launch floor and a present operator. These do not enforce aggregate byte or inode consumption: descriptors can be reused and multiple processes/files can exceed nofile times fsize. Before unattended/productive automation beyond the approved supervised run, add kernel-enforced aggregate storage byte/inode limits covering runner output, relay evidence, staging/spool/control and dedicated runtime growth, with protected failure-reporting capacity; a failed/full spool remains infrastructure failure, never completion. Qualify actual hard-limit failure and inheritance/copy/partial-file behavior. Complete the deferred Q4–Q8 resource/UID/collector/descendant matrices for all five execution kinds, including restart/daemon-loss/OOM and original-generation collection reauthentication; retained uncertainty must keep the slot and original U, never resend or resume. Add complete-log forensic proof only if a real lost-row incident demonstrates the need; missing/extra/ambiguous evidence already stops and is not permission to run unattended. No source-correspondence acquisition or loop/project-quota architecture is prescribed by this entry; the later design chooses the smallest kernel mechanism that enforces these obligations. Also deferred here from 2e1 (Gate S #5 S5-3, accepted 2026-11-03): D1, 3b's four B2 repeat contexts (new run, policy, home, topic) and late-rejection redating, with the route-wide blocker and the reviewed-remediation gate staying (DEBT-053); D2, 4b-i per-field live-vocabulary usage normalization (cost minor units, cached tokens, duplicate-event rules), keeping the raw event retained and reported-or-unknown pass-through for DEBT-015's five fields; D3, a second 4b-ii "final refusals" witness layer (the entrance conjunction is one function with a five-row table, each term witnessed in its owning PR). Until this entry lands the engine runs supervised only and refuses anything else.
  Deferred witnesses (S5-3, accepted S6): D1 B2 repeat contexts and late-rejection redating; D2 per-field usage normalization (DEBT-015); D3 a second final-refusal witness layer. Owning entrance predicates and absent-is-unknown remain binding.
- source: operator acceptance of S4-1/S4-3 and Gate S #4 change12, 2026-11-02 (private/reviews/gen2-gate-s4-fable-20261102.md §§1,3; private/reviews/gen2-2e1-design-v7-task-20261102.md); supervised application/prerequisite v7.
- removal: A separately reviewed unattended-hardening slice implements kernel byte/inode enforcement and passes independent positive/refusal witnesses for the affected resource, collection, restart and descendant paths before unattended operation is enabled, or the operator explicitly retains supervised-only operation and removes unattended scope. The records owner retains evidence and the Phase 3 review confirms the gate. A 2f dry run, healthy probe, floor measurement or generic hold clearance alone cannot close this obligation.

### DEBT-056 - first store upgrade (Phase 2)
- kind: obligation
- status: open
- owner: phase 2
- what: The explicit waiting-edge upgrade in `gen2/store/upgrade_waiting.py` uses `code: Store.maintain`, checks the exact predecessor and preserves rows and dossier hashes. Trevor's 2026-11-07 §4.6 exception permits its synthetic predecessor witness now. The real retained-store check remains owed against the first live store after Nov 18; the original copy must be kept. Ordinary open still refuses other schemas. No general migration framework is introduced.
- source: operator ruling Gate S #6 row 9 and section 2.4, 2026-11-05 (private/reviews/gen2-gate-s6-two-week-plan-fable-20261105.md); Trevor's 2026-11-07 D1/§4.6 exception, with the real-store check still owed after Nov 18.
- removal: the first live store is retained and the upgrade is checked on a disposable copy after Nov 18, preserving authoritative rows/dossier hashes and passing normal reopen. The synthetic witness does not close this obligation.

### DEBT-057 - LLM discovery and delegate kinds (Phase 3)
- kind: obligation
- status: open
- owner: phase 3
- what: Discovery in the must-have run is a code job that executes the primary executor's typed search proposals through `GatewayClient` in a supervised child. LLM discovery and the delegate execution kinds are deferred; nothing presents a run as using them. Roadmap R9; they plug into the five-kind enum and the search-proposal record and hash-pinned prompt seams the must-have work adds.
- source: operator ruling Gate S #6 row 3, 2026-11-05 (private/reviews/gen2-gate-s6-two-week-plan-fable-20261105.md section 6; S4.2: a cost question, not a correctness one)
- removal: Phase 3 delivers LLM discovery and the delegate kinds with qualification evidence, and its review confirms them.

### DEBT-058 - Gate S #6 roadmap index and items without their own entry (Phase 3)
- kind: obligation
- status: open
- owner: phase 3
- what: Home of every item in Gate S #6 section 8, in order. R1 /2 bundle and JSONL connector: DEBT-040, DEBT-041. R2 retrieval-audit evidence: DEBT-003 (lands right after the first run). R3 first store upgrade: DEBT-056. R4 gateway output cut and P9 transport: DEBT-054. R5 feed facts, freshness envelope, currency: DEBT-042, DEBT-043. R6 Phase 2 close (DEBT-029, DEBT-031, Gate D, the 46k test-floor report, the operator gate): those entries and `phase-status.json`. R7 unattended hardening and the unknown-spend ruling: DEBT-055, DEBT-052. R8 automatic cadence and detectors: DEBT-045. R9 LLM discovery and delegate kinds: DEBT-057. R10 live S1-S3 intake: DEBT-049. R11 method-fit review and facet audit: DEBT-044, DEBT-046. R13 exploration budget, bridge and reframing probes, remaining detectors, measures, tier-0, reservations: DEBT-047, DEBT-045, DEBT-048, DEBT-037, DEBT-050. R15 cadence usage estimator: DEBT-015. R16 gateway revision lifetime, adapter compatibility, partial results, restart: DEBT-011, DEBT-012, DEBT-013. R18 migration, cutover and canary: DEBT-005 to DEBT-010, DEBT-014. Three items have no other entry and are carried here: R12, the decision layer in shadow and advisory with the question and qualification registries (INVARIANTS section 13, D-1 to D-12; the engine runs with it disabled, D-7); R14, the SQL and webhook connectors (EXPORT-API section 6; after R1); R17, more than one topic or slot (the slot predicate, per-kind limits from the policy bundle, the Option D note on topic-scoped capture; after R7; not sized). Importing gen-1 history into a store that already holds live gen-2 topics is not designed and must be settled by Phase 4 (R18). Each item enters the same flow as the must-haves: a ticket with a trace, owned paths and a bottom-up size, one design round only if genuinely new, Astra, the merged-tree run, auto-merge with the per-merge summary.
  Gate S #7 (2026-11-07, private/reviews/gen2-gate-s7-fable-20261107.md §4 "Later") adds, after Nov 18:
  - **A:** the Router derives `verifier_capability_id` from the commit envelope; the supervisor stages the child's bytes untouched and `_stage_output` goes (−30 production, −90 test). Amends the 11-07 capability ruling; Trevor's, after one Astra design round.
  - **B:** `exec` imports `gen2.router.support` and `code: boundary.Refusal`; delete `app/support_gate.py` and the `Support` Protocol (−70).
  - **C:** one purpose registry (the bundle `executors` entry gains `agent` and `recorder`) (−40 net).
  - **D:** quote verification against per-record content artifacts; delete `code: spans.py` (118 + 73 test), remove the `gateway_response` wrapper special case (−190). Removes the T15 limit that a quote cannot cross a JSON escape (the #140 P2 limit). Belongs with DEBT-003.
  - **E:** delete supervisor `_named` and list every digest-verified evidence file as a result ref (−17 production, −60 test).
  - **F:** host-lane lean test form (−49) and folding `tools/gen2_prompt_pins.py` into `code: workflow.executor_entries` (−40) (−90 total).
  - **G:** one digest check on the retained-bytes read path (−10).
  - **T21 freshness envelope:** T21 was cut 2026-11-07; the envelope shape stays with R5 and DEBT-043.
  - **T17 PR3b:** discovery routes to `gen2.discovery.child`.
- source: operator ruling Gate S #6 (all rows) and section 8, 2026-11-05 (private/reviews/gen2-gate-s6-two-week-plan-fable-20261105.md)
- removal: each of R12, R14 and R17 is delivered with its qualification evidence or explicitly removed by the operator, and the Phase 3 review confirms it; the other items close with their own entries.


### DEBT-059 - subscription used-percent relay logging and supervisor stop (Phase 3)
- kind: obligation
- status: open
- owner: phase 3
- what: retain the provider's primary/secondary used-percent, window and reset-at response headers in the relay's versioned log, then stop/refuse the next supervised attempt at the operator's approved threshold. Bind logs to the actual upstream exchange; missing/malformed headers are unknown, not zero. Review the exact log-key/version change with rejection.classify and rerun dependent Q11/new-render witnesses; ordinary local refusals do not count as upstream usage. Surface usage_limit_reached and usage_not_included dispositions with reset-at information without treating all 429 shapes as known. Until then, the present operator reads the usage dashboard before every attempt. This is an account-wide stop observation, not attribution, an observed-request settlement or an account-wide ledger.
- source: Gate S #9 2026-11-13, change 9 and section 2.3; Astra's subscription-path acceptance with changes, P1-2/P1-3. The proposed 80% threshold remains pending operator decision.
- removal: a reviewed implementation retains the versioned upstream header evidence, enforces the approved supervisor stop and passes dependent native and classifier qualification.

### DEBT-060 - relay send-window bound under failed containment (Phase 2)
- kind: obligation
- status: open
- owner: task 2e1
- what: host lane owns an enforcement design for the relay send window when daemon containment fails or relay end is unknown. U=6 covers only an attempt with confirmed normal end or confirmed containment within the qualified effective window. On unknown end the existing ruled behaviour is run stop, admission closure and present-operator intervention; upstream usage can continue at the relay's 1 r/m rate until the operator ends it (plus initial admission), with no finite physical U. Retaining six in the ledger is not an upstream cap. The host-lane enforcement obligation remains open. Do not reopen admission, retry, reset the relay zone or declare a finite larger U to conceal an unbounded window.
  The 2026-11-22 ruling accepts the residual only for the attended rejection experiment. Any uncertainty about relay end requires immediate manual shutdown by original ID and permanently stops that experiment.
- source: operator clarification 2026-11-13 during S9b: confirmed-ended scope for U=6, honest rate-times-time-until-operator-end residual, host-lane debt requiring an enforcement design; Astra P1-2 effective send-window requirement.
- removal: the host lane's enforcement design is independently reviewed and implemented, and a native failed-containment witness establishes the resulting finite physical send window, including buffered requests, ingress closure and relay end; the operator rules on the revised ceiling and deployment operands are requalified.

### DEBT-061 - `contain_job` leaves the job network, and held ends leave both job and fixture networks (Phase 3)
- kind: obligation
- status: open
- owner: phase 3
- what: Supervisor lane (Gate S later list, S13 change 12; Gate S decides the slot). `contain_job` kills and removes the journaled containers but never the job network it journaled, and a held or unsettled live end deliberately preserves state, so both the job network and the fixture network remain. Until fixed, the fresh-roots procedure ends with the operator set removing the archived attempt's two networks by exact ID (the permanent cleanup rule, S13 D5). The production fix is `contain_job` removing the journaled job network after the containers (about +6 production, one Astra round on the containment contract). Touch rule: Any brief that touches `contain_job` or the job-network journal in the supervisor takes this item or states why not in its PR body; the per-merge summary names it.
- source: Gate S #13 (2026-11-16) §5.1 and change 12; Trevor's S13 D8 ruling.
- removal: a reviewed change removes the journaled job network after confirmed container removal, with a native witness; only the job-network part of the fresh-roots step is then retired. The fixture-network cleanup obligation (the archived attempt's fixture network, removed by exact ID) stays in the permanent procedure until a separate reviewed change covers it, or both network obligations are shown covered.

### DEBT-062 - fixture lifetime hard-coded at 1800 s (Phase 2)
- kind: obligation
- status: open
- owner: task 2e1
- what: Host lane (lane C), in the host package, `deploy/gen2/live/fixture.py`. The fixture's lifetime is a constant 1800 s with no argument, shorter than a typical operator ruling round trip. An expired fixture also leaves exclusive-create evidence files, so it cannot be recreated in place. Procedure now: one attempt identity, one generation, one fixture; create the fixture inside the same locked step as the backend start; never hold a live fixture across a ruling. The fix is a two-line `lifetime` argument, which the host package cap (2,000 for topic 1, S14 D7) now allows. Touch rule: Any brief that touches the fixture producer takes this item or states why not in its PR body.
- source: Gate S #13 (2026-11-16) §5.2–5.3; Trevor's S13 D8 and D7 rulings; Gate S #14 D7.
- removal: the lifetime is an argument, the T10 and Q sequences pass it, and the host count stays under the cap.

### DEBT-063 - the orchestrator's non-application of Gate S #11 section 6 (process finding)
- kind: obligation
- status: open
- owner: phase 2
- what: Orchestrator lane (BUILD-STATE standing rules; BUILD-CHARTER "Gate S switch conditions"). Gate S #11 §6 said that if attempt 3 stopped again on a harness fault, the operator set should be cut first rather than patched. Attempt 3 stopped three more times and each was patched; the combined window added more per-window operator code and stopped five more times before the cut. The Nov 15 Gate S that would have ruled on S11 decisions 2–4 was itself deferred to wait for the window it governed. This is a process finding, not a code defect. Touch rule: Each records PR marks every standing Gate S "if X, then Y" rule applied, superseded or still standing (S14 §6 item 4); a switch condition is written into the next window brief as a hard stop.
- source: Gate S #13 (2026-11-16) §0 item 1 and change 9; Trevor's S13 D8 ruling; Gate S #14 §6.
- removal: the charter rule is in force and the next window brief carries its switch conditions as hard stops.

### DEBT-064 - the private operator set's line count (Phase 2)
- kind: obligation
- status: open
- owner: task 2e1
- what: Host lane (lane C), counted by the records PR. The private operator set (about 1,050 lines, 18 files at the S13 specification) is private through the live start and is not in the public line counter. Its budget is 1,200 lines through the Q re-witness, then 800. The private `wc -l` is printed beside the host count in every window report header and carried into BUILD-STATE by the records PR. A public `operator_tooling` category waits until the set is generic. Touch rule: A step the set does not cover is added to the set, read by a fresh Astra session and counted before it runs, never written beside it; a changed SHA in the index is re-read.
- source: Gate S #13 (2026-11-16) §6 and D1–D4; Trevor's ruling of the same date.
- removal: the set is generic, public and counted by `gen2_linecount.py`, or retired after the live start.

### DEBT-065 - retire the capability probe and AUTH-DEMO (Phase 2)
- kind: obligation
- status: closed
- owner: task 2g
- what: Supervisor lane, sequenced after T10 attempt 4 and before the Claude runner (S14 D4). The capability probe runs the pinned runner against the provider auth root in the engine, and the live engine image has no runner binary and no auth home, so on the deployed engine it can only answer `runner_error`. Retire `history: gen2/supervisor/probe.py`, the `probe_capability` command and its station wiring, with the AUTH-DEMO configuration; the Router's capability facts keep their producer (rejection facts). Amends the BOUNDARIES Station supervisor text, DEP §4 and the INVARIANTS H-2 wording (about −262 production, −731 tests, −833 configuration lines). Touch rule: Any brief that touches the probe, the Station probe wiring or the demo deployment takes this item; the Claude runner brief drops its probe row.
- source: Gate S #14 (2026-11-16) §4 item 6 and D4; Trevor's ruling of the same date.
- removal: the probe and AUTH-DEMO are deleted and the amended text is merged.
- closed by: PR #201 (merge `a6f6f962`), which deleted the station probe and AUTH-DEMO and merged the amended text. PR #205 (merge `9c6bb8ac`) corrected the hold guidance.

### DEBT-066 - option-C after-window timing (Phase 2)
- kind: obligation
- status: open
- owner: task 2e1
- what: The option-C after-controls took at least 13.6 s in the first native accepted-hold on the new images, beyond the 10 s drain limit, so the refusal was correct. Record-only: if it recurs, stop and route to a redesign under the S13 D6 ruling. Touch rule: any brief touching the operator set's option-C after-controls (the primitive after-phase) takes this item or explains why not.
- source: native run `native-7609c3b5-release-20261117T035330Z` (2026-11-17), finding B; Trevor's S13 D6 option-C amendment of 2026-11-16.
- removal: a native window completes the after-controls inside the drain limit, or the redesign is ruled and merged.

### DEBT-067 - proc_stat mutable-field comparison (Phase 2)
- kind: obligation
- status: open
- owner: task 2e1
- what: The private operator set's apparatus compares the full `proc_stat`, including the mutable R/S state field, so a healthy process can read as changed. Record-only until it recurs. Touch rule: any brief touching the apparatus process-identity (`proc_stat`) comparison takes this item.
- source: native run `native-7609c3b5-release-20261117T035330Z` (2026-11-17), finding C.
- removal: the comparison excludes the mutable state field and a witness shows the exclusion.

### DEBT-068 - a runner CLI upgrade needs a native tool-call witness (process finding)
- kind: obligation
- status: open
- owner: task 2e1
- what: A runner CLI upgrade needs a native tool-call witness before dependent windows are planned. The #188 upgrade (Codex 0.153.2 to 0.169.0) merged with its native witnesses pending, and the first native accepted-hold then failed on a changed tool protocol (#193 repaired it). Touch rule: every runner CLI upgrade brief must require a native tool-call witness before dependent windows are planned.
- source: Codex 0.169 tools diagnosis (2026-11-17), process lesson.
- removal: the brief template for a runner CLI upgrade requires the witness before dependent windows are planned, and the next upgrade follows it.

### DEBT-069 - no in-set judging code for the real route (Phase 2)
- kind: obligation
- status: open
- owner: task 2e1
- what: Overwatch S16 #12 (class 3): the private operator set carries no judging code for the real route; the independent verifier judges from the retained job bytes (S16 §5 item 3). The log estimates this avoids about 15–30 set lines. File: not recorded (the source names no file). Owner lane: not recorded. Touch rule: any brief that adds checking code to the operator set for a real-route window takes this item or explains why not.
- source: Overwatch S16 (2026-11-19), gen2-overwatch-s16-first-contact-fable-20261119.md §7 item 12; rules file §Overwatch S16.
- removal: the real-route window runs with no set-side judging code and the verifier's judgment from the retained bytes is accepted.

### DEBT-070 - the real-route manifest by the template path, no packer for topic 1 (Phase 2)
- kind: obligation
- status: open
- owner: task 2e1
- what: Overwatch S16 #13 (a pending class-2 ask, default 2026-11-20T04:00Z): build the real-route manifest by the template path and add no packer for topic 1, which avoids about +20–25 host lines, +15 test lines and a host cap raise. The review's condition is to check first that no ruling made the packer mandatory (the review did not verify this). File: not recorded (the source names no file). Owner lane: not recorded. Touch rule: any brief that adds a manifest packer or raises the host cap for one takes this item.
- source: Overwatch S16 (2026-11-19), gen2-overwatch-s16-first-contact-fable-20261119.md §7 item 13.
- removal: Trevor's class-2 answer or the default applies, and the real-route record is built by the template path or a packer is separately ruled.

### DEBT-071 - the never-started validator 044eedbf… (Phase 2)
- kind: obligation
- status: closed
- owner: task 2e1
- what: Overwatch S16 #14 (class 3): remove the never-started publication validator by a one-off reviewed exact-ID script (the A08 pattern), not a new set mode. File: the private operator-run directory validator-removal-20261119T050249Z (script sha de6c0b34…; private, not a locator).
- source: Overwatch S16 (2026-11-19) §7 item 14; Astra's ruling in gen2-operator-set-astra-validator-log-20261119.md that the container does not block the retry.
- removal: the container is removed by exact ID and strict absence is read back.
- closed by: the host operator's validator removal attempt 2, 2026-11-19T06:17Z (exit 0; the non-force exact-ID rm returned the CID; the after-inspect shows "no such object"); script read by Astra in gen2-validator-removal-astra-20261119.md.

### DEBT-072 - validator primary-error masking at publish.py:72 (Phase 2)
- kind: obligation
- status: open
- owner: task 2e1
- what: The publication step's `finally` masks the primary error of a never-started validator as cleanup-unknown (observed 2026-11-19 at 03:47Z). Astra gave a zero-statement replacement (gen2-operator-set-astra-validator-log-20261119.md), and S16 #15 (class 3) adopted taking it when that line is next touched. File: publish.py line 72 in the private operator set (host operator owns it). Touch rule: any change to that line applies Astra's replacement in the same change.
- source: native T10 retry stop of 2026-11-19 (REPORT `d2f18a30…`); Overwatch S16 #15.
- removal: the replacement is applied and the set's test_set shows the primary error is not masked.

### DEBT-073 - validator resource limits (Phase 2)
- kind: obligation
- status: open
- owner: task 2e1
- what: The publication validator container runs without resource limits (optional, 0-line change per Astra's read in gen2-operator-set-astra-validator-log-20261119.md; owner: the host operator). File: the private operator set's publish module. Touch rule: any brief that touches the validator's start arguments takes this item or explains why not.
- source: Astra validator log fix read (2026-11-19), debt note.
- removal: the validator is started with resource limits, or Trevor or the host operator rules them out.

### DEBT-074 - state plainly that 800 is reached only when the fixture route retires (Phase 2)
- kind: obligation
- status: open
- owner: task 2e1
- what: Overwatch S16 #16: the operator-set budget text says plainly that the ruled 800 is reached only when the fixture route retires. The review rates it class 2 if the 800 ruling needs a date, otherwise a note to Trevor. Related facts from the log: the retirement patch reaches 832 and a temporary 960 cap is pending. File: the private operator set's budget metadata (INDEX.json budget section; private). Owner lane: not recorded.
- source: Overwatch S16 (2026-11-19) §7 item 16; rulings log 2026-11-19T04:32Z–04:53Z.
- removal: the budget text states it and Trevor's ruling or the default applies.

### DEBT-075 - demote test_set to its real seams (Phase 2)
- kind: obligation
- status: open
- owner: task 2e1
- what: Overwatch S16 #17 (class 2, charter catch-record rule): after the retirement patch, demote the private test_set to its real seams (the supervision guard, the index and pure functions). The review estimates about −60 to −100 further lines. File: test_set.py in the private operator set. Owner lane: not recorded. Touch rule: any brief that adds mock tests to test_set takes this item (S16 §7 "not recommended: more mock tests in test_set").
- source: Overwatch S16 (2026-11-19) §7 item 17; the ten first-native-contact faults, none of which test_set caught.
- removal: the retirement patch is applied, test_set is demoted and Astra reads the result.

### DEBT-076 - a live engine cannot restart in place after a reboot once its bootstrap bundle is superseded (Phase 2)
- kind: obligation
- status: open
- owner: task 2e1
- what: Found 2026-11-19 (host reboot restore): the T10 epoch engine restarted and exited 1 with `bundle_superseded`, because its original command mounts bootstrap bundle v1, which the store has superseded. That is correct fail-closed behaviour, but after a host reboot a live engine cannot restart in place; recovery needs a new epoch. A live topic needs a supported reboot-recovery path, which goes to the next design review and Overwatch. File: not recorded. Owner lane: not recorded.
- source: rulings log 2026-11-19T22:20Z (the reboot restore); the standing reboot-restore rule covers the DB and gateway but not this engine case.
- removal: not recorded.

### DEBT-077 - gateway and relay images have no recorded built-from provenance (Phase 2)
- kind: obligation
- status: open
- owner: task 2e1
- what: The independent fixture-rebuild verifier (2026-11-19, gen2-fixture-rebuild-verifier-20261119.md) notes that the gateway and relay images are carried, not rebuilt, and their built-from provenance is still unrecorded (the same fact as the S14-era UNKNOWN for carried images). File: not recorded. Owner lane: not recorded.
- source: the verifier's notes on the 2026-11-19 fixture rebuild attestation (YES with C1-C5; 22 PASS, 0 FAIL, 4 UNKNOWN).
- removal: not recorded.

### DEBT-078 - the fixture tools-catalog layer differs with identical source, unexplained (Phase 2)
- kind: obligation
- status: open
- owner: task 2e1
- what: In the 2026-11-19 fixture rebuild the tools-catalog layer differs between the old and new fixture images although its source is identical; the cause is not explained. The verifier found no behaviour change outside hold-first (a 210-comparison differential). File: not recorded. Owner lane: not recorded.
- source: gen2-fixture-rebuild-verifier-20261119.md (note on the tools-catalog layer).
- removal: not recorded.

### DEBT-079 - no rollback image for the previous fixture 488b76e1… (Phase 2)
- kind: obligation
- status: open
- owner: task 2e1
- what: The previous fixture image `488b76e1…` is no longer in the daemon after the 2026-11-19 fixture rebuild, so there is no rollback image; the accepted witnesses rest on their receipts. File: not recorded. Owner lane: not recorded.
- source: gen2-fixture-rebuild-verifier-20261119.md (note that the old fixture image is gone).
- removal: not recorded.

### DEBT-080 - Gate S deletion pass before the R2 live record, including the manifest-claim requirement (Phase 2)
- kind: obligation
- status: closed
- owner: phase 2
- what: The 2026-11-22 delegated ruling allows production to grow to 18,100 for the rejection-experiment lane only (the 18,000 trigger stays in force elsewhere) on the condition that a fresh Gate S deletion pass finishes before the R2 live record is published. The pass does not block R0, R1 or the attended send. If production is at or over 18,000 after it, the live start waits for Trevor, and the allowance ends at the live start. On 2026-11-23 the manifest-claim requirement was added to this pass: every pre-record manifest since T9 claimed `qualification_state: qualified` before any witness (capture-only; the T9 record, the d66fa79 acceptance and the S9 prep report are corrected by #214's pre-record capture path). File: not recorded. Owner lane: not recorded. Owning task: not recorded in the source (the `phase 2` owner field is only the register's required container, matching this entry's heading).
- source: rulings log 2026-11-22T23:06Z (the delegated Overwatch rulings, item 6) and 2026-11-23T23:16Z (records owed, the deletion pass).
- removal: a fresh Gate S deletion pass has finished and its result is recorded before the R2 live record is published; the manifest-claim requirement is covered by it.
- closed by: 2026-12-04 deletion pass in #218 (−294 production lines). Reconciliation and view code are deferred to the 2g export assembler. The December 4 decision accepts assigning the manifest-claim change to apparatus retirement after DEBT-004 acceptance as satisfying the pass.

### DEBT-081 - R2 remediation evidence has no invocation-free staging path (Phase 2)
- kind: obligation
- status: open
- owner: phase 2
- what: Astra's 2026-11-22 read found that neither revision of the real-route plan has a path to stage and register remediation artifacts for a topic outside an invocation; the database requires a recording invocation from the rejection's topic. Astra recorded this as an R2 remediation-staging blocker. The smallest addition it proposed (a proposed implementation, not a decision) is a local evidence invocation through the existing supervisor and Router, about +55 to +90 production lines, over P2's +40 condition, so P2 is sized under the normal rule (Astra and Fable, under 300). Real-origin validation needs tightening, and the global capability hold needs separate clearance before topic completion. R2-only; sequenced after the immediate path (R0, R1, the attended send). File: not recorded. Owner lane: not recorded. Owning task: not recorded in the source (the `phase 2` owner field is only the register's required container, matching this entry's heading).
- source: rulings log 2026-11-22T23:13Z (R2 remediation staging read).
- removal: not recorded.
- update (2026-12-04): Moved to R2 for provenance-model redesign after Astra escalated the false-discovery accounting risk. Default option (1) is a typed local evidence-recording purpose with its own admission and retry identity, outside the scientific pass inventory.

### DEBT-082 - S2 test independence: recorded families beyond the W5 batch (Phase 2)
- kind: obligation
- status: open
- owner: phase 2
- what: Overwatch's 2026-11-24 triage of Astra's test-independence families in the private operator set's tests found that none blocks W1 or W2–W4. Three small items (the observer nonce and whole argument list; pinning the accepted-hold native record; a W5 positive through the manifest gate) are scheduled before W5 and are not part of this debt. Recorded as debt: (1) manifest tree and claim, apart from the W5 positive; (2) image and configuration pins; (3) generated fixture identity and paths; (4) the helper's published input and mounts; (5) accepted-hold replay, apart from the native-record pin (the pointer-map point); (6) engine path translation, in the T10 flow; (7) the validator environment name, in the publication lane; (8) retained verifier expectations; (9) additional shared expectations, including the egress and runbook lanes. The T10, publication, egress and runbook parts carry the note "revisit before R0". Two acting observations were named for Trevor and not fixed: the fixture hostname and evidence check compares two values from one source, and the helper's mount check collapses duplicates. Overwatch inferred that neither can change anything outside the window's own new objects, and labelled the families in unread lanes inferred. Added 2026-11-30, from the R0 rounds. r0d: its verifier left no non-equivalent mutation survivor (two equivalents), but several kills are weaker: one rests only on a hook-identity check inside a fake, one matches only a refusal message, and in four the first failure is incidental or depends on operand order. r0e2: 12 of 65 mutants survived. Classes: (a) store-snapshot placement at send (before the final job capture; only on the success path; also after a client timeout); (b) snapshot placement at prepare (before setup, so it holds no confirmed brief; also on a non-diagnostic prepare, outside the R0 path; after setup but before the diagnostic handoff, which differs only if the snapshot fails); (c) a failed snapshot silently swallowed, at send or prepare (the orchestrator recorded that the handoff wrapper's snapshot check catches it before any handoff); (d) equivalents: two mutants with no behaviour change and two widenings of the expiry exemption that are equivalent for what R0 can launch today. The orchestrator judged under fixture scope (24 h veto) that each yields at worst a hold or missing evidence. File: not recorded. Owner lane: not recorded. Owning task: not recorded in the source (the `phase 2` owner field is only the register's required container, matching this entry's heading).
- source: the 2026-11-24 Overwatch test-independence triage (rulings log 2026-11-24T23:04Z), accepted as option A by Trevor's "Recs are accepted" (2026-11-25T00:43Z); the 2026-11-30 r0d and r0e2 verifier reports and the orchestrator's r0e2 survivor decision.
- removal: not recorded.

### DEBT-083 - The operator set cannot remove a started container whose only recorded origin is from before the start (Phase 2)
- kind: obligation
- status: open
- owner: phase 2
- what: The set's container-removal entry compares the whole recorded binding, including the host configuration and the network identity, against the live container. Docker changes these when a container starts, so when every retained record is from before the start, the entry refuses any container that has ever started (seen on the W1 rerun, 2026-11-25; nothing was removed). It is worked around by the precedent removal by exact ID. File: not recorded. Owner lane: not recorded. Owning task: not recorded in the source (the `phase 2` owner field is only the register's required container, matching this entry's heading).
- source: rulings log 2026-11-25T18:37Z (the W1 rerun removal refusal).
- removal: not recorded.

### DEBT-085 - descriptor-based reads in the operator step's context and source check (Phase 2)
- kind: obligation
- status: closed
- owner: phase 2
- what: The private operator set's step context reopens the window by pathname, and its source check reopens the source files and the prep index by pathname, before the pin check refuses. A link already substituted inside the private directories could make a host-readable secret's bytes be read (never printed). Use the already admitted bytes, read through held descriptors, and exclude protected identities before any host-owned operand is opened. The orchestrator accepted this as a pre-existing set property shared by every queued unit (24 h veto) and said to fold it into the rebuild. File: not recorded. Owner lane: not recorded. Owning task: not recorded in the source (the `phase 2` owner field is only the register's required container, matching this entry's heading).
- source: Astra's 2026-11-30 attestation v2 re-check and the orchestrator's decision of the same day.
- removal: descriptor-based reads cover the context and the source check, with a substituted-link case refused before any content read; folded into the rebuild.
- closed by: rb2 (2026-12-04), which applied the descriptor-read changes after independent verification.

### DEBT-086 - fresh-station layout and a host-access preflight for host-side Compose (Phase 2)
- kind: obligation
- status: open
- owner: phase 2
- what: The fresh-store method creates two config directories that the host operator cannot search, so host-side Compose cannot read a service env file during prepare. The bootstrap used the namespace-entry path and did not show it. Future fresh stations (qualified T10 and R1) must provision those directories with search access for the host operator's group and verify that access before a chain is released. File: not recorded. Owner lane: not recorded. Owning task: not recorded in the source (the `phase 2` owner field is only the register's required container, matching this entry's heading).
- source: the 2026-11-30 Compose secrets-path investigation, after the operator's R0 hold of the same day.
- removal: the fresh-store method provisions the layout and carries a host-access preflight, both used for a fresh station before its release.

### DEBT-087 - retire the R0-only tooling and the R0 admission guard after R0 passes (Phase 2)
- kind: obligation
- status: open
- owner: phase 2
- what: The R0 release writer, wrapper, runbook, schedule, templates and station scripts, and the per-unit admission guard with its tests, serve only the fixture rehearsal: the real route has no fixture and no 1,800 s clock. Gate S measured the tooling at about 1,900 lines before the cut (active footprint after it: 498) and the guard at 37 acting and 213 test lines before the later test rounds. File: not recorded. Owner lane: not recorded. Owning task: not recorded in the source (the `phase 2` owner field is only the register's required container, matching this entry's heading).
- source: the 2026-11-30 R0-chain Gate S, 'Later' items.
- removal: after R0 passes, the R0-only tooling is retired, and the admission guard is retired with the fixture route.
- update (2026-12-04): rb2 retired the R0-only set code and refuses the retired admission row. The broader entry also tracks retirement of the supporting tooling.
