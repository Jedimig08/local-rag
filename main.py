import ollama
import chromadb
from pathlib import Path

# Models
EMBEDDING_MODEL = "all-minilm"
LANGUAGE_MODEL = "hf.co/bartowski/Llama-3.2-1B-Instruct-GGUF:latest"

# Database location
PROJECT_DIR = Path(__file__).resolve().parent
DB_PATH = PROJECT_DIR / "chroma_db"

# Connect to ChromaDB
client = chromadb.PersistentClient(
    path=str(DB_PATH)
)

collection = client.get_or_create_collection(
    name="computer_files_minilm",
    metadata={"hnsw:space": "cosine"}
)

def cosine_similarity(a, b):
  dot_product = sum([x * y for x, y in zip(a, b)])
  norm_a = sum([x ** 2 for x in a]) ** 0.5
  norm_b = sum([x ** 2 for x in b]) ** 0.5
  return dot_product / (norm_a * norm_b)

def retrieve(query, top_n=3):

    # Generate embedding for the user's question
    query_embedding = ollama.embed(
        model=EMBEDDING_MODEL,
        input=query
    )['embeddings'][0]

    # Search ChromaDB
    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=top_n,
        include=["documents", "distances", "metadatas"]
    )

    # Extract chunks and similarities
    retrieved_chunks = []

    for chunk, distance in zip(
        results['documents'][0],
        results['distances'][0]
    ):
        similarity = 1 - distance

        retrieved_chunks.append((chunk, similarity))

    return retrieved_chunks



# Chatbot
def main():
    input_query = input('Ask me a question: ')
    retrieved_knowledge = retrieve(input_query)

    print('Retrieved knowledge:')
    for chunk, similarity in retrieved_knowledge:
        print(f' - (similarity: {similarity:.2f}) {chunk}')

    context = '\n'.join(
        f' - {chunk}' for chunk, similarity in retrieved_knowledge
    )

    instruction_prompt = f'''You are a helpful chatbot.
    Use only the following pieces of context to answer the question. Don't make up any new information:
    {context}
    '''
    # print(instruction_prompt)

    stream = ollama.chat(
    model=LANGUAGE_MODEL,
    messages=[
        {'role': 'system', 'content': instruction_prompt},
        {'role': 'user', 'content': input_query},
    ],
    stream=True,
    )

    # print the response from the chatbot in real-time
    print('Chatbot response:')
    for chunk in stream:
        print(chunk['message']['content'], end='', flush=True)

if __name__ == "__main__":
    main()