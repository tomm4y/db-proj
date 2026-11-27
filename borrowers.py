# borrowers.py
# Creating new library card holders

import re

from db import connect
from errors import LibraryError

# Same format as existing ids (ID000001, ID000002)
# {:06d} means whole number padded with zeros to 6 digits
CARD_ID_FORMAT = "ID{:06d}"

# Trims spaces, fixes all-caps or all-lowercase names
def clean_name(name):
    if name is None:
        name = ""

    # split() with no argument splits on any whitespace and drops empty pieces
    # join puts single spaces back, so repeated spaces collapse
    name = " ".join(name.split())
    if name == "":
        raise LibraryError("Name is required.")

    words = []
    for word in name.split(" "):
        # Mixed case (McCaffrey, O'Neill) probably right already
        # only fix all-caps or all-lowercase words, same rule used for names in the data files
        if word.isupper() or word.islower():
            word = word.title()

        words.append(word)

    return " ".join(words)

# Checks 9 digits, returns 123-45-6789 format
def clean_ssn(ssn):
    if ssn is None:
        ssn = ""

    # Regex [\s-] matches any whitespace or dash, removed so only digits left
    digits = re.sub(r"[\s-]", "", ssn)
    if digits == "":
        raise LibraryError("SSN is required.")

    # fullmatch -> whole text must match, [0-9]{9} means exactly 9 digits
    if not re.fullmatch(r"[0-9]{9}", digits):
        raise LibraryError("SSN must be 9 digits, like 123-45-6789.")

    # Same layout as existing borrowers
    # digits[:3] is first 3, digits[3:5] next 2, digits[5:] rest
    return f"{digits[:3]}-{digits[3:5]}-{digits[5:]}"

# Trims spaces, address required
def clean_address(address):
    if address is None:
        address = ""

    address = " ".join(address.split())
    if address == "":
        raise LibraryError("Address is required.")

    return address

# Phone optional, returns (469) 555-0101 format
def clean_phone(phone):
    # Phone optional, blank stored as NULL (None)
    if phone is None:
        return None

    if phone.strip() == "":
        return None

    # \D matches any non-digit, removed
    digits = re.sub(r"\D", "", phone)

    # Allow leading country code 1
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]

    if len(digits) != 10:
        raise LibraryError("Phone must have 10 digits, like (469) 904-1438.")

    return f"({digits[:3]}) {digits[3:6]}-{digits[6:]}"

# Highest existing card id + 1, same format
def next_card_id(cursor):
    # substring(card_id FROM 3) drops "ID", ::int turns "001000" into 1000
    # MAX is highest existing number, +1 gives next one
    # COALESCE(x, 0) -> use 0 if table empty
    cursor.execute(
        "SELECT COALESCE(MAX(substring(card_id FROM 3)::int), 0) + 1 FROM borrower"
    )
    number = cursor.fetchone()[0]
    return CARD_ID_FORMAT.format(number)

# Add borrower, return new card id
# Raises LibraryError if refused (missing field, bad format, duplicate SSN)
def create_borrower(name, ssn, address, phone=None, connection=None):
    name = clean_name(name)
    ssn = clean_ssn(ssn)
    address = clean_address(address)
    phone = clean_phone(phone)

    # Use caller's connection if given (tests do), else open and close our own
    own_connection = connection is None
    if own_connection:
        connection = connect()

    try:
        with connection.cursor() as cursor:
            # One new borrower at once, ids never repeat
            # SHARE ROW EXCLUSIVE still allows reads from other sessions
            cursor.execute("LOCK TABLE borrower IN SHARE ROW EXCLUSIVE MODE")

            # One card per person
            cursor.execute("SELECT card_id FROM borrower WHERE ssn = %s", (ssn,))
            existing = cursor.fetchone()
            if existing:
                # Show last 4 digits only
                raise LibraryError(
                    f"A borrower with SSN ***-**-{ssn[-4:]} already has a library card "
                    f"({existing[0]}). Each person can have only one card."
                )

            card_id = next_card_id(cursor)

            # %s is placeholder, driver fills in values safely (stops SQL injection)
            cursor.execute(
                "INSERT INTO borrower (card_id, ssn, bname, address, phone) "
                "VALUES (%s, %s, %s, %s, %s)",
                (card_id, ssn, name, address, phone),
            )

        # Save, this also releases table lock
        connection.commit()
        return card_id
    except Exception:
        # Undo anything half done, then pass error up
        connection.rollback()
        raise
    finally:
        # Runs on success and on error
        if own_connection:
            connection.close()

# Asks questions at keyboard, menu option 4
def main():
    print("New borrower (name, SSN and address are required)")
    name = input("Name: ")
    ssn = input("SSN: ")
    address = input("Address (street, city, state): ")
    phone = input("Phone (optional): ")
    try:
        card_id = create_borrower(name, ssn, address, phone)
    except LibraryError as error:
        print(f"Could not create the borrower: {error}")
        return

    print(f"Created the borrower. Card id: {card_id}")

if __name__ == "__main__":
    main()
