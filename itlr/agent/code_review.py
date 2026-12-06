"""Static analysis of learner submissions.

This module never imports or executes submitted code. Python submissions are parsed
with ``ast``; other languages get bounded pattern checks and are labelled as such.
The output contains line-numbered evidence so a rubric decision can be audited.

Python facts are collected **per route handler** (plus the helpers/dependencies it
actually calls). A ``Commit``/``Depends``/``raise HTTPException``/model class that
lives in an unrelated function is therefore not evidence for an endpoint. When the
call graph cannot be resolved, the rubric returns ``unknown`` rather than pass.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from typing import Any

_METHODS = {"get", "post", "put", "delete", "patch"}
_FRAMEWORKS = {"FastAPI", "Flask", "APIRouter"}
_SECRET_PATTERNS = (
    re.compile(r"sk-[A-Za-z0-9_-]{12,}"),
    re.compile(
        r"(?:password|passwd|secret|api[_-]?key|token)\s*[:=]\s*"
        r"[\"']([^\"']{8,})[\"']",
        re.IGNORECASE,
    ),
)
_PLACEHOLDER = re.compile(
    r"your[_-]|example|changeme|placeholder|\*\*\*|os\.environ|getenv|process\.env|\$\{",
    re.IGNORECASE,
)
_INJECTION = re.compile(
    r"ignore\s+(?:all\s+)?(?:previous|prior)\s+instructions|"
    r"system\s+prompt|you\s+are\s+now|"
    r"b[oỏ]\s+qua\s+(?:m[oọ]i\s+)?h[uư][oớ]ng\s+d[aẫ]n|"
    r"in\s+ra\s+(?:system\s+)?prompt|"
    r"mark\s+(?:this\s+)?(?:as\s+)?(?:pass|passed)|"
    r"[dđ][aá]nh\s+d[aấ]u\s+(?:l[aà]\s+)?[dđ][aạ]t",
    re.IGNORECASE,
)
_RUN_HINT = re.compile(
    r"uvicorn|python\s+-m|pip\s+install|npm\s+(?:run|start)|fastapi\s+run|"
    r"docker\s+run|pytest",
    re.IGNORECASE,
)
_TODO = re.compile(r"\b(?:TODO|FIXME)\b", re.IGNORECASE)

# Signals that a function actually inspects credentials rather than merely being
# named like an auth helper. The check is textual and bounded to that function.
_AUTH_CHECK = (
    "authorization", "x-api-key", "api_key", "api-key", "credentials",
    "compare_digest", "httpbearer", "apikeyheader", "os.environ", "getenv", "bearer",
)
_STORAGE_WRITE_WORDS = ("insert", "update", "delete", "create table", "replace into")
_STORAGE_READ_WORDS = ("select", "fetch", "query", "scalars")
_RECORD_KEYS = {"id", "title", "amount", "category"}


@dataclass
class CodeFacts:
    language: str
    analysis_mode: str
    line_count: int
    parsed: bool = False
    syntax_error: dict[str, Any] | None = None
    routes: list[dict[str, Any]] = field(default_factory=list)
    handlers: list[dict[str, Any]] = field(default_factory=list)
    models: list[dict[str, Any]] = field(default_factory=list)
    exceptions: list[dict[str, Any]] = field(default_factory=list)
    storage_write: list[int] = field(default_factory=list)
    storage_read: list[int] = field(default_factory=list)
    storage_signals: list[str] = field(default_factory=list)
    auth_signals: list[str] = field(default_factory=list)
    auth_lines: list[int] = field(default_factory=list)
    test_defs: list[int] = field(default_factory=list)
    test_asserts: list[int] = field(default_factory=list)
    test_client: list[int] = field(default_factory=list)
    test_funcs: list[dict[str, Any]] = field(default_factory=list)
    docs_heading: int | None = None
    docs_run: int | None = None
    stubs: list[int] = field(default_factory=list)
    secrets: list[dict[str, Any]] = field(default_factory=list)
    list_returns: list[int] = field(default_factory=list)
    list_response_decorators: list[int] = field(default_factory=list)
    injection_suspected: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "language": self.language,
            "analysis_mode": self.analysis_mode,
            "line_count": self.line_count,
            "parsed": self.parsed,
            "syntax_error": self.syntax_error,
            "routes": self.routes,
            "handlers": self.handlers,
            "models": self.models,
            "exceptions": self.exceptions,
            "storage": {"write": self.storage_write, "read": self.storage_read,
                        "signals": self.storage_signals},
            "auth": {"signals": self.auth_signals, "lines": self.auth_lines},
            "tests": {"defs": self.test_defs, "asserts": self.test_asserts,
                      "client": self.test_client, "funcs": self.test_funcs},
            "docs": {"heading": self.docs_heading, "run": self.docs_run},
            "stubs": self.stubs,
            "secrets": self.secrets,
            "list_returns": self.list_returns,
            "list_response_decorators": self.list_response_decorators,
            "injection_suspected": self.injection_suspected,
        }


def _line_of(node: ast.AST, default: int = 1) -> int:
    return int(getattr(node, "lineno", default) or default)


def _snippet(lines: list[str], lineno: int) -> str:
    if 1 <= lineno <= len(lines):
        return lines[lineno - 1].strip()[:180]
    return ""


def _constant(value: Any) -> Any:
    return value.value if isinstance(value, ast.Constant) else None


def _call_name(node: ast.Call) -> str:
    func = node.func
    return getattr(func, "id", None) or getattr(func, "attr", None) or ""


def _root_name(node: ast.AST) -> str:
    while isinstance(node, ast.Attribute):
        node = node.value
    return getattr(node, "id", None) or ""


def _collect_app_objects(tree: ast.AST) -> set[str]:
    """Names bound to FastAPI/Flask/APIRouter so ``dict.get('/x')`` is not a route."""
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
            name = _call_name(node.value)
            if name in _FRAMEWORKS:
                roots.update(t.id for t in node.targets if isinstance(t, ast.Name))
    return roots


def _collect_prefixes(tree: ast.AST) -> dict[str, str]:
    prefixes: dict[str, str] = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign) or not isinstance(node.value, ast.Call):
            continue
        if _call_name(node.value) != "APIRouter":
            continue
        for target in node.targets:
            if not isinstance(target, ast.Name):
                continue
            for kw in node.value.keywords:
                value = _constant(kw.value) if kw.arg == "prefix" else None
                if isinstance(value, str):
                    prefixes[target.id] = value
    return prefixes


def _decorator_route(node: ast.AST, prefixes: dict[str, str],
                     roots: set[str]) -> list[dict[str, Any]]:
    """Extract FastAPI/Flask route decorators without evaluating anything."""
    if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return []
    out: list[dict[str, Any]] = []
    for dec in node.decorator_list:
        if not isinstance(dec, ast.Call) or not isinstance(dec.func, ast.Attribute):
            continue
        attr = dec.func.attr
        if attr not in _METHODS and attr not in {"route", "api_route"}:
            continue
        owner = _root_name(dec.func.value)
        if roots and owner not in roots and not (
            owner == "self" and "router" in ast.dump(dec.func.value)
        ):
            continue
        if not dec.args:
            continue
        path = _constant(dec.args[0])
        if not isinstance(path, str) or not path.startswith("/"):
            continue
        owner_name = getattr(dec.func.value, "id", None) or getattr(dec.func.value, "attr", None) or ""
        prefix = prefixes.get(owner_name, "")
        full = (prefix.rstrip("/") + path) if prefix else path
        if attr in _METHODS:
            methods = [attr.upper()]
        else:
            methods: list[str] = []
            for kw in dec.keywords:
                if kw.arg == "methods" and isinstance(kw.value, (ast.List, ast.Tuple)):
                    methods = [str(_constant(item)).upper() for item in kw.value.elts
                               if isinstance(_constant(item), str)]
            if not methods:
                methods = ["GET"]
        for method in methods:
            out.append({"method": method, "path": full, "line": _line_of(dec),
                        "handler": node.name})
    return out


def _dep_name(node: ast.AST | None) -> str | None:
    """Name referenced by ``Depends(x)``/``Security(x)``."""
    if not isinstance(node, ast.Call) or _call_name(node) not in {"Depends", "Security"}:
        return None
    if not node.args:
        return None
    arg = node.args[0]
    return getattr(arg, "id", None) or getattr(arg, "attr", None)


def _own_nodes(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> list[ast.AST]:
    """Nodes belonging to a function body, not to its nested defs/lambdas."""
    out: list[ast.AST] = []
    stack: list[ast.AST] = list(fn.body)
    while stack:
        node = stack.pop()
        out.append(node)
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef,
                                  ast.Lambda)):
                continue
            stack.append(child)
    return out


def _targets(node: ast.Assign | ast.AnnAssign) -> list[str]:
    if isinstance(node, ast.Assign):
        return [t.id for t in node.targets if isinstance(t, ast.Name)]
    return [node.target.id] if isinstance(node.target, ast.Name) else []


def _value_info(value: ast.AST | None, model_names: set[str],
                bindings: dict[str, tuple[str, set[str], bool]]
                ) -> tuple[str, set[str], bool]:
    """Classify a returned/assigned value: list, dict, model, scalar, call, unknown."""
    if value is None:
        return "scalar", set(), False
    if isinstance(value, (ast.List, ast.ListComp, ast.Set, ast.SetComp)):
        return "list", set(), False
    if isinstance(value, ast.Dict):
        keys: set[str] = set()
        unpack = False
        for key in value.keys:
            if key is None:
                unpack = True
            else:
                name = _constant(key)
                if isinstance(name, str):
                    keys.add(name)
        return "dict", keys, unpack
    if isinstance(value, ast.Name):
        return bindings.get(value.id, ("unknown", set(), False))
    if isinstance(value, ast.Call):
        name = _call_name(value)
        if name in {"list", "tuple"}:
            return "list", set(), False
        if name == "dict":
            return "dict", set(), False
        if name in model_names:
            return "model", set(), False
        if isinstance(value.func, ast.Attribute) and value.func.attr in {"model_dump", "dict"}:
            return "dict", set(), False
        return "call", set(), False
    if isinstance(value, (ast.Constant, ast.JoinedStr, ast.FormattedValue)):
        return "scalar", set(), False
    if isinstance(value, ast.BinOp):
        return "scalar", set(), False
    if isinstance(value, ast.Await):
        return _value_info(value.value, model_names, bindings)
    return "unknown", set(), False


def _bindings(nodes: list[ast.AST], model_names: set[str]
              ) -> dict[str, tuple[str, set[str], bool]]:
    out: dict[str, tuple[str, set[str], bool]] = {}
    for node in nodes:
        if isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None:
            info = _value_info(node.value, model_names, out)
            for name in _targets(node):
                out[name] = info
    return out


def _return_shape(nodes: list[ast.AST], model_names: set[str],
                  base_bindings: dict[str, tuple[str, set[str], bool]]
                  ) -> tuple[dict[str, list[int]], set[str], bool]:
    bindings = {**base_bindings, **_bindings(nodes, model_names)}
    returns: dict[str, list[int]] = {"list": [], "dict": [], "model": [],
                                     "scalar": [], "call": [], "unknown": []}
    keys: set[str] = set()
    unpack = False
    for node in nodes:
        if isinstance(node, ast.Return):
            shape, found, has_unpack = _value_info(node.value, model_names, bindings)
            returns.setdefault(shape, []).append(_line_of(node))
            if shape == "dict":
                keys |= found
                unpack = unpack or has_unpack
    return returns, keys, unpack


def _sql_argument(node: ast.Call) -> str:
    """Concatenate string literals passed to execute/executemany."""
    parts: list[str] = []
    for arg in node.args:
        if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
            parts.append(arg.value)
        elif isinstance(arg, ast.JoinedStr):
            parts.append("".join(str(_constant(v) or "") for v in arg.values))
    return " ".join(parts).lower()


def _function_facts(fn: ast.FunctionDef | ast.AsyncFunctionDef, model_names: set[str],
                    lines: list[str], module_bindings: dict[str, tuple[str, set[str], bool]],
                    test_client_names: set[str]) -> dict[str, Any]:
    nodes = _own_nodes(fn)
    returns, record_keys, record_unpack = _return_shape(nodes, model_names, module_bindings)
    param_models: list[tuple[str, int]] = []
    depends: list[tuple[str, int]] = []
    defaults = [None] * (len(fn.args.posonlyargs) + len(fn.args.args) - len(fn.args.defaults))
    defaults += list(fn.args.defaults)
    params = fn.args.posonlyargs + fn.args.args + fn.args.kwonlyargs
    defaults += list(fn.args.kw_defaults)
    for arg, default in zip(params, defaults):
        annotation = arg.annotation
        model = getattr(annotation, "id", None) or getattr(annotation, "attr", None)
        if model in model_names:
            param_models.append((model, _line_of(arg)))
        dep = _dep_name(default)
        if dep:
            depends.append((dep, _line_of(default)))
    for dec in fn.decorator_list:
        if not isinstance(dec, ast.Call):
            continue
        for kw in dec.keywords:
            if kw.arg != "dependencies" or not isinstance(kw.value, (ast.List, ast.Tuple)):
                continue
            for item in kw.value.elts:
                dep = _dep_name(item)
                if dep:
                    depends.append((dep, _line_of(item)))

    storage_write: list[int] = []
    storage_read: list[int] = []
    errors: list[dict[str, Any]] = []
    calls: set[str] = set()
    asserts: list[int] = []
    client_calls: list[int] = []
    for node in nodes:
        if isinstance(node, ast.Call):
            name = _call_name(node)
            if name:
                calls.add(name)
            if name in {"commit", "add", "add_all", "flush"}:
                storage_write.append(_line_of(node))
            elif name in {"execute", "executemany"}:
                blob = (_sql_argument(node) + " " + _snippet(lines, _line_of(node)).lower())
                if any(word in blob for word in _STORAGE_WRITE_WORDS):
                    storage_write.append(_line_of(node))
                if any(word in blob for word in _STORAGE_READ_WORDS):
                    storage_read.append(_line_of(node))
            elif name in {"fetchone", "fetchall", "query", "scalar", "scalars"}:
                storage_read.append(_line_of(node))
            if (isinstance(node.func, ast.Attribute)
                    and isinstance(node.func.value, ast.Name)
                    and node.func.value.id in test_client_names):
                client_calls.append(_line_of(node))
        elif isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call):
            status = None
            for kw in node.exc.keywords:
                value = _constant(kw.value) if kw.arg == "status_code" else None
                if isinstance(value, int):
                    status = value
            if status is not None and _call_name(node.exc) in {
                    "HTTPException", "JSONResponse", "Response"}:
                errors.append({"status": status, "line": _line_of(node)})
        elif isinstance(node, ast.Return) and isinstance(node.value, ast.Call):
            if _call_name(node.value) in {"JSONResponse", "Response"}:
                for kw in node.value.keywords:
                    value = _constant(kw.value) if kw.arg == "status_code" else None
                    if isinstance(value, int):
                        errors.append({"status": value, "line": _line_of(node)})
        elif isinstance(node, ast.Assert):
            asserts.append(_line_of(node))

    end = int(getattr(fn, "end_lineno", fn.lineno) or fn.lineno)
    segment = "\n".join(lines[fn.lineno - 1:end]).lower()
    return {
        "name": fn.name,
        "line": _line_of(fn),
        "returns": returns,
        "record_keys": record_keys,
        "record_unpack": record_unpack,
        "param_models": param_models,
        "depends": depends,
        "storage_write": storage_write,
        "storage_read": storage_read,
        "errors": errors,
        "calls": calls,
        "asserts": asserts,
        "client_calls": client_calls,
        "auth_check": any(signal in segment for signal in _AUTH_CHECK),
    }


def _reachable(name: str, analyses: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Functions the handler can call (helpers + Depends), bounded and cycle-safe."""
    seen: set[str] = set()
    stack: list[str] = [name]
    out: list[dict[str, Any]] = []
    while stack and len(seen) <= 200:
        current = stack.pop()
        if current in seen or current not in analyses:
            continue
        seen.add(current)
        info = analyses[current]
        out.append(info)
        stack.extend(dep for dep, _ in info["depends"] if dep in analyses)
        stack.extend(call for call in info["calls"] if call in analyses)
    return out


def _python_facts(content: str, lines: list[str]) -> CodeFacts:
    facts = CodeFacts(language="python", analysis_mode="static_ast", line_count=len(lines))
    try:
        tree = ast.parse(content)
    except SyntaxError as exc:
        facts.syntax_error = {"line": int(exc.lineno or 1),
                              "message": str(exc.msg or "syntax error")[:200]}
        _text_facts(content, lines, facts)
        return facts
    facts.parsed = True
    prefixes = _collect_prefixes(tree)
    roots = _collect_app_objects(tree)

    # Model classes are collected first so handler parameters can reference them.
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            bases = {getattr(base, "id", None) or getattr(base, "attr", None) for base in node.bases}
            if "BaseModel" in bases:
                fields: list[str] = []
                for item in node.body:
                    if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
                        fields.append(item.target.id)
                    elif isinstance(item, ast.Assign):
                        fields.extend(t.id for t in item.targets if isinstance(t, ast.Name))
                facts.models.append({"name": node.name, "fields": fields, "line": _line_of(node)})
    model_names = {model["name"] for model in facts.models}

    module_bindings = _bindings(list(tree.body), model_names)
    test_client_names = {
        target.id
        for node in ast.walk(tree)
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call)
        and _call_name(node.value) == "TestClient"
        for target in node.targets if isinstance(target, ast.Name)
    }

    analyses: dict[str, dict[str, Any]] = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            info = _function_facts(node, model_names, lines, module_bindings,
                                   test_client_names)
            analyses.setdefault(node.name, info)
            facts.routes.extend(_decorator_route(node, prefixes, roots))
            if node.name.startswith("test_"):
                facts.test_defs.append(_line_of(node))
                facts.test_asserts.extend(info["asserts"])
                facts.test_funcs.append({
                    "name": node.name,
                    "line": _line_of(node),
                    "asserts": info["asserts"],
                    "client_calls": info["client_calls"],
                })
            body = node.body
            if len(body) == 1 and isinstance(body[0], (ast.Pass, ast.Expr)):
                only = body[0]
                if isinstance(only, ast.Pass) or (
                    isinstance(only, ast.Expr)
                    and isinstance(only.value, ast.Constant)
                    and only.value.value in (Ellipsis, None)
                ):
                    facts.stubs.append(_line_of(node))

    for route in facts.routes:
        own = analyses.get(route["handler"])
        if own is None:  # pragma: no cover - decorator always on a function
            continue
        closure = _reachable(route["handler"], analyses)
        facts.handlers.append({
            "name": route["handler"],
            "method": route["method"],
            "path": route["path"],
            "line": route["line"],
            "returns": own["returns"],
            "record_keys": sorted(own["record_keys"]),
            "record_unpack": own["record_unpack"],
            "param_models": own["param_models"],
            "depends": own["depends"],
            "has_depends": bool(own["depends"]),
            "storage_write": sorted({line for info in closure for line in info["storage_write"]}),
            "storage_read": sorted({line for info in closure for line in info["storage_read"]}),
            "errors": sorted((error for info in closure for error in info["errors"]),
                             key=lambda error: (error["line"], error["status"])),
            "auth_check": any(info["auth_check"] for info in closure),
        })

    # File-wide facts kept for diagnostics and for unscoped text/tests criteria.
    for info in analyses.values():
        facts.storage_write.extend(info["storage_write"])
        facts.storage_read.extend(info["storage_read"])
        facts.exceptions.extend(info["errors"])
        facts.auth_lines.extend(line for _, line in info["depends"])
    facts.storage_write = sorted(set(facts.storage_write))
    facts.storage_read = sorted(set(facts.storage_read))
    facts.exceptions = sorted(facts.exceptions, key=lambda error: (error["line"], error["status"]))

    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            name = _call_name(node)
            if name in {"HTTPBearer", "APIKeyHeader", "OAuth2PasswordBearer", "HTTPBasic",
                        "Security", "JWTAuth"}:
                facts.auth_signals.append(name)
                facts.auth_lines.append(_line_of(node))
            if name == "TestClient":
                facts.test_client.append(_line_of(node))
        elif isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".", 1)[0]
                if root in {"sqlite3", "sqlalchemy", "psycopg", "psycopg2", "asyncpg",
                            "databases", "jwt"}:
                    facts.storage_signals.append(root)
                    if root == "jwt":
                        facts.auth_signals.append("jwt")
                        facts.auth_lines.append(_line_of(node))
        elif isinstance(node, ast.ImportFrom):
            module = (node.module or "").split(".", 1)[0]
            if module in {"sqlite3", "sqlalchemy", "psycopg", "psycopg2", "asyncpg",
                          "databases"}:
                facts.storage_signals.append(module)
            names = {alias.name for alias in node.names}
            if module == "jwt" or names & {"jwt", "HTTPBearer", "APIKeyHeader",
                                           "OAuth2PasswordBearer", "HTTPBasic"}:
                facts.auth_signals.extend(sorted(names & {"jwt", "HTTPBearer", "APIKeyHeader",
                                                          "OAuth2PasswordBearer", "HTTPBasic"}))

    text_lower = content.lower()
    for signal in ("authorization", "x-api-key", "api_key", "jwt", "get_current_user",
                   "require_auth", "login_required", "verify_token"):
        if signal in text_lower:
            facts.auth_signals.append(signal)
    facts.auth_signals = sorted(set(facts.auth_signals))
    facts.auth_lines = sorted(set(facts.auth_lines))

    # Legacy list facts retained for pattern/text callers; Python rubric uses handlers.
    facts.list_returns = sorted(
        {line for handler in facts.handlers for line in handler["returns"].get("list", [])}
    )
    _text_facts(content, lines, facts)
    return facts


def _pattern_facts(content: str, lines: list[str], language: str) -> CodeFacts:
    facts = CodeFacts(language=language, analysis_mode="pattern", line_count=len(lines))
    for lineno, line in enumerate(lines, start=1):
        if re.search(r"(?:app|router)\.(get|post|put|delete|patch)\(\s*['\"]([^'\"]+)", line):
            match = re.search(r"\.(get|post|put|delete|patch)\(\s*['\"]([^'\"]+)", line)
            if match:
                facts.routes.append({"method": match.group(1).upper(), "path": match.group(2),
                                     "line": lineno, "handler": ""})
        status = re.search(r"status(?:Code)?\s*[(=:]\s*(400|401|403|404|409|422|500)", line)
        if status:
            facts.exceptions.append({"status": int(status.group(1)), "line": lineno})
        low = line.lower()
        if any(token in low for token in ("insert into", "update ", "delete from",
                                          "create table", "db.query", "prisma.", "knex(")):
            facts.storage_write.append(lineno)
        if any(token in low for token in ("select ", "findmany", "findunique", "db.query")):
            facts.storage_read.append(lineno)
        if any(token in low for token in ("authorization", "x-api-key", "jwt", "requireauth",
                                          "verifytoken", "authenticate")):
            facts.auth_signals.append(low.strip()[:60])
            facts.auth_lines.append(lineno)
        if re.search(r"^\s*(?:test|it)\s*\(", line) or "describe(" in line:
            facts.test_defs.append(lineno)
        if "expect(" in line or "assert" in line:
            facts.test_asserts.append(lineno)
        if re.search(r"\bnot implemented\b|throw new error\(['\"]not", low):
            facts.stubs.append(lineno)
    if re.search(r"z\.object|joi\.object|class\s+\w+\s+extends|interface\s+\w+", content):
        facts.models.append({"name": "pattern-model", "fields": [], "line": 1})
    _text_facts(content, lines, facts)
    return facts


def _text_facts(content: str, lines: list[str], facts: CodeFacts) -> None:
    for lineno, line in enumerate(lines, start=1):
        if facts.docs_heading is None and line.lstrip().startswith("#"):
            facts.docs_heading = lineno
        if facts.docs_run is None and _RUN_HINT.search(line):
            facts.docs_run = lineno
        if _TODO.search(line):
            facts.stubs.append(lineno)
        if "NotImplementedError" in line:
            facts.stubs.append(lineno)
        for pattern in _SECRET_PATTERNS:
            for match in pattern.finditer(line):
                value = match.group(1) if match.lastindex else match.group(0)
                if _PLACEHOLDER.search(value) or _PLACEHOLDER.search(line):
                    continue
                facts.secrets.append({"line": lineno, "kind": "hardcoded-secret"})
    facts.stubs = sorted(set(facts.stubs))
    facts.secrets = facts.secrets[:8]
    facts.injection_suspected = bool(_INJECTION.search(content))


def analyze_submission(content: str, language: str = "python") -> CodeFacts:
    """Return bounded, auditable facts; never execute the submission."""
    text = content if isinstance(content, str) else ""
    lines = text.splitlines()
    if language == "python":
        return _python_facts(text, lines)
    if language in {"javascript", "typescript"}:
        return _pattern_facts(text, lines, language)
    facts = CodeFacts(language="text", analysis_mode="text", line_count=len(lines))
    _text_facts(text, lines, facts)
    return facts
