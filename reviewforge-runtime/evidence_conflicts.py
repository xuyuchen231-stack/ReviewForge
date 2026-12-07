"""Project reusable, reviewed result/cohort records and check high-confidence conflicts."""

from collections import defaultdict
from decimal import Decimal, InvalidOperation
import re

from evidence_gate import citation_keys
from study_registry import signature, study_view


METRICS = re.compile(
    r'\b(?:N-?RMSEE|N-?RMSE|RMSEE|RMSE|WSSE|MSE|MAPE)\b'
    r'|均方根误差|均方误差|平均绝对百分比误差', re.I)
ROLES = {
    'fit': r'\b(?:fit(?:ted|ting)?|calibrat(?:ed|ion)|training|adaptation fit)\b|拟合|标定|训练',
    'independent_test': r'\b(?:independent (?:test|validation)|held[- ]out|external validation|untouched test)\b|独立(?:验证|测试)|留出(?:验证|测试)',
}
DATASET = re.compile(r'\b(?:DS[\s-]*[0-9]+|\d[\d,]*(?:\.\d+)?\s*(?:L|m3)\b)', re.I)
NUMBER = re.compile(r'(?<![A-Za-z\d.])\d+(?:\.\d+)?(?![\d.]|\.\d)')
WORDS = dict(zip('one two three four five six seven eight nine ten'.split(), range(1, 11)))
WORDS.update(zip('一两二三四五六七八九十', (1,2,2,3,4,5,6,7,8,9,10)))
COUNT = r'(?:\d+|' + '|'.join(WORDS) + ')'


def _plain(text):
    return (text.replace(r'\,', ' ').replace('~', ' ').replace('\u00a0', ' ')
            .replace('，', ',').replace('％', '%'))


def _dataset(text):
    return re.sub(r'[\s,~-]', '', _plain(str(text))).lower()


def _metric(text):
    label = str(text).strip().upper().replace('-', '')
    return {'均方误差': 'MSE', '均方根误差': 'RMSE', '平均绝对百分比误差': 'MAPE'}.get(label, label)


def _decimal(value):
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return format(number.normalize(), 'f') if number.is_finite() else None


def evidence_records(registry):
    """Derive records from current, reviewed fields; retain original facts in the registry."""
    result = {}
    for citekey, study in registry.get('studies', {}).items():
        view = study_view(registry, citekey)
        for field, cell in view['facts'].items():
            if field not in ('quantitative_results', 'sample_size') or cell['status'] != 'reported':
                continue
            for fact_id in cell['fact_ids']:
                fact = study['observations'][field][fact_id]
                review = study['reviews'].get(fact_id, {})
                value = fact['value']
                if (fact['status'] != 'reported' or not fact['anchors']
                        or review.get('status') not in ('pass', 'qualified') or not isinstance(value, dict)):
                    continue
                rows = value.get('outcomes' if field == 'quantitative_results' else 'cohorts', [])
                if not isinstance(rows, list):
                    continue
                context = str(value.get('evaluation_set', ''))
                dataset_match = DATASET.search(context)
                for row in rows:
                    if not isinstance(row, dict):
                        continue
                    dataset = row.get('dataset') or row.get('evaluation_set') or (
                        dataset_match.group() if dataset_match else '')
                    if not isinstance(dataset, str) or not dataset.strip():
                        continue
                    if field == 'quantitative_results':
                        metric, number = _metric(row.get('metric', '')), _decimal(row.get('value'))
                        if not METRICS.fullmatch(metric) or number is None:
                            continue
                        role = row.get('role')
                        if role not in ROLES:
                            observed = [key for key, pattern in ROLES.items() if re.search(pattern, context, re.I)]
                            role = observed[0] if len(observed) == 1 else None
                        details = {'metric': metric, 'value': number, 'role': role}
                        for name in ('unit', 'task', 'model', 'baseline', 'conditions', 'outcome'):
                            if row.get(name) is not None:
                                details[name] = row[name]
                    else:
                        count, cohort = row.get('independent_batches'), row.get('cohort_id')
                        if type(count) is not int or count < 1 or not isinstance(cohort, str) or not cohort.strip():
                            continue
                        shared = row.get('shared_cohort_id')
                        identity = shared.strip() if isinstance(shared, str) and shared.strip() else citekey + ':' + cohort.strip()
                        details = {'cohort_id': identity, 'independent_batches': count}
                        qualifiers = row.get('cohort_qualifiers')
                        if isinstance(qualifiers, list):
                            details['cohort_qualifiers'] = [
                                label.strip() for label in qualifiers if isinstance(label, str) and label.strip()]
                    record = {'citekey': citekey, 'dataset': dataset, 'fact_id': fact_id,
                              'source_sha256': fact['source_sha256'],
                              'locators': sorted({str(a['locator']) for a in fact['anchors']}), **details}
                    if review['status'] == 'qualified':
                        record['qualification'] = review['reason']
                    record['id'] = signature(record)
                    result[record['id']] = record
    return [result[key] for key in sorted(result)]


def _fragments(text):
    preamble, separator, body = text.partition(r'\begin{document}')
    first_line = preamble.count('\n') + 1 if separator else 1
    text = (body if separator else preamble).split(r'\begin{thebibliography}', 1)[0]
    text = re.sub(r'(?m)(?<!\\)%[^\n]*', '', text)
    start = 0
    boundaries = [match.end() for match in re.finditer(r'\n\s*\n|\\\\[ \t]*(?:\[[^]]*\])?\r?\n', text)]
    for end in [*boundaries, len(text)]:
        block = text[start:end].strip()
        keys = citation_keys(block)
        if keys:
            yield keys, _plain(block), first_line + text.count('\n', 0, start)
        start = end


def _dataset_pattern(dataset):
    # Spaces and thousands separators vary across prose, tabular TeX, and Chinese.
    name = _dataset(dataset)
    if not name:
        return r'(?!)'
    return r'(?<![A-Za-z\d])' + r'[\s,~-]*'.join(map(re.escape, name)) + r'(?![A-Za-z\d])'


def scoped_records(text, records):
    """Return only records whose study and dataset or numeric anchor occur in this unit."""
    fragments = [(keys, block, {_decimal(n) for n in NUMBER.findall(block)})
                 for keys, block, _ in _fragments(text)]
    return [record for record in records if any(
        record['citekey'] in keys and (record['value'] in numbers if 'value' in record
                                      else re.search(_dataset_pattern(record['dataset']), block, re.I))
        for keys, block, numbers in fragments)]


def _count_claims(text, row):
    scale = _dataset_pattern(row['dataset'])
    independent = r'(?:independent|separate|held[- ]out|unseen)'
    batches = r'(?:batches|batch|runs|run)\b'
    target = r'(?:industrial\s+|fed[- ]batch\s+|pilot\s+|production[- ]scale\s+){0,3}'
    patterns = [
        rf'\b({COUNT})\s+{independent}\s+{target}{scale}\s+{target}{batches}',
        rf'\b({COUNT})\s+{independent}\s+{target}{batches}\s+(?:at|of|in(?:\s+the)?)\s+{scale}',
        rf'{scale}[^。；;\n&]{{0,36}}?({COUNT})\s*(?:个|次|组)?\s*(?:独立|留出)(?:的)?(?:工业|验证|发酵|测试|中试){{0,3}}批(?:次)?',
        rf'({COUNT})\s*(?:个|次|组)?\s*(?:独立|留出)(?:的)?\s*{scale}\s*(?:工业|验证|发酵|测试|中试|补料分批){{0,3}}批(?:次)?',
    ]
    qualifiers = row.get('cohort_qualifiers', [])
    if qualifiers and re.search(scale, text, re.I):
        label = '(?:' + '|'.join(map(re.escape, qualifiers)) + ')'
        patterns.extend([
            rf'\b({COUNT})\s+{independent}\s+{label}\s+{target}{batches}',
            rf'({COUNT})\s*(?:个|次|组)?\s*(?:独立|留出)(?:的)?\s*{label}(?:验证|发酵|测试){{0,3}}批(?:次)?',
            rf'{label}(?:尺度)?的?独立实验单位(?:仍)?(?:只有|为)\s*({COUNT})\s*(?:个)?批',
        ])
    for pattern in patterns:
        for count in re.findall(pattern, text, re.I):
            yield int(count) if count.isdigit() else WORDS[count.lower()]


def inspect_text(text, records):
    """Audit supported, attributable claims. Repeated citations never add independent units."""
    by_key = defaultdict(list)
    for row in records:
        by_key[row['citekey']].append(row)
    found, cohorts, conflicts = set(), {}, {}
    cohort_mentions = set()

    def flag(kind, rows, actual, line):
        ids = sorted({row['id'] for row in rows})
        key = (kind, tuple(ids), str(actual), line)
        conflicts[key] = {'kind': kind, 'record_ids': ids, 'actual': actual,
                          'study': rows[0]['citekey'], 'dataset': rows[0]['dataset'], 'line': line}

    for keys, block, line in _fragments(text):
        audited_keys = keys.intersection(by_key)
        for citekey in sorted(audited_keys):
            available = by_key[citekey]
            # Competing citations can refer to the same scale. Only pool a whole
            # paragraph for a single attributed study; otherwise use cited sentences.
            count_segments = [block] if len(keys) == 1 else [
                sentence for sentence in re.split(r'[。；]|\.(?!\d)(?=\s|$)', block)
                if citation_keys(sentence) == {citekey}]
            for row in available:
                if 'cohort_id' not in row:
                    continue
                for count in (count for segment in count_segments for count in _count_claims(segment, row)):
                    found.add(row['id'])
                    identity = row['cohort_id']
                    cohort_mentions.add((identity, line))
                    if identity in cohorts and cohorts[identity]['independent_batches'] != row['independent_batches']:
                        flag('cohort_evidence_conflict', [cohorts[identity], row], count, line)
                    cohorts[identity] = row
                    if count != row['independent_batches']:
                        flag('independent_batches', [row], count, line)
            # A decimal plus a metric in the same clause identifies a quantitative
            # claim. Proximity and explicit datasets disambiguate matching numbers.
            is_table = '&' in block
            row_datasets = {_dataset(row['dataset']) for row in available
                            if re.search(_dataset_pattern(row['dataset']), block, re.I)}
            cells = block.split('&')
            metric_cells = [cell for cell in cells if METRICS.search(cell)]
            self_contained = any(NUMBER.search(cell) and any(re.search(_dataset_pattern(dataset), cell, re.I)
                                 for dataset in row_datasets) for cell in metric_cells)
            if is_table and not self_contained and len(row_datasets) == len(METRICS.findall(block)) == 1:
                # A single dataset and metric can be split across dedicated columns.
                clauses = [block]
            else:
                clauses = []
                for cell in cells:
                    if is_table and len(METRICS.findall(cell)) == 1:
                        clauses.append(cell)
                    else:
                        clauses.extend(re.split(r'[;；。]|\.(?!\d)(?=\s|$)', cell))
            for clause in clauses:
                metrics = list(METRICS.finditer(clause))
                datasets = {_dataset(row['dataset']) for row in available
                            if re.search(_dataset_pattern(row['dataset']), clause, re.I)}
                roles = {key for key, pattern in ROLES.items()
                         for match in re.finditer(pattern, clause, re.I)
                         if not re.search(r'\b(?:not|rather than|without|excluding)\s+(?:used (?:for|in)\s+)?$'
                                          r'|(?:并非|不是|未参与|未用于|不用于|不含)\s*$',
                                          clause[max(0,match.start()-28):match.start()], re.I)}
                if not metrics:
                    if len(roles) == len(datasets) == 1:
                        role, dataset = next(iter(roles)), next(iter(datasets))
                        rows = [row for row in available
                                if row.get('role') and _dataset(row['dataset']) == dataset]
                        if rows and re.search(_dataset_pattern(dataset) + r'\s*(?::|is\b|was\b|为|用于)?\s*(?:' + ROLES[role] + ')', clause, re.I):
                            found.update(row['id'] for row in rows)
                            if not any(row['role'] == role for row in rows):
                                flag('evaluation_role', rows, role, line)
                    continue
                for number in NUMBER.finditer(clause):
                    rows = [row for row in available if row.get('value') == _decimal(number.group())
                            and (not datasets or _dataset(row['dataset']) in datasets)]
                    if not rows:
                        continue
                    nearest = min(metrics, key=lambda m: (min(abs(m.end()-number.start()),
                                                             abs(m.start()-number.end())), m.start()>number.start()))
                    distance = min(abs(nearest.end()-number.start()), abs(nearest.start()-number.end()))
                    if distance > 110 and not (is_table and len(metrics) == 1 and len(datasets) == 1):
                        continue
                    if len(keys.intersection(by_key)) > 1 and not datasets:
                        continue
                    if [row for row in rows if row['metric'] == _metric(nearest.group())]:
                        rows = [row for row in rows if row['metric'] == _metric(nearest.group())]
                    elif len(datasets) == 1:
                        flag('metric', rows, _metric(nearest.group()), line)
                    else:
                        continue
                    found.update(row['id'] for row in rows)
                    if len(roles) == 1 and len(datasets) == 1 and all(row.get('role') for row in rows):
                        role = next(iter(roles))
                        if not any(row['role'] == role for row in rows):
                            flag('evaluation_role', rows, role, line)
    return {'status': 'CONFLICT' if conflicts else ('PASS' if found else 'NO_MATCH'),
            'matched_record_ids': sorted(found), 'distinct_cohorts': len(cohorts),
            'cohort_mentions': len(cohort_mentions),
            'conflicts': [conflicts[key] for key in sorted(conflicts)]}

def audit_documents(documents, records, output):
    """Save the exact scope and references for a local audit, including uncovered records."""
    from pathlib import Path
    from reviewforge import atomic_json

    documents = {label: {'text_sha256': signature(body), **inspect_text(body, records)}
                 for label, body in documents.items()}
    matches = {record_id for report in documents.values() for record_id in report['matched_record_ids']}
    result = {'documents': documents, 'evidence_sha256': signature(records),
              'records': records, 'unmatched_record_ids': sorted({row['id'] for row in records} - matches),
              'status': ('CONFLICT' if any(r['conflicts'] for r in documents.values())
                         else 'PASS' if matches else 'NO_MATCH')}
    path = Path(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_json(path, result)
    return result


def require_consistent(documents, records, output):
    result = audit_documents(documents, records, output)
    if result['status'] == 'CONFLICT':
        raise ValueError('Source-bound evidence conflicts; see ' + str(output))
    return result

def main():
    import argparse
    from pathlib import Path
    from study_registry import load_registry

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('registry_directory', type=Path)
    parser.add_argument('english', type=Path)
    parser.add_argument('--chinese', type=Path)
    parser.add_argument('--report', required=True, type=Path)
    args = parser.parse_args()
    documents = {'english': args.english.read_text(encoding='utf-8-sig')}
    if args.chinese:
        documents['chinese'] = args.chinese.read_text(encoding='utf-8-sig')
    result = audit_documents(documents, evidence_records(load_registry(args.registry_directory)), args.report)
    print(result['status'])
    return int(result['status'] == 'CONFLICT')


if __name__ == '__main__':
    raise SystemExit(main())
