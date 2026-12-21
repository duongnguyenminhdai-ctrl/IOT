"""Audit tracking coverage, without inventing door labels for CAVIAR."""
import argparse
import csv
import cv2
from pathlib import Path

import numpy as np

from training.public_pose import Extractor, OUT, RAW, STEPS, frames, read


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--size', type=int, choices=[416, 832], default=832)
    size = parser.parse_args().size
    OUT.mkdir(exist_ok=True, parents=True)
    extractor = Extractor()
    with (OUT / f'caviar_{size}.csv').open('w', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['video', 'start', 'frames', 'tracks', 'usable_tracks'])
        for r in read(RAW / 'caviar_inventory.csv'):
            path = Path(r['file'].replace(chr(92), '/'))
            if path.parts[0] != 'CAVIAR':
                continue
            for start in range(0, int(float(r['seconds'])) - 4, 5):
                images = frames(RAW / path, start)
                if size == 832:
                    images = [cv2.resize(im, None, fx=2, fy=2) for im in images]
                tracks = extractor.extract(images, imgsz=size)
                usable = sum(np.count_nonzero(s.window_22[:, :7].sum(1) > .99) >= .6 * STEPS
                             for _, s in tracks.values())
                writer.writerow([path.stem, start, len(images), len(tracks), usable])
            f.flush()


if __name__ == '__main__':
    main()
