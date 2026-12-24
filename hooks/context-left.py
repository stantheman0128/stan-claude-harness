"""PostToolUse hook: tell the model how much context is left before auto-compact.

Opus 5.6 and Sonnet 5.6 get no such number from the API or from Claude Code, and hook input
carries no token counts. The last assistant message in the transcript does: input + cache
read + cache write + output of that request is the context in use. A response with a
server-side advisor call lists several passes under usage.iterations and sums them at the
top level, about double the real size, so the last "message" pass is the one to read.

One note per session (or subagent) at 50, 70 and 85 percent of the auto-compact point. A
marker file made with O_EXCL keeps parallel tool calls from repeating a note. When usage
falls back below a level (compaction, /clear), its marker goes away and the level can fire
again. Any error exits 0 with no output; the hook never blocks anything.
"""
import json
import os
import re
import sys
import time

HOME = os.path.expanduser("~")
STATE_DIR = os.environ.get("CONTEXT_LEFT_STATE") or os.path.join(HOME, ".claude", "cache", "context-left")
SETTINGS = os.environ.get("CONTEXT_LEFT_SETTINGS") or os.path.join(HOME, ".claude", "settings.json")
LEVELS = (50, 70, 85)
DEFAULT_WINDOW = 400_000   # what "auto" means on the 1M models
RESERVE = 33_000           # auto-compact fires this far below the window (400K -> 367K)
TAILS = (256 * 1024, 2 * 1024 * 1024, 8 * 1024 * 1024)
KEEP_DAYS = 14

MAIN = {
    50: "照常做，不要因此縮小範圍或提早收尾。長任務把已定的決策和進度寫進 tasks/todo.md 或任務檔。",
    70: "如果是還沒做完的長任務，現在把決策、改過的檔案、驗證結果和下一步寫進任務檔。"
        "之後大量讀取派 subagent，或只讀需要的段落。寫完繼續做，範圍不變。",
    85: "快要自動壓縮了。先做完手上這一步並更新任務檔，然後繼續。壓縮後先讀任務檔和 git log 再往下做。"
        "不要因為剩餘量少就停工、省略驗證，或請使用者開新 session。",
}
SUB = {
    50: "照常做，不要因此縮小範圍。",
    70: "先整理已確認的結果，之後只讀需要的段落。範圍不變。",
    85: "留空間寫最後回報。沒做完或沒驗到的項目，在回報裡逐項列出來。",
}


def last_usage(path):
    """(tokens in use, model) from the newest assistant message, or None."""
    size = os.path.getsize(path)
    for tail in TAILS:
        with open(path, "rb") as f:
            f.seek(max(0, size - tail))
            lines = f.read().split(b"\n")
        if size > tail:
            lines = lines[1:]  # the first line is cut
        for raw in reversed(lines):
            if b'"usage"' not in raw:
                continue
            try:
                o = json.loads(raw)
            except ValueError:
                continue
            m = o.get("message") if isinstance(o, dict) else None
            if o.get("type") != "assistant" or not isinstance(m, dict):
                continue
            u = m.get("usage") or {}
            passes = [i for i in u.get("iterations") or []
                      if isinstance(i, dict) and i.get("type", "message") == "message"]
            u = passes[-1] if passes else u
            used = sum(u.get(k) or 0 for k in (
                "input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens", "output_tokens"))
            if used:  # API-error placeholders carry zeros
                return used, m.get("model") or ""
        if size <= tail:
            break
    return None


def compact_point(model, data):
    try:
        with open(SETTINGS, encoding="utf-8") as f:
            s = json.load(f)
    except (OSError, ValueError):
        s = {}
    per_model = (s.get("modelSettings") or {}).get(model) or {}
    window = DEFAULT_WINDOW
    for v in (os.environ.get("CLAUDE_CODE_AUTO_COMPACT_WINDOW"),
              per_model.get("autoCompactWindow"), s.get("autoCompactWindow")):
        if v in (None, ""):
            continue
        if str(v).isdigit():
            window = int(v)
        break  # "auto" keeps the default
    full = (data.get("context_window") or {}).get("context_window_size")
    if isinstance(full, int) and full > 0:
        window = min(window, full)
    return max(window - RESERVE, 1)


def transcript(data):
    path, agent = data.get("transcript_path") or "", data.get("agent_id")
    if agent and agent not in os.path.basename(path):
        path = os.path.join(os.path.splitext(path)[0], "subagents", "agent-%s.jsonl" % agent)
    return path


def new_level(key, pct):
    """Highest level reached for the first time, else None."""
    os.makedirs(STATE_DIR, exist_ok=True)
    fired = None
    reached = [lv for lv in LEVELS if pct >= lv]
    for lv in LEVELS:
        if lv not in reached:
            try:
                os.unlink(os.path.join(STATE_DIR, "%s.%d" % (key, lv)))
            except OSError:
                pass
    # Highest level first: only the process that makes that marker speaks, so parallel calls
    # that jump over several levels still give one note. Lower markers are then filled in.
    for lv in reversed(reached):
        try:
            os.close(os.open(os.path.join(STATE_DIR, "%s.%d" % (key, lv)), os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            fired = fired or lv
        except FileExistsError:
            if fired is None:
                return None
    if fired:
        old = time.time() - KEEP_DAYS * 86400
        for e in os.scandir(STATE_DIR):
            try:
                if e.stat().st_mtime < old:
                    os.unlink(e.path)
            except OSError:
                pass
    return fired


def main():
    data = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace"))
    if data.get("hook_event_name") not in (None, "PostToolUse"):
        return
    found = last_usage(transcript(data))
    if not found:
        return
    used, model = found
    point = compact_point(model, data)
    pct = used * 100 // point
    agent = data.get("agent_id")
    key = re.sub(r"[^\w-]", "", "%s-%s" % (data.get("session_id") or "x", agent or "main"))
    level = new_level(key, pct)
    if not level:
        return
    left = max(point - used, 0)
    text = "[剩餘 context] 已用約 %dK，離自動壓縮還有約 %dK（已用 %d%%）。%s" % (
        round(used / 1000), round(left / 1000), min(pct, 100), (SUB if agent else MAIN)[level])
    out = {"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": text}}
    sys.stdout.buffer.write(json.dumps(out, ensure_ascii=True).encode("ascii"))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
