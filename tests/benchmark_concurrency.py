import time

import ollama
from tqdm import tqdm


BATCH = ["benchmark text " * 100] * 32


def embed(model):
    return ollama.embed(model=model, input=BATCH)


def get_embedding_models():
    embedding_models = []

    for model in ollama.list().models:
        details = ollama.show(model.model)
        if "embedding" in details.capabilities:
            embedding_models.append(model)

    return embedding_models


def select_embedding_model():
    models = get_embedding_models()

    if not models:
        raise RuntimeError("No embedding models are installed")

    print("Available embedding models:")
    for index, model in enumerate(models, start=1):
        print(f"{index}. {model.model}")

    while True:
        choice = input("Select an embedding model: ").strip()

        if choice.isdecimal():
            index = int(choice)
            if 1 <= index <= len(models):
                return models[index - 1].model

        print("Invalid selection. Enter a number from the list.")


def measure(model):
    times = []

    for run in range(3):
        start = time.perf_counter()

        with tqdm(
            total=4,
            desc=f"Embedding run {run + 1}/3",
            unit="call",
        ) as progress:
            for _ in range(4):
                embed(model)
                progress.update(1)

        times.append(time.perf_counter() - start)

    return min(times)


def main():
    model = select_embedding_model()

    with tqdm(total=1, desc="Warmup", unit="call") as progress:
        embed(model)
        progress.update(1)

    elapsed = measure(model)
    print(f"Embedding:  {elapsed:.2f} seconds")


if __name__ == "__main__":
    main()
