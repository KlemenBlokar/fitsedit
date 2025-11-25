from __future__ import annotations

"""Generate a few small FITS files with predictable headers for manual testing."""

from pathlib import Path
import argparse

import numpy as np
from astropy.io import fits


def _pattern(shape: tuple[int, int], kind: str) -> np.ndarray:
    h, w = shape
    arr = np.zeros((h, w), dtype=np.float32)
    if kind == "A":
        arr[h // 2, :] = 0.8
        arr[:, w // 2] = 0.8
    elif kind == "B":
        arr[:, :] = 0.2
        arr[:, w // 3 : 2 * w // 3] = 0.7
    else:
        for i in range(min(h, w)):
            arr[i, i] = 1.0
    return arr


def make_file(path: Path, observer: str, filt: str, exptime: float, target: str, tag: str) -> None:
    data = _pattern((80, 80), tag)
    hdu = fits.PrimaryHDU(data=data)
    hdr = hdu.header
    hdr["OBSERVER"] = observer
    hdr["FILTER"] = filt
    hdr["EXPTIME"] = exptime
    hdr["TARGET"] = target
    hdr["COMMENT"] = "Dummy file for UI testing"
    hdu.writeto(path, overwrite=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Create dummy FITS files for the editor.")
    parser.add_argument("--out", type=Path, default=Path("sample_data"), help="Output directory")
    args = parser.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)
    make_file(args.out / "image_a.fits", observer="Alice", filt="R", exptime=30.0, target="M42", tag="A")
    make_file(args.out / "image_b.fits", observer="Bob", filt="G", exptime=45.0, target="M31", tag="B")
    make_file(args.out / "image_c.fits", observer="Cara", filt="B", exptime=60.0, target="NGC7000", tag="C")
    print(f"Created FITS files in {args.out}")


if __name__ == "__main__":
    main()
