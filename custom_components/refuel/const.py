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
# Every price that applies at a zone is stored as a config subentry of this type.
SUBENTRY_TYPE_STATION: Final = "station"
SUBENTRY_TYPE_ZONE_PRICE: Final = "zone_price"

# Keys of the vehicle subentry data.
CONF_ARCHIVED: Final = "archived"
CONF_CAPACITY: Final = "capacity"
CONF_ENERGY_TYPE: Final = "energy_type"
CONF_IMPORT_NAME: Final = "import_name"
CONF_INITIAL_ODOMETER: Final = "initial_odometer"
CONF_LICENSE_PLATE: Final = "license_plate"
CONF_USERS: Final = "users"
# Who gets messages about new suggestions, and how.
CONF_NOTIFY_ENTITIES: Final = "notify_entities"
CONF_NOTIFY_HOME_ASSISTANT: Final = "notify_home_assistant"
CONF_NOTIFY_USERS: Final = "notify_users"
# Mileage limit of a leased car. Either all of them are set or none.
CONF_LIMIT_DISTANCE: Final = "limit_distance"
CONF_LIMIT_END: Final = "limit_end"
CONF_LIMIT_ODOMETER: Final = "limit_odometer"
CONF_LIMIT_START: Final = "limit_start"
# Entities of the car, from any other integration.
CONF_CHARGING_ENTITY: Final = "charging_entity"
CONF_LEVEL_ENTITY: Final = "level_entity"
CONF_LOCATION_ENTITY: Final = "location_entity"
CONF_ODOMETER_ENTITY: Final = "odometer_entity"

# Keys of the zone price subentry data.
CONF_PRICE: Final = "price"

# Keys of the station subentry data. The sensors belong to any other integration.
CONF_DIESEL_PRICE_ENTITY: Final = "diesel_price_entity"
CONF_PETROL_PRICE_ENTITY: Final = "petrol_price_entity"

# Sent with the coordinator as argument after every change of the log or a vehicle.
SIGNAL_UPDATED: Final = f"{DOMAIN}_updated"
# Sent with the suggestion as argument when it is new, not when it changes.
SIGNAL_SUGGESTED: Final = f"{DOMAIN}_suggested"

STORAGE_KEY: Final = DOMAIN
STORAGE_KEY_CHARGING: Final = f"{DOMAIN}.charging"
STORAGE_KEY_PICTURES: Final = f"{DOMAIN}.pictures"
STORAGE_KEY_REMINDERS: Final = f"{DOMAIN}.reminders"
STORAGE_VERSION: Final = 1
