# TEMPORARY, full Word doc -> PDF to be made later. This is set up instructions
run inside the unzipped library_system folder

1. Install PostgreSQL 16 (skip if installed, remember postgres password, winget uses "postgres" as default)

  winget install PostgreSQL.PostgreSQL.16

2. Install the Python driver

  py -m pip install -r requirements.txt

3. Create the empty database (once, will ask for password)

  "/c/Program Files/PostgreSQL/16/bin/psql.exe" -U postgres -c "CREATE DATABASE library;"

4. Set the connection (once per Git Bash window, replace YOURPASSWORD)
  
  export LIBRARY_DB="postgresql://postgres:YOURPASSWORD@localhost:5432/library"

5. Load the data (wipes and rebuilds everything, should end with "Database ready.")
  
  py setup_db.py

6. Run the menu
  
  py main.py


Note!!
- On macOS or Linux use python3 instead of py, and "createdb library" for step 3
- Run steps 5 and 6 from same window as step 4 or connection setting lost
- Keep the data/ folder next to the .py files