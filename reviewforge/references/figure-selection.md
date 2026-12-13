# Selecting evidence figures for an existing manuscript

Use before the storyboard for a new plate or when a reader finds a manuscript data-light. Reuse the existing specification and evidence store. Apply only to the affected scope.

## 1. Read the manuscript twice

First read headings, abstract, conclusion, figures and captions alone. List questions a reader cannot answer from those. Then inspect methods, prose, tables, source data and appendices for evidence relevant to each question. Identify unsupported claims separately. A new rendering cannot repair missing validation.

Build one candidate row per question. Record section, question, current display, missing comparison, source DOI and table/figure/panel, cohort or run, evaluation split, comparator, metric and units, eligible rows, missing or unstable rows, transformation, decision and reason. Keep rejected candidates for the next revision.

## 2. Decide what merits space

- Block comparisons with incompatible metrics, splits, denominators or time windows. Split into labeled facets only if a reader can still make a meaningful comparison. Keep distinct evidence types explicit.
- For verified data, write the observation that would change a reader's conclusion. Try deleting the proposed figure. If no inference disappears, improve the existing caption, table or panel instead.
- Consider a new view of an existing source when the manuscript quotes winners, extremes or averages. Retrieve the full eligible set. Reconcile total = numeric + unresolved + excluded, with a reason per nonnumeric row. Never convert an unstable fit to a zero.
- Prefer an extension to a current panel for the same task. Separate fit from held-out evaluation even if the outcome name is the same. Retain exact lookup tables where the reader needs exact values.
- Order candidates by consequence for the paper's main claim, completeness of evidence and legibility at available width. Decide add, merge, replace, keep as table, supplement, defer or reject. Stop when the next candidate repeats an answer. There is no figure quota.

## 3. Choose two encodings on paper

Compare two sketches against the same reading task. For small paired values try aligned numbers plus a relative-change bar. For many candidate models try a grouped dot-and-interval display plus exact means and a cost column. For process histories preserve sampling gaps and distinguish measurements from estimates. For evidence maps define the row universe and distinguish unreported, inapplicable and absent. Explicitly record which precision or context is lost in each alternative. Call the existing storyboard and critique for the chosen design.

## 4. Test the rendered result

Derive printed width from the target template and inclusion scale. For embedded drawings inspect the compiled page as well as any standalone proof. Reuse figure_contract for supported standalone PDFs. Keep source verification, mechanical tests, visual critique and independent review statuses separate.

1. Recalculate transformed values from unrounded source cells. Check units, baseline, sign, precision, uncertainty type and missing rows against source. Spot-check the smallest, largest, and a counterexample. Verify what the source actually calls the split.
2. At final size in grayscale, read the figure without surrounding prose. Identify the comparison, the exception and one forbidden inference. Recover two exact values if lookup matters. If the axis compresses distinctions, add a numeric column or separate detail panel. Do not truncate unfavorable observations.
3. Inspect page boundaries, ordinary label size, contrast, glyphs, line types, legend overlap, cross-references and adjacent captions. A font-size pass does not test whether close means can be distinguished.
4. Log defect, affected panel, edit, and retest. Rebuild after changes and bind acceptance to the updated artifacts. Route the final result through existing independent scientific review when required. Keep unperformed checks pending.

## Regression examples

Accept four matched fitted errors with a known denominator, all original values and a fit-only label. Reject a claim of test superiority from those same numbers. Accept reported split SD as descriptive dispersion. Reject a confidence interval derived by treating overlapping splits as independent. Reject a candidate display that silently omits unstable structures. Reject a model leaderboard assembled from unrelated scales and endpoints.

## 5. Cross-study validation matrices

Use a matrix only when the comparison across cases changes the interpretation of a claim. Document the selection rationale and the numbers of studies, cohorts and evaluations separately. A narrative selection does not establish field-wide frequencies.

Use one row per evaluation. Split fitting from held-out testing, adaptation from transfer, and simulation from implemented control. Link repeated use of a cohort by a stable identifier. Count distinct experiments only when membership is known. Report four tests per split over ten overlapping splits as four per split. Never total them to forty independent runs.

Capture the study, DOI or stable source, precise locator, task, cohort, split, evaluation role, timing of observations, forecast origin and horizon if applicable, scale, executed action, endpoint and units. A within-run state update does not demonstrate advance prediction. Identify what was available at decision time. Distinguish live within-run control from a policy revised between batches. A fitted pilot run is not independent confirmation of transfer.

Use explicit cell states for confirmed, explicitly absent, unreported, unverified and outside scope. Define every symbol in the figure. Do not infer absence from silence. Put numeric counts in cells only with a known unit. Avoid composite scores for unlike outcomes. When the main figure uses short labels, deliver a source ledger keyed to the same rows.

In a repository checkout, the optional Python standard-library check is:

    python reviewforge-runtime/evidence_matrix_check.py ledger.csv

Use the column names in the checker. Use 'unknown' or 'outside_scope' for unresolved or inapplicable fields. Allowed roles are fit, adaptation, test, simulation, control. Control means executed action with timing within_run or between_runs. For simulated policies mark execution as no and state the simulated action in the task. Held-out counts use runs or per_split. No aggregate run count is generated. Keep cohort overlap and repeated-split notes in the ledger. The checker cannot verify sources, actual independence or scientific conclusions. In a standalone skill installation apply the same checks manually.

### Acceptance cases

- Accept a study with separate adaptation and independent-test rows. Reject a positive held-out count attached to the adaptation row.
- Accept a filter evaluated on held-out runs with execution unknown. Reject labeling an unverified action as implemented control.
- Accept a controller tested only in simulation with live execution marked no. Reject a live execution flag on that same simulation row.
- Inspect the compiled page at actual width. Confirm the reader can distinguish reused training data, per-split counts, unknown execution and out-of-scope cells. Keep the denominator, evidence key and scope note visible.
