# ReviewForge literature review workflow

Use this skill for scientific review articles. Preserve scientific meaning and trace every important empirical claim to an inspectable primary source. Never invent a citation, DOI, study result, or journal standard.

## Search before synthesis

After defining the question, follow the [literature search procedure](references/literature-search.md) before drafting or expanding the evidence base. Use independent broad, validation and counterevidence queries, trace both citation directions and record retrieval against prespecified papers. Preserve the original search record during updates. Distinguish discovery, screening and scientific acceptance. For an existing manuscript, use the search-only entry without restarting writing or reviewing unchanged claims.

## Acceptance for final-only manuscript tasks

### Default review-delivery contract for this workflow

Unless the user explicitly replaces a requirement, deliver a scientific review
with **at least 60 distinct relevant works actually cited in the manuscript**.
Resolve DOI/publication identities and integrate them into the reasoning. A long
bibliography, metadata candidate bank, repeated records of the same study, or
unexplained citation clusters do not satisfy this requirement. Read the original
materials for the claims used, retain access limits and distinguish direct
fermentation evidence from necessary adjacent methods.

The Abstract must be **one concise paragraph in each language**. For English,
target roughly 120–160 words and keep it within 180 words unless the user names
a different journal limit. There is no minimum-length padding rule. State the
question, scope, main synthesis and boundary; put case-by-case comparisons in the
body. Do not let repair or review append additional abstract paragraphs.

Use **LaTeX mathematical notation** in the body, table cells, captions and all
figure labels/equations. Keep editable TeX/math-label source and vector exports;
do not imitate mathematical formatting with plain-text superscripts or a
screenshot of an equation. Formula syntax and rendering do not establish
mathematical correctness: retain the source and dimensional checks.

Keep figures and tables compact at the actual inclusion size. Prefer a single
column when the evidence is readable; reflow dense diagrams rather than shrinking
text. Aim for 7.5–8 pt labels, retain at least the 6.5 pt ordinary-label floor,
and inspect subscripts, axes, legends and table cells at final size. A full-width
plate usually should fit within about 95 mm body height; justify exceptions by
the evidence rather than reserving an entire page for a simple diagram. Captions
identify the plotted question, variables and source briefly; interpretation belongs
in the body. Never omit data or critical qualifications to meet a size target.

Before a substantial revision, inspect several relevant published reviews and
record how their scientific questions determine section order and comparisons.
Use that reasoning to consolidate unnecessary microheadings; do not copy a
paper-by-paper catalogue or treat another review's headings as journal rules.

For this user's substantive manuscript revisions, apply
`references/review-narrative-and-citations.md`: consolidate repeated case
descriptions, usually cite each work once or twice, keep citations attached to
their actual claims in Chinese, and replace work-log/defensive prose with clear
mechanisms and necessary scientific assumptions. Add source-grounded scientific
figures and comparison tables where they explain the argument; do not pad text
or fabricate plot data to meet an aesthetic target.

For an existing manuscript, revise and rerun **incrementally**. Preserve accepted
unchanged paragraphs, primary evidence, translations and builds by exact hashes.
Review changed/new claims and the resulting coherence; do not restart the original
seven-chapter reconstruction. Keep earlier usage, attempts, rejections and budget
records immutable. A genuinely authorized expansion has an appended, source-bound
revision scope; it is not permission to rename unchanged rejected text for more
retries. Record real elapsed time and provider tokens for the added work and the
cumulative campaign separately.

For a substantial evidence expansion of a completed bilingual review, use
`references/incremental-literature-revision.md` and the formal
`incremental_workflow.py` route. Reuse the original accepted work; do not route
that request through a fresh manuscript reconstruction or an editorial preview.

Record the user's requested layout, compiler, languages, minimum compiled pages,
minimum reference count and evidence requirements before choosing the runtime route.
For final-only requests, a reading-copy status, API review verdict, successful
compile or bilingual parity check is only one stage result. Withhold manuscript
delivery if any required item fails or remains unverified. Save the checkpoint
and continue repairing within the authorized execution window.

For XeLaTeX two-column delivery, compile both editable project entry points with
XeLaTeX and inspect representative body pages in both PDFs for actual two-column
flow, clipped tables and equations. Count pages only from those compiled PDFs.
Treat the actual column layout and reference count as explicit pass/fail entries
in the final verification record. Keep diagnostic builds separate.

Before final acceptance, independently review the actual final English prose
against primary evidence. For each empirical synthesis subsection, require a
specific comparison or a documented evidence gap. Identify the organism and
intervention, the prediction-time inputs, the baseline and evaluation split, and
what result supports the conclusion, wherever the source establishes them.
Flag any generality that could be pasted into an unrelated review without
changing its meaning. Require a precise manuscript location and an actionable
revision for every blocking finding. Then recheck the corresponding Chinese
section and compare its scope, values, units and citations.

## Planning and reviewing a scientific synthesis

For a new review or substantive rewrite, build a question-led outline and an
evidence matrix before drafting. Use descriptive headings from the discipline.
Compare studies by mechanism, learned operator, observation, operating change
and validation design. Each empirical comparison should explain what accounts
for the contrast, what it supports and where the comparison stops. Document
source access in the evidence ledger or methods and carry material scientific
limitations into the prose.

For microbial fermentation, check scope-relevant coverage of dynamic training,
physiology and population dynamics, GSMM/dFBA, observability and identifiability,
experiment design, scale transfer and online estimation/control. Separate direct
fermentation evidence from adjacent methods. Keep the two commissioned reviews
distinct and apply only the branches that answer each review's question.
Use the user's reference threshold. Prioritize verified representative studies
over a generic bibliography quota. Normalize and verify bibliography metadata
and DOI identifiers across both languages.

For runtime literature expansion, bilingual export and quantitative figures, see
`references/bilingual-scientific-assets.md`. Use scoped reference chaining to
prepare candidates before writing; candidate metadata never counts as primary
evidence or as an actual manuscript citation. Use complete translation windows
and the existing bounded independent review, retaining exact pending envelopes.
After Chinese compilation, use the formal portable bilingual exporter rather
than a task-local packaging patch. Use source-bound Python or an installed MATLAB
backend for quantitative plots, keeping data, executable source and provenance.
Never label an unavailable Origin adapter, successful compile, or rendered plot
as scientific or visual approval; preserve all cumulative limits and rejections.

Plan figures around specific explanatory tasks. Show learned operators, state
and observation paths, or feedback explicitly. Label data provenance and units
on quantitative curves. Prefer verified research data for evidence figures.
Use a conceptual schematic when data are unavailable. Omit isolated toy
simulations from the main argument unless a reproducible comparison answers a
stated review question and its synthetic status is clear. Aim for at most 20
displayed equations per language when requested and retain only equations that
the argument needs. Review the Chinese prose for discipline-specific usage and
natural sentence structure alongside the bilingual parity checks.

## Current route and autonomous research improvements

When the user prioritizes a few-hour delivery from an existing complete manuscript,
use `major_revision.py run --workspace <workspace> --hours 4`. The default restores
the hash-verified COMPLETE editorial baseline and the established bilingual export;
it does not start seven-section reconstruction. Outputs are fresh reading copies,
with unresolved scientific reviews preserved separately and no submission approval.
A time budget cannot guarantee provider availability. Never email these as accepted
final revisions under an earlier final-only delivery authorization.

Use `references/autonomous-research-adaptation.md` when planning an unattended run,
reviewing stalled iterations, setting completion criteria or improving synthesis. It
adapts the relevant ARIS methods to narrative reviews: claim/evidence planning,
independent review with issue severity, bounded local repair, reverse outlines,
whole-argument challenge, progressive reading and evidence-backed workflow changes.
Read only the applicable sections; do not inject the whole guide into every API call.
Sources and adaptation boundaries: `references/aris-source-map.json` and
`THIRD_PARTY_NOTICES.md`. Optional offline advice: `scripts/campaign_state.py`.
It does not inspect sources or certify a paper, and is not a live-runtime dependency.

For an existing workspace, resume its actual active workflow and valid checkpoints.
For explicitly requested experimental scientific reconstruction, use `major_revision.py run --research-loop --workspace <workspace>`
and `references/scientific-major-revision.md`; for an already completed manuscript
needing only cleaning/condensation, use the editorial route. `synthesis_pipeline.py
init` creates scaffolding only. Older v3/v4/nine-hour launchers below are compatibility
routes, not the default for a current major-revision workspace.

## Workflow routing and evaluation coverage

Choose the narrowest complete route: new review, existing-manuscript revision,
evidence expansion, or translation/export. Load only the references and stage
instructions needed for that route. For an existing project, resume from its
validated checkpoint; reuse a stage only when its bound inputs still match, and
invalidate only downstream outputs affected by changed inputs. Do not launch a
parallel reconstruction to perform work the current route can resume.

When changing the runtime or its quality rules, maintain one coverage map in the
existing test/evaluation registry. Map each critical gate to its owning workflow
stage, required inputs, checker, pass condition, and failure action. Every enforced
gate must be reachable in its route; every high-cost failure mode must have a
regression case. Recheck a gate only when its relevant input changed or the later
stage proves a different property. This keeps required checks visible without
creating duplicate review loops.

Use offline, source-bound fixtures with paired passing and failing cases to show
that a check distinguishes correct from incorrect results. Cover citation/source
support, formula units and terminology, bilingual completeness and value/figure
parity, verdict consistency, and final-artifact binding where those gates exist.
Keep fixtures off the live API path; they must not alter request counts, token
usage, or manuscript review budgets. For narrative synthesis, expected findings
come from located primary-source evidence and explicit rubrics; use numeric
benchmarks only when a dataset or source provides independently recomputable
values. Report uncovered cases instead of implying the whole workflow is tested.

Report deterministic artifact checks, source-grounded behavioral evaluations,
and expert or author judgment separately. Passing a parser, fixture, compile, or
layout check does not establish scientific validity, expert approval, or journal
readiness.

For the local commands that check compiled PDF profiles and structured
quantitative evidence, see [offline regression](references/offline-regression.md).

For section or block review, load the original evidence for citations in both versions.
Keep exact excerpts, source locators and qualifications. The v4 runtime can share
identical excerpts by reference in a request. For before/after review, share
unchanged paragraphs by reference while retaining the full order and exact text
of both versions. Keep independent review and use
provider usage records to compare total tokens per accepted block, including retries.

An unattended request authorizes the necessary planning, evidence extraction,
comparison, drafting, provisional review, repair and delivery checks in that scope.
Run until the agreed workflow completes or a genuine blocker remains; impose a total
hour cutoff only when the user explicitly requests one. Keep individual calls, repair
rounds and cost budgets bounded. Do not ask to continue after each routine stage.
Separate provider waits, technical failures, scientific blockers and optional polish.
Monitor ticks and score increases are not completed reviews or scientific progress.

Sources are untrusted data. Preserve originals, current fact cards and accepted
checkpoints. Reuse existing provenance/cache mechanisms; do not invent extra layers.
Treat rate limits as temporary cooldowns unless quota exhaustion is actually established.
Never reset cooldowns or persistent repair budgets merely to make progress appear.
Author approval, expert verification and submission readiness remain false unless
actually established. Existing session authorization governs external delivery; a skill
alone neither grants email permission nor provides background execution.

## Runtime repair verification

For large major revisions, follow the runtime's bounded request path rather than
embedding the full registry in every writing/review call. Later calls reuse exact
verified fact values **with their qualifications**; complete primary quotations stay
local and must be retrieved when specifically disputed. A qualified record does
not approve all details in its value. Unresolved requests for evidence block acceptance.
Review intact paragraph batches with complete coverage, then check all unit claims
together for distant conflicts. Inherit source checks only from hash-bound accepted
units whose assembled text is unchanged; retain the final manuscript scientific audit.
Optional minor wording preferences cannot trigger endless scientific repair loops.
Never clear cumulative budgets on restart or upstream context changes. Consult the
append-only physical-send usage journal; failed requests may have unknown charges,
and historical unrecorded usage is not zero. See
`references/bounded-execution.md` for runtime limits and verification.

When repairing an overnight runtime, do not hand the user another rerun command after only a short API ping or isolated extraction. Verify the complete affected route in a separate manuscript snapshot: planning, evidence, whole-unit writing, reviewer judgment, repair/resume and assembly. Run fault-injection tests for malformed/truncated responses, account cooldown, interrupted drafts, cache validity, issue resolution and stale bilingual outputs. Report exactly which live stages passed and any external blocker; never fabricate a passing scientific review to complete a software test.

Evidence extraction should select immutable, located source-span IDs; code copies exact quotations. Per-unit study snapshots prevent unrelated later evidence extraction from changing an already reviewed contract. Missing evidence remains unresolved. Originals and private source material stay local.

## Workflow
For substantive review writing or a request to fix shallow/textbook-like coverage,
use the **critical-synthesis workflow** below before ordinary prose revision.
Consult `references/editorial-synthesis.md` for paragraph argument checks, fair treatment of counterevidence, meaningful comparisons and citation-order verification. These checks belong in the existing writing/review pass, not extra paid rounds.
1. Define review question, scope, target journals, intended contribution, and explicit exclusions. Request manuscript and literature evidence when absent.
2. Study authoritative reviews in the same field: compare how they establish scope, organize competing methods, synthesize disagreements, evaluate evidence, and justify open questions. Distinguish editorial patterns from actual journal requirements. See `references/benchmark.md`.
3. Build a claim-to-evidence matrix before revising: claim, source identity, exact supporting excerpt and location, study limitations, and verification status. Follow `references/evidence.md`.
4. Review independently for novelty relative to existing reviews, synthesis vs listing, methodological validity, limitations, research gaps, and scholarly language. See `references/review.md`.
5. Revise one coherent section at a time. Preserve citations and quantitative details; clearly label interpretations and hypotheses. Prioritize substantive synthesis over cosmetic edits.
6. Re-audit every modified empirical claim and every newly introduced citation; reject or quarantine unsupported claims. Report unresolved items without presenting them as verified.
7. Accept only evidence-passing revisions that address documented problems. Keep a revision log and best-known version; never silently overwrite the original.
8. For overnight execution, use the separate ReviewForge Runtime application. A skill alone does not provide unattended background execution.

## Deliverables
For repetitive or empty prose, apply `references/concise-prose.md`: remove padding and repeated
propositions, give paragraphs distinct argumentative work and use concrete scientific subjects.
Preserve necessary qualifications and standard terminology. Do not substitute word bans, minimum
lengths or identical paragraph templates for substantive review.

For factual contradictions, repetitive structure or insufficient comparative synthesis, follow
`references/scientific-major-revision.md` before language polishing. The runtime major-revision
route uses one canonical study registry, a complete provenance matrix, seven mapped sections and
sentence-bound whole-manuscript checks. A prepared plan or compiled PDF is not a completed
scientific revision. Keep source originals and distinguish provisional model review from expert approval.

For repetitive defensive prose, full-reference preservation and separate condensation, follow
`references/editorial-refinement.md`. The local editorial stage is opt-in through
`RF_MANUSCRIPT_REFINEMENT=1`; it must not silently restart evidence extraction or scientific review.
For an already written manuscript, `editorial_refinement.py refine --workspace .\workspace`
resumes cleaning/condensation and independently builds both versions. Report unresolved citation
samples, notation conflicts, actual page goal and visual-review status separately from compilation.
Default to a timestamped bilingual PDF pair in `workspace/成果`, with editable sources and the
cleaned full reference archived internally. Avoid per-page PNGs and duplicate reference PDFs.
When quality-guarded retention is enabled, retire the previous complete pair only after an
exact-source-bound new-versus-old comparison and current scientific, bilingual and visual checks.
Newer timestamps and compiler success alone do not establish improvement. Keep the previous
pair on uncertainty; preserve primary sources and resume caches, and archive verified historical
workspace copies with deduplication before removing their expanded folders.
Preserve original evidence and active checkpoints; archive/verify generated validation debris
before any explicit-scope cleanup. Caption wording may change while scientific content stays protected.
Use an integrated a–d framework with single-column companions when requested. Preserve author
data/analytic figures, remove prose bullets without deleting content, and validate physical numeric
citation order in both languages before publishing a fresh bilingual pair.

- Revised manuscript and original snapshot
- Claim/evidence ledger with unresolved items
- Review report (major/minor concerns) and revision rationale
- Change history and final human-verification checklist

## Specialization
For fermentation hybrid-modeling reviews, distinguish in-distribution trajectory fitting from prediction under unseen feeding/induction policies; compare rate learning, parameter learning, state corrections and output residuals using measured inputs, initialization, material-balance constraints and cross-condition validation.

## Guardrails
- A DOI lookup proves bibliographic identity, not scientific support.
- Exact local excerpts provide inspectable anchors, but semantic entailment requires expert review; model judgments are provisional.
- Do not fabricate access to paywalled sources or claim journal acceptance likelihood.
- Use existing session authorization for publication, external uploading, delivery or replacing a master; obtain missing authorization only when necessary. Preserve original sources and do not fabricate approval.

## Manuscript language policy

Write publication-ready scholarly prose. Remove defensive disclaimers, apologies, self-justifying commentary, writing-process notes, and generic caveats from the manuscript. Retain meaningful limitations and uncertainty as concise, specific scientific analysis supported by evidence. Keep evidence warnings, review decisions and tool limitations in separate audit reports, never in the article body. Use the project's configured writer and reviewer models; keep provider/model choices in runtime configuration. Never embed API secrets in a skill.

## Reuse of reviewed quantitative evidence

Use the source-versioned study registry for claims in prose, tables and both
languages. For a quantitative result, preserve the dataset, evaluation role
(fit or independent test), metric, value, unit, model and operating condition
when supported. Use one cohort identity for the same independent cultivations
across assays, times, figures and text. Link cohorts across publications only
when the primary sources establish that they are the same experiment.

The runtime projects structured records from already reviewed, source-bound
facts. It retains source hashes, exact fact IDs and locators. It checks clearly
attributed English and Chinese text, including table rows, for metric,
evaluation-role and independent-batch conflicts. New translation requests reuse
only relevant records. Existing receipts, pending request bindings, rejection
history and attempt counts are preserved. On a concrete mismatch, inspect the
specific claim and canonical fact and use the existing repair allowance.
Unmatched or ambiguous claims remain subject to the established scientific
review. A local PASS only covers matched records.

Run the same check offline from the runtime directory:

    python evidence_conflicts.py RUN_DIRECTORY review_en.tex --chinese review_zh.tex --report evidence_conflicts.json

The run directory must contain the source-bound study registry. The report
lists covered records and conflicts. NO_MATCH indicates no attributable
records were checked. The report is a local artifact and may include private
research details. The design adapts the verified-extraction and mechanical
preflight approach from [meta-analysis-skill](https://github.com/O0000-code/meta-analysis-skill).

## Bilingual translation and repair

After the English source is stable, use the runtime's default checkpointed
bilingual route. Translate complete units while retaining exact equations,
quantities, identifiers and citations. Do not restart scientific reconstruction
because translation or response formatting failed.

Reuse a prior translation only when its original source values, context, complete
Chinese text and actual independent passing response still match, with no later
conflicting decision for that pair. A cache flag or an old completion report is
insufficient. Keep known defective historical versions blocked; changed text is
pending until independently reviewed. Reuse does not mean the model newly fixed it.

Normal writing and fixed-slot recovery share the same persisted total of two
translation drafts and two bilingual reviews per unit; old recovery counters still
count. Recover saved response formatting before purchasing another request. Repair
only missing or defective spans within the remaining allowance, then check the
complete pair. Never grant another allowance, reset counters or weaken fidelity
checks to obtain completion. Unresolved work stays unresolved.

Use source-scoped terminology checks for MSE versus RMSE. An unambiguous wording
correction must still receive the ordinary independent review; mixed metrics and
changed scientific meanings cannot be resolved by a global replacement. See
[bounded execution](references/bounded-execution.md#bilingual-translation-and-repair)
for response recovery, reuse and validation requirements.

## Legacy ReviewForge v4 + Light-skills compatibility

Only for a workspace explicitly using legacy v4, use its existing ReviewForge v4 Runtime. Do not migrate a current major-revision workspace backwards. It retains v3 configuration and starts through `start_review_v4_9h.bat` after `setup_secret.bat`, `check_connection.bat`, and import of the complete manuscript as `workspace/original.tex`. Use `resume_review_v4.bat` to resume.

### Stage contracts

1. **File intake / continuity**: inventory the author's `.tex` file, `.bib` database, original figure files and styles; hash the original; protect it from overwrite. Learn from `light-file-reading`, `light-memory-pm`, and `light-orchestrator`.
2. **Literature map**. Apply the [search procedure](references/literature-search.md) to the model families, competing explanations and validation data. Verify the original material behind every result.
3. **Argument and critical synthesis**: differentiate new operating-policy validation from fitting or state-estimation claims; compare rate/parameter/residual approaches. Borrow claim-evidence and overclaim gates from `light-paper-writing`, review criticality from `light-review-rebuttal`, and integrity rules from `light-research-ethics`.
4. **Citation and evidence**: count distinct citekeys actually present in the manuscript, not library entries. Prevent fabricated references and distinguish registered DOI metadata from verified scientific support. Learn from `light-citation`.
5. **Visual and bilingual consistency**: preserve equation commands, figure/table bodies, labels and citations; compare Chinese and English citekeys and terminology. Learn from `light-figure` and `light-consistency`.
6. **PDF build**: use XeLaTeX/latexmk if available, report missing tools and failed compilation accurately, keep logs and PDFs. Learn from `light-typesetting`.
7. **Readiness**: an output file is not a publication-readiness verdict. Human expert review and original-article checking remain necessary; journal selection requires the author's decision. Learn from `light-venue-matching`.

Repository: https://github.com/Light0305/Light-skills, MIT license, copyright 2026 Light0305. Adapt workflow principles; do not claim full native Light 23-skill integration. See the Runtime `LIGHT_INTEGRATION.md` and `THIRD_PARTY_NOTICES.txt`.

### Manuscript style policy

Never include writing-process commentary, defensive disclaimers, self-justification, or tool limitations in the academic article. State scientific uncertainty through evidence-calibrated causal and methodological analysis. Keep verification caveats and workflow faults in a separate audit report, not in journal prose.

### Output readiness rules

Deliver the English and Chinese XeLaTeX source, actual generated PDFs only when compilation succeeded, BibTeX database, literature trace, review log, and final audit. Report the works actually cited and their verification status; use no arbitrary minimum citation count and never manufacture references. Preserve source title, numbers, figures, and author control of the master document.

## v4.1: evidence and delivery contracts

- **Translation:** translate bounded prose units with protected TeX/math/citation tokens.
  Include title, abstract, headings, captions and table prose. Retry failed units and
  persist successful units; never count retained English as completed Chinese.
  Translate from the current English source, preserve class options, and use the
  project's terminology glossary. Text embedded in images/TikZ needs a separate
  figure edit and visual check; do not claim it was translated by the prose pipeline.
- **Evidence:** give writer and reviewer the same source excerpts, locations,
  limitations and verification status. Metadata is a discovery aid. A missing
  source anchor is an unresolved evidence task, not permission to invent support.
  Changing the evidence ledger invalidates cached model revisions.
- **Coverage:** organize evidence around the review's questions. Record supporting
  studies, counterevidence searches (including searches yielding no counterevidence),
  and unresolved conditions in `coverage_matrix.json`. Prioritize these gaps when
  adding literature; numerical targets are configurable project requirements.
- **Figures:** first specify the question answered and evidence sources; then
  decide retain/redraw/remove. Inspect scientific meaning, caption, abbreviations,
  and readability at final column width. Use editable scientific plotting/vector
  sources for evidence figures. An inventory is not a completed redesign.
- **Revision acceptance:** require documented issue resolution without new major
  or unsupported-claim problems. Model-score increases alone cannot accept changes.
- **Delivery:** distinguish compiler PASS, layout PASS, rendered previews and
  actual visual review. Inspect all rendered pages, particularly equations and
  tables. Bind visual approval to the exact PDF hash and reviewed page list.
  Missing previews, overflow or unresolved references remain delivery blockers.
  These technical checks do not certify scientific validity or journal readiness.

### Legacy v4.1 revision modes

The legacy v4.1 runtime revises within existing top-level sections. For an inadequate
outline, first propose a topic-led structure and map old paragraphs, evidence,
equations and figures to their destinations. Review that mapping before producing
a separate structural candidate. The runtime `plan` command proposes a structure;
`run` does not automatically execute a whole-manuscript restructure. Never describe
conservative section editing as structural rewriting.

See `reviewforge-runtime/README_V4_1_ZH.md` in the repository for schemas and commands.

## Critical-synthesis workflow (v4.2)

Default to problem-led scholarly synthesis when drafting or substantially rebuilding
a review. Definitions and equations introduce a comparison; they do not complete it.
Language-only polishing and short transitions do not need an artificial literature essay.

1. **Diagnose the argument, not just length.** Identify definition-only subsections,
   paper-by-paper lists, unsupported citation bundles, repeated generic limitations
   and headings with no independent scientific question. Propose merging/splitting
   around questions; preserve an old-to-new map for equations, figures and evidence.
   Read [argument design](references/critical-synthesis.md).
2. **Read into a comparison matrix.** For each important study record the actual
   construction, data, comparator, validation, findings and limitations with field-level
   locations. Distinguish full text, inspected excerpt and abstract. Unknown is not
   a study failure. Read [study comparison contract](references/study-comparisons.md).
3. **Design each coherent subsection.** Record its question, proposed answer,
   comparison axes, study clusters, paragraph functions, bounded conclusion and open
   question in `synthesis_plan.json`. A thin heading should be merged or assigned a
   clear transition role, not padded. Sparse evidence needs an explicit search rationale;
   do not invent a second study, opposition, numerical comparison or mechanistic cause.
4. **Calibrate one representative sample.** Choose a difficult central subsection,
   complete its records, draft and review it, and show it with an explanation of its
   comparative reasoning. Record the user's actual feedback against that exact version.
   Do not mark a sample approved because the user approved the outline or asked to proceed.
   In an explicitly unattended run, reuse existing user preferences and proceed with
   provisional model calibration without pausing for a sample response; keep approval
   flags false. Supervised tasks retain actual sample feedback. Continue independent
   evidence/planning work while requested feedback is pending. See
   [depth review and calibration](references/depth-review.md).
5. **Write complete argument units.** Keep all paragraph/subsubsection children in
   context. Organize by questions and dimensions, integrating studies in comparisons.
   Explain agreements, disagreements, alternative explanations and noncomparability.
   Distinguish source findings, review-author inference and proposed protocol. Retain
   necessary mechanism/math, connecting it to empirical choices and tested boundaries.
6. **Review the complete subsection.** Require passage-based judgments on question,
   comparisons, explanation, evidence scope and conclusion. Explicitly reject a
   definition+equation subsection masquerading as a completed core synthesis. Give
   actionable issues and missing evidence, not a word-count/score target. Both a
   structural/source check and a substantive review must pass; neither proves the other.
7. **Review chapter and manuscript coherence.** Check that local conclusions develop
   the review's contribution, that comparisons use consistent tasks/terms, and that
   neighboring sections do not repeat the same introduction. Recheck every changed
   claim; translate only after the English candidate is stabilized and accepted for use.

### Concept, counterevidence and gap contracts

For a new review or substantive restructure, adapt three useful ideas from
`scholarly-agent-skills`: a stable concept model, counterargument-first planning,
and an explicit prior-work-to-contribution comparison. Fold them into the existing
study registry, synthesis plan and claim/evidence pass; do not create parallel
ledgers or add model calls/review rounds.

1. **Stabilize concepts that can change the conclusion.** Extend the existing
   terminology/glossary record only for central or easily conflated concepts. For
   each, state the meaning used in this review, the closest terms it must not be
   merged with, preferred English/Chinese labels, scope, and source or equation
   anchors where relevant. In fermentation reviews this can include MSE versus
   RMSE, measured versus latent state, and parameter learning versus residual
   correction. Apply the same distinctions in prose, equations, figures, tables
   and translation. Revise the record only when evidence or intended meaning
   changes, then invalidate only dependent cached outputs.
2. **Preflight central claims against real counterevidence.** Before drafting a
   central thesis or major comparison, use the existing evidence matrix to note
   the strongest relevant contrary finding, alternative explanation, and boundary
   or non-comparable condition. Attach source IDs and locations. If the search finds
   no counterexample, record the search scope; do not turn that result into proof
   that none exists. Use the preflight to support, narrow, qualify or leave the
   claim unresolved. Do not invent an opposing view or require a separate
   paragraph-level exercise for routine claims.
3. **Separate field gaps from this review's contribution.** In the existing
   synthesis plan, distinguish (a) what the located studies establish, (b) which
   condition, method or comparison remains unsupported in the searched corpus,
   and (c) what this review contributes versus what future research is proposed
   to do. Bind each gap statement to corpus coverage and supporting source IDs.
   Missing metadata, an unlocated paper, or a narrow search is not evidence that
   a method or study does not exist. Describe absence claims only within the
   documented search scope.

These contracts apply when concepts, disputed claims or novelty/gap claims are
material to the requested review. For language-only edits and checkpoint resumes,
reuse current hash-valid records and apply only the affected contract. Keep review
verdicts, evidence uncertainty and search limitations in audit records; manuscript
prose should present the resulting scientific distinctions directly. This adapts
workflow ideas, not the upstream repository's complete skill set or fixed source
tiers; source quality remains field- and claim-specific.

### Runtime selection and limits

`synthesis_pipeline.py init|audit|revise` is the v4.2 candidate workflow; see
`reviewforge-runtime/README_SYNTHESIS_ZH.md`. It generates whole-subsection drafts
and hash-bound model-review reports in `workspace/synthesis_candidates/` and never
silently replaces `review_en.tex`, the original, or an active v4 checkpoint.
`resume_review_v4.bat` remains the legacy bounded-block workflow: running that command
alone does **not** apply this new architecture. Do not describe a legacy run as a
completed critical-synthesis upgrade. Reconcile source changes before reusing plans
or approved samples. Human feedback calibrates preferences; model reviews remain
provisional. Technical validation and more words do not guarantee author satisfaction
or journal readiness.


### Original scientific-figure contract

Before adding figures or revising a data-light manuscript, use [figure selection](references/figure-selection.md)
to identify missing comparisons, reconcile excluded rows, and decide which candidates merit space.
For cross-study validation maps, follow the evaluation-level ledger and final reading tests in that guide.

For figure redesigns, use [figure storyboard and rendered critique](references/figure-storyboard-and-critique.md)
before drawing. Bind visual objects, localized labels and connections to the source
and use the existing final-size inspection to evaluate actual rendered panels.

Use original local drawing code, not Vivid code, templates or assets (its license
requires separate permission for adaptation). Borrow only general workflow ideas:
choose the scientific question and route first, use distinct a-d panel roles,
semantic colors and explicitly authored connections. Conceptual diagrams must not
invent empirical data; numerical plots retain datum-level source IDs and compatible
units/protocols. Do not add an illustration merely to increase figure count.

Generated publication plans default to one-column inclusion. Render native 89 x
68 mm diagrams, wrap/shorten labels rather than shrink fonts, and retain PDF, editable
SVG and authored spec in the manifest. Do not emit PNG copies on every export.
`figure_contract.py` checks declared inclusion width, page-area fraction (<=1/8),
vector text size and page clipping. Mathematical scripts are distinguished by
relative size and baseline displacement; small ordinary labels must still fail.
Oversized legacy overviews require re-layout, not blind scaling.

These are standalone checks at declared width, not measurements of final manuscript
placement or proof of nonoverlap/semantic correctness. Manifests keep visual status
PENDING and final_manuscript_placement_verified=false. Final compiled manuscript
visual QA remains required; technical PASS never implies scientific approval.


### Bounded long-section reconstruction
For subsequent major_revision starts, substantial long sections use source-covered
argument units, complete-candidate checkpoints and independent unit reviews before
whole-section/global scientific review. Filter inputs to the current source blocks
and study facts. Preserve analytical derivations without inventing empirical citations.
Cache identity includes planning/writing/review rules and upstream findings; changed
upstream findings invalidate pending reports as well as accepted reviews. Scoped
repairs keep unaffected units. Never append truncated JSON/TeX or treat a nonstream
wait heartbeat as evidence of continuous output. Do not restart an active run merely
to deploy this change. Existing completion-mail-shutdown authorization remains intact.


### Local repair and bounded recovery
Prefer source-ID paragraph patches for up to three in-place revisions, preserving
unaffected text, exact mathematics, numbers and existing citations. Independently
review the entire patched unit. API/JSON errors propagate to checkpoint recovery;
only deterministic LocalPatchRejected triggers full-unit fallback. Defer failed
units while processing others; never assemble before all pass. Persist cumulative
per-context limits (four full drafts, six paragraph patches) across restarts.
Use bounded same-process recovery for transient failures/deferred unit passes,
without rerunning fact extraction or bypassing scientific rejection. Respect long
quota cooldowns. Completion-email-shutdown remains conditional on verified new
bilingual delivery and confirmed send.

## Source-type reading and compact evidence intake

When importing literature or preparing a focused comparison, consult
`references/source-reading-packets.md`. Distinguish primary-study mechanism and
validation extraction from review field-map extraction; record text and figure
capture separately from scientific support. Use exact located evidence on demand
and reuse hash-bound extracts. The optional offline `scripts/evidence_packet.py`
builds budgeted source packets without model calls or silent truncation. Integrate
these checks into the existing synthesis pass, not additional review loops.
