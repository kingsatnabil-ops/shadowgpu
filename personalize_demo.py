#!/usr/bin/env python3
"""ShadowGPU — personnalisation SANS régénérer (démo gratuite, 0 dépense).

Principe : le clip template est calculé UNE fois (cache), puis chaque client
reçoit sa version par incrustation locale ffmpeg/PIL : logo (ou monogramme),
nom, titre, prix + prix barré, badge promo animé, téléphone/WhatsApp saisis
par le client, couleurs de marque, sous-titres FR/AR (RTL via RAQM),
QR code (segno si installé, sinon encadré texte — jamais un faux QR),
formats 9:16 / 1:1 / 16:9 (fond flouté ou recadrage), intro/outro.

Honnêteté : ce script ne génère aucun plat/produit/bien, ne crée aucun GPU
et ne masque pas le pied « APERÇU TEMPLATE » des clips d'aperçu
(--safe-bottom 0.81 par défaut ; 0.92 pour un template de production).
Tout texte passe par PIL (pas de drawtext : aucun piège % / apostrophe).

TTS : aucun moteur local n'est supposé. Si piper ou espeak-ng est présent
ET --tts-text fourni, la voix est synthétisée localement ; sinon le script
le dit et met une piste silencieuse (compatibilité plateformes).

Exemples :
  python3 personalize_demo.py                     # démo sur resto-01
  python3 personalize_demo.py --format 1:1 --brand "Chez Karim" \
      --price "49 MAD" --old-price "65 MAD" --promo "-25%" \
      --phone "+212 6 00 00 00 00" --whatsapp "+212 6 00 00 00 00" \
      --color "#0E7C3A" --qr-url "https://example.com/menu" \
      --logo logo.png --photo plat-reel.jpg --lang ar
Dépendance optionnelle gratuite : pip install segno   (QR code)
"""
import argparse, json, math, re, shutil, subprocess, sys, tempfile
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageOps

ROOT = Path(__file__).resolve().parent
BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
REG = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
AR_BOLD = "/usr/share/fonts/truetype/noto/NotoSansArabic-Bold.ttf"
AR_REG = "/usr/share/fonts/truetype/noto/NotoSansArabic-Regular.ttf"
FORMATS = {"9:16": (1080, 1920), "1:1": (1080, 1080), "16:9": (1920, 1080)}


def font(size, bold=True, ar=False):
    p = (AR_BOLD if bold else AR_REG) if ar else (BOLD if bold else REG)
    return ImageFont.truetype(p, size)


def hexcol(s, default=(220, 38, 38)):
    m = re.fullmatch(r"#?([0-9a-fA-F]{6})", (s or "").strip())
    if not m:
        return default
    h = m.group(1)
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def is_ar(txt):
    return bool(re.search(r"[\u0600-\u06FF]", txt or ""))


def draw_text(d, xy, txt, f, fill, anchor="la"):
    """Texte FR ou AR : arabe logique brut + RAQM (jamais reshaper/bidi)."""
    if is_ar(txt):
        d.text(xy, txt, font=f, fill=fill, anchor=anchor,
               direction="rtl", language="ar")
    else:
        d.text(xy, txt, font=f, fill=fill, anchor=anchor)


def text_w(d, txt, f):
    if is_ar(txt):
        return d.textlength(txt, font=f, direction="rtl", language="ar")
    return d.textlength(txt, font=f)


def fit_font(d, txt, max_w, size, bold=True, ar=False, min_size=24):
    while size > min_size and text_w(d, txt, font(size, bold, ar)) > max_w:
        size -= 4
    return font(size, bold, ar)


def rounded_paste(base, img, box, radius):
    """Colle img recadrée (cover) dans box avec coins arrondis."""
    x0, y0, x1, y1 = box
    fitted = ImageOps.fit(img.convert("RGB"), (x1 - x0, y1 - y0))
    mask = Image.new("L", fitted.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        [0, 0, fitted.size[0], fitted.size[1]], radius, fill=255)
    base.paste(fitted, (x0, y0), mask)


def qr_image(url, size):
    """Vrai QR via segno si dispo ; sinon None (on n'invente pas de QR)."""
    try:
        import segno
    except ImportError:
        return None
    import io
    buf = io.BytesIO()
    segno.make(url, error="m").save(buf, kind="png", scale=10, border=1)
    buf.seek(0)
    return Image.open(buf).convert("RGB").resize((size, size), Image.NEAREST)


def make_overlay(a, W, H):
    """Calque transparent pleine image : marque, titre, contact, sous-titres.
    Le badge prix est séparé (animation pop côté ffmpeg)."""
    S = W / 1080.0                      # échelle relative à la largeur 1080
    col = hexcol(a.color)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img, "RGBA")
    pad = int(44 * S)
    # --- haut : logo ou monogramme + nom de marque (zone sûre, sous l'UI) ---
    top = int(H * 0.055)
    chip_h = int(118 * S)
    d.rounded_rectangle([pad, top, W - pad, top + chip_h], int(30 * S),
                        fill=(0, 0, 0, 242))
    logo_box = int(92 * S)
    lx, ly = pad + int(16 * S), top + (chip_h - logo_box) // 2
    if a.logo and Path(a.logo).exists():
        lg = Image.open(a.logo).convert("RGBA")
        lg.thumbnail((logo_box, logo_box))
        img.paste(lg, (lx + (logo_box - lg.width) // 2,
                       ly + (logo_box - lg.height) // 2), lg)
    else:  # monogramme initiales, couleur de marque
        d.rounded_rectangle([lx, ly, lx + logo_box, ly + logo_box],
                            int(22 * S), fill=col + (255,))
        ini = "".join(w[0] for w in a.brand.split()[:2]).upper() or "S"
        draw_text(d, (lx + logo_box / 2, ly + logo_box / 2), ini,
                  font(int(46 * S)), (255, 255, 255), anchor="mm")
    tx = lx + logo_box + int(24 * S)
    f_brand = fit_font(d, a.brand, W - tx - pad - int(10 * S), int(54 * S),
                       ar=is_ar(a.brand))
    draw_text(d, (tx, top + chip_h / 2), a.brand, f_brand,
              (255, 255, 255), anchor="lm")
    # --- titre sous la marque ---
    if a.title:
        f_t = fit_font(d, a.title, W - 2 * pad, int(62 * S), ar=is_ar(a.title))
        y = max(top + chip_h + int(26 * S), int(H * 0.245))
        tw = text_w(d, a.title, f_t)
        d.rounded_rectangle([pad - 8, y - 6, pad + tw + int(36 * S),
                             y + int(88 * S)], int(24 * S), fill=col + (225,))
        draw_text(d, (pad + int(14 * S), y + int(8 * S)), a.title, f_t,
                  (255, 255, 255))
    # --- photo réelle du client (optionnelle) : carte au-dessus du contact ---
    contact_h = int(150 * S)
    contact_y = int(H * a.safe_bottom) - contact_h
    if a.photo and Path(a.photo).exists():
        ph_h = int(H * 0.24)
        box = [pad, contact_y - ph_h - int(24 * S), W - pad,
               contact_y - int(24 * S)]
        d.rounded_rectangle([box[0] - 6, box[1] - 6, box[2] + 6, box[3] + 6],
                            int(34 * S), fill=(255, 255, 255, 255))
        rounded_paste(img, Image.open(a.photo), box, int(30 * S))
        d = ImageDraw.Draw(img, "RGBA")
        tag = "Photo du client" if a.lang == "fr" else "صورة العميل"
        f_tag = font(int(34 * S), ar=(a.lang == "ar"))
        tw = text_w(d, tag, f_tag)
        d.rounded_rectangle([box[0] + 16, box[3] - int(64 * S),
                             box[0] + 40 + tw, box[3] - 14],
                            int(18 * S), fill=(0, 0, 0, 170))
        draw_text(d, (box[0] + 28, box[3] - int(58 * S)), tag, f_tag,
                  (255, 255, 255))
    # --- sous-titres FR et/ou AR, au-dessus de la barre contact ---
    subs = [s for s in (a.subtitle_fr, a.subtitle_ar) if s]
    sy = contact_y - int(24 * S)
    for s in reversed(subs):
        f_s = fit_font(d, s, W - 2 * pad - int(40 * S), int(46 * S),
                       ar=is_ar(s))
        tw = text_w(d, s, f_s)
        bh = int(74 * S)
        d.rounded_rectangle([(W - tw) / 2 - int(24 * S), sy - bh,
                             (W + tw) / 2 + int(24 * S), sy],
                            int(20 * S), fill=(0, 0, 0, 175))
        draw_text(d, (W / 2, sy - bh / 2), s, f_s, (255, 255, 255),
                  anchor="mm")
        sy -= bh + int(12 * S)
    # --- barre contact bas : téléphone / WhatsApp saisis par le client + QR ---
    d.rounded_rectangle([pad, contact_y, W - pad, contact_y + contact_h],
                        int(30 * S), fill=(0, 0, 0, 185))
    qr = qr_image(a.qr_url, int(122 * S)) if a.qr_url else None
    text_max = W - 2 * pad - int(40 * S) - (int(150 * S) if qr else 0)
    lines = []
    if a.phone:
        lines.append(("Tél. " if a.lang == "fr" else "هاتف ") + a.phone)
    if a.whatsapp:
        lines.append("WhatsApp " + a.whatsapp)
    if not lines and a.qr_url and not qr:
        lines.append(a.qr_url)          # repli honnête sans segno
    ly = contact_y + int(18 * S)
    for ln in lines[:2]:
        f_l = fit_font(d, ln, text_max, int(48 * S), ar=is_ar(ln))
        draw_text(d, (pad + int(26 * S), ly), ln, f_l, (255, 255, 255))
        ly += int(62 * S)
    if qr:
        qx = W - pad - int(138 * S)
        qy = contact_y + (contact_h - qr.height) // 2
        d.rounded_rectangle([qx - 6, qy - 6, qx + qr.width + 6,
                             qy + qr.height + 6], 12, fill=(255, 255, 255))
        img.paste(qr, (qx, qy))
    return img


def make_badge(a, W):
    """Badge prix circulaire incliné (prix, prix barré, promo)."""
    S = W / 1080.0
    size = int(340 * S)
    col = hexcol(a.color)
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img, "RGBA")
    d.ellipse([6, 6, size - 6, size - 6], fill=col + (245,),
              outline=(255, 255, 255, 255), width=max(4, int(8 * S)))
    cy = size / 2
    if a.promo:
        draw_text(d, (size / 2, cy - int(88 * S)), a.promo,
                  font(int(52 * S)), (255, 255, 255), anchor="mm")
    f_p = fit_font(d, a.price, size - int(70 * S), int(76 * S))
    draw_text(d, (size / 2, cy + (int(6 * S) if a.promo else -int(30 * S))),
              a.price, f_p, (255, 255, 255), anchor="mm")
    if a.old_price:
        oy = cy + int(84 * S)
        f_o = font(int(44 * S), bold=False)
        draw_text(d, (size / 2, oy), a.old_price, f_o, (255, 255, 255, 220),
                  anchor="mm")
        tw = text_w(d, a.old_price, f_o)
        d.line([size / 2 - tw / 2 - 6, oy, size / 2 + tw / 2 + 6, oy],
               fill=(255, 255, 255), width=max(3, int(6 * S)))
    return img.rotate(10, expand=True, resample=Image.BICUBIC)


def make_card(a, W, H, kind):
    """Intro (marque) ou outro (contact + QR) plein cadre, couleur de marque."""
    S = W / 1080.0
    col = hexcol(a.color)
    img = Image.new("RGB", (W, H), col)
    d = ImageDraw.Draw(img, "RGBA")
    for i in range(12):  # cercles décoratifs déterministes
        cx, cy = (i * 271) % W, (i * 389) % H
        r = int((60 + (i * 37) % 150) * S)
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(255, 255, 255, 26))
    if kind == "intro":
        f = fit_font(d, a.brand, W - int(120 * S), int(96 * S),
                     ar=is_ar(a.brand))
        draw_text(d, (W / 2, H * 0.44), a.brand, f, (255, 255, 255),
                  anchor="mm")
        if a.title:
            f2 = fit_font(d, a.title, W - int(120 * S), int(54 * S),
                          bold=False, ar=is_ar(a.title))
            draw_text(d, (W / 2, H * 0.44 + int(110 * S)), a.title, f2,
                      (255, 255, 255, 235), anchor="mm")
    else:
        cta = "Commandez maintenant" if a.lang == "fr" else "اطلب الآن"
        draw_text(d, (W / 2, H * 0.30), cta,
                  font(int(72 * S), ar=(a.lang == "ar")), (255, 255, 255),
                  anchor="mm")
        qr = qr_image(a.qr_url, int(380 * S)) if a.qr_url else None
        y = H * 0.38
        if qr:
            img.paste(qr, (int(W / 2 - qr.width / 2), int(y)))
            y += qr.height + int(50 * S)
        lbl = ("Tél. " if a.lang == "fr" else "هاتف ", "WhatsApp ")
        for ln in [l + x for l, x in zip(lbl, (a.phone, a.whatsapp)) if x]:
            draw_text(d, (W / 2, y), ln, font(int(58 * S)),
                      (255, 255, 255), anchor="mm")
            y += int(84 * S)
        f = fit_font(d, a.brand, W - int(120 * S), int(52 * S),
                     ar=is_ar(a.brand))
        draw_text(d, (W / 2, H * 0.90), a.brand, f, (255, 255, 255, 230),
                  anchor="mm")
    return img


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        print("ECHEC ffmpeg:\n", r.stderr[-1500:], file=sys.stderr)
        sys.exit(1)
    return r


def probe(p):
    r = run(["ffprobe", "-v", "error", "-show_entries",
             "stream=codec_type,codec_name,width,height,r_frame_rate",
             "-show_entries", "format=duration,size", "-of", "json", str(p)])
    return json.loads(r.stdout)


def tts_wav(text, lang, tmp):
    """Voix locale si un moteur existe, sinon None (jamais de fausse voix)."""
    if shutil.which("espeak-ng"):
        out = tmp / "voix.wav"
        voice = "ar" if lang == "ar" else "fr"
        r = subprocess.run(["espeak-ng", "-v", voice, "-s", "150",
                            "-w", str(out), text],
                           capture_output=True, text=True)
        return out if r.returncode == 0 and out.exists() else None
    return None  # piper exige un modèle .onnx fourni par l'utilisateur


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--input", default=str(
        ROOT / "clips/resto-01-plat-du-jour-apercu-5s.mp4"))
    ap.add_argument("--output", default=str(
        ROOT / "clips/demo-personnalise.mp4"))
    ap.add_argument("--brand", default="Restaurant Démo")
    ap.add_argument("--title", default="Plat du jour")
    ap.add_argument("--price", default="12,90 €")
    ap.add_argument("--old-price", default="16,90 €")
    ap.add_argument("--promo", default="-25%")
    ap.add_argument("--phone", default="+33 6 00 00 00 00")
    ap.add_argument("--whatsapp", default="+33 6 00 00 00 00")
    ap.add_argument("--color", default="#DC2626", help="couleur marque #RRGGBB")
    ap.add_argument("--logo", default="", help="PNG logo client (optionnel)")
    ap.add_argument("--photo", default="", help="vraie photo client (optionnel)")
    ap.add_argument("--format", default="9:16", choices=list(FORMATS))
    ap.add_argument("--fit", default="blur", choices=["blur", "crop"],
                    help="blur = fond flouté (rien perdu), crop = recadrage")
    ap.add_argument("--lang", default="fr", choices=["fr", "ar"])
    ap.add_argument("--subtitle-fr", default="Plat du jour, fait maison")
    ap.add_argument("--subtitle-ar", default="طبق اليوم، صناعة منزلية")
    ap.add_argument("--qr-url", default="https://example.com/demo")
    ap.add_argument("--intro", type=float, default=0.7, help="secondes, 0=non")
    ap.add_argument("--outro", type=float, default=1.0, help="secondes, 0=non")
    ap.add_argument("--safe-bottom", type=float, default=0.81,
                    help="0.81 aperçu (pied honnête visible), 0.92 production")
    ap.add_argument("--tts-text", default="",
                    help="voix locale si piper/espeak-ng présent, sinon ignoré")
    a = ap.parse_args()
    W, H = FORMATS[a.format]
    src = Path(a.input)
    if not src.exists():
        sys.exit(f"Clip introuvable : {src}")
    dur = float(probe(src)["format"]["duration"])

    with tempfile.TemporaryDirectory(prefix="shadowgpu_") as td:
        tmp = Path(td)
        make_overlay(a, W, H).save(tmp / "overlay.png")
        badge = make_badge(a, W)
        badge.save(tmp / "badge.png")
        # 1) mise au format : fond flouté (préserve tout) ou recadrage centre
        if a.fit == "blur":
            base = (f"[0:v]split[a][b];[a]scale={W}:{H}:"
                    f"force_original_aspect_ratio=increase,crop={W}:{H},"
                    f"boxblur=28:2,eq=brightness=-0.08[bg];"
                    f"[b]scale={W}:{H}:force_original_aspect_ratio=decrease"
                    f"[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2[base]")
        else:
            base = (f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,"
                    f"crop={W}:{H}[base]")
        # 2) calque principal en fondu + badge prix en pop (échelle animée)
        bx, by = int(W * 0.60), int(H * 0.30)
        fc = (base + ";"
              "[1:v]format=rgba,fade=t=in:st=0.25:d=0.45:alpha=1[ov];"
              "[base][ov]overlay=0:0[v1];"
              f"[2:v]format=rgba,scale=w='{badge.width}*"
              f"min(max((t-0.55)/0.35,0.01),1)':h=-1:eval=frame,"
              "fade=t=in:st=0.55:d=0.2:alpha=1[bd];"
              f"[v1][bd]overlay=x='{bx}':y='{by}':eval=frame,"
              "format=yuv420p[vout]")
        main_mp4 = tmp / "main.mp4"
        run(["ffmpeg", "-y", "-v", "error", "-i", str(src),
             "-loop", "1", "-t", str(dur), "-i", str(tmp / "overlay.png"),
             "-loop", "1", "-t", str(dur), "-i", str(tmp / "badge.png"),
             "-filter_complex", fc, "-map", "[vout]",
             "-r", "30", "-c:v", "libx264", "-preset", "veryfast",
             "-crf", "21", "-an", str(main_mp4)])
        # 3) intro / outro (cartes PIL) puis concaténation ré-encodée
        segs = []
        for kind, secs in (("intro", a.intro), ("main", dur),
                           ("outro", a.outro)):
            if secs <= 0:
                continue
            if kind == "main":
                segs.append(main_mp4)
                continue
            png = tmp / f"{kind}.png"
            make_card(a, W, H, kind).save(png)
            seg = tmp / f"{kind}.mp4"
            run(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-t", str(secs),
                 "-i", str(png), "-vf",
                 "fade=t=in:st=0:d=0.25,fade=t=out:"
                 f"st={max(secs - 0.25, 0)}:d=0.25,format=yuv420p",
                 "-r", "30", "-c:v", "libx264", "-preset", "veryfast",
                 "-crf", "21", "-an", str(seg)])
            segs.append(seg)
        lst = tmp / "list.txt"
        lst.write_text("".join(f"file '{s}'\n" for s in segs))
        # 4) audio : TTS locale si dispo, sinon silence (dit honnêtement)
        wav = tts_wav(a.tts_text, a.lang, tmp) if a.tts_text else None
        if a.tts_text and not wav:
            print("TTS : aucun moteur local (piper/espeak-ng) — "
                  "piste silencieuse, aucune voix inventée.")
        out = Path(a.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        cmd = ["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0",
               "-i", str(lst)]
        if wav:
            cmd += ["-i", str(wav), "-filter_complex",
                    f"[1:a]adelay={int(a.intro * 1000)}:all=1,"
                    "apad,atrim=0:60[aout]",
                    "-map", "0:v", "-map", "[aout]", "-shortest"]
        else:
            cmd += ["-f", "lavfi", "-i",
                    "anullsrc=channel_layout=stereo:sample_rate=48000",
                    "-map", "0:v", "-map", "1:a", "-shortest"]
        cmd += ["-c:v", "copy",  # segments déjà encodés aux mêmes paramètres
                "-c:a", "aac", "-b:a", "128k", "-ar", "48000",
                "-movflags", "+faststart", str(out)]
        run(cmd)
        # 5) sous-titres .srt à côté (réutilisables tels quels)
        srt = out.with_suffix(".srt")
        lines, t0 = [], a.intro
        for txt in (a.subtitle_fr, a.subtitle_ar):
            if txt:
                def ts(x):
                    return (f"00:{int(x) // 60:02d}:{int(x) % 60:02d},"
                            f"{int(round((x % 1) * 1000)):03d}")
                lines.append(f"{len(lines) + 1}\n{ts(t0)} --> "
                             f"{ts(t0 + dur)}\n{txt}\n")
        if lines:
            srt.write_text("\n".join(lines), encoding="utf-8")
    info = probe(out)
    v = [s for s in info["streams"] if s["codec_type"] == "video"][0]
    print(json.dumps({"sortie": str(out), "format": a.format,
                      "largeur": v["width"], "hauteur": v["height"],
                      "codec": v["codec_name"], "fps": v["r_frame_rate"],
                      "duree_s": round(float(info["format"]["duration"]), 3),
                      "taille_octets": int(info["format"]["size"]),
                      "qr": "segno" if qr_image("x", 8) else "absent (texte)",
                      "cout": 0}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
