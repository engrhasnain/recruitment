"""Contact data adapter. A client instance plugs in the agency's own licensed provider here."""
from typing import Protocol

DIAL = {"GB": "+44", "US": "+1", "DE": "+49", "NL": "+31"}


class ContactData(Protocol):
    name: str
    def lookup(self, contact, country: str) -> dict | None: ...


class MockContactData:
    """Returns made-up numbers that cannot be dialled."""
    name = "Sample data provider (mock)"

    def lookup(self, contact, country):
        return {"phone": f"{DIAL[country]} 00 {800000 + contact.id}"}


contact_data = MockContactData()
