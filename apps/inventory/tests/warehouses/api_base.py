from rest_framework.test import APIClient

from .base import ADDRESS


def client_for(user=None):
    client = APIClient()
    if user is not None:
        client.force_authenticate(user=user)
    return client


def payload(name="Main", **over):
    return {"name": name, **ADDRESS, "postal_code": "", **over}