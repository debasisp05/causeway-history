"""Causeway: a connected history tutor built on Relate and a Neo4j ontology."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STORE = ROOT / "data" / "history.rl"
ONTOLOGY = ROOT / "ontology" / "causeway.yaml"
SEED = ROOT / "data" / "seed"
__version__ = "0.1.0"
