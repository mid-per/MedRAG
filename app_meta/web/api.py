from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel
from pathlib import Path
import sys
import uuid
import re
import random
import json
from fastapi import FastAPI, Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
BASE_DIR = Path(__file__).resolve().parent.parent.parent
BASE_INDEX = Path(__file__).resolve().parent.parent / "index"


from index_loader import load_index
from retriever import Retriever
from llm import LLM
from rag_pipeline import RAGPipeline
from query_builder import QueryBuilder
from argument_miner import ArgumentMiner
from argdown_exporter import ArgdownExporter
from parent_expander import ParentExpander

from database import init_db, SessionLocal, AskHistory, TestHistory
from auth import (get_db, create_token, decode_token, 
                  get_user_by_username, create_user, authenticate_user)
from sqlalchemy.orm import Session

app = FastAPI()

def load_questions():
    questions = []
    with open(str(BASE_DIR / "data/MedQA_data_clean/questions/US/test.jsonl"), 
              "r", encoding="utf-8") as f:
        for i, line in enumerate(f):
            sample = json.loads(line)
            questions.append({
                "id": i,
                "question": sample["question"],
                "options": sample["options"],
                "answer_idx": sample["answer_idx"]
            })
    return questions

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
miner = ArgumentMiner(llm)
exporter = ArgdownExporter()
parent_expander = ParentExpander()
ALL_QUESTIONS = load_questions()
test_sessions = {} 
sessions = {}
init_db()
security = HTTPBearer(auto_error=False)

def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db)
):
    """Get current user from JWT token. Returns None if not authenticated."""
    if not credentials:
        return None
    payload = decode_token(credentials.credentials)
    if not payload:
        return None
    user = db.query(AskHistory.__table__).filter_by(id=int(payload["sub"])).first()
    # Get user from users table
    from database import User
    return db.query(User).filter(User.id == int(payload["sub"])).first()

def extract_letter(text: str) -> str:
    matches = re.findall(r'\b[A-E]\b', text)
    return matches[-1] if matches else "?"

def to_mermaid(mined: dict, answer_letter: str, question: str = "") -> str:
    premises = mined.get("premises", [])
    conclusion = mined.get("conclusion", f"Answer: {answer_letter}")
    from_internal = mined.get("from_internal_knowledge", False)
    internal_knowledge = mined.get("internal_knowledge", [])
    question_facts = mined.get("question_facts", [])

    if isinstance(internal_knowledge, str):
        internal_knowledge = [internal_knowledge] if internal_knowledge.strip() else []

    def sanitize(text: str) -> str:
        return str(text).replace('"', "'").replace('\n', ' ').replace('(', '').replace(')', '')

    def wrap(text: str, width: int = 45) -> str:
        text = sanitize(text)
        words = text.split()
        lines = []
        current = []
        count = 0
        for word in words:
            count += len(word) + 1
            current.append(word)
            if count > width:
                lines.append(" ".join(current))
                current = []
                count = 0
        if current:
            lines.append(" ".join(current))
        return "<br/>".join(lines)

    def short(text: str, limit: int = 60) -> str:
        text = sanitize(text)
        return text if len(text) <= limit else text[:limit] + "..."

    lines = ["flowchart TD"]

    # Question node
    q_text = wrap(question) if question else "Medical Question"
    lines.append(f'    Q["Question: {q_text}"]')
    lines.append('')

    # Conclusion node — green
    if len(answer_letter) <= 1:
        prefix = f"Answer {answer_letter}"
    else:
        prefix = "Answer"

    lines.append(f'    C[/"{wrap(prefix + ": " + conclusion)}"/]:::answer')
    lines.append('')

    if from_internal:
        if question_facts:
            for i, qf in enumerate(question_facts):
                lines.append(f'    QF{i+1}["📋 {wrap(qf)}"]:::qfact')
            lines.append('')

        if internal_knowledge:
            for i, ik in enumerate(internal_knowledge):
                lines.append(f'    I{i+1}["{wrap(ik)}<br/><br/>Internal Knowledge"]:::internal')
            lines.append('')

        if question_facts:
            for i in range(len(question_facts)):
                lines.append(f'    Q --> QF{i+1}')

        if internal_knowledge:
            for i in range(len(internal_knowledge)):
                anchor = f'QF{i+1}' if i < len(question_facts) else 'Q'
                lines.append(f'    {anchor} --> I{i+1}')
                lines.append(f'    I{i+1} --> C')
        else:
            for i in range(len(question_facts)):
                lines.append(f'    QF{i+1} --> C')
            if not question_facts:
                lines.append(f'    Q --> C')

    else:
        if question_facts:
            for i, qf in enumerate(question_facts):
                lines.append(f'    QF{i+1}["📋 {wrap(qf)}"]:::qfact')

        # Retrieved premise nodes — purple with source at bottom
        for i, p in enumerate(premises):
            statement = wrap(p.get("statement", ""))
            source = wrap(p.get("source", "Unknown"), width=50)
            lines.append(f'    P{i+1}["{statement}<br/><br/>Source: {source}"]:::retrieved')

        # Internal knowledge nodes — blue with label at bottom
        for i, ik in enumerate(internal_knowledge):
            lines.append(f'    I{i+1}["{wrap(ik)}<br/><br/>Internal Knowledge"]:::internal')

        lines.append('')

        # Q → question facts (fan-out)
        if question_facts:
            for i in range(len(question_facts)):
                lines.append(f'    Q --> QF{i+1}')

        # Facts → premises via links_to_fact_index
        for i, p in enumerate(premises):
            fact_idx = p.get("links_to_fact_index") or 1
            try:
                fact_idx = int(fact_idx)
            except (TypeError, ValueError):
                fact_idx = 1
            fact_idx = max(1, min(fact_idx, len(question_facts))) if question_facts else 0
            anchor = f'QF{fact_idx}' if question_facts else 'Q'
            lines.append(f'    {anchor} --> P{i+1}')
            lines.append(f'    P{i+1} --> C')

        # Internal knowledge → conclusion
        for i in range(len(internal_knowledge)):
            anchor = f'QF{len(question_facts)}' if question_facts else 'Q'
            lines.append(f'    {anchor} --> I{i+1}')
            lines.append(f'    I{i+1} --> C')

        if not premises and not internal_knowledge:
            anchor = f'QF1' if question_facts else 'Q'
            lines.append(f'    {anchor} --> C')

    # Styles
    lines.append('')
    lines.append('    classDef internal fill:#d4edff,stroke:#0090ff,color:#00457a')
    lines.append('    classDef qfact fill:#fff3cd,stroke:#f5a623,color:#7a4f00')
    lines.append('    classDef retrieved fill:#f0e6ff,stroke:#9b59b6,color:#4a235a')
    lines.append('    classDef answer fill:#d4edda,stroke:#00c896,color:#155724')

    return "\n".join(lines)

# ── Models ────────────────────────────────────────────────────────────────────

class AskRequest(BaseModel):
    question: str
    options: dict

class ExplainRequest(BaseModel):
    session_id: str

# ── Browse endpoint ──────────────────────────────────────────────────────────

@app.get("/questions")
async def get_questions(page: int = 1, per_page: int = 10, search: str = ""):
    filtered = ALL_QUESTIONS
    if search.strip():
        search_lower = search.lower()
        filtered = [q for q in ALL_QUESTIONS 
                   if search_lower in q["question"].lower()]
    
    total = len(filtered)
    start = (page - 1) * per_page
    end = start + per_page
    page_items = filtered[start:end]
    
    return {
        "total": total,
        "page": page,
        "per_page": per_page,
        "total_pages": (total + per_page - 1) // per_page,
        "questions": [
            {
                "id": q["id"],
                "preview": q["question"][:150] + "...",
                "question": q["question"],
                "options": q["options"],
                "answer_idx": q["answer_idx"]
            }
            for q in page_items
        ]
    }

# ── Test endpoints ────────────────────────────────────────────────────────────

class TestStartRequest(BaseModel):
    count: int = 10

class TestSubmitRequest(BaseModel):
    test_session_id: str
    question_id: int
    user_answer: str

class TestExplainRequest(BaseModel):
    test_session_id: str
    question_id: int

@app.post("/test/start")
async def test_start(req: TestStartRequest):
    count = min(req.count, len(ALL_QUESTIONS))
    selected = random.sample(ALL_QUESTIONS, count)
    test_session_id = str(uuid.uuid4())
    test_sessions[test_session_id] = {
        "questions": selected,
        "answers": {},
        "ask_sessions": {}
    }
    return {
        "test_session_id": test_session_id,
        "total": count,
        "questions": selected  
    }

@app.post("/test/submit")
async def test_submit(req: TestSubmitRequest):
    ts = test_sessions.get(req.test_session_id)
    if not ts:
        return {"error": "Test session not found"}
    
    question_data = next(
        (q for q in ts["questions"] if q["id"] == req.question_id), None
    )
    if not question_data:
        return {"error": "Question not found"}
    
    correct = question_data["answer_idx"]
    is_correct = req.user_answer == correct
    
    # Just store the answer — no pipeline call
    ts["answers"][req.question_id] = {
        "user_answer": req.user_answer,
        "correct_answer": correct,
        "is_correct": is_correct
    }
    
    return {
        "is_correct": is_correct,
        "correct_answer": correct,
        "user_answer": req.user_answer
    }

@app.get("/test/results/{test_session_id}")
async def test_results(
    test_session_id: str,
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db)
):
    ts = test_sessions.get(test_session_id)
    if not ts:
        return {"error": "Test session not found"}

    answers = ts["answers"]
    total = len(ts["questions"])
    correct = sum(1 for a in answers.values() if a["is_correct"])
    accuracy = correct / total if total > 0 else 0

    results = []
    for q in ts["questions"]:
        qid = q["id"]
        ans = answers.get(qid, {})
        results.append({
            "id": qid,
            "question_preview": q["question"][:100] + "...",
            "question": q["question"],
            "options": q["options"],
            "user_answer": ans.get("user_answer", "—"),
            "correct_answer": ans.get("correct_answer", q["answer_idx"]),
            "is_correct": ans.get("is_correct", False),
            "ask_session_id": ts.get("ask_sessions", {}).get(qid)
        })

    # Save test history if authenticated
    if credentials:
        payload = decode_token(credentials.credentials)
        if payload:
            history_entry = TestHistory(
                user_id=int(payload["sub"]),
                total=total,
                correct=correct,
                accuracy=accuracy,
                results=json.dumps(results)
            )
            db.add(history_entry)
            db.commit()

    return {
        "total": total,
        "correct": correct,
        "accuracy": accuracy,
        "results": results
    }

@app.post("/test/explain_question")
async def test_explain_question(req: TestExplainRequest):
    """Run pipeline for a specific test question on demand."""
    ts = test_sessions.get(req.test_session_id)
    if not ts:
        return {"error": "Test session not found"}
    
    # Check if already processed
    if req.question_id in ts.get("ask_sessions", {}):
        return {"ask_session_id": ts["ask_sessions"][req.question_id]}
    
    question_data = next(
        (q for q in ts["questions"] if q["id"] == req.question_id), None
    )
    if not question_data:
        return {"error": "Question not found"}
    
    correct = question_data["answer_idx"]
    result = pipeline.run(question_data["question"], question_data["options"])
    parent_summaries = parent_expander.expand(result["retrieved"], min_score=0.80)
    
    ask_session_id = str(uuid.uuid4())
    sessions[ask_session_id] = {
        "question": question_data["question"],
        "options": question_data["options"],
        "answer": result["answer"],
        "answer_letter": correct,
        "retrieved": result["retrieved"],
        "keywords": result.get("keywords", ""),
        "context_used": result["context_used"],
        "best_score": result["best_score"],
        "has_options": True,
        "parent_summaries": parent_summaries
    }
    
    if "ask_sessions" not in ts:
        ts["ask_sessions"] = {}
    ts["ask_sessions"][req.question_id] = ask_session_id
    
    return {"ask_session_id": ask_session_id}

# ── Ask endpoints ────────────────────────────────────────────────────────────────────

@app.post("/ask")
async def ask(
    req: AskRequest,
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db)
):
    options = req.options if req.options and len(req.options) >= 2 else None
    result = pipeline.run(req.question, options)
    print("CHUNK METADATA SAMPLE:", result["retrieved"][0]["metadata"].keys())
    answer_letter = extract_letter(result["answer"]) if result.get("has_options") else None
    parent_summaries = parent_expander.expand(result["retrieved"], min_score=0.80)

    session_id = str(uuid.uuid4())
    sessions[session_id] = {
        "question": req.question,
        "options": options,
        "answer": result["answer"],
        "answer_letter": answer_letter,
        "retrieved": result["retrieved"],
        "keywords": result.get("keywords", ""),
        "context_used": result["context_used"],
        "best_score": result["best_score"],
        "has_options": result.get("has_options", False),
        "parent_summaries": parent_summaries
    }

    # Save to history if authenticated
    if credentials:
        payload = decode_token(credentials.credentials)
        if payload:
            sources_json = json.dumps([
                {
                    "book": r["metadata"].get("book"),
                    "node_id": r["metadata"].get("node_id"),
                    "score": r["score"],
                    "section": r["metadata"].get(
                        next((k for k in sorted(r["metadata"].keys()) if k.startswith("level_")), ""), ""
                    )
                } for r in result["retrieved"]
            ])
            history_entry = AskHistory(
                user_id=int(payload["sub"]),
                question=req.question,
                answer=answer_letter or result["answer"][:50],
                answer_raw=result["answer"],
                context_used=result["context_used"],
                best_score=result["best_score"],
                keywords=result.get("keywords", ""),
                sources=sources_json
            )
            db.add(history_entry)
            db.commit()

    return {
        "session_id": session_id,
        "answer": answer_letter if answer_letter else "",
        "answer_raw": result["answer"],
        "context_used": result["context_used"],
        "best_score": result["best_score"],
        "keywords": result.get("keywords", ""),
        "has_options": result.get("has_options", False),
        "sources": [
            {
                "book": r["metadata"].get("book"),
                "section": r["metadata"].get(
                    next((k for k in sorted(r["metadata"].keys())
                          if k.startswith("level_")), ""), ""),
                "node_id": r["metadata"].get("node_id"),
                "score": r["score"]
            }
            for r in result["retrieved"]
        ]
    }

@app.post("/explain")
async def explain(
    req: ExplainRequest,
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db)
):
    session = sessions.get(req.session_id)
    if not session:
        return {"error": "Session not found"}
    
     # LOG 1: what chunks are in session
    print("=== /explain DEBUG ===")
    print(f"Session retrieved count: {len(session['retrieved'])}")
    for i, r in enumerate(session["retrieved"]):
        meta = r["metadata"]
        level_key = next((k for k in sorted(meta.keys()) if k.startswith("level_")), None)
        level_val = meta.get(level_key, "") if level_key else "NONE"
        print(f"  Chunk {i+1}: score={r['score']:.4f} book={meta.get('book')} level={level_val}")
    
    print(f"Context used: {session['context_used']}")
    print(f"min_score filter: 0.80")
    
    # LOG 2: what chunks pass the filter
    relevant = [r for r in session["retrieved"] if r["score"] >= 0.80]
    print(f"Chunks passing min_score 0.80: {len(relevant)}")
    
    if not relevant:
        print("  WARNING: no chunks pass filter — miner will use retrieved[0] fallback")
    print("SESSION RETRIEVED[0] METADATA:", session["retrieved"][0]["metadata"])
    print("SESSION RETRIEVED[0] SCORE:", session["retrieved"][0]["score"])    
    mined = miner.mine(
        session["question"],
        session["options"],
        session["answer_letter"] or session["answer"],
        session["retrieved"],
        context_used=session["context_used"],
        min_score=0.80,  # ← give miner all 5, let it pick relevant ones
        parent_summaries=session.get("parent_summaries", [])
    )

    exported = exporter.export_json(mined, session["answer_letter"] or session["answer"])
    mermaid_str = to_mermaid(
        mined,
        session["answer_letter"] or session["answer"],
        session["question"]
    )

    # Save mermaid to history if authenticated
    if credentials:
        payload = decode_token(credentials.credentials)
        if payload:
            entry = db.query(AskHistory).filter(
                AskHistory.user_id == int(payload["sub"]),
                AskHistory.question == session["question"]
            ).order_by(AskHistory.created_at.desc()).first()
            if entry:
                entry.mermaid_graph = mermaid_str
                db.commit()

    return {
        "argdown": exported["argdown"],
        "mermaid": mermaid_str,
        "nodes": exported["nodes"],
        "edges": exported["edges"],
        "from_internal_knowledge": mined.get("from_internal_knowledge", False),
        "answer_raw": session["answer"]
    }

class ReExplainRequest(BaseModel):
    question: str
    answer_letter: str
    context_used: bool

@app.post("/explain_from_history")
async def explain_from_history(req: ReExplainRequest):
    BGE_PREFIX = "Represent this sentence for searching relevant passages: "
    question_query = BGE_PREFIX + req.question[:300]
    
    retrieved = retriever.retrieve(question_query)
    parent_summaries = parent_expander.expand(retrieved, min_score=0.80)

    mined = miner.mine(
        question=req.question,
        options={},
        answer_letter=req.answer_letter,
        retrieved=retrieved,
        context_used=req.context_used,
        min_score=0.80,
        parent_summaries=parent_summaries
    )

    mermaid_str = to_mermaid(mined, req.answer_letter, req.question)

    return {
        "mermaid": mermaid_str,
        "from_internal_knowledge": mined.get("from_internal_knowledge", False)
    }

# ── Auth endpoints ────────────────────────────────────────────────────────────────────

class RegisterRequest(BaseModel):
    username: str
    password: str

class LoginRequest(BaseModel):
    username: str
    password: str

@app.post("/auth/register")
async def register(req: RegisterRequest, db: Session = Depends(get_db)):
    if len(req.username) < 3:
        raise HTTPException(status_code=400, detail="Username must be at least 3 characters")
    if len(req.password) < 6:
        raise HTTPException(status_code=400, detail="Password must be at least 6 characters")
    existing = get_user_by_username(db, req.username)
    if existing:
        raise HTTPException(status_code=400, detail="Username already taken")
    user = create_user(db, req.username, req.password)
    token = create_token(user.id, user.username)
    return {"token": token, "username": user.username}

@app.post("/auth/login")
async def login(req: LoginRequest, db: Session = Depends(get_db)):
    user = authenticate_user(db, req.username, req.password)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid username or password")
    token = create_token(user.id, user.username)
    return {"token": token, "username": user.username}

@app.get("/auth/me")
async def me(credentials: HTTPAuthorizationCredentials = Depends(security),
             db: Session = Depends(get_db)):
    if not credentials:
        raise HTTPException(status_code=401, detail="Not authenticated")
    payload = decode_token(credentials.credentials)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid token")
    from database import User
    user = db.query(User).filter(User.id == int(payload["sub"])).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return {"username": user.username, "id": user.id}

@app.get("/history/ask")
async def get_ask_history(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db)
):
    if not credentials:
        raise HTTPException(status_code=401, detail="Not authenticated")
    payload = decode_token(credentials.credentials)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid token")
    
    history = db.query(AskHistory).filter(
        AskHistory.user_id == int(payload["sub"])
    ).order_by(AskHistory.created_at.desc()).limit(50).all()
    
    return {"history": [
        {
            "id": h.id,
            "question": h.question[:80] + "..." if len(h.question) > 80 else h.question,
            "question_full": h.question,
            "answer": h.answer,
            "answer_raw": h.answer_raw,
            "context_used": h.context_used,
            "best_score": h.best_score,
            "keywords": h.keywords,
            "sources": json.loads(h.sources) if h.sources else [],
            "mermaid_graph": h.mermaid_graph,
            "created_at": h.created_at.isoformat()
        } for h in history
    ]}

@app.get("/history/test")
async def get_test_history(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db)
):
    if not credentials:
        raise HTTPException(status_code=401, detail="Not authenticated")
    payload = decode_token(credentials.credentials)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid token")
    
    history = db.query(TestHistory).filter(
        TestHistory.user_id == int(payload["sub"])
    ).order_by(TestHistory.created_at.desc()).limit(20).all()
    
    return {"history": [
        {
            "id": h.id,
            "total": h.total,
            "correct": h.correct,
            "accuracy": h.accuracy,
            "created_at": h.created_at.isoformat()
        } for h in history
    ]}

@app.delete("/history/ask/{history_id}")
async def delete_ask_history(
    history_id: int,
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db)
):
    if not credentials:
        raise HTTPException(status_code=401, detail="Not authenticated")
    payload = decode_token(credentials.credentials)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid token")
    
    entry = db.query(AskHistory).filter(
        AskHistory.id == history_id,
        AskHistory.user_id == int(payload["sub"])
    ).first()
    
    if not entry:
        raise HTTPException(status_code=404, detail="Not found")
    
    db.delete(entry)
    db.commit()
    return {"deleted": history_id}

# ── Static ────────────────────────────────────────────────────────────────────

app.mount("/static", StaticFiles(
    directory=Path(__file__).parent / "static"), name="static")

@app.get("/")
async def root():
    return FileResponse(Path(__file__).parent / "static" / "index.html")