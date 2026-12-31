"""Constants for the Refuel integration.

Author: Sascha Speidel
Created: 2026-12-31
"""

import logging
from typing import Final

DOMAIN: Final = "refuel"
LOGGER = logging.getLogger(__package__)

# Every vehicle is stored as a config subentry of this type.
SUBENTRY_TYPE_VEHICLE: Final = "vehicle"

# Keys of the vehicle subentry data.
CONF_ARCHIVED: Final = "archived"
CONF_CAPACITY: Final = "capacity"
CONF_ENERGY_TYPE: Final = "energy_type"
CONF_IMPORT_NAME: Final = "import_name"
CONF_INITIAL_ODOMETER: Final = "initial_odometer"
CONF_LICENSE_PLATE: Final = "license_plate"

# Sent with the coordinator as argument after every change of the log or a vehicle.
SIGNAL_UPDATED: Final = f"{DOMAIN}_updated"

STORAGE_KEY: Final = DOMAIN
STORAGE_KEY_PICTURES: Final = f"{DOMAIN}.pictures"
STORAGE_VERSION: Final = 1
