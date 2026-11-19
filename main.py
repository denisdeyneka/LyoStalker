"""Launch the LyoStalker desktop application."""

from pathlib import Path
import tkinter as tk

from lyostalker.app import LyoStalkerApp


def main() -> None:
    root = tk.Tk()
    LyoStalkerApp(root, Path(__file__).resolve().parent)
    root.mainloop()


if __name__ == "__main__":
    main()
