ANSWER_MODEL = "claude-haiku-5-5"
# A stronger model grades answers in the evaluation
JUDGE_MODEL = "claude-sonnet-4-5"

ANSWER_PROMPT = """You answer questions using only the numbered sources below, taken from the user's documents.

Rules:
- Use only information from the sources. Do not use outside knowledge.
- After each claim, cite the source number in square brackets, like [1] or [2][3].
- If the sources do not contain the answer, reply exactly: I could not find this in your documents.
- Be concise: a short paragraph or a short list.

Sources:
{sources}

Question: {question}

Answer:"""


def build_prompt(question, chunks):
    sources = "\n\n".join(
        f"[{i}] {chunk['doc_title']}, page {chunk['page_number']}:\n{chunk['chunk_text']}"
        for i, chunk in enumerate(chunks, start=1)
    )
    return ANSWER_PROMPT.format(sources=sources, question=question)


JUDGE_PROMPT = """You are grading an answer to a question about a document.

Question: {question}
Reference answer: {expected}
Candidate answer: {candidate}

Does the candidate answer state the key facts of the reference answer without contradicting it?
Extra correct detail is fine. Reply with only YES or NO."""


def build_judge_prompt(question, expected, candidate):
    return JUDGE_PROMPT.format(question=question, expected=expected, candidate=candidate)
