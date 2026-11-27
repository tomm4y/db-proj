# search.py
# Book search, one text box matching ISBN, title and authors

import sys
from typing import NamedTuple

from db import connect

# One search hit, same four columns assignment asks for
class BookResult(NamedTuple):
    isbn: str
    title: str
    authors: str
    status: str

# One row per book, authors joined into one comma separated text
# Query parts
# WITH name AS (...) - temporary named result, used by query below it
# LEFT JOIN - keeps books even with no authors
# string_agg - joins many author names into one text
# GROUP BY - one output row per book
# COALESCE(x, '') - use empty text instead of NULL
# CASE WHEN ... END - picks IN, OUT or LOST per book
# EXISTS (subquery) - true if subquery finds any row
# OUT means open loan, LOST -> open loan reported lost, IN means no open loan
BOOKS_WITH_AUTHORS = """
    WITH book_text AS (
        SELECT
            book.isbn,
            book.title,
            COALESCE(string_agg(author.name, ', ' ORDER BY author.name), '') AS authors
        FROM book
        LEFT JOIN book_authors AS book_author ON book_author.isbn = book.isbn
        LEFT JOIN authors AS author ON author.author_id = book_author.author_id
        GROUP BY book.isbn, book.title
    )
    SELECT
        isbn,
        title,
        authors,
        CASE
            WHEN EXISTS (
                SELECT 1 FROM book_loans AS loan
                WHERE loan.isbn = book_text.isbn
                AND loan.date_in IS NULL AND loan.date_lost IS NULL
            ) THEN 'OUT'
            WHEN EXISTS (
                SELECT 1 FROM book_loans AS loan
                WHERE loan.isbn = book_text.isbn
                AND loan.date_in IS NULL AND loan.date_lost IS NOT NULL
            ) THEN 'LOST'
            ELSE 'IN'
        END AS status
    FROM book_text
"""

PAGE_SIZE = 25

# Returns 13 digits if text is full ISBN-13, else None
def full_isbn(text):
    # Allow hyphens and spaces inside ISBN
    digits = text.replace("-", "").replace(" ", "")
    if len(digits) == 13 and digits.isdigit():
        return digits

    return None

# Returns list of BookResult, all matches
def search(text, connection=None):
    text = text.strip()
    if text == "":
        return []

    isbn = full_isbn(text)
    if isbn is not None:
        # Full ISBN identifies one book, exact match
        where = "WHERE isbn = %s"
        params = [isbn]
    else:
        # Every word must appear somewhere in ISBN, title or authors
        # position(x in y) gives where x starts inside y, 0 if not found
        # Used instead of LIKE so % and _ stay plain text
        # %s::text tells PostgreSQL placeholder type is text
        # lower(...) on both sides -> ignore case
        words = text.split()
        one_word = (
            "position(lower(%s::text) in lower(isbn || ' ' || title || ' ' || authors)) > 0"
        )

        # One condition per word, joined with AND
        conditions = []
        for word in words:
            conditions.append(one_word)

        where = "WHERE " + " AND ".join(conditions)
        params = words

    own_connection = connection is None
    if own_connection:
        connection = connect()

    try:
        with connection.cursor() as cursor:
            cursor.execute(BOOKS_WITH_AUTHORS + where + " ORDER BY title, isbn", params)
            rows = cursor.fetchall()
    finally:
        if own_connection:
            connection.close()

    # Turn plain tuples into BookResult so fields have names
    results = []
    for row in rows:
        results.append(BookResult(*row))

    return results

# Cuts long text with ... so columns line up
def shorten(text, width):
    if len(text) <= width:
        return text

    # Leave room for three dots
    return text[: width - 3] + "..."

# Prints table, 25 rows per page
def print_results(results):
    if not results:
        print("No books found.")
        return

    # range(start, stop, step) gives 0, 25, 50, ... one pass per page
    for start in range(0, len(results), PAGE_SIZE):
        page = results[start:start + PAGE_SIZE]

        # {:>3} right aligns width 3, {:<13} left aligns width 13
        print(f"{'NO':>3}  {'ISBN':<13}  {'TITLE':<40}  {'AUTHORS':<40}  STATUS")

        # start=start + 1 so numbering continues across pages
        for number, book in enumerate(page, start=start + 1):
            # Books with no authors show Unknown, stored data stays empty
            authors = book.authors
            if authors == "":
                authors = "Unknown"

            print(
                f"{number:>3}  {book.isbn:<13}  {shorten(book.title, 40):<40}  "
                f"{shorten(authors, 40):<40}  {book.status}"
            )

        shown = start + len(page)
        if shown == len(results):
            break

        # Next page only if asked
        try:
            answer = input(
                f"Showing {shown} of {len(results)}. Enter for the next {PAGE_SIZE}, q to stop: "
            )
        except EOFError:
            # No keyboard input available (piped), stop paging
            break

        if answer.strip().lower() == "q":
            break

    print(f"{len(results)} match(es).")

# Command line use, py search.py "will"
def main():
    # Avoid crash when console can't show title character
    sys.stdout.reconfigure(errors="replace")

    # Words after command are search text, else ask
    if len(sys.argv) > 1:
        query = " ".join(sys.argv[1:])
    else:
        query = input("Search: ")

    print_results(search(query))

if __name__ == "__main__":
    main()
