# pass the ___ down

A generator for the "pass the X down" meme. Enter a name and an image (a URL or an upload). It returns a 498x498 gif that loops forever. The output uses the same motion track and the same 4030 ms timing as `pass-the-rigney-down.gif`.

Animated gif and webp inputs stay animated. The avatar clock runs a whole number of its own loops per 4.03 s, so both animations wrap together.

## Files

```
render.py                 track, timing, caption and gif encode (Pillow + numpy)
server.py                 stdlib HTTP server: static page + POST /api/render
public/index.html         the page (boondit design, braille background field)
assets/track.json         motion track measured from the original gif
assets/cleanexceptcaption.png   background frame with the caption word removed
Dockerfile, docker-compose.yml  container bound to 127.0.0.1:8793
deploy/pass.boondit.com.conf    nginx vhost for the VPS
```

`render.py` is lifted from the scripts that built the rigney and advaith gifs. The track is not re-derived. It is the same `track.json`, the same drift bridge, the same 18 ms smoothing, 121 frames and phase.

## API

```
POST /api/render?name=<name>              body: image bytes
POST /api/render?name=<name>&url=<url>    empty body, the server fetches the url
-> 200 image/gif, or 4xx {"error": "..."}
```

Limits:

- Names are capped at 40 characters. Long names shrink to fit.
- Images are capped at 8 MB and 40 megapixels. Only the first 240 input frames are used.
- URL fetch has a 10 s total deadline and follows at most 3 redirects.
- URL fetch refuses any host that resolves to a non-global address: private, LAN, loopback, link-local, CGNAT or metadata. The checked IP is pinned for the connection, so DNS rebinding cannot swap it. Every redirect hop is checked the same way.
- Two renders run at once. Nothing is stored.

## Run

```sh
docker compose up -d --build     # http://127.0.0.1:8793
python render.py Rigney avatar.webp out.gif   # CLI, asserts 4030 ms + loop
```

## Deploy (after review)

See `deploy/pass.boondit.com.conf`. Cloudflare proxied A record to the VPS, a Let's Encrypt cert through the webroot, the vhost, then `docker compose up -d --build`.
