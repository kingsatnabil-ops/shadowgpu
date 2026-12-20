# ShadowGPU — video template cache prototype

**FR** · Prototype gratuit pour tester une idée simple : générer une vidéo **une seule fois** sur un vrai serveur (API vidéo ou GPU cloud), la mettre en cache, puis la resservir personnalisée — logo, prix, texte — sans recalculer.
**EN** · Free prototype testing a simple idea: generate a video **once** on a real server (video API or cloud GPU), cache it, then serve it again personalized — logo, price, text — without recomputing.

> Honest note / Note honnête : ShadowGPU does **not** invent a GPU and does not create computing power from software. Real compute happens once, somewhere with real silicon. The cache only reuses what was already computed. A brand-new unique prompt always needs one real generation.
> ShadowGPU n'invente **pas** de GPU et ne crée pas de puissance par logiciel. Le calcul réel se fait une fois, sur du vrai silicium. Le cache réutilise seulement ce qui est déjà calculé.

## Live demo / Démo en ligne
https://bamplayer.com/video-cache/ — 24 templates (restaurants, e-commerce, immobilier / real estate), FR/AR, preview before buying. Preview clips are clearly labelled simulations, not real dishes/products/properties.

## How it works / Principe
1. **L1 exact hit** — same normalized prompt + duration + format already generated → served instantly, GPU cost 0.
2. **L2 template hit** — close keywords (FR / darija / Arabic / arabizi) match a pre-filled template → library video + personalized overlay.
3. **L2.5 close match** — one keyword proposes the nearest template instead of forcing a custom generation.
4. **L3 miss** — one real server generation (video API ≈ $0.07/s at 720p, 5 s ≈ $0.35), result stored → becomes L1 for everyone after.

## What's in this repo / Contenu
- `demo/index.html` — static FR/AR preview page, cache search before generation, before/after personalization.
- `catalog.json` — 24 templates with FR/AR prompts and keywords.
- `server_stub.py` — stdlib-only mock relay server, same L1/L2/L2.5/L3 logic, `/api/metrics` for hit rate and avoided cost. No network calls, no keys.
- `personalize_demo.py` — overlay personalization without regenerating: price badge, contact bar, logo/name, brand color, QR code, FR/AR subtitles, 9:16 / 1:1 / 16:9.
- `docs/PROMPTS-24.md` — the 24 generation prompts.
- `docs/MEASUREMENT.md` — how we will measure stars, feedback and real interest.

## Try it / Essayer
```bash
python3 server_stub.py          # mock server, no API key needed
open demo/index.html            # static preview page
```

## Feedback wanted / Retours cherchés
This is a free community test. Star the repo if the idea makes sense, open an issue with: your use case, the template you'd want, and whether you'd pay €5 for 10 personalized videos. Honest criticism welcome — especially on cache hit-rate assumptions.

## License
MIT — see `LICENSE`.
