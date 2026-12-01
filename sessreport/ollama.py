"""Local Ollama client (stdlib only). Refuses any host that is not this machine: no cloud calls."""
import json
import urllib.error
import urllib.parse
import urllib.request

HOST = "http://localhost:11434"
LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")


class OllamaError(RuntimeError):
    pass


def generate_json(model, prompt, host=HOST, timeout=120):
    """One non-streamed call at temperature 0 with JSON output. Returns the model's text."""
    if urllib.parse.urlparse(host).hostname not in LOCAL_HOSTS:
        raise OllamaError(f"refusing non-local host {host!r}")
    body = json.dumps({"model": model, "prompt": prompt, "stream": False, "format": "json",
                       "think": False, "options": {"temperature": 0}}).encode("utf-8")
    req = urllib.request.Request(host + "/api/generate", data=body, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise OllamaError(f"ollama call failed ({host}, {model}): {e}") from e
    if "error" in data:
        raise OllamaError(f"ollama error ({model}): {data['error']}")
    return data.get("response", "")
