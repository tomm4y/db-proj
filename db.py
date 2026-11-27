# db.py
# Opens PostgreSQL connection, used by every other file

import os
import sys

# psycopg is PostgreSQL driver, only third party module in project
import psycopg

# Connection string format: key=value pairs, or postgresql://user:password@host:port/dbname
# Default -> local database named library, logged in as current OS user
# Set environment variable LIBRARY_DB to override, like:
# postgresql://user:password@localhost:5432/library
DEFAULT_CONNECTION = "dbname=library"

# Returns open connection, exits with message if it fails
def connect():
    # Use LIBRARY_DB if set, else default
    connection_string = os.environ.get("LIBRARY_DB", DEFAULT_CONNECTION)
    try:
        return psycopg.connect(connection_string)
    except psycopg.OperationalError as error:
        # Print readable message instead of long traceback
        sys.exit(
            "Couldn't connect to the database.\n"
            f"  Tried: {connection_string}\n"
            f"  Reason: {str(error).strip()}\n"
            "  Make sure PostgreSQL is running and the 'library' database exists,\n"
            "  or set LIBRARY_DB to the right connection string."
        )
