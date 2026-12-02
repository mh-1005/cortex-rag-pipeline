import os
from pathlib import Path

import snowflake.connector
from cryptography.hazmat.primitives import serialization
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def load_private_key():
    # Hosted apps pass the key contents as a secret; locally we read the key file
    pem = os.getenv("SNOWFLAKE_PRIVATE_KEY")
    if pem:
        return serialization.load_pem_private_key(pem.encode(), password=None)
    key_file = PROJECT_ROOT / os.environ["SNOWFLAKE_PRIVATE_KEY_FILE"]
    return serialization.load_pem_private_key(key_file.read_bytes(), password=None)


def get_connection():
    load_dotenv(PROJECT_ROOT / ".env")
    return snowflake.connector.connect(
        account=os.environ["SNOWFLAKE_ACCOUNT"],
        user=os.environ["SNOWFLAKE_USER"],
        authenticator="SNOWFLAKE_JWT",
        private_key=load_private_key(),
        role=os.environ["SNOWFLAKE_ROLE"],
        warehouse=os.environ["SNOWFLAKE_WAREHOUSE"],
        database=os.environ["SNOWFLAKE_DATABASE"],
        schema=os.environ["SNOWFLAKE_SCHEMA"],
        enable_server_session_keep_alive_auto_detection=False,
    )
