# Bounded major-revision execution

Use the current `major_revision.py` request path. Defaults cap later editorial
inputs at 90,000 encoded characters; `RF_MAX_REQUEST_INPUT_CHARS` is bounded between
10,000 and 120,000. Characters are a local safety limit, not a token estimate.
Initial immutable-source extraction has a separate 180,000-character ceiling.
Oversized writing splits intact source blocks, reviews split complete paragraphs,
and upstream fact verification retains all exact quotes through shared references.
An indivisible oversized item stops before dispatch rather than silently truncating.

Canonical fact cards retain exact values, fact IDs, source hashes, access and
qualifications. They are not newly generated summaries. Specific original anchors
can be requested once; unresolved or unknown evidence requests remain blocking.
Do not publish unsupported components of qualified records. Existing accepted
units remain valid only under their current source/context bindings.

For unchanged assembled units, hash-verify the plan, each candidate and accepted
review, and the exact assembled text before inheriting source checks. Check all
unit findings and paragraph messages together for cross-unit conflicts, retrieving
exact disputed paragraphs as needed. Local assembly review and the final
sentence-level source audit remain required. None confer expert verification.

`model_requests/requests.jsonl` records logical calls and actual HTTP sends without
prompt bodies or credentials. Aggregate physical sends when present for a binding,
not both levels. Unknown failed/interrupted usage stays unknown. Parsed responses
are cached separately from scientific acceptance. Persistent physical budgets allow
at most three chargeable/unknown sends and 24 total sends per unchanged request;
known HTTP refusals still count toward the total limit. Scientific rejection does
not trigger whole-workflow network recovery. Do not reset budgets to obtain a pass.

Verification includes exact source preservation, changed-evidence invalidation,
malformed/truncated responses, evidence requests, complete paragraph coverage,
cross-unit conflicts, fallback accounting and restart limits. A simulated pass tests
software control flow only; report real model rejection honestly and repair its
specific evidence issues rather than promoting a fixture or disabling the gate.
# Review convergence and reuse

`major_revision.py run --research-loop` keeps a single worker alive through reconstruction
and export. Use `--once` only for finite diagnostics. An exclusive OS lock prevents
duplicate workers for the same run. `worker_state.json` distinguishes actual work,
provider waits and unresolved diagnosis; waiting is not manuscript progress.
Creating `stop_continuous` in the major-revision root stops the loop after the
current bounded request. Saved cooldowns are respected before dispatch.

After a bound section rejection, a separate structural-repair queue can revise or
merge the implicated unit without resetting the old 4-write/6-patch counters.
Its explicit additional allowance is 12 calls per run, persisted in
`structural_repairs.json`. Each exact issue is tried once; a transport failure may
resume once, still spending the same cumulative allowance and physical-send caps.
Original unit/section/review records are archived. Numeric results, mathematics
and citation sets must survive; changed drafts remain unaccepted pending normal
independent review. A rejected identical repair is not purchased again.
Exhausted or unresolved scientific work enters an honest diagnosis wait without
repeated API calls, and resumes on substantive checkpoint correction. Unresolved
normal returns such as `NEEDS_REVISION` never mean completion. Final PDF delivery
still requires scientific, translation and layout checks; shutdown stays revoked.

The unit folder binds source facts and writing/review contracts. If only earlier
units' discourse findings change, an exact, complete, accepted local unit review
may be reused. The checkpoint retains its original review-context hash and marks
`assembly_context_recheck_required`. This is local approval only: the assembled
chapter still requires exact unit verification and all-unit consistency review.
Source/qualification or contract changes continue to invalidate the folder binding.

Each unit's existing `.budget.json` now records `review_convergence`: exact reviewer
requirements, paragraph anchors and citations, stable IDs, failed checks and review
rounds. Exact duplicate requirements are coalesced; semantic equivalence is not
guessed. Historical issues are not automatically called resolved when absent from
a later report. Contradictory or newly changed requirements need diagnosis against
the source; an old reviewer verdict does not override new primary evidence.

Three equivalent blocking reports create a `convergence_block`. An identical
writer candidate also blocks immediately, before another independent review.
Restart alone cannot clear either block. Other units can still finish.

To resume after inspecting the actual source/paragraph, save a genuinely corrected
candidate as unaccepted/pending review with a valid candidate hash, or attach a
`repair_diagnosis` to the unit checkpoint with `block_sha256` (the signature of the
current budget's convergence_block), a concrete `reason`, and a specific `action`.
The runtime saves a one-use diagnosis receipt and the old block. It clears only
the stall streak; all issue history, full-write and paragraph-patch budgets remain.
An exhausted edit budget remains exhausted. Never manufacture approval or attach
an empty/repeated diagnosis merely to retry.

Optional minor/observation style suggestions use the same predicate in review
validation and paragraph repair, so they cannot enlarge a necessary repair batch.
Provider calls remain serial until shared account cooldown/reservation state is
made concurrency-safe; local deterministic checks require no model call.


## Diagnosed operator recovery without counter resets

Default automatic execution still permits at most three chargeable/unknown sends
and 24 total sends per request. During a user-authorized continuation after an
identified routing fault, an operator may append a source-bound recovery receipt;
provider output and retry loops cannot issue receipts. Never use this for a
scientific rejection or as an automatic workaround for a spending limit.

`authorize_network_recovery` requires the retained three network-failed sends on
one account, a concrete diagnosis and fixed commit. Its one extra potential-charge
send excludes that failed account. If the preferred model then fails on another
account, `authorize_model_recovery` permits at most one final send bound to an
already configured free fallback with a recorded successful writer response.
Counters increase cumulatively (3, then at most 4, then at most 5); receipts and
original failures remain inspectable. Repeated authorization is idempotent, not
another allowance. A clear HTTP refusal follows the existing non-chargeable retry
rule, while total sends still increase toward 24; missing network usage stays
unknown. Original accepted manuscript checks and revision budgets are unchanged.

Treat `free_models_disabled` as account free-access configuration, not weekly quota
exhaustion. Skip that account temporarily and try another configured eligible free
account. Do not enable consent settings or substitute paid models automatically.

If an unchanged candidate has already passed scientific preservation checks and
its citation audit, but an editorial rejection demonstrably confuses baseline and
current text, an operator may request one focused independent resolution on the
complete CURRENT candidate and exact diff evidence. Bind inherited checks and the
new judgment to the same candidate hash; any observed scientific conflict blocks
acceptance. Preserve the original rejection and all receipts. This is not approval
by code or a reason to weaken or repeat reviews until one happens to pass.


## Bilingual translation and repair

The default LaTeX bilingual route works on complete English argument units after
the English revision is stable. It protects original TeX, equations, values, units,
identifiers and citations reversibly. The independent bilingual reviewer checks
meaning, omissions or duplication, quantities and identifiers, and qualifications.
This checks translation fidelity, not new scientific support or expert approval.

### One existing allowance across all repair forms

A unit has at most **two total translation drafts and two total bilingual reviews**.
Whole-unit translation and fixed-slot recovery consume those same totals. Retain
legacy draft/review arrays, including recovery arrays, when computing consumption;
upgrading or restarting cannot make an exhausted unit eligible again. Switching
output format, provider or recovery mode never creates another allowance.

Save the request reservation before dispatch and the original response before
processing it. Replay a saved, unprocessed response even at the final attempt
boundary. A reservation without a saved response is an uncertain request, not
permission for a blind resend. Actual physical sends retain their provider-level
limits and append-only usage journal. Keep unknown charges unknown.

### Repair observed defects, not the entire workflow

First parse and validate the response already saved. Recover only unambiguous
formatting: complete protocol fields may use real tabs, literal `\t`, or a mixture.
Multiple decisions for one ID must agree. Missing checks, malformed verdicts,
truncated output and explicit negative flags cannot be inferred as positive.
Preserve original response bytes and evidence for local recovery.

For partially returned fixed-slot translations, retain source-bound valid spans
and request only missing or defective editable spans if a draft allowance remains.
Supply the coherent source unit and protected values needed to interpret them;
never drop qualifications or translate fragments without sentence context. Code
reinserts fixed atoms. Validate the assembled complete unit, then independently
review the complete English/Chinese pair within its existing review allowance.
Unchanged approved units do not enter another model request; an unchanged rejected
pair does not get purchased again.

MSE means mean squared error; RMSE means root mean squared error. In a source unit
that unambiguously uses only one metric, the runtime can correct the corresponding
Chinese term before independent review. It must not change numeric results, units,
formulas, comparisons or uncertainty. Mixed metrics or ambiguous abbreviations
cannot be repaired by a blind global replacement. A deterministic wording change
is a candidate edit, not an approval.

### Reuse actual passing evidence across local deliveries

The normal workflow exports and discovers workspace-local reusable approval
records with original request/response evidence. New workflows do not need a
manuscript-specific patch file or separate historical final-audit report to reuse
their verified records. Legacy archives must satisfy the same content/evidence
checks before import.

A reusable record binds the exact English unit and protected values, translation
context, complete Chinese candidate and original independent passing response.
Verify request binding, candidate hash and all explicit checks against the original
response; retain actual dispatch/return provenance. Check later history for that
exact pair. A later rejection or unresolved conflicting decision blocks reuse.
A technical cache hit, process status or completion flag alone is insufficient.
Changed source values or context invalidate the receipt.

Known scientific or translation defects block even an old passing version. Stage
a source-bound correction as unaccepted, preserve its base and issue history, and
use only remaining ordinary review capacity. Never copy an old positive verdict
onto edited text. Distinguish inherited earlier local revisions from newly
generated model work in the result report.

### Completion and configuration

The formal route supports configured BYO API clients. Where a TokenHarbor free
primary is selected, retained backups and effective model overrides must also
satisfy that free-only policy; never silently substitute paid models. Retain
account cooldowns and allowance histories. Provider failures do not reset per-unit
translation or review totals.

Delivery requires every unit's current fidelity record, full-document protection
checks, current PDF builds and layout/visual verification. Never remove a source,
glossary entry, empirical qualification or required evidence to satisfy a token
budget. If a genuine defect survives the existing allowance, save it as unresolved
and report the exact remaining issue. Not every model output can be repaired
automatically.

Verify this route across topics and fault fixtures: omitted spans, MSE/RMSE
confusion, conflicting metadata, changed protected values, interrupted final-attempt
processing, approved-content replay, cumulative budget exhaustion and stale
outputs. Fixtures test control flow, not an untested manuscript's scientific
quality. Report actual incremental usage, cache inheritance and newly reviewed
work separately.

### Explicit continuation after an expired execution window

Strict resume alone keeps the original deadline. A later explicit user instruction
may authorize a separate finite execution lease through `run_review(...,
strict_resume=policy_path, continuation=authorization_path)`. Its hash-bound
authorization records the audited parent state, original policy, immutable journal
prefix, preserved accepted records and separate start/work/end clocks (at most
four hours). The original window result and original clocks remain unchanged.
No lease creates writer/reviewer capacity, removes a reservation, decreases visits
or resets cumulative counters. Report the original failed window and continuation
measurement separately.

Historical non-dispatch observations require a complete, exact journal interval
with matching logical identities and no transport START event. Keep the raw
reservation and unknown-charge entries. A dispatched timeout remains spent.
Same-visit admission is one-time and bound to its unfinished stage; it cannot
reopen a completed or scientifically rejected candidate unchanged. A selected
source correction archives its rejected base, verifies exact primary quotations
and changes only the authorized paragraphs, then uses retained independent review
capacity without another model writer call. Local staging never grants approval.

Optional figure adaptation binds every replacement/retired float and copied asset
to the unchanged source. It preserves nonfigure prose, math, reference coverage
and existing unit receipts, and includes source/caption/claim checks in the first
existing manuscript coherence batch. Its paired English/Chinese caption/assets
require the same actual bound review plus separate rendered visual verification.
No additional review loop or automatic scientific acceptance is implied.

Delivery-wrapped translation uses the existing bilingual output policy (4000
writer / 1200 reviewer tokens, reasoning disabled). Scientific manuscript reviews
retain their independent policy and gates.

For a changed translation source, explicit `recovery.source_transition` must
prove the previous source units and context against the stored workflow binding
(or use its recorded source manifest). Archive the old workflow, requests,
responses and approvals before installing the revised binding. Exact ordered
source anchors establish predecessors; altered/split/merged regions inherit all
plausible predecessor expenditure. Deduplicate only proven identical request
bindings, retain anonymous legacy counts conservatively, and charge RESERVED
requests even when no HTTP response exists. Keep the original start time and
all request evidence. Reuse approval only through the existing independent
source/context/candidate receipt verifier. A source revision is not a new
translation allowance.

### Partial-window figure coherence recovery

A batch contains only its declared windows. Supply a source-bound complete figure
inventory with owning unit IDs, exact float environments and literal references;
never infer manuscript-wide absence from one batch. A local unit pass can remain
pending a global issue without rewriting its text. Scoped recovery must bind the
actual prior passing response, exact negative cache and unchanged source/contract.
Use the remaining original global round, with an idempotent same-round marker;
never allocate another visit, review cap or execution deadline.

A real retained conflict or failed figure check is a valid scientific negative,
not malformed JSON. Save it and stop, without a formatting retry or later paid
batches. Select immutable placement passage IDs rather than retyping LaTeX.
Restore a pending local pass only after an actual independent explicit withdrawal
and every expected global batch cache verifies against the complete source
snapshot. Retain the negative history and raw response provenance. Journal the
record/state/report commit before mutation, verify old-or-new hashes on recovery,
and resume an interrupted commit without another model call.

Abstract context must bind unchanged body text and its original local scientific
receipt, not append-only global-review bookkeeping. An actual pending global
issue stays open. Its validated prior local text can conditionally supply context
for an unchanged previously reviewed Abstract during scoped global revalidation;
label both pending and do not mutate native approvals. After actual global
clearance, derive the same local receipt identity while retaining all negative
and resolution history. Changed body text, source contracts or local verdicts
still invalidate reuse.

Temporary HTTP 429 refusals carry typed, dispatch-aware rate-limit evidence.
Checkpoint calls wait in the same process until the saved retry time, within
the existing execution/delivery deadline. A persisted request binding shares
the three-refusal cap across format feedback and restarts; reaching the cap
is terminal for that unchanged request. Keep all HTTP refusal and reservation
records. Do not infer zero dispatch from error text, classify a temporary limit
as weekly exhaustion, reset cooldowns, or retry unrelated network/scientific
errors under this policy.

Account-specific cooldowns must not block an otherwise locally eligible
authorized free pool. During a typed rate wait, pure local admission may select
another configured free account; retain the refused account's exact cooldown
and all shared dispatch counts. This is not a model probe, a cooldown reset,
or proof that the provider will accept another account. If no account is due,
keep waiting within the same deadline; provider/global refusals still exhaust
the same bounded request allowance.
