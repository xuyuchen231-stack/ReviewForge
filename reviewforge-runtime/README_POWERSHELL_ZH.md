# PowerShell 一条命令接续稿件任务

在 PowerShell 中运行：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "D:\ReviewForge\reviewforge-runtime\Run-ReviewForge.ps1" -JobDirectory "D:\Research\ReviewJob"
```

把两个路径换成本机的程序目录和已准备任务目录。无需另写 worker 或分阶段手动启动。
任务目录包含正式准备生成的 `job.json`，也可以包含绑定原任务和最终结果的
`reviewforge_entry.json`。现有 API 配置仍从原 `.env` 读取，不在命令或任务说明中填写密钥。

- **已完成**：核对本轮源稿、检查点、核验记录及文件哈希，显示中英文 PDF 与 Overleaf 源包；不再请求 API。
- **未完成**：冻结当前正式代码及所需证据工具，后台接续原检查点、翻译和导出。
- **正在运行**：使用原任务锁及相同后台入口，拒绝重复启动。
- **遇到问题**：保存原请求、累计用量、拒绝记录和预算；不重置额度、不换成旧版七章重构。

后台运行不依赖 PowerShell 窗口持续打开，不发送邮件、不关机。现有免费 TokenHarbor
账户配置和冷却记录沿用原流程，不启用付费模型或 APIMaster。

只检查状态和输入，不启动模型：

```powershell
.\Run-ReviewForge.ps1 -JobDirectory "D:\Research\ReviewJob" -Check
```

需要在当前窗口查看日志时：

```powershell
.\Run-ReviewForge.ps1 -JobDirectory "D:\Research\ReviewJob" -Foreground
```

默认自动寻找 Python 3；必要时可通过 `-Python "C:\Python310\python.exe"` 指定已安装依赖的解释器。
首次配置新电脑时，先安装 `requirements.txt` 中的依赖并配置 XeLaTeX；已有运行环境无需重复安装。

这个入口用于已有稿件检查点和已准备的增量任务。新题目仍需先准备稿件、文献证据与
源文件绑定的修改计划；缺少这些输入时会明确报缺失，不会把空任务送到模型、捏造证据
或偷偷改跑旧版流程。编译通过与实际视觉检查分别记录，未经检查的版面不会标为通过。

旧的 `run.py`、v4 批处理和九小时启动命令仅用于原有兼容工作区，不是此入口的回退路线。
