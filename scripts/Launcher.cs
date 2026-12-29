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
using System.Security.Cryptography;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;

[assembly: AssemblyTitle("絵星☆放送部")]
[assembly: AssemblyProduct("絵星☆放送部")]
[assembly: AssemblyVersion("4.6.6.0")]
[assembly: AssemblyFileVersion("4.6.6.0")]

sealed class Launcher : Form
{
    const string VersionName = "4.6.6";
    const string Title = "絵星☆放送部  " + VersionName;
    const int MiB = 1024 * 1024;
    static readonly string Base = Path.Combine(Environment.GetEnvironmentVariable("LOCALAPPDATA"), "HoshiRadio");
    static readonly string Home = Path.Combine(Base, VersionName);
    static readonly string Cache = Path.Combine(Base, "downloads-" + VersionName);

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

    void Fetch(Component part)
    {
        CancellationToken token = stop.Token;
        token.ThrowIfCancellationRequested();
        if (File.Exists(part.FileName))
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
                if (File.Exists(tmp))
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
                using (var output = File.Open(tmp, FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None))
                {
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
            Directory.Move(stage, Home);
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
            Component[] files;
            using (var reader = new StreamReader(Resource("runtime.tsv")))
                files = reader.ReadToEnd().Split(new[] {'\n','\r'}, StringSplitOptions.RemoveEmptyEntries)
                              .Select((line, i) => new Component(line, i == 0)).ToArray();
            total = files.Sum(x => x.Size);
            Directory.CreateDirectory(Cache);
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
            detail.Text = "只安装到当前用户的文件夹。完成后会自动打开。\n" + Home;
            await Task.Run(() => Install(files));
        }
        catch (Exception error)
        {
            if (!stop.IsCancellationRequested)
            {
                var cause = error.GetBaseException();
                string why = installing ? "组件安装或启动检查失败，请检查磁盘空间和文件访问权限。" :
                    cause.Message == "Space" ? "请在系统盘至少留出 2 GiB 可用空间。" :
                    cause is UnauthorizedAccessException ? "当前用户目录不可写，请检查文件夹权限。" :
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

    static void OpenDesktop()
    {
        string marker = Path.Combine(Home, ".desktop-ready");
        if (!File.Exists(marker) || File.ReadAllText(marker) != VersionName ||
            !File.Exists(Path.Combine(Home, @"scripts\start_desktop.py")) ||
            !File.Exists(Path.Combine(Home, @"runtime\HoshiRadio.exe")))
        {
            MessageBox.Show("已有目录中缺少程序文件，已停止以保护学习资料。请先备份此目录。\n" + Home, Title);
            return;
        }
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
            Directory.CreateDirectory(Base);
            using (File.Open(Path.Combine(Base, ".setup-" + VersionName + ".lock"),
                             FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None))
            {
                if (!Directory.Exists(Home)) Application.Run(new Launcher());
                if (Directory.Exists(Home)) OpenDesktop();
            }
        }
        catch (Exception)
        {
            MessageBox.Show("无法启动。请确认没有正在进行的安装，并检查当前用户的文件夹权限。\n" + Home, Title);
        }
    }
}
