"""
app/utils/file_validator.py
Checks an upload before anything else touches it: extension, size and
file signature ("magic bytes"), so a renamed .exe cannot pass as a PDF.
"""
import io
import zipfile

from app.config import settings

SIGNATURES = {
    ".pdf": [b"%PDF-"],
    ".docx": [b"PK\x03\x04"],
    ".png": [b"\x89PNG\r\n\x1a\n"],
    ".jpg": [b"\xff\xd8\xff"],
    ".jpeg": [b"\xff\xd8\xff"],
    ".tif": [b"II*\x00", b"MM\x00*"],
    ".tiff": [b"II*\x00", b"MM\x00*"],
}


class FileValidationError(ValueError):
    pass


def upload_limits() -> tuple[set[str], int]:
    """Formats and size an administrator allows (Settings -> Policy), never beyond the server's own limits
    (ALLOWED_EXTENSIONS, MAX_UPLOAD_MB in .env)."""
    try:
        from app.services.policy import get_policy
        p = get_policy()
        return (set(p.allowed_formats) & settings.allowed_ext) or settings.allowed_ext, min(p.max_upload_mb,
                                                                                           settings.max_upload_mb)
    except Exception:  # noqa: BLE001 - never block uploads because the settings could not be read
        return settings.allowed_ext, settings.max_upload_mb


def validate_upload(filename: str, data: bytes) -> str:
    """Return the normalised extension or raise FileValidationError with a message for the user."""
    name = (filename or "").strip()
    if not name or "." not in name:
        raise FileValidationError("The file has no extension. Upload a PDF, DOCX or image.")
    ext = "." + name.rsplit(".", 1)[-1].lower()
    formats, max_mb = upload_limits()
    if ext not in formats:
        allowed = ", ".join(sorted(e.lstrip(".").upper() for e in formats))
        raise FileValidationError(f"{ext.lstrip('.').upper()} files are not supported. Allowed: {allowed}.")
    if not data:
        raise FileValidationError("The file is empty.")
    if len(data) > max_mb * 1024 * 1024:
        raise FileValidationError(f"The file is {len(data) / 1048576:.1f} MB. The limit is {max_mb} MB.")
    if not any(data.startswith(sig) for sig in SIGNATURES.get(ext, [b""])):
        raise FileValidationError(f"The file content does not look like a real {ext.lstrip('.').upper()} file.")
    if ext == ".docx":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                if "word/document.xml" not in z.namelist():
                    raise FileValidationError("This .docx file is damaged or is not a Word document.")
        except zipfile.BadZipFile as e:
            raise FileValidationError("This .docx file is damaged or is not a Word document.") from e
    return ext
