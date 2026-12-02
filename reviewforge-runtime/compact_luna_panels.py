"""Compact derivatives of Luna et al. (2021), without regenerating their curves.

The DS2 plate preserves every published plotted observation and prediction.
Only its separate legend is typeset again in editable LaTeX math syntax.
The small DS1 plot uses every reported Table 4 RMSE, with no invented interval.
"""
import csv
import hashlib
import io
import json
import os
from pathlib import Path

DOI = '10.3390/pr9091560'
CLIP = (166, 96, 559.3, 378)
DATA = [('X_r', .1060, .1037), ('C', .1243, .0367),
        ('N', .0080, .0076), ('P', .1737, .0857)]
COLORS = ('#0048C5', '#E65C50', '#FFBC00', '#00715B')


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _source(spec, root):
    root = Path(root).resolve()
    path = (root / spec['source_file']).resolve()
    if (not path.is_relative_to(root) or not path.is_file()
            or spec.get('doi') != DOI or not spec.get('locator')
            or not spec.get('quote')
            or spec['quote'] not in path.read_text(encoding='utf-8')):
        raise ValueError('Exact located primary evidence is required')
    if spec.get('language') not in ('en', 'zh'):
        raise ValueError('Language must be en or zh')
    return path


def _font(language):
    from matplotlib.font_manager import FontProperties
    if language == 'en':
        return None
    from figure_cjk_font import ensure_figure_cjk_font
    return FontProperties(fname=str(ensure_figure_cjk_font()),size=7.5)


def _write(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')


def _renderer():
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    return plt


def _remove_live_text(document):
    """Remove text objects from a derivative, leaving paths/images unchanged.

    Only two y-axis labels are live text in the published plot. PDF Forms also
    contain unrelated clipped manuscript text. Replacement y labels are drawn
    explicitly below; source tick/letter masks and every plotted mark remain.
    """
    from pypdf.generic import ContentStream, DecodedStreamObject
    targets=set()
    for page in document:
        targets.update(page.get_contents())
    for xref in range(1,document.xref_length()):
        if document.xref_get_key(xref,'Subtype')[1]=='/Form':
            targets.add(xref)
    removed=0
    for xref in targets:
        if not document.xref_is_stream(xref):continue
        raw=document.xref_stream(xref)
        if b'BT' not in raw:continue
        stream=DecodedStreamObject();stream.set_data(raw)
        content=ContentStream(stream,None)
        kept=[];inside=False
        for operands,operator in content.operations:
            if operator==b'BT':
                if inside:raise ValueError('Malformed nested PDF text object')
                inside=True;removed+=1
            elif operator==b'ET':inside=False
            elif not inside:kept.append((operands,operator))
        if inside:raise ValueError('Unclosed PDF text object')
        content.operations=kept
        document.update_stream(xref,content.get_data())
    return removed


def measure_published_axes(pdf):
    """Read three actual rendered axes, not predicted subplot coordinates."""
    import fitz
    with fitz.open(pdf) as document:
        drawings=[row['rect'] for row in document[0].get_drawings()]
    horizontal=sorted((row for row in drawings if row.width>100 and row.height<1),key=lambda row:row.x0)
    vertical=sorted((row for row in drawings if row.height>70 and row.width<1),key=lambda row:row.x0)
    if len(horizontal)!=3 or len(vertical)!=3:
        raise ValueError('Cannot identify all three original plot axes in the final PDF')
    bounds=[[float(v.x0+v.width/2),float(v.y0),float(h.x1),float(h.y0+h.height/2)]
            for h,v in zip(horizontal,vertical)]
    tops=[row[1] for row in bounds];bottoms=[row[3] for row in bounds]
    widths=[row[2]-row[0] for row in bounds];heights=[row[3]-row[1] for row in bounds]
    gutters=[bounds[i+1][0]-bounds[i][2] for i in range(2)]
    for values in (tops,bottoms,widths,heights,gutters):
        if max(values)-min(values)>1.5:
            raise ValueError('Published plot rectangles are misaligned at final size')
    return {'schema':'measured-pdf-panel-alignment-v1','tolerance_pt':1.5,
            'measurement_scope':'Actual final PDF axis paths','plot_bounds_top_origin_pt':bounds,
            'axis_heights_pt':heights,'axis_widths_pt':widths,'gutters_pt':gutters,
            'status':'PASS'}


def render_validation(spec, root, output):
    """Rearrange all three original DS2 panels, preserving their plotted marks."""
    import fitz
    from PIL import Image, ImageChops, ImageDraw
    from figure_contract import audit_vector
    source_text = _source(spec, root)
    original = (Path(root) / spec['source_pdf']).resolve()
    if (not original.is_relative_to(Path(root).resolve()) or not original.is_file()
            or spec.get('source_pdf_sha256') != _sha(original)):
        raise ValueError('Published PDF identity does not match the bound source')
    out = Path(output);out.mkdir(parents=True, exist_ok=True)
    lang = spec['language'];stem = 'fig02_published_ds2.' + lang
    plt = _renderer()
    width,height=183*72/25.4,64*72/25.4
    gap=5.;cell_width=(width-2*gap)/3
    # All axes in the original PDF have the same height. These crop offsets
    # align their original plot rectangles without warping a data panel.
    panel_rectangles=[fitz.Rect(0,0,173,138.912),fitz.Rect(178.272,0,351.272,138.912),
                      fitz.Rect(0,143.088,173,282)]
    scale=cell_width/173;cell_height=138.912*scale
    source=fitz.open(original);source.select([11]);page=source[0]
    clip=fitz.Rect(CLIP)
    before=page.get_pixmap(matrix=fitz.Matrix(3,3),clip=clip)
    for rectangle in ((0,0,595.3,96),(0,378,595.3,841.9),
                      (0,96,166,378),(559.3,96,595.3,378)):
        page.add_redact_annot(fitz.Rect(rectangle),fill=None,cross_out=False)
    page.apply_redactions(images=2,graphics=2,text=0)
    after=page.get_pixmap(matrix=fitz.Matrix(3,3),clip=clip)
    if before.samples!=after.samples:raise ValueError('Visible source crop changed')
    page.set_cropbox(clip);source_bytes=source.tobytes(garbage=4,deflate=True)
    result=fitz.open();result_page=result.new_page(width=width,height=height)
    proof=[];placements=[]
    for index,rectangle in enumerate(panel_rectangles):
        panel=fitz.open(stream=source_bytes,filetype='pdf');panel_page=panel[0]
        reference=panel_page.get_pixmap(matrix=fitz.Matrix(3,3),clip=rectangle)
        full=panel_page.rect
        for outside in (fitz.Rect(0,0,full.width,rectangle.y0),
                        fitz.Rect(0,rectangle.y1,full.width,full.height),
                        fitz.Rect(0,rectangle.y0,rectangle.x0,rectangle.y1),
                        fitz.Rect(rectangle.x1,rectangle.y0,full.width,rectangle.y1)):
            if outside.width>0 and outside.height>0:
                panel_page.add_redact_annot(outside,fill=None,cross_out=False)
        panel_page.apply_redactions(images=2,graphics=2,text=0)
        cleaned=panel_page.get_pixmap(matrix=fitz.Matrix(3,3),clip=rectangle)
        if reference.samples!=cleaned.samples:
            raise ValueError('Clipped panel cleanup changed a published mark')
        removed=_remove_live_text(panel)
        no_text=panel_page.get_pixmap(matrix=fitz.Matrix(3,3),clip=rectangle)
        first=Image.frombytes('RGB',(cleaned.width,cleaned.height),cleaned.samples)
        second=Image.frombytes('RGB',(no_text.width,no_text.height),no_text.samples)
        difference=ImageChops.difference(first,second)
        # These are the two original y-label locations, never a plot rectangle.
        # Panel b has no live y label in the source. All other pixels must match.
        if index in (0,2):
            mask=ImageDraw.Draw(difference)
            mask.rectangle([0,0,14*3,110*3],fill=0)
        if difference.getbbox() is not None:
            raise ValueError('Removing clipped text changed a curve, point or tick')
        x=index*(cell_width+gap);target=fitz.Rect(x,0,x+cell_width,cell_height)
        result_page.show_pdf_page(target,panel,0,clip=rectangle)
        placements.append({'panel':'abc'[index],'source_rect':list(rectangle),
                           'destination_rect':list(target),'uniform_scale':scale})
        proof.append({'panel':'abc'[index],'clipped_object_cleanup_pixel_identical':True,
                      'plotted_pixels_after_live_text_cleanup_identical':True,
                      'comparison_scale':3,'live_text_objects_removed':removed,
                      'excluded_text_area':'left y-label only' if index in (0,2) else None})
    base_bytes=result.tobytes(garbage=4,deflate=True)
    math_labels=[r'$X_r$',r'$C$',r'$N$',r'$P$',r'$\mathrm{g}/\mathrm{L}$']
    with plt.rc_context({'font.family':'sans-serif','font.sans-serif':['DejaVu Sans'],'font.size':7.5,
                         'mathtext.fontset':'stix','pdf.fonttype':42,
                         'svg.fonttype':'none','text.usetex':False}):
        fig=plt.figure(figsize=(183/25.4,64/25.4));fig.patch.set_alpha(0)
        ax=fig.add_axes([0,0,1,1]);ax.set(xlim=(0,width),ylim=(height,0));ax.axis('off')
        texts=[]
        # The published axis variable is a concentration, identical in all panels.
        label=('Concentration' if lang=='en' else '浓度')+r' ($\mathrm{g}/\mathrm{L}$)'
        for index in (0,2):
            texts.append(ax.text(index*(cell_width+gap)+7.4*scale,53.6*scale,label,
                    rotation=90,rotation_mode='anchor',ha='center',va='center',fontsize=8.0,
                    fontproperties=_font(lang) if lang=='zh' else None,color='#222222'))
        key=('Lines: model; points: observations' if lang=='en' else '线：模型；点：观测')
        texts.append(ax.text(6,153,key,ha='left',va='center',fontsize=7.3,
                             fontproperties=_font(lang),color='#253545'))
        for index,(state,_,_) in enumerate(DATA):
            x=200+index*70
            ax.plot([x,x+19],[153,153],color=COLORS[index],lw=1.1)
            ax.plot([x+9.5],[153],'o',color=COLORS[index],markersize=3.2)
            texts.append(ax.text(x+24,153,'$'+state+'$',va='center',fontsize=8,color='#253545'))
        credit=('Adapted from Luna et al. (2021), Fig. 5; CC BY 4.0' if lang=='en'
                else '据 Luna 等（2021）图 5 改编；CC BY 4.0')
        texts.append(ax.text(width-3,height-4,credit,ha='right',va='bottom',fontsize=6.8,
                             fontproperties=_font(lang),color='#4B5963'))
        fig.canvas.draw();renderer=fig.canvas.get_renderer()
        for text in texts:
            extent=text.get_window_extent(renderer)
            if not fig.bbox.contains(extent.x0,extent.y0) or not fig.bbox.contains(extent.x1,extent.y1):
                raise ValueError('New source-figure label is clipped')
        overlay=io.BytesIO();fig.savefig(overlay,format='pdf',transparent=True)
        fig.savefig(out/(stem+'.overlay.svg'),transparent=True);plt.close(fig)
    overlay_doc=fitz.open(stream=overlay.getvalue(),filetype='pdf')
    result_page.show_pdf_page(result_page.rect,overlay_doc,0)
    pdf=out/(stem+'.pdf');result.save(pdf,garbage=4,deflate=True)
    # New labels and legend live outside plot rectangles, never over plotted data.
    reference_doc=fitz.open(stream=base_bytes,filetype='pdf');final_doc=fitz.open(pdf)
    for index in range(3):
        x=index*(cell_width+gap)
        plot=fitz.Rect(x+27.613*scale,6.167*scale,
                      x+163.501*scale,100.872*scale)
        first=reference_doc[0].get_pixmap(matrix=fitz.Matrix(4,4),clip=plot)
        second=final_doc[0].get_pixmap(matrix=fitz.Matrix(4,4),clip=plot)
        if first.samples!=second.samples:raise ValueError('Typesetting changed plotted data pixels')
    final_doc[0].get_pixmap(matrix=fitz.Matrix(400/72,400/72)).save(out/(stem+'.png'))
    (out/(stem+'.svg')).write_text(final_doc[0].get_svg_image(text_as_path=False),encoding='utf-8')
    qa=audit_vector(pdf,printed_width_mm=183,max_area_fraction=.20)
    if qa['issues']:raise ValueError('Compact published figure fails final-size checks: '+str(qa['issues']))
    alignment=measure_published_axes(pdf)
    alignment['placements']=placements
    _write(out/(stem+'.alignment.json'),alignment)
    report={'width_mm':183,'height_mm':64,'language':lang,'source_doi':DOI,'license':'CC BY 4.0',
            'source_pdf_sha256':_sha(original),'source_text_sha256':_sha(source_text),
            'source_page_1based':12,'crop_points':list(CLIP),'locator':spec['locator'],
            'all_equations_latex':True,'math_labels':math_labels,
            'legend_changes':'Three original panels rearranged into one row. X renamed X_r to match residual-biomass notation. Colours, curves, observations and within-panel aspect ratios preserved.',
            'visible_cleanup_pixel_identical':True,'panel_pixel_proofs':proof,
            'plotted_pixels_after_typesetting_identical':True,'data_arrays_available':False,
            'data_integrity':'All three original DS2 experiments; no digitization, replacement trajectories, confidence intervals or statistical tests.',
            'qa':qa,'alignment':alignment,'scientific_approval':False,'visual_status':'PENDING',
            'source_bitmap_text_note':'Original tick/letter masks retained; new y units and state key have live text and saved LaTeX source.'}
    _write(out/(stem+'.math.json'),{'latex':math_labels});_write(out/(stem+'.manifest.json'),report)
    return report


def render_fit(spec, root, output):
    """Single-column, all-four-state Table 4 plot; fitting is not validation."""
    source_text = _source(spec, root)
    # A data array cannot be overridden through the style specification.
    if spec.get('data') not in (None, DATA):
        raise ValueError('Reported fit values cannot be replaced by a style request')
    out = Path(output)
    out.mkdir(parents=True, exist_ok=True)
    lang = spec['language']
    stem = 'fig03_all_state_fit.' + lang
    plt = _renderer()
    from figure_contract import audit_vector
    with plt.rc_context({'font.family': 'sans-serif', 'font.sans-serif':['DejaVu Sans'], 'font.size': 7.5,
                         'mathtext.fontset': 'stix', 'pdf.fonttype': 42,
                         'svg.fonttype': 'none', 'text.usetex': False}):
        fig, ax = plt.subplots(figsize=(89 / 25.4, 64 / 25.4))
        fig.subplots_adjust(left=.17, right=.97, bottom=.24, top=.78)
        for i, (state, mech, hybrid) in enumerate(DATA):
            ax.plot([hybrid, mech], [3-i, 3-i], color='#ADBAC5', lw=1)
            ax.scatter([mech], [3-i], marker='o', s=20, facecolors='white', edgecolors='#536979', zorder=3)
            ax.scatter([hybrid], [3-i], marker='o', s=18, color='#B26527', zorder=4)
        ax.set_yticks(range(4), ['$P$', '$N$', '$C$', '$X_r$'])
        ax.set_xlim(-.005, .185)
        ax.set_ylim(-.45, 3.55)
        ax.set_xticks([0, .05, .10, .15], ['0', '0.05', '0.10', '0.15'])
        ax.set_xlabel(r'$\mathrm{RMSE}\;(\mathrm{g}\,\mathrm{L}^{-1})$', fontsize=8)
        ax.spines[['top', 'right', 'left']].set_visible(False)
        ax.tick_params(axis='y', length=0)
        ax.grid(axis='x', color='#E2E8EC', lw=.5)
        ax.set_axisbelow(True)
        ax.scatter([], [], marker='o', s=20, facecolors='white', edgecolors='#536979', label='Mechanistic' if lang=='en' else '机理模型')
        ax.scatter([], [], marker='o', s=18, color='#B26527', label='Hybrid' if lang=='en' else '混合模型')
        ax.legend(loc='lower center', bbox_to_anchor=(.5, 1.04), ncol=2, frameon=False,
                  prop=_font(lang) if lang=='zh' else {'size':7.5}, columnspacing=1.0, handletextpad=.4)
        fig.text(.5,.955,'DS1 fit: all four states' if lang=='en' else 'DS1 拟合：全部四个状态',
                 ha='center',va='top',fontsize=8,fontweight='bold',fontproperties=_font(lang))
        fig.text(.5,.025,'Luna et al. (2021), Table 4' if lang=='en' else 'Luna 等（2021）表 4',
                 ha='center',fontsize=6.8,color='#4B5963',fontproperties=_font(lang))
        for ext in ('pdf','svg','png'):
            fig.savefig(out / (stem+'.'+ext),dpi=400)
        plt.close(fig)
    csv_path=out/'luna2021_table4_fit.csv'
    with csv_path.open('w',encoding='utf-8',newline='') as stream:
        writer=csv.writer(stream);writer.writerow(['state','mechanistic_rmse_g_per_L','hybrid_rmse_g_per_L'])
        writer.writerows([(state,f'{mech:.4f}',f'{hybrid:.4f}') for state,mech,hybrid in DATA])
    qa=audit_vector(out/(stem+'.pdf'),printed_width_mm=89)
    if qa['issues']:raise ValueError('Compact fit plot failed final-size checks: '+str(qa['issues']))
    report={'width_mm':89,'height_mm':64,'language':lang,'source_doi':DOI,
            'source_text_sha256':_sha(source_text),'locator':spec['locator'],
            'all_equations_latex':True,'math_labels':[r'$X_r$',r'$C$',r'$N$',r'$P$',r'$\mathrm{RMSE}\;(\mathrm{g}\,\mathrm{L}^{-1})$'],
            'data':[{'state':state,'mechanistic_rmse_g_per_L':mech,'hybrid_rmse_g_per_L':hybrid} for state,mech,hybrid in DATA],
            'data_sha256':_sha(csv_path),'data_integrity':'All four reported Table 4 RMSEs; DS1 fitting, not independent DS2 validation. No error bars or replicate tests inferred.',
            'source_caption_discrepancy':'The original Table 4 caption incorrectly repeats a parameter-table title; its RMSE/R2 columns and Results paragraph identify these as fit errors.',
            'qa':qa,'scientific_approval':False,'visual_status':'PENDING'}
    _write(out/(stem+'.manifest.json'),report)
    _write(out/(stem+'.math.json'),{'latex':report['math_labels']})
    return report
