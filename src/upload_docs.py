import sys
from pathlib import Path

from snowflake_conn import get_connection

STAGE = "@DOCS_STAGE"


def upload_folder(folder):
    pdfs = sorted(Path(folder).resolve().glob("*.pdf"))
    if not pdfs:
        print(f"No PDFs found in {folder}")
        return

    with get_connection() as conn:
        cur = conn.cursor()
        for pdf in pdfs:
            # AUTO_COMPRESS=FALSE keeps files as .pdf; Cortex cannot read gzipped files
            cur.execute(f"PUT 'file://{pdf}' {STAGE} AUTO_COMPRESS = FALSE OVERWRITE = FALSE")
            status = cur.fetchone()[6]
            print(f"{pdf.name}: {status}")

        cur.execute("ALTER STAGE DOCS_STAGE REFRESH")
        print("Directory table refreshed")


if __name__ == "__main__":
    upload_folder(sys.argv[1] if len(sys.argv) > 1 else "data")
