from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Iterator
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import pytest

RUNNER = Path(__file__).resolve().parents[1] / "scripts/walkthrough_video.py"
HTML = """<!doctype html><meta charset=utf-8><title>Preview fixture</title>
<main style="margin:4em;font:24px system-ui">
<h1>Preview fixture</h1><label for=name>Report name</label> <input id=name>
<button id=preview>Preview</button><p id=status role=status style="pointer-events:none">No preview yet</p></main>
<script>
document.querySelector('#preview').onclick = () => setTimeout(() => {
  document.querySelector('#status').textContent =
    'Ready: ' + document.querySelector('#name').value;
}, 160);
</script>"""


def script(*args: str | Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        (sys.executable, str(RUNNER), *(str(arg) for arg in args)),
        capture_output=True,
        text=True,
        timeout=35,
        check=False,
    )


def plan(
    path: Path,
    url: str,
    *,
    expected: str = "Ready: --sample",
    locator: str = "#preview",
) -> Path:
    path.write_text(
        json.dumps(
            {
                "url": url,
                "fixture": "preview-reset-on-load",
                "revision": "synthetic-fixture",
                "initial": {"selector": "#status", "text": "No preview yet"},
                "beats": [
                    {
                        "caption": "The named preview is ready.",
                        "hold_ms": 1700,
                        "actions": [
                            {"type": "fill", "selector": "#name", "text": "--sample"},
                            {"type": "click", "selector": locator},
                        ],
                        "expect": {"selector": "#status", "text": expected},
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    return path


@pytest.mark.parametrize(
    "url",
    [
        "https://example.invalid/",
        "file:///tmp/review.html",
        "http://localhost:4173/",
        "http://127.0.0.1@192.0.2.5/",
        "http://user:pass@127.0.0.1:4173/",
    ],
)
def test_rejects_out_of_scope_target_before_creating_output(
    tmp_path: Path, url: str
) -> None:
    result = script(
        "rehearse",
        plan(tmp_path / "shots.json", url),
        "--chrome",
        sys.executable,
        "--out",
        tmp_path / "take",
    )
    assert result.returncode != 0
    assert "HTTP URL on 127.0.0.1, without credentials" in result.stderr
    assert not (tmp_path / "take").exists()


def test_record_refuses_stale_rehearsal_before_creating_output(tmp_path: Path) -> None:
    shots = plan(tmp_path / "shots.json", "http://127.0.0.1:4173/")
    receipt = tmp_path / "receipt.json"
    receipt.write_text(
        json.dumps(
            {
                "status": "rehearsed",
                "plan_sha256": hashlib.sha256(shots.read_bytes()).hexdigest(),
            }
        )
    )
    plan(shots, "http://127.0.0.1:4173/", expected="Ready: available")
    result = script(
        "record",
        shots,
        "--rehearsal",
        receipt,
        "--chrome",
        sys.executable,
        "--out",
        tmp_path / "take",
    )
    assert result.returncode != 0
    assert "exact shot-list bytes" in result.stderr
    assert not (tmp_path / "take").exists()


@pytest.fixture
def chrome() -> Path:
    value = os.environ.get("WALKTHROUGH_VIDEO_CHROME")
    if not value:
        pytest.skip(
            "set WALKTHROUGH_VIDEO_CHROME to exercise the actual browser/FFmpeg pipeline"
        )
    return Path(value)


@pytest.fixture
def fixture_site(tmp_path: Path) -> Iterator[tuple[str, Path]]:
    page = tmp_path / "index.html"
    page.write_text(HTML, encoding="utf-8")
    with ThreadingHTTPServer(
        ("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=str(tmp_path))
    ) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/", page
        finally:
            server.shutdown()
            worker.join()


def rehearse(tmp_path: Path, chrome: Path, url: str) -> tuple[Path, Path]:
    shots = plan(tmp_path / "shots.json", url)
    rehearsal = tmp_path / "rehearsal"
    result = script("rehearse", shots, "--chrome", chrome, "--out", rehearsal)
    assert result.returncode == 0, result.stderr
    assert not (rehearsal / "demo.mp4").exists()
    return shots, rehearsal / "receipt.json"


def test_fresh_takes_show_the_same_proven_result(
    tmp_path: Path, chrome: Path, fixture_site: tuple[str, Path]
) -> None:
    shots, receipt = rehearse(tmp_path, chrome, fixture_site[0])
    results = []
    for name in ("take-a", "take-b"):
        out = tmp_path / name
        result = script(
            "record", shots, "--rehearsal", receipt, "--chrome", chrome, "--out", out
        )
        assert result.returncode == 0, result.stderr
        proof = json.loads((out / "receipt.json").read_text())
        results.append(
            (proof["initial"]["visible_text"], proof["observations"][0]["visible_text"])
        )
        assert (
            proof["sha256"]["demo.mp4"]
            == hashlib.sha256((out / "demo.mp4").read_bytes()).hexdigest()
        )
        ffmpeg = shutil.which("ffmpeg")
        assert ffmpeg is not None
        captions = subprocess.check_output(
            (
                ffmpeg,
                "-v",
                "error",
                "-i",
                str(out / "demo.mp4"),
                "-map",
                "0:s:0",
                "-f",
                "srt",
                "-",
            ),
            text=True,
            timeout=10,
        )
        assert "The named preview is ready." in captions
    assert results == [("No preview yet", "Ready: --sample")] * 2


@pytest.mark.parametrize(
    ("old", "new", "reason"),
    [
        ("id=preview", "id=missing", "action 2"),
        ("'Ready: '", "'Failed: '", "verify result"),
    ],
)
def test_record_cannot_export_failed_or_misleading_take(
    tmp_path: Path,
    chrome: Path,
    fixture_site: tuple[str, Path],
    old: str,
    new: str,
    reason: str,
) -> None:
    url, page = fixture_site
    shots, receipt = rehearse(tmp_path, chrome, url)
    page.write_text(HTML.replace(old, new), encoding="utf-8")
    out = tmp_path / "rejected"
    result = script(
        "record", shots, "--rehearsal", receipt, "--chrome", chrome, "--out", out
    )
    assert result.returncode != 0
    failure = json.loads((out / "failure.json").read_text())
    assert reason in failure["stage"]
    assert not (out / "demo.mp4").exists()
    assert not (out / "receipt.json").exists()


def test_rehearsal_rejects_an_already_visible_payoff(
    tmp_path: Path, chrome: Path, fixture_site: tuple[str, Path]
) -> None:
    url, page = fixture_site
    page.write_text(
        HTML.replace("</main>", "<p id=old>Ready: --sample</p></main>"),
        encoding="utf-8",
    )
    shots = plan(tmp_path / "shots.json", url)
    shots.write_text(
        shots.read_text().replace(
            '"selector": "#status", "text": "Ready: --sample"',
            '"selector": "#old", "text": "Ready: --sample"',
        )
    )
    out = tmp_path / "already-present"
    result = script("rehearse", shots, "--chrome", chrome, "--out", out)
    assert result.returncode != 0
    assert "result already visible before the beat" in result.stderr
    assert not (out / "receipt.json").exists()


def test_record_rejects_a_result_that_disappears_during_the_hold(
    tmp_path: Path, chrome: Path, fixture_site: tuple[str, Path]
) -> None:
    url, page = fixture_site
    shots, receipt = rehearse(tmp_path, chrome, url)
    page.write_text(
        HTML.replace(
            "}, 160);",
            """  const status = document.querySelector('#status');
  const ready = status.textContent;
  setTimeout(() => { status.textContent = 'Working again'; }, 500);
  setTimeout(() => { status.textContent = ready; }, 1400);
}, 160);""",
        ),
        encoding="utf-8",
    )
    out = tmp_path / "flickering"
    result = script(
        "record", shots, "--rehearsal", receipt, "--chrome", chrome, "--out", out
    )
    assert result.returncode != 0
    assert "result disappeared during the reading hold" in result.stderr
    assert not (out / "demo.mp4").exists()
    assert not (out / "receipt.json").exists()
