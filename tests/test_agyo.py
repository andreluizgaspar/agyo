#!/usr/bin/env python3
"""Automated test suite for agyo using a mock `agy` binary."""

import json
import os
import stat
import subprocess
import tempfile
from pathlib import Path

AGYO = str(Path(__file__).resolve().parent.parent / "agyo")

MOCK_AGY_CODE = r"""#!/usr/bin/env python3
import json
import os
import sys
import uuid
from pathlib import Path

brain_dir = Path(os.environ["AGYO_BRAIN_DIR"])
args = sys.argv[1:]

print_prompt = None
interactive_prompt = None
conv_id = None
log_file = None
output_format = "text"
extra = []

i = 0
while i < len(args):
    a = args[i]
    if a in ("-p", "--print"):
        print_prompt = args[i + 1]
        i += 2
    elif a in ("-i", "--prompt-interactive"):
        interactive_prompt = args[i + 1]
        i += 2
    elif a in ("-r", "--conversation", "--resume"):
        conv_id = args[i + 1]
        i += 2
    elif a == "--log-file":
        log_file = Path(args[i + 1])
        i += 2
    elif a == "--output-format":
        output_format = args[i + 1]
        i += 2
    else:
        extra.append(a)
        i += 1

created = False
if not conv_id:
    conv_id = str(uuid.uuid4())
    created = True

logs_dir = brain_dir / conv_id / ".system_generated" / "logs"
logs_dir.mkdir(parents=True, exist_ok=True)
transcript = logs_dir / "transcript_full.jsonl"

existing_steps = 0
if transcript.exists():
    existing_steps = sum(1 for _ in transcript.open())

def append_log(msg: str) -> None:
    if log_file:
        with log_file.open("a", encoding="utf-8") as f:
            f.write(msg + "\n")

if created:
    append_log(f"I1207 15:00:00.000000 1 server.go:1270] Created conversation {conv_id}")

if print_prompt is not None:
    append_log(f"I1207 15:00:01.000000 1 server.go:1902] Sending user message to conversation {conv_id}")
    reply = f"PRINT[{conv_id[:8]}]: {print_prompt}"
    if extra:
        reply += f" | EXTRA={' '.join(extra)}"
    with transcript.open("a", encoding="utf-8") as f:
        f.write(json.dumps({
            "step_index": existing_steps,
            "source": "USER_EXPLICIT",
            "type": "USER_INPUT",
            "status": "DONE",
            "content": print_prompt,
        }) + "\n")
        f.write(json.dumps({
            "step_index": existing_steps + 1,
            "source": "MODEL",
            "type": "PLANNER_RESPONSE",
            "status": "DONE",
            "content": reply,
        }) + "\n")
    if output_format == "json":
        print(json.dumps({
            "conversation_id": conv_id,
            "status": "SUCCESS",
            "response": reply + "\n",
        }))
    else:
        print(reply)
    sys.exit(0)

# Interactive mode: write TUI noise to stdout (which should be redirected to /dev/tty)
sys.stdout.write("TUI_SCREEN_NOISE_SHOULD_NOT_LEAK_TO_STDOUT\n")
sys.stdout.flush()

if os.environ.get("MOCK_NO_REPLY") == "1":
    sys.exit(0)

append_log(f"I1207 15:00:01.000000 1 server.go:1902] Sending user message to conversation {conv_id}")
reply = f"INTERACTIVE[{conv_id[:8]}]: {interactive_prompt or 'no-initial-prompt'}"
if extra:
    reply += f" | EXTRA={' '.join(extra)}"

with transcript.open("a", encoding="utf-8") as f:
    # Tool call step with no content (should be ignored)
    f.write(json.dumps({
        "step_index": existing_steps,
        "source": "MODEL",
        "type": "PLANNER_RESPONSE",
        "status": "DONE",
        "tool_calls": [{"name": "read_file"}],
    }) + "\n")
    # Final answer step
    f.write(json.dumps({
        "step_index": existing_steps + 1,
        "source": "MODEL",
        "type": "PLANNER_RESPONSE",
        "status": "DONE",
        "content": reply,
    }) + "\n")

sys.exit(0)
"""


def run_agyo(args, env, stdin_data=None):
    return subprocess.run(
        [AGYO, *args],
        input=stdin_data,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
    )


def main():
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        mock_agy = tmp_path / "mock_agy"
        mock_agy.write_text(MOCK_AGY_CODE, encoding="utf-8")
        mock_agy.chmod(mock_agy.stat().st_mode | stat.S_IEXEC)

        state_file = tmp_path / "state.json"
        brain_dir = tmp_path / "brain"
        brain_dir.mkdir()

        mock_tty = tmp_path / "mock_tty"
        mock_tty.write_text("", encoding="utf-8")

        base_env = os.environ.copy()
        base_env["AGYO_BIN"] = str(mock_agy)
        base_env["AGYO_STATE_FILE"] = str(state_file)
        base_env["AGYO_BRAIN_DIR"] = str(brain_dir)
        base_env["AGYO_TTY"] = str(mock_tty)

        # 1. First print call creates default session (unquoted multi-word prompt)
        r1 = run_agyo(["hello", "how", "are", "you"], base_env)
        assert r1.returncode == 0, r1.stderr
        assert r1.stdout.startswith("PRINT["), r1.stdout
        assert "hello how are you" in r1.stdout
        state1 = json.loads(state_file.read_text())
        assert state1["active_session"] == "default"
        conv_default_1 = state1["sessions"]["default"]["conversation_id"]
        assert conv_default_1

        # 2. Second print call automatically reuses default session
        r2 = run_agyo(["follow up"], base_env)
        assert r2.returncode == 0, r2.stderr
        assert conv_default_1[:8] in r2.stdout, r2.stdout

        # 3. Piped stdin + prompt combines cleanly and stays in same session
        r3 = run_agyo(["summarize"], base_env, stdin_data="line1\nline2\n")
        assert r3.returncode == 0, r3.stderr
        assert conv_default_1[:8] in r3.stdout
        assert "summarize\n\nline1\nline2" in r3.stdout

        # 4. --fresh alone clears active session and exits without calling agy
        r4 = run_agyo(["--fresh"], base_env)
        assert r4.returncode == 0, r4.stderr
        assert r4.stdout == "", f"expected empty stdout, got {r4.stdout!r}"
        assert "cleared session 'default'" in r4.stderr
        state4 = json.loads(state_file.read_text())
        assert "conversation_id" not in state4["sessions"]["default"]

        # 5. Next call starts a brand new conversation ID
        r5 = run_agyo(["brand new"], base_env)
        assert r5.returncode == 0, r5.stderr
        state5 = json.loads(state_file.read_text())
        conv_default_2 = state5["sessions"]["default"]["conversation_id"]
        assert conv_default_2 != conv_default_1

        # 6. -f with prompt clears and starts fresh in one command
        r6 = run_agyo(["-f", "fresh inline"], base_env)
        assert r6.returncode == 0, r6.stderr
        state6 = json.loads(state_file.read_text())
        conv_default_3 = state6["sessions"]["default"]["conversation_id"]
        assert conv_default_3 != conv_default_2

        # 7. -session 2 (single dash!) switches active session and exits
        r7 = run_agyo(["-session", "2"], base_env)
        assert r7.returncode == 0, r7.stderr
        assert r7.stdout == ""
        assert "switched to session '2'" in r7.stderr
        state7 = json.loads(state_file.read_text())
        assert state7["active_session"] == "2"

        # 8. Subsequent calls automatically follow session 2
        r8 = run_agyo(["task two a"], base_env)
        assert r8.returncode == 0, r8.stderr
        state8 = json.loads(state_file.read_text())
        conv_s2 = state8["sessions"]["2"]["conversation_id"]
        assert conv_s2 != conv_default_3

        r9 = run_agyo(["task two b"], base_env)
        assert r9.returncode == 0, r9.stderr
        assert conv_s2[:8] in r9.stdout

        # 9. Switching back to default resumes conv_default_3
        r10 = run_agyo(["--session", "default", "back to default"], base_env)
        assert r10.returncode == 0, r10.stderr
        assert conv_default_3[:8] in r10.stdout

        # 10. Interactive mode (-i) runs TUI on /dev/tty and emits ONLY transcript answer to stdout
        r11 = run_agyo(["-s", "2", "-i", "interactive start"], base_env)
        assert r11.returncode == 0, r11.stderr
        assert "TUI_SCREEN_NOISE" not in r11.stdout, r11.stdout
        assert r11.stdout.strip() == f"INTERACTIVE[{conv_s2[:8]}]: interactive start", r11.stdout
        tui_data = mock_tty.read_text(encoding="utf-8", errors="replace")
        assert "TUI_SCREEN_NOISE" in tui_data, tui_data

        # 11. Interactive mode with no new reply warns cleanly on stderr and exits non-zero
        env_no_reply = base_env.copy()
        env_no_reply["MOCK_NO_REPLY"] = "1"
        r12 = run_agyo(["-i"], env_no_reply)
        assert r12.returncode != 0
        assert r12.stdout == ""
        assert "no new assistant response" in r12.stderr

        # 12. --last reprints the last assistant answer from session 2 without running agy
        r13 = run_agyo(["--last"], base_env)
        assert r13.returncode == 0, r13.stderr
        assert r13.stdout.strip() == f"INTERACTIVE[{conv_s2[:8]}]: interactive start", r13.stdout

        # 13. --last 2 prints the previous answer
        r14 = run_agyo(["--last", "2"], base_env)
        assert r14.returncode == 0, r14.stderr
        assert "task two b" in r14.stdout, r14.stdout

        # 14. --extract runs follow-up print pass after interactive TUI
        r15 = run_agyo(["-i", "--extract", "draft sql"], base_env)
        assert r15.returncode == 0, r15.stderr
        assert r15.stdout.startswith(f"PRINT[{conv_s2[:8]}]: Output ONLY the final answer"), r15.stdout

        # 15. Passthrough agy flags (--model, --sandbox) don't swallow prompt
        r16 = run_agyo(["--model", "gemini-4", "--sandbox", "test flags"], base_env)
        assert r16.returncode == 0, r16.stderr
        assert "test flags" in r16.stdout
        assert "EXTRA=--model gemini-4 --sandbox" in r16.stdout

        # 16. --sessions, --status, and --delete-session
        r17 = run_agyo(["--sessions"], base_env)
        assert r17.returncode == 0
        assert "* 2" in r17.stdout and "  default" in r17.stdout, r17.stdout

        r18 = run_agyo(["--status"], base_env)
        assert r18.returncode == 0
        assert "session: 2" in r18.stdout

        r19 = run_agyo(["--delete-session", "2"], base_env)
        assert r19.returncode == 0
        state19 = json.loads(state_file.read_text())
        assert state19["active_session"] == "default"
        assert "2" not in state19["sessions"]

        # 17. Unquoted prompt containing flag-like tokens (-f, -r, --rebase) isn't misinterpreted
        r20 = run_agyo(["what", "does", "-f", "and", "-r", "and", "--rebase", "do"], base_env)
        assert r20.returncode == 0, r20.stderr
        assert "what does -f and -r and --rebase do" in r20.stdout, r20.stdout
        assert "EXTRA=" not in r20.stdout, r20.stdout
        # Confirm -f inside the prompt did NOT clear the active session
        state20 = json.loads(state_file.read_text())
        assert state20["sessions"]["default"]["conversation_id"] == conv_default_3

        # 18. `--` ends option parsing so a prompt can even start with a dash
        r21 = run_agyo(["--", "-la", "what", "does", "this", "mean"], base_env)
        assert r21.returncode == 0, r21.stderr
        assert "-la what does this mean" in r21.stdout, r21.stdout
        assert "EXTRA=" not in r21.stdout, r21.stdout

        print("ALL 18 TEST CASES PASSED!")


if __name__ == "__main__":
    main()
