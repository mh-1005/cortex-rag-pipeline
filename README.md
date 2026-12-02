# Ask Your Documents: RAG on Snowflake Cortex

A retrieval-augmented generation (RAG) pipeline built entirely inside Snowflake. Drop PDFs into a stage and they are parsed, chunked and indexed automatically; then ask questions in plain English and get answers grounded in the documents, with page-level citations.

Everything that touches the data runs in Snowflake: parsing, chunking, hybrid search, generation and orchestration. The only code outside it is a small upload script and a Streamlit chat app.

![App screenshot](docs/app.png)

## How it works

```mermaid
flowchart LR
    A[PDF upload] --> B[(Internal stage<br/>+ directory table)]
    B --> C{{Stream + task}}
    C --> D[AI_PARSE_DOCUMENT<br/>page by page]
    D --> E[(PARSED_PAGES)]
    E --> F[SPLIT_TEXT_RECURSIVE_CHARACTER]
    F --> G[(CHUNKS)]
    G --> H[Cortex Search service<br/>hybrid: vector + keyword]
    Q[Question] --> H
    H --> I[Top 5 chunks]
    I --> J[AI_COMPLETE<br/>grounded prompt]
    J --> K[Answer + cited pages]
```

1. **Ingest.** PDFs are uploaded to an internal stage with a directory table, which gives a queryable list of files.
2. **Parse.** `AI_PARSE_DOCUMENT` in LAYOUT mode turns each PDF into Markdown, one row per page, so every piece of text keeps its page number.
3. **Chunk.** `SPLIT_TEXT_RECURSIVE_CHARACTER` splits pages into passages of up to 1,500 characters with 200 characters of overlap, cutting at headings and paragraphs before falling back to sentences.
4. **Index.** A Cortex Search service embeds the chunks (`snowflake-arctic-embed-l-v2.0`) and serves hybrid search: vector similarity, keyword matching and a reranker.
5. **Answer.** The top five chunks are numbered and passed to `AI_COMPLETE` (`claude-haiku-5-5`, temperature 0) with instructions to answer only from those sources, cite them as `[n]`, and say so when the answer is not there. Only the sources the answer actually cites are shown to the user.
6. **Automate.** A stream on the stage's directory table records new files. A task checks it every minute and, only when there is something new, runs the parse and chunk steps. The search service picks up new chunks within five minutes.

## Design decisions

- **Page-level parsing.** Storing one row per page costs nothing extra and makes citations like "Kafka Log Processing, p. 3" possible, so users can verify answers.
- **Incremental by default.** Every load step skips files it has already processed, so reruns and retries are free. Parsing is billed per page, so this matters.
- **Hybrid search over pure vector search.** Vector search finds paraphrases; keyword search finds exact terms like "BLEU" or "offset". Cortex Search combines both and reranks.
- **Grounding over model size.** A small model with a strict prompt, temperature 0 and citations is cheaper and more predictable than a large model left to its own knowledge.
- **Retrieved is not the same as cited.** Search always returns the nearest chunks, even for off-topic questions. The app shows only sources the answer cites, so a refusal comes with no misleading sources.
- **Least privilege.** A dedicated role holds only the grants the pipeline needs, and a service user with key-pair authentication runs the app and scripts. No passwords anywhere.
- **Cost controls.** X-Small warehouse with 60-second auto-suspend, a resource monitor, a task that skips runs when there is no new data, and a demo mode for public hosting.

## Evaluation

Ten questions across five documents: eight that the documents answer and two that they do not, to check the system refuses rather than invents an answer. Each answer is scored on two things:

- **Retrieval:** did the answer cite the expected document (or correctly refuse)?
- **Answer:** does it match a reference answer? A stronger model (`claude-sonnet-4-5`) acts as judge, replying only YES or NO. It was checked against a deliberately wrong answer, which it rejected.

![Evaluation run](docs/evaluation.gif)

Result: **10/10** on both. Full table in [eval/results.md](eval/results.md), questions in [eval/questions.csv](eval/questions.csv).

This is a small, mostly factual test set, so the score shows the pipeline works end to end rather than proving it is flawless. Harder cases to add next: questions that span two documents, questions about tables and figures, and near-miss questions the documents almost answer.

## Run it yourself

**Prerequisites:** a Snowflake account with Cortex AI enabled, ACCOUNTADMIN access for the one-time setup, conda, and OpenSSL.

**1. Snowflake setup.** Run the scripts in `sql/` in order in a Snowsight worksheet:

| Script | Creates |
|---|---|
| `01_setup.sql` | Database, schema, X-Small warehouse, resource monitor, least-privilege role |
| `02_service_user.sql` | Service user with key-pair authentication |
| `03_cortex_check.sql` | Checks region, cross-region inference and available models |
| `04_stage.sql` | Internal stage with a directory table |
| `05_parse.sql` | `PARSED_PAGES` table and initial parse |
| `06_chunk.sql` | `CHUNKS` table and initial chunking |
| `07_search_service.sql` | Cortex Search service |
| `08_auto_ingest.sql` | Stream, task and ingest log for new files |

Generate the key pair before `02_service_user.sql` and paste the public key into it:

```bash
mkdir -p keys
openssl genrsa 2048 | openssl pkcs8 -topk8 -inform PEM -out keys/rsa_key.p8 -nocrypt
openssl rsa -in keys/rsa_key.p8 -pubout -out keys/rsa_key.pub
```

**2. Python environment.**

```bash
conda create -n docqa python=3.11 -y
conda activate docqa
pip install -r requirements.txt
cp .env.example .env    # then set SNOWFLAKE_ACCOUNT
python src/check_connection.py
```

**3. Load documents and ask questions.**

```bash
python src/upload_docs.py                  # uploads every PDF in data/
python src/ask.py "How does Kafka store messages on disk?"
streamlit run src/streamlit_app.py
python src/evaluate.py
```

After the initial load, new files are processed by the task automatically, whether they come from `upload_docs.py` or the app's upload box.

## Deploying the app

The app runs on Streamlit Community Cloud with main file `src/streamlit_app.py` and Python 3.11. Add the values from `.env.example` as secrets, with two changes: put the private key contents in `SNOWFLAKE_PRIVATE_KEY` instead of a file path, and set `DEMO_MODE = "true"`. Demo mode turns off uploads and limits each session to 15 questions, since every question spends credits on your account.

## Project structure

```
sql/                  Snowflake objects, run in order
src/
  snowflake_conn.py   Key-pair connection shared by every script
  upload_docs.py      Uploads PDFs to the stage
  prompts.py          Answer and judge prompts, model names
  rag.py              Search, generation and citation handling
  ask.py              Command-line question answering
  evaluate.py         Runs the evaluation set
  streamlit_app.py    Chat interface
eval/                 Questions and results
```

## Limitations and next steps

- Uploads are shared: every user of one deployment sees the same library. Per-user isolation would need an owner column on the chunks and a search filter on it.
- Each question is answered independently; there is no conversation memory.
- Chunks never cross page boundaries, so a sentence split across two pages is stored in two halves.
- Document titles are derived from file names.

## Documents used

All publicly available papers. The PDFs are not included in this repository.

- Vaswani et al., *Attention Is All You Need*, 2017 (arXiv:1706.03762)
- Kreps, Narkhede and Rao, *Kafka: a Distributed Messaging System for Log Processing*, NetDB 2011
- Lewis et al., *Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks*, 2020 (arXiv:2005.11401)
- Queloz, *Disciplined Anthropomorphism: How to Extend Cognitive Language to Artificial Intelligence*, 2026 (arXiv:2611.34090)
- Zeebe, *Disruptions of Planet Nine's Orbit due to Stellar Encounters*, 2026
