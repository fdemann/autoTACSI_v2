"""
FileWatcher - Monitors folder for new images and calls callback.

Key features:
- Uses watchdog library for efficient file monitoring
- "Always latest" strategy - processes only newest files, skips backlog
- Deletes files after callback processes them
- Tracks seen files to prevent reprocessing
"""
import os
import time
from pathlib import Path
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler


class FileWatcher:
    """Watches folder for new .tif files and calls callback."""
    
    def __init__(self, folder, callback, pattern="*.tif", skip_existing=True, recursive=True):
        """
        Initialize file watcher.
        
        Args:
            folder: Path to watch
            callback: Function to call with filepath when new file appears
            pattern: File pattern to match (default: "*.tif")
            skip_existing: If True, skip files that exist when starting (default: True)
            recursive: If True, watch subfolders too (default: True)
        """
        self.folder = Path(folder)
        self.callback = callback
        self.pattern = pattern.replace("*", "")  # Just the extension
        self.skip_existing = skip_existing
        self.recursive = recursive
        
        # Track files we've already seen to prevent reprocessing
        self._seen_files = set()
        
        # Watchdog components
        self._observer = None
        self._handler = None
        
        # Running state
        self.running = False
    
    def start(self):
        """Start watching the folder."""
        if self.running:
            return
        
        # Ensure folder exists
        self.folder.mkdir(parents=True, exist_ok=True)
        
        # Mark existing files as seen if skip_existing is True
        if self.skip_existing:
            if self.recursive:
                # Search recursively for existing files
                for file in self.folder.rglob(f"*{self.pattern}"):
                    self._seen_files.add(file.name)
            else:
                # Search only in top-level folder
                for file in self.folder.glob(f"*{self.pattern}"):
                    self._seen_files.add(file.name)
            print(f"Skipping {len(self._seen_files)} existing files")
        
        # Create event handler
        self._handler = _FileEventHandler(self)
        
        # Create and start observer
        self._observer = Observer()
        self._observer.schedule(self._handler, str(self.folder), recursive=self.recursive)
        self._observer.start()
        
        self.running = True
        print(f"Watching folder: {self.folder} (recursive={self.recursive})")
    
    def stop(self):
        """Stop watching the folder."""
        if not self.running:
            return
        
        if self._observer:
            self._observer.stop()
            self._observer.join()
        
        self.running = False
        print("Stopped watching")
    
    def _on_new_file(self, filepath):
        """Called internally when a new file is detected."""
        filepath = Path(filepath)
        
        # Check if we've already processed this file
        if filepath.name in self._seen_files:
            return
        
        # Check if it matches our pattern
        if not filepath.name.endswith(self.pattern):
            return
        
        # Wait a moment to ensure file is fully written
        time.sleep(0.1)
        
        # Check file exists and is readable
        if not filepath.exists() or filepath.stat().st_size == 0:
            return
        
        # Mark as seen
        self._seen_files.add(filepath.name)
        
        # Call the callback
        try:
            self.callback(str(filepath))
        except Exception as e:
            print(f"Error in callback for {filepath.name}: {e}")


class _FileEventHandler(FileSystemEventHandler):
    """Internal handler for watchdog events."""
    
    def __init__(self, watcher):
        self.watcher = watcher
        super().__init__()
    
    def on_created(self, event):
        """Called when a file is created."""
        if event.is_directory:
            return
        
        self.watcher._on_new_file(event.src_path)
    
    def on_modified(self, event):
        """Called when a file is modified (sometimes triggered instead of on_created)."""
        if event.is_directory:
            return
        
        self.watcher._on_new_file(event.src_path)