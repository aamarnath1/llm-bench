"""Keep the local dashboard server attached to a small macOS launcher window."""

from subprocess import run
from threading import Thread
import tkinter as tk
from tkinter import messagebox, ttk

from bench_web import BenchServer, main


def launch(server: BenchServer, url: str) -> None:
    """Open the dashboard and stop its server when the launcher closes."""
    root = tk.Tk()
    root.title("LLM Bench")
    root.resizable(False, False)
    root.createcommand("tk::mac::Quit", root.destroy)
    root.protocol("WM_DELETE_WINDOW", root.destroy)
    panel = ttk.Frame(root, padding=24)
    panel.grid()

    def open_dashboard() -> None:
        entry = server.browser_entry(url)
        result = run(["open", entry], check=False)
        if result.returncode:
            messagebox.showinfo("Open LLM Bench", f"Open {entry} in your browser.", parent=root)

    ttk.Label(panel, text="Tests continue if you close the browser tab.\nUse Open Dashboard to return to this session.").grid(sticky="w")
    address = ttk.Entry(panel, width=32)
    address.insert(0, url)
    address.configure(state="readonly")
    address.grid(sticky="ew", pady=(8, 16))
    buttons = ttk.Frame(panel)
    buttons.grid(sticky="ew")
    ttk.Button(buttons, text="Open Dashboard", command=open_dashboard).pack(side="left")
    ttk.Button(buttons, text="Quit", command=root.destroy).pack(side="right")

    worker = Thread(target=server.serve_forever, daemon=True)
    worker.start()
    root.after_idle(open_dashboard)
    try:
        root.mainloop()
    finally:
        server.shutdown()
        worker.join()


if __name__ == "__main__":
    raise SystemExit(main(launch))
