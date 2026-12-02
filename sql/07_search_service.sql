USE ROLE DOCQA_ROLE;
USE WAREHOUSE DOCQA_WH;
USE SCHEMA DOCQA_DB.RAG;

CREATE CORTEX SEARCH SERVICE IF NOT EXISTS DOCS_SEARCH
    ON chunk_text
    ATTRIBUTES file_name
    WAREHOUSE = DOCQA_WH
    TARGET_LAG = '1 hour'
    EMBEDDING_MODEL = 'snowflake-arctic-embed-l-v2.0'
AS (
    SELECT chunk_text, file_name, doc_title, page_number, chunk_number
    FROM CHUNKS
);

SHOW CORTEX SEARCH SERVICES;

SELECT PARSE_JSON(
    SNOWFLAKE.CORTEX.SEARCH_PREVIEW(
        'DOCQA_DB.RAG.DOCS_SEARCH',
        '{
            "query": "How does Kafka store messages on disk?",
            "columns": ["doc_title", "page_number", "chunk_text"],
            "limit": 3
        }'
    )
):results AS results;
