import os

from django.conf import settings
from django.core.files.storage import FileSystemStorage


class PrivateMediaStorage(FileSystemStorage):
    """Stores files outside MEDIA_ROOT so they can never be served by URL.

    The folder is read from settings.PRIVATE_MEDIA_ROOT on every use
    (not cached), so tests can point it to a temporary folder.
    """

    @property
    def base_location(self):
        return settings.PRIVATE_MEDIA_ROOT

    @property
    def location(self):
        return os.path.abspath(self.base_location)

    def url(self, name):
        raise ValueError("Private files have no public URL.")
