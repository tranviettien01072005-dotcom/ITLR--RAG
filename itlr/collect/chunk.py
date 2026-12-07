"""Khối văn bản dài → các đoạn nhỏ (chunking) cho embeddings — tránh cắt nội dung.

Vì sao: mô hình embedding có giới hạn ngữ cảnh (E5 ≈ 512 token). Bài dài bị cắt đuôi
khi encode trực tiếp → tín hiệu mờ. Ta chia đoạn có overlap, encode từng đoạn rồi
gộp (mean + chuẩn hóa L2) — giữ 1:1 với item trong index hiện có (không đổi hợp đồng
API), tài liệu dài không mất đuôi.
Đường viền: đơn giản — theo dòng/câu; không phân tích cấu trúc sâu.
"""

from __future__ import annotations

import re

SENT_RE = re.compile(r"(?<=[.!?])\s+|\n+")
INDEX_CHUNKING = dict(max_chars=900, overlap_chars=120, min_chars=40)


def chunk_text(text: str, *, max_chars: int = INDEX_CHUNKING["max_chars"],
               overlap_chars: int = INDEX_CHUNKING["overlap_chars"],
               min_chars: int = INDEX_CHUNKING["min_chars"], preserve_layout=False) -> list[str]:
    """Trả <list> đoạn ≤ max_chars; rỗng → []. Đoạn ngắn cuối (<min_chars) khớp vào đoạn trước.

    Thuật toán (deterministic, dễ test):
    1) cắt theo câu/không vượt max_chars trừ khi câu riêng lẻ quá dài (_cut_long_gap);
    2) ghép câu liên tiếp; mở lại khi vượt max_chars;
    3) nếu đoạn cuối quá ngắn → gộp với đoạn trước (chứa overlap tự nhiên).
    """
    if max_chars <= 0 or not 0 <= overlap_chars < max_chars or min_chars < 0:
        raise ValueError('Require max_chars > 0, 0 <= overlap_chars < max_chars, min_chars >= 0')
    if not text or not text.strip():
        return []
    text = text.strip()
    if len(text) <= max_chars:
        return [text]

    if preserve_layout or re.search(r"(?m)^\s*(?:```|~~~)", text):
        # Source code is evidence: preserve indentation/newlines, even across cuts.
        blocks = _fenced_spans(text)
        parts = []
        start = 0
        while start < len(text):
            end = min(start + max_chars, len(text))
            if preserve_layout and end < len(text) and not any(a < end < b for a, b in blocks):
                boundary = text.rfind("\n", start + max(overlap_chars, max_chars // 2), end)
                if boundary >= 0:
                    end = boundary + 1
            for opening, closing in blocks:
                if (start < opening < end < closing
                        and opening - start > overlap_chars
                        and closing - opening <= max_chars - overlap_chars):
                    # Carry preceding context, then keep a small complete code
                    # block together. Oversized blocks still use bounded cuts.
                    end = opening
                    break
            parts.append(text[start:end])
            if end >= len(text):
                break
            start = end - overlap_chars
        return parts

    parts: list[str] = []
    cur: list[str] = []
    cur_len = 0

    sentences = _split_sentences(text)
    for sent in sentences:
        s = sent.strip()
        if not s:
            continue
        if len(s) > max_chars:
            # câu đơn vượt ngưỡng — cắt thô theo ký tự (hiếm gặp; URL/code dài)
            if cur:
                parts.append(" ".join(cur))
                cur, cur_len = [], 0
            for piece in _cut_by_chars(s, max_chars):
                parts.append(piece)
            continue
        if cur_len + len(s) + 1 > max_chars:
            parts.append(" ".join(cur))
            # Overlap chỉ dùng phần còn vừa với câu tiếp theo và dấu cách.
            tail = " ".join(cur)
            budget = min(overlap_chars, max_chars - len(s) - 1)
            tail = tail[-budget:] if budget > 0 else ''
            cur, cur_len = ([tail], len(tail)) if tail else ([], 0)
        cur.append(s)
        cur_len += len(s) + 1
    if cur:
        parts.append(" ".join(cur))

    # gộp đoạn cuối quá ngắn — chỉ khi gộp không phá vỡ bound tối đa max_chars
    if len(parts) >= 2 and len(parts[-1]) < min_chars \
            and len(parts[-2]) + 1 + len(parts[-1]) <= max_chars:
        parts[-2] += " " + parts.pop()

    return [p.strip() for p in parts if p.strip()]


def section_chunks(text):
    """Yield section heading and literal excerpt; headings inside code are content."""
    start, section = 0, ""
    blocks = _fenced_spans(text)
    for heading in re.finditer(r"(?m)^[ \t]{0,3}#{1,6}[ \t]+([^\n]+)", text):
        if any(begin <= heading.start() < end for begin, end in blocks):
            continue
        for chunk in chunk_text(text[start:heading.start()], preserve_layout=True):
            yield section, chunk
        start, section = heading.start(), heading[1].strip()
    for chunk in chunk_text(text[start:], preserve_layout=True):
        yield section, chunk


def _split_sentences(text: str) -> list[str]:
    return [s for s in SENT_RE.split(text) if s.strip()]


def _fenced_spans(text: str) -> list[tuple[int, int]]:
    """Locate complete Markdown fences without rewriting the source evidence."""
    spans = []
    opening = None
    offset = 0
    for line in text.splitlines(keepends=True):
        match = re.match(r"^[ \t]*(`{3,}|~{3,})(.*)$", line.rstrip('\r\n'))
        if match:
            fence, suffix = match.groups()
            if opening is None:
                opening = (offset, fence[0], len(fence))
            elif fence[0] == opening[1] and len(fence) >= opening[2] and not suffix.strip():
                spans.append((opening[0], offset + len(line)))
                opening = None
        offset += len(line)
    return spans


def _cut_by_chars(s: str, max_chars: int) -> list[str]:
    return [s[i:i + max_chars] for i in range(0, len(s), max_chars)]
