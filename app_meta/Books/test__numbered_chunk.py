import pickle
import json

with open("index_meta/medqa_chunks.pkl","rb") as f:
    chunks = pickle.load(f)

print(json.dumps(chunks[10], indent=2, ensure_ascii=False))