import AppKit

let size = 1024
let image = NSImage(size: NSSize(width: size, height: size))
image.lockFocus()
let body = NSBezierPath(roundedRect: NSRect(x: 80, y: 80, width: 864, height: 864), xRadius: 198, yRadius: 198)
NSGradient(starting: NSColor(white: 0.28, alpha: 1), ending: NSColor(white: 0.04, alpha: 1))!.draw(in: body, angle: -62)
let glass = NSBezierPath(ovalIn: NSRect(x: 147, y: 147, width: 730, height: 730))
glass.addClip()
NSColor(srgbRed: 0.027, green: 0.035, blue: 0.08, alpha: 1).setFill()
glass.fill()
func light(_ x: CGFloat, _ y: CGFloat, _ radius: CGFloat, _ color: NSColor) {
    let point = NSPoint(x: x, y: y)
    NSGradient(starting: color, ending: color.withAlphaComponent(0))!.draw(fromCenter: point, radius: 0, toCenter: point, radius: radius, options: [])
}
light(421, 564, 342, NSColor(srgbRed: 0.12, green: 0.25, blue: 1, alpha: 1))
light(568, 407, 295, NSColor(srgbRed: 0.64, green: 0.19, blue: 0.98, alpha: 1))
light(415, 604, 182, NSColor(srgbRed: 0.22, green: 0.86, blue: 1, alpha: 1))
light(644, 398, 186, NSColor(srgbRed: 1, green: 0.38, blue: 0.73, alpha: 1))
image.unlockFocus()
let bitmap = NSBitmapImageRep(data: image.tiffRepresentation!)!
try bitmap.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: CommandLine.arguments[1]))
