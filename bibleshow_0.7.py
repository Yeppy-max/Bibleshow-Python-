#!/usr/bin/env python3
"""BibleShow local (Linux, macOS, Windows): panou de control (/) + ecran de proiecție (/live).
Rulare: python3 bibleshow.py   ->  http://127.0.0.1:8000
Variabile: BIBLE_FILE (implicit ./cornilescu.json), PORT (implicit 8000)
Necesită doar: pip install flask
"""
import json, logging, os, queue, re, shutil, sys, threading, unicodedata, urllib.request
from pathlib import Path
from flask import Flask, Response, jsonify, request, send_from_directory
from werkzeug.serving import make_server
from werkzeug.utils import secure_filename

BASE = Path(__file__).resolve().parent
MEDIA = BASE / "media"
MEDIA.mkdir(exist_ok=True)
SETTINGS_FILE = BASE / "settings.json"


def find_bible():
    if os.environ.get("BIBLE_FILE"):
        return Path(os.environ["BIBLE_FILE"])
    xmls = sorted(BASE.glob("*.xml"))
    return xmls[0] if xmls else BASE / "cornilescu.json"


BIBLE_FILE = find_bible()
PORT = int(os.environ.get("PORT", 8000))


def norm(s):
    s = unicodedata.normalize("NFD", s.lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def compress(s):
    return re.sub(r"[^a-z0-9]", "", norm(s))


# ---------------------------------------------------------------- cărți
BOOKS_RAW = """gen|Geneza|gen,ge,gn,geneza
exo|Exodul|ex,exo,exod,exodul
lev|Leviticul|lev,le,leviticul
num|Numeri|num,nu,numeri
deu|Deuteronomul|deut,deu,dt,deuteronom,deuteronomul
ios|Iosua|ios,iosua,josua
jud|Judecătorii|jud,judec,jdc,judecatori,judecatorii
rut|Rut|rut,ru
1sa|1 Samuel|1sam,1sa,1sm,1samuel
2sa|2 Samuel|2sam,2sa,2sm,2samuel
1re|1 Regi|1reg,1re,1regi
2re|2 Regi|2reg,2re,2regi
1cr|1 Cronici|1cron,1cr,1cronici
2cr|2 Cronici|2cron,2cr,2cronici
ezr|Ezra|ezra,ezr
nee|Neemia|neem,nee,ne,neemia
est|Estera|est,es,estera
iov|Iov|iov
psa|Psalmii|ps,psa,psalm,psalmi,psalmii,pslm
pro|Proverbele|prov,pro,pr,proverbe,proverbele
ecl|Eclesiastul|ecl,ecle,eclesiast,eclesiastul
can|Cântarea Cântărilor|cant,can,cc,cantarea,cantareacantarilor
isa|Isaia|is,isa,isaia
ier|Ieremia|ier,ieremia
pla|Plângerile lui Ieremia|plang,pla,plangeri,plangerile,plangerileluiieremia
eze|Ezechiel|ez,eze,ezec,ezechiel
dan|Daniel|dan,dn,daniel
ose|Osea|os,ose,osea
ioe|Ioel|ioel,ioe
amo|Amos|am,amo,amos
oba|Obadia|ob,oba,obad,obadia
ion|Iona|iona,ion
mic|Mica|mi,mic,mica
nah|Naum|na,nah,naum
hab|Habacuc|hab,habacuc
tef|Țefania|tef,tefania,sof,sofonia
hag|Hagai|hag,hagai
zah|Zaharia|zah,zaha,zaharia
mal|Maleahi|mal,maleahi
mat|Matei|mat,mt,matei
mar|Marcu|mar,mc,marc,marcu
luc|Luca|luc,lc,luca
ioa|Ioan|ioan,in,ioa
fap|Faptele Apostolilor|fap,fapte,faptele,fa,fapteleapostolilor
rom|Romani|rom,ro,romani
1co|1 Corinteni|1cor,1co,1corinteni
2co|2 Corinteni|2cor,2co,2corinteni
gal|Galateni|gal,galateni
efe|Efeseni|ef,efe,efes,efeseni
fil|Filipeni|fil,filip,flp,filipeni
col|Coloseni|col,colos,coloseni
1te|1 Tesaloniceni|1tes,1te,1tesal,1tesaloniceni
2te|2 Tesaloniceni|2tes,2te,2tesal,2tesaloniceni
1ti|1 Timotei|1tim,1ti,1timotei
2ti|2 Timotei|2tim,2ti,2timotei
tit|Tit|tit
flm|Filimon|filim,flm,filimon
evr|Evrei|evr,ev,evrei
iac|Iacov|iac,ia,iacov
1pe|1 Petru|1pet,1pe,1petru
2pe|2 Petru|2pet,2pe,2petru
1io|1 Ioan|1ioan,1io,1in
2io|2 Ioan|2ioan,2io,2in
3io|3 Ioan|3ioan,3io,3in
iud|Iuda|iuda,iud,iu
apo|Apocalipsa|apoc,apo,ap,apocalipsa"""

CODES, NAMES, ALIAS = [], {}, {}
_rows = [r.split("|") for r in BOOKS_RAW.splitlines()]
for code, name, _ in _rows:
    CODES.append(code)
    NAMES[code] = name
for code, name, al in _rows:  # aliasuri explicite au prioritate
    for a in al.split(","):
        ALIAS.setdefault(compress(a), code)
for code, name, _ in _rows:
    ALIAS.setdefault(compress(name), code)
ORDER = {c: i for i, c in enumerate(CODES)}


def resolve_book(key):
    if key in ALIAS:
        return ALIAS[key]
    if len(key) < 2:
        return None
    c = {code for a, code in ALIAS.items() if a.startswith(key)}
    return min(c, key=ORDER.get) if c else None


def parse_ref(q):
    s = re.sub(r"[^a-z0-9]+", " ", norm(q))
    s = re.sub(r"(?<=\d)(?=[a-z])|(?<=[a-z])(?=\d)", " ", s).strip()
    t = s.split()
    if not t:
        return None
    if t[0] in ("1", "2", "3") and len(t) > 1 and t[1].isalpha():
        parts, i = [t[0], t[1]], 2
    elif t[0].isalpha():
        parts, i = [t[0]], 1
    else:
        return None
    while i < len(t) and t[i].isalpha():
        parts.append(t[i])
        i += 1
    rest = t[i:]
    if not rest or not all(x.isdigit() for x in rest):
        return None
    code = resolve_book("".join(parts))
    if not code:
        return None
    nums = [int(x) for x in rest]
    return code, nums[0], (nums[1] if len(nums) > 1 else None)


# ---------------------------------------------------------------- Biblia
DEMO = {
    "name": "DEMO (fragmente Cornilescu, text aproximativ - înlocuiește cu cornilescu.json)",
    "books": {
        "psa": {"23": [
            "Domnul este Păstorul meu: nu voi duce lipsă de nimic.",
            "El mă paște în pajiști verzi și mă duce la ape de odihnă.",
            "El îmi înviorează sufletul și mă povățuiește pe cărările neprihănirii, din pricina Numelui Său.",
            "Chiar dacă ar fi să merg prin valea umbrei morții, nu mă tem de nimic, căci Tu ești cu mine: toiagul Tău și nuiaua Ta mă mângâie.",
            "Tu îmi întinzi masa în fața potrivnicilor mei, îmi ungi capul cu untdelemn și paharul meu este plin de dă peste el.",
            "Da, fericirea și îndurarea mă vor însoți în toate zilele vieții mele și voi locui în Casa Domnului până la sfârșitul zilelor mele."]},
        "ioa": {"3": {
            "16": "Fiindcă atât de mult a iubit Dumnezeu lumea, că a dat pe Singurul Lui Fiu, pentru ca oricine crede în El să nu piară, ci să aibă viața veșnică.",
            "17": "Dumnezeu, în adevăr, n-a trimis pe Fiul Său în lume ca să judece lumea, ci ca lumea să fie mântuită prin El."}},
        "1co": {"13": {
            "4": "Dragostea este îndelung răbdătoare, este plină de bunătate; dragostea nu pizmuiește; dragostea nu se laudă, nu se umflă de mândrie,",
            "13": "Acum rămân aceste trei: credința, nădejdea și dragostea; dar cea mai mare dintre ele este dragostea."}},
        "isa": {"5": {
            "3": "Acum, locuitori ai Ierusalimului și bărbați ai lui Iuda, judecați între mine și via mea!"}},
    },
}

BIBLE, SEARCH, BIBLE_NAME = {}, [], ""


def _xtext(e):
    """Text curat dintr-un verset; ignoră notele de subsol și trimiterile."""
    out = [e.text or ""]
    for c in e:
        if c.tag.split("}")[-1].upper() not in ("NOTE", "XREF"):
            out.append(_xtext(c))
        out.append(c.tail or "")
    return "".join(out)


def parse_xml(path):
    """Zefania XML: XMLBIBLE > BIBLEBOOK(bnumber) > CHAPTER(cnumber) > VERS(vnumber). Acceptă și book/chapter/verse(number)."""
    import xml.etree.ElementTree as ET
    root = ET.parse(str(path)).getroot()
    tag = lambda e: e.tag.split("}")[-1].lower()
    attr = lambda e, *ns: next((e.get(n) for n in ns if e.get(n) is not None), None)
    title = next((e.text.strip() for e in root.iter() if tag(e) == "title" and e.text and e.text.strip()), None)
    name = attr(root, "biblename", "name") or title or Path(path).stem
    books = {}
    for i, b in enumerate([e for e in root.iter() if tag(e) in ("biblebook", "book")]):
        n = attr(b, "bnumber", "number", "id")
        code = CODES[int(n) - 1] if n and n.isdigit() and 1 <= int(n) <= 66 else None
        code = code or resolve_book(compress(attr(b, "bname", "name", "bsname") or "")) or (CODES[i] if i < 66 else None)
        if not code:
            continue
        chs = {}
        for c in b:
            if tag(c) != "chapter":
                continue
            cn, vs = attr(c, "cnumber", "number"), {}
            for v in c:
                vn = attr(v, "vnumber", "number")
                if tag(v) in ("vers", "verse") and vn and vn.isdigit():
                    vs[int(vn)] = " ".join(_xtext(v).split())
            if cn and cn.isdigit() and vs:
                chs[int(cn)] = vs
        if chs:
            books[code] = chs
    return name, books


def _verses(v):
    if isinstance(v, list):
        out = {}
        for i, x in enumerate(v):
            if isinstance(x, dict):  # format FreeShow: {"number": 1, "text": "..."}
                out[int(x.get("number", x.get("verse", i + 1)))] = str(x.get("text", x.get("value", "")))
            else:
                out[i + 1] = str(x)
        return out
    return {int(k): str(x) for k, x in v.items()}


def _chapters(c):
    if isinstance(c, list):
        out = {}
        for i, x in enumerate(c):
            if isinstance(x, dict) and "verses" in x:  # FreeShow: {"number": 1, "verses": [...]}
                out[int(x.get("number", x.get("chapter", i + 1)))] = _verses(x["verses"])
            else:
                out[i + 1] = _verses(x)
        return out
    return {int(k): _verses(x) for k, x in c.items()}


def load_bible():
    global BIBLE, SEARCH, BIBLE_NAME
    if BIBLE_FILE.suffix.lower() == ".xml" and BIBLE_FILE.exists():
        BIBLE_NAME, BIBLE = parse_xml(BIBLE_FILE)
        SEARCH = [(c, ch, v, t, norm(t)) for c in CODES if c in BIBLE
                  for ch, vs in sorted(BIBLE[c].items()) for v, t in sorted(vs.items())]
        return
    data = json.loads(BIBLE_FILE.read_text("utf-8-sig")) if BIBLE_FILE.exists() else DEMO
    BIBLE_NAME = data.get("name", "Biblia")
    raw, books = data["books"], {}
    if isinstance(raw, list):
        for i, b in enumerate(raw):
            code = b.get("id") if b.get("id") in ORDER else None
            code = code or (resolve_book(compress(b["name"])) if b.get("name") else None)
            if not code and isinstance(b.get("number"), int) and 1 <= b["number"] <= 66:
                code = CODES[b["number"] - 1]
            code = code or CODES[i]
            books[code] = _chapters(b["chapters"])
    else:
        for k, v in raw.items():
            code = k if k in ORDER else resolve_book(compress(k))
            if code:
                books[code] = _chapters(v)
    BIBLE = books
    SEARCH = [(c, ch, v, t, norm(t)) for c in CODES if c in books
              for ch, vs in sorted(books[c].items()) for v, t in sorted(vs.items())]


load_bible()

# ---------------------------------------------------------------- stare
DEFAULTS = dict(bgType="gradient", anim="aurora", animSpeed=1.0, color1="#0b1d3a", color2="#000000", color3="#3d8bff",
                angle=160, media="", overlay=0.35, idleMode="clock", textColor="#ffffff", labelColor="#f5c542",
                fontFamily="Georgia, serif", maxFont=9, showLabel=True, aspect="16/9", margin=7, align="center",
                clockStyle="digital", format24=True, showSeconds=False, blinkColon=False, clockSize=24,
                clockColor="#ffffff", clockFont="", clockPos="c", showDate=True, dateStyle="long",
                title="", titleSize=6, cdOn=False, cdTime="10:00", cdLabel="Începem în",
                tickOn=False, tickText="", tickSpeed=4, logoOn=False, logoFile="", logoPos="tr", logoSize=12,
                fade=350, verseAnim="fade", uiAccent="#3d8bff", uiGold="#f5c542", uiBg="#0a1120")
STATE = {"visible": False, "label": "", "text": "", "settings": dict(DEFAULTS)}
try:
    STATE["settings"].update({k: v for k, v in json.loads(SETTINGS_FILE.read_text()).items() if k in DEFAULTS})
except Exception:
    pass
CLIENTS, LOCK = [], threading.Lock()


def broadcast():
    msg = json.dumps(STATE)
    with LOCK:
        for c in CLIENTS:
            c.put(msg)


app = Flask(__name__)


@app.get("/")
def panel():
    return Response(PANEL_HTML, mimetype="text/html")


@app.get("/live")
def live():
    return Response(LIVE_HTML, mimetype="text/html")


@app.get("/api/state")
def get_state():
    return jsonify(STATE)


@app.post("/api/state")
def set_state():
    b = request.get_json(force=True, silent=True) or {}
    for k in ("visible", "label", "text"):
        if k in b:
            STATE[k] = b[k]
    if isinstance(b.get("settings"), dict):
        STATE["settings"].update({k: v for k, v in b["settings"].items() if k in DEFAULTS})
        SETTINGS_FILE.write_text(json.dumps(STATE["settings"], indent=1))
    broadcast()
    return jsonify(STATE)


@app.get("/api/events")
def events():
    q = queue.Queue()
    with LOCK:
        CLIENTS.append(q)

    def gen():
        try:
            yield "data: %s\n\n" % json.dumps(STATE)
            while True:
                try:
                    yield "data: %s\n\n" % q.get(timeout=15)
                except queue.Empty:
                    yield ": ping\n\n"
        finally:
            with LOCK:
                CLIENTS.remove(q)
    return Response(gen(), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


def chapter_payload(code, ch, v):
    if code not in BIBLE:
        return jsonify(type="error", msg="Cartea %s nu există în fișierul încărcat." % NAMES[code])
    if ch not in BIBLE[code]:
        return jsonify(type="error", msg="%s nu are capitolul %d." % (NAMES[code], ch))
    vs = sorted(BIBLE[code][ch].items())
    if v == -1:
        v = vs[-1][0]
    elif v is None:
        v = vs[0][0]
    elif v not in BIBLE[code][ch]:
        return jsonify(type="error", msg="%s %d:%d nu există." % (NAMES[code], ch, v))
    return jsonify(type="ref", book=code, bookName=NAMES[code], chapter=ch,
                   nch=max(BIBLE[code]), verse=v, verses=[[a, b] for a, b in vs])


def search_verses(q, rng="bible", accent=False, whole=False, wild=False, limit=200):
    pats = []
    for w in q.split():
        w = w if accent else norm(w)
        body = "".join(r"\w*" if c == "*" else r"\w" if c == "?" else re.escape(c) for c in w) if wild else re.escape(w)
        pats.append(re.compile((r"(?<!\w)" + body + r"(?!\w)") if whole else body, re.I))
    out = []
    for code, ch, v, t, n in (SEARCH if pats else []):
        o = ORDER[code]
        if (rng == "ot" and o >= 39) or (rng == "nt" and o < 39) or (rng in ORDER and code != rng):
            continue
        hay, spans = (t if accent else n), []
        for pt in pats:
            ms = [m.span() for m in pt.finditer(hay)]
            if not ms:
                break
            spans += ms
        else:
            merged = []
            for a, b in sorted(spans):
                if merged and a <= merged[-1][1]:
                    merged[-1][1] = max(merged[-1][1], b)
                else:
                    merged.append([a, b])
            if len(hay) != len(t):
                merged = []
            out.append(dict(book=code, bookName=NAMES[code], chapter=ch, verse=v, text=t, spans=merged))
            if len(out) >= limit:
                break
    return out


@app.get("/api/search")
def search_api():
    a = request.args
    return jsonify(search_verses(a.get("q", "").strip(), a.get("range", "bible"),
                                 a.get("accent") == "1", a.get("whole") == "1", a.get("wild") == "1"))


@app.get("/api/lookup")
def lookup():
    q = request.args.get("q", "").strip()
    if not q:
        return jsonify(type="error", msg="Introdu o referință sau cuvinte cheie.")
    r = parse_ref(q)
    if r:
        return chapter_payload(*r)
    res = search_verses(q, limit=60)
    if not res:
        return jsonify(type="error", msg="Nicio potrivire pentru „%s”." % q)
    return jsonify(type="search", results=res)


@app.get("/api/chapter")
def chapter():
    try:
        return chapter_payload(request.args["book"], int(request.args["chapter"]), int(request.args.get("verse", 1)))
    except (KeyError, ValueError):
        return jsonify(type="error", msg="Cerere invalidă.")


@app.get("/api/books")
def books_list():
    return jsonify([dict(code=c, name=NAMES[c], i=ORDER[c], chs=sorted(BIBLE[c])) for c in CODES if c in BIBLE])


@app.get("/api/info")
def info():
    return jsonify(name=BIBLE_NAME, books=len(BIBLE), verses=len(SEARCH), demo=not BIBLE_FILE.exists(),
                   clients=len(CLIENTS))


@app.get("/api/media")
def media_list():
    return jsonify(sorted(p.name for p in MEDIA.iterdir() if p.is_file()))


@app.post("/api/upload")
def upload():
    f = request.files.get("file")
    if not f or not secure_filename(f.filename):
        return jsonify(ok=False), 400
    f.save(MEDIA / secure_filename(f.filename))
    return jsonify(ok=True, name=secure_filename(f.filename))


@app.get("/media/<path:name>")
def media(name):
    return send_from_directory(MEDIA, name)


# ---------------------------------------------------------------- UI panou
PANEL_HTML = r"""<!doctype html><html lang="ro"><meta charset="utf-8"><title>BibleShow – Control</title>
<style>
:root{--bg:#0a1120;--pn:#101a2f;--ln:#22314f;--ac:#3d8bff;--gd:#f5c542;--tx:#e6ebf5;--mu:#8190ae}
*{box-sizing:border-box}
body{margin:0;background:radial-gradient(1200px 600px at 20% -10%,#14254a,transparent),var(--bg);color:var(--tx);font:14px/1.35 "Segoe UI",system-ui,-apple-system,sans-serif;height:100vh;display:grid;grid-template-rows:54px 1fr 26px;overflow:hidden}
header{display:flex;gap:12px;align-items:center;padding:0 16px}
.logo{font-weight:800;font-size:18px;color:var(--gd);white-space:nowrap}
#q{flex:1;max-width:560px;font-size:18px;padding:8px 16px;border-radius:999px;border:2px solid var(--ln);background:#0a1120;color:#fff;outline:none;transition:border-color .2s,box-shadow .2s}
#q:focus{border-color:var(--ac);box-shadow:0 0 0 4px #3d8bff33}
button,select,input[type=file]{font:inherit;background:#1b2b4b;color:var(--tx);border:1px solid #2c4170;border-radius:8px;padding:6px 12px;cursor:pointer;max-width:200px;transition:background .15s,transform .1s}
button:hover{background:#25396a}button:active{transform:scale(.97)}
.go{background:#1f6f3f;border-color:#2c9a58}.go:hover{background:#27874d}.stop{background:#7a2330;border-color:#a8374a}.stop:hover{background:#93293a}
.ghost{background:transparent}.mini{padding:2px 8px;font-size:12px}.on-btn{background:var(--ac);border-color:var(--ac)}
.seg{display:flex}.seg button{border-radius:0}.seg button:first-child{border-radius:8px 0 0 8px}.seg button:last-child{border-radius:0 8px 8px 0}.seg button.on{background:var(--ac);border-color:var(--ac);color:#fff}
#app{display:grid;grid-template-columns:240px minmax(300px,1fr) 470px 280px;gap:10px;padding:0 10px 10px;min-height:0}
@media(max-width:1300px){#app{grid-template-columns:200px minmax(240px,1fr) 380px 230px}}
.stack{display:flex;flex-direction:column;gap:10px;min-height:0}.grow{flex:1}
.pnl{background:var(--pn);border:1px solid var(--ln);border-radius:14px;display:flex;flex-direction:column;min-height:0;overflow:hidden;box-shadow:0 6px 24px #0005}
.pnl.grow{min-height:120px}
.pnl>h3{margin:0;padding:8px 14px;font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:#cfe0ff;background:linear-gradient(90deg,#1b3a76,#14264a);display:flex;justify-content:space-between;align-items:center;min-height:34px}
.scroll{flex:1;overflow:auto;padding:4px;min-height:0}
.pad{padding:10px 12px}
input[type=text],input[type=number],input[type=time],#bf{background:#0a1120;color:var(--tx);border:1px solid var(--ln);border-radius:8px;padding:6px 9px;font:inherit;min-width:0}
#bf{margin:8px}
.ver{margin:8px 8px 0;padding:6px 10px;border-radius:8px;background:#0d2a52;color:#bcd7ff;font-size:13px}
.sec{padding:9px 8px 3px;font-size:11px;color:var(--gd);text-transform:uppercase;letter-spacing:.06em}
.bk{padding:5px 10px;border-radius:6px;cursor:pointer}.bk:hover{background:#1b2b4b}.bk.on{background:var(--ac);color:#fff}
.refrow{display:flex;gap:6px;padding:8px;align-items:end;border-top:1px solid var(--ln)}
.refrow label{display:flex;flex-direction:column;font-size:11px;color:var(--mu);gap:2px;flex:1}.refrow input{width:100%}
.ctl{display:grid;grid-template-columns:1fr 1fr;gap:8px;padding:10px}.wide{grid-column:1/-1;padding:9px}
#bFreeze.on-btn{background:#0b6bcb}
.card{display:flex;gap:12px;padding:10px 12px;border-radius:12px;margin:5px 4px;background:#14213b;border:1px solid #1d2d4d;cursor:pointer;transition:transform .12s,background .15s}
.card:hover{transform:translateX(2px);background:#192b4d}
.card.on{background:linear-gradient(135deg,#f7c04a,#ea8f2d);color:#1b1205;border-color:#ffd98a}
.cn{display:flex;flex-direction:column;align-items:center;gap:6px;min-width:66px}.cl{color:var(--gd);font-weight:700;white-space:nowrap}.card.on .cl{color:#4a2c00}
.cb{display:flex;gap:6px}.cb button{width:30px;height:26px;padding:0;border-radius:7px}
.pl{background:#c9302c;border-color:#e05a55;color:#fff}.ct{font-size:16px;line-height:1.4}
mark{background:#2f6df6;color:#fff;border-radius:3px;padding:0 2px}.card.on mark{background:#1b1205;color:#ffd98a}
#pvw{padding:10px 10px 0}
#pv{position:relative;width:100%;aspect-ratio:16/9;background:#000;overflow:hidden;border-radius:10px;border:1px solid var(--ln)}
#pv iframe{position:absolute;left:0;top:0;width:1280px;height:720px;border:0;transform-origin:0 0;pointer-events:none}
.bar{display:flex;gap:8px;align-items:center;padding:8px 10px;flex-wrap:wrap}.bar #liveTxt{flex:1;min-width:80px;font-size:13px;color:#b9c3d9;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.dot{width:10px;height:10px;border-radius:50%;background:#555;transition:background .2s,box-shadow .2s}.dot.on{background:#e53935;box-shadow:0 0 10px #e53935}
#themes{display:grid;grid-template-columns:repeat(auto-fill,minmax(88px,1fr));gap:8px;padding:6px}
.tt{height:54px;border-radius:9px;border:2px solid transparent;cursor:pointer;position:relative;display:flex;align-items:flex-end;padding:4px 6px;font-size:11px;text-shadow:0 1px 3px #000;transition:transform .15s,border-color .15s;overflow:hidden}
.tt:hover{transform:translateY(-2px) scale(1.04);border-color:var(--gd)}.tt.sel{border-color:var(--ac)}.tt i{position:absolute;top:3px;right:6px;font-style:normal;color:var(--gd)}
.row2{display:grid;grid-template-columns:1.25fr 1fr;gap:10px;height:238px}
.fm label{display:flex;justify-content:space-between;align-items:center;gap:8px;margin:7px 0}.fm{padding:6px 12px}
.pi{display:flex;justify-content:space-between;align-items:center;gap:6px;padding:6px 10px;border-radius:7px;cursor:pointer;font-size:13px}.pi:hover{background:#1b2b4b}.pi.on{background:var(--ac)}
.bar2{display:flex;gap:6px;padding:8px;border-top:1px solid var(--ln);flex-wrap:wrap}.bar2 button{flex:1;padding:5px 6px}
footer{display:flex;align-items:center;gap:16px;padding:0 16px;color:var(--mu);font-size:12px}#status{color:var(--tx)}
/* ---- Setări: fereastră popup centrată, animată ---- */
#shade{position:fixed;inset:0;background:#000a;opacity:0;pointer-events:none;transition:opacity .3s;z-index:20;backdrop-filter:blur(4px)}
#drawer{position:fixed;left:50%;top:50%;width:min(780px,94vw);height:min(660px,86vh);z-index:21;background:#0f1a30;border:1px solid var(--ln);border-radius:18px;box-shadow:0 30px 90px #000c;display:flex;flex-direction:column;overflow:hidden;opacity:0;pointer-events:none;transform:translate(-50%,-46%) scale(.9);transition:transform .38s cubic-bezier(.34,1.45,.5,1),opacity .25s}
body.open #shade{opacity:1;pointer-events:auto}
body.open #drawer{opacity:1;pointer-events:auto;transform:translate(-50%,-50%) scale(1)}
.dh{display:flex;justify-content:space-between;align-items:center;padding:14px 20px;font-size:17px;background:linear-gradient(90deg,#1b3a76,#14264a)}
.tabs{position:relative;display:flex;border-bottom:1px solid var(--ln);padding:0 12px;overflow-x:auto;flex:none}
.tab{background:none;border:0;border-radius:0;padding:12px 16px;color:var(--mu);white-space:nowrap}.tab.on,.tab:hover{background:none;color:#fff}
.ind{position:absolute;bottom:0;height:3px;background:var(--gd);border-radius:2px;transition:left .3s,width .3s}
#panes{flex:1;overflow:auto;padding:16px 22px}
.pane{display:none}
.pane.on{display:grid;grid-template-columns:1fr 1fr;column-gap:34px;align-content:start;animation:fade .3s}
.pane>div{grid-column:1/-1}
@media(max-width:700px){.pane.on{grid-template-columns:1fr}}
@keyframes fade{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}
#panes label{display:flex;justify-content:space-between;align-items:center;gap:10px;margin:8px 0}
#panes label>span{flex:1}
#panes input[type=color]{width:46px;height:28px;border:0;background:none;padding:0}
#panes input[type=range]{width:150px}
#panes input[type=text],#panes input[type=time]{width:190px}
.gal{display:grid;grid-template-columns:repeat(auto-fill,minmax(110px,1fr));gap:10px;margin-bottom:14px}
.tgal{display:grid;grid-template-columns:repeat(auto-fill,minmax(130px,1fr));gap:10px;margin-bottom:14px}
.tcard{padding:10px;border-radius:12px;border:2px solid var(--ln);cursor:pointer;display:flex;flex-direction:column;gap:6px;transition:transform .15s,border-color .15s}
.tcard:hover{transform:translateY(-2px);border-color:var(--gd)}
.tcard .sw{display:flex;gap:5px}.tcard .sw i{width:18px;height:18px;border-radius:50%;display:inline-block;border:1px solid #fff4}
.tcard b{font-size:13px}.tcard small{font-size:11px;opacity:.75}
.pre{height:64px;border-radius:10px;border:2px solid transparent;cursor:pointer;display:flex;align-items:flex-end;padding:5px 8px;font-size:12px;position:relative;text-shadow:0 1px 3px #000;transition:transform .15s,border-color .15s}
.pre:hover{transform:translateY(-2px) scale(1.04);border-color:var(--gd)}
.pre i{position:absolute;top:4px;right:8px;font-style:normal;color:var(--gd)}
.hint{color:var(--mu);font-size:12px;margin:10px 0 6px}.sc{display:block;width:100%;margin-top:6px;text-align:left;max-width:none}
</style>
<header><span class="logo">♱ BibleShow</span>
<input id="q" autofocus autocomplete="off" spellcheck="false" placeholder="ps 23 1 · 1cor13.4 · is 5 3 · sau cuvinte cheie">
<button class="ghost" id="bSet">⚙ Setări</button></header>
<div id="app">
<div class="stack">
 <section class="pnl grow"><h3>Referință</h3><div class="ver">✓ <span id="verName">—</span></div>
  <input id="bf" placeholder="Filtru cărți…"><div class="scroll" id="books"></div>
  <div class="refrow"><label>Capitol<input id="nch" type="number" min="1" value="1"></label><label>Verset<input id="nv" type="number" min="1" value="1"></label><button class="go" id="bView">Afișează</button></div></section>
 <section class="pnl"><h3>Control</h3><div class="ctl"><button id="bPrev">▲ Anterior</button><button id="bNext">▼ Următor</button>
  <button id="bFreeze">❄ Freeze</button><button class="stop" id="bHide">■ Ascunde</button><button class="go wide" id="bShow">▶ Proiectează</button></div></section></div>
<section class="pnl"><h3><span id="vh">Versete</span><span><button class="mini" id="cPrev">‹ Cap.</button> <button class="mini" id="cNext">Cap. ›</button></span></h3><div class="scroll" id="list"></div></section>
<div class="stack">
 <section class="pnl"><h3>Monitor</h3><div id="pvw"><div id="pv"><iframe src="/live" scrolling="no"></iframe></div></div>
  <div class="bar"><span class="dot" id="dot"></span><span id="liveTxt">Ascuns</span>
  <div class="seg" title="Când nu e verset pe ecran"><button id="sClock">🕒 Ceas</button><button id="sBlack">⬛ Black</button></div><button id="bLive">⛶ /live</button></div></section>
 <section class="pnl grow"><h3>Teme și fundaluri <button class="mini" id="bMore">⚙ Mai multe</button></h3><div class="scroll"><div id="themes"></div></div></section>
 <div class="row2">
  <section class="pnl"><h3>Căutare</h3><div class="fm"><input type="text" id="sq" style="width:100%" placeholder="cuvinte…">
   <label>Interval <select id="sr"><option value="bible">Biblia</option><option value="ot">V. Testament</option><option value="nt">N. Testament</option><option value="book">Cartea curentă</option></select></label>
   <label>Cu diacritice <input type="checkbox" id="sa"></label><label>Cuvinte întregi <input type="checkbox" id="sw"></label><label>Wildcards * ? <input type="checkbox" id="sx"></label>
   <button class="go" id="bSearch" style="width:100%">Caută</button></div></section>
  <section class="pnl"><h3>Istoric</h3><div class="scroll" id="hist"></div></section></div></div>
<div class="stack">
 <section class="pnl grow"><h3>Program</h3><div class="scroll" id="prog"></div>
  <div class="bar2"><button id="pAdd">Adaugă</button><button id="pNew">Nou</button><button id="pLoad">Încarcă</button><button id="pSave">Salvează</button></div><input type="file" id="pFile" accept=".json" hidden></section>
 <section class="pnl"><h3>AutoPlay</h3><div class="fm">
  <label>Durată (secunde) <input type="number" id="apDur" min="1" value="8" style="width:70px"></label>
  <label>Buclă continuă <input type="checkbox" id="apLoop" checked></label><label>Amestecă versetele <input type="checkbox" id="apShuf"></label>
  <label>Tranziție (ms) <input type="range" min="0" max="2000" step="50" data-s="fade"></label>
  <button class="go" id="apPlay" style="width:100%">▶ Play</button></div></section></div></div>
<footer><span id="status"></span><span>Enter proiectează · ↑/↓ verset · Esc ascunde · F5 resincronizare · /live: dublu-click = fullscreen</span></footer>
<div id="shade"></div>
<div id="drawer"><div class="dh"><b>⚙ Setări</b><button id="dx">✕</button></div><div class="tabs" id="tabs"><span class="ind"></span></div><div id="panes"></div></div>
<script>
const $=s=>document.querySelector(s),q=$('#q'),norm=s=>s.normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
const api=async(u,o)=>(await fetch(u,o)).json();
const post=o=>api('/api/state',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(o)});
const mk=(t,c,x)=>{const e=document.createElement(t);if(c)e.className=c;if(x!==undefined)e.textContent=x;return e};
const say=m=>{$('#status').textContent=m};
const ls={get:k=>{try{return JSON.parse(localStorage.getItem(k))}catch(e){return null}},set:(k,v)=>{try{localStorage.setItem(k,JSON.stringify(v))}catch(e){}}};
let books=[],bk=null,mode='chapter',cur=null,items=[],idx=-1,last={visible:false,label:'',text:''},frozen=false,mediaFiles=[],tk='';
let prog=ls.get('prog')||[],hist=ls.get('hist')||[],ap={t:null,i:-1,k:-1,order:[]};
const FONTS=[['Georgia, serif','Georgia'],['system-ui, sans-serif','Sistem'],["'Times New Roman', serif",'Times'],['Arial, sans-serif','Arial'],["'Courier New', monospace",'Courier']];
const POS=[['c','Centru'],['tl','Stânga sus'],['tr','Dreapta sus'],['bl','Stânga jos'],['br','Dreapta jos'],['bc','Jos centru']];
const CORN=[['tl','Stânga sus'],['tr','Dreapta sus'],['bl','Stânga jos'],['br','Dreapta jos']];
const TABS=[
 {t:'Afișare',post:'screens',items:[
  ['aspect','Raport ecran (previzualizare)','select',[['16/9','16:9'],['16/10','16:10'],['4/3','4:3'],['21/9','21:9']]],
  ['margin','Margini','range',[0,20,1]],['align','Aliniere text','select',[['center','Centru'],['left','Stânga'],['right','Dreapta']]],
  ['maxFont','Mărime maximă font','range',[4,16,1]],['idleMode','Când nu e verset','select',[['clock','Ceas / widgeturi'],['black','Black screen']]]]},
 {t:'Fundal',pre:'gallery',items:[
  ['bgType','Tip fundal','select',[['solid','Culoare'],['gradient','Gradient'],['animated','Animat'],['media','Imagine/video/GIF']]],
  ['anim','Animație','select',[['aurora','Aurora'],['shift','Gradient viu'],['stars','Stele'],['bokeh','Bokeh']]],
  ['animSpeed','Viteză animație','range',[0.2,3,0.1]],['color1','Culoare 1','color'],['color2','Culoare 2','color'],['color3','Culoare accent','color'],
  ['angle','Unghi gradient','range',[0,360,5]],['media','Fișier media','media'],['media','Încarcă fișier','upload'],['overlay','Întunecare (overlay)','range',[0,0.9,0.05]]]},
 {t:'Text',items:[['fontFamily','Font','select',FONTS],['textColor','Culoare text','color'],['labelColor','Culoare referință','color'],['showLabel','Referință vizibilă','check'],
  ['verseAnim','Animație tranziție verset','select',[['fade','Fade lin'],['slide-up','Glisare sus'],['slide-left','Glisare laterală'],['zoom','Zoom ușor'],['blur','Blur / Dizolvare'],['none','Fără animație']]],
  ['fade','Durată tranziție (ms)','range',[0,2000,50]]]},
 {t:'Ceas',items:[
  ['clockStyle','Stil','select',[['digital','Digital'],['analog','Analogic']]],['format24','Format 24 de ore','check'],['showSeconds','Arată secundele','check'],
  ['blinkColon','Două puncte pâlpâitoare','check'],['clockSize','Mărime','range',[8,40,1]],['clockColor','Culoare','color'],
  ['clockFont','Font ceas','select',[['','Ca textul'],...FONTS]],['clockPos','Poziție','select',POS],
  ['showDate','Arată data','check'],['dateStyle','Format dată','select',[['long','Lung'],['short','Scurt'],['num','Numeric']]]]},
 {t:'Widgeturi',items:[
  ['title','Mesaj deasupra ceasului','text'],['titleSize','Mărime mesaj','range',[2,14,1]],
  ['cdOn','Numărătoare inversă','check'],['cdTime','Ora țintă','time'],['cdLabel','Etichetă','text'],
  ['tickOn','Banner derulant','check'],['tickText','Text banner','text'],['tickSpeed','Viteză banner','range',[1,10,1]],
  ['logoOn','Logo','check'],['logoFile','Fișier logo','media'],['logoFile','Încarcă logo','upload'],['logoPos','Colț','select',CORN],['logoSize','Mărime logo','range',[4,30,1]]]},
 {t:'Themes',pre:'themesTab',items:[
  ['uiBg','1. Culoare fundal panou','color'],['uiAccent','2. Culoare accent / butoane','color'],['uiGold','3. Culoare evidențiere / titluri','color']]}];
const PRE=[
 {n:'Noapte',s:{bgType:'gradient',color1:'#0b1d3a',color2:'#000000'}},{n:'Aur',s:{bgType:'gradient',color1:'#3a2a0b',color2:'#0c0802'}},
 {n:'Pădure',s:{bgType:'gradient',color1:'#0f3a2a',color2:'#030d09'}},{n:'Vișiniu',s:{bgType:'gradient',color1:'#3a0f1e',color2:'#0d0307'}},
 {n:'Negru',s:{bgType:'solid',color1:'#000000',color2:'#000000'}},{n:'Aurora ▶',s:{bgType:'animated',anim:'aurora',color1:'#050b1a',color2:'#2a6cff',color3:'#19c9a5'}},
 {n:'Stele ▶',s:{bgType:'animated',anim:'stars',color1:'#050816',color2:'#0b1d3a',color3:'#ffffff'}},{n:'Bokeh ▶',s:{bgType:'animated',anim:'bokeh',color1:'#1a0b2e',color2:'#0b0b1a',color3:'#f5c542'}},
 {n:'Viu ▶',s:{bgType:'animated',anim:'shift',color1:'#0b1d3a',color2:'#3d1f6b',color3:'#0f6b6b'}}];
function ctl([k,l,t,o]){const lab=mk('label');lab.append(mk('span','',l));let e;
 if(t==='upload'){e=mk('input');e.type='file';e.accept='image/*,video/*';
  e.onchange=async ev=>{const fd=new FormData();fd.append('file',ev.target.files[0]);const r=await api('/api/upload',{method:'POST',body:fd});await loadMedia();post({settings:{[k]:r.name}})};lab.append(e);return lab}
 if(t==='select'){e=mk('select');o.forEach(([v,x])=>{const op=mk('option','',x);op.value=v;e.append(op)})}
 else if(t==='media')e=mk('select','mediaSel');
 else{e=mk('input');e.type={color:'color',range:'range',check:'checkbox',text:'text',time:'time'}[t];if(t==='range'){e.min=o[0];e.max=o[1];e.step=o[2]||1}}
 e.dataset.s=k;lab.append(e);return lab}
const UI_THEMES=[
 {n:'1. Midnight Blue',d:'Albastru clasic',s:{uiBg:'#0a1120',uiAccent:'#3d8bff',uiGold:'#f5c542',bgType:'gradient',color1:'#0b1d3a',color2:'#000000',textColor:'#ffffff',labelColor:'#f5c542'}},
 {n:'2. Royal Gold',d:'Auriu & abanos',s:{uiBg:'#120e07',uiAccent:'#d99b26',uiGold:'#ffd466',bgType:'gradient',color1:'#2b1e08',color2:'#080603',textColor:'#fff8e7',labelColor:'#ffd466'}},
 {n:'3. Emerald Sanctuary',d:'Verde smarald',s:{uiBg:'#071611',uiAccent:'#1ea87a',uiGold:'#7ae5be',bgType:'gradient',color1:'#0c3325',color2:'#030b08',textColor:'#ecfdf5',labelColor:'#7ae5be'}},
 {n:'4. Crimson Velvet',d:'Vișiniu & rubin',s:{uiBg:'#18090e',uiAccent:'#d63c5e',uiGold:'#ff9eb3',bgType:'gradient',color1:'#380e1c',color2:'#0b0306',textColor:'#fff1f4',labelColor:'#ff9eb3'}},
 {n:'5. Amethyst Dusk',d:'Violet profund',s:{uiBg:'#120b1f',uiAccent:'#8b5cf6',uiGold:'#d8b4fe',bgType:'gradient',color1:'#261347',color2:'#080410',textColor:'#f5f3ff',labelColor:'#d8b4fe'}},
 {n:'6. Obsidian Pure',d:'Negru OLED',s:{uiBg:'#050507',uiAccent:'#3b82f6',uiGold:'#e2e8f0',bgType:'solid',color1:'#000000',color2:'#000000',textColor:'#ffffff',labelColor:'#94a3b8'}},
 {n:'7. Arctic Frost',d:'Albastru glaciar',s:{uiBg:'#091522',uiAccent:'#0ea5e9',uiGold:'#7dd3fc',bgType:'gradient',color1:'#0c2b47',color2:'#040c14',textColor:'#f0f9ff',labelColor:'#7dd3fc'}},
 {n:'8. Warm Sepia',d:'Pergament cald',s:{uiBg:'#17120e',uiAccent:'#c27838',uiGold:'#f3c18c',bgType:'gradient',color1:'#2e2218',color2:'#0d0906',textColor:'#fdf6ed',labelColor:'#f3c18c'}},
 {n:'9. Aurora Borealis',d:'Animație nordică',s:{uiBg:'#06111a',uiAccent:'#14b8a6',uiGold:'#5eead4',bgType:'animated',anim:'aurora',color1:'#050b1a',color2:'#2a6cff',color3:'#19c9a5',textColor:'#ffffff',labelColor:'#5eead4'}},
 {n:'10. Sunset Amber',d:'Apus cald',s:{uiBg:'#1a0e0a',uiAccent:'#f97316',uiGold:'#fdba74',bgType:'gradient',color1:'#451a08',color2:'#0f0603',textColor:'#fff7ed',labelColor:'#fdba74'}}
];
function themesTab(){const g=mk('div','tgal');
 UI_THEMES.forEach(t=>{const d=mk('div','tcard'),s=t.s,sw=mk('div','sw');
  d.style.background=s.uiBg;
  [s.uiBg,s.uiAccent,s.uiGold].forEach(c=>{const dot=mk('i');dot.style.background=c;sw.append(dot)});
  const b=mk('b','',t.n);b.style.color=s.uiGold;
  const sm=mk('small','',t.d);
  d.append(sw,b,sm);
  d.onclick=()=>{post({settings:s});say('Temă aplicată: '+t.n)};
  g.append(d)});
 return g}
function gallery(){const g=mk('div','gal');
 PRE.forEach(p=>{const d=mk('div','pre',p.n),s=p.s;d.style.background=`linear-gradient(160deg,${s.color1},${s.color2})`;
  if(s.bgType==='animated')d.append(mk('i','','✦'));d.onclick=()=>{post({settings:{angle:160,...s}});q.focus()};g.append(d)});return g}
function screens(){const w=mk('div'),box=mk('div'),b=mk('button','','🖥 Detectează ecrane');
 b.onclick=async()=>{box.textContent='';if(!window.getScreenDetails){box.textContent='Cere Chrome/Edge 100+. Alternativ: --app + regulă de fereastră.';return}
  try{const d=await getScreenDetails();d.screens.forEach((s,i)=>{const x=mk('button','sc',(s.label||'Ecran '+(i+1))+' · '+s.width+'×'+s.height+(s.isPrimary?' ★':''));
   x.onclick=()=>window.open('/live','bsLive',`left=${s.availLeft},top=${s.availTop},width=${s.availWidth},height=${s.availHeight}`);box.append(x)})}catch(e){box.textContent='Permisiune refuzată.'}};
 w.append(mk('p','hint','Deschide /live direct pe ecranul dorit, apoi dublu-click pentru fullscreen.'),b,box);return w}
let tabI=0;
function openTab(i){tabI=i;const tb=$('#tabs');[...tb.querySelectorAll('.tab')].forEach((b,j)=>b.classList.toggle('on',i===j));
 [...$('#panes').children].forEach((p,j)=>p.classList.toggle('on',i===j));const b=tb.querySelectorAll('.tab')[i],n=tb.querySelector('.ind');n.style.left=b.offsetLeft+'px';n.style.width=b.offsetWidth+'px'}
function drawer(o){document.body.classList.toggle('open',o);if(o)setTimeout(()=>openTab(tabI),60);else q.focus()}
TABS.forEach((T,i)=>{const b=mk('button','tab',T.t);b.onclick=()=>openTab(i);$('#tabs').append(b);
 const p=mk('div','pane');if(T.pre==='gallery')p.append(gallery());else if(T.pre==='themesTab')p.append(themesTab());T.items.forEach(it=>p.append(ctl(it)));if(T.post)p.append(screens());$('#panes').append(p)});
$('#bSet').onclick=()=>drawer(!document.body.classList.contains('open'));$('#dx').onclick=$('#shade').onclick=()=>drawer(false);
document.querySelectorAll('[data-s]').forEach(el=>{el.addEventListener('input',()=>post({settings:{[el.dataset.s]:
 el.type==='checkbox'?el.checked:el.type==='range'?Number(el.value):el.value}}))});
function now(){$('#dot').classList.toggle('on',!!last.visible);$('#liveTxt').textContent=last.visible?last.label+' — '+last.text:'Ascuns'}
function project(label,text){if(frozen){say('❄ Înghețat – apasă Freeze pentru a continua');return false}
 last={visible:true,label,text};post(last);now();hist=[{label,text},...hist.filter(h=>h.label!==label)].slice(0,40);ls.set('hist',hist);renderHist();return true}
function hl(el,text,spans){if(!spans||!spans.length){el.textContent=text;return}let p=0;spans.forEach(([a,b])=>{if(a<p)return;el.append(text.slice(p,a),mk('mark','',text.slice(a,b)));p=b});el.append(text.slice(p))}
const lab=it=>mode==='chapter'?cur.bookName+' '+cur.chapter+':'+it.v:it.bookName+' '+it.chapter+':'+it.verse;
function renderBooks(){const f=norm($('#bf').value),box=$('#books');box.textContent='';let sec=-1;
 books.forEach(b=>{if(f&&!norm(b.name).includes(f))return;const s=b.i<39?0:1;
  if(s!==sec){sec=s;box.append(mk('div','sec',s?'Noul Testament':'Vechiul Testament'))}
  const d=mk('div','bk'+(bk&&bk.code===b.code?' on':''),b.name);d.onclick=()=>{bk=b;loadChapter(b.code,b.chs[0],1,false);q.focus()};box.append(d)})}
function highlightOnly(){[...$('#list').children].forEach((c,i)=>c.classList.toggle('on',i===idx));$('#list').children[idx]?.scrollIntoView({block:'nearest'})}
function renderList(){const l=$('#list');l.textContent='';$('#vh').textContent=mode==='chapter'?(cur?cur.bookName+' '+cur.chapter:'Versete'):'Rezultate ('+items.length+')';
 items.forEach((it,i)=>{const d=mk('div','card'+(i===idx?' on':'')),n=mk('div','cn'),cb=mk('div','cb'),b1=mk('button','pl','▶'),b2=mk('button','','+'),t=mk('div','ct');
  cb.append(b1,b2);n.append(mk('div','cl',mode==='chapter'?cur.chapter+' : '+it.v:it.bookName+' '+it.chapter+':'+it.verse),cb);hl(t,it.text,it.spans);
  b1.onclick=e=>{e.stopPropagation();idx=i;select()};b2.onclick=e=>{e.stopPropagation();addProg(it)};
  d.onclick=()=>{if(mode==='chapter'){idx=i;highlightOnly()}else loadChapter(it.book,it.chapter,it.verse,false)};d.append(n,t);l.append(d)})}
function select(){const it=items[idx];if(!it)return;project(lab(it),it.text);
 [...$('#list').children].forEach((c,i)=>c.classList.toggle('on',i===idx));$('#list').children[idx]?.scrollIntoView({block:'nearest'})}
function setChapter(r,show){mode='chapter';cur=r;items=r.verses.map(([v,text])=>({v,text}));const found=items.findIndex(i=>i.v===r.verse);idx=found;
 bk=books.find(b=>b.code===r.book)||bk;$('#nch').value=r.chapter;$('#nv').value=r.verse;renderBooks();renderList();if(show)select();else if(found>=0)$('#list').children[found]?.scrollIntoView({block:'nearest'});say(r.bookName+' '+r.chapter+' · '+items.length+' versete')}
async function loadChapter(book,ch,v,show){const r=await api(`/api/chapter?book=${book}&chapter=${ch}&verse=${v}`);if(r.type==='ref')setChapter(r,show);else say(r.msg)}
function showResults(r){mode='search';items=r;idx=-1;renderList();say(r.length+' rezultate – ↑/↓ sau click')}
async function submit(){const v=q.value.trim();if(!v)return;const r=await api('/api/lookup?q='+encodeURIComponent(v));
 if(r.type==='ref'){setChapter(r,false);q.select()}else if(r.type==='search'){showResults(r.results);q.select()}else say(r.msg)}
async function doSearch(){const v=$('#sq').value.trim();if(!v)return;const rg=$('#sr').value==='book'&&bk?bk.code:$('#sr').value;
 const r=await api('/api/search?'+new URLSearchParams({q:v,range:rg,accent:+$('#sa').checked,whole:+$('#sw').checked,wild:+$('#sx').checked}));
 if(r.length)showResults(r);else say('Nicio potrivire pentru „'+v+'”')}
function view(){if(bk)loadChapter(bk.code,+$('#nch').value||1,+$('#nv').value||1,false)}
function move(d){if(!items.length)return;const ni=idx+d;
 if(ni>=0&&ni<items.length){idx=ni;select()}else if(mode==='chapter')chap(d)}
function chap(d){if(!cur||!bk)return;const n=cur.chapter+d;if(n>=bk.chs[0]&&n<=bk.chs[bk.chs.length-1])loadChapter(cur.book,n,d>0?1:-1,true)}
function hide(){last.visible=false;post({visible:false});now()}
function resync(){post(last);say('Resincronizat cu /live')}
function renderHist(){const l=$('#hist');l.textContent='';hist.forEach(h=>{const d=mk('div','pi',h.label);d.title=h.text;d.onclick=()=>project(h.label,h.text);l.append(d)})}
function saveProg(){ls.set('prog',prog);renderProg()}
function addProg(it){if(!it)return;prog.push({label:lab(it),text:it.text});saveProg();say('Adăugat în program: '+lab(it))}
function renderProg(){const l=$('#prog');l.textContent='';prog.forEach((p,i)=>{const d=mk('div','pi'+(i===ap.i?' on':'')),x=mk('button','mini','✕');
 x.onclick=e=>{e.stopPropagation();prog.splice(i,1);saveProg()};d.append(mk('span','',p.label),x);d.onclick=()=>project(p.label,p.text);l.append(d)})}
function apStop(){clearTimeout(ap.t);ap.t=null;ap.i=-1;$('#apPlay').textContent='▶ Play';renderProg()}
function apStep(){if(!prog.length)return apStop();ap.k++;
 if(ap.k>=ap.order.length){if(!$('#apLoop').checked)return apStop();ap.k=0}
 ap.i=ap.order[ap.k];renderProg();const p=prog[ap.i];project(p.label,p.text);ap.t=setTimeout(apStep,Math.max(1,+$('#apDur').value||8)*1000)}
function apStart(){if(!prog.length){say('Programul e gol – adaugă versete cu +');return}ap.order=[...prog.keys()];
 if($('#apShuf').checked)for(let i=ap.order.length-1;i>0;i--){const j=Math.floor(Math.random()*(i+1));[ap.order[i],ap.order[j]]=[ap.order[j],ap.order[i]]}
 ap.k=-1;$('#apPlay').textContent='■ Stop';apStep()}
function renderThemes(s){const g=$('#themes');g.textContent='';
 PRE.forEach(p=>{const d=mk('div','tt'),x=p.s;d.style.background=`linear-gradient(160deg,${x.color1},${x.color2})`;d.append(mk('b','',p.n));
  if(x.bgType==='animated')d.append(mk('i','','✦'));d.onclick=()=>{post({settings:{angle:160,...x}});q.focus()};g.append(d)});
 mediaFiles.forEach(f=>{const v=/\.(mp4|webm|ogv|mkv|mov)$/i.test(f),d=mk('div','tt'+(s.bgType==='media'&&s.media===f?' sel':''));d.title=f;
  d.style.background=v?'#16213a':`#000 center/cover url("/media/${encodeURIComponent(f)}")`;if(v)d.append(mk('b','','▶ '+f));
  d.onclick=()=>{post({settings:{bgType:'media',media:f}});q.focus()};g.append(d)})}
addEventListener('keydown',e=>{
 if(e.key==='F5'){e.preventDefault();resync();return}
 if(e.key==='Escape'){e.preventDefault();if(document.body.classList.contains('open'))drawer(false);else{hide();apStop()}return}
 if(document.body.classList.contains('open'))return;
 const t=e.target,inp=t.matches('input,select,textarea');
 if(e.key==='Enter'){if(t===q){e.preventDefault();submit()}else if(t.id==='sq'){e.preventDefault();doSearch()}else if(t.id==='nch'||t.id==='nv'){e.preventDefault();view()}return}
 if(e.key==='ArrowDown'||e.key==='ArrowUp'){if(inp&&t!==q)return;e.preventDefault();move(e.key==='ArrowDown'?1:-1)}
 else if(!inp&&e.key.length===1&&!e.ctrlKey&&!e.metaKey&&!e.altKey)q.focus()});
$('#bShow').onclick=()=>{idx>=0?select():submit()};$('#bHide').onclick=hide;$('#bPrev').onclick=()=>move(-1);$('#bNext').onclick=()=>move(1);
$('#bFreeze').onclick=e=>{frozen=!frozen;e.target.classList.toggle('on-btn',frozen);e.target.textContent=frozen?'❄ Înghețat':'❄ Freeze'};
$('#bLive').onclick=()=>window.open('/live','bsLive','width=1280,height=720');$('#bMore').onclick=()=>drawer(true);
$('#sClock').onclick=()=>post({settings:{idleMode:'clock'}});$('#sBlack').onclick=()=>post({settings:{idleMode:'black'}});
$('#bf').oninput=renderBooks;$('#bView').onclick=view;$('#bSearch').onclick=doSearch;$('#cPrev').onclick=()=>chap(-1);$('#cNext').onclick=()=>chap(1);
$('#apPlay').onclick=()=>ap.t?apStop():apStart();
$('#pAdd').onclick=()=>addProg(items[idx]);$('#pNew').onclick=()=>{prog=[];saveProg()};
$('#pSave').onclick=()=>{const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(prog,null,1)],{type:'application/json'}));a.download='program.json';a.click()};
$('#pLoad').onclick=()=>$('#pFile').click();
$('#pFile').onchange=async e=>{try{const d=JSON.parse(await e.target.files[0].text());if(Array.isArray(d)){prog=d.filter(x=>x&&x.label&&x.text);saveProg()}}catch(err){say('Fișier de program invalid')}};
const pv=$('#pv'),ifr=pv.querySelector('iframe');let asp='16/9';
function fitPv(){const[x,y]=asp.split('/').map(Number);pv.style.aspectRatio=x+'/'+y;ifr.style.height=(1280*y/x)+'px';ifr.style.transform='scale('+pv.clientWidth/1280+')'}
new ResizeObserver(fitPv).observe(pv);
function applyUiTheme(s){const r=document.documentElement.style;
 if(s.uiBg){r.setProperty('--bg',s.uiBg);r.setProperty('--pn','color-mix(in srgb,'+s.uiBg+' 84%,#ffffff)');r.setProperty('--ln','color-mix(in srgb,'+s.uiBg+' 70%,#ffffff)')}
 if(s.uiAccent)r.setProperty('--ac',s.uiAccent);
 if(s.uiGold)r.setProperty('--gd',s.uiGold)}
function sync(st){last={visible:st.visible,label:st.label,text:st.text};now();const s=st.settings;applyUiTheme(s);
 $('#sClock').classList.toggle('on',s.idleMode==='clock');$('#sBlack').classList.toggle('on',s.idleMode==='black');
 if(s.aspect!==asp){asp=s.aspect;fitPv()}
 const k=s.bgType+s.media+mediaFiles.join();if(k!==tk){tk=k;renderThemes(s)}
 document.querySelectorAll('[data-s]').forEach(el=>{if(el===document.activeElement)return;const v=s[el.dataset.s];if(el.type==='checkbox')el.checked=!!v;else el.value=v})}
async function loadMedia(){mediaFiles=await api('/api/media');tk='';document.querySelectorAll('.mediaSel').forEach(s=>{s.innerHTML='<option value="">—</option>'+mediaFiles.map(x=>'<option>'+x.replace(/[<&]/g,'')+'</option>').join('')})}
(async()=>{books=await api('/api/books');renderBooks();await loadMedia();sync(await api('/api/state'));renderProg();renderHist();
 const i=await api('/api/info');$('#verName').textContent=i.name;say('Biblie: '+i.name+' · '+i.verses+' versete'+(i.demo?' · mod DEMO':''));
 if(books.length){bk=books[0];loadChapter(bk.code,bk.chs[0],1,false)}q.focus();
 new EventSource('/api/events').onmessage=e=>sync(JSON.parse(e.data))})();
</script></html>"""

# ---------------------------------------------------------------- UI proiecție
LIVE_HTML = r"""<!doctype html><html lang="ro"><meta charset="utf-8"><title>BibleShow – Live</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
html,body{margin:0;height:100%;overflow:hidden;background:#000}
body{--c1:#000;--c2:#000;--c3:#fff;--dur:20s}
body.idle{cursor:none}
#bg,#vid,#ov,#cv,#au{position:absolute;inset:0;width:100%;height:100%}
#vid{object-fit:cover;display:none}#cv,#au{display:none;pointer-events:none}#au{overflow:hidden}
#au i{position:absolute;width:60vmax;height:60vmax;border-radius:50%;filter:blur(9vmax);opacity:.55;animation:drift var(--dur) ease-in-out infinite alternate}
#au i:nth-child(1){left:-15vmax;top:-20vmax;background:var(--c2)}
#au i:nth-child(2){right:-20vmax;bottom:-25vmax;background:var(--c3);animation-delay:calc(var(--dur) / -2)}
#au i:nth-child(3){left:25vw;top:30vh;width:45vmax;height:45vmax;background:var(--c2);opacity:.35;animation-delay:calc(var(--dur) / -4)}
@keyframes drift{from{transform:translate(0,0) scale(1)}to{transform:translate(14vw,10vh) scale(1.25)}}
#bg.shift{background-size:300% 300% !important;animation:shift var(--dur) ease-in-out infinite}
@keyframes shift{0%{background-position:0 50%}50%{background-position:100% 50%}100%{background-position:0 50%}}
body.black #bg,body.black #vid,body.black #ov,body.black #cv,body.black #au,body.black #logo,body.black #tick{display:none !important}
#verse,#clock{position:absolute;inset:0;opacity:0;transition:opacity var(--fade,350ms);color:#fff;text-shadow:0 .04em .14em rgba(0,0,0,.65)}
#verse.on,#clock.on{opacity:1}
#verse{display:flex;flex-direction:column;box-sizing:border-box;padding:6vh 7vw}
#box{flex:1;min-height:0;display:flex;align-items:center;justify-content:center}
#txt{width:100%;text-align:center;line-height:1.25;overflow-wrap:anywhere;font-size:40px}
#ref{text-align:center;font-size:4.5vh;padding-top:2vh;font-weight:600}
@keyframes vSlideUp{from{opacity:0;transform:translateY(4vh)}to{opacity:1;transform:none}}
@keyframes vSlideLeft{from{opacity:0;transform:translateX(5vw)}to{opacity:1;transform:none}}
@keyframes vZoom{from{opacity:0;transform:scale(.92)}to{opacity:1;transform:scale(1)}}
@keyframes vBlur{from{opacity:0;filter:blur(14px)}to{opacity:1;filter:blur(0)}}
#verse.anim-slide-up #box,#verse.anim-slide-up #ref{animation:vSlideUp var(--fade,350ms) cubic-bezier(.22,1,.36,1) both}
#verse.anim-slide-left #box,#verse.anim-slide-left #ref{animation:vSlideLeft var(--fade,350ms) cubic-bezier(.22,1,.36,1) both}
#verse.anim-zoom #box,#verse.anim-zoom #ref{animation:vZoom var(--fade,350ms) cubic-bezier(.22,1,.36,1) both}
#verse.anim-blur #box,#verse.anim-blur #ref{animation:vBlur var(--fade,350ms) ease-out both}
#clock{display:flex;flex-direction:column;align-items:center;justify-content:center;box-sizing:border-box;padding:5vh 5vw;text-align:center}
#time{font-size:24vh;font-weight:300;font-variant-numeric:tabular-nums;line-height:1}
#an{display:none;overflow:visible}#an line{stroke:currentColor;stroke-linecap:round}#an #sh{stroke:#f5c542}
#title{font-weight:600;margin-bottom:2vh;display:none}
#date{margin-top:2vh;text-transform:capitalize;opacity:.9}
#cd{margin-top:2.5vh;color:#f5c542;font-variant-numeric:tabular-nums}
#logo{position:fixed;display:none;max-width:40vw;object-fit:contain;filter:drop-shadow(0 2px 6px #0008)}
#tick{position:fixed;left:0;right:0;bottom:0;height:6vh;display:none;align-items:center;overflow:hidden;background:rgba(0,0,0,.55);color:#fff;font-size:3.4vh}
#tk{display:inline-block;white-space:nowrap}
@keyframes mq{from{transform:translateX(100vw)}to{transform:translateX(-100%)}}
#fsb{position:fixed;right:14px;bottom:8vh;z-index:9;opacity:0;transition:opacity .3s;background:#0008;color:#fff;border:1px solid #fff4;border-radius:8px;padding:8px 12px;cursor:pointer}
body:not(.idle) #fsb{opacity:.85}
</style>
<body class="idle"><div id="bg"></div><div id="au"><i></i><i></i><i></i></div><canvas id="cv"></canvas><video id="vid" muted loop playsinline></video><div id="ov"></div>
<div id="verse"><div id="box"><div id="txt"></div></div><div id="ref"></div></div>
<div id="clock"><div id="title"></div><div id="time"></div><svg id="an" viewBox="-100 -100 200 200"></svg><div id="date"></div><div id="cd"></div></div>
<img id="logo" alt=""><div id="tick"><span id="tk"></span></div>
<button id="fsb">⛶ Fullscreen (F)</button>
<script>
const $=s=>document.querySelector(s),txt=$('#txt'),box=$('#box'),vid=$('#vid');let S=null,raf=0,ckey='';
const DS={long:{weekday:'long',day:'numeric',month:'long',year:'numeric'},short:{weekday:'short',day:'numeric',month:'short'},num:{day:'2-digit',month:'2-digit',year:'numeric'}};
const POS={c:['center','center'],tl:['flex-start','flex-start'],tr:['flex-end','flex-start'],bl:['flex-start','flex-end'],br:['flex-end','flex-end'],bc:['center','flex-end']};
(function(){let h='';for(let i=0;i<12;i++)h+=`<line x1="0" y1="-88" x2="0" y2="${i%3?-80:-72}" stroke-width="${i%3?2:4}" transform="rotate(${i*30})"/>`;
 $('#an').innerHTML=h+'<line id="hh" y2="-48" stroke-width="7"/><line id="mh" y2="-72" stroke-width="5"/><line id="sh" y2="-80" stroke-width="2"/>'})();
function canvas(kind,s){cancelAnimationFrame(raf);const c=$('#cv'),x=c.getContext('2d'),spd=s.animSpeed;c.width=innerWidth;c.height=innerHeight;
 const st=kind==='stars',P=Array.from({length:st?140:26},()=>({x:Math.random(),y:Math.random(),r:st?Math.random()*1.6+.4:Math.random()*60+20,v:Math.random()*.6+.2,p:Math.random()*6}));let last=0;
 (function f(t){raf=requestAnimationFrame(f);if(t-last<33)return;last=t;x.clearRect(0,0,c.width,c.height);
  P.forEach(p=>{p.y-=p.v*.0004*spd*(st?.4:1);if(p.y<-.1)p.y=1.1;x.globalAlpha=st?.4+.6*Math.abs(Math.sin(t/1000*spd+p.p)):.12;
   x.fillStyle=st?'#fff':s.color3;x.beginPath();x.arc(p.x*c.width,p.y*c.height,p.r,0,7);x.fill()})})()}
function applyBg(s){const bg=$('#bg'),kind=s.bgType==='animated'?s.anim:'';let isVid=false;const b=document.body.style;
 b.setProperty('--c1',s.color1);b.setProperty('--c2',s.color2);b.setProperty('--c3',s.color3);b.setProperty('--dur',(20/s.animSpeed)+'s');b.setProperty('--fade',s.fade+'ms');
 bg.className=kind==='shift'?'shift':'';
 if(s.bgType==='gradient'||kind==='stars'||kind==='bokeh')bg.style.background=`linear-gradient(${s.angle}deg,${s.color1},${s.color2})`;
 else if(kind==='shift')bg.style.background=`linear-gradient(${s.angle}deg,${s.color1},${s.color2},${s.color3},${s.color1})`;
 else if(s.bgType==='media'&&s.media){const u='/media/'+encodeURIComponent(s.media);
  if(/\.(mp4|webm|ogv|mkv|mov)$/i.test(s.media)){isVid=true;bg.style.background='#000';if(vid.dataset.src!==u){vid.src=u;vid.dataset.src=u;vid.play().catch(()=>{})}}
  else bg.style.background=`#000 center/cover no-repeat url("${u}")`}
 else bg.style.background=s.color1;
 $('#au').style.display=kind==='aurora'?'block':'none';
 if(kind==='stars'||kind==='bokeh'){const k=kind+s.color3+s.animSpeed;if(k!==ckey){ckey=k;canvas(kind,s)}$('#cv').style.display='block'}
 else{cancelAnimationFrame(raf);ckey='';$('#cv').style.display='none'}
 vid.style.display=isVid?'block':'none';if(!isVid&&vid.dataset.src){vid.removeAttribute('src');vid.load();vid.dataset.src=''}
 $('#ov').style.background=`rgba(0,0,0,${s.overlay})`}
function fit(){if(!S)return;let lo=12,hi=innerHeight*S.settings.maxFont/100;
 for(let i=0;i<14;i++){const m=(lo+hi)/2;txt.style.fontSize=m+'px';
  if(txt.offsetHeight<=box.clientHeight&&txt.scrollWidth<=box.clientWidth)lo=m;else hi=m}
 txt.style.fontSize=lo+'px'}
function tick(){if(!S)return;const s=S.settings,d=new Date(),o={hour:s.format24?'2-digit':'numeric',minute:'2-digit',hour12:!s.format24};
 if(s.showSeconds)o.second='2-digit';let t=d.toLocaleTimeString('ro-RO',o);if(s.blinkColon&&d.getSeconds()%2)t=t.replace(':',' ');
 $('#time').textContent=t;$('#date').textContent=d.toLocaleDateString('ro-RO',DS[s.dateStyle]||DS.long);
 const sec=d.getSeconds(),m=d.getMinutes(),r=(id,a)=>$(id).setAttribute('transform','rotate('+a+')');
 r('#hh',(d.getHours()%12+m/60)*30);r('#mh',(m+sec/60)*6);r('#sh',sec*6);$('#sh').style.display=s.showSeconds?'':'none';
 let cd='';if(s.cdOn&&/^\d\d:\d\d$/.test(s.cdTime)){const[h,mm]=s.cdTime.split(':').map(Number),g=new Date(d);g.setHours(h,mm,0,0);const ms=g-d;
  if(ms>0){const n=Math.floor(ms/1000),H=Math.floor(n/3600),M=Math.floor(n%3600/60),p=x=>String(x).padStart(2,'0');cd=(s.cdLabel?s.cdLabel+' ':'')+(H?H+':':'')+p(M)+':'+p(n%60)}}
 $('#cd').textContent=cd}
function render(st){S=st;const s=st.settings,c=$('#clock'),an=$('#an'),lg=$('#logo'),tk=$('#tick'),sp=$('#tk'),tickOn=s.tickOn&&s.tickText;applyBg(s);
 document.body.classList.toggle('black',!st.visible&&s.idleMode==='black');
 c.classList.toggle('on',!st.visible&&s.idleMode==='clock');$('#verse').classList.toggle('on',!!st.visible);
 $('#verse').style.color=s.textColor;$('#verse').style.fontFamily=s.fontFamily;
 $('#verse').style.padding=`${s.margin*.8}vh ${s.margin}vw ${s.margin*.8+(tickOn?7:0)}vh`;txt.style.textAlign=$('#ref').style.textAlign=s.align;
 const vEl=$('#verse'),changed=(txt.textContent!==st.text||$('#ref').textContent!==st.label);
 $('#ref').style.color=s.labelColor;$('#ref').style.display=s.showLabel?'block':'none';txt.textContent=st.text;$('#ref').textContent=st.label;
 const va=s.verseAnim||'fade';
 vEl.classList.remove('anim-slide-up','anim-slide-left','anim-zoom','anim-blur');
 if(st.visible&&changed&&va!=='fade'&&va!=='none'&&s.fade>0){void vEl.offsetWidth;vEl.classList.add('anim-'+va)}
 c.style.color=s.clockColor;c.style.fontFamily=s.clockFont||s.fontFamily;const P=POS[s.clockPos]||POS.c;c.style.alignItems=P[0];c.style.justifyContent=P[1];
 const al=s.clockStyle==='analog';$('#time').style.display=al?'none':'block';$('#time').style.fontSize=s.clockSize+'vh';
 an.style.display=al?'block':'none';an.style.width=an.style.height=(s.clockSize*1.8)+'vh';
 $('#date').style.fontSize=Math.max(3,s.clockSize*.19)+'vh';$('#date').style.display=s.showDate?'block':'none';
 $('#cd').style.fontSize=Math.max(3.5,s.clockSize*.22)+'vh';
 $('#title').textContent=s.title;$('#title').style.display=s.title?'block':'none';$('#title').style.fontSize=s.titleSize+'vh';
 if(s.logoOn&&s.logoFile){lg.src='/media/'+encodeURIComponent(s.logoFile);lg.style.display='block';lg.style.height=s.logoSize+'vh';
  lg.style.top=s.logoPos[0]==='t'?'3vh':'auto';lg.style.bottom=s.logoPos[0]==='b'?(tickOn?'9vh':'3vh'):'auto';
  lg.style.left=s.logoPos[1]==='l'?'3vw':'auto';lg.style.right=s.logoPos[1]==='r'?'3vw':'auto'}else lg.style.display='none';
 if(tickOn){tk.style.display='flex';if(sp.textContent!==s.tickText||sp.dataset.v!=s.tickSpeed){sp.textContent=s.tickText;sp.dataset.v=s.tickSpeed;
  sp.style.animation='none';void sp.offsetWidth;sp.style.animation='mq '+(innerWidth+sp.offsetWidth)/(s.tickSpeed*40)+'s linear infinite'}}else tk.style.display='none';
 fit();tick()}
new EventSource('/api/events').onmessage=e=>render(JSON.parse(e.data));
addEventListener('resize',()=>{ckey='';if(S){applyBg(S.settings);fit()}});document.fonts&&document.fonts.ready.then(fit);setInterval(tick,1000);
function fs(){document.fullscreenElement?document.exitFullscreen():document.documentElement.requestFullscreen().catch(()=>{})}
$('#fsb').onclick=fs;addEventListener('dblclick',fs);addEventListener('keydown',e=>{if(e.key==='f'||e.key==='F')fs()});
let hid;addEventListener('mousemove',()=>{document.body.classList.remove('idle');clearTimeout(hid);hid=setTimeout(()=>document.body.classList.add('idle'),2000)});
</script></html>"""

# ---------------------------------------------------------------- TUI (ANSI, fără dependențe)
FONTS = ["Georgia, serif", "system-ui, sans-serif", "'Times New Roman', serif",
         "Arial, sans-serif", "'Courier New', monospace"]
ITEMS = [  # (cheie, etichetă, tip, opțiuni)
    ("idleMode", "Mod idle", "choice", ["clock", "black"]),
    ("bgType", "Tip fundal", "choice", ["solid", "gradient", "animated", "media"]),
    ("anim", "Animație", "choice", ["aurora", "shift", "stars", "bokeh"]),
    ("animSpeed", "Viteză animație", "num", (0.2, 3, 0.1)),
    ("color1", "Culoare 1", "color", None),
    ("color2", "Culoare 2", "color", None),
    ("color3", "Culoare accent", "color", None),
    ("angle", "Unghi gradient", "num", (0, 360, 15)),
    ("media", "Fișier media", "media", None),
    ("overlay", "Overlay", "num", (0, 0.9, 0.05)),
    ("textColor", "Culoare text", "color", None),
    ("labelColor", "Culoare referință", "color", None),
    ("showLabel", "Referință vizibilă", "bool", None),
    ("maxFont", "Mărime max font (vh)", "num", (4, 16, 1)),
    ("fontFamily", "Font", "choice", FONTS),
    ("clockStyle", "Stil ceas", "choice", ["digital", "analog"]),
    ("format24", "Format 24 de ore", "bool", None),
    ("showSeconds", "Arată secundele", "bool", None),
    ("showDate", "Arată data", "bool", None),
    ("clockSize", "Mărime ceas", "num", (8, 40, 2)),
    ("tickOn", "Banner derulant", "bool", None),
    ("cdOn", "Numărătoare inversă", "bool", None),
]
GROUPS = {"idleMode": "Afișare", "bgType": "Fundal", "textColor": "Text", "clockStyle": "Ceas și widgeturi"}
RST, BOLD, DIM = "\x1b[0m", "\x1b[1m", "\x1b[2m"


def rgb(h, bg=False):
    h = h.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return "\x1b[%d;2;%d;%d;%dm" % (48 if bg else 38, r, g, b)


ACC, GOLD, GREEN, SELBG = rgb("#3d8bff"), rgb("#f5c542"), rgb("#4cd37b"), rgb("#26457d", True)


def _api(path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (PORT, path), data=data,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=2) as r:
        return json.loads(r.read())


class Keys:
    """Citire taste brută, portabilă: Windows (msvcrt) și Linux/macOS (termios)."""

    def __enter__(self):
        if os.name == "nt":
            os.system("")  # activează secvențele ANSI în consola Windows 10+
        else:
            import termios, tty
            self.fd = sys.stdin.fileno()
            self.old = termios.tcgetattr(self.fd)
            tty.setcbreak(self.fd)
        sys.stdout.write("\x1b[?1049h\x1b[?25l")
        sys.stdout.flush()
        return self

    def __exit__(self, *a):
        sys.stdout.write("\x1b[?25h\x1b[?1049l")
        sys.stdout.flush()
        if os.name != "nt":
            import termios
            termios.tcsetattr(self.fd, termios.TCSADRAIN, self.old)

    def get(self, timeout=0.4):
        if os.name == "nt":
            import msvcrt, time
            end = time.time() + timeout
            while time.time() < end:
                if msvcrt.kbhit():
                    c = msvcrt.getwch()
                    if c in ("\x00", "\xe0"):
                        return {"H": "up", "P": "down", "K": "left", "M": "right"}.get(msvcrt.getwch(), "")
                    return {"\r": "enter", "\x1b": "esc", "\x08": "bs", "\x03": "q"}.get(c, c)
                time.sleep(0.03)
            return None
        import select
        if not select.select([self.fd], [], [], timeout)[0]:
            return None
        c = os.read(self.fd, 8).decode(errors="ignore")
        if c.startswith(("\x1b[", "\x1bO")):
            return {"A": "up", "B": "down", "D": "left", "C": "right"}.get(c[2:3], "")
        if c == "\x1b":
            return "esc"
        return {"\n": "enter", "\r": "enter", "\x7f": "bs", "\x08": "bs"}.get(c[:1], c[:1])


def fmt(it, val):
    kind = it[2]
    if kind == "bool":
        return (GREEN + "● DA" if val else DIM + "○ NU") + RST
    if kind == "color":
        return rgb(val) + "████" + RST + " " + str(val)
    if kind == "num":
        lo, hi, _ = it[3]
        n = int(round((float(val) - lo) / (hi - lo) * 14))
        return ACC + "█" * n + DIM + "░" * (14 - n) + RST + " " + str(val)
    if kind == "media":
        return str(val) if val else DIM + "—" + RST
    return "‹ " + str(val).split(",")[0].strip("'") + " ›"


def render(st, info, sel, msg):
    w = max(52, min(shutil.get_terminal_size((80, 24)).columns, 84))
    s, o = st.get("settings", {}), ["\x1b[H"]

    def add(t=""):
        o.append(t + "\x1b[K\r\n")

    head = rgb("#17274a", True)
    add(head + BOLD + GOLD + " ♱ BibleShow ".ljust(15) + RST + head + ACC + ("http://127.0.0.1:%d" % PORT).ljust(w - 15) + RST)
    add(DIM + " Biblie: %s · %s versete · conexiuni /live: %s" % (str(info.get("name", "?"))[:34], info.get("verses", "?"), info.get("clients", "?")) + RST)
    add(" Pe ecran: " + (GOLD + str(st.get("label", "")) + RST if st.get("visible") else DIM + "nimic proiectat" + RST))
    add()
    lines, sel_i = [], 0
    for i, it in enumerate(ITEMS):
        if it[0] in GROUPS:
            g = GROUPS[it[0]]
            lines.append(ACC + BOLD + " ── " + g + " " + "─" * (w - 7 - len(g)) + RST)
        text = ("▸ " if i == sel else "  ") + it[1].ljust(24) + fmt(it, s.get(it[0], ""))
        if i == sel:
            sel_i = len(lines)
            text = SELBG + text.replace(RST, RST + SELBG) + "\x1b[K" + RST
        lines.append(" " + text)
    avail = max(8, shutil.get_terminal_size((80, 24)).lines - 8)
    start = max(0, min(sel_i - avail // 2, len(lines) - avail))
    for ln in lines[start:start + avail]:
        add(ln)
    add(DIM + ("  ↕ derulează pentru mai multe setări" if len(lines) > avail else "") + RST)
    add()
    add(DIM + " ↑↓ alege  ←→ schimbă  Enter editează  x ascunde verset  d implicite  q ieșire" + RST)
    add(GOLD + " " + msg + RST)
    o.append("\x1b[J")
    return "".join(o)


def new_value(it, val, delta):
    kind, opt = it[2], it[3]
    if kind == "bool":
        return not val
    if kind in ("choice", "media"):
        opts = opt if kind == "choice" else [""] + _api("/api/media")
        i = opts.index(val) if val in opts else 0
        return opts[(i + delta) % len(opts)]
    if kind == "num":
        lo, hi, step = opt
        v = min(hi, max(lo, round(float(val) + delta * step, 2)))
        return int(v) if isinstance(step, int) else v
    return val


def read_line(keys, prompt):
    row, buf = shutil.get_terminal_size((80, 24)).lines, ""
    while True:
        sys.stdout.write("\x1b[%d;1H\x1b[2K%s%s%s%s\x1b[?25h" % (row, GOLD, prompt, RST, buf))
        sys.stdout.flush()
        k = keys.get(1)
        if k == "enter":
            break
        if k == "esc":
            buf = ""
            break
        if k == "bs":
            buf = buf[:-1]
        elif k and len(k) == 1:
            buf += k
    sys.stdout.write("\x1b[?25l")
    return buf.strip()


def tui():
    sel, msg = 0, ""
    with Keys() as keys:
        while True:
            try:
                st, info = _api("/api/state"), _api("/api/info")
            except Exception:
                st, info, msg = {"settings": {}}, {}, "Serverul nu răspunde."
            sys.stdout.write(render(st, info, sel, msg))
            sys.stdout.flush()
            k = keys.get()
            if k is None:
                continue
            msg, it, s = "", ITEMS[sel], st.get("settings", {})
            try:
                if k in ("q", "Q"):
                    return
                elif k in ("up", "k"):
                    sel = (sel - 1) % len(ITEMS)
                elif k in ("down", "j"):
                    sel = (sel + 1) % len(ITEMS)
                elif k in ("left", "right", "h", "l", " ") and it[2] != "color":
                    _api("/api/state", {"settings": {it[0]: new_value(it, s.get(it[0], ""), -1 if k in ("left", "h") else 1)}})
                elif k == "enter":
                    if it[2] == "color":
                        raw = read_line(keys, " %s (#rrggbb): " % it[1])
                        if re.fullmatch(r"#[0-9a-fA-F]{6}", raw):
                            _api("/api/state", {"settings": {it[0]: raw.lower()}})
                        elif raw:
                            msg = "Format invalid (folosește #rrggbb)."
                    else:
                        _api("/api/state", {"settings": {it[0]: new_value(it, s.get(it[0], ""), 1)}})
                elif k in ("x", "X"):
                    _api("/api/state", {"visible": False})
                elif k in ("d", "D"):
                    _api("/api/state", {"settings": DEFAULTS})
                    msg = "Setări resetate la valorile implicite."
            except Exception as e:
                msg = "Eroare: %s" % e


def main():
    for stream in (sys.stdout, sys.stderr):  # consolele Windows nu suportă toate diacriticele
        try:
            stream.reconfigure(errors="replace")
        except Exception:
            pass
    interactive = sys.stdin.isatty() and sys.stdout.isatty() and "--no-tui" not in sys.argv
    if not interactive:
        print("BibleShow pe http://127.0.0.1:%d  (Biblie: %s)" % (PORT, BIBLE_NAME))
        app.run(host="127.0.0.1", port=PORT, threaded=True, debug=False)
        return
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    try:  # pornim serverul în fundal; dacă portul e ocupat, ne atașăm la instanța existentă
        srv = make_server("127.0.0.1", PORT, app, threaded=True)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
    except OSError:
        pass
    try:
        tui()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
