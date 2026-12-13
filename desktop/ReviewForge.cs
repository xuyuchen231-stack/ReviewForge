using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;

namespace ReviewForgeDesktop
{
    internal static class Program
    {
        [STAThread]
        private static void Main(string[] args)
        {
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            using (Dashboard dashboard = new Dashboard())
            {
                if (args.SequenceEqual(new[] { "--self-test" }))
                {
                    Environment.ExitCode = dashboard.SelfTest() ? 0 : 1;
                    return;
                }
                Application.Run(dashboard);
            }
        }
    }

    internal sealed class Dashboard : Form
    {
        private static readonly Color Ink = Color.FromArgb(30, 39, 54);
        private static readonly Color Muted = Color.FromArgb(78, 91, 110);
        private static readonly Color Accent = Color.FromArgb(0, 102, 100);
        private const string PythonDocs = "https://www.python.org/downloads/windows/";
        private const string TexDocs = "https://miktex.org/download";
        private readonly JavaScriptSerializer json = new JavaScriptSerializer();
        private readonly string runtime = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "reviewforge-runtime");
        private readonly string settings = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "ReviewForge", "desktop.json");
        private readonly TextBox topic = new TextBox();
        private readonly TextBox manuscript = new TextBox();
        private readonly TextBox literature = new TextBox();
        private readonly TextBox config = new TextBox();
        private readonly TextBox interpreter = new TextBox();
        private readonly Label status = Body("尚未选择任务");
        private readonly Label phase = Body("打开任务后查看阶段、已接收单元和用量。");
        private readonly Label usage = Body("输入 —     输出 —\r\n缓存复用 —     用量未知 —");
        private readonly Label checkpoint = Body("");
        private readonly Label environment = Body("首次运行需 Python 3.10+、PyMuPDF 和 XeLaTeX。");
        private readonly Label notice = Body("");
        private readonly ProgressBar progress = new ProgressBar();
        private readonly Timer timer = new Timer { Interval = 8000 };
        private readonly Button run = Button("开始新综述", true);
        private readonly Button resume = Button("继续此任务", true);
        private readonly Button open = Button("打开任务", false);
        private readonly Button save = Button("导出 PDF 与 Overleaf", false);
        private readonly Button folder = Button("打开任务目录", false);
        private readonly Button check = Button("检查运行环境", false);
        private string activeJob = "";
        private bool busy;
        private bool active;
        private bool complete;

        internal Dashboard()
        {
            Text = "ReviewForge";
            Font = new Font("Microsoft YaHei UI", 9F);
            BackColor = Color.FromArgb(240, 244, 247);
            ForeColor = Ink;
            MinimumSize = new Size(850, 640);
            Size = new Size(1090, 760);
            StartPosition = FormStartPosition.CenterScreen;
            BuildLayout();
            LoadSettings();
            UpdateButtons();
            run.Click += async delegate { await StartReview(); };
            resume.Click += async delegate { await Act("resume", null); };
            open.Click += async delegate { await OpenJob(); };
            save.Click += async delegate { await Export(); };
            folder.Click += delegate { if (Directory.Exists(activeJob)) Process.Start("explorer.exe", Quote(activeJob)); };
            check.Click += async delegate { await CheckEnvironment(); };
            // A completed job has already passed a full local replay. Opening
            // it again or exporting still revalidates the bound artifacts.
            timer.Tick += async delegate { if (!complete) await RefreshStatus(); };
            Shown += async delegate { timer.Start(); await RefreshStatus(); };
            FormClosed += delegate { timer.Dispose(); };
        }

        private static Label Body(string text)
        {
            return new Label { Text = text, AutoSize = true, ForeColor = Muted, Margin = new Padding(0, 4, 0, 8) };
        }

        private static Label Heading(string text, float size)
        {
            return new Label { Text = text, AutoSize = true, ForeColor = Ink,
                Font = new Font("Microsoft YaHei UI", size, FontStyle.Bold), Margin = new Padding(0, 2, 0, 8) };
        }

        private static Button Button(string text, bool primary)
        {
            Button button = new Button { Text = text, AutoSize = true, MinimumSize = new Size(104, 34),
                Padding = new Padding(8, 0, 8, 0), Margin = new Padding(0, 0, 8, 7),
                FlatStyle = FlatStyle.Flat, BackColor = primary ? Accent : Color.White,
                ForeColor = primary ? Color.White : Ink, UseVisualStyleBackColor = false };
            button.FlatAppearance.BorderColor = primary ? Accent : Color.FromArgb(182, 195, 207);
            return button;
        }

        private static FlowLayoutPanel Actions(params Control[] controls)
        {
            FlowLayoutPanel line = new FlowLayoutPanel { AutoSize = true, Dock = DockStyle.Fill, Margin = Padding.Empty };
            line.Controls.AddRange(controls);
            return line;
        }

        private static TableLayoutPanel Card()
        {
            TableLayoutPanel card = new TableLayoutPanel { Dock = DockStyle.Fill, AutoSize = true,
                AutoScroll = true, ColumnCount = 1, BackColor = Color.White, Padding = new Padding(19, 14, 19, 14) };
            card.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
            return card;
        }

        private static void AddRow(TableLayoutPanel panel, Control control)
        {
            panel.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            panel.Controls.Add(control, 0, panel.RowCount++);
        }

        private void BuildLayout()
        {
            TableLayoutPanel root = new TableLayoutPanel { Dock = DockStyle.Fill, ColumnCount = 1,
                RowCount = 3, Padding = new Padding(22, 16, 22, 12) };
            root.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            root.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
            root.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            Controls.Add(root);
            TableLayoutPanel header = new TableLayoutPanel { Dock = DockStyle.Fill, AutoSize = true, ColumnCount = 1 };
            AddRow(header, Heading("ReviewForge", 24F));
            AddRow(header, Body("本地科研写作工作台"));
            root.Controls.Add(header, 0, 0);

            TableLayoutPanel columns = new TableLayoutPanel { Dock = DockStyle.Fill, ColumnCount = 2, RowCount = 1 };
            columns.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 51));
            columns.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 49));
            columns.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
            root.Controls.Add(columns, 0, 1);
            TableLayoutPanel input = Card(), monitor = Card();
            columns.Controls.Add(input, 0, 0);
            columns.Controls.Add(monitor, 1, 0);

            AddRow(input, Heading("新建综述", 14F));
            AddRow(input, Body("研究主题"));
            topic.Dock = DockStyle.Fill;
            AddRow(input, topic);
            Picker(input, "稿件（可选）", manuscript, "选择文件", delegate { PickFile(manuscript, false, "稿件|*.tex;*.pdf;*.docx;*.md;*.txt|所有文件|*.*"); });
            Picker(input, "参考文献（可选）", literature, "选择文件", delegate { PickFile(literature, true, "文献|*.pdf;*.tex;*.bib;*.docx;*.xml;*.md;*.txt|所有文件|*.*"); });
            Picker(input, "本机免费 API 配置（.env）", config, "选择配置", delegate { PickFile(config, false, "本机配置|*.env|所有文件|*.*"); });
            Picker(input, "Python 解释器（可选）", interpreter, "选择 Python", delegate { PickFile(interpreter, false, "Python|python.exe|可执行文件|*.exe"); });
            AddRow(input, Actions(run, check));
            AddRow(input, environment);
            LinkLabel help = new LinkLabel { Text = "Python 下载      XeLaTeX 下载", AutoSize = true };
            help.Links.Add(0, 9, PythonDocs);
            help.Links.Add(15, 10, TexDocs);
            help.LinkClicked += delegate(object sender, LinkLabelLinkClickedEventArgs e) {
                Process.Start(new ProcessStartInfo((string)e.Link.LinkData) { UseShellExecute = true });
            };
            AddRow(input, help);

            AddRow(monitor, Heading("任务状态", 14F));
            status.Font = new Font("Microsoft YaHei UI", 11F, FontStyle.Bold);
            AddRow(monitor, status);
            AddRow(monitor, phase);
            progress.Dock = DockStyle.Fill;
            progress.Height = 9;
            progress.Margin = new Padding(0, 3, 0, 13);
            AddRow(monitor, progress);
            AddRow(monitor, Actions(open, resume));
            AddRow(monitor, Heading("已记录的 token 用量", 12F));
            AddRow(monitor, usage);
            AddRow(monitor, Body("用量只统计当前任务账本中已记录的请求。"));
            AddRow(monitor, Heading("交付文件", 12F));
            AddRow(monitor, Actions(save, folder));
            AddRow(monitor, checkpoint);
            AddRow(monitor, notice);
            monitor.SizeChanged += delegate {
                foreach (Label label in new[] { phase, usage, checkpoint, notice }) label.MaximumSize = new Size(Math.Max(200, monitor.Width - 55), 0);
            };
            input.SizeChanged += delegate { environment.MaximumSize = new Size(Math.Max(200, input.Width - 55), 0); };
            Label privacy = Body("文件与配置保存在本机。执行时，配置的免费 API 会收到处理所需的内容，公开文献服务会收到检索词。");
            root.Controls.Add(privacy, 0, 2);
        }

        private static void Picker(TableLayoutPanel parent, string label, TextBox value, string action, EventHandler handler)
        {
            AddRow(parent, Body(label));
            TableLayoutPanel row = new TableLayoutPanel { Dock = DockStyle.Fill, AutoSize = true,
                ColumnCount = 2, RowCount = 1, Margin = Padding.Empty };
            row.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
            row.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
            value.Dock = DockStyle.Fill;
            value.Margin = new Padding(0, 4, 5, 3);
            Button control = Button(action, false);
            control.Click += handler;
            row.Controls.Add(value, 0, 0);
            row.Controls.Add(control, 1, 0);
            AddRow(parent, row);
        }

        private void PickFile(TextBox value, bool multiple, string filter)
        {
            using (OpenFileDialog dialog = new OpenFileDialog { Multiselect = multiple, Filter = filter, CheckFileExists = true })
                if (dialog.ShowDialog(this) == DialogResult.OK)
                {
                    value.Text = string.Join("|", dialog.FileNames);
                    if (value == interpreter || value == config) SaveSettings();
                }
        }

        private void LoadSettings()
        {
            try
            {
                if (!File.Exists(settings)) return;
                var saved = json.Deserialize<Dictionary<string, object>>(File.ReadAllText(settings));
                activeJob = Value(saved, "job");
                interpreter.Text = Value(saved, "python");
                config.Text = Value(saved, "config");
            }
            catch (Exception ex)
            {
                if (!(ex is IOException || ex is ArgumentException || ex is UnauthorizedAccessException)) throw;
                notice.Text = "无法读取本机界面设置。";
            }
        }

        private void SaveSettings()
        {
            try
            {
                Directory.CreateDirectory(Path.GetDirectoryName(settings));
                File.WriteAllText(settings, json.Serialize(new { job = activeJob, python = interpreter.Text.Trim(), config = config.Text.Trim() }), Encoding.UTF8);
            }
            catch (Exception ex)
            {
                if (!(ex is IOException || ex is UnauthorizedAccessException)) throw;
                notice.Text = "无法保存界面设置。任务检查点仍由运行时管理。";
            }
        }

        private static string Value(IDictionary<string, object> row, string name)
        {
            object value;
            return row.TryGetValue(name, out value) ? Convert.ToString(value) : "";
        }

        private static string Count(IDictionary<string, object> row, string name)
        {
            long n;
            return long.TryParse(Value(row, name), out n) ? n.ToString("N0") : "—";
        }

        private static bool Flag(IDictionary<string, object> row, string name)
        {
            return string.Equals(Value(row, name), "true", StringComparison.OrdinalIgnoreCase);
        }

        internal static string Quote(string value)
        {
            StringBuilder result = new StringBuilder("\"");
            int slashes = 0;
            foreach (char c in value)
            {
                if (c == '\\') { slashes++; continue; }
                result.Append('\\', c == '"' ? 2 * slashes + 1 : slashes);
                result.Append(c);
                slashes = 0;
            }
            result.Append('\\', 2 * slashes);
            return result.Append('"').ToString();
        }

        private async Task<Dictionary<string, object>> Request(Dictionary<string, object> data)
        {
            string bridge = Path.Combine(runtime, "desktop_bridge.py");
            if (!File.Exists(bridge)) throw new InvalidOperationException("安装目录缺少 ReviewForge 运行时。");
            string selectedPython = interpreter.Text.Trim();
            string launcher = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Windows), "py.exe");
            bool useLauncher = selectedPython.Length == 0 && File.Exists(launcher);
            ProcessStartInfo info = new ProcessStartInfo {
                FileName = useLauncher ? launcher : (selectedPython.Length == 0 ? "python.exe" : selectedPython),
                Arguments = (useLauncher ? "-3 " : "") + "-B -X utf8 " + Quote(bridge),
                WorkingDirectory = runtime, UseShellExecute = false, CreateNoWindow = true,
                RedirectStandardInput = true, RedirectStandardOutput = true, RedirectStandardError = true,
                StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8,
            };
            using (Process process = new Process { StartInfo = info })
            {
                try { process.Start(); }
                catch (System.ComponentModel.Win32Exception) { throw new InvalidOperationException("找不到 Python 3。请安装 Python 或在界面选择 python.exe。"); }
                Task<string> stdout = process.StandardOutput.ReadToEndAsync();
                Task<string> stderr = process.StandardError.ReadToEndAsync();
                // ASCII escaped JSON avoids Windows console code page loss for Chinese paths.
                string request = json.Serialize(data);
                StringBuilder escaped = new StringBuilder();
                foreach (char c in request) escaped.Append(c > 127 ? "\\u" + ((int)c).ToString("x4") : c.ToString());
                await process.StandardInput.WriteAsync(escaped.ToString());
                process.StandardInput.Close();
                Task both = Task.WhenAll(stdout, stderr);
                string action = Value(data, "action");
                bool verifies = action == "status" || action == "resume" || action == "export";
                if (verifies && await Task.WhenAny(both, Task.Delay(2500)) != both && !IsDisposed)
                {
                    status.Text = action == "export" ? "正在核验并导出文件" : "正在核验本地检查点";
                    phase.Text = "完整核验可能需要几分钟，请稍候。";
                }
                // Large incremental histories can exceed a minute per replay.
                // Export verifies twice and must never be killed mid-publication.
                if (action == "export") await both;
                else if (await Task.WhenAny(both, Task.Delay(TimeSpan.FromSeconds(verifies ? 600 : 65))) != both)
                {
                    try { if (!process.HasExited) process.Kill(); } catch (InvalidOperationException) { }
                    throw new InvalidOperationException("本地状态命令等待超时。请重新打开任务检查，避免重复启动。");
                }
                Dictionary<string, object> result;
                try { result = json.Deserialize<Dictionary<string, object>>(await stdout); }
                catch (ArgumentException) { throw new InvalidOperationException("运行时未返回状态。请检查 Python 环境或任务日志。"); }
                if (result == null) throw new InvalidOperationException("运行时未返回有效状态。");
                if (result.ContainsKey("error")) throw new InvalidOperationException(Value(result, "error"));
                return result;
            }
        }

        private async Task CheckEnvironment()
        {
            await Exclusive(async delegate {
                var result = await Request(new Dictionary<string, object> { { "action", "environment" } });
                environment.Text = string.Format("Python 3.10+ {0} · PyMuPDF {1} · XeLaTeX {2}\r\n缺少 PyMuPDF 时，在相同 Python 环境运行 python -m pip install PyMuPDF。",
                    Mark(result, "python_ok"), Mark(result, "pymupdf"), Mark(result, "xelatex"));
                SaveSettings();
            });
        }

        private static string Mark(IDictionary<string, object> row, string name) { return Flag(row, name) ? "已找到" : "缺少"; }

        private async Task StartReview()
        {
            if (string.IsNullOrWhiteSpace(topic.Text) || !File.Exists(config.Text.Trim()))
            {
                notice.Text = "请填写主题，并选择已配置免费的本机 .env 文件。";
                return;
            }
            await Exclusive(async delegate {
                var result = await Request(new Dictionary<string, object> {
                    { "action", "new" }, { "topic", topic.Text.Trim() }, { "env_file", config.Text.Trim() },
                    { "manuscript", manuscript.Text.Trim() },
                    { "literature", literature.Text.Split(new[] { '|' }, StringSplitOptions.RemoveEmptyEntries).Select(p => p.Trim()).ToArray() }
                });
                activeJob = Value(result, "job");
                complete = active = false;
                notice.Text = "";
                timer.Start();
                SaveSettings();
                await LoadStatus();
            });
        }

        private async Task OpenJob()
        {
            using (FolderBrowserDialog dialog = new FolderBrowserDialog {
                Description = "选择含 fresh_entry.json、reviewforge_entry.json 或 job.json 的任务目录",
                ShowNewFolderButton = false
            })
            {
                if (dialog.ShowDialog(this) != DialogResult.OK) return;
                if (!new[] { "fresh_entry.json", "reviewforge_entry.json", "job.json" }.Any(file => File.Exists(Path.Combine(dialog.SelectedPath, file))))
                {
                    notice.Text = "该目录没有可识别的新任务或正式准备的检查点。";
                    return;
                }
                activeJob = dialog.SelectedPath;
                active = complete = false;
                notice.Text = "";
                timer.Start();
                SaveSettings();
                await RefreshStatus();
            }
        }

        private async Task Export()
        {
            using (FolderBrowserDialog dialog = new FolderBrowserDialog { Description = "选择导出目录", ShowNewFolderButton = true })
                if (dialog.ShowDialog(this) == DialogResult.OK) await Act("export", dialog.SelectedPath);
        }

        private async Task Act(string action, string target)
        {
            await Exclusive(async delegate {
                var data = new Dictionary<string, object> { { "action", action }, { "job", activeJob } };
                if (target != null) data.Add("target", target);
                string previousPhase = phase.Text;
                notice.Text = "";
                var result = await Request(data);
                if (action == "export")
                {
                    if (Value(result, "status") != "EXPORTED") throw new InvalidOperationException("导出未确认。");
                    status.Text = "已核验交付文件";
                    phase.Text = previousPhase;
                    notice.Text = "已导出两份 PDF 和完整 Overleaf ZIP。\r\n" + target;
                }
                else if (Value(result, "status") == "COMPLETED" && result.ContainsKey("usage")) ShowSnapshot(result);
                else await LoadStatus();
            });
        }

        private async Task RefreshStatus()
        {
            if (activeJob.Length == 0 || busy) return;
            await Exclusive(LoadStatus);
        }

        private async Task LoadStatus()
        {
            var result = await Request(new Dictionary<string, object> { { "action", "status" }, { "job", activeJob } });
            ShowSnapshot(result);
        }

        private void ShowSnapshot(Dictionary<string, object> result)
        {
            active = Flag(result, "running");
            complete = Value(result, "status") == "COMPLETED";
            status.Text = complete ? "已核验交付文件" : active ? "正在运行" : "未运行 · 检查点保留";
            int total, accepted;
            int.TryParse(Value(result, "total"), out total);
            int.TryParse(Value(result, "accepted"), out accepted);
            progress.Value = total > 0 ? Math.Min(100, Math.Max(0, (int)(100.0 * accepted / total))) : 0;
            string stage = PhaseName(Value(result, "phase"));
            string outcome = PhaseName(Value(result, "status"));
            string units = Flag(result, "revision") ? "修订审核" : "工作单元";
            phase.Text = "阶段：" + stage + (stage == outcome ? "" : "\r\n状态：" + outcome) +
                         (total > 0 ? string.Format("\r\n已完成{0} {1} / {2}", units, accepted, total) : "");
            if (result.ContainsKey("translation_total"))
                phase.Text += "\r\n已通过翻译单元 " + Count(result, "translated") + " / " + Count(result, "translation_total");
            object raw;
            var tally = result.TryGetValue("usage", out raw) ? raw as IDictionary<string, object> : null;
            tally = tally ?? new Dictionary<string, object>();
            usage.Text = string.Format("输入 {0}     输出 {1}\r\n缓存复用 {2}     用量未知 {3}",
                Count(tally, "prompt_tokens"), Count(tally, "completion_tokens"),
                Count(tally, "cache_hits"), Count(tally, "unknown_charge_attempts"));
            checkpoint.Text = Value(result, "job");
        }

        private static string PhaseName(string raw)
        {
            switch (raw)
            {
                case "RESEARCH_PREPARATION": return "检索与证据准备";
                case "PREPARED": return "已准备";
                case "planning": return "规划";
                case "writing": return "写作";
                case "review": case "reviewing": return "审阅";
                case "delivery": return "翻译与交付";
                case "BLOCKED_PRESERVED": return "存在阻碍，已保留检查点";
                case "EXPORTED_PENDING_VISUAL_REVIEW": return "已编译，待版面核验";
                case "COMPLETED": return "完成";
                case "UNVERIFIED": return "交付文件尚未核验";
                case "NEEDS_ATTENTION": return "需要处理";
                case "REVIEWING_CHANGED_PASSAGES": return "审阅修改段落";
                case "TRANSLATING_GENUINE_CHANGES": return "翻译修改内容";
                default: return string.IsNullOrEmpty(raw) ? "等待记录" : raw;
            }
        }

        private async Task Exclusive(Func<Task> operation)
        {
            if (busy) return;
            busy = true;
            UpdateButtons();
            try { await operation(); }
            catch (Exception ex)
            {
                if (ex is OutOfMemoryException) throw;
                complete = false;
                if (activeJob.Length > 0)
                {
                    status.Text = "当前状态未确认";
                    phase.Text = "请重新打开任务核对。";
                }
                notice.Text = ex.Message;
            }
            finally { busy = false; if (!IsDisposed) UpdateButtons(); }
        }

        private void UpdateButtons()
        {
            run.Enabled = check.Enabled = open.Enabled = !busy;
            resume.Enabled = !busy && !active && !complete && activeJob.Length != 0;
            save.Enabled = !busy && complete;
            folder.Enabled = !busy && Directory.Exists(activeJob);
        }

        internal bool SelfTest()
        {
            bool initial = Controls.Count == 1 && !save.Enabled && !resume.Enabled &&
                Quote(@"C:\资料 路径\") == "\"C:\\资料 路径\\\\\"" &&
                Quote("a\"b") == "\"a\\\"b\"";
            ShowSnapshot(new Dictionary<string, object> {
                { "status", "COMPLETED" }, { "phase", "COMPLETED" }, { "revision", true },
                { "accepted", 3 }, { "total", 3 }, { "translated", 5 }, { "translation_total", 5 },
                { "usage", new Dictionary<string, object> { { "prompt_tokens", 97 }, { "completion_tokens", 31 } } }
            });
            UpdateButtons();
            return initial && save.Enabled && !resume.Enabled && progress.Value == 100 &&
                phase.Text.Contains("3 / 3") && phase.Text.Contains("5 / 5") &&
                usage.Text.Contains("97") && usage.Text.Contains("31");
        }
    }
}
