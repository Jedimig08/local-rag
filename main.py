import ollama
from pathlib import Path

from config import (
    CHAT_MODEL,
    CONTEXT_TOKEN_BUDGET,
    EMBEDDING_MODEL,
    MAX_ANSWER_TOKENS,
    TOP_K,
)
from database import collection


def cosine_similarity(a, b):
  dot_product = sum([x * y for x, y in zip(a, b)])
  norm_a = sum([x ** 2 for x in a]) ** 0.5
  norm_b = sum([x ** 2 for x in b]) ** 0.5
  return dot_product / (norm_a * norm_b)

def retrieve(query, top_n=None):
    if top_n is None:
        top_n = TOP_K

    # Generate embedding for the user's question
    query_embedding = ollama.embed(
        model=EMBEDDING_MODEL,
        input=query
    )['embeddings'][0]

    # Search ChromaDB
    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=top_n,
        include=["documents", "distances", "metadatas"],
    )

    retrieved_chunks = []

    for chunk_id, chunk, distance, metadata in zip(
        results['ids'][0],
        results['documents'][0],
        results['distances'][0],
        results['metadatas'][0],
    ):
        similarity = 1 - distance

        retrieved_chunks.append({
            "chunk_id": chunk_id,
            "text": chunk,
            "filename": metadata["filename"],
            "path": metadata["path"],
            "chunk_index": metadata["chunk_index"],
            "similarity": similarity,
        })

    return retrieved_chunks


def source_path(path):
    source = Path(path)

    try:
        return str(source.relative_to(Path.home()))
    except ValueError:
        return str(source)


def source_reference(source, source_number):
    return (
        f"[S{source_number}] "
        f"{source_path(source['path'])}, "
        f"chunk {source['chunk_index']}"
    )


def build_context(retrieved_chunks):
    return "\n\n".join(
        f"{source_reference(source, index)}\n{source['text']}"
        for index, source in enumerate(retrieved_chunks, start=1)
    )


# Chatbot
def main():
    input_query = input('Ask me a question: ')
    retrieved_knowledge = retrieve(input_query)

    print('Retrieved knowledge:')
    for index, source in enumerate(retrieved_knowledge, start=1):
        print(
            f' - (similarity: {source["similarity"]:.2f}) '
            f'{source_reference(source, index)}'
        )

    context = build_context(retrieved_knowledge)

    instruction_prompt = f'''You are a helpful chatbot.
    Use only the following pieces of context to answer the question.
    Cite claims using [S1], [S2], etc. Do not make up any new information:
    {context}
    '''
    # print(instruction_prompt)

    stream = ollama.chat(
        model=CHAT_MODEL,
        messages=[
            {'role': 'system', 'content': instruction_prompt},
            {'role': 'user', 'content': input_query},
        ],
        stream=True,
        options={
            'num_ctx': CONTEXT_TOKEN_BUDGET,
            'num_predict': MAX_ANSWER_TOKENS,
        },
    )

    # print the response from the chatbot in real-time
    print('Chatbot response:')
    for chunk in stream:
        print(chunk['message']['content'], end='', flush=True)

if __name__ == "__main__":
    main()