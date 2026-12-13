# ReviewForge for Windows

ReviewForge runs its scientific workflow on the installed computer. The public website serves documentation and downloads. A configured model provider receives the source context required for inference and public literature services receive search terms.

## Install and run

1. Install [Python 3.10 or newer](https://www.python.org/downloads/windows/) and [XeLaTeX](https://miktex.org/download). Ensure XeLaTeX is on PATH and install the TeX packages needed by your manuscript. Install PyMuPDF in the selected Python environment with **python -m pip install PyMuPDF**. Restart the app after a PATH change.
2. Double-click **ReviewForge-Setup-x64.exe**. The app installs for the current Windows user and includes the ReviewForge code. Use **检查运行环境** to check the external dependencies. You can select a particular python.exe if you have several environments.
3. Select your existing local TokenHarbor free .env file. New setups may use the [example configuration](../reviewforge-runtime/.env.example) as a template with their own free account configuration. Keep configuration outside the installation folder and public repositories. The desktop stores the selected path, and the runtime validates the free provider and retains its account ledgers.
4. Enter a topic and optionally select a manuscript and reference files. **开始新综述** starts or reopens the matching local job. New jobs are under **%LOCALAPPDATA%\ReviewForge\runs**. **打开任务** supports current fresh jobs and formally prepared incremental jobs. Choose the folder containing fresh_entry.json, reviewforge_entry.json, or job.json. **继续此任务** uses the existing locks and checkpoints.
5. **导出 PDF 与 Overleaf** becomes available after the runtime verifies all three final artifacts. Choose a destination folder that does not contain the final filenames. It copies the English PDF, Chinese PDF and full source ZIP to that folder.

The work-unit count is phase-specific. The token display is based on the existing local usage journal and can contain unknown charges. A stopped background process or a compiled preview alone doesn't unlock final delivery. Uninstalling the program leaves user jobs and settings in **%LOCALAPPDATA%\ReviewForge**.

## Optional pre-submission assessment

Select a searchable English review PDF in **稿件** and choose **投稿前评估**. Enter the journal and optionally three to eight PubMed IDs. Leaving the IDs blank selects up to five same-journal reviews by local text similarity from recent PubMed records. Review the comparators for relevance. The local reader first rates randomized abstracts, then records six page-supported ratings. Each stage is saved when submitted. Open **打开评估报告** to see the local report and sources. These editorial priorities are separate from writing, acceptance, resumption and export.

The optional checkbox sends masked abstracts and selected manuscript text to the configured free TokenHarbor models. It starts unchecked. Article content may reveal its origin. Public literature lookup sends journal or article identifiers to PubMed. Local scores and receipts are stored under **%LOCALAPPDATA%\ReviewForge\assessments**. See [scoring and privacy details](../reviewforge/references/pre-submission-audit.md#optional-scored-comparison).

## Build

Run **.\desktop\Build-Installer.ps1 -InnoCompiler 'C:\Program Files (x86)\Inno Setup 6\ISCC.exe'** from the repository on Windows. The build uses the Windows .NET Framework compiler, stages public tracked runtime files, runs the desktop construction check, compiles the installer, and records its SHA-256. Output defaults to **desktop-dist**. The installer is unsigned unless the publisher applies a separate Windows signing certificate.

Run **.\desktop\Build-Installer.ps1 -CheckOnly** to compile the desktop and run its self-test without installing Inno Setup or building an installer. The Windows CI job uses this same command.
