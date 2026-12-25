"""`ai` in the terminal.

    ai how do I see what's using port 8080      ask or request something
    ai                                          have a conversation
    git diff | ai write a commit message        give it piped text
"""
import readline  # noqa: F401  (gives input() arrow keys and history)
import sys

from . import config
from .agent import Agent
from .ollama import Ollama, OllamaError
from .tools import MAX_RESULT, clean, dangers

COLOUR = sys.stdout.isatty()


def c(code, text):
    return f"\033[{code}m{text}\033[0m" if COLOUR else text


def tty_input(prompt):
    """Ask on the real terminal, even when stdin is a pipe."""
    if sys.stdin.isatty():
        return input(prompt)
    with open("/dev/tty", encoding="utf-8") as t:
        print(prompt, end="", flush=True)
        line = t.readline()
        if not line:
            raise EOFError
        return line.rstrip("\n")


def approve(tool, args, text):
    print()
    try:
        if tool.name == "run_command":
            while True:
                if args.get("reason"):
                    print(c("2", "  " + " ".join(clean(args["reason"]).split())))
                print(c("1;33", "  $ ") + c("1", text.replace("\n", "\n    ")))
                risks = dangers(text)
                for why in risks:
                    print(c("1;31", f"  Careful: this {why}."))
                choice = tty_input("  Run it? [y]es, [n]o, [e]dit: ").strip().lower()
                if choice in ("e", "edit"):
                    text = tty_input("  $ ").strip() or text
                    args = {"command": text}
                    continue
                if choice not in ("y", "yes"):
                    return None
                if any("administrator" not in r for r in risks) and tty_input("  Type 'run' to confirm: ").strip() != "run":
                    return None
                # Run exactly what was shown, not the model's raw text.
                return {"command": text}
        print("  " + text.replace("\n", "\n  "))
        return args if tty_input("  Go ahead? [y/N]: ").strip().lower() in ("y", "yes") else None
    except (EOFError, OSError):
        print("\n  No terminal to ask on, so I left it alone.")
        return None


def show_tool(label, state, text):
    if state == "run":
        print(c("2", f"  · {label}…"))
    elif state == "error":
        print(c("31", f"  ✗ {text}"))
    elif state == "denied":
        print(c("2", "  Skipped."))


def ensure_model(client, cfg):
    if client.has(cfg.model):
        return True
    print(f"The AI model ({cfg.model}) isn't on this computer yet. It's a one-time download of a few GB.")
    if tty_input("Download it now? [y/N]: ").strip().lower() not in ("y", "yes"):
        return False
    for status, part in client.pull(cfg.model):
        print(f"\r\033[K{status[:40]} {'' if part is None else f'{part:.0%}'}", end="", flush=True)
    print("\r\033[KReady.")
    return True


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] in ("-h", "--help"):
        print(__doc__.strip())
        return 0
    cfg = config.load()
    client = Ollama(cfg.url)
    agent = Agent(client, cfg, lambda s: print(s, end="", flush=True), show_tool, approve, terminal=True)

    def ask(text):
        agent.ask(text)
        print()

    try:
        if not ensure_model(client, cfg):
            return 1
        piped = "" if sys.stdin.isatty() else sys.stdin.read(MAX_RESULT * 2)
        question = " ".join(argv)
        if piped.strip():
            question = f"{question or 'Explain this.'}\n\n<piped_text>\n{piped}\n</piped_text>"
        if question:
            ask(question)
            return 0
        print(c("2", "Ask anything. Press Ctrl+D to leave."))
        while True:
            try:
                line = input(c("1;33", "› ")).strip()
            except EOFError:
                print()
                return 0
            if line in ("exit", "quit"):
                return 0
            if line:
                try:
                    ask(line)
                except KeyboardInterrupt:
                    print(c("2", "\n  Stopped."))
    except OllamaError as e:
        print(c("31", str(e)), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print()
        return 130


if __name__ == "__main__":
    sys.exit(main())
