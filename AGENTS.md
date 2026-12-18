# Development instructions

- Never read, print, copy, hash, upload or otherwise inspect working credential
  files, private configs, mail databases or production mail. `config.example.json`
  is a synthetic public template and can be read.
- Never dump process environment variables. Work with names and synthetic values only.
  Do not run the application against a real mailbox during development.
- Run tests with `uv run pytest`. Tests use synthetic credentials and forbid external
  network access inside the test process.
- Secrets belong to Windows Credential Manager (later step); they never appear in JSON,
  logs or `repr`. `Settings.email_pass` keeps `repr=False`.
- Log safe event categories, never raw server errors, tokens, mail contents or config dumps.
- Keep the application single-user, single-process and lightweight. SQLite owns durable
  state; blocking IMAP calls belong to one dedicated worker thread; the asyncio event
  loop is shared with the UI framework in the main thread.
- Run `uv run ruff check .`, `uv run ruff format --check .` and the tests after
  functional changes. All package artifacts must exclude live data.
- `rupost_core` must stay free of UI and Windows-only imports so it remains testable
  and reusable by the Telegram frontend.

These instructions are behavioral rules, not OS-enforced isolation.
