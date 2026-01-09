import subprocess
import json
import time
import hashlib
from typing import Optional, Tuple, Callable, Any
from functools import wraps


def retry_on_failure(max_retries: int = 3, backoff_base: float = 0.5):
    """
    Decorator to retry a function on failure with exponential backoff.
    
    Args:
        max_retries: Maximum number of retry attempts
        backoff_base: Base delay in seconds (doubles each retry)
    """
    def decorator(func: Callable) -> Callable:
        @wraps(func)
        def wrapper(*args, **kwargs) -> Any:
            last_exception = None
            for attempt in range(max_retries):
                try:
                    return func(*args, **kwargs)
                except Exception as e:
                    last_exception = e
                    if attempt < max_retries - 1:
                        delay = backoff_base * (2 ** attempt)
                        print(f"⚠️  Retry {attempt + 1}/{max_retries} after {delay}s: {str(e)[:50]}")
                        time.sleep(delay)
                    else:
                        print(f"❌ All {max_retries} retries failed")
            raise last_exception
        return wrapper
    return decorator


class ADBManager:
    """Manager for Android Debug Bridge (ADB) operations."""
    
    def __init__(self, device_id: Optional[str] = None):
        """
        Initialize ADB Manager.
        
        Args:
            device_id: Specific device ID. If None, uses the first available device.
        """
        self.device_id = device_id
        self._screenshot_cache = {}  # Cache: hash -> path
        self._last_screenshot_hash = None
        self._adaptive_timeouts = {"tap": 1.5, "swipe": 1.0}  # Adaptive timeouts
        self._response_times = []  # Track response times for adaptation
        self._verify_adb()

    def _verify_adb(self):
        """Verify ADB is installed and accessible."""
        try:
            subprocess.run(
                ["adb", "version"],
                capture_output=True,
                check=True,
                text=True
            )
        except (subprocess.CalledProcessError, FileNotFoundError):
            raise RuntimeError(
                "ADB not found. Please install Android SDK Platform Tools."
            )

    @retry_on_failure(max_retries=3, backoff_base=0.5)
    def _run_adb_command(self, args: list[str]) -> Tuple[str, str]:
        """
        Run an ADB command with retry logic.
        
        Args:
            args: List of command arguments
            
        Returns:
            Tuple of (stdout, stderr)
        """
        cmd = ["adb"]
        if self.device_id:
            cmd.extend(["-s", self.device_id])
        cmd.extend(args)
        
        start_time = time.time()
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=10  # 10s timeout for ADB commands
        )
        
        # Track response time for adaptive timeouts
        duration = time.time() - start_time
        self._response_times.append(duration)
        if len(self._response_times) > 20:
            self._response_times.pop(0)  # Keep last 20
        
        if result.returncode != 0:
            raise RuntimeError(f"ADB command failed: {result.stderr}")
        
        return result.stdout, result.stderr
    
    def _update_adaptive_timeout(self, action: str):
        """Update adaptive timeout based on recent response times."""
        if not self._response_times:
            return
        
        avg_response = sum(self._response_times) / len(self._response_times)
        # Set timeout to 2x average response time, min 0.5s, max 3.0s
        adaptive = max(0.5, min(3.0, avg_response * 2))
        self._adaptive_timeouts[action] = adaptive

    def list_devices(self) -> list[dict]:
        """
        List all connected Android devices.
        
        Returns:
            List of device dictionaries with 'id' and 'status'
        """
        stdout, _ = self._run_adb_command(["devices", "-l"])
        devices = []
        
        for line in stdout.split("\n")[1:]:  # Skip header
            if line.strip():
                parts = line.split()
                if len(parts) >= 2:
                    devices.append({
                        "id": parts[0],
                        "status": parts[1]
                    })
        
        return devices

    def get_device_info(self) -> dict:
        """
        Get information about the current device.
        
        Returns:
            Dictionary with device properties
        """
        props = {}
        
        # Get model
        model, _ = self._run_adb_command(["shell", "getprop", "ro.product.model"])
        props["model"] = model.strip()
        
        # Get Android version
        version, _ = self._run_adb_command(["shell", "getprop", "ro.build.version.release"])
        props["android_version"] = version.strip()
        
        # Get SDK version
        sdk, _ = self._run_adb_command(["shell", "getprop", "ro.build.version.sdk"])
        props["sdk_version"] = sdk.strip()
        
        # Get screen resolution
        size, _ = self._run_adb_command(["shell", "wm", "size"])
        props["screen_size"] = size.strip().split(":")[-1].strip()
        
        # Get device type (mobile or tv) - from Mobile-MCP
        props["device_type"] = self.get_device_type()
        
        return props

    def get_device_type(self) -> str:
        """
        Detect if device is TV or mobile.
        
        Technique from Mobile-MCP: check system features for leanback/television.
        
        Returns:
            'tv' if Android TV, 'mobile' otherwise
        """
        try:
            features, _ = self._run_adb_command(["shell", "pm", "list", "features"])
            if "android.software.leanback" in features:
                return "tv"
            if "android.hardware.type.television" in features:
                return "tv"
        except Exception:
            pass
        return "mobile"

    def get_display_count(self) -> int:
        """
        Get number of displays (for foldables/external monitors).
        
        Technique from Mobile-MCP.
        
        Returns:
            Number of active displays
        """
        try:
            output, _ = self._run_adb_command(["shell", "dumpsys", "SurfaceFlinger", "--display-id"])
            return len([line for line in output.split("\n") if line.strip().startswith("Display ")])
        except Exception:
            return 1

    def get_first_display_id(self) -> Optional[str]:
        """
        Get the ID of the first active display.
        
        Technique from Mobile-MCP for multi-display support (foldables).
        
        Returns:
            Display ID string or None if not found
        """
        try:
            # Try Android 11+ method first
            output, _ = self._run_adb_command(["shell", "cmd", "display", "get-displays"])
            for line in output.split("\n"):
                if "Display id " in line and ", state ON," in line:
                    import re
                    match = re.search(r'uniqueId "([^"]+)"', line)
                    if match:
                        display_id = match.group(1)
                        if display_id.startswith("local:"):
                            display_id = display_id[6:]  # Remove "local:" prefix
                        return display_id
        except Exception:
            pass
        
        try:
            # Fallback: parse dumpsys display
            output, _ = self._run_adb_command(["shell", "dumpsys", "display"])
            import re
            # Look for DisplayViewport with isActive=true
            match = re.search(r"DisplayViewport\{type=INTERNAL[^}]*isActive=true[^}]*uniqueId='([^']+)'", output)
            if match:
                display_id = match.group(1)
                if display_id.startswith("local:"):
                    display_id = display_id[6:]
                return display_id
        except Exception:
            pass
        
        return None

    def tap(self, x: int, y: int, wait_after: float = None):
        """
        Tap at specific coordinates with adaptive timeout.
        
        Args:
            x: X coordinate
            y: Y coordinate
            wait_after: Seconds to wait after tap (None = adaptive)
        """
        self._run_adb_command(["shell", "input", "tap", str(x), str(y)])
        
        # Use adaptive timeout if not specified
        if wait_after is None:
            self._update_adaptive_timeout("tap")
            wait_after = self._adaptive_timeouts["tap"]
        
        if wait_after > 0:
            time.sleep(wait_after)

    def double_tap(self, x: int, y: int, delay: float = 0.1):
        """
        Double tap at specific coordinates.
        
        Technique from Mobile-MCP: two quick taps with short delay.
        
        Args:
            x: X coordinate
            y: Y coordinate
            delay: Delay between taps in seconds (default 100ms)
        """
        self._run_adb_command(["shell", "input", "tap", str(x), str(y)])
        time.sleep(delay)
        self._run_adb_command(["shell", "input", "tap", str(x), str(y)])

    def long_press(self, x: int, y: int, duration: int = 1000):
        """
        Long press at specific coordinates.
        
        Technique from Mobile-MCP: swipe with no movement + long duration.
        This is more reliable than input keyevent for long press.
        
        Args:
            x: X coordinate
            y: Y coordinate
            duration: Press duration in milliseconds (default 1000ms)
        """
        # A swipe from (x,y) to (x,y) with duration = long press!
        self._run_adb_command([
            "shell", "input", "swipe",
            str(x), str(y), str(x), str(y), str(duration)
        ])

    def swipe(self, x1: int, y1: int, x2: int, y2: int, duration: int = 300, wait_after: float = None):
        """
        Swipe from one point to another with adaptive timeout.
        
        Args:
            x1: Start X coordinate
            y1: Start Y coordinate
            x2: End X coordinate
            y2: End Y coordinate
            duration: Duration in milliseconds
            wait_after: Seconds to wait after swipe (None = adaptive)
        """
        self._run_adb_command([
            "shell", "input", "swipe",
            str(x1), str(y1), str(x2), str(y2), str(duration)
        ])
        
        # Use adaptive timeout if not specified
        if wait_after is None:
            self._update_adaptive_timeout("swipe")
            wait_after = self._adaptive_timeouts["swipe"]
        
        if wait_after > 0:
            time.sleep(wait_after)

    def input_text(self, text: str):
        """
        Input text (keyboard input).
        
        Args:
            text: Text to input (spaces will be replaced with %s)
        """
        # Replace spaces and special characters
        text = text.replace(" ", "%s")
        self._run_adb_command(["shell", "input", "text", text])

    def press_key(self, keycode: str):
        """
        Press a key.
        
        Args:
            keycode: Android keycode (e.g., 'KEYCODE_BACK', 'KEYCODE_HOME')
        """
        self._run_adb_command(["shell", "input", "keyevent", keycode])
    
    def check_device_connected(self) -> bool:
        """
        Check if device is still connected and responding.
        
        Returns:
            True if device is connected, False otherwise
        """
        try:
            devices = self.list_devices()
            if self.device_id:
                return any(d["id"] == self.device_id and d["status"] == "device" for d in devices)
            return len(devices) > 0
        except Exception:
            return False
    
    def check_app_responding(self, package_name: str) -> bool:
        """
        Check if app is responding (not in ANR state).
        
        Args:
            package_name: Package name to check
            
        Returns:
            True if app is responding, False if ANR detected
        """
        try:
            # Check for ANR traces
            stdout, _ = self._run_adb_command(["shell", "dumpsys", "activity", package_name])
            if "ANR" in stdout or "not responding" in stdout.lower():
                return False
            return True
        except Exception:
            return True  # Assume responding if check fails
    
    def detect_crash(self, package_name: str) -> bool:
        """
        Detect if app has crashed.
        
        Args:
            package_name: Package name to check
            
        Returns:
            True if crash detected, False otherwise
        """
        try:
            # Check if app is running
            stdout, _ = self._run_adb_command(["shell", "pidof", package_name])
            if not stdout.strip():
                # App not running, might have crashed
                # Check recent crash logs
                logs, _ = self._run_adb_command(["logcat", "-d", "-s", "AndroidRuntime:E"])
                if package_name in logs:
                    return True
            return False
        except Exception:
            return False

    def take_screenshot(self, output_path: str = "/tmp/screenshot.png", use_cache: bool = False, compress: bool = False) -> str:
        """
        Take a screenshot with optional caching and compression.
        
        Supports multi-display devices (foldables) using technique from Mobile-MCP.
        
        Args:
            output_path: Local path to save the screenshot
            use_cache: If True, returns cached screenshot if screen hasn't changed
            compress: If True, compress image to reduce size (90% quality)
            
        Returns:
            Path to the saved screenshot
        """
        import os
        
        # If caching enabled, check if screen changed
        if use_cache and self._last_screenshot_hash:
            current_hash = self._quick_screenshot_hash()
            if current_hash == self._last_screenshot_hash:
                # Screen hasn't changed, return cached path
                cached_path = self._screenshot_cache.get(current_hash)
                if cached_path and os.path.exists(cached_path):
                    return cached_path
        
        # Ensure output directory exists
        output_dir = os.path.dirname(output_path)
        if output_dir and not os.path.exists(output_dir):
            os.makedirs(output_dir, exist_ok=True)
        
        # Use exec-out for faster screenshot (from Mobile-MCP)
        # With multi-display support for foldables
        try:
            screenshot_data = self._take_screenshot_fast()
            with open(output_path, 'wb') as f:
                f.write(screenshot_data)
        except Exception:
            # Fallback to file-based method
            device_path = "/sdcard/screenshot.png"
            self._run_adb_command(["shell", "screencap", "-p", device_path])
            self._run_adb_command(["pull", device_path, output_path])
            self._run_adb_command(["shell", "rm", device_path])
        
        # Compress if requested
        if compress:
            self._compress_screenshot(output_path)
        
        # Update cache
        if use_cache:
            screenshot_hash = self._compute_file_hash(output_path)
            self._screenshot_cache[screenshot_hash] = output_path
            self._last_screenshot_hash = screenshot_hash
        
        return output_path

    def _take_screenshot_fast(self) -> bytes:
        """
        Take screenshot using exec-out (faster, no temp files).
        
        Supports multi-display for foldable devices (from Mobile-MCP).
        
        Returns:
            PNG image data as bytes
        """
        import subprocess
        
        cmd = ["adb"]
        if self.device_id:
            cmd.extend(["-s", self.device_id])
        
        # Check for multi-display (foldables)
        if self.get_display_count() > 1:
            display_id = self.get_first_display_id()
            if display_id:
                cmd.extend(["exec-out", "screencap", "-p", "-d", display_id])
            else:
                cmd.extend(["exec-out", "screencap", "-p"])
        else:
            cmd.extend(["exec-out", "screencap", "-p"])
        
        result = subprocess.run(cmd, capture_output=True, timeout=10)
        if result.returncode != 0:
            raise RuntimeError(f"Screenshot failed: {result.stderr}")
        
        return result.stdout
    
    def _compress_screenshot(self, path: str, quality: int = 90):
        """Compress screenshot to reduce size."""
        try:
            from PIL import Image
            img = Image.open(path)
            # Convert to RGB if necessary
            if img.mode in ('RGBA', 'LA', 'P'):
                img = img.convert('RGB')
            # Save with compression
            img.save(path, 'JPEG', quality=quality, optimize=True)
        except ImportError:
            # PIL not available, skip compression
            pass
        except Exception as e:
            print(f"⚠️ Failed to compress screenshot: {e}")
    
    def _compute_file_hash(self, path: str) -> str:
        """Compute MD5 hash of file."""
        try:
            with open(path, 'rb') as f:
                return hashlib.md5(f.read()).hexdigest()
        except Exception:
            return ""
    
    def _quick_screenshot_hash(self) -> str:
        """Quick hash of current screen state (uses UI hierarchy as proxy)."""
        try:
            hierarchy = self.get_ui_hierarchy()
            return hashlib.md5(hierarchy.encode()).hexdigest()
        except Exception:
            return ""

    def launch_app(self, package_name: str, activity: Optional[str] = None):
        """
        Launch an application.
        
        Args:
            package_name: Package name of the app
            activity: Optional specific activity to launch
        """
        if activity:
            # Launch specific activity
            self._run_adb_command([
                "shell", "am", "start",
                "-n", f"{package_name}/{activity}"
            ])
        else:
            # Auto-detect the launcher activity
            stdout, stderr = self._run_adb_command([
                "shell", "cmd", "package", "resolve-activity",
                "--brief", package_name
            ])
            
            # Parse the component name (last line has package/activity format)
            lines = stdout.strip().split('\n')
            for line in reversed(lines):
                if '/' in line and package_name in line:
                    component = line.strip()
                    self._run_adb_command([
                        "shell", "am", "start", "-n", component
                    ])
                    return
            
            # If we couldn't detect it, raise error
            raise RuntimeError(f"Could not find launcher activity for {package_name}")

    def stop_app(self, package_name: str):
        """
        Force stop an application.
        
        Args:
            package_name: Package name of the app
        """
        self._run_adb_command(["shell", "am", "force-stop", package_name])

    def list_installed_packages(self) -> list[str]:
        """
        List all installed packages.
        
        Returns:
            List of package names
        """
        stdout, _ = self._run_adb_command(["shell", "pm", "list", "packages"])
        packages = [
            line.replace("package:", "").strip()
            for line in stdout.split("\n")
            if line.startswith("package:")
        ]
        return packages

    def get_current_activity(self) -> dict:
        """
        Get the current foreground activity.
        
        Returns:
            Dictionary with 'package' and 'activity'
        """
        stdout, _ = self._run_adb_command([
            "shell", "dumpsys", "window", "windows"
        ])
        
        for line in stdout.split("\n"):
            if "mCurrentFocus" in line or "mFocusedApp" in line:
                # Extract package and activity
                if "{" in line and "}" in line:
                    focus = line.split("{")[1].split("}")[0]
                    parts = focus.split()
                    for part in parts:
                        if "/" in part:
                            package, activity = part.split("/", 1)
                            return {
                                "package": package,
                                "activity": activity
                            }
        
        return {"package": "unknown", "activity": "unknown"}

    def get_ui_hierarchy(self, use_cache: bool = True) -> str:
        """
        Get the UI hierarchy (XML dump) with caching and retry.
        
        Uses exec-out with /dev/tty for faster output (no temp files).
        Inspired by Mobile-MCP's approach: https://github.com/mobile-next/mobile-mcp
        
        Args:
            use_cache: If True, return cached hierarchy if <500ms old
        
        Returns:
            XML string of UI hierarchy
        """
        # Check cache (avoid repeated dumps within 500ms)
        if use_cache and hasattr(self, '_hierarchy_cache'):
            cache_age = time.time() - self._hierarchy_cache_time
            if cache_age < 0.5 and self._hierarchy_cache:
                return self._hierarchy_cache
        
        # Retry logic - Mobile-MCP uses 10 retries, we use 10 for robustness
        max_retries = 10
        last_error = None
        
        for attempt in range(max_retries):
            try:
                # Method 1: exec-out to /dev/tty (faster, no temp file)
                # This streams XML directly to stdout, skipping file I/O
                cmd = ["adb"]
                if self.device_id:
                    cmd.extend(["-s", self.device_id])
                cmd.extend(["exec-out", "uiautomator", "dump", "/dev/tty"])
                
                result = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=10
                )
                
                stdout = result.stdout.strip()
                
                # Handle "null root node" error (animation/loading in progress)
                # Mobile-MCP checks for this specifically
                if "null root node returned by UiTestAutomationBridge" in stdout:
                    if attempt < max_retries - 1:
                        time.sleep(0.2 * (attempt + 1))  # Backoff
                        continue
                
                # Extract XML from output (may have prefix text)
                if "<?xml" in stdout:
                    xml_start = stdout.index("<?xml")
                    stdout = stdout[xml_start:]
                
                # Remove trailing "UI hierarchy dumped to: /dev/tty" message
                # The XML ends with </hierarchy>, so cut there
                if "</hierarchy>" in stdout:
                    xml_end = stdout.index("</hierarchy>") + len("</hierarchy>")
                    stdout = stdout[:xml_end]
                
                # Validate: must be valid XML with content
                if stdout and len(stdout) > 100 and stdout.startswith('<?xml'):
                    # Cache the result
                    self._hierarchy_cache = stdout
                    self._hierarchy_cache_time = time.time()
                    return stdout
                
                # Invalid result, retry
                if attempt < max_retries - 1:
                    time.sleep(0.2 * (attempt + 1))  # Backoff
                    
            except Exception as e:
                last_error = e
                if attempt < max_retries - 1:
                    time.sleep(0.2 * (attempt + 1))
        
        # Fallback: try the old file-based method
        try:
            self._run_adb_command(["shell", "uiautomator", "dump", "/sdcard/window_dump.xml"])
            stdout, _ = self._run_adb_command(["shell", "cat", "/sdcard/window_dump.xml"])
            self._run_adb_command(["shell", "rm", "/sdcard/window_dump.xml"])
            result = stdout.strip()
            if result and result.startswith('<?xml'):
                self._hierarchy_cache = result
                self._hierarchy_cache_time = time.time()
                return result
        except Exception:
            pass
        
        # Return whatever we got or raise error
        if last_error:
            raise last_error
        return ""
    
    def wait_for_element(self, text: str, timeout: int = 5) -> bool:
        """
        Wait until an element with specified text appears in UI hierarchy.
        
        Args:
            text: Text to search for in UI hierarchy
            timeout: Maximum seconds to wait
            
        Returns:
            True if element found, False if timeout
        """
        start = time.time()
        while time.time() - start < timeout:
            try:
                hierarchy = self.get_ui_hierarchy()
                if text.lower() in hierarchy.lower():
                    return True
            except Exception:
                pass
            time.sleep(0.5)
        return False
    
    def smart_tap(self, x: int, y: int, max_wait: float = 3.0, stability_checks: int = 2):
        """
        Tap inteligente: espera hasta que la pantalla se estabilice.
        
        Detecta cuando la animación/carga termina comparando screenshots.
        
        Args:
            x: X coordinate
            y: Y coordinate
            max_wait: Maximum seconds to wait for stabilization
            stability_checks: Number of consecutive identical screenshots to consider stable
            
        Returns:
            True if screen stabilized, False if timeout
        """
        # Perform tap with minimal wait
        self.tap(x, y, wait_after=0.5)
        
        # Wait for screen to stabilize
        stable_count = 0
        previous_hash = self._screenshot_hash()
        checks = int(max_wait / 0.5)
        
        for _ in range(checks):
            time.sleep(0.5)
            current_hash = self._screenshot_hash()
            
            if previous_hash == current_hash:
                stable_count += 1
                if stable_count >= stability_checks:
                    return True
            else:
                stable_count = 0
            
            previous_hash = current_hash
        
        # Timeout - screen still changing
        return False
    
    def _screenshot_hash(self) -> str:
        """Hash rápido de screenshot para detectar cambios."""
        try:
            path = self.take_screenshot("/tmp/screen_check.png")
            with open(path, "rb") as f:
                return hashlib.md5(f.read()).hexdigest()
        except Exception:
            return ""
    
    def scroll_until_found(self, text: str, max_scrolls: int = 10, direction: str = "down") -> bool:
        """
        Scroll hasta encontrar elemento con texto específico.
        
        Args:
            text: Text to search for
            max_scrolls: Maximum number of scroll attempts
            direction: "up" or "down"
            
        Returns:
            True if element found, False if not found after max_scrolls
        """
        # Get screen size for scroll coordinates
        size_output, _ = self._run_adb_command(["shell", "wm", "size"])
        # Parse: "Physical size: 1080x1920"
        size_str = size_output.strip().split(":")[-1].strip()
        width, height = map(int, size_str.split("x"))
        
        center_x = width // 2
        
        # Scroll coordinates
        if direction == "down":
            start_y = int(height * 0.8)
            end_y = int(height * 0.2)
        else:  # up
            start_y = int(height * 0.2)
            end_y = int(height * 0.8)
        
        previous_hierarchy = None
        
        for scroll_count in range(max_scrolls):
            # Check if element exists
            hierarchy = self.get_ui_hierarchy()
            
            if text.lower() in hierarchy.lower():
                return True
            
            # Check if we reached end (hierarchy not changing)
            if previous_hierarchy and hierarchy == previous_hierarchy:
                # No more content to scroll
                return False
            
            previous_hierarchy = hierarchy
            
            # Scroll
            self.swipe(center_x, start_y, center_x, end_y, duration=300, wait_after=1.0)
        
        return False
