# Gen-2 Boundary Contract

The operational boundary specification the code must conform to; Astra's Gate A checks every phase diff against this file. Derived from the flow architecture §0 (amended 2026-09-25) and the adjudicated rulings. **Drift rule:** if code and this file disagree, that is a BOUNDARY-DRIFT finding — one of them changes through the amendment path; the code never silently wins.

Format per component: *Definition* (what it is) / *Owns* (decisions only it makes) / *Produces* (typed hand-off artifacts) / *Must never* / *Checked by*.

## Router

Final sufficient review may hand a fresh satisfied candidate to operator waiting
atomically. New holds/signals/material effects cannot hide behind that review.
Explicit authenticated rework opens an episode and queues once; it grants no
completion authority. Status reads never mutate the queue.
- **Definition:** the single logical writer to authoritative engine state; code, no model calls in its decision path.
- **Owns:** scheduling and leases; every state commit via `commit_outcome` (authenticated, revision-bound, idempotent envelopes; fenced finalization); checkpoint cadence and the coalesced signal queue; decision-policy application (mapping a provider answer + confidence + class to a permitted action); completion-candidate assembly; export outbox commits with immutable export manifests (operator ruling 2026-09-26: the one outbound path, `docs/gen2/EXPORT-API.md`).
- **Produces:** commit receipts (linking decision receipt ↔ transition ↔ evidence, one invocation ID); leases with generations; holds (typed, owned, deadlined); dossier snapshots; outbox events.
- **Must never:** exercise research judgment; execute agent-supplied code; accept caller-supplied role labels (authority derives from capability); write through any path other than its own transactions; soften or reinterpret a qualification.
- **Checked by:** Gate A on every diff; the deterministic replay audit (decision receipts vs retained raw provider responses; qualification recomputation); crash-fencing release gates.
- **Router composition (internal structure, tasks 2q-b2, 2q-b3, 2q-b6, 2q-b7, 2q-b8, 2q-b10 and O-5; no change to what the Router owns or may do):** `service.Router` is the core: it keeps construction, the store, the clock and every transaction (`_guarded`, `_snapshot`, `_transaction`), and keeps every public method name. A responsibility separated from it is an explicit **collaborator** the Router composes (`Dispatch`, `Status`, `Capabilities`, `Registries`, `Lifecycle`, `Scheduling`, `Amendments`, `EvidenceWriter`, `Accounting`, `Assessments`, `Verification`, `AcquisitionAdmission`, `Observations`, `ExtractorRegistry`, `ExtractionRecords` and `DetailedChecks`, in their respective router modules; the Router inherits no mixin). The pattern, applied exactly: (1) the collaborator declares, in its own module, the interface it takes of the core as a `typing.Protocol`: only the members it uses, declaring core-owned members directly and sibling attributes with the target collaborator's concrete class, imported under `TYPE_CHECKING` and quoted at runtime; the Router implements the core protocol structurally and never inherits it; (2) it is constructed with the Router (`Status(self)`), holds that one reference (`self._core`) and reaches the store, the clock and the transaction only as `self._core.…`: it opens no transaction of its own and holds no store handle, and a collaborator that writes does so inside the transaction the core opened (the lifecycle, scheduling, amendments and the evidence writer open none: their write routes and every write of lifecycle members run in `_guarded`, as do the impact, replacement and fence members of amendments, inside the approval's transaction, and the evidence writer's rows, inside the commit's); (3) store, schema and spool handles are typed by the shared narrow `Rows`, `Schemas` and `Spool` protocols in `gen2/router/protocols.py`, replacing the local copies; that module imports only `typing`, nothing from the router or the store, including in type-checking-only imports, so using it creates only intra-router imports and adds no store edge; the typing-only shared module and type-only sibling imports introduce no runtime import cycle; `tools/check_boundaries.py` must still pass without a graph-grant change (it checks the component graph, not arbitrary Python module cycles), and the composition test checks the shared origins and typing-only imports; (4) the Router keeps public routes listed in `PUBLIC_API` in `gen2/tests/test_router_composition.py` (3a adds the two declared dispatch routes; invocation status now takes the writer fence); a collaborator that needs another collaborator's member reaches it through a declared core attribute, for example `self._core._lifecycle._cancel_in_transaction`, with the attribute declared in the caller's core protocol and the member declared by that attribute's concrete target class, without copying its signature into the caller; the private forwarding methods are deleted and their callers reach the same target functions with the same arguments, including any explicitly transferred callback binding; core orchestration and admission methods that do more than forward, including `_write_evidence` and `_commit_dossier_inputs`, remain with their existing effects and ordering; (5) `gen2/tests/test_router_composition.py` keeps the declaration true: every directly used core member is declared, every declared core member is used and the Router has it; for direct `self._core.<collaborator>.<member>` paths, the attribute's annotation names the registered concrete collaborator class, the Router constructs that class at that attribute, and every used target member exists as a callable on that class/object; coverage includes all 16 constructed collaborators; each collaborator holds only the core, and only Status and AcquisitionAdmission name `_snapshot` (a direct-member/module-use check). A sibling is reached through the composed core attribute, with no private core forwarder between the caller and the target; construction, store ownership, clock reads and transaction ownership remain the core's. **What this is not (limits, stated so the pattern is not copied as a stronger claim; Astra's 2q-b2 review, amended O-5):** the composition tests inspect direct core member names and explicitly spelled sibling-member paths; they check sibling target identity and member existence/callability, but not sibling/core method signatures, call shapes, argument/return types or values, aliases, reflection, dynamic lookup, full `Protocol` conformance or the members used through nested shared `Rows`/`Schemas`/`Spool` handles. They check shared declarations' identity, member sets, literal parameter names/kinds/defaults and capture variance; shared-handle type annotations and the concrete handles' conformance remain unchecked. A concrete sibling annotation exposes the target's whole class surface, not an exact per-caller subset; unused target methods are allowed. Shared `Rows` is a restricted union of Store operations, including capture, not an exact per-caller narrow or read-only interface; it does not make reads read-only. Nothing at run time enforces these interfaces. `_snapshot()` is the Store's own writable transaction (`BEGIN IMMEDIATE`, the real Store yielded), not a read-only one: Status uses it for status and health, and AcquisitionAdmission for retained operand reads; Accounting instead uses the Store-owned capture path. The composition check names the modules that reach `_snapshot` but does not look inside a transaction body, so a write in one would not fail it, and those bodies stay a manual review. A collaborator that writes reaches the write primitives through `self._core._store`, and the Store requires an active transaction, not specifically `_guarded`: every write of the capability record and of the registries is made inside `_guarded` (which reads the clock after the lock is held) except two in `registries.py`, which kept the transaction they always opened for themselves (the core's `_transaction()`, the same call): the dated fact a refused bundle leaves (a store error there propagates, it is not a second refusal) and a start's recovery fact (the clock is read only when there is an active bundle). The syntax-only import graph does not show a collaborator's dependency on the injected core, store, schema set or sibling object; the protocol declarations do. Both are internal conventions for trusted Router code, not a security boundary.
- **Historical refactor evidence:** tasks 2q-b9–2q-b11 used the then-current refactor evidence standard; the replay, differential and move/inline equivalence tools were retired on 2026-10-24 under Gate S plan D2, with subsequent refactors governed by the charter's [Refactor evidence standard](BUILD-CHARTER.md#review-throughput).

The registries collaborator records the dated `tier-0 disabled` capability
fact in config activation/restoration transactions (2d-5, operator ruling
2026-10-10 / DEBT-037). It remains unknown, with no last success; ordinary
status reads expose it without writing. Bare opening/admission stays read-only.

The Router also composes `Verification` in `verification.py` (2d-4 part 1),
with `VerificationCore` declaring only `_store` and `_one`. Its hold writer
runs inside the existing commit transaction, reached through
`self._core._verification.write_holds` from EvidenceWriter. It maps attributed
adverse verification verdicts to existing typed holds: disagreements require
primary adjudication; missing required content requires remediation. Actual
claim production/lease records supply the primary owner and deadline. Receipt
and audit effects identify generated holds, exposed by the existing status
reader. Replay/collision/rollback use the existing commit mechanism; later
support never clears retained disagreement. No semantic judgment, clock,
transaction, provider call or escalation scheduler is added. SQL protects
existing hold shape/open creation/identity/clearance; verdict routing is a
Router responsibility.

The Router owns receipt support and consumption rules: exact acquisition and
capture binding, recorded-content ceilings and table availability, durable own
or independently validated extraction bases, detailed-check references, and
same-receipt promotion/refencing. `EvidenceWriter` and `DetailedChecks` enforce
these rules inside the existing writer fence; schemas and strict normalization
own value domains and exact span limits. The retained-store startup guard
re-evaluates every accepted load-bearing claim under a snapshot on every open,
including both Router constructors and station start, and refuses unsupported
history before startup effects. The DDL keeps keys, FKs, immutability/delete
guards, role separation, existence-level bindings and state transitions,
including SQL 03's original promotion gates. `ExtractionRecords.write` checks
extraction tiers against `DetailedChecks._content_rank`; detailed-record schemas
and `DetailedChecks.authenticate` own report and span domains.


`AcquisitionAdmission` in `acquisitions.py` (2d-4b2) admits fixture re-access
through `Router.admit_reaccess`. Its narrow core protocol includes the existing
snapshot/writer fence and a station-owned retained-exchange reader injected at
construction, never supplied in an agent request. It selects capture identity
from recorded rows, binds the actual attempted request and retained response
octets, and runs the pure validator outside the writer lock. Under the lock it
revalidates operands, verifier authority, live state, lease, pins and topic pause.
SQL 14 retains exact operands/lineage with verifier attribution; equal replay
adds nothing and conflicts roll back. SQL binds recorded relationships and size;
the Router authenticates and hashes bytes. This record supplies no tier, table,
extraction-validation or support authority. Canonical-byte receipts consume it through the Router. Trusted workflow
capture execution remains 2e2.

`ExtractionRecords` in `extractions.py` (2d-4b3e1) authenticates retained
output and comparison artifacts outside the writer lock, then writes through
the existing fenced outcome transaction after artifacts and its operation
receipt. Attribution comes from the committing capability. SQL 22 retains
immutable extraction inputs (the complete SQL 14 key), extractor identity and
version, output reference and content-capped tier, plus validator lineage,
method, policy version, comparison evidence and outcomes. Under the closed
`extraction-validation/1` policy, an independent method needs a distinct
extractor identity and a validator distinct from source producer and target
extractor, with its own extraction of the same acquisition. Equal output hashes
establish byte agreement; semantic agreement remains the validator's attributed
assessment. Failed results and same-extractor integrity replay never satisfy
method success. The /1 result view has no receipt or support consumer.
The store binds records; it does not certify extraction execution or semantic
correctness.
SQL 28 and `ExtractorRegistry` in `extractor_registry.py` (2d-4b3e2 part 1)
require every new extraction to pin an immutable operator-approved registry
revision and exact canonical tool identity. The authenticated operator surface
supplies the approving identity; its complete tool/family mapping and reason
are retained in an immutable audit event, with raw DDL binding revisions and
entries to that event. Changes require increasing revisions; identical requests
replay and conflicts refuse. Outcomes cannot maintain the registry. Canonical
tool/family names are lower-case ASCII; unknown tools, aliases and case,
whitespace or NUL-suffixed variants cannot satisfy admission. Historical rows
without a registry pin stay readable. Identity is still declared rather than
execution-derived; station execution checking remains 2e2. SQL 29 now installs successor
`extraction_validations_v2` records and their readback result view under
`extraction-validation/2`. Both operands retain non-NULL historical registered
pins. For comparison, both canonical tool identities must be registered under the validator extraction's
pinned operator-approved revision; missing common membership refuses, without
inheriting older mappings. Both families resolve under that one revision.
SQL 31 and ExtractionRecords require this pin to equal the current registry revision when a new /2
validation is admitted, checked inside the writer transaction after same-outcome
extractions. An operator update therefore takes effect at admission, including
updates after artifact authentication. Retained validations keep their original
interpretation and identical committed-operation replay remains readable.
Independent extraction requires different families there; a rename of the same
tool or a whole family across historical pins cannot manufacture independence.
Same-family replay permits byte equality or disagreement and remains integrity only, even across tool
identities/versions. Exact acquisition, independent validator/producer lineage,
retained evidence and byte-hash comparisons remain enforced in Router commits
and raw DDL. The optional successor outcome array authenticates evidence outside
the writer lock and derives attribution from the committing capability.

Router outcome admission and `Store._prepare` enforce the store-wide JSON
member-name domain before logical serialization/writes: decoded names are
unique within each actual object under binary equality and contain no U+0000.
NUL in string values remains allowed; the matcher emits fixed result names.
The Observations collaborator in
observations.py admits logical names before hashing, through the same Router
transaction and existing capability/lease fences; service.py supplies only
construction and public delegation. ObservationCore declares the schema,
transaction, audit and existing observation-write members it uses. The composition
tests include this collaborator. A failed attempt whose request is not admissible
as logical JSON for any strict-parse reason retains the supplied request text as
exact UTF-8 bytes plus their SHA-256, alongside an explicit logical byte
reference, in the existing failed-attempt ledger. The Router recomputes
the byte hash (the Store does not; operator ruling O-3, 2026-10-27); SQL 24 binds its labels/exact member sets and failed/unobserved
shape, and SQL 25 requires the descriptor's own same-row bytes even when both
byte fields would otherwise be absent. Ordinary Router requests cannot carry
the reserved top-level retained_request member. Raw DDL does this without
claiming raw SQL proves SHA-256 truth. Replay compares the bytes; accounting
counts these observations with an unknown result count and no decoded page
after validating the whole bound representation; malformed bindings raise
an explicit error instead of being read as logical pages.
Repair-1 part 2 uses an opaque descriptor without a decoded request type or
page, independently of the refused document's discriminator. Duplicates are
never reparsed with last-value-wins. Existing typed descriptors stay bound and
readable. SQL 03 admits the opaque marker only through SQL 24/25's complete
binding. Ordinary observed requests retain the closed discriminator.
The client emits the text/byte-hash representation for refused request names.
Other callers with original octets supply their unchanged UTF-8 text. Before
whole-command normalization, object requests are isolated; after envelope
admission their existing JCS serialization supplies exact hand-off bytes and
the matching supplied identity. An already parsed object cannot prove an
earlier byte spelling. No original key or supplied octet is rewritten or dropped.
Authenticated failed attempts remain recorded regardless of strict-parser error
order, including numeric bounds/precision, decoder digit/nesting limits, syntax,
non-finite values, Unicode, duplicate and NUL names. The supplied hash, valid
failed/unobserved envelope, capability, running invocation and current lease
are still required. SQL 24's
historical member_name_domain descriptor tag remains unchanged; an
observation_request_refused audit event records the actual first refusal class
as a label, bound to the observation ID, byte hash and invocation, in the same
transaction. Replay adds no refusal audit. Classification never decodes the
refused document; observed/exhausted requests still require strict logical
numeric/name admission and the closed discriminator. The
store-wide JSON member-name rollout is complete: the static DDL check covers
all 37 logical JSON columns and has no pending entries. Member-domain
normalization is enabled by default for every Router document entry point and
for every Store JSON writer,
including contract confidence labels and every other admitted open map.
Store admission is independent of installed trigger coverage. SQL 23 covers
six columns, ordered additive SQL 26 covers eight more and SQL 27 covers the
final 22 of that rollout; SQL 30 adds the successor comparison column under
the same family. Every column has both INSERT and UPDATE guards.
Retained provider/artifact/request BLOBs stay raw.

## Station supervisor

**T2 / 2e1 3a:** `router/dispatch.py` owns serialized authorization and the
current-lease first result in append-only audit facts. Final-start status uses
one Router writer transaction. A composition-bound `DispatchAuthority` supplies
qualified enforcement and authenticated originals; Router rehashes/registers all
artifacts. Uncertain intent or result fixes original U and permanently stops;
known overrun retains the full charge and stops. Replay grants no send.
No production authority is wired. Late safety retention, rejection facts/holds,
FAILED and the route-wide blocker remain 3b; productive isolation stays closed.

**2e1 PR 1 contract amendment (Astra v2 round 2, 2026-10-31).** Router owns
immutable dispatch authorization/results and topic-trial accounting in audit
facts, without a new table. Core-only trusted-supervisor calls are not operator,
MCP, CLI or model commands. Capability possession or a caller's actor label
alone grants neither trusted-supervisor origin nor late-write authority.
The composition root binds the protected journal/collector, original admission,
topic/config/lease-generation pins, job handle and approved deployment manifest.
Manifest and all referenced artifacts must be authenticated and registered
together; an evidence pointer alone is insufficient.

Ordinary current fences permit a first actual charge A <= original upper bound
U. After lease expiry/replacement/release, terminal invocation, changed supervisor
epoch or uncertainty, the bound trusted supervisor has only narrow **safety
retention** authority: first immutable fixed-U worst-case result, permanent trial
stop, and any authenticated typed rejection's dated fact/owned/deadlined hold.
Original bindings authorize this retention; current-lease authority is not
invented. It grants no execution, scientific write, lease or lifecycle transition.
Identical authenticated replay is checked before current-state refusal; changed
evidence conflicts. Unknown/worst-case charges cannot be lowered or resumed by
new policy/run IDs, credentials or hold clearance. Invocation reconciliation and
confirmed descendant handling remain separate existing lifecycle obligations.

Fixture versus genuine evidence derives from trusted deployment/channel/job
provenance (DEP §4.1), never an artifact's self-declared label. No complete
runner/profile contract or live entrance is implemented by these declarations.

The gateway output contract for PR 4a keeps observations, retrieval events,
records, capability facts and telemetry losses; cuts delivery and top-level pages;
and retains Resolution only in child-local diagnostics with a tested reader.
Search returns `{observations: [{observation, retrieval_events, records}],
capability_facts, telemetry_losses}`. Every existing observation field survives.
Telemetry losses, including failures without a lane, enter bounded attempt
evidence and an owned incident/hold when persistence fails. Completed Resolution
host/addresses/error/elapsed/instant enter diagnostics; a hung lookup instead
retains its termination limit. None of these diagnostics grants endpoint authority.
Keep echo, attempted-request identity, capture, pagination and byte-integrity
checks. Gateway call-capture ACK and Router persistence ACK are distinct: only
the latter permits screening delivery; its absence never rewrites historical
gateway coverage/end fields. Replay retains IDs and delivers records once.
This does not discharge 2e2's independently re-derivable retrieval evidence.

For the reviewed supervised 2e1 static-key profile, the protected journal binds original
runtime/CIDs/start/config, networks and source generations before start. The trusted
dedicated runtime and administrator are the boundary: administrator intervention
requires prior invalidation, and uncertain intervention invalidates attempt and
qualification. Direct single-process nginx has no cache capture, status queries or QUIT
protocol. Rejection uses its unbuffered access log, independent fixture record and
a non-zero runner exit after ingress closure and confirmed writer end. Missing
or extra evidence is unknown and stops. Runner has no evidence/control/socket/PID
mapping. Fixed-file collection reuses the bounded descriptor-relative no-follow reader
and immutable spool publication; files alone grant neither completion nor Router
authority. All relevant descendants must end before capacity release.

- **Definition:** the one lifecycle implementation for every execution kind (research pass, discovery, delegate, verification, checkpoint); code.
- **Owns:** launch intent records before spawn; process identity (invocation/job handle + host/boot/start fingerprint — never bare PID); deadlines, cancellation, descendant handling; result retention and durable delivery receipts; structural telemetry (progress signatures, retrieval-event capture at retrieval time); snapshot assembly for checkpoints/decisions (typed records + extractive quotes only).
- **Produces:** invocation records `admitted→launching→running→result_ready→committed` (+ explicit cancelled/failed/`outcome_unknown`); staged immutable content-addressed artifacts in the protected spool; search observations with request identity/coverage/yield; screening-event records.
- **Must never:** trust agent self-reported completion; let an agent write authoritative state or the spool destination path; treat `outcome_unknown` as vanished/failed/retryable/done without reconciliation; compute *semantic* research judgments (novelty, applicability, entailment — those are labeled assessments by models).
- **Checked by:** Gate A; lifecycle release gates (spawn/receipt uncertainty, timeout, cancellation across all kinds); state-integrity audit sampling.

## Evidence accounting

The Router authenticates proposal-discovery plan/admission facts from retained
bundles and receipts; pure accounting consumes their detached ownership relation.
Caller references grant no ownership. Material v2 binds exactly those facts,
their relevant receipts and admission fields; review bookkeeping stays excluded.

The internal Store `capture_topic` primitive (2d-6a D part 1) copies a fixed set
of topic-related raw rows in a checked Store-owned read snapshot. Durable
capture opens a DML-prohibited reader of the same authoritative WAL file;
in-memory fixtures reuse their checked connection with temporary query-only
protection. Readers close before pure work, including on failure. The accounting
collaborator closes all three existing readers and branch provenance onto this
capture and pure conversion; other Router `_snapshot` paths retain their fence.
Frozen tuple/scalar
records retain JSON text, BLOBs, column metadata and empty groups; a separate
pure `dossier-input/1` hash binds that raw preimage and explicit history after
capture. The capture selects complete raw rows; the persisted `dossier/2`
document carries an explicit dossier-body projection of them, not the raw rows (6b1′). It grants no write, completion, approval or commit-freshness authority.
Public accounting signatures/results and pre-contract inventory behavior are
preserved. D part 3's Store primitives maintain a durable singleton generation
once per committed transaction writing any of the 37 capture relations,
including unrelated topics and same-value updates; rollback removes its bump.
Ordered SQL 43 keeps the table and three integrity guards; Store consumes the
fixed capture-selector union directly, with no event-trigger inventory. It protects the singleton
and refuses exhaustion or missing/incompatible schema guards. Installation is
schema-only: absent metadata means generation zero and no maintenance epoch;
only a genuine writer initializes it. Opening, startup and history reads write
nothing. Explicit `Store.maintain` performs offline restore/schema maintenance
with all runtime handles closed, then rotates the epoch after admission. Plain
reopen preserves it. Replacing/restoring files over a live store or outside
that operation is unsupported. Epoch, schema cookie and admitted file identity
supply lifecycle invalidation that row triggers cannot. D part 4
owns their binding into capture, commit consumption and bounded recapture.
The internal `Router._accounting.dossier_inputs` read delegates to that collaborator,
requires a captured attributed approved contract, and returns immutable complete
raw history, typed coverage and a history-bound content hash after closure. It
refuses unknown topics and missing approval; existing pre-contract inventory
reads remain available. It performs no persistence, adjudication or gate change.
The original writer-capture D1 trial failed; the full assembly path is not ready.

- **Definition:** pure arithmetic over typed records; no model calls, ever.
- **Owns:** aggregation of novelty/yield/accrual/coverage/verification tiers from event-derived inventories; stopping-dossier assembly against the contract's declared profile; the four candidate units (retrieved records / deduplicated works / assessed candidates / accepted claims).
- **Produces:** versioned dossiers with per-rule operands and `satisfied / not_satisfied / unknown`; conjunctive-gate status; per-branch accrual views.
- **Must never:** treat unknown as zero (zero-assessed windows are UNKNOWN novelty); count failed/partial passes as saturation evidence; multiply evidence across overlapping lanes; accept an agent-written total as a denominator; pretend arithmetic establishes semantic novelty, independence, or sufficiency.
- **Checked by:** Gate A; denominator-zero / repeated-study / changed-protocol / unresolved-contradiction test fixtures (Gate C-reviewed).
- **Contract confidence declaration (2c-4a part 1):** Contract v2 optionally declares a closed, plan-specific categorical scheme with id/version and a rubric for every allowed label; no engine scale or implicit legacy default. The existing Router amendment collaborator treats the complete declaration as protocol content, including addition/removal, and the existing contract hash/approval and G-1 impact path bind it. `gen2/tests/test_confidence_contract.py` and schema counterfactuals cover this declaration; recorded-confidence admission, reconciliation and `/2` remain part 2 (ACCOUNTING.md).
- **Reconciliation operands (2c-4a2 first slice):** `gen2/accounting/reconciliation.py` is retained at `4a052892` and returns with its consumer, the task 2g export assembler. The deferred implementation defines explicit assessment/open records and a complete supplied history envelope. Its pure confidence check requires the exact supplied contract revision/hash and topic/protocol/framing pins, and scheme id/version/label membership; unknown keeps its reason, and open has no assessed confidence. These fixture operands establish consistency only, with no proof of approval, provenance or durable admission. DEBT-033 (2d) owns admission/assembly and DEBT-034 (2e2) judgment production. The retained tests include `gen2/tests/test_reconciliation_operands.py`. DEBT-080 retires the 11 2C4A2 operand rows and the 8 2C4A3 codec rows targeting this module in the archived inventory at `7e7d902f`. The lossless mapper/inverse into additive `export-bundle/2` (task 2c-4a3) was accepted against `gen2/schema/export-bundle-v2.schema.json` using the end-to-end unresolved-contradiction fixture at the explicit-operand scope. The codec tests are retained at `4a052892`. For all 31 rows targeting the `/2` schema in `7e7d902f:tools/gen2_mutants/reconciliation_2c4a3.py`, the killer remains `test_reconciliation_bundle.BundleTest.test_schema_guards`. The current positive control for those rows is `test_reconciliation_bundle.BundleTest.test_literal_fixture_is_valid`, which reads the literal unresolved-contradiction fixture. The `/2` schema and fixtures remain and `/1` stays byte-identical. No Router or export wiring is added; enabling `/2` on the approval/assembly path is DEBT-033 (2d).
- **Attributable operands (2c-2a):** `gen2/router/assessments.py` is a Router collaborator for the optional outcome/1 semantic-assessment section and its source-lineage extensions. `Assessments.validate` admits only contract-admitted primary invocations with matching protocol/framing pins and topic-retrieved subjects; the existing commit boundary binds evidence artifact references. `Assessments.write` repeats admission under the commit lock and appends immutable records with the invocation, operation and Router date. This records labels without producing judgments (2e), granting provider authority or changing work identity. `Router.evidence_inventory` reads these histories beside the four-unit inventories in one Store-owned capture, then converts after reader closure; lineage inherits exact attribution from its assessment. Current-framing/lifecycle/accrual selection is 2c-2b; this read exposes raw history only.

- **Dated lifecycle (2c-2b1):** The same collaborator appends `source_lifecycle` with primary authority and Router attribution, topic-retrieved subjects/related works, pinned protocol/framing, retained evidence and explicit same-subject predecessors. A successor must follow its predecessor in recording time. The inventory reads lifecycle history in its existing snapshot; pure `gen2/accounting.lifecycle_view` applies explicit replacements as of an exact UTC instant and retains competing active records. It does not grant support authority. Contradiction/branch dispositions, current-framing/accrual selection and G-1/E-9 remain 2c-2b2.

- **Registry histories (2c-2b2a):** `Assessments.write_dispositions` appends contradiction/branch records in `registry_dispositions`, using the same primary authority, protocol/framing pins and retained evidence. Registry identities are topic-local and kind-specific; a predecessor must match that identity and precede its successor in Router recording time. The typed inventory retains every judgment in its existing snapshot, including unresolved contradictions and disagreement. Branch promotion is a recorded proposal, granting no authority. Current-label/accrual selection and G-1/E-9 are the remaining 2c-2b2b slice (ACCOUNTING.md).

- **Accrual operands (2c-2b2b):** That inventory snapshot also reads the approved contract revision, recorded contract amendment standing and reopened exclusions, and reason-coded screening history. Pure `semantic_accrual` joins exact assessment lineage and work/version lifecycle; `views.RegistryHistory` retains promote/park/drop history and dated explicit replacements, including reversals and competing judgments (Batch E, 2026-10-27: the uncalled `branch_accrual` family was deleted). `label_standing` consumes recorded standing only: compatibility permits reuse, invalidation remains stale across cycling, and missing standing yields unknown effective operands. `rescreening_view` exposes only recorded reopened exclusions with their original framing, reasons and attribution. No writes, protocol comparison, inferred impact, judgment production or scheduling authority. Existing accounting/adapter and instant-helper ledger admissions apply without a new budget (ML-0009–ML-0013, ML-0027/0030/0031).

- **Stopping signals (2c-3a):** Pure `gen2/accounting/stopping.py` retains typed per-rule operands with topic/contract/protocol pins and `stopping-result/1`. Descriptive yield makes no stopping predicate; coverage uses certain-answer bounds over scoped attempted windows, counting only E-4 distinct completed windows with usable recorded G-1 standing as eligible and retaining ineligible/indeterminate windows with reasons (`window_standings`, ACCOUNTING.md); known-item retrieval checks declared sentinel work identities against deduplicated works. Explicit recursive all/any and separately conjoined declared gates preserve unknown and refuse mismatched result pins for composition. Gate status/evidence are assembly inputs, not evidence generated here; no evaluator supplies scientific sufficiency. Ledger ML-0033–0036 admits the file and its existing accounting/core dependencies.

- **Stopping admission/bindings (2c-3b):** The existing amendment collaborator checks schema shape and pure evaluator bindings before draft/amendment admission; thin approval wiring repeats the check on the stored revision. Refusals name the rule and reason. Schema-reviewed-only families remain reviewed; statistical recall, diminishing-return thresholds, counterevidence rules and screening/both sentinels have no implemented automatic evaluator and are refused. Pure profile bindings preserve expressions, gates, prerequisites and parameters; reviewed rules have no automatic evaluator. The known-item retrieval binding requires the exact declared sentinel artifact reference before calling the 3a evaluator. Ledger ML-0037–0045 admits the support dependency and its transitive reach.

- **Additive vocabulary and reuse (2c-3b2):** Closed descriptive parameters declare no stopping predicate. Coverage requires a positive minimum and an explicit invocation scope; it remains an E-4 prerequisite beside coverage-integrity and sufficiency requirements. Both bind at the existing admission/approval boundaries. Pure profile composition may consume the Router's inventory snapshot and recorded G-1 standing to reuse current/compatible rule results with matching topic/protocol pins, retaining original contexts. Incompatible or unknown-standing results are excluded from composition but retained, with their original contexts, in the dossier's `dropped` list (6b1′), so affected expression leaves are unknown until explicit current evaluation. Gate inputs require exact current pins; gate production/validation and sufficiency authority remain 2d/2e/operator. Router fixtures exercise stopping-protocol versioning, incompatible invalidation, current re-evaluation and compatible reuse; no Router surface or dependency is added.

- **Research-state views (2c-4b):** Pure `gen2/accounting/views.py` composes the typed inventory read into coverage and depth. The view code is retained at `4a052892` and returns with its consumer, the task 2g export assembler. `BranchLink` lives beside `WindowPin` in `gen2/accounting/stopping.py`. Coverage retains four units, all attempted-window capture standings/reasons, exact observations/search identities and separate recorded G-1 standing. Branch coverage consumes explicit supplied snapshot links only; missing links/windows remain unknown. Depth retains exact semantic lineage, dated lifecycle history/active records, branch and contradiction histories including unresolved/competing records, recorded impacts and reopenings. The caller supplies the date; G-1 reflects the supplied snapshot. No clock, writes, provider calls, sufficiency predicate or new Router wiring. The original oracles remain in `gen2/tests/test_research_views.py` at that revision. DEBT-080 retires the 27 2C4B view rows in the archived inventory at `7e7d902f`.

- **Durable branch/window provenance (2d-2 / DEBT-032):** The existing `Assessments` collaborator admits optional outcome/1 `branch_windows` proposals only from contract-admitted primary invocations. It validates the exact same-topic branch registry identity and a real same-topic contract-admitted research-pass window, then appends Router invocation/operation/date attribution inside the existing commit fence. Ordered DDL retains and binds the record. `Router.coverage_snapshot` captures the inventory, admitted `BranchLink` operands and `WindowPin` revisions derived from each window's exact durable invocation/contract in one snapshot; view computation occurs after it returns. Missing/unverified provenance stays unknown. Pure fixture links/pins confer no authority for dossier assembly. Ledger ML-0057–0062 admits only the existing pure view types and their transitive reach; no arithmetic writer, provider authority or scientific verdict is added.

## Decision layer (DecisionProvider: Jev primary, LLM fallback)
- **Definition:** typed selection among enumerated options with criteria embedded in pinned, versioned questions; every call runs under a full DecisionSpec (class, provider, model/version, primitive semantics, question version, input-builder version, protocol, action-policy version).
- **Owns:** nothing autonomously. It answers; the router's policy acts.
- **Produces:** decision receipts — inputs, provider response (raw digest retained at the station/adapter boundary), policy, authorization, action, outcome; provider-specific uncertainty in provider-specific form (an LLM label never carries an invented probability).
- **Must never:** generate options; re-fetch evidence; see free prose it must trust (snapshots are code-assembled; retrieved text is data, never instructions); write state; carry governance authority; let fallback inherit Jev's qualification or pool uncertainty statistics across providers; default a missing confidence to a pass; act above advisory in any class that has not passed provider+class-specific held-out evaluation and shadow traffic (initial rollout: screening in shadow, method-selection advisory — nothing else).
- **Checked by:** Gate A; the §3.6 replay audit; blind-sample calibration protocol; pre-authority adversarial tests (altered distributions, mismatched policy versions, revoked qualifications ⇒ rejection or visible control incident).

## Primary agent (per-station frontier LLM)
- **Definition:** the research-judgment seat.
- **Owns:** reading evidence (action-bearing evidence raw, per SRC-106); relevance/confidence judgment within the protocol; integration and synthesis drafting; proposing typed transitions, obligations (inside templates), method designs (inside coherent templates), reframes, and semantic trigger observations.
- **Produces:** typed RPC proposals; recorded assessments with provenance; deviation self-reports in completion reports.
- **Must never:** write state directly; verify its own claims; expand scope; prune approved questions; author its own calibration labels.
- **Checked by:** Gate A; producer/verifier separation enforced at commit; facet audit (fresh-context, non-author).

## Secondary/delegate agents
- **Definition:** cheaper-model workers (discovery, extraction packets, librarian work); the counter-argument seat is a fresh *primary-class* invocation, not a secondary.
- **Owns:** producing candidate material and packets.
- **Produces:** extraction packets with locators; discovery results through the gateway only.
- **Must never:** hold evidence-write capability; make final judgments; have their unverified characterizations treated as rejection records.
- **Checked by:** Gate A; supervisor structural checks (packet schema, completeness fields, receipts).

## Verifier
- **Definition:** a separate invocation with its own capability, per claim.
- **Owns:** independent re-access of cited content; the claim-vs-source check at a recorded access tier.
- **Produces:** verification receipts binding claim revision, source version, spans, content hash, access tier, acquisition/extraction lineage, invocation identities.
- **Must never:** be the producer's invocation; certify above its access tier (abstract check ≠ full-text verification); rely on the producer's extraction; average disagreements (disagreement ⇒ typed adjudication hold).
- **Checked by:** Gate A; commit-time role-separation enforcement; sampled re-verification.

## Tier-0 checker (NLI, local)
- **Definition:** claim-vs-span entailment screen; runs after exact quote byte-matching, never instead of it.
- **Owns:** nothing. Screens and alarms.
- **Produces:** pass/alarm signals with versioned checker identity; quarantines quotes (not sources) pending re-capture/adjudication.
- **Must never:** promote a claim; gate load-bearing claims in place of verification; be trusted on numerics/negation without the independent checks; auto-tighten thresholds on regression (re-evaluate/narrow/suspend instead).
- **Checked by:** Gate A; sampled false-pass audits with denominators (numeric/negation/context traps).

## Gateway
- **Definition:** the only door to external research sources — licensed, metered, logged, provenance-carrying.
- **Owns:** lane dispatch, budgets/breakers, coverage facts, licensing/provenance fields, retrieval-event capture.
- **Produces:** records with provenance and coverage vocabulary (`searched_ok`/`searched_empty`/`provider_unavailable`/`auth_failed` — with their narrow meanings); call logs with invocation IDs.
- **Must never:** be bypassed by direct API calls from agents; report a failed secrets read as "no key configured" (a dated `secrets backend failing` capability fact instead — the 2026-09-21..24 vault outage is the fixture); translate unparseable payloads into zero results; let two different requests share a request identity.
- **Checked by:** Gate A; the repaired-defect regression fixtures (breaker persistence, budget ownership, SIGTERM, correlation IDs, request identity, payload validation, server-side policy).

## Exporter
*Operator ruling 2026-09-26: this entry replaces "Projector / publication" and adopts the 0c/0c-repair export amendment (proposed in §6 of the former EXPORT-SINKS.md, as refined by Astra's 0c reviews), minus everything specific to one deployment. External export is one standard API that any database connects to; no store is built in, and none gets its own path.*
- **Definition:** the outbox consumer that delivers each approved export manifest's bundle through the one connector contract to every connector the manifest names, identically for every connector (`docs/gen2/EXPORT-API.md`). An export is of the exact approved revision — its approved revision *is* its source revision — not merely of work that carries an approval id. Connectors are named by the operator and closed by type: the core ships the reference types `sql`, `jsonl_file` and `webhook`; a connector for any other database is an `extension`, reviewed code that lives outside the core and is never named in it.
- **Owns:** delivery ordered by the pair (generation, options revision), with equal-pair replay decided by the immutable manifest id and bundle content hash; per-connector delivery receipts, including the reconciliation of an `outcome_unknown` attempt by re-sending; the export bundle, assembled by code from committed state. Its authoritative records (delivery receipts, connector watermarks) are persisted through the router's controlled write interface; this ownership grants no direct store writes. The manifests themselves are the router's outbox commits.
- **Produces:** `export-delivery-receipt/2` per connector per attempt; the export delivery status the freshness envelope reports per connector.
- **Must never:** read research back from a connector or any external database, or serve any engine read (research retrieval, accepted evidence, status) from one — engine readers read the local record; overwrite newer material with an old retry; export unapproved work; change completion or surveillance because a delivery failed or its outcome is unknown (delivery status is still reported per connector: three independent facts — completion at revision R / export delivery / currency at T); count an unknown outcome as delivered, failed or zero; deliver source content unless the record says that exact exported content or provenance member may be redistributed, keeping its licence and attribution obligations; give one connector a different document or a different contract because of its type.
- **Checked by:** Gate A; the store's outbox, receipt and watermark constraints; export fixtures for re-delivery, equal-pair replay after a lost receipt (acknowledged without a rewrite; conflicting content refused as a conflict), stale ordering pairs, ignored tombstones, unknown outcomes, partial-count fidelity, licence omission, an undeclared connector type, and the binding of the publication approval to exported content; the webhook receiver acceptance cases (`EXPORT-API.md` §6.3); the standing review-process rule (review bundles pin hashes + corpus-access manifests).

## Operator
- **T7 launch ending and entrance (2e1 4b-ii-b):** `DockerCLI.run` classifies the collected log, fixture record and runner exit code with `rejection.classify` and stages one `rejection.usage_record`, keeping the disposition in `docker-complete.json`; by default, `manifest_gate` refuses unless the manifest is `supervision: supervised` with a pinned qualification reference whose claimed state is `qualified` or, as the sole exception, `rejection_experiment` (seam e; DEPLOYMENT-CONTRACT §4.2, operator ruling 2026-11-22). For an operator-released pre-record fixture capture only, an explicit constructor argument accepts a supervised manifest with a present null qualification state, a pinned capture claim and matching explicit null plan origin. This path grants no deployment or admission authority. The experiment claim serves only §4.2's one bound invocation and is never a `qualified` claim; the backend refuses a plan whose experiment marking differs from its manifest's state. Passing this gate, the authorization and loading the record prove nothing about DEBT-004: the independent verifier alone judges the genuine-rejection receipt, and DEBT-004 stays open until it accepts one. Offline dual-witness tests use the fixture handler and hand-authored access rows; the real-runner witness stays with T10/Q11, and the supervisor hook stays closed until its observers are wired.
- **T8 host package (2f prerequisite):** `deploy/gen2/live/` supplies pinned offline image recipes, recipient-only Compose injection, N01–N05 and the single-process log relay. T9 alone may build/start/probe. The Q driver consumes a protected original-identity plan, pairs denial with independent live controls and retains routes; it emits no qualification. The operational verifier owns host/child/alias/IPv6/transit inspection and the Q1/Q2 VM trigger. The wrapper consumes prompt.md/input.json and writes judgment.json; trusted workflow assembly still owns outcome.json and Router authority.
- **T6 offline fixture boundary (2f isolation prerequisite):** `deploy/gen2/live/runner.py` accepts only the pinned three-file dummy seed, a bounded fixed prompt and a clean exec environment. The finite model/source responders and Q tool payload grant neither productive dispatch nor capture/persistence ACK authority. The source adapter is baked into the offline gateway only; no engine imports it. Pure tests cover protocol and file refusals; actual pinned-runner behaviour, independent observers and retained end evidence remain T9/T10/Q11 gates, with DEBT-004/053/055 open.
- **Definition:** the human authority.
- **Owns:** scope, framing and reframes, obligation and rating approval, phase transitions, completion, retirement, merges to main, anything contested; which export connectors are enabled and what each topic exports (operator ruling 2026-09-26).
- **Interface guarantees owed to the operator:** typed holds with owners and deadlines; status that answers why every waiting item waits; dated capability facts with transition alerts; dossiers that permanently carry their evidence; blind-sample protocol so advisory recommendations don't anchor the labels.

**T3 / 2e1 3b-i:** Dispatch implements the safety-retention contract above.
Its trusted rejection reader names the original execution record and raw
artifacts; one transaction admits artifacts, result, capability fact and hold.
It calls the existing capability projection, preserving its retained observation
history and newest-observation ordering. D1's late-rejection projection changes
remain deferred to DEBT-055. Only the existing lifecycle records FAILED after
persistence ACK; dispatch never reopens or reconciles an invocation. No live
authority is wired; route-wide rejection blocking and remediation belong to T4.

**T12-A:** `record_dossier` authenticates a running checkpoint and current
lease/pins for a new native dossier; replay authenticates identity and returns
its original row. `topic_records` is a trusted station read over fixed families,
with topic-scoped retrieval/work links, versioned briefs and one named dossier
revision including its stored body/gates. It changes no dossier capture/hash.
`search_proposals` are validated primary proposals retained only in the payload;
`policy.executors` carries hash-pinned prompts and explicit execution bounds.
The fixed read families include `scoping_reports` for T14's scoping view; its `topic_id` key scopes full report bodies without adding them to dossier captures.

**T4a:** Dispatch derives the retained-rejection blocker from immutable result
history, keyed by trusted deployment/provider identities, outside topic, run,
policy, manifest and credential versions. Admission and final-start transactions
apply it independently of the spending stop and current capability projection.

**T4b:** The existing operator-role `apply_operator_decision` surface records
provider-auth remediation in append-only dispatch audits, bound to one rejection
and retained reviewed evidence. Only its approved manifest/credential/qualification
pins release that rejection; generic hold clearance and unknown-U stops are separate.
