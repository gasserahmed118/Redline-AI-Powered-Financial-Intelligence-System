from app.config import get_settings
class EmbeddingService:
    def __init__(self):
        self.model=None
        if get_settings().embeddings_enabled:
            try:
                from fastembed import TextEmbedding
                self.model=TextEmbedding(model_name="BAAI/bge-small-en-v1.5")
            except Exception:
                self.model=None
    def embed(self, texts:list[str])->list[list[float]|None]:
        if not self.model: return [None for _ in texts]
        return [list(v) for v in self.model.embed(texts)]
