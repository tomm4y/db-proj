import csv
import re

def normalize_name(name):
    # Trim whitespace, standardize simple casing, preserve existing mixed-case names.
    name = " ".join(name.split())
    words = []
    for word in name.split(" "):
        if word.isupper() or word.islower():
            word = word.title()
        if word.casefold() in {"jr.", "sr.", "ii", "iii", "iv", "ph.d.", "phd"}:
            word = {"jr.": "Jr.", "sr.": "Sr.", "ii": "II", "iii": "III",
                    "iv": "IV", "ph.d.": "Ph.D.", "phd": "Ph.D."}[word.casefold()]
        words.append(word)
    return " ".join(words)

def author_key(name):
    # Compare author names without differences in punctuation or whitespace.
    return re.sub(r"[\W_]+", "", name).casefold()

# Recognize suffixes and academic/professional credentials, with optional periods.
SUFFIX = r"(?:Ph\.?D\.?|D\.?D\.?|R\.?D\.?|Jr\.?|Sr\.?|III|IV|II)"
SUFFIX_AT_START = re.compile(rf"^({SUFFIX})(?=\s|$)\s*", re.IGNORECASE)
SUFFIX_ANYWHERE = re.compile(rf"(?<!\w)({SUFFIX})(?!\w)", re.IGNORECASE)
SUFFIX_FORMAT = {"jr": "Jr.", "sr": "Sr.", "phd": "Ph.D.", "dd": "D.D.", "rd": "R.D.", "ii": "II", "iii": "III", "iv": "IV"}

def fix_suffix(name):
    # Move suffixes/credentials to the end, regardless of where they appear.
    found = []

    def collect(match):
        key = re.sub(r"[^a-z]", "", match.group().lower())
        if key in SUFFIX_FORMAT:
            found.append(SUFFIX_FORMAT[key])
            return " "
        return match.group()

    name = SUFFIX_ANYWHERE.sub(collect, name)
    name = " ".join(name.replace(",", " ").split())
    return " ".join([name] + found).strip()

def split_authors(field):
    # The source separates authors with commas but sometimes puts suffixes
    # before a name or between its first/last names.
    parts = [part.strip() for part in field.split(",") if part.strip()]
    names = []
    leading_suffixes = []

    for part in parts:
        is_suffix = SUFFIX_AT_START.fullmatch(part) is not None
        begins_suffix = SUFFIX_AT_START.match(part) is not None

        if is_suffix:
            if names and not leading_suffixes:
                names[-1] += " " + part  # John Smith, Jr.
            else:
                leading_suffixes.append(part)  # Jr., John Smith
        elif begins_suffix and names and not leading_suffixes:
            names[-1] += " " + part  # Walter, Sr. Scott
        else:
            if leading_suffixes:
                part = " ".join(leading_suffixes + [part])
                leading_suffixes.clear()
            names.append(part)

    # Preserve a suffix-only field if no person followed it.
    if leading_suffixes:
        names.append(" ".join(leading_suffixes))
    return [normalize_name(fix_suffix(name)) for name in names]


# books output file
with open("books-1.csv", "r", newline="") as file:
    reader = csv.reader(file)
    next(reader)

    with open("books.csv", "w", newline="") as output_file:
        writer = csv.writer(output_file)
        for row in reader:
            isbn = row[1].strip()
            title = row[2].strip().title()
            if title.isupper():
                title = title.title()
            writer.writerow([isbn, title])

# authors output file
authors = {}
with open("books-1.csv", "r", newline="") as file:
    reader = csv.reader(file)
    next(reader)
    for row in reader:
        for name in split_authors(row[3]):
            key = author_key(name)
            if key not in authors:
                authors[key] = (len(authors) + 1, name)

with open("authors.csv", "w", newline="") as output_file:
    writer = csv.writer(output_file)
    for author_id, name in authors.values():
        writer.writerow([author_id, name])

# book_authors output file
seen_pairs = set()
with open("books-1.csv", "r", newline="") as file:
    reader = csv.reader(file)
    next(reader)
    with open("book_authors.csv", "w", newline="") as output_file:
        writer = csv.writer(output_file)
        for row in reader:
            isbn = row[1].strip()
            for name in split_authors(row[3]):
                author_id = authors[author_key(name)][0]
                pair = (isbn, author_id)
                if pair not in seen_pairs:
                    writer.writerow([isbn, author_id])
                    seen_pairs.add(pair)

# borrowers output file
with open("borrowers-og.csv", "r", newline="") as file:
    reader = csv.reader(file)
    next(reader)
    with open("borrowers.csv", "w", newline="") as output_file:
        writer = csv.writer(output_file)
        for row in reader:
            card_id = row[0].strip()
            ssn = row[1].strip()
            full_name = normalize_name(row[2] + " " + row[3])
            address = row[5].strip() + ", " + row[6].strip() + ", " + row[7].strip()
            phone = row[8].strip()
            writer.writerow([card_id, ssn, full_name, address, phone])