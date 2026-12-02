import sys

from rag import answer
from snowflake_conn import get_connection


def main():
    if len(sys.argv) < 2:
        print('Usage: python src/ask.py "your question"')
        sys.exit(1)

    question = " ".join(sys.argv[1:])
    with get_connection() as conn:
        text, sources = answer(conn, question)

    print(text)
    if sources:
        print("\nSources:")
        for number, source in sources:
            print(f"[{number}] {source['doc_title']}, page {source['page_number']}")


if __name__ == "__main__":
    main()
