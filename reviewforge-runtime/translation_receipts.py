"""Portable native receipts backed by the saved independent review exchange.

The index is a locator and integrity record, never an approval authority. Every
reuse reparses the original response and checks subsequent reviews of that pair.
"""
import hashlib
import json
import math
import re
from pathlib import Path

from reviewforge import atomic_json
from translation_pipeline import TOKEN


def _sha(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def _read(path):
    try:
        value = json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError, UnicodeError) as exc:
        raise ValueError('Unreadable native translation receipt') from exc
    if not isinstance(value, dict):
        raise ValueError('Invalid native translation receipt object')
    return value


def _file_sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _protected(unit):
    try:
        return [{'token': match.group(), 'value': unit['saved'][int(match.group()[9:15])]}
                for match in TOKEN.finditer(unit['source'])]
    except (KeyError, IndexError, TypeError) as exc:
        raise ValueError('Invalid protected source values') from exc


def _restore(text, protected):
    values = {}
    for row in protected:
        token, value = row.get('token'), row.get('value')
        if not isinstance(token, str) or not TOKEN.fullmatch(token) or not isinstance(value, str) or not value:
            raise ValueError('Invalid archived protected value')
        if token in values and values[token] != value:
            raise ValueError('Conflicting archived protected value')
        values[token] = value
    try:
        return TOKEN.sub(lambda match: values[match.group()], text)
    except (KeyError, TypeError) as exc:
        raise ValueError('Unbound archived protected token') from exc


def _review_events(directory, context):
    from translation_workflow import parse_reviews
    events = []
    for path in sorted((directory / 'requests').glob('*.json')):
        request = _read(path)
        payload = request.get('payload')
        binding = _sha(json.dumps([request.get('system'), payload, request.get('role')],
                                 ensure_ascii=False, sort_keys=True))
        if path.stem != binding or request.get('binding') != binding:
            raise ValueError('Native review request binding changed')
        if request.get('role') != 'reviewer' or not isinstance(payload, dict):
            continue
        # Older imported envelopes do not bind review context and are not native
        # approvals. They remain the responsibility of the legacy archive adapter.
        if payload.get('context') != context:
            continue
        rows = payload.get('units')
        if (not isinstance(rows, list) or not rows or
                any(not isinstance(row, dict) or any(not isinstance(row.get(k), str)
                    for k in ('id', 'en', 'zh')) for row in rows)):
            raise ValueError('Incomplete native bilingual review request')
        ids = [row['id'] for row in rows]
        if len(set(ids)) != len(ids) or request.get('ids') != ids:
            raise ValueError('Conflicting native review identities')
        epoch = request.get('epoch')
        if type(epoch) not in (int, float) or not math.isfinite(epoch) or epoch <= 0:
            raise ValueError('Missing native review chronology')
        response_path = directory / 'responses' / path.name
        parsed, error, response_sha = {}, None, None
        if response_path.exists():
            try:
                response = _read(response_path)
                response_sha = _file_sha(response_path)
                if (response.get('binding') != binding or
                        not isinstance(response.get('text'), str) or
                        response.get('finish_reason') == 'length'):
                    raise ValueError('Invalid or truncated native review response')
                parsed = parse_reviews(response['text'], ids, partial=True)
            except (ValueError, KeyError, TypeError) as exc:
                error = str(exc)
        else:
            error = 'Missing saved native review response'
        for row in rows:
            events.append({'binding': binding, 'review_unit_id': row['id'],
                           '_directory': str(directory.resolve()),
                           'en': row['en'], 'zh': row['zh'], 'epoch': epoch,
                           'accepted': parsed.get(row['id'], {}).get('accepted', False),
                           'error': error, 'request': 'requests/' + path.name,
                           'response': 'responses/' + path.name,
                           'request_sha256': _file_sha(path), 'response_sha256': response_sha})
    return events


def _positive_event(events, binding, en, zh, review_unit_id=None, directory=None):
    matches = [event for event in events if event['binding'] == binding and
               event['en'] == en and event['zh'] == zh and
               (review_unit_id is None or event['review_unit_id'] == review_unit_id) and
               (directory is None or event['_directory'] == str(Path(directory).resolve()))]
    if len(matches) != 1 or not matches[0]['accepted'] or matches[0]['error']:
        raise ValueError('Missing exact explicit positive native review')
    event = matches[0]
    pair_events = [row for row in events if row['en'] == en and row['zh'] == zh]
    newest = max(row['epoch'] for row in pair_events)
    if any(not row['accepted'] or row['error'] for row in pair_events if row['epoch'] == newest):
        raise ValueError('Later negative or unresolved review for same bilingual pair')
    return event


def _entry(unit, candidate, context, event):
    from translation_workflow import source_contract
    protected = _protected(unit)
    en, zh = _restore(unit['source'], protected), _restore(candidate, protected)
    return {'id': unit['id'], 'source': unit['source'], 'candidate': candidate,
            'protected_values': protected, 'en': en, 'zh': zh,
            'source_sha256': source_contract(unit), 'actual_source_sha256': _sha(en),
            'context_sha256': _sha(context), 'candidate_sha256': _sha(candidate),
            'actual_candidate_sha256': _sha(zh), 'checks': '1111', 'issues': [],
            'evidence': {key: event[key] for key in
                         ('binding', 'review_unit_id', 'epoch', 'request', 'response',
                          'request_sha256', 'response_sha256')}}


def _verify_entry(entry, context, events, directory):
    from translation_workflow import validate_translation
    from translation_recovery import metric_guard
    if not isinstance(entry, dict):
        raise ValueError('Invalid native approved unit')
    source, candidate = entry.get('source'), entry.get('candidate')
    protected = entry.get('protected_values')
    if (not isinstance(source, str) or not isinstance(candidate, str) or
            not isinstance(protected, list) or
            any(not isinstance(row, dict) for row in protected) or
            TOKEN.findall(source) != [row.get('token') for row in protected]):
        raise ValueError('Archived protected source layout changed')
    en, zh = _restore(source, protected), _restore(candidate, protected)
    contract = _sha(json.dumps([source, [row['value'] for row in protected]], ensure_ascii=False))
    if (entry.get('en') != en or entry.get('zh') != zh or
            entry.get('source_sha256') != contract or entry.get('context_sha256') != _sha(context) or
            entry.get('candidate_sha256') != _sha(candidate) or
            entry.get('actual_source_sha256') != _sha(en) or
            entry.get('actual_candidate_sha256') != _sha(zh) or
            entry.get('checks') != '1111' or entry.get('issues') != [] or
            not validate_translation(source, candidate)[0] or not metric_guard(en, zh)[0]):
        raise ValueError('Archived bilingual content or binding changed')
    evidence = entry.get('evidence')
    if not isinstance(evidence, dict) or not re.fullmatch(r'[0-9a-f]{64}', str(evidence.get('binding', ''))):
        raise ValueError('Invalid native review evidence')
    event = _positive_event(events, evidence['binding'], en, zh, evidence.get('review_unit_id'), directory)
    if any(evidence.get(key) != event[key] for key in
           ('request', 'response', 'request_sha256', 'response_sha256', 'epoch', 'review_unit_id')):
        raise ValueError('Saved native review evidence changed')
    return event


def _proof(unit, entry, context, directory, events):
    from translation_workflow import source_contract, validate_translation
    event = _verify_entry(entry, context, events, directory)
    current = _protected(unit)
    if _restore(unit['source'], current) != entry['en']:
        raise ValueError('Native approval source differs from current English')
    if [row['value'] for row in current] != [row['value'] for row in entry['protected_values']]:
        raise ValueError('Native approval protected atom layout differs')
    # The archived token boundaries give the exact ordered value occurrences in
    # approved raw Chinese. Re-encode those occurrences using the current RF IDs;
    # do not search for a plausible substitute or infer any missing quantity.
    parts = TOKEN.split(entry['candidate'])
    candidate = ''.join(part + (current[n]['token'] if n < len(current) else '')
                        for n, part in enumerate(parts))
    if (_restore(candidate, current) != entry['zh'] or
            not validate_translation(unit['source'], candidate)[0]):
        raise ValueError('Native approved Chinese cannot be re-encoded exactly')
    evidence = dict(entry['evidence'], archive=str(directory.resolve()),
                    request=str((directory / event['request']).resolve()),
                    response=str((directory / event['response']).resolve()),
                    native=True, inherited_prior_revision=True)
    return {'source_sha256': source_contract(unit), 'context_sha256': _sha(context),
            'candidate_sha256': _sha(candidate), 'candidate': candidate,
            'checks': '1111', 'issues': [], 'receipt_sha256': event['binding'],
            'evidence': evidence}


def _index(directory):
    archive = _read(directory / 'approved_units.json')
    if (archive.get('version') != 1 or not isinstance(archive.get('context'), str) or
            archive.get('context_sha256') != _sha(archive['context']) or
            not isinstance(archive.get('units'), dict)):
        raise ValueError('Invalid native approval index')
    return archive


def load(units, context, directory, current_directory=None, history_directories=()):
    """Return only exact current-source proofs after checking original evidence."""
    directory = Path(directory)
    path = directory / 'approved_units.json'
    if not path.exists():
        return {}
    archive = _index(directory)
    if archive['context'] != context:
        return {}
    events = _review_events(directory, context)
    roots=list(history_directories)+([current_directory] if current_directory is not None else [])
    seen={directory.resolve()}
    for root in roots:
        root=Path(root).resolve()
        if root not in seen:events.extend(_review_events(root, context));seen.add(root)
    proofs = {}
    for unit in units:
        en = _restore(unit['source'], _protected(unit))
        matching = [entry for entry in archive['units'].values()
                    if isinstance(entry, dict) and entry.get('en') == en]
        if not matching:
            continue
        verified = [(_verify_entry(entry, context, events, directory), entry) for entry in matching]
        newest = max(event['epoch'] for event, _ in verified)
        latest = [entry for event, entry in verified if event['epoch'] == newest]
        if len({entry['zh'] for entry in latest}) != 1:
            raise ValueError('Conflicting simultaneous native approved translations')
        proofs[unit['id']] = _proof(unit, latest[0], context, directory, events)
    return proofs


def publish(units, state, context, directory):
    """Export accepted units with actual native request and response evidence.

    A legacy imported proof without a local native exchange is deliberately
    omitted; neither workflow flags nor a final audit can create a native pass.
    """
    from translation_workflow import source_contract, validate_translation
    directory = Path(directory)
    events = _review_events(directory, context)
    previous = _index(directory) if (directory / 'approved_units.json').exists() else {}
    entries = {}
    for unit in units:
        record = state.get('units', {}).get(unit['id'], {})
        if record.get('accepted') is not True:
            continue
        candidate = record.get('candidate')
        receipt = record.get('receipt', {})
        binding = receipt.get('receipt_sha256')
        if not isinstance(binding, str) or not re.fullmatch(r'[0-9a-f]{64}', binding):
            continue
        if not (directory / 'requests' / (binding + '.json')).exists():
            continue
        native_request = _read(directory / 'requests' / (binding + '.json'))
        if 'context' not in native_request.get('payload', {}):
            continue
        if (record.get('source_sha256') != source_contract(unit) or
                receipt.get('source_sha256') != source_contract(unit) or
                receipt.get('context_sha256') != _sha(context) or
                not isinstance(candidate, str) or receipt.get('candidate_sha256') != _sha(candidate) or
                receipt.get('checks') != '1111' or receipt.get('issues') != [] or
                not validate_translation(unit['source'], candidate)[0]):
            raise ValueError('Accepted unit does not match its native receipt')
        protected = _protected(unit)
        en, zh = _restore(unit['source'], protected), _restore(candidate, protected)
        review_id = receipt.get('evidence', {}).get('review_unit_id', unit['id'])
        event = _positive_event(events, binding, en, zh, review_id, directory)
        entries[unit['id']] = _entry(unit, candidate, context, event)
    # Previously native receipts can remain reusable after being re-encoded in a
    # new unit ID, as long as this accepted candidate is still precisely theirs.
    for unit in units:
        record = state.get('units', {}).get(unit['id'], {})
        if unit['id'] in entries or record.get('accepted') is not True or previous.get('context') != context:
            continue
        protected = _protected(unit)
        en = _restore(unit['source'], protected)
        for old in previous.get('units', {}).values():
            if not isinstance(old, dict) or old.get('en') != en or not isinstance(record.get('candidate'), str):
                continue
            if old.get('zh') != _restore(record['candidate'], protected):
                continue
            proof = _proof(unit, old, context, directory, events)
            event = _positive_event(events, proof['receipt_sha256'],
                                    _restore(unit['source'], _protected(unit)),
                                    _restore(proof['candidate'], _protected(unit)),
                                    proof['evidence']['review_unit_id'], directory)
            entries[unit['id']] = _entry(unit, proof['candidate'], context, event)
            break
    atomic_json(directory / 'approved_units.json', {'version': 1, 'context': context,
                'context_sha256': _sha(context), 'units': entries})
    return load(units, context, directory)


def copy_evidence(proof, target_directory):
    """Copy a still-verified native exchange verbatim and return its local proof."""
    if not isinstance(proof, dict) or not isinstance(proof.get('evidence'), dict):
        raise ValueError('Missing native proof evidence to copy')
    evidence = proof['evidence']
    binding = evidence.get('binding')
    if not isinstance(binding, str) or not re.fullmatch(r'[0-9a-f]{64}', binding):
        raise ValueError('Invalid native proof binding to copy')
    if (proof.get('receipt_sha256') != binding or proof.get('checks') != '1111' or
            proof.get('issues') != [] or not isinstance(proof.get('candidate'), str) or
            proof.get('candidate_sha256') != _sha(proof['candidate'])):
        raise ValueError('Changed native proof to copy')
    try:
        request_path, response_path = Path(evidence['request']), Path(evidence['response'])
        source_directory = request_path.parent.parent
        if (request_path != source_directory / 'requests' / (binding + '.json') or
                response_path != source_directory / 'responses' / (binding + '.json')):
            raise ValueError('Native evidence paths do not identify one exchange')
        blobs = {'request': request_path.read_bytes(), 'response': response_path.read_bytes()}
    except (KeyError, OSError, TypeError) as exc:
        raise ValueError('Unreadable native proof evidence to copy') from exc
    for kind, blob in blobs.items():
        if hashlib.sha256(blob).hexdigest() != evidence.get(kind + '_sha256'):
            raise ValueError('Native proof evidence changed before copy')
    request = _read(request_path)
    context = request.get('payload', {}).get('context')
    if not isinstance(context, str) or proof.get('context_sha256') != _sha(context):
        raise ValueError('Native proof context changed before copy')
    rows = request['payload'].get('units', [])
    matching = [row for row in rows if isinstance(row, dict) and row.get('id') == evidence.get('review_unit_id')]
    if len(matching) != 1:
        raise ValueError('Native evidence review identity changed before copy')
    row = matching[0]
    event = _positive_event(_review_events(source_directory, context), binding,
                            row.get('en'), row.get('zh'), row.get('id'), source_directory)
    if any(evidence.get(key) != event[key] for key in
           ('request_sha256', 'response_sha256', 'epoch', 'review_unit_id')):
        raise ValueError('Native proof evidence changed during verification')
    target_directory = Path(target_directory)
    destinations = {'request': target_directory / 'requests' / (binding + '.json'),
                    'response': target_directory / 'responses' / (binding + '.json')}
    for kind, path in destinations.items():
        if path.exists() and path.read_bytes() != blobs[kind]:
            raise ValueError('Conflicting native evidence already exists at destination')
    for kind, path in destinations.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            with path.open('xb') as stream:
                stream.write(blobs[kind])
        if _file_sha(path) != evidence[kind + '_sha256']:
            raise ValueError('Native proof evidence changed while copying')
    _positive_event(_review_events(target_directory, context), binding,
                    row['en'], row['zh'], row['id'], target_directory)
    copied = dict(proof)
    copied['evidence'] = dict(evidence, archive=str(target_directory.resolve()),
                              request=str(destinations['request'].resolve()),
                              response=str(destinations['response'].resolve()))
    return copied


def invalidate_negative_pairs(units,state,context,directories):
    """Honor newest saved negatives across all registered roots without a resend."""
    from translation_workflow import sha
    events=[]
    for directory in dict.fromkeys(str(Path(p).resolve()) for p in directories):
        events.extend(_review_events(Path(directory),context))
    changed=[]
    for unit in units:
        record=state['units'][unit['id']]
        if not isinstance(record.get('candidate'),str) or not record['candidate']:continue
        protected=_protected(unit);en=_restore(unit['source'],protected);zh=_restore(record['candidate'],protected)
        matching=[e for e in events if e['en']==en and e['zh']==zh]
        if not matching:continue
        newest=max(e['epoch'] for e in matching)
        negative=next((e for e in matching if e['epoch']==newest and (not e['accepted'] or e['error'])),None)
        if negative:
            if not record.get('accepted') and not record.get('needs_review') and record.get('rejected_candidate_sha256')==sha(record['candidate'].strip()):continue
            record.setdefault('history',[]).append({'newer_negative_revoked_approval':negative,'prior_receipt':record.get('receipt')})
            record.update(accepted=False,needs_review=False,rejected_candidate_sha256=sha(record['candidate'].strip()),reason='Newer negative or unresolved review of identical bilingual pair')
            changed.append(unit['id'])
    return changed
