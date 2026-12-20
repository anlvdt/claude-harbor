import AppKit

// Render each icon family at its own scale. Increase contrast and simplify the
// silhouette for the smallest Finder and Dock representations.
let folder = URL(fileURLWithPath: CommandLine.arguments[1])
try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)

func color(_ rgb: Int, alpha: CGFloat = 1) -> NSColor {
    NSColor(srgbRed: CGFloat(rgb >> 16) / 255, green: CGFloat((rgb >> 8) & 255) / 255,
            blue: CGFloat(rgb & 255) / 255, alpha: alpha)
}

func tile(_ x: CGFloat, _ y: CGFloat, width: CGFloat, top: Int, bottom: Int, small: Bool) {
    let rect = NSRect(x: x, y: y, width: width, height: width)
    let radius = width * 0.245
    let path = NSBezierPath(roundedRect: rect, xRadius: radius, yRadius: radius)
    NSGraphicsContext.saveGraphicsState()
    let shadow = NSShadow()
    shadow.shadowOffset = NSSize(width: 4, height: -13)
    shadow.shadowBlurRadius = small ? 10 : 24
    shadow.shadowColor = color(0x09132C, alpha: 0.36)
    shadow.set()
    color(bottom).setFill()
    path.fill()
    NSGraphicsContext.restoreGraphicsState()
    NSGradient(starting: color(top), ending: color(bottom))!.draw(in: path, angle: -68)
    if !small {
        NSGraphicsContext.saveGraphicsState()
        path.addClip()
        path.lineWidth = 11
        NSColor.white.withAlphaComponent(0.32).setStroke()
        path.stroke()
        NSGraphicsContext.restoreGraphicsState()
    }
}

func drawIcon(size: Int) {
    let small = size <= 32
    let edge: CGFloat = small ? 56 : 90
    let step: CGFloat = small ? 144 : 125
    let side = 1024 - 2 * (edge + step)
    tile(edge, edge + 2 * step, width: side, top: 0x334B81, bottom: 0x112345, small: small)
    tile(edge + step, edge + step, width: side, top: 0x48E4DA, bottom: 0x027E91, small: small)
    tile(edge + step * 2, edge, width: side, top: 0xFF935F, bottom: 0xD4482C, small: small)

    // A hand-cut radial mark. Keep a solid hub and open gaps between rays.
    let cx = 512 + step, cy = 512 - step
    let radius = side * (small ? 0.405 : 0.385)
    let lengths: [CGFloat] = [1, 0.89, 1, 0.93, 0.96, 0.91, 1, 0.94, 0.99, 0.90, 1, 0.94]
    let offsets: [CGFloat] = [0, 3, -1, 2, 0, 1, -2, 2, 0, 2, -1, 1]
    let count = size == 16 ? 8 : lengths.count
    let mark = NSBezierPath()
    func point(_ angle: CGFloat, _ length: CGFloat, _ offset: CGFloat) -> NSPoint {
        NSPoint(x: cx + radius * (length * cos(angle) - offset * sin(angle)),
                y: cy + radius * (length * sin(angle) + offset * cos(angle)))
    }
    for i in 0..<count {
        let angle = (CGFloat(i) * 360 / CGFloat(count) + offsets[i] - 8) * .pi / 180
        let tip = lengths[i]
        let half: CGFloat = size == 16 ? 0.15 : (small ? 0.102 : 0.088)
        let start = point(angle, tip - 0.035, -half)
        if i == 0 { mark.move(to: start) } else { mark.line(to: start) }
        mark.line(to: point(angle, tip, -half * 0.68))
        mark.line(to: point(angle, tip - 0.012, half * 0.72))
        mark.line(to: point(angle, tip - 0.046, half))
        mark.line(to: point(angle + .pi / CGFloat(count), small ? 0.34 : 0.27, 0))
    }
    mark.close()
    color(0xFFFAED).setFill()
    mark.fill()
}

for (size, name) in [(16,"16x16"),(32,"16x16@2x"),(32,"32x32"),(64,"32x32@2x"),(128,"128x128"),(256,"128x128@2x"),(256,"256x256"),(512,"256x256@2x"),(512,"512x512"),(1024,"512x512@2x")] {
    let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: size, pixelsHigh: size, bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: rep)
    let scale = CGFloat(size) / 1024
    NSGraphicsContext.current!.cgContext.scaleBy(x: scale, y: scale)
    drawIcon(size: size)
    NSGraphicsContext.restoreGraphicsState()
    try rep.representation(using: .png, properties: [:])!.write(to: folder.appendingPathComponent("icon_\(name).png"))
}
