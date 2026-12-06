# Offline regression cases

Adapted from the paired fixtures and independent checks described in [AERS Trust Surface](https://github.com/brycewang-stanford/Auto-Empirical-Research-Skills/blob/main/docs/TRUST.md). ReviewForge's regression cases exercise its own PDF and evidence data under Python's existing unittest discovery.

| Check | Passing case | Failing case | Action |
|---|---|---|---|
| First-page layout | Abstract begins within the specified layout profile | First-page gap pushes the heading beyond that position | Inspect the rendered page and fix title or section spacing |
| Figure text | Standalone PDF uses the expected font set | Figure contains an unexpected font or its labels cannot be verified from resources | Inspect final-size figure text, adjust the source and regenerate |
| Evidence alignment | Structured report matches the primary-source row for each metric, unit and forecast window | Correct numbers are attached to the wrong forecast windows, duplicated or mislabeled | Compare the evidence locator, manuscript sentence and translation |

From the repository's runtime directory:

~~~text
python -m unittest discover -s tests -p test_offline_regression.py -v
python offline_regression.py pdf manuscript.pdf --figure figure1.pdf --heading Abstract --max-heading-top 130 --font Times-Roman
python offline_regression.py scores reference.json reported.json
~~~

Set the first-page limit from the venue or a visually approved edition, in points from the top of the page. Specify the heading verbatim and repeat the figure and font options as needed, including accepted math and style variants. Font resources are a diagnostic. Raster or outlined lettering requires visual confirmation.

Each score file is a JSON array with one object per claim. Use matching identifiers for source locator, state, metric, unit and window, with the number in value. Reference rows come from the primary table or a separate computation; reported rows come from the manuscript or its claim ledger. Check translations against the same source rows. The command compares structured rows. It does not extract claims from prose or infer that an arbitrary value is true. Use it on changed output without reopening prose or resetting review budgets.
