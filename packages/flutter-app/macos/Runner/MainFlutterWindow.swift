import Cocoa
import FlutterMacOS

class MainFlutterWindow: NSWindow {
  override func awakeFromNib() {
    let flutterViewController = FlutterViewController.init()
    
    // Set fixed window size to 1133 × 744 pixels
    let fixedSize = NSSize(width: 1133, height: 744)
    self.setContentSize(fixedSize)
    
    // Set minimum and maximum size to prevent resizing
    self.minSize = fixedSize
    self.maxSize = fixedSize
    
    // Make window non-resizable
    self.styleMask.remove(.resizable)
    
    // Center the window on screen
    self.center()
    
    self.contentViewController = flutterViewController

    RegisterGeneratedPlugins(registry: flutterViewController)

    super.awakeFromNib()
  }
}
