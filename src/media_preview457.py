"""Bounded, file-only previews for the downloads grid. Run outside the GUI thread."""
from itertools import islice
from time import monotonic

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QTransform


_FORMATS = 'mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi,mp3,wav,aac,flac,ogg'
_BYTES = 16 * 1024 * 1024
_PIXELS = 16_777_216
_FRAMES = 24
_CODEC = {'max_pixels': str(_PIXELS), 'threads': '1'}
_OPTIONS = {
    'format_whitelist': _FORMATS, 'protocol_whitelist': '', 'max_streams': '24',
    'probesize': '1048576', 'max_probe_packets': '64', 'analyzeduration': '300000',
}


class _Source:
    """Expose only the caller's handle, without a filename or a close method."""

    def __init__(self, stream, cancel):
        self.stream, self.cancel = stream, cancel
        self.deadline = monotonic() + 2
        self.remaining, self.seeks = _BYTES, 512

    def stopped(self):
        return (self.remaining <= 0 or self.seeks < 0 or monotonic() >= self.deadline
                or self.cancel is not None and self.cancel.is_set())

    def read(self, size):
        # PyAV can retry callbacks while probing. Return EOF on cancellation
        # instead of leaving a Python exception for each retry.
        if self.stopped() or size < 0:
            return b''
        try:
            data = self.stream.read(min(size, self.remaining))
        except (OSError, ValueError):
            self.remaining = 0
            return b''
        self.remaining -= len(data)
        return data

    def tell(self):
        return self.stream.tell()

    def seek(self, offset, whence=0):
        self.seeks -= 1
        if self.stopped():
            return -1
        try:
            return self.stream.seek(offset, whence)
        except (OSError, ValueError, OverflowError):
            self.seeks = -1
            return -1


def _no_external_io(*_):
    raise OSError


def _track(media, *, cover):
    from av.stream import Disposition

    if cover and not media.streams.audio:
        return None
    matches = []
    for stream in media.streams.video:
        flags = stream.disposition
        attached = bool(flags & Disposition.attached_pic)
        if flags & Disposition.timed_thumbnails or attached != cover:
            continue
        codec = stream.codec_context
        if not codec or (cover and codec.name not in ('png', 'mjpeg', 'bmp', 'webp')):
            continue
        if not _fits(codec):
            continue
        matches.append(stream)
    if cover:
        matches.sort(key=lambda s: s.metadata.get('comment') != 'Cover (front)')
    return matches[0] if matches else None


def _fits(frame):
    return (0 < frame.width <= 8192 and 0 < frame.height <= 8192
            and frame.width * frame.height <= _PIXELS)


def _image(frame):
    scale = min(1, 480 / max(frame.width, frame.height))
    width, height = max(1, round(frame.width * scale)), max(1, round(frame.height * scale))
    rgb = frame.reformat(width=width, height=height, format='rgba')
    plane = rgb.planes[0]
    # Detach from the decoder before crossing the worker/UI boundary.
    image = QImage(plane, width, height, plane.line_size, QImage.Format_RGBA8888).copy()
    if frame.rotation in (-90, 90, -180, 180):
        image = image.transformed(QTransform().rotate(-frame.rotation))
    return image


def _frames(media, stream, source, packets):
    # Count all packets, including those from other streams. Avoid scanning
    # the whole file when a track is missing packets or has long gaps.
    for packet in islice(media.demux(), packets):
        if source.stopped():
            return
        if packet.stream.index == stream.index and not packet.is_corrupt:
            yield from packet.decode()


def _decode(media, source, video):
    from av import time_base

    stream = _track(media, cover=not video)
    if stream is None:
        return None
    # The probe and the playback decoder have separate codec contexts.
    stream.codec_context.options = _CODEC.copy()
    if video and stream.time_base:
        # MKV/WebM often carry the duration only on the container.
        seconds = (stream.duration * stream.time_base if stream.duration
                   else (media.duration or 0) / time_base)
        if seconds > 3:
            offset = int(min(45, seconds / 3) / stream.time_base)
            media.seek((stream.start_time or 0) + offset, stream=stream)
    fallback = None
    frames = _frames(media, stream, source, 128 if video else 24)
    for frame in islice(frames, _FRAMES if video else 1):
        if source.stopped():
            return None
        if frame.is_corrupt or not _fits(frame):
            continue
        image = _image(frame)
        if image.isNull():
            continue
        if not video:
            return image
        sample = image.scaled(1, 1, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        if sample.pixelColor(0, 0).value() > 12:
            return image
        fallback = image
    return fallback


def preview(stream, video: bool, cancel=None) -> QImage | None:
    """Return a video frame or embedded cover. The caller owns the open stream."""
    import av

    source = _Source(stream, cancel)
    try:
        if source.seek(0) != 0:
            return None
        with av.open(source, mode='r', options=_CODEC, container_options=_OPTIONS,
                     timeout=1, io_open=_no_external_io) as media:
            if source.stopped():
                return None
            image = _decode(media, source, video)
        return None if source.stopped() else image
    except (av.FFmpegError, OSError, ValueError, EOFError, ArithmeticError, TypeError,
            AttributeError, RuntimeError, MemoryError, BufferError):
        return None
