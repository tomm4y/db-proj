# main.py
# Text menu, program librarian runs
# Only handles typing and printing, all rules live in other files

# menu 4 runs borrowers.main()

import datetime
import sys

import clock
from borrowers import main as add_borrower
from errors import LibraryError
from fines import dollars, fine_details, fine_summary, pay_fines, refresh_fines
from loans import check_in, checkout, find_loans, mark_lost
from search import PAGE_SIZE, print_results, search, shorten

MENU = """
LIBRARY SYSTEM
  1. Search for a book
  2. Check out a book
  3. Check in books
  4. Add a new borrower
  5. View fines
  6. Pay a borrower's fines
  7. Update fines now
  8. Pretend today is a different date (for demos)
  9. Mark a book as lost
  0. Quit
"""

# Reads one line, spaces trimmed
def ask(prompt):
    return input(prompt).strip()

# Asks y/n question, True for y or yes
def yes(prompt):
    answer = ask(prompt + " (y/n): ").lower()
    if answer == "y" or answer == "yes":
        return True

    return False

# Show checked out books matching search, 25 per page, pick up to `max_choices`
# Returns chosen loans, empty list if cancelled or input was wrong
def choose_loans(prompt, max_choices):
    text = ask("Find the book by ISBN, card id or borrower name (Enter for all): ")
    loans = find_loans(text)
    if not loans:
        print("No checked-out books match.")
        return []

    # shown is how many loans printed so far
    shown = 0
    while True:
        page = loans[shown:shown + PAGE_SIZE]
        print(f"{'NO':>3}  {'ISBN':<13}  {'TITLE':<36}  {'BORROWER':<22}  {'CARD':<8}  DUE")
        for number, loan in enumerate(page, start=shown + 1):
            print(
                f"{number:>3}  {loan.isbn:<13}  {shorten(loan.title, 36):<36}  "
                f"{loan.borrower[:22]:<22}  {loan.card_id:<8}  {loan.due_date}"
            )

        shown += len(page)
        more_pages = shown < len(loans)
        if more_pages:
            print(f"Showing {shown} of {len(loans)}.")
            choice = ask(prompt + " Type n for the next page: ")
        else:
            choice = ask(prompt + ": ")

        # n -> show next page, anything else ends loop
        if choice.lower() == "n" and more_pages:
            continue

        break

    # Enter with nothing typed means cancel
    if choice == "":
        return []

    # Turn "1, 3" into [1, 3]
    numbers = []
    for part in choice.replace(" ", "").split(","):
        if part == "":
            continue

        if not part.isdigit():
            print(f"Please type numbers from 1 to {shown}, separated by commas.")
            return []

        numbers.append(int(part))

    # Only numbers on screen allowed
    for number in numbers:
        if number < 1 or number > shown:
            print(f"Please type numbers from 1 to {shown}, separated by commas.")
            return []

    if len(numbers) > max_choices:
        print(f"Please choose at max_choices {max_choices}.")
        return []

    chosen = []
    for number in numbers:
        chosen.append(loans[number - 1])

    return chosen

# Menu 1, search
def search_books():
    text = ask("Search by ISBN, title or author: ")
    print_results(search(text))

# Menu 2, check out
def checkout_book():
    print("Tip: use option 1 first to find a book's ISBN.")
    isbn = ask("ISBN: ")
    card_id = ask("Borrower card id (for example ID000001): ")
    try:
        loan = checkout(isbn, card_id)
    except LibraryError as error:
        print(f"Could not check out: {error}")
        return

    print(f'Checked out "{loan.title}" to {loan.borrower} ({loan.card_id}).')
    print(f"Due back on {loan.due_date}.")

# Menu 3, check in 1 to 3 books
def check_in_books():
    chosen = choose_loans("Numbers to check in (up to 3, like 1,3), or Enter to cancel", 3)
    if not chosen:
        return

    loan_ids = []
    for loan in chosen:
        loan_ids.append(loan.loan_id)

    try:
        returned = check_in(loan_ids)
    except LibraryError as error:
        print(f"Could not check in: {error}")
        return

    for item in returned:
        print(f'Checked in "{item.title}" ({item.card_id}).')
        if item.days_late > 0:
            print(f"  It was {item.days_late} day(s) late. Fine: {dollars(item.fine)}")

# Menu 9, report checked out book lost
def mark_book_lost():
    chosen = choose_loans("Number of the book that was lost, or Enter to cancel", 1)
    if not chosen:
        return

    loan = chosen[0]
    print(f'"{loan.title}" is checked out to {loan.borrower} ({loan.card_id}).')

    # Confirm first, mistake here can't be undone from menu
    if not yes("Mark it as lost? This can't be undone here."):
        print("Nothing changed.")
        return

    try:
        lost = mark_lost(loan.loan_id)
    except LibraryError as error:
        print(f"Could not mark as lost: {error}")
        return

    print(f'Marked "{lost.title}" as lost on {lost.date_lost}.')
    if lost.fine:
        print(f"  Late fine: {dollars(lost.fine)}. It will not grow any more and can now be paid.")
    else:
        print("  It was not late, so there is no fine.")

# Menu 5, fines grouped by borrower
def view_fines():
    include_paid = yes("Include fines that are already paid?")

    # Bring amounts up to date before showing them
    refresh_fines()
    rows = fine_summary(include_paid=include_paid)
    if not rows:
        print("No fines to show.")
        return

    header = f"{'CARD':<8}  {'BORROWER':<28}  {'UNPAID':>9}"
    if include_paid:
        header += f"  {'PAID':>9}"

    print(header)
    for row in rows:
        line = f"{row.card_id:<8}  {row.borrower[:28]:<28}  {dollars(row.unpaid):>9}"
        if include_paid:
            line += f"  {dollars(row.paid):>9}"

        print(line)

# Menu 6, pay one borrower's full balance
def pay_borrower_fines():
    card_id = ask("Borrower card id: ").upper()
    refresh_fines(card_id=card_id)
    details = fine_details(card_id)
    if not details:
        print("That borrower has no unpaid fines (or the card id doesn't exist).")
        return

    # List each fined book with its status, add up total
    total = 0
    for item in details:
        if item.date_lost:
            status = "LOST"
        elif item.date_in:
            status = "returned"
        else:
            status = "STILL OUT"

        print(f'  "{item.title[:40]}"  due {item.due_date}  {status}  {dollars(item.fine_amt)}')
        total += item.fine_amt

    print(f"Total owed: {dollars(total)}")

    # Full amount only, partial payment not allowed
    if not yes(f"Collect the full {dollars(total)} now?"):
        print("No payment taken.")
        return

    try:
        paid = pay_fines(card_id, amount=total)
    except LibraryError as error:
        print(f"Could not take payment: {error}")
        return

    print(f"Payment of {dollars(paid)} recorded. All fines for {card_id} are cleared.")

# Menu 7, run fines refresh now
def update_fines():
    result = refresh_fines()
    print(f"Fines updated: {result.created} created, {result.updated} changed.")

# Menu 8, change today's date for demos
def pretend_date():
    text = ask("New date (YYYY-MM-DD), or Enter to use the real date: ")
    if text == "":
        clock.pretend_today_is(None)
    else:
        try:
            clock.pretend_today_is(datetime.date.fromisoformat(text))
        except ValueError:
            print("That isn't a date in the form YYYY-MM-DD.")
            return

    print(f"The library's date is now {clock.today()}.")

# Menu number -> function to run
ACTIONS = {
    "1": search_books,
    "2": checkout_book,
    "3": check_in_books,
    "4": add_borrower,
    "5": view_fines,
    "6": pay_borrower_fines,
    "7": update_fines,
    "8": pretend_date,
    "9": mark_book_lost,
}

# Menu loop, runs until Quit
def main():
    # Avoid crash when console can't show title character
    sys.stdout.reconfigure(errors="replace")
    while True:
        print(MENU)
        print(f"Today: {clock.today()}")
        try:
            choice = ask("Choose an option: ")
            if choice == "0":
                break

            action = ACTIONS.get(choice)
            if action is None:
                print("Please choose one of the numbers in the menu.")
                continue

            print()
            action()
        except (EOFError, KeyboardInterrupt):
            # Ctrl+D or Ctrl+C ends program cleanly
            print()
            break

    print("Goodbye.")

if __name__ == "__main__":
    main()
