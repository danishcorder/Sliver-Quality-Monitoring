#!/usr/bin/env python3
"""
Edge Gateway - Scale Driver Service
Reads weight from digital balance via RS232/USB/BLE/WiFi/Ethernet
Applies stable-reading filter and publishes to MQTT
"""

import asyncio
import json
import logging
import signal
import sys
from datetime import datetime
from typing import Optional
from dataclasses import dataclass, asdict
from collections import deque
import time
from typing import Any, Optional

# Serial communication
import serial
import serial.tools.list_ports

# Bluetooth
try:
    from bleak import BleakClient
    BLE_AVAILABLE = True
except ImportError:
    BLE_AVAILABLE = False

# MQTT
import paho.mqtt.client as mqtt

# Configuration
from config import Settings

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


@dataclass
class WeightSample:
    """Single weight reading from scale"""
    timestamp: float
    weight_g: float
    stable: bool = False


@dataclass
class ScaleConfig:
    """Scale configuration"""
    port: str
    baudrate: int
    interface: str  # rs232, usb, ble, wifi
    brand: str
    model: str
    stable_window_ms: int = 800
    stable_tolerance_g: float = 0.01
    min_weight_g: float = 0.0


class StableReadingFilter:
    """
    Ensures weight is stable before accepting sample.
    Requires weight to be within tolerance for specified time window.
    """

    def __init__(self, window_ms: int = 800, tolerance_g: float = 0.01):
        self.window_ms = window_ms
        self.tolerance_g = tolerance_g
        self.samples: deque = deque(maxlen=100)
        self.last_stable_weight: Optional[float] = None
        self.last_stable_time: Optional[float] = None

    def add_sample(self, weight_g: float) -> bool:
        """
        Add weight sample and check if stable.
        Returns True if stable reading achieved.
        """
        now = time.time() * 1000  # milliseconds
        self.samples.append(WeightSample(now, weight_g))

        # Remove old samples outside window
        while self.samples and (now - self.samples[0].timestamp) > self.window_ms:
            self.samples.popleft()

        # Need at least 8 samples in window
        if len(self.samples) < 8:
            return False

        # Check if all samples in window are within tolerance
        weights = [s.weight_g for s in self.samples]
        weight_range = max(weights) - min(weights)

        if weight_range <= self.tolerance_g:
            # Stable! Calculate average
            avg_weight = sum(weights) / len(weights)
            self.last_stable_weight = avg_weight
            self.last_stable_time = now
            logger.info(f"Stable reading: {avg_weight:.3f}g (range: {weight_range:.4f}g)")
            return True

        return False

    def reset(self):
        """Reset filter (e.g., after sample taken)"""
        self.samples.clear()
        self.last_stable_weight = None
        self.last_stable_time = None


class ScaleDriver:
    """Base class for scale drivers"""

    def __init__(self, config: ScaleConfig):
        self.config = config
        self.stable_filter = StableReadingFilter(
            config.stable_window_ms,
            config.stable_tolerance_g
        )
        self.running = False
        self.last_weight: Optional[float] = None

    async def read_weight(self) -> Optional[float]:
        """Read current weight from scale. Override in subclass."""
        raise NotImplementedError

    async def start(self):
        """Start reading from scale"""
        self.running = True
        logger.info(f"Starting scale driver: {self.config.brand} {self.config.model}")

    async def stop(self):
        """Stop reading from scale"""
        self.running = False
        logger.info("Stopping scale driver")

    def is_stable(self) -> bool:
        """Check if current reading is stable"""
        if self.last_weight is None:
            return False
        return self.stable_filter.add_sample(self.last_weight)


class RS232ScaleDriver(ScaleDriver):
    """RS232/USB Serial Scale Driver"""

    def __init__(self, config: ScaleConfig):
        super().__init__(config)
        self.serial_connection: Optional[serial.Serial] = None

    async def start(self):
        await super().start()
        try:
            self.serial_connection = serial.Serial(
                port=self.config.port,
                baudrate=self.config.baudrate,
                bytesize=serial.EIGHTBITS,
                parity=serial.PARITY_NONE,
                stopbits=serial.STOPBITS_ONE,
                timeout=1
            )
            logger.info(f"Connected to scale on {self.config.port}")
        except Exception as e:
            logger.error(f"Failed to connect to scale: {e}")
            raise

    async def read_weight(self) -> Optional[float]:
        """Read weight from serial port"""
        if not self.serial_connection or not self.serial_connection.is_open:
            return None

        try:
            # Read line from scale
            line = self.serial_connection.readline().decode('ascii', errors='ignore').strip()

            if not line:
                return None

            # Parse weight (format depends on scale brand)
            weight = self._parse_weight(line)
            if weight is not None:
                self.last_weight = weight

            return weight

        except Exception as e:
            logger.error(f"Error reading from scale: {e}")
            return None

    def _parse_weight(self, line: str) -> Optional[float]:
        """Parse weight from scale output format"""
        try:
            # Mettler/Sartorius SICS format: "S S   38.42 g"
            if line.startswith('S S') or line.startswith('S'):
                parts = line.split()
                for part in parts:
                    try:
                        weight = float(part)
                        if 0 < weight < 10000:  # Reasonable range
                            return weight
                    except ValueError:
                        continue

            # Essae format: "38.42"
            try:
                weight = float(line)
                if 0 < weight < 10000:
                    return weight
            except ValueError:
                pass

            # Generic: find first number
            import re
            match = re.search(r'[-+]?\d+\.?\d*', line)
            if match:
                weight = float(match.group())
                if 0 < weight < 10000:
                    return weight

            return None

        except Exception as e:
            logger.debug(f"Could not parse weight from: {line}")
            return None

    async def stop(self):
        if self.serial_connection and self.serial_connection.is_open:
            self.serial_connection.close()
        await super().stop()


class BLEScaleDriver(ScaleDriver):
    """Bluetooth Low Energy Scale Driver"""

    def __init__(self, config: ScaleConfig, device_address: str):
        super().__init__(config)
        self.device_address = device_address
        self.client: Optional[Any] = None
        self.weight_characteristic = "00002a9c-0000-1000-8000-00805f9b34fb"  # Standard Weight Scale

    async def start(self):
        if not BLE_AVAILABLE:
            raise RuntimeError("BLE not available. Install bleak library.")

        await super().start()

        try:
            self.client = BleakClient(self.device_address)
            await self.client.connect()
            logger.info(f"Connected to BLE scale: {self.device_address}")

            # Enable notifications
            await self.client.start_notify(
                self.weight_characteristic,
                self._notification_handler
            )

        except Exception as e:
            logger.error(f"Failed to connect to BLE scale: {e}")
            raise

    def _notification_handler(self, sender: int, data: bytearray):
        """Handle BLE notification with weight data"""
        # Parse weight from BLE data (format depends on scale)
        # Typically: 2 bytes for flags, 2 bytes for weight, 1 byte for unit
        if len(data) >= 4:
            weight_bytes = data[2:4]
            weight = int.from_bytes(weight_bytes, byteorder='little') / 100.0
            self.last_weight = weight

    async def read_weight(self) -> Optional[float]:
        """Read current weight (from last notification)"""
        return self.last_weight

    async def stop(self):
        if self.client:
            await self.client.stop_notify(self.weight_characteristic)
            await self.client.disconnect()
        await super().stop()


class MQTTPublisher:
    """Publishes samples to MQTT broker"""

    def __init__(self, config: Settings):
        self.config = config
        self.client: Optional[mqtt.Client] = None
        self.connected = False

    def on_connect(self, client, userdata, flags, rc):
        """MQTT connection callback"""
        if rc == 0:
            self.connected = True
            logger.info(f"Connected to MQTT broker: {self.config.mqtt_broker}")
        else:
            logger.error(f"MQTT connection failed with code {rc}")

    def on_disconnect(self, client, userdata, rc):
        """MQTT disconnection callback"""
        self.connected = False
        if rc != 0:
            logger.warning(f"MQTT disconnected unexpectedly: {rc}")

    def on_publish(self, client, userdata, mid):
        """MQTT publish callback"""
        logger.debug(f"Message {mid} published successfully")

    def connect(self):
        """Connect to MQTT broker"""
        try:
            self.client = mqtt.Client(client_id=self.config.gateway_id)
            self.client.on_connect = self.on_connect
            self.client.on_disconnect = self.on_disconnect
            self.client.on_publish = self.on_publish

            # TLS configuration
            if self.config.mqtt_use_tls:
                self.client.tls_set(
                    ca_certs=self.config.mqtt_ca_cert,
                    certfile=self.config.mqtt_client_cert,
                    keyfile=self.config.mqtt_client_key
                )

            # Connect
            self.client.connect(
                self.config.mqtt_broker,
                self.config.mqtt_port,
                keepalive=60
            )

            # Start loop in background thread
            self.client.loop_start()

            # Wait for connection
            timeout = 10
            start = time.time()
            while not self.connected and (time.time() - start) < timeout:
                time.sleep(0.1)

            if not self.connected:
                raise RuntimeError("MQTT connection timeout")

        except Exception as e:
            logger.error(f"Failed to connect to MQTT broker: {e}")
            raise

    def publish_sample(self, sample_data: dict) -> bool:
        """Publish sample to MQTT broker"""
        if not self.connected or not self.client:
            logger.warning("MQTT not connected, cannot publish")
            return False

        try:
            topic = f"mill/{self.config.mill_id}/dept/{self.config.dept_id}/machine/{self.config.machine_id}/sample"

            payload = json.dumps(sample_data)

            result = self.client.publish(
                topic,
                payload=payload,
                qos=1,  # At least once delivery
                retain=False
            )

            # Wait for publish to complete
            result.wait_for_publish()

            if result.rc == mqtt.MQTT_ERR_SUCCESS:
                logger.debug(f"Published sample: {sample_data['sample_id']}")
                return True
            else:
                logger.error(f"Failed to publish: {result.rc}")
                return False

        except Exception as e:
            logger.error(f"Error publishing sample: {e}")
            return False

    def publish_status(self, status_data: dict) -> bool:
        """Publish gateway status"""
        if not self.connected or not self.client:
            return False

        try:
            topic = f"mill/{self.config.mill_id}/dept/{self.config.dept_id}/machine/{self.config.machine_id}/status"
            payload = json.dumps(status_data)

            result = self.client.publish(topic, payload=payload, qos=0)
            return result.rc == mqtt.MQTT_ERR_SUCCESS

        except Exception as e:
            logger.error(f"Error publishing status: {e}")
            return False

    def disconnect(self):
        """Disconnect from MQTT broker"""
        if self.client:
            self.client.loop_stop()
            self.client.disconnect()
            self.connected = False


class SampleManager:
    """Manages sample creation and validation"""

    def __init__(self, config: Settings):
        self.config = config
        self.sample_counter = 0

    def create_sample(self, weight_g: float, stable_ms: int) -> dict:
        """Create sample data packet"""
        self.sample_counter += 1

        # Generate ULID-like sample ID
        sample_id = self._generate_sample_id()

        sample = {
            "sample_id": sample_id,
            "lot_id": self.config.current_lot_id,
            "machine_id": self.config.machine_id,
            "operator_id": self.config.operator_id,
            "shift": self.config.shift,
            "weight_g": round(weight_g, 3),
            "nominal_g": self.config.nominal_g,
            "ts": datetime.utcnow().isoformat() + "Z",
            "scale": {
                "brand": self.config.scale_brand,
                "model": self.config.scale_model,
                "serial": self.config.scale_serial
            },
            "stable_ms": stable_ms,
            "gateway_id": self.config.gateway_id
        }

        return sample

    def _generate_sample_id(self) -> str:
        """Generate unique sample ID (ULID-like)"""
        # Simple implementation using timestamp + counter
        timestamp = int(time.time() * 1000)
        counter = self.sample_counter % 10000
        return f"{timestamp:013x}{counter:04x}".upper()

    def validate_sample(self, weight_g: float) -> tuple[bool, Optional[str]]:
        """Validate sample weight"""
        nominal = self.config.nominal_g

        # Check minimum weight
        if weight_g < 0.5 * nominal:
            return False, f"Weight {weight_g:.2f}g too low (min: {0.5 * nominal:.2f}g)"

        # Check maximum weight
        if weight_g > 1.5 * nominal:
            return False, f"Weight {weight_g:.2f}g too high (max: {1.5 * nominal:.2f}g)"

        return True, None


class EdgeGateway:
    """Main Edge Gateway application"""

    def __init__(self):
        self.config = Settings()
        self.scale_driver: Optional[ScaleDriver] = None
        self.mqtt_publisher: Optional[MQTTPublisher] = None
        self.sample_manager: Optional[SampleManager] = None
        self.running = False

        # Setup signal handlers for graceful shutdown
        signal.signal(signal.SIGINT, self._signal_handler)
        signal.signal(signal.SIGTERM, self._signal_handler)

    def _signal_handler(self, signum, frame):
        """Handle shutdown signals"""
        logger.info(f"Received signal {signum}, shutting down...")
        self.running = False

    def _create_scale_driver(self) -> ScaleDriver:
        """Create appropriate scale driver based on configuration"""
        interface = self.config.scale_interface.lower()

        if interface in ['rs232', 'usb', 'serial']:
            return RS232ScaleDriver(ScaleConfig(
                port=self.config.scale_port,
                baudrate=self.config.scale_baudrate,
                interface=interface,
                brand=self.config.scale_brand,
                model=self.config.scale_model
            ))

        elif interface == 'ble':
            if not BLE_AVAILABLE:
                raise RuntimeError("BLE not available")
            return BLEScaleDriver(
                ScaleConfig(
                    port="",
                    baudrate=0,
                    interface=interface,
                    brand=self.config.scale_brand,
                    model=self.config.scale_model
                ),
                device_address=self.config.ble_device_address
            )

        else:
            raise ValueError(f"Unsupported interface: {interface}")

    async def start(self):
        """Start edge gateway"""
        logger.info("Starting Edge Gateway...")
        logger.info(f"Gateway ID: {self.config.gateway_id}")
        logger.info(f"Machine: {self.config.machine_id}")
        logger.info(f"Department: {self.config.dept_id}")

        try:
            # Initialize components
            self.scale_driver = self._create_scale_driver()
            self.mqtt_publisher = MQTTPublisher(self.config)
            self.sample_manager = SampleManager(self.config)

            # Connect to scale
            await self.scale_driver.start()

            # Connect to MQTT broker
            self.mqtt_publisher.connect()

            # Publish online status
            self.mqtt_publisher.publish_status({
                "status": "online",
                "gateway_id": self.config.gateway_id,
                "machine_id": self.config.machine_id,
                "timestamp": datetime.utcnow().isoformat() + "Z",
                "version": "1.0.0"
            })

            self.running = True
            logger.info("Edge Gateway started successfully")

            # Main loop
            await self._main_loop()

        except Exception as e:
            logger.error(f"Failed to start gateway: {e}", exc_info=True)
            raise

    async def _main_loop(self):
        """Main processing loop"""
        logger.info("Entering main loop...")

        last_status_time = time.time()

        while self.running:
            try:
                # Read weight from scale
                weight = await self.scale_driver.read_weight()

                if weight is not None:
                    # Check if stable
                    if self.scale_driver.is_stable():
                        # Validate weight
                        valid, error_msg = self.sample_manager.validate_sample(weight)

                        if valid:
                            # Calculate stable time
                            stable_ms = int(
                                time.time() * 1000 -
                                self.scale_driver.stable_filter.last_stable_time
                            )

                            # Create sample
                            sample = self.sample_manager.create_sample(weight, stable_ms)

                            # Publish to MQTT
                            success = self.mqtt_publisher.publish_sample(sample)

                            if success:
                                logger.info(
                                    f"Sample {sample['sample_id']}: "
                                    f"{weight:.3f}g - Published"
                                )
                            else:
                                logger.error("Failed to publish sample")

                            # Reset filter for next sample
                            self.scale_driver.stable_filter.reset()

                        else:
                            logger.warning(f"Invalid sample: {error_msg}")
                            # TODO: Send alert to operator screen

                # Publish heartbeat every 30 seconds
                current_time = time.time()
                if current_time - last_status_time > 30:
                    self.mqtt_publisher.publish_status({
                        "status": "online",
                        "gateway_id": self.config.gateway_id,
                        "machine_id": self.config.machine_id,
                        "timestamp": datetime.utcnow().isoformat() + "Z",
                        "uptime_seconds": int(current_time - self.start_time)
                    })
                    last_status_time = current_time

                # Small delay to prevent CPU spinning
                await asyncio.sleep(0.05)  # 50ms = 20 readings per second

            except Exception as e:
                logger.error(f"Error in main loop: {e}", exc_info=True)
                await asyncio.sleep(1)

    async def stop(self):
        """Stop edge gateway"""
        logger.info("Stopping Edge Gateway...")
        self.running = False

        if self.scale_driver:
            await self.scale_driver.stop()

        if self.mqtt_publisher:
            # Publish offline status
            self.mqtt_publisher.publish_status({
                "status": "offline",
                "gateway_id": self.config.gateway_id,
                "machine_id": self.config.machine_id,
                "timestamp": datetime.utcnow().isoformat() + "Z"
            })
            self.mqtt_publisher.disconnect()

        logger.info("Edge Gateway stopped")


async def main():
    """Main entry point"""
    gateway = EdgeGateway()
    gateway.start_time = time.time()

    try:
        await gateway.start()
    except KeyboardInterrupt:
        logger.info("Keyboard interrupt received")
    except Exception as e:
        logger.error(f"Fatal error: {e}", exc_info=True)
        sys.exit(1)
    finally:
        await gateway.stop()


if __name__ == "__main__":
    asyncio.run(main())