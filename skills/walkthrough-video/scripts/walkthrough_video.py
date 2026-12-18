#!/usr/bin/env python3
"""Rehearse or film a captioned, asserted take of a local web app."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4


class Refused(Exception):
    """An input, action, or observed result did not meet the take contract."""


def object_fields(
    value: object,
    label: str,
    required: set[str],
    optional: frozenset[str] = frozenset(),
) -> dict[str, object]:
    if (
        not isinstance(value, dict)
        or not required <= value.keys() <= required | optional
    ):
        fields = ", ".join(sorted(required))
        extras = f" (optional: {', '.join(sorted(optional))})" if optional else ""
        raise Refused(f"{label}: expected fields {fields}{extras}")
    return value


def text(value: object, label: str, *, allow_empty: bool = False) -> str:
    if (
        not isinstance(value, str)
        or "\0" in value
        or (not allow_empty and not value.strip())
    ):
        raise Refused(
            f"{label}: expected text{' (nonempty)' if not allow_empty else ''}"
        )
    return value


def items(value: object, label: str, maximum: int) -> list[object]:
    if not isinstance(value, list) or not 1 <= len(value) <= maximum:
        raise Refused(f"{label}: expected 1–{maximum} items")
    return value


def number(value: object, label: str, low: int, high: int) -> int:
    if type(value) is not int or not low <= value <= high:
        raise Refused(f"{label}: expected an integer in {low}–{high}")
    return value


def origin(url: str) -> str:
    parsed = urlsplit(url)
    if (
        parsed.scheme != "http"
        or parsed.hostname != "127.0.0.1"
        or parsed.username is not None
        or "\\" in url
        or any(ord(char) <= 32 for char in url)
        or parsed.port == 0
    ):
        raise Refused("target must be an HTTP URL on 127.0.0.1, without credentials")
    port = parsed.port
    return "http://127.0.0.1" if port in (None, 80) else f"http://127.0.0.1:{port}"


@dataclass(frozen=True)
class Witness:
    selector: str
    expected: str

    @classmethod
    def parse(cls, value: object, label: str) -> Witness:
        obj = object_fields(value, label, {"selector", "text"})
        return cls(
            text(obj["selector"], label).strip(), text(obj["text"], label).strip()
        )


@dataclass(frozen=True)
class Beat:
    caption: str
    actions: list[tuple[str, ...]]
    witness: Witness
    hold_ms: int

    @classmethod
    def parse(cls, value: object, label: str) -> Beat:
        obj = object_fields(
            value, label, {"caption", "actions", "expect"}, frozenset({"hold_ms"})
        )
        caption = text(obj["caption"], f"{label}.caption").strip()
        if len(caption) > 100 or any(
            char in caption for char in ("\r", "\n", "<", ">")
        ):
            raise Refused(
                f"{label}.caption: use one plain-text line of at most 100 characters"
            )
        actions = [
            action_args(item, f"{label}.actions[{index}]")
            for index, item in enumerate(
                items(obj["actions"], f"{label}.actions", 8), start=1
            )
        ]
        if all(action[0] == "scroll" for action in actions):
            raise Refused(f"{label}: include a click or fill that produces the result")
        return cls(
            caption,
            actions,
            Witness.parse(obj["expect"], f"{label}.expect"),
            number(obj.get("hold_ms", 2500), f"{label}.hold_ms", 1500, 10000),
        )


def action_args(value: object, label: str) -> tuple[str, ...]:
    obj = object_fields(
        value, label, {"type"}, frozenset({"selector", "text", "pixels"})
    )
    kind = obj["type"]
    if kind == "click" and obj.keys() == {"type", "selector"}:
        return ("click", text(obj["selector"], label).strip())
    if kind == "fill" and obj.keys() == {"type", "selector", "text"}:
        return (
            "fill",
            text(obj["selector"], label).strip(),
            text(obj["text"], label, allow_empty=True),
        )
    if kind == "scroll" and obj.keys() == {"type", "pixels"}:
        pixels = number(obj["pixels"], f"{label}.pixels", -2000, 2000)
        if pixels:
            return ("scroll", "down" if pixels > 0 else "up", str(abs(pixels)))
    raise Refused(
        f"{label}: expected click + selector, fill + selector/text, or scroll + nonzero pixels"
    )


@dataclass(frozen=True)
class Plan:
    url: str
    fixture: str
    revision: str
    initial: Witness
    beats: list[Beat]

    @classmethod
    def parse(cls, raw: bytes) -> Plan:
        obj = object_fields(
            json.loads(raw), "plan", {"url", "fixture", "revision", "initial", "beats"}
        )
        url = text(obj["url"], "plan.url")
        origin(url)
        initial = Witness.parse(obj["initial"], "plan.initial")
        beats = [
            Beat.parse(item, f"beat {index}")
            for index, item in enumerate(items(obj["beats"], "plan.beats", 10), start=1)
        ]
        if len({initial, *(beat.witness for beat in beats)}) != len(beats) + 1:
            raise Refused(
                "each beat needs a distinct visible result, not a reused witness"
            )
        return cls(
            url,
            text(obj["fixture"], "plan.fixture"),
            text(obj["revision"], "plan.revision"),
            initial,
            beats,
        )


def run(
    *args: str,
    env: dict[str, str] | None = None,
    stdin: str | None = None,
    timeout: int = 30,
) -> str:
    result = subprocess.run(
        args,
        input=stdin,
        capture_output=True,
        text=True,
        check=False,
        env=env,
        timeout=timeout,
    )
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip()
        raise Refused(f"{Path(args[0]).name}: {detail or f'exit {result.returncode}'}")
    return result.stdout.strip()


def save(path: Path, value: object) -> None:
    with path.open("x", encoding="utf-8") as file:
        json.dump(value, file, indent=2, ensure_ascii=False)
        file.write("\n")


def sha(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


class Browser:
    def __init__(self, chrome: Path, scratch: Path, allowed_origin: str) -> None:
        self.allowed_origin = allowed_origin
        config = scratch / "browser.json"
        save(config, {})
        self.env = {
            name: os.environ[name]
            for name in ("PATH", "HOME", "TMPDIR", "LANG")
            if name in os.environ
        }
        self.env["AGENT_BROWSER_DEFAULT_TIMEOUT"] = "5000"
        self.args = (
            "agent-browser",
            "--session",
            f"armory-demo-{uuid4().hex}",
            "--config",
            str(config),
            "--executable-path",
            str(chrome),
            "--allowed-domains",
            "127.0.0.1",
            "--download-path",
            str(scratch),
        )

    def call(self, *args: str) -> str:
        return run(*self.args, *args, env=self.env)

    def act(self, action: tuple[str, ...]) -> None:
        self.assert_origin()
        run(
            *self.args,
            "batch",
            "--json",
            "--bail",
            "--omit-command",
            stdin=json.dumps([action]),
            env=self.env,
        )
        self.assert_origin()

    def assert_origin(self) -> None:
        if origin(self.call("get", "url")) != self.allowed_origin:
            raise Refused(f"page left the approved origin {self.allowed_origin}")

    def witness(
        self, witness: Witness, *, absent: bool = False, hold_ms: int = 0
    ) -> None:
        # Only data from the shot list enters this read-only predicate.
        selector, expected, site = map(
            json.dumps, (witness.selector, witness.expected, self.allowed_origin)
        )
        snapshot = f"""(() => {{
          if (location.origin !== {site}) return {{sameOrigin: false}};
          const matches = document.querySelectorAll({selector});
          const node = matches.length === 1 ? matches[0] : null;
          if (!(node instanceof HTMLElement)) return {{count: matches.length}};
          const rect = node.getBoundingClientRect();
          const visible = node.checkVisibility({{opacityProperty: true, visibilityProperty: true}}) &&
            rect.width > 0 && rect.height > 0 && rect.x >= 0 && rect.y >= 0 &&
            rect.right <= innerWidth && rect.bottom <= innerHeight;
          return {{visible, text: node.innerText.trim()}};
        }})()"""
        matches = f"(value => value.visible === true && value.text === {expected})({snapshot})"
        if absent:
            if json.loads(self.call("eval", matches)) is True:
                raise Refused(
                    f"result already visible before the beat: {witness.selector} = {witness.expected!r}"
                )
            return
        if hold_ms:
            # Sample the actual result without waiting for it to reappear.
            hold = f"""(async () => {{
              const until = performance.now() + {hold_ms};
              for (;;) {{
                if (!({matches})) return false;
                const remaining = until - performance.now();
                if (remaining <= 0) return true;
                await new Promise(resolve => setTimeout(resolve, Math.min(remaining, 100)));
              }}
            }})()"""
            if json.loads(self.call("eval", hold)) is not True:
                raise Refused(
                    f"visible result disappeared during the reading hold: {witness.selector}"
                )
            return
        try:
            self.call("wait", "--fn", matches)
        except Refused as exc:
            actual = self.call("eval", f"JSON.stringify({snapshot})")
            raise Refused(
                f"expected visible {witness.selector} = {witness.expected!r}; observed {actual}"
            ) from exc


@dataclass(frozen=True)
class Cue:
    text: str
    start: int
    end: int


def timestamp(ms: int) -> str:
    seconds, millis = divmod(ms, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02}:{minutes:02}:{seconds:02},{millis:03}"


def mux(scratch: Path, cues: list[Cue]) -> dict[str, object]:
    raw = scratch / "take.mp4"
    seconds = float(
        run(
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(raw),
        )
    )
    duration_ms = round(seconds * 1000)
    blocks = []
    for index, cue in enumerate(cues, start=1):
        end = min(cue.end, duration_ms)
        if end - cue.start < 1000:
            raise Refused(
                f"caption {index} has less than one second of recorded screen time"
            )
        blocks.append(
            f"{index}\n{timestamp(cue.start)} --> {timestamp(end)}\n{cue.text}\n"
        )
    captions = scratch / "captions.srt"
    captions.write_text("\n".join(blocks), encoding="utf-8")
    movie = scratch / "demo.mp4"
    ffmpeg = ("ffmpeg", "-nostdin", "-v", "error", "-xerror")
    run(
        *ffmpeg,
        "-i",
        str(raw),
        "-i",
        str(captions),
        "-map",
        "0:v:0",
        "-map",
        "1:s:0",
        "-c:v",
        "copy",
        "-c:s",
        "mov_text",
        "-disposition:s:0",
        "default",
        "-movflags",
        "+faststart",
        str(movie),
    )
    run(*ffmpeg, "-i", str(movie), "-map", "0:v:0", "-f", "null", "-")
    frame = scratch / "result.png"
    run(*ffmpeg, "-sseof", "-0.4", "-i", str(movie), "-frames:v", "1", str(frame))
    return {
        "video_duration_ms": duration_ms,
        "sha256": {path.name: sha(path) for path in (raw, movie, captions, frame)},
    }


def check_rehearsal(path: Path, plan_hash: str) -> None:
    receipt = json.loads(path.read_bytes())
    if (
        not isinstance(receipt, dict)
        or receipt.get("status") != "rehearsed"
        or receipt.get("plan_sha256") != plan_hash
    ):
        raise Refused(
            "record requires a passing rehearsal receipt for these exact shot-list bytes"
        )


def take(plan_file: Path, chrome: Path, out: Path, rehearsal: Path | None) -> None:
    raw = plan_file.read_bytes()
    plan = Plan.parse(raw)
    plan_hash = hashlib.sha256(raw).hexdigest()
    recording = rehearsal is not None
    if rehearsal is not None:
        check_rehearsal(rehearsal, plan_hash)
    if not chrome.is_file() or not os.access(chrome, os.X_OK):
        raise Refused("--chrome must identify an existing executable")
    for executable in (
        ("agent-browser", "ffmpeg", "ffprobe") if recording else ("agent-browser",)
    ):
        if not shutil.which(executable):
            raise Refused(f"missing executable on PATH: {executable}")

    out.mkdir(mode=0o700)
    (out / "shots.json").write_bytes(raw)
    stage = "open target"
    observations: list[dict[str, object]] = []
    cues: list[Cue] = []
    try:
        with tempfile.TemporaryDirectory(prefix=".capture-", dir=out) as directory:
            scratch = Path(directory)
            browser = Browser(chrome, scratch, origin(plan.url))
            try:
                browser.call("open", plan.url)
                browser.assert_origin()
                browser.call("set", "viewport", "1280", "800", "1")
                stage = "verify reset state"
                browser.witness(plan.initial)
                clock = time.monotonic()
                if recording:
                    stage = "start recording"
                    browser.call(
                        "record",
                        "start",
                        str(scratch / "take.mp4"),
                        "--cursor",
                        "--contact-sheet",
                    )
                    clock = time.monotonic()

                def offset() -> int:
                    return round((time.monotonic() - clock) * 1000)

                for index, beat in enumerate(plan.beats, start=1):
                    stage = f"beat {index}: precondition"
                    browser.witness(beat.witness, absent=True)
                    for action_index, action in enumerate(beat.actions, start=1):
                        stage = f"beat {index}: action {action_index} ({action[0]})"
                        browser.act(action)
                    stage = f"beat {index}: verify result"
                    browser.witness(beat.witness)
                    observed_at = offset()
                    if recording:
                        stage = f"beat {index}: reading hold"
                        browser.witness(beat.witness, hold_ms=beat.hold_ms)
                        cues.append(Cue(beat.caption, observed_at, offset()))
                    observations.append(
                        {
                            "beat": index,
                            "selector": beat.witness.selector,
                            "visible_text": beat.witness.expected,
                            "host_ms_after_start": observed_at,
                        }
                    )
                stage = "save capture" if recording else "save rehearsal frame"
                if recording:
                    browser.call("record", "stop")
                else:
                    browser.call("screenshot", str(scratch / "rehearsal.png"))
            except (
                Refused,
                ValueError,
                subprocess.TimeoutExpired,
                OSError,
                KeyboardInterrupt,
            ) as exc:
                try:
                    browser.call("close")
                except (Refused, subprocess.TimeoutExpired, OSError) as cleanup:
                    exc.add_note(f"owned browser cleanup failed: {cleanup}")
                raise
            else:
                stage = "close owned browser"
                browser.call("close")
            stage = "verify and deliver media" if recording else "deliver rehearsal"
            artifact: dict[str, object] = mux(scratch, cues) if recording else {}
            names = (
                ("take.mp4", "captions.srt", "result.png", "take.contact-sheet.png")
                if recording
                else ("rehearsal.png",)
            )
            for name in names:
                (scratch / name).rename(out / name)
            receipt = {
                "status": "recorded" if recording else "rehearsed",
                "url": plan.url,
                "fixture": plan.fixture,
                "revision": plan.revision,
                "plan_sha256": plan_hash,
                "initial": {
                    "selector": plan.initial.selector,
                    "visible_text": plan.initial.expected,
                },
                "observations": observations,
                **artifact,
            }
            save(scratch / "receipt.json", receipt)
            if recording:
                (scratch / "demo.mp4").rename(out / "demo.mp4")
            (scratch / "receipt.json").rename(out / "receipt.json")
    except (
        Refused,
        ValueError,
        OSError,
        subprocess.TimeoutExpired,
        KeyboardInterrupt,
    ) as exc:
        (out / "receipt.json").unlink(missing_ok=True)
        (out / "demo.mp4").unlink(missing_ok=True)
        save(
            out / "failure.json",
            {
                "stage": stage,
                "error": str(exc) or type(exc).__name__,
                "notes": getattr(exc, "__notes__", []),
                "observations": observations,
            },
        )
        raise


def terminated(signum: int, _frame: object) -> None:
    raise Refused(f"interrupted by {signal.Signals(signum).name}")


def main() -> int:
    signal.signal(signal.SIGTERM, terminated)
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    for mode in ("rehearse", "record"):
        sub = modes.add_parser(mode)
        sub.add_argument("plan", type=Path)
        sub.add_argument("--chrome", type=Path, required=True)
        sub.add_argument("--out", type=Path, required=True)
        if mode == "record":
            sub.add_argument(
                "--rehearsal",
                type=Path,
                required=True,
                help="passing rehearsal receipt.json",
            )
    args = parser.parse_args()
    try:
        take(
            args.plan,
            args.chrome.resolve(),
            args.out.resolve(),
            getattr(args, "rehearsal", None),
        )
    except KeyboardInterrupt:
        print("walkthrough-video: interrupted", file=sys.stderr)
        return 130
    except (Refused, ValueError, OSError, subprocess.TimeoutExpired) as exc:
        print(f"walkthrough-video: {exc}", file=sys.stderr)
        for note in getattr(exc, "__notes__", []):
            print(note, file=sys.stderr)
        return 1
    print(args.out.resolve() / "receipt.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
