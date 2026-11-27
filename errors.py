# errors.py
# Error type shared across program

# Raised when rule broken (3 book limit, duplicate SSN, unpaid fine)
class LibraryError(Exception):
    # Message written for librarian, shown as is
    # Other errors (crashes, bugs) use normal Python exceptions
    pass
