import base64
import mimetypes
from pathlib import Path
from typing import Optional

from .chat import Chat
from .models import ChatCompletion, ChatMessage, FileContentPart, TextContentPart


MAX_FILE_BYTES = 10 * 1024 * 1024  # 10 MB


def read_file(filepath: str, max_bytes: int = MAX_FILE_BYTES) -> tuple[str, str, str]:
    path = Path(filepath)
    if not path.exists():
        raise FileNotFoundError(f"File not found: {filepath}")
    if not path.is_file():
        raise ValueError(f"Path is not a regular file: {filepath}")
    size = path.stat().st_size
    if size > max_bytes:
        raise ValueError(f"File exceeds maximum allowed size ({max_bytes} bytes): {size}")
    data = path.read_bytes()
    b64 = base64.b64encode(data).decode("utf-8")
    mime, _ = mimetypes.guess_type(str(path))
    mime = mime or "application/octet-stream"
    data_uri = f"data:{mime};base64,{b64}"
    return data_uri, path.name, mime


def chat_with_file(
    chat: Chat,
    filepath: str,
    prompt: str,
    model: Optional[str] = None,
) -> ChatCompletion:
    data_uri, filename, _ = read_file(filepath)
    messages = [
        ChatMessage(
            role="user",
            content=[
                FileContentPart(filename=filename, file_data=data_uri),
                TextContentPart(text=prompt),
            ],
        )
    ]
    return chat.complete(messages=messages, model=model)
