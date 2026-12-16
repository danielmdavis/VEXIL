// Render SVG flags to PNG and report recognized text with bounding boxes.
// Usage: swift scripts/render_ocr.swift <out-dir> <width> <file.svg>...
// Prints one JSON object per file: {"file", "png", "width", "height", "text": [{"s", "x", "y", "w", "h"}]}
// Box coordinates are fractions of the image size with the origin at the top left.
import AppKit
import Vision

let args = CommandLine.arguments
let outDir = URL(fileURLWithPath: args[1])
let targetWidth = Double(args[2])!

for path in args.dropFirst(3) {
    let url = URL(fileURLWithPath: path)
    guard let image = NSImage(contentsOf: url), image.size.width > 0 else {
        FileHandle.standardError.write("could not load \(path)\n".data(using: .utf8)!)
        continue
    }
    let w = Int(targetWidth)
    let h = Int((targetWidth * image.size.height / image.size.width).rounded())
    let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: w, pixelsHigh: h,
                               bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
                               colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: rep)
    NSColor.white.setFill()
    NSRect(x: 0, y: 0, width: w, height: h).fill()
    image.draw(in: NSRect(x: 0, y: 0, width: w, height: h))
    NSGraphicsContext.restoreGraphicsState()

    let png = outDir.appendingPathComponent(url.deletingPathExtension().lastPathComponent + ".png")
    try! rep.representation(using: .png, properties: [:])!.write(to: png)

    var found: [[String: Any]] = []
    let request = VNRecognizeTextRequest { req, _ in
        for obs in (req.results as? [VNRecognizedTextObservation]) ?? [] {
            guard let top = obs.topCandidates(1).first else { continue }
            let b = obs.boundingBox
            var words: [[String: Any]] = []
            let s = top.string
            s.enumerateSubstrings(in: s.startIndex..<s.endIndex, options: .byWords) { word, range, _, _ in
                guard let word = word, let wb = try? top.boundingBox(for: range)?.boundingBox else { return }
                words.append(["s": word, "x": wb.minX, "y": 1 - wb.maxY, "w": wb.width, "h": wb.height])
            }
            found.append(["s": s, "x": b.minX, "y": 1 - b.maxY, "w": b.width, "h": b.height, "words": words])
        }
    }
    request.recognitionLevel = .accurate
    request.usesLanguageCorrection = false
    try? VNImageRequestHandler(cgImage: rep.cgImage!, options: [:]).perform([request])

    let out: [String: Any] = ["file": path, "png": png.path, "width": w, "height": h, "text": found]
    print(String(data: try! JSONSerialization.data(withJSONObject: out), encoding: .utf8)!)
}
