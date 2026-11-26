Cerințe pentru a rula BibleShow:

- Versiune Python: Python 3.8+ (recomandat 3.10–3.13) + pip
- Dependență externă: flask (`pip install flask` sau `pip install --break-system-packages flask`)
- Module standard Python (incluse deja): json, logging, os, queue, re, shutil, sys, threading, unicodedata, urllib.request, pathlib, xml.etree.ElementTree (plus termios, tty, select pe Linux/macOS sau msvcrt pe Windows)
- Fișiere Biblie: `cornilescu.json` în același folder (sau calea setată prin `BIBLE_FILE`), ori un fișier `.xml` (Zefania / book-chapter-verse) în folder; fără fișier pornește în modul DEMO
- Foldere și fișiere create automat / opționale:
  * `media/` — imagini, GIF-uri, video (mp4, webm, ogv, mkv, mov) și logo-uri
  * `settings.json` — salvarea automată a setărilor, temelor și tranzițiilor
- Browser și rețea: un browser modern (Chrome, Edge, Firefox etc.) la `http://127.0.0.1:8000` (panou control) și `http://127.0.0.1:8000/live` (proiecție); portul implicit este 8000 (schimbabil cu `PORT=...`)
- Pornire rapidă: `python3 bibleshow_0.6-v6.py` (sau `PORT=8001 python3 bibleshow_0.6-v6.py --no-tui` pentru loguri/debug fără TUI)
