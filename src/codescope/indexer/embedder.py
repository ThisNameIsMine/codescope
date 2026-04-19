from openai import OpenAI

from codescope.config import Config


_MAX_CHARS = 25000  # ~6K tokens, safe under the 8192 token limit


def _truncate(text: str) -> str:
    text = text.strip()
    if not text:
        return " "  # OpenAI rejects empty strings
    if len(text) <= _MAX_CHARS:
        return text
    return text[:_MAX_CHARS]


def generate_embeddings(
    texts: list[str],
    config: Config,
    client: OpenAI | None = None,
) -> list[list[float]]:
    """Generate embeddings for a list of text chunks.

    Batches requests according to config.embedding_batch_size.
    """
    if not texts:
        return []

    if client is None:
        client = OpenAI()

    all_embeddings: list[list[float]] = []
    batch_size = config.embedding_batch_size

    for i in range(0, len(texts), batch_size):
        batch = [_truncate(t) for t in texts[i : i + batch_size]]
        response = client.embeddings.create(
            model=config.embedding_model,
            input=batch,
        )
        for item in response.data:
            all_embeddings.append(item.embedding)

    return all_embeddings
