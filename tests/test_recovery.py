"""Deterministic BLE/recovery regression tests; no HA instance or device required."""

import asyncio
from datetime import UTC, datetime, timedelta
import importlib
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch


class FakeUpdateFailed(Exception):
    pass


class FakeCoordinator:
    def __class_getitem__(cls, _item):
        return cls

    def __init__(self, hass, *args, **kwargs):
        self.hass = hass
        self.data = {}
        self.update_interval = kwargs["update_interval"]

    def async_set_updated_data(self, data):
        self.data = data


class FakeEntity:
    def __init__(self, coordinator, _key):
        self.coordinator = coordinator

    @property
    def available(self):
        return True


def load_modules():
    """Stub only the HA boundary so the real coordinator and entities run."""
    mods = {}

    def add(name, **attrs):
        module = ModuleType(name)
        module.__path__ = []
        vars(module).update(attrs)
        mods[name] = module
        return module

    add("homeassistant")
    bt = add("homeassistant.components.bluetooth", async_ble_device_from_address=lambda *_a, **_kw: SimpleNamespace(name="GreenBox"))
    add("homeassistant.components", bluetooth=bt)
    add("homeassistant.components.time", TimeEntity=type("TimeEntity", (), {}))
    add("homeassistant.components.number", NumberEntity=type("NumberEntity", (), {}),
        NumberDeviceClass=SimpleNamespace(DURATION="duration"), NumberMode=SimpleNamespace(BOX="box"))
    add("homeassistant.components.switch", SwitchEntity=type("SwitchEntity", (), {}))
    add("homeassistant.config_entries", ConfigEntry=object)
    add("homeassistant.core", HomeAssistant=object)
    add("homeassistant.const", UnitOfTime=SimpleNamespace(HOURS="h"))
    add("homeassistant.exceptions", HomeAssistantError=RuntimeError)
    add("homeassistant.helpers")
    add("homeassistant.helpers.update_coordinator", DataUpdateCoordinator=FakeCoordinator, UpdateFailed=FakeUpdateFailed)
    add("homeassistant.helpers.entity_platform", AddConfigEntryEntitiesCallback=object)
    clock = add("homeassistant.util.dt", utcnow=lambda: datetime.now(UTC), now=lambda: datetime.now(UTC), as_local=lambda value: value)
    add("homeassistant.util", dt=clock)
    add("bleak_retry_connector", BleakClientWithServiceCache=object, establish_connection=AsyncMock())
    root = Path(__file__).resolve().parents[1] / "custom_components" / "greenbox"
    add("greenbox_under_test", __path__=[str(root)])
    add("greenbox_under_test.entity", GreenBoxEntity=FakeEntity)
    with patch.dict(sys.modules, mods):
        modules = [importlib.import_module(f"greenbox_under_test.{name}") for name in ("coordinator", "protocol", "time", "number", "switch")]
    return modules


coordinator, protocol, time_platform, number_platform, switch_platform = load_modules()

FULL = {"O": 0, "W": 0, "1": 0, "2": 0, "3": 0, "S": 0, "D": 0, "s": 0, "d": 0, "T": 255, "f": 3, "r": 1}


class FakeClient:
    def __init__(self, initial=(), after_write=()):
        self.initial = list(initial)
        self.after_write = list(after_write)
        self.is_connected = True
        self.writes = []
        self.disconnected = False

    def emit(self, registers):
        for reg, value in registers:
            self.callback(None, bytearray(protocol.build_frame(reg, value)))

    async def start_notify(self, _char, callback):
        self.callback = callback
        self.emit(self.initial)

    async def write_gatt_char(self, _char, frame, response):
        self.writes.append(protocol.parse_frame(frame))
        # Notifications from the resumed loop arrive after the write returns,
        # when the coordinator has discarded the pre-write register buffer.
        asyncio.get_running_loop().call_soon(self.emit, self.after_write)

    async def disconnect(self):
        self.is_connected = False
        self.disconnected = True


class RecoveryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.box = coordinator.GreenBoxCoordinator(None, None, "test-address")
        self.timeout = patch.object(coordinator, "READ_TIMEOUT", 0.01)
        self.delay = patch.object(coordinator, "READ_RETRY_DELAY", 0)
        self.timeout.start()
        self.delay.start()
        self.addCleanup(self.timeout.stop)
        self.addCleanup(self.delay.stop)

    async def run_with(self, clients):
        connect = AsyncMock(side_effect=clients)
        with patch.object(coordinator, "establish_connection", connect):
            data = await self.box._async_update_data()
        return data, connect.await_count

    async def test_real_o3_partial_then_wake(self):
        first = FakeClient([("2", 0), ("3", 0), ("O", 3)])
        second = FakeClient([("f", 3), ("r", 1)], FULL.items())
        data, count = await self.run_with([first, second])
        self.assertEqual(count, 2)
        self.assertEqual(data, FULL)
        self.assertEqual(first.writes, [])
        self.assertEqual(second.writes, [("O", 0)])
        self.assertIsNotNone(self.box.last_wake)
        self.assertTrue(first.disconnected and second.disconnected)

    async def test_observed_f_r_partial_with_repeat_then_wake(self):
        first = FakeClient([("f", 3), ("r", 1), ("f", 3)])
        second = FakeClient([("D", 0), ("W", 0), ("d", 0)], FULL.items())
        data, count = await self.run_with([first, second])
        self.assertEqual((data, count), (FULL, 2))
        self.assertEqual(first.writes, [])
        self.assertEqual(second.writes, [("O", 0)])

    async def test_lossy_running_loop_retries_without_switching_light_off(self):
        first = FakeClient([("1", 80), ("1", 80), ("2", 20)])
        live = FULL | {"O": 1, "1": 80, "2": 20, "3": 20}
        second = FakeClient(live.items())
        data, count = await self.run_with([first, second])
        self.assertEqual((data, count), (live, 2))
        self.assertEqual(first.writes + second.writes, [])
        self.assertIsNone(self.box.last_wake)

    async def test_pre_wake_values_cannot_complete_post_wake_read(self):
        first = FakeClient([("W", 100), ("1", 99), ("2", 99), ("3", 99)], [("O", 0)])
        second = FakeClient(FULL.items())
        data, count = await self.run_with([first, second])
        self.assertEqual((data, count), (FULL, 2))
        self.assertEqual(first.writes, [("O", 0)])
        self.assertEqual(second.writes, [])

    async def test_retries_bounded_and_only_one_wake_per_update(self):
        clients = [FakeClient([("W", 0)], [("O", 0)]), FakeClient([("f", 3)]), FakeClient([("r", 1)])]
        connect = AsyncMock(side_effect=clients)
        with patch.object(coordinator, "establish_connection", connect):
            with self.assertRaisesRegex(FakeUpdateFailed, "Incomplete data"):
                await self.box._async_update_data()
        self.assertEqual(connect.await_count, coordinator.MAX_READ_ATTEMPTS)
        self.assertEqual([client.writes for client in clients], [[("O", 0)], [], []])
        self.assertTrue(all(client.disconnected for client in clients))

    async def test_explicit_light_on_never_retried_or_overwritten_by_wake(self):
        client = FakeClient([], [("f", 3), ("r", 1)])
        connect = AsyncMock(return_value=client)
        with patch.object(coordinator, "establish_connection", connect):
            with self.assertRaises(coordinator.IncompleteData):
                await self.box.async_write({"O": 1})
        self.assertEqual(connect.await_count, 1)
        self.assertEqual(client.writes, [("O", 1)])
        self.assertIsNone(self.box.last_wake)

    async def test_no_device_does_not_repeat_connection_attempt(self):
        connect = AsyncMock()
        with patch.object(coordinator.bluetooth, "async_ble_device_from_address", return_value=None), patch.object(coordinator, "establish_connection", connect):
            with self.assertRaisesRegex(FakeUpdateFailed, "not in Bluetooth range"):
                await self.box._async_update_data()
        connect.assert_not_awaited()

    async def test_complete_read_with_missing_schedule_is_usable(self):
        core = {reg: FULL[reg] for reg in coordinator.REQUIRED}
        client = FakeClient(core.items())
        data, count = await self.run_with([client])
        self.assertEqual((data, count), (core, 1))
        self.assertEqual(client.writes, [])

    def test_normal_poll_interval(self):
        self.assertEqual(self.box.update_interval, timedelta(minutes=1))


class OptionalRegisterTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.box = SimpleNamespace(data={}, async_write=AsyncMock())

    def test_missing_time_is_unavailable_not_keyerror(self):
        sensor = time_platform.GreenBoxStartTime(self.box, "weekday_start", "S")
        self.assertFalse(sensor.available)
        self.assertIsNone(sensor.native_value)
        self.box.data = {"S": 700}
        self.assertTrue(sensor.available)
        self.assertEqual(sensor.native_value.hour, 7)

    def test_missing_duration_distinct_from_disabled_schedule(self):
        sensor = number_platform.GreenBoxDuration(self.box, "weekend_hours", "d")
        self.assertFalse(sensor.available)
        self.assertIsNone(sensor.native_value)
        self.box.data = {"d": 0}
        self.assertTrue(sensor.available)
        self.assertIsNone(sensor.native_value)

    async def test_missing_weekend_register_and_no_guessed_weekday_duration(self):
        sensor = switch_platform.GreenBoxWeekendSchedule(self.box, "weekend_schedule")
        self.assertFalse(sensor.available)
        self.assertIsNone(sensor.is_on)
        self.box.data = {"d": 0}
        self.assertTrue(sensor.available)
        self.assertFalse(sensor.is_on)
        with self.assertRaisesRegex(RuntimeError, "weekday schedule is not available"):
            await sensor.async_turn_on()
        self.box.async_write.assert_not_awaited()
        self.box.data["D"] = 16
        await sensor.async_turn_on()
        self.box.async_write.assert_awaited_once_with({"d": 16})


if __name__ == "__main__":
    unittest.main()
