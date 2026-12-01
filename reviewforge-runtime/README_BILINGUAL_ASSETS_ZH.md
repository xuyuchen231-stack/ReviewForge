# 翻译、可移植导出、文献扩充与科研图

这些是正式运行流程中的通用模块，不依赖某份任务缓存或个人绝对路径。
所有已有写作/审核计数、拒绝记录和已接受内容继续保留。模块不授予额外审核次数。

## 翻译

`translation_workflow.py` 对新请求先翻译完整语义窗口，不因数字、公式或引用多就
先切成碎片。相邻窗口仅在句子跨边界时作为只读上下文提供给原有复核；不成为新的
审核对象。MSE/RMSE术语修复和可由原文明示确定的少量表面修复在独立复核前完成，
修复本身不代表接受。原有尚未应用的请求按原始提示、载荷和哈希续接；最新或显式
拒绝优先于旧的通过缓存。原有两次写作/两次复核总上限不变。

## 双语Overleaf导出

中文生成并编译后，`autonomous_delivery._compact_publication` 自动调用
`portable_export.package_bilingual`，成果归档使用这个实际验证过的ZIP。

导出器仅替换字体前导声明，保留 `\begin{document}` 之后的全部字节；仅复制引用
的依赖、未修改的免费字体及许可证。两份入口分别用XeLaTeX独立编译，检查字体嵌入、
缺字、引用、溢出、页面边界和实际分栏。中文分栏按左右区域的字符量衡量，避免把
正常短汉字行误判成无分栏。缓存绑定原稿、依赖、字体和导出器哈希；损坏或未完成的
缓存会明确失败，不反复编译或发布旧文件。

字体缓存通过 `RF_PORTABLE_FONTS` 指定；Windows默认位于用户的
`%LOCALAPPDATA%/ReviewForge/fonts/v1`。首次使用可从完整免费字体包安装：

```powershell
python portable_export.py --install-fonts PATH_TO_FREE_FONT_BUNDLE
python portable_export.py PATH_TO_BILINGUAL_OUTPUT
```

包必须符合 `resources/portable_fonts_manifest.json` 中的全部字体及原许可证哈希。
使用Fandol、TeX Gyre和Latin Modern，不打包商业Windows字体；不静默下载或购买字体。
缺失依赖会提供明确原因。保留编译证据，后续清理不会破坏导出缓存。

`CLEAN_COMPILE_PASS_VISUAL_REVIEW_REQUIRED` 表示技术打包通过；它不生成科学、翻译、
作者或目视通过记录。字体替换可能改变换行，仍须查看两份实际PDF。编译进程及其
子进程受时限约束，非交互环境禁用MiKTeX自动安装，错误不会变成无限等待。

## 文献扩充

在工作目录放入 `literature_discovery.json`，指定与综述范围相符的种子综述/原始研究：

```json
{"seed_dois":["10.3390/pr12081635","10.3390/fermentation9100922"],"max_records":180}
```

正式 `reviewforge_v4.collect_literature` 会调用有界参考文献追踪，缓存Crossref注册
响应，生成独立的 `literature_candidates.json/.csv`。它不把候选直接塞进正文或
参考文献表，不将标题关键词视作科学相关性审查。注册服务429单独记入
`metadata_wait.json`；等待期不探测、不清零，不影响模型账号的周期记录。

按问题筛选直接发酵证据与邻近方法，阅读原始文献并补齐现有证据矩阵后，才能在原有
写作/复核流程中使用。重点补动态训练、生理/群体、GSMM/dFBA、可观测性、实验设计、
尺度迁移、在线估计/控制的实际比较，而非按年份或引用数量堆文章。

交付记录区分候选数、实际引用数、未引用条目和有定位原文的引用；不将元数据
计数当作综述质量通过。可在 `reference_policy.json` 中声明用户要求，例如：

```json
{"minimum_cited":60,"enforce":true}
```

60只是可配置的规划示例，不是所有期刊的统一要求。配置会随新运行快照保留。
原有完整的科学质量检查继续适用，定位到原文也不等于已证明所有论断。

## 自动科研绘图

`publication_figure_plan.json` 的 `layout: "scientific_plot"` 会通过现有图件插入
流程调用 `scientific_plotting.py`。默认Python/Matplotlib；本机已安装且可用的MATLAB
可选。`RF_MATLAB_EXE` 可以指定可执行文件。Origin当前无实现，不能报告成可用。

定量图必须提供CSV/JSON、数值对应的原文记录/列号、DOI或实验来源、量纲、数据划分
和比较条件。不同任务/量纲/拟合与独立验证不得混成排名；不生成不存在的轨迹、误差
带或置信区间。不调用付费绘图API。输出PDF、SVG、600dpi PNG、数据、可独立运行的
Python脚本或MATLAB模板以及哈希清单；源码包只包含所需证据摘录，不复制整篇私人论文。

真实公开表格示例：

```powershell
python scientific_plotting.py examples/scientific_plot_luna2021/plot.json --output PATH
python scientific_plotting.py --backends
```

示例重绘Luna等(2021)Table4的四个DS1拟合RMSE，并计算同一状态相对机理模型的
变化；不冒充DS2独立验证。科研数据板保留足够尺寸供坐标、图例和数据阅读；原有
简图尺寸限制不变。最终实测字号、边界、面板对齐和原有图审继续适用。
