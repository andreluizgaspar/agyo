# agyo

A zero-dependency, stateful wrapper for the **Antigravity CLI (`agy`)** that bridges interactive terminal sessions, Unix pipelines, and persistent named chat histories.

Think of it as **`vipe` / `fzf` meets `agy`**:
- **Headless stdout mode** when you pass a prompt or pipe `stdin`—automatically continuing your active conversation.
- **Interactive TUI → `stdout` mode** when run with no prompt or `-i`—opens the full `agy` TUI on `/dev/tty` and emits only the final answer cleanly to `stdout` when you exit.
- **Persistent named sessions** (`--session`, `--fresh`) so multiple independent workstreams stay isolated across shell commands.

## Requirements

- [Antigravity CLI (`agy`)](https://antigravity.google) installed and authenticated
- Python 3.9+ (uses standard library only—no `pip` packages)

## Installation

```bash
git clone https://github.com/andreluizgaspar/agyo.git
cd agyo
./install.sh
```

`install.sh` symlinks `./agyo` to `~/.local/bin/agyo`. Make sure `~/.local/bin` is in your `PATH`:

```bash
export PATH="$HOME/.local/bin:$PATH"
```

## Usage

### 1. Stateful headless chat (stdout)

You don't need quotes for multi-word messages—everything after the flags is joined automatically into your prompt. The first call creates a new `agy` conversation under the `default` session, and every subsequent call continues it:

```bash
agyo hello how are you
agyo remember the secret word MANGO and reply with READY
# READY

agyo what was the secret word
# MANGO

# Flag-like words inside your prompt are safe too (flags are only parsed before the prompt)
agyo what does -f do in tail
agyo -- -la what does this flag mean
```

> **zsh tip:** zsh treats unquoted `?` and `*` as filename globs (so `agyo how are you?` may trigger `no matches found`). Add `alias agyo='noglob agyo'` to your `~/.zshrc` if you want to use `?` and `*` without quotes too.

You can also pipe `stdin` directly into `agyo`, with or without an extra prompt:

```bash
git diff | agyo write a concise conventional commit message
cat error.log | agyo what is the root cause
cat draft.md | agyo tighten the phrasing > revised.md
```

### 2. Interactive TUI → clean `stdout`

Running `agyo` with no arguments—or with `-i`—launches the full interactive `agy` TUI attached to `/dev/tty`. That means you can iterate back and forth in the TUI even inside a pipeline, redirection, or command substitution, and when you exit (`Ctrl+D Ctrl+D` or `/exit`), **only the final assistant response** is written to `stdout`:

```bash
# Chat interactively, then copy the final answer to clipboard (macOS)
agyo | pbcopy

# Start interactively with an initial prompt and save the final answer to a file
agyo -i "Help me write a regex for ISO-8601 timestamps" > regex.txt

# Pipe context into an interactive session, refine it, and capture the result
commit_msg=$(git diff | agyo -i "Let's craft a clear commit message")

# Strip conversational filler after exiting the TUI via a cleanup pass
agyo -i --extract "Draft a Postgres query for monthly active users" > query.sql

# Custom extraction instruction
agyo -i --extract="Output valid JSON only" "Design a config schema" | jq .
```

If you want stateful interactive `agy` without emitting the answer to `stdout` on exit, pass `-q` / `--no-stdout`:

```bash
agyo -q
```

### 3. Managing sessions

#### Reset the active session (`-f` / `--fresh`)

```bash
# Clear the active session and exit (next agyo call starts a brand new conversation)
agyo --fresh
agyo -f

# Clear and start a new conversation immediately
agyo -f "Start a brand new topic: explain Rust lifetimes"
agyo -f -i "Fresh interactive session"
```

#### Switch between named sessions (`-session` / `--session` / `-s`)

Switching sessions persists the active session in `~/.config/agyo/state.json`, so all subsequent `agyo` calls follow that session until you switch again:

```bash
# Switch active session to '2' (all future agyo commands use session '2')
agyo -session 2
agyo "Continue working on the billing refactor"
agyo "Now write unit tests for it"

# Switch and run in a single command
agyo --session research "Compare SQLite WAL vs rollback journal"
agyo -s 2 "Back to billing—what files did we touch?"
```

#### Inspect or remove sessions

```bash
agyo --sessions          # List all saved sessions (* marks active)
agyo --status            # Show active session and its agy conversation ID
agyo --delete-session 2  # Remove session '2' from agyo state
```

### 4. Reprinting previous answers without an API call

`agyo --last` reads directly from `agy`'s local conversation transcript (instant, zero tokens):

```bash
agyo --last | pbcopy     # Copy the last assistant reply from the active session
agyo --last 2            # Print the 2nd-to-last assistant reply
agyo --last --all        # Print all assistant replies in the active session
agyo -s 2 --last         # Switch to session '2' and print its last reply
```

### 5. Forwarding native `agy` flags

Any unrecognized flags are passed straight through to `agy`:

```bash
agyo --model gemini-4 --effort high "Review this architecture"
agyo --sandbox --mode auto -i "Run the test suite and fix failures"
agyo --output-format stream-json "Stream raw NDJSON events"
```

Use `--` to explicitly end option parsing if your prompt itself starts with a `-` (e.g. `agyo -- -la what does this flag do`).

## CLI Reference

| Flag | Description |
| --- | --- |
| `-s`, `--session`, `-session NAME` | Switch active session to `NAME` (persists across calls) |
| `-f`, `--fresh` | Clear the active session (next or current call starts fresh) |
| `--sessions`, `--list-sessions` | List all saved sessions |
| `--status` | Show active session name and conversation ID |
| `--delete-session NAME` | Delete a named session from `agyo` state |
| `-i`, `--interactive` | Force interactive TUI mode on `/dev/tty` → final answer on `stdout` |
| `-p`, `--print` | Force non-interactive print mode |
| `--last [N]` | Print the last (or `N`th-from-last) assistant reply from transcript |
| `--all` | With interactive mode or `--last`, output all assistant replies |
| `--extract[=INSTRUCTION]` | After interactive TUI exits, run a follow-up `agy -p` pass to output just the final result |
| `-q`, `--no-stdout` | Skip printing the final answer to `stdout` after interactive mode |
| `-h`, `--help` | Show usage help |

## How It Works

1. **State persistence**: Session-to-conversation mappings are atomically saved to `~/.config/agyo/state.json` (respecting `$XDG_CONFIG_HOME`).
2. **Deterministic conversation tracking**: Every `agy` invocation passes a temporary `--log-file` (and `--output-format json` in default print mode), allowing `agyo` to reliably identify the exact conversation UUID even if multiple `agy` sessions run concurrently or you switch conversations inside the TUI.
3. **Interactive stdout isolation**: Interactive sessions attach `agy`'s `stdin`/`stdout`/`stderr` directly to `/dev/tty` so TUI rendering never pollutes `stdout`. On exit, `agyo` reads the latest assistant `PLANNER_RESPONSE` directly from `~/.gemini/antigravity-cli/brain/<conversation_id>/.system_generated/logs/transcript_full.jsonl`—instant, verbatim, and with zero extra API calls.

## Environment Variables

| Variable | Default | Purpose |
| --- | --- | --- |
| `AGYO_BIN` | `agy` | Path to the `agy` executable |
| `AGYO_STATE_FILE` | `~/.config/agyo/state.json` | Override state file location |
| `AGYO_BRAIN_DIR` | `~/.gemini/antigravity-cli/brain` | Override `agy` transcript directory |

## Running Tests

```bash
python3 tests/test_agyo.py
```
