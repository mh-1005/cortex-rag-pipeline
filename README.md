# Cortex RAG Pipeline

![Snowflake](https://img.shields.io/badge/Snowflake-Cortex-29B5E8?logo=snowflake&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-app-FF4B4B?logo=streamlit&logoColor=white)
![Evaluation](https://img.shields.io/badge/evaluation-10%2F10-2E7D32)

An end-to-end retrieval-augmented generation pipeline that runs entirely inside Snowflake. PDFs dropped into a stage are parsed, chunked and indexed automatically. Questions are answered from those documents only, with every claim cited back to a page.

There is no external vector database, no orchestration server and no LLM API key. Parsing, chunking, embedding, hybrid search, generation and scheduling are all native Snowflake features, driven by SQL.

![App answering a question with page-level citations](docs/app.png)

## Highlights

- **Fully in-warehouse.** Documents, text, chunks, embeddings and the search index never leave Snowflake.
- **Event-driven ingestion.** A stream on the stage's directory table plus a task processes new files within a minute of upload, and costs nothing when there is nothing new.
- **Incremental and idempotent.** Every step skips work already done, so reruns and retries are free. This matters because parsing is billed per page.
- **Grounded answers with page citations.** The model answers only from retrieved passages, cites each claim, and refuses when the documents do not contain the answer.
- **Measured, not assumed.** A 10-question evaluation scores retrieval and answer quality separately, using an LLM judge that is itself sanity-checked.
- **Least privilege throughout.** A dedicated role, a key-pair service user and a capped warehouse.

## Architecture

![Architecture: PDFs flow from a stage through a stream and task into parsing and chunking; chunks are indexed by Cortex Search; each question retrieves five chunks and AI_COMPLETE answers with citations](docs/architecture.svg)

Everything inside the dashed boundary runs in Snowflake. The top path runs on its own whenever a new file lands; the bottom path runs once per question. The Cortex Search index is the only link between them.

## How the pipeline works

### 1. Ingest
PDFs are uploaded with `PUT` to an internal stage with a directory table. Compression is turned off, because `PUT` gzips by default and the parser needs the original PDF. The directory table is the pipeline's source of truth for which files exist.

### 2. Parse, page by page
`AI_PARSE_DOCUMENT` in LAYOUT mode returns Markdown, which keeps headings and tables intact. With `page_split` enabled, each page becomes its own row, so every later chunk knows which page it came from.

```sql
SELECT relative_path, page.value:index::INT + 1, page.value:content::STRING
FROM parsed, LATERAL FLATTEN(input => doc:pages) AS page;
```

### 3. Chunk
Pages are split into passages of up to 1,500 characters with 200 characters of overlap. The splitter is Markdown-aware: it cuts at headings first, then paragraphs, then sentences, so chunks follow the document's own structure.

```sql
LATERAL FLATTEN(
    input => SNOWFLAKE.CORTEX.SPLIT_TEXT_RECURSIVE_CHARACTER(page_text, 'markdown', 1500, 200)
)
```

### 4. Index
A Cortex Search service embeds every chunk with `snowflake-arctic-embed-l-v2.0`, which is hosted in the account's own region, and serves hybrid search. `file_name` is declared as a filterable attribute, which powers the "ask about one document" option.

```sql
CREATE CORTEX SEARCH SERVICE DOCS_SEARCH
    ON chunk_text
    ATTRIBUTES file_name
    WAREHOUSE = DOCQA_WH
    TARGET_LAG = '5 minutes'
    EMBEDDING_MODEL = 'snowflake-arctic-embed-l-v2.0'
AS (SELECT chunk_text, file_name, doc_title, page_number, chunk_number FROM CHUNKS);
```

### 5. Retrieve and answer
The five best chunks are numbered and passed to `claude-haiku-5-5` through `AI_COMPLETE` at temperature 0. The prompt allows no outside knowledge, requires a `[n]` citation after each claim, and defines an exact refusal sentence. All prompts live in [`src/prompts.py`](src/prompts.py).

Search always returns the *nearest* chunks, even for off-topic questions, so retrieved does not mean relevant. The app parses the citations out of the answer and shows only the sources the model actually used. A refusal therefore comes with no misleading sources.

### 6. Automate
A stream records files added to the stage. A task checks it every minute with `WHEN SYSTEM$STREAM_HAS_DATA(...)`. That check runs in the cloud services layer, so the warehouse only starts when there is real work. The task logs the new files, which consumes the stream, and then runs the same parse and chunk SQL. Uploads from the app trigger the task immediately with `EXECUTE TASK`.

## Evaluation

Ten questions across five documents: eight the documents answer, and two they do not. One of the two, "How many moons does Planet Nine have?", is on topic but unanswerable from the paper. It checks that the system refuses rather than invents an answer.

Each answer is scored on two separate axes, because retrieval and generation fail in different ways:

| Check | How it is scored |
|---|---|
| Retrieval | Did the answer cite the expected document, or correctly refuse? |
| Answer | Does it match a reference answer? Judged by a stronger model (`claude-sonnet-4-5`) that replies only YES or NO |

![Evaluation run](docs/evaluation.gif)

**Result: 10/10 on both checks.** Per-question results are in [eval/results.md](eval/results.md), and the questions with reference answers are in [eval/questions.csv](eval/questions.csv).

The judge was tested with a deliberately wrong answer (the English-to-French BLEU score given for the English-to-German question) and rejected it. This is still a small, mostly factual set. A perfect score shows the pipeline works end to end, not that it is flawless. Next additions: questions spanning two documents, questions about tables and figures, and near-miss questions the documents almost answer.

## Design decisions

- Text is stored one row per page before chunking, so every answer can cite a page the user can check. The cost is that a chunk never spans two pages.
- Parsing uses LAYOUT mode rather than OCR. It costs more per page, but the Markdown headings give the chunker much cleaner places to split.
- Chunks are up to 1,500 characters with 200 characters of overlap, small enough for precise retrieval but large enough to keep context. These numbers were chosen by judgement and would be tuned against a bigger evaluation set.
- Search is hybrid. Vector search catches paraphrases and keyword search catches exact terms like "BLEU", at the price of less control over ranking.
- A small model with a strict prompt writes the answers. It is cheap, fast and predictable, since retrieval does most of the work, though it is weaker on questions that need several steps of reasoning.
- The app shows the sources an answer cites, not everything that was retrieved, so a refusal never comes with misleading sources. This relies on the model citing consistently.
- A stream and a task handle orchestration instead of an external tool like Airflow. There is no extra infrastructure and almost no idle cost, but the logic lives in SQL rather than a DAG.

## Snowflake objects

| Object | Type | Purpose |
|---|---|---|
| `DOCQA_ROLE` | Role | Least-privilege role owning all pipeline objects |
| `DOCQA_SVC` | Service user | Key-pair login for scripts and the app |
| `DOCQA_WH` | Warehouse | X-Small, 60-second auto-suspend, resource monitor |
| `DOCS_STAGE` | Internal stage | Source PDFs, with directory table and server-side encryption |
| `PARSED_PAGES` | Table | Parsed Markdown, one row per page |
| `CHUNKS` | Table | Chunk text with document, page and chunk number |
| `DOCS_SEARCH` | Cortex Search service | Hybrid retrieval over chunks |
| `DOCS_STREAM` | Stream | New files on the stage |
| `PROCESS_NEW_DOCS` | Task | Parses and chunks new files |
| `INGEST_LOG` | Table | Audit trail of processed files |

## Documents used

- Vaswani et al., *Attention Is All You Need*, 2017. arXiv:1706.03762
- Kreps, Narkhede and Rao, *Kafka: a Distributed Messaging System for Log Processing*, NetDB 2011
- Lewis et al., *Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks*, 2020. arXiv:2005.11401
- Queloz, *Disciplined Anthropomorphism: How to Extend Cognitive Language to Artificial Intelligence*, 2026. arXiv:2611.34090
- Zeebe, *Disruptions of Planet Nine's Orbit due to Stellar Encounters*, 2026
