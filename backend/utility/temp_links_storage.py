from typing import TypedDict


class StorageValue(TypedDict):
    links: list[str]
    filename: str


storage: dict[str, StorageValue] = {}


def get_items() -> dict[str, StorageValue]:
    return storage


def get_item(uuid: str) -> StorageValue:
    return storage[uuid]


def add_item(uuid: str, item: StorageValue):
    for key, storage_item in storage.items():
        if storage_item["links"] == item["links"]:
            if storage_item["filename"] == item["filename"]:
                # Same links and filename: do nothing
                return

            # Same links but different filename: update existing entry
            storage[key] = item
            return

    # No matching links: create a new entry
    storage[uuid] = item
