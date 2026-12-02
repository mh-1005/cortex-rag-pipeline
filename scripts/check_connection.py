from snowflake_conn import get_connection


def main():
    with get_connection() as conn:
        row = conn.cursor().execute(
            "SELECT CURRENT_USER(), CURRENT_ROLE(), CURRENT_WAREHOUSE(), CURRENT_SCHEMA()"
        ).fetchone()
    print(f"user={row[0]} role={row[1]} warehouse={row[2]} schema={row[3]}")


if __name__ == "__main__":
    main()
