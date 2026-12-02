// Semantic extraction for a single compilation (one project per compilation).
using System.Text.Json;
using Microsoft.CodeAnalysis;
using Microsoft.CodeAnalysis.CSharp;
using Microsoft.CodeAnalysis.CSharp.Syntax;

namespace UpiSemantic;

/// <summary>
/// Syntax-only index over every .cs file in the repo. Used to map metadata
/// symbols (from referenced DLLs) back to source files with "static" confidence.
/// </summary>
internal sealed class SourceIndex
{
    // key: "Namespace.Outer.Inner.Type" -> set of repo-relative files
    public readonly Dictionary<string, HashSet<string>> TypeFiles = new(StringComparer.Ordinal);
    // key: "Namespace.Outer.Type.MemberName" -> set of repo-relative files
    public readonly Dictionary<string, HashSet<string>> MemberFiles = new(StringComparer.Ordinal);
    // simple entity names seen as DbSet<T> type arguments
    public readonly HashSet<string> EntityNames = new(StringComparer.Ordinal);

    private static readonly CSharpParseOptions ParseOptions = new CSharpParseOptions(LanguageVersion.Latest);

    public static SourceIndex Build(string root, HashSet<string> excluded)
    {
        var idx = new SourceIndex();
        var files = Program.ProjectSourceFiles(root, excluded);
        foreach (var abs in files)
        {
            string rel;
            try { rel = Path.GetRelativePath(root, abs).Replace('\\', '/'); }
            catch { continue; }
            SyntaxTree tree;
            try { tree = CSharpSyntaxTree.ParseText(System.IO.File.ReadAllText(abs), ParseOptions, abs); }
            catch { continue; }
            idx.IndexTree(tree, rel);
        }
        return idx;
    }

    private void IndexTree(SyntaxTree tree, string rel)
    {
        var rootNode = tree.GetRoot();
        // DbSet<T> entity names.
        foreach (var g in rootNode.DescendantNodes().OfType<GenericNameSyntax>())
        {
            if (g.Identifier.ValueText is "DbSet" or "DbSet`1")
            {
                var arg = g.TypeArgumentList.Arguments.FirstOrDefault();
                if (arg is not null)
                {
                    var name = LastIdentifier(arg.ToString());
                    if (name.Length > 0) EntityNames.Add(name);
                }
            }
        }

        foreach (var node in rootNode.DescendantNodes())
        {
            string? typeKey = null;
            string typeSimple = "";
            SyntaxToken typeName = default;
            // TypeDeclarationSyntax covers class/struct/interface/record/record-struct
            TypeDeclarationSyntax? tds = node as TypeDeclarationSyntax;
            EnumDeclarationSyntax? eds = node as EnumDeclarationSyntax;
            DelegateDeclarationSyntax? dds = node as DelegateDeclarationSyntax;
            if (tds is not null) { typeName = tds.Identifier; }
            else if (eds is not null) { typeName = eds.Identifier; }
            else if (dds is not null) { typeName = dds.Identifier; }
            else continue;

            var ns = NamespaceOf(node);
            var containers = ContainingTypeNames(node);
            var parts = new List<string>();
            if (ns.Length > 0) parts.Add(ns);
            parts.AddRange(containers);
            parts.Add(typeName.ValueText);
            typeKey = string.Join(".", parts);
            typeSimple = typeName.ValueText;
            Add(TypeFiles, typeKey, rel);
            // also index by simple name for loose matching
            Add(TypeFiles, typeSimple, rel);

            // members declared directly in this type
            if (node is TypeDeclarationSyntax tds2)
            {
                foreach (var m in tds2.Members)
                {
                    string? memberName = m switch
                    {
                        MethodDeclarationSyntax md => md.Identifier.ValueText,
                        ConstructorDeclarationSyntax cd => ".ctor",
                        PropertyDeclarationSyntax pd => pd.Identifier.ValueText,
                        _ => null
                    };
                    if (memberName is null) continue;
                    Add(MemberFiles, typeKey + "." + memberName, rel);
                }
            }
            else if (dds is not null)
            {
                Add(MemberFiles, typeKey + ".Invoke", rel);
            }
        }
    }

    private static void Add(Dictionary<string, HashSet<string>> map, string key, string rel)
    {
        if (!map.TryGetValue(key, out var set)) map[key] = set = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        set.Add(rel);
    }

    internal static string LastIdentifier(string text)
    {
        var t = text.Trim();
        var lt = t.LastIndexOf('.');
        if (lt >= 0) t = t[(lt + 1)..];
        var lt2 = t.IndexOf('<');
        if (lt2 >= 0) t = t[..lt2];
        return t.Trim();
    }

    internal static string NamespaceOf(SyntaxNode node)
    {
        // Collect namespace names outermost -> innermost.
        var names = new List<string>();
        for (var n = node.Parent; n is not null; n = n.Parent)
        {
            switch (n)
            {
                case FileScopedNamespaceDeclarationSyntax f:
                    names.Insert(0, f.Name.ToString());
                    break;
                case NamespaceDeclarationSyntax nd:
                    names.Insert(0, nd.Name.ToString());
                    break;
            }
        }
        return string.Join(".", names.Where(s => s.Length > 0));
    }

    internal static List<string> ContainingTypeNames(SyntaxNode node)
    {
        var names = new List<string>();
        for (var n = node.Parent; n is not null; n = n.Parent)
        {
            var id = n switch
            {
                TypeDeclarationSyntax t => (SyntaxToken?)t.Identifier,
                EnumDeclarationSyntax e => e.Identifier,
                _ => null
            };
            if (id is { } tok) names.Insert(0, tok.ValueText);
        }
        return names;
    }

    /// <summary>Resolve an index lookup returning the first matching file.</summary>
    internal string? LookupTypeFile(string key)
    {
        if (TypeFiles.TryGetValue(key, out var set) && set.Count > 0)
            return set.OrderBy(s => s, StringComparer.OrdinalIgnoreCase).First();
        return null;
    }

    internal string? LookupMemberFile(string key)
    {
        if (MemberFiles.TryGetValue(key, out var set) && set.Count > 0)
            return set.OrderBy(s => s, StringComparer.OrdinalIgnoreCase).First();
        // member keys are "Ns.Type(.Inner)*.Member"; ".ctor" itself contains a dot
        var lookupKey = key.EndsWith("..ctor", StringComparison.Ordinal) ? key[..^6] : key;
        var dot = lookupKey.LastIndexOf('.');
        if (dot > 0)
            return LookupTypeFile(lookupKey[..dot]);
        return null;
    }
}

/// <summary>A built CSharpCompilation plus bookkeeping.</summary>
internal sealed class CompilationBundle
{
    public required CSharpCompilation Compilation;
    public required Dictionary<SyntaxTree, string> TreeToRelPath; // only real repo files
    public required Dictionary<string, SyntaxTree> RelToTree;
    public required HashSet<string> TreesWithErrors;
}

internal static class CompilationFactory
{
    private static readonly CSharpParseOptions ParseOptions = new CSharpParseOptions(LanguageVersion.Latest)
        .WithDocumentationMode(DocumentationMode.Parse)
        .WithPreprocessorSymbols(
            "TRACE", "DEBUG", "NET", "NETCOREAPP", "NET5_0_OR_GREATER", "NET6_0_OR_GREATER",
            "NET7_0_OR_GREATER", "NET8_0_OR_GREATER", "NET9_0_OR_GREATER", "NET10_0_OR_GREATER",
            "NET10_0", "NETCOREAPP3_1_OR_GREATER", "NETCOREAPP3_0_OR_GREATER",
            "NETCOREAPP2_2_OR_GREATER", "NETCOREAPP2_1_OR_GREATER", "NETCOREAPP2_0_OR_GREATER",
            "NETCOREAPP1_1_OR_GREATER", "NETCOREAPP1_0_OR_GREATER");

    public static CompilationBundle? Build(string root, string projectDir,
        List<MetadataReference> sharedRefs, HashSet<string> excluded)
    {
        var sources = Program.ProjectSourceFiles(projectDir, excluded);
        if (sources.Count == 0) return null;

        var trees = new List<SyntaxTree>();
        var treeToRel = new Dictionary<SyntaxTree, string>();
        var relToTree = new Dictionary<string, SyntaxTree>(StringComparer.OrdinalIgnoreCase);

        foreach (var abs in sources)
        {
            string rel;
            try { rel = Path.GetRelativePath(root, abs).Replace('\\', '/'); }
            catch { continue; }
            SyntaxTree tree;
            try
            {
                tree = CSharpSyntaxTree.ParseText(System.IO.File.ReadAllText(abs), ParseOptions, abs);
            }
            catch { continue; }
            trees.Add(tree);
            treeToRel[tree] = rel;
            relToTree.TryAdd(rel, tree);
        }
        if (trees.Count == 0) return null;

        // Include generated ImplicitUsings global usings file(s) from obj (not a repo file).
        var objDir = Path.Combine(projectDir, "obj");
        if (Directory.Exists(objDir))
        {
            try
            {
                foreach (var g in Directory.GetFiles(objDir, "*GlobalUsings.g.cs", SearchOption.AllDirectories))
                {
                    try
                    {
                        var text = System.IO.File.ReadAllText(g);
                        trees.Add(CSharpSyntaxTree.ParseText(text, ParseOptions, g));
                    }
                    catch { }
                }
            }
            catch { }
        }

        // Extra references: project's own bin outputs (may carry versions not in shared pool).
        var refs = new List<MetadataReference>(sharedRefs);
        var seenNames = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (var r in refs)
        {
            var p = r.Display;
            if (!string.IsNullOrEmpty(p)) seenNames.Add(Path.GetFileName(p));
        }
        var binDir = Path.Combine(projectDir, "bin");
        if (Directory.Exists(binDir))
        {
            try
            {
                foreach (var dll in Directory.GetFiles(binDir, "*.dll", SearchOption.AllDirectories))
                {
                    // only DLLs sitting directly inside a */net*/ directory
                    var dllDirName = Path.GetFileName(Path.GetDirectoryName(dll) ?? "");
                    if (!dllDirName.StartsWith("net", StringComparison.OrdinalIgnoreCase)) continue;
                    var name = Path.GetFileName(dll);
                    if (seenNames.Add(name))
                    {
                        try { refs.Add(MetadataReference.CreateFromFile(dll)); } catch { }
                    }
                }
            }
            catch { }
        }

        var asmName = Path.GetFileName(projectDir.TrimEnd(Path.DirectorySeparatorChar));
        var compilation = CSharpCompilation.Create(
            asmName,
            trees,
            refs,
            new CSharpCompilationOptions(
                OutputKind.DynamicallyLinkedLibrary,
                allowUnsafe: true,
                nullableContextOptions: NullableContextOptions.Enable,
                specificDiagnosticOptions: new Dictionary<string, ReportDiagnostic>
                {
                    // reduce noise; binding still works
                    ["CS8019"] = ReportDiagnostic.Suppress,
                    ["CS0105"] = ReportDiagnostic.Suppress,
                    ["CS1701"] = ReportDiagnostic.Suppress,
                    ["CS1702"] = ReportDiagnostic.Suppress
                }));

        // Determine which trees have errors (for status downgrade).
        var errorTrees = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        try
        {
            foreach (var d in compilation.GetDiagnostics())
            {
                if (d.Severity != DiagnosticSeverity.Error) continue;
                var sp = d.Location.GetLineSpan().Path;
                if (!string.IsNullOrEmpty(sp)) errorTrees.Add(sp);
            }
        }
        catch { }

        return new CompilationBundle
        {
            Compilation = compilation,
            TreeToRelPath = treeToRel,
            RelToTree = relToTree,
            TreesWithErrors = errorTrees
        };
    }
}
