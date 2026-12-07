"""Open or provision the Qdrant collection for an immutable release."""

import os
import re


def build_chunk_index(rows, vectors, fingerprint, *, provision=False):
    from itlr.retrieval.qdrant_index import QdrantChunkIndex, RetrievalUnavailable

    version = fingerprint.get("version")
    hashes = [fingerprint.get(key) for key in ("manifest_sha256", "catalog_sha256")]
    if not version or not all(re.fullmatch(r"[a-f0-9]{64}", value or "") for value in hashes):
        raise ValueError("Qdrant requires a versioned manifest and catalog identity")
    try:
        return QdrantChunkIndex(
            rows, vectors,
            release_id=":".join((version, *hashes)),
            url=os.environ.get("ITLR_QDRANT_URL", "http://127.0.0.1:6333"),
            api_key=os.environ.get("ITLR_QDRANT_API_KEY") or None,
            provision=provision,
        )
    except (ValueError, TypeError, KeyError) as exc:
        raise RetrievalUnavailable("Invalid Qdrant release configuration or content") from exc
