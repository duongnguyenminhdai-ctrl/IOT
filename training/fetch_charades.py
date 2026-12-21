"""Fetch the restricted Charades subset from AI2 directly to local ignored paths."""
import argparse
import csv
import hashlib
import io
import re
import struct
import time
import zipfile
import zlib
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import requests

ROOT = Path(__file__).resolve().parents[1] / 'datasets/door_behavior/raw_videos/public'
BASE = 'https://ai2-public-datasets.s3.amazonaws.com/charades/'
METADATA_HASH = 'c616913ef79c2ddde06d9c562eae57bb8901d459d7568a0d27bf09cbf33ae866'
VIDEO_URL = BASE + 'Charades_v1_480.zip'
ACTIONS = {'c006', 'c007', 'c008', 'c097', 'c140', 'c141'}


def metadata():
    path = ROOT / 'Charades.zip'
    data = path.read_bytes() if path.exists() else requests.get(BASE + path.name, timeout=60).content
    if hashlib.sha256(data).hexdigest() != METADATA_HASH:
        raise ValueError('Unexpected version of Charades.zip')
    if not path.exists():
        path.write_bytes(data)
    return zipfile.ZipFile(io.BytesIO(data))


def annotations(archive):
    events = defaultdict(list)
    for split in ('train', 'test'):
        with archive.open(f'Charades/Charades_v1_{split}.csv') as f:
            for row in csv.DictReader(io.TextIOWrapper(f, encoding='utf-8')):
                for action in row['actions'].split(';'):
                    fields = action.split()
                    if fields and fields[0] in ACTIONS:
                        key = row['id']
                        if not re.fullmatch('[A-Z0-9]{5}', key):
                            raise ValueError('Unexpected video ID')
                        events[key].append([key, split, row['subject'], *fields])
    if len(events) != 2663 or sum(map(len, events.values())) != 4612:
        raise ValueError('Unexpected subset size')
    return events


def read_range(start, end):
    for retry in range(4):
        try:
            with requests.get(VIDEO_URL, stream=True, timeout=60,
                              headers={'Range': f'bytes={start}-{end - 1}'}) as r:
                if r.status_code != 206 or not r.headers.get('Content-Range', '').startswith(
                        f'bytes {start}-{end - 1}/'):
                    raise OSError('AI2 did not return the requested range')
                data = r.content
                if len(data) != end - start:
                    raise OSError('Incomplete range')
                return data
        except OSError:
            if retry == 3:
                raise
            time.sleep(2 ** retry)


def video_index():
    response = requests.head(VIDEO_URL, timeout=30)
    response.raise_for_status()
    size = int(response.headers['Content-Length'])
    offset = max(0, size - 1800000)
    # zipfile interprets offsets relative to the supplied slice of the ZIP.
    with zipfile.ZipFile(io.BytesIO(read_range(offset, size))) as archive:
        return {Path(i.filename).stem: (offset + i.header_offset, i)
                for i in archive.infolist() if i.filename.endswith('.mp4')}


def download(path, start, info):
    if path.exists() and path.stat().st_size == info.file_size:
        if zlib.crc32(path.read_bytes()) == info.CRC:
            return
    # Local ZIP header: fixed 30 bytes followed by filename and extra fields.
    block = read_range(start, start + info.compress_size + 512)
    if block[:4] != b'PK\x03\x04':
        raise ValueError('Invalid local ZIP header')
    pos = 30 + sum(struct.unpack_from('<HH', block, 26))
    data = block[pos:pos + info.compress_size]
    if info.compress_type == zipfile.ZIP_DEFLATED:
        data = zlib.decompress(data, -15)
    elif info.compress_type != zipfile.ZIP_STORED:
        raise ValueError('Unknown compression')
    if len(data) != info.file_size or zlib.crc32(data) != info.CRC or b'ftyp' not in data[:32]:
        raise ValueError(f'Invalid MP4 or CRC mismatch for {path.name}')
    tmp = path.with_suffix('.part')
    tmp.write_bytes(data)
    tmp.replace(path)


def inventory(path, rows):
    v = cv2.VideoCapture(str(path))
    try:
        fps = v.get(cv2.CAP_PROP_FPS)
        n = int(v.get(cv2.CAP_PROP_FRAME_COUNT))
        if not (fps > 0 and n > 0 and v.read()[0] and v.set(cv2.CAP_PROP_POS_FRAMES, n-1) and v.read()[0]):
            raise ValueError(f'Decoding failed for {path.name}')
        return [*rows[0][:3], path.relative_to(ROOT).as_posix(), int(v.get(3)), int(v.get(4)),
                fps, n, round(n/fps, 3), ' '.join(sorted({r[3] for r in rows})), 1]
    finally:
        v.release()


def write_csv(path, header, rows):
    tmp = path.with_suffix('.tmp')
    with tmp.open('w', encoding='utf-8', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(header.split())
        writer.writerows(rows)
    tmp.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--accept-license', action='store_true')
    args = parser.parse_args()
    dest = ROOT / 'Charades'
    dest.mkdir(parents=True, exist_ok=True)
    with metadata() as archive:
        terms = archive.read('Charades/license.txt')
        (dest / 'license.txt').write_bytes(terms)
        if not args.accept_license:
            print(terms.decode('utf8'))
            return
        events = annotations(archive)
    folder = dest / 'door_480'
    folder.mkdir(exist_ok=True)
    files = video_index()

    def fetch(key):
        path = folder / (key + '.mp4')
        download(path, *files[key])
        return inventory(path, events[key])

    results = []
    with ThreadPoolExecutor(max_workers=5) as pool:
        for row in pool.map(fetch, sorted(events)):
            results.append(row)
            if len(results) % 100 == 0:
                print(len(results), '/', len(events), flush=True)
    write_csv(dest / 'door_events.csv', 'id split subject action start end',
              (r for group in events.values() for r in group))
    write_csv(dest / 'door_inventory.csv',
              'id split subject file width height fps frames seconds actions first_last_ok', results)
    print('Verified', len(results), 'videos')


if __name__ == '__main__':
    main()
