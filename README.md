# Universal Local AI Gateway

A lightweight, offline-first HTTP gateway for local OpenAI-compatible model servers, designed for Android Termux.

## Status

Prototype in development. The first release will preserve incoming API request bodies and streaming responses; diagnostics will be metadata-only by default.

## Planned core files

- `ai_controller.py` — local HTTP gateway and dashboard/API routing.
- `ai_extensions.py` — request diagnostics, resource policy helpers and safe configuration.
- `dashboard.html` — lightweight local status and settings interface.

## Safety defaults

- No cloud services or external telemetry.
- No prompt/body content written to logs.
- No automatic prompt truncation or rewriting.
- Existing model files and databases are not modified.
- Keep the original llama-server command available for rollback.

See the prototype branch and release notes for installation instructions once the first implementation is ready.
