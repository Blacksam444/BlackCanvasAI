"""Publish selected gallery artwork after the owner gives approval."""
import argparse
import base64
import json
import os
import sys
import zipfile
from urllib.parse import quote
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

STUDIO = "http://127.0.0.1:8010"
GALLERY = "https://gallery.celestialhue.art"
FIELDS = ("title", "collection", "tags", "notes", "favorite", "dimensions", "medium", "price", "sale_status", "listing_url")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, url):
        return None


def read(url, *, data=None, headers=None):
    with build_opener(NoRedirect).open(Request(url, data=data, headers=headers or {}), timeout=60) as response:
        return response.read()


def artwork_payload(artwork, image):
    if not artwork.get("gallery_visible") or artwork["sale_status"] in {"Sold", "Not for sale"}:
        raise ValueError(f"Artwork is unavailable for gallery publication: {artwork['title']}")
    return {**{field: artwork[field] for field in FIELDS if field in artwork},
            "image_base64": base64.b64encode(image).decode("ascii")}


def selected_artworks(args):
    if args.package:
        with zipfile.ZipFile(args.package) as package:
            manifest = json.loads(package.read("gallery.json"))["artworks"]
            selections = []
            for title in args.title:
                matches = [item for item in manifest if item["title"] == title]
                if len(matches) != 1:
                    raise ValueError(f"Expected one package artwork named {title!r}.")
                artwork = matches[0]
                selections.append(artwork_payload(artwork, package.read(f"images/{artwork['filename']}")))
            return selections

    library = {item["id"]: item for item in json.loads(read(STUDIO + "/api/artworks"))}
    selections = []
    for artwork_id in args.id:
        artwork = library.get(artwork_id)
        if artwork is None:
            raise ValueError(f"Artwork ID {artwork_id} is missing from Image Studio.")
        original = read(f"{STUDIO}/uploads/{quote(artwork['filename'], safe='')}")
        selections.append(artwork_payload(artwork, original))
    return selections


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--id", action="append", type=int, help="Selected Image Studio artwork ID. Repeat for multiple works.")
    parser.add_argument("--package", help="Local release package, used with one or more exact titles.")
    parser.add_argument("--title", action="append", help="Exact artwork title in the package. Repeat for multiple works.")
    args = parser.parse_args()
    if not ((args.id and not (args.package or args.title)) or (not args.id and args.package and args.title)):
        parser.error("Use --id, or use --package with one or more --title arguments.")
    token = os.environ.get("BLACKCANVAS_GALLERY_ADD_TOKEN", "").strip()
    if len(token) < 32:
        parser.error("The publishing environment needs BLACKCANVAS_GALLERY_ADD_TOKEN from its secret store.")
    try:
        batch = {"artworks": selected_artworks(args)}
        result = json.loads(read(
            GALLERY + "/api/gallery-publish", data=json.dumps(batch).encode(),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
        ))
        public = {item["id"]: item for item in json.loads(read(GALLERY + "/api/gallery-artworks?browse=true"))}
        for item in result["artworks"]:
            record = public.get(item["id"])
            if not record or not read(f"{GALLERY}/api/gallery-artworks/{item['id']}/image"):
                raise ValueError(f"Could not verify {item['title']!r} in the public gallery.")
            print(f"{'Published' if item['added'] else 'Already public'}: {record['title']}")
    except HTTPError as exc:
        print(f"Gallery publication or verification returned HTTP {exc.code}. Check current public listings before retrying.", file=sys.stderr)
        return 1
    except (URLError, OSError, ValueError, KeyError, zipfile.BadZipFile) as exc:
        print(f"Gallery publication or verification failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
