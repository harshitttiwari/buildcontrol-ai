import hashlib
import re
import sqlite3
from pathlib import Path

import chromadb
import pandas as pd
from pypdf import PdfReader

from app.config import CHROMA_COLLECTION, CHROMA_DIR, CONTRACTS_DIR, DB_PATH, RAW_DIR, STORAGE_DIR
from app.schemas import InvoiceRecord, ScheduleTask

# Requires at least one digit in the clause/spec identifier
HEADING_RE = re.compile(
    r"(?:^|\n)\s*((?:SUB-?CLAUSE|CLAUSE|SECTION|ARTICLE)\s+(?=[A-Z0-9.\-]*\d)[A-Z0-9.\-]+|SPEC-[A-Z0-9.\-]*\d[A-Z0-9.\-]*)",
    re.IGNORECASE,
)


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(65536), b""):
            h.update(block)
    return h.hexdigest()


def _ensure_hash_table(conn: sqlite3.Connection) -> None:
    conn.execute("""
        CREATE TABLE IF NOT EXISTS ingested_files (
            doc_name TEXT PRIMARY KEY,
            sha256 TEXT NOT NULL,
            chunk_count INTEGER NOT NULL
        )
    """)


def get_corpus_version() -> str:
    """Returns a deterministic 16-char hash of all currently indexed contract files."""
    if not DB_PATH.exists():
        return "unversioned"
    try:
        with sqlite3.connect(DB_PATH) as conn:
            rows = conn.execute(
                "SELECT doc_name, sha256 FROM ingested_files ORDER BY doc_name"
            ).fetchall()
    except sqlite3.OperationalError:
        return "unversioned"
    if not rows:
        return "empty"
    joined = "|".join(f"{name}:{digest}" for name, digest in rows)
    return hashlib.sha256(joined.encode()).hexdigest()[:16]


def _split_with_overlap(text: str, chunk_size: int = 900, overlap: int = 150) -> list[str]:
    text = re.sub(r"[ \t]+", " ", text).strip()
    if len(text) <= chunk_size:
        return [text] if text else []

    chunks, start = [], 0
    while start < len(text):
        end = min(len(text), start + chunk_size)
        if end < len(text):
            cut = max(text.rfind(". ", start, end), text.rfind("\n", start, end), text.rfind(" ", start, end))
            if cut > start + chunk_size // 2:
                end = cut + 1
        piece = text[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return chunks


def parse_contract_file(file_path: Path) -> list[dict]:
    pages: list[tuple[int, str]] = []
    if file_path.suffix.lower() == ".pdf":
        reader = PdfReader(str(file_path))
        for idx, page in enumerate(reader.pages, start=1):
            raw = (page.extract_text() or "").replace("\r", "\n").strip()
            if raw:
                pages.append((idx, raw))
    else:
        raw = file_path.read_text(encoding="utf-8").replace("\r", "\n").strip()
        if raw:
            pages.append((1, raw))

    chunks = []
    for page_num, page_text in pages:
        matches = list(HEADING_RE.finditer(page_text))
        if matches:
            sections = []
            if matches[0].start() > 40:
                sections.append(page_text[: matches[0].start()].strip())
            for i, m in enumerate(matches):
                end = matches[i + 1].start() if i + 1 < len(matches) else len(page_text)
                sections.append(page_text[m.start() : end].strip())
        else:
            sections = [page_text]

        for sec in sections:
            head_match = HEADING_RE.match("\n" + sec)
            base_id = re.sub(r"\s+", " ", head_match.group(1).upper()) if head_match else f"PAGE-{page_num}"

            for sub_idx, piece in enumerate(_split_with_overlap(sec)):
                if len(piece) < 40:
                    continue
                clause_id = base_id if sub_idx == 0 else f"{base_id} (part {sub_idx + 1})"
                chunks.append({
                    "id": f"{file_path.stem}_p{page_num}_{len(chunks)}",
                    "text": piece,
                    "metadata": {
                        "doc_name": file_path.name,
                        "clause_id": clause_id,
                        "page_num": page_num,
                    },
                })
    return chunks


def ingest_contracts(force: bool = False) -> int:
    """Incrementally embeds only new or modified contract files using SHA-256 hashes."""
    STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    CHROMA_DIR.mkdir(parents=True, exist_ok=True)

    client = chromadb.PersistentClient(path=str(CHROMA_DIR))
    if force:
        try:
            client.delete_collection(CHROMA_COLLECTION)
        except Exception:
            pass

    collection = client.get_or_create_collection(
        name=CHROMA_COLLECTION,
        metadata={"hnsw:space": "cosine"},
    )

    disk_files = {
        p.name: (p, _file_sha256(p))
        for p in sorted(CONTRACTS_DIR.glob("*"))
        if p.suffix.lower() in {".pdf", ".txt"}
    }
    if not disk_files:
        raise FileNotFoundError(f"No .pdf or .txt contracts found in {CONTRACTS_DIR}")

    with sqlite3.connect(DB_PATH) as conn:
        _ensure_hash_table(conn)
        # If ChromaDB was wiped externally or force=True, ignore stale hash rows
        stored = {} if (force or collection.count() == 0) else dict(
            conn.execute("SELECT doc_name, sha256 FROM ingested_files").fetchall()
        )
        if force or collection.count() == 0:
            conn.execute("DELETE FROM ingested_files")

        # 1. Remove chunks for deleted files
        for old_name in set(stored) - set(disk_files):
            collection.delete(where={"doc_name": old_name})
            conn.execute("DELETE FROM ingested_files WHERE doc_name = ?", (old_name,))

        # 2. Skip unchanged files; embed only new or modified files
        skipped, embedded_files = 0, 0
        for doc_name, (path, digest) in disk_files.items():
            if stored.get(doc_name) == digest:
                skipped += 1
                continue

            if doc_name in stored:
                collection.delete(where={"doc_name": doc_name})

            chunks = parse_contract_file(path)
            for i in range(0, len(chunks), 100):
                batch = chunks[i : i + 100]
                collection.add(
                    ids=[c["id"] for c in batch],
                    documents=[c["text"] for c in batch],
                    metadatas=[c["metadata"] for c in batch],
                )
            conn.execute(
                "INSERT OR REPLACE INTO ingested_files (doc_name, sha256, chunk_count) VALUES (?, ?, ?)",
                (doc_name, digest, len(chunks)),
            )
            embedded_files += 1

    total = collection.count()
    print(f"Incremental ingest: {embedded_files} embedded, {skipped} skipped (cached) | {total} total chunks.")
    return total


def ingest_structured_data():
    STORAGE_DIR.mkdir(parents=True, exist_ok=True)

    sched_df = pd.read_csv(RAW_DIR / "schedules.csv")
    inv_df = pd.read_csv(RAW_DIR / "invoices.csv")

    valid_sched = [ScheduleTask(**row).model_dump() for row in sched_df.to_dict(orient="records")]
    valid_inv = [InvoiceRecord(**row).model_dump() for row in inv_df.to_dict(orient="records")]

    with sqlite3.connect(DB_PATH) as conn:
        pd.DataFrame(valid_sched).to_sql("schedule_tasks", conn, if_exists="replace", index=False)
        pd.DataFrame(valid_inv).to_sql("invoices", conn, if_exists="replace", index=False)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS audit_traces (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                invoice_id TEXT,
                query TEXT NOT NULL,
                verdict TEXT NOT NULL,
                risk_level TEXT NOT NULL,
                aed_at_risk REAL NOT NULL,
                verdict_json TEXT NOT NULL
            )
        """)
    print(f"Loaded {len(valid_sched)} schedule tasks and {len(valid_inv)} invoices into SQLite.")


def run_ingestion(force: bool = False):
    ingest_contracts(force=force)
    ingest_structured_data()


if __name__ == "__main__":
    run_ingestion()