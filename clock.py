# clock.py
# Today's date for whole program, can be overridden for demos
# Lets late books and fines be shown without waiting days

import datetime

# None means use real date
_pretend_date = None

# Returns today's date, or demo date if one was set
def today():
    if _pretend_date is not None:
        return _pretend_date

    return datetime.date.today()

# Sets demo date, None goes back to real date
def pretend_today_is(new_date):
    # global -> change variable above, not new local one
    global _pretend_date
    _pretend_date = new_date
