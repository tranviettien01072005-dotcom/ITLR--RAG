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
_SCOPED = {"response", "validation", "error", "storage", "auth", "tests"}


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
        unresolved = [handler for handler in handlers
                      if handler["returns"].get("call") or handler["returns"].get("unknown")]
        if unresolved:
            return _unknown(
                c, f"{_label(unresolved[0])} có return nhưng không xác định được kiểu list; "
                   "hãy trả trực tiếp list hoặc biến list.",
                [_ev(unresolved[0]["line"], _describe_returns(unresolved[0]))])
        return _result(
            c, "fail", f"{_label(handlers[0])} không trả về list. "
                       f"Hiện tại: {_describe_returns(handlers[0])}.",
            [_ev(handlers[0]["line"], _describe_returns(handlers[0]))])

    if shape == "record":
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
        unresolved = [handler for handler in handlers
                      if handler["returns"].get("call") or handler["returns"].get("unknown")]
        if unresolved:
            return _unknown(
                c, f"{_label(unresolved[0])} có return nhưng không xác định được bản ghi; "
                   "hãy trả trực tiếp dict có id/title/amount.",
                [_ev(unresolved[0]["line"], _describe_returns(unresolved[0]))])
        return _result(
            c, "fail", f"{_label(handlers[0])} không trả về bản ghi. "
                       f"Hiện tại: {_describe_returns(handlers[0])}.",
            [_ev(handlers[0]["line"], _describe_returns(handlers[0]))])

    return _unknown(c, f"Chưa hỗ trợ kiểm tra response '{shape}'.")


def _status_for(c: CriterionSpec, facts: CodeFacts) -> CriterionResult:
    kind, target = c.kind, c.target
    if facts.syntax_error and kind in _CODE_KINDS:
        return _result(c, "fail", f"File Python không parse được: dòng "
                                 f"{facts.syntax_error['line']} — {facts.syntax_error['message']}",
                       [_ev(facts.syntax_error["line"], facts.syntax_error["message"], "syntax")])

    if kind == "route":
        parts = target.split(" ", 1)
        method, path = (parts[0].upper(), parts[1]) if len(parts) == 2 else ("GET", target)
        evidence = _route_evidence(facts, method, path)
        if evidence:
            return _result(c, "pass", f"Tìm thấy {method} {path}.", evidence)
        found = ", ".join(f"{r['method']} {r['path']}" for r in facts.routes[:6]) or "không có route"
        return _result(c, "fail", f"Không thấy {method} {path}. Route đọc được: {found}.",
                       [_ev(r["line"], f"{r['method']} {r['path']}") for r in facts.routes[:4]])

    if kind == "response":
        shape, selector = _split_selector(target)
        return _response(c, facts, shape, selector)

    if kind == "validation":
        if facts.language != "python":
            return _scoped_header(c, facts) or _unknown(
                c, "Chỉ kiểm tra model Pydantic cho bài nộp Python.")
        if target == "pydantic_model":
            if facts.models:
                return _result(c, "pass", "Có class kế thừa Pydantic BaseModel.",
                               [_ev(m["line"], f"class {m['name']}(BaseModel)") for m in facts.models[:2]])
            return _result(c, "fail", "Không thấy class kế thừa BaseModel.")
        if target == "pydantic_model_used":
            handlers = _select_handlers(facts, None)
            used = [(handler, model, line) for handler in handlers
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
            handlers = _select_handlers(facts, None)
            used_names = {model for handler in handlers for model, _ in handler["param_models"]}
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

    if kind == "error":
        shape, selector = _split_selector(target)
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

    if kind == "storage":
        action, selector = _split_selector(target)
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

    if kind == "auth":
        shape, selector = _split_selector(target)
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

    if kind == "tests":
        if facts.language != "python":
            return _scoped_header(c, facts) or _unknown(c, "Chỉ kiểm tra test cho bài nộp Python.")
        if target == "present":
            ready = [func for func in facts.test_funcs if func["asserts"]]
            if len(ready) >= 2:
                return _result(c, "pass", f"Có {len(ready)} hàm test_* có assertion.",
                               [_ev(func["line"], f"def {func['name']}") for func in ready[:4]])
            return _result(c, "fail", f"Chỉ thấy {len(ready)} hàm test_* có assertion; cần ít nhất 2.")
        if target == "assert":
            lines = [line for func in facts.test_funcs for line in func["asserts"]]
            if lines:
                return _result(c, "pass", "Assert nằm trong hàm test.",
                               [_ev(line, "assert trong test") for line in lines[:3]])
            return _result(c, "fail", "Không thấy assertion trong hàm test.")
        if target == "client":
            calls = [line for func in facts.test_funcs for line in func["client_calls"]]
            if facts.test_client and calls:
                return _result(
                    c, "pass", "Test dùng FastAPI TestClient để gọi endpoint.",
                    [_ev(facts.test_client[0], "TestClient(app)"),
                     *[_ev(line, "client gọi endpoint") for line in calls[:2]]])
            return _result(c, "fail", "Không thấy TestClient được dùng trong hàm test.")
        return _unknown(c, f"Chưa có công cụ kiểm chứng tests '{target}'.")

    if kind == "docs" and target == "readme":
        if facts.docs_heading:
            return _result(c, "pass", "Có tiêu đề Markdown.",
                           [_ev(facts.docs_heading, "# README")])
        return _result(c, "fail", "Không thấy tiêu đề Markdown.")

    if kind == "docs" and target == "run":
        if facts.docs_run:
            return _result(c, "pass", "Có lệnh chạy/kiểm thử.",
                           [_ev(facts.docs_run, "run command")])
        return _result(c, "fail", "Không thấy lệnh chạy (uvicorn/python -m/pytest...).")

    if kind == "quality" and target == "no_stub":
        if facts.stubs:
            return _result(c, "fail", "Còn chỗ trống/TODO/NotImplemented.",
                           [_ev(line, "TODO/pass") for line in facts.stubs[:4]])
        return _result(c, "pass", "Không thấy chỗ trống/TODO.")

    if kind == "security" and target == "no_secret":
        if facts.secrets:
            return _result(c, "fail", "Phát hiện secret hardcode.",
                           [_ev(s["line"], "hardcoded secret") for s in facts.secrets[:4]])
        return _result(c, "pass", "Không thấy secret hardcode trong bài nộp.")

    return _unknown(c, f"Chưa có công cụ kiểm chứng tiêu chí '{kind}:{target}'.")


def evaluate(req: EvaluationRequest, facts: CodeFacts) -> EvaluationResponse:
    criteria = [_status_for(c, facts) for c in req.task.criteria]
    required = [c for c in criteria if c.required]
    failed = [c for c in required if c.status == "fail"]
    unknown = [c for c in required if c.status == "unknown"]
    passed = not failed and not unknown

    if passed:
        summary = ("Đạt tất cả tiêu chí bắt buộc theo review tĩnh. "
                   "Code chưa được chạy; hãy tự chạy test/uvicorn để xác nhận hành vi.")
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
        next_step = NextStep(
            kind="revise",
            title="Sửa bài và nộp lại",
            detail="Giữ lại phần đã đúng, bổ sung đúng chỗ bị đánh dấu chưa đạt.",
        )

    limits = [
        "Đây là review tĩnh; hệ thống không chạy code của bạn.",
        "Bằng chứng chỉ tính trong handler được chỉ định và các hàm/dependency mà nó gọi.",
        "Không kiểm chứng hành vi mạng, database thật, race condition hay bảo mật runtime.",
        "Hãy tự chạy test/uvicorn và đọc lỗi thực tế trước khi coi là hoàn thành.",
    ]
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
