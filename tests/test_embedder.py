from unittest.mock import MagicMock, patch

import pytest

from codescope.indexer.embedder import generate_embeddings
from codescope.config import Config


class TestEmbedder:
    def test_returns_embeddings_for_each_text(self):
        texts = ["function foo() {}", "function bar() {}"]
        mock_client = MagicMock()
        mock_embedding = MagicMock()
        mock_embedding.embedding = [0.1] * 1536
        mock_client.embeddings.create.return_value = MagicMock(data=[mock_embedding, mock_embedding])

        config = Config()
        result = generate_embeddings(texts, config, client=mock_client)
        assert len(result) == 2
        assert len(result[0]) == 1536

    def test_batches_large_inputs(self):
        texts = [f"text {i}" for i in range(250)]
        mock_client = MagicMock()

        def mock_create(**kwargs):
            batch = kwargs["input"]
            mock_embs = [MagicMock(embedding=[0.1] * 1536) for _ in batch]
            return MagicMock(data=mock_embs)

        mock_client.embeddings.create.side_effect = mock_create
        config = Config(embedding_batch_size=100)
        result = generate_embeddings(texts, config, client=mock_client)
        assert len(result) == 250
        assert mock_client.embeddings.create.call_count == 3

    def test_empty_input_returns_empty(self):
        config = Config()
        result = generate_embeddings([], config, client=MagicMock())
        assert result == []
