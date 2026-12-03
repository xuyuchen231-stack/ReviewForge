"""Portable bilingual source packaging. Technical QA never creates review approval.

No model calls, manuscript edits, review counters or private evidence are exported.
Use --install-fonts once with an intact freely licensed bundle, then any workspace
can reuse the hash-verified user-local font cache.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import zipfile
from reviewforge import atomic_json

ALLOWED={'.tex','.sty','.cls','.bib','.bbl','.bst','.pdf','.png','.jpg','.jpeg','.eps','.svg'}
DEPENDENCY=re.compile(r'\\(input|include|includegraphics|bibliography|bibliographystyle|documentclass|usepackage)(?:\s*\[[^\]]*\])?\s*\{([^{}]+)\}')

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def load(path):return json.loads(Path(path).read_text(encoding='utf-8'))
def default_font_cache():
    return Path(os.environ.get('RF_PORTABLE_FONTS') or Path(os.environ.get('LOCALAPPDATA',Path.home()/'.cache'))/'ReviewForge/fonts/v1')

def font_manifest():return load(Path(__file__).with_name('resources')/'portable_fonts_manifest.json')

def verify_fonts(root):
    root=Path(root).resolve();manifest=font_manifest()
    for relative,expected in manifest['files_sha256'].items():
        source=(root/relative).resolve()
        if not source.is_relative_to(root) or not source.is_file() or sha(source)!=expected:
            raise ValueError('Portable font/license missing or changed: '+relative+'; install an intact bundle with portable_export.py --install-fonts PATH')
    return manifest

def install_fonts(source,destination=None):
    source=Path(source).resolve();manifest=verify_fonts(source);destination=Path(destination or default_font_cache()).resolve()
    if source==destination:return str(destination)
    destination.mkdir(parents=True,exist_ok=True)
    for relative,expected in manifest['files_sha256'].items():
        target=destination/relative;target.parent.mkdir(parents=True,exist_ok=True)
        if target.exists() and sha(target)!=expected:raise ValueError('Existing font cache differs: '+relative)
        if not target.exists():shutil.copyfile(source/relative,target)
    atomic_json(destination/'FONT_MANIFEST.json',manifest);verify_fonts(destination)
    return str(destination)

def bundle_portable_fonts(project,root=None):
    root=Path(root or default_font_cache()).resolve();manifest=verify_fonts(root)
    for relative,expected in manifest['files_sha256'].items():
        target=project/'fonts'/relative;target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(root/relative,target)
        if sha(target)!=expected:raise ValueError('Font copy binding changed')
    atomic_json(project/'fonts/FONT_MANIFEST.json',manifest)
    return manifest


def portable_fonts(tex, language):
    marker = r'\begin{document}'
    if tex.count(marker) != 1:
        raise ValueError('Expected exactly one document body')
    preamble, body = tex.split(marker, 1)
    changed = []
    conditional = re.compile(r'(?m)^\\IfFontExistsTF\{Times New Roman\}\{\\setmainfont\{Times New Roman\}\}\{\\setmainfont\{TeX Gyre Termes\}\}\s*$')
    preamble, count = conditional.subn('', preamble)
    if count:
        changed.append('Times New Roman conditional replaced by explicit bundled TeX Gyre Termes files')
    declaration = re.compile(r'\\(setmainfont|setsansfont|setmonofont|setCJKmainfont|setCJKsansfont|setCJKmonofont)\{([^{}]+)\}')
    for command, font in declaration.findall(preamble):
        changed.append(command + ': ' + font + ' replaced by bundled explicit font files')
    preamble = declaration.sub('', preamble)
    if re.search(r'\\IfFontExistsTF|\\set(?:main|sans|mono|CJK\w*)font\s*\[', preamble):
        raise ValueError('Unrecognized conditional/path font declaration; inspect candidate preamble')
    if not re.search(r'\\usepackage(?:\[[^\]]*\])?\{[^{}]*\bfontspec\b[^{}]*\}',preamble):
        preamble+='\n'+r'\usepackage{fontspec}'+'\n'
    preamble += r'''
% Explicit unchanged freely licensed portable font files.
\setmainfont[Path=fonts/tex-gyre/,Extension=.otf,UprightFont=*-regular,BoldFont=*-bold,ItalicFont=*-italic,BoldItalicFont=*-bolditalic]{texgyretermes}
\setsansfont[Path=fonts/tex-gyre/,Extension=.otf,UprightFont=*-regular,BoldFont=*-bold,ItalicFont=*-italic,BoldItalicFont=*-bolditalic]{texgyreheros}
\setmonofont[Path=fonts/latin-modern/,BoldFont=lmmonolt10-bold.otf,ItalicFont=lmmono10-italic.otf,BoldItalicFont=lmmonolt10-boldoblique.otf]{lmmono10-regular.otf}
'''
    changed.append('Explicit bundled TeX Gyre Termes/Heros and Latin Modern Mono font paths')
    if r'\@fpsep' not in preamble:
        preamble += r'''
% Keep float-only pages compact; preserve all body text and column dimensions.
\makeatletter
\setlength{\@fptop}{0pt}
\setlength{\@fpsep}{10pt}
\setlength{\@fpbot}{0pt plus 1fil}
\setlength{\@dblfptop}{0pt}
\setlength{\@dblfpsep}{10pt}
\setlength{\@dblfpbot}{0pt plus 1fil}
\makeatother
'''
        changed.append('Compact single/double-column float-page spacing; exact body and column geometry preserved')
    if language == 'zh':
        def ctex(match):
            options = [p.strip() for p in (match.group(1) or '').split(',') if p.strip() and not p.strip().startswith('fontset=')]
            return r'\usepackage[' + ','.join(options + ['fontset=none']) + ']{ctex}'
        preamble, ctex_count = re.subn(r'\\usepackage(?:\[([^\]]*)\])?\{ctex\}', ctex, preamble)
        if ctex_count != 1:
            raise ValueError('Chinese source requires one explicit ctex package declaration')
        preamble += r'''
\setCJKmainfont[Path=fonts/fandol/,BoldFont=FandolSong-Bold.otf,ItalicFont=FandolKai-Regular.otf]{FandolSong-Regular.otf}
\setCJKsansfont[Path=fonts/fandol/,BoldFont=FandolHei-Bold.otf]{FandolHei-Regular.otf}
\setCJKmonofont[Path=fonts/fandol/]{FandolFang-Regular.otf}
\setCJKfamilyfont{zhsong}[Path=fonts/fandol/,BoldFont=FandolSong-Bold.otf,ItalicFont=FandolKai-Regular.otf]{FandolSong-Regular.otf}
\setCJKfamilyfont{zhhei}[Path=fonts/fandol/,BoldFont=FandolHei-Bold.otf]{FandolHei-Regular.otf}
\setCJKfamilyfont{zhfs}[Path=fonts/fandol/]{FandolFang-Regular.otf}
\setCJKfamilyfont{zhkai}[Path=fonts/fandol/]{FandolKai-Regular.otf}
\providecommand{\songti}{\CJKfamily{zhsong}}
\providecommand{\heiti}{\CJKfamily{zhhei}}
\providecommand{\fangsong}{\CJKfamily{zhfs}}
\providecommand{\kaishu}{\CJKfamily{zhkai}}
'''
        changed.append('ctex fontset=none; explicit bundled Fandol regular/bold/Kai/Fang files and CJK families')
    result = preamble + marker + body
    if result.split(marker, 1)[1].encode('utf-8') != tex.split(marker, 1)[1].encode('utf-8'):
        raise ValueError('Portable font preparation changed document body bytes')
    if not re.search(r'\\documentclass\[[^\]]*\btwocolumn\b[^\]]*\]', preamble):
        raise ValueError('A4 two-column declaration is missing')
    return result, changed

def copy_dependencies(root, project, sources):
    root=Path(root).resolve()
    copied = set()
    builtins = set()
    queue = [(root / name, text) for name, text in sources.items()]
    while queue:
        origin, text = queue.pop()
        graphic_dirs = [origin.parent, root]
        for group in re.findall(r'\\graphicspath\s*\{((?:\{[^{}]*\})+)\}', text):
            graphic_dirs.extend(origin.parent / p for p in re.findall(r'\{([^{}]*)\}', group))
        for command, names in DEPENDENCY.findall(re.sub(r'(?m)(?<!\\)%.*$', '', text)):
            for name in names.split(','):
                name = name.strip()
                if not name or '\\' in name or Path(name).is_absolute() or '..' in Path(name).parts:
                    raise ValueError('Nonportable dependency in ' + origin.name)
                suffixes = {'includegraphics': ['', '.pdf', '.png', '.jpg', '.jpeg', '.eps'],
                            'bibliography': ['', '.bib'], 'bibliographystyle': ['', '.bst'],
                            'documentclass': ['', '.cls'], 'usepackage': ['', '.sty']}.get(command, ['', '.tex'])
                search = graphic_dirs if command == 'includegraphics' else [origin.parent, root]
                found = next((p.resolve() for folder in search for ext in suffixes if (p := folder / (name + ext)).is_file()), None)
                if found is None:
                    if command in ('documentclass', 'usepackage', 'bibliographystyle'):
                        builtins.add((name, suffixes[-1]))
                        continue
                    raise ValueError('Missing referenced dependency: ' + name)
                if not found.is_relative_to(root.resolve()) or found.suffix.lower() not in ALLOWED:
                    raise ValueError('Dependency is outside the final publication output')
                relative = found.relative_to(root.resolve())
                if any(part.startswith('.') for part in relative.parts):
                    raise ValueError('Hidden/private dependency is not exportable')
                if relative.as_posix() in sources or found in copied:
                    continue
                target = project / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(found, target)
                if sha(found) != sha(target):
                    raise ValueError('Dependency copy hash mismatch')
                copied.add(found)
                if found.suffix.lower() in ('.tex', '.sty', '.cls'):
                    queue.append((found, found.read_text(encoding='utf-8')))
    return [{'name': name, 'suffix': suffix} for name, suffix in sorted(builtins)]

def pdf_contract(path):
    import fitz
    with fitz.open(path) as document:
        if document.is_encrypted or not len(document):
            raise ValueError('Final PDF must be openable and nonempty')
        pages = len(document)
        for index, page in enumerate(document):
            if len(page.get_text().strip()) < 40 and not page.get_images():
                raise ValueError('Final PDF has a blank or near-blank page: ' + str(index + 1))
            for block in page.get_text('dict')['blocks']:
                for line in block.get('lines', []):
                    for span in line.get('spans', []):
                        x0, y0, x1, y1 = span['bbox']
                        if span.get('text', '').strip() and (x0 < -0.5 or y0 < -0.5 or x1 > page.rect.width + 0.5 or y1 > page.rect.height + 0.5):
                            raise ValueError('Final PDF text extends outside page: ' + str(index + 1))
    return {'status': 'PAGE_BOUNDS_AND_NONBLANK_PASS', 'pages': pages}

def actual_two_column_occupancy(page, column_width_pt):
    """Use actual glyphs in separate column regions, not Latin paragraph length."""
    left = right = 0
    center = page.rect.width / 2
    for block in page.get_text('blocks'):
        if len(block) < 7 or block[6] != 0:
            continue
        if block[2] - block[0] > column_width_pt + 8:
            continue
        glyphs = len(re.sub(r'\s+', '', block[4]))
        if block[2] < center + 5:
            left += glyphs
        if block[0] > center - 5:
            right += glyphs
    return left >= 100 and right >= 100

def run_command(command, cwd, env):
    from bounded_process import run_process_tree
    result = run_process_tree(command,cwd=cwd,env=env,timeout=180)
    if result.returncode:
        raise ValueError('Clean local build command failed: ' + Path(command[0]).name + '; inspect candidate build logs')
    return result.stdout + '\n' + result.stderr

def clean_compile(project, evidence, language, env, expected_geometry=None):
    import fitz
    engine = shutil.which('xelatex')
    if not engine:
        raise ValueError('XeLaTeX is required for clean package verification')
    name = 'review_' + language
    build = evidence / ('build_' + language)
    build.mkdir()
    probe = (r'\makeatletter\AtBeginDocument{\typeout{PACKAGE_TWOCOLUMN=\if@twocolumn YES\else NO\fi}'
             r'\typeout{PACKAGE_TEXTWIDTH=\the\textwidth}\typeout{PACKAGE_COLUMNWIDTH=\the\columnwidth}}'
             r'\makeatother\input{' + name + '.tex}')
    command = [engine, '-no-shell-escape', '-interaction=nonstopmode', '-halt-on-error',
               '-file-line-error', '-recorder', '-jobname=' + name, '-output-directory=' + str(build)]
    if 'miktex' in engine.lower():
        command.append('--disable-installer')
    output = run_command(command + [probe], project, env)
    aux = build / (name + '.aux')
    if r'\bibdata{' in aux.read_text(encoding='utf-8', errors='replace'):
        bibtex = shutil.which('bibtex')
        if not bibtex:
            raise ValueError('BibTeX is required for the referenced bibliography')
        bibenv = dict(env, BIBINPUTS=str(project) + os.pathsep, BSTINPUTS=str(project) + os.pathsep)
        run_command([bibtex, name], build, bibenv)
        output += run_command(command + [probe], project, env)
    output += run_command(command + [probe], project, env)
    (evidence / (name + '.compiler_stdout.txt')).write_text(output, encoding='utf-8')
    log = (build / (name + '.log')).read_text(encoding='utf-8', errors='replace')
    problems = re.findall(r'(?m)^Missing character:.*|^! .*|^.*undefined references.*|^.*undefined citations.*|^Overfull \\[hv]box.*', log)
    if problems:
        raise ValueError('Clean package has missing glyphs, unresolved references or overflow; inspect candidate logs')
    if 'PACKAGE_TWOCOLUMN=YES' not in log:
        raise ValueError('Compiled document is not in two-column mode')
    textwidth = float(re.findall(r'PACKAGE_TEXTWIDTH=([\d.]+)pt', log)[-1]) * 25.4 / 72.27
    columnwidth = float(re.findall(r'PACKAGE_COLUMNWIDTH=([\d.]+)pt', log)[-1]) * 25.4 / 72.27
    if expected_geometry and (abs(textwidth-expected_geometry['textwidth_mm'])>.2 or abs(columnwidth-expected_geometry['columnwidth_mm'])>.2):
        raise ValueError('Clean package changed full-width figure or column geometry')
    pdf = build / (name + '.pdf')
    pdf_contract(pdf)
    fonts = {}
    column_pages = []
    with fitz.open(pdf) as document:
        for index, page in enumerate(document):
            if actual_two_column_occupancy(page,columnwidth*72/25.4):
                column_pages.append(index+1)
            for entry in page.get_fonts(full=True):
                xref, extension, kind, basefont = entry[:4]
                embedded = bool(document.extract_font(xref)[3]) if xref else False
                fonts[str(xref)] = {'name': basefont, 'type': kind, 'embedded': embedded}
        if not column_pages:
            raise ValueError('Rendered PDF has no measured page with both left/right text columns')
        for index in range(len(document)):
            document[index].get_pixmap(matrix=fitz.Matrix(1.4, 1.4)).save(evidence / f'{name}.page_{index+1:02}.png')
        pages = len(document)
    if any(not row['embedded'] and row['type'] not in ('Type1', 'Type3') for row in fonts.values()):
        raise ValueError('A nonstandard font is not embedded in the clean PDF')
    return {'status': 'CLEAN_COMPILE_PASS', 'source_sha256': sha(project / (name + '.tex')),
            'pdf_sha256': sha(pdf), 'pdf': str(pdf), 'pages': pages, 'two_column_mode': True,
            'textwidth_mm': textwidth, 'columnwidth_mm': columnwidth,
            'measured_two_column_pages': column_pages, 'fonts': list(fonts.values()),
            'page_previews': [str(evidence / f'{name}.page_{index+1:02}.png') for index in range(pages)],
            'page_preview_scale':1.4,
            'actual_visual_review_required': True, 'scientific_or_translation_approval': False}


def verified_cache(folder,binding):
    folder=Path(folder);receipt=load(folder/'packaging_verification.json')
    if receipt.get('binding')!=binding or not receipt.get('outputs'):
        raise ValueError('Portable export cache binding changed')
    for relative,expected in receipt['outputs'].items():
        path=(folder/relative).resolve()
        if not path.is_relative_to(folder.resolve()) or not path.is_file() or sha(path)!=expected:
            raise ValueError('Portable export artifact changed: '+relative)
    return dict(receipt,cache_reused=True)


def copy_explicit_extras(root,project,extras):
    """Copy only explicitly hash-bound, portable editable scientific assets."""
    root,project=Path(root).resolve(),Path(project).resolve();copied=[]
    allowed={'.py','.csv','.json','.md','.txt','.pdf','.svg','.tex','.bib'}
    for name,expected in (extras or {}).items():
        relative=Path(name);source=(root/relative).resolve();target=(project/relative).resolve()
        if (relative.is_absolute() or '..' in relative.parts or not source.is_relative_to(root)
                or not target.is_relative_to(project) or any(part.startswith('.') for part in relative.parts)
                or relative.suffix.lower() not in allowed or not source.is_file()
                or sha(source)!=expected):
            raise ValueError('Invalid, private or changed explicit figure-source dependency')
        if target.exists() and sha(target)!=expected:raise ValueError('Extra dependency conflicts with compiled source')
        target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source,target);copied.append(relative.as_posix())
    return sorted(copied)


def package_bilingual(directory,output=None,font_root=None,extras=None):
    """Create/cache a separate technical candidate; preserve native run outputs."""
    from autonomous_review import RunLock
    root=Path(directory).resolve();target=Path(output or root/'portable_exports').resolve()
    fonts=Path(font_root or default_font_cache()).resolve();verify_fonts(fonts)
    native={lang:root/f'review_{lang}.tex' for lang in ('en','zh')}
    if any(not path.is_file() for path in native.values()):raise ValueError('Both complete bilingual source entry points are required')
    source_text={};changes={};hashes={}
    for lang,path in native.items():
        hashes[lang]=sha(path)
        source_text[path.name],changes[lang]=portable_fonts(path.read_bytes().decode('utf-8'),lang)
    provenance=load(root/'translation_provenance.json') if (root/'translation_provenance.json').is_file() else None
    if provenance is not None and (provenance.get('english_sha256')!=hashes['en'] or provenance.get('chinese_sha256')!=hashes['zh']):
        raise ValueError('Translation provenance is not bound to the current bilingual sources')
    # Dependency discovery uses a private staging directory before deciding the
    # cache key; no overwrite of accepted outputs or reliance on an old ZIP.
    import tempfile
    target.mkdir(parents=True,exist_ok=True)
    with RunLock(target/'export.lock'),tempfile.TemporaryDirectory(prefix='stage_',dir=target) as tmp:
        project=Path(tmp)/'overleaf';project.mkdir()
        for name,text in source_text.items():(project/name).write_bytes(text.encode('utf-8'))
        builtins=copy_dependencies(root,project,source_text)
        editable_extras=copy_explicit_extras(root,project,extras)
        # Local packages retain their adjacent public license/source notices.
        if (project/'cuted.sty').exists() and (root/'tex_support').is_dir():
            for name in ('cuted.dtx','sttools.ins','README.md'):
                if (root/'tex_support'/name).is_file():
                    (project/'tex_support').mkdir(exist_ok=True);shutil.copyfile(root/'tex_support'/name,project/'tex_support'/name)
        dependencies={p.relative_to(project).as_posix():sha(p) for p in sorted(project.rglob('*')) if p.is_file()}
        binding=hashlib.sha256(json.dumps({'native':hashes,'files':dependencies,'fonts':font_manifest(),
            'exporter':sha(__file__)},sort_keys=True).encode()).hexdigest()
        folder=target/binding[:24]
        if folder.exists():return verified_cache(folder,binding)
        folder.mkdir();shutil.copytree(project,folder/'overleaf',dirs_exist_ok=True)
    project=folder/'overleaf';evidence=folder/'verification';evidence.mkdir()
    try:
        bundle_portable_fonts(project,fonts)
        (project/'README.md').write_text('# Bilingual Overleaf source\n\nCompiler: XeLaTeX. Select review_en.tex or review_zh.tex as the main document. Both sources have identical native document-body bytes; only portable font declarations were substituted. Original licenses accompany unchanged free fonts. Referenced dependencies and explicitly hash-bound editable scientific assets are exported.\n\nClean compilation and measured columns are technical checks. Inspect both compiled PDFs; no scientific, translation, author or visual approval is created by packaging.\n',encoding='utf-8')
        inventory={p.relative_to(project).as_posix():sha(p) for p in sorted(project.rglob('*')) if p.is_file()}
        atomic_json(project/'SOURCE_MANIFEST.json',{'native_source_sha256':hashes,'body_bytes_identical':True,'font_preamble_changes':changes,'files_sha256':inventory})
        env=dict(os.environ,MIKTEX_ENABLE_INSTALLER='0')
        builds={lang:clean_compile(project,evidence,lang,env) for lang in ('en','zh')}
        if any(sha(path)!=hashes[lang] for lang,path in native.items()):raise ValueError('Native bilingual source changed during export')
        archive=folder/'Overleaf_EN_ZH.zip'
        with zipfile.ZipFile(archive,'x',compression=zipfile.ZIP_DEFLATED) as bundle:
            for path in sorted(project.rglob('*')):
                if path.is_file():bundle.write(path,path.relative_to(project).as_posix())
        outputs={p.relative_to(folder).as_posix():sha(p) for p in sorted(folder.rglob('*')) if p.is_file()}
        receipt={'status':'CLEAN_COMPILE_PASS_VISUAL_REVIEW_REQUIRED','binding':binding,
            'directory':str(folder),'project':str(project),'zip':str(archive),'archive_sha256':sha(archive),
            'native_source_sha256':hashes,'body_bytes_identical':True,'clean_builds':builds,'outputs':outputs,
            'translation_source_binding':'MATCHED_NATIVE_PROVENANCE' if provenance is not None else 'NOT_PROVIDED_NO_TRANSLATION_APPROVAL',
            'builtin_dependencies':builtins,'editable_scientific_assets':editable_extras,'font_preamble_changes':changes,'cache_reused':False,
            'api_calls':0,'scientific_or_translation_approval_created':False,'visual_status':'PENDING'}
        atomic_json(folder/'packaging_verification.json',receipt)
        return receipt
    except Exception as exc:
        atomic_json(folder/'export_failure.json',{'status':'FAILED','error_type':type(exc).__name__,'message':str(exc)[:800],
            'native_source_sha256':hashes,'native_modified':False,'api_calls':0})
        raise


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory',nargs='?');parser.add_argument('--output');parser.add_argument('--font-root');parser.add_argument('--install-fonts')
    args=parser.parse_args()
    if args.install_fonts:print(install_fonts(args.install_fonts,args.font_root))
    else:
        if not args.directory:parser.error('A bilingual source directory is required')
        print(json.dumps(package_bilingual(args.directory,args.output,args.font_root),ensure_ascii=False))
