"""Launch the LyoStalker desktop application."""

from pathlib import Path
import customtkinter as ctk

from lyostalker.app import LyoStalkerApp


def main() -> None:
    root = ctk.CTk()
    LyoStalkerApp(root, Path(__file__).resolve().parent)
    root.mainloop()


if __name__ == "__main__":
    main()
