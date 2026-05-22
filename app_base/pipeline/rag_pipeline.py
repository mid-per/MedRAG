
class RAGPipeline:
    def __init__(self, retriever, llm, min_length=150, min_score=0.5):
        self.retriever = retriever
        self.llm = llm
        self.min_length = min_length
        self.min_score = min_score

    def run(self, question, options):
        options_text = "\n".join([f"{k}. {v}" for k, v in options.items()])
        query = f"{question}\n\nOptions:\n{options_text}"

        retrieved = self.retriever.retrieve(query, k=5)

        context = "\n\n---\n\n".join([
            f"[Source {i+1}: {r['metadata'].get('book', 'Unknown')}]\n{r['text']}"
            for i, r in enumerate(retrieved)
        ])

        prompt = f"""You are answering a USMLE medical board exam question.

        Use the provided textbook context to help answer the question.

        Context:
        {context}

        Question:
        {query}

        Instructions:
        - Identify the key medical concept being tested
        - Use the context to determine the correct answer
        - Your final line must be ONLY a single letter: A, B, C, D, or E

        Answer:"""

        answer = self.llm.generate(prompt)
        return {
            "answer": answer,
            "retrieved": retrieved,
        }