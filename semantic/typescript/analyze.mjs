#!/usr/bin/env node
/**
 * UPI TypeScript Compiler API semantic analyzer (project-agnostic).
 *
 * Emits one "upi-semantic/1" record per requested source file. The whole
 * program (tsconfig include set) is loaded once so the checker resolves
 * imports, aliases ("@/", "@api/", ...), JSX component references and call
 * targets across the app.
 *
 * Usage:
 *   node analyze.mjs --root <repoRoot> --files-file <list.txt> --out <out.json>
 *   node analyze.mjs --root <repoRoot> --files a.tsx,b.tsx --out -
 *
 * Options:
 *   --root        repository root (default: cwd)
 *   --app-dir     app dir relative to root (default: ".", which auto-discovers
 *                 the nearest tsconfig program directory from the root)
 *   --tsconfig    tsconfig path relative to app dir (default: tsconfig.app.json,
 *                 falls back to tsconfig.json)
 *   --files       comma separated repo-relative paths
 *   --files-file  newline separated repo-relative paths
 *   --out         output JSON path, or "-" for stdout (default: stdout)
 */
import fs from "node:fs";
import path from "node:path";
import crypto from "node:crypto";
import { createRequire } from "node:module";
import { pathToFileURL } from "node:url";

const SCHEMA = "upi-semantic/1";
const SOURCE_EXTS = new Set([".ts", ".tsx", ".js", ".jsx", ".mts", ".cts"]);

// ---------------------------------------------------------------------------
// args
// ---------------------------------------------------------------------------
function parseArgs(argv) {
  const args = { root: process.cwd(), appDir: ".", tsconfig: null, files: [], filesFile: null, out: "-" };
  for (let i = 0; i < argv.length; i += 1) {
    const a = argv[i];
    const next = () => argv[++i];
    if (a === "--root") args.root = next();
    else if (a === "--app-dir") args.appDir = next();
    else if (a === "--tsconfig") args.tsconfig = next();
    else if (a === "--files") args.files.push(...next().split(",").map((s) => s.trim()).filter(Boolean));
    else if (a === "--files-file") args.filesFile = next();
    else if (a === "--out") args.out = next();
    else if (a === "--help" || a === "-h") { console.log("see header comment"); process.exit(0); }
  }
  if (args.filesFile) {
    const text = fs.readFileSync(args.filesFile, "utf8");
    args.files.push(...text.split(/\r?\n/).map((s) => s.trim()).filter(Boolean));
  }
  return args;
}

const args = parseArgs(process.argv.slice(2));
const rootAbs = path.resolve(args.root);

// ---------------------------------------------------------------------------
// app dir resolution: "." auto-discovers the nearest tsconfig program directory
// ---------------------------------------------------------------------------
const TSCONFIG_NAMES = ["tsconfig.app.json", "tsconfig.json"];
const SKIP_DIRS = new Set(["node_modules", "dist", "build", "coverage", ".git", ".next",
  ".nuxt", ".turbo", ".cache", "out", "vendor", ".venv", "__pycache__"]);

function dirHasTsconfig(absDir) {
  if (args.tsconfig && fs.existsSync(path.join(absDir, args.tsconfig))) return true;
  return TSCONFIG_NAMES.some((n) => fs.existsSync(path.join(absDir, n)));
}

function discoverAppDir() {
  let level = [rootAbs];
  for (let depth = 0; depth <= 2 && level.length > 0; depth += 1) {
    const sorted = [...level].sort();
    for (const dir of sorted) {
      if (dirHasTsconfig(dir)) {
        return path.relative(rootAbs, dir).split(path.sep).join("/") || ".";
      }
    }
    const next = [];
    for (const dir of sorted) {
      let entries = [];
      try { entries = fs.readdirSync(dir, { withFileTypes: true }); } catch { continue; }
      for (const e of entries.sort((a, b) => a.name.localeCompare(b.name))) {
        if (!e.isDirectory()) continue;
        if (SKIP_DIRS.has(e.name) || e.name.startsWith(".")) continue;
        next.push(path.join(dir, e.name));
      }
    }
    level = next;
  }
  return null;
}

let appDirArg = String(args.appDir || ".").replace(/\\/g, "/").replace(/^\.\/+/, "").replace(/\/+$/, "");
if (!appDirArg || appDirArg === ".") {
  appDirArg = discoverAppDir() || ".";
}
args.appDir = appDirArg;
const appDirAbs = path.resolve(rootAbs, args.appDir);

// ---------------------------------------------------------------------------
// load typescript: prefer the app's own node_modules, fall back to repo root
// ---------------------------------------------------------------------------
function loadTypeScript() {
  const req = createRequire(pathToFileURL(path.join(appDirAbs, "package.json")));
  try { return req("typescript"); } catch { /* fall through */ }
  try {
    const reqRoot = createRequire(pathToFileURL(path.join(rootAbs, "package.json")));
    return reqRoot("typescript");
  } catch { /* fall through */ }
  return null;
}
const ts = loadTypeScript();
if (!ts) {
  process.stdout.write(JSON.stringify({ error: "typescript package not resolvable", records: [] }));
  process.exit(0);
}
// A resolvable package is not necessarily the compiler API (e.g. TypeScript 7
// preview stubs expose no ts.sys/createProgram). Degrade instead of crashing.
if (typeof ts.sys !== "object" || typeof ts.createProgram !== "function") {
  process.stdout.write(JSON.stringify({
    error: `typescript package is not usable as a compiler API (version ${ts.version || "unknown"}); TypeScript 5.x is required`,
    records: [],
  }));
  process.exit(0);
}

// ---------------------------------------------------------------------------
// program
// ---------------------------------------------------------------------------
function pickTsconfig() {
  const candidates = args.tsconfig
    ? [args.tsconfig]
    : ["tsconfig.app.json", "tsconfig.json"];
  for (const rel of candidates) {
    const abs = path.join(appDirAbs, rel);
    if (fs.existsSync(abs)) return abs;
  }
  return null;
}

const tsconfigAbs = pickTsconfig();
if (!tsconfigAbs) {
  process.stdout.write(JSON.stringify({ error: `no tsconfig under ${appDirAbs}`, records: [] }));
  process.exit(0);
}

const configFile = ts.readConfigFile(tsconfigAbs, ts.sys.readFile);
if (configFile.error) {
  process.stdout.write(JSON.stringify({ error: `tsconfig parse error: ${ts.flattenDiagnosticMessageText(configFile.error.messageText, " ")}`, records: [] }));
  process.exit(0);
}
const parsed = ts.parseJsonConfigFileContent(configFile.config, ts.sys, path.dirname(tsconfigAbs), undefined, tsconfigAbs);
// Analyze .js/.jsx too when allowJs is off in the checked-in config; the
// compiler options otherwise stay identical to the app's own tsconfig.
parsed.options.allowJs = true;
parsed.options.checkJs = false;

let program;
try {
  program = ts.createProgram({ rootNames: parsed.fileNames, options: parsed.options });
} catch (error) {
  process.stdout.write(JSON.stringify({ error: `createProgram failed: ${error.message}`, records: [] }));
  process.exit(0);
}
const checker = program.getTypeChecker();
const compilerOptions = parsed.options;

// ---------------------------------------------------------------------------
// shared helpers
// ---------------------------------------------------------------------------
function toRel(fileName) {
  return path.relative(rootAbs, fileName).split(path.sep).join("/");
}
function sha256File(absPath) {
  try { return crypto.createHash("sha256").update(fs.readFileSync(absPath)).digest("hex"); }
  catch { return null; }
}
function isUnderApp(fileName) {
  const rel = toRel(fileName);
  if (args.appDir === "." || args.appDir === "") return true;
  return rel === args.appDir || rel.startsWith(`${args.appDir}/`);
}
function declFileOfSymbol(symbol) {
  if (!symbol) return null;
  let s = symbol;
  try {
    if (s.flags & ts.SymbolFlags.Alias) s = checker.getAliasedSymbol(s);
  } catch { /* keep original */ }
  const decls = s.declarations || (s.valueDeclaration ? [s.valueDeclaration] : []);
  for (const d of decls) {
    const sf = d.getSourceFile && d.getSourceFile();
    if (sf) return { file: toRel(sf.fileName), name: s.name || (d.name && d.name.text) || null, decl: d };
  }
  return s.name ? { file: null, name: s.name, decl: null } : null;
}
function resolveModuleFile(spec, containingFileName) {
  try {
    const res = ts.resolveModuleName(spec, containingFileName, compilerOptions, ts.sys).resolvedModule;
    return res ? toRel(res.resolvedFileName) : null;
  } catch { return null; }
}
function truncate(text, max = 160) {
  const clean = String(text).replace(/\s+/g, " ").trim();
  return clean.length > max ? `${clean.slice(0, max)}…` : clean;
}

// endpoints.* registry: lazily built map of "a.b.c" -> AST node inside the
// resolved endpoints module (e.g. src/api/endpoints.ts).
const endpointsIndexCache = new Map(); // moduleFile -> Map<dottedPath, node>
function buildEndpointsIndex(moduleFileAbs) {
  if (endpointsIndexCache.has(moduleFileAbs)) return endpointsIndexCache.get(moduleFileAbs);
  const sf = program.getSourceFile(moduleFileAbs);
  const map = new Map();
  const unwrap = (e) => {
    while (e && (ts.isAsExpression(e) || ts.isSatisfiesExpression(e)
        || ts.isParenthesizedExpression(e) || ts.isNonNullExpression(e))) e = e.expression;
    return e;
  };
  if (sf) {
    const visitObj = (obj, prefix) => {
      for (const prop of obj.properties) {
        if (!ts.isPropertyAssignment(prop) && !ts.isShorthandPropertyAssignment(prop) && !ts.isMethodDeclaration(prop)) continue;
        const name = prop.name && (ts.isIdentifier(prop.name) || ts.isStringLiteral(prop.name)) ? prop.name.text : null;
        if (!name) continue;
        const key = prefix ? `${prefix}.${name}` : name;
        let init = ts.isPropertyAssignment(prop) ? prop.initializer
          : ts.isMethodDeclaration(prop) ? prop : prop.initializer;
        init = unwrap(init);
        if (init && ts.isObjectLiteralExpression(init)) visitObj(init, key);
        else if (init) map.set(key, init);
      }
    };
    ts.forEachChild(sf, function find(node) {
      if (ts.isVariableDeclaration(node) && ts.isIdentifier(node.name) && node.name.text === "endpoints") {
        const init = unwrap(node.initializer);
        if (init && ts.isObjectLiteralExpression(init)) visitObj(init, "");
      }
      ts.forEachChild(node, find);
    });
  }
  endpointsIndexCache.set(moduleFileAbs, map);
  return map;
}

// Reconstruct an "/api/..." path pattern from an endpoints.* leaf node.
function patternFromExpr(expr, depth = 0) {
  if (!expr || depth > 6) return "{}";
  if (ts.isStringLiteral(expr) || ts.isNoSubstitutionTemplateLiteral(expr)) return expr.text;
  if (ts.isTemplateExpression(expr)) {
    let out = expr.head.text;
    for (const span of expr.templateSpans) {
      out += patternFromExpr(span.expression, depth + 1) + span.literal.text;
    }
    return out;
  }
  if (ts.isCallExpression(expr)) {
    // e.g. id("/api/projects", v) or encodeURIComponent wrappers
    const args = expr.arguments;
    for (const a of args) {
      if ((ts.isStringLiteral(a) || ts.isNoSubstitutionTemplateLiteral(a)) && a.text.includes("/api/")) {
        return args.length > 1 ? `${a.text}/{}` : a.text;
      }
    }
    return "{}";
  }
  if (ts.isConditionalExpression(expr)) {
    return patternFromExpr(expr.whenTrue, depth + 1);
  }
  if (ts.isBinaryExpression(expr) && expr.operatorToken.kind === ts.SyntaxKind.QuestionQuestionToken) {
    return patternFromExpr(expr.left, depth + 1);
  }
  if (ts.isParenthesizedExpression(expr)) return patternFromExpr(expr.expression, depth + 1);
  if (ts.isIdentifier(expr)) return "{}";
  return "{}";
}
function pathFromEndpointsLeaf(node) {
  if (!node) return null;
  let pattern = null;
  const visit = (n, d = 0) => {
    if (pattern || d > 8) return;
    if (ts.isStringLiteral(n) || ts.isNoSubstitutionTemplateLiteral(n)) {
      if (n.text.includes("/api/")) {
        // literal used as id(base, v) first arg -> append a param segment
        const p = n.parent;
        if (p && ts.isCallExpression(p) && p.arguments[0] === n && p.arguments.length > 1) {
          pattern = `${n.text}/{}`;
        } else pattern = n.text;
      }
      return;
    }
    if (ts.isTemplateExpression(n)) {
      const p = patternFromExpr(n);
      if (p.includes("/api/")) { pattern = p; return; }
    }
    ts.forEachChild(n, (c) => visit(c, d + 1));
  };
  visit(node);
  return pattern;
}

// Resolve an expression like endpoints.projects.audit(projectId) to a path.
function resolveEndpointsPath(expr) {
  // collect dotted member chain, e.g. endpoints.projects.audit
  const parts = [];
  let cur = expr;
  while (cur && ts.isPropertyAccessExpression(cur)) {
    parts.unshift(cur.name.text);
    cur = cur.expression;
  }
  if (!cur || !ts.isIdentifier(cur) || cur.text !== "endpoints") return null;
  const dotted = parts.join(".");
  const dbg = process.env.UPI_TS_DEBUG ? (m) => console.error(`[endpoints] ${m}`) : () => {};
  // find the endpoints import -> module file
  const sym = checker.getSymbolAtLocation(cur);
  let exprText = "?";
  try { exprText = expr.getText(); } catch { /* synthetic node */ }
  dbg(`expr=${exprText} sym=${sym ? sym.name : "none"}`);
  let moduleFile = null;
  if (sym) {
    const target = declFileOfSymbol(sym);
    dbg(`target=${target ? `${target.file}#${target.name}` : "null"}`);
    if (target && target.file) moduleFile = path.join(rootAbs, target.file);
  }
  if (!moduleFile) {
    dbg("no moduleFile");
    return null;
  }
  const sfCheck = program.getSourceFile(moduleFile);
  dbg(`moduleFile=${moduleFile} sf=${sfCheck ? "ok" : "MISSING"}`);
  const index = buildEndpointsIndex(moduleFile);
  dbg(`index size=${index.size} keys sample=${[...index.keys()].slice(0, 5).join(",")}`);
  // longest-prefix match: endpoints.projects.audit(...) may index "projects.audit"
  for (let i = parts.length; i > 0; i -= 1) {
    const key = parts.slice(0, i).join(".");
    if (index.has(key)) return { path: pathFromEndpointsLeaf(index.get(key)), key };
  }
  return null;
}

// Extract a static "/api/..." path from a call argument expression.
function extractApiPath(arg) {
  if (!arg) return null;
  if (process.env.UPI_TS_DEBUG) { try { console.error(`[path] kind=${ts.SyntaxKind[arg.kind]} text=${truncate(arg.getText(), 80)}`); } catch {} }
  if (ts.isStringLiteral(arg) || ts.isNoSubstitutionTemplateLiteral(arg)) {
    return arg.text.startsWith("/") ? arg.text : null;
  }
  if (ts.isTemplateExpression(arg)) {
    let out = arg.head.text;
    for (const span of arg.templateSpans) out += `{param}${span.literal.text}`;
    return out.startsWith("/") ? out : null;
  }
  if (ts.isCallExpression(arg) && ts.isIdentifier(arg.expression) && arg.expression.text === "url"
      && arg.arguments.length > 0) {
    return extractApiPath(arg.arguments[0]);
  }
  if (ts.isIdentifier(arg)) {
    // one-level const resolution: const PATH = "/api/..."
    const sym = checker.getSymbolAtLocation(arg);
    const t = declFileOfSymbol(sym);
    if (t && t.decl && ts.isVariableDeclaration(t.decl) && t.decl.initializer) {
      return extractApiPath(t.decl.initializer);
    }
  }
  if (ts.isPropertyAccessExpression(arg)) {
    const res = resolveEndpointsPath(arg);
    if (res && res.path) return res.path;
    // call form endpoints.x.y(...) is a CallExpression, handled by caller
  }
  return null;
}

const API_METHODS = {
  get: "GET", post: "POST", put: "PUT", patch: "PATCH",
  delete: "DELETE", del: "DELETE", upload: "POST", download: "GET",
};

// ---------------------------------------------------------------------------
// per-file analysis
// ---------------------------------------------------------------------------
function lineAndEnd(sf, node) {
  const start = sf.getLineAndCharacterOfPosition(node.getStart(sf)).line + 1;
  const end = sf.getLineAndCharacterOfPosition(node.getEnd()).line + 1;
  return { start, end };
}

function containsJsx(node, budget = { n: 0 }) {
  let found = false;
  const visit = (n) => {
    if (found || budget.n > 20000) return;
    budget.n += 1;
    if (ts.isJsxElement(n) || ts.isJsxSelfClosingElement(n) || ts.isJsxFragment(n)) { found = true; return; }
    ts.forEachChild(n, visit);
  };
  visit(node);
  return found;
}

function analyzeFile(relPath) {
  const absPath = path.join(rootAbs, relPath);
  const record = {
    schema: SCHEMA,
    provider: "typescript",
    file: relPath,
    sha256: sha256File(absPath),
    status: "ok",
    language: "typescript",
    symbols: [],
    relations: [],
    endpoints: [],
    unresolved: [],
  };
  const sf = program.getSourceFile(absPath);
  if (!sf) {
    record.status = "skipped";
    record.unresolved.push({ kind: "unresolved-alias", detail: "file not part of the tsconfig program", line: 0 });
    return record;
  }
  const ext = path.extname(relPath).toLowerCase();
  const fileStem = path.basename(relPath).replace(/\.(tsx?|jsx?)$/, "");
  const symbols = [];
  const relations = record.relations;
  const endpoints = record.endpoints;
  const unresolved = record.unresolved;

  const addRelation = (rel) => { if (relations.length < 4000) relations.push(rel); };
  const addUnresolved = (u) => { if (unresolved.length < 500) unresolved.push(u); };

  // ---- symbol table (top-level declarations) ------------------------------
  const addSymbol = (name, kind, node, signature) => {
    const { start, end } = lineAndEnd(sf, node);
    symbols.push({
      name, kind, start_line: start, end_line: end,
      fqname: `${fileStem}.${name}`, containing: "module",
      signature: truncate(signature || node.getText(sf), 240),
    });
  };
  const fnKind = (name, node) => {
    if (/^use[A-Z0-9]/.test(name)) return "hook";
    if ((ext === ".tsx" || ext === ".jsx") && containsJsx(node)) return "component";
    return "function";
  };

  for (const st of sf.statements) {
    try {
      if (ts.isFunctionDeclaration(st) && st.name) {
        addSymbol(st.name.text, fnKind(st.name.text, st), st);
      } else if (ts.isClassDeclaration(st) && st.name) {
        addSymbol(st.name.text, "class", st);
      } else if (ts.isInterfaceDeclaration(st)) {
        addSymbol(st.name.text, "interface", st);
      } else if (ts.isTypeAliasDeclaration(st)) {
        addSymbol(st.name.text, "type", st);
      } else if (ts.isEnumDeclaration(st)) {
        addSymbol(st.name.text, "const", st);
      } else if (ts.isVariableStatement(st)) {
        for (const d of st.declarationList.declarations) {
          if (!ts.isIdentifier(d.name)) continue;
          const init = d.initializer;
          if (init && (ts.isArrowFunction(init) || ts.isFunctionExpression(init))) {
            addSymbol(d.name.text, fnKind(d.name.text, init), d);
          } else {
            const { start, end } = lineAndEnd(sf, d);
            symbols.push({
              name: d.name.text, kind: "const", start_line: start, end_line: end,
              fqname: `${fileStem}.${d.name.text}`, containing: "module",
              signature: truncate(d.getText(sf), 240),
            });
          }
        }
      }
    } catch { /* skip malformed statement */ }
  }
  symbols.sort((a, b) => a.start_line - b.start_line);
  record.symbols = symbols;

  // offset-indexed symbol ranges for enclosing lookups
  const rangeSymbols = [];
  for (const st of sf.statements) {
    const name = ts.isFunctionDeclaration(st) && st.name ? st.name.text
      : ts.isClassDeclaration(st) && st.name ? st.name.text
      : ts.isInterfaceDeclaration(st) ? st.name.text
      : ts.isTypeAliasDeclaration(st) ? st.name.text
      : ts.isEnumDeclaration(st) ? st.name.text
      : null;
    if (name) rangeSymbols.push({ name, start: st.getStart(sf), end: st.getEnd() });
    else if (ts.isVariableStatement(st)) {
      for (const d of st.declarationList.declarations) {
        if (ts.isIdentifier(d.name)) rangeSymbols.push({ name: d.name.text, start: d.getStart(sf), end: d.getEnd() });
      }
    }
  }
  rangeSymbols.sort((a, b) => a.start - b.start);
  const symbolAt = (pos) => {
    let best = null;
    for (const r of rangeSymbols) {
      if (r.start <= pos && pos <= r.end) { if (!best || r.start >= best.start) best = r; }
      else if (r.start > pos) break;
    }
    return best ? best.name : fileStem;
  };

  // ---- import / re-export relations ---------------------------------------
  const importBindings = new Map(); // local name -> {file, exportedName, kind}
  for (const st of sf.statements) {
    if (ts.isImportDeclaration(st) && ts.isStringLiteral(st.moduleSpecifier)) {
      const spec = st.moduleSpecifier.text;
      const line = sf.getLineAndCharacterOfPosition(st.getStart(sf)).line + 1;
      const moduleFile = resolveModuleFile(spec, sf.fileName);
      const clause = st.importClause;
      if (!moduleFile) {
        addUnresolved({ kind: "unresolved-alias", detail: `cannot resolve module "${spec}"`, line });
        continue;
      }
      const emit = (localName, exportedName, conf) => {
        addRelation({
          from_file: relPath, from_symbol: fileStem, to_file: moduleFile,
          to_symbol: exportedName, relation: "IMPORTS_SYMBOL",
          confidence: conf, evidence: `import ${localName} from "${spec}"`, line,
        });
        importBindings.set(localName, { file: moduleFile, exported: exportedName, spec });
      };
      if (clause) {
        if (clause.name) { // default import
          const target = declFileOfSymbol(checker.getSymbolAtLocation(clause.name));
          emit(clause.name.text, target && target.name ? target.name : "default",
            target && target.file ? "compiler-resolved" : "static");
        }
        const nb = clause.namedBindings;
        if (nb && ts.isNamespaceImport(nb)) {
          emit(nb.name.text, "*", "compiler-resolved");
        } else if (nb && ts.isNamedImports(nb)) {
          for (const el of nb.elements) {
            const exportedName = (el.propertyName || el.name).text;
            const target = declFileOfSymbol(checker.getSymbolAtLocation(el.name));
            emit(el.name.text, exportedName,
              target && target.file ? "compiler-resolved" : "static");
          }
        }
      } else {
        addRelation({
          from_file: relPath, from_symbol: fileStem, to_file: moduleFile,
          to_symbol: "*", relation: "IMPORTS_SYMBOL", confidence: "static",
          evidence: `import "${spec}"`, line,
        });
      }
    } else if (ts.isExportDeclaration(st) && st.moduleSpecifier && ts.isStringLiteral(st.moduleSpecifier)) {
      const spec = st.moduleSpecifier.text;
      const line = sf.getLineAndCharacterOfPosition(st.getStart(sf)).line + 1;
      const moduleFile = resolveModuleFile(spec, sf.fileName);
      if (!moduleFile) {
        addUnresolved({ kind: "unresolved-alias", detail: `cannot resolve re-export module "${spec}"`, line });
        continue;
      }
      const clause = st.exportClause;
      if (clause && ts.isNamedExports(clause)) {
        for (const el of clause.elements) {
          const exportedName = (el.propertyName || el.name).text;
          addRelation({
            from_file: relPath, from_symbol: fileStem, to_file: moduleFile,
            to_symbol: exportedName, relation: "RE_EXPORTS",
            confidence: "compiler-resolved", evidence: `export { ${exportedName} } from "${spec}"`, line,
          });
        }
      } else {
        addRelation({
          from_file: relPath, from_symbol: fileStem, to_file: moduleFile,
          to_symbol: "*", relation: "RE_EXPORTS", confidence: "static",
          evidence: `export * from "${spec}"`, line,
        });
      }
    }
  }

  // ---- helpers used by the AST walk ---------------------------------------
  // The conventional typed API client module; matched structurally so any
  // project layout ("<anything>/api/client.ts") is recognised.
  const CLIENT_MODULE_RE = /(^|\/)api\/client\.[cm]?[jt]sx?$/;
  const clientModuleFile = (idNode) => {
    if (!ts.isIdentifier(idNode)) return null;
    const b = importBindings.get(idNode.text);
    if (b && b.file && CLIENT_MODULE_RE.test(b.file)) return b.file;
    const t = declFileOfSymbol(checker.getSymbolAtLocation(idNode));
    if (t && t.file && CLIENT_MODULE_RE.test(t.file)) return t.file;
    return b && b.file ? b.file : null;
  };
  const isClientApiObject = (idNode) => {
    if (!ts.isIdentifier(idNode)) return false;
    const b = importBindings.get(idNode.text);
    if (b && b.file && CLIENT_MODULE_RE.test(b.file)) return b.exported === "api" || b.exported === "*";
    const target = declFileOfSymbol(checker.getSymbolAtLocation(idNode));
    return !!(target && target.file && CLIENT_MODULE_RE.test(target.file) && target.name === "api");
  };

  const reactQueryHooks = new Set(["useQuery", "useMutation", "useQueryClient", "useInfiniteQuery", "useSuspenseQuery"]);
  const stateHooks = new Set(["useState", "useReducer", "useContext", "useSyncExternalStore", "useRef", "useMemo", "useCallback", "useEffect", "useLayoutEffect"]);
  const navFns = new Set(["useNavigate", "useNavigation", "useParams", "useSearchParams", "useLocation"]);
  const permFns = new Set(["hasPermission", "hasAnyPermission", "hasAllPermission", "usePermissions", "usePermission", "can", "canAny"]);

  const resolveCalleeTarget = (callee) => {
    // returns {file,name,decl} compiler-resolved or null
    let sym = null;
    try { sym = checker.getSymbolAtLocation(callee); } catch { return null; }
    if (!sym) return null;
    return declFileOfSymbol(sym);
  };

  const callTargetName = (callee) => {
    if (ts.isIdentifier(callee)) return callee.text;
    if (ts.isPropertyAccessExpression(callee)) return callee.name.text;
    return null;
  };

  const enclosingFor = (node) => symbolAt(node.getStart(sf));

  const emitEndpoint = (method, pathPattern, line, symbolName, raw) => {
    if (!pathPattern) return;
    endpoints.push({
      method, path: pathPattern, line,
      symbol: symbolName || fileStem,
      ...(raw ? { evidence: truncate(raw, 200) } : {}),
    });
  };

  // ---- main walk ------------------------------------------------------------
  const seenJsx = new Set();
  const visit = (node) => {
    try {
      // CallExpression -------------------------------------------------------
      if (ts.isCallExpression(node)) {
        const callee = node.expression;
        const line = sf.getLineAndCharacterOfPosition(node.getStart(sf)).line + 1;
        const symName = enclosingFor(node);

        // dynamic import()
        if (callee.kind === ts.SyntaxKind.ImportKeyword) {
          const specText = node.arguments[0] ? node.arguments[0].getText(sf) : "";
          addUnresolved({ kind: "dynamic-import", detail: `import(${specText})`, line });
        }

        // api.<method>(path, ...)  -> FETCHES_ENDPOINT
        if (ts.isPropertyAccessExpression(callee) && isClientApiObject(callee.expression)) {
          const method = API_METHODS[callee.name.text.toLowerCase()];
          if (method) {
            const arg0 = node.arguments[0];
            let pathPattern = null;
            if (arg0 && ts.isCallExpression(arg0) && ts.isPropertyAccessExpression(arg0.expression)) {
              const r = resolveEndpointsPath(arg0.expression);
              if (r && r.path) pathPattern = r.path;
            }
            if (!pathPattern && arg0) pathPattern = extractApiPath(arg0);
            const raw = truncate(node.getText(sf), 200);
            // Attribute the call to the real api-client module when it is
            // resolvable; otherwise to the analysed file itself, so evidence is
            // truthful for any project layout.
            const clientFile = clientModuleFile(callee.expression) || relPath;
            addRelation({
              from_file: relPath, from_symbol: symName,
              to_file: clientFile, to_symbol: `api.${callee.name.text}`,
              relation: "FETCHES_ENDPOINT", confidence: "compiler-resolved",
              evidence: `api.${callee.name.text} -> ${method} ${pathPattern || "<dynamic>"}`, line,
            });
            emitEndpoint(method, pathPattern, line, symName, raw);
          }
        }
        // fetch(...) -> FETCHES_ENDPOINT
        else if (ts.isIdentifier(callee) && callee.text === "fetch") {
          const arg0 = node.arguments[0];
          let pathPattern = null;
          if (arg0) {
            if (ts.isCallExpression(arg0) && ts.isIdentifier(arg0.expression) && arg0.expression.text === "url") {
              pathPattern = extractApiPath(arg0.arguments[0]);
            } else pathPattern = extractApiPath(arg0);
          }
          let method = "GET";
          const opts = node.arguments[1];
          if (opts && ts.isObjectLiteralExpression(opts)) {
            for (const p of opts.properties) {
              if (ts.isPropertyAssignment(p) && ts.isIdentifier(p.name) && p.name.text === "method"
                  && (ts.isStringLiteral(p.initializer) || ts.isNoSubstitutionTemplateLiteral(p.initializer))) {
                method = p.initializer.text.toUpperCase();
              }
            }
          }
          addRelation({
            from_file: relPath, from_symbol: symName, to_file: "dom",
            to_symbol: "fetch", relation: "FETCHES_ENDPOINT", confidence: "static",
            evidence: `fetch -> ${method} ${pathPattern || "<dynamic>"}`, line,
          });
          emitEndpoint(method, pathPattern, line, symName, node.getText(sf));
        }
        // queryClient.invalidateQueries / refetchQueries / .refetch()
        else if (ts.isPropertyAccessExpression(callee)) {
          const m = callee.name.text;
          if (m === "invalidateQueries" || m === "cancelQueries" || m === "resetQueries") {
            const argText = node.arguments[0] ? truncate(node.arguments[0].getText(sf), 120) : "";
            addRelation({
              from_file: relPath, from_symbol: symName, to_file: "@tanstack/react-query",
              to_symbol: m, relation: "INVALIDATES_QUERY", confidence: "static",
              evidence: `${m}(${argText})`, line,
            });
          } else if (m === "refetchQueries" || m === "refetch") {
            const argText = node.arguments[0] ? truncate(node.arguments[0].getText(sf), 120) : "";
            addRelation({
              from_file: relPath, from_symbol: symName, to_file: "@tanstack/react-query",
              to_symbol: m, relation: "REFETCHES", confidence: "static",
              evidence: `${m}(${argText})`, line,
            });
          }
          // navigate("/path") from useNavigate()
          else if (m === "navigate" || m === "navigateTo") {
            const arg0 = node.arguments[0];
            let p = null;
            if (arg0 && ts.isStringLiteral(arg0)) p = arg0.text;
            else if (arg0 && ts.isObjectLiteralExpression(arg0)) {
              for (const prop of arg0.properties) {
                if (ts.isPropertyAssignment(prop) && ts.isIdentifier(prop.name) && prop.name.text === "pathname"
                    && ts.isStringLiteral(prop.initializer)) p = prop.initializer.text;
              }
            }
            if (p) {
              addRelation({
                from_file: relPath, from_symbol: symName, to_file: "react-router-dom",
                to_symbol: "navigate", relation: "NAVIGATES_TO", confidence: "static",
                evidence: `navigate(${p})`, line,
              });
            }
          }
        }
        // identifier calls: navigate(), hasPermission(), hooks, functions
        if (ts.isIdentifier(callee) || ts.isPropertyAccessExpression(callee)) {
          const baseName = callTargetName(callee);
          const target = resolveCalleeTarget(callee);
          const targetFile = target && target.file ? target.file : null;
          const inProject = targetFile && isUnderApp(path.join(rootAbs, targetFile));

          if (baseName && (ts.isIdentifier(callee) ? true : false)) {
            // plain identifier calls only for generic resolution
          }
          if (ts.isIdentifier(callee) && baseName) {
            if (baseName === "navigate" || baseName === "navigateTo") {
              const arg0 = node.arguments[0];
              if (arg0 && ts.isStringLiteral(arg0)) {
                addRelation({
                  from_file: relPath, from_symbol: symName, to_file: "react-router-dom",
                  to_symbol: baseName, relation: "NAVIGATES_TO", confidence: "static",
                  evidence: `${baseName}(${arg0.text})`, line,
                });
              }
            } else if (permFns.has(baseName) || /^usePermission/.test(baseName)) {
              addRelation({
                from_file: relPath, from_symbol: symName,
                to_file: targetFile || "@lib/permissions", to_symbol: target && target.name ? target.name : baseName,
                relation: "GUARDS_PERMISSION", confidence: targetFile ? "compiler-resolved" : "static",
                evidence: truncate(node.getText(sf), 140), line,
              });
            } else if (stateHooks.has(baseName)) {
              const argText = node.arguments[0] ? truncate(node.arguments[0].getText(sf), 80) : "";
              addRelation({
                from_file: relPath, from_symbol: symName,
                to_file: targetFile || "react", to_symbol: target && target.name ? target.name : baseName,
                relation: "USES_STATE", confidence: targetFile ? "compiler-resolved" : "static",
                evidence: `${baseName}(${argText})`, line,
              });
            } else if (navFns.has(baseName) || reactQueryHooks.has(baseName) || /^use[A-Z0-9]/.test(baseName)) {
              addRelation({
                from_file: relPath, from_symbol: symName,
                to_file: targetFile || "external", to_symbol: target && target.name ? target.name : baseName,
                relation: "CALLS_HOOK", confidence: targetFile ? "compiler-resolved" : "static",
                evidence: `${baseName}(...)`, line,
              });
            } else if (targetFile && inProject) {
              addRelation({
                from_file: relPath, from_symbol: symName, to_file: targetFile,
                to_symbol: target.name || baseName, relation: "CALLS_FUNCTION",
                confidence: "compiler-resolved", evidence: `${baseName}(...)`, line,
              });
            } else if (!targetFile) {
              const binding = importBindings.get(baseName);
              if (binding) {
                addUnresolved({ kind: "unresolved-alias", detail: `unresolved call target ${baseName} from "${binding.spec}"`, line });
              }
            }
          } else if (ts.isPropertyAccessExpression(callee) && !isClientApiObject(callee.expression)) {
            // e.g. obj.method() resolved into project sources
            const m = callee.name.text;
            if (targetFile && inProject && target && target.decl
                && (ts.isFunctionDeclaration(target.decl) || ts.isMethodDeclaration(target.decl)
                    || ts.isArrowFunction(target.decl) || ts.isFunctionExpression(target.decl))) {
              addRelation({
                from_file: relPath, from_symbol: symName, to_file: targetFile,
                to_symbol: target.name || m, relation: "CALLS_FUNCTION",
                confidence: "compiler-resolved", evidence: `${callee.getText(sf)}(...)`, line,
              });
            }
          }
        }
      }

      // JSX elements ---------------------------------------------------------
      if (ts.isJsxSelfClosingElement(node) || ts.isJsxOpeningElement(node)) {
        const tag = node.tagName;
        const line = sf.getLineAndCharacterOfPosition(node.getStart(sf)).line + 1;
        const symName = enclosingFor(node);
        const tagText = tag.getText(sf);
        const key = `${line}:${tagText}`;
        if (!seenJsx.has(key)) {
          seenJsx.add(key);
          const isIntrinsic = ts.isIdentifier(tag) && /^[a-z]/.test(tag.text);
          const looksComponent = !isIntrinsic && (ts.isIdentifier(tag) ? /^[A-Z]/.test(tag.text) : true);
          if (looksComponent) {
            const target = resolveCalleeTarget(tag);
            if (target && target.file) {
              addRelation({
                from_file: relPath, from_symbol: symName, to_file: target.file,
                to_symbol: target.name || tagText, relation: "RENDERS_COMPONENT",
                confidence: "compiler-resolved", evidence: `<${tagText}>`, line,
              });
            }
            // permission-guard-like components
            const guardish = /Permission|Guard|RequireAuth|RequirePermission|Protected/i.test(tagText);
            if (guardish) {
              let extra = "";
              const attrs = node.attributes.properties;
              for (const a of attrs) {
                if (ts.isJsxAttribute(a) && (a.name.text === "permission" || a.name.text === "permissions")) {
                  const init = a.initializer;
                  if (init && ts.isStringLiteral(init)) extra = ` permission=${init.text}`;
                  else if (init && ts.isJsxExpression(init) && init.expression) extra = ` permission={${truncate(init.expression.getText(sf), 60)}}`;
                }
              }
              addRelation({
                from_file: relPath, from_symbol: symName,
                to_file: target && target.file ? target.file : "@auth/guards",
                to_symbol: target && target.name ? target.name : tagText,
                relation: "GUARDS_PERMISSION", confidence: target && target.file ? "compiler-resolved" : "static",
                evidence: `<${tagText}${extra}>`, line,
              });
            }
          }
          // <Navigate to="/x"> / <Link to="/x">
          if (ts.isIdentifier(tag) && (tag.text === "Navigate" || tag.text === "Link" || tag.text === "NavLink")) {
            for (const a of node.attributes.properties) {
              if (ts.isJsxAttribute(a) && a.name.text === "to" && a.initializer) {
                let p = null;
                if (ts.isStringLiteral(a.initializer)) p = a.initializer.text;
                else if (ts.isJsxExpression(a.initializer) && a.initializer.expression && ts.isStringLiteral(a.initializer.expression)) p = a.initializer.expression.text;
                if (p) {
                  addRelation({
                    from_file: relPath, from_symbol: symName, to_file: "react-router-dom",
                    to_symbol: tag.text, relation: "NAVIGATES_TO", confidence: "static",
                    evidence: `<${tagText} to=${p}>`, line,
                  });
                }
              }
            }
          }
          // <X.Provider> / <XContext.Provider> -> USES_STATE
          if (ts.isPropertyAccessExpression(tag) && tag.name.text === "Provider") {
            const ctxTarget = resolveCalleeTarget(tag.expression);
            addRelation({
              from_file: relPath, from_symbol: symName,
              to_file: ctxTarget && ctxTarget.file ? ctxTarget.file : relPath,
              to_symbol: ctxTarget && ctxTarget.name ? `${ctxTarget.name}.Provider` : `${tag.expression.getText(sf)}.Provider`,
              relation: "USES_STATE", confidence: ctxTarget && ctxTarget.file ? "compiler-resolved" : "static",
              evidence: `<${tagText}>`, line,
            });
          }
        }
      }

      // JSX attributes: event handlers ---------------------------------------
      if ((ts.isJsxSelfClosingElement(node) || ts.isJsxOpeningElement(node))) {
        for (const prop of node.attributes.properties) {
          if (!ts.isJsxAttribute(prop)) continue;
          const attrName = prop.name.text;
          if (/^on[A-Z]/.test(attrName) && prop.initializer && ts.isJsxExpression(prop.initializer) && prop.initializer.expression) {
            const init = prop.initializer.expression;
            const line = sf.getLineAndCharacterOfPosition(prop.getStart(sf)).line + 1;
            const symName = enclosingFor(prop);
            let handlerName = null;
            let handlerFile = null;
            let conf = "static";
            if (ts.isIdentifier(init)) {
              handlerName = init.text;
              const t = resolveCalleeTarget(init);
              if (t && t.file) { handlerFile = t.file; conf = "compiler-resolved"; }
            } else if (ts.isPropertyAccessExpression(init)) {
              handlerName = init.getText(sf);
              const t = resolveCalleeTarget(init);
              if (t && t.file) { handlerFile = t.file; conf = "compiler-resolved"; }
            } else if (ts.isCallExpression(init)) {
              handlerName = truncate(init.expression.getText(sf), 80);
              const t = resolveCalleeTarget(init.expression);
              if (t && t.file) { handlerFile = t.file; conf = "compiler-resolved"; }
            } else {
              handlerName = "(anonymous)";
            }
            addRelation({
              from_file: relPath, from_symbol: symName,
              to_file: handlerFile || relPath, to_symbol: handlerName,
              relation: "HANDLES_EVENT", confidence: conf,
              evidence: `${attrName}={${truncate(init.getText(sf), 80)}}`, line,
            });
          }
        }
      }

      // any-typed markers ------------------------------------------------------
      if (node.kind === ts.SyntaxKind.AnyKeyword) {
        const anyCount = unresolved.filter((u) => u.kind === "any-typed").length;
        if (anyCount < 20) {
          const line = sf.getLineAndCharacterOfPosition(node.getStart(sf)).line + 1;
          addUnresolved({ kind: "any-typed", detail: "explicit any type", line });
        }
      }

      ts.forEachChild(node, visit);
    } catch { /* keep walking */ }
  };

  try {
    ts.forEachChild(sf, visit);
    // also visit the source file node children (statements already covered by forEachChild(sf))
  } catch (error) {
    record.status = "partial";
    addUnresolved({ kind: "unresolved-alias", detail: `analysis error: ${error.message}`, line: 0 });
  }
  return record;
}

// ---------------------------------------------------------------------------
// main
// ---------------------------------------------------------------------------
const records = [];
const seen = new Set();
for (const rel of args.files) {
  const norm = rel.replace(/\\/g, "/").replace(/^\.\//, "");
  if (seen.has(norm)) continue;
  seen.add(norm);
  if (!SOURCE_EXTS.has(path.extname(norm).toLowerCase())) continue;
  if (args.appDir !== "." && !norm.startsWith(`${args.appDir}/`)) continue;
  const abs = path.join(rootAbs, norm);
  if (!fs.existsSync(abs)) {
    records.push({
      schema: SCHEMA, provider: "typescript", file: norm, sha256: null,
      status: "skipped", language: "typescript", symbols: [], relations: [],
      endpoints: [], unresolved: [{ kind: "unresolved-alias", detail: "file does not exist", line: 0 }],
    });
    continue;
  }
  try {
    records.push(analyzeFile(norm));
  } catch (error) {
    records.push({
      schema: SCHEMA, provider: "typescript", file: norm,
      sha256: sha256File(abs), status: "partial", language: "typescript",
      symbols: [], relations: [], endpoints: [],
      unresolved: [{ kind: "unresolved-alias", detail: `analyzer error: ${error.message}`, line: 0 }],
    });
  }
}

// Provenance envelope: the driver stores these facts in its run journal so a
// cached record can be attributed to an exact compiler and analyzer build.
const meta = {
  provider: "typescript",
  typescript_version: ts.version || "unknown",
  node: process.version,
  tsconfig: tsconfigAbs,
  app_dir: args.appDir,
  record_count: records.length,
};
const out = JSON.stringify({ records, meta });
if (args.out === "-") process.stdout.write(out);
else fs.writeFileSync(args.out, out);
