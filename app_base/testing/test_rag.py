from pipeline.index_loader import load_index
from pipeline.retriever import Retriever
from pipeline.llm import LLM
from pipeline.rag_pipeline import RAGPipeline

index, chunks = load_index()
retriever = Retriever(index, chunks, device="cpu")
llm = LLM(model="mistral")

pipeline = RAGPipeline(retriever, llm, 5, 5)

result = pipeline.run("What is anatomy?")
print(result["answer"])
