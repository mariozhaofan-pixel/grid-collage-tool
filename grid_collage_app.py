from __future__ import annotations

import argparse
import math
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from PIL import Image, ImageOps, ImageTk


SUPPORTED_TYPES = (
    ("Image files", "*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff"),
    ("PNG", "*.png"),
    ("JPEG", "*.jpg *.jpeg"),
    ("WebP", "*.webp"),
    ("All files", "*.*"),
)

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}
CROP_HIT_TOLERANCE = 18
APP_NAME = "Grid Collage Tool"
APP_VERSION = "1.0.1"


def sort_cells_by_aspect(cells: Iterable["CellImage"]) -> list["CellImage"]:
    return sorted(cells, key=lambda cell: (-(cell.width / cell.height), cell.path.name.lower()))


def choose_auto_layout(cells: list["CellImage"]) -> tuple[int, int]:
    count = len(cells)
    if count <= 0:
        return 1, 1

    best: tuple[float, int, int] | None = None
    for rows in range(1, 6):
        for cols in range(1, 6):
            capacity = rows * cols
            if capacity < count:
                continue
            col_widths = [1] * cols
            row_heights = [1] * rows
            for index, cell in enumerate(cells):
                row, col = divmod(index, cols)
                col_widths[col] = max(col_widths[col], cell.available_width)
                row_heights[row] = max(row_heights[row], cell.available_height)
            output_aspect = sum(col_widths) / max(1, sum(row_heights))
            aspect_score = abs(math.log(max(0.01, output_aspect)))
            empty_score = (capacity - count) * 10
            square_bonus = 0 if rows == cols else 0.25
            score = empty_score + aspect_score + square_bonus
            if best is None or score < best[0]:
                best = (score, rows, cols)
    assert best is not None
    return best[1], best[2]


@dataclass
class CellImage:
    path: Path
    image: Image.Image
    crop_left: int = 0
    crop_top: int = 0
    crop_right: int = 0
    crop_bottom: int = 0
    focus_x: float = 0.5
    focus_y: float = 0.5

    @property
    def width(self) -> int:
        return self.image.width

    @property
    def height(self) -> int:
        return self.image.height

    @property
    def available_width(self) -> int:
        return max(1, self.width - self.crop_left - self.crop_right)

    @property
    def available_height(self) -> int:
        return max(1, self.height - self.crop_top - self.crop_bottom)

    @property
    def has_crop(self) -> bool:
        return any((self.crop_left, self.crop_top, self.crop_right, self.crop_bottom))

    def clamp_crop(self) -> None:
        max_left = max(0, self.width - 1 - self.crop_right)
        max_top = max(0, self.height - 1 - self.crop_bottom)
        self.crop_left = int(max(0, min(self.crop_left, max_left)))
        self.crop_top = int(max(0, min(self.crop_top, max_top)))
        self.crop_right = int(max(0, min(self.crop_right, self.width - 1 - self.crop_left)))
        self.crop_bottom = int(max(0, min(self.crop_bottom, self.height - 1 - self.crop_top)))
        self.focus_x = max(0.0, min(1.0, float(self.focus_x)))
        self.focus_y = max(0.0, min(1.0, float(self.focus_y)))

    def crop_box(self) -> tuple[int, int, int, int]:
        self.clamp_crop()
        return (
            self.crop_left,
            self.crop_top,
            max(self.crop_left + 1, self.width - self.crop_right),
            max(self.crop_top + 1, self.height - self.crop_bottom),
        )


@dataclass
class GridProject:
    rows: int = 2
    cols: int = 2
    no_white: bool = True
    cells: list[CellImage | None] | None = None
    col_widths: list[int] | None = None
    row_heights: list[int] | None = None

    def __post_init__(self) -> None:
        self.rows = int(max(1, min(5, self.rows)))
        self.cols = int(max(1, min(5, self.cols)))
        total = self.rows * self.cols
        if self.cells is None:
            self.cells = [None] * total
        else:
            self.cells = (self.cells[:total] + [None] * total)[:total]
        if self.col_widths is None or len(self.col_widths) != self.cols:
            self.col_widths = [512] * self.cols
        if self.row_heights is None or len(self.row_heights) != self.rows:
            self.row_heights = [512] * self.rows

    def index(self, row: int, col: int) -> int:
        return row * self.cols + col

    def set_size(self, size: int) -> None:
        self.set_layout(size, size)

    def set_layout(self, rows: int, cols: int) -> None:
        old_rows = self.rows
        old_cols = self.cols
        old_cells = self.cells or []
        self.rows = int(max(1, min(5, rows)))
        self.cols = int(max(1, min(5, cols)))
        new_cells: list[CellImage | None] = [None] * (self.rows * self.cols)
        for row in range(min(old_rows, self.rows)):
            for col in range(min(old_cols, self.cols)):
                new_cells[row * self.cols + col] = old_cells[row * old_cols + col]
        self.cells = new_cells
        self.col_widths = self._resize_dimension_list(self.col_widths or [], self.cols)
        self.row_heights = self._resize_dimension_list(self.row_heights or [], self.rows)
        self.auto_no_white_dimensions()

    @staticmethod
    def _resize_dimension_list(values: list[int], size: int) -> list[int]:
        if not values:
            return [512] * size
        if len(values) >= size:
            return values[:size]
        return values + [values[-1]] * (size - len(values))

    def cell_at(self, row: int, col: int) -> CellImage | None:
        return (self.cells or [])[self.index(row, col)]

    def set_cell(self, row: int, col: int, cell: CellImage | None) -> None:
        assert self.cells is not None
        self.cells[self.index(row, col)] = cell

    def iter_positions(self) -> Iterable[tuple[int, int, CellImage | None]]:
        for row in range(self.rows):
            for col in range(self.cols):
                yield row, col, self.cell_at(row, col)

    def filled_cells_in_col(self, col: int) -> list[CellImage]:
        return [self.cell_at(row, col) for row in range(self.rows) if self.cell_at(row, col) is not None]  # type: ignore[list-item]

    def filled_cells_in_row(self, row: int) -> list[CellImage]:
        return [self.cell_at(row, col) for col in range(self.cols) if self.cell_at(row, col) is not None]  # type: ignore[list-item]

    def min_col_width(self, col: int) -> int:
        cells = self.filled_cells_in_col(col)
        if not self.no_white or not cells:
            return 1
        return max(1, max(cell.available_width for cell in cells))

    def min_row_height(self, row: int) -> int:
        cells = self.filled_cells_in_row(row)
        if not self.no_white or not cells:
            return 1
        return max(1, max(cell.available_height for cell in cells))

    def max_col_width(self, col: int) -> int:
        return 12000

    def max_row_height(self, row: int) -> int:
        return 12000

    def auto_no_white_dimensions(self) -> None:
        assert self.col_widths is not None and self.row_heights is not None
        for col in range(self.cols):
            cells = self.filled_cells_in_col(col)
            if cells:
                self.col_widths[col] = max(1, max(cell.available_width for cell in cells))
        for row in range(self.rows):
            cells = self.filled_cells_in_row(row)
            if cells:
                heights = []
                for col in range(self.cols):
                    cell = self.cell_at(row, col)
                    if cell is None:
                        continue
                    heights.append(int(round(self.col_widths[col] * cell.available_height / cell.available_width)))
                self.row_heights[row] = max(1, max(heights))
        self.clamp_dimensions()

    def clamp_dimensions(self) -> None:
        assert self.col_widths is not None and self.row_heights is not None
        for col in range(self.cols):
            self.col_widths[col] = int(max(self.min_col_width(col), min(self.col_widths[col], self.max_col_width(col))))
        for row in range(self.rows):
            self.row_heights[row] = int(max(self.min_row_height(row), min(self.row_heights[row], self.max_row_height(row))))

    @property
    def output_width(self) -> int:
        return int(sum(self.col_widths or []))

    @property
    def output_height(self) -> int:
        return int(sum(self.row_heights or []))

    def render(self, *, background=(255, 255, 255, 255), no_white: bool | None = None) -> Image.Image:
        if no_white is not None:
            original = self.no_white
            self.no_white = no_white
            self.clamp_dimensions()
            self.no_white = original
        else:
            self.clamp_dimensions()

        assert self.col_widths is not None and self.row_heights is not None
        canvas = Image.new("RGBA", (self.output_width, self.output_height), background)
        y = 0
        for row in range(self.rows):
            x = 0
            for col in range(self.cols):
                cell = self.cell_at(row, col)
                cell_w = self.col_widths[col]
                cell_h = self.row_heights[row]
                if cell is not None:
                    tile, offset_x, offset_y = fit_tile_to_cell(cell, cell_w, cell_h)
                    canvas.alpha_composite(tile, (x + offset_x, y + offset_y))
                x += cell_w
            y += self.row_heights[row]
        return canvas


def load_cell_image(path: str | Path) -> CellImage:
    image_path = Path(path)
    image = Image.open(image_path)
    image = ImageOps.exif_transpose(image)
    if image.mode not in ("RGB", "RGBA"):
        image = image.convert("RGBA")
    return CellImage(path=image_path, image=image)


def fit_tile_to_cell(cell: CellImage, cell_w: int, cell_h: int) -> tuple[Image.Image, int, int]:
    tile = cell.image.crop(cell.crop_box()).convert("RGBA")
    if cell.has_crop:
        scale = max(cell_w / tile.width, cell_h / tile.height)
        scaled_w = max(1, int(round(tile.width * scale)))
        scaled_h = max(1, int(round(tile.height * scale)))
        if (scaled_w, scaled_h) != tile.size:
            tile = tile.resize((scaled_w, scaled_h), Image.Resampling.LANCZOS)
        left = max(0, int(round((tile.width - cell_w) * cell.focus_x)))
        top = max(0, int(round((tile.height - cell_h) * cell.focus_y)))
        return tile.crop((left, top, left + cell_w, top + cell_h)), 0, 0

    scale = min(cell_w / tile.width, cell_h / tile.height)
    scaled_w = max(1, int(round(tile.width * scale)))
    scaled_h = max(1, int(round(tile.height * scale)))
    if (scaled_w, scaled_h) != tile.size:
        tile = tile.resize((scaled_w, scaled_h), Image.Resampling.LANCZOS)
    offset_x = int(round((cell_w - tile.width) * cell.focus_x))
    offset_y = int(round((cell_h - tile.height) * cell.focus_y))

    return tile, offset_x, offset_y


def save_image(image: Image.Image, path: str | Path) -> None:
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    ext = output_path.suffix.lower()
    if ext in {".jpg", ".jpeg"}:
        image.convert("RGB").save(output_path, quality=95, subsampling=0, optimize=True)
    elif ext == ".webp":
        image.save(output_path, quality=98, method=6)
    else:
        image.save(output_path)


class GridCollageApp:
    def __init__(self) -> None:
        import tkinter as tk
        from tkinter import ttk

        self.tk = tk
        self.ttk = ttk
        self.dnd_files_type = None
        try:
            from tkinterdnd2 import DND_FILES, TkinterDnD

            self.root = TkinterDnD.Tk()
            self.dnd_files_type = DND_FILES
        except Exception:
            self.root = tk.Tk()
        self.root.title(f"宫格原像素拼图工具 v{APP_VERSION}")
        self.root.geometry("1240x820")
        self.root.minsize(980, 680)

        self.project = GridProject(rows=1, cols=1, no_white=True)
        self.selected_row = 0
        self.selected_col = 0
        self.selected_cells: set[tuple[int, int]] = set()
        self.first_input_path: Path | None = None
        self.preview_images: list[ImageTk.PhotoImage] = []
        self.preview_cache: dict[tuple, ImageTk.PhotoImage] = {}
        self.preview_origin = (0, 0)
        self.preview_scale = 1.0
        self.drag_mode: tuple[str, int | str] | None = None
        self.pan_start: tuple[int, int, float, float] | None = None
        self.crop_drag_start: tuple[int, int, int, int, int, int] | None = None
        self.crop_drag_pointer: tuple[str, int, int] | None = None
        self.swap_start: tuple[int, int] | None = None
        self.swap_target: tuple[int, int] | None = None
        self.alt_down = False
        self._updating_controls = False
        self.drop_enabled = False

        self.grid_size_var = tk.StringVar(value="自动")
        self.no_white_var = tk.BooleanVar(value=True)
        self.status_var = tk.StringVar()
        self.selected_var = tk.StringVar()
        self.image_var = tk.StringVar()

        self._build_ui()
        self.drop_enabled = self.enable_file_drop()
        self.refresh_all()
        self.root.protocol("WM_DELETE_WINDOW", self.close)

    def _build_ui(self) -> None:
        tk = self.tk
        ttk = self.ttk

        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(1, weight=1)

        toolbar = ttk.Frame(self.root, padding=(10, 8))
        toolbar.grid(row=0, column=0, sticky="ew")
        toolbar.columnconfigure(8, weight=1)

        ttk.Button(toolbar, text="加入图片", command=self.add_images).grid(row=0, column=0, padx=(0, 8))
        ttk.Button(toolbar, text="替换当前格", command=self.replace_selected).grid(row=0, column=1, padx=(0, 8))
        ttk.Button(toolbar, text="清空所有格", command=self.clear_all_cells).grid(row=0, column=2, padx=(0, 14))

        ttk.Label(toolbar, text="宫格").grid(row=0, column=3, padx=(0, 6))
        size_combo = ttk.Combobox(
            toolbar,
            width=7,
            state="readonly",
            textvariable=self.grid_size_var,
            values=["自动"] + [f"{rows} x {cols}" for rows in range(1, 6) for cols in range(1, 6)],
        )
        size_combo.grid(row=0, column=4, padx=(0, 8))
        size_combo.bind("<<ComboboxSelected>>", lambda _event: self.change_grid_size())

        ttk.Checkbutton(
            toolbar,
            text="锁定原图比例 / 全图可见",
            variable=self.no_white_var,
            command=self.toggle_no_white,
        ).grid(row=0, column=5, padx=(0, 8))
        ttk.Button(toolbar, text="按图片尺寸重排", command=self.auto_no_white).grid(row=0, column=6, padx=(0, 8))
        ttk.Button(toolbar, text="保存图片", command=self.save_as).grid(row=0, column=7, padx=(0, 8))

        body = ttk.PanedWindow(self.root, orient=tk.HORIZONTAL)
        body.grid(row=1, column=0, sticky="nsew")

        canvas_frame = ttk.Frame(body, padding=(10, 0, 6, 10))
        canvas_frame.columnconfigure(0, weight=1)
        canvas_frame.rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(canvas_frame, background="#202124", highlightthickness=0)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        body.add(canvas_frame, weight=1)

        inspector = ttk.Frame(body, padding=(8, 0, 12, 10), width=300)
        inspector.columnconfigure(0, weight=1)
        body.add(inspector, weight=0)

        ttk.Label(inspector, textvariable=self.selected_var, font=("", 11, "bold")).grid(row=0, column=0, sticky="ew", pady=(0, 8))
        ttk.Label(inspector, textvariable=self.image_var, wraplength=270, justify="left").grid(row=1, column=0, sticky="ew", pady=(0, 10))

        crop_box = ttk.LabelFrame(inspector, text="当前图片裁边", padding=10)
        crop_box.grid(row=2, column=0, sticky="ew", pady=(0, 10))
        for col in range(2):
            crop_box.columnconfigure(col, weight=1)
        self.crop_status_var = tk.StringVar()
        ttk.Label(
            crop_box,
            text="选中格子后，拖动蓝色图片边框即可裁边。裁边只作用于当前图片。",
            justify="left",
            wraplength=270,
        ).grid(row=0, column=0, columnspan=2, sticky="ew")
        ttk.Label(crop_box, textvariable=self.crop_status_var, justify="left", wraplength=270).grid(
            row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0)
        )
        ttk.Button(crop_box, text="重置裁边", command=self.reset_selected_crop).grid(row=2, column=0, sticky="ew", padx=(0, 6), pady=(10, 0))
        ttk.Button(crop_box, text="居中画面", command=self.center_selected).grid(row=2, column=1, sticky="ew", padx=(6, 0), pady=(10, 0))

        dims = ttk.LabelFrame(inspector, text="输出格子尺寸", padding=10)
        dims.grid(row=3, column=0, sticky="ew", pady=(0, 10))
        dims.columnconfigure(1, weight=1)
        ttk.Label(dims, text="拖动预览中的格线即可调整列宽/行高。").grid(row=0, column=0, columnspan=2, sticky="w")
        ttk.Label(dims, text="当前输出").grid(row=1, column=0, sticky="w", pady=(8, 0))
        self.output_size_var = tk.StringVar()
        ttk.Label(dims, textvariable=self.output_size_var).grid(row=1, column=1, sticky="e", pady=(8, 0))

        help_box = ttk.LabelFrame(inspector, text="操作", padding=10)
        help_box.grid(row=4, column=0, sticky="ew")
        help_text = (
            "1. 可拖入或多选图片，按比例自动排序。\n"
            "2. Ctrl 点选多个格子后可批量填图或删除。\n"
            "3. Del / Backspace 清空选中格子。\n"
            "4. 拖动蓝色边框只裁当前图片。\n"
            "5. Alt 拖动图片可交换位置。"
        )
        ttk.Label(help_box, text=help_text, justify="left", wraplength=270).grid(row=0, column=0, sticky="ew")

        footer = ttk.Frame(self.root)
        footer.grid(row=2, column=0, sticky="ew")
        footer.columnconfigure(0, weight=1)
        status = ttk.Label(footer, textvariable=self.status_var, anchor="w", padding=(10, 5))
        status.grid(row=0, column=0, sticky="ew")
        creator = ttk.Label(
            footer,
            text=f"MARIOZHAOFAN  mariozhaofan@gmail.com  v{APP_VERSION}",
            anchor="e",
            padding=(10, 5),
            foreground="#4b5563",
        )
        creator.grid(row=0, column=1, sticky="e")

        self.canvas.bind("<Configure>", lambda _event: self.draw_preview())
        self.canvas.bind("<Button-1>", self.on_mouse_down)
        self.canvas.bind("<B1-Motion>", self.on_mouse_drag)
        self.canvas.bind("<ButtonRelease-1>", self.on_mouse_up)
        self.canvas.bind("<Motion>", self.on_mouse_move)
        self.canvas.bind("<Enter>", lambda _event: self.canvas.focus_set())
        self.root.bind_all("<Delete>", self.delete_selected_cells)
        self.root.bind_all("<BackSpace>", self.delete_selected_cells)
        self.root.bind_all("<KeyPress-Alt_L>", self.on_alt_down)
        self.root.bind_all("<KeyPress-Alt_R>", self.on_alt_down)
        self.root.bind_all("<KeyRelease-Alt_L>", self.on_alt_up)
        self.root.bind_all("<KeyRelease-Alt_R>", self.on_alt_up)
        self.root.bind("<FocusOut>", self.on_alt_up)

    def add_images(self) -> None:
        from tkinter import filedialog

        paths = filedialog.askopenfilenames(title="选择要拼接的图片", filetypes=SUPPORTED_TYPES)
        if not paths:
            return
        self.import_image_paths(paths, sort_by_aspect=True)

    def import_image_paths(self, paths: Iterable[str | Path], *, sort_by_aspect: bool) -> None:
        from tkinter import messagebox

        image_paths = [Path(path) for path in paths if Path(path).suffix.lower() in IMAGE_EXTENSIONS]
        if not image_paths:
            self.status_var.set("没有找到可导入的图片文件。")
            return
        try:
            cells = [load_cell_image(path) for path in image_paths]
        except Exception as exc:  # pragma: no cover - UI path
            messagebox.showerror("读取失败", str(exc))
            return
        if self.first_input_path is None and cells:
            self.first_input_path = cells[0].path
        if sort_by_aspect:
            cells = sort_cells_by_aspect(cells)

        selected_targets = self.sorted_selected_cells()
        if selected_targets:
            placed = 0
            for cell, (row, col) in zip(cells, selected_targets):
                self.project.set_cell(row, col, cell)
                placed += 1
            self.project.auto_no_white_dimensions()
            self.selected_row, self.selected_col = selected_targets[min(placed - 1, len(selected_targets) - 1)]
            self.refresh_all()
            if placed < len(cells):
                self.status_var.set(f"已填入 {placed} 张到选中格，剩余 {len(cells) - placed} 张未放入。")
            return

        existing_cells = [cell for cell in self.project.cells or [] if cell is not None]
        capacity = self.project.rows * self.project.cols
        needs_auto_layout = not existing_cells or len(existing_cells) + len(cells) > capacity or self.grid_size_var.get() == "自动"
        if needs_auto_layout:
            all_cells = sort_cells_by_aspect(existing_cells + cells) if sort_by_aspect else existing_cells + cells
            rows, cols = choose_auto_layout(all_cells)
            self.project.set_layout(rows, cols)
            self.grid_size_var.set(f"{rows} x {cols}")
            self.project.cells = [None] * (rows * cols)
            for index, cell in enumerate(all_cells[: rows * cols]):
                row, col = divmod(index, cols)
                self.project.set_cell(row, col, cell)
            self.selected_cells.clear()
            placed = min(len(all_cells), rows * cols)
            self.project.auto_no_white_dimensions()
            self.refresh_all()
            if placed < len(all_cells):
                self.status_var.set(f"已导入 {placed} 张，当前最大 5 x 5 放不下剩余 {len(all_cells) - placed} 张。")
            return

        first_empty = next((idx for idx, cell in enumerate(self.project.cells or []) if cell is None), None)
        if first_empty is None:
            first_empty = self.project.index(self.selected_row, self.selected_col)

        placed = 0
        for offset, cell in enumerate(cells):
            target = first_empty + offset
            if target >= self.project.rows * self.project.cols:
                break
            row, col = divmod(target, self.project.cols)
            self.project.set_cell(row, col, cell)
            placed += 1
        self.project.auto_no_white_dimensions()
        self.refresh_all()
        if placed < len(cells):
            self.status_var.set(f"已导入 {placed} 张，当前宫格放不下剩余 {len(cells) - placed} 张。")

    def replace_selected(self) -> None:
        from tkinter import filedialog, messagebox

        path = filedialog.askopenfilename(title="选择图片", filetypes=SUPPORTED_TYPES)
        if not path:
            return
        try:
            cell = load_cell_image(path)
            if self.first_input_path is None:
                self.first_input_path = cell.path
            self.project.set_cell(self.selected_row, self.selected_col, cell)
        except Exception as exc:  # pragma: no cover - UI path
            messagebox.showerror("读取失败", str(exc))
            return
        self.project.auto_no_white_dimensions()
        self.refresh_all()

    def clear_all_cells(self) -> None:
        self.project.cells = [None] * (self.project.rows * self.project.cols)
        self.selected_cells.clear()
        self.first_input_path = None
        self.preview_cache.clear()
        self.refresh_all()

    def change_grid_size(self) -> None:
        value = self.grid_size_var.get()
        if value == "自动":
            cells = sort_cells_by_aspect([cell for cell in self.project.cells or [] if cell is not None])
            rows, cols = choose_auto_layout(cells)
            self.project.set_layout(rows, cols)
            self.project.cells = [None] * (rows * cols)
            for index, cell in enumerate(cells[: rows * cols]):
                row, col = divmod(index, cols)
                self.project.set_cell(row, col, cell)
            self.grid_size_var.set(f"{rows} x {cols}")
        else:
            parts = value.split("x")
            rows = int(parts[0].strip())
            cols = int(parts[1].strip())
            self.project.set_layout(rows, cols)
        self.prune_selected_cells()
        self.selected_row = min(self.selected_row, self.project.rows - 1)
        self.selected_col = min(self.selected_col, self.project.cols - 1)
        self.refresh_all()

    def toggle_no_white(self) -> None:
        self.project.no_white = bool(self.no_white_var.get())
        if self.project.no_white:
            self.project.clamp_dimensions()
        self.refresh_all()

    def auto_no_white(self) -> None:
        self.project.no_white = bool(self.no_white_var.get())
        self.project.auto_no_white_dimensions()
        self.refresh_all()

    def reset_selected_crop(self) -> None:
        cell = self.current_cell()
        if cell is None:
            return
        cell.crop_left = cell.crop_top = cell.crop_right = cell.crop_bottom = 0
        cell.focus_x = cell.focus_y = 0.5
        self.refresh_all()

    def center_selected(self) -> None:
        cell = self.current_cell()
        if cell is None:
            return
        cell.focus_x = cell.focus_y = 0.5
        self.refresh_all()

    def current_cell(self) -> CellImage | None:
        return self.project.cell_at(self.selected_row, self.selected_col)

    def prune_selected_cells(self) -> None:
        self.selected_cells = {
            (row, col)
            for row, col in self.selected_cells
            if 0 <= row < self.project.rows and 0 <= col < self.project.cols
        }

    def sorted_selected_cells(self) -> list[tuple[int, int]]:
        self.prune_selected_cells()
        return sorted(self.selected_cells)

    def delete_selected_cells(self, _event=None) -> str:
        targets = self.sorted_selected_cells() or [(self.selected_row, self.selected_col)]
        for row, col in targets:
            if 0 <= row < self.project.rows and 0 <= col < self.project.cols:
                self.project.set_cell(row, col, None)
        self.preview_cache.clear()
        self.refresh_all()
        return "break"

    def save_as(self) -> None:
        from tkinter import filedialog, messagebox

        initial_name = "grid_collage.png"
        if self.first_input_path is not None:
            initial_name = f"{self.first_input_path.stem}_collage.png"

        path = filedialog.asksaveasfilename(
            title="保存拼图",
            defaultextension=".png",
            filetypes=(("PNG", "*.png"), ("JPEG", "*.jpg"), ("WebP", "*.webp")),
            initialfile=initial_name,
        )
        if not path:
            return
        try:
            save_image(self.project.render(), path)
        except Exception as exc:  # pragma: no cover - UI path
            messagebox.showerror("保存失败", str(exc))
            return
        self.status_var.set(f"已保存：{path}")

    def refresh_all(self) -> None:
        self.update_controls()
        self.draw_preview()

    def update_controls(self) -> None:
        self._updating_controls = True
        cell = self.current_cell()
        self.selected_var.set(f"当前格：第 {self.selected_row + 1} 行 / 第 {self.selected_col + 1} 列")
        if cell is None:
            self.image_var.set("未放入图片。")
            self.crop_status_var.set("当前格没有图片。")
        else:
            self.image_var.set(f"{cell.path.name}\n原图：{cell.width} x {cell.height}px")
            self.crop_status_var.set(
                f"左 {cell.crop_left}px / 右 {cell.crop_right}px / "
                f"上 {cell.crop_top}px / 下 {cell.crop_bottom}px"
            )
        self.output_size_var.set(f"{self.project.output_width} x {self.project.output_height}px")
        filled = sum(1 for cell_item in self.project.cells or [] if cell_item is not None)
        selected_count = len(self.selected_cells)
        self.status_var.set(
            f"{self.project.rows} x {self.project.cols} | 已加入 {filled} 张 | "
            f"已选 {selected_count} 格 | "
            f"输出 {self.project.output_width} x {self.project.output_height}px | "
            f"{'全图可见锁定' if self.project.no_white else '允许手动缩小格子'} | "
            f"{'支持拖入图片' if self.drop_enabled else '可用按钮加入图片'}"
        )
        self._updating_controls = False

    def draw_preview(self, *, fast: bool = False) -> None:
        canvas = self.canvas
        canvas.delete("all")
        self.preview_images.clear()

        width = max(1, canvas.winfo_width())
        height = max(1, canvas.winfo_height())
        out_w = max(1, self.project.output_width)
        out_h = max(1, self.project.output_height)
        scale = min((width - 32) / out_w, (height - 32) / out_h)
        scale = max(0.02, min(1.0, scale))
        preview_w = max(1, int(round(out_w * scale)))
        preview_h = max(1, int(round(out_h * scale)))
        origin_x = (width - preview_w) // 2
        origin_y = (height - preview_h) // 2
        self.preview_origin = (origin_x, origin_y)
        self.preview_scale = scale

        canvas.create_rectangle(origin_x - 1, origin_y - 1, origin_x + preview_w + 1, origin_y + preview_h + 1, fill="#111111", outline="")

        y = origin_y
        for row in range(self.project.rows):
            x = origin_x
            row_h = self.project.row_heights[row]
            for col in range(self.project.cols):
                col_w = self.project.col_widths[col]
                px_w = max(1, int(round(col_w * scale)))
                px_h = max(1, int(round(row_h * scale)))
                cell = self.project.cell_at(row, col)
                if cell is None:
                    canvas.create_rectangle(x, y, x + px_w, y + px_h, fill="#2d2f34", outline="#565a61")
                    canvas.create_text(x + px_w / 2, y + px_h / 2, text="拖入或加入图片", fill="#9aa0a6", font=("", 10))
                else:
                    photo, offset_x, offset_y = self.preview_photo_for_cell(cell, row, col, col_w, row_h, scale, fast=fast)
                    self.preview_images.append(photo)
                    canvas.create_image(x + int(round(offset_x * scale)), y + int(round(offset_y * scale)), image=photo, anchor="nw")

                if row == self.selected_row and col == self.selected_col:
                    canvas.create_rectangle(x + 1, y + 1, x + px_w - 1, y + px_h - 1, outline="#ff8a00", width=3)
                elif (row, col) in self.selected_cells:
                    canvas.create_rectangle(x + 3, y + 3, x + px_w - 3, y + px_h - 3, outline="#3ddc84", width=3, dash=(8, 4))
                else:
                    canvas.create_rectangle(x, y, x + px_w, y + px_h, outline="#000000", width=1)
                x += px_w
            y += max(1, int(round(row_h * scale)))

        self._draw_grid_lines(origin_x, origin_y, scale)
        if self.swap_target is not None:
            self._draw_swap_target(self.swap_target)
        self._draw_selected_image_edges(self.selected_row, self.selected_col)
        self._draw_crop_drag_overlay()

    def preview_photo_for_cell(
        self,
        cell: CellImage,
        row: int,
        col: int,
        cell_w: int,
        cell_h: int,
        scale: float,
        *,
        fast: bool,
    ) -> tuple[ImageTk.PhotoImage, int, int]:
        crop_w = cell.available_width
        crop_h = cell.available_height
        if cell.has_crop:
            model_scale = max(cell_w / crop_w, cell_h / crop_h)
            display_w = cell_w
            display_h = cell_h
            offset_x = 0
            offset_y = 0
        else:
            model_scale = min(cell_w / crop_w, cell_h / crop_h)
            display_w = max(1, int(round(crop_w * model_scale)))
            display_h = max(1, int(round(crop_h * model_scale)))
            offset_x = int(round((cell_w - display_w) * cell.focus_x))
            offset_y = int(round((cell_h - display_h) * cell.focus_y))
        tile_px_w = max(1, int(round(display_w * scale)))
        tile_px_h = max(1, int(round(display_h * scale)))
        dynamic = (row, col) == (self.selected_row, self.selected_col) and (
            self.drag_mode is not None or self.pan_start is not None
        )
        cache_key = (
            id(cell),
            cell_w,
            cell_h,
            tile_px_w,
            tile_px_h,
            round(scale, 4),
            cell.crop_left,
            cell.crop_top,
            cell.crop_right,
            cell.crop_bottom,
            round(cell.focus_x, 4),
            round(cell.focus_y, 4),
        )
        if not dynamic and cache_key in self.preview_cache:
            return self.preview_cache[cache_key], offset_x, offset_y

        resample = Image.Resampling.BILINEAR if fast else Image.Resampling.LANCZOS
        source = cell.image.crop(cell.crop_box()).convert("RGBA")
        if cell.has_crop:
            scaled_px_w = max(1, int(round(crop_w * model_scale * scale)))
            scaled_px_h = max(1, int(round(crop_h * model_scale * scale)))
            scaled = source.resize((scaled_px_w, scaled_px_h), resample)
            overflow_x = max(0, scaled.width - tile_px_w)
            overflow_y = max(0, scaled.height - tile_px_h)
            left = int(round(overflow_x * cell.focus_x))
            top = int(round(overflow_y * cell.focus_y))
            preview = scaled.crop((left, top, left + tile_px_w, top + tile_px_h))
        else:
            preview = source.resize((tile_px_w, tile_px_h), resample)
        photo = ImageTk.PhotoImage(preview)
        if not dynamic and not fast:
            if len(self.preview_cache) > 256:
                self.preview_cache.clear()
            self.preview_cache[cache_key] = photo
        return photo, offset_x, offset_y

    def cell_model_rect(self, row: int, col: int) -> tuple[int, int, int, int]:
        x = sum(self.project.col_widths[:col])
        y = sum(self.project.row_heights[:row])
        return x, y, self.project.col_widths[col], self.project.row_heights[row]

    def image_model_rect(self, row: int, col: int) -> tuple[int, int, int, int] | None:
        cell = self.project.cell_at(row, col)
        if cell is None:
            return None
        cell_x, cell_y, cell_w, cell_h = self.cell_model_rect(row, col)
        if cell.has_crop:
            return cell_x, cell_y, cell_w, cell_h
        scale = min(cell_w / cell.available_width, cell_h / cell.available_height)
        w = max(1, int(round(cell.available_width * scale)))
        h = max(1, int(round(cell.available_height * scale)))
        x = cell_x + int(round((cell_w - w) * cell.focus_x))
        y = cell_y + int(round((cell_h - h) * cell.focus_y))
        return x, y, w, h

    def _draw_selected_image_edges(self, row: int, col: int) -> None:
        rect = self.image_model_rect(row, col)
        if rect is None:
            return
        model_x, model_y, model_w, model_h = rect
        ox, oy = self.preview_origin
        scale = self.preview_scale
        x1 = ox + int(round(model_x * scale))
        y1 = oy + int(round(model_y * scale))
        x2 = ox + int(round((model_x + model_w) * scale))
        y2 = oy + int(round((model_y + model_h) * scale))
        self.canvas.create_rectangle(x1, y1, x2, y2, outline="#35a7ff", width=2)
        self.canvas.create_line(x1, y1, x2, y1, fill="#35a7ff", width=7)
        self.canvas.create_line(x1, y2, x2, y2, fill="#35a7ff", width=7)
        self.canvas.create_line(x1, y1, x1, y2, fill="#35a7ff", width=7)
        self.canvas.create_line(x2, y1, x2, y2, fill="#35a7ff", width=7)
        handle = 6
        handle_points = (
            (x1, y1),
            (x2, y1),
            (x1, y2),
            (x2, y2),
            ((x1 + x2) // 2, y1),
            ((x1 + x2) // 2, y2),
            (x1, (y1 + y2) // 2),
            (x2, (y1 + y2) // 2),
        )
        for hx, hy in handle_points:
            self.canvas.create_rectangle(hx - handle, hy - handle, hx + handle, hy + handle, fill="#35a7ff", outline="#0b5d91")

    def _draw_crop_drag_overlay(self) -> None:
        if self.crop_drag_pointer is None:
            return
        rect = self.image_model_rect(self.selected_row, self.selected_col)
        if rect is None:
            return
        edge, pointer_x, pointer_y = self.crop_drag_pointer
        model_x, model_y, model_w, model_h = rect
        ox, oy = self.preview_origin
        scale = self.preview_scale
        x1 = ox + int(round(model_x * scale))
        y1 = oy + int(round(model_y * scale))
        x2 = ox + int(round((model_x + model_w) * scale))
        y2 = oy + int(round((model_y + model_h) * scale))
        if edge in {"left", "right"}:
            x = max(min(pointer_x, x2), x1)
            self.canvas.create_line(x, y1, x, y2, fill="#7dd3ff", width=3)
        else:
            y = max(min(pointer_y, y2), y1)
            self.canvas.create_line(x1, y, x2, y, fill="#7dd3ff", width=3)

    def _draw_swap_target(self, target: tuple[int, int]) -> None:
        row, col = target
        if not (0 <= row < self.project.rows and 0 <= col < self.project.cols):
            return
        model_x, model_y, model_w, model_h = self.cell_model_rect(row, col)
        ox, oy = self.preview_origin
        scale = self.preview_scale
        x1 = ox + int(round(model_x * scale))
        y1 = oy + int(round(model_y * scale))
        x2 = ox + int(round((model_x + model_w) * scale))
        y2 = oy + int(round((model_y + model_h) * scale))
        self.canvas.create_rectangle(x1 + 4, y1 + 4, x2 - 4, y2 - 4, outline="#3ddc84", width=4, dash=(8, 5))

    def _draw_grid_lines(self, origin_x: int, origin_y: int, scale: float) -> None:
        x = origin_x
        total_h = max(1, int(round(self.project.output_height * scale)))
        for idx, width in enumerate(self.project.col_widths[:-1]):
            x += int(round(width * scale))
            self.canvas.create_line(x, origin_y, x, origin_y + total_h, fill="#ff8a00", width=2)

        y = origin_y
        total_w = max(1, int(round(self.project.output_width * scale)))
        for idx, height in enumerate(self.project.row_heights[:-1]):
            y += int(round(height * scale))
            self.canvas.create_line(origin_x, y, origin_x + total_w, y, fill="#ff8a00", width=2)

    def hit_test_cell(self, x: int, y: int) -> tuple[int, int] | None:
        ox, oy = self.preview_origin
        local_x = x - ox
        local_y = y - oy
        if local_x < 0 or local_y < 0:
            return None
        model_x = local_x / self.preview_scale
        model_y = local_y / self.preview_scale
        if model_x > self.project.output_width or model_y > self.project.output_height:
            return None

        acc = 0
        col = None
        for idx, width in enumerate(self.project.col_widths):
            acc += width
            if model_x <= acc:
                col = idx
                break
        acc = 0
        row = None
        for idx, height in enumerate(self.project.row_heights):
            acc += height
            if model_y <= acc:
                row = idx
                break
        if row is None or col is None:
            return None
        return row, col

    def hit_test_crop_edge(self, x: int, y: int) -> str | None:
        rect = self.image_model_rect(self.selected_row, self.selected_col)
        if rect is None:
            return None
        model_x, model_y, model_w, model_h = rect
        ox, oy = self.preview_origin
        scale = self.preview_scale
        x1 = ox + model_x * scale
        y1 = oy + model_y * scale
        x2 = ox + (model_x + model_w) * scale
        y2 = oy + (model_y + model_h) * scale
        tolerance_x = min(CROP_HIT_TOLERANCE, max(6, abs(x2 - x1) / 3))
        tolerance_y = min(CROP_HIT_TOLERANCE, max(6, abs(y2 - y1) / 3))
        inside_y = y1 - tolerance_y <= y <= y2 + tolerance_y
        inside_x = x1 - tolerance_x <= x <= x2 + tolerance_x
        candidates: list[tuple[float, str]] = []
        if inside_y and abs(x - x1) <= tolerance_x:
            candidates.append((abs(x - x1), "left"))
        if inside_y and abs(x - x2) <= tolerance_x:
            candidates.append((abs(x - x2), "right"))
        if inside_x and abs(y - y1) <= tolerance_y:
            candidates.append((abs(y - y1), "top"))
        if inside_x and abs(y - y2) <= tolerance_y:
            candidates.append((abs(y - y2), "bottom"))
        if candidates:
            return min(candidates, key=lambda item: item[0])[1]
        return None

    def hit_test_grid_line(self, x: int, y: int) -> tuple[str, int] | None:
        ox, oy = self.preview_origin
        scale = self.preview_scale
        tolerance = 7
        preview_w = self.project.output_width * scale
        preview_h = self.project.output_height * scale
        if not (ox - tolerance <= x <= ox + preview_w + tolerance and oy - tolerance <= y <= oy + preview_h + tolerance):
            return None

        px = ox
        for idx, width in enumerate(self.project.col_widths[:-1]):
            px += width * scale
            if abs(x - px) <= tolerance and oy <= y <= oy + preview_h:
                return ("col", idx)

        py = oy
        for idx, height in enumerate(self.project.row_heights[:-1]):
            py += height * scale
            if abs(y - py) <= tolerance and ox <= x <= ox + preview_w:
                return ("row", idx)
        return None

    def on_alt_down(self, _event) -> None:
        self.alt_down = True

    def on_alt_up(self, _event) -> None:
        self.alt_down = False

    def is_swap_modifier(self, _event=None) -> bool:
        return self.alt_down

    @staticmethod
    def is_multi_select_modifier(event) -> bool:
        state = int(getattr(event, "state", 0))
        return bool(state & 0x0004)

    def swap_cells(self, source: tuple[int, int], target: tuple[int, int]) -> None:
        if source == target:
            return
        source_row, source_col = source
        target_row, target_col = target
        source_cell = self.project.cell_at(source_row, source_col)
        target_cell = self.project.cell_at(target_row, target_col)
        self.project.set_cell(target_row, target_col, source_cell)
        self.project.set_cell(source_row, source_col, target_cell)
        self.preview_cache.clear()

    def on_mouse_move(self, event) -> None:
        if self.is_swap_modifier():
            cell_pos = self.hit_test_cell(event.x, event.y)
            if cell_pos is not None and self.project.cell_at(*cell_pos) is not None:
                self.canvas.configure(cursor="fleur")
                return
        crop_edge = self.hit_test_crop_edge(event.x, event.y)
        if crop_edge in {"left", "right"}:
            self.canvas.configure(cursor="sb_h_double_arrow")
            return
        if crop_edge in {"top", "bottom"}:
            self.canvas.configure(cursor="sb_v_double_arrow")
            return
        hit = self.hit_test_grid_line(event.x, event.y)
        if hit is None:
            self.canvas.configure(cursor="")
        elif hit[0] == "col":
            self.canvas.configure(cursor="sb_h_double_arrow")
        else:
            self.canvas.configure(cursor="sb_v_double_arrow")

    def on_mouse_down(self, event) -> None:
        self.canvas.focus_set()
        cell_pos = self.hit_test_cell(event.x, event.y)
        if cell_pos is not None and self.is_multi_select_modifier(event):
            self.selected_row, self.selected_col = cell_pos
            if cell_pos in self.selected_cells:
                self.selected_cells.remove(cell_pos)
            else:
                self.selected_cells.add(cell_pos)
            self.drag_mode = None
            self.pan_start = None
            self.crop_drag_start = None
            self.crop_drag_pointer = None
            self.swap_start = None
            self.swap_target = None
            self.refresh_all()
            return "break"

        if cell_pos is not None and self.is_swap_modifier() and self.project.cell_at(*cell_pos) is not None:
            self.selected_row, self.selected_col = cell_pos
            self.drag_mode = ("swap", 0)
            self.swap_start = cell_pos
            self.swap_target = cell_pos
            self.pan_start = None
            self.crop_drag_start = None
            self.crop_drag_pointer = None
            self.draw_preview(fast=True)
            return

        crop_edge = self.hit_test_crop_edge(event.x, event.y)
        if crop_edge is not None:
            cell = self.current_cell()
            if cell is not None:
                self.drag_mode = ("crop", crop_edge)
                self.crop_drag_start = (
                    event.x,
                    event.y,
                    cell.crop_left,
                    cell.crop_top,
                    cell.crop_right,
                    cell.crop_bottom,
                )
                self.pan_start = None
                self.crop_drag_pointer = (crop_edge, event.x, event.y)
                return

        if cell_pos is not None:
            self.selected_row, self.selected_col = cell_pos

        hit = self.hit_test_grid_line(event.x, event.y)
        if hit is not None:
            self.drag_mode = hit
            self.pan_start = None
            self.crop_drag_start = None
            return

        if cell_pos is None:
            return
        cell = self.current_cell()
        if cell is not None:
            self.pan_start = (event.x, event.y, cell.focus_x, cell.focus_y)
        else:
            self.pan_start = None
        self.refresh_all()

    def on_mouse_drag(self, event) -> None:
        if self.drag_mode is not None:
            if self.drag_mode[0] == "swap":
                target = self.hit_test_cell(event.x, event.y)
                if target is not None and target != self.swap_target:
                    self.swap_target = target
                    self.draw_preview(fast=True)
                return
            if self.drag_mode[0] == "crop":
                self.drag_crop_edge(event)
            else:
                self.drag_grid_line(event)
            return

        cell = self.current_cell()
        if cell is None or self.pan_start is None:
            return
        start_x, start_y, start_focus_x, start_focus_y = self.pan_start
        col_w = self.project.col_widths[self.selected_col]
        row_h = self.project.row_heights[self.selected_row]
        dx = (event.x - start_x) / self.preview_scale
        dy = (event.y - start_y) / self.preview_scale
        if cell.has_crop:
            scale = max(col_w / cell.available_width, row_h / cell.available_height)
            overflow_x = max(0.0, cell.available_width * scale - col_w)
            overflow_y = max(0.0, cell.available_height * scale - row_h)
            if overflow_x > 1:
                cell.focus_x = max(0.0, min(1.0, start_focus_x - dx / overflow_x))
            if overflow_y > 1:
                cell.focus_y = max(0.0, min(1.0, start_focus_y - dy / overflow_y))
        else:
            scale = min(col_w / cell.available_width, row_h / cell.available_height)
            spare_x = max(0.0, col_w - cell.available_width * scale)
            spare_y = max(0.0, row_h - cell.available_height * scale)
            if spare_x > 1:
                cell.focus_x = max(0.0, min(1.0, start_focus_x + dx / spare_x))
            if spare_y > 1:
                cell.focus_y = max(0.0, min(1.0, start_focus_y + dy / spare_y))
        self.draw_preview()

    def on_mouse_up(self, event) -> None:
        if self.drag_mode is not None and self.drag_mode[0] == "swap":
            target = self.hit_test_cell(event.x, event.y)
            if target is not None and self.swap_start is not None:
                self.swap_cells(self.swap_start, target)
                self.selected_row, self.selected_col = target
        self.drag_mode = None
        self.pan_start = None
        self.crop_drag_start = None
        self.crop_drag_pointer = None
        self.swap_start = None
        self.swap_target = None
        self.refresh_all()

    def drag_crop_edge(self, event) -> None:
        cell = self.current_cell()
        if cell is None or self.crop_drag_start is None or self.drag_mode is None:
            return
        edge = str(self.drag_mode[1])
        start_x, start_y, left, top, right, bottom = self.crop_drag_start
        factor = self.crop_drag_source_factor(cell, left, top, right, bottom)
        dx = int(round((event.x - start_x) * factor))
        dy = int(round((event.y - start_y) * factor))
        if edge == "left":
            cell.crop_left = left + dx
            cell.crop_top = top
            cell.crop_right = right
            cell.crop_bottom = bottom
        elif edge == "right":
            cell.crop_left = left
            cell.crop_top = top
            cell.crop_right = right - dx
            cell.crop_bottom = bottom
        elif edge == "top":
            cell.crop_left = left
            cell.crop_top = top + dy
            cell.crop_right = right
            cell.crop_bottom = bottom
        elif edge == "bottom":
            cell.crop_left = left
            cell.crop_top = top
            cell.crop_right = right
            cell.crop_bottom = bottom - dy
        cell.clamp_crop()
        self.crop_drag_pointer = (edge, event.x, event.y)
        self.crop_status_var.set(
            f"左 {cell.crop_left}px / 右 {cell.crop_right}px / "
            f"上 {cell.crop_top}px / 下 {cell.crop_bottom}px"
        )
        self.draw_preview()

    def crop_drag_source_factor(self, cell: CellImage, left: int, top: int, right: int, bottom: int) -> float:
        if self.preview_scale <= 0:
            return 1.0
        crop_w = max(1, cell.width - left - right)
        crop_h = max(1, cell.height - top - bottom)
        cell_w = self.project.col_widths[self.selected_col]
        cell_h = self.project.row_heights[self.selected_row]
        if any((left, top, right, bottom)):
            image_scale = max(cell_w / crop_w, cell_h / crop_h)
        else:
            image_scale = min(cell_w / crop_w, cell_h / crop_h)
        return 1.0 / max(0.001, self.preview_scale * image_scale)

    def drag_grid_line(self, event) -> None:
        if self.drag_mode is None:
            return
        kind, raw_idx = self.drag_mode
        idx = int(raw_idx)
        ox, oy = self.preview_origin
        scale = self.preview_scale
        if kind == "col":
            left_sum = sum(self.project.col_widths[:idx])
            right_sum = sum(self.project.col_widths[: idx + 2])
            model_x = (event.x - ox) / scale
            new_left = int(round(model_x - left_sum))
            new_right = int(round(right_sum - model_x))
            self._set_pair_dimensions(
                self.project.col_widths,
                idx,
                new_left,
                new_right,
                self.project.min_col_width,
                self.project.max_col_width,
            )
        else:
            top_sum = sum(self.project.row_heights[:idx])
            bottom_sum = sum(self.project.row_heights[: idx + 2])
            model_y = (event.y - oy) / scale
            new_top = int(round(model_y - top_sum))
            new_bottom = int(round(bottom_sum - model_y))
            self._set_pair_dimensions(
                self.project.row_heights,
                idx,
                new_top,
                new_bottom,
                self.project.min_row_height,
                self.project.max_row_height,
            )
        self.project.clamp_dimensions()
        self.draw_preview()
        self.output_size_var.set(f"{self.project.output_width} x {self.project.output_height}px")

    @staticmethod
    def _set_pair_dimensions(values: list[int], idx: int, first: int, second: int, min_func, max_func) -> None:
        total = values[idx] + values[idx + 1]
        min_first = max(32, int(min_func(idx)))
        min_second = max(32, int(min_func(idx + 1)))
        max_first = max(min_first, int(max_func(idx)))
        max_second = max(min_second, int(max_func(idx + 1)))
        total = max(total, min_first + min_second)
        first = max(min_first, min(first, max_first))
        second = total - first
        if second < min_second:
            second = min_second
            first = total - second
        if first < min_first:
            first = min_first
            second = total - first
        if second > max_second:
            second = max_second
            first = total - second
        if first > max_first:
            first = max_first
            second = total - first
        values[idx] = int(first)
        values[idx + 1] = int(max(min_second, second))

    def enable_file_drop(self) -> bool:
        if self.dnd_files_type is None:
            return False
        try:
            for widget in (self.root, self.canvas):
                widget.drop_target_register(self.dnd_files_type)
                widget.dnd_bind("<<Drop>>", self.on_file_drop)
            return True
        except Exception as exc:  # pragma: no cover - depends on local Tk DND package
            self.status_var.set(f"拖入注册失败，可继续用加入图片按钮：{exc}")
            return False

    def on_file_drop(self, event) -> None:
        try:
            paths = list(self.root.tk.splitlist(event.data))
        except Exception:
            paths = [event.data]
        self.import_image_paths(paths, sort_by_aspect=True)

    def close(self) -> None:
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()


def make_demo_images(target_dir: Path) -> list[Path]:
    target_dir.mkdir(parents=True, exist_ok=True)
    colors = [(215, 87, 69), (68, 126, 190), (77, 157, 96), (196, 143, 55)]
    sizes = [(900, 900), (900, 900), (900, 1600), (900, 1600)]
    paths: list[Path] = []
    for idx, (color, size) in enumerate(zip(colors, sizes), start=1):
        img = Image.new("RGB", size, color)
        for x in range(0, size[0], 40):
            shade = tuple(max(0, c - (x // 40) % 30) for c in color)
            for y in range(size[1]):
                if x < size[0]:
                    img.putpixel((x, y), shade)
        path = target_dir / f"demo_{idx}.png"
        img.save(path)
        paths.append(path)
    return paths


def run_self_test(output_path: Path) -> None:
    demo_dir = output_path.parent / "_self_test_sources"
    paths = make_demo_images(demo_dir)
    project = GridProject(rows=2, cols=2, no_white=True)
    for idx, path in enumerate(paths):
        row, col = divmod(idx, 2)
        project.set_cell(row, col, load_cell_image(path))
    project.auto_no_white_dimensions()
    result = project.render()
    save_image(result, output_path)
    expected = (1800, 2500)
    if result.size != expected:
        raise RuntimeError(f"Unexpected output size {result.size}, expected {expected}")


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Desktop grid collage tool")
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {APP_VERSION}")
    parser.add_argument("--self-test", type=Path, help="Render a 2x2 sample collage to the given path and exit.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(list(sys.argv[1:] if argv is None else argv))
    if args.self_test:
        run_self_test(args.self_test)
        print(f"self-test ok: {args.self_test}")
        return 0
    app = GridCollageApp()
    app.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
