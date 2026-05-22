import os

def chunk_textbook(book_name, text):
    raw_blocks = text.split("\n\n")

    chunks = []
    chunk_id = 0

    for block in raw_blocks:
        block = block.strip()
        if not block:
            continue

        chunk = {
            "text": block,
            "metadata": {
                "book": book_name,
                "chunk_id": f"{book_name}_{chunk_id:06d}"
            }
        }

        chunks.append(chunk)
        chunk_id += 1

    return chunks


if __name__ == "__main__":

    file_path = "data/MedQA_data_clean/textbooks/en/Anatomy_Gray.txt"
    book_name = os.path.splitext(os.path.basename(file_path))[0]

    with open(file_path, "r", encoding="utf-8") as f:
        text = f.read()

    chunks = chunk_textbook(book_name, text)

    print(f"Total chunks: {len(chunks)}")

    short_chunks = [c["text"] for c in chunks if len(c["text"]) < 80]

    output_file = f"{book_name}_short_chunks.txt"

    with open(output_file, "w", encoding="utf-8") as f:
        for line in short_chunks:
            f.write(line.strip() + "\n")

    print(f"Saved {len(short_chunks)} short chunks to {output_file}")
