USE ROLE DOCQA_ROLE;
USE WAREHOUSE DOCQA_WH;
USE SCHEMA DOCQA_DB.RAG;

-- Tracks files added to or removed from the stage since the stream was last read
CREATE STREAM IF NOT EXISTS DOCS_STREAM ON STAGE DOCS_STAGE;

CREATE TABLE IF NOT EXISTS INGEST_LOG (
    file_name   STRING,
    action      STRING,
    logged_at   TIMESTAMP_LTZ DEFAULT CURRENT_TIMESTAMP()
);

-- Same parse and chunk logic as 05 and 06, run only when the stream has new files
CREATE OR REPLACE TASK PROCESS_NEW_DOCS
    WAREHOUSE = DOCQA_WH
    SCHEDULE = '1 MINUTE'
    WHEN SYSTEM$STREAM_HAS_DATA('DOCS_STREAM')
AS
BEGIN
    -- Reading the stream in a DML statement consumes it
    INSERT INTO INGEST_LOG (file_name, action)
    SELECT relative_path, METADATA$ACTION FROM DOCS_STREAM;

    INSERT INTO PARSED_PAGES (file_name, page_number, page_text)
    WITH new_files AS (
        SELECT relative_path
        FROM DIRECTORY(@DOCS_STAGE)
        WHERE relative_path ILIKE '%.pdf'
          AND relative_path NOT IN (SELECT DISTINCT file_name FROM PARSED_PAGES)
    ),
    parsed AS (
        SELECT
            relative_path,
            AI_PARSE_DOCUMENT(
                TO_FILE('@DOCS_STAGE', relative_path),
                {'mode': 'LAYOUT', 'page_split': TRUE}
            ) AS doc
        FROM new_files
    )
    SELECT relative_path, page.value:index::INT + 1, page.value:content::STRING
    FROM parsed, LATERAL FLATTEN(input => doc:pages) AS page;

    INSERT INTO CHUNKS (file_name, doc_title, page_number, chunk_number, chunk_text)
    SELECT
        p.file_name,
        INITCAP(REPLACE(REPLACE(p.file_name, '.pdf', ''), '_', ' ')),
        p.page_number,
        ROW_NUMBER() OVER (PARTITION BY p.file_name ORDER BY p.page_number, c.index),
        c.value::STRING
    FROM PARSED_PAGES p,
        LATERAL FLATTEN(
            input => SNOWFLAKE.CORTEX.SPLIT_TEXT_RECURSIVE_CHARACTER(p.page_text, 'markdown', 1500, 200)
        ) AS c
    WHERE p.file_name NOT IN (SELECT DISTINCT file_name FROM CHUNKS);
END;

-- Tasks are created suspended
ALTER TASK PROCESS_NEW_DOCS RESUME;

-- New documents become searchable within minutes instead of an hour
ALTER CORTEX SEARCH SERVICE DOCS_SEARCH SET TARGET_LAG = '5 minutes';

SHOW TASKS LIKE 'PROCESS_NEW_DOCS';
