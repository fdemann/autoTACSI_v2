class FileWatcher:
    """Just watches folder and calls callback. That's it."""
    
    def __init__(self, folder, callback):
        self.folder = folder
        self.callback = callback  # callback(filepath)
    
    def start(self):
        # Use watchdog library
        # When new .tif appears: self.callback(path)
    
    def stop(self):
        # Stop watching