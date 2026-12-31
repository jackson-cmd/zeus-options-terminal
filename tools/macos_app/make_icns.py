#!/usr/bin/env python3
"""Make the app icon (.icns) from the terminal's own 512 px icon.

    python tools/macos_app/make_icns.py zeus/options_analyzer/static/icon-512.png build/ZEUS.icns

macOS app icons are a rounded square on a transparent canvas: the body is 824 of 1024 px
with a corner radius of about 22% of the body. The web icon is a full square, so it is
scaled into that body and its corners are cut. Uses AppKit (pyobjc comes with pywebview)
and iconutil, so it runs on macOS only.
"""
import subprocess
import sys
import tempfile
from pathlib import Path

import AppKit
from Foundation import NSMakeRect, NSZeroRect

BODY, RADIUS = 824 / 1024, 0.2237
SIZES = {16: "16x16", 32: "16x16@2x 32x32", 64: "32x32@2x", 128: "128x128", 256: "128x128@2x 256x256",
         512: "256x256@2x 512x512", 1024: "512x512@2x"}


def render(image, px: int, out: Path) -> None:
    rep = AppKit.NSBitmapImageRep.alloc(). \
        initWithBitmapDataPlanes_pixelsWide_pixelsHigh_bitsPerSample_samplesPerPixel_hasAlpha_isPlanar_colorSpaceName_bytesPerRow_bitsPerPixel_(
            None, px, px, 8, 4, True, False, AppKit.NSDeviceRGBColorSpace, 0, 0)
    ctx = AppKit.NSGraphicsContext.graphicsContextWithBitmapImageRep_(rep)
    AppKit.NSGraphicsContext.saveGraphicsState()
    AppKit.NSGraphicsContext.setCurrentContext_(ctx)
    ctx.setImageInterpolation_(AppKit.NSImageInterpolationHigh)
    side = px * BODY
    box = NSMakeRect((px - side) / 2, (px - side) / 2, side, side)
    AppKit.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(box, side * RADIUS, side * RADIUS).addClip()
    image.drawInRect_fromRect_operation_fraction_(box, NSZeroRect, AppKit.NSCompositingOperationSourceOver, 1.0)
    AppKit.NSGraphicsContext.restoreGraphicsState()
    png = rep.representationUsingType_properties_(AppKit.NSBitmapImageFileTypePNG, {})
    if not png.writeToFile_atomically_(str(out), True):
        sys.exit(f"could not write {out}")


def main(src: str, dest: str) -> None:
    image = AppKit.NSImage.alloc().initWithContentsOfFile_(src)
    if image is None:
        sys.exit(f"cannot read {src}")
    with tempfile.TemporaryDirectory() as tmp:
        iconset = Path(tmp) / "ZEUS.iconset"
        iconset.mkdir()
        for px, names in SIZES.items():
            for name in names.split():
                render(image, px, iconset / f"icon_{name}.png")
        Path(dest).parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", dest], check=True)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
