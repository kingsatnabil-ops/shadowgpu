#!/usr/bin/env python3
"""Serveur relais prototype — GPU virtuel vidéo + cache. Stdlib only, mock.
Aucun appel réseau sortant, aucune clé, aucune dépense.
Branchement réel plus tard : remplacer mock_generate() par un appel
API vidéo / GPU cloud côté serveur, clés en variables d'environnement,
plafond MAX_COST_PER_JOB_USD, crédits débités avant génération.
Lancer : python3 server_stub.py  (http://127.0.0.1:8765)
"""
import hashlib, json, os, re, unicodedata
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

HERE = Path(__file__).parent
CATALOG = json.loads((HERE / "catalog.json").read_text(encoding="utf-8"))["templates"]
CACHE = {}  # hash -> entrée générée (en prod : DB + stockage MP4)
METRICS = {"requests": 0, "hits": 0, "saved_usd": 0.0, "l25": 0}
SYN = {"9ahwa":"cafe","qahwa":"cafe","riha":"parfum","sbat":"chaussure","kouzina":"cuisine","hallak":"coiffure","deheb":"bijou","takhfid":"soldes","hanout":"ecommerce","mat3am":"restaurant","restau":"restaurant","resto":"restaurant","snack":"restaurant","makla":"restaurant","ماكلة":"restaurant","بيتزا":"pizza","برغر":"burger","طاكوس":"tacos","قهوة":"cafe","حلوى":"dessert","شوكولاتة":"chocolat","عطر":"parfum","ريحة":"parfum","ساعة":"montre","حذاء":"chaussure","سبرديلة":"chaussure","حقيبة":"sac","صاك":"sac","كريم":"creme","تجميل":"cosmetique","مجوهرات":"bijou","دار":"maison","شقة":"appartement","صالون":"salon","مطبخ":"cuisine","فندق":"hotel","حلاقة":"coiffure","boutique":"ecommerce","shop":"ecommerce","magasin":"ecommerce","promo":"soldes","reduction":"soldes","تخفيض":"soldes","appart":"appartement","immo":"immobilier","كراء":"immobilier"}
STOP = set("je veux une un des de du la le les pour avec sur en et a au aux mon ma mes ton ta video clip reel tiktok pub faire cree creer genere".split())
MAX_COST = float(os.environ.get("MAX_COST_PER_JOB_USD", "0.60"))
COST = {"5": 0.35, "8": 0.56}  # API ~0,07 $/s 720p, indicatif

def norm(s):
    s = unicodedata.normalize("NFD", s.lower())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    # garde le latin ET l'arabe (mots-clés FR/AR du catalogue 24)
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\u0600-\u06ff ]", " ", s)).strip()

def stem(w):
    return re.sub(r"(s|x|e)$", "", re.sub(r"(aux|eaux)$", "", w)) if len(w) > 4 else w

def tokens(prompt):
    return [stem(SYN.get(w, w)) for w in norm(prompt).split() if w not in STOP]

def key(prompt, duration, fmt):
    # clé canonique : synonymes/stopwords ignorés -> plus de hits L1
    return hashlib.sha256(f"{' '.join(tokens(prompt))}|{duration}|{fmt}".encode()).hexdigest()[:16]

def credits_for(level, duration):
    base = 3 if level == "L3" else 1  # bibliothèque/proche = 1, sur mesure = 3
    return base + (1 if str(duration) == "8" else 0)  # 8 s = +1 crédit

def lookup(prompt, duration, fmt):
    k = key(prompt, duration, fmt)
    if k in CACHE:
        return {"level": "L1", "hit": True, "cost_usd": 0.0, "entry": CACHE[k], "key": k}
    words = set(tokens(prompt))
    best, score, second, score2 = None, 0, None, 0
    for t in CATALOG:
        kw = {stem(SYN.get(norm(w), norm(w))) for w in t["keywords"]}
        other = set(tokens(t["prompt_canonical"] + " " + t["title_fr"]))
        s = sum(3 if w in kw else 1 if w in other else 0 for w in words)
        if norm(prompt) == t["prompt_canonical"]:
            s += 10
        if s > score or (s == score and best and len(t["keywords"]) < len(best["keywords"])):
            if s > score:
                second, score2 = best, score
            best, score = t, s
        elif s > score2:
            second, score2 = t, s
    if best and score >= 6:
        return {"level": "L2", "hit": True, "cost_usd": 0.0, "entry": best, "key": k, "score": score}
    if best and score >= 3:
        # L2.5 : template proche proposé à 1 crédit au lieu de forcer un sur mesure à 3
        return {"level": "L2.5", "hit": True, "proposed": True, "cost_usd": 0.0,
                "entry": best, "key": k, "score": score,
                "alternative": second["title_fr"] if second else None}
    return {"level": "L3", "hit": False, "key": k}

def mock_generate(prompt, duration, fmt):
    cost = COST.get(str(duration), 0.35)
    if cost > MAX_COST:
        raise ValueError(f"coût {cost} $ > plafond {MAX_COST} $ — job refusé")
    # TODO réel : appel provider ici (serveur uniquement), puis stockage MP4.
    return {"title": prompt, "duration_s": duration, "format": fmt,
            "simulation": True, "cost_usd": cost}

class H(BaseHTTPRequestHandler):
    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        if self.path == "/api/catalog":
            return self._json({"templates": CATALOG, "cache_size": len(CATALOG) + len(CACHE)})
        if self.path == "/api/health":
            return self._json({"ok": True, "mode": "mock", "spend_usd": 0})
        if self.path == "/api/metrics":
            req = METRICS["requests"]
            return self._json({**METRICS, "hit_rate": round(METRICS["hits"] / req, 3) if req else 0,
                               "cache_size": len(CATALOG) + len(CACHE)})
        return self._json({"error": "not found"}, 404)
    def do_POST(self):
        if self.path != "/api/jobs":
            return self._json({"error": "not found"}, 404)
        data = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        prompt = str(data.get("prompt", "")).strip()
        duration, fmt = str(data.get("duration", "5")), str(data.get("format", "9:16"))
        if not prompt:
            return self._json({"error": "prompt vide"}, 400)
        overlay = data.get("overlay") or {}  # nom/prix/contact : incrustation, jamais régénération
        r = lookup(prompt, duration, fmt)
        METRICS["requests"] += 1
        if r["hit"]:
            METRICS["hits"] += 1
            METRICS["saved_usd"] = round(METRICS["saved_usd"] + COST.get(duration, 0.35), 2)
            if r["level"] == "L2.5":
                METRICS["l25"] += 1
            return self._json({**r, "credits_charged": credits_for(r["level"], duration),
                               "overlay": overlay, "overlay_cost_usd": 0.0,
                               "format_variants": ["9:16", "1:1", "16:9"],
                               "message": "servi depuis le cache, coût GPU 0, personnalisation par incrustation"})
        try:
            entry = mock_generate(prompt, duration, fmt)
        except ValueError as e:
            return self._json({"error": str(e)}, 402)
        CACHE[r["key"]] = entry
        return self._json({"level": "L3", "hit": False, "generated": True,
                           "credits_charged": credits_for("L3", duration), "overlay": overlay,
                           "added_to_cache": True, "entry": entry,
                           "message": "généré une fois (simulation), ajouté au cache"})
    def log_message(self, *a):
        pass

if __name__ == "__main__":
    print("mock cache server http://127.0.0.1:8765  (aucune dépense)")
    HTTPServer(("127.0.0.1", 8765), H).serve_forever()
