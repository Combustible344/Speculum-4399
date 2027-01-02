import logging
import hashlib
import mimetypes
import os
import random
from time import sleep
import requests
import json
from urllib.parse import urlparse, parse_qs, unquote, urljoin
from urllib.request import url2pathname
from pathlib import Path

from http.server import BaseHTTPRequestHandler

from backends.private import *
from backends.annotation import handle, HANDLERS

from speculum.swfutil import SWFUtil


@handle("get", "", r"(?P<path>.+?\.swf)")
def swf(self: BaseHTTPRequestHandler, query, path):
    logging.info(f"GET SWF {path}")
    cache_dir = (Path("out") / "cache").resolve()
    cache_path = cache_dir.joinpath(path.strip("/")).resolve()
    assert cache_path.is_relative_to(cache_dir), f"{cache_path} not in {cache_dir}"

    if self.no_cache or not cache_path.exists():
        logging.info(f"Downloading at {self.base_url + path}")
        retry = 3
        while True:
            try:
                response = requests.get(
                    self.base_url + path,
                    headers={"Referer": "http://www.4399.com"},
                )
                response.raise_for_status()
                break
            except Exception as e:
                logging.warning(f"Failed to fetch {path}: {e}")
                retry -= 1
                logging.info(f"Retry {retry} times")
                if retry == 0:
                    self.send_response(500)
                    logging.error(f"Failed to fetch {path}")
                    return

        cache_path.parent.mkdir(parents=True, exist_ok=True)
        if self.inject_nested:
            logging.info(f"Processing {path} to {cache_path}")
            rawfile = cache_path.with_suffix(".raw" + cache_path.suffix)
            rawfile.write_bytes(response.content)

            merged_file = cache_path.with_suffix(".merged" + cache_path.suffix)
            util = SWFUtil(os.environ["FLEX_PATH"])
            util.merge(rawfile, Path("out") / "_Interceptor.swf", merged_file)
            util.inject(merged_file, cache_path)
        else:
            cache_path.write_bytes(response.content)
    else:
        logging.info(f"Cache hit {path}")

    logging.info(f"Cache {cache_path}")
    data = cache_path.read_bytes()
    self.send_response(200)
    self.send_header("Content-Type", "application/x-shockwave-flash")
    self.send_header("Content-Length", len(data))
    self.end_headers()
    self.wfile.write(data)


@handle("get", "cdn.comment.4399pk.com", r"/control/ctrl_mo_v5.swf")
def control_swf(self, query):
    self.send_response(418)
    self.end_headers()


@handle("get", "stat.api.4399.com", r"/flash_ctrl_version.xml")
def control_version_xml(self, query):
    self.send_response(418)
    self.end_headers()


@handle("get", "stat.api.4399.com", r"/archive_statistics/log.js")
def archive_statistics_log_js(self, query):
    self.send_response(200)


@handle("get", "save.api.4399.com", r"/index\.php")
def save_index(self, query):
    logging.info(f"GET /save/index, {query=}")
    if query.get("c") == ["realname"] and query.get("ac") == ["status"]:
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.end_headers()
        self.wfile.write(
            json.dumps({"success": 1, "cert": 1, "reconfirm": 0, "status": 1}).encode()
        )
    else:
        self.send_response(404)
        self.end_headers()


@handle("get", "api.speculum.fake", r"/save/get/(?P<index>\d+)")
def save_get(self, query, index):
    logging.info(f"GET /save/get, {index=}")
    game_save = Path("out") / "game_save.json"
    if game_save.exists():
        save = json.loads(game_save.read_text(encoding="utf-8"))["saves"][int(index)]
    else:
        save = None

    self.send_response(200)
    self.send_header("Content-Type", "application/json; charset=utf-8")
    self.end_headers()
    self.wfile.write(json.dumps({"data": save}).encode())


@handle("post", "api.speculum.fake", r"/save/save")
def save_save(self, data):
    logging.info("POST /save/save")
    game_save = Path("out") / "game_save.json"
    if game_save.exists():
        saves = json.loads(game_save.read_text(encoding="utf-8"))
    else:
        saves = {"saves": [None] * 7}

    saves["saves"][data["index"]] = data
    game_save.write_text(json.dumps(saves), encoding="utf-8")
    self.send_response(200)
    self.send_header("Content-Type", "application/json; charset=utf-8")
    self.end_headers()
    self.wfile.write(json.dumps({"success": 1}).encode())


@handle("get", "api.speculum.fake", r"/save/list")
def save_list(self, query):
    logging.info("GET /save/list")
    game_save = Path("out") / "game_save.json"
    if game_save.exists():
        saves = json.loads(game_save.read_text(encoding="utf-8"))["saves"]
    else:
        saves = [None] * 7

    self.send_response(200)
    self.send_header("Content-Type", "application/json; charset=utf-8")
    self.end_headers()
    self.wfile.write(json.dumps(saves).encode())


@handle("post", "api.speculum.fake", r"/__gamepad_log")
def gamepad_log(self, data):
    """Persist diagnostic lines posted by the injected GamepadBridge."""
    try:
        if isinstance(data, (bytes, bytearray)):
            text = bytes(data).decode("utf-8", "replace")
        else:
            text = str(data)
        if not text.endswith("\n"):
            text += "\n"
        log_path = (Path("out") / "gamepad-debug.log").resolve()
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("a", encoding="utf-8") as handle:
            handle.write(text)
        try:
            self.send_response(200)
            self.send_header("Content-Length", "0")
            self.end_headers()
        except OSError:
            pass
    except Exception as exc:
        logging.error("Failed to write gamepad log: %s", exc)
        try:
            self.send_response(500)
            self.end_headers()
        except OSError:
            pass


class SpeculumHandler(BaseHTTPRequestHandler):
    def __init__(self, base_url, no_cache, inject_nested, *args, **kwargs):
        self.base_url = base_url
        self.no_cache = no_cache
        self.inject_nested = inject_nested
        super().__init__(*args, **kwargs)

    def normalize_url(self):
        """
        Normalize the URL to handle different URL formats

        Examples:
        - `/http://example.com` -> `http://example.com`
        - `/https://example.com` -> `https://example.com`
        - `//example.com` -> `http://example.com`
        - `/abc.swf` -> `/abc.swf`
        """
        path = unquote(self.path.removeprefix("/+"))

        self.url = urlparse(path)
        logging.debug(f"Normalized {self.path} to {repr(self.url)}")

    def _serve_local_game_file(self) -> None:
        """Serve a ``file://`` URL generated by a game loaded from disk.

        Some games resolve resources relative to ``loaderInfo.url``.  Because the
        injected game SWF lives in ``out/``, that produces requests such as
        ``file:///.../out/levels/<hash>.xml`` which the interceptor prefixes with
        the local proxy URL.  Map those paths back to the game's remote base URL
        and cache the downloaded file at the requested local path.
        """
        out_dir = Path("out").resolve()
        try:
            local_path = Path(url2pathname(self.url.path)).resolve()
            relative = local_path.relative_to(out_dir)
        except (OSError, ValueError):
            logging.error("Unhandled local file URL %s", self.url.geturl())
            self.send_response(404)
            self.end_headers()
            return

        data: bytes | None = None
        content_type: str | None = None
        if local_path.is_file():
            try:
                data = local_path.read_bytes()
                content_type = mimetypes.guess_type(local_path.name)[0]
            except OSError:
                data = None

        if data is None:
            # If the same resource was already fetched through the generic
            # proxy (which stores under out/cache), reuse that copy too.
            cached = (out_dir / "cache" / relative).resolve()
            if cached.is_file():
                try:
                    data = cached.read_bytes()
                    content_type = mimetypes.guess_type(cached.name)[0]
                except OSError:
                    data = None

        if data is None:
            remote_url = self.base_url.rstrip("/") + "/" + relative.as_posix()
            try:
                response = requests.get(
                    remote_url,
                    headers={"Referer": "http://www.4399.com"},
                    timeout=20,
                )
                response.raise_for_status()
                data = response.content
                content_type = (
                    response.headers.get("Content-Type")
                    or mimetypes.guess_type(local_path.name)[0]
                )
                local_path.parent.mkdir(parents=True, exist_ok=True)
                local_path.write_bytes(data)
                logging.info("Mapped local file %s to %s", relative, remote_url)
            except Exception as exc:
                logging.error(
                    "Failed to fetch local file %s from %s: %s",
                    self.url.geturl(),
                    remote_url,
                    exc,
                )
                self.send_response(404)
                self.end_headers()
                return

        self.send_response(200)
        self.send_header("Content-Type", content_type or "application/octet-stream")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _send_resource(self, data: bytes, content_type: str | None) -> None:
        self.send_response(200)
        self.send_header("Content-Type", content_type or "application/octet-stream")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _serve_network_resource(self) -> None:
        """On-demand resource proxy with local-first caching.

        Relative URLs are resolved against the game's remote base URL, absolute
        HTTP(S) URLs are fetched as-is, and every response is cached under
        ``out/cache``.  Existing files in ``out`` or ``out/cache`` win, so a
        packaged game keeps using its offline resources while newly discovered
        ones are pulled from the network.  This is what lets large games load
        their assets incrementally instead of needing one full download.
        """
        url = self.url
        scheme = (url.scheme or "").lower()
        out_dir = Path("out").resolve()
        cache_dir = (out_dir / "cache").resolve()
        path = url.path or ""
        query = url.query or ""

        if not path or path == "/":
            self.send_response(404)
            self.end_headers()
            return

        def serve_local_candidate(candidate: Path) -> bool:
            try:
                resolved = candidate.resolve()
                if resolved.is_relative_to(out_dir) and resolved.is_file():
                    data = resolved.read_bytes()
                    logging.info("Local resource hit: %s", resolved)
                    self._send_resource(
                        data, mimetypes.guess_type(resolved.name)[0]
                    )
                    return True
            except OSError:
                pass
            return False

        def cache_name(base_rel: Path) -> Path:
            if query:
                digest = hashlib.sha1(query.encode("utf-8")).hexdigest()[:10]
                return base_rel.with_name(base_rel.name + "." + digest)
            return base_rel

        base = self.base_url if self.base_url.endswith("/") else self.base_url + "/"
        remote_url: str | None = None
        cache_path: Path | None = None

        if scheme in ("http", "https"):
            remote_url = url.geturl()
            if remote_url.startswith(base):
                rel_str = remote_url[len(base):].split("?", 1)[0]
                rel_parts = [p for p in rel_str.split("/") if p not in ("", ".", "..")]
                if not rel_parts:
                    self.send_response(404)
                    self.end_headers()
                    return
                base_rel = Path(*rel_parts)
                for candidate in (out_dir / base_rel, cache_dir / base_rel):
                    if serve_local_candidate(candidate):
                        return
                cache_path = (cache_dir / cache_name(base_rel)).resolve()
            else:
                host = (url.hostname or "remote").lower()
                safe_host = "".join(
                    c if c.isalnum() or c in ".-_" else "_" for c in host
                )
                rel_parts = [p for p in path.split("/") if p not in ("", ".", "..")]
                if not rel_parts:
                    rel_parts = ["index"]
                base_rel = Path("_remote") / f"{scheme}_{safe_host}" / Path(*rel_parts)
                cache_path = (cache_dir / cache_name(base_rel)).resolve()
        elif scheme == "":
            rel_ref = path + (("?" + query) if query else "")
            remote_url = urljoin(base, rel_ref)
            rel_parts = [p for p in path.split("/") if p not in ("", ".", "..")]
            if not rel_parts:
                self.send_response(404)
                self.end_headers()
                return
            base_rel = Path(*rel_parts)
            for candidate in (out_dir / base_rel, cache_dir / base_rel):
                if serve_local_candidate(candidate):
                    return
            cache_path = (cache_dir / cache_name(base_rel)).resolve()
        else:
            logging.error("Unsupported resource URL scheme: %s", url.geturl())
            self.send_response(404)
            self.end_headers()
            return

        if cache_path is None or not cache_path.is_relative_to(out_dir):
            self.send_response(404)
            self.end_headers()
            return
        if cache_path.is_file():
            try:
                data = cache_path.read_bytes()
                logging.info("Resource cache hit: %s", cache_path)
                self._send_resource(
                    data, mimetypes.guess_type(cache_path.name)[0]
                )
                return
            except OSError:
                pass

        response = None
        for attempt in range(2):
            try:
                response = requests.get(
                    remote_url,
                    headers={"Referer": "http://www.4399.com"},
                    timeout=30,
                )
                if response.status_code >= 500 and attempt == 0:
                    sleep(0.2)
                    continue
                response.raise_for_status()
                break
            except requests.RequestException as exc:
                logging.warning(
                    "Remote resource fetch failed (%s): %s", remote_url, exc
                )
                response = None
                if attempt == 0:
                    sleep(0.2)

        if response is None:
            logging.error("Remote resource unavailable: %s", remote_url)
            self.send_response(404)
            self.end_headers()
            return

        data = response.content
        content_type = (
            response.headers.get("Content-Type")
            or mimetypes.guess_type(cache_path.name)[0]
        )
        try:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            cache_path.write_bytes(data)
            logging.info(
                "Fetched remote resource %s -> %s (%d bytes)",
                remote_url,
                cache_path,
                len(data),
            )
        except OSError as exc:
            logging.warning("Could not cache %s: %s", cache_path, exc)
        self._send_resource(data, content_type)

    def do_GET(self):
        self.normalize_url()
        if self.url.scheme == "file":
            self._serve_local_game_file()
            return
        query = parse_qs(self.url.query)
        handlers = HANDLERS["get"].get(self.url.netloc, [])
        for handler in handlers:
            match = handler["pattern"].match(self.url.path)
            if match:
                try:
                    handler["handler"](self, query, **match.groupdict())
                except Exception as e:
                    logging.error(f"Failed to handle GET {self.url}, {query=}")
                    logging.exception(e)
                    self.send_response(500)
                finally:
                    break
        else:
            logging.info(f"No specific handler for GET {self.url}; using resource proxy")
            self._serve_network_resource()

    def do_POST(self):
        self.normalize_url()
        query = parse_qs(self.url.query)
        data = self.rfile.read(int(self.headers["Content-Length"]))
        if self.headers.get("Content-Type") == "application/json":
            data = json.loads(data)
        elif self.headers.get("Content-Type") == "application/x-www-form-urlencoded":
            data = parse_qs(data.decode())

        handlers = HANDLERS["post"].get(self.url.netloc, [])
        for handler in handlers:
            match = handler["pattern"].match(self.url.path)
            if match:
                try:
                    handler["handler"](self, data, **match.groupdict())
                except Exception as e:
                    logging.error(
                        f"Failed to handle POST {self.url}, {self.headers=}, {data=}, {query=}"
                    )
                    logging.exception(e)
                    self.send_response(500)
                finally:
                    break
        else:
            logging.error(f"Unhandled POST {self.url}, {data=}, {query=}")
            self.send_response(404)
