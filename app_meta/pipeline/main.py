import json
import re
from pathlib import Path
from index_loader import load_index
from retriever import Retriever
from llm import LLM
from rag_pipeline import RAGPipeline
from query_builder import QueryBuilder
from collections import Counter
import sys

BASE_DIR = Path(__file__).resolve().parent.parent.parent
BASE_INDEX = Path(__file__).resolve().parent.parent / "index"
DATA_PATH = BASE_DIR / "data/MedQA_data_clean/questions/US/test.jsonl"
RESULTS_DIR = Path(__file__).resolve().parent.parent / "results"
RESULTS_DIR.mkdir(exist_ok=True)
RESULTS_FILE = RESULTS_DIR / "app_meta_llama_keywords_0.82_parent30_v5.txt"

def extract_answer(text: str) -> str:
    matches = re.findall(r'\b[A-E]\b', text)
    return matches[-1] if matches else None

class Tee:
    """Write to both terminal and file simultaneously."""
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

index, chunks = load_index()
retriever = Retriever(
    index, chunks,
    device="cpu",
    candidate_k=80,
    parent_index_path=BASE_INDEX / "parent_summary.faiss",
    parent_meta_path=BASE_INDEX / "parent_summary_meta.pkl",
    parent_top_k=30
)
llm = LLM(host="http://localhost:11434", model="llama3.1:8b")
query_builder = QueryBuilder()
pipeline = RAGPipeline(retriever, llm, query_builder, min_score=0.80)

# ── Evaluation ────────────────────────────────────────────────────────────────

LIMIT = None

with open(RESULTS_FILE, "w", encoding="utf-8") as f:
    sys.stdout = Tee(f)

    correct = 0
    total = 0
    all_results = []
    predictions = []
    golds_list = []
    node_counter = Counter()
    node_to_book = {}

    with open(DATA_PATH, "r", encoding="utf-8") as data_f:
        for line in data_f:
            if LIMIT and total >= LIMIT:
                break

            sample = json.loads(line)
            question = sample["question"]
            options = sample["options"]
            gold = sample["answer_idx"]

            result = pipeline.run(question, options)
            prediction = extract_answer(result["answer"])

            # Skip timeout/error responses
            if result["answer"].startswith("TIMEOUT") or result["answer"].startswith("ERROR"):
                print(f"\nQ{total+1}: SKIPPED ({result['answer']})")
                total += 1
                continue    

            all_results.append(result)
            predictions.append(prediction)
            golds_list.append(gold)

            for r in result["retrieved"]:
                nid = r["metadata"].get("node_id")
                node_counter[nid] += 1
                node_to_book[nid] = r["metadata"].get("book", "?")

            print(f"\nQ{total+1}: {question[:100]}...")
            print(f"KEYWORDS: {result['keywords']}")
            print(f"PRED: {prediction} | GOLD: {gold} | {'✓' if prediction == gold else '✗'} | context={'YES' if result['context_used'] else 'NO'} | best_score:{result['best_score']:.4f}")
            print("Sources:")
            for r in result["retrieved"]:
                meta = r["metadata"]
                level_key = next((k for k in sorted(meta.keys()) if k.startswith("level_")), None)
                level_val = meta.get(level_key, "")
                print(f"  [{meta.get('book')}] {level_val} | node:{meta.get('node_id')} score:{r['score']:.4f}")

            if prediction == gold:
                correct += 1
            f.flush()
            total += 1

    # ── Summary ───────────────────────────────────────────────────────────────

    context_used_count = sum(1 for r in all_results if r["context_used"])
    context_correct = sum(
        1 for i, r in enumerate(all_results)
        if r["context_used"] and predictions[i] == golds_list[i]
    )
    no_context_correct = sum(
        1 for i, r in enumerate(all_results)
        if not r["context_used"] and predictions[i] == golds_list[i]
    )

    print("\n" + "="*60)
    print(f"TOTAL: {total} | CORRECT: {correct} | ACCURACY: {correct/total:.4f}")
    print(f"Context used: {context_used_count}/{total} questions")
    print(f"Correct WITH context:    {context_correct}/{context_used_count}")
    print(f"Correct WITHOUT context: {no_context_correct}/{total - context_used_count}")
    print("\nMost common nodes across all queries:")
    for node, count in node_counter.most_common(20):
        book = node_to_book.get(node, "?")
        print(f"  {count:3d}x  {node:30s}  {book}")

    sys.stdout = sys.stdout.terminal  # restore stdout