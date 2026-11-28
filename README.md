<p align="center">
  <img src="assets/logo.png" alt="BibleShow Logo" width="340" />
</p>

<h1 align="center">BibleShow</h1>

<p align="center">
  Aplicație Python pentru proiecție biblică în browser, cu panou de control și fereastră separată de prezentare.
</p>

---

## Showcase

<p align="center">
  <img src="assets/showcase_mic.mp4" alt="BibleShow Demo" width="760" />
</p>

<!-- Opțional, dacă ai un video pe YouTube sau Issue/Release:
<p align="center">
  <a href="https://www.youtube.com/watch?v=COD_VIDEO">
    <img src="assets/video-preview.png" alt="Vezi Video Showcase" width="760" />
  </a>
</p>
-->

---

## Funcționalități principale

* **Panou de control și ecran de proiecție:** rulează local în browser (`http://127.0.0.1:8000` pentru control și `http://127.0.0.1:8000/live` pentru proiecție, pe portul implicit `8000`).
* **Suport media și logo:** foldere și fișiere pentru imagini, GIF-uri, video (`mp4`, `webm`, `ogg`, `mkv`, `mov`) și logo.
* **Setări persistente:** salvare automată în `settings.json` pentru setări, teme și tranziții.
* **Fișiere biblice:** suport pentru fișiere JSON sau format Zefania (`book-chapter-verse`) în folder, cu pornire în mod DEMO dacă lipsește un fișier valid.

---

## Cerințe

* **Python:** versiunea `3.8+` (recomandat `3.10–3.13`) și `pip`.
* **Dependențe externe:** `flask` (`pip install flask` sau, pe unele distribuții Linux, `pip install --break-system-packages flask`).
* **Module standard Python:** `json`, `logging`, `os`, `queue`, `re`, `shutil`, `sys`, `threading`, `unicodedata`, `urllib.request`, `pathlib`, `xml.etree.ElementTree` (plus `termios`, `tty`, `select` pe Linux/macOS sau `msvcrt` pe Windows).
* **Browser:** browser modern (Chrome, Edge, Firefox, Brave etc.).

---

## Instalare și pornire rapidă

1. Clonează sau descarcă repository-ul:
   ```bash
   git clone [https://github.com/Yeppy-max/Bibleshow-Python.git](https://github.com/Yeppy-max/Bibleshow-Python.git)
   cd Bibleshow-Python
