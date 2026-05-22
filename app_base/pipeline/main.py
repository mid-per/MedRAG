import json
import re
import sys
from pathlib import Path
from index_loader import load_index
from retriever import Retriever
from llm import LLM
from rag_pipeline import RAGPipeline
from collections import Counter

BASE_DIR = Path(__file__).resolve().parent.parent.parent
DATA_PATH = BASE_DIR / "data/MedQA_data_clean/questions/US/test.jsonl"
RESULTS_DIR = Path(__file__).resolve().parent.parent / "results"
RESULTS_DIR.mkdir(exist_ok=True)
RESULTS_FILE = RESULTS_DIR / "app_base_llama.txt"


def extract_answer(text: str) -> str:
    matches = re.findall(r'\b[A-E]\b', text)
    return matches[-1] if matches else None


class Tee:
    def __init__(self, file):
        self.file = file
        self.terminal = sys.stdout

    def write(self, message):
        self.terminal.write(message)
        self.file.write(message)

    def flush(self):
        self.terminal.flush()
        self.file.flush()


# ── Load ──────────────────────────────────────────────────────────────────────

index, chunks = load_index(
    index_path="index/medqa.faiss",
    chunks_path="index/medqa_chunks.pkl"
)
retriever = Retriever(index, chunks, device="cpu")
llm = LLM(host="http://localhost:11434", model="llama3.1:8b")
pipeline = RAGPipeline(retriever, llm)

# ── Evaluation ────────────────────────────────────────────────────────────────

with open(RESULTS_FILE, "w", encoding="utf-8") as f:
    sys.stdout = Tee(f)

    correct = 0
    total = 0
    skipped = []
    node_counter = Counter()
    node_to_book = {}

    with open(DATA_PATH, "r", encoding="utf-8") as data_f:
        for line in data_f:
            sample = json.loads(line)
            question = sample["question"]
            options = sample["options"]
            gold = sample["answer_idx"]

            result = pipeline.run(question, options)

            if result["answer"].startswith("TIMEOUT") or result["answer"].startswith("ERROR"):
                print(f"\nQ{total+1}: SKIPPED ({result['answer']})")
                skipped.append(total + 1)
                total += 1
                f.flush()
                continue

            prediction = extract_answer(result["answer"])

            for r in result["retrieved"]:
                nid = r["metadata"].get("node_id")
                node_counter[nid] += 1
                node_to_book[nid] = r["metadata"].get("book", "?")

            print(f"\nQ{total+1}: {question[:100]}...")
            print(f"PRED: {prediction} | GOLD: {gold} | {'✓' if prediction == gold else '✗'}")
            print("Sources:")
            for r in result["retrieved"]:
                meta = r["metadata"]
                level_key = next((k for k in sorted(meta.keys()) if k.startswith("level_")), None)
                level_val = meta.get(level_key, "")
                print(f"  [{meta.get('book')}] {level_val} | node:{meta.get('node_id')} score:{r['score']:.4f}")

            if prediction == gold:
                correct += 1
            total += 1
            f.flush()

    # ── Summary ───────────────────────────────────────────────────────────────

    print("\n" + "="*60)
    print(f"TOTAL: {total} | CORRECT: {correct} | ACCURACY: {correct/total:.4f}")
    print(f"Skipped: {len(skipped)} → {skipped}")
    print("\nMost common nodes across all queries:")
    for node, count in node_counter.most_common(20):
        book = node_to_book.get(node, "?")
        print(f"  {count:3d}x  {node:30s}  {book}")

    sys.stdout = sys.stdout.terminal