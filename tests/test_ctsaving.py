from __future__ import annotations

import os.path
import logging
import pytest
from lima import core
from .mocked_camera import MockedCamera
from .lima_helper import LimaHelper

try:
    import h5py
except ImportError:
    h5py = None


_logger = logging.getLogger(__name__)


def test_h5(lima_helper: LimaHelper, tmp_path):
    cam = MockedCamera()
    ct_control = lima_helper.control(cam)

    saving = ct_control.saving()
    saving.setDirectory(str(tmp_path))
    saving.setPrefix("test")
    saving.setSuffix(".h5")
    saving.setFormat(core.CtSaving.FileFormat.HDF5)
    saving.setSavingMode(core.CtSaving.SavingMode.AutoFrame)

    lima_helper.process_acquisition(ct_control)

    filename = str(tmp_path / "test0000.h5")
    assert os.path.exists(filename)

    if h5py is None:
        _logger.warning("h5py not installed. Some checks are skipped.")
        return

    with h5py.File(filename) as h5:
        measurement_group = h5["/entry_0000/measurement"]
        assert measurement_group["data"].shape == (1, 8, 16)
        instrument_group = h5["/entry_0000/instrument/Mock"]
        assert instrument_group["image_operation/bin_mode"].asstr()[()] == "Bin_Sum"


@pytest.mark.skipif(h5py is None, reason="h5py not installed")
@pytest.mark.parametrize("close_with", ["stopAcq", "close"])
def test_h5_manual_with_skipped_frames(lima_helper: LimaHelper, tmp_path, close_with):
    """Manual saving of a subset of the acquired frames (issue #262).

    Frames are stored in the order they are written, whatever their frame
    number, and the last, partially filled, file is closed and shrunk.
    """
    nb_frames = 30
    frames_per_file = 10
    written = list(range(18)) + list(range(19, nb_frames, 2))

    cam = MockedCamera(fill_frame_number=True, pin_corners=False)
    ct_control = lima_helper.control(cam)
    ct_control.acquisition().setAcqNbFrames(nb_frames)

    saving = ct_control.saving()
    saving.setDirectory(str(tmp_path))
    saving.setPrefix("test")
    saving.setSuffix(".h5")
    saving.setFormat(core.CtSaving.FileFormat.HDF5)
    saving.setSavingMode(core.CtSaving.SavingMode.Manual)
    saving.setFramesPerFile(frames_per_file)

    lima_helper.process_acquisition(ct_control)

    for frame_nb in written:
        saving.writeFrame(frame_nb)
        # LastImageSaved follows the frames written, even across gaps
        status = ct_control.getStatus()
        assert status.ImageCounters.LastImageSaved == frame_nb

    if close_with == "stopAcq":
        ct_control.stopAcq()
    else:
        saving.close()

    expected_files = [
        written[i : i + frames_per_file]
        for i in range(0, len(written), frames_per_file)
    ]
    assert sorted(os.listdir(tmp_path)) == [
        f"test{i:04d}.h5" for i in range(len(expected_files))
    ]
    for i, expected in enumerate(expected_files):
        # The datasets of the partially filled last file are only shrunk
        # when Lima closes it, so the shape checks also check the close
        with h5py.File(tmp_path / f"test{i:04d}.h5", "r") as h5:
            data = h5["/entry_0000/measurement/data"]
            assert data.shape == (len(expected), 8, 16)
            assert list(data[:, 0, 0]) == expected
            timestamps = h5["/entry_0000/instrument/Mock/time_of_frame"]
            assert timestamps.shape == (len(expected),)
