"""
Configuration for Edge Gateway
"""

from dataclasses import dataclass
from typing import Optional


@dataclass
class Settings:
    """Gateway configuration settings"""
    
    # Gateway identification
    gateway_id: str = "GW-CARD-07"
    machine_id: str = "CARD-07"
    mill_id: str = "MILL-001"
    dept_id: str = "CARD"
    
    # Operator context
    operator_id: str = "OP-001"
    shift: str = "B"
    current_lot_id: str = "C-2026-0622-014"
    
    # Scale configuration
    scale_interface: str = "simulated"  # rs232, usb, ble, wifi, simulated
    scale_port: str = "COM3"
    scale_baudrate: int = 9600
    scale_brand: str = "Mettler"
    scale_model: str = "MS3002"
    scale_serial: str = "B23001"
    nominal_g: float = 38.30
    
    # Stable reading filter
    stable_window_ms: int = 800
    stable_tolerance_g: float = 0.01
    min_weight_g: float = 0.0
    
    # MQTT configuration
    mqtt_broker: str = "localhost"
    mqtt_port: int = 1883
    mqtt_use_tls: bool = False
    mqtt_ca_cert: Optional[str] = None
    mqtt_client_cert: Optional[str] = None
    mqtt_client_key: Optional[str] = None
    
    # BLE configuration
    ble_device_address: str = "00:11:22:33:44:55"
    
    # Local storage
    local_db_path: str = "data/gateway_local.db"
    store_forward_enabled: bool = True
    max_offline_samples: int = 1000