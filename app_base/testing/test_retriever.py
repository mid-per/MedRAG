from pipeline.index_loader import load_index
from pipeline.retriever import Retriever

index, chunks = load_index()
retriever = Retriever(index, chunks, device="cpu")

results = retriever.retrieve("What is anatomy?")
for r in results:
    print(r)
