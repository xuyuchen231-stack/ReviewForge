"""Local JSON interface between the Windows desktop and the formal runtime."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import fresh_launcher
import standalone_launcher
from autonomous_review import RunLock
from fresh_review import status as fresh_status
from incremental_workflow import job_worker_lock
from request_accounting import usage_summary


ROOT = Path(__file__).resolve().parent
OUTPUTS = ('Review_EN_Final.pdf', 'Review_ZH_Final.pdf', 'Overleaf_EN_ZH_Final.zip')


def read(path):
    return json.loads(path.read_text(encoding='utf-8')) if path.is_file() else {}


def environment():
    return {
        'python': sys.executable,
        'python_ok': sys.version_info >= (3, 10),
        'pymupdf': importlib.util.find_spec('fitz') is not None,
        'xelatex': bool(shutil.which('xelatex')),
    }


def locked(path):
    if not path.is_file():
        return False
    try:
        with RunLock(path):
            return False
    except RuntimeError:
        return True


def unverified_status(value):
    # Historical status files are progress hints. Only a live artifact
    # verification may supply a terminal success to the desktop.
    return 'UNVERIFIED' if value in ('COMPLETED', 'FINAL_ARTIFACTS_VERIFIED') else value


def fresh_snapshot(job):
    job = job.resolve()
    launch = Path(read(job / 'fresh_entry.json')['launch_directory']).resolve()
    if not launch.is_relative_to(job / 'fresh_runs'):
        raise ValueError('Invalid fresh run location')
    report = read(launch / 'status.json')
    background = read(launch / 'background_state.json')
    workspace = launch / 'workspace'
    native = read(workspace / 'fresh_execution.json')
    state = read(Path(native['native_run']) / 'autonomous_state.json') if native else {}
    tasks = state.get('tasks', {})
    phase = unverified_status(state.get('phase') or report.get('status') or 'PREPARED')
    result = {
        'status': unverified_status(report.get('status', 'PREPARED')),
        'phase': phase,
        'accepted': sum(row.get('status') == 'completed' for row in tasks.values()),
        'total': len(tasks),
        'running': locked(launch / 'background.lock') or locked(launch / 'fresh_worker.lock'),
        'usage': usage_summary(workspace / 'physical_requests' / 'requests.jsonl'),
        'outputs': {},
        'checkpoint': str(launch),
    }
    if report.get('final_delivery_complete') and not result['running']:
        confirmed = fresh_status(workspace)
        if confirmed['final_delivery_complete']:
            result.update(status='COMPLETED', phase='COMPLETED', outputs={
                name: row['path'] for name, row in confirmed['delivery']['files'].items()
            })
    elif not result['running'] and background.get('status') in ('EXITED_WITH_ERROR', 'SUPERVISOR_ERROR'):
        result['status'] = 'BLOCKED_PRESERVED'
    return result


def incremental_snapshot(job):
    _, _, original, manifest = standalone_launcher._load(job)
    scope = Path(manifest['scope_directory'])
    scope_metadata = read(scope / 'manifest.json')
    state = read(scope / 'autonomous_state.json')
    targets = state.get('revision_targets', {})
    tasks = targets or state.get('tasks', {})
    running = locked(job_worker_lock(original, manifest))
    recent = read(original / 'status.json')
    continuation = job / 'standalone_runs'
    if continuation.is_dir():
        latest = max(continuation.glob('*/status.json'), key=lambda path: path.stat().st_mtime,
                     default=None)
        if latest is not None:
            recent = read(latest)
    # The authoritative lock belongs to the original task, including other launchers.
    phase = unverified_status(recent.get('status') or state.get('phase') or 'PREPARED')
    result = {
        'status': unverified_status(recent.get('status') or state.get('status') or 'PREPARED'),
        'phase': phase,
        'accepted': sum(row.get('accepted') is True if targets else row.get('status') == 'completed'
                        for row in tasks.values()),
        'revision': bool(targets),
        'total': len(tasks),
        'running': running,
        'usage': usage_summary(Path(scope_metadata['transport_root']) / 'requests.jsonl')
        if scope_metadata.get('transport_root') else {},
        'outputs': {},
        'checkpoint': str(continuation if continuation.is_dir() else original),
    }
    if not running and (state.get('status') == 'model_review_passed' or
                        (job / 'reviewforge_entry.json').is_file()):
        verified = standalone_launcher.plan(job)
        if verified['status'] == 'COMPLETED':
            result.update(status='COMPLETED', phase='COMPLETED', outputs=verified['outputs'])
            translation = read(Path(verified['record'])).get('translation', {})
            if translation.get('units'):
                result.update(translated=translation.get('accepted'), translation_total=translation['units'])
        elif verified['status'] == 'RUNNING':
            result.update(running=True)
    return result


def snapshot(job):
    result = fresh_snapshot(job) if (job / 'fresh_entry.json').is_file() else incremental_snapshot(job)
    result['job'] = str(job)
    return result


def check_dependencies():
    check = environment()
    if not all(check[key] for key in ('python_ok', 'pymupdf', 'xelatex')):
        raise ValueError('Python 3.10+, PyMuPDF and XeLaTeX are required for running and export.')


def start_background(prepared):
    if prepared['status'] != 'PREPARED':
        return prepared['status']
    powershell = Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    command = [str(powershell), '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
               '-File', str(ROOT / 'start_background.ps1'),
               '-JobDirectory', prepared['launch_directory'], '-WorkerScript', prepared['worker_script'],
               '-Python', sys.executable, '-SupervisorScript', prepared['supervisor_script']]
    completed = subprocess.run(command, capture_output=True, timeout=45, cwd=ROOT,
                               creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if completed.returncode:
        # Keep worker stderr local and avoid echoing arbitrary output into the UI.
        raise RuntimeError('Unable to launch the supervisor. Check the checkpoint and supervisor stderr.')
    return 'STARTED'


def new_job(data):
    check_dependencies()
    topic = data['topic'].strip()
    manuscript = data.get('manuscript') or None
    literature = data.get('literature') or []
    env_file = Path(data['env_file']).resolve()
    if not topic:
        raise ValueError('Enter a review topic.')
    if not env_file.is_file():
        raise ValueError('Select an existing local .env file.')
    # Stable job identity excludes credentials and supports a second click after a restart.
    identity = [topic, str(Path(manuscript).resolve()) if manuscript else '',
                sorted(str(Path(p).resolve()) for p in literature), str(env_file)]
    key = hashlib.sha256(json.dumps(identity, ensure_ascii=False).encode('utf-8')).hexdigest()[:20]
    job = Path(os.environ['LOCALAPPDATA']).resolve() / 'ReviewForge' / 'runs' / ('review-' + key)
    prepared = fresh_launcher.prepare(job, topic, literature_paths=identity[2],
                                      manuscript_path=identity[1] or None, env_file=env_file)
    return {'job': str(job), 'status': start_background(prepared)}


def resume(job):
    current = snapshot(job)
    if current['running'] or current['status'] == 'COMPLETED':
        return current
    check_dependencies()
    if (job / 'fresh_entry.json').is_file():
        saved = read(job / 'fresh_entry.json')['invocation']
        prepared = fresh_launcher.prepare(job, saved['topic'], saved['literature_paths'],
                                          saved['manuscript_path'], saved['env_file'])
    else:
        prepared = standalone_launcher.prepare(job)
    return {'job': str(job), 'status': start_background(prepared)}


def export(job, target):
    current = snapshot(job)
    if current['status'] != 'COMPLETED' or set(current['outputs']) != set(OUTPUTS):
        raise ValueError('The runtime has not verified the complete bilingual delivery.')
    target = Path(target).resolve(strict=True)
    if not target.is_dir():
        raise ValueError('Select an existing output directory.')
    if any((target / name).exists() for name in OUTPUTS):
        raise FileExistsError('Select a directory that does not already contain a final output.')
    # Stage from the runtime-verified paths and reverify the binding before publishing copies.
    with tempfile.TemporaryDirectory(prefix='.reviewforge-', dir=target) as temporary:
        staging = Path(temporary)
        for name in OUTPUTS:
            shutil.copyfile(current['outputs'][name], staging / name)
        verified = snapshot(job)
        if verified['status'] != 'COMPLETED' or verified['outputs'] != current['outputs']:
            raise ValueError('Delivery changed while exporting.')
        from incremental_revision import file_sha
        if any(file_sha(staging / name) != file_sha(verified['outputs'][name]) for name in OUTPUTS):
            raise ValueError('A copied artifact failed verification.')
        published = []
        try:
            for name in OUTPUTS:
                destination = target / name
                source = staging / name
                identity = source.stat()
                if os.name == 'nt':
                    os.rename(source, destination)  # Windows rename fails if the target exists.
                else:
                    os.link(source, destination)
                published.append((destination, identity))
        except OSError:
            for destination, identity in published:
                if destination.exists() and os.path.samestat(destination.stat(), identity):
                    destination.unlink()
            raise
    return {'status': 'EXPORTED', 'directory': str(target)}


def main(data):
    action = data['action']
    if action == 'assess':
        from submission_assessment import assess
        remote = data.get('send_to_tokenharbor_free') is True
        return assess(data['manuscript'], data['venue'], data.get('pmids', ''),
                      data['env_file'] if remote else None, ratings=None if remote else data.get('ratings'))
    if action == 'environment':
        return environment()
    if action == 'new':
        return new_job(data)
    job = Path(data['job']).resolve(strict=True)
    if not job.is_dir():
        raise ValueError('Select a ReviewForge job directory.')
    if action == 'status':
        return snapshot(job)
    if action == 'resume':
        return resume(job)
    if action == 'export':
        return export(job, data['target'])
    raise ValueError('Invalid desktop action')


if __name__ == '__main__':
    request = {}
    try:
        request = json.load(sys.stdin)
        print(json.dumps(main(request), ensure_ascii=False))
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as exc:
        # Some runtime exception messages may contain local paths or provider details.
        # Send only known UI errors or the exception type to the desktop.
        msg = str(exc)
        known = ('Python 3.10+', 'Enter a review', 'Select ', 'The runtime has not verified',
                 'Unable to launch', 'Delivery changed', 'A copied artifact')
        message = msg if msg.startswith(known) else type(exc).__name__
        if isinstance(request, dict) and request.get('action') == 'assess':
            errors = {
                'Provide three to eight distinct PubMed IDs': '请提供 3–8 个不同的 PubMed 编号，或留空自动筛选。',
                'Missing free configuration': '自动评分需要本机免费 API 配置。',
                'Invalid public journal name': '请填写目标期刊全名或 PubMed 缩写。',
                'Unconfirmed assessment dispatch': '请求状态不确定、正在冷却或已达上限，已停止发送。可选本地评分。',
                'Unverified page anchor': '评分没有对应到原文，未生成报告。',
                'Insufficient distinct reviews in this journal': '同刊综述数量不足或存在重复项，请核对期刊和 PMID。',
                'Incomplete review set': '部分编号不是符合条件的叙述综述，请核对 PMID。',
                'No PubMed results': '未找到同刊综述，请核对 PubMed 期刊名。',
            }
            message = errors.get(msg, type(exc).__name__)
            if msg in ('Missing abstract','Abstract length','Abstract boundary not found','Body missing'):
                message = '需要含 Abstract 和 Introduction 标题的可选文字英文综述 PDF。'
            if type(exc).__name__ == 'ProviderCooldown':
                message = '免费服务处于冷却期，未取得评分。可在本机继续。'
        print(json.dumps({'error': message}, ensure_ascii=False))
        raise SystemExit(1)
