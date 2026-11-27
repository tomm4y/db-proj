CREATE TABLE book (
    isbn VARCHAR(13) PRIMARY KEY,
    title TEXT NOT NULL
);

CREATE TABLE authors (
    author_id INTEGER PRIMARY KEY,
    name TEXT NOT NULL
);

CREATE TABLE book_authors (
    isbn VARCHAR(13) REFERENCES book(isbn),
    author_id INTEGER REFERENCES authors(author_id),
    PRIMARY KEY (isbn, author_id)
);

CREATE TABLE borrower (
    card_id VARCHAR(20) PRIMARY KEY,
    ssn VARCHAR(11) UNIQUE NOT NULL,
    bname TEXT NOT NULL,
    address TEXT NOT NULL,
    phone VARCHAR(20)
);

CREATE TABLE book_loans (
    loan_id SERIAL PRIMARY KEY,
    isbn VARCHAR(13) NOT NULL REFERENCES book(isbn),
    card_id VARCHAR(20) NOT NULL REFERENCES borrower(card_id),
    date_out DATE NOT NULL DEFAULT CURRENT_DATE,
    due_date DATE NOT NULL DEFAULT (CURRENT_DATE + 14),
    date_in DATE
);

CREATE TABLE fines (
    loan_id INTEGER PRIMARY KEY REFERENCES book_loans(loan_id),
    fine_amt DECIMAL(10,2) NOT NULL,
    paid BOOLEAN NOT NULL DEFAULT FALSE
);