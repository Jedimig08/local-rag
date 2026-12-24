import io
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import config
import main


class RetrievalTests(unittest.TestCase):

    def test_retrieve_uses_configured_model_and_top_k(self):
        query_results = {
            "ids": [["chunk-1"]],
            "documents": [["note"]],
            "distances": [[0.25]],
            "metadatas": [[{
                "filename": "notes.md",
                "path": str(Path.home() / "Documents" / "notes.md"),
                "chunk_index": 12,
            }]],
        }

        with mock.patch.object(
            main.ollama,
            "embed",
            return_value={"embeddings": [[0.1, 0.2]]},
        ) as embed, mock.patch.object(
            main.collection,
            "query",
            return_value=query_results,
        ) as query:
            retrieved = main.retrieve("question")

        embed.assert_called_once_with(
            model=config.EMBEDDING_MODEL,
            input="question",
        )
        query.assert_called_once_with(
            query_embeddings=[[0.1, 0.2]],
            n_results=config.TOP_K,
            include=["documents", "distances", "metadatas"],
        )
        self.assertEqual(retrieved, [{
            "chunk_id": "chunk-1",
            "text": "note",
            "filename": "notes.md",
            "path": str(Path.home() / "Documents" / "notes.md"),
            "chunk_index": 12,
            "similarity": 0.75,
        }])

    def test_build_context_assigns_stable_source_references(self):
        sources = [{
            "chunk_id": "chunk-1",
            "text": "A useful note.",
            "filename": "notes.md",
            "path": str(
                Path.home()
                / "Documents"
                / "project-a"
                / "notes.md"
            ),
            "chunk_index": 12,
            "similarity": 0.75,
        }]

        context = main.build_context(sources)

        self.assertEqual(
            context,
            "[S1] Documents/project-a/notes.md, chunk 12\n"
            "A useful note.",
        )


class ChatTests(unittest.TestCase):

    def test_chat_uses_configured_model_and_limits(self):
        with mock.patch(
            "builtins.input",
            return_value="question",
        ), mock.patch.object(
            main,
            "retrieve",
            return_value=[{
                "chunk_id": "chunk-1",
                "text": "note",
                "filename": "notes.md",
                "path": str(Path.home() / "Documents" / "notes.md"),
                "chunk_index": 12,
                "similarity": 0.75,
            }],
        ), mock.patch.object(
            main.ollama,
            "chat",
            return_value=[],
        ) as chat, redirect_stdout(io.StringIO()):
            main.main()

        chat.assert_called_once()
        call = chat.call_args.kwargs
        self.assertEqual(call["model"], config.CHAT_MODEL)
        self.assertEqual(call["options"], {
            "num_ctx": config.CONTEXT_TOKEN_BUDGET,
            "num_predict": config.MAX_ANSWER_TOKENS,
        })
        system_prompt = call["messages"][0]["content"]
        self.assertIn(
            "[S1] Documents/notes.md, chunk 12",
            system_prompt,
        )
        self.assertIn("Cite claims using [S1]", system_prompt)


if __name__ == "__main__":
    unittest.main()
