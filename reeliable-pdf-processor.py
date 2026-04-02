"""
Universal Shipping Label PDF Processor
Supports: BlueDart, ShipyBox (and similar formats)
Auto-detects label format and applies the best cropping strategy.
"""

import cv2
import numpy as np
import fitz  # PyMuPDF - no poppler needed on Windows
from PIL import Image
import img2pdf
import os
import sys
import datetime
import io
import argparse

# Quality settings
DETERMINED_DPI = 450


# ── BlueDart: contour-based detection ────────────────────────────────────────

def find_bluedart_label_bounds(img_cv):
    """
    Find the BlueDart shipping label by locating the largest bordered rectangle.
    Works well when the label has a clear outer border/frame.
    """
    height, width = img_cv.shape[:2]
    gray = cv2.cvtColor(img_cv, cv2.COLOR_BGR2GRAY)

    _, binary = cv2.threshold(gray, 200, 255, cv2.THRESH_BINARY_INV)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
    dilated = cv2.dilate(binary, kernel, iterations=2)
    contours, _ = cv2.findContours(dilated, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    if contours:
        min_area = (height * width) * 0.05
        best_rect = None
        best_area = 0

        for contour in contours:
            area = cv2.contourArea(contour)
            if area < min_area:
                continue
            peri = cv2.arcLength(contour, True)
            approx = cv2.approxPolyDP(contour, 0.02 * peri, True)
            if len(approx) >= 4 and area > best_area:
                x, y, w, h = cv2.boundingRect(contour)
                aspect_ratio = w / h if h > 0 else 0
                if 0.3 < aspect_ratio < 2.0:
                    best_rect = (x, y, w, h)
                    best_area = area
        if best_rect:
            return best_rect

    # Fallback: bounding box of all content
    _, binary_tight = cv2.threshold(gray, 245, 255, cv2.THRESH_BINARY_INV)
    coords = cv2.findNonZero(binary_tight)
    if coords is not None:
        return cv2.boundingRect(coords)
    return None


# ── ShipyBox: density-profile-based detection ─────────────────────────────────

def find_shipybox_label_bounds(img_cv):
    """
    Find the ShipyBox shipping label by analysing vertical content density.
    Excludes thin header rows (date/title lines) and thin footer rows (URL/page numbers).
    Works well when the label spans most of the page with minor fringe elements.
    """
    height, width = img_cv.shape[:2]
    gray = cv2.cvtColor(img_cv, cv2.COLOR_BGR2GRAY)

    _, binary = cv2.threshold(gray, 245, 255, cv2.THRESH_BINARY_INV)
    vertical_profile = np.sum(binary, axis=1)
    content_threshold = width * 0.03

    content_rows = np.where(vertical_profile > content_threshold)[0]
    if len(content_rows) == 0:
        return None

    min_gap_size = int(30 * DETERMINED_DPI / 300)
    content_blocks = []
    block_start = content_rows[0]
    prev_row = content_rows[0]

    for row in content_rows[1:]:
        if row - prev_row > min_gap_size:
            content_blocks.append((block_start, prev_row))
            block_start = row
        prev_row = row
    content_blocks.append((block_start, prev_row))

    substantial_height = int(40 * DETERMINED_DPI / 300)
    main_top = content_rows[0]
    main_bottom = content_rows[-1]

    if len(content_blocks) >= 2:
        first_block_height = content_blocks[0][1] - content_blocks[0][0]
        if first_block_height < substantial_height:
            main_top = content_blocks[1][0]
        else:
            main_top = content_blocks[0][0]

    if len(content_blocks) >= 2:
        last_block_height = content_blocks[-1][1] - content_blocks[-1][0]
        last_block_center = (content_blocks[-1][0] + content_blocks[-1][1]) / 2
        if last_block_height < substantial_height and last_block_center > height * 0.8:
            main_bottom = content_blocks[-2][1]

    main_region = binary[main_top:main_bottom + 1, :]
    main_coords = cv2.findNonZero(main_region)

    if main_coords is not None:
        mx, my, mw, mh = cv2.boundingRect(main_coords)
        return (mx, main_top + my, mw, mh)
    return (0, main_top, width, main_bottom - main_top)


# ── Auto-detect which method gives the better crop ──────────────────────────

def _coverage(rect, img_h, img_w):
    """Fraction of the image area covered by the detected rect."""
    if rect is None:
        return 0.0
    _, _, w, h = rect
    return (w * h) / (img_h * img_w)


def find_best_bounds(img_cv):
    """
    Run both detectors and pick the one with better coverage.
    BlueDart contour wins if it finds a well-framed rectangle.
    ShipyBox density wins when there's no clear outer border.
    """
    height, width = img_cv.shape[:2]

    bd_rect = find_bluedart_label_bounds(img_cv)
    sb_rect = find_shipybox_label_bounds(img_cv)

    bd_cov = _coverage(bd_rect, height, width)
    sb_cov = _coverage(sb_rect, height, width)

    print(f"    BlueDart coverage: {bd_cov:.2%}  |  ShipyBox coverage: {sb_cov:.2%}")

    # BlueDart wins only for clearly dominant crops (40–70% coverage).
    # Below 40%: likely a small inner element (barcode box, sub-section border) → use ShipyBox.
    # Above 70%: likely an inner frame on a full-page label → use ShipyBox.
    if bd_rect and 0.40 < bd_cov < 0.70:
        print("    Using BlueDart contour detection")
        return bd_rect
    elif sb_rect:
        print("    Using ShipyBox density detection")
        return sb_rect
    elif bd_rect:
        return bd_rect
    return None


# ── Border / margin helper ────────────────────────────────────────────────────

def add_border_and_margins(img_cv, inner_margin=5, border_width=2, outer_margin=20):
    h, w = img_cv.shape[:2]
    total_pad = outer_margin + border_width + inner_margin
    new_w = w + (2 * total_pad)
    new_h = h + (2 * total_pad)
    canvas = np.ones((new_h, new_w, 3), dtype=np.uint8) * 255
    canvas[total_pad:total_pad + h, total_pad:total_pad + w] = img_cv
    cv2.rectangle(canvas,
                  (outer_margin, outer_margin),
                  (new_w - outer_margin - 1, new_h - outer_margin - 1),
                  (0, 0, 0), border_width)
    return canvas


# ── Main processor ────────────────────────────────────────────────────────────

def process_shipping_label_pdf(input_pdf_path, output_dir=None):
    """
    Process any shipping label PDF (BlueDart or ShipyBox) using PyMuPDF.
    Auto-detects the label format and applies the best cropping strategy.
    """
    if output_dir is None:
        output_dir = os.path.dirname(input_pdf_path) or "."

    try:
        doc = fitz.open(input_pdf_path)
    except Exception as e:
        print(f"Error opening PDF: {e}")
        sys.exit(1)

    processed_images = []
    zoom = DETERMINED_DPI / 72
    matrix = fitz.Matrix(zoom, zoom)

    for page_num in range(len(doc)):
        page = doc.load_page(page_num)
        pix = page.get_pixmap(matrix=matrix)

        img_data = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
        if pix.n == 4:
            img_cv = cv2.cvtColor(img_data, cv2.COLOR_RGBA2BGR)
        else:
            img_cv = cv2.cvtColor(img_data, cv2.COLOR_RGB2BGR)

        height, width = img_cv.shape[:2]
        print(f"Page {page_num + 1}: size {width}x{height} px")

        bounds = find_best_bounds(img_cv)

        if bounds:
            x, y, w, h = bounds
            print(f"    Crop: x={x}, y={y}, w={w}, h={h}")
            pad = int(5 * DETERMINED_DPI / 300)
            crop_x1 = max(0, x - pad)
            crop_y1 = max(0, y - pad)
            crop_x2 = min(width, x + w + pad)
            crop_y2 = min(height, y + h + pad)
            cropped = img_cv[crop_y1:crop_y2, crop_x1:crop_x2]
        else:
            print(f"    Could not detect bounds, using full page")
            cropped = img_cv

        scale = DETERMINED_DPI / 300
        final_img = add_border_and_margins(
            cropped,
            inner_margin=int(10 * scale),
            border_width=int(4 * scale),
            outer_margin=int(40 * scale)
        )
        final_pil = Image.fromarray(cv2.cvtColor(final_img, cv2.COLOR_BGR2RGB))
        processed_images.append(final_pil)

    doc.close()

    today = datetime.datetime.now().strftime('%d-%b-%Y')
    timestamp = datetime.datetime.now().strftime('%H%M%S')
    output_filename = f"{today}-{timestamp}.pdf"
    output_path = os.path.join(output_dir, output_filename)

    png_bytes_list = []
    for img in processed_images:
        buf = io.BytesIO()
        img.save(buf, format='PNG', optimize=False)
        png_bytes_list.append(buf.getvalue())

    with open(output_path, "wb") as f:
        f.write(img2pdf.convert(png_bytes_list))

    print(f"SUCCESS: Created: {output_path}")
    return output_path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Universal Shipping Label PDF Processor (BlueDart + ShipyBox)")
    parser.add_argument("input_file", help="Path to the source PDF file")
    parser.add_argument("--output_dir", help="Directory to save the processed file", default=None)

    args = parser.parse_args()

    if not os.path.exists(args.input_file):
        print(f"Error: File {args.input_file} not found.")
        sys.exit(1)

    final_path = process_shipping_label_pdf(args.input_file, args.output_dir)
    print(f"OUTPUT_PATH:{os.path.abspath(final_path)}")
