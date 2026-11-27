# fines.py
# Fines, calculated from loans at 0.25 dollars per late day

import datetime
from decimal import Decimal, InvalidOperation
from typing import NamedTuple

from clock import today
from db import connect
from errors import LibraryError

# Decimal means exact money math, float would give rounding errors
FINE_PER_DAY = Decimal("0.25")

# Result of refresh_fines, how many fine rows were added and changed
class FineRefresh(NamedTuple):
    created: int
    updated: int

# One borrower in grouped fines display
class FineSummary(NamedTuple):
    card_id: str
    borrower: str
    unpaid: Decimal
    paid: Decimal

# One fined book in payment screen
# date_in None means still out, date_lost None means not lost
class FineDetail(NamedTuple):
    loan_id: int
    isbn: str
    title: str
    due_date: datetime.date
    date_in: datetime.date
    date_lost: datetime.date
    fine_amt: Decimal
    paid: bool

# Formats 2.5 as $2.50
def dollars(amount):
    # :, adds thousands separator, .2f -> 2 decimal places
    return f"${amount:,.2f}"

# Late means returned after due date, or still out past due date
# Lost book stops being fined on lost date
# Query parts
# INSERT ... SELECT - adds one row per late loan
# COALESCE(a, b, c) - first value not NULL
# (return date, else lost date, else today)
# date - date - gives number of days
# %(name)s - named parameter filled in by Python
# ON CONFLICT (col) DO UPDATE - row for that loan exists, update instead of insert
# EXCLUDED - row we tried to insert
# WHERE after DO UPDATE - only update unpaid rows with changed amount
# (paid rows never touched, per assignment)
# RETURNING - hands back one value per row inserted or updated
# xmax = 0 is true for brand new row, false for updated row
REFRESH_SQL = """
    INSERT INTO fines (loan_id, fine_amt, paid)
    SELECT loan_id, days_late * %(rate)s, FALSE
    FROM (
        SELECT
            loan.loan_id,
            COALESCE(loan.date_in, loan.date_lost, %(today)s) - loan.due_date AS days_late
        FROM book_loans AS loan
        WHERE %(card_id)s::text IS NULL OR loan.card_id = %(card_id)s::text
    ) AS loans
    WHERE days_late > 0
    ON CONFLICT (loan_id) DO UPDATE
        SET fine_amt = EXCLUDED.fine_amt
        WHERE fines.paid = FALSE AND fines.fine_amt <> EXCLUDED.fine_amt
    RETURNING (xmax = 0) AS was_created
"""

# Create or update fines for all late loans, or one borrower's if card_id given
# Nightly job
# Returns FineRefresh(created, updated)
def refresh_fines(connection=None, card_id=None):
    own_connection = connection is None
    if own_connection:
        connection = connect()

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                REFRESH_SQL,
                {
                    "rate": FINE_PER_DAY,
                    "today": today(),
                    "card_id": card_id,
                },
            )
            rows = cursor.fetchall()

        connection.commit()

        # Each row is (was_created,), count True and False
        created = 0
        updated = 0
        for row in rows:
            was_created = row[0]
            if was_created:
                created += 1
            else:
                updated += 1

        return FineRefresh(created=created, updated=updated)
    except Exception:
        connection.rollback()
        raise
    finally:
        if own_connection:
            connection.close()

# One row per borrower, fines added up
# Borrowers owing nothing hidden unless include_paid = True
# include_paid also shows paid total
# Query parts
# SUM(x) FILTER (WHERE cond) - adds up only rows matching cond
# GROUP BY - one output row per borrower
# HAVING - filters after grouping, here keeps borrowers owing something
# COUNT(*) FILTER (...) - counts rows matching cond
def fine_summary(include_paid=False, card_id=None, connection=None):
    if include_paid:
        having = ""
    else:
        having = "HAVING COUNT(*) FILTER (WHERE NOT fine.paid) > 0"

    own_connection = connection is None
    if own_connection:
        connection = connect()

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT
                    loan.card_id,
                    borrower.bname,
                    COALESCE(SUM(fine.fine_amt) FILTER (WHERE NOT fine.paid), 0) AS unpaid,
                    COALESCE(SUM(fine.fine_amt) FILTER (WHERE fine.paid), 0) AS paid
                FROM fines AS fine
                JOIN book_loans AS loan ON loan.loan_id = fine.loan_id
                JOIN borrower ON borrower.card_id = loan.card_id
                WHERE (%(card_id)s::text IS NULL OR loan.card_id = %(card_id)s::text)
                GROUP BY loan.card_id, borrower.bname
                {having}
                ORDER BY unpaid DESC, loan.card_id
                """,
                {"card_id": card_id},
            )
            rows = cursor.fetchall()
    finally:
        if own_connection:
            connection.close()

    results = []
    for row in rows:
        results.append(FineSummary(*row))

    return results

# Unpaid fines of one borrower, one row per late book
def fine_details(card_id, connection=None):
    own_connection = connection is None
    if own_connection:
        connection = connect()

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    fine.loan_id, loan.isbn, book.title, loan.due_date, loan.date_in, loan.date_lost,
                    fine.fine_amt, fine.paid
                FROM fines AS fine
                JOIN book_loans AS loan ON loan.loan_id = fine.loan_id
                JOIN book ON book.isbn = loan.isbn
                WHERE loan.card_id = %s AND NOT fine.paid
                ORDER BY loan.due_date, fine.loan_id
                """,
                (card_id,),
            )
            rows = cursor.fetchall()
    finally:
        if own_connection:
            connection.close()

    results = []
    for row in rows:
        results.append(FineDetail(*row))

    return results

# Pay all of borrower's fines at once, returns amount paid
# Raises LibraryError if nothing to pay, fined book still out,
# or amount not full balance
def pay_fines(card_id, amount=None, connection=None):
    if card_id is None:
        card_id = ""

    card_id = card_id.strip().upper()
    own_connection = connection is None
    if own_connection:
        connection = connect()

    try:
        # Refresh amounts before payment
        refresh_fines(connection, card_id=card_id)
        with connection.cursor() as cursor:
            cursor.execute("SELECT bname FROM borrower WHERE card_id = %s", (card_id,))
            borrower = cursor.fetchone()
            if not borrower:
                raise LibraryError(f"No borrower with card id {card_id} exists.")

            # FOR UPDATE OF fine locks these fine rows so two payments can't collide
            # still_out is true when book not returned, not lost
            cursor.execute(
                """
                SELECT
                    fine.loan_id, fine.fine_amt, book.title,
                    (loan.date_in IS NULL AND loan.date_lost IS NULL) AS still_out
                FROM fines AS fine
                JOIN book_loans AS loan ON loan.loan_id = fine.loan_id
                JOIN book ON book.isbn = loan.isbn
                WHERE loan.card_id = %s AND NOT fine.paid
                ORDER BY fine.loan_id
                FOR UPDATE OF fine
                """,
                (card_id,),
            )
            unpaid = cursor.fetchall()
            if not unpaid:
                raise LibraryError(f"{borrower[0]} (card {card_id}) has no unpaid fines.")

            # Can't pay until book back
            # Lost counts as settled, never coming back
            still_out_titles = []
            for loan_id, fine_amt, title, still_out in unpaid:
                if still_out:
                    still_out_titles.append(f'"{title}"')

            if still_out_titles:
                raise LibraryError(
                    "Fines can't be paid while a fined book is still checked out. "
                    "Check these in first: " + "; ".join(still_out_titles)
                )

            total = Decimal("0")
            loan_ids = []
            for loan_id, fine_amt, title, still_out in unpaid:
                total += fine_amt
                loan_ids.append(loan_id)

            # No partial payments
            if amount is not None:
                # Accept things like "$3.25" or "1,000.00"
                cleaned = str(amount).replace("$", "").replace(",", "").strip()
                try:
                    given = Decimal(cleaned)
                except InvalidOperation:
                    raise LibraryError(f"'{amount}' is not a dollar amount.")

                if given != total:
                    raise LibraryError(
                        f"Partial payments aren't allowed. The full balance of "
                        f"{dollars(total)} must be paid at once."
                    )

            # ANY(list) -> matches any value in list
            cursor.execute(
                "UPDATE fines SET paid = TRUE WHERE loan_id = ANY(%s)",
                (loan_ids,),
            )

        connection.commit()
        return total
    except Exception:
        connection.rollback()
        raise
    finally:
        if own_connection:
            connection.close()
