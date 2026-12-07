"""Ranking text and public metadata for versioned passages."""


def ranking_text(row):
    return "\n".join(filter(None, (row.get("document_title"), row.get("section"), row["chunk_text"])))


def chunk_hit(row, score, cosine):
    kind = row.get("evidence_kind", "source_text")
    chunk_id = f"{row['item_id']}:{row['chunk_idx']}" if kind == "source_text" else None
    return {**row, "chunk_id": chunk_id, "excerpt": row["chunk_text"],
            "score": score, "dense_score": float(cosine), "evidence_kind": kind}
