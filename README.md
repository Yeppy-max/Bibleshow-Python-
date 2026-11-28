<p align="center">
  <img src="assets/logo.png" alt="BibleShow Logo" width="340" />
</p>

<h1 align="center">BibleShow</h1>

<p align="center">
  Aplicație cu interfață grafică (GUI) în browser pentru proiecție biblică, cu panou de control și ecran de prezentare.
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

* **Interfață direct în browser (GUI):** include panou de control și ecran de prezentare, pe portul implicit `8000`.
* **Suport media și logo:** foldere și fișiere pentru imagini, GIF-uri, video (`mp4`, `webm`, `ogg`, `mkv`, `mov`) și logo.
* **Setări persistente:** salvare automată în `settings.json` pentru setări, teme și tranziții.
* **Fișiere biblice:** suport pentru fișiere JSON sau format Zefania (`book-chapter-verse`) în folder, cu pornire în mod DEMO dacă lipsește un fișier valid.

---

## Instalare și pornire rapidă

1. Mergi la pagina de **[Releases](https://github.com/Yeppy-max/Scriptora/releases/tag/Testing)** și descarcă cea mai recentă versiune a aplicației.
2. Dezarhivează arhiva descărcată (dacă este în format `.zip`).
3. Pornește aplicația și folosește direct interfața (GUI) din browser.

---

## Rularea din codul sursă (Opțional, pentru dezvoltatori)

Dacă dorești să rulezi aplicația direct din Python:

* **Cerințe:** Python `3.8+` (recomandat `3.10–3.13`) și `flask` (`pip install flask`).

```bash
git clone [https://github.com/Yeppy-max/Bibleshow-Python.git](https://github.com/Yeppy-max/Bibleshow-Python.git)
cd Bibleshow-Python
pip install flask
python main.py
