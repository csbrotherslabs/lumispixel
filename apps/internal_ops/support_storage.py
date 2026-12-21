"""Private support objects; existing B2 object keys are preserved."""
from pathlib import Path, PurePosixPath
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured, SuspiciousFileOperation
from django.core.files.storage import FileSystemStorage, Storage
from django.utils.deconstruct import deconstructible


@deconstructible
class SupportAttachmentStorage(Storage):
    def _name(self, name):
        name = str(name)
        path = PurePosixPath(name)
        if (not name.startswith("support-attachments/") or "\\" in name
                or ".." in path.parts or path.is_absolute() or len(path.parts) != 3):
            raise SuspiciousFileOperation("Invalid support attachment path.")
        return str(path)

    def backend(self):
        if settings.USER_UPLOAD_STORAGE_BACKEND == "b2":
            from apps.core.upload_storage import UploadB2Storage
            return UploadB2Storage(site=False)
        root = Path(settings.PRIVATE_MEDIA_ROOT).resolve()
        served_roots = [Path(settings.MEDIA_ROOT).resolve()]
        if settings.STATIC_ROOT:
            served_roots.append(Path(settings.STATIC_ROOT).resolve())
        if any(root == served or root.is_relative_to(served) for served in served_roots):
            raise ImproperlyConfigured("Support attachment storage must be outside public media and static files.")
        return FileSystemStorage(location=root, file_permissions_mode=0o600, directory_permissions_mode=0o700)

    def generate_filename(self, filename):
        # Do not let the host OS introduce Windows separators into object keys.
        return self._name(filename)

    def _open(self, name, mode="rb"):
        backend=self.backend()
        key=self._name(name)
        if isinstance(backend,FileSystemStorage):
            root=Path(backend.location).resolve()
            if not Path(backend.path(key)).resolve().is_relative_to(root):
                raise SuspiciousFileOperation("Invalid private attachment location.")
        return backend.open(key,mode)

    def _save(self, name, content):
        backend=self.backend()
        key=self._name(name)
        if isinstance(backend,FileSystemStorage):
            root=Path(backend.location).resolve()
            if not Path(backend.path(key)).resolve().is_relative_to(root):
                raise SuspiciousFileOperation("Invalid private attachment location.")
        return backend.save(key,content)

    def exists(self, name):
        return self.backend().exists(self._name(name))

    def size(self, name):
        return self.backend().size(self._name(name))

    def delete(self, name):
        return self.backend().delete(self._name(name))

    def url(self, name):
        # Never issue a bearer URL or a directly served media path.
        raise NotImplementedError("Use the authenticated support attachment download endpoint.")
