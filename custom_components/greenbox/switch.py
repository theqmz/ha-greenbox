"""Separate weekend schedule on/off (the box treats weekend duration 0 as off)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import GreenBoxConfigEntry
from .entity import GreenBoxEntity
from .protocol import MIN_HOURS, REG_WEEKDAY_HOURS, REG_WEEKEND_HOURS


async def async_setup_entry(
    hass: HomeAssistant, entry: GreenBoxConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities([GreenBoxWeekendSchedule(entry.runtime_data, "weekend_schedule")])


class GreenBoxWeekendSchedule(GreenBoxEntity, SwitchEntity):
    _attr_translation_key = "weekend_schedule"

    @property
    def available(self) -> bool:
        return super().available and REG_WEEKEND_HOURS in (self.coordinator.data or {})

    @property
    def is_on(self) -> bool | None:
        hours = (self.coordinator.data or {}).get(REG_WEEKEND_HOURS)
        return hours > 0 if hours is not None else None

    async def async_turn_on(self, **kwargs: Any) -> None:
        weekday_hours = (self.coordinator.data or {}).get(REG_WEEKDAY_HOURS)
        if weekday_hours is None:
            raise HomeAssistantError("GreenBox weekday schedule is not available yet; try again after the next update")
        hours = max(MIN_HOURS, weekday_hours)
        await self.coordinator.async_write({REG_WEEKEND_HOURS: hours})

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_write({REG_WEEKEND_HOURS: 0})
