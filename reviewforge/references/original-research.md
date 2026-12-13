# Original experimental and computational research

Use this module for a paper whose contribution is original data, experiments, observations, or simulations. Keep the primary claim tied to the author's actual study. Identify target venue, output language and format from the request. Work on evidence-backed sections while gathering missing information that affects the rest.

## PowerShell workflow

Use the runtime's `Run-OriginalResearch.ps1 -StudyPath study.json -DataPath observations.csv -OutputDirectory study-output` for unadjusted comparisons across independent groups with one numeric endpoint per unit. The repository's `reviewforge-runtime/examples/plantgrowth-study.json` shows the required fields. Set `assume_independent` only when the study record supports treating each row as a separate unit or when it is explicitly declared as an analytical assumption. The designated control must occur in the CSV. Paired, longitudinal, blocked, censored and multivariable analyses require a study-specific workflow.

Install the runtime's research and PDF preview dependencies and make XeLaTeX available on PATH. The workflow runs locally without model API requests. It exports an English article draft, Overleaf project (choose XeLaTeX), vector figure and JSON results. The draft uses the supplied scientific background, design and limitations. Review venue-specific interpretation, literature and authorship before submission. The workflow verifies the output on reuse against the saved input, implementation and artifact hashes. Use a new output directory for changed inputs or code.

To reproduce the example, obtain the public [PlantGrowth CSV](https://raw.githubusercontent.com/vincentarelbundock/Rdatasets/master/csv/datasets/PlantGrowth.csv) and use it as the data path. The dataset and its attribution are described in the [R datasets manual](https://stat.ethz.ch/R-manual/R-devel/library/datasets/html/PlantGrowth.html).

## Data and design

1. Inventory the source files, methods notes, controls and comparison groups, batch or subject identifiers, measurement units, exclusions, missing values, and recorded deviations. Keep raw inputs immutable. Distinguish a biological experimental unit from a technical repeat, a time point, or an augmented sample.
2. Write down the question, primary outcome, comparison, and study design. For predictive work, record training, validation and test membership at the appropriate independent unit. Verify that preprocessing and model selection use only allowed partitions.
3. Record missing evidence against the comparisons it affects. A CSV may support a descriptive plot while leaving the causal comparison blocked if allocation or controls are undocumented. With only a protocol or hypothesis, write a study plan or a clearly marked draft of available sections.

## Analysis and manuscript

1. Run reproducible analysis on supplied data when authorized. Save scripts, settings and outputs with their input identifiers. Derive tables and figures from those outputs. Label simulations and digitized observations by their provenance.
2. Draft Methods, then Results, Discussion, Introduction and Abstract. Methods describe the work performed. For each Results claim, report the affected groups, independent sample count, effect or error, units and relevant uncertainty. Interpret the result at the strength supported by its design. Keep exploratory results distinct from prespecified outcomes.
3. Compare the primary claim to prior work and explain limitations at the point where they affect interpretation. Use the venue's citation and structure requirements. A review-specific citation minimum does not apply to this module unless the user asks for it.

## Review and delivery

For original computations supporting manuscript claims, apply the relevant [analysis checks](pre-submission-audit.md#five-checks-for-manuscript-analysis) before marking the results verified. Use the venue comparison when asked to evaluate journal fit or submission readiness.

Use the existing figure and bilingual delivery guidance for the requested output, starting with [bilingual scientific assets](bilingual-scientific-assets.md) and [figure storyboard](figure-storyboard-and-critique.md). Reconcile key values across analysis outputs, tables, figures, prose, abstract and translated versions. Use [offline regression](offline-regression.md) for known mismatches and inspect final rendered pages. Report any scientific question that remains unresolved with its affected claim. Keep experiments, results, approvals and author records tied to supplied evidence.
