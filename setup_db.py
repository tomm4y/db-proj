# setup_db.py
# Builds database, run once before anything else
# Runs schema.sql, then loads four CSV files from data folder
# Wipes everything first, so running again resets all data

from pathlib import Path

from db import connect

# Folder holding this file, works from any directory
PROJECT_FOLDER = Path(__file__).parent
DATA_FOLDER = PROJECT_FOLDER / "data"

# (table, csv file, columns in CSV order)
# book and authors first, book_authors points to both
LOADS = [
    ("book", "books.csv", "isbn, title"),
    ("authors", "authors.csv", "author_id, name"),
    ("borrower", "borrowers.csv", "card_id, ssn, bname, address, phone"),
    ("book_authors", "book_authors.csv", "isbn, author_id"),
]

TABLES = ["book", "authors", "book_authors", "borrower", "book_loans", "fines"]

# Copies one CSV into one table
def load_csv(cursor, table, filename, columns):
    # COPY is PostgreSQL bulk loader, far faster than one INSERT per row
    # Format COPY table (columns) FROM STDIN WITH (FORMAT csv)
    # CSVs have no header row
    copy_command = f"COPY {table} ({columns}) FROM STDIN WITH (FORMAT csv)"
    with cursor.copy(copy_command) as copy:
        with open(DATA_FOLDER / filename, encoding="utf-8", newline="") as file:
            # Send file in 64 KB chunks, empty chunk means end of file
            while True:
                chunk = file.read(65536)
                if not chunk:
                    break

                copy.write(chunk)

# Full setup, prints row counts
def main():
    # with connection -> commit if no error, roll back if error
    with connect() as connection:
        with connection.cursor() as cursor:
            # Create tables
            cursor.execute((PROJECT_FOLDER / "schema.sql").read_text(encoding="utf-8"))

            # Fill tables
            for table, filename, columns in LOADS:
                load_csv(cursor, table, filename, columns)

            # Show counts, mistakes obvious
            for table in TABLES:
                cursor.execute(f"SELECT count(*) FROM {table}")
                count = cursor.fetchone()[0]
                print(f"{table:13} {count:>6} rows")

    print("Database ready.")

if __name__ == "__main__":
    main()
