"""Java Edition NBT codec without filesystem dependencies."""

import gzip
import io
import struct

NUMBERS = {1: "b", 2: "h", 3: "i", 4: "q", 5: "f", 6: "d"}
ARRAYS = {11: "i", 12: "q"}
NBT_LIMIT = 16 << 20


class NbtReader:
    """Read a named compound from a bounded gzip or uncompressed NBT stream."""

    def __init__(self, data):
        self.stream = io.BytesIO(data)
        self.nodes = 0

    def take(self, n):
        data = self.stream.read(n)
        if len(data) != n:
            raise ValueError("Truncated NBT")
        return data

    def number(self, fmt):
        return struct.unpack(">" + fmt, self.take(struct.calcsize(">" + fmt)))[0]

    def string(self):
        raw = self.take(self.number("H")).replace(b"\xc0\x80", b"\0")
        # Java DataInput uses modified UTF-8, including UTF-16 surrogate pairs.
        value = raw.decode("utf-8", "surrogatepass")
        return value.encode("utf-16-be", "surrogatepass").decode("utf-16-be", "replace")

    def payload(self, tag, depth=0):
        self.nodes += 1
        if depth > 128 or self.nodes > 500000:
            raise ValueError("NBT complexity limit")
        if tag in NUMBERS:
            return self.number(NUMBERS[tag])
        if tag == 8:
            return self.string()
        if tag == 10:
            result = {}
            while child := self.number("B"):
                name = self.string()
                result[name] = self.payload(child, depth + 1)
            return result
        if tag in (7, 9, 11, 12):
            child = self.number("B") if tag == 9 else None
            count = self.number("i")
            if count < 0 or count > NBT_LIMIT:
                raise ValueError("Invalid NBT length")
            if tag == 7:
                return self.take(count)
            if tag == 9:
                if child > 12 or (child == 0 and count):
                    raise ValueError("Invalid NBT list")
                return [self.payload(child, depth + 1) for _ in range(count)]
            fmt = ARRAYS[tag]
            if count > 500000:
                raise ValueError("NBT array limit")
            return struct.unpack(f">{count}{fmt}", self.take(count * struct.calcsize(">" + fmt)))
        raise ValueError("Invalid NBT tag")

    def read(self):
        if self.stream.getvalue().startswith(b"\x1f\x8b"):
            with gzip.GzipFile(fileobj=self.stream) as gz:
                data = gz.read(NBT_LIMIT + 1)
            if len(data) > NBT_LIMIT:
                raise ValueError("Oversized level.dat")
            self.stream = io.BytesIO(data)
        if self.number("B") != 10:
            raise ValueError("Expected root compound")
        self.string()
        return self.payload(10)


class NbtWriter:
    """Encode named (tag id, value) entries; lists carry their element tag."""

    def __init__(self):
        self.stream = io.BytesIO()

    def number(self, fmt, value):
        self.stream.write(struct.pack(">" + fmt, value))

    def string(self, text):
        units = text.encode("utf-16-be", "surrogatepass")
        raw = "".join(chr(u) for (u,) in struct.iter_unpack(">H", units))
        data = raw.encode("utf-8", "surrogatepass").replace(b"\0", b"\xc0\x80")
        self.number("H", len(data))
        self.stream.write(data)

    def payload(self, tag, value):
        if tag in NUMBERS:
            self.number(NUMBERS[tag], value)
        elif tag == 8:
            self.string(value)
        elif tag == 10:
            for name, (child, item) in value.items():
                self.number("B", child)
                self.string(name)
                self.payload(child, item)
            self.number("B", 0)
        elif tag == 9:
            child, items = value
            self.number("B", child)
            self.number("i", len(items))
            for item in items:
                self.payload(child, item)
        elif tag in (7, 11, 12):
            self.number("i", len(value))
            data = bytes(value) if tag == 7 else struct.pack(f">{len(value)}{ARRAYS[tag]}", *value)
            self.stream.write(data)
        else:
            raise ValueError("Invalid NBT tag")

    def write(self, compound, compressed=True):
        self.stream = io.BytesIO()
        self.number("B", 10)
        self.string("")
        self.payload(10, compound)
        data = self.stream.getvalue()
        return gzip.compress(data) if compressed else data
