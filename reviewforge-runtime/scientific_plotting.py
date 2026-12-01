"""Source-bound quantitative figures; no model-generated code or invented data.

Rendering is not scientific or visual approval. The existing manuscript figure
review must still judge the exact generated assets, captions and evidence.
"""
import argparse
import csv
from decimal import Decimal, InvalidOperation
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import re
import shutil
import sys
import os

def atomic_json(path,value):
    """Keep the editable Python bundle independent of the ReviewForge install."""
    path=Path(path);temporary=path.with_suffix(path.suffix+'.tmp')
    temporary.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    temporary.replace(path)

IDENT=re.compile(r'[a-z][a-z0-9_-]{1,60}')
HEX=re.compile(r'[0-9a-f]{64}')
NUMBER=re.compile(r'(?<![A-Za-z0-9_.])[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?')
KINDS={'paired_comparison','time_series'}
SOURCE_KINDS={'published_table','experimental_data','reported_predictions','simulation'}
EVALUATIONS={'fit','interpolation','held_out_batches','unseen_conditions','simulation','not_applicable'}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()


def _bound_file(root,row):
    name=row.get('path')
    if not isinstance(name,str) or Path(name).is_absolute() or '..' in Path(name).parts:
        raise ValueError('Scientific data/source paths must remain inside their declared root')
    path=(Path(root)/name).resolve()
    if not path.is_relative_to(Path(root).resolve()) or not path.is_file() or not HEX.fullmatch(str(row.get('sha256',''))) or sha(path)!=row['sha256']:
        raise ValueError('Scientific data/source file binding changed')
    return path


def backends():
    """Detect executables/modules, never infer that a commercial license works."""
    return {'python':{'available':importlib.util.find_spec('matplotlib') is not None,'implemented':True},
            'matlab':{'available':matlab_executable() is not None,'implemented':True,'license_verified':False},
            'origin':{'available':importlib.util.find_spec('originpro') is not None,'implemented':False,
                      'reason':'Origin automation is not silently substituted; configure an installed Origin adapter before selecting it.'}}

def matlab_executable():
    configured=os.environ.get('RF_MATLAB_EXE')
    if configured:return configured if Path(configured).is_file() else None
    found=shutil.which('matlab')
    if found:return found
    roots=[Path(os.environ.get('ProgramFiles',r'C:\Program Files'))/'MATLAB'] if os.name=='nt' else []
    return next((str(path) for root in roots for path in sorted(root.glob('R*/bin/matlab.exe'),reverse=True) if path.is_file()),None)


def validate_spec(spec,root):
    if spec.get('schema')!=1 or not IDENT.fullmatch(str(spec.get('id',''))) or spec.get('kind') not in KINDS:
        raise ValueError('Invalid source-bound scientific plot specification')
    if not all(isinstance(spec.get(k),str) and spec[k].strip() for k in ('conclusion','title','metric','unit','comparison_group')):
        raise ValueError('A scientific claim, metric, units and comparable protocol are required')
    evaluation=spec.get('evaluation_kind')
    if evaluation not in EVALUATIONS or spec.get('uncertainty') not in ('not_reported','not_applicable'):
        raise ValueError('Declare the evaluation regime and uncertainty; intervals may not be invented')
    if spec['kind']=='time_series' and not all(spec.get(k) for k in ('x_label','x_unit')):
        raise ValueError('Time-series coordinate meaning and units must be explicit')
    if not 80<=spec.get('width_mm',183)<=190 or not 50<=spec.get('height_mm',100)<=240:
        raise ValueError('Set an explicit journal-sized figure')
    data=_bound_file(root,spec.get('data',{}))
    if data.suffix.lower()=='.csv':
        with data.open(encoding='utf-8-sig',newline='') as stream:rows=list(csv.DictReader(stream))
    elif data.suffix.lower()=='.json':
        rows=json.loads(data.read_text(encoding='utf-8'))
    else:raise ValueError('Only explicit CSV/JSON source tables are accepted')
    if not isinstance(rows,list) or not rows or len(rows)>100000 or any(not isinstance(r,dict) for r in rows):
        raise ValueError('Complete source rows required; no automatic exclusion or downsampling')
    sources={}
    for source in spec.get('sources',[]):
        key=source.get('id');quote=source.get('quote')
        if not isinstance(key,str) or not IDENT.fullmatch(key) or key in sources or source.get('kind') not in SOURCE_KINDS:
            raise ValueError('Distinct source identities and data kinds are required')
        path=_bound_file(root,source)
        if not isinstance(quote,str) or not quote or quote not in path.read_text(encoding='utf-8') or not source.get('locator'):
            raise ValueError('Each data source needs an exact excerpt and locator')
        if source['kind'] in ('published_table','reported_predictions') and not re.fullmatch(r'10\.\d{4,9}/\S+',str(source.get('doi','')),re.I):
            raise ValueError('Published data require their DOI identity')
        if source.get('comparison_group')!=spec['comparison_group'] or source.get('unit')!=spec['unit'] or source.get('evaluation_kind')!=evaluation:
            raise ValueError('Different tasks, units or evaluation regimes require separate comparisons')
        if spec['kind']=='time_series' and source.get('x_unit')!=spec['x_unit']:
            raise ValueError('Source and plotted time/coordinate units differ')
        sources[key]=source
    if not sources:raise ValueError('Quantitative data cannot be drawn without their evidence')
    numeric=('baseline','value') if spec['kind']=='paired_comparison' else ('x','y')
    categories=[];series={}
    for row in rows:
        if row.get('source_id') not in sources:raise ValueError('Every row must reference an existing source')
        source=sources[row['source_id']];record=row.get('source_record')
        if not isinstance(record,str) or not record or record not in source['quote']:
            raise ValueError('Every numeric row requires its exact located source record')
        tokens=NUMBER.findall(record);columns=source.get('numeric_columns',{})
        for column in numeric:
            index=columns.get(column)
            if type(index) is not int or not 0<=index<len(tokens):raise ValueError('Explicit numeric source-column bindings required')
            try:value=Decimal(str(row[column]));expected=Decimal(tokens[index])
            except (KeyError,InvalidOperation,ValueError):raise ValueError('Invalid numeric source value')
            if not value.is_finite() or value!=expected:raise ValueError('Plot value differs from its exact source column')
        if row.get('unit',spec['unit'])!=spec['unit'] or row.get('comparison_group',spec['comparison_group'])!=spec['comparison_group']:
            raise ValueError('Heterogeneous row units/protocols cannot imply a common ranking')
        if spec['kind']=='paired_comparison':
            category=row.get('category')
            if not isinstance(category,str) or not category.strip() or category not in record or category in categories:
                raise ValueError('Use distinct source-bound comparison categories')
            categories.append(category)
            if spec.get('show_relative_change') and Decimal(str(row['baseline']))==0:
                raise ValueError('Relative change has an undefined zero denominator')
            if spec['metric'].upper() in ('RMSE','MSE','MAE') and min(float(row['baseline']),float(row['value']))<0:
                raise ValueError('Error magnitudes cannot be negative')
        else:
            name=row.get('series')
            if not isinstance(name,str) or not name:raise ValueError('Time-series identities required')
            x=float(row['x']);previous=series.setdefault(name,[])
            if previous and x<=previous[-1]:raise ValueError('Source time coordinates must be strictly increasing; no silent sorting/interpolation')
            previous.append(x)
    return {'rows':rows,'sources':sources,'data_file':data,'rows_used':len(rows),
            'rows_excluded':0,'evaluation_kind':evaluation}


def require_matplotlib_panel_alignment(fig,axes):
    """Measure rendered axes; equal peer panels cannot drift in physical space."""
    fig.canvas.draw();width,height=fig.get_size_inches()*72
    rectangles=[[a.get_position().x0*width,a.get_position().y0*height,
                 a.get_position().width*width,a.get_position().height*height] for a in axes]
    if len(rectangles)>1:
        for field in (1,2,3):
            if max(r[field] for r in rectangles)-min(r[field] for r in rectangles)>1.5:
                raise ValueError('Comparable plot-area geometry exceeds1.5pt alignment tolerance')
    renderer=fig.canvas.get_renderer();frame=fig.bbox
    texts=list(fig.texts)
    for axis in axes:
        texts.extend(list(axis.texts)+[axis.title,axis._left_title,axis._right_title,
                                     axis.xaxis.label,axis.yaxis.label])
        # Matplotlib retains locator ticks outside the view interval even though
        # draw() excludes them. Inspect only the labels that can actually draw.
        for coordinate,limits in ((axis.xaxis,axis.get_xlim()),(axis.yaxis,axis.get_ylim())):
            lower,upper=sorted(limits)
            for tick in coordinate.get_major_ticks()+coordinate.get_minor_ticks():
                if lower-1e-9<=tick.get_loc()<=upper+1e-9:texts.extend((tick.label1,tick.label2))
    for text in texts:
        if not text.get_visible() or not text.get_text().strip():continue
        box=text.get_window_extent(renderer)
        if box.x0<frame.x0-1 or box.y0<frame.y0-1 or box.x1>frame.x1+1 or box.y1>frame.y1+1:
            raise ValueError('Rendered scientific plot text is clipped: '+repr(text.get_text()))
    return {'status':'PASS','tolerance_pt':1.5,'axes_rectangles_pt':rectangles,
            'single_panel':len(rectangles)==1,'method':'Final Matplotlib renderer measurements; no visual or scientific approval'}


def _render_python(spec,loaded,folder):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    rows=loaded['rows'];paired=spec['kind']=='paired_comparison';two=paired and spec.get('show_relative_change',False)
    with plt.rc_context({'font.family':'DejaVu Sans','font.size':7.5,'axes.spines.top':False,
        'axes.spines.right':False,'axes.linewidth':.7,'pdf.fonttype':42,'ps.fonttype':42,
        'svg.fonttype':'none','text.usetex':False}):
        fig,axes=plt.subplots(1,2 if two else 1,figsize=(spec.get('width_mm',183)/25.4,spec.get('height_mm',100)/25.4),squeeze=False)
        axes=list(axes.flat);fig.subplots_adjust(left=.10,right=.97,bottom=.23,top=.74,wspace=.36)
        fig.text(.05,.95,spec['title'],fontsize=10,fontweight='bold',ha='left',parse_math=False)
        if paired:
            axis=axes[0];labels=[r['category'] for r in rows]
            baseline=[float(r['baseline']) for r in rows];values=[float(r['value']) for r in rows]
            for n,(before,after) in enumerate(zip(baseline,values)):
                axis.plot([before,after],[n-.09,n+.09],color='#BBC2C8',linewidth=1,zorder=1)
                axis.scatter(before,n-.09,s=22,facecolor='white',edgecolor='#637181',linewidth=1,zorder=3,label=spec.get('baseline_label','Baseline') if n==0 else None)
                axis.scatter(after,n+.09,s=22,marker='D',color='#0072B2',zorder=4,label=spec.get('value_label','Model') if n==0 else None)
                axis.annotate(f'{before:.4f}',(before,n-.09),xytext=(0,7),textcoords='offset points',fontsize=7,ha='center',va='bottom',color='#526170')
                axis.annotate(f'{after:.4f}',(after,n+.09),xytext=(0,-8),textcoords='offset points',fontsize=7,ha='center',va='top',color='#0072B2')
            axis.set_yticks(range(len(rows)),labels);axis.set_ylim(len(rows)-.5,-.5)
            maximum=max(baseline+values);axis.set_xlim(min(0,min(baseline+values)-maximum*.08),maximum*1.18)
            axis.set_xlabel(spec['metric']+' ('+spec['unit']+')',parse_math=False)
            axis.set_title(('a   ' if two else '')+'Reported '+spec['metric']+' ('+spec['evaluation_kind'].replace('_',' ')+')',loc='left',fontsize=8.5,pad=14)
            handles,text=axis.get_legend_handles_labels();fig.legend(handles,text,ncol=2,loc='upper left',bbox_to_anchor=(.10,.90),frameon=False,fontsize=7.5)
            if two:
                relative=[100*(a-b)/a for a,b in zip(baseline,values)];other=axes[1]
                other.barh(range(len(rows)),relative,height=.48,color='#0072B2')
                other.axvline(0,color='#637181',linewidth=.7)
                other.set_ylim(len(rows)-.5,-.5);other.set_yticks(range(len(rows)),labels)
                low=min(0,min(relative));high=max(0,max(relative));gap=max(5,(high-low)*.15)
                other.set_xlim(low-gap,high+gap)
                for n,value in enumerate(relative):other.text(value+(1.2 if value>=0 else -1.2),n,f'{value:.1f}%',va='center',ha='left' if value>=0 else 'right',fontsize=7.5)
                other.set_xlabel('Reduction relative to '+spec.get('baseline_label','baseline')+' (%)',parse_math=False)
                other.set_title('b   State-specific reduction',loc='left',fontsize=8.5,pad=14)
        else:
            axis=axes[0];groups={}
            for row in rows:groups.setdefault(row['series'],[]).append(row)
            for name,points in groups.items():
                x=[float(r['x']) for r in points];y=[float(r['y']) for r in points]
                kind=loaded['sources'][points[0]['source_id']]['kind']
                if kind=='experimental_data':axis.scatter(x,y,s=18,label=name)
                else:axis.plot(x,y,marker='o',markersize=3,linewidth=1.1,label=name)
            axis.set_xlabel(spec.get('x_label','Time')+' ('+spec.get('x_unit','h')+')',parse_math=False)
            axis.set_ylabel(spec['metric']+' ('+spec['unit']+')',parse_math=False)
            axis.legend(frameon=False,fontsize=7)
        for axis in axes:axis.grid(axis='x',color='#D9DFE4',linewidth=.5);axis.set_axisbelow(True)
        names=', '.join(source.get('display_name',source.get('citekey',key)) for key,source in loaded['sources'].items())
        fig.text(.05,.095,names+' | '+spec['comparison_group']+' | Uncertainty '+spec['uncertainty'].replace('_',' '),fontsize=7,parse_math=False)
        note='Reduction =100 × (baseline − model) / baseline; this plot does not establish transfer.' if two else spec['conclusion']
        fig.text(.05,.045,note,fontsize=7,parse_math=False)
        alignment=require_matplotlib_panel_alignment(fig,axes)
        atomic_json(folder/'panel_alignment.json',alignment)
        for extension in ('pdf','svg','png'):
            fig.savefig(folder/('figure.'+extension),dpi=600,metadata={'Creator':'ReviewForge scientific_plotting'} if extension=='pdf' else None)
        plt.close(fig)
    return {'backend':'python','matplotlib_version':matplotlib.__version__,'alignment':alignment}


def _render_matlab(spec,loaded,folder):
    from bounded_process import run_process_tree
    engine=matlab_executable()
    if not engine:raise RuntimeError('MATLAB executable is unavailable; no fallback or success is claimed')
    template=Path(__file__).with_name('scientific_plot_matlab.m')
    if not template.is_file():raise RuntimeError('The controlled MATLAB renderer is absent')
    shutil.copyfile(template,folder/'scientific_plot_matlab.m')
    path=str(folder/'scientific_plot_matlab.m').replace('\\','/').replace("'","''")
    result=run_process_tree([engine,'-batch',"run('"+path+"')"],cwd=folder,timeout=180)
    (folder/'matlab_stdout.txt').write_text((result.stdout or '')+'\n'+(result.stderr or ''),encoding='utf-8')
    if result.returncode:raise RuntimeError('MATLAB renderer or license failed; inspect its saved local log')
    if not all((folder/('figure.'+ext)).is_file() for ext in ('pdf','svg','png')):
        raise ValueError('MATLAB did not export every required scientific asset')
    geometry=json.loads((folder/'panel_alignment.json').read_text(encoding='utf-8'))
    if geometry.get('status')!='PASS':raise ValueError('MATLAB plot-area alignment failed')
    return {'backend':'matlab','license_verified_by_actual_render':True,'alignment':geometry}


def _pdf_qa(path,spec):
    import fitz
    with fitz.open(path) as document:
        if len(document)!=1:raise ValueError('Scientific figure must be one page')
        page=document[0];width=page.rect.width*25.4/72;height=page.rect.height*25.4/72
        if abs(width-spec.get('width_mm',183))>.5 or abs(height-spec.get('height_mm',100))>.5:
            raise ValueError('Scientific figure physical dimensions changed')
        spans=[s for b in page.get_text('dict')['blocks'] for line in b.get('lines',[]) for s in line['spans'] if s['text'].strip()]
        if not spans or min(s['size'] for s in spans)<5:raise ValueError('Scientific figure contains unreadably small PDF text')
        for span in spans:
            rectangle=fitz.Rect(span['bbox'])
            if not page.rect.contains(rectangle):raise ValueError('Scientific figure PDF text is clipped')
        return {'status':'PASS','width_mm':width,'height_mm':height,'minimum_rendered_font_pt':min(s['size'] for s in spans),
                'scope':'Geometry and readable text only; no scientific/visual approval'}


def render(spec,root,output):
    loaded=validate_spec(spec,root)
    backend=spec.get('backend','python');available=backends()
    if backend not in ('python','matlab') or not available[backend]['available']:
        raise RuntimeError('Requested plotting backend is unavailable or not implemented: '+str(backend))
    if backend=='matlab' and spec['kind']!='paired_comparison':
        raise ValueError('The MATLAB adapter currently supports exact paired comparisons; use Python for time-series data')
    renderer_files={'scientific_plotting.py':sha(__file__)}
    if backend=='matlab':
        renderer_files['scientific_plot_matlab.m']=sha(Path(__file__).with_name('scientific_plot_matlab.m'))
        renderer_files['bounded_process.py']=sha(Path(__file__).with_name('bounded_process.py'))
    binding=digest({'spec':spec,'renderer_files':renderer_files})
    folder=Path(output)/spec['id']/binding[:20];report_path=folder/'plot_manifest.json'
    if report_path.exists():
        previous=json.loads(report_path.read_text(encoding='utf-8'))
        if previous.get('binding')!=binding or previous.get('status')!='RENDERED_PENDING_REVIEW':raise ValueError('Invalid generated figure cache')
        if any(not (folder/name).is_file() or sha(folder/name)!=value for name,value in previous['outputs'].items()):raise ValueError('Generated figure cache changed')
        return dict(previous,cache_reused=True)
    if folder.exists():raise ValueError('Unfinished plot output exists; diagnose it before rendering again')
    folder.mkdir(parents=True)
    # Reproducible self-contained source bundle, not an opaque bitmap.
    shutil.copyfile(loaded['data_file'],folder/('source_data'+loaded['data_file'].suffix.lower()))
    local=json.loads(json.dumps(spec));local['data']['path']='source_data'+loaded['data_file'].suffix.lower()
    for source in local['sources']:
        original=_bound_file(root,source);target=folder/'sources'/(source['id']+'.txt');target.parent.mkdir(exist_ok=True)
        # Export only the exact table/data excerpt needed to reproduce the plot,
        # never an entire privately accessed paper or evidence registry.
        target.write_text(source['quote'],encoding='utf-8')
        source['original_source_sha256']=sha(original)
        source['path']='sources/'+target.name;source['sha256']=sha(target)
    atomic_json(folder/'plot_spec.json',local)
    shutil.copyfile(__file__,folder/'scientific_plotting.py')
    if backend=='matlab':shutil.copyfile(Path(__file__).with_name('bounded_process.py'),folder/'bounded_process.py')
    (folder/'plot.py').write_text("from pathlib import Path\nimport json\nfrom scientific_plotting import render\nroot=Path(__file__).resolve().parent\nprint(json.dumps(render(json.loads((root/'plot_spec.json').read_text(encoding='utf-8')),root,root/'reproduced'),ensure_ascii=False))\n",encoding='utf-8')
    result=_render_python(spec,loaded,folder) if backend=='python' else _render_matlab(spec,loaded,folder)
    qa=_pdf_qa(folder/'figure.pdf',spec)
    outputs={p.relative_to(folder).as_posix():sha(p) for p in sorted(folder.rglob('*')) if p.is_file()}
    report={'status':'RENDERED_PENDING_REVIEW','binding':binding,'directory':str(folder.resolve()),'backend':backend,
        'kind':spec['kind'],'spec_sha256':digest(spec),'renderer_files':renderer_files,'outputs':outputs,
        'rows_used':loaded['rows_used'],'rows_excluded':0,'source_ids':list(loaded['sources']),
        'evaluation_kind':spec['evaluation_kind'],'uncertainty':spec['uncertainty'],'conclusion':spec['conclusion'],
        'semantic_verification':False,'visual_status':'PENDING','cache_reused':False,'qa':qa,**result}
    atomic_json(report_path,report)
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('spec',nargs='?');parser.add_argument('--root');parser.add_argument('--output');parser.add_argument('--backends',action='store_true');args=parser.parse_args()
    if args.backends:print(json.dumps(backends(),ensure_ascii=False));raise SystemExit(0)
    if not args.spec or not args.output:parser.error('spec and --output are required')
    path=Path(args.spec).resolve();report=render(json.loads(path.read_text(encoding='utf-8')),args.root or path.parent,args.output)
    print(json.dumps(report,ensure_ascii=False))
