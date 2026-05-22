class RAGPipeline:
    def __init__(self, retriever, llm, query_builder, min_score=0.80):
        self.retriever = retriever
        self.llm = llm
        self.query_builder = query_builder
        self.min_score = min_score

    def _build_context(self, retrieved: list) -> str:
        blocks = []
        for i, r in enumerate(retrieved):
            meta = r["metadata"]
            source_parts = [meta.get("book", "Unknown")]
            for key in sorted(meta.keys()):
                if key.startswith("level_"):
                    source_parts.append(meta[key])
            source = " > ".join(source_parts)
            blocks.append(f"[Source {i+1}: {source}]\n{r['text']}")
        return "\n\n---\n\n".join(blocks)

    def run(self, question: str, options: dict = None) -> dict:
        has_options = bool(options and len(options) >= 2)

        # Step 1 — extract medical keywords via LLM
        keywords = self.query_builder.extract_medical_keywords(
            question, options if has_options else None, self.llm
        )

        # Step 2 — build retrieval queries
        question_query = self.query_builder.BGE_PREFIX + keywords

        if has_options:
            parsed = self.query_builder.parse_medqa(question, options)
            choices_query = self.query_builder.build_choices_query(parsed)
        else:
            choices_query = None

        # Step 3 — retrieve
        retrieved = self.retriever.retrieve(question_query, choices_query)

        # Step 4 — confidence gate
        best_score = max(r["score"] for r in retrieved) if retrieved else 0
        use_context = best_score >= self.min_score

        # Step 5 — build LLM prompt
        llm_query = self.query_builder.build_llm_prompt_query(question, options if has_options else None)
        llm_query = self.query_builder.build_llm_prompt_query(question, options)


        if use_context:
            context = self._build_context(retrieved)
            if has_options:
                prompt = f"""You are answering a USMLE medical board exam question.

                Use the provided textbook context to help answer the question.

                Context:
                {context}

                Question:
                {llm_query}

                Instructions:
                - Identify the key medical concept being tested
                - Use the context to determine the correct answer
                - Your final line must be ONLY a single letter: A, B, C, D, or E

                Answer:"""
            else:
                prompt = f"""You are a medical expert answering a question.

                Use the provided textbook context to help answer.

                Context:
                {context}

                Question:
                {llm_query}

                Instructions:
                - Provide a clear, accurate, concise answer
                - Do not include phrases like "Key Medical Concept" or "Answer:"
                - Just answer directly

                Answer:"""
        else:
            if has_options:
                prompt = f"""You are answering a USMLE medical board exam question.

            Question:
            {llm_query}

            Instructions:
            - Identify the key medical concept being tested
            - Your final line must be ONLY a single letter: A, B, C, D, or E

            Answer:"""
            else:
                prompt = f"""You are a medical expert answering a question.

            Question:
            {llm_query}

            Instructions:
            - Provide a clear, accurate, concise answer
            - Do not include phrases like "Key Medical Concept" or "Answer:"
            - Just answer directly

            Answer:"""

        answer = self.llm.generate(prompt)

        return {
            "answer": answer,
            "retrieved": retrieved,
            "context_used": use_context,
            "best_score": best_score,
            "keywords": keywords,
            "has_options": has_options
        }