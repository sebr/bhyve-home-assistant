"""Test BHyve sensor entities."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfTemperature

from custom_components.bhyve.coordinator import BHyveDataUpdateCoordinator
from custom_components.bhyve.pybhyve.typings import BHyveDevice
from custom_components.bhyve.sensor import (
    SENSOR_TYPES_BATTERY,
    SENSOR_TYPES_FLOOD,
    SENSOR_TYPES_SPRINKLER,
    BHyveSensor,
    BHyveSensorEntityDescription,
    BHyveZoneHistorySensor,
)

# Test constants
TEST_BATTERY_LEVEL = 85
TEST_BATTERY_LEVEL_UPDATED = 50
TEST_TEMPERATURE_FAHRENHEIT = 72.5


def create_mock_coordinator(devices: dict) -> MagicMock:
    """Create a mock coordinator with the given devices."""
    coordinator = MagicMock(spec=BHyveDataUpdateCoordinator)
    coordinator.data = {
        "devices": devices,
        "programs": {},
    }
    coordinator.last_update_success = True
    coordinator.async_set_updated_data = MagicMock()
    coordinator.client = MagicMock()
    coordinator.client.send_message = AsyncMock()
    return coordinator


def create_sensor_description(
    _device: BHyveDevice, base_description: BHyveSensorEntityDescription
) -> BHyveSensorEntityDescription:
    """Create a sensor description with device name for testing."""
    return BHyveSensorEntityDescription(
        key=base_description.key,
        translation_key=base_description.translation_key,
        name=base_description.name,
        icon=base_description.icon,
        unique_id_suffix=base_description.unique_id_suffix,
        device_class=base_description.device_class,
        state_class=base_description.state_class,
        native_unit_of_measurement=base_description.native_unit_of_measurement,
        entity_category=base_description.entity_category,
        value_fn=base_description.value_fn,
        attributes_fn=base_description.attributes_fn,
        icon_fn=base_description.icon_fn,
        available_fn=base_description.available_fn,
        uses_programs=base_description.uses_programs,
    )


@pytest.fixture
def mock_sprinkler_device_with_battery() -> BHyveDevice:
    """Mock BHyve sprinkler device with battery data."""
    return BHyveDevice(
        {
            "id": "test-device-123",
            "name": "Test Sprinkler",
            "type": "sprinkler_timer",
            "mac_address": "aa:bb:cc:dd:ee:ff",
            "hardware_version": "v2.0",
            "firmware_version": "1.2.3",
            "is_connected": True,
            "battery": {
                "percent": TEST_BATTERY_LEVEL,
                "charging": False,
            },
            "status": {
                "run_mode": "auto",
                "watering_status": None,
            },
            "zones": [{"station": "1", "name": "Front Lawn"}],
        }
    )


@pytest.fixture
def mock_flood_device() -> BHyveDevice:
    """Mock BHyve flood sensor device."""
    return BHyveDevice(
        {
            "id": "test-flood-456",
            "name": "Test Flood Sensor",
            "type": "flood_sensor",
            "mac_address": "bb:cc:dd:ee:ff:aa",
            "hardware_version": "v1.0",
            "firmware_version": "2.1.0",
            "is_connected": True,
            "battery": {
                "percent": 90,
                "charging": False,
            },
            "status": {
                "temp_f": TEST_TEMPERATURE_FAHRENHEIT,
                "rssi": -45,
                "temp_alarm_status": "ok",
            },
            "location_name": "Basement",
        }
    )


@pytest.fixture
def mock_zone_history_data() -> list:
    """Mock zone history data."""
    return [
        {
            "irrigation": [
                {
                    "station": "1",
                    "budget": 100,
                    "program": "a",
                    "program_name": "Morning Schedule",
                    "run_time": 15,
                    "status": "complete",
                    "water_volume_gal": 25.5,
                    "start_time": "2020-01-09T20:15:00.000Z",
                }
            ]
        }
    ]


@pytest.fixture
def mock_sprinkler_device_with_next_start_time() -> BHyveDevice:
    """Mock BHyve sprinkler device with next_start_time in device status."""
    return BHyveDevice(
        {
            "id": "test-device-123",
            "name": "Test Sprinkler",
            "type": "sprinkler_timer",
            "mac_address": "aa:bb:cc:dd:ee:ff",
            "hardware_version": "v2.0",
            "firmware_version": "1.2.3",
            "is_connected": True,
            "status": {
                "run_mode": "auto",
                "watering_status": None,
                "next_start_time": "2026-05-01T03:30:00-07:00",
                "next_start_programs": ["e"],
            },
            "zones": [{"station": "1", "name": "Front Lawn"}],
        }
    )


@pytest.fixture
def mock_sprinkler_device_no_schedule() -> BHyveDevice:
    """Mock BHyve sprinkler device with no upcoming schedule."""
    return BHyveDevice(
        {
            "id": "test-device-123",
            "name": "Test Sprinkler",
            "type": "sprinkler_timer",
            "mac_address": "aa:bb:cc:dd:ee:ff",
            "hardware_version": "v2.0",
            "firmware_version": "1.2.3",
            "is_connected": True,
            "status": {
                "run_mode": "auto",
                "watering_status": None,
            },
            "zones": [{"station": "1", "name": "Front Lawn"}],
        }
    )


class TestBHyveBatterySensor:
    """Test BHyveBatterySensor entity."""

    async def test_battery_sensor_initialization(
        self,
        mock_sprinkler_device_with_battery: BHyveDevice,
    ) -> None:
        """Test battery sensor entity initialization."""
        coordinator = create_mock_coordinator(
            {
                "test-device-123": {
                    "device": mock_sprinkler_device_with_battery,
                    "history": [],
                    "landscapes": {},
                }
            }
        )

        description = create_sensor_description(
            mock_sprinkler_device_with_battery, SENSOR_TYPES_BATTERY[0]
        )
        sensor = BHyveSensor(
            coordinator=coordinator,
            device=mock_sprinkler_device_with_battery,
            description=description,
        )

        # Test basic properties
        assert sensor.name == "Battery level"
        assert sensor.device_class == SensorDeviceClass.BATTERY
        assert sensor.entity_description.state_class == SensorStateClass.MEASUREMENT
        assert sensor.entity_description.native_unit_of_measurement == PERCENTAGE
        assert sensor.entity_description.entity_category == EntityCategory.DIAGNOSTIC

    async def test_battery_sensor_state(
        self,
        mock_sprinkler_device_with_battery: BHyveDevice,
    ) -> None:
        """Test battery sensor state and attributes."""
        coordinator = create_mock_coordinator(
            {
                "test-device-123": {
                    "device": mock_sprinkler_device_with_battery,
                    "history": [],
                    "landscapes": {},
                }
            }
        )

        description = create_sensor_description(
            mock_sprinkler_device_with_battery, SENSOR_TYPES_BATTERY[0]
        )
        sensor = BHyveSensor(
            coordinator=coordinator,
            device=mock_sprinkler_device_with_battery,
            description=description,
        )

        # Test state
        assert sensor.native_value == TEST_BATTERY_LEVEL
        assert sensor.available is True

        # Test icon changes based on battery level
        assert sensor.icon is not None
        assert "battery" in sensor.icon

    async def test_battery_sensor_websocket_event(
        self,
        mock_sprinkler_device_with_battery: BHyveDevice,
    ) -> None:
        """Test battery sensor response to websocket events."""
        coordinator = create_mock_coordinator(
            {
                "test-device-123": {
                    "device": mock_sprinkler_device_with_battery,
                    "history": [],
                    "landscapes": {},
                }
            }
        )

        description = create_sensor_description(
            mock_sprinkler_device_with_battery, SENSOR_TYPES_BATTERY[0]
        )
        sensor = BHyveSensor(
            coordinator=coordinator,
            device=mock_sprinkler_device_with_battery,
            description=description,
        )

        # Initial state
        assert sensor.native_value == TEST_BATTERY_LEVEL

        # Simulate coordinator update with new battery level
        coordinator.data["devices"]["test-device-123"]["device"]["battery"][
            "percent"
        ] = TEST_BATTERY_LEVEL_UPDATED

        # State should be updated
        assert sensor.native_value == TEST_BATTERY_LEVEL_UPDATED


class TestBHyveStateSensor:
    """Test BHyveStateSensor entity."""

    async def test_state_sensor_initialization(
        self,
        mock_sprinkler_device_with_battery: BHyveDevice,
    ) -> None:
        """Test state sensor entity initialization."""
        coordinator = create_mock_coordinator(
            {
                "test-device-123": {
                    "device": mock_sprinkler_device_with_battery,
                    "history": [],
                    "landscapes": {},
                }
            }
        )

        description = create_sensor_description(
            mock_sprinkler_device_with_battery, SENSOR_TYPES_SPRINKLER[0]
        )
        sensor = BHyveSensor(
            coordinator=coordinator,
            device=mock_sprinkler_device_with_battery,
            description=description,
        )

        # Test basic properties
        assert sensor.name == "State"
        assert sensor.entity_description.entity_category == EntityCategory.DIAGNOSTIC

    async def test_state_sensor_values(
        self,
        mock_sprinkler_device_with_battery: BHyveDevice,
    ) -> None:
        """Test state sensor with different run modes."""
        coordinator = create_mock_coordinator(
            {
                "test-device-123": {
                    "device": mock_sprinkler_device_with_battery,
                    "history": [],
                    "landscapes": {},
                }
            }
        )

        description = create_sensor_description(
            mock_sprinkler_device_with_battery, SENSOR_TYPES_SPRINKLER[0]
        )
        sensor = BHyveSensor(
            coordinator=coordinator,
            device=mock_sprinkler_device_with_battery,
            description=description,
        )

        # Test initial state
        assert sensor.native_value == "auto"

        # Simulate coordinator update
        coordinator.data["devices"]["test-device-123"]["device"]["status"][
            "run_mode"
        ] = "manual"

        assert sensor.native_value == "manual"


class TestBHyveTemperatureSensor:
    """Test BHyveTemperatureSensor entity."""

    async def test_temperature_sensor_initialization(
        self,
        mock_flood_device: BHyveDevice,
    ) -> None:
        """Test temperature sensor entity initialization."""
        coordinator = create_mock_coordinator(
            {
                "test-flood-456": {
                    "device": mock_flood_device,
                    "history": [],
                    "landscapes": {},
                }
            }
        )

        description = create_sensor_description(
            mock_flood_device, SENSOR_TYPES_FLOOD[0]
        )
        sensor = BHyveSensor(
            coordinator=coordinator,
            device=mock_flood_device,
            description=description,
        )

        # Test basic properties
        assert sensor.name == "Temperature sensor"
        assert sensor.device_class == SensorDeviceClass.TEMPERATURE
        assert sensor.entity_description.state_class == SensorStateClass.MEASUREMENT
        assert (
            sensor.entity_description.native_unit_of_measurement
            == UnitOfTemperature.FAHRENHEIT
        )

    async def test_temperature_sensor_state(
        self,
        mock_flood_device: BHyveDevice,
    ) -> None:
        """Test temperature sensor state and attributes."""
        coordinator = create_mock_coordinator(
            {
                "test-flood-456": {
                    "device": mock_flood_device,
                    "history": [],
                    "landscapes": {},
                }
            }
        )

        description = create_sensor_description(
            mock_flood_device, SENSOR_TYPES_FLOOD[0]
        )
        sensor = BHyveSensor(
            coordinator=coordinator,
            device=mock_flood_device,
            description=description,
        )

        # Test state
        assert sensor.native_value == TEST_TEMPERATURE_FAHRENHEIT
        assert sensor.available is True

        # Test attributes
        attrs = sensor.extra_state_attributes
        assert attrs["location"] == "Basement"


class TestBHyveZoneHistorySensor:
    """Test BHyveZoneHistorySensor entity."""

    async def test_zone_history_sensor_initialization(
        self,
        mock_sprinkler_device_with_battery: BHyveDevice,
    ) -> None:
        """Test zone history sensor entity initialization."""
        coordinator = create_mock_coordinator(
            {
                "test-device-123": {
                    "device": mock_sprinkler_device_with_battery,
                    "history": [],
                    "landscapes": {},
                }
            }
        )

        zone = {"station": "1", "name": "Front Lawn"}

        # Create description for the zone
        description = SensorEntityDescription(
            key="zone_history",
            translation_key="zone_history",
            icon="mdi:history",
            device_class=SensorDeviceClass.TIMESTAMP,
            entity_category=EntityCategory.DIAGNOSTIC,
        )

        sensor = BHyveZoneHistorySensor(
            coordinator=coordinator,
            device=mock_sprinkler_device_with_battery,
            zone=zone,
            zone_name="Front Lawn",
            description=description,
        )

        # Test basic properties
        assert sensor._attr_name == "Front Lawn zone history"
        assert sensor._attr_translation_placeholders == {"zone_name": "Front Lawn"}
        assert sensor.device_class == SensorDeviceClass.TIMESTAMP
        assert sensor.entity_description.entity_category == EntityCategory.DIAGNOSTIC

    async def test_zone_history_sensor_attributes(
        self,
        mock_sprinkler_device_with_battery: BHyveDevice,
        mock_zone_history_data: list,
    ) -> None:
        """Test zone history sensor with history data."""
        coordinator = create_mock_coordinator(
            {
                "test-device-123": {
                    "device": mock_sprinkler_device_with_battery,
                    "history": mock_zone_history_data,
                    "landscapes": {},
                }
            }
        )

        zone = {"station": "1", "name": "Front Lawn"}

        # Create description for the zone
        description = SensorEntityDescription(
            key="zone_history",
            translation_key="zone_history",
            icon="mdi:history",
            device_class=SensorDeviceClass.TIMESTAMP,
            entity_category=EntityCategory.DIAGNOSTIC,
        )

        sensor = BHyveZoneHistorySensor(
            coordinator=coordinator,
            device=mock_sprinkler_device_with_battery,
            zone=zone,
            zone_name="Front Lawn",
            description=description,
        )

        # Test state (should be a datetime object for TIMESTAMP device class)
        assert sensor.native_value is not None
        assert sensor.native_value.year == 2020
        assert sensor.native_value.month == 1
        assert sensor.native_value.day == 9

        # Test attributes
        attrs = sensor.extra_state_attributes
        assert attrs["budget"] == 100
        assert attrs["program"] == "a"
        assert attrs["program_name"] == "Morning Schedule"
        assert attrs["run_time"] == 15
        assert attrs["status"] == "complete"
        assert attrs["consumption_gallons"] == 25.5
        assert attrs["consumption_litres"] == 96.52

    async def test_zone_history_sensor_picks_greatest_start_time(
        self,
        mock_sprinkler_device_with_battery: BHyveDevice,
    ) -> None:
        """
        Selection is by greatest start_time across all irrigation entries.

        Skipped runs are not filtered — they still report consumption. The
        latest entry by timestamp wins regardless of array position or which
        history item it lives in.
        """
        history = [
            {
                "irrigation": [
                    {
                        "station": "1",
                        "budget": 100,
                        "program": "e",
                        "program_name": "Smart Watering",
                        "run_time": 24,
                        "status": "complete",
                        "water_volume_gal": None,
                        "start_time": "2026-04-18T20:00:00.000Z",
                    },
                    {
                        "station": "1",
                        "budget": 100,
                        "program": "manual",
                        "program_name": "manual",
                        "run_time": 0.97,
                        "status": "skipped",
                        "water_volume_gal": 2,
                        "start_time": "2026-04-19T04:36:14.000Z",
                    },
                ]
            },
            {
                "irrigation": [
                    {
                        "station": "1",
                        "budget": 100,
                        "program": "e",
                        "program_name": "Smart Watering",
                        "run_time": 22,
                        "status": "complete",
                        "water_volume_gal": 69,
                        "start_time": "2026-04-16T20:00:04.000Z",
                    }
                ]
            },
        ]
        coordinator = create_mock_coordinator(
            {
                "test-device-123": {
                    "device": mock_sprinkler_device_with_battery,
                    "history": history,
                    "landscapes": {},
                }
            }
        )

        description = SensorEntityDescription(
            key="zone_history",
            translation_key="zone_history",
            icon="mdi:history",
            device_class=SensorDeviceClass.TIMESTAMP,
            entity_category=EntityCategory.DIAGNOSTIC,
        )
        sensor = BHyveZoneHistorySensor(
            coordinator=coordinator,
            device=mock_sprinkler_device_with_battery,
            zone={"station": "1", "name": "Front Lawn"},
            zone_name="Front Lawn",
            description=description,
        )

        # Greatest start_time is the 2026-04-19 manual skipped run.
        assert sensor.native_value is not None
        assert sensor.native_value.day == 19
        assert sensor.native_value.hour == 4

        attrs = sensor.extra_state_attributes
        assert attrs["program"] == "manual"
        assert attrs["status"] == "skipped"
        assert attrs["run_time"] == 0.97
        assert attrs["consumption_gallons"] == 2
        assert attrs["consumption_litres"] == 7.57


class TestSensorWebsocketEvents:
    """Test sensor response to websocket events."""

    async def test_sensors_handle_device_connection_events(
        self,
        mock_sprinkler_device_with_battery: BHyveDevice,
    ) -> None:
        """Test sensors handle device connection/disconnection events."""
        coordinator = create_mock_coordinator(
            {
                "test-device-123": {
                    "device": mock_sprinkler_device_with_battery,
                    "history": [],
                    "landscapes": {},
                }
            }
        )

        battery_description = create_sensor_description(
            mock_sprinkler_device_with_battery, SENSOR_TYPES_BATTERY[0]
        )
        battery_sensor = BHyveSensor(
            coordinator=coordinator,
            device=mock_sprinkler_device_with_battery,
            description=battery_description,
        )

        state_description = create_sensor_description(
            mock_sprinkler_device_with_battery, SENSOR_TYPES_SPRINKLER[0]
        )
        state_sensor = BHyveSensor(
            coordinator=coordinator,
            device=mock_sprinkler_device_with_battery,
            description=state_description,
        )

        # Initial state - sensors should be available
        assert battery_sensor.available is True
        assert state_sensor.available is True

        # Simulate device disconnection
        coordinator.data["devices"]["test-device-123"]["device"]["is_connected"] = False

        # Sensors should be unavailable
        assert battery_sensor.available is False
        assert state_sensor.available is False


@pytest.mark.freeze_time("2026-04-01T00:00:00+00:00")
class TestBHyveNextWateringSensor:
    """Test next watering sensor, frozen before the fixture's next_start_time."""

    @staticmethod
    def _build_sensor(device: BHyveDevice) -> BHyveSensor:
        coordinator = create_mock_coordinator(
            {
                device["id"]: {
                    "device": device,
                    "history": [],
                    "landscapes": {},
                }
            }
        )

        description = create_sensor_description(device, SENSOR_TYPES_SPRINKLER[1])
        return BHyveSensor(
            coordinator=coordinator,
            device=device,
            description=description,
        )

    async def test_next_watering_sensor_initialization(
        self,
        mock_sprinkler_device_with_next_start_time: BHyveDevice,
    ) -> None:
        """Test next watering sensor entity initialization."""
        sensor = self._build_sensor(mock_sprinkler_device_with_next_start_time)

        assert sensor.name == "Next watering"
        assert sensor.device_class == SensorDeviceClass.TIMESTAMP
        assert sensor._attr_unique_id.endswith(":next_watering")

    async def test_next_watering_sensor_with_scheduled_time(
        self,
        mock_sprinkler_device_with_next_start_time: BHyveDevice,
    ) -> None:
        """Test next watering sensor returns correct timestamp and programs."""
        sensor = self._build_sensor(mock_sprinkler_device_with_next_start_time)

        # Value should parse to a datetime
        assert sensor.native_value is not None
        assert sensor.native_value.year == 2026
        assert sensor.native_value.month == 5
        assert sensor.native_value.day == 1

        # Programs attribute should be present when next_start_programs exists
        attrs = sensor.extra_state_attributes
        assert attrs["programs"] == ["e"]

    async def test_next_watering_sensor_no_schedule(
        self,
        mock_sprinkler_device_no_schedule: BHyveDevice,
    ) -> None:
        """Test next watering sensor returns None when next_start_time is absent."""
        sensor = self._build_sensor(mock_sprinkler_device_no_schedule)

        # No next_start_time in status — should return None (HA renders as Unknown)
        assert sensor.native_value is None
        # No programs attribute when there is no schedule
        assert sensor.extra_state_attributes == {}

    async def test_returns_none_when_rain_delay_active(
        self,
        mock_sprinkler_device_with_next_start_time: BHyveDevice,
    ) -> None:
        """Rain delay > 0 should mask any cached next_start_time (#430)."""
        mock_sprinkler_device_with_next_start_time["status"]["rain_delay"] = 24

        sensor = self._build_sensor(mock_sprinkler_device_with_next_start_time)

        assert sensor.native_value is None
        assert sensor.extra_state_attributes == {}

    async def test_returns_none_when_next_start_time_is_sentinel(
        self,
        mock_sprinkler_device_with_next_start_time: BHyveDevice,
    ) -> None:
        """Orbit's far-future sentinel (~2106) should render as Unknown (#430)."""
        mock_sprinkler_device_with_next_start_time["status"]["next_start_time"] = (
            "2106-02-07T06:28:15+00:00"
        )

        sensor = self._build_sensor(mock_sprinkler_device_with_next_start_time)

        assert sensor.native_value is None
        assert sensor.extra_state_attributes == {}

    async def test_returns_none_when_next_start_time_is_in_the_past(
        self,
        mock_sprinkler_device_with_next_start_time: BHyveDevice,
    ) -> None:
        """A past next_start_time (e.g. just after clearing a rain delay) → Unknown."""
        # Before the frozen now.
        mock_sprinkler_device_with_next_start_time["status"]["next_start_time"] = (
            "2026-03-31T12:00:00+00:00"
        )

        sensor = self._build_sensor(mock_sprinkler_device_with_next_start_time)

        assert sensor.native_value is None
        assert sensor.extra_state_attributes == {}

    async def test_returns_value_when_smart_off_but_orbit_has_schedule(
        self,
        mock_sprinkler_device_with_next_start_time: BHyveDevice,
    ) -> None:
        """
        Smart off but Orbit still reports a next_start_time → surface it.

        Orbit can schedule runs the integration doesn't model, so smart
        watering being off must not hide the value.
        """
        mock_sprinkler_device_with_next_start_time["water_sense_mode"] = "off"

        sensor = self._build_sensor(mock_sprinkler_device_with_next_start_time)

        assert sensor.native_value is not None
        assert sensor.extra_state_attributes == {"programs": ["e"]}

    async def test_gen2_stale_time_falls_back_to_programs(
        self,
        mock_sprinkler_device_with_next_start_time: BHyveDevice,
    ) -> None:
        """Gen 2 timers leave next_start_time stale; use the programs (#453)."""
        device = mock_sprinkler_device_with_next_start_time
        device["status"]["next_start_time"] = "2026-03-09T19:00:00+00:00"
        sensor = self._build_sensor(device)
        sensor.coordinator.data["programs"] = {
            "p1": {
                "id": "p1",
                "device_id": device["id"],
                "program": "b",
                "enabled": True,
                "start_times": ["06:30"],
                "frequency": {"type": "days", "days": [3]},  # Wednesdays
            }
        }

        # Frozen at Wed 2026-04-01 00:00 UTC; HA's test zone is UTC.
        assert sensor.native_value is not None
        assert sensor.native_value.isoformat() == "2026-04-01T06:30:00+00:00"
        assert sensor.extra_state_attributes == {"programs": ["b"]}
