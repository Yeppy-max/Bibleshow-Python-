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
                tickOn=False, tickText="", tickSpeed=4, logoOn=False, logoFile="", logoPos="tr", logoSize=12, fade=350, ui={})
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
PANEL_HTML = r"""<!doctype html><html lang="ro"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>BibleShow – Control</title>
<style>
:root{--bg:#0a1120;--pn:#101a2f;--ln:#22314f;--ac:#3d8bff;--gd:#f5c542;--tx:#e6ebf5;--mu:#8190ae;--in:#0a1120;--el:#1b2b4b;--elh:#25396a;--elb:#2c4170;--h1:#1b3a76;--h2:#14264a;--h3t:#cfe0ff;--card:#14213b;--cardb:#1d2d4d;--cardh:#192b4d;--verbg:#0d2a52;--vert:#bcd7ff;--glow:#14254a;--mu2:#b9c3d9;--r:14px;--gap:10px}
*{box-sizing:border-box}
body{margin:0;background:radial-gradient(1200px 600px at 20% -10%,var(--glow),transparent),var(--bg);color:var(--tx);font:var(--fs,14px)/1.35 var(--ff,"Segoe UI",system-ui,-apple-system,sans-serif);height:100vh;height:100dvh;display:grid;grid-template-rows:54px 1fr 26px;overflow:hidden}
header{display:flex;gap:12px;align-items:center;padding:0 16px}
.logo{font-weight:800;font-size:18px;color:var(--gd);white-space:nowrap}
#q{flex:1;max-width:560px;font-size:18px;padding:8px 16px;border-radius:999px;border:2px solid var(--ln);background:var(--in);color:var(--tx);outline:none;transition:border-color .2s,box-shadow .2s}
#q:focus{border-color:var(--ac);box-shadow:0 0 0 4px #3d8bff33}
button,select,input[type=file]{font:inherit;background:var(--el);color:var(--tx);border:1px solid var(--elb);border-radius:8px;padding:6px 12px;cursor:pointer;max-width:200px;transition:background .15s,transform .1s}
button:hover{background:var(--elh)}button:active{transform:scale(.97)}
.go{background:#1f6f3f;border-color:#2c9a58}.go:hover{background:#27874d}.stop{background:#7a2330;border-color:#a8374a}.stop:hover{background:#93293a}
.ghost{background:transparent}.mini{padding:2px 8px;font-size:12px}.on-btn{background:var(--ac);border-color:var(--ac)}
.seg{display:flex}.seg button{border-radius:0}.seg button:first-child{border-radius:8px 0 0 8px}.seg button:last-child{border-radius:0 8px 8px 0}.seg button.on{background:var(--ac);border-color:var(--ac);color:#fff}
#app{display:grid;grid-template-columns:240px minmax(300px,1fr) 470px 280px;gap:var(--gap);padding:0 10px 10px;min-height:0}
@media(max-width:1300px){#app{grid-template-columns:200px minmax(240px,1fr) 380px 230px}}
.stack{display:flex;flex-direction:column;gap:var(--gap);min-height:0;min-width:0;overflow-y:auto;overflow-x:hidden}.grow{flex:1}
.pnl{background:var(--pn);border:1px solid var(--ln);border-radius:var(--r);display:flex;flex-direction:column;min-height:0;overflow:hidden;box-shadow:var(--sh,0 6px 24px #0005)}
.pnl.grow{min-height:120px}
.pnl>h3{margin:0;padding:8px 14px;font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:var(--h3t);background:var(--hbg,linear-gradient(90deg,var(--h1),var(--h2)));display:flex;justify-content:space-between;align-items:center;min-height:34px}
.scroll{flex:1;overflow:auto;padding:4px;min-height:0}
.pad{padding:10px 12px}
input[type=text],input[type=number],input[type=time],#bf{background:var(--in);color:var(--tx);border:1px solid var(--ln);border-radius:8px;padding:6px 9px;font:inherit;min-width:0}
#bf{margin:8px}
.ver{margin:8px 8px 0;padding:6px 10px;border-radius:8px;background:var(--verbg);color:var(--vert);font-size:13px}
.sec{padding:9px 8px 3px;font-size:11px;color:var(--gd);text-transform:uppercase;letter-spacing:.06em}
.bk{padding:calc(5px*var(--dens,1)) 10px;border-radius:6px;cursor:pointer}.bk:hover{background:var(--el)}.bk.on{background:var(--ac);color:#fff}
.refrow{display:flex;gap:6px;padding:8px;align-items:end;border-top:1px solid var(--ln)}
.refrow label{display:flex;flex-direction:column;font-size:11px;color:var(--mu);gap:2px;flex:1}.refrow input{width:100%}
.ctl{display:grid;grid-template-columns:1fr 1fr;gap:8px;padding:10px}.wide{grid-column:1/-1;padding:9px}
#bFreeze.on-btn{background:#0b6bcb}
.card{display:flex;gap:12px;padding:calc(10px*var(--dens,1)) 12px;border-radius:12px;margin:5px 4px;background:var(--card);border:1px solid var(--cardb);cursor:pointer;transition:transform .12s,background .15s}
.card:hover{transform:translateX(2px);background:var(--cardh)}
.card.on{background:linear-gradient(135deg,var(--air1,#f7c04a),var(--air2,#ea8f2d));color:#1b1205;border-color:var(--air1,#ffd98a)}
.cn{display:flex;flex-direction:column;align-items:center;gap:6px;min-width:66px}.cl{color:var(--gd);font-weight:700;white-space:nowrap}.card.on .cl{color:#4a2c00}
.cb{display:flex;gap:6px}.cb button{width:30px;height:26px;padding:0;border-radius:7px}
.pl{background:#c9302c;border-color:#e05a55;color:#fff}.ct{font-size:calc(var(--fs,14px)*1.15);line-height:1.4}
mark{background:#2f6df6;color:#fff;border-radius:3px;padding:0 2px}.card.on mark{background:#1b1205;color:#ffd98a}
#pvw{padding:10px 10px 0}
#pv{position:relative;width:100%;aspect-ratio:16/9;background:#000;overflow:hidden;border-radius:10px;border:1px solid var(--ln)}
#pv iframe{position:absolute;left:0;top:0;width:1280px;height:720px;border:0;transform-origin:0 0;pointer-events:none}
.bar{display:flex;gap:8px;align-items:center;padding:8px 10px;flex-wrap:wrap}.bar #liveTxt{flex:1;min-width:80px;font-size:13px;color:var(--mu2);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.dot{width:10px;height:10px;border-radius:50%;background:#555;transition:background .2s,box-shadow .2s}.dot.on{background:#e53935;box-shadow:0 0 10px #e53935}
#themes{display:grid;grid-template-columns:repeat(auto-fill,minmax(88px,1fr));gap:8px;padding:6px}
.tt{height:54px;border-radius:9px;border:2px solid transparent;cursor:pointer;position:relative;display:flex;align-items:flex-end;padding:4px 6px;font-size:11px;text-shadow:0 1px 3px #000;transition:transform .15s,border-color .15s;overflow:hidden}
.tt:hover{transform:translateY(-2px) scale(1.04);border-color:var(--gd)}.tt.sel{border-color:var(--ac)}.tt i{position:absolute;top:3px;right:6px;font-style:normal;color:var(--gd)}
.row2{display:grid;grid-template-columns:1.25fr 1fr;gap:10px;height:238px}
.fm label{display:flex;justify-content:space-between;align-items:center;gap:8px;margin:7px 0}.fm{padding:6px 12px}
.pi{display:flex;justify-content:space-between;align-items:center;gap:6px;padding:6px 10px;border-radius:7px;cursor:pointer;font-size:13px}.pi:hover{background:var(--el)}.pi.on{background:var(--ac)}
.bar2{display:flex;gap:6px;padding:8px;border-top:1px solid var(--ln);flex-wrap:wrap}.bar2 button{flex:1;padding:5px 6px}
footer{display:flex;align-items:center;gap:16px;padding:0 16px;color:var(--mu);font-size:12px}#status{color:var(--tx)}
/* ---- Setări: fereastră popup centrată, animată ---- */
#shade{position:fixed;inset:0;background:#000a;opacity:0;pointer-events:none;transition:opacity .3s;z-index:20;backdrop-filter:blur(4px)}
#drawer{position:fixed;left:50%;top:50%;width:min(780px,94vw);height:min(660px,86vh);height:min(660px,86dvh);z-index:21;background:var(--pn);border:1px solid var(--ln);border-radius:18px;box-shadow:0 30px 90px #000c;display:flex;flex-direction:column;overflow:hidden;opacity:0;pointer-events:none;transform:translate(-50%,-46%) scale(.9);transition:transform .38s cubic-bezier(.34,1.45,.5,1),opacity .25s}
body.open #shade{opacity:1;pointer-events:auto}
body.open #drawer{opacity:1;pointer-events:auto;transform:translate(-50%,-50%) scale(1)}
.dh{display:flex;justify-content:space-between;align-items:center;padding:14px 20px;font-size:17px;background:linear-gradient(90deg,var(--h1),var(--h2))}
.tabs{position:relative;display:flex;border-bottom:1px solid var(--ln);padding:0 12px;overflow-x:auto;flex:none}
.tab{background:none;border:0;border-radius:0;padding:12px 16px;color:var(--mu);white-space:nowrap}.tab.on,.tab:hover{background:none;color:var(--tx)}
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
.pre{height:64px;border-radius:10px;border:2px solid transparent;cursor:pointer;display:flex;align-items:flex-end;padding:5px 8px;font-size:12px;position:relative;text-shadow:0 1px 3px #000;transition:transform .15s,border-color .15s}
.pre:hover{transform:translateY(-2px) scale(1.04);border-color:var(--gd)}
.pre i{position:absolute;top:4px;right:8px;font-style:normal;color:var(--gd)}
.hint{color:var(--mu);font-size:12px;margin:10px 0 6px}.sc{display:block;width:100%;margin-top:6px;text-align:left;max-width:none}
.go,.stop,.pl,.on-btn,.seg button.on{color:#fff}
.pnl{flex:none}.pnl.grow{flex:1 1 0;min-height:140px}
.card.sel{outline:2px solid var(--ac);outline-offset:-2px}
.pair{display:grid;grid-template-columns:1fr 1fr;gap:var(--gap);flex:none}
#pool{display:none}
.tt{color:#fff}
.lrow>span{text-align:right;min-width:0}
.lrow{display:grid;grid-template-columns:22px 1fr 84px 30px 30px 26px 110px 54px;gap:8px;align-items:center;margin:7px 0;min-width:560px}
.lrow select{max-width:none;padding:4px}.lrow .mini{padding:2px 0}.lrow b{font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.kbrow{display:flex;align-items:center;gap:10px;margin:7px 0}.kbrow>span{flex:1}
.kbd{min-width:150px;font-family:ui-monospace,Consolas,monospace;background:var(--in);border:1px solid var(--elb);border-radius:7px;padding:5px 10px;text-align:center}
.kbd.cap{border-color:var(--gd);color:var(--gd)}
.tgal{display:grid;grid-template-columns:repeat(auto-fill,minmax(130px,1fr));gap:10px;margin-bottom:14px}
#panes textarea{width:100%;background:var(--in);color:var(--tx);border:1px solid var(--ln);border-radius:8px;padding:8px;font:12px ui-monospace,Consolas,monospace;resize:vertical;margin:6px 0}
.tth{height:62px;border-radius:10px;border:2px solid transparent;cursor:pointer;display:flex;align-items:flex-end;padding:5px 8px;font-size:12px;color:#fff;text-shadow:0 1px 3px #000;transition:transform .15s,border-color .15s}
.tth:hover{transform:translateY(-2px)}.tth.sel{border-color:var(--gd)}
.sub{margin:16px 0 4px;font-size:12px;text-transform:uppercase;letter-spacing:.08em;color:var(--gd)}
@media(max-width:820px){
 html,body{height:auto}
 body{display:block;overflow:visible;min-height:100dvh}
 header{position:sticky;top:0;z-index:10;background:var(--bg);height:54px;gap:8px;padding:0 10px}
 #q{font-size:16px;min-width:0}.logo{display:none}
 #app{display:flex !important;flex-direction:column;gap:var(--gap);padding:0 8px 104px}
 .stack,.pair{display:contents !important}
 .pnl{height:auto !important;flex:none !important;min-height:0}
 #p-brw{order:1}#p-ctl{order:2;position:fixed;left:8px;right:8px;bottom:8px;bottom:max(8px,env(safe-area-inset-bottom));z-index:6;box-shadow:0 -8px 26px #000b}#p-mon{order:3}#p-ref{order:4}
 #p-srch{order:5}#p-prog{order:6}#p-auto{order:7}#p-hist{order:8}#p-thm{order:9}
 #p-brw .scroll{max-height:55vh;max-height:55dvh}#p-ref .scroll{max-height:240px}#p-thm .scroll,#p-prog .scroll,#p-hist .scroll{max-height:220px}
 #p-ctl>h3{display:none}#p-ctl .ctl{grid-template-columns:repeat(3,1fr);gap:6px;padding:8px}
 #p-ctl .wide{grid-column:span 2;order:-2}#p-ctl .stop{order:-1}
 button,select{min-height:38px}.ct{font-size:15px}
 footer{padding:8px 12px}#hint{display:none}
}
</style>
<header><span class="logo">♱ BibleShow</span>
<input id="q" autofocus autocomplete="off" spellcheck="false" placeholder="ps 23 1 · 1cor13.4 · is 5 3 · sau cuvinte cheie">
<button class="ghost" id="bSet">⚙ Setări</button></header>
<div id="app">
<div class="stack" id="s0">
 <section class="pnl" id="p-ref"><h3>Referință</h3><div class="ver">✓ <span id="verName">—</span></div>
  <input id="bf" placeholder="Filtru cărți…"><div class="scroll" id="books"></div>
  <div class="refrow"><label>Capitol<input id="nch" type="number" min="1" value="1"></label><label>Verset<input id="nv" type="number" min="1" value="1"></label><button class="go" id="bView">Afișează</button></div></section>
 <section class="pnl" id="p-ctl"><h3>Control</h3><div class="ctl"><button id="bPrev">▲ Anterior</button><button id="bNext">▼ Următor</button>
  <button id="bFreeze">❄ Freeze</button><button class="stop" id="bHide">■ Ascunde</button><button class="go wide" id="bShow">▶ Proiectează</button></div></section></div>
<div class="stack" id="s1"><section class="pnl" id="p-brw"><h3><span id="vh">Versete</span><span><button class="mini" id="cPrev">‹ Cap.</button> <button class="mini" id="cNext">Cap. ›</button></span></h3><div class="scroll" id="list"></div></section></div>
<div class="stack" id="s2">
 <section class="pnl" id="p-mon"><h3>Monitor</h3><div id="pvw"><div id="pv"><iframe src="/live" scrolling="no"></iframe></div></div>
  <div class="bar"><span class="dot" id="dot"></span><span id="liveTxt">Ascuns</span>
  <div class="seg" title="Când nu e verset pe ecran"><button id="sClock">🕒 Ceas</button><button id="sBlack">⬛ Black</button></div><button id="bLive">⛶ /live</button></div></section>
 <section class="pnl" id="p-thm"><h3>Teme și fundaluri <button class="mini" id="bMore">⚙ Mai multe</button></h3><div class="scroll"><div id="themes"></div></div></section>
 
  <section class="pnl" id="p-srch"><h3>Căutare</h3><div class="fm"><input type="text" id="sq" style="width:100%" placeholder="cuvinte…">
   <label>Interval <select id="sr"><option value="bible">Biblia</option><option value="ot">V. Testament</option><option value="nt">N. Testament</option><option value="book">Cartea curentă</option></select></label>
   <label>Cu diacritice <input type="checkbox" id="sa"></label><label>Cuvinte întregi <input type="checkbox" id="sw"></label><label>Wildcards * ? <input type="checkbox" id="sx"></label>
   <button class="go" id="bSearch" style="width:100%">Caută</button></div></section>
  <section class="pnl" id="p-hist"><h3>Istoric</h3><div class="scroll" id="hist"></div></section></div>
<div class="stack" id="s3">
 <section class="pnl" id="p-prog"><h3>Program</h3><div class="scroll" id="prog"></div>
  <div class="bar2"><button id="pAdd">Adaugă</button><button id="pNew">Nou</button><button id="pLoad">Încarcă</button><button id="pSave">Salvează</button></div><input type="file" id="pFile" accept=".json" hidden></section>
 <section class="pnl" id="p-auto"><h3>AutoPlay</h3><div class="fm">
  <label>Durată (secunde) <input type="number" id="apDur" min="1" value="8" style="width:70px"></label>
  <label>Buclă continuă <input type="checkbox" id="apLoop" checked></label><label>Amestecă versetele <input type="checkbox" id="apShuf"></label>
  <label>Tranziție (ms) <input type="range" min="0" max="2000" step="50" data-s="fade"></label>
  <button class="go" id="apPlay" style="width:100%">▶ Play</button></div></section></div></div>
<div id="pool"></div>
<footer><span id="status"></span><span id="hint"></span></footer>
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
 {t:'Text',items:[['fontFamily','Font','select',FONTS],['textColor','Culoare text','color'],['labelColor','Culoare referință','color'],['showLabel','Referință vizibilă','check']]},
 {t:'Ceas',items:[
  ['clockStyle','Stil','select',[['digital','Digital'],['analog','Analogic']]],['format24','Format 24 de ore','check'],['showSeconds','Arată secundele','check'],
  ['blinkColon','Două puncte pâlpâitoare','check'],['clockSize','Mărime','range',[8,40,1]],['clockColor','Culoare','color'],
  ['clockFont','Font ceas','select',[['','Ca textul'],...FONTS]],['clockPos','Poziție','select',POS],
  ['showDate','Arată data','check'],['dateStyle','Format dată','select',[['long','Lung'],['short','Scurt'],['num','Numeric']]]]},
 {t:'Widgeturi',items:[
  ['title','Mesaj deasupra ceasului','text'],['titleSize','Mărime mesaj','range',[2,14,1]],
  ['cdOn','Numărătoare inversă','check'],['cdTime','Ora țintă','time'],['cdLabel','Etichetă','text'],
  ['tickOn','Banner derulant','check'],['tickText','Text banner','text'],['tickSpeed','Viteză banner','range',[1,10,1]],
  ['logoOn','Logo','check'],['logoFile','Fișier logo','media'],['logoFile','Încarcă logo','upload'],['logoPos','Colț','select',CORN],['logoSize','Mărime logo','range',[4,30,1]]]}];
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
const KEYS=['--bg','--pn','--ln','--ac','--gd','--tx','--mu','--in','--el','--elh','--elb','--h1','--h2','--h3t','--card','--cardb','--cardh','--verbg','--vert','--glow','--mu2'];
const THEMES={
 noapte:{n:'Albastru noapte',v:['#0a1120','#101a2f','#22314f','#3d8bff','#f5c542','#e6ebf5','#8190ae','#0a1120','#1b2b4b','#25396a','#2c4170','#1b3a76','#14264a','#cfe0ff','#14213b','#1d2d4d','#192b4d','#0d2a52','#bcd7ff','#14254a','#b9c3d9']},
 amoled:{n:'Negru AMOLED',v:['#000000','#0b0b0b','#262626','#3d8bff','#f5c542','#eeeeee','#8a8a8a','#000000','#1a1a1a','#2a2a2a','#333333','#1a1a1a','#0b0b0b','#dddddd','#121212','#222222','#1b1b1b','#101010','#cfd8ff','#111111','#b0b0b0']},
 violet:{n:'Violet',v:['#120b22','#1a1233','#3a2a66','#9b6bff','#ffcf5c','#eee9ff','#9a8fc4','#0e0820','#2a1f4d','#3a2c6a','#4a3a82','#4a2f9a','#2a1a5c','#e3d8ff','#231a45','#33265e','#2c2155','#2a1a5c','#d8c9ff','#2a1a5c','#c9bfe8']},
 padure:{n:'Verde pădure',v:['#08140f','#0f2119','#1f4033','#2fbf7a','#f0c850','#e6f3ec','#7fa393','#07100b','#17342a','#1f4a3b','#2a5c49','#1d6b4a','#11402d','#d4f5e4','#12281f','#1b3a2d','#183327','#11402d','#bff0d8','#0f3a28','#a9cdbb']},
 visiniu:{n:'Vișiniu',v:['#170a0d','#241015','#4a1f2a','#e5484d','#f5b942','#f6e9ea','#b08990','#12070a','#3a1822','#4e2230','#62303e','#8a2a3a','#4e1621','#ffd9de','#2d1219','#44202a','#381823','#4e1621','#ffc9d0','#3a1018','#d9b4ba']},
 luminos:{n:'Luminos',l:1,v:['#edf1f8','#ffffff','#cdd6e6','#2f6df6','#b7791f','#1b2540','#66738f','#f4f7fc','#e6ecf7','#d7e1f3','#c3cfe6','#dbe7ff','#c7d8fb','#1c3566','#f4f7fc','#dbe3f1','#e9eefa','#dbe7ff','#1c3566','#ffffff','#4d5a78']}};
const hx=h=>[1,3,5].map(i=>parseInt(h.slice(i,i+2),16));
const mix=(a,b,t)=>{const x=hx(a),y=hx(b);return '#'+x.map((v,i)=>Math.round(v+(y[i]-v)*t).toString(16).padStart(2,'0')).join('')};
const isLight=h=>{const[r,g,b]=hx(h);return (r*299+g*587+b*114)/1000>150};
function derive([bg,pn,ac,gd,tx,hd],o){const L=isLight(bg),h3=L?mix(hd,'#000000',.65):mix(tx,ac,.15),h2=mix(hd,bg,.45);
 const v=[bg,pn,mix(pn,tx,.16),ac,gd,tx,mix(tx,bg,.45),L?mix(pn,bg,.4):mix(bg,'#000000',.25),mix(pn,tx,.10),mix(pn,tx,.18),mix(pn,tx,.24),hd,h2,h3,
  mix(pn,tx,.05),mix(pn,tx,.11),mix(pn,tx,.08),h2,L?h3:mix(tx,ac,.3),L?'#ffffff':mix(bg,ac,.18),mix(tx,bg,.25)];
 if(o)Object.entries(o).forEach(([k,c])=>{v[KEYS.indexOf(k)]=c});return{l:L,v}}
const NEWT={ardezie:['Ardezie',['#0f1419','#171d25','#6aa9ff','#e8c36a','#dfe6ee','#2b3a4d']],ocean:['Ocean',['#06151a','#0c2229','#20c5d6','#ffd166','#e2f4f6','#0f5766']],
 apus:['Apus',['#1a0f0a','#2a1810','#ff7a3d','#ffc857','#fbeee4','#8a3a1c']],cafea:['Cafea',['#140e0a','#1f1610','#c58b55','#e8c07a','#f1e6da','#5a3b24']],
 nord:['Nord',['#242933','#2e3440','#88c0d0','#ebcb8b','#eceff4','#434c5e']],dracula:['Dracula',['#1e1f29','#282a36','#bd93f9','#f1fa8c','#f8f8f2','#44475a']],
 solarized:['Solarized',['#002b36','#073642','#268bd2','#b58900','#eee8d5','#0e4a59']],sakura:['Sakura (luminos)',['#fbeef2','#ffffff','#e0457b','#b5651d','#3a1f2b','#f7cfdc']],
 sepia:['Sepia (luminos)',['#efe6d3','#faf4e6','#a8602a','#8a5a12','#3b2f1e','#e6d5b0']],
 contrast:['Contrast ridicat',['#000000','#000000','#1ea7ff','#ffe14d','#ffffff','#1a1a1a'],{'--ln':'#ffffff','--elb':'#ffffff'}]};
Object.entries(NEWT).forEach(([id,[n,b,o]])=>{const d=derive(b,o);THEMES[id]={n,l:d.l?1:0,v:d.v}});
Object.values(THEMES).forEach(T=>{T.b=[T.v[0],T.v[1],T.v[3],T.v[4],T.v[5],T.v[11]]});
const PANELS=[['ref','Referință'],['ctl','Control'],['brw','Versete (Browser)'],['mon','Monitor'],['thm','Teme și fundaluri'],['srch','Căutare'],['hist','Istoric'],['prog','Program'],['auto','AutoPlay']];
const GROW={ref:1,brw:1,thm:1,prog:1};
const ACT=[['focusSearch','Focalizează bara de căutare'],['search','Caută referința (în bara de căutare)'],['show','Afișează (proiectează) selecția'],['hide','Anulează prezentarea (ascunde)'],['prev','Verset anterior'],['next','Verset următor'],['prevChap','Capitol anterior'],['nextChap','Capitol următor'],['freeze','Freeze'],['resync','Resincronizare /live'],['settings','Deschide / închide setările']];
const dp=(col,o,h=0,half=0)=>({col,o,h,vis:1,half});
const DEF_UI={theme:'noapte',custom:null,accent:'',radius:14,gap:10,fs:14,ff:'',dens:'1',headStyle:'gradient',shadow:true,autoProject:false,navMode:'ifVisible',clickProject:true,autoFocus:true,
 kb:{focusSearch:'Ctrl+K',search:'Enter',show:'Ctrl+Enter',hide:'Escape',prev:'ArrowUp',next:'ArrowDown',prevChap:'PageUp',nextChap:'PageDown',freeze:'F6',resync:'F5',settings:'F10'},
 layout:{cols:[240,0,470,280],p:{ref:dp(0,0),ctl:dp(0,10),brw:dp(1,0),mon:dp(2,0),thm:dp(2,10),srch:dp(2,20,238,1),hist:dp(2,30,238,1),prog:dp(3,0),auto:dp(3,10)}}};
function mergeUI(u){u=u||{};const L=u.layout||{};
 return{...DEF_UI,...u,kb:{...DEF_UI.kb,...(u.kb||{})},layout:{cols:(L.cols&&L.cols.length===4?L.cols:DEF_UI.layout.cols).slice(),
  p:Object.fromEntries(PANELS.map(([id])=>[id,{...DEF_UI.layout.p[id],...((L.p||{})[id]||{})}]))}}}
let UI=mergeUI({}),uiTimer=0,kbNote='',capA=null;const REDRAW=[],PEL={};
PANELS.forEach(([id])=>{PEL[id]=$('#p-'+id)});
const redrawAll=()=>REDRAW.forEach(f=>f());
function saveUI(){clearTimeout(uiTimer);uiTimer=setTimeout(()=>{uiTimer=0;post({settings:{ui:UI}})},250)}
const pretty=c=>c?c.replace('ArrowUp','↑').replace('ArrowDown','↓').replace('ArrowLeft','←').replace('ArrowRight','→').replace('Escape','Esc'):'—';
function combo(e){const k=e.key;if(['Control','Shift','Alt','Meta'].includes(k))return '';
 return[e.ctrlKey&&'Ctrl',e.altKey&&'Alt',e.metaKey&&'Meta',e.shiftKey&&'Shift',k===' '?'Space':k.length===1?k.toUpperCase():k].filter(Boolean).join('+')}
function curTheme(){return UI.theme==='custom'&&UI.custom?derive(UI.custom.b):(THEMES[UI.theme]||THEMES.noapte)}
function curBase(){return(UI.theme==='custom'&&UI.custom?UI.custom.b:(THEMES[UI.theme]||THEMES.noapte).b).slice()}
function applyTheme(){const T=curTheme(),r=document.documentElement.style;
 KEYS.forEach((k,i)=>r.setProperty(k,T.v[i]));if(UI.accent)r.setProperty('--ac',UI.accent);
 r.setProperty('--r',UI.radius+'px');r.setProperty('--gap',UI.gap+'px');r.colorScheme=T.l?'light':'dark';
 r.setProperty('--fs',UI.fs+'px');r.setProperty('--ff',UI.ff||'"Segoe UI",system-ui,-apple-system,sans-serif');r.setProperty('--dens',parseFloat(UI.dens)||1);
 r.setProperty('--air1',mix(T.v[4],'#ffffff',.25));r.setProperty('--air2',mix(T.v[4],'#000000',.12));
 r.setProperty('--hbg',UI.headStyle==='flat'?'var(--h2)':UI.headStyle==='none'?'transparent':'linear-gradient(90deg,var(--h1),var(--h2))');
 r.setProperty('--sh',UI.shadow?'0 6px 24px #0005':'none')}
let lsk='';
function groupsOf(){const L=UI.layout;return[0,1,2,3].map(c=>PANELS.map(p=>p[0]).filter(id=>L.p[id].col===c&&L.p[id].vis).sort((a,b)=>L.p[a].o-L.p[b].o))}
function applyLayout(){const L=UI.layout,G=groupsOf(),sk=JSON.stringify([G,G.map(g=>g.map(id=>L.p[id].half))]);
 if(sk!==lsk){lsk=sk;[0,1,2,3].forEach(c=>{$('#s'+c).textContent=''});$('#pool').textContent='';
  PANELS.forEach(([id])=>{if(!L.p[id].vis)$('#pool').append(PEL[id])});
  G.forEach((ids,c)=>{const s=$('#s'+c);for(let i=0;i<ids.length;i++){const a=ids[i],b=ids[i+1];
   if(b&&L.p[a].half&&L.p[b].half){const pr=mk('div','pair');pr.dataset.a=a;pr.dataset.b=b;pr.append(PEL[a],PEL[b]);s.append(pr);i++}else s.append(PEL[a])}})}
 PANELS.forEach(([id])=>{const P=L.p[id],el=PEL[id],ip=el.parentElement.classList.contains('pair');
  el.style.height=ip?'100%':P.h?P.h+'px':'';el.style.flex=!ip&&P.h?'none':'';el.classList.toggle('grow',!ip&&!P.h&&!!GROW[id])});
 document.querySelectorAll('.pair').forEach(pr=>{pr.style.height=(Math.max(L.p[pr.dataset.a].h,L.p[pr.dataset.b].h)||260)+'px'});
 [0,1,2,3].forEach(c=>{$('#s'+c).style.display=G[c].length?'flex':'none'});
 const used=G.map(g=>g.length>0),fx=used[1]?1:used.indexOf(true);
 $('#app').style.gridTemplateColumns=[0,1,2,3].filter(i=>used[i]).map(i=>i===fx?'minmax(260px,1fr)':L.cols[i]+'px').join(' ')}
function updateHint(){const k=UI.kb;$('#hint').textContent=[pretty(k.search)+' caută',pretty(k.show)+' afișează',pretty(k.prev)+'/'+pretty(k.next)+' verset',pretty(k.hide)+' ascunde',pretty(k.settings)+' setări'].join(' · ')+' · /live: dublu-click = fullscreen'}
function applyAll(){applyTheme();applyLayout();updateHint()}
function reg(fn){const h=mk('div'),d=()=>{h.textContent='';h.append(fn())};REDRAW.push(d);d();return h}
function uc(l,t,k,o){const lab=mk('label');lab.append(mk('span','',l));let e;
 if(t==='select'){e=mk('select');o.forEach(([v,x])=>{const op=mk('option','',x);op.value=v;e.append(op)});e.value=UI[k]}
 else{e=mk('input');e.type=t==='check'?'checkbox':t;if(t==='range'){e.min=o[0];e.max=o[1];e.step=o[2]||1}if(t==='check')e.checked=!!UI[k];else e.value=UI[k]}
 const f=()=>{UI[k]=t==='check'?e.checked:t==='range'?Number(e.value):e.value;applyAll();saveUI()};e.addEventListener('input',f);e.addEventListener('change',f);lab.append(e);return lab}
function themeTab(){const w=mk('div'),g=mk('div','tgal'),ta=mk('textarea'),ex=mk('button','','Exportă tema curentă'),im=mk('button','','Importă din text');
 w.append(mk('div','sub','Teme gata făcute'),g);
 const add=(id,n,v,l)=>{const d=mk('div','tth'+(UI.theme===id?' sel':''),n);d.style.background=`linear-gradient(135deg,${v[0]} 0 38%,${v[11]} 38% 68%,${v[3]} 68%)`;
  if(l){d.style.color='#1b2540';d.style.textShadow='none'}d.onclick=()=>{UI.theme=id;UI.accent='';applyAll();saveUI();redrawAll()};g.append(d)};
 if(UI.custom){const T=derive(UI.custom.b);add('custom','✎ Personalizată',T.v,T.l)}
 Object.entries(THEMES).forEach(([id,T])=>add(id,T.n,T.v,T.l));
 w.append(mk('div','sub','Personalizează – alege-ți culorile'));const b0=curBase();
 ['Fundal pagină','Panouri','Accent','Evidențiere (versetul pe ecran)','Text','Antet panouri'].forEach((nm,i)=>{const l=mk('label'),e=mk('input');l.append(mk('span','',nm));e.type='color';e.value=b0[i];
  e.oninput=()=>{const b=curBase();b[i]=e.value;UI.custom={b};UI.theme='custom';UI.accent='';applyAll();saveUI()};e.onchange=()=>redrawAll();l.append(e);w.append(l)});
 w.append(mk('div','sub','Partajare'),ta,ex,document.createTextNode(' '),im);ta.rows=3;ta.placeholder='Exportă aici tema ta sau lipește una primită…';
 ex.onclick=()=>{ta.value=JSON.stringify({nume:curTheme().n||'Personalizată',culori:curBase()});ta.select()};
 im.onclick=()=>{try{const d=JSON.parse(ta.value),c=d.culori||d.b;if(!Array.isArray(c)||c.length!==6||!c.every(x=>/^#[0-9a-f]{6}$/i.test(x)))throw 0;
  UI.custom={b:c.map(x=>x.toLowerCase())};UI.theme='custom';UI.accent='';applyAll();saveUI();redrawAll()}catch(e){ta.value='Format invalid. Exemplu: {"culori":["#0a1120","#101a2f","#3d8bff","#f5c542","#e6ebf5","#1b3a76"]}'}};
 return w}
function aspectTab(){const w=mk('div'),al=mk('label'),acc=mk('input'),rs=mk('button','mini','↺');
 w.append(mk('div','sub','Text și densitate'),uc('Mărime text interfață','range','fs',[11,20,1]),
  uc('Font interfață','select','ff',[['','Implicit (sistem)'],['Georgia, serif','Georgia'],['"Trebuchet MS", sans-serif','Trebuchet'],['Verdana, sans-serif','Verdana'],['"Courier New", monospace','Monospace']]),
  uc('Densitate liste','select','dens',[['0.6','Compact'],['1','Normal'],['1.4','Aerisit']]),
  mk('div','sub','Panouri'),uc('Antet panouri','select','headStyle',[['gradient','Gradient'],['flat','Culoare plată'],['none','Fără fundal']]),
  uc('Umbre sub panouri','check','shadow'),uc('Rotunjire colțuri','range','radius',[0,28,1]),uc('Spațiu între panouri','range','gap',[0,24,1]),mk('div','sub','Accent'));
 al.append(mk('span','','Culoare accent (suprascrie tema)'));acc.type='color';acc.value=UI.accent||curTheme().v[3];
 acc.oninput=()=>{UI.accent=acc.value;applyAll();saveUI()};rs.title='Revino la accentul temei';rs.onclick=()=>{UI.accent='';applyAll();saveUI();redrawAll()};
 al.append(acc,rs);w.append(al);return w}
function kbTab(){const w=mk('div');
 w.append(mk('div','sub','Comportament'),uc('Proiectează automat la căutarea referinței','check','autoProject'),
  uc('Săgețile proiectează','select','navMode',[['ifVisible','Doar dacă e ceva pe ecran'],['live','Mereu'],['never','Niciodată (doar selectează)']]),
  uc('Click pe verset îl proiectează','check','clickProject'),uc('Tastarea merge direct în căutare','check','autoFocus'),mk('div','sub','Scurtături de taste'));
 w.append(mk('p','hint',kbNote||'Click pe o scurtătură, apoi apasă combinația dorită. Esc anulează; ↺ readuce valoarea implicită.'));
 ACT.forEach(([a,name])=>{const r=mk('div','kbrow'),b=mk('button','kbd',pretty(UI.kb[a])),rs=mk('button','mini','↺');
  b.onclick=()=>{capA=a;b.textContent='Apasă tastele…';b.classList.add('cap')};
  rs.onclick=()=>{UI.kb[a]=DEF_UI.kb[a];kbNote='';updateHint();saveUI();redrawAll()};r.append(mk('span','',name),b,rs);w.append(r)});
 return w}
function renum(){const L=UI.layout;[0,1,2,3].forEach(c=>{PANELS.map(p=>p[0]).filter(id=>L.p[id].col===c).sort((a,b)=>L.p[a].o-L.p[b].o).forEach((id,i)=>{L.p[id].o=i*10})})}
function shiftP(id,d){const L=UI.layout,ids=PANELS.map(p=>p[0]).filter(x=>L.p[x].col===L.p[id].col).sort((a,b)=>L.p[a].o-L.p[b].o),i=ids.indexOf(id),j=i+d;if(j<0||j>=ids.length)return;
 const t=L.p[id].o;L.p[id].o=L.p[ids[j]].o;L.p[ids[j]].o=t;renum();applyLayout();saveUI();redrawAll()}
function layoutTab(){const w=mk('div'),L=UI.layout,G=groupsOf(),fx=G[1].length?1:G.findIndex(g=>g.length);
 w.append(mk('p','hint','Mută, redimensionează sau ascunde fiecare panou. Înălțime 0 = automat. „½” = stă pe jumătate de lățime lângă panoul următor. O coloană fără panouri dispare.'),mk('div','sub','Lățimea coloanelor'));
 [0,1,2,3].forEach(i=>{const l=mk('label'),e=mk('input'),sp=mk('span'),fl=i===fx,lt=()=>{sp.textContent='Coloana '+(i+1)+(fl?' (flexibilă)':' · '+L.cols[i]+' px')};
  lt();l.append(sp);e.type='range';e.min=120;e.max=700;e.step=10;e.value=L.cols[i]||300;e.disabled=fl;
  e.oninput=()=>{L.cols[i]=+e.value;lt();applyLayout();saveUI()};l.append(e);w.append(l)});
 w.append(mk('div','sub','Panouri'));
 PANELS.forEach(([id,name])=>{const P=L.p[id],r=mk('div','lrow'),v=mk('input'),sc=mk('select'),up=mk('button','mini','▲'),dn=mk('button','mini','▼'),hf=mk('input'),hh=mk('input'),hv=mk('span','',P.h||'auto');
  v.type='checkbox';v.checked=!!P.vis;v.onchange=()=>{P.vis=v.checked?1:0;applyLayout();saveUI();redrawAll()};
  [0,1,2,3].forEach(i=>{const o=mk('option','','Col. '+(i+1));o.value=i;sc.append(o)});sc.value=P.col;sc.onchange=()=>{P.col=+sc.value;P.o=999;renum();applyLayout();saveUI();redrawAll()};
  up.onclick=()=>shiftP(id,-1);dn.onclick=()=>shiftP(id,1);
  hf.type='checkbox';hf.checked=!!P.half;hf.title='Jumătate de lățime';hf.onchange=()=>{P.half=hf.checked?1:0;applyLayout();saveUI()};
  hh.type='range';hh.min=0;hh.max=900;hh.step=10;hh.value=P.h;hh.oninput=()=>{P.h=+hh.value;hv.textContent=P.h||'auto';applyLayout();saveUI()};
  r.append(v,mk('b','',name),sc,up,dn,hf,hh,hv);w.append(r)});
 const rb=mk('button','','↺ Resetează aranjamentul');rb.onclick=()=>{UI.layout=mergeUI({}).layout;applyAll();saveUI();redrawAll()};w.append(rb);return w}
addEventListener('keydown',e=>{if(!capA)return;e.preventDefault();e.stopImmediatePropagation();const c=combo(e);if(!c)return;
 if(c==='Escape'){capA=null;redrawAll();return}
 const dup=Object.keys(UI.kb).find(a=>a!==capA&&UI.kb[a]===c),nm=Object.fromEntries(ACT);
 if(dup)UI.kb[dup]='';UI.kb[capA]=c;kbNote=dup?'Atenție: '+pretty(c)+' era folosită la „'+nm[dup]+'” – acea scurtătură a fost dezactivată.':'';
 capA=null;updateHint();saveUI();redrawAll()},true);
TABS.push({t:'Teme',custom:()=>reg(themeTab)},{t:'Aspect',custom:()=>reg(aspectTab)},{t:'Taste',custom:()=>reg(kbTab)},{t:'Aranjare',custom:()=>reg(layoutTab)});
applyAll();
TABS.forEach((T,i)=>{const b=mk('button','tab',T.t);b.onclick=()=>openTab(i);$('#tabs').append(b);
 const p=mk('div','pane');if(T.pre)p.append(gallery());(T.items||[]).forEach(it=>p.append(ctl(it)));if(T.custom)p.append(T.custom());if(T.post)p.append(screens());$('#panes').append(p)});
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
function renderList(){const l=$('#list');l.textContent='';$('#vh').textContent=mode==='chapter'?(cur?cur.bookName+' '+cur.chapter:'Versete'):'Rezultate ('+items.length+')';
 items.forEach((it,i)=>{const d=mk('div','card'+(i===idx?' on':'')),n=mk('div','cn'),cb=mk('div','cb'),b1=mk('button','pl','▶'),b2=mk('button','','+'),t=mk('div','ct');
  cb.append(b1,b2);n.append(mk('div','cl',mode==='chapter'?cur.chapter+' : '+it.v:it.bookName+' '+it.chapter+':'+it.verse),cb);hl(t,it.text,it.spans);
  b1.onclick=e=>{e.stopPropagation();idx=i;select()};b2.onclick=e=>{e.stopPropagation();addProg(it)};
  d.onclick=()=>{if(mode==='chapter'){idx=i;select()}else loadChapter(it.book,it.chapter,it.verse,true)};d.append(n,t);l.append(d)})}
function select(){const it=items[idx];if(!it)return;project(lab(it),it.text);
 [...$('#list').children].forEach((c,i)=>c.classList.toggle('on',i===idx));$('#list').children[idx]?.scrollIntoView({block:'nearest'})}
function setChapter(r,show){mode='chapter';cur=r;items=r.verses.map(([v,text])=>({v,text}));idx=show?items.findIndex(i=>i.v===r.verse):-1;
 bk=books.find(b=>b.code===r.book)||bk;$('#nch').value=r.chapter;$('#nv').value=r.verse;renderBooks();renderList();if(show)select();say(r.bookName+' '+r.chapter+' · '+items.length+' versete')}
async function loadChapter(book,ch,v,show){const r=await api(`/api/chapter?book=${book}&chapter=${ch}&verse=${v}`);if(r.type==='ref')setChapter(r,show);else say(r.msg)}
function showResults(r){mode='search';items=r;idx=-1;renderList();say(r.length+' rezultate – ↑/↓ sau click')}
async function submit(){const v=q.value.trim();if(!v)return;const r=await api('/api/lookup?q='+encodeURIComponent(v));
 if(r.type==='ref'){setChapter(r,true);q.select()}else if(r.type==='search'){showResults(r.results);q.select()}else say(r.msg)}
async function doSearch(){const v=$('#sq').value.trim();if(!v)return;const rg=$('#sr').value==='book'&&bk?bk.code:$('#sr').value;
 const r=await api('/api/search?'+new URLSearchParams({q:v,range:rg,accent:+$('#sa').checked,whole:+$('#sw').checked,wild:+$('#sx').checked}));
 if(r.length)showResults(r);else say('Nicio potrivire pentru „'+v+'”')}
function view(){if(bk)loadChapter(bk.code,+$('#nch').value||1,+$('#nv').value||1,true)}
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
function sync(st){last={visible:st.visible,label:st.label,text:st.text};now();const s=st.settings;
 $('#sClock').classList.toggle('on',s.idleMode==='clock');$('#sBlack').classList.toggle('on',s.idleMode==='black');
 if(s.aspect!==asp){asp=s.aspect;fitPv()}
 const k=s.bgType+s.media+mediaFiles.join();if(k!==tk){tk=k;renderThemes(s)}
 document.querySelectorAll('[data-s]').forEach(el=>{if(el===document.activeElement)return;const v=s[el.dataset.s];if(el.type==='checkbox')el.checked=!!v;else el.value=v})}
async function loadMedia(){mediaFiles=await api('/api/media');tk='';document.querySelectorAll('.mediaSel').forEach(s=>{s.innerHTML='<option value="">—</option>'+mediaFiles.map(x=>'<option>'+x.replace(/[<&]/g,'')+'</option>').join('')})}
/* ---- Comportament nou: căutarea doar găsește; proiecția se face explicit ---- */
function marks(){if(mode==='chapter'&&!cur)return;[...$('#list').children].forEach((c,i)=>{const it=items[i];
 c.classList.toggle('sel',i===idx);c.classList.toggle('on',!!(it&&last.visible&&lab(it)===last.label))})}
function scrollSel(){$('#list').children[idx]?.scrollIntoView({block:'nearest'})}
function now(){$('#dot').classList.toggle('on',!!last.visible);$('#liveTxt').textContent=last.visible?last.label+' — '+last.text:'Ascuns';marks()}
function showSel(){const it=items[idx];if(!it){say('Nimic selectat – caută mai întâi o referință');return}project(lab(it),it.text);marks();scrollSel()}
function select(){showSel()}
const navProj=()=>UI.navMode==='live'||(UI.navMode==='ifVisible'&&last.visible);
function renderList(){const l=$('#list');l.textContent='';$('#vh').textContent=mode==='chapter'?(cur?cur.bookName+' '+cur.chapter:'Versete'):'Rezultate ('+items.length+')';
 items.forEach((it,i)=>{const d=mk('div','card'),n=mk('div','cn'),cb=mk('div','cb'),b1=mk('button','pl','▶'),b2=mk('button','','+'),t=mk('div','ct');
  const go=proj=>{if(mode==='chapter'){idx=i;proj?showSel():marks()}else loadChapter(it.book,it.chapter,it.verse,true,proj)};
  cb.append(b1,b2);n.append(mk('div','cl',mode==='chapter'?cur.chapter+' : '+it.v:it.bookName+' '+it.chapter+':'+it.verse),cb);hl(t,it.text,it.spans);
  b1.onclick=e=>{e.stopPropagation();go(true)};b2.onclick=e=>{e.stopPropagation();addProg(it)};
  d.onclick=()=>go(UI.clickProject);d.ondblclick=()=>go(true);d.append(n,t);l.append(d)});marks()}
function setChapter(r,sel,proj){mode='chapter';cur=r;items=r.verses.map(([v,text])=>({v,text}));idx=sel?Math.max(0,items.findIndex(i=>i.v===r.verse)):-1;
 bk=books.find(b=>b.code===r.book)||bk;$('#nch').value=r.chapter;$('#nv').value=r.verse;renderBooks();renderList();
 if(sel){scrollSel();if(proj)showSel()}say(r.bookName+' '+r.chapter+' · '+items.length+' versete')}
async function loadChapter(book,ch,v,sel,proj){const r=await api(`/api/chapter?book=${book}&chapter=${ch}&verse=${v}`);if(r.type==='ref')setChapter(r,sel,proj);else say(r.msg)}
async function submit(){const v=q.value.trim();if(!v)return;const r=await api('/api/lookup?q='+encodeURIComponent(v));
 if(r.type==='ref'){setChapter(r,true,UI.autoProject);q.select();
  if(!UI.autoProject)say('Găsit: '+r.bookName+' '+r.chapter+':'+r.verse+' – apasă „Afișează” / '+pretty(UI.kb.show)+' pentru a proiecta')}
 else if(r.type==='search'){showResults(r.results);q.select()}else say(r.msg)}
function view(){if(bk)loadChapter(bk.code,+$('#nch').value||1,+$('#nv').value||1,true,true)}
function move(d){if(!items.length)return;const ni=idx+d;
 if(ni>=0&&ni<items.length){idx=ni;if(navProj())showSel();else{marks();scrollSel()}}else if(mode==='chapter')chap(d)}
function chap(d){if(!cur||!bk)return;const n=cur.chapter+d;if(n>=bk.chs[0]&&n<=bk.chs[bk.chs.length-1])loadChapter(cur.book,n,d>0?1:-1,true,navProj())}
function toggleFreeze(){frozen=!frozen;const b=$('#bFreeze');b.classList.toggle('on-btn',frozen);b.textContent=frozen?'❄ Înghețat':'❄ Freeze';say(frozen?'Înghețat – proiecția nu se schimbă':'Freeze oprit')}
const ACTIONS={focusSearch:()=>{q.focus();q.select()},show:showSel,hide:()=>{hide();apStop()},prev:()=>move(-1),next:()=>move(1),prevChap:()=>chap(-1),nextChap:()=>chap(1),
 freeze:toggleFreeze,resync:resync,settings:()=>drawer(true)};
addEventListener('keydown',e=>{const c=combo(e);if(!c)return;const open=document.body.classList.contains('open'),act=Object.keys(UI.kb).find(a=>UI.kb[a]&&UI.kb[a]===c);
 if(open){if(c==='Escape'||act==='settings'){e.preventDefault();drawer(false)}return}
 const t=e.target,inp=t.matches('input,select,textarea'),mod=e.ctrlKey||e.altKey||e.metaKey,prt=e.key.length===1&&!mod;
 if(e.key==='Enter'&&!mod){if(t.id==='sq'){e.preventDefault();doSearch();return}if(t.id==='nch'||t.id==='nv'){e.preventDefault();view();return}}
 if(!act){if(UI.autoFocus&&!inp&&prt)q.focus();return}
 if(inp&&t!==q&&!mod&&e.key!=='Escape'&&!/^F\d+$/.test(e.key))return;
 if(t===q&&prt)return;
 if(act==='search'){if(t===q){e.preventDefault();submit()}return}
 e.preventDefault();ACTIONS[act]&&ACTIONS[act]()});
$('#bShow').onclick=showSel;$('#bFreeze').onclick=toggleFreeze;$('#bView').onclick=view;
function sync(st){last={visible:st.visible,label:st.label,text:st.text};now();const s=st.settings;
 $('#sClock').classList.toggle('on',s.idleMode==='clock');$('#sBlack').classList.toggle('on',s.idleMode==='black');
 if(s.aspect!==asp){asp=s.aspect;fitPv()}
 const k=s.bgType+s.media+mediaFiles.join();if(k!==tk){tk=k;renderThemes(s)}
 if(!uiTimer){const inc=mergeUI(s.ui);if(JSON.stringify(inc)!==JSON.stringify(UI)){UI=inc;applyAll();redrawAll()}}
 document.querySelectorAll('[data-s]').forEach(el=>{if(el===document.activeElement)return;const v=s[el.dataset.s];if(el.type==='checkbox')el.checked=!!v;else el.value=v})}
(async()=>{books=await api('/api/books');renderBooks();await loadMedia();{const st0=await api('/api/state');UI=mergeUI(st0.settings.ui);applyAll();redrawAll();sync(st0)}renderProg();renderHist();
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
 $('#ref').style.color=s.labelColor;$('#ref').style.display=s.showLabel?'block':'none';txt.textContent=st.text;$('#ref').textContent=st.label;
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
                    _api("/api/state", {"settings": {k: v for k, v in DEFAULTS.items() if k != "ui"}})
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
