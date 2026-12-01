"""A small, offline ttk theme; native widget behavior and no extra dependencies."""
import math
import struct
import tkinter as tk
from tkinter import ttk
import zlib

# OctoLab official Brand01 · 墨赭 palette (octoooo.com)
BG, INK, MUTED = '#F6F3EC', '#1C201D', '#555B55'
BLUE, BORDER = '#9E4B2E', '#DCDAD0'


def _image(master, width, height, sample):
    """Antialiased RGBA artwork for ttk's stretchable image elements."""
    data = bytearray()
    for y in range(height):
        data.append(0)  # PNG scanline filter
        for x in range(width):
            pixels = [sample(x + (i + .5) / 4, y + (j + .5) / 4)
                      for i in range(4) for j in range(4)]
            visible = [p for p in pixels if p is not None]
            if visible:
                data.extend(round(sum(p[c] for p in visible) / len(visible)) for c in range(3))
                data.append(round(255 * len(visible) / 16))
            else:
                data.extend((0, 0, 0, 0))

    def chunk(kind, content):
        return (struct.pack('!I', len(content)) + kind + content +
                struct.pack('!I', zlib.crc32(kind + content) & 0xffffffff))

    png = (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('!2I5B', width, height, 8, 6, 0, 0, 0)) +
           chunk(b'IDAT', zlib.compress(bytes(data))) + chunk(b'IEND', b''))
    return tk.PhotoImage(master=master, data=png)


def _rgb(color):
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))


def _rounded(master, size, radius, fill, outline=None, stroke=1):
    fill, outline = _rgb(fill), _rgb(outline or fill)

    def inside(x, y, inset):
        r = max(0, radius - inset)
        if not (inset <= x <= size - inset and inset <= y <= size - inset):
            return False
        cx = min(max(x, inset + r), size - inset - r)
        cy = min(max(y, inset + r), size - inset - r)
        return (x - cx) ** 2 + (y - cy) ** 2 <= r ** 2

    return _image(master, size, size, lambda x, y:
                  (fill if inside(x, y, stroke) else outline) if inside(x, y, 0) else None)


def _chevron(master, scale, color):
    size, ink = round(16 * scale), _rgb(color)

    def sample(x, y):
        x, y = x / scale, y / scale
        for x1, y1, x2, y2 in ((4, 6, 8, 10), (8, 10, 12, 6)):
            t = max(0, min(1, ((x - x1) * (x2 - x1) + (y - y1) * (y2 - y1)) / 32))
            if math.hypot(x - x1 - t * (x2 - x1), y - y1 - t * (y2 - y1)) <= .8:
                return ink
        return None

    return _image(master, size, size, sample)


def _image_controls(root, style, font, scale, px):
    """Rounded controls for platforms without Windows' per-tile GDI cost."""
    images = []
    # Tcl owns the elements but Python must keep their PhotoImages alive.
    root._bb10_theme_images = images

    def rounded(name, colors, radius=6, stroke=1):
        states = []
        for state, fill, border in colors:
            image = _rounded(root, px(radius * 2 + 4), px(radius), fill, border, px(stroke))
            images.append(image)
            states.append((state, image))
        style.element_create(name, 'image', states[0][1],
                             *[(state, image) for state, image in states[1:]],
                             border=px(radius + 1), sticky='nsew')

    neutral = [('', '#FFFDFA', BORDER), ('disabled', '#EFECE3', '#EFECE3'),
               ('pressed', '#EAE6DC', '#B8B4A9'), ('focus', '#FFFDFA', BLUE),
               ('active', '#FAF7F1', '#949A91')]
    rounded('Surface.button', neutral)
    rounded('Accent.button', [('', BLUE, BLUE), ('disabled', '#E8D4C9', '#E8D4C9'),
                             ('pressed', '#6E311C', '#6E311C'), ('focus', BLUE, '#592615'),
                             ('active', '#843D24', '#843D24')])
    for name, element in (('TButton', 'Surface.button'), ('Accent.TButton', 'Accent.button')):
        style.layout(name, [(element, {'sticky': 'nsew', 'children': [
            ('Button.padding', {'sticky': 'nsew', 'children': [('Button.label', {'sticky': 'nsew'})]})]})])
        style.configure(name, font=(font, 11), padding=(px(14), px(9)), anchor='center',
                        foreground='#FFFDFA' if name.startswith('Accent') else INK)
        style.map(name, foreground=[('disabled', '#8B8F88')])

    for name in ('TEntry', 'TCombobox', 'TSpinbox'):
        style.configure(name, font=(font, 11), padding=(px(10), px(8)), foreground=INK,
                        fieldbackground='#FFFDFA', selectbackground=BLUE, selectforeground='#FFFDFA',
                        borderwidth=0, arrowsize=px(16))
        style.map(name, foreground=[('disabled', '#8B8F88')],
                  fieldbackground=[('disabled', '#EFECE3'), ('readonly', '#FFFDFA')])
    rounded('Surface.field', [('', '#FFFDFA', BORDER), ('disabled', '#EFECE3', '#EFECE3'),
                              ('focus', '#FFFDFA', BLUE), ('active', '#FFFDFA', '#949A91')])
    style.layout('TEntry', [('Surface.field', {'sticky': 'nsew', 'children': [
        ('Entry.padding', {'sticky': 'nsew', 'children': [('Entry.textarea', {'sticky': 'nsew'})]})]})])
    arrow, arrow_disabled = _chevron(root, scale, MUTED), _chevron(root, scale, '#949A91')
    images.extend((arrow, arrow_disabled))
    style.element_create('Surface.downarrow', 'image', arrow, ('disabled', arrow_disabled),
                         sticky='', width=px(30))
    style.layout('TCombobox', [('Surface.field', {'sticky': 'nsew', 'children': [
        ('Surface.downarrow', {'side': 'right', 'sticky': 'ns'}),
        ('Combobox.padding', {'sticky': 'nsew', 'children': [
            ('Combobox.textarea', {'sticky': 'nsew'})]})]})])
    style.layout('TMenubutton', [('Surface.button', {'sticky': 'nsew', 'children': [
        ('Surface.downarrow', {'side': 'right', 'sticky': 'ns'}),
        ('Menubutton.padding', {'sticky': 'nsew', 'children': [
            ('Menubutton.label', {'sticky': 'nsew'})]})]})])
    style.configure('TMenubutton', font=(font, 11), foreground=INK, padding=(px(13), px(9)))
    style.map('TMenubutton', foreground=[('disabled', '#8B8F88')])

    for orientation, side in (('Vertical', 'top'), ('Horizontal', 'left')):
        thumb = orientation + '.Scrollbar.thumb'
        rounded(thumb, [('', '#C5C1B6', '#C5C1B6'), ('pressed', '#616760', '#616760'),
                        ('active', '#949A91', '#949A91')], radius=3)
        style.layout(orientation + '.TScrollbar', [
            (orientation + '.Scrollbar.trough', {'sticky': 'ns' if side == 'top' else 'ew',
             'children': [(thumb, {'sticky': 'nsew'})]})])
        style.configure(orientation + '.TScrollbar', troughcolor=BG, bordercolor=BG,
                        lightcolor=BG, darkcolor=BG, borderwidth=0, arrowsize=px(10))

    rounded('Horizontal.Progressbar.trough', [('', '#EAE6DC', '#EAE6DC')], radius=2)
    rounded('Horizontal.Progressbar.pbar', [('', BLUE, BLUE)], radius=2)
    style.layout('Horizontal.TProgressbar', [('Horizontal.Progressbar.trough', {'sticky': 'ew', 'children': [
        ('Horizontal.Progressbar.pbar', {'side': 'left', 'sticky': 'ns'})]})])
    style.configure('Horizontal.TProgressbar', thickness=px(4), borderwidth=0)

    rounded('Surface.tab', [('', BG, BG), ('selected', '#FFFDFA', BORDER),
                            ('focus', '#F3E7E0', BLUE), ('active', '#F3E7E0', '#F3E7E0')])
    style.layout('TNotebook.Tab', [('Surface.tab', {'sticky': 'nsew', 'children': [
        ('Notebook.padding', {'sticky': 'nsew', 'children': [
            ('Notebook.focus', {'sticky': 'nsew', 'children': [
                ('Notebook.label', {'sticky': 'nsew'})]})]})]})])


def _windows_controls(style, font, px):
    """Use clam's drawing primitives, never tiled PhotoImages, on Windows.

    Tk image elements tile rather than scale their centers. Our small rounded
    images left only a 2-pixel center; a wide control generated thousands of
    GDI/alpha-blend operations on every repaint (Tk 9.0.4). This stalls the
    event loop even without any device work. Keep colors, focus and dimensions
    while inheriting the built-in elements from clam.
    """
    for name in ('TButton', 'Accent.TButton', 'TMenubutton'):
        accent = name == 'Accent.TButton'
        style.configure(name, font=(font, 11), padding=(px(18), px(9)), anchor='center',
                        foreground='#FFFDFA' if accent else INK,
                        background=BLUE if accent else '#FFFDFA',
                        borderwidth=1, relief='flat', focuscolor='#FFFDFA' if accent else BLUE)
        style.map(name, foreground=[('disabled', '#8B8F88')],
                  background=[('disabled', '#E8D4C9' if accent else '#EFECE3'),
                              ('pressed', '#6E311C' if accent else '#EAE6DC'),
                              ('active', '#843D24' if accent else '#FAF7F1')],
                  bordercolor=[('disabled', '#EFECE3'), ('focus', '#592615' if accent else BLUE),
                               ('active', '#949A91')],
                  lightcolor=[('focus', BLUE)], darkcolor=[('focus', BLUE)])
    for name in ('TEntry', 'TCombobox', 'TSpinbox'):
        style.configure(name, font=(font, 11), padding=(px(10), px(8)), foreground=INK,
                        fieldbackground='#FFFDFA', selectbackground=BLUE, selectforeground='#FFFDFA',
                        borderwidth=1, arrowsize=px(16), arrowcolor=MUTED)
        style.map(name, foreground=[('disabled', '#8B8F88')],
                  fieldbackground=[('disabled', '#EFECE3'), ('readonly', '#FFFDFA')],
                  background=[('disabled', '#EFECE3'), ('readonly', '#FFFDFA')],
                  bordercolor=[('focus', BLUE)], lightcolor=[('focus', BLUE)],
                  darkcolor=[('focus', BLUE)], arrowcolor=[('disabled', '#949A91')])
    for orientation, sticky in (('Vertical', 'ns'), ('Horizontal', 'ew')):
        name = orientation + '.TScrollbar'
        style.layout(name, [(orientation + '.Scrollbar.trough', {'sticky': sticky,
            'children': [(orientation + '.Scrollbar.thumb', {'sticky': 'nsew'})]})])
        style.configure(name, background='#C5C1B6', troughcolor=BG, bordercolor=BG,
                        lightcolor='#C5C1B6', darkcolor='#C5C1B6', borderwidth=0,
                        arrowsize=px(10), gripcount=0)
        style.map(name, background=[('pressed', '#616760'), ('active', '#949A91')])
    style.configure('Horizontal.TProgressbar', background=BLUE, troughcolor='#EAE6DC',
                    lightcolor=BLUE, darkcolor=BLUE, bordercolor='#EAE6DC',
                    thickness=px(4), borderwidth=0)


def apply_theme(root, font):
    """Install once per Tcl interpreter, including all child dialogs."""
    style = ttk.Style(root)
    if 'bb10' in style.theme_names():
        style.theme_use('bb10')
        return style
    style.theme_create('bb10', parent='clam')
    style.theme_use('bb10')
    scale = max(1, float(root.tk.call('tk', 'scaling')) / (96 / 72))
    px = lambda value: max(1, round(value * scale))
    if root.tk.call('tk', 'windowingsystem') == 'win32':
        _windows_controls(style, font, px)
    else:
        _image_controls(root, style, font, scale, px)

    style.configure('.', font=(font, 11), background=BG, foreground=INK,
                    bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER)
    style.configure('TFrame', background=BG)
    style.configure('TLabel', background=BG, foreground=INK, font=(font, 11))
    style.configure('TCheckbutton', font=(font, 11), background=BG, foreground=INK,
                    padding=(0, px(4)), indicatorbackground='#FFFDFA', indicatorforeground=BLUE,
                    indicatormargin=(0, 0, px(7), 0), borderwidth=1)
    style.map('TCheckbutton', background=[('active', BG)], foreground=[('disabled', '#8B8F88')])
    style.configure('TNotebook', background=BG, borderwidth=0, tabmargins=(0, 0, 0, px(12)))
    style.configure('TNotebook', bordercolor=BG, lightcolor=BG, darkcolor=BG)
    style.configure('TNotebook.Tab', font=(font, 11), padding=(px(16), px(9)),
                    background=BG, foreground=MUTED, borderwidth=0)
    style.map('TNotebook.Tab', background=[('selected', '#FFFDFA'), ('active', '#F3E7E0')],
              foreground=[('selected', BLUE)])
    style.configure('Treeview', font=(font, 12), rowheight=px(34), background='#FFFDFA',
                    fieldbackground='#FFFDFA', foreground=INK, borderwidth=0)
    style.configure('Treeview.Heading', font=(font, 11, 'bold'), background='#EFECE3',
                    foreground=INK, padding=px(9), relief='flat')
    style.map('Treeview', background=[('selected', '#F3E7E0')], foreground=[('selected', INK)])
    style.configure('TSeparator', background=BORDER)
    for option, value in (('Font', (font, 11)), ('background', '#FFFDFA'), ('foreground', INK),
                          ('selectBackground', '#F3E7E0'), ('selectForeground', INK),
                          ('relief', 'flat'), ('borderWidth', 0), ('highlightThickness', 0)):
        root.option_add('*TCombobox*Listbox.' + option, value)
    return style


class AutoScrollbar(ttk.Scrollbar):
    """Keep standard scrolling; hide the rail when the complete content fits."""
    def set(self, first, last):
        super().set(first, last)
        manager = self.winfo_manager()
        if float(first) <= 0 and float(last) >= 1:
            if manager == 'pack':
                self._placement = ('pack', self.pack_info())
                self.pack_forget()
            elif manager == 'grid':
                self._placement = ('grid', self.grid_info())
                self.grid_remove()
        elif not manager and hasattr(self, '_placement'):
            manager, options = self._placement
            if manager == 'pack':
                siblings = [w for w in self.master.pack_slaves() if w is not self]
                if siblings:
                    options['before'] = siblings[0]
                self.pack(**options)
            else:
                self.grid(**options)
