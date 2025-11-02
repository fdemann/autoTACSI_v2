"""
ImagePairBuffer - Matches and pairs fluorescence/brightfield images.

Handles NIS naming convention: filename_c1.tif (fluor), filename_c2.tif (bf)
Supports subfolders with identical filenames (uses full path for matching).
"""
import time
from pathlib import Path
from typing import Callable, Optional, Tuple, Dict
import threading


class ImagePairBuffer:
    """
    Buffers and matches dual-channel images (_c1 fluorescence, _c2 brightfield).

    Features:
    - Matches images by base filename (strips _c1/_c2)
    - Handles full paths (supports subfolders with identical names)
    - Timeout handling for unpaired images
    - Thread-safe
    """

    def __init__(
        self,
        callback: Callable[[str, str], None],
        timeout: float = 5.0,
        c1_suffix: str = "_c1",
        c2_suffix: str = "_c2"
    ):
        """
        Initialize image pair buffer.

        Args:
            callback: Function to call when pair is ready: callback(fluor_path, bf_path)
            timeout: How long to wait for matching pair (seconds)
            c1_suffix: Suffix for channel 1 (fluorescence) - default "_c1"
            c2_suffix: Suffix for channel 2 (brightfield) - default "_c2"
        """
        self.callback = callback
        self.timeout = timeout
        self.c1_suffix = c1_suffix
        self.c2_suffix = c2_suffix

        # Buffer: {base_path: {'c1': path, 'c2': path, 'timestamp': time}}
        self._buffer: Dict[str, dict] = {}
        self._lock = threading.Lock()

        # Stats
        self.pairs_processed = 0
        self.unpaired_timeout = 0

    def add_image(self, image_path: str):
        """
        Add new image to buffer and check for pair.

        Args:
            image_path: Full path to image file
        """
        path = Path(image_path)

        # Determine channel and base path
        channel, base_path = self._parse_channel(path)

        if channel is None:
            # Not a recognized channel format, skip
            return

        with self._lock:
            # Get or create buffer entry
            if base_path not in self._buffer:
                self._buffer[base_path] = {
                    'c1': None,
                    'c2': None,
                    'timestamp': time.time()
                }

            # Add this channel
            self._buffer[base_path][channel] = str(path)

            # Check if we have both channels
            entry = self._buffer[base_path]
            if entry['c1'] is not None and entry['c2'] is not None:
                # We have a pair!
                fluor_path = entry['c1']
                bf_path = entry['c2']

                # Remove from buffer
                del self._buffer[base_path]

                # Stats
                self.pairs_processed += 1

                # Call callback (outside lock to avoid deadlock)
                try:
                    self.callback(fluor_path, bf_path)
                except Exception as e:
                    print(f"ImagePairBuffer: Error in callback: {e}")

            # Cleanup old unpaired images
            self._cleanup_old_entries()

    def _parse_channel(self, path: Path) -> Tuple[Optional[str], Optional[str]]:
        """
        Parse channel from filename and return base path.

        Args:
            path: Path to image file

        Returns:
            Tuple of (channel, base_path) where channel is 'c1' or 'c2'
            Returns (None, None) if not a recognized channel

        Example:
            /data/exp1/img_001_c1.tif -> ('c1', '/data/exp1/img_001')
            /data/exp1/img_001_c2.tif -> ('c2', '/data/exp1/img_001')
        """
        stem = path.stem  # filename without extension

        # Check for _c1
        if stem.endswith(self.c1_suffix):
            base_stem = stem[:-len(self.c1_suffix)]
            base_path = str(path.parent / base_stem)
            return ('c1', base_path)

        # Check for _c2
        if stem.endswith(self.c2_suffix):
            base_stem = stem[:-len(self.c2_suffix)]
            base_path = str(path.parent / base_stem)
            return ('c2', base_path)

        # Not a recognized channel
        return (None, None)

    def _cleanup_old_entries(self):
        """Remove entries that have timed out (call with lock held)."""
        current_time = time.time()
        to_remove = []

        for base_path, entry in self._buffer.items():
            if current_time - entry['timestamp'] > self.timeout:
                to_remove.append(base_path)

                # Log which channel we got
                if entry['c1'] and not entry['c2']:
                    print(f"ImagePairBuffer: Timeout waiting for c2 (have c1: {Path(entry['c1']).name})")
                elif entry['c2'] and not entry['c1']:
                    print(f"ImagePairBuffer: Timeout waiting for c1 (have c2: {Path(entry['c2']).name})")

                self.unpaired_timeout += 1

        for base_path in to_remove:
            del self._buffer[base_path]

    def get_stats(self) -> dict:
        """Get buffer statistics."""
        with self._lock:
            return {
                'pairs_processed': self.pairs_processed,
                'unpaired_timeout': self.unpaired_timeout,
                'pending': len(self._buffer)
            }

    def clear(self):
        """Clear buffer."""
        with self._lock:
            self._buffer.clear()
