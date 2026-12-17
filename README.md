**Windows desktop** · [Download and setup](https://xuyuchen231-stack.github.io/ReviewForge/) · [Requirements and build instructions](desktop/README.md)

> Current prepared-task entry: [one-command PowerShell launch and checkpoint continuation](reviewforge-runtime/README_POWERSHELL_ZH.md). Completed artifacts are verified without a new API request; unfinished tasks keep their original scientific, translation and usage ledgers.
>
> Legacy candidate workflow: [v4.2 whole-subsection critical synthesis](reviewforge-runtime/README_SYNTHESIS_ZH.md). Existing v4 workspaces remain supported; they are not an automatic fallback for current incremental tasks.

# ReviewForge

**Scientific manuscript workbench · Codex/ChatGPT Skill + Windows Runtime**

![Python](https://img.shields.io/badge/Python-3.10%2B-blue) ![Platform](https://img.shields.io/badge/Platform-Windows-informational) ![LaTeX](https://img.shields.io/badge/Output-LaTeX%20%2F%20PDF-success)

**English** | [简体中文](README.zh-CN.md)

**Scientific literature reviews and original research manuscripts with traceable evidence, reproducible analysis checks, submission-readiness review, and bilingual LaTeX/PDF delivery.**

The [optional submission assessment](reviewforge/references/pre-submission-audit.md#optional-scored-comparison) pairs an anonymous comparison of same-journal abstracts with six page-supported ratings of an English review PDF. Run it separately from writing in the Skill or Windows app. Local readers can score without sending manuscript material to a model. Automated free-model scoring requires a separate opt-in.

The [pre-submission audit](reviewforge/references/pre-submission-audit.md) covers input quality, analytical design, result verification, code changes, and clean reproduction. For venue positioning, it compares the draft with relevant published papers and the target venue’s author guidance. The [original research entry point](reviewforge/references/original-research.md) supports a local PowerShell workflow for independent-group studies with one numerical endpoint per unit.

[中文使用指南](reviewforge-runtime/README_V4_ZH.md) · [Windows Runtime](reviewforge-runtime/) · [ChatGPT Skill](reviewforge/) · [Limitations](reviewforge-runtime/LIMITATIONS.md) · [Light-skills integration](reviewforge-runtime/LIGHT_INTEGRATION.md)

> **Project status:** The manuscript skill and Windows runtime are available. Researchers retain responsibility for checking evidence and deciding when a manuscript is ready to submit.

## Why ReviewForge?

**ReviewForge turns AI-assisted literature review into a traceable research workflow—not a one-shot paper generator.** It connects literature discovery, DOI metadata checks, section-level manuscript revision, model-based critique, citation audits, and bilingual LaTeX/PDF production. Checkpoints support long-running work and recovery, while source verification and final scientific judgment remain with the researcher.

**Bring your own API (BYO API).** ReviewForge does not ship API keys, hosted inference, or model credits. Users supply their own credentials, compatible HTTPS API endpoint, and supported writer, reviewer, and fallback model IDs. Different writer and reviewer models are recommended for cross-model critique; availability, pricing, and compatibility depend on the chosen provider.

## API and model configuration

From `reviewforge-runtime/`, run `setup_secret.bat` to configure credentials locally, then `check_connection.bat` to test both roles. Advanced users can edit `%USERPROFILE%\\.reviewforge\\credentials.env` (or a local ignored `.env`):

```dotenv
RF_BASE_URL=https://your-compatible-provider.example/v1
RF_API_KEY=your_private_api_key
RF_WRITER_MODEL=your_writer_model_id
RF_REVIEWER_MODEL=your_reviewer_model_id
RF_FALLBACK_MODEL=your_fallback_model_id
```

The `.env.example` file is only a configuration template, not an included API service. **Set the endpoint and model IDs to match your chosen provider.** An API key does not guarantee that every advertised model is enabled. Keep credentials outside Git, check the provider's usage and data policies, and test the chosen models before a long run.

## At a glance

```mermaid
flowchart LR
    A[LaTeX manuscript] --> B[Literature discovery]
    B --> C[Writer model]
    C --> D[Reviewer model]
    D -->|Revise| C
    D --> E[Citation and structure audits]
    E --> F[English and Chinese PDF builds]
    F --> G[Human verification]
```

[Workflow demo and release notes](docs/DEMO.md) · [中文快速上手](README.zh-CN.md)

## Overview

ReviewForge combines a reusable **manuscript skill** with a separate **Windows runtime**. Review workflows compare published results and trace claims to sources. Original research workflows connect analyses to reported results. The runtime offers checkpointed review processing and local original-research export for the supported study design.

The included example workflow targets **hybrid modeling of microbial fermentation**, particularly dynamic prediction under changing feeding and induction policies. The approach can be adapted to other scientific fields.

## Features

| Capability | Implementation |
| --- | --- |
| Literature discovery | Searches Crossref, Europe PMC and DataCite, traces citations in OpenAlex and records benchmark misses |
| Reference management | Deduplicated metadata, BibTeX export, search trace and citation-count audit |
| Multi-model collaboration | Configurable writer and independent reviewer via a compatible API provider |
| Manuscript editing | Section-by-section revision while protecting LaTeX structure and the original |
| Bilingual output | English and Chinese LaTeX, with local XeLaTeX/latexmk PDF compilation |
| Long-running workflow | Up to nine hours per run, checkpoints, and resume support |
| Quality checks | Structured reports for reference thresholds, citation consistency and build status |
| ChatGPT Skill | Reusable research synthesis, critique and evidence-review instructions |

**Evidence boundary:** DOI registration verifies bibliographic metadata, **not** whether a paper supports a specific scientific claim. A bibliography with 60 entries is not equivalent to 60 relevant, verified citations in the manuscript. Human source checking remains necessary.

## Repository structure

```text
ReviewForge/
├── reviewforge/                       # ChatGPT Skill
│   ├── SKILL.md
│   ├── agents/openai.yaml
│   └── references/
├── reviewforge-runtime/               # Windows/Python application
│   ├── README_V4_ZH.md                # Detailed Chinese guide
│   ├── reviewforge_v4.py              # v4 CLI
│   ├── import_project.py              # LaTeX project intake
│   ├── setup_secret.bat                # Local API configuration
│   ├── check_connection.bat
│   ├── check_review_v4.bat
│   ├── start_review_v4_9h.bat
│   ├── resume_review_v4.bat
│   ├── tests/
│   └── workspace/                      # Local manuscript inputs
├── README.md
└── .gitignore
```

## Quick start — Windows Runtime

### 1. Prerequisites

- Windows 10/11 with Python 3.10+ and Git
- A configured API provider supporting the writer/reviewer models
- [MiKTeX](https://miktex.org/download) or another TeX installation with `xelatex` and `latexmk` for PDF output

Clone the project and enter the runtime directory:

```powershell
git clone https://github.com/xuyuchen231-stack/ReviewForge.git
cd ReviewForge\reviewforge-runtime
```

### 2. Configure credentials locally

Run `setup_secret.bat`, then `check_connection.bat`. Credentials are saved locally and **must not** be committed. Choose your own supported writer and reviewer model IDs; access depends on your provider.

### 3. Import an existing LaTeX manuscript

Copy your complete LaTeX project, including figures, `.bib`, and any required `.sty` files, into the local workspace. You can use:

```powershell
py import_project.py "C:\path\to\paper\main.tex"
```

The main manuscript is expected at `workspace/original.tex`. Keep an independent backup of unpublished work.

### 4. Check, run, and resume

Double-click `check_review_v4.bat` to inspect the environment. Then start `start_review_v4_9h.bat`; if interrupted, use `resume_review_v4.bat`.

Alternatively, use the CLI:

```powershell
py reviewforge_v4.py preflight
py reviewforge_v4.py discover --minimum 60
py reviewforge_v4.py run --hours 9 --minimum 60
py reviewforge_v4.py resume --minimum 60
py reviewforge_v4.py audit --minimum 60
py reviewforge_v4.py compile
```

The minimum of 60 is an example project target, **not** a general journal requirement. If the manuscript fails the threshold, the audit reports that failure rather than fabricating citations.

### 5. Review outputs

Inspect the local `workspace/reports/` directory for literature, final-audit and compilation reports. On a successful TeX build, expected files include:

```text
workspace/output/review_en.pdf
workspace/output/review_zh.pdf
```

These files are only produced when the relevant stages succeed. A successful PDF build does not establish scientific validity or journal readiness.

For detailed installation and troubleshooting, see **[README_V4_ZH.md](reviewforge-runtime/README_V4_ZH.md)**.

## Install the ChatGPT Skill

The `reviewforge/` directory is a single installable skill. Its [entry point](reviewforge/SKILL.md) loads either the [literature review module](reviewforge/REVIEW.md) or the [original research module](reviewforge/references/original-research.md). [Offline regression checks](reviewforge/references/offline-regression.md) can be run for either manuscript type.

Run a supported original study from PowerShell, in `reviewforge-runtime`:

```powershell
.\Run-OriginalResearch.ps1 -StudyPath .\study.json -DataPath .\observations.csv -OutputDirectory .\study-output
```

Install `requirements-research.txt` and `requirements-preview.txt` and put XeLaTeX on PATH. The [PlantGrowth manifest](reviewforge-runtime/examples/plantgrowth-study.json) shows the input format. The offline workflow analyzes an independent-group continuous endpoint and produces an English manuscript PDF, an Overleaf ZIP, a vector figure and machine-readable analysis. The [original research module](reviewforge/references/original-research.md) describes the supported design and outputs.

The Skill helps structure research, evidence assessment and manuscript critique **within a conversation**. It does not itself execute a local Windows program or continue working after the conversation ends. Use the Runtime for local unattended processing.

## Search an existing review

New topic reviews now run broad discovery, independent validation and counterevidence searches, citation tracing and DOI coverage checks before writing. Use the [search guide](reviewforge/references/literature-search.md) for synonyms, withheld benchmarks and coverage limits. To audit a manuscript locally without launching a writing run or requiring a model key, use the command below. Only the public search terms and citation identifiers are sent to academic services.

```powershell
.\reviewforge-runtime\Run-ReviewForge.ps1 -SearchOnly -Topic "Hybrid modelling of microbial fermentation" -ManuscriptPath .\main.tex -JobDirectory .\search-audit
```

Pass `-CompareSearch .\search-audit\literature_search` in a new `-SearchOnly` job to measure additional hits against the original bibliography. Configure title, repository and deeper ranking queries in `-SearchPlan`. See the [coverage guide](reviewforge/references/literature-search.md#diagnose-missing-bibliography-entries).

## Research workflow

```text
Scope and review question
         |
Literature discovery + DOI metadata checks
         |
Claim/evidence review + source selection
         |
Section-by-section revision (writer)
         |
Independent model review (reviewer)
         |
Citation and LaTeX consistency audits
         |
English + Chinese TeX / PDF builds
         |
Human scientific verification
```

### What the checks do not prove

- Metadata matches do not validate a paper's experiments, conclusions or relevance.
- Automated review does not replace checking primary sources and quantitative claims.
- Cross-condition generalization must be evaluated on genuinely unseen operating histories.
- LaTeX compilation may require missing fonts, packages, figures or project-specific adjustments.
- The nine-hour limit is a maximum execution window, not a promise of continuous productive work.

## Tests

From `reviewforge-runtime/`:

```powershell
py -m unittest discover -s tests -v
```

## Privacy and security

The repository is public. Never push API keys, `.env`, unpublished manuscripts, confidential evidence, personal data or generated workspaces. API-based writing and review can send manuscript excerpts to your configured provider; check its privacy terms before submitting sensitive work.

## Acknowledgments

ReviewForge adapts workflow ideas from [Light-skills](https://github.com/Light0305/Light-skills) under its MIT license. This is an independent lightweight integration, **not** a complete port of its skills or an official affiliated project. See [LIGHT_INTEGRATION.md](reviewforge-runtime/LIGHT_INTEGRATION.md) and [THIRD_PARTY_NOTICES.txt](reviewforge-runtime/THIRD_PARTY_NOTICES.txt).

## Examples, screenshots and release notes

See [docs/DEMO.md](docs/DEMO.md) for an example command sequence, expected report locations, architecture diagram and v4 source-snapshot notes. Actual screenshots and PDF previews will be added only after a reproducible run using non-sensitive sample data; none are presented as completed results.

## Further reading

- [中文完整操作说明](reviewforge-runtime/README_V4_ZH.md)
- [Runtime limitations](reviewforge-runtime/LIMITATIONS.md)
- [Research review guidance](reviewforge/SKILL.md)
- [Third-party notices](reviewforge-runtime/THIRD_PARTY_NOTICES.txt)
