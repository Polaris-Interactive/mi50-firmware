import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from lab import telemetry


class TelemetryTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(telemetry, "_DRM", root))
        self.device = root / "card3/device"
        self.hw = self.device / "hwmon/hwmon8"
        self.hw.mkdir(parents=True)
        (self.hw / "name").write_text("amdgpu\n")
        self.output = root / "run/gpu.jsonl"

    def start_monitor(self):
        monitor = telemetry.Monitor(3, self.output)
        monitor.start()
        self.addCleanup(monitor.stop)
        return monitor

    def rows(self):
        return [json.loads(line) for line in self.output.read_text().splitlines()]

    def test_inventory(self):
        (self.device / "uevent").write_text(
            "DRIVER=amdgpu\nPCI_SLOT_NAME=0000:03:00.0\n"
        )
        (self.device / "vendor").write_text("0x1002\n")
        (self.device / "mem_info_vram_total").write_text(str(32 << 30))
        (self.hw / "power1_cap").write_text("150000000")
        info = json.loads(json.dumps(telemetry.device_info(3)))
        self.assertEqual(info["pci_slot"], "0000:03:00.0")
        self.assertEqual(info["driver"], "amdgpu")
        self.assertEqual(info["vendor"], "0x1002")
        self.assertEqual(info["vram_total_bytes"], 32 << 30)
        self.assertEqual(info["power_cap_w"], 150)
        self.assertIsNone(telemetry.device_info(4)["hwmon"])

    def test_sensors_and_peaks(self):
        other = self.hw.parent / "hwmon0"
        other.mkdir()
        (other / "name").write_text("other")
        (self.device / "gpu_busy_percent").write_text("93")
        (self.device / "mem_busy_percent").write_text("0")
        (self.device / "mem_info_vram_used").write_text(str(9 << 30))
        (self.hw / "temp2_label").write_text("mem")
        (self.hw / "temp2_input").write_text("44000")
        (self.hw / "temp3_label").write_text("Junction\n")
        (self.hw / "temp3_input").write_text("70250")
        (self.hw / "power1_input").write_text("120000000")
        (self.hw / "power1_average").write_text("80000000")
        (self.hw / "freq1_input").write_text("1200500000")
        (self.device / "pp_dpm_mclk").write_text("0: 100MHz\n1: 950Mhz *\n")
        monitor = self.start_monitor()
        (self.hw / "power1_input").write_text("unavailable")
        (self.hw / "temp3_input").write_text("81500")
        (self.device / "mem_info_vram_used").write_text("0")
        monitor.stop()
        rows = self.rows()
        first = rows[0]
        self.assertEqual(first["gpu_busy_pct"], 93)
        self.assertEqual(first["mem_busy_pct"], 0)
        self.assertEqual(first["junction_c"], 70.25)
        self.assertEqual(first["sclk_mhz"], 1200.5)
        self.assertEqual(first["mclk_mhz"], 950)
        self.assertEqual(first["power_w"], 120)
        self.assertEqual(rows[-1]["power_source"], "power1_average")
        self.assertEqual(rows[-1]["power_w"], 80)
        stats = monitor.summary()
        self.assertEqual(stats["peak_junction_c"], 81.5)
        self.assertEqual(stats["peak_vram_bytes"], 9 << 30)
        expected = sum(
            (b["elapsed_s"] - a["elapsed_s"]) * (a["power_w"] + b["power_w"]) / 2
            for a, b in zip(rows, rows[1:])
        )
        self.assertAlmostEqual(stats["energy_j"], expected)
        self.assertEqual(rows[-1]["energy_j"], stats["energy_j"])

    def test_missing_sensors(self):
        (self.hw / "temp2_label").write_text("edge")
        (self.hw / "temp2_input").write_text("60000")
        (self.device / "pp_dpm_sclk").write_text("0: 500MHz\n")
        monitor = self.start_monitor()
        monitor.stop()
        for row in self.rows():
            for key in (
                "gpu_busy_pct",
                "mem_busy_pct",
                "vram_bytes",
                "junction_c",
                "power_w",
                "sclk_mhz",
                "mclk_mhz",
                "energy_j",
            ):
                self.assertIsNone(row[key])
        for key in ("energy_j", "peak_junction_c", "peak_vram_bytes"):
            self.assertIsNone(monitor.summary()[key])

    def test_periodic_sampling_and_power_gap(self):
        (self.hw / "temp2_input").write_text("69000")
        monitor = telemetry.Monitor(3, self.output)
        readings = monitor._readings
        powers = iter([0, 100, None, 200])

        def sample():
            return {**readings(), "power_w": next(powers, 200)}

        with patch.object(monitor, "_readings", sample):
            monitor.start()
            try:
                deadline = time.monotonic() + 3
                while monitor.summary()["samples"] < 3 and time.monotonic() < deadline:
                    time.sleep(0.01)
            finally:
                monitor.stop()
        rows = self.rows()
        self.assertGreaterEqual(len(rows), 4)
        self.assertEqual(rows[0]["junction_c"], 69)
        dt = rows[1]["elapsed_s"] - rows[0]["elapsed_s"]
        self.assertAlmostEqual(dt, 0.25, delta=0.15)
        self.assertAlmostEqual(rows[3]["energy_j"], 50 * dt)
        self.assertEqual(monitor.summary()["samples"], len(rows))
