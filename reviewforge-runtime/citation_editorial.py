"""Offline citation editing diagnostics, never scientific approval or deletion.

Numbered citation identity/order and its grammatical attachment are different
checks. Counts above the user's 1–2-use target prompt editorial consolidation;
they never authorize removing attribution from an otherwise unsupported claim.
All functions are pure and leave historical manuscript/review files untouched.
"""
from collections import Counter
import re

from bibliography_delivery import active_text, numeric_order_enabled
from manuscript_integrity import CITES, REF


def _group(text, start, opening='{', closing='}'):
    """Return a balanced TeX argument; comments must already be masked."""
    if start >= len(text) or text[start] != opening:
        raise ValueError('Expected bibliography argument')
    depth, braces, pos = 1, 0, start + 1
    while pos < len(text):
        char = text[pos]
        if char == '\\':
            pos += 2
            continue
        if opening == '[':
            if char == '{':
                braces += 1
            elif char == '}':
                braces -= 1
            if braces:
                pos += 1
                continue
        if char == opening:
            depth += 1
        elif char == closing:
            depth -= 1
            if not depth:
                return text[start + 1:pos], pos + 1
        pos += 1
    raise ValueError('Unclosed bibliography argument')


def _bibliography(tex):
    active = active_text(tex)
    opening = re.search(r'\\begin\{thebibliography\}\s*', active)
    if not opening:
        return None, []
    _, start = _group(active, opening.end())
    closing = re.search(r'\\end\{thebibliography\}', active[start:])
    if not closing:
        raise ValueError('Unclosed thebibliography environment')
    end = start + closing.start()
    items = []
    for match in re.finditer(r'\\bibitem\b\s*', active[start:end]):
        item_start = start + match.start()
        position = start + match.end()
        if active[position:position + 1] == '[':
            _, position = _group(active, position, '[', ']')
        while position < end and active[position].isspace():
            position += 1
        key, position = _group(active, position)
        items.append({'key': key.strip(), 'start': item_start, 'argument_end': position})
    keys = [item['key'] for item in items]
    if len(keys) != len(set(keys)):
        raise ValueError('Duplicate active bibliography keys')
    for index, item in enumerate(items):
        item['end'] = items[index + 1]['start'] if index + 1 < len(items) else end
    return (start, end), items


def normalize_numeric_bibliography(tex, preferred_order=None):
    """Reorder entire inline entries only; preserve all entry bytes and comments.

    By default use active source first occurrence, not assumed PDF float order.
    A caller with verified physical PDF reading order may supply preferred_order.
    Author/year styles are untouched. No citation key, prose or entry is deleted.
    """
    if not numeric_order_enabled(tex):
        return tex
    span, items = _bibliography(tex)
    if not items:
        return tex
    first = list(dict.fromkeys(occ['key'] for occ in _occurrences(tex)))
    entries = {item['key']: tex[item['start']:item['end']] for item in items}
    ordered = list(dict.fromkeys(key for key in (preferred_order if preferred_order is not None else first)
                                if key in entries))
    ordered.extend(key for key in entries if key not in ordered)
    return tex[:items[0]['start']] + ''.join(entries[key] for key in ordered) + tex[span[1]:]


def _floats(active):
    return [{'kind': match.group(1).rstrip('*'), 'start': match.start(), 'end': match.end(),
             'labels': re.findall(r'\\label\{([^{}]+)\}', match.group())}
            for match in re.finditer(r'\\begin\{(figure\*?|table\*?)\}[\s\S]*?\\end\{\1\}', active)]


def _occurrences(tex):
    active = active_text(tex).split(r'\begin{thebibliography}', 1)[0]
    floats = _floats(active)
    occurrences = []
    for match in CITES.finditer(active):
        floating = next((item for item in floats if item['start'] <= match.start() < item['end']), None)
        context = 'table' if floating and floating['kind'] == 'table' else 'caption' if floating else 'body'
        for key in match.group(1).split(','):
            if key.strip():
                occurrences.append({'key': key.strip(), 'context': context, 'offset': match.start(),
                                    'line': active[:match.start()].count('\n') + 1,
                                    'command': match.group(0)})
    return occurrences


def _role_warnings(tex):
    active = active_text(tex).split(r'\begin{thebibliography}', 1)[0]
    warnings = []
    for match in CITES.finditer(active):
        # Parenthetical/narrative citation macros are not bare numeric subjects.
        if not re.match(r'\\cite\*?\{', match.group(0)):
            continue
        before = active[max(0, match.start() - 35):match.start()]
        after = active[match.end():match.end() + 35]
        kind = None
        if re.search(r'在\s*$', before) and re.match(r'\s*的', after):
            kind = 'bare_citation_possessive'
        elif (re.search(r'(?:^|[。；：！？\n])\s*(?:而|但|其中)?\s*$', before)
              or re.search(r'[，,]\s*(?:而|但|其中)\s*$', before)):
            if re.match(r'\s*(?:在|验证|将|通过|采用|表明|提出|报告|沿用|被|为|则)', after):
                kind = 'bare_citation_subject'
        if kind:
            warnings.append({'kind': kind, 'severity': 'EDITORIAL_REVIEW',
                             'line': active[:match.start()].count('\n') + 1,
                             'offset': match.start(), 'citation': match.group(0),
                             'excerpt': before + match.group(0) + after,
                             'action': 'Name the study/author or move its citation to the supported clause; verify attachment.'})
    return warnings


def analyze_citations(tex, translation=None, max_occurrences=2):
    """Return editorial targets and traceable locations, with no model request."""
    if not isinstance(max_occurrences, int) or isinstance(max_occurrences, bool) or max_occurrences < 1:
        raise ValueError('max_occurrences must be a positive editorial target')
    active = active_text(tex).split(r'\begin{thebibliography}', 1)[0]
    occurrences = _occurrences(tex)
    counts, targets = {}, []
    for key in dict.fromkeys(item['key'] for item in occurrences):
        locations = [item for item in occurrences if item['key'] == key]
        contexts = dict(Counter(item['context'] for item in locations))
        counts[key] = {'total': len(locations), 'by_context': contexts, 'locations': locations}
        if len(locations) > max_occurrences:
            exceptions = ['distinct_claims_still_require_attribution']
            if contexts.get('caption'):
                exceptions.append('caption_source_attribution')
            if contexts.get('table'):
                exceptions.append('table_source_attribution')
            targets.append({'key': key, 'total': len(locations), 'editorial_target': max_occurrences,
                            'possible_exceptions': exceptions, 'action': 'Consolidate repeated discussion; never delete needed evidence attribution.'})
    targets.sort(key=lambda item: (-item['total'], item['key']))
    span, items = _bibliography(tex)
    bibliography_keys = [item['key'] for item in items]
    first = list(counts)
    cited_bib_order = [key for key in bibliography_keys if key in counts]
    missing = [key for key in first if key not in bibliography_keys]
    bibliography_status = ('NOT_APPLICABLE' if not numeric_order_enabled(tex) else
                           'NO_INLINE_BIBLIOGRAPHY' if span is None else
                           'ALIGNED' if first == cited_bib_order and not missing else 'EDITORIAL_REVIEW')
    floats = _floats(active)
    body_refs = [{'key': key.strip(), 'offset': match.start()}
                 for match in REF.finditer(active)
                 if not any(item['start'] <= match.start() < item['end'] for item in floats)
                 for key in match.group(1).split(',') if key.strip()]
    figures, absent = [], []
    for ordinal, item in enumerate((item for item in floats if item['kind'] == 'figure'), 1):
        refs = [reference for reference in body_refs if reference['key'] in item['labels']]
        figures.append({'definition_number': ordinal, 'labels': item['labels'],
                        'line': active[:item['start']].count('\n') + 1,
                        'body_reference_lines': [active[:reference['offset']].count('\n') + 1 for reference in refs]})
        if not refs:
            absent.extend(item['labels'] or ['unlabelled_figure_' + str(ordinal)])
    figure_labels = [label for item in figures for label in item['labels']]
    ref_order = list(dict.fromkeys(reference['key'] for reference in body_refs if reference['key'] in figure_labels))
    definition_order = [label for label in figure_labels if label in ref_order]
    result = {'kind': 'OFFLINE_EDITORIAL_DIAGNOSTICS', 'scientific_approval': False,
              'editorial_target_per_work': max_occurrences, 'counts': counts, 'citation_events': len(occurrences),
              'distinct_cited': len(counts), 'repetition_targets': targets,
              'bibliography': {'status': bibliography_status, 'first_source_order': first,
                               'cited_bibliography_order': cited_bib_order, 'missing_inline_keys': missing,
                               'physical_pdf_order': 'NOT_CHECKED'},
              'citation_role_warnings': _role_warnings(tex), 'figures': figures,
              'figures_missing_body_reference': absent,
              'figure_order': {'status': 'ALIGNED' if ref_order == definition_order else 'EDITORIAL_REVIEW',
                               'first_body_reference_order': ref_order, 'definition_order': definition_order}}
    if translation is not None:
        other = _occurrences(translation)
        result['bilingual'] = {'citation_key_sequence_equal': [item['key'] for item in occurrences] == [item['key'] for item in other],
                               'claim_alignment': 'NOT_ESTABLISHED_BY_KEY_ORDER',
                               'translation_role_warnings': _role_warnings(translation)}
    return result


def editorial_prompt_guidance():
    """Attach once to existing writing/review prompts; do not add a review round."""
    return ('Aim for 1–2 citation occurrences per work by consolidating repeated case descriptions. '
            'This is an editorial target: never remove necessary source attribution from a distinct claim, '
            'adapted figure or comparison table merely to meet a count. State each core study in its most relevant '
            'section and cross-reference that discussion elsewhere. Keep citations attached to the clauses they support. '
            'In Chinese, name the study or author instead of treating a bare numeric citation as a sentence subject '
            'or writing 在[citation]的. Introduce every figure in the body in argument order. Numeric bibliography order '
            'must follow verified first use; repeated earlier numbers are normal and must not be renumbered per occurrence. '
            'Matching bilingual citation keys alone does not verify semantic attachment.')
