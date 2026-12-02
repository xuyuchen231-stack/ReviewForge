"""Compact, editable literature diagrams with actual LaTeX math-label source.

This controlled template depicts Luna2021's reported model; it does not infer
kinetics, data, trained weights or empirical validation from a diagram.
"""
import hashlib,json,os,re
from pathlib import Path
from reviewforge import atomic_json

EQUATIONS=[r'$\dot X_r=(r_g-D)X_r$',
 r'$\dot C=D(C_{\mathrm{in}}-C)-u_C X_r$',
 r'$u_C=q_C f_N+q_m+r_g/Y_{x/c}$',
 r'$\dot N=D(N_{\mathrm{in}}-N)-r_gX_r/Y_{x/n}$',
 r'$\dot P=q_p f_NX_r-DP$',
 r'$f_N=k_{fN}/(N+k_{fN})$']

def render_rate_closure(spec,root,output):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.patches import FancyBboxPatch,FancyArrowPatch,Circle,Ellipse,Rectangle
    from matplotlib.font_manager import FontProperties
    from figure_contract import audit_vector
    root=Path(root).resolve();source=(root/spec['source_file']).resolve()
    if (not source.is_relative_to(root) or not source.is_file() or not spec.get('locator')
        or spec.get('doi')!='10.3390/pr9091560' or not spec.get('quote')
        or spec['quote'] not in source.read_text(encoding='utf-8')):
        raise ValueError('Rate-closure diagram needs the exact located primary source')
    if not re.fullmatch(r'[a-z][a-z0-9_-]{1,60}',spec.get('id','')):raise ValueError('Invalid diagram identity')
    lang=spec.get('language','en')
    if lang not in ('en','zh'):raise ValueError('Supported diagram languages are English/Chinese')
    folder=Path(output);folder.mkdir(parents=True,exist_ok=True);stem=spec['id']+'.'+lang
    colors={'ink':'#223847','known':'#416C89','learned':'#B26527','line':'#B3C1CA','pale':'#ECF3F6'}
    font=None
    if lang=='zh':
        from figure_cjk_font import ensure_figure_cjk_font
        file=ensure_figure_cjk_font()
        font=FontProperties(fname=str(file))
    with plt.rc_context({'font.family':'sans-serif','font.sans-serif':['DejaVu Sans'],'font.size':7.5,'mathtext.fontset':'stix','pdf.fonttype':42,
        'svg.fonttype':'none','text.usetex':False}):
        fig=plt.figure(figsize=(183/25.4,94/25.4));ax=fig.add_axes([0,0,1,1]);ax.set(xlim=(0,1),ylim=(0,1));ax.axis('off')
        texts=[]
        def text(x,y,value,size=7.5,bold=False,ha='left',color=None):
            artist=ax.text(x,y,value,fontsize=size,fontweight='bold' if bold else 'normal',ha=ha,va='center',
                color=color or colors['ink'],fontproperties=font if lang=='zh' and not value.startswith('$') else None)
            texts.append(artist);return artist
        def arrow(start,stop,color=None,style='-|>'):
            ax.add_patch(FancyArrowPatch(start,stop,arrowstyle=style,mutation_scale=7,linewidth=.8,color=color or colors['known']))
        def box(x,y,w,h,fill=None):
            ax.add_patch(FancyBboxPatch((x,y),w,h,boxstyle='round,pad=0.004,rounding_size=.009',linewidth=.7,edgecolor=colors['line'],facecolor=fill or 'white'))
        text(.018,.952,'a  Continuous cultivation and carbon allocation' if lang=='en' else 'a  连续培养与碳分配',8.5,True)
        # Continuous tank: feed and harvest maintain volume; no fed-batch claim.
        tank=FancyBboxPatch((.06,.666),.105,.185,boxstyle='round,pad=0.01,rounding_size=.02',facecolor=colors['pale'],edgecolor=colors['known'],linewidth=1);ax.add_patch(tank)
        ax.plot([.112,.112],[.88,.70],color=colors['known'],lw=.8);ax.plot([.09,.135],[.74,.74],color=colors['known'],lw=.9)
        text(.026,.893,r'$C_{\mathrm{in}},\;N_{\mathrm{in}}$',7.7)
        arrow((.055,.875),(.085,.833));arrow((.17,.755),(.25,.755))
        text(.208,.825,'Harvest' if lang=='en' else '收获流',7.5,ha='center')
        text(.11,.625,r'$D=F/V$',8,ha='center');text(.245,.66,'Constant volume' if lang=='en' else '体积恒定',7.3,ha='center')
        # A compartment allocation, not a measured molecular pathway.
        ax.add_patch(Ellipse((.415,.756),.23,.18,facecolor='#FAF1E8',edgecolor=colors['learned'],linewidth=.8))
        for x,y in ((.42,.72),(.45,.75),(.40,.78)):ax.add_patch(Circle((x,y),.012,facecolor=colors['learned'],edgecolor='none'))
        text(.415,.872,'Intracellular storage' if lang=='en' else '细胞内储存',7.5,ha='center')
        text(.38,.74,r'$X_r$',9,ha='center');text(.47,.80,r'$P$',9,ha='center')
        arrow((.27,.755),(.30,.755));text(.27,.71,r'$C,N$',7.7,ha='center')
        box(.59,.656,.385,.224)
        text(.607,.847,'Model states and operating inputs' if lang=='en' else '模型状态与操作输入',8,True)
        text(.607,.783,r'$\mathbf{x}=(X_r,C,N,P)^{\mathsf{T}}$',8.4)
        text(.607,.718,r'$\mathbf{u}=(C_{\mathrm{in}},N_{\mathrm{in}},D)^{\mathsf{T}}$',8.4)
        ax.plot([.018,.982],[.59,.59],color=colors['line'],lw=.6)
        text(.018,.548,'b  Learned rates inside known balances' if lang=='en' else 'b  学习速率嵌入已知衡算',8.5,True)
        # Four reported layers of five nodes. Uniform links are topology only.
        input_y=[.435,.345,.255];layer_x=[.135,.205,.275,.345];hidden_y=[.452,.405,.358,.311,.264]
        for y in input_y:
            for yy in hidden_y:ax.plot([.078,layer_x[0]],[y,yy],color=colors['line'],lw=.3,zorder=1)
        for left,right in zip(layer_x,layer_x[1:]):
            for y in hidden_y:
                for yy in hidden_y:ax.plot([left,right],[y,yy],color=colors['line'],lw=.3,zorder=1)
        for yy in hidden_y:
            for y in input_y:ax.plot([layer_x[-1],.415],[yy,y],color=colors['line'],lw=.3,zorder=1)
        for label,y in zip((r'$C$',r'$N$',r'$D$'),input_y):
            ax.add_patch(Circle((.06,y),.016,facecolor=colors['pale'],edgecolor=colors['known'],lw=.7,zorder=2));text(.06,y,label,7.5,ha='center')
        for x in layer_x:
            for y in hidden_y:ax.add_patch(Circle((x,y),.009,facecolor='white',edgecolor=colors['known'],lw=.55,zorder=2))
        for label,y in zip((r'$r_g$',r'$q_C$',r'$q_p$'),input_y):
            ax.add_patch(Circle((.435,y),.022,facecolor='#FAF1E8',edgecolor=colors['learned'],lw=.7,zorder=2));text(.435,y,label,7.6,ha='center')
        arrow((.465,.35),(.51,.35),colors['learned'])
        text(.25,.207,'4 layers × 5 nodes; links are not fitted weights' if lang=='en' else '4 层 × 5 节点；连线不代表学习权重',6.8,ha='center')
        for y,equation in zip((.466,.406,.347,.288,.229,.170),EQUATIONS):text(.535,y,equation,8.1)
        text(.018,.112,'Training labels: fitted kinetics / simulated augmentation' if lang=='en' else '训练标签：动力学拟合 / 模拟扩充',7.3)
        text(.018,.058,'Measured concentrations are not measured intracellular fluxes.' if lang=='en' else '培养液浓度的实测值不等于细胞内通量的实测值。',7.3)
        text(.982,.058,'Luna et al. (2021)',6.8,ha='right')
        fig.canvas.draw();renderer=fig.canvas.get_renderer()
        for artist in texts:
            region=artist.get_window_extent(renderer)
            if not fig.bbox.contains(region.x0,region.y0) or not fig.bbox.contains(region.x1,region.y1):
                plt.close(fig);raise ValueError('Compact diagram text clipped; reflow without reducing font: '+artist.get_text())
        fig.savefig(folder/(stem+'.pdf'))
        fig.savefig(folder/(stem+'.svg'))
        fig.savefig(folder/(stem+'.png'),dpi=400)
        plt.close(fig)
    qa=audit_vector(folder/(stem+'.pdf'),printed_width_mm=183,max_area_fraction=.35)
    if qa['issues']:raise ValueError('Compact LaTeX figure failed final-size checks: '+str(qa['issues']))
    math={'equations':EQUATIONS,'format':'LaTeX math syntax rendered as vector glyphs','source_doi':spec['doi'],
        'note':'q_C denotes storage-directed carbon uptake. The actual PHA formation rate is q_p f_N; r_g is specific growth.',
        'notation_mapping':{'r_g':'NN1','q_C':'NN2','q_p':'NN3','q_m':'m_C (constant maintenance)',
            'Y_{x/c}':'growth biomass/carbon yield','Y_{x/n}':'growth biomass/nitrogen yield'},
        'source_locator':'Equations (1)–(11), (14)–(20); Results neural-network description',
        'source_discrepancy':'The published equation (18) uses X, m_S and Y_C, unlike the explicitly defined residual-biomass balance (2) and definitions (8)–(11). This redraw consistently uses the defined X_r, q_m and Y_{x/c}; it is a notation-normalized reconstruction, not a literal transcription of (18).',
        'network_topology_note':'The source reports 4 layers of 5 nodes with three inputs and three outputs. Internal connections are schematic, not learned weights.'}
    atomic_json(folder/(stem+'.math.json'),math)
    report={'width_mm':183,'height_mm':94,'all_equations_latex':True,'source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),
        'source_doi':spec['doi'],'locator':spec['locator'],'qa':qa,'scientific_approval':False,'visual_status':'PENDING','language':lang}
    atomic_json(folder/(stem+'.manifest.json'),report)
    return report
