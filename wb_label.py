# -*- coding: utf-8 -*-
"""
wb_label.py — генерация этикеток Wildberries: точная копия макетов шаблонов.

Пресеты сняты попиксельно с файлов шаблонов (масштаб 15 px/мм):
  "40x58" — template2.png (наклейка на товаре, 40 x 58 мм)
  "50x60" — template.png  (тот же макет, 50 x 60 мм)

Вывод — PNG в разрешении шаблона, с полутоновыми (сглаженными) краями
точно так же, как в самих файлах шаблонов; масштабирование под dpi
принтера выполняет драйвер печати.

Входной файл: одна строка = одна этикетка:  <QR-строка> <цифры>
Например:     *CGXgJo1p 3606892 7117
Первое значение — содержимое QR и Code128-полос,
остальные значения — строки цифр (каждое — отдельная строка).
Пустые строки и строки, начинающиеся с #, игнорируются.
Кодировка файла: UTF-8 или Windows-1251.

Запуск:  python wb_label.py [файл.txt] [папка_вывода]
По умолчанию: labels.txt -> out
"""
import os
import re
import sys

from PIL import Image, ImageDraw, ImageFont
import qrcode
from barcode import Code128

# ================== НАСТРОЙКИ ==================
LABEL = "40x58"       # "40x58" или "50x60" — пресет макета
SCALE = "auto"        # px/мм на выходе: "auto" = идеальный масштаб пресета
                      # (40x58 -> 21, 50x60 -> 42; модули QR получаются целыми,
                      # рендер без ресемплинга). Можно задать число вручную.
ROTATE_90 = False     # True — повернуть готовый PNG на 90°
PDF_FILE = "labels.pdf"   # имя PDF-файла со всеми этикетками; "" — не создавать
# ===============================================

# --- пресет 40x58 (template2.png, 600x870 px) — размеры в мм ---
LAYOUT_40X58 = {
    "label": (40.0, 58.0),
    "wb":   {"cx": 20.0,    "top": 10.6,   "cap": 5.133,  "width": 10.0},
    "mini": {"size": 8.0,   "x1": 1.0,     "x2": 31.0,    "y1": 9.8,    "y2": 39.8},
    "qr":   {"x": 9.533,    "y": 18.267,   "size": 21.0},
    "strip": {"x1": 1.133,  "x2": 31.133,  "w": 8.0,      "quiet": 1.0},
    "digits": {"l1_top": 39.8,  "l1_cap": 2.933, "l2_top": 44.2,
               "l2_cap": 2.8,   "max_w": 14.067, "gap": 1.467},
}
# --- пресет 50x60 (template.png, 750x900 px) — размеры в мм ---
LAYOUT_50X60 = {
    "label": (50.0, 60.0),
    "wb":   {"cx": 24.933,  "top": 5.2,    "cap": 6.133,  "width": 12.0},
    "mini": {"size": 9.967, "x1": 1.067,   "x2": 39.067,  "y1": 5.867,  "y2": 43.867},
    "qr":   {"x": 11.533,   "y": 16.4,     "size": 26.933},
    "strip": {"x1": 1.133,  "x2": 39.067,  "w": 9.967,    "quiet": 1.0},
    "digits": {"l1_top": 46.133, "l1_cap": 3.467, "l2_top": 51.533,
               "l2_cap": 3.333,  "max_w": 16.667, "gap": 1.933},
}

SS = 8  # суперсэмплинг только для Code128-полос (плавные штрихи как в шаблоне)


def font_any(size, candidates):
    for p in candidates:
        try:
            return ImageFont.truetype(p, size)
        except OSError:
            pass
    return ImageFont.load_default()


def font_digit(size):
    return font_any(size, (r"C:\Windows\Fonts\arial.ttf", r"C:\Windows\Fonts\arialbd.ttf"))


def font_wb(size):
    return font_any(size, (r"C:\Windows\Fonts\arialnbd.ttf", r"C:\Windows\Fonts\arialnb.ttf",
                           r"C:\Windows\Fonts\arialbd.ttf", r"C:\Windows\Fonts\arial.ttf"))


def fit_font(draw, text, target_px, mode, maker):
    """Подбор кегля: mode='h' — по высоте знаков, mode='w' — по ширине строки."""
    size = max(8, int(target_px / 0.75))
    for _ in range(6):
        f = maker(size)
        x0, y0, x1, y1 = draw.textbbox((0, 0), text, font=f)
        cur = (y1 - y0) if mode == "h" else (x1 - x0)
        if cur == 0:
            break
        new = max(8, int(round(size * target_px / cur)))
        if new == size:
            break
        size = new
    return maker(size)


def qr_image(text, target_px):
    """QR версии 1 (21 модуль) с ЦЕЛЫМ модулем в пикселях — рендер без
    ресемплинга, идеально ровные модули и углы. Размер может отличаться
    от расчётного не более чем на полмодуля (доли миллиметра)."""
    box = max(2, int(round(target_px / 21.0)))
    qr = qrcode.QRCode(version=1, error_correction=qrcode.constants.ERROR_CORRECT_L,
                       mask_pattern=7, border=0, box_size=box)
    qr.add_data(text)
    qr.make(fit=False)
    return qr.make_image(fill_color="black", back_color="white").convert("1")


def strip_image(text, w_px, h_px):
    """Вертикальная полоса Code128 высотой ровно h_px (высота центрального QR).
    Модуль = h_px / (число модулей + 2 тихие зоны по концам), штрихи горизонтальные."""
    bits = Code128(text).build()[0]
    mw = h_px / (len(bits) + 2.0)          # модуль в px (может быть дробным — как в шаблоне)
    ss = SS
    big = Image.new("L", (w_px * ss, h_px * ss), 255)
    d = ImageDraw.Draw(big)
    for i, b in enumerate(bits):
        if b == "1":
            yy0 = int(round((i + 1) * mw * ss))
            yy1 = int(round((i + 2) * mw * ss))
            if yy1 > yy0:
                d.rectangle((0, yy0, big.width - 1, yy1 - 1), fill=0)
    return big.resize((w_px, h_px), Image.BOX)


def build_label(qr_text, digit_lines, out):
    lay = LAYOUT_40X58 if LABEL == "40x58" else LAYOUT_50X60
    w_mm, h_mm = lay["label"]
    scale = (21 if LABEL == "40x58" else 42) if SCALE == "auto" else SCALE
    pxmm = lambda v: int(round(v * scale))
    W, H = pxmm(w_mm), pxmm(h_mm)

    img = Image.new("L", (W, H), 255)
    d = ImageDraw.Draw(img)

    # --- шапка WB (чёрная, как в шаблоне) ---
    f_wb = fit_font(d, "WB", pxmm(lay["wb"]["width"]), "w", font_wb)
    x0, y0, x1, y1 = d.textbbox((0, 0), "WB", font=f_wb)
    d.text((pxmm(lay["wb"]["cx"]) - (x1 - x0) // 2 - x0, pxmm(lay["wb"]["top"]) - y0),
           "WB", font=f_wb, fill=0)

    # --- большой QR по центру ---
    qsize = pxmm(lay["qr"]["size"])
    bqr = qr_image(qr_text, qsize)
    qx, qy = pxmm(lay["qr"]["x"]), pxmm(lay["qr"]["y"])
    img.paste(bqr, (qx, qy))
    qr_cy = qy + bqr.height // 2

    # --- цифры (две строки, кегль по шаблону) ---
    if digit_lines:
        caps = [lay["digits"]["l1_cap"], lay["digits"]["l2_cap"]]
        tops = [lay["digits"]["l1_top"], lay["digits"]["l2_top"]]
        for i, ln in enumerate(digit_lines[:2]):
            f_d = fit_font(d, ln, pxmm(caps[i]), "h", font_digit)
            bx0, by0, bx1, by1 = d.textbbox((0, 0), ln, font=f_d)
            if bx1 - bx0 > pxmm(lay["digits"]["max_w"]):
                f_d = fit_font(d, ln, pxmm(lay["digits"]["max_w"]), "w", font_digit)
                bx0, by0, bx1, by1 = d.textbbox((0, 0), ln, font=f_d)
            d.text((pxmm(lay["wb"]["cx"]) - (bx1 - bx0) // 2 - bx0, pxmm(tops[i]) - by0),
                   ln, font=f_d, fill=0)
        for j, ln in enumerate(digit_lines[2:]):
            f_d = fit_font(d, ln, pxmm(caps[1]), "h", font_digit)
            bx0, by0, bx1, by1 = d.textbbox((0, 0), ln, font=f_d)
            yy = pxmm(tops[1]) + j * (pxmm(caps[1]) + pxmm(lay["digits"]["gap"]))
            d.text((pxmm(lay["wb"]["cx"]) - (bx1 - bx0) // 2 - bx0, yy - by0), ln, font=f_d, fill=0)

    # --- мини-QR по углам ---
    m = qr_image(qr_text, pxmm(lay["mini"]["size"]))
    for xx in (lay["mini"]["x1"], lay["mini"]["x2"]):
        for yy in (lay["mini"]["y1"], lay["mini"]["y2"]):
            img.paste(m, (pxmm(xx), pxmm(yy)))

    # --- Code128-полосы высотой ровно с центральный QR ---
    qh = bqr.height
    sy = qy                                   # верх полосы = верх QR
    sw = pxmm(lay["strip"]["w"])
    s = strip_image(qr_text, sw, qh)
    for xx in (lay["strip"]["x1"], lay["strip"]["x2"]):
        img.paste(s, (pxmm(xx), sy))

    # сохраняем как в шаблонах: полутоновый PNG со сглаженными краями,
    # без жёсткой бинаризации (её выполнит драйвер принтера)
    if ROTATE_90:
        img = img.transpose(Image.ROTATE_270)
    dpi_meta = scale * 25.4
    img.save(out, dpi=(dpi_meta, dpi_meta))
    return img, dpi_meta


def safe_name(s):
    return re.sub(r"[^\w\-.]", "_", s)[:40] or "label"


def read_lines(path):
    data = open(path, "rb").read()
    for enc in ("utf-8-sig", "cp1251"):
        try:
            return data.decode(enc).splitlines()
        except UnicodeDecodeError:
            continue
    return data.decode("cp1251", errors="replace").splitlines()


def main():
    inp = sys.argv[1] if len(sys.argv) > 1 else "labels.txt"
    outdir = sys.argv[2] if len(sys.argv) > 2 else "out"
    os.makedirs(outdir, exist_ok=True)
    n = 0
    pages = []      # (изображение, dpi) для PDF
    for line in read_lines(inp):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        qr_text = parts[0]
        digits = parts[1:]
        name = safe_name("_".join(digits) if digits else qr_text)
        out = os.path.join(outdir, "%03d_%s.png" % (n + 1, name))
        img, dpi = build_label(qr_text, digits, out)
        if PDF_FILE:
            pages.append(img)
        print("OK:", out)
        n += 1
    if pages and PDF_FILE:
        pdf_path = PDF_FILE if os.path.isabs(PDF_FILE) else os.path.join(outdir, PDF_FILE)
        first, rest = pages[0], pages[1:]
        first.convert("L").save(pdf_path, save_all=True, append_images=[p.convert("L") for p in rest],
                                resolution=dpi)
        print("PDF:", pdf_path, "stranits:", len(pages))
    print("GOTovo. Faylov:", n)


if __name__ == "__main__":
    main()
