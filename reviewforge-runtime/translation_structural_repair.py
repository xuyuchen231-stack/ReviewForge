"""Lossless transport repairs; never edit or approve scientific prose.

Only a uniquely located, source-declared heading macro can be rebound. Atom
order, quantities, editable text and complete-pair fidelity remain independent
checks. Ambiguous or altered structures are left for the bounded writer path.
"""
import re


ALIAS = re.compile(r'\[\[\s*(\d+)\s*\]\]')
HEADINGS = {r'\section', r'\subsection', r'\subsubsection', r'\paragraph', r'\subparagraph'}


def restore_literal_headings(packed, text):
    events = []
    atoms = packed['atoms']
    present = {int(match.group(1)) for match in ALIAS.finditer(text)}
    eligible = []
    for n in range(len(atoms) - 2):
        values = [atoms[n + k]['value'] for k in range(3)]
        if values[0] in HEADINGS and values[1:] == ['{', '}']:
            eligible.append((n, values[0]))
    for n, command in eligible:
        if (any(n + k in present for k in range(3))
                or sum(other == command for _, other in eligible) != 1):
            continue
        pattern = re.compile(re.escape(command) + r'\s*\{([^{}]*)\}')
        matches = list(pattern.finditer(text))
        # A heading reconstructed twice cannot be assigned to one source tag.
        if len(matches) != 1 or len(re.findall(re.escape(command) + r'(?![A-Za-z])', text)) != 1:
            continue
        match = matches[0]
        title = match.group(1)
        if not title.strip() or ALIAS.search(title) or re.search(r'[\\$]', title):
            continue
        before = match.group()
        after = atoms[n]['tag'] + atoms[n + 1]['tag'] + title + atoms[n + 2]['tag']
        text = text[:match.start()] + after + text[match.end():]
        present.update(range(n, n + 3))
        events.append({'kind': 'exact_literal_heading_atoms', 'command': command,
                       'atom_tags': [atoms[n + k]['tag'] for k in range(3)],
                       'before': before, 'after': after})
    return text, events
