# Grid Collage Tool

Lightweight Windows desktop tool for making pixel-conscious grid collages.

Current version: **1.0.1**

Creator: **MARIOZHAOFAN**
Contact: **mariozhaofan@gmail.com**

## Features

- Drag images into the window, or choose multiple images with `加入图片`.
- Auto layout by image count and dimensions, from `1 x 1` up to `5 x 5`.
- Manual layout selection from `1 x 1` through `5 x 5`.
- Proportional alignment so mixed square and vertical images line up cleanly.
- Drag blue image edges to crop only the current image.
- Drag inside a cropped image to adjust the visible area.
- `Alt + drag` an image onto another cell to swap positions.
- `Ctrl + click` grid cells to multi-select.
- `Delete` or `Backspace` clears selected cells.
- `清空所有格` removes every image while preserving the current grid layout.
- When cells are selected, adding or dragging images fills those selected cells.
- Save as PNG, JPG, or WebP.
- Save dialog defaults to the first imported image name plus `_collage`.

## Run From Source

```powershell
python -m pip install pillow tkinterdnd2
python grid_collage_app.py
```

## Build Windows Exe

```powershell
python -m pip install pyinstaller pillow tkinterdnd2
python -m PyInstaller --noconfirm --clean --onefile --windowed --name GridCollageTool --version-file version_info.txt --collect-all tkinterdnd2 --collect-all PIL grid_collage_app.py
```

For a faster-starting portable folder build:

```powershell
python -m PyInstaller --noconfirm --clean --onedir --windowed --name GridCollageToolPortable --version-file version_info_portable.txt --collect-all tkinterdnd2 --collect-all PIL grid_collage_app.py
```

## Notes

The preview may be scaled to fit the window. Export uses the same crop and layout decisions as the preview. Single-file PyInstaller builds may take a few seconds to launch the first time because dependencies are unpacked at startup.
