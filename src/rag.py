import json
import re

from snowflake.core import Root

from prompts import ANSWER_MODEL, build_prompt

DATABASE = "DOCQA_DB"
SCHEMA = "RAG"
SEARCH_SERVICE = "DOCS_SEARCH"
RESULT_COLUMNS = ["chunk_text", "doc_title", "file_name", "page_number"]
NOT_FOUND = "I could not find this in your documents."


def search(conn, question, file_name=None, limit=5):
    service = (
        Root(conn)
        .databases[DATABASE]
        .schemas[SCHEMA]
        .cortex_search_services[SEARCH_SERVICE]
    )
    options = {"query": question, "columns": RESULT_COLUMNS, "limit": limit}
    if file_name:
        options["filter"] = {"@eq": {"file_name": file_name}}
    return service.search(**options).results


def cited_sources(text, chunks):
    """Return (number, chunk) pairs for the sources the answer actually cites."""
    numbers = sorted({int(n) for n in re.findall(r"\[(\d+)\]", text)})
    return [(n, chunks[n - 1]) for n in numbers if 1 <= n <= len(chunks)]


def complete(conn, model, prompt):
    # temperature 0 keeps output factual and repeatable
    row = conn.cursor().execute(
        """
        SELECT AI_COMPLETE(
            model => %s,
            prompt => %s,
            model_parameters => {'temperature': 0, 'max_tokens': 2000}
        )
        """,
        (model, prompt),
    ).fetchone()
    text = row[0]
    # With model_parameters, AI_COMPLETE returns a JSON-encoded string
    return json.loads(text) if text.startswith('"') else text


def answer(conn, question, file_name=None):
    chunks = search(conn, question, file_name)
    if not chunks:
        return NOT_FOUND, []
    text = complete(conn, ANSWER_MODEL, build_prompt(question, chunks))
    return text, cited_sources(text, chunks)
