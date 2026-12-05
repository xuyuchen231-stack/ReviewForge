"""Offline preparation for a source-grounded translation review continuation."""
import argparse
import json
import time
from pathlib import Path

from autonomous_review import RunLock
from incremental_revision import file_sha, read
from incremental_workflow import job_worker_lock
from multimodal_request import VISION_MODELS, build_content
from reviewforge import atomic_json
from revision_delivery import RevisionDelivery
from standalone_launcher import _load, _validate
from translation_local_repair import stage_candidates
from translation_review_exception import source_adjudication_already_reserved
from translation_source_transition import _snapshot_units
from translation_workflow import budget_used, sha, source_contract


def prepare(job, unit_id, pdf, page_number, output, instruction, model):
    """Freeze one published PDF page and authorize one exact rejected pair."""
    import fitz

    if not instruction.strip() or model not in VISION_MODELS:
        raise ValueError('Explicit authorization text and an allowed free vision model are required')
    base, profile, original, manifest = _load(job)
    output = output.resolve()
    if output.exists():
        raise ValueError('This continuation already exists. Resume it rather than creating another grant.')
    with RunLock(job_worker_lock(original, manifest)):
        _, destination = _validate(base, profile, original, manifest)
        delivery = RevisionDelivery(destination)
        state = read(delivery.workflow / 'workflow.json')
        units, context = _snapshot_units(state['source_manifest'])
        unit = next(u for u in units if u['id'] == unit_id)
        record = state['units'][unit_id]
        prior = record.get('authorized_reviews', [])
        eligible = prior or record.get('reviews', []) + record.get('recovery_reviews', [])
        rejection = next((row['review'] for row in reversed(record['history'])
                          if row.get('review') in eligible and row.get('accepted') is False
                          and row.get('candidate_sha256') == sha(record['candidate'])), None)
        if (record.get('accepted') or budget_used(record, 'reviewer') != 2 + len(prior)
                or len(prior) > 1 or not rejection
                or source_adjudication_already_reserved(delivery.workflow, state, unit_id)):
            raise ValueError('Expected an exact rejected pair with exhausted ordinary review budget')
        if not 1 <= page_number:
            raise ValueError('PDF page numbers start at 1')
        with fitz.open(pdf) as source:
            page = source[page_number - 1]
            excerpt = page.get_text()
            if not excerpt.strip():
                raise ValueError('Source page must have extractable text and a readable image')
            pix = page.get_pixmap(matrix=fitz.Matrix(1.7, 1.7), alpha=False)
        output.mkdir(parents=True, exist_ok=False)
        image = output / 'primary_evidence.png'
        pix.save(image)
        images = [{'path': image.name, 'sha256': file_sha(image), 'width': pix.width,
                   'height': pix.height, 'page_id': f'primary:{page_number}'}]
        build_content(str(output), images, 'Validate source evidence image')
        grant = {'status': 'AUTHORIZED_BY_USER', 'authorized_epoch': time.time(),
                 'user_instruction': instruction, 'workflow_binding': state['binding'],
                 'context_sha256': sha(context),
                 'units': {unit_id: {'extra_reviews': 1, 'original_review_used': 2,
                                     'source_sha256': source_contract(unit),
                                     'candidate_sha256': sha(record['candidate'])}},
                 'primary_evidence': {'pdf_sha256': file_sha(pdf), 'page': page_number,
                                      'excerpt': excerpt, 'root': str(output), 'images': images,
                                      'model': model, 'prior_rejection_binding': rejection}}
        atomic_json(output/'authorization.json', grant)
        entry = {'version': 1, 'prepared_job': str(original), 'delivery_directory': str(destination),
                 'translation_review_authorization': 'authorization.json'}
        if 'protocol_clarification' in profile:
            entry['protocol_clarification'] = {
                key: str((base / value).resolve())
                for key, value in profile['protocol_clarification'].items()
            }
        atomic_json(output/'reviewforge_entry.json', entry)
    return output


def stage(job, proposal_path):
    base, profile, original, manifest = _load(job)
    with RunLock(job_worker_lock(original, manifest)):
        _, destination = _validate(base, profile, original, manifest)
        workflow = RevisionDelivery(destination).workflow
        state_path = workflow / 'workflow.json'
        state = read(state_path)
        units, context = _snapshot_units(state['source_manifest'])
        proposal = read(proposal_path)
        pending = [r for r in state['requests'].values() if not r.get('applied')]
        if pending:
            raise ValueError('Resolve pending request envelopes before staging local corrections')
        updated, audit = stage_candidates(units, state, context, proposal)
        receipt = workflow / 'local_corrections' / f'{file_sha(proposal_path)}.json'
        atomic_json(receipt, {'proposal': proposal, 'audit': audit})
        atomic_json(state_path, updated)
        return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='action', required=True)
    create = commands.add_parser('prepare')
    create.add_argument('--job-directory', required=True, type=Path)
    create.add_argument('--unit-id', required=True)
    create.add_argument('--pdf', required=True, type=Path)
    create.add_argument('--page', required=True, type=int)
    create.add_argument('--output', required=True, type=Path)
    create.add_argument('--authorization', required=True)
    create.add_argument('--model', default='mimo-v2.6-flash:free', choices=sorted(VISION_MODELS))
    repair = commands.add_parser('stage')
    repair.add_argument('--job-directory', required=True, type=Path)
    repair.add_argument('--proposal', required=True, type=Path)
    args = parser.parse_args()
    result = (prepare(args.job_directory, args.unit_id, args.pdf, args.page, args.output,
                      args.authorization, args.model) if args.action == 'prepare'
              else stage(args.job_directory, args.proposal))
    print(json.dumps({'path': str(result), 'network_calls': 0}, ensure_ascii=True))


if __name__ == '__main__':
    main()
