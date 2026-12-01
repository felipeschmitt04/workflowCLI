"""Local embedding backend, loaded only when requested by the user."""
from math import isfinite, sqrt
import os
from pathlib import Path

MODEL_NAME = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
MODEL_KEY = "onnx-q:paraphrase-multilingual-MiniLM-L12-v2:v1"
DIMENSIONS = 384


def model_cache() -> Path:
    default = Path.home() / ".cache"
    base = Path(os.getenv("XDG_CACHE_HOME") or default)
    if not base.is_absolute():
        base = default
    return base / "workflowcli" / "embeddings"


class LocalEmbeddings:
    """CPU inference; downloads are opt-in and never occur during normal CRUD."""
    model_key = MODEL_KEY
    dimensions = DIMENSIONS

    def __init__(self, cache_dir: Path | None = None, *, allow_download: bool = False) -> None:
        self.cache_dir = cache_dir or model_cache()
        self.allow_download = allow_download
        self._model = None

    def encode(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        if any(not isinstance(text, str) or not text.strip() for text in texts):
            raise ValueError("Informe textos não vazios para gerar embeddings.")
        try:
            from fastembed import TextEmbedding
        except ImportError as exc:
            raise RuntimeError("Sincronize as dependências da aplicação com: uv sync") from exc
        if self._model is None:
            try:
                self._model = TextEmbedding(
                    model_name=MODEL_NAME, cache_dir=str(self.cache_dir), cuda=False,
                    providers=["CPUExecutionProvider"], threads=min(4, os.cpu_count() or 1),
                    local_files_only=not self.allow_download,
                )
            except Exception as exc:
                message = "Não foi possível preparar o modelo. Verifique a conexão e o espaço disponível."
                if not self.allow_download:
                    message = "O modelo local não está disponível. Prepare-o com internet usando workflowcli embeddings-prepare."
                raise RuntimeError(message) from exc
        try:
            vectors = [[float(value) for value in vector] for vector in self._model.embed(texts, batch_size=16)]
        except Exception as exc:
            raise RuntimeError("Não foi possível gerar os embeddings locais.") from exc
        if len(vectors) != len(texts):
            raise RuntimeError("O modelo retornou uma quantidade inesperada de vetores.")
        normalized = []
        for vector in vectors:
            if len(vector) != DIMENSIONS or not all(isfinite(value) for value in vector):
                raise RuntimeError("O modelo retornou um vetor inválido.")
            length = sqrt(sum(value * value for value in vector))
            if length == 0:
                raise RuntimeError("O modelo retornou um vetor vazio.")
            normalized.append([value / length for value in vector])
        return normalized


def prepare_embeddings(*, offline: bool = False) -> None:
    model = LocalEmbeddings(allow_download=not offline)
    print("Carregando modelo local de embeddings…", flush=True)
    vectors = model.encode([
        "Implementar autenticação e login dos usuários.",
        "Criar acesso ao sistema com usuário e senha.",
        "Alterar as cores e a animação da interface.",
    ])
    related = sum(a * b for a, b in zip(vectors[0], vectors[1]))
    different = sum(a * b for a, b in zip(vectors[0], vectors[2]))
    print(f"Modelo: {MODEL_NAME}")
    print(f"Dimensões: {DIMENSIONS} · execução local na CPU")
    print(f"Cosseno entre exemplos relacionados: {related:.4f}")
    print(f"Cosseno entre exemplos distintos: {different:.4f}")
    print(f"Cache: {model.cache_dir}")
