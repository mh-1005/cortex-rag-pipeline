import csv
from pathlib import Path

from prompts import JUDGE_MODEL, build_judge_prompt
from rag import NOT_FOUND, answer, complete
from snowflake_conn import PROJECT_ROOT, get_connection

QUESTIONS_FILE = PROJECT_ROOT / "eval" / "questions.csv"
RESULTS_FILE = PROJECT_ROOT / "eval" / "results.md"


def grade(conn, row, text, sources):
    """Return (retrieval_ok, answer_ok) for one question."""
    if not row["expected_document"]:
        refused = text.strip() == NOT_FOUND
        return refused, refused

    cited_files = {source["file_name"] for _, source in sources}
    retrieval_ok = row["expected_document"] in cited_files
    verdict = complete(conn, JUDGE_MODEL, build_judge_prompt(row["question"], row["expected_answer"], text))
    return retrieval_ok, verdict.strip().upper().startswith("YES")


def main():
    with open(QUESTIONS_FILE, newline="") as f:
        rows = list(csv.DictReader(f))

    results = []
    with get_connection() as conn:
        for i, row in enumerate(rows, start=1):
            text, sources = answer(conn, row["question"])
            retrieval_ok, answer_ok = grade(conn, row, text, sources)
            results.append((row, retrieval_ok, answer_ok))
            print(f"{i:>2}. retrieval={'pass' if retrieval_ok else 'FAIL'} "
                  f"answer={'pass' if answer_ok else 'FAIL'}  {row['question']}")

    write_report(results)
    correct = sum(answer_ok for _, _, answer_ok in results)
    print(f"\n{correct}/{len(results)} answered correctly. Report: {RESULTS_FILE.relative_to(PROJECT_ROOT)}")


def write_report(results):
    retrieval = sum(r for _, r, _ in results)
    correct = sum(a for _, _, a in results)
    lines = [
        "# Evaluation results",
        "",
        f"- Correct answers: {correct}/{len(results)}",
        f"- Correct source cited (or correctly refused): {retrieval}/{len(results)}",
        "",
        "| # | Question | Expected source | Source | Answer |",
        "|---|---|---|---|---|",
    ]
    for i, (row, retrieval_ok, answer_ok) in enumerate(results, start=1):
        expected = row["expected_document"] or "none (should refuse)"
        lines.append(
            f"| {i} | {row['question']} | {expected} | "
            f"{'pass' if retrieval_ok else 'fail'} | {'pass' if answer_ok else 'fail'} |"
        )
    Path(RESULTS_FILE).write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
