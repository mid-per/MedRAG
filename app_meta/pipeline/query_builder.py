import re


class QueryBuilder:

    BGE_PREFIX = "Represent this sentence for searching relevant passages: "

    def parse_medqa(self, question: str, options: dict) -> dict:
        """
        Split raw MedQA question into structured parts.
        Returns dict with vignette, stem, options.
        """
        # MedQA questions are typically one block of text
        # Last sentence is usually the actual question stem
        sentences = re.split(r'(?<=[.?])\s+', question.strip())

        if len(sentences) > 1:
            stem = sentences[-1]
            vignette = " ".join(sentences[:-1])
        else:
            stem = question
            vignette = ""

        return {
            "vignette": vignette,
            "stem": stem,
            "options": options
        }

    def build_question_query(self, parsed: dict) -> str:
        """
        Query for clinical scenario retrieval.
        Vignette + stem only — no options.
        """
        parts = []
        if parsed["vignette"]:
            parts.append(parsed["vignette"])
        parts.append(parsed["stem"])
        query = " ".join(parts)
        return self.BGE_PREFIX + query

    def build_choices_query(self, parsed: dict) -> str:
        options_text = ", ".join([
            f"{k}: {v}" for k, v in parsed["options"].items()
        ])
        query = f"Medical concepts: {options_text}"
        return self.BGE_PREFIX + query

    def build_llm_prompt_query(self, question: str, options: dict = None) -> str:
        if not options:
            return question
        options_text = "\n".join([f"{k}. {v}" for k, v in options.items()])
        return f"{question}\n\nOptions:\n{options_text}"
    
    def extract_medical_keywords(self, question: str, options: dict, llm) -> str:
        """Use LLM to extract key medical concepts for retrieval."""
        if options:
            options_text = "\n".join([f"{k}. {v}" for k, v in options.items()])
            prompt = f"""Extract the key medical concepts from this USMLE question for literature search.
Return ONLY a comma-separated list of medical terms. No explanation. No sentences.

Question: {question}

Options:
{options_text}

Medical concepts:"""
        else:
            prompt = f"""Extract the key medical concepts from this medical question for literature search.
Return ONLY a comma-separated list of medical terms. No explanation. No sentences.

Question: {question}

Medical concepts:"""

        response = llm.generate(prompt)
        # Clean up response — take first line only
        keywords = response.strip().split("\n")[0].strip()
        return keywords