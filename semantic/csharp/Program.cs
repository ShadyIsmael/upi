// UPI Phase 3 - C# semantic analyzer (Roslyn-based), project-agnostic.
// Emits per-file JSON records conforming to schema "upi-semantic/1".
// Never throws on a single bad file: per-file failures degrade to status
// "partial"/"unavailable" with details recorded in the record's "unresolved" list.
//
// Optional --namespace-prefixes <a,b,...> (from semantic.csharp.project_namespaces)
// restricts "is this a project symbol?" checks to the given namespace prefixes.
// When omitted/empty, no namespace preference or constraint is applied.
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using Microsoft.CodeAnalysis;
using Microsoft.CodeAnalysis.CSharp;

namespace UpiSemantic;

internal static class Program
{
    private static readonly HashSet<string> ExcludedDirNames = new(StringComparer.OrdinalIgnoreCase)
    {
        ".git", ".svn", ".hg", "node_modules", "bin", "obj", "dist", "build",
        "coverage", ".next", ".nuxt", "__pycache__", ".venv", "venv", ".idea",
        ".vs", ".turbo", ".cache", ".tmp", ".verification", ".api-current",
        ".playwright-mcp", ".codex", ".devin", ".vscode", "TestResults",
        "artifacts", "db_backups", "packages", ".nuget", "docs", "documentation"
    };

    private static readonly JsonSerializerOptions JsonOpts = new()
    {
        WriteIndented = true,
        Encoder = System.Text.Encodings.Web.JavaScriptEncoder.UnsafeRelaxedJsonEscaping
    };

    /// <summary>
    /// Provenance stamped into every record this build writes. Both values are
    /// supplied by the driver (semantic_cs.py) so a record always names the
    /// provider logic that produced it. Empty values are omitted, which keeps
    /// direct CLI runs backward compatible.
    /// </summary>
    internal static class ProviderMeta
    {
        public static string Version = "";
        public static string Fingerprint = "";
    }

    private static int Main(string[] args)
    {
        try
        {
            return Run(args);
        }
        catch (Exception ex)
        {
            Console.Error.WriteLine("upi-semantic-cs fatal: " + ex);
            Console.WriteLine(JsonSerializer.Serialize(new
            {
                processed = 0, written = 0, cached = 0, skipped = 0,
                unavailable = 0, fatal = ex.Message
            }));
            return 2;
        }
    }

    private static int Run(string[] args)
    {
        var opts = CliOptions.Parse(args);
        if (opts.ShowHelp || opts.Files.Count == 0)
        {
            Console.WriteLine("usage: upi-semantic-cs --root <repoRoot> --cache <cacheDir> (--files-file <list> | --files a.cs,b.cs) [--namespace-prefixes a,b] [--provider-version v] [--provider-fingerprint hex]");
            return opts.ShowHelp ? 0 : 2;
        }

        var root = Path.GetFullPath(opts.Root);
        var cacheDir = Path.GetFullPath(Path.IsPathRooted(opts.CacheDir) ? opts.CacheDir : Path.Combine(root, opts.CacheDir));
        Directory.CreateDirectory(cacheDir);
        ProviderMeta.Version = opts.ProviderVersion;
        ProviderMeta.Fingerprint = opts.ProviderFingerprint;

        // Normalize requested files to repo-relative forward-slash paths that exist.
        var requests = new List<(string Rel, string Abs, string Sha)>();
        var seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (var raw in opts.Files)
        {
            var rel = NormalizeRel(root, raw);
            if (rel is null || !seen.Add(rel)) continue;
            var abs = Path.Combine(root, rel.Replace('/', Path.DirectorySeparatorChar));
            if (!File.Exists(abs)) continue;
            requests.Add((rel, abs, Sha256Hex(abs)));
        }

        // Partition: already cached with same sha -> skip.
        var todo = new List<(string Rel, string Abs, string Sha)>();
        int cached = 0, skippedNoProject = 0;
        foreach (var r in requests)
        {
            var recPath = CachePath(cacheDir, r.Sha);
            if (File.Exists(recPath) && CacheIsFresh(recPath, r.Rel, r.Sha))
            {
                cached++;
            }
            else
            {
                todo.Add(r);
            }
        }

        // Discover projects once.
        var projects = DiscoverProjects(root); // list of (dir, csproj)
        var projectDirs = projects.Select(p => p.Dir).OrderByDescending(d => d.Length).ToList();

        string? ProjectFor(string rel)
        {
            var relNorm = rel.Replace('\\', '/');
            foreach (var d in projectDirs)
            {
                var relDir = Path.GetRelativePath(root, d).Replace('\\', '/').TrimEnd('/');
                if (relDir.Length == 0) return d;
                if (relNorm.StartsWith(relDir + "/", StringComparison.OrdinalIgnoreCase)) return d;
            }
            return null;
        }

        // Group todo files by project directory.
        var byProject = new Dictionary<string, List<(string Rel, string Abs, string Sha)>>(StringComparer.OrdinalIgnoreCase);
        var noProject = new List<(string Rel, string Abs, string Sha)>();
        foreach (var r in todo)
        {
            var proj = ProjectFor(r.Rel);
            if (proj is null) { noProject.Add(r); continue; }
            if (!byProject.TryGetValue(proj, out var list)) byProject[proj] = list = new();
            list.Add(r);
        }

        // Shared metadata reference pool (framework ref packs + primary bin output).
        var sharedRefs = BuildSharedReferences(root);
        var sourceIndex = SourceIndex.Build(root, ExcludedDirNames);

        int written = 0, unavailable = 0;
        var errors = new List<string>();

        foreach (var (projDir, files) in byProject)
        {
            // Skip files already fresh inside the group.
            var need = files.Where(f => !CacheIsFresh(CachePath(cacheDir, f.Sha), f.Rel, f.Sha)).ToList();
            if (need.Count == 0) { cached += files.Count; continue; }

            CompilationBundle? bundle;
            try
            {
                bundle = CompilationFactory.Build(root, projDir, sharedRefs, ExcludedDirNames);
            }
            catch (Exception ex)
            {
                errors.Add($"{projDir}: compilation failed: {ex.Message}");
                foreach (var f in need)
                {
                    WriteRecord(cacheDir, f.Sha, MakeSkeletonRecord(root, f.Rel, f.Sha, "unavailable",
                        new[] { Unresolved("partial-compilation", $"compilation failed: {ex.Message}") }));
                    written++;
                    unavailable++;
                }
                continue;
            }
            if (bundle is null)
            {
                foreach (var f in need)
                {
                    WriteRecord(cacheDir, f.Sha, MakeSkeletonRecord(root, f.Rel, f.Sha, "unavailable",
                        new[] { Unresolved("partial-compilation", "no compilable sources or references") }));
                    written++;
                    unavailable++;
                }
                continue;
            }

            var analyzer = new SemanticAnalyzer(root, sourceIndex, bundle, opts.NamespacePrefixes);
            foreach (var f in need)
            {
                try
                {
                    var record = analyzer.AnalyzeFile(f.Rel, f.Abs, f.Sha);
                    WriteRecord(cacheDir, f.Sha, record);
                    written++;
                }
                catch (Exception ex)
                {
                    errors.Add($"{f.Rel}: {ex.Message}");
                    WriteRecord(cacheDir, f.Sha, MakeSkeletonRecord(root, f.Rel, f.Sha, "partial",
                        new[] { Unresolved("partial-compilation", $"analyzer error: {ex.Message}") }));
                    written++;
                }
            }
        }

        foreach (var f in noProject)
        {
            WriteRecord(cacheDir, f.Sha, MakeSkeletonRecord(root, f.Rel, f.Sha, "skipped",
                new[] { Unresolved("partial-compilation", "no containing .csproj found under root") }));
            written++;
            skippedNoProject++;
        }

        var summary = new
        {
            provider = "csharp",
            provider_version = ProviderMeta.Version,
            provider_fingerprint = ProviderMeta.Fingerprint,
            processed = requests.Count,
            written,
            cached,
            skipped = skippedNoProject,
            unavailable,
            errors = errors.Take(50).ToList(),
            error_count = errors.Count
        };
        Console.WriteLine(JsonSerializer.Serialize(summary));
        return 0;
    }

    // ---------------- CLI ----------------

    private sealed class CliOptions
    {
        public string Root = ".";
        public string CacheDir = "docs/architecture/semantic-cache/csharp";
        public bool ShowHelp;
        public List<string> Files = new();
        // Optional namespace prefixes marking "project" symbols. Empty = generic.
        public List<string> NamespacePrefixes = new();
        // Provenance stamped into every written record (driver-supplied).
        public string ProviderVersion = "";
        public string ProviderFingerprint = "";

        public static CliOptions Parse(string[] args)
        {
            var o = new CliOptions();
            for (var i = 0; i < args.Length; i++)
            {
                switch (args[i])
                {
                    case "--root": o.Root = args[++i]; break;
                    case "--cache": o.CacheDir = args[++i]; break;
                    case "--files":
                        o.Files.AddRange(args[++i].Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries));
                        break;
                    case "--files-file":
                        foreach (var line in File.ReadAllLines(args[++i]))
                        {
                            var t = line.Trim();
                            if (t.Length > 0) o.Files.Add(t);
                        }
                        break;
                    case "--namespace-prefixes":
                    case "--namespace-prefix":
                        o.NamespacePrefixes.AddRange(args[++i]
                            .Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries));
                        break;
                    case "--provider-version":
                        o.ProviderVersion = args[++i];
                        break;
                    case "--provider-fingerprint":
                        o.ProviderFingerprint = args[++i];
                        break;
                    case "--help": case "-h": o.ShowHelp = true; break;
                }
            }
            return o;
        }
    }

    // ---------------- helpers ----------------

    internal static string NormalizeRel(string root, string raw)
    {
        var p = raw.Trim().Replace('\\', '/');
        if (Path.IsPathRooted(p))
        {
            var rel = Path.GetRelativePath(root, p).Replace('\\', '/');
            return rel.StartsWith("..") ? null : rel;
        }
        return p;
    }

    internal static string Sha256Hex(string path)
    {
        using var sha = SHA256.Create();
        using var fs = File.OpenRead(path);
        return Convert.ToHexString(sha.ComputeHash(fs)).ToLowerInvariant();
    }

    internal static string Sha256HexBytes(byte[] bytes)
    {
        using var sha = SHA256.Create();
        return Convert.ToHexString(sha.ComputeHash(bytes)).ToLowerInvariant();
    }

    internal static string CachePath(string cacheDir, string sha) => Path.Combine(cacheDir, sha + ".json");

    private static bool CacheIsFresh(string path, string rel, string sha)
    {
        try
        {
            using var doc = JsonDocument.Parse(File.ReadAllText(path));
            var r = doc.RootElement;
            var status = r.TryGetProperty("status", out var s) ? s.GetString() : null;
            var f = r.TryGetProperty("file", out var fe) ? fe.GetString() : null;
            var h = r.TryGetProperty("sha256", out var he) ? he.GetString() : null;
            if (h != sha || f != rel || status is not ("ok" or "partial" or "skipped")) return false;
            // Provenance gate: a record produced by different provider logic must
            // be re-analyzed. A record with no fingerprint (legacy, written before
            // provenance existed) is also re-analyzed so it gains one.
            if (ProviderMeta.Fingerprint.Length > 0)
            {
                var fp = r.TryGetProperty("provider_fingerprint", out var fpe) ? fpe.GetString() : null;
                if (fp != ProviderMeta.Fingerprint) return false;
            }
            return true;
        }
        catch { return false; }
    }

    internal static void WriteRecord(string cacheDir, string sha, Dictionary<string, object?> record)
    {
        if (ProviderMeta.Version.Length > 0) record["provider_version"] = ProviderMeta.Version;
        if (ProviderMeta.Fingerprint.Length > 0) record["provider_fingerprint"] = ProviderMeta.Fingerprint;
        var path = CachePath(cacheDir, sha);
        var tmp = path + ".tmp";
        File.WriteAllText(tmp, JsonSerializer.Serialize(record, JsonOpts));
        File.Move(tmp, path, overwrite: true);
    }

    internal static Dictionary<string, object?> MakeSkeletonRecord(string root, string rel, string sha,
        string status, IEnumerable<Dictionary<string, object?>> unresolved)
    {
        return new Dictionary<string, object?>
        {
            ["schema"] = "upi-semantic/1",
            ["provider"] = "csharp",
            ["file"] = rel,
            ["sha256"] = sha,
            ["status"] = status,
            ["language"] = "csharp",
            ["symbols"] = new List<Dictionary<string, object?>>(),
            ["relations"] = new List<Dictionary<string, object?>>(),
            ["endpoints"] = new List<Dictionary<string, object?>>(),
            ["unresolved"] = unresolved.ToList()
        };
    }

    internal static Dictionary<string, object?> Unresolved(string kind, string detail, int? line = null)
    {
        var d = new Dictionary<string, object?> { ["kind"] = kind, ["detail"] = detail };
        if (line.HasValue) d["line"] = line.Value;
        return d;
    }

    // ---------------- project discovery ----------------

    internal sealed record ProjectInfo(string Dir, string Csproj);

    internal static List<ProjectInfo> DiscoverProjects(string root)
    {
        var result = new List<ProjectInfo>();
        var stack = new Stack<string>();
        stack.Push(root);
        while (stack.Count > 0)
        {
            var dir = stack.Pop();
            string[] subdirs;
            try { subdirs = Directory.GetDirectories(dir); }
            catch { continue; }
            foreach (var sd in subdirs)
            {
                var name = Path.GetFileName(sd);
                if (ExcludedDirNames.Contains(name) || name.StartsWith('.')) continue;
                stack.Push(sd);
            }
            string[] csprojs;
            try { csprojs = Directory.GetFiles(dir, "*.csproj"); }
            catch { continue; }
            foreach (var c in csprojs)
                result.Add(new ProjectInfo(dir, c));
        }
        return result;
    }

    // ---------------- source files for a project ----------------

    internal static List<string> ProjectSourceFiles(string projectDir, HashSet<string> excluded)
    {
        var files = new List<string>();
        var stack = new Stack<string>();
        stack.Push(projectDir);
        while (stack.Count > 0)
        {
            var dir = stack.Pop();
            string[] subs;
            try { subs = Directory.GetDirectories(dir); }
            catch { continue; }
            foreach (var sd in subs)
            {
                var name = Path.GetFileName(sd);
                if (excluded.Contains(name) || name.StartsWith('.')) continue;
                stack.Push(sd);
            }
            string[] css;
            try { css = Directory.GetFiles(dir, "*.cs"); }
            catch { continue; }
            files.AddRange(css);
        }
        return files;
    }

    // ---------------- metadata references ----------------

    /// <summary>
    /// Build the shared metadata reference pool: .NET ref-pack assemblies plus
    /// DLLs from the richest build output directory (the bin dir with the most
    /// DLLs under root, which carries the modules and NuGet dependencies). No
    /// project- or assembly-specific preference is applied; the selection is
    /// generic and deterministic.
    /// </summary>
    internal static List<MetadataReference> BuildSharedReferences(string root)
    {
        var refs = new List<MetadataReference>();
        var seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);

        void AddDll(string dll)
        {
            try
            {
                var name = Path.GetFileName(dll);
                if (seen.Add(name))
                    refs.Add(MetadataReference.CreateFromFile(dll));
            }
            catch { /* unreadable dll: skip */ }
        }

        // 1) Primary bin output dir (richest dependency set).
        foreach (var dll in PrimaryBinDlls(root)) AddDll(dll);

        // 2) Ref packs for the shared framework (System.*, Microsoft.* base).
        foreach (var dll in RefPackDlls()) AddDll(dll);

        return refs;
    }

    private static IEnumerable<string> PrimaryBinDlls(string root)
    {
        // Find candidate dirs: */bin/(Debug|Release)/net*/ containing dlls.
        string? best = null;
        int bestCount = -1;
        var candidates = new List<string>();
        var stack = new Stack<string>();
        stack.Push(root);
        int guard = 0;
        while (stack.Count > 0 && guard++ < 200000)
        {
            var dir = stack.Pop();
            string[] subs;
            try { subs = Directory.GetDirectories(dir); }
            catch { continue; }
            foreach (var sd in subs)
            {
                var name = Path.GetFileName(sd);
                if (ExcludedDirNames.Contains(name) || name.StartsWith('.')) continue;
                // */bin/<config>/netX.Y pattern: sd is config dir under bin
                if (name.Equals("bin", StringComparison.OrdinalIgnoreCase))
                {
                    try
                    {
                        foreach (var cfg in Directory.GetDirectories(sd))
                        foreach (var tfm in Directory.GetDirectories(cfg))
                        {
                            if (!tfm.StartsWith("net", StringComparison.OrdinalIgnoreCase)) continue;
                            candidates.Add(tfm);
                        }
                    }
                    catch { }
                    continue; // do not descend into bin
                }
                stack.Push(sd);
            }
        }

        // Deterministic generic ranking: richest output dir first (most DLLs),
        // Debug preferred over Release on ties, then ordinal path order. Project
        // output assemblies are added before framework ref packs, so project
        // symbols win name collisions.
        foreach (var c in candidates.Distinct(StringComparer.OrdinalIgnoreCase)
                                    .OrderBy(x => x, StringComparer.OrdinalIgnoreCase))
        {
            int count;
            try { count = Directory.GetFiles(c, "*.dll").Length; }
            catch { continue; }
            var score = count * 10 + (c.Contains("Debug", StringComparison.OrdinalIgnoreCase) ? 5 : 0);
            if (score > bestCount) { bestCount = score; best = c; }
        }
        if (best is null) yield break;
        string[] dlls;
        try { dlls = Directory.GetFiles(best, "*.dll"); }
        catch { yield break; }
        Array.Sort(dlls, StringComparer.OrdinalIgnoreCase);
        foreach (var d in dlls) yield return d;
    }

    private static IEnumerable<string> RefPackDlls()
    {
        var packsRoot = FindPacksRoot();
        if (packsRoot is null) yield break;
        foreach (var packName in new[] { "Microsoft.NETCore.App.Ref", "Microsoft.AspNetCore.App.Ref" })
        {
            var packDir = Path.Combine(packsRoot, packName);
            if (!Directory.Exists(packDir)) continue;
            // Highest version directory (numeric compare, not lexical).
            string? bestVer = null;
            Version? bestVerNum = null;
            try
            {
                foreach (var v in Directory.GetDirectories(packDir))
                {
                    var vn = Path.GetFileName(v);
                    if (Version.TryParse(vn, out var vv) && (bestVerNum is null || vv > bestVerNum))
                    { bestVer = vn; bestVerNum = vv; }
                }
            }
            catch { continue; }
            if (bestVer is null) continue;
            var refDir = Path.Combine(packDir, bestVer, "ref");
            if (!Directory.Exists(refDir)) continue;
            // Pick highest tfm dir (numeric compare so net10.0 > net9.0)
            string? bestTfm = null;
            Version? bestTfmNum = null;
            try
            {
                foreach (var t in Directory.GetDirectories(refDir))
                {
                    var tn = Path.GetFileName(t);
                    if (!tn.StartsWith("net", StringComparison.OrdinalIgnoreCase)) continue;
                    if (!Version.TryParse(tn.Substring(3), out var tv)) continue;
                    if (bestTfmNum is null || tv > bestTfmNum) { bestTfm = tn; bestTfmNum = tv; }
                }
            }
            catch { continue; }
            if (bestTfm is null) continue;
            string[] dlls;
            try { dlls = Directory.GetFiles(Path.Combine(refDir, bestTfm), "*.dll"); }
            catch { continue; }
            Array.Sort(dlls, StringComparer.OrdinalIgnoreCase);
            foreach (var d in dlls) yield return d;
        }
    }

    private static string? FindPacksRoot()
    {
        var candidates = new List<string>();
        var env = Environment.GetEnvironmentVariable("DOTNET_ROOT");
        if (!string.IsNullOrEmpty(env)) candidates.Add(Path.Combine(env, "packs"));
        candidates.Add(@"C:\Program Files\dotnet\packs");
        // Derive from dotnet on PATH.
        try
        {
            var pathEnv = Environment.GetEnvironmentVariable("PATH") ?? "";
            foreach (var p in pathEnv.Split(Path.PathSeparator))
            {
                if (string.IsNullOrWhiteSpace(p)) continue;
                var dotnet = Path.Combine(p, "dotnet.exe");
                if (File.Exists(dotnet))
                {
                    var packs = Path.Combine(Path.GetDirectoryName(dotnet)!, "packs");
                    if (Directory.Exists(packs)) return packs;
                }
            }
        }
        catch { }
        foreach (var c in candidates)
            if (Directory.Exists(c)) return c;
        return null;
    }
}
