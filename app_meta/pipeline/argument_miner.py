import json
import re


class ArgumentMiner:
    def __init__(self, llm):
        self.llm = llm
    
    def mine(self, question: str, options: dict, answer_letter: str,
        retrieved: list, context_used: bool, min_score: float = 0.80,
        parent_summaries: list = None) -> dict:

        if parent_summaries is None:
            parent_summaries = []

        options_text = ""
        if options:
            options_text = "\n".join([f"{k}. {v}" for k, v in options.items()])

        options_section = f"Options:\n{options_text}" if options_text else ""

        if not context_used:
            prompt = f"""Given a medical question and its correct answer, extract key clinical findings and explain the reasoning.

Question: {question[:400]}
{options_section}
Correct answer: {answer_letter}

Return ONLY valid JSON:
{{
  "conclusion": "specific one sentence explaining exactly why {answer_letter} is correct",
  "question_facts": [
    "key clinical finding 1 from the question",
    "key clinical finding 2 from the question",
    "key clinical finding 3 from the question"
  ],
  "internal_knowledge": [
    "specific medical fact that connects question findings to the answer",
    "another specific medical fact supporting the answer"
  ]
}}

question_facts: specific findings from the question text (2-4 items).
internal_knowledge: medical reasoning connecting those findings to the answer.

JSON:"""

            response = self.llm.generate(prompt)
            print(f"MINER RAW (no context): {response[:300]}")

            try:
                clean_text = re.sub(r'```json|```', '', response).strip()
                match = re.search(r'\{.*\}', clean_text, re.DOTALL)
                if match:
                    result = json.loads(match.group())
                    result["premises"] = []
                    result["from_internal_knowledge"] = True
                    return result
            except Exception as e:
                print(f"Miner parse error: {e}")

            return {
                "conclusion": f"Answer {answer_letter} based on internal medical knowledge.",
                "question_facts": [],
                "premises": [],
                "internal_knowledge": ["Medical reasoning from trained knowledge."],
                "from_internal_knowledge": True
            }

        # Only chunks that passed confidence threshold
        relevant = [r for r in retrieved if r["score"] >= min_score]
        if not relevant:
            relevant = [retrieved[0]]

        sources_text = ""
        for i, r in enumerate(relevant):
            meta = r["metadata"]
            book = meta.get("book", "Unknown")
            level_key = next((k for k in sorted(meta.keys())
                            if k.startswith("level_")), None)
            level_val = meta.get(level_key, "") if level_key else ""
            source_label = f"{book} > {level_val}" if level_val else book
            sources_text += f"\n[Chunk {i+1} — {source_label}]\n{r['text'][:2000]}\n"

        if parent_summaries:
            for ps in parent_summaries:
                title = ps.get("title", "")
                source_label = f"{ps['book']} > {title}" if title else ps['book']
                sources_text += f"\n[Parent Section — {source_label} node:{ps['node_id']}]\n{ps['summary']}\n"

        prompt = f"""Given a medical question and its correct answer, extract key clinical findings and explain reasoning using the sources.

Question: {question[:400]}
Correct answer: {answer_letter}

Retrieved sources:
{sources_text}

Return ONLY valid JSON:
{{
  "conclusion": "specific one sentence explaining exactly why {answer_letter} is correct",
  "question_facts": [
    "key clinical finding 1 from the question text",
    "key clinical finding 2 from the question text",
    "key clinical finding 3 from the question text"
  ],
  "premises": [
    {{
      "chunk": 1,
      "source": "BookName > Section",
      "statement": "specific medical fact from this chunk that DIRECTLY supports answer {answer_letter}",
      "links_to_fact_index": 1
    }}
  ],
  "internal_knowledge": [
    "additional medical reasoning not covered by sources"
  ]
}}

CRITICAL RULES:
- question_facts: extract 2-4 specific clinical findings from the question (numbered starting at 1)
- premises: ONLY include chunks that DIRECTLY support answer {answer_letter} — skip irrelevant chunks entirely
- links_to_fact_index: the 1-based index of the question_fact this premise most directly connects to
- internal_knowledge: add reasoning that bridges question findings to the answer if sources are insufficient

JSON:"""

        response = self.llm.generate(prompt)
        #print(f"MINER RAW: {response[:300]}")

        try:
            clean_text = re.sub(r'```json|```', '', response).strip()
            match = re.search(r'\{.*\}', clean_text, re.DOTALL)
            if match:
                result = json.loads(match.group())
                result["from_internal_knowledge"] = False
                return result
        except Exception as e:
            print(f"ArgumentMiner parse error: {e}")

        return {
            "conclusion": f"Answer {answer_letter} is supported by retrieved medical literature.",
            "question_facts": [],
            "premises": [
                {
                    "chunk": 1,
                    "source": relevant[0]["metadata"].get("book", "Unknown"),
                    "statement": relevant[0]["text"][:200],
                    "links_to_fact_index": 1
                }
            ],
            "internal_knowledge": [],
            "from_internal_knowledge": False
        }