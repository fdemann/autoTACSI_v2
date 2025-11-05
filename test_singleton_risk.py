#!/usr/bin/env python3
"""
Test script to demonstrate the singleton cleanup risk.

This shows how the current architecture can lead to state corruption
if cleanup fails partway through.
"""

class MockGalvo:
    """Mock galvo controller with singleton pattern."""
    _instance = None

    def __new__(cls):
        if cls._instance is not None:
            raise RuntimeError("Instance already exists!")
        instance = super().__new__(cls)
        cls._instance = instance
        return instance

    def close(self):
        MockGalvo._instance = None
        print("✓ Galvo closed, singleton released")

class MockCoordinator:
    """Mock coordinator that holds galvo reference."""
    def __init__(self, galvo):
        self.galvo = galvo
        print(f"Coordinator created with galvo: {id(galvo)}")

def test_current_cleanup_pattern():
    """Test current cleanup pattern - shows the risk."""
    print("\n" + "="*70)
    print("TEST 1: Current Pattern - Success Case")
    print("="*70)

    galvo = MockGalvo()
    coordinator = MockCoordinator(galvo)

    print(f"Galvo instance: {id(galvo)}")
    print(f"Coordinator.galvo: {id(coordinator.galvo)}")
    print(f"Singleton state: {MockGalvo._instance is not None}")

    # Cleanup (current pattern)
    coordinator.galvo = None
    print("✓ coordinator.galvo = None")
    galvo.close()
    print(f"Singleton state after cleanup: {MockGalvo._instance is not None}")

    # Can we create a new instance?
    try:
        new_galvo = MockGalvo()
        print("✓ New instance created successfully!")
    except RuntimeError as e:
        print(f"✗ Failed to create new instance: {e}")


def test_cleanup_failure():
    """Test what happens if close() fails."""
    print("\n" + "="*70)
    print("TEST 2: Current Pattern - Failure Case (close() fails)")
    print("="*70)

    # Reset singleton from previous test
    MockGalvo._instance = None

    galvo = MockGalvo()
    coordinator = MockCoordinator(galvo)

    print(f"Galvo instance: {id(galvo)}")
    print(f"Coordinator.galvo: {id(coordinator.galvo)}")

    # Cleanup with failure
    coordinator.galvo = None
    print("✓ coordinator.galvo = None")

    # Simulate close() failure
    try:
        raise RuntimeError("Simulated hardware error in close()!")
        galvo.close()  # Never reached
    except RuntimeError as e:
        print(f"✗ galvo.close() failed: {e}")

    print(f"coordinator.galvo is None: {coordinator.galvo is None}")
    print(f"Singleton still exists: {MockGalvo._instance is not None}")
    print("⚠️  STATE CORRUPTION: coordinator has no galvo, but singleton still exists!")

    # Can we create a new instance?
    try:
        new_galvo = MockGalvo()
        print("✓ New instance created successfully!")
    except RuntimeError as e:
        print(f"✗ Failed to create new instance: {e}")

    # Manual cleanup for next test (simulates restarting the app)
    MockGalvo._instance = None


def test_coordinator_ownership():
    """Test proposed pattern - coordinator owns cleanup."""
    print("\n" + "="*70)
    print("TEST 3: Proposed Pattern - Coordinator Ownership")
    print("="*70)

    # Reset singleton
    MockGalvo._instance = None

    class BetterCoordinator:
        """Coordinator that owns its resources."""
        def __init__(self, galvo):
            self.galvo = galvo

        def shutdown(self):
            """Coordinator manages cleanup of its resources."""
            if self.galvo:
                try:
                    self.galvo.close()
                    print("✓ Galvo closed via coordinator")
                except Exception as e:
                    print(f"✗ Error closing galvo: {e}")
                finally:
                    # Always clear reference, even if close fails
                    self.galvo = None
                    print("✓ coordinator.galvo = None")

    galvo = MockGalvo()
    coordinator = BetterCoordinator(galvo)

    # No duplicate reference!
    # galvo variable goes out of scope after this
    del galvo

    print(f"Coordinator.galvo: {id(coordinator.galvo)}")
    print("Note: No duplicate 'galvo' variable - single source of truth!")

    # Cleanup via coordinator
    coordinator.shutdown()

    print(f"Singleton state: {MockGalvo._instance is not None}")

    # Can we create a new instance?
    try:
        new_galvo = MockGalvo()
        print("✓ New instance created successfully!")
    except RuntimeError as e:
        print(f"✗ Failed to create new instance: {e}")


def test_context_manager():
    """Test proposed pattern - context manager."""
    print("\n" + "="*70)
    print("TEST 4: Proposed Pattern - Context Manager")
    print("="*70)

    # Reset singleton
    MockGalvo._instance = None

    class GalvoContext:
        """Context manager for galvo lifecycle."""
        def __enter__(self):
            self.galvo = MockGalvo()
            print(f"✓ Galvo created in context: {id(self.galvo)}")
            return self

        def __exit__(self, exc_type, exc_val, exc_tb):
            if self.galvo:
                try:
                    self.galvo.close()
                    print("✓ Galvo closed via context manager")
                except Exception as e:
                    print(f"✗ Error closing galvo: {e}")
                    # Even if close fails, we tried
                finally:
                    self.galvo = None
            return False  # Don't suppress exceptions

    # Usage
    with GalvoContext() as ctx:
        coordinator = MockCoordinator(ctx.galvo)
        print("✓ Work done in context")
    # Automatic cleanup guaranteed

    print(f"Singleton state: {MockGalvo._instance is not None}")

    # Can we create a new instance?
    try:
        new_galvo = MockGalvo()
        print("✓ New instance created successfully!")
    except RuntimeError as e:
        print(f"✗ Failed to create new instance: {e}")


if __name__ == "__main__":
    print("\nGalvoController Singleton Cleanup Risk Demonstration")
    print("="*70)

    test_current_cleanup_pattern()
    test_cleanup_failure()
    test_coordinator_ownership()
    test_context_manager()

    print("\n" + "="*70)
    print("SUMMARY")
    print("="*70)
    print("✓ Current pattern works IF nothing fails")
    print("✗ Current pattern breaks if close() fails → state corruption")
    print("✓ Coordinator ownership reduces duplicate references")
    print("✓ Context manager guarantees cleanup via Python's with statement")
    print("\nRecommendation: Move to single-ownership model")
