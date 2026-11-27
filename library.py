from database import connect


def search(query):
    query = query.strip()

    if len(query) in (10, 13) and query[:-1].isdigit() and (
        query[-1].isdigit() or query[-1].upper() == "X"
    ):
        condition = "b.isbn = %s"
        params = [query.upper()]
    else:
        terms = query.split()
        conditions = []
        params = []

        for term in terms:
            conditions.append("""
                (
                    b.isbn ILIKE %s
                    OR b.title ILIKE %s
                    OR EXISTS (
                        SELECT 1
                        FROM book_authors ba2
                        JOIN authors a2
                            ON ba2.author_id = a2.author_id
                        WHERE ba2.isbn = b.isbn
                        AND a2.name ILIKE %s
                    )
                )
            """)

            pattern = f"%{term}%"
            params.extend([pattern, pattern, pattern])

        condition = " AND ".join(conditions) or "TRUE"

    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute(f"""
                SELECT
                    b.isbn,
                    b.title,
                    COALESCE(
                        STRING_AGG(DISTINCT a.name, ', '),
                        'Unknown'
                    ) AS authors,
                    CASE
                        WHEN EXISTS (
                            SELECT 1
                            FROM book_loans bl
                            WHERE bl.isbn = b.isbn
                            AND bl.date_in IS NULL
                        ) THEN 'OUT'
                        ELSE 'IN'
                    END AS status
                FROM book b
                LEFT JOIN book_authors ba
                    ON b.isbn = ba.isbn
                LEFT JOIN authors a
                    ON ba.author_id = a.author_id
                WHERE {condition}
                GROUP BY b.isbn, b.title
                ORDER BY b.title;
            """, params)

            return cur.fetchall()


def checkout(isbn, card_id):
    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT card_id FROM borrower
                WHERE card_id = %s
                FOR UPDATE
            """, (card_id,))

            if not cur.fetchone():
                return "Error: Borrower does not exist."

            cur.execute("""
                SELECT isbn FROM book
                WHERE isbn = %s
                FOR UPDATE
            """, (isbn,))

            if not cur.fetchone():
                return "Error: Book does not exist."

            cur.execute("""
                SELECT loan_id FROM book_loans
                WHERE isbn = %s AND date_in IS NULL
            """, (isbn,))

            if cur.fetchone():
                return "Error: Book is already checked out."

            cur.execute("""
                SELECT COUNT(*) FROM book_loans
                WHERE card_id = %s AND date_in IS NULL
            """, (card_id,))

            if cur.fetchone()[0] >= 3:
                return "Error: Borrower already has 3 active loans."

            update_fines(cur, card_id)

            cur.execute("""
                SELECT f.loan_id
                FROM fines f
                JOIN book_loans bl ON f.loan_id = bl.loan_id
                WHERE bl.card_id = %s AND f.paid = FALSE
            """, (card_id,))

            if cur.fetchone():
                return "Error: Borrower has unpaid fines."

            cur.execute("""
                INSERT INTO book_loans
                    (isbn, card_id, date_out, due_date)
                VALUES (%s, %s, CURRENT_DATE, CURRENT_DATE + 14)
                RETURNING loan_id, due_date
            """, (isbn, card_id))

            loan_id, due_date = cur.fetchone()

            return f"Checkout successful. Loan ID: {loan_id}, Due date: {due_date}"


def search_loans(query):
    pattern = f"%{query.strip()}%"

    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT
                    bl.loan_id,
                    bl.isbn,
                    b.title,
                    bl.card_id,
                    br.bname,
                    bl.date_out,
                    bl.due_date
                FROM book_loans bl
                JOIN book b ON bl.isbn = b.isbn
                JOIN borrower br ON bl.card_id = br.card_id
                WHERE bl.date_in IS NULL
                AND (
                    bl.isbn ILIKE %s
                    OR bl.card_id ILIKE %s
                    OR br.bname ILIKE %s
                )
                ORDER BY bl.loan_id
            """, (pattern, pattern, pattern))

            return cur.fetchall()


def checkin(loan_ids):
    if not 1 <= len(loan_ids) <= 3:
        return "Error: Select between 1 and 3 loans."

    if len(loan_ids) != len(set(loan_ids)):
        return "Error: Duplicate loan IDs."

    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT loan_id
                FROM book_loans
                WHERE loan_id = ANY(%s)
                AND date_in IS NULL
                FOR UPDATE
            """, (loan_ids,))

            if len(cur.fetchall()) != len(loan_ids):
                return "Error: Invalid or already returned loan."

            cur.execute("""
                UPDATE book_loans
                SET date_in = CURRENT_DATE
                WHERE loan_id = ANY(%s)
            """, (loan_ids,))

            return f"Successfully checked in {cur.rowcount} book(s)."


def add_borrower(ssn, bname, address, phone=None):
    ssn = (ssn or "").strip()
    bname = (bname or "").strip()
    address = (address or "").strip()

    if not ssn or not bname or not address:
        return "Error: SSN, name, and address are required."

    with connect() as conn:
        with conn.cursor() as cur:
            # Lock the table while generating the next card ID.
            cur.execute("LOCK TABLE borrower IN SHARE ROW EXCLUSIVE MODE")

            cur.execute("""
                SELECT card_id FROM borrower
                WHERE REPLACE(ssn, '-', '') = REPLACE(%s, '-', '')
            """, (ssn,))

            if cur.fetchone():
                return "Error: Borrower with this SSN already exists."

            cur.execute("""
                SELECT MAX(CAST(SUBSTRING(card_id FROM 3) AS INTEGER))
                FROM borrower
            """)

            last_id = cur.fetchone()[0] or 0
            card_id = f"ID{last_id + 1:06d}"

            cur.execute("""
                INSERT INTO borrower
                    (card_id, ssn, bname, address, phone)
                VALUES (%s, %s, %s, %s, %s)
            """, (card_id, ssn, bname, address, phone))

            return f"Borrower created successfully. Card ID: {card_id}"


def update_fines(cur, card_id=None):
    # Use the return date for returned books, otherwise use today's date.
    cur.execute("""
        INSERT INTO fines (loan_id, fine_amt, paid)
        SELECT loan_id, (COALESCE(date_in, CURRENT_DATE) - due_date) * 0.25, FALSE
        FROM book_loans
        WHERE COALESCE(date_in, CURRENT_DATE) > due_date
        AND (%s::text IS NULL OR card_id = %s)
        ON CONFLICT (loan_id)
        DO UPDATE SET fine_amt = EXCLUDED.fine_amt
        WHERE fines.paid = FALSE
        AND fines.fine_amt <> EXCLUDED.fine_amt
    """, (card_id, card_id))
    return cur.rowcount


def refresh_fines():
    with connect() as conn:
        with conn.cursor() as cur:
            count = update_fines(cur)
            return f"Fines refreshed. Records updated: {count}"


def get_fines(include_paid=False):
    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT
                    br.card_id,
                    br.bname,
                    SUM(f.fine_amt) AS total_fines
                FROM fines f
                JOIN book_loans bl
                    ON f.loan_id = bl.loan_id
                JOIN borrower br
                    ON bl.card_id = br.card_id
                WHERE (%s OR f.paid = FALSE)
                GROUP BY br.card_id, br.bname
                ORDER BY br.card_id
            """, (include_paid,))

            return cur.fetchall()


def pay_fines(card_id):
    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT card_id FROM borrower
                WHERE card_id = %s
                FOR UPDATE
            """, (card_id,))

            if not cur.fetchone():
                return "Error: Borrower does not exist."

            update_fines(cur, card_id)

            cur.execute("""
                SELECT f.loan_id
                FROM fines f
                JOIN book_loans bl
                    ON f.loan_id = bl.loan_id
                WHERE bl.card_id = %s
                AND f.paid = FALSE
                AND bl.date_in IS NULL
            """, (card_id,))

            if cur.fetchone():
                return "Error: Return overdue books before paying fines."

            cur.execute("""
                SELECT COALESCE(SUM(f.fine_amt), 0)
                FROM fines f
                JOIN book_loans bl
                    ON f.loan_id = bl.loan_id
                WHERE bl.card_id = %s
                AND f.paid = FALSE
            """, (card_id,))

            total = cur.fetchone()[0]

            if total == 0:
                return "No outstanding fines."

            cur.execute("""
                UPDATE fines
                SET paid = TRUE
                WHERE paid = FALSE
                AND loan_id IN (
                    SELECT loan_id FROM book_loans
                    WHERE card_id = %s
                    AND date_in IS NOT NULL
                )
            """, (card_id,))

            return f"Payment successful. Total paid: ${total:.2f}"

if __name__ == "__main__":
    query = input("Search for a book: ")
    results = search(query)

    print("ISBN | TITLE | AUTHORS | STATUS")

    for row in results:
        print(" | ".join(map(str, row)))

    print(f"\nTotal results: {len(results)}")
