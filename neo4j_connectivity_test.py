from neo4j import GraphDatabase
from dotenv import load_dotenv
from pathlib import Path
import os

# Load .env from project root / same folder as this file
env_path = Path(__file__).resolve().parent / ".env"
print("Loading env from:", env_path)
print(".env exists:", env_path.exists())

load_dotenv(dotenv_path=env_path, override=True)

NEO4J_URI = os.getenv("NEO4J_URI", "").strip()
NEO4J_USER = os.getenv("NEO4J_USER", "").strip()
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD", "").strip()
NEO4J_DATABASE = os.getenv("NEO4J_DATABASE", "neo4j").strip()

print("NEO4J_URI:", repr(NEO4J_URI))
print("NEO4J_USER:", repr(NEO4J_USER))
print("NEO4J_DATABASE:", repr(NEO4J_DATABASE))

if not NEO4J_URI:
    raise ValueError("NEO4J_URI is empty. Your .env is not loaded or NEO4J_URI is missing.")

if not NEO4J_USER:
    raise ValueError("NEO4J_USER is empty.")

if not NEO4J_PASSWORD:
    raise ValueError("NEO4J_PASSWORD is empty.")

driver = GraphDatabase.driver(
    NEO4J_URI,
    auth=(NEO4J_USER, NEO4J_PASSWORD)
)

with driver.session(database=NEO4J_DATABASE) as session:
    result = session.run("RETURN 'Neo4j connected successfully' AS message")
    print(result.single()["message"])

driver.close()