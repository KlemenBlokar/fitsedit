from __future__ import annotations

"""Generate a few small FITS files with predictable headers for manual testing."""

from pathlib import Path
import argparse

from astropy.io import fits
import numpy as np


def make_file(path: Path, observer: str, filt: str, exptime: float, target: str) -> None:
    data = np.zeros((10, 10), dtype=np.float32)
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
    make_file(args.out / "image_a.fits", observer="Alice", filt="R", exptime=30.0, target="M42")
    make_file(args.out / "image_b.fits", observer="Bob", filt="G", exptime=45.0, target="M31")
    make_file(args.out / "image_c.fits", observer="Cara", filt="B", exptime=60.0, target="NGC7000")
    print(f"Created FITS files in {args.out}")


if __name__ == "__main__":
    main()

