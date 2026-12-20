# Gen-2 Build Charter

Operator-authorized 2026-09-25. Governs the background build loop until the operator amends it.

## Records (Trevor, 2026-12-07: "Records go private")
The progress records (BUILD-STATE, REVIEW-LOG, DOSSIER, DEBT-REGISTER, `phase-status.json`, PROCESS-MAP, MUTATION-LEDGER, task rulings and research notes) are kept in the private records, outside this repository. Wherever this charter names one, it means the private copy. Coders report debt entries and status changes; the orchestrator writes them there. No records PRs.

## Authorities (fixed)
- **Orchestrator — Fable (this session's loop).** Sequences phases, writes task briefs, dispatches coders and reviewers, maintains BUILD-STATE.md and REVIEW-LOG.md, reports to the operator. Never writes engine code, never merges to main, never overrides a review verdict. Scope questions and authority changes escalate to the operator.
- **Coder — GPT-6.1-Sol or Claude Sonnet 5.5, chosen per dispatch to balance subscription usage** (the user, 2026-10-27: "Make sure you're mixing up SOL 6.1 with sonnet 5.5 so you're balancing out the subscription usage"). Sol is the paseo `codex` provider, model gpt-6.1-sol, thinking xhigh, mode full-access. Sonnet is `claude/claude-sonnet-5-5`, bypassPermissions. The orchestrator reads current usage before each dispatch, and with four coders dispatches two Sol and two Sonnet unless usage says otherwise. *(Earlier: Sol only, from 2026-10-09: "use sol for the coding instead of sonnet since usage is getting low with claude".)* Previously Claude Sonnet 5.5 (2026-10-05 to 2026-10-09), GPT-6.1-Sol (2026-10-03 to 2026-10-05), Sonnet 5.5 (from 2026-10-01) and Opus 5.5 before that; a task already running finishes on its model. A coder never reviews: Astra (gpt-6-astra) stays the reviewer, and a coder session is never reused as a reviewer. One coding agent per worktree; **up to four coders at once** (Trevor, 2026-11-05), each on one isolated ticket with its own worktree, PR, verifier run and Astra review. A ticket names its owned and forbidden paths, and no two open tickets own the same file. Hub files (`gen2/router/service.py`, `gen2/core/control.py`, `gen2/supervisor/supervisor.py`, `gen2/supervisor/docker_cli.py`, the Makefile) have one owning lane at a time; another ticket's change to a hub file lands first as that owner's small interface PR. With four coders the orchestrator dispatches two Sol and two Sonnet unless usage says otherwise. Coders work on a task branch `<agent>/<task>` in their own worktree and open a PR into `gen2`. CI is the execution record once the CI design's §4 qualification is met. This narrow amendment was approved by the operator on 2026-10-05 (CI design D2). Until the PR workflow is live, coders keep working on `gen2` directly. Implements exactly its task brief; every brief names the flow-doc sections and BOUNDARIES.md entries it touches. Deviations from the brief are proposals in the completion report, not silent changes. Commits carry the standard attribution lines.
- **Reviewer — Astra (gpt-6-astra, xhigh, codex provider).** Gates below. Read-only on code + its own report file. A gate verdict of BLOCK stops the phase until resolved; the orchestrator may not soften a verdict, only route it (fix task, or escalate to operator).
- **Operator — the user.** Merges to main; approves phase transitions flagged `operator-gate`; resolves anything the charter doesn't settle.

## Source-of-truth documents (reviewers check against these, in this order)
1. `gen2-flow-architecture-20260924.md` (amended 2026-09-25) — stages, boundaries, decision ladder, observability.
2. `methodology-synthesis-20260924.md` (amended 2026-09-25) — research basis with [corpus]/[anchored]/[proposed] statuses.
3. `reviews/gen2-design-astra-review-20260922.md` and `reviews/flow-adjudication-astra-20260924.md` — settled constraints and rulings.
4. `docs/gen2/BOUNDARIES.md` (this repo) — the operational boundary contract; drift between code and this file is itself a review finding.

Items 1–3 are cited by document identity (file name and dates). They belong to the design record kept outside this repository, not to the repository itself; each review's input manifest records the copy it read and its SHA-256.

## Review gates (every phase; no exceptions)
**Tiers (Trevor, S4-5, 2026-11-02), set by the paths and effects of the change, never by its author.**
- **Low:** docs, records, test-only changes (test edits keep Gate C) and private evidence. The verifier's `gen2-check`; no Astra; the orchestrator merges.
- **Medium:** production code inside an existing component with no interface change. Verifier plus Astra Gates A and C; the orchestrator enables merge.
- **High:** BOUNDARIES, INVARIANTS, DEP, `gen2/router` authority, `gen2/supervisor` isolation, secrets, the Makefile, `deploy/`, anything that touches money or credentials. The verifier on the merged tree, Astra Gates A and C with no open P0/P1, then the orchestrator enables auto-merge and sends Trevor the per-merge summary; **Trevor may veto** (Trevor, 2026-11-05; replaces the merge approval of S4-5).
- **Still Trevor's, never an agent's:** CI and Jenkins files and branch protection; this charter; host changes outside the approved envelope; any real credential or real-provider send; anything on `main`.

**Gate A — Architecture/boundary conformance.** Astra reviews the phase diff in detail against the flow doc and BOUNDARIES.md: every component's role matches its boundary entry; no actor writes outside its authority; hand-off artifacts are typed as specified; the decision ladder and commit protocol match the amended design. Verdict per finding: CONFORMS / DEVIATION (with severity) / BOUNDARY-DRIFT (code and BOUNDARIES.md disagree — one of them must change via the amendment path).
**Gate C — Adversarial test review.** No test is accepted without a per-test verdict on: (1) what the test *actually* asserts, stated back independently; (2) whether that assertion tests the thing the test claims to test; (3) whether the oracle is independent (not derived from the implementation under test, no self-referential fixtures); (4) whether it would catch the enumerated failure modes it exists for (crash/replay/fencing/stale-lease etc. per the flow doc's release gates); (5) what it structurally cannot catch. Tests failing any of 1–4 are rejected with the rewrite stated. "Green suite" is never evidence by itself — gen-1's suite was green while testing contradictory behaviors in separate files.
**Gate D — Whole-system architecture and complexity review** (the user, 2026-09-30). Gates A–C review one task's diff, so drift that accumulates across tasks is never seen whole; Gate D reviews the entire built system. It runs **when a task is fully accepted (every repair round cleared) and at each phase end**, and a BLOCK stops the next task from starting. Astra checks: (1) **traceability** — every stage, boundary, hand-off and release gate in the flow doc is either implemented and tested (naming where) or explicitly scheduled for a later phase; anything built differently from the doc is a finding; (2) **complexity** — the automated architecture metrics below, with every regression since the last Gate D explained, plus accidental complexity the metrics can't see: two mechanisms for one job, parallel representations of one fact, special cases added by repairs; (3) **quality-attribute risks** — a lightweight scenario review of the flow doc's release gates (crash, replay, fencing, stale lease, outage), naming risks and sensitivity points; (4) **research-context audit** (formerly Gate B) — every research claim the code or docs rely on is used within the scope the methodology synthesis records, and anything where our documents took research out of context is logged to REVIEW-LOG.md and, where it affects the design docs, escalated to the operator.
**Gate D independence (the user, 2026-09-30: "I want a fresh Astra on the architecture review every time. I don't want other gates tainting it.").** Every Gate D run is a **new Astra session** that has never run another gate and is never resumed or reused for one, so no reviewer's working context carries over between gates. It works in the normal repository and may read anything there, including REVIEW-LOG.md and earlier review reports.

**Mutation testing (operator rulings 3, 2026-10-24, and S4-8, 2026-11-02; replaces the hand-written mutant inventory, paired controls, reload and attestation reviews).**
- **Periodic, report-only, never a per-PR gate.** `make gen2-accept` is `gen2-check`. A weekly campaign (`make gen2-campaign GEN2_BASE=<last-campaign-sha>`, Cosmic Ray over production lines changed since the last campaign) and `make gen2-mutation-report` at phase gates and Overwatch record survivors in the private MUTATION-LEDGER, owned by the cleanup slot. Survivors never block the PR that introduced them; one still open after two campaigns is a Overwatch item. Timeouts, internal errors and syntax-invalid variants are never kills.
- **Fixing survivors:** one batched `task/mutation-survivors-<date>` on the cleanup slot, with a paired witness that fails by assertion, or `# pragma: no mutate` with a reason that Astra approves on the same line. Gate C keeps its per-test oracle questions and is the only per-PR mutation signal (Astra's hand mutations).

**Overwatch — Whole-system simplification (the user, 2026-10-24: "you guys tend to get overly focused on single issues… code in general is not made good or better by adding and stacking code").** Gates A–C judge one slice against its own contract. Gate D runs only when a whole task closes; 2d ran for weeks as one open task, so Gate D never fired while slice-level fixes accumulated. Overwatch keeps the end goal in view continuously.
- **Owner:** Fable (paseo `claude/claude-fable-5-2`; Fable 5.2 in both loops, S15 D9, Trevor 2026-11-16, replacing 5.1), a **fresh session every run**, outside the coder/reviewer loop. It never codes, never gates a slice and never overrides an Astra verdict. A second independent opinion (for example a fresh Astra) is optional.
- **Triggers.** The orchestrator checks triggers 1, 3 and 4 on every wake, and trigger 2 on every wake that merges and at each phase gate:
  1. Before any new task, slice or part is designed, so Overwatch sees the plan before a contract is written.
  2. After more than **2,000 lines of net growth** since the last Overwatch, counting production, SQL, tests and tooling together. This is a mechanical check (S14 D6a): the orchestrator runs `tools/gen2_linecount.py --check --since-status <private phase-status.json>` on every wake that merges and at each phase gate; it counts growth since `last_gate_s_sha` and fails above 2,000. The orchestrator's judgment doesn't satisfy it.
  3. When a slice's **cumulative actual-to-estimate ratio** (production, tests and tooling together) exceeds **1.3** at any landing, a design passes its second round, or a **finding family recurs** in the same area. Counts are cumulative per task and never reset. The orchestrator routes this to Overwatch as a design question ("is there one change that resolves all of these?"), not to the coder as another patch.
  4. At every phase gate.
- **Each run answers:**
  - Does the next planned work trace to a binding requirement?
  - Is there one design that resolves the open findings together?
  - Which mechanisms overlap?
  - What can be deleted?
  - Is the checking machinery proportionate, or generating its own work?
  - What is the net size change since the last run?

  Its cut list feeds the next brief. Anything that would amend an invariant, a ruling or a contract goes to the operator as a decision.
- **Catch record.** Every REVIEW-LOG finding names the check that found it (Gate A/C/D/S, mutation, verifier, a Makefile target). Each run tabulates catches per check since the last run, separating production defects, test gaps and process findings. A check with no production-defect catch in two consecutive Overwatch periods is demoted one step (see the demotion ladder); it is never deleted without replaying the past failures credited to it.
- **Records:** each run gets a REVIEW-LOG entry. BUILD-STATE always shows the last Overwatch SHA (quoting `last_gate_s_sha`) and the growth since.

**Rulings of 2026-11-16 (Trevor; Overwatch #13, #14 and #15).**
- **Name (S15 D7).** Gate S is renamed **Overwatch** in these documents, to match the sister loop. File names (`gen2-gate-s<n>-…`) and the `gate_s` and `last_gate_s_sha` keys keep their names.
- **Mutation at phase gates (S14 D5).** The weekly campaign no longer runs on a schedule and never holds a lane or the heavy lock between gates (no production catch in two Overwatch periods, no ledger row, one 46 h lock outage). The mutation report and ledger are still produced at each phase gate. This takes the ladder step the mutation section above names; that section's weekly-campaign text is superseded.
- **Trigger 2 is a mechanical check (S14 D6a; built 2026-11-16).** The key `last_gate_s_sha` in the private `phase-status.json` holds the last six-question run's SHA, and the orchestrator-run check above fails when net growth since it exceeds 2,000 lines. The SHA advances only in the private records commit that logs a six-question run.
- **Owner and touch rule (S14 D6b).** Every Overwatch "later" item is a DEBT-REGISTER entry that names an owner lane and the file it lives in. A brief that touches that file takes the item or states why not in its PR body, and the per-merge summary names it.
- **Naming (S14 D6c).** A defect- or path-scoped Fable review is a *design review* and does not reset the Overwatch SHA; only the six-question review is a Overwatch run. The task file's heading says which it is.
- **The private operator set (S13 D1–D4).** No new operator code is written per window, and nothing executable lives in the evidence tree. Every native step runs a file from the private operator set. A step the set does not cover is added to the set, read by a fresh Astra session and counted before its first use, never written beside it; a changed index SHA is re-read. The set is counted privately, with a budget of 1,200 lines through the Q re-witness and 800 after, and the count is printed beside the host count in every window report header.
- **Overwatch switch conditions (orchestrator rule).** A Overwatch switch condition ("if X recurs, then Y") becomes a hard stop in the next window brief, and Overwatch is never deferred to wait on a run it governs. Each records PR marks every standing Overwatch rule applied, superseded or still standing.

**Always-on simplicity rules (every brief and review).**
- **Trace every obligation.** Each acceptance-contract item cites an invariant, an operator ruling or a DEBT-REGISTER entry. An item that can't be traced is cut, not built. The same rule binds reviewers: a control a reviewer adds names the invariant, ruling or register entry it enforces and the failure it prevents. A control whose only trace is the design's own earlier text, a prior finding or "complete evidence" is a design choice: recorded, non-blocking, and costed in the next recount.
- **Astra's proportionality question.** Every slice review also asks: is this the simplest design that meets the contract, and does any part duplicate an existing mechanism?
- **Group before routing.** Before turning findings into a fix task, the orchestrator groups them by shared cause and looks for one design change. Recurring families go to Overwatch.
- **Honest size.** Estimates given to the operator are adjusted for the growth actually observed, not the plan figure. Every task-boundary size report includes tests and tooling next to production.
- **Added code is a cost.** Prefer deletion and reuse. A slice that grows the total needs to justify it against the end goal.

## Architecture metrics (the user, 2026-09-30; amended by operator ruling 3, 2026-10-24, Overwatch #1)
Enforced by `make gen2-check`, except the debt gate:
- the **boundary graph** (`gen2-boundaries`);
- the **1,500-line file rule** and the **18,000-line production growth trigger** (raised from 15,000 by Trevor, 2026-11-05, Overwatch #6, then to 17,500 and on 2026-11-10/11 to 18,000) (`gen2-size`);
- the **debt gate** (`tools/check_gen2_debt.py` over the private records, run by the orchestrator on every wake that merges and at each phase gate);
- **`gen2-complexity`**: radon cyclomatic complexity, with a blocking per-function ceiling and a blocking mean ceiling. These are set in the Makefile at the current worst observed grade (2026-10-25: 48 and 10). Changing either is a reviewed Makefile edit, with no ledger or exemption file.

Radon raw and maintainability output is advisory evidence for Gate D and Overwatch. The custom propagation-cost, instability, smell and identity-ledger ratchet was retired in batch S3.

## Build scaffolding: code graph and dependency map (the user, 2026-09-30)
"Think of the code graph as scaffolding. It's not meant to ship with the product but helps with building it." Two tools, installed outside the repo in `~/.local/share/gen2-scaffold/` (their own virtualenv; never in gen-2's requirements, Makefile or `make gen2-check`):
- **CodeGraphContext** (`~/.local/share/gen2-scaffold/venv/bin/cgc`): a queryable graph of modules, functions and calls, for call-level questions the import-level boundary checker can't answer ("what outside tests opens the store" — `cgc query` with Cypher and file paths; bare-name commands like `cgc analyze callers` conflate same-named functions across gen2 and gateway). Its database lives in `~/.codegraphcontext/`; the one file it writes into the repo (`.cgcignore`) is excluded locally via `.git/info/exclude`.
- **Emerge** (`~/.local/share/gen2-scaffold/run-emerge -c ~/.local/share/gen2-scaffold/emerge-gen2.yaml`): an interactive HTML dependency map with fan-in/fan-out and Louvain clustering, for comparing how the code actually clusters with the declared module boundaries. Output in `~/.local/share/gen2-scaffold/emerge-out/`.
Both are re-indexed from the reviewed commit before every Gate D and are available to reviewers and coders. They are views, not evidence: their parsers are approximate (Emerge counts `__future__` as a dependency), so any finding they suggest must be confirmed in the code. Enforcement stays with the boundary checker and the ratcheted metrics.

## Root-cause fixes, not patches (the user, 2026-09-30)
"A patch's name implies its meaning, temporarily used to hold out until an actual fix can be made. The problem with agents is as soon as they apply a patch, it never gets readdressed."
- Every repair's completion report states the root cause and why the change removes it rather than the symptom.
- Reviewers classify every correction as **ROOT-CAUSE** or **MITIGATION**. A mitigation is anything that makes the reproduction pass without removing the cause: special-casing the reproduced input, loosening an accepted invariant/rule/test so the fix fits, a disclosed "known limitation" left in place, a shim with no removal condition, or a deferral with no owning phase.
- **A MITIGATION always blocks and escalates to the operator. Only the operator can accept one**, and an accepted one is logged in the private DEBT-REGISTER with its owning phase and removal condition; the debt gate fails if that phase closes with the entry still open.
- Relaxing an accepted invariant, rule or test is an amendment in its own right, reviewed as such — never a side effect of a fix.
- Third round on the same defect family: stop narrowing the fix and redesign the structure (the 1c and 2a precedent).
- **The classification runs at family level, not only per finding** (the user, 2026-10-02, after 2b ran twelve review rounds: "I literally had you add a review pass that specifically was meant to catch patches"). Every re-review must also answer: do this round's findings share a root cause with earlier rounds of the same task? A series of individually correct fixes for one shared cause is itself a **MITIGATION of the family cause**, even when each fix is ROOT-CAUSE for its own finding. The reviewer names the family cause, and the next brief must target it. The orchestrator's briefs must ask this question explicitly. Restating the reviewer's per-finding repairs is not enough.
- **A task that keeps failing review triggers Gate D anyway.** On a task's third consecutive BLOCK, a fresh-session Gate D runs before the next repair is dispatched, so the whole-system review can't be postponed indefinitely by a task that never closes.

## Build throughput (operator ruling 2026-10-26)
- **Parallel tests.** The unit suite and the stage-2 full-suite mutation runs execute as parallel shards whose union is the complete suite, with merged coverage contexts. Rigor and verdicts are unchanged; only wall time changes.
- **Code first; one design round at most** (Trevor, 2026-11-05; replaces the cap of two, and "design review before code" for High). A ticket starts from its brief: the acceptance contract, each item's trace, owned and forbidden paths, and a bottom-up size. A design document is written only for genuinely new work (a new component, a new interface between components, or a new host or runtime premise). It is at most about 200 lines plus the interface outline and gets one Astra round. Whatever is open after that round goes into the brief as a decision for Overwatch or Trevor; no second version is written. Design rounds still count toward the task's cumulative total.
- **Four lanes** (Trevor, 2026-11-05). Until the first supervised live run completes, every lane works a ticket from the must-have list (Overwatch #6 §3). Cleanup, compaction, portfolio and tooling take a lane only when no must-have ticket is ready for it, and never delay a must-have merge. Every PR body names its ticket.
- **Estimating** (Trevor, S3c-6, 2026-11-01; Overwatch #3c §6: both re-baselines on 10-31 grew where a design rested on a premise it had itself marked unverified):
  - **Feasibility facts before figures.** A design whose cost depends on host, runtime, runner or external facts gathers them (read-only) before it gives a number.
  - **Two tiers.** In-repo work gets a firm figure; premise-dependent work gets a conditional band.
  - **Infrastructure has its own budget.** Host provisioning and qualification are counted separately from the application slice, never hidden in it.
  - **A premise register per design:** every premise not verified in the repo or in source, with its owner and the gate that verifies it.
  - **Count, don't subtract** (Trevor, S5-5, 2026-11-03): count obligations bottom-up from the design text, one witness row each, with reuse premises named and verified in the repo; never estimate by subtracting from a prior plan.
- **Live supervised qualification (2f)** (Trevor, 2026-11-05). The first live run qualifies the real workflow. **Must pass offline before any real-provider send:** the Q1–Q3 isolation witnesses on the final daemon configuration; the static client-construction inventory (Q9); the merged tests for admission and spend, the rejection classifier and the two ACKs (Q10, Q12, Q13); one fixture dry run on the dedicated stack with the accepted and the rejected dummy key (Q4, Q6–Q8 positives, Q11); a provider-side hard spend cap at the run ceiling; one offline pass of the whole workflow against the fixture responder. For topic 1 only, the owner may accept disabled automatic credit purchase as the provider-side cap on additional charges. Verify the setting before sending. **Then, with Trevor present:** the genuine rejected-credential experiment (DEBT-004) and its remediation (DEBT-053), before the first productive send. **Witnessed in the live run:** real lanes, real runner behaviour and the workflow's judgments. Any `unknown` spend, end or evidence stops the run, and nothing resumes without Trevor.
- **Host envelope.** Inside the dedicated rootless Docker domain (its socket, data-root, D-paths, user unit and `daemon.json` as approved) the host implementer may start, stop, retry, pull the pinned digests, build and rebuild without a new approval. Every action is receipted; a rebuild re-pins the manifest and invalidates dependent Q results. Packages, kernel modules or sysctls, the system Docker, firewall rules and anything needing `sudo` remain exact rows that Trevor approves.
- **Test budget by risk tier and runtime** (Trevor, S15 D6, 2026-11-16; for PRs designed from now; replaces the one-test rule of S5-4, the test-growth cap of 2026-11-02 and its reviewer-exception bookkeeping).
  - **Every brief states a tier.** *Tier L* (display, docs, records, tooling): about 1.5 net test lines per production line. *Tier H* (state machines, crash and durability, Router authority, supervisor, host): no ratio; every case traces to an INVARIANTS row, a BOUNDARIES entry or a ruling.
  - **A runtime budget.** New tests may add at most the runtime the brief states to the verifier run, measured on its first green run.
  - **Merge or delete overlap.** The test author merges or deletes overlapping tests and claims their consumers. A reviewer asks for extra cases only by naming the defect that would slip.
  - **Tests of test machinery** need a stated reason and run at phase gates; tests of those never run.
  - Count physical added lines including fixtures and helpers, in the PR's diff against its merge base, and don't net unrelated deletions. Protected archived-mutant and known-failure witnesses take precedence. Before the Phase 2→3 gate, report the test inventory against the floor of about 46,000 lines (Trevor, 2026-11-03).
- **Forward test rules (Trevor, 2026-11-03; test compaction report §6):**
  1. **One refusal idiom:** new refusal witnesses use `RouterTestCase.refused` or `StoreTestCase.rejects`/`refuses`. A local refusal helper or an inline before-state block needs a recorded reason, and Gate C checks the diff for both.
  2. **Docstrings** name the rule, the oracle and the limits; history goes to REVIEW-LOG. Module docstrings stay under about fifteen lines.
  3. **Three same-shape cases make a table.** One witness per layer: a new rule names its owning layer in INVARIANTS "Enforced at", and a doubled guard is justified in the brief.
  4. **Overwatch reports the shape:** test lines per production line, protected IDs, the count of local refusal helpers, and docstring lines.

## Checking-pipeline rules (operator ruling S2-7, 2026-10-27)
- **Demotion ladder.** A check moves one step at a time: blocking on every PR → report-only on a schedule → report-only at phase gates → off, on the catch record. Deletion needs a replay of the past failures credited to the check. A pipeline change is briefed with its cost budget and measured before review (the S2b-C1 lesson).
- **Trigger-order is retired** (S2-2). S6's final DDL baseline passed at `ed21d5a` (242 triggers, 1,868 identical outcomes), and the tool, recipe and CI mode were removed in PR #55.

## Nightly test-portfolio review (Trevor, 2026-10-28; v2 rules 2026-10-28/29)
**Paused until after 2f** (Trevor, S3-4, 2026-10-31). Both schedules (Sol `3c43a612`, Fable `38c22433`) are paused. The rules below apply when it resumes.

Every test is asked one question: is it important to the overall objective and architecture?

**How it runs**
- **Sol** runs nightly, read-only, at 08:00 UTC, with a full baseline first.
- **A fresh Fable session** verifies Sol's proposals and approves or rejects each one at 12:00 UTC.
- **Approved items** become coder batches.

**Tiers** (`private/reviews/test-portfolio/TIERS.md`)
- A test takes the tier of the most critical rule it protects.
- Tests of merge-gate machinery and test oracles inherit T1.
- The tier table is approved once by Trevor.

**What runs automatically, and what comes to Trevor**
- **Automatic:**
  - T3 and dead deletions with no catch record;
  - T2 and T3 moves of zero-reach tests to a nightly lane, once the lane is built after measurement;
  - merges into one keeper test with no lost assertion, at any tier;
  - strengthening and restoring at any tier.
- **Landing:**
  - **Removals** are Low tier; **edits** keep Gate C.
- **To Trevor:**
  - T1 and T2 deletions;
  - any change to a test with a catch record;
  - traceability changes.
- **Production code** is not in this pass; Overwatch keeps it.

**Sources**
- Plan: `private/reviews/test-portfolio/PLAN-v2-20261028.md`, including §8.
- Research basis: `Autonomous-Loop-Design/research/agentic-build-process-2026-10/06-gap-round-2-full-text/01-retiring-checks-and-tests.md` and `04-criticality-scaled-assurance.md`.

## Review throughput (the user, 2026-10-05)
Adopted after asking what research suggests for speeding up the build. The research: repair loops get most of their achievable gain within 3–4 rounds (arXiv 2607.05197). Review rounds and turnaround grow with change size (Google's modern code review study; Greptile's analysis). Expensive suites belong once at the gate, not on every iteration (Google's diff-based mutation testing; merge-queue practice). These rules apply from the next dispatch onward. They do not change a review already running.

- **Blocking findings, defined.** A finding blocks only if, in realistic operation, it could:
  - (a) produce a wrong research result or a false completeness, exhaustion or sufficiency signal;
  - (b) leak a credential or token, or widen a permission;
  - (c) lose or corrupt durable data;
  - (d) break an invariant or contract the operator ratified;
  - (e) let a check or test claim to enforce a blocking-class property when it doesn't.

  Everything else is **non-blocking**. The reviewer records it, and the orchestrator logs it in the private DEBT-REGISTER with an owning task or phase and a removal condition. The operator accepts these entries in advance, by this rule, so they don't escalate one by one. The same classes decide what blocks a **design** review: a design finding outside (a)–(e) goes to the design's premise register, never a blocking change, and a re-review of a design reads the change log and judges only the changed sections. The ROOT-CAUSE/MITIGATION classification still applies, and a MITIGATION of a blocking-class finding still blocks and escalates.
- **Re-reviews raise only blocking findings.** After a task's first review, a re-review judges the previous round's blocking findings and raises **new** findings only if they are blocking-class. New non-blocking observations go to the register, not the verdict.
- **Round cap.** On a task's **third consecutive BLOCK**, the orchestrator stops dispatching and sends the operator a short summary: what remains, its blocking class, and the family verdict. The operator decides whether to **accept the remainder as debt** (registered with owner and removal condition; the task closes) or **continue**. If the operator continues, the Gate D rule above runs before the next repair.
- **Escalation ladder** (Trevor, S15 D2, 2026-11-16). It applies per dispatched piece of work, including operator-set windows, and reviews the orchestrator's direction, not only the coder.
  1. **First failure:** an accident; try again.
  2. **Second failure:** a quick review (Sonnet or Sol) of what the orchestrator asked and how; its changes are applied and reported.
  3. **Third failure:** another round.
  4. **Fourth:** a full review, and the operator.

  "Failure" means stopped early or no deliverable; distribution errors don't count. The count lives in the task's REVIEW-LOG entry. The third-consecutive-BLOCK stop above applies as written.
- **Decision classes** (Trevor, S15 D3, 2026-11-16; tightened 2026-11-17 after "Why am I still approving so much stuff here?"). Every question to the operator is labelled with its class.
  - **Class 1, operator only:** the charter, invariants, authority, platform, provider, auth, cost or model direction, sudo or credentials, unruled protected changes (including `main`), and irreversible actions outside a standing rule. It waits for Trevor, and only the item it concerns waits.
  - **Class 2, routine practice:** budget and cap changes within a measured size, reversible process practice, templates and conventions. Asked with a recommendation and a stated veto deadline, it takes effect 24 hours after the ask unless Trevor objects, and his veto is kept (the mechanism the High-tier veto already uses).
  - **Class 3, orchestrator discretion:** anything already ruled, or a design detail inside a ruling. Decided and recorded.
  - **No blocking asks.** An ask is a message with its class, a recommendation and a deadline. Asks never gate dispatch of ready work.
  - **Approved means the orchestrator applies it,** or dispatches an agent to and verifies it. Only true operator-only items (sudo, credentials, his own accounts) stay with Trevor.
  - **Pre-ruled changes skip the ask.** A change that an existing ruling names (file and effect) goes ahead once Astra verifies it is exactly that and the other gates pass.
  - **Size before asking.** No ask rests on an unmeasured estimate; a bottom-up count comes first.
  - Overwatch audits the classifications.

  The rulings log is the authority once a ruling is made: it is entered with a clock-checked time and the operator's words when made, and records PRs transcribe it. An "open asks" table (ask, class, date, owner) heads the log.
- **Cleanup rule, permanent and widened** (Trevor, 2026-11-17). The host lane, or any reviewed operator step, may remove any stopped container or empty network on the dedicated gen-2 Docker daemon that its run records show came from an earlier gen-2 run, by exact ID, with an origin check and before/after records. Never running services, volumes or stored data. A guard-protected object type (for example a gateway image) still uses a Trevor-run reviewed script until the operator set covers it.
- **Small slices.** A brief scopes a change to a few hundred hand-written lines; a guide of ≤ ~500, excluding generated files such as the mutation-controls JSON. Larger work is split into sequential slices, each landed and reviewed on its own. A repair brief targets the blocking findings and their family cause, not every observation.
  - **Mechanical batches** (the user, 2026-10-22): a brief may declare one mechanical batch of up to about 800–1,200 hand-written repository lines. It must implement a single reviewed transformation, include the complete consumer closure, preserve assertion intent, and introduce no independent policy decision. New behavior keeps the ~500 guide. Private evidence is reported separately and doesn't count.
  - **Agree "done" before coding** (the user, 2026-10-22): every brief cites `docs/gen2/BRIEF-STANDING.md` and carries an acceptance contract. It names the property, the entry paths, the supported statement or mechanism set, the expected outcomes, the controls and the stated limits. Operator decisions are listed in a short decision table and asked before code. The reviewer judges against the contract; a real counterexample inside the ratified property still blocks.
- **One full test run per round, by an independent verifier** (the user, 2026-10-22; supersedes the earlier orchestrator-run landing). There are three separate roles:
  - **The coder** runs only static gates, the affected tests and the affected `--only` mutant families (including transitive fixture consumers) for what it changed. It doesn't run the full targets.
  - **The verifier** runs the full set once on the frozen candidate: `make gen2-check`, then `make gen2-gateway` when production or gateway inputs changed (otherwise gateway evidence is carried forward with its pin). It runs unpiped, on its own clean clone, and that is the round's execution record.
    - The verifier is neither the coder, the reviewer, nor the orchestrator. Until CI qualifies, it is a fresh Sonnet 5.5 agent per round, briefed by `docs/gen2/VERIFIER.md`. It can't edit the repository and reports raw exits and logs.
    - Once the CI design's §4 qualification is met, CI is the verifier and the sole routine full record.
  - **The reviewer** uses that record and doesn't rerun the full targets. It may rebuild specific mutants, run targeted tests, and request an independent rerun if it suspects the harness.

  If the verifier's run fails, the coder fixes it before review is accepted. The orchestrator routes results and keeps the state docs; it doesn't run or judge the full checks.
- **Refactor evidence standard** (operator authorisation 2026-10-08: "Okay, then do that"; research and trial notes of 2026-10-08, kept in the private records). Behaviour-preserving refactors use established tools, not per-slice custom proof tools:
  - **perform** the mechanical refactor with `rope` where it applies, and treat its output as untrusted, because the trial found a rope extract-method fault;
  - **describe** the change with RefactoringMiner (`tools/gen2_refactoring_detect.py`, pinned container, run offline), with expected refactoring counts;
  - **gate behaviour** with the existing test suite, diff-scoped automatic mutation, and Hypothesis `old == new` properties for pure functions.
  - **Amended 2026-10-24 (operator, Overwatch #1 plan D2):** the exact replay oracle, the differential tool and the move/inline equivalence tools are retired. The Router refactors they certified are done, and their seams needed a repair for each new source of nondeterminism.

  The reviewer judges against this standard. Building or repairing a custom equivalence checker for a slice is no longer required. Existing accepted tools stay in place. Process identity and child-process determinism, which these libraries don't cover, still need a reviewed seam.
- **Research before re-briefing** (the user, 2026-10-05: "if issues crop up >1 time in reviews or we've circled through the cap of reviews, those things must be researched instead of assuming the coding agent is addressing them correctly"). The trigger is either of:
  - a finding family recurs in more than one review of a task;
  - a task reaches the round cap.

  Then, before writing the next brief or recommending debt, the orchestrator researches how the problem is best solved: the GraphRAG corpora, primary literature, and how established tools solve it. The result is written to the private records. The brief or recommendation cites it and says why the chosen approach is the best supported. The coder implements the researched design; it doesn't devise its own fix for a recurring family, and the reviewer judges against the cited research too.

## Separation practices (Trevor, 2026-10-27)
These are the reasons teams use separate repositories, adopted as process inside the one repository. **There's no code or repository restructuring; the repository-layout question is Trevor's to research.**
- **Each brief declares its component and file ownership:** the paths the coder may change, the paths it must not touch, and the components it may only read. One component per brief where possible. A brief spanning components says why.
- **Interfaces are changed contract-first.** A change to an interface between components (a BOUNDARIES.md entry, a schema, a Router or Store member another component calls, the gateway-client contract) is named in the brief. Where consumers in another component must change too, the interface change lands as its own small PR before or with them, never hidden inside unrelated work.
- **Briefs scope the agent's reading set** to its component, the contracts it touches and the binding documents. Agents don't roam the repository.
- **Already in place and unchanged:**
  - one worktree per coder, with disjoint file sets (2026-10-26);
  - small task PRs that land independently, each with its own verifier and review;
  - BOUNDARIES.md as the component contract;
  - size estimates with stop thresholds.

## Standing rules
- Build follows the adjudicated phase order (flow doc + Astra review §10): Phase 0 invariants/migration contract → 1 mechanical vertical slice (fake executors; crash/replay/cancel proven before model authority) → 2 one complete research workflow → 3 qualified automation/projections → 4 migration+canary. Phase transitions are operator-gates.
- Size rules (the user, 2026-09-29; replaces the earlier 10,000/12,000 total, which had been copied from the design review's *proposed* planning allocation without operator approval):
  - **Per-file limit: no hand-written file over 1,500 lines** (code, tests, tooling, SQL, config). It is enforced by `make gen2-check` over the gen-2 surface INVARIANTS B-3 lists (`gateway/` included since task 2b-repair; gen-1's `research_loops/` is not gen-2's and is outside it). Generated files (for example the mutation-control pairings and the generated catalog/env example) are exempt only by an explicit, reasoned allowlist entry.
  - **Total production code: 18,000 lines is a growth-review trigger** (15,000 until Trevor's ruling of 2026-11-05, which took Overwatch #6 as the 15,000-line review; 17,500 until his ruling of 2026-11-10/11, because the reviewed live-path stack brings production to 17,551; the growth review is the Nov 15 Overwatch). When it is reached, the loop stops for a review with the user of what made it grow before building further. The total is reported at every task boundary. Tests, schemas, SQL, prompts and tooling are reported separately.
- A PR that changes `gen2/store/schema/` ships the `Store.maintain` operation from the previous schema and a test that upgrades a retained copy of a real store.
- Machine-checkable module-boundary graph in CI from the first commit; a boundary-graph violation fails the build.
- Jev is not a build dependency: everything must run and be testable with the decision layer disabled.
- No personal data in any live network call. Coders and reviewers never send the operator's email, name, accounts or credentials to a third-party service (for example a provider's contact or `mailto` field); use a placeholder or skip the live check. Tests use fixtures and fakes only.
- **Evidence is durable.** Coders and reviewers write probes, captures, fetched documentation and logs to `~/work/research-loops-public/private/evidence/<task-or-review>/`, never only to `/tmp` (a host reboot on 2026-10-01 wiped `/tmp` and lost 2b-repair-7's provider captures and the prior review's probes). Throwaway databases and scratch trees may stay in `/tmp`.
- **PR-only gen2** (the user, 2026-10-22). gen2 is a protected branch: a PR is required, the required check is `continuous-integration/jenkins/pr-merge`, and admins are enforced, so no direct pushes from anyone. main (gen-1) is not touched by the gen-2 build.
  - **Coders** branch from current `origin/gen2` as `task/<task-id>`, commit there, push the branch, open a PR **targeting gen2 directly**, and **do not enable auto-merge**. Merges are serialized. When Astra has accepted a PR, the orchestrator merges current `origin/gen2` into its branch and the verifier runs `gen2-check` (and `gen2-gateway` when its inputs changed) on that exact SHA: the **merged-tree run**. Green at a SHA that still contains the `origin/gen2` tip licenses `gh pr merge <n> --auto --merge`; if the tip has moved, update and re-run. A green from before the update never merges. A red `origin/gen2` tip is reverted first and fixed on a new branch.
  - **Per-merge summary** to Trevor: PR and ticket; tier and paths; added production and test lines against the allowance; Astra's verdict and review file; the merged-tree SHA and exit; what the merge unblocks; the revert command (`git revert -m 1 <merge>`). **Veto:** within 24 hours Trevor replies "veto #n"; the orchestrator lands the revert as a Low-tier PR and re-tickets the work.
  - The Jenkins PR check runs only T0 static gates, so it alone never licenses a merge (operator ruling 2026-10-23, after slice 5 auto-merged before review).
  - **No stacked PRs.** While a task's PR is still open, its repairs commit to the same branch, and the PR updates itself. After it has merged, a repair goes on a new `task/<task-id>-repair-<n>` branch from `origin/gen2`.
  - **Records are private** (Trevor, 2026-12-07; replaces "Records travel with the code"). A code PR carries only the public text it implements (BOUNDARIES, INVARIANTS, DEP). The coder reports DEBT entries and status changes, and the orchestrator writes them to the private records. Its review record is the per-merge REVIEW-LOG line (Trevor, S15 D10, 2026-11-16), written by the orchestrator, because a coder can't fill a verdict or a verifier SHA before review. The line has fixed fields: PR, ticket, tier, head SHA and merged-tree SHA, verifier exit and seconds, Astra review file, verdict and rounds, net lines by category, catches by check, and the DEBT items touched or declined. There are no records PRs, and no completion or progress file is committed.
  - Reviews and the verifier pin exact commit SHAs, so merge lag doesn't change what they judge. Acceptance remains Astra's verdict, not the merge.
- No merging to main, ever, without the operator. No touching gen-1 runtime state, live topics, or the running gateway service.
- Loop hygiene: orchestrator wakes on agent notifications with a fallback timer; every wake updates BUILD-STATE.md; a stalled agent (no progress across two wakes) is nudged once, then reported to the operator.
- **Size approvals and the daily reset (Trevor, 2026-11-19).** A line, cap or budget increase under 300 lines (all categories counted: production, host, operator set, tests, tooling) is added without Trevor when Astra and a fresh Fable (Overwatch) both agree (Overwatch is a fresh Fable 5.2 session), each reviewing independently with the bottom-up count; the orchestrator applies it at once, with no 24 h wait. An increase of 300 lines or more in one increase goes to Trevor. Once the running total of increases approved this way passes 300 across more than one round, the next increase goes to Trevor. If either reviewer disagrees it goes to Trevor; they are never overruled. A running "Size approvals ledger" is kept in the rulings log (date, item, lines, Astra report, Fable report, running total). Design, direction and other class-1 matters still go to Trevor, and hard stops in an approved design still stop, but the size decision itself follows this rule. The ledger resets when Trevor rules on a size, and the 300-line window resets each day at 00:00Z.
