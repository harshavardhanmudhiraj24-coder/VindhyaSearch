import os
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent


def get_database_path():

    env_path = os.getenv("VINDHYA_INDEX_DB", "").strip()

    if not env_path:
        return str(
            (BASE_DIR / "data" / "vindhya.db").resolve()
        )

    path = Path(env_path).expanduser()

    if not path.is_absolute():
        path = BASE_DIR / path

    return str(path.resolve())


INDEX_DATABASE_PATH = get_database_path()
