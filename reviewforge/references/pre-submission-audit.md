# Pre-submission audit

Use this workflow for a submission-readiness review, venue positioning, or an audit of analysis code whose outputs support manuscript claims. Open only the relevant section. A literature review uses the analysis checks for its own quantitative synthesis, model fitting, or other original computations. A narrative review without such computations uses source verification for its published-study claims.

## Five checks for manuscript analysis

1. **Inputs and analytical units.** Record source and version, units and scales, the row/column meaning, sample-to-metadata keys, duplicates, missingness, exclusions and sample counts. Distinguish independent units from technical repeats, repeated observations and derived rows. For omics, check identifier mapping and whether the chosen method's documented input is raw counts, normalized expression or another scale. For fermentation, verify batch identity, timestamps, sampling cadence, concentration units and any volume conversions.
2. **Design and implementation.** Map each primary contrast to the actual design matrix, reference levels, batch effects, repeated-measure structure and statistical assumptions. Check event and censoring codes when applicable. For prediction, split by the independent unit before fitting preprocessing, feature selection or tuning. Record which groups each split contains. Within-run time points from a held-out fermentation batch must stay out of training.
3. **Result verification.** Recompute at least one central numerical claim by an independent calculation or a known-answer case. Check effect direction, denominators, uncertainty, multiple-testing correction or enrichment background when relevant, and metric identity and units (for example, MSE versus RMSE). Compare the recomputed values with the table, plot, prose and translation. Verify that external validation claims use truly held-out evidence. Treat diagnostic plots and significant associations as evidence only for the conclusions their design supports.
4. **Changes to analysis code.** After an AI or human fix, inspect the diff against the study design. Re-run the affected analysis from fixed inputs and compare intermediate counts and key outputs. Explain expected differences in filters, contrasts, defaults, thresholds or model specification. When a fix changes the scientific result, follow that change into every affected conclusion and asset. Keep exploratory choices distinguishable from the original analysis plan.
5. **Clean reproduction and provenance.** Re-run the documented entry point from a clean environment or session without stale analytical outputs. Record data identifiers or hashes, package/runtime versions (e.g., R session info and an existing lockfile), seeds, split membership, commands, and output locations. Map primary claims to the code and output that support them. Where data, a dependency or a rerun is unavailable, identify the affected claim and the missing evidence explicitly.

Report each applicable check as verified, needs correction, or unverified, with the supporting path or finding. Mark inapplicable checks with the reason. A successful interpreter run or a rendered plot is evidence of execution only. Reuse prior verification for unchanged inputs, analysis and outputs, and recheck only what a change can affect. Use this workflow for R, Python, MATLAB or another analysis environment.

## Venue positioning with published comparators

When asked to assess fit for a specific venue, verify its current author guidance and whether it accepts the manuscript's article type. Select recent, verifiably published papers from that venue with a similar question, article type and level of evidence. Record the DOI or publisher link, why each is comparable, and whether full text or only metadata/abstract was available. Disclose a sparse comparator set or the use of adjacent venues.

Compare claim scope, contribution, methods or evidence quality, and presentation separately. For a review article, emphasize its synthesis question, how it compares studies, coverage and the strength of evidence behind its conclusions. For original research, emphasize experimental design, comparators, uncertainty and validation. If an independent comparison is requested and the setup supports it, mask author/venue cues in copies and vary the manuscript order for close calls. Describe what was actually blind and record any order-sensitive judgment. Retrieve public comparator material separately from the private manuscript evaluation.

Report venue eligibility, evidenced strengths, issues that block submission, and the smallest set of revisions that would materially improve fit. Default to a qualitative comparison. This check does not create another round for accepted text or reset an existing review budget.

## Optional scored comparison

Run only when requested for a selectable English narrative review PDF. Identify the latest file and verify its hash. Reuse the revision’s existing evidence and disagreement records. Do not resume a writing job, grade translations again or use scores to approve scientific content. Check the journal’s current author instructions separately.

Run from the repository or installed application directory in PowerShell. Supply three to eight distinct, verified same-journal PubMed IDs for a curated comparison. With no IDs, PubMed supplies up to 150 recent records and local lexical matching suggests up to five. Verify the topic match and mention the selection limits. Results from the same lookup are cached. Public search sends only journal or PMID data. Article abstracts support comparison of positioning only.

~~~powershell
$pdf = 'C:\papers\review.pdf'
$venue = 'Biotechnology and Bioengineering'
$arguments = @('-B','-X','utf8','.\reviewforge-runtime\submission_assessment.py','--pdf',$pdf,'--venue',$venue)
python @arguments
~~~

1. For a local assessment, read the returned worksheet. The first packet contains only randomized IDs and abstract text. Judge each on the clarity of the research gap and distinctive synthesis. Keep identity guesses out of the ratings. A reader familiar with the manuscript may recognize it. Disclose that and any other limits on blinding.
2. Copy the worksheet's binding and completed items to a separate JSON file with reviewer set to "skill editor" or "local reader". Run **python @arguments --ratings .\panel.json**. Fill the second worksheet the same way, then run **python @arguments --ratings .\body.json**. Use the exact same PDF, journal and optional --pmids string each time. Reopening a completed assessment reuses both receipts. A changed packet requires new ratings only for that packet.
3. Score contribution (25%), evidence (25%), technical depth (20%), structure (15%), information in displays (10%) and subject fit (5%). Use 0–10 in half points. A 5 describes the topic with substantive gaps, 7 offers a useful synthesis with a specific weakness, 9 connects a gap to well-supported implications. For each item give the page, a verifiable excerpt, the concern and a specific edit. High risk affects a core claim, medium needs material clarification, low indicates a refinement. The aggregate is an editorial judgment. Never convert it to an acceptance probability or treat the abstract ranking as a full-text comparison. Report missing evidence instead of guessing.
4. Only with authorization to send manuscript content to TokenHarbor, **--send-to-tokenharbor-free C:\private\review.env** requests automated ratings instead. This sends masked abstracts and selected manuscript text. Research details may identify a manuscript. No paid provider is permitted. Do not retry a returned or ambiguous assessment. After a confirmed 429 the module permits one route change after the cooldown, subject to existing account limits.

The desktop provides the same choices under **投稿前评估**. HTML reports, JSON receipts, cached peers and usage stay in **%LOCALAPPDATA%\ReviewForge\assessments**. A matching excerpt verifies its location only. Distinguish text extraction from visual inspection and original-data verification. Keep all private materials out of releases.

## References for this workflow

- [Rednote share on five checks for AI-assisted R analysis](https://xhslink.com/o/4LOHbvjXpnz). The checklist above adapts its categories to manuscript analysis and computational fermentation work.
- [P-Accept](https://github.com/mikutyan4/P-Accept). Its peer selection, provenance and blinding motivated the optional venue comparison. Its conference probability model is separate from this workflow.
