"""Explicit source revision transitions without a new translation allowance.

Exact source anchors establish order, never semantic similarity. Changed spans
inherit every predecessor in that span; insertions and deletions charge adjacent
spans conservatively. Approval remains the native receipt verifier's decision.
"""
import copy
import hashlib
import json
import os
import shutil
import uuid
from difflib import SequenceMatcher
from pathlib import Path

from reviewforge import atomic_json
from translation_pipeline import TOKEN


def source_binding(units, context):
    from translation_workflow import sha, source_contract
    return sha(json.dumps([context, [(u['id'], source_contract(u)) for u in units]],
                          ensure_ascii=False))


def source_snapshot(units, context):
    """Store only referenced atoms, retaining their original token identities."""
    rows = []
    for unit in units:
        protected = {m.group(): unit['saved'][int(m.group()[9:15])]
                     for m in TOKEN.finditer(unit['source'])}
        rows.append({'id': unit['id'], 'source': unit['source'], 'protected_values': protected})
    return {'version': 1, 'context': context, 'units': rows}


def _snapshot_units(snapshot):
    if not isinstance(snapshot, dict) or snapshot.get('version') != 1:
        raise ValueError('Missing bound previous source snapshot')
    units = []
    try:
        for row in snapshot['units']:
            protected = row['protected_values']
            tokens = list(TOKEN.finditer(row['source']))
            if set(protected) != {m.group() for m in tokens}:
                raise ValueError('Previous protected source layout changed')
            saved = [''] * (1 + max((int(m.group()[9:15]) for m in tokens), default=-1))
            for token, value in protected.items():
                if not isinstance(value, str) or not value:
                    raise ValueError('Invalid previous protected source value')
                saved[int(token[9:15])] = value
            units.append({'id': row['id'], 'source': row['source'], 'saved': saved})
    except (KeyError, TypeError, IndexError) as exc:
        raise ValueError('Invalid bound previous source snapshot') from exc
    return units, snapshot.get('context')


def _actual(unit):
    return TOKEN.sub(lambda m: unit['saved'][int(m.group()[9:15])], unit['source'])


def _predecessors(old, new):
    """Keep all plausible structural predecessors; ambiguity costs allowance."""
    if old and not new:
        raise ValueError('Cannot retire all source units and discard their budgets')
    before, after = [_actual(u) for u in old], [_actual(u) for u in new]
    mapping = {u['id']: set() for u in new}
    for kind, i, stop_i, j, stop_j in SequenceMatcher(None, before, after, autojunk=False).get_opcodes():
        if kind == 'equal':
            for old_index, new_index in zip(range(i, stop_i), range(j, stop_j)):
                mapping[new[new_index]['id']].add(old[old_index]['id'])
        elif kind == 'replace':
            for unit in new[j:stop_j]:
                mapping[unit['id']].update(u['id'] for u in old[i:stop_i])
        elif kind == 'insert':
            neighbors = old[max(0, i - 1):min(len(old), i + 1)]
            for unit in new[j:stop_j]:
                mapping[unit['id']].update(u['id'] for u in neighbors)
        elif kind == 'delete':
            for unit in new[max(0, j - 1):min(len(new), j + 1)]:
                mapping[unit['id']].update(u['id'] for u in old[i:stop_i])
    # Reordered or duplicate exact sources must retain their former expenditure,
    # even if sequence alignment could assign a different structural identity.
    for unit, text in zip(new, after):
        mapping[unit['id']].update(u['id'] for u, original in zip(old, before) if text == original)
    if set().union(*mapping.values()) != {u['id'] for u in old}:
        raise ValueError('Source transition would lose a predecessor budget')
    return mapping


def _request_charges(state, directory):
    """RESERVED is spent, including reservations stopped before an HTTP call."""
    from translation_workflow import sha
    charges = {i: {'drafts': [], 'reviews': []} for i in state['units']}
    for key, record in state.get('requests', {}).items():
        try:
            request = json.loads((directory / 'requests' / (key + '.json')).read_text(encoding='utf-8'))
            binding = sha(json.dumps([request['system'], request['payload'], request['role']],
                                     ensure_ascii=False, sort_keys=True))
            if (binding != key or request.get('binding') != key or
                    request.get('role') != record.get('role') or request.get('ids') != record.get('ids') or
                    record.get('role') not in ('writer', 'reviewer') or
                    record.get('status') not in ('RESERVED', 'RETURNED')):
                raise ValueError('Previous translation request binding changed')
            for identifier in record['ids']:
                # Inherited requests can name units retired by an earlier bound
                # transition; their charges already live in historical records.
                if identifier in charges:
                    charges[identifier]['drafts' if record['role'] == 'writer' else 'reviews'].append(key)
        except (OSError, KeyError, TypeError, UnicodeError) as exc:
            raise ValueError('Unverifiable previous translation reservation') from exc
    return charges


def _known_bindings(record, name):
    found = set()
    for key, value in record.items():
        if key in (name + 's', 'recovery_' + name + 's', name + '_bindings') and isinstance(value, list):
            found.update(v for v in value if isinstance(v, str))
        elif key == name + '_binding' and isinstance(value, str):
            found.add(value)
        elif isinstance(value, dict):
            found.update(_known_bindings(value, name))
    return found


def _archive(directory, state, snapshot, new_binding, predecessors):
    """Copy evidence first; install the new ledger only after archive verification."""
    original = (directory / 'workflow.json').read_bytes()
    state_sha = hashlib.sha256(original).hexdigest()
    target = directory / 'source_archives' / (state['binding'][:16] + '-' + state_sha[:16])
    # A manuscript run can already be near Windows' legacy path limit; copied
    # request names retain their full binding hashes and need extended paths.
    if os.name == 'nt' and not str(target.resolve()).startswith('\\\\?\\'):
        target = Path('\\\\?\\' + str(target.resolve()))
    expected = {'previous_binding': state['binding'], 'previous_state_sha256': state_sha,
                'next_binding': new_binding,
                'predecessors': {i: sorted(values) for i, values in predecessors.items()}}
    if target.exists():
        manifest = json.loads((target / 'archive_manifest.json').read_text(encoding='utf-8'))
        if any(manifest.get(key) != value for key, value in expected.items()):
            raise ValueError('Conflicting existing source transition archive')
        for name, digest in manifest['files'].items():
            if hashlib.sha256((target / name).read_bytes()).hexdigest() != digest:
                raise ValueError('Source transition archive changed')
        return target
    temporary = target.with_name(target.name + '.tmp-' + uuid.uuid4().hex[:8])
    temporary.mkdir(parents=True)
    try:
        for name in ('workflow.json', 'approved_units.json', 'requests', 'responses'):
            source = directory / name
            if source.is_dir():
                shutil.copytree(source, temporary / name)
            elif source.is_file():
                shutil.copy2(source, temporary / name)
        if (temporary / 'workflow.json').read_bytes() != original:
            raise ValueError('Source ledger changed while archiving')
        atomic_json(temporary / 'source_manifest.json', snapshot)
        files = {str(path.relative_to(temporary)).replace('\\', '/'):
                 hashlib.sha256(path.read_bytes()).hexdigest()
                 for path in temporary.rglob('*') if path.is_file()}
        atomic_json(temporary / 'archive_manifest.json', dict(expected, files=files))
        temporary.rename(target)
    except Exception:
        # Leave an interrupted copy for inspection; never install it as a ledger.
        raise
    return target


def transition_source(units, state, context, directory, config, historical=None):
    """Validate an explicitly requested revision and preserve every charged try.

    Legacy ledgers require previous_units and previous_context. New ledgers can
    use their own bound source_manifest, but still require explicit opt-in.
    """
    from translation_workflow import source_contract, budget_used
    directory = Path(directory)
    if not isinstance(config, dict):
        raise ValueError('Explicit source transition requires a source snapshot')
    if 'previous_units' in config:
        previous, previous_context = config['previous_units'], config.get('previous_context')
    else:
        previous, previous_context = _snapshot_units(state.get('source_manifest'))
    if (not isinstance(previous, list) or not isinstance(previous_context, str) or
            len({u['id'] for u in previous}) != len(previous) or
            source_binding(previous, previous_context) != state.get('binding') or
            set(state.get('units', {})) != {u['id'] for u in previous}):
        raise ValueError('Previous source/context does not match preserved workflow binding')
    if any(state['units'][u['id']].get('source_sha256') != source_contract(u) for u in previous):
        raise ValueError('Previous source unit contract changed')
    predecessors = _predecessors(previous, units)
    charges = _request_charges(state, directory)
    records = {}
    for unit in units:
        inherited = {}
        known = {'drafts': set(), 'reviews': set()}
        unbound = {'drafts': 0, 'reviews': 0}
        for identifier in sorted(predecessors[unit['id']]):
            prior = copy.deepcopy(state['units'][identifier])
            inherited[identifier] = prior
            # Numeric legacy baselines and actual reservations must add. Nesting
            # an entire old record under historical would collapse that sum to
            # max(numeric baseline, distinct bindings) in the legacy counter.
            for role, counter, name in [('writer', 'drafts', 'draft'), ('reviewer', 'reviews', 'review')]:
                bindings = _known_bindings(prior, name)
                unbound[counter] += max(0, budget_used(prior, role) - len(bindings))
                known[counter].update(bindings | set(charges[identifier][counter]))
        # Shared batch bindings prove one attempt for each source predecessor;
        # merging those predecessors cannot turn that same call into many calls.
        # Anonymous legacy floors have no such identity proof and remain additive.
        spent = {counter: sorted(bindings) for counter, bindings in known.items()}
        spent['charged_floor'] = {counter: len(known[counter]) + unbound[counter] for counter in known}
        records[unit['id']] = {
            'source_sha256': source_contract(unit),
            'historical': {'source_transition': spent,
                           'supplied': (historical or {}).get(unit['id'], {})},
            'drafts': [], 'reviews': [], 'accepted': False,
            'history': [{'source_transition_predecessors': inherited,
                         'preserved_reservations': {i: charges[i] for i in inherited}}]}
    binding = source_binding(units, context)
    archive = _archive(directory, state, source_snapshot(previous, previous_context), binding, predecessors)
    roots = list(dict.fromkeys(state.get('native_archives', []) + [str(archive.resolve())]))
    result = {'binding': binding, 'started_epoch': state['started_epoch'],
              'requests': copy.deepcopy(state.get('requests', {})), 'units': records,
              'source_manifest': source_snapshot(units, context), 'native_archives': roots,
              'source_transition': {'previous_binding': state['binding'], 'archive': str(archive.resolve()),
                                    'predecessors': {i: sorted(v) for i, v in predecessors.items()},
                                    'policy': 'all structural predecessors charged; no approval inferred'}}
    atomic_json(directory / 'workflow.json', result)
    return result
