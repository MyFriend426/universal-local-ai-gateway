# Universal Local AI Gateway

A lightweight, offline-first HTTP gateway for local OpenAI-compatible model servers, designed for Android Termux.

## Prototype status

This is an early prototype, not yet a validated replacement for an existing Memento/llama-server setup. Test it separately before changing your working configuration.

## Core files

- `ai_controller.py` — local HTTP gateway, streaming proxy and dashboard/API routing.
- `ai_extensions.py` — privacy-safe request diagnostics, rough token estimates and configuration.
- `dashboard.html` — lightweight local status page.

The GitHub Actions workflow is supporting infrastructure; these three are the tool's core runtime files.

## Features in this prototype

- Listens on `127.0.0.1:10000` by default.
- Forwards OpenAI-compatible POST requests to `127.0.0.1:10001`.
- Streams upstream response bytes instead of buffering the full model response.
- Preserves the incoming JSON request body; it does not rewrite messages or tool schemas.
- Logs metadata only (body size, message/tool counts, approximate token estimate, stream flag).
- Serves a local dashboard at `http://127.0.0.1:10000/dashboard`.
- Uses Python standard library only; no pip packages, cloud calls or telemetry.

## Important compatibility and safety notes

1. The current gateway expects a request with a known `Content-Length`; chunked incoming request bodies are not supported in this prototype.
2. The token count is a rough character-based estimate, **not** the model tokenizer. It is diagnostic only and never blocks or truncates a request.
3. The gateway does not yet implement authentication. It binds to loopback by default; do not expose it to a LAN or the public internet.
4. The upstream server must be moved to port `10001` while the gateway uses port `10000`. Keep your original server command so rollback is easy.
5. This prototype has not yet been validated on the target Android phone or with Memento's complete tool/streaming behavior.

## Run lightweight checks

Requires Python 3.9+.

```bash
python -m py_compile ai_controller.py ai_extensions.py
python ai_controller.py --self-test
```

GitHub Actions runs these checks automatically for pushes to the prototype branch and pull requests.

## Termux test procedure

Do not change your working setup until you have saved the original llama-server command and confirmed the model path.

1. Put the three core files in the same directory on the phone.
2. Run the lightweight checks above.
3. Stop the existing llama-server.
4. Restart the **same model and same settings** on port `10001` (change only its port from `10000` to `10001`).
5. In another Termux session, start the gateway:

```bash
cd /path/to/universal-local-ai-gateway
AIGW_HOST=127.0.0.1 AIGW_PORT=10000 AIGW_UPSTREAM_HOST=127.0.0.1 AIGW_UPSTREAM_PORT=10001 python ai_controller.py
```

6. Open `http://127.0.0.1:10000/health` and `http://127.0.0.1:10000/dashboard`.
7. Keep Memento pointed at `127.0.0.1:10000`. Test health first, then a small request, then Memento tools and streaming.

### Rollback

Stop the gateway, then restart llama-server with your original command and original port `10000`. No model files or database files are changed by the gateway.

## Configuration

| Environment variable | Default | Purpose |
|---|---:|---|
| `AIGW_HOST` | `127.0.0.1` | Gateway bind address |
| `AIGW_PORT` | `10000` | Gateway port |
| `AIGW_UPSTREAM_HOST` | `127.0.0.1` | Model server address |
| `AIGW_UPSTREAM_PORT` | `10001` | Model server port |
| `AIGW_MAX_BODY_BYTES` | `8388608` | Maximum incoming request body |
| `AIGW_TIMEOUT` | `600` | Upstream socket timeout (seconds) |
| `AIGW_CONTEXT_SIZE` | `5376` | Context size shown in diagnostics only |
| `AIGW_OUTPUT_RESERVE` | `512` | Output reserve shown in diagnostics only |

No setting currently changes llama-server's actual context size. The server remains authoritative for context limits.
