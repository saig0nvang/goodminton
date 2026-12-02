"""Điều khiển app thật trên emulator qua accessibility CLI (`.local-tools/android`).

Vì sao có module này: request đặt sân (POST /customer-utility/booking) đòi hỏi token
reCAPTCHA Enterprise / Firebase App Check mà chỉ BẢN APP THẬT (được chứng thực) sinh ra
được; POST headless của tool thiếu nó nên server trả code=1321 "thao tác bất thường"
(xem docs/api_notes.md mục 4). Giải pháp: tới giờ mở (08:30) thì tự TAP trên chính app
thật để nó tự gửi request — luôn kèm đủ attestation, không bao giờ dính 1321.

`UiDriver` bọc 3 lệnh con của CLI: `input tap`, `input text`, `layout`. Mọi lệnh chạy qua
subprocess có timeout; `layout` trả danh sách phẳng các node (text/desc/class/center/
clickable) để logic đặt sân khớp theo text tiếng Việt hiển thị trên màn hình.
"""
from __future__ import annotations

import asyncio
import json
import shlex
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CLI = ROOT / ".local-tools" / "android"
DEFAULT_ADB = ROOT / ".local-tools" / "platform-tools" / "adb"
DEFAULT_DEVICE = "emulator-5554"
PACKAGE = "com.vinhomes.resident"


@dataclass
class Node:
    text: str
    desc: str
    cls: str
    center: tuple[int, int] | None
    clickable: bool

    @property
    def label(self) -> str:
        return (self.text or self.desc or "").strip()


class UiError(RuntimeError):
    pass


class UiDriver:
    """Bọc CLI accessibility. Tất cả method là async (subprocess không chặn event loop)."""

    def __init__(
        self,
        device: str = DEFAULT_DEVICE,
        cli: str | Path = DEFAULT_CLI,
        adb: str | Path = DEFAULT_ADB,
        *,
        default_timeout: float = 40.0,
    ):
        self.device = device
        self.cli = str(cli)
        self.adb = str(adb)
        self.default_timeout = default_timeout

    async def _run(self, args: list[str], timeout: float) -> tuple[int, str, str]:
        proc = await asyncio.create_subprocess_exec(
            *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            out, err = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        except asyncio.TimeoutError as exc:
            proc.kill()
            await proc.wait()
            raise UiError(f"lệnh quá hạn {timeout}s: {shlex.join(args)}") from exc
        return proc.returncode or 0, out.decode("utf-8", "replace"), err.decode("utf-8", "replace")

    # ---- thao tác ----
    async def tap(self, selector: str, *, wait_ms: int = 6000, timeout: float | None = None) -> bool:
        """Tap node khớp `selector` (cú pháp CLI: 'desc=...,class=...'). Trả True nếu tap được."""
        rc, out, err = await self._run(
            [self.cli, "input", "tap", "--device", self.device, "--wait", str(wait_ms), selector],
            timeout or self.default_timeout,
        )
        return rc == 0 and "Tapped element" in out

    async def tap_text(self, text: str, *, wait_ms: int = 6000) -> bool:
        return await self.tap(f"text={text}", wait_ms=wait_ms)

    async def tap_desc(self, desc: str, *, wait_ms: int = 6000) -> bool:
        return await self.tap(f"desc={desc}", wait_ms=wait_ms)

    async def tap_label(self, label: str, *, wait_ms: int = 4000) -> bool:
        """Tap theo nhãn hiển thị, tự chọn đúng trường. App Flutter đưa nhãn vào
        content-desc (không phải text), nên đọc layout rồi tap bằng trường thật sự chứa
        nhãn — tránh miss và tránh chờ kép."""
        label_low = label.lower()
        nodes = await self.layout()
        if any(label_low in (n.desc or "").lower() for n in nodes):
            return await self.tap(f"desc={label}", wait_ms=wait_ms)
        if any(label_low in (n.text or "").lower() for n in nodes):
            return await self.tap(f"text={label}", wait_ms=wait_ms)
        return False

    async def type_text(self, selector: str, value: str, *, wait_ms: int = 6000) -> bool:
        rc, out, _ = await self._run(
            [self.cli, "input", "text", "--device", self.device, "--wait", str(wait_ms), selector, value],
            self.default_timeout,
        )
        return rc == 0

    async def key(self, keycode: str) -> bool:
        rc, _, _ = await self._run(
            [self.cli, "input", "key", "--device", self.device, keycode], 20.0
        )
        return rc == 0

    # ---- đọc màn hình ----
    async def layout(self, *, no_idle: bool = True, timeout: float | None = None) -> list[Node]:
        args = [self.cli, "layout", "--device", self.device, "--flat"]
        if no_idle:
            args.append("--no-idle")
        rc, out, err = await self._run(args, timeout or 60.0)
        if rc != 0:
            raise UiError(f"layout lỗi (rc={rc}): {err.strip()[:200]}")
        start = out.find("[")
        if start < 0:
            start = out.find("{")
        if start < 0:
            raise UiError(f"layout không trả JSON: {out.strip()[:200]}")
        try:
            data = json.loads(out[start:])
        except json.JSONDecodeError as exc:
            raise UiError(f"layout JSON hỏng: {exc}") from exc
        return _flatten(data)

    async def visible_texts(self, *, no_idle: bool = True) -> list[str]:
        return [n.label for n in await self.layout(no_idle=no_idle) if n.label]

    async def has_text(self, needle: str, *, no_idle: bool = True) -> bool:
        low = needle.lower()
        return any(low in t.lower() for t in await self.visible_texts(no_idle=no_idle))

    # ---- vòng đời app ----
    async def launch_app(self) -> None:
        await self._run([self.adb, "-s", self.device, "shell", "monkey", "-p", PACKAGE,
                         "-c", "android.intent.category.LAUNCHER", "1"], 20.0)

    async def current_package(self) -> str:
        _, out, _ = await self._run(
            [self.adb, "-s", self.device, "shell",
             "dumpsys activity activities | grep -m1 mResumedActivity || true"], 15.0)
        return out.strip()

    async def app_foreground(self) -> bool:
        return PACKAGE in await self.current_package()


def _parse_center(s: object) -> tuple[int, int] | None:
    if not isinstance(s, str):
        return None
    try:
        a, b = s.strip().lstrip("[").rstrip("]").split(",")
        return int(a), int(b)
    except Exception:  # noqa: BLE001
        return None


def _flatten(data: object) -> list[Node]:
    """Duyệt cây layout (list cửa sổ, mỗi node có 'content') -> danh sách Node phẳng, chỉ
    lấy các cửa sổ APPLICATION (bỏ status/navigation bar của hệ thống)."""
    out: list[Node] = []

    def walk(node: object) -> None:
        for e in node if isinstance(node, list) else [node]:
            if not isinstance(e, dict):
                continue
            ix = e.get("interactions") or []
            out.append(Node(
                text=str(e.get("text") or ""),
                desc=str(e.get("content-desc") or ""),
                cls=str(e.get("class") or ""),
                center=_parse_center(e.get("center")),
                clickable="CLICKABLE" in ix,
            ))
            if e.get("content"):
                walk(e["content"])

    windows = data if isinstance(data, list) else [data]
    app_windows = [w for w in windows if isinstance(w, dict) and w.get("type") == "APPLICATION"]
    for w in (app_windows or [w for w in windows if isinstance(w, dict)]):
        walk(w.get("content", []))
    return out
