"""Resume an explicitly bound, unreturned translation transport without new credit."""
import hashlib
import json
from pathlib import Path


def _sha(raw): return hashlib.sha256(raw).hexdigest()


def translation_wire_binding(system, payload, role):
    from evidence_transport import encode_context_payload
    from model_input import compact_study_tables
    from autonomous_review import compact_evidence_payload
    inner = encode_context_payload(payload, revised_field='after' if role == 'reviewer' else None)
    outer = encode_context_payload(compact_study_tables(compact_evidence_payload({'translation_request': inner})))
    return _sha(json.dumps([system, outer, role], ensure_ascii=False, separators=(',', ':')).encode())


def validate_reserved_transport(directory, state, key, system, payload, role, ids, recovery):
    """Read-only proof. Returned, open, changed or exhausted requests never retry."""
    proof = (recovery or {}).get('pending_transport', {})
    entry = proof.get('requests', {}).get(key)
    if not entry: return False
    directory = Path(directory)
    request_path = directory / 'requests' / (key + '.json')
    if (proof.get('workflow_binding') != state.get('binding') or
            _sha(request_path.read_bytes()) != entry.get('request_sha256')):
        raise ValueError('Pending translation source/request proof changed')
    stored = json.loads(request_path.read_text(encoding='utf-8'))
    calculated = _sha(json.dumps([system, payload, role], ensure_ascii=False, sort_keys=True).encode())
    row = state['requests'][key]
    if (calculated != key or stored.get('binding') != key or stored.get('system') != system or
            stored.get('payload') != payload or stored.get('role') != role or stored.get('ids') != ids or
            row.get('role') != role or row.get('ids') != ids or row.get('epoch') != stored.get('epoch') or
            row.get('status') != 'RESERVED' or row.get('applied') or not ids or
            (directory / 'responses' / (key + '.json')).exists()):
        raise ValueError('Only the exact unreturned reserved translation can continue')
    counter = 'drafts' if role == 'writer' else 'reviews'
    if role not in ('writer', 'reviewer'): raise ValueError('Invalid translation role')
    for identifier in ids:
        unit = state['units'][identifier]
        if unit.get('accepted') or key not in unit.get(counter, []) + unit.get('recovery_' + counter, []) + unit.get('authorized_' + counter, []):
            raise ValueError('Accepted content or a different translation reservation cannot retry')
    wire = translation_wire_binding(system, payload, role)
    if wire != entry.get('wire_binding'): raise ValueError('Pending wire input changed')
    root = Path(proof['journal_root'])
    raw = (root / 'requests.jsonl').read_bytes()
    length = proof['journal_prefix_bytes']
    if type(length) is not int or not 0 < length <= len(raw) or not raw.endswith(b'\n') or _sha(raw[:length]) != proof['journal_prefix_sha256']:
        raise ValueError('Original physical journal prefix changed')
    rows = [json.loads(line) for line in raw.splitlines() if line.strip()]
    selected = [r for r in rows if r.get('binding') == wire and r.get('scope') in ('logical', 'transport')]
    unknown = total = 0
    for scope in ('logical', 'transport'):
        groups = {}
        for item in selected:
            if item.get('scope') == scope: groups.setdefault(item['request_id'], []).append(item)
        if not groups: raise ValueError('Missing closed pending transport evidence')
        for group in groups.values():
            if len(group) != 2 or group[0].get('status') != 'STARTED' or any(r.get('role') != role for r in group):
                raise ValueError('Open or mismatched pending translation transport')
            last = group[1]
            if last.get('status') == 'RETURNED' or last.get('usage'):
                raise ValueError('A returned/charged response must be recovered, never resent')
            if scope == 'logical':
                if last.get('status') != 'FAILED' or last.get('error_type') not in ('ProviderCooldown', 'RuntimeError', 'TimeoutError', 'ConnectionError'):
                    raise ValueError('Pending logical outcome is not a transport failure')
                continue
            total += 1
            if last.get('provider') != 'primary' or not str(last.get('model', '')).endswith(':free'):
                raise ValueError('Pending transport is outside the free primary route')
            if last.get('status') == 'REFUSED' and last.get('error_type') == 'HTTP 429' and last.get('charge_unknown') is False:
                continue
            if (last.get('status') != 'FAILED' or last.get('charge_unknown') is not True or
                    last.get('error_type') not in ('TimeoutError', 'RemoteDisconnected', 'IncompleteRead', 'ConnectionResetError', 'ConnectionError', 'URLError')):
                raise ValueError('Unknown pending translation failure requires diagnosis')
            unknown += 1
    budget = json.loads((root / 'transport_attempts' / (wire + '.json')).read_text(encoding='utf-8'))
    if (budget.get('total') != total or budget.get('chargeable_or_unknown') != unknown or
            not 1 <= unknown < 3 or total >= 24 or 'network_recovery' in budget or 'model_recovery' in budget):
        raise ValueError('Original physical/unknown-charge budget is exhausted or changed')
    return {'wire_binding': wire, 'prior_physical_sends': total, 'unknown_charges_retained': unknown,
            'new_translation_reservations': 0}
