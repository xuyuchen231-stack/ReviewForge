"""Analyze and publish a study with one independent-group continuous endpoint."""
import argparse
import csv
import hashlib
import io
import json
import math
import random
import shutil
import statistics
import subprocess
import tempfile
from pathlib import Path
from zipfile import ZipFile

from scipy import stats


FIELDS = (
    "title", "question", "background", "outcome", "unit", "id_column",
    "group_column", "value_column", "control", "source", "design", "limitations",
)
ARTIFACTS = ("analysis.json", "article.pdf", "figure.pdf", "overleaf.zip")


def read_inputs(study_bytes, data_bytes):
    study = json.loads(study_bytes.decode("utf-8-sig"))
    if not isinstance(study, dict):
        raise ValueError("study manifest must be a JSON object")
    for key in FIELDS:
        if not isinstance(study.get(key), str) or not study[key].strip():
            raise ValueError(f"study manifest requires a nonempty {key}")
        study[key] = study[key].strip()
    if study.get("assume_independent") is not True:
        raise ValueError("this analysis requires assume_independent=true and one row per independent unit")
    columns = [study[key] for key in ("id_column", "group_column", "value_column")]
    rows = csv.DictReader(io.StringIO(data_bytes.decode("utf-8-sig"), newline=""))
    headers = rows.fieldnames or []
    if len(set(columns)) != 3 or len(set(headers)) != len(headers) or not set(columns) <= set(headers):
        raise ValueError("CSV requires distinct headers for unit ID, group and endpoint")
    groups = {}
    seen = set()
    for row in rows:
        if None in row or None in row.values():
            raise ValueError(f"CSV row {rows.line_num} does not match the header")
        unit, group, raw = (row[column].strip() for column in columns)
        if not unit or not group:
            raise ValueError(f"CSV row {rows.line_num} lacks a unit ID or group")
        if unit in seen:
            raise ValueError(f"duplicate experimental unit on CSV row {rows.line_num}")
        seen.add(unit)
        try:
            value = float(raw)
        except ValueError:
            raise ValueError(f"CSV row {rows.line_num} requires a numeric endpoint") from None
        if not math.isfinite(value):
            raise ValueError(f"CSV row {rows.line_num} requires a finite endpoint")
        groups.setdefault(group, []).append(value)
    control = study["control"]
    if control not in groups or len(groups) < 2 or min(map(len, groups.values())) < 2:
        raise ValueError("CSV requires the named control, another group and at least two units per group")
    return study, {name: groups[name] for name in [control, *sorted(set(groups) - {control})]}


def analyze(study, groups):
    summaries = []
    for name, values in groups.items():
        n = len(values)
        mean = statistics.mean(values)
        sd = statistics.stdev(values)
        margin = stats.t.ppf(0.975, n - 1) * sd / math.sqrt(n)
        summaries.append({
            "group": name, "n": n, "mean": mean, "sd": sd,
            "ci95_low": float(mean - margin), "ci95_high": float(mean + margin),
        })
    samples = list(groups.values())
    all_values = [value for sample in samples for value in sample]
    grand_mean = statistics.mean(all_values)
    total_ss = sum((value - grand_mean) ** 2 for value in all_values)
    if not total_ss or all(row["sd"] == 0 for row in summaries):
        raise ValueError("ordinary ANOVA requires positive residual variance")
    test = stats.f_oneway(*samples)
    between_ss = sum(row["n"] * (row["mean"] - grand_mean) ** 2 for row in summaries)
    if not all(math.isfinite(value) for value in (total_ss, between_ss, test.statistic, test.pvalue)):
        raise ValueError("ANOVA produced non-finite results")
    return {
        "source": study["source"], "outcome": study["outcome"], "unit": study["unit"],
        "groups": summaries,
        "anova": {
            "method": "Ordinary one-way ANOVA",
            "df_between": len(groups) - 1, "df_within": len(all_values) - len(groups),
            "f": float(test.statistic), "p": float(test.pvalue),
            "eta_squared": between_ss / total_ss,
        },
    }


def tex_escape(value):
    replacements = {
        "\\": r"\textbackslash{}", "{": r"\{", "}": r"\}", "#": r"\#",
        "$": r"\$", "%": r"\%", "&": r"\&", "_": r"\_",
        "^": r"\textasciicircum{}", "~": r"\textasciitilde{}",
    }
    return "".join(replacements.get(char, char) for char in value)


def manuscript(study, results):
    t = {key: tex_escape(study[key]) for key in FIELDS}
    a = results["anova"]
    means = results["groups"]
    n = sum(row["n"] for row in means)
    p_value = "p below numerical precision" if a["p"] == 0 else rf'\(p = {a["p"]:.4g}\)'
    omnibus = rf'\(F({a["df_between"]}, {a["df_within"]}) = {a["f"]:.4g}\), {p_value}'
    group_rows = "\n".join(
        f'{tex_escape(row["group"])} & {row["n"]} & {row["mean"]:.4g} & {row["sd"]:.4g} & '
        f'{row["ci95_low"]:.4g} to {row["ci95_high"]:.4g} ' + r"\\"
        for row in means
    )
    low = min(means, key=lambda row: row["mean"])
    high = max(means, key=lambda row: row["mean"])
    return rf"""\documentclass[11pt]{{article}}
\usepackage[margin=25mm]{{geometry}}
\usepackage{{booktabs,graphicx,amsmath}}
\makeatletter
\newenvironment{{resultfigure}}{{%
  \par\medskip\noindent\begin{{minipage}}{{\linewidth}}\centering\def\@captype{{figure}}%
}}{{\end{{minipage}}\par\medskip}}
\makeatother
\begin{{document}}
\begin{{center}}
{{\Large\bfseries {t['title']}}}
\end{{center}}
\begin{{abstract}}
{t['question']} We analyzed {n} observations across {len(means)} groups using one-way analysis of variance. Group means ranged from {low['mean']:.4g} to {high['mean']:.4g} ({t['unit']}). The omnibus comparison yielded {omnibus}. {t['limitations']}
\end{{abstract}}

\section{{Introduction}}
{t['background']} The study question was as follows. {t['question']}

\section{{Methods}}
{t['design']} The endpoint was {t['outcome']} ({t['unit']}). The designated control was {t['control']}. Each recorded experimental unit contributed one observation. The analysis included all supplied rows.

We used ordinary one-way analysis of variance to compare group means, assuming independent observations with approximately normal residuals and common within-group variance. Group mean intervals are two-sided 95\% Student \(t\) intervals. We report the fraction of the observed total sum of squares attributable to between-group differences as \(\eta^2\).

\section{{Results}}
Table~\ref{{tab:outcomes}} summarizes the endpoint by group. The largest observed mean was {high['mean']:.4g} ({tex_escape(high['group'])}), and the smallest was {low['mean']:.4g} ({tex_escape(low['group'])}). The omnibus test gave {omnibus}, with \(\eta^2 = {a['eta_squared']:.4g}\). Figure~\ref{{fig:observations}} shows individual observations and interval estimates.

\begin{{table}}[htbp]
\centering
\caption{{{t['outcome']} by group ({t['unit']}).}}
\label{{tab:outcomes}}
\begin{{tabular}}{{lrrrr}}
\toprule
Group & \(n\) & Mean & SD & 95\% CI \\
\midrule
{group_rows}
\bottomrule
\end{{tabular}}
\end{{table}}

\begin{{resultfigure}}
\includegraphics[width=.72\linewidth]{{figure.pdf}}
\caption{{Individual observations and group means with 95\% confidence intervals.}}
\label{{fig:observations}}
\end{{resultfigure}}
\section{{Discussion}}
The omnibus comparison addresses differences among group means. Individual comparisons with the control would require separate estimates and a plan for multiple comparisons. {t['limitations']}

\section*{{Data availability}}
{t['source']}
\end{{document}}
"""


def export(stage, study, groups, results):
    import fitz
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    figure = Figure(figsize=(6, 3.1), layout="constrained")
    FigureCanvasAgg(figure)
    axis = figure.subplots()
    jitter = random.Random(0)
    for index, row in enumerate(results["groups"]):
        values = groups[row["group"]]
        positions = [index + jitter.uniform(-0.19, -0.04) for _ in values]
        axis.scatter(positions, values, s=15, color="0.45", alpha=0.8)
        axis.errorbar(index + 0.12, row["mean"],
                      yerr=row["ci95_high"] - row["mean"], fmt="D",
                      color="black", capsize=3, markersize=4)
    axis.set_xticks(range(len(groups)), list(groups), parse_math=False)
    axis.set_ylabel(f"{study['outcome']} ({study['unit']})", parse_math=False)
    axis.spines[["right", "top"]].set_visible(False)
    figure.savefig(stage / "figure.pdf")
    (stage / "article.tex").write_text(manuscript(study, results), encoding="utf-8")
    for _ in range(2):
        result = subprocess.run(
            ["xelatex", "-interaction=nonstopmode", "-halt-on-error", "article.tex"],
            cwd=stage, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            encoding="utf-8", errors="replace", timeout=120,
        )
        if result.returncode:
            raise ValueError(f"XeLaTeX build failed:\n{result.stdout[-3500:]}")
    log = (stage / "article.log").read_text(encoding="utf-8", errors="replace")
    if any(marker in log for marker in (
        r"Overfull \hbox", r"Overfull \vbox", "Missing character:", "undefined references",
    )):
        raise ValueError("compiled manuscript has overflow, missing glyphs or unresolved references")
    with fitz.open(stage / "article.pdf") as pdf:
        pdf_text = " ".join(" ".join(page.get_text().split()) for page in pdf)
        if not all(section in pdf_text for section in (
            "Abstract", "Introduction", "Methods", "Results", "Discussion", "Data availability",
        )):
            raise ValueError("compiled manuscript is missing required sections")
    with ZipFile(stage / "overleaf.zip", "w") as archive:
        archive.write(stage / "article.tex", "article.tex")
        archive.write(stage / "figure.pdf", "figure.pdf")


def digest(content):
    return hashlib.sha256(content).hexdigest()


def run(study_path, data_path, output):
    study_bytes, data_bytes = study_path.read_bytes(), data_path.read_bytes()
    inputs = {
        "study_sha256": digest(study_bytes), "data_sha256": digest(data_bytes),
        "workflow_sha256": digest(Path(__file__).read_bytes()),
    }
    if output.exists():
        try:
            receipt = json.loads((output / "run.json").read_text(encoding="utf-8"))
            if receipt["inputs"] == inputs and all(
                receipt["artifacts"][name] == digest((output / name).read_bytes())
                for name in ARTIFACTS
            ):
                return True
        except (OSError, ValueError, KeyError, TypeError):
            pass
        raise ValueError("output directory already exists without a matching verified run")
    study, groups = read_inputs(study_bytes, data_bytes)
    results = analyze(study, groups)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".original-research-", dir=output.parent) as tmp:
        stage = Path(tmp) / "build"
        stage.mkdir()
        final = Path(tmp) / "delivery"
        final.mkdir()
        export(stage, study, groups, results)
        (stage / "analysis.json").write_text(
            json.dumps(results, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8"
        )
        for name in ARTIFACTS:
            shutil.move(stage / name, final / name)
        receipt = {
            "inputs": inputs,
            "artifacts": {name: digest((final / name).read_bytes()) for name in ARTIFACTS},
        }
        (final / "run.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
        final.rename(output)
    return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--study", type=Path, required=True)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        cached = run(args.study, args.data, args.output)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Original research: {error}\n")
    print(f"{'Verified existing' if cached else 'Produced'} manuscript: {args.output / 'article.pdf'}")


if __name__ == "__main__":
    main()
