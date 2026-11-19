import json
import os
from datetime import datetime
from pathlib import Path
from typing import Protocol

from models import FreeGame


class StorageError(Exception):
    """The storage backend is misconfigured or unreachable."""


class Storage(Protocol):
    def check(self) -> None:
        """Raise `StorageError` if the backend cannot be used (run before any send)."""
        ...

    def has_game(self, game_id: str, start: datetime) -> bool: ...
    def save_game(self, game: FreeGame) -> None: ...
    def list_chats(self) -> list[int]: ...
    def add_chat(self, chat_id: int) -> bool: ...
    def remove_chat(self, chat_id: int) -> None: ...


class JsonStorage:
    """Stores games and chat IDs in `games.json` and `chats.json`."""

    def __init__(self, data_dir: str | Path):
        self.dir = Path(data_dir)
        self.games_file = self.dir / "games.json"
        self.chats_file = self.dir / "chats.json"

    def check(self) -> None:
        """Raise `StorageError` if the data directory cannot be created or written."""
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            raise StorageError(
                f"DATA_DIR {str(self.dir)!r} cannot be created: {e}"
            ) from e
        if not os.access(self.dir, os.W_OK):
            raise StorageError(f"DATA_DIR {str(self.dir)!r} is not writable")

    def _read(self, path: Path) -> list:
        if not path.exists():
            return []
        return json.loads(path.read_text(encoding="utf-8"))

    def _write(self, path: Path, data: list) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        os.replace(tmp, path)

    def has_game(self, game_id: str, start: datetime) -> bool:
        return any(
            g["id"] == game_id and datetime.fromisoformat(g["start"]) == start
            for g in self._read(self.games_file)
        )

    def save_game(self, game: FreeGame) -> None:
        if self.has_game(game.id, game.start):
            return
        games = self._read(self.games_file)
        games.append(
            {
                "id": game.id,
                "namespace": game.namespace,
                "title": game.title,
                "url": game.url,
                "original_price": game.original_price,
                "start": game.start.isoformat(),
                "end": game.end.isoformat(),
            }
        )
        self._write(self.games_file, games)

    def list_chats(self) -> list[int]:
        return self._read(self.chats_file)

    def add_chat(self, chat_id: int) -> bool:
        """Register a chat. Returns True if it was not registered before."""
        chats = self.list_chats()
        if chat_id in chats:
            return False
        chats.append(chat_id)
        self._write(self.chats_file, chats)
        return True

    def remove_chat(self, chat_id: int) -> None:
        chats = self.list_chats()
        if chat_id in chats:
            chats.remove(chat_id)
            self._write(self.chats_file, chats)
