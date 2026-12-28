"""Domain errors. The API layer maps each one to an HTTP status."""


class AutoTorrentError(Exception):
    status_code = 500


class NotFoundError(AutoTorrentError):
    status_code = 404


class ConflictError(AutoTorrentError):
    status_code = 409


class InvalidInputError(AutoTorrentError):
    status_code = 422


class UpstreamError(AutoTorrentError):
    """qBittorrent, TMDB or a torrent source failed or returned nonsense."""

    status_code = 502


class TranscodeError(AutoTorrentError):
    status_code = 500
