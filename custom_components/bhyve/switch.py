"""Support for Orbit BHyve switch (toggle zone)."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import voluptuous as vol
from homeassistant.components.switch import (
    SwitchEntity,
    SwitchEntityDescription,
)
from homeassistant.components.switch.const import DOMAIN as SWITCH_DOMAIN
from homeassistant.const import ATTR_ENTITY_ID, EntityCategory
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from . import BHyveCoordinatorEntity, async_run_each, bhyve_command
from .const import (
    DEVICE_SPRINKLER,
    DOMAIN,
    EVENT_CHANGE_MODE,
)
from .pybhyve.typings import BHyveTimerProgram
from .util import (
    orbit_date_timestamp,
    orbit_time_to_local_time,
    orbit_timestamp_date,
    orbit_timestamp_now,
    rain_delay_active,
)

if TYPE_CHECKING:
    from datetime import date, tzinfo

    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant, ServiceCall
    from homeassistant.helpers.entity_platform import AddEntitiesCallback

    from .coordinator import BHyveDataUpdateCoordinator
    from .pybhyve.typings import BHyveDevice

_LOGGER = logging.getLogger(__name__)

# Rain Delay Attributes
ATTR_CAUSE = "cause"
ATTR_DELAY = "delay"
ATTR_WEATHER_TYPE = "weather_type"
ATTR_STARTED_AT = "started_at"

# Keys accepted by the B-hyve API for program updates
PROGRAM_UPDATE_KEYS = {
    "budget",
    "device_id",
    "enabled",
    "frequency",
    "id",
    "name",
    "program",
    "program_start_date",
    "run_times",
    "start_times",
}

PROGRAM_UNIQUE_ID_PREFIX = "bhyve:program:"

# Service constants
SERVICE_UPDATE_PROGRAM = "update_program"
ATTR_START_TIMES = "start_times"
ATTR_FREQUENCY = "frequency"
ATTR_BUDGET = "budget"
ATTR_PROGRAM_START_DATE = "program_start_date"

BUDGET_MIN = 0
BUDGET_MAX = 200

_TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def _validate_time_string(value: Any) -> str:
    """Validate an HH:MM time string."""
    if not isinstance(value, str) or not _TIME_RE.match(value):
        msg = f"Invalid time '{value}', expected HH:MM"
        raise vol.Invalid(msg)
    return value


FREQUENCY_SCHEMA = vol.Schema(
    {
        vol.Required("type"): cv.string,
        vol.Optional("days"): [vol.All(int, vol.Range(min=0, max=6))],
        vol.Optional("interval"): vol.All(int, vol.Range(min=0)),
        vol.Optional("interval_hours"): vol.All(int, vol.Range(min=0)),
    },
    extra=vol.ALLOW_EXTRA,
)

UPDATE_PROGRAM_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_ENTITY_ID): cv.comp_entity_ids,
        vol.Optional(ATTR_START_TIMES): vol.All(
            cv.ensure_list, [_validate_time_string]
        ),
        vol.Optional(ATTR_FREQUENCY): FREQUENCY_SCHEMA,
        vol.Optional(ATTR_BUDGET): vol.All(
            vol.Coerce(int), vol.Range(min=BUDGET_MIN, max=BUDGET_MAX)
        ),
        vol.Optional(ATTR_PROGRAM_START_DATE): cv.date,
    }
)


@dataclass(frozen=True, kw_only=True)
class BHyveSwitchEntityDescription(SwitchEntityDescription):
    """Describes BHyve switch entity."""

    name: str = ""


def _create_program_switch(
    coordinator: BHyveDataUpdateCoordinator,
    device: BHyveDevice,
    program: BHyveTimerProgram,
) -> BHyveProgramSwitch:
    """Create a program switch entity."""
    return BHyveProgramSwitch(
        coordinator,
        device,
        program,
        BHyveSwitchEntityDescription(
            key="program",
            translation_key="program",
            icon="mdi:bulletin-board",
            entity_category=EntityCategory.CONFIG,
        ),
    )


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up the BHyve switch platform from a config entry."""
    coordinator: BHyveDataUpdateCoordinator = hass.data[DOMAIN][entry.entry_id][
        "coordinator"
    ]
    devices: list[BHyveDevice] = hass.data[DOMAIN][entry.entry_id]["devices"]

    switches = []
    device_by_id = {}

    # Create rain delay switches for sprinkler devices
    for device in devices:
        device_id = device.get("id")
        device_by_id[device_id] = device
        if device.get("type") == DEVICE_SPRINKLER:
            if not device.get("status"):
                _LOGGER.warning(
                    "Unable to configure device %s: the 'status' attribute is missing. "
                    "Has it been paired with the wifi hub?",
                    device.get("name"),
                )
                continue

            switches.append(
                BHyveRainDelaySwitch(
                    coordinator,
                    device,
                    BHyveSwitchEntityDescription(
                        key="rain_delay",
                        translation_key="rain_delay",
                        name="Rain delay",
                        icon="mdi:weather-pouring",
                        entity_category=EntityCategory.CONFIG,
                    ),
                )
            )

            # Smart watering is a device-level toggle (`water_sense_mode`), but
            # it's exposed per-zone as a "smart water program". Keep per-zone
            # entities for backward compatibility; each one reflects and
            # controls the device-level master toggle.
            smart_watering_desc = BHyveSwitchEntityDescription(
                key="smart_watering",
                translation_key="smart_watering",
                icon="mdi:auto-fix",
                entity_category=EntityCategory.CONFIG,
            )
            switches.extend(
                BHyveSmartWateringSwitch(coordinator, device, zone, smart_watering_desc)
                for zone in device.get("zones", [])
                if zone.get("smart_watering_enabled") is not None
            )

    # Create program switches (skip smart programs, handled above)
    for program in coordinator.data.get("programs", {}).values():
        if program.get("is_smart_program"):
            continue
        program_device = device_by_id.get(program.get("device_id"))
        if program_device is not None:
            _LOGGER.info("Creating switch: Program %s", program.get("name"))
            switches.append(
                _create_program_switch(coordinator, program_device, program)
            )

    async_add_entities(switches)

    _remove_deleted_program_switches(hass, entry, coordinator)

    async def async_update_program_service(call: ServiceCall) -> None:
        """Handle the update_program service call."""
        entity_ids = call.data.get(ATTR_ENTITY_ID) or []
        params = {k: v for k, v in call.data.items() if k != ATTR_ENTITY_ID}

        component = hass.data.get(SWITCH_DOMAIN)
        if component is None:
            _LOGGER.warning("Switch component not available, cannot update program")
            return

        entities = []
        for entity_id in entity_ids:
            entity = component.get_entity(entity_id)
            if not isinstance(entity, BHyveProgramSwitch):
                msg = f"Entity {entity_id} is not a BHyve program switch"
                raise ServiceValidationError(msg)
            entities.append(entity)

        await async_run_each(
            entity.async_update_program_config(**params) for entity in entities
        )

    if not hass.services.has_service(DOMAIN, SERVICE_UPDATE_PROGRAM):
        hass.services.async_register(
            DOMAIN,
            SERVICE_UPDATE_PROGRAM,
            async_update_program_service,
            schema=UPDATE_PROGRAM_SCHEMA,
        )

    # Listen for new programs created via WebSocket
    async def async_handle_program_created(event: Any) -> None:
        """Handle creation of new programs."""
        program = event.data.get("program")
        if not program or program.get("is_smart_program"):
            return

        program_device = device_by_id.get(program.get("device_id"))
        if program_device is None:
            _LOGGER.debug(
                "Program %s belongs to unknown device %s",
                program.get("id"),
                program.get("device_id"),
            )
            return

        _LOGGER.info("Creating switch for new program: %s", program.get("name"))
        async_add_entities(
            [_create_program_switch(coordinator, program_device, program)]
        )

    entry.async_on_unload(
        hass.bus.async_listen("bhyve_program_created", async_handle_program_created)
    )

    _listen_for_deleted_programs(hass, entry)


def _remove_deleted_program_switches(
    hass: HomeAssistant,
    entry: ConfigEntry,
    coordinator: BHyveDataUpdateCoordinator,
) -> None:
    """
    Drop switches of programs deleted while Home Assistant was not running.

    Only devices with at least one program in the list are checked. A device
    whose programs are all missing may be a glitch; removing its switches
    would lose the user's entity customisations, so they are kept.
    """
    programs = coordinator.data.get("programs", {})
    reported_devices = {
        device_id
        for program in programs.values()
        if (device_id := program.get("device_id")) is not None
    }
    entity_registry = er.async_get(hass)
    for registry_entry in er.async_entries_for_config_entry(
        entity_registry, entry.entry_id
    ):
        program_id = _program_id_from_unique_id(registry_entry.unique_id)
        if program_id is None or program_id in programs:
            continue
        if _orbit_device_id(hass, registry_entry.device_id) in reported_devices:
            _LOGGER.info("Removing switch for deleted program %s", program_id)
            entity_registry.async_remove(registry_entry.entity_id)


def _orbit_device_id(hass: HomeAssistant, registry_device_id: str | None) -> str | None:
    """Return the B-hyve id of a device registry entry, else None."""
    if registry_device_id is None:
        return None
    device = dr.async_get(hass).async_get(registry_device_id)
    if device is None:
        return None
    return next(
        (orbit_id for domain, orbit_id in device.identifiers if domain == DOMAIN),
        None,
    )


def _listen_for_deleted_programs(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Remove a program's switch when the program is deleted in the B-hyve app."""

    async def async_handle_program_deleted(event: Any) -> None:
        entity_registry = er.async_get(hass)
        entity_id = entity_registry.async_get_entity_id(
            SWITCH_DOMAIN,
            DOMAIN,
            f"{PROGRAM_UNIQUE_ID_PREFIX}{event.data.get('program_id')}",
        )
        if entity_id is None:
            return
        registry_entry = entity_registry.async_get(entity_id)
        if registry_entry is None or registry_entry.config_entry_id != entry.entry_id:
            return
        _LOGGER.info("Removing switch for deleted program: %s", entity_id)
        entity_registry.async_remove(entity_id)

    entry.async_on_unload(
        hass.bus.async_listen("bhyve_program_deleted", async_handle_program_deleted)
    )


def _program_id_from_unique_id(unique_id: str) -> str | None:
    """Return the program id of a program switch's unique id, else None."""
    if unique_id.startswith(PROGRAM_UNIQUE_ID_PREFIX):
        return unique_id.removeprefix(PROGRAM_UNIQUE_ID_PREFIX)
    return None


class BHyveProgramSwitch(BHyveCoordinatorEntity, SwitchEntity):
    """Define a BHyve program switch."""

    entity_description: BHyveSwitchEntityDescription
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: BHyveDataUpdateCoordinator,
        device: BHyveDevice,
        program: BHyveTimerProgram,
        description: BHyveSwitchEntityDescription,
    ) -> None:
        """Initialize the switch."""
        self.entity_description = description
        program_name = program.get("name", "unknown")
        self._attr_name = f"{program_name} program"
        self._attr_translation_placeholders = {"program_name": program_name}

        super().__init__(coordinator, device)

        self._program_id = program.get("id", "0")
        self._attr_unique_id = f"{PROGRAM_UNIQUE_ID_PREFIX}{self._program_id}"
        self._device_time_zone: tzinfo | None = None

    async def async_added_to_hass(self) -> None:
        """Load the device's time zone, which program dates are relative to."""
        await super().async_added_to_hass()
        time_zone_id = (self.device_data.get("timezone") or {}).get("timezone_id")
        if time_zone_id:
            self._device_time_zone = await dt_util.async_get_time_zone(time_zone_id)

    @property
    def _time_zone(self) -> tzinfo:
        """Return the device's time zone, else Home Assistant's."""
        return self._device_time_zone or dt_util.get_default_time_zone()

    @property
    def program_data(self) -> dict[str, Any]:
        """Get program data from coordinator."""
        return self.coordinator.data.get("programs", {}).get(self._program_id, {})

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the device state attributes."""
        program = self.program_data
        start_date = orbit_timestamp_date(
            program.get("program_start_date"), self._time_zone
        )
        return {
            "device_id": self._device_id,
            "is_smart_program": program.get("is_smart_program", False),
            "frequency": program.get("frequency"),
            "start_times": program.get("start_times"),
            "budget": program.get("budget"),
            "program": program.get("program"),
            "program_start_date": start_date.isoformat() if start_date else None,
            "run_times": program.get("run_times"),
        }

    @property
    def is_on(self) -> bool:
        """Return the status of the sensor."""
        return self.program_data.get("enabled") is True

    async def async_turn_on(self, **_kwargs: Any) -> None:
        """Turn the switch on."""
        await self._update_program(enabled=True)

    async def async_turn_off(self, **_kwargs: Any) -> None:
        """Turn the switch off."""
        await self._update_program(enabled=False)

    @bhyve_command
    async def _update_program(self, *, enabled: bool) -> None:
        """Update a non-smart program via the API."""
        program = BHyveTimerProgram(
            {k: v for k, v in self.program_data.items() if k in PROGRAM_UPDATE_KEYS}
        )
        program["enabled"] = enabled
        await self.coordinator.client.update_program(self._program_id, program)

    @bhyve_command
    async def async_update_program_config(
        self,
        start_times: list[str] | None = None,
        frequency: dict | None = None,
        budget: int | None = None,
        program_start_date: date | None = None,
    ) -> None:
        """Update configurable fields on a non-smart program."""
        if self.program_data.get("is_smart_program"):
            msg = "Cannot update configuration of a smart program"
            raise ServiceValidationError(msg)

        if (
            start_times is None
            and frequency is None
            and budget is None
            and program_start_date is None
        ):
            msg = (
                "At least one of start_times, frequency, budget or "
                "program_start_date must be provided"
            )
            raise ServiceValidationError(msg)

        program = BHyveTimerProgram(
            {k: v for k, v in self.program_data.items() if k in PROGRAM_UPDATE_KEYS}
        )
        changed: list[str] = []
        if start_times is not None:
            program["start_times"] = start_times
            changed.append("start_times")
        if frequency is not None:
            program["frequency"] = frequency
            changed.append("frequency")
        if budget is not None:
            program["budget"] = budget
            changed.append("budget")
        if program_start_date is not None:
            program["program_start_date"] = orbit_date_timestamp(
                program_start_date, self._time_zone
            )
            changed.append("program_start_date")

        _LOGGER.info(
            "Updating program %s, changed fields: %s", self._program_id, changed
        )
        await self.coordinator.client.update_program(self._program_id, program)

    @bhyve_command
    async def start_program(self) -> None:
        """Begins running a program."""
        program_payload = self.program_data.get("program")
        if program_payload:
            await self._send_program_message(program_payload)

    async def _send_program_message(self, station_payload: Any) -> None:
        payload = {
            "event": EVENT_CHANGE_MODE,
            "mode": "manual",
            "device_id": self._device_id,
            "timestamp": orbit_timestamp_now(),
            "program": station_payload,
        }
        _LOGGER.debug(payload)
        await self.coordinator.client.send_message(payload)


class BHyveSmartWateringSwitch(BHyveCoordinatorEntity, SwitchEntity):
    """Per-zone smart watering switch backed by device water_sense_mode."""

    entity_description: BHyveSwitchEntityDescription
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: BHyveDataUpdateCoordinator,
        device: BHyveDevice,
        zone: dict,
        description: BHyveSwitchEntityDescription,
    ) -> None:
        """Initialize the switch."""
        self.entity_description = description
        self._zone_id = zone.get("station")
        zone_name = zone.get("name", "")
        all_zones = device.get("zones", [])
        if zone_name and zone_name != device.get("name") and len(all_zones) > 1:
            self._attr_name = f"{zone_name} smart watering"
        else:
            self._attr_name = "Smart watering"
        self._attr_translation_placeholders = {"zone_name": zone_name}

        super().__init__(coordinator, device)

        self._device_type = device.get("type")
        self._attr_unique_id = (
            f"{self._mac_address}:{self._device_id}:{self._zone_id}:smart_watering"
        )

    @property
    def is_on(self) -> bool:
        """Return true if smart watering is enabled at the device level."""
        return self.device_data.get("water_sense_mode") == "auto"

    @bhyve_command
    async def _set_smart_watering(self, *, enabled: bool) -> None:
        """Flip device water_sense_mode (smart watering is device-wide)."""
        await self.coordinator.client.update_device(
            {
                "id": self._device_id,
                "type": self._device_type,
                "mac_address": self._mac_address,
                "water_sense_mode": "auto" if enabled else "off",
            }
        )

    async def async_turn_on(self, **_kwargs: Any) -> None:
        """Turn smart watering on."""
        await self._set_smart_watering(enabled=True)

    async def async_turn_off(self, **_kwargs: Any) -> None:
        """Turn smart watering off."""
        await self._set_smart_watering(enabled=False)


class BHyveRainDelaySwitch(BHyveCoordinatorEntity, SwitchEntity):
    """Define a BHyve rain delay switch."""

    entity_description: BHyveSwitchEntityDescription
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: BHyveDataUpdateCoordinator,
        device: BHyveDevice,
        description: BHyveSwitchEntityDescription,
    ) -> None:
        """Initialize the switch."""
        self.entity_description = description
        self._attr_name = description.name

        super().__init__(coordinator, device)

        self._attr_unique_id = f"{self._mac_address}:{self._device_id}:rain_delay"

    @property
    def is_on(self) -> bool:
        """Return the status of the sensor."""
        return rain_delay_active(self.device_data.get("status", {}))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the device state attributes."""
        status = self.device_data.get("status", {})

        if rain_delay_active(status):
            attrs: dict[str, Any] = {ATTR_DELAY: status["rain_delay"]}
            attrs.update(
                {
                    ATTR_CAUSE: status.get("rain_delay_cause", "Unknown"),
                    ATTR_WEATHER_TYPE: status.get("rain_delay_weather_type", "Unknown"),
                    ATTR_STARTED_AT: orbit_time_to_local_time(
                        status.get("rain_delay_started_at", "")
                    ),
                }
            )
            return attrs
        return {}

    async def async_turn_on(self, **_kwargs: Any) -> None:
        """Turn the switch on."""
        await self.enable_rain_delay()

    async def async_turn_off(self, **_kwargs: Any) -> None:
        """Turn the switch off."""
        await self.disable_rain_delay()

    @bhyve_command
    async def enable_rain_delay(self, hours: int = 24) -> None:
        """Enable rain delay for the device."""
        await self.coordinator.client.set_rain_delay(self._device_id, hours)

    @bhyve_command
    async def disable_rain_delay(self) -> None:
        """Disable rain delay for the device."""
        await self.coordinator.client.set_rain_delay(self._device_id, 0)
