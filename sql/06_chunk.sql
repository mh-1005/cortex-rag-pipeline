USE ROLE DOCQA_ROLE;
USE WAREHOUSE DOCQA_WH;
USE SCHEMA DOCQA_DB.RAG;

CREATE TABLE IF NOT EXISTS CHUNKS (
    file_name    STRING,
    doc_title    STRING,
    page_number  INT,
    chunk_number INT,
    chunk_text   STRING,
    created_at   TIMESTAMP_LTZ DEFAULT CURRENT_TIMESTAMP()
);

INSERT INTO CHUNKS (file_name, doc_title, page_number, chunk_number, chunk_text)
SELECT
    p.file_name,
    -- attention_is_all_you_need.pdf -> Attention Is All You Need
    INITCAP(REPLACE(REPLACE(p.file_name, '.pdf', ''), '_', ' ')),
    p.page_number,
    ROW_NUMBER() OVER (PARTITION BY p.file_name ORDER BY p.page_number, c.index),
    c.value::STRING
FROM PARSED_PAGES p,
    LATERAL FLATTEN(
        input => SNOWFLAKE.CORTEX.SPLIT_TEXT_RECURSIVE_CHARACTER(p.page_text, 'markdown', 1500, 200)
    ) AS c
WHERE p.file_name NOT IN (SELECT DISTINCT file_name FROM CHUNKS);

SELECT doc_title, COUNT(*) AS chunks, ROUND(AVG(LENGTH(chunk_text))) AS avg_chars
FROM CHUNKS
GROUP BY doc_title
ORDER BY doc_title;
