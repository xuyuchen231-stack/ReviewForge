"""A free TrueType CJK face for Matplotlib's actual PDF embedding path.

Fandol's CFF outlines can extract as correct Chinese yet paint wrong glyphs in
Matplotlib Type42 PDFs. Do not infer rendering correctness from extraction.
The cache below is separate from the existing XeLaTeX CFF font bundle.
"""
import hashlib
import io
import json
import os
from pathlib import Path

VARIABLE_URL = 'https://raw.githubusercontent.com/google/fonts/main/ofl/notosanssc/NotoSansSC%5Bwght%5D.ttf'
LICENSE_URL = 'https://raw.githubusercontent.com/google/fonts/main/ofl/notosanssc/OFL.txt'
VARIABLE_SHA256 = 'a3041811a78c361b1de50f953c805e0244951c21c5bd412f7232ef0d899af0da'


def ensure_figure_cjk_font(cache=None):
    """Provision a hash-bound OFL TrueType face once, never silently use CFF."""
    from fontTools.ttLib import TTFont
    folder = Path(cache or os.environ.get('RF_PORTABLE_FONTS') or
                  Path(os.environ.get('LOCALAPPDATA', Path.home() / '.cache')) /
                  'ReviewForge/fonts/v1') / 'noto-sans-sc'
    font_path = folder / 'NotoSansSC-Regular.ttf'
    manifest = folder / 'FONT_PROVENANCE.json'
    if font_path.exists():
        if not manifest.is_file():
            raise ValueError('CJK figure font is missing its provenance record')
        record = json.loads(manifest.read_text(encoding='utf-8'))
        if (record.get('source_sha256') != VARIABLE_SHA256
                or record.get('static_sha256') != hashlib.sha256(font_path.read_bytes()).hexdigest()):
            raise ValueError('CJK figure font hash changed; refuse an unverified substitution')
    else:
        import requests
        from fontTools.varLib.instancer import instantiateVariableFont
        response = requests.get(VARIABLE_URL, timeout=30)
        response.raise_for_status()
        raw = response.content
        if hashlib.sha256(raw).hexdigest() != VARIABLE_SHA256:
            raise ValueError('The official CJK font download changed; inspect before updating its hash')
        response = requests.get(LICENSE_URL, timeout=20)
        response.raise_for_status()
        license_text = response.text
        if 'SIL OPEN FONT LICENSE Version 1.1' not in license_text:
            raise ValueError('Missing official open-font license')
        folder.mkdir(parents=True, exist_ok=True)
        font = TTFont(io.BytesIO(raw))
        static = instantiateVariableFont(font, {'wght': 400}, inplace=False, optimize=False)
        static.save(font_path)
        (folder / 'OFL.txt').write_text(license_text, encoding='utf-8')
        record = {'source_url': VARIABLE_URL, 'source_sha256': VARIABLE_SHA256,
                  'license_url': LICENSE_URL, 'license': 'SIL Open Font License 1.1',
                  'instance_axis': {'wght': 400},
                  'static_sha256': hashlib.sha256(font_path.read_bytes()).hexdigest(),
                  'postscript_outline': 'TrueType, not CFF'}
        manifest.write_text(json.dumps(record, indent=2), encoding='utf-8')
    with TTFont(font_path) as font:
        if 'glyf' not in font or 'CFF ' in font or 'CFF2' in font:
            raise ValueError('Matplotlib CJK PDF export requires TrueType outlines')
        cmap = font.getBestCmap()
        if any(ord(char) not in cmap for char in '模型状态培养碳氮测量'):
            raise ValueError('The CJK figure font lacks required scientific labels')
    return font_path
