"""Read-only AMDGPU profiling. Missing readings are JSON null."""

import json
import re
import threading
import time
from pathlib import Path

_DRM = Path("/sys/class/drm")
_INTERVAL = 0.25


def _read(path: Path) -> str | None:
    try:
        return path.read_text().strip() or None
    except (OSError, UnicodeError):
        return None


def _integer(path: Path) -> int | None:
    try:
        return int(_read(path) or "")
    except ValueError:
        return None


def _hwmon(device: Path) -> Path | None:
    candidates = sorted((device / "hwmon").glob("hwmon*"))
    for path in candidates:
        if _read(path / "name") == "amdgpu":
            return path
    return next((p for p in candidates if _read(p / "name") is None), None)


def _junction(hw: Path | None) -> Path | None:
    if hw is None:
        return None
    for label in hw.glob("temp*_label"):
        if (_read(label) or "").lower() in {"junction", "hotspot", "hot spot"}:
            return label.with_name(label.name.replace("_label", "_input"))
    if _read(hw / "temp2_label") is None:
        return hw / "temp2_input"
    return None


def device_info(card: int) -> dict:
    """Return card identity, memory capacity, PCIe link and power cap."""
    device = _DRM / f"card{card}" / "device"
    hw = _hwmon(device)
    uevent = dict(
        line.split("=", 1)
        for line in (_read(device / "uevent") or "").splitlines()
        if "=" in line
    )
    slot = device.resolve().name
    cap = _integer(hw / "power1_cap") if hw else None
    driver = uevent.get("DRIVER")
    try:
        build_id = (
            (Path("/sys/module") / (driver or "") / "notes/.note.gnu.build-id")
            .read_bytes()
            .hex()
        )
    except OSError:
        build_id = None
    return {
        "driver_build_id": build_id,
        "card": card,
        "pci_slot": uevent.get("PCI_SLOT_NAME") or (slot if ":" in slot else None),
        "driver": uevent.get("DRIVER"),
        "vram_total_bytes": _integer(device / "mem_info_vram_total"),
        "power_cap_w": cap / 1e6 if cap is not None else None,
        "hwmon": str(hw) if hw else None,
        **{
            name: _read(device / name)
            for name in (
                "vendor",
                "device",
                "revision",
                "subsystem_vendor",
                "subsystem_device",
                "product_name",
                "product_number",
                "unique_id",
                "vbios_version",
                "current_link_speed",
                "current_link_width",
                "max_link_speed",
                "max_link_width",
            )
        },
    }


def _clock(hw: Path | None, index: int, dpm: Path) -> float | None:
    hz = _integer(hw / f"freq{index}_input") if hw else None
    if hz is not None:
        return hz / 1e6
    for line in (_read(dpm) or "").splitlines():
        if "*" in line:
            match = re.search(r"(\d+(?:\.\d+)?)\s*MHz", line, re.I)
            if match:
                return float(match[1])
    return None


class Monitor:
    """Sample at start, every 250 ms, and at stop to cover short runs."""

    def __init__(self, card: int, output: Path):
        self.output = output
        self._device = _DRM / f"card{card}" / "device"
        self._hw = _hwmon(self._device)
        self._temp = _junction(self._hw)
        self._stop = threading.Event()
        self._thread = None
        self._error = None
        self._stats = dict(
            samples=0,
            energy_j=None,
            energy_coverage_s=0.0,
            peak_junction_c=None,
            peak_vram_bytes=None,
        )

    def _readings(self) -> dict:
        power = source = None
        if self._hw:
            for name in ("power1_input", "power1_average"):
                value = _integer(self._hw / name)
                if value is not None:
                    power, source = value / 1e6, name
                    break
        temp = _integer(self._temp) if self._temp else None
        return {
            "gpu_busy_pct": _integer(self._device / "gpu_busy_percent"),
            "mem_busy_pct": _integer(self._device / "mem_busy_percent"),
            "vram_bytes": _integer(self._device / "mem_info_vram_used"),
            "junction_c": temp / 1000 if temp is not None else None,
            "power_w": power,
            "power_source": source,
            "sclk_mhz": _clock(self._hw, 1, self._device / "pp_dpm_sclk"),
            "mclk_mhz": _clock(self._hw, 2, self._device / "pp_dpm_mclk"),
        }

    def _sample(self, stream):
        now = time.monotonic()
        row = dict(time_s=time.time(), elapsed_s=now - self._start, **self._readings())
        stats = self.summary()
        stats["samples"] += 1
        for key in ("junction_c", "vram_bytes"):
            peak = "peak_" + key
            if row[key] is not None and (stats[peak] is None or row[key] > stats[peak]):
                stats[peak] = row[key]

        # Integrate only intervals with two valid endpoints, including zero watts.
        power = row["power_w"]
        if self._last_power is not None and power is not None:
            dt = now - self._last_time
            stats["energy_coverage_s"] += dt
            stats["energy_j"] = (stats["energy_j"] or 0) + dt * (
                self._last_power + power
            ) / 2
        self._last_power, self._last_time = power, now
        row["energy_j"] = stats["energy_j"]
        stream.write(json.dumps(row, allow_nan=False) + "\n")
        stream.flush()
        self._stats = stats

    def _run(self, stream):
        try:
            with stream:
                deadline = self._start + _INTERVAL
                while not self._stop.wait(max(0, deadline - time.monotonic())):
                    self._sample(stream)
                    deadline += _INTERVAL
                    if deadline <= time.monotonic():
                        deadline = time.monotonic() + _INTERVAL
                self._sample(stream)
        except Exception as exc:
            self._error = exc

    def start(self) -> None:
        if self._thread is not None:
            raise RuntimeError("Monitor already started")
        self.output.parent.mkdir(parents=True, exist_ok=True)
        stream = self.output.open("w", encoding="utf-8")
        try:
            self._start = time.monotonic()
            self._last_power = None
            self._sample(stream)
            self._thread = threading.Thread(
                target=self._run, args=(stream,), daemon=True
            )
            self._thread.start()
        except BaseException:
            stream.close()
            raise

    def stop(self) -> None:
        if self._thread is not None:
            self._stop.set()
            self._thread.join()
            if self._error is not None:
                raise self._error

    def summary(self) -> dict:
        """Energy is null until at least one interval has valid power readings."""
        return self._stats.copy()
