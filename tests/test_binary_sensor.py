"""Test BHyve binary sensor entities."""

from unittest.mock import MagicMock, patch

import pytest
from homeassistant.components.binary_sensor import BinarySensorDeviceClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from custom_components.bhyve.binary_sensor import (
    BINARY_SENSOR_TYPES,
    BHyveBinarySensor,
    async_setup_entry,
)
from custom_components.bhyve.coordinator import BHyveDataUpdateCoordinator
from custom_components.bhyve.pybhyve.typings import BHyveDevice

from . import device_info_value

# Test constants
TEST_RSSI_NORMAL = -45
TEST_RSSI_ALARM = -55
TEST_TEMP_THRESHOLD_LOW = 32
TEST_TEMP_THRESHOLD_HIGH = 100
EXPECTED_FLOOD_ENTITIES = 2
EXPECTED_SPRINKLER_ENTITIES = 1


def create_mock_coordinator(devices: dict) -> MagicMock:
    """Create a mock coordinator with the given devices."""
    coordinator = MagicMock(spec=BHyveDataUpdateCoordinator)
    coordinator.data = {
        "devices": devices,
        "programs": {},
    }
    coordinator.last_update_success = True
    coordinator.async_set_updated_data = MagicMock()
    return coordinator


@pytest.fixture
def mock_config_entry() -> ConfigEntry:
    """Mock config entry."""
    entry = MagicMock(spec=ConfigEntry)
    entry.entry_id = "test_entry_id"
    entry.options = {}
    return entry


@pytest.fixture
def mock_flood_device() -> BHyveDevice:
    """Mock BHyve flood sensor device."""
    return BHyveDevice(
        {
            "id": "test-flood-123",
            "name": "Basement Flood Sensor",
            "type": "flood_sensor",
            "mac_address": "aa:bb:cc:dd:ee:ff",
            "hardware_version": "v1.0",
            "firmware_version": "2.1.0",
            "is_connected": True,
            "location_name": "Basement",
            "auto_shutoff": True,
            "status": {
                "flood_alarm_status": "ok",
                "temp_alarm_status": "ok",
                "temp_f": 72.0,
                "rssi": TEST_RSSI_NORMAL,
            },
            "temp_alarm_thresholds": {
                "low": TEST_TEMP_THRESHOLD_LOW,
                "high": TEST_TEMP_THRESHOLD_HIGH,
            },
        }
    )


@pytest.fixture
def mock_flood_device_alarming() -> BHyveDevice:
    """Mock BHyve flood sensor device in alarm state."""
    return BHyveDevice(
        {
            "id": "test-flood-456",
            "name": "Garage Flood Sensor",
            "type": "flood_sensor",
            "mac_address": "bb:cc:dd:ee:ff:aa",
            "hardware_version": "v1.0",
            "firmware_version": "2.1.0",
            "is_connected": True,
            "location_name": "Garage",
            "auto_shutoff": False,
            "status": {
                "flood_alarm_status": "alarm",
                "temp_alarm_status": "alarm",
                "temp_f": 105.0,
                "rssi": TEST_RSSI_ALARM,
            },
            "temp_alarm_thresholds": {
                "low": TEST_TEMP_THRESHOLD_LOW,
                "high": TEST_TEMP_THRESHOLD_HIGH,
            },
        }
    )


@pytest.fixture
def mock_coordinator(mock_flood_device: BHyveDevice) -> MagicMock:
    """Mock coordinator with flood device data."""
    return create_mock_coordinator(
        {
            "test-flood-123": {
                "device": mock_flood_device,
                "history": [],
                "landscapes": {},
            }
        }
    )


class TestAsyncSetupEntry:
    """Test async_setup_entry function."""

    async def test_setup_entry_with_flood_devices(
        self,
        hass: HomeAssistant,
        mock_config_entry: ConfigEntry,
        mock_flood_device: BHyveDevice,
        mock_coordinator: MagicMock,
    ) -> None:
        """Test setting up binary sensors for flood devices."""
        # Setup mock data in hass
        hass.data = {
            "bhyve": {
                "test_entry_id": {
                    "coordinator": mock_coordinator,
                    "devices": [mock_flood_device],
                }
            }
        }

        # Mock async_add_entities
        async_add_entities = MagicMock()

        # Call setup entry
        await async_setup_entry(hass, mock_config_entry, async_add_entities)

        # Verify entities were added
        async_add_entities.assert_called_once()
        entities = async_add_entities.call_args[0][0]

        # Should create 2 entities: flood sensor and temperature binary sensor
        assert len(entities) == EXPECTED_FLOOD_ENTITIES
        assert isinstance(entities[0], BHyveBinarySensor)
        assert isinstance(entities[1], BHyveBinarySensor)
        assert entities[0].entity_description.key == "flood"
        assert entities[1].entity_description.key == "temperature_alert"

    async def test_setup_entry_with_sprinkler_devices(
        self,
        hass: HomeAssistant,
        mock_config_entry: ConfigEntry,
    ) -> None:
        """Test setting up binary sensors for sprinkler devices."""
        sprinkler_device = BHyveDevice(
            {
                "id": "test-sprinkler-123",
                "type": "sprinkler_timer",
                "name": "Sprinkler",
                "mac_address": "dd:ee:ff:aa:bb:cc",
                "is_connected": True,
                "status": {},
            }
        )
        coordinator = create_mock_coordinator(
            {
                "test-sprinkler-123": {
                    "device": sprinkler_device,
                    "history": [],
                    "landscapes": {},
                }
            }
        )

        hass.data = {
            "bhyve": {
                "test_entry_id": {
                    "coordinator": coordinator,
                    "devices": [sprinkler_device],
                }
            }
        }

        async_add_entities = MagicMock()
        await async_setup_entry(hass, mock_config_entry, async_add_entities)

        async_add_entities.assert_called_once()
        entities = async_add_entities.call_args[0][0]

        assert len(entities) == EXPECTED_SPRINKLER_ENTITIES
        assert entities[0].entity_description.key == "fault"

    async def test_setup_entry_with_bridge_device(
        self,
        hass: HomeAssistant,
        mock_config_entry: ConfigEntry,
    ) -> None:
        """Test setting up binary sensors for bridge devices."""
        bridge_device = BHyveDevice(
            {
                "id": "test-bridge-123",
                "type": "bridge",
                "name": "Wi-Fi Hub",
                "mac_address": "44:67:55:22:dc:60",
                "is_connected": True,
            }
        )
        coordinator = create_mock_coordinator(
            {
                "test-bridge-123": {
                    "device": bridge_device,
                    "history": [],
                    "landscapes": {},
                }
            }
        )

        hass.data = {
            "bhyve": {
                "test_entry_id": {
                    "coordinator": coordinator,
                    "devices": [bridge_device],
                }
            }
        }

        async_add_entities = MagicMock()
        await async_setup_entry(hass, mock_config_entry, async_add_entities)

        async_add_entities.assert_called_once()
        entities = async_add_entities.call_args[0][0]
        assert len(entities) == 1
        assert entities[0].entity_description.key == "connectivity"

    async def test_setup_entry_no_matching_devices(
        self,
        hass: HomeAssistant,
        mock_config_entry: ConfigEntry,
    ) -> None:
        """Test setting up binary sensors with no matching device types."""
        unknown_device = BHyveDevice(
            {"id": "test-unknown-123", "type": "unknown_type", "name": "Unknown"}
        )
        coordinator = create_mock_coordinator(
            {
                "test-unknown-123": {
                    "device": unknown_device,
                    "history": [],
                    "landscapes": {},
                }
            }
        )

        hass.data = {
            "bhyve": {
                "test_entry_id": {
                    "coordinator": coordinator,
                    "devices": [unknown_device],
                }
            }
        }

        async_add_entities = MagicMock()
        await async_setup_entry(hass, mock_config_entry, async_add_entities)

        async_add_entities.assert_called_once()
        entities = async_add_entities.call_args[0][0]
        assert len(entities) == 0


class TestBHyveFloodSensor:
    """Test BHyveFloodSensor entity."""

    async def test_flood_sensor_initialization(
        self,
        mock_flood_device: BHyveDevice,
        mock_coordinator: MagicMock,
    ) -> None:
        """Test flood sensor entity initialization."""
        description = BINARY_SENSOR_TYPES[0]
        sensor = BHyveBinarySensor(
            coordinator=mock_coordinator,
            device=mock_flood_device,
            description=description,
        )

        # Test basic properties
        assert sensor.name == "Flood sensor"
        assert sensor.device_class == BinarySensorDeviceClass.MOISTURE
        assert sensor.unique_id == "aa:bb:cc:dd:ee:ff:test-flood-123:water"

    async def test_flood_sensor_normal_state(
        self,
        mock_flood_device: BHyveDevice,
        mock_coordinator: MagicMock,
    ) -> None:
        """Test flood sensor in normal (not flooded) state."""
        description = BINARY_SENSOR_TYPES[0]
        sensor = BHyveBinarySensor(
            coordinator=mock_coordinator,
            device=mock_flood_device,
            description=description,
        )

        # Test state
        assert sensor.is_on is False
        assert sensor.available is True

        # Test attributes
        attrs = sensor.extra_state_attributes
        assert attrs["location"] == "Basement"
        assert attrs["auto_shutoff"] is True

    async def test_flood_sensor_alarm_state(
        self,
        mock_flood_device_alarming: BHyveDevice,
    ) -> None:
        """Test flood sensor in alarm (flooded) state."""
        coordinator = create_mock_coordinator(
            {
                "test-flood-456": {
                    "device": mock_flood_device_alarming,
                    "history": [],
                    "landscapes": {},
                }
            }
        )

        description = BINARY_SENSOR_TYPES[0]
        sensor = BHyveBinarySensor(
            coordinator=coordinator,
            device=mock_flood_device_alarming,
            description=description,
        )

        # Test state
        assert sensor.is_on is True
        assert sensor.available is True

    async def test_flood_sensor_websocket_event(
        self,
        mock_flood_device: BHyveDevice,
        mock_coordinator: MagicMock,
    ) -> None:
        """Test flood sensor response to websocket events."""
        description = BINARY_SENSOR_TYPES[0]
        sensor = BHyveBinarySensor(
            coordinator=mock_coordinator,
            device=mock_flood_device,
            description=description,
        )

        # Initial state should be normal
        assert sensor.is_on is False

        # Simulate coordinator update with alarm status
        mock_coordinator.data["devices"]["test-flood-123"]["device"]["status"][
            "flood_alarm_status"
        ] = "alarm"

        # State should be updated to alarm
        assert sensor.is_on is True

    async def test_flood_sensor_event_filtering(
        self,
        mock_flood_device: BHyveDevice,
        mock_coordinator: MagicMock,
    ) -> None:
        """Test flood sensor handles all events via coordinator."""
        description = BINARY_SENSOR_TYPES[0]
        sensor = BHyveBinarySensor(
            coordinator=mock_coordinator,
            device=mock_flood_device,
            description=description,
        )

        # Coordinator-based entities don't need event filtering
        # They just read from coordinator.data
        assert sensor.is_on is False

    async def test_flood_sensor_disconnected_device(
        self,
        mock_flood_device: BHyveDevice,
    ) -> None:
        """Test flood sensor with disconnected device."""
        # Create disconnected device
        disconnected_device_data = dict(mock_flood_device)
        disconnected_device_data["is_connected"] = False
        disconnected_device = BHyveDevice(disconnected_device_data)

        coordinator = create_mock_coordinator(
            {
                "test-flood-123": {
                    "device": disconnected_device,
                    "history": [],
                    "landscapes": {},
                }
            }
        )

        description = BINARY_SENSOR_TYPES[0]
        sensor = BHyveBinarySensor(
            coordinator=coordinator,
            device=disconnected_device,
            description=description,
        )

        # Should be unavailable
        assert sensor.available is False


class TestBHyveTemperatureBinarySensor:
    """Test BHyveTemperatureBinarySensor entity."""

    async def test_temperature_sensor_initialization(
        self,
        mock_flood_device: BHyveDevice,
        mock_coordinator: MagicMock,
    ) -> None:
        """Test temperature binary sensor entity initialization."""
        description = BINARY_SENSOR_TYPES[1]
        sensor = BHyveBinarySensor(
            coordinator=mock_coordinator,
            device=mock_flood_device,
            description=description,
        )

        # Test basic properties
        assert sensor.name == "Temperature alert"
        assert sensor.unique_id == "aa:bb:cc:dd:ee:ff:test-flood-123:tempalert"

    async def test_temperature_sensor_normal_state(
        self,
        mock_flood_device: BHyveDevice,
        mock_coordinator: MagicMock,
    ) -> None:
        """Test temperature sensor in normal state."""
        description = BINARY_SENSOR_TYPES[1]
        sensor = BHyveBinarySensor(
            coordinator=mock_coordinator,
            device=mock_flood_device,
            description=description,
        )

        # Test state
        assert sensor.is_on is False
        assert sensor.available is True

        # Test attributes (temperature thresholds)
        attrs = sensor.extra_state_attributes
        assert attrs["low"] == TEST_TEMP_THRESHOLD_LOW
        assert attrs["high"] == TEST_TEMP_THRESHOLD_HIGH

    async def test_temperature_sensor_alarm_state(
        self,
        mock_flood_device_alarming: BHyveDevice,
    ) -> None:
        """Test temperature sensor in alarm state."""
        coordinator = create_mock_coordinator(
            {
                "test-flood-456": {
                    "device": mock_flood_device_alarming,
                    "history": [],
                    "landscapes": {},
                }
            }
        )

        description = BINARY_SENSOR_TYPES[1]
        sensor = BHyveBinarySensor(
            coordinator=coordinator,
            device=mock_flood_device_alarming,
            description=description,
        )

        # Test state
        assert sensor.is_on is True
        assert sensor.available is True

    async def test_temperature_sensor_websocket_event(
        self,
        mock_flood_device: BHyveDevice,
        mock_coordinator: MagicMock,
    ) -> None:
        """Test temperature sensor response to websocket events."""
        description = BINARY_SENSOR_TYPES[1]
        sensor = BHyveBinarySensor(
            coordinator=mock_coordinator,
            device=mock_flood_device,
            description=description,
        )

        # Initial state should be normal
        assert sensor.is_on is False

        # Simulate coordinator update with alarm status
        mock_coordinator.data["devices"]["test-flood-123"]["device"]["status"][
            "temp_alarm_status"
        ] = "alarm"

        # State should be updated to alarm
        assert sensor.is_on is True

    async def test_temperature_sensor_event_filtering(
        self,
        mock_flood_device: BHyveDevice,
        mock_coordinator: MagicMock,
    ) -> None:
        """Test temperature sensor handles all events via coordinator."""
        description = BINARY_SENSOR_TYPES[1]
        sensor = BHyveBinarySensor(
            coordinator=mock_coordinator,
            device=mock_flood_device,
            description=description,
        )

        # Coordinator-based entities don't need event filtering
        # They just read from coordinator.data
        assert sensor.is_on is False


class TestBinarySensorEdgeCases:
    """Test edge cases for binary sensors."""

    async def test_sensors_handle_missing_status_data(
        self,
    ) -> None:
        """Test sensors handle devices with missing status data gracefully."""
        # Device with no status field
        minimal_device = BHyveDevice(
            {
                "id": "test-device-789",
                "name": "Minimal Device",
                "type": "flood_sensor",
                "mac_address": "cc:dd:ee:ff:aa:bb",
                "is_connected": True,
            }
        )

        coordinator = create_mock_coordinator(
            {
                "test-device-789": {
                    "device": minimal_device,
                    "history": [],
                    "landscapes": {},
                }
            }
        )

        flood_description = BINARY_SENSOR_TYPES[0]
        flood_sensor = BHyveBinarySensor(
            coordinator=coordinator,
            device=minimal_device,
            description=flood_description,
        )

        temp_description = BINARY_SENSOR_TYPES[1]
        temp_sensor = BHyveBinarySensor(
            coordinator=coordinator,
            device=minimal_device,
            description=temp_description,
        )

        # Should default to "off" state
        assert flood_sensor.is_on is False
        assert temp_sensor.is_on is False
        assert flood_sensor.available is True
        assert temp_sensor.available is True

    async def test_sensors_handle_partial_status_data(
        self,
        mock_flood_device: BHyveDevice,
    ) -> None:
        """Test sensors handle partial status data."""
        # Device with partial status
        partial_device_data = dict(mock_flood_device)
        partial_device_data["status"] = {
            "flood_alarm_status": "alarm"
        }  # Missing temp_alarm_status
        partial_device = BHyveDevice(partial_device_data)

        coordinator = create_mock_coordinator(
            {
                "test-flood-123": {
                    "device": partial_device,
                    "history": [],
                    "landscapes": {},
                }
            }
        )

        flood_description = BINARY_SENSOR_TYPES[0]
        flood_sensor = BHyveBinarySensor(
            coordinator=coordinator,
            device=partial_device,
            description=flood_description,
        )

        temp_description = BINARY_SENSOR_TYPES[1]
        temp_sensor = BHyveBinarySensor(
            coordinator=coordinator,
            device=partial_device,
            description=temp_description,
        )

        # Flood sensor should detect alarm, temp sensor should default to off
        assert flood_sensor.is_on is True
        assert temp_sensor.is_on is False


class TestBHyveFaultSensor:
    """Test BHyve fault binary sensor entity for sprinkler devices."""

    @pytest.fixture
    def mock_sprinkler_device(self) -> BHyveDevice:
        """Mock BHyve sprinkler device with no faults."""
        return BHyveDevice(
            {
                "id": "test-sprinkler-123",
                "name": "Garden Sprinkler",
                "type": "sprinkler_timer",
                "mac_address": "dd:ee:ff:aa:bb:cc",
                "is_connected": True,
                "status": {},
            }
        )

    @pytest.fixture
    def mock_sprinkler_device_faulting(self) -> BHyveDevice:
        """Mock BHyve sprinkler device with station faults."""
        return BHyveDevice(
            {
                "id": "test-sprinkler-456",
                "name": "Front Yard Sprinkler",
                "type": "sprinkler_timer",
                "mac_address": "ee:ff:aa:bb:cc:dd",
                "is_connected": True,
                "status": {
                    "station_faults": [
                        {
                            "station": 1,
                            "timestamp": "2026-04-08T01:57:27.000Z",
                            "no_flow": True,
                        }
                    ],
                },
            }
        )

    def _create_fault_sensor(
        self, device: BHyveDevice, coordinator: MagicMock
    ) -> BHyveBinarySensor:
        """Create a fault binary sensor for testing."""
        description = BINARY_SENSOR_TYPES[2]
        return BHyveBinarySensor(
            coordinator=coordinator, device=device, description=description
        )

    async def test_fault_sensor_initialization(
        self, mock_sprinkler_device: BHyveDevice
    ) -> None:
        """Test fault sensor entity initialization."""
        coordinator = create_mock_coordinator(
            {
                "test-sprinkler-123": {
                    "device": mock_sprinkler_device,
                    "history": [],
                    "landscapes": {},
                }
            }
        )
        sensor = self._create_fault_sensor(mock_sprinkler_device, coordinator)

        assert sensor.device_class == BinarySensorDeviceClass.PROBLEM
        assert sensor.unique_id == "dd:ee:ff:aa:bb:cc:test-sprinkler-123:fault"

    async def test_fault_sensor_normal_state(
        self, mock_sprinkler_device: BHyveDevice
    ) -> None:
        """Test fault sensor with no faults."""
        coordinator = create_mock_coordinator(
            {
                "test-sprinkler-123": {
                    "device": mock_sprinkler_device,
                    "history": [],
                    "landscapes": {},
                }
            }
        )
        sensor = self._create_fault_sensor(mock_sprinkler_device, coordinator)

        assert sensor.is_on is False
        assert sensor.available is True
        assert sensor.extra_state_attributes == {"station_faults": []}

    async def test_fault_sensor_fault_state(
        self, mock_sprinkler_device_faulting: BHyveDevice
    ) -> None:
        """Test fault sensor with active station faults."""
        coordinator = create_mock_coordinator(
            {
                "test-sprinkler-456": {
                    "device": mock_sprinkler_device_faulting,
                    "history": [],
                    "landscapes": {},
                }
            }
        )
        sensor = self._create_fault_sensor(mock_sprinkler_device_faulting, coordinator)

        assert sensor.is_on is True
        assert sensor.available is True
        attrs = sensor.extra_state_attributes
        assert len(attrs["station_faults"]) == 1
        assert attrs["station_faults"][0]["station"] == 1
        assert attrs["station_faults"][0]["no_flow"] is True

    async def test_fault_sensor_websocket_event(
        self, mock_sprinkler_device: BHyveDevice
    ) -> None:
        """Test fault sensor response to websocket fault event."""
        coordinator = create_mock_coordinator(
            {
                "test-sprinkler-123": {
                    "device": mock_sprinkler_device,
                    "history": [],
                    "landscapes": {},
                }
            }
        )
        sensor = self._create_fault_sensor(mock_sprinkler_device, coordinator)

        # Initially no faults
        assert sensor.is_on is False

        # Simulate coordinator update with fault data
        coordinator.data["devices"]["test-sprinkler-123"]["device"]["status"][
            "station_faults"
        ] = [{"station": 1, "timestamp": "2026-04-08T01:57:27.000Z", "no_flow": True}]

        assert sensor.is_on is True
        assert len(sensor.extra_state_attributes["station_faults"]) == 1

    async def test_fault_sensor_clears(
        self, mock_sprinkler_device_faulting: BHyveDevice
    ) -> None:
        """Test fault sensor clears when faults are resolved."""
        coordinator = create_mock_coordinator(
            {
                "test-sprinkler-456": {
                    "device": mock_sprinkler_device_faulting,
                    "history": [],
                    "landscapes": {},
                }
            }
        )
        sensor = self._create_fault_sensor(mock_sprinkler_device_faulting, coordinator)

        assert sensor.is_on is True

        # Simulate fault clearing
        coordinator.data["devices"]["test-sprinkler-456"]["device"]["status"][
            "station_faults"
        ] = []

        assert sensor.is_on is False


class TestBHyveBridgeConnectivitySensor:
    """Test BHyve bridge connectivity binary sensor."""

    @pytest.fixture
    def mock_bridge_device(self) -> BHyveDevice:
        """Mock BHyve bridge device."""
        return BHyveDevice(
            {
                "id": "test-bridge-123",
                "name": "Wi-Fi Hub",
                "type": "bridge",
                "mac_address": "44:67:55:22:dc:60",
                "hardware_version": "BH1G2-0002",
                "firmware_version": "0056",
                "is_connected": True,
                "device_gateway_topic": "devices-1",
                "status": {
                    "run_mode": "auto",
                    "watering_status": None,
                },
            }
        )

    def _create_connectivity_sensor(
        self, device: BHyveDevice, coordinator: MagicMock
    ) -> BHyveBinarySensor:
        """Create a connectivity binary sensor for testing."""
        description = BINARY_SENSOR_TYPES[3]
        return BHyveBinarySensor(
            coordinator=coordinator, device=device, description=description
        )

    async def test_connectivity_sensor_initialization(
        self, mock_bridge_device: BHyveDevice
    ) -> None:
        """Test connectivity sensor entity initialization."""
        coordinator = create_mock_coordinator(
            {
                "test-bridge-123": {
                    "device": mock_bridge_device,
                    "history": [],
                    "landscapes": {},
                }
            }
        )
        sensor = self._create_connectivity_sensor(mock_bridge_device, coordinator)

        assert sensor.device_class == BinarySensorDeviceClass.CONNECTIVITY
        assert sensor.unique_id == "44:67:55:22:dc:60:test-bridge-123:connectivity"
        assert sensor.name == "Connected"

    async def test_connectivity_sensor_connected(
        self, mock_bridge_device: BHyveDevice
    ) -> None:
        """Test connectivity sensor when bridge is connected."""
        coordinator = create_mock_coordinator(
            {
                "test-bridge-123": {
                    "device": mock_bridge_device,
                    "history": [],
                    "landscapes": {},
                }
            }
        )
        sensor = self._create_connectivity_sensor(mock_bridge_device, coordinator)

        assert sensor.is_on is True

    async def test_connectivity_sensor_disconnected(self) -> None:
        """Test connectivity sensor when bridge is disconnected."""
        device = BHyveDevice(
            {
                "id": "test-bridge-456",
                "name": "Wi-Fi Hub",
                "type": "bridge",
                "mac_address": "44:67:55:22:dc:61",
                "is_connected": False,
            }
        )
        coordinator = create_mock_coordinator(
            {
                "test-bridge-456": {
                    "device": device,
                    "history": [],
                    "landscapes": {},
                }
            }
        )
        sensor = self._create_connectivity_sensor(device, coordinator)

        assert sensor.is_on is False

    async def test_connectivity_sensor_websocket_update(
        self, mock_bridge_device: BHyveDevice
    ) -> None:
        """Test connectivity sensor updates when coordinator data changes."""
        coordinator = create_mock_coordinator(
            {
                "test-bridge-123": {
                    "device": mock_bridge_device,
                    "history": [],
                    "landscapes": {},
                }
            }
        )
        sensor = self._create_connectivity_sensor(mock_bridge_device, coordinator)

        assert sensor.is_on is True

        # Simulate bridge going offline
        coordinator.data["devices"]["test-bridge-123"]["device"]["is_connected"] = False

        assert sensor.is_on is False


class TestBridgeViaDevice:
    """Test that child devices link to their bridge."""

    @staticmethod
    def _flood_sensor(
        coordinator: MagicMock, gateway_topic: str | None
    ) -> BHyveBinarySensor:
        device = {
            "id": "test-flood-123",
            "name": "Basement Flood",
            "type": "flood_sensor",
            "mac_address": "aa:bb:cc:dd:ee:ff",
            "is_connected": True,
        }
        if gateway_topic:
            device["device_gateway_topic"] = gateway_topic
        flood_device = BHyveDevice(device)
        coordinator.data["devices"]["test-flood-123"] = {
            "device": flood_device,
            "history": [],
            "landscapes": {},
        }
        return BHyveBinarySensor(
            coordinator=coordinator,
            device=flood_device,
            description=BINARY_SENSOR_TYPES[0],
        )

    async def test_child_device_links_by_registry_id(self) -> None:
        """A flood sensor points at the bridge's device registry id."""
        coordinator = create_mock_coordinator({})
        coordinator.gateway_to_bridge = {"devices-1": "bridge-id-123"}
        coordinator.bridge_device_ids = {"bridge-id-123": "registry-id-abc"}

        with patch("custom_components.bhyve.VIA_DEVICE_ID_SUPPORTED", new=True):
            sensor = self._flood_sensor(coordinator, "devices-1")

        assert (
            device_info_value(sensor.device_info, "via_device_id") == "registry-id-abc"
        )
        assert device_info_value(sensor.device_info, "via_device") is None

    async def test_child_device_links_by_identifier_on_old_ha(self) -> None:
        """Before HA 2026.8 the link uses the deprecated via_device identifier."""
        coordinator = create_mock_coordinator({})
        coordinator.gateway_to_bridge = {"devices-1": "bridge-id-123"}
        coordinator.bridge_device_ids = {"bridge-id-123": "registry-id-abc"}

        with patch("custom_components.bhyve.VIA_DEVICE_ID_SUPPORTED", new=False):
            sensor = self._flood_sensor(coordinator, "devices-1")

        assert device_info_value(sensor.device_info, "via_device") == (
            "bhyve",
            "bridge-id-123",
        )
        assert device_info_value(sensor.device_info, "via_device_id") is None

    async def test_child_device_with_unregistered_bridge_has_no_link(self) -> None:
        """No link is set when the bridge is missing from the registry."""
        coordinator = create_mock_coordinator({})
        coordinator.gateway_to_bridge = {"devices-1": "bridge-id-123"}
        coordinator.bridge_device_ids = {}

        with patch("custom_components.bhyve.VIA_DEVICE_ID_SUPPORTED", new=True):
            sensor = self._flood_sensor(coordinator, "devices-1")

        assert device_info_value(sensor.device_info, "via_device_id") is None
        assert device_info_value(sensor.device_info, "via_device") is None

    async def test_bridge_device_has_no_via_device(self) -> None:
        """A bridge device does not link to itself."""
        bridge_device = BHyveDevice(
            {
                "id": "test-bridge-123",
                "name": "Wi-Fi Hub",
                "type": "bridge",
                "mac_address": "44:67:55:22:dc:60",
                "is_connected": True,
                "device_gateway_topic": "devices-1",
            }
        )
        coordinator = create_mock_coordinator(
            {
                "test-bridge-123": {
                    "device": bridge_device,
                    "history": [],
                    "landscapes": {},
                }
            }
        )
        coordinator.gateway_to_bridge = {"devices-1": "test-bridge-123"}
        coordinator.bridge_device_ids = {"test-bridge-123": "registry-id-abc"}

        description = BINARY_SENSOR_TYPES[3]
        sensor = BHyveBinarySensor(
            coordinator=coordinator, device=bridge_device, description=description
        )

        assert device_info_value(sensor.device_info, "via_device") is None
        assert device_info_value(sensor.device_info, "via_device_id") is None

    async def test_child_device_without_gateway_has_no_via_device(self) -> None:
        """A device without a gateway topic has no link."""
        coordinator = create_mock_coordinator({})

        sensor = self._flood_sensor(coordinator, None)

        assert device_info_value(sensor.device_info, "via_device") is None
        assert device_info_value(sensor.device_info, "via_device_id") is None

    async def test_device_info_logs_no_deprecation_warning(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """
        Linking a child device reads and sets no DeviceInfo like a mapping.

        Home Assistant 2026.12 logs a warning for each mapping-style use of a
        DeviceInfo. Older versions log nothing either way, so this guards
        current releases.
        """
        coordinator = create_mock_coordinator({})
        coordinator.gateway_to_bridge = {"devices-1": "bridge-id-123"}
        coordinator.bridge_device_ids = {"bridge-id-123": "registry-id-abc"}

        for supported in (True, False):
            with patch(
                "custom_components.bhyve.VIA_DEVICE_ID_SUPPORTED", new=supported
            ):
                self._flood_sensor(coordinator, "devices-1")

        assert "DeviceInfo" not in caplog.text
