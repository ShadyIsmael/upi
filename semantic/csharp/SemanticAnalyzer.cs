// Per-file semantic analysis: symbols, relations, endpoints, unresolved facts.
using System.Text.Json;
using Microsoft.CodeAnalysis;
using Microsoft.CodeAnalysis.CSharp;
using Microsoft.CodeAnalysis.CSharp.Syntax;

namespace UpiSemantic;

internal sealed class SemanticAnalyzer
{
    private readonly string _root;
    private readonly SourceIndex _index;
    private readonly CompilationBundle _bundle;

    private static readonly SymbolDisplayFormat ShortTypeFormat = new(
        globalNamespaceStyle: SymbolDisplayGlobalNamespaceStyle.Omitted,
        typeQualificationStyle: SymbolDisplayTypeQualificationStyle.NameAndContainingTypes,
        genericsOptions: SymbolDisplayGenericsOptions.IncludeTypeParameters,
        miscellaneousOptions: SymbolDisplayMiscellaneousOptions.EscapeKeywordIdentifiers | SymbolDisplayMiscellaneousOptions.UseSpecialTypes);

    private static readonly SymbolDisplayFormat FqTypeFormat = new(
        globalNamespaceStyle: SymbolDisplayGlobalNamespaceStyle.Omitted,
        typeQualificationStyle: SymbolDisplayTypeQualificationStyle.NameAndContainingTypesAndNamespaces,
        genericsOptions: SymbolDisplayGenericsOptions.IncludeTypeParameters,
        miscellaneousOptions: SymbolDisplayMiscellaneousOptions.EscapeKeywordIdentifiers | SymbolDisplayMiscellaneousOptions.UseSpecialTypes);

    private const int MaxUnresolved = 200;

    // Optional project namespace prefixes (semantic.csharp.project_namespaces).
    // Empty (default) = no namespace constraint: a symbol that cannot be mapped
    // to a source file is never assumed to belong to the analysed codebase, so
    // no "project symbol" unresolved/ambiguous facts are raised on namespace
    // evidence alone. Non-empty prefixes restrict that judgement to the listed
    // namespaces. Unrestricted mode is the backward-compatible default and is
    // opt-in for projects that do not set the key.
    private readonly string[] _namespacePrefixes;

    public SemanticAnalyzer(string root, SourceIndex index, CompilationBundle bundle,
        IEnumerable<string>? namespacePrefixes = null)
    {
        _root = root;
        _index = index;
        _bundle = bundle;
        _namespacePrefixes = (namespacePrefixes ?? Array.Empty<string>())
            .Select(p => (p ?? "").Trim())
            .Where(p => p.Length > 0)
            .ToArray();
    }

    // ------------------------------------------------------------------
    // entry point
    // ------------------------------------------------------------------

    public Dictionary<string, object?> AnalyzeFile(string rel, string abs, string sha)
    {
        if (!_bundle.RelToTree.TryGetValue(rel, out var tree))
        {
            return Program.MakeSkeletonRecord(_root, rel, sha, "partial",
                new[] { Program.Unresolved("partial-compilation", "file not present in project compilation") });
        }

        var model = _bundle.Compilation.GetSemanticModel(tree);
        var rootNode = tree.GetRoot();
        var hasErrors = _bundle.TreesWithErrors.Contains(abs)
                     || _bundle.TreesWithErrors.Contains(tree.FilePath ?? "");

        var symbols = new List<Dictionary<string, object?>>();
        var relations = new List<Dictionary<string, object?>>();
        var endpoints = new List<Dictionary<string, object?>>();
        var unresolved = new List<Dictionary<string, object?>>();
        var edgeSeen = new HashSet<string>(StringComparer.Ordinal);
        int unresolvedCount = 0;

        void AddUnresolved(string kind, string detail, int? line = null)
        {
            if (unresolvedCount >= MaxUnresolved) return;
            unresolvedCount++;
            unresolved.Add(Program.Unresolved(kind, detail, line));
        }

        void EmitRelation(string fromFile, string fromSymbol, string toFile, string toSymbol,
            string relation, string confidence, string evidence, int? line)
        {
            if (string.IsNullOrEmpty(toSymbol)) return;
            var key = $"{fromSymbol}|{relation}|{toSymbol}|{toFile}";
            if (!edgeSeen.Add(key)) return;
            var r = new Dictionary<string, object?>
            {
                ["from_file"] = fromFile,
                ["from_symbol"] = fromSymbol,
                ["to_file"] = toFile,
                ["to_symbol"] = toSymbol,
                ["relation"] = relation,
                ["confidence"] = confidence,
                ["evidence"] = evidence.Length > 300 ? evidence[..300] : evidence
            };
            if (line.HasValue) r["line"] = line.Value;
            relations.Add(r);
        }

        string RelOfTree(SyntaxTree? t)
        {
            if (t is null) return "";
            return _bundle.TreeToRelPath.TryGetValue(t, out var relPath) ? relPath : "";
        }

        // (file, confidence) resolution for a symbol
        (string? file, string conf) ResolveToFile(ISymbol? symbol)
        {
            if (symbol is null) return (null, "");
            foreach (var sr in symbol.DeclaringSyntaxReferences)
            {
                var relPath = RelOfTree(sr.SyntaxTree);
                if (relPath.Length > 0) return (relPath, "compiler-resolved");
            }
            var key = IndexKeyFor(symbol);
            if (key is not null)
            {
                var mf = _index.LookupMemberFile(key);
                if (mf is not null) return (mf, "static");
                var tf = _index.LookupTypeFile(TypeKeyOnly(key));
                if (tf is not null) return (tf, "static");
            }
            var tk = TypeKeyFor(symbol);
            if (tk is not null)
            {
                var tf = _index.LookupTypeFile(tk);
                if (tf is not null) return (tf, "static");
            }
            return (null, "");
        }

        // --------------------------------------------------------------
        // Pass 1: type declarations -> symbols + inheritance relations
        // --------------------------------------------------------------
        var hostedServiceTypes = new HashSet<INamedTypeSymbol>(SymbolEqualityComparer.Default);

        foreach (var node in rootNode.DescendantNodes())
        {
            INamedTypeSymbol? ts = null;
            int kind = -1; // 0 class 1 interface 2 struct 3 record 4 enum 5 delegate
            SyntaxToken nameTok = default;
            SyntaxNode? declForSpan = null;
            switch (node)
            {
                case ClassDeclarationSyntax c: ts = model.GetDeclaredSymbol(c); kind = 0; nameTok = c.Identifier; declForSpan = c; break;
                case InterfaceDeclarationSyntax i: ts = model.GetDeclaredSymbol(i); kind = 1; nameTok = i.Identifier; declForSpan = i; break;
                case StructDeclarationSyntax s: ts = model.GetDeclaredSymbol(s); kind = 2; nameTok = s.Identifier; declForSpan = s; break;
                case RecordDeclarationSyntax r:
                    ts = model.GetDeclaredSymbol(r);
                    // record struct vs record class
                    kind = r.ClassOrStructKeyword.IsKind(Microsoft.CodeAnalysis.CSharp.SyntaxKind.StructKeyword) ? 7 : 3;
                    nameTok = r.Identifier; declForSpan = r; break;
                case EnumDeclarationSyntax e: ts = model.GetDeclaredSymbol(e); kind = 5; nameTok = e.Identifier; declForSpan = e; break;
                case DelegateDeclarationSyntax d: ts = model.GetDeclaredSymbol(d); kind = 6; nameTok = d.Identifier; declForSpan = d; break;
            }
            if (kind < 0 || declForSpan is null) continue;

            var kindName = kind switch { 0 => "class", 1 => "interface", 2 => "struct", 3 => "record", 7 => "struct", 5 => "enum", _ => "delegate" };
            var span = declForSpan.GetLocation().GetLineSpan();
            var fq = ts is not null ? FqName(ts) : "";
            var containing = ts is not null ? ContainingName(ts) : "";
            string signature;
            if (kind == 6 && ts is not null)
            {
                var del = (node as DelegateDeclarationSyntax);
                var ret = del?.ReturnType.ToString() ?? "";
                var ps = del?.ParameterList?.Parameters.Count ?? 0;
                signature = $"delegate {ret} {nameTok.ValueText}(...)";
            }
            else signature = nameTok.ValueText;

            symbols.Add(new Dictionary<string, object?>
            {
                ["name"] = nameTok.ValueText,
                ["kind"] = kindName,
                ["start_line"] = span.StartLinePosition.Line + 1,
                ["end_line"] = span.EndLinePosition.Line + 1,
                ["fqname"] = fq,
                ["containing"] = containing,
                ["signature"] = signature
            });

            if (ts is not null)
            {
                // INJECTS_INTO for all constructors incl. synthesized primary ctors
                foreach (var ctor in ts.InstanceConstructors)
                {
                    foreach (var p in ctor.Parameters)
                    {
                        if (p.Type is not INamedTypeSymbol pt) continue;
                        var (pf, _) = ResolveToFile(pt);
                        if (pf is not null)
                            EmitRelation(rel, FqName(ctor), pf, FqName(pt), "INJECTS_INTO", "inferred",
                                $"ctor param {p.Name}: {pt.Name}", span.StartLinePosition.Line + 1);
                    }
                }

                // INHERITS (base class, non-object)
                if (ts.TypeKind is TypeKind.Class or TypeKind.Struct && ts.BaseType is not null)
                {
                    var bt = ts.BaseType;
                    if (bt.Name != "Object" && bt.ToDisplayString() != "object")
                    {
                        var (bf, bc) = ResolveToFile(bt);
                        if (bf is not null)
                            EmitRelation(rel, fq, bf, FqName(bt), "INHERITS", bc, $"base type {bt.Name}", span.StartLinePosition.Line + 1);
                        else if (IsProjectNamespace(bt))
                            AddUnresolved("ambiguous", $"base type file unresolved: {FqName(bt)}", span.StartLinePosition.Line + 1);
                    }
                }
                // IMPLEMENTS_INTERFACE
                foreach (var iface in ts.AllInterfaces)
                {
                    var iname = iface.Name;
                    if (iname is "IDisposable" or "IAsyncDisposable") continue;
                    var (inf, inc) = ResolveToFile(iface);
                    if (inf is not null)
                        EmitRelation(rel, fq, inf, FqName(iface.OriginalDefinition), "IMPLEMENTS_INTERFACE", inc, $"interface {iname}", span.StartLinePosition.Line + 1);
                    else if (IsProjectNamespace(iface))
                        AddUnresolved("ambiguous", $"interface file unresolved: {FqName(iface.OriginalDefinition)}", span.StartLinePosition.Line + 1);
                }
                // CONFIGURES_ENTITY: IEntityTypeConfiguration<T>
                foreach (var iface in ts.AllInterfaces)
                {
                    if (iface.OriginalDefinition.Name == "IEntityTypeConfiguration`1" &&
                        iface.OriginalDefinition.ContainingNamespace?.ToDisplayString() == "Microsoft.EntityFrameworkCore")
                    {
                        var entity = iface.TypeArguments.FirstOrDefault();
                        if (entity is INamedTypeSymbol ent)
                        {
                            var (ef, ec) = ResolveToFile(ent);
                            if (ef is not null)
                                EmitRelation(rel, fq, ef, FqName(ent), "CONFIGURES_ENTITY", ec, "IEntityTypeConfiguration<" + ent.Name + ">", span.StartLinePosition.Line + 1);
                        }
                    }
                }
                // hosted service detection
                if (InheritsOrImplements(ts, "BackgroundService", "Microsoft.Extensions.Hosting") ||
                    ts.AllInterfaces.Any(i => i.Name == "IHostedService"))
                    hostedServiceTypes.Add(ts);
            }
        }

        // --------------------------------------------------------------
        // Pass 2: members -> symbols; methods -> endpoints/authorize/DI/injection
        // --------------------------------------------------------------
        var entityUsageSeen = new HashSet<string>(StringComparer.Ordinal);

        foreach (var node in rootNode.DescendantNodes())
        {
            ISymbol? memberSym = null;
            string kindName = "";
            SyntaxNode? declNode = null;
            switch (node)
            {
                case MethodDeclarationSyntax m: memberSym = model.GetDeclaredSymbol(m); kindName = "method"; declNode = m; break;
                case ConstructorDeclarationSyntax c: memberSym = model.GetDeclaredSymbol(c); kindName = "constructor"; declNode = c; break;
                case PropertyDeclarationSyntax p: memberSym = model.GetDeclaredSymbol(p); kindName = "property"; declNode = p; break;
                case LocalFunctionStatementSyntax lf: memberSym = model.GetDeclaredSymbol(lf); kindName = "method"; declNode = lf; break;
            }
            if (memberSym is null || declNode is null) continue;

            // skip property accessors etc implicitly (not matched)
            var span = declNode.GetLocation().GetLineSpan();
            var line = span.StartLinePosition.Line + 1;
            var fq = FqName(memberSym);
            var containing = memberSym.ContainingSymbol is not null ? FqName(memberSym.ContainingSymbol) : "";

            // Only emit member symbols that live inside a type (skip local functions? keep them, kind method)
            var isLocal = node is LocalFunctionStatementSyntax;
            if (!isLocal || containing.Contains('.'))
            {
                var displayName = kindName == "constructor"
                    ? (memberSym.ContainingType is not null ? StripArity(memberSym.ContainingType.Name) : memberSym.Name)
                    : memberSym.Name;
                var symDict = new Dictionary<string, object?>
                {
                    ["name"] = displayName,
                    ["kind"] = kindName,
                    ["start_line"] = line,
                    ["end_line"] = span.EndLinePosition.Line + 1,
                    ["fqname"] = fq,
                    ["containing"] = containing,
                    ["signature"] = SignatureFor(memberSym)
                };
                if (memberSym is IMethodSymbol { IsAsync: true }) symDict["async"] = true;
                symbols.Add(symDict);
            }

            // async marker handled above; endpoints & attributes for methods
            if (memberSym is IMethodSymbol methodSym)
            {
                // INJECTS_INTO for constructors
                if (kindName == "constructor")
                {
                    foreach (var p in methodSym.Parameters)
                    {
                        if (p.Type is not INamedTypeSymbol pt) continue;
                        var (pf, pc) = ResolveToFile(pt);
                        if (pf is not null)
                            EmitRelation(rel, fq, pf, FqName(pt), "INJECTS_INTO", "inferred",
                                $"ctor param {p.Name}: {pt.Name}", line);
                    }
                }

                // endpoint detection
                if (node is MethodDeclarationSyntax md)
                {
                    DetectEndpoints(md, methodSym, model, rel, line, EmitRelationLocal, endpoints);
                }
            }
        }

        // Attribute-driven relations (Authorize on types/methods/properties).
        foreach (var attr in rootNode.DescendantNodes().OfType<AttributeSyntax>())
        {
            var attrName = attr.Name.ToString();
            var simple = attrName.Split('.').Last();
            if (simple is not ("Authorize" or "AuthorizeAttribute")) continue;
            var owner = AttributeOwnerSymbol(attr, model);
            if (owner is null) continue;
            var ownerFq = FqName(owner);
            var ownerLine = attr.GetLocation().GetLineSpan().StartLinePosition.Line + 1;
            var policy = ExtractAuthorizePolicy(attr, model, out var constSym, out var constFile, out var constConf);
            var toSymbol = constSym is not null ? FqName(constSym)
                : !string.IsNullOrEmpty(policy) ? "perm:" + policy
                : "authenticated";
            var toFile = constFile ?? rel;
            EmitRelation(rel, ownerFq, toFile, toSymbol, "AUTHORIZES", "static",
                $"[Authorize{(string.IsNullOrEmpty(policy) ? "" : $" Policy={policy}")}]", ownerLine);
        }

        // --------------------------------------------------------------
        // Pass 3: invocations -> CALLS_METHOD / INVOKES_HANDLER / USES_REPOSITORY / DI_REGISTERS
        // --------------------------------------------------------------
        foreach (var inv in rootNode.DescendantNodes().OfType<InvocationExpressionSyntax>())
        {
            var line = inv.GetLocation().GetLineSpan().StartLinePosition.Line + 1;
            var info = model.GetSymbolInfo(inv, CancellationToken.None);
            var method = info.Symbol as IMethodSymbol;
            if (method is null && info.CandidateSymbols.Length > 0)
            {
                AddUnresolved("ambiguous", $"ambiguous invocation: {inv.Expression}", line);
                continue;
            }
            if (method is null)
            {
                var exprType = model.GetTypeInfo(inv.Expression, CancellationToken.None).Type;
                if (exprType?.TypeKind == TypeKind.Dynamic)
                    AddUnresolved("dynamic-dispatch", $"dynamic invocation: {inv.Expression}", line);
                else if (LooksLikeReflection(inv))
                    AddUnresolved("reflection", $"reflection-style call: {inv}", line);
                continue;
            }

            var fromSym = EnclosingSymbol(inv, model);
            var fromFq = fromSym is not null ? FqName(fromSym) : "<top-level>";
            var target = method.ReducedFrom ?? method;
            var targetFq = FqName(target);
            var (tf, tc) = ResolveToFile(target);
            if (tf is not null)
            {
                EmitRelation(rel, fromFq, tf, targetFq, "CALLS_METHOD", tc,
                    $"{target.ContainingType?.Name}.{target.Name}", line);
            }
            else if (IsProjectNamespace(target))
            {
                AddUnresolved("ambiguous", $"call target file unresolved: {targetFq}", line);
            }

            // USES_REPOSITORY
            var containerName = target.ContainingType?.Name ?? "";
            if (containerName.EndsWith("Repository", StringComparison.Ordinal))
            {
                if (tf is not null)
                    EmitRelation(rel, fromFq, tf, targetFq, "USES_REPOSITORY", tc,
                        $"repository call {containerName}.{target.Name}", line);
            }

            // INVOKES_HANDLER: hosted service -> processor/handler/job
            if (tf is not null && fromSym is not null)
            {
                var encType = fromSym as INamedTypeSymbol ?? fromSym.ContainingType;
                if (encType is not null && hostedServiceTypes.Contains(encType) &&
                    (containerName.EndsWith("Processor", StringComparison.Ordinal) ||
                     containerName.EndsWith("Handler", StringComparison.Ordinal) ||
                     containerName.EndsWith("Job", StringComparison.Ordinal)))
                {
                    EmitRelation(rel, fromFq, tf, targetFq, "INVOKES_HANDLER", tc,
                        $"worker -> {containerName}.{target.Name}", line);
                }
            }

            // DI_REGISTERS
            DetectDiRegistration(inv, method, model, rel, fromFq, line, EmitRelationLocal, ResolveToFile);
        }

        // --------------------------------------------------------------
        // Pass 4: entity usage (READS_ENTITY / WRITES_ENTITY)
        // --------------------------------------------------------------
        foreach (var node in rootNode.DescendantNodes())
        {
            if (node is not IdentifierNameSyntax and not GenericNameSyntax) continue;
            // GetTypeInfo works for both type syntax and expression identifiers:
            // type usages yield the entity type; DbSet<T> property/field references
            // yield DbSet<T> whose type argument is the entity.
            ITypeSymbol? nodeType;
            try { nodeType = model.GetTypeInfo(node, CancellationToken.None).Type; }
            catch { continue; }
            if (nodeType is null) continue;

            INamedTypeSymbol? entity = null;
            string entityName = "";
            if (nodeType is INamedTypeSymbol nts && _index.EntityNames.Contains(nts.Name))
            {
                entity = nts; entityName = nts.Name;
            }
            else if (nodeType is INamedTypeSymbol mts &&
                     (mts.Name is "DbSet" || mts.Name is "DbSet`1") &&
                     mts.TypeArguments.Length == 1 &&
                     mts.TypeArguments[0] is INamedTypeSymbol ent &&
                     _index.EntityNames.Contains(ent.Name))
            {
                entity = ent; entityName = ent.Name;
            }
            if (entity is null) continue;

            var enc = EnclosingSymbol(node, model);
            var encFq = enc is not null ? FqName(enc) : "<top-level>";
            var encName = enc?.Name ?? "";
            var access = IsWriteContext(encName) ? "WRITES_ENTITY" : "READS_ENTITY";
            var key = $"{encFq}|{access}|{FqName(entity)}";
            if (!entityUsageSeen.Add(key)) continue;

            var (ef, ec) = ResolveToFile(entity);
            if (ef is null) { AddUnresolved("ambiguous", $"entity file unresolved: {FqName(entity)}"); continue; }
            var line = node.GetLocation().GetLineSpan().StartLinePosition.Line + 1;
            EmitRelation(rel, encFq, ef, FqName(entity), access, ec,
                $"entity {entityName} ({encName})", line);
        }

        // status
        var status = hasErrors ? "partial" : "ok";
        if (hasErrors)
            unresolved.Insert(0, Program.Unresolved("partial-compilation",
                "compilation diagnostics reported errors for this file; some symbols may be unresolved"));

        return new Dictionary<string, object?>
        {
            ["schema"] = "upi-semantic/1",
            ["provider"] = "csharp",
            ["file"] = rel,
            ["sha256"] = sha,
            ["status"] = status,
            ["language"] = "csharp",
            ["symbols"] = symbols,
            ["relations"] = relations,
            ["endpoints"] = endpoints,
            ["unresolved"] = unresolved
        };

        // local emit helper bound to rel (closure can't be used before declaration in some contexts;
        // EmitRelationLocal forwards to EmitRelation with from_file = rel)
        void EmitRelationLocal(string fromSymbol, string toFile, string toSymbol, string relation,
            string confidence, string evidence, int? line)
            => EmitRelation(rel, fromSymbol, toFile, toSymbol, relation, confidence, evidence, line);
    }

    // ------------------------------------------------------------------
    // helpers
    // ------------------------------------------------------------------

    /// <summary>
    /// True when the symbol's namespace starts with one of the configured project
    /// namespace prefixes (semantic.csharp.project_namespaces, passed as
    /// --namespace-prefixes). With no prefixes configured the answer is always
    /// false: no namespace constraint/preference is assumed. Unrestricted mode is
    /// the default and is opt-in; a project that wants "should this unresolved
    /// reference belong to my code?" hints must declare its namespaces.
    /// </summary>
    private bool IsProjectNamespace(ISymbol s)
    {
        if (_namespacePrefixes.Length == 0) return false;
        var ns = s.ContainingNamespace?.ToDisplayString() ?? "";
        if (ns.Length == 0) return false;
        foreach (var prefix in _namespacePrefixes)
            if (ns.StartsWith(prefix, StringComparison.Ordinal)) return true;
        return false;
    }

    private static bool InheritsOrImplements(INamedTypeSymbol ts, string name, string ns)
    {
        for (var b = ts.BaseType; b is not null; b = b.BaseType)
            if (b.Name == name && b.ContainingNamespace?.ToDisplayString() == ns) return true;
        return ts.AllInterfaces.Any(i => i.Name == name && i.ContainingNamespace?.ToDisplayString() == ns);
    }

    private static bool IsWriteContext(string memberName)
    {
        var n = memberName.ToLowerInvariant();
        string[] verbs = { "create", "add", "update", "delete", "remove", "save", "insert", "upsert",
            "set", "mark", "complete", "approve", "reject", "cancel", "close", "archive", "assign",
            "unassign", "link", "unlink", "import", "sync", "move", "restore", "publish", "submit",
            "withdraw", "activate", "deactivate", "enable", "disable", "register", "unregister",
            "join", "leave", "transfer", "convert", "merge", "split", "generate", "send", "notify",
            "attach", "detach", "post", "put", "patch" };
        return verbs.Any(v => n.Contains(v));
    }

    private static bool LooksLikeReflection(InvocationExpressionSyntax inv)
    {
        var text = inv.Expression.ToString();
        return text.Contains("GetMethod") || text.Contains("GetProperty") || text.Contains("GetField")
            || text.Contains("CreateInstance") || text.Contains(".Invoke(") || text.Contains("Assembly")
            || text.Contains("GetType(");
    }

    internal static string FqName(ISymbol? s)
    {
        if (s is null) return "";
        var parts = new List<string>();
        ISymbol? cur = s;
        while (cur is not null)
        {
            switch (cur)
            {
                case INamedTypeSymbol t:
                    parts.Add(StripArity(t.Name));
                    break;
                case IMethodSymbol m:
                    parts.Add(m.Name);
                    break;
                case IPropertySymbol p:
                    parts.Add(p.Name);
                    break;
                case IFieldSymbol f:
                    parts.Add(f.Name);
                    break;
                case INamespaceSymbol ns:
                    if (!ns.IsGlobalNamespace)
                    {
                        var d = ns.ToDisplayString();
                        if (d.Length > 0) parts.Add(d);
                    }
                    cur = null;
                    break;
                default:
                    if (cur.Name.Length > 0) parts.Add(cur.Name);
                    break;
            }
            if (cur is null) break;
            cur = cur.ContainingSymbol;
        }
        parts.Reverse();
        return string.Join(".", parts);
    }

    private static string StripArity(string name)
    {
        var i = name.IndexOf('`');
        return i >= 0 ? name[..i] : name;
    }

    private static string ContainingName(ISymbol s)
    {
        var c = s.ContainingSymbol;
        return c is null ? "" : FqName(c);
    }

    internal static string TypeKeyFor(ISymbol? s)
    {
        // "Ns.Outer.Inner.Type" matching SourceIndex keys
        if (s is not INamedTypeSymbol t) return "";
        var names = new List<string>();
        for (var cur = t; cur is not null; cur = cur.ContainingType)
            names.Insert(0, StripArity(cur.Name));
        var ns = t.ContainingNamespace?.ToDisplayString() ?? "";
        var all = new List<string>();
        if (ns.Length > 0) all.Add(ns);
        all.AddRange(names);
        return string.Join(".", all);
    }

    /// <summary>Member index key: "Ns.Type.Member" (or "Ns.Type.Member.ctor").</summary>
    private static string? IndexKeyFor(ISymbol? s)
    {
        switch (s)
        {
            case IMethodSymbol m:
            {
                var t = (m.ReducedFrom ?? m).ContainingType;
                if (t is null) return null;
                var memberName = m.MethodKind == MethodKind.Constructor ? ".ctor" : m.Name;
                var tk = TypeKeyFor(t);
                return tk.Length == 0 ? null : tk + "." + memberName;
            }
            case IPropertySymbol p:
            {
                if (p.ContainingType is null) return null;
                var tk = TypeKeyFor(p.ContainingType);
                return tk.Length == 0 ? null : tk + "." + p.Name;
            }
            case INamedTypeSymbol nt:
                return TypeKeyFor(nt);
            default:
                return null;
        }
    }

    private static string TypeKeyOnly(string memberKey)
    {
        // member keys are "Ns.Type(.Inner)*.Member"; the type key is ambiguous to
        // recover perfectly, but LookupMemberFile already falls back to the longest
        // prefix that exists. Here we return the member key minus last segment.
        var dot = memberKey.LastIndexOf('.');
        return dot > 0 ? memberKey[..dot] : memberKey;
    }

    internal static string SignatureFor(ISymbol s)
    {
        switch (s)
        {
            case IMethodSymbol m:
            {
                var ps = string.Join(", ", m.Parameters.Select(p =>
                    p.Type.ToDisplayString(ShortTypeFormat) + " " + p.Name));
                if (m.MethodKind == MethodKind.Constructor)
                    return $"{(m.ContainingType is not null ? StripArity(m.ContainingType.Name) : m.Name)}({ps})";
                var tp = m.TypeParameters.Length > 0
                    ? "<" + string.Join(", ", m.TypeParameters.Select(t => t.Name)) + ">"
                    : "";
                var ret = m.ReturnType.ToDisplayString(ShortTypeFormat);
                return $"{ret} {m.Name}{tp}({ps})";
            }
            case IPropertySymbol p:
                return $"{p.Type.ToDisplayString(ShortTypeFormat)} {p.Name}";
            case INamedTypeSymbol t:
                return t.Name;
            default:
                return s.Name;
        }
    }

    private static ISymbol? EnclosingSymbol(SyntaxNode node, SemanticModel model)
    {
        for (var n = node.Parent; n is not null; n = n.Parent)
        {
            ISymbol? s = n switch
            {
                MethodDeclarationSyntax m => model.GetDeclaredSymbol(m),
                ConstructorDeclarationSyntax c => model.GetDeclaredSymbol(c),
                PropertyDeclarationSyntax p => model.GetDeclaredSymbol(p),
                LocalFunctionStatementSyntax lf => model.GetDeclaredSymbol(lf),
                ClassDeclarationSyntax c => model.GetDeclaredSymbol(c),
                StructDeclarationSyntax st => model.GetDeclaredSymbol(st),
                InterfaceDeclarationSyntax i => model.GetDeclaredSymbol(i),
                RecordDeclarationSyntax r => model.GetDeclaredSymbol(r),
                EnumDeclarationSyntax e => model.GetDeclaredSymbol(e),
                _ => null
            };
            if (s is not null) return s;
        }
        return null;
    }

    private static ISymbol? AttributeOwnerSymbol(AttributeSyntax attr, SemanticModel model)
    {
        for (var n = attr.Parent; n is not null; n = n.Parent)
        {
            ISymbol? s = n switch
            {
                MethodDeclarationSyntax m => model.GetDeclaredSymbol(m),
                ConstructorDeclarationSyntax c => model.GetDeclaredSymbol(c),
                PropertyDeclarationSyntax p => model.GetDeclaredSymbol(p),
                ClassDeclarationSyntax c => model.GetDeclaredSymbol(c),
                StructDeclarationSyntax st => model.GetDeclaredSymbol(st),
                InterfaceDeclarationSyntax i => model.GetDeclaredSymbol(i),
                RecordDeclarationSyntax r => model.GetDeclaredSymbol(r),
                _ => null
            };
            if (s is not null) return s;
        }
        return null;
    }

    private static string? ExtractAuthorizePolicy(AttributeSyntax attr, SemanticModel model,
        out ISymbol? constSym, out string? constFile, out string conf)
    {
        constSym = null; constFile = null; conf = "";
        if (attr.ArgumentList is null) return null;
        foreach (var arg in attr.ArgumentList.Arguments)
        {
            var isPolicy = arg.NameEquals?.Name.Identifier.ValueText == "Policy"
                        || (arg.NameColon is null && arg.NameEquals is null);
            if (!isPolicy) continue;
            var expr = arg.Expression;
            // string literal
            if (expr is LiteralExpressionSyntax lit && lit.IsKind(Microsoft.CodeAnalysis.CSharp.SyntaxKind.StringLiteralExpression))
                return lit.Token.ValueText;
            // constant via semantic model
            var c = model.GetConstantValue(expr, CancellationToken.None);
            if (c.HasValue && c.Value is string sv) return sv;
            var sym = model.GetSymbolInfo(expr, CancellationToken.None).Symbol;
            if (sym is IFieldSymbol { HasConstantValue: true } fs && fs.ConstantValue is string fv)
            {
                constSym = fs;
                return fv;
            }
            return expr.ToString();
        }
        return null;
    }

    // ------------------------------------------------------------------
    // endpoints
    // ------------------------------------------------------------------

    private void DetectEndpoints(MethodDeclarationSyntax md, IMethodSymbol methodSym, SemanticModel model,
        string rel, int line,
        Action<string, string, string, string, string, string, int?> emit,
        List<Dictionary<string, object?>> endpoints)
    {
        // gather class-level route + controller name from the enclosing type declaration
        var classRoute = "";
        string? controllerName = null;
        for (var n = md.Parent; n is not null; n = n.Parent)
        {
            if (n is BaseTypeDeclarationSyntax bt)
            {
                controllerName = bt switch
                {
                    ClassDeclarationSyntax c => c.Identifier.ValueText,
                    RecordDeclarationSyntax r => r.Identifier.ValueText,
                    StructDeclarationSyntax st => st.Identifier.ValueText,
                    InterfaceDeclarationSyntax i => i.Identifier.ValueText,
                    _ => ""
                };
                foreach (var al in bt.AttributeLists)
                foreach (var a in al.Attributes)
                {
                    var nm = a.Name.ToString().Split('.').Last();
                    if (nm is "Route" or "RouteAttribute")
                    {
                        var t = ConstString(a, model);
                        if (t is not null) classRoute = t;
                    }
                }
                break;
            }
        }

        var actionName = md.Identifier.ValueText;
        var methodFq = FqName(methodSym);
        var typeFq = methodSym.ContainingType is not null ? FqName(methodSym.ContainingType) : "";

        foreach (var al in md.AttributeLists)
        foreach (var attr in al.Attributes)
        {
            var nm = attr.Name.ToString().Split('.').Last();
            var nmCore = nm.EndsWith("Attribute") ? nm[..^9] : nm;
            string? verb = nmCore switch
            {
                "HttpGet" => "GET", "HttpPost" => "POST", "HttpPut" => "PUT",
                "HttpDelete" => "DELETE", "HttpPatch" => "PATCH", "HttpHead" => "HEAD",
                "HttpOptions" => "OPTIONS", "HttpTrace" => "TRACE", _ => null
            };
            string? template = null;
            var isRoute = nmCore is "Route";
            if (verb is null && !isRoute) continue;
            if (isRoute && verb is null)
            {
                // method-level [Route] without verb
            }
            template = ConstString(attr, model);

            var path = CombineRoute(classRoute, template, controllerName ?? "", actionName);
            if (path is null) continue;
            var httpMethod = verb ?? "ANY";
            endpoints.Add(new Dictionary<string, object?>
            {
                ["method"] = httpMethod,
                ["path"] = path,
                ["action"] = actionName,
                ["line"] = line,
                ["symbol"] = methodFq
            });
            emit(typeFq, rel, methodFq, "EXPOSES_ENDPOINT", "static", $"{httpMethod} {path}", line);
        }

        // AcceptVerbs
        foreach (var al in md.AttributeLists)
        foreach (var attr in al.Attributes)
        {
            var nm = attr.Name.ToString().Split('.').Last();
            var nmCore = nm.EndsWith("Attribute") ? nm[..^9] : nm;
            if (nmCore != "AcceptVerbs") continue;
            var verbs = new List<string>();
            if (attr.ArgumentList is not null)
            foreach (var a in attr.ArgumentList.Arguments)
            {
                var v = ConstStringValue(a.Expression, model);
                if (v is not null) verbs.Add(v.ToUpperInvariant());
            }
            var template = ConstString(attr, model);
            var path = CombineRoute(classRoute, template, controllerName ?? "", actionName);
            if (path is null) continue;
            foreach (var v in verbs.Distinct())
            {
                endpoints.Add(new Dictionary<string, object?>
                {
                    ["method"] = v,
                    ["path"] = path,
                    ["action"] = actionName,
                    ["line"] = line,
                    ["symbol"] = methodFq
                });
                emit(typeFq, rel, methodFq, "EXPOSES_ENDPOINT", "static", $"{v} {path}", line);
            }
        }
    }

    private static string? ConstString(AttributeSyntax attr, SemanticModel model)
    {
        if (attr.ArgumentList is null) return null;
        foreach (var a in attr.ArgumentList.Arguments)
        {
            if (a.NameEquals is not null || a.NameColon is not null) continue;
            var v = ConstStringValue(a.Expression, model);
            if (v is not null) return v;
        }
        return null;
    }

    private static string? ConstStringValue(ExpressionSyntax expr, SemanticModel model)
    {
        if (expr is LiteralExpressionSyntax lit && lit.IsKind(Microsoft.CodeAnalysis.CSharp.SyntaxKind.StringLiteralExpression))
            return lit.Token.ValueText;
        var c = model.GetConstantValue(expr, CancellationToken.None);
        return c.HasValue ? c.Value?.ToString() : null;
    }

    private static string? CombineRoute(string classRoute, string? actionRoute, string controllerName, string actionName)
{
        string Sub(string s)
        {
            s = s.Replace("[controller]", controllerName.EndsWith("Controller", StringComparison.OrdinalIgnoreCase)
                ? controllerName[..^"Controller".Length] : controllerName, StringComparison.OrdinalIgnoreCase);
            s = s.Replace("[action]", actionName, StringComparison.OrdinalIgnoreCase);
            s = s.Replace("[area]", "", StringComparison.OrdinalIgnoreCase);
            return s;
        }

        var cr = classRoute.Length > 0 ? Sub(classRoute) : "";
        var ar = actionRoute is null ? "" : Sub(actionRoute);
        string path;
        if (ar.StartsWith("~/")) path = ar[2..];
        else if (ar.StartsWith("/")) path = ar;
        else
        {
            var combined = cr.TrimEnd('/') + (ar.Length > 0 ? "/" + ar.TrimStart('/') : "");
            path = combined;
        }
        path = "/" + path.TrimStart('/');
        // collapse duplicate slashes (keep it simple)
        while (path.Contains("//")) path = path.Replace("//", "/");
        return path == "/" && cr.Length == 0 && (actionRoute is null || actionRoute.Length == 0) ? null : path;
    }

    // ------------------------------------------------------------------
    // DI registrations
    // ------------------------------------------------------------------

    private void DetectDiRegistration(InvocationExpressionSyntax inv, IMethodSymbol method,
        SemanticModel model, string rel, string fromFq, int line,
        Action<string, string, string, string, string, string, int?> emit,
        Func<ISymbol?, (string? file, string conf)> resolve)
    {
        var name = method.Name;
        var lname = name.ToLowerInvariant();
        bool isLifetime = lname.Contains("scoped") || lname.Contains("singleton") || lname.Contains("transient")
            || lname.Contains("hostedservice") || lname.Contains("dbcontext");
        if (!isLifetime) return;
        // must look like an IServiceCollection extension: name starts with Add/TryAdd
        if (!(name.StartsWith("Add", StringComparison.Ordinal) || name.StartsWith("TryAdd", StringComparison.Ordinal))) return;

        ITypeSymbol[]? typeArgs = null;
        if (method.TypeArguments.Length > 0)
            typeArgs = method.TypeArguments.ToArray();
        else
        {
            // try typeof(...) arguments
            var typeofs = inv.ArgumentList.Arguments
                .Select(a => a.Expression)
                .OfType<TypeOfExpressionSyntax>()
                .Select(t => model.GetTypeInfo(t.Type, CancellationToken.None).Type as INamedTypeSymbol)
                .Where(t => t is not null)
                .Cast<INamedTypeSymbol>()
                .ToList();
            if (typeofs.Count > 0) typeArgs = typeofs.Cast<ITypeSymbol>().ToArray();
        }
        if (typeArgs is null || typeArgs.Length == 0) return;

        var service = typeArgs[0] as INamedTypeSymbol;
        var impl = typeArgs.Length > 1 ? typeArgs[1] as INamedTypeSymbol : service;
        if (service is null && impl is null) return;

        var lifetime = lname.Contains("singleton") || lname.Contains("hostedservice") ? "Singleton"
            : lname.Contains("transient") ? "Transient"
            : lname.Contains("scoped") || lname.Contains("dbcontext") ? "Scoped"
            : "Unknown";

        var target = impl ?? service!;
        var svcFq = service is not null ? FqName(service) : "?";
        var implFq = impl is not null ? FqName(impl) : svcFq;
        var (tf, tc) = resolve(target);
        if (tf is null)
        {
            // DI target in another module we can't map: still record with unresolved file? Contract:
            // undetermined target file -> unresolved. Add once.
            return;
        }
        emit(fromFq, tf, implFq, "DI_REGISTERS", tc,
            $"{name} service={svcFq} impl={implFq} lifetime={lifetime}", line);
    }
}
