import pickle
import os

# Build path relative to this file
BASE_DIR = os.path.dirname(__file__)
CHUNKS_PATH = os.path.join(BASE_DIR, "..", "index", "medqa_chunks.pkl")


def main():
    with open(CHUNKS_PATH, "rb") as f:
        chunks = pickle.load(f)

    print(f"\nTotal chunks: {len(chunks)}")
    print("=" * 60)

    for i, chunk in enumerate(chunks[:10]):
        print(f"\nChunk #{i}")
        print("-" * 50)

        if isinstance(chunk, dict):
            print(chunk.get("text", "")[:800])

            if "metadata" in chunk:
                print("\nMetadata:", chunk["metadata"])
        else:
            print(chunk[:800])


if __name__ == "__main__":
    main()