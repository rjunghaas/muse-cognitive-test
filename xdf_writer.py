import struct
import io
from datetime import datetime


def _write_varlen_int(f, value):
    """
    Write XDF variable-length integer.
    pyxdf only supports 1, 4, or 8 byte encodings — never 2.
    """
    if value < 256:
        f.write(b'\x01')
        f.write(struct.pack('<B', value))
    elif value < 4294967296:
        f.write(b'\x04')
        f.write(struct.pack('<I', value))
    else:
        f.write(b'\x08')
        f.write(struct.pack('<Q', value))


def _write_chunk(f, tag, content_bytes):
    """
    XDF chunk structure: [length (varlen)] [tag (2 bytes)] [content]
    length = 2 (tag) + len(content_bytes)
    """
    tag_bytes = struct.pack('<H', tag)
    _write_varlen_int(f, 2 + len(content_bytes))  # length includes tag
    f.write(tag_bytes)                             # tag after length
    f.write(content_bytes)                         # then content
    f.flush()


class XDFWriter:
    def __init__(self, filename):
        self.f = open(filename, 'wb')
        self.streams = {}
        self.first_timestamps = {}
        self.last_timestamps = {}
        self.sample_counts = {}
        self._write_file_header()

    def _write_file_header(self):
        """Write magic bytes and file header chunk (tag=1)"""
        self.f.write(b'XDF:')
        xml = ('<?xml version="1.0"?>'
               '<info>'
               '<version>1.0</version>'
               '</info>')
        _write_chunk(self.f, 1, xml.encode('utf-8'))

    def add_stream(self, stream_id, name, stream_type, channel_count,
                   nominal_srate, channel_format, source_id):
        """Register a stream and write its header chunk (tag=2)"""
        self.streams[stream_id] = {
            'channel_count': channel_count,
            'channel_format': channel_format,
            'nominal_srate': nominal_srate
        }
        self.first_timestamps[stream_id] = None
        self.last_timestamps[stream_id] = None
        self.sample_counts[stream_id] = 0

        xml = (f'<?xml version="1.0"?>'
               f'<info>'
               f'<name>{name}</name>'
               f'<type>{stream_type}</type>'
               f'<channel_count>{channel_count}</channel_count>'
               f'<nominal_srate>{nominal_srate}</nominal_srate>'
               f'<channel_format>{channel_format}</channel_format>'
               f'<source_id>{source_id}</source_id>'
               f'<stream_id>{stream_id}</stream_id>'
               f'</info>')

        # content = stream_id (4 bytes) + xml
        content = struct.pack('<I', stream_id) + xml.encode('utf-8')
        _write_chunk(self.f, 2, content)
        return stream_id

    def write_samples(self, stream_id, timestamps, samples):
        """Write a batch of samples for a stream (tag=3)"""
        if not timestamps:
            return

        stream = self.streams[stream_id]
        fmt = stream['channel_format']

        self.sample_counts[stream_id] += len(timestamps)
        if self.first_timestamps[stream_id] is None:
            self.first_timestamps[stream_id] = timestamps[0]
        self.last_timestamps[stream_id] = timestamps[-1]

        # Build content: stream_id + num_samples (varlen) + sample data
        buf = io.BytesIO()
        buf.write(struct.pack('<I', stream_id))
        _write_varlen_int(buf, len(timestamps))

        for ts, sample in zip(timestamps, samples):
            # 0x08 = timestamp present, followed by double
            buf.write(struct.pack('<Bd', 0x08, ts))

            if fmt == 'string':
                for val in sample:
                    encoded = str(val).encode('utf-8')
                    _write_varlen_int(buf, len(encoded))  # correct
                    buf.write(encoded)
            else:
                for val in sample:
                    buf.write(struct.pack('<f', float(val)))

        _write_chunk(self.f, 3, buf.getvalue())

    def close(self):
        """Write stream footers (tag=6) and close the file"""
        for stream_id in self.streams:
            first = self.first_timestamps[stream_id] or 0.0
            last = self.last_timestamps[stream_id] or 0.0
            count = self.sample_counts[stream_id]

            xml = (f'<?xml version="1.0"?>'
                   f'<info>'
                   f'<first_timestamp>{first}</first_timestamp>'
                   f'<last_timestamp>{last}</last_timestamp>'
                   f'<sample_count>{count}</sample_count>'
                   f'</info>')

            # content = stream_id (4 bytes) + xml
            content = struct.pack('<I', stream_id) + xml.encode('utf-8')
            _write_chunk(self.f, 6, content)

        self.f.close()