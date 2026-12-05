# Figure storyboard and rendered critique

Use for new or substantially redrawn figures. Build one visual argument per plate.
Start with the question the reader should answer and the exact evidence that supports
the visual answer. Choose two or three references with the same inferential job
(time-series validation, instrument observation, or architecture, for example).
Record the publication, figure and what the example teaches about composition.
Reusing marks, data, icons or artwork requires its own provenance and licensing.

## Before drawing

Write a short storyboard inside the existing figure specification. Define the
panel order, the hero panel, dependencies between panels, and the reader's entry
point. For each panel specify the claim, concrete visible objects, positions,
variable notation, exact short EN/ZH labels, exact source locator, and what an
arrow transfers. Distinguish physical flow, state propagation, measured signals
and training feedback with consistent colour and line styles. For example, an
offline sample informs an update but is not an online control input. Use parallel
lanes for alternative methods and branching for parallel observations.

Route quantitative panels to deterministic Python or a configured MATLAB/R
backend with reproducible input tables. Keep irregular sampling and missing cells
explicit. Published curves without available numbers can be placed from licensed
source vector artwork with a source hash, page/figure locator, a transformations
record and mark-preservation check. Render schematic zones and labels as editable
vectors. If a generated schematic is requested, use the storyboard to direct the
draft; keep equations and exact labels in the editable composition and verify
every generated mechanism against evidence before manuscript use.

## After drawing

Compare the rendered figure against the scientific brief, then inspect the exact
inclusion PDF for clipping, hierarchy, graph/axis labels, text size and bilingual
geometry. Look specifically for inferred states depicted as observations, wrong
arrow direction, copied method relationships, mismatched units, or accidental
changes to plotted marks. Record concrete defects with panel and location, repair
the affected panel and render again. Use the existing final PDF inspection and
scientific review gates. Reuse valid decisions for unchanged panels and keep
prior findings and budgets. Keep source files and figure hashes with the new
candidate, since a proof for the old artwork cannot approve a redraw.

## Independent scientific review

Review the rendered EN/ZH panels with the primary passages, tables or figure
pages that establish their structure and data. Give the reviewer the panel ID,
caption, source locator, and the exact output hashes. Require a separate
decision on model structure, arrow meaning, data provenance and cross-language
parity. For a model interface check what each block reads, computes and passes
on. For a return arrow identify the signal and its destination. Distinguish
parallel alternatives, feedback paths, and training-only information. For a
reported result verify the dataset split, units, values, and missing entries.
Record blocking issues outside the figure and fix them in the editable source.
Recheck the changed panels against the same evidence and retain both responses.
After all required decisions pass, compile both TeX mains and inspect figure
placement and labels at their final inclusion size. Deliver hashes and distinguish
independent model review from expert or journal approval.

Sources of the workflow ideas: [Happy Figure](https://github.com/BAIKEMARK/happy-figure-skill)
for topic and figure-type routing, spatial zones, explicit connections and a visible
label inventory; [PaperBanana](https://github.com/hxdflying/paperbanana) for
reference selection, storyboard, rendering, and critique against source context.
