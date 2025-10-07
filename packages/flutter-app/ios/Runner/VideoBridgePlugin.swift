import AVFoundation
import Foundation
import Flutter
import Photos
import Contacts

@objc
public class VideoBridgePlugin: NSObject, FlutterPlugin {
    public class func register(with registrar: FlutterPluginRegistrar) {
        guard let controller = UIApplication.shared.delegate?.window??.rootViewController as? FlutterViewController else {
            fatalError("PhotosBridgePlugin cannot find FlutterViewController.")
        }

        let channel = FlutterMethodChannel(name: "plugins.vanguardpipeline.com/video_bridge", binaryMessenger: registrar.messenger())
        let instance = VideoBridgePlugin(controller: controller, messenger: registrar.messenger())
        registrar.addMethodCallDelegate(instance, channel: channel)
    }

    private let controller: FlutterViewController
    private let messenger: FlutterBinaryMessenger

    init(controller: FlutterViewController, messenger: FlutterBinaryMessenger) {
        self.controller = controller
        self.messenger = messenger
    }

    public func handle(_ call: FlutterMethodCall, result: @escaping FlutterResult) {
        switch (call.method) {
        case "startVideoRecording":
            guard
                let path = (call.arguments as! Dictionary<String, AnyObject>)["path"] as? String,
                let frame = (call.arguments as! Dictionary<String, AnyObject>)["frame"] as? FlutterStandardTypedData,
                let timestamp = (call.arguments as! Dictionary<String, AnyObject>)["timestamp"] as? Int64
            else {
                result([:]); return
            }
            print("Start Video Recording: \(timestamp)")
            let data = frame.data
            self.startVideoRecording(path: path, initialFrameImage: data, timestamp: timestamp, result: result)
        case "appendVideoFrame":
            guard
                let frame = (call.arguments as! Dictionary<String, AnyObject>)["frame"] as? FlutterStandardTypedData,
                let timestamp = (call.arguments as! Dictionary<String, AnyObject>)["timestamp"] as? Int64
            else {
                result([:]); return
            }
            print("Append Frame: \(timestamp)")
            let data = frame.data
            self.queueVideoFrames(frameImage: data, timestamp: timestamp, result: result)
        case "stopVideoRecording":
            print("Stop Video Recording")
            self.stopVideoRecording(result: result)
        default:
            result(FlutterMethodNotImplemented)
        }
    }
    
    private var videoStartTime: Int64?
    private var videoWriter: AVAssetWriter?
    private var videoWriterInput: AVAssetWriterInput?
    private var videoWriterBuffer: AVAssetWriterInputPixelBufferAdaptor?
    
    private let framesPerSecond: Int32 = 30
    private var currentFrame: Int64 = 0
    private var currentFrameImage: Data?
    private var videoFrameQueue: Array<Dictionary<String,Any>> = []
    
    public func startVideoRecording(path: String, initialFrameImage: Data, timestamp: Int64, result: @escaping FlutterResult) {
        // Output video dimensions are inferred from the first image asset
        let canvasSize = self.dimensionsOfImage(imageData: initialFrameImage)
        if (canvasSize == CGSize.zero) { result(["error": "Failed to infer video dimensions."]); return }
        
        let videoOutputURL = URL(fileURLWithPath: path)
        do { try FileManager.default.removeItem(at: videoOutputURL) } catch {}
        
        do {
            try self.videoWriter = AVAssetWriter(outputURL: videoOutputURL, fileType: AVFileType.mp4)
        } catch {
            self.videoWriter = nil
        }
        guard let videoWriter = self.videoWriter else { result(["error": "Failed to initialize video writer."]); return }
        videoWriter.movieFragmentInterval = CMTime(seconds: 10.0, preferredTimescale: 1)
        
        let videoSettings: [String : AnyObject] = [
            AVVideoCodecKey: AVVideoCodecType.h264 as AnyObject,
            AVVideoWidthKey: canvasSize.width as AnyObject,
            AVVideoHeightKey: canvasSize.height as AnyObject,
//            AVVideoCompressionPropertiesKey : [
//                AVVideoAverageBitRateKey : NSInteger(1000000),
//                AVVideoMaxKeyFrameIntervalKey : NSInteger(16),
//                AVVideoProfileLevelKey : AVVideoProfileLevelH264BaselineAutoLevel
//            ]
        ]
        
        let videoWriterInput = AVAssetWriterInput(mediaType: AVMediaType.video, outputSettings: videoSettings)
        videoWriterInput.expectsMediaDataInRealTime = true
        self.videoWriterInput = videoWriterInput
        
        let sourceBufferAttributes = [
            (kCVPixelBufferPixelFormatTypeKey as String): Int(kCVPixelFormatType_32ARGB),
            (kCVPixelBufferWidthKey as String): Float(canvasSize.width),
            (kCVPixelBufferHeightKey as String): Float(canvasSize.height),
        ] as [String : Any]
        
        let videoWriterBuffer = AVAssetWriterInputPixelBufferAdaptor(
            assetWriterInput: videoWriterInput,
            sourcePixelBufferAttributes: sourceBufferAttributes
        )
        self.videoWriterBuffer = videoWriterBuffer
        
        videoWriter.add(videoWriterInput)
        if (!videoWriter.startWriting()) { result(["error": "Failed to start writing video."]); return }
        
        videoWriter.startSession(atSourceTime: CMTime.zero)
        
        self.videoStartTime = timestamp
        self.currentFrame = 0
        self.currentFrameImage = nil
        self.drainVideoFrameQueue()
        self.queueVideoFrames(frameImage: initialFrameImage, timestamp: timestamp, result: result)
    }
    
    private func queueVideoFrames(frameImage: Data, timestamp: Int64, result: @escaping FlutterResult) {
        guard let videoStartTime = self.videoStartTime else { result([:]); return }
        
        let frame: Int64 = (timestamp - videoStartTime) * Int64(self.framesPerSecond) / 1000
        if (frame <= self.currentFrame && self.currentFrameImage != nil) { result([:]); return } // skipping
        
        if let currentFrameImage = self.currentFrameImage, self.currentFrame < frame {
            for i in (self.currentFrame + 1)..<frame {
                self.videoFrameQueue.append(["frameImage": currentFrameImage, "frame": i])
            }
        }
        self.videoFrameQueue.append(["frameImage": frameImage, "frame": frame, "result": result]);
        self.currentFrame = frame
        self.currentFrameImage = frameImage
        self.processVideoFrameQueue()
    }
    
    private func processVideoFrameQueue() {
        guard let videoWriterInput = self.videoWriterInput, let videoWriterBuffer = self.videoWriterBuffer else {
            self.drainVideoFrameQueue()
            return
        }
        
        while (videoWriterInput.isReadyForMoreMediaData && !self.videoFrameQueue.isEmpty) {
            let entry = self.videoFrameQueue.remove(at: 0)
            let frameImage: Data = entry["frameImage"] as! Data
            let frame: Int64 = entry["frame"] as! Int64
            let result: FlutterResult? = entry["result"] as? FlutterResult
            
            let time = CMTimeMake(value: frame, timescale: self.framesPerSecond)
            let success = self.appendPixelBufferForImageAtURL(frameImage, pixelBufferAdaptor: videoWriterBuffer, presentationTime: time)
            
            guard let result = result else { continue }
            if (success) {
                result([:])
            } else {
                result([:])
            }
        }
        
        if (!self.videoFrameQueue.isEmpty) {
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.01) {
                self.processVideoFrameQueue()
            }
        }
    }
    
    private func drainVideoFrameQueue() {
        while (!self.videoFrameQueue.isEmpty) {
            let entry = self.videoFrameQueue.remove(at: 0)
            let result: FlutterResult? = entry["result"] as? FlutterResult
            
            guard let result = result else { continue }
            result([:])
        }
    }
    
    public func stopVideoRecording(result: @escaping FlutterResult) {
        self.drainVideoFrameQueue();
        guard let videoWriter = self.videoWriter, let videoWriterInput = self.videoWriterInput else { result([:]); return }
        
        videoWriterInput.markAsFinished()
        videoWriter.finishWriting {
            self.videoStartTime = nil
            self.videoWriter = nil
            self.videoWriterInput = nil
            self.videoWriterBuffer = nil
            result([:])
        }
    }
    
    func dimensionsOfImage(imageData: Data) -> CGSize {
        guard let image = UIImage(data: imageData) else { return CGSize.zero }
        return image.size
    }
    
    func appendPixelBufferForImageAtURL(_ imageData: Data, pixelBufferAdaptor: AVAssetWriterInputPixelBufferAdaptor, presentationTime: CMTime) -> Bool {
        var appendSucceeded = false
        
        autoreleasepool {
            if let image = UIImage(data: imageData), let pixelBufferPool = pixelBufferAdaptor.pixelBufferPool {
                let pixelBufferPointer = UnsafeMutablePointer<CVPixelBuffer?>.allocate(capacity: 1)
                let status: CVReturn = CVPixelBufferPoolCreatePixelBuffer(
                    kCFAllocatorDefault,
                    pixelBufferPool,
                    pixelBufferPointer
                )
                
                if let pixelBuffer = pixelBufferPointer.pointee, status == 0 {
                    self.fillPixelBufferFromImage(image, pixelBuffer: pixelBuffer)
                    
                    appendSucceeded = pixelBufferAdaptor.append(
                        pixelBuffer,
                        withPresentationTime: presentationTime
                    )
                    
                    pixelBufferPointer.deinitialize(count: 1)
                } else {
                    NSLog("error: Failed to allocate pixel buffer from pool")
                }
                
                pixelBufferPointer.deallocate()
            }
        }
        
        return appendSucceeded
    }
        
    func fillPixelBufferFromImage(_ image: UIImage, pixelBuffer: CVPixelBuffer) {
        CVPixelBufferLockBaseAddress(pixelBuffer, CVPixelBufferLockFlags(rawValue: 0))
        
        let pixelData = CVPixelBufferGetBaseAddress(pixelBuffer)
        let rgbColorSpace = CGColorSpaceCreateDeviceRGB()
        let context = CGContext(
            data: pixelData,
            width: Int(image.size.width),
            height: Int(image.size.height),
            bitsPerComponent: 8,
            bytesPerRow: CVPixelBufferGetBytesPerRow(pixelBuffer),
            space: rgbColorSpace,
            bitmapInfo: CGImageAlphaInfo.premultipliedFirst.rawValue
        )
        
        context?.clear(CGRect(x: 0, y: 0, width: CVPixelBufferGetWidth(pixelBuffer), height: CVPixelBufferGetHeight(pixelBuffer)))
        context?.draw(image.cgImage!, in: CGRect(x: 0, y: 0, width: image.size.width, height: image.size.height))
        
        CVPixelBufferUnlockBaseAddress(pixelBuffer, CVPixelBufferLockFlags(rawValue: 0))
    }
}
