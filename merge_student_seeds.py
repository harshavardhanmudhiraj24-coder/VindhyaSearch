
from pathlib import Path
from urllib.parse import urlsplit


STUDENT_FILE = Path("data/student_seeds.txt")
ORIGINAL_FILE = Path("data/seeds.txt")
BACKUP_FILE = Path("data/student_seeds.before_merge.txt")

RGUKT_URLS = [
    # Telangana
    "https://www.rgukt.ac.in/",
    "https://www.rgukt.ac.in/admissions.html",

    # Andhra Pradesh
    "https://www.rgukt.in/",
    "https://admissions.rgukt.in/",
    "https://rguktn.ac.in/",
    "https://rguktrkv.ac.in/",
    "https://rguktong.ac.in/",
    "https://rguktsklm.ac.in/",
    "https://examcell.rguktsklm.ac.in/",
]


def is_url(line):
    try:
        parsed = urlsplit(line)
        return (
            parsed.scheme in ("http", "https")
            and bool(parsed.hostname)
        )
    except ValueError:
        return False


def merge():
    if not STUDENT_FILE.exists():
        raise FileNotFoundError(STUDENT_FILE)

    if not ORIGINAL_FILE.exists():
        raise FileNotFoundError(ORIGINAL_FILE)

    if BACKUP_FILE.exists():
        raise FileExistsError(
            f"Backup already exists: {BACKUP_FILE}"
        )

    student_text = STUDENT_FILE.read_text(encoding="utf-8")
    original_text = ORIGINAL_FILE.read_text(encoding="utf-8")

    # Preserve the original student file.
    BACKUP_FILE.write_text(student_text, encoding="utf-8")

    output = []
    seen = set()

    def add_url(url):
        if url not in seen:
            seen.add(url)
            output.append(url)
            return True
        return False

    # Keep existing student comments and URLs.
    for line in student_text.splitlines():
        stripped = line.strip()

        if not stripped or stripped.startswith("#"):
            output.append(line)
        elif is_url(stripped):
            add_url(stripped)

    # Add unique URLs from the original collection.
    output.extend([
        "",
        "# Additional approved sources from original seeds",
    ])

    original_added = 0

    for line in original_text.splitlines():
        stripped = line.strip()

        if is_url(stripped):
            if add_url(stripped):
                original_added += 1

    # Add public RGUKT university and campus websites.
    output.extend([
        "",
        "# RGUKT universities and public campus information",
    ])

    rgukt_added = 0

    for url in RGUKT_URLS:
        if add_url(url):
            rgukt_added += 1

    # Clean repeated blank lines.
    cleaned = []

    for line in output:
        if line or (cleaned and cleaned[-1]):
            cleaned.append(line)

    final_text = "\n".join(cleaned).rstrip() + "\n"

    temporary_file = STUDENT_FILE.with_suffix(".tmp")
    temporary_file.write_text(final_text, encoding="utf-8")
    temporary_file.replace(STUDENT_FILE)

    print("Student seed merge completed.")
    print("Backup:", BACKUP_FILE)
    print("Original URLs added:", original_added)
    print("RGUKT URLs added:", rgukt_added)
    print("Total unique URLs:", len(seen))


if __name__ == "__main__":
    merge()
