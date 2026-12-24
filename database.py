import chromadb
from config import COLLECTION_NAME, DB_PATH

# Connect to persistent database
client = chromadb.PersistentClient(
    path=str(DB_PATH)
)

# Create or retrieve our collection
collection = client.get_or_create_collection(
    name=COLLECTION_NAME,
    metadata={"hnsw:space": "cosine"}
)

print("Connected to ChromaDB!")
print(f"Stored chunks: {collection.count()}")
print(f"Database location: {DB_PATH}")
