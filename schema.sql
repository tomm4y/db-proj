-- schema.sql
-- Creates every table for library database (PostgreSQL)
-- Running this file wipes and recreates all tables

-- Keyword cheat sheet:
-- PRIMARY KEY - value unique and required, identifies one row
-- NOT NULL - value required, blank (NULL) not allowed
-- UNIQUE - no two rows can share this value
-- REFERENCES t (c) - foreign key, value must already exist in table t column c
-- CHECK (condition) - row rejected if condition is false
-- DEFAULT x - value used when none is given
-- VARCHAR(n) - text up to n characters
-- TEXT - text of any length
-- INTEGER - whole number
-- DATE - calendar date, no time
-- BOOLEAN - TRUE or FALSE
-- NUMERIC(10, 2) - exact decimal, 10 digits total, 2 after point

-- Format: DROP TABLE IF EXISTS table1, table2 CASCADE
-- IF EXISTS means no error on first run, CASCADE also drops anything depending on them
DROP TABLE IF EXISTS fines, book_loans, book_authors, borrower, authors, book CASCADE;

-- One row per book
CREATE TABLE book (
    isbn VARCHAR(13) PRIMARY KEY,
    title TEXT NOT NULL
);

-- One row per author
CREATE TABLE authors (
    author_id INTEGER PRIMARY KEY,
    name TEXT NOT NULL
);

-- Links books to authors (many to many)
-- One row per real book-author pair
-- 28 books have no author so they have no row here, search needs LEFT JOIN to keep them
CREATE TABLE book_authors (
    author_id INTEGER NOT NULL REFERENCES authors (author_id),
    isbn VARCHAR(13) NOT NULL REFERENCES book (isbn),

    -- Format: PRIMARY KEY (col1, col2) - combination of both columns unique
    PRIMARY KEY (author_id, isbn)
);

-- One row per library card holder
CREATE TABLE borrower (
    -- Format: CHECK (column ~ 'regex') - ~ means matches pattern
    -- ^ID[0-9]{6}$ means starts with ID, then exactly 6 digits, then ends (ID000001)
    card_id VARCHAR(8) PRIMARY KEY
        CHECK (card_id ~ '^ID[0-9]{6}$'),

    -- UNIQUE -> one card per person
    -- Pattern is 3 digits, dash, 2 digits, dash, 4 digits (123-45-6789)
    ssn VARCHAR(11) NOT NULL UNIQUE
        CHECK (ssn ~ '^[0-9]{3}-[0-9]{2}-[0-9]{4}$'),

    -- btrim removes spaces from both ends, so all-space name is rejected
    bname TEXT NOT NULL
        CHECK (btrim(bname) <> ''),

    address TEXT NOT NULL
        CHECK (btrim(address) <> ''),

    -- No NOT NULL, phone optional
    phone VARCHAR(20)
);

-- One row per checkout
-- date_in stays NULL while book is still out
-- date_lost is extra column, set when librarian reports book lost
-- A lost loan never gets date_in
CREATE TABLE book_loans (
    -- GENERATED ALWAYS AS IDENTITY means database numbers rows 1, 2, 3 by itself
    loan_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    isbn VARCHAR(13) NOT NULL REFERENCES book (isbn),
    card_id VARCHAR(8) NOT NULL REFERENCES borrower (card_id),
    date_out DATE NOT NULL,
    due_date DATE NOT NULL,
    date_in DATE,
    date_lost DATE,

    -- Table level CHECKs can compare columns in same row
    CHECK (due_date >= date_out),

    -- date_in empty (still out) or not before checkout day
    CHECK (date_in IS NULL OR date_in >= date_out),

    -- date_lost empty or not before checkout day, and lost book never returned
    CHECK (date_lost IS NULL OR (date_lost >= date_out AND date_in IS NULL))
);

-- Format: CREATE UNIQUE INDEX name ON table (column) WHERE condition
-- Unique only among rows matching WHERE, so each book can have just one open loan
-- Code checks first to give friendly message, this index is safety net
-- when two librarians check out same book at same moment
CREATE UNIQUE INDEX one_active_loan_per_book ON book_loans (isbn) WHERE date_in IS NULL;

-- One row per late loan
-- NUMERIC(10, 2) is exact money math, FLOAT would give rounding errors
CREATE TABLE fines (
    -- Primary key also foreign key, so each loan has at most one fine
    loan_id INTEGER PRIMARY KEY REFERENCES book_loans (loan_id),
    fine_amt NUMERIC(10, 2) NOT NULL CHECK (fine_amt >= 0),
    paid BOOLEAN NOT NULL DEFAULT FALSE
);
