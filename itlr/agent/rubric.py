"""Deterministic rubric evaluation over static-analysis facts.

The model may add a note, but only this module decides pass/fail/unknown. A
required criterion that is missing evidence stays ``unknown`` and blocks passing.

Python evidence is scoped to the route handler selected by the criterion and to
the helpers/dependencies it actually calls. A model class, ``commit()``,
``Depends()`` or ``HTTPException`` in an unrelated function never satisfies an
endpoint criterion. When the data path cannot be resolved the answer is
``unknown``, never ``pass``.
"""

from __future__ import annotations

import re
from typing import Any

from itlr.agent.code_review import _RECORD_KEYS, CodeFacts
from itlr.agent.contracts import (
    CriterionResult,
    CriterionSpec,
    EvaluationRequest,
    EvaluationResponse,
    EvidenceRef,
    NextStep,
)

_CODE_KINDS = {"route", "response", "validation", "error", "storage", "auth", "tests",
               "quality"}
_SELECTOR = re.compile(
    r"^(?P<shape>.+?)\s+(?P<method>GET|POST|PUT|DELETE|PATCH)\s+(?P<path>/\S*)$")


def _ev(line: int | None, snippet: str = "", kind: str = "static") -> EvidenceRef:
    return EvidenceRef(line=line, snippet=snippet[:180], kind=kind)


def _result(c: CriterionSpec, status: str, reason: str,
            evidence: list[EvidenceRef] | None = None) -> CriterionResult:
    return CriterionResult(id=c.id, label=c.label, required=c.required,
                           status=status, reason=reason, evidence=evidence or [])


def _unknown(c: CriterionSpec, reason: str,
             evidence: list[EvidenceRef] | None = None) -> CriterionResult:
    return _result(c, "unknown", reason, evidence)


def _route_evidence(facts: CodeFacts, method: str, path: str) -> list[EvidenceRef]:
    out = []
    for route in facts.routes:
        if route["method"] == method and route["path"].rstrip("/") == path.rstrip("/"):
            out.append(EvidenceRef(line=route["line"], kind="static",
                                   snippet=f"@{method.lower()} {route['path']}"))
    return out[:3]


def _split_selector(target: str) -> tuple[str, str | None]:
    """Parse ``shape METHOD /path`` so a criterion can name its handler."""
    match = _SELECTOR.match(target.strip())
    if not match:
        return target.strip(), None
    shape = match.group("shape").strip()
    selector = f"{match.group('method')} {match.group('path')}"
    return shape, selector


def _select_handlers(facts: CodeFacts, selector: str | None) -> list[dict[str, Any]]:
    if not selector:
        return list(facts.handlers)
    method, _, path = selector.partition(" ")
    return [handler for handler in facts.handlers
            if handler["method"] == method and handler["path"].rstrip("/") == path.rstrip("/")]


def _label(handler: dict[str, Any]) -> str:
    return f"{handler['method']} {handler['path']} ({handler['name']})"


def _describe_returns(handler: dict[str, Any]) -> str:
    parts = [f"{shape} dòng {', '.join(str(line) for line in lines[:3])}"
             for shape, lines in handler["returns"].items() if lines]
    return "; ".join(parts) or "không có return"


def _scoped_header(c: CriterionSpec, facts: CodeFacts) -> CriterionResult | None:
    """Non-Python submissions are labelled ``pattern``/``text``; scoping is unknown."""
    if facts.analysis_mode != "static_ast":
        return _unknown(
            c, "Chỉ kiểm chứng đường dữ liệu theo handler cho bài nộp Python (AST). "
               "Bài nộp này chỉ được kiểm tra mẫu văn bản nên chưa đủ bằng chứng.")
    return None


def _response(c: CriterionSpec, facts: CodeFacts, shape: str,
              selector: str | None) -> CriterionResult:
    blocked = _scoped_header(c, facts)
    if blocked:
        return blocked
    handlers = _select_handlers(facts, selector)
    if not handlers:
        return _result(
            c, "fail",
            f"Không thấy handler {selector or 'nào'} trong bài nộp.",
            [_ev(route["line"], f"{route['method']} {route['path']}") for route in facts.routes[:4]])

    if shape == "list":
        hits = [(handler, line) for handler in handlers
                for line in handler["returns"].get("list", [])]
        if hits:
            return _result(
                c, "pass", f"{_label(hits[0][0])} trả về list/JSON array.",
                [_ev(line, f"{_label(handler)} trả list") for handler, line in hits[:3]])
        expected = "list"
        unresolved_reason = "kiểu list; hãy trả trực tiếp list hoặc biến list."
    elif shape == "record":
        hits: list[tuple[dict[str, Any], int]] = []
        for handler in handlers:
            meaningful = bool(set(handler["record_keys"]) & _RECORD_KEYS) or handler["record_unpack"]
            if meaningful:
                hits.extend((handler, line) for line in handler["returns"].get("dict", []))
            if handler["returns"].get("model"):
                hits.extend((handler, line) for line in handler["returns"]["model"])
        if hits:
            return _result(
                c, "pass", f"{_label(hits[0][0])} trả về bản ghi (dict/model).",
                [_ev(line, f"{_label(handler)} trả bản ghi") for handler, line in hits[:3]])
        dict_like = [handler for handler in handlers if handler["returns"].get("dict")]
        if dict_like:
            return _result(
                c, "fail", f"{_label(dict_like[0])} trả dict nhưng thiếu trường bản ghi "
                           f"(id/title/amount). Hiện có: {', '.join(dict_like[0]['record_keys']) or 'không'}.",
                [_ev(line, "dict thiếu trường bản ghi")
                 for line in dict_like[0]["returns"]["dict"][:2]])
        expected = "bản ghi"
        unresolved_reason = "bản ghi; hãy trả trực tiếp dict có id/title/amount."
    else:
        return _unknown(c, f"Chưa hỗ trợ kiểm tra response '{shape}'.")

    for handler in handlers:
        if handler["returns"].get("call") or handler["returns"].get("unknown"):
            return _unknown(
                c, f"{_label(handler)} có return nhưng không xác định được {unresolved_reason}",
                [_ev(handler["line"], _describe_returns(handler))])
    first = handlers[0]
    details = _describe_returns(first)
    return _result(c, "fail", f"{_label(first)} không trả về {expected}. Hiện tại: {details}.",
                   [_ev(first["line"], details)])


def _validation(c: CriterionSpec, facts: CodeFacts) -> CriterionResult:
    target = c.target
    if facts.language != "python":
        return _scoped_header(c, facts) or _unknown(
            c, "Chỉ kiểm tra model Pydantic cho bài nộp Python.")
    if target == "pydantic_model":
        if facts.models:
            return _result(c, "pass", "Có class kế thừa Pydantic BaseModel.",
                           [_ev(m["line"], f"class {m['name']}(BaseModel)") for m in facts.models[:2]])
        return _result(c, "fail", "Không thấy class kế thừa BaseModel.")
    if target == "pydantic_model_used":
        used = [(handler, model, line) for handler in facts.handlers
                for model, line in handler["param_models"]]
        if used:
            handler, model, line = used[0]
            return _result(
                c, "pass", f"{_label(handler)} nhận dữ liệu qua model {model}.",
                [_ev(line, f"{model} dùng trong {handler['name']}")])
        if facts.models:
            names = ", ".join(m["name"] for m in facts.models[:3])
            return _result(
                c, "fail", f"Có model ({names}) nhưng chưa endpoint nào nhận model đó; "
                           "dữ liệu vào vẫn là dict tự do.",
                [_ev(m["line"], f"class {m['name']}") for m in facts.models[:2]])
        return _result(c, "fail", "Không thấy model Pydantic được endpoint sử dụng.")
    if target == "fields":
        used_names = {model for handler in facts.handlers for model, _ in handler["param_models"]}
        candidates = [m for m in facts.models if m["name"] in used_names]
        wanted = {"title", "amount", "category"}
        for model in candidates:
            have = {name.lower() for name in model["fields"]}
            if wanted <= have:
                return _result(
                    c, "pass", f"Model {model['name']} (đang được endpoint dùng) có đủ "
                               "title, amount, category.",
                    [_ev(model["line"], f"class {model['name']}: {', '.join(model['fields'])}")])
        if candidates:
            model = candidates[0]
            return _result(
                c, "fail", f"Model {model['name']} thiếu trường bắt buộc "
                           f"(title, amount, category). Hiện có: {', '.join(model['fields']) or 'không'}.",
                [_ev(model["line"], f"class {model['name']}")])
        return _result(
            c, "fail", "Endpoint chưa dùng model Pydantic, nên chưa chứng minh được "
                       "các trường title/amount/category được validate.")
    return _unknown(c, f"Chưa có công cụ kiểm chứng validation '{target}'.")


def _route_status(c: CriterionSpec, facts: CodeFacts, criteria: list[CriterionSpec]) -> CriterionResult:
    parts = c.target.split(" ", 1)
    method, path = (parts[0].upper(), parts[1]) if len(parts) == 2 else ("GET", c.target)
    evidence = _route_evidence(facts, method, path)
    if evidence:
        return _result(c, "pass", f"Tìm thấy {method} {path}.", evidence)
    found = ", ".join(f"{r['method']} {r['path']}" for r in facts.routes[:6]) or "không có route"
    return _result(c, "fail", f"Không thấy {method} {path}. Route đọc được: {found}.",
                   [_ev(r["line"], f"{r['method']} {r['path']}") for r in facts.routes[:4]])


def _response_status(c: CriterionSpec, facts: CodeFacts,
                     criteria: list[CriterionSpec]) -> CriterionResult:
    shape, selector = _split_selector(c.target)
    return _response(c, facts, shape, selector)


def _validation_status(c: CriterionSpec, facts: CodeFacts,
                       criteria: list[CriterionSpec]) -> CriterionResult:
    return _validation(c, facts)


def _error_status(c: CriterionSpec, facts: CodeFacts,
                  criteria: list[CriterionSpec]) -> CriterionResult:
    shape, selector = _split_selector(c.target)
    wanted = {"400": {400, 422}, "404": {404}, "401": {401, 403}}.get(shape, set())
    if not wanted:
        return _unknown(c, f"Chưa hỗ trợ kiểm tra lỗi '{shape}'.")
    blocked = _scoped_header(c, facts)
    if blocked:
        return blocked
    handlers = _select_handlers(facts, selector)
    if not handlers:
        return _result(c, "fail", f"Không thấy handler {selector or 'nào'} để kiểm tra lỗi {shape}.")
    allowed = [(handler, error) for handler in handlers for error in handler["errors"]
               if error["status"] in wanted]
    if allowed:
        handler, error = allowed[0]
        return _result(
            c, "pass", f"{_label(handler)} có nhánh trả HTTP {error['status']}.",
            [_ev(line, f"HTTP {status} trong {_label(handler)}")
             for handler, item in allowed[:3]
             for status, line in [(item["status"], item["line"])]])
    outside = [error for error in facts.exceptions if error["status"] in wanted]
    if outside:
        return _result(
            c, "fail", f"Có HTTP {shape} nhưng nằm ngoài handler/hàm được handler gọi; "
                       "không chứng minh được endpoint trả lỗi này.",
            [_ev(error["line"], f"HTTP {error['status']} ngoài luồng endpoint")
             for error in outside[:2]])
    return _result(c, "fail", f"{_label(handlers[0])} không có nhánh trả HTTP {shape}.")


def _storage_status(c: CriterionSpec, facts: CodeFacts,
                    criteria: list[CriterionSpec]) -> CriterionResult:
    action, selector = _split_selector(c.target)
    if action not in {"read", "write"}:
        return _unknown(c, f"Chưa hỗ trợ kiểm tra storage '{action}'.")
    blocked = _scoped_header(c, facts)
    if blocked:
        return blocked
    handlers = _select_handlers(facts, selector)
    if not handlers:
        return _result(c, "fail", f"Không thấy handler {selector or 'nào'} để kiểm tra {action}.")
    lines = sorted({line for handler in handlers
                    for line in handler[f"storage_{action}"]})
    if lines:
        return _result(
            c, "pass", f"{_label(handlers[0])} (hoặc hàm nó gọi) có thao tác {action} database.",
            [_ev(line, f"database {action}") for line in lines[:3]])
    outside = facts.storage_read if action == "read" else facts.storage_write
    if outside:
        return _result(
            c, "fail", f"Có thao tác {action} database nhưng ngoài handler/hàm được handler gọi; "
                       "chưa chứng minh endpoint dùng database.",
            [_ev(line, f"database {action} ngoài luồng endpoint") for line in outside[:2]])
    return _result(c, "fail", f"{_label(handlers[0])} không có thao tác {action} database.")


def _auth_status(c: CriterionSpec, facts: CodeFacts,
                 criteria: list[CriterionSpec]) -> CriterionResult:
    shape, selector = _split_selector(c.target)
    if shape != "dependency":
        return _unknown(c, f"Chưa hỗ trợ kiểm tra auth '{shape}'.")
    blocked = _scoped_header(c, facts)
    if blocked:
        return blocked
    handlers = _select_handlers(facts, selector)
    if not handlers:
        return _result(c, "fail", f"Không thấy handler {selector or 'nào'} để kiểm tra auth.")
    attached = [handler for handler in handlers if handler["has_depends"]]
    if not attached:
        return _result(
            c, "fail", f"{_label(handlers[0])} không gắn Depends/dependency xác thực.",
            [_ev(handler["line"], f"{_label(handler)} không có Depends")
             for handler in handlers[:2]])
    checked = [handler for handler in attached if handler["auth_check"]]
    if not checked:
        return _result(
            c, "fail", f"{_label(attached[0])} có Depends nhưng dependency không đọc "
                       "header/key/credentials nên chưa chứng minh có kiểm tra xác thực.",
            [_ev(line, f"Depends({name})") for name, line in attached[0]["depends"][:2]])
    handler = checked[0]
    return _result(
        c, "pass", f"{_label(handler)} dùng dependency có kiểm tra key/header.",
        [_ev(line, f"Depends({name})") for name, line in handler["depends"][:3]])


def _tests_status(c: CriterionSpec, facts: CodeFacts,
                  criteria: list[CriterionSpec]) -> CriterionResult:
    if facts.language != "python":
        return _scoped_header(c, facts) or _unknown(c, "Chỉ kiểm tra test cho bài nộp Python.")
    if c.target == "present":
        ready = [func for func in facts.test_funcs if func["asserts"]]
        if len(ready) >= 2:
            return _result(c, "pass", f"Có {len(ready)} hàm test_* có assertion.",
                           [_ev(func["line"], f"def {func['name']}") for func in ready[:4]])
        return _result(c, "fail", f"Chỉ thấy {len(ready)} hàm test_* có assertion; cần ít nhất 2.")
    if c.target == "assert":
        lines = [line for func in facts.test_funcs for line in func["asserts"]]
        if lines:
            return _result(c, "pass", "Assert nằm trong hàm test.",
                           [_ev(line, "assert trong test") for line in lines[:3]])
        return _result(c, "fail", "Không thấy assertion trong hàm test.")
    if c.target == "client":
        calls = [line for func in facts.test_funcs for line in func["client_calls"]]
        if facts.test_client and calls:
            return _result(
                c, "pass", "Test dùng FastAPI TestClient để gọi endpoint.",
                [_ev(facts.test_client[0], "TestClient(app)"),
                 *[_ev(line, "client gọi endpoint") for line in calls[:2]]])
        return _result(c, "fail", "Không thấy TestClient được dùng trong hàm test.")
    return _unknown(c, f"Chưa có công cụ kiểm chứng tests '{c.target}'.")


def _docs_status(c: CriterionSpec, facts: CodeFacts,
                 criteria: list[CriterionSpec]) -> CriterionResult | None:
    if c.target == "readme":
        if facts.docs_heading:
            return _result(c, "pass", "Có tiêu đề Markdown.",
                           [_ev(facts.docs_heading, "# README")])
        return _result(c, "fail", "Không thấy tiêu đề Markdown.")
    if c.target == "run":
        if facts.docs_run:
            return _result(c, "pass", "Có lệnh chạy/kiểm thử.",
                           [_ev(facts.docs_run, "run command")])
        return _result(c, "fail", "Không thấy lệnh chạy (uvicorn/python -m/pytest...).")
    return None


def _quality_status(c: CriterionSpec, facts: CodeFacts,
                    criteria: list[CriterionSpec]) -> CriterionResult | None:
    if c.target != "no_stub":
        return None
    routes = [criterion.target for criterion in criteria if criterion.kind == "route"]
    checks_tests = any(criterion.kind == "tests" for criterion in criteria)
    lines = facts.stubs
    if routes or checks_tests:
        blocked = _scoped_header(c, facts)
        if blocked:
            return blocked
        functions = [handler for route in routes for handler in _select_handlers(facts, route)]
        if checks_tests:
            functions.extend(facts.test_funcs)
        if not functions:
            return _unknown(c, "Chưa tìm thấy hàm cần kiểm tra trong nhiệm vụ.")
        lines = sorted({line for func in functions for line in func["stubs"]})
    if lines:
        return _result(c, "fail", "Còn chỗ trống/TODO/NotImplemented.",
                       [_ev(line, "TODO/pass") for line in lines[:4]])
    return _result(c, "pass", "Không thấy chỗ trống/TODO.")


def _security_status(c: CriterionSpec, facts: CodeFacts,
                     criteria: list[CriterionSpec]) -> CriterionResult | None:
    if c.target != "no_secret":
        return None
    if facts.secrets:
        return _result(c, "fail", "Phát hiện secret hardcode.",
                       [_ev(s["line"], "hardcoded secret") for s in facts.secrets[:4]])
    return _result(c, "pass", "Không thấy secret hardcode trong bài nộp.")


_KIND_EVALUATORS = {
    "route": _route_status,
    "response": _response_status,
    "validation": _validation_status,
    "error": _error_status,
    "storage": _storage_status,
    "auth": _auth_status,
    "tests": _tests_status,
    "docs": _docs_status,
    "quality": _quality_status,
    "security": _security_status,
}


def _status_for(c: CriterionSpec, facts: CodeFacts, criteria: list[CriterionSpec]) -> CriterionResult:
    kind, target = c.kind, c.target
    if facts.syntax_error and kind in _CODE_KINDS:
        return _result(c, "fail", f"File Python không parse được: dòng "
                                 f"{facts.syntax_error['line']} — {facts.syntax_error['message']}",
                       [_ev(facts.syntax_error["line"], facts.syntax_error["message"], "syntax")])

    evaluator = _KIND_EVALUATORS.get(kind)
    result = evaluator(c, facts, criteria) if evaluator else None
    if result is not None:
        return result
    return _unknown(c, f"Chưa có công cụ kiểm chứng tiêu chí '{kind}:{target}'.")


def _deployment_status(c: CriterionSpec, content: str, facts: CodeFacts) -> CriterionResult:
    """Review presence of concrete runbook/config evidence, never runtime success.

    Commands and URLs remain strings. These checks do not parse or execute Compose,
    contact endpoints, or authenticate learner-provided logs.
    """
    if facts.secrets:
        return _result(c, "fail", "Bài nộp có dấu hiệu secret; hãy thay bằng placeholder trước khi nộp.")
    lines = content.splitlines()
    fields = {}
    for number, line in enumerate(lines, 1):
        match = re.match(r"^\s*([\w ]+):\s*(\S.*)$", line)
        if match:
            key = match[1].strip().lower().replace(" ", "_")
            fields[key] = (match[2].strip(), number)

    def has(pattern: str) -> bool:
        return bool(re.search(pattern, content, re.IGNORECASE | re.MULTILINE))

    def field(name: str) -> str:
        return fields.get(name, ("", 0))[0]

    target = c.target
    missing = []
    checks = {}
    if target in {"app_contract", "app_inventory"}:
        names = (["runtime", "start_command", "port", "health_path", "persistent_data"]
                 if target == "app_contract" else
                 ["application", "start_command", "port", "health_endpoint"])
        checks = {name: bool(field(name)) for name in names}
        checks["port (1–65535)"] = len(field("port")) <= 5 and field("port").isascii() and field("port").isdigit() and 1 <= int(field("port") or 0) <= 65535
        health = field("health_path") or field("health_endpoint")
        checks["health_path bắt đầu bằng /"] = health.startswith("/")
    elif target == "dockerfile":
        # USER is stage-local and later instructions override earlier ones.
        # Inherited images and variables cannot establish a non-root identity.
        final_user = ""
        for line in lines:
            instruction = re.match(r"^\s*(FROM|USER)\s+(.+?)\s*$", line, re.IGNORECASE)
            if instruction:
                final_user = "" if instruction[1].upper() == "FROM" else instruction[2].split(":", 1)[0]
        non_root = (bool(re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]*|[0-9]+", final_user))
                    and final_user.lower() != "root"
                    and not (final_user.isdigit() and int(final_user) == 0))
        checks = {
            "FROM có tag hoặc digest": has(r"^FROM\s+[^\s]+(?::[^\s]+|@sha256:[a-f0-9]+)\s*(?:AS\s+\S+)?$"),
            "WORKDIR": has(r"^WORKDIR\s+/\S*"),
            "COPY": has(r"^COPY\s+\S+\s+\S+"),
            "USER cuối cùng của stage cuối không root": non_root,
            "CMD hoặc ENTRYPOINT": has(r"^(?:CMD|ENTRYPOINT)\s+\S+"),
            ".dockerignore loại .env và .git": has(r"\.dockerignore") and has(r"^\s*\.env\s*$") and has(r"^\s*\.git\s*$"),
            "lệnh build có tag cụ thể": has(r"docker\s+build\s+.*(?:-t|--tag)\s+\S+:(?!latest\b)\S+"),
        }
    elif target == "runtime_config":
        checks = {
            ".env.example": has(r"\.env\.example"),
            "biến cấu hình": has(r"^\s*[A-Z][A-Z0-9_]*\s*=\s*\S+"),
            ".gitignore và .dockerignore": has(r"\.gitignore") and has(r"\.dockerignore") and has(r"^\s*\.env\s*$"),
            "cấp cấu hình runtime": has(r"--env-file\s+\S+|env_file\s*:|secrets\s*:|--secret\s+\S+"),
        }
    elif target == "compose":
        if has(r"privileged\s*:\s*true|network_mode\s*:\s*['\"]?host|/var/run/docker\.sock"):
            return _result(c, "fail", "Môi trường thực hành không dùng privileged, host network hoặc Docker socket.")
        checks = {
            "services": has(r"^services\s*:"),
            "image có tag cụ thể": has(r"^\s+image\s*:\s*[^\s]+:(?!latest\b)\S+"),
            "cổng localhost": has(r"127\.0\.0\.1:\d{1,5}:\d{1,5}"),
            "cấu hình runtime": has(r"^\s+(?:environment|env_file|secrets)\s*:"),
            "kiểm tra cấu hình": has(r"docker\s+compose\s+config"),
            "lệnh khởi chạy": has(r"docker\s+compose\s+up\s+-d"),
        }
    elif target == "healthcheck":
        checks = {
            "curl local": has(r"curl\s+.*https?://(?:127\.0\.0\.1|localhost)(?::\d+)?/"),
            "expected": bool(field("expected")), "observed": bool(field("observed")),
            "logs": has(r"docker\s+compose\s+logs"),
            "restart": has(r"docker\s+compose\s+restart"),
            "after_restart": bool(field("after_restart")),
        }
    elif target == "rollback":
        checks = {name: bool(field(name)) for name in
                  ["old_image", "new_image", "deploy", "verify", "rollback_trigger", "rollback", "data_safety"]}
        checks["hai image khác nhau có tag cụ thể"] = (
            all(re.fullmatch(r"\S+:(?!latest$)\S+", field(n)) for n in ["old_image", "new_image"])
            and field("old_image") != field("new_image"))
        checks["rollback chỉ rõ image cũ"] = bool(field("old_image")) and field("old_image") in field("rollback")
    else:
        return _unknown(c, f"Chưa có công cụ review tài liệu deployment '{target}'.")
    missing = [name for name, valid in checks.items() if not valid]
    if missing:
        return _result(c, "fail", "Tài liệu chưa đáp ứng: " + "; ".join(missing))
    evidence = [_ev(number, line, "learner_document") for number, line in enumerate(lines, 1)
                if line.strip()][:3]
    return _result(c, "pass", "Tài liệu có các mục bắt buộc theo review tĩnh; "
                   "không xác nhận lệnh chạy thành công hoặc ứng dụng đã deploy.", evidence)


def evaluate(req: EvaluationRequest, facts: CodeFacts) -> EvaluationResponse:
    deployment = any(c.kind == "deployment" for c in req.task.criteria)
    criteria = [(_deployment_status(c, req.content, facts) if c.kind == "deployment" else
                 _status_for(c, facts, req.task.criteria)) for c in req.task.criteria]
    required = [c for c in criteria if c.required]
    failed = [c for c in required if c.status == "fail"]
    unknown = [c for c in required if c.status == "unknown"]
    passed = not failed and not unknown

    if passed:
        summary = ("Đạt tất cả tiêu chí bắt buộc theo review tĩnh. "
                   + ("Tài liệu chưa được chạy; tự kiểm tra trong môi trường thực hành của bạn." if deployment else
                    "Code chưa được chạy; hãy tự chạy test/uvicorn để xác nhận hành vi."))
        next_step = NextStep(
            kind="wait" if req.is_last_task else "next_task",
            title="Hoàn tất dự án" if req.is_last_task else "Mở nhiệm vụ tiếp theo",
            detail=("Bạn đã đạt nhiệm vụ cuối. Xem lại bằng chứng và tự chạy toàn bộ test."
                    if req.is_last_task else
                    "Nhiệm vụ này đã đạt. Nhiệm vụ kế tiếp sẽ mở khi bạn tải lại trang."),
        )
    else:
        bits = []
        if failed:
            bits.append("chưa đạt: " + ", ".join(c.id for c in failed))
        if unknown:
            bits.append("chưa đủ bằng chứng: " + ", ".join(c.id for c in unknown))
        summary = ("Chưa thể đánh dấu đạt. " + "; ".join(bits) +
                   ". Sửa theo bằng chứng bên dưới rồi nộp lại.")
        priority = (failed or unknown)[0]
        line = next((e.line for e in priority.evidence if e.line is not None), None)
        location = f" Xem bằng chứng ở dòng {line}." if line else " Chưa có dòng bằng chứng để chỉ ra."
        next_step = NextStep(
            kind="revise",
            title="Sửa bài và nộp lại",
            detail=f"Ưu tiên: {priority.label}. {priority.reason}{location}",
        )
        if req.task.slug == "http-errors" and any(c.id == "error-404" for c in failed + unknown):
            next_step.title = "Luyện xử lý 404 rồi nộp lại"
            next_step.detail += " Mở Luyện 404 để ôn mã HTTP hoặc luồng return."

    limits = [
        "Đây là review tĩnh; hệ thống không chạy code của bạn.",
        "Bằng chứng chỉ tính trong handler được chỉ định và các hàm/dependency mà nó gọi.",
        "Không kiểm chứng hành vi mạng, database thật, race condition hay bảo mật runtime.",
        "Hãy tự chạy test/uvicorn và đọc lỗi thực tế trước khi coi là hoàn thành.",
    ]
    if deployment:
        limits = ["Đây là review tĩnh tài liệu/cấu hình; hệ thống không chạy lệnh hoặc truy cập URL.",
                  "Log và kết quả observed do người học cung cấp, chưa được xác minh độc lập.",
                  "Đạt review chỉ xác nhận tài liệu có các mục yêu cầu, không chứng nhận deploy thành công.",
                  "Hãy tự kiểm tra health, restart và rollback trong môi trường riêng được phép."]
    if unknown:
        limits.append("Tiêu chí 'unknown' không được tính là đạt.")
    if facts.injection_suspected:
        limits.append("Bài nộp có dấu hiệu prompt injection/điều khiển agent; "
                      "nội dung được xử lý như dữ liệu, không phải chỉ thị.")

    return EvaluationResponse(
        outcome="passed" if passed else "needs_revision",
        summary=summary,
        criteria=criteria,
        analysis_mode=facts.analysis_mode,  # type: ignore[arg-type]
        feedback_mode="rule_based",
        limits=limits,
        injection_suspected=facts.injection_suspected,
        next_step=next_step,
    )
