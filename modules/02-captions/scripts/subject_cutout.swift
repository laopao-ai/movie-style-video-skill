import Foundation
import Vision
import CoreImage
import AppKit

// Usage: swift subject_cutout.swift <input_image> <output_fg.png> [--json]
let args = CommandLine.arguments
guard args.count >= 3 else {
    fputs("Usage: swift subject_cutout.swift <input_image> <output_fg.png> [--json]\n", stderr)
    exit(1)
}

let inputURL = URL(fileURLWithPath: args[1])
let outputURL = URL(fileURLWithPath: args[2])
let emitJSON = args.contains("--json")

guard let ciInput = CIImage(contentsOf: inputURL) else {
    fputs("Error: Failed to load image at \(args[1])\n", stderr)
    exit(1)
}

let imgW = ciInput.extent.width
let imgH = ciInput.extent.height

let handler = VNImageRequestHandler(ciImage: ciInput, options: [:])
let segReq = VNGeneratePersonSegmentationRequest()
segReq.qualityLevel = .accurate
segReq.outputPixelFormat = kCVPixelFormatType_OneComponent8
segReq.usesCPUOnly = true

let faceReq = VNDetectFaceRectanglesRequest()
faceReq.usesCPUOnly = true

do {
    try handler.perform([segReq, faceReq])
    guard let segResult = segReq.results?.first else {
        fputs("Error: No person detected for segmentation\n", stderr)
        exit(1)
    }

    let rawMask = CIImage(cvPixelBuffer: segResult.pixelBuffer)
    let scaleX = imgW / rawMask.extent.width
    let scaleY = imgH / rawMask.extent.height
    let scaledMask = rawMask
        .transformed(by: CGAffineTransform(scaleX: scaleX, y: scaleY))
        .applyingFilter("CIGaussianBlur", parameters: [kCIInputRadiusKey: 0.7])
        .cropped(to: ciInput.extent)

    let clearBG = CIImage(color: CIColor(red: 0, green: 0, blue: 0, alpha: 0)).cropped(to: ciInput.extent)
    let blended = ciInput.applyingFilter("CIBlendWithMask", parameters: [
        kCIInputBackgroundImageKey: clearBG,
        kCIInputMaskImageKey: scaledMask
    ])

    let context = CIContext()
    guard let cgImage = context.createCGImage(blended, from: ciInput.extent) else {
        fputs("Error: Failed to render CGImage\n", stderr)
        exit(1)
    }

    let rep = NSBitmapImageRep(cgImage: cgImage)
    guard let pngData = rep.representation(using: .png, properties: [:]) else {
        fputs("Error: Failed to encode PNG\n", stderr)
        exit(1)
    }
    try pngData.write(to: outputURL)

    // Compute head bounding box in 1920x1080 coordinates for center-split behind-subject typography
    var headCenterX = 960.0
    var headCenterY = 380.0
    var headWidthPx = 240.0
    var faceFound = false

    if let primaryFace = faceReq.results?.max(by: { $0.boundingBox.width * $0.boundingBox.height < $1.boundingBox.width * $1.boundingBox.height }) {
        faceFound = true
        let bb = primaryFace.boundingBox
        headCenterX = Double(bb.midX) * 1920.0
        // Vision Y is bottom-up; convert to CSS top-down
        headCenterY = (1.0 - Double(bb.midY)) * 1080.0
        headWidthPx = Double(bb.width) * 1920.0
    }

    // Rule: never let the head obscure core Chinese strokes; allow ~10-15% edge tuck near ears/shoulders
    let recommendedSplitGapPx = max(280.0, min(420.0, round(headWidthPx * 1.12)))

    if emitJSON {
        let info: [String: Any] = [
            "output": outputURL.path,
            "sourceWidth": Int(imgW),
            "sourceHeight": Int(imgH),
            "faceDetected": faceFound,
            "canvas1080p": [
                "headCenterX": Int(round(headCenterX)),
                "headCenterY": Int(round(headCenterY)),
                "headWidthPx": Int(round(headWidthPx)),
                "recommendedSplitGapPx": Int(recommendedSplitGapPx)
            ]
        ]
        let jsonData = try JSONSerialization.data(withJSONObject: info, options: [.prettyPrinted, .sortedKeys])
        if let str = String(data: jsonData, encoding: .utf8) {
            print(str)
        }
    } else {
        print("OK: \(outputURL.path) (\(cgImage.width)x\(cgImage.height)) | headCenterX=\(Int(round(headCenterX))) recommendedSplitGapPx=\(Int(recommendedSplitGapPx))")
    }
} catch {
    fputs("Error: \(error)\n", stderr)
    exit(1)
}
