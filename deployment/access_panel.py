"""The Windows shortcut now opens the protected dashboard instead of editing SQLite."""
import webbrowser

if __name__ == "__main__":
    webbrowser.open("http://127.0.0.1:8000/ui/#devices")
