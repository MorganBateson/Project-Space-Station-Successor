"""Read-only access to a standard 35-track D64 image."""


class DiskError(Exception):
    pass


def _sectors(track):
    return 21 if track < 18 else 19 if track < 25 else 18 if track < 31 else 17


class D64:
    def __init__(self, path):
        with open(path, "rb") as handle:
            self.data = handle.read()
        if len(self.data) not in (174848, 175531):
            raise DiskError("not a 35-track D64 image")

    def sector(self, track, sector):
        if not 1 <= track <= 35 or not 0 <= sector < _sectors(track):
            raise DiskError("invalid track/sector %d/%d" % (track, sector))
        offset = (sum(_sectors(t) for t in range(1, track)) + sector) * 256
        return self.data[offset:offset + 256]

    def chain(self, track, sector):
        seen, out = set(), b""
        while track:
            if (track, sector) in seen:
                raise DiskError("sector chain loops at %d/%d" % (track, sector))
            seen.add((track, sector))
            block = self.sector(track, sector)
            track, sector = block[0], block[1]
            out += block[2:] if track else block[2:sector + 1]
        return out

    def directory(self):
        entries, track, sector, seen = [], 18, 1, set()
        while track and (track, sector) not in seen:
            seen.add((track, sector))
            block = self.sector(track, sector)
            for i in range(0, 256, 32):
                entry = block[i:i + 32]
                if entry[2] & 0x0F:
                    entries.append({
                        "name": entry[5:21].rstrip(b"\xa0").decode("latin1"),
                        "type": entry[2] & 0x0F, "track": entry[3], "sector": entry[4],
                        "blocks": entry[30] | entry[31] << 8})
            track, sector = block[0], block[1]
        return entries

    def program(self, name):
        """Return (load address, body) of a PRG file."""
        for entry in self.directory():
            if entry["name"] == name:
                raw = self.chain(entry["track"], entry["sector"])
                return raw[0] | raw[1] << 8, raw[2:]
        raise DiskError("file %r not found" % name)
