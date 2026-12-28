"""Two hosted chat clients. No credentials in arguments to the shell or on disk."""
from dataclasses import dataclass, field
from http.client import HTTPException
import json
import sys
import time
from urllib import error, request

SERVICES = {
    "deepseek": ("DeepSeek", "deepseek-flash", "https://api.deepseek.com/chat/completions"),
    "kimi": ("Kimi 中国区", "kimi-k2.6", "https://api.moonshot.cn/v1/chat/completions"),
}


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


@dataclass
class Reply:
    status: str
    http: int | None = None
    text: str = field(default="", repr=False)
    model: str = ""
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    latency_ms: float | None = None
    finish: str = ""


def valid_key(key):
    return (bool(key) and key.isascii() and key.isprintable()
            and " " not in key and "*" not in key and "..." not in key)


def _count(value):
    return value if type(value) is int and value >= 0 else None


def decode(data, code):
    choice = data["choices"][0]
    text = choice["message"]["content"]
    finish = choice.get("finish_reason")
    usage = data.get("usage") or {}
    model = data.get("model")
    if not isinstance(model, str) or not model.startswith(("deepseek-", "kimi-")):
        model = ""
    if not all(c.isascii() and (c.isalnum() or c in "._-") for c in model):
        model = ""
    if finish not in ("length", "stop", "content_filter", "tool_calls", None):
        finish = "other"
    status = "ok"
    if finish == "length":
        status = "truncated"
    elif finish not in ("stop", None):
        status = "incomplete"
    elif not isinstance(text, str) or not text.strip():
        status = "empty"
    return Reply(status, code, text if isinstance(text, str) else "", model,
                 _count(usage.get("prompt_tokens")), _count(usage.get("completion_tokens")),
                 _count(usage.get("total_tokens")), finish=finish or "")


class ChatClient:
    def __init__(self, provider, key):
        if not valid_key(key):
            raise ValueError("请使用完整的原始 API Key")
        self.provider = provider
        self.name, self.model, self._url = SERVICES[provider]
        self._key = key
        self._client = request.build_opener(NoRedirect())

    def ask(self, prompt):
        payload = {"model": self.model, "stream": False, "max_tokens": 64,
                   "thinking": {"type": "disabled"},
                   "messages": [{"role": "user", "content": prompt}]}
        req = request.Request(self._url, data=json.dumps(payload).encode("utf-8"),
                              headers={"Authorization": "Bearer " + self._key,
                                       "Content-Type": "application/json"}, method="POST")
        start = time.perf_counter()
        code = None
        try:
            with self._client.open(req, timeout=60) as response:
                code = response.status
                result = decode(json.load(response), code)
        except error.HTTPError as exc:
            result = Reply("http_error", exc.code)
            exc.close()
        except (OSError, HTTPException):
            result = Reply("network_error", code)
        except (KeyError, ValueError, AttributeError, TypeError, IndexError):
            result = Reply("invalid_response", code)
        result.latency_ms = round((time.perf_counter() - start) * 1000, 2)
        return result


def masked_chars(read, windows=False):
    """Read one character at a time. Echo only asterisks, never the secret."""
    chars = []
    try:
        while True:
            char = read()
            if not char or char in ("\x03", "\x04", "\x1a"):
                raise EOFError
            if char in ("\r", "\n"):
                return "".join(chars).strip()
            if windows and char in ("\x00", "\xe0"):
                read()  # second part of a Windows function or cursor key
                continue
            if not windows and char == "\x1b":
                raise EOFError  # avoid inserting terminal escape sequences
            if char in ("\b", "\x7f", "\x15"):
                count = len(chars) if char == "\x15" else min(1, len(chars))
                if count:
                    del chars[-count:]
                    print("\b \b" * count, end="", flush=True)
            elif char.isprintable():
                chars.append(char)
                print("*", end="", flush=True)
    finally:
        chars.clear()
        print(flush=True)


def masked_key(name):
    label = f"{name} API Key（masked，逐位显示 *）："
    if sys.platform == "win32":
        import msvcrt
        print(label, end="", flush=True)
        return masked_chars(msvcrt.getwch, windows=True)
    import termios
    import tty
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setcbreak(fd)
        print(label, end="", flush=True)
        return masked_chars(lambda: sys.stdin.read(1))
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)
