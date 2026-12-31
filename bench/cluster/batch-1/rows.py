"""rows.py STORE...: how many papers each segment of these stores holds. That decides what some searches cost: joins lay out the lists of a beginning together only above a number of papers (group_after in index/snapshot.blood)."""
import glob, os, struct, sys
for store in sys.argv[1:]:
    told = []
    for path in sorted(glob.glob(store + "/data/indexes/0/*.seg"), key=lambda p: -os.path.getsize(p)):
        # The footer says where the records start and end, and the number before their end where their table is. It begins with the count.
        with open(path, "rb") as f:
            f.seek(-40, 2)
            records, columns, _, _, tag = struct.unpack("<QQQQ8s", f.read(40))
            if tag not in (b"SIC.N9.6", b"SIC.S9.6"):
                sys.exit(f"{path} has another shape, {tag}")
            f.seek(columns - 8)
            f.seek(records + struct.unpack("<Q", f.read(8))[0])
            told.append(struct.unpack("<Q", f.read(8))[0] & (1 << 63) - 1)
    print(f"papers in each segment, {os.path.basename(os.path.dirname(store))}: {' + '.join(f'{n:,}' for n in told)} = {sum(told):,}")
