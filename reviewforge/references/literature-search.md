# Searching before synthesis

The new-topic PowerShell entry runs discovery before drafting. Existing approved jobs keep their frozen worker, counters and source bindings. For an audit of an existing review, run the same discovery stage separately. No model key is needed for this mode.

```powershell
.\reviewforge-runtime\Run-ReviewForge.ps1 -SearchOnly -Topic "Hybrid modelling of microbial fermentation" -ManuscriptPath .\main.tex -SearchPlan .\search.json -JobDirectory .\search-audit
```

The public topic and the explicitly selected terms and seed identifiers go to academic services. The manuscript stays local. Use public search terms only. The audit compares DOI strings extracted locally, including any DOI outside the reference list. Check the denominator against the bibliography. Supply catalogue inputs with `-LiteraturePath`. Relative paths resolve from the working directory.

## Specify the question and freeze the plan

A plan is optional. For new topics supply it with `-SearchPlan` on the usual launch command. To keep unrelated terms out, specify every axis for a custom field. A minimal example follows.

```json
{
  "broad": ["bioreactor hybrid modelling", "semiparametric bioprocess models", "bioprocess grey box", "bioprocess gray box"],
  "validation": ["hybrid fermentation held out runs", "bioreactor model validation data"],
  "counterevidence": ["hybrid bioprocess model transfer limitations"],
  "seeds": ["10.1016/j.compchemeng.2022.107952"],
  "benchmarks": ["10.1002/cite.202200237"],
  "page_size": 50,
  "pages": 2
}
```

1. Search broadly for the process and the methods. Include historical terms, spelling variants and competing methods. Keep metrics and validation terminology out of this first screen. Crossref and Europe PMC use their own query semantics. A string beginning with `TITLE_ABS:` is sent only to Europe PMC. Use simple public phrases in at least one query per axis.
2. Follow both references and citing papers through OpenAlex for up to six seed DOIs. By default take up to two eligible broad hits. Trace method papers as well as applications. Inspect gaps, unindexed material and alternate versions. A large citation count confers no scientific priority.
3. Run independent validation and counterevidence searches. Validation phrases also search DataCite for repositories. Check data availability and full texts. Separate method examples, simulations, assay calibration, held-out validation and implemented decisions. Before claiming paired external validation, identify the experimental unit, training, preprocessing, tuning, early stopping, reference, prediction origin and matched scores. Link preprints, journal reports and shared datasets to the same experiments. Investigate discordant results explicitly.
4. Freeze benchmark DOIs separately before running. They cannot be seed DOIs. Compare their recovery with retrieval of the local bibliography. Record why each missing item matters. Do not use benchmark titles or DOIs to tune the queries and then present recovery as independent. Leave the check unconfigured when no such set exists. A match count provides no population recall estimate.
5. Preserve the plan, dated query log, response digests, provenance, no-DOI records, suspected versions, failures and reasons for exclusions. Keep a decision per report and per study. Only verified claims can enter the text. Retain useful architecture papers even when paired errors are unavailable. Reuse approved material and review changed claims only.

## Diagnose missing bibliography entries

To compare a broader search to an earlier completed search, include the earlier `literature_search` directory in a new audit. Retain the same public topic and all original references. The new input may include more references.

```powershell
.\reviewforge-runtime\Run-ReviewForge.ps1 -SearchOnly -Topic "Hybrid modelling of microbial fermentation" -ManuscriptPath .\main.tex -SearchPlan .\broader.json -CompareSearch .\search-audit\literature_search -JobDirectory .\expanded
```

The optional plan fields below illustrate independent routes to missed material. A custom plan overrides the automatic field-specific expansion. Put sampling criteria in the protocol before interpreting the results.

```json
{
  "titles": ["dynamic flux balance analysis", "soft sensor calibration"],
  "datasets": ["yeast cultivations", "fermentation process data"],
  "rank_terms": ["hybrid bioprocess modelling"],
  "epmc_lite": true
}
```

- `titles` adds up to 24 Crossref title queries. `datasets` adds up to 8 independent DataCite searches, including cases where validation terminology is absent from repository titles. New fermentation hybrid reviews include dedicated title and dataset queries by default when no custom plan is supplied.
- `rank_terms` accepts up to 16 phrases. Each retrieves up to 1,000 short Crossref records. Repeat a previous phrase to look below the old cutoff. Ranks can change between snapshots. The discovery list saves these title leads separately from scientific acceptance. The normal per-run intake and metadata lookup caps still apply.
- Europe PMC uses cursor pages of at most 20 records within the original total window. On timeout, the client can switch to lightweight metadata and fetch the remaining window from the same cursor. `epmc_lite` selects lightweight responses from the start. Check `europe_pmc_windows`, `incomplete_paging`, and `bounded_windows` in the report. A complete window can cover only part of the available results. A narrowed fallback is logged under its own query. Successful recovery preserves earlier failures and the partial status. Resume after any reported service cooldown.
- `comparison.json` reports the baseline denominator, new retrieval routes with query keys and ranks, items only seen earlier, seed or direct-lookup hits, and outstanding gaps. Exact DOI checks can establish whether a service indexes an item. Keep them in a separate diagnostic log. Do not count a supplied DOI or a seed as independent discovery. Describe post hoc searches as such. A known-item check cannot establish recall across the field.
- For every gap check publication type, identifier version, original queries, page limits, citation links and index coverage. If several causes are plausible, keep that ambiguity visible. Check whether an apparently new record is an earlier publication, a dataset version or an additional report of an existing study.

## Interpret the outputs

Under `literature_search/` in the audit directory or frozen fresh run, inspect `plan.json`, `queries.json`, `candidates.json` and `report.json`. A repeated run verifies saved response hashes and uses the same cache. `attempts.json` preserves earlier interrupted or partial query logs. The fresh workflow additionally writes `intake.json` and a source coverage report. A title match is provisional. Related versions and data-only hits stay available for screening. Up to 15 relevant leads from citation tracing and short ranking records can receive a separate DOI metadata lookup. The normal evidence intake cap still applies.

Use a separate directory for a changed plan, an updated database snapshot or a new attempt at a failed search. Core searches use 1–3 windows of 1–100 records per phrase, with up to eight phrases per axis. Europe PMC splits this allowance into smaller requests. The optional rank audit has its own 1,000-record limit per phrase. A lightweight or title/abstract fallback can have different coverage. The log keeps the original failure. A service cooldown defers that provider and leaves the others available. For `-SearchOnly`, exit 2 means wait until the recorded deadline and resume the same command. Exit 1 indicates a failed stage or invalid request. Inspect the JSON even on exit 0. `partial` means gaps remain and `retrieved` means the bounded requests succeeded. Both leave scientific acceptance open. An entirely missing search axis or missing citation tracing blocks new drafting.

For each manual screening decision record the report DOI, study identifier, role, location consulted, inclusion or exclusion reason and unresolved questions in the local project. Treat unavailable texts and negative searches as uncertainty. Save the scope of any additions after the original cutoff separately. Do not convert a targeted update into a systematic-review claim.
