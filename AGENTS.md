# ReviewForge project instructions

## Before editing

- Read the applicable skill and the relevant entry point. Inspect the worktree, current behavior, and existing tests before changing code.
- For a local fix, identify the failing behavior and keep the patch in that component. For a change spanning the runtime, desktop, and delivery, trace the data and decide which interface owns each decision before editing. Use an isolated branch or checkout when that reduces interference with active work.
- Changes to providers, credentials, saved jobs, public deployment, or a release require authorization for that action. Reuse authorization already given for the work. Keep unrelated edits and user files intact.

## Follow the existing contracts

- The runtime owns the task lock, checkpoints, budgets, scientific acceptance, and artifact verification. The desktop displays those results and calls the formal start, resume, and export entry points.
- Preserve approved units, exact source bindings, attempt counters, rejection history, and recorded usage. Scope each repair to the affected evidence or unit.
- Preserve provider restrictions and cooldowns. Treat missing usage as unknown and distinguish a live process from completed work.
- A final delivery requires the runtime's verified EN/ZH PDFs and Overleaf ZIP for the same revision. Treat preview artifacts as previews.
- Keep private manuscripts, run logs, keys, and local configuration out of commits, public releases, and the website. Record or display only the information the user needs.

## Diagnose and verify

- Reproduce a code failure with the smallest safe case available. Use offline fixtures for lock, budget, and provider handling where possible.
- After two failures with the same symptom, stop repeating that approach. Inspect the logs and assumptions, isolate the failing layer, then test a materially different recovery. Preserve the checkpoint while investigating.
- Validate through the entry point users actually use. Prefer existing regressions. Add a focused regression when an uncovered failure can recur.
- For runtime changes, run the relevant tests in `reviewforge-runtime/tests`. For desktop changes, run `desktop/Build-Installer.ps1 -CheckOnly` and the desktop bridge tests. For an installer release, build and test the installer itself. For publishing changes, verify the live page, exact download, and checksum after the authorized publication.
- Ground acceptance in test output, source evidence, or artifact checks. Use a separate review pass for changes that affect scientific acceptance, data integrity, or releases. State which checks actually ran, who or what performed them, and which boundaries remain unverified.

## Before handing off

- Review the diff for unrelated changes, private data, and weakened acceptance criteria. Report outcomes separately from limitations, including any provider use or migration the user should know about.
- Keep source, installed build, and published release identities traceable. An offline fixture, a successful compilation, and a real provider run establish different facts.
