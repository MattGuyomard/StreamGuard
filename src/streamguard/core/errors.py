"""Explicit engine errors. Messages must never contain OCR text or player names."""


class StreamGuardError(Exception):
    """Base class of all engine errors."""


class OcrUnavailableError(StreamGuardError):
    """The OCR backend cannot be loaded or executed."""


class ImageLoadError(StreamGuardError):
    """An input image cannot be read or decoded."""


class ConfigError(StreamGuardError):
    """The configuration file is invalid or has an unsupported version."""
