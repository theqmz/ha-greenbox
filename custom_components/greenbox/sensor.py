"""Diagnostic sensors: raw values of registers we have not decoded yet, and the last restart after a power cut."""

from __future__ import annotations

from datetime import datetime

from homeassistant.components.sensor import RestoreSensor, SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import GreenBoxConfigEntry
from .entity import GreenBoxEntity
from .protocol import UNKNOWN_REGISTERS


async def async_setup_entry(
    hass: HomeAssistant, entry: GreenBoxConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(GreenBoxRawSensor(coordinator, reg) for reg in UNKNOWN_REGISTERS)
    async_add_entities([GreenBoxRestartSensor(coordinator)])


class GreenBoxRawSensor(GreenBoxEntity, SensorEntity):
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator, register: str) -> None:
        # Lower- and upper-case registers differ ("S" vs "s"), so keep both apart in the id.
        key = f"reg_{register}" if register.isupper() else f"reg_{register}_lc"
        super().__init__(coordinator, key)
        self._register = register
        self._attr_name = f"Register {register}"

    @property
    def native_value(self) -> int | None:
        return self.coordinator.data.get(self._register)


class GreenBoxRestartSensor(GreenBoxEntity, RestoreSensor):
    """When the box was last found without its notification loop (after a power cut) and woken up.

    At that moment the integration writes O=0, so the light reports "off". Automations can
    compare this time with a light change to tell a restart from someone switching it off.
    """

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_translation_key = "restart_detected"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "restart_detected")
        self._restored: datetime | None = None

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (last := await self.async_get_last_sensor_data()) is not None and isinstance(last.native_value, datetime):
            self._restored = last.native_value

    @property
    def native_value(self) -> datetime | None:
        return self.coordinator.last_wake or self._restored
