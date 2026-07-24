import os
from pathlib import Path


def load_dotenv(path: Path = Path(__file__).with_name(".env")) -> None:
    """Doc file .env dang KEY=VALUE va nap vao os.environ (khong ghi de bien co san)."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)
