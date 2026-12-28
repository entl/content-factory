"""MP3 (MPEG audio layer III) frames, for joining files without re-encoding."""

from dataclasses import dataclass

# By version bits: 3 is MPEG-1, 2 is MPEG-2, 0 is MPEG-2.5.
_SAMPLE_RATES = {
    3: (44100, 48000, 32000),
    2: (22050, 24000, 16000),
    0: (11025, 12000, 8000),
}
# kbit/s by bitrate index 1 to 14.
_MPEG1_BITRATES = (32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320)
_MPEG2_BITRATES = (8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160)


@dataclass(frozen=True)
class Audio:
    frames: bytes  # audio frames only: no tags and no Xing/Info frame
    samples: int
    sample_rate: int
    channel_mode: int


@dataclass(frozen=True)
class _Header:
    length: int
    samples: int
    sample_rate: int
    channel_mode: int
    info_offsets: tuple[int, ...]  # where a Xing/Info header would start


def _header(data: bytes, start: int) -> _Header:
    head = data[start : start + 4]
    if len(head) < 4 or head[0] != 0xFF or head[1] & 0xE0 != 0xE0:
        raise ValueError("not an MP3 frame")
    version, layer = head[1] >> 3 & 3, head[1] >> 1 & 3
    bitrate_index, rate_index = head[2] >> 4, head[2] >> 2 & 3
    if version == 1 or layer != 1 or bitrate_index in (0, 15) or rate_index == 3:
        raise ValueError("not an MP3 frame")
    mpeg1 = version == 3
    bitrate = (_MPEG1_BITRATES if mpeg1 else _MPEG2_BITRATES)[bitrate_index - 1]
    sample_rate = _SAMPLE_RATES[version][rate_index]
    samples = 1152 if mpeg1 else 576
    padding = head[2] >> 1 & 1
    channel_mode = head[3] >> 6
    mono = channel_mode == 3
    side_info = (17 if mono else 32) if mpeg1 else (9 if mono else 17)
    has_crc = not head[1] & 1
    return _Header(
        length=samples // 8 * bitrate * 1000 // sample_rate + padding,
        samples=samples,
        sample_rate=sample_rate,
        channel_mode=channel_mode,
        info_offsets=(4 + side_info, 6 + side_info) if has_crc else (4 + side_info,),
    )


def _id3v2_length(data: bytes, start: int) -> int:
    """The length of an ID3v2 tag at `start`, or 0 if there is none."""
    head = data[start : start + 10]
    if len(head) < 10 or head[:3] != b"ID3":
        return 0
    size = 0
    for byte in head[6:]:
        size = size << 7 | byte & 0x7F
    footer = 10 if head[5] & 0x10 else 0
    return 10 + size + footer


def parse(data: bytes) -> Audio:
    """Split an MP3 file into its audio frames. Raises ValueError if it cannot."""
    start = 0
    while length := _id3v2_length(data, start):
        start += length
    end = len(data)
    if end - start >= 128 and data[end - 128 : end - 125] == b"TAG":  # ID3v1
        end -= 128

    frames = []
    samples = 0
    formats = set()
    first = True
    while start < end:
        header = _header(data, start)
        if start + header.length > end:
            raise ValueError("a cut-off MP3 frame")
        frame = data[start : start + header.length]
        start += header.length
        info = first and any(
            frame[offset : offset + 4] in (b"Xing", b"Info")
            for offset in header.info_offsets
        )
        first = False
        if info:
            continue
        frames.append(frame)
        samples += header.samples
        formats.add((header.sample_rate, header.channel_mode))
    if len(formats) != 1:
        raise ValueError("no audio frames, or frames of different formats")
    ((sample_rate, channel_mode),) = formats
    return Audio(b"".join(frames), samples, sample_rate, channel_mode)
