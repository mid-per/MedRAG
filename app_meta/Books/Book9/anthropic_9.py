"""
TOC-to-Chunk Mapper for Large Medical Textbooks  (OpenAI version)
=================================================================
Maps Table of Contents entries to chunk start positions in the textbook.

Usage:
    python Antrophic_call.py

Files expected in the same directory:
    - TOC_9.txt                         : Table of Contents (with [level] markers)
    - InternalMed_Harrison_numbered.txt : Numbered chunks of the textbook

Output:
    - toc_mapping.json          : Final JSON mapping
    - toc_mapping_progress.json : Auto-saved progress (resumable if interrupted)
"""

import os
import re
import json
import time
import openai

# ──────────────────────────────────────────────
# Configuration  — tweak these if needed
# ──────────────────────────────────────────────
TOC_FILE        = "TOC_9.txt"
CHUNKS_FILE     = "InternalMed_Harrison_numbered.txt"
OUTPUT_FILE     = "InternalMed_Harrison_structure.json"
PROGRESS_FILE   = "toc_9_mapping_progress.json"

# gpt-4o-mini is the best value: smart enough for matching, very cheap
MODEL           = "gpt-4o-mini"
MAX_TOKENS      = 2048

# How many TOC entries per API call
TOC_BATCH_SIZE  = 20

# Sliding window of chunks sent as context per batch
CHUNK_WINDOW    = 300   # chunks visible to the model at once
CHUNK_OVERLAP   = 50    # look-back overlap to avoid missing boundaries

# Seconds to wait between API calls (avoids rate-limit errors)
RATE_LIMIT_DELAY = 1.0


# ──────────────────────────────────────────────
# Parsing helpers
# ──────────────────────────────────────────────

def parse_toc(filepath: str) -> list[dict]:
    """
    Parse TOC file. Expected format per line:
        [level] Title text
    Example:
        [1] Infectious Diseases
        [2] Approach to the Patient
    """
    entries = []
    with open(filepath, "r", encoding="utf-8") as f:
        for raw_line in f:
            line = raw_line.strip()
            if not line:
                continue
            m = re.match(r'^\[(\d+)\]\s+(.*)', line)
            if m:
                entries.append({
                    "level": int(m.group(1)),
                    "title": m.group(2).strip(),
                })
    return entries


def parse_chunks(filepath: str) -> list[dict]:
    """
    Parse the numbered-chunks file. Each chunk starts with [N] on its own line:
        [0]
        <paragraph text>
        [1]
        <paragraph text>
    Returns list of {"id": int, "text": str}
    """
    chunks = []
    current_id    = None
    current_lines = []

    with open(filepath, "r", encoding="utf-8") as f:
        for raw_line in f:
            line = raw_line.rstrip("\n")
            m = re.match(r'^\[(\d+)\]\s*$', line.strip())
            if m:
                if current_id is not None:
                    chunks.append({"id": current_id,
                                   "text": "\n".join(current_lines).strip()})
                current_id    = int(m.group(1))
                current_lines = []
            else:
                if current_id is not None:
                    current_lines.append(line)

    if current_id is not None:
        chunks.append({"id": current_id,
                       "text": "\n".join(current_lines).strip()})
    return chunks


def build_node_ids(toc_entries: list[dict]) -> list[dict]:
    """Assign hierarchical node_id and parent_id to each TOC entry."""
    counters = {}
    stack    = {}
    result   = []

    for entry in toc_entries:
        lvl = entry["level"]
        counters[lvl] = counters.get(lvl, 0) + 1
        for deeper in list(counters.keys()):
            if deeper > lvl:
                del counters[deeper]
                stack.pop(deeper, None)

        parts   = [str(counters.get(l, 1)) for l in range(1, lvl + 1)]
        node_id = ".".join(parts)
        parent_id = ".".join(parts[:-1]) if len(parts) > 1 else None
        stack[lvl] = node_id

        result.append({**entry, "node_id": node_id,
                       "parent_id": parent_id, "start_chunk": None})
    return result


# ──────────────────────────────────────────────
# Chunk-window helpers
# ──────────────────────────────────────────────

def select_chunk_window(chunks, anchor_idx, window, overlap):
    start = max(0, anchor_idx - overlap)
    end   = min(len(chunks), start + window)
    return chunks[start:end]


def chunks_to_context(chunk_slice: list[dict]) -> str:
    lines = []
    for c in chunk_slice:
        preview = c["text"][:300].replace("\n", " ")
        lines.append(f"[{c['id']}] {preview}")
    return "\n".join(lines)


# ──────────────────────────────────────────────
# Prompt builders
# ──────────────────────────────────────────────

SYSTEM_PROMPT = (
    "You are analyzing a medical textbook split into numbered chunks.\n"
    "Task: for each Table of Contents entry provided, find the chunk ID where "
    "that section first begins.\n\n"
    "Rules:\n"
    "- Return ONLY valid JSON — a list of objects, nothing else.\n"
    "- Each object must have exactly: \"node_id\", \"title\", \"start_chunk\"\n"
    "- start_chunk must be the integer chunk ID (the number in brackets).\n"
    "- If the title is not verbatim in the text, pick where the topic clearly begins.\n"
    "- Do not invent sections. Only map the entries given.\n"
    "- No markdown, no code fences, no explanation — raw JSON only."
)


def build_user_prompt(toc_batch: list[dict], chunk_context: str) -> str:
    toc_lines = "\n".join(
        f'node_id={e["node_id"]}  level={e["level"]}  title="{e["title"]}"'
        for e in toc_batch
    )
    return (
        f"Below are numbered text chunks (format: [chunk_id] first 300 chars):\n\n"
        f"{chunk_context}\n\n"
        f"---\n"
        f"Map each TOC entry to the correct start_chunk:\n\n"
        f"{toc_lines}\n\n"
        f'Return JSON list like: [{{"node_id":"...","title":"...","start_chunk":123}}, ...]'
    )


# ──────────────────────────────────────────────
# API call with retry
# ──────────────────────────────────────────────

def call_openai(client: openai.OpenAI, user_prompt: str, retries: int = 4) -> str:
    for attempt in range(retries):
        try:
            response = client.chat.completions.create(
                model      = MODEL,
                max_tokens = MAX_TOKENS,
                messages   = [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user",   "content": user_prompt},
                ],
            )
            content = response.choices[0].message.content
            if content is None:
                raise ValueError("API returned empty content.")
            return content

        except openai.RateLimitError:
            wait = 30 * (attempt + 1)
            print(f"  Rate limit hit. Waiting {wait}s (retry {attempt+1}/{retries})...")
            time.sleep(wait)

        except openai.APIStatusError as e:
            print(f"  API error {e.status_code}. Retry {attempt+1}/{retries}...")
            time.sleep(10 * (attempt + 1))

    raise RuntimeError("Max retries exceeded.")


def parse_json_response(raw: str) -> list[dict]:
    """Robustly extract JSON list from model response."""
    cleaned = re.sub(r"^```[a-z]*\n?", "", raw.strip(), flags=re.MULTILINE)
    cleaned = re.sub(r"```$", "", cleaned.strip())
    m = re.search(r'\[.*\]', cleaned, re.DOTALL)
    if not m:
        raise ValueError(f"No JSON array in response:\n{raw[:400]}")
    return json.loads(m.group(0))


# ──────────────────────────────────────────────
# Progress save / load
# ──────────────────────────────────────────────

def save_progress(entries: list[dict], processed_count: int):
    with open(PROGRESS_FILE, "w", encoding="utf-8") as f:
        json.dump({"processed": processed_count, "entries": entries}, f, indent=2)
    print(f"  Progress saved ({processed_count} TOC entries done).")


def load_progress() -> tuple[list[dict], int]:
    if not os.path.exists(PROGRESS_FILE):
        return [], 0
    with open(PROGRESS_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)
    print(f"Resuming from saved progress: {data['processed']} entries already done.")
    return data["entries"], data["processed"]


def _build_final_list(toc_entries, results_map):
    return [
        {
            "node_id":     e["node_id"],
            "parent_id":   e["parent_id"],
            "level":       e["level"],
            "title":       e["title"],
            "start_chunk": results_map.get(e["node_id"]),
        }
        for e in toc_entries
    ]


# ──────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────

def main():
    # ── Init OpenAI client ──
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise EnvironmentError(
            "OPENAI_API_KEY environment variable is not set.\n"
            "Set it first:\n"
            "  Mac/Linux : export OPENAI_API_KEY=sk-...\n"
            "  Windows   : set OPENAI_API_KEY=sk-..."
        )
    client = openai.OpenAI(api_key=api_key)

    # ── Load files ──
    print("Loading TOC...")
    raw_toc = parse_toc(TOC_FILE)
    print(f"  {len(raw_toc)} TOC entries found.")

    print("Loading chunks (this may take a moment for 40k chunks)...")
    chunks = parse_chunks(CHUNKS_FILE)
    print(f"  {len(chunks)} chunks found. IDs {chunks[0]['id']} – {chunks[-1]['id']}.")

    # ── Assign node_ids ──
    toc_entries = build_node_ids(raw_toc)

    # ── Load previous progress if resuming ──
    completed_entries, start_index = load_progress()
    results_map: dict[str, int] = {e["node_id"]: e["start_chunk"]
                                    for e in completed_entries}

    total_chunks = len(chunks)
    total_toc    = len(toc_entries)

    def estimate_chunk_index(toc_pos: int) -> int:
        return int((toc_pos / total_toc) * total_chunks)

    # ── Main loop ──
    batch_num = 0
    i = start_index

    while i < total_toc:
        batch     = toc_entries[i: i + TOC_BATCH_SIZE]
        batch_num += 1

        mid_toc_pos  = i + len(batch) // 2
        anchor_idx   = estimate_chunk_index(mid_toc_pos)
        chunk_slice  = select_chunk_window(chunks, anchor_idx,
                                           CHUNK_WINDOW, CHUNK_OVERLAP)
        chunk_context = chunks_to_context(chunk_slice)

        print(f"\nBatch {batch_num}: TOC entries {i+1}–{i+len(batch)} / {total_toc}  "
              f"| Chunk window [{chunk_slice[0]['id']}–{chunk_slice[-1]['id']}]")

        user_prompt = build_user_prompt(batch, chunk_context)

        try:
            raw      = call_openai(client, user_prompt)
            parsed   = parse_json_response(raw)
            for item in parsed:
                chunk_val = item.get("start_chunk")
                if chunk_val is not None:
                    results_map[item["node_id"]] = int(chunk_val)
            print(f"  ✓ Got {len(parsed)} mappings.")

        except (ValueError, json.JSONDecodeError) as e:
            print(f"  ✗ JSON parse error: {e}. Skipping batch.")
        except Exception as e:
            print(f"  ✗ Error: {e}. Saving progress and stopping.")
            save_progress(_build_final_list(toc_entries, results_map), i)
            raise

        i += len(batch)

        if batch_num % 5 == 0:
            save_progress(_build_final_list(toc_entries, results_map), i)

        time.sleep(RATE_LIMIT_DELAY)

    # ── Write final output ──
    final = _build_final_list(toc_entries, results_map)
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(final, f, indent=2, ensure_ascii=False)

    if os.path.exists(PROGRESS_FILE):
        os.remove(PROGRESS_FILE)

    print(f"\n✅ Done! {len(final)} entries written to {OUTPUT_FILE}")
    missing = sum(1 for e in final if e["start_chunk"] is None)
    if missing:
        print(f"⚠️  {missing} entries have start_chunk=null — consider manual review.")


if __name__ == "__main__":
    main()