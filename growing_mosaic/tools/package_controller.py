"""Package the Mac controller and its one central stereo mixer."""
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

root = Path(__file__).resolve().parents[1]
target = root / "controller.zip"
with ZipFile(target, "w", compression=ZIP_DEFLATED) as archive:
    archive.write(root / "controller.py", "growing_mosaic_controller.py")
    archive.write(root / "ui.py", "ui.py")
    archive.write(root / "audio.py", "audio.py")
    archive.write(root / "CONTROLLER.md", "README.md")
    archive.write(root / "DUAL_CLUSTER.md", "DUAL_CLUSTER.md")
    archive.writestr("requirements.txt", "pygame>=2.5,<3\nnumpy>=1.24,<3\n")
print(target)
