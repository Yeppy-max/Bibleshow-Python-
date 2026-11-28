<p align="center">
  <img src="assets/logo.png" alt="Scriptona Logo" width="340" />
</p>

<h1 align="center">Scriptona</h1>

<p align="center">
  Aplicație desktop pentru proiecție de versete biblice:<br/>
  panou de control + ecran de prezentare (Live), pe monitorul ales.
</p>

<p align="center">
  <a href="https://github.com/Yeppy-max/Scriptora/releases">Releases</a> ·
  <a href="#funcționalități-principale">Funcționalități</a> ·
  <a href="#instalare-și-pornire-rapidă">Instalare</a>
</p>

---

## Showcase

<p align="center">
  <img src="assets/showcase_mic.mp4" alt="Scriptona Demo" width="760" />
</p>

<!-- Opțional – video pe YouTube:
<p align="center">
  <a href="https://www.youtube.com/watch?v=COD_VIDEO">
    <img src="assets/video-preview.png" alt="Vezi Video Showcase" width="760" />
  </a>
</p>
-->

---

## Despre

**Scriptona** pornește un server local, deschide panoul de control într-o fereastră proprie și proiecția (`/live`) pe ecranul ales (ideal al doilea monitor / proiector).

- **Desktop:** Electron (Linux, Windows, macOS)
- **Motor:** Python + Flask (server local pe `127.0.0.1`)
- **Interfață:** panou web + ecran Live (HTML/CSS/JS servite local)

Nu este nevoie de internet după instalare. Biblia, media și setările stau pe disc, în folderul de date al aplicației.

---

## Funcționalități principale

* **Panou de control + proiecție Live** — căutare, navigare pe cărți/capitole, afișare/ascundere verset, preview.
* **Import Biblie Zefania (`.xml`)** — din panou (**📥 Biblie**) sau din meniul *Fișier → Alege Biblia…*; acceptă și `.json`. Fără restart la importul din panou.
* **Fundaluri separate**
  * **Fundal versete** — când e afișat textul
  * **Fundal ceas** — când ecranul e idle (ceas / widgeturi)
* **Media și logo** — imagini, GIF, video (`mp4`, `webm`, `ogg`, `mkv`, `mov`), overlay, logo poziționabil.
* **Teme și animații** — gradient, aurora, stele, bokeh, media; preseturi rapide.
* **Ceas și widgeturi** — digital/analog, countdown, ticker, mesaj, dată.
* **Multi-monitor** — alegi ecranul pentru proiecție; fullscreen; deschidere automată la pornire (opțional).
* **Setări persistente** — `settings.json` în folderul de date (teme, fundaluri, preferințe UI).
* **Mod DEMO** — dacă nu există încă o Biblie validă, rulează cu fragmente de exemplu.

---

## Instalare și pornire rapidă

1. Mergi la **[Releases](https://github.com/Yeppy-max/Scriptora/releases)** și descarcă versiunea pentru sistemul tău:
   * **Linux** — `.AppImage`
   * **Windows** — instalator `.exe` sau variantă portable
   * **macOS** — `.dmg` (dacă este publicat)
2. Dezarhivează / instalează, apoi pornește **Scriptona**.
3. La prima rulare: **📥 Biblie** (sau *Fișier → Alege Biblia…*) și selectează un fișier **Zefania `.xml`** (sau `.json`).
4. Deschide proiecția (*Proiecție* din meniu sau `Ctrl+L`) pe monitorul dorit.

**AppImage (Linux):**
```bash
chmod +x Scriptona-*.AppImage
./Scriptona-*.AppImage
```
Pe unele sisteme (ex. Ubuntu 24.04) poate fi nevoie de `libfuse2` sau de pornire cu `--no-sandbox`.

---

## Rularea din codul sursă (dezvoltatori)

### Varianta rapidă (Python + Electron)

**Cerințe:** Node.js 18+, Python 3.8+ (recomandat 3.10–3.13), Flask.

```bash
git clone https://github.com/Yeppy-max/Scriptona.git
cd Scriptona   # sau folderul proiectului Scriptona
pip install flask
npm install --save-dev electron electron-builder
npm start
```

Serverul este `server/bibleshow.py`. Biblia se alege din aplicație; fișierul este copiat în folderul de date.

Variabile utile:
* `PYTHON` — cale către interpretorul Python
* `BIBLESHOW_NOGPU=1` — dezactivează accelerarea grafică (PC-uri foarte vechi)
* `BIBLESHOW_DATA` — folder personalizat pentru date / media / setări
* `PORT` — portul serverului (implicit 8000; Electron alege unul liber dacă e ocupat)

### Doar serverul în browser

```bash
pip install flask
python server/bibleshow.py
# apoi deschizi http://127.0.0.1:8000/      (panou)
# și        http://127.0.0.1:8000/live   (proiecție)
```

### Build distribuibil

```bash
pip install flask pyinstaller
npm install --save-dev electron electron-builder
npm run server    # împachetează serverul Python
npm run dist      # AppImage / .exe / .dmg în dist/
```

**GitHub Actions:** din tab-ul *Actions → Build aplicații → Run workflow* se generează artefacte pentru Linux, Windows și macOS.

**Arch Linux:** `bash build-arch.sh appimage` (sau `all` pentru AppImage + .exe prin Wine).

---

## Format Biblie

| Format | Extensie | Note |
|--------|----------|------|
| **Zefania** | `.xml` | `XMLBIBLE` → `BIBLEBOOK` → `CHAPTER` → `VERS` (sau `book` / `chapter` / `verse`) |
| **JSON** | `.json` | structură proprie cu cărți / capitole / versete |

Fără fișier valid, aplicația pornește în **DEMO** (câteva versete de exemplu), până importi o Biblie completă.

---

## Structură proiect (rezumat)

```
Scriptona/
├── main.js              # Electron: ferestre, meniu, pornire server
├── package.json
├── server/
│   └── bibleshow.py     # Flask: API, panou, Live, import Biblie
├── build/icon.png
├── build-arch.sh
└── .github/workflows/   # build AppImage / exe / dmg
```

Datele utilizatorului (setări, media, copie Biblie) stau în folderul de date al OS-ului (ex. `~/.config/Scriptona` / AppData), nu neapărat lângă executabil.

---

## Licență

MIT — vezi `package.json` / repository.
