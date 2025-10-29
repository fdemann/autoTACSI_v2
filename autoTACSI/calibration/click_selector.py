class ClickSelector:
    """Display image and get user click coordinates."""
    
    def __init__(self):
        pass
    
    def get_click_position(self, image_path):
        """
        Display image and wait for user to click on laser spot.
        
        Args:
            image_path: Path to TIFF image
            
        Returns:
            tuple: (pixel_x, pixel_y) coordinates of click
        """
        # 1. Load image using PIL or tifffile
        # 2. Create matplotlib figure
        # 3. Display with plt.imshow(image, cmap='gray', aspect='equal', interpolation='none')
        # 4. Add title: "Click on the laser spot"
        # 5. Use plt.ginput(1, timeout=0) to get one click (no timeout)
        # 6. Extract x, y from returned list [(x, y)]
        # 7. Close figure
        # 8. Return (x, y)