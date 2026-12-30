// Windows x64 bootstrap for the public build. Requires the system .NET Framework.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Net;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;

[assembly: AssemblyTitle("絵星☆放送部")]
[assembly: AssemblyProduct("絵星☆放送部")]
[assembly: AssemblyVersion("4.6.9.0")]
[assembly: AssemblyFileVersion("4.6.9.0")]

sealed class Launcher : Form
{
    const string VersionName = "4.6.9";
    const string Title = "絵星☆放送部  " + VersionName;
    const int MiB = 1024 * 1024;
    static readonly string Settings = Path.Combine(Environment.GetEnvironmentVariable("LOCALAPPDATA"), "HoshiRadio");
    static readonly string InstalledRecord = Path.Combine(Settings, "install-" + VersionName + ".txt");
    static readonly string Pending = Path.Combine(Settings, "pending-" + VersionName + ".txt");
    static string Base, installId;
    static string Home { get { return Path.Combine(Base, VersionName); } }
    static string Cache { get { return Path.Combine(Base, "downloads-" + VersionName); } }

    // Reject redirects on every existing component before creating folders or opening files.
    static bool Exists(string path, bool directory)
    {
        FileAttributes attrs;
        try { attrs = File.GetAttributes(path); }
        catch (FileNotFoundException) { return false; }
        catch (DirectoryNotFoundException) { return false; }
        if ((attrs & FileAttributes.ReparsePoint) != 0 ||
            ((attrs & FileAttributes.Directory) != 0) != directory)
            throw new InvalidDataException("位置包含链接或文件夹类型冲突，请选择普通本地文件夹。");
        return true;
    }

    static void CheckTree(string path)
    {
        string parent = Path.GetDirectoryName(path);
        if (parent != null) CheckTree(parent);
        Exists(path, true);
    }

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode)]
    static extern uint QueryDosDevice(string device, System.Text.StringBuilder target, int capacity);

    static string ParentFolder(string path)
    {
        if (String.IsNullOrWhiteSpace(path) || path.Length < 3 || path[1] != ':' || path[2] != '\\'
            || !Char.IsLetter(path[0]) || path.IndexOf(';') >= 0 || path.IndexOf('/', 3) >= 0)
            throw new InvalidDataException(@"请选择本地磁盘的完整路径，例如 D:\HoshiRadio。");
        if (path.Length == 3) path += "HoshiRadio";
        path = path.TrimEnd('\\');
        if (path.Length > 120)
            throw new InvalidDataException("路径过长，请选用不超过 120 个字符的上级文件夹。");
        if (path.Substring(3).Split('\\').Any(p => String.IsNullOrWhiteSpace(p) ||
            p.EndsWith(" ") || p.EndsWith(".") || p.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0)
            || !String.Equals(path, Path.GetFullPath(path), StringComparison.OrdinalIgnoreCase))
            throw new InvalidDataException("路径包含无效字符或相对路径，请重新选择。");
        var drive = new DriveInfo(path.Substring(0, 3));
        var device = new System.Text.StringBuilder(32768);
        if ((drive.DriveType != DriveType.Fixed && drive.DriveType != DriveType.Removable) || !drive.IsReady
            || QueryDosDevice(path.Substring(0, 2), device, device.Capacity) == 0
            || !device.ToString().StartsWith(@"\Device\", StringComparison.Ordinal)
            || device.ToString().Count(c => c == '\\') != 2)
            throw new InvalidDataException("所选本地磁盘不可用，请接入磁盘或重新选择。");
        CheckTree(path);
        return path;
    }

    static string ReadSmall(string file)
    {
        if (!Exists(file, false))
            throw new InvalidDataException("安装位置记录或程序文件不完整。");
        using (var stream = File.OpenRead(file))
        {
            CheckExclusiveFile(stream);
            if (stream.Length > 1024) throw new InvalidDataException("位置记录过长。");
            using (var reader = new StreamReader(stream, new System.Text.UTF8Encoding(false, true)))
                return reader.ReadToEnd();
        }
    }

    static string ReadLocation(string record, out string id)
    {
        string[] parts = ReadSmall(record).Split('\n');
        Guid key;
        if (parts.Length != 2 || !Guid.TryParseExact(parts[0], "N", out key))
            throw new InvalidDataException("安装位置记录受损。");
        id = parts[0];
        return parts[1];
    }

    static void SavePending()
    {
        string temp = Pending + "." + Guid.NewGuid().ToString("N");
        installId = Guid.NewGuid().ToString("N");
        using (var writer = new StreamWriter(File.Open(temp, FileMode.CreateNew, FileAccess.Write)))
            writer.Write(installId + "\n" + Base);
        if (Exists(Pending, false)) File.Replace(temp, Pending, null);
        else File.Move(temp, Pending);
    }

    // A hint can only prefill the chooser. It never authorizes opening a program.
    static string SuggestParent()
    {
        string hint = Environment.GetEnvironmentVariable("HOSHIRADIO_UPDATE_FROM");
        if (!String.IsNullOrEmpty(hint))
        {
            try
            {
                Version old;
                string folder = ParentFolder(hint);
                if (Version.TryParse(Path.GetFileName(folder), out old) && old < new Version(VersionName)
                    && ReadSmall(Path.Combine(folder, ".desktop-ready")) == old.ToString()
                    && Exists(Path.Combine(folder, "HoshiRadio.exe"), false))
                    return Path.GetDirectoryName(folder);
            }
            catch (IOException) {}
            catch (InvalidDataException) {}
            catch (UnauthorizedAccessException) {}
            catch (ArgumentException) {}
        }
        Version best = new Version(0, 0);
        string suggested = Settings;
        foreach (string path in Directory.EnumerateFiles(Settings, "install-*.txt"))
        {
            Version old;
            if (!Version.TryParse(Path.GetFileNameWithoutExtension(path).Substring("install-".Length), out old)
                || old >= new Version(VersionName) || old <= best) continue;
            try
            {
                string id;
                string parent = ParentFolder(ReadLocation(path, out id));
                string folder = Path.Combine(parent, old.ToString());
                if (Exists(folder, true) && ReadSmall(Path.Combine(folder, ".installation-id")) == id &&
                    ReadSmall(Path.Combine(folder, ".desktop-ready")) == old.ToString())
                {
                    best = old;
                    suggested = parent;
                }
            }
            catch (IOException) {}
            catch (InvalidDataException) {}
            catch (UnauthorizedAccessException) {}
            catch (ArgumentException) {}
        }
        return suggested;
    }

    static void VerifyHome()
    {
        CheckTree(Home);
        if (ReadSmall(Path.Combine(Home, ".desktop-ready")) != VersionName ||
            ReadSmall(Path.Combine(Home, ".installation-id")) != installId)
            throw new InvalidDataException("安装标记与所选版本不一致。");
        foreach (string relative in new[] { "HoshiRadio.exe", @"scripts\start_desktop.py", @"runtime\HoshiRadio.exe" })
        {
            string path = Path.Combine(Home, relative);
            if (!Exists(Path.GetDirectoryName(path), true) || !Exists(path, false))
                throw new InvalidDataException("已有目录缺少程序文件。");
        }
    }

    static bool Restore(string exe)
    {
        // A desktop shortcut belongs to this specific copy, even after an upgrade.
        string folder = Path.GetDirectoryName(exe);
        if (Path.GetFileName(folder) == VersionName &&
            String.Equals(Path.GetFileName(exe), "HoshiRadio.exe", StringComparison.OrdinalIgnoreCase))
        {
            Base = ParentFolder(Path.GetDirectoryName(folder));
            installId = ReadSmall(Path.Combine(folder, ".installation-id"));
            Guid key;
            if (!Guid.TryParseExact(installId, "N", out key)) throw new InvalidDataException();
            VerifyHome();
            return true;
        }
        if (Exists(InstalledRecord, false))
        {
            Base = ParentFolder(ReadLocation(InstalledRecord, out installId));
            VerifyHome();
            return true;
        }
        if (Exists(Pending, false))
        {
            Base = ReadLocation(Pending, out installId);
            try
            {
                // Recover a completed move interrupted before the small record was promoted.
                Base = ParentFolder(Base);
                if (Exists(Home, true))
                {
                    VerifyHome();
                    File.Move(Pending, InstalledRecord);
                    return true;
                }
            }
            // A removed disk or unrelated folder must not prevent changing an unfinished install.
            catch (IOException) {}
            catch (InvalidDataException) {}
            catch (UnauthorizedAccessException) {}
            catch (ArgumentException) {}
        }
        else Base = SuggestParent();
        return false;
    }

    static void StartInstall(string parent)
    {
        Base = ParentFolder(parent);
        for (string dir = Base; dir != null; dir = Path.GetDirectoryName(dir))
        {
            if (String.Equals(Path.GetFileName(dir), "profiles365", StringComparison.OrdinalIgnoreCase) ||
                Exists(Path.Combine(dir, ".study-owner"), false) ||
                Exists(Path.Combine(dir, "HoshiRadio.exe"), false) ||
                Exists(Path.Combine(dir, ".desktop-ready"), false))
                throw new InvalidDataException("请在原程序和学习资料目录以外选择安装位置。");
        }
        if (Exists(Home, true))
            throw new InvalidDataException("该版本目录已存在，已保留原有内容。请选择其他上级文件夹。");
        if (new DriveInfo(Path.GetPathRoot(Base)).AvailableFreeSpace < 2L * 1024 * MiB)
            throw new InvalidDataException("安装盘至少需要 2 GiB 可用空间，请更换位置或释放空间。");
        Directory.CreateDirectory(Base);
        CheckTree(Base);
        Exists(Cache, true);
        Directory.CreateDirectory(Cache);
        CheckTree(Cache);
        var allowed = new HashSet<string>(StringComparer.OrdinalIgnoreCase) { ".install.lock" };
        foreach (var part in Components())
        {
            allowed.Add(Path.GetFileName(part.FileName));
            allowed.Add(Path.GetFileName(part.FileName) + ".part");
        }
        foreach (string path in Directory.EnumerateFileSystemEntries(Cache))
        {
            if (!allowed.Contains(Path.GetFileName(path)) || !Exists(path, false))
                throw new InvalidDataException("下载缓存目录已有其他文件，请选择其他安装位置。");
            using (var stream = File.OpenRead(path)) CheckExclusiveFile(stream);
        }
        foreach (string dir in new[] { Base, Cache })
            using (new FileStream(Path.Combine(dir, Guid.NewGuid().ToString("N")), FileMode.CreateNew,
                                 FileAccess.Write, FileShare.None, 1, FileOptions.DeleteOnClose)) {}
        SavePending();
    }

    static bool ChooseFolder()
    {
        using (var form = new Form())
        using (var picker = new FolderBrowserDialog())
        {
            form.Text = Title;
            form.Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
            form.FormBorderStyle = FormBorderStyle.FixedDialog;
            form.MaximizeBox = false;
            form.StartPosition = FormStartPosition.CenterScreen;
            form.BackColor = Color.White;
            form.AutoScaleMode = AutoScaleMode.Dpi;
            form.AutoScaleDimensions = new SizeF(96, 96);
            form.ClientSize = new Size(620, 308);
            form.Font = new Font("Microsoft YaHei UI", 10);
            var heading = new Label { Text = "选择程序安装位置", ForeColor = Color.FromArgb(42, 38, 102),
                                      Font = new Font(form.Font.FontFamily, 15, FontStyle.Bold) };
            heading.SetBounds(24, 18, 560, 36);
            var help = new Label { Text = "选择上级文件夹，安装器会新建版本目录。请使用自己的本地文件夹。" };
            help.SetBounds(25, 63, 570, 26);
            var input = new TextBox();
            input.SetBounds(28, 93, 448, 32);
            var browse = new Button { Text = "浏览…" };
            browse.SetBounds(490, 90, 102, 33);
            var preview = new Label { AutoEllipsis = true, UseMnemonic = false, ForeColor = Color.FromArgb(42, 38, 102) };
            preview.SetBounds(25, 133, 570, 50);
            var note = new Label { Text = "安装盘至少需要 2 GiB 空间，下载缓存和识别模型也放在此盘。\n安装完成后，可在欢迎页为学习资料另选磁盘。",
                                   ForeColor = Color.FromArgb(67, 76, 107) };
            note.SetBounds(25, 189, 570, 52);
            var reset = new Button { Text = "恢复默认" };
            reset.SetBounds(28, 252, 110, 35);
            var cancel = new Button { Text = "取消", DialogResult = DialogResult.Cancel };
            cancel.SetBounds(358, 252, 100, 35);
            var start = new Button { Text = "开始安装" };
            start.SetBounds(472, 252, 120, 35);
            form.Controls.AddRange(new Control[] {heading, help, input, browse, preview, note, reset, cancel, start});
            form.AcceptButton = start;
            form.CancelButton = cancel;
            input.TextChanged += delegate {
                string parent = input.Text.TrimEnd('\\');
                if (parent.Length == 2 && parent[1] == ':') parent += @"\HoshiRadio";
                preview.Text = "将安装到  " + parent + "\\" + VersionName;
            };
            input.Text = Base;
            reset.Click += delegate { input.Text = Settings; };
            picker.Description = "选择程序上级文件夹";
            picker.ShowNewFolderButton = true;
            browse.Click += delegate {
                picker.SelectedPath = input.Text;
                if (picker.ShowDialog(form) == DialogResult.OK) input.Text = picker.SelectedPath;
            };
            start.Click += delegate {
                try
                {
                    StartInstall(input.Text);
                    form.DialogResult = DialogResult.OK;
                }
                catch (Exception error)
                {
                    string why = error is InvalidDataException ? error.Message :
                        "无法写入所选位置。请检查路径、文件夹权限和磁盘空间，或更换位置。";
                    MessageBox.Show(form, why, "请检查安装位置", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                }
            };
            return form.ShowDialog() == DialogResult.OK;
        }
    }

    readonly Label status = new Label();
    readonly ProgressBar bar = new ProgressBar();
    readonly Label detail = new Label();
    readonly Button cancel = new Button();
    readonly System.Windows.Forms.Timer timer = new System.Windows.Forms.Timer();
    readonly CancellationTokenSource stop = new CancellationTokenSource();
    long total, progress;
    bool busy, installing;

    Launcher()
    {
        Text = Title;
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        FormBorderStyle = FormBorderStyle.FixedSingle;
        MaximizeBox = false;
        StartPosition = FormStartPosition.CenterScreen;
        BackColor = Color.White;
        AutoScaleMode = AutoScaleMode.Dpi;
        AutoScaleDimensions = new SizeF(96, 96);
        ClientSize = new Size(510, 218);
        Font = new Font("Microsoft YaHei UI", 10);
        status.SetBounds(26, 23, 458, 38);
        status.Text = "正在准备第一次学习";
        status.ForeColor = Color.FromArgb(42, 38, 102);
        status.Font = new Font(Font.FontFamily, 15, FontStyle.Bold);
        bar.SetBounds(28, 79, 454, 12);
        bar.Maximum = 1000;
        detail.SetBounds(26, 103, 460, 58);
        detail.ForeColor = Color.FromArgb(67, 76, 107);
        cancel.SetBounds(385, 163, 98, 34);
        cancel.Text = "稍后继续";
        cancel.Click += delegate { Close(); };
        Controls.AddRange(new Control[] {status, bar, detail, cancel});
        timer.Interval = 250;
        timer.Tick += delegate {
            if (total == 0 || installing || stop.IsCancellationRequested) return;
            long done = Interlocked.Read(ref progress);
            bar.Value = (int)Math.Min(1000, 1000 * done / total);
            detail.Text = String.Format("已准备 {0:F1} / {1:F1} MiB   ·   {2:P0}\n首次从 Python 官网和 PyPI 下载。之后可离线学习。",
                                        (double)done / MiB, (double)total / MiB, (double)done / total);
        };
        FormClosing += delegate(object sender, FormClosingEventArgs args) {
            if (!busy) return;
            args.Cancel = true;
            if (installing) return;
            cancel.Enabled = false;
            status.Text = "正在暂停下载";
            detail.Text = "已下载的内容会保留，下次打开时继续。";
            stop.Cancel();
        };
        Shown += Prepare;
    }

    static Stream Resource(string name)
    {
        return Assembly.GetExecutingAssembly().GetManifestResourceStream(name);
    }

    static Component[] Components()
    {
        using (var reader = new StreamReader(Resource("runtime.tsv")))
            return reader.ReadToEnd().Split(new[] {'\n','\r'}, StringSplitOptions.RemoveEmptyEntries)
                         .Select((line, i) => new Component(line, i == 0)).ToArray();
    }

    sealed class Component
    {
        public readonly string Hash, Url, FileName;
        public readonly long Size;
        public Component(string line, bool python)
        {
            string[] parts = line.Split('\t');
            Hash = parts[0];
            Size = long.Parse(parts[1]);
            Url = parts[2];
            Uri uri = new Uri(Url);
            string name = Path.GetFileName(uri.AbsolutePath);
            if (uri.Scheme != "https" || uri.Host != (python ? "www.python.org" : "files.pythonhosted.org")
                || !name.EndsWith(python ? ".zip" : ".whl") || Size <= 0 || Hash.Length != 64)
                throw new InvalidDataException();
            FileName = Path.Combine(Cache, name);
        }

        public bool Matches(Stream stream)
        {
            stream.Position = 0;
            using (var sha = SHA256.Create())
                return stream.Length == Size &&
                    BitConverter.ToString(sha.ComputeHash(stream)).Replace("-", "").ToLowerInvariant() == Hash;
        }
    }

    [StructLayout(LayoutKind.Sequential)]
    struct FileDetails
    {
        public uint Attributes;
        public System.Runtime.InteropServices.ComTypes.FILETIME Created, Accessed, Written;
        public uint Volume, SizeHigh, SizeLow, Links, IndexHigh, IndexLow;
    }

    [DllImport("kernel32.dll")]
    static extern bool GetFileInformationByHandle(Microsoft.Win32.SafeHandles.SafeFileHandle handle,
                                                  out FileDetails info);

    static void CheckExclusiveFile(FileStream file)
    {
        FileDetails info;
        if (!GetFileInformationByHandle(file.SafeFileHandle, out info) || info.Links != 1)
            throw new UnauthorizedAccessException();
    }

    void Fetch(Component part)
    {
        CancellationToken token = stop.Token;
        token.ThrowIfCancellationRequested();
        if (Exists(part.FileName, false))
        {
            using (var cached = File.OpenRead(part.FileName))
                if (part.Matches(cached)) { Interlocked.Add(ref progress, part.Size); return; }
            File.Delete(part.FileName);
        }
        for (int attempt = 0; ; attempt++)
        {
            token.ThrowIfCancellationRequested();
            string tmp = part.FileName + ".part";
            long count = 0;
            try
            {
                // Ranges only save bandwidth. Never install before full verification.
                if (Exists(tmp, false))
                {
                    count = new FileInfo(tmp).Length;
                    if (count >= part.Size)
                    {
                        File.Delete(tmp);
                        count = 0;
                    }
                    Interlocked.Add(ref progress, count);
                }
                var request = (HttpWebRequest)WebRequest.Create(part.Url);
                if (count > 0) request.AddRange(count);
                request.Timeout = 45000;
                request.ReadWriteTimeout = 60000;
                request.AllowAutoRedirect = false;
                request.UserAgent = "HoshiRadio/" + VersionName;
                using (token.Register(request.Abort))
                using (var response = (HttpWebResponse)request.GetResponse())
                using (var input = response.GetResponseStream())
                using (var output = File.Open(tmp, count == 0 && !Exists(tmp, false) ? FileMode.CreateNew : FileMode.Open,
                                              FileAccess.ReadWrite, FileShare.None))
                {
                    CheckExclusiveFile(output);
                    if (response.StatusCode == HttpStatusCode.OK)
                    {
                        Interlocked.Add(ref progress, -count);
                        count = 0;
                        output.SetLength(0);
                    }
                    else if (response.StatusCode != HttpStatusCode.PartialContent ||
                             output.Length != count || count == 0 ||
                             response.Headers["Content-Range"] !=
                             String.Format("bytes {0}-{1}/{2}", count, part.Size - 1, part.Size))
                        throw new InvalidDataException();
                    output.Position = count;
                    byte[] buffer = new byte[65536];
                    int n;
                    while ((n = input.Read(buffer, 0, buffer.Length)) > 0)
                    {
                        token.ThrowIfCancellationRequested();
                        if (count + n > part.Size) throw new InvalidDataException();
                        output.Write(buffer, 0, n);
                        count += n;
                        Interlocked.Add(ref progress, n);
                    }
                    if (!part.Matches(output)) throw new InvalidDataException();
                }
                File.Move(tmp, part.FileName);
                return;
            }
            catch (Exception ex)
            {
                Interlocked.Add(ref progress, -count);
                var network = ex as WebException;
                if (ex is InvalidDataException || (network != null && network.Status == WebExceptionStatus.ProtocolError))
                    File.Delete(tmp);
                if (network != null && network.Response != null) network.Response.Close();
                token.ThrowIfCancellationRequested();
                if (attempt == 2 || !(ex is WebException || ex is IOException || ex is InvalidDataException))
                    throw;
                token.WaitHandle.WaitOne(1000 * (attempt + 1));
            }
        }
    }

    static void RunCheck(string stage, string script)
    {
        var info = new ProcessStartInfo(Path.Combine(stage, @"runtime\python.exe"), "-I -B -X utf8 " + script);
        info.UseShellExecute = false;
        info.CreateNoWindow = true;
        info.WorkingDirectory = stage;
        using (var proc = Process.Start(info))
        {
            proc.WaitForExit();
            if (proc.ExitCode != 0) throw new InvalidDataException("Environment check failed");
        }
    }

    static void Install(Component[] files)
    {
        // Only a fresh staging tree may be removed. Never merge into a library.
        string stage = Path.Combine(Base, ".setup-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(stage);
        try
        {
            using (var payload = new ZipArchive(Resource("payload.zip")))
                payload.ExtractToDirectory(stage);
            using (var python = File.OpenRead(files[0].FileName))
            {
                if (!files[0].Matches(python)) throw new InvalidDataException();
                python.Position = 0;
                using (var archive = new ZipArchive(python))
                    archive.ExtractToDirectory(Path.Combine(stage, "runtime"));
            }
            File.Copy(Application.ExecutablePath, Path.Combine(stage, "HoshiRadio.exe"));
            RunCheck(stage, "scripts/install_runtime.py \"" + Cache + "\"");
            RunCheck(stage, "scripts/start_desktop.py --check");
            File.WriteAllText(Path.Combine(stage, ".desktop-ready"), VersionName);
            File.WriteAllText(Path.Combine(stage, ".installation-id"), installId);
            CheckTree(Base);
            Directory.Move(stage, Home);
            File.Move(Pending, InstalledRecord);
        }
        finally
        {
            try { if (Directory.Exists(stage)) Directory.Delete(stage, true); }
            catch (IOException) {}
            catch (UnauthorizedAccessException) {}
        }
        foreach (var file in files)
        {
            try { File.Delete(file.FileName); }
            catch (IOException) {}
            catch (UnauthorizedAccessException) {}
        }
    }

    async void Prepare(object sender, EventArgs e)
    {
        busy = true;
        try
        {
            Component[] files = Components();
            total = files.Sum(x => x.Size);
            CheckTree(Cache);
            if (new DriveInfo(Path.GetPathRoot(Base)).AvailableFreeSpace < 2L * 1024 * MiB)
                throw new IOException("Space");
            timer.Start();
            ServicePointManager.SecurityProtocol = SecurityProtocolType.Tls12;
            ServicePointManager.DefaultConnectionLimit = 6;
            var options = new ParallelOptions { MaxDegreeOfParallelism = 4, CancellationToken = stop.Token };
            await Task.Run(() => Parallel.ForEach(files.OrderByDescending(x => x.Size), options, Fetch));
            stop.Token.ThrowIfCancellationRequested();
            installing = true;
            bar.Style = ProgressBarStyle.Marquee;
            cancel.Enabled = false;
            status.Text = "正在安装并检查运行组件";
            detail.Text = "完成后会自动打开。\n" + Home;
            await Task.Run(() => Install(files));
            Installed = true;
        }
        catch (Exception error)
        {
            if (!stop.IsCancellationRequested)
            {
                var cause = error.GetBaseException();
                string why = installing ? "组件安装或启动检查失败，请检查磁盘空间和文件访问权限。" :
                    cause.Message == "Space" ? "请在安装盘至少留出 2 GiB 可用空间。" :
                    cause is UnauthorizedAccessException ? "所选目录不可写，请检查文件夹权限。" :
                    cause is InvalidDataException ? "下载内容校验失败，未安装。请检查网络后重试。" :
                    "请检查能否连接 www.python.org 和 files.pythonhosted.org，以及磁盘空间。";
                if (MessageBox.Show(this, why + "\n已校验的组件会保留。", "准备未完成",
                                    MessageBoxButtons.RetryCancel, MessageBoxIcon.Warning) == DialogResult.Retry)
                {
                    progress = 0;
                    installing = false;
                    status.Text = "正在核对组件并继续下载";
                    bar.Style = ProgressBarStyle.Blocks;
                    cancel.Enabled = true;
                    Prepare(sender, e);
                    return;
                }
            }
        }
        timer.Stop();
        busy = false;
        Close();
    }

    bool Installed;

    static void OpenDesktop()
    {
        VerifyHome();
        var info = new ProcessStartInfo(Path.Combine(Home, @"runtime\HoshiRadio.exe"),
                                        "-I -B -X utf8 scripts/start_desktop.py");
        info.UseShellExecute = false;
        info.WorkingDirectory = Home;
        Process.Start(info).Dispose();
    }

    [STAThread]
    static void Main()
    {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        try
        {
            ParentFolder(Settings);
            Directory.CreateDirectory(Settings);
            string guard = Path.Combine(Settings, ".setup-" + VersionName + ".lock");
            Exists(guard, false);
            using (File.Open(guard,
                             FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None))
            {
                if (!Restore(Application.ExecutablePath))
                {
                    if (!ChooseFolder()) return;
                    string cacheLock = Path.Combine(Cache, ".install.lock");
                    Exists(cacheLock, false);
                    using (File.Open(cacheLock, FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None))
                    using (var progress = new Launcher())
                    {
                        Application.Run(progress);
                        if (!progress.Installed) return;
                    }
                }
                OpenDesktop();
            }
        }
        catch (Exception)
        {
            MessageBox.Show("无法启动。请接入原安装盘，检查安装记录、程序完整性和文件夹权限，"
                          + "并确认没有其他安装正在进行。原有资料已保留。\n" + (Base ?? InstalledRecord), Title);
        }
    }
}
