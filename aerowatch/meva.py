"""Read single clips out of the 26 GB MEVA UAV archive with HTTP range requests."""
from __future__ import annotations

import io
import json
import tarfile
import time

import requests

from aerowatch.config import DATA

ARCHIVE_URL = "https://mevadata-public-01.s3.amazonaws.com/uav-drop-01/meva-uav-drop-01.tar"
ARCHIVE_SIZE = 27840092160
INDEX_PATH = DATA / "meva_uav_index.json"

_session = requests.Session()


def fetch_range(start: int, length: int) -> bytes:
    headers = {"Range": f"bytes={start}-{start + length - 1}"}
    for attempt in range(5):
        try:
            response = _session.get(ARCHIVE_URL, headers=headers, timeout=60)
            if response.status_code != 206:
                raise IOError(f"Range request failed with HTTP {response.status_code}")
            return response.content
        except (requests.RequestException, IOError):
            if attempt == 4:
                raise
            time.sleep(1 + attempt)
    raise IOError("unreachable")


def archive_index() -> list[dict]:
    """Walk the tar headers once and remember where each clip lives."""
    if INDEX_PATH.exists():
        return json.loads(INDEX_PATH.read_text(encoding="utf-8"))
    members, offset, long_name = [], 0, None
    while offset + 512 <= ARCHIVE_SIZE:
        block = fetch_range(offset, 512)
        if not block.strip(b"\0"):
            break
        info = tarfile.TarInfo.frombuf(block, "utf-8", "replace")
        body = offset + 512
        if info.type in (tarfile.GNUTYPE_LONGNAME, tarfile.XHDTYPE):
            long_name = fetch_range(body, info.size).split(b"\0")[0].decode() if info.type == b"L" else None
        elif info.isreg():
            members.append({"name": long_name or info.name, "offset": body, "size": info.size})
            long_name = None
        offset = body + (info.size + 511) // 512 * 512
    INDEX_PATH.write_text(json.dumps(members, indent=1), encoding="utf-8")
    return members


class RemoteMember(io.RawIOBase):
    """Seekable, read-only view of one member inside the remote archive."""

    def __init__(self, member: dict, block: int = 1 << 19):
        self.base, self.size, self.block = member["offset"], member["size"], block
        self.pos = 0
        self.cache: dict[int, bytes] = {}

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, offset, whence=0):
        self.pos = {0: 0, 1: self.pos, 2: self.size}[whence] + offset
        return self.pos

    def _block(self, i: int) -> bytes:
        if i not in self.cache:
            if len(self.cache) > 128:
                self.cache.pop(next(iter(self.cache)))
            start = i * self.block
            self.cache[i] = fetch_range(self.base + start, min(self.block, self.size - start))
        return self.cache[i]

    def read(self, n=-1):
        if n < 0:
            n = self.size - self.pos
        n = max(0, min(n, self.size - self.pos))
        out = bytearray()
        while n:
            i, skip = divmod(self.pos, self.block)
            chunk = self._block(i)[skip:skip + n]
            out += chunk
            self.pos += len(chunk)
            n -= len(chunk)
        return bytes(out)

    def readinto(self, buffer):
        data = self.read(len(buffer))
        buffer[:len(data)] = data
        return len(data)


def fetch_parallel(start: int, length: int, chunk: int = 1 << 20, workers: int = 8) -> bytes:
    from concurrent.futures import ThreadPoolExecutor

    spans = [(start + i, min(chunk, length - i)) for i in range(0, length, chunk)]
    with ThreadPoolExecutor(workers) as ex:
        return b"".join(ex.map(lambda s: fetch_range(*s), spans))


class PrefetchedMember(RemoteMember):
    """RemoteMember that serves one pre-downloaded byte range from memory."""

    def __init__(self, member: dict):
        super().__init__(member, block=1 << 18)
        self.span_start, self.span = 0, b""

    def prefetch(self, start: int, length: int):
        self.span_start = start
        self.span = fetch_parallel(self.base + start, min(length, self.size - start))

    def read(self, n=-1):
        off = self.pos - self.span_start
        if n > 0 and 0 <= off < len(self.span):
            data = self.span[off:off + n]
            self.pos += len(data)
            return data
        return super().read(n)


def fetch_segment(member: dict, start: float, seconds: float, out_path) -> float:
    """Copy a short excerpt, without re-encoding, into a local mp4. Returns its start time."""
    import av

    remote = PrefetchedMember(member)
    with av.open(remote, buffer_size=1 << 16) as src:
        stream = src.streams.video[0]
        duration = src.duration / 1e6
        src.seek(int(start / stream.time_base), stream=stream, backward=True)
        packets = src.demux(stream)
        first = next(packets)
        if first.pos is not None:
            remote.prefetch(first.pos, int(member["size"] / duration * (seconds + 1.5) * 1.15))
        t0 = float(first.pts * stream.time_base)
        base = first.dts
        with av.open(str(out_path), "w") as dst:
            out = dst.add_stream_from_template(stream)

            def write(p):
                p.pts -= base
                p.dts -= base
                p.stream = out
                dst.mux(p)

            write(first)
            for p in packets:
                if p.dts is None or (p.dts - base) * stream.time_base > seconds:
                    break
                write(p)
    return t0


def sample_frames(member: dict, times: list[float], width: int | None = None):
    """Yield (seconds, BGR image) for the keyframe at or before each requested time."""
    import av

    with av.open(RemoteMember(member), buffer_size=1 << 16) as container:
        stream = container.streams.video[0]
        for t in times:
            container.seek(int(t / stream.time_base), stream=stream, backward=True)
            for packet in container.demux(stream):
                if not packet.is_keyframe:
                    continue
                # A fresh decoder per keyframe lets us flush it without reading ahead.
                decoder = av.CodecContext.create(stream.codec_context.name, "r")
                decoder.extradata = stream.codec_context.extradata
                frames = decoder.decode(packet) or decoder.decode(None)
                frame = frames[0]
                h = int(frame.height * width / frame.width) // 2 * 2 if width else frame.height
                image = frame.to_ndarray(format="bgr24", width=width or frame.width, height=h)
                yield float(packet.pts * stream.time_base), image
                break
