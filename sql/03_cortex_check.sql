USE ROLE DOCQA_ROLE;
USE WAREHOUSE DOCQA_WH;

SELECT CURRENT_REGION();

SHOW PARAMETERS LIKE 'CORTEX_ENABLED_CROSS_REGION' IN ACCOUNT;

-- Models AI_COMPLETE can call from this account
SHOW CORTEX BASE MODELS;

-- One short call to confirm the answer model works
SELECT AI_COMPLETE(
    'claude-haiku-5-5',
    'In one sentence, what is retrieval-augmented generation?'
) AS answer;
