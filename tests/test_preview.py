from pathlib import Path

from fitsedit import app


def test_load_preview_array_handles_bzero_bscale_image():
    sample = Path(__file__).resolve().parents[1] / "sample_data" / "ngc6811__000112__2025-11-03T21-47-31__data.fits"
    arr = app.load_preview_array(sample, hdu_index=0)
    assert arr is not None
    assert arr.shape == (3008, 3008)


def test_stretch_to_uint8_uses_percentiles_and_gamma():
    import numpy as np

    data = np.array([[0, 1, 2], [3, 4, 1000]], dtype=float)
    img = app.stretch_to_uint8(data, clip_percentiles=(0, 90), gamma=1.0)
    assert img.dtype == np.uint8
    assert img.max() == 255
    # With higher gamma, mid-tones brighten (value 3 should map higher)
    img_gamma = app.stretch_to_uint8(data, clip_percentiles=(0, 90), gamma=2.0)
    assert img_gamma[1, 0] > img[1, 0]
