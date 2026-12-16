using System;
using System.Diagnostics;
using System.IO;
using System.Text;

class SongDownloaderLauncher {
    // Windows CRT argument quoting, with no CMD, CALL or shell expansion.
    static string Quote(string value) {
        var text = new StringBuilder("\"");
        int slashes = 0;
        foreach (char c in value) {
            if (c == '\\') { slashes++; continue; }
            if (c == '"') { text.Append('\\', slashes * 2 + 1); text.Append(c); }
            else { text.Append('\\', slashes); text.Append(c); }
            slashes = 0;
        }
        text.Append('\\', slashes * 2);
        return text.Append('"').ToString();
    }
    static int Main(string[] args) {
        try {
            string root = Directory.GetParent(AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\')).FullName;
            string slot = Path.GetFullPath(File.ReadAllText(Path.Combine(root, "active.txt")).Trim());
            string versions = Path.Combine(root, "versions") + Path.DirectorySeparatorChar;
            if (!slot.StartsWith(versions, StringComparison.OrdinalIgnoreCase)) throw new Exception("Invalid active installation path.");
            string app = Path.Combine(slot, "app");
            var start = new ProcessStartInfo(Path.Combine(app, ".venv", "Scripts", "python.exe"));
            start.UseShellExecute = false;
            start.Arguments = Quote(Path.Combine(app, "songdl.py"));
            foreach (string arg in args) start.Arguments += " " + Quote(arg);
            // The child inherits the console and receives Ctrl+C itself.
            Console.CancelKeyPress += delegate(object sender, ConsoleCancelEventArgs e) { e.Cancel = true; };
            using (var child = Process.Start(start)) { child.WaitForExit(); return child.ExitCode; }
        } catch (Exception error) { Console.Error.WriteLine("SongDownloader startup failed: " + error.Message); return 1; }
    }
}
