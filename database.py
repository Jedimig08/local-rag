import chromadb
from pathlib import Path

# Database location
PROJECT_DIR = Path(__file__).resolve().parent
DB_PATH = PROJECT_DIR / "chroma_db"

# Connect to persistent database
client = chromadb.PersistentClient(
    path=str(DB_PATH)
)

# Create or retrieve our collection
collection = client.get_or_create_collection(
    name="computer_files_minilm",
    metadata={"hnsw:space": "cosine"}
)

print("Connected to ChromaDB!")
print(f"Stored chunks: {collection.count()}")
print(f"Database location: {DB_PATH}")
