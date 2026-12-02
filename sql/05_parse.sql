USE ROLE DOCQA_ROLE;
USE WAREHOUSE DOCQA_WH;
USE SCHEMA DOCQA_DB.RAG;

-- Quick test: first page of one file, to check output before parsing everything
WITH one_file AS (
    SELECT relative_path
    FROM DIRECTORY(@DOCS_STAGE)
    ORDER BY relative_path
    LIMIT 1
)
SELECT
    relative_path,
    AI_PARSE_DOCUMENT(
        TO_FILE('@DOCS_STAGE', relative_path),
        {'mode': 'LAYOUT', 'page_filter': [{'start': 0, 'end': 1}]}
    ) AS parsed,
    TYPEOF(parsed) AS result_type
FROM one_file;


CREATE TABLE IF NOT EXISTS PARSED_PAGES (
    file_name   STRING,
    page_number INT,
    page_text   STRING,
    parsed_at   TIMESTAMP_LTZ DEFAULT CURRENT_TIMESTAMP()
);

INSERT INTO PARSED_PAGES (file_name, page_number, page_text)
WITH new_files AS (
    SELECT relative_path
    FROM DIRECTORY(@DOCS_STAGE)
    WHERE relative_path ILIKE '%.pdf'
      -- Skip files already parsed so reruns cost nothing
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
SELECT
    relative_path,
    page.value:index::INT + 1,
    page.value:content::STRING
FROM parsed,
    LATERAL FLATTEN(input => doc:pages) AS page;

SELECT file_name, COUNT(*) AS pages, SUM(LENGTH(page_text)) AS characters
FROM PARSED_PAGES
GROUP BY file_name
ORDER BY file_name;
