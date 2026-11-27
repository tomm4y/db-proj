import csv
import psycopg
from getpass import getpass
from pathlib import Path
import os


def connect():
    return psycopg.connect(
        host="localhost",
        port=5432,
        dbname="library",
        user="postgres",
        password=os.getenv("PGPASSWORD") or getpass("PostgreSQL password: ")
    )


def import_data():
    files = [
        ("books.csv", "book", "isbn, title"),
        ("authors.csv", "authors", "author_id, name"),
        ("book_authors.csv", "book_authors", "isbn, author_id"),
        ("borrowers.csv", "borrower", "card_id, ssn, bname, address, phone")
    ]

    with connect() as conn:
        with conn.cursor() as cur:
            for filename, table, columns in files:
                path = Path(__file__).parent / filename

                with open(path, encoding="utf-8", newline="") as file:
                    reader = csv.reader(file)

                    with cur.copy(
                        f"COPY {table} ({columns}) FROM STDIN"
                    ) as copy:
                        for row in reader:
                            copy.write_row(row)

                print(f"Loaded {filename}.")

    print("All data imported successfully.")


if __name__ == "__main__":
    import_data()
