from functools import lru_cache
import importlib
import sys

from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings

from app.config import settings

COLLECTION_NAME = "document_knowledge_base"


class FastEmbedEmbeddings(Embeddings):
  def __init__(self, model_name: str):
    try:
      importlib.import_module("mmh3")
    except ImportError as exc:
      # Smart App Control can block the unsigned mmh3 extension on Windows.
      # FastEmbed imports mmh3 while loading its sparse helpers, even when this
      # app uses only dense embeddings. Its required hash calls have a small
      # pure Python implementation for that environment.
      if "Application Control policy has blocked" not in str(exc):
        raise
      from app.rag import mmh3_compat

      sys.modules["mmh3"] = mmh3_compat

    try:
      importlib.import_module("py_rust_stemmers")
    except ImportError as exc:
      # The default BGE model is dense, but FastEmbed imports its sparse
      # helpers eagerly. Those helpers do not use a stemmer on this path.
      if "Application Control policy has blocked" not in str(exc):
        raise
      stemmers = type(sys)("py_rust_stemmers")

      class _PassThroughStemmer:
        def __init__(self, language: str = "english"):
          self.language = language

        def stem(self, word: str) -> str:
          return word

      stemmers.SnowballStemmer = _PassThroughStemmer
      sys.modules["py_rust_stemmers"] = stemmers

    from fastembed import TextEmbedding
    from fastembed.common.utils import define_cache_dir

    cache_dir = define_cache_dir()
    local_files_only = False
    try:
      model = TextEmbedding._get_model_description(model_name)
      hf_repo = model.sources.hf
      if hf_repo:
        repo_cache = cache_dir / f"models--{hf_repo.replace('/', '--')}"
        revision_file = repo_cache / "refs" / "main"
        if revision_file.is_file():
          snapshot_dir = repo_cache / "snapshots" / revision_file.read_text().strip()
          local_files_only = (snapshot_dir / model.model_file).is_file()
    except (AttributeError, OSError, ValueError):
      pass

    self._model = TextEmbedding(
      model_name=model_name,
      cache_dir=str(cache_dir),
      local_files_only=local_files_only,
    )

  def embed_documents(self, texts: list[str]) -> list[list[float]]:
    return [vec.tolist() for vec in self._model.embed(texts)]

  def embed_query(self, text: str) -> list[float]:
    return next(self._model.embed([text])).tolist()


@lru_cache(maxsize=1)
def get_embeddings() -> FastEmbedEmbeddings:
  return FastEmbedEmbeddings(model_name=settings.embedding_model)


def get_vectorstore() -> Chroma:
  return Chroma(
    collection_name=COLLECTION_NAME,
    embedding_function=get_embeddings(),
    persist_directory=settings.chroma_persist_dir,
  )


def add_documents(chunks: list[Document]) -> int:
  if not chunks:
    return 0
  store = get_vectorstore()
  store.add_documents(chunks)
  return len(chunks)


def search_documents(
  query: str,
  k: int | None = None,
  source: str | None = None,
) -> list[Document]:
  store = get_vectorstore()
  filter_by = {"source": source} if source else None
  return store.similarity_search(
    query,
    k=k or settings.top_k,
    filter=filter_by,
  )


def _chroma_collection():
  import chromadb

  client = chromadb.PersistentClient(path=settings.chroma_persist_dir)
  return client.get_or_create_collection(name=COLLECTION_NAME)


def count_indexed_chunks() -> int:
  try:
    return _chroma_collection().count()
  except Exception:
    return 0


def delete_document(source: str) -> int:
  """Delete chunks belonging to one source file."""
  try:
    collection = _chroma_collection()
    data = collection.get(where={"source": source})
    ids = data.get("ids") or []
    if ids:
      collection.delete(ids=ids)
    return len(ids)
  except Exception:
    return 0


def list_documents() -> dict[str, int]:
  try:
    data = _chroma_collection().get(include=["metadatas"])
  except Exception:
    return {}

  counts: dict[str, int] = {}
  for meta in data.get("metadatas") or []:
    if not meta:
      continue
    name = meta.get("source", "unknown")
    counts[name] = counts.get(name, 0) + 1
  return counts
