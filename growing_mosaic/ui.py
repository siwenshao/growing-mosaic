"""Centered text entry and a cached, genuinely blurred mosaic background."""
import pygame


def make_font(size, bold=False):
    # Use the same installed font across Pygame builds on the wall nodes.
    # SysFont falls back to Pygame's bundled font on laptops without DejaVu.
    return pygame.font.SysFont("dejavusans", size, bold=bold)


def wrapped_lines(text, font, width):
    """Return source spans, wrapping at spaces or within an oversized word."""
    lines, start = [], 0
    while start < len(text):
        left, right = start + 1, len(text)
        end = left
        while left <= right:
            middle = (left + right) // 2
            if font.size(text[start:middle])[0] <= width:
                end, left = middle, middle + 1
            else:
                right = middle - 1
        if end < len(text) and not text[end].isspace():
            boundary = next((i + 1 for i in range(end - 1, start, -1)
                             if text[i].isspace()), None)
            if boundary is not None:
                end = boundary
        lines.append((start, end))
        start = end
    return lines or [(0, 0)]


def blurred_background(snapshot, config):
    from PIL import Image, ImageEnhance, ImageFilter
    size = snapshot.get_size()
    small_size = (max(1, size[0] // config.blur_downscale), max(1, size[1] // config.blur_downscale))
    small = pygame.transform.smoothscale(snapshot, small_size)
    image = Image.frombytes("RGB", small_size, pygame.image.tobytes(small, "RGB"))
    image = image.filter(ImageFilter.GaussianBlur(config.blur_strength))
    image = ImageEnhance.Brightness(image).enhance(1 - config.dim_opacity / 255)
    image = image.resize(size, Image.Resampling.BILINEAR)
    return pygame.image.frombytes(image.tobytes(), size, "RGB").convert()


class Input:
    def __init__(self, size, font_size=56):
        self.size = size
        self.font = make_font(min(font_size, max(32, size[0] // 14)))
        self.small_font = make_font(23)
        self.width = min(2460, int(size[0] * .72))
        self.line_height = self.font.get_linesize() + max(8, self.font.get_height() // 6)
        self.visible_lines = max(1, int(size[1] * .55) // self.line_height)
        height = (self.visible_lines - 1) * self.line_height + self.font.get_height()
        self.area = pygame.Rect((size[0] - self.width) // 2, (size[1] - height) // 2,
                                self.width, height)
        self.line_y = self.area.centery + self.font.get_height() // 2 + 12
        self._layout_text = None
        self._lines = []
        self.reset()

    def reset(self):
        self.text = ""
        self.cursor = 0
        self.select_all = False
        self.error = ""

    def handle(self, event):
        if event.type == pygame.TEXTINPUT:
            self.insert(event.text)
        elif event.type == pygame.KEYDOWN:
            if event.key == pygame.K_v and event.mod & (pygame.KMOD_CTRL | pygame.KMOD_META):
                try:
                    if not pygame.scrap.get_init():
                        pygame.scrap.init()
                    pygame.scrap.set_mode(pygame.SCRAP_CLIPBOARD)
                    raw = pygame.scrap.get("text/plain;charset=utf-8") or pygame.scrap.get(pygame.SCRAP_TEXT)
                    if raw:
                        self.insert(raw.decode("utf-8", errors="replace").rstrip("\x00"))
                except pygame.error:
                    self.error = "Clipboard is unavailable."
            elif event.key == pygame.K_a and event.mod & (pygame.KMOD_CTRL | pygame.KMOD_META):
                self.select_all = True
            elif event.key in (pygame.K_BACKSPACE, pygame.K_DELETE):
                if self.select_all:
                    self.text, self.cursor = "", 0
                elif event.key == pygame.K_BACKSPACE and self.cursor:
                    self.text = self.text[:self.cursor - 1] + self.text[self.cursor:]
                    self.cursor -= 1
                elif event.key == pygame.K_DELETE:
                    self.text = self.text[:self.cursor] + self.text[self.cursor + 1:]
                self.select_all = False
            elif event.key in (pygame.K_LEFT, pygame.K_RIGHT, pygame.K_HOME, pygame.K_END):
                if event.key == pygame.K_LEFT:
                    self.cursor = max(0, self.cursor - 1)
                elif event.key == pygame.K_RIGHT:
                    self.cursor = min(len(self.text), self.cursor + 1)
                else:
                    self.cursor = 0 if event.key == pygame.K_HOME else len(self.text)
                self.select_all = False

    def insert(self, text):
        text = text.replace("\n", " ").replace("\r", " ").replace("\x00", "")
        if len(text) + (0 if self.select_all else len(self.text)) > 4096:
            self.error = "Please use a shorter prompt."
            return
        if self.select_all:
            self.text, self.cursor = "", 0
        self.select_all = False
        self.text = self.text[:self.cursor] + text + self.text[self.cursor:]
        self.cursor += len(text)
        self.error = ""

    def draw(self, screen, now):
        if self.text != self._layout_text:
            self._lines = wrapped_lines(self.text, self.font, self.width - 16)
            self._layout_text = self.text
        caret_line = next((i for i, (_, end) in enumerate(self._lines)
                           if self.cursor < end), len(self._lines) - 1)
        first = min(max(0, caret_line - self.visible_lines + 1),
                    max(0, len(self._lines) - self.visible_lines))
        visible = self._lines[first:first + self.visible_lines]
        height = (len(visible) - 1) * self.line_height + self.font.get_height()
        top = self.area.centery - height // 2
        self.line_y = top + height + 12
        clip = screen.get_clip()
        screen.set_clip(clip.clip(self.area))
        if not self.text:
            label = self.font.render("Enter anything", True, (123, 123, 130))
            screen.blit(label, label.get_rect(center=self.area.center))
        else:
            for row, (start, end) in enumerate(visible):
                label = self.font.render(self.text[start:end], True, (248, 248, 248))
                x = self.area.centerx - label.get_width() // 2
                y = top + row * self.line_height
                if self.select_all:
                    pygame.draw.rect(screen, (50, 56, 67), (x, y, label.get_width(), label.get_height()))
                screen.blit(label, (x, y))
                if first + row == caret_line and int(now * 2) % 2 == 0:
                    caret_x = x + self.font.size(self.text[start:self.cursor])[0] + 1
                    pygame.draw.line(screen, "white", (caret_x, y + 5),
                                     (caret_x, y + label.get_height() - 5))
        screen.set_clip(clip)
        pygame.draw.line(screen, (175, 175, 178), (self.area.left, self.line_y),
                         (self.area.right, self.line_y), 1)
        for hidden, y in ((first > 0, top - 30),
                          (first + len(visible) < len(self._lines), self.line_y + 8)):
            if hidden:
                label = self.small_font.render("…", True, (105, 110, 118))
                screen.blit(label, label.get_rect(midtop=(self.area.centerx, y)))
        if self.error:
            label = self.small_font.render(self.error, True, (176, 169, 165))
            screen.blit(label, label.get_rect(midtop=(self.size[0] // 2, self.line_y + 20)))


def thinking(screen, font, now):
    label = font.render("thinking" + "." * (1 + int(now * 2) % 3), True, (184, 184, 188))
    screen.blit(label, label.get_rect(center=screen.get_rect().center))
