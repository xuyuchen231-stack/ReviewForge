% Controlled renderer. Python verifies every value/source binding before launch.
% No model code execution, interpolation, manufactured data or confidence bands.
folder = fileparts(mfilename('fullpath'));
spec = jsondecode(fileread(fullfile(folder,'plot_spec.json')));
if ~isfield(spec,'width_mm'),spec.width_mm=183;end
if ~isfield(spec,'height_mm'),spec.height_mm=100;end
if ~isfield(spec,'baseline_label'),spec.baseline_label='Baseline';end
if ~isfield(spec,'value_label'),spec.value_label='Model';end
if ~strcmp(spec.kind,'paired_comparison')
    error('Only source-bound paired comparisons are supported by this adapter');
end
dataPath=fullfile(folder,spec.data.path);
if endsWith(dataPath,'.json')
    rows=jsondecode(fileread(dataPath));
    baseline=arrayfun(@(r)str2double(string(r.baseline)),rows);
    values=arrayfun(@(r)str2double(string(r.value)),rows);
    labels=string({rows.category});
else
    rows=readtable(dataPath,'TextType','string');
    baseline=double(rows.baseline);values=double(rows.value);labels=rows.category;
end
n=numel(values);two=isfield(spec,'show_relative_change') && spec.show_relative_change;
fig=figure('Visible','off','Units','centimeters','Position',[1 1 spec.width_mm/10 spec.height_mm/10],...
    'Color','white','Renderer','painters');
cleanup=onCleanup(@()delete(fig(isgraphics(fig))));
set(fig,'PaperUnits','centimeters','PaperSize',[spec.width_mm spec.height_mm]/10,...
    'PaperPosition',[0 0 spec.width_mm spec.height_mm]/10);
if two
    ax1=axes(fig,'Position',[.10 .23 .36 .51]);
else
    ax1=axes(fig,'Position',[.12 .23 .82 .51]);
end
hold(ax1,'on');y=1:n;
for k=1:n
    plot(ax1,[baseline(k) values(k)],[y(k)-.08 y(k)+.08],'-','Color',[.7 .75 .8]);
end
h1=scatter(ax1,baseline,y-.08,25,'o','MarkerEdgeColor',[.35 .4 .45],'DisplayName',spec.baseline_label);
h2=scatter(ax1,values,y+.08,25,'d','filled','MarkerFaceColor',[0 .45 .7],'DisplayName',spec.value_label);
set(ax1,'YTick',y,'YTickLabel',labels,'YDir','reverse','FontSize',8,'Box','off');
ylim(ax1,[.5 n+.5]);xlim(ax1,[0 max([baseline(:);values(:)])*1.2]);
xlabel(ax1,spec.metric+" ("+spec.unit+")",'Interpreter','none');
title(ax1,'a  Reported state-specific errors','FontSize',9);
key=legend(ax1,[h1 h2],'Orientation','horizontal','Box','off','AutoUpdate','off');
set(key,'Units','normalized','Position',[.10 .80 .40 .07]);
axesList=ax1;
if two
    ax2=axes(fig,'Position',[.61 .23 .36 .51]);
    reduction=100*(baseline-values)./baseline;
    barh(ax2,y,reduction,.5,'FaceColor',[0 .45 .7]);
    set(ax2,'YTick',y,'YTickLabel',labels,'YDir','reverse','FontSize',8,'Box','off');
    ylim(ax2,[.5 n+.5]);xlim(ax2,[min(0,min(reduction))-5 max(0,max(reduction))*1.2+5]);
    xlabel(ax2,'Reduction relative to baseline (%)');title(ax2,'b  State-specific reduction','FontSize',9);
    axesList=[ax1 ax2];
end
annotation(fig,'textbox',[.05 .91 .9 .08],'String',spec.title,'EdgeColor','none','FontSize',10,'FontWeight','bold','Interpreter','none');
annotation(fig,'textbox',[.05 .03 .9 .13],'String',{spec.comparison_group; 'Reported data; no uncertainty intervals inferred. Rendering is not scientific approval.'},'EdgeColor','none','FontSize',7,'Interpreter','none');
drawnow;
% Outside legends can silently resize only one peer axes. Restore the intended
% inner plot rectangles after legend layout, then measure the final renderer.
if two
    set(ax1,'Units','normalized','PositionConstraint','innerposition','Position',[.10 .23 .36 .51]);
    set(ax2,'Units','normalized','PositionConstraint','innerposition','Position',[.61 .23 .36 .51]);
end
drawnow;
positions=zeros(numel(axesList),4);
for k=1:numel(axesList)
    set(axesList(k),'Units','points');positions(k,:)=get(axesList(k),'Position');
end
if two && any(max(positions(:,2:4),[],1)-min(positions(:,2:4),[],1)>1.5)
    error('Scientific plot-area alignment exceeds tolerance');
end
fid=fopen(fullfile(folder,'panel_alignment.json'),'w');
fprintf(fid,'%s',jsonencode(struct('status','PASS','tolerance_pt',1.5,'axes_rectangles_pt',positions,'scope','Geometry only, no visual or scientific approval')));fclose(fid);
print(fig,fullfile(folder,'figure.pdf'),'-dpdf','-painters');
print(fig,fullfile(folder,'figure.svg'),'-dsvg','-painters');
print(fig,fullfile(folder,'figure.png'),'-dpng','-r600');
