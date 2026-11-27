# loans.py
# Checking books out, finding checked out books, checking in, reporting lost

# Rules from assignment:
# max 3 active loans per borrower, due date 14 days out, no checkout of book already out,
# no checkout while borrower has unpaid fines

import datetime
import re
from typing import NamedTuple

import psycopg

from clock import today
from db import connect
from errors import LibraryError
from fines import dollars, refresh_fines

MAX_ACTIVE_LOANS = 3
LOAN_DAYS = 14

# One loan, returned by checkout and find_loans
class Loan(NamedTuple):
    loan_id: int
    isbn: str
    title: str
    card_id: str
    borrower: str
    date_out: datetime.date
    due_date: datetime.date

# Result of check_in, one per returned book
# fine is None when book not late
class Returned(NamedTuple):
    loan_id: int
    isbn: str
    title: str
    card_id: str
    due_date: datetime.date
    date_in: datetime.date
    days_late: int
    fine: object

# Result of mark_lost
# fine is None when book not late
class Lost(NamedTuple):
    loan_id: int
    isbn: str
    title: str
    card_id: str
    due_date: datetime.date
    date_lost: datetime.date
    days_late: int
    fine: object

# Fine amount for one loan, None if no fine
def get_fine(cursor, loan_id):
    cursor.execute("SELECT fine_amt FROM fines WHERE loan_id = %s", (loan_id,))
    row = cursor.fetchone()
    if row is None:
        return None

    return row[0]

# Check out book to borrower, returns Loan
# Raises LibraryError with message for librarian if not allowed
# Order of checks:
# book exists, borrower exists, no unpaid fines, under 3 books, book available
def checkout(isbn, card_id, connection=None):
    # Clean input: ISBN loses spaces and hyphens, card id uppercase
    if isbn is None:
        isbn = ""

    isbn = re.sub(r"[\s-]", "", str(isbn))

    if card_id is None:
        card_id = ""

    card_id = card_id.strip().upper()
    if isbn == "":
        raise LibraryError("An ISBN is required.")

    if card_id == "":
        raise LibraryError("A borrower card id is required.")

    own_connection = connection is None
    if own_connection:
        connection = connect()

    try:
        # Late books count as unpaid fines, refresh borrower's fines first
        refresh_fines(connection, card_id=card_id)
        with connection.cursor() as cursor:
            # Book must exist
            cursor.execute("SELECT title FROM book WHERE isbn = %s", (isbn,))
            book = cursor.fetchone()
            if not book:
                raise LibraryError(f"No book with ISBN {isbn} exists in the library.")

            title = book[0]

            # Borrower must exist
            # FOR UPDATE locks this borrower row until commit
            # Same borrower's checkouts then run one after another
            # so both can't slip past 3 book limit
            cursor.execute(
                "SELECT bname FROM borrower WHERE card_id = %s FOR UPDATE",
                (card_id,),
            )
            borrower = cursor.fetchone()
            if not borrower:
                raise LibraryError(f"No borrower with card id {card_id} exists.")

            name = borrower[0]

            # Unpaid fines block checkout
            # SUM of no rows gives NULL, COALESCE turns into 0
            cursor.execute(
                """
                SELECT COALESCE(SUM(fine.fine_amt), 0)
                FROM fines AS fine
                JOIN book_loans AS loan ON loan.loan_id = fine.loan_id
                WHERE loan.card_id = %s AND NOT fine.paid
                """,
                (card_id,),
            )
            owed = cursor.fetchone()[0]
            if owed > 0:
                raise LibraryError(
                    f"{name} (card {card_id}) has unpaid fines of {dollars(owed)}. "
                    f"The fines must be paid before another book can be checked out."
                )

            # Count books still out, lost book not counted toward limit
            cursor.execute(
                "SELECT count(*) FROM book_loans "
                "WHERE card_id = %s AND date_in IS NULL AND date_lost IS NULL",
                (card_id,),
            )
            active = cursor.fetchone()[0]
            if active >= MAX_ACTIVE_LOANS:
                raise LibraryError(
                    f"{name} (card {card_id}) already has {MAX_ACTIVE_LOANS} books checked out, "
                    f"which is the limit. A book must be returned first."
                )

            # Book can't already be out
            # Lost book never came back, stays unavailable
            cursor.execute(
                "SELECT card_id, due_date, date_lost FROM book_loans "
                "WHERE isbn = %s AND date_in IS NULL",
                (isbn,),
            )
            open_loan = cursor.fetchone()
            if open_loan:
                holder_card_id, open_due_date, date_lost = open_loan
                if date_lost:
                    raise LibraryError(
                        f'"{title}" is not available. It was reported lost on {date_lost}.'
                    )

                if holder_card_id == card_id:
                    raise LibraryError(
                        f'"{title}" is already checked out to this borrower (due {open_due_date}).'
                    )

                raise LibraryError(
                    f'"{title}" is not available. It is checked out and due back on {open_due_date}.'
                )

            # All checks passed, create loan
            today_date = today()
            due_date = today_date + datetime.timedelta(days=LOAN_DAYS)
            try:
                # RETURNING loan_id -> get new auto numbered id back
                cursor.execute(
                    "INSERT INTO book_loans (isbn, card_id, date_out, due_date) "
                    "VALUES (%s, %s, %s, %s) RETURNING loan_id",
                    (isbn, card_id, today_date, due_date),
                )
            except psycopg.errors.UniqueViolation:
                # Same book checked out by someone else at same moment
                # Unique index one_active_loan_per_book caught it
                raise LibraryError(f'"{title}" is not available. It was just checked out.')

            loan_id = cursor.fetchone()[0]

        connection.commit()
        return Loan(loan_id, isbn, title, card_id, name, today_date, due_date)
    except Exception:
        connection.rollback()
        raise
    finally:
        if own_connection:
            connection.close()

# Find books currently out (not returned, not lost)
# Every word must appear in ISBN, card id or borrower name, any case
# Blank text lists everything out
def find_loans(text, connection=None):
    if text is None:
        text = ""

    words = []
    for word in text.split():
        # Allow ISBN typed with hyphens
        # Only touch words made of digits and hyphens, so names with hyphens stay as typed
        if re.fullmatch(r"[0-9-]{10,}", word):
            word = word.replace("-", "")

        words.append(word)

    # One condition per word, glued on with AND
    # position(x in y) gives where x starts inside y, 0 if not found
    word_condition = (
        "position(lower(%s::text) in "
        "lower(loan.isbn || ' ' || loan.card_id || ' ' || borrower.bname)) > 0"
    )
    where = ""
    for word in words:
        where += f" AND {word_condition}"

    own_connection = connection is None
    if own_connection:
        connection = connect()

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT
                    loan.loan_id, loan.isbn, book.title,
                    loan.card_id, borrower.bname, loan.date_out,
                    loan.due_date
                FROM book_loans AS loan
                JOIN book ON book.isbn = loan.isbn
                JOIN borrower ON borrower.card_id = loan.card_id
                WHERE loan.date_in IS NULL AND loan.date_lost IS NULL {where}
                ORDER BY loan.due_date, loan.loan_id
                """,
                words,
            )
            rows = cursor.fetchall()
    finally:
        if own_connection:
            connection.close()

    results = []
    for row in rows:
        results.append(Loan(*row))

    return results

# Return 1 to 3 books, all of them or none
# Returns list of Returned, with days late and fine for each
def check_in(loan_ids, connection=None):
    # Remove repeated numbers, keep order
    unique_loan_ids = []
    for loan_id in loan_ids:
        # Loan numbers must be whole numbers
        try:
            loan_id = int(loan_id)
        except ValueError:
            raise LibraryError(f"'{loan_id}' is not a loan number.")

        if loan_id not in unique_loan_ids:
            unique_loan_ids.append(loan_id)

    if len(unique_loan_ids) < 1 or len(unique_loan_ids) > 3:
        raise LibraryError("Choose between 1 and 3 books to check in.")

    own_connection = connection is None
    if own_connection:
        connection = connect()

    today_date = today()
    try:
        loans = []
        with connection.cursor() as cursor:
            # Check every loan before changing anything
            for loan_id in unique_loan_ids:
                # FOR UPDATE OF loan locks this loan row so nothing changes it meanwhile
                cursor.execute(
                    """
                    SELECT
                        loan.isbn, book.title, loan.card_id,
                        loan.date_out, loan.due_date, loan.date_in,
                        loan.date_lost
                    FROM book_loans AS loan
                    JOIN book ON book.isbn = loan.isbn
                    WHERE loan.loan_id = %s
                    FOR UPDATE OF loan
                    """,
                    (loan_id,),
                )
                row = cursor.fetchone()
                if not row:
                    raise LibraryError(f"There is no loan number {loan_id}.")

                isbn, title, card_id, date_out, due_date, date_in, date_lost = row
                if date_in is not None:
                    raise LibraryError(f'"{title}" was already returned on {date_in}.')

                if date_lost is not None:
                    raise LibraryError(
                        f'"{title}" was reported lost on {date_lost}, so it can\'t be checked in.'
                    )

                if today_date < date_out:
                    raise LibraryError(
                        f'"{title}" was checked out on {date_out}, so it can\'t be returned on {today_date}.'
                    )

                loans.append((loan_id, isbn, title, card_id, due_date))

            # Every loan passed, now save return date
            for loan_id, isbn, title, card_id, due_date in loans:
                cursor.execute(
                    "UPDATE book_loans SET date_in = %s WHERE loan_id = %s",
                    (today_date, loan_id),
                )

        # One commit for all, so either all books returned or none
        connection.commit()

        # Fine late returns now, don't wait for nightly job
        # Each borrower only once even if returning 2 of their books
        borrowers_done = []
        for loan_id, isbn, title, card_id, due_date in loans:
            if card_id not in borrowers_done:
                borrowers_done.append(card_id)
                refresh_fines(connection, card_id=card_id)

        results = []
        with connection.cursor() as cursor:
            for loan_id, isbn, title, card_id, due_date in loans:
                days_late = (today_date - due_date).days
                if days_late < 0:
                    days_late = 0

                fine = get_fine(cursor, loan_id)
                results.append(
                    Returned(loan_id, isbn, title, card_id, due_date, today_date, days_late, fine)
                )

        connection.commit()
        return results
    except Exception:
        connection.rollback()
        raise
    finally:
        if own_connection:
            connection.close()

# Report checked out book as lost, returns Lost
# Book stays unavailable, not counted toward 3 book limit
# Fine stops growing on lost date, then it can be paid
# Raises LibraryError if loan can't be marked lost
def mark_lost(loan_id, connection=None):
    # Loan number must be whole number
    try:
        loan_id = int(loan_id)
    except ValueError:
        raise LibraryError(f"'{loan_id}' is not a loan number.")

    today_date = today()
    own_connection = connection is None
    if own_connection:
        connection = connect()

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    loan.isbn, book.title, loan.card_id,
                    loan.date_out, loan.due_date, loan.date_in,
                    loan.date_lost
                FROM book_loans AS loan
                JOIN book ON book.isbn = loan.isbn
                WHERE loan.loan_id = %s
                FOR UPDATE OF loan
                """,
                (loan_id,),
            )
            row = cursor.fetchone()
            if not row:
                raise LibraryError(f"There is no loan number {loan_id}.")

            isbn, title, card_id, date_out, due_date, date_in, date_lost = row
            if date_in is not None:
                raise LibraryError(
                    f'"{title}" was already returned on {date_in}, so it can\'t be reported lost.'
                )

            if date_lost is not None:
                raise LibraryError(f'"{title}" was already reported lost on {date_lost}.')

            if today_date < date_out:
                raise LibraryError(
                    f'"{title}" was checked out on {date_out}, so it can\'t be reported lost on {today_date}.'
                )

            cursor.execute(
                "UPDATE book_loans SET date_lost = %s WHERE loan_id = %s",
                (today_date, loan_id),
            )

        connection.commit()

        # Fine as of today, stops growing after this
        refresh_fines(connection, card_id=card_id)
        with connection.cursor() as cursor:
            fine = get_fine(cursor, loan_id)

        connection.commit()
        days_late = (today_date - due_date).days
        if days_late < 0:
            days_late = 0

        return Lost(loan_id, isbn, title, card_id, due_date, today_date, days_late, fine)
    except Exception:
        connection.rollback()
        raise
    finally:
        if own_connection:
            connection.close()
