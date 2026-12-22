"""Launch locally unless the user explicitly chooses a cloud provider."""
import argparse
import getpass
import os
import sys

from studio import main
from providers import Cloud, MODELS, Ollama, Whisper


def prompt_key():
    if sys.platform != "win32":
        return getpass.getpass("OpenAI API key (Enter for local mode): ").strip()

    try:
        import tkinter as tk
        from tkinter import ttk
    except ImportError:
        return getpass.getpass("OpenAI API key (Enter for local mode): ").strip()

    root = tk.Tk()
    root.title("Abletonius")
    root.resizable(False, False)
    panel = ttk.Frame(root, padding=18)
    panel.pack()
    ttk.Label(panel, text="OpenAI API key for this session").grid(
        row=0, column=0, columnspan=3, sticky="w")
    entry = ttk.Entry(panel, show="*", width=44)
    entry.grid(row=1, column=0, columnspan=2, pady=10)
    status = ttk.Label(panel, text="Paste your key or use local voice and planning.")
    status.grid(row=2, column=0, columnspan=3, sticky="w")
    result = ""

    def paste():
        try:
            value = root.clipboard_get().strip()
        except tk.TclError:
            value = ""
        if not value:
            status.configure(text="Copy your key first, then click Paste.")
            return
        entry.delete(0, tk.END)
        entry.insert(0, value)
        status.configure(text="Pasted. Click Start to use this key for this session.")

    def submit(event=None):
        nonlocal result
        value = entry.get().strip()
        if not value or any(c.isspace() for c in value):
            status.configure(text="Enter one key without spaces or choose Local only.")
            return
        result = value
        root.destroy()

    ttk.Button(panel, text="Paste", command=paste).grid(row=1, column=2, padx=(8, 0))
    ttk.Button(panel, text="Local only", command=root.destroy).grid(
        row=3, column=0, sticky="w", pady=(16, 0))
    ttk.Button(panel, text="Start", command=submit).grid(
        row=3, column=2, pady=(16, 0))
    root.bind("<Return>", submit)
    root.bind("<Escape>", lambda event: root.destroy())
    entry.focus_set()
    root.mainloop()
    return result


def launch(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--speech", choices=("local", "openai"), default="local")
    parser.add_argument("--planner", choices=("local", "openai"), default="local")
    parser.add_argument("--model", choices=MODELS, default=MODELS[0])
    args = parser.parse_args(argv)
    if "openai" in (args.speech, args.planner) and not os.getenv("OPENAI_API_KEY"):
        if not sys.stdin.isatty():
            parser.error("Set OPENAI_API_KEY for cloud mode or start without cloud flags")
        key = prompt_key()
        if key:
            os.environ["OPENAI_API_KEY"] = key
        else:
            args.planner = args.speech = "local"
        del key
    cloud = Cloud()
    main(cloud if args.speech == "openai" else Whisper(),
         cloud if args.planner == "openai" else Ollama(args.model))


if __name__ == "__main__":
    launch()
